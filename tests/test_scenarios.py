"""Scenarios: what-if copies of the plan that take over from a date (made-up data, temp HOME)."""
import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest

from moneybeam.model import compute, effective_items, month_summary, repeating, timeline
from moneybeam.store import Invalid, Store
from moneybeam.web import serve

D = date.fromisoformat
TODAY = D("2026-01-10")
ACCOUNTS = [{"id": "chk", "name": "Checking", "kind": "checking", "balance": 1000, "asOf": "2026-01-01",
             "group": "Personal", "inOnly": False}]


def bill(id_, amount, start="2026-01-05", **kw):
    return {"id": id_, "kind": "bill", "name": id_.title(), "amount": amount, "start": start, "repeat": "monthly",
            "category": "", "account": "chk", **kw}


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "money.json")
    m = s.money()
    m["accounts"] = ACCOUNTS
    m["items"] = [bill("rent", 100), bill("netflix", 15, "2026-01-20"),
                  {**bill("pay", 500, "2026-01-02"), "kind": "deposit"}]
    s.save_money(m)
    return s


def amounts(items, item_id, lo="2026-01-01", hi="2026-06-30"):
    from moneybeam.model import occurrences
    return {d.isoformat(): it["amount"] for it in items if it["id"] == item_id for d in occurrences(it, D(lo), D(hi))}


def test_occurrences_switch_over_at_from(store):
    sc = store.scenario_create("Raise", "2026-03-01")
    m = store.money()
    store.upsert("items", {**bill("rent", 150), "id": "rent"}, sc["id"])
    m = store.money()
    got = amounts(effective_items(m, sc["id"]), "rent")
    assert got == {"2026-01-05": 100, "2026-02-05": 100, "2026-03-05": 150, "2026-04-05": 150,
                   "2026-05-05": 150, "2026-06-05": 150}
    plan = amounts(effective_items(m), "rent")
    assert set(plan.values()) == {100}


def test_month_sums_follow_the_scenario(store):
    sc = store.scenario_create("Raise", "2026-03-01")
    store.upsert("items", bill("rent", 150), sc["id"])
    m = store.money()
    acc = m["accounts"]
    feb = month_summary(effective_items(m, sc["id"]), acc, 2026, 2)
    mar = month_summary(effective_items(m, sc["id"]), acc, 2026, 3)
    assert feb["out"] == 115 and mar["out"] == 165  # rent 100 -> 150, netflix 15 stays
    st = compute(m, TODAY, 2026, 3, None, sc["id"])
    assert st["month"]["out"] == 165 and st["vsPlan"]["monthLeft"] == -50
    assert st["scenario"]["name"] == "Raise"
    assert compute(m, TODAY, 2026, 3)["scenario"] is None


def test_deleting_in_a_scenario_removes_only_from_then_on(store):
    sc = store.scenario_create("No netflix", "2026-03-01")
    store.delete("items", "netflix", sc["id"])
    m = store.money()
    assert list(amounts(effective_items(m, sc["id"]), "netflix", hi="2026-05-31")) == ["2026-01-20", "2026-02-20"]
    assert any(i["id"] == "netflix" for i in m["items"])  # still in the plan
    # the dropped item no longer shows as repeating, and the average month loses it
    rows = repeating(effective_items(m, sc["id"]), m["accounts"], D("2026-04-01"))
    assert "netflix" not in {r["id"] for r in rows["rows"]} and rows["out"] == 100


def test_editing_a_scenario_never_changes_the_plan(store):
    before = json.dumps(store.money()["items"], sort_keys=True)
    sc = store.scenario_create("What if", "2026-03-01")
    store.upsert("items", bill("rent", 999), sc["id"])
    store.upsert("items", bill("gym", 30), sc["id"])
    store.delete("items", "netflix", sc["id"])
    assert json.dumps(store.money()["items"], sort_keys=True) == before
    with pytest.raises(Invalid):  # an unknown scenario is an error, never a write into the plan
        store.upsert("items", bill("gym", 30), "nope")
    with pytest.raises(Invalid):
        store.delete("items", "rent", "nope")
    assert json.dumps(store.money()["items"], sort_keys=True) == before
    new = [i for i in store.money()["scenarios"][0]["items"] if i["id"] == "gym"]
    assert len(new) == 1 and not any(i["id"] == "gym" for i in store.money()["items"])


