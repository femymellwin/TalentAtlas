"""Versioned geography import. Full imports never silently fall back to the starter set."""
import gzip
import hashlib
import json
import re
from pathlib import Path
import httpx
from sqlalchemy import select, func, insert
from ..config import ROOT
from ..db import utcnow
from ..models import Country, Region, City, WorkspaceSettings

DEFAULT_TAG = 'v4.0-export.51'
REPOSITORY = 'dr5hn/countries-states-cities-database'
ATTRIBUTION = 'Data by Countries States Cities Database | https://github.com/' + REPOSITORY + ' | ODbL v1.0'


def load_json(path, limit=300 * 1024 * 1024):
    path = Path(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rb') as f:
        content = f.read(limit + 1)
    if len(content) > limit:
        raise ValueError('Geography input exceeds the decompressed size limit.')
    return json.loads(content)


def starter(db):
    data = load_json(ROOT / 'app/data/geography-starter.json.gz')
    for item in data['countries']:
        if not db.get(Country, item['code']): db.add(Country(**item))
    db.flush()
    existing = list(db.scalars(select(Region)))
    by_code = {r.code: r for r in existing if r.code}
    for item in data['regions']:
        r = by_code.get(item['code'])
        if r is None:
            r = Region(**item); db.add(r)
        by_code[item['code']] = r
    db.flush()
    cities = {(c.country_code, c.region_id, c.name.casefold()): c for c in db.scalars(select(City))}
    for item in data['cities']:
        region = by_code.get(item['region_code'])
        key = (item['country_code'], region.id if region else None, item['name'].casefold())
        if key not in cities:
            city = City(name=item['name'], country_code=item['country_code'], region_id=key[1], aliases=item['aliases'])
            db.add(city); cities[key] = city
    ws = db.get(WorkspaceSettings, 1)
    if not ws.geo_manifest.get('full_geography_loaded'):
        ws.geo_manifest = {**data['manifest'], 'loaded_at': utcnow().isoformat()}
    db.flush()
    return ws.geo_manifest


def download(directory: Path, tag: str = DEFAULT_TAG):
    """Download a pinned release; verify GitHub's digest when provided and record all hashes."""
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', tag): raise ValueError('Invalid release tag.')
    directory.mkdir(parents=True, exist_ok=True)
    manifest = {'tag': tag, 'repository': REPOSITORY, 'attribution': ATTRIBUTION, 'files': {}}
    with httpx.Client(timeout=120, follow_redirects=True, headers={'User-Agent':'TalentAtlas-Geography-Importer/2.0'}) as client:
        r = client.get(f'https://api.github.com/repos/{REPOSITORY}/releases/tags/{tag}')
        r.raise_for_status()
        release = r.json()
        assets = {a['name']: a for a in release.get('assets', [])}
        asset = assets.get('json-cities.json.gz')
        if not asset: raise ValueError('The release lacks json-cities.json.gz. Select a compatible release.')
        urls = {
            'countries.json': f'https://raw.githubusercontent.com/{REPOSITORY}/{tag}/json/countries.json',
            'states.json': f'https://raw.githubusercontent.com/{REPOSITORY}/{tag}/json/states.json',
            'cities.json.gz': asset['browser_download_url'],
        }
        for name, url in urls.items():
            path = directory / name
            digest = hashlib.sha256(); total = 0
            with client.stream('GET', url) as response:
                response.raise_for_status()
                with path.open('wb') as f:
                    for chunk in response.iter_bytes(65536):
                        total += len(chunk)
                        if total > 100 * 1024 * 1024: raise ValueError('Downloaded file exceeds 100 MiB.')
                        f.write(chunk); digest.update(chunk)
            actual = digest.hexdigest()
            expected = asset.get('digest', '') if name == 'cities.json.gz' else ''
            if expected and expected != 'sha256:' + actual:
                path.unlink(missing_ok=True)
                raise ValueError('Geography asset checksum mismatch.')
            manifest['files'][name] = {'sha256': actual, 'bytes': total, 'url': url, 'publisher_digest': expected}
    (directory / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    return manifest


def import_full(db, directory: Path, require_global=True):
    """Atomic merge retaining stable local IDs and candidate references. Never delete a location."""
    manifest = load_json(directory / 'manifest.json')
    for name in ['countries.json', 'states.json', 'cities.json.gz']:
        expected = manifest['files'][name]['sha256']
        actual = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        if actual != expected: raise ValueError(f'Checksum mismatch: {name}')
    countries, states, cities = (load_json(directory / name) for name in ['countries.json', 'states.json', 'cities.json.gz'])
    if not all(isinstance(x, list) for x in (countries, states, cities)): raise ValueError('Expected flat JSON arrays.')
    if require_global and (len(countries) < 200 or len(states) < 3000 or len(cities) < 100000):
        raise ValueError('Input does not meet global-coverage minimums; import cancelled.')
    codes = set()
    for item in countries:
        code = str(item['iso2']).upper()
        if not re.fullmatch('[A-Z]{2}', code): raise ValueError('Invalid ISO2 country in source.')
        if code in codes: raise ValueError('Duplicate country code in source.')
        codes.add(code)
        country = db.get(Country, code)
        if country is None:
            country = Country(code=code); db.add(country)
        country.name = str(item['name'])[:120]
        country.phone_code = str(item.get('phonecode') or '')[:12]
    db.flush()
    region_by_external = {r.external_id: r for r in db.scalars(select(Region)) if r.external_id is not None}
    region_by_code = {(r.country_code, r.code): r for r in db.scalars(select(Region)) if r.code}
    region_by_name = {}
    for r in db.scalars(select(Region)):
        region_by_name.setdefault((r.country_code, r.name.casefold()), []).append(r)
    region_ids = {}
    for item in states:
        external_id = int(item['id']); code = item['country_code'].upper(); name = item['name']
        if code not in codes: raise ValueError('Region references an absent country.')
        region_code = f"{code}-{item.get('state_code') or item.get('iso2') or ''}"[:32]
        candidates = region_by_name.get((code, name.casefold()), [])
        r = region_by_external.get(external_id) or region_by_code.get((code, region_code)) or (candidates[0] if len(candidates)==1 else None)
        if r is None:
            r = Region(country_code=code, name=name); db.add(r)
        r.external_id = external_id
        r.code = region_code
        region_ids[external_id] = r
    db.flush()
    # Only pre-existing starter/custom cities need alias matching. Later imports use stable provider IDs.
    custom = list(db.scalars(select(City).where(City.external_id.is_(None))))
    custom_map = {}
    for c in custom:
        for name in [c.name, *c.aliases.split('|')]:
            if name: custom_map[(c.country_code, c.region_id, name.casefold())] = c
    existing_external = set(db.scalars(select(City.external_id).where(City.external_id.is_not(None))))
    new = []; seen = set(); updated = 0
    for item in cities:
        external_id = int(item['id']); code = item['country_code'].upper(); name = str(item['name'])
        if external_id in seen: raise ValueError('Duplicate city ID in source.')
        seen.add(external_id)
        if code not in codes: raise ValueError('City references an absent country.')
        state_id = item.get('state_id')
        region = region_ids.get(int(state_id)) if state_id is not None else None
        if state_id is not None and (region is None or region.country_code != code):
            raise ValueError('City/state/country hierarchy mismatch in source.')
        local_region_id = region.id if region else None
        match = custom_map.get((code, local_region_id, name.casefold()))
        if match:
            match.external_id = external_id; updated += 1
        elif external_id not in existing_external:
            new.append({'name':name[:180], 'country_code':code, 'region_id':local_region_id, 'external_id':external_id, 'aliases':''})
        # Existing provider IDs are retained without automatic geopolitical renaming.
        # Review new labels before changing master data already attached to people.
        if len(new) >= 1000:
            db.execute(insert(City), new); new.clear()
    if new: db.execute(insert(City), new)
    db.flush()
    # Add common Indian spelling aliases without changing authoritative city labels.
    aliases = {'Bengaluru':'Bangalore','Bangalore':'Bengaluru','Gurugram':'Gurgaon','Gurgaon':'Gurugram',
               'Mumbai':'Bombay','Chennai':'Madras','Kolkata':'Calcutta','Hyderabad':'Hyderbad',
               'Mysuru':'Mysore','Mysore':'Mysuru','Kochi':'Cochin','Thiruvananthapuram':'Trivandrum'}
    for c in db.scalars(select(City).where(City.country_code=='IN', City.name.in_(aliases))):
        c.aliases = '|'.join(sorted(set(filter(None, [*c.aliases.split('|'), aliases[c.name]]))))
    ws = db.get(WorkspaceSettings, 1)
    counts = {label:db.scalar(select(func.count()).select_from(model)) for label,model in [('countries',Country),('regions',Region),('cities',City)]}
    ws.geo_manifest = {'level':'full-provider-import', 'full_geography_loaded':True, 'loaded_at':utcnow().isoformat(),
                       'provider_tag':manifest.get('tag'), 'attribution':ATTRIBUTION, 'source_hashes':manifest['files'],
                       'provider_city_count':len(cities), **counts,
                       'india_cities':db.scalar(select(func.count()).select_from(City).where(City.country_code=='IN')),
                       'note':'Community gazetteer, not a guarantee of every settlement. Custom additions are supported.'}
    return ws.geo_manifest
