"""Audit 12-09: daily backups, one phone port, partial saves, and no cross-site writes."""
import http.client
import json
import threading
from datetime import datetime

import pytest

from moneybeam import cli, net
from moneybeam.store import Store
from moneybeam.web import serve

SEED = {"categories": [{"name": "Rent", "color": "#111111"}],
        "accounts": [{"name": "Checking", "kind": "checking", "balance": 100, "asOf": "2026-06-01"}],
        "items": []}


@pytest.fixture
def store(tmp_path):
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    s = Store(tmp_path / "money.json")
    s.import_file(tmp_path / "seed.json")
    raw = json.loads(s.path.read_text())
    raw["settings"] = {"tailnetHost": "box.example.ts.net"}  # (written directly: no backup of its own)
    s.path.write_text(json.dumps(raw))
    return s


class FakeDay(datetime):
    now_value = None

    @classmethod
    def now(cls, tz=None):
        return cls.now_value


def at(monkeypatch, y, m, d, h=9):
    from moneybeam import store as mod
    FakeDay.now_value = datetime(y, m, d, h)
    monkeypatch.setattr(mod, "datetime", FakeDay)


# 1. backups
def test_first_write_each_day_leaves_one_backup(store, monkeypatch):
    at(monkeypatch, 2026, 12, 8)
    store.upsert("categories", {"name": "Food", "color": "#222222"})
    store.upsert("categories", {"name": "Fun", "color": "#333333"})
    baks = sorted(p.name for p in store.path.parent.glob("money.json.bak-*"))
    assert baks == ["money.json.bak-20261208"]
    assert "Food" not in (store.path.parent / baks[0]).read_text()  # the copy is the state before that day's first write
    at(monkeypatch, 2026, 12, 9)
    store.upsert("categories", {"name": "Gas", "color": "#444444"})
    assert len(list(store.path.parent.glob("money.json.bak-*"))) == 2


def test_only_the_last_14_backups_are_kept(store, monkeypatch):
    for d in range(1, 21):
        at(monkeypatch, 2026, 11, d)
        store.upsert("categories", {"name": f"c{d}", "color": "#222222"})
    baks = sorted(p.name for p in store.path.parent.glob("money.json.bak-*"))
    assert len(baks) == 15 and baks[-1] == "money.json.bak-20261120" and baks[:2] == ["money.json.bak-20261101", "money.json.bak-20261107"]  # 14 days + the week of Nov 1


# 2. phone port
def test_one_tailnet_port_constant():
    assert net.TAILNET_PORT == 8441 and net.tailnet_url("h.example.ts.net").endswith(":8441")
    seen = []
    cli.ui_command(type("A", (), {"tailscale": True, "off": False}), call=lambda c: seen.append(c) or (0, ""))
    assert f"--https={net.TAILNET_PORT}" in seen[0]


def test_ui_reports_when_tailscale_disagrees(capsys):
    out = "https://box.example.ts.net:8444 (tailnet only)\n|-- / proxy http://127.0.0.1:3120\n"
    cli.ui_command(type("A", (), {"tailscale": False, "off": False}), call=lambda c: (0, out))
    text = capsys.readouterr().out
    assert "8444" in text and "8441" in text and "differ" in text.lower()


def test_ui_quiet_when_tailscale_agrees(capsys):
    out = f"https://box.example.ts.net:{net.TAILNET_PORT} (tailnet only)\n|-- / proxy http://127.0.0.1:3120\n"
    cli.ui_command(type("A", (), {"tailscale": False, "off": False}), call=lambda c: (0, out))
    assert "differ" not in capsys.readouterr().out.lower()


# 4. partial saves
def test_patch_merges_onto_the_current_row(store):
    store.upsert("accounts", {"id": "checking", "balance": 500, "_patch": True})  # a stale page only sends what it changed
    store.upsert("accounts", {"id": "checking", "name": "Main", "_patch": True})
    a = store.money()["accounts"][0]
    assert a["name"] == "Main" and a["balance"] == 500 and a["kind"] == "checking"


def test_patch_of_unknown_row_is_refused(store):
    from moneybeam.store import NotFound
    with pytest.raises(NotFound):
        store.upsert("accounts", {"id": "nope", "name": "x", "_patch": True})


# 5. cross-site writes
@pytest.fixture
def server(store):
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], store
    srv.shutdown()


def post(port, body, headers, method="POST", path="/api/categories"):
    c = http.client.HTTPConnection("127.0.0.1", port)
    c.putrequest(method, path, skip_host="Host" in headers)
    for k, v in headers.items():
        c.putheader(k, v)
    data = body.encode()
    c.putheader("Content-Length", str(len(data)))
    c.endheaders(data)
    r = c.getresponse()
    return r.status, r.read()


BODY = json.dumps({"name": "Evil", "color": "#ff0000"})


def test_text_plain_post_is_refused(server):
    port, store = server
    code, _ = post(port, BODY, {"Content-Type": "text/plain", "Origin": "https://evil.example"})
    assert code in (403, 415)
    assert all(c["name"] != "Evil" for c in store.money()["categories"])


def test_json_post_from_another_origin_is_refused(server):
    port, store = server
    code, _ = post(port, BODY, {"Content-Type": "application/json", "Origin": "https://evil.example"})
    assert code == 403
    assert all(c["name"] != "Evil" for c in store.money()["categories"])


def test_foreign_host_header_is_refused(server):
    port, _ = server
    code, _ = post(port, BODY, {"Host": "evil.example", "Content-Type": "application/json"})
    assert code == 403


def test_delete_from_another_origin_is_refused(server):
    port, store = server
    code, _ = post(port, "", {"Origin": "https://evil.example"}, method="DELETE", path="/api/categories/rent")
    assert code == 403
    assert any(c["id"] == "rent" for c in store.money()["categories"])


def test_same_origin_json_and_tailnet_origin_work(server):
    port, store = server
    assert post(port, BODY, {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})[0] == 200
    ok = json.dumps({"name": "Ok", "color": "#00ff00"})
    h = {"Content-Type": "application/json; charset=utf-8", "Host": "box.example.ts.net", "Origin": net.tailnet_url("box.example.ts.net")}
    assert post(port, ok, h)[0] == 200


def test_csv_import_keeps_working(server):
    port, _ = server
    code, _ = post(port, "date,amount,description\n", {"Content-Type": "text/csv"}, path="/api/imports?account=checking&dry=1")
    assert code != 403 and code != 415
