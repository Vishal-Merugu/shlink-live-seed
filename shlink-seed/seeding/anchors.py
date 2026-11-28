#!/usr/bin/env python3
"""A few ordinary edits by staff around a known moment (used to prove restores later).

  anchors.py before KEY   -> creates three links, prints what exists now
  anchors.py after KEY    -> removes one, changes one, adds one
"""
import json
import sys

from api import Api

admin = Api(sys.argv[2])
if sys.argv[1] == "before":
    made = {}
    for slug, url in (("hafenfest-2026", "https://www.harbor.test/events/hafenfest-2026"),
                      ("lotsen-info", "https://www.harbor.test/crew/lotsen"),
                      ("fahrplan-winter", "https://www.harbor.test/ferries/fahrplan-herbst")):
        d = admin.call("POST", "/short-urls", {"longUrl": url, "customSlug": slug, "tags": ["events"]})
        made[d["shortCode"]] = d["longUrl"]
    print(json.dumps({"present": made, "absent": ["eisbahn"]}))
else:
    admin.call("DELETE", "/short-urls/lotsen-info")
    admin.call("PATCH", "/short-urls/fahrplan-winter", {"longUrl": "https://www.harbor.test/ferries/fahrplan-winter"})
    admin.call("POST", "/short-urls", {"longUrl": "https://www.harbor.test/events/eisbahn", "customSlug": "eisbahn",
                                       "tags": ["events", "winter"]})
    print("ok")
