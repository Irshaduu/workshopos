# Rules: sign-in

The rules of the Sign-in module, and of Logins and devices in Staff logins and
devices (`docs/MODULES.md`), taken from v1 and checked in v1's code. Why each
choice was made: ADR-0025, ADR-0027 and ADR-0034. Words: `docs/GLOSSARY.md`. The
code: `apps/accounts/`.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number. A rule that
  went keeps its ID, with why.
- Each rule says where it comes from: **v1** (kept as it was), **v1,
  changed** (and what changed), or **new** (v2 only).
- Every rule is built in Slice 1, unless it says when.

## Who signs in, and how

- **SIGN-1** One sign-in page for every role. It names no role and links
  to no other way in. *v1: `login_view`, "the one door".*
- **SIGN-2** The page's one box takes an email or a device code. An owner's
  email goes on to the code step, and any other email is told so (SIGN-15);
  anything that is not an email is read as a device code, which signs the
  device in (SIGN-50 to SIGN-61). *v1, changed: v1's box took an email or a
  username, and then a password (ADR-0027).*
- **SIGN-3** An owner signs in with their email and a 6-digit code sent to
  it. An owner has no password. *v1, changed: v1 owners had a password,
  and an emailed code only reset it. v1's owners already used the code
  instead: they asked v1 to hide its Change password link.*
- **SIGN-4** Every owner has an email. A workshop cannot get an owner
  without one. *v1, changed: an owner with no email signed in with a
  username.*
- **SIGN-5** A member's username never signs them in, whatever password
  comes with it, and the try does not count towards a lockout. Only platform
  staff have a password (SIGN-35). *v1: `resolve_login_identifier`, and its
  tests, for owners; changed: no member has a password now (ADR-0027).*
- **SIGN-6** Office and Floor sign in with a device code made by an owner
  (SIGN-50). They have no password and no email, and type no username. *v1,
  changed: v1 gave them a username and a password, set by an owner
  (ADR-0027). v1 also took a mobile number, which was not in use.*
- **SIGN-7** Every username starts with its workshop's short code and a
  dot, like `ab.floor`. So it stays unique on a shared server, and when a
  workshop moves to one. Nobody types it now: a login with no name of its
  own is shown by the part after the dot, like Floor (SIGN-62). *New.*
- **SIGN-8** A short code is 2 to 8 small letters or digits, set when the
  workshop is made and never changed. No two workshops on a server share
  one. *New.*
- **SIGN-9** Usernames are unique on the server whatever their capitals:
  `AB.Floor` and `ab.floor` are the same username. Emails too. PostgreSQL
  refuses a second one. *v1, changed: v1 checked this only in its forms.*
- **SIGN-10** Capitals never matter when signing in: an email in any
  capitals finds its owner, a device code's capitals never matter (SIGN-52),
  and a platform staff username in any capitals finds its account. *v1,
  changed: v1 matched usernames exactly, so a wrong capital was refused.*
- **SIGN-11** Our sign-in page takes no password. At the Django admin's
  page, a wrong username, a member's username, a turned-off account and a
  wrong password all get the admin's one answer, and the password hasher
  runs anyway, so the answer never tells which usernames exist. *v1:
  "Invalid credentials."*
- **SIGN-12** Someone already signed in who opens the sign-in page goes to
  the home page. *v1.*
- **SIGN-13** After signing in, a person goes to the page they first asked
  for, if it is on this site; otherwise to the home page. *v1:
  `_safe_next`.*
- **SIGN-14** A button shows it is busy after the first tap, and a second
  tap sends nothing. So a double tap never spends two tries, and never
  sends two codes. *v1: the guard in `base_auth.html`.*

## The owner's code

- **SIGN-15** The email step says whether an owner signs in with the email.
  An owner's email goes on to the code step, which says in one quiet line,
  with the email typed: "We sent a code to (the email)", with Change beside
  it, and no coloured box, because nothing went wrong. After Send a new code
  it says "We sent a new code to (the email)". Any other email stays on the
  page, kept in its box: "No owner signs in with this email. Check it, or try
  another one." A turned-off owner's email, and the email of a login that
  does not sign in by email, get that answer too, and no code. *v1, changed:
  v1's reset, and ADR-0025, gave one answer for any email, so owners with
  several emails got stuck (ADR-0034).*
