# Rules: pending and paid bills

The rules of the Pending and paid bills module and the Discount audit module
(`docs/MODULES.md`), taken from v1 and checked in v1's code: `pending_payments_list` in
`workshop/views/pending.py`, `paid_bills_list` in `paid.py`, `audit_high_discounts` in
`audits.py`, `JobCard.HIGH_DISCOUNT_AMOUNT` in `workshop/models.py`, their templates, and their
tests. It builds on Settle bill (`docs/rules/settle-bill.md`), whose SETTLE-53 began Paid bills,
and on the period filter (`docs/rules/period.md`). Words: `docs/GLOSSARY.md`. The code:
`apps/billing/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

## Pending bills

- **PAID-1** The cars waiting for their bill are the Completed list (COMPLETED-20). v1's Pending
  Bills listed the same cars, completed and not paid, so there is no second page. *v1, changed:
  v1's page also held Fleet accounts' tools, which are not rebuilt (`docs/ARCHITECTURE.md`, Left
  behind).*
- **PAID-2** v1's Total Outstanding is left out for now. It always reads higher than what comes
  in, because the discount is agreed at payment, and a completed card may still have a price to
  fill (SETTLE-55). What customers owe comes with Overview (After). *v1: "Total Outstanding", the
  total less what was received, over every card listed.*

## Paid bills

- **PAID-3** Paid bills lists the settled bills of this branch, one row for each. It is in the
  menu's Money section, for Office and owners (SETTLE-47). *v1: `office_required`. SETTLE-53
  began it as a plain list.*
- **PAID-4** Office sees the bills settled in the last 7 days, counted from the moment each was
  settled, so every bill Office may still change is on its list (CHANGE-9). It has no period
  filter, and the server keeps to the 7 days whatever the address says (ROLE-20). The head says
  Settled in the last 7 days. *v1: "Last 7 Days", which the address could not widen. v1, changed:
  v1 counted 8 dates from the date paid; here the 7 days count as the edit window does, from the
  moment settled (CHANGE-10), so a bill an owner dated far back today is still there.*
- **PAID-5** Owners have the period filter, Today first, with every period
  (`docs/rules/period.md`). It reads each bill's date paid, never the moment it was settled, so a
  payment from Saturday typed on Monday is Saturday's, as its bill is dated (SETTLE-22). *v1:
  Today first, on the date paid. v1, changed: All time in the menu (PERIOD-1).*
- **PAID-6** Newest first by the date paid, then by the moment settled. 45 to a page; a page that
  is not a number is the first, and one past the end is the last. *v1: the date paid first, 45 to
  a page.*
- **PAID-7** The head says Paid bills, with the count of bills in the period, or in Office's 7
  days, leaving out a cancelled bill (PAID-25). A search changes the list, not the count; how many it found is told to a screen reader
  (`docs/DESIGN.md`), as on the Completed list (COMPLETED-23). *v1: a pill with the period and the
  count. v1, changed: v1's count followed the search.*
- **PAID-8** Owners also see the period's figures in the head: the total, the discount and the net
  of its bills, each added up from the bills of the period that are not cancelled (SETTLE-58),
  each time the page is read, whatever the search. Office sees no figures. *v1, changed: v1 showed no money total, removed because
  Fleet accounts made it wrong. Here every bill is paid in full at once, so the figures are exact,
  and until Overview (After) they are the owners' one place for a period's takings (decided
  2026-12-12).*
- **PAID-9** The search finds a bill by its number, its job card's number (ADR-0030), the plate,
  the customer's name, the car's brand or model as the bill keeps them (SETTLE-34), or the car's
  chassis code or VIN. Every typed word must be found in one of them, in any order, capitals
  or not, and a plate with or without its spaces and dashes (JOB-16). It finds as the person
  types, as every list search does (`docs/DESIGN.md`), inside the period (PERIOD-15). With no
  settled bill at all, there is no search and no period. *v1: the plate, the customer, the brand,
  the model, the chassis code, the VIN and the bill number, 300 ms after the last key. v1,
  changed: the job card's number too, and a plate as JOB-16 reads it.*
- **PAID-10** A row shows the car's colour dot (JOB-21), its brand and model and its plate, the
  bill number, the customer's name when there is one, the date paid, how it was paid (each method,
  in the settle box's order, like Cash, UPI), the total and the net. Office sees the same row.
  *v1: the colour stripe, a Paid badge, the date paid, one method, the car, the plate, the bill
  number, the customer or a dash, Total Bill and Amount Paid. v1, changed: no badge, because every
  row is paid; each method, because one bill may be paid two ways (SETTLE-15); the words Total and
  Net (`docs/GLOSSARY.md`); the dot is our look (ADR-0036).*
- **PAID-11** A tap on a row opens its bill page. The bill page's back control returns to Paid
  bills as it was left: the same period, search and page. Only Paid bills' own address keys are
  carried, so the control can never lead to another page or site. *v1: `?back=`, the list's
  address. v1, changed: v1 carried any address.*
- **PAID-12** An empty list says what puts a bill on it: No paid bills yet, and A bill shows here
  once it is settled. A period with no bill says so in the period's words, like No bills paid
  today; Office's says No bills settled in the last 7 days. A search that finds nothing says No
  paid bill matches, with Clear the search, and offers to search all time (PERIOD-16). *v1,
  changed: v1 said "No paid bills found." and "Try adjusting your search or filter." for all of
  them.*
- **PAID-25** A cancelled bill stays on Paid bills, in its place by its date paid, with Cancelled
  where its payments show, its plate as it printed (SETTLE-34), and its total and net as they
  were, muted (SETTLE-65). The search finds it by its number and its plate, so a cancelled bill
  a customer holds is still answered. It counts in neither
  the count nor the figures (PAID-7, PAID-8). A tap opens its job card's bill page, which says it
  was cancelled (SETTLE-66). *New (ADR-0043).*

## The discount audit

- **PAID-13** The discount audit lists the bills of this branch settled with a large discount. It
  is how owners learn of a large discount given by mistake, so the loss can be stopped (decided
  2026-12-12). *v1: `audit_high_discounts`.*
- **PAID-14** A discount is large when it is above the workshop's large discount line, which is
  3,500 rupees unless a workshop chose its own. A discount of exactly the line is not large. One
  function answers it, for the audit now and for the large discount alert with the bell. *v1:
  `JobCard.HIGH_DISCOUNT_AMOUNT`, one constant shared by the audit, the alert and the settle
  confirmation, above and not equal. A flat rupee line, an owner's choice of 2026-08-10 in place
  of 30% of the bill: "what an owner wants to be told about is money".*
- **PAID-15** The line is the workshop's own setting (ADR-0024), 3,500 until it chooses its own.
  Only an owner changes it, and the change is kept, as for the edit window (CHANGE-18): built when
  the owners want its box on the page Settings (PART-32). A changed line changes which bills the
  audit lists, from then on, and never changes a bill. *New: v1 had one constant for its one
  workshop.*
- **PAID-16** Only owners open it (ROLE-21), from a row in the menu's Money section, after Paid
  bills. Office never sees its way in. *v1: `owner_required`, with its one way in on Paid Bills'
  three-dot menu, shown only to owners: "A menu entry Office can see but not open is worse than no
  entry at all." v1, changed: a menu row.*
- **PAID-17** Its periods are This year, first, then Last year and Custom range (PERIOD-2): a
  discount is reviewed later, and a shorter period would nearly always be empty. It reads each
  bill's date paid. *v1.*
- **PAID-18** Newest first by the date paid, then by the moment settled, so a new large discount
  is on top. 45 to a page. No search. *v1: newest first, no search. v1, changed: 45 to a page, as
  on every list, where v1 put every row on one page.*
- **PAID-19** The head says Discount audit, then the line, like Discounts above 3,500, and the
  count of bills in the period. *v1: "Showing paid bills that gave away more than ₹3,500." v1,
  changed: the count.*
- **PAID-20** A row shows the car's colour dot, its brand and model and its plate, the bill number,
  the date paid, the total, the net, and the discount with its share of the total in whole
  percent, rounded half up; a share under half a percent reads under 1%. It also shows who settled
  the bill. A tap opens its bill page, whose back control returns to the audit as it was left
  (PAID-11). *v1: the car, the plate, Billed on, Total Bill, Received, the discount, and a View
  Invoice button. v1, changed: the share of the bill, so a mistake stands out at once, and who
  settled it, so the owner knows whom to ask (decided 2026-12-12); the bill number; the whole row
  opens the bill.*
- **PAID-21** An empty audit says so, with the line and the period, like No discount above 3,500
  this year. *v1: "All Clear!" and "No high discount bills found for this time period."*
- **PAID-26** The discount audit never lists a cancelled bill: its discount was never given
  (SETTLE-58). *New (ADR-0043).*

## Who may do what

- **PAID-22** Paid bills and the discount audit only show: each answers a GET (ROLE-5). *New.*
- **PAID-23** A bill of another workshop or another branch is never listed, counted or added up
  (ROLE-10). *New (ADR-0023, ADR-0028).*
- **PAID-24** A longer list never means more queries (`tests/test_query_counts.py`). *New.*

## Left out for now

- Bills still owed, and their list: Pay later (After, `docs/MODULES.md`).
- What customers owe for the cars waiting for their bill: Overview (After).
- The large discount alert to the owners, from the same line (PAID-14): with the bell (Phase 6).
- A box for the large discount line on the page Settings (PART-32): only if the owners want it there.
- No charge visits: they have no bill, so they are never on Paid bills (`docs/rules/no-charge.md`).
  A visit that left a job not done is on the Follow-up list (`docs/rules/follow-up.md`).
- The money by payment method, like the cash in hand: the Cashbook, and Overview (After).
