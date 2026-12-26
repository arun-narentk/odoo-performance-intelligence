# Changelog

## Unreleased

- Audit fixes: half recorded runs no longer pass, names lose paths and URL parameters,
  lower memory on long strings. See `docs/evidence/audit.md`.

- Package set-up, data model, JSON form, settings and logging.
- Odoo 20 profile loader.
- SQL normalisation, fingerprints, grouping and query summary.
- Repeated query and N+1 suspicion detection.
- `opit analyze` with HTML and JSON report.
- `opit compare` for before and after, with a CI exit code.
