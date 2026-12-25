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
    if item.get("after"):  # a scenario item only counts from its scenario's start date on
        lo = max(lo, parse(item["after"]))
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


def visible_actuals(money, lo, hi, group=None):
    """Real transactions dated lo..hi (ISO strings), for the whole profile or one group (through their account)."""
    ids = {a["id"] for a in money["accounts"] if group is None or group_of(a) == group}
    return sorted((a for a in money.get("actuals", []) if lo <= a["date"] <= hi and a["account"] in ids),
                  key=lambda a: (a["date"], a["id"]))


def find_scenario(money, scenario_id):
    return next((s for s in money.get("scenarios") or [] if s["id"] == scenario_id), None) if scenario_id else None


def effective_items(money, scenario_id=None):
    """The items every calculation runs on. With no scenario: the profile's items. With one: the profile's
    occurrences BEFORE the scenario's 'from' date plus the scenario's occurrences FROM that date on. This is done
    per occurrence (the profile item gets an end date of the day before 'from', the scenario item an 'after'
    date), so a monthly bill keeps its past dates and the scenario's version takes over cleanly. Profile items
    that only exist from 'from' on are dropped; the ones cut off carry "past": True. The past (what really
    happened) and the plan stay separate here, so real transactions can later replace the profile's past side."""
    if not scenario_id:
        return money["items"]
    sc = find_scenario(money, scenario_id)
    if sc is None:
        raise ValueError("unknown scenario")
    frm = parse(sc["from"])
    cut = frm - timedelta(days=1)
    out = []
    for it in money["items"]:
        if parse(it["start"]) > cut:
            continue
        end = min(parse(it["end"]), cut) if it.get("end") else cut
        out.append(dict(it, end=end.isoformat(), past=True))
    out.extend(dict(it, after=frm.isoformat()) for it in sc["items"])
    return out


def ui_items(money, scenario_id=None):
    """The items the page can show: the scenario's own, plus (flagged "past") profile items that were removed
    in the scenario but still have occurrences before its start date. For the plan, just its items."""
    if not scenario_id:
        return money["items"]
    sc = find_scenario(money, scenario_id)
    mine = {i["id"] for i in sc["items"]}
    frm = parse(sc["from"])
    return list(sc["items"]) + [dict(i, past=True) for i in money["items"] if i["id"] not in mine and parse(i["start"]) < frm]


def total_series(tl):
    """[(date, net worth)] after each step of a timeline, one per change: what a comparison line needs."""
    out = []
    for e in tl["events"]:
        if not out or out[-1][1] != e["total"] or out[-1][0] != e["date"]:
            out.append((e["date"], e["total"]))
    return out


HISTORY_YEARS = 2  # the timeline never reaches further back than this
INCLUDED = ("checking", "savings", "credit")  # SNAP is left out of every number
DEFAULT_GROUP = "Personal"


def signed(item):
    """Deposit +, bill -; a transfer has no sign of its own (it moves two accounts), so 0."""
    if item["kind"] == "transfer":
        return 0.0
    return item["amount"] if item["kind"] == "deposit" else -item["amount"]


def kind_of(a):
    k = a.get("kind", "checking")
    return "checking" if k == "cash" else k  # old files said "cash"


def group_of(a):
    return a.get("group") or DEFAULT_GROUP


def groups(accounts):
    return sorted({group_of(a) for a in accounts}, key=lambda g: (g.lower(), g))


def value(a):
    """What an account is worth: a credit account's balance is the amount owed, so its value is minus that."""
    return -float(a["balance"]) if kind_of(a) == "credit" else float(a["balance"])


def events(items, lo, hi):
    """{date: [(item, signed amount)]} for all items in [lo, hi]."""
    ev = defaultdict(list)
    for it in items:
        for d in occurrences(it, lo, hi):
            ev[d].append((it, signed(it)))
    return ev


