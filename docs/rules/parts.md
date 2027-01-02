# Rules: parts on the job card

The rules of Parts on the job card, Suggested price and markup, Parts transport, and Product search on
the job card (`docs/MODULES.md`): the two lists of a car's parts, what each part costs the workshop
and the customer, a part and its shop, and the lists of what to order. Taken from v1 and checked in
v1's code (`JobCardSpareItem` in `workshop/models.py`, `ShopSpareRowForm` and `InventoryDrawForm` in
`workshop/forms.py`, `jobcard.py`, `spare_shop.py`, `dashboard.py` and `autocomplete.py` in
`workshop/views/`, `workshop/pricing.py` with `pricing-core.js`, `workshop/settlement.py`,
`inventory/signals.py`, `jobcard_form.html` and `_pit_card.html`, and their tests). Why one line holds
every kind of part: ADR-0052. The jobs, their amounts and the card's total: `docs/rules/job-card.md`.
The bill: `docs/rules/settle-bill.md` and `docs/rules/printed-bill.md`. A shop's money:
`docs/rules/shops.md`. The shelf: `docs/rules/stock.md`. Words: `docs/GLOSSARY.md`. The code:
`apps/jobs/`, with `apps/suppliers/` for the shop's side and `apps/inventory/` for the shelf's.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number. The rules stand here by subject, so
  their numbers do not run in order.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what changed),
  or **new** (v2 only).
- The parts are built in five pull requests: the markup, which is built; the spare parts, on the
  card and on its bill; a part and its shop; the products; and Parts orders. Each section says which
  builds it. The bill's own lines (ADR-0050) and each job's amount (ADR-0051) came before them.

