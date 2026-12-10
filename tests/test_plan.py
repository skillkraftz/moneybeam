"""The Plan page: planned payments, house fund left against the floor, seed only when empty (made-up numbers)."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from moneybeam import plan
from moneybeam.store import Invalid, Store
from moneybeam.web import serve


def test_status_bands():
    assert plan.status(2600, 2000) == "green"
    assert plan.status(2250.01, 2000) == "green"
    assert plan.status(2250, 2000) == "amber"
    assert plan.status(2000, 2000) == "amber"
    assert plan.status(1999.99, 2000) == "red"


def test_summary_subtracts_only_unpaid():
    p = {"houseFund": 3255, "floor": 2000, "payments": [
        {"id": "a", "name": "A", "amount": 290, "due": "2026-12-10", "paid": False, "account": ""},
        {"id": "b", "name": "B", "amount": 100, "due": "2026-12-11", "paid": True, "account": ""},
        {"id": "c", "name": "C", "amount": 141.98, "due": "2026-12-18", "paid": False, "account": ""}]}
    s = plan.summary(p, [])
    assert s["unpaid"] == 431.98 and s["left"] == 2823.02 and s["status"] == "green" and s["checking"] is None
    assert s["room"] == 823.02


def test_checking_counts_in_left_only_when_entered():
    base = {"houseFund": 1000, "floor": 0, "payments": [
        {"id": "a", "name": "A", "amount": 100, "due": "2026-12-10", "paid": False, "account": ""}]}
    s = plan.summary(base, [])
    assert s["checking"] is None and s["left"] == 900
    s = plan.summary({**base, "checking": 150.5}, [])
    assert s["checking"] == 150.5 and s["left"] == 1050.5
    assert plan.summary({**base, "checking": 0}, [])["checking"] == 0


def test_settings_checking_and_updated_stamp(tmp_path):
    st = Store(tmp_path / "money.json")
    assert st.plan()["checking"] is None and st.plan()["updated"] is None
    r = st.plan_settings({"checking": "250.5"})
    assert r["checking"] == 250.5 and st.plan()["checking"] == 250.5
    assert len(st.plan()["updated"]) == 16 and st.plan()["updated"][10] == "T"  # local YYYY-MM-DDTHH:MM
    assert st.plan_settings({"checking": ""})["checking"] is None  # cleared = not entered
    assert st.plan_settings({"checking": None})["checking"] is None
    with pytest.raises(Invalid):
        st.plan_settings({"checking": "abc"})
    assert st.plan()["houseFund"] == 3255  # untouched


def test_seed_when_empty_only(tmp_path):
    st = Store(tmp_path / "money.json")
    p = st.plan()
    assert [(x["name"], x["amount"], x["due"]) for x in p["payments"]] == [
        ("Windshield", 290, "2026-12-10"), ("RG&E", 141.98, "2026-12-18"),
        ("AlgoViewz close", 620, "2026-12-31"), ("Credit card", 35, "2026-12-31")]
    assert p["houseFund"] == 3255 and p["floor"] == 2000
    ids = [x["id"] for x in st.plan()["payments"]]
    assert ids == [x["id"] for x in p["payments"]]  # stable before any write
    for x in list(p["payments"]):
        st.plan_delete(x["id"])
    assert st.plan()["payments"] == []  # emptied on purpose: not seeded again
    assert Store(tmp_path / "money.json").plan()["payments"] == []


def test_existing_plan_is_not_reseeded(tmp_path):
    st = Store(tmp_path / "money.json")
    st.plan_upsert({"name": "Mine", "amount": 5, "due": "2026-12-20"})
    names = [x["name"] for x in st.plan()["payments"]]
    assert "Mine" in names
    st2 = Store(tmp_path / "money.json")
    assert [x["name"] for x in st2.plan()["payments"]] == names


def test_upsert_validates_and_patches(tmp_path):
    st = Store(tmp_path / "money.json")
    pid = st.plan()["payments"][0]["id"]
    st.plan_upsert({"id": pid, "amount": 300.5, "_patch": True})
    row = next(x for x in st.plan()["payments"] if x["id"] == pid)
    assert row["amount"] == 300.5 and row["name"] == "Windshield"
    st.plan_upsert({"id": pid, "paid": True, "_patch": True})
    assert next(x for x in st.plan()["payments"] if x["id"] == pid)["paid"] is True
    for bad in ({"name": "", "amount": 1, "due": "2026-12-01"}, {"name": "x", "amount": -1, "due": "2026-12-01"},
                {"name": "x", "amount": 1, "due": "soon"}, {"name": "x", "amount": 1, "due": "2026-12-01", "account": "nope"}):
        with pytest.raises(Invalid):
            st.plan_upsert(bad)


def test_plan_does_not_touch_money_or_rge(tmp_path):
    st = Store(tmp_path / "money.json")
    st.rge_import([{"id": "2026-01-01"}], [])
    st.plan_upsert({"name": "X", "amount": 1, "due": "2026-12-20"})
    assert st.rge()["bills"] == [{"id": "2026-01-01"}]


def call(base, method, path, body=None):
    req = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req))
    except urllib.error.HTTPError as e:
        return {"status": e.code, **json.loads(e.read())}


def test_api(tmp_path):
    srv = serve(Store(tmp_path / "money.json"), 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        j = call(base, "GET", "/api/plan")
        assert j["summary"]["left"] == 3255 - 290 - 141.98 - 620 - 35 and len(j["payments"]) == 4
        pid = j["payments"][0]["id"]
        j = call(base, "POST", "/api/plan/payments", {"id": pid, "paid": True, "_patch": True})
        assert j["paid"] is True
        j = call(base, "GET", "/api/plan")
        assert j["summary"]["unpaid"] == 141.98 + 620 + 35 and j["summary"]["status"] == "green"
        assert call(base, "POST", "/api/plan/settings", {"houseFund": 2200})["houseFund"] == 2200
        assert call(base, "GET", "/api/plan")["summary"]["status"] == "red"
        assert call(base, "POST", "/api/plan/payments", {"name": "", "amount": 1, "due": "2026-12-01"})["status"] == 400
        assert call(base, "DELETE", "/api/plan/payments/" + pid) == {"ok": True}
        assert call(base, "DELETE", "/api/plan/payments/" + pid)["status"] == 404
        assert "Plan" in urllib.request.urlopen(base + "/plan").read().decode()
    finally:
        srv.shutdown()


def test_paid_date_stored_cleared_and_editable(tmp_path, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-12-10")
    st = Store(tmp_path / "money.json")
    pid = st.plan()["payments"][0]["id"]
    row = st.plan_upsert({"id": pid, "paid": True, "_patch": True})
    assert row["paidOn"] == "2026-12-10"  # today when marked paid
    row = st.plan_upsert({"id": pid, "paidOn": "2026-12-08", "_patch": True})
    assert row["paid"] is True and row["paidOn"] == "2026-12-08"  # editable, kept on later patches
    assert st.plan_upsert({"id": pid, "amount": 5, "_patch": True})["paidOn"] == "2026-12-08"
    with pytest.raises(Invalid):
        st.plan_upsert({"id": pid, "paidOn": "soon", "_patch": True})
    row = st.plan_upsert({"id": pid, "paid": False, "_patch": True})
    assert row["paid"] is False and row["paidOn"] == ""  # unpaid has no paid date
    assert st.plan_upsert({"id": pid, "paidOn": "2026-12-01", "_patch": True})["paidOn"] == ""


def test_summary_after_all_and_all_paid():
    pay = {"id": "a", "name": "A", "amount": 100, "due": "2026-12-10", "paid": False, "account": ""}
    p = {"houseFund": 1000, "floor": 0, "payments": [pay]}
    s = plan.summary(p, [])
    assert s["now"] == 1000 and s["left"] == 900 and s["unpaidCount"] == 1 and s["allPaid"] is False
    s = plan.summary({**p, "payments": [{**pay, "paid": True}]}, [])
    assert s["allPaid"] is True and s["unpaidCount"] == 0 and s["now"] == 1000 and s["left"] == 1000
    assert plan.summary({**p, "checking": 50}, [])["now"] == 1050  # checking counts in "now" only when entered


def test_sorted_by_due_paid_last(tmp_path):
    st = Store(tmp_path / "money.json")
    st.plan_upsert({"id": "windshield", "paid": True, "_patch": True})
    pays = st.plan()["payments"]
    assert [p["id"] for p in pays][-1] == "windshield"
    unpaid = [p["due"] for p in pays if not p["paid"]]
    assert unpaid == sorted(unpaid)
