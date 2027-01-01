# Rules: shops

The rules of Spare shops (`docs/MODULES.md`): the shops the workshop buys parts from, each part
bought, Parts in hand, paying a shop, its discounts and its printed statement. Taken from v1 and
checked in v1's code (`SpareShop`, `JobCardSpareItem`, `SpareShopPayment` and `SpareShopDiscount`
in `workshop/models.py`, `workshop/views/spare_shop.py`, `discounts.py`, `delete_window.py`, the
templates in `spare_shops/`, and the supplies shop side in `inventory/models.py` and
`inventory/views_suppliers.py`, which keeps the same money rules). Why every kind of shop has one
set of records, and a shop part one record: ADR-0044. Words: `docs/GLOSSARY.md`. The code:
`apps/suppliers/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what changed),
  or **new** (v2 only).
- The step is built in four pull requests: the shops; shop parts, with Parts in hand; payments,
  with the discount and Cash purchase; and the statement. Each section says which builds it.

## The shops

Built with the shops.

- **SHOP-1** A shop is a place the workshop buys from. Every kind of shop has the same records
  and the same money rules, built once (ADR-0044). This step builds spare shops, where a part is
  bought for a car; Stock shops use the same records for the shelf (`docs/rules/stock.md`). *v1,
  changed: v1 had two sets of shop tables, and their copies of the money rules drifted.*
- **SHOP-2** Spare shops and Stock shops are two lists, as in v1. A shop's kind comes from the list
  it is added from, and nobody is asked. A shop that sells both is on both lists, with two
  accounts. *v1.*
- **SHOP-3** A shop belongs to the workshop and is shared by its branches, like a customer. What
  was bought from it, its payments and its discounts belong to a branch. A shop of another
  workshop, or a part, payment or discount of another branch, is never found (ROLE-10). *New
  (ADR-0006, ADR-0028). Whether a balance shows for each place or for all is decided with Branch
  screens.*
- **SHOP-4** A shop has a name, a phone and an address. The name is required, up to 150
  characters; the phone, up to 20, and the address, up to 300, may be empty. When it is saved,
  spaces at the ends and double spaces go, with the marks that copied text carries and nobody can
  see, and the capitals stay as typed. *v1: `SpareShop`. v1, changed: v1 kept double spaces.*
- **SHOP-5** No two shops of a workshop share a name, whatever the capitals or the way a device
  stores its letters, and a turned-off shop's name counts: a shop used again is turned on, not
  added again, and the refusal says so, because the list keeps the turned-off shops closed
  (SHOP-13). PostgreSQL holds it. With Stock shops, a name is once in each list. *v1, changed:
  v1's pages asked whatever the capitals, but its database rule looked at exact capitals.*
- **SHOP-6** New shop adds a shop, turned on, from a card over the Spare shops list, and opens its
  page. A double tap or a slow network never adds it twice (`docs/ARCHITECTURE.md`, Saving once),
  and an old card sent again with something else in it says that it was not saved. *v1:
  `spare_shop_create`. Saving once is new.*
- **SHOP-7** Edit shop changes the name, the phone and the address of the same record, so all that
  was bought from the shop and paid to it stays with it. Only the boxes a person changed are
  saved, so two people with the card open never undo each other (ADR-0030). *v1:
  `spare_shop_edit`. Saving only what changed is new.*
- **SHOP-8** A refused New shop or Edit opens its card again, with each error beside its box, and
  what was typed stays. *v1, changed: v1 went back to the page with a message, and what was typed
  was lost.*

## Turned off

Built with the shops. The check of what is to pay comes with shop parts.

- **SHOP-9** A shop no longer used is turned off, never deleted, because what was bought from it
  and paid to it points to it. Turn on brings it back. There is no delete. *v1: archive, so that
  "money owed must always be reachable". v1, changed: one word for it, Turned off
  (`docs/GLOSSARY.md`).*
- **SHOP-10** Turn off is refused while anything is to pay, and the refusal says how much. With
  nothing to pay, or with an advance, it is allowed. What any branch has to pay counts, each
  branch's own, because turning a shop off turns it off for all of them (SHOP-3): an advance one
  branch paid never hides what another still has to pay. *v1: `spare_shop_delete`. The branches are
  new. With a part and its shop (`docs/rules/parts.md`), it is refused too while a part there has no
  price yet, because it is owed as well (SHOP-18), or is still on the way, because it must come; the
  refusal says how many (decided 2026-12-31).*
- **SHOP-11** Turn off and Turn on are two buttons with two addresses, never one switch, so a
  repeat changes nothing. Neither asks first, because the other undoes it, on the same page. *New,
  as for staff (STAFF-13, STAFF-14). v1 went back to its list, because an archived shop had no
  page.*
- **SHOP-12** A turned-off shop's page still opens, to read and to print, and says it is turned off.
  Nothing on it changes until it is turned on: it is not edited, no part is added, changed or
  deleted, and no payment or discount is saved or deleted. Its page says so at the top: "Turned off.
  Turn it on first, to pay it or change anything on it." Record a payment and the pencils are gone,
  its three dots hold Turn on, and with nothing bought yet it does not say where to add a part. A
  card that was open while someone turned the shop off saves nothing, and the page says so. *v1,
  changed: v1's archived shop answered "not found", so its history had no page.*
- **SHOP-13** The Spare shops list shows the turned-off shops last, by name, closed under
  Turned-off shops with their count. A row in the top block's three dots leads there too, and
  opens them. *v1, changed: v1 listed them on a page of their own, from the same three dots.*
- **SHOP-14** A turned-off shop is offered nowhere a shop is chosen. Its parts in hand still show
  on Parts in hand, marked Turned off. *v1: an archived shop's group carried a badge and took no
  new part.*

## The Spare shops list

Built with the shops; what was bought and what is to pay with shop parts; what was paid, and an
advance, with payments.

- **SHOP-15** The Spare shops list is for Office and owners, in v1's layout (ADR-0045). Its top
  block, a white card, holds how many shops there are, then its biggest figure, what is to pay to
  all of them together and to how many: each shop's To pay added up, so an advance at one shop never
  lowers it; and beside it, when there is one, what the shops with an advance hold. Then one card
  for each shop: its name, phone and address; its To pay, Advance or Nothing to pay, in a box at the
  card's right; "2 parts not priced" when it has some; and three small figures, Purchased, Paid
  (with any discount under it) and Items. Each figure stands on a flat tile: To pay red on soft red,
  as v1's was (decided 2026-12-15), Nothing to pay green on soft green, and an advance and every
  plain figure on sand. Two columns of cards on a laptop. *v1: `shop_list.html`, a card for each
  shop with its balance and three figures. v1, changed: the top block holds the total, where v1's
  dark bar held only the count; flat warm tints on white in place of the dark bar (decided
  2026-12-15); two columns on a laptop, where v1 had one on every screen.*
- **SHOP-16** The shops come in the order they were last bought from, the newest first, so the
  shops used every day are at the top. A shop with nothing bought yet comes after them, by name.
  *v1, changed: v1 read the newest job card that used the shop; v2 reads the newest ordered day,
  because `suppliers` never reads job cards (ADR-0044).*
- **SHOP-17** Parts in hand is a button at the list's head, its word dropped on a narrow phone, as
  in v1. New shop and Turned-off shops are in the top block's three dots. Cash purchase comes after
  the shops, under Paid on the spot, with its line of help (SHOP-67); it is in no count of the shops
  and in none of the top block's figures, because nothing is ever to pay there (SHOP-71). A tap on a
  shop's card opens its page. A list with no shop turned on says so, with New shop. *v1.*

## Shop parts

Built with shop parts.

- **SHOP-18** A shop part is one part really ordered or bought from a shop. It is owed from the
  day it is ordered, priced or not, so every part on a shop's page counts. A price asked from a
  shop before ordering, for an estimate, belongs to the job card (PART-3). *v1, changed: v1 counted
  any row with a price, ordered or not.*
- **SHOP-19** A shop part is one record from the day it is ordered until it is on a car
  (ADR-0044), and so it stays there: the job card's line points to it (PART-4, PART-18). Until Parts
  on the job card is built, every shop part is a part in hand. *v1, changed: v1 copied the row into
  the job card and deleted the old one, and once lost a shop's balance that way (AUD-0109).*
- **SHOP-20** A shop part has its shop, its name, its quantity, its shop price per unit, the day it
  was ordered, the day it was received, and Ordered for: the car it was bought for, in words, like
  BMW X5 KL07AB1234. The name is required, up to 100 characters, and its box offers names as it is
  typed (`docs/rules/names.md`); Ordered for may be empty, up to 255.
  It also keeps who typed it, and when. *v1: `JobCardSpareItem`, with its Ordered For note. Who
  typed it is new. Its transport and its expected days come with Parts on the job card (PART-16,
  PART-17), for a part in hand too.*
- **SHOP-21** The quantity is required: it starts at 1, is above zero and at most 999999.99, and has
  at most 2 decimals, so 6.5 litres can be typed. Its box reads a number as a bill prints it
  (ADR-0047): a comma only where it groups the digits, like 1,000, and the zeros after the second
  decimal, so 16.000 is 16. 16.005 is refused, never rounded. *v1: `MAX_QUANTITY`. v1, changed: v1's
  quantity could be empty, read as 1.*
- **SHOP-22** The shop price per unit is what the shop asks for one, with GST, as the workshop pays
  it. A line of help says so wherever it is typed: "With GST, as you pay it." It may stay empty, as
  Not priced, which adds nothing to what is to pay, while 0 typed is a free part. It is typed in a
  money box (ADR-0029). *v1: an empty price stored nothing, because "zero is reserved" for free. v1,
  changed: the price of one, never the whole line (SHOP-23). The line about GST is new (decided
  2026-12-18): a bearing at 2,000 with a GST of 360 under it, typed as 2,000, shows 2,000 to pay
  where the shop says 2,360.*
- **SHOP-23** A part's amount is its quantity times its price per unit, rounded half up to the paisa,
  worked out by PostgreSQL for each row. Nobody types an amount, and a part not priced has none.
  *v1, changed: from 2026-08-17 v1's shop price was the whole line, never times the quantity, while
  a shelf part's cost was for one; now every part row is one way (ADR-0044). It is the first
  calculation that rounds (ADR-0029).*
- **SHOP-24** A part's row shows its quantity, its price per unit and its amount side by side, and
  its card shows the sum while it is typed, like 4 x 3,400 = 13,600, so a price typed for all four,
  with a quantity of 4, is seen at once. The server works the sum out, with SHOP-23's own rounding,
  because a script never works out money (ADR-0016). An odd line, like 3 for 1,000, is typed as 1
  set at 1,000. *New.*
- **SHOP-25** A quantity and a price whose amount is too large for a money column are refused in
  plain words, before anything is saved. *v1: `MAX_UNIT_PRICE` and `MAX_QUANTITY`, after an
  oversized figure stopped a shop's page from opening.*
- **SHOP-26** The ordered day is required, and starts at today. The received day may be empty: the
  part is On the way. On Add a part both start at today, as in v1, and Received can be emptied. A
  row left open past midnight never saves the day before as today (CHANGE-20). Neither may be in the
  future or before the year 2000 (CHANGE-14), and Received is never before Ordered; PostgreSQL holds
  the order of the two. *v1: `_clean_spare_dates`, `blank_is_today`. v1, changed: v1's ordered day
  could be empty.*
- **SHOP-27** These are not money days: Office may type any day back, as in v1, because a part
  moves no cash. Cash purchase is the one exception (SHOP-70). *v1.*
- **SHOP-28** A part's day in the money is its ordered day: the balance, the statement and the paid
  marks read it, because the shop's own bill has it. The purchase history can be seen by Ordered
  or by Received, v1's switch, Ordered first: the shop's bills follow the ordered day, and the
  marks then read in order. Received shows the day each package came, the parts on the way first,
  under On the way, in every period. The period filter reads the day the list is seen by, and the
  switch lives in the page's address, like the period. *v1: its Received Date and Ordered Date
  switch. v1, changed: Ordered first, and the money always on the ordered day (decided
  2026-12-15: the shop knows the ordered day, the workshop the received one); a part with no day
  showed in every period.*
- **SHOP-29** A part is changed in a card over the page: its name, quantity, price per unit, days
  and Ordered for. Its shop never changes: a part typed at the wrong shop is deleted (SHOP-31) and
  added again at the right one, so every row of a shop's page was typed at that shop. *v1, changed:
  v1's Edit moved a part, with its debt, to another shop (decided 2026-12-15). With Parts on the job
  card there is one exception: a part on a car may get another shop, with why (PART-13), because on a
  settled card it can be neither deleted nor added again.*
- **SHOP-30** A change that moves a priced part's amount, by a new price, a new quantity or a price
  emptied, is kept in the change history: each figure that moved, its price per unit and its
  amount, before and after, with who, when and why, in a box that must be filled (CHANGE-1,
  CHANGE-5).
  Typing a part's first price is not a change (CHANGE-7). Whoever may change a part may do it at
  any time: a part is a purchase, checked against the shop's paper days later, and the edit window
  is for money that moved (CHANGE-19). *v1, changed: v1 kept no trail of a changed price, so a price
  emptied before a delete left none (decided 2026-12-15).*
- **SHOP-31** A part is deleted after a question, with a reason that must be filled. The question
  says what will then be to pay to the shop, or the advance the shop will then hold, as when the
  part was paid already. Every deleted part is kept in the change history, in the same transaction:
  its day and its amount, or no amount when it was not priced, with who, when and why, at any time,
  and marked as a delete (CHANGE-8). A part given back to the shop is deleted this way. A delete
  goes through even when someone changed the part's price after its question opened, because the
  whole part goes whatever it cost, and the kept amount is the one it had then. *v1:
  `spare_shop_delete_unassigned`, kept in the deletion history. v1, changed: the reason must be
  filled.*
- **SHOP-32** Floor may add a part, never with a price: its form has no price box, and a price sent
  by hand is never saved (ROLE-13). Floor sees no price anywhere (ROLE-16), and never changes or
  deletes a part. After a part is added, Floor's page says "Inform the office after adding." *v1:
  the server dropped a price Floor sent. v1, changed: Floor's form has no price box.*
- **SHOP-33** A double tap or a slow network never adds a part twice, deletes one twice, or keeps
  one change twice. A send is a double tap only when every box in it, and its reason, are as they
  were saved. Any other one under a used card or form, as after Back with no script, saves nothing,
  and the page shows it: the card comes back with the part as it is now, and a used card's address
  goes to the part's row. An Add a part form whose part was deleted since saves nothing too, and
  comes back as it was typed, to be checked and saved again. *New.*
- **SHOP-82** Two people at one part never undo each other. A card saves only the boxes its person
  changed, over the part as it is now (ADR-0030). The quantity and the price are money, so a change
  to either is refused whole when someone else changed one of them since the card opened: the card
  comes back with the part as it is now, and the reason as it was typed. A card for a part that
  someone deleted meanwhile saves nothing, and the page says who deleted it, and when. *New, as a
  settled bill's payments (SETTLE-52).*

## Parts in hand

Built with shop parts.

- **SHOP-34** Parts in hand are the shop parts on no car: bought ahead, or ordered for a car, and
  put on its job card later (PART-18), or taken off one again (PART-19). The shop part keeps that
  fact itself, so `suppliers` never reads `jobs` (ADR-0044). A part in hand may still be On the way.
  *v1: Unassigned Spares, a part with no job card. v1, changed: the name.*
- **SHOP-35** The Parts in hand page, in v1's layout (ADR-0045), lists them in one card for each
  shop, the shops by name, each card with its shop's name, Turned off when it is, and its count,
  then a table, the newest ordered first: the part, with Ordered for under it; its quantity; for
  Office and owners its price per unit and amount, or Not priced; Ordered; and Received or On the
  way. Where the table is wider than a phone it swipes sideways, with a bar under it as in SHOP-46.
  *v1: `unassigned_hub.html`. v1, changed: the price per unit and the amount (SHOP-23).*
- **SHOP-36** The page's head shows how many parts are in hand, as v1's count. For Office and
  owners, its line also shows their amounts added up, and how many are not priced. *v1: the
  count. The total is new.*
- **SHOP-37** Add a part is on Parts in hand, for every role, as v1's Add a Purchase: a card closed
  until it is tapped, then its boxes in the order they are filled: the shop, the part, Ordered
  for, the quantity, the shop price per unit (Office and owners only), Paid by at Cash purchase
  (SHOP-69), the two days, and Save. They stand on two rows, and in two columns on a phone, so
  Save always shows with no sideways scroll (decided 2026-12-22). With no shop turned on there is
  nothing to choose, so the card says that instead. A shop's page has no Add a part, as in v1; with
  Parts on the job card, a part is also ordered from its job card (PART-4). *v1: Add a Purchase on
  `unassigned_hub.html`, and its words with no active shop. v1, changed: one row that scrolls
  sideways, as v1's was, is 1,296 pixels long with these boxes, so its Save was out of sight on a
  laptop too.*
- **SHOP-38** For Office and owners, a part is changed from the pencil beside its price on its
  shop's page, and from its pencil on Parts in hand, as in v1. Its card ends with Delete, and Parts
  in hand also has a bin beside each pencil, as v1's had. With no script the card stands at the top
  of the page, in view. After a save the page comes back to that part, its row lit, with the same
  period and day, so a shop's paper is checked line by line. A new day may move the part to another
  page of the history, and the page goes there with it; one outside the period leaves the page as it
  was. *v1: the shop page's price pencil and the hub's edit and delete. v1, changed: v1 went back to
  the top of the page after each part.*
- **SHOP-81** On its shop's page, a part that is on a car is changed only on the shop's side: its
  shop price per unit, its two days, its shop (PART-13), its transport and its expected days, on an
  open and on a settled job card alike, because the shop's paper is often checked after the car has
  gone. It is the same card that the job card opens (PART-11). Its name and its quantity are on the
  customer's bill too, so they change only on the job card, and a part leaves its car only there, so
  its card has no Delete. A saved shop price is never emptied on a car (PART-12). A new amount asks
  why and is kept, as any other (SHOP-30). It moves what is to pay to the shop and that car's
  profit; the customer's price never follows it, and a settled bill reads its own lines (SETTLE-74).
  A part in hand is changed whole (SHOP-29). *v1: `spare_shop_update_item_price` changed the cost of
  a part on any car, and never the customer's price. v1, changed: it changed the quantity too, which
  a settled bill prints, with no lock and no trail (decided 2026-12-15). Built with Parts on the job
  card.*
- **SHOP-39** Every role finds Parts in hand in the menu, under Stock and shops, and the Spare shops
  list has a button to it, as in v1. *v1, changed: v1's Office reached it only from the button.*

## A shop's balance

Built with shop parts; payments and discounts join it with theirs.

- **SHOP-40** What is to pay to a shop is what was bought from it, less its payments, less its
  discounts, over all time. What was bought is its parts' amounts, and a part not priced adds
  nothing. It is worked out from these rows each time it is read, in one place, and never stored. A
  purchase of stock adds its total (STOCK-24). The opening balance joins it with Go-live tools. *v1,
  changed: v1 stored the totals and refreshed them by hand, and a missed refresh once showed 1,000
  owed to two shops (AUD-0080).*
- **SHOP-41** Above zero it reads To pay, like To pay 22,150; below zero, Advance, like Advance
  2,850, never with a minus; at zero, Nothing to pay. *New: v1's "Balance owed" did not say who
  pays.*
- **SHOP-42** The Spare shops list, the shop's page and the statement's last line show one number
  for a shop, from one selector. *New.*
- **SHOP-43** Every change that moves a shop's balance runs in one transaction and locks the shop's
  row first, with no join, so two saves at once never both pass a check that reads the balance,
  like two discounts that together pass what is to pay. *v1: the discount locked the shop's row.
  v1, changed: every change does.*

## A shop's page

Its head, with the name, the phone, the address and the three dots, is built with the shops; its
figures and its purchase history with shop parts; its payments and discounts, Total paid, an
advance and the paid marks with payments.

- **SHOP-44** A shop's page is for Office and owners, in v1's layout (ADR-0045). Its top block is a
  white card. Its head holds the shop's name, phone and address, its Payments button and its three
  dots; under a thin line stand four flat tiles in v1's order: Items and Total purchased on sand,
  Total paid, on soft green once something is paid, with the discount under it, and the biggest, To
  pay in red on soft red, or Advance on sand, or Nothing to pay on soft green. Under that figure
  stands how many parts are not priced yet, like "2 parts not priced", as on the shop's card
  (SHOP-15): they are owed too, so a green Nothing to pay never hides them. Two tiles a row on a
  phone, four on a wider screen. All four are for all time, because a debt is not a period. A figure
  never breaks over two lines: on a narrow phone it gets smaller, and one with no room beside
  another takes a row of its own. *v1: the shop's header and its four boxes. v1, changed: flat warm
  tints on white, not v1's dark navy (decided 2026-12-15); v1 showed money for all time beside a
  count for the period; and it never said here that parts have no price yet (2026-12-29).*
- **SHOP-45** The period filter, at the top right beside the back control as in v1, cuts the
  purchase history and the payments, never the figures, and opens on This year (PERIOD-2). *v1:
  This Year first on the shop ledgers.*
- **SHOP-46** Its purchase history, as v1's table, shows each part of the period under the day it
  was ordered, a flat sand band, the newest first: its row number, which stays in view while a wide
  table swipes sideways on a phone, with a bar under the table that shows how much more there is
  (docs/DESIGN.md); the car, as its name, colour and plate, which opens its job card, open
  or settled, once a part can be on a car (Parts on the job card), or for a part in hand what it was
  ordered for; the part; its quantity, price per unit and amount; Received or On the way; and its
  paid mark (SHOP-63). It shows 45 parts to a page, as v1, and its count is the period's. The Statement
  and the Ordered and Received switch (SHOP-28) are at its head, where v1 had Print and its switch.
  *v1: the Purchase History table. v1, changed: the price per unit and the amount (SHOP-23); the Job
  card and Photos columns come with Parts on the job card and Photos, and the car itself opens the card,
  in place of v1's column (decided 2026-12-15).*
- **SHOP-47** Its payments and discounts of the period open from the top block's Payments button,
  with their count, as v1's Payment History. A payment and the discount saved with it are one entry,
  so one row, "20,000 Cash, and 500 discount", and one in the count; a discount saved alone has a
  row of its own. Each row has its day, its note and who typed it, the newest first, and its Delete,
  or in its place why it cannot be deleted (CHANGE-12, CHANGE-21). 15 show at a time, with pages.
  The card names the shop and the period, and comes when it is asked for, over the page as it was
  left. *v1: the payments panel, newest by day, 15 to a page. v1, changed: a payment and its
  discount were two rows, each with its own Delete (decided 2026-12-28).*
- **SHOP-48** Its actions, as v1's: Record a payment on the page (SHOP-50); Payments, Edit shop and
  Turn off, or Turn on, in the top block, the last two behind its three dots; and the Statement at
  the purchase history's head. *v1.*
- **SHOP-49** No shop page and no statement shows a customer's name, phone or customer price. On a
  shop's page, which stays inside the workshop, a car is named by its brand, model and plate. The
  statement goes to the shop, so it never shows the plate (SHOP-80). *v1, changed: v1's shop page
  showed them the same way, with no rule and no test. The shop side and the customer side are kept
  apart (SHOP-76).*

## Paying

Built with payments.

- **SHOP-50** Record a payment, on the shop's page under its top block, records one sum on the
  shop's running balance: its day, as a chip that says Today; its amount, above zero; its method,
  Cash, UPI, Card or Bank transfer, in words, with Cash first; and a note, up to 255 characters. It
  is one row, as v1's: on a phone it opens on the day and the amount, and Pay is its last box, one
  swipe away, after the method and the note (decided 2026-12-15), with a bar under the row that shows
  there is more (docs/DESIGN.md). A line under the row says what is
  left after it (SHOP-89), with the way to a discount at its end (SHOP-56). Its edge is one thin
  gold line all round, and v1's travelling light goes round on it in the full gold while something
  is to pay, faster while someone types in it, and still when nothing is to pay or the device asks
  for less motion. A payment here is tied to no part; only one on the spot is (SHOP-69). *v1: the
  shared Record a Payment row, `spare_shop_pay`, and its light. Tally calls this a payment on
  account. v1, changed: Pay is ink, not v1's red (ADR-0036); gold, not blue; Pay inside the row,
  where v1 held it in view; no emoji.*
- **SHOP-51** Record a payment is always there while the shop is turned on, also with nothing to pay
  or with an advance. Only Cash purchase has none (SHOP-71). *v1, changed: v1 showed it only while
  something was owed, and "All Clear!" otherwise; an advance needs it (the plan, 2026-12-15).*
- **SHOP-52** Pay first asks, on a card, as v1 did: "Pay 22,000 to Bosch Car Service Kochi?", with
  the day in amber when it is not today, the discount when there is one, and what is left to pay
  after it: "150 is left to pay after this." That is the figure to read to the shop's collector, and
  it must be the one in the shop's own book (SHOP-89). A payment above what is to pay says so in the
  same question, in a warning's amber: "This is 2,850 more than the 22,150 to pay. The shop will
  then owe you 2,850, as an advance." It then also says how many parts are not priced yet, because
  they may be why. Nothing is saved before Yes, and Yes saves what the question shows. So 2,20,000
  typed for 22,000 is caught. Yes sends back all that the question said of the account: what is
  left, on this list and on both, the parts not priced, and a like payment (SHOP-90). When one of
  them is no longer true, nothing is saved, and it is asked again with what is true now, and says
  that something changed at this shop. So when two people type one payment at one moment, also one
  on each list of the shop, the second is asked again, and reads who saved it first. *v1:
  `confirmPayment`, the day only when it is not today. v1, changed: v1 checked nothing against what
  was owed. What is left is new (decided 2026-12-28): Yes sent back only the advance, so a payment
  that someone else saved meanwhile was not seen.*
- **SHOP-53** Its day is a money day (CHANGE-13 to CHANGE-16): today at first, never in the
  future, for Office no further back than the back-date limit, and for an owner any day. Neither
  the row nor its question, left open past midnight, saves under the day before (CHANGE-20). *v1:
  `money_dates`.*
- **SHOP-54** A double tap or a slow network never saves a payment twice. The payment and the
  discount of one send are saved under its one key, and are one entry from then on (SHOP-47,
  SHOP-60). An old page sent again, like one brought back by Back, saves nothing more, also when its
  payment was deleted since: the page says so, and to look in Payments, which then holds all time. A
  payment with a day outside the page's period, like one of 31 December typed on 1 January, comes
  back to the page for all time too, so Payments always holds what was just saved, and nobody types
  it twice. *v1, changed: v1 saved two. The day outside the period is new.*
- **SHOP-55** Paid means cash on every screen and every report: a discount is never in it. *v1:
  "Paid" is cash and only cash.*
- **SHOP-89** Under the row one line says what the payment does to the account, while it is typed:
  "45,000 to pay. After this, 35,000 is left." It takes the discount off too, and with nothing left
  it says so. Above what is to pay it says, in a warning's amber: "After this, the shop holds an
  advance of 2,000." The server works it out, by the same sum as the save, because a script never
  works out money (ADR-0016). Parts with no price yet are named, because the shop's book has them:
  "35,000 is left, and 2 parts not priced yet." At a shop on both lists it says the two together, as
  the collector's book does (STOCK-16): "With Spare shops, 40,000." And of a payment above this
  list's part it says where the rest belongs: "5,000 is to pay in Spare shops. Type that part
  there." When less than that is left of it, it names the part, so nobody types more there than was
  paid: "5,000 is to pay in Spare shops. Type 2,000 of it there." A discount that would be refused
  says why here already (SHOP-57). While both boxes are empty, or one cannot be read, the line says
  only what is to pay. While its answer is on its way, on a slow network or with none, what an older
  figure left goes out of sight, so it never passes for the true one. *New (decided 2026-12-28). On
  a running balance the figure read to the collector must be the one in the shop's book: so a
  discount that was forgotten, or a bill that nobody typed, is found the same day.*
- **SHOP-90** When a like payment is saved already, the question says so in a warning's amber: "Ravi
  already saved 10,000 for this shop today. If this is the same payment, press Cancel." A like one
  has the same amount and a day at most 3 days before or after, whoever typed it and however it was
  paid, on either list of the shop: one person pays at the gate and types it, and another types it
  again from the receipt. Of several, the one of the nearest day is named, then the one on this
  list. Another day than today is named, and so is the other list, where it asks "If this is the
  same 10,000": one payment for both lists may be split in two equal halves. Pay still saves,
  because two true payments of one sum happen. A discount refused with it names it too (SHOP-57),
  because no question comes then. A discount saved alone is not looked for. *New (decided
  2026-12-28): a double tap was caught (SHOP-54), two people were not, and what is to pay was then
  10,000 too low. Weekly payments made from Friday to Sunday stand at least 5 days apart, so 3 days
  name none of them by mistake; on 9,386 made-up ones of round sums, 5 days would have named 183.*

## The discount

Built with payments.

- **SHOP-56** A shop's discount is what the shop lets the workshop off when it is paid. It is a
  figure of its own, and never what is left: of 45,000 to pay with 10,000 paid, 35,000 is left, and
  none of it is a discount. So the page never works one out and never offers one. Its box, Discount,
  opens in the row, right after the amount, from Add a discount on the line under the row (SHOP-89),
  and stands open while it holds a figure. "Pay 22,000, discount 150" is one save, of two records
  with one day and one note, and one question (SHOP-52). A discount alone is the same row, with the
  amount left empty, and its button then says Save discount. With nothing to pay there is none to
  save (SHOP-57), so the line offers none. *v1, changed: v1 had a discount button and a card of its
  own (2026-09-29). Until 2026-12-28 the box always stood in the row, and nothing said that a
  discount can be saved alone.*
- **SHOP-57** When a discount is typed, the amount paid and the discount together are never more
  than what is to pay. More is refused, in plain words, which say what may explain it. A like
  payment that is saved already may be this one, and may have taken what was to pay (SHOP-90): "Ravi
  already saved 25,000 for this shop today. The amount and the discount come to 25,500, more than
  the 21,500 to pay." At a shop on both lists they say what is to pay on the other one (SHOP-89),
  and they name the parts with no price yet. Only when nothing explains it do they say: "Lower one
  of them. If both are right, save the discount first, then the amount." Both can be right, like a
  payment typed again once later ones have paid the shop, and the amount alone may leave an advance
  (SHOP-52). *v1: never more than what was owed, with the shop's row locked. What explains it is new
  (decided 2026-12-29): with "Lower one of them" a payment typed twice was lowered to 21,000 and
  saved again, and nobody was named.*
- **SHOP-58** A discount is its own record: its amount, above zero; its day, a money day like a
  payment's; and its note. It lowers what is to pay as a payment does, but moves no cash, and it
  never changes what a part or a product cost. A discount that a stock shop's own bill prints is
  typed with that bill, and makes its goods cheaper (STOCK-24, STOCK-33). *v1: `SpareShopDiscount`.*
- **SHOP-59** On the statement a discount is a line of its own (SHOP-83), and in the shop's payments
  it stands with the payment it was saved with (SHOP-47). The reports count it as income on its day,
  as v1 did, unless the accountant says otherwise. A discount on a stock shop's own bill is not
  income too, because that bill's goods cost less by it (STOCK-33). *v1: "Discounts from shops" on
  the Profit page. Built with the reports (After).*

## Deleting a payment or a discount

Built with payments.

- **SHOP-60** A payment or a discount is never changed: it is deleted and typed again. A payment and
  the discount saved with it are one entry, so one delete takes both: typed again beside a discount
  that had stayed, the discount would count twice. A discount saved alone is deleted alone. A
  payment on the spot follows its part instead (SHOP-71). *v1, changed: v1 saved and deleted each by
  itself. Here one send saves both, and deleting them one by one left 26,000 to pay of 47,000, where
  26,500 is right: 25,000 was typed for 20,000, with 500 off (decided 2026-12-28).*
- **SHOP-61** Office may delete one within the edit window, counted from when it was typed, while
  its day is one that Office may date money on, and an owner at any time (CHANGE-9 to CHANGE-11,
  CHANGE-21). A refusal says why and who can (CHANGE-12), and the page says it in place of Delete.
  *v1: `delete_window`. The day is new.*
- **SHOP-62** A delete asks first, with a reason that must be filled (CHANGE-5), and says what goes,
  the discount too, and what will then be to pay. It is kept in the change history in the same
  transaction (CHANGE-3), the first delete of money (CHANGE-8): one change with both figures, under
  the shop, how it was paid, the amount and the note, because a payment has no number. A double tap
  deletes once, and one that someone else deleted first says who and when, as a part does (SHOP-82).
  On a slow network, a question that comes late never takes the place of one asked for after it, and
  never opens once its list is closed. *v1, changed: v1's reason could be empty.*

## The paid marks

Built with payments.

- **SHOP-63** Payments and discounts together cover the parts oldest first, by ordered day, then by
  when they were typed (a stock shop's purchases: STOCK-62). Each priced part shows Paid; Part paid,
  with what is left; or Not paid. A part not priced shows Not priced, and a free part Free. They are
  worked out each time the page is read, and nothing is saved. *v1: Fully Covered, Partially and
  Unpaid, worked out for the page. v1, changed: v1 put parts in hand in the wrong order; Part paid
  names what is left, where v1 named what was covered, because what is left is what the page is
  for.*
- **SHOP-64** A line under Record a payment says how the marks are worked out: "Payments cover the
  oldest parts first." A mark is a word and a sign, never a colour alone, in v1's colours: Not paid
  red with an empty circle, Part paid amber with a pie, Paid green with a tick, Not priced on sand,
  and Free in grey words. *v1: "Applied to the oldest unpaid items first", and its marks' colours
  and signs.*
- **SHOP-65** An advance leaves every priced part Paid. With Go-live tools, the opening balance is
  the oldest debt, so payments cover it first. *v1.*

## Cash purchase

Built with payments.

- **SHOP-66** Each workshop has one ready-made shop, Cash purchase, in the Spare shops list, for
  parts paid on the spot at any shop: a bulb or a hose clip the helper bought for a car. It is the
  last shop to choose on Add a part: Cash purchase, paid on the spot. The stock shops get their own,
  for oil and other stock paid on the spot (STOCK-30). PostgreSQL holds one for each workshop. *New
  (decided 2026-12-15). Tally makes a cash purchase in one entry, with Cash in place of the
  supplier. In v1 a part paid in cash had no shop, and its cash was in no record.*
- **SHOP-67** Its name is the word Cash purchase, written in the code, so it shows in each language
  and nobody types it; a typed shop may not take that name, in any capitals. It has no phone and no
  address, no Edit and no Turn off, and PostgreSQL keeps it so; no Record a payment (SHOP-71); and
  no statement (SHOP-87).
  Its card and its page have one line of help: "For parts paid on the spot at any shop. A part with
  a price is paid when it is saved." *New.*
- **SHOP-68** It is made by one service: from one tap on the Spare shops list while the workshop has
  none, and with Go-live tools from the workshop's set-up. Asked again, the service answers with the
  one there is. *New: Create a workshop is in `accounts`, a floor under `suppliers`, so it cannot
  make it.*
- **SHOP-69** A part saved at Cash purchase with a price also saves its payment, in the same
  transaction and under the same key: the part's amount, dated the part's ordered day, by Cash
  unless another method is chosen in Paid by, with the part's name as its note. So whoever may type
  its price may save it as paid. A part with no price yet, like one Floor added, gets its payment
  when its price is first typed, and a free part when it gets a price. The payment belongs to its
  part, one for each, which PostgreSQL holds. Paid by shows only for a part with a price there. The
  page then says that the payment is saved, with its day. *New.*
- **SHOP-70** At Cash purchase a part's ordered day is its payment's day too, so it is a money day
  from the moment it is typed, with a price or without one (CHANGE-13 to CHANGE-17, CHANGE-20): on a
  day that Office may not date money, the whole save is refused beside Ordered, naming the earliest
  day and who can. A price typed later asks nothing more about the day, so Office prices a part with
  its real day, however late the shop's paper comes. *New.*
- **SHOP-71** The payment follows its part, so nothing is ever to pay at Cash purchase, there is no
  advance, and every priced part there is Paid. A new price or quantity makes it the part's new
  amount, a new name its new note, and Paid by, put right on the part's card, how it was paid. A
  price emptied, or 0, takes it away, and so does the part's delete. What was paid changes only with
  a reason, and is kept once, as the part's own change, with how and when it was paid (SHOP-30,
  SHOP-31), and the page says what became of the payment. The payment is never deleted alone: its
  line in Payments says to change or delete the part. It is money that moved, so Office changes or
  deletes it only within the edit window, counted from when the payment was typed, and an owner at
  any time; past it, the part's card says why in place of those boxes, and the others stay open. The
  part's delete asks its day too, with a price or without one, because its day there is a money day
  either way (SHOP-70, CHANGE-21). The day stays as it is: a part with a wrong one is deleted and
  added again, like one at the wrong shop (SHOP-29). *New. The plan left the payment on its own
  (2026-12-15), but the review of the code found that a price put right from 180 to 150 would leave
  an advance of 30 that no shop gives back, and a deleted part a payment that nobody made.*

## The statement

Built with the statement. A stock shop's follows the same rules, with its purchases where this one
has parts, and what that changes (STOCK-31). A shop on both lists has one for each account
(STOCK-61).

- **SHOP-72** A shop's statement is for the period chosen on its page: what was to pay before its
  first day, its parts, payments and discounts in the order of their days, each with what is to
  pay after it, and what is to pay on its last day, or today when the period ends later, so it
  never has a day in the future. All time starts at nothing, with no line before it, and its head
  reads Up to today's date. A part's line has its quantity, its price per unit, its amount, or Not
  priced, and both its days: the day it was ordered, which is its day in the money (SHOP-28),
  whichever day its page is seen by, and the day it was received, or Not received. Its last line
  adds up what the period bought, paid and was let off. Its head says the period and how many parts
  it lists, and its foot when it was made. It is worked out each time it is read, from the same
  figures as the shop's page (SHOP-42). *v1: both days, Not Received, the count and "Generated ...
  on". v1, changed: v1's dated statement showed only the period's own sum as its Balance to Pay.*
- **SHOP-73** Two periods back to back join with no gap: the first one's last line is the second
  one's first. *New.*
- **SHOP-74** It is one PDF made by the server (ADR-0039), with Share, Download PDF and Open PDF, as
  the bill has (PRINT-7, PRINT-8, PRINT-26); its menu, with no other row, goes where they go, in an
  app installed on an iPhone. It is the plainest paper we make: the shop's name, the word Statement,
  the period, the lines, and at its foot the workshop's name with when it was made. It has no
  letterhead and none of the bill's bands, so nothing on it can pass for a bill (SHOP-80). Only the
  roles that see the shops' money get it (SHOP-77). Its file is named after the shop and the period,
  in the letters PRINT-4 allows. *v1: a plain page with the shop's name and "Generated by" the
  workshop, for Office and owners, its file named after the shop. v1, changed: v1 printed its page
  from the browser.*
- **SHOP-75** A turned-off shop's statement still prints (SHOP-12). *New.*
- **SHOP-83** Of one day, the parts come first, then the payments, then the discounts, each in the
  order they were typed. So a part paid on the day it was bought comes before its payment, and a
  line shows an advance only when there really was one. *New.*
- **SHOP-84** What a figure says on the paper: above zero it is to pay; below zero the word Advance
  stands under it, never a minus; at zero the line reads Nothing to pay (SHOP-41). The last line
  also names who pays, like "To pay, by Workshop A", because the paper carries the shop's name at
  its top and the shop reads it. The first line says how many earlier parts are not priced yet, and
  a line under the table that they add nothing, because they may be why the shop's own figure is
  higher. *New. v1: Balance to Pay, with no word for an advance.*
- **SHOP-85** A long statement goes on to the next page with the same margins: the column headings
  repeat, a row never splits, and the last line never stands alone at the top of a page. Each page
  after the first names the shop and its own number, like 2 / 5, so loose pages find each other. A
  figure never breaks over two lines, a crore with its paise too. *New, as a long bill (PRINT-20).*
- **SHOP-86** Its page shows the paper, scaled down whole on a phone (PRINT-2), under the period
  filter, so the period can be changed there too, and its back control goes to the shop's page as it
  was left, in the period shown. It is reached from the purchase history's head, and from a shop
  with nothing bought once something is paid, like an advance. *v1: Back, and Print to PDF. New: the
  period on the paper's own page.*
- **SHOP-87** Cash purchase has no statement: the paper goes to a shop, and no shop stands behind
  it. *New (decided 2026-12-17).*
- **SHOP-88** One statement holds at most 1,000 lines, about 40 pages. For a longer period its page
  says so and asks for a shorter one, and makes no PDF; two statements join with no gap (SHOP-73).
  *New: a PDF is laid out in memory, about 0.2 MB for each line, and 2,600 lines took 612 MB
  (measured on 2026-12-17), so one with no limit could stop a small server for everybody. The load
  test on staging (Phase 7) checks the number, with a stock shop's, which is heavier (STOCK-31).*
- **SHOP-80** The statement leaves the workshop, and a file that is sent can be passed on. Its job
  is a cross-check between two sides who know each other, so it prints only what that needs. Of the
  shop and of the workshop it has only the name: no logo, address, phone, email or person (decided
  2026-12-15). The two names stay, because a shop sells to many workshops, and a paper with no
  sender checks nothing. A car on it is only its brand and model, from its job card, like BMW X5.
  Never printed: a plate, a VIN, a chassis code or a colour; a customer's name or phone; a customer
  price, or what is left on a part; what was paid to bring one (PART-16); the number of a job card
  or of the workshop's own bill; who typed a line; and what a person typed for the workshop itself,
  which is Ordered for and the note of a payment or a discount, because either can hold a plate, a
  name or a private word. So a part in hand names no car. A test fills every one of these with a
  marked value and looks for it on the paper; what a car brings joins it with Parts on the job card,
  and until then no line names a car. *v1: its statement named a car by its brand and model only,
  with no test. v1, changed: v1 also printed Ordered for, and when a part was taken off a car, v1
  wrote that car's plate into it (`spare_shop_unassign_item`), so those plates did go to the shop;
  and it printed each payment's note.*

## Who may do what

Built with the shops, each permission with its page.

- **SHOP-76** The shops are the shop side of the workshop. It is kept apart from the customer side
  (customer prices, bills, settling) and from the stock side, each with permissions of its own,
  and never one permission for all that Office does. So a team that buys and a team that sells can
  each see only their own, with More roles. *New.*
- **SHOP-77** The shop side's permissions, each naming its roles one by one: seeing the shops and
  their money, shop prices included; saving a shop (New shop, Edit shop, Turn off and Turn on);
  seeing a shop's phone, on a page and in a card's box alike (ROLE-13); seeing Parts in hand;
  adding a part there; typing a shop price, and changing or
  deleting a part; and paying a shop and giving its discount, and deleting them. Today Owner and
  Office have all of them, and Floor sees Parts in hand and adds a part with no price. *v1:
  `office_required` on the shop pages, and Floor's Unassigned Spares (ROLE-18, ROLE-19).*
- **SHOP-78** A page that shows and a page that saves ask for different permissions, so a
  read-only role added later can never save (ROLE-5). *New.*
- **SHOP-79** What Office sees (`docs/MODULES.md`) can later take shop phones and shop prices from
  Office; Office then has Floor's form. *New. Built with What Office sees.*

## Left out for now

- Each shop's opening balance, typed once by an owner and then locked, the oldest debt: with
  Go-live tools.
- The stock shops' own Cash purchase (STOCK-30): Stock shops (`docs/rules/stock.md`).
- Putting a part in hand on a car and taking it off, a part ordered from the job card, another shop
  for a part on a car, and Parts transport: with Parts on the job card (`docs/rules/parts.md`).
- The shop's own bill number on a part: later. The client pays a running balance, not bill by
  bill.
- Cheque as a method: later, because it is not common in Kerala.
- A Paid at once tick on an ordinary shop, for a workshop that pays every shop at the counter:
  later, if a workshop asks. Cash purchase covers the need now.
- GST on what is bought: Phase 9.
- The alerts for money dated back, a delete and a shop turned off: with the bell (Phase 6).
- A balance for each place: with Branch screens (SHOP-3).
- A search on these lists: v1 had none. Later, if real use asks.
- The financial year as a period: PERIOD-6.
