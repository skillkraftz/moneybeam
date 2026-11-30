---
id: 2026-11-30-reference-page-port
status: implemented
supersedes: [2026-11-30-money-calendar-v1]
prs: []
topic: moneybeam
---
# The local page is a port of the claude.ai Money Calendar page

- **Decision:** `ui/index.html` is the reference page (same look, fonts, light and dark themes, layout and words) with only its data layer swapped for the local JSON API. Still a stdlib HTTP server on 127.0.0.1:3120 (systemd user service), vanilla JS, no build step; data in `~/.local/share/moneybeam/money.json` (atomic writes, top-level key per area, `money` now). The server computes repeats, projection and sums (`model.py`, tested); the page only draws. Field names follow the reference: goals `{monthly, saveTarget, saveLabel}`, accounts have `order`; older files are migrated in memory on load (nothing dropped). Numbers mean what the reference's mean: keep on hand = today's end-of-day cash minus the lowest end-of-day cash from today on (0 if it never falls); an account counts from its "updated" day; entries with no account move the first cash account; weeks run Sunday to Saturday; the average month covers every repeating entry that has not ended.
- **Why:** the user wanted the local page to BE the page they designed; the tested server logic stays.
- **Rejected:** moving all the logic into the page (untestable here); keeping my own layout.
