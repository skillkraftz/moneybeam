---
id: 2026-12-01-scenarios
status: implemented
supersedes: []
prs: []
topic: moneybeam
---
# Scenarios: what-if copies of the plan that take over from a date

- **Decision:** the real data is the profile ("My plan"). A scenario is `money.scenarios[]` = `{id, name, from, created, items}`: a copy of the plan's items (or of another scenario's) that takes over from `from`. Accounts, categories and goals are shared. Items use the same shape and validation as plan items. Old files get `scenarios: []` through `migrate()` (and a `.bak` copy before the first write, like other migrations).
- **How it computes:** `model.effective_items(money, scenario_id)` works per occurrence: the plan's items get an end date of the day before `from` (items that start on or after `from` are dropped), the scenario's items get an `after` date that `occurrences()` honours. So a monthly bill changed from $100 to $150 starting March keeps its February date at $100. Calendar, projection, timeline, month sums, keep on hand, warnings and "everything that repeats" all run on that list. Plan items cut off with nothing left to come are hidden from "everything that repeats". "The past" and "the plan" stay separate in this one function, so imported real transactions can later replace the plan's past side.
- **API:** `?scenario=ID` on `/api/state` and `/api/timeline` (the timeline also returns `plan.series`, the plan's Total). `POST /api/scenarios` (name, from, copyOf), `POST /api/scenarios/ID` (name and/or from), `POST /api/scenarios/ID/duplicate` ("save as"), `DELETE /api/scenarios/ID`, and item `POST`/`DELETE` with `?scenario=ID` write only into that scenario; an unknown scenario on a write is a 400, never a write into the plan. There is no endpoint that copies a scenario into the plan. An unknown scenario on a read shows the plan (the page then resets its picker).
- **Page:** an "Open" picker (remembered in localStorage), "New scenario" (copies whatever is open, default start the first of next month), a banner with Rename / Change start date / Save as new / Delete, a dashed thin "My plan (total)" line under the scenario's Total, both totals in the hover, and the strip shows "+$X/mo vs plan" and the 5-year total versus plan. Editing a plan entry from before `from` while a scenario is open is refused with a note (change it in My plan).
- **Choices:** a copy takes every plan item (also one-time ones), because the plan's own occurrences from `from` are dropped. Copying another scenario with an earlier `from` makes its changes apply earlier. Deleting an account or category is refused while any scenario still uses it.
- **Rejected:** copying only the changed items (the plan's later edits would leak in); a scenario overlay that writes back into the plan (the user wants it impossible).
