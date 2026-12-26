# Evidence: repeated query and N+1 detection

Date: 27-Dec-2026. Apple M1 Pro, Python 3.12.16, Odoo 20.0, PostgreSQL 16, `base` only.
Script: `proof/workloads.py` (72 profiles: 8 cases, 3 sizes, 3 runs). All changes rolled back.

| Case | Meant to be | Counts | Result |
|---|---|---|---|
| read_one_by_one | N+1 | 10/50/100 | likely_n_plus_one |
| search_per_record | N+1 | 10/50/100 | likely_n_plus_one |
| write_per_record | per record write | 10/50/100 | possible_n_plus_one |
| read_prefetched | good | - | no finding |
| report_totals | heavy, not N+1 | - | no finding |
| same_question | repeated, not N+1 | 10/50/100 | repeated_query |
| create_batched | grows as expected (100, 300, 500) | 1/3/5 | repeated_query |
| lookup_shared_value | per record lookup | 10/50/100 | repeated_query (**missed**) |

Older samples: `search_in_loop` and `browse_one_by_one` are likely_n_plus_one (medium);
`batch_read` and `batch_create` give no finding.

On these 8 cases: no wrong N+1 label, one miss. Eight hand-made cases are **not** an accuracy
figure; we chose them knowing the rules.

Full output: [workloads](findings-workloads.json), [older samples](findings-samples.json).

## Cost
- Loading 72 files (2,553 queries) and detecting: median 0.077 s (10 runs).
- Recording overhead: [recording-overhead.json](recording-overhead.json), median ms of 9 runs,
  without and with the profiler. Most cases differ by less than 10%; `create_batched_500` was
  319 against 368 ms. Some differences are negative, so noise is large.

## Checks
151 tests passed, coverage 99%, `ruff` and `mypy` passed.

## Not tested
Real addon code, computed fields, related-field traversal in an addon, other modules than base.
