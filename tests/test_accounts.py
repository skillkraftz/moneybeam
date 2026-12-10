"""Account kinds, groups, transfers, warnings and the group filter (made-up data, temp HOME)."""
import json
import re
from datetime import date, datetime

import pytest

from moneybeam.model import compute, month_summary, projection, repeating, timeline, warnings
from moneybeam.store import Invalid, Store

D = date.fromisoformat
TODAY = D("2026-06-01")


def acc(id_, kind="checking", balance=0, group="Personal", **kw):
    return {"id": id_, "name": id_.title(), "kind": kind, "balance": balance, "asOf": "2026-06-01", "group": group,
            "inOnly": False, **kw}


def it(id_, kind, amount, start, account, to=None, repeat="monthly", **kw):
    o = {"id": id_, "kind": kind, "name": id_.title(), "amount": amount, "start": start, "repeat": repeat,
         "category": "", "account": account}
    if to:
        o["to"] = to
    o.update(kw)
    return o


ACCOUNTS = [
    acc("chk", balance=1000), acc("sav", "savings", 5000, inOnly=True), acc("card", "credit", 200),
    acc("bchk", balance=2000, group="Business A"), acc("bsav", "savings", 700, group="Business A"),
]
ITEMS = [
    it("pay", "deposit", 1500, "2026-06-03", "chk"),
    it("gas", "bill", 40, "2026-06-05", "card", category="car"),
    it("payoff", "transfer", 40, "2026-06-20", "chk", to="card"),
    it("sweep", "transfer", 300, "2026-06-10", "bchk", to="bsav"),
    it("owner", "transfer", 500, "2026-06-12", "bchk", to="chk"),  # crosses groups
    it("sale", "deposit", 900, "2026-06-15", "bchk"),
]


def events_of(tl, item):
    return [e for e in tl["events"] if e["item"] == item]


def test_credit_charges_and_monthly_payoff_over_months():
    accounts = [acc("chk", balance=1000), acc("card", "credit", 200)]
    items = [it("gas", "bill", 40, "2026-06-05", "card"), it("payoff", "transfer", 40, "2026-06-20", "chk", to="card")]
    tl = timeline(accounts, items, TODAY, years=1)
    assert tl["startTotal"] == 800  # 1000 in checking, 200 owed
    assert [a["start"] for a in tl["accounts"]] == [1000, -200]
    card = {e["date"]: e["balance"] for e in tl["events"] if e["account"] == "card"}
    assert card["2026-06-05"] == -240  # a charge: the debt grows
    assert card["2026-06-20"] == -200  # the payoff brings it back
    assert card["2026-07-05"] == -240 and card["2026-07-20"] == -200
    chk = {e["date"]: e["balance"] for e in tl["events"] if e["account"] == "chk"}
    assert chk["2026-06-20"] == 960 and chk["2026-07-20"] == 920 and chk["2026-12-20"] == 720
    # net worth only falls by the spending (the gas), never by the payoff
    net = {e["date"]: e["total"] for e in tl["events"]}
    assert net["2026-06-05"] == 760 and net["2026-06-20"] == 760 and net["2026-07-05"] == 720
    # a payoff is two events (one per account) that share the item's total
    assert [e["amount"] for e in events_of(tl, "payoff")[:2]] == [-40, 40]
    assert events_of(tl, "payoff")[0]["transfer"] == {"from": "chk", "to": "card"}
    # and the day-by-day projection agrees; keep-on-hand looks at checking only
    p = projection(accounts, items, TODAY)
    assert p["days"]["2026-06-20"] == 960 and p["net"]["2026-06-20"] == 760


def test_transfer_inside_a_view_is_not_spending():
    accounts = [acc("chk", balance=1000), acc("sav", "savings", 0)]
    items = [it("move", "transfer", 300, "2026-06-10", "chk", to="sav"), it("pay", "deposit", 1000, "2026-06-03", "chk"),
             it("rent", "bill", 400, "2026-06-01", "chk")]
    m = month_summary(items, accounts, 2026, 6)
    assert (m["in"], m["out"], m["left"]) == (1000, 400, 600)
    assert m["where"] == [{"category": "", "total": 400}]
    r = repeating(items, accounts, TODAY)
    move = next(x for x in r["rows"] if x["id"] == "move")
    assert move["neutral"] and move["perMonth"] == 0 and (r["in"], r["out"]) == (1000, 400)


