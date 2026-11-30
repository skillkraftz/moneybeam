---
id: 2026-11-30-money-calendar-v1
status: superseded
collapsed_into: 2026-11-30-reference-page-port
prs: []
topic: moneybeam
---
# Money calendar v1: stdlib server, one static page, one JSON file outside the repo

- **Decision:** a stdlib HTTP server + JSON API on 127.0.0.1:3120 (systemd user service, like daybeam), one vanilla-JS page, no build step. All numbers come from `~/.local/share/moneybeam/money.json` (atomic writes; top-level key `money`, other areas get their own key later). The server computes repeats, projection and sums (`model.py`); the page only draws. "Keep on hand" = cash at the end of yesterday minus the lowest projected end-of-day cash in the next 12 months (0 if cash never falls). Account balances count from their "updated" day; later entries move them.
- **Why:** simplest thing that works, the same shape as daybeam, and the user's numbers never enter the repo (import takes a seed file path and refuses to overwrite).
- **Rejected:** a framework or build step; keeping data in the repo; computing the projection in the browser (untestable).
