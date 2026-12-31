# 0048: One date for a purchase, and where its goods stand

**Status:** Accepted (2026-12-30). It replaces the line of ADR-0046 that a movement's day is its purchase's
Came on. The rest of ADR-0046 stands.

## Context

- A purchase of stock kept two days: the date on the shop's bill, which could stay empty, and Came on, the day
  the goods came, today at first. Came on was its day in the money, and its goods stood on the shelf from the
  start of that day.
- How many are on the shelf is the last count, and what moved after it (ADR-0046). So a Came on that is wrong
  across a count puts goods in the number twice, or leaves them out. Run on the code of 2026-12-23: 10 came, 12
  were counted with the 10 among them, and the bill was typed two days after the count with no date. It was
  saved with no question, and the shelf said 22 where 12 were there.
- 24 real bills of five shops were read. Each has a date. One shop's goods came a day after their bill, all 7
  times, so Came on was untrue there unless someone changed it. A tax invoice is made before its goods leave the
  shop, or as they do (CGST Act, section 31).
- Nobody who types a bill days later knows which day its goods came. A person can say whether they came before
  the shelf was counted or after it.
- A changed date can carry goods across a count too, with nobody asked: a bill put right from the 19th to the
  22nd, over a count of the 21st, added 16 litres that were in that count already.

## Decision

- **The bill's date is the one day of a purchase, and it is needed.** Came on goes. A purchase stands at its
  date on its shop's page, in what the payments cover, on the statement and in the year of its number.
- **Where its goods stand on the shelf is an answer, not only a date.** With no count of the product since the
  start of the bill's day, they stand at the start of that day. With one, the page asks about the last count,
  because it holds all before it: did these goods come before it? Yes puts them at the start of the bill's day, so
  the count holds them. No puts them right after that count.
- **The answer is about the shelf, so another date does not undo it.** A person who said that the goods were
  counted, and then types a date later than that count, is right about both: the goods stand at the start of that
  count's day. Once a person answered, the question stays on the page whatever is typed then, with that answer, or
  open again when it is about another quantity or another count.
- **On a change goods keep their side of the last count.** Where a person was asked about it, the question shows
  that answer again, so a wrong one can be put right. Nothing is asked about a count that came after the purchase
  was typed, because its goods were on the shelf then, unless it found half of them or more missing: they may have
  been typed before they came. The count is looked for since the earlier of the new date and the day the goods
  stand on. When a new date says the other side, it is asked again. A yes puts the goods before that count: at the
  start of the new day, or, when that day is later than the count, where they stand already. A no puts them after
  it: right after the count, or at the start of the new day when that is later.
- **A new date never takes goods over an older count.** Nobody was asked about that one, so with the same answer
  they stay where they stand, and what it found stays as it was.
- **The place is the answer.** Goods that stand before the last count were in it, and those after it were not. No
  column keeps the answer a second time.
- **A changed answer moves goods, so it is a change like another quantity:** it needs its reason, and the change
  history keeps, for each line, the day of the count that holds it.

## Consequences

- Easier: a person types one date, the one on the paper. A bill typed late asks one question that the shelf
  itself answers, in place of a second date, of before, between and after a count of that day, and of three
  notices about a count.
- A movement's day may now be another than its purchase's date. A product's history then says the bill's date
  beside the shop. A test still holds every line and its movement together: one branch, the goods at the start of
  the bill's day or where an answer put them, and the movements' costs adding up to the purchase's total.
- Goods of two bills that both came after one count stand at one moment. They join as one in the cost, and count
  as one purchase for Cost went up.
- With two counts since the bill's day the question is about the last one alone. The number is right with either
  true answer. The row of the older count may then say a difference that was none, and the next count's row says it
  back; and what was used between the two may be costed with these goods in the average.
- A wrong No to a date later than the count leaves no question behind, because no count since that date is there to
  ask. A count puts the number right.
- Goods that came before their bill's date, with a count between, have no box to say so. A count puts the number
  right (STOCK-47).
- Tried on a model on 2026-12-29, with late bills, counts and dates put right: with true answers the shelf was right
  at all of 60,000 made-up products. Goods that simply followed a new date were wrong at 872 of them, and a rule that
  looked only at the old and the new date undid an answer in silence at 353.

## Looked at and left

- **Came on beside a needed bill date, filled from it:** one date typed for two boxes, and the second is the one
  nobody knows. It still puts goods on the wrong side of a count when nobody changes it.
- **Asking for the day the goods came, only when a count is near:** a day is what a person does not remember.
  Before that count or after it is what they do.
- **"Were these 16 there then?":** some may have been used before the count. With 16 that came, 7 used and 13
  counted no answer is true, and an honest no makes the shelf 29.
- **Goods that follow a changed date with no question:** wrong where a count stands between the two dates.
- **A column that says whether goods were in a count:** a second home for what their place says already, and it would
  be about one count when a later one matters.
- **A question about every count since the bill's day:** only the last one moves the number.
