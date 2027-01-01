# Rules: names while typing

The rules of Suggestions as you type (`docs/MODULES.md`): as a person types, a box offers the names
that fit, so one thing is written in the same words each time. Taken from v1 and checked in v1's code
(`script.js`, `old-bill-core.js` and `views/autocomplete.py`). How the list looks: `docs/DESIGN.md`.
Words: `docs/GLOSSARY.md`. The code: `apps/core/names.py` for which names fit,
`apps/core/ready_names.py` for what a ready list offers, `apps/core/used_names.py` for a workshop's own
names, and each box's own names in its app. The ready lists are plain files, one line for a name:
`apps/inventory/ready_parts.py` and `apps/jobs/ready_names.py`, with the words that are no slip in
`apps/inventory/known_words.py`. To change what every workshop is offered, change a line there.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number. The numbers that are missing here
  belong to the boxes that are not built yet (Left out for now).
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what changed),
  or **new** (v2 only).

It is built box by box: first a product's category, which has the fewest names, then a concern, a
job and a part. A car's brand, model and chassis code come next.

## The list under a box

- **NAME-1** A box that offers names shows them in a list of our own, right under it, 300 ms after
  the last key, as every search does. A tap takes a name, and so does Enter on the one that the
  arrow keys are at. Taking one only fills the box: nothing is sent. Typing something else is always
  allowed, and no box changes what a person typed by itself. With nothing lit, Enter does what it
  always did in that box, so a word of one's own is never changed for a name that was near. An
  arrow key pressed before the names of a word are there waits for them, and lights one of those. Escape
  closes the list and not the card under it, and Tab goes on. A box that was left never opens its
  list for a late answer. The list is never the browser's own (`<datalist>`): a phone shows that one
  above its keyboard, and on an iPhone it can stand on top of what is typed (WebKit bug 305719, open
  on 2026-12-29). *v1: its own list under the box, and since 2026-09-17 never the browser's. v1,
  changed: v1's list had no keys and no words for a screen reader.*
- **NAME-3** A name fits when every typed word starts one of its words, in any order, whatever the
  capitals, the spaces and the signs. So "filter oil" finds Oil filter, and "oil" never finds
  Ignition coil. A word starts after a sign too, and at a figure: "benz" finds Mercedes-Benz, and
  "220" finds C220d. In a box with a ready list the workshop's own names come first, those used most in
  the last 12 months at the top, or a product's categories from A to Z (NAME-25). Then come the list's:
  the usual ones, so "oil" gives Engine oil; then one that is typed in full, those that start with what
  was typed, and last those found by another name. A name where a typed letter is only in what is done
  to a part comes after them all, because nearly every job ends in replacement, and who types an r
  wants a radiator. *v1, changed: most of v1's boxes looked for the letters anywhere, from A to Z, so
  "b" gave ABS Module first.*
- **NAME-17** A name typed a little wrong is still found. When no name fits, those come that one
  small slip hides: in a word one letter wrong, missing or too many, or two that changed places; or a
  space too many or too few. So "engine oils" finds Engine oil, "brakepad" finds Brake pad and "wd40"
  finds WD 40. A word of fewer than four letters never has a wrong letter, and a figure never is one,
  because 530d is another car than 520d. While any name fits, a slip brings none beside it. *New.*

## A concern, a job and a part

The boxes of a job card's Car Concerns and Jobs, and the name of a part bought from a shop, on Add a
part and on the part's card. The Spare Parts rows of a job card get the same box when they are built.

- **NAME-2** A name is offered when it is on the ready list, or when this workshop has used it on two
  job cards; for a part, on two parts that it bought. So a slip, or a sentence about one car, is typed
  once and offered to nobody. It is worked out from the job cards each time, and nothing is stored, so
  nobody keeps a list. *New: v1 learned every word it saw, so its list needed a page to clean it, and a
  slip was offered to the next person.*
- **NAME-22** These boxes open only while someone types, and show 8 names at most, because there are
  hundreds: a tap or an arrow key alone opens nothing. *New. What a tap shows on a car's boxes comes
  with them.*
- **NAME-4** The same words in other capitals are one name. It is offered as the ready list spells it,
  and one that is not on the list in the capitals it was typed in most. What a person typed stays as it
  is (NAME-1): only a name that they take has the list's spelling. *v1.*
- **NAME-5** A workshop is offered only its own words and the ready list's, and its words are those of
  all its branches. The words of a cancelled job card do not count, because it was made by mistake, nor
  will those of an old bill. *v1, for an old bill.*
- **NAME-6** A suggestion never shows an amount, a customer or a plate. So a name that holds a phone
  number or a plate is never offered, however often it was typed. *New.*
