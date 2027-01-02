# Modules

What the system does, module by module, and when each one is built.
Order of work: `docs/PLAN.md`. Where the code lives: `docs/ARCHITECTURE.md`.

**When:**
- **Go-live:** needed for daily work on day one
- **After:** built after go-live
- **SaaS:** built when a second workshop wants the system (ADR-0004)

The Go-live marks are a draft until the client confirms them (`docs/PLAN.md`,
"Alongside: the client").

---

## Foundation

| Module | What it does | App | When |
|---|---|---|---|
| Phone, tablet and laptop | Laid out for each device; installs on a phone like an app | `core` | Go-live |
| Sign-in | Owners with a code sent to their email; every other role with a device code made by an owner, with no password (ADR-0027) | `accounts` | Go-live |
| Roles | Owner, Office, Floor; each sees only what it needs, in its own tab bar and menu, which a laptop with a mouse shows as one sidebar (ADR-0007, ADR-0026) | `accounts` | Go-live |
| Staff logins and devices | Staff logins: New code asks who the code is for, a person or a shared device like the floor tablet, and makes that code's own login (ADR-0027, ADR-0041); Link a device, the list of signed-in devices, and Remove. A leaving person's devices are removed, and the login stays for the history: a login that signed in is never deleted. The last owner can never be removed | `accounts` | Go-live |
| Owner alerts | Push alerts to the owners' phones, and an alert feed | `notifications` | Go-live |
| Change history | Every deleted, edited and back-dated entry, month by month | `audit` | Go-live |
| Brands and models | One small page: the workshop's car brands, each with its models and how many cars have them, and one action, Change name. A name that is there already takes the other one's cars, after a question, and the change can be undone. Parts, concerns and jobs have no such page, v1's Master Data: their names come by themselves (Suggestions as you type) | `vehicles` | Go-live |
| Confirmations and sounds | A clear question before anything important; a sound for each result | `core` | Go-live |
| Backups and money checks | Database copies; every typed amount checked before saving | `core` | Go-live |
| System guide and map | A tour of every section | to decide | After |
| Dark mode | A dark look for use at night, chosen per person; only if the client asks | `core` | After |
| **Workshop and branches** (new in v2) | The business and its locations (ADR-0006) | `workshops` | Go-live |
| **Workshop profile** (new in v2) | An owner's page of what each branch prints about itself, its letterhead: the logo, the address, phone and email, and the contact the bill's foot names, used by every printed document. Each save is kept, so a settled bill prints the letterhead it was settled with. The logo is kept in the database. The GSTIN comes with GST invoicing | `workshops`, `billing` | Go-live |
| **Workshop settings** (new in v2) | Discount limit, edit window, back-date limit and the spare parts markup, each beside the rule that uses it (ADR-0024). An owner's page, Settings, starts with the markup alone; the other three join it only if the owners want them there | each app | Go-live |
| **Workshop status** (new in v2) | Active or suspended. A suspended workshop's pages are blocked, except signing out | `workshops` | Go-live |
| **Create a workshop** (new in v2) | One service creates a workshop, its first branch and its owner | `accounts` | Go-live |
| **Platform accounts** (new in v2) | The company's own staff, kept apart from workshop members (ADR-0007) | `accounts` | Go-live |
| **Module switches** (new in v2) | Each workshop turns modules on or off; off hides, never deletes (ADR-0011). Every page names its module from the first page; the switch is built when a module must first be off | `workshops` | Go-live |
| **What Office sees** (new in v2) | An owner's page of switches that hide a few facts from Office, at first customer numbers, shop phone numbers and shop prices, each turned off or on again at any time. Off hides the fact everywhere: on screen, on paper and in what the server sends, and Office cannot type it, so an owner does that work. Each change is kept in the change history. A short list fixed in the code, never a screen for making roles. It changes ROLE-1 (`docs/rules/roles.md`), so it needs an ADR first | `accounts` | Go-live |

## Job cards and the floor

