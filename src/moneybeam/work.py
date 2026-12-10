"""Work income: how much of the money coming in is earned by working, month by month, against the 2027 checkpoints.
Pure functions over the money dict, no files, no clock.

Which deposits count: those in the category the user picked (`money["workIncome"]["category"]`, a category id), or, when
nothing is picked, the first category with id "work" or named Work, Work income, Income: work or Income (work), else the only
category whose name contains "work". SSDI and the break-even marker (name or note with
pretend, fake or break-even) never count. Transfers never count. Actual = real transactions (history); planned = plan
items in that category on days the account's real data does not cover yet."""
import re
from datetime import date

from . import history
from .model import add_months, month_range, occurrences, parse
from .spend import BREAK_EVEN

DEFAULT_NAMES = ("work", "work income", "income: work", "income (work)")
SSDI = re.compile(r"\bssdi\b|social\s+security\s+disability|\bssd\b", re.I)

# The checkpoints are a setting in the data file (settings.workCheckpoints: [{month, target, text}], oldest first): the
# target is flat up to the first one, then straight lines between them; none before January of the first one's year or
# after the last.
FIRST_MONTH, LAST_MONTH = "2026-12", "2027-12"  # the chart: December 2026, then all of 2027


def _key(y, m):
    return f"{y:04d}-{m:02d}"


def _idx(key):
    return int(key[:4]) * 12 + int(key[5:7])


def target(key, checkpoints):
    """The goal for a month (YYYY-MM): the first checkpoint's amount up to its month (from January of its year), then a
    straight line between the checkpoints. None outside that span, or with no checkpoints."""
    pts = [(_idx(c["month"]), float(c["target"])) for c in checkpoints or []]
    if not pts:
        return None
    k = _idx(key)
    if k < int(checkpoints[0]["month"][:4]) * 12 + 1 or k > pts[-1][0]:
        return None
    if k <= pts[0][0]:
        return pts[0][1]
    for (a, va), (b, vb) in zip(pts, pts[1:]):
        if a < k <= b:
            return round(va + (vb - va) * (k - a) / (b - a), 2)
    return None


def work_category(data):
    """The category id that holds work income, or None. The user's pick if it still exists, else the default rule
    (see the module note)."""
    cats = data.get("categories") or []
    pick = (data.get("workIncome") or {}).get("category")
    if pick and any(c["id"] == pick for c in cats):
        return pick
    for c in cats:
        if c["id"] == "work" or c["name"].strip().lower() in DEFAULT_NAMES:
            return c["id"]
    loose = [c for c in cats if "work" in c["name"].lower()]
    return loose[0]["id"] if len(loose) == 1 else None


def excluded(name="", note=""):
    """SSDI, or the break-even marker: never work income."""
    text = f"{name}\n{note}"
    return bool(SSDI.search(text) or BREAK_EVEN.search(text))


def monthly(data, today, keys):
    """{key: {"actual", "planned"}} for the months in `keys` (YYYY-MM), work income only."""
    out = {k: {"actual": 0.0, "planned": 0.0} for k in keys}
    cat = work_category(data)
    if cat is None or not keys:
        return out
    lo = month_range(int(keys[0][:4]), int(keys[0][5:]))[0]
    hi = month_range(int(keys[-1][:4]), int(keys[-1][5:]))[1]
    hist = history.build(data)
    pairs = hist["pairs"] if hist else {}
    cov = {a: parse(t) for a, t in (hist["cov"] if hist else {}).items()}
    asof = {a["id"]: parse(a["asOf"]) for a in data["accounts"]}
    for a in data.get("actuals") or []:
        k = a["date"][:7]
        if (a.get("category") != cat or a["amount"] <= 0 or k not in out or history.transfer_info(a, pairs)
                or excluded(a.get("description", ""), a.get("note", ""))):
            continue
        out[k]["actual"] += a["amount"]
    this = _key(today.year, today.month)
    for it in data["items"]:
        if it["kind"] != "deposit" or it.get("category") != cat or excluded(it.get("name", ""), it.get("note", "")):
            continue
        acc = it["account"]
        for d in occurrences(it, lo, hi):
            k = _key(d.year, d.month)
            if k not in out or k < this or d <= asof.get(acc, date.min) or (acc in cov and d <= cov[acc]):
                continue  # past months show only what happened; a covered day is already in the actuals
            out[k]["planned"] += it["amount"]
    return {k: {n: round(v, 2) for n, v in row.items()} for k, row in out.items()}


def work_income(data, today, checkpoints=()):
    """Everything the Work income section draws:
    "category": the id counted (None: none picked and no default found), "categories": [{"id","name"}] to pick from,
    "picked": the saved pick or None, "months": [{"month","target","actual","planned","kind"}] December 2026 to December 2027,
    "thisMonth": {"month","actual","planned","target"} (target None outside 2027),
    "pace": {"perYear","avg","months"}: the 3 full months before this one, averaged, times 12 (None when there is no category),
    "checkpoints": [{"month","target","text"}] (the setting, passed in)."""
    keys, d = [], date(2026, 12, 1)
    while _key(d.year, d.month) <= LAST_MONTH:
        keys.append(_key(d.year, d.month))
        d = add_months(d, 1)
    this = _key(today.year, today.month)
    last3 = []
    d = date(today.year, today.month, 1)
    for _ in range(3):
        d = add_months(d, -1)
        last3.insert(0, _key(d.year, d.month))
    sums = monthly(data, today, sorted(set(keys) | set(last3)))
    cat = work_category(data)
    months = [{"month": k, "target": target(k, checkpoints), "actual": sums[k]["actual"], "planned": sums[k]["planned"],
               "kind": "past" if k < this else "now" if k == this else "future"} for k in keys]
    row = sums.get(this) or monthly(data, today, [this])[this]
    avg = sum(sums[k]["actual"] for k in last3) / 3
    return {"today": today.isoformat(), "category": cat, "picked": (data.get("workIncome") or {}).get("category"),
            "categories": [{"id": c["id"], "name": c["name"]} for c in data["categories"]],
            "months": months,
            "thisMonth": {"month": this, "actual": row["actual"], "planned": row["planned"], "target": target(this, checkpoints)},
            "pace": {"perYear": round(avg * 12, 2) if cat else None, "avg": round(avg, 2), "months": last3},
            "checkpoints": [dict(c) for c in checkpoints]}
