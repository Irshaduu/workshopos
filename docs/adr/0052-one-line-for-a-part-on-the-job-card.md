# 0052: One line for a part on the job card

**Status:** Accepted (2027-01-01). It gives its shape to the job card's part row that ADR-0044 and ADR-0046 describe. Three
earlier decisions get one exception each: a shop part's shop may change while the part is on a car (SHOP-29), a part's line has
a branch of its own (ADR-0030), and the spare parts markup does not start from v1's value (ADR-0024).

## Context

- A part reaches a car by one of two ways: bought for this car from a shop, or taken from our own shelf. ADR-0044 says that a
  job card's row points down to the shop part, and ADR-0046 that it points down to the Used movement of the shelf.
- Something comes before both. A mechanic names what the car needs, and Office asks a shop for its price, before anyone
  orders. Nobody is owed yet, and the customer may say no. v1 counted every row with a price as owed, ordered or not.
- v1 kept all of this in one table, which was also the shop's purchase. Read in its code: a part's state was a column that
  only the browser kept in step with its two days; a part bought ahead was copied onto the card and its first row was deleted,
  and once a save by Floor took a shop's balance from 3,000 to 0 that way; and a form sent twice saved every new row twice.
- A mechanic types on a shared tablet, on a network that may drop. The concerns and the jobs are guarded by their words, because
  the same words twice on one card are one row (JOB-37). Two rows of the same part can both be true.
- The shop's paper is checked days after the car has gone, and a wrong price is then put right on the shop's page (SHOP-81).
  A part typed at the wrong shop was to be deleted and added again (SHOP-29). On a settled card that would break the bill.
- v1 put 40% on every spare part's shop price, for everybody, in its code. A workshop that sells at the MRP needs no such
  number, and another one needs its own.

## Decision

- **One table in `jobs`, `PartLine`, holds every part of a job card.** A line has its customer price per unit, which is this
  card's own, and exactly one of three things:
  - **a need:** the part's name and how many, with the shop and the price it asked when they are known. Nobody is owed;
  - **a shop part,** by a link (ADR-0044);
  - **a Used movement of the shelf,** by a link (ADR-0046).
- **A shop and a day in Ordered make a need a purchase.** That save makes the shop part from what the need held, and empties
  the need's own columns. So each fact has one home: a need's on the line, a bought part's on the shop part, and a product's
  on its movement. No copy is kept in step.
- **A part's state is read from its two days,** and never stored: Not ordered, On the way, Received.
- **PostgreSQL holds the shape:** a line is exactly one of the three, a shop part and a movement are each on one line at most,
  and all of them are of the card's branch. For that a line builds on `BranchModel`, where a card's other rows reach their
  branch through the card.
- **The shop part keeps whether it is on a car** (ADR-0044), and also what was paid to bring it and how many days it was
  expected in. Only `suppliers`' services change these, and `jobs` calls them in its own transaction when a part goes on a car
  or comes off it. A test holds that fact and the line's link together.
- **On a car a part may get another shop,** with a reason. It stays one record: both shops are locked, what is to pay moves at
  both in one save, and the change history names both. A part in hand that was typed at the wrong shop is still deleted and
  added again.
- **`suppliers` and `inventory` never read `jobs`.** `jobs` hands each of them one function that names the car and its card, as
  `suppliers` hands `inventory` the shop behind goods (ADR-0046). So no words of a car are copied into a shop part, and a card
  that moves to another car is right at once on the shop's page.
- **Each new line has a key of its own,** made as its row opens and unique on its card, so a second send finds it and saves
  nothing twice. It is not the primary key: lines keep the order they were added in by their UUID7 (JOB-38), and a key made in
  a browser has no such order.
- **Each workshop has one markup for its spare parts, and it starts empty.** It fills the customer price while a person types
  the shop price, and a price that they type wins. No save prices anything, and no saved price ever moves by itself.
- **Every save locks in one order:** the job card, or a new card's counter; the shops by their keys; their parts; the products
  by their keys; and last the bill, or its counter. No lock joins anything.

## Consequences

- Easier: ordering a part, putting one on a car and taking one off set or empty a link. No row is copied, and no debt moves by
  accident.
- Easier: the job card, the shop's page and the product's page read one record, so they never say different things.
- Easier: a shop price that is put right after the settle moves what is to pay and what was left, and never the bill
  (ADR-0050).
- Harder: one save may write in three apps. It stays one transaction, and random visits are checked against a small model of
  their own, as the stock's cost was.
- Harder: a line's name and quantity are read from three places. One selector answers for every page and for the bill.
- A row sends each box with the value it opened with, so a card with many parts passes Django's limit of 1,000 fields
  (`DATA_UPLOAD_MAX_NUMBER_FIELDS`), which goes up. Once a part is ordered its shop's side is words, not boxes.
- A markup can put a part above the MRP on its box, and nobody may sell a packed thing above that price (Legal Metrology
  (Packaged Commodities) Rules, 2011, rule 18). The system does not know the MRP, so the page with the markup says to type it
  on those parts.
- A part that comes in two lots is two lines, because a line has one day in Received.

## Looked at and left

- **Two tables, one for each list:** the bill, the total and the settle would read both each time, and most rules of a line
  would stand twice.
- **A need kept as a shop part that is not owed yet:** every sum of a shop would have to leave it out, and it may have no shop.
- **A part as a plain line that opens and saves alone, in a card over the page:** a lighter page, and two people never meet in
  one save. The rows of boxes stay, because Office types many prices in one go, and the staff know them. A card of its own is
  for what is saved already.
- **A state that a person picks:** v1's. Beside a day in Ordered it could still say Pending.
- **A part tied to its job:** one more answer for each part, and one part may serve two jobs.
- **A markup in steps by price, or one for each shop:** when a workshop asks. No saved record changes then.
- **The transport added to the shop price:** the shop would then be owed what a bus was paid.
