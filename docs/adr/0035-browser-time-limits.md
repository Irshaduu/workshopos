# 0035: Browser tests: a time limit on the tests, a loose one on the job

**Status:** Accepted (2026-12-08). Both limits have grown since: the test step's by its own rule
of about 3 times the slowest run, and the job's with it. The workflow file holds the numbers.
Since 2027-01-02 each engine has a job of its own, so both limits are for one engine.

## Context

- ADR-0033 gave each test job a time limit of about 3 times its slowest run, so a slow
  suite fails loudly. Browser tests got 6 minutes on 2026-12-02, from its first runs.
- Browser tests downloads before it tests. Its download step first installs the system
  packages that Chrome's and Safari's engines need, from Ubuntu's mirror, then the engines
  themselves, from Microsoft's server (ADR-0033).
- Measured over every run of the job from 2026-12-01 to 2026-12-08, 11 with the re-runs:
  - the test step took 26 to 39 seconds;
  - the download step took 30 to 64 seconds, once 134 seconds, and three times the
    6-minute limit stopped it, so no test ran and each needed another run;
  - the browsers themselves took 4 to 17 seconds; the system packages took the rest.
- In those three runs the mirror sent the system packages at 98, 358 and 526 kB a second.
  In the other eight it sent them at 1.5 to 40 MB a second, and the next run after each
  slow one was fast.
- The system packages to download were 139 to 176 MB, the most in the latest runs. At 98
  kB a second, 176 MB takes about 30 minutes.
- Playwright's docs advise against a cache of the browsers, because restoring one takes
  about as long as downloading them, and say the system packages are not cacheable. GitHub's
  cache could still keep the package files themselves, with some setup: apt pointed at a
  folder the cache keeps.
- Tests downloads no system packages, and in the same runs it took 66 to 82 seconds, inside
  its 4 minutes.

## Decision

- **The test step has the strict limit: 2 minutes,** about 3 times its slowest run. A
  slow or stuck suite fails there, loudly, however long the download took.
- **The job has a loose limit: 40 minutes,** only to stop a job that hangs. At the
  slowest speed measured, the biggest download measured and the rest of the job take
  about 32 minutes.
- **Both are checked again at the end of each phase,** from the runs since.
- **Still no cache.** The browsers take seconds. Caching the package files could skip a slow
  mirror, but it needs its own setup, and with the loose limit a slow mirror now costs only
  time. That would be a decision of its own.
- Tests keeps its limit on the whole job (ADR-0033).

## Consequences

- A slow mirror makes Browser tests slow, not red: none of the three slow downloads
  measured would stop the job now.
- On a slow mirror, a pull request may wait about half an hour for its checks, but nobody
  has to run them again.
- A download slower than any measured can still pass 40 minutes. The job then stops, as
  before, and another run is the fix.
- A job that hangs before its tests now holds its check for 40 minutes, not 6.
