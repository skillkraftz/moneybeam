"""The numbers behind the Views page: money by month, by category, plan vs actual, what the plan costs per year.
Pure functions over the money dict, no files, no clock. Past days of an account that real data covers come from
its actuals, every other day from the plan (or the open scenario), the same hand-over as the timeline."""
from collections import defaultdict
from datetime import date, timedelta

from . import history
from .model import Scope, add_months, effective_items, events, groups, month_range, occurrences, parse, signed

RANGES = (6, 12, 24)
YEARLY = {"weekly": 52, "biweekly": 26, "monthly": 12, "quarterly": 4, "semiannual": 2, "yearly": 1}  # times a year
UNPLANNED = "__unplanned"


def yearly_cost(item):
    """What one repeating entry costs (or brings) in a year: its amount times how often it lands. 0 for 'once'."""
    return round(item["amount"] * YEARLY.get(item.get("repeat", "once"), 0), 2)


def axis(today, months):
    """[(year, month, kind)] for `months` months, half before the current month, the current one, then the rest.
    kind is "past", "now" or "future"."""
    if months not in RANGES:
        raise ValueError("months must be 6, 12 or 24")
    first = add_months(date(today.year, today.month, 1), -(months // 2))
    out = []
    for i in range(months):
        d = add_months(first, i)
        out.append((d.year, d.month, "past" if (d.year, d.month) < (today.year, today.month) else
                    "now" if (d.year, d.month) == (today.year, today.month) else "future"))
    return out


def _key(y, m):
    return f"{y:04d}-{m:02d}"


def _flow_leg(sc, it):
    """(account, signed amount) of one plan occurrence for the view, or None when it has no effect on the view:
    a transfer between two accounts in the view is left out, one crossing the view's edge counts on the side inside."""
    if it["kind"] == "transfer":
        s, t = sc.src(it), sc.dst(it)
        si, ti = s in sc.inc, t in sc.inc
        if si == ti:
            return None
        return (s, -it["amount"]) if si else (t, it["amount"])
    acc = sc.src(it)
    return (acc, signed(it)) if acc in sc.inc else None


def monthly(data, items, today, ax, group=None):
    """{"YYYY-MM": {"in", "out", "cats": {category id: spent}}} for the axis. Per account, a day up to its covered-through
    day counts its actuals, a later day (after its asOf day) counts the plan. Transfers inside the view are left out; one
    crossing the view's edge is money in or out. Only bills and spending actuals make `cats`."""
    sc = Scope(data["accounts"], items, group)
    hist = history.build(data)
    asof = {a["id"]: parse(a["asOf"]) for a in sc.track}
    cov = {a: parse(t) for a, t in (hist["cov"] if hist else {}).items() if a in sc.inc}
    lo, hi = month_range(ax[0][0], ax[0][1])[0], month_range(ax[-1][0], ax[-1][1])[1]
    cov_from = {a: parse(t["from"]) for a, t in history.coverage(data).items() if a in sc.inc}
    known = [min(asof[a], cov_from.get(a, asof[a])) for a in asof]  # the first day anything is known
    first = min(known) if known else None
    out = {_key(y, m): {"in": 0.0, "out": 0.0, "cats": defaultdict(float),
                        "data": first is not None and month_range(y, m)[1] > first} for y, m, _ in ax}

    def add(d, amt, cat=None):
        row = out[_key(d.year, d.month)]
        if amt > 0:
            row["in"] += amt
        else:
            row["out"] -= amt
            if cat is not None:
                row["cats"][cat] -= amt

    for d, lst in events(sc.items, lo, hi).items():
        for it, _ in lst:
            leg = _flow_leg(sc, it)
            if not leg:
                continue
            acc, amt = leg
            if d <= asof[acc] or (acc in cov and d <= cov[acc]):
                continue
            add(d, amt, it.get("category", "") if it["kind"] == "bill" else None)
    by_id = {a["id"]: a for a in (hist["actuals"] if hist else [])}
    for a in by_id.values():
        d = parse(a["date"])
        if a["account"] not in cov or not lo <= d <= hi:
            continue
        info = history.transfer_info(a, hist["pairs"])
        if info:
            other = by_id.get(info["pair"])
            if other and other["account"] in sc.inc:
                continue
            add(d, a["amount"])
        else:
            add(d, a["amount"], a.get("category", ""))
    return out


def plan_vs_actual(data, items, ax, group=None):
    """Past months only: for each spending category, what the plan's bills said against what happened.
    Planned = bill occurrences in the month on accounts real data covers that day; actual = the matched transactions
    (history.match), 0 for a missed bill. Transactions with no bill behind them are one row of their own
    (category UNPLANNED, planned 0). Returns {"months": [keys], "rows": [{"category", "cells": [None | {"planned",
    "actual", "diff" (actual minus planned), "tx": [{"date", "name", "amount", "kind": matched|missed|unplanned}]}]}]}."""
    sc = Scope(data["accounts"], items, group)
    hist = history.build(data)
    pairs = hist["pairs"] if hist else {}
    cov = history.coverage(data)
    acts = {a["id"]: a for a in data.get("actuals", [])}
    past = [(y, m) for y, m, k in ax if k == "past"]
    rows = defaultdict(lambda: [None] * len(past))

    def cell(cat, i):
        if rows[cat][i] is None:
            rows[cat][i] = {"planned": 0.0, "actual": 0.0, "tx": []}
        return rows[cat][i]

    for i, (y, m) in enumerate(past):
        lo, hi = month_range(y, m)
        res = history.match(data, items, group, lo, hi, pairs)
        got = {(x["item"], x["date"]): acts[x["actual"]] for x in res["matched"] if x["actual"] in acts}
        for d, lst in events(sc.items, lo, hi).items():
            for it, _ in lst:
                if it["kind"] != "bill":
                    continue
                acc = sc.src(it)
                c = cov.get(acc)
                if acc not in sc.inc or not c or not c["from"] <= d.isoformat() <= c["to"]:
                    continue
                cl = cell(it.get("category", ""), i)
                cl["planned"] += it["amount"]
                a = got.get((it["id"], d.isoformat()))
                if a:
                    cl["actual"] += abs(a["amount"])
                    cl["tx"].append({"date": a["date"], "name": a["description"], "amount": abs(a["amount"]), "kind": "matched"})
                else:
                    cl["tx"].append({"date": d.isoformat(), "name": it["name"], "amount": 0.0, "kind": "missed"})
        for aid in res["unplanned"]:
            a = acts[aid]
            if a["amount"] >= 0 or history.transfer_info(a, pairs) or a["account"] not in sc.inc:
                continue
            cl = cell(UNPLANNED, i)
            cl["actual"] -= a["amount"]
            cl["tx"].append({"date": a["date"], "name": a["description"], "amount": -a["amount"], "kind": "unplanned"})
    keep = [i for i in range(len(past)) if any(c[i] for c in rows.values())]  # a month with nothing in it is no column
    rows = {cat: [cells[i] for i in keep] for cat, cells in rows.items()}
    past = [past[i] for i in keep]
    out = []
    for cat, cells in rows.items():
        for cl in cells:
            if cl:
                cl["planned"], cl["actual"] = round(cl["planned"], 2), round(cl["actual"], 2)
                cl["diff"] = round(cl["actual"] - cl["planned"], 2)
                cl["tx"].sort(key=lambda t: (t["date"], t["name"]))
        out.append({"category": cat, "cells": cells})
    out.sort(key=lambda r: (r["category"] == UNPLANNED, -sum((c["planned"] + c["actual"]) for c in r["cells"] if c)))
    return {"months": [_key(y, m) for y, m in past], "rows": out}


def yearly_costs(items, accounts, today, group=None):
    """Every repeating bill in the view that has not ended (SNAP spending is not cash and is left out), biggest first:
    [{"id", "name", "category", "repeat", "yearly", "perMonth"}], with the totals."""
    sc = Scope(accounts, items, group)
    rows, seen = [], {}
    end = add_months(today, 12) - timedelta(days=1)
    for it in sc.items:
        if it["kind"] != "bill" or it.get("repeat", "once") == "once" or sc.src(it) not in sc.inc:
            continue
        if not occurrences(it, today, add_months(today, 36)):
            continue
        row = seen.get(it["id"])
        if row is None:
            y = yearly_cost(it)
            row = {"id": it["id"], "name": it["name"], "category": it.get("category", ""), "repeat": it.get("repeat"),
                   "yearly": y, "perMonth": round(y / 12, 2), "_it": [it]}
            seen[it["id"]] = row
            rows.append(row)
        else:  # the plan's past copy and the scenario's own: one row, each side counted for its own dates
            row["_it"].append(it)
            row["name"], row["category"], row["repeat"] = it["name"], it.get("category", ""), it.get("repeat")
    for row in rows:
        if len(row["_it"]) > 1:
            row["yearly"] = round(sum(i["amount"] * len(occurrences(i, today, end)) for i in row["_it"]), 2)
            row["perMonth"] = round(row["yearly"] / 12, 2)
        del row["_it"]
    rows.sort(key=lambda r: (-r["yearly"], r["name"]))
    total = round(sum(r["yearly"] for r in rows), 2)
    return {"rows": rows, "total": total, "perMonth": round(total / 12, 2)}


def views(data, today, months=12, group=None, scenario=None):
    """Everything the Views page draws, for the whole profile or one group and the plan or one scenario.
    "months": [{"month", "kind", "in", "out", "net", "cats"}]; "groups": net per month per group (only for all
    accounts and more than one group)."""
    ax = axis(today, months)
    items = effective_items(data, scenario)
    flows = monthly(data, items, today, ax, group)
    out_months = []
    for y, m, kind in ax:
        f = flows[_key(y, m)]
        d = f["data"]
        out_months.append({"month": _key(y, m), "kind": kind, "data": d, "in": round(f["in"], 2) if d else None,
                           "out": round(f["out"], 2) if d else None, "net": round(f["in"] - f["out"], 2) if d else None,
                           "cats": {c: round(v, 2) for c, v in f["cats"].items()}})
    by_group = None
    names = groups(data["accounts"])
    if group is None and len(names) > 1:
        by_group = []
        for g in names:
            fl = monthly(data, items, today, ax, g)
            by_group.append({"group": g, "net": [round(fl[_key(y, m)]["in"] - fl[_key(y, m)]["out"], 2) if fl[_key(y, m)]["data"] else None
                                                    for y, m, _ in ax]})
    return {"today": today.isoformat(), "months": out_months, "group": group, "groups": names, "byGroup": by_group,
            "categories": data["categories"],
            "scenarios": [{k: s[k] for k in ("id", "name", "from")} for s in data.get("scenarios") or []],
            "planVsActual": plan_vs_actual(data, items, ax, group),
            "yearly": yearly_costs(items, data["accounts"], today, group)}
