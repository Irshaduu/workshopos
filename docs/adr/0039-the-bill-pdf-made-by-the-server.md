# 0039: The bill's PDF, made by the server with WeasyPrint

**Status:** Accepted (2026-12-12). With the second paper, a shop's statement, the function that
makes the PDF and what every paper shares moved out of `billing`, to `apps/core/pdf.py` and
`static/css/paper.css` (2026-12-17).

## Context

- The workshop sends each bill to the customer as a PDF, most often on WhatsApp, and before
  the customer pays (`docs/rules/printed-bill.md`). The owners use iPhones, and Office a
  Windows laptop.
- v1 made the PDF with each browser's own Print. On the owners' iPhones the same bill came
  out different, and the owners complained:
  - Every browser on an iPhone uses Safari's engine, which lays out a printed page at 90 CSS
    pixels to the inch, where Chrome uses 96, so everything printed about 6.7% bigger
    (WebKit bug 329426: fixed on WebKit's main branch on 2026-10-31, in no released iOS on
    2026-12-09).
  - Safari on iOS 18.2 and later ignores a page's margins (WebKit bug 292392), and adds its
    own footer with the web address and the date, which no page can turn off.
  - No font file came with the bill, so each device drew it in a font of its own.
- So no stylesheet can make the browsers' PDFs the same: the scale, the margins and the
  footer are outside a page's control.
- Fonts are kept in the repo and never loaded from another site (ADR-0017), and any other
  font needs its own ADR (ADR-0037). Every new dependency needs an ADR (`CONTRIBUTING.md`).
- The laptop runs Windows with no Docker (ADR-0019), CI runs Ubuntu (ADR-0014), and the
  servers will run Linux from one Dockerfile (Phase 7).
- Measured on the laptop on 2026-12-12, with WeasyPrint 70.0, Pango 1.59.0 from MSYS2 and
  Python 3.14, on a real settled bill from the local data and on the same bill with 40 jobs:
  - WeasyPrint reads the sheet's stylesheets as they are: `tokens.css` with its layers and
    custom properties, `base.css` and `bill.css`, flex rows included. It needs `base.css`'s
    reset: without it, the default paragraph margins pushed a one-job bill onto a second
    page.
  - The one-job bill is one A4 page of 17,960 bytes. The 40-job bill is two pages, with its
    column headings repeated on the second and the same margins: 23,166 bytes.
  - A PDF took 0.39 to 0.68 seconds over 18 runs, the first of each bill included. The
    process held about 18 MB before WeasyPrint was imported, about 62 MB after, and at most
    119 MB after its PDFs.
  - In the app, unpacking the four WOFF2 font files, the bill's three and the headings' one
    that `base.css` names, took about a second for every PDF. With one set of fonts kept, a
    PDF took 0.48 to 0.83 seconds over 10 runs, after a first one of 6.8 seconds, which also
    loads WeasyPrint and has Fontconfig read every Windows font.
  - Carlito 1.104 has the rupee sign in its regular, bold and bold italic styles. Each of
    the 96 letters checked, every printable ASCII letter and the rupee sign, has the same
    width as in Calibri, the font of the workshop's own bill.
  - Not measured: a Linux container, the server's own speed, and a real iPhone opening the
    file.
- WeasyPrint 70.0 came out on 2026-09-08, under the BSD licence. It needs Pango, a system
  library. With its 12 packages it is 13.7 MB to download on Windows; Pillow is the largest,
  at 7.3 MB.
  It had security releases in 2026: 68.0 (redirects past a fetcher, CVE-2025-68616), 69.0
  (CSS through presentational hints, CVE-2026-49452) and 70.0 (two options that ignored a
  custom fetcher, CVE-2026-55073; and EPS images handed to Ghostscript,
  GHSA-r543-q48m-4c9j).

## Options

**A. The browser's Print, with better CSS (v1's way)**
- For: nothing new on the server.
- Against: the iPhone's scale, margins and footer stay, and so does the owners' complaint.

