# Design

How screens look and behave. Read it before any UI work.
What is planned: `docs/PLAN.md`. Where the files live: `docs/ARCHITECTURE.md`.
How the UI lab works: `CONTRIBUTING.md`. Words on screen: `docs/GLOSSARY.md`.

CSS base: plain CSS with our own tokens, no framework (ADR-0017). The look:
ink and warm white, with gold only as a mark (ADR-0036), and flat warm tints
on white cards (ADR-0045). Fonts: each device's own font for words, and Anek
Malayalam, one file in the repo, for headings, car names, plates and big
numbers (ADR-0037). The printed papers, the bill and a shop's statement, have
their own, Bill Sans, inside each PDF and on its page (ADR-0039).

- Tokens: `static/css/tokens.css`, the only home of every colour and size. One
  exception: a printed paper keeps its paper sizes, in millimetres and points, in its
  own files, because they belong to the paper's design, not to the screens (ADR-0032):
  `static/css/paper.css` for what every paper shares, then the bill's `sheet.css` and the
  statement's `statement.css` in their apps. The server's PDF reads the same files
  (ADR-0039). Its colours are tokens of its own, so a change of the screens' look never
  changes a paper (PRINT-21).
- A printed paper has a page that shows it, scaled down whole on a phone, with the ways
  it leaves beside its title, by the device and never by the role: on a computer Share and
  Download PDF, on a phone Share alone. Open PDF is behind the three dots, and on a phone
  Download PDF too (`static/css/paper-page.css`, `static/js/paper.js`,
  `templates/components/pdf_buttons.html` and `pdf_rows.html`). Its PDF's template extends
  `templates/paper.html`, and `apps/core/pdf.py` makes it.
- Components: `static/css/components.css`: card (with a status edge), button, field, a
  figure's box, the names under a box, status badge, a row of chips, plate, back control,
  payment row with its day, confirmation card, form card, list search, card menu, period
  filter, a figure's tile, a list's car card, a title's count and a list's pages, words
  for a screen reader only, info button, and the screen states below. What only the shops'
  and the stock's pages share is in `static/css/page-parts.css`, so no other page loads it:
  a page's head, the top block of a page about one thing and the panels under it, and what
  is turned off at the end of its list. Each holds what v1's held, in our look (ADR-0036).
  A card over the page opens and closes with `static/js/dialog.js`.
- A card menu, a car's actions behind its three dots on the live board, the
  Completed list and the job card's head, is a `<details>`, so it works with no
  script, and `static/js/card-menu.js` keeps one open at a time. A row's colour
  says what it does: green for done or go on, amber for a wait, an undo or one to
  take care with, like Turn off or a count, red after a thin line for one that ends
  a card or cancels a bill, ink for the rest.
  The bill page's three dots are the same menu. A row that asks
  first is a link to a page that sends its card open, so it works with no
  script too.
- The price or the cost of one says what one is. Where one product is in view, it says the
  product's own unit after the figure: per litre, on a chip in a box and under the figure
  in a tile. A list of products, like New purchase's, says it on each row, under a heading
  that says Price for one. Where no single product is in view, like a spare part's price,
  it says "per unit" after its name, small and grey, inside the same label or heading
  (`templates/components/per_unit.html`): the eye reads Shop price, and a screen reader
  says all of it. A money box says that by itself when its field has `is_per_unit`
  (`apps/core/money.py`).
- A box to type in is the same on every form, and the one in use is a little warm inside
  its ring. There is more air between two fields than inside one, so a name, its box and
  its hint read as one group. A figure a person types stands firmer than words. The job
  card's boxes keep their own marks for empty and changed (JOB-47, JOB-48).
- A box for a figure says what it counts (`templates/components/figure_box.html`): a rupee
  sign at its start for money, and at its end a product's unit, or the percent sign, on a small
  chip of sand. The chip has one word for each unit, the same beside every number: litre, piece,
  metre or kg.
  On a new product's card nothing stands there until the unit is chosen, and then the
  boxes beside it follow (`apps/inventory/static/inventory/unit.js`).
  The box is a label, so a finger on the sign or on the chip is in it too. The figure in it
  has no width of its own, because one that kept its own pushed a card past the edge of a
  narrow phone.
