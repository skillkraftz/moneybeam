# moneybeam

Money calendar: when money lands, when bills drop, what to keep on hand.

A small web page on your own machine (light or dark, like your device). It shows deposits and bills month by month, projects your cash, and tells you how much to **keep on hand** so checking never goes below $0. All pictures here use made-up data.

## Phone
<img src="https://raw.githubusercontent.com/skillkraftz/moneybeam/488859bd42f0efd11faa7189cfe799b411f44605/docs/img/readme/phone-calendar.png" width="300" alt="phone calendar: month grid and a tapped day"> <img src="https://raw.githubusercontent.com/skillkraftz/moneybeam/88f967a10c70b510ea14e4cba3c1713c69995911/docs/img/readme/sheet-phone.png" width="300" alt="phone: the Change entry sheet">

Top: **Calendar | Views**, then **Options** (View, Open, New scenario, Make a scenario from this month), the month arrows and **Today**, and the add buttons (+ Deposit, + Bill, + Transfer, + Spent / + Got). Below: warnings and the summary, then the month as a grid: dots per day (green in, red out, hollow transfer), the day's net under them (short, like −1.8k), today outlined, a red corner when checking is below $0. Tap a day to see its entries and balance under the grid; tap an entry to change or delete it in a sheet (right), **+ Add on this day** to add. **Show the whole month** opens the full list. If the data can't be loaded the page says "Can't read your data" with a **Retry** button; a new empty file says "Nothing here yet. Start with + Deposit or + Bill."

Open it over Tailscale: `moneybeam ui --tailscale` (HTTPS port 8441, tailnet only; `moneybeam ui --off` stops it).

