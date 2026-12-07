"""The Views numbers: actual vs plan at coverage, transfers, groups, scenarios, plan vs actual, yearly cost (made-up data)."""
import json
import threading
import urllib.request
from datetime import date

import pytest

from moneybeam import views
from moneybeam.store import Store
from moneybeam.web import serve

TODAY = date(2026, 10, 20)


def acc(id_, kind="checking", group="Personal", asof="2026-01-01"):
    return {"id": id_, "name": id_.title(), "kind": kind, "balance": 0, "asOf": asof, "group": group, "inOnly": False}


def it(id_, kind, amount, start, account, repeat="monthly", to=None, category="", **kw):
    o = {"id": id_, "kind": kind, "name": id_.title(), "amount": amount, "start": start, "repeat": repeat,
         "category": category, "account": account, **kw}
    if to:
        o["to"] = to
    return o


def act(id_, d, amount, account="chk", category="", **kw):
    return {"id": id_, "date": d, "amount": amount, "account": account, "description": id_.upper(), "category": category,
            "source": "manual", "fp": id_, "note": "", **kw}


def money(actuals=(), items=None, accounts=None, scenarios=()):
    return {"accounts": accounts or [acc("chk"), acc("sav", "savings"), acc("solo", group="Other")],
            "items": items if items is not None else [
                it("pay", "deposit", 2000, "2026-01-03", "chk"), it("rent", "bill", 800, "2026-01-02", "chk", category="home"),
                it("fund", "transfer", 200, "2026-01-10", "chk", to="sav")],
            "actuals": list(actuals), "imports": [], "categories": [{"id": "home", "name": "Rent", "color": "#7a4fd1"}],
            "goals": {}, "scenarios": list(scenarios)}


def by_month(v):
    return {m["month"]: m for m in v["months"]}


# ---------- the axis ----------

