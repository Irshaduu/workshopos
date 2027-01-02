# Architecture

> **Status: Accepted** (ADR-0005, 2026-10-26). Binding: change it only
> through a new ADR.

How the code is organised. What is planned: `docs/PLAN.md`. Why: `docs/adr/`.

---

## What we optimise for

- **Correct money.** Every rupee traceable to the record that moved it.
- **Easy to change.** Every rule has one home, so anyone can say which file to
  change when a rule changes.
- **Safe for many workshops.** No data can cross from one workshop to another.
- **Simple to run.** One application and one database per deployment.

## Deployment model

```
one repository -> CI -> staging -> production servers
                                     ├── dedicated: one workshop, the client's own hosting
                                     └── shared:    many workshops (later)
```

- Same code and same version on every server.
- What differs between servers is configuration (environment variables) or
  per-workshop settings, never code.

---

## Project layout

```
workshopos/
├── apps/              all Django apps (below)
├── config/            settings (base, local, test, production), urls, wsgi, health check
├── templates/         base layouts (base.html, app.html, and paper.html for a PDF), shared components, state pages
├── static/            design system CSS (ADR-0017), icons (ADR-0018), fonts (ADR-0037, ADR-0039), shared JS modules, vendor/htmx (ADR-0016)
├── locale/            translations (Malayalam later, ADR-0015); the folder comes with the first one
├── tests/             project-wide tests (settings, safe defaults, layers, keys, tenancy, queries, query counts, money, printed papers); js/ JavaScript unit tests (ADR-0020); e2e/ browser tests (Playwright, ADR-0033)
├── design/lab/        UI lab prototypes, never imported by the app
├── docs/
├── .github/           CI in workflows/, and the tests' database it starts in actions/
├── pyproject.toml     dependencies, ruff, import-linter and pytest settings
├── uv.lock            exact versions of every dependency
└── manage.py, README.md, CLAUDE.md, CONTRIBUTING.md, LICENSE, .env.example,
    .pre-commit-config.yaml
```

## Apps: small, each answering one question

