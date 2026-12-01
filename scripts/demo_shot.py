"""Screenshots of the page with made-up data (never the real data file). Run in the lab:
  hyperbeam lab run --dir . --collect docs/img -- uv run --with playwright python scripts/demo_shot.py
Needs playwright + chromium (`uv run --with playwright python -m playwright install chromium`, once)."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

DEMO = {
    "categories": [
        {"id": "work", "name": "Paycheck", "color": "#1f8fd6"}, {"id": "gig", "name": "Side gigs", "color": "#2e9e5b"},
        {"id": "home", "name": "Rent", "color": "#7a4fd1"}, {"id": "util", "name": "Utilities", "color": "#e0a21a"},
        {"id": "food", "name": "Food", "color": "#5aa832"}, {"id": "car", "name": "Car", "color": "#d4572a"},
        {"id": "fun", "name": "Fun", "color": "#e05a9c"},
    ],
    "accounts": [
        {"id": "chk", "name": "Checking", "kind": "checking", "group": "Personal", "balance": 900, "asOf": "2026-06-10"},
        {"id": "house", "name": "House fund", "kind": "savings", "group": "Personal", "inOnly": True, "balance": 2500, "asOf": "2026-06-10"},
        {"id": "visa", "name": "Visa", "kind": "credit", "group": "Personal", "balance": 120, "asOf": "2026-06-10"},
        {"id": "snap", "name": "SNAP card", "kind": "snap", "group": "Personal", "balance": 120, "asOf": "2026-06-10"},
        {"id": "achk", "name": "A checking", "kind": "checking", "group": "Business A", "balance": 1800, "asOf": "2026-06-10"},
        {"id": "asav", "name": "A savings", "kind": "savings", "group": "Business A", "balance": 3000, "asOf": "2026-06-10"},
        {"id": "bdep", "name": "B deposits", "kind": "checking", "group": "Business B", "balance": 800, "asOf": "2026-06-10"},
        {"id": "bops", "name": "B operations", "kind": "checking", "group": "Business B", "balance": 400, "asOf": "2026-06-10"},
    ],
    "items": [
        {"id": "pay", "kind": "deposit", "name": "Paycheck", "amount": 1500, "start": "2026-06-05", "repeat": "biweekly", "category": "work", "account": "chk"},
        {"id": "gig", "kind": "deposit", "name": "Tutoring", "amount": 80, "start": "2026-06-03", "repeat": "weekly", "category": "gig", "account": "chk", "goal": True},
        {"id": "snapin", "kind": "deposit", "name": "SNAP", "amount": 250, "start": "2026-06-04", "repeat": "monthly", "category": "food", "account": "snap"},
        {"id": "rent", "kind": "bill", "name": "Rent", "amount": 1300, "start": "2026-06-01", "repeat": "monthly", "category": "home", "account": "chk"},
        {"id": "power", "kind": "bill", "name": "Electric", "amount": 95, "start": "2026-06-17", "repeat": "monthly", "category": "util", "account": "chk"},
        {"id": "net", "kind": "bill", "name": "Internet", "amount": 60, "start": "2026-06-30", "repeat": "monthly", "category": "util", "account": "chk"},
        {"id": "groc", "kind": "bill", "name": "Groceries", "amount": 250, "start": "2026-06-06", "repeat": "monthly", "category": "food", "account": "snap"},
        {"id": "ins", "kind": "bill", "name": "Car insurance", "amount": 540, "start": "2026-06-22", "repeat": "semiannual", "category": "car", "account": "chk"},
        {"id": "movie", "kind": "bill", "name": "Movie night", "amount": 35, "start": "2026-06-13", "repeat": "once", "category": "fun", "account": "chk"},
        {"id": "gas", "kind": "bill", "name": "Gas (card)", "amount": 40, "start": "2026-06-12", "repeat": "monthly", "category": "car", "account": "visa"},
        {"id": "payoff", "kind": "transfer", "name": "Pay off Visa", "amount": 40, "start": "2026-06-25", "repeat": "monthly", "account": "chk", "to": "visa"},
        {"id": "tohouse", "kind": "transfer", "name": "House savings", "amount": 200, "start": "2026-06-06", "repeat": "monthly", "account": "chk", "to": "house"},
        {"id": "dentist", "kind": "bill", "name": "Dentist", "amount": 150, "start": "2026-06-18", "repeat": "once", "category": "fun", "account": "house"},
        {"id": "client", "kind": "deposit", "name": "Client invoice", "amount": 2400, "start": "2026-06-15", "repeat": "monthly", "category": "gig", "account": "achk"},
        {"id": "rentbiz", "kind": "bill", "name": "Studio rent", "amount": 1100, "start": "2026-06-01", "repeat": "monthly", "category": "home", "account": "achk"},
        {"id": "tax", "kind": "bill", "name": "Quarterly tax", "amount": 900, "start": "2026-06-30", "repeat": "quarterly", "category": "util", "account": "achk"},
        {"id": "asave", "kind": "transfer", "name": "Move to A savings", "amount": 500, "start": "2026-06-16", "repeat": "monthly", "account": "achk", "to": "asav"},
        {"id": "draw", "kind": "transfer", "name": "Owner draw", "amount": 600, "start": "2026-06-20", "repeat": "monthly", "account": "achk", "to": "chk"},
        {"id": "sales", "kind": "deposit", "name": "Shop sales", "amount": 450, "start": "2026-06-05", "repeat": "weekly", "category": "gig", "account": "bdep"},
        {"id": "fund", "kind": "transfer", "name": "Fund operations", "amount": 1200, "start": "2026-06-08", "repeat": "monthly", "account": "bdep", "to": "bops"},
        {"id": "supplies", "kind": "bill", "name": "Supplies", "amount": 350, "start": "2026-06-11", "repeat": "monthly", "category": "util", "account": "bops"},
        {"id": "software", "kind": "bill", "name": "Software", "amount": 90, "start": "2026-06-14", "repeat": "monthly", "category": "util", "account": "bops"},
    ],
    "goals": {"monthly": 650, "saveLabel": "Emergency fund", "saveTarget": 6000},
}


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from moneybeam.store import Store
    from moneybeam.web import serve
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img").resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["MONEYBEAM_TODAY"] = "2026-06-10"
    tmp = Path(tempfile.mkdtemp())
    seed = tmp / "seed.json"
    seed.write_text(json.dumps(DEMO))
    store = Store(tmp / "money.json")
    store.import_file(seed)
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    urllib.request.urlopen(url + "api/state").read()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for name, w, h, scheme in (("calendar", 1920, 1000, "light"), ("calendar-dark", 1920, 1000, "dark"),
                                   ("phone", 400, 900, "light")):
            page = br.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
            page.goto(url)
            page.wait_for_selector("#status:not(:has-text('Loading'))")
            page.screenshot(path=str(out / f"{name}.png"), full_page=True)
            print(name, "ok")
            # nothing may make the page scroll sideways, and the column stays at 1180px
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            wide = page.evaluate("document.querySelector('.wrap').clientWidth - 32")
            assert over <= 0, f"{name}: page scrolls sideways by {over}px"
            assert wide <= 1180.5, f"{name}: column is {wide}px wide"
            if name == "calendar":  # click through: add a bill from "+ Bill", edit it, delete it (two steps)
                page.click("#addBill")
                page.fill("#fName", "Test bill")
                page.fill("#fAmount", "42")
                page.fill("#fDate", "2026-06-27")
                page.click("#saveBtn")
                cell = page.locator(".cal .day:not(.other)").nth(26)
                cell.locator(".chip").wait_for()
                assert "Test bill" in cell.inner_text(), (cell.inner_text(), page.inner_text("#status"))
                cell.locator(".chip").click()
                page.click("#delBtn"); page.click("#delBtn")
                page.wait_for_function("document.querySelectorAll('.cal .day:not(.other)')[26].querySelectorAll('.chip').length === 0")
                print("add/delete in the browser: ok")
            if w >= 1000:  # the accounts table fits its panel: every column shows, no sideways scroll
                tw = page.locator("#accTable").locator("xpath=..")
                assert tw.evaluate("e => e.scrollWidth - e.clientWidth") <= 0, "accounts table is clipped"
            tl = page.locator("section[aria-label=Timeline]")
            tl.scroll_into_view_if_needed()
            assert tl.locator("#tlSvg path.line").count() >= 1, "no chart lines"
            tl.screenshot(path=str(out / f"timeline-{name}.png"))
            if name == "calendar":  # zoom presets, legend toggles, hover tooltip
                tl.locator("button[data-m='60']").click()
                tl.screenshot(path=str(out / "timeline-5years.png"))
                tl.locator("button[data-m='12']").click()
                n_before = tl.locator("#tlSvg path.line").count()
                tl.locator("#tlLegend button", has_text="House fund").click()  # more than 3 accounts: they start off
                tl.locator("#tlLegend button", has_text="Visa").click()  # the card line sits below $0
                assert tl.locator("#tlSvg path.line").count() == n_before + 2, "legend toggle did nothing"
                box = page.locator("#tlSvg").bounding_box()
                page.mouse.move(box["x"] + box["width"] * 0.3, box["y"] + 150)
                page.wait_for_selector("#tlTip:not([hidden])")
                print("tooltip:", page.inner_text("#tlTip").replace("\n", " | "))
                tl.screenshot(path=str(out / "timeline-hover.png"))
            if name == "phone":
                box = page.locator("#tlSvg").bounding_box()
                page.mouse.click(box["x"] + box["width"] * 0.4, box["y"] + 120)
                page.wait_for_selector("#tlTip:not([hidden])")
                tl.screenshot(path=str(out / "timeline-phone-tap.png"))
            if name == "phone":  # the agenda replaces the grid
                assert page.is_visible("#agenda") and not page.is_visible("#cal")
            assert page.is_visible("#warnBox") and "Dentist" in page.inner_text("#warnBox"), "inOnly warning missing"
            # one group at a time: Business A, remembered across a reload
            page.select_option("#groupSel", "Business A")
            page.wait_for_function("document.querySelector('#warnBox').hidden")
            page.wait_for_selector("#status:has-text('Showing')")
            assert page.locator("#accTable tfoot").inner_text().startswith("Business A"), "footer did not follow the group"
            assert page.locator("#tlLegend button").count() == 3, "timeline lines did not follow the group"  # Total + 2 accounts
            page.reload()
            page.wait_for_selector("#status:not(:has-text('Loading'))")
            assert page.input_value("#groupSel") == "Business A", "group choice not remembered"
            page.screenshot(path=str(out / f"group-{name}.png"), full_page=True)
            print("group", name, "ok")
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 0, f"group {name}: page scrolls sideways by {over}px"
            if name == "calendar":  # add a transfer from the form, and the validation
                page.select_option("#groupSel", "")
                page.click("#addTransfer")
                page.fill("#fName", "Test move"); page.fill("#fAmount", "25"); page.fill("#fDate", "2026-06-27")
                page.select_option("#fAcc", "chk"); page.select_option("#fTo", "house")
                page.click("#saveBtn")
                page.wait_for_selector(".cal .chip.xfer:has-text('Test move')")
                page.locator(".cal .chip.xfer", has_text="Test move").click()
                page.click("#delBtn"); page.click("#delBtn")
                page.wait_for_function("!document.querySelector('.chip.xfer[title*=\"Test move\"]')")
                print("transfer add/delete in the browser: ok")
        br.close()
    srv.shutdown()


main()