def test_axis_is_half_past_half_future():
    for n in views.RANGES:
        ax = views.axis(TODAY, n)
        assert len(ax) == n
        assert sum(k == "past" for _, _, k in ax) == n // 2
        assert [k for _, _, k in ax].count("now") == 1 and ax[n // 2][:2] == (2026, 10)
    assert views.axis(TODAY, 6)[0][:2] == (2026, 7)
    with pytest.raises(ValueError):
        views.axis(TODAY, 7)


def test_months_before_any_data_are_empty_not_zero():
    m = money([act("a1", "2026-02-02", -750)], items=[it("gig", "deposit", 100, "2026-01-05", "solo")])
    v = views.views(m, TODAY, 24)
    early = by_month(v)["2025-12"]
    assert early["data"] is False and early["in"] is None and early["net"] is None
    assert by_month(v)["2026-01"]["data"] is True  # asOf is Jan 1: from there it is $0, not unknown
    assert all(g["net"][0] is None for g in v["byGroup"]) and all(g["net"][-1] is not None for g in v["byGroup"])
    assert "2025-12" not in v["planVsActual"]["months"]


# ---------- actual vs plan at coverage ----------

def test_actuals_then_plan_switch_at_covered_through():
    m = money([act("a1", "2026-09-02", -750), act("a2", "2026-09-03", 2100), act("a3", "2026-10-05", -60)])
    v = by_month(views.views(m, TODAY, 12))
    assert (v["2026-09"]["in"], v["2026-09"]["out"]) == (2100, 750)  # real, not the plan's 2000 / 800
    # chk is covered through Oct 5: October takes the actual spend (60) and the plan's rent (Oct 1) is replaced; the Oct 3 pay too
    assert (v["2026-10"]["in"], v["2026-10"]["out"]) == (0, 60)
    assert v["2026-11"]["in"] == 2000 and v["2026-11"]["out"] == 800  # after coverage: the plan
    assert v["2026-09"]["kind"] == "past" and v["2026-10"]["kind"] == "now" and v["2026-11"]["kind"] == "future"


def test_account_without_actuals_follows_the_plan_from_its_asof_day():
    m = money(accounts=[acc("chk", asof="2026-10-15"), acc("sav", "savings")])
    v = by_month(views.views(m, TODAY, 12))
    assert v["2026-09"]["in"] == 0 and v["2026-09"]["out"] == 0  # before asOf: nothing known
    assert v["2026-11"]["out"] == 800


def test_categories_sum_bills_and_spending_actuals():
    m = money([act("a1", "2026-09-02", -750, category="home"), act("a2", "2026-09-04", -20, category="")])
    v = by_month(views.views(m, TODAY, 12))
    assert v["2026-09"]["cats"] == {"home": 750, "": 20}
    assert by_month(views.views(m, TODAY, 12))["2026-12"]["cats"] == {"home": 800}


# ---------- transfers ----------

def test_transfers_inside_the_view_are_left_out_plan_and_actual():
    m = money([act("o", "2026-09-10", -200), act("i", "2026-09-10", 200, "sav")])
    v = by_month(views.views(m, TODAY, 12))
    assert (v["2026-09"]["in"], v["2026-09"]["out"]) == (0, 0)  # the pair is one transfer
    assert (v["2026-12"]["in"], v["2026-12"]["out"]) == (2000, 800)  # the plan's 200 transfer is not out either


def test_a_transfer_crossing_the_group_edge_counts_inside():
    m = money(items=[it("send", "transfer", 150, "2026-01-05", "chk", to="solo")])
    personal = by_month(views.views(m, TODAY, 12, group="Personal"))["2026-12"]
    other = by_month(views.views(m, TODAY, 12, group="Other"))["2026-12"]
    assert (personal["in"], personal["out"]) == (0, 150)
    assert (other["in"], other["out"]) == (150, 0)
    assert by_month(views.views(m, TODAY, 12))["2026-12"]["out"] == 0  # both sides in All


# ---------- group filter ----------

def test_group_filter_and_groups_side_by_side():
    items = [it("pay", "deposit", 2000, "2026-01-03", "chk"), it("gig", "deposit", 300, "2026-01-04", "solo"),
             it("tool", "bill", 50, "2026-01-05", "solo")]
    m = money(items=items)
    v = views.views(m, TODAY, 6)
    nov = [x["month"] for x in v["months"]].index("2026-11")
    assert by_month(views.views(m, TODAY, 6, group="Other"))["2026-11"]["net"] == 250
    assert by_month(views.views(m, TODAY, 6, group="Personal"))["2026-11"]["net"] == 2000
    assert v["months"][nov]["net"] == 2250
    assert {g["group"]: g["net"][nov] for g in v["byGroup"]} == {"Other": 250, "Personal": 2000}
    assert views.views(m, TODAY, 6, group="Other")["byGroup"] is None


# ---------- scenarios ----------

def test_a_scenario_changes_only_the_future_months():
    rent_up = it("rent", "bill", 1000, "2026-01-02", "chk", category="home")
    sc = {"id": "s1", "name": "Rent up", "from": "2026-12-01", "created": "2026-10-01", "items": [rent_up]}
    m = money([act("a1", "2026-09-02", -800, category="home")], scenarios=[sc])
    plan = by_month(views.views(m, TODAY, 12))
    what = by_month(views.views(m, TODAY, 12, scenario="s1"))
    for k in ("2026-09", "2026-10", "2026-11"):
        assert plan[k] == what[k], k
    assert plan["2026-12"]["out"] == 800 and what["2026-12"]["out"] == 1000
    assert what["2027-03"]["out"] == 1000


# ---------- plan vs actual ----------

def test_plan_vs_actual_cells_and_unplanned_row():
    m = money([act("a-rent", "2026-09-02", -830, category="home"), act("a-pay", "2026-09-03", 2000),
               act("a-coffee", "2026-09-08", -4.5, category="")])
    pva = views.views(m, TODAY, 12)["planVsActual"]
    assert pva["months"] == ["2026-09"]  # the other past months have nothing in them: no column
    rows = {r["category"]: r for r in pva["rows"]}
    sep = pva["months"].index("2026-09")
    home = rows["home"]["cells"][sep]
    assert (home["planned"], home["actual"], home["diff"]) == (800, 830, 30)
    assert home["tx"] == [{"date": "2026-09-02", "name": "A-RENT", "amount": 830, "kind": "matched"}]
    un = rows[views.UNPLANNED]["cells"][sep]
    assert (un["planned"], un["actual"]) == (0, 4.5) and un["tx"][0]["kind"] == "unplanned"
    assert pva["rows"][-1]["category"] == views.UNPLANNED


def test_a_missed_bill_is_planned_with_no_actual():
    m = money([act("a-pay", "2026-09-01", 2000), act("a-late", "2026-09-28", -5)])
    cell = {r["category"]: r for r in views.views(m, TODAY, 12)["planVsActual"]["rows"]}["home"]["cells"][-1]
    assert (cell["planned"], cell["actual"]) == (800, 0) and cell["tx"][0]["kind"] == "missed"


# ---------- yearly cost ----------

@pytest.mark.parametrize("repeat,times", [("weekly", 52), ("biweekly", 26), ("monthly", 12), ("quarterly", 4),
                                          ("semiannual", 2), ("yearly", 1), ("once", 0)])
def test_yearly_cost_per_repeat_kind(repeat, times):
    assert views.yearly_cost({"amount": 10, "repeat": repeat}) == 10 * times


def test_yearly_costs_list_sorted_with_totals_and_skips_deposits_once_and_ended():
    items = [it("gym", "bill", 30, "2026-01-01", "chk"), it("ins", "bill", 600, "2026-02-01", "chk", repeat="semiannual"),
             it("tv", "bill", 10, "2026-01-01", "chk", repeat="weekly"), it("pay", "deposit", 2000, "2026-01-03", "chk"),
             it("trip", "bill", 500, "2026-11-01", "chk", repeat="once"), it("old", "bill", 9, "2025-01-01", "chk", end="2026-02-01"),
             it("fund", "transfer", 100, "2026-01-01", "chk", to="sav")]
    y = views.views(money(items=items), TODAY, 12)["yearly"]
    assert [(r["id"], r["yearly"]) for r in y["rows"]] == [("ins", 1200), ("tv", 520), ("gym", 360)]
    assert y["total"] == 2080 and y["perMonth"] == round(2080 / 12, 2)
    assert y["rows"][0]["perMonth"] == 100


# ---------- the endpoint ----------

def test_api_views_and_page(tmp_path, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-10-20")
    store = Store(tmp_path / "money.json")
    seed = tmp_path / "seed.json"
    m = money()
    seed.write_text(json.dumps({k: m[k] for k in ("accounts", "items", "categories", "goals")}))
    store.import_file(seed)
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        j = json.load(urllib.request.urlopen(base + "/api/views?months=6&group=Personal"))
        assert len(j["months"]) == 6 and j["group"] == "Personal" and j["byGroup"] is None
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/api/views?months=5")
        assert e.value.code == 400
        assert b"Views" in urllib.request.urlopen(base + "/views").read()
    finally:
        srv.shutdown()


def test_yearly_lists_a_bill_once_with_a_scenario_that_changes_its_amount_mid_year():
    from moneybeam.model import effective_items, month_summary
    today = date(2026, 10, 1)
    items = [it("gym", "bill", 30, "2026-01-01", "chk"), it("tv", "bill", 10, "2026-01-01", "chk", repeat="weekly")]
    scen = {"id": "s", "name": "S", "from": "2027-02-01", "created": "2026-09-01",
            "items": [it("gym", "bill", 50, "2026-01-01", "chk"), it("tv", "bill", 10, "2026-01-01", "chk", repeat="weekly")]}
    m = money(items=items, scenarios=[scen])
    y = views.views(m, today, 12, scenario="s")["yearly"]
    ids = [r["id"] for r in y["rows"]]
    assert sorted(ids) == ["gym", "tv"]  # once each
    gym = next(r for r in y["rows"] if r["id"] == "gym")
    assert gym["yearly"] == 4 * 30 + 8 * 50  # Oct-Jan at 30, Feb-Sep at 50
    # the yearly total equals what the calendar shows for the same twelve months
    eff = effective_items(m, "s")
    cal = 0.0
    for k in range(12):
        yy, mm = divmod(today.year * 12 + today.month - 1 + k, 12)
        cal += month_summary(eff, m["accounts"], yy, mm + 1)["out"]
    assert y["total"] == round(cal, 2)
    # the plan alone is unchanged
    assert next(r for r in views.views(m, today, 12)["yearly"]["rows"] if r["id"] == "gym")["yearly"] == 360