- **NAME-7** A wrong word is put right on its own job card, while the card has not ended. A settled bill
  keeps what it printed (SETTLE-34), and no page renames a word on old cards. *v1, changed: there a
  rename reached a bill that was paid.*
- **NAME-15** The ready list has each thing once, under one name, as a bill prints it, and it knows the
  other names people say for it: pollen filter, AC filter and dust filter all find Cabin filter. They
  only find it. Its row says which one did, "also called pollen filter", because the two may share no
  word. *New: v1's list had four names for that one filter.*
- **NAME-16** A side that is typed is kept in the name, before it or after it: front, rear, left, right,
  upper, lower, inner and outer. "Wheel bearing front right" offers Front right wheel bearing. So the
  list holds a wheel bearing once, with the sides it can have, and a side it cannot have offers
  nothing. A side alone asks for the usual parts that have it. *New.*
- **NAME-18** The ready jobs are made from the ready parts: Oil filter gives Oil filter replacement, and
  some parts also have cleaning, repair, or removal and installation. Beside them stand the jobs that
  are about no one part, like Wheel alignment. Each is the name of the work (JOB-34), and "replaced",
  "changed" and "oil change" find it too. *New: v1 put its verbs behind a part's name.*
- **NAME-20** A part or a job with a word that nobody knows has a small mark in its box, Check spelling.
  It shows once the person has left the box, and again when the page opens. It never stops a save, and
  it goes when the word is put right, or when a second job card, or a second part, has the word too.
  - A word is known when it is in a ready name or another name for it, is a side, has a figure in it,
    like 5W30, or is one of the plain words of a workshop, like leaking, or a maker, like Bosch. A
    plural and the other forms of a known word are known.
  - It is never on a word in another script, like Malayalam, because nobody here can tell.
  - Each page asks about all its words in one question, and nothing is stored.
  - It shows only while the card can be changed, and never on a bill or a statement. A concern has
    none, because it is a sentence, and so always new.

  *New (decided 2026-12-15).*

## A product's category

- **NAME-25** The Category box of a product's card offers the categories that hold a product
  (STOCK-2), from A to Z: on New product, on Edit product, and on New product's card on a purchase
  (STOCK-6). A tap on the box, or an arrow key, shows all of them, however many they are, because a
  person looks whether theirs is there. In a box that is filled, its own name is lit among the
  others. A card that opens with the keyboard in this box does not open the list: only a person does.
  *New (decided 2026-12-29): until then this one box had the browser's own list.*
- **NAME-26** A word that is no category yet says so before the save, in the list's last row: "New
  category: Engine oils", with Engine oil, the name near it, above. The row goes as soon as more is
  typed, until it can say the new word. It never stops the save, and a tap on that row only closes
  the list, because a new category is a right answer too. A wrong one is
  put right with Change a category (STOCK-2). A category that holds no product any more is a new one
  here, as it is for the save. *New.*
- **NAME-27** While the word typed is no category yet, the ready part names that fit stand under the
  workshop's own categories, each with a plus, because a tap on one makes a new category. So a new
  workshop is offered the right word from its first day, and one thing has one name on the shelf, at
  a shop and on the bill, which prints a product by its category (PRINT-23).
  - They fill the list up to 4 names, so that the row of NAME-26 still shows above a phone's
    keyboard. The usual parts come first, and here those are also what a job uses up and the small
    parts, because a shelf holds them: "eng" gives Engine flush, and not Engine block.
  - A thing that has a category already is never offered as a new one, or it would stand twice in
    the Stock list. A workshop that says Brake oil finds its own when "brake fluid" is typed, "also
    called brake fluid", and one that has Brake Pads is not offered Brake pad.
  - A ready name that is typed in full is there once, in its own place and as the list spells it,
    and says what NAME-26 says: "New category: Grease".
  - A slip finds one only when it finds no category of the workshop, which is most likely the one
    that was meant (NAME-17).

  *New (decided 2027-01-01).*

## Left out for now

Decided on 2026-12-15, and built next. Their numbers are kept for them.

- A car's brand, model and chassis code (NAME-8, NAME-9, NAME-19, NAME-21, NAME-23 and NAME-24): the
  workshop's own cars first, then the ready list, with no setting. A brand or a model on neither is
  chosen from the names near it, or added with a small Add inside the box.
- The page Brands and models (NAME-10 to NAME-14), with one action, Change name, which can be undone.
  There is no such page for parts, concerns and jobs, as v1 had one with rename, merge and delete:
  tried on a copy of v1, a rename there changed a bill that was paid, and a wrong merge could not be
  undone. Every word stays on its job card as it was typed, so such a page can still come later.
- A line in Before you settle (SETTLE-10) that names the jobs still marked. Office reads each job again
  as it types the amounts, with its mark beside it. If the staging trial shows a slip on a bill.
