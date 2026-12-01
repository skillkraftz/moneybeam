from datetime import date

from moneybeam.model import goal_progress, month_summary, occurrences, projection, repeating

D = date.fromisoformat


def item(**kw):
    base = {"id": "x", "kind": "bill", "name": "Thing", "amount": 100, "start": "2026-01-31", "repeat": "monthly",
            "category": "", "account": "chk"}
    base.update(kw)
    return base


def days(it, lo, hi):
    return [d.isoformat() for d in occurrences(it, D(lo), D(hi))]


def test_once():
    assert days(item(repeat="once", start="2026-03-05"), "2026-03-01", "2026-03-31") == ["2026-03-05"]
    assert days(item(repeat="once", start="2026-03-05"), "2026-04-01", "2026-04-30") == []


def test_monthly_31st_lands_on_last_day():
    got = days(item(), "2026-01-01", "2026-06-30")
    assert got == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30", "2026-05-31", "2026-06-30"]
    assert days(item(), "2028-02-01", "2028-02-29") == ["2028-02-29"]  # leap year
    # a window that starts mid-way gives the same dates
    assert days(item(), "2026-04-15", "2026-05-31") == ["2026-04-30", "2026-05-31"]


def test_biweekly():
    it = item(repeat="biweekly", start="2026-11-03")
    assert days(it, "2026-11-01", "2026-12-31") == ["2026-11-03", "2026-11-17", "2026-12-01", "2026-12-15", "2026-12-29"]
    assert days(it, "2026-12-02", "2026-12-20") == ["2026-12-15"]


def test_weekly():
    assert days(item(repeat="weekly", start="2026-11-02"), "2026-11-10", "2026-11-24") == ["2026-11-16", "2026-11-23"]


def test_semiannual_and_quarterly_and_yearly():
    assert days(item(repeat="semiannual", start="2026-08-31"), "2026-01-01", "2027-12-31") == \
        ["2026-08-31", "2027-02-28", "2027-08-31"]
    assert days(item(repeat="quarterly", start="2026-01-15"), "2026-01-01", "2026-12-31") == \
        ["2026-01-15", "2026-04-15", "2026-07-15", "2026-10-15"]
    assert days(item(repeat="yearly", start="2024-02-29"), "2025-01-01", "2028-12-31") == \
        ["2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29"]


def test_end_date_is_inclusive_and_stops_repeats():
    it = item(repeat="monthly", start="2026-01-10", end="2026-03-10")
    assert days(it, "2026-01-01", "2026-12-31") == ["2026-01-10", "2026-02-10", "2026-03-10"]
    it = item(repeat="weekly", start="2026-01-01", end="2026-01-14")
    assert days(it, "2026-01-01", "2026-12-31") == ["2026-01-01", "2026-01-08"]
    assert days(item(repeat="once", start="2026-05-01", end="2026-04-01"), "2026-01-01", "2026-12-31") == []


def test_never_before_first_date():
    assert days(item(repeat="monthly", start="2026-06-10"), "2026-01-01", "2026-07-31") == ["2026-06-10", "2026-07-10"]


ACCOUNTS = [
    {"id": "chk", "name": "Checking", "kind": "cash", "balance": 500, "asOf": "2026-06-01"},
    {"id": "sav", "name": "Savings", "kind": "cash", "balance": 1000, "asOf": "2026-06-01"},
    {"id": "snap", "name": "SNAP", "kind": "snap", "balance": 0, "asOf": "2026-06-01"},
]


def test_projection_day_by_day_and_snap_excluded():
    items = [
        item(id="pay", kind="deposit", amount=1000, start="2026-06-03", repeat="monthly"),
        item(id="rent", amount=1200, start="2026-06-05", repeat="monthly"),
        item(id="food", kind="deposit", amount=300, start="2026-06-02", repeat="monthly", account="snap"),
    ]
    p = projection(ACCOUNTS, items, D("2026-06-01"), days=40)
    assert p["today"] == 1500
    assert p["days"]["2026-06-01"] == 1500
    assert p["days"]["2026-06-02"] == 1500  # SNAP deposit ignored
    assert p["days"]["2026-06-03"] == 2500
    assert p["days"]["2026-06-05"] == 1300
    assert p["days"]["2026-07-03"] == 2300


def test_projection_starts_from_asof_even_when_old():
    # balance was typed on 06-01; the 06-03 deposit already happened by "today" 06-10 and is counted
    items = [item(id="pay", kind="deposit", amount=1000, start="2026-06-03", repeat="once")]
    p = projection(ACCOUNTS, items, D("2026-06-10"), days=3)
    assert p["today"] == 2500
    assert p["days"]["2026-06-10"] == 2500
    # an item on the asOf day itself is already inside the typed balance
    items = [item(id="pay", kind="deposit", amount=1000, start="2026-06-01", repeat="once")]
    assert projection(ACCOUNTS, items, D("2026-06-10"), days=3)["days"]["2026-06-10"] == 1500


