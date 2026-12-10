# 0038: The frame: one gold line across the top

**Status:** Accepted (2026-12-10)

## Context

- ADR-0036 chose our own look, Gold. Its frame is two thin gold lines across the top of every
  page: 2 pixels of gold, a 1-pixel gap, and 1 pixel of gold (`static/css/tokens.css`).
- The developer finds that the second line looks like a mistake, and asked for one line.
- Worked out from those tokens: on the office laptop, which shows pages at 150%, the gap and
  the second line are 1.5 screen pixels each. Their edges fall between screen pixels, so the
  browser blurs them. The first line, 2 pixels, is 3 screen pixels, and stays sharp.
- Gold stays a mark, never a status (ADR-0036). One line is still that mark, and calmer.

## Decision

- The frame is one thin gold line, 2 pixels tall, as the first line was. The bar starts right
  under it on a tablet and a laptop, and the page on a phone and beside the sidebar.
- It replaces ADR-0036's two lines. The rest of ADR-0036 stands.

## Consequences

- The frame's height, `--line-h`, goes from 5 pixels to 2, so every page starts 3 pixels
  higher, and one token goes: the gradient that drew the two lines.
- The pictures in `docs/design/` taken before this still show two lines. Each is taken again
  with its screen's next change.
