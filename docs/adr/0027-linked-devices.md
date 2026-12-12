# 0027: Linked devices: no passwords for workshop people

**Status:** Accepted (2026-12-01). How a device code is made, and for which login, is
changed by ADR-0041.

## Context

- ADR-0025 gave Office and Floor a username and a password, set by an
  owner. Owners use their email and a code.
- Measured on 2026-11-04, on rows that were rolled back:
  - `authenticate()` with another workshop's username and the same password
    signs in to that workshop. On a shared server, two workshops with
    similar short codes and the same password are one typing slip apart.
  - Django's password checks refuse the worst passwords, but accept a
    common word with digits. v2 does not call them yet.
  - An account with no password opens its pages as usual.
  - Deleting a session's row signs that device out at its next request.
  - A visit after 39 idle days starts the 40 days again, and 40 idle days
    sign the device out (SIGN-36).
- A shared password stays known to anyone who has left, and works from any
  phone. The lockout allows 5 wrong tries in a row on an account, then 15
  minutes later 5 more.
- A person signs in again only on a new device or after 40 idle days, so a
  step that needs an owner is rare.
- Letting a new device in through a trusted person is a known pattern, in
  two directions:
  - the new device shows a code, and a trusted device types or scans it:
    WhatsApp Web, and RFC 8628 (the OAuth device flow);
  - a trusted person makes a code, and the new device types it: Square's
    device codes for its shop tills.
- RFC 8628 lists the checks for such a code: limit the tries, keep its life
  short, and make it long enough when it is typed alone. Its example is 8
  letters from 20, about 34.5 bits.
- The known attack is a trick on the trusted person: approving a stranger's
  code (QRLjacking; WhatsApp Web was a named target), or sending a code to a
  stranger who pretends to be staff.
