"""Real transactions against the plan: coverage, transfer pairs, matching, the month in actuals, re-anchoring.
Pure functions over the money dict; nothing is stored, everything is computed on each request."""
from collections import defaultdict
from datetime import date, timedelta

from .model import Scope, events, group_of, kind_of, month_range, parse

DAYS = 5            # an actual matches a plan occurrence within this many days...
AMOUNT = 0.10       # ...and within this share of the planned amount
PAIR_DAYS = 3       # two opposite actuals of the same amount on two accounts are one transfer within this many days


def coverage(money):
    """{account id: {"from": iso, "to": iso}}: the days real data covers. "to" is the latest actual date on the account
    or the latest statementEnd of its import batches, whichever is later; "from" is its earliest actual."""
    cov = {}
    for a in money.get("actuals", []):
        c = cov.setdefault(a["account"], {"from": a["date"], "to": a["date"]})
        c["from"], c["to"] = min(c["from"], a["date"]), max(c["to"], a["date"])
    for b in money.get("imports", []):
        if b.get("statementEnd") and b["account"] in cov:
            cov[b["account"]]["to"] = max(cov[b["account"]]["to"], b["statementEnd"])
        elif b.get("statementEnd"):
            cov[b["account"]] = {"from": b.get("from") or b["statementEnd"], "to": b["statementEnd"]}
    return cov


def pair_transfers(actuals):
    """{actual id: partner id}: an actual pairs with an opposite-signed one of the same amount on another account
    within PAIR_DAYS days. One to one, nearest dates first (then by date and id, so it never flips)."""
    outs = [a for a in actuals if a["amount"] < 0]
    ins = [a for a in actuals if a["amount"] > 0]
    by_amt = defaultdict(list)
    for b in ins:
        by_amt[round(b["amount"], 2)].append(b)
    cands = []
    for a in outs:
        for b in by_amt.get(round(-a["amount"], 2), []):
            gap = abs((parse(a["date"]) - parse(b["date"])).days)
            if a["account"] != b["account"] and gap <= PAIR_DAYS:
                cands.append((gap, min(a["date"], b["date"]), a["id"], b["id"]))
    cands.sort()
    pairs = {}
    for _, _, x, y in cands:
        if x not in pairs and y not in pairs:
            pairs[x], pairs[y] = y, x
    return pairs


def build(money):
    """What the projection and the timeline need to put real data under the plan: {"actuals", "cov", "pairs"}, or None
    when there are no actuals. "cov" maps an account to its covered-through ISO date."""
    acts = money.get("actuals") or []
    if not acts and not any(b.get("statementEnd") for b in money.get("imports", [])):
        return None
    cov = coverage(money)
    return {"actuals": acts, "cov": {k: v["to"] for k, v in cov.items()}, "from": {k: v["from"] for k, v in cov.items()},
            "pairs": pair_transfers(acts)}


def transfer_info(a, pairs):
    """None for a normal actual; else {"pair": partner id or None, "flag": bool}."""
    p, f = pairs.get(a["id"]), bool(a.get("transfer"))
    return {"pair": p, "flag": f} if p or f else None


def annotate(rows, pairs):
    """Copies of the actuals with "pair" (the other side's id) and "xfer" (is a transfer) added."""
    out = []
    for a in rows:
        info = transfer_info(a, pairs)
        out.append(dict(a, pair=info["pair"] if info else None, xfer=bool(info)))
    return out


# ---------- matching ----------

def _fits(it, a, sc):
    """Could this actual be this item's money: same account (a transfer: either side, the right way round)?"""
    if it["kind"] == "transfer":
        return (a["account"] == sc.src(it) and a["amount"] < 0) or (a["account"] == sc.dst(it) and a["amount"] > 0)
    return a["account"] == sc.src(it) and (a["amount"] > 0) == (it["kind"] == "deposit")