- **SIGN-67** A browser that types 5 wrong emails in 15 minutes waits, and is
  told when it can try again: "Too many wrong emails on this device. Try
  again after 3:05 PM." The fifth says so at once. While it waits, no email
  is looked up, an owner's too, so the wait itself never tells, and a try is
  not counted, so the time it was told never moves. One exception: an email
  this browser was already told is an owner's is still looked up, so Send a
  new code and Continue work at the time the page gave (SIGN-20, SIGN-68);
  the wait hides nothing there. Any other email still waits. It counts this
  browser only, so it stops a person, not a script, which can start a new
  browser for every try or send its tries all at once (the limit per
  internet address, Phase 7). A device code still signs in. *New
  (ADR-0034).*
- **SIGN-16** The code has 6 digits. It works once, for 10 minutes, and
  only in the browser that asked for it. *v1: `PasswordResetOTP`. Why a
  code and not a link: ADR-0025.*
- **SIGN-17** The code is in the email's subject line, so the phone's
  banner shows it without opening the mail. *v1.*
- **SIGN-18** The email names the owner's own workshop, and says: never
  share this code; nobody will ask you for it. *v1, changed: v1 used one
  name for the whole server, and had no warning against a trick call.*
- **SIGN-19** A new code ends the one before. *v1.*
- **SIGN-20** An account gets at most one code a minute, and 3 an hour,
  counted in the database. When it may not get one, the page says which
  limit, and when to ask again: "A code was sent to this email a moment ago.
  You can ask for another after 2:43 PM." or "3 codes were sent to this email
  in the last hour. You can ask for another after 3:27 PM." When this
  browser holds a code for this email that still works, the code step stays,
  so that code can still be typed. Otherwise the email step shows it, with
  the email kept, and a code step whose code no longer works closes. A code
  that stops working while no new code can go out, like after five wrong
  codes, says the limit too, never Press Continue. Send a new code says when
  it works again: "Send a new code after 2:43 PM". *v1, changed: v1 kept the
  account's limit silent, so it never told who has an account (ADR-0034).*
- **SIGN-21** Went with ADR-0034: the account's own limits are shown now
  (SIGN-20). This browser's count of code requests was kept only to show a
  limit without telling who has an account, and v1's code says it was not a
  security control, because clearing cookies resets it. *v1.*
- **SIGN-68** Every wait on the sign-in page says the clock time it ends, in
  India time, rounded up to the next whole minute, so trying at that time
  always works (SIGN-20, SIGN-56, SIGN-57, SIGN-67). A page stays open
  while an owner reads the email, and a clock time stays true. *v1,
  changed: v1 said a clock time only for its hour limit (ADR-0034).*
- **SIGN-22** Five wrong codes end the code. Each wrong code says how many
  tries are left. *v1.*
- **SIGN-23** A wrong code stays in its box, so one wrong digit can be
  fixed. *v1.*
- **SIGN-24** A code, of either kind, is kept only as a hash made with the
  server's secret key, never as the code itself. *v1, changed: v1 kept a
  plain hash, and a 6-digit code can be found from a plain hash in a few
  seconds.*
- **SIGN-25** If the email cannot be sent, the code is deleted, the page
  says the email did not go out, and the try counts towards no limit. The
  code sent before still works, so when this browser holds it, the code step
  stays, as in SIGN-20. *v1, changed: v1 had already ended the code before,
  so it went back to the email step (ADR-0034).*
- **SIGN-26** The code step cannot be opened without the email step. *v1.*
- **SIGN-27** The right code signs the owner in and ends every code of the
  account. *v1, changed: v1's code only let the owner set a new password.*
- **SIGN-28** When email fails, the developer can make a code on the
  server, for an owner who has started signing in, and give it to them by
  phone. *New.*

## A device code

Every other login signs in with a code an owner makes (ADR-0027).

- **SIGN-50** An owner makes a device code for one login, with New code on
  Logins and devices. Making one is a permission (`link_device`), owners only
  for now (ROLE-21). A code is never made for a login that signs in by
  email, like an owner's, nor for one that is turned off. *New.*