- A hint steps back, and never loses a fact. It is smaller than the name above its box, in a
  lighter grey, and its last line is not left with one word alone. It stands under its box,
  or under the whole row when two boxes stand side by side (`hint_below` in
  `templates/components/field.html`), never under half of it, where it breaks into short
  lines. Its words say only what is true for the thing on the screen, and never say again
  what the box says itself. A fact to act on, like what a cancelled bill said, is no hint,
  and keeps its size.
- A button's words never break over two lines. Where a row is too tight, the button goes
  to the next row, as an owner's Settle bill does on a phone. One that is longer than the
  narrowest phone is wide gets smaller words there, as a figure does.
- A pop-up, like a part's dates box or the names under a box, opens in the
  browser's top layer (a popover, or a card over the page), never as a box
  inside a scrolling table. A table can cut it off: v1's dates box worked in
  Chrome and was cut off on the iPhone.
- The names that a box offers as a person types stand in a list of our own, the same for every
  such box (`docs/rules/names.md`). `names_box()` (`apps/core/forms.py`) brings the box with its
  list (`templates/components/names_box.html`), and `static/js/name-list.js` opens it: right under
  its box and as wide as it, or wider when that is narrow, like a job's on a phone, and over it only
  when that side alone has the room. It stands in the
  part of the screen that shows, because a phone's keyboard takes the lower half. Of more than
  eight names the last one that shows is cut in half, which says there are more where no scroll bar
  does. The name that is in the box, or that the arrow keys are at, is soft gold, in the ring of
  whatever the keyboard is at. A name found by another word says which, small and grey under it. One
  that would be a new record, like a new category, has a plus and gold words, and stands under the
  workshop's own. It is never the browser's own list: each browser puts that somewhere else. A short
  list that never changes, like Unit, is a select box, whose picker a phone does best.
- A box with a word to look at again, like a job's that nobody knows, has a small amber mark at its
  end, Check spelling (`.marked-box`), or on its lower edge where it is too narrow for both. It shows
  only once the person has left the box, lies over the box and moves nothing, because the tap that
  leaves a box is on its way to something under it, and a tap on the mark goes to the box. Red stays
  for what stops a save.
- A list search finds as the person types, 300 ms after the last key, as v1's
  lists did. Only the list under the box changes, never the box. The address
  follows the search with no new step for Back, and a newer search stops an
  older one. A status line tells a screen reader how many were found. An
  answer that fails changes nothing: the next key tries again. Enter loads the
  list's page, and with no script it is the only way. Every list's box is
  `ListSearchForm` (`apps/core/forms.py`), which names its page and the part
  its answer replaces.
- A row of chips filters a list by one thing, like the live board's mechanics
  and the Stock list's Low stock: links, each with how many it shows, exactly
  one lit, on one line that scrolls sideways (`templates/components/chips.html`,
  `static/js/chips.js`). The list gives each as a `Chip` (`apps/core/pages.py`). A chip
  whose list waits for someone, like Low stock, has its count in a soft amber bubble while
  there is any: never red, because red is money to pay and None left, and never a bare dot,
  which marks the page you are on.
- A long list's Previous and Next are the same on every list
  (`templates/components/list_pages.html`).
- A long list of boxes typed from a paper, like New purchase, has two helps for
  the hands: Enter goes to the next box and never saves, and leaving with
  something typed asks first (`static/js/box-list.js`). A
  form asks for them with `data-box-list`, its button has `data-after-boxes`, and
  a page that came back with what was typed says so with `data-unsaved`. The row in
  use is soft gold, and a row with something typed is sand, so a person keeps their
  place against the paper.
