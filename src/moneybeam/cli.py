"""moneybeam: Money calendar: when money lands, when bills drop, what to keep on hand"""
import argparse, subprocess, sys
from pathlib import Path

from . import __version__

REPO = Path(__file__).resolve().parents[2]


def install():
    return subprocess.call(["uv", "tool", "install", "--editable", str(REPO), "--force"])


def update():
    rc = subprocess.call(["git", "-C", str(REPO), "pull", "--ff-only"])
    return rc or install()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="moneybeam", description=__doc__)
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("version", help="print the version")
    sub.add_parser("update", help="pull the latest and reinstall")
    sub.add_parser("install", help="install the command")
    sub.add_parser("help", help="this list")
    a = ap.parse_args(argv)
    if a.cmd == "version":
        print(__version__)
    elif a.cmd == "update":
        return update()
    elif a.cmd == "install":
        return install()
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
