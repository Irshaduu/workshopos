# Rules: printed bill

The rules of the Printed bill module (`docs/MODULES.md`), taken from v1 and checked in v1's
code (`document_title()`, `safe_filename()`, `whatsapp_chat_url()`, `part_display_name()` and
`derive_unit_price()` in `workshop/invoice.py`, `invoice_template.html` with its print rules,
`_invoice_sheet.html`, `_invoice_sheet_style.html`, `_brand_mark.html` and
`_print_name_copy.html`, and their tests in `test_invoice.py` and `test_whatsapp_button.py`).
What a bill holds, and what a settled bill keeps: `docs/rules/settle-bill.md`. Why the server
makes the PDF: ADR-0039. Words: `docs/GLOSSARY.md`. The code: `apps/billing/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what
  changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

The workshop sends the bill to the customer before the customer pays, most often on
WhatsApp, and the discount is agreed at payment. So the bill that matters most is the one a
customer opens on a phone, and it must look the same on every phone.

## The PDF

- **PRINT-1** The server makes the bill's PDF: one A4 file, with its font inside it, the
  same on every phone, tablet and laptop. *New (ADR-0039). v1, changed: v1 used each
  browser's own Print. On an iPhone that printed everything about 6.7% bigger, with other
  margins and another font, and some headings broke onto two lines.*
- **PRINT-2** The PDF and the bill page show one sheet, from one template and one
  stylesheet, so the screen is a preview of what prints. On a screen narrower than A4 the
  sheet is scaled down whole, never laid out again. *v1: `fitSheet`.*
- **PRINT-3** A PDF is made each time it is asked for. A preview's PDF reads the job card as
  it is now, and a settled bill's PDF reads only what the bill keeps (SETTLE-34, SETTLE-35).
  *New.*
- **PRINT-4** The file is named after the car and the document: the car's brand, model and
  plate, then the bill's number, or the job card's number while the bill is a preview, like
  BMW 520d KL10AA1000 INV-26-27-0045. Only letters, digits, spaces and dashes are kept: an
  accent is dropped from its letter, so Škoda reads Skoda, and anything else is taken out,
  not replaced, so A/4 reads A4. A part that is missing is left out. The name has at most
  120 characters, the number is never cut, and the name is Bill when nothing is left. *v1,
  changed: v1 named the file through the page's title, and copied the name at Print because
  an iPhone ignored the title. The server names the file now, so that step is gone. v1 took
  out an accented letter whole, and could cut the number off a long name. v1 kept brackets
  out after two AI tools refused a file with them (2026-10-09).*
- **PRINT-5** Only the roles that see bills get the PDF (SETTLE-47), and a bill of another
  workshop or another branch is never found (SETTLE-50). Its address only shows: it answers
  a GET (ROLE-5). *v1: `office_required`.*
- **PRINT-6** The PDF loads nothing from outside. The server reads only the workshop's own
  files for it, its stylesheet, its font and its logo, and refuses any other address, so a
  name typed on a job card can never make the server fetch something. *v1: nothing on the
  paper is fetched (`test_invoice.py`). New: the server now does the fetching (ADR-0039).*

## On the bill page

- **PRINT-7** The bill's menu, behind its three dots, has the job card and Open PDF, which
  opens the bill's PDF in a new tab, to look at it or to print it: a computer's PDF viewer
  prints it at its true size. *v1, changed: v1's Print / Save PDF printed the page itself.*
- **PRINT-8** Share sends the PDF itself, as a file named as PRINT-4 says, to WhatsApp or any
  app the device offers, with no text beside it. It shows on every device whose browser can
  share a file: a phone, a tablet and a computer. *New. On a computer too: decided
  2026-12-17.*
  - On a phone or a tablet the PDF is asked for as the page opens, so it is ready before the
    tap, on a slow network too. Share shows at once, busy until then, so the bar never changes
    under a finger. A PDF that did not come is asked for again at the tap.
  - A computer asks for it at the click, so a bill opened only to be read makes no PDF, and
    again at every click, so a bill that changed since is never sent as it was. A browser
    remembers a click for 5 seconds, and a bill's PDF took about 0.3 (both measured on
    2026-12-17). Share stays busy until the list of apps opens, so nobody presses twice.
  - A PDF the page holds is shared for five minutes, then asked for again, so a page left open
    never sends an old bill.
  - A share that fails, other than one the person closes, says so on the page and keeps Share,
    with its file, for another try. It never opens the PDF in the page's place, because in an
    app installed on an iPhone a PDF opened inside the app has no way back (WebKit bug 290847).
  - Pressed on a page that is out of date, because the person was signed out since or the bill
    is gone, it opens the page again, which says so (SIGN-39).
- **PRINT-9** WhatsApp opens the customer's own chat, empty: the person sends the PDF there.
  It shows to owners only, and only when the job card's customer number is an Indian mobile:
  10 digits starting 6, 7, 8 or 9, alone, after a 0 or after 91, with spaces, dashes and a +
  ignored. Any other number shows no button, never a guess. *v1: `whatsapp_chat_url()`,
  Owner only on the owners' call. It is stricter than finding a login by its number, because
  a wrong guess would send a customer's bill to a stranger.*
- **PRINT-10** Share, Download PDF, Open PDF and WhatsApp are there for a preview and for a
  settled bill alike, because the workshop sends the bill before the customer pays. *v1:
  `invoice_view` has no paid check.*
- **PRINT-26** Download PDF saves the bill's PDF to the device, named as PRINT-4 says: on
  Android in Downloads, on an iPhone in Files. On a computer it is a button beside Share,
  because WhatsApp is not in a Mac's share list: there a person saves the file and attaches it
  in the chat. On a phone or a tablet Share stands alone, so the bar takes the fewest rows, and
  Download PDF is a row of the bill's menu. Where the browser cannot share a file, it is the
  button on every device, in Share's place. In an app installed on an iPhone, neither Download
  PDF nor Open PDF is offered, because a PDF or a download opened there fills the app with no
  way back; Share's own Save to Files does the same there. *New (asked 2026-12-12; the
  button on a computer, 2026-12-17).*
- **PRINT-11** Printing the bill page itself, like with Ctrl+P, prints only the sheet: never
  the bar, the notices, the menu or the tab bar. *v1: `.no-print`.*

## The paper

- **PRINT-12** The title is BILL, on a preview and on a settled bill alike (SETTLE-9). *v1,
  changed: v1's said Invoice.*
- **PRINT-13** A settled bill prints its date paid (SETTLE-22), its number and its job card's
  number. A preview prints the day its PDF is made and its job card's number, and no bill
  number, because it has none yet (SETTLE-28). The paper never says Preview: the bill page's
  bar does (SETTLE-2). *v1, changed: v1 printed the day the car came in and one number,
  which every bill had from the start. Decided 2026-12-12: the customer gets this paper
  before paying, so it reads as a bill, not as a draft.*
- **PRINT-14** A date on the paper prints as 5-Oct-2026: the day with no leading zero, the
  month's short word and the year. *v1: `j-M-Y`, from the workshop's own bill.*
- **PRINT-15** A settled bill prints Discount, only when there is one, then Net and how it
  was paid (SETTLE-7). A preview prints its total, with no discount line. *v1, changed: v1
  printed Paid with the amount received.*
- **PRINT-16** Never printed: the customer's phone number, the VIN, the chassis code, the
  colour, the internal note, a part's cost or shop, transport costs, and the bill's state.
  *v1: `test_invoice.py`, `test_vehicle_ids.py`, `test_jobcard_form_ux.py`.*

## The letterhead

- **PRINT-17** The letterhead is the branch's own, from the Workshop profile, which an owner
  fills in (`docs/rules/workshop-profile.md`): the logo at the top left, or the workshop's name
  when there is no logo, and under it the address, the phone and the email, each when it is
  filled. The bill's foot names who to call about it, when the contact's phone is filled:
  "Should you have any enquiries concerning this bill please contact:", then the contact's
  name and phone. A branch with no letterhead yet prints the workshop's name, and no foot.
  *v1, changed: v1 typed the client's details into four templates, and the workshop's name was
  only inside its logo. Here they are each workshop's own, because the repository is public and
  other workshops will join (decided 2026-12-12).*
- **PRINT-18** The logo prints at most 56 mm wide and at most 20 mm tall, in its own shape, so
  it is never stretched, and a square or tall logo never pushes the bill onto a second page. A
  wide logo, like v1's, prints 56 mm wide. *v1, changed: v1 printed every logo 56 mm wide,
  with its height from the file; the owners once saw a 15% stretch. 20 mm keeps the
  letterhead about as tall as the bill's title block: measured on 2026-12-12, a square logo
  with five lines under it still leaves a settled bill on one page, in the PDF and in Chrome's
  print.*
- **PRINT-19** A settled bill prints the letterhead that was in force when it was settled: the
  newest version saved before the moment it was settled (PROFILE-13). A later change to the
  profile never changes it. A bill settled before its branch had a letterhead prints the
  workshop's name. A preview prints the newest version. *New (`docs/PLAN.md`): a settled bill
  is a record of its day.*

## A long bill

- **PRINT-20** A bill too long for one page goes on to the next page, with the same margins
  on every page. The column headings repeat on each page. A row never splits. The subtotals
  and the total stay together, with the last row above them. The letterhead and the customer
  and car block stay whole on the first page. The payments never start a page. The foot
  prints once, whole. *v1, changed: v1's later pages had no margin, because its margin was
  the sheet's own padding, a cost it took for the browser's sake.*
- **PRINT-21** The bands and colours print as they show, because they are the design. They are
  the paper's own, apart from the screens', so a change of the app's look never changes a bill
  (ADR-0036). *v1: `print-color-adjust: exact`. New: the paper's own colours.*

## Parts on the bill

Built with Parts on the job card (Phase 6), PRINT-23 with its products. Which parts a bill has:
SETTLE-71.

- **PRINT-22** Shop parts and shelf parts print in one list, in the order they were added,
  with one subtotal, and no shop name or source. *v1.*
- **PRINT-23** A shelf product prints by its category, like Engine oil, never by its brand or
  its product name, because a brand on the bill shows where the workshop buys. A shop part
  prints the name typed for it. *v1: `part_display_name()`, `item_display_name()`. v1,
  changed: there a shelf part could have no category, and then printed its typed name; here
  every product has one (STOCK-1).*
- **PRINT-24** A part of quantity 1 prints no QTY and no UNIT PRICE, only its amount. Any
  other quantity, a half included, prints both: the customer's price per unit, as typed, never its
  shop price, and the amount, which is the quantity times it, rounded half up to the paisa
  (ADR-0044). *v1: `_part_line()`. v1, changed: v1 worked the unit price out of the amount,
  `derive_unit_price()`, so 100.00 for 3 printed 33.33 each, and 3 times 33.33 is not 100.00.
  Now the price per unit is typed and the amount is worked out from it, so the two always agree.*
- **PRINT-25** A part with no price yet prints an empty amount, and a part given free prints
  0.00. A settled bill always has every price (SETTLE-55). *v1: `priced`.*

## Left out for now

- The UPI QR: after go-live, only if the owners ask (decided 2026-12-12). It needs one
  more library, and a choice about the amount, because the discount is agreed at payment.
- The installed app (Phone, tablet and laptop, Go-live): PRINT-8 and PRINT-26 already keep an
  iPhone there to Share. Tried on the owners' iPhones in the staging trial, once the app
  installs.
- Sending the PDF straight to the customer, with no one choosing the chat: WhatsApp messages
  (After).
- Every bill of a car in one PDF: with Car profiles (After), from the same sheet.
- Estimates and the service history sheet: with their modules, under the same letterhead. The
  printed shop statement, a plain paper with no letterhead, has its own rules (SHOP-74).
- Each job's amount on the bill: a workshop setting, when an owner asks for it. A settled bill
  keeps every amount from the first day (SETTLE-74), so nothing is lost by waiting (decided
  2026-12-31).
- Tax on the bill, its title for a workshop with a GSTIN, and the GSTIN on the letterhead:
  GST (Phase 9).
- Malayalam on the paper: with Malayalam (ADR-0015). The bill's font holds English letters.
