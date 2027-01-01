# Rules: follow-up

The rules of the Follow-up module (`docs/MODULES.md`), new in v2: v1 had nothing like it. It
comes from the client's request that a free scan be charged when the car comes back, agreed on
2026-11-27, and was widened on 2026-12-12 to every job a visit left not done (ADR-0042).
Words: `docs/GLOSSARY.md`. The code: the `follow_up_` files of `apps/jobs/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

## The follow-up of a visit

- **FOLLOW-1** A visit leaves a follow-up when its card ended, settled or No charge, with a
  job not done (JOB-68, JOB-69), marked Later or not (JOB-75): work found and not done,
  because the customer refused it, put it off, or only had the car checked. The follow-up is
  those jobs, as the card keeps them. *New (ADR-0042).*
- **FOLLOW-2** A car's follow-up is its last visit's: its newest card that ended settled or No
  charge, the one that came in last, and of one day the one made last. A cancelled card is
  not a visit (JOB-49). A job not done on an older visit is not shown again, so a job still
  left after a newer visit is written on that visit's card again, not done. A visit ended on
  the day of its Settled or No charge step (JOB-39). *New.*
- **FOLLOW-3** A follow-up is open until someone closes it, in one of three ways, and it keeps
  who closed it, when and how. Do not show again, on the note, hides it for good (FOLLOW-7).
  Not coming back on the list takes the car off the list for good (FOLLOW-10), but the car's
  next card still shows the note, because a customer who said so may come back after all. Add
  the inspection closes it while its inspection job is on a card that is not cancelled
  (FOLLOW-6): when that card is cancelled, or the job is taken off it, the follow-up is open
  again at once, because the check was never charged. *New: a wrong guess, or a wrong tap,
  never loses a check the owners wanted charged.*

## On the car's next card

- **FOLLOW-4** A job card that has not ended, open or completed, shows its car's follow-up at
  its top, for Office and owners: the day the last visit ended and its job card number, with a
  link to that card when it is in this branch, its customer, its reason when it ended No charge, and
  each job not done. *New: the client asked that a free scan be charged when the car comes
  back, and a customer often asks what was left last time.*
- **FOLLOW-5** The note names the last visit's customer, so a car sold since is seen, and its
  work is not offered to the new owner by mistake. *New.*
- **FOLLOW-6** When the last visit ended No charge, the note also has Add the inspection to
  this card. It adds the job Inspection on 12 Nov 2026, with the day that visit ended, ticked
  done, so it prints on the bill, and closes the follow-up (FOLLOW-3). The job keeps which visit
  it came from, whatever its words become. Office types the labour charge as the
  owners say (JOB-31): no amount is ever added for it. *New: the owners name the amount each
  time, and may decide not to charge. With Job amounts, the inspection has an amount of its own,
  empty until Office types it, and 0 when it is not charged (JOB-73).*
- **FOLLOW-7** Do not show again hides the note for good, keeping who and when (FOLLOW-3). It
  asks first, on a card over the page, which says that the note leaves the car's job cards for
  good and that the jobs not done stay on their card. Its buttons are Keep it and Do not show
  again. Until then the note shows on every card of the car, after Not coming back too, until a
  newer visit ends, which then has its own, or none (FOLLOW-2). *New. Until 2026-12-22 the button
  said Close and asked nothing, so a tap meant to fold the note away for now ended it for good.*

## The Follow-up list

- **FOLLOW-8** The Follow-up list shows every car whose last visit was in this branch and left
  a follow-up that is open (FOLLOW-3), while the car has no card that has not ended: the cars that
  have not come back yet. A car that comes back leaves the list at once, and its follow-up
  shows on its new card (FOLLOW-4). *New: a car that never comes back is otherwise forgotten,
  and in a slow week the owners can call, with what was found in front of them.*
- **FOLLOW-9** Oldest first, by the moment its visit ended, then the newest card. 45 to a page.
  *New.*
- **FOLLOW-10** A row shows the car's colour dot, its brand and model, its plate, the visit's
  job card number, its customer with the number, the day the visit ended, its reason when it
  was No charge, and each job not done. A tap opens that visit's job card. Its menu has Not
  coming back, which asks first, then takes the car off the list for good (FOLLOW-3). The
  customer's number follows What Office sees, when it is built. *New.*
- **FOLLOW-11** The search finds a row by its plate, its job card number, its customer's name
  or number, or its car's brand, model, chassis code or VIN, as you type, as every list search
  does (`docs/DESIGN.md`). *New: a customer who calls is found by the number they call from.*
- **FOLLOW-12** Its way in is a row in the menu's Records section (ROLE-36), with no count on
  it, because a count would ask the database on every page. No reminders and no messages.
  *New.*
- **FOLLOW-13** An empty list says so, with what puts a car on it: a visit that ends with a job
  not done. A search that finds nothing says so, with Clear the search. *New.*

## Who may do what

- **FOLLOW-14** Office and owners see the note and the list, and close a follow-up (ROLE-19).
  Floor never sees either, because both name the customer (ROLE-17). The list only shows: it
  answers a GET (ROLE-5). Do not show again, Add the inspection and Not coming back are pages of
  their own that save. A GET on Not coming back's address shows the list with its question open,
  and on Do not show again's, the job card with its own, so both work with no script.
  *New.*
- **FOLLOW-15** A follow-up of another workshop or another branch is never found, on the list
  or by its address (ROLE-10). *New (ADR-0023, ADR-0028).*
- **FOLLOW-16** A longer list never means more queries (`tests/test_query_counts.py`), and the
  note costs a job card the same few queries, whatever the car's history. *New.*

## Left out for now

- A car's whole list of work left, from every visit: Car profiles (After).
- Copying the jobs not done onto the new card with one tap: if real use asks. Until then they
  are typed again, as the customer agrees.
- The customer's yes to each job, with a WhatsApp approval link: Estimates (After), on top of
  the Done tick (ADR-0042). Later, for a job that the customer puts off, comes with Job amounts
  (JOB-75).
- Reminders by WhatsApp: WhatsApp messages (After).
