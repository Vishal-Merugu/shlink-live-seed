"""Tiny REST helper shared by the seeding scripts."""
import http.client
import json
import urllib.parse


class Api:
    def __init__(self, key, host="127.0.0.1", port=8080, domain="go.harbor.test"):
        self.key, self.host, self.port, self.domain = key, host, port, domain

    def call(self, method, path, body=None, query=None, raw=False):
        if query:
            path = path + "?" + urllib.parse.urlencode(query, doseq=True)
        conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        headers = {"Host": self.domain, "X-Api-Key": self.key}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, "/rest/v3" + path, body=data, headers=headers)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        if raw:
            return resp.status, payload
        if resp.status >= 400:
            raise RuntimeError("%s %s -> %s %s" % (method, path, resp.status, payload[:300]))
        return json.loads(payload) if payload else None

    def pages(self, path, field, query=None, per_page=500):
        page, out = 1, []
        while True:
            q = dict(query or {})
            q.update({"page": page, "itemsPerPage": per_page})
            d = self.call("GET", path, query=q)[field]
            out.extend(d["data"])
            if page >= d["pagination"]["pagesCount"]:
                return out
            page += 1
