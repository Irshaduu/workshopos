# Plan

What we build, in what order, and where we are.
How we work: `CONTRIBUTING.md`. Structure: `docs/ARCHITECTURE.md`.
Modules: `docs/MODULES.md`. Design: `docs/DESIGN.md`. Why: `docs/adr/`.

**Now:** Phase 6, the go-live modules: the live board is built, with a car on hold and its
search; every built screen has our own look (ADR-0036), in flat warm tints (ADR-0045); a laptop
with a mouse has the sidebar; the job card's head is one row, with its menu, and the card shows
its hold and copies its VIN; and a car whose work is done goes to the Completed list, from the
board or from its job card, where it waits for its bill. The bill prints as one PDF made by the
server, on the branch's own letterhead, which an owner fills in on the Workshop profile. An
owner's New code asks who the code is for, and makes that code's own login (ADR-0041). Paid
bills has its period filter, its search and the owners' figures, and the discount audit lists
the large discounts. Each job has a Done tick, so a bill lists only done jobs (ADR-0042). A
visit where someone looked at the car, and the customer pays nothing, ends as No charge, from
the job card's menu. The jobs a visit left not done show on the car's next job card, and on the
Follow-up list until it comes back. A bill settled by mistake is cancelled: it keeps its number,
counts in nothing, and its job card is settled again with a new one; every report reads the one
sales register (ADR-0043). A settled bill keeps its own lines and its total, which nothing
changes, and a settle compares all that it showed (ADR-0050).
The spare shops are built, on one set of shop records for every kind
of shop (ADR-0044): each part bought from them, Parts in hand, what is to pay, the payments and
discounts, Cash purchase, for a part paid on the spot at any shop, and a shop's statement, one
plain PDF for a cross-check. The stock has its products, with how many there are, Low stock and
the count (ADR-0046), and the stock shops, on the same shop records: a purchase is typed from the
shop's bill, and puts its goods on the shelf and its total in what is to pay. Each purchase has its
paid mark, and a stock shop has the same plain statement. Each product has its cost per unit, the
average of what was really paid, and its selling price, with what is left on each one and a mark when
its cost went up. The screens of the stock and the shops were then looked at again one by one, and
made clearer: one look for every form, the stock's own pages, paying a shop, and New purchase, with
its rows, its one date and what else its bill prints (ADR-0049). The boxes of a product's category, a
concern, a job and a part offer their names in our own list under them, from one ready list and from
the workshop's own words, and a part or a job with a word that nobody knows has a small mark. Each
job has an amount of its own, or is put off for later; the job card's foot has its total for the call
with the customer, which follows what is typed; and a bill is settled only when each done job has its
amount (ADR-0051). The parts on the job card, and on its bill, are in progress (ADR-0052): each
workshop has its own spare parts markup, which its owner types on the page Settings. Next come the
spare parts themselves. The read-only Job card view comes after go-live, with Car profiles, and the
Live report with Overview.
**Alongside:** the client agreement, needed before go-live, not before code.

Marks: `[x]` done, `[~]` in progress, `[ ]` to do

---

## Goal

- Rebuild the workshop management system (the previous version, **v1**, once
  called "WorkshopOS Titan") as **v2**: a clean, tested, SaaS-ready product.
- The first client goes live on it first.
- Other workshops can join the same system later.
- Built in small, reviewed, documented steps.

## Decided

- **One codebase, tenant-ready from the first commit.** (ADR-0003)
- **Fresh repository. v1 frozen at tag `titan-final`**, used as the
  specification, not as a code template. (ADR-0002)
- **Branches inside a workshop; customers and vehicles shared by its
  branches.** (ADR-0006)
- **One workshop by default, however many places it has.** A second workshop
  only when a wall is truly needed, by law or by choice. (ADR-0028)
- **Two kinds of account: workshop members and platform staff.** (ADR-0007)
- **No passwords for workshop people.** Owners use their email and a code;
  every other role signs in with a device code made by an owner. (ADR-0027)
- **Modules can be switched on or off per workshop.** Off hides, never
  deletes. (ADR-0011)
- **SaaS business features are planned now and built when a second workshop
  wants the system.** The list is in `docs/MODULES.md`. (ADR-0004)
- **v2 is its own product.** Code does not wait for the client's signature;
  the agreement is needed before go-live.
- **Go live with the daily-work modules** (marked Go-live in
  `docs/MODULES.md`). Everything else follows after go-live.
- **Go live complete for daily work.** Extra features and polish wait
  until after go-live; correctness, edge cases and tests never wait.
