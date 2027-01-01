# Rules: no charge

The rules of the No charge module (`docs/MODULES.md`), new in v2: v1 had no such ending, and
deleted a card that ended with no money (JOB-49). It comes from the client's request that a
free scan be charged when the car comes back, agreed on 2026-11-27 and made simpler on
2026-12-12: the work left goes to the Follow-up list (`docs/rules/follow-up.md`), from each
job's Done tick (ADR-0042). It builds the job card's No charge state (JOB-3). Words:
`docs/GLOSSARY.md`. The code: `apps/jobs/`, with the bill page's words in `apps/billing/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

## No charge

- **NOCHARGE-1** A job card ends as No charge when someone looked at the car or worked on it,
  and the customer pays nothing: a free check, with the scanner or on the lift, or work that
  takes no customer payment, like the workshop's own car, a demo car or a free redo. It keeps
  its number and everything on it, gets no bill number (ADR-0030), and has ended: it is
  locked, it leaves the live board and the Completed list, and its car is free at once for a
  new card (JOB-3, JOB-4). *New.*
- **NOCHARGE-2** Cancel is only for a card that should not exist: the car left before anyone
  looked at it, or the card was made by mistake (JOB-49). One question tells the two apart:
  did anyone look at the car? *New.*
- **NOCHARGE-3** No charge is a row of the job card's menu (JOB-65), after Bill, for Office and
  owners, while the card has not ended and comes to 0, worked out as its bill's total is
  (SETTLE-3). So it never shows beside Settle, and a done job that has a price is never made
  free with one tap: its price is taken off first. A job that was quoted and not done does not
  hold it back, because a customer who refuses the work pays nothing, and the question names it
  (NOCHARGE-5). *New. A button always there could be pressed by mistake. It is in the menu
  because it ends the card, as Cancel does, and staff look there for a visit with no bill.*
- **NOCHARGE-4** A bill of 0.00 says so on its page (SETTLE-18), with a No charge button for
  Office and owners that opens the job card with No charge's question open. *New.*
- **NOCHARGE-5** No charge asks first, on a card over the page, with a reason that must be
  typed, up to 255 characters, like Free check, normal for this model. An amount an owner names
  for the check, to charge at the car's next visit, goes in the reason too. Its words say what
  it does: the customer pays nothing, the card keeps its number, and a job not done stays for
  the car's next visit. So that no work ends free by mistake, they also name each priced job
  that nobody ticked, with its amount, "Not ticked done: Clutch overhaul (14,900). If the work
  was done, tick it on the job card first.", and each done job with no amount, "Done, with no
  amount yet: Scanning. If the customer pays for it, type its amount first." Its two buttons say
  Keep job card and No charge. A GET on its address shows the job card with the question open,
  so it works with no script. *New, like Cancel (JOB-50). A typed reason, not a list of kinds:
  staff should not stop to sort a visit into a kind, and the reports can read the words later.
  With the parts (Phase 6) the question names each part that has no price yet too. What was
  bought or used for the car stays as it is: the shop is owed, and the shelf gave. A part that
  is not ordered stays on the card, as the record of what was found.*
- **NOCHARGE-6** No charge on a card still open completes it first, in the same step: it keeps
  a Completed step, then its No charge step (JOB-39), each with who acted and the lead
  mechanic then (JOB-40), and a hold ends with its Off hold step (BOARD-26). *New, like a
  settle (COMPLETED-13).*
- **NOCHARGE-7** A No charge card's page says No charge, with who and when, and for Office and
  owners the reason, as a cancelled card says Cancelled (JOB-51). Floor sees no reason, because
  it may name an amount (NOCHARGE-5), and Floor never sees a price (ROLE-16). Every box is
  locked and looks it, and a send is refused. *New.*
- **NOCHARGE-8** A No charge card has no bill: its menu has no Bill, its bill's address opens
  the job card, and its PDF is not found (SETTLE-4). One that ended so after its bill was
  cancelled shows that bill's line at its bill's address instead (SETTLE-4, SETTLE-66). *New.*
- **NOCHARGE-9** Its jobs keep their ticks (JOB-68). A job not done stays as the record of work
  found and not done, and the car's next card shows it (FOLLOW-1). *New (ADR-0042).*
- **NOCHARGE-10** The owners get an alert for each No charge, with the reason and what the card
  held, as for a cancel (JOB-64), so a free visit never passes without them knowing. *New.
  Built with the bell (Phase 6).*
- **NOCHARGE-11** An owner may undo a No charge, from the job card's menu, after a question:
  the card goes back to Completed, waits for its bill on the Completed list, and keeps a No
  charge undone step (JOB-39). The No charge step keeps its reason, who and when, so an undo
  loses none of them. A close of its follow-up is forgotten, because a card back on the
  Completed list is no visit: when it ends again, what it leaves not done is a new follow-up
  (FOLLOW-3). Office may not, because the owners decide what is free. *New:
  No charge shows on every card that comes to 0, and a card Floor makes comes to 0 until
  Office prices it (JOB-54), so a slip is likelier than with Cancel, which is never undone
  (JOB-51).*
- **NOCHARGE-12** An undo is refused while the visit's inspection job is on a later card that is
  not cancelled (FOLLOW-6), and the refusal names that card, so a check is never charged twice.
  Once that card is cancelled, or the job is taken off it, the undo is allowed (FOLLOW-3). *New.
  Built with Follow-up, the first module that adds an inspection.*
- **NOCHARGE-13** A double tap or a slow network ends a card once. A send that finds the card
  already No charge changes nothing and says so. A settled or cancelled card is never made No
  charge, and a card that comes to more than 0 is refused, naming its total, in plain words. The
  send says what the question said of the jobs, and when one was ticked, priced or added since,
  nothing is saved, and the question comes back on what is true now: a page that stands open all
  day would else end work free that it never named. An undo keeps to the same. *New, like Mark
  Completed (COMPLETED-11) and the settle (SETTLE-75).*
- **NOCHARGE-14** No charge is never a debt and never a discount: it keeps no amount, and a No
  charge card is never on Paid bills, the discount audit or a bill total (PAID-3). *New.*

## Who may do what

- **NOCHARGE-15** Office and owners end a card as No charge (ROLE-19); only owners undo it
  (ROLE-21). Floor never sees either row. Each is a page of its own that saves, and a GET on
  its address only shows its question (ROLE-5). *New.*
- **NOCHARGE-16** A No charge card of another workshop or another branch is never found
  (ROLE-10). *New (ADR-0023, ADR-0028).*

## Left out for now

- A list of every No charge visit, with how many in a period: Car profiles and the reports
  (After). Each one reaches the owners by its alert (NOCHARGE-10).
- The reason as a list of kinds, like Free scan or Own car: not now (NOCHARGE-5).
- No charge for part of a bill: never. Money the customer does not pay on a priced bill is its
  discount (SETTLE-19).