- On iPhones, read in documents, not yet tried on a real device: the camera
  app opens Safari, not the installed app, and Safari has `BarcodeDetector`
  off by default. From iOS 17.2, Add to Home Screen copies cookies once;
  after that the two keep them apart (WebKit's post on Safari 17.2).
- Before go-live, the devices at hand for testing are an Android phone and a
  laptop. The owners use iPhones, mostly, and the floor an Android tablet
  (`docs/DESIGN.md`). Both are reached in the staging trial (Phase 8).
- The developer runs a second system that needs the same thing, and it
  chose a code made by an owner. One design in both means one set of rules
  and tests, and a fix in one helps the other.
- The ways compared:
  - passwords with stricter checks: keeps every password problem;
  - a password, plus an owner's approval of each new device: keeps every
    password problem, needs push, and invites repeated requests until a
    busy owner taps Agree;
  - the new device shows a code, and an owner types it and picks a login
    (this ADR's first version, 2026-11-04): a leaked code opens nothing,
    and the owner sees the waiting device first. But it needs a page that
    waits and keeps asking the server, the sign-in handed to the waiting
    browser, and a test inside an installed iPhone app;
  - an owner makes a code for one login and shares it, and the new device
    types it: on the device it is a plain form, like the owner's own code,
    and most of its parts are built already. But the code is a key while it
    travels;
  - Face ID or a fingerprint (passkeys): still needs a trusted first device,
    a new library with its ADR, and one fixed web address. ADR-0025 keeps
    passkeys for later.

## Decision

- **Owners keep their email and a code (ADR-0025). Every other role signs
  in with a device code made by an owner.** Workshop people have no password
  and type no username.
- **The steps.** An owner opens the login on their phone, presses New code,
  and shares the code: in a message, or by showing the screen. On the new
  device, the person opens the one address and types the code, and the
  device is in. It then says what it became, like "This device is now
  Floor".
- **The device code:** 8 letters from 20, with no vowels and no look-alikes
  (RFC 8628's example), shown in two groups of 4, like BCDF-GHJK. Capitals,
  spaces and the dash never matter when it is typed. It works once, for 10
  minutes, on any device, and a new code for the same login ends the one
  before. It is shown once, when it is made; a lost code is replaced by a
  new one. It is kept only as a hash made with the server's secret key, like
  the sign-in code (SIGN-24). Each code keeps who made it, for which login,
  when, and when it was used.
- **A code that fails gets one answer,** whatever the reason: wrong, used,
  ended, or for a login that is turned off. So the page never tells a
  stranger who signs in here. A browser that types 5 wrong codes in 15
  minutes waits, and is told when it can try again. The whole server takes
  no device code while 20 wrong ones came in the last 15 minutes, from
  anywhere, so a script that starts a new browser for every try gets about
  20 tries at a code (2026-11-29, a check of the code's safety): the page
  says when to try again, in the same words for everyone, signed-in devices
  and owners' emailed codes are not touched, and the developer is told. Two
  devices that type one code at the same moment meet at a lock: only one
  gets in.
- **Who may make a code** is a permission (ADR-0026), owners first. A code
  is never made for an Owner login. Only owners make codes for Main Manager
  and Branch Owner logins, and a Branch Owner only for its own branch's
  logins.
- **Against the wrong login.** The owner's screen names the login, like
  "Code for Floor", and the device says what it became. The other owners
  get an alert (with the bell, Phase 6). Remove fixes a mistake in one tap.
- **Against a leak or a trick.** A code is a key while it travels, so it
  lives 10 minutes, works once, and a new one ends the old. When someone
  else uses it first, the real person's code fails, so the owner knows at
  once. The screen that shows a code says to give it only to someone the
  owner knows.
- **Staying signed in** does not change: 40 days after the last visit
  (SIGN-36).
- **The list of devices:** owners see every signed-in device of the
  workshop, with its login, its system and browser, how it got in (a
  sign-in code, or whose device code), and when. Every sign-in makes its
  row, so no signed-in device can be missing from the list. Remove deletes
  its session.
- **Signing out.** Floor's menu has no Sign out, because nobody on the
  floor could sign back in alone. Office keeps Sign out, and its card says
  that an owner must make a new code to get back in.
- **A bad day:** a command for the developer on the server makes a code for
  a login, like SIGN-28.
- **A typed code only.** A QR code, if one is wanted later, gets its own
  decision, after a test on a real iPhone.
- **Platform staff** keep a password and the lockout at the Django admin's
  page, with two-factor sign-in in Phase 7 (ADR-0007), so the emergency
  door does not depend on email.
- **The short code stays** 2 to 8 small letters or digits (SIGN-8), because
  nobody types it now. It is widened only if a workshop's own address is
  wanted, which then only shows its name and logo (Phase 7).
- **How it is built:** the `SignInCode` model holds both kinds of code, with
  its kind and who made it (empty for a sign-in code sent by email, and for a
  code made on the server); a new path in `SignInBackend`; the sign-in page's
  one box takes a device code as well as an email; and an owners' page,
  Logins and devices, to make codes and see the devices. A device is
  Django's own session row with its login added (`Device`, Django's
  documented way to extend database sessions): every save reads the login
  from the session's own data, so no signed-in device can hide. Its key stays
  Django's session key, so it is the one model left out of ADR-0022's keys,
  and a device is named by the code it signed in with, never by that key.
  The password page and its form go. One pull request, step 9 of the build
  order, so the browser tests cover the final page, with its screens through
  the lab.
- **Checked before it merges,** on an Android phone and a laptop: an owner
  makes a code on one, the other types it and says what it became, the code
  works only once, and Remove signs the device out at its next request.
  Safari's engine is covered by the browser tests (step 10). The owners'
  iPhones and the floor tablet are checked in the staging trial (Phase 8),
  and are still signed in a week later. A week on Android would show
  little: Chrome keeps a cookie until it ends, unless its data is cleared,
  and losing one early is Safari's risk.
- **If the trial hurts:** Office may make codes for Floor logins. The last
  resort is the password path, back from git.

## Consequences

- Nothing to remember, and nothing a person who left still knows. A typing
  slip can never open another workshop.
- A new device needs an owner, who can make a code from anywhere and send
  it in a message.
- A code is a key while it travels: whoever types it first gets in, once,
  within 10 minutes. A leak shows when the real person's code fails, and
  Remove ends it. Someone who pretends to be staff can ask an owner for a
  code, so the owner must be sure who is asking.
- The owner sees no device before it is in. The list of devices and the
  alert show it after.
- Picking the login is the owner's choice, like handing over a key. The
  system can make a mistake hard, visible, small and quick to fix, but not
  impossible.
- Cleared browser data, a new tablet, or 40 idle days means a new code.
- An owner's unlocked phone can make codes, and their mailbox is the key to
  their account (ADR-0025). A stolen session lives as long as it is used,
  the price of no forced sign-out.
- The sign-in page takes codes from anyone, so the limit per internet
  address (ADR-0025, Phase 7) guards it too. It is needed before a second
  workshop shares a server.
- The iPhones are tried last, in the staging trial. There they open only
  plain pages, which Safari's engine has run in the browser tests first.
- `RUNBOOK.md` (Phase 7):
  - change the secret key only with `SECRET_KEY_FALLBACKS` (measured:
    without it, every device is signed out);
  - on a server move, keep the address, the key and the sessions, or every
    device needs a new code and every installed app is installed again; so
    the address is chosen once, before go-live;
  - after a restore, check the list of devices, because a removed device
    comes back.
- When this ADR is accepted: ADR-0025's status line says its staff lines
  are replaced, and that pull request changes SIGN-1, 2, 6, 7, 10, 11, 44
  and 46, the lockout rules (platform staff only), ROLE-34 and ROLE-35, and
  the glossary's sign-in rows.