| Module | What it does | App | When |
|---|---|---|---|
| Job card | Car, its concerns (Car Concerns: what the customer says and what a mechanic finds) and its jobs (Jobs: the work needed or done), each with its amount (Job amounts); each job has a Done tick, and only done jobs go on the bill (ADR-0042); a Copy button for the VIN, which copies its 17 characters with no spaces; a car on hold says so, with why and for how long; locked once settled | `jobs` | Go-live |
| Parts on the job card | Two lists of the car's parts, right below its jobs and with no link to a job, as in v1: Spare Parts, bought for this car, and Products, taken from our own shelf (`docs/rules/parts.md`). Floor names a part and how many, with no price; Office and owners add its shop and its prices. From the day a part is ordered its shop is owed, and its two days say Not ordered, On the way or Received, so nobody types a state. A part in hand goes on a car and comes off it with one tap, and nothing moves at its shop. A product is picked from a search, and leaves the shelf with the save. A part the customer brings is on no list: its job's name says so, like Front brake pad replacement (customer's own pads). A part with no price, or not ordered, stops the settle (SETTLE-55). Parts orders, a page for Office and owners, has v1's three lists: not ordered yet, on the way, and received in the last 5 days | `jobs`, `suppliers` | Go-live |
| Job amounts | An amount on each job, typed by Office and owners before the work or after it, never on Floor's page: the quote first, and the charge once the job is done (ADR-0051). The labour charge adds up the done jobs and is never typed, so the two cannot disagree. A job may be 0 when another job's amount covers it, typed on purpose: a done job with no amount stops a settle (SETTLE-55). A job that the customer does not want now is marked Later, and counts in no total. The card shows Office and owners one total, its jobs and its parts: the figure for the call with the customer. A saved price that changes keeps what it was, with who and when, and when two people type one amount, the second is told. Floor cannot remove a job that has an amount, or one that is for later. Extra work, like seized bolts cut and removed, is its own job with its own amount, so the usual job keeps its usual price and the bill shows why. The bill prints only the labour charge, and keeps each job's amount, so a workshop setting can print them when an owner asks | `jobs`, `billing` | Go-live |
| Known plate | A known or old plate fills the car's brand, model, chassis code, VIN and colour, and offers the last customer; a save asks before it uses one car's record for another, and its notice says what it did; an open job card moves to the right car | `jobs` | Go-live |
| Suggestions as you type | A box offers the names that fit, in a list under it, so one thing is written in the same words each time (`docs/rules/names.md`): a product's category, then a concern, a job, a part, and a car's brand, model and chassis code. They come from one ready list for every workshop, which knows the other names people say for a part, and from the workshop's own, its categories and the words that it has used on two job cards, so nobody keeps a list and a slip typed once is offered to nobody. A part or a job with a word that nobody knows has a small mark, Check spelling, which never stops a save | `inventory`, `jobs`, `suppliers`, `vehicles` | Go-live |
| Suggested price and markup | Each workshop has one number of its own, Spare parts markup, typed by an owner in Settings. While Office types what a shop asks, the customer price fills beside it: 3,000 at 40% fills 4,200. Every workshop starts with none, for one that sells at MRP. A product's customer price fills from its selling price (STOCK-50). A price that a person types always wins, a saved one never moves by itself, and one button, Fill empty prices, prices what Floor added | `jobs` | Go-live |
| **Suggested job amounts** (new in v2) | An empty amount box shows, in grey, what the same job came to on the last settled bill of a car of the same model, with its date; a model with no such bill shows nothing. One button, Fill suggested amounts, fills every empty box that has one, and the person checks them by eye and saves. Never filled by itself. A bargain goes into the discount at settle, never into a job's amount, so the last amount stays the usual one | `jobs` | After |
| **Done by** (new in v2) | Each done job keeps the mechanic who did most of it. It fills itself with the lead mechanic when the job is ticked done (ADR-0042), and is changed only when another mechanic did most of the job: a mechanic who only helped, and every helper, is not recorded. A job done before it came shows no name. The car stays under its lead mechanic on the live board and the Live report | `jobs` | After (client confirms) |
| Parts transport | What the workshop itself paid to get a part, to a bus, a courier or an auto, or another cost of it that its shop is not owed. The customer pays it inside the part's price. It counts in what is left on the part and in the profit, and is never owed to the shop and never printed. What a shop adds on its own bill goes into the shop price, because the shop is owed it. Kept on the shop part, because it travels with the part | `suppliers`, `jobs` | Go-live |
| Live board | Every car in the workshop, filtered by mechanic. The cars that can be worked on now come first; the cars on hold sit under one line with their count, each with its reason and how long, like Parts, 8 days. Put On Hold has two rows: Parts, which holds the car at once, and Other, which asks for a note. Owners, Office and Floor may put a car on hold and take it off, as in v1, and starting a concern also takes it off hold. A part that arrives never takes a car off hold: owners or Office decide when its work starts. A mechanic's chip shows that mechanic's own cars, in the same order. The order is new: v1 showed every car in one list | `jobs` | Go-live |
| Live report | For owners and Office: each mechanic's work. Work is counted in mechanics, never in cars: a car on hold is not work. First, the mechanics free now: a mechanic is free when none of their cars can be worked on, and one with no car is free too. Then Parts here: each car on hold for parts that has some of them, like 2 parts here, 3 on the way, counted from its parts and never typed, so owners and Office see which car can start. Then each mechanic's cars: being worked on, can be worked on, and on hold. Floor has no such page: owners and Office assign the cars, and each mechanic sees their own on the live board. Built together with Overview, which shows the same mechanics free now. v1's parts lists come with Parts on the job card, and its Billed but not filled is never built (SETTLE-13) | `reports` | After |
| Job card view | One read-only page for each visit, opened from a car's past visits on Car profiles, and for a read-only role. Built with Car profiles or with the first read-only role, whichever comes first: at go-live nothing leads to it, and the job card itself shows every state | `jobs` | After |
| Completed list | The cars whose work is done, waiting for their bill: Mark Completed takes a car off the live board, every role may press it, and Office and owners may put it back. A tap opens the job card, to fill in what is left, and its menu has the bill | `jobs` | Go-live |
| **Follow-up** (new in v2) | When a car comes back, its new job card shows Office and owners the jobs its last visit left not done, settled or No charge, with that visit's date and number; after a free visit it also offers Add the inspection to this card, and Office types its amount as the owners say. The Follow-up list keeps every car whose last visit left a job not done, oldest first, until the car comes back or someone taps Not coming back, so a customer who calls is answered with what was found in front of Office. No reminders and no messages. Never a debt | `jobs` | Go-live |
| Ready-date estimate | An expected ready date, from parts on the way and each shop's past delivery times; flags parts not ordered yet | `jobs` | After |

## Appointments

| Module | What it does | App | When |
|---|---|---|---|
| Appointments | A day booked for a car to come in, with a time if one was given, and what the customer said. Office and owners book it. Floor sees only today's cars, on the live board, with no name or phone (ROLE-17). It is its own record, never a job card, because a job card is made when the car comes (JOB-24); it makes no customer or car record, and a known plate only fills its boxes. It is Booked, Arrived, Cancelled with a reason, or Did not come. A month calendar shows each day's booked cars, with one soft shade on a day that has some. A past day turns soft red while it still has a Booked one, which is Missed, worked out when the page opens. Under the calendar, every appointment from today on, nearest first. A tap opens its card with the step that is due: Remind on WhatsApp the day before (only if the owners want it), Start job card on the day, then New day or Did not come. When the car comes, its new job card finds the appointment by the plate, takes its concerns and marks it Arrived, in the same save. A car has one booked appointment a day. Booked cars are not the workload, so the booking page also shows the mechanics free today (Live report). The phone follows What Office sees. With the Ready-date estimate, the calendar also shows the parts due each day | `jobs` | After (client confirms) |

## Bills and cash

| Module | What it does | App | When |
|---|---|---|---|
| Printed bill | The server makes one A4 PDF, the same on every phone and laptop, on the workshop's letterhead and named after the car (ADR-0039); Share sends it from a phone or a computer, Download PDF saves it, and WhatsApp opens the customer's chat; a shelf product prints by its category, like Engine oil, never by its brand | `billing` | Go-live |
| Settle bill | Settles only when every price is filled, where 0 typed on purpose counts, and every part is ordered; first shows anything else still unfilled, like no VIN or no mileage; takes what was paid by method, and the rest is the discount, shown before saving; gives the bill its number from the branch's own series; its payments are changed later with a reason, by Office within the edit window and by owners any time, and every change is kept. A bill settled by mistake is cancelled by the same rule, and by Office only while it may still date money on the bill's day: it keeps its number, shows as Cancelled and counts in nothing, and its job card is settled again with the next number. That is the one way to put a settled job card right. A settled bill keeps its own lines and its total, so nothing that changes later on the job card, at a shop or on the shelf changes it (ADR-0050). Every settled bill is in one series, the sales register, which every report reads | `billing` | Go-live |
| **No charge** (new in v2) | A visit where someone looked at the car, and the customer pays nothing, ends as No charge, from the job card's menu, with its reason: a free check, or work that takes no customer payment (own car, demo car, free redo). It shows only when the card comes to 0, so it never sits beside Settle, and a bill of 0 points to it. The card keeps its job card number, gets no bill number and no Bill, and the owners are told of each. Its jobs not done follow the car (Follow-up). Owners may undo it, back to Completed. Cancel stays for a card that should not exist. Never a debt and never a discount | `jobs`, `billing` | Go-live |
| Pending and paid bills | Every bill paid, newest first, with a search; a cancelled bill keeps its place, marked Cancelled. Owners choose a period, Today first, and see its total, discount and net; Office sees the last 7 days. The cars still waiting for their bill are the Completed list, and bills still owed come with Pay later | `billing` | Go-live |
| Discount audit | For owners: the bills settled with a large discount, above the workshop's own line (3,500 unless a workshop chose its own), newest first, each with its share of the bill and who settled it, so a large discount given by mistake is seen | `billing` | Go-live |
| **UPI QR** (new in v2) | A QR on printed papers that a customer scans to pay by UPI, only if the owners ask. It holds no amount, because the discount is agreed at payment | `billing` | After |
| Cashbook | Money in and out by the day it moved; asks before a double count. Rent is typed here too: each payment is one line, on the day the cash leaves, and the month's rent is never typed again on top | `finance` | Go-live |
| Pay later | For a customer who pays part of a bill later. At each payment the rest of that bill is either still owed or the discount, and the person decides; what is still owed shows in a list of the bills still owed. A payment for several bills, like a company's for its cars, is typed bill by bill, by hand, and never split by the system, so each bargain stays on its own bill; the customer's bills still owed are listed with their total, so the figures are in view. Each later payment keeps its own date, so it needs an ADR first (ADR-0032). The bill already keeps its discount as its own amount. It replaces v1's Fleet accounts: a company is a customer with many cars | `billing` | After |

## Spare shops

| Module | What it does | App | When |
|---|---|---|---|
| Spare shop ledgers | Each shop's parts, each a quantity and a shop price per unit, its payments, and what is to pay, worked out from its rows; one set of records and money rules for every kind of shop (ADR-0044). A payment is one sum on a running balance: what is left after it is said while it is typed, one above what is to pay asks first, as an advance, and a like payment that is saved already is named, because two people may type one payment. Payments are deleted with a reason, never changed. A change to a part's price, and a deleted part, are kept in the change history. Cash purchase, a ready-made shop, takes the parts paid on the spot at any shop, and there the payment follows its part (`docs/rules/shops.md`) | `suppliers` | Go-live |
| Parts in hand | Shop parts on no car: bought ahead, or ordered for a car, and put on its job card later. Floor adds a part with no price; Office and owners price it, change it and delete it | `suppliers` | Go-live |
| Shop discounts | A shop's discount, typed in Record a payment with the amount paid or alone, and kept as its own record, so Paid is always cash. It is deleted with the payment it was saved with, as one entry | `suppliers` | Go-live |
| Printed shop statement | One shop's parts, or a stock shop's purchases, with its payments and discounts for a period, from what was to pay before it to what is to pay at its end, as one plain PDF for a cross-check: only the two names, with no letterhead, no plate and no customer | `suppliers` | Go-live |

## Stock shops and stock

| Module | What it does | App | When |
|---|---|---|---|
| Stock shop ledgers | Each stock shop's purchases, payments and what is to pay, the oldest purchase paid first, with the same shop records, money rules and plain statement as a spare shop (ADR-0044). A shop that is on both lists says so on both its pages, with the two accounts together. A Cash purchase of their own, for stock paid on the spot, is built last | `suppliers` | Go-live |
| Shop catalogue | What each shop sells, filled by its own purchases, so nobody keeps a list by hand; which shops sell a product shows on the product's page | `suppliers` | Go-live |
| Purchases of stock | v1's restock bills. A purchase is typed from the shop's bill, each figure as it is printed: its date, each product's quantity and amount, and its total, so the shelf and what is to pay move together. The page says what one of each costs with GST, and marks one far from the last bill's. The page finds by itself how the bill adds up to its total, with its GST; what else the paper prints, like transport or a credit note, is typed only when the total asks for it, as it is printed. It says what was to pay before the bill, and names an old balance or an advance that was typed into it. A bill that is here already is said as soon as its number is typed, and a product that was counted since the bill's day asks whether its goods came before that count, so a bill typed late never adds goods that a count had already (`docs/rules/stock.md`) | `suppliers` | Go-live |
| Stock list and low stock | The products on the shelf by category, how many there are and how many are usually kept; Low stock, at a quarter or less; and a page for each product with all that moved it. Use by car comes with Parts on the job card, and a page of what each mechanic used early after go-live | `inventory` | Go-live |
| **Count** (new in v2) | Office or an owner types how many of a product are really there, on its own page, as the last step, when no bill explains why the shelf and the system differ; with a reason when it differs. Each count is kept, and the owners see every difference | `inventory` | Go-live |
| Stock movement | Stock moves only by a purchase, a count and a job card's part, through explicit service calls, and how many there are is worked out from those movements, never stored (ADR-0046) | `inventory` | Go-live |
| Stock costing | What one of a product costs: the average of what was really paid, walked again from its movements each time, so a bill typed late prices the stock used before it. A cost not known is never shown as 0 | `inventory` | Go-live |
| **Selling price** (new in v2) | What a customer usually pays for one of a product, often the MRP, typed on the product in place of v1's markup box. The product's page shows what is left on each one, and Cost went up marks a product that is bought dearer while its selling price stayed | `inventory` | Go-live |
| **Product search on the job card** (new in v2) | A product is found by its name or its category, and the likely ones come first: those used on this same car before; then, of each category, the ones used most in its last 5 uses on cars like it, with the same chassis code, or with the same brand and model when it has none; then the same in the whole workshop; then the rest, A to Z. So nobody types which cars a product fits, and nothing is hidden. Every typed word counts, in any order. The bill still names the category | `jobs` | Go-live |

## Go-live tools

| Module | What it does | App | When |
|---|---|---|---|
| Old bills | Earlier bills typed in, so each car's history is complete | `onboarding` | Go-live |
| Fill old bills from PDF | The bill's own PDF fills in the form | `onboarding` | Go-live |
| Opening stock and balances | The starting position, locked once it matches the books | `onboarding` | Go-live |

## Staff and owners

| Module | What it does | App | When |
|---|---|---|---|
| Staff list | The people who work in the workshop, with their designation; a job card's lead mechanic is picked from it; someone who leaves is turned off, never deleted | `staff` | Go-live |
| **Attendance** (new in v2) | Each working day, Office or an owner marks every staff member who is turned on: Present, Half day or Absent. The page starts with everyone Present, and its Save button says the day and the count, like Save Friday: 6 present, 1 absent. A working day nobody saved is Not marked, never present: a card lists each one, oldest first, until it is marked or made a paid holiday, and the month's salary cannot be settled while one is left. Today's card shows at the top of the page, never as a pop-up: to Office from 2 pm, to owners from 6 pm. The owners set the weekly off days once, and a change starts on the date they pick. A paid holiday has its name, like Eid ul-Fitr, and nobody loses pay; every other day, an unpaid closure too, is marked as usual. For the salary, Absent is one leave day and Half day half of one. Floor never sees it. A change after saving is kept in the change history. It starts on the 1st of a month, with the old book kept for that first month | `staff` | After |
| **OT** (new in v2) | Extra pay for staying late, or for work on a weekly off or a paid holiday, each with its day, a note and its amount. On the floor tablet, Floor asks for OT with no amount, and sees each request as Waiting, Accepted or Declined. Office or an owner accepts it with the amount, or declines it, and can also add OT directly. Each request shows what that day was, so a wrong one is easy to see. The month's salary cannot be settled while one of its requests waits. It replaces v1's one OT amount typed for the month. It is a new page for Floor, so ROLE-18 (`docs/rules/roles.md`) gets a line when it is built | `staff` | After |
| Monthly salary | Each leave day takes off one day's pay, the salary divided by 30. Leave days come from Attendance and the month's OT from OT, so nothing is counted by hand at month end. The month's advances are taken off. A settled month locks, with its attendance and OT. A staff member who joins or leaves in a month needs a joining date, which the Staff list does not keep yet | `staff` | After |
| Salary advances | Given any day, taken off at settlement | `staff` | After |
| Owner withdrawals | What each owner took, never counted as an expense | `finance` | After |

## Owner analysis

| Module | What it does | App | When |
|---|---|---|---|
| Overview | An owner's first page: cars on the floor, the mechanics free now, money and what needs a look today, each number opening its page. It only reads, with no table of its own. Owners' tabs become Overview, Work (the live board), Completed, Alerts and Manage, and the Live report, built with it, is a tile. First in line after go-live; if the client wants it on day one, it is built last in Phase 6 | `reports` | After |
| Profit | Turnover, expenses and what earned the profit, for any period | `reports` | After |
| Cash and position | Cash in and out; who owes what; stock on the shelf | `reports` | After |
| Deep analysis | Mechanics, parts, stock, cars, shops and more | `reports` | After |
| **Workload ahead** (new in v2) | The coming days for each mechanic, busy or free, and whether a new car can be taken in and when it would be ready. Worked out from the workshop's own history: how long each job took, and each shop's usual days. Built only once that history can back it; until then the Live report shows today | `reports` | After |

## Car records

| Module | What it does | App | When |
|---|---|---|---|
| Car profiles | Visits, billed, paid, still owed; every bill in one PDF; the owners' figures (cost and gross profit) in a closed part that opens with a tap, so the page can be shown to a customer; a Copy button for the VIN; Change plate, with Known plate's rules (`docs/rules/known-plate.md`), which can also take the plate off a car whose number went to another one | `vehicles` | After |
| **Customer profile** (new in v2) | For owners: one customer's cars, visits, billed and discounts, and the first and last visit; the top customers for a period. A customer is a name and a number together (ADR-0030). An owner can join two records of one person, so the page shows them as one person with both numbers; a join changes no visit and no bill, can be undone, and never happens by itself | `vehicles`, `reports` | After |
| Service history sheet | Every visit, and how long each part lasted | `vehicles` | After |
| Service rules and reminders | The workshop's own rules (a service every so many km or days, per model if needed); shows when a service is due | `vehicles` | After |
| Customer consent | Records whether the customer agreed to messages and to AI use | `vehicles` | After |

## More tools

| Module | What it does | App | When |
|---|---|---|---|
| Warranty claims | Claim a failed part from its original bill; track the shop's answer | `jobs` | After |
| Estimates | Quotations on the letterhead, with past prices as a hint | `jobs` | After |
| Photos | Car and part photos from the camera, stored in the cloud; one photo, chosen with a tap, is the car's picture, shown small on its job card and its page | `photos` | After |

## New after go-live

| Module | What it does | App | When |
|---|---|---|---|
| GST invoicing | Tax invoices, only for a workshop with a valid GSTIN | `billing` | After |
| WhatsApp messages | Estimates, bills, "car ready" and service reminders | `notifications` | After |
| Customer history page | A car's service history for its owner, opened from a branded NFC card | `vehicles` | After |
| Mechanic guide | A help page for the floor team | `jobs` | After |
| Branch screens | Switching branch, stock transfers, combined reports, members limited to some branches, and the history switch per branch, when a workshop's second place is real (ADR-0028) | `workshops`, each app | After |

## AI assistant (ADR-0008)

The assistant never calculates. It calls tested, read-only functions and
explains the result in plain words, in English or Malayalam. Every question
is logged, with a limit per question and a monthly limit per workshop.

| Module | What it does | App | When |
|---|---|---|---|
| Owner and office assistant | Answers questions about the workshop's own data; sees only what the role allows | `assistant` | After |
| Customer assistant | On the customer history page: explains one car's service status and offers a booking or a call | `assistant` | After |
| Bill from a photo | A photo of a shop's bill fills a new purchase; Office checks it and saves | `assistant` | After |
| Daily summary | A short daily message for the owners: cars waiting for parts, cash, big discounts | `assistant` | After |
| Voice input | Speak a concern in Malayalam; it fills the line on the job card | `assistant` | After |
| Copy car details for AI | A car's brand, model, chassis code, kilometres, concerns, work done and parts, as text to paste into a person's own AI app, so it costs no AI fee. A fixed list of fields, never name, phone, plate, VIN, price or typed notes; a box shows the text before Copy. Legal advice confirms it is not personal data | `jobs` | After (client confirms) |

---

## SaaS: built when a second workshop wants the system

Everything these modules need in the data is already in **Foundation** above,
so adding them changes no existing table.

| Module | What it does | When |
|---|---|---|
| Self sign-up and trial | A workshop signs up and tries the system | SaaS |
| Subscriptions and payments | Plans, invoices for the subscription, a payment gateway. Paid every month on the start date (start 1 January, next due 1 February); 5 more days with a warning; from the 6th day (6 February) the workshop is blocked until it pays. The details are settled when it is built | SaaS |
| Platform console | The company's view: workshops, plans, payments, suspension | SaaS |
| Support access | Logged, time-limited access to a workshop, with its consent | SaaS |
| Sales and partner accounts | Leads, a demo workshop with fake data, referral tracking | SaaS |
| Plans and limits | Which modules each plan includes; user and branch limits per plan (the switches are in Foundation) | SaaS |
| More roles | Main Manager, Branch Owner, Service Advisor, Floor Supervisor, Parts Manager, a read-only Accountant and a read-only Viewer, each only when a real workshop asks (ADR-0026). Each needs one small migration for the role check and changes no record. A read-only role also needs one check in the guard: any save needs one more permission, which it does not have. A big workshop's teams may keep their data apart, like a purchasing team that never sees customer bills and a sales team that never sees shop bills: a role sees only what its permissions name | SaaS |
| One labour charge | For a workshop that quotes one figure for all the work: one labour box in place of Job amounts, chosen once per workshop. Never a typed labour charge beside job amounts. A job card keeps the way it started with, so the choice never changes an open card or an old bill. Until then, such a workshop types its figure on one job | SaaS |
| Bill designs | A standard bill design for every new workshop, made its own by its logo, details and one colour from a short list; 3 or 4 ready designs only if workshops ask. Never a one-off design for one workshop, and never one a workshop uploads. The first client's design is used only for that client (ADR-0032) | SaaS |
| Several workshops per account | One sign-in for a person who works in more than one workshop, with a workshop picker | SaaS |
| Export and exit | A workshop's data exported, then deleted when it leaves | SaaS |
| Terms and privacy | Terms of service; privacy policy under India's DPDP Act | SaaS |
| Setup wizard and help | First-day setup and help pages | SaaS |
| Old data import | A workshop's old data from Excel, Tally or another system, read into one standard format; checked, shown as a preview, saved as a batch that can be undone (`docs/ARCHITECTURE.md`, open decision 9) | SaaS |
