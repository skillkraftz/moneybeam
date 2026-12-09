---
id: 2026-12-09-audit-smaller-items
status: implemented
topic: data safety
prs: []
---
# The 12-09 audit's smaller items

## Decision
- Every read-modify-write holds `Store.lock`, now an in-process RLock plus `flock` on `money.json.lock`.
- Editing an imported transaction keeps its fingerprint, so re-importing the statement skips it.
- A corrupt `money.json` raises `DataUnreadable` (HTTP 500, plain words); writes still refuse.
- `__version__` adds the git short sha at load time; the directory is fsynced after the rename.
- README gained `/spend` and Work income; the import docs no longer contradict themselves.

## Why
Each could lose data or mislead (double-counted balances, wrong error, no way to see a stale service).

## Rejected
- Nagging when balances are old, and importing real data: product features, not fixes.
- Auto-restarting the service on update: out of scope.
