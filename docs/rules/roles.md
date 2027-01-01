# Rules: roles

The rules of the Roles module (`docs/MODULES.md`), taken from v1 and
checked in v1's code. Why each choice was made: ADR-0026. Words:
`docs/GLOSSARY.md`. The code: `apps/accounts/`, and each app's own list of
permissions.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1,
  changed** (and what changed), or **new** (v2 only).
- Every rule is built in Slice 1, unless it says when.

## The roles

- **ROLE-1** A workshop has three roles: Owner, Office and Floor. They are
  fixed in the code. A workshop never makes its own roles, and never
  changes what a role may do. *v1, changed: v1 kept the roles as database
  groups, and a copied database could leave a group empty.*
- **ROLE-2** Each account has one role, in one workshop, from its
  membership (ADR-0007). A shared login, like the one on the floor tablet,
  is one account with one role. *v1.*
- **ROLE-3** Who did a job comes from the mechanic picked on the job card,
  never from the login, so one shared Floor login works for every
  mechanic. The change history then says only the login's name, like "Floor
  tablet" (SIGN-69). *v1:
  `JobCard.lead_mechanic`. Built with the job card.*
- **ROLE-4** Platform staff and superusers are never members, so no role
  lets them into a workshop's pages. Being staff never means a role. *v1,
  changed: v1's owners were superusers, and a superuser passed every
  check.*
- **ROLE-5** A new role, like a read-only Accountant or a Storekeeper, is
  added by listing what it may do, in the code, without changing any page.
  *New.*

## How a page is guarded

- **ROLE-6** Every page has one mark that names its module and the
  permission it needs, and one check reads both. *New.*
- **ROLE-7** No page, menu, form or template checks a role by its name. It
  asks for a permission, like "see prices". *v1, changed: v1 had three
  checks named after roles (`owner_required`, `office_required`,
  `staff_required`), and its templates asked "is this an Owner?", so a new
  role meant changing pages.*
- **ROLE-8** A page with no mark is refused to everyone, so a forgotten
  mark fails safe. The sign-in steps and signing out name their module
  and need no permission; signing out then asks a member's permission
  itself, so Floor cannot (SIGN-65). *New.*
- **ROLE-9** A visitor who is not signed in goes to the sign-in page, and
  back to the page after (SIGN-38). A signed-in person whose role may not
  open the page gets "Not open to your role" (403), with none of the
  page's data, never the sign-in page. *v1: `_role_required`. v1 first
  sent them to sign in while they were signed in, which looked like being
  signed out.*
- **ROLE-10** A record of another workshop is never found: its page
  answers "Not found" (404), the same as a record that does not exist, so
  it never tells that the record is there. *New (ADR-0023).*
- **ROLE-11** A page may ask what a person may do as often as it likes:
  the role is read once per request, so asking again costs no query. *v1:
  `role_names`. Measured in v1: the job card form asked 19 times, and the
  role question was 32 of its 48 queries, until it was read once.*
- **ROLE-12** What a page lets in and what the screen offers come from one
  answer. A tab, a menu item, a button or a link to a page shows only to
  the roles that page lets in. A door a role can see but not open is worse
  than no door. *v1: "a template gate mirrors its view's check". Before
  that rule, v1's Control Hub showed in the menu to owners only, but Office
  could open it by its address.*
- **ROLE-13** A field a role may not see on any screen is a field it may
  not send from any screen: its form leaves the field out, never hides it.
  *v1: `_floor_locked_data`, after a Floor login sent a price of 1 and
  turned a 5,000 rupee bill into 1 rupee. Built with the first form per
  role (the job card).*

## What each role may do

v1's split, the reference for every module's pages. Each module's loop
checks its own line again, and its pages' marks follow it.

- **ROLE-14** Floor sees the whole floor: every car on the live board,
  with a chip for each mechanic. *v1: `home`. ADR-0007 said "its own
  jobs"; ADR-0026 replaces that line.*
- **ROLE-15** Floor makes and changes job cards, looks up a known plate, puts
  a card on hold, marks it completed, and adds photos. With Parts on the job
  card it also names the parts a car needs, marks one received, and takes
  products from the shelf (PART-31). It may not undo a completion: Office
  does, because an undo can put a second open job card on the floor for one
  plate. *v1: `undo_completed`.*
- **ROLE-16** Floor never sees a price: no cost, selling price, customer price,
  job's amount or total, transport cost, markup or suggested price, on any
  screen. The server keeps to it. *v1: `PRICE_FIELDS`, `spare_price_hint`.*
- **ROLE-17** Floor never sees who the customer is: no name and no phone.
  The job card's note about the car is open to every role. Its box is
  called "Customer & Notes" for Office and Owners, and "Workshop Note" for
  Floor. *v1: `OFFICE_ONLY_CARD_FIELDS`.*
