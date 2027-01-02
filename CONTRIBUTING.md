# Contributing

How work is done here.
What is planned: `docs/PLAN.md`. Structure: `docs/ARCHITECTURE.md`. Why: `docs/adr/`.

`ruff`, `pre-commit` and `pytest` are set up (ADR-0013), and CI runs every
check on GitHub (ADR-0014). `pyproject.toml` holds the list of rules `ruff`
checks, each with what it catches: more than ADR-0013's first list.
**`main` is protected:** every change reaches it through a pull request, and
only when CI is green.

---

## The flow

1. A **branch**: `feat/<short-name>`, `fix/...`, `docs/...`, `refactor/...`, `chore/...`.
2. **Small commits**, each with its tests.
3. A **pull request** into `main`. Its template says why and what changed,
   and carries the definition of done. CI must pass. Base work, which later
   pages stand on, gets its own pull request, just before the page that first
   uses it.
4. **Rebase and merge**: each commit lands on `main` with its own checked
   message, in a straight line, and the branch is deleted. Staging deploys.
   A **release tag** deploys to production, on every server.
5. On the laptop: `git switch main`, then `git pull`.

An **issue** is only for a bug that has to wait. The pull request that fixes
it says `Fixes #N`, which closes the issue. A client's request is never an
issue, because issues are public: its accepted part goes into
`docs/MODULES.md` in plain words, with no client details, so its section
reads it first.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/):
`type(scope): summary`, for example `feat(jobs): settle a bill`

- Types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `ci`
- Summary: present tense, 72 characters or fewer
- Body: **why**, not what. The diff already shows what.

---

## Building a section: the loop

1. **Rules:** list the section's rules from v1 into `docs/rules/<section>.md`,
   each with an ID, and its words into `docs/GLOSSARY.md`.
2. **UI lab:** prototype the designs below; compare them on phone, tablet
   and laptop; choose.
3. **Plan:** a short written plan: models, screens, tests. Approved before code.
4. **Build:** small commits on a branch, tests in the same commit.
5. **Explain:** every commit is explained and understood before merge.
6. **Check:** CI green; clicked through in a browser; behaviour matches v1.
7. **Merge:** rule catalogue updated; an ADR if a decision was made.
8. **Sign-off:** the client checks it on staging, before a release tag
   takes it to production. A section built before staging exists is
   signed off in the staging trial (Phase 8).

## UI lab

- Lives in `design/lab/<section>/`. **Never imported by the app.**
- Uses the real design tokens and the same fake data, and follows
  `docs/DESIGN.md`.
- The design system is the first prototype, before any section.
- **v1 says what a screen holds and does** (its contents and its rules, in
  `docs/rules/`), **and its layout is where the lab starts** (ADR-0045). The
  proposal keeps v1's layout in our look, and changes it only where it is
  crowded, breaks a rule or fails a measure, naming each change and why.
  **v1's look does not come back:** its blue, its gradients, its dark
  blocks and emoji (ADR-0036); its red for money still to pay returns in our
  colours (ADR-0045).
- **A big choice** (a main screen) gets one proposed design in our look
  (`docs/DESIGN.md`), from v1's layout, or from its rules when v1 had no such
  screen, with the reason it is recommended. A second design is made only when
  the developer asks for one; then one is chosen, or parts of both are
  combined.
- **An owner's own choice in v1 stays,** like no lift on a board card: a
  choice the owners made on purpose is a rule of its section.
- Screenshots of v1 with fake data show what each screen holds, and stay
  out of git.
- **A small choice** (one colour, one space) gets one version, changed if
  needed.
- After each decision the other designs are **deleted**. The chosen one stays
  in the lab as the reference until its screen is built, then it is deleted
  too. One screenshot and one line of reasoning stay in `docs/design/`.
- One page stays: `design/lab/system/`, every token and component in every
  state, the reference to check before writing a screen (ADR-0017).

---

## Code rules

- **One implementation per rule.** Search before writing anything new.
- **One name per thing** (`docs/GLOSSARY.md`). The word on screen is the
  name in models, functions, files, URLs and docs. A new word goes in the
  glossary first.
- **Extract on the second use**, never before. No abstraction for one caller.
- **Code goes where `docs/ARCHITECTURE.md` says.** Views thin; rules in
  `services.py` (changes) and `selectors.py` (reads).
- **Every business model builds on `WorkshopModel`**
  (`apps/workshops/models.py`), so each record belongs to one workshop
  (ADR-0023). A model left out is listed, with why, in
  `tests/test_tenancy.py`.
