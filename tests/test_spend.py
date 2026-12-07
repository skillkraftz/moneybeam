"""Where the money goes: category totals, $/year for each repeat, the what-if delta, break-even, the endpoint (made-up data)."""
import json
import threading
import urllib.request
from datetime import date

import pytest

from moneybeam import spend
from moneybeam.store import Store
from moneybeam.web import serve
from test_views import acc, act, it, money

TODAY = date(2026, 10, 20)
CATS = [{"id": "home", "name": "Rent", "color": "#7a4fd1"}, {"id": "subs", "name": "Subs", "color": "#6b7fd7"}]


def plan(extra=()):
    return money(items=[
        it("pay", "deposit", 3000, "2026-01-03", "chk"),
        it("rent", "bill", 1000, "2026-01-01", "chk", category="home"),
        it("tv", "bill", 10, "2026-01-01", "chk", repeat="weekly", category="subs"),       # 520 / yr
        it("gym", "bill", 30, "2026-01-01", "chk", category="subs"),                         # 360 / yr
        it("ins", "bill", 600, "2026-02-01", "chk", repeat="semiannual", category="home"),   # 1200 / yr
        it("dom", "bill", 24, "2026-03-01", "chk", repeat="yearly", category="subs"),        # 24 / yr
        it("trip", "bill", 500, "2026-11-01", "chk", repeat="once"),                         # not repeating
        it("old", "bill", 9, "2025-01-01", "chk", end="2026-02-01"),                         # ended
        it("fund", "transfer", 200, "2026-01-10", "chk", to="sav"),                          # not spending
        *extra])


def test_each_bill_has_yearly_monthly_and_account_and_they_rank():
    rows = spend.bills(plan(), TODAY)
    assert [(r["id"], r["yearly"]) for r in rows] == [("rent", 12000), ("ins", 1200), ("tv", 520), ("gym", 360), ("dom", 24)]
    r = {r["id"]: r for r in rows}
    assert r["tv"]["perMonth"] == round(520 / 12, 2) and r["ins"]["perMonth"] == 100 and r["dom"]["perMonth"] == 2
    assert r["rent"]["account"] == "Chk" and r["tv"]["repeat"] == "weekly" and r["tv"]["amount"] == 10


def test_category_totals_biggest_first():
    cats = spend.by_category(spend.bills(plan(), TODAY))
    assert [(c["category"], c["yearly"], c["bills"]) for c in cats] == [("home", 13200, 2), ("subs", 904, 3)]
    assert cats[0]["perMonth"] == 1100 and cats[1]["perMonth"] == round(904 / 12, 2)


def test_snap_and_other_groups_are_left_out():
    m = plan([it("food", "bill", 200, "2026-01-01", "snap", category="home"), it("solo", "bill", 50, "2026-01-01", "solo")])
    m["accounts"].append(acc("snap", "snap"))
    assert "food" not in {r["id"] for r in spend.bills(m, TODAY)}
    assert {r["id"] for r in spend.bills(m, TODAY, group="Other")} == {"solo"}


def test_monthly_net_and_break_even_marker():
    m = plan([it("be", "deposit", 2500, "2026-01-01", "chk", name="Break-even")])
    m["items"][-1]["name"] = "Break-even"
    n = spend.monthly_net(m, TODAY)
    out = round((12000 + 1200 + 520 + 360 + 24) / 12, 2)
    assert n == {"in": 3000, "out": out, "net": round(3000 - out, 2), "marker": 2500, "markerName": "Break-even"}  # the marker is not income, the transfer is no cost
    be = spend.where_money_goes(m, TODAY)["breakEven"]
    assert be["side"] == "above" and be["gap"] == pytest.approx(3000 - out, abs=0.01) and be["hasMarker"] and be["marker"] == 2500


def test_below_break_even_and_no_marker():
    m = plan()
    m["items"][0]["amount"] = 1000  # 1000 in, ~1175 out
    be = spend.where_money_goes(m, TODAY)["breakEven"]
    assert be["side"] == "below" and be["gap"] == pytest.approx(13 * 1000 / 12 - 1000 * 1 + 0, abs=200) and not be["hasMarker"]
    assert be["gap"] == round(abs(1000 - (12000 + 1200 + 520 + 360 + 24) / 12), 2)


def test_what_if_delta_matches_the_cut_and_uses_the_projection():
    m = plan()
    out = spend.where_money_goes(m, TODAY, cut={"tv", "gym", "nope"})
    w = out["whatIf"]
    assert w["cut"] == ["gym", "tv"]  # an unknown id is dropped
    assert w["yearlySaved"] == 880 and w["perMonthSaved"] == round(520 / 12 + 30, 2)
    assert w["netChange"] == pytest.approx(880 / 12, abs=0.01) and w["netAfter"] - w["netBefore"] == pytest.approx(w["netChange"], abs=0.01)
    # the 12-month balance comes from model.projection: cutting the bills changes it by what they would cost in that year
    gain = w["after"]["checking"] - w["before"]["checking"]
    assert 800 < gain < 920 and w["after"]["net"] - w["before"]["net"] == pytest.approx(gain, abs=0.01)
    assert out["plan"]["net"] == w["netBefore"]