- A row with more boxes than a phone has room for swipes sideways, the same for every
  section like it (`static/css/long-row.css`, `static/js/long-row.js`): New purchase's
  products, a job card's jobs for who prices them, and later its parts. Its number stays
  pinned at the left. Once a swipe has taken the name away, it stands on a chip at the top
  of its own row, the boxes go down a little to give it room, and the lines between the rows
  never move; a name too long for the screen loses its middle, never its end. A name that is
  typed in its row, like a job's, stands on the chip as it is typed, and at once when its
  box is too short for it. Where a whole row fits, as a job card's jobs do from 640 pixels,
  it stands still, with no number and no chip. The box in use comes into view whole, with
  the cell that belongs to it, and a row that a person swipes by hand stays where they put
  it. Under a mouse nothing moves until something is typed: a box that was pressed is in
  view, and it may be pressed a second time, to pick its whole figure. What is wrong with a
  row stands under it, held at the left. On a touch screen a bar under the rows says how
  much more there is and where you are, because a phone hides its own and an iPhone lets no
  page show it (`templates/components/long_bar.html`); it holds on to the screen's foot
  while the rows are in view, and it is a sign, never a handle. A row or a table that only
  needs the bar, like Record a payment, a shop's purchase history and Parts in hand, has
  just that. With room for all of it the row stands still and no bar shows, and on a wide
  card the number goes too. A card that holds such a bar cuts its corners with `overflow:
  clip`, never `hidden`.
- A row that is typed with only one of the two figures it needs says so in its own place,
  under it, with the empty box marked, once the person has left it: never while they type,
  and again when the page is sent. After a press the words come only when it is over, with
  the second one of a double-click, because they move what stands under them, and a button
  that moves away is never pressed. Once the row holds something else, they go. The bill's
  date over the rows, and its total and the boxes under them, do the same.
- A page that asks before it is left with something typed, those lists and the job
  card, asks on our own card, Not saved yet, with Stay here and Leave without saving
  (`templates/components/leave_card.html`, `static/js/leaving.js`): for a tap on a
  link, and on a button that saves something else. The browser asks by itself about
  its own ways out, a reload, a closed tab and Back, where it can. An iPhone's never
  does, and no page can stop them, so there they still lose what was typed.
- A long page asks a question at its own place, as soon as it is known, never on a card
  that hides the figures it is about (STOCK-37): on New purchase, a count under its
  product's row, a bill that is here already under the two boxes that found it, and what
  the bill's total leaves to explain under that total. It
  stands in soft amber with its answers in it (`.ask-here`), and turns calm sand once it
  is answered, so what is left shows at one look. An answer goes with what it was about:
  about anything else the question stands open again, with nothing picked. A save with
  something still open saves nothing: the page comes back at the first thing that needs
  the person, and over its button it says how many are left, fewer as they are done. A
  question that comes above the box in use, or a line above a tick that was just pressed,
  never moves it, because the page scrolls by as much (`holdStill()`,
  `suppliers/purchase.js`), and in its first half second a question takes no press, because
  one may be on its way to what stood there (`.ask-here__ways`, `suppliers/purchases.css`).
- Boxes that most papers do not need, like the two under a purchase's total, stand on the
  page out of sight, and open where the figure that needs them stands (`.bill-left`). They
  start with what to check first, because a product that was left out looks just like a
  charge. They stay while one of them holds something or a person is at one, so none goes
  from under a hand, and they are drawn once: only the words round them change as a person
  types.
- A card that asks before a save shows what does not match and says what to check,
  and it sends a person who typed wrong to the box first, because a slip is the
  likeliest reason. Its buttons say what is right or what they do, never only Yes
  or No, so after a slip no button is true. Enter in a box never presses an
  answer: a plain send stands first (`templates/components/enter_first.html`), so
  the card asks again. The notice after the save says what the answer did, with
  what was there before (KNOWN-13, KNOWN-21).
- A card or a page that comes back refused gives the keyboard to its first wrong
  box, which brings it into view (`point_at_the_problem()`,
  `apps/core/forms.py`). One that comes back with a question at its end gives it to
  the question, so nobody thinks that nothing happened (`point_at_the_question()`).
- A list that filters by date has the period filter (`docs/rules/period.md`,
  `templates/components/period.html`): a `<details>`, as the card menu is, so it
  works with no script. Its button stands beside the list search, as tall and
  with the same edge, and names the period chosen; its list is the card menu's
  panel and rows, in v1's groups with a thin line between them, a tick on the
  period chosen, and Custom range opening From and To beside their words, then
  Apply. On a phone the list opens as wide as the page's head; elsewhere it hangs
  from the button. Each period is a link that keeps the search, and the search
  as it is typed keeps the period, from its form's hidden keys. The page reads
  it with `PeriodForm` (`apps/core/forms.py`).
