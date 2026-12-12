# Rules: completed list

The rules of the Completed list module (`docs/MODULES.md`), taken from v1 and checked in
v1's code (`completed_list`, `mark_completed` and `undo_completed` in
`workshop/views/completed.py`, `JobCard.mark_completed()` and `get_active_conflict()` in
`workshop/models.py`, Complete & settle in `workshop/views/billing.py`, `_pit_card.html`,
`completed_list.html`, `completed_list_partial.html` and `jobcard_form.html`, and their
tests). It builds the job card's Completed state (JOB-3). Words: `docs/GLOSSARY.md`. The
code: `apps/jobs/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

## Completed

- **COMPLETED-1** A job card is Completed when its work is done. It leaves the live board and
  waits for its bill on the Completed list. It has not ended, so it can still be changed,
  settled, ended as No charge (NOCHARGE-1) or cancelled. *v1: `completed`, once called delivered. v1, changed: v1 kept it as a
  flag beside the payment's; here it is one of the card's states (JOB-3).*
- **COMPLETED-2** A completed card is not open, so its car is free at once for a new job card
  (JOB-4). Open, for that rule and for a plate's checks (KNOWN-9, KNOWN-12), means on the
  floor. *v1: `get_active_conflict`, which counts only cards not completed.*
- **COMPLETED-3** A completed card is never on hold. Marking a card completed ends its hold,
  with its Off hold step (BOARD-26, BOARD-28), and PostgreSQL holds this. *v1, changed: v1
  kept the hold, so its Deep Analysis counted completed cars as on hold, and Undo brought a
  car back still held.*
- **COMPLETED-4** A completed card can still be changed by every role that changes job cards,
  as an open one (JOB-43, JOB-53), and it can still move to the right car (KNOWN-14,
  KNOWN-15), never onto a car that has an open card, as for an open one. A save never changes its state: only Undo Completion does. *v1: only a settled
  card was locked.*
- **COMPLETED-5** A completed card's page says Completed, with who marked it and when, and
  that it waits for its bill. It asks nothing and warns of nothing, because filling in what
  is left on a completed card is the everyday work before its bill. *v1, changed: v1 said
  "CAUTION: Car is Completed. Review before editing." (`jobcard_form.html`), a warning on
  the most usual step.*
- **COMPLETED-6** Office and owners may cancel a completed card, as an open one (JOB-50). It
  then leaves the Completed list. *v1: its delete guard never looked at completed.*

## Mark Completed

- **COMPLETED-7** Owners, Office and Floor mark a card completed (ROLE-15), because the
  mechanic is the one who knows the car is finished. *v1: `staff_required`, on an owner's
  instruction of 2026-08-16.*
- **COMPLETED-8** Mark Completed is the first row of the board card's menu, in green, the
  colour of done, and it asks nothing. *v1: `_pit_card.html`. The owners took its question
  off on 2026-09-29: it is pressed all day, Undo Completion puts a car back, and the question
  only taught people to press through it.*
- **COMPLETED-9** Marking a card completed checks nothing first: not the concerns, the labour
  charge, the mileage or the lead mechanic. What is still not filled is listed before
  settling (SETTLE-10). *v1: `mark_completed`.*
- **COMPLETED-10** After Mark Completed on the board, the board comes back with the same chip
  or search, with a notice and its sound: "KL00AA0001 marked completed." *v1's words. v1,
  changed: v1 lost the chip.*
- **COMPLETED-11** A send that finds the card already completed changes nothing and says so:
  "KL00AA0001 is already completed." A card that has ended cannot be marked completed, and
  the notice says why. *v1, changed: v1 said "marked completed" again.*
- **COMPLETED-12** The job card's page has Mark Completed too, in its menu (JOB-65). It saves
  what was typed first, in the same step, so a last job line is never lost. A wrong box stops
  both: nothing is saved and the card is not completed. When the save first asks which car it
  is (KNOWN-13), the answer saves the card and completes it, as asked. Then the board, with the
  notice. A card that someone else completed in the meantime keeps what was typed, and the
  notice says so: "KL00AA0001 updated. It was already completed." *New: v1 marked a card
  completed only from the board, and from Complete & settle.*
- **COMPLETED-13** Settling a card that is still open completes it too, in the same step: it
  keeps a Completed step, then its Settled step (SETTLE-23). Nothing more shows on the
  screen, because a customer at the counter never waits (SETTLE-12). *v1: Complete & settle,
  the only settle v1's screen offered a card not yet completed.*

## Undo Completion

- **COMPLETED-14** Only Office and owners undo a completion, because an undo can put a second
  open job card on the floor for one car (ROLE-15, ROLE-19). *v1: `office_required`.*
- **COMPLETED-15** Undo Completion is in each card's menu on the Completed list, after Bill,
  in amber. It asks first, on a card over the page: "Back onto the floor?", then the car
  and its plate, which goes back on the live board and leaves this list. Its buttons are Keep
  completed and Move it back. *v1: "Back onto the floor?" and "Move it back", in amber.*
- **COMPLETED-16** It is refused while the car has another open job card, which the refusal
  names, with a link when it is in this branch (JOB-4), so that card is dealt with first. *v1:
  "Cannot undo completion for KL00AA0001: it already has a different active job card (not
  yet Completed). Resolve that one first."*
- **COMPLETED-17** The card comes back open, not on hold, on top of the live board (BOARD-3).
  Then the Completed list, with its search, and a notice with its sound: "KL00AA0001 moved
  back to the workshop floor." *v1's words. v1, changed: v1 lost the search, and brought a
  car back still on hold.*
- **COMPLETED-18** A send that finds the card already open changes nothing and says so. A
  card that has ended, settled, No charge or cancelled, is never undone. *v1, changed: v1 undid a card whose bill was
  paid long ago.*

## History

- **COMPLETED-19** Marking a card completed and undoing it are steps of its card (JOB-39,
  JOB-40): Completed, and Completion undone, each with its moment, who acted and the lead
  mechanic then. A card's state and its newest of these steps always agree: a completed,
  settled or No charge card's is Completed, and an open card's, when it has one, is Completion undone. A
  test checks it. *New: v1 kept a date with no time, and no history.*

## The Completed list

- **COMPLETED-20** The Completed list shows every completed job card of this branch: the cars
  waiting for their bill. A card leaves it when it is settled, ended as No charge, cancelled
  or undone, and comes back to it when an owner undoes its No charge (NOCHARGE-11), or when
  its bill is cancelled (SETTLE-59). *v1,
  changed: v1's list showed every completed card, paid or not, Today's first, so a car
  completed yesterday and still waiting for its bill was hidden. Here a settled bill is on
  Paid bills (PAID-3). v1's Pending Bills listed the same cars as this list, which is it now
  (PAID-1).*
- **COMPLETED-21** Owners and Office open it from its tab, Completed (ROLE-24), marked with a
  tick in a circle. Floor has neither. *v1: `office_required`, and the tab's icon.*
- **COMPLETED-22** The newest completed comes first, by the moment of its newest Completed
  step (COMPLETED-19), and then the newest card. 45 to a page. *v1: 45 to a page. v1, changed:
  v1 kept only the date, so inside a day it put the newest card first.*
- **COMPLETED-23** The head says Completed, after a green tick, with the count of cars on the
  list. A search's count is told to a screen reader (`docs/DESIGN.md`). *v1: the green tick
  before the title. v1, changed: v1's pill showed the period and its count, which changed
  with the search.*
- **COMPLETED-24** The search finds a card by its plate, its job card number (JOB-10), its
  customer's name, or its car's brand, model, chassis code or VIN. Every typed word must be
  found in one of them, in any order, capitals or not, and a plate is found with or without
  its spaces and dashes (JOB-16). *v1, changed: v1 had the bill number in place of the job
  card number, and no card on this list has a bill number yet.*
- **COMPLETED-25** The search finds as the person types, as every list search does
  (`docs/DESIGN.md`): only the list under its head changes, the box keeps what was typed, and
  the address follows the search with no new step for Back. The address keeps the search and
  the page, so they stay after a reload, Back and every action on the list. Enter still loads
  the page. With no completed card there is no search, as on the board (BOARD-31). *v1: 300
  ms after the last key. v1, changed: v1 lost the search after an action and on the next
  page, and Back went back through each pause.*
- **COMPLETED-26** A card shows the car's colour dot (JOB-21), its brand and model, its plate,
  the job card number, the customer's name when there is one, and the day it was completed.
  *v1: the colour stripe, the make and model, the plate, a badge, the customer or a dash, and
  the completed date. v1, changed: no badge, because no card on this list is settled; the
  number is new (JOB-10); the dot is our look (ADR-0036).*
- **COMPLETED-27** A tap on a card opens its job card at once, with no question, because after
  Floor marks a car completed, Office and owners open it most, to check it and fill in what is
  left before the bill. The card's menu has Bill (SETTLE-6), then Undo Completion. A completed
  card's job card and its bill light the Completed tab, for a role that has it (ROLE-28), so
  one tap goes back to the list, and the bill's back control comes back to the list too. *v1,
  changed: v1's tap opened the bill, and Open Job Card was in the menu, though v1's own note
  calls it the everyday act there, "filling in what is left after handover".*
- **COMPLETED-28** An empty list says so, with what puts a car on it: No cars waiting for their
  bill, and Mark Completed on the live board. A search that finds nothing says No completed
  car matches, with Clear the search. *v1, changed: v1 said "No completed vehicles found" and
  "Try adjusting your search or filter." for both.*

## Who may do what

- **COMPLETED-29** The Completed list only shows: it answers a GET (ROLE-5). Mark Completed and
  Undo Completion are pages of their own that save. A GET on Undo Completion's address shows
  the list with its question open, so it works with no script; a GET on Mark Completed's goes
  to the board. *New.*
- **COMPLETED-30** A completed card of another workshop or another branch is never found, on
  the list or by its address (ROLE-10). *New (ADR-0023, ADR-0028).*
- **COMPLETED-31** A longer list never means more queries (`tests/test_query_counts.py`).
  *New.*

## Left out for now

- The count of cars completed today: the Live report (After), from the Completed steps.
- A Delivered step, apart from Completed: only if the client asks (`docs/PLAN.md`).
- v1's period filter, Today first: a list of the cars waiting for their bill needs none
  (the period filter: `docs/rules/period.md`).
- v1's warranty cards on the list: Warranty claims (After).
