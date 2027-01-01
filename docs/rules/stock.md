# Rules: stock

The rules of Stock shops and of the stock itself (`docs/MODULES.md`): the products the workshop
keeps on its shelf, how many there are, counting them, what is bought from a stock shop, and what a
product costs. Taken from v1 and checked in v1's code (`models.py`, `signals.py`, `costing.py`,
`views.py` and `views_suppliers.py` of `inventory/`, with their templates and their tests). A stock
shop itself, its payments, its discounts and its statement follow the shops' own rules
(`docs/rules/shops.md`), because every kind of shop has one set of records (ADR-0044). Why a
purchase and the shelf are kept apart, and how the cost is worked out: ADR-0046. Words:
`docs/GLOSSARY.md`. The code: `apps/inventory/` for the shelf, `apps/suppliers/` for the shops.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number. The rules stand here by subject, so
  their numbers do not run in order.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what changed),
  or **new** (v2 only).
- The step is built in four pull requests: the products, with the count and Low stock; the stock
  shops and their purchases; the paid marks and the statement; and the cost, with the selling price.
  Cash purchase comes last, after every other go-live module. Each section says which builds it.

One question says where a thing is typed: **what is it for?** For the shelf, Stock shops. For one
car, Spare shops. For the workshop itself, like gloves, tea and the current bill, the Cashbook. In
Spare shops a part is typed, when it is ordered. In Stock shops a bill is typed, when it has come
(STOCK-20).

## Products

Built with the products. The selling price on a product's card comes with the cost.

- **STOCK-1** A product is a thing the workshop keeps on its shelf: its category, its name, its
  unit, and how many are usually kept. Each one is needed. The unit's box opens with Choose, and
  nothing is saved until one is chosen, because a unit is fixed once the product has moved
  (STOCK-4). As one is chosen, the boxes beside it say it, and the help of the selling price speaks
  of that unit alone (STOCK-50). The name is the brand and the kind or size, and for oil never the
  can's size: one oil in cans of 4 and of 3.5 litres is one product. A category and a name have up
  to 100 characters, tidied as a shop's name is (SHOP-4). Usually kept is above zero, because Low
  stock is measured from it, and PostgreSQL holds it. A product belongs to the workshop and is
  shared by its branches; what moved it belongs to a branch. *v1: `Item`, with its Average Stock
  above 0. v1, changed: the unit is new, and v1's name held 200 characters while a job card's part
  held 100. Decided 2026-12-23: the box had piece chosen already, so 10 litres of a new oil were
  saved as 10 pieces, for ever.*
- **STOCK-2** The category is the word the customer's bill prints, like Engine oil, never the brand
  (PRINT-23). It is chosen or typed on the product's card, whose box offers those there are, then
  the ready part names, and says when a word is a new one (NAME-25 to NAME-27,
  `docs/rules/names.md`). It has no page: a category with no product shows nowhere, and takes the
  spelling typed when it is used again. Change a category, in the Stock list's three dots, gives one
  a new name for every product in it, and its own name in other capitals is just saved. A name that
  is there already asks first: "Engine oil is already there. Move 3 products to it?" The move is
  refused, naming the products, when both categories hold a product of one name (STOCK-3). *v1,
  changed: v1 had a page of categories, with add, edit and delete, and refused every name that was
  there.*
- **STOCK-3** Two products of one category never share a name, whatever the capitals or the way a
  device stores its letters. A turned-off product's name counts too, and PostgreSQL holds it. A name
  that only looks like another's asks first, because one product typed twice splits its number and
  its cost: "Bosch is already there, in Wiper blade. Is it the same product?" Two names look alike
  when their letters and digits are the same, whatever the signs and the spaces between them, so
  5W30, 5w-30 and 5W 30 are one; and so do two of one name in two categories. The answer is about
  the product the question named, so a name changed after it asks again. Enter in a box never
  answers it: it sends the card again, and the question stays. *v1: its Add product looked in every
  category and offered the one it found. v1, changed: v1's database rule looked at exact capitals.
  Decided 2026-12-28: the shops' own bills print one oil as 5W30 and as 5W-30, and the second
  spelling made a second product with no question. The price: 4.5 mm and 45 mm ask once.*
- **STOCK-4** The units are piece, litre, kg and metre, and every quantity on a screen stands with
  its unit. In a box to type in, the unit is the very word chosen on the product's card, the same
  beside every number: litre, piece, metre or kg. Where one product is in view its price says the
  unit too: per litre. A can or a bottle is a piece, or its litres are typed: 2 cans of 5 litres is
  10. A quantity follows SHOP-21, so 16.000 on a bill is typed as it stands, and a piece is a whole
  number. The unit is fixed once the product
  has moved, because its old numbers would change their meaning. The customer's bill prints the
  quantity as a plain number. *New: in v1 nobody could tell whether 5 was cans or litres.*
- **STOCK-5** A product no longer kept is turned off, never deleted, and only when its number is 0
  in every branch. The refusal says why: "On the shelf there are still 3 litres", or the branch
  that has them, or, below zero, that a bill is not typed yet or a count is wrong. Turn on brings
  it back. A turned-off product stands last in the Stock list, closed under Turned-off products
  with their count, as the shops do (SHOP-13), for the roles that can turn it on. It is in no chip,
  no count, no new purchase and no job card's search, and its page still opens. The amounts of an
  old purchase that holds it can still be changed. All that moves its shelf asks to turn it on
  first, before any other question: another quantity of it, a new date that moves its goods,
  another answer about its count (STOCK-64), a delete of that purchase, and a bill of it typed
  late. The page says it as it is typed, just when the save would; while the question about its
  count is open it says nothing yet, because a yes moves nothing. *v1, changed: v1 turned a product
  off at each shop, showed it everywhere all the same, and deleted one with no history. v1's guard
  looked at any number but 0 too.*
- **STOCK-6** New product is in the Stock list's three dots, and on a purchase when the name typed
  there is not found. It is saved once, however many times it is sent, and the list comes back at
  its row, lit. On a purchase it opens on a card over the page, so nothing typed is lost, and the
  new product gets its row there. When another category has the name, a yes gives that product the
  row (STOCK-3). *v1, changed: v1 made a product only from a shop's page.*
- **STOCK-54** Edit product, from the three dots on its page, changes its category, its name, how
  many are usually kept and its selling price, and its unit until it has moved. Only the boxes a
  person changed are saved (ADR-0030). A new name shows on the old purchases too, because they hold
  the same product. A settled bill keeps its own copy of what it printed (SETTLE-34). *v1:
  `edit_catalog_item`. v1, changed: v1 could never change a product's category.*

## How many are on the shelf

Built with the products.

- **STOCK-7** A product's number is worked out from its stock movements each time it is read: its
  last count, then what came in and less what was used after it. It is never stored and never typed
  over. *v1, changed: v1 stored it and moved it through signals.*
- **STOCK-8** The number may go below zero, because a part a mechanic has taken is a fact, and
  nobody is ever stopped by it. The product then shows as Below zero, apart from Low stock, with
  what to do, the bill first: "More was used than was typed in. Is a bill not typed yet? Get it and
  type it. If no bill is missing, count it. Do not order by this number." At 0 the product's page
  says None left and asks the same question, because a full shelf whose bill is not typed yet reads
  0. Floor types neither a bill nor a count, so there it says to tell the office. *v1:
  `NegativeStockTests`, and its "stock discrepancy", which is a hard word.*
