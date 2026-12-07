"""Pictures of the "Where the money goes" page from the demo (made-up data). Run in the lab:
  hyperbeam lab run --dir . --why "spend shots" --collect OUT -- uv run --with playwright python scripts/spend_shot.py OUT
Prints any picture that scrolls sideways at 360, 390 or 1280 px (should print none)."""
import socket
import subprocess
import sys
import time
from pathlib import Path

SHOTS = [("spend", "/spend"), ("spend-cut", "/spend?cut=stream,gas,yearly"), ("spend-cut-category", "/spend?cut=stream,yearly"),
         ("spend-dark", "/spend?cut=stream,gas&theme=dark"), ("spend-empty", "/spend?demo=empty")]
SIZES = {"360": (360, 800), "390": (390, 844), "1280": (1280, 900)}


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/spend").resolve()
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(["uv", "run", "moneybeam", "demo", "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.3).close()
                break
            except OSError:
                time.sleep(0.2)
        from playwright.sync_api import sync_playwright
        wide = []
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for size, (w, h) in SIZES.items():
                page = br.new_page(viewport={"width": w, "height": h}, is_mobile=w < 700, has_touch=w < 700)
                for name, path in SHOTS:
                    page.goto(f"http://127.0.0.1:{port}{path}")
                    page.wait_for_timeout(900)
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
                        wide.append(f"{name} at {size}")
                    page.screenshot(path=str(out / f"{name}-{size}.png"), full_page=True)
            br.close()
        print("sideways scroll:", wide or "none")
    finally:
        proc.terminate()


main()
