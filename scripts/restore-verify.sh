#!/usr/bin/env bash
# Restore into a NEW isolated database, never the live application database.
set -euo pipefail
cd "$(dirname "$0")/.."
archive=${1:?Pass the encrypted .dump.gpg archive}
target=${2:?Pass a NEW database name beginning atlas_restore_}
case "$target" in atlas_restore_*) ;; *) echo 'Database name must begin atlas_restore_'; exit 2;; esac
case "$target" in *[!a-z0-9_]*) echo 'Use lowercase letters, digits and underscore only'; exit 2;; esac
command -v gpg >/dev/null
printf 'Restore %s into new isolated database %s? Type RESTORE: ' "$archive" "$target"
read -r confirmation
[ "$confirmation" = RESTORE ] || exit 1
docker compose exec -T db createdb -U atlas_root --owner=atlas_owner "$target"
gpg --quiet --decrypt "$archive" | docker compose exec -T db pg_restore -U atlas_root --dbname="$target" --exit-on-error
docker compose exec -T db psql -U atlas_root -d "$target" -v ON_ERROR_STOP=1 -c   'SELECT (SELECT count(*) FROM candidates) AS candidates, (SELECT count(*) FROM resumes) AS resumes, (SELECT count(*) FROM users) AS users;'
printf 'Restored to %s. Verify hashes, permissions, migrations and representative searches before a planned cutover.\n' "$target"
printf 'The application still uses talent_atlas. The restored copy contains personal information; restrict and remove it after verification.\n'
