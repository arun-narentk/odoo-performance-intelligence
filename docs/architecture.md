# Architecture

Full design: [phase2-mvp-spec.md](phase2-mvp-spec.md).

```
Odoo test -> profiler JSON -> ingestion -> model -> normalise -> analyse -> report
```

| Module | State | Job |
|---|---|---|
| `model.py` | built | Data classes and checks |
| `serialization.py` | built | JSON form of the model |
| `config.py` | built | Settings |
| `logs.py` | built | Logging |
| `ingestion.py` | built | Read Odoo 20 profiler files |
| `normalize.py` | built | Standard form of SQL |
| `fingerprint.py` | built | Stable id |
| `callsite.py` | built (basic) | Application line and short path |
| `aggregate.py` | built | Group by fingerprint |
| `summary.py` | built | JSON summary |
| `report.py`, `cli.py` | built | HTML and JSON report, `opit analyze` |
| `hotspots.py`, `plan.py` | built | Cost findings, plan notes |
| `detect.py` | built | Repeated query and N+1 suspicion |
| `compare.py` | built | Before and after comparison, `opit compare` |

Changes from the specification: `compare --fail-on-regression` replaces `baseline` and `check`, and writes Markdown for reviews; verdict names no longer say "confirmed"; grouping and fingerprinting have their own modules, and the
fingerprint is the full SHA-256, not 16 characters, so no collision handling is needed.

Rules: no patching of Odoo, no database connection, no network, no SQL execution.
