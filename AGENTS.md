# Agent instructions for this repository

## Frontend design and rendered verification

- Before creating or modifying a frontend page, read `DESIGN.md` and apply `.agents/skills/frontend-design/SKILL.md`.
- Use shared Design Tokens for spacing, radii, typography, and fixed component geometry. Run `node scripts/check-design-tokens.cjs HEAD`.
- Render affected pages and states, capture and inspect desktop, mobile, and landscape screenshots, then fix and recheck alignment, whitespace, hierarchy, clipping, and mobile fit before completion. Follow the evidence requirements in `DESIGN.md`.

## Interface style and button contract

- Keep management interfaces in the established compact ERP style.
- Read `docs/erp-button-standard.md` before adding or changing buttons or toolbars.
- All new management pages must extend `base.html` and use `erp-btn` for action buttons. Reuse semantic variants such as `primary` and `danger` without changing geometry.
- `static/erp-buttons.css` is the only source of action-button height, padding, radius, font size and line height. Do not add page-local or inline geometry overrides, including mobile rules. Tabs, map/camera controls and grid widgets keep their own component styles.
- Run `node --test tests/erp_buttons.test.cjs` before completing button/layout changes or releasing a new management page; verify desktop, mobile and landscape, including links, submit forms, disabled and file-picker controls.

## Databases

- There is no shared test server and no shared test database.
- The only database on `192.168.7.202` is production `invoice_production`. Production operations are permitted when explicitly authorized by the user and must remain within the authorized scope.
- Integration and database tests must use a local disposable PostgreSQL, for example a local Docker container or a CI service. Set `INVOICE_TEST_DATABASE_URL` to that database. Tests must never point at `192.168.7.202`.

## Mandatory safety rules

- Production deployments explicitly requested by the user may run standard backup, migration, and health-check steps against `invoice_production`. Destructive operations outside those release steps require separate explicit authorization.
- Local disposable test data may be changed or reset. Never place production data, customer secrets, credentials, tokens, or other sensitive information in a test database.
- Never print, copy, commit, or document private-key contents or database passwords.
- Do not change firewall rules, SSH configuration, Docker deployment settings, or production services unless the user explicitly requests that separate operation.

## Application architecture navigation

- Read `docs/app-architecture.md` before starting application work.
- Do not read all of `app.py` by default. Use the architecture map to identify
  the target business domain, search for the endpoint/function/class, and read
  only the necessary context and its direct dependencies.
- New business features should not normally be added to `app.py`; place them in
  the corresponding business module.
- Split `app.py` gradually. Migrate one explicitly bounded scope at a time, and
  do not change business logic while performing a structural migration.
- Every extraction phase must run focused tests. Run the complete test suite at
  important milestones, and commit every phase separately.
- Tests that need a database use a local disposable PostgreSQL. They must never
  connect to `invoice_production` or to `192.168.7.202`.

## Release notes

- Every version upgrade must add an entry to `release_notes.json` in the same change.
- Write the concrete upgrade reason, resulting changes, version and release date in clear Chinese. Do not invent missing historical reasons.
- Preserve prior entries and run `tests/test_release_notes.py` before release. The current `VERSION` must have a complete entry.
- The System Settings → 版本说明 page reads this file directly; commit messages alone are insufficient.
