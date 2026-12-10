"""ONE-TIME UPGRADE DATA. Before 2026-12-10 the plan seed (the December payments), the phone hostname and the 2027 income
checkpoints were written into the code. `Store` copies them into the user's own data file the first time it loads an old
file (one without a "settings" key), through the normal locked save with the daily backup first. After that the data file
is the only place they live, and new files start empty. Delete this module once that upgrade has run on the live file
(and drop the call in `Store._upgrade`)."""

PLAN = {"houseFund": 3255, "floor": 2000, "payments": [
    {"id": "windshield", "name": "Windshield", "amount": 290, "due": "2026-12-10", "paid": False, "account": ""},
    {"id": "rg-e", "name": "RG&E", "amount": 141.98, "due": "2026-12-18", "paid": False, "account": ""},
    {"id": "algoviewz-close", "name": "AlgoViewz close", "amount": 620, "due": "2026-12-31", "paid": False, "account": ""},
    {"id": "credit-card", "name": "Credit card", "amount": 35, "due": "2026-12-31", "paid": False, "account": ""}]}

SETTINGS = {"tailnetHost": "xps-1.tail9babd7.ts.net", "workCheckpoints": [
    {"month": "2027-03", "target": 1000, "text": "$1,000 a month, every month of Q1"},
    {"month": "2027-06", "target": 2000, "text": "about $2,000 a month"},
    {"month": "2027-09", "target": 3000, "text": "$3,000 a month, 3 months running"},
    {"month": "2027-12", "target": 4200, "text": "about $4,200 a month ($50k a year)"}]}