class Scope:
    """The accounts and items in one view (group is None for everything).
    The view keeps the accounts in the group, the items on them, and transfers with either side in the group.
    An item with no (or an unknown) account sits on the first checking account (else the first non-SNAP one)."""

    def __init__(self, accounts, items, group=None):
        self.accounts = accounts
        self.kinds = {a["id"]: kind_of(a) for a in accounts}
        self.fallback = next((a["id"] for a in accounts if self.kinds[a["id"]] == "checking"), None) or \
            next((a["id"] for a in accounts if self.kinds[a["id"]] in INCLUDED), None)
        self.group = group
        self.ids = {a["id"] for a in accounts if group is None or group_of(a) == group}
        self.track = [a for a in accounts if a["id"] in self.ids and self.kinds[a["id"]] in INCLUDED]
        self.inc = {a["id"] for a in self.track}
        self.items = [it for it in items if group is None or self.src(it) in self.ids or self.dst(it) in self.ids]

    def src(self, it):
        a = it.get("account")
        return a if a in self.kinds else self.fallback

    def dst(self, it):
        t = it.get("to") if it["kind"] == "transfer" else None
        return t if t in self.kinds else None

    def legs(self, it):
        """[(account, change in its value)] for one occurrence. A bill on a card is a charge (value falls);
        a transfer into a card pays it down (value rises)."""
        if it["kind"] == "transfer":
            a, t = self.src(it), self.dst(it)
            return [(a, -it["amount"]), (t, it["amount"])] if a and t else []
        return [(self.src(it), signed(it))]

    def view_signed(self, it):
        """Signed amount from the view's point of view: a transfer with both sides in the view is 0."""
        if it["kind"] != "transfer":
            return signed(it)
        f, t = self.src(it) in self.inc, self.dst(it) in self.inc
        return it["amount"] if t and not f else -it["amount"] if f and not t else 0.0


def eff_cov(hist, asof):
    """{account: date}: where real data hands over to the plan (the covered-through day). An account without actuals is
    not in it and works on the plan alone; one covered only before its asOf day has an empty actuals window (its
    actuals just draw the past on the timeline)."""
    if not hist:
        return {}
    return {a: parse(t) for a, t in hist["cov"].items() if a in asof}


def moves_all(sc, items, hist, lo, hi, asof, cov, from_day=None):
    """Every change to a tracked account in [lo, hi]: [(date, sort key, id, name, legs, item or None, actual or None)].
    Plan occurrences count after the account's asOf day and after its covered-through day; actuals count from the
    account's asOf day on (from_day, when given, lets them reach back before it: history) up to covered-through."""
    rows = []
    for d, lst in events(sc.items, lo, hi).items():
        for it, _ in lst:
            lg = [(acc, a) for acc, a in sc.legs(it) if acc in asof and asof[acc] < d and not (acc in cov and d <= cov[acc])]
            if lg:
                rows.append((d, -signed(it), it["id"], it["name"], lg, it, None))
    for a in (hist["actuals"] if hist else []):
        acc = a["account"]
        if acc not in cov:
            continue
        d = parse(a["date"])
        if d <= cov[acc] and (d > asof[acc] or (from_day and d >= from_day)):
            rows.append((d, -a["amount"], a["id"], a["description"], [(acc, a["amount"])], None, a))
    rows.sort(key=lambda r: r[:3])
    return rows


def projection(accounts, items, today, days=366, group=None, hist=None):
    """Balance at the end of each day, today .. today+days (at least).
    Checking, savings and credit accounts all move (transfers move both sides); each starts from its balance
    on its 'asOf' day. SNAP is left out.
    The day-by-day numbers, "lowest" and "keep" are CHECKING accounts only: that is the money bills come out
    of, and savings is a down payment. "keep" is the smallest cushion so checking never goes below $0:
    today's end-of-day checking minus the lowest end-of-day checking from today on (0 if it never falls below
    today's). "net" is the same day-by-day for checking + savings - card debt.
    With `hist` (real data, see history.build) an account moves by its actuals from asOf to its covered-through day, then by the plan.
    Returns {"today", "days": {iso: checking balance}, "net": {iso: net}, "lowest": {date, balance}, "keep"};
    lowest/keep are None when the view has no checking account."""
    sc = Scope(accounts, items, group)
    asof = {a["id"]: parse(a["asOf"]) for a in sc.track}
    if not asof:
        return {"today": 0.0, "days": {}, "net": {}, "lowest": None, "keep": None}
    first = min(asof.values())
    hi = today + timedelta(days=days)
    d_chk, d_all = defaultdict(float), defaultdict(float)
    for d, _, _, _, lg, _, _ in moves_all(sc, sc.items, hist, first + timedelta(days=1), hi, asof, eff_cov(hist, asof)):
        for acc, amt in lg:
            d_all[d] += amt
            if sc.kinds[acc] == "checking":
                d_chk[d] += amt
    chk = sum(value(a) for a in sc.track if sc.kinds[a["id"]] == "checking")
    net = sum(value(a) for a in sc.track)
    has_chk = any(sc.kinds[i] == "checking" for i in asof)
    d = min(first, today)
    today_bal = None
    out, out_net = {}, {}
    while d <= hi:
        chk += d_chk.get(d, 0.0)
        net += d_all.get(d, 0.0)
        if d == today:
            today_bal = chk
        if d >= today:
            out[d.isoformat()] = round(chk, 2)
            out_net[d.isoformat()] = round(net, 2)
        d += timedelta(days=1)
    if not has_chk:
        return {"today": 0.0, "days": {}, "net": out_net, "lowest": None, "keep": None}
    low_day = min(out, key=lambda k: (out[k], k))
    lowest = {"date": low_day, "balance": out[low_day]}
    keep = max(0.0, round(today_bal - lowest["balance"], 2))
    return {"today": round(today_bal, 2), "days": out, "net": out_net, "lowest": lowest, "keep": keep}


