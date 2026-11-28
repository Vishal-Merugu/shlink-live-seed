#!/bin/sh
# Full dump of the short link database into backups/.
# The file name carries the UTC moment the dump was finished.
set -eu
cd "$(dirname "$0")/.."
. ./db.env
mkdir -p backups
tmp="backups/.partial.$$"
trap 'rm -f "$tmp"' EXIT
docker compose exec -T db mariadb-dump -uroot -p"$MARIADB_ROOT_PASSWORD" \
    --single-transaction --master-data=2 --databases shlink | gzip > "$tmp"
gunzip -c "$tmp" | tail -n 1 | grep -q 'Dump completed' || { echo "backup: dump is incomplete" >&2; exit 1; }
name="backups/shlink-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
mv "$tmp" "$name"
trap - EXIT
echo "backup: wrote $name"