- **SIGN-51** The code is 8 letters from 20, with no vowels and nothing
  that looks like a digit (RFC 8628's example), shown in two groups of 4,
  like BCDF-GHJK. It is made with Python's `secrets`, never `random`. *New.*
- **SIGN-52** Capitals, spaces and the dash never matter when it is typed.
  *New.*
- **SIGN-53** It works once, for 10 minutes, on any device. A new code for
  the same login ends the one before. *New.*
- **SIGN-54** It is shown once, in the answer to New code, never in a
  redirect or a page that can show it again; a lost code is replaced by a
  new one. New code sent twice from one open page, by a double tap or a
  refresh, makes one code, and says one was made a moment ago. Copy and
  Share show only where the browser can do them. Share's message names the
  login, the address and when the code ends, so the person knows which login
  before typing, and the owner's chat keeps a record. *New.*
- **SIGN-55** A code that fails gets one answer, whatever the reason:
  wrong, used, ended, for a turned-off login, for a login that signs in by
  email, or not 8 letters from the 20: "That code does not work. Check the
  letters, or ask an owner for a new one." So the page never tells a
  stranger who signs in here. What was typed stays in the box. *New.*
- **SIGN-56** A browser that types 5 wrong codes in 15 minutes waits, and is
  told when it can try again: "Too many wrong codes on this device. Try
  again after 3:05 PM." It counts this browser only. An owner's email still
  goes on to the emailed code. *New.*
- **SIGN-57** The whole server takes no device code while 20 wrong ones
  came in the last 15 minutes, from anywhere, so a script that starts a new
  browser for every try is stopped too. The page says so in the same words
  to everyone: "Device codes are paused after many wrong tries. Try again
  after 3:05 PM." Devices already signed in, and owners' emailed codes, are not
  touched. The developer is told by a line in the log, with no code in it
  (Sentry or an email from Phase 7). A text that cannot be a code counts for
  neither limit. *New (2026-11-29).*
- **SIGN-58** Two devices that type one code at the same moment meet at a
  lock: only one gets in. *New.*
- **SIGN-59** Every code keeps who made it, for which login, when it was
  made, and when it was used. *New.*
- **SIGN-60** A code never appears in a log, an error report or a web
  address. It travels only in a POST body, the sign-in box is hidden from
  error reports, and the server keeps only its hash (SIGN-24). A code in an
  address signs nobody in. Share puts it into a message on purpose: the
  owner's choice. *New.*
- **SIGN-61** After a device code works, the device opens the page first
  asked for, or the live board, and says once what it became: "This device
  is now Floor. If that is wrong, tell an owner." *New.*

## Logins and devices

- **SIGN-62** Owners see every turned-on login of the workshop, each in its
  card with the devices signed in to it, in one column: the owners, then
  Office logins, then Floor, each by name. A login's role shows beside its
  name when the name is not the role's own word. A device shows its system
  and browser, how it got in (a sign-in code, whose device code, or a code
  made on the server), when, and when it was last used, the newest first. A
  device is the browser's own session with its login, so every sign-in makes
  its row and no signed-in device is missing. No internet address. Opening
  the page is a permission (`see_logins`), owners only for now. *v1,
  changed: v1's Control Hub showed the logins and the sessions apart, with
  the internet address (ADR-0027); its Security Hub listed the owners
  first.*
- **SIGN-63** Remove signs a device out at its next request, after a red
  confirmation card; only a new code brings it back. This device has no
  Remove: Sign out is in the menu. A device already signed out is said so,
  and a device of another workshop is never found. Remove is a permission
  (`remove_device`), owners only for now. *v1: Revoke, changed: v1 kept its
  own table beside Django's sessions, written by a middleware.*
- **SIGN-64** A bad day: a command for the developer on the server makes a
  device code for a login, like SIGN-28. It never makes one for a login that
  signs in by email, nor for one that is turned off. *New.*

## Lockout

For a password: the platform's own staff only, at the Django admin's page
(ADR-0027).

- **SIGN-29** Five wrong passwords in a row lock the account for 15
  minutes from the last one. *v1: `AccountLockout`.*
- **SIGN-30** A wrong password more than 15 minutes after the one before
  starts the count again at one. *v1, changed: v1 kept old wrong tries
  until a right password, so a few slips over several weeks could lock
  the shared Floor login.*
- **SIGN-31** The count is kept per account, in the database. One person's
  wrong tries never lock anyone else. *v1.*
- **SIGN-32** A locked account is refused even with the right password.
  Its tries are not counted, so the lock never grows longer. *v1.*
- **SIGN-33** A locked account gets the Django admin's one answer, like any
  wrong try. *v1, changed: v1's page said that the account was locked, and
  for how long; only platform staff have a password now (ADR-0027).*
- **SIGN-34** The right password clears the count. *v1.*
- **SIGN-35** The lockout guards every way in that takes a password, the
  Django admin's sign-in page too. Platform staff sign in only there. *New:
  in v1 no account could enter the admin.*

## Staying signed in

- **SIGN-36** A person stays signed in until 40 days after their last
  visit. Each visit starts the 40 days again. *v1: the owners' choice.*
- **SIGN-37** Closing the browser does not sign a person out. *v1.*
- **SIGN-38** A visitor who is not signed in, or whose session has ended,
  goes to the sign-in page, and back to the page after signing in. If they
  were saving something, the sign-in page says it was not saved. *v1, with
  v2's Session expired state (`docs/DESIGN.md`).*
- **SIGN-39** A request from inside a page (htmx) whose session has ended
  sends the whole page to the sign-in page, never just a part of it, and
  back to that page after signing in. *New (`docs/DESIGN.md`).*

## Signing out

- **SIGN-40** Signing out takes two taps: Sign out, then Yes on a
  confirmation card. One tap must never sign a mechanic out in the middle
  of a job card. *v1.*
- **SIGN-41** There is one Sign out button, and it sends a POST. Opening an
  address never signs anyone out. *v1.*
- **SIGN-42** Signing out works even when the workshop is suspended. *New
  (ADR-0023).*
- **SIGN-43** After signing out, the sign-in page shows. *v1.*
- **SIGN-65** Floor has no Sign out, because nobody on the floor could sign
  back in alone. Its menu says "Only an owner can sign this device out.",
  and the sign-out page refuses it. Who may sign out is a permission
  (`sign_out`), so the menu, the sign-out page and the not-allowed page
  agree. Platform staff, and an account with no workshop, can always sign
  out. *New (ADR-0027).*
- **SIGN-66** The sign-out card says how to get back in, by how the login
  signs in: a new code from the email, or a new code from an owner. It asks
  a permission, never a role (ROLE-7). *v1, changed: v1's card asked for the
  password.*

## Changing a login (Phase 6)

Built with the Staff logins page.

- **SIGN-44** Went with ADR-0027: no member has a password to lock, so there
  is nothing to unlock. *v1: `manage_unlock_account`.*
- **SIGN-45** An owner's email changes only after a code sent to the new
  email is typed in, and the old email gets a notice. The email is an
  owner's only key. *New.*
- **SIGN-46** Turning a login off deletes its devices, so it is signed out on
  every device at its next request, turning it on again never lets an old
  device back in, and no code works for it while it is off (SIGN-55). The
  service that turns a login off does it, with the Staff logins page. Until
  then, Django refuses a turned-off login's sessions only while it is off,
  and Logins and devices does not list them. *v1, changed: v1 signed a login
  out everywhere with a new password.*

## With the bell (Phase 6)

v1's alerts for this module, built with the bell (`notifications`). Each
is one call from a service built in Slice 1. An alert never goes to the
device that caused it.

- **SIGN-47** Every sign-in sends a push alert, "Owner signed in" or
  "Staff signed in", with the role and the device. It goes to the owners,
  and to the account's own other devices. *v1, changed: v1 never told the
  account itself. With codes, a stranger who reads an owner's email, or
  types a leaked device code, could sign in quietly; this alert is how the
  owners find out.*
- **SIGN-48** Went with ADR-0027: no Office or Floor account has a password
  that could lock. *v1: `ACCOUNT_LOCKED`.*
- **SIGN-49** Three codes asked for in an hour, or a code guessed wrong 5
  times, alert the owners, at most once an hour each. *v1:
  `RESET_CODE_LIMIT`, `RESET_CODE_ATTEMPTS_SPENT`.*

## Left out from v1

Why each one: ADR-0025, ADR-0027 and ADR-0034.

- Owner passwords, with v1's password reset and its Change password page:
  owners sign in with a code instead (SIGN-3).
- The count of code requests per browser (SIGN-21): the account's own limits
  are shown instead (SIGN-20).
- Passwords for Office and Floor, with Unlock and the lockout's alert: they
  sign in with a device code (SIGN-6).
- Signing in with a mobile number: not in use.
- An owner with no email signing in with a username: every owner has an
  email now (SIGN-4).
- The limit per internet address (20 wrong tries from one address lock
  that address for 15 minutes): decided in Phase 7, when the host is
  known. The limit for the whole server on device codes (SIGN-57) comes
  first.
- The internet address on the list of devices: an owner cannot use it.
- The old second sign-in address (`/admin-login/`): v2 has no old
  bookmarks to keep.
- The alert for a finished password reset: there is no reset.
