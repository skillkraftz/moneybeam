"""Work income: the month sums, what never counts, the pace, the targets, the setting and the endpoint (made-up data)."""
import json
import threading
import urllib.request
from datetime import date

import pytest

from moneybeam import work
from moneybeam.store import Store
from moneybeam.web import serve
from test_views import acc, act, it, money

TODAY = date(2027, 5, 15)
CP = [{"month": "2027-03", "target": 1000, "text": "a"}, {"month": "2027-06", "target": 2000, "text": "b"},
      {"month": "2027-09", "target": 3000, "text": "c"}, {"month": "2027-12", "target": 4200, "text": "d"}]
CATS = [{"id": "work", "name": "Work", "color": "#1f8fd6"}, {"id": "gig", "name": "Gigs", "color": "#2e9e5b"},
        {"id": "ben", "name": "Benefits", "color": "#aaaaaa"}]


def data(actuals=(), items=(), **kw):
    m = money(actuals=actuals, items=list(items), accounts=[acc("chk", asof="2026-01-01"), acc("sav", "savings")])
    m["categories"] = CATS
    m.update(kw)
    return m


def by_month(w):
    return {m["month"]: m for m in w["months"]}


def test_axis_is_dec_2026_to_dec_2027_with_targets():
    w = work.work_income(data(), TODAY, CP)
    ms = [m["month"] for m in w["months"]]
    assert ms[0] == "2026-12" and ms[-1] == "2027-12" and len(ms) == 13
    t = {m["month"]: m["target"] for m in w["months"]}
    assert t["2026-12"] is None
    assert [t[f"2027-0{i}"] for i in (1, 2, 3)] == [1000, 1000, 1000]
    assert t["2027-06"] == 2000 and t["2027-09"] == 3000 and t["2027-12"] == 4200
    assert t["2027-04"] < t["2027-05"] < t["2027-06"] and t["2027-10"] < t["2027-11"] < 4200


def test_actual_sums_per_month_in_the_work_category_only():
    w = work.work_income(data(actuals=[
        act("a", "2027-04-02", 700, category="work"), act("b", "2027-04-20", 450.5, category="work"),
        act("c", "2027-03-31", 900, category="work"), act("d", "2027-04-05", 5000, category="gig"),
        act("e", "2027-04-06", -300, category="work"),                      # money out is not income
        act("f", "2027-04-07", 90)]), TODAY)                                 # no category
    b = by_month(w)
    assert b["2027-04"]["actual"] == 1150.5 and b["2027-03"]["actual"] == 900 and b["2027-05"]["actual"] == 0


def test_ssdi_and_break_even_marker_never_count():
    acts = [act("a", "2027-04-02", 700, category="work"),
            act("b", "2027-04-03", 1300, category="work", description="SSDI PAYMENT"),
            act("c", "2027-04-04", 1300, category="work", note="Social Security Disability"),
            act("d", "2027-04-05", 360, category="work", description="Pretend income"),
            act("e", "2027-04-06", 360, category="work", note="roughly the break-even line"),
            act("f", "2027-04-07", 360, category="work", description="FAKE deposit")]
    items = [it("job", "deposit", 500, "2027-06-10", "chk", category="work"),
             it("ssdi", "deposit", 1300, "2027-06-03", "chk", category="work"),
             it("be", "deposit", 360, "2027-06-01", "chk", category="work", note="break even marker")]
    b = by_month(work.work_income(data(actuals=acts, items=items), TODAY, CP))
    assert b["2027-04"]["actual"] == 700
    assert b["2027-06"]["planned"] == 500


def test_a_transfer_pair_is_not_income():
    acts = [act("o", "2027-04-02", -400, "sav", category="work"), act("i", "2027-04-02", 400, "chk", category="work"),
            act("p", "2027-04-09", 250, category="work")]
    assert by_month(work.work_income(data(actuals=acts), TODAY, CP))["2027-04"]["actual"] == 250


def test_planned_is_future_only_and_lighter_than_actual_months():
    items = [it("job", "deposit", 600, "2027-01-05", "chk", category="work"),
             it("other", "deposit", 900, "2027-01-05", "chk", category="gig")]
    acts = [act("a", "2027-05-01", 600, category="work")]     # real data covers the account through May 1
    b = by_month(work.work_income(data(actuals=acts, items=items), TODAY, CP))
    assert b["2027-03"]["planned"] == 0                         # a past month shows what happened only
    assert b["2027-05"]["planned"] == 600                       # the 5th is after the covered day... of May 1
    assert b["2027-05"]["actual"] == 600
    assert b["2027-07"]["planned"] == 600 and b["2027-07"]["actual"] == 0


