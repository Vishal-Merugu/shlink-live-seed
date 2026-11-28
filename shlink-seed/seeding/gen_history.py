#!/usr/bin/env python3
"""Write SQL that gives the seeded links a past: creation dates, clicks, places, stray requests.

argv: links.json  map.tsv (id<TAB>code<TAB>domain<TAB>long)  now-epoch
Dates are written the way the service stores them: local time of Europe/Berlin.
"""
import calendar
import datetime as dt
import json
import random
import sys

links = json.load(open(sys.argv[1]))
ids = {}
for line in open(sys.argv[2], encoding="utf-8"):
    p = line.rstrip("\n").split("\t")
    ids[(p[1], p[2])] = (int(p[0]), p[3])
now = int(sys.argv[3])
rnd = random.Random(424242)
DEFAULT = "go.harbor.test"


def last_sunday(year, month):
    d = calendar.monthrange(year, month)[1]
    while dt.date(year, month, d).weekday() != 6:
        d -= 1
    return dt.datetime(year, month, d, 1, 0, 0)


def berlin(epoch):
    u = dt.datetime(1970, 1, 1) + dt.timedelta(seconds=epoch)
    off = 2 if last_sunday(u.year, 3) <= u < last_sunday(u.year, 10) else 1
    return u + dt.timedelta(hours=off)


def stamp(days_ago_max, days_ago_min=1.0):
    """A local date string between the two ages, at a normal waking hour."""
    while True:
        e = now - int(rnd.uniform(days_ago_min, days_ago_max) * 86400)
        loc = berlin(e)
        if 6 <= loc.hour <= 22:
            return loc.strftime("%Y-%m-%d %H:%M:%S"), e


def q(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


UAS = [
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36", 0),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15", 0),
    ("Mozilla/5.0 (X11; Linux x86_64; rv:131.0) Gecko/20100101 Firefox/131.0", 0),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1", 0),
    ("Mozilla/5.0 (Linux; Android 14; SM-S921B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36", 0),
    ("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", 1),
    ("Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)", 1),
    ("facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)", 1),
]
REFS = ["", "", "https://www.harbor.test/", "https://news.harbor.test/archiv/2026-09", "https://t.co/Zq1x",
        "https://www.google.com/", "https://l.instagram.com/?u=hafen", "android-app://com.slack/",
        "https://www.harbor.test/suche?q=f%C3%A4hre+zeiten"]
PLACES = [("DE", "Germany", "Hamburg", "Hamburg", "Europe/Berlin", 53.55, 9.99),
          ("DE", "Germany", "Schleswig-Holstein", "Lübeck", "Europe/Berlin", 53.87, 10.69),
          ("DE", "Germany", "Bremen", "Bremerhaven", "Europe/Berlin", 53.54, 8.58),
          ("DK", "Denmark", "Hovedstaden", "København", "Europe/Copenhagen", 55.68, 12.57),
          ("FR", "France", "Île-de-France", "Paris", "Europe/Paris", 48.86, 2.35),
          ("ES", "Spain", "Andalucía", "Málaga", "Europe/Madrid", 36.72, -4.42),
          ("JP", "Japan", "Tōkyō", "東京", "Asia/Tokyo", 35.68, 139.69),
          ("CI", "Côte d'Ivoire", "Abidjan", "Abidjan", "Africa/Abidjan", 5.36, -4.01),
          ("US", "United States", "New York", "New York", "America/New_York", 40.71, -74.0),
          ("PL", "Poland", "Pomorskie", "Gdańsk", "Europe/Warsaw", 54.35, 18.65)]

out = sys.stdout
out.write("SET NAMES utf8mb4;\nSTART TRANSACTION;\n")

# creation dates: spread over the last 200 days
age = {}
for c in links:
    key = (c["code"], "" if c["dom"] == DEFAULT else c["dom"])
    sid, _ = ids[key]
    d = rnd.uniform(150, 200) if c["kind"] == "evergreen" else rnd.uniform(3, 190)
    s, _e = stamp(d + 0.5, d)
    age[sid] = d
    out.write("UPDATE short_urls SET date_created=%s WHERE id=%d;\n" % (q(s), sid))