- **STOCK-46** A movement keeps two moments: when it happened, which is its place in the order, and
  when it was typed. Goods stand at the start of their bill's day, before that day's uses and
  counts, unless an answer about a count puts them before it or after it (STOCK-11, STOCK-64). So a
  movement's day may be another than its purchase's date. A use happened when its line was added to
  the job card, and keeps that moment when its quantity or its product is put right later. A count
  happened when it was typed. A use and a count each take a moment after all that moved the product
  before them, whatever the clock says, so two counts never share one, and a count holds all before
  it. Of one moment goods come first, then what was used, then a count, and goods of one moment
  join as one (STOCK-39), also those of two bills that came after one count. The number (STOCK-7)
  and the cost (STOCK-38) read this one order. *v1: goods before uses on one day. v1, changed: v1
  dated a use by the day the car came in, so oil that came on the 10th could not price a car of the
  5th that used it on the 12th.*
- **STOCK-13** A product's page has its figures on top, with how many are on the shelf the biggest,
  then its stock history: all that moved it, the newest first, 45 to a page. Each row has its day,
  Came in, Used or Counted, by how many, and the number after it, so a wrong number can be
  explained, and a day it went below zero is seen. A count's row has who counted beside its day, its
  reason, how it differs from the rows before it as they are now, and what that is worth: a bill
  typed since, for a day before the count, may have filled the gap. Then it says both numbers,
  because the system said another one then: "5 litres less than the system says now, worth 5,000. It
  said 10 then." Count history does the same (STOCK-56). A row that came in names its shop, "Came in
  from Malabar Lubes", and opens the purchase, and a row that was used names its car, "Used on BMW
  X5", with its plate and its job card's number under it, and opens the job card, for the roles that
  may see them. Goods that stand on another day than their bill's date (STOCK-11) say that date too:
  "Came in from Malabar Lubes, bill of 19 Dec". Under goods that came in stands what was paid for
  one of them, with its share of the bill's GST and less its discount (STOCK-44), or that they were
  free: "Paid 1,180 per litre". It says paid, because on this page cost is only the average
  (STOCK-51). *v1, changed: a product had no page, and v1's Stock History showed only what was used,
  this week or last week.*

## Counting

Built with the products, and the question of STOCK-11 with the purchases. What a count found, in
rupees, comes with the cost.

- **STOCK-9** Count: Office or an owner types how many of a product are really there, never a plus
  or a minus, on a card over the product's own page. That is the one way to count, so every count
  starts where the history stands, and what explains the difference is found first. A line under the
  box says what the number would change as it is typed: how many more or fewer, and what that is
  worth, for a role that sees what a product costs. For more than the system says, it says first to
  type the purchase that may be missing, because a count would hide it; and for fewer, once a job card
  has products, to look for one that is missing there (PART-25). A count that differs needs a
  reason, which is asked only once it differs. *New. Saving a difference in place of the number ended
  wrong in 8,040 of 20,000 made-up months with late bills. Decided 2026-12-21: Count stock, a list
  with a box for every product, was taken out, because a count is a last step and that page made it
  easy to type over many numbers at once.*
- **STOCK-58** A count is never a button on a page. It is a row of a product's three dots, after a
  thin line and in amber, the colour of a row to take care with, like Turn off. Its card opens with
  a warning before anyone types: "Use this only as the last step, when the shelf and the system do
  not match." Then three lines, each led by a few words that tell it alone: "First check the shop's
  bills and this product's history. If a purchase is missing or wrong, fix it there. Then its money
  is right too." "Count only what nothing explains, like what the workshop used itself, a spill,
  something missing, or goods given back to a shop." "Your number replaces the system's. The owners
  see every difference." *New (decided 2026-12-17): a new person who finds a wrong number would
  otherwise count it, where the missing purchase is the answer: the count holds (STOCK-10), and the
  bill typed after it would add the same goods again. Red stays for a row that ends or cancels
  something. Its words were decided on 2026-12-21: a count puts only the number right, where a
  purchase put right puts the shop's account and the cost right too. Goods given back are named
  since 2026-12-31 (STOCK-66).*
- **STOCK-10** A count holds. Goods that came before it are already in it, so a purchase typed
  later for them never moves the number. *New: 2 litres are there, 10 come on the 12th, 12 are
  counted on the 15th, and the bill for the 10 is typed on the 16th. Adding them would say 22.*
- **STOCK-11** When a product was counted on its bill's day or after it, only a person can say
  whether these goods came before that count: a paper prints its own date, not the day its goods
  came. So a question stands right under the product's row as soon as its quantity is typed:
  "Counted on 21 Dec, 10:00 AM: 20 litres. Did these 16 come before that?" Its two answers say the
  shelf as it will be now, with all that moved since that count: "Yes, before it", and the shelf
  stays 20 litres; or "No, after it", and the shelf will say 36 litres. It asks what came first,
  and never how many were there, because some may have been used by then: 16 came, 7 were used and
  13 were counted, and that is a yes too. It says the time of the count, because goods may come on
  its own day. A product is asked about once, with its rows together, under the last of them, and
  about its last count alone, because that one holds all before it (STOCK-10). A bill dated after
  that count asks nothing. An answer is about the shelf, not about the date, so it holds when the
  date is typed again: goods that were counted stay counted, also when their bill turns out to be
  dated after that count, and then they stand on that count's day. What a person said is never
  dropped in silence: the question stays with it, or opens again (STOCK-37). *New. Decided
  2026-12-23. It took the place of before, between and after the counts of one day, and of three
  notices about a count of a later one. Its words were chosen on 2026-12-30: "Were these 16 there
  then?" had no true answer once some were used, and an honest no made the shelf 29 where 13 were.*
- **STOCK-12** A count is of now, and is never dated back. It keeps the number counted, what the
  system said, the reason, who and when. It is saved once, however many times it is sent. When the
  product's number moved while the card was open, nothing is saved yet: the box comes back empty
  beside the new number, to be counted again, with the reason as it was typed. *New.*
- **STOCK-56** The page Count history, from the Stock list's three dots, lists every count that
  differed, the newest first, 45 to a page: the product, what was counted and what the system said
  then, the reason, who and when, and how it differs from the movements before it as they are now,
  with what that is worth at the cost of its moment. A bill typed since, for a day before the count,
  may have filled the gap: then the row also says what the system says now. A count that matched
  when it was typed is not listed, even when a bill typed since shows that some went missing then:
  the product's own page says so (STOCK-13). So the owners see what went missing, until the bell
  tells them. *New: nothing marks what the workshop used itself, so a count is the only place it
  shows, like 5 cans of brake cleaner nobody put on a job card. Its name says history, because a row
  called Counts reads as the place to count.*

## Low stock

Built with the products.

- **STOCK-14** A product is low at a quarter or less of what is usually kept. One counted in pieces
  is low at its last one too, when more than one is usually kept. So of 4 filters it warns at 1, and
  a product of which 1 is kept warns at 0. Low stock is a chip of the Stock list, with its count. It
  lists the low products with the emptiest first, each with how many are left and how many are
  usually kept, which says how many to buy, and None left at 0. A product below zero is never in it
  (STOCK-8). *v1, changed: v1 warned below a quarter, so of 2, 3 or 4 it warned only at 0; and its
  Low Stock was a page of its own, reached from a menu.*

## The Stock list

Built with the products. The chip Cost went up comes with the selling price.

