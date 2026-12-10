"""moneybeam: Money calendar: when money lands, when bills drop, what to keep on hand"""
import argparse, json, re, subprocess, sys
from pathlib import Path

from . import __version__
from .net import PORT, TAILNET_PORT, tailnet_url

REPO = Path(__file__).resolve().parents[2]
UNIT = Path("~/.config/systemd/user/moneybeam.service").expanduser()
UNIT_TEXT = """[Unit]
Description=moneybeam: the money calendar (web page on 127.0.0.1:{port})

[Service]
ExecStart={exe} run
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
"""
OPERATOR_CMD = "sudo tailscale set --operator=$USER"


def sysctl(*args):
    return subprocess.call(["systemctl", "--user", *args])


def install_command():
    return subprocess.call(["uv", "tool", "install", "--editable", str(REPO), "--force"])


def install():
    rc = install_command()
    return rc or setup_service()


def setup_service():
    exe = Path("~/.local/bin/moneybeam").expanduser()
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    UNIT.write_text(UNIT_TEXT.format(exe=exe, port=PORT))
    sysctl("daemon-reload")
    rc = sysctl("enable", "moneybeam.service")
    # always restart: `enable --now` leaves an already running service on the old code
    return sysctl("restart", "moneybeam.service") or rc


def remove():
    sysctl("disable", "--now", "moneybeam.service")
    UNIT.unlink(missing_ok=True)
    return sysctl("daemon-reload")


def update():
    rc = subprocess.call(["git", "-C", str(REPO), "pull", "--ff-only"])
    return rc or install()