## Desktop
![month calendar](https://raw.githubusercontent.com/skillkraftz/moneybeam/488859bd42f0efd11faa7189cfe799b411f44605/docs/img/readme/desktop-calendar.png)

Title and add buttons on one row; one toolbar row below (View and Open pickers, New scenario, Make a scenario from this month, month arrows, Today). Then warnings, the statement offer (when a statement balance differs from your transactions), the summary (actual and planned in / out / left over, lowest balance in the next 12 months, keep on hand, with a "?" that explains it), and the month with each day's projected checking balance. Below: transactions, the account timeline, goals, where this month's bills go, accounts, categories and everything that repeats. The page follows the device's light or dark setting.

## Views
![Views page](https://raw.githubusercontent.com/skillkraftz/moneybeam/88f967a10c70b510ea14e4cba3c1713c69995911/docs/img/readme/views.png)

`/views` (the **Views** button next to Calendar): cash flow, spending by category, plan vs actual for past months, what each repeating bill costs per year, and groups side by side, over 6, 12 or 24 months around today. Past months come from actuals; future months are hatched.

Try any of this without touching your data: `moneybeam demo --port 3199` serves made-up data (nothing real is read or written); `?demo=empty` shows a new empty file.

## The rest
- **Scenarios**: what-if copies of the plan that take over from a date, never written into the plan. "Make a scenario from this month" builds one from a real month. ![scenario](https://raw.githubusercontent.com/skillkraftz/moneybeam/88f967a10c70b510ea14e4cba3c1713c69995911/docs/img/readme/scenario.png)
- **Groups**: split accounts into groups (Personal, a business) and view one at a time. ![groups](https://raw.githubusercontent.com/skillkraftz/moneybeam/88f967a10c70b510ea14e4cba3c1713c69995911/docs/img/readme/groups.png)
- **Actuals and transactions**: real transactions from `moneybeam import-actuals FILE` or the page's Import button (JSON or CSV, see docs/actuals-format.md; undo per import). The Import screen has a **Dates are** choice (month first or day first; CLI `--date-order DMY`); if a file looks day-first it says so in plain words with **Re-import as day first**, and the result lists rows added, duplicates and zero-amount rows skipped. Past days show what happened and fade the plan. ![transactions](https://raw.githubusercontent.com/skillkraftz/moneybeam/488859bd42f0efd11faa7189cfe799b411f44605/docs/img/readme/transactions.png)
- **Where the money goes** (`/spend`): repeating bills by category, ranked by yearly cost; tick bills for a what-if (never saved) or save it as a scenario; shows the distance from break-even.
- **RG&E bills** (`/rge`): `moneybeam rge import FOLDER` reads the bill PDFs in a folder (needs `pdftotext`; `.txt` files of already extracted text work too) and keeps one row per bill in the data file: bill date, service period, kWh, therms, electric and gas cost, total, past due, payments, credits (energy assistance) and adjustments. Anything it cannot read is named, never guessed. The page shows the current past due, a month-by-month table, three small bar charts (kWh, therms, $) and marks a month whose kWh or therms is more than 1.5 times the average of its neighbours. Run the import again after each new bill; the same bill is replaced, not doubled. The bills never go in the repo.
- **Work income** (top of the Views page): actual work income per month against the 2027 checkpoint targets, this month and pace.
- **Timeline**: balance per account and net worth, past year to 5 years, with a today line. ![timeline](https://raw.githubusercontent.com/skillkraftz/moneybeam/88f967a10c70b510ea14e4cba3c1713c69995911/docs/img/readme/timeline.png)

## Install and use
- `hyperbeam moneybeam install` (or `uv run moneybeam install`) installs the `moneybeam` command and a systemd user service. Open http://127.0.0.1:3120. `moneybeam ui` prints the addresses.
- Add with + Deposit, + Bill, + Transfer or **+ Add on this day**. Repeats: once, every week, every 2 weeks, monthly, every 3 or 6 months, yearly, with an optional end date. Start dates before 2000 are refused. A monthly repeat stays on its start day: a start on the 29th, 30th or 31st lands on the last day of shorter months (and goes back to its day the month after).
- `moneybeam import FILE` loads a JSON file with `categories`, `accounts`, `items`, `goals`; it refuses if there is data already (`--replace` overwrites the money part).
- `moneybeam update`, `version`, `help`, `remove` (removes the service). Tests: `hyperbeam moneybeam test` (runs in the lab).

## Where the data lives
`~/.local/share/moneybeam/money.json`, outside the repo. Before the first write each day moneybeam copies it to `money.json.bak-YYYYMMDD` beside it and keeps exactly: the last 14 of those, plus the newest copy of each of the last 8 weeks, plus the 5 newest `.bak-YYYYMMDD-HHMMSS` copies made before an upgrade (a copy on the same disk: back the folder up elsewhere too). On start the folder is set to private (700) and leftover `.money-*.tmp` files older than a day are removed. Never commit it. Tests and the screenshots use made-up data (`scripts/*_shot.py`).

## Safety
There is no login. The tailnet (Tailscale) is the only protection: anyone on your tailnet who can reach the port can read and change your data, so keep the tailnet to your own devices. The page refuses requests whose Host is not localhost or your tailnet name, and bodies over 5 MB.

## Plan page, settings and the one-time upgrade
- `/plan`: planned payments (name, amount, due, paid, optional paying account) with a house fund and a floor; it shows the fund minus unpaid payments, green above the floor + $250, amber above the floor, red below. Stored under its own `plan` key in the data file.
- The `settings` block in the data file holds `tailnetHost` (your phone address, allowed as Host besides localhost) and `workCheckpoints` (the Work income targets).
- The first time an old file (with a `money` area and no `settings` key) is opened, moneybeam writes the old built-in plan and settings into it once (`legacy.py`), after the daily backup. New files start empty.
- Balances: the number you type for an account is its balance after today's bills; when an account's date is before today the accounts footer says "as of" that date. A transfer to a card larger than what the card owes gets a warning (cards have no interest or minimum payment here).

## Status
Prototype. Decisions are in docs/decisions/ (docs/DECISIONS.md is the index).