| App | Holds |
|---|---|
| `core` | shared tools: the base model that gives every model its UUID7 key (ADR-0022), the guard of a record that is kept for good, the stamp of what a page showed, the Indian formats, how a typed number is read (ADR-0047), money with its one rule for rounding and the ways it is paid, a quantity's box and its words, a typed day, dates and the period filter (`docs/rules/period.md`), a list's search, its chips and its pages, a box that offers names, which names fit, what a ready list offers and a workshop's own names (`docs/rules/names.md`), a printed paper's PDF (ADR-0039) and a file's name, what htmx asks for, template helpers like the chip of a money day. No business rules. (Shared UI components live in `templates/components/` and `static/`.) |
| `workshops` | the tenant: the workshop, its branches, the bases of every business model and the link check (ADR-0023, ADR-0028), saving a new record once, each branch's letterhead with its logo (ADR-0040), status, the module list and switches (ADR-0011) |
| `accounts` | users, memberships, roles, platform staff, login security, devices (each browser's session, ADR-0027) |
| `audit` | change history: deleted, edited, back-dated |
| `notifications` | the bell, push alerts, email |
| `photos` | photos of cars and parts: a real link to the job card or the part, and a database check that exactly one is set (v1's shape) |
| `inventory` | products and their categories, the ready list of part names, which the shops and the job card offer too, how many are on the shelf, counts, the cost per unit and the selling price (ADR-0046), opening stock |
| `vehicles` | customers, vehicles, brands and models, vehicle profile |
| `staff` | the staff list, salary, advances |
| `suppliers` | the shops, spare shops and stock shops, as one set of records (ADR-0044): shop parts and Parts in hand, purchases of stock (ADR-0046), payments, discounts, Cash purchase, statements, opening balances |
| `jobs` | job cards, concerns, jobs with their Done tick (ADR-0042) and their amount (ADR-0051), a car's parts with Parts orders and the spare parts markup (ADR-0052), warranty, estimates, known plate, No charge, follow-up |
| `billing` | bills, each settled one with its own lines (ADR-0050), settling and cancelling (ADR-0043), pay later, GST, old bills, printed documents, and the Workshop profile's page (ADR-0040) |
| `finance` | cashbook, owner withdrawals |
| `reports` | profit, cash tracking, deep analysis, dashboard; read-only |
| `assistant` | the AI assistant: tools over read-only selectors (ADR-0008); read-only |
| `onboarding` | go-live import tools; the whole app can be removed once go-live import is done (but see open decision 9) |

An app is created with its first real code: a model, a page or a shared
tool (ADR-0021). No empty apps.

An owner's page about the workshop itself, like the Workshop profile and
Settings, lives in the app that uses what it saves. `workshops` holds no page:
every page needs `accounts`, a floor above it (ADR-0040).

## Layers: who may import whom

```
Top        reports, onboarding, assistant    <- nothing imports these
Business   billing, finance, photos
           jobs
           suppliers
           inventory, vehicles, staff
Services   audit, notifications             <- any business app may call these
Base       accounts
           workshops
           core
```

- An app may import only from apps in **lower rows**, never the same row,
  never above.
- **Model links follow the same rule.** A model links only to its own app's
  models or to lower rows. A link written as text
  (`ForeignKey("billing.Bill")`) needs no import, so import-linter
  cannot see it.
- A lower app never reads an upper one. When it needs data that an upper app
  creates, the upper app's service passes it down.
- CI checks both, so the rule cannot quietly break (ADR-0021):
  `import-linter` reads the imports, and a test walks every model link and
  fails on one that points up, or on a generic link. Both run in
  `tests/test_layers.py`. The row order lives in the `import-linter`
  settings in `pyproject.toml`, so it has one home; a new app is placed
  there in the same commit.

## Inside every app: the same files every time

```
jobs/
├── models.py      the data
├── services.py    rules that CHANGE data (create, settle, cancel)
├── selectors.py   rules that READ data (lists, totals)
├── forms.py       checks what was typed
├── views.py       thin: request -> form -> service -> response
├── permissions.py what each role may do in this app (ADR-0026)
├── modules.py     this app's modules, for the module list (ADR-0011)
├── urls.py
├── admin.py
├── templates/jobs/
├── static/jobs/
└── tests/
```

| You are writing | It goes in |
|---|---|
| a database table | `models.py` |
| anything that creates, changes or deletes data | `services.py` |
| a query for a list, a total or a report | `selectors.py` |
| a check on what a person typed | `forms.py` |
| the handling of a page request | `views.py`, kept thin, each page with its mark (`@page`) |
| what a role may do | `permissions.py`, added to the list in `apps.py` |
| a module of `docs/MODULES.md` | `modules.py`, added to the list in `apps.py` |
| a page address | `urls.py` |
| HTML | `templates/<app>/`; a page of the app extends `app.html` |
| page-specific CSS or JS | `static/<app>/` |
| a component used by several pages | `templates/components/` and `static/` |
| a printed paper | its sheet in `templates/<app>/`, shown on its page and in a PDF template that extends `paper.html`, answered by `pdf_answer()` (`apps/core/pdf.py`) |
| a rule used by many apps (money, dates) | `core` |
| a test | `<app>/tests/` |

- **A file that grows too long is split by what it is about,** and each part keeps the
  layer's name at its end or says what it holds: `suppliers` has `purchase_views.py`
  beside `views.py`, what both share in `shop_pages.py`, and the rules of a purchase that
  only read in `purchase_check.py`, `purchase_foot.py` and `purchase_money.py`. `jobs` has
  Known plate and Follow-up in files of their own, like `follow_up_services.py`, what its
  pages share in `card_pages.py`, the forms of a job card's page, as one set, in
  `card_forms.py`, what its jobs come to in `card_total.py`, and what the page asks as its
  prices are typed in `price_views.py`; and the page Settings in files of its own, like
  `settings_services.py`, with what the markup makes of a price in `markup.py`.
- **No business logic in signals.** Every change happens through an explicit
  service call.
- **No CSS or JS inside templates.** It lives in static files, which allows a
  strict Content-Security-Policy.

---

## Tenancy

How each workshop's data stays its own: ADR-0023.

- `Workshop` and `Branch` live in `workshops`. A workshop is the business; a
  branch is one of its locations (ADR-0006).
- Every business model builds on `WorkshopModel` (`apps/workshops/models.py`):
  a required workshop link, and a unique (workshop, id) pair. Operational
  records (job cards, invoices, stock, cash, staff) build on `BranchModel`,
  which adds a required branch link, so a second place changes no real record
  (ADR-0028). A model with no branch link sits on a short list in
  `tests/test_tenancy.py`, with why. A row of a job card is one: it reaches its
  branch through its card (ADR-0030). A part's line will have its own, because it
  joins a shop part or a stock movement that has one (ADR-0052).
- Customers, vehicles and shops belong to the workshop, so all its branches share them.
- Unique rules include the workshop (e.g. a bill number is unique per branch
  of a workshop).
- **The workshop is passed by hand.** One middleware
  (`apps/accounts/middleware.py`) finds the signed-in account's membership
  once per request and sets `request.membership` and `request.workshop`.
  Every selector and service takes the workshop as its first argument, and
  its queries start with `Model.objects.for_workshop(workshop)`. No hidden
  current workshop.
- **The branch is passed by hand too.** A query on a record with a branch goes
  on to `for_branch(branch)`, with the page's `request.branch`. The middleware
  gets it from `branch_of()` (`apps/accounts/selectors.py`), only when a page
  first asks. Today it is the workshop's first branch; Branch screens change it
  there, and no page changes (ADR-0028).
- **Every page needs a workshop that may work now**, unless it is public, in
  the Django admin, or marked `@workshop_not_required` (like signing out).
  Otherwise the answer is "not allowed" (403).
- **A link stays inside its workshop.** A link to another workshop record
  carries a `SameWorkshop` constraint, so PostgreSQL refuses a link to a
  record of another workshop. A record whose branch is one fact with its
  link's, like a bill and its job card, also carries `SameBranch` (ADR-0032).
- **Whether a workshop may work now** has one home: `may_work()` in
  `apps/workshops/selectors.py`, asked by the middleware.
- **A membership** (`apps/accounts/models.py`) is an account's place in a
  workshop, with its role (ADR-0007). For now an account belongs to one
  workshop, a database rule. A shared login, like one Floor login on the
  workshop tablet, is one account.
- Staff and superusers run the system: they are never members and never get
  a workshop (ADR-0007). The Django admin is not scoped: it is for
  emergencies only.
- **Leak tests:** `tests/test_tenancy.py` checks that every business model
  builds on `WorkshopModel`, and that each one shows a workshop, and a branch,
  only its own records. `tests/test_queries.py` reads every query in `apps/`.
  The permission matrix checks every page: a record of another workshop is
  never found.
- PostgreSQL's row-level security is added as a second guard before a second
  workshop's data shares a database.

## Shared rules

- **Money** (ADR-0029): `Decimal` only, never `float`. Every money column is a
  `MoneyField` (`apps/core/money.py`), with one size: numeric(12, 2). Money that
  moved, like a payment, is above zero. A charge, like a job's amount
  (`allow_zero=True`), may be zero. Nothing is negative. The model refuses a
  wrong amount in plain words; every save of a plain amount runs the same rules,
  even with no `full_clean()`, so PostgreSQL never rounds it silently; and a check
  in the model's `Meta` makes PostgreSQL refuse it too. An amount is typed into its
  column's box, `MoneyFormField`: Django's decimal form field in a text box, which
  takes digits, one point, a minus, and a comma only where a bill prints one (ADR-0047),
  and refuses extra decimals. A form that
  never sent a box is refused, so a saved amount is never wiped. What a person types is
  never rounded, only refused; an amount the system works out, like a quantity times a
  price, is rounded half up to the paisa, by `rounded()` in Python and `Round` in a column
  PostgreSQL works out, and a test holds the two together.
- **Dates:** India time, `timezone.localdate()`, never `date.today()`.
  Screens show Indian dates and numbers (26 Oct 2026, 1,50,000.00) from our
  own formats file (`apps/core/formats/en/formats.py`): Django has none for
  Indian English. Which style goes where: `docs/DESIGN.md`. A day a person types
  goes through `wrong_day()` (`apps/core/days.py`): never in the future, nor in a
  year nobody meant, like 0026. A money date goes through `money_date_problem()`
  (`apps/audit/selectors.py`), which asks the same, and lets Office go no further
  back than the workshop's back-date limit.
- **Saving once:** a form that makes a new record takes the record's key from
  its address, and its service saves with `save_once()`
  (`apps/workshops/services.py`), so a double tap or a slow network never
  saves it twice. A record under a parent also names its parent, so its key
  is never taken for another parent's record. A send under a used key is a
  repeat only when it holds the same thing: anything else came from an old
  page, and is never answered as saved.
- **Saving what changed:** a form on a record people share keeps each box's opening
  value, and its service applies only what this person changed, in one locked
  transaction, so nobody undoes another person's save by accident (ADR-0030). When two
  people change one box the later save wins, but for a box of money, which is refused
  with what it holds now (ADR-0051).
- **Audit:** services call `audit` whenever money is changed or deleted. Each entry, a
  `Change`, keeps a frozen copy of what changed, with who, when and why, and no link to
  the record, so it outlives the record. A service asks `money_change_refusal()`
  (`apps/audit/selectors.py`) first, whether this person may still change it (the edit
  window), and before a delete or a bill's cancel also `money_day_refusal()`, whether they
  could type it again on its day (CHANGE-21). It keeps the entry with `keep_change()`
  (`apps/audit/services.py`) in the same transaction as the change, so one never commits
  without the other. A deleted record's entry keeps its figures with nothing after them,
  marked as a delete (CHANGE-8). A part bought from a shop has no edit window, because
  it is priced and checked days later, unless it was paid on the spot (CHANGE-19).
  Back-dated money keeps nothing extra: its record already keeps the day the money
  moved, and when and by whom it was typed (ADR-0032). A cancelled bill keeps nothing
  extra either: the bill keeps who cancelled it, when and why, and never changes again
  (ADR-0043).
- **The sales register** (ADR-0043): every sale is a settled bill in its branch's one
  series of numbers. Every report, list figure and export reads the bills that are not
  cancelled, through `not_cancelled()`; a query that reads cancelled bills too says why on
  the line above (`# with cancelled: ...`), and `tests/test_queries.py` reads every query.
  A cancelled bill keeps its number, so a branch's numbers have no gaps. The settle also
  writes each bill's own lines and its total, and nothing changes them after it
  (ADR-0050).
- **A yes is about what was seen:** a page that asks a person to confirm money, like the
  settle box, sends back what it showed, in a few figures or as a stamp (`stamp_of()`,
  `apps/core/stamps.py`). When that is no longer so, nothing is saved, and it is asked again
  on what is true now (SETTLE-75, SHOP-52, NOCHARGE-13).
- **Stock** (ADR-0046): the shelf changes only through `inventory`'s services, each
  change one stock movement: Came in, Used or Counted. A purchase's line, and later a
  job card's product, point down to theirs. How many are there and what one costs are
  worked out from the movements each time they are read, never stored.
- **Locks:** a save that locks several rows takes them in one order, so two saves never
  wait for each other: the job card, or a new card's counter; the shops by their keys;
  their parts; the products by their keys; and last the bill, or its counter (ADR-0052). A
  lock joins nothing.
- **Notifications:** services call `notifications`; views never do. Built
  with the first alert.
- **History:** record when things happen. Status changes that matter store
  their time (part ordered and received, work started and fixed, car in,
  completed and delivered), and kilometres are a number at every visit.
  Estimates, reports and the AI assistant are built on this history, which
  cannot be filled in later.
- **Module switches:** each workshop has its modules on or off (ADR-0011).
  Menus, pages and the assistant's tools check this in one place. Off hides
  a module; it never deletes data. Every page and menu item names its
  module from the first page; the switch itself is built when a workshop
  first needs a module off.
- **Roles** (ADR-0026): fixed in the code. Every page's mark names its
  module and the permission it needs, and one check, `may_open()`
  (`apps/accounts/selectors.py`), reads it for every page; the tab bar, the
  menu and the sidebar ask the same check. A page that does the work of two
  sides of the workshop, like a purchase with its goods and its amounts, names
  a permission of each, and needs both. A member's permissions come from
  each app's `permissions.py`, through Django's own `has_perm`.
- **Per-workshop settings** (ADR-0024): each lives beside the rule that
  uses it, in its app's settings model, one row per workshop. No saved row
  means the default in the code. A setting acts at the moment of an
  action, never on saved records. Only an owner changes one, on the page
  Settings, and each change is kept with why (CHANGE-18).

---

## Where each v1 area goes

| v1 area | New app |
|---|---|
| Job cards, concerns, job lines, parts on cards, warranty, estimates, known plate | `jobs` |
| Invoice, settle, printed documents, old bills | `billing` |
| Spare shops, unassigned spares (now Parts in hand), Supplies Shops (now Stock shops), payments, shop discounts, opening balances | `suppliers` |
| Inventory items, categories, stock, costing replay, opening stock, stock history | `inventory` |
| Cashbook, owner withdrawals | `finance` |
| Staff roster, salary and advances | `staff` |
| Car profiles, brands and models, chassis code and VIN | `vehicles` |
| Profit, cash tracking, deep analysis, dashboard, live report | `reports` |
| Deletion, edit and back-dated history | `audit` |
| Notifications, web push, email | `notifications` |
| Photos | `photos` |
| Legacy Data screens, PDF reader, go-live lock | `onboarding` |
| Login, roles, sessions, lockout, Control Hub (password reset left out, ADR-0025) | `accounts` |
| Business constants (discount threshold, edit window, back-date limit, markup) | the app of the rule that uses each (ADR-0024) |
| Bill and job card number series | `billing`, `jobs` |
| `money.py`, `money_dates.py`, base templates, design system | `core`, `templates/`, `static/` |
| About page and system map | feature audit: keep or drop |

**Left behind**, each checked in v1's code; more may show up in each section's loop:
- dormant columns: `JobCard.is_deleted`, `JobCardLabourItem.amount`,
  `CarBrand.logo_image`
- an unused model: `ConsumptionRecord`
- dead templates: `workshop/home.html`, `inventory/home.html`
- dead code: the soft-delete signals in `inventory/signals.py`
- a module left by choice: Fleet accounts (`BulkPayer`, `BulkPaymentHistory`
  and their pages, the old `bulk_payments.html` too). A company is a customer
  with many cars, and Pay later covers a bill paid in parts (`docs/MODULES.md`)
- a page left by choice: the master lists of spare parts and concerns
  (`SparePart`, `ConcernSolution`), with their rename, merge and delete. Names
  come from a ready list and from the job cards themselves, so no list has to be
  cleaned (`docs/rules/names.md`)
- a module left by choice: Deposit & Rent (`RentRate`, `RentDeposit` and their
  page). Each rent payment is a line in the Cashbook, so a sum has one place
  (`docs/MODULES.md`). A month's profit then shows the rent paid in that month,
  where v1 showed the rent due for it

---

## Open decisions: each becomes an ADR

1. Shop parts and the supplier ledger: decided in ADR-0044 (`suppliers` keeps
   one record for a shop part, and the job card's part line points to it,
   ADR-0052; a part in hand is a shop part on no car, a fact the shop part keeps
   itself).
2. Background and scheduled jobs: backups, clean-ups, push.
3. Tenancy enforcement: decided in ADR-0023 (the workshop passed by hand;
   row-level security later).
4. Per-workshop settings: decided in ADR-0024 (each beside the rule that
   uses it).
5. Photo storage: one bucket with a prefix per workshop, or a bucket per
   deployment.
6. AI provider and model for the assistant (ADR-0008).
7. Fleet accounts and the job card: no longer open, because Fleet accounts is
   not rebuilt (Left behind, above).
8. Stock costing and purchases: decided in ADR-0046 (a purchase's line in
   `suppliers` points down to its stock movement in `inventory`, which keeps
   what the goods cost; the cost is walked from the movements, and nothing
   worked out is stored).
9. **Old data from other workshops.** Each workshop's old system has its
   own format. Proposal: one standard import format, with a small reader per
   source (Excel, Tally, another system, the first workshop's PDF bills);
   every import checked, shown as a preview, and saved as one batch that
   can be undone; each row keeps its source reference, so a second run adds
   nothing twice. `onboarding` then stays after go-live, because each new
   workshop imports. Decided with the go-live tools (Phase 6) and the SaaS
   data import.