def test_what_if_never_touches_the_plan_and_no_cut_changes_nothing():
    m = plan()
    before = json.dumps(m, sort_keys=True)
    out = spend.where_money_goes(m, TODAY, cut={"rent"})
    assert json.dumps(m, sort_keys=True) == before
    assert "rent" not in {i["id"] for i in out["whatIf"]["items"]} and len(out["whatIf"]["items"]) == len(m["items"]) - 1
    none = spend.where_money_goes(m, TODAY)["whatIf"]
    assert none["items"] is None and none["netChange"] == 0 and none["before"] == none["after"]


def test_a_cut_in_a_scenario_leaves_the_plans_past_copy_alone():
    m = plan()
    m["scenarios"] = [{"id": "s", "name": "S", "from": "2026-12-01", "created": "2026-10-01", "items": [dict(i) for i in m["items"]]}]
    out = spend.where_money_goes(m, TODAY, scenario="s", cut={"rent"})
    assert out["scenario"] == "s" and out["whatIf"]["cut"] == ["rent"]
    # Oct and Nov rent still come from the plan's past copy; only Dec on is cut: 11 or fewer rents in the year vs 13 months
    plain = spend.where_money_goes(m, TODAY, scenario="s")["whatIf"]["before"]["checking"]
    assert out["whatIf"]["after"]["checking"] - plain == pytest.approx(1000 * 11, abs=1)  # Dec 2026 .. Oct 2027


def test_actuals_last_full_month_by_category():
    assert spend.actual_by_category(plan(), TODAY) is None
    m = plan()
    m["actuals"] = [act("a1", "2026-09-02", -950, category="home"), act("a2", "2026-09-09", -30, category="subs"),
                    act("a3", "2026-09-10", -12.5, category="subs"), act("a4", "2026-09-12", 3000),
                    act("a5", "2026-09-20", -200), act("a6", "2026-09-20", 200, "sav"), act("a7", "2026-10-02", -5, category="subs")]
    m["actuals"][4]["transfer"] = True  # a flagged transfer is not spending
    a = spend.actual_by_category(m, TODAY)
    assert a == {"month": "2026-09", "cats": {"home": 950, "subs": 42.5}}
    out = spend.where_money_goes(m, TODAY)
    assert out["actual"] == a and out["byCategory"][0]["category"] == "home"


# ---------- the endpoint and the page ----------

def test_api_page_and_save_as_scenario(tmp_path, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2026-10-20")
    store = Store(tmp_path / "money.json")
    seed, m = tmp_path / "seed.json", plan()
    m["categories"] = CATS
    seed.write_text(json.dumps({k: m[k] for k in ("accounts", "items", "categories", "goals")}))
    store.import_file(seed)
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        j = json.load(urllib.request.urlopen(base + "/api/where-money-goes?cut=tv,gym&group=Personal"))
        assert j["whatIf"]["cut"] == ["gym", "tv"] and j["bills"][0]["id"] == "rent"
        assert store.money()["scenarios"] == []  # asking for a what-if writes nothing
        body = json.dumps({"name": "No tv or gym", "from": j["today"], "items": j["whatIf"]["items"]}).encode()
        req = urllib.request.Request(base + "/api/scenarios", body, {"Content-Type": "application/json"}, method="POST")
        sc = json.load(urllib.request.urlopen(req))
        data = store.money()
        assert [s["id"] for s in data["scenarios"]] == [sc["id"]] and len(data["items"]) == len(m["items"])  # the plan keeps every item
        assert {"tv", "gym"}.isdisjoint(i["id"] for i in data["scenarios"][0]["items"])
        again = json.load(urllib.request.urlopen(base + f"/api/where-money-goes?scenario={sc['id']}"))
        assert "tv" not in {b["id"] for b in again["bills"]} and again["scenario"] == sc["id"]
        assert b"Where the money goes" in urllib.request.urlopen(base + "/spend").read()
    finally:
        srv.shutdown()


NOTE = "Fake amount of money inserted to show roughly where the curve starts to go positive."


@pytest.mark.parametrize("name,note", [("Break even", ""), ("BREAKEVEN line", ""), ("break-even", ""), ("Pretend pay", ""), ("Fake", ""),
                                       ("Extra", "to show where break-even is"), ("pretend income", NOTE)])
def test_marker_found_by_name_or_note(name, note):
    assert spend.is_marker({"kind": "deposit", "name": name, "note": note})
    assert not spend.is_marker({"kind": "bill", "name": name, "note": note})
    assert not spend.is_marker({"kind": "deposit", "name": "Paycheck", "note": "real money"})


def test_andys_pretend_income_is_a_marker_not_income():
    m = plan([it("pretend", "deposit", 360, "2026-01-01", "chk", note=NOTE)])
    m["items"][-1]["name"] = "pretend income"
    m["items"][0]["amount"] = 1000  # real income 1000 a month, ~1175 out: below break-even
    out = round((12000 + 1200 + 520 + 360 + 24) / 12, 2)
    n = spend.monthly_net(m, TODAY)
    assert n["in"] == 1000 and n["out"] == out and n["marker"] == 360 and n["markerName"] == "pretend income"
    be = spend.where_money_goes(m, TODAY)["breakEven"]
    assert be["side"] == "below" and be["gap"] == round(out - 1000, 2) and be["markerName"] == "pretend income" and be["marker"] == 360 and be["hasMarker"]
    assert be["gap"] < be["marker"]  # "The $360 marker covers that."