- A card for one row of a long table, like a part's behind its pencil on a
  shop's page, comes from the server when it is asked for, so the page never
  holds a card for each row; so does a long list behind a button, like a
  shop's payments. The pencil is a link to the card's own address: htmx asks
  for the card alone, and it opens over the page as it was left. With no
  script, or when that ask fails, the link opens the page with its card open.
  After a save the page comes back to that row, lit in soft gold, so a shop's
  paper is checked line by line (SHOP-38).
- The payment row, Record a payment on a shop's page, is one row in the order
  it is filled, which swipes sideways on a phone, with the bar under it, and never
  wraps, with Pay as its last box (SHOP-50). A box that is seldom needed, the discount, is not in
  the row until a small button under it opens the box in its place
  (`suppliers/pay.js`), so the row stays short and nobody has to think about it.
  One thin gold line goes all round its card, and v1's light travels on that line
  only while something is to pay. Motion with no
  end is always a transform, which the device's graphics turn: a gradient that
  turned by itself kept the page at work with nobody there. A row of boxes has
  no room for an error, so what is wrong shows under the row, named by its
  box, and `static/js/box-row.js` brings both the box and its words into view:
  Safari stops at the caret. Add a part shows its errors so too. It has more
  boxes than a page has room for in one row, so they stand on two rows, and in
  two columns on a phone, and its Save always shows (SHOP-37).
- What the server works out while someone types, like the price for one on New purchase's
  rows, what it says of the total, a job card's labour charge and its total (JOB-76), and
  what is left to pay after a payment (SHOP-89), which stands on a flat sand tile under its
  boxes: when a person acts on its figure and the line does not name what it was worked out
  from, what an older figure gave goes out of sight, for a screen reader too, until the
  answer is here, and its place stays. So on a slow network, or with none, it never passes
  for the true one. Fading it is not enough: pale words are hard to read, and a screen
  reader still reads them as true. An ask that failed goes again by itself
  (`static/js/ask-again.js`).
- The day money moved is a chip, not a box, because it is almost always today:
  Today in grey, any other day in amber. The browser's own date box lies on
  it, see-through, so a tap opens the device's picker. The tag `date_chip`
  (`apps/core/templatetags/date_chip.py`) writes it and
  `static/js/date-chip.js` keeps its words, on the settle box, Change payments
  and Record a payment.
- A question about money shows on lines of their own, in a warning's amber, what a
  person must not miss: a day that is not today, an advance (SHOP-52), or a like
  payment that is saved already (SHOP-90). Its Yes sends back all that it said of
  the account, so when one of those figures is no longer true nothing is saved, and
  it asks again.
- A switch between two ways to see one list, like Ordered and Received on a
  shop's page, is two links in one flat sand box, the chosen one a gold tile
  with a thin dark line. The address keeps the choice (SHOP-28).
- A file box is the browser's own, so it names the file chosen and opens the
  phone's own picker; only its button takes our look (`::file-selector-button`,
  first on the Workshop profile). After a refused save it comes back empty,
  because a browser never keeps a chosen file, so its error says to choose the
  file again.
- Icons: Lucide, only the ones we use, in `static/icons/icons.svg`
  (ADR-0018). An icon never carries meaning alone. Icons go on section
  titles, on buttons, and on the few things that appear on many screens
  (the mechanic, photos, dates), always with the same icon. Never on
  every form label.
- See them all, in every state: `design/lab/system/`.
- The tab bar, the menu and the sidebar: `static/css/app.css`. Every page
  of the app builds on `templates/app.html`, which brings them; the
  sign-in steps, the sign-out card and the state pages do not
  (`docs/rules/roles.md`).

---

## Design principles

The aim: people are glad to open the system, understand each page at first
sight, and a new workshop is impressed in the demo. Premium comes from
polish, not decoration.

