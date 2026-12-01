---
id: 2026-12-02-actuals-drive-balances
status: implemented
supersedes: []
prs: []
topic: moneybeam
---
# Actuals drive balances, match the plan, and history on the timeline

- **Decision:** nothing new is stored except an optional `transfer: true` on an actual (the manual flag). Coverage, transfer pairs, matching and re-anchor offers are computed on every request (`src/moneybeam/history.py`; `model.projection` / `model.timeline` take a `hist` argument).
- **Coverage:** per account, "covered through" = the later of its latest actual date and the latest `statementEnd` of its batches. Between the account's `asOf` and that day it moves by its actuals, after it by the plan. No actuals: exactly as before. Actuals dated on or before `asOf` never change the balance (they are already in it); they only draw the past on the timeline, which is walked back from the `asOf` balance. If coverage ends before `asOf`, the plan takes over at `asOf` as before.
- **Matching:** same account (a transfer: either side, right way round), within 5 days and 10% of the planned amount, each occurrence and actual once, best (closest) first, computed over the page's grid plus a margin. Types are not enforced (a card payment modelled as a bill still matches a transfer actual). Results: matched (with days and amount difference), missed (unmatched occurrence inside the account's covered window: first actual to covered-through), unplanned (actual with no plan item; the other leg of a matched pair counts as matched).
- **Transfers:** an actual pairs with an opposite-signed one of the same amount on another account within 3 days (one to one, nearest first). Paired and flagged actuals are neither income nor spending when both accounts are in the view; with the other side outside the view, or a flagged actual with no partner, they count as transfer in/out. SNAP is out, as for the plan.
- **Re-anchor:** the account's latest statement (latest `statementEnd`, ties by import time) with an `endBalance` ending after `asOf` yields "Set X to $B as of DATE (from the statement)" and the difference to what the actuals add up to. One click (saves the account), never automatic. `endBalance` is in the account's own terms (a card: what you owe).
- **Timeline:** with actuals the series starts at the earliest actual (at most 2 years back), `today` marks the split, events from actuals carry `actual: true`. Presets show a lead-in of history (1, 3, 12 months); "Past year" is new. Scenarios share the same actuals, so the past is identical and their plan part begins after coverage.
- **Page:** actual in/out/left next to the planned strip, two bars per category, calendar check marks, strike-through and a dot for unplanned, an "is a transfer" box on the transaction sheet.
- **Not changed:** the typed account balances and the header cash/debt numbers still show the balance as of `asOf` (the projection and timeline roll it forward).