def run_both(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        return p.returncode, p.stdout + p.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return 127, f"{cmd[0]}: {e!r}"


def served_port(call):
    """The HTTPS port `tailscale serve status` shows for moneybeam's page, or None when it cannot tell."""
    rc, out = call(["tailscale", "serve", "status"])
    if rc != 0:
        return None
    port = None
    for line in out.splitlines():
        m = re.match(r"\s*https://\S+?(?::(\d+))?(?:\s|$)", line)
        if m:
            port = int(m.group(1) or 443)
        elif port and f"127.0.0.1:{PORT}" in line:
            return port
    return None


def host_setting(data_path):
    """settings.tailnetHost of the data file, read-only (never written, never fails): None when not set."""
    try:
        h = (json.loads(Path(data_path).expanduser().read_text()).get("settings") or {}).get("tailnetHost")
        return h.strip().lower() or None if isinstance(h, str) else None
    except (OSError, ValueError, AttributeError):
        return None


def ui_command(a, call=None):
    """Where the page is; --tailscale / --off publish/unpublish it on the tailnet (HTTPS port in net.py, never Funnel)."""
    call = call or run_both
    from .store import DEFAULT_PATH
    url = tailnet_url(host_setting(getattr(a, "data", None) or DEFAULT_PATH))
    if not (a.tailscale or a.off):
        print(f"laptop: http://127.0.0.1:{PORT}\nphone (after `moneybeam ui --tailscale`): "
              f"{url or 'set settings.tailnetHost in the data file first'}")
        live = served_port(call)
        if live and live != TAILNET_PORT:
            print(f"note: tailscale serves it on port {live}, but moneybeam expects {TAILNET_PORT}; the two differ. "
                  f"Run `moneybeam ui --tailscale` to publish on {TAILNET_PORT}.")
        return 0
    cmd = ["tailscale", "serve", f"--https={TAILNET_PORT}", "off"] if a.off else \
          ["tailscale", "serve", "--bg", f"--https={TAILNET_PORT}", f"http://127.0.0.1:{PORT}"]
    rc, out = call(cmd)
    if rc == 0:
        print("tailscale serve is off" if a.off else f"on the tailnet (not the internet): {url or 'port ' + str(TAILNET_PORT)}")
        return 0
    text = out.lower()
    if "access denied" in text or "operator" in text or "permission" in text:
        print(f"tailscale will not let this user change its settings. Run this once, then try again:\n  {OPERATOR_CMD}",
              file=sys.stderr)
    else:
        print(f"tailscale failed ({rc}): {out.strip() or 'no output'}", file=sys.stderr)
    return 1


def run(data_path, port):
    from .store import Store
    from .web import serve
    srv = serve(Store(data_path), port)
    print(f"moneybeam on http://127.0.0.1:{port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def do_import(a):
    from .store import Conflict, Store
    try:
        counts = Store(a.data).import_file(a.file, replace=a.replace)
    except Conflict as e:
        print(f"not imported: {e}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as e:
        print(f"not imported: {e}", file=sys.stderr)
        return 1
    print("imported: " + ", ".join(f"{n} {k}" for k, n in counts.items()))
    return 0


def do_import_actuals(a):
    import json
    from .store import Invalid, Store
    try:
        text = Path(a.file).expanduser().read_text(encoding="utf-8-sig")
        st = Store(a.data)
        kw = {"account": a.account, "file": Path(a.file).name, "dry_run": a.dry_run}
        if a.file.lower().endswith(".csv"):
            res = st.import_csv(text, date_order=a.date_order, **kw)
        else:
            payload = json.loads(text)
            if a.date_order and isinstance(payload, dict):
                payload["dateOrder"] = a.date_order
            res = st.import_actuals(payload, **kw)
    except (OSError, ValueError, Invalid) as e:  # Invalid is a ValueError
        print(f"not imported: {e}", file=sys.stderr)
        return 1
    print(("dry run, nothing saved: would add" if a.dry_run else "added") + f" {res['added']} of {res['total']} transactions "
          f"to {res['account']}; skipped {res['skipped']} as duplicates"
          + (f"; skipped {res['zeroSkipped']} zero-amount rows" if res["zeroSkipped"] else ""))
    for w in res.get("warnings", []):
        print(f"warning: {w}", file=sys.stderr)
    for u in res["unknownCategories"]:
        print(f"unknown category left empty: {u['name']} ({u['rows']} rows)")
    if res["batch"]:
        print(f"import batch: {res['batch']} (undo with the Undo button on the page)")
    return 0


def do_rge_import(a):
    from . import rge
    from .store import Store
    try:
        bills, bad = rge.read_folder(a.dir)
    except (OSError, ValueError, RuntimeError) as e:
        print(f"not imported: {e}", file=sys.stderr)
        return 1
    if not bills:
        print("not imported: no bills found in that folder" + "".join(f"\n  {u['file']}: {u['why']}" for u in bad), file=sys.stderr)
        return 1
    rows = rge.annotate(bills)
    Store(a.data).rge_import(bills, bad)
    print(f"{len(bills)} bills read and saved")
    print(f"{'month':8}{'kWh':>7}{'therms':>8}{'electric':>10}{'gas':>9}{'total':>9}{'past due':>10}{'paid':>8}{'credits':>9}{'adj':>8}")
    f = lambda v, w, d=2: f"{v:>{w}.{d}f}" if v is not None else f"{'?':>{w}}"
    for r in rows:
        print(f"{r['month']:8}{f(r['kwh'], 7, 0)}{f(r['therms'], 8, 1)}{f(r['electric'], 10)}{f(r['gas'], 9)}{f(r['total'], 9)}"
              f"{f(r['pastDue'], 10)}{f(r['payments'], 8)}{f(r['credits'], 9)}{f(r['adjustments'], 8)}"
              + ("   odd: " + ", ".join(r["anomaly"]) if r["anomaly"] else ""))
    for r in rows:
        for t in r["flags"]:
            print(f"cannot read: {r['file']}: {t}")
        for t in r["notes"]:
            print(f"note: {r['file']}: {t}")
    for u in bad:
        print(f"cannot read: {u['file']}: {u['why']}")
    return 0


def main(argv=None):
    from .store import DEFAULT_PATH
    ap = argparse.ArgumentParser(prog="moneybeam", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("version", help="print the version")
    sub.add_parser("update", help="pull the latest, reinstall, restart the service")
    sub.add_parser("install", help="install the command and the systemd user service")
    sub.add_parser("remove", help="stop and remove the systemd user service")
    sub.add_parser("help", help="this list")
    r = sub.add_parser("run", help="run the web page (what the service runs)")
    r.add_argument("--port", type=int, default=PORT)
    r.add_argument("--data", default=DEFAULT_PATH, help="the data file")
    d = sub.add_parser("demo", help="the page with made-up data (for pictures); touches no real file")
    d.add_argument("--port", type=int, required=True)
    u = sub.add_parser("ui", help="where the web page is; --tailscale makes it reachable from the phone")
    u.add_argument("--tailscale", action="store_true", help=f"publish on the tailnet over HTTPS (port {TAILNET_PORT})")
    u.add_argument("--off", action="store_true", help="stop publishing on the tailnet")
    u.add_argument("--data", default=DEFAULT_PATH, help="the data file (its settings.tailnetHost is the phone address)")
    i = sub.add_parser("import", help="load a seed JSON file (categories, accounts, items, goals)")
    i.add_argument("file")
    i.add_argument("--replace", action="store_true", help="overwrite existing data")
    i.add_argument("--data", default=DEFAULT_PATH, help="the data file")
    ia = sub.add_parser("import-actuals", help="import real transactions from a statement (JSON or CSV)")
    ia.add_argument("file")
    ia.add_argument("--account", help="account id or name (needed for CSV; overrides the JSON file's account)")
    ia.add_argument("--date-order", choices=["MDY", "DMY"], type=str.upper,
                    help="how 1/2/24 is read: MDY (month first, the default) or DMY (day first); YYYY-MM-DD always works")
    ia.add_argument("--dry-run", action="store_true", help="print what would happen, save nothing")
    ia.add_argument("--data", default=DEFAULT_PATH, help="the data file")
    rg = sub.add_parser("rge", help="RG&E bills: usage and cost per month")
    rgs = rg.add_subparsers(dest="rge_cmd")
    ri = rgs.add_parser("import", help="read the bill PDFs (or .txt) in a folder into the data file (needs pdftotext)")
    ri.add_argument("dir")
    ri.add_argument("--data", default=DEFAULT_PATH, help="the data file")
    a = ap.parse_args(argv)
    if a.cmd == "version":
        print(__version__)
    elif a.cmd == "update":
        return update()
    elif a.cmd == "install":
        return install()
    elif a.cmd == "remove":
        return remove()
    elif a.cmd == "run":
        return run(a.data, a.port)
    elif a.cmd == "demo":
        from .demo import serve_demo
        return serve_demo(a.port)
    elif a.cmd == "ui":
        return ui_command(a)
    elif a.cmd == "import":
        return do_import(a)
    elif a.cmd == "rge" and a.rge_cmd == "import":
        return do_rge_import(a)
    elif a.cmd == "import-actuals":
        return do_import_actuals(a)
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