- **STOCK-53** The Stock list, for every role, shows the products by category, then by name, one
  card for each category, two columns of them on a laptop. Each product has its number, its unit and
  how many are usually kept, and its row is filled from the left by how full the shelf is, up to one
  line before the figures. Low, None left, Below zero and Cost went up are words on it, never only a
  colour. Its chips are All, Low stock, and two that are there only while a product is in them:
  Below zero, and for a role that sees prices Cost went up (STOCK-52). A chip with something
  waiting, any of them but All, has its count in a soft amber bubble, as an unread count has; at 0
  it is plain. In Cost went up, the biggest rise first, each product is a card of its own, and under
  its row stand what one was bought at before and now, how much more that is, and what it is still
  sold at: "You paid 1,120 per litre. Now 1,200, 7% more. You still sell it at 1,450 per litre." The
  percent is worked out from the two figures as they are shown. Its search looks in the whole list
  for a product's name or its category, as the person types, and shows only what has every typed
  word, with All lit and the chips still counting every product. It reads only letters and digits,
  so 5W30 finds 5W-30, and a typed word with neither counts for nothing. 100 products to a page. A
  tap opens the product's page. Its three dots hold New product, Change a category, Turned-off
  products and Count history. *v1: `inventory_list.html`, its order, its fill and its search. v1,
  changed: v1's search, while typing, saw only the page that was open, and Enter brought whole
  categories; low was told by a colour alone; and the number stood in a box that looked as if it
  could be typed into.*

## The stock shops, and a shop's page

Built with the purchases, then the paid marks and STOCK-16 with the statement.

- **STOCK-15** The Stock shops list is the Spare shops list's twin (SHOP-4 to SHOP-17), with its own
  total. Each card counts the shop's products in place of its items. A button at its head leads to
  the Stock list. *v1: `shop_list.html`.*
- **STOCK-16** When a shop of the same name, whatever the capitals, is on the Spare shops list, each
  of the two shops' pages says so in one line under its figures, only to read: "Also in Spare shops:
  5,000 to pay. Together 7,000." A tap opens the other page. An advance there, or nothing to pay,
  reads as everywhere (SHOP-41), and parts there with no price yet are said too, because they are
  owed as well (SHOP-18): "2 parts not priced." Together takes an advance at one off what is to pay
  at the other, and says the word again when it is another one: "Advance 500. Together: 1,500 to
  pay." With nothing at one of the two it is left out, because it would only say the other's figure
  again. A turned-off shop is named too, because it may hold an advance (SHOP-10), and Cash purchase
  never is, because it is no shop. Nothing is joined: the two accounts add up to the shop's own book
  whichever one a payment goes to (SHOP-2). Only the name ties them, so two shops that merely share
  one get two names, like Modern Auto Oils (SHOP-7). A payment typed on either page says what is
  left on the two together (SHOP-89), and a like payment on the other list is named (SHOP-90).
  *New.*
- **STOCK-17** A stock shop's page is a spare shop's page (SHOP-44 to SHOP-48). Its figures are
  Products, the different products ever bought there, Total purchased, Total paid and To pay. Under
  Record a payment stands its purchase history: the purchases of the period by their bill's date,
  the newest first, 45 to a page, with Statement and New purchase at its head. Each is one row that
  opens. Closed, it shows its date, the number on its bill, how many products, its paid mark and its
  total. Open, it shows its lines, each with its quantity and its amount, as the paper has them, and
  with no price for one, because New purchase and the product's page say that with GST (STOCK-23);
  then what the bill has under them, its GST, its other charge, its discount and its round-off, who
  typed it, and Change. After a save the page comes back at that purchase, open and lit (SHOP-38);
  only when its notice says more than that it is saved, like what a count did to a number (STOCK-48)
  or what to check in Spare shops (STOCK-24), does it open at its top, where the notice stands. A
  new one dated outside the page's period, like December's bill typed in January, shows for all
  time. A purchase has an address of its own too, which opens its shop's page there, in a period
  that holds it (STOCK-13). *v1: its Restock Bills panel, one row each, the lines one tap below. v1,
  changed: v1 hid the bills behind a button and showed the shop's catalogue on the page.*
- **STOCK-62** Payments and discounts cover a stock shop's purchases as they cover a spare shop's
  parts, the oldest first (SHOP-63 to SHOP-65): by their bill's date, then by when they were typed,
  so a bill typed late stands in its own place. Each purchase is Paid, Part paid with what is left,
  or Not paid, by what is owed for it, never by what its paper says (STOCK-24), and Free when its
  total is 0, as when a credit took all of its bill. The line under Record a payment says so:
  "Payments cover the oldest purchases first." *v1: the marks of its restock bills, in the same
  order. New: Free.*
- **STOCK-18** The products a shop sells fill themselves from its purchases, so nobody keeps a list.
  Which shops sell a product shows in the product's own rows (STOCK-13). *v1, changed: a hand-made
  catalogue for each shop, with add, turn off, turn on and remove.*

## A purchase

Built with the purchases.

- **STOCK-19** A purchase is one bill of a stock shop, with the goods that came on it: its shop, the
  date and the number the bill prints, its lines, each a product, a quantity and an amount, and the
  bill's total. *v1: `SupplierRestockBill`.*
- **STOCK-20** A purchase is typed from the shop's bill, and only from it: every line has its
  quantity and its amount, and 0 is free goods. Goods whose bill has not come are not typed, and the
  number says less than the shelf until then (STOCK-8), which sends someone to get the bill. So the
  shelf and what is to pay always move together, as on the shop's own paper. A bill whose goods come
  on two days is typed when the last of them have come, for the same reason. *v1: its page asked for
  the price with the quantity. Decided 2026-12-17: with no paper nobody knows what came, so the
  quantities alone would mean counting the delivery by hand; and a number that is too low is seen by
  the next mechanic, where one that is too high is seen by nobody. Goods typed before their bill:
  Left out for now.*
- **STOCK-22** New purchase is one page. It lists the products bought from this shop in the last 12
  months, the most often bought first, then the last bought, then by name, and at most 100. A
  turned-off product is not among them (STOCK-5). Each has a row with two empty boxes, Total
  quantity and Total before GST, whose heads say what to copy: "2 cans of 5 litres is 10", and
  "Taxable value or Amount", the paper's own words. A line over the rows says why these products
  stand there, and that an empty row is not saved. At a shop where nothing was bought in those 12
  months it says so, and to find each product of the bill, and no bare table stands there before the
  first row. A row with only one of its two figures asks for the other: its empty box is marked and
  the words stand under the row, once the person has left it, never while they type in it, and again
  when the page is sent. A figure that cannot be read says so in the same place, and so does a
  product that was turned off meanwhile (STOCK-5). Words worked out from other figures than the row
  holds now go out of sight until the next answer, as a price does (STOCK-23). Any other product is
  found by its name or its category, as on the Stock list (STOCK-53). The search shows the first 8,
  and says when more match: "More match. Type more of the name." A product that is found has the
  keyboard in its row: the one it has, while that is empty; one more, right under it, once that is
  typed, because a bill may list one oil in two can sizes; or a new one at the end. With nothing
  typed nothing is saved, and under the rows stands "Type at least one product." On a phone the rows
  swipe sideways (docs/DESIGN.md), and the box in use comes into view whole: a quantity with its
  product's name, and an amount with the price it makes. *v1, changed: v1 ticked the products on one
  page and typed them on the next, and saved an empty bill. The heads, the line over the rows and
  the words under one were decided from 21 to 24 December 2026, on 24 real bills: each prints its
  taxable value, and only 8 print an amount with GST. So Total Amount, which some papers print with
  the GST in it, is no head here.*
