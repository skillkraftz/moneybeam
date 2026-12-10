"""RG&E bills: read the text of a bill (pdftotext -layout) into one row per bill, flag what could not be read, and mark
months whose usage looks odd. Pure functions plus the folder reader; the rows live in the data file under the key "rge"
(see Store.rge), never in the repo."""
import re
import subprocess
from datetime import date, datetime
from pathlib import Path

MONEY = r"(-?\s*\$?\s*-?[\d,]*\d\.\d\d)"
DATE = r"(\d\d)/(\d\d)/(\d\d)"
ANOMALY_FACTOR = 1.5


def _money(s):
    return float(re.sub(r"[\s$,]", "", s))


def _find(pattern, text, flags=re.I | re.M):
    m = re.search(pattern, text, flags)
    return m


def _date(m, i=1):
    return date(2000 + int(m.group(i + 2)), int(m.group(i)), int(m.group(i + 1))).isoformat()


def _section(text, start, end):
    """The part of the text from the line matching start up to the line matching end (or the end of the text)."""
    a = re.search(start, text, re.M)
    if not a:
        return ""
    b = re.search(end, text[a.end():], re.M) if end else None
    return text[a.start():a.end() + b.start()] if b else text[a.start():]


def parse_bill(text, file):
    """One bill's numbers, or None when the text is not an RG&E bill (no statement date). Numbers that could not be read are
    None and named in `flags`; `notes` are things worth knowing that are not errors."""
    m = _find(r"Statement Date:\s+([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})", text)
    if not m:
        return None
    flags, notes = [], []
    try:
        bill_date = datetime.strptime(f"{m.group(1)[:3]} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
    except ValueError:
        return None
    b = {"id": bill_date, "file": file, "billDate": bill_date}

    def num(key, label, pattern, required=True, default=None, abs_=False):
        mm = _find(pattern, text)
        if mm:
            v = _money(mm.group(1))
            b[key] = abs(v) if abs_ else v
        else:
            b[key] = default
            if required:
                flags.append(f"could not read {label}")
    elec_part = _section(text, r"Electricity Service -", r"^\s*Gas Service -|Total Energy Charges")
    gas_part = _section(text, r"Gas Service -", r"Total Energy Charges")
    has_elec, has_gas = bool(elec_part), bool(gas_part)

    num("total", "the amount due", r"(?:Amount Due:|Payment due upon receipt\.)\s*" + MONEY)
    num("pastDue", "the past due (balance forward)", r"^Balance forward\s+" + MONEY)
    num("payments", "the payments", r"^Payments? received(?: as of \d\d/\d\d/\d\d)?\s+" + MONEY, required=False, default=0, abs_=True)
    num("adjustments", "the adjustments", r"^Total adjustments\s+" + MONEY, required=False, default=0)

    # the usage period (electric first, gas when there is no electric)
    per = _find(r"Service from:\s*" + DATE + r"\s*-\s*" + DATE, elec_part or gas_part or text)
    if per:
        b["periodStart"], b["periodEnd"] = _date(per, 1), _date(per, 4)
        b["month"] = b["periodEnd"][:7]
    else:
        b["periodStart"] = b["periodEnd"] = None
        b["month"] = bill_date[:7]
        flags.append("could not read the service period")

    def meters(part):
        """The meter lines of a section: [(type of this read, type of the earlier read, billed usage, "kwh" or "ccf")]."""
        pat = (r"^\s*\d{4,}\s+\d\d/\d\d/\d\d\s+\d+\s*(?P<cur>[A-Z])?\s+\d\d/\d\d/\d\d\s+\d+\s*(?P<prev>[A-Z])?\s+-?\d+\s+"
               r"(?P<used>-?[\d.]+)\s*(?P<unit>kwh|ccf)\b")
        return [(m.group("cur"), m.group("prev"), float(m.group("used")), m.group("unit").lower()) for m in re.finditer(pat, part, re.I | re.M)]
    # electric
    if has_elec:
        mt = meters(elec_part)
        dl = _find(r"^Delivery charge\s+([\d,.]+)\s*kwh", elec_part)
        from_meters = sum(u for _, _, u, unit in mt if unit == "kwh") if mt else None
        from_line = float(dl.group(1).replace(",", "")) if dl else None
        b["kwh"] = from_line if from_line is not None else from_meters
        if b["kwh"] is None:
            flags.append("could not read the kWh")
        elif from_line is not None and from_meters is not None and abs(from_line - from_meters) > 1:
            flags.append(f"kWh: meter lines say {from_meters:g}, the delivery charge says {from_line:g} (used the delivery charge)")
        if b["kwh"] is not None:
            b["kwh"] = int(b["kwh"]) if float(b["kwh"]).is_integer() else b["kwh"]
        e = _find(r"^Total Electricity Cost\s+" + MONEY, elec_part)
        b["electric"] = _money(e.group(1)) if e else None
        if not e:
            flags.append("could not read the electric cost")
        c = re.findall(r"^Energy assistance credit\s+" + MONEY, elec_part, re.I | re.M)
        elec_credit = sum(abs(_money(x)) for x in c)
    else:
        b["kwh"], b["electric"], elec_credit = 0, 0.0, 0.0
    # gas
    if has_gas:
        t = _find(r"^Natural gas used \(therm\)\s+([\d,.]+)", gas_part)
        if t:
            b["therms"] = float(t.group(1).replace(",", ""))
        else:
            mt = [u for _, _, u, unit in meters(gas_part) if unit == "ccf"]
            f = _find(r"Energy content factor\s+x?\s*([\d.]+)", gas_part)
            if mt and f:
                b["therms"] = round(sum(mt) * float(f.group(1)), 1)
                notes.append("therms worked out from ccf")
            else:
                b["therms"] = None
                flags.append("could not read the therms")
        if any(cur == "A" and prev == "E" for cur, prev, _, unit in meters(gas_part) if unit == "ccf"):
            notes.append("gas: an actual read after an estimate, so this month catches up")
        g = _find(r"^Total Natural Gas Cost\s+" + MONEY, gas_part)
        b["gas"] = _money(g.group(1)) if g else None
        if not g:
            flags.append("could not read the gas cost")
        c = re.findall(r"^Energy assistance credit\s+" + MONEY, gas_part, re.I | re.M)
        gas_credit = sum(abs(_money(x)) for x in c)
    else:
        b["therms"], b["gas"], gas_credit = 0, 0.0, 0.0
    b["credits"] = round(elec_credit + gas_credit, 2)
    if not has_elec and not has_gas:
        flags.append("no electricity or gas section found")
    if b["electric"] is not None and b["gas"] is not None:
        tot = _find(r"^Total Energy Charges\s+" + MONEY, text)
        if tot and abs(b["electric"] + b["gas"] - _money(tot.group(1))) > 0.02:
            flags.append(f"electric + gas (${b['electric'] + b['gas']:.2f}) is not the bill's energy total (${_money(tot.group(1)):.2f})")
    b["flags"], b["notes"] = flags, notes
    return b


def annotate(bills):
    """The bills in month order, each with `anomaly`: the list of "kwh" / "therms" when that month is more than 1.5x the average
    of its neighbours (the month before and the month after; the first and last have one). Missing numbers never flag."""
    rows = sorted((dict(b) for b in bills), key=lambda r: (r["month"], r["id"]))
    for i, r in enumerate(rows):
        r["anomaly"] = []
        near = [rows[j] for j in (i - 1, i + 1) if 0 <= j < len(rows)]
        for key in ("kwh", "therms"):
            others = [n[key] for n in near if n.get(key)]
            if r.get(key) and others and r[key] > ANOMALY_FACTOR * (sum(others) / len(others)):
                r["anomaly"].append(key)
    return rows


def latest(bills):
    """The newest bill's past due and amount due (a small dict), or None."""
    if not bills:
        return None
    b = max(bills, key=lambda r: r["billDate"])
    return {k: b.get(k) for k in ("id", "month", "billDate", "pastDue", "total", "payments")}


def pdf_text(path):
    try:
        p = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise RuntimeError("pdftotext is not installed (the poppler-utils package)") from None
    if p.returncode != 0:
        raise ValueError(f"pdftotext failed: {p.stderr.strip() or p.returncode}")
    return p.stdout


def read_folder(folder):
    """-> (bills, unreadable): every .pdf (through pdftotext) and .txt (already text) in the folder, one level deep."""
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise ValueError(f"{folder} is not a folder")
    bills, bad = [], []
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() not in (".pdf", ".txt"):
            continue
        try:
            text = pdf_text(p) if p.suffix.lower() == ".pdf" else p.read_text(errors="replace")
        except (OSError, ValueError) as e:
            bad.append({"file": p.name, "why": str(e)})
            continue
        b = parse_bill(text, p.name)
        if b is None:
            bad.append({"file": p.name, "why": "not an RG&E bill (no statement date found)"})
        else:
            bills.append(b)
    return bills, bad
