"""Real transactions: import (JSON, CSV), duplicates, undo, manual entries, migration, group filter (made-up data)."""
import json
import threading
import urllib.request
from datetime import datetime

import pytest

from moneybeam.cli import main
from moneybeam.model import visible_actuals
from moneybeam.store import Invalid, Store
from moneybeam.web import serve


@pytest.fixture
def st(tmp_path):
    s = Store(tmp_path / "money.json")
    m = s.money()
    m["accounts"] = [
        {"id": "checking", "name": "Everyday Checking", "kind": "checking", "balance": 100, "asOf": "2026-11-01", "group": "Personal"},
        {"id": "biz", "name": "Shop", "kind": "checking", "balance": 50, "asOf": "2026-11-01", "group": "Business"}]
    m["categories"] = [{"id": "car", "name": "Car", "color": "#112233"}, {"id": "food", "name": "Food", "color": "#445566"}]
    s.save_money(m)
    return s


def tx(date, amount, desc, cat=None):
    t = {"date": date, "amount": amount, "description": desc}
    if cat is not None:
        t["category"] = cat
    return t


def payload(*txs, **kw):
    return {"account": "checking", "source": "Nov", "transactions": list(txs), **kw}


def test_json_import_account_by_name_and_batch(st):
    r = st.import_actuals(payload(tx("2026-11-03", -40.12, "SHELL  OIL 1234", "Car"), tx("2026-11-05", 500, "Pay"),
                                  account="everyday CHECKING", statementEnd="2026-11-30", endBalance=1234.56))
    assert (r["added"], r["skipped"], r["unknownCategories"]) == (2, 0, [])
    m = st.money()
    assert {a["account"] for a in m["actuals"]} == {"checking"}
    assert m["actuals"][0]["category"] == "car" and m["actuals"][0]["description"] == "SHELL OIL 1234"
    b = m["imports"][0]
    assert (b["count"], b["from"], b["to"], b["endBalance"], b["statementEnd"], b["source"]) == (2, "2026-11-03", "2026-11-05", 1234.56, "2026-11-30", "Nov")
    assert all(a["source"] == b["id"] for a in m["actuals"])


def test_csv_signed_and_debit_credit(st):
    r = st.import_csv("date,amount,description,category\n2026-11-03,-40.12,Gas,car\n11/04/2026,\"$1,500.00\",Pay,\n", "checking", file="a.csv")
    assert r["added"] == 2
    a = st.money()["actuals"]
    assert [x["amount"] for x in a] == [-40.12, 1500] and a[1]["date"] == "2026-11-04"
    r = st.import_csv("Date,Withdrawal,Deposit,Memo\n2026-12-01,12.50,,Lunch\n2026-12-02,,300,Refund\n", "Everyday Checking")
    assert r["added"] == 2
    assert [x["amount"] for x in st.money()["actuals"][2:]] == [-12.5, 300]
    with pytest.raises(Invalid):
        st.import_csv("when,what\n1,2\n", "checking")
    with pytest.raises(Invalid):
        st.import_csv("date,amount,description\n2026-11-03,abc,x\n", "checking")
    with pytest.raises(Invalid):
        st.import_csv("date,amount,description\n2026-11-03,1,x\n", "nope")


def test_reimport_adds_nothing_and_in_file_duplicates_kept(st):
    p = payload(tx("2026-11-03", -4.5, "Coffee"), tx("2026-11-03", -4.5, "coffee"), tx("2026-11-04", -9, "Lunch"))
    assert st.import_actuals(p)["added"] == 3
    again = st.import_actuals(p)
    assert (again["added"], again["skipped"], again["batch"]) == (0, 3, None)
    assert len(st.money()["actuals"]) == 3 and len(st.money()["imports"]) == 1
    # a bigger file with a third coffee adds only the new one
    r = st.import_actuals(payload(*p["transactions"], tx("2026-11-03", -4.5, "Coffee")))
    assert (r["added"], r["skipped"]) == (1, 3)


