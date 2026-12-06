"""Before/after pictures for the last phone rough edges, from the demo (made-up data). Run in the lab:
  hyperbeam lab run --dir . --why "edge shots" --collect OUT -- uv run --with playwright python scripts/edge_shots.py OUT TAG
Writes OUT/TAG-<panel>-<phone|desktop>.png (TAG is "before" or "after")."""
import socket
import subprocess
import sys
import time
from pathlib import Path

PANELS = [("accounts", "/", "section[aria-label=Accounts]"), ("repeats", "/", "section[aria-label='All repeating entries']"), ("past-month", "/?month=2026-05", "#actStrip"), ("long-name", "/", "section[aria-label=Accounts]")]
SIZES = {"phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True}, "desktop": {"viewport": {"width": 1280, "height": 900}}}
LONG = "Joint household checking account at the credit union on Main Street (bills)"  # 70+ characters


def main():
    out = Path(sys.argv[1]).resolve()
    tag = sys.argv[2]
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
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for size, kw in SIZES.items():
                ctx = br.new_context(**kw)
                for name, path, sel in PANELS:
                    page = ctx.new_page()
                    page.goto(f"http://127.0.0.1:{port}{path}", wait_until="load")
                    page.wait_for_timeout(900)
                    if name == "long-name":
                        n = page.locator("textarea.accName").first
                        n.fill(LONG); n.evaluate("e => e.dispatchEvent(new Event('input'))")
                        page.wait_for_timeout(200)
                    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    wrap = page.evaluate("[...document.querySelectorAll('.tablewrap')].filter(w => w.scrollWidth > w.clientWidth + 1).map(w => w.querySelector('table').id)")
                    print(f"{name} {size}: page overflow {over}px, sideways tables {wrap}")
                    page.locator(sel).first.screenshot(path=str(out / f"{tag}-{name}-{size}.png"))
                    page.close()
                ctx.close()
            br.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
