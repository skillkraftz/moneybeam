"""`moneybeam demo`: the page with made-up data, for pictures. Nothing real is read or written: the data lives in a
temp folder, the date is fixed at 2026-06-10, and there are no services. One port serves three data sets, chosen by
`?demo=` on the page URL (the page's own API calls carry it in their Referer):
  (none) full data: every kind of item, long text, history, scenarios, warnings
  empty  a brand new file: no accounts, no entries
  down   the data file can't be read: every API call fails with an error"""
import json
import os
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

TODAY = "2026-06-10"
LONG_ACC = "Joint household checking at the credit union (the one the landlord is paid from)"
LONG_BILL = "Quarterly estimated self-employment tax payment to the state revenue department"
LONG_CAT = "Subscriptions and memberships we keep meaning to cancel"

SEED = {
    "categories": [
        {"id": "work", "name": "Paycheck", "color": "#1f8fd6"}, {"id": "gig", "name": "Side gigs", "color": "#2e9e5b"},
        {"id": "home", "name": "Rent", "color": "#7a4fd1"}, {"id": "util", "name": "Utilities", "color": "#e0a21a"},
        {"id": "food", "name": "Food", "color": "#5aa832"}, {"id": "car", "name": "Car", "color": "#d4572a"},
        {"id": "fun", "name": "Fun", "color": "#e05a9c"}, {"id": "subs", "name": LONG_CAT, "color": "#6b7fd7"},
    ],
    "accounts": [
        {"id": "chk", "name": "Checking", "kind": "checking", "group": "Personal", "balance": 900, "asOf": "2026-05-31"},
        {"id": "house", "name": "House fund", "kind": "savings", "group": "Personal", "inOnly": True, "balance": 2500, "asOf": "2026-06-10"},
        {"id": "visa", "name": "Visa", "kind": "credit", "group": "Personal", "balance": 120, "asOf": "2026-06-10"},
        {"id": "snap", "name": "SNAP card", "kind": "snap", "group": "Personal", "balance": 120, "asOf": "2026-06-10"},
        {"id": "achk", "name": LONG_ACC, "kind": "checking", "group": "Business A", "balance": 1800, "asOf": "2026-06-10"},
        {"id": "asav", "name": "A savings", "kind": "savings", "group": "Business A", "balance": 3000, "asOf": "2026-06-10"},
        {"id": "bdep", "name": "B deposits", "kind": "checking", "group": "Business B", "balance": 800, "asOf": "2026-06-10"},
        {"id": "bops", "name": "B operations", "kind": "checking", "group": "Business B", "balance": 400, "asOf": "2026-06-10"},
    ],
    "items": [
        {"id": "pay", "kind": "deposit", "name": "Paycheck", "amount": 1500, "start": "2026-06-05", "repeat": "biweekly", "category": "work", "account": "chk"},
        {"id": "gig", "kind": "deposit", "name": "Tutoring", "amount": 80, "start": "2026-06-03", "repeat": "weekly", "category": "gig", "account": "chk", "goal": True},
        {"id": "snapin", "kind": "deposit", "name": "SNAP", "amount": 250, "start": "2026-06-04", "repeat": "monthly", "category": "food", "account": "snap"},
        {"id": "pretend", "kind": "deposit", "name": "pretend income", "amount": 360, "start": "2026-06-01", "repeat": "monthly", "category": "work", "account": "chk",
         "note": "Fake amount of money inserted to show roughly where the curve starts to go positive."},
        {"id": "refund", "kind": "deposit", "name": "Tax refund", "amount": 640, "start": "2026-06-18", "repeat": "once", "category": "work", "account": "chk", "note": "Federal, filed in April"},
        {"id": "rent", "kind": "bill", "name": "Rent", "amount": 1300, "start": "2026-06-01", "repeat": "monthly", "category": "home", "account": "chk"},
        {"id": "power", "kind": "bill", "name": "Electric", "amount": 95, "start": "2026-06-17", "repeat": "monthly", "category": "util", "account": "chk"},
        {"id": "net", "kind": "bill", "name": "Internet", "amount": 60, "start": "2026-06-30", "repeat": "monthly", "category": "util", "account": "chk"},
        {"id": "groc", "kind": "bill", "name": "Groceries", "amount": 250, "start": "2026-06-06", "repeat": "monthly", "category": "food", "account": "snap"},
        {"id": "ins", "kind": "bill", "name": "Car insurance", "amount": 540, "start": "2026-06-22", "repeat": "semiannual", "category": "car", "account": "chk"},
        {"id": "stream", "kind": "bill", "name": "Streaming", "amount": 18, "start": "2026-06-09", "repeat": "monthly", "category": "subs", "account": "chk"},
        {"id": "gym", "kind": "bill", "name": "Gym (ended in June)", "amount": 30, "start": "2026-01-14", "end": "2026-06-14", "repeat": "monthly", "category": "fun", "account": "chk"},
        {"id": "movie", "kind": "bill", "name": "Movie night", "amount": 35, "start": "2026-06-13", "repeat": "once", "category": "fun", "account": "chk"},
        {"id": "repair", "kind": "bill", "name": "Car repair (brakes and a new tire)", "amount": 1850, "start": "2026-06-24", "repeat": "once", "category": "car", "account": "chk",
         "note": "Quote from the garage on Elm Street, good until the end of the month. Ask about the warranty on the rotors before paying."},
        {"id": "gas", "kind": "bill", "name": "Gas (card)", "amount": 40, "start": "2026-06-12", "repeat": "monthly", "category": "car", "account": "visa"},
        {"id": "yearly", "kind": "bill", "name": "Domain renewal", "amount": 24, "start": "2026-08-02", "repeat": "yearly", "category": "subs", "account": "chk"},
        {"id": "payoff", "kind": "transfer", "name": "Pay off Visa", "amount": 40, "start": "2026-06-25", "repeat": "monthly", "account": "chk", "to": "visa"},
        {"id": "tohouse", "kind": "transfer", "name": "House savings", "amount": 200, "start": "2026-06-06", "repeat": "monthly", "account": "chk", "to": "house"},
        {"id": "dentist", "kind": "bill", "name": "Dentist", "amount": 150, "start": "2026-06-18", "repeat": "once", "category": "fun", "account": "house"},
        {"id": "client", "kind": "deposit", "name": "Client invoice", "amount": 2400, "start": "2026-06-15", "repeat": "monthly", "category": "gig", "account": "achk"},
        {"id": "rentbiz", "kind": "bill", "name": "Studio rent", "amount": 1100, "start": "2026-06-01", "repeat": "monthly", "category": "home", "account": "achk"},
        {"id": "tax", "kind": "bill", "name": LONG_BILL, "amount": 900, "start": "2026-06-30", "repeat": "quarterly", "category": "util", "account": "achk"},
        {"id": "asave", "kind": "transfer", "name": "Move to A savings", "amount": 500, "start": "2026-06-16", "repeat": "monthly", "account": "achk", "to": "asav"},
        {"id": "draw", "kind": "transfer", "name": "Owner draw", "amount": 600, "start": "2026-06-20", "repeat": "monthly", "account": "achk", "to": "chk"},
        {"id": "sales", "kind": "deposit", "name": "Shop sales", "amount": 450, "start": "2026-06-05", "repeat": "weekly", "category": "gig", "account": "bdep"},
        {"id": "fund", "kind": "transfer", "name": "Fund operations", "amount": 1200, "start": "2026-06-08", "repeat": "monthly", "account": "bdep", "to": "bops"},
        {"id": "supplies", "kind": "bill", "name": "Supplies", "amount": 350, "start": "2026-06-11", "repeat": "monthly", "category": "util", "account": "bops"},
        {"id": "software", "kind": "bill", "name": "Software", "amount": 90, "start": "2026-06-14", "repeat": "monthly", "category": "util", "account": "bops"},
    ],
    "goals": {"monthly": 650, "saveLabel": "Emergency fund", "saveTarget": 6000},
}


