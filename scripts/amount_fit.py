"""Do the phone day-cell amounts fit inside their cells? Uses `moneybeam demo` (made-up data). Run in the lab:
  hyperbeam lab run --dir . --collect docs/img/amounts -- uv run --with playwright python scripts/amount_fit.py docs/img/amounts PREFIX
Shoots the calendar grid at 390 and 360 px (PREFIX-390.png, PREFIX-360.png) and prints every amount wider than its cell.
Also forces the long cases (-12.5k, +99.9k, -1.8k, -1.25M) into three cells and checks those."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

JS = """() => [...document.querySelectorAll('.mgrid .mcell .net')].map(n => {
  const c = n.closest('.mcell'), r = n.getBoundingClientRect(), cr = c.getBoundingClientRect();
  const fs = parseFloat(getComputedStyle(n).fontSize);
  return {t: n.textContent, over: Math.max(0, (cr.left + 1 - r.left), (r.right - (cr.right - 1))), w: r.width, cw: cr.width, fs, sw: n.scrollWidth};
})"""
FORCE = """() => { const cells = [...document.querySelectorAll('.mgrid .mcell .net')].slice(0, 4);
  [-12500, 99900, -1800, -1250000].forEach((v, i) => { if (cells[i]) cells[i].textContent = window.moneybeamDayGrid.cellAmount(v); }); }"""


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/amounts").resolve()
    pre = sys.argv[2] if len(sys.argv) > 2 else "after"
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen(["uv", "run", "moneybeam", "demo", "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    bad = 0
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
            for width in (390, 360):
                ctx = br.new_context(viewport={"width": width, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
                page = ctx.new_page()
                page.goto(f"http://127.0.0.1:{port}/?day=2026-06-24", wait_until="load")
                page.wait_for_timeout(1000)
                page.evaluate("document.getElementById('mgrid').closest('section').scrollIntoView()")
                page.screenshot(path=str(out / f"{pre}-{width}.png"))
                page.evaluate(FORCE)
                page.screenshot(path=str(out / f"{pre}-{width}-long.png"))
                for r in page.evaluate(JS):
                    flag = r["over"] > 0.01 or r["fs"] < 12
                    bad += flag
                    if flag or r["t"] in ("−1.8k", "−13k", "+100k", "+99.9k"):
                        print(f"{width}px {'BAD' if flag else 'ok '} {r['t']!r} text {r['w']:.1f}px in cell {r['cw']:.1f}px, over {r['over']:.1f}, font {r['fs']}px")
                ctx.close()
            br.close()
    finally:
        os.killpg(proc.pid, 15)
    print("clipped:", bad)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
