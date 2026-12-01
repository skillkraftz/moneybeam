---
id: 2026-12-04-scenario-from-month
status: implemented
supersedes: []
prs: []
topic: moneybeam
---
# Make a scenario from a real month

- **Decision:** a "Make a scenario from this month" button (calendar header, enabled when the month on screen has real transactions and has started; Views page: a month picker and a button) opens a review sheet over a **draft** of repeating items built from the month's actuals. Create writes a scenario holding the checked entries; asking for the draft writes nothing and the plan is never changed. Scenarios replace the plan from their start date on, so the draft is a whole replacement set, not a patch.
- **Where:** the pure function is `month_draft` in `src/moneybeam/draft.py` (not `model.py`: it uses `history.match`, and `history` imports `model`). `GET /api/month-draft?month=YYYY-MM` returns the draft (plus accounts, categories, repeats for the sheet); without `month` it lists the months that can be drafted. `POST /api/scenarios` takes an optional `items` list (each checked like any item, so a bad row refuses the whole create). The sheet is `ui/draft.js`, served at `/draft.js`, shared by both pages. Screenshots: `scripts/draft_shot.py`.
- **Rules:**
  - *Matched* plan items (the usual 5 days / 10% matching) keep their repeat and id; amount = the actual. A weekly/biweekly item matched several times takes the **average** of its actuals (the amount is per occurrence, so a sum would multiply it).
  - *Missed* (planned, in a covered period, did not happen): shown unchecked.
  - *Carried*: plan items not due that month that still have dates ahead (a quarterly bill, a future one-off) are kept as planned and checked, because dropping them would lose them from the scenario. Ended items and past one-offs are left out. This is beyond the brief; it follows from "a scenario replaces the plan".
  - *Unplanned* actuals: description normalized (lowercase; "store 12", "#88" and other digits and punctuation removed), grouped with account and direction. A group seen 2+ times in the month, or once with an amount within 25% of the month before's same description, becomes recurring: weekly (3+, median gap up to 9 days), every 2 weeks (2+, gap 12 to 16 days), else monthly. Weekly/biweekly use the average amount; monthly uses the **month's total** when it happened several times (two grocery trips are not one average trip), and the amount when it happened once. (The brief said "average"; the total is the one that keeps the monthly projection right when the repeats are not weekly.)
  - One-off unplanned spending is summed per category into one monthly "Everyday CATEGORY" item on the account it mostly came from ("Everyday spending" with no category). One-off unplanned *income* is left out, with a note on the sheet.
  - Paired unplanned transfers (3 days, same amount) become monthly transfer items; transfers that matched a plan transfer are just that item. SNAP transfers and flagged-but-unpaired transfers are skipped.
  - The draft covers the whole profile, whatever group is picked, for the same reason as *carried*.
- **Start date:** default the first of next month (from today); editable. Name defaults to "From MONTH YEAR".
- **Not done:** a draft is not saved or resumable; no per-row "why" beyond a short line; the repeat date is the first (monthly) or last (weekly) real date in the month.
