# Architecture Decision Records

One short file per significant decision: what was decided, why, and what it
costs.

| # | Decision | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-rebuild-in-a-fresh-repository.md) | Rebuild in a fresh repository; v1 frozen as the specification | Accepted |
| [0003](0003-one-codebase-tenant-ready.md) | One codebase, tenant-ready; dedicated or shared deployments | Accepted |
| [0004](0004-saas-features-wait-for-a-second-workshop.md) | SaaS business features wait for a second workshop | Accepted |
| [0005](0005-modular-monolith-layered-apps.md) | Modular monolith: layered apps, services and selectors | Accepted |
| [0006](0006-branches-and-shared-vehicles.md) | Branches inside a workshop; customers and vehicles shared by its branches | Accepted; its full service history line is replaced by 0028 |
| [0007](0007-workshop-members-and-platform-staff.md) | Two kinds of account: workshop members and platform staff | Accepted; its Floor line is replaced by 0026 |
| [0008](0008-ai-assistant-tools-over-tested-functions.md) | AI assistant: tools over tested read-only functions | Proposed |
| [0009](0009-django-6-1-then-6-2-lts.md) | Django 6.1 now, then 6.2 LTS | Accepted |
| [0010](0010-python-3-14-and-uv.md) | Python 3.14, managed with uv | Accepted |
| [0011](0011-module-switches-per-workshop.md) | Module switches per workshop | Accepted |
| [0012](0012-local-postgresql-without-docker.md) | Local PostgreSQL 17, without Docker | Superseded by 0019 |
| [0013](0013-code-checks-and-tests.md) | Code checks and tests: ruff, pre-commit, pytest-django | Accepted |
| [0014](0014-ci-on-github-actions.md) | CI on GitHub Actions | Accepted; its four jobs are five with 0033; PostgreSQL is the machine's own |
| [0015](0015-translatable-text-from-day-one.md) | Translatable text from day one; Malayalam later | Accepted |
| [0016](0016-htmx-for-server-calls.md) | htmx 4 for server calls; small JavaScript modules for the rest | Accepted |
| [0017](0017-plain-css-with-our-own-tokens.md) | Plain CSS with our own tokens; no CSS framework, no build step | Accepted |
| [0018](0018-lucide-icons-kept-in-the-repo.md) | Icons: Lucide, only the icons we use, kept in the repo | Accepted |
| [0019](0019-postgresql-18-on-every-machine.md) | PostgreSQL 18 on every machine; no Docker on the laptop | Accepted |
| [0020](0020-javascript-unit-tests-with-node.md) | JavaScript unit tests with Node's own test runner | Accepted |
| [0021](0021-layer-checks.md) | Layer checks: import-linter for imports, our own test for model links | Accepted |
| [0022](0022-uuid7-primary-keys.md) | Primary keys: UUID7, made by Python, with PostgreSQL as backup | Accepted |
| [0023](0023-tenancy.md) | Tenancy: the workshop passed by hand, links kept inside one workshop | Accepted |
| [0024](0024-per-workshop-settings.md) | Per-workshop settings: each beside the rule that uses it | Accepted; the spare parts markup starts empty, not from v1's value, with 0052 |
| [0025](0025-sign-in.md) | Sign-in: a code by email for owners, a password for Office and Floor | Accepted; its password for Office and Floor is replaced by 0027, its one answer for any email by 0034 |
| [0026](0026-roles.md) | Roles: each app lists its permissions, and every page asks has_perm | Accepted |
| [0027](0027-linked-devices.md) | Linked devices: no passwords for workshop people | Accepted; how a code is made is changed by 0041 |
| [0028](0028-several-places.md) | Several places: one workshop by default | Accepted |
| [0029](0029-money.md) | Money: one column and one box for every amount | Accepted; its line on commas is replaced by 0047 |
| [0030](0030-cars-customers-and-the-job-card.md) | Cars and customers as records, and a job card that keeps its visit | Accepted; a car's customer leaves a cancelled card out (JOB-29); a box of money that moved is refused with 0051, and a part's line has its own branch with 0052 |
| [0031](0031-known-plate.md) | Known plate: which car a plate names, and a save that asks first | Accepted; a plate of today also asks over another VIN, and a card says what to check (KNOWN-13, KNOWN-20) |
| [0032](0032-settle-bill.md) | Settle bill: the bill's shape, and who may date or change money | Accepted; Cancel bill is built with 0043; a settled bill keeps its lines and its total, a settle compares all that it showed, and Change job card is never built, with 0050 |
| [0033](0033-browser-tests.md) | Browser tests: Playwright for Python, in Chrome's and Safari's engines | Accepted; its time limit for Browser tests is replaced by 0035 |
| [0034](0034-sign-in-answers.md) | Sign-in: the email step tells an owner's email from any other | Accepted |
| [0035](0035-browser-time-limits.md) | Browser tests: a time limit on the tests, a loose one on the job | Accepted; its test step's limit has grown by its own rule |
| [0036](0036-our-own-look.md) | Our own look: ink, warm white and gold; v1 sets what a screen holds, not how it looks | Accepted; its two gold lines are one with 0038; its line on v1's layout is replaced by 0045 |
| [0037](0037-anek-malayalam-for-headings.md) | Headings in Anek Malayalam, one font file kept in the repo | Accepted |
| [0038](0038-one-gold-line.md) | The frame: one gold line across the top | Accepted |
| [0039](0039-the-bill-pdf-made-by-the-server.md) | The bill's PDF, made by the server with WeasyPrint | Accepted; every printed paper uses it, from `core` |
| [0040](0040-the-workshop-profile.md) | The Workshop profile: each save kept, its records in workshops, its page in billing | Accepted |
| [0041](0041-every-device-code-makes-its-own-login.md) | Staff logins: every device code makes its own login | Accepted |
| [0042](0042-a-done-tick-on-each-job.md) | A Done tick on each job: only done jobs go on the bill | Accepted; its line that only a done job carries an amount is replaced by 0051 |
| [0043](0043-cancel-bill-and-one-sales-register.md) | Cancel bill, and one sales register | Accepted; a bill keeps its total, Office's cancel asks the bill's day too, and what it left to check, Change job card, is never built, with 0050 |
| [0044](0044-one-set-of-shop-records.md) | One set of shop records, and one record for a shop part | Accepted; the job card's part line has its shape with 0052 |
| [0045](0045-each-lab-starts-from-v1s-layout.md) | Each lab starts from v1's layout, in our look | Accepted |
| [0046](0046-the-purchase-and-the-shelf.md) | Stock: the purchase in suppliers, the shelf in inventory, and a cost worked out from the shelf's own movements | Accepted; goods before their bill wait until a workshop asks (STOCK-20); its line on a movement's day is replaced by 0048, and the one on what goods cost by 0049 |
| [0047](0047-a-number-is-typed-as-the-bill-prints-it.md) | A number is typed as the bill prints it: a comma where it groups, and a quantity's zeros | Accepted |
| [0048](0048-one-date-for-a-purchase.md) | One date for a purchase, its bill's, and where its goods stand on the shelf | Accepted |
| [0049](0049-what-a-shops-bill-has-under-its-products.md) | What a shop's bill has under its products, and what a discount does to a cost | Accepted |
| [0050](0050-a-settled-bill-keeps-its-own-lines.md) | A settled bill keeps its own lines and its total, and a settled job card is never changed | Accepted |
| [0051](0051-an-amount-on-each-job.md) | An amount on each job, and Later for one the customer puts off | Accepted |
| [0052](0052-one-line-for-a-part-on-the-job-card.md) | One line for a part on the job card: a need, a shop part or a product of the shelf | Accepted |

## Rules

- Write one when a choice is hard to undo, or someone would ask "why?".
- Numbered in order, never reused. File name: `NNNN-short-title.md`.
- Status: `Proposed`, then `Accepted`. Later: `Superseded by NNNN`.
- An accepted ADR is never rewritten. Only its status line changes; a new ADR
  carries the new decision.
- Add every new ADR to the table above.

## Template

```markdown
# NNNN: Title

**Status:** Proposed (YYYY-MM-DD)

## Context
What forces the decision. Facts, not opinions.

## Decision
What we will do. Short and concrete.

## Consequences
What gets easier, what gets harder, what it costs.
```
