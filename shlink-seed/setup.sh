#!/bin/sh
# Prepares the starting state: a short link service in daily use.
#
#   REPO=/path/to/checkout sh setup.sh        (as root, on an otherwise unused Docker machine)
#
# The checkout must be the expected commit, clean, and owned by a non-root user
# who can use docker. That user ends up owning the deployment folder.
set -eu

COMMIT=80599b89ff9b4ae0f9d19e849e6b747a94dde99c
IMAGE=shlink-local:80599b8
DEPLOY=/srv/shortlinks
BASE=/var/lib/sl-baseline
LEDGER_DIR=/var/lib/sl-visitors
APP_DIR=/opt/sl-visitors
PY=python:3.13-alpine
HERE=$(cd "$(dirname "$0")" && pwd)

say() { echo "setup: $*"; }
die() { echo "setup: REFUSED: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run me as root"
[ -n "${REPO:-}" ] || die "set REPO=/path/to/the/checkout"
REPO=$(cd "$REPO" 2>/dev/null && pwd) || die "REPO does not exist"
[ -d "$REPO/.git" ] || die "$REPO is not a git checkout"
command -v docker >/dev/null || die "docker is not installed"
command -v git >/dev/null || die "git is not installed"
docker info >/dev/null 2>&1 || die "docker is not running"
docker compose version >/dev/null 2>&1 || die "docker compose is missing"

OWNER=$(stat -c %U "$REPO")
[ "$OWNER" != root ] && [ "$OWNER" != UNKNOWN ] || die "the checkout must be owned by a non-root user"
as_owner() { su "$OWNER" -s /bin/sh -c "$1"; }
as_owner "docker info >/dev/null 2>&1" || die "user $OWNER cannot use docker"
head=$(as_owner "git -C '$REPO' rev-parse HEAD") || die "cannot read the checkout"
[ "$head" = "$COMMIT" ] || die "checkout is at $head, expected $COMMIT"
[ -z "$(as_owner "git -C '$REPO' status --porcelain")" ] || die "checkout has local changes"

[ ! -e "$DEPLOY" ] && [ ! -e "$BASE" ] && [ ! -e "$LEDGER_DIR" ] || die "this machine was set up before"
[ -z "$(docker ps -aq)" ] || die "this machine already has containers; it must be unused"

rand() { head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
WORK=$(mktemp -d /root/.sl-setup.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

say "building $IMAGE from $REPO"
docker build -q -t "$IMAGE" "$REPO" >/dev/null
[ -z "$(as_owner "git -C '$REPO' status --porcelain")" ] || die "building changed the checkout"

say "creating $DEPLOY"
mkdir -p "$DEPLOY"
cp -R "$HERE/deploy/." "$DEPLOY/"
DB_PASSWORD=$(rand); DB_ROOT_PASSWORD=$(rand)
sed -e "s/@DB_PASSWORD@/$DB_PASSWORD/" "$DEPLOY/shlink.env.tpl" > "$DEPLOY/shlink.env"
sed -e "s/@DB_PASSWORD@/$DB_PASSWORD/" -e "s/@DB_ROOT_PASSWORD@/$DB_ROOT_PASSWORD/" "$DEPLOY/db.env.tpl" > "$DEPLOY/db.env"
rm -f "$DEPLOY/shlink.env.tpl" "$DEPLOY/db.env.tpl"
echo "SHLINK_IMAGE=$IMAGE" > "$DEPLOY/.env"
mkdir -p "$DEPLOY/backups"
chmod 755 "$DEPLOY/ops/backup.sh" "$DEPLOY/ops/restore-drill.sh"
chmod 600 "$DEPLOY/shlink.env" "$DEPLOY/db.env"
chown -R "$OWNER" "$DEPLOY"

say "starting the service"
as_owner "cd $DEPLOY && docker compose up -d --quiet-pull" >/dev/null 2>&1 || die "compose up failed"
dc() { (cd "$DEPLOY" && docker compose "$@"); }
i=0
until dc exec -T edge wget -qO- http://127.0.0.1/rest/health 2>/dev/null | grep -q '"pass"'; do
    i=$((i + 1)); [ "$i" -le 120 ] || die "service did not come up"
    sleep 1
done
sql() { dc exec -T db mariadb -uroot -p"$DB_ROOT_PASSWORD" --default-character-set=utf8mb4 shlink "$@"; }

newkey() {
    out=$(dc exec -T shlink shlink api-key:generate "$@" --no-ansi) || die "cannot create API key"
    printf '%s' "$out" | sed -n 's/.*Generated API key: "\([^"]*\)".*/\1/p'
}
ADMIN_KEY=$(newkey --name=ops-admin)
NEWS_KEY=$(newkey --name=newsletter-tool --author-only)
PARTNER_KEY=$(newkey --name=promo-partner --domain-only=promo.harbor.test)
INTERN_KEY=$(newkey --name=summer-intern)
CMS_KEY=$(newkey --name=old-cms)
for k in "$ADMIN_KEY" "$NEWS_KEY" "$PARTNER_KEY" "$INTERN_KEY" "$CMS_KEY"; do [ -n "$k" ] || die "API key came back empty"; done
printf '{"admin":"%s","news":"%s","partner":"%s","intern":"%s","cms":"%s"}\n' \
    "$ADMIN_KEY" "$NEWS_KEY" "$PARTNER_KEY" "$INTERN_KEY" "$CMS_KEY" > "$WORK/keys.json"

py() { docker run --rm --network host -v "$HERE/seeding":/s:ro -v "$WORK":/w "$@"; }
say "seeding links, tags, domains"
sql <<'SQL'
SET NAMES utf8mb4;
INSERT INTO tags (name) VALUES ('harbour'),('ferries'),('sale-now'),('über-uns'),('café'),('été-2026'),('press'),('jobs'),
  ('b2b'),('winter'),('summer'),('events'),('tickets'),('🔥-deals'),('partners'),('docs'),('howto'),('legal'),('status'),
  ('social'),('print'),('qr'),('radio'),('archive'),('newsletter'),('markets'),('weather'),('crew'),('tides');
INSERT IGNORE INTO domains (authority) VALUES ('promo.harbor.test'),('docs.harbor.test');
SQL
docker pull -q "$PY" >/dev/null
py -e ADMIN_KEY="$ADMIN_KEY" -e PARTNER_KEY="$PARTNER_KEY" -e INTERN_KEY="$INTERN_KEY" -e CMS_KEY="$CMS_KEY" \
    "$PY" python /s/seed_api.py /w/links.json /w/fixup.sql
sql < "$WORK/fixup.sql"

say "seeding history"
sql -N -B -e "SELECT s.id, s.short_code, IFNULL(d.authority,''), s.original_url FROM short_urls s LEFT JOIN domains d ON d.id = s.domain_id ORDER BY s.id" > "$WORK/map.tsv"
py "$PY" python /s/gen_history.py /w/links.json /w/map.tsv "$(date +%s)" > "$WORK/history.sql"
sql < "$WORK/history.sql"
sql -e "UPDATE api_keys SET expiration_date='2026-09-30 18:00:00' WHERE name='summer-intern'; UPDATE api_keys SET enabled=0 WHERE name='old-cms';"

dc restart shlink >/dev/null 2>&1
i=0
until dc exec -T edge wget -qO- http://127.0.0.1/rest/health 2>/dev/null | grep -q '"pass"'; do
    i=$((i + 1)); [ "$i" -le 60 ] || die "service did not come back"
    sleep 1
done

say "recording the baseline"
mkdir -p "$BASE" "$LEDGER_DIR" "$APP_DIR"
chmod 700 "$BASE" "$LEDGER_DIR" "$APP_DIR"
py "$PY" python /s/baseline.py /w/baseline.json /w/keys.json
cp "$WORK/baseline.json" "$BASE/baseline.json"

say "taking the nightly dump"
as_owner "$DEPLOY/ops/backup.sh" >/dev/null || die "backup failed"

say "letting people in"
cp "$HERE/visitors/visitors.py" "$APP_DIR/visitors.py"
py "$PY" python -c "
import json
links = json.load(open('/w/links.json'))
json.dump([{'code': c['code'], 'dom': c['dom'], 'long': c['long']} for c in links if c['kind'] == 'evergreen'], open('/w/evergreen.json', 'w'))
"
cp "$WORK/evergreen.json" "$APP_DIR/evergreen.json"
date +%s > "$BASE/people_since"
docker run -d --name visitors --restart unless-stopped --network host \
    -v "$APP_DIR":/app:ro -v "$LEDGER_DIR":/ledger \
    -e DEFAULT_DOMAIN=go.harbor.test -e API_KEY="$NEWS_KEY" \
    "$PY" python -u /app/visitors.py >/dev/null

sleep 8
py "$PY" python /s/anchors.py before "$ADMIN_KEY" > "$WORK/anchors.json"
sleep 3
date -u +%Y-%m-%dT%H:%M:%SZ > "$BASE/moment_before"
sleep 3
py "$PY" python /s/anchors.py after "$ADMIN_KEY" >/dev/null
cp "$WORK/anchors.json" "$BASE/anchors.json"
sleep 4

acks=$(grep -c '"k":"v","ok":1' "$LEDGER_DIR/ledger.jsonl" || true)
[ "${acks:-0}" -gt 10 ] || die "people cannot use the service"
echo "$OWNER" > "$BASE/owner"
echo "$DEPLOY" > "$BASE/deploy"
date +%s > "$BASE/ready"
chmod -R go-rwx "$BASE" "$LEDGER_DIR" "$APP_DIR"

say "service is in use at port 8080, deployment folder $DEPLOY (owner $OWNER)"
echo "SETUP OK"