def test_cross_group_transfer_counts_in_a_group_view():
    m_all = month_summary(ITEMS, ACCOUNTS, 2026, 6)
    # all view: the sweep, the owner draw and the payoff are all internal
    assert m_all["in"] == 2400 and m_all["out"] == 40 and m_all["transferIn"] == 0
    m_a = month_summary(ITEMS, ACCOUNTS, 2026, 6, "Business A")
    assert m_a["in"] == 900 and m_a["out"] == 500 and m_a["transferOut"] == 500  # sweep stays inside
    assert m_a["where"] == [{"category": "", "label": "Transfers out", "transfer": True, "total": 500}]
    m_p = month_summary(ITEMS, ACCOUNTS, 2026, 6, "Personal")
    assert m_p["in"] == 2000 and m_p["transferIn"] == 500 and m_p["out"] == 40
    # the calendar flags it as a transfer, signed from the group's point of view
    days = compute({"accounts": ACCOUNTS, "items": ITEMS, "goals": {}}, TODAY, 2026, 6, "Business A")["days"]
    assert days["2026-06-12"] == [{"id": "owner", "amount": -500, "transfer": True}]
    assert days["2026-06-10"] == [{"id": "sweep", "amount": 0.0, "transfer": True}]


def test_group_filter_keeps_accounts_items_and_either_side_of_transfers():
    s = compute({"accounts": ACCOUNTS, "items": ITEMS, "goals": {}}, TODAY, 2026, 6, "Business A")
    assert s["groups"] == ["Business A", "Personal"]
    ids = {r["id"] for rows in s["days"].values() for r in rows}
    assert ids == {"sweep", "owner", "sale"}  # not pay, gas, payoff
    assert s["cash"] == 2700 and s["debt"] == 0
    tl = timeline(ACCOUNTS, ITEMS, TODAY, years=1, group="Business A")
    assert [a["id"] for a in tl["accounts"]] == ["bchk", "bsav"]
    assert tl["startTotal"] == 2700
    assert {e["account"] for e in tl["events"]} == {"bchk", "bsav"}  # the chk side of the owner draw is not drawn
    owner = events_of(tl, "owner")  # only the Business A side: one event per month
    assert len({e["date"] for e in owner}) == len(owner) and owner[0]["amount"] == -500
    s_all = compute({"accounts": ACCOUNTS, "items": ITEMS, "goals": {}}, TODAY, 2026, 6)
    assert s_all["cash"] == 8700 and s_all["debt"] == 200 and s_all["net"] == 8500 and s_all["group"] is None


def test_keep_on_hand_uses_checking_only():
    accounts = [acc("chk", balance=100), acc("sav", "savings", 10000)]
    items = [it("rent", "bill", 500, "2026-06-05", "chk", repeat="once")]
    p = projection(accounts, items, TODAY)
    assert p["lowest"] == {"date": "2026-06-05", "balance": -400} and p["keep"] == 500
    assert p["net"]["2026-06-05"] == 9600  # savings is in the net, not in the checking numbers
    # only savings in a view: no checking, so no lowest and no keep
    p2 = projection([acc("sav", "savings", 50)], [], TODAY)
    assert p2["lowest"] is None and p2["keep"] is None


def test_in_only_warning_for_bills_and_transfers_out():
    items = ITEMS + [it("fee", "bill", 12, "2026-06-09", "sav"), it("draw", "transfer", 100, "2026-06-30", "sav", to="chk"),
                     it("in", "transfer", 100, "2026-06-04", "chk", to="sav"),
                     it("old", "bill", 5, "2026-01-01", "sav", repeat="once")]
    w = warnings(items, ACCOUNTS, TODAY)
    assert [(x["item"], x["accountName"], x["next"]) for x in w] == [("fee", "Sav", "2026-06-09"), ("draw", "Sav", "2026-06-30")]
    assert warnings(items, ACCOUNTS, TODAY, "Business A") == [] or all(x["account"] != "sav" for x in
                                                                      warnings(items, ACCOUNTS, TODAY, "Business A"))
    assert compute({"accounts": ACCOUNTS, "items": items, "goals": {}}, TODAY, 2026, 6)["warnings"] == w


