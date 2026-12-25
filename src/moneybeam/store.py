"""The data file: ~/.local/share/moneybeam/money.json, written atomically.
Top-level keys are areas: "money" now; a later pantry/kitchen part gets its own key."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import copy
from datetime import date, datetime
from pathlib import Path

import uuid

from . import legacy
from . import plan as plan_mod
from .actuals import BadImport, fingerprint, parse_csv, prepare
from .model import DEFAULT_GROUP, REPEATS, find_scenario

DEFAULT_PATH = "~/.local/share/moneybeam/money.json"
AREA = "money"
KINDS = ("checking", "savings", "credit", "snap")
ITEM_KINDS = ("deposit", "bill", "transfer")
COLLECTIONS = ("items", "categories", "accounts")


class Invalid(ValueError):
    pass


class Conflict(ValueError):
    pass


class DataUnreadable(Exception):
    """money.json exists but is not valid JSON. Nothing is written over it (the page gets a 500 with plain words)."""


class FileLock:
    """Re-entrant lock for this process's threads plus an flock on money.json.lock, so a second process
    (moneybeam import-actuals while the service runs) waits instead of overwriting the other's write."""

    def __init__(self, path):
        self.path = path
        self.rlock = threading.RLock()
        self.depth = 0
        self.fd = None

    def __enter__(self):
        self.rlock.acquire()
        try:
            if self.depth == 0:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
                fcntl.flock(self.fd, fcntl.LOCK_EX)
        except BaseException:  # a failed enter never reaches __exit__: let go here, or the next writer hangs
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            self.rlock.release()
            raise
        self.depth += 1
        return self

    def __exit__(self, *exc):
        self.depth -= 1
        if self.depth == 0:
            os.close(self.fd)  # closing releases the flock
            self.fd = None
        self.rlock.release()


class NotFound(Invalid):
    """The id asked for does not exist (the page gets a 404). It is an Invalid too, so older callers still catch it."""


def today():
    """MONEYBEAM_TODAY (YYYY-MM-DD) fixes the date, for screenshots and tests."""
    return date.fromisoformat(os.environ["MONEYBEAM_TODAY"]) if os.environ.get("MONEYBEAM_TODAY") else date.today()


def empty_money():
    return {"categories": [], "accounts": [], "items": [], "scenarios": [],
            "actuals": [], "imports": [],
            "goals": {"monthly": 0, "saveTarget": 0, "saveLabel": ""}}


GOAL_KEYS = ("monthly", "saveTarget", "saveLabel")


def migrate(m):
    """Bring older files up to date in memory (the next write saves them): goals.savings{label,amount}
    became saveLabel/saveTarget, accounts got an 'order', kind 'cash' became 'checking', and accounts got a
    'group' (Personal) and 'inOnly' (false), and the file got 'scenarios' ([]). Nothing is dropped."""
    m["scenarios"] = list(m.get("scenarios") or [])
    m["actuals"] = list(m.get("actuals") or [])
    m["imports"] = list(m.get("imports") or [])
    g = dict(m.get("goals") or {})
    sv = g.pop("savings", None)
    for k, v in (("monthly", 0), ("saveTarget", 0), ("saveLabel", "")):
        g.setdefault(k, v)
    if isinstance(sv, dict):
        if not g["saveTarget"]:
            g["saveTarget"] = sv.get("amount", 0)
        if not g["saveLabel"]:
            g["saveLabel"] = sv.get("label", "")
    m["goals"] = g
    for i, a in enumerate(m.get("accounts", [])):
        a.setdefault("order", i)
        if a.get("kind", "cash") == "cash":
            a["kind"] = "checking"
        a["group"] = str(a.get("group") or DEFAULT_GROUP)
        a["inOnly"] = bool(a.get("inOnly", False))
    return m


def is_old(m):
    """True when a raw money dict is in an older format than migrate() produces."""
    if "savings" in (m.get("goals") or {}) or (m and ("scenarios" not in m or "actuals" not in m or "imports" not in m)):
        return True
    return any(a.get("kind", "cash") == "cash" or "order" not in a or "group" not in a or "inOnly" not in a
               for a in m.get("accounts", []))


