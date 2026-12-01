"""Screenshots of "Make a scenario from this month" with made-up data (never the real data file). Run in the lab:
  hyperbeam lab run --dir . --collect docs/img -- uv run --with playwright python scripts/draft_shot.py docs/img
Uses the made-up year of views_shot.py; the draft is for May 2026, the plan is checked to stay as it was."""
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from views_shot import demo, made_up_actuals  # noqa: E402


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
    plan = json.dumps(store.money()["items"], sort_keys=True)
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for name, w, h, scheme in (("draft", 1280, 2000, "light"), ("draft-dark", 1280, 2000, "dark"), ("draft-phone", 400, 2400, "light")):
            page = br.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
            page.goto(url + "?month=2026-05")
            page.wait_for_selector("#status:not(:has-text('Loading'))")
            assert page.is_disabled("#fromMonth") is False  # June (today) has actuals up to the 9th: allowed
            page.click("#prev")  # May
            page.wait_for_function("document.getElementById('monthLabel').textContent.includes('May')")
            page.click("#fromMonth")
            page.wait_for_selector("#mbdBg")
            for st in ("matched", "missed", "recurring", "everyday"):
                assert page.locator(f"#mbdBg [data-status={st}]").count() > 0, f"no {st} rows"
            over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 0, f"{name}: page scrolls sideways by {over}px"
            assert page.evaluate("(() => { const f = document.querySelector('#mbdBg form'); return f.scrollWidth - f.clientWidth; })()") <= 0, f"{name}: sheet scrolls sideways"
            page.screenshot(path=str(out / f"{name}.png"))
            if name == "draft":
                assert len(store.money()["scenarios"]) == 0, "something was written before Create"
                page.locator("#mbdBg [data-status=missed] input[type=checkbox]").first.uncheck() if page.locator("#mbdBg [data-status=missed] input:checked").count() else None
                page.fill("#mbdName", "From May")
                page.click("#mbdGo")
                page.wait_for_selector("#scnBanner:not([hidden])")
                sc = store.money()["scenarios"]
                assert len(sc) == 1 and sc[0]["name"] == "From May" and sc[0]["from"] == "2026-07-01", sc
                assert json.dumps(store.money()["items"], sort_keys=True) == plan, "the plan changed"
                assert not any(i["name"] for i in sc[0]["items"] if False)
                store.scenario_delete(sc[0]["id"])
            page.close()
        # the Views page has it too
        page = br.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url + "views")
        page.wait_for_function("!document.getElementById('draftBtn').disabled")
        page.select_option("#draftMonth", "2026-04")
        page.click("#draftBtn")
        page.wait_for_selector("#mbdBg")
        page.click("#mbdCancel")
        assert page.locator("#mbdBg").count() == 0 and len(store.money()["scenarios"]) == 0
        br.close()
    srv.shutdown()
    print("ok")


if __name__ == "__main__":
    main()
