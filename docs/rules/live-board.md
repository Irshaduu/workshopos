# Rules: live board

The rules of the Live board module (`docs/MODULES.md`), taken from v1 and checked in
v1's code (`home`, `_floor_chips`, `_resolve_mechanic`, `_capped` and `_age_label` in
`workshop/views/dashboard.py`, `toggle_hold` in `workshop/views/completed.py`,
`dashboard_home.html`, `_pit_card.html`, and their tests). On hold with its reason, and
the board's two groups, are the client's request about workload (`docs/MODULES.md`, Live
board and Live report). Words: `docs/GLOSSARY.md`. The code: `apps/jobs/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

## What the board shows

- **BOARD-1** The live board is the home page of every role. It shows every open job card
  of this branch; completed, settled and cancelled cards are not on it. Everyone sees the
  same board, with every car (ROLE-14). *v1: `home`. It replaces the first, plain board
  (JOB-61).*
- **BOARD-2** The cars that can be worked on come first, with no line above them on the
  screen, so the board starts with its cars; a screen reader still hears a heading, Can be
  worked on, with their count. The cars on hold come after them, under a line that says On
  hold, with theirs, so that line alone splits the board. A car can be worked on when its card
  is open and not on hold. *New: v1 showed every car in one list, and a car on hold only by a
  small red dot. Changed after the build: the first group's line came off the screen, because
  it was one more line before the first car, and each car on hold already says so.*
- **BOARD-3** In each group the card changed last comes first, so the few cars worked on
  today are on top, and a car where nothing happens sinks. A change is the card being made,
  a save that changed a box, a concern or a job, and a hold or its end. A save that changed
  nothing moves nothing. *v1: last saved first (`-updated_at`). v1's pages of 45 could show
  a car twice, or not at all, while people worked; the board has no pages (BOARD-4). With
  Parts on the job card, a part that is changed there, or received on Parts orders, is a
  change too. What is put right on a shop's own page is none.*
- **BOARD-4** The whole floor is one page. *v1, changed: v1 showed 45 cards to a page, and
  the groups and the chips need the whole floor.*
- **BOARD-5** The head has the board's search (BOARD-31), and New, which starts a card, for a
  role whose tab bar has no New (JOB-62). The count of open cards is on the All chip
  (BOARD-16). *v1, changed: v1's head said the count In workshop. The floor's figures, like
  the cars completed today, are settled with the Live report (After).*
- **BOARD-6** The board never reloads by itself. A reload, a chip, a search, an action or
  Back brings it fresh, because a signed-in page is never kept by the browser. *v1.*
- **BOARD-7** An empty board says so, with the next step: No cars in the workshop, and New
  job card. When every car is on hold, the place of the first group says so: Every car is on
  hold. *v1 for the first; new for the second.*

## One car's card

- **BOARD-8** Each car is one card, tinted with the car's colour, with a dot of that colour
  by its name (JOB-21): the brand and model, the plate, how long the car has been in, and
  its lead mechanic, or No mechanic. A tap anywhere on the card opens its job card. The
  car's name is a real link, so a keyboard opens it too. *v1: `_pit_card.html`. v1,
  changed: v1 had a stripe of the colour down the card's side (ADR-0036), and its card
  opened only with a tap.*
- **BOARD-9** How long the car has been in counts whole days from its admitted date to
  today, in India time: New on the day it came, then 1d, 2d and on. A hold never pauses it,
  because it counts the car's time in the workshop. *v1: `_age_label`.*
- **BOARD-10** The ring shows inside it the concerns fixed out of all of them, like 3/5, and
  its arc shows the share fixed, cut down and never rounded up, so the ring closes only when
  every concern is fixed. It is green then, and ink before. A card with no concern shows an
  empty grey ring with 0 in it, so every card has its ring in the same place, and a screen
  reader hears No concerns yet. *v1, changed: v1 also showed the share as a percent, and said
  "Awaiting tasks" where the 0 ring is.*
- **BOARD-11** A car on hold says On hold in words, with its reason and how long: Parts, 8
  days, or the note of Other, like Customer to approve the cost, 2 days. How long counts
  whole days from the day it was put on hold, in India time: today, 1 day, 8 days. *New: v1
  showed a red dot, its word only for a screen reader, with no reason and no time.*
- **BOARD-12** A card never shows who the customer is, or any money (ROLE-16, ROLE-17).
  *v1.*

## The View drawer

- **BOARD-13** View opens a drawer under the card, and Hide closes it. It is closed when the
  page opens. It holds Car concerns, then Jobs, each with its count, and each only when it has
  rows, or a job for later (BOARD-14). With neither, it says No concerns or jobs yet. *v1,
  changed: v1 said "No tasks or spare parts recorded yet", and called the lists Customer
  concerns and Job performed (JOB-57). Spare Parts and then Products come with Parts on the job
  card (PART-30, Phase 6).*
- **BOARD-14** A concern shows its status by a mark and a word: Fixed a green tick, Working
  an amber clock, Pending a red dot. A job shows its tick the same way: Done a green tick,
  Not done a grey circle (JOB-68). The rows keep the order they were added in (JOB-38). The
  word is for a screen reader. A job put off for later is no row and in no count: one grey line
  under the jobs names it, as on Floor's job card (JOB-75). *v1, changed: v1's rows had no set
  order, and no words for a screen reader, and every job was a green tick.*
- **BOARD-15** Each section shows at most 25 rows, then "+N more on the job card". Its
  heading keeps the true count. *v1: `HOME_SECTION_ROW_CAP`.*

## Mechanic chips

- **BOARD-16** A row of chips filters the board by lead mechanic: All first, then each
  mechanic who holds an open card of the branch, by name whatever the capitals, then No
  mechanic last, only while a card has none. A mechanic with no car has no chip. One turned
  off who still holds a car keeps theirs. Each chip shows its count of cars, on hold or not,
  and the counts add up to All. *v1: `_floor_chips`. v1, changed: v1 said "Unassigned",
  which is also the name of spare parts that have no car.*
- **BOARD-17** A chip shows only that mechanic's cars, in the same groups and the same
  order. The page's address keeps the chip, so it stays after a reload, Back and every
  action on the board. A chip that is no longer there, like a mechanic whose last car left,
  shows All, never an empty board. Exactly one chip is lit. *v1: `_resolve_mechanic`. v1,
  changed: v1 lost the chip after an action.*
- **BOARD-18** The chips stay on one line on every screen. It scrolls sideways, and the lit
  chip is scrolled into view. With a mouse, the wheel moves the line while the pointer is over
  it, until its end, and then the page scrolls as usual. A soft fade at an edge says chips are
  hidden there. There is no scroll bar. With no open card there is no chip row. *v1, changed:
  v1 kept one line, but a mouse wheel could not move it.*

## The search

- **BOARD-31** The search finds the board's cars by plate or car name. Every typed word must
  be found in one of them, in any order, capitals or not, and a plate is found with or
  without its spaces and dashes (JOB-16). It never finds what a card does not show, like the
  customer (BOARD-12). It looks at the whole board and lights All, and a chip ends it. The
  groups show only the cars it finds, and a group with none is left out, with no line in its
  place; the chips still count every car. The page's address keeps the search, as it keeps a
  chip (BOARD-17), so it stays after a reload, Back and every action on the board. Nothing
  found says No car on the board matches, with Clear the search. With no open card there is
  no search, as there is no chip row. *New: v1's board had no search. With 30 to 50 cars on
  one page (BOARD-4), a plate is faster to type than to find.*
- **BOARD-32** The search finds as the person types, as every list search does
  (`docs/DESIGN.md`): only the board under its head changes, so the box keeps what was typed,
  and the address follows the search with no new step for Back. Enter still loads the page.
  *v1, changed: v1's board had no search. Its lists searched as you typed, 300 ms after the
  last key, but Back went back through each pause, and a screen reader heard nothing.*

## On hold

- **BOARD-19** A car on hold waits for something, with its reason: Parts, or Other with a
  note. *New: v1 kept no reason.*
- **BOARD-20** The card's menu has Put On Hold: Parts and Put On Hold: Other, or Take Off
  Hold when the car is on hold, after Mark Completed, its first row (COMPLETED-8). Putting
  on hold and taking off are separate actions, never one button that flips. *v1, changed:
  v1's one button flipped the state, so a board left open could take off hold a car that
  someone meant to hold. v1 said Mark Active.*
- **BOARD-21** Put On Hold: Parts holds the car at once and asks nothing, because most cars
  wait for parts and the menu is used all day. Put On Hold: Other asks for a note, on a card
  over the page, up to 100 characters, which must be typed. Its buttons are Cancel and Put
  On Hold. *New: v1 kept no reason. Asking nothing for Parts follows v1's owners, who took
  the questions off these menu rows (2026-09-29, `_pit_card.html`).*
- **BOARD-22** Take Off Hold asks nothing. *v1.*
- **BOARD-23** Owners, Office and Floor may put a car on hold and take it off (ROLE-15).
  *v1: `staff_required`.*
- **BOARD-24** Starting a concern takes the car off hold: a save that marks a concern
  Working ends the hold, and its notice says so. Marking a concern Fixed does not, because a
  small job is often done while a part is on the way. A part that arrives never takes a car
  off hold: owners or Office decide when its work starts. *New (the client's request).*
- **BOARD-25** A send that finds the car already on hold, or already off hold, changes
  nothing and says so, like "KL00AA0001 is already on hold: Parts." A completed card, or one
  that has ended, cannot go on hold or come off it. *v1, changed: v1 flipped it again.*
- **BOARD-26** Completing, settling or cancelling a card on hold ends its hold too, so only
  an open card is ever on hold, and PostgreSQL holds this. *v1, changed: v1 never cleared
  it, so its reports counted completed and settled cars as on hold.*
- **BOARD-27** After Put On Hold or Take Off Hold, the board comes back with the same chip,
  with a notice and its sound: "KL00AA0001 put on hold: Parts." or "KL00AA0001 taken off
  hold." *v1: `toggle_hold`'s words. v1 lost the chip.*

## History

- **BOARD-28** Putting a car on hold and taking it off are steps of its card (JOB-39,
  JOB-40): On hold, which keeps its reason and note as they were, and Off hold. A hold ended
  by a concern, a completion, a settle or a cancel keeps an Off hold step too. A card's hold
  and its newest hold step always agree, and a test checks it. *New: v1 kept a flag with no
  time, no reason and no history.*

## The screen

- **BOARD-29** The board is the lab's design (`docs/design/live-board.jpg`): one column on a
  phone and two from 700 pixels wide, inside the frame of every screen. *v1, changed: v1 had
  one column, 800 pixels wide.*
- **BOARD-30** A longer board never means more queries (`tests/test_query_counts.py`).
  *New.*

## Left out for now

- Spare Parts and Products in the drawer, with a part's shop (PART-30): Parts on the job card
  (Phase 6).
- The count of cars completed today and the floor's other figures, the mechanics free now,
  Parts here, and each mechanic's cars by state: the Live report (After), which reads the
  same list of the floor as this board.
- v1's Warranty group and chip: Warranty claims (After).
