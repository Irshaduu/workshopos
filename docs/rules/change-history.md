# Rules: change history

The rules of the Change history module (`docs/MODULES.md`): what is kept when money is
changed after it was recorded, and what Office may change or date by itself. Taken from v1
and checked in v1's code (`EditLog` and `DeletionLog` in `workshop/models.py`,
`workshop/delete_window.py`, `workshop/money_dates.py`, `notify_changed` and
`notify_dated_back` in `workshop/notifications.py`, and their tests in
`test_delete_window.py`, `test_backdate_floor.py`, `test_backdated_history.py`,
`test_money_change_rules.py` and `test_edit_history.py`). Settle bill builds the first part
(`docs/rules/settle-bill.md`); each later money record joins with its own module. Why each
workshop has its own limits: ADR-0024. Words: `docs/GLOSSARY.md`. The code: `apps/audit/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what
  changed), or **new** (v2 only).
- Every rule is built with Settle bill, unless it says when.

v1's owners decided on 2026-09-22 that Office does the day's money, and that changing older
money, or dating money further back, is an owner's to do, and never silent. These rules
keep that for every money record, in one place.

## What is kept

- **CHANGE-1** A change to money after it was recorded is kept for good, as one change:
  what it was about, each figure before and after, who made it, when, and why. *v1:
  `EditLog`, "a history that forgets on a timer is a loophole with a waiting period".*
- **CHANGE-2** A change names its record in words, frozen when it is kept, like
  "INV-26-27-0045, KL07AB1234", or "Kochi Spares, Cash 22,000, Weekly collection" for a
  payment to a shop, which has no number. One to a stock shop says Stock shop after the
  name, because a shop that is on both lists has two accounts (SHOP-2). It keeps the
  record's key, with no link to it, so the change outlives the record. *v1: "NO FOREIGN KEY
  to the edited row, deliberately".*
- **CHANGE-3** A change is kept in the same transaction as what it changed, so a save that
  fails keeps nothing, and nothing changes without its change kept. *v1: `EditLog.record`.*
- **CHANGE-4** Only the figures that moved are kept, each as it was saved: an amount with
  its paise, a date as a date, a quantity as a number, with its unit in words, a shop by its
  name (CHANGE-22) and a setting's number as it was typed (CHANGE-18). A figure of one line
  of a record, like how many of a product a purchase brought, names that line, frozen as the
  record's own name is (CHANGE-2). A save that moves nothing keeps nothing. *v1:
  `EditLog.change`, "Stored RAW".*
- **CHANGE-5** Every change says why, in a box that must be filled, up to 255 characters.
  *New: v1 kept no reason for an edit.*
- **CHANGE-22** A part on a car that gets another shop (PART-13) keeps one change, under the
  part, with why: both shops by their names, frozen in words, and its price per unit and its
  amount, before and after. It is kept also when the price did not move, or is not typed yet,
  because the part left one shop's account for another's. *New (decided 2026-12-31). Built with
  a part and its shop (`docs/rules/parts.md`).*
- **CHANGE-6** A change is never changed or removed by anyone, in the app or in the Django
  admin. *v1: "Immutable".*
- **CHANGE-7** Recording money the first time is not a change: settling a bill keeps none,
  and changing it does. *v1: `test_a_first_settlement_is_not_an_edit`.*
- **CHANGE-8** The first changes kept are those of a settled bill (SETTLE-41). Each later
  money record, like the cashbook or a payment to a shop, adds its own with its module. A
  deleted record is kept the same way, marked as a delete, with each of its figures and nothing
  after: first a shop part (SHOP-31), then a payment to a shop with the discount saved with it, as
  one change, and a shop's discount saved alone (SHOP-62), then a purchase of stock, with each
  line's quantity and amount, and the day of the count that had its goods in it (STOCK-28).
  A cancelled bill is not deleted: it keeps its cancel on itself, and the page reads it from
  there (SETTLE-64). A change of a setting is kept beside them all (CHANGE-18).
  *v1: `EditLog` and `DeletionLog`, here in one table.*

## The edit window

- **CHANGE-9** Office may change money for 24 hours after it was recorded. After that,
  only an owner may. A settled bill counts from the moment it was settled. *v1:
  `delete_window`, the owners' decision of 2026-09-22.*
- **CHANGE-10** The window counts from the moment the money was typed in, never from its
  money date, so Office can fix a back-dated payment typed a minute ago. When a delete is the
  way to fix it, its day counts too (CHANGE-21). *v1: "THE WINDOW IS MEASURED ON WHEN THE ROW
  WAS TYPED".*
- **CHANGE-11** An owner is never refused, and the change is kept like any other. *v1.*
- **CHANGE-12** A refusal says how long ago the money was recorded, the rule, and who can
  do it: "Settled 30 hours ago. Office can change money only within 24 hours. Ask an
  owner." It counts in hours for two days, then in days. A page that knows in advance
  says this in place of the button (ROLE-12). *v1: `refusal`, `_how_long_ago`,
  `is_past_window`.*
- **CHANGE-19** A shop part's price, and the part itself, are a purchase, not money that moved, so
  the edit window does not hold them: whoever may change a part may change or delete it at any time.
  Each change that moves its amount, and each delete, is kept like any other change (SHOP-30,
  SHOP-31). A payment to a shop and a shop's discount keep the window (SHOP-61), and so does a part
  paid on the spot, because its price is also what was paid (SHOP-71). At Cash purchase each part's
  delete asks its day too (CHANGE-21). Another shop for a part on a car has no window either
  (PART-13). A purchase of stock is the same (STOCK-28), and one paid on the spot keeps the window
  too (STOCK-30). *New (decided 2026-12-15): parts are priced, and checked against the shop's paper,
  days later. v1 changed a part with no window, and kept no trail of a changed price; it held a bill
  for stock to Office's 24 hours. Built with shop parts, and for purchases with Stock shops; one
  paid on the spot comes with their own Cash purchase.*

## Money dates and the back-date limit

- **CHANGE-13** A typed money date starts at today, India time. *v1: `posted_date`.*
- **CHANGE-14** A money date in the future is refused, never moved to today, because it is
  a mistyped year far more often than a plan. So is one before the year 2000, for everyone: a
  paper prints 18/12/26, and a date box takes that year as 0026. Every day a person types is
  held the same way, a car's, a part's and a purchase's. *v1: `is_future`. The year is new.*
- **CHANGE-15** Office may date money up to 3 days back: on the 22nd, the 19th at the
  earliest. An older date is refused, naming the earliest day and saying to ask an owner.
  The date box shows that earliest day, but only the server decides. *v1: `money_dates`,
  the owners' decision of 2026-09-22.*
- **CHANGE-16** An owner may date money any day. It is never silent: the change history
  shows it (Phase 6). *v1: `too_far_back`, "an owner is never refused".*
- **CHANGE-17** Back-dated money keeps nothing of its own: the record already keeps the day
  the money moved and the moment it was typed, and who typed it. Whether it was dated past
  the limit is judged on the day it was typed, so money never becomes past the limit as
  time goes by. *v1: the Back-dated tab, "NOTHING IS STORED FOR IT", and
  `filed_past_limit`.*
- **CHANGE-21** Money that is deleted to be typed again needs both steps from one person. So who may
  not date money on a day (CHANGE-15) may not delete money of that day either, inside the edit
  window too: "Dated 14 Dec 2026. Office can type or delete money only up to 3 days back. Ask an
  owner." It holds for a payment to a shop, with its discount, for a discount saved alone (SHOP-61),
  and for a part at Cash purchase, with a price or without one: its day there is a money day from
  the moment it is typed (SHOP-70), so a price emptied first is no way round it. It holds for Cancel
  bill too, in words of its own, because the job card is settled again on that day (SETTLE-60). A
  change that keeps the day, like such a part's new price, asks only the window. It
  is judged on the day of the delete, not of the typing (CHANGE-17): what was typed for the last day
  allowed can no longer be typed again tomorrow. *New (decided 2026-12-28): Office could delete a
  payment of 15,000 that an owner had typed that morning for a day 10 days back, and then not type
  it again, so 40,000 stood to pay where 25,000 was right.*
- **CHANGE-20** A money day opens on the day its page was made. Left open past midnight, the page
  still holds the day before, and may call it Today, though nobody chose it. So the settle box,
  Change payments, Record a payment with its question, Add a part, and with Parts on the job card a
  part's Ordered today and Received today (PART-20), also send the day their page calls today, and a
  send with that day in it, after that day is over, saves nothing: the box comes back at today, with
  a line that says why and everything else as it was typed. The day before can then be picked. A day
  that is saved already is never asked about: the one a change opened with (SETTLE-54), or that of a
  send that was saved and is sent again (SETTLE-25, SHOP-33, SHOP-54). *New (decided 2026-12-22):
  40,000 paid on the morning of the 22nd was filed under the 21st, and on 1 April the bill would
  have taken a number of the year that ended.*

## The settings

- **CHANGE-18** The 24 hours and the 3 days are each workshop's own settings, the edit
  window and the back-date limit, beside these rules (ADR-0024). A workshop that never chose
  its own uses v1's values. A new value acts from the next action, never on what is saved.
  Only an owner changes one, and the change is kept (CHANGE-1), with why, in the branch that
  the page was open in, because a setting is the whole workshop's. It is built with the first
  way to change a setting: the page Settings, where the spare parts markup stands alone for now
  (PART-32, PART-37). Until a limit has its box there, it has no such way. *New (ADR-0024). Built with
  the markup.*

## Left out for now

- The owners' page, Change history: changes, deletes, cancelled bills and back-dated money,
  month by month, with the bell (Phase 6). Only owners open it (ROLE-21).
- The alerts: a change Office may make goes to the bell; one only an owner may make, or a
  date past the limit, goes to the other owners' phones. *v1: `notify_changed`,
  `notify_dated_back`.* With the bell (Phase 6).
- The edit window and the back-date limit on the page Settings (PART-32): only if the owners
  want them there. Until then the developer changes a value for them.