def timeline(accounts, items, today, years=5, group=None, hist=None):
    """Every deposit, bill and transfer that moves a tracked account, one event per account it moves, in date order, from
    "start" to today+years. Same rules as `projection`: an account counts from its 'asOf' day, checking, savings and
    credit are in (a card is below $0), SNAP is out. Each account starts at its value rolled forward to the start of
    "start"; the events on that day are in the list.
    Without actuals "start" is today. With `hist` (history.build) it is the earliest actual on a tracked account that
    real data reaches (at most 2 years back): an account moves by its actuals from asOf to its covered-through day and
    by the plan after; before its asOf day its past is walked back from its balance using its actuals.
    Returns {"start", "today", "end", "accounts": [{id, name, kind, group, start}], "startTotal", "events": [{date,
    item, name, amount (signed, on that account), account, balance (of that account after it), total (net worth of
    the view after the whole item)}]}. A real transaction's event has "actual": True (and "item" is its id); a
    transfer gives one event per side in the view, with "transfer": {"from", "to"}."""
    sc = Scope(accounts, items, group)
    end = add_months(today, years * 12)
    if not sc.track:
        return {"start": today.isoformat(), "today": today.isoformat(), "end": end.isoformat(), "accounts": [],
                "startTotal": 0.0, "events": []}
    asof = {a["id"]: parse(a["asOf"]) for a in sc.track}
    cov = eff_cov(hist, asof)
    by_id = {a["id"]: a for a in (hist["actuals"] if hist else [])}  # once: the pair lookup below is per event
    mine = [parse(a["date"]) for a in (hist["actuals"] if hist else []) if a["account"] in cov]
    h0 = min(today, max(min(mine), add_months(today, -12 * HISTORY_YEARS))) if mine else today
    bal = {a["id"]: value(a) for a in sc.track}
    rows = moves_all(sc, sc.items, hist, min(min(asof.values()) + timedelta(days=1), h0), end, asof, cov, from_day=h0)
    for d, _, _, _, lg, _, _ in rows:
        for acc, amt in lg:
            if d < h0 and d > asof[acc]:
                bal[acc] += amt
            elif d <= asof[acc]:
                bal[acc] -= amt  # the past of an account, walked back from its balance on its asOf day
    start = {i: round(v, 2) for i, v in bal.items()}
    total = sum(bal.values())
    out = []
    for d, _, _, name, lg, it, act in rows:
        if d < h0:
            continue
        for acc, amt in lg:
            bal[acc] += amt
            total += amt
        for acc, amt in lg:
            e = {"date": d.isoformat(), "item": (act or it)["id"], "name": name, "amount": amt, "account": acc,
                 "balance": round(bal[acc], 2), "total": round(total, 2)}
            if act:
                e["actual"] = True
                p = by_id.get(hist["pairs"].get(act["id"]))
                if p:
                    e["transfer"] = {"from": act["account"] if amt < 0 else p["account"], "to": p["account"] if amt < 0 else act["account"]}
                elif act.get("transfer"):
                    e["transfer"] = {"from": act["account"] if amt < 0 else None, "to": None if amt < 0 else act["account"]}
            elif it["kind"] == "transfer":
                e["transfer"] = {"from": sc.src(it), "to": sc.dst(it)}
            out.append(e)
    return {"start": h0.isoformat(), "today": today.isoformat(), "end": end.isoformat(),
            "accounts": [{"id": a["id"], "name": a["name"], "kind": sc.kinds[a["id"]], "group": group_of(a),
                          "start": start[a["id"]]} for a in sc.track],
            "startTotal": round(sum(start.values()), 2), "events": out}


