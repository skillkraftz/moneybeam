"""The phone month grid's pure helpers (src/moneybeam/ui/daygrid.js), run with node; skipped where node is missing."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "src" / "moneybeam" / "ui" / "daygrid.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def run(expr):
    code = f"const g = require({json.dumps(str(JS))}); console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_day_summary_in_out_net_and_dots():
    s = run('g.daySummary([{amount:1500},{amount:-1300},{amount:-95},{amount:80}], 12000)')
    assert (s["in"], s["out"], s["net"], s["count"]) == (1580, 1395, 185, 4)
    assert s["dots"] == {"in": 2, "out": 2, "xfer": 0} and s["low"] is False


def test_transfer_inside_the_view_moves_nothing_and_gets_its_own_dot():
    s = run('g.daySummary([{amount:0,transfer:true},{amount:-40}], 10)')
    assert (s["in"], s["out"], s["net"]) == (0, 40, -40)
    assert s["dots"] == {"in": 0, "out": 1, "xfer": 1}


def test_transfer_crossing_the_view_counts_as_money_but_shows_as_transfer():
    s = run('g.daySummary([{amount:-200,transfer:true}], 10)')
    assert (s["out"], s["net"]) == (200, -200) and s["dots"] == {"in": 0, "out": 0, "xfer": 1}


def test_empty_day_and_low_balance_mark():
    assert run('g.daySummary([], undefined)')["count"] == 0
    assert run('g.daySummary([], undefined)')["low"] is False
    assert run('g.daySummary([{amount:-50}], -3)')["low"] is True
    assert run('g.daySummary([], 0)')["low"] is False


def test_compact_money_fits_a_narrow_cell():
    assert run('[g.compact(85), g.compact(-1300), g.compact(1500), g.compact(-1100), g.compact(12400), g.compact(0)]') == ["+$85", "−$1.3k", "+$1.5k", "−$1.1k", "+$12k", "$0"]


def test_selected_day_follows_the_month():
    assert run('g.pickDay("2026-06-17","2026-06","2026-06-10")') == "2026-06-17"
    assert run('g.pickDay("2026-06-17","2026-07","2026-06-10")') == "2026-07-01"
    assert run('g.pickDay("2026-06-17","2026-06","2026-06-10")') == "2026-06-17"
    assert run('g.pickDay(null,"2026-06","2026-06-10")') == "2026-06-10"
    assert run('g.pickDay("2026-07-02","2026-06","2026-06-10")') == "2026-06-10"


def test_cell_amount_is_at_most_five_characters_without_dollar_sign():
    cases = [(-1800, "−1.8k"), (-12500, "−13k"), (94400, "+94k"), (99900, "+100k"), (-85, "−85"), (1500, "+1.5k"), (0, "0"),
             (-1250000, "−1.3M"), (-999999, "−1M"), (-9999, "−10k"), (-999, "−999")]
    for n, want in cases:
        got = run(f"g.cellAmount({n})")
        assert got == want, (n, got)
        assert len(got) <= 5
