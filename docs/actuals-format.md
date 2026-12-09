# Import format for real transactions (actuals)

This is the contract for `moneybeam import-actuals FILE [--account ID] [--dry-run]`, the page's **Import** button and `POST /api/imports`. moneybeam never reads PDFs: whoever reads the statement writes this file.

## JSON

```json
{"account": "checking", "source": "Bank statement Nov 2026", "statementEnd": "2026-11-30", "endBalance": 1234.56,
 "transactions": [{"date": "2026-11-03", "amount": -40.12, "description": "SHELL OIL 1234", "category": "car"}]}
```

- `account` (required unless given at import time): an account id or name, case-insensitive. An `--account` given at import time wins over the file.
- `transactions[]`: `date` (`YYYY-MM-DD`), `amount` (a signed number: **+ money in, − money out**; credit-card purchases are negative, payments to the card positive), `description`, and optionally `category` and `note`.
- `category`: a category id or name. An unknown one is left empty and reported; moneybeam never invents categories.
- `source` (label shown in the batch list), `statementEnd` and `endBalance` are optional and stored on the batch only.
- One bad row (date or amount) refuses the whole file; nothing is half-imported.

## CSV

A header row, then `date,amount,description[,category]`. The account is chosen at import time (`--account`, or the dialog).
Instead of `amount`, a file may have two columns: `debit`/`withdrawal` (money out) and `credit`/`deposit` (money in); they become one signed amount.
Column names are case-insensitive; `memo`, `payee` and `details` also work for description. Dates may also be `MM/DD/YYYY` (or `M/D/YY`); `YYYY-MM-DD` is always understood. For day-first files pass `--date-order DMY` (CLI), `?dateOrder=DMY` (API) or `"dateOrder": "DMY"` (JSON); `MDY` is the default. With no order given, a row like `13/2/24` is read day-first (nothing else fits), and if the file also has ambiguous dates like `1/2/24` the import prints a warning suggesting the flag. The result's `warnings` are texts; `warningDetails` is a parallel list with `{"code": "dmy-likely", "count": N, "ambiguous": M, "example": "13/06/2026"}` for a warning that has a code (else `null`), so a screen can word it itself. `$`, thousands commas and `(12.34)` (negative) are understood.

## Duplicates and undo

A row's fingerprint is account + date + amount + description (lowercased, spaces collapsed). A row whose fingerprint is already stored is skipped, so importing the same file twice adds nothing. Identical rows inside one file (two identical coffees) are all kept; on a re-import they are counted against what is already stored. The result says how many were added, how many were skipped as duplicates, and which categories were unknown. A batch with nothing new is not recorded unless the file carries a `statementEnd` (see below). **Undo** (the page, or `DELETE /api/imports/ID`) removes the batch's rows, including ones edited since; manual rows are never touched.

Examples: `docs/examples/statement.json`, `statement.csv`, `statement-debit-credit.csv` (made-up).

Rows with amount 0 are skipped (counted as `zeroSkipped` in the result), like manual entry. A file whose rows are all duplicates still records its `statementEnd`/`endBalance` as an empty batch (count 0).
