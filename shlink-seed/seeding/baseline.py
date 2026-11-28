#!/usr/bin/env python3
"""Record what the freshly seeded service looks like through its REST API."""
import json
import os
import sys
import time

from api import Api
import shape

OUT = sys.argv[1]
keys = json.load(open(sys.argv[2]))
admin = Api(keys["admin"])
base = {"taken": int(time.time()), "keys": keys}

items = admin.pages("/short-urls", "shortUrls")
base["links"] = {shape.link_key(i): shape.link_shape(i) for i in items}
base["link_visits"] = {shape.link_key(i): i["visitsSummary"] for i in items}
assert len(base["links"]) == len(items), "duplicate link keys"

rules = {}
for i in items:
    if i.get("hasRedirectRules"):
        q = {"domain": i["domain"]} if i.get("domain") else None
        rules[shape.link_key(i)] = shape.rules_shape(admin.call("GET", "/short-urls/%s/redirect-rules" % i["shortCode"], query=q))
base["rules"] = rules

base["tags"] = {t["tag"]: t["shortUrlsCount"] for t in admin.pages("/tags/stats", "tags")}
d = admin.call("GET", "/domains")["domains"]
base["domains"] = {x["domain"]: [x["isDefault"], x["redirects"]] for x in d["data"]}
base["default_redirects"] = d["defaultRedirects"]

per_link = {}
for v in admin.pages("/visits/non-orphan", "visits", per_page=4000):
    per_link.setdefault(shape.visited_key(v), []).append(shape.visit_shape(v))
base["visits"] = {k: [len(rows), shape.digest(rows)] for k, rows in per_link.items()}
orphans = [shape.visit_shape(v) for v in admin.pages("/visits/orphan", "visits", per_page=4000)]
base["orphans"] = [len(orphans), shape.digest(orphans)]
base["totals"] = admin.call("GET", "/visits")["visits"]

# what each key is allowed to see
views = {}
for name in ("partner", "news"):
    views[name] = sorted(shape.link_key(i) for i in Api(keys[name]).pages("/short-urls", "shortUrls"))
for name in ("intern", "cms"):
    st, _ = Api(keys[name]).call("GET", "/short-urls", query={"itemsPerPage": 1}, raw=True)
    views[name] = st
base["views"] = views

json.dump(base, open(OUT, "w"), ensure_ascii=False)
print("baseline: %d links, %d clicks on %d links, %d stray requests, %d tags, %d domains" % (
    len(base["links"]), sum(v[0] for v in base["visits"].values()), len(base["visits"]), orphans and len(orphans),
    len(base["tags"]), len(base["domains"])))
