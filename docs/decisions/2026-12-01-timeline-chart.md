---
id: 2026-12-01-timeline-chart
status: implemented
supersedes: []
prs: []
topic: moneybeam
---
# Five-year timeline chart, drawn by hand in SVG

- **Decision:** a panel under the calendar shows each cash account and Total cash as a step line, one step per bill or deposit on its real date, today to 5 years out (zoom 3 months / 1 year / 5 years, default 1 year). The data is `model.timeline()` (a list of events `{date, item, name, amount, account, balance, total}` plus each account's starting balance, same rules as `projection`), served at `/api/timeline` and refetched only when items, accounts or the date change. The chart is inline SVG written in vanilla JS (no library, no CDN), in the page's tokens for light and dark.
- **Thinning rule:** only when drawing. The plot is cut into 1px columns; for each column the path keeps the value coming in, the column's min, max and last value, so a dip inside a column stays visible. Hover does not use the drawn path: it binary-searches the real event days and lists every event on the nearest day (within 24px), so nothing is lost by thinning. Legend toggles: Total on, accounts on unless there are more than 3 cash accounts.
- **Why:** the user wants to see the real pattern of deposits and bills over years and per account; weekly items make a few thousand points per line, which plain SVG paths handle once thinned. A list of events with account ids keeps room for profiles, scenarios, transfers and imported transactions later (none built).
- **Rejected:** a chart library (new dependency, CDN, restyling to match); aggregating by week or month (hides the real dates); sending the thinned points from the server (hover needs the real events anyway).