def all_items(m):
    """Every item in the file: the profile's and every scenario's."""
    return list(m["items"]) + [i for sc in m["scenarios"] for i in sc["items"]]


def has_money(money):
    return bool(money.get("categories") or money.get("accounts") or money.get("items"))


def check_date(s, what):
    try:
        date.fromisoformat(s)
    except (TypeError, ValueError):
        raise Invalid(f"{what}: not a date (YYYY-MM-DD)") from None


MIN_START = "2000-01-01"  # earlier dates are typos and make the projection walk decades
MAX_MONEY = 1e12  # a trillion: far beyond any real plan, far below where float cents break


def number(v, what):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise Invalid(f"{what}: not a number") from None
    if n != n or abs(n) > MAX_MONEY:  # also catches inf
        raise Invalid(f"{what}: not a number" if n != n or n in (float("inf"), float("-inf")) else f"{what}: too large")
    return n


def slug(name, taken):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "x"
    s, n = base, 2
    while s in taken:
        s, n = f"{base}-{n}", n + 1
    return s


class Store:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path).expanduser()
        self.lock = FileLock(self.path.with_name(self.path.name + ".lock"))
        self.tidy_folder()
        self._akey = None  # (file stamp, md5 of the actuals), see actuals_key
        self._upgrade()

    def _upgrade(self):
        """The one-time upgrade of an old file (no "settings" key): write the plan seed (unless it already has a plan) and
        the settings the code used to hold, in one locked save with the daily backup first (see legacy.py). A new file, a
        file already upgraded and an unreadable file are left alone."""
        try:
            with self.lock:
                if not self.path.exists():
                    return
                raw = self.load_all()
                if not isinstance(raw, dict) or AREA not in raw or "settings" in raw:
                    return
                add = {"settings": copy.deepcopy(legacy.SETTINGS)}
                if "plan" not in raw:
                    add["plan"] = copy.deepcopy(legacy.PLAN)
                self.save_areas(add)
        except DataUnreadable:
            pass

    def actuals_key(self, actuals):
        """A short hash of the actuals for the page to see changes. Cached by the file's stamp (inode, mtime, size): every
        write replaces the file, so an unchanged stamp means unchanged actuals."""
        try:
            st = self.path.stat()
            stamp = (st.st_ino, st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = None
        if stamp is not None and self._akey and self._akey[0] == stamp:
            return self._akey[1]
        h = hashlib.md5(json.dumps(actuals, sort_keys=True).encode()).hexdigest()[:12]
        self._akey = (stamp, h) if stamp is not None else None
        return h

    def settings(self):
        """{"tailnetHost": str or None, "workCheckpoints": [{month, target, text}]} from the file's "settings" key."""
        r = self.load_all().get("settings") or {}
        host, cps = r.get("tailnetHost"), r.get("workCheckpoints") or []
        ok = (host is None or isinstance(host, str)) and isinstance(cps, list) and all(
            isinstance(c, dict) and isinstance(c.get("month"), str) and re.fullmatch(r"\d{4}-\d{2}", c["month"])
            and isinstance(c.get("target"), (int, float)) and not isinstance(c["target"], bool) for c in cps)
        if not ok:
            raise DataUnreadable(f"the settings in {self.path} are invalid; nothing was changed. "
                                 "Fix them or restore a money.json.bak-* copy beside it.")
        return {"tailnetHost": (host or "").strip().lower() or None,
                "workCheckpoints": [{"month": c["month"], "target": c["target"], "text": str(c.get("text") or "")} for c in cps]}
    def load_all(self):
        try:
            return json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}
        except ValueError as e:
            raise DataUnreadable(f"the data file {self.path} is unreadable ({e}); nothing was changed. "
                                 "Restore a money.json.bak-* copy beside it.") from None

    def money(self):
        m = self.load_all().get(AREA, {})
        full = empty_money()
        full.update(m)
        return migrate(full)

    def rge(self):
        """The RG&E area: {"bills": [...], "unreadable": [...]} (see rge.py)."""
        r = self.load_all().get("rge") or {}
        return {"bills": list(r.get("bills") or []), "unreadable": list(r.get("unreadable") or [])}

    def rge_import(self, bills, unreadable):
        """Add or replace bills by id (the statement date); the unreadable list is the latest run's."""
        with self.lock:
            cur = self.rge()
            by = {b["id"]: b for b in cur["bills"]}
            by.update({b["id"]: b for b in bills})
            out = {"bills": sorted(by.values(), key=lambda b: b["id"]), "unreadable": list(unreadable)}
            self.save_area("rge", out)
            return out

    # ---- the Plan page: planned payments under their own top-level key "plan" (see plan.py) ----
    def _check_plan(self, r):
        """The plan block must have the shape the page and the sums rely on, else DataUnreadable (a 500 with words,
        nothing written)."""
        def num(v, null=False):
            return (v is None and null) or (isinstance(v, (int, float)) and not isinstance(v, bool))
        pays = r.get("payments", []) if isinstance(r, dict) else None
        ok = (isinstance(r, dict) and num(r.get("houseFund", 0)) and num(r.get("floor", 0)) and num(r.get("checking"), True)
              and isinstance(pays, list) and all(
                  isinstance(p, dict) and isinstance(p.get("id"), str) and isinstance(p.get("name"), str)
                  and num(p.get("amount")) and isinstance(p.get("due"), str) for p in pays))
        if not ok:
            raise DataUnreadable(f"the plan in {self.path} is invalid; nothing was changed. "
                                 "Fix it or restore a money.json.bak-* copy beside it.")

    def plan(self):
        """{"houseFund", "floor", "payments": [{id, name, amount, due, paid, account}]}, sorted. A file with no plan block
        shows an empty plan (nothing written until the first change); a malformed block is DataUnreadable."""
        r = self.load_all().get("plan")
        if r is None:
            r = {"houseFund": 0, "floor": 0, "payments": []}
        self._check_plan(r)
        pays = sorted(({"paid": False, "account": "", **p} for p in r.get("payments") or []), key=plan_mod.sort_key)
        return {"houseFund": r.get("houseFund", 0), "floor": r.get("floor", 0), "checking": r.get("checking"),
                "updated": r.get("updated"), "payments": pays}

    def plan_upsert(self, obj):
        with self.lock:
            cur = self.plan()
            rows = cur["payments"]
            obj = dict(obj)
            if obj.pop("_patch", False):
                old = next((r for r in rows if r["id"] == obj.get("id")), None)
                if old is None:
                    raise NotFound("unknown payment")
                obj = {**old, **obj}
            name = str(obj.get("name") or "").strip()
            if not name:
                raise Invalid("name: required")
            amount = round(number(obj.get("amount"), "amount"), 2)
            if amount < 0:
                raise Invalid("amount: must not be negative")
            check_date(obj.get("due"), "due date")
            acct = str(obj.get("account") or "")
            if acct and not any(a["id"] == acct for a in self.money()["accounts"]):
                raise Invalid("account: unknown")
            paid = bool(obj.get("paid"))
            paid_on = str(obj.get("paidOn") or "") if paid else ""  # an unpaid payment has no paid date
            if paid_on:
                check_date(paid_on, "paid date")
            elif paid:
                paid_on = today().isoformat()
            ids = [r["id"] for r in rows]
            row = {"id": obj.get("id") if obj.get("id") in ids else slug(name, set(ids)), "name": name, "amount": amount,
                   "due": obj["due"], "paid": paid, "paidOn": paid_on, "account": acct}
            if row["id"] in ids:
                rows[ids.index(row["id"])] = row
            else:
                rows.append(row)
            self.save_area("plan", cur)
            return row

    def plan_delete(self, pid):
        with self.lock:
            cur = self.plan()
            if not any(r["id"] == pid for r in cur["payments"]):
                raise NotFound("unknown payment")
            cur["payments"] = [r for r in cur["payments"] if r["id"] != pid]
            self.save_area("plan", cur)

    def plan_settings(self, obj):
        with self.lock:
            cur = self.plan()
            for k, what in (("houseFund", "house fund"), ("floor", "floor")):
                if k in obj:
                    n = round(number(obj[k], what), 2)
                    if n < 0:
                        raise Invalid(f"{what}: must not be negative")
                    cur[k] = n
            if "checking" in obj:  # "" or null = not entered
                c = obj["checking"]
                cur["checking"] = None if c is None or c == "" else round(number(c, "checking"), 2)
            cur["updated"] = datetime.now().strftime("%Y-%m-%dT%H:%M")
            self.save_area("plan", cur)
            return {"houseFund": cur["houseFund"], "floor": cur["floor"], "checking": cur.get("checking"),
                    "updated": cur["updated"]}

    KEEP_BACKUPS = 14
    KEEP_WEEKS = 8
    KEEP_STAMPED = 5

    def daily_backup(self):
        """Before the first write of each day copy the file to money.json.bak-YYYYMMDD; keep the last 14 of those."""
        if not self.path.exists():
            return
        dest = self.path.with_name(self.path.name + datetime.now().strftime(".bak-%Y%m%d"))
        if not dest.exists():
            shutil.copy2(self.path, dest)
        pre = len(self.path.name) + 5
        daily = sorted(p for p in self.path.parent.glob(self.path.name + ".bak-*") if re.fullmatch(r"\d{8}", p.name[pre:]))
        keep = set(daily[-self.KEEP_BACKUPS:])
        weeks = {}  # the newest copy of each of the last 8 weeks
        for p in daily:
            d = datetime.strptime(p.name[pre:], "%Y%m%d").isocalendar()
            weeks[(d[0], d[1])] = p
        keep.update(p for _, p in sorted(weeks.items())[-self.KEEP_WEEKS:])
        for old in daily:
            if old not in keep:
                old.unlink(missing_ok=True)
        stamped = sorted(self.path.parent.glob(self.path.name + ".bak-*-*"))  # the copies made before an upgrade
        for old in stamped[:-self.KEEP_STAMPED]:
            old.unlink(missing_ok=True)

    def tidy_folder(self):
        """On start: the data folder is private (700); temp files left by a crashed save, older than a day, are removed."""
        try:
            if self.path.parent.exists():
                os.chmod(self.path.parent, 0o700)
                for t in self.path.parent.glob(".money-*.tmp"):
                    if time.time() - t.stat().st_mtime > 86400:
                        t.unlink(missing_ok=True)
        except OSError:
            pass

    def save_money(self, money):
        self.save_area(AREA, money)

    def save_area(self, key, value):
        """Write one top-level area of the file ("money", "rge"), leaving the other areas as they are."""
        self.save_areas({key: value})

    def save_areas(self, areas):
        """Write several top-level areas in one save. A file written by this version always has a "settings" key (even
        empty), which is how a new file is told apart from an old one that still needs the one-time upgrade."""
        with self.lock:
            allv = self.load_all()
            if self.path.exists() and is_old(allv.get(AREA, {})):  # the first write to an old file keeps a copy
                shutil.copy2(self.path, self.path.with_name(
                    self.path.name + datetime.now().strftime(".bak-%Y%m%d-%H%M%S")))
            if not (self.path.exists() and is_old(allv.get(AREA, {}))):  # (an old file already got its own copy above)
                self.daily_backup()
            allv.update(areas)
            allv.setdefault("settings", {})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".money-", suffix=".tmp")
            try:
                with os.fdopen(fd, "w") as f:
                    json.dump(allv, f, indent=1, ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self.path)
                dfd = os.open(self.path.parent, os.O_RDONLY)  # make the rename itself survive a power cut
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise

    # ---- edits (each validates, then saves) ----
    def upsert(self, coll, obj, scenario=None):
        """Add or replace one row. With a scenario, an item goes into that scenario only (never the profile);
        categories and accounts are shared, so a scenario makes no difference to them."""
        if coll not in COLLECTIONS:
            raise Invalid("unknown collection")
        with self.lock:
            m = self.money()
            sc = self.scenario_of(m, scenario) if coll == "items" and scenario else None
            rows = sc["items"] if sc else m[coll]
            obj = dict(obj)
            if obj.pop("_patch", False):  # a partial save: only the fields that changed, merged onto the current row
                cur = next((r for r in rows if r["id"] == obj.get("id")), None)
                if cur is None and sc:  # a plan item the scenario has not taken over yet
                    cur = next((r for r in m["items"] if r["id"] == obj.get("id")), None)
                if cur is None:
                    raise NotFound("unknown " + {"items": "item", "categories": "category", "accounts": "account"}.get(coll, "row"))
                obj = {**cur, **obj}
            obj = CLEAN[coll](obj, m)
            ids = [r["id"] for r in rows]
            if obj.get("id") in ids:
                rows[ids.index(obj["id"])] = obj
            else:
                want = obj.get("id")
                if sc and want in {i["id"] for i in m["items"]}:
                    obj["id"] = want  # a plan item taken over by the scenario keeps its id
                else:  # a new id never clashes with the plan's or any scenario's
                    taken = set(ids) | {i["id"] for i in all_items(m)} if coll == "items" else set(ids)
                    obj["id"] = slug(want or obj["name"], taken)
                rows.append(obj)
            self.save_money(m)
            return obj

    def delete(self, coll, id_, scenario=None):
        if coll not in COLLECTIONS:
            raise Invalid("unknown collection")
        with self.lock:
            m = self.money()
            if coll == "items" and scenario:
                sc = self.scenario_of(m, scenario)
                if not any(r["id"] == id_ for r in sc["items"]):
                    raise NotFound("unknown item")
                sc["items"] = [r for r in sc["items"] if r["id"] != id_]
                self.save_money(m)
                return
            if not any(r["id"] == id_ for r in m[coll]):
                raise NotFound("unknown " + {"items": "item", "categories": "category", "accounts": "account"}[coll])
            if coll == "categories" and any(i.get("category") == id_ for i in all_items(m) + m["actuals"]):
                raise Conflict("this category is still used by an item or a transaction")
            if coll == "accounts" and any(id_ in (i.get("account"), i.get("to")) for i in all_items(m)):
                raise Conflict("this account is still used by an item")
            if coll == "accounts" and any(a["account"] == id_ for a in m["actuals"]):
                raise Conflict("this account still has transactions")
            if coll == "accounts" and any(p.get("account") == id_ for p in self.plan()["payments"]):
                raise Conflict("this account is still used by a planned payment")
            m[coll] = [r for r in m[coll] if r["id"] != id_]
            self.save_money(m)

    # ---- scenarios: what-if copies of the plan that take over from a date ----
    @staticmethod
    def scenario_of(m, sid):
        sc = find_scenario(m, sid)
        if sc is None:
            raise NotFound("unknown scenario")
        return sc

    @staticmethod
    def _scenario_fields(name, frm):
        name = str(name or "").strip()
        if not name:
            raise Invalid("scenario: a name is needed")
        check_date(frm, "scenario start date")
        return name, frm

    def scenario_create(self, name, frm, copy_of=None, created=None, items=None):
        """A new scenario holding a copy of the plan's items, or of another scenario's (copy_of = its id). With `items`
        (a reviewed draft from a real month, see draft.py) it holds exactly those, each checked like any item; one that
        carries a plan item's id keeps it, a new one gets a fresh id. The plan itself is not touched."""
        name, frm = self._scenario_fields(name, frm)
        with self.lock:
            m = self.money()
            if items is not None:
                if not isinstance(items, list):
                    raise Invalid("scenario: items must be a list")
                plan_ids, taken, src = {i["id"] for i in m["items"]}, {i["id"] for i in all_items(m)}, []
                for raw in items:
                    it = clean_item(dict(raw), m)
                    want = it.get("id")
                    if want not in plan_ids or want in {x["id"] for x in src}:
                        it["id"] = slug(want or it["name"], taken | {x["id"] for x in src})
                    src.append(it)
            else:
                src = self.scenario_of(m, copy_of)["items"] if copy_of else m["items"]
            sc = {"id": slug(name, {s["id"] for s in m["scenarios"]}), "name": name, "from": frm,
                  "created": created or today().isoformat(), "items": copy.deepcopy(src)}
            m["scenarios"].append(sc)
            self.save_money(m)
            return sc

    def scenario_update(self, sid, patch):
        """Rename it and/or change its start date. Its items stay as they are."""
        with self.lock:
            m = self.money()
            sc = self.scenario_of(m, sid)
            name, frm = self._scenario_fields(patch.get("name", sc["name"]), patch.get("from", sc["from"]))
            sc["name"], sc["from"] = name, frm
            self.save_money(m)
            return sc

    def scenario_duplicate(self, sid, name, frm=None, created=None):
        """"Save as": a new scenario with the same items (and, unless told otherwise, the same start date)."""
        with self.lock:
            src = self.scenario_of(self.money(), sid)
            return self.scenario_create(name, frm or src["from"], copy_of=sid, created=created)

    def scenario_delete(self, sid):
        with self.lock:
            m = self.money()
            self.scenario_of(m, sid)
            m["scenarios"] = [s for s in m["scenarios"] if s["id"] != sid]
            self.save_money(m)

    # ---- actuals: what really happened (statements imported, cash typed in) ----
    def actual_upsert(self, obj):
        """Add or replace one transaction (manual unless it is an edit of an imported one)."""
        with self.lock:
            m = self.money()
            obj = clean_actual(dict(obj), m)
            rows = m["actuals"]
            ids = [r["id"] for r in rows]
            if obj.get("id") in ids:
                old = rows[ids.index(obj["id"])]
                obj["source"] = old["source"]  # an edited imported row stays in its batch, so Undo still removes it
                if old["source"] != "manual":
                    obj["fp"] = old["fp"]  # ...and keeps its fingerprint, so re-importing the statement skips it
                rows[ids.index(obj["id"])] = obj
            else:
                obj["id"] = new_id("a-", set(ids))
                obj["source"] = "manual"
                rows.append(obj)
            self.save_money(m)
            return obj

    def actual_delete(self, id_):
        with self.lock:
            m = self.money()
            if not any(r["id"] == id_ for r in m["actuals"]):
                raise NotFound("unknown transaction")
            m["actuals"] = [r for r in m["actuals"] if r["id"] != id_]
            self.save_money(m)

    def import_actuals(self, payload, account=None, source=None, file=None, dry_run=False, now=None):
        """Import a statement: payload is the JSON shape in docs/actuals-format.md. Rows whose fingerprint is
        already stored are skipped, but identical rows inside one file are all kept (counted against what is stored,
        so a re-import adds nothing). Nothing is saved when any row is bad, or on a dry run."""
        with self.lock:
            m = self.money()
            try:
                acct, batch, rows, unknown, zero, warnings, details = prepare(m, payload, account, source, file)
            except BadImport as e:
                raise Invalid(str(e)) from None
            have = {}
            for r in m["actuals"]:
                have[r["fp"]] = have.get(r["fp"], 0) + 1
            add, skipped = [], 0
            for r in rows:
                if have.get(r["fp"], 0) > 0:
                    have[r["fp"]] -= 1
                    skipped += 1
                else:
                    add.append(r)
            res = {"account": acct, "total": len(rows), "added": len(add), "skipped": skipped, "zeroSkipped": zero,
                   "unknownCategories": unknown, "warnings": warnings, "warningDetails": details, "dryRun": bool(dry_run), "batch": None}
            # nothing new: a batch is still recorded when it carries a statement end (covered-through and the
            # re-anchor offer follow it); a count-0 batch has no rows to undo
            if dry_run or (not add and not batch.get("statementEnd")):
                return res
            now = now or datetime.now()
            bid = slug("imp-" + now.strftime("%Y%m%d-%H%M%S"), {b["id"] for b in m["imports"]})
            taken = {r["id"] for r in m["actuals"]}
            for r in add:
                r["id"] = new_id("a-", taken)
                taken.add(r["id"])
                r["source"] = bid
            m["actuals"].extend(add)
            dates = [r["date"] for r in add] or [batch["statementEnd"]]
            m["imports"].append({"id": bid, "at": now.isoformat(timespec="seconds"), **batch, "count": len(add),
                                 "from": min(dates), "to": max(dates)})
            self.save_money(m)
            res["batch"] = bid
            return res

    def import_csv(self, text, account, source=None, file=None, dry_run=False, now=None, date_order=None):
        try:
            payload = parse_csv(text, date_order)
        except BadImport as e:
            raise Invalid(str(e)) from None
        return self.import_actuals(payload, account=account, source=source, file=file, dry_run=dry_run, now=now)

    def import_delete(self, bid):
        """Undo an import: removes the batch and the rows it added."""
        with self.lock:
            m = self.money()
            if not any(b["id"] == bid for b in m["imports"]):
                raise NotFound("unknown import")
            n = len([r for r in m["actuals"] if r["source"] == bid])
            m["actuals"] = [r for r in m["actuals"] if r["source"] != bid]
            m["imports"] = [b for b in m["imports"] if b["id"] != bid]
            self.save_money(m)
            return {"removed": n}

    def set_goals(self, g):
        with self.lock:
            m = self.money()
            g = {**m["goals"], **g}  # only the fields sent change; the rest stay as saved
            m["goals"] = {"monthly": max(0.0, number(g.get("monthly") or 0, "monthly goal")),
                          "saveTarget": max(0.0, number(g.get("saveTarget") or 0, "savings goal")),
                          "saveLabel": str(g.get("saveLabel") or "")}
            self.save_money(m)
            return m["goals"]

    def set_work_category(self, category):
        """Pick the category whose deposits count as work income ("" = back to the default, the category named Work)."""
        with self.lock:
            m = self.money()
            if category and not any(c["id"] == category for c in m["categories"]):
                raise Invalid("work income: no such category")
            if category:
                m["workIncome"] = {"category": category}
            else:
                m.pop("workIncome", None)
            self.save_money(m)
            return {"category": category or None}

    def import_file(self, src, replace=False):
        """Load categories/accounts/items/goals from a seed file. Refuses to overwrite existing data."""
        seed = json.loads(Path(src).expanduser().read_text())
        with self.lock:
            if has_money(self.money()) and not replace:
                raise Conflict("there is already data; use --replace to overwrite it")
            m = empty_money()
            if self.path.exists() and has_money(self.money()):  # --replace: keep the old file next to it
                shutil.copy2(self.path, self.path.with_name(
                    self.path.name + datetime.now().strftime(".bak-%Y%m%d-%H%M%S")))
            m["categories"] = give_ids([CLEAN["categories"](dict(c), m) for c in seed.get("categories", [])])
            m["accounts"] = give_ids([CLEAN["accounts"](dict(a, order=a.get("order", i)), m)
                                      for i, a in enumerate(seed.get("accounts", []))])
            m["items"] = give_ids([CLEAN["items"](dict(i), m) for i in seed.get("items", [])])
            m["goals"].update({k: v for k, v in seed.get("goals", {}).items() if k in GOAL_KEYS or k == "savings"})
            migrate(m)
            self.save_money(m)
            return {k: len(m[k]) for k in COLLECTIONS}


