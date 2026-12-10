"""RG&E bills: parsing a bill's text, the anomaly mark, the import command, the endpoint and the page (all made-up text:
no real bill is ever in the repo)."""
import json
import threading
import urllib.request

import pytest

from moneybeam import rge
from moneybeam.cli import main
from moneybeam.store import Store
from moneybeam.web import serve


def bill(stmt="July 28, 2026", due="$396.70", prev="$158.16", paid="-149.00", fwd="$9.16", start="06/25/26", end="07/24/26",
         kwh=789, ccf=200, therms="205.7", elec="$151.24", gas="$199.11", gas_prev="E", gas_section=True,
         adjustments=None, kwh_meters=None):
    """A small made-up bill in the layout of `pdftotext -layout` output."""
    summary = [f"Previous invoice                                                               {prev}"]
    if adjustments:
        summary.append(f"Total adjustments                                                              {adjustments}")
    summary += [f"Payments received as of 07/27/26                                               {paid}",
                f"Balance forward                                                                  {fwd}",
                "Energy charges                                                                  350.35",
                "Miscellaneous charges                                                             1.19",
                f"Payment due upon receipt.                                                      {due}"]
    meters = kwh_meters or [f"0350393811               {end}    5265 A {start}          4476 A       {kwh}        {kwh} kwh         30 days"]
    gas_text = f"""
       Gas Service - PSC16 SC1 - Residential                           Service from: {start} - {end}
0000388044               {end}    1702 A {start}          1502 {gas_prev}       {ccf}            {ccf} ccf     30 days
Natural gas used (ccf)                       {ccf}
Energy content factor                x 1.028500
Natural gas used (therm)                   {therms}
Customer charge                                                                                             20.30
Energy assistance credit                                                                                    -3.00
Total Natural Gas Cost                                                                                $199.11
""".replace("$199.11", gas) if gas_section else ""
    return "\n".join([
        "                                              ANDREW EXAMPLE",
        f"                                    Statement Date:                  {stmt}",
        f"                                    Amount Due:                              {due}",
        "Account Summary", *summary, "",
        f"       Electricity Service - PSC19 SC1 - Residential                   Service from: {start} - {end}",
        "        Meter            Current Meter Read    Previous Meter Read      Reading           Billed      Billing",
        *meters,
        "Customer charge                                                                                             23.00",
        "Energy assistance credit                                                                                    -25.04",
        f"Delivery charge                               {kwh}   kwh   @   0.08375                                       66.08",
        f"Total Electricity Cost                                                                                  {elec}",
        gas_text,
        "Total Energy Charges                                                                                  $350.35"])


def test_parses_one_bill():
    b = rge.parse_bill(bill(adjustments="-20.00"), "RGE-7-26.txt")
    assert b["billDate"] == "2026-07-28" and b["month"] == "2026-07" and b["id"] == "2026-07-28"
    assert (b["periodStart"], b["periodEnd"]) == ("2026-06-25", "2026-07-24")
    assert b["kwh"] == 789 and b["therms"] == 205.7
    assert b["electric"] == 151.24 and b["gas"] == 199.11 and b["total"] == 396.70
    assert b["pastDue"] == 9.16 and b["payments"] == 149.0 and b["adjustments"] == -20.0
    assert b["credits"] == 28.04  # the electric 25.04 and gas 3.00 energy assistance credits
    assert b["flags"] == [] and b["notes"] == ["gas: an actual read after an estimate, so this month catches up"]


def test_a_credit_balance_forward_and_no_adjustments():
    b = rge.parse_bill(bill(fwd="$-1.16"), "x")
    assert b["pastDue"] == -1.16 and b["adjustments"] == 0


def test_missing_pieces_are_flagged_not_guessed():
    text = bill().replace("Natural gas used (therm)                   205.7\n", "").replace("Energy content factor                x 1.028500\n", "")
    b = rge.parse_bill(text, "x")
    assert b["therms"] is None and any("therms" in f for f in b["flags"])
    assert b["kwh"] == 789 and b["total"] == 396.70  # the rest still reads


def test_therms_from_ccf_when_the_therm_line_is_gone():
    b = rge.parse_bill(bill().replace("Natural gas used (therm)                   205.7\n", ""), "x")
    assert b["therms"] == pytest.approx(205.7, abs=0.01) and any("therms worked out from ccf" in n for n in b["notes"])


def test_kwh_comes_from_the_delivery_line_when_meters_split():
    meters = ["0350393811               09/23/26    6648 A 08/26/26           6158 A       490        490 kwh         29 days",
              "0350393811               09/24/26    6663 A 09/24/26           6648 A        15         15 kwh         1 days"]
    b = rge.parse_bill(bill(kwh=505, kwh_meters=meters), "x")
    assert b["kwh"] == 505 and b["flags"] == []


