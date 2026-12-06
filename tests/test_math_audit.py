"""Audit of the money math and the CLI imports: tricky dates, cents, amounts, duplicates. Made-up data only."""
import json
from datetime import date

import pytest

from moneybeam.actuals import BadImport, parse_amount
from moneybeam.cli import main
from moneybeam.model import add_months, occurrences, projection, timeline
from moneybeam.store import Invalid, Store


def item(**k):
    d = dict(id="x", name="x", kind="bill", amount=10, start="2024-01-31", repeat="monthly", category="", account="c")
    d.update(k)
    return d


def days(it, lo, hi):
    return [d.isoformat() for d in occurrences(it, date.fromisoformat(lo), date.fromisoformat(hi))]


def test_monthly_31st_clamps_but_returns_to_31():
    assert days(item(), "2024-01-01", "2024-06-30") == [
        "2024-01-31", "2024-02-29", "2024-03-31", "2024-04-30", "2024-05-31", "2024-06-30"]


def test_yearly_feb_29():
    assert days(item(start="2024-02-29", repeat="yearly"), "2024-01-01", "2029-12-31") == [
        "2024-02-29", "2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29", "2029-02-28"]


@pytest.mark.parametrize("rep,step", [("weekly", 7), ("biweekly", 14)])
def test_day_steps_keep_phase_across_dst_weeks_and_windows(rep, step):
    full = days(item(repeat=rep, start="2024-03-01"), "2024-03-01", "2025-03-01")  # spans both US DST changes
    assert all((date.fromisoformat(b) - date.fromisoformat(a)).days == step for a, b in zip(full, full[1:]))
    cut = days(item(repeat=rep, start="2024-03-01"), "2024-11-01", "2025-03-01")
    assert cut == [d for d in full if d >= "2024-11-01"]


@pytest.mark.parametrize("rep", ["monthly", "quarterly", "semiannual", "yearly", "weekly"])
def test_any_window_is_a_slice_of_the_full_series(rep):
    it = item(repeat=rep, start="2023-08-31", end="2027-02-28")
    full = days(it, "2020-01-01", "2030-01-01")
    for lo, hi in [("2024-02-29", "2025-03-01"), ("2023-08-31", "2023-08-31"), ("2026-12-31", "2028-01-01")]:
        assert days(it, lo, hi) == [d for d in full if lo <= d <= hi]
    assert full[-1] <= "2027-02-28"


def test_end_date_inclusive_and_before_window():
    assert days(item(end="2024-03-31"), "2024-01-01", "2024-12-31")[-1] == "2024-03-31"
    assert days(item(end="2024-02-01"), "2024-03-01", "2024-09-01") == []


def test_add_months_never_overflows():
    assert add_months(date(2024, 1, 31), 13) == date(2025, 2, 28)
    assert add_months(date(2024, 3, 31), -1) == date(2024, 2, 29)


ACC = [dict(id="c", name="C", kind="checking", balance=1000.10, asOf="2026-12-06", group="Personal")]


def test_five_year_timeline_is_fast_and_ends_on_the_projection():
    items = [item(id="a", kind="deposit", repeat="weekly", start="2026-01-01", amount=33.33),
             item(id="b", repeat="biweekly", start="2026-01-01", amount=7.77),
             item(id="d", start="2026-01-31", amount=0.10)]
    today = date(2026, 12, 6)
    tl = timeline(ACC, items, today)
    proj = projection(ACC, items, today, days=366 * 5 + 2)
    last = tl["events"][-1]
    assert tl["end"] == "2031-12-06"
    assert last["total"] == proj["net"][last["date"]]


def test_balances_are_whole_cents():
    items = [item(kind="deposit", repeat="weekly", amount=0.1, start="2026-12-07")]
    p = projection(ACC, items, date(2026, 12, 6), days=366 * 5)
    assert all(round(v, 2) == v for v in p["days"].values())


@pytest.fixture
def st(tmp_path):
    s = Store(tmp_path / "m.json")
    s.upsert("accounts", dict(name="Chk", balance=100, asOf="2026-12-06"))
    return s


