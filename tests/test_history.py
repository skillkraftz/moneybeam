"""Actuals under the plan: coverage, matching, transfer pairs, re-anchor, timeline history (made-up data, temp HOME)."""
import json
import threading
import urllib.request
from datetime import date

import pytest

from moneybeam import history
from moneybeam.model import compute, effective_items, projection, timeline
from moneybeam.store import Store
from moneybeam.web import serve

D = date.fromisoformat
TODAY = D("2026-10-20")


def acc(id_, kind="checking", balance=0, group="Personal", asof="2026-09-30"):
    return {"id": id_, "name": id_.title(), "kind": kind, "balance": balance, "asOf": asof, "group": group, "inOnly": False}


def it(id_, kind, amount, start, account, to=None, repeat="monthly", **kw):
    o = {"id": id_, "kind": kind, "name": id_.title(), "amount": amount, "start": start, "repeat": repeat,
         "category": "", "account": account, **kw}
    if to:
        o["to"] = to
    return o


def act(id_, date_, amount, account="chk", desc=None, **kw):
    return {"id": id_, "date": date_, "amount": amount, "account": account, "description": desc or id_, "category": "",
            "source": "manual", "fp": id_, "note": "", **kw}


def money(actuals=(), imports=(), items=None, accounts=None):
    return {"accounts": accounts or [acc("chk", balance=1000), acc("sav", "savings", 500), acc("card", "credit", 200),
                                     acc("solo", balance=300, group="Other")],
            "items": items if items is not None else [
                it("rent", "bill", 800, "2026-10-01", "chk"), it("pay", "deposit", 2000, "2026-10-03", "chk"),
                it("netflix", "bill", 15, "2026-10-12", "chk"), it("fund", "transfer", 200, "2026-10-10", "chk", to="sav")],
            "actuals": list(actuals), "imports": list(imports), "categories": [], "goals": {}, "scenarios": []}


OCT = [act("a-rent", "2026-10-02", -800), act("a-pay", "2026-10-03", 2010), act("a-gas", "2026-10-06", -40),
       act("a-out", "2026-10-10", -200, desc="TRANSFER HOUSE FUND"), act("a-in", "2026-10-10", 200, "sav", "FROM CHECKING")]


# ---------- coverage ----------

def test_covered_through_is_the_later_of_last_actual_and_statement_end():
    m = money(OCT, [{"id": "b1", "account": "chk", "statementEnd": "2026-10-15", "from": "2026-10-02", "to": "2026-10-10"}])
    c = history.coverage(m)
    assert c["chk"] == {"from": "2026-10-02", "to": "2026-10-15"}
    assert c["sav"] == {"from": "2026-10-10", "to": "2026-10-10"}
    assert "card" not in c


def test_coverage_switches_an_account_from_actuals_to_plan():
    m = money(OCT[:3], [])
    p = projection(m["accounts"], m["items"], TODAY, group="Personal", hist=history.build(m))
    # chk: 1000 + actuals through 10-06 (-800 +2010 -40); then only the plan: fund -200 on 10-10, netflix -15 on 10-12
    assert p["days"]["2026-10-20"] == 2170 - 200 - 15
    # the plan alone would have taken rent 800, pay 2000, fund 200 and netflix 15 by then
    plan = projection(m["accounts"], m["items"], TODAY, group="Personal")
    assert plan["days"]["2026-10-20"] == 1000 - 800 + 2000 - 200 - 15


def test_account_without_actuals_is_unchanged():
    m = money(OCT)
    hist = history.build(m)
    accounts = [a for a in m["accounts"] if a["id"] == "solo"]
    items = [it("gym", "bill", 30, "2026-10-05", "solo")]
    assert projection(accounts, items, TODAY, hist=hist) == projection(accounts, items, TODAY)
    assert timeline(accounts, items, TODAY, years=1, hist=hist) == timeline(accounts, items, TODAY, years=1)
    # and with no actuals at all there is nothing to build
    assert history.build(money()) is None


def test_actuals_before_asof_do_not_move_the_balance():
    m = money([act("old", "2026-09-20", -500), act("new", "2026-10-02", -100)])
    p = projection(m["accounts"], [], TODAY, group="Personal", hist=history.build(m))
    assert p["days"]["2026-10-20"] == 1000 - 100


