# 0036: Our own look: ink, warm white and gold; v1 sets what a screen holds, not how it looks

**Status:** Accepted (2026-12-10). Its two gold lines are one line with ADR-0038. Its line that
v1 is not the specification for a screen's layout is replaced by ADR-0045: each lab starts from
v1's layout, in this look. Gold is also the one thin line round Record a payment, a shop's payment
row (SHOP-50).

## Context

- Since Phase 3, the UI lab rule (`CONTRIBUTING.md`) has said: a big choice starts from v1,
  and the structure and the look stay v1's. `docs/DESIGN.md` says the same: each component is
  v1's, and v1's design stands until the staging trial. The reasons were: the owners settled
  v1's screens, the staff knew them, and v1 won every comparison in the lab.
- Two of those reasons are weaker than they looked. v1 never went live, and only one owner
  used it, who is good with technology. The staff saw it only in a demo.
- ADR-0002 already makes v1 the specification for business behaviour and edge cases, not for
  the look.
- The developer finds the screens built so far plain, and wants a calmer, more premium look
  before Phase 6 builds many more screens.
- The lab tried it (`design/lab/sidebar/`, 2026-12-09 and 2026-12-10), on the real live board
  and the real job card, with fake data:
  - New colours on v1's layouts were not enough: a board card had about ten small parts. A
    premium feel comes mostly from the layout: few parts in a card, one clear order, and room
    around them.
  - Five looks were compared: today's; Gold, ink and warm white with gold marks, on a better
    layout; Carbon, a dark frame around white pages; Fable Gold, ivory with gold as one fine
    line; and Showroom, cool greys with no accent colour. The developer turned Carbon down,
    because dark and white together on one page tire the eyes, and chose Gold.
- Colour means status (`docs/DESIGN.md`): red, amber and green. Measured: gold (#c9a042) has a
  hue of 42, and the amber of Working, of Save, and of a warning's wash and edge have hues of
  38 to 45, so gold and amber are one colour family. Gold is 2.44 to 1 on white, too light for words; the dark gold
  (#85661c) is 5.36 to 1.
- A look touches every screen built so far: 11 style files, the frame's templates, the 10
  pictures in `docs/design/` and the README's picture. Each screen built in the old look would
  be work again later.

## Options

**A. Keep today's look, v1's**
- For: built and measured; nothing to redo; it is what the owners saw in v1.
- Against: the developer finds it plain; v1's cards are crowded; the reasons for keeping v1's
  look are weaker than they looked (above).

**B. Gold**
- For: calm and premium: ink and warm white, with gold only as a mark. The better layout of
  the board and the job card. Light, as the workshop needs (`docs/DESIGN.md`). In the lab,
  every word passed AA and every tap was 44 pixels, in Chrome's and Safari's engines, at 320 to
  1,366 pixels wide. The statuses keep their colours.
- Against: every built screen and picture changes now. Gold sits near our ambers, so it must
  stay out of every status. It brings one font file (ADR-0037).

**C. Another new look: Carbon, Fable Gold or Showroom**
- For: Carbon has an automotive feel, and its cyan is far from every status colour. Fable Gold
  and Showroom are very quiet.
- Against: Carbon was turned down (dark beside white). The developer chose Gold over the other
  two, side by side on the same screens.

## Decision

Option B, and v1's part changes.

- **The look:**
  - The page warm white; cards and boxes white; words in ink.
  - The main button in ink, Save too. The page you are on in soft gold, with a gold dot beside
    it, so colour is never alone.
  - Links, the focus ring and small accents, like the plate in the job card's head, in the
    dark gold. Information that is not a status, like a plain notice, in ink on a soft grey.
  - Gold itself only in the frame (two thin lines across the top) and in small marks (the
    letter of who is signed in, the dot of the page you are on). Never a status, never a word.
  - The statuses keep their colours: red, amber and green.
  - Round, soft shapes: chips and plates as pills, cards with bigger corners.
  - Few parts in a card, one clear order, and room around them, with more room at the sides
    of the page (`docs/DESIGN.md`).
  - Headings, car names and plates in Anek Malayalam; every other word in the device's own
    font (ADR-0037).
  - Light only, as before. Every value lives in `static/css/tokens.css` (ADR-0017).
- **v1 is the specification for what a screen holds and does** (its contents and its rules,
  in `docs/rules/`), **not for its look or its layout.** Each screen gets one proposed design
  in this look, from its rules, with the reason it is recommended. A second design is made only
  when the developer asks for one.
- **An owner's own choice in v1 stays,** like no lift on a board card: a choice the owners made
  on purpose is written as a rule of its section.
- The screens already built change together, in one pull request, with their pictures.

## Consequences

- Every built screen changes at once. The accessibility check in CI
  (`tests/e2e/test_accessibility.py`) measures every page, as every role, at 4 widths, so a
  colour or a tap that fails shows at once.
- The owners have not seen this look. They see it in the staging trial, on their own devices,
  as they see every screen (Phase 8).
- The lab pages of screens not built yet (`design/lab/owner-dashboard/`,
  `design/lab/job-card/`) still show what each screen holds; each gets its design in this look
  when its screen is built.
- These change with it: `docs/DESIGN.md` (the frame, the corners, the components, v1's
  design), `CONTRIBUTING.md` (UI lab), `docs/design/README.md`, and the rules that name a
  colour or a shape: BOARD-8, BOARD-10, BOARD-18, BOARD-29, JOB-46, JOB-47 and JOB-48.
- The printed bill keeps its own look, which is settled with Printed bill (Phase 6).
- The look has no name on any screen.
