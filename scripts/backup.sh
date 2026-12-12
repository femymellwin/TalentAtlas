#!/usr/bin/env bash
# Usage: bash scripts/backup.sh YOUR_GPG_RECIPIENT [output-directory]
set -euo pipefail
cd "$(dirname "$0")/.."
recipient=${1:?Pass a GPG recipient with a public key already imported on this VM}
directory=${2:-backups}
command -v gpg >/dev/null
umask 077
mkdir -p "$directory"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
target="$directory/talent-atlas-$stamp.dump.gpg"
partial="$target.partial"
trap 'rm -f "$partial"' EXIT
docker compose exec -T db sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" -d talent_atlas --format=custom'   | gpg --batch --yes --encrypt --recipient "$recipient" --output "$partial"
test -s "$partial"
mv "$partial" "$target"
if command -v sha256sum >/dev/null; then sha256sum "$target" > "$target.sha256"; else shasum -a 256 "$target" > "$target.sha256"; fi
printf 'Encrypted database backup: %s\n' "$target"
printf 'Also escrow .env / encryption keys separately. Verify restoration, not only the checksum.\n'
