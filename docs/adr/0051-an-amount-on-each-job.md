# 0051: An amount on each job

**Status:** Accepted (2027-01-01). It replaces the line of ADR-0042 that only a done job carries an amount, and answers who
may untick a job that has one. A box of money becomes the one exception to ADR-0030, where the later save wins.

## Context

- A job card has one labour charge for all its work, typed once (JOB-31). v1 had an amount on each job until 2026-08-04, and
  then one charge.
- The client asked for an amount on each job, so that prices are made in one steady way. The bill goes on printing one labour
  charge.
- Office needs a figure before the work, for the phone call with the customer. ADR-0042 said that only a done job carries an
  amount, so nothing on the card could add up to that figure.
- A customer often agrees to a part of the work. The rest must leave the figure and still be known (FOLLOW-1).
- ADR-0042 left one question to this step: who may untick a job that has an amount. An unticked job leaves the bill, so a
  tick now moves money.
- A labour charge that is made lower in place of a discount leaves no trace, so the discount audit shows nothing (PAID-13).
  And when two people type an amount, the second writes over the first and nobody is told, because the later save wins
  (JOB-43). Neither can be found out later.

## Decision

- **Each job has an amount of its own,** typed by Office or an owner until the card ends. It is the quote before the work, and
  the charge once the job is ticked done: one number, never two. Empty is not priced yet. 0 is typed on purpose, when the job's
  labour sits on another job.
- **The labour charge is the amounts of the done jobs added up.** Nobody types it, and the card does not store it. A settled
  bill keeps each job's amount (ADR-0050).
- **The card shows Office and owners one total:** every job that is not put off and every part (ADR-0052), done or bought or
  not yet. It is the figure for the phone call. The bill counts only what was done and what was bought.
- **Later is one mark on a job,** set by Office or an owner when the customer says not now. Such a job counts in no total and
  is never on the bill. When the card ends it is a job not done, so the follow-up takes it with no change (FOLLOW-1). A part
  has no such mark: one that is not ordered is taken off the card.
- **Floor ticks and unticks any job, priced or not.** Whether the work was done is what the mechanic knows, and a bill never
  prints work that was not done (ADR-0042). Before you settle says what a job that is not done would have added. Floor never
  takes a job with an amount off the card, and never sees that amount.
- **A saved amount that moves leaves a step on the job card:** what it was, what it is, who and when. No reason is asked,
  because the bill is not final yet. A part's customer price does the same.
- **When two people change one box of money, the second is refused beside it,** with what the box holds now. Every other box
  keeps ADR-0030: the later save wins.
- **A done job with no amount stops the settle** (SETTLE-55).

## Consequences

- Easier: each settled bill keeps what each job came to, so the last price of the same job on the same model can be offered
  later (Suggested job amounts, After).
- Easier: an owner can see that a price was made lower before the settle, which no discount shows.
- Harder: Office types a figure for each job, where it typed one. A workshop that quotes one figure for all the work types it
  on one job, and 0 on the others. A setting for it comes when such a workshop joins (`docs/MODULES.md`, One labour charge).
- Two sums of the jobs stand on one card while work goes on: of those that are done, and of all that are asked for. So the
  labour charge says how many of the jobs are done.
- An unticked job takes its amount off the bill and leaves no step, because a tick keeps none (ADR-0042). Before you settle
  names it, with its amount.
- The cards saved before keep their sum. The migration puts a card's labour charge on its first done job, else on its first
  job, else on a new done job called Labour.

## Looked at and left

- **The labour charge still typed, beside the amounts:** two figures for one thing, and one day they differ.
- **An amount on a done job alone:** then there is no figure for the phone call, which is when most prices are agreed.
- **A yes or a no on every job:** one more answer for each job. Later is set only on a job that is put off, and a workshop that
  never uses it works as before.
- **Later on a part too:** the job's words say what was put off, and a part that is not ordered has moved no money.
- **A reason for every price that moves:** prices move many times before a bill is final, and the step says who to ask.
- **A step only once the card is completed:** a price is often made lower during the work.
