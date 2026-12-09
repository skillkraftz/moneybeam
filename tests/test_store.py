import json
import threading
import urllib.error
import urllib.request

import pytest

from moneybeam.cli import main
from moneybeam.store import Conflict, Invalid, Store
from moneybeam.web import serve

SEED = {
    "categories": [{"id": "work", "name": "Work", "color": "#112233"}, {"id": "rent", "name": "Rent", "color": "#445566"}],
    "accounts": [{"id": "chk", "name": "Checking", "kind": "cash", "balance": 100, "asOf": "2026-06-01"}],
    "items": [{"id": "pay", "kind": "deposit", "name": "Pay", "amount": 500, "start": "2026-06-03", "repeat": "monthly",
               "category": "work", "account": "chk", "goal": True},
              {"id": "rent", "kind": "bill", "name": "Rent", "amount": 300, "start": "2026-06-01", "repeat": "monthly",
               "category": "rent", "account": "chk"}],
    "goals": {"monthly": 650},
}


@pytest.fixture
def seed(tmp_path):
    p = tmp_path / "seed.json"
    p.write_text(json.dumps(SEED))
    return p


def test_import_into_fresh_file(tmp_path, seed):
    s = Store(tmp_path / "data" / "money.json")
    assert s.import_file(seed) == {"items": 2, "categories": 2, "accounts": 1}
    m = s.money()
    assert [i["id"] for i in m["items"]] == ["pay", "rent"] and m["goals"]["monthly"] == 650
    assert not list((tmp_path / "data").glob("*.tmp"))  # atomic write leaves no temp file


def test_import_refuses_to_overwrite_unless_replace(tmp_path, seed, capsys):
    data = tmp_path / "money.json"
    assert main(["import", str(seed), "--data", str(data)]) == 0
    before = data.read_text()
    assert main(["import", str(seed), "--data", str(data)]) == 1
    assert "--replace" in capsys.readouterr().err
    assert data.read_text() == before
    assert main(["import", str(seed), "--data", str(data), "--replace"]) == 0


def test_replace_keeps_other_areas(tmp_path, seed):
    data = tmp_path / "money.json"
    data.write_text(json.dumps({"pantry": {"shelf": ["rice"]}, "money": {"items": [{"id": "old"}]}}))
    s = Store(data)
    with pytest.raises(Conflict):
        s.import_file(seed)
    s.import_file(seed, replace=True)
    allv = json.loads(data.read_text())
    assert allv["pantry"] == {"shelf": ["rice"]} and len(allv["money"]["items"]) == 2


def test_upsert_validates_and_delete_rules(tmp_path, seed):
    s = Store(tmp_path / "m.json")
    s.import_file(seed)
    bad = {"kind": "bill", "name": "x", "amount": "abc", "start": "2026-06-01"}
    with pytest.raises(Invalid):
        s.upsert("items", bad)
    with pytest.raises(Invalid):
        s.upsert("items", {**bad, "amount": 5, "start": "June"})
    with pytest.raises(Invalid):
        s.upsert("items", {**bad, "amount": 5, "repeat": "daily"})
    with pytest.raises(Conflict):
        s.delete("categories", "work")
    with pytest.raises(Conflict):
        s.delete("accounts", "chk")
    new = s.upsert("items", {"kind": "bill", "name": "Gym", "amount": 20, "start": "2026-06-30",
                             "repeat": "monthly", "category": "rent", "account": "chk"})
    assert new["id"] == "gym"
    s.delete("items", "pay")
    s.delete("categories", "work")
    assert [c["id"] for c in s.money()["categories"]] == ["rent"]


def test_api_end_to_end(tmp_path, seed, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-06-10")
    s = Store(tmp_path / "money.json")
    s.import_file(seed)
    srv = serve(s, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        st = json.load(urllib.request.urlopen(base + "/api/state?month=2026-06"))
        assert st["month"]["in"] == 500 and st["month"]["out"] == 300 and st["today"] == "2026-06-10"
        assert st["balances"]["2026-06-10"] == 600  # 100 + 500 (06-03); the 06-01 rent is on the asOf day, already in the balance
        req = urllib.request.Request(base + "/api/items", method="POST", data=json.dumps(
            {"kind": "bill", "name": "Bad", "amount": "x", "start": "2026-06-01"}).encode(), headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 400
        assert b"Money Calendar" in urllib.request.urlopen(base + "/").read()
        assert urllib.request.urlopen(base + "/version").read()
    finally:
        srv.shutdown()


def test_old_file_is_migrated_on_load_without_losing_anything(tmp_path):
    data = tmp_path / "money.json"
    data.write_text(json.dumps({"pantry": {"x": 1}, "money": {
        "categories": [{"id": "work", "name": "Work", "color": "#112233"}],
        "accounts": [{"id": "chk", "name": "Checking", "kind": "cash", "balance": 5, "asOf": "2026-06-01"}],
        "items": [], "goals": {"monthly": 650, "savings": {"label": "Trip", "amount": 900}}}}))
    m = Store(data).money()
    assert m["goals"] == {"monthly": 650, "saveTarget": 900, "saveLabel": "Trip"}
    assert m["accounts"][0]["order"] == 0 and m["accounts"][0]["balance"] == 5
    s = Store(data)
    s.set_goals({"monthly": 700, "saveTarget": 1000, "saveLabel": "Car"})
    assert json.loads(data.read_text())["pantry"] == {"x": 1}
    assert s.money()["goals"] == {"monthly": 700, "saveTarget": 1000, "saveLabel": "Car"}


def test_import_with_old_style_savings_goal(tmp_path):
    seed = tmp_path / "s.json"
    seed.write_text(json.dumps({**SEED, "goals": {"monthly": 650, "savings": {"label": "Trip", "amount": 900}}}))
    s = Store(tmp_path / "m.json")
    s.import_file(seed)
    assert s.money()["goals"] == {"monthly": 650, "saveTarget": 900, "saveLabel": "Trip"}