- **Calm and fast.** Every effect must help the task; if it only
  decorates, it goes.
- **One main thing per screen.** The most important number is the
  biggest thing on it.
- **Colour means status, never decoration.** Green is done or paid; an
  amount still owed is never green.
- **Gold is a mark, never a status.** It is our ambers' colour family, so it
  stays in thin lines, the frame's and the one round Record a payment, and in
  small marks, like the dot of the page you are on, and it is never a word:
  2.44 to 1 on white. The dark gold, 5.36 to 1, is for links, the focus ring
  and small accents, like the words of a lit chip (ADR-0036).
- **Money has two colours.** What is still to pay is red, and what was paid
  is green, as v1 showed them; amber is for what waits, like a part paid in
  part (ADR-0045). A loss is red too, with its word, like a product sold below
  its cost.
- **A figure stands on a flat warm tile.** On a white card, with white gaps
  between the tiles: sand for a plain figure, soft red for what is to pay,
  soft green for what is paid or done. No gradient and no dark block. A
  figure never breaks over two lines: on a narrow phone it gets smaller, and
  its tile is never narrower than it, so one with no room beside another, like
  a crore with its paise, takes a row of its own (ADR-0045).
- **Sand stands only on a white card.** A quiet box, like a plate, a count, a
  note or a plain badge, is sand on a white card. Sand does not show on the
  page itself, on a car's own tint or on the amber head of an unsaved job card
  (1.01 to 1.10 to 1), so there the same box is white with a thin line
  (`--line-quiet`), as the back control is. A plain notice stays sand on the
  page, because it has a line of its own. A status badge keeps its tint
  everywhere: it shows by its hue, which sand does not have.
- **v1's layout first.** A screen starts from v1's layout, in this look, and
  changes only what is crowded or breaks a rule (ADR-0045, `CONTRIBUTING.md`,
  UI lab).
- **Motion only with a purpose:** CSS only, moving and fading only, and
  none when the device asks for less motion.
- **Delight at key moments:** a friendly empty state, a clear success with
  its sound, loading shaped like the content.
- **Measured, not guessed.** The new job card's page, the heaviest of the
  pages whose size does not grow with the data, has a size limit that CI
  checks, one for Floor and one for who prices the work, whose page holds
  more (`tests/e2e/test_speed.py`). Floor's time on a slow phone, Chrome set
  to Lighthouse's Slow 4G with a CPU 4 times slower, is measured on the
  laptop at the end of each phase: 2.7 seconds, last measured on 2026-12-02.
  The staging trial (Phase 8) measures every go-live screen on the floor
  tablet, and confirms or changes the limit.

## Devices and their users

All are recent models.

- Owners: mostly iPhones, some Android phones; iPads at home
- Floor team: Android tablets
- Office: a Windows laptop

What this means:
- Two browser engines matter: Safari's (every browser on an iPhone or iPad
  uses it) and Chrome's (Edge uses it too).
- On an iPhone or iPad, push alerts work only after the app is added to the
  Home Screen.

A light theme only: the workshop is well lit, and dark text on a light
screen reads best there. A dark mode can come later as a second set of
token values, so components never hold a raw colour.

Every screen works at phone, tablet and laptop widths. The real users try
every go-live screen on their own devices in the staging trial, before
go-live (Phase 8). Until then the lab's choice stands (`docs/design/`).

Every screen uses one frame: up to 1,200px wide, with 16px at each side on
a phone and 40px from 768px wide, and 16px between boxes. A card has 18px
corners, a card over the page too; a box to type in, a tile and a notice have
12px, and a button 8px; a chip and a plate are pills. A wide screen fills a laptop;
it never gets its own width or spacing. On a laptop with a mouse, from
1,232px wide, the frame sits beside the 240px sidebar, never under it
(ROLE-40).

## Screen states

Each state is designed once, as a shared component, and every screen uses
it. A screen is not done until it handles every state that can happen on it.

