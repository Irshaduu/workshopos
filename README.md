# WorkshopOS

[![CI](https://github.com/Irshaduu/workshopos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Irshaduu/workshopos/actions/workflows/ci.yml)

**Run a premium car workshop from the phones, tablets and laptops it already has.**

A management system for premium car workshops in India: job cards and bills first,
then parts and stock, supplier accounts, cash, staff pay and owner reports. One
codebase, ready to serve many workshops, each with its own branches.

![A job card, Settle bill's check with its discount, and Logins and devices, on a phone](docs/screens/on-a-phone.jpg)

*A job card, Settle bill's check with its discount, and Logins and devices: screens
from the running app on a phone, with fake data.*

## Built for how a workshop really works

- **The bill and the bargain.** A customer often pays less than the bill. The office
  types what was paid, in cash, UPI, card or bank transfer (one bill can use two), and
  the rest becomes a labelled discount, shown before anything is saved. The total is
  called Net, never Paid ([ADR-0032](docs/adr/0032-settle-bill.md)).
- **Numbers that never skip.** A job card gets its number when it is made, like
  JC-0027. A bill gets its own only when it is final, like INV-26-27-0045, per branch
  and financial year, from a locked counter, so a failed save never leaves a gap
  ([ADR-0030](docs/adr/0030-cars-customers-and-the-job-card.md)).
- **Cars that change plates.** Each car keeps one record and its whole history, found
  by today's plate or an old one. When a VIN is already on another car, the job card
  asks whether it is the same car ([ADR-0031](docs/adr/0031-known-plate.md)).
- **One tablet, many mechanics.** Workshop staff have no passwords. An owner makes a
  one-time code that signs in the floor tablet, and can remove any device later;
  owners sign in with a code sent to their email. After signing out, Back never shows
  a customer's bill again ([ADR-0025](docs/adr/0025-sign-in.md),
  [ADR-0027](docs/adr/0027-linked-devices.md)).
- **Each role sees its own work.** Owner, Office and Floor each get their own tabs,
  menu and forms. A field a role may not change is left out of its form, never just
  hidden ([ADR-0026](docs/adr/0026-roles.md)).
- **Every rupee traced.** A settled bill keeps its own lines, its total, and a frozen
  copy of the customer and the car as printed
  ([ADR-0050](docs/adr/0050-a-settled-bill-keeps-its-own-lines.md)). A later change to
  its money keeps who, when and why, saved in the same transaction. Amounts and dates
  read the Indian way: 1,50,000.00 and 3 Dec 2026 ([ADR-0029](docs/adr/0029-money.md)).

## Built to be trusted

Each point links to the test or the decision behind it.

- **Every page is guarded, and a test proves it.** Each page carries one mark that
  names what it needs, and a page with no mark is refused to everyone. The permission
  matrix finds every page by itself and checks each kind of visitor
  ([tests/test_permissions.py](tests/test_permissions.py)).
- **One workshop never sees another's data.** Every query starts from its workshop, or
  says on the line above why not; a test reads every query in the code, and
  PostgreSQL refuses a link to another workshop's record
  ([tests/test_tenancy.py](tests/test_tenancy.py),
  [tests/test_queries.py](tests/test_queries.py),
  [ADR-0023](docs/adr/0023-tenancy.md)).
- **The layers cannot quietly break.** An app imports, and links its models, only to
  the floors below it, and CI checks both
  ([tests/test_layers.py](tests/test_layers.py),
  [ADR-0021](docs/adr/0021-layer-checks.md)).
- **Money has one column type.** An amount is a `Decimal`, never a float, every save
  checks it, PostgreSQL refuses one below zero too, and a test walks every money column
  ([apps/core/money.py](apps/core/money.py)).
- **A double tap never saves twice.** A new record's key is made when its form opens,
  so PostgreSQL refuses a second copy. Browser tests in Chrome's and Safari's engines
  hold the first send, as a slow network would, and tap again
  ([tests/e2e/](tests/e2e/), [ADR-0033](docs/adr/0033-browser-tests.md)).
- **Every page is measured for accessibility.** As every role, at a phone's, a tablet's
  and a laptop's width: contrast, taps of 44 pixels, no sideways scroll and no id used
  twice ([tests/e2e/test_accessibility.py](tests/e2e/test_accessibility.py)).
- **A longer list never means more queries.** Each page that shows rows is opened with
  a few rows and with many, and both must make the same number of queries
  ([tests/test_query_counts.py](tests/test_query_counts.py)).

## Architecture

One Django project, split into small apps that sit on floors
([docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)). These are the apps built so far:

```text
Business   billing            bills, settling, payments
           jobs               job cards, known plates, the live board
           suppliers          the shops, what is bought from them, paying them
           inventory          the stock: products, how many, what one costs
           vehicles, staff    cars and customers; the staff list
Services   audit              who changed money, when and why
Base       accounts           sign-in, roles, devices
           workshops          each workshop, its branches, saving once
           core               the base model, money, Indian formats, PDFs
```

- An app imports only from the floors below its own, never the same floor or above,
  and its models link the same way. CI fails the build otherwise.
- Every app has the same files: `models.py` for the data, `services.py` for the rules
  that change it, `selectors.py` for the rules that read it, `forms.py`, a thin
  `views.py`, and `permissions.py`.
- No business logic in signals, and no CSS or JavaScript inside templates, so every
  page runs under a strict Content Security Policy.

## Tech stack

| Part | Choice | Decision |
|---|---|---|
| Language and framework | Python 3.14, Django 6.1 | [ADR-0009](docs/adr/0009-django-6-1-then-6-2-lts.md), [ADR-0010](docs/adr/0010-python-3-14-and-uv.md) |
| Database | PostgreSQL 18, UUID7 keys, rules kept by the database itself | [ADR-0019](docs/adr/0019-postgresql-18-on-every-machine.md), [ADR-0022](docs/adr/0022-uuid7-primary-keys.md) |
| Pages | HTML from the server, htmx 4, small JavaScript modules, no build step | [ADR-0016](docs/adr/0016-htmx-for-server-calls.md) |
| Design | Plain CSS with design tokens, Lucide icons kept in the repo | [ADR-0017](docs/adr/0017-plain-css-with-our-own-tokens.md), [ADR-0018](docs/adr/0018-lucide-icons-kept-in-the-repo.md) |
| Printed papers | The bill and a shop's statement, each one A4 PDF made by the server with WeasyPrint, the same on every phone and laptop, with its font inside | [ADR-0039](docs/adr/0039-the-bill-pdf-made-by-the-server.md) |
| Tests | pytest-django, factory-boy, Playwright in two browser engines, Node's own test runner | [ADR-0013](docs/adr/0013-code-checks-and-tests.md), [ADR-0033](docs/adr/0033-browser-tests.md), [ADR-0020](docs/adr/0020-javascript-unit-tests-with-node.md) |
| Code checks | ruff, import-linter, pre-commit | [ADR-0013](docs/adr/0013-code-checks-and-tests.md), [ADR-0021](docs/adr/0021-layer-checks.md) |
| Delivery | uv and its lock file; GitHub Actions with a dependency audit and a secret scan | [ADR-0014](docs/adr/0014-ci-on-github-actions.md) |

## How it is built

- **Rules before code.** Each section starts from the first version's rules, written
  down with IDs in [docs/rules/](docs/rules/). Its screens are designed in the
  [UI lab](design/lab/) first, then a short plan is approved, then the code is written
  with a test named after each rule.
- **Decisions on record.** Every choice that is hard to undo has a decision record,
  with the options weighed ([docs/adr/](docs/adr/README.md)).
- **Nothing reaches `main` unchecked.** Every change is a pull request with its
  [definition of done](.github/pull_request_template.md). GitHub merges it only when
  every check passes: code checks, tests, browser tests, a dependency audit and a
  secret scan.
- **The rules check themselves.** Before every commit, pre-commit refuses a colour or
  a size outside the design tokens, inline CSS or JavaScript, and decorative symbols
  in the writing.
- **Built on lessons.** This is the second version: each lesson from the first became
  a rule here ([Lessons from v1](docs/PLAN.md#lessons-from-v1)).
- **Built with AI coding agents, held to the same rules.** One developer owns the plan,
  the rules, the design and every decision, each written down before the code. AI
  coding agents write much of the code inside those rules. Nothing merges on trust:
  every change passes the same tests and checks, and the developer's own review.

## Status

**In active development.** Working today, end to end: sign-in with codes instead of
passwords, roles, the staff list, the live board, the job card with known plates,
settling and cancelling a bill, its PDF on the workshop's own letterhead, the
shops the workshop buys from, for a car and for the shelf, with what is bought,
what is paid and a statement for a cross-check, and the stock on the shelf, with low
stock, counts, what each product costs and what it is sold for. Next comes the rest of
the daily work, like parts on the job card and the cashbook; then the first workshop
goes live on it. The [plan](docs/PLAN.md) shows every step.

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and PostgreSQL 18
([ADR-0010](docs/adr/0010-python-3-14-and-uv.md),
[ADR-0019](docs/adr/0019-postgresql-18-on-every-machine.md)), and Pango, the system
library the PDFs are drawn with
([ADR-0039](docs/adr/0039-the-bill-pdf-made-by-the-server.md)):

- Debian or Ubuntu: `sudo apt-get install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0`
- Windows: install [MSYS2](https://www.msys2.org/) in its default folder, then
  `C:\msys64\usr\bin\bash.exe -lc "pacman -Syu --noconfirm"` (twice) and
  `C:\msys64\usr\bin\bash.exe -lc "pacman -S --noconfirm mingw-w64-ucrt-x86_64-pango"`,
  and set `WEASYPRINT_DLL_DIRECTORIES` in `.env` (see `.env.example`).

1. `uv sync` installs Python 3.14 and every dependency.
2. Copy `.env.example` to `.env` and fill in the values.
3. Create the PostgreSQL user and database named in `.env`. The user needs
   permission to create databases, for the tests.
4. `uv run python manage.py migrate`
5. `uv run python manage.py runserver`

## Checks and tests

- `uv run pre-commit install` once: the checks then run before every commit.
- `uv run pytest` runs the tests, all but the browser tests.
- `node --test "tests/js/*.test.js"` runs the JavaScript unit tests, with
  Node's own test runner and nothing to install
  ([ADR-0020](docs/adr/0020-javascript-unit-tests-with-node.md)).
- `uv run playwright install chromium webkit` once, then
  `uv run pytest tests/e2e --browser chromium --browser webkit` runs the browser
  tests, in Chrome's and Safari's engines
  ([ADR-0033](docs/adr/0033-browser-tests.md)). Add `--headed --slowmo 500` to
  watch them. The new job card page's time on a slow phone prints as they run.
- `uv run ruff check .` and `uv run ruff format .` check and format by hand.
- `uv run lint-imports` checks by hand that each app imports only from the
  floors below its own; the tests run it too
  ([ADR-0021](docs/adr/0021-layer-checks.md)).
- `uv audit --preview-features audit-command` checks every package in
  `uv.lock` for known security issues.
- CI runs all of these on GitHub, plus a secret scan, on every push to `main`
  and every pull request ([ADR-0014](docs/adr/0014-ci-on-github-actions.md)).
- `/health/` answers 200 when the site and its database work, 503 when the
  database does not answer.

## Documentation

- [Plan](docs/PLAN.md): what is built, in what order, and where we are
- [Modules](docs/MODULES.md): what the system does, and when each part is built
- [Architecture](docs/ARCHITECTURE.md): how the code is organised
- [Design](docs/DESIGN.md): how screens look and behave
- [Glossary](docs/GLOSSARY.md): the one name for each thing
- [Decisions](docs/adr/README.md): why
- [Contributing](CONTRIBUTING.md): how work is done

## License

Proprietary. All rights reserved. The source code is published for viewing
only. See [LICENSE](LICENSE).
