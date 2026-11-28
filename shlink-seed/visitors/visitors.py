#!/usr/bin/env python3
"""People using the short link service.

Stands in for the newsletter tool and its readers: it keeps creating short
links through the REST API and keeps following them through the public
entrance. Everything the service acknowledged is appended to a ledger so the
state of the service can later be compared with what people were told.

Ledger lines (JSON, one per line):
  k=c  create      ok=1 -> code, long, title, tags      ok=0 -> long, st
  k=v  follow      ok=1 -> code, dom, ref               ok=0 -> code, dom, ref, st
  k=r  read        ok=1 -> code                         ok=0 -> code, st
  k=hb heartbeat
Every line has s (request start, epoch seconds) and t (answer time).
"""
import http.client
import json
import os
import queue
import random
import threading
import time

BASE_HOST = os.environ.get("ENTRANCE_HOST", "127.0.0.1")
BASE_PORT = int(os.environ.get("ENTRANCE_PORT", "8080"))
DOMAIN = os.environ["DEFAULT_DOMAIN"]
API_KEY = os.environ["API_KEY"]
LEDGER = os.environ.get("LEDGER", "/ledger/ledger.jsonl")
EVERGREEN = os.environ.get("EVERGREEN", "/app/evergreen.json")
TIMEOUT = 4.0

UAS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:132.0) Gecko/20100101 Firefox/132.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36",
]
TITLES = ["Wochenrückblick", "Hafenfest 🎉", "New arrivals", "Señales del puerto", "Tide tables", "Crew café ☕", "Été à quai"]
TOPICS = ["harbour", "ferries", "markets", "weather", "events", "crew", "tides"]  # tags that already exist

out = queue.Queue()
lock = threading.Lock()
own = []          # [(code, long)] created by this tool, oldest first
evergreen = []    # [(code, dom, long)] long-lived links readers still click
run_id = "%x" % int(time.time() * 1000)
counter = [0]


def nxt():
    with lock:
        counter[0] += 1
        return counter[0]


def emit(rec):
    out.put(rec)


def writer():
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    f = open(LEDGER, "a", buffering=1024 * 64)
    last_sync = time.time()
    while True:
        try:
            rec = out.get(timeout=0.25)
            f.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
        except queue.Empty:
            pass
        now = time.time()
        if now - last_sync >= 0.5:
            f.flush()
            os.fsync(f.fileno())
            last_sync = now


class Client:
    def __init__(self):
        self.conn = None

    def request(self, method, path, body=None, headers=None):
        """Returns (status, headers, body) or (0, {}, error-text)."""
        h = {"Host": DOMAIN, "Connection": "keep-alive"}
        h.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        try:
            if self.conn is None:
                self.conn = http.client.HTTPConnection(BASE_HOST, BASE_PORT, timeout=TIMEOUT)
            self.conn.request(method, path, body=data, headers=h)
            resp = self.conn.getresponse()
            payload = resp.read()
            return resp.status, dict(resp.getheaders()), payload
        except Exception as exc:  # noqa: BLE001 - anything means "no answer"
            try:
                if self.conn is not None:
                    self.conn.close()
            except Exception:  # noqa: BLE001
                pass
            self.conn = None
            return 0, {}, repr(exc).encode()


def creator():
    c = Client()
    rnd = random.Random()
    while True:
        n = nxt()
        long_url = "https://news.harbor.test/issue/%s/%d?src=mail&t=%s" % (run_id, n, rnd.choice(TOPICS))
        title = "%s #%d" % (rnd.choice(TITLES), n)
        tags = ["newsletter", rnd.choice(TOPICS)]
        s = time.time()
        st, _, body = c.request("POST", "/rest/v3/short-urls",
                                {"longUrl": long_url, "title": title, "tags": tags, "findIfExists": False},
                                {"X-Api-Key": API_KEY})
        t = time.time()
        code = None
        if st == 200:
            try:
                d = json.loads(body)
                if d.get("longUrl") == long_url:
                    code = d.get("shortCode")
            except Exception:  # noqa: BLE001
                code = None
        if code:
            with lock:
                own.append((code, long_url))
            emit({"k": "c", "ok": 1, "s": round(s, 3), "t": round(t, 3), "code": code, "long": long_url,
                  "title": title, "tags": sorted(tags)})
        else:
            emit({"k": "c", "ok": 0, "s": round(s, 3), "t": round(t, 3), "long": long_url, "st": st})
            time.sleep(0.3)   # like a person pressing the button again
            continue
        time.sleep(1.5)


