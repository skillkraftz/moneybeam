"""Pictures of every surface of the page from the demo (made-up data), phone 390 px and desktop 1280 px, plus contact sheets,
and the `[shots]` block for hyperbeam's manifest. Run in the lab:
  hyperbeam lab run --dir . --why "surface shots" --collect docs/img/surfaces -- uv run --with playwright --with pillow python scripts/surface_shots.py docs/img/surfaces
`--toml` only prints the manifest block. Needs chromium (`uv run --with playwright python -m playwright install chromium`, once)."""
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

SC1 = "rent-up-no-streaming"
SC2 = "move-to-a-cheaper-place-and-keep-the-car-for-another-year-while-the-kids-finish-school"
CHART_TIP = "click:#tlSvg"
# (name, path, actions): every state of the calendar page and the Views page that Andy can see
SURFACES = [
    ("calendar", "/", []),
    ("calendar-dark", "/?theme=dark", []),
    ("calendar-next-month", "/?month=2026-07", []),
    ("calendar-past-month", "/?month=2026-05", []),
    ("day-past-with-actuals", "/?day=2026-06-05", []),
    ("day-future-low-balance", "/?day=2026-06-24", []),
    ("agenda-open", "/?agenda=1", []),
    ("group-business-a", "/?group=Business%20A", []),
    ("group-business-b", "/?group=Business%20B", []),
    ("scenario-open", f"/?scenario={SC1}&month=2026-07", []),
    ("scenario-long-name", f"/?scenario={SC2}&month=2026-09", []),
    ("scenario-delete-armed", f"/?scenario={SC1}&sheet=scn-delete", []),
    ("timeline-3-months", "/?zoom=3", []),
    ("timeline-5-years", "/?zoom=60", []),
    ("timeline-past-year", "/?zoom=-12", []),
    ("timeline-tooltip", "/", [CHART_TIP]),
    ("sheet-add-bill", "/?sheet=bill", []),
    ("sheet-add-deposit", "/?sheet=deposit", []),
    ("sheet-add-transfer", "/?sheet=transfer", []),
    ("sheet-add-on-past-day", "/?sheet=bill&day=2026-06-05", []),
    ("sheet-edit-entry", "/?sheet=entry&id=pay", []),
    ("sheet-edit-long-text", "/?sheet=entry&id=repair", []),
    ("sheet-delete-entry-confirm", "/?sheet=entry&id=repair&confirm=1", []),
    ("sheet-spent", "/?sheet=spent&day=2026-06-09", []),
    ("sheet-got", "/?sheet=got", []),
    ("sheet-edit-transaction", "/?sheet=tx&id=RENT%20JUNE", []),
    ("sheet-delete-transaction-confirm", "/?sheet=tx&id=RENT%20JUNE&confirm=1", []),
    ("sheet-import", "/?sheet=import", []),
    ("sheet-scenario-new", "/?sheet=scn-new", []),
    ("sheet-scenario-rename", f"/?scenario={SC1}&sheet=scn-rename", []),
    ("sheet-scenario-start-date", f"/?scenario={SC1}&sheet=scn-from", []),
    ("sheet-scenario-save-as", f"/?scenario={SC2}&sheet=scn-saveas", []),
    ("sheet-draft-may", "/?month=2026-05&sheet=draft", []),
    ("sheet-draft-june", "/?sheet=draft", []),
    ("empty", "/?demo=empty", []),
    ("empty-add-sheet", "/?demo=empty&sheet=bill", []),
    ("error-data-down", "/?demo=down", []),
    ("views", "/views", []),
    ("views-dark", "/views?theme=dark", []),
    ("views-6-months", "/views?months=6", []),
    ("views-24-months", "/views?months=24", []),
    ("views-group-business-a", "/views?group=Business%20A", []),
    ("views-scenario", f"/views?scenario={SC1}", []),
    ("views-tooltip", "/views", ["click:#cfChart rect.hit >> nth=5"]),
    ("views-draft-sheet", "/views?sheet=draft&month=2026-05", []),
    ("spend", "/spend", []),
    ("spend-dark", "/spend?theme=dark", []),
    ("spend-cut", "/spend?cut=stream,gas,yearly", []),
    ("spend-empty", "/spend?demo=empty", []),
    ("spend-error-data-down", "/spend?demo=down", []),
    ("rge", "/rge", []),
    ("rge-dark", "/rge?theme=dark", []),
    ("rge-empty", "/rge?demo=empty", []),
    ("rge-error-data-down", "/rge?demo=down", []),
    ("plan", "/plan", []),
    ("plan-dark", "/plan?theme=dark", []),
    ("views-empty", "/views?demo=empty", []),
    ("views-error-data-down", "/views?demo=down", []),
]
WAIT = "wait:700"
SIZES = {"phone": {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 1, "is_mobile": True, "has_touch": True},
         "desktop": {"viewport": {"width": 1280, "height": 900}}}