def test_dry_run_saves_nothing(st):
    r = st.import_actuals(payload(tx("2026-11-03", -4.5, "Coffee", "Nope")), dry_run=True)
    assert r["added"] == 1 and r["dryRun"] and r["unknownCategories"] == [{"name": "Nope", "rows": 1}]
    assert st.money()["actuals"] == [] and st.money()["imports"] == []


def test_unknown_category_reported_not_invented(st):
    r = st.import_actuals(payload(tx("2026-11-03", -4.5, "Coffee", "Treats"), tx("2026-11-04", -1, "Gum", "Treats"), tx("2026-11-05", -2, "Pie", "food")))
    assert r["unknownCategories"] == [{"name": "Treats", "rows": 2}]
    m = st.money()
    assert [a["category"] for a in m["actuals"]] == ["", "", "food"] and len(m["categories"]) == 2


def test_bad_row_refuses_the_whole_import(st):
    with pytest.raises(Invalid, match="transaction 2"):
        st.import_actuals(payload(tx("2026-11-03", -1, "ok"), tx("soon", -1, "bad")))
    assert st.money()["actuals"] == []


def test_undo_removes_only_that_batch(st):
    st.import_actuals(payload(tx("2026-11-03", -1, "A")), now=datetime(2026, 12, 1, 9))
    st.actual_upsert({"date": "2026-11-09", "amount": -7, "account": "checking", "description": "Cash lunch"})
    r2 = st.import_actuals(payload(tx("2026-11-04", -2, "B")), now=datetime(2026, 12, 1, 10))
    st.import_delete(r2["batch"])
    m = st.money()
    assert sorted(a["description"] for a in m["actuals"]) == ["A", "Cash lunch"] and len(m["imports"]) == 1
    with pytest.raises(Invalid):
        st.import_delete(r2["batch"])
    # after an undo the same file can be imported again
    assert st.import_actuals(payload(tx("2026-11-04", -2, "B")))["added"] == 1


def test_manual_actual_add_edit_delete(st):
    a = st.actual_upsert({"date": "2026-12-01", "amount": -12.345, "account": "checking", "description": "  Farmers   market ", "category": "food"})
    assert a["source"] == "manual" and a["amount"] == -12.35 and a["description"] == "Farmers market"
    b = st.actual_upsert({**a, "amount": -13, "description": "Market"})
    assert b["id"] == a["id"] and len(st.money()["actuals"]) == 1 and st.money()["actuals"][0]["fp"].endswith("-13.00|market")
    for bad in ({"date": "x"}, {"amount": 0}, {"account": "zzz"}, {"category": "zzz"}, {"description": ""}):
        with pytest.raises(Invalid):
            st.actual_upsert({"date": "2026-12-01", "amount": 5, "account": "checking", "description": "x", **bad})
    st.actual_delete(a["id"])
    assert st.money()["actuals"] == []
    with pytest.raises(Invalid):
        st.actual_delete("nope")


def test_edit_of_imported_row_stays_in_batch(st):
    r = st.import_actuals(payload(tx("2026-11-03", -1, "A")))
    row = st.money()["actuals"][0]
    st.actual_upsert({**row, "source": "manual", "description": "A2"})
    assert st.money()["actuals"][0]["source"] == r["batch"]
    st.import_delete(r["batch"])
    assert st.money()["actuals"] == []


def test_account_with_transactions_cannot_be_removed(st):
    st.actual_upsert({"date": "2026-12-01", "amount": -1, "account": "biz", "description": "x", "category": "car"})
    from moneybeam.store import Conflict
    with pytest.raises(Conflict):
        st.delete("accounts", "biz")
    with pytest.raises(Conflict):
        st.delete("categories", "car")


def test_old_file_gets_the_new_keys(tmp_path):
    p = tmp_path / "old.json"
    p.write_text(json.dumps({"money": {"categories": [], "accounts": [{"id": "a", "name": "A", "balance": 1}], "items": [],
                                       "scenarios": [], "goals": {"monthly": 0, "saveTarget": 0, "saveLabel": ""}}}))
    s = Store(p)
    m = s.money()
    assert m["actuals"] == [] and m["imports"] == []
    s.save_money(m)  # the first write keeps a copy of the old file
    assert list(tmp_path.glob("old.json.bak-*"))
    assert json.loads(p.read_text())["money"]["actuals"] == []


