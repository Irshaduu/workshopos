# 0050: A settled bill keeps its own lines and its total

**Status:** Accepted (2027-01-01). For a settled bill it replaces the line of ADR-0032 that the total is never stored,
and it answers what ADR-0032 and ADR-0043 left open: Change job card is never built.

## Context

- A settled bill keeps its number, its date, its discount and a copy of the customer and the car (ADR-0032). Its jobs, its
  labour charge and its mileage are read from the job card each time, because a settled card is locked.
- Cancel bill opens that card again (ADR-0043). A cancelled bill then reads what the card says now. Its total is safe, in
  its payments and its discount, but what it was for is gone, and so is its mileage. Neither can be filled in later.
- With parts, a bill's rows stand in the records of three apps, and some of those change after the settle for a good reason.
  A category gets another word (STOCK-2), and it is the word that the bill prints for a product (PRINT-23). Every such change
  would have to ask first whether a paid bill reads it.
- A settle compares only the total that the person saw with the total now. So a job with 500 more and a part with 500
  less pass, and what is settled is another bill than the one that was read.
- Paid bills adds up many bills in one query, the total and the discount together. With parts that query would join each
  bill to its rows, and its discount would count once for every row.
- v1 could unlock a settled job card for one save. ADR-0032 planned the same with this step, as Change job card. It would
  move stock and shop money under a paid bill, work out the discount again and make the bill's copy again. Since then
  Cancel bill is built, and it puts the same mistakes right.
- Two shop systems that were looked at, ALLDATA and Paladin, take a wrong invoice back whole and bill it again (their own
  help pages, on 2026-12-31).

## Decision

- **A settled bill keeps its own lines.** The settle writes them once, in its own transaction: each done job with its
  amount, and each part with the words it prints, how many, the price of one and the amount. The bill keeps its total and
  the mileage beside them.
- **A settled bill and a cancelled one read only those,** and nothing changes them after the settle. A preview is still
  worked out from the job card each time it is read, and is no record.
- **PostgreSQL holds what it can:** a total above zero, and a part's amount that is its quantity times its price, rounded
  half up. A test holds the rest: the lines add up to the total, and so do the payments with the discount.
- **The settle compares all that it showed,** by one stamp of the whole bill, its lines, its figures and its names, and no
  longer only the total.
- **A settled job card is never changed.** A wrong job, price or part on it is put right with Cancel bill: the card opens
  again, is put right, and is settled again with the next number. A mistake in the payments alone stays with Change
  payments. What a shop asked for a part, its days and its shop are not on the bill, so they are put right on the part
  itself, at any time (ADR-0052).
- **Office cancels a bill only when it could settle it again on the same day.** So a cancel asks the bill's day too, as the
  delete of a payment to a shop does (CHANGE-21). An owner may always cancel.

## Consequences

- Easier: a paid bill says for ever what it said. A shop price, a product's name and a category's word stay free to
  change, and no code has to ask whether a bill reads them.
- Easier: a list of bills reads its totals from one column, and no join repeats a discount.
- Easier: a tax invoice needs the figures of each line (GST, Phase 9), and now they have a home.
- One fact stands twice, on the job card and on its bill, and that is meant: the bill is what was agreed that day. The two
  can differ only after a cancel. Then the bill is right about that day, and the card about today.
- ADR-0032 stored no total, because v1's stored total drifted from its rows. Here neither the lines nor the total change
  after the settle, so nothing can drift.
- Harder: a mistake that is found after the settle costs a new bill number, and the payments are typed again. The settle
  box says what the cancelled bill said, so they can be copied (SETTLE-59).
- The bills settled before get their lines from their job cards, by the migration. Until each job has its amount
  (ADR-0051), the whole labour charge stands on the first job's line, or on a line of its own when the bill has no job,
  because a bill prints only the sum.

## Looked at and left

- **Only the total stored:** a cancelled bill would still forget what it was for, and each word that a bill prints would
  need a rule of its own.
- **The records locked when their bill is settled:** a shop price must stay open, because the shop's paper comes later.
- **The PDF kept as the record:** nothing can add it up or search in it.
- **Change job card:** a second set of rules for the same mistakes, and the only one that moves stock and shop money under
  a paid bill.
