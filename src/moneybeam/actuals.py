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


def norm_order(order):
    """None (not given), "MDY" or "DMY"; anything else is refused."""
    if order in (None, ""):
        return None
    o = str(order).strip().upper()
    if o not in ("MDY", "DMY"):
        raise BadImport(f"dateOrder: must be MDY or DMY ({order!r})")
    return o


def parse_date(s, order=None, seen=None):
    """YYYY-MM-DD is always read as is. A slash date (1/2/24, 01/02/2024) is month-first unless order is "DMY".
    With no order given, a slash date whose first part is over 12 is read day-first (nothing else fits) and `seen`
    (a dict) counts clear day-first rows and ambiguous ones, for date_warnings."""
    t = str(s).strip()
    try:
        return datetime.strptime(t, "%Y-%m-%d").date().isoformat()
    except ValueError:
        pass
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})", t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        day_first = order == "DMY" or (order is None and a > 12 >= b)
        if seen is not None and order is None:
            if a > 12 >= b:
                seen["dmy"] = seen.get("dmy", 0) + 1
                seen.setdefault("example", t)
            elif a != b and a <= 12 and b <= 12:
                seen["ambiguous"] = seen.get("ambiguous", 0) + 1
        d, mo = (a, b) if day_first else (b, a)
        y = int(m.group(3))
        y += 2000 if len(m.group(3)) == 2 else 0
        try:
            return datetime(y, mo, d).date().isoformat()
        except ValueError:
            pass
    hint = "; use YYYY-MM-DD" + ("" if order else " (or set the date order to DMY for day-first dates)")
    raise BadImport(f"date: not a date ({s!r}){hint}")


def date_warnings(seen):
    """(texts, details): the human text for each warning, and a parallel list of {"code", ...} (None for a warning
    without a code) so a screen can word it itself instead of matching the text."""
    if seen.get("dmy") and seen.get("ambiguous"):
        n, amb = seen["dmy"], seen["ambiguous"]
        text = (f"{amb} {'date' if amb == 1 else 'dates'} such as 1/2/24 could be day-first, but {n} "
                f"{'row is' if n == 1 else 'rows are'} clearly day-first (day over 12): all were read month-first "
                "except those; if the file is day-first, import again with --date-order DMY (dateOrder: \"DMY\")")
        return [text], [{"code": "dmy-likely", "count": n, "ambiguous": amb, "example": seen.get("example", "")}]
    return [], []


def _col(head, names):
    return next((i for i, h in enumerate(head) if h in names), None)


def parse_csv(text, order=None):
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
    order, seen, out = norm_order(order), {}, []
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
            row = {"date": parse_date(cell(d), order, seen), "amount": amount, "description": cell(ds)}
        except BadImport as e:
            raise BadImport(f"row {n}: {e}") from None
        if c is not None:
            row["category"] = cell(c)
        out.append(row)
    texts, details = date_warnings(seen)
    out = {"transactions": out, "warnings": texts, "warningDetails": details}
    if order:
        out["dateOrder"] = order
    return out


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
    categories, count of zero-amount rows skipped, warnings); rows carry their fp. Nothing is saved. Any bad row refuses the whole import."""
    if not isinstance(payload, dict):
        raise BadImport("the import must be a JSON object with an account and a list of transactions")
    acct = find_by_id_or_name(m["accounts"], account or payload.get("account"))
    if acct is None:
        raise BadImport(f"account: unknown ({account or payload.get('account') or 'none given'})")
    txs = payload.get("transactions")
    if not isinstance(txs, list):
        raise BadImport("transactions: a list is needed")
    order, seen = norm_order(payload.get("dateOrder")), {}
    rows, unknown, zero = [], {}, 0
    for n, t in enumerate(txs, start=1):
        if not isinstance(t, dict):
            raise BadImport(f"transaction {n}: not an object")
        try:
            date = parse_date(t.get("date"), order, seen)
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
        batch["statementEnd"] = parse_date(payload["statementEnd"], order, seen)
    if payload.get("endBalance") not in (None, ""):
        batch["endBalance"] = parse_amount(payload["endBalance"], "endBalance")
    warnings = list(payload.get("warnings") or []) if isinstance(payload.get("warnings"), list) else []
    given = payload.get("warningDetails") if isinstance(payload.get("warningDetails"), list) else []
    details = [given[i] if i < len(given) and isinstance(given[i], dict) else None for i in range(len(warnings))]
    texts, more = date_warnings(seen)
    warnings += texts
    details += more
    return acct["id"], batch, rows, [{"name": k, "rows": v} for k, v in unknown.items()], zero, warnings, details
