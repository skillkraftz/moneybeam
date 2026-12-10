"""390 px pictures of /plan and /views from the demo's made-up data (nothing real). Run in the lab:
  hyperbeam lab run --why pictures --dir . --collect docs/img/audit -- uv run --with playwright python scripts/audit_shot.py docs/img/audit"""
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def main():
    from moneybeam import demo
    from moneybeam.web import serve
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/audit").resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["MONEYBEAM_TODAY"] = demo.TODAY
    full, _ = demo.build(tempfile.mkdtemp())
    srv = serve(full, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        for name, path, sel in (("plan", "/plan", ".row"), ("views", "/views", "#cfChart")):
            page = br.new_page(viewport={"width": 390, "height": 900})
            errs = []
            page.on("console", lambda m: m.type == "error" and errs.append(m.text))
            page.goto(base + path)
            page.wait_for_selector(sel)
            page.wait_for_timeout(500)
            page.screenshot(path=str(out / f"{name}-390.png"), full_page=True)
            print(name, "scrollWidth", page.evaluate("document.documentElement.scrollWidth"), "errors", errs)
            page.close()
        br.close()
    srv.shutdown()


main()