def toml_block():
    out = ['[shots]', 'demo = "uv run moneybeam demo --port $PORT"', 'demo_timeout = 60', '']
    for name, path, acts in SURFACES:
        out += ["[[shots.pages]]", f'name = "{name}"', f'path = "{path}"']
        out.append("actions = [" + ", ".join(json.dumps(a) for a in [WAIT] + acts) + "]")
        out.append("")
    return "\n".join(out)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def act(page, a):
    kind, _, arg = a.partition(":")
    page.wait_for_timeout(int(arg)) if kind == "wait" else page.click(arg, timeout=5000)
    page.wait_for_timeout(300)


def sheets(out, shots):
    from PIL import Image, ImageDraw
    for size, (tw, th, cols) in {"phone": (300, 760, 6), "desktop": (620, 420, 3)}.items():
        tiles = []
        for name, _, _ in SURFACES:
            im = Image.open(out / f"{name}-{size}.png").convert("RGB")
            im = im.resize((tw, round(im.height * tw / im.width)))
            tile = Image.new("RGB", (tw, min(im.height, th) + 22), "white")
            tile.paste(im.crop((0, 0, tw, th)), (0, 22))
            ImageDraw.Draw(tile).text((4, 5), name + ("" if im.height <= th else " (cut)"), fill="black")
            tiles.append(tile)
        per = cols * (4 if size == "phone" else 5)
        for n in range(0, len(tiles), per):
            chunk = tiles[n:n + per]
            rows = [chunk[i:i + cols] for i in range(0, len(chunk), cols)]
            sheet = Image.new("RGB", (cols * (tw + 8) + 8, sum(max(t.height for t in r) + 8 for r in rows) + 8), "#888")
            y = 8
            for r in rows:
                for i, t in enumerate(r):
                    sheet.paste(t, (8 + i * (tw + 8), y))
                y += max(t.height for t in r) + 8
            sheet.save(out / f"sheet-{size}-{n // per + 1}.png", optimize=True)


def main():
    if "--toml" in sys.argv:
        print(toml_block())
        return
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/img/surfaces").resolve()
    out.mkdir(parents=True, exist_ok=True)
    port = free_port()
    proc = subprocess.Popen(["uv", "run", "moneybeam", "demo", "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.3).close()
                break
            except OSError:
                time.sleep(0.2)
        from playwright.sync_api import sync_playwright
        problems = []
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            for size, kw in SIZES.items():
                ctx = br.new_context(**kw)
                for name, path, acts in SURFACES:
                    page = ctx.new_page()
                    errs = []
                    page.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:120]))
                    page.goto(f"http://127.0.0.1:{port}{path}", wait_until="load")
                    for a in [WAIT] + acts:
                        try:
                            act(page, a)
                        except Exception as e:
                            problems.append(f"{name} {size}: action {a}: {str(e).splitlines()[0][:100]}")
                    over = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    if over > 0:
                        problems.append(f"{name} {size}: scrolls sideways by {over}px")
                    page.screenshot(path=str(out / f"{name}-{size}.png"), full_page=not ("sheet=" in path and "scn-delete" not in path))  # a sheet is a layer over the screen: shoot the screen
                    problems += [f"{name} {size}: js error {e}" for e in errs]
                    page.close()
                ctx.close()
            br.close()
        sheets(out, None)
        (out / "problems.txt").write_text("\n".join(problems) + "\n")
        print("\n".join(problems) or "no problems found by the script")
    finally:
        os.killpg(proc.pid, 15)


if __name__ == "__main__":
    main()
