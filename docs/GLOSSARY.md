# Glossary

One name for each thing. The word a person reads on screen is the word in
the code (models, functions, files, URLs) and in the docs.

- A new word goes here before it is used anywhere. Each section adds its
  words in step 1 of the loop (`CONTRIBUTING.md`).
- "Never say" holds v1's old names. Use them only to point to a v1 file.

| Say | In code | Never say | Means |
|---|---|---|---|
| Workshop | `Workshop` | | The business that uses the system, with all its branches |
| Branch | `Branch` | | One place where a workshop works. A workshop has one or more |
| Workshop profile | `workshop_profile`, the page `profile/` | settings, company details | An owner's page of what a branch prints about itself: its letterhead |
| Letterhead | `Letterhead`, `letterhead_at()` | header, brand mark | What a branch prints at the top of its papers, the logo or the workshop's name with the address, phone and email, and the contact in a bill's foot. Each save of the Workshop profile keeps a new version, and a settled bill prints the one in force when it was settled |
| Logo | `Letterhead.logo` | brand mark, emblem | The workshop's own picture at the top left of a letterhead, a PNG or a JPEG |
| Contact (on a bill) | `contact_name`, `contact_phone` | | The person a bill's foot names for questions about it, with their phone |
| Workshop-wide | `WORKSHOP_WIDE_MODELS` | | A record that belongs to the whole workshop, not to one branch, like a customer or a car |
| Membership | `Membership` | | An account's place in a workshop, with its role |
| Role | `Role` | group; Admin, for an owner | A member's part in the workshop: Owner, Office or Floor. What each role may do is its permissions |
| Permission | `has_perm()`, `perms`, `permissions.py` | ability, right | One thing a role may do, like see prices or settle a bill. Each app lists its own, with the roles that have each |
| Module | `Module`, `modules.py` | feature | One part of the system, as listed in `docs/MODULES.md`, like Sign-in or Job card |
| Page mark | `@page` | | The line above a page's view that names its module and the permission it needs |
| Tab bar | `tab_bar` | nav bar, top bar | The row of tabs on every page of the app: at the top on a tablet and a laptop, at the bottom on a phone. On a laptop with a mouse, the sidebar takes its place |
| Tab | `tab` | pill | One place on the tab bar, like New or Stock |
| Role menu | `RoleMenu` | | One role's tabs and menu sections, written once in `apps/accounts/menu.py` |
| Menu | `menu` | drawer, for the menu | The list of every other page, opened from the tab bar's Manage (Office, Owners) or Menu (Floor), and always open in the sidebar |
| Sidebar | `sidebar` | side menu, side nav | On a laptop with a mouse, the tab bar and the menu as one column at the left of every page of the app |
| Period | `Period`; `period` in a page's address | date range, date filter, range | The stretch of days a list shows, chosen from its period filter: Today, This week, This month, This year, Last week, Last month, Last year, Custom range or All time. A week runs Monday to Sunday; a month and a year follow the calendar (`docs/rules/period.md`) |
| Custom range | `custom`, with `from` and `to` | date range, between dates | A period of two dates the person chooses, From and To, both counted |
| All time | `all_time` | all, everything, full history | The period with no first and no last day: every record |
| What Office sees | | Office access, Office permissions | An owner's page of switches that hide a few facts from Office, like customer numbers. Not built yet |
| Sign in | `sign_in`, the page `sign-in/` | log in, login (as a verb) | Start using the system: an owner types the email and the code sent to it; every other login types a device code made by an owner, in the same box |
| Sign out | `sign_out`, the page `sign-out/` | log out, logout | End the session on this device |
| Username | `username` | identifier | A login's name on the server, which nobody in a workshop types. It starts with the workshop's short code and a dot, like `ab.floor`. Platform staff type theirs at the Django admin's page |
| Login name | `login_name` | | The part of a username after the short code and its dot: `floor` in `ab.floor`. Small letters and digits |
| Shown name | `shown_name()` | display name, device name | The name a login is shown by on every screen and in the history: what an owner typed when New code asked who the code is for, like Priya or Floor tablet; an owner's own name; or, for a login with none, its login name with a capital, like Floor (SIGN-7, SIGN-69) |
| Short code | `short_code` | | A workshop's 2 to 8 small letters or digits, set once and unique on the server. Every username of the workshop starts with it |
| Locked | `minutes_locked()` | | A platform staff account that cannot sign in for 15 minutes, after 5 wrong passwords in a row. No workshop login has a password |
| Sign-in code | `SignInCode`, of kind email | OTP, reset code | 6 digits emailed to an owner, who types them to sign in. It works once, for 10 minutes, in the browser that asked for it |
| Login | `User`, with its `Membership` | user, login account, station | What a device signs in as: an owner's own, or one for Office or Floor, named for a person or for a shared device, like Floor tablet. New code makes a new login for each device code (ADR-0041) |
| Logins and devices | `logins_and_devices`, the page `logins/` | Account Management, Security Hub, Control Hub | The owners' page of the workshop's signed-in devices: a card for each owner, then one for Office and one for Floor, with New code on a role's card and Remove on a device |
| Device | `Device`, Django's own session row | session, on screen | A phone, tablet or laptop signed in to a login, as one row of Logins and devices: its login's name, its system and browser, how and when it got in, and when it was last used |
| Link a device | `link_device` | pair, approve a device | What an owner does so a new device signs in: presses New code on Office or Floor, in Logins and devices, says who the code is for, and shares the device code; the new device types it (ADR-0027, ADR-0041) |
| Device code | `SignInCode`, of kind device | pairing code, PIN | 8 letters an owner makes for one new login, shown in two groups of 4, like BCDF-GHJK. A new device types it to sign in. It works once, for 10 minutes, on any device |
| Remove | `remove_device()` | kick out, revoke | An owner ends a device's session from Logins and devices, after a confirmation card. The device is out at its next request, and only a new code brings it back |
| Branch Owner | `Role.BRANCH_OWNER` | branch partner | A login limited to one branch, for a partner in that place; read-only for a funder (ADR-0028). Not built yet |
| History switch | | | One per branch: whether its visits show at the workshop's other branches (ADR-0028). Not built yet |
| Overview | `overview` | dashboard, for this page | An owner's first page: cars on the floor, money and what needs a look today. Not built yet |
| Work | | | The owners' tab that opens the live board. Not built yet |
| Staff member | `StaffMember` | mechanic, for everyone | A person who works at the workshop. Mechanic is one of the designations |
| Staff list | `staff_list`, the page `staff/` | Staff Registration, roster | The page of a branch's staff members, and the owners' place to add and change them |
| Designation | `Designation`, `designation` | role, for a staff member | A staff member's job: Mechanic, Assistant Mechanic, Office Staff or General Helper. A member's Owner, Office or Floor is their role |
| Lead mechanic | `lead_mechanic` | mechanic (staff), assigned mechanic | The staff member picked on a job card to do its work |
| No mechanic | `NO_MECHANIC` | Unassigned, Not assigned | A job card with no lead mechanic, and its chip on the live board. A part on no car is a part in hand |
| Attendance | | register, roll call, muster | Each working day's marks for the staff members who are turned on, saved by Office or an owner. Floor never sees it. Not built yet |
| Present, Half day, Absent | | P, H, A; leave, for one day | A staff member's mark for one working day. The page starts with everyone Present. Not built yet |
| Not marked | | missing, pending | A past working day with no saved attendance. It is never counted as present. Not built yet |
| Weekly off | | week off, weekly holiday | The days of the week a branch does not work, like Sunday. The owners set them once, with the date they start. Not built yet |
| Paid holiday | | festival leave, public holiday | A day the workshop closes with pay, saved with its name, like Eid ul-Fitr. A day closed with no pay is a normal attendance day, with everybody Absent. Not built yet |
| Leave days | | leaves, absences | The days cut from a staff member's salary in a month: Absent counts 1 and Half day 0.5. Worked out from attendance, never typed. Not built yet |
| OT | | extra hours, extra time | Overtime: extra pay for staying late, or for work on a weekly off or a paid holiday, with its day, a note and its amount. Not built yet |
| OT request | | OT claim | What Floor sends from the floor tablet to ask for OT: a staff member, a day and a note, with no amount. Office or an owner accepts it, with the amount, or declines it. Not built yet |
| Job card | `JobCard` | bill, before it is settled | One visit of one car to one branch |
| Job card number | `JobCard.number`, `NumberCounter` | job number, serial | A job card's own number, like JC-0027, given when the card is made |
| Bill number | `Bill.number`, `BillCounter` | invoice number, on a plain bill | A bill's own number, like INV-26-27-0045, given when the bill is final. Old Excel bills keep their JB numbers |
| Open | `JobCardStatus.OPEN` | active, live | A job card on the floor: its work is not done yet. A car has one at a time |
| Completed | `JobCardStatus.COMPLETED`, `StepKind.COMPLETED` | Ready, for this state; done, for a card (Done is a job's tick); finished, handed over | A job card whose work is done: off the live board, waiting for its bill on the Completed list. It has not ended, so it can still be changed, settled or cancelled. Its step is Completed |
| Mark Completed | `mark_completed()`, the page `job-cards/<key>/mark-completed/` | Complete, Hand over; Done, which is a job's tick | What says a car's work is done, so its job card becomes Completed. Every role has it, in the board card's menu and in the job card's |
| Undo Completion | `undo_completion()`, `StepKind.COMPLETION_UNDONE`, the page `job-cards/<key>/undo-completion/` | Reopen, Mark Active | What puts a completed job card back on the live board, open again. Office and owners only. Its step is Completion undone |
| Completed list | `completed_list`, `completed_list_for()`, the page `completed/` | completed vehicles, delivered list; pending bills, v1's page of the same cars | The list of a branch's completed job cards, the cars waiting for their bill, newest first; a tap opens the job card, and its menu has the bill |
| Cancelled | `JobCardStatus.CANCELLED`, `cancel_job_card()` | deleted, trashed | A job card that should not exist: the car left before anyone looked at it, or the card was made by mistake. It ended with no bill, and it keeps its number and everything on it |
| Ended | `has_ended` | closed, finished | A job card that is Settled, No charge or Cancelled. It is locked, and it never comes back on the floor |
| No charge | `JobCardStatus.NO_CHARGE`, `StepKind.NO_CHARGE`, `end_as_no_charge()` | free bill, zero bill; cancelled, for work done | A job card that ended with nothing to pay after someone looked at the car or worked on it, with the reason: a free check, or work that takes no customer payment. It ends from the job card's menu, only when the card comes to 0. It keeps its number and gets no bill number. Its No charge step keeps the reason |
| Undo No charge | `undo_no_charge()`, `StepKind.NO_CHARGE_UNDONE` | reopen | What puts a No charge card back to Completed, waiting for its bill. Owners only. Its step is No charge undone |
| Follow-up | `follow_up`, the page `follow-up/`; `follow_up_of()`, `follow_up_list_for()`, `close_follow_up()`, `FollowUpClosed` | Charge next time, pay later, deferred work, pending jobs | The jobs a car's last visit left not done, settled or No charge. The car's next job card shows them in a note, until Do not show again, and the Follow-up list keeps every car that has not come back. Never a debt |
| Inspection, as a job | `add_inspection()`, `JobLine.inspection_of` | scan, check-up | The job Add the inspection writes on a car's next card after a visit that ended No charge, like Inspection on 12 Nov 2026, so the check is charged on that bill. It keeps which visit it came from |
| Do not show again | `close_follow_up()`, `FollowUpClosed.CLOSED` | Close, dismiss | What hides a follow-up's note for good, on every later job card of the car. It asks first, and keeps who and when. The jobs not done stay on their card |
| Not coming back | `not_coming_back()` | remove, dismiss | What takes a car off the Follow-up list for good, when the customer says they will not come back. It keeps who and when. If the car comes back after all, its next card still shows the note |
| Admitted date | `admitted_date` | check-in date | The day the car came in |
| Days in | `days_in` | age, time in | How long a car has been in: whole days from its admitted date to today. New on its first day, then 1d, 2d |
| Last change | `changed_at` | updated, modified, edited | When a job card last changed: it was made, a box, a concern or a job changed, it went on hold or came off, or it was completed or came back. The live board puts the card changed last first |
| Car | `Car` | vehicle, except in the app's name `vehicles` | One car in a workshop, with its whole history |
| Plate | `plate` | registration number, reg no | The letters and digits on a car's number plate. The box is called Plate Number |
| Known plate | `known_plate`, `known_car()`, `KnownCar`, the page `job-cards/known-plate/` | autofill | A plate the workshop has seen. On a new job card it fills the car's boxes from its record. Asking the server about a plate is the lookup |
| Old plate | | previous plate, old registration | A plate a car came with on an earlier job card, before it got a new one. It still finds the car |
| RC | | registration certificate | The car's registration paper. It shows the plate, and the VIN as Chassis No. |
| Car brand | `CarBrand` | make, marque | A maker, like BMW, on the workshop's list of brands |
| Car model | `CarModel` | | A model of one brand, like 520d, on that brand's list |
| Chassis code | `chassis_code` | platform code | A car's generation, like F30. Many cars share one |
| VIN | `vin` | chassis number | The 17 characters that name one car, from the RC book's Chassis No. |
| Colour | `colour`, `colour_other` | color, paint | A car's colour: one of the list, or Other with a colour of its own |
| Car picture | | profile photo, cover photo | The one photo of a car chosen to show it, small, on its job card and its page. Not built yet |
| Mileage | `mileage` | odometer, km, kilometres (as a name) | The car's reading at this visit, in whole kilometres |
| Internal note | `note` | notes, remarks | A line about this visit for the workshop only, never printed |
| Customer | `Customer` | owner, client (for a car's owner); fleet account, bulk payer | A name and a contact number, as one record in a workshop. A company that sends many cars is one customer |
| Contact number | `contact_number` | phone, mobile (as a name) | The number a customer is reached on |
| Last customer | `last_customer()` | owner, for a car | The customer on a car's newest job card that has one, a cancelled card left out. A new job card offers them to Office and owners |
| Customer profile | `customer_profile` | customer history, for this page | An owner's page about one customer: their cars, visits, billed and discounts. Not built yet |
| Join | `join_customers()` | merge, for customers | An owner puts two customer records of one person together, so the customer profile shows them as one person with both numbers. It changes no visit and no bill, and it can be undone. Not built yet |
| Concern | `Concern` | complaint; Customer Concerns, for the list | One thing wrong with the car: what the customer reported, or what the owner or a mechanic found, with its status: Pending, Working or Fixed. The list is called Car Concerns |
| Job line | `JobLine` | labour item, labour line; Job Performed, for the list on the job card | One job the car needs or got, as the name of the work, like Front brake pad replacement, written at any time: after the inspection, before the work, or after it. Done or not done, by its tick, or put off for later, and with its amount. The list is called Jobs; the printed bill heads its done jobs Job Performed |
| Done, Not done | `JobLine.done` | completed, performed, for a job | A job's tick: Done when its work was done; Not done until then, or when the customer refused it or put it off. Only a done job goes on the bill. A job not done stays on its card, and the car's next card shows it |
| Later | `JobLine.later_at`, `JobLine.later_by` | refused, declined, postponed; On hold, which is a car's | A job that the customer does not want now, marked by Office or an owner. It counts in no total and is never on the bill. When the card ends it is a job not done, so the car's next card shows it |
| Labour charge | `CardTotal.labour`, `Sheet.labour` | labour amount, subtotal, total labour | The amounts of a card's done jobs added up, never typed (ADR-0051). Its bill prints it as the one figure for the work |
| Job amount | `JobLine.amount` | job price, line price | The amount on one job, before the discount: the quote before the work, the charge after it. Empty is not priced yet, and 0 is typed on purpose. The labour charge adds up those of the done jobs |
| Total, of a job card | `CardTotal.total` | estimate; bill, which counts only what was done and bought | Every job that is not Later, and with the parts (Phase 6) every part, bought or not yet, at the foot of the card: the figure for the call with the customer. Only Office and owners see it |
| Spare Parts, on a job card | `PartLine`, with a need or a `ShopPart` | spares, needs | The job card's list of the parts bought for this car, or to be bought (ADR-0052). Not built yet |
| Products, on a job card | `PartLine`, with a `StockMovement` | Inventory Items, shelf parts, on screen | The job card's list of what was taken from our own shelf for this car. Not built yet |
| Not ordered | | pending, needed | A spare part the car needs and nobody has bought yet. No shop is owed. With a shop and a day in Ordered it becomes a shop part. Not built yet |
| Ordered today, Received today | | order, receive | The buttons that put today in a part's Ordered and Received. Not built yet |
| Customer price per unit | `PartLine.customer_price` | rate; selling price, which is the product's usual one | What this customer pays for one of a part, on this job card. Empty is not priced yet, and 0 is given free. Not built yet |
| Left, on a part | | margin, profit | What is left for the workshop of a part's amount, less what it cost and its transport, in rupees and as a percent of its cost: 2,720 left, 40%. Below its cost it says Loss. Only Office and owners see it. Not built yet |
| Spare parts markup | `JobsSettings.spare_markup` | margin, which is counted from the price and not from the cost | The workshop's own percent, put on what a shop asks for a spare part, that fills its customer price while a person types. Empty fills nothing. Typed by an owner in Settings |
| Fill empty prices | | autofill, suggest | The button at a job card's foot that puts each grey figure in its empty box, to be checked by eye and saved: a spare part's from the markup, a product's from its selling price. Not built yet |
| Change this part | | edit, update cost | What opens a part's own card, the same one from its job card and from its shop's page: its shop, its shop price, its days and its transport. Not built yet |
| Put on a part in hand | | Import from Unassigned, assign | What puts a part in hand on a car's job card, with one tap. Nothing moves at its shop. Not built yet |
| Take it off this car | | unassign, remove | What sends a part from a job card to Parts in hand. What is to pay to its shop stays the same. Not built yet |
| Parts orders | `parts_orders`, the page `parts-orders/` | purchase orders, waiting parts | The page of the parts on cars, in three lists: Not ordered yet, On the way, and Received in the last 5 days. For Office and owners. Not built yet |
| Transport, of a part | `ShopPart.transport` | courier charge, freight; Transport or another charge, which is on a stock shop's bill | What the workshop itself paid to get a part, to a bus, a courier or an auto, or another cost of it that its shop is not owed. Never printed. What the shop adds on its own bill is in the shop price. Not built yet |
| Expected in days | `ShopPart.expected_days` | ETA, delivery date, lead time | How many days a shop said a part takes, counted from its Ordered. While the part is on the way it reads 13 left, due today or 2 late. Not built yet |
| Suggested job amount | `suggested_job_amount()` | autofill, default price | What the same job came to on the last settled bill of a car of the same model, shown in grey in an empty amount box until Fill suggested amounts puts it in. Not built yet |
| Step | `JobCardStep` | event, log | One change in a job card's life, with its time, like Car in, On hold or a concern Fixed |
| Price changed | `StepKind.PRICE_CHANGED` | change, which is a settled bill's or a shop's | The step a job card keeps when a saved amount of a job becomes another one, is emptied, or goes with its job: what it was and what it became |
| Move | `move` | transfer, reassign | Putting a job card that has not ended on another car, when it was made on the wrong one. It keeps its number and everything on it |
| Question | `Question` | conflict, clash | What a save asks before it uses one car's record for another, with a button for each answer |
| Bill | `Bill` | invoice, on a plain bill | What a customer pays for one job card: its done jobs, the labour charge and the total; once settled, also its number, date, discount, net and payments |
| Preview | | draft, estimate, pro forma | A bill while its job card is open. It has no number, and it changes with the card. Its page says Preview; its paper does not |
| Settle | `settle_bill()` | close, finalise, mark paid | Record what the customer paid, by method. The rest of the bill is the discount, and the bill is final |
| Settled | `JobCardStatus.SETTLED`; a bill's `settled_at` and `settled_by` | paid, closed | A job card whose bill is settled. It is locked, and off the live board and the Completed list, until its bill is cancelled. The bill keeps when it was settled and by whom |
| Not filled | `unfilled()`, `Unfilled` | preflight, gaps, checklist | What is still empty or not done on a job card, shown before it is settled. An empty price stops the settle (SETTLE-55) |
| Bill sheet | `bill_sheet()`, `Sheet`, `_sheet.html` | invoice sheet | Everything a bill shows, worked out once, and the bill as it prints |
| Bill PDF | `bill_pdf` | invoice PDF, printout | The bill as one A4 file made by the server, the same on every device, named after the car (ADR-0039) |
| Share | `share` | send, export | The button of a printed paper's page that sends its PDF, as a file, to WhatsApp or any app the device offers, from a phone and from a computer |
| Download PDF | `download`, `downloadRow` | Save PDF | Saves a printed paper's PDF on the device: a button beside Share on a computer, a row of the menu on a phone |
| Open PDF | `open` | PDF, Print, View | The row of a printed paper's menu that opens its PDF in a new tab, to look at it or to print it |
| Printed paper | `paper.html`, `paper.css`, `pdf_answer()` | document, printout, report | What leaves the workshop as a PDF or on paper: the bill, to the customer, and a statement, to a shop. Each has a rule for what it never prints |
| Check | `Check` | confirm, review | What the settle box answers first when a settle has a discount: the total, each payment, the discount and the net, before anything is saved. A change of a settled bill's payments that leaves a discount answers with one too, showing what each figure was |
| Payment | `Payment` | receipt, received amount | Money a customer paid toward a bill, by one method. Always above zero |
| Payment method | `PaymentMethod` | mode, payment type | How money was paid, by a customer or to a shop: Cash, UPI, Card or Bank transfer, always in words |
| Total | `total` | grand total, bill amount | What a bill adds up to, before the discount |
| Discount | `discount` | shortfall, write-off, concession | The part of a bill the workshop lets the customer off, kept as its own amount, before tax |
| Net | `net` | paid, amount paid, balance | A bill's total less its discount: what the customer pays |
| Date paid | `paid_on`, saved as the bill's `date` | paid date, payment date | The day the customer paid, as typed in the settle box. The bill is dated that day |
| Financial year | `financial_year` | FY, fiscal year | 1 April to 31 March, as Indian tax counts a year. A bill number carries it, like 26-27 |
| Frozen copy | | snapshot | A settled bill's own copy of what it prints about the customer and the car, with the visit's mileage, so a later change to those records never changes the bill. Its own lines and its total stand beside it (Bill line) |
| Bill line | `BillLine` | invoice item, line item | One done job or one part, as a settled bill keeps it: its words as they print, how many, the customer's price for one, and the amount. Written once by the settle, and never changed (ADR-0050). The first parts come with the parts (Phase 6) |
| Stamp, of what a page showed | `stamp_of()`; a bill's `Sheet.stamp`, a purchase's `purchase_stamp()` | mark, which is a Paid mark or a Page mark; hash, version | What a page showed, in a few letters, which it sends back with a save: all of a bill, or the money and the goods of a purchase. When it is no longer so, no money is saved, so nobody confirms what they did not see |
| Paid bills | `paid_bills_for()`, the page `paid-bills/` | settled list | The list of a branch's settled bills, newest first; a tap opens the bill. A cancelled bill stays, marked Cancelled, and counts in nothing. Office sees those settled in the last 7 days; owners choose a period, Today first, and see its total, discount and net |
| Discount audit | `discount_audit`, the page `discount-audit/` | high discount bills, high discount audit | The owners' list of the bills settled with a large discount, newest first, each with its share of the bill and who settled it |
| Large discount | `is_large_discount()` | high discount, big discount | A discount above the workshop's large discount line. The discount audit lists them, and with the bell an alert will tell the owners |
| Large discount line | `large_discount_line` | threshold, discount limit, cap | The amount a discount must be above to be large: 3,500 at first. Each workshop's own setting |
| Change payments | `change_payments()` | re-settle, settle again | Correcting the payments or the date paid of a settled bill, with the reason |
| Cancel bill | `cancel_bill()`, a bill's `cancelled_at`, `cancelled_by` and `cancel_reason` | void, delete, reverse | Putting right a bill settled by mistake. The bill keeps its number and every figure, shows as Cancelled with who, when and why, and counts in nothing. Its job card goes back to the Completed list, to be settled again with a new number |
| Cancelled bill | `Bill.is_cancelled` | void bill, deleted bill; credit note, which is GST's way to correct a bill already in a filed return | A bill settled by mistake and cancelled. It keeps its number, so the series has no gaps. Not a cancelled job card (Cancelled), which ends with no bill |
| Bill cancelled | `StepKind.BILL_CANCELLED` | settle undone, unsettled | The job card's step when its bill is cancelled and it goes back to the Completed list |
| Not cancelled | `not_cancelled()` | active, live, valid, in force | A bill that counts: every report, list figure and export reads only these. A query that reads cancelled bills too says why |
| Sales register | | sales book, day book, GST register | Every bill the workshop settled, in number order: those not cancelled count, and a cancelled one keeps its number. What every report and the accountant's export read. A rule, not a page, until the export is built |
| Change history | `audit` (the app) | edit history, deletion history, audit trail | The record of every change to money after it was recorded. Its page for the owners comes in Phase 6 |
| Change | `Change`, `keep_change()`, `kept_change()` | edit, edit log, log entry | One kept change to money: each figure before and after, who, when and why. Kept for good |
| Deleted, in the change history | `Change.deleted`, `kept_delete()` | removed, reversed | A change that keeps a deleted record: each of its figures, with nothing after, and who deleted it, when and why |
| Edit window | `edit_window_hours`, `money_change_refusal()` | delete window, lock window | How long Office may change money after recording it: 24 hours at first. Each workshop's own setting. A shop part is a purchase, so it has none (CHANGE-19) |
| Back-date limit | `back_date_days` | backdate floor | How many days back Office may date money: 3 at first. Each workshop's own setting |
| Live board | `live_board` | dashboard, floor board | The home page: every car open in this branch, the ones that can be worked on first |
| On hold | `JobCard.hold`, `HoldReason` | paused; waiting, as a state | An open job card whose work must wait, with its reason: Parts, or Other with a note. Its buttons are Put On Hold: Parts, Put On Hold: Other and Take Off Hold |
| Off hold | `StepKind.OFF_HOLD` | back, resumed; Mark Active | The step when a car's hold ends: Take Off Hold, a concern started, or the card completed, settled or cancelled |
| Can be worked on | `can_be_worked_on` | workable, active | An open job card that is not on hold, so its mechanic can work on it now |
| Free, for a mechanic | | idle, available | A mechanic none of whose cars can be worked on now, or one with no car. Not built yet |
| Parts here | | parts arrived, ready to fit | A car on hold for parts that has some of them, like 2 parts here, 3 on the way. Not built yet |
| Appointment | | booking, reservation | A day booked for a car to come in, with what the customer said. Never a job card: the car's job card is made when it comes. Not built yet |
| Booked, Arrived, Cancelled, Did not come | | confirmed; no-show | An appointment's state. It is Arrived when the car's new job card is saved. Cancelled keeps its reason, like a cancelled job card. Not built yet |
| Missed | | overdue, late | A Booked appointment whose day has passed. Worked out when the page opens, never saved. Not built yet |
| Settings | `workshop_settings`, the page `settings/` | preferences, options, Control Hub | An owner's page of what their workshop does its own way. It starts with one box, Spare parts markup |
| Turned off | `is_active`, `turn_off()`, `turn_on()` | retired, archived, deactivated | A staff member, an account or a shop kept on record but no longer in use. Never deleted; Turn on brings them back |
| Shop | `Shop` | supplier, vendor, dealer, except in the app's name `suppliers` | A place the workshop buys from: a spare shop or a stock shop. Every kind of shop has the same records and money rules (ADR-0044) |
| Spare shop | a `Shop` on the Spare shops list | | A shop the workshop buys parts from for its cars |
| Spare shops | `spare_shops`, the page `spare-shops/` | | The list of the workshop's spare shops, with what is to pay to all of them, for Office and owners |
| Stock shop | a `Shop` on the Stock shops list | Supplies shop, supplier shop | A shop the workshop buys stock from, for the shelf. |
| Stock shops | `stock_shops`, the page `stock-shops/` | Supplies Shops | The list of the workshop's stock shops, the twin of Spare shops, for Office and owners. |
| Shop part | `ShopPart` | spare item, purchase line | One part really ordered or bought from a shop, with its quantity and its shop price per unit. It is owed from the day it is ordered, priced or not, and stays one record, in hand and on a car (ADR-0044) |
| Parts in hand | `parts_in_hand`, the page `parts-in-hand/` | Unassigned spares, unassigned, loose parts | The shop parts on no car: bought ahead, or ordered for a car, and put on its job card later. One may still be On the way |
| Shop price per unit | `shop_price` | cost, rate, unit price, price each | What a shop asks for one of a part, with GST, as the workshop pays it. The words per unit stand small after the name. Empty is Not priced, and 0 is a free part |
| Amount, of a part | `ShopPart.amount` | line total, total price | A part's quantity times its shop price per unit, rounded half up to the paisa, worked out by PostgreSQL. Never typed |
| Purchase history | `History`, `history_of()`; `PurchaseHistory`, `purchases_of()` | ledger, purchases | What was bought from a shop in a period, on the shop's page: a spare shop's parts, each under its day, and a stock shop's purchases, each a row that opens |
| Items, of a shop | `ShopMoney.items` | | How many parts were ever bought from a shop, each row counted once, whatever its quantity |
| Purchased, Total purchased | `ShopMoney.purchased` | spent, total cost | The amounts of every part bought from a shop, or the totals of every purchase, added up. A part not priced adds nothing |
| Products, of a stock shop | `products_bought()` | items, catalogue | How many different products were ever bought from a stock shop, on its card and its page, where a spare shop counts its items |
| Ordered for | `ordered_for` | vehicle info | The car a shop part was bought for, in words, like BMW X5 KL07AB1234 |
| Ordered, Received | `ordered_on`, `received_on` | order date, delivery date | A shop part's two days. Ordered is its day on its shop's page, in the period filter and on the statement |
| On the way | `on_the_way` | pending, in transit | A shop part ordered and not received yet: its Received is empty |
| Not priced | `is_priced` | unpriced, 0 | A shop part whose shop price is not typed yet. It adds nothing to what is to pay, and never shows as 0 |
| To pay | `ShopMoney.to_pay`, `to_pay_everywhere()` | balance owed, owed, outstanding, payable | What the workshop still owes a shop: what was bought, less the payments and the discounts. At zero it reads Nothing to pay |
| Advance | `ShopMoney.advance` | paid ahead, credit, negative balance | Money paid to a shop beyond what was to pay. It shows as Advance 2,850, never with a minus |
| Shop payment | `ShopPayment` | reverse, for its delete | Money paid to a shop on its running balance: its amount, day, method and note. Only one made on the spot, at Cash purchase, is tied to a part |
| Shop discount | `ShopDiscount` | write-off, rebate | What a shop lets the workshop off when it is paid, typed in Record a payment from Add a discount, and kept as its own record. Never in Paid, and never what is left |
| Record a payment | `PayForm`, `pay_shop()` | settle, for a shop | The row on a shop's page that saves a payment, a discount, or both, after its question. Its button is Pay, or Save discount for a discount alone |
| What is left | `WhatIsLeft`, the pages `what-is-left/` | remaining, new balance | What is still to pay to a shop after a payment and its discount, on the line under Record a payment and in its question. It is the figure to compare with the shop's own book |
| Like payment | `like_payment()` | duplicate, double entry | A payment saved already that looks like the one being typed: the same amount and a day at most 3 days away, on either list of the shop. The question names it, because two people may type one payment |
| Paid, Total paid, of a shop | `ShopMoney.paid` | | The payments to a shop, added up. A discount is never in it, and shows under it |
| Payments and discounts | `ShopPayments`, `payments_of()` | payment history, ledger | A shop's payments and discounts of a period, on the card its page's Payments button opens. A payment and the discount saved with it are one entry (`SavedPay`): one row, one in the count, and one delete |
| Paid mark | `PaidMark`, `reach_of()` | | The mark of a part, or of a stock shop's purchase, on its shop's page: Paid, Part paid, Not paid, Not priced or Free. Payments and discounts cover the oldest first. Worked out when the page is read, never saved |
| Also in Spare shops, Also in Stock shops | `OtherAccount`, `other_account_of()` | linked shop, merged account | The account of a shop of the same name on the other list, in one line on each of its two pages, with what is to pay there and the two together. Only to read: nothing is joined |
| Statement | `Statement`, `statement_of()`, the page `statement/` of a shop | Purchase Report, ledger print | One shop's parts, or a stock shop's purchases, with its payments and discounts for a period, from what was to pay before it to what is to pay at its end, as one PDF. It goes to the shop, so it never shows a plate or a customer |
| Cash purchase | `Shop.is_cash_purchase`, `add_cash_purchase()` | cash shop, petty purchase | The ready-made shop for parts paid on the spot at any shop. A part saved there with a price is paid when it is saved, and its payment follows it, so nothing is ever to pay there. It stands on the Spare shops list under Paid on the spot |
| Paid by | `PaidByField`, the payment's `method` | mode | How a part at Cash purchase is paid, on Add a part and on its card: in cash unless another method is chosen |
| Purchase | `Purchase` | restock bill, stock entry, supplier bill; delivery, which is a car going back | One bill of a stock shop, with the goods that came on it. It is typed from the shop's bill, every line with its amount. |
| Purchase line | `PurchaseLine` | bill item | One product of a purchase, with its quantity and its amount. |
| New purchase | `new_purchase` | New Stock Entry, New Bill | The page where a purchase is typed, from its shop's page. |
| Bill number and Bill date, of a purchase | `Purchase.bill_number`, `Purchase.bill_date` | invoice number; came on, delivery date | What the shop's own bill prints at its top. The number may stay empty. The date is needed, and is the purchase's one day: on its shop's page, in what the payments cover, and for its goods on the shelf until a count says otherwise (ADR-0048). The workshop's own bill has its own Bill number. |
| Did these come before that? | `CountQuestion`, `Came` | were these there then | The question about goods whose product was counted on their bill's day or later, and on a change also when a new date is later than the count that has them. Yes, and the count holds them; no, and they are added to it. |
| Total on the bill, its box Total to pay on this bill | `Purchase.bill_total` | grand total | The bill's own total on a shop's paper: with its GST and its transport, after any amount taken off, and without an old balance, a payment or an advance. Always typed, and it checks the lines. |
| Total, of a purchase | `Purchase.total` | amount due | What is owed for a purchase: the total on its bill, less parts for a car on it, which are owed in Spare shops. |
| GST on the bill, its box GST on these products | `Purchase.gst` | tax, CGST, SGST, IGST | The GST a shop's bill adds under its products, as one figure. The page works it out from the total by itself, and its box takes another one from the paper. Parts for a car on the same bill have a GST of their own. It is owed, and each line's cost takes its share. |
| Other charge, its box Transport or another charge | `Purchase.other_charge`, typed as `charge` | freight, parcel | What else a shop adds at the bottom of its bill, like transport, typed as the bill prints it. It is owed, and each line's cost takes its share. |
| Discount, on a shop's bill | `Purchase.discount` | scheme, credit note; Shop discount, which is typed in Record a payment | What a shop's bill takes off at its bottom, typed as the bill prints it: an offer, a credit note, or goods given back. It makes that bill's goods cheaper. A scheme that is in the amounts already is none. |
| Round off | `BillFigures.round_off()` | adjustment | The paise between a bill's total and the figures above it, always under a rupee. Worked out, never stored. |
| Parts for a car, on a shop's bill | `car_parts` | spares; goods for stock, which are its products | What of a stock shop's bill is for one car. It is ticked on New purchase, and owed in Spare shops, where each part has its own price. |
| To pay before this bill | `money_up_to()` | | What was to pay to a shop before a new purchase, in one line under its total, to compare with the paper. The paper calls it the old balance, and so does the page where that very figure was typed into the bill (`FromTheAccount`). |
| Stock | `stock_list`, the page `stock/` | inventory, on screen | What the workshop keeps on its shelf, and the page that lists it, the Stock list. |
| Product | `Product` | item | A thing the workshop keeps on its shelf, with its category, its name, its unit and how many are usually kept. A part bought for one car is a shop part. |
| Category | `Category` | group, type | The word the customer's bill prints for a product, like Engine oil, never its brand. |
| Names under a box | `names_box()`, `name-list.js`, `names_that_fit()`, `names_offered()` | autocomplete, dropdown, datalist | What a box offers as a person types, in a list of our own right under it, so one thing is written in the same words each time (`docs/rules/names.md`): a product's category, a concern, a job and a part. A car's come next |
| Ready list | `ReadyList`, `READY_PARTS`, `READY_CATEGORIES`, `READY_JOBS`, `READY_CONCERNS` | master data, master list, catalogue | The names that every workshop is offered from its first day, each with the other names people say for it and the sides it can have. It is in the code, one line for a name, and makes no rows |
| Also called | `ReadyName.also`, `NameOffered.also` | alias, synonym | Another name that people say for a part, like pollen filter for Cabin filter. It only finds the part, and its row in the list says so |
| Check spelling | `words_not_known()`, `spelling_mark.html`, `.marked-box` | error, invalid, New | The small mark in the box of a part or a job with a word that nobody knows. It never stops a save, and it is never saved |
| Unit | `Unit` | measure, UOM | What one of a product is: a piece, a litre, a kg or a metre. It stands beside every quantity, and beside a price where one product is in view: per litre. |
| Usually kept | `usually_kept` | average stock, minimum stock, reorder level | How many of a product the workshop keeps when its shelf is full. Low stock is measured from it. |
| On the shelf | `on_the_shelf()` | current stock, balance, stock in hand | How many of a product there are: its last count, then what came in and less what was used after it. Worked out when it is read, never stored. |
| Stock movement | `StockMovement` | move, which is a job card's; entry, transaction | One thing that changed a product's number, with its quantity, when it happened and when it was typed. |
| Stock history | `stock_history_of()` | ledger, log | All that moved one product, on its page, the newest first: each stock movement with the number after it. v1 gave this name to a page of what was used, which takes another name when it is built, after go-live. |
| Came in, Used, Counted | `MovementKind` | received, issued, drawn, adjusted | The three kinds of stock movement: goods from a purchase, a part on a job card, and a count. Used comes with Parts on the job card |
| Count | `count_stock()`, the card `count_product` | stocktake, stock adjustment, physical stock | Typing how many of a product are really there, never a plus or a minus, on a card over the product's page. |
| Count history | `count_history`, the page `stock/count-history/` | Counts, adjustments | The list of every count that differed from what the system said, with its reason. |
| Worth | `worth_of()` | value, amount | What a count found more or less, in rupees: as many, at what one cost at that moment. |
| Low stock | `is_low` | reorder list, shortage | A product with a quarter or less left of what is usually kept; one counted in pieces at its last one too. |
| None left | `is_none_left` | out of stock, nil | A product whose number is 0. |
| Below zero | `is_below_zero` | stock discrepancy, negative stock | A product of which more was used than was typed in: a purchase is missing, or a count is wrong. Never in Low stock, because ordering is not its answer. |
| Total quantity, Total before GST | a row's two boxes, `quantity` and `amount` | packs, cans; Total amount, which some bills print with the GST in it | What is typed for a product on New purchase: how many litres or pieces in all, so 2 cans of 5 litres is 10, and the line's amount as the bill prints it before GST, there called Taxable value or Amount. |
| Price for one | `prices_for_one()`, `LinePrice` | rate; price per quantity | What one of a product costs on the bill being typed, with its share of the GST and of the discount: 1,060 per litre. It is the figure its own page then says as Paid. |
| last bill was | `LastBill`, `last_bills()` | old price, previous rate | What one cost on the last bill that had the product, with GST, beside the price for one, where the two differ. |
| Fill | `LinePrice.offer` | autofill, copy | The button that puts the amount this shop's own last bill makes for the quantity typed in its empty box, once the person has read the same on the paper. |
| Price per unit | | rate, price each | What one of a product costs in a list that does not name one product, like a spare part's price. What one of a purchase's goods cost is Price for one, with GST. |
| Cost per unit, on screen Cost | `cost_per_unit`, worked out by `walk()` | average cost, cost price | What one of a product costs the workshop now, the average of what was really paid, with the GST on the bills and less their discounts. For a product that was only counted it is Not known, never 0. What one of the goods of one purchase cost is Paid, never Cost. |
| Paid, for one | `HistoryRow.shown_paid` | cost, which is the average | What one of the goods that came in cost, with its share of its bill's GST and of its discount: Paid 1,180 per litre, on its row of the stock history. |
| Selling price | `selling_price` | MRP, sale price; customer price, which is one job card's | What a customer usually pays for one of a product, typed on its card. Empty is a thing with no usual price. |
| Profit, Loss, of a product | `Prices` | margin | What is left on each one: the selling price less the cost per unit, in rupees, then as a percent of the cost, v1's markup. Only shown, never typed. |
| Cost went up | `CostWentUp`, `cost_went_up()` | Price rose, because price is the selling price here; cost alert | The mark of a product whose last two purchases cost more than the last one before its selling price was typed. A changed price, or Keep, takes it away. |
| Keep, a selling price | `keep_selling_price()` | dismiss, ignore | The button beside Cost went up that types the same selling price again, because the person looked and it stays. |
| Money column | `MoneyField` | | A database column for an amount of rupees and paise. All have one size, and each says whether zero is allowed |
| Money box | `MoneyFormField` | | The box a person types an amount into |
| Money that moved | `MoneyField()` | | An amount that really changed hands, like a payment. Always above zero |
| Charge | `MoneyField(allow_zero=True)` | | An amount the workshop asks for, like a job's amount or a part's price. It may be zero |
