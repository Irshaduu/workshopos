# 0045: Each lab starts from v1's layout, in our look

**Status:** Accepted (2026-12-15). It replaces the line of ADR-0036 that v1 is not the
specification for a screen's layout. ADR-0036's look stays.

## Context

- Before ADR-0036, a lab started from v1, and v1's layout won every comparison in the lab.
- ADR-0036 (2026-12-10) made v1 the specification for what a screen holds, not for its look or
  its layout. The reason came from the live board: with new colours on v1's layout, a board card
  still had about ten small parts, and a new layout with few parts in a card was calmer.
- The developer designed v1's screens over months, for the eyes and for the phone. For example,
  a shop's payment row shows the date and the amount first on a 375-pixel phone, with the rest
  one swipe away and the Pay button always in view; each shop is one card, with its balance and
  three small figures; a shop's page has one block on top with its name and its four figures.
- The Spare shops lab (2026-12-15) proposed a new layout from the rules alone. Beside v1's
  screens it was weaker: plain rows, many white boxes that looked alike, and the payment row
  hidden behind a button. The developer found v1 better, and the check agreed. v2's own design
  system had already kept v1's payment row as a component.
- v2's colours are the developer's RentalOS palette (Kasavu): the same ink, gold, dark gold, soft
  gold and borders.
- Measured against v1 (2026-12-15, the WCAG formula): v1's page and cards differ by 1.10 to 1, the
  first labs' by 1.05; v1's dark header stands 13.29 to 1 from its page, a light cream block 1.03.
  v1 colours its money: green for paid, red for what is still owed. So a pale block on a pale
  page does not lead the eye. A dark top block, in ink and then in bronze, was tried next and
  turned down (2026-12-15): the developer asked instead for the warm, light, flat tints of his
  RentalOS calendar.

## Decision

- **Each screen's lab starts from v1's layout, in our look** (ADR-0036). The proposal changes
  v1's layout only where it is crowded, breaks a rule (`docs/rules/`, `docs/DESIGN.md`, an ADR) or
  fails a measure, like the accessibility check or a phone's width. The lab names each change and
  why. A second design is still made when the developer asks for one.
- **v1's look does not come back:** its blue, its gradients, its dark blocks and emoji. Our look
  stays: ink, warm white and gold, and a colour only for a status. One part of v1's returns in our
  colours, at his wish of 2026-12-15: **money still to pay is red, and money paid green,** as v1
  showed them; amber stays for what waits, like a part paid in part.
- **Flat warm tints carry a page,** from his RentalOS calendar (his choice, 2026-12-15, in the fifth
  round of the Spare shops lab): a white card with a soft shadow, its head over a thin line, then
  flat tiles with white gaps between them, sand for a plain figure, soft red where money is to pay
  and soft green where it is paid or done. Dark only for words and a thin line; no gradient and no
  dark block. The tints stand 1.14 to 1.19 to 1 on white, where v2's soft tones stood 1.04 to 1.09
  and read pale. A soft gold header was compared in four versions, and white was kept.
- **A screen with no v1 screen** gets one proposal from its rules, as before.
- **Screens already built stay as they are.** Each is looked at again with its next change.

## Consequences

- Easier: a lab starts from a layout the developer has already refined, so his care for the
  phone and for the eyes is kept, and a round of redesign is saved.
- Harder: each lab checks v1's layout against our rules first, like v1's blue, a dark block,
  emoji or a crowded card, and says what it changed.
- The tints come to every built screen in a pull request of their own, before the first shop
  screen, with their tokens and their pictures. The dark panel of the Phase 3 owner dashboard
  (`--color-hero-start` to `--color-hero-end`), in v1's navy, is used by no built screen, and
  Overview's lab follows the tints instead.
- The Spare shops lab is made again from v1's screens, and its rules follow (`docs/rules/shops.md`).
