# Rules: the period filter

The rules of the period filter: the one way a list shows the records of a stretch of days,
designed once for every page that filters by date (`docs/PLAN.md`, Phase 6). Paid bills and
the discount audit use it first (`docs/rules/paid-bills.md`); the Cashbook and the shop pages
use it as they are built. Taken from v1's period menus and checked in v1's code: the dropdown
of `paid_bills.html` with its date code in `workshop/views/paid.py`, the audit's in
`audits.py`, the Completed list's, the Cashbook's and both shop pages', and `resolve_period` in
`workshop/analysis_engine.py`. v1 copied the menu onto each page, each with its own date code,
and the copies disagreed. Words: `docs/GLOSSARY.md`. The code: `apps/core/`, because it is a
date tool with no business rule, and pages on many floors use it.

- Each rule has an ID. A test names the ID of the rule it protects.
- An ID never changes. A new rule takes the next free number.
- Each rule says where it comes from: **v1** (kept as it was), **v1, changed**
  (and what changed), or **new** (v2 only).
- Every rule is built with its first page, unless it says when.

## The periods

- **PERIOD-1** The periods, in this order and in four groups: Today; This week, This month, This
  year; Last week, Last month, Last year; Custom range. All time comes last. *v1: the dropdown of
  Paid Bills, the Completed list and the Cashbook, in v1's order. v1, changed: All time in the
  menu. v1 had it on the spare shop alone, and on Paid Bills only by editing the address, under
  the label Today.*
- **PERIOD-2** Each page names its first period, and may leave out the periods that would nearly
  always be empty on it. *v1: Today first on the daily lists, This Year first on the audit and the
  shop ledgers; the audit had only This Year, Last Year and Custom Range, because a discount is
  reviewed later.*
- **PERIOD-3** The days are India's, from `timezone.localdate()`, and a period counts both its
  first and its last day. *v1.*
- **PERIOD-4** A week runs from Monday to Sunday. This week is today's week, and Last week is the
  one before it. *v1.*
- **PERIOD-5** A month and a year follow the calendar. This month runs from its 1st to its last
  day, and This year from 1 January to 31 December; Last month and Last year are the ones before
  them. *v1: whole calendar periods, as owners count (he expects January to December,
  2026-12-12). v1, changed: on 5 of v1's pages This Month and This Year had no last day; the rows
  are the same, because money is never dated in the future (CHANGE-14).*
- **PERIOD-6** The financial year, 1 April to 31 March, is not a period yet. It comes with the
  reports or the accountant's export, if the accountant needs it. *New: the bill numbers already
  follow it (SETTLE-28), but owners and staff count from January to December.*
- **PERIOD-7** All time has no first and no last day: every record. *v1: the spare shop's All
  Time.*
- **PERIOD-8** Custom range takes two dates, From and To. Both are needed, and both are counted. A
  From after the To is read the other way round. *v1: both boxes needed. v1, changed: v1's
  dropdown pages showed nothing for a From after the To; its Withdrawals page swapped them, as
  here.*
- **PERIOD-9** A period the page cannot read, from an address typed or cut by hand, shows the
  page's first period. *v1, changed: v1's dropdown pages showed every record under the label
  Today, and a bad custom date showed the whole history.*

## How it shows

- **PERIOD-10** Its button names the chosen period. A custom range shows its two dates in the
  default date style (`docs/DESIGN.md`), as short as they stay clear: one day reads 12 Dec 2026,
  one month 1 to 12 Dec 2026, one year 1 Nov to 12 Dec 2026, and two years 1 Dec 2025 to 12 Jan
  2026. *v1: the period's name. v1, changed: v1 showed a custom range as raw dates, like
  2026-12-01; the short form keeps the button on the title's row (the lab, 2026-12-12).*
- **PERIOD-11** The menu marks the chosen period with a tick, never by colour alone, Custom range
  included. With Custom range chosen, its two boxes are open, holding its dates. *v1: the boxes
  are open when the page loads on Custom. v1, changed: v1's tick never moved to Custom Range on
  Paid Bills.*
- **PERIOD-12** It works with no script: each period is a link that loads the page, and Custom
  range is a small form whose Apply loads it. *New.*

## Where it is kept

- **PERIOD-13** The period lives in the page's address, with the search and the page number, under
  the same names on every page: `period`, and `from` and `to` for a custom range. So it stays
  after a reload, after Back, after each action on the list, and after opening a record and coming
  back to the list. A list on its first period, with no search, keeps a bare address. *v1: in the
  address. v1, changed: v1 lost it after an action on 4 pages, and its names changed from page to
  page.*
- **PERIOD-14** Choosing a period keeps the search and goes back to the first page. *v1.*

## With the search

- **PERIOD-15** A list's search looks inside the chosen period. *v1.*
- **PERIOD-16** A search that finds nothing, in a period other than All time, offers to search all
  time: one tap shows the same search in All time. *New: with Today first, v1's search never found
  an older record.*