- **No query without its workshop.** A selector or service takes the
  workshop as its first argument, and its queries start with
  `Model.objects.for_workshop(workshop)`. Never a hidden current workshop. A
  query that truly cannot start there says why on the line above
  (`# not for_workshop: ...`). A test reads every query in `apps/`, and
  Django's shortcuts that query by themselves (`tests/test_queries.py`).
- **A query on a record with a branch asks for the branch too:**
  `.for_workshop(workshop).for_branch(branch)`, with the page's
  `request.branch` (ADR-0028). One that truly spans branches says why
  (`# not for_branch: ...`). The same test reads them.
- **A query on bills, their lines or their payments says which bills it reads:**
  `.not_cancelled()` for every report, total and list figure, `.cancelled()` for
  only the cancelled ones, or `# with cancelled: ...` and why, on the query's lines
  or the line above (ADR-0043). The same test reads them.
- **Every new business model has a branch link, or a reason.** It builds on
  `BranchModel` (`apps/workshops/models.py`), or sits on the short list in
  `tests/test_tenancy.py` with why (ADR-0028). A test checks every model.
- **A link from one workshop record to another carries `SameWorkshop`**
  (`apps/workshops/constraints.py`), so PostgreSQL refuses a link to another
  workshop's record (ADR-0023). A test walks every link.
- **A form that makes a new record never saves it twice.** The page makes the
  record's key when it opens the form, and puts it in the form's address. On a
  send, it first asks whether that key is saved, and shows the saved record if
  it is, because the form's checks would refuse a repeat. Otherwise its service
  saves with `save_once()` (`apps/workshops/services.py`). A record under a
  parent, like a bill under its job card, names its link, `parent="job_card"`,
  so a key sent for another parent is never taken for its record. A change to a
  saved record runs in one locked transaction that refuses a repeat. A send under a used
  key that holds something else came from an old page, like one brought back by Back: its
  page says it was not saved (`KeyUsed`), never that it was.
- **A form's link field to a workshop record starts empty:**
  `ModelChoiceField(queryset=Model.objects.none())`, and the form's `__init__`
  fills it from `for_workshop()`. A link field Django makes by itself would list
  every workshop's records. A test reads every form (`tests/test_queries.py`).
- **An app imports, and links its models, only to lower layers**
  (ADR-0005). A new app is placed on its floor in `pyproject.toml` in the
  same commit. No generic links (`GenericForeignKey`): PostgreSQL cannot
  guard them. Tests check all three (ADR-0021).
- **Every model builds on `core`'s base model** (`apps/core/models.py`), so
  its key is a UUID7 that exists before saving (ADR-0022). To know if a
  record is saved, ask Django's `_state.adding`, never "is the key empty?".
  A test checks every model. A model left out, like `Device`, Django's own
  session row, which Django saves by the session's key (ADR-0027), is listed
  with why in `tests/test_primary_keys.py`.
- **A code a person types never appears in a log, an error report or a web
  address.** It travels only in a POST body, its view hides the box from error
  reports (`sensitive_post_parameters`), and only its hash is kept (SIGN-60).
- **A paper that leaves the workshop has a rule for what it never prints.** The bill goes to the
  customer, a statement to the shop. Each lists it (PRINT-16, SHOP-80), and a test fills each thing
  on the list with a marked value and finds none of them on the paper. A note a person typed for
  the workshop never prints, because it can hold a name or a plate.
- **Every page needs sign-in.** A public page is marked
  `@login_not_required`, with a comment saying why. A signed-in page is never
  kept by the browser (`NoStoreMiddleware` in `apps/accounts/middleware.py`).
- **Every page needs a workshop that may work now**, read from
  `request.workshop` (ADR-0023). A page that works without one, like
  signing out, is marked `@workshop_not_required`
  (`apps/accounts/decorators.py`), with a comment saying why.
- **Every page has one mark, written first above its view:**
  `@page(module, permission)` (`apps/accounts/decorators.py`), with its
  module from the module list and the permission it needs (ADR-0026). A
  page that does the work of two sides, like a purchase, names the second
  permission too (`also=`), and needs both. A page with no mark is refused to
  everyone. A public page, and one that works without a workshop, name no
  permission.
- **No page checks a role by its name.** Views and forms ask `has_perm`;
  templates ask `perms`. What a role may do lives in its app's
  `permissions.py`, where each permission names its roles one by one, never
  through a shortcut for every role, so a role added later starts with
  none. A test scans every view, form and template.