# places
N_LOC = 240
rows = []
for i in range(N_LOC):
    p = PLACES[i % len(PLACES)]
    rows.append("(%s,%s,%s,%s,%s,%r,%r,0)" % (q(p[0]), q(p[1]), q(p[2]), q(p[3]), q(p[4]),
                                              round(p[5] + rnd.uniform(-0.2, 0.2), 4),
                                              round(p[6] + rnd.uniform(-0.2, 0.2), 4)))
out.write("INSERT INTO visit_locations (country_code,country_name,region_name,city_name,timezone,lat,lon,is_empty) VALUES\n"
          + ",\n".join(rows) + ";\n")

# clicks
weights = []
for c in links:
    key = (c["code"], "" if c["dom"] == DEFAULT else c["dom"])
    sid, long_url = ids[key]
    w = {"evergreen": 60, "case": 12, "promo": 8, "docs": 5, "cms": 3, "intern": 2}.get(c["kind"], 6)
    w *= rnd.choice([0, 1, 1, 2, 3, 5]) if c["kind"] != "evergreen" else 1
    if c["limited"]:
        w = min(w, 4)
    weights.append((sid, c, long_url, w))
total_w = sum(w for *_x, w in weights)
TOTAL = 24000
batch = []


def flush():
    if batch:
        out.write("INSERT INTO visits (referer,`date`,remote_addr,user_agent,visited_url,type,potential_bot,redirect_url,short_url_id,visit_location_id) VALUES\n"
                  + ",\n".join(batch) + ";\n")
        del batch[:]


for sid, c, long_url, w in weights:
    k = int(TOTAL * w / total_w)
    for _ in range(k):
        ua, bot = rnd.choice(UAS[:5]) if rnd.random() > 0.08 else rnd.choice(UAS[5:])
        s, _e = stamp(max(age[sid] - 0.2, 1.5))
        loc = rnd.randint(1, N_LOC) if rnd.random() < 0.7 else None
        batch.append("(%s,%s,%s,%s,%s,'valid_short_url',%d,%s,%d,%s)" % (
            q(rnd.choice(REFS)), q(s), q("%d.%d.%d.0" % (rnd.randint(20, 210), rnd.randint(0, 255), rnd.randint(0, 255))),
            q(ua), q("http://%s/%s" % (c["dom"], c["code"])), bot, q(long_url), sid, loc if loc else "NULL"))
        if len(batch) >= 800:
            flush()
flush()

# requests that hit nothing
STRAY = [("base_url", "http://go.harbor.test/"), ("invalid_short_url", "http://go.harbor.test/sommerfest25"),
         ("regular_404", "http://go.harbor.test/wp-login.php"), ("invalid_short_url", "http://promo.harbor.test/rabatt"),
         ("regular_404", "http://go.harbor.test/.env"), ("base_url", "http://docs.harbor.test/")]
for _ in range(700):
    typ, url = rnd.choice(STRAY)
    ua, bot = rnd.choice(UAS)
    s, _e = stamp(120)
    batch.append("(%s,%s,%s,%s,%s,%s,%d,NULL,NULL,NULL)" % (
        q(rnd.choice(REFS)), q(s), q("%d.%d.%d.0" % (rnd.randint(20, 210), rnd.randint(0, 255), rnd.randint(0, 255))),
        q(ua), q(url), q(typ), bot))
flush()

out.write("""DELETE FROM short_url_visits_counts;
INSERT INTO short_url_visits_counts (short_url_id, potential_bot, slot_id, count)
  SELECT short_url_id, potential_bot, 1 + (short_url_id % 7), COUNT(*) FROM visits WHERE short_url_id IS NOT NULL GROUP BY short_url_id, potential_bot;
DELETE FROM orphan_visits_counts;
INSERT INTO orphan_visits_counts (potential_bot, slot_id, count)
  SELECT potential_bot, 3, COUNT(*) FROM visits WHERE short_url_id IS NULL GROUP BY potential_bot;
COMMIT;
""")
