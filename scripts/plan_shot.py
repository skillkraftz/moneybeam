"""390 px pictures of the Plan page from a made-up file. Lab: hyperbeam lab run --why shots --dir . --collect docs/img/plan -- uv run --with playwright python scripts/plan_shot.py docs/img/plan"""
import os
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from moneybeam.store import Store
from moneybeam.web import serve

out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/plan")
out.mkdir(parents=True, exist_ok=True)
os.environ["MONEYBEAM_TODAY"] = "2026-12-09"
store = Store(Path(tempfile.mkdtemp()) / "money.json")
srv = serve(store, 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}/plan"
with sync_playwright() as pw:
    br = pw.chromium.launch()
    for name, q in (("plan", ""), ("plan-dark", "?theme=dark")):
        pg = br.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        pg.goto(base + q)
        pg.wait_for_selector(".row")
        pg.screenshot(path=str(out / f"{name}-390.png"), full_page=True)
    pg = br.new_page(viewport={"width": 390, "height": 844})
    pg.goto(base)
    pg.wait_for_selector(".row")
    store.plan_upsert({"name": "Tires", "amount": 300, "due": "2026-12-28"})
    pg.reload(); pg.wait_for_selector(".row")
    pg.screenshot(path=str(out / "plan-red-390.png"), full_page=True)
    br.close()
srv.shutdown()
