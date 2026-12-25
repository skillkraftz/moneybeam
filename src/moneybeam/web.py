"""The web page and its JSON API, on 127.0.0.1 only (`moneybeam ui --tailscale` shares it with the phone)."""
import json
from urllib.parse import parse_qs, urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from . import draft, history, plan, rge, spend, views, work
from .model import REPEATS, compute, effective_items, find_scenario, timeline, total_series, ui_items, visible_actuals, group_of
from .store import COLLECTIONS, Conflict, DataUnreadable, Invalid, NotFound, today

UI = Path(__file__).parent / "ui"
MAX_BODY = 5 * 1024 * 1024


class TooBig(Exception):
    pass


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

        def length(self):
            """The body size: a bad or negative Content-Length is a 400, a huge one a 413 (ValueError and TooBig)."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ValueError("bad Content-Length") from None
            if n < 0:
                raise ValueError("bad Content-Length")
            if n > MAX_BODY:
                raise TooBig()
            return n

        def body(self):
            b = json.loads(self.rfile.read(self.length()) or b"{}")
            if not isinstance(b, dict):
                raise ValueError("the body must be a JSON object")
            return b

        def raw(self):
            return self.rfile.read(self.length())

        def guarded(self, fn):
            try:
                self.send(200, fn())
            except TooBig:
                self.close_connection = True  # the body is not read: do not keep the connection
                self.send(413, {"error": "request too large (over 5 MB)"})
            except NotFound as e:
                self.send(404, {"error": str(e)})
            except Invalid as e:
                self.send(400, {"error": str(e)})
            except Conflict as e:
                self.send(409, {"error": str(e)})
            except DataUnreadable as e:
                self.send(500, {"error": str(e)})
            except (ValueError, KeyError, TypeError) as e:
                self.send(400, {"error": f"bad request: {e}"})
            except Exception as e:  # e.g. the disk is full: answer, so the page shows a message instead of hanging
                self.send(500, {"error": f"the server could not do that: {e}"})

        def do_GET(self):
            if self.refuse_cross_site(False):  # a foreign Host is refused for reads too (DNS rebinding)
                return
            path, _, query = self.path.partition("?")
            if path in ("/", "/index.html"):
                return self.send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
            if path in ("/views", "/views.html"):
                return self.send(200, (UI / "views.html").read_bytes(), "text/html; charset=utf-8")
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
                    sid = q.get("scenario") if find_scenario(data, q.get("scenario")) else None  # a gone scenario: the plan
                    out = compute(data, t, y, m, group, sid)
                    shown = dict(data, items=ui_items(data, sid), actuals=None, scenarios=[
                        {k: sc[k] for k in ("id", "name", "from", "created")} for sc in data["scenarios"]])
                    shown.pop("actuals")
                    mine = {a["id"] for a in data["accounts"] if not group or group_of(a) == group}
                    shown["imports"] = [b for b in data["imports"] if b["account"] in mine]
                    out["actualsKey"] = store.actuals_key(data["actuals"])
                    out.update({"data": shown, "repeats": {k: v[0] for k, v in REPEATS.items()},
                                "year": y, "monthNum": m, "version": __version__})
                    return out
                return self.guarded(state)
            if path == "/api/views":  # ?months=6|12|24&group=&scenario=
                q = {k: v[-1] for k, v in parse_qs(query).items()}

                def vw():
                    data = store.money()
                    sid = q.get("scenario") if find_scenario(data, q.get("scenario")) else None
                    return views.views(data, today(), int(q.get("months") or 12), q.get("group") or None, sid)
                return self.guarded(vw)
            if path == "/api/work-income":
                return self.guarded(lambda: work.work_income(store.money(), today(), store.settings()["workCheckpoints"]))
            if path in ("/rge", "/rge.html"):
                return self.send(200, (UI / "rge.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/rge":
                def bills():
                    r = store.rge()
                    return {"bills": rge.annotate(r["bills"]), "latest": rge.latest(r["bills"]), "unreadable": r["unreadable"]}
                return self.guarded(bills)
            if path in ("/plan", "/plan.html"):
                return self.send(200, (UI / "plan.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/plan":
                def pl():
                    p = store.plan()
                    return {**p, "summary": plan.summary(p, store.money()["accounts"]),
                            "accounts": [{"id": a["id"], "name": a["name"]} for a in store.money()["accounts"]]}
                return self.guarded(pl)
            if path in ("/spend", "/spend.html"):
                return self.send(200, (UI / "spend.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/where-money-goes":  # ?group=&scenario=&cut=id,id: a what-if, writes nothing
                q = {k: v[-1] for k, v in parse_qs(query).items()}
                return self.guarded(lambda: spend.where_money_goes(
                    store.money(), today(), q.get("group") or None, q.get("scenario") or None,
                    {c for c in (q.get("cut") or "").split(",") if c}))
            if path == "/api/month-draft":  # ?month=YYYY-MM: the draft for "make a scenario from this month"; writes nothing
                q = {k: v[-1] for k, v in parse_qs(query).items()}

                def dr():
                    data = store.money()
                    if not q.get("month"):
                        return {"months": draft.draft_months(data, today())}
                    y, m = (int(x) for x in q["month"].split("-"))
                    if not 1 <= m <= 12 or not 1900 < y < 3000:
                        raise ValueError("month out of range")
                    out = draft.month_draft(data, y, m, today())
                    out.update({"accounts": [{"id": a["id"], "name": a["name"], "kind": a.get("kind", "checking")} for a in data["accounts"]],
                                "categories": data["categories"], "repeats": {k: v[0] for k, v in REPEATS.items()}})
                    return out
                return self.guarded(dr)
            if path == "/daygrid.js":
                return self.send(200, (UI / "daygrid.js").read_bytes(), "text/javascript; charset=utf-8")
            if path == "/draft.js":
                return self.send(200, (UI / "draft.js").read_bytes(), "text/javascript; charset=utf-8")
            if path == "/api/imports":
                return self.guarded(lambda: store.money()["imports"])
            if path == "/api/actuals":
                q = {k: v[-1] for k, v in parse_qs(query).items()}
                return self.guarded(lambda: visible_actuals(store.money(), q.get("from") or "0000-01-01",
                                                            q.get("to") or "9999-12-31", q.get("group") or None))
            if path == "/api/timeline":
                q = {k: v[-1] for k, v in parse_qs(query).items()}
                group = q.get("group") or None

                def tl():
                    data = store.money()
                    sid = q.get("scenario") if find_scenario(data, q.get("scenario")) else None
                    hist = history.build(data)
                    out = timeline(data["accounts"], effective_items(data, sid), today(), group=group, hist=hist)
                    out["covered"] = hist["cov"] if hist else {}
                    out["scenario"] = sid
                    if sid:  # the plan's Total, to draw next to the scenario's
                        plan = timeline(data["accounts"], data["items"], today(), group=group, hist=hist)
                        out["plan"] = {"startTotal": plan["startTotal"], "series": total_series(plan)}
                    return out
                return self.guarded(tl)
            self.send(404, {"error": "not found"})

        def route(self):
            path, _, query = self.path.partition("?")
            return path.strip("/").split("/"), {k: v[-1] for k, v in parse_qs(query).items()}

        def refuse_cross_site(self, json_only):
            """Writes only from this page: a local or tailnet Host, no foreign Origin, and (POST) a JSON or CSV body.
            A web page on another site can send a text/plain POST without asking; this is what stops it."""
            host = (urlsplit("//" + (self.headers.get("Host") or "")).hostname or "").lower()
            try:
                tail = store.settings()["tailnetHost"]
            except DataUnreadable:
                tail = None  # the write itself will answer 500; only this machine is let in meanwhile
            allowed = ("127.0.0.1", "localhost") + ((tail,) if tail else ())
            if host not in allowed:
                return self.send(403, {"error": "refused: wrong Host"}) or True
            origin = self.headers.get("Origin")
            if origin is not None and (urlsplit(origin).hostname or "").lower() not in allowed:
                return self.send(403, {"error": "refused: another site cannot change your data"}) or True
            if json_only:
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json" and not (ctype == "text/csv" and self.path.startswith("/api/imports")):
                    return self.send(415, {"error": "refused: send application/json"}) or True
            return False

        def do_POST(self):
            if self.refuse_cross_site(True):
                return
            parts, q = self.route()
            if parts[:1] != ["api"] or len(parts) < 2:
                return self.send(404, {"error": "not found"})
            if parts[1] == "scenarios":  # create, change, "save as"; nothing here writes into the plan's items
                if len(parts) == 2:
                    def make():
                        b = self.body()
                        return store.scenario_create(b.get("name"), b.get("from"), b.get("copyOf") or None, today().isoformat(), items=b.get("items"))
                    return self.guarded(make)
                if len(parts) == 3:
                    return self.guarded(lambda: store.scenario_update(parts[2], self.body()))
                if len(parts) == 4 and parts[3] == "duplicate":
                    def dup():
                        b = self.body()
                        return store.scenario_duplicate(parts[2], b.get("name"), b.get("from") or None, today().isoformat())
                    return self.guarded(dup)
                return self.send(404, {"error": "not found"})
            if parts[1] == "plan":
                pass
            elif len(parts) != 2:
                return self.send(404, {"error": "not found"})
            if parts[1] == "actuals":
                return self.guarded(lambda: store.actual_upsert(self.body()))
            if parts[1] == "imports":  # a JSON or CSV body; ?account= (needed for CSV), ?source=, ?file=, ?dry=1
                def imp():
                    raw = self.raw().decode("utf-8-sig")
                    kw = {"source": q.get("source") or None, "file": q.get("file") or None, "dry_run": q.get("dry") == "1"}
                    if "csv" in (self.headers.get("Content-Type") or ""):
                        return store.import_csv(raw, q.get("account"), date_order=q.get("dateOrder") or None, **kw)
                    payload = json.loads(raw or "{}")
                    if q.get("dateOrder") and isinstance(payload, dict):
                        payload["dateOrder"] = q["dateOrder"]
                    return store.import_actuals(payload, account=q.get("account") or None, **kw)
                return self.guarded(imp)
            if parts[1] == "plan" and len(parts) == 3 and parts[2] == "payments":
                return self.guarded(lambda: store.plan_upsert(self.body()))
            if parts[1] == "plan" and len(parts) == 3 and parts[2] == "settings":
                return self.guarded(lambda: store.plan_settings(self.body()))
            if parts[1] == "work-income":  # {"category": id or ""}
                return self.guarded(lambda: store.set_work_category(str(self.body().get("category") or "")))
            if parts[1] == "goals":
                return self.guarded(lambda: store.set_goals(self.body()))
            if parts[1] in COLLECTIONS:  # ?scenario=ID sends an item edit into that scenario only
                return self.guarded(lambda: store.upsert(parts[1], self.body(), q.get("scenario") or None))
            self.send(404, {"error": "not found"})

        def do_DELETE(self):
            if self.refuse_cross_site(False):
                return
            parts, q = self.route()
            if parts[:1] == ["api"] and len(parts) == 3 and parts[1] == "scenarios":
                def rms():
                    store.scenario_delete(parts[2])
                    return {"ok": True}
                return self.guarded(rms)
            if parts[:1] == ["api"] and len(parts) == 4 and parts[1:3] == ["plan", "payments"]:
                def rmp():
                    store.plan_delete(parts[3])
                    return {"ok": True}
                return self.guarded(rmp)
            if parts[:1] == ["api"] and len(parts) == 3 and parts[1] == "imports":
                return self.guarded(lambda: store.import_delete(parts[2]))
            if parts[:1] == ["api"] and len(parts) == 3 and parts[1] == "actuals":
                def rma():
                    store.actual_delete(parts[2])
                    return {"ok": True}
                return self.guarded(rma)
            if parts[:1] == ["api"] and len(parts) == 3 and parts[1] in COLLECTIONS:
                def rm():
                    store.delete(parts[1], parts[2], q.get("scenario") or None)
                    return {"ok": True}
                return self.guarded(rm)
            self.send(404, {"error": "not found"})

    return Handler


def serve(store, port, host="127.0.0.1"):
    srv = ThreadingHTTPServer((host, port), make_handler(store))
    srv.daemon_threads = True
    return srv