**B. WeasyPrint on the server**
- For: one file for every device. The bill stays one Django template with its stylesheet,
  read as it is. Pages are done properly: margins on every page, headings repeated, rows
  never split. The font goes inside the file, cut down to the letters used.
- Against: a system library, Pango, on every machine: one line of packages on Linux, MSYS2
  on Windows. It can read files and the web, so it needs a fetcher of our own. Its security
  releases must be followed. Its CSS is narrower than a browser's: flex for simple rows, and
  grid only in part.

**C. A browser on the server (Gotenberg 9.13.0, or Playwright's PDF)**
- For: exactly a browser's CSS.
- Against: a whole browser on a small server. Gotenberg's image with Chromium is 473 MB
  compressed, and asks for 512 MiB to 1 GiB of memory.

**D. Typst (the `typst` package, 0.15.2)**
- For: no system library, and fast.
- Against: the bill in a second template language, so the screen and the paper would be two
  designs to keep the same.

**E. ReportLab or xhtml2pdf**
- Against: the layout written in Python code, or an older CSS with its own frame rules.

## Decision

Option B.

- **WeasyPrint, its exact version locked** (70.0 now). No wrapper package: one small
  function in `apps/billing/` makes the PDF, so the fetcher stays ours.
- **One sheet.** `_sheet.html` and its stylesheet are the bill on the screen and in the PDF.
  The PDF adds only the rules for paper: A4, 12 mm margins on every page, and nothing
  scaled. Printing the bill page from a browser reads the same rules.
- **The bill's font: three files made from Carlito 1.104** (SIL Open Font Licence 1.1, from
  Google's fonts repository): regular, bold and bold italic, in WOFF2, 80,160 bytes in all.
  They hold the printable ASCII and Latin-1 letters, the rupee sign, and the quotes, dashes,
  bullet and ellipsis people type. Carlito's licence keeps the name Carlito for the
  original, so these files are named Bill Sans, and they keep Carlito's copyright and
  licence, with `OFL.txt` beside them. The bill page loads them too, so the screen shows
  what prints. A test holds each file's SHA-256, beside htmx's and Anek Malayalam's.
- **A fetcher of our own.** It gives the PDF only our own static files and the branch's
  logo, and refuses any other address: no file path, no web address, no data address. No
  address is passed to WeasyPrint's own options.
- **No Ghostscript on any server**, and the logo is only a PNG or a JPEG, which Pillow opens
  for those two formats only (Workshop profile).
- **Pango on every machine.** On Linux: `libpango-1.0-0 libpangoft2-1.0-0
  libharfbuzz-subset0`, in CI's test jobs and in the Dockerfile (Phase 7). On Windows:
  MSYS2's `mingw-w64-ucrt-x86_64-pango`, found through `WEASYPRINT_DLL_DIRECTORIES` in
  `.env`. The README says how.
- **WeasyPrint is imported only when a PDF is made,** so a process that makes none, like a
  migration check, needs no Pango and no more memory.
- **One set of fonts is kept for the process,** so a font file is unpacked once, not for
  every PDF, and one PDF is made at a time in a process, because a set of fonts is not
  shared safely.
- **A security release is taken within a week.**

## Consequences

- Every phone and laptop gets the same file, and the owners' complaint goes.
- A PDF takes about half a second. A server process that makes PDFs holds about 44 MB more
  for WeasyPrint, and up to 57 MB more while it makes one, as measured on Windows. Its first
  PDF is slower, because it loads WeasyPrint and the fonts: if that is slow on the server
  too, the server can load them as it starts, in `wsgi.py`, which a command never reads. The
  load test on staging (Phase 7) measures it.
- A new machine needs Pango before the PDF's tests run, and CI installs it.
- The bill page loads 80,160 bytes more on a first visit, its font. The new job card page
  does not load it.
- A PDF is made each time it is asked for, so it needs no file storage.
- A letter the bill's font does not hold, like a Malayalam letter in a name, is drawn in a
  font of the server's, or not at all. Malayalam on paper needs its own font file
  (ADR-0015).
- The same path serves every printed paper later: estimates, every bill of a car, the shop
  statement.
- WeasyPrint must be watched: three security releases in 2026.
