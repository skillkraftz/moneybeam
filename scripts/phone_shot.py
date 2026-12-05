"""Phone-width pictures with made-up data (demo_shot.DEMO, never the real file). Run in the lab:
  hyperbeam lab run --dir . --collect docs/img -- uv run --with playwright python scripts/phone_shot.py docs/img PREFIX
PREFIX is "before" or "after": calendar at 384px (grid and a tapped day), Views at 384px, desktop calendar."""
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
from views_shot import demo as views_demo, made_up_actuals  # noqa: E402


def main():
    from moneybeam.store import Store
    from moneybeam.web import serve
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img").resolve()
    pre = sys.argv[2] if len(sys.argv) > 2 else "after"
    out.mkdir(parents=True, exist_ok=True)
    os.environ["MONEYBEAM_TODAY"] = "2026-06-10"
    tmp = Path(tempfile.mkdtemp())
    seed = tmp / "seed.json"
    seed.write_text(json.dumps(views_demo()))
    store = Store(tmp / "money.json")
    store.import_file(seed)
    a = made_up_actuals()
    for acc, rows in (("chk", a["chk"]), ("achk", a["achk"]), ("house", a["house"])):
        store.import_actuals({"account": acc, "source": "made up", "transactions": rows})
    srv = serve(store, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        ph = br.new_page(viewport={"width": 384, "height": 820}, device_scale_factor=2, has_touch=True, is_mobile=True)
        ph.goto(url + "/")
        ph.wait_for_selector("#status:not(:has-text('Loading'))")
        ph.locator("section[aria-label=Calendar]").scroll_into_view_if_needed()
        ph.locator("section[aria-label=Calendar]").screenshot(path=str(out / f"phone-month-{pre}.png"))
        if pre == "after":
            ph.locator("#mgrid [data-day='2026-06-17']").tap()
            ph.locator("section[aria-label=Calendar]").screenshot(path=str(out / "phone-month-after-tapped.png"))
            over = ph.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert over <= 0, f"page scrolls sideways by {over}px"
            small = ph.evaluate("""[...document.querySelectorAll('nav.top a, header button, #mgrid [data-day], .monthnav button')].filter(e => e.offsetParent && e.getBoundingClientRect().height < 39.5).map(e => e.outerHTML.slice(0, 80))""")
            assert not small, f"tap targets under 40px: {small}"
        vp = br.new_page(viewport={"width": 384, "height": 820}, device_scale_factor=2, has_touch=True, is_mobile=True)
        vp.goto(url + "/views")
        vp.wait_for_selector("#yList .yrow")
        vp.locator("#yList").scroll_into_view_if_needed()
        vp.locator("#yList").screenshot(path=str(out / f"views-yearly-{pre}.png"))
        dk = br.new_page(viewport={"width": 1400, "height": 900})
        dk.goto(url + "/")
        dk.wait_for_selector("#status:not(:has-text('Loading'))")
        dk.locator("#cal").screenshot(path=str(out / f"desktop-month-{pre}.png"))
        br.close()
    print("shots ok", pre)


main()