# ---------- matching ----------

def occ_match(m, lo="2026-10-01", hi="2026-10-31", items=None):
    return history.match(m, items if items is not None else m["items"], None, D(lo), D(hi))


def test_match_date_and_amount_tolerance():
    items = [it("rent", "bill", 100, "2026-10-10", "chk", repeat="once")]
    for gap, amount, ok in [(5, -100, True), (-5, -100, True), (6, -100, False), (0, -110, True), (0, -90, True),
                            (0, -110.5, False), (0, -89, False)]:
        day = D("2026-10-10").toordinal() + gap
        m = money([act("a", date.fromordinal(day).isoformat(), amount)], items=items)
        r = occ_match(m, items=items)
        assert bool(r["matched"]) is ok, (gap, amount)
        assert (r["unplanned"] == []) is ok
    m = money([act("a", "2026-10-12", -105)], items=items)
    got = occ_match(m, items=items)["matched"][0]
    assert (got["item"], got["date"], got["actual"], got["days"], got["amount"]) == ("rent", "2026-10-10", "a", 2, 5)


def test_match_uses_each_occurrence_and_actual_once_best_first():
    weekly = [it("coffee", "bill", 10, "2026-10-05", "chk", repeat="weekly")]  # 10-05, 10-12, 10-19, 10-26
    m = money([act("far", "2026-10-09", -10), act("near", "2026-10-12", -10)], items=weekly)
    r = occ_match(m, items=weekly)
    got = {x["actual"]: x["date"] for x in r["matched"]}
    assert len(got) == 2
    assert got["near"] == "2026-10-12"  # the exact day wins the 10-12 occurrence
    assert sum(1 for x in r["matched"] if x["date"] == "2026-10-12") == 1
    one = [it("rent", "bill", 800, "2026-10-01", "chk", repeat="once")]
    m = money([act("a1", "2026-10-01", -800), act("a2", "2026-10-02", -800)], items=one)
    r = occ_match(m, items=one)
    assert [x["actual"] for x in r["matched"]] == ["a1"] and r["unplanned"] == ["a2"]


def test_missed_and_unplanned():
    m = money(OCT, [{"id": "b1", "account": "chk", "statementEnd": "2026-10-15", "from": "2026-10-02", "to": "2026-10-10"}])
    r = occ_match(m)
    assert {x["item"] for x in r["matched"]} == {"rent", "pay", "fund"}
    assert r["unplanned"] == ["a-gas"]  # the savings side of the transfer is the same event
    assert r["missed"] == [{"item": "netflix", "date": "2026-10-12"}]  # planned, covered through 10-15, nothing happened


def test_netflix_missed_only_in_the_covered_period():
    m = money(OCT[:3], [{"id": "b1", "account": "chk", "statementEnd": "2026-10-15", "from": "2026-10-02", "to": "2026-10-06"}])
    r = occ_match(m)
    assert r["missed"] == [{"item": "fund", "date": "2026-10-10"}, {"item": "netflix", "date": "2026-10-12"}]
    m = money(OCT[:3])  # covered through 10-06 only: nothing after it can be missed
    assert occ_match(m)["missed"] == []
    assert history.match(money(), money()["items"], None, D("2026-10-01"), D("2026-10-31"))["missed"] == []  # no actuals


def test_missed_not_before_the_first_actual():
    m = money([act("late", "2026-10-15", -1)])
    assert occ_match(m)["missed"] == []  # rent on 10-01 is before real data starts


# ---------- transfers ----------

def test_pairs_are_one_to_one_and_need_two_accounts():
    acts = [act("o1", "2026-10-10", -200), act("i1", "2026-10-11", 200, "sav"), act("i2", "2026-10-12", 200, "card"),
            act("same", "2026-10-10", 200, "chk"), act("far", "2026-10-20", 200, "sav")]
    assert history.pair_transfers(acts) == {"o1": "i1", "i1": "o1"}  # nearest date; same account and far dates never pair


