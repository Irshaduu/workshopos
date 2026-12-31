# 0049: What a shop's bill has under its products, and what a discount does to a cost

**Status:** Accepted (2026-12-31). It replaces the line of ADR-0046 on what goods cost: a discount on the bill lowers
it. The rest of ADR-0046 stands.

## Context

- A purchase of stock keeps what its bill has under the products: the GST, another charge, and a discount. The page
  read the GST from the total. When that left a rupee or more it asked why, on a card, and the answer took all that
  was left as one figure after the GST.
- By GST law (CGST Act, section 15) transport on a bill has GST on it, and a discount the bill itself gives comes off
  before the GST. So that one figure was not the paper's: freight of 250 was kept as 295, with a GST that was 45 too
  low, and a discount of 1,000 as 1,180, with a GST 180 too high. What was owed was right each time.
- 24 real bills of five shops were read. 21 need neither figure. Three take off the amount of a credit note, after the
  GST: the shop's offer on the oil bought before, taken off a later bill. Seven print a scheme that is inside the
  amounts already.
- A purchase had one of the two figures, never both, and none beside parts for a car on the same bill. A bill may have
  all three.
- This system kept every discount out of the cost (STOCK-33): goods bought for 10,620 cost 11,800 in the stock, and the
  1,180 taken off was to be income on its day. India's AS 2 takes trade discounts and rebates off the cost. v1 had shared
  a bill's discount into its lines, and took that out on purpose on 2026-09-29: the cost matched no paper, the price that
  v1 worked out from the cost fell with it, and a discount typed late changed the cost of goods used already.
- Goods given back that a bill took off had two ways: on the purchase they came with, or as a discount. A person who
  did both took them off twice.

## Decision

- **Two boxes, each typed as the bill prints it:** Transport or another charge, and Discount. They open under the
  total when it is not what the products make, so a usual bill never shows them; on a purchase's change they always
  stand open. No answer stands for a figure any more, but the tick on parts for a car, which stands for all that is
  left: they are owed elsewhere, and typed there by their own prices.
- **The page finds how the bill adds up.** It tries each way: with no GST, at 18% and at 5%; with the GST on the
  charge or not; with the discount taken off before the GST or after it. The way that makes the total, give or take
  less than a rupee, is the bill's, and of several the nearest. Nobody is asked before or after. Another GST is typed
  in a box of its own, and then it is that one that counts.
- **They may stand together,** also beside parts for a car, which are ticked and owed in Spare shops. PostgreSQL holds
  one thing: what is owed for a purchase is never more than its paper's total.
- **What is taken off for goods given back is a discount like any other.** The product is counted, and the purchase it
  came with is not changed too. That one is changed only when no bill takes the goods off.
- **Every amount in Discount makes that bill's goods cheaper.** A line's cost is its share, by its amount, of what is
  owed for the purchase. So the costs of a purchase always add up to its total, and no discount on a bill is income
  too. A discount given with a payment is a record of its own, and changes no cost (SHOP-58).

## Consequences

- Easier: a person copies figures, and never sorts them into kinds. The GST that is kept is the paper's own, to a
  paisa or two, which GST invoicing needs, unless another way makes the same total by chance (below).
- Easier: one rule for the cost, with nothing on top. A cost is never above the total, so it always fits its column.
- On those 24 bills the page reads each one right, with the paper's GST to 2 paise. On 200,000 made-up bills of ten
  kinds it read all but two.
- An offer earned on goods bought before lowers the cost of the goods on the bill that takes it off, and so does an
  amount for goods given back, also when that bill has other goods than those: a credit for oil on a bill of brake
  cleaner makes the cleaner cheap. Over time the profit is the same.
- The price of one is then low for that bill, and matches no paper, as v1 found. So Cost went up may light once after it,
  and Keep clears it; and with an offer on every second bill it may never light, though the shop's price went up. The
  mark would then have to read the price before the discount, which is kept.
- v1's two other reasons: no price is worked out from a cost here (STOCK-50); and a discount put right late does change
  the cost of goods used already, as any figure of a bill does (STOCK-45).
- A bill whose credit takes all of it is owed 0, and its goods cost 0: they are no price, as free goods are not.
- The purchases saved before get their costs worked out again, by the migration that lets the figures stand together.
  One that took off goods given back becomes one with a discount. If the purchase those goods came with had been put
  right too, as the older notice said, it is put back as its own bill says, or they are taken off twice.
- A bill that adds up another way by chance keeps the wrong GST: a charge of 1,800 on 10,000 at a shop with none, or a
  credit of 1,300 beside a GST of 1,800, which leaves just 5%. What is owed and what the goods cost are right. At a shop
  whose last bills had no GST the boxes then stand open, and on a change they always do, so it can be put right.

## Looked at and left

- **Two kinds of discount, one before the GST that lowers a cost and one after it that does not:** the total cannot
  say which when the GST is typed by hand, on a bill with none, or with parts for a car on it. It needs a kind kept
  with each purchase, and a split in the reports.
- **No discount lowers a cost, as it was:** then the goods of a shop whose offer comes on the next bill always cost
  more than was paid for them.
- **The two boxes always open:** the scheme that seven of the 24 bills print would be typed there, though it is in the
  amounts already. In 14 tries of 14 the bill then no longer added up.
- **The page's own figure offered in a box:** it may not be the paper's.
- **The GST asked on every bill:** on 16 of the 24 it is a sum of two figures, or stands only in a small table.