- **A page that only shows and a page that saves ask for different
  permissions.** A showing permission starts with `see_` or `open_`, and its
  page answers only a GET, so a read-only role added later can never save
  (ROLE-5). What saves shows only to a role that may save. A test sends a POST
  to every showing page.
- **A form holds only what its role may change.** A field a role may not
  change is left out of its form, never hidden. Roles that may change different
  fields get different forms, chosen by a permission (ROLE-13). A test reads
  every form.
- **A save changes only what the person changed.** A form on a record people share keeps
  each box's opening value (`show_hidden_initial`), and its service applies only
  `changed_data`, in one locked transaction (ADR-0030). A change to money is the one
  exception: it is refused whole when its record changed since the box opened (below). On an
  open job card only the box of money that moved is refused, beside it, with what it holds now
  (JOB-79, ADR-0051).
- **A row of a job card builds on `WorkshopModel`, with `SameWorkshop` on its link.** It
  reaches its branch through its card, and sits on the short list in
  `tests/test_tenancy.py` (ADR-0030). A part's line is the exception: it builds on
  `BranchModel`, with `SameBranch` on each link, because a shop part and a stock movement have
  a branch of their own (ADR-0052).
- **A page reached from the tab bar or the menu adds its line in
  `apps/accounts/menu.py`**, in the same pull request. A page that is not
  built has no line (ROLE-32).
- **Money is `Decimal`, never `float`.** Dates use `timezone.localdate()`;
  ruff stops `date.today()` and `datetime.now()`.
- **Every money column is a `MoneyField`** (`apps/core/money.py`, ADR-0029), with
  its check in `Meta`: `Q(amount__gt=0)` for money that moved, and
  `Q(amount__gte=0)` with `allow_zero=True` for a charge. A test walks every
  column (`tests/test_money.py`).
- **Every day a person types goes through `wrong_day()`** (`apps/core/days.py`): never in
  the future, nor before the year 2000, because a date box takes a year typed as 26 as
  0026. Its box has `autocomplete="off"`, or Back to a page fills in the day of the paper
  before, in silence. A test reads every form (`tests/test_money.py`).
- **A money date goes through `money_date_problem()`** (`apps/audit/selectors.py`), which
  asks that too, and lets Office go no further back than the workshop's back-date limit
  (docs/rules/change-history.md). Its date box shows `earliest_money_date()`, but only
  the server decides. Its form builds on `OpensOnToday` (`apps/core/forms.py`), and its page sends
  the day it calls today (`{% page_today %}`, which the chip that says Today has in it), so a page
  left open past midnight never files money under the day before (CHANGE-20).
- **A change to money after it was recorded asks `money_change_refusal()` first**
  (`apps/audit/selectors.py`), and keeps a Change with `keep_change()`
  (`apps/audit/services.py`) in the same transaction, under the key its box was opened
  with, as every form that makes a record does. Its box keeps what it opened with, and a
  send after someone else changed the record is refused whole, never merged box by box,
  because a person confirms money as a whole (SETTLE-52). A cancelled bill asks the same,
  and keeps no Change: the bill keeps its cancel itself, and never changes again (SETTLE-64,
  ADR-0043). A delete and a bill's cancel ask `money_day_refusal()` too, because money that was
  wrong is typed again on its day (CHANGE-21). A part bought from a shop is a purchase: it keeps
  its Change, and asks nothing first, because no edit window holds it, unless it is at Cash
  purchase (CHANGE-19).
- **A calculation rounds on purpose before it saves.** PostgreSQL rounds a third
  decimal with no error. Saving a plain amount refuses a float or a third decimal,
  but an expression like `F("amount") * Decimal("1.18")` goes straight to PostgreSQL. One
  rule, half up to the paisa: `rounded()` (`apps/core/money.py`), or `Round` in a column
  PostgreSQL works out. A test finds such a money column with no rounding
  (`tests/test_money.py`).
- **A box for a number is a text box with `inputmode`, never `type="number"`:** the
  mouse wheel can change a number box, and it sends an empty value for `2,950`
  (ADR-0029). pre-commit reads every template, and a test reads every form.
- **A number a person types is read in one place,** `apps/core/numbers.py` (ADR-0047):
  as a bill prints it, with a comma only where it groups the digits, so 2,95 is refused and
  never guessed. A new box for a number is a money box or a quantity's, or one that reads what
  was typed with `typed_number()`, like the markup's. No script works
  with the figure typed in one: it may only see whether something is typed, whether it is the
  same text, and whether it is more than 0.
