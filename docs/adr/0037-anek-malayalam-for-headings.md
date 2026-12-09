# 0037: Headings in Anek Malayalam, one font file kept in the repo

**Status:** Accepted (2026-12-10)

## Context

- ADR-0017: fonts are kept in the repo, never loaded from another site. Which ones is decided
  with the tokens, and the font must also show Malayalam (ADR-0015).
- Today every word is in the device's own font (`--font-sans`: San Francisco on an iPhone,
  Roboto on Android, Segoe UI on Windows), with no font file. The printed bill has its own
  list (`--font-bill`).
- The new look (ADR-0036) gives headings their character with Anek Malayalam. In the lab,
  headings, car names and plates were in it, and every other word in the device's font.
- The file: Google Fonts' file of Anek Malayalam's English letters, weights 500 to 700:
  39,516 bytes, SHA-256 `c85ad831a67708182cd61eb83d50ae1a0f519c09eac9f93be4aaada5e50bd5d2`.
  The Malayalam letters are in a file of their own, not needed yet.
- Licence: the SIL Open Font Licence 1.1, from The Anek Project Authors, with no reserved
  font name, so a smaller file made from the font may keep its name.
- The CSP already allows fonts from our own site, and from no other (`font-src 'self'`,
  `config/settings/base.py`).
- The new job card's page has a size limit of 210,000 bytes and 15 files
  (`tests/e2e/test_speed.py`). On 2026-12-01 it loaded 161,507 bytes in 13 files.

## Options

**A. The device's font for every word (today)**
- For: no file; every device shows Malayalam.
- Against: the headings look like those of every other app, and the new look loses its
  character.

**B. Anek Malayalam for headings, from one file in the repo**
- For: the look's character for 39,516 bytes, loaded once. Every other word stays in the
  device's font, so reading stays familiar and Malayalam still shows.
- Against: one more file on a first visit, and one more file from outside to keep checked.

**C. Fonts from Google's servers**
- Against: ADR-0017 and the CSP forbid it, and every page would tell another site who visits.

**D. A font file for every word as well**
- Against: more bytes on every first visit, and a font with no Malayalam would need a third
  file.

## Decision

Option B.

- **Every word in the device's own font** (`--font-sans`), as today.
- **Headings, car names, plates and big numbers in Anek Malayalam,** through one token,
  `--font-display`.
- **One file:** `static/fonts/anek-malayalam/latin.woff2`, with its licence beside it
  (`OFL.txt`). A letter it does not hold, like the rupee sign or a Malayalam letter, comes from
  the device's font.
- **The file is checked:** a test holds its SHA-256, beside htmx's
  (`tests/test_safe_defaults.py`).
- **`font-display: optional`:** on a slow first visit a heading shows in the device's font,
  and never jumps when the file arrives. Every page asks for the file early (`preload` in
  `templates/base.html`), and the browser keeps it for the next page.
- The Malayalam file waits until Malayalam is wanted (ADR-0015).
- The printed bill keeps `--font-bill`; its own decision comes with Printed bill (Phase 6).
- **Any other font needs its own ADR.**

## Consequences

- A first visit loads one more file, of 39,516 bytes; every later page has it. The new job
  card page is measured again with it; its limit is raised only with the reason.
- The headings look the same on every device.
- In a heading, a rupee sign or a Malayalam letter is drawn by the device's font, beside Anek
  Malayalam's letters.
- The file never updates itself: it is checked with the monthly dependency updates (Phase 10).
