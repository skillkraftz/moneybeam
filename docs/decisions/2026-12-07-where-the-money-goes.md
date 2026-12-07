---
id: 2026-12-07-where-the-money-goes
status: implemented
supersedes: []
prs: []
topic: moneybeam
---
# "Where the money goes": a cost-cutting page

- **Decision:** a third page at `/spend` (`ui/spend.html`, nav Calendar / Views / Where the money goes), numbers from `src/moneybeam/spend.py`, `GET /api/where-money-goes?group=&scenario=&cut=id,id`. Group and scenario pickers share the localStorage keys of the other pages.
- **Bills / categories:** repeating bills that have not ended (SNAP left out), per year = amount x times a year (`views.yearly_cost`), per month = year / 12. Categories add up their bills, biggest first; "last month" next to each is what really went out in the last full month (actuals, transfers left out), shown only when there are actuals that month. With a scenario open, the scenario's own items are listed.
- **What-if:** the page keeps a set of ticked bill ids (a category tick = all its bills). The server answers with monthly net before/after and the balance at today+365 from `model.projection` (checking and net worth), the same code as the calendar. A cut ends the bill the day before today, so what was already paid stays paid. Nothing is written. "Save as scenario" = `POST /api/scenarios` with `items` (the plan's, or the open scenario's, minus the cut bills), from today (or the open scenario's date).
- **Break-even:** the marker is a monthly deposit whose name or note contains (any case) "break-even", "break even", "breakeven", "pretend" or "fake" (Andy's is "pretend income", $360, "Fake amount of money inserted to show roughly where the curve starts to go positive"). It is never counted as income. The plan's net without it (repeating income minus repeating bills; one-offs and transfers left out) is the distance from $0, shown as "Without the pretend income you're $X/month below break-even. The $360 marker covers that." (or "above", or "N short" when the marker is smaller than the gap). With no marker the line still shows, with a hint.

## Why
Cost-cutting days need one page that ranks what to cut and says what it buys, without touching the plan.

## Rejected
- Cutting retroactively (it would change today's balance).
- Storing the toggles: they are a question, not data.
