# Rules: settle bill

The rules of the Settle bill module (`docs/MODULES.md`), taken from v1 and checked in v1's
code (`invoice_view` and `update_bill_status` in `workshop/views/billing.py`,
`workshop/settlement.py`, `settlement()` and `build_invoice()` in `workshop/invoice.py`, the
Financial Lock and `_reconcile_settled_bill` in `workshop/views/jobcard.py`,
`invoice_template.html` and `_invoice_sheet.html`, and their tests in
`test_settlement_preflight.py`, `test_money_change_rules.py`, `test_edit_history.py` and
`test_money_guards.py`). It builds the job card's Settled state (JOB-3), its frozen copy
(JOB-12), the warning for an empty mileage (JOB-22), and the rules that a settled card is
never cancelled (JOB-52) and never moves (KNOWN-17). Who may change money and when, and what a
change keeps: `docs/rules/change-history.md`. Why a bill has its own number: ADR-0030. Cancel
bill and the sales register: ADR-0043. The bill's own lines: ADR-0050. The parts:
`docs/rules/parts.md`. Money: ADR-0029. Words: `docs/GLOSSARY.md`. The code: `apps/billing/`,
with the Settled state in `apps/jobs/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what
  changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

A customer pays the whole agreed amount at once and takes the car, and most cars get a
discount: the bill says 43,000, the customer asks what to pay, and the workshop names
40,000. Settling records that in one step: what was paid, and how. The rest of the bill is
the discount, and the bill is final.

## The bill

- **SETTLE-1** A bill is what a customer pays for one job card: its done jobs (JOB-68,
  JOB-69), with the labour charge, which adds up their amounts (JOB-74), and the total. A job
  not done is never on it. Once settled, it also has its number, its date, the discount, the net
  and the payments. *v1: `build_invoice`. v1, changed: v1's jobs were written after the work, so
  all of them were done (ADR-0042). Phase 6 brings the parts (SETTLE-71).*
- **SETTLE-71** Of a car's parts, its bill has each spare part that is ordered, received or
  still on the way, and each product. A part that is not ordered is never on it: nobody bought
  it. How they print: PRINT-22 to PRINT-25. *New. Built with the parts (Phase 6).*
- **SETTLE-2** While the job card has not ended, open or completed, its bill is a preview: its
  page says Preview, it has no number, and it changes with the card. It becomes final when it
  is settled. Its paper never says Preview (PRINT-13). *New (ADR-0030).*
- **SETTLE-3** A preview's total is worked out from its rows each time it is read: the labour
  charge today, and the parts later. It is never typed, and never stored. A settled bill keeps
  the total it was settled with, beside its own lines (SETTLE-74). *v1, changed: v1 stored the
  total beside rows that could still change, and kept the two equal by hand.*
- **SETTLE-4** A cancelled or No charge job card has no bill, so its menu has no Bill
  (JOB-65), its bill's address opens the job card, and its PDF is not found. One that ended so
  after its bill was cancelled (SETTLE-59) shows, at its bill's address, only that bill's line
  (SETTLE-66), with its state and no sheet, so the bill its Paid bills row names is still
  found (PAID-25). *New (JOB-49, NOCHARGE-8).*

## The bill page

- **SETTLE-5** A job card's menu has Bill for the roles that see bills (SETTLE-47, JOB-65).
  It opens the bill page, and first saves what was typed and is not saved yet (JOB-72). *v1: the
  Invoice button, in the job card's head.*
- **SETTLE-6** The bill page is v1's: a bar with the back control, the bill's state
  (Preview or Settled), Settle bill, and a menu behind three dots with the job card, Change
  payments (decided 2026-12-12) and Cancel bill (SETTLE-61); under it, the bill as it
  prints: its title, date and number; the customer's name; the car's brand, model and
  plate, and the mileage; Job Performed, the done jobs, with the labour charge as its one
  subtotal; and the total. *v1: `invoice_template.html`, through the lab.* The letterhead, the PDF, its name,
  Share and WhatsApp: `docs/rules/printed-bill.md`.
- **SETTLE-7** A settled bill also shows the discount, labelled Discount, and the net,
  labelled Net. Its amount is never labelled Paid. A bill settled with no discount shows
  no discount line. Under them, the bill shows how it was paid, method by method. *v1,
  changed: v1 hid the discount and printed Paid with the amount received,
  so the bill would not invite more bargaining. The client wants every discount shown,
  with its label.*
- **SETTLE-8** Every amount on the bill shows its paise, like 17,800.00, because a
  customer adds up the column by eye (`docs/DESIGN.md`). *v1: `inr_exact`.*
- **SETTLE-9** The bill is titled Bill. Tax invoice is the title only for a workshop with
  a valid GSTIN (Phase 9). *v1, changed: v1's bill said Invoice.*

- **SETTLE-76** A Preview's page says in amber, over the sheet, what its total leaves out: "2
  jobs are not done, so they are not on this bill. 1 job has no amount, so this total is too
  low." A job put off for later is left out on purpose, so it is not counted (JOB-75). The paper
  never says it, and it stops nothing, not even Share. *New: the customer gets this paper before
  paying (PRINT-13), and a total that was too low is hard to take back. With the parts it also
  counts those not ordered and those with no price.*

## Before you settle

- **SETTLE-10** Settle bill first lists what is still not filled on the job card, because
  settling locks it (SETTLE-36): a car with no VIN, an empty mileage (JOB-22), no lead
  mechanic, each concern not marked Fixed, and each job not done, in the job card's own order
  (JOB-57). What stops the settle stands before them (SETTLE-72). A job put off for later is not
  listed (JOB-75). A card with nothing to list goes straight to the settle box. *v1:
  `settlement.py`. The VIN is new: once it is saved, Known plate fills it at the car's next
  visit. A job not done is new (ADR-0042): it stays off the bill, so this is the last check
  that it really was not done. v1, changed: a labour charge of 0 was on the list, and now a done
  job with no amount stops the settle (SETTLE-55). What a job's amount and the parts add to the
  list: SETTLE-73.*
- **SETTLE-11** Each thing not filled is one short phrase, like "no mileage", and a concern
  or a job is named by its own words, like "AC not cooling: not fixed" and "AC gas refill:
  not done". The head says how many things are not filled. *v1: `MISSING`, `NOT_FIXED`,
  `count`.*
- **SETTLE-12** The list never stops a settle. It has two ways on: Open job card, to fill
  them in, and Continue. Only an empty price and a part that is not ordered stop one
  (SETTLE-55). *v1: "Nothing here blocks", because a customer at the counter does not wait
  for a mechanic to tick a box.*
- **SETTLE-13** The list comes from one function. No list of settled bills with something
  not filled is kept: a settled bill always has its prices (SETTLE-55), and the rest was
  shown before settling and passed on purpose. *v1, changed: v1's live report also listed
  settled cards with gaps, under Billed but not filled, and a list that nobody must empty
  only grows.*
- **SETTLE-55** Four things stop a settle: a done job with no amount (JOB-73), a part with no
  customer price, a shop part with no shop price, and a part that is not ordered (PART-3).
  Settle bill names each one, with Open job card and no way on, and a settle sent anyway is
  refused. A 0 typed on purpose counts as filled, like that of a job whose labour sits on
  another job, or of a part given free. When the owners hide shop prices from Office (What
  Office sees), Office's settle names each part still without its shop price, shows no price,
  and says an owner fills it. *v1, changed: v1 settled with prices empty and listed the card
  later. A price is money, and it can still be found, on the shop's bill or by asking the shop,
  while the car waits for its bill; its settle then takes the day it was really paid
  (SETTLE-21). A part that was fitted, and that nobody marked ordered, would be left off the
  bill and off the shop's account, so it stops the settle too (decided 2026-12-31). The first is
  built; the three of the parts come with them (Phase 6).*
- **SETTLE-72** When something stops the settle, Before you settle shows that first, in red: "2
  things stop this settle. Put them right on the job card first." Each is named with what it
  lacks, like "Front brake pad replacement: no amount", and Open job card is the only way on.
  What only needs a look follows on sand: "Look at these too. They do not stop it." A settle
  that was sent from an older page opens it by itself. *New, as drawn in the lab (2026-12-31).*
- **SETTLE-73** The list also names, and never stops for: a part still on the way; a part priced
  0, so a 0 typed only to get past gets a second look; and a job that is not done and has an
  amount, with how much that leaves off the bill, like "AC gas refill: not done, so its 1,500 is
  not on this bill". A product has its own name there, because that is the job card's word, where
  the bill prints its category (PRINT-23). *v1, for a part on the way: it said "no dates". The
  others are new. The job's is built; the two of the parts come with them.*

## Settling

- **SETTLE-14** Office or an owner settles a bill in one step: they type what the customer
  paid, by method, and the rest of the bill is the discount. *v1: `update_bill_status`.*
- **SETTLE-15** The settle box has one money box for each payment method: Cash, UPI, Card
  and Bank transfer, each named in words, all empty at first. A bill can be paid two ways,
  or more. Each method with an amount is saved as its own payment. *v1, changed: v1 kept
  one amount and one method for each bill, so part cash and part UPI was saved as one
  method.*
- **SETTLE-16** A payment is above zero, because it is money that moved (ADR-0029). An
  empty box is no payment, and a bill needs at least one. A visit that ends with no money
  ends as No charge, with its reason (NOCHARGE-1); a card that should not exist is
  cancelled (JOB-49). *v1, changed: v1 read a 0 as "not paid" and put the card back to
  unpaid.*
- **SETTLE-17** The payments together are never more than the total. More is refused,
  naming the total. *v1, changed: v1 kept it and called it an
  overpayment.*
- **SETTLE-18** A bill whose total is 0 is never settled. The page says so: tick each job that
  was done on the job card, with its amount, or, if the visit is free, end it with No charge,
  with a button that opens No charge's question on the job card (NOCHARGE-4). *New.*
- **SETTLE-19** The discount is the total less the payments. It is saved on the bill as
  its own amount, before tax, and it may be 0. It is always less than the total, because a
  customer paid something (SETTLE-16), and PostgreSQL holds that. *v1: `discount_amount`.*
- **SETTLE-20** The discount is shown before it is saved. A settle with a discount answers
  first with a check: the total, each payment, the discount and the net, with two buttons,
  Go back and Settle bill. A settle with no discount saves at once. The server works this
  out, never a script. *v1, changed: v1's script worked out the discount while the amount
  was typed, and asked again only for a discount above 3,500. Here a script never works out
  money (`CONTRIBUTING.md`).*
- **SETTLE-21** The settle box has the date paid, starting at today, India time. The money
  date rules hold (CHANGE-13 to CHANGE-16, CHANGE-20): never in the future, Office no further back
  than the back-date limit, and never the day before from a box left open past midnight. It is
  also never before the job card's admitted date. *v1,
  changed: v1 took the moment of the tap, so a payment from Saturday typed on Monday was
  filed under Monday.*
- **SETTLE-22** The bill is dated the date paid. It also keeps the moment it was settled,
  and who settled it, so a back-dated bill keeps both its days and the edit window counts
  from the bill itself (CHANGE-10, CHANGE-17). *v1, changed: v1's bill printed the day the
  car came in.*
- **SETTLE-23** Settling ends the job card, open or completed: it becomes Settled, it leaves
  the live board or the Completed list, and its car is free at once for a new job card
  (JOB-4). A card still open is completed first, in the same step (COMPLETED-13). A Settled
  step is kept, with its time, who settled it and the lead mechanic at that moment (JOB-39,
  JOB-40). *v1, changed: v1 kept "paid" apart from "completed", and offered Complete and
  settle when they disagreed.*
- **SETTLE-24** After settling, the bill page shows the settled bill, with a notice and
  its sound. *v1: "Billing updated".*

## Saving once

- **SETTLE-25** A double tap or a slow network never settles a bill twice. The settle
  form's address holds the new bill's key, so a repeat shows the bill settled the first
  time, with the same notice. It is a repeat only when it holds the same payments and date
  paid: a box brought back by Back, sent again with other figures, is refused like a settle
  sent from another page after the bill was settled, saying who settled it and when. A repeat
  after the bill was cancelled settles nothing (SETTLE-63). *New.*
- **SETTLE-26** Went with ADR-0050: the settle box sent only the total it showed, and now it
  sends a stamp of its whole bill (SETTLE-75).
- **SETTLE-75** The settle box, and so the check, sends a stamp of all that its bill showed: the
  jobs and the parts with their figures, the total, and the names, the plate and the mileage
  that the bill will keep. The stamp is a few letters, other ones when anything of it is
  another. When any of it changed since, nothing is saved, and the box opens again on the bill
  as it is now, with what was typed: "This bill changed while you were settling, so nothing was
  saved. Its total is now 45,000.00. Close this box to look at the bill, then check the payments
  and settle again." So a job with 500 more beside a part with 500 less is seen too, though the
  total is the same. A box that comes back for a slip says it as well, and a send with no stamp
  is refused the same way. A bill that comes to 0 by now has no box to open (SETTLE-18), nor has
  one with a done job that has no amount by now (SETTLE-55): a notice says "Nothing was saved.",
  and the page why. What the bill does not keep, like a job that is not done or the customer's
  number, never stops a settle. *New (ADR-0050).*
- **SETTLE-27** A job card's save sent after the card was settled, like from a tablet left
  open, is refused, and nothing is saved. *New, like JOB-51.*

## The number

- **SETTLE-28** A bill gets its number when it is settled, never before: the letters INV,
  its financial year, and a count of at least four digits, like INV-26-27-0045. A financial
  year runs from 1 April to 31 March. *New (ADR-0030): the number comes when the bill is
  final, never when it is fully paid, because with Pay later a bill is final while part of
  it is still owed (Pay later, After).*
- **SETTLE-29** The count runs per branch and starts again at 0001 each financial year,
  from a counter row locked in the same transaction as the settle. Two bills settled at
  one moment never take one number, and a settle that fails uses no number. It is never a
  PostgreSQL sequence, which skips a number when a save fails. *New (ADR-0030), like
  JOB-6.*
- **SETTLE-30** The financial year is the one the bill's date falls in, so a bill dated 31
  March and typed on 1 April takes the next number of the year that ended. *New.*
- **SETTLE-31** A number is unique in its workshop, by PostgreSQL, at most 16 characters,
  as GST allows, and it never changes. *New (ADR-0030).*
- **SETTLE-32** A branch's own letters come with Branch screens, before a second place
  settles its first bill. Until then a number that repeats another bill's number in the
  workshop is refused. That alone is not enough: a second place that settled first in a
  new year would take that year's first number, and the first place's next bill would then
  be refused. So no second place settles before it has its own letters. *New, like JOB-9.*
- **SETTLE-33** The accountant confirms the letters and the format before GST starts. The
  accountant also says whether a back-dated bill may keep the next number: numbers follow
  the order bills are settled, so a bill dated Saturday and settled on Monday comes after
  Monday's earlier bills, and an owner's bill dated in a year that ended takes that year's
  next number. *New (ADR-0030).*

## The frozen copy

- **SETTLE-34** A settled bill keeps its own copy of what it prints about the customer and
  the car: the customer's name, the car's brand and model, the plate the job card came with,
  and the visit's mileage (JOB-22). A later change to those records, like a name fixed on
  another card, the car's next visit, a renamed brand (Brands and models, Phase 6), a customer's
  request to delete their data, or a plate changed on the job card after its bill was cancelled
  (SETTLE-59), never changes a settled bill. *New. The plate was added with Cancel bill
  (ADR-0043), because a cancel opens the job card to changes, and the mileage with the bill's
  own lines (ADR-0050).*
- **SETTLE-35** A preview reads the records as they are now. A settled bill reads only its
  copy and its own lines (SETTLE-74), and nothing of its job card but that card's number.
  *New.*
- **SETTLE-74** A settled bill keeps its own lines: each done job with its amount, and each part
  with its words as they print, how many, the customer's price for one, and the amount. It also
  keeps its total. The settle writes them once, and nothing changes them: not a change on the
  job card after its bill was cancelled (SETTLE-59), not another word for a category (STOCK-2),
  and not what is put right on a part's shop side (PART-11). The lines add up to the total, and
  so do the payments with the discount; a test holds both. A bill settled before each job had an
  amount (JOB-73) keeps its whole labour charge on its first job's line, because a bill prints
  only the sum, or, with no job done, on a line of its own with no words, for which nothing
  prints. *New (ADR-0050): before it, a bill read its jobs, its labour charge and its mileage from
  its job card, so a cancelled one forgot them when the card changed. The first parts come with
  the parts (Phase 6).*

## The settled job card

- **SETTLE-36** A settled job card is locked: every box is locked and looks it, and a send
  is refused (SETTLE-27). Its page says Settled, with who settled it and when, and its Bill
  button. The bill's number and date are on the bill page, because a job card never reads
  its bill (`docs/ARCHITECTURE.md`, layers). It opens again only when its bill is cancelled
  (SETTLE-59). With the parts, a part's shop side stays open on it, because the shop's paper
  comes later and the bill never reads it (PART-11). *v1: the Financial Lock.*
- **SETTLE-37** A settled job card is never cancelled (JOB-52) and never moves to another
  car (KNOWN-17). *v1.*

## Changing a settled bill

- **SETTLE-38** A settled bill can be changed in one way, from its bill page: its payments and
  its date paid, with Change payments. Office may do it within the edit window, which starts
  when the bill was settled; after that only an owner may (CHANGE-9). A bill that is wrong in
  anything else is cancelled, and its job card is put right and settled again (SETTLE-56,
  SETTLE-59). *v1: settling a paid bill again, the Financial Lock, and `delete_window`.*
- **SETTLE-39** Change payments opens the settle box with the payments and the date paid
  as saved, and a box for why. The same rules hold (SETTLE-15 to SETTLE-20): the discount
  becomes the bill's total, which never moves (SETTLE-74), less the new payments, and a change
  that leaves a discount answers first with the check, which also shows what each changed
  figure was. The date paid follows SETTLE-54. *v1, changed: v1 settled a paid bill again, with
  no check and no reason.*
- **SETTLE-40** A settled job card is never opened for a change while its bill stands. *v1,
  changed: v1 could unlock one for a save, and until 2026-12-31 this rule planned the same, as
  Change job card. It would move stock and shop money under a paid bill, for mistakes that
  Cancel bill puts right already, so it is never built (ADR-0050).*
- **SETTLE-41** Every change to a settled bill asks why (CHANGE-5), and is kept in the
  change history with what it was and what it became: the discount, each payment and the date
  paid. A save that moves none of these keeps nothing. Its total and its copy never move
  (SETTLE-34, SETTLE-40). *v1, changed: v1 kept the money that moved, with no reason.*
- **SETTLE-42** A change keeps the moment the bill was settled, so the edit window never
  starts again. *v1: `test_a_re_settle_keeps_the_day_the_bill_was_settled`.*
- **SETTLE-43** A settled bill's copy is made once and never again (SETTLE-34). *New. Until
  2026-12-31 a change of its job card was to make it again (SETTLE-40).*
- **SETTLE-44** A change never moves a bill into another financial year, because its
  number belongs to its year. *New.*
- **SETTLE-45** A change runs in one locked transaction, so two changes at one moment
  never undo each other, and a repeat changes nothing twice. *New.*
- **SETTLE-46** Office past the edit window sees why, in place of the buttons that change
  the bill (ROLE-12, CHANGE-12). *v1: `settle_past_window`, `unlock_past_window`.*
- **SETTLE-52** A change sent after someone else changed the bill's payments or its date
  paid is refused whole, and the box opens again with them as they are now. It is never
  merged box by box, like a job card's save (JOB-43), because the discount comes from all
  the payments together, and the check showed one discount. A send that finds the bill
  already as it typed it, because someone else made the same change, is refused the same
  way, so nothing is kept in its name. The box's address holds the new change's key, so a
  double tap shows the change kept the first time, with the same notice, also when someone else
  changed the bill after it. A box brought back by Back and sent again with other figures, or
  with another reason, is no double tap: it opens again with the bill as it is now, under a new
  key, so it is never answered as changed. Past the edit window the page has no box to open, so
  it says that nothing was saved. A send that changes nothing saves nothing, needs no reason, and
  says so. *New: v1 saved over it.*
- **SETTLE-54** A change asks the date rules only about a date paid that was changed, on the
  day it is changed: SETTLE-21 and SETTLE-44. A date left as it was is never judged again,
  because money never becomes past the limit as time goes by (CHANGE-17). So the date box
  takes the saved date, even one Office could not type today. *New.*

## Cancelling a bill

- **SETTLE-56** Cancel bill puts right a bill settled by mistake: the wrong car, a bill
  settled before the customer paid, or wrong figures on the job card. A mistake only in the
  payments or the date paid is put right with Change payments, which keeps the number
  (SETTLE-39). *New (ADR-0043). v1, changed: v1 had no Cancel, and Office settled the bill
  again with 0.*
- **SETTLE-57** A cancelled bill keeps its number, its date paid, its own lines with their
  total (SETTLE-74), its payments, its discount, its frozen copy (SETTLE-34) and who settled it
  and when, and shows as Cancelled, with who cancelled it, when and why. It is final: never
  changed, cancelled again or brought back. *New (ADR-0043). v1, changed: v1 emptied the card's
  money, so nothing of the bill was left.*
- **SETTLE-58** A cancelled bill counts in nothing: no figure of a list, no discount audit,
  no report and no money total (SETTLE-69). *New (ADR-0043).*
- **SETTLE-59** A cancel sends its job card back to the Completed list, open to changes, with
  a Bill cancelled step (JOB-39). A close of its follow-up stays: Cancel bill puts right the
  bill, not the work left, so a follow-up already closed stays closed when the card is settled
  again (FOLLOW-3). Settled again, the card gets a new bill with the next number (SETTLE-28).
  Its settle box opens on today, so it says what the cancelled bill said, its day and each
  payment: "If the customer paid on that day, pick that day here." On a day too far back for
  this person (CHANGE-15), it says that an owner has to settle it. So a job card may have
  several bills, and at most one that is not cancelled, by PostgreSQL. *New (ADR-0043); the
  line in the box: decided 2026-12-22. An undone No charge forgets the close (NOCHARGE-11),
  because the undo changes what the visit was.*
- **SETTLE-60** Office may cancel a bill within the edit window, which starts when the bill
  was settled; after that only an owner may (CHANGE-9 to CHANGE-12). Office past it sees why,
  in place of Cancel bill (SETTLE-46). Office also needs a bill whose day it may still date
  money on (CHANGE-21), because its job card is settled again on that day: a bill that an owner
  settled today for a day 10 days back is an owner's to cancel. Its page then says "Dated 22 Dec
  2026. Office can cancel a bill only up to 3 days back. Ask an owner." Change payments stays: a
  change may keep the day, or move it with a reason that is kept (SETTLE-54), and the bill is
  then judged by its new day, on which Office can settle it again. Cancel bill is its own
  permission, so a role added later may settle without cancelling. *v1: the same window for
  settling again with 0. The day is new (decided 2026-12-31).*
- **SETTLE-61** Cancel bill is the last row of the bill's menu, in red, after a thin line. It
  asks first, on a card over the page: what Cancel bill is for and what it does, that the
  payments alone are put right with Change payments, and a reason that must be typed, up to
  255 characters (CHANGE-5). Its two buttons say Keep bill and Cancel bill. A GET on its
  address shows the bill page with that question open, so it works with no script. *New, as
  Cancel job card (JOB-50).*
- **SETTLE-62** A cancel names its bill, so a late send never cancels the bill made after it.
  A send that finds the bill cancelled already changes nothing and says so. *New.*
- **SETTLE-63** A settle or a Change payments send made before the bill was cancelled, like
  from a tab left open, saves nothing and says the bill was cancelled (SETTLE-25,
  SETTLE-52). The settle box says how many cancelled bills of the card it knew of, so a box
  opened before a cancel saves nothing whatever its key, and the change box says which bill it
  opened on. *New.*
- **SETTLE-64** A cancel keeps nothing in the change history table: the bill keeps every
  figure, and who, when and why, and it never changes again. The change history page reads
  cancelled bills from the bills (CHANGE-8). *New (ADR-0043), as for back-dated money
  (CHANGE-17).*
- **SETTLE-65** A cancelled bill's total is the one it keeps (SETTLE-74), never what its job
  card comes to, which may change after the cancel. A bill's total always equals its payments
  plus its discount (SETTLE-19, SETTLE-39), cancelled or not, and a test holds it. *New
  (ADR-0043). Until a bill kept its total, those two added up were a cancelled one's.*
- **SETTLE-66** The bill page of a job card with a cancelled bill says so, in one line for
  each, newest first, like "INV-26-27-0045 was cancelled by Office on 13 Dec 2026, 10:30
  AM: wrong car", with what it said behind a tap: the date paid, the total, the discount, the net,
  each payment, and who settled it and when. A cancelled bill has no page of its own and no
  PDF. *New.*
- **SETTLE-67** After a cancel, the bill page shows the job card's bill again, a Preview,
  with a notice that names the bill cancelled and says the card waits on the Completed list
  to be settled again. *New.*

## The sales register

- **SETTLE-68** One sales register: every sale is a settled bill in its branch's one series
  of numbers (SETTLE-28, SETTLE-29). There is no second series, and no bill is left out of
  the reports. Any money a customer pays gets a bill; a visit with none ends as No charge
  (NOCHARGE-1). *New (ADR-0043).*
- **SETTLE-69** Every report, list figure and export reads the same bills, through one
  rule: a bill not cancelled counts, and a cancelled one is listed with its number, marked
  Cancelled, and counts in nothing. Every query on bills, their lines or their payments says
  which it reads, and a test reads every query (`tests/test_queries.py`). *New (ADR-0043).*
- **SETTLE-70** In each branch and financial year, the bill numbers run from 0001 to the
  last one given, with no gap: a cancelled bill keeps its number, and a settle that fails
  uses none (SETTLE-29). A test holds it. *New.*

## Paid bills

- **SETTLE-53** Paid bills, the list of settled bills, so a settled bill can be found. Its
  rules are in `docs/rules/paid-bills.md` (PAID-3 to PAID-12). *Moved there with Pending and
  paid bills (Phase 6); it began here as a plain list.*

## Who may do what

- **SETTLE-47** Office and owners see bills and settle them (ROLE-19). Floor never sees a
  bill, its Bill button or any money on a settled card (ROLE-16). *v1: `office_required`.*
- **SETTLE-48** Changing a settled bill after the edit window needs an owner's permission.
  No page asks for a role by its name (ROLE-7). *v1: `is_owner` in `delete_window`.*
- **SETTLE-49** The bill page only shows: it answers a GET (ROLE-5). Settling and each
  change are pages of their own that save. *New.*
- **SETTLE-50** A bill of another workshop or another branch is never found (ROLE-10).
  *New (ADR-0023, ADR-0028).*
- **SETTLE-51** A longer bill never means more queries (`tests/test_query_counts.py`).
  *New.*

## Left out for now

- The parts, with what they stop and name before settling (SETTLE-55, SETTLE-71 to SETTLE-73,
  SETTLE-76): the next steps of Phase 6.
- What a cancelled bill was for, among what its line says (SETTLE-66): it keeps its own lines, so
  they can show there when someone asks.
- The alerts for a large discount, a changed bill, a cancelled bill and a back-dated
  payment: with the bell (Phase 6). The large discount line comes first, with the discount
  audit (PAID-14).
- The accountant's export: every bill of a period in number order, a cancelled one marked
  Cancelled (SETTLE-69). With the reports, or with GST (Phase 9).
- A bill already in a filed GST return is put right with a credit note, not cancelled, as
  the accountant confirms: GST (Phase 9).
- Pay later, for a customer who pays part of a bill later: After (`docs/MODULES.md`).
  Until then a bill is settled when the whole agreed amount is paid, and money still owed
  is never typed as a discount, because the debt would be lost.
- Other bill designs: a standard design for every new workshop, with its own logo, details
  and colour, and a few ready designs if workshops ask (SaaS, `docs/MODULES.md`). The
  client's design is used only for the client (ADR-0032).
- Warranty cards, which are never settled: After.
- Tax on the bill: GST (Phase 9).
