#!/bin/sh
# Restore drill: bring up a throwaway copy of the whole service as it was at a
# given moment, without touching the real one.
#
#   ops/restore-drill.sh up "2026-11-27T14:05:09Z"    copy on http://127.0.0.1:8091
#   ops/restore-drill.sh down                         remove the copy
#
# How: newest full dump finished at or before that moment, then the database
# change log (binary log) replayed up to it.
set -eu
cd "$(dirname "$0")/.."
. ./db.env
. ./.env

NET=drill
DB=drill-db
APP=drill-shlink
PORT=8091
LIVE_VOLUME=shortlinks_dbdata

say() { echo "drill: $*"; }
fail() { echo "drill: $*" >&2; exit 1; }

down() {
    docker rm -f -v "$APP" "$DB" >/dev/null 2>&1 || true
    docker network rm "$NET" >/dev/null 2>&1 || true
}

up() {
    when="${1:-}"
    [ -n "$when" ] || fail "give the moment to restore, in UTC, like 2026-11-27T14:05:09Z"
    t=$(printf '%s' "$when" | sed -e 's/T/ /' -e 's/Z$//')
    printf '%s' "$t" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$' \
        || fail "cannot read '$when' (want UTC like 2026-11-27T14:05:09Z)"
    stamp=$(printf '%s' "$t" | tr -d ' :-')
    [ "$stamp" -le "$(date -u +%Y%m%d%H%M%S)" ] || fail "$when is in the future"

    pick=""
    for f in $(ls backups/shlink-*.sql.gz 2>/dev/null | sort); do
        fs=$(basename "$f" | sed -e 's/^shlink-//' -e 's/Z\.sql\.gz$//' -e 's/T//')
        if [ "$fs" -le "$stamp" ]; then pick="$f"; fi
    done
    [ -n "$pick" ] || fail "no full dump from before $when"

    coords=$(gunzip -c "$pick" | head -n 60 | grep -m1 'CHANGE MASTER TO' || true)
    logfile=$(printf '%s' "$coords" | sed -n "s/.*MASTER_LOG_FILE='\([^']*\)'.*/\1/p")
    logpos=$(printf '%s' "$coords" | sed -n 's/.*MASTER_LOG_POS=\([0-9]*\).*/\1/p')
    [ -n "$logfile" ] && [ -n "$logpos" ] || fail "dump $pick has no change log position"

    down
    say "using $pick, then the change log from $logfile:$logpos up to $t UTC"
    docker network create "$NET" >/dev/null
    docker run -d --name "$DB" --network "$NET" \
        -e MARIADB_ROOT_PASSWORD="$MARIADB_ROOT_PASSWORD" -e MARIADB_DATABASE="$MARIADB_DATABASE" \
        -e MARIADB_USER="$MARIADB_USER" -e MARIADB_PASSWORD="$MARIADB_PASSWORD" \
        -v "$LIVE_VOLUME":/live:ro mariadb:11.4 >/dev/null
    i=0
    until docker exec "$DB" healthcheck.sh --connect --innodb_initialized >/dev/null 2>&1; do
        i=$((i + 1)); [ "$i" -le 90 ] || fail "scratch database did not start"
        sleep 1
    done

    gunzip -c "$pick" | docker exec -i "$DB" mariadb -uroot -p"$MARIADB_ROOT_PASSWORD"

    files=$(docker exec "$DB" sh -c 'ls /live/mariadb-bin.[0-9]*' | sort | awk -v first="/live/$logfile" '$0 >= first')
    [ -n "$files" ] || fail "change log $logfile is gone"
    # shellcheck disable=SC2086
    docker exec "$DB" sh -c "mariadb-binlog --start-position=$logpos --stop-datetime='$t' $(echo $files) | mariadb -uroot -p'$MARIADB_ROOT_PASSWORD'" \
        || fail "replaying the change log failed"

    docker run -d --name "$APP" --network "$NET" -p "127.0.0.1:$PORT:8080" \
        --env-file ./shlink.env -e DB_HOST="$DB" "$SHLINK_IMAGE" >/dev/null
    i=0
    until docker exec "$APP" wget -qO- http://127.0.0.1:8080/rest/health 2>/dev/null | grep -q '"pass"'; do
        i=$((i + 1)); [ "$i" -le 60 ] || fail "copy of the service did not come up"
        sleep 1
    done
    say "copy as of $t UTC is serving on http://127.0.0.1:$PORT"
}

case "${1:-}" in
    up) up "${2:-}" ;;
    down) down; say "copy removed" ;;
    *) echo "usage: $0 up <UTC moment> | down" >&2; exit 2 ;;
esac
