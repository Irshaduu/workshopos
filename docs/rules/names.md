# Rules: names while typing

The rules of Suggestions as you type (`docs/MODULES.md`): as a person types, a box offers the names
that fit, so one thing is written in the same words each time. Taken from v1 and checked in v1's code
(`script.js`, `old-bill-core.js` and `views/autocomplete.py`). How the list looks: `docs/DESIGN.md`.
Words: `docs/GLOSSARY.md`. The code: `apps/core/names.py` for which names fit, and each box's own
names in its app.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number. The numbers that are missing here
  belong to the boxes that are not built yet (Left out for now).
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what changed),
  or **new** (v2 only).

It is built box by box. A product's category is the first: it has the fewest names, and its card
tries the list over a card before the job card's tables need it.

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
  "220" finds C220d. *v1, changed: most of v1's boxes looked for the letters anywhere, so "b" gave
  ABS Module first.*
- **NAME-17** A name typed a little wrong is still found. When no name fits, those come that one
  small slip hides: in a word one letter wrong, missing or too many, or two that changed places; or a
  space too many or too few. So "engine oils" finds Engine oil, and "brakepad" finds Brake pad. A
  word of fewer than four letters is never read as a slip, and a figure never is, because 530d is
  another car than 520d. While any name fits, a slip brings none beside it. *New.*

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

## Left out for now

Decided on 2026-12-15, and built next, box by box. Their numbers are kept for them.

- A concern, a job and a part's name (NAME-2, NAME-4 to NAME-7, NAME-15, NAME-16, NAME-18 and
  NAME-20): from one ready list for every workshop, and from the words that this workshop has used on
  two job cards, so a slip typed once is offered to nobody. A part or a job with a word that nobody
  knows gets a small mark, Check spelling, which never stops a save.
- A car's brand, model and chassis code (NAME-8, NAME-9, NAME-19 and NAME-21 to NAME-24): the
  workshop's own cars first, then the ready list, with no setting. A brand or a model on neither is
  chosen from the names near it, or added with a small Add inside the box.
- The page Brands and models (NAME-10 to NAME-14), with one action, Change name, which can be undone.
  There is no such page for parts, concerns and jobs, as v1 had one with rename, merge and delete:
  tried on a copy of v1, a rename there changed a bill that was paid, and a wrong merge could not be
  undone. Every word stays on its job card as it was typed, so such a page can still come later.
- Ready names in the Category box on a workshop's first day, when no product has a category yet: not
  decided. It is looked at with the ready list.
