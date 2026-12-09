"""A scenario drafted from a real month (made-up data, temp HOME): amounts from actuals, missed items, recurring
unplanned spending, per-category roll-up, transfers, and the plan staying as it was."""
import copy
import json
import threading
import urllib.error
import urllib.request
from datetime import date

import pytest

from moneybeam.draft import draft_months, month_draft, normalize
from moneybeam.store import Invalid, Store
from moneybeam.web import serve

TODAY = date(2026, 11, 5)


def acc(id_, kind="checking", group="Personal"):
    return {"id": id_, "name": id_.title(), "kind": kind, "balance": 1000, "asOf": "2026-09-30", "group": group, "inOnly": False}


def it(id_, kind, amount, start, account, to=None, repeat="monthly", **kw):
    o = {"id": id_, "kind": kind, "name": id_.title(), "amount": amount, "start": start, "repeat": repeat,
         "category": "", "account": account, **kw}
    if to:
        o["to"] = to
    return o


def act(id_, d, amount, desc, account="chk", cat=""):
    return {"id": id_, "date": d, "amount": amount, "account": account, "description": desc, "category": cat,
            "source": "manual", "fp": id_, "note": ""}


def money():
    acts = [act("a-rent", "2026-10-02", -835, "RENT"), act("a-pay", "2026-10-03", 2000, "PAYROLL"),
            act("a-out", "2026-10-10", -200, "TO SAVINGS"), act("a-in", "2026-10-10", 200, "FROM CHK", "sav"),
            act("a-x1", "2026-10-20", -50, "MOVE", "chk"), act("a-x2", "2026-10-21", 50, "MOVE IN", "sav"),
            # coffee: 4 Tuesdays, store numbers differ
            act("c1", "2026-10-06", -4.5, "CORNER COFFEE #12", cat="food"), act("c2", "2026-10-13", -5.5, "Corner Coffee 0457", cat="food"),
            act("c3", "2026-10-20", -4.5, "CORNER COFFEE", cat="food"), act("c4", "2026-10-27", -5.5, "CORNER COFFEE #3", cat="food"),
            # a gym seen last month too
            act("g0", "2026-09-14", -30, "GYM CLUB", cat="fun"), act("g1", "2026-10-14", -31, "GYM CLUB", cat="fun"),
            # one-offs
            act("o1", "2026-10-08", -40, "SHELL OIL", cat="car"), act("o2", "2026-10-22", -60, "CHEVRON", cat="car"),
            act("o3", "2026-10-15", -25, "MOVIE NIGHT", cat="fun"), act("o4", "2026-10-16", -9, "MISC SHOP"),
            act("i1", "2026-10-17", 100, "BIRTHDAY GIFT")]
    return {"accounts": [acc("chk"), acc("sav", "savings")],
            "categories": [{"id": c, "name": c.title(), "color": "#888888"} for c in ("food", "fun", "car")],
            "items": [it("rent", "bill", 800, "2026-10-01", "chk"), it("pay", "deposit", 2000, "2026-10-03", "chk"),
                      it("netflix", "bill", 15, "2026-10-12", "chk"),          # planned, did not happen
                      it("fund", "transfer", 200, "2026-10-10", "chk", to="sav"),
                      it("insure", "bill", 300, "2026-06-20", "chk", repeat="quarterly"),   # next in December
                      it("old", "bill", 9, "2026-01-05", "chk", end="2026-09-05"),           # ended
                      it("trip", "bill", 400, "2026-10-04", "chk", repeat="once")],          # a past one-off
            "actuals": acts, "imports": [], "goals": {}, "scenarios": []}


def rows(d, status):
    return [r for r in d["rows"] if r["status"] == status]


def named(d, name):
    return next(r for r in d["rows"] if r["item"]["name"] == name)


def draft(m=None):
    return month_draft(m or money(), 2026, 10, TODAY)


def test_matched_bill_takes_the_actual_amount_and_keeps_its_repeat():
    r = named(draft(), "Rent")
    assert r["status"] == "matched" and r["checked"] is True
    assert r["item"]["amount"] == 835 and r["item"]["repeat"] == "monthly" and r["item"]["id"] == "rent" and r["plan"] == 800
    assert named(draft(), "Pay")["item"]["amount"] == 2000


def test_a_missed_planned_item_is_unchecked():
    r = named(draft(), "Netflix")
    assert r["status"] == "missed" and r["checked"] is False and r["item"]["amount"] == 15


def test_plan_items_with_dates_ahead_are_carried_and_finished_ones_dropped():
    d = draft()
    assert named(d, "Insure")["status"] == "carried" and named(d, "Insure")["checked"] is True
    names = [r["item"]["name"] for r in d["rows"]]
    assert "Old" not in names and "Trip" not in names  # ended; a one-off that is over


