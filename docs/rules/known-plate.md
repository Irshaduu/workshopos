# Rules: known plate

The rules of the Known plate module (`docs/MODULES.md`), taken from v1 and checked in
v1's code (`workshop/known_car.py`, `known_car_lookup` in `workshop/views/autocomplete.py`,
the lookup script at the foot of `jobcard_form.html`, `workshop/vehicle_ids.py`, and their
tests in `test_known_car.py` and `test_vehicle_ids.py`). It changes these job card rules:
JOB-14, JOB-15, JOB-16, JOB-20 and JOB-59 (`docs/rules/job-card.md`). Why a car is one
record: ADR-0030. Why these rules: ADR-0031. Words: `docs/GLOSSARY.md`. The code: the
`known_plate_` files of `apps/jobs/`, and `apps/vehicles/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

v1 knew a car only by its plate: its job cards held the car as text, so the plate was the
car. Now a car is one record with its whole history (JOB-11). Its plate can change, and two
records can disagree. These rules find the car, fill the card from it, and ask before one
car's record is used for another.

## Finding the car

- **KNOWN-1** A plate names the car that has it today. A plate that no car has today, but
  that a job card came with, is an old plate: it names the car of the newest such card,
  because a car keeps its history when its plate changes, like a car from another state
  registered here, or a temporary plate made permanent. A plate can also pass to another
  car, so a save never takes an old plate on trust: it always asks (KNOWN-10). A plate no job
  card has come with names no car. *v1, changed: v1 knew a plate only as the plate itself.*
- **KNOWN-2** The server finds the car the same way when it fills the boxes and when it
  saves the card, so a page with no script saves the same card. *New.*
- **KNOWN-3** A car can be left with no plate for a while, when the car in front of you
  takes its plate (KNOWN-10). Its job cards keep the plates they came with, and it is found
  again by its VIN (KNOWN-11). Its job card that waits for its bill can still be changed, and
  keeps the plate it came with. A car with neither a plate nor a VIN stays, with its history, and
  its next visit starts a new car. *New.*

## Filling a new job card

- **KNOWN-4** On a new job card, leaving the plate box asks the server what the workshop
  knows about that plate. The car's brand with its model, its colour with Other's own
  colour, its chassis code and its VIN fill their boxes, each group whole or not at all, so
  a card never shows one car's brand beside another car's model. The mileage, the lead
  mechanic, the date and the note belong to this visit, so they are never filled. *v1:
  `known_car.py`, "each is answered whole".*
- **KNOWN-5** A box a person typed into, or emptied, is never touched. When the plate
  changes, what the fill wrote is taken off at once, with the line, the offer and a customer
  copied from it (KNOWN-7), and the new answer fills it again. So a plate typed wrong and then corrected never keeps the first
  car's details: not while the new answer is on its way, and not when it never comes. A save
  tapped before it comes sends those boxes empty, and when the fill wrote the brand and the
  model, it is stopped until they are filled. An answer that comes after the plate changed again is dropped. A page that comes
  back after a refused save or a question has the plate's answer with it: a box that still
  holds what the car holds counts as the fill's, and a box holding anything else counts as
  typed. That page cannot know a box was emptied before, so an empty box is filled. If the
  server cannot be reached, typing still works. *v1, changed: v1's lookup script took the
  details off only when an answer came, so a failed answer kept the first car's.*
- **KNOWN-6** A fill marks the card unsaved, as typing does (JOB-47), and the VIN's meter
  and the colour's swatch, rail and dot show what it wrote. *v1: `jcFormTouched()`.*
- **KNOWN-7** The last customer (JOB-29) is offered, never filled. Their name and number
  show greyed and in italics inside the two customer boxes, with one Use last visit button
  beside the name's label, which copies both. The offer shows only while both boxes are
  empty, and it stays on a page that comes back. The customer section opens to show it, but
  never again after someone closed it. When the plate changes, the customer copied is taken
  off with the fill (KNOWN-5), because it is the last customer of the plate before; a person
  who changed either box since keeps both. A page that comes back counts the two boxes as
  copied while they hold the answer's customer. *v1, changed: v1 offered the customer the
  same way ("the customer is offered, never filled", because cars change hands, and that
  number is the one the bill's WhatsApp button opens), but kept a copied customer when the
  plate changed.*
- **KNOWN-8** Floor's answer has nothing about the customer: no name, no number and no
  button, anywhere in what is sent (ROLE-17). The same permission that picks Floor's form
  decides it. *v1: `include_customer`.*
- **KNOWN-9** A line under the plate box says what the plate found, only when it matters:
  an old plate, with the car's plate today; and a car with an open job card, with its
  number, and a link when it is in this branch (JOB-4). For any other known car, the filled
  boxes say it. A page that comes back keeps the line, and when the save refused the plate
  for its open card, only the refusal says so. *New.*

## The save asks first

- **KNOWN-10** A known plate typed with another brand is never saved over that car, and an
  old plate always asks, even with the same brand. The card says to check the plate on the car
  in front of you. It names the car that has the plate, or had it, and what was typed: "KL10AA1000
  is the plate of Toyota Innova. Last in on 3 Mar 2026. You typed BMW 520d." A plate typed wrong is
  fixed in its box. "The plate is right, same car": the brand and the model typed replace the
  saved ones (JOB-14), and an old plate is the car's plate again. "The plate is right, another
  car": the car in front of you, checked against its RC, takes the plate as a new car, and the
  Toyota keeps its visits. The new car takes nothing the Toyota holds: a chassis code, a VIN
  or a colour the same as the Toyota's was written by the fill, so it is dropped, and what was
  typed stays. If the plate was the Toyota's plate today, it has none until it is found again
  (KNOWN-3). A car with that plate today and an open job card is refused before any of this
  (JOB-4). The same card comes when the brand changes on a saved card whose car has
  another visit. *New (ADR-0030).*
- **KNOWN-20** A VIN typed over the car's own is never saved in silence, because it may come
  from the wrong RC, or the plate may be typed wrong and be another car's. The card says to check
  the plate and the VIN on this car's RC, with the car's name and both VINs: "Its VIN is
  WBA8E9C50GK123456, and you typed WBA8E9C50GK654321." Its one button, "Both are right", puts the
  VIN typed in the place of the saved one. It never makes a second car. When
  the VIN typed is on another car too (KNOWN-11), the same card names both cars, and one tap
  answers for both. A car with no VIN yet takes the one typed with no question here. The car of a
  saved card with no other job card takes the VIN typed with no question; here, as in KNOWN-10 and
  KNOWN-15, a cancelled one counts too. A person who said that the plate is right for this same
  car (KNOWN-10) is not asked about its VIN too. *New (decided 2026-12-22): until then the VIN,
  the model and the colour of the car were written over in silence.*
- **KNOWN-11** A VIN saved on another car is never moved quietly: the save asks. When the
  other car has the same brand, and the car in front of you has no record of its own yet (a
  plate the workshop has never seen, a card's car with no other visit, or after "another car"
  in KNOWN-10), it asks "Did it get a new plate, KL10AA1000?". "Yes, a new plate": the card is
  that car's, and the plate typed is its plate from today, while its earlier cards keep theirs.
  When the boxes still hold the name the fill wrote for the first car, that car keeps its own; a
  saved card brings no name with it (KNOWN-14). Otherwise it asks to check the plate and the VIN on
  this car's RC. When this car keeps the VIN, the other car's VIN is emptied, and its empty box
  asks for it at its next visit (JOB-48). Two cars that both have visits are never joined: there
  is no merge tool. *New: a VIN never decides alone, and a new plate is offered only when the
  brand matches. It replaces JOB-20's refusal.*
- **KNOWN-12** A plate or a VIN is never taken from a car with an open job card, because
  then both cars are in the workshop and one card is wrong. The save is refused next to the
  box, naming that card, with a link when it is in this branch, so that card is fixed
  first. An old plate takes nothing from its car, so it asks first: another car is free, and
  same car is refused (JOB-4). *New.*
- **KNOWN-13** A question is a card at the top of the form, with everything typed kept below
  it. It shows what does not match and says what to check. The likeliest reason is a typing slip,
  so fixing the box and saving again is always the first way out, and it changes nothing on the
  car that was asked about. The answers are buttons that send the form again. Each says what is
  right, never only yes or no, so a person who typed wrong finds no true one: "No, another car"
  was true for a plate typed wrong, and took the plate off the car that has it. Enter in a box
  saves again and never answers. An answer names the car it is about, so if the records changed
  in between, the save asks again. One question at a time; an answer already given stays for the
  next one, and a refused save forgets them all, so each can be given again, differently. It
  works with no script, and it uses no job card number (JOB-6). *New: v1 never asked. Its words
  were changed on 2026-12-22.*
- **KNOWN-21** After a save that was answered, the notice says what it did to the cars, so a
  person knows what a tap did, and a wrong one can be put right by hand. It says that a new car
  was saved, or which car the card is on now; what changed on the card's car, its name, its plate
  or its VIN, with what it was before, like "The VIN of BMW 520d is changed. It was
  WBA8E9C50GK123456."; and what became of the other car, like "The other car, Toyota Innova, has no
  plate now, and keeps its visits." It is read from the records, never from the answer, so it is
  true whatever was tapped. A save that asked nothing says only that it saved (JOB-45), but for a
  saved card whose VIN box was emptied: "BMW 520d has no VIN now. It was WBA8E9C50GK123456." *New
  (decided 2026-12-22).*

## Moving a job card

- **KNOWN-14** On a job card that has not ended, open or completed (COMPLETED-4), a plate
  that names another car (KNOWN-1) asks "Move this job card?", naming it. Move: the card is
  that car's now, with its number and everything on it, and the plate typed is that car's
  plate from today. Nothing else from the form goes on that car, except as KNOWN-16 says, and
  its boxes then show its own. An old plate asks to check the plate, as in KNOWN-10. Same car:
  the card moves, and the old plate is that car's plate again. Another car: this card's car takes
  the plate, and nothing changes on the other one. A plate another car has today has no such
  answer, because a plate is on one car: fix the box instead. *New. It replaces JOB-15's refusal.*
- **KNOWN-15** On a job card that has not ended, a plate that names no other car becomes its
  car's plate with no question when the car has no other visit: a typing slip fixed. When it
  has, the save asks whether the car got a new plate. A new plate: the car's plate changes from today, and
  its earlier cards keep theirs. Another car: the card moves to a new car with this plate,
  and the first car keeps its plate and its visits. *v1, changed (JOB-15): v1's card held
  the plate as text.*
- **KNOWN-16** A new car made by a move takes the brand and the model the page shows, and of
  its other boxes only what was typed, because the rest describes the car it leaves. A car a
  move leaves with no other visit was typed for the car in front of you, so what it holds goes
  into the boxes empty on the car the card moves onto, never over what that car holds. A car
  with other visits gives nothing. A car that a move leaves with no job card is removed: it
  was made by mistake, and nothing else knows it. A car with any job card is never removed.
  *New.*
- **KNOWN-17** Every role that changes job cards may move one (JOB-53), because Floor
  already answers the same questions when it makes a card, and every question names the
  cars first. A cancelled card never moves (JOB-51), and a settled one never does
  (SETTLE-37). *New.*

## Who may do what

- **KNOWN-18** Every role looks up a known plate (ROLE-15). The lookup only shows: it
  answers a GET, and refuses a POST (ROLE-5). *v1: `staff_required`.*

## The answer

- **KNOWN-19** The answer is a small part of the job card's page, made by the server
  (ADR-0016). A lookup whose session has ended sends the whole page to sign in (SIGN-39).
  Any other refusal or error stays out of the page, by the base page's htmx setting, so the
  page stays as the plate's change left it (KNOWN-5). *New.*

## Left out for now

- Old bills answer too, for what their paper carries (the brand, the model and the
  customer's name): with the old bills tool (Phase 6). *v1.*
- The car's page, with its plates, its visits and its VIN: Car profiles (After), with these
  same rules.
- Joining two cars that both have visits: only if the staging trial shows a need
  (ADR-0031).
- A plate that passed between two cars of ours of the same brand: the save asks to check the
  plate and the VIN (KNOWN-20, KNOWN-11), and when both are right, that visit goes on the first
  car. Asking which car it is took two questions, and made a typing slip harder to put right.
  Change plate on Car profiles takes the plate off the first car, by hand. If the staging trial
  shows such plates: one question, with the two cars' names on its buttons.
- Names offered while a brand or a model is typed: Phase 6 (`docs/rules/names.md`).
- The History switch (ADR-0028) may hide another branch's visits from the line under the
  plate box and from the questions: with Branch screens.
