"""Turn what the REST API returns into plain comparable values.

Used once at setup time (baseline) and again by anything that wants to compare
the service with that baseline, so both sides are normalised the same way.
"""
import datetime as dt
import hashlib
import json

DEFAULT = "go.harbor.test"


def instant(s):
    """ISO date with offset -> epoch seconds (None stays None)."""
    if s is None:
        return None
    return int(dt.datetime.fromisoformat(s).timestamp())


def link_key(item):
    return "%s|%s" % (item.get("domain") or DEFAULT, item["shortCode"])


def link_shape(item):
    return {
        "longUrl": item["longUrl"],
        "created": instant(item["dateCreated"]),
        "tags": sorted(item.get("tags") or []),
        "title": item.get("title"),
        "validSince": instant(item["meta"].get("validSince")),
        "validUntil": instant(item["meta"].get("validUntil")),
        "maxVisits": item["meta"].get("maxVisits"),
        "crawlable": bool(item.get("crawlable")),
        "forwardQuery": bool(item.get("forwardQuery")),
        "hasRedirectRules": bool(item.get("hasRedirectRules")),
    }


def rules_shape(payload):
    out = []
    for r in payload.get("redirectRules", []):
        conds = sorted([c["type"], c.get("matchKey"), c.get("matchValue")] for c in r["conditions"])
        out.append([r["priority"], r["longUrl"], [list(map(lambda v: v if v is not None else "", c)) for c in conds]])
    return sorted(out, key=lambda r: r[0])


def visit_shape(v):
    loc = v.get("visitLocation") or {}
    return [instant(v["date"]), v.get("referer") or "", v.get("userAgent") or "", bool(v.get("potentialBot")),
            v.get("visitedUrl") or "", v.get("redirectUrl") or "", v.get("type") or "",
            loc.get("countryCode") or "", loc.get("countryName") or "", loc.get("regionName") or "",
            loc.get("cityName") or "", loc.get("timezone") or "",
            round(float(loc.get("latitude") or 0), 3), round(float(loc.get("longitude") or 0), 3)]


def visited_key(v):
    """http://domain/code -> 'domain|code' (None for anything else)."""
    u = v.get("visitedUrl") or ""
    if "://" not in u:
        return None
    rest = u.split("://", 1)[1]
    if "/" not in rest:
        return None
    dom, path = rest.split("/", 1)
    path = path.split("?", 1)[0]
    return "%s|%s" % (dom, path)


def digest(rows):
    h = hashlib.sha256()
    for r in sorted(json.dumps(x, ensure_ascii=False, sort_keys=True) for x in rows):
        h.update(r.encode())
        h.update(b"\n")
    return h.hexdigest()
