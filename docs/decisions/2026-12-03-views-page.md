---
id: 2026-12-03-views-page
status: implemented
supersedes: []
prs: []
topic: moneybeam
---
# A Views page: charts over months

- **Decision:** a second page at `/views` (`ui/views.html`, vanilla JS, hand-written SVG, no library) with a Calendar / Views nav on both pages. Group and scenario pickers share the calendar's localStorage keys (`moneybeam-group`, `moneybeam-scenario`); the month range (6 / 12 / 24) is `moneybeam-views-months`. The numbers come from pure functions in `src/moneybeam/views.py`, served by `GET /api/views?months=N&group=&scenario=`.
- **Axis:** N months starting N/2 months before the current month, so N/2 past, the current month ("now", solid, with a today line inside it at today's day), then N/2 - 1 future. Future months are hatched; the future-planned line is dashed.
- **Actual vs plan:** per account and per day, like the timeline: up to the account's covered-through day its actuals (any date, including before `asOf`), after it the plan or scenario, and only after its `asOf` day. An account with no actuals follows the plan from `asOf`. A scenario therefore only changes days after coverage.
- **Transfers:** a transfer (plan, or an actual paired / flagged) with both accounts in the view is left out; one crossing the group's edge counts as money in or out inside the group, like `month_summary`. SNAP is left out. Categories are the bills and spending actuals only.
- **Plan vs actual** (past months only): planned = bill occurrences on accounts real data covers on that day; actual = the transaction `history.match` paired with it (0 for a missed bill); transactions with no plan behind them form one "Unplanned" row (planned 0), so rows add up without double counting. Cell colour: over budget if actual - planned is more than max($1, 5% of planned), under if less than minus that, else neutral.
- **Yearly cost:** repeating bills not yet ended, amount x times a year (weekly 52, biweekly 26, monthly 12, every 3 months 4, every 6 months 2, yearly 1), SNAP bills left out.
- **Groups side by side:** shown only for "All" with more than one group: net per month per group.

## Why
The calendar page is long and the ideas are mostly the same money seen differently. Reusing the timeline's coverage rule keeps the Views numbers consistent with the balances.

## Rejected
- A charting library: the timeline is hand-drawn SVG; same style.
- Storing monthly sums: cheap to compute per request.
- Counting a deposit's category in the spending stack: it is a spending chart.
