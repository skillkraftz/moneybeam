"""A what-if started from what really happened: the draft of repeating items for a past month. Pure functions over the
money dict (no files, no clock); nothing is stored and the plan is never changed. The review sheet edits the draft and
the store turns it into a scenario (`Store.scenario_create(..., items=...)`)."""
import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from .history import match, pair_transfers
from .model import add_months, kind_of, month_range, occurrences, parse

SIMILAR = 0.25      # an amount in the month before counts as "similar" within this share
LOOKAHEAD = 800     # days: a plan item with no occurrence in this window after the month is over and not carried


def normalize(desc):
    """A description with the noise taken out, so "SHELL OIL 4521" and "Shell Oil #88" are one thing: lowercase, store
    numbers ("store 12", "#88", "no. 5") and other digits and punctuation stripped, spaces collapsed."""
    s = str(desc or "").lower()
    s = re.sub(r"(?:#|\b(?:store|str|no|number|nr)\b\.?)\s*\d+", " ", s)
    s = re.sub(r"[^a-z]+", " ", s)
    return " ".join(s.split())


def _first_of_next(d):
    return add_months(d.replace(day=1), 1)


def _row(status, item, checked, why, plan=None, key=None):
    r = {"key": key or f"{status}:{item.get('id') or item['name']}", "status": status, "checked": checked, "item": item,
         "why": why}
    if plan is not None:
        r["plan"] = plan
    return r


def _most(values, default=""):
    vals = [v for v in values if v]
    return max(set(vals), key=vals.count) if vals else default


