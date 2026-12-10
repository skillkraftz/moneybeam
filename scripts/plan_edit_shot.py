"""390 px pictures of the Plan page's inline edit (made-up data, temp file)."""
import sys, tempfile, threading, os
from pathlib import Path
os.environ["MONEYBEAM_TODAY"] = "2026-12-09"
from playwright.sync_api import sync_playwright
from moneybeam.store import Store
from moneybeam.web import serve

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
srv = serve(Store(Path(tempfile.mkdtemp()) / "money.json"), 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    br = pw.chromium.launch(); pg = br.new_page(viewport={"width": 390, "height": 760})
    pg.goto(f"http://127.0.0.1:{srv.server_address[1]}/plan"); pg.wait_for_selector(".row")
    pg.screenshot(path=out / "1-before-tap.png")
    pg.click("[data-edit=houseFund]"); pg.screenshot(path=out / "2-editing.png")
    pg.fill("input[data-field=houseFund]", "3500"); pg.press("input[data-field=houseFund]", "Enter")
    pg.wait_for_function("document.querySelector('#upd').textContent.includes('updated')")
    pg.click("[data-edit=checking]"); pg.fill("input[data-field=checking]", "400"); pg.press("input[data-field=checking]", "Enter")
    pg.wait_for_function("document.querySelector('#chk').textContent.includes('400')")
    pg.screenshot(path=out / "3-saved.png"); br.close()
srv.shutdown()
