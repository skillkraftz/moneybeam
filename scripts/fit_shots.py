"""Before/after pictures for the phone-fit fix, from the demo (made-up data). Run in the lab:
  hyperbeam lab run --dir . --why "fit shots" --collect OUT -- uv run --with playwright python scripts/fit_shots.py OUT
Prints any surface that scrolls sideways at 390 px."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

SC2 = "move-to-a-cheaper-place-and-keep-the-car-for-another-year-while-the-kids-finish-school"
SHOTS = [
    ("calendar-scenario", f"/?scenario={SC2}&month=2026-09", None),
    ("calendar-error", "/?demo=down", None),
    ("calendar-empty", "/?demo=empty", None),
    ("calendar-empty-add", "/?demo=empty&sheet=bill", None),
    ("calendar-before-plan", "/?month=2024-01", None),
    ("sheet-edit-entry", "/?sheet=entry&id=repair", None),
    ("scenario-delete-armed", f"/?scenario={SC2}&sheet=scn-delete", None),
    ("accounts-table", "/", "#accTable"),
    ("views", "/views", None),
    ("views-scenario", f"/views?scenario={SC2}", None),
    ("views-error", "/views?demo=down", None),
    ("views-empty", "/views?demo=empty", None),
]
SIZES = {"phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True}, "desktop": {"viewport": {"width": 1280, "height": 900}}}


def main():
    out = Path(sys.argv[1]).resolve()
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
                if len(sys.argv) > 2 and size != sys.argv[2]:  # optional: only phone or only desktop (a lab collect has a size cap)
                    continue
                ctx = br.new_context(**kw)
                for name, path, sel in SHOTS:
                    page = ctx.new_page()
                    page.goto(f"http://127.0.0.1:{port}{path}", wait_until="load")
                    page.wait_for_timeout(900)
                    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    if over > 0:
                        print(f"{name} {size}: scrolls sideways by {over}px")
                        print("   wide:", page.evaluate("[...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > 391 && !e.closest('.tablewrap')).slice(0, 6).map(e => e.tagName + '#' + e.id + '.' + e.className + ' ' + Math.round(e.getBoundingClientRect().right))"))
                    f = str(out / f"{name}-{size}.png")
                    if sel:
                        page.locator(sel).screenshot(path=f)
                    else:
                        page.screenshot(path=f, full_page="sheet=" not in path or "scn-delete" in path)
                    page.close()
                ctx.close()
            br.close()
    finally:
        os.killpg(proc.pid, 15)


if __name__ == "__main__":
    main()
