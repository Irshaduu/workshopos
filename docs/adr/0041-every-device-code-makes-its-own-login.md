# 0041: Staff logins: every device code makes its own login

**Status:** Accepted (2026-12-12). It changes how ADR-0027's device code is made, and for
which login.

## Context

- ADR-0027: an owner presses New code on a login, and a new device types the code. No screen
  made a login. The first owner came with the workshop, and an Office or a Floor login could
  be made only by code.
- With one shared Office login, the history cannot tell one office person's changes from
  another's. Every "who" in the system is a link to the login: a change to money, a step of
  a job card, who settled a bill.
- The system knows the device, never the person. A device code lets a device in, and nobody
  types a name or a password after that.
- Three ways were compared:
  - a page that makes and names logins, with New code on each, as v1 had with a username
    and a password: two steps for the owner, and a login to turn off when someone leaves;
  - New code asks for a name, and the same name finds its older login: one step, but the
    name must be kept unique in a workshop, compared in one form of its letters, guarded
    against a typing slip, with a way to rename it, and a new code for a login would end
    another device's unused code;
  - New code asks for a name, and every code makes a new login with that name: one step,
    and nothing to match.
- A name is read by a person. Old changes keep the name their login had, so an owner who
  sees Priya twice knows it is Priya.
- The history shows a name with no role beside it, like "Settled by Ravi".
- ADR-0027's guard against a leaked code: a new code ends the one before.

## Decision

- **New code asks who the code is for, and makes a new login for that code.** One code, one
  login, one device. The login has the role of the card New code was pressed on, the name
  typed, no password and no email.
- **A name is never matched to an older login.** The same name typed again makes a new
  login with the same name. Nothing is kept unique, and there is no page to rename a login
  or to turn one off.
- **The name's rules:** it is needed, has up to 40 letters, is kept as typed with its
  spaces tidied, and is never an owner's name, because the history shows a name with no
  role. Two names are the same when a person reads them as one.
- **A new code for the same name ends the one before that was not used,** on any role's
  card. ADR-0027's rule, by name now. Codes for other names keep working, so two people
  can be let in at once.
- **Remove is final for a login.** It got in only through its one code, so after Remove
  nothing signs in as it again. When a person leaves, their devices are removed, and the
  login stays for the history.
- **The page:** a card for each owner, as before; then one card for each role that signs in
  with a device code, always shown, with New code, and each device under its login's name.
  A login with no device is not shown.
- **The username** is the workshop's short code, a dot and the code's key. Nobody types or
  reads it (SIGN-7).
- **One New code at a time in a workshop.** The service locks the workshop's row first, in
  the way that leaves its links free (PostgreSQL's FOR NO KEY UPDATE), so no other save
  waits. The same send twice then makes one login, and two codes for one name end one
  another in turn.
- **A workshop is made with every owner it has.** Owners sign in by email, so New code
  never makes one. Until a page adds an owner, the developer does it in the Django admin,
  and changes an owner's email there too.
- **The developer's command** (SIGN-64) makes a code the same way: for a workshop, a role
  and a name.

## Consequences

- An owner does one thing to let a device in, and the history says which device made a
  change.
- Each login has one code, so each change leads back to it: which owner made the code, and
  when. The scheduled clean-up must keep every used device code.
- The system still cannot tell who is typing. "Priya did it" is true while only Priya uses
  that device, and a shared device gets a name of its own.
- A typing slip in a name stays with that device until it is linked again. Nothing renames
  an old login: an owner reads past it.
- The owner's-name rule is checked when a code is made. An owner added later, in the
  admin, is not checked against the devices made before: the developer picks the name.
- Logins add up: one for every code made, used or not. They are small rows, and the page
  reads only the logins with a device. Logins whose code was never used can go with the
  scheduled clean-up.
- Anything kept on a login, like a language (ADR-0015), is chosen again when a device is
  linked again.
- Two devices may show the same name. The list tells them apart by their system, their
  browser and their dates.
- The rules that changed: SIGN-7, SIGN-45, SIGN-46, SIGN-50, SIGN-53, SIGN-54 and SIGN-62 to
  SIGN-64. New: SIGN-69 to SIGN-71.