def test_group_filter_goes_through_the_account(st):
    st.actual_upsert({"date": "2026-12-01", "amount": -1, "account": "checking", "description": "mine"})
    st.actual_upsert({"date": "2026-12-01", "amount": -2, "account": "biz", "description": "shop"})
    m = st.money()
    assert [a["description"] for a in visible_actuals(m, "2026-12-01", "2026-12-31", "Business")] == ["shop"]
    assert len(visible_actuals(m, "2026-12-01", "2026-12-31")) == 2
    assert visible_actuals(m, "2026-12-02", "2026-12-31") == []


def test_cli_dry_run_and_import(tmp_path, capsys):
    data = tmp_path / "m.json"
    s = Store(data)
    m = s.money()
    m["accounts"] = [{"id": "checking", "name": "Checking", "kind": "checking", "balance": 0, "asOf": "2026-11-01"}]
    s.save_money(m)
    f = tmp_path / "s.csv"
    f.write_text("date,amount,description\n2026-11-03,-5,Coffee\n")
    assert main(["import-actuals", str(f), "--account", "checking", "--data", str(data), "--dry-run"]) == 0
    assert "would add 1 of 1" in capsys.readouterr().out and Store(data).money()["actuals"] == []
    assert main(["import-actuals", str(f), "--account", "Checking", "--data", str(data)]) == 0
    assert len(Store(data).money()["actuals"]) == 1
    assert main(["import-actuals", str(f), "--data", str(data)]) == 1  # CSV without an account


