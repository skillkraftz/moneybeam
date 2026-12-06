---
id: 2026-12-06-functional-fixes
status: implemented
topic: reliability
prs: []
---

# Functional fixes: refused saves, stale answers, crashes

## Decision
- The entry sheet closes only after the server accepted the save; a refused one keeps the sheet and the typed text. A refused inline edit (account, category, goals) redraws the old value.
- Only the newest load draws (calendar and Views): a slow older answer cannot undo a newer click.
- Account and category edits start from the newest saved row, and the accounts table keeps the focused field (and its typed text) across a reload.
- The server answers every failure with JSON (400 for a body that is not an object, 500 with the message for anything else).
- An entry's end date may not be before its first date (new writes only; old files are read as before).
- Browser flows are tested in `tests/test_ui_flows.py` (playwright; skipped where it is missing): `hyperbeam lab run --dir . -- uv run --with playwright pytest`.

## Why
Each was found by walking the page: lost input, a month that jumped back, a typed balance replaced by the reload, a connection dropped with no answer.

## Rejected
- Adding playwright to the dev group: it needs a browser download; the test skips instead.