def test_amounts_are_kept_in_whole_cents(st):
    row = st.upsert("items", dict(name="rent", kind="bill", amount=10.005, start="2026-12-31", account="chk"))
    assert row["amount"] == 10.01 or row["amount"] == 10.0  # float half-cent: either way two decimals
    assert round(row["amount"], 2) == row["amount"]
    assert st.upsert("accounts", dict(name="B", balance=0.1 + 0.2))["balance"] == 0.3


def test_absurd_amounts_refused(st):
    with pytest.raises(Invalid):
        st.upsert("items", dict(name="big", kind="bill", amount=1e300, start="2026-12-31", account="chk"))
    with pytest.raises(Invalid):
        st.upsert("accounts", dict(name="big", balance=-1e13))


@pytest.mark.parametrize("s,want", [("1,200.50", 1200.5), ("(5.00)", -5.0), ("$-3", -3.0), ("1e2", 100.0), (".5", 0.5),
                                    (-4.25, -4.25), ("12,345,678.9", 12345678.9)])
def test_parse_amount_ok(s, want):
    assert parse_amount(s) == want


@pytest.mark.parametrize("s", ["1,5", "1_000", "٣", "--5", "5-", "0x10", "infinity", "nan", "1,23,456", ",5", "", ".", "1e999"])
def test_parse_amount_refuses_what_float_would_misread(s):
    with pytest.raises(BadImport):
        parse_amount(s)


SEED = {"categories": [{"name": "Food"}], "accounts": [{"name": "Chk", "kind": "checking", "balance": 100,
                                                          "asOf": "2026-01-01"}], "items": []}


def run(tmp_path, *args):
    return main([*args, "--data", str(tmp_path / "m.json")])


def test_seed_without_ids_gets_ids_and_imports_work(tmp_path, capsys):
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    assert run(tmp_path, "import", str(tmp_path / "seed.json")) == 0
    (tmp_path / "a.csv").write_text("Date,Amount,Description\n2026-01-05,-5.10,Cafe\n01/06/2026,\"1,200.00\",Pay\n")
    assert run(tmp_path, "import-actuals", str(tmp_path / "a.csv"), "--account", "Chk") == 0
    assert "added 2 of 2" in capsys.readouterr().out


def test_seed_repeated_ids_are_made_unique(tmp_path):
    seed = dict(SEED, accounts=[dict(SEED["accounts"][0], id="a"), dict(SEED["accounts"][0], id="a")])
    (tmp_path / "seed.json").write_text(json.dumps(seed))
    assert run(tmp_path, "import", str(tmp_path / "seed.json")) == 0
    assert len({a["id"] for a in Store(tmp_path / "m.json").money()["accounts"]}) == 2


def test_replace_keeps_a_backup_and_never_without_flag(tmp_path, capsys):
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    run(tmp_path, "import", str(tmp_path / "seed.json"))
    assert run(tmp_path, "import", str(tmp_path / "seed.json")) == 1
    assert run(tmp_path, "import", str(tmp_path / "seed.json"), "--replace") == 0
    assert list(tmp_path.glob("m.json.bak-*"))


def test_reimport_adds_nothing_and_repeats_inside_one_file_are_kept(tmp_path, capsys):
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    run(tmp_path, "import", str(tmp_path / "seed.json"))
    (tmp_path / "a.csv").write_text("date,amount,description\n2026-01-05,-5.10,Cafe\n2026-01-05,-5.10,Cafe\n")
    for want in ("added 2 of 2", "added 0 of 2"):
        assert run(tmp_path, "import-actuals", str(tmp_path / "a.csv"), "--account", "chk") == 0
        assert want in capsys.readouterr().out
    assert len(Store(tmp_path / "m.json").money()["actuals"]) == 2


def test_cli_bad_files_exit_1_not_a_traceback(tmp_path, capsys):
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    run(tmp_path, "import", str(tmp_path / "seed.json"))
    (tmp_path / "bad.json").write_text("{")
    (tmp_path / "list.json").write_text("[]")
    (tmp_path / "bin.csv").write_bytes(b"\xff\xfe\x00")
    for f in ("bad.json", "list.json", "bin.csv", "missing.json"):
        assert run(tmp_path, "import-actuals", str(tmp_path / f), "--account", "chk") == 1
