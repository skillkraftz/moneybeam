"""Before/after pictures for the calmer-calendar fix, from the demo (made-up data). Run in the lab:
  hyperbeam lab run --dir . --why "calm shots" --collect OUT -- uv run --with playwright python scripts/calm_shots.py OUT TAG
Writes OUT/TAG-<surface>-<phone|desktop>.png (TAG is "before" or "after")."""
import socket
import subprocess
import sys
import time
from pathlib import Path

SHOTS = [("calendar", "/"), ("calendar-options", "/?options=1"), ("draft", "/?month=2026-05&sheet=draft"), ("views", "/views")]
SIZES = {"phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True}, "desktop": {"viewport": {"width": 1280, "height": 900}}}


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
                for name, path in SHOTS:
                    if name == "calendar-options" and (tag == "before" or size == "desktop"):
                        continue
                    page = ctx.new_page()
                    page.goto(f"http://127.0.0.1:{port}{path}", wait_until="load")
                    page.wait_for_timeout(900)
                    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    if over > 0:
                        print(f"{name} {size}: scrolls sideways by {over}px")
                    page.screenshot(path=str(out / f"{tag}-{name}-{size}.png"), full_page=name in ("calendar", "views") and size == "phone")
                    if name == "draft" and size == "phone" and tag == "after":  # tap the first row of "keeps coming" to open it
                        page.locator(".mbd-row[data-status=recurring] .mbd-l1").first.click()
                        page.wait_for_timeout(200)
                        page.screenshot(path=str(out / f"{tag}-draft-expanded-{size}.png"))
                    page.close()
                ctx.close()
            br.close()
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
