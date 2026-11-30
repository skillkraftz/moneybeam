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
        {"id": "movie", "kind": "bill", "name": "Movie night", "amount": 35, "start": "2026-06-13", "repeat": "once", "category": "fun", "account": "chk"},
    ],
    "goals": {"monthly": 650, "savings": {"label": "Emergency fund", "amount": 6000}},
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
        for name, w, h in (("calendar", 1920, 1000), ("wide", 2560, 1200), ("phone", 400, 900)):
            page = br.new_page(viewport={"width": w, "height": h})
            page.goto(url)
            page.wait_for_selector(".day.today")
            page.screenshot(path=str(out / f"{name}.png"), full_page=True)
            print(name, "ok")
            # nothing may make the page scroll sideways, and every card stays inside the 1180px column
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            widest = page.evaluate("Math.max(...[...document.querySelectorAll('#page > *')].map(e => e.getBoundingClientRect().width))")
            assert over <= 0, f"{name}: page scrolls sideways by {over}px"
            assert widest <= 1181, f"{name}: a block is {widest}px wide"
            if name == "calendar":  # click through: add a bill on the 15th, then delete it
                page.click('.day[data-date="2026-06-15"]')
                page.fill('input[name=name]', "Test bill")
                page.fill('input[name=amount]', "42")
                page.click("#f button.primary")
                page.wait_for_selector('.day[data-date="2026-06-15"] .chip')
                assert "Test bill" in page.inner_text('.day[data-date="2026-06-15"]')
                page.click('.day[data-date="2026-06-15"] .chip')
                page.click("#del"); page.click("#del")
                page.wait_for_function('!document.querySelector(\'.day[data-date="2026-06-15"] .chip\')')
                print("add/delete in the browser: ok")
        br.close()
    srv.shutdown()


main()
