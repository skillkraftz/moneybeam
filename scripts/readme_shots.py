"""The README pictures, from `moneybeam demo` (made-up data). Run in the lab:
  hyperbeam lab run --dir . --why "readme shots" --collect docs/img/readme -- uv run --with playwright python scripts/readme_shots.py docs/img/readme"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

PHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True}
DESKTOP = {"viewport": {"width": 1280, "height": 900}}
# (file, size, path, element to scroll to)
SHOTS = [("phone-calendar", PHONE, "/?day=2026-06-24", "mgrid"),
         ("desktop-calendar", DESKTOP, "/", None),
         ("views", DESKTOP, "/views", None),
         ("sheet-phone", PHONE, "/?sheet=entry&id=pay", None),
         ("scenario", DESKTOP, "/?scenario=rent-up-no-streaming&month=2026-07", None),
         ("groups", DESKTOP, "/?group=Business%20A", None),
         ("transactions", DESKTOP, "/?day=2026-06-05", "txPanel"),
         ("timeline", DESKTOP, "/?zoom=-12", "tlBox")]


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/readme").resolve()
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
            for name, kw, path, target in SHOTS:
                ctx = br.new_context(**kw)
                page = ctx.new_page()
                page.goto(f"http://127.0.0.1:{port}{path}", wait_until="load")
                page.wait_for_timeout(1000)
                if target:  # the part the README talks about, not the top of the page
                    page.evaluate(f"document.getElementById('{target}').closest('section').scrollIntoView()")
                    page.wait_for_timeout(300)
                page.screenshot(path=str(out / f"{name}.png"))
                ctx.close()
            br.close()
    finally:
        os.killpg(proc.pid, 15)


if __name__ == "__main__":
    main()
