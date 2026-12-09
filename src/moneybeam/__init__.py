import subprocess
from pathlib import Path

try:
    from importlib.metadata import version as _v
    __version__ = _v("moneybeam")
except Exception:
    __version__ = "0.1.0"

try:  # from a git checkout, add the commit this code was loaded at: a running service that is behind shows a different one
    _sha = subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True, timeout=3).stdout.strip()
    if _sha:
        __version__ += "+" + _sha
except Exception:
    pass