- **No delivery date until Slice 1 (Phase 5) has been timed.**
- **GST is printed only for a workshop with a valid GSTIN.** All tax rules
  live in one place.
- **No data migration from v1.** It never went live. The client enters only
  its go-live position: old bills, opening stock, opening balances.

## Lessons from v1

| What happened | Rule now |
|---|---|
| Building began with no plan, module list or UI design | Plan, module list and UI lab before code |
| Every module was built before anything went live | Go live with the daily-work modules first |
| Work began before a written agreement | Agreement before go-live |
| Changes merged with no review step | Every change reviewed and explained before merge |
| Tests run by hand, sometimes only part of them | CI runs every check on every pull request |
| The full test suite took about 50 minutes on the laptop | Fast tests by design; the suite timed, with a limit |
| No JavaScript ever ran under test | Browser tests for the key flows |
| One rule copied into many screens | One implementation per rule |
| CSS and JS written inside templates | Static files, a design system, a strict CSP |
| UI decided screen by screen, often reversed | Prototype in the UI lab first, then build |
| Code assumed a single workshop | Tenant-ready from the first commit |
| One huge instruction file; hand-written counts went stale | Short docs, ADRs, no hand-written counts |
| Work left unmerged; dev database behind migrations | Branch, then pull request, merge, migrate |
| Client names and a phone number inside the repo | No real people or data in the repo |
| Deploy settings lived only in the hosting dashboard | Everything about deploying lives in the repo |
| Stock moved through signals, an invisible flow | Explicit service calls; no business logic in signals |
| A service worker re-sent form POSTs, which some browsers dropped | A service worker never re-sends a POST |
| One thing had two names: a fleet account was `BulkPayer` in the code | One name per thing, from `docs/GLOSSARY.md` |
| Back, after signing out on a shared laptop, showed a customer's bill again | A signed-in page is never kept by the browser |

---

## Phases

| # | Phase | Status |
|---|---|---|
| 0 | Plan and v1 freeze | `[x]` |
| 1 | Foundation | `[x]` |
| 2 | Understand v1 | `[x]` |
| 3 | Design system (UI lab) | `[x]` |
| 4 | Core architecture | `[x]` |
| 5 | Slice 1, timed | `[x]` |
| 6 | Go-live modules | `[~]` |
| 7 | Ready to run live | `[ ]` |
| 8 | Staging trial, go-live, close watch | `[ ]` |
| 9 | After go-live: remaining modules, GST, WhatsApp | `[ ]` |
| 10 | Running it | `[ ]` |
| Later | SaaS business features | `[ ]` |

**At the end of each phase:** each CI time limit is checked again from its runs
since (ADR-0033, ADR-0035); the new job card page's time on a slow phone is
written in `docs/DESIGN.md`; and the delivery range is checked again (kept
privately, outside this repo).

### Alongside: the client

- [ ] Agreement signed, before go-live (the checklist is kept privately,
      outside this repo)
- [ ] Go-live marks in `docs/MODULES.md` confirmed
- [ ] A lab picture of the owners' Overview shown with those marks: on day
      one, or after go-live as planned
- [ ] Keep / simplify / drop for each v1 section
- [ ] GST: a valid registration and the accountant's details (moves GST
      before go-live if it is legally due first)

### Phase 0: Plan and v1 freeze

v1 frozen at the tag `titan-final` and moved to `../v1/`; this repository, its plan
documents and the module list (`docs/MODULES.md`). Its decisions: ADR-0001 to ADR-0004,
ADR-0006 and ADR-0007.

### Phase 1: Foundation

The Django project, with its code checks, tests, CI, settings from the environment and
the health check; `main` protected, with the pull request template. Its decisions:
ADR-0009 to ADR-0016, and ADR-0019, which replaced ADR-0012.

### Phase 2: Understand v1

v1 mapped: every Django layer, how one request flows through it, and how it runs on a
server. What it leaves behind is in `docs/ARCHITECTURE.md` (Where each v1 area goes). Each
fix of v1 is a task in the phase that makes it, and each section lists its rules in its
own loop (`docs/rules/`).

### Phase 3: Design system (UI lab)

The design system: the tokens (`static/css/tokens.css`), the components, the screen
states and the icons, JavaScript unit tests, and the three signature screens in the UI
lab, checked at phone, tablet and laptop widths and against WCAG 2.2 AA. Its decisions:
ADR-0017, ADR-0018 and ADR-0020; how screens look and behave: `docs/DESIGN.md`.

### Phase 4: Core architecture

