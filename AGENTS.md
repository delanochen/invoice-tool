# Agent instructions for this repository

## Interface style and button contract

- Keep management interfaces in the established compact ERP style.
- Read `docs/erp-button-standard.md` before adding or changing buttons or toolbars.
- All new management pages must extend `base.html` and use `erp-btn` for action buttons. Reuse semantic variants such as `primary` and `danger` without changing geometry.
- `static/erp-buttons.css` is the only source of action-button height, padding, radius, font size and line height. Do not add page-local or inline geometry overrides, including mobile rules. Tabs, map/camera controls and grid widgets keep their own component styles.
- Run `node --test tests/erp_buttons.test.cjs` before completing button/layout changes or releasing a new management page; verify desktop, mobile and landscape, including links, submit forms, disabled and file-picker controls.

## Shared test database

- PostgreSQL for development and integration tests is on `192.168.7.202`.
- SSH was verified on 2026-09-27 with host name `debian`, port `22`, and user `root`.
- On this Windows machine, agents may connect non-interactively with:

  ```powershell
  ssh -i "$env:USERPROFILE\.ssh\invoice_test_agent" -o BatchMode=yes root@192.168.7.202
  ```

- The verified PostgreSQL test database is named **`invoice_test`**. Do not use the misspelling `invoice-tesy`.
- PostgreSQL runs in the Docker container `invoice-tool-postgres`; it is not exposed on a public host port. Use the existing application/container network or an explicitly scoped SSH-based workflow when a task requires database access.

## Mandatory safety rules

- Use only `invoice_test` for development, integration tests, migrations, fixtures, and disposable test data.
- Never query, migrate, truncate, reset, seed, or otherwise modify `invoice_production`, `invoice_production_restore_validation`, or any other non-test database.
- Treat the SSH account as privileged. Remote changes must be directly required by the user's task; inspect first and keep every command narrowly scoped.
- Test data may be changed or reset. Never place production data, customer secrets, credentials, tokens, or other sensitive information in the test database.
- Never print, copy, commit, or document private-key contents or database passwords. The private key remains outside the repository at `%USERPROFILE%\.ssh\invoice_test_agent`.
- Before a destructive test-database operation, explicitly verify that the active database name is exactly `invoice_test`.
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
- Tests may connect only to PostgreSQL `invoice_test`. They must never connect
  to `invoice_production` or any other non-`invoice_test` database.

## Release notes

- Every version upgrade must add an entry to `release_notes.json` in the same change.
- Write the concrete upgrade reason, resulting changes, version and release date in clear Chinese. Do not invent missing historical reasons.
- Preserve prior entries and run `tests/test_release_notes.py` before release. The current `VERSION` must have a complete entry.
- The System Settings → 版本说明 page reads this file directly; commit messages alone are insufficient.
