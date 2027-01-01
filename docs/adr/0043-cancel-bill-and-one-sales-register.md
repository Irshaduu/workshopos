# 0043: Cancel bill, and one sales register

**Status:** Accepted (2026-12-13). It builds the Cancel bill that ADR-0032 left for Phase 6.
ADR-0050 changes three lines: a bill keeps its total, a cancelled one too; a cancel by Office asks
the bill's day; and Change job card was checked again, as it asks, and is never built.

## Context

- ADR-0032 made a bill a record of its own, made when its job card is settled, one bill for each
  card for now, and left Cancel bill (Phase 6) to let a card be billed again under a new number.
- ADR-0030 gave a bill its own number, like INV-26-27-0045, given when the bill is final, from a
  counter for each branch and financial year; a settle that fails uses no number. GST's Rule 46
  asks for a consecutive serial number, unique in a financial year, and a cancelled invoice number
  stays in the series and is reported as cancelled.
- A bill can be settled by mistake: the wrong car, a bill settled before the customer paid, or
  wrong figures on the job card. Today none of these can be put right. A settled card is locked
  (SETTLE-36), Change payments needs at least one payment above zero (SETTLE-16), and Change job
  card is not built (SETTLE-38).
- v1 had no cancel. Office settled the bill again with 0 within 24 hours, and an owner at any time;
  the card went back to unpaid and kept its number, because v1 numbered the card. In v2 the same
  would give one number to two bills, and a bill already sent to the customer would carry a number
  that later means another bill.
- Accounting systems keep a cancelled invoice in the books, marked, rather than delete it: Tally
  cancels a voucher, Zoho Books voids an invoice. Once a GST return that holds an invoice is filed,
  the practice is to correct it with a credit note or an amendment, not to cancel it.
- v1's owners decided on 2026-09-22 that Office does the day's money, and that changing older money
  is an owner's (CHANGE-9).
- A settled bill's total always equals its payments plus its discount. Settling and Change payments
  both make the discount the total less the payments (SETTLE-19, SETTLE-39), and the card is locked
  while it is settled.
- A sales record that leaves some bills out, or a second series of bills, hides sales from the
  accounts and from GST. No report or export is built yet. Paid bills' figures and the discount
  audit are the first pages that add up many bills; the cashbook, Overview, the profit pages and
  the accountant's export will follow.

## Decision

- **Cancel bill puts right a bill settled by mistake.** The bill keeps its number and every figure:
  its date paid, its payments, its discount and its frozen copy. It shows as Cancelled, with who
  cancelled it, when and why. It is final: never changed, and never brought back.
- **A cancelled bill counts in nothing:** no figure of a list, no audit, no report and no money
  total. It stays in its branch's series, so the numbers have no gaps.
- **Its job card goes back to the Completed list,** open to changes, with a Bill cancelled step.
  Settled again, it gets a new bill with the next number. So a job card may have several bills,
  and PostgreSQL holds that at most one is not cancelled.
- **Office may cancel within the edit window, an owner at any time,** with a reason that must be
  typed: the rule of every change to money (CHANGE-9). Cancel bill is its own permission, so a role
  added later may settle without cancelling.
- **A cancel names its bill,** so a late send never cancels the bill made after it, and a repeat
  changes nothing.
- **The bill keeps its cancel.** Nothing goes into the change history table: the bill keeps every
  figure, and who, when and why, and it never changes again. The change history page reads
  cancelled bills from the bills, as it reads back-dated money from its records (CHANGE-17).
- **A cancelled bill's total is read from its own payments and discount,** never from its job card,
  which can change after the cancel. So the total is still never stored (ADR-0032).
- **One sales register.** Every sale is a settled bill in its branch's one series of numbers. There
  is no second series, and no bill is left out of the reports. Any money a customer pays gets a
  bill; a visit with none ends as No charge. Every report, list figure and export reads the same
  bills: those not cancelled count, and a cancelled one is listed with its number, marked
  Cancelled. Every query on bills says whether it reads cancelled bills too, as every query says
  its workshop, and a test reads them all.

## Consequences

- Easier: one way puts right any bill settled by mistake. The numbers stay one unbroken series, as
  GST asks, and a number never means two bills.
- Change payments stays for a mistake only in the payments or the date paid: it keeps the number.
- A customer may hold a cancelled bill's PDF. Paid bills still finds its number, marked Cancelled,
  and the job card's new bill is sent again.
- Harder: every query on bills must say which bills it reads. Three reads change at once, because a
  card may now have several bills: the bill of a card, the settle's repeat and Change payments'
  bill.
- Change job card (Phase 6) is checked again when Parts on the job card starts. A wrong settled
  card can now be put right by Cancel bill, a change on the Completed list and a new settle, with no
  special editing of a settled card that moves stock and shop money.
- A cancel moves no stock and no shop money: the parts stay on the job card, which goes back to the
  Completed list.
- A bill gets three columns, when it was cancelled, by whom and why, each with a database default,
  so older code still saves a bill. A job card's step gets one more kind.
- Later: the owners' alert for every cancelled bill comes with the bell (Phase 6), like a cancelled
  card's (JOB-64). With GST (Phase 9), a bill in a filed return gets a credit note instead, as the
  accountant confirms. Pay later (After) decides for a bill with later payments. The accountant's
  export, in number order, comes with the reports or GST.