- **STOCK-23** The amount is the line's, as the bill prints it before GST, never the price of one.
  Beside it stands the price for one that it makes, with GST: what one of the goods costs on this
  bill, its line's cost (STOCK-44) over its quantity, like "1,060 per litre". So a product has one
  price here and on its own page (STOCK-13), whatever its bill prints. Under it stands "last bill
  was 1,007.81", what one cost on the last bill that had this product, from any shop, its lines
  there together, and only where the two differ by 2% or more. A purchase that is being changed is
  never its own last bill. From 30% away the price turns amber and asks, "105 per litre?", because
  the price of one may have been typed as the amount, or cans as litres. It stops no save, so a true
  offer is saved as it is. Free goods, with 0 as their amount, are no price: they say "Free goods",
  and a last bill of them is passed over. So do the goods of a bill that a credit paid whole,
  because they cost nothing. Where no bill had a product kept in litres before, there is nothing to
  compare with, so the line asks once more with the number typed: "2 litres, not 2 cans?" Until the
  total is typed, the price counts with the usual GST, at a shop's first bill too, unless none of
  this shop's last 5 bills had any under its products; on a change, the GST this purchase had itself
  comes first (STOCK-59). Then it follows the total, its round-off too, and what the boxes under it
  hold; and while the total still leaves something to explain (STOCK-24), it counts as before it,
  but with no GST at a first bill whose total is no higher than what is typed. A row that is empty
  and not in use says no last price, so the column holds only what is being checked. The server
  works all of it out, because a script never works out money (ADR-0016), and a price worked out
  from other figures than its row, the total or the boxes under it hold now goes out of sight until
  the next answer; an error is none. *v1: its price for one, beside the line's. The last price and
  the mark are new. Decided 2026-12-22 to 24: the price was the bill's own, before GST, so one oil
  said 699.15 here and 825 on its own page. Amber stood at half the last price and at double; on the
  second bills of the real papers it then saw 21 of 37 slips in a quantity, and from 30% it sees 34,
  with no false mark on the 24. The price of it: at a shop's first bill with no GST the price is too
  high until the total is typed, and so it is on a bill of 5%.*
- **STOCK-63** With a quantity typed and its amount still empty, the row offers the amount before GST
  that this shop's own last bill of the product makes for that quantity, rounded half up to the paisa:
  a button, "Fill 20,603.39", with what one cost on that bill under it. Pressed when the paper says
  the same, it puts the figure in the box, ready to be typed over, with the keyboard there. A product
  this shop has not brought gets no offer, a last bill of free goods is passed over, and half a piece
  is offered nothing. Nothing is ever filled by itself, and the bill's total is never offered: it is
  typed from the paper, so it finds an amount that was filled in without reading. It comes with the
  page's script alone; with none, each amount is typed. *New (decided 2026-12-28). On the 24 real
  bills it was offered 15 times: 11 were the paper's own figure, one was a paisa away, and 3 had
  another price, which the total found each time.*
- **STOCK-24** Total to pay on this bill, one box under the lines, is always typed. It is the
  bill's own total on the paper in the person's hand, above any old balance: it says what is to
  pay, and it finds a line typed wrong. Over it stands what the lines come to, by products and not
  by rows: "1 product, before GST 10,900". A line of help says what it is: "With GST and transport,
  after any amount taken off. Without the old balance." The page works out from it how the bill
  adds up (STOCK-59), and says in green that it does: "Matches the bill." When a rupee or more is
  left, it says both figures in amber, and never asks why, because what else a bill prints is
  usual: "The products with GST are 11,800. This total is 1,180 less." Then what else it may print
  opens under that line. Its first line is what to do before anything is typed there, because a
  product that was left out looks just like a charge: "First check the amounts and the total: is a
  product missing, or a figure typed wrong?" Under it stand:
  - two boxes, Transport or another charge, and Discount, each typed as the bill prints it, a
    discount also with the minus that many papers put before it. A credit note's amount goes in
    Discount, and so does what the bill takes off for goods given back (STOCK-66). Parts for a car
    are no charge, and a line under the boxes says so;
  - the GST on these products, which holds what the page worked out (STOCK-59);
  - for a total that says more, a tick, "Parts for a car, on the same bill". They are typed in
    Spare shops with their GST (SHOP-22), so only the rest of the total is owed here, and the tick
    says how much they are: "Not owed here. They belong in Spare shops: 2,360." It counts for that
    amount alone. When the total does not need one of the two boxes, emptying that box is the way
    out, so no tick is offered until a save came back.

  Last, for a total that says less, comes "A payment is typed in Record a payment, not here." This
  line and the first one are there only while the page cannot say what is left: not once the bill
  adds up, nor when it names a box that the total does not need, or money of the account (STOCK-65).
  A usual bill shows none of it. Once open the boxes stay while one of them holds something, and
  none loses what is being typed in it: only the words round it change. From a total that says less,
  Enter goes on at the discount. Nothing is saved while something is left to explain (STOCK-37), or
  while one of the boxes holds no number. A discount above the products with their GST and the
  charge is refused as a slip, because what is owed here never goes below nothing. A figure that is
  in the amounts already, like the scheme some shops print, is found by the total too: "This total
  matches without the discount. Empty its box, or type the total after the discount."

  The bill's own total is kept beside what is owed, so a purchase with parts for a car says both,
  and can be compared with the paper at any time: its change opens on what the paper says, 14,160,
  and not on the 11,800 owed. The green line says where the rest goes: "Parts for a car: 2,360,
  which belong in Spare shops." A part is often typed there on the day it is ordered, and would be
  typed twice, so no words here say to type it, and the notice after the save says to look: "Parts
  for a car on this bill: 2,360. See that they stand in Spare shops once, with their price." A
  change of that amount says what it was and what it is, and the question of a delete names it too,
  each with "Check them in Spare shops." What is left is counted from whole rupees when the total is
  one, as shops round: products of 7,627.10 with a GST of 1,372.88 and a total of 8,500 are 500
  less, not 499.98. *New. v1 had no place for a tax at the bottom: lines of 10,000 with a tax of
  1,800 under them were owed as 10,000 until the collector came. A discount on the bill is not the
  one of Record a payment (SHOP-58): that is money with a day of its own, which Office may not date
  far back, nor delete a week later (CHANGE-15, SHOP-61), while a bill is typed late and put right
  at any time. Decided 2026-12-28: before, a card asked why the bill says more or less, and its
  answer took all that was left as one figure after the GST, so freight of 250 was kept as 295, and
  one bill could not have a charge and a discount (ADR-0049). The boxes are not always open on New
  purchase, because 7 of 24 real bills print a scheme that is in the amounts already. Decided
  2026-12-31: what to check stands first, because under all the boxes it opened below the screen, on
  a laptop and on a phone.*
