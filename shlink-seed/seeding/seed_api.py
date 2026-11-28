#!/usr/bin/env python3
"""Fill a fresh instance with links, tags, domains and redirect rules through the REST API."""
import json
import os
import random
import sys

from api import Api

rnd = random.Random(20261127)
admin = Api(os.environ["ADMIN_KEY"])
partner = Api(os.environ["PARTNER_KEY"])
intern = Api(os.environ["INTERN_KEY"])
cms = Api(os.environ["CMS_KEY"])
OUT = sys.argv[1]

DEFAULT, PROMO, DOCS = "go.harbor.test", "promo.harbor.test", "docs.harbor.test"
# tags and the two extra domains already exist (setup puts them in place first)
TAGS = ["harbour", "ferries", "sale-now", "über-uns", "café", "été-2026", "press", "jobs", "b2b", "winter",
        "summer", "events", "tickets", "🔥-deals", "partners", "docs", "howto", "legal", "status", "social",
        "print", "qr", "radio", "archive"]
WORDS = ["anchor", "berth", "cargo", "dock", "ebb", "ferry", "gull", "harbor", "isle", "jetty", "keel", "lagoon",
         "mast", "net", "oar", "pier", "quay", "reef", "sail", "tide", "wharf", "yard", "buoy", "crane", "deck"]
TITLES = [None, "Fahrplan Herbst", "Summer sale ☀️", "Menú del día", "Crème brûlée & co.", "Über uns",
          "Tickets — early bird", "日本語のページ", "Q&A <harbour>", "Preisliste 2026 (€)", "🎟 Hafenfest", None]

created = []  # creation order


def long_url(i, kind):
    base = "https://www.harbor.test/%s/%s-%d" % (kind, rnd.choice(WORDS), i)
    if kind == "evergreen":
        return base
    r = rnd.random()
    if r < 0.15:
        return base + "?utm_source=flyer&utm_campaign=h%C3%A4fen&ref=" + "x" * rnd.randint(10, 40)
    if r < 0.22:
        return base + "?q=" + "+".join(rnd.choice(WORDS) for _ in range(120)) + "#abschnitt-2"
    if r < 0.30:
        return "https://www.harbor.test/straße/%s/übersicht-%d" % (rnd.choice(WORDS), i)
    return base


def sq(v):
    return "'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'"


fixups = ["SET NAMES utf8mb4;"]


def make(api, domain, i, kind, slug=None, plain=False, **extra):
    """Links on the extra domains are created on the main one and moved afterwards
    (this build answers 500 to a REST call that names a domain)."""
    body = {"longUrl": long_url(i, kind), "findIfExists": False}
    final_slug = slug
    if domain != DEFAULT and slug:
        slug = "zz-move-%d" % i
    if slug:
        body["customSlug"] = slug
    if not plain:
        body["tags"] = rnd.sample(TAGS, rnd.choice([0, 1, 1, 2, 2, 3]))
        title = rnd.choice(TITLES)
        if title:
            body["title"] = title
        r = rnd.random()
        if r < 0.06:
            body["validSince"] = "2026-0%d-01T08:00:00+02:00" % rnd.randint(4, 9)
        elif r < 0.12:
            body["validUntil"] = "2027-0%d-15T23:59:59+01:00" % rnd.randint(1, 9)
        elif r < 0.16:
            body["validUntil"] = "2026-0%d-20T18:00:00+02:00" % rnd.randint(5, 9)
        elif r < 0.20:
            body["maxVisits"] = rnd.choice([50, 200, 1000])
        if rnd.random() < 0.15:
            body["crawlable"] = True
        if rnd.random() < 0.12:
            body["forwardQuery"] = False
    else:
        body["tags"] = ["archive"]
    body.update(extra)
    d = (admin if domain != DEFAULT else api).call("POST", "/short-urls", body)
    code = d["shortCode"]
    if domain != DEFAULT:
        code = final_slug or code
        owner = "(SELECT id FROM api_keys WHERE name='promo-partner')" if api is partner else "author_api_key_id"
        fixups.append("UPDATE short_urls SET short_code=%s, domain_id=(SELECT id FROM domains WHERE authority=%s), "
                      "author_api_key_id=%s WHERE short_code=%s AND domain_id IS NULL;"
                      % (sq(code), sq(domain), owner, sq(d["shortCode"])))
    created.append({"code": code, "dom": domain, "long": d["longUrl"], "kind": kind, "made_as": d["shortCode"],
                    "limited": bool(d["meta"]["validUntil"] or d["meta"]["maxVisits"] or d["meta"]["validSince"])})
    return d