Two questions say where a part is typed. **Where did it come from?** Bought for this car, it is a
spare part; taken from our own shelf, it is a product. **When is the shop paid?** On the spot, its
shop is Cash purchase; later, it is the shop's own name. Work that is sent out, like a module for
programming, is typed as a spare part. A part the customer brings is in neither list: its job's name
says so, like Front brake pad replacement (customer's own pads).

## The two lists

Built with the spare parts, and the second list with the products.

- **PART-1** A job card has two lists of parts: Spare Parts, bought for this car from a shop, and
  Products, taken from our own shelf. A row never moves from one list to the other, and none is tied
  to a job. *v1. v1, changed: its second list was called Inventory Items.*
- **PART-6** The two lists stand right below the jobs, Spare Parts first, because most cars wait for a
  part, a part is thought of right after its job, and Office looks at that list many times. For Office
  and owners a spare part's row has its name, how many, its shop, its status, the shop price per unit
  with GST, the customer price per unit, and the amount. A product's has its name with its category,
  how many with its unit, the customer price and the amount. Once a part is ordered, its shop's side
  stands there in words, and only the customer price stays a box, so a swipe with a thumb changes
  nothing. Each list keeps one open, empty row at its end (JOB-35), and on a phone the rows swipe
  sideways (`docs/DESIGN.md`). *v1, changed: v1 had the shelf's list first, and columns for the
  transport and the two days, which are behind the status now (PART-20), so the two prices stand side
  by side. Chosen on 2026-12-31: on made-up visits of five cars, the products first saved a thumb some
  way on the day the work was done, and cost it some on each visit to the spare parts.*
- **PART-7** A new row with something typed in it and no name is refused, never dropped, because what
  was typed would be lost in silence. The 1 that stands in how many is not typing. *v1:
  `ShopSpareRowForm.clean`.*
- **PART-9** How many follows a shop part's quantity (SHOP-21), and for a product its unit too, where a
  piece is a whole number (STOCK-4). For a spare part it starts at 1. For a product it starts empty and
  must be typed, because a 1 that stood there already would be saved for 6.5 litres. *v1, for the
  product. v1, changed: a spare part's stood empty, and was read as 1.*
- **PART-10** Each new row has a key of its own, made as the row opens, so a form that is sent twice
  saves nothing twice: a shop is never owed twice, and the shelf gives once. A row that comes again
  under its key with something else in it came from an old page. It is not saved, and a notice names it.
  *New: in v1 a form sent twice saved every new row twice.*
- **PART-8** A spare part that is not ordered leaves the card in two ways. Its name is emptied, as a
  job's words are (JOB-36), or Not needed, take it off is pressed on its status card (PART-20), with
  Put it back in the answer. Both go with the card's save, and the notice says what went: "Front brake
  pads, 7,280, was taken off." A price that goes leaves a step (JOB-78). An ordered part has no box for
  its name: it leaves by PART-14 or PART-19. *v1, changed: v1 refused a cleared name. The second way
  came with the lab (2026-12-31), because hardly anybody would find the first.*

## From a need to the car

Built with the spare parts. The transport and the expected days come with a part and its shop.

- **PART-2** A spare part is Not ordered, On the way or Received. That is read from its two days,
  Ordered and Received, and nobody types it. *v1, changed: v1 kept a state beside the days, and only
  the browser kept the two in step.*
- **PART-3** A part that is not ordered needs only a name, up to 100 characters (SHOP-20), and how
  many, so a mechanic types what the car needs as they find it. The shop, and the price it asked,
  may be typed too, for the call with the customer. No shop is owed yet, and no shop's page shows
  it. *v1, changed: there a price alone made a debt, ordered or not (SHOP-18).*
- **PART-4** A shop and a day in Ordered make it a purchase: from then on the shop is owed, and the
  part is one record with the shop's page (SHOP-18, SHOP-19). Ordered with no shop is refused beside
  the shop. The ordered day is its day in the money (SHOP-28), so Received alone is refused too.
  Where Ordered is still empty, Received today and a day picked in Received go in both, to be seen
  and put right. A part that nobody marked ordered stops the settle (SETTLE-55), so it is never left
  off the bill, nor off the shop's account. When someone else ordered it since the page opened, what
  was typed in its shop's side is not saved, and a notice says so with the shop and the day, so one
  part is never ordered at two shops in silence (JOB-71). *v1, changed: v1 took a day with no shop,
  and a received day with no ordered one.*
- **PART-20** A spare part's status is a chip in the concerns' colours: Not ordered is red, On the
  way amber, or red once it is late, and Received green, with its day. For Office and owners it
  opens a card over the page. The step that is due is its big button: Ordered today, with a plain
  Received today under it for a part that is here already, and then Received today. Under them stand
  the two days, for another day (SHOP-26, SHOP-27). The card also holds what belongs to the step:
  the shop, when none is chosen yet; Paid by, at Cash purchase; the expected days, while the part is
  on the way; and the transport, once it is received. One quiet line is the way back until the save,
  like Not received yet. All of it is saved with the job card. Floor reads the state in words, with
  Received today as a tick beside it while the part is on the way. On a page left open past
  midnight, both steps follow CHANGE-20. *v1: a box for the state, and a panel for its days. v1,
  changed: one card, that starts with the step that is due.*
- **PART-15** A part that is paid on the spot has Cash purchase as its shop (SHOP-66). Choosing it puts
  today in both days, because the part is paid and here, and both may be changed. Paid by says how it
  was paid. The rest is that shop's own rules: the payment is saved with the price, and follows it
  within the edit window and the money days (SHOP-69 to SHOP-71, CHANGE-19, CHANGE-21). *New.*
- **PART-17** Expected in days is how long the shop said it takes: whole days, from 1 to 365, or empty,
  counted from the ordered day. While the part is on the way it reads "13 left", "due today", or "2
  late" in red. It is kept after the part came, because the Ready-date estimate (After) learns from it.
  *v1, changed: v1 deleted it as the part arrived.*
- **PART-16** Transport is what the workshop itself paid to get a part: a bus, a courier, an auto, or
  another cost of that part that its shop is not owed. What a shop puts on its own bill, like a bus of
  120, is no transport. It goes into the shop price of a part on that bill, because the shop is owed
  it. The customer pays both, inside the customer price (PART-33), and sees neither: for a part of
  3,000 with the shop's 120 on its bill and an auto of 200, the shop is owed 3,120, and at 40% the
  price fills with 4,568. Office or an owner types it on the status card, or on the part's own card,
  once the part is received, because it was paid on that day: with no day in Received it is refused. It
  never prints on a bill or on a statement (PRINT-16, SHOP-80). It counts in what is left on the part
  (PART-5), and stays with the part when that goes to Parts in hand. A saved one is changed on the
  part's own card, with why, as a shop price is (SHOP-30). A customer price is often saved before the
  part comes, for the call with the customer, and a saved one stays (PART-35). So while a transport is
  typed for such a part, one line under its box says how to collect it: "The customer price stays
  7,280. To collect this 200 too, make it 7,480." It moves no price, and it is not there once the card
  has ended, because that price cannot change any more. *v1. v1, changed: only its page of parts on no
  car asked for the day; and why is new. What goes where, and the line, were decided on real bills
  (2027-01-02).*

## The prices

The markup and its page are built: PART-32, PART-37, and what PART-33 makes of a price
(`apps/jobs/markup.py`). The rest is built with the spare parts, and for a product with the
products.

- **PART-5** A row's amount is how many times the customer price per unit, rounded half up to the
  paisa (ADR-0044), and nobody types it: a bargain goes into the discount at the settle (SETTLE-19).
  One too large to keep is refused, as at a shop (SHOP-25). Under it stands what is left for the
  workshop, "2,720 left, 40%": the amount, less what the shop asks for the part, or what the product
  cost (STOCK-40), and less the transport. The percent is of that cost alone, without the transport,
  so a price filled at 40% reads 40%. A part sold below its cost says Loss, in red: "Loss 350, 9%".
  One that cost nothing has no percent, and given free it says Free. While the cost is not known,
  the amount stands alone. The server works all of it out as it is typed (ADR-0016), and it shows
  only to a role that sees both sides (PART-37). *v1: its markup badge. The rupees are new. v1,
  changed: there a product's amount could be typed.*
- **PART-32** Each workshop has one number of its own, Spare parts markup: a whole percent from 0 to
  999, put on what a shop asks for a spare part. An owner types it on the page Settings, in the menu
  under Administration (ROLE-36). Every workshop starts with an empty box, which fills nothing, for one
  that sells at MRP. A 0 counts: parts are then sold at their cost. Under the box stands what it does,
  "At 40%, a part bought at 1,000 is priced 1,400.", so nobody takes it for a margin. The line follows
  what is typed, and names its number, so on a slow network an older line never passes for the newer
  one. Then one line of care: "A part with an MRP on its box must not be sold above it. Type the MRP on
  those." A dealer's price is often the MRP less 10%, so there the markup alone goes above it: a part
  with an MRP of 3,000, bought at 2,700, makes 3,780 at 40%. *v1, changed (ADR-0052): v1 had 40 in its
  code, for everybody.*
- **PART-33** When Office or an owner types a shop price in a row, the customer price fills beside it:
  the shop price with the markup, up to the next whole rupee, so 3,000 at 40% fills 4,200. A transport
  that is typed joins it at its cost, shared by how many there are: with 200 for one, 4,400. The server
  works it out, never a script (ADR-0016). It goes on following these figures until a person types a
  customer price, or one is saved. A typed price always wins, and one emptied by hand stays empty on
  that page. *v1's rules, worked out by a script there. It stops when a price is saved, not when the
  row is: a part that Floor typed is saved with no price, and Office's shop price still fills it
  (decided with the lab, 2026-12-31).*
- **PART-34** No save prices a part by itself, and neither does opening a card, so no price reaches a
  bill that nobody looked at. An empty customer price shows in grey what it would be: for a spare part
  whose shop price is saved, its price by the markup, and for a product, its selling price (STOCK-50).
  One button at the card's foot, Fill empty prices, puts all of them in their boxes, to be checked by
  eye and saved. It is there only while a price can be filled. *v1's guard: "the server never prices a
  part". v1, changed: there each empty box filled at a tap into it.*
- **PART-35** A new markup counts from that moment on. A saved customer price never moves by itself, on
  an open card too: not with a new markup, not with a product's new selling price, and not with a shop
  price put right later, which moves only what is left. A part priced 4,200 whose shop price becomes
  3,200 says "1,000 left, 31%". *v1. ADR-0024.*
- **PART-36** With no shop price, or with a free part at 0, nothing fills: a person decides. *v1.*
- **PART-37** A change of the markup asks why and is kept in the change history (CHANGE-18). Typing it
  the first time is no change (CHANGE-7). Emptying it is one, and so is typing it again after that, so
  the history has no hole in it. The box for why shows only while another number is typed than the
  saved one. When someone else changed the markup since the page opened, nothing is saved: the page
  says beside the box what it is now, and keeps what was typed (as JOB-79). Floor never sees it, nor
  any figure made from it. When What Office sees hides the shop prices, the grey figure, the filling
  and what is left go with them, because 4,200 at 40% says 3,000. *New.*

## A part and its shop

Built with a part and its shop.

- **PART-11** The first shop price is typed in the row, also when the part is ordered already. After
  that a part's shop side is changed on the part's own card: Change this part, in the three dots
  after its name, the same card that its shop's page opens from the pencil (SHOP-38, SHOP-81). It
  holds the shop, the shop price per unit with the amount it makes, the two days, Paid by at Cash
  purchase, and the expected days or the transport. Opened from a job card that has not ended, it
  holds the name and how many too, because the bill prints those. Another shop asks why (PART-13),
  and so does a price or a number that moves the amount (SHOP-30). The card saves alone, so nothing
  else that is typed on the job card is lost. It stays open on a settled and on a No charge card,
  because the shop's paper often comes later. The dots also hold Take it off this car and Delete
  this part, while the card has not ended. *New: in v1 each of these was a box in the row.*
- **PART-12** On a car a saved shop price is changed, never emptied, whatever the state of its card. So
  a settled bill always has its prices (SETTLE-55), and a shop's page never has to ask about the card.
  *v1: its shop page read an empty price as no change.*
- **PART-13** On a car a part may get another shop, always with why, because a part typed at the wrong
  shop is often found with the shop's paper, when the car has gone. It stays one record: both shops are
  locked, what is to pay moves at both in one save, the answer says both figures, and one change names
  both shops (CHANGE-22). To Cash purchase or away from it, its payment comes or goes with it, by that
  shop's rules (SHOP-69 to SHOP-71, CHANGE-21). A part in hand is still deleted and added again
  (SHOP-29). *v1: its Edit moved a part to another shop. v1, changed: it kept no trail.*
- **PART-14** Delete this part, while the card has not ended, asks why, as in Parts in hand (SHOP-31):
  the part was given back, is not needed after all, or was typed by mistake. The purchase leaves the
  shop's account, and the row leaves the card, with a step when it had a customer price (JOB-78). When
  a shop does not have the part, another shop is chosen instead (PART-13). Once the card has ended, its
  parts are never deleted. *v1, changed: there the row was emptied, its debt went with it, and nothing
  was kept.*
- **PART-18** Put on a part in hand, under Spare Parts on a saved card, is for Office and owners. It
  lists this branch's parts in hand, those first whose Ordered for has this car's plate, and one tap
  puts one on. The part stays one record, so nothing is copied and nothing moves at its shop. Its
  customer price is empty, and the answer says how to fill it (PART-34). A part is on one car at most,
  and of the card's own branch, and PostgreSQL holds both. *v1: Import from Unassigned. v1, changed: it
  made a new row and deleted the old one, and once lost 3,000 of a shop's account that way. That was
  its reason to keep Floor out, so Floor can get it later, with one permission.*
- **PART-19** Take it off this car, while the card has not ended, sends a part to Parts in hand, with
  this car's name and plate in its Ordered for. Its customer price leaves the card, with a step
  (JOB-78). What is to pay to its shop stays the same. It asks nothing first, because Put on a part in
  hand brings it back. *v1. v1, changed: there a part could leave a settled card too, and its bill then
  said less than was paid.*

## Products

Built with the products.

- **PART-21** A product is picked from the search and never typed by hand, because it has to leave the
  shelf. Words that are no product are refused, naming the row, and never take a saved row off. The
  three dots of a saved row hold Another product and Take it off, and both go with the card's save.
  *v1, changed: v1 dropped a row whose words were no product, in silence.*
- **PART-22** The save takes what was used from the shelf, as one stock movement, Used, at the moment its
  line was added (STOCK-46). Another number moves the shelf by the difference. Another product gives
  back the first one and takes the second. A row that is taken off gives back what was saved, never what
  was typed over it. The shelf stops nobody, below zero too (STOCK-8). A product that was counted since
  that moment keeps the number of its count (STOCK-10), and then the answer says that it stays, as it
  does for a purchase (STOCK-48). *v1, changed: there a product taken off on the page never went back on
  the shelf.*
- **PART-23** When Office or an owner picks a product, its selling price fills the customer price, to be
  seen before the save (STOCK-50). For a row that Floor added it stands there in grey (PART-34). It
  never writes over a typed price. *v1, on a price worked out from the cost.*
- **PART-24** Another product on a row brings its own selling price into the box, or empties it when it
  has none, because the old price was another product's. *v1, changed: v1 kept the old one.*
- **PART-26** The search finds a product by its name or its category, and the likely ones come
  first, so nobody types which cars a product fits. First come those used on this very car before,
  the newest first. Then, of each category, those used most in its last 5 uses on cars like this
  one, and of two that are equal the newer; cars are alike with the same chassis code, or with the
  same brand and model when this one has none. Then the same in the whole workshop, and then the
  rest, A to Z. Every typed word must start a word of the name or the category, in any order, so oil
  finds Engine oil and Oil filter, never Ignition coil; the signs in a word are not read, as on the
  Stock list (STOCK-53). 8 show at most, each with how many are left, and those from this car's own
  past say Used on this car. A saved row never says how many are left, because the shelf has given
  that one already. Only what stayed on a job card counts. *New (decided 2026-12-18). How many are
  left is v1's. The 5 is one number in the code, looked at again in the staging trial.*
- **PART-25** When a count finds fewer than the system says, its card says one line first: "Is a product
  missing on a job card? Close this, and add it there first." *New, as its line for more (STOCK-9).*
- **PART-27** A product or a shop that is turned off is offered nowhere on a job card (STOCK-5, SHOP-14).
  A row that has one stays as it is, and what would move its shelf or its account asks to turn it on
  first (STOCK-5, SHOP-12). *v1.*

## What to order, and what is coming

Built with Parts orders.

- **PART-28** Parts orders is a page for Office and owners, in the menu after Parts in hand (ROLE-36). It
  has v1's three lists as chips, each with its count:
  - Not ordered yet: one card for each car, the one that is here longest first, because the parts of a
    car are asked for in one call;
  - On the way: the oldest order first, with "13 left", "due today" or "2 late" (PART-17), and Received
    today on each row, one tap;
  - Received in the last 5 days, today counted, the newest first.

  A row says the part, how many when it is not 1, its car with its colour and plate, and its shop, and
  never a price. A tap on the part opens its job card there. *v1: three boxes on its Live report. v1,
  changed: a page of its own, because the Live report comes after go-live; and Received today on the
  row.*
- **PART-29** Not ordered yet reads the job cards that have not ended. The other two lists read every part
  on a car, also on a card that is completed, settled or No charge, because the part is owed and must
  come. *v1, changed: there a car's parts left all three lists when the car was completed.*
- **PART-30** The drawer of the live board (BOARD-13) gets Spare Parts and then Products, each with its
  count and at most 25 rows (BOARD-15). A spare part has a green tick when it is Received, an amber clock
  On the way and a red dot when it is Not ordered; a product has a green tick. How many stands beside a
  name, but for 1. It shows no price and no day, and the shop's name only to a role that sees the shops.
  *v1. v1, changed: Spare Parts come first, as on the job card.*

## Who may do what

Built with each part of it.

- **PART-31** Floor types the facts of the work: which parts the car needs and how many, until a part is
  ordered; that a part is received; and which products it takes and how many, until the card ends. It
  takes a row off only while that has no price, and for any other the page says to ask the office. Floor's
  page has no price, no shop, no transport and no total, not even hidden in it (ROLE-13, ROLE-16), and
  nothing that it sends moves one. Office and owners do the rest: the shops, the prices, the days and the
  transport, another product, and a part's own card, also after the card ended; putting a part on a car,
  taking it off and deleting it. Only an owner types the markup. Ordering a part, marking it received and
  moving one on or off a car each ask a permission of their own, and a shop price, a cost and a selling
  price keep theirs (SHOP-77, STOCK-34), so a team that buys and a team that sells can each see their own
  side. *v1, changed: v1 sent every price and shop to Floor's page, hidden.*
- **PART-38** Parts orders only shows: it answers a GET (ROLE-5), and its Received today is a page
  of its own that saves. A part that someone else marked first stays as it is, and the answer says
  so. A part of another workshop or another branch is never found (ROLE-10), and a longer list never
  means more queries (`tests/test_query_counts.py`). *New.*

## Left out for now

- A question on the job card like the one on New purchase (STOCK-11): was this product taken before the
  last count? Oil taken at 5 pm, counted at 6 pm and typed the next morning makes the number too low until
  the next count. If the staging trial shows it; until then the count's card has its line (PART-25).
- A product that is only planned. It leaves the shelf with the save, also when it is picked some days
  before it is taken, for the call with the customer. A count on those days finds more than the system
  says. If the staging trial shows it.
- Not in hand any more, for a part in hand that was used, lost or thrown away with no car: when Parts in
  hand fills with parts that are not there. The shop's account is right all the same.
- One order that comes in two lots, and one part in hand for two cars: two rows say it today. When a
  workshop asks.
- What each mechanic used, v1's Stock History: early after go-live. A product's own page shows each use
  with its car from the first day (STOCK-13).
- A markup in steps by price, or one for each shop, and a box for a part's MRP: when a workshop asks. A
  product never gets a markup, because it has its selling price (STOCK-50).
- The GST in a shop price: typed with it, as it is paid (SHOP-22). What a registered workshop claims back
  comes with GST (Phase 9).
- The cash that a transport took, so the Cashbook never counts it twice, and cash that a shop gives back:
  with the Cashbook.
- The go-live day has one order of work: first the job cards of the cars that are there, then the opening
  count and what each shop is owed. So no part is owed twice, and no product is taken twice: with Go-live
  tools.
- The last price of the same part as a hint: with Estimates (After). The names offered while a part is
  typed are built already, and a spare part's row takes the same box (`docs/rules/names.md`).
- A photo of a part, and warranty claims: After.
- An alert to the owners when a shop price moves after the settle: with the bell (Phase 6).
