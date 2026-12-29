# 0047: A number is typed as the bill prints it

**Status:** Accepted (2026-12-29). It replaces the line of ADR-0029 that refuses every comma. The rest of
ADR-0029 stands.

## Context

- ADR-0029 refuses every comma in a money box, because a slip like `2,95` would become 295 on a bill. So a
  person who types `1,47,500` has to type it again.
- New purchase is typed from a shop's paper. On 24 real bills of five shops, read again on 2026-12-23, most
  print their amounts with commas, like `20,603.39`, and one prints its litres as `16.000`. Both were refused.
  A figure that has to be changed on the way from the paper to the box is where a slip is made.
- A mileage already takes a comma where it truly groups a number, like `50,000` or `1,02,340` (JOB-22), with a
  pattern of its own.
- What makes a comma dangerous is how many digits come after it. `2,95` may mean 2.95. `20,603` can only mean
  twenty thousand.

## Decision

- **One reader for every number a person types,** `apps/core/numbers.py`. It takes the digits 0 to 9, one point,
  a minus where the box has words for it, and a comma only where it groups the digits.
- **Where a comma groups:** before the last three digits, and before them at each two, as India writes
  (`1,47,500`), or at each three (`147,500`). The first group never starts with 0, so `0,500`, a slip for half a
  kilo, is refused. So are `2,95`, `1,47,50` and `20,6033`. A refused number is never guessed.
- **Money, a quantity and a mileage all use it.** The money column does too, so an import that hands over text
  gets the same answer as a person.
- **A quantity also takes the zeros a bill prints after its second decimal:** `16.000` is 16, and `10.500` is
  10.5. `16.005` is refused, never rounded. Money does not: no bill prints a third decimal of a rupee, so one is
  a slip.
- **A saved amount still opens with no commas,** ready to type over, and what a person typed comes back as they typed
  it. No script works with a typed figure: the server does (ADR-0016). A script may only see whether something is
  typed, whether it is the same text, and whether it is more than 0.

## Consequences

- Easier: a figure is copied as it stands on the paper, in every box of the app.
- Easier: another way to group digits, for another country, is one pattern.
- A comma typed for a point before three digits, `1,000` for `1.000` kg, is read as 1000. On New purchase the price for
  one then shows it: it turns amber beside the last bill's, and at a product's first bill in litres the page asks about
  the number (STOCK-23). A quantity with no price beside it, like a part that Floor adds, or how many are usually kept,
  says nothing of it. It was refused before. That is accepted: here a comma never stands for a point, and the same
  comma on a bill is what everybody writes.
- The words of a refused amount name both ways to write one: "Type it in numbers, like 10600 or 10,600.50."
