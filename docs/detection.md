# Repeated query and N+1 detection

SQL counts cannot prove N+1. Each finding is a suspicion, with what matched and what is missing.

## Grouping
Operation, then application line (path, function, line), then fingerprint. Counts are taken
from the run with the most queries at each record count.

A group is reported when it ran 5 times or more in one run (`min_repeats`), or its count rises
with records by 0.5 or more per record (`min_growth`). Both limits are starting values.

## Verdicts

| Verdict | When | Confidence |
|---|---|---|
| `likely_n_plus_one` | two or more sizes, count rises at each step, values differ, line known, it is a read | high with 3 sizes, medium with 2 |
| `possible_n_plus_one` | rises but it writes, or line or values unknown; or one size with different values and a line | medium, or low for one size |
| `repeated_query` | same values each time; Odoo's own statements; count does not follow records | medium, high for Odoo statements |
| `insufficient_evidence` | one size, and line or values unknown | low |

"Values differ" means 90% or more are distinct. Severity is separate: the group's share of the
operation's SQL time at the largest size (30% high, 10% medium). Without times it is low.

## Cost findings
`slow_query`: one call took 100 ms or more (`slow_query_seconds`). `high_sql_time`: one query
shape took 30% or more of an operation's SQL time and at least 10 ms (`min_hot_seconds`). Both
have low confidence and never affect `compare`.

## False positives
- A loop that must ask once per record (for example a different rule for each record).
- Generated code or a shared helper that makes many callers look like one line.

## False negatives
- Lookups per record whose values repeat. In the tests, `lookup_shared_value` (3 countries) is
  called `repeated_query`.
- Fewer than 5 repeats and no growth seen.
- Delayed writes flushed outside the code that made them have no line.
- N+1 where each query comes from a different line.
