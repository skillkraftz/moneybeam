"""Screenshots of the Views page with made-up data (never the real data file). Run in the lab:
  hyperbeam lab run --dir . --collect docs/img -- uv run --with playwright python scripts/views_shot.py docs/img
The demo plan of demo_shot.py is moved back to December 2025 and given six months of made-up real transactions."""
import json
import os
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from demo_shot import DEMO  # noqa: E402


def demo():
    d = json.loads(json.dumps(DEMO).replace('"start": "2026-06-', '"start": "2025-12-').replace('"asOf": "2026-06-10"', '"asOf": "2025-12-31"'))
    return d


def tx(d, a, desc, cat):
    return {"date": d, "amount": a, "description": desc, "category": cat}


def made_up_actuals():
    """Jan to Jun 9 on Checking, A checking and the House fund: mostly like the plan, a few over, one missed, some unplanned."""
    chk, achk, house = [], [], []
    for mth in range(1, 7):
        p = f"2026-{mth:02d}-"
        last = 9 if mth == 6 else 28
        rows = [tx(p + "01", -1385 if mth == 3 else -1300, "RENT", "Rent"), tx(p + "05", 1500, "ACME PAYROLL", "Paycheck"),
                tx(p + "17", -{2: 103, 3: 88, 5: 102}.get(mth, 95), "ELECTRIC CO", "Utilities"),
                tx(p + "07", -(230 + 25 * (mth % 4)), "GROCERY MART", "Food"), tx(p + "09", -18, "STREAMING SERVICE", "Fun"),
                tx(p + "06", -200, "TRANSFER HOUSE FUND", ""), tx(p + "03", 80, "TUTORING VENMO", "Side gigs"),
                tx(p + "08", -4.5, "CORNER COFFEE", "Food"), tx(p + "08", -(20 + mth * 7), "LIQUOR STORE", "Fun"),
                tx(p + "12", -(40 + 6 * mth), "SHELL OIL", "Car")]
        if mth != 4:
            rows.append(tx(p + "30" if mth != 2 else "2026-02-28", -60, "INTERNET CO", "Utilities"))
        if mth == 3:
            rows.append(tx(p + "22", -540, "CAR INSURANCE", "Car"))
        if mth == 5:
            rows.append(tx(p + "14", -310, "VET (surprise)", "Fun"))
        if mth == 6:
            rows = [r for r in rows if r["date"] <= p + "09"]
        chk += [r for r in rows if r["date"] <= p + f"{last:02d}"]
        achk += [tx(p + "15", 2400 - (300 if mth == 2 else 0), "CLIENT INVOICE", "Side gigs"), tx(p + "02", -1100, "STUDIO RENT", "Rent")]
        house.append(tx(p + "06", 200, "FROM CHECKING", ""))
    return {"chk": chk, "achk": achk, "house": house}


def main():
    from moneybeam.store import Store
    from moneybeam.web import serve
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img").resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["MONEYBEAM_TODAY"] = "2026-06-10"
    tmp = Path(tempfile.mkdtemp())
    (tmp / "seed.json").write_text(json.dumps(demo()))
    store = Store(tmp / "money.json")
    store.import_file(tmp / "seed.json")
    for acct, rows in made_up_actuals().items():
        store.import_actuals({"account": acct, "source": f"Made-up statements for {acct}", "transactions": rows})
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    sc = json.load(urllib.request.urlopen(urllib.request.Request(url + "api/scenarios", method="POST", data=json.dumps(
        {"name": "Rent up from July", "from": "2026-07-01"}).encode(), headers={"Content-Type": "application/json"})))["id"]
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for name, w, h, scheme in (("views", 1920, 1000, "light"), ("views-dark", 1920, 1000, "dark"), ("views-phone", 400, 900, "light")):
            page = br.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
            page.goto(url)  # the calendar has the nav; follow it
            page.click("nav.top a[href='/views']")
            page.wait_for_selector("#cfChart svg")
            assert page.locator("#cfChart svg rect.hatch").count() > 0, "no hatched future bars"
            assert page.locator("#cfChart svg line.todayline").count() == 1
            assert page.locator("#catChart svg rect").count() > 10, "no stacked bars"
            assert page.locator("#pvaBox table.pva tbody tr").count() >= 3, "plan vs actual grid is empty"
            assert page.locator("#pvaBox td.c.over").count() > 0 and page.locator("#pvaBox td.c.under").count() > 0, "no over and under cells"
            assert page.locator("#pvaBox tr.unp").count() == 1, "no unplanned row"
            assert page.locator("#yList .yrow").count() > 5 and page.is_visible("#grpPanel") and page.locator("#grpChart svg path").count() >= 3
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 0, f"{name}: page scrolls sideways by {over}px"
            page.screenshot(path=str(out / f"{name}.png"), full_page=True)
            # the legend isolates one category
            n0 = page.locator("#catChart svg rect:not(.hit):not(.hatch)").count()
            page.locator("#catLegend button", has_text="Food").click()
            assert page.locator("#catChart svg rect:not(.hit):not(.hatch)").count() < n0, "isolating a category did nothing"
            page.locator("#catLegend button", has_text="Food").click()
            # hovers: a plan-vs-actual cell, and a cash flow month
            cell = page.locator("#pvaBox tr:not(.unp) td.c.over").first
            cell.scroll_into_view_if_needed()
            cell.hover()
            page.wait_for_selector("#tip:not([hidden])")
            assert "Planned" in page.inner_text("#tip") and "Actual" in page.inner_text("#tip")
            print(name, "tip:", page.inner_text("#tip").replace("\n", " | "))
            page.locator("section[aria-label='Plan vs actual']").screenshot(path=str(out / f"{name}-hover-plan-vs-actual.png"))
            page.locator("#cfChart svg").scroll_into_view_if_needed()
            box = page.locator("#cfChart svg").bounding_box()
            page.mouse.move(box["x"] + box["width"] * 0.7, box["y"] + 120)
            page.wait_for_selector("#tip:not([hidden])")
            page.locator("section[aria-label='Cash flow by month']").screenshot(path=str(out / f"{name}-hover-cash-flow.png"))
            # range, group, scenario follow
            for m in ("6", "24", "12"):
                page.click(f".range button[data-m='{m}']")
                page.wait_for_function(f"document.querySelectorAll('#cfChart svg rect.hit').length === {m}")
            page.select_option("#groupSel", "Business A")
            page.wait_for_selector("#status:has-text('Business A')")
            assert page.is_hidden("#grpPanel"), "groups chart shows for one group"
            page.reload(); page.wait_for_selector("#status:has-text('Business A')")
            assert page.input_value("#groupSel") == "Business A", "group not remembered"
            page.goto(url); page.wait_for_selector("#status:not(:has-text('Loading'))")  # the calendar remembers it too
            assert page.input_value("#groupSel") == "Business A"
            page.select_option("#groupSel", "")
            page.click("nav.top a[href='/views']")
            page.select_option("#scnSel", sc)
            page.wait_for_selector("#scnNote:not([hidden])")
            page.select_option("#scnSel", "")
            print(name, "ok")
        br.close()
    srv.shutdown()


if __name__ == "__main__":
    main()