def test_projection_uses_each_accounts_own_date():
    accts = [{"id": "chk", "kind": "cash", "balance": 100, "asOf": "2026-06-01", "name": "c"},
             {"id": "sav", "kind": "cash", "balance": 100, "asOf": "2026-06-05", "name": "s"}]
    items = [item(id="a", kind="deposit", amount=10, start="2026-06-03", repeat="once", account="sav"),
             item(id="b", kind="deposit", amount=1, start="2026-06-03", repeat="once", account="chk")]
    p = projection(accts, items, D("2026-06-06"), days=1)
    assert p["days"]["2026-06-06"] == 201  # sav's deposit is before its asOf: not counted


def test_lowest_and_keep_on_hand():
    items = [
        item(id="rent", amount=1800, start="2026-06-05", repeat="once"),
        item(id="pay", kind="deposit", amount=2000, start="2026-06-20", repeat="once"),
    ]
    p = projection(ACCOUNTS, items, D("2026-06-01"), days=30)
    assert p["lowest"] == {"date": "2026-06-05", "balance": -300}
    assert p["keep"] == 1800  # the 1500 on hand is 300 short of rent: it needs 1800 in total


def test_keep_is_zero_when_cash_only_grows():
    items = [item(id="pay", kind="deposit", amount=2000, start="2026-06-20", repeat="monthly")]
    p = projection(ACCOUNTS, items, D("2026-06-01"), days=60)
    assert p["keep"] == 0
    assert p["lowest"]["balance"] == 1500


def test_keep_is_how_far_cash_falls():
    items = [item(id="car", amount=400, start="2026-06-10", repeat="once"),
             item(id="pay", kind="deposit", amount=900, start="2026-06-12", repeat="once")]
    assert projection(ACCOUNTS, items, D("2026-06-01"), days=30)["keep"] == 400


def test_month_summary_cash_only_and_where_it_goes():
    cats_items = [
        item(id="a", kind="deposit", amount=1000, start="2026-06-03", repeat="monthly", category="work"),
        item(id="b", amount=300, start="2026-06-04", repeat="monthly", category="rent"),
        item(id="c", amount=50, start="2026-06-04", repeat="weekly", category="fun"),  # 4 times in June (4,11,18,25)
        item(id="d", kind="deposit", amount=300, start="2026-06-05", repeat="monthly", account="snap"),
        item(id="e", amount=250, start="2026-06-06", repeat="monthly", category="food", account="snap"),
    ]
    s = month_summary(cats_items, ACCOUNTS, 2026, 6)
    assert (s["in"], s["out"], s["left"]) == (1000, 500, 500)
    assert [(r["category"], r["total"]) for r in s["where"]] == [("rent", 300), ("food", 250), ("fun", 200)]


def test_goal_sums_count_only_marked_deposits():
    items = [
        item(id="gig", kind="deposit", amount=100, start="2026-06-10", repeat="weekly", goal=True),  # Wed
        item(id="pay", kind="deposit", amount=1000, start="2026-06-03", repeat="monthly", goal=False),
        item(id="bill", amount=40, start="2026-06-10", repeat="weekly", goal=True),
    ]
    g = goal_progress(items, {"monthly": 650}, D("2026-06-10"))
    assert g["daily"]["got"] == 100 and g["weekly"]["got"] == 100 and g["monthly"]["got"] == 300  # 10, 17, 24
    assert g["monthly"]["target"] == 650
    assert g["weekly"]["target"] == round(650 * 12 / 52, 2) == 150
    assert g["daily"]["target"] == round(650 * 12 / 365, 2)
    g2 = goal_progress(items, {"monthly": 650}, D("2026-06-11"))
    assert g2["daily"]["got"] == 0 and g2["weekly"]["got"] == 100


def test_repeating_table():
    items = [
        item(id="a", kind="deposit", amount=1200, start="2026-01-01", repeat="monthly"),
        item(id="b", amount=600, start="2026-01-15", repeat="semiannual"),
        item(id="c", amount=100, start="2026-01-01", repeat="once"),
        item(id="d", amount=50, start="2026-01-01", end="2026-02-01", repeat="monthly"),  # ended
    ]
    r = repeating(items, ACCOUNTS, D("2026-06-10"))
    names = {x["id"]: x for x in r["rows"]}
    assert "c" not in names
    assert names["b"]["next"] == "2026-07-15" and names["b"]["perMonth"] == -100
    assert names["d"]["next"] is None
    assert (r["in"], r["out"], r["left"]) == (1200, 100, 1100)  # the ended entry is left out
    assert [x["id"] for x in r["rows"]][0] == "a"  # deposits first