def give_ids(rows):
    """Rows from a seed file may come without an id (the page would then crash on them): name them like upsert does,
    and make a repeated id unique."""
    taken = set()
    for r in rows:
        r["id"] = r["id"] if r.get("id") and r["id"] not in taken else slug(r.get("id") or r["name"], taken)
        taken.add(r["id"])
    return rows


def new_id(prefix, taken):
    while True:
        i = prefix + uuid.uuid4().hex[:10]
        if i not in taken:
            return i


def clean_actual(o, m):
    check_date(o.get("date"), "date")
    amount = round(number(o.get("amount"), "amount"), 2)
    if amount == 0:
        raise Invalid("amount: must not be zero (use a minus for money out)")
    acc = o.get("account") or ""
    if acc not in {a["id"] for a in m["accounts"]}:
        raise Invalid("account: unknown")
    cat = o.get("category") or ""
    if cat and cat not in {c["id"] for c in m["categories"]}:
        raise Invalid("category: unknown")
    desc = " ".join(str(o.get("description") or "").split())
    if not desc:
        raise Invalid("description: needed")
    out = {"date": o["date"], "amount": amount, "account": acc, "description": desc, "category": cat,
           "source": "manual", "fp": fingerprint(acc, o["date"], amount, desc), "note": str(o.get("note") or "")}
    if o.get("transfer"):
        out["transfer"] = True  # "this is a transfer": covers a pair whose other side is not imported
    if o.get("id"):
        out["id"] = str(o["id"])
    return out


