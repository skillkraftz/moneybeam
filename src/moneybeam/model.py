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


def projection(accounts, items, today, days=366):
    """Cash balance at the end of each day, today .. today+days (at least).
    Each cash account starts from its balance on its 'asOf' day; items after that day move it. Items with
    no (or an unknown) account move the first cash account. SNAP is left out.
    "keep" is the smallest cushion so cash never goes below $0: today's end-of-day cash minus the lowest
    end-of-day cash from today on (0 if cash never falls below today's).
    Returns {"today": cash at the end of today, "days": {iso: balance}, "lowest": {date, balance}, "keep"},
    or lowest/keep None when there is no cash account."""
    cash = [a for a in accounts if a.get("kind", "cash") == "cash"]
    if not cash:
        return {"today": 0.0, "days": {}, "lowest": None, "keep": None}
    kinds = {a["id"]: a.get("kind", "cash") for a in accounts}
    asof = {a["id"]: parse(a["asOf"]) for a in cash}
    first = min(asof.values())
    hi = today + timedelta(days=days)
    delta = defaultdict(float)
    for d, lst in events(items, first + timedelta(days=1), hi).items():
        for it, amt in lst:
            acc = it.get("account")
            if acc not in kinds:
                acc = cash[0]["id"]
            if kinds[acc] == "snap" or asof[acc] >= d:
                continue
            delta[d] += amt
    running = sum(a["balance"] for a in cash)
    d = min(first, today)
    today_bal = None
    out = {}
    while d <= hi:
        running += delta.get(d, 0.0)
        if d == today:
            today_bal = running
        if d >= today:
            out[d.isoformat()] = round(running, 2)
        d += timedelta(days=1)
    low_day = min(out, key=lambda k: (out[k], k))
    lowest = {"date": low_day, "balance": out[low_day]}
    keep = max(0.0, round(today_bal - lowest["balance"], 2))
    return {"today": round(today_bal, 2), "days": out, "lowest": lowest, "keep": keep}


def timeline(accounts, items, today, years=5):
    """Every deposit and bill that moves cash, one event per occurrence, today .. today+years, in date order.
    Same rules as `projection`: a cash account counts from its 'asOf' day, items with no (or an unknown)
    account move the first cash account, SNAP is left out. Each account starts at its balance rolled forward to
    the start of today; the events on today itself are in the list.
    Returns {"start", "end", "accounts": [{id, name, start}], "startTotal", "events": [{date, item, name,
    amount (signed), account, balance (of that account after it), total (all cash after it)}]}.
    Callers that later add transfers or real transactions only need to feed the same event shape."""
    cash = [a for a in accounts if a.get("kind", "cash") == "cash"]
    end = add_months(today, years * 12)
    if not cash:
        return {"start": today.isoformat(), "end": end.isoformat(), "accounts": [], "startTotal": 0.0, "events": []}
    kinds = {a["id"]: a.get("kind", "cash") for a in accounts}
    asof = {a["id"]: parse(a["asOf"]) for a in cash}
    bal = {a["id"]: float(a["balance"]) for a in cash}
    rows = []
    for d, lst in events(items, min(asof.values()) + timedelta(days=1), end).items():
        for it, amt in lst:
            acc = it.get("account")
            if acc not in kinds:
                acc = cash[0]["id"]
            if kinds[acc] == "snap" or asof[acc] >= d:
                continue
            rows.append((d, -amt, it["id"], it, amt, acc))
    rows.sort(key=lambda r: r[:3])
    for d, _, _, _, amt, acc in rows:
        if d < today:
            bal[acc] += amt
    start = {a["id"]: round(bal[a["id"]], 2) for a in cash}
    total = sum(bal.values())
    out = []
    for d, _, _, it, amt, acc in rows:
        if d < today:
            continue
        bal[acc] += amt
        total += amt
        out.append({"date": d.isoformat(), "item": it["id"], "name": it["name"], "amount": amt, "account": acc,
                    "balance": round(bal[acc], 2), "total": round(total, 2)})
    return {"start": today.isoformat(), "end": end.isoformat(),
            "accounts": [{"id": a["id"], "name": a["name"], "start": start[a["id"]]} for a in cash],
            "startTotal": round(sum(start.values()), 2), "events": out}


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
    """Income-goal targets and what counted deposits brought in today / this week (Sun-Sat) / this month."""
    monthly = float(goals.get("monthly") or 0)
    counted = [i for i in items if i["kind"] == "deposit" and i.get("goal")]
    week_lo = today - timedelta(days=(today.weekday() + 1) % 7)  # weeks run Sunday to Saturday
    month_lo, month_hi = month_range(today.year, today.month)

    def total(lo, hi):
        return round(sum(a for lst in events(counted, lo, hi).values() for _, a in lst), 2)

    return {
        "monthly": {"target": round(monthly, 2), "got": total(month_lo, month_hi)},
        "weekly": {"target": round(monthly * 12 / 52, 2), "got": total(week_lo, week_lo + timedelta(days=6))},
        "daily": {"target": round(monthly * 12 / 365, 2), "got": total(today, today)},
    }


def repeating(items, accounts, today):
    """Each repeating entry with its next date and signed monthly average (deposits first); plus the
    average month in/out over every repeating entry that has not ended."""
    rows = []
    avg_in = avg_out = 0.0
    for it in items:
        rep = it.get("repeat", "once")
        if rep == "once":
            continue
        nxt = occurrences(it, today, today + timedelta(days=800))
        per_month = round(signed(it) * REPEATS[rep][1], 2)
        rows.append({"id": it["id"], "name": it["name"], "kind": it["kind"], "amount": signed(it),
                     "repeat": rep, "next": nxt[0].isoformat() if nxt else None, "perMonth": per_month,
                     "category": it.get("category", "")})
        if nxt:  # an ended entry no longer counts
            if per_month > 0:
                avg_in += per_month
            else:
                avg_out -= per_month
    rows.sort(key=lambda r: (r["kind"] != "deposit", r["perMonth"], r["name"]))
    return {"rows": rows, "in": round(avg_in, 2), "out": round(avg_out, 2), "left": round(avg_in - avg_out, 2)}


def compute(data, today, year, month):
    """Everything the page needs for one month on screen (the grid reaches into the neighbouring months)."""
    items, accounts = data["items"], data["accounts"]
    first, last = month_range(year, month)
    grid_lo = first - timedelta(days=(first.weekday() + 1) % 7)  # weeks start on Sunday
    grid_hi = last + timedelta(days=(5 - last.weekday()) % 7)
    days = {}
    for d, lst in events(items, grid_lo, grid_hi).items():
        days[d.isoformat()] = [{"id": it["id"], "amount": amt} for it, amt in sorted(lst, key=lambda e: -e[1])]
    proj = projection(accounts, items, today, days=max(366, (grid_hi - today).days))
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