def test_keep_counts_from_the_end_of_today():
    # today's own entries are already in "cash now": they do not add to the cushion
    items = [item(id="car", amount=400, start="2026-06-01", repeat="once"),  # on the asOf day: already in the balance
             item(id="today", amount=300, start="2026-06-02", repeat="once"),
             item(id="later", amount=100, start="2026-06-04", repeat="once")]
    p = projection(ACCOUNTS, items, D("2026-06-02"), days=10)
    assert p["today"] == 1200  # 1500 - 300 on the 2nd (the 1st is inside the typed balance)
    assert p["keep"] == 100


def test_no_account_means_the_first_cash_account_and_no_cash_means_no_numbers():
    items = [item(id="a", kind="deposit", amount=50, start="2026-06-03", repeat="once", account="")]
    p = projection(ACCOUNTS, items, D("2026-06-05"), days=1)
    assert p["days"]["2026-06-05"] == 1550
    snap_only = [ACCOUNTS[2]]
    p = projection(snap_only, items, D("2026-06-05"), days=1)
    assert p["lowest"] is None and p["keep"] is None


def test_goal_week_runs_sunday_to_saturday():
    items = [item(id="gig", kind="deposit", amount=100, start="2026-06-07", repeat="once", goal=True)]  # a Sunday
    assert goal_progress(items, {"monthly": 650}, D("2026-06-10"))["weekly"]["got"] == 100
    assert goal_progress(items, {"monthly": 650}, D("2026-06-06"))["weekly"]["got"] == 0  # the Saturday before


def test_timeline_five_years_dates_and_balances():
    from moneybeam.model import timeline
    items = [
        item(id="pay", kind="deposit", amount=1000, start="2026-06-05", repeat="biweekly"),
        item(id="rent", amount=100, start="2026-01-31", repeat="monthly"),
        item(id="sav", kind="deposit", amount=50, start="2026-06-10", repeat="once", account="sav"),
        item(id="food", kind="deposit", amount=300, start="2026-06-02", repeat="monthly", account="snap"),
    ]
    t = timeline(ACCOUNTS, items, D("2026-06-01"))
    assert t["start"] == "2026-06-01" and t["end"] == "2031-06-01"
    assert [a["start"] for a in t["accounts"]] == [500, 1000] and t["startTotal"] == 1500
    ev = t["events"]
    assert [e["date"] for e in ev] == sorted(e["date"] for e in ev)
    assert all(e["account"] != "snap" for e in ev)  # SNAP left out
    pays = [e["date"] for e in ev if e["item"] == "pay"]
    assert pays[:3] == ["2026-06-05", "2026-06-19", "2026-07-03"] and len(pays) == 131 and pays[-1] <= "2031-06-01"
    rents = [e["date"] for e in ev if e["item"] == "rent"]
    assert rents[:4] == ["2026-06-30", "2026-07-31", "2026-08-31", "2026-09-30"]
    assert "2028-02-29" in rents and "2031-05-31" in rents and len(rents) == 60
    # first events: pay, then savings deposit, then rent
    assert (ev[0]["balance"], ev[0]["total"]) == (1500, 2500)
    assert (ev[1]["account"], ev[1]["balance"], ev[1]["total"]) == ("sav", 1050, 2550)
    # the last event's total is the sum of the accounts' final balances, and the money adds up
    last = {}
    for e in ev:
        last[e["account"]] = e["balance"]
    assert round(sum(last.values()), 2) == ev[-1]["total"]
    assert ev[-1]["total"] == 1500 + 50 + 1000 * len(pays) - 100 * len(rents)


def test_timeline_asof_and_today():
    from moneybeam.model import timeline
    accounts = [{"id": "chk", "name": "Checking", "kind": "cash", "balance": 500, "asOf": "2026-06-10"}]
    items = [item(id="pay", kind="deposit", amount=1000, start="2026-06-03", repeat="weekly")]
    t = timeline(accounts, items, D("2026-06-17"), years=1)
    # 06-03 and 06-10 are on or before asOf (already in the balance); 06-17 is today and counts
    assert t["accounts"][0]["start"] == 500
    assert t["events"][0]["date"] == "2026-06-17" and t["events"][0]["balance"] == 1500
    # items between asOf and today are rolled into the starting balance, not listed
    t = timeline(accounts, items, D("2026-06-24"), years=1)
    assert t["accounts"][0]["start"] == 1500 and t["events"][0]["date"] == "2026-06-24"
    # an unknown account falls to the first cash account; no cash account gives no events
    t = timeline(ACCOUNTS, [item(id="x", amount=10, account="nope", start="2026-06-05", repeat="once")], D("2026-06-01"))
    assert t["events"][0]["account"] == "chk" and t["events"][0]["balance"] == 490
    assert timeline([ACCOUNTS[2]], [], D("2026-06-01"))["events"] == []
