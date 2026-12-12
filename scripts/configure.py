#!/usr/bin/env python3
"""Generate an initial deployment configuration; never overwrite an existing installation."""
import argparse, base64, ipaddress, os, re, secrets
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--development', action='store_true')
    mode.add_argument('--production', action='store_true')
    parser.add_argument('--hostname', help='Production DNS hostname, without a scheme or path')
    parser.add_argument('--email', help='Production TLS certificate contact')
    parser.add_argument('--starter-geography', action='store_true', help='Development-only reduced city dataset')
    args = parser.parse_args()
    path = ROOT / '.env'
    if path.exists():
        parser.error('.env already exists. Do not regenerate database passwords on an existing volume. Follow the rotation runbook.')
    if args.production:
        if not args.hostname or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?', args.hostname):
            parser.error('Production requires a valid --hostname such as resumes.example.com.')
        if not args.email or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', args.email):
            parser.error('Production requires a valid --email.')
        if args.starter_geography:
            parser.error('The reduced starter gazetteer is development-only; production loads the full provider dataset.')
    data = dict(line.split('=', 1) for line in (ROOT / '.env.example').read_text().splitlines() if line and not line.startswith('#'))
    for key in ['SECRET_KEY', 'PG_ROOT_PASSWORD', 'PG_OWNER_PASSWORD', 'PG_APP_PASSWORD', 'METRICS_TOKEN']:
        data[key] = secrets.token_urlsafe(48)
    data['ENCRYPTION_KEY'] = base64.urlsafe_b64encode(os.urandom(32)).decode()
    if args.production:
        host = args.hostname.lower()
        data.update(APP_ENV='production', BASE_URL='https://' + host, ALLOWED_HOSTS=host+',localhost,127.0.0.1',
                    CADDY_SITE=host, TLS_EMAIL=args.email, BIND_IP='0.0.0.0', HTTP_PORT='80', HTTPS_PORT='443')
    if args.starter_geography:
        data['GEO_MODE'] = 'starter'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write('# Generated secrets. Keep this file private and outside source control.\n')
        f.write('\n'.join(f'{k}={v}' for k,v in data.items()) + '\n')
    print('Created .env with private permissions. Review network/image settings, then run docker compose up -d --build.')
    print('No user account or default administrator password was created.')

if __name__ == '__main__':
    main()
