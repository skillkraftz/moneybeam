"""The numbers behind "Where the money goes": what the repeating bills cost, by category and one by one, what cutting some
of them would change, and how far the plan sits from break-even. Pure functions over the money dict, no files, no clock.
A cut is only ever a what-if: nothing here writes to the plan (saving one goes through the scenario code)."""
import re
from collections import defaultdict
from datetime import timedelta

from . import history
from .model import Scope, add_months, effective_items, find_scenario, month_range, occurrences, projection
from .views import yearly_cost

BREAK_EVEN = re.compile(r"break[\s-]*even|pretend|fake", re.I)


def is_marker(it):
    """The income item Andy keeps as his break-even marker: a deposit whose name or note says "break-even" (or "break even",
    "breakeven"), "pretend" or "fake", in any case."""
    return it["kind"] == "deposit" and bool(BREAK_EVEN.search(it.get("name", "") + "\n" + it.get("note", "")))


def _live(it, today):
    """A repeating entry that still lands in the next three years."""
    return it.get("repeat", "once") != "once" and bool(occurrences(it, today, add_months(today, 36)))


def _plan_items(data, scenario):
    """The items the numbers run on: the plan's, or the open scenario's own (not the plan's cut-off past copies)."""
    sc = find_scenario(data, scenario)
    return list(sc["items"]) if sc else data["items"]


def bills(data, today, group=None, scenario=None):
    """Repeating bills in the view (SNAP spending is not cash and is left out), biggest per year first:
    [{"id", "name", "category", "repeat", "amount", "yearly", "perMonth", "account"}]."""
    items = _plan_items(data, scenario)
    sc = Scope(data["accounts"], items, group)
    names = {a["id"]: a["name"] for a in data["accounts"]}
    rows = []
    for it in sc.items:
        acc = sc.src(it)
        if it["kind"] != "bill" or acc not in sc.inc or not _live(it, today):
            continue
        y = yearly_cost(it)
        rows.append({"id": it["id"], "name": it["name"], "category": it.get("category", ""), "repeat": it["repeat"],
                     "amount": it["amount"], "yearly": y, "perMonth": round(y / 12, 2), "account": names.get(acc, "")})
    rows.sort(key=lambda r: (-r["yearly"], r["name"]))
    return rows


def by_category(rows):
    """[{"category", "perMonth", "yearly", "bills"}] biggest first, from the bill rows."""
    tot = defaultdict(lambda: [0.0, 0])
    for r in rows:
        tot[r["category"]][0] += r["yearly"]
        tot[r["category"]][1] += 1
    out = [{"category": c, "yearly": round(y, 2), "perMonth": round(y / 12, 2), "bills": n} for c, (y, n) in tot.items()]
    out.sort(key=lambda r: (-r["yearly"], r["category"]))
    return out


def last_full_month(today):
    first = today.replace(day=1)
    prev = first - timedelta(days=1)
    return prev.year, prev.month


def actual_by_category(data, today, group=None):
    """What really went out of the accounts in view in the last full month, by category: {"month": "YYYY-MM", "cats":
    {category: spent}}, or None when there are no actuals that month. Transfers (paired or flagged) are not spending."""
    y, m = last_full_month(today)
    lo, hi = month_range(y, m)
    hist = history.build(data)
    if not hist:
        return None
    sc = Scope(data["accounts"], [], group)
    cats, seen = defaultdict(float), False
    for a in hist["actuals"]:
        if a["account"] not in sc.inc or not lo.isoformat() <= a["date"] <= hi.isoformat():
            continue
        seen = True
        if a["amount"] < 0 and not history.transfer_info(a, hist["pairs"]):
            cats[a.get("category", "")] -= a["amount"]
    return {"month": f"{y:04d}-{m:02d}", "cats": {c: round(v, 2) for c, v in cats.items()}} if seen else None


