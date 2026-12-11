# 0040: The Workshop profile: each save kept, its records in workshops, its page in billing

**Status:** Accepted (2026-12-12)

## Context

- The bill prints the branch's letterhead: the logo, the address, phone and email, and the
  contact in its foot (PRINT-17). v1 typed the client's details into four templates. v2 serves
  many workshops from a public repository, so each workshop fills in its own, on an owner's
  page, the Workshop profile. The developer's decision on 2026-12-12: an owner's page, each
  save kept, the logo in the database.
- A settled bill is a record of its day: a later change to the profile must never change it
  (PRINT-19).
- Every printed paper uses the letterhead: the bill now, in `billing`; estimates (`jobs`), the
  service history (`vehicles`) and the shop statement (`suppliers`) later. All of them sit
  above `workshops` (ADR-0005).
- A page needs `accounts`: its mark, `@page`, and the roles (ADR-0026). `accounts` sits above
  `workshops`, so `workshops` cannot hold a page, and a model of `workshops` cannot link to a
  login (ADR-0021).

## Options

- **A. One letterhead a branch, changed in place, and a copy frozen on each bill when it is
  settled**, as a bill keeps the customer's name (SETTLE-34). Every bill would carry its own
  copy of the logo, and every new printed paper its own frozen copy too.
- **B. Each save a new version, never changed, and a bill finds the version in force at the
  moment it was settled.** Nothing is copied onto the bill, and every paper finds its
  letterhead the same way.
- For the logo's bytes: a file store, which photos will need later (ARCHITECTURE, open decision
  5), or the database.

## Decision

Option B, with the logo in the database.

- **`Letterhead`, in `workshops`, a branch's record.** One row for each save of the Workshop
  profile, never changed and never deleted, holding everything the branch prints: the logo's
  bytes, kind and size, the address, the phone, the email and the contact. A settled bill
  prints the newest version saved at or before its `settled_at`; a preview, the newest
  (PRINT-19). The bill gets no new column.
- **The logo's bytes in PostgreSQL, in its version.** It is one small picture, shrunk to fit
  800 by 400 pixels and saved again by Pillow (PROFILE-10). The server's PDF reads it with no
  network, the database's backup holds it, and nothing needs a file store before Phase 7. A
  save that changes only the words keeps the same logo, copied into its new version.
- **The page in `billing`**, beside the printed bill it fills: its view, form, template and
  permissions. `billing` holds the printed documents, and the profile's later boxes are
  billing's too (the GSTIN, the UPI details). The records stay in `workshops`, so every app
  that prints can read them.
- **A version keeps when it was saved, not who saved it**, because a `workshops` record cannot
  link to a login. Only owners can save (PROFILE-1).

## Consequences

- A settled bill never changes when the profile changes, and no bill holds a copy.
- A bill settled before its branch's first letterhead prints the workshop's name (PRINT-19).
  So the go-live checklist (Phase 8) fills in the profile before the first bill.
- A save of the words alone copies the logo's bytes, tens of kilobytes: a few megabytes in a
  workshop's life.
- Who changed the letterhead is not kept. If the change history screen needs it, `audit`,
  which sits above `accounts`, can keep it then.
- An owner's page about the workshop itself lives in the app that uses it, never in
  `workshops`.
- When the second printed paper comes, like estimates in `jobs`, the PDF maker moves to a
  lower app too; the letterhead is already low enough.
- A second branch fills in its own letterhead (Branch screens, After).