- **ROLE-18** Floor's other pages: the Stock list with Low stock, and a
  product's page, with no price and no shop's name (STOCK-34), both read
  only; Parts in hand, where it adds a part with no price (SHOP-32); and the
  warranty card of a claim Office has started. Floor opens no other page about
  stock, shops or money. *v1. v1, changed: Low Stock was a page of its own
  (STOCK-14). v1's page of what each mechanic used, read only for every role,
  comes early after go-live (decided 2026-12-31).*
- **ROLE-19** Office does the daily work and the money: all that Floor does,
  and also bills and settling, a bill's cancel within the edit window and the
  back-date limit (SETTLE-60), No charge, the Follow-up list, the completed list with its
  undo, the live report, the read-only job card, pending and paid bills, the
  cashbook, salary and advances, estimates, car profiles, warranty claims,
  brands and models, old bills, the stock with its products and counts, stock shops
  with their purchases, and spare shops with Parts in hand and Parts orders
  (PART-28). *v1: `office_required`. v1, changed: v1 had a page for rent
  deposits; each rent payment is a line in the cashbook now.*
- **ROLE-20** Office sees the paid bills of the last 7 days only; owners
  see every bill. The server keeps to it, not a hidden filter. *v1:
  `paid_bills_list`.*
- **ROLE-21** Owners may do everything in the workshop. Only owners open:
  profit and deep analysis, owner withdrawals, the change history, the
  discount audit, opening stock and opening balances, the go-live lock, staff
  logins and the staff list, the workshop's settings (PART-32), deleting a
  salary payment, undoing a No charge (NOCHARGE-11), the alerts, and the
  guide. *v1: `owner_required`. Undoing a No charge is new. v1's owners also
  set the rent, which went with its page (ROLE-19).*
- **ROLE-22** Only owners get alerts, so only owners see the bell. *v1.
  Built with the bell (Phase 6).*

## The tab bar

- **ROLE-23** Every page of the app has one tab bar and one menu, and on a
  laptop with a mouse one sidebar that shows both (ROLE-39). There is never
  a second list of pages: all three read one list
  (`apps/accounts/menu.py`), and a new page goes into the menu, in its
  section. The sign-in steps, the sign-out card and the state pages (not
  allowed, not found, server error) have none of them. *v1, changed: v1 had
  no sidebar.*
- **ROLE-24** Owners and Office have five tabs: the home tab, Completed,
  Live, Alerts (owners only) and Manage. Floor has four: the home tab,
  New, Stock and Menu. *v1, whose Inventory tab is Stock now.*
- **ROLE-25** The home tab is named after the role: Owner, Office or
  Floor. It opens the live board. *v1, changed: v1 named the owner's tab
  "Admin". One name per thing (`docs/GLOSSARY.md`), and "admin" is
  Django's admin, which owners never use.*
- **ROLE-26** Owners and Office have no New tab: they start a job card
  from the New button on the live board. Floor makes most job cards, so
  its New is on the bar. *v1.*
- **ROLE-27** On a phone, 640 pixels wide or less, the same bar sits at
  the bottom, floating, where a thumb reaches. On a tablet and a laptop it
  sits at the top, unless the sidebar takes its place (ROLE-40). *v1.*
- **ROLE-28** Exactly one tab is lit on every page: the page's own tab, or
  Manage (Menu for Floor) for a page reached from the menu. Floor's stock
  pages light Stock, not Menu. In the sidebar, one row is lit
  (ROLE-41). *v1: `ExactlyOneTabIsLitTests`.*
- **ROLE-29** Every tab has its word. On a tablet and a laptop the bell
  shows only its icon, with its name for a screen reader; on a phone it
  shows its word, Alerts. In the sidebar the bell is a row like the others,
  with its word, Alerts, and its count at the row's end. *v1; the sidebar's
  row is new, and built with the bell.*
- **ROLE-30** The bell's count stops at 99+. *v1. Built with the bell
  (Phase 6).*
- **ROLE-31** The bar has no Back button: each page has its own back
  control (`docs/DESIGN.md`). *v1, a decision of 2026-09-05: a sixth tab
  made every tab on a phone 17 percent narrower.*
- **ROLE-32** A tab or a menu item comes with its page. A page that is not
  built yet has neither. *New.*

## The menu

- **ROLE-33** Manage, or Menu for Floor, opens the menu from the right.
  On a phone it covers about 70 percent of the width, so the page still
  shows beside it. A tap beside it, its close button, or the Escape key
  closes it. The sidebar has no Manage or Menu: the menu's parts are always
  open in it (ROLE-39). *v1.*
- **ROLE-34** The menu's head shows who is signed in: their name, and
  their role, like "Owner account". A login with no name of its own shows
  the part of its username after the dot, with a capital, like Floor. A tap
  on it opens Sounds on or off, for this device only, and Sign out; a role
  that may not sign out, like Floor, gets "Only an owner can sign this
  device out." instead (SIGN-65). *v1, changed (ADR-0027).*