def test_this_month_and_pace_are_last_three_full_months_times_twelve():
    acts = [act("m", "2027-01-10", 9999, category="work"),     # too old
            act("a", "2027-02-10", 1000, category="work"), act("b", "2027-03-10", 2000, category="work"),
            act("c", "2027-04-10", 3000, category="work"), act("d", "2027-05-03", 800, category="work")]
    w = work.work_income(data(actuals=acts), TODAY, CP)
    assert w["pace"]["months"] == ["2027-02", "2027-03", "2027-04"]
    assert w["pace"]["avg"] == 2000 and w["pace"]["perYear"] == 24000
    assert w["thisMonth"]["month"] == "2027-05" and w["thisMonth"]["actual"] == 800
    assert w["thisMonth"]["target"] == pytest.approx(1666.67)


def test_pace_spans_the_year_boundary():
    w = work.work_income(data(actuals=[act("a", "2026-12-10", 3000, category="work")]), date(2027, 1, 12), CP)
    assert w["pace"]["months"] == ["2026-10", "2026-11", "2026-12"] and w["pace"]["perYear"] == 12000
    assert w["thisMonth"]["target"] == 1000


def test_category_default_pick_and_none():
    assert work.work_category(data()) == "work"
    assert work.work_category(dict(data(), categories=[{"id": "x", "name": "income: WORK", "color": "#000"}])) == "x"
    assert work.work_category(data(workIncome={"category": "gig"})) == "gig"
    assert work.work_category(data(workIncome={"category": "gone"})) == "work"   # a deleted pick falls back to the default
    none = dict(data(), categories=[{"id": "g", "name": "Gigs", "color": "#000"}])
    w = work.work_income(none, TODAY, CP)
    assert w["category"] is None and w["pace"]["perYear"] is None and all(m["actual"] == 0 for m in w["months"])


def test_picking_another_category_counts_that_one():
    acts = [act("a", "2027-04-02", 700, category="work"), act("b", "2027-04-03", 90, category="gig")]
    assert by_month(work.work_income(data(actuals=acts, workIncome={"category": "gig"}), TODAY, CP))["2027-04"]["actual"] == 90


@pytest.fixture
def server(tmp_path):
    st = Store(tmp_path / "money.json")
    m = data(actuals=[act("a", "2027-04-02", 700, category="work")])
    m["items"] = []
    st.save_money(m)
    srv = serve(st, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield st, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def call(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_endpoint_and_setting(server, monkeypatch):
    monkeypatch.setenv("MONEYBEAM_TODAY", "2027-05-15")
    st, base = server
    code, w = call(base + "/api/work-income")
    assert code == 200 and w["category"] == "work" and w["picked"] is None
    assert call(base + "/api/work-income", {"category": "gig"}) == (200, {"category": "gig"})
    assert st.money()["workIncome"] == {"category": "gig"}
    assert call(base + "/api/work-income")[1]["category"] == "gig"
    assert call(base + "/api/work-income", {"category": "nope"})[0] == 400
    assert call(base + "/api/work-income", {"category": ""})[0] == 200 and "workIncome" not in st.money()


def cats(*pairs):
    return dict(data(), categories=[{"id": i, "name": n, "color": "#000"} for i, n in pairs])


def test_default_matches_work_income_and_friends():
    assert work.work_category(cats(("food", "Food"), ("work", "Work income"))) == "work"
    assert work.work_category(cats(("w2", "Work income"))) == "w2"
    assert work.work_category(cats(("a", "Income (Work)"))) == "a"
    assert work.work_category(cats(("a", "Income: work"))) == "a"
    assert work.work_category(cats(("a", "Gigs"), ("work", "Paid stuff"))) == "work"   # id work wins whatever the name


def test_default_loose_match_only_when_exactly_one():
    assert work.work_category(cats(("a", "Gigs"), ("b", "Side work"))) == "b"
    assert work.work_category(cats(("a", "Side work"), ("b", "Work trips"))) is None
    assert work.work_category(cats(("a", "Gigs"))) is None