def _tx(date, amount, description, category=""):
    return {"date": date, "amount": amount, "description": description, "category": category}


STATEMENTS = [  # made-up bank statements: April and May, then June up to today (with an end balance that differs a little)
    {"account": "chk", "source": "Checking statement April-May (made up)", "statementEnd": "2026-05-31", "transactions": [
        _tx("2026-04-01", -1300, "RENT APRIL", "Rent"), _tx("2026-04-10", 1500, "ACME PAYROLL", "Paycheck"), _tx("2026-04-24", 1500, "ACME PAYROLL", "Paycheck"),
        _tx("2026-04-09", -18, "STREAMING SERVICE", "Subscriptions and memberships we keep meaning to cancel"), _tx("2026-04-17", -88.2, "POWER CO", "Utilities"),
        _tx("2026-05-01", -1300, "RENT MAY", "Rent"), _tx("2026-05-08", 1500, "ACME PAYROLL", "Paycheck"), _tx("2026-05-22", 1500, "ACME PAYROLL", "Paycheck"),
        _tx("2026-05-06", -200, "TRANSFER HOUSE FUND", ""), _tx("2026-05-04", 80, "TUTORING VENMO", "Side gigs"), _tx("2026-05-11", 80, "TUTORING VENMO", "Side gigs"),
        _tx("2026-05-14", -4.5, "CORNER COFFEE", "Food"), _tx("2026-05-21", -4.5, "CORNER COFFEE", "Food"), _tx("2026-05-28", -4.5, "CORNER COFFEE", "Food"),
        _tx("2026-05-17", -91.4, "POWER CO", "Utilities"), _tx("2026-05-19", -62.3, "GROCERY MART 22", "Food"), _tx("2026-05-26", -47.9, "SHELL OIL 1234", "Car"),
        _tx("2026-05-30", -140, "HOME DEPOT 0042", "Fun")]},
    {"account": "house", "source": "House fund statement (made up)", "transactions": [_tx("2026-05-06", 200, "TRANSFER FROM CHECKING", "")]},
    {"account": "chk", "source": "Checking statement June (made up)", "statementEnd": "2026-06-10", "endBalance": 2411.5, "transactions": [
        _tx("2026-06-01", -1300, "RENT JUNE", "Rent"), _tx("2026-06-03", 80, "TUTORING VENMO", "Side gigs"), _tx("2026-06-05", 1500, "ACME PAYROLL", "Paycheck"),
        _tx("2026-06-06", -200, "TRANSFER HOUSE FUND", ""), _tx("2026-06-08", -61.08, "GROCERY MART 22", "Food"), _tx("2026-06-08", -4.5, "CORNER COFFEE", "Food"),
        _tx("2026-06-09", -4.5, "CORNER COFFEE", "Food"), _tx("2026-06-09", -42.7, "SHELL OIL 1234", "Car"), _tx("2026-06-10", 80, "TUTORING VENMO", "Side gigs")]},
]
DEMO_PLAN = {"houseFund": 3000, "floor": 1500, "payments": [
    {"id": "car-tires", "name": "Car tires", "amount": 320, "due": "2026-06-12", "paid": False, "account": ""},
    {"id": "electric", "name": "Electric", "amount": 95.5, "due": "2026-06-18", "paid": False, "account": ""},
    {"id": "dentist", "name": "Dentist", "amount": 180, "due": "2026-06-30", "paid": False, "account": ""},
    {"id": "water", "name": "Water", "amount": 40, "due": "2026-06-05", "paid": True, "paidOn": "2026-06-05", "account": ""}]}
