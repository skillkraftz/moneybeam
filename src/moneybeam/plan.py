"""The Plan page: a short list of planned payments and how much of the house fund is left once the unpaid ones are
paid, against a floor. Pure functions; the rows live in the data file under the key "plan" (see Store.plan)."""
SEED = {"houseFund": 3255, "floor": 2000, "payments": [
    {"name": "Windshield", "amount": 290, "due": "2026-12-10"},
    {"name": "RG&E", "amount": 141.98, "due": "2026-12-18"},
    {"name": "AlgoViewz close", "amount": 620, "due": "2026-12-31"},
    {"name": "Credit card", "amount": 35, "due": "2026-12-31"}]}
AMBER = 250  # within this much above the floor is amber


def status(left, floor):
    """green above floor + 250, amber from the floor up to that, red below the floor."""
    if left < floor:
        return "red"
    return "amber" if left <= floor + AMBER else "green"


def summary(plan, accounts):
    unpaid = round(sum(p["amount"] for p in plan["payments"] if not p["paid"]), 2)
    chk = plan.get("checking")  # typed on the page; None = not entered, and then it is not part of "left"
    left = round(plan["houseFund"] + (chk or 0) - unpaid, 2)
    return {"houseFund": plan["houseFund"], "floor": plan["floor"], "unpaid": unpaid, "left": left,
            "room": round(left - plan["floor"], 2), "status": status(left, plan["floor"]),
            "checking": chk, "now": round(plan["houseFund"] + (chk or 0), 2),
            "unpaidCount": sum(1 for p in plan["payments"] if not p["paid"]), "allPaid": unpaid == 0}


def sort_key(p):
    return (p["paid"], p["due"], p["name"])