def test_api_roundtrip(st):
    srv = serve(st, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(method, path, body=None, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": ctype})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        code, r = call("POST", "/api/imports", payload(tx("2026-11-03", -4, "Coffee")))
        assert code == 200 and r["added"] == 1
        code, r2 = call("POST", "/api/imports?account=biz&file=x.csv", b"date,amount,description\n2026-11-04,-9,Tools\n", "text/csv")
        assert code == 200 and r2["added"] == 1
        assert call("POST", "/api/imports?account=nope", b"date,amount,description\n", "text/csv")[0] == 400
        assert len(call("GET", "/api/imports")[1]) == 2
        code, s = call("GET", "/api/state?month=2026-11&group=Business")
        assert [a["description"] for a in s["actuals"]] == ["Tools"] and "actuals" not in s["data"]
        assert [b["file"] for b in s["data"]["imports"]] == ["x.csv"]
        code, a = call("POST", "/api/actuals", {"date": "2026-11-05", "amount": 20, "account": "checking", "description": "Gift"})
        assert code == 200 and call("GET", "/api/actuals?from=2026-11-05")[1][0]["id"] == a["id"]
        assert call("DELETE", "/api/actuals/" + a["id"])[0] == 200
        assert call("DELETE", "/api/imports/" + r["batch"])[1] == {"removed": 1}
        assert call("DELETE", "/api/imports/" + r["batch"])[0] == 404
    finally:
        srv.shutdown()


def test_all_duplicate_import_still_records_statement_end(st):
    st.import_actuals(payload(tx("2026-11-03", -40, "Gas")))
    r = st.import_actuals(payload(tx("2026-11-03", -40, "Gas"), statementEnd="2026-11-30", endBalance=77.5),
                          now=datetime(2026, 12, 1, 9, 0, 0))
    assert (r["added"], r["skipped"]) == (0, 1) and r["batch"]
    m = st.money()
    b = [b for b in m["imports"] if b["id"] == r["batch"]][0]
    assert (b["statementEnd"], b["endBalance"], b["count"]) == ("2026-11-30", 77.5, 0)
    from moneybeam.history import coverage
    assert coverage(m)["checking"]["to"] == "2026-11-30"
    assert len(m["actuals"]) == 1
    st.import_delete(r["batch"])  # undo of a count-0 batch removes only the batch
    assert len(st.money()["actuals"]) == 1


def test_all_duplicate_without_statement_end_records_nothing(st):
    st.import_actuals(payload(tx("2026-11-03", -40, "Gas")))
    r = st.import_actuals(payload(tx("2026-11-03", -40, "Gas")))
    assert r["batch"] is None and len(st.money()["imports"]) == 1


def test_zero_amount_rows_skipped_and_counted(st):
    r = st.import_actuals(payload(tx("2026-11-03", 0, "Free"), tx("2026-11-04", "0.00", "Nothing"), tx("2026-11-05", -5, "Gum")))
    assert (r["added"], r["total"], r["zeroSkipped"]) == (1, 1, 2)
    assert [a["description"] for a in st.money()["actuals"]] == ["Gum"]
    csv = "date,amount,description\n2026-11-03,0,Free\n2026-11-04,-3,Tea\n"
    assert st.import_csv(csv, "checking")["zeroSkipped"] == 1


def test_item_start_before_2000_refused(st):
    base = {"kind": "bill", "name": "Old", "amount": 5, "repeat": "monthly", "account": "checking"}
    from moneybeam.store import clean_item
    with pytest.raises(Invalid, match="2000-01-01"):
        clean_item({**base, "start": "1999-12-31"}, st.money())
    assert clean_item({**base, "start": "2000-01-01"}, st.money())["start"] == "2000-01-01"


def test_date_order_dmy_and_iso(st):
    csv = "date,amount,description\n1/2/24,-5,A\n13/2/2024,-6,B\n2024-03-04,-7,C\n"
    r = st.import_csv(csv, "checking", date_order="DMY")
    assert r["warnings"] == []
    assert [x["date"] for x in st.money()["actuals"]] == ["2024-02-01", "2024-02-13", "2024-03-04"]


def test_date_order_default_is_month_first_with_warning_and_strict_mdy(st):
    csv = "date,amount,description\n1/2/24,-5,A\n13/2/2024,-6,B\n"
    r = st.import_csv(csv, "checking", dry_run=True)
    assert len(r["warnings"]) == 1 and "--date-order DMY" in r["warnings"][0]
    from moneybeam.actuals import parse_csv
    assert [t["date"] for t in parse_csv(csv)["transactions"]] == ["2024-01-02", "2024-02-13"]
    with pytest.raises(Invalid):
        st.import_csv(csv, "checking", date_order="MDY")  # explicit month-first: 13/2 is not a date
    with pytest.raises(Invalid):
        st.import_csv(csv, "checking", date_order="XYZ")
    assert st.import_csv("date,amount,description\n1/2/24,-5,A\n", "checking", dry_run=True)["warnings"] == []


def test_date_order_in_json(st):
    r = st.import_actuals(dict(account="checking", dateOrder="DMY", statementEnd="31/01/2024",
                               transactions=[dict(date="2/1/2024", amount=-3, description="x")]))
    assert st.money()["actuals"][0]["date"] == "2024-01-02" and st.money()["imports"][0]["statementEnd"] == "2024-01-31"


def test_day_first_warning_has_a_code_and_right_plural(st):
    one = st.import_csv("date,amount,description\n1/2/24,-5,A\n13/06/2026,-6,B\n", "checking", dry_run=True)
    assert one["warningDetails"] == [{"code": "dmy-likely", "count": 1, "ambiguous": 1, "example": "13/06/2026"}]
    assert "1 date such as" in one["warnings"][0] and "1 row is clearly" in one["warnings"][0] and "1 rows" not in one["warnings"][0]
    two = st.import_csv("date,amount,description\n1/2/24,-5,A\n3/4/24,-5,A\n13/06/2026,-6,B\n14/06/2026,-6,B\n", "checking", dry_run=True)
    assert two["warningDetails"][0]["count"] == 2 and two["warningDetails"][0]["ambiguous"] == 2
    assert "2 dates such as" in two["warnings"][0] and "2 rows are clearly" in two["warnings"][0]
    assert st.import_csv("date,amount,description\n1/2/24,-5,A\n", "checking", dry_run=True)["warningDetails"] == []
    # a JSON file's own warning strings carry no code
    r = st.import_actuals({"account": "checking", "warnings": ["hello"], "transactions": [{"date": "2024-01-02", "amount": -1, "description": "x"}]}, dry_run=True)
    assert r["warnings"] == ["hello"] and r["warningDetails"] == [None]
