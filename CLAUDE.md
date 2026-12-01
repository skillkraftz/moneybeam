# moneybeam

@.hyperbeam/RULES.md

Money calendar: when money lands, when bills drop, what to keep on hand

## How it works now
- Setup: `hyperbeam moneybeam install` (installs the command and the systemd user service `moneybeam.service`). Run by hand: `uv run moneybeam run --data FILE --port N`. Test: `hyperbeam moneybeam test` (in the lab).
- Version, update and help are built in: `hyperbeam moneybeam version|update|help` and `moneybeam version|update|install|remove|help|run|ui|import`.
- Accounts: kind `checking|savings|credit|snap`, a `group` (default Personal), an `inOnly` warning flag. A credit account's balance is the amount owed. Item kinds: deposit, bill, transfer (`account` = from, `to`). Keep on hand / lowest use checking only; Total in the timeline is net worth. `?group=` on the API filters everything; the page has a group picker. Old files migrate in memory, with a `money.json.bak-*` copy before the first write. See docs/decisions/2026-12-01-account-types-groups-transfers.md.
- Scenarios: `money.scenarios` = what-if copies of the plan's items that take over from a `from` date (`model.effective_items`, per occurrence: plan before, scenario from then on). `?scenario=ID` on `/api/state`, `/api/timeline` and item writes; scenarios can be created, renamed, re-dated, saved-as and deleted but never copied into the plan. The page has an Open picker, a banner and a dashed plan line. See docs/decisions/2026-12-01-scenarios.md.
- Actuals: `money.actuals` (real transactions, signed, `source` manual or an import batch id, `fp` for duplicates) and `money.imports` (batches). `moneybeam import-actuals FILE [--account] [--dry-run]`, the page's Import button and `POST /api/imports` take JSON or CSV in the format of docs/actuals-format.md (moneybeam never reads PDFs); Undo = `DELETE /api/imports/ID`. Calendar shows actuals solid on past days and fades the plan; Transactions panel; `+ Spent / + Got`. See docs/decisions/2026-12-01-actuals.md.
- Actuals vs plan: per account "covered through" (latest actual or statementEnd): from `asOf` to there the account moves by actuals, then by the plan (`history.py`, `hist` argument of `projection`/`timeline`). Matching (5 days, 10%, one-to-one), missed/unplanned, transfer pairs (3 days, plus a manual `transfer` flag) and the statement re-anchor offer are computed, not stored. Timeline has a history part (earliest actual, max 2 years) with a today line and a "Past year" zoom; past months show actual vs planned. Screenshots: `scripts/history_shot.py`. See docs/decisions/2026-12-02-actuals-drive-balances.md.
- What it is: a local web page (127.0.0.1:3120) with a month calendar of deposits and bills, a 12-month cash projection, "keep on hand", goals, categories and accounts. Phone: `moneybeam ui --tailscale` (HTTPS 8444).
- Layout: `src/moneybeam/model.py` (repeat rules, projection, sums: pure functions), `store.py` (data file, validation, import), `web.py` (HTTP + JSON API), `ui/index.html` (the page: a port of the claude.ai Money Calendar page, vanilla JS, Google Fonts with fallbacks, light and dark; its numbers come from `/api/state`), `cli.py`.
- Data: `~/.local/share/moneybeam/money.json`, outside the repo, top-level key per area (`money` now). The user's own numbers never go in the repo; tests use made-up data and a temp HOME. `MONEYBEAM_TODAY=YYYY-MM-DD` fixes the date for the server (screenshots, tests).
- Screenshots with made-up data: `hyperbeam lab run --dir . --collect docs/img -- uv run --with playwright python scripts/demo_shot.py docs/img` (chromium installed once with `python -m playwright install chromium`); it shoots 1920px light, 1920px dark and 400px and clicks through add/delete.

## Exceptions to hyperbeam rules
(none)
