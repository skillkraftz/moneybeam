"""390 px pictures of the Plan page: after-line, paid dates, paid rows last (made-up data, temp file)."""
import sys, tempfile, threading, os
from pathlib import Path
os.environ["MONEYBEAM_TODAY"] = "2026-12-10"
from playwright.sync_api import sync_playwright
from moneybeam.store import Store
from moneybeam.web import serve

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
srv = serve(Store(Path(tempfile.mkdtemp()) / "money.json"), 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    br = pw.chromium.launch(); pg = br.new_page(viewport={"width": 390, "height": 900})
    pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/plan"); pg.wait_for_selector(".row")
    pg.screenshot(path=out / "1-unpaid.png", full_page=True)
    pg.check("[data-paid=windshield]"); pg.wait_for_selector(".row.paid")
    pg.screenshot(path=out / "2-one-paid.png", full_page=True)
    for pid in ("rg-e", "algoviewz-close", "credit-card"):
        pg.check(f"[data-paid={pid}]"); pg.wait_for_function(f"document.querySelector('[data-paid={pid}]').checked")
    pg.wait_for_function("document.querySelector('#after').textContent.includes('All paid')")
    pg.screenshot(path=out / "3-all-paid.png", full_page=True); br.close()
srv.shutdown()
