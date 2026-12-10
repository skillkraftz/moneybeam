"""Fixes from the 12-10 audit: work income gaps, timeline speed, lock release, account delete vs plan, bad plan block,
the one-time upgrade that moves the plan seed, hostname and checkpoints into the data file (all made-up numbers)."""
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import date

import pytest

from moneybeam import model, net, work
from moneybeam.store import Conflict, DataUnreadable, FileLock, Store
from moneybeam.web import serve
from test_views import acc, act, it, money

CP = [{"month": "2027-03", "target": 1000, "text": "a"}, {"month": "2027-06", "target": 2000, "text": "b"},
      {"month": "2027-09", "target": 3000, "text": "c"}, {"month": "2027-12", "target": 4200, "text": "d"}]


def start(store):
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def get(base, path):
    return json.loads(urllib.request.urlopen(base + path).read())


# 1. work income with a "today" before the chart's first month
def test_work_income_today_before_chart_start():
    m = money(items=[it("gig", "deposit", 500, "2026-01-05", "chk", category="work")])
    m["categories"] = [{"id": "work", "name": "Work", "color": "#111111"}]
    w = work.work_income(m, date(2026, 6, 10), CP)  # used to raise KeyError on the months between
    assert w["months"][0]["month"] == "2026-12" and w["thisMonth"]["month"] == "2026-06"
    assert {x["month"]: x["planned"] for x in w["months"]}["2026-12"] == 500


def test_demo_work_income_endpoint(tmp_path):
    from moneybeam.demo import build
    full, _ = build(tmp_path)
    srv, base = start(full)
    try:
        assert "error" not in get(base, "/api/work-income")
    finally:
        srv.shutdown()


# 2. timeline speed and the actuals key cache
def test_timeline_with_many_actuals_is_fast():
    acts = []
    for i in range(3000):
        d = f"2026-{1 + i % 9:02d}-{1 + i % 27:02d}"
        acts.append(act(f"o{i}", d, -(10 + i % 50), "chk", transfer=True))
        acts.append(act(f"i{i}", d, 10 + i % 50, "sav", transfer=True))
    m = money(actuals=acts)
    from moneybeam import history
    t0 = time.perf_counter()
    hist = history.build(m)
    out = model.timeline(m["accounts"], m["items"], date(2026, 10, 20), hist=hist)
    assert out["events"]
    assert time.perf_counter() - t0 < 0.3