def test_repeated_unplanned_coffee_becomes_a_weekly_item_with_the_average():
    r = named(draft(), "Corner Coffee")
    assert r["status"] == "recurring" and r["item"]["repeat"] == "weekly" and r["item"]["amount"] == 5.0
    assert r["item"]["kind"] == "bill" and r["item"]["category"] == "food" and r["item"]["account"] == "chk"
    assert r["item"]["start"] == "2026-10-27"


def test_a_charge_seen_last_month_with_a_similar_amount_is_monthly():
    r = named(draft(), "Gym Club")
    assert r["status"] == "recurring" and r["item"]["repeat"] == "monthly" and r["item"]["amount"] == 31
    m = money()
    next(a for a in m["actuals"] if a["id"] == "g0")["amount"] = -90  # a very different amount last month: not the same habit
    assert not [r for r in draft(m)["rows"] if r["item"]["name"] == "Gym Club"]


def test_one_off_spending_rolls_up_per_category():
    d = draft()
    car, fun = named(d, "Everyday Car"), named(d, "Everyday Fun")
    assert car["status"] == "everyday" and car["item"]["amount"] == 100 and car["item"]["repeat"] == "monthly"
    assert fun["item"]["amount"] == 25 and named(d, "Everyday spending")["item"]["amount"] == 9
    assert not [r for r in d["rows"] if r["item"]["name"] in ("Shell Oil", "Chevron")]
    assert any("100.00" in n for n in d["notes"])  # the one-off income is mentioned, not drafted


def test_transfers_carry_over_matched_and_unplanned():
    d = draft()
    fund = named(d, "Fund")
    assert fund["status"] == "matched" and fund["item"]["kind"] == "transfer" and fund["item"]["to"] == "sav"
    new = rows(d, "transfer")
    assert len(new) == 1 and new[0]["item"]["amount"] == 50 and new[0]["item"]["account"] == "chk" and new[0]["item"]["to"] == "sav"
    # neither leg of a transfer is also drafted as spending or income
    assert not [r for r in d["rows"] if r["item"]["name"] in ("Move", "Move In", "To Savings", "From Chk")]


def test_the_draft_changes_nothing():
    m = money()
    before = copy.deepcopy(m)
    draft(m)
    assert m == before


def test_a_month_with_nothing_real_is_refused_and_months_are_listed():
    with pytest.raises(ValueError):
        month_draft(money(), 2026, 8, TODAY)
    assert draft_months(money(), TODAY) == ["2026-10", "2026-09"]


def test_normalize_strips_store_numbers_and_digits():
    assert normalize("SHELL OIL #4521") == normalize("shell oil 88") == "shell oil"
    assert normalize("Store 12 Corner-Coffee 0457") == "corner coffee"


# ---------- creating the scenario ----------

@pytest.fixture
def server(tmp_path):
    store = Store(tmp_path / "money.json")
    m = money()
    store.save_money(m)
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield store, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def call(url, body=None, method=None):
    req = urllib.request.Request(url, method=method or ("POST" if body is not None else "GET"),
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req))
    except urllib.error.HTTPError as e:
        return {"status": e.code, **json.load(e)}


def test_creating_from_a_reviewed_draft_writes_a_scenario_and_leaves_the_plan(server, monkeypatch):
    store, url = server
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-11-05")
    plan_before = json.dumps(store.money()["items"], sort_keys=True)
    d = call(url + "/api/month-draft?month=2026-10")
    assert d["from"] == "2026-12-01" and call(url + "/api/month-draft")["months"] == ["2026-10", "2026-09"]
    assert store.money()["scenarios"] == []  # nothing is written by asking for the draft
    keep = [r["item"] for r in d["rows"] if r["checked"]]
    next(i for i in keep if i["name"] == "Rent")["amount"] = 850  # edited on the sheet
    sc = call(url + "/api/scenarios", {"name": d["name"], "from": d["from"], "items": keep})
    assert "id" in sc, sc
    got = {i["name"]: i for i in store.money()["scenarios"][0]["items"]}
    assert got["Rent"]["amount"] == 850 and got["Rent"]["id"] == "rent" and "Netflix" not in got
    assert got["Corner Coffee"]["repeat"] == "weekly" and len({i["id"] for i in got.values()}) == len(got)
    assert json.dumps(store.money()["items"], sort_keys=True) == plan_before


def test_a_bad_draft_item_is_refused_and_writes_nothing(server):
    store, url = server
    r = call(url + "/api/scenarios", {"name": "x", "from": "2026-12-01", "items": [{"kind": "bill", "name": "Bad", "amount": -1, "start": "2026-10-01"}]})
    assert r["status"] == 400 and store.money()["scenarios"] == []
    assert call(url + "/api/month-draft?month=2026-08")["status"] == 400
