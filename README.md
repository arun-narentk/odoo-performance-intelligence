# Odoo Performance Intelligence Toolkit (OPIT)

**Early development.** It points out likely N+1 patterns, with reasons. Commands: `analyze`, `compare`, `validate`, `plan`.

Goal: an offline tool that reads Odoo 20 profiler output, finds N+1 queries with proof,
and fails a test run when queries grow.

## Works today

- Internal data model with checks
- JSON save and load of that model
- Settings file (TOML) and logging set-up
- Reading Odoo 20 profiler JSON (`Profiler.json()` with the `sql` collector)
- [SQL fingerprints](docs/fingerprinting.md), grouping and a JSON summary
- [Repeated query and N+1 suspicion](docs/detection.md) (`examples/detect_patterns.py`)

```bash
.venv/bin/python examples/summarize_queries.py run1.json run2.json
```

## Use

```bash
opit analyze profiles/ --out opit-report
```

Record files with `Profiler(db=None, collectors=['sql'])` and write `profiler.json()`, named
`<operation>_<records>_<run>.json`, for at least two record counts. See `proof/workloads.py`.
The command writes `report.html` and `report.json`. Exit code 0: done, 2: bad input.
A profile holds real values, so keep it private. The report masks them.

Compare before and after a change:

```bash
opit compare before/ after/ --fail-on-regression
```

Writes `compare.md` and `compare.json`. With `--fail-on-regression`: exit 1 for more queries or a
new N+1 suspicion, 2 if a workload is missing or half recorded, or nothing matches. Time is reported
and never fails the run. Record both sides with the same data and record counts.

Also: `opit validate FILE...` and `opit plan plan.json` ([plan notes](docs/plans.md)).
Try the [demo](docs/demo.md). Testers: [feedback form](docs/tester-feedback.md).

## Not built yet

Linking plans to findings, plan comparison, a public release.

## Documents

- [Architecture](docs/architecture.md)
- [Data model](docs/data-model.md)
- [Development set-up](docs/development-setup.md)

Read [SECURITY.md](SECURITY.md) before sharing any file or report.

Licence: MIT. Not made or endorsed by Odoo S.A.
