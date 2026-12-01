# moneybeam

Money calendar: when money lands, when bills drop, what to keep on hand.

![calendar, light (made-up data)](docs/img/calendar.png)
![calendar, dark (made-up data)](docs/img/calendar-dark.png)

A small web page on your own machine (it follows your light or dark setting). It shows deposits and bills month by month, projects your cash for the next 12 months, and tells you how much to keep on hand so cash never goes below $0.

## Using it
- `hyperbeam moneybeam install` (or `uv run moneybeam install`) installs the `moneybeam` command and a systemd user service. Open http://127.0.0.1:3120.
- Phone, over Tailscale: `moneybeam ui --tailscale` (HTTPS port 8444, tailnet only; `moneybeam ui --off` stops it). `moneybeam ui` prints both addresses.
- Use + Deposit or + Bill, or tap a day, to add;  tap an entry to edit it (Delete asks twice). Repeats: once, every week, every 2 weeks, monthly, every 3 months, every 6 months, yearly, with an optional end date. A monthly repeat on the 31st lands on the last day of shorter months.
- Summary at the top: this month's cash in / out / left over, the lowest projected balance in the next 12 months, and **keep on hand** (the smallest cushion that keeps cash from going below $0). Small numbers at the bottom of future days are the projected cash at the end of that day (red below $0). A balance counts from the day it was updated; typing a new balance stamps today.
- Below: goals (monthly extra income, with weekly and daily targets, and a savings goal), where this month's bills go by category, everything that repeats with its monthly average, categories and accounts. SNAP is shown on its own and left out of cash.
- **Views** (the Views button at the top, or `/views`): charts over 6, 12 or 24 months around today: cash flow, spending by category (click a category to isolate it), plan vs actual per category for past months (hover a cell for the transactions), what each repeating bill costs per year, and groups side by side. They follow the View and Open pickers; past months come from real transactions where an account has them, future months from the plan or the open scenario.
- `moneybeam import FILE` loads a JSON file with `categories`, `accounts`, `items`, `goals` into the data file. It refuses if there is data already; `--replace` overwrites the money part.
- `moneybeam update`, `moneybeam version`, `moneybeam help`, `moneybeam remove` (removes the service). Tests: `hyperbeam moneybeam test` (runs in the lab).

## Where the data lives
`~/.local/share/moneybeam/money.json`, outside the repo (back it up yourself). Never commit it. Tests and the screenshots use made-up data (`scripts/demo_shot.py`).

## Status
Prototype. Decisions are in docs/decisions/ (docs/DECISIONS.md is the index).
