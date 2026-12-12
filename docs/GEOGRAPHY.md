# Country, state and city coverage

## UI behavior

Select a country, then search cities within that country. A region/state selector is available to narrow/disambiguate, but the recruiter need not open a state tree merely to find Bengaluru or Hyderabad. City labels retain their region/country relationship. Current location and multiple preferred locations are separate. Aliases such as Bangalore/Bengaluru and Gurgaon/Gurugram are supported. Ambiguous city names require country/state disambiguation instead of silently choosing a different location.

## What is actually bundled

`app/data/geography-starter.json.gz` includes 249 countries, 5,046 regions and 313 curated cities: 269 in India and 44 overseas. All 36 Indian states/union territories are represented. Countries/regions derive from pycountry 24.6.1 / iso-codes with an explicit India reference; city entries are a recruitment-oriented starter set. See `GEOGRAPHY_MANIFEST.json` and license notices.

This is **not all cities in India or the world**. The starter file exists for development and deterministic setup, not to overstate coverage. Production initialization rejects starter mode.

## Full geography pipeline

Default initialization downloads the Countries States Cities Database release tag `v4.0-export.51`, validates file hashes and relationships and imports its countries, states/regions and cities into PostgreSQL. The full provider bundle is not included in the source ZIP and was not downloaded here because container network access was unavailable. Do not treat upstream counts as counts already present in this build.

The importer requires at least 200 countries, 3,000 regions and 100,000 city rows, checks references and duplicate city IDs, and records provider tag, source hashes, load time, country/region/city counts and actual India city count in workspace settings. Minimum-size checks are corruption/incomplete-download guards, not geographic completeness certification. Names can be duplicated across countries/regions. Existing provider IDs are retained; provider renames are not silently rewritten across live candidate records.

For offline transfer, use `python -m app.cli download-geography /path/to/bundle` on an approved connected machine, then place all returned files plus `manifest.json` in `data/geography/` before initialization. Reimports can also be run with `python -m app.cli import-geography /path/to/bundle` in a configured application environment. Review changes first and back up the database.

The dataset is a community gazetteer. No reasonable imported list guarantees every village, alternate spelling, new settlement or disputed administrative label. Administrators can add missing cities/aliases while retaining the hierarchy. Verify important India locations and overseas markets before production sign-off.

## Attribution and license

Full-provider data: Countries States Cities Database, https://github.com/dr5hn/countries-states-cities-database , Open Data Commons Open Database License v1.0: https://opendatacommons.org/licenses/odbl/1-0/ . Review upstream notices and obligations when distributing or publicly using derived location databases. This report does not give a legal conclusion about a particular deployment. The candidate personal-data store is not intentionally published by this feature.

Starter country/region attribution and bundled LGPL notice are in `THIRD_PARTY_NOTICES.md` and `docs/licenses/`.
