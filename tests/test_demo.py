import importlib.util
import threading
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

from moneybeam import demo


def test_demo_data_has_every_kind(tmp_path):
    full, empty = demo.build(tmp_path)
    m = full.money()
    assert {i["kind"] for i in m["items"]} == {"deposit", "bill", "transfer"}
    assert {a["kind"] for a in m["accounts"]} == {"checking", "savings", "credit", "snap"}
    assert len(m["scenarios"]) == 2 and m["actuals"] and m["imports"]
    assert not empty.money()["items"] and not empty.money()["accounts"]


def test_surface_list_is_a_valid_manifest_block():
    spec = importlib.util.spec_from_file_location("surface_shots", Path(__file__).parents[1] / "scripts" / "surface_shots.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    block = tomllib.loads(mod.toml_block())["shots"]
    assert block["demo"].endswith("--port $PORT") and len(block["pages"]) == len(mod.SURFACES)
    assert all(p["path"].startswith("/") for p in block["pages"]) and len({p["name"] for p in block["pages"]}) == len(block["pages"])


def test_demo_server_modes(tmp_path, monkeypatch):
    # the same dispatcher serve_demo builds: full data by default, empty and down by ?demo= (the API calls carry it as Referer)
    from http.server import ThreadingHTTPServer
    import moneybeam.demo as d
    monkeypatch.setattr(ThreadingHTTPServer, "serve_forever", lambda self, *a: None)
    captured = {}
    orig = ThreadingHTTPServer.__init__
    monkeypatch.setattr(ThreadingHTTPServer, "__init__", lambda self, addr, h: (orig(self, ("127.0.0.1", 0), h), captured.update(srv=self))[0])
    d.serve_demo(0)
    srv = captured["srv"]
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def get(path, referer=None):
        t = threading.Thread(target=srv.handle_request); t.start()
        req = urllib.request.Request(base + path, headers={"Referer": referer} if referer else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        finally:
            t.join()
    import json
    code, body = get("/api/state")
    assert code == 200 and json.loads(body)["data"]["items"]
    code, body = get("/api/state", base + "/?demo=empty")
    assert code == 200 and not json.loads(body)["data"]["items"]
    try:
        get("/api/state", base + "/?demo=down")
        assert False, "should fail"
    except urllib.error.HTTPError as e:
        assert e.code == 500
    srv.server_close()