def clean_category(o, m):
    name = str(o.get("name", "")).strip()
    if not name:
        raise Invalid("category: a name is needed")
    color = str(o.get("color", "#888888"))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise Invalid("category: color must look like #aabbcc")
    out = {"name": name, "color": color}
    if o.get("id"):
        out["id"] = str(o["id"])
    return out


def clean_account(o, m):
    name = str(o.get("name", "")).strip()
    if not name:
        raise Invalid("account: a name is needed")
    kind = o.get("kind", "checking")
    kind = "checking" if kind == "cash" else kind
    if kind not in KINDS:
        raise Invalid("account: kind must be checking, savings, credit or snap")
    if kind == "snap" and o.get("id") and any(i.get("kind") == "transfer" and o["id"] in (i.get("account"), i.get("to"))
                                              for i in all_items(m)):
        raise Invalid("account: a transfer uses this account, so it cannot be SNAP")
    asof = o.get("asOf") or today().isoformat()
    check_date(asof, "account updated date")
    out = {"name": name, "kind": kind, "balance": round(number(o.get("balance", 0), "balance"), 2), "asOf": asof,
           "group": str(o.get("group") or "").strip() or DEFAULT_GROUP, "inOnly": bool(o.get("inOnly")),
           "order": int(number(o.get("order", len(m["accounts"])), "order"))}
    if o.get("id"):
        out["id"] = str(o["id"])
    return out