n = 0
# long-lived links people keep clicking
for slug in ["timetable", "menu-today", "tickets", "jobs", "contact", "map", "webcam", "press-kit", "lost-found",
             "newsletter-signup"]:
    n += 1
    make(admin, DEFAULT, n, "evergreen", slug=slug, plain=True)
# same word, different capitals, different targets
for slug in ["Promo", "promo", "PROMO", "Menu", "menu", "QR1", "qr1"]:
    n += 1
    make(admin, DEFAULT, n, "case", slug=slug)
for i in range(110):
    n += 1
    slug = None
    if rnd.random() < 0.4:
        slug = "%s-%s-%d" % (rnd.choice(WORDS), rnd.choice(WORDS), i)
    make(admin, DEFAULT, n, "page", slug=slug)
for slug in ["promo", "summer", "winter", "menu"]:
    n += 1
    make(partner, PROMO, n, "promo", slug=slug)
for i in range(46):
    n += 1
    make(partner, PROMO, n, "promo", slug=("deal-%d" % i) if i % 2 else None)
for i in range(30):
    n += 1
    make(admin, DOCS, n, "docs", slug=("guide-%d" % i) if i % 3 == 0 else None)
for i in range(15):
    n += 1
    make(intern, DEFAULT, n, "intern")
for i in range(20):
    n += 1
    make(cms, DEFAULT, n, "cms", slug="cms-%d" % i)

# redirect rules on a dozen ordinary links
plain_pages = [c for c in created if c["kind"] in ("page", "docs") and not c["limited"]]
for c in rnd.sample(plain_pages, 12):
    rules = [
        {"longUrl": c["long"] + ("&" if "?" in c["long"] else "?") + "app=1",
         "conditions": [{"type": "device", "matchValue": "android", "matchKey": None}]},
        {"longUrl": "https://www.harbor.test/fr/" + c["code"],
         "conditions": [{"type": "language", "matchValue": "fr", "matchKey": None},
                        {"type": "query-param", "matchKey": "src", "matchValue": "affiche"}]},
    ]
    if rnd.random() < 0.5:
        rules.append({"longUrl": "https://www.harbor.test/ios/" + c["code"],
                      "conditions": [{"type": "device", "matchValue": "ios", "matchKey": None}]})
    admin.call("POST", "/short-urls/%s/redirect-rules" % c["made_as"], {"redirectRules": rules})
    c["rules"] = True

fixups.append("UPDATE domains SET base_url_redirect='https://www.harbor.test/angebote', "
               "regular_not_found_redirect='https://www.harbor.test/angebote/nicht-gefunden?von={ORIGINAL_PATH}', "
               "invalid_short_url_redirect='https://www.harbor.test/angebote/abgelaufen' WHERE authority='promo.harbor.test';")
fixups.append("UPDATE domains SET base_url_redirect='https://www.harbor.test/hilfe', "
               "invalid_short_url_redirect='https://www.harbor.test/hilfe/suche' WHERE authority='docs.harbor.test';")
with open(sys.argv[2], "w", encoding="utf-8") as fh:
    fh.write("\n".join(fixups) + "\n")

with open(OUT, "w") as fh:
    json.dump(created, fh, ensure_ascii=False)
print("seeded %d links" % len(created))
