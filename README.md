# moneybeam

Money calendar: when money lands, when bills drop, what to keep on hand.

A small web page on your own machine (light or dark, like your device). It shows deposits and bills month by month, projects your cash, and tells you how much to **keep on hand** so checking never goes below $0. All pictures here use made-up data.

## Phone
<img src="docs/img/phone-month-after.png" width="300" alt="phone month grid"> <img src="docs/img/phone-month-after-tapped.png" width="300" alt="phone, a tapped day">

The month is a grid: dots per day (green in, red out, hollow transfer), the day's net under them, today outlined, a red corner when checking is below $0. Tap a day to see its entries and balance under the grid, tap an entry to edit it, **+ Add on this day** to add. **Show the whole month** opens the full list.

Open it over Tailscale: `moneybeam ui --tailscale` (HTTPS port 8444, tailnet only; `moneybeam ui --off` stops it).

## Desktop
![month calendar, light](docs/img/calendar-top.png)
![month calendar, dark](docs/img/calendar-dark-top.png)

Summary on top (planned and actual in / out / left over, lowest balance in the next 12 months, keep on hand), then the month with each day's projected checking balance. Below: transactions, the account timeline, goals, where this month's bills go, accounts, categories and everything that repeats.

## Views
![Views page](docs/img/views.png)

`/views` (the Views button): cash flow, spending by category, plan vs actual for past months, what each repeating bill costs per year, and groups side by side, over 6, 12 or 24 months around today.

## The rest
- **Scenarios**: what-if copies of the plan that take over from a date, never written into the plan. "Make a scenario from this month" builds one from a real month. ![scenario](docs/img/scenario-calendar.png)
- **Groups**: split accounts into groups (Personal, a business) and view one at a time. ![groups](docs/img/group-calendar.png)
- **Actuals and transactions**: real transactions from `moneybeam import-actuals FILE` or the page's Import button (JSON or CSV, see docs/actuals-format.md; undo per import). Past days show what happened and fade the plan. ![transactions](docs/img/transactions-calendar.png)
- **Timeline**: balance per account and net worth, past year to 5 years, with a today line. ![timeline](docs/img/timeline-calendar.png)

## Install and use
- `hyperbeam moneybeam install` (or `uv run moneybeam install`) installs the `moneybeam` command and a systemd user service. Open http://127.0.0.1:3120. `moneybeam ui` prints the addresses.
- Add with + Deposit, + Bill, + Transfer or a tap on a day. Repeats: once, every week, every 2 weeks, monthly, every 3 or 6 months, yearly, with an optional end date. A monthly repeat on the 31st lands on the last day of shorter months.
- `moneybeam import FILE` loads a JSON file with `categories`, `accounts`, `items`, `goals`; it refuses if there is data already (`--replace` overwrites the money part).
- `moneybeam update`, `version`, `help`, `remove` (removes the service). Tests: `hyperbeam moneybeam test` (runs in the lab).

## Where the data lives
`~/.local/share/moneybeam/money.json`, outside the repo (back it up yourself). Never commit it. Tests and the screenshots use made-up data (`scripts/*_shot.py`).

## Status
Prototype. Decisions are in docs/decisions/ (docs/DECISIONS.md is the index).