def month_range(year, month):
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def month_summary(items, accounts, year, month, group=None):
    """Money in / out / left for the month in the view, and the month's bills by category.
    A transfer between two accounts in the view is neither income nor spending. In a group view, a transfer
    from or to an account outside the group counts as money out or in, shown as a transfer (its own line in
    "where", and "transferIn" / "transferOut"). A bill on a card counts when it is charged. SNAP is not in
    in/out."""
    sc = Scope(accounts, items, group)
    lo, hi = month_range(year, month)
    inn = out = t_in = t_out = 0.0
    cats = defaultdict(float)
    for d, lst in events(sc.items, lo, hi).items():
        for it, amt in lst:
            if it["kind"] == "transfer":
                v = sc.view_signed(it)
                if v > 0:
                    inn += v
                    t_in += v
                elif v < 0:
                    out -= v
                    t_out -= v
                continue
            if it["kind"] == "bill":
                cats[it.get("category", "")] += it["amount"]
            acc = sc.src(it)
            if acc in sc.inc or (acc is None and group is None):
                if amt > 0:
                    inn += amt
                else:
                    out -= amt
    where = [{"category": c, "total": round(t, 2)} for c, t in cats.items()]
    if t_out:
        where.append({"category": "", "label": "Transfers out", "transfer": True, "total": round(t_out, 2)})
    where.sort(key=lambda r: -r["total"])
    return {"in": round(inn, 2), "out": round(out, 2), "left": round(inn - out, 2), "where": where,
            "transferIn": round(t_in, 2), "transferOut": round(t_out, 2)}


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


def repeating(items, accounts, today, group=None):
    """Each repeating entry in the view with its next date and signed monthly average (deposits first); plus
    the average month in/out over every repeating entry that has not ended. A transfer inside the view has
    amount shown unsigned, "neutral": True and counts for 0."""
    sc = Scope(accounts, items, group)
    rows = []
    avg_in = avg_out = 0.0
    for it in sc.items:
        rep = it.get("repeat", "once")
        if rep == "once":
            continue
        nxt = occurrences(it, today, today + timedelta(days=800))
        if it.get("past") and not nxt:  # only history in a scenario: not a repeating entry any more
            continue
        v = sc.view_signed(it)
        neutral = it["kind"] == "transfer" and v == 0
        per_month = round(v * REPEATS[rep][1], 2)
        rows.append({"id": it["id"], "name": it["name"], "kind": it["kind"], "amount": it["amount"] if neutral else v,
                     "neutral": neutral, "repeat": rep, "next": nxt[0].isoformat() if nxt else None,
                     "perMonth": per_month, "category": it.get("category", "")})
        if nxt:  # an ended entry no longer counts
            if per_month > 0:
                avg_in += per_month
            elif per_month < 0:
                avg_out -= per_month
    rows.sort(key=lambda r: (r["kind"] != "deposit", r["perMonth"], r["name"]))
    return {"rows": rows, "in": round(avg_in, 2), "out": round(avg_out, 2), "left": round(avg_in - avg_out, 2)}


