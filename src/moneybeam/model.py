"""The money rules: repeats, projection, keep-on-hand, goals. Pure functions, no files, no clock."""
import calendar
from collections import defaultdict
from datetime import date, timedelta

# repeat key -> (label, how often it lands per month on average)
REPEATS = {
    "once": ("Once", 0),
    "weekly": ("Every week", 52 / 12),
    "biweekly": ("Every 2 weeks", 26 / 12),
    "monthly": ("Monthly", 1),
    "quarterly": ("Every 3 months", 1 / 3),
    "semiannual": ("Every 6 months", 1 / 6),
    "yearly": ("Yearly", 1 / 12),
}
MONTH_STEP = {"monthly": 1, "quarterly": 3, "semiannual": 6, "yearly": 12}
DAY_STEP = {"weekly": 7, "biweekly": 14}


def parse(s):
    return date.fromisoformat(s)


def add_months(start, n):
    """start plus n months, keeping start's day of month but never past the month's last day."""
    m = start.month - 1 + n
    y, m = start.year + m // 12, m % 12 + 1
    return date(y, m, min(start.day, calendar.monthrange(y, m)[1]))


def occurrences(item, lo, hi):
    """Dates in [lo, hi] (inclusive) when the item lands, honouring its end date."""
    start = parse(item["start"])
    end = parse(item["end"]) if item.get("end") else None
    last = min(hi, end) if end else hi
    rep = item.get("repeat", "once")
    out = []
    if rep == "once":
        if lo <= start <= last:
            out.append(start)
    elif rep in DAY_STEP:
        step = DAY_STEP[rep]
        d = start
        if d < lo:
            d += timedelta(days=((lo - d).days + step - 1) // step * step)
        while d <= last:
            out.append(d)
            d += timedelta(days=step)
    elif rep in MONTH_STEP:
        n = max(0, ((lo.year - start.year) * 12 + lo.month - start.month) // MONTH_STEP[rep] * MONTH_STEP[rep])
        while True:
            d = add_months(start, n)
            if d > last:
                break
            if d >= lo:
                out.append(d)
            n += MONTH_STEP[rep]
    return out


def signed(item):
    return item["amount"] if item["kind"] == "deposit" else -item["amount"]


def account_kinds(accounts):
    return {a["id"]: a.get("kind", "cash") for a in accounts}


def is_cash(item, kinds):
    return kinds.get(item.get("account"), "cash") == "cash"


def events(items, lo, hi):
    """{date: [(item, signed amount)]} for all items in [lo, hi]."""
    ev = defaultdict(list)
    for it in items:
        for d in occurrences(it, lo, hi):
            ev[d].append((it, signed(it)))
    return ev


def projection(accounts, items, today, days=365):
    """Cash balance at the end of each day, today .. today+days.
    Each cash account starts from its balance on its 'asOf' day; later items move it. Items with no
    (or an unknown) account move the cash from the oldest cash 'asOf'. SNAP is left out.
    Returns {"before": cash at the end of yesterday, "days": {iso: balance}, "lowest": {...}, "keep": number}."""
    cash = [a for a in accounts if a.get("kind", "cash") == "cash"]
    ids = {a["id"] for a in cash}
    snap_ids = {a["id"] for a in accounts if a.get("kind") == "snap"}
    hi = today + timedelta(days=days)
    asof = {a["id"]: parse(a["asOf"]) for a in cash}
    oldest = min(asof.values(), default=today)
    lo = min([oldest, today] + list(asof.values()))
    ev = events(items, lo, hi)
    delta = defaultdict(float)  # day -> change that counts after the starting balances
    base = 0.0
    for a in cash:
        base += a["balance"]
    for d, lst in ev.items():
        for it, amt in lst:
            acc = it.get("account")
            if acc in snap_ids:
                continue
            start = asof[acc] if acc in ids else oldest
            if d > start:
                delta[d] += amt
    # balance at end of day d = base + all deltas up to d; accounts whose asOf is later than d
    # simply contribute their balance as-is, which `base` already holds.
    running = base
    d = lo
    before = None
    out = {}
    while d <= hi:
        if d == today:
            before = running
        running += delta.get(d, 0.0)
        if d >= today:
            out[d.isoformat()] = round(running, 2)
        d += timedelta(days=1)
    low_day = min(out, key=lambda k: (out[k], k))
    lowest = {"date": low_day, "balance": out[low_day]}
    keep = max(0.0, round(before - lowest["balance"], 2))
    return {"before": round(before, 2), "days": out, "lowest": lowest, "keep": keep}


def month_range(year, month):
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def month_summary(items, accounts, year, month):
    """Cash money in / out / left for the month, and the month's bills by category (all accounts)."""
    kinds = account_kinds(accounts)
    lo, hi = month_range(year, month)
    inn = out = 0.0
    cats = defaultdict(float)
    for d, lst in events(items, lo, hi).items():
        for it, amt in lst:
            if it["kind"] == "bill":
                cats[it.get("category", "")] += it["amount"]
            if is_cash(it, kinds):
                if amt > 0:
                    inn += amt
                else:
                    out -= amt
    where = sorted(({"category": c, "total": round(t, 2)} for c, t in cats.items()), key=lambda r: -r["total"])
    return {"in": round(inn, 2), "out": round(out, 2), "left": round(inn - out, 2), "where": where}


def goal_progress(items, goals, today):
    """Income-goal targets and what counted deposits brought in today / this week (Mon-Sun) / this month."""
    monthly = float(goals.get("monthly") or 0)
    counted = [i for i in items if i["kind"] == "deposit" and i.get("goal")]
    week_lo = today - timedelta(days=today.weekday())
    month_lo, month_hi = month_range(today.year, today.month)

    def total(lo, hi):
        return round(sum(a for lst in events(counted, lo, hi).values() for _, a in lst), 2)

    return {
        "monthly": {"target": round(monthly, 2), "got": total(month_lo, month_hi)},
        "weekly": {"target": round(monthly * 12 / 52, 2), "got": total(week_lo, week_lo + timedelta(days=6))},
        "daily": {"target": round(monthly * 12 / 365, 2), "got": total(today, today)},
    }


def repeating(items, accounts, today):
    """Each repeating entry with its next date and monthly average; plus the average month in/out (cash)."""
    kinds = account_kinds(accounts)
    rows = []
    avg_in = avg_out = 0.0
    for it in items:
        rep = it.get("repeat", "once")
        if rep == "once":
            continue
        nxt = occurrences(it, today, today + timedelta(days=800))
        per_month = round(it["amount"] * REPEATS[rep][1], 2)
        rows.append({"id": it["id"], "name": it["name"], "kind": it["kind"], "amount": it["amount"],
                     "repeat": rep, "next": nxt[0].isoformat() if nxt else None, "perMonth": per_month,
                     "category": it.get("category", "")})
        if is_cash(it, kinds) and nxt:  # an ended entry no longer counts
            if it["kind"] == "deposit":
                avg_in += per_month
            else:
                avg_out += per_month
    rows.sort(key=lambda r: (r["next"] is None, r["next"] or "", r["name"]))
    return {"rows": rows, "in": round(avg_in, 2), "out": round(avg_out, 2), "left": round(avg_in - avg_out, 2)}


def compute(data, today, year, month):
    """Everything the page needs for one month on screen (the grid reaches into the neighbouring months)."""
    items, accounts = data["items"], data["accounts"]
    first, last = month_range(year, month)
    grid_lo = first - timedelta(days=(first.weekday() + 1) % 7)  # weeks start on Sunday
    grid_hi = last + timedelta(days=(5 - last.weekday()) % 7)
    days = {}
    for d, lst in events(items, grid_lo, grid_hi).items():
        days[d.isoformat()] = [{"id": it["id"], "amount": amt} for it, amt in lst]
    proj = projection(accounts, items, today)
    cash_total = round(sum(a["balance"] for a in accounts if a.get("kind", "cash") == "cash"), 2)
    snap_total = round(sum(a["balance"] for a in accounts if a.get("kind") == "snap"), 2)
    return {
        "today": today.isoformat(), "gridStart": grid_lo.isoformat(), "gridEnd": grid_hi.isoformat(),
        "days": days, "balances": proj["days"], "lowest": proj["lowest"], "keep": proj["keep"],
        "month": month_summary(items, accounts, year, month),
        "goalsProgress": goal_progress(items, data["goals"], today),
        "repeating": repeating(items, accounts, today),
        "cash": cash_total, "snap": snap_total,
    }