def clean_item(o, m):
    name = str(o.get("name", "")).strip()
    if not name:
        raise Invalid("item: a name is needed")
    if o.get("kind") not in ITEM_KINDS:
        raise Invalid("item: kind must be deposit, bill or transfer")
    amount = round(number(o.get("amount"), "amount"), 2)  # whole cents, so sums and the shown numbers agree
    if amount < 0 or (o["kind"] == "transfer" and amount == 0):
        raise Invalid("amount: must be positive" if o["kind"] == "transfer" else "amount: must not be negative")
    check_date(o.get("start"), "first date")
    if o["start"] < MIN_START:
        raise Invalid(f"first date: must be {MIN_START} or later")
    rep = o.get("repeat", "once")
    if rep not in REPEATS:
        raise Invalid("repeat: unknown")
    end = o.get("end") or None
    if end:
        check_date(end, "end date")
        if end < o["start"]:
            raise Invalid("end date: must not be before the first date")
    cat = o.get("category") or ""
    if cat and cat not in {c["id"] for c in m["categories"]}:
        raise Invalid("category: unknown")
    acc = o.get("account") or ""
    if acc and acc not in {a["id"] for a in m["accounts"]}:
        raise Invalid("account: unknown")
    to = o.get("to") or ""
    if o["kind"] == "transfer":
        kinds = {a["id"]: ("checking" if a.get("kind") == "cash" else a.get("kind")) for a in m["accounts"]}
        if not acc or not to:
            raise Invalid("transfer: a From and a To account are needed")
        if acc not in kinds or to not in kinds:
            raise Invalid("transfer: unknown account")
        if acc == to:
            raise Invalid("transfer: From and To must be different accounts")
        if "snap" in (kinds[acc], kinds[to]):
            raise Invalid("transfer: SNAP accounts cannot be part of a transfer")
        cat = ""
    out = {"kind": o["kind"], "name": name, "amount": amount, "start": o["start"], "repeat": rep,
           "category": cat, "account": acc, "note": str(o.get("note", "")),
           "goal": bool(o.get("goal")) and o["kind"] == "deposit"}
    if o["kind"] == "transfer":
        out["to"] = to
    if end:
        out["end"] = end
    if o.get("id"):
        out["id"] = str(o["id"])
    return out


CLEAN = {"categories": clean_category, "accounts": clean_account, "items": clean_item}
