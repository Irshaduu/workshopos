# 0033: Browser tests: Playwright for Python, in Chrome's and Safari's engines

**Status:** Accepted (2026-12-01). Its time limit for Browser tests is replaced by ADR-0035.

## Context

- v1 had no browser tests: no JavaScript ever ran under test (`docs/PLAN.md`, Lessons).
  Node's unit tests (ADR-0020) test plain functions only.
- Some behaviour exists only in a browser: the busy button that stops a second tap
  (`static/js/busy.js`), the cards over the page (`static/js/dialog.js`), the menu, and the
  known plate's fill on a new job card, with htmx (ADR-0016, ADR-0031).
- The plan asks for browser tests of the key flows, in Chrome's and Safari's engines, in
  their own CI job that `main` requires; a time limit on the test suite; and a stand-in
  speed limit on the job card page (`docs/PLAN.md`, Phase 5; `docs/DESIGN.md`).
- Two engines matter: Safari's, on every iPhone and iPad, and Chrome's, on the Android
  tablets and the office laptop. Nobody at the workshop uses Firefox (`docs/DESIGN.md`).
- Safari itself runs only on Apple's machines. Playwright builds WebKit, Safari's engine,
  for Linux and Windows too. Its docs say these builds come from WebKit's main branch, often
  before Safari has the same changes, and that WebKit on a Mac is the closest to Safari.
- Other tools: Selenium reaches Safari only through Apple's driver, on a Mac. Cypress and
  Playwright for Node come from npm, with a `package.json`, which ADR-0020 kept out, and
  Cypress has no real WebKit.
- Playwright for Python runs inside pytest. pytest-django's live server runs the real site
  in a thread of the test run. What a test saves must be saved for real (the transactional
  database), so the server's thread sees it.
- Playwright supports Windows 11 and Ubuntu 22.04, 24.04 and 26.04 (26.04 since 1.61).
  GitHub's `ubuntu-latest` was Ubuntu 26.04 on 2026-12-01.
- Playwright downloads its browsers from Microsoft's server, and each Playwright version
  names its own builds. Its docs name no checksum for them.
- Measured on 2026-12-01: while a browser is open, Playwright keeps an event loop marked as
  running in the test's thread, and Django refuses every database query there
  (`SynchronousOnlyOperation`), unless `DJANGO_ALLOW_ASYNC_UNSAFE` is set.
- Measured the same day: two taps at one instant prove nothing, because the browser merges
  them into one send. A second tap is a danger only while the first send is on its way. While
  a test holds a send, Playwright finds nothing on the page, and Chrome's engine crashes when
  asked about it; the keyboard and the mouse still work.

## Decision

- **Playwright for Python, with pytest-playwright**, Microsoft's own pytest plugin. Both are
  test-only packages in the uv `dev` group, locked at exact versions, with what they need:
  greenlet, python-slugify and text-unidecode. None is part of the app.
- **Browser tests live in `tests/e2e/` and run on their own:** `uv run pytest tests/e2e`.
  `norecursedirs` keeps that folder out of the normal run, so its `conftest.py` is never
  loaded there.
- **The key flows only, each in both engines:** an owner signs in and out; a code from an
  owner signs in one tablet, and Remove signs it out; a known plate fills a new job card,
  and a plate it does not know takes it back; a bill settles through its check; a second tap
  on Save Job Card, or on Settle bill, sends nothing more.
- **A second send is tried while the first is held**, as on a slow network, so the test
  proves the busy button and not the browser: Enter on the button, which only `busy.js`
  stops, and a tap where it is, which its CSS lets pass through. Without the busy button,
  each sends once more (measured in both engines).
- **Safari's engine runs as an iPhone** (Playwright's iPhone 17), **Chrome's at the office
  laptop's page**, 1,280 x 720.
- **A browser test checks what a person sees and does.** A rule stays tested at its service
  or selector. Its data comes from the factories, and a test that is not about signing in
  starts signed in.
- **`DJANGO_ALLOW_ASYNC_UNSAFE` is set in `tests/e2e/conftest.py` only.** No async code
  runs in a browser test: Playwright's loop waits while the test's code runs, and the server
  answers in its own thread.
- **Its own CI job, Browser tests**, which `main` requires, on Ubuntu 26.04 by name, so a
  move of `ubuntu-latest` cannot break a required job. It downloads the browsers on every
  run, with the system packages they need, and keeps no cache: Playwright's docs say
  restoring one takes about as long as downloading. The traces of failed tests are kept for
  7 days.
- **The stand-in speed limit** is a test on the new job card's page, the heaviest, in
  Chrome's engine: at most 210,000 bytes in 15 files, as the browser gets them from the test
  server, not compressed. Its time on a slow phone (Lighthouse's Slow 4G, and a CPU 4 times
  slower) is measured on the laptop at the end of each phase, and written in
  `docs/DESIGN.md`.
- **Each test job has a time limit** (`timeout-minutes`): about 3 times its slowest run,
  checked again at the end of each phase. Browser tests has a wide one until Slice 1
  closes, when its own runs set it.

## Consequences

- What only a browser shows is tested on every pull request, in both engines that matter.
- Real Safari and real devices stay for the staging trial (Phase 8): Linux's WebKit is
  close to Safari, not the same.
- The browsers are not checked against a hash, so ADR-0014's checksum rule does not reach
  them. They run only in tests, on fake data, never on a server.
- The plugin loads in every pytest run: it added 0.1 to 0.4 seconds to the start of a
  normal run (measured on 2026-12-01).
- A browser test is slow beside a unit test, so only the key flows get one.
- A browser test here cannot prove that Back never shows a signed-in page: with the
  no-store header taken away, Back still showed none in both engines (measured). That rule
  stays tested at the server (`apps/accounts/tests/test_middleware.py`), and is tried on
  real devices in the staging trial.
- Each Playwright version downloads its own browsers: on a laptop once, in CI on every run.
- Playwright, its browsers and the Ubuntu named in CI are updated by hand, together, with
  the monthly updates (Phase 10).