def match(money, items, group, lo, hi, pairs=None):
    """Plan occurrences against actuals for the days lo..hi (dates). An actual matches an occurrence of an item on the
    same account when the dates are within 5 days and the amount within 10% (a transfer: either side). Each occurrence
    and each actual is used once, the best match (closest in days and amount) first.
    Returns {"matched": [{"item", "date", "actual", "days", "amount"}] (days = actual's date minus the planned one,
    amount = actual's size minus the planned size), "missed": [{"item", "date"}] (planned, in a covered period, did
    not happen), "unplanned": [actual id] (no plan item); and the other side of a matched, paired transfer counts as
    matched too, not as unplanned}."""
    accounts = money["accounts"]
    pairs = pair_transfers(money.get("actuals", [])) if pairs is None else pairs
    sc = Scope(accounts, items, group)
    cov = coverage(money)
    wlo, whi = lo - timedelta(days=2 * DAYS), hi + timedelta(days=2 * DAYS)  # room so edge entries still find partners
    occ = [(d, it) for d, lst in events(sc.items, wlo, whi).items() for it, _ in lst]
    acts = [a for a in money.get("actuals", []) if wlo.isoformat() <= a["date"] <= whi.isoformat() and a["account"] in sc.ids]
    cands = []
    for d, it in occ:
        for a in acts:
            gap = (parse(a["date"]) - d).days
            if abs(gap) > DAYS or not _fits(it, a, sc):
                continue
            diff = abs(abs(a["amount"]) - it["amount"])
            if diff > AMOUNT * it["amount"] + 1e-9:
                continue
            score = abs(gap) / DAYS + (diff / it["amount"] / AMOUNT if it["amount"] else 0)
            cands.append((score, d.isoformat(), it["id"], a["id"], d, it, a, gap))
    cands.sort(key=lambda c: c[:4])
    used_occ, used_act, matched = set(), set(), []
    for _, _, _, _, d, it, a, gap in cands:
        if (d, it["id"]) in used_occ or a["id"] in used_act:
            continue
        used_occ.add((d, it["id"]))
        used_act.add(a["id"])
        matched.append({"item": it["id"], "date": d.isoformat(), "actual": a["id"], "days": gap,
                        "amount": round(abs(a["amount"]) - it["amount"], 2)})
    for m in list(matched):  # the other leg of a matched transfer is the same event
        other = pairs.get(m["actual"])
        if other and other not in used_act:
            used_act.add(other)
    li, hi_s = lo.isoformat(), hi.isoformat()
    missed = []
    for d, it in sorted(occ, key=lambda o: (o[0], o[1]["id"])):
        if (d, it["id"]) in used_occ or not lo <= d <= hi:
            continue
        acc = sc.src(it)
        c = cov.get(acc)
        if c and c["from"] <= d.isoformat() <= c["to"]:
            missed.append({"item": it["id"], "date": d.isoformat()})
    unplanned = [a["id"] for a in acts if a["id"] not in used_act and li <= a["date"] <= hi_s]
    adate = {a["id"]: a["date"] for a in acts}
    return {"matched": [m for m in matched if li <= m["date"] <= hi_s or li <= adate[m["actual"]] <= hi_s],
            "missed": missed, "unplanned": unplanned}


# ---------- the month in actuals ----------

def actual_month(money, year, month, group=None, pairs=None):
    """What really happened in a month for the view, the same rules as `month_summary`: an actual that is half of a
    transfer (paired, or flagged by hand) is neither income nor spending when both its accounts are in the view; with
    the other side outside (or not imported) it counts as transfer in/out. SNAP is left out.
    Returns {"in", "out", "left", "where", "transferIn", "transferOut", "count"}."""
    accounts = money["accounts"]
    pairs = pair_transfers(money.get("actuals", [])) if pairs is None else pairs
    sc = Scope(accounts, [], group)
    by_id = {a["id"]: a for a in money.get("actuals", [])}
    lo, hi = (d.isoformat() for d in month_range(year, month))
    inn = out = t_in = t_out = 0.0
    cats = defaultdict(float)
    n = 0
    for a in money.get("actuals", []):
        if not lo <= a["date"] <= hi or a["account"] not in sc.inc:
            continue
        n += 1
        info = transfer_info(a, pairs)
        if info:
            other = by_id.get(info["pair"])
            if other and other["account"] in sc.inc:
                continue  # both sides in the view
            if a["amount"] > 0:
                inn += a["amount"]
                t_in += a["amount"]
            else:
                out -= a["amount"]
                t_out -= a["amount"]
            continue
        if a["amount"] > 0:
            inn += a["amount"]
        else:
            out -= a["amount"]
            cats[a.get("category", "")] -= a["amount"]
    where = [{"category": c, "total": round(t, 2)} for c, t in cats.items()]
    if t_out:
        where.append({"category": "", "label": "Transfers out", "transfer": True, "total": round(t_out, 2)})
    where.sort(key=lambda r: -r["total"])
    return {"in": round(inn, 2), "out": round(out, 2), "left": round(inn - out, 2), "where": where,
            "transferIn": round(t_in, 2), "transferOut": round(t_out, 2), "count": n}


# ---------- re-anchor ----------

def reanchor(money, group=None):
    """For each account in the view whose latest statement (latest statementEnd among its import batches) has an
    endBalance and ends after the account's asOf: the one-click fix "set the balance to X as of DATE", and what the
    actuals add up to without it. endBalance is in the account's own terms (a card: what you owe).
    [{"account", "name", "balance" (the statement's), "asOf" (its end), "computed", "difference", "batch"}]"""
    out = []
    for a in money["accounts"]:
        if group is not None and group_of(a) != group:
            continue
        batches = [b for b in money.get("imports", []) if b["account"] == a["id"] and b.get("statementEnd")]
        if not batches:
            continue
        b = max(batches, key=lambda b: (b["statementEnd"], b.get("at", "")))
        if b.get("endBalance") is None or b["statementEnd"] <= a["asOf"]:
            continue
        moved = sum(r["amount"] for r in money.get("actuals", [])
                    if r["account"] == a["id"] and a["asOf"] < r["date"] <= b["statementEnd"])
        computed = round(float(a["balance"]) + (-moved if kind_of(a) == "credit" else moved), 2)
        out.append({"account": a["id"], "name": a["name"], "balance": round(float(b["endBalance"]), 2),
                    "asOf": b["statementEnd"], "computed": computed,
                    "difference": round(float(b["endBalance"]) - computed, 2), "batch": b["id"]})
    return out
