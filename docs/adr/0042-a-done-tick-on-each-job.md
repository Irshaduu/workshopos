# 0042: A Done tick on each job

**Status:** Accepted (2026-12-12). It changes the job card's simple model of 2026-12-11, where
jobs had no tick. Its line that only a done job carries an amount is replaced by ADR-0051, which
also says who may untick a job that has one.

## Context

- Since 2026-12-11, a job is the name of the work, like Front brake pad replacement, written at
  any time: after the inspection, before the work, or after it (JOB-34). The same day decided
  that jobs have no tick: a concern's Fixed says the work is done.
- The bill lists every job on the card (`bill_sheet()`). So a job written before the work,
  which the customer then refused or put off, prints on the bill unless Office deletes it
  first. Deleting it loses the record that the work was found and offered.
- Customers often agree to part of the work and say "later". When the car comes back, they ask
  what was left last time, and the workshop needs that answer from its data.
- A visit can end with nothing to pay after a check (No charge, `docs/rules/no-charge.md`). The
  work it found is what matters most when the car comes back.
- The concerns already carry the floor's progress: Pending, Working, Fixed (JOB-33, the live
  board). A concern and a job are not one to one: one concern can need several jobs, and one
  job can fix several concerns.
- Shop systems keep refused work and offer it again at the next visit: Tekmetric, Shopmonkey's
  Deferred services, Mitchell 1's deferred work.
- Three ways were compared:
  - no tick, and Office deletes a job not done before the bill: the refused work is lost, and
    a job left by mistake prints;
  - approval on each job, Agreed or Later: one more choice when the customer answers, and it
    says nothing about work agreed but not done. It belongs with Estimates (After);
  - a Done tick on each job, not done until someone ticks it: the bill takes only done jobs,
    and a job not done stays as it is.

## Decision

- Each job has a Done tick. A new job is not done until someone ticks it, so a bill never shows
  work that was not done. Every role that changes job cards may tick or untick it while the
  card has not ended.
- The bill lists only done jobs, under its heading Job Performed. A job not done never prints.
- Before you settle names each job not done (SETTLE-10), as a last check. It never stops a
  settle.
- A job not done stays on its card when the card ends, settled or No charge: the record of work
  found and not done. The car's next job card shows those jobs, and the Follow-up list keeps
  them until the car comes back (`docs/rules/follow-up.md`).
- A concern keeps Pending, Working and Fixed. A concern is a problem, and Fixed says it is gone.
  A job is work, and Done says it was done and goes on the bill.
- A tick keeps no step in the card's history: the floor's progress is the concerns' steps
  (JOB-39). Who did a job comes with Done by (After), which fills when the job is ticked.
- Jobs saved before the tick count as done, so a bill settled before it prints as it did.
- The job card's lists are called Car Concerns and Jobs, because a mechanic's findings go in
  the first, and work still to do in the second. The bill keeps Job Performed: it is printed
  after the work.

## Consequences

- Easier: a bill never lists work that was not done; refused work is kept on its card; the
  next visit and the Follow-up list read the jobs not done, so ending a visit needs no extra
  tick for "the customer may come back".
- Harder: a job written after the work needs one tap to be done. Before you settle names every
  job left, so a forgotten tick is seen before the bill is final.
- A job line gets one more column, `done`, false by default, in a migration that sets the rows
  already saved to done.
- The live board's drawer shows a job's tick, as it shows a concern's status (BOARD-14).
- A tick changes no money today: the labour charge is still one typed amount (JOB-31). With
  Job amounts (Phase 6) only a done job carries an amount, and that step's ADR decides who may
  untick a job that has one.
- Approval on each job can still come with Estimates (After), on top of the tick.
