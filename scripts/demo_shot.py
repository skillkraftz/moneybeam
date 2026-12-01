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
        {"id": "chk", "name": "Checking", "kind": "cash", "balance": 900, "asOf": "2026-06-10"},
        {"id": "sav", "name": "Savings", "kind": "cash", "balance": 2500, "asOf": "2026-06-10"},
        {"id": "biz", "name": "Studio account", "kind": "cash", "balance": 1800, "asOf": "2026-06-10"},
        {"id": "snap", "name": "SNAP card", "kind": "snap", "balance": 120, "asOf": "2026-06-10"},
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
        {"id": "client", "kind": "deposit", "name": "Client invoice", "amount": 2400, "start": "2026-06-15", "repeat": "monthly", "category": "gig", "account": "biz"},
        {"id": "rentbiz", "kind": "bill", "name": "Studio rent", "amount": 1100, "start": "2026-06-01", "repeat": "monthly", "category": "home", "account": "biz"},
        {"id": "tax", "kind": "bill", "name": "Quarterly tax", "amount": 900, "start": "2026-06-30", "repeat": "quarterly", "category": "util", "account": "biz"},
        {"id": "movie", "kind": "bill", "name": "Movie night", "amount": 35, "start": "2026-06-13", "repeat": "once", "category": "fun", "account": "chk"},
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
                page.fill("#fDate", "2026-06-26")
                page.click("#saveBtn")
                cell = page.locator(".cal .day:not(.other)").nth(25)
                cell.locator(".chip").wait_for()
                assert "Test bill" in cell.inner_text()
                cell.locator(".chip").click()
                page.click("#delBtn"); page.click("#delBtn")
                page.wait_for_function("document.querySelectorAll('.cal .day:not(.other)')[25].querySelectorAll('.chip').length === 0")
                print("add/delete in the browser: ok")
            tl = page.locator("section[aria-label=Timeline]")
            tl.scroll_into_view_if_needed()
            assert tl.locator("#tlSvg path.line").count() >= 1, "no chart lines"
            tl.screenshot(path=str(out / f"timeline-{name}.png"))
            if name == "calendar":  # zoom presets, legend toggles, hover tooltip
                tl.locator("button[data-m='60']").click()
                tl.screenshot(path=str(out / "timeline-5years.png"))
                tl.locator("button[data-m='12']").click()
                n_before = tl.locator("#tlSvg path.line").count()
                tl.locator("#tlLegend button", has_text="Savings").click()
                assert tl.locator("#tlSvg path.line").count() == n_before - 1, "legend toggle did nothing"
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
        br.close()
    srv.shutdown()


main()
