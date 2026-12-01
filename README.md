# WorkshopOS

Management system for premium automotive workshops: job cards, billing,
parts and stock, supplier ledgers, cash, staff pay and owner reports.

> **Status: Phase 5, Slice 1, is in progress: Sign-in, Roles, the base for the
> first pages, the Staff list, the money base, the job card, Known plate, Settle bill,
> Linked devices and the browser tests are built.** The Django
> project and the base every later app stands on are set up; the first business
> pages are the Staff list and the job card. See [the plan](docs/PLAN.md).

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and PostgreSQL 18
([ADR-0010](docs/adr/0010-python-3-14-and-uv.md),
[ADR-0019](docs/adr/0019-postgresql-18-on-every-machine.md)).

1. `uv sync` installs Python 3.14 and every dependency.
2. Copy `.env.example` to `.env` and fill in the values.
3. Create the PostgreSQL user and database named in `.env`. The user needs
   permission to create databases, for the tests.
4. `uv run python manage.py migrate`
5. `uv run python manage.py runserver`

## Checks and tests

- `uv run pre-commit install` once: the checks then run before every commit.
- `uv run pytest` runs the tests, all but the browser tests.
- `node --test "tests/js/*.test.js"` runs the JavaScript unit tests, with
  Node's own test runner and nothing to install
  ([ADR-0020](docs/adr/0020-javascript-unit-tests-with-node.md)).
- `uv run playwright install chromium webkit` once, then
  `uv run pytest tests/e2e --browser chromium --browser webkit` runs the browser
  tests, in Chrome's and Safari's engines
  ([ADR-0033](docs/adr/0033-browser-tests.md)). Add `--headed --slowmo 500` to
  watch them. The new job card page's time on a slow phone prints as they run.
- `uv run ruff check .` and `uv run ruff format .` check and format by hand.
- `uv run lint-imports` checks by hand that each app imports only from the
  floors below its own; the tests run it too
  ([ADR-0021](docs/adr/0021-layer-checks.md)).
- `uv audit --preview-features audit-command` checks every package in
  `uv.lock` for known security issues.
- CI runs all of these on GitHub, plus a secret scan, on every push to `main`
  and every pull request ([ADR-0014](docs/adr/0014-ci-on-github-actions.md)).
- `/health/` answers 200 when the site and its database work, 503 when the
  database does not answer.

## Documentation

- [Plan](docs/PLAN.md): what is built, in what order, and where we are
- [Modules](docs/MODULES.md): what the system does, and when each part is built
- [Architecture](docs/ARCHITECTURE.md): how the code is organised
- [Design](docs/DESIGN.md): how screens look and behave
- [Glossary](docs/GLOSSARY.md): the one name for each thing
- [Decisions](docs/adr/README.md): why
- [Contributing](CONTRIBUTING.md): how work is done

## License

Proprietary. All rights reserved. The source code is published for viewing
only. See [LICENSE](LICENSE).