What every app stands on: the apps and their layers, UUID7 keys, tenancy with its leak
test and the workshop's status, members, per-workshop settings, translation and safe
defaults. Its decisions: ADR-0005 and ADR-0021 to ADR-0024; how it fits together:
`docs/ARCHITECTURE.md`.

### Phase 5: Slice 1, timed

One car from sign-in to a settled bill, end to end, with tests, and timed: Sign-in, Roles,
the Staff list, the money base, the job card, Known plate, Settle bill, Linked devices and
the browser tests, each with the base it stands on. Its decisions: ADR-0025 to ADR-0033;
its rules: `docs/rules/`.

### Phase 6: Go-live modules

Every module marked Go-live in `docs/MODULES.md`, each through the loop in
`CONTRIBUTING.md`. Suggested order (the final order is agreed with the client):

- [x] Our own look on every built screen, and its heading font (ADR-0036,
      ADR-0037)
- [x] The sidebar in place of the tab bar, on a laptop with a mouse
- [x] The flat warm tints on every built screen, before the first shop screen
      (ADR-0045)
- [x] The rest of the job card and the floor: live board, completed list,
      and on the job card its hold and Copy VIN, with their steps in the
      history: on hold and back, and completed and back; a delivered step
      only if the client asks (v1 had none)
- [x] The rule for rounding money, half up (ADR-0029), built with a shop
      part's amount, its quantity times its price per unit
- [x] The rest of billing: printed bill, pending and paid bills (from the first, plain Paid
      bills of SETTLE-53), discount audit
  - built: the printed bill as one PDF made by the server, the same on
    every device (ADR-0039)
  - built: the Workshop profile, an owner's page of each branch's
    letterhead: its logo, address, phone, email and contact, each save kept,
    the logo in the database; a settled bill prints the letterhead it was
    settled with (ADR-0040)
  - built: Paid bills in full, with its search, pages of 45 and, for owners,
    the period's total, discount and net; its pending bills are the Completed
    list (`docs/rules/paid-bills.md`)
  - built: one period filter for every page that filters by date, first on
    Paid bills (`docs/rules/period.md`)
  - built: the discount audit, the bills above the workshop's own large
    discount line, for owners
  - built: a Done tick on each job, so a bill lists only done jobs, and the
    job card's lists named Car Concerns and Jobs (ADR-0042)
  - built: internal jobs (own car, demo car, free redo) and free checks take
    no customer payment: they end as No charge, from the job card's menu,
    and an owner may undo it (`docs/rules/no-charge.md`); any money from a
    customer is a sale and gets a proper bill
  - built: Follow-up: the jobs a visit left not done show on the car's next
    job card, and on the Follow-up list until it comes back
    (`docs/rules/follow-up.md`)
  - built: cancelling a bill settled by mistake: it keeps its number and
    shows as Cancelled, and the job card is settled again with a new one
    (ADR-0043)
  - built, as a rule: one sales register: every settled sale is in the
    reports and in the accountant's export, and every query on bills says
    which bills it reads (ADR-0043); the export comes with the reports or GST
- [x] Spare shops, Parts in hand and payments, with the discount, Cash purchase
      and the statement: one set of shop records for every kind of shop, and
      one record for a shop part (ADR-0044, `docs/rules/shops.md`)
  - built: the shops: their list, a page for each, New shop, Edit shop, Turn
    off and Turn on
  - built: shop parts: Parts in hand, with Add a part for every role, and a
    part's change and delete for Office and owners; a shop's purchase history
    with its period and its Ordered and Received switch; and what is to pay,
    worked out in one place for the list, the page and Turn off
  - built: payments: Record a payment, with a discount and its question; a
    shop's payments and discounts of a period, each entry deleted with a
    reason; what was paid, and an advance, on the list and the page; and each
    part's paid mark
  - built: Cash purchase, each workshop's ready-made shop for parts paid on the
    spot: a part with a price there is paid as it is saved, and its payment
    follows it
  - built: the statement, for a period of a shop: what was to pay before it, each
    part, payment and discount with what is to pay after it, and what is to pay
    at its end, as one PDF that holds only the two names
- [x] Stock shops, the stock and its cost, on the same shop records (ADR-0046,
      `docs/rules/stock.md`)
  - built: the stock: the products, by category, with how many of each are on
    the shelf, worked out from its stock movements; Low stock; a page for each
    product with all that moved it; and the count, with Count history
  - built: the stock shops, with their list, their pages and their payments, on
    the same records as the spare shops; and their purchases, each typed from
    the shop's bill, with the GST read from its total, its change and its
    delete; and on a product's page the shop its goods came from
  - built: the paid mark of each purchase; one line on the pages of a shop that
    is on both lists, with the two accounts together; and a stock shop's
    statement, each purchase with its goods as its bill has them
  - built: the cost per unit of each product, the average of what was really
    paid, walked from its movements each time it is read; its selling price, with
    what is left on each one; Cost went up, when it is bought dearer and the
    selling price stayed; and what a count found, in rupees