def monthly_net(data, today, group=None, scenario=None, cut=()):
    """The plan's repeating money per month, from the entries' yearly amounts / 12: {"in", "out", "net", "marker", "markerName"}. The break-even
    marker is not counted as income; "marker" is its monthly amount and "markerName" its name (None when there is no marker). Transfers move money
    between your own accounts and are left out. `cut` = bill ids taken out."""
    items = _plan_items(data, scenario)
    sc = Scope(data["accounts"], items, group)
    inc = out = 0.0
    marker = name = None
    for it in sc.items:
        if it["kind"] == "transfer" or sc.src(it) not in sc.inc or not _live(it, today):
            continue
        y = yearly_cost(it)
        if is_marker(it):
            marker = round((marker or 0) + y / 12, 2)
            name = it["name"] if name is None else f"{name} and {it['name']}"
        elif it["kind"] == "deposit":
            inc += y / 12
        elif it["id"] not in cut:
            out += y / 12
    return {"in": round(inc, 2), "out": round(out, 2), "net": round(inc - out, 2), "marker": marker, "markerName": name}


def balance_in_a_year(data, today, group=None, scenario=None, cut=()):
    """The same projection the calendar uses, with the cut bills ending today (a copy; the data is not touched):
    {"checking", "net"} at today + 365 days. "checking" is None when the view has no checking account."""
    stop = (today - timedelta(days=1)).isoformat()  # a cut starts today: what was already paid stays paid
    items = [dict(it, end=min(it["end"], stop) if it.get("end") else stop) if it["id"] in cut and not it.get("past") else it
             for it in effective_items(data, scenario)]
    p = projection(data["accounts"], items, today, 365, group, history.build(data))
    end = (today + timedelta(days=365)).isoformat()
    return {"checking": p["days"].get(end), "net": p["net"].get(end)}


def break_even(plan, marker_present):
    """Where the plan's net sits against break-even, i.e. a net of $0: {"gap", "side"} with side above|below|even."""
    gap = round(plan["net"], 2)
    return {"gap": abs(gap), "side": "above" if gap > 0 else "below" if gap < 0 else "even", "marker": plan["marker"],
            "markerName": plan["markerName"],
            "hasMarker": marker_present}


def where_money_goes(data, today, group=None, scenario=None, cut=()):
    """Everything the page draws. `cut` is a set of bill ids (a category toggle is all its bills): the what-if."""
    scenario = scenario if find_scenario(data, scenario) else None
    rows = bills(data, today, group, scenario)
    known = {r["id"] for r in rows}
    cut = {c for c in cut if c in known}
    base = monthly_net(data, today, group, scenario)
    after = monthly_net(data, today, group, scenario, cut)
    b0, b1 = (balance_in_a_year(data, today, group, scenario, c) for c in ((), cut))
    saved = round(sum(r["perMonth"] for r in rows if r["id"] in cut), 2)
    plan_items = _plan_items(data, scenario)
    return {
        "today": today.isoformat(), "group": group, "groups": sorted({a.get("group") or "Personal" for a in data["accounts"]}),
        "scenario": scenario, "scenarios": [{k: s[k] for k in ("id", "name", "from")} for s in data.get("scenarios") or []],
        "categories": data["categories"], "bills": rows, "byCategory": by_category(rows),
        "total": {"yearly": round(sum(r["yearly"] for r in rows), 2), "perMonth": round(sum(r["perMonth"] for r in rows), 2)},
        "actual": actual_by_category(data, today, group),
        "plan": base, "breakEven": break_even(base, base["marker"] is not None),
        "whatIf": {"cut": sorted(cut), "perMonthSaved": saved, "yearlySaved": round(sum(r["yearly"] for r in rows if r["id"] in cut), 2),
                   "netBefore": base["net"], "netAfter": after["net"], "netChange": round(after["net"] - base["net"], 2),
                   "before": b0, "after": b1, "breakEvenAfter": break_even(after, base["marker"] is not None),
                   # the items a saved scenario holds: the plan's (or the open scenario's) minus the cut bills
                   "items": [it for it in plan_items if it["id"] not in cut] if cut else None},
    }
