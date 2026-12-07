"""Pictures of the import screen after importing a made-up day-first CSV, from the demo (made-up data), at 360/390/1280 px.
Run in the lab:
  hyperbeam lab run --dir . --why "import shots" --collect OUT -- uv run --with playwright python scripts/import_shot.py OUT [PREFIX]
Prints any size where the page or the sheet scrolls sideways (the checker: must print nothing). Files: PREFIX-390.png, PREFIX-1280.png (and 360 checked)."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

CSV = "date,amount,description\n13/06/2026,-61.37,Hardware store\n03/06/2026,-8.11,Bakery\n05/06/2026,0,Nothing\n"
SIZES = {360: {"is_mobile": True, "has_touch": True}, 390: {"is_mobile": True, "has_touch": True}, 1280: {}}


def main():
    out = Path(sys.argv[1]).resolve()
    prefix = sys.argv[2] if len(sys.argv) > 2 else "import"
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(["uv", "run", "moneybeam", "demo", "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    csv = Path(tempfile.mkdtemp()) / "statement.csv"
    csv.write_text(CSV)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.3).close()
                break
            except OSError:
                time.sleep(0.2)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for w, kw in SIZES.items():
                page = br.new_context(viewport={"width": w, "height": 844 if w < 800 else 900}, **kw).new_page()
                page.goto(f"http://127.0.0.1:{port}/?sheet=import", wait_until="load")
                page.wait_for_timeout(900)
                page.set_input_files("#impFile", str(csv))
                page.select_option("#impAcc", index=0)
                page.click("#impGo")
                page.wait_for_selector("#impOut:not([hidden])")
                page.wait_for_timeout(700)
                over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                sheet = page.evaluate("(() => { const f = document.querySelector('#impSheet'); return f.scrollWidth - f.clientWidth; })()")
                if over > 0 or sheet > 0:
                    print(f"{w}px: page scrolls sideways by {over}px, sheet by {sheet}px")
                if w != 360:
                    page.screenshot(path=str(out / f"{prefix}-{w}.png"))
                # undo, so the next size imports the same rows again (the demo keeps its data between pages)
                page.evaluate("fetch('/api/state').then(r => r.json()).then(s => fetch('/api/imports/' + s.data.imports[s.data.imports.length - 1].id, { method: 'DELETE' }))")
                page.wait_for_timeout(500)
            br.close()
    finally:
        os.killpg(proc.pid, 15)


if __name__ == "__main__":
    main()