- [x] The stock and the shops made clearer, after a look at each of their screens
  - built: one look for every box to type in, on every form: the rupee sign or the unit
    inside it, a hint under its whole row that keeps every fact, and the box in use a
    little warm (`docs/DESIGN.md`)
  - built: the stock's pages: one oil stays one product, however its grade is spelled; a
    new product's unit is chosen, never guessed; each price says its unit's own word; one
    way to count, from the product's own page; and Cost went up, with what to do first
  - built: paying a shop: what is left is said while a payment is typed, and again in its
    question; a payment and its discount are one entry, with one delete; and a like payment that
    is saved already is named, so one payment typed by two people is seen before it is saved again
  - built: New purchase's rows: every number is typed as the bill prints it (ADR-0047); one price
    for one, with GST, beside the last bill's; the last bill's amount offered on a button; and one
    way for a row with many boxes to swipe on a phone, with a bar that always shows
  - built: New purchase's one date, the bill's own (ADR-0048): goods that a count has already are
    never added to it, because a person says whether they came before it, also when a date is put
    right; a bill that is here already is said as its number is typed; and each question stands at
    its own place, with how many are left over the button
  - built: what else a bill prints under its products, a charge and a discount, typed as printed,
    in boxes that open only when the total asks for them; the page finds how the bill adds up; a
    discount makes that bill's goods cheaper (ADR-0049); and money that is in the account already,
    typed into a bill by mistake, is named
- [x] A settled bill that keeps its own lines and its total, and compares all
      that it showed before it is settled (ADR-0050); a settled job card is
      never changed, so v1's Unlock is not built
- [x] Suggestions as you type, its first part: our own list of names under a
      box, on a product's category, in the place of the browser's own list
      (`docs/rules/names.md`)
- [x] Suggestions as you type, the names of a concern, a job and a part, from a
      ready list and the workshop's own words, so that they are typed in the same
      words from their first day; the ready names on a product's category too; and
      the mark Check spelling
- [ ] Suggestions as you type, a car's brand, model and chassis code, with the
      small Add for a word on no list
- [ ] Brands and models, the page with its one action, Change name
- [x] Job amounts, with Later and the card's total (ADR-0051), in place of the
      one labour charge
- [~] Parts on the job card, and on its bill (ADR-0052, `docs/rules/parts.md`):
      the spare parts markup in Settings; the spare parts, with the history's
      part ordered and received; a part and its shop; the products, taken from
      the shelf; and Parts orders
  - built: Settings, an owner's page of what their workshop does its own way,
    with the spare parts markup, and each change of it kept with why
- [ ] What Office sees, once the shops and parts are built, with an ADR
      first, because it changes ROLE-1 (`docs/MODULES.md`)
- [ ] Cashbook
- [x] Staff logins: New code asks who the code is for, and makes that
      code's own login; a workshop is made with every owner (ADR-0041)
- [ ] The change history screen, alerts and push: the bell comes with
      the first alert, v1's big-discount alert at settle
- [ ] Decide (ADR): how background and scheduled jobs run (backups,
      clean-ups, push), with push, the first one
- [ ] Go-live tools: old bills, opening stock, opening balances, and Cash
      purchase made with the workshop (SHOP-68). The job cards of the cars that
      are there are typed first, or a part is owed twice and a product taken
      twice (`docs/rules/parts.md`)
- [ ] Module switches, if the client does not use a go-live module: the
      on/off choice per workshop, one check for menus, pages and
      assistant tools, the modules each one needs, and "module off" in
      the permission tests (ADR-0011)
- [ ] Last: Cash purchase among the stock shops, for stock paid on the spot
      (STOCK-30), after a new look at its design

### Phase 7: Ready to run live

- [ ] Decide hosting for the client: its own account, or the shared server
- [ ] Decide (ADR): the final product name and its domain; the repository
      can be renamed to match. The address is chosen once, before go-live,
      because sessions and the installed app belong to it (ADR-0027)
- [ ] Staging (fake data) and production
- [ ] Load test on staging with fake workshops, with a long statement's PDF in
      it, a stock shop's, the heavier one (SHOP-88, STOCK-31); the worker count
      and the server size come from it