- **STOCK-59** The page reads the GST by itself, from the figures a person types anyway. It tries
  each way a bill can add up: with no GST under the products, at 18% and at 5%; with GST on its
  charge or not; and with its discount taken off before the GST or after it, as a credit note is.
  The way that makes the total, give or take less than a rupee, is the bill's, and of several, as on
  a bill of a few rupees, the nearest one. So nobody is asked before or after. The page says the
  rate and never the figure, because each shop rounds in its own way: "Matches the bill. GST 18% is
  added." It says no round-off either. The GST is twice half of the rate, each half rounded half up,
  as CGST and SGST are printed; a shop that rounds it line by line may be some paise away, and the
  round-off takes them.

  When no way makes the total, the page counts with 18% if one of this shop's last 5 bills had GST
  under its products, or if this purchase had it before a change; at a shop's first bill if the
  total is above what is typed; whenever the discount is above the products and the charge, because
  a bill never comes to less than nothing; and else with none. Of the ways at that rate the one
  nearest to the total counts. So beside a bill's own discount from before the GST, the tick on
  parts for a car says a little less than they cost, until the paper's GST is typed. The GST box
  then holds that figure, and says where it comes from: "Worked out at 18%. If the bill says
  another GST, type it: CGST and SGST together, or IGST, not on parts for a car." What a person
  types there counts as it is until they change it, also when an amount or the total is typed
  again, because it is the paper's, and the page says it by its figure: "GST is added: 2,800."
  Emptied, the box says that the bill adds none. One above the products and the charge themselves
  is refused as a slip.

  When a bill adds no GST where one is likely, at a shop's first bill or when one of its last 5 had
  it, the page says so in amber, because the total before GST may have been typed: "No GST is
  added. The last bill had it. Type each amount before GST, and the total with GST. If the bill has
  no GST, or only amounts with GST, save it as it is." When it was not the last one, it says "An
  earlier bill had it." On a change the purchase's own GST from before counts first: "This bill had
  it before." It is a mark, never a question. The other way round, a GST that the total says at a
  shop whose last 5 bills had none leaves the boxes open under the green line: a transport may be
  5% or 18% of the amounts by chance, like 100 on 2,000, and typed in its own box it is one. A
  chance that is not found keeps the GST that the page read, with what is owed and what the goods
  cost right, until it is put right on the purchase's change (STOCK-28). The last bills are the
  newest by their date. One of free goods alone says nothing about GST, but one that a credit paid
  whole does. *New. Tried on 24 real bills of five shops: 21 say all by themselves, and the other 3
  once their credit is typed, each with the paper's GST to 2 paise. Before, it read 18% alone, and
  looked at the last bill alone, so after one slip that was saved the mark was gone (decided
  2026-12-23 and 28). The price of the 5: a shop that truly stops adding GST shows the mark on its
  next 5 bills.*
- **STOCK-65** Money that is in the shop's account already is no part of a bill: an old balance, a
  payment or an advance. A line under the two boxes says so. When a bill's total has the very figure
  of To pay before this bill in it (STOCK-60), and the bill adds up without it, the page names it:
  "4,000 more than the products with GST. That is the old balance. Type this bill's total alone:
  11,800." Of an advance: "4,000 less than the products with GST. That is the advance you paid. Type
  the total before it is taken off: 11,800." When it paid the bill whole, a total of 0 says nothing
  of what the bill was, so no figure is said. It is the total itself that is typed again, so the
  boxes stay shut until a save came back, and that page starts at the total: typed as a charge, the
  old balance would be owed twice. The page goes on saying so while a box holds that figure too,
  though the bill then adds up, also with parts for a car ticked, or a green line would call it
  right. There it stops no save, because a true charge may be the same sum, and one without which
  the bill does not add up is never named. Beside the right total it says to empty that box. At a
  shop whose last bills had no GST, an old balance that is 5% or 18% of the amounts is named too,
  and not called a GST, unless a person typed it as one. On a change it is all the same, with what
  was to pay before that purchase. *New (decided 2026-12-28). Many shops print the old balance under
  the bill's own total, 7 of the 24 real bills among them. Typed as another charge it would be owed
  twice, and an advance typed as a discount would be taken off twice.*
- **STOCK-25** The GST, the other charge and the discount of a bill are kept as three figures of
  their own. They may stand together, also beside parts for a car, and what is owed for a purchase
  is never more than its bill's total: PostgreSQL holds that. Each line's cost takes its share of
  what is owed by its amount (STOCK-44), rounded half up to the paisa; the paise left over go to the
  largest line, and a free line takes none. None of them is saved while no line has an amount above
  zero, so a bill of free goods alone has a total of 0. *New. The GST stands apart because with GST
  a registered workshop claims the tax back, so only that figure leaves the cost then. Before
  2026-12-31 a purchase had a charge or a discount, never both, and neither beside parts for a car
  (ADR-0049).*
- **STOCK-49** What is left under one rupee is the bill's round-off, because shops round a bill to
  the whole rupee. It asks nothing, and it is never a discount. What is owed for a purchase is its
  total, so it is right to the paisa. The round-off is worked out from it each time it is read,
  never stored, because it may be below zero (ADR-0029). On its shop's page and on the statement it
  shows with a minus when it takes off, as the bill prints it. *New. Every one of the 24 real bills
  had a whole total, 10 of them rounded. Without this, lines of 10,000.03 paid with 10,000 would
  leave 0.03 to pay for ever.*
- **STOCK-60** Under the total, New purchase says what was to pay to this shop before the bill: "To
  pay before this bill: 22,150." Many shops print the old balance on each bill, so the two are
  compared at one look, and a bill or a payment nobody typed is found that day. It is what was to
  pay at the end of the bill's day, so it follows the bill's date: with none typed yet it is the
  shop's own To pay (SHOP-42), and for a bill typed late the figure of its own day. It reads Advance
  and Nothing to pay as everywhere (SHOP-41). It asks nothing, and nothing is kept. *New. On made-up
  shops with 4 of 10 bills typed late, what is to pay today agreed with the paper at 55% of the
  bills, and this figure at 93%; the rest had a payment or another bill on that same day.*
- **STOCK-26** Two boxes hold the bill's number and its date, as it prints them, over one hint:
  "Both are printed on the bill. If it has no number, leave that box empty." The date is needed. An
  empty one says what to do with a bill that has none: "Type the bill's date. No date on it? Type
  the day the goods came." A date more than 90 days back is said under the boxes, because a year is
  typed wrong each January: "This date is 11 months back. Check the year." That stops no save, and
  on a change it speaks only of a date that is new. The card round the two boxes names the shop,
  "Bill from Malabar Lubes", to be checked against the top of the paper before a line is typed. *New
  (decided 2026-12-15): the two keep a bill from being typed twice (STOCK-36), they stand on the
  statement, and GST will need them. The date is needed since 2026-12-23: each of 24 real bills had
  one, and a bill typed late with no date put its goods after a count that had them already.*
- **STOCK-27** The bill's date is the one day of a purchase. The purchase stands at that date on
  its shop's page (STOCK-17), in what the payments cover (STOCK-62), on the statement (STOCK-31)
  and in the year of its number (STOCK-36), and its goods stand on the shelf from the start of that
  day, unless a count since then says otherwise (STOCK-11). Any day back, never in the future, nor
  before the year 2000 (CHANGE-14). It is not a money day, because no cash moves (SHOP-27), so
  Office may type an old one. The box itself names no last day, so a page that was left open past
  midnight takes the new day's bill; the server refuses a day in the future. Back to the page never
  fills in the day of the paper before, as a browser does by itself. *v1: any day back. New: one
  day where there were two. A box called Came on held the day the goods came, today at first. One
  shop's goods came a day after their bill all 7 times, so that box was untrue unless someone
  changed it (ADR-0048).*
