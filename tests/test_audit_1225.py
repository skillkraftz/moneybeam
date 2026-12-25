"""Fixes from the 12-25 audit: request limits, Host check on reads, overpay warning, backups, data folder, and
the missing model cases (made-up data)."""
import http.client
import json
import os
import threading
import time
from datetime import date, datetime, timedelta

import pytest

from moneybeam.model import compute, effective_items, occurrences, projection, warnings
from moneybeam.store import Store
from moneybeam.web import serve

D = date.fromisoformat


def start(store):
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def req(port, method, path, headers=None, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.putrequest(method, path, skip_host=True)
    for k, v in (headers or {}).items():
        c.putheader(k, v)
    c.endheaders(body)
    r = c.getresponse()
    out = (r.status, r.read())
    c.close()
    return out


@pytest.fixture
def server(tmp_path):
    s = Store(tmp_path / "money.json")
    srv, port = start(s)
    yield s, port
    srv.shutdown()


def test_huge_body_is_413_and_bad_length_is_400(server):
    _, port = server
    h = {"Host": "127.0.0.1", "Content-Type": "application/json"}
    assert req(port, "POST", "/api/categories", {**h, "Content-Length": str(6 * 1024 * 1024)})[0] == 413
    assert req(port, "POST", "/api/categories", {**h, "Content-Length": "-5"})[0] == 400
    assert req(port, "POST", "/api/categories", {**h, "Content-Length": "abc"})[0] == 400
    body = json.dumps({"name": "Fun", "color": "#112233"}).encode()
    assert req(port, "POST", "/api/categories", {**h, "Content-Length": str(len(body))}, body)[0] == 200


def test_get_with_a_foreign_host_is_refused(server):
    store, port = server
    assert req(port, "GET", "/api/state", {"Host": "evil.example.com"})[0] == 403
    assert req(port, "GET", "/api/state", {"Host": f"localhost:{port}"})[0] == 200
    assert req(port, "GET", "/version", {"Host": "127.0.0.1"})[0] == 200
    store.save_areas({"settings": {"tailnetHost": "box.tail1234.ts.net"}})
    assert req(port, "GET", "/api/state", {"Host": "box.tail1234.ts.net"})[0] == 200


def acct(id_, kind, balance, asof="2026-06-01"):
    return {"id": id_, "name": id_.title(), "kind": kind, "balance": balance, "asOf": asof, "group": "Personal", "inOnly": False}


def tr(amount, to="card"):
    return {"id": "pay", "kind": "transfer", "name": "Pay card", "amount": amount, "start": "2026-06-15", "repeat": "monthly",
            "category": "", "account": "chk", "to": to}


def test_overpaying_a_card_warns():
    accts = [acct("chk", "checking", 1000), acct("card", "credit", 100)]
    w = warnings([tr(250)], accts, D("2026-06-10"))
    assert len(w) == 1 and w[0]["type"] == "overpay" and w[0]["owed"] == 100 and w[0]["amount"] == 250
    assert warnings([tr(100)], accts, D("2026-06-10")) == []
    assert warnings([tr(50, to="chk")], accts, D("2026-06-10")) == []


def test_backups_keep_14_days_and_8_weeks_and_5_stamped(tmp_path):
    s = Store(tmp_path / "money.json")
    s.save_money(s.money())
    today = datetime.now().date()
    for i in range(1, 200):
        (tmp_path / ("money.json.bak-" + (today - timedelta(days=i)).strftime("%Y%m%d"))).write_text("{}")
    for i in range(9):
        (tmp_path / f"money.json.bak-2020010{i + 1}-000000").write_text("{}")
    s.daily_backup()
    names = sorted(p.name for p in tmp_path.glob("money.json.bak-*"))
    daily = [n for n in names if len(n) == len("money.json.bak-20260101")]
    assert 14 + 4 <= len(daily) <= 14 + 8  # the last 14 days plus one per week back 8 weeks (the newest weeks overlap)
    assert len([n for n in names if len(n) > len("money.json.bak-20260101")]) == 5
    assert (tmp_path / ("money.json.bak-" + today.strftime("%Y%m%d"))).exists()


def test_data_folder_is_private_and_old_tmp_files_go(tmp_path):
    d = tmp_path / "data"
    d.mkdir()
    old, new = d / ".money-aaa.tmp", d / ".money-bbb.tmp"
    old.write_text("x")
    new.write_text("x")
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    Store(d / "money.json")
    assert oct(d.stat().st_mode & 0o777) == "0o700"
    assert not old.exists() and new.exists()


def test_scenario_after_date_clamps_month_end():
    it = {"id": "x", "kind": "bill", "name": "X", "amount": 5, "start": "2026-01-31", "repeat": "monthly", "account": "chk",
          "category": "", "after": "2026-02-10"}
    got = [d.isoformat() for d in occurrences(it, D("2026-01-01"), D("2026-05-31"))]
    assert got == ["2026-02-28", "2026-03-31", "2026-04-30", "2026-05-31"]
    it["start"] = "2026-03-29"  # a start on the 29th stays on its day, clamped in February
    assert [d.isoformat() for d in occurrences(dict(it, start="2026-01-29"), D("2026-01-01"), D("2026-03-31"))] == ["2026-02-28", "2026-03-29"]


def test_biweekly_across_a_scenario_start_keeps_its_rhythm():
    base = {"id": "pay", "kind": "deposit", "name": "Pay", "amount": 100, "start": "2026-01-02", "repeat": "biweekly",
            "category": "", "account": "chk"}
    from moneybeam.model import REPEATS
    rep = "biweekly" if "biweekly" in REPEATS else next(k for k, v in REPEATS.items() if "2 weeks" in v[0])
    base["repeat"] = rep
    m = {"items": [base], "scenarios": [{"id": "s", "name": "S", "from": "2026-03-01", "created": "2026-01-01",
                                         "items": [dict(base, amount=150)]}]}
    got = {d.isoformat(): it["amount"] for it in effective_items(m, "s") for d in occurrences(it, D("2026-02-01"), D("2026-03-31"))}
    assert got == {"2026-02-13": 100, "2026-02-27": 100, "2026-03-13": 150, "2026-03-27": 150}


def test_asof_today_bill_on_that_day_is_not_applied_twice():
    t = D("2026-06-10")
    accts = [acct("chk", "checking", 1000, asof="2026-06-10")]
    bill = {"id": "b", "kind": "bill", "name": "B", "amount": 300, "start": "2026-06-10", "repeat": "monthly", "category": "", "account": "chk"}
    p = projection(accts, [bill], t)
    assert p["days"]["2026-06-10"] == 1000  # the balance typed on asOf already is after that day's bills
    assert p["days"]["2026-06-11"] == 1000
    assert p["days"]["2026-07-10"] == 700
    c = compute({"accounts": accts, "items": [bill], "actuals": [], "imports": [], "categories": [], "goals": {}, "scenarios": []}, t, 2026, 6)
    assert c["balancesAsOf"] is None and c["cash"] == 1000