def month_draft(money, year, month, today):
    """The draft for the covered month `year`/`month`, from the whole profile (every group: a scenario replaces the plan
    from its start date on, so a draft for one group would drop the others). `today` only sets the default start date.
    Returns {"month", "name", "from", "rows", "notes"}; each row is {"key", "status", "checked", "item", "why"} with
    status matched | missed | carried | recurring | everyday | transfer. An item is a plan-shaped dict (no id for a new
    one). Raises ValueError for a month with no actuals.
      matched   a plan item the month's actuals matched: its repeat kept, amount = what happened (a repeat inside the
                month: the average of its matched actuals), checked.
      missed    planned in the covered month and did not happen: unchanged, unchecked.
      carried   a plan item not due this month that still has dates ahead: unchanged, checked (the scenario replaces
                the plan from its start, so dropping these would lose them).
      recurring unplanned actuals with the same normalized description on one account: 2+ times in the month, or once
                with a similar amount in the month before. Weekly when 3+ at about a week apart, every 2 weeks when
                2+ about two weeks apart, else monthly: the month's total (one a month: that amount).
      everyday  the other unplanned spending, summed per category as one monthly "Everyday CATEGORY" item.
      transfer  a paired, unplanned transfer: a monthly transfer item.
    Unplanned one-off income is left out (see notes)."""
    lo, hi = month_range(year, month)
    li, hi_s = lo.isoformat(), hi.isoformat()
    acts = money.get("actuals") or []
    if not any(li <= a["date"] <= hi_s for a in acts):
        raise ValueError("no real transactions in that month")
    accounts = {a["id"]: a for a in money["accounts"]}
    cats = {c["id"]: c["name"] for c in money.get("categories", [])}
    by_id = {a["id"]: a for a in acts}
    pairs = pair_transfers(acts)
    res = match(money, money["items"], None, lo, hi, pairs)
    rows, notes = [], []

    # matched plan items: the repeat stays, the amount becomes what happened
    got = defaultdict(list)
    for m in res["matched"]:
        if li <= m["date"] <= hi_s:
            got[m["item"]].append(abs(by_id[m["actual"]]["amount"]))
    plan = {i["id"]: i for i in money["items"]}
    for iid, amounts in got.items():
        it = plan[iid]
        if it.get("repeat", "once") == "once":
            continue  # a one-off happened; it is not a repeating item
        amt = round(sum(amounts) / len(amounts), 2)
        why = "as planned" if abs(amt - it["amount"]) < 0.005 else f"planned {it['amount']:.2f}"
        rows.append(_row("matched", dict(it, amount=amt), True, why, plan=it["amount"]))
    seen = set(got)

    # planned and did not happen
    for m in res["missed"]:
        it = plan[m["item"]]
        if m["item"] in seen or it.get("repeat", "once") == "once":
            continue
        seen.add(m["item"])
        rows.append(_row("missed", dict(it), False, "planned this month, did not happen", plan=it["amount"]))

    # the rest of the plan that still has dates ahead
    after = hi + timedelta(days=1)
    for it in money["items"]:
        if it["id"] in seen:
            continue
        if parse(it["start"]) > hi or occurrences(it, after, after + timedelta(days=LOOKAHEAD)):
            rows.append(_row("carried", dict(it), True, "not due this month, kept as planned", plan=it["amount"]))

    # unplanned actuals
    unplanned = [by_id[i] for i in res["unplanned"]]
    used = set()
    for a in sorted(unplanned, key=lambda x: (x["date"], x["id"])):  # paired transfers become transfer items
        p = by_id.get(pairs.get(a["id"]))
        if a["id"] in used or not p or a["amount"] > 0 or p["id"] not in res["unplanned"]:
            continue
        kinds = {kind_of(accounts[x["account"]]) for x in (a, p) if x["account"] in accounts}
        if "snap" in kinds or len(kinds) == 0:
            continue
        used |= {a["id"], p["id"]}
        rows.append(_row("transfer", {"kind": "transfer", "name": "Transfer to " + accounts[p["account"]]["name"],
                                      "amount": round(-a["amount"], 2), "start": a["date"], "repeat": "monthly",
                                      "category": "", "account": a["account"], "to": p["account"], "note": "", "goal": False},
                         True, "paired transfer this month", key=f"transfer:{a['id']}"))
    prev_lo, prev_hi = month_range(*((year, month - 1) if month > 1 else (year - 1, 12)))
    before = [a for a in acts if prev_lo.isoformat() <= a["date"] <= prev_hi.isoformat()]
    groups = defaultdict(list)
    for a in unplanned:
        if a["id"] in used or a.get("transfer") or a["id"] in pairs:
            continue  # flagged by hand or paired with something else: a transfer, not spending
        groups[(normalize(a["description"]) or "other", a["account"], a["amount"] > 0)].append(a)
    left_over = []  # unplanned one-off spending
    skipped_income = 0.0
    for (desc, acct, income), lst in sorted(groups.items()):
        lst.sort(key=lambda x: (x["date"], x["id"]))
        total = sum(abs(x["amount"]) for x in lst)
        avg = total / len(lst)
        earlier = [b for b in before if b["account"] == acct and (b["amount"] > 0) == income and normalize(b["description"]) == desc
                   and abs(abs(b["amount"]) - avg) <= SIMILAR * avg + 1e-9]
        if len(lst) < 2 and not earlier:
            if income:
                skipped_income += total
            else:
                left_over.extend(lst)
            continue
        days = [parse(x["date"]) for x in lst]
        gap = median((b - a).days for a, b in zip(days, days[1:])) if len(days) > 1 else None
        if len(lst) >= 3 and gap is not None and gap <= 9:
            repeat, amt, start = "weekly", avg, days[-1]
        elif len(lst) >= 2 and gap is not None and 12 <= gap <= 16:
            repeat, amt, start = "biweekly", avg, days[-1]
        else:
            repeat, amt, start = "monthly", (total if len(lst) > 1 else avg), days[0]
        cat = _most(x.get("category") for x in lst)
        name = " ".join(w.capitalize() for w in desc.split()) or "Other"
        rows.append(_row("recurring", {"kind": "deposit" if income else "bill", "name": name, "amount": round(amt, 2),
                                       "start": start.isoformat(), "repeat": repeat, "category": cat, "account": acct,
                                       "note": "", "goal": False},
                         True, f"{len(lst)}× in the month" + ("" if len(lst) > 1 else ", and last month"),
                         key=f"recurring:{desc}|{acct}|{int(income)}"))
    per_cat = defaultdict(list)
    for a in left_over:
        per_cat[a.get("category") or ""].append(a)
    for cat, lst in sorted(per_cat.items(), key=lambda kv: (kv[0] == "", cats.get(kv[0], kv[0]).lower())):
        total = round(sum(-x["amount"] for x in lst), 2)
        spent = defaultdict(float)
        for x in lst:
            spent[x["account"]] += -x["amount"]
        label = cats.get(cat) or "spending"
        rows.append(_row("everyday", {"kind": "bill", "name": f"Everyday {label}" if cat else "Everyday spending", "amount": total,
                                      "start": min(x["date"] for x in lst), "repeat": "monthly", "category": cat,
                                      "account": max(spent, key=spent.get), "note": "", "goal": False},
                         True, f"{len(lst)} one-off {'purchase' if len(lst) == 1 else 'purchases'} added up", key=f"everyday:{cat}"))
    if skipped_income:
        notes.append(f"One-off income of {skipped_income:.2f} was left out.")
    name = date(year, month, 1).strftime("From %B %Y")
    return {"month": f"{year}-{month:02d}", "name": name, "from": _first_of_next(today).isoformat(), "rows": rows, "notes": notes}


def draft_months(money, today):
    """The months a draft can be made from: those that have actuals and have started by `today`, newest first."""
    seen = {a["date"][:7] for a in money.get("actuals") or [] if a["date"] <= today.isoformat()}
    return sorted(seen, reverse=True)
