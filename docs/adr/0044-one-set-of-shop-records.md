# 0044: One set of shop records, and one record for a shop part

**Status:** Accepted (2026-12-15). It closes open decision 1 of `docs/ARCHITECTURE.md`, shop parts
and the supplier ledger. A payment on the spot belongs to its part, so Cash purchase has no Record a
payment (SHOP-69 to SHOP-71 in `docs/rules/shops.md`), and no statement, because no shop would read
it (SHOP-87). The job card's part row that it describes has its shape in ADR-0052.

## Context

- The workshop buys in two ways: a part from a spare shop for one car, and stock for the shelf
  from a stock shop. `docs/MODULES.md` puts both kinds of shop in `suppliers`, for go-live: Spare
  shops now, and Stock shops, with their restock bills, in the next step.
- v1 kept the two kinds of shop in two sets of tables, with two copies of the same money rules:
  the balance, paying, the payment's day, deleting a payment, the discount, archiving and the paid
  marks. Its own note says the supplies shop's discount follows the spare shop's "rule for rule".
  The copies drifted: the payment's day was wrong on both sides and fixed twice, and an alert's
  link was wrong on one side only.
- v1 used one table for two things: a part on a job card was also the purchase from the shop, and
  a part bought ahead was the same row with no job card. Putting it on a car copied the row into
  the card and deleted the old one. A Floor save once took a shop's balance from 3,000 to 0 that
  way (v1's AUD-0109); the copy lost the photos and the Ordered For note, and two tabs could count
  one part twice.
- v1 stored each shop's totals and refreshed them by hand. A missed refresh once showed 1,000 owed
  to two shops (v1's AUD-0080).
- In v1 a shop part's price was the whole line, never times its quantity (a choice of 2026-08-17),
  while a shelf part's cost was for one. A paper bill book, Tally and Vyapar take a quantity and a
  rate, and work out the amount.
- `suppliers` sits under `jobs`. A lower app never reads an upper one, and a model links only to
  its own app or lower (ADR-0005, ADR-0021). When a bill is settled, the job card keeps its own
  Settled state, written by `jobs`' own service, `end_as_settled()`, which billing calls (ADR-0032,
  ADR-0043).
- Indian garage apps put every bought part into one stock first, then issue it to the job card,
  in two or three entries. Tekmetric keeps two kinds of parts order, for a repair and for stock.
  Tally keeps a supplier's money bill by bill or on account, and makes a cash purchase in one
  entry, with Cash in place of the supplier.

## Decision

- **One set of shop records** in `suppliers`, for both kinds of shop: the shop, what was bought
  from it, its payments and its discounts. The money rules are built once: the balance, paying,
  the discount, deleting, turning off, the paid marks and the statement. Stock shops add restock
  bills to the same shop records, not a second ledger.
- **Two lists on screen, as in v1:** Spare shops and Stock shops. A shop's kind comes from the list
  it is added from, and nobody is asked. A shop that sells both is on both lists, with two
  accounts. The kind's column comes with Stock shops, when the second kind is real: until then
  every shop is a spare shop.
- **One record for a shop part,** from the day it is ordered or bought until it is on a car. It is
  a purchase, owed from its ordered date, priced or not. The job card's part row, built with Parts
  on the job card, points down to it, one part on one row. Putting a part on a car, or taking it
  off, changes no row of the shop's ledger: nothing is copied and nothing is deleted.
- **A part in hand is a shop part on no car,** and the shop part keeps that fact itself. `jobs` puts
  a part on a car, or takes it off, through `suppliers`' own service, in its own transaction, as
  billing ends a job card as Settled. `suppliers` never reads `jobs`. The column comes with Parts on
  the job card: every part saved before then is in hand, which is true.
- **Every part row is a quantity and one price each.** The amount is a column PostgreSQL works out:
  the quantity times the price, rounded half up to the paisa. Nobody types an amount. A price not
  typed adds nothing, and 0 typed is a free part. It is the first calculation that needs the
  rounding rule (ADR-0029). A job card's part row takes the same shape for its customer price.
- **A shop's balance is worked out from its rows** each time it is read, in one place: what was
  bought, less the payments, less the discounts. It is never stored. Each change that moves a
  balance runs in one transaction and locks the shop's row first. The opening balance joins it
  with Go-live tools, and restock bills with Stock shops.
- **A shop belongs to the workshop,** shared by its branches like a customer (ADR-0006). What was
  bought from it, its payments and its discounts belong to a branch (ADR-0028).
- **Cash purchase is a shop, not a part with no shop.** Each workshop has one ready-made shop for
  things paid on the spot at any shop, like a bulb the helper bought. A part saved there with a
  price saves its payment too, in the same transaction. So its page, its balance and its statement
  are a shop's, with no special case.

## Consequences

- Easier: one copy of the money rules for every shop. A part keeps its note and its photos from
  the shop to the car. Every screen and every paper reads one balance, from its rows.
- Harder: Parts on the job card keeps two facts in step, the part row's link and the shop part's
  own "on a car", through one service, with a test that they agree.
- PostgreSQL works out the amount, so `tests/test_money.py` learns a money column that PostgreSQL
  works out.
- It reverses v1's line total. PRINT-24 changes: a bill prints a part's typed price each, never an
  amount divided by its quantity. A price typed for all four parts, with a quantity of 4, shows on
  its row as 4 x 3,400 = 13,600, so the slip is seen.
- A shop's kind matters to the screens, not to the money. Stock shops checks this again with its
  restock bills, whose lines follow the shop's paper.
- Later: Branch screens decide whether a balance shows for each place or for all of them.