def test_create_copy_rename_from_save_as_delete(store):
    a = store.scenario_create("A", "2026-03-01")
    assert len(a["items"]) == 3 and a["created"]
    store.upsert("items", bill("rent", 150), a["id"])
    b = store.scenario_create("B", "2026-05-01", copy_of=a["id"])  # a copy of another scenario
    assert [i["amount"] for i in b["items"] if i["id"] == "rent"] == [150]
    c = store.scenario_duplicate(a["id"], "A copy")  # save as: same items, same start
    assert c["from"] == "2026-03-01" and c["items"] == store.scenario_of(store.money(), a["id"])["items"] and c["id"] != a["id"]
    store.upsert("items", bill("rent", 175), c["id"])
    assert [i["amount"] for i in store.scenario_of(store.money(), a["id"])["items"] if i["id"] == "rent"] == [150]
    r = store.scenario_update(a["id"], {"name": "Renamed", "from": "2026-04-01"})
    assert (r["name"], r["from"]) == ("Renamed", "2026-04-01") and len(r["items"]) == 3
    with pytest.raises(Invalid):
        store.scenario_update(a["id"], {"from": "soon"})
    with pytest.raises(Invalid):
        store.scenario_create("  ", "2026-03-01")
    store.scenario_delete(a["id"])
    assert [s["id"] for s in store.money()["scenarios"]] == [b["id"], c["id"]]
    assert len(store.money()["items"]) == 3
    with pytest.raises(Invalid):
        store.scenario_delete(a["id"])


def test_category_and_account_in_use_by_a_scenario_cannot_be_removed(store):
    sc = store.scenario_create("S", "2026-03-01")
    m = store.money()
    m["items"] = []  # only the scenario still uses the account
    store.save_money(m)
    from moneybeam.store import Conflict
    with pytest.raises(Conflict):
        store.delete("accounts", "chk")
    assert sc


def test_old_file_gets_empty_scenarios(tmp_path):
    p = tmp_path / "money.json"
    p.write_text(json.dumps({"money": {"categories": [], "accounts": [], "items": [bill("rent", 100)],
                                       "goals": {"monthly": 0, "saveTarget": 0, "saveLabel": ""}}}))
    s = Store(p)
    assert s.money()["scenarios"] == []
    s.save_money(s.money())  # the first write keeps a .bak copy
    assert json.loads(p.read_text())["money"]["scenarios"] == [] and list(tmp_path.glob("money.json.bak-*"))


def test_timeline_follows_the_scenario(store):
    sc = store.scenario_create("Raise", "2026-03-01")
    store.upsert("items", bill("rent", 150), sc["id"])
    m = store.money()
    end_plan = timeline(m["accounts"], effective_items(m), TODAY, years=1)["events"][-1]["total"]
    end_sc = timeline(m["accounts"], effective_items(m, sc["id"]), TODAY, years=1)["events"][-1]["total"]
    assert end_plan - end_sc == 50 * 11  # March 2026 to January 2027


def test_api_scenario_routes(store, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-01-10")
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(method, path, body=None):
        req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req))
    try:
        sc = call("POST", "/api/scenarios", {"name": "Raise", "from": "2026-03-01"})
        call("POST", f"/api/items?scenario={sc['id']}", {**bill("rent", 150), "id": "rent"})
        st = call("GET", f"/api/state?month=2026-03&scenario={sc['id']}")
        assert st["month"]["out"] == 165 and st["scenario"]["id"] == sc["id"]
        assert [s["id"] for s in st["data"]["scenarios"]] == [sc["id"]] and "items" not in st["data"]["scenarios"][0]
        assert call("GET", "/api/state?month=2026-03")["month"]["out"] == 115
        tl = call("GET", f"/api/timeline?scenario={sc['id']}")
        assert tl["plan"]["series"][-1][1] - tl["events"][-1]["total"] == 2950  # 59 months at $50 less
        assert "plan" not in call("GET", "/api/timeline")
        dup = call("POST", f"/api/scenarios/{sc['id']}/duplicate", {"name": "Copy"})
        call("POST", f"/api/scenarios/{dup['id']}", {"name": "Copy 2", "from": "2026-04-01"})
        call("DELETE", f"/api/items/rent?scenario={dup['id']}")
        assert [i["amount"] for i in store.money()["items"] if i["id"] == "rent"] == [100]
        call("DELETE", f"/api/scenarios/{dup['id']}")
        gone = call("GET", f"/api/state?scenario={dup['id']}")  # a scenario that is gone: the page shows the plan
        assert gone["scenario"] is None
        with pytest.raises(urllib.error.HTTPError) as e:
            call("POST", "/api/items?scenario=nope", bill("x", 1))
        assert e.value.code == 404  # an unknown scenario is a miss, not a bad request
    finally:
        srv.shutdown()