- **A box that offers names as a person types is a `names_box()`** (`apps/core/forms.py`), never the
  browser's own list, a `<datalist>`: a phone shows that above its keyboard, and on an iPhone it can
  hide what is typed (NAME-1, `docs/rules/names.md`). Which names fit has one home,
  `apps/core/names.py`. One thing has one name on a ready list, as a bill prints it, and what else
  people call it stands on the same line (NAME-15). pre-commit reads every template, and a test every
  form and every list.
- **Every amount and date on a screen takes a style from `docs/DESIGN.md`**
  (Numbers and dates). No formatting code of our own.
- **A service that changes money or stock runs in one transaction** and locks
  the rows it reads to decide (`transaction.atomic`, `select_for_update`), in
  the one order of `docs/ARCHITECTURE.md` (Locks), so two saves never wait for
  each other.
- **A locking query joins nothing:** no `select_for_update()` with
  `select_related()`. A save that waited for the lock would get the row as it is
  now beside the linked row as it was, or no row at all when the link changed.
  Read the links after the lock. A test reads every query (`tests/test_queries.py`).
- **A balance or total is worked out from its rows when it is read.** It is
  stored only when measured slowness needs it, with a test that it equals its
  rows. A settled bill's total and its lines are the exception: they are
  written once, as a record of what was agreed, and never change (ADR-0050).
- **A record that is written once and never changes builds on `KeptForGood`**
  (`apps/core/models.py`), and its manager on `KeptForGoodQuerySet`, like a change to money, a
  line of a bill and a letterhead's version, so no code changes or removes one by mistake. A
  test checks every such model.
- **Stock changes only through `inventory`'s services** (ADR-0046), each change one
  stock movement. A purchase's line in `suppliers`, and a job card's shelf part, point
  down to theirs, and write it in the same transaction.
- **Every text a person sees is marked for translation** (ADR-0015):
  `{% translate %}` in templates, `gettext_lazy` in Python.
- **No business logic in signals.**
- **Business records are never in the Django admin.** It holds only the
  setup records listed in `tests/test_safe_defaults.py`, for emergencies
  (ADR-0023). A business record changes only through its service, so the
  audit log and every rule run, and platform staff never read a workshop's
  data (ADR-0007). The test fails for any other model.
- **Let PostgreSQL 18 guard the data** (ADR-0019). Before writing a model or
  a query, check what PostgreSQL 18 and Django can do in the database:
  constraints (unique, check, exclusion), generated fields, database
  defaults, `UUID7`. Use one when it makes the data safer or the code
  simpler, not because it is new. Write it through Django in `models.py`,
  never as a trigger or a stored procedure, so the flow stays visible.
- **No CSS or JS inside templates**: no `style` attribute, inline `<script>`
  or `onclick` in any HTML; scripts come from static files. pre-commit
  checks it.
- **A colour is written only in `static/css/tokens.css`.** Every other file
  uses its token (ADR-0017). pre-commit checks it.
- **A size in px or rem is written only in `static/css/tokens.css`**
  (ADR-0017), except 1px and 2px lines and media query widths. Lab pages
  stay as chosen; when a screen is built, each size takes the nearest
  token, or a new token when the difference shows. pre-commit checks it
  outside `design/lab/`.
- **A finger always gets at least `--tap-min`, whatever size a control looks.** A
  control's least height, or the invisible band of one that looks smaller, is worked
  out from that token (the shared small button, `.btn--small`, has one), so one change
  to `--tap-min` reaches every control. A control taller on purpose, like the sign-in
  page's boxes, has its own token, kept above `--tap-min` (`docs/DESIGN.md`,
  Accessibility).
- **The server decides; JavaScript only shows** (ADR-0016). htmx 4 for
  server calls: mark inherited attributes with `:inherited`, use the htmx 4
  event names, and no `hx-on`, `js:` values or trigger filters. In htmx 4,
  `htmx:after:swap` goes to the element that asked, and `htmx:after:settle` to
  the part of the page that changed. An error answer stays out of a page by one
  setting in `templates/base.html` (`noSwap`). JS modules hold no business rules
  and work out no money.
- **Nothing typed is lost with no internet:** `static/js/busy.js` sends every form that
  saves, after the server answered (`docs/DESIGN.md`, Screen states). A script that sends a
  form calls `requestSubmit()`, never `submit()`, which goes past that, the busy button and
  the boxes' own checks.