- **STOCK-28** A purchase is changed on the same kind of page. A change of an amount, a quantity,
  the total, a figure under the lines, the bill's date or an answer about a count (STOCK-64) asks
  why, once, and is kept in the change history with every figure that moved, before and after. Of
  an answer about a count, that is the day of the count that has the goods in it. The bill's number
  is no money: it changes with no reason, and keeps nothing. All that a bill may have under its
  lines stands open in its boxes here, the empty ones too, so a figure that the page read wrongly
  is put right as well (STOCK-24, STOCK-59). What was put back as it was is no change. Those
  figures stay as they were kept until one of them, an amount or the total changes, and then the
  page reads the bill again (STOCK-59). A delete asks why, says what will then be to pay, lists
  what the shelf will then say of each product, and is kept whole (SHOP-31). Whoever may change a
  purchase may do it at any time, because it is checked against the shop's paper days later
  (CHANGE-19). The change history names it by its shop, its bill's number or its date, and its
  total. Its shop never changes: it is deleted and typed again (SHOP-29). Goods given back to the
  shop are put right here only when no bill takes them off (STOCK-66). *v1: a changed total or day
  was kept, and the owners told. v1, changed: the reason, and a changed quantity, are new, and v1
  let Office change a bill only within 24 hours of typing it.*
- **STOCK-57** On a change, a line is taken off by emptying its quantity, and another product gets a
  new row, so a wrong product is put right with the two. The last line is never taken off: the
  purchase is deleted instead. *v1: 0 took a line off. v1, changed: v1 could leave a bill with no
  line, and an unreadable number took a line off in silence.*
- **STOCK-48** A purchase changed or deleted after its product was counted moves no number, because
  the count holds (STOCK-10). That is right for a quantity typed wrong, and wrong for goods that
  came, or went back to the shop, after the count. So the notice after such a change says it for
  each product, and what to do then: "5W-30 Castrol Edge stays at 20 litres, because the count of 21
  Dec had these goods in it. If goods went back to the shop after that, count it again.", and of
  more goods: "If some came after that, count it again." The notice after a new purchase says it of
  goods that were counted already, with "stays at 20 litres, as it was counted." while nothing moved
  the shelf since. Where an answer put goods after a count, or back into one, the notice says the
  number they made: "5W-30 Castrol Edge is 36 litres now." The question of a delete says which
  numbers stay, in its list. *New. Decided 2026-12-23: said after the save, where the page stopped
  before it.*
- **STOCK-66** Goods given back to a shop go one way, so nobody takes them off twice. When a bill
  takes them off, what it takes off is typed in Discount on that bill, the product is counted, and
  the purchase it came with is not changed too. Only when no later bill takes them off is that
  purchase changed: fewer goods, and less in its total. When it was changed already, and then a
  bill takes them off too, it is put back as its own bill says. The line under the two boxes says
  the first (STOCK-24), the page of a change says the second over its boxes, and the count's card
  names goods given back (STOCK-58). As every amount in Discount, it makes that bill's goods
  cheaper (STOCK-33), so they look a little cheaper than they were; the count's loss evens it out
  in the profit. *New (decided 2026-12-28). Before, the question of the bill sent a person to the
  older purchase, while its discount took the same amount: who did both took it off twice, and less
  was to pay than the shop's own book said.*
- **STOCK-64** On a change the goods keep their side of the last count: those that were in it stay
  in it, and those that came after it stay after it. Where a person answered the question of
  STOCK-11, it stands under the row again with that answer, calm, so a wrong one is put right
  there; that moves goods, so it asks why, as another quantity does (STOCK-28). A purchase that was
  typed before the last count had its goods on the shelf then: nobody was asked, so nothing stands
  there, and an old purchase opens with no question under any row. Only when that count found half
  of its goods or more missing does it stand there too, calm, because they may have been typed
  before they came. When a new date says the other side, the question stands open: a bill of the
  19th whose goods were in the count of the 21st is put right to the 22nd. Yes keeps the goods
  where they stand, before that count, though the bill's date is later now; No puts them at the
  start of the new day, and once that is saved no count asks about them any more. A new date takes
  the goods along on their side, but never over an older count, which nobody was asked about: there
  they stay where they stand. Another quantity of a product that was there asks nothing, and the
  notice after the save says that the number stays (STOCK-48). *New (decided 2026-12-28): a date
  put right added 16 litres that were in the count already. Tried on a model: with true answers the
  shelf was right at all of 60,000 made-up products, and where goods simply followed a new date it
  was wrong at 872 (ADR-0048).*
- **STOCK-29** A purchase is saved once, however many times it is sent, and two people at one
  purchase never undo each other (SHOP-33, SHOP-82). An old page that is sent again with something
  else, or with another answer, saves nothing, and says so. A change of an amount, a quantity, the
  total, a figure under the lines, the date or an answer about a count, sent after someone else
  changed one of them, is refused whole: the page opens again with the purchase as it is now, and
  with the reason as it was typed. The bill's number is saved all the same, because it undoes
  nothing, also when someone else took a line off meanwhile. *New.*
- **STOCK-55** On New purchase, Enter goes to the next box and never saves, also from an answer, and
  leaving the page with something typed asks first, on the card a job card has (JOB-47). Enter in
  its search goes to the first product found, and Enter there gives that product's row the keyboard
  (STOCK-22). Fill, once pressed, gives it to the amount it filled (STOCK-63). The card that counts
  a product has one box, so there Enter sends it, and a count that differs still asks why (STOCK-9).
  *v1: its Opening Stock did both. Its New Bill did neither.*

## A purchase that may be here already

Built with the purchases.

- **STOCK-36** A bill that is here already is said under its two boxes as soon as its number is
  typed, before the rest is typed for nothing: "Bill B-2312 is here already." At the same shop it is
  one with the same number in one financial year, because many shops start their numbers again each
  April; or one with the same date and the same total, because a number may be typed wrong, like
  4521 for 4512. Two numbers are the same when their letters and digits are, whatever the signs
  between them, so INV/6530 and inv 6530 are one. While the date is empty, the number is looked for
  in this financial year. The older bill is shown with its date, its total, its goods, who typed it
  and when, and there are two ways on. Open that one opens it on its shop's page: there the person
  stops, or changes it, when the shop changed the bill (STOCK-28). The tick "It is another bill"
  lets this one be saved, and counts for that older bill alone. Two papers are compared, so a total
  here is the one on the bill, whatever is owed for the purchase (STOCK-24); only a purchase put
  right for goods that no bill took off (STOCK-66) has another total than its paper, so its number
  alone finds it. Of several older ones that fit, one with the same number is shown first, of those
  the one with the same date or total, then the newest. A change asks the same way, but only about
  what it brings in: a number it had not in that year, or a date and a total it had not together.
  There both are saved already, so the words say to delete one of the two. *New (decided
  2026-12-15). A shop added a product to a bill and printed its number again: saved as another bill,
  its first products would be owed twice. Made simpler on 2026-12-23 and 28: with a date on every
  purchase the same total needs the same day, where it was looked for within 60 days and a shop that
  brings the same refill each week was asked about; and three answers became two.*