| State | What the person sees |
|---|---|
| Loading | A loading sign. The save button stays locked until the answer comes. A send that never leaves the page, like one a person stopped, frees it after 15 seconds. |
| Slow network | The same as loading. The server never saves the same thing twice (`docs/ARCHITECTURE.md`, Saving once). |
| Empty | That there is nothing here yet, and the next step (for example, add the first job card). |
| No search results | That nothing matched the search, with a way to clear it. |
| Form errors | Each error next to its field, in plain words. What was typed stays. |
| Success | A short confirmation, with its sound. |
| Server error | That something went wrong and nothing was saved, with a way to try again. |
| Not found | That the page or record does not exist. |
| Permission denied | That this role cannot open the page. None of its data is shown. |
| Session expired | The full sign-in page, never inside part of a page, saying what was not saved. |
| Offline | That there is no internet. A save says "Not saved", and nothing is sent again later by itself. The page stays as it is, with everything typed, and its button is free for the next try. |

The components, in `static/css/components.css`:
- Loading: the progress bar at the top (`.progress`) and the busy button
  (`aria-busy`, set by `static/js/busy.js`, so a form sends once); loading
  rows (`.skeleton`) for a part of a page that loads after the page. For a
  part of a page that changes, the bar shows only after 250 ms
  (`.progress--part`), so a fast answer shows none (v1's).
- Empty and no search results: `.empty`.
- Form errors, success, a failed save, session expired and offline on a
  save: the notice (`.notice`), with the field errors for a form. A page
  shows the server's messages as notices with
  `templates/components/notices.html`.
- Offline on a save: with no internet the browser would put its own error page
  in the place of ours, and everything typed would be gone. So before a form that
  saves is sent, `static/js/busy.js` asks the server whether it answers
  (`/health/`), for 6 seconds at most. With no answer nothing is sent, and a
  notice says so (`templates/components/not_sent.html`): at the top of the screen
  on a page, under the button in a card. It says so in other words when the
  server answers that it cannot work. A card closed while the server is asked sends
  nothing. What htmx sends by itself, like New product's card or a product that was
  found on New purchase, says so with the same notice when it fails, and stays as it is.
  The price is one short trip more for each save. The browser's own `navigator.onLine`
  cannot tell: with the Wi-Fi on and no internet behind it, it says there is one.
- Server error, not found, permission denied and offline: a page of its
  own (`.state-page`). The first three are `templates/500.html`,
  `404.html` and `403.html`.
- The sound (`static/js/sound.js`, from v1): a short tone for a notice
  that carries `data-sound-tag` (success, error or warning; info stays
  silent), one per page, and a quieter tone when a confirmation card
  opens. It is on unless a device turns it off, with the Sounds switch
  in the app's menu.

## Numbers and dates

Indian numbers and dates on every screen, from one file
(`apps/core/formats/en/formats.py`), read by Django's own filters. The rupee
sign is written in the template, before the number.

| Money | In a template | Looks like | Where, and why (v1's reasons) |
|---|---|---|---|
| Whole rupees | `floatformat:"0g"` | 45,23,678 | A headline or a total on a report, read at a glance. Half a rupee rounds up |
| Paise when there are any | `floatformat:"-2g"` | 1,200 or 499.50 | A ledger or list row: a row shown as 500 when 499.50 left the till cannot be matched to its bill |
| Paise always | `floatformat:"2g"` | 17,800.00 | A printed paper: in a column a customer or a shop adds up by eye, 1,200 beside 1,919.00 reads as a different kind of number |

- An empty amount shows nothing, so a part not yet costed never prints 0.00
  as if it were free.
- A number with no filter stays plain, so a year or a phone number is never
  split. Money always takes one of the styles above.
- A money box opens with a plain number with no commas, like 147500 or 1250.50, ready
  to type over. A person may type the number as a bill prints it, 1,47,500 or 20,603.39,
  and a quantity with its zeros, 16.000; a comma that groups nothing, like 2,95, is refused
  (ADR-0047). It is a text box with a number keypad (`inputmode="decimal"`), never
  `type="number"` (ADR-0029).
- The short figure for a big number on a phone (45.2L, 4.57Cr) comes with
  Profit. The exact number always stays beside it.

| Date | In a template | Looks like | Where |
|---|---|---|---|
| Date, the default | `{{ date }}` | 3 Oct 2026 | Every screen, unless a line below says otherwise |
| Short date | `date:"SHORT_DATE_FORMAT"` | 03/10/2026 | The boxes and rows of the job card, and lists with little room |
| Date and time | `{{ datetime }}` | 3 Oct 2026, 3:05 PM | Alerts and change history, in India time |
| Time | `time` | 10:25 AM | When a product was counted, in the question about its goods (STOCK-11); when a device code stops working, on its card (SIGN-54); when a wait on the sign-in page ends, rounded up to the next whole minute (SIGN-68) |
| Time since | `naturaltime` (Django's humanize) | 12 minutes ago | When a device was last used (SIGN-62), as v1's Last Seen. Over a day it says 2 days, 3 hours ago |
| Month | `date:"YEAR_MONTH_FORMAT"` | October 2026 | Salary |
| Day and month | `date:"MONTH_DAY_FORMAT"` | 3 Oct | The job list and the live report |
| Day in a sentence | `short_day()` (`apps/core/days.py`) | 19 Dec, and 19 Dec 2025 when it is of another year | A question or a notice about a count or a bill, so a year typed wrong shows (STOCK-11, STOCK-48) |
| Paper date | `date:"j-M-Y"` | 3-Oct-2026 | The printed papers and their PDFs, as on the workshop's own bill (PRINT-14) |
| Date range | `range_words()` (`apps/core/periods.py`) | 1 to 12 Dec 2026 | A custom period's button, as short as it stays clear (PERIOD-10) |

- A typed date is read day first: 10/11/2026 is 10 November. Month first is
  refused.

## Help notes

A help note is a short line that explains how the system works, for
example "This payment clears the oldest unpaid amount first." Once a
person knows the screen, it only gets in the way, so:

- **Behind the info button:** a note the person does not need to fill the
  form right or to make a decision. The button (an "i" in a circle) sits
  beside the title it explains; a tap shows the note under the title, and
  another tap hides it.
- **Always on the screen:** every note on a report page (the owner
  dashboard, Deep analysis), a warning before an action, a rule for what
  to type, an error, and a fact (a count, or how a figure is worked out).
- **How a note is written:** one or two short sentences in everyday words,
  checked against v1's code so it stays true.

## Accessibility

The target is WCAG 2.2, level AA.

- Contrast: at least 4.5 to 1 for normal text, 3 to 1 for large text and
  for controls. A box's edge is 3 to 1 against what is around it.
- Touch targets: at least 44 by 44 pixels. This is stricter than AA, which
  asks for 24. A control that looks smaller gets an invisible band that
  makes it 44 to a finger.
- Labels: every field has a visible label. In a table it is the column
  heading, and in a list of rows the section title. Two exceptions, both
  v1's: the list search (its search icon and hint say what it is) and the
  payment row's date (its calendar icon and the date itself). A screen
  reader hears a label on every box. A label names the first box with its
  id, so no two boxes on a page share an id: a second form with a box of
  the same name takes ids of its own (`auto_id`, like `cancel-reason`).
- Focus: a box that gets the keyboard focus is never hidden under a
  pinned header or column; scroll padding keeps it clear.
- Reflow: no sideways page scroll at 320 pixels wide. A wide table
  scrolls inside its own box.
- Checked in CI: every page, as every role that may open it, at 320, 375,
  768, 1,232 and 1,280 pixels wide, in Chrome's engine
  (`tests/e2e/test_accessibility.py`): the contrast of text and of a
  field's edge, every tap 44 pixels where a finger lands (an invisible band
  counts), no sideways scroll, no figure and no button's words broken over two
  lines, no figure past its tile's edge, no hint under half a row, no id used
  twice and none named that the page does not have, and no sand off a white card.
  From 1,232 pixels a mouse gets the sidebar, so the page beside it is measured
  where it is narrowest. The menu is opened once for each role, at 320 and 375.
- Checked by hand: every lab page and every new screen at those widths,
  with the keyboard, and what shows only after a tap, like a card over the
  page, or in a state the test does not make, like Office's line past the edit
  window. Not tried yet: a screen reader, and the real devices (in the
  staging trial).