def test_no_gas_service_is_zero_not_a_flag():
    b = rge.parse_bill(bill(gas_section=False, elec="$350.35"), "x")
    assert b["therms"] == 0 and b["gas"] == 0 and b["flags"] == []


def test_totals_that_do_not_add_up_are_flagged():
    b = rge.parse_bill(bill(elec="$151.30"), "x")
    assert any("electric + gas" in f for f in b["flags"])


def test_not_a_bill_is_unreadable():
    assert rge.parse_bill("hello world", "x.txt") is None


def row(month, kwh, therms):
    return {"id": month + "-28", "month": month, "kwh": kwh, "therms": therms}


def test_anomaly_is_more_than_one_and_a_half_times_the_neighbours():
    rows = rge.annotate([row("2026-05", 300, 30), row("2026-06", 320, 29), row("2026-07", 330, 206),
                         row("2026-08", 340, 33), row("2026-09", 900, 31)])
    by = {r["month"]: r for r in rows}
    assert by["2026-07"]["anomaly"] == ["therms"]
    assert by["2026-09"]["anomaly"] == ["kwh"]  # the last month is compared with the one before it
    assert by["2026-08"]["anomaly"] == [] and by["2026-06"]["anomaly"] == []


def test_a_missing_number_never_flags_and_a_single_bill_has_no_neighbours():
    rows = rge.annotate([row("2026-01", None, None), row("2026-02", 500, 90), row("2026-03", 100, 10)])
    assert rows[0]["anomaly"] == []
    assert rge.annotate([row("2026-01", 999, 999)])[0]["anomaly"] == []


def write_bills(d, n=3):
    d.mkdir(exist_ok=True)
    for i in range(1, n + 1):
        (d / f"RGE-{i}-26.txt").write_text(bill(stmt=f"{['', 'January', 'February', 'March'][i]} 28, 2026", start=f"0{i}/01/26",
                                                  end=f"0{i}/27/26", kwh=300 + i, therms="30.5", ccf=30, gas_prev="A"))
    (d / "notes.txt").write_text("just my shopping list")
    return d


def test_import_command_stores_in_the_data_file_and_is_repeatable(tmp_path, capsys):
    data = tmp_path / "money.json"
    d = write_bills(tmp_path / "bills")
    assert main(["rge", "import", str(d), "--data", str(data)]) == 0
    out = capsys.readouterr().out
    assert "3 bills" in out and "notes.txt" in out  # the unreadable file is named
    st = Store(data)
    got = st.rge()
    assert [b["month"] for b in got["bills"]] == ["2026-01", "2026-02", "2026-03"]
    assert [u["file"] for u in got["unreadable"]] == ["notes.txt"]
    assert main(["rge", "import", str(d), "--data", str(data)]) == 0  # again: the same three, no duplicates
    assert len(st.rge()["bills"]) == 3
    assert st.money()["items"] == []


def test_import_keeps_the_money_data(tmp_path):
    from moneybeam.demo import SEED
    (tmp_path / "seed.json").write_text(json.dumps(SEED))
    st = Store(tmp_path / "money.json")
    st.import_file(tmp_path / "seed.json")
    n = len(st.money()["items"])
    assert main(["rge", "import", str(write_bills(tmp_path / "bills")), "--data", str(tmp_path / "money.json")]) == 0
    assert len(st.money()["items"]) == n and len(st.rge()["bills"]) == 3
    st.upsert("categories", {"name": "Later"})  # and a later money write keeps the bills
    assert len(st.rge()["bills"]) == 3


def test_import_of_an_empty_or_missing_folder_fails(tmp_path, capsys):
    (tmp_path / "none").mkdir()
    assert main(["rge", "import", str(tmp_path / "none"), "--data", str(tmp_path / "m.json")]) == 1
    assert "no bills" in capsys.readouterr().err
    assert main(["rge", "import", str(tmp_path / "missing"), "--data", str(tmp_path / "m.json")]) == 1


def test_endpoint_table_latest_and_unreadable(tmp_path):
    st = Store(tmp_path / "money.json")
    main(["rge", "import", str(write_bills(tmp_path / "bills")), "--data", str(tmp_path / "money.json")])
    srv = serve(st, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        j = json.load(urllib.request.urlopen(base + "/api/rge"))
        assert len(j["bills"]) == 3 and j["latest"]["month"] == "2026-03"
        assert j["latest"]["pastDue"] == 9.16 and [u["file"] for u in j["unreadable"]] == ["notes.txt"]
        assert "RG&amp;E" in urllib.request.urlopen(base + "/rge").read().decode()
    finally:
        srv.shutdown()


def test_endpoint_with_nothing_imported(tmp_path):
    srv = serve(Store(tmp_path / "money.json"), 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        j = json.load(urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/rge"))
        assert j["bills"] == [] and j["latest"] is None and j["unreadable"] == []
    finally:
        srv.shutdown()
