---
id: 2026-12-01-account-types-groups-transfers
status: implemented
supersedes: []
prs: []
topic: moneybeam
---
# Account kinds, groups, transfers and a group filter

- **Decision:** one profile holds all the user's accounts. An account has a `kind` (`checking | savings | credit | snap`; old `cash` becomes `checking`), a free-text `group` (default `Personal`) and an `inOnly` flag. A credit account's balance is typed as the amount owed; in the model its value is minus that. A new item kind `transfer` (`account` = from, `to`) moves money between two accounts (neither SNAP, different, both existing, amount > 0). A bill on a card is a charge (debt grows); a transfer into a card pays it down.
- **No rules engine:** each item has exactly one account; "pay the card off from checking" is just a monthly transfer item. `inOnly` is a warning (a bill on the account, or a transfer out of it, is listed at the top with its next date), never a block.
- **Numbers:** timeline/projection include checking, savings and credit (SNAP out); Total is net worth. "Keep on hand" and "lowest" use checking only (bills come out of it; savings is a down payment); the calendar's small day balances are the same checking number. A transfer with both sides in the view is neither income nor spending; in a group view a transfer crossing the group counts as money in or out, labeled as a transfer.
- **Group filter:** `?group=` on `/api/state` and `/api/timeline` (none = all). The view keeps the group's accounts, the items on them, and transfers with either side in the group. The page remembers the choice in localStorage. The accounts list still shows every account so none can get stranded.
- **Migration:** done in memory by `migrate()`; the first write that changes an old-format file first copies it to `money.json.bak-YYYYMMDD-HHMMSS` beside it (once; after that the file is new format).
- **Rejected:** a rules engine (auto-pay, sweeps) — more to get wrong, and not needed to see the money; blocking writes on `inOnly` accounts; separate profiles per group (the user wants one view and a filter).
- **Room left:** events are `{date, item, account, amount, balance, total}` per account touched, so scenarios and imported real transactions can feed the same shape.