- [ ] `config/settings/production.py`: hosts and security settings from the
      environment (`wsgi.py` and `asgi.py` already point to it); errors
      written to the console, database connections kept open, and a
      "noindex" header on every answer, as v1's settings do
- [ ] The host's health check gets its answer: its host name allowed
      (Railway calls `/health/` as `healthcheck.railway.app`), and no
      redirect to HTTPS first
- [ ] Decide (ADR): static files with hashed names and compressed pages,
      and how both are served (v1: WhiteNoise and GZipMiddleware, because
      Railway's proxy did not compress); JS imports rewritten too
      (`support_js_module_import_aggregation`); the bill PDF's fetcher reads
      the hashed names too (ADR-0039)
- [ ] The production mailer: a web service, not SMTP (v1: Railway blocks
      SMTP below its Pro plan, so v1 used Resend); the shared settings have
      none. Owners sign in with an emailed code (ADR-0025), so the sending
      domain gets its SPF, DKIM and DMARC records, and a code is tried in
      each owner's own mailbox
- [ ] Deploy configuration in the repo; migrations run before traffic moves
- [ ] Safe-migration rules written down, before the first real data
- [ ] Decide (ADR): one Dockerfile as the deploy recipe, built in CI and used
      by the host; no Docker needed on the laptop (ADR-0019); it installs Pango
      for the bill PDF, and no Ghostscript (ADR-0039)
- [ ] `main` goes to staging automatically; a release tag goes to production, on every server
- [ ] Error tracking (Sentry) and an uptime monitor
- [ ] Logs never contain customer data
- [ ] Security pass before go-live: `manage.py check --deploy` clean in CI,
      the dependency audit also weekly, the admin locked down, the
      superuser's two-factor sign-in (ADR-0007), a review against the
      OWASP Top 10, and a request's size capped at the proxy, because Django
      writes an upload to disk before the logo's 5 MB check (PROFILE-9)
- [ ] Decide a sign-in limit per internet address, once the host's proxy
      is measured; needed before a second workshop shares a server
      (ADR-0025, ADR-0034)
- [ ] Automatic backups, an off-site copy, a test restore
- [ ] `RUNBOOK.md`

### Phase 8: Staging trial, go-live, close watch

- [ ] Agreement signed
- [ ] Trial on staging with the client
- [ ] In the trial, the real users try every go-live screen on their own
      devices (`docs/DESIGN.md`)
- [ ] In the trial, the owners' iPhones and the floor tablet sign in, and
      are still signed in a week later (ADR-0027)
- [ ] In the trial, each go-live screen's size and speed measured on the
      floor tablet; the Slice 1 limit confirmed or changed
- [ ] Short training for each role
- [ ] Go-live checklist; a written rollback plan, practised on staging
- [ ] `CHANGELOG.md`; first release tag
- [ ] Daily error review in the first weeks

### Phase 9: After go-live

- [ ] Every module marked After in `docs/MODULES.md`, through the loop, in
      the order the client needs; Overview is first in line
- [ ] GST details from the client and their accountant: GSTIN (one per
      state, so a branch in another state has its own), HSN/SAC codes,
      rates, tax-invoice format, CGST + SGST or IGST, rounding, credit notes
  - the workshop's GST type, with its start date, sets the final document:
    none gives a plain bill, regular a tax invoice, composition a bill of
    supply (the accountant confirms). Never a choice per customer; old
    bills never change when the type changes.
  - input tax credit tracked from purchase bills
- [ ] WhatsApp: a click-to-chat link, or the official API (per-message cost,
      approved templates, which number sends)
- [ ] Malayalam, when the client wants it: translations, a language choice
      per person, a font check on screens and printed documents (ADR-0015)
- [ ] AI assistant (ADR-0008): first version on fake data, an eval set in CI,
      its log and cost limits, cost per question measured

### Phase 10: Running it

- [ ] Releases: staging first, production outside working hours
- [ ] Release notes in plain words
- [ ] Incident plan: what to do when it is down, and who to tell
- [ ] Monthly: test restore, dependency updates, cost check
- [ ] Client feedback becomes issues

### Later: SaaS business features (ADR-0004)

- [ ] The SaaS modules in `docs/MODULES.md`
- [ ] Own hosting account and domain
- [ ] PostgreSQL row-level security as a second guard, before a second
      workshop's data shares a database (ADR-0023)
- [ ] Pilot workshops before any marketing
- [ ] A "Dedicated" plan for workshops that want their own server
