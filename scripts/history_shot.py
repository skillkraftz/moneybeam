"""Screenshots of actuals next to the plan, with made-up data: about three months of fake imported transactions.
  hyperbeam lab run --dir . --collect docs/img -- uv run --with playwright python scripts/history_shot.py docs/img
The plan comes from demo_shot.DEMO, its monthly and repeating items moved back to March."""
import json
import os
import random
import sys
import tempfile
import threading
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from demo_shot import DEMO  # noqa: E402
from moneybeam.model import add_months  # noqa: E402

TODAY = date(2026, 6, 10)


def back(it):
    """The same item, starting earlier so March, April and May have a plan too."""
    d = date.fromisoformat(it["start"])
    if it["repeat"] in ("monthly", "quarterly"):
        d = add_months(d, -3)
    elif it["repeat"] == "biweekly":
        d -= timedelta(days=14 * 7)
    elif it["repeat"] == "weekly":
        d -= timedelta(days=7 * 14)
    return {**it, "start": d.isoformat()}


def fake_actuals():
    """Rows (account, date, amount, description, category) for March 1 to June 9: mostly the plan with small differences,
    a missed internet bill, a skipped tutoring week, unplanned spending, and transfers on both sides."""
    r = random.Random(7)
    rows = []

    def add(acc, d, amt, desc, cat=""):
        rows.append((acc, d.isoformat(), round(amt, 2), desc, cat))
    d = date(2026, 3, 1)
    while d <= date(2026, 6, 9):
        if d.day == 1:
            add("chk", d + timedelta(days=r.choice([0, 0, 1])), -1300, "RENT " + d.strftime("%B").upper(), "Rent")
        if d.day == 6:
            add("chk", d, -200, "TRANSFER HOUSE FUND"); add("house", d, 200, "FROM CHECKING 4471")
        if d.day == 9:
            add("chk", d, -18, "STREAMING SERVICE", "Fun")
        if d.day == 12:
            add("visa", d, -r.choice([40, 43.2, 38.6]), "SHELL OIL 1234", "Car")
        if d.day == 17:
            add("chk", d + timedelta(days=r.choice([0, 1, 2])), -r.choice([91.4, 97.8, 102.3]), "CITY POWER", "Utilities")
        if d.day == 25:
            add("chk", d, -40, "VISA PAYMENT"); add("visa", d, 40, "PAYMENT THANK YOU")
        if d.day == 30 and d.month in (3,) or (d.month == 6 and d.day == 30):
            pass
        if (d - date(2026, 2, 27)).days % 14 == 0:
            add("chk", d + timedelta(days=r.choice([0, 0, 1])), r.choice([1500, 1500, 1497.5]), "ACME PAYROLL", "Paycheck")
        if (d - date(2026, 2, 20)).days % 7 == 0 and r.random() > 0.2:
            add("chk", d, 80, "TUTORING VENMO", "Side gigs")
        if r.random() < 0.16:
            add("chk", d, -round(r.uniform(18, 80), 2), r.choice(["GROCERY MART 22", "CORNER COFFEE", "HARDWARE DEPOT", "PIZZA PLACE"]), "Food")
        if d.month in (3, 4, 5) and d.day == 30 - (d.month == 3) * 0 and False:
            pass
        d += timedelta(days=1)
    for m in (4, 5):  # internet is billed on the 30th (March: 30th too); it is missed in April
        if m == 5:
            add("chk", date(2026, m, 30), -60, "INTERNET CO", "Utilities")
    add("chk", date(2026, 3, 30), -60, "INTERNET CO", "Utilities")
    add("chk", date(2026, 5, 14), -149.99, "NEW HEADPHONES", "Fun")  # unplanned
    return rows


def main():
    from moneybeam.store import Store
    from moneybeam.web import serve
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img").resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["MONEYBEAM_TODAY"] = TODAY.isoformat()
    demo = json.loads(json.dumps(DEMO))
    demo["items"] = [back(i) for i in demo["items"]]
    for a in demo["accounts"]:
        a["asOf"] = "2026-05-31"
    demo["accounts"][0]["balance"] = 6200
    tmp = Path(tempfile.mkdtemp())
    seed = tmp / "seed.json"
    seed.write_text(json.dumps(demo))
    store = Store(tmp / "money.json")
    store.import_file(seed)
    rows = fake_actuals()
    for acc in ("chk", "house", "visa"):
        for lo, hi in (("2026-03-01", "2026-03-31"), ("2026-04-01", "2026-04-30"), ("2026-05-01", "2026-05-31"), ("2026-06-01", "2026-06-09")):
            mine = [x for x in rows if x[0] == acc and lo <= x[1] <= hi]
            if not mine:
                continue
            batch = {"account": acc, "source": f"{acc} statement {lo[:7]} (made up)", "statementEnd": hi,
                     "transactions": [{"date": d, "amount": a, "description": t, "category": c} for _, d, a, t, c in mine]}
            if acc == "chk" and lo == "2026-06-01":  # the last statement: its balance is a little off what the transactions add up to
                batch["endBalance"] = round(6200 + sum(x[2] for x in rows if x[0] == "chk" and "2026-06-01" <= x[1] <= "2026-06-09") + 12.4, 2)
            store.import_actuals(batch)
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    st = json.load(urllib.request.urlopen(url + "api/state?month=2026-05"))
    m = st["match"]
    print("May: matched", len(m["matched"]), "missed", len(m["missed"]), "unplanned", len(m["unplanned"]), "| actual", st["actualMonth"]["in"], st["actualMonth"]["out"])
    assert m["matched"] and m["missed"] and m["unplanned"], "the demo needs all three"
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for name, w, h, scheme in (("light", 1920, 1000, "light"), ("dark", 1920, 1000, "dark"), ("phone", 400, 900, "light")):
            page = br.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
            page.goto(url)
            page.wait_for_selector("#status:not(:has-text('Loading'))")
            assert page.is_visible("#anchorBox") and "from the statement" in page.inner_text("#anchorBox"), "re-anchor offer"
            page.screenshot(path=str(out / f"history-june-{name}.png"), full_page=True)
            page.click("#prev")
            page.wait_for_selector("#monthLabel:has-text('May')")
            page.wait_for_selector("#actStrip:not([hidden])")
            if w >= 1000:
                assert page.locator(".cal .chip.hit").count() >= 3 and page.locator(".cal .chip.missed").count() >= 1
                assert page.locator(".cal .chip.unplanned").count() >= 1
            assert page.is_visible("#thAct")
            page.screenshot(path=str(out / f"history-month-{name}.png"), full_page=True)
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 0, f"{name}: page scrolls sideways by {over}px"
            tl = page.locator("section[aria-label=Timeline]")
            tl.scroll_into_view_if_needed()
            assert page.is_visible("#zPast") and tl.locator("#tlSvg line.todayline").count() == 1
            tl.screenshot(path=str(out / f"history-timeline-{name}.png"))
            tl.locator("button[data-m='-12']").click()
            assert tl.locator("#tlSvg line.todayline").count() == 1
            box = page.locator("#tlSvg").bounding_box()
            page.mouse.move(box["x"] + box["width"] * 0.25, box["y"] + 150)
            if page.locator("#tlTip:not([hidden])").count():
                print(name, "tooltip:", page.inner_text("#tlTip").replace("\n", " | ")[:200])
            tl.screenshot(path=str(out / f"history-timeline-pastyear-{name}.png"))
            print(name, "ok")
        br.close()
    srv.shutdown()


if __name__ == "__main__":
    main()