DEMO_CHECKPOINTS = [{"month": "2027-03", "target": 1000, "text": "$1,000 a month"}, {"month": "2027-06", "target": 2000, "text": "about $2,000 a month"},
                    {"month": "2027-09", "target": 3000, "text": "$3,000 a month"}, {"month": "2027-12", "target": 4200, "text": "about $4,200 a month"}]
SCENARIOS = [("Rent up, no streaming", "2026-07-01"), ("Move to a cheaper place and keep the car for another year while the kids finish school", "2026-09-01")]


def _rge_bills():
    """Eleven made-up RG&E bills (Jan to Nov 2026) with one odd gas month (July, a catch-up after estimated reads)."""
    kwh = [365, 298, 261, 233, 295, 475, 789, 893, 505, 308, 257]
    therms = [58.0, 28.8, 29.8, 29.8, 33.9, 29.8, 205.7, 33.0, 30.8, 32.9, 29.9]
    out, due = [], 120.0
    for i, (k, t) in enumerate(zip(kwh, therms)):
        m = i + 1
        elec, gas = round(23 + k * 0.155, 2), round(20.3 + t * 0.86, 2)
        total = round(due + elec + gas, 2)
        out.append({"id": f"2026-{m:02d}-28", "file": f"RGE-{m}-26.pdf", "billDate": f"2026-{m:02d}-28", "month": f"2026-{m:02d}",
                    "periodStart": f"2026-{m:02d}-01", "periodEnd": f"2026-{m:02d}-27", "kwh": k, "therms": t, "electric": elec, "gas": gas,
                    "total": total, "pastDue": due, "payments": 149.0, "adjustments": 0, "credits": 28.04, "flags": [],
                    "notes": ["gas: an actual read after an estimate, so this month catches up"] if t > 100 else []})
        due = round(total - 149.0, 2)
    return out


