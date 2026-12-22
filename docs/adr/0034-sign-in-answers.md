# 0034: Sign-in: the email step tells an owner's email from any other

**Status:** Accepted (2026-12-08)

## Context

- ADR-0025 gave the email step one answer, whatever was typed (SIGN-15). The code step
  said "If (the email) belongs to an owner, a code is on its way.", so the page never told
  who has an account. For the same reason, the account's own code limits (SIGN-20) were
  never shown.
- The words were the same, but the time was not: only an owner's email waits for the mail
  service. SIGN-15 said so, and Phase 7 was to close that gap.
- On 2026-12-01 the developer asked for a page that tells the truth, and the advice was to
  keep one answer: on a shared server, a list of emails could be tested to find the
  system's customers. That was agreed.
- On 2026-12-03 the sign-in page was tried on a phone. The fake owner had already had its
  3 codes of the hour. The page said a code was on its way, none came, and nothing said
  why.
- A real owner may have several emails and forget which one is on the account. With one
  answer, a wrong email looks just like a code that never came.
- v1 had the same problem. Its code says it added a count per browser only to show a limit
  without telling who has an account (SIGN-21), and that this count is not a security
  control, because clearing cookies resets it.
- Knowing that an email is an owner's lets nobody in. The 6-digit code from that mailbox
  does, with 5 tries in 10 minutes, and only in the browser that asked (SIGN-16, SIGN-22).
- A count kept in the browser's session stops a person, not a script. A script can start a
  new browser for every try, or send many tries at the same moment, which all read the
  count before any of them saves it. The limit per internet address (Phase 7, ADR-0025) is
  the guard for that, and it is needed before a second workshop shares a server.
- A device code is a secret while it travels, so its one answer stays (SIGN-55, ADR-0027).
- A page stays open while an owner reads the email. A wait said in minutes, like "in 12
  minutes", is wrong a few minutes later; a clock time stays true. v1 said a clock time
  for its hour limit, and the design has that Time style (`docs/DESIGN.md`).

## Decision

- **The email step tells the truth, for owners.** An owner's email goes on to the code
  step: "We sent a code to (the email)". Any other email stays on the page, kept in its
  box: "No owner signs in with this email. Check it, or try another one." A turned-off
  owner's email, and the email of a login that does not sign in by email, get that answer
  too (SIGN-15).
- **A guard on the email step:** a browser that types 5 wrong emails in 15 minutes waits
  until fewer than 5 are left in the last 15 minutes, and is told until when, as with
  wrong device codes (SIGN-56). While it waits, no email is looked up, an owner's too, so
  the wait itself never tells, and a try is not counted, so the time it was told never
  moves. An email the browser was already told is an owner's is still looked up, so Send
  a new code and Continue work at the time the page gave: the wait hides nothing there
  (SIGN-67).
- **The account's code limits are shown** (SIGN-20): which limit, and when the owner can
  ask again. When the browser holds a code for this email that still works, the code step
  stays, so that code can still be typed; the same when the email did not go out
  (SIGN-25). Otherwise the email step shows the wait. A code that stops working while no
  new code can go out says the limit too, never Press Continue. Send a new code says when
  it works again.
- **SIGN-21 goes.** Its only job was to show a limit without telling who has an account,
  and SIGN-20 now shows the account's own limit.
- **Every wait on the sign-in page says a clock time,** in India time, rounded up to the
  next whole minute, so trying at that time always works: "Try again after 3:05 PM"
  (SIGN-68). The waits for device codes (SIGN-56, SIGN-57) keep their limits and say their
  time this way too.
- **Device codes keep one answer** for any code that fails (SIGN-55).

## Consequences

- An owner with several emails finds the right one at once, and a limit is never mistaken
  for a lost email.
- Anyone can test whether an email is an owner's here. A person gets 5 wrong emails in 15
  minutes on one browser; a script that starts a new browser for every try, or sends its
  tries all at once, is not limited until the limit per internet address (Phase 7). An
  owner's email that is tested gets a real code email, so the owners notice, except while
  the account's code limit holds (SIGN-20): then the limit's words tell the same thing,
  and no email goes out.
- On a shared server, a list of emails could be tested to find the system's customers, and
  a fake message would then reach exactly them. The limit per internet address is needed
  before a second workshop shares a server (ADR-0025). A guard for the whole server, like
  SIGN-57, comes only if a shared server ever sees emails tested from many addresses.
- SIGN-15's gap in time no longer matters, because the words already tell. Phase 7's mail
  task loses that part.
- Less code: the code step for an email with no code goes, with its pretend tries, and so
  does the browser's count of code requests.
- Two owners on one laptop can each ask for a code at once.
