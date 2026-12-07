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

# The 2027 checkpoints: $1,000 each month of Q1; then straight lines to $2,000 (June), $3,000 (September), $4,200 (December).
CHECKPOINTS = [("2027-03", 1000, "$1,000 a month, every month of Q1"), ("2027-06", 2000, "about $2,000 a month"),
               ("2027-09", 3000, "$3,000 a month, 3 months running"), ("2027-12", 4200, "about $4,200 a month ($50k a year)")]
FIRST_MONTH, LAST_MONTH = "2026-12", "2027-12"  # the chart: December 2026, then all of 2027


def _key(y, m):
    return f"{y:04d}-{m:02d}"


def target(key):
    """The goal for a month (YYYY-MM): $1,000 for January to March 2027, then a straight line between the checkpoints.
    None for a month outside 2027."""
    if not key.startswith("2027-"):
        return None
    m = int(key[5:])
    if m <= 3:
        return 1000.0
    pts = [(int(k[5:]), float(v)) for k, v, _ in CHECKPOINTS]
    for (a, va), (b, vb) in zip(pts, pts[1:]):
        if a < m <= b:
            return round(va + (vb - va) * (m - a) / (b - a), 2)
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
            if k < this or d <= asof.get(acc, date.min) or (acc in cov and d <= cov[acc]):
                continue  # past months show only what happened; a covered day is already in the actuals
            out[k]["planned"] += it["amount"]
    return {k: {n: round(v, 2) for n, v in row.items()} for k, row in out.items()}


def work_income(data, today):
    """Everything the Work income section draws:
    "category": the id counted (None: none picked and no default found), "categories": [{"id","name"}] to pick from,
    "picked": the saved pick or None, "months": [{"month","target","actual","planned","kind"}] December 2026 to December 2027,
    "thisMonth": {"month","actual","planned","target"} (target None outside 2027),
    "pace": {"perYear","avg","months"}: the 3 full months before this one, averaged, times 12 (None when there is no category),
    "checkpoints": [{"month","target","text"}]."""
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
    months = [{"month": k, "target": target(k), "actual": sums[k]["actual"], "planned": sums[k]["planned"],
               "kind": "past" if k < this else "now" if k == this else "future"} for k in keys]
    row = sums.get(this) or monthly(data, today, [this])[this]
    avg = sum(sums[k]["actual"] for k in last3) / 3
    return {"today": today.isoformat(), "category": cat, "picked": (data.get("workIncome") or {}).get("category"),
            "categories": [{"id": c["id"], "name": c["name"]} for c in data["categories"]],
            "months": months,
            "thisMonth": {"month": this, "actual": row["actual"], "planned": row["planned"], "target": target(this)},
            "pace": {"perYear": round(avg * 12, 2) if cat else None, "avg": round(avg, 2), "months": last3},
            "checkpoints": [{"month": k, "target": v, "text": t} for k, v, t in CHECKPOINTS]}