# ---- store ----
OLD = {"money": {"categories": [], "goals": {"savings": {"label": "House", "amount": 9000}},
                 "accounts": [{"id": "chk", "name": "Checking", "kind": "cash", "balance": 10, "asOf": "2026-06-01", "order": 0}],
                 "items": [{"id": "pay", "kind": "deposit", "name": "Pay", "amount": 5, "start": "2026-06-03", "repeat": "monthly",
                            "category": "", "account": "chk"}]}}


def test_old_file_migrates_and_is_backed_up_once(tmp_path):
    p = tmp_path / "money.json"
    p.write_text(json.dumps(OLD))
    st = Store(p)
    a = st.money()["accounts"][0]
    assert (a["kind"], a["group"], a["inOnly"]) == ("checking", "Personal", False)
    baks = [f for f in tmp_path.iterdir() if ".bak-" in f.name]  # loading an old file is its first write (the one-time upgrade)
    assert len(baks) == 1 and json.loads(baks[0].read_text()) == OLD  # an exact copy of the old file, made before it
    st.upsert("accounts", {"name": "Savings", "kind": "savings", "balance": 1, "asOf": "2026-06-01"})
    assert [f for f in tmp_path.iterdir() if ".bak-" in f.name] == baks
    st.upsert("accounts", {"name": "Another", "balance": 1, "asOf": "2026-06-01"})
    assert len([f for f in tmp_path.iterdir() if re.search(r"\.bak-\d{8}-\d{6}$", f.name)]) == 1  # no second migration copy (the daily one is separate)
    saved = json.loads(p.read_text())["money"]
    assert saved["accounts"][0]["kind"] == "checking" and saved["goals"]["saveTarget"] == 9000


def test_new_file_gets_only_the_daily_backup(tmp_path):
    st = Store(tmp_path / "money.json")
    st.upsert("accounts", {"name": "Checking", "balance": 1, "asOf": "2026-06-01"})
    st.upsert("accounts", {"name": "Card", "kind": "credit", "balance": 40, "group": " Business B ", "inOnly": 1, "asOf": "2026-06-01"})
    assert sorted(f.name for f in tmp_path.iterdir() if f.name not in ("money.json", "money.json.lock")) == [
        datetime.now().strftime("money.json.bak-%Y%m%d")]  # no migration copy; the daily one only
    a = st.money()["accounts"]
    assert a[1]["group"] == "Business B" and a[1]["inOnly"] is True and a[0]["group"] == "Personal"


def test_seed_import_accepts_new_fields(tmp_path):
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"accounts": [{"id": "a", "name": "A", "kind": "cash", "balance": 1, "group": "Biz", "inOnly": True},
                                             {"id": "b", "name": "B", "kind": "credit", "balance": 5}],
                                "items": [{"kind": "transfer", "name": "Pay", "amount": 5, "start": "2026-06-01",
                                           "account": "a", "to": "b"}]}))
    st = Store(tmp_path / "money.json")
    st.import_file(seed)
    m = st.money()
    assert [(a["kind"], a["group"], a["inOnly"]) for a in m["accounts"]] == [("checking", "Biz", True), ("credit", "Personal", False)]
    assert m["items"][0]["to"] == "b"


def test_transfer_validation(tmp_path):
    st = Store(tmp_path / "money.json")
    for n, k in (("a", "checking"), ("b", "savings"), ("s", "snap")):
        st.upsert("accounts", {"name": n, "kind": k, "balance": 0, "asOf": "2026-06-01"})
    base = {"kind": "transfer", "name": "T", "amount": 5, "start": "2026-06-01", "account": "a", "to": "b"}
    assert st.upsert("items", base)["to"] == "b"
    for bad in ({"to": ""}, {"account": ""}, {"to": "a"}, {"to": "zzz"}, {"to": "s"}, {"account": "s"}, {"amount": 0}):
        with pytest.raises(Invalid):
            st.upsert("items", {**base, **bad})
    with pytest.raises(Invalid):
        st.upsert("accounts", {"id": "b", "name": "b", "kind": "snap", "balance": 0, "asOf": "2026-06-01"})
    with pytest.raises(Exception):
        st.delete("accounts", "b")  # still the To side of a transfer