def build(tmp):
    """-> (full store, empty store), under the folder tmp."""
    from .store import Store
    tmp = Path(tmp)
    seed = tmp / "seed.json"
    seed.write_text(json.dumps(SEED))
    full = Store(tmp / "money.json")
    full.import_file(seed)
    for st in STATEMENTS:
        full.import_actuals(st)
    sc = full.scenario_create(SCENARIOS[0][0], SCENARIOS[0][1], created=TODAY)["id"]
    rent = next(i for i in SEED["items"] if i["id"] == "rent")
    full.upsert("items", {**rent, "amount": 1450}, sc)
    full.delete("items", "stream", sc)
    full.scenario_create(SCENARIOS[1][0], SCENARIOS[1][1], created=TODAY)
    full.save_areas({"plan": DEMO_PLAN, "settings": {"tailnetHost": None, "workCheckpoints": DEMO_CHECKPOINTS}})
    full.rge_import(_rge_bills(), [{"file": "RGE-12-26.pdf", "why": "not an RG&E bill (no statement date found)"}])
    return full, Store(tmp / "empty.json")


def serve_demo(port):
    from .web import make_handler
    os.environ["MONEYBEAM_TODAY"] = TODAY
    tmp = tempfile.mkdtemp(prefix="moneybeam-demo-")
    full, empty = build(tmp)
    local = threading.local()

    class Pick:  # the store the current request is for
        def __getattr__(self, name):
            return getattr(empty if getattr(local, "mode", "") == "empty" else full, name)

    base = make_handler(Pick())

    def mode_of(h):
        for url in (h.path, h.headers.get("Referer", "")):
            m = parse_qs(urlsplit(url).query).get("demo")
            if m:
                return m[-1]
        return ""

    def wrap(name):
        def go(self):
            local.mode = mode_of(self)
            if local.mode == "down" and self.path.startswith("/api/"):
                # 200 with an error body: a real 5xx makes the browser log a console error, which is
                # noise for a demo of the page's own "can't load" state (the page checks `error`)
                return self.send(200, {"error": "the data file can't be read (demo: down)"})
            return getattr(base, name)(self)
        return go

    class Demo(base):
        do_GET, do_POST, do_DELETE = wrap("do_GET"), wrap("do_POST"), wrap("do_DELETE")

    srv = ThreadingHTTPServer(("127.0.0.1", port), Demo)
    srv.daemon_threads = True
    print(f"moneybeam demo (made-up data, nothing real) on http://127.0.0.1:{port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
