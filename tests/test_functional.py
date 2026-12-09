"""Server-side fixes from the functional bug hunt: a crash answers, a non-object body is a 400, end before start."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from moneybeam.store import Invalid, Store
from moneybeam.web import serve


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "money.json")
    m = s.money()
    m["accounts"] = [{"id": "chk", "name": "Checking", "kind": "checking", "balance": 100, "asOf": "2026-01-01"}]
    s.save_money(m)
    return s


def item(**kw):
    return {"kind": "bill", "name": "Rent", "amount": 10, "start": "2026-03-10", "repeat": "monthly", "account": "chk", **kw}


def test_end_date_before_first_date_is_refused(store):
    with pytest.raises(Invalid, match="end date"):
        store.upsert("items", item(end="2026-03-01"))
    assert store.money()["items"] == []
    assert store.upsert("items", item(end="2026-03-10"))["end"] == "2026-03-10"


def http(base, method, path, raw):
    req = urllib.request.Request(base + path, method=method, data=raw, headers={"Content-Type": "application/json"})
    try:
        return 200, json.load(urllib.request.urlopen(req))
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_bad_bodies_and_crashes_get_a_json_answer(store, monkeypatch):
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        code, j = http(base, "POST", "/api/items", b"[1, 2]")  # not an object: used to drop the connection
        assert code == 400 and "object" in j["error"]
        code, j = http(base, "POST", "/api/scenarios/x", b"[]")
        assert code == 400

        def boom(*a, **k):
            raise OSError("disk full")
        monkeypatch.setattr(store, "save_money", boom)
        code, j = http(base, "POST", "/api/items", json.dumps(item()).encode())  # a failed write answers 500 with a message
        assert code == 500 and "disk full" in j["error"]
    finally:
        srv.shutdown()


def test_deleting_an_unknown_id_is_a_404(store):
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        for path in ("items/nope", "categories/nope", "accounts/nope", "actuals/nope", "imports/nope", "scenarios/nope"):
            code, j = http(base, "DELETE", "/api/" + path, None)
            assert code == 404 and "unknown" in j["error"], path
        code, j = http(base, "DELETE", "/api/items/nope?scenario=nope", None)
        assert code == 404
        sid = store.scenario_create("What if", "2026-03-01", None, "2026-01-01")["id"]
        code, j = http(base, "DELETE", f"/api/items/nope?scenario={sid}", None)
        assert code == 404
        store.upsert("items", item(id="rent"))
        assert http(base, "DELETE", "/api/items/rent", None)[0] == 200
        assert http(base, "DELETE", "/api/items/rent", None)[0] == 404  # the second delete is a miss, not "ok"
    finally:
        srv.shutdown()


def test_new_account_date_follows_moneybeam_today(store, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-06-10")
    assert store.upsert("accounts", {"name": "Savings", "kind": "savings"})["asOf"] == "2026-06-10"
