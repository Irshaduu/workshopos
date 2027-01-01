# Rules: job card

The rules of the Job card module (`docs/MODULES.md`), taken from v1 and checked in
v1's code (`JobCard`, `JobCardConcern` and `JobCardLabourItem` in
`workshop/models.py`, `JobCardForm` in `workshop/forms.py`,
`workshop/views/jobcard.py`, `workshop/vehicle_ids.py`, `workshop/mileage.py`,
`jobcard_form.html`, and their tests). Why the records have this shape: ADR-0030.
An amount on each job: ADR-0051. A car's parts have rules of their own, `docs/rules/parts.md`.
Words: `docs/GLOSSARY.md`. The code: `apps/jobs/` and `apps/vehicles/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

## What a job card is

- **JOB-1** A job card is one visit of one car. It holds the car, the customer if
  there is one, the car's concerns, and the jobs, each done or not (JOB-68) and with its
  amount (JOB-73). *v1. v1, changed: one labour charge stood for all the work. Phase 6 brings
  the car's parts too (`docs/rules/parts.md`).*
- **JOB-2** A job card belongs to one branch. A card of another workshop or another
  branch is never found: its pages answer "Not found" (ROLE-10). *New (ADR-0028).*
- **JOB-3** A job card is Open, Completed (COMPLETED-1), Settled (SETTLE-23), No charge
  (NOCHARGE-1) or Cancelled (JOB-49). An open card is on the floor, and may be on hold
  (BOARD-19). A settled, No charge or cancelled card has ended. Only two things bring an
  ended card back, to Completed: an owner's undo of a No charge (NOCHARGE-11), and Cancel
  bill on a settled card (SETTLE-59). *New: v1 kept these as separate flags. No charge's
  rules: `docs/rules/no-charge.md`.*
- **JOB-4** A car has one open job card at a time, across all the branches of its
  workshop, and PostgreSQL holds this. A second is refused, with no way around it.
  The refusal names the open card's number, with a link to it when it is in this
  branch. Only an open card counts: a completed card does not (COMPLETED-2), nor one
  that has ended. *v1: `get_active_conflict`, "hard block, no bypass"; ADR-0028.*

## The number

- **JOB-5** A job card gets its own number when it is first saved. It looks like
  JC-0027: the letters JC, and a count of at least four digits, which grows past 9999 to
  JC-10000. A bill has its own number, like INV-26-27-0045, given when the bill is final
  (Settle bill). *v1, changed (ADR-0030): v1 gave one number, JB-26-027, to the job card
  and its bill.*
- **JOB-6** The count runs per branch and never restarts, from a counter row locked in the
  same transaction as the job card. Two cards saved at one moment never take one number,
  and a save that fails uses no number. It is never a PostgreSQL sequence, which skips a
  number when a save fails. *New: v1 read every number of the year under
  a lock, and once sorted them as text, so 999 came after 1000.*
- **JOB-7** A number is unique in its branch, by PostgreSQL, and it never changes. A
  cancelled card keeps its number, and that number is never given again. *v1.*
- **JOB-8** A job card's number is not a tax number. GST's rule for a consecutive serial
  number is about the bill, so a cancelled card or a free job leaves no hole in the bills,
  and no bill is dated before a lower number because a car waited for parts. *New
  (ADR-0030).*
- **JOB-9** A branch's own letters come when a workshop's second place is real, and no
  saved number changes then. Until then, each branch counts from JC-0001. *New. Built with
  Branch screens.*
- **JOB-10** The printed bill shows both numbers, and a list's search finds a card by
  either. *New. The bill shows both (Settle bill); the lists' search comes with them
  (Phase 6).*

## The car

- **JOB-11** A car is one record in a workshop, shared by its branches, with its whole
  history. The same car in another workshop is another record there. *New (ADR-0006):
  v1 kept the car as text on each job card, so a car's history was a search.*
- **JOB-12** The brand and model, chassis code, VIN and colour belong to the car. A
  change on a job card changes the car, so it is right on the next visit. *New. A
  settled bill keeps its own frozen copy (Settle bill).*
- **JOB-13** A job card keeps the plate of that visit. A new plate changes the car from
  that day on, and an old card still shows the plate it came with, also one that waits for
  its bill and is changed after that. *New.*
- **JOB-14** A plate typed on a new job card finds its car, by its plate today or an old
  plate (KNOWN-1), and a plate the workshop has never seen makes a new car. What was typed
  is the car in front of you, so it replaces what the record says, and a box left empty
  changes nothing. A known plate fills the boxes first (KNOWN-4), and the save asks before
  another brand replaces the saved one (KNOWN-10), or another VIN (KNOWN-20). *New.*
- **JOB-15** Changing the plate on an open job card: a plate that names no car becomes the
  car's plate, and asks first when the car has another visit (KNOWN-15). A plate that names
  another car moves the card to it, after asking (KNOWN-14). *v1, changed: v1's card held
  only text, and it refused only a plate with another open card.*
- **JOB-16** A plate is required, and it is saved in one spelling: capitals, with
  spaces, dashes, dots and slashes gone, so "kl-10 aa 1000" is KL10AA1000. What is left
  must be letters and digits, up to 20, and PostgreSQL holds that. Its shape is never
  judged further, because temporary, new and other countries' plates are real. A car with
  no plate yet takes its temporary number or its VIN here. A plate belongs to one car in a
  workshop, by PostgreSQL. A car can be left with no plate for a while (KNOWN-3); a job card
  never is. *v1, changed: v1 only trimmed it and raised its capitals, so KL 10 AA 1000 and
  KL10AA1000 were two cars.*
- **JOB-17** The brand and the model are required. Each workshop has one list of
  brands, and one list of models for each brand. A typed word finds its entry whatever
  the capitals, and the list's spelling wins, so "bmw" shows BMW. A new word joins the
  list by itself. A new brand is tidied like a staff name (STAFF-6), and a new model
  only loses extra spaces, so i20 and CR-V stay. *v1, changed: v1 kept both as text on
  each card and fixed the spelling on each save, and a brand not yet on its list lost its
  capitals, so BYD became Byd. A wrong spelling is put right on the page Brands and models, and a
  word on no list is added on purpose, once the two boxes offer names (Phase 6,
  `docs/rules/names.md`).*
- **JOB-18** The chassis code is optional, up to 20 characters: capitals, with spaces
  gone. It is never refused for its shape, because real codes carry dots, like 991.2.
  Floor may record it. *v1: `normalise_chassis_code`.*
- **JOB-19** The VIN is optional. It may be typed in groups, and it is saved in
  capitals with spaces and dashes gone. It must then be exactly 17 letters and digits,
  with no I, O or Q, and each slip is refused with its rule, never corrected. There is
  no check-digit test, because European makers fill that place freely. A small meter
  above the box counts to 17: it turns green at 17 and red past it. The browser is
  never told to cut the box off. Floor may record it. *v1: `vin_problem`,
  `_prepare_vehicle_ids`.*
- **JOB-20** A VIN belongs to one car in a workshop, by PostgreSQL. A VIN saved on
  another car asks first (KNOWN-11), and one on a car with an open job card is refused next
  to the box, naming that card (KNOWN-12). *New.*
- **JOB-66** Copy sits at the far end of the VIN's name row, after its meter, for every role,
  while its box holds something, so a VIN is pasted whole into a parts catalogue or a message
  to a shop. That far edge is safe, unlike v1's (KNOWN-7): the VIN box is the last of its row
  at every width, so no box sits beyond it. It copies
  what the box holds with the spaces and dashes taken out, in capitals, so a VIN typed in
  groups copies as its 17 characters, as it will be saved. Then it says Copied for a moment,
  and a screen reader hears that the VIN was copied. It needs a script and the browser's
  clipboard, so without them it does not show. A settled or cancelled card has none, because
  every box there is locked. *New (the client's request): v1 had no copy button. The car's
  own page gets one with Car profiles (After).*
- **JOB-21** The colour is optional: v1's 14 colours, or Other, where the browser's own
  colour box picks any colour, or Not set. Other left at the box's starting grey is
  refused, because nobody chose it. A swatch opens the choices, each with its name
  in words, because a tablet has no tooltip. The head's dot shows the colour. A white car's
  dot shows by its thin edge, and a car with no colour has a hatched dot, because plain grey
  would say the car is grey. *v1: `CAR_COLOR_CHOICES`, `_car_color_picker.html`. v1,
  changed: v1's head also had a rail of the colour down its side.*

## This visit

- **JOB-22** Mileage is kept on the job card, one reading for each visit: a whole number
  of kilometres, from 1 to 20,00,000. Commas are fine only where they truly group a
  number, like 50,000 or 1,02,340 (ADR-0047), and km may follow. Anything else is refused in plain
  words, never guessed: miles, a decimal, 50k, or 0. Empty means the odometer does not
  work or was not read, and settling warns about that (SETTLE-10). *v1, changed: v1 read
  the same shapes, but it also took 50k, rounded a decimal, and saved as text whatever
  it could not read.*
- **JOB-23** The lead mechanic is optional, picked from this branch's Mechanics, then
  its Assistant Mechanics, each by name (STAFF-15). Only people turned on are offered. A
  card keeps the person it has, shown with "not current" when they have been turned
  off or their designation has changed, so opening an old card never clears them. *v1:
  `MechanicChoiceField`, and its tests.*
- **JOB-24** The admitted date is required and starts at today, in India time. A date
  in the future is refused, never moved to today, and so is one before the year 2000
  (CHANGE-14). An earlier date is fine. The picker stops at today, but only the server
  decides. *v1: `clean_admitted_date`.*
- **JOB-25** The internal note is optional, up to 255 characters, about this visit.
  Every role may write it. It is never printed on a bill. Its box starts one row tall
  and grows with its words. *v1: `JobCard.notes`.*

## The customer

- **JOB-26** A customer is optional, because many cards carry none. Their section
  stays folded while it has nothing to show, and it opens by itself for a name, a
  number, a note, or an error inside it. A closed section still saves what is in it.
  *v1: "folded away, because this workshop rarely fills it".*
- **JOB-27** A customer is one record in a workshop, shared by its branches. It is
  found by the name and the number together, whatever the capitals, so typing the same
  two boxes again finds the same record. Another name with the same number is another
  record: one phone can serve a family or a company, and a card's name never changes
  because of another person's visit. PostgreSQL holds this. A customer needs a name or
  a number, or both. *New (ADR-0006, ADR-0030): v1 kept both as text on each card.*
- **JOB-28** Changing the two boxes points the card to the record they name, and no
  other card changes. Emptying both takes the customer off the card. Changing only a
  name's capitals corrects the record. A record left with no card stays, and shows
  nowhere. *New.*
- **JOB-29** A car's customer today is the customer on its newest job card that has
  one. A cancelled card is left out, because it was made by mistake, so its customer may be
  too (JOB-49). It is not saved on the car, so a sale changes nothing but the next card. *v1:
  `known_car.py`, "from the newest visit that recorded either".*
- **JOB-30** A name is tidied like a staff name (STAFF-6), up to 150 characters. A
  contact number loses its spaces, dashes, dots and brackets, and a leading + stays.
  +91 or 91 before a 10-digit mobile goes, so all three are one number. A leading 0
  stays: 080 40000001 is a landline, and it cannot be told from a mobile written with
  a 0. Anything else must be 7 to 15 digits, so a landline and a Gulf number are fine.
  Letters are refused. *v1, changed: v1 saved whatever was typed, and its WhatsApp
  button read the number later.*

## An amount on each job, and the card's total

In place of v1's one labour charge for the whole card (ADR-0051).

- **JOB-31** Went with ADR-0051: one labour charge for all the work, typed once under the jobs.
  Now each job has its amount (JOB-73), and the charge adds them up (JOB-74).
- **JOB-32** Went with it: how the box of that one charge read what was typed.
- **JOB-73** Each job has an amount at the end of its row, typed by Office or an owner, before
  the work or after it: the quote first, and the charge once the job is done. An empty box is
  a job not priced yet, and it stops the settle once the job is done (SETTLE-55). A 0 is typed
  on purpose, for a job whose labour sits on another job, like brake discs changed with their
  pads. An amount needs its job's words. Its box follows ADR-0029 and ADR-0047. *New (the
  client's request). v1 had an amount on each job until 2026-08-04, then one labour charge.*
- **JOB-74** The labour charge is the amounts of the done jobs added up (JOB-69), and nobody
  types it. It stands under the jobs and says how many of them are done, "Labour charge, 4 of
  5 jobs done", because it is less than the card's total while work goes on (JOB-76). *v1,
  changed: typed there.*
- **JOB-75** Later says that the customer does not want a job now. Office or an owner sets it
  with one tap, beside Done, and takes it back with one tap. Such a job has no Done tick,
  counts in no total, is never on the bill, and is not asked for at the settle (SETTLE-10).
  Its amount stays in its box. Its row turns to sand, and a chip that says Later, with a
  clock, stands where Done stood, because a job is never both: a done job has no Later, and
  PostgreSQL holds that. So what stands on a job first stays: a tick from a page that did not
  show its Later is not saved, nor a Later on a job that was ticked meanwhile, and a notice
  says so. The row keeps who put it off, and when. For Floor the Later jobs are one grey line
  under the others, "Later: Rear shock absorber replacement", so nobody writes one a second
  time. When the card ends, such a job is a job not done, so the car's next card shows it
  (FOLLOW-1). *New.*
- **JOB-76** At its foot, a card that has not ended shows Office and owners its total: every job
  that is not Later, done or not. It is the figure for the call with the customer, so it follows
  what is typed, and not only what is saved. The server works it out (ADR-0016), and a figure
  older than what was typed last stays out of sight until the new one is there. Under it stands
  how many jobs are in it, and how many are for later: "5 jobs, 1 for later". A job typed a
  second time is one job there too, as in the save (JOB-37). When an amount is missing, a line
  says so: "Too low: 1 job has no amount yet." A card with no job shows none of this, and
  neither does one that has ended, because its bill says what it came to. The bill comes to less
  while a job is not done (SETTLE-1). *New. With the parts it stands on three tiles: Jobs;
  Parts, with every part, bought or not yet; and Total, the two together. Under Parts stands
  what is in it, "2 spare parts, no products", because a total said before the oil and the
  filter are on the card is too low. The line then counts the parts with no customer price too,
  and beside it stands Fill empty prices (PART-34).*
- **JOB-77** Floor ticks and unticks any job, priced or not, because a bill never shows work
  that was not done (JOB-69). Floor never takes a job off the card that has an amount, nor one
  that is for later, and never gives it other words, because its price would then stand on other
  work. Both are refused beside it, with its own words back in the box, and the page says to ask
  the office: "Clutch overhaul was not saved, because this job has a price." A job with no
  amount is Floor's to write and to take off. *New: ADR-0042 left it open.*
- **JOB-78** The card keeps a step, Price changed (JOB-39), when a saved amount of a job changes:
  when another is typed, when it is emptied, and when it goes with its job. The step says what it
  is about, what it came to before and now, who and when. No reason is asked, because the bill is
  not final yet. A first price leaves none, as in the change history (CHANGE-7). What a part comes
  to for the customer leaves the same step, with the parts: when another price is typed, when how
  many moves it, and when it goes with its row. *New: an amount made lower in place of a discount
  left no trace, and the discount audit showed nothing.*
- **JOB-79** A box of money that this person changed, and that was changed since their page
  opened, is refused beside it: "This was changed to 14,900 while your page was open. Check it,
  then save again." Nothing is saved, and what was typed stays (JOB-44). The next save takes it,
  because the person has seen the other figure. It is so for an amount that is emptied with its
  job too, and then it names the job, whose row stands empty. It names nobody: a first price
  leaves no step that could (JOB-78), and on a slow network it may have been an earlier send of
  their own. It is so for a job's amount, and with the parts for a customer price and a shop
  price typed in a row. Every other box keeps JOB-43. *New.*
- **JOB-80** A job typed again with an amount is the job it repeats (JOB-37). Its amount goes
  there when that job has none, and is refused beside it when that job has another: "This job is
  on the card already, at 800. Change its amount there." One job typed twice on a new card is
  the same. When that job is Later it stays so, and a notice says it. *New.*

## Concerns and jobs

- **JOB-33** Car Concerns lists what is wrong with the car: what the customer reported, and
  what the owner or a mechanic finds, on a test drive, with the scanner or on the lift. A
  doubt is said in its words, like Gearbox oil leak? Open the cover to check. Each has a
  status: Pending, Working or Fixed, each with its word and its colour. A new one is
  Pending. A status box takes its colour as soon as it changes, before saving. *v1:
  `JobCardConcern`. v1, changed: v1 called the list Customer Concerns, and a mechanic's
  findings go in it too (ADR-0042).*
- **JOB-34** Jobs lists the work the car needs or got, each as the name of the work, like
  Front brake pad replacement, so it reads right on the job card before the work and on
  the bill after it. A job may be written at any time: after the inspection, before the
  work, or after it. A job holds up to 150 characters, a concern up to 255. Spaces at the
  ends and double spaces go. Both boxes offer names as they are typed, and a job with a word
  that nobody knows has a small mark (`docs/rules/names.md`). *v1, changed: v1 wrote what was
  done, after the work, under Job Performed, and a concern had no limit. The bill keeps the
  heading Job Performed (SETTLE-6).*
- **JOB-35** Each list keeps one open, empty row at its end, and typing into it, a job's amount
  too, opens the next, so there are no Add buttons. An untouched open row is never saved. A
  status or a tick alone is not typing, and an open row's status stays grey. With no script, one
  open row comes back after each save. *v1's Old Bills, chosen in the lab.*
- **JOB-36** Emptying a saved row's words and saving removes that row. When a job had an amount,
  the save's notice says what went: "Front brake pad replacement, 1,800, was taken off." *v1:
  its blank rows, worked out again on every submit. Now the server decides.*
- **JOB-37** The same words twice on one card, whatever the capitals, are one row, and
  PostgreSQL holds this. A new row that repeats one is left out with no error, so a slow
  network can never add lines twice. A job typed again with its Done tick ticks the one it
  repeats, when the page showed it, because only a done job goes on the bill (JOB-69), and
  none is ever unticked so. One that the page did not show keeps its state, and a notice says
  to tick it there: someone else added it, or the same send did the first time, and someone
  may have taken its tick off since. A saved row changed to repeat another is refused next to
  it. *New.*
- **JOB-38** Rows stay in the order they were added. *v1.*
- **JOB-68** Each job has a Done tick in its row, after its words. A new job is not done until
  someone ticks it, because a bill must never show work that was not done. Every role that
  changes job cards ticks or unticks it while the card has not ended (JOB-53): the mechanic as
  the work is done, or Office before the bill. A tick is saved like any other box (JOB-43). *New
  (ADR-0042): v1's jobs had no tick.*
- **JOB-69** Only a done job goes on the bill (SETTLE-1). A job not done stays on its card
  when the card ends, settled or No charge, as the record of work found and not done, and
  the car's next card shows it (FOLLOW-1). *New (ADR-0042): until then a refused job had to
  be deleted before the bill, and its record went with it.*
- **JOB-70** A job saved before the Done tick came counts as done, so a bill settled before
  it prints as it did. *New (ADR-0042).*

## History

- **JOB-39** Every step of a card is a row with its time, one per change, saved in the same
  transaction as the change: Car in when the card is made, each change of a concern's status, On
  hold and Off hold (BOARD-28), Price changed (JOB-78), Completed and Completion undone
  (COMPLETED-19), No charge and No charge undone (NOCHARGE-6, NOCHARGE-11), Settled and Bill
  cancelled (SETTLE-23, SETTLE-59), and Cancelled (JOB-51). It cannot be filled in later. A
  job's tick is not a step (ADR-0042). *New. Phase 6 adds Part ordered and Part received, each
  with the part's name, when they are marked on the job card or on Parts orders. The two days
  are the part's own, so a day put right on the part's card is no step (PART-11).*
- **JOB-40** A step also keeps who acted, by login, and the lead mechanic at that
  moment, because a shared Floor login says only its own name, like Floor tablet
  (ROLE-3). *New.*
- **JOB-41** A concern's status and its newest step always agree, and a test checks it.
  A save that changes no status adds no step. Removing a concern removes its steps. A
  new concern already Working or Fixed gets its step when it is saved. *New.*

## Saving

- **JOB-42** A double tap or a slow network never makes a card twice. The form's address
  holds the new record's key, and a repeat opens the card saved the first time. Its
  notice says that the form already made this card, never that it was saved now, because
  a page brought back by Back may hold something else, like another amount.
  Another plate is named as not saved. The key used by another workshop or branch
  answers "Not found". *New.*
- **JOB-43** A save changes only what this person changed since opening the page, in one locked
  transaction. So a tablet left open all morning can never put back Office's fix or a concern's
  old status. When two people change one box, the later save wins, but for a box of money
  (JOB-79). A row someone else removed stays removed (JOB-71). *New: v1 saved every box on the
  page.*
- **JOB-71** What a person typed on a row that someone else removed, before the save or while
  it waited, is not saved, and never lost in silence: a notice names the row and the words
  typed there, or says that the change to it was not saved, for a status or a tick. A save
  that is refused says it too, because its page comes back without the row. *New (decided
  2026-12-22): the page said only "updated".*
- **JOB-44** A refused save says so in a notice with its sound, says how many things to
  fix, and lists each one by what it holds, like "Concern, AC not cooling". Each error
  also sits next to its box, and everything typed stays. *v1: `_collect_problems`.*
- **JOB-45** After a save the card stays open, with a notice and its sound. *v1.*
- **JOB-46** The button says Save Job Card on a new card and Update Job Card on a saved
  one, both in ink, our main button (ADR-0036). It shows it is busy after one tap. *v1,
  changed: v1's new-card button was green, and in v2 green means done or paid; v1's
  Update was amber, the colour family of our gold.*
- **JOB-47** Once anything is typed and not saved, the pinned head turns from white to
  soft amber with an amber line under it and, from 576 pixels wide, says Unsaved. The
  changed box gets an amber edge, painted inside it so nothing moves. Leaving the page
  asks first, on a card over it, for a tap on a link, and for a button that saves something
  else, like Add the inspection (FOLLOW-6): Not saved yet, with Stay here and Leave without
  saving. About a reload, a closed tab and the browser's own Back, the browser asks by
  itself where it can. An iPhone's never does, so there they still lose what was typed. Only
  a save that goes ends the unsaved state: one that did not, with no internet, keeps
  everything (`docs/DESIGN.md`, Screen states). *v1: `jc-dirty`. v1, changed: v1 had only the
  browser's question, so an iPhone never asked. With the parts, Save takes the place of the
  word Unsaved (JOB-81).*
- **JOB-81** While something is typed and not saved, Save stands in the pinned head, on every
  screen, in place of the word Unsaved, so a long card is saved from anywhere on it. The button
  at the page's end stays (JOB-46). After a save the page keeps its place, and the notice
  stands over it, under the head. In the lists Enter goes to the next box, and never saves.
  *v1, changed: v1 had a round Save button over the page. Built with the parts, when the form
  is long enough to need it.*
- **JOB-48** An empty box is white with a red bar on its left until it is filled, and a filled
  box is soft grey, in colour only, so nothing moves, and it never blocks a save. The customer's
  name and number and the note have none, because they are empty on most cards. A job's amount
  has one (JOB-73), but not on the open row, nor on a job for later, because nobody is asked for
  those. The chassis code and the VIN have one, on the owners' word. *v1, changed: v1 drew a red
  hairline all round, which reads as an error on every new card. It is not the error state.*

## Cancelling

- **JOB-49** A job card is never deleted. A card that should not exist is cancelled: the car
  left before anyone looked at it, or the card was made by mistake. It keeps its number and
  everything on it, and nothing is emptied first, because the owners check what it held
  (JOB-64); only a part that was bought, or a product, has to leave it (JOB-52). A visit where
  someone looked at the car, and the customer pays nothing, ends as No charge instead
  (NOCHARGE-1, NOCHARGE-2). *v1, changed: v1 deleted a card with no parts, no labour and no
  payment, and kept a copy in its Deletion History.*
- **JOB-50** Only Office and owners cancel, from the job card's menu (JOB-65). It asks
  first, on a card over the page, with a reason that must be typed, up to 255 characters.
  Its words say what Cancel is for: a card made by mistake, or a car that left before
  anyone looked at it. Its two buttons say Keep job card and Cancel job card. A GET on
  Cancel's address shows the job card with that question open, so it works with no script.
  *v1: `jobcard_delete`, `office_required`. v1's reason was optional; here it tells the
  owners why a car ended with no money. v1, changed: v1's Delete was a button at the end of
  the form.*
- **JOB-51** A cancelled card frees its car at once for a new card. Its page says
  Cancelled, with the reason, who and when. Every box is locked and looks it, and a send
  is refused. It cannot be brought back: if a card was cancelled by mistake, a new card
  takes a new number. *New.*
- **JOB-52** A card with a part that was bought, or with a product, cannot be cancelled until
  they are taken off it, because a shop is owed and the shelf gave: the refusal names them
  (PART-14, PART-19, PART-21). A part that is not ordered holds nothing back. A settled card
  can never be cancelled (SETTLE-37). *v1: its delete guard. The parts half comes with the
  parts (Phase 6).*
- **JOB-64** When a card is cancelled, the owners get an alert. It says what the card held,
  its concerns, its jobs with what they came to, and the parts it asked for, so a cancelled
  card with work on it stands out. *v1: `RECORD_DELETED`. v1, changed: v1's alert named only
  the card. Built with the bell (Phase 6).*

## Who may do what

- **JOB-53** Every role makes and changes job cards (ROLE-15, ROLE-19). *v1:
  `staff_required`.*
- **JOB-54** Floor's form has no customer boxes, and its jobs have no amount and no Later. They
  are left out, never hidden, so they are nowhere in Floor's page, and a send that names them
  changes nothing (ROLE-13, ROLE-16, ROLE-17). The labour charge and the card's total are not
  there either (JOB-74, JOB-76). A new card from Floor has no customer and no amount, and Office
  prices it after. With the parts the same is true of every shop and price (PART-31). *v1,
  changed: v1 sent the boxes hidden and put the saved values back on the server, after a Floor
  login turned a 5,000 rupee bill into 1 rupee.*
- **JOB-55** Floor's section is called Workshop Note, with the note alone. For Office and
  owners it is called Customer & Notes. *v1, ROLE-17.*
- **JOB-56** A role that may not save, like a read-only one added later, does not open
  this page or see its New button (ROLE-5). It reads a card on Job card view, built with that
  role or with Car profiles (After). *New.*

## The screen

- **JOB-57** The page is v1's job card, in its order: Car Details, the customer section, Car
  Concerns, Jobs with the labour charge under them, the card's total (JOB-76), then the button.
  In Phase 6 Spare Parts and then Products come right below the jobs (PART-6). *v1, chosen in
  the lab (`docs/design/`). v1, changed: v1's lists were called Customer Concerns and Job
  Performed (JOB-33, JOB-34).*
- **JOB-58** The head stays pinned while the page scrolls, in one row. It says New Job Card,
  or the car with its colour dot, its plate and its number, and the card's menu (JOB-65) is
  at its right, with Unsaved before it while unsaved (JOB-47). Under 576 pixels the number
  hides, as the word Unsaved does, so the car's name keeps room. A long car name is cut short,
  and the plate and the number never are. *v1, changed: v1's head said Editing, did not show
  the number, and had the Invoice button where the menu is.*
- **JOB-59** The plate comes first, before the brand and the model, as on v1's Old Bills,
  so a known car can fill them (KNOWN-4). *v1, chosen in the lab.*
- **JOB-67** A card on hold says so under its head, in amber, as a completed card says
  Completed in green: On hold, then why and for how long in the board's words, like Parts, 8
  days (BOARD-11), then who put it on hold and when. It goes when the hold ends, so the notice
  It is off hold now (BOARD-24) speaks of a hold the page has shown. *v1, changed: v1 showed
  the hold only on its read-only page, with no reason and no time.*
- **JOB-60** A longer list never means more queries (`tests/test_query_counts.py`). *New.*
- **JOB-65** The job card's menu, behind the three dots in its head, holds what can be done to
  the card, each row only for a role that may do it: Mark Completed first, in green, while the
  card is open (COMPLETED-12); Bill, unless the card is cancelled or No charge (SETTLE-4,
  SETTLE-5, JOB-72); No charge, while the card has not ended and comes to 0 (NOCHARGE-3); Undo No
  charge, for owners, on a No charge card (NOCHARGE-11); and Cancel job card last, in red,
  after a thin line, while the card has not ended (JOB-50). So Floor's menu has only Mark
  Completed, and a settled card's only Bill. A role with nothing to do on a card, like Floor
  on a completed card, gets no menu, and neither does a new card. Undo Completion stays on
  the Completed list (COMPLETED-15). *New: v1 had the Invoice button in the head and Delete
  at the end of the form. In a menu, whoever adds the last job marks the car completed
  there, with no trip back to the board.*
- **JOB-72** Bill, while something typed is not saved, saves it first, in the same step, then
  opens the bill, as Mark Completed does (COMPLETED-12). A wrong box stops both: nothing is
  saved, and the page says what to fix. When the save first asks which car it is (KNOWN-13),
  the answer saves and opens the bill. With nothing typed, Bill only opens the bill, and saves
  nothing. *New (decided 2026-12-22): with 43,000 typed as the labour charge, Bill on an iPhone
  showed the old amount, and the new one was lost with no word.*

## The live board

- **JOB-61** The home page is the live board, so a card can be found. Its rules are in
  `docs/rules/live-board.md`. *New.*
- **JOB-62** Owners and Office start a card from the New button on this page, and Floor
  from New on its tab bar (ROLE-26). *v1.*
- **JOB-63** A job card's page lights the home tab, Floor's new card lights its New tab,
  and a completed card's page lights Completed, for a role that has that tab (ROLE-28,
  COMPLETED-27). *New: v1 lit no tab there.*

## Left out for now

- The car's parts (`docs/rules/parts.md`): the next steps of Phase 6.
- The Profile button: Car profiles (After). A button comes with its page (ROLE-32).
- Names offered as you type for the car: Phase 6 (`docs/rules/names.md`).
  Photos: After. Warranty cards, v1's second kind of card: After.
- Job card view, the read-only page: After. Nothing at go-live leads to it: v1 opened it
  from the car's profile, Fleet accounts, its Job Cards list, warranty and its delete page,
  and the job card itself shows every state. It is built with Car profiles, from a car's past
  visits, or with the first read-only role, whichever comes first. Its Copy button and the
  hold are on the job card now (JOB-66, JOB-67). The card's steps on screen come with it, or
  with the change history.
- v1's Job Cards list page, a search of every card: in no module. Every card that has not
  ended is on the live board or the Completed list, every settled one on Paid bills, and every
  visit that left a job not done on the Follow-up list (FOLLOW-8). Only cancelled cards, and
  No charge cards with no job left to do, are on no list: decided with Pending and paid bills
  (2026-12-12). The owners' alert for each one leads to it (JOB-64, NOCHARGE-10), and Car
  profiles (After) lists every visit of a car.
- The light that runs around the button, the squash on a tap, and the flash on a new row:
  polish, for after go-live if the owners miss them. v1 flashed a row because its Add button
  was far from the new row, and there is no Add button now.
- Each job's price as it was on the last bill of the same model, in grey, and who did each job:
  After (Suggested job amounts and Done by, `docs/MODULES.md`).