def test_transfer_actuals_are_not_income_or_spending_inside_the_view():
    m = money(OCT)
    whole = history.actual_month(m, 2026, 10)
    assert (whole["in"], whole["out"], whole["transferIn"], whole["transferOut"]) == (2010, 840, 0, 0)
    assert [w["total"] for w in whole["where"]] == [840]
    # a group view of Personal still has both sides; the card-less, savings-less Other view has neither
    assert history.actual_month(m, 2026, 10, "Other")["count"] == 0
    # crossing a group counts as transfer in / out
    m["accounts"][1]["group"] = "Savers"
    per, sav = history.actual_month(m, 2026, 10, "Personal"), history.actual_month(m, 2026, 10, "Savers")
    assert (per["out"], per["transferOut"]) == (1040, 200) and sav["in"] == 200 and sav["transferIn"] == 200
    assert {"category": "", "label": "Transfers out", "transfer": True, "total": 200} in per["where"]


def test_manual_flag_covers_a_pair_that_is_not_imported():
    m = money([act("o", "2026-10-10", -200, desc="TRANSFER OUT", transfer=True), act("p", "2026-10-11", -50)])
    r = history.actual_month(m, 2026, 10)
    assert (r["out"], r["transferOut"]) == (250, 200) and [w["total"] for w in r["where"] if not w.get("transfer")] == [50]
    # a flagged actual still matches a planned transfer item
    items = [it("fund", "transfer", 200, "2026-10-10", "chk", to="sav")]
    assert [x["item"] for x in occ_match(money(m["actuals"], items=items), items=items)["matched"]] == ["fund"]


# ---------- re-anchor ----------

def test_reanchor_offer_and_difference():
    b = {"id": "b1", "account": "chk", "statementEnd": "2026-10-31", "endBalance": 2000, "at": "2026-11-01T10:00:00"}
    m = money(OCT[:3], [b])
    r = history.reanchor(m)
    assert r == [{"account": "chk", "name": "Chk", "balance": 2000.0, "asOf": "2026-10-31", "computed": 2170.0,
                  "difference": -170.0, "batch": "b1"}]
    assert history.reanchor(m, "Other") == []
    m["accounts"][0]["asOf"] = "2026-10-31"  # already anchored on that day
    assert history.reanchor(m) == []
    del b["endBalance"]
    m["accounts"][0]["asOf"] = "2026-09-30"
    assert history.reanchor(m) == []
    b["endBalance"] = 150
    m = money([act("pay", "2026-10-05", -50, "card"), act("buy", "2026-10-06", 20, "card")], [dict(b, account="card")])
    r = history.reanchor(m)[0]  # a card: owed 200, a $50 charge and a $20 payment -> owed 230
    assert (r["computed"], r["difference"]) == (230.0, -80.0)


def test_reanchor_uses_the_latest_statement():
    old = {"id": "b1", "account": "chk", "statementEnd": "2026-10-15", "endBalance": 1.0, "at": "2026-11-09T00:00:00"}
    new = {"id": "b2", "account": "chk", "statementEnd": "2026-10-31", "endBalance": 2.0, "at": "2026-11-01T00:00:00"}
    assert history.reanchor(money([], [old, new]))[0]["batch"] == "b2"


# ---------- timeline history ----------

def test_timeline_history_starts_at_the_earliest_actual():
    m = money(OCT, [{"id": "b1", "account": "chk", "statementEnd": "2026-10-15", "from": "2026-10-02", "to": "2026-10-10"}])
    tl = timeline(m["accounts"], m["items"], TODAY, years=1, hist=history.build(m))
    assert (tl["start"], tl["today"]) == ("2026-10-02", "2026-10-20")
    assert tl["events"][0]["date"] == "2026-10-02" and tl["events"][0]["actual"] is True
    # the past is walked back from the 9-30 balance: the accounts begin where they began
    assert {a["id"]: a["start"] for a in tl["accounts"]}["chk"] == 1000
    first = tl["events"][0]
    assert first["balance"] == 1000 - 800  # rent, on 10-02
    assert any(e.get("transfer") for e in tl["events"] if e["date"] == "2026-10-10")
    # after coverage (10-15) the plan resumes: netflix 10-12 is inside coverage and has no actual, so it never lands
    plan_days = [e["date"] for e in tl["events"] if not e.get("actual") and e["date"] < "2026-11-01"]
    assert "2026-10-12" not in plan_days and "2026-11-01" in [e["date"] for e in tl["events"]]
    # an account with no actuals changes nothing: no history means today
    none = timeline(m["accounts"], m["items"], TODAY, years=1)
    assert none["start"] == "2026-10-20" and "actual" not in json.dumps(none["events"])