def test_actuals_key_cached_by_mtime(tmp_path, monkeypatch):
    st = Store(tmp_path / "money.json")
    st.upsert("accounts", {"name": "Chk", "kind": "checking", "balance": 1, "asOf": "2026-01-01"})
    calls = []
    real = json.dumps
    monkeypatch.setattr("moneybeam.store.json.dumps", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    k1 = st.actuals_key([{"id": "a"}])
    n = len(calls)
    assert st.actuals_key([{"id": "a"}]) == k1 and len(calls) == n  # same file stamp: not hashed again
    st.upsert("accounts", {"name": "Sav", "kind": "savings", "balance": 1, "asOf": "2026-01-01"})
    assert st.actuals_key([{"id": "b"}]) != k1  # the file changed: hashed again


# 3. FileLock releases on failure
def test_filelock_failure_releases(tmp_path, monkeypatch):
    lk = FileLock(tmp_path / "x.lock")
    import fcntl
    real = fcntl.flock
    monkeypatch.setattr(fcntl, "flock", lambda *a: (_ for _ in ()).throw(OSError("forced")))
    with pytest.raises(OSError):
        lk.__enter__()
    monkeypatch.setattr(fcntl, "flock", real)
    done = []

    def other():
        with lk:
            done.append(1)
    t = threading.Thread(target=other, daemon=True)
    t.start()
    t.join(2)
    assert done == [1] and lk.fd is None and lk.depth == 0


# 4. account delete vs plan payments; a bad plan block
def test_delete_account_used_by_plan_payment(tmp_path):
    st = Store(tmp_path / "money.json")
    a = st.upsert("accounts", {"name": "Chk", "kind": "checking", "balance": 1, "asOf": "2026-01-01"})
    st.plan_upsert({"name": "Tire", "amount": 50, "due": "2026-12-20", "account": a["id"]})
    with pytest.raises(Conflict):
        st.delete("accounts", a["id"])


def test_bad_plan_block_is_500_and_file_untouched(tmp_path):
    p = tmp_path / "money.json"
    p.write_text(json.dumps({"money": {}, "settings": {}, "plan": {"houseFund": "lots", "payments": "x"}}))
    before = p.read_bytes()
    st = Store(p)
    with pytest.raises(DataUnreadable):
        st.plan()
    srv, base = start(st)
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            get(base, "/api/plan")
        assert e.value.code == 500 and "plan" in json.loads(e.value.read())["error"]
    finally:
        srv.shutdown()
    assert p.read_bytes() == before


# 5. the one-time upgrade
LEGACY = {"money": {"accounts": [acc("chk")], "items": [], "categories": [], "actuals": [], "imports": [], "goals": {},
                    "scenarios": []}}


def test_legacy_file_gets_plan_and_settings_once_with_backup(tmp_path):
    p = tmp_path / "money.json"
    p.write_text(json.dumps(LEGACY))
    st = Store(p)
    raw = json.loads(p.read_text())
    assert raw["plan"]["houseFund"] == 3255 and raw["plan"]["floor"] == 2000 and len(raw["plan"]["payments"]) == 4
    assert raw["settings"]["tailnetHost"] == "xps-1.tail9babd7.ts.net"
    assert [c["month"] for c in raw["settings"]["workCheckpoints"]] == ["2027-03", "2027-06", "2027-09", "2027-12"]
    assert list(tmp_path.glob("money.json.bak-*"))  # the daily backup came first
    assert json.loads(next(tmp_path.glob("money.json.bak-*")).read_text()) == LEGACY
    st.plan_upsert({"id": raw["plan"]["payments"][0]["id"], "_patch": True, "paid": True})
    for x in st.plan()["payments"]:
        st.plan_delete(x["id"])
    Store(p)  # a second load does not write the seed again
    assert json.loads(p.read_text())["plan"]["payments"] == []


def test_new_file_starts_empty_and_is_never_seeded(tmp_path):
    p = tmp_path / "money.json"
    st = Store(p)
    assert not p.exists()
    assert st.plan()["payments"] == [] and st.plan()["houseFund"] == 0
    assert st.settings()["tailnetHost"] is None and st.settings()["workCheckpoints"] == []
    st.upsert("accounts", {"name": "Chk", "kind": "checking", "balance": 1, "asOf": "2026-01-01"})
    Store(p)
    assert "payments" not in json.loads(p.read_text()).get("plan", {"payments": 1}) or Store(p).plan()["payments"] == []
    assert Store(p).plan()["payments"] == []


def test_host_check_uses_the_file_setting(tmp_path):
    p = tmp_path / "money.json"
    p.write_text(json.dumps({**LEGACY, "settings": {"tailnetHost": "box.example.ts.net", "workCheckpoints": []},
                             "plan": {"houseFund": 1, "floor": 0, "payments": []}}))
    srv, base = start(Store(p))
    try:
        h = {"Content-Type": "application/json", "Host": "box.example.ts.net"}
        r = urllib.request.Request(base + "/api/plan/settings", json.dumps({"floor": 5}).encode(), h, method="POST")
        assert json.loads(urllib.request.urlopen(r).read())["floor"] == 5
        h["Host"] = "xps-1.tail9babd7.ts.net"
        r = urllib.request.Request(base + "/api/plan/settings", json.dumps({"floor": 6}).encode(), h, method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r)
        assert e.value.code == 403
    finally:
        srv.shutdown()


def test_net_has_no_personal_host():
    assert not hasattr(net, "TAILNET_HOST")