- **Delete code; never comment it out.** Git remembers.
- **No dead files, no experiments on `main`.**
- **Every new dependency needs an ADR.**

## Tests

- **Every rule has a test**, named after the rule it protects, and linked to
  its rule ID.
- **Test the invariant, not the implementation.** For example, two screens agree, or a
  total adds up from its own rows.
- **A rule is tested at its service or selector.** A page test checks only
  the page's wiring and who may open it.
- **`transaction=True` only when a test needs a real commit.** It empties
  every table after each test, so it is slow.
- **Factories, not hand-made fixtures.**
- **A test never leans on the day it runs.** Two days ago can be last month, last year or
  another financial year. A test whose rows are some days old asks for all time or uses fixed
  dates, and one that settles a bill today asks the bill for its number.
- **The leak test covers every workshop model by itself**
  (`tests/test_tenancy.py`). Each one needs a factory: `<Model>Factory` in
  its app's `tests/factories.py`.
- **A permission matrix** (`tests/test_permissions.py`): every page, for
  every kind of visitor, with each answer typed by hand, never read from
  the permission lists. A new page adds its row in the same pull request. A
  page with a key in its address also says what its key is, and a record of
  another workshop or another branch is never found.
- **A longer list never means more queries** (`tests/test_query_counts.py`):
  every page says whether it shows rows, and each page that does is opened
  with a few rows and with many. A new page says so in the same pull request.
- **Browser tests** (`tests/e2e/`, ADR-0033) for the key flows only, and only for what a
  browser shows: a script, a card over the page, a second tap. A rule is still tested at
  its service. Each runs in Chrome's and Safari's engines, on its own:
  `uv run pytest tests/e2e --browser chromium --browser webkit`.
- **A browser test never leans on the machine's speed.** A moment that must stay short, like the
  one between two clicks, is the page's own time: `page.clock` holds it, and lets just so much of
  it pass. A fixed wait is only for something that has to be over by then.
- **The new job card's page has a size limit** (`tests/e2e/test_speed.py`). A change that
  passes it makes the page lighter, or raises the limit and says why in its pull request.
- **Every page is measured for accessibility** (`tests/e2e/test_accessibility.py`), in
  Chrome's engine, as every role that may open it, at 320, 375, 768, 1,232 and 1,280 pixels wide.
  Too little contrast, a tap under 44 pixels, a sideways scroll, a figure or a button's words
  broken over two lines, a figure past its tile's edge, a hint under half a row, an id used twice
  or named and not there, or sand off a white card fails it (`docs/DESIGN.md`). It finds a new
  page by itself. What shows only after a tap, like a card over the page, is still measured by
  hand.
- **A JavaScript module's plain functions are tested with Node's own test
  runner**, in `tests/js/` (ADR-0020). No npm and no test library.
- **A failing test means the code regressed.** Fix the code, not the test.

## Docs

- **One fact, one home.** Link; never repeat.
- **A plan task is one line, in the phase that does it.** Its detail lives
  in its home doc.
- **No hand-written counts.** Generate them or leave them out.
- **Docs say what is true now.** History lives in git and in ADRs.
- **An ADR for every decision that is hard to undo.** The format is in
  `docs/adr/README.md`.
- **Re-check a plan when its building starts.** An ADR, plan task or
  design written earlier is checked again against what changed since and
  against the whole system: is there now a simpler, safer or more stable
  way? The check fits the item: one line for a small task, full pros and
  cons for an ADR, a design or a rule. It ends in a decision: keep,
  change or drop. A Proposed ADR is edited; an Accepted one is replaced by
  a new ADR. The aim is the best fit for the whole system now. Scope can
  wait; quality never does: whatever is built gets every rule, edge case
  and test (`docs/PLAN.md`).
- **Plain, natural English** in docs, screens and commit messages. Short
  sentences, everyday words, no em dashes, arrows or decorative symbols.
- **A decision has a date, never a person:** "decided 2026-12-15", or its ADR, not whose idea or
  whose yes it was. A person in a rule is "they". pre-commit checks every file and every commit
  message.
- **Written so another developer could take over.**
- **No client names, customer data or personal details anywhere in the repo.**

---

## Definition of done

The checklist lives in the pull request template
(`.github/pull_request_template.md`), so every pull request carries it.

## Never commit

- `.env` or any secret
- Real customer data, database dumps, backups
- Logs, build output, caches
