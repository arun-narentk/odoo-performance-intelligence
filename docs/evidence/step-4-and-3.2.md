# Evidence: profile loader and fingerprinting

Date: 27-Dec-2026. Apple M1 Pro, 16 GB, Python 3.12.16. All numbers are from runs on this Mac.

## Checks

| Command | Result |
|---|---|
| `.venv/bin/pytest --cov` | 132 passed, total coverage 99% |
| `.venv/bin/ruff check .` | passed |
| `.venv/bin/ruff format --check .` | passed |
| `.venv/bin/mypy` | no issues in 11 source files |

## Real samples

`python examples/summarize_queries.py proof/samples/*_1.json` gives [sample-summary.json](sample-summary.json):
8 runs, 7 fingerprints, 0 unreadable. All 40 files load with 0 skipped queries (test
`test_all_local_samples`, run only where the samples exist).

## Speed and memory

`python examples/measure.py <queries>`, median of 10, peak resident memory of the process.

| Input | Size | Load | Group | Peak memory |
|---|---|---|---|---|
| 40 real files, 1,160 queries | 4.3 MB | 0.030 s | 0.008 s | 34 MB |
| 1,000 generated | 1.3 MB | 0.015 s | 0.004 s | 34 MB |
| 10,000 generated | 13.5 MB | 0.202 s | 0.043 s | 177 MB |
| 1,00,000 generated | 134.9 MB | 3.229 s | 0.449 s | 719 MB |

The target (10,000 queries under 10 s and 500 MB) is met. Generated files repeat a few
templates and are smaller per query than real ones, so real large files will cost more.

## Not tested

Byte strings from a real profile, inserts above 100 rows, real addon call sites,
profiler overhead.