- **STOCK-37** What a purchase has to ask is asked at its own place while it is typed, never on a
  card that hides the figures: a bill that is here already under its two boxes (STOCK-36), a count
  under its product's row (STOCK-11), and what the total leaves to explain under that total
  (STOCK-24). What is wrong with a box is said beside it once the person has left it, and what is
  missing only when the page is sent, because nobody is told off while they type. A question stands
  in soft amber, and turns calm once it is answered. It pushes what stands under it down, so in its
  first half second it takes no press: that one was on its way to something else, and would answer
  in silence. An answer goes with what it was about: that older bill, that count and how many goods
  were asked about, or the amount that was ticked as parts for a car. When one of these is another
  by now, the question stands open again with nothing picked. While its quantity, the date or the
  total is typed again the question is away, and it comes back with its answer. What the page says
  of the total goes out of sight while it was worked out from other figures than the boxes hold
  now, or while a box under it cannot be read, and an ask that failed goes again by itself. Save,
  with something still open, saves nothing: the page comes back with everything that was typed, at
  the first thing that needs the person, and over the button it says how many are left, "Not saved
  yet. One thing above needs you.", and counts them down as they are done. A row or a box that is
  wrong and what the total leaves because of it are one thing. A usual purchase asks nothing at
  all. *New. Decided 2026-12-23: until then every question stood on one card, over the figures it
  was about.*

## Cash purchase

