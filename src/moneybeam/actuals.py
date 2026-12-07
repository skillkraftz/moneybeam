"""Real transactions (actuals): reading an import (JSON or CSV), matching accounts and categories, fingerprints.
Pure functions; the Store does the saving."""
import csv
import io
import re
from datetime import datetime

DATE_ALIASES = ("date", "posted", "posting date", "transaction date")
AMOUNT_ALIASES = ("amount",)
DESC_ALIASES = ("description", "desc", "memo", "payee", "details")
CAT_ALIASES = ("category",)
DEBIT_ALIASES = ("debit", "withdrawal", "withdrawals", "debits")
CREDIT_ALIASES = ("credit", "deposit", "deposits", "credits")


class BadImport(ValueError):
    """Raised for a file that cannot be read; the store turns it into its Invalid."""


AMOUNT_RE = re.compile(r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)


def fingerprint(account, date, amount, description):
    desc = " ".join(str(description).lower().split())
    return f"{account}|{date}|{round(float(amount), 2) + 0:.2f}|{desc}"


def parse_amount(s, what="amount"):
    t = str(s).strip().replace("$", "").replace(" ", "")
    if not t:
        raise BadImport(f"{what}: empty")
    neg = t.startswith("(") and t.endswith(")")
    if neg:
        t = t[1:-1]
    # plain digits only: "1,5" must not become 15, and float() would also take "1_000" or non-ASCII digits
    if not AMOUNT_RE.fullmatch(t):
        raise BadImport(f"{what}: not a number ({s!r})")
    try:
        n = float(t.replace(",", ""))
    except ValueError:
        raise BadImport(f"{what}: not a number ({s!r})") from None
    if n != n or abs(n) > 1e12:
        raise BadImport(f"{what}: not a number ({s!r})")
    return -abs(n) if neg else n


def parse_date(s):
    t = str(s).strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    raise BadImport(f"date: not a date ({s!r}); use YYYY-MM-DD")


def _col(head, names):
    return next((i for i, h in enumerate(head) if h in names), None)


def parse_csv(text):
    """date,amount,description[,category] with a header row; or debit/credit (withdrawal/deposit) columns
    instead of amount. Returns {"transactions": [...]} with signed amounts."""
    rows = [r for r in csv.reader(io.StringIO(text.lstrip("﻿"))) if any(c.strip() for c in r)]
    if not rows:
        raise BadImport("csv: the file is empty")
    head = [h.strip().lower() for h in rows[0]]
    d, a, ds, c = (_col(head, x) for x in (DATE_ALIASES, AMOUNT_ALIASES, DESC_ALIASES, CAT_ALIASES))
    db, cr = _col(head, DEBIT_ALIASES), _col(head, CREDIT_ALIASES)
    if d is None or ds is None or (a is None and db is None and cr is None):
        raise BadImport("csv: the first row must name the columns: date, amount (or debit and credit), description, "
                        "and optionally category")
    out = []
    for n, r in enumerate(rows[1:], start=2):
        def cell(i):
            return r[i].strip() if i is not None and i < len(r) else ""
        try:
            if a is not None:
                amount = parse_amount(cell(a))
            else:
                debit, credit = cell(db), cell(cr)
                if not debit and not credit:
                    raise BadImport("amount: both debit and credit are empty")
                amount = (abs(parse_amount(credit)) if credit else 0.0) - (abs(parse_amount(debit)) if debit else 0.0)
            row = {"date": parse_date(cell(d)), "amount": amount, "description": cell(ds)}
        except BadImport as e:
            raise BadImport(f"row {n}: {e}") from None
        if c is not None:
            row["category"] = cell(c)
        out.append(row)
    return {"transactions": out}


def find_by_id_or_name(rows, ref):
    """A row of accounts/categories by id or by name (case-insensitive); None when there is no such row."""
    ref = str(ref or "").strip()
    if not ref:
        return None
    for r in rows:
        if r["id"] == ref:
            return r
    low = ref.lower()
    return next((r for r in rows if str(r.get("name", "")).strip().lower() == low or r["id"].lower() == low), None)


def prepare(m, payload, account=None, source=None, file=None):
    """Check one import against the file's accounts and categories. Returns (account id, batch fields, rows, unknown
    categories, count of zero-amount rows skipped); rows carry their fp. Nothing is saved. Any bad row refuses the whole import."""
    if not isinstance(payload, dict):
        raise BadImport("the import must be a JSON object with an account and a list of transactions")
    acct = find_by_id_or_name(m["accounts"], account or payload.get("account"))
    if acct is None:
        raise BadImport(f"account: unknown ({account or payload.get('account') or 'none given'})")
    txs = payload.get("transactions")
    if not isinstance(txs, list):
        raise BadImport("transactions: a list is needed")
    rows, unknown, zero = [], {}, 0
    for n, t in enumerate(txs, start=1):
        if not isinstance(t, dict):
            raise BadImport(f"transaction {n}: not an object")
        try:
            date = parse_date(t.get("date"))
            amount = round(parse_amount(t.get("amount"), "amount"), 2)
        except BadImport as e:
            raise BadImport(f"transaction {n}: {e}") from None
        if amount == 0:  # like manual entry: a zero row is not a transaction; skipped and counted
            zero += 1
            continue
        desc = " ".join(str(t.get("description") or "").split())
        cat = ""
        ref = str(t.get("category") or "").strip()
        if ref:
            found = find_by_id_or_name(m["categories"], ref)
            if found:
                cat = found["id"]
            else:
                unknown[ref] = unknown.get(ref, 0) + 1
        rows.append({"date": date, "amount": amount, "account": acct["id"], "description": desc, "category": cat,
                     "note": str(t.get("note") or ""), "fp": fingerprint(acct["id"], date, amount, desc)})
    batch = {"source": str(source or payload.get("source") or file or "Import").strip(), "file": str(file or ""),
             "account": acct["id"]}
    if payload.get("statementEnd"):
        batch["statementEnd"] = parse_date(payload["statementEnd"])
    if payload.get("endBalance") not in (None, ""):
        batch["endBalance"] = parse_amount(payload["endBalance"], "endBalance")
    return acct["id"], batch, rows, [{"name": k, "rows": v} for k, v in unknown.items()], zero
