# 0046: The purchase in suppliers, the shelf in inventory, and a cost worked out from the shelf's own movements

**Status:** Accepted (2026-12-17). It closes open decision 8 of `docs/ARCHITECTURE.md`, stock costing
and purchases. Goods on the shelf before their bill wait until a workshop asks (`docs/rules/stock.md`,
STOCK-20): until then every Came in movement has its cost. A purchase has one day, its bill's date, and a
movement's day may be another (ADR-0048). What goods cost follows what is owed for their purchase, so a
discount on the bill lowers it (ADR-0049).

## Context

- A purchase of stock is a shop's money, so it joins the one set of shop records in `suppliers`
  (ADR-0044). How many are on the shelf, and what one costs, belong to `inventory`, one floor lower. A
  lower app never reads an upper one, in code or by a link (ADR-0005, ADR-0021). So `inventory` cannot
  read the purchases that fill its shelf.
- v1 stored a product's number and its average cost in columns, and moved them through signals. Its cost
  was an average, worked out again from the bills in the order of their dates (`costing.py`), so a bill
  typed late priced what was used before it. Its own test calls the late bill the normal month.
- v1 dated a use by the day the car came in, not by the day the part was used. It had no page for a count
  once the opening stock was locked: a wrong number could only wait for a bill. On the product it kept
  "cost not known" as 0, so free goods and a missing price looked the same. Its stored cost was worked out
  again only when a bill or the opening stock changed, so it could be old after a job card's change.
- Goods often come before their bill, so what is on the shelf must be able to have no cost yet.
- Other systems, read in search results on 2026-12-17: Tally's default is the average cost. Zoho Inventory
  works its average out again each time stock comes in. Dynamics 365 gives a back-dated receipt today's
  average, and cannot put an old cost right. Zenoti takes the new price when the shelf was below zero, as
  v1 did. India's AS 2 allows the weighted average, and puts a tax that cannot be claimed back into the
  cost.
- Measured on the laptop, PostgreSQL 18 (2026-12-17, made-up data over 5 years): at 250 movements a month,
  a whole stock list's numbers took 11 to 16 ms, and one product's walk under 1 ms. At ten times that, 105
  to 209 ms and about 1 ms; reading every product's cost at once took 1.3 to 1.4 s.

## Decision

- **A product belongs to the workshop,** like a shop and a customer (ADR-0006). `inventory` keeps it.
- **`inventory` keeps one table of stock movements for all that moves the shelf,** each of one branch
  (ADR-0028): Came in, Used and Counted. Stock changes only through `inventory`'s services, called by
  name. No signal.
- **A purchase and its lines live in `suppliers`. A line points down to its Came in movement.** The
  movement keeps the product, the quantity and its place in time; the line keeps the amount. So each fact
  is stored once, and the stock side and the shop side keep their own permissions (SHOP-76).
- **`suppliers` hands the cost down.** What goods cost is their line's amount plus its share of the bill's
  tax or charge. When an amount, that figure, a quantity or the day changes, the purchase's service writes
  it to the movement in the same transaction. `inventory` never reads `suppliers`.
- **A job card's shelf part points down to its Used movement** in the same way, as its shop part points
  down to the shop part (ADR-0044). Built with Parts on the job card.
- **Each movement keeps two moments:** when it happened and when it was typed. One order, by when it
  happened, serves the number and the cost. The priced goods of one moment join as one, so no answer
  depends on which of them was typed first.
- **The number on the shelf** is the last count, plus what came in and less what was used after it. One
  query works it out for a whole list.
- **The cost per unit is a weighted average, worked out by one function that walks a product's movements
  in order.** It walks the whole history each time, as v1 did, so a change needs no code of its own, and
  two ways of working one number out can never disagree.
- **Not known is empty, never 0.** Free goods cost 0. Goods that join stock of no known cost give it their
  own price.
- **Nothing worked out is stored,** until measured slowness asks for it, and then with a test that it
  equals the walk.
- **A movement cannot say where it came from,** because the purchase and the job card are above it. Each
  upper app hands `inventory` one function that names its movements, in words and with a link, as each app
  hands over its permissions from its `apps.py` (ADR-0026). A product's page asks them all, one query each
  for a page of rows.
- **Locks, in one order.** A save that changes stock locks the shop's row first, when it has one (SHOP-43),
  then its products by their keys, with no join. A count locks its products the same way.

## Consequences

- Easier: a late amount, a line put right, a new day and a delete all go through one walk. The number and
  the cost can be explained movement by movement. Goods can be on the shelf before their bill.
- Harder: one save writes in two apps. A test holds every line and its movement together: one branch, the
  movement's day the purchase's Came on, and the movements' costs adding up to the purchase's total.
- Harder: the number has two workings, PostgreSQL's sum for a list and the walk for one product. A test
  holds them together, as `rounded()` and `Round` are held (ADR-0029).
- The walk reads a product's whole history. That is fine at the measured sizes. The reports (After) read
  every product at once: they measure again, and only then store each use's cost.
- The cost is exact while the walk never sees the shelf below zero. Below zero it is short by the units
  overdrawn times the difference in price. The number says so, and the true day heals both.
- A purchase put right long after moves an old month's cost. It goes on the accountant's list, with
  SETTLE-33.
- The kinds of movement can grow: stock moved between two places comes with Branch screens, and goods given
  back to a shop with GST.
- `tests/test_money.py` learns the quantity columns, and the money columns that may be empty.

## Looked at and left

- **A purchase line and a stock movement that each keep the product and the quantity:** two homes for one
  quantity. v1's stored totals drifted the same way (ADR-0044).
- **No movement for goods that came, and every reader adding the purchases in:** `inventory` could not
  answer its own question, how many are on the shelf.
- **Products and stock inside `suppliers`, with no `inventory` app:** one app would hold shops, parts,
  payments, statements, products, counts and the cost. ADR-0005 keeps apps small.
- **First in, first out:** the shelf may go below zero, where it has no layer to draw from, and a changed
  bill would cost every use that drew from it again (v1's two reasons). Each purchase keeps its own cost, so
  it can still be worked out from the movements one day.
- **The last price paid as the cost:** 10 litres at 1,500 and 20 bought once at 500 would count all 30 at
  500.
- **Each use's cost stored and rewritten, as v1:** not needed at the measured sizes, and a stored copy is one
  more thing that can be wrong.
