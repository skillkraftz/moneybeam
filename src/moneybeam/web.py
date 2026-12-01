"""The web page and its JSON API, on 127.0.0.1 only (`moneybeam ui --tailscale` shares it with the phone)."""
import json
import os
from urllib.parse import parse_qs
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from .model import REPEATS, compute, timeline
from .store import COLLECTIONS, Conflict, Invalid

UI = Path(__file__).parent / "ui"


def today():
    """MONEYBEAM_TODAY (YYYY-MM-DD) fixes the date, for screenshots and tests."""
    return date.fromisoformat(os.environ["MONEYBEAM_TODAY"]) if os.environ.get("MONEYBEAM_TODAY") else date.today()


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype="application/json"):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def guarded(self, fn):
            try:
                self.send(200, fn())
            except Invalid as e:
                self.send(400, {"error": str(e)})
            except Conflict as e:
                self.send(409, {"error": str(e)})
            except (ValueError, KeyError, TypeError) as e:
                self.send(400, {"error": f"bad request: {e}"})

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path in ("/", "/index.html"):
                return self.send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/version":
                return self.send(200, __version__.encode(), "text/plain")
            if path == "/api/state":
                q = {k: v[-1] for k, v in parse_qs(query).items()}
                group = q.get("group") or None  # None = all accounts

                def state():
                    t = today()
                    y, m = (int(x) for x in q["month"].split("-")) if "month" in q else (t.year, t.month)
                    if not 1 <= m <= 12 or not 1900 < y < 3000:
                        raise ValueError("month out of range")
                    data = store.money()
                    out = compute(data, t, y, m, group)
                    out.update({"data": data, "repeats": {k: v[0] for k, v in REPEATS.items()},
                                "year": y, "monthNum": m, "version": __version__})
                    return out
                return self.guarded(state)
            if path == "/api/timeline":
                group = parse_qs(query).get("group", [""])[-1] or None

                def tl():
                    data = store.money()
                    return timeline(data["accounts"], data["items"], today(), group=group)
                return self.guarded(tl)
            self.send(404, {"error": "not found"})

        def do_POST(self):
            parts = self.path.strip("/").split("/")
            if parts[:1] != ["api"] or len(parts) != 2:
                return self.send(404, {"error": "not found"})
            if parts[1] == "goals":
                return self.guarded(lambda: store.set_goals(self.body()))
            if parts[1] in COLLECTIONS:
                return self.guarded(lambda: store.upsert(parts[1], self.body()))
            self.send(404, {"error": "not found"})

        def do_DELETE(self):
            parts = self.path.strip("/").split("/")
            if parts[:1] == ["api"] and len(parts) == 3 and parts[1] in COLLECTIONS:
                def rm():
                    store.delete(parts[1], parts[2])
                    return {"ok": True}
                return self.guarded(rm)
            self.send(404, {"error": "not found"})

    return Handler


def serve(store, port, host="127.0.0.1"):
    srv = ThreadingHTTPServer((host, port), make_handler(store))
    srv.daemon_threads = True
    return srv
