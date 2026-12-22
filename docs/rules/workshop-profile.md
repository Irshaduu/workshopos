# Rules: workshop profile

The rules of the Workshop profile module (`docs/MODULES.md`): an owner's page of what a branch
prints about itself, its letterhead. New in v2: v1 typed the client's details into four
templates (PRINT-17). What the bill prints from it: `docs/rules/printed-bill.md` (PRINT-17 to
PRINT-19). Why its records live in `workshops` and its page in `billing`: ADR-0040. Words:
`docs/GLOSSARY.md`. The code: `apps/workshops/` (the letterhead and its logo) and
`apps/billing/` (the page).

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed** (and what
  changed), or **new** (v2 only).
- Every rule is built with this module, unless it says when.

## Who may open it

- **PROFILE-1** Only owners open the Workshop profile and save it. Office and Floor are not
  allowed. Showing the page and saving it are two permissions, so a read-only role added later
  can never save (ROLE-5). *New (decided 2026-12-12: an owner's page).*
- **PROFILE-2** The page is its branch's own: it shows and saves the letterhead of the branch it
  opens in. A letterhead of another workshop or another branch is never found. *New
  (ADR-0028).*

## What it holds

- **PROFILE-3** A letterhead holds the logo; the address, up to 3 lines of up to 50 characters
  each; the phone; the email; and the contact the bill's foot names, with a name and a phone.
  Any of them may be empty, and each prints only when it is filled (PRINT-17). *v1, changed:
  v1 printed four fixed lines (the road and locality, the PIN, the phone and the email) and one
  named contact with the workshop's phone.*
- **PROFILE-4** The address is kept line by line, as it prints: empty lines go, and so do
  spaces at the ends and double spaces. 50 characters fill a printed line beside the bill's
  title block. *New (measured 2026-12-12: 50 capital letters take 89 mm of the 100 mm there).*
- **PROFILE-5** A phone is kept as it prints, with the owner's own spacing, like +91 90000
  00001 or 0400 0000001: 7 to 15 digits, with spaces, dashes and brackets, and a + only at the
  start. Spaces at the ends and double spaces go. *New: a customer's contact number is tidied to
  one spelling instead, so it can be found again (JOB-30); a printed phone is only read.*
- **PROFILE-6** The email is one email address, up to 60 characters. *New.*
- **PROFILE-7** A contact's name needs the contact's phone, because "please contact" with no
  number helps nobody. A phone alone is fine. The name is tidied as a staff member's is
  (STAFF-6). *New.*

## The logo

- **PROFILE-8** A logo is a PNG or a JPEG. Pillow reads the file itself, and only as one of
  those two, so a file is never judged by its name, and no other kind of file reaches a reader
  (ADR-0039). A phone's photo can hold a second picture behind its first, which Pillow calls MPO:
  it is a JPEG, and its first picture is kept. Anything else, or a broken file, is refused in plain
  words. *New.*
- **PROFILE-9** A logo file is at most 5 MB, and at least 300 pixels wide, so it prints
  sharp. A file of more than 16 million pixels is refused before it is opened, so a small file
  that would unpack into a huge picture never fills the server's memory. *New.*
- **PROFILE-10** A logo is kept as Pillow saves it again: turned the right way up, in the
  colours every screen and the PDF expect (sRGB, turned from the file's own colour profile when
  it has one), shrunk to fit 800 by 400 pixels when it is bigger, a PNG as a PNG with its clear
  background, and a JPEG as a JPEG. Saving it again leaves out everything else the file held,
  like a phone's location. 800 pixels is over 300 dots an inch at 56 mm (PRINT-18), and every
  PDF stays quick to make. *New.*
- **PROFILE-11** The logo is kept in the database, with its letterhead, not as a file on a
  disk: the server's PDF reads it from there (PRINT-6), and the database's backup holds it.
  *New (decided 2026-12-12).*
- **PROFILE-12** A new logo takes the old one's place. Remove the logo takes it away, and the
  bill prints the workshop's name again (PRINT-17). A new logo with Remove the logo is refused.
  A browser never keeps a chosen file, so after a refused save the file box is empty, and its
  error says to choose the file again. *New.*

## Each save kept

- **PROFILE-13** Each save keeps a new version of the letterhead, with the moment it was saved.
  A saved version never changes and is never deleted, so a settled bill always prints the
  letterhead it was settled with (PRINT-19). *New (decided 2026-12-12).*
- **PROFILE-14** A save changes only what this person changed since the page opened, so two
  owners saving at once never undo each other (ADR-0030). A save that changed nothing keeps no
  version, and says so. *New.*
- **PROFILE-15** A save is kept once, however many times it is sent: the page makes the new
  version's key when it opens, and puts it in the form's address (`docs/ARCHITECTURE.md`,
  Saving once). An old page sent again with something else in it, a box typed back to what the
  page opened with too, saves nothing, and the page says so and shows the letterhead as it is
  now. *New.*

## On the page

- **PROFILE-16** The page shows the letterhead as it prints, from the same template as the
  bill's head and foot (PRINT-2), so an owner sees it before there is any bill. With none saved
  yet, it says that bills print the workshop's name. *New.*
- **PROFILE-17** The logo's picture has its own address, for the bill page and this page. Only
  the roles that see a bill or this page get it, and only for a letterhead of their own
  workshop and branch. *New.*

## Left out for now

- A second branch's letterhead: with Branch screens (After). Its owner fills it on this page,
  in that branch; a way to start from the first branch's letterhead can come then.
- The GSTIN and the legal name on the letterhead: GST (Phase 9).
- A colour of the workshop's own, and a switch to print the name beside the logo: Bill designs
  (SaaS), only if workshops ask.
- A page of the letterhead's past versions: with the change history screen, if owners ask.
- The other printed papers under the same letterhead (estimates, the service history sheet): with
  their modules. The shop statement has none: of the workshop it prints only the name (SHOP-80).
