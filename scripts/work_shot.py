"""Screenshots of the Views page's Work income section with made-up data (never the real data file). Run in the lab:
  hyperbeam lab run --why pictures --dir . --collect docs/img/work -- uv run --with playwright python scripts/work_shot.py docs/img/work [suffix]
Made-up life: today is 2027-05-15; work deposits grow from $900 (Jan) with a 2.2k April, plus SSDI and a pretend-income marker
that must not count, and two planned work deposits. On a checkout without the section it just shoots the page (the 'before')."""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

SEED = {
    "categories": [{"id": "work", "name": "Work", "color": "#1f8fd6"}, {"id": "ben", "name": "Benefits", "color": "#7a4fd1"},
                   {"id": "home", "name": "Rent", "color": "#d4572a"}],
    "accounts": [{"id": "chk", "name": "Checking", "kind": "checking", "group": "Personal", "balance": 1200, "asOf": "2026-12-31"}],
    "items": [
        {"id": "ssdi", "kind": "deposit", "name": "SSDI", "amount": 1400, "start": "2026-12-03", "repeat": "monthly", "category": "ben", "account": "chk"},
        {"id": "pretend", "kind": "deposit", "name": "pretend income", "amount": 360, "start": "2026-12-01", "repeat": "monthly", "category": "work", "account": "chk",
         "note": "break-even marker"},
        {"id": "client", "kind": "deposit", "name": "Client retainer", "amount": 1800, "start": "2027-06-10", "repeat": "monthly", "category": "work", "account": "chk"},
        {"id": "gig", "kind": "deposit", "name": "Workshop", "amount": 900, "start": "2027-07-20", "repeat": "quarterly", "category": "work", "account": "chk"},
        {"id": "rent", "kind": "bill", "name": "Rent", "amount": 1000, "start": "2026-12-01", "repeat": "monthly", "category": "home", "account": "chk"},
    ],
    "goals": {"monthly": 0, "saveLabel": "", "saveTarget": 0},
}
WORK = {"2026-12": [500], "2027-01": [900], "2027-02": [1100], "2027-03": [600, 520], "2027-04": [1200, 1000], "2027-05": [850]}


def rows():
    out = []
    for mth, amts in WORK.items():
        for i, a in enumerate(amts):
            out.append({"date": f"{mth}-{6 + 9 * i:02d}", "amount": a, "description": "CLIENT PAYMENT", "category": "Work"})
        out.append({"date": f"{mth}-03", "amount": 1400, "description": "SSDI TREAS 310", "category": "Benefits"})
        out.append({"date": f"{mth}-01", "amount": 360, "description": "Pretend income", "category": "Work"})
        out.append({"date": f"{mth}-01", "amount": -1000, "description": "RENT", "category": "Rent"})
    return out


def main():
    from moneybeam.store import Store
    from moneybeam.web import serve
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/work").resolve()
    tag = sys.argv[2] if len(sys.argv) > 2 else "after"
    out.mkdir(parents=True, exist_ok=True)
    os.environ["MONEYBEAM_TODAY"] = "2027-05-15"
    tmp = Path(tempfile.mkdtemp())
    (tmp / "seed.json").write_text(json.dumps(SEED))
    store = Store(tmp / "money.json")
    store.import_file(tmp / "seed.json")
    store.import_actuals({"account": "chk", "source": "Made-up statements", "statementEnd": "2027-05-14", "transactions": rows()})
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/views"
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for name, w, h, scheme in (("desktop", 1280, 900, "light"), ("desktop-dark", 1280, 900, "dark"), ("phone", 390, 900, "light")):
            page = br.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
            page.goto(url)
            page.wait_for_selector("#cfChart svg, #cfChart .empty")
            if tag != "before":
                page.wait_for_selector("#workChart svg")
                txt = page.inner_text("#workStatus")
                print(name, txt.replace("\n", " | "))
                assert "$850 of $1,667 target" in txt and "$17,680/yr" in txt, txt  # Feb-Apr 1100+1120+2200, SSDI and the marker left out
                assert page.locator("#workChart svg rect[style*='opacity']").count() >= 7  # planned bars, lighter
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 0, f"{name}: page scrolls sideways by {over}px"
            page.screenshot(path=str(out / f"{name}-{tag}.png"), full_page=(tag == "before"))
            if tag != "before":
                page.locator("#workPanel").screenshot(path=str(out / f"{name}-{tag}-panel.png"))
        br.close()
    srv.shutdown()


if __name__ == "__main__":
    main()