Built last, after every other go-live module, because its design is looked at again first (the
developer's word, 2026-12-17). Go-live needs it: oil bought in a hurry is daily work. Until it is
built, the Stock shops list does not show it.

- **STOCK-30** Stock paid on the spot at any shop, like oil when the regular shop comes tomorrow, is
  typed at the stock shops' own Cash purchase. It works as the spare shops' one (SHOP-66 to SHOP-71,
  SHOP-87): each workshop has one on each list, and a purchase with amounts there is paid as it is
  saved. Its payment is the purchase's whole total and follows it, and its date is the day it was
  paid, a money day (SHOP-70), because there may be no bill. It saves no discount, because nobody
  gives an account there one: each amount is typed as it was paid. *New.*

## The statement

Built with the paid marks.

- **STOCK-31** A stock shop's statement is the spare shops' one (SHOP-72 to SHOP-75, SHOP-80,
  SHOP-83 to SHOP-88), with its purchases where that one has parts, and their count in its head.
  Each purchase stands on its bill's date: its bill's number in the place of the day a part was
  received, its products with their quantity, unit and amount, or free, the GST on them, the other
  charge, the discount and the round-off that its bill has, and its total in Purchased, to which
  they add up. What a bill takes off for goods given back is its discount, like any other
  (STOCK-66). A row never splits over two pages (SHOP-85), so a purchase of more than 10 lines goes
  on in a second row, which may stand on the next page: in one row, a long first one would leave
  page 1 with the shop's name alone. In the statement's limit a purchase counts as its own lines.
  When the bill has parts for a car too, its own total is another one, and the paper says so,
  because the shop looks for its bill (STOCK-24): "The bill says 14,160.00: 2,360.00 of it is for
  car parts, with any GST on them." It says only what the bill says, never that the rest is typed
  already, because nobody here knows that. A purchase put right for goods that no bill took off says
  nothing of it, because its first total is not kept (STOCK-28). The paper names no car at all.
  Never on it, besides SHOP-80's list: what a product is sold for, what is left on it, how many are
  on the shelf, or a count. *New: v1 had no statement for these shops. Measured on 2026-12-19: the
  heaviest 1,000 lines, each a purchase of one product with all its figures, took 92 pages, 385 MB
  and 12 seconds.*
- **STOCK-61** A shop on both lists gets two statements, one for each account (SHOP-2). So each of
  the two papers says at its foot that the other one is there, once that account has anything bought
  or paid: "Parts for a car have a statement of their own", or "Goods for stock have a statement of
  their own". And the two files never share a name: "Malabar Lubes Statement for stock 1-Dec-2026 to
  15-Dec-2026", and the other for car parts. A shop on one list has the plain paper and the plain
  name (SHOP-74). *New: without it a shop gets two files of one name with two figures to pay, and
  the second looks like the first one put right.*

## What a product costs

Built with the cost.

- **STOCK-32** A product's cost per unit is the average of what was really paid for it, worked out
  again from its movements in their order, so a bill typed late prices the stock used before it.
  *v1: `costing.py`.*
- **STOCK-38** One function works it out. It walks the product's movements from the first, in the
  order they happened (STOCK-46), and keeps two things as it goes: how many are on the shelf, and
  what one costs. It is worked out each time it is read, at full precision, and rounded half up to
  the paisa only where a figure is shown or added up. The same movements always give the same
  answer, whatever order they were typed in. *v1: a full replay by date. v1, changed: v1 rounded the
  cost of one before it multiplied, and half to even.*
- **STOCK-39** Goods that come in join what is there: what is there at its cost per unit, plus what
  the goods cost, over the new number. So 2 litres at 1,000 and 10 for 12,000 make 12 at 1,166.67.
  The goods of one day join as one, so two purchases of one day give one answer. When the shelf was
  empty or below zero, the goods take their own price, because every one now there came with them.
  When what is there has no known cost, all of it takes the first price that comes. Free goods alone
  are no such price: they say nothing of what the rest cost. *v1: `new_average_cost`. v1, changed: two
  purchases of one day had no fixed order, which changed the cost below zero.*
- **STOCK-40** A use costs what one cost at its own moment, times its quantity. A use never changes
  the cost per unit. *v1.*
- **STOCK-42** Not known is never 0. A product that was only counted, with no purchase yet, has no
  cost, and a use from it has none; the reports count such uses apart, so what is missing is found
  and typed. A use with no purchase before it stays so, and a use whose only purchase is deleted is
  not known again. 0 is a real cost: goods that came free on an empty shelf. So what a count finds of
  them is worth 0, and of a product with no cost known it says no rupees at all. *v1:
  `UnknownCostIsNotZeroTests`. v1, changed: v1 kept "not known" as 0 on the product, so it could not
  tell free goods from it, and a used part kept the cost of a deleted bill.*
- **STOCK-43** A count never changes the cost per unit. What it found less than the movements said
  is a loss, at the cost per unit of that moment. What it found more is worth as much for each one,
  and its row in the product's history says how many more, because a purchase may be missing. Opening
  stock, the first count of all, carries a cost per unit of its own, which an owner can put right
  until the go-live lock (Go-live tools). *New. What the workshop used itself shows as a loss at the
  next count.*
- **STOCK-44** What goods cost is their line's share, by its amount, of what is owed for the
  purchase: so with the bill's GST and its other charge, less its discount, and with its round-off
  (STOCK-25, STOCK-33, STOCK-49). So the costs of a purchase add up to its total, and no cost is
  above it. `suppliers` works them out and hands each to its stock movement, in the same save.
  *New.*
- **STOCK-33** Every amount that a shop's bill takes off makes that bill's goods cheaper, whatever
  it is for: an offer, a price put right, a credit note, or goods given back (STOCK-24, STOCK-66).
  A discount that the shop gives with a payment never changes a cost (SHOP-58). A cost that moves
  changes only the profit, never a customer's bill (SETTLE-34). *v1, changed: it shared a bill's
  discount into its lines at first, and took that out on 2026-09-29, because the cost then matched
  no paper, the price it suggested fell too, and a discount typed late changed the cost of goods
  used already. No price is worked out from a cost here (STOCK-50); the other two are the price of
  this rule. AS 2 takes a discount on a bill off the cost, as here. Decided 2026-12-28, one rule
  and never two, and it was picked on 2026-12-29: a shop's credit notes turned out to be its offer
  on the oil bought before, taken off a later bill. So the oil of the bill with the credit is the
  cheaper one, and not the oil the offer was earned on. Cost went up (STOCK-52) may then light once
  though the shop's price did not move, and Keep clears it; and with an offer on every second bill
  it may not light though the price went up. Over time the profit is the same (ADR-0049).*
- **STOCK-45** Nothing worked out is stored: not the number, not the cost per unit, not a use's
  cost, not what the shelf is worth. A bill typed late, a line put right, a new day and a delete need
  no code of their own, because the next read walks the movements as they are. *v1, changed: v1 stored
  the number, the average and each use's cost, and its stored cost could be old after a job card's
  change. Measured on 2026-12-17: at 250 movements a month for 5 years, one product's walk took
  under 1 ms, and the whole list's numbers 11 to 16 ms.*

## The selling price

Built with the cost.

- **STOCK-50** A product has a selling price: what a customer usually pays for one of its unit,
  often the MRP. Office and owners type it on the product's card. It is above zero, or empty for a
  thing customers do not pay for, or with no usual price. On a job card it fills the customer price
  (PART-23). 0 is never a usual price: a part given free gets its 0 on the job card, on purpose
  (SETTLE-55). The box has its unit in it, per litre, and its help says only what is true for that
  unit: for a litre, that it is not the price of the whole can, because the MRP on a can is the
  whole can's; for a piece, that it is often the MRP. The product keeps who typed it last, and when,
  and its page says both. There is no markup box. *v1, changed: v1 had a markup, a percent on the
  cost, 40 at first, and the job card worked a price out from it. Most products sell at MRP, where a
  markup does not fit, and a typed price stands when the cost is not known and never falls with a
  lucky offer.*
- **STOCK-51** Beside its number, the product's page shows a role that sees prices three figures,
  each with the product's own unit under it, per litre: Cost, the average of what was paid; the
  selling price; and what is left on each one, in rupees first and then as a whole percent of the
  cost: selling price 1,500, cost 1,000, profit 500, 50%. What is left is worked out from the cost
  as it is shown, so the three always add up. A product sold below its cost says Loss, in red. They
  are only shown, and nothing reads the percent; free goods have none. A quiet line under them says
  who typed the selling price, and when. With no cost known, or no selling price, the page shows
  what there is. *v1: the markup badge, "markup, never margin". v1, changed: shown, never typed, and
  the rupees are new.*
- **STOCK-52** Cost went up marks a product whose last two purchases, both typed after its selling
  price, cost more per unit than the last one typed before it, by more than 2%. With none before it,
  the price to compare with is the opening stock's cost per unit, or else the first purchase after
  it. So it is for every product on the go-live day, and for a new one, whose selling price is typed
  before its first purchase is saved. Before and after go by when a purchase was typed, because that
  is what the person who typed the selling price could not know yet. A purchase put right after the
  selling price was typed still counts as known then, with its new figure. Which one is the last
  goes by the day its goods stand on (STOCK-46). What stands on one day is one purchase: one bill
  with two can sizes is one, and so are two bills, also two whose goods came after one count. But of
  one day, what was typed before the selling price and what was typed after it are two, because the
  person knew only the first. Free goods are no price (STOCK-23). It compares what the goods really
  cost, with their share of the GST (STOCK-44), so a bill whose lines hold the GST and one that adds
  it at the bottom are read the same way. The mark says the figures: "You paid 1,200 per litre on
  the last 2 purchases. It was 1,000 when the selling price 1,500 was typed." With none typed before
  it, the second sentence is "It was 1,000 on the first purchase after the selling price 1,500 was
  typed." Beside it stand two ways on: Change the price, which opens the product's card at its box,
  and Keep 1,500, which types the same price again. A changed price takes the mark away, and so does
  Keep. Keep is about the figures the person saw: when another purchase came meanwhile, nothing is
  saved and the page shows the new ones. One dearer purchase marks nothing, like oil bought in a
  hurry, and a cheaper one never does. *New (decided 2026-12-17): a price worked out from the cost
  followed a rise by itself, and a typed one does not. Its name was Price rose until 2026-12-21:
  price is the word for the selling price here, so it read as the opposite of the case.*

## Who may do what

Built with each page.

- **STOCK-34** Every role sees the Stock list, Low stock and a product's page. Floor sees nothing in
  rupees there, and no shop's name (ROLE-16, ROLE-18). Office and owners add and change a product,
  count, and type a purchase. Prices have permissions of their own, on the stock side. One is for
  what a product costs: its cost per unit, what goods that came in cost, and what a count's
  difference is worth. It is a shop's price in another form, so What Office sees hides the two
  together. Two are for the selling price, one to see it and one to type it, and whoever types it
  sees it. What is left on each one, and Cost went up with its button Keep, say the cost and the
  selling price, so they need both. *v1: `InventoryRBACTests`.*
- **STOCK-35** A purchase's quantities are the stock side's, and its amounts the shop side's, each
  with its own permission (SHOP-76). A purchase is typed whole from its bill (STOCK-20), so its pages
  need both. What Office sees (`docs/MODULES.md`) decides who types one when shop prices are hidden
  from Office, and a Parts Manager is one more list of permissions. *New.*

## Left out for now

- A job card taking stock, and so what each car used, the customer price filled from the selling
  price, and the product search that puts what was used on such a car first: with the products of
  Parts on the job card (PART-21 to PART-26). Until then stock only comes in and is counted. A page of
  what each mechanic used comes early after go-live, because it only reads.
- Opening stock and each shop's opening balance: with Go-live tools. A purchase dated before the
  go-live day is refused then, because its goods are in the opening count and its debt in the
  opening balance. Cost went up then reads the opening stock's cost per unit too (STOCK-52). It is a
  first count of every product at once, each with its cost, so it needs a list of its own, where a
  count is for one product (STOCK-9).
- Counting many products on one page (STOCK-9): later, with no change to the data, if a workshop with
  a big shelf asks.
- Goods typed before their bill (STOCK-20). It is the way of a workshop with a store keeper, who
  receives first and is billed later, and of one whose bills come days later. It comes when such a
  workshop asks, and changes no old record: an amount may then be empty. Its three rules keep their
  numbers:
  - **STOCK-21** New purchase first shows this shop's purchases still not priced, each with Type its
    bill, so the same goods are not typed when they come and again with their bill.
  - **STOCK-41** Goods not priced yet count on the shelf and leave the cost per unit as it was. When
    their amount is typed, every use since they came is costed again, by the same walk.
  - **STOCK-47** A new purchase asks whether its goods were on the shelf already when one of its
    products was counted in the 60 days before its bill's date, and that count found at least as
    many more as the purchase brings. This one comes sooner if the staging trial shows its case, a
    bill dated after a count that had its goods in it. The page has no box for the day the goods
    came any more (STOCK-27), so until then the way out is a count. It needs nothing new in the
    data.
- What was to pay before a bill, for a shop on both lists: New purchase says it for this account
  alone (STOCK-60), where the old balance on the paper holds both. Until then the shop's page says the
  two together (STOCK-16). Later, if such shops turn out to be common.
- A record of its own for goods given back, with its day, its quantity and its money: after go-live,
  with GST, because the tax needs it too. Until then STOCK-66.
- The owners' alert for a count that differs and for a changed purchase: with the bell (Phase 6).
- How much of a product each shop sold, in quantity and rupees, as v1's card showed: later, if
  asked.
- Reading a third rate of GST by itself, besides 18% and 5%, or two rates on one bill: that GST is
  typed in its box (STOCK-59). Later, if a workshop buys such goods often; no old record changes.
- A helper for packs, like 2 x 5 litres; joining two products typed under two names; a list to order
  from a shop; bar codes; use-by dates; stock moved between two places: later, if asked.
- Selling stock with no car: any money from a customer is a bill on a job card.