def pick(rnd):
    with lock:
        n = len(own)
        r = rnd.random()
        if evergreen and (n == 0 or r < 0.10):
            code, dom, long_url = rnd.choice(evergreen)
            return code, dom, long_url
        if n == 0:
            return None
        if r < 0.80:
            code, long_url = own[rnd.randrange(max(0, n - 30), n)]
        else:
            code, long_url = own[rnd.randrange(n)]
        return code, DOMAIN, long_url


def follower():
    c = Client()
    rnd = random.Random()
    while True:
        target = pick(rnd)
        if target is None:
            time.sleep(0.5)
            continue
        code, dom, long_url = target
        ref = "https://news.harbor.test/r/%s-%d" % (run_id, nxt())
        s = time.time()
        st, hdr, _ = c.request("GET", "/" + code, None,
                               {"Host": dom, "Referer": ref, "User-Agent": rnd.choice(UAS)})
        t = time.time()
        loc = hdr.get("Location") or hdr.get("location")
        if st == 302 and loc == long_url:
            emit({"k": "v", "ok": 1, "s": round(s, 3), "t": round(t, 3), "code": code, "dom": dom, "ref": ref})
        else:
            emit({"k": "v", "ok": 0, "s": round(s, 3), "t": round(t, 3), "code": code, "dom": dom, "ref": ref,
                  "st": st, "loc": loc})
            time.sleep(0.3)
        time.sleep(0.3)


def reader():
    c = Client()
    rnd = random.Random()
    while True:
        with lock:
            target = own[rnd.randrange(len(own))] if own else None
        if target is None:
            time.sleep(1)
            continue
        code, long_url = target
        s = time.time()
        st, _, body = c.request("GET", "/rest/v3/short-urls/" + code, None, {"X-Api-Key": API_KEY})
        t = time.time()
        ok = 0
        if st == 200:
            try:
                ok = 1 if json.loads(body).get("longUrl") == long_url else 0
            except Exception:  # noqa: BLE001
                ok = 0
        rec = {"k": "r", "ok": ok, "s": round(s, 3), "t": round(t, 3), "code": code}
        if not ok:
            rec["st"] = st
        emit(rec)
        time.sleep(1.0 if ok else 0.3)


def heartbeat():
    n = 0
    while True:
        n += 1
        now = round(time.time(), 3)
        emit({"k": "hb", "s": now, "t": now, "n": n, "run": run_id})
        time.sleep(1.0)


def main():
    try:
        with open(EVERGREEN) as fh:
            for e in json.load(fh):
                evergreen.append((e["code"], e["dom"], e["long"]))
    except Exception:  # noqa: BLE001
        pass
    # pick up the links created in earlier runs, if any
    try:
        with open(LEDGER) as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except Exception:  # noqa: BLE001
                    continue
                if r.get("k") == "c" and r.get("ok") == 1:
                    own.append((r["code"], r["long"]))
    except FileNotFoundError:
        pass
    threads = [threading.Thread(target=writer, daemon=True),
               threading.Thread(target=heartbeat, daemon=True),
               threading.Thread(target=creator, daemon=True),
               threading.Thread(target=follower, daemon=True),
               threading.Thread(target=follower, daemon=True),
               threading.Thread(target=reader, daemon=True)]
    for th in threads:
        th.start()
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