def warnings(items, accounts, today, group=None):
    """A bill on an 'inOnly' account, or a transfer out of one: money was meant to only go in. One entry per
    item with its next date (items that have ended are skipped), soonest first. A warning, never a block."""
    sc = Scope(accounts, items, group)
    by = {a["id"]: a for a in accounts}
    out = []
    for it in sc.items:
        if it["kind"] == "transfer" and sc.kinds.get(sc.dst(it)) == "credit":  # more than the card owes
            card = by[sc.dst(it)]
            nxt = occurrences(it, today, today + timedelta(days=800))
            if nxt and it["amount"] > float(card["balance"]) + 0.005:
                out.append({"type": "overpay", "account": card["id"], "accountName": card["name"], "item": it["id"],
                            "name": it["name"], "kind": "transfer", "next": nxt[0].isoformat(),
                            "amount": it["amount"], "owed": round(float(card["balance"]), 2)})
        if it["kind"] == "deposit":
            continue
        acc = sc.src(it)
        if not by.get(acc, {}).get("inOnly"):
            continue
        nxt = occurrences(it, today, today + timedelta(days=800))
        if nxt:
            out.append({"account": acc, "accountName": by[acc]["name"], "item": it["id"], "name": it["name"],
                        "kind": it["kind"], "next": nxt[0].isoformat()})
    out.sort(key=lambda w: (w["next"], w["name"]))
    return out


def compute(data, today, year, month, group=None, scenario=None):
    """Everything the page needs for one month on screen (the grid reaches into the neighbouring months),
    for the whole profile or for one group of accounts."""
    accounts = data["accounts"]
    all_items = effective_items(data, scenario)
    sc = Scope(accounts, all_items, group)
    items = sc.items
    first, last = month_range(year, month)
    grid_lo = first - timedelta(days=(first.weekday() + 1) % 7)  # weeks start on Sunday
    grid_hi = last + timedelta(days=(5 - last.weekday()) % 7)
    days = {}
    for d, lst in events(items, grid_lo, grid_hi).items():
        rows = []
        for it, _ in lst:
            r = {"id": it["id"], "amount": sc.view_signed(it)}
            if it["kind"] == "transfer":
                r["transfer"] = True
            rows.append(r)
        days[d.isoformat()] = sorted(rows, key=lambda r: -r["amount"])
    from . import history  # imported here: history builds on this module
    hist = history.build(data)
    proj = projection(accounts, all_items, today, days=max(366, (grid_hi - today).days), group=group, hist=hist)
    mine = [a for a in accounts if a["id"] in sc.ids]
    cash = round(sum(float(a["balance"]) for a in mine if sc.kinds[a["id"]] in ("checking", "savings")), 2)
    debt = round(sum(float(a["balance"]) for a in mine if sc.kinds[a["id"]] == "credit"), 2)
    snap = round(sum(float(a["balance"]) for a in mine if sc.kinds[a["id"]] == "snap"), 2)
    out = {
        "today": today.isoformat(), "gridStart": grid_lo.isoformat(), "gridEnd": grid_hi.isoformat(),
        "group": group, "groups": groups(accounts),
        "days": days, "balances": proj["days"], "lowest": proj["lowest"], "keep": proj["keep"],
        "month": month_summary(all_items, accounts, year, month, group),
        "goalsProgress": goal_progress(items, data["goals"], today),
        "repeating": repeating(all_items, accounts, today, group),
        "warnings": warnings(all_items, accounts, today, group),
        "cash": cash, "debt": debt, "net": round(cash - debt, 2), "snap": snap,
        # the oldest balance date among the accounts those three numbers add up (only when it is before today)
        "balancesAsOf": next(iter(sorted(a["asOf"] for a in mine if sc.kinds[a["id"]] in ("checking", "savings", "credit")
                                         and a.get("asOf") and a["asOf"] < today.isoformat())), None),
        "netToday": proj["net"].get(today.isoformat()),
    }
    pairs = hist["pairs"] if hist else {}
    out["actuals"] = history.annotate(visible_actuals(data, grid_lo.isoformat(), grid_hi.isoformat(), group), pairs)
    out["actualMonth"] = history.actual_month(data, year, month, group, pairs)
    out["match"] = history.match(data, all_items, group, grid_lo, grid_hi, pairs)
    out["reanchor"] = history.reanchor(data, group)
    sc_row = find_scenario(data, scenario)
    out["scenario"] = {k: sc_row[k] for k in ("id", "name", "from", "created")} if sc_row else None
    if sc_row:  # the difference from the plan for this month (the 5-year end comes from the timeline)
        plan = month_summary(data["items"], accounts, year, month, group)
        out["vsPlan"] = {"monthLeft": round(out["month"]["left"] - plan["left"], 2), "planLeft": plan["left"]}
    return out
