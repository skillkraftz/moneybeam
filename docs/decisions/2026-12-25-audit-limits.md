---
id: 2026-12-25-audit-limits
status: implemented
topic: web safety and honest labels
prs: []
---
# Request limits, Host check on reads, honest labels (12-25 audit)

## Decision
- Bodies over 5 MB answer 413; a negative or non-numeric Content-Length answers 400.
- The Host check (localhost or the settings tailnet name) now applies to GET too (DNS rebinding); the Origin and content-type checks stay on writes.
- The accounts footer says "as of DATE" when an account's balance date is before today; the balance field says "balance after today's bills" (math unchanged).
- A transfer to a card larger than what it owes is a warning (`type: overpay`), never a block.
- Backups: last 14 days + newest of each of the last 8 weeks + 5 newest pre-upgrade stamped copies. On start the data folder is chmod 700 and `.money-*.tmp` older than a day are removed.

## Why
Andy plans real money from January; the tailnet must not bloat or read the file, and the page must not claim more than it computes.

## Rejected
A login (the tailnet is the protection); changing the asOf-day math.