- **ROLE-35** Sign out, under who is signed in, opens the confirmation card
  (SIGN-40). It is the app's one Sign out control: in the menu, or in the
  sidebar, never both on one screen. *v1: `LogoutConfirmationTests`.*
- **ROLE-36** For Office and Owners the menu has these sections, in this
  order. In each, the pages opened most come first and the rare ones last. A
  semicolon marks where a thin line splits a section into its smaller groups,
  and there is never a line after a single row.
  - Money: General Cashbook, Paid bills, Discount audit (owners only,
    PAID-16); Salary & Advance, Owner Withdrawals. v1's Pending Bills is
    the Completed tab (PAID-1), and its Deposit & Rent went into the
    Cashbook (ROLE-19)
  - Stock and shops: Spare shops, Parts in hand (SHOP-39), Parts orders
    (PART-28), Stock, Stock shops
  - Records: Follow-up (FOLLOW-12), Car Profiles, Warranty, Estimates; Change
    History, Brands and models, in the place of v1's Master Data (NAME-10), Legacy Data
  - Administration: Staff list (STAFF-26), Logins and devices (SIGN-62),
    Workshop profile (PROFILE-1), Settings (PART-32)
  - Insights: Analysis & Reports
  - Guide: About

  For Floor: Stock and shops, with Parts in hand, then v1's Stock History, the
  page of what each mechanic used, when it is built early after go-live, under a
  name of its own (`docs/GLOSSARY.md`). Each item shows only to the roles its
  page lets in (ROLE-12), so Office never sees the owners' items. *v1, changed:
  v1 had the stock first, with a line under it; parts for cars are bought
  almost every day and the shelf is filled about once a week, so Spare shops
  comes first (decided 2026-12-17). v1's Floor had two sections, Stock and
  Spares; now every role has one, Stock and shops, and Office has Parts in hand
  in its menu too (SHOP-39). Low Stock is a chip of the Stock list (STOCK-14).*
- **ROLE-37** The page you are on is lit in the menu too. *v1.*
- **ROLE-38** The words of a page not built yet are settled in its own
  module's loop, in `docs/GLOSSARY.md` first. Until then the menu keeps
  v1's words. *New.*
- **ROLE-43** In the menu, a row is a button for a thumb: 56 pixels tall,
  its icon on a tile, its words in ink, and an arrow at its end. It answers a
  finger at once, and the page you are on has its gold dot in place of the
  arrow. Rows that do not fit scroll under who is signed in, and a soft shade
  says that more are hidden. In the sidebar, for a mouse, a row stays plain
  and 44 pixels tall. *v1, without its colours (Left out from v1): rows of 50
  pixels read on a phone as a list, not as buttons, so v1 made them 56. Built
  in Phase 6.*

## The sidebar

Built in Phase 6, after Slice 1.

- **ROLE-39** On a laptop with a mouse, the tab bar and the menu are one
  sidebar at the left of every page of the app, 240 pixels wide: who is
  signed in at the top, as in the menu's head (ROLE-34), then the tabs as
  rows, then the menu's sections (ROLE-36), always open. Every role gets it
  there. *New: Office works on a laptop, and most of its pages are in the
  menu. In the sidebar each is one click away, and the page you are on
  always shows.*
- **ROLE-40** The sidebar shows only with a mouse, from 1,232 pixels wide:
  992, where the job card takes its laptop layout, plus the sidebar's 240.
  A narrower window, a tablet and a phone keep the bar and the menu. It
  asks for a mouse, not only a wide screen, because the floor tablet held
  sideways is as wide as a laptop. *New.*
- **ROLE-41** Exactly one row of the sidebar is lit: the menu's lit row
  (ROLE-37), or the bar's lit tab when the page has no row in the menu
  (ROLE-28). *New: in one list, one of Floor's stock pages would otherwise
  light both its own row and Stock.*
- **ROLE-42** When the sidebar's rows are taller than the window, they
  scroll on their own, under who is signed in, and a page opens with its lit
  row in view. *New.*

## Left out from v1

Why each one: ADR-0026.

- Roles as database groups, and owners as superusers: the roles are fixed
  in the code, and platform staff are never members (ROLE-1, ROLE-4).
- The Login tab the bar showed to a visitor who was not signed in: every
  page of the app needs sign-in, and the sign-in steps show no bar.
- A colour for each menu item, and for each role in the menu's head (red
  for an owner, amber for Office): in v2 a colour means a status, never
  decoration (`docs/DESIGN.md`). The shapes stay v1's, in one colour.
- On a phone, the lit tab gliding to the next one, and the faint mark on
  a tapped tab while its page loads: polish, for after go-live if the
  owners miss it. The progress bar at the top already shows that the page
  is on its way (`docs/DESIGN.md`).