def test_timeline_history_is_at_most_two_years():
    m = money([act("ancient", "2020-01-01", -5), act("recent", "2026-10-01", -5)])
    m["accounts"][0]["asOf"] = "2019-12-31"
    tl = timeline(m["accounts"], [], TODAY, years=1, hist=history.build(m))
    assert tl["start"] == "2024-10-20"
    assert all(e["date"] >= "2024-10-20" for e in tl["events"])


def test_timeline_past_is_walked_back_from_asof():
    m = money([act("x", "2026-09-10", -100), act("y", "2026-09-25", 50)])
    tl = timeline(m["accounts"], [], TODAY, years=1, hist=history.build(m))
    assert tl["start"] == "2026-09-10"
    assert {a["id"]: a["start"] for a in tl["accounts"]}["chk"] == 1000 + 100 - 50
    assert [e["balance"] for e in tl["events"]] == [1050 - 100, 1000]  # lands on the real balance on the asOf day


def test_scenario_shows_the_same_past():
    m = money(OCT, [{"id": "b1", "account": "chk", "statementEnd": "2026-10-15", "from": "2026-10-02", "to": "2026-10-10"}])
    m["scenarios"] = [{"id": "s1", "name": "Cheaper rent", "from": "2026-10-25", "created": "2026-10-01",
                       "items": [dict(i, amount=700 if i["id"] == "rent" else i["amount"]) for i in m["items"]]}]
    hist = history.build(m)
    plan = timeline(m["accounts"], effective_items(m), TODAY, years=1, hist=hist)
    sc = timeline(m["accounts"], effective_items(m, "s1"), TODAY, years=1, hist=hist)
    past = lambda t: [e for e in t["events"] if e["date"] <= "2026-10-15"]
    assert past(plan) == past(sc) and past(sc)
    assert plan["start"] == sc["start"]
    # a scenario's own plan part begins after coverage: its November rent is 700, the plan's 800
    rent = lambda t: [e["amount"] for e in t["events"] if e["name"] == "Rent" and e["date"] == "2026-11-01"]
    assert rent(plan) == [-800] and rent(sc) == [-700]
    out = compute(m, TODAY, 2026, 10, scenario="s1")
    assert [a["id"] for a in out["actuals"]] and out["match"]["matched"]


# ---------- API ----------

def test_api_carries_matching_history_and_the_transfer_flag(tmp_path):
    s = Store(tmp_path / "money.json")
    m = s.money()
    m.update({k: v for k, v in money(OCT).items() if k in ("accounts", "items", "actuals")})
    m["actuals"] = []
    s.save_money(m)
    s.import_actuals({"account": "chk", "statementEnd": "2026-10-15", "endBalance": 123,
                      "transactions": [{"date": "2026-10-02", "amount": -800, "description": "Rent"},
                                       {"date": "2026-10-09", "amount": -77, "description": "Mystery"}]})
    srv = serve(s, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(method, path, body=None):
        req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())

    import os
    os.environ["MONEYBEAM_TODAY"] = "2026-10-20"
    try:
        st = call("GET", "/api/state?month=2026-10")
        assert [x["item"] for x in st["match"]["matched"]] == ["rent"] and len(st["match"]["unplanned"]) == 1
        assert st["actualMonth"]["out"] == 877 and st["reanchor"][0]["balance"] == 123
        mystery = next(a for a in st["actuals"] if a["description"] == "Mystery")
        assert mystery["xfer"] is False
        call("POST", "/api/actuals", dict(mystery, transfer=True))
        st = call("GET", "/api/state?month=2026-10")
        assert st["actualMonth"]["transferOut"] == 77 and next(a for a in st["actuals"] if a["id"] == mystery["id"])["xfer"]
        tl = call("GET", "/api/timeline")
        assert tl["start"] == "2026-10-02" and tl["covered"]["chk"] == "2026-10-15"
    finally:
        del os.environ["MONEYBEAM_TODAY"]
        srv.shutdown()
