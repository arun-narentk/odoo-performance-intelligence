# Step 3.1: what the 40 profiles prove

Date: 27-Dec-2026. Script: `analyze_samples.py` (throwaway, not part of the tool). Machine readable: `summary.json`.

## Commands

Run from `opit/proof`. Recording (from the Odoo source folder that holds `opit/`):

```bash
python odoo-bin shell -c odoo.conf --no-http --log-level=warn < opit/proof/record.py
```

Check and report numbers:

```bash
python analyze_samples.py  # with the Odoo Python environment
```

Output, first line: `files 40 | workloads 8 | distinct session values 3 | problems []`

Sample files were unchanged by the check (same combined checksum before and after: `2df032e7...`).

## 1. Inventory

40 files: 4 operations x 2 sizes x 5 runs, named `<operation>_<size>_<run>.json`.
Keys: `name`, `session`, `create_date`, `init_stack_trace`, `duration`, `collectors.sql`.
Each query: `query`, `full_query`, `time`, `start`, `stack`, `exec_context`.

## 2. Integrity

| Check | Result |
|---|---|
| All 40 present and readable | Pass |
| Expected keys, no empty query list | Pass |
| `name` matches file name | Pass |
| Query times are sane, start times in order | Pass |
| SQL time not above request time | Pass |
| Odoo's own `Speedscope` class can process each one | Pass |

**Missing from the files:** record count, run number, Odoo version, Python and PostgreSQL version, warm or cold. Size and run exist only in the file name. `session` is a time to the second, so 40 files share 3 values. It is not an id.

**Rollback:** the script rolls back before each run and at the end. After it, no `opit %` or `new %` partner exists. The id sequence still moved (3305, highest row 5), as sequences do not roll back. Only `res_partner` was checked.

## 3. Workloads

| Name | Code in `record.py` |
|---|---|
| `search_in_loop` | `search_count` once per id |
| `browse_one_by_one` | `browse(one id).name` per id |
| `batch_read` | `browse(all ids).mapped('country_id.name')` |
| `batch_create` | one `create` with a list |

## 4. Measured results (milliseconds, 5 runs, profiler on)

| Workload | Queries | Total median | mean | min | max | stdev | SQL median | Non-SQL median |
|---|---|---|---|---|---|---|---|---|
| batch_create 10 | 4 | 5.96 | 6.08 | 5.68 | 6.55 | 0.35 | 1.79 | 4.17 |
| batch_create 100 | 4 | 39.49 | 39.75 | 38.52 | 41.50 | 1.09 | 10.46 | 29.03 |
| batch_read 10 | 2 | 1.20 | 1.26 | 1.16 | 1.40 | 0.11 | 0.54 | 0.67 |
| batch_read 100 | 2 | 2.32 | 2.27 | 2.09 | 2.51 | 0.17 | 0.97 | 1.31 |
| browse_one_by_one 10 | 10 | 4.91 | 4.73 | 4.24 | 5.34 | 0.48 | 1.60 | 3.23 |
| browse_one_by_one 100 | 100 | 56.23 | 55.79 | 42.02 | 72.53 | 11.47 | 23.37 | 32.86 |
| search_in_loop 10 | 10 | 2.94 | 4.82 | 2.57 | 10.41 | 3.31 | 1.83 | 1.07 |
| search_in_loop 100 | 100 | 18.55 | 19.40 | 16.34 | 22.23 | 2.69 | 9.38 | 9.16 |

"Non-SQL" is total minus `execute` time. It includes fetching rows, the profiler's own work and waiting, so it is **not** pure Python time.

**Run to run:** query counts and query groups were the same in all 5 runs. Times were not: `browse_one_by_one` 100 ran from 42 to 73 ms, and one `search_in_loop` 10 run took 3.5 times the median. Five runs, fixed order, on a laptop in use, cannot support timing claims.

## 5. Query growth

| Workload | 10 | 100 | Growth per record | Values |
|---|---|---|---|---|
| search_in_loop | 10 | 100 | 1.0 | all different |
| browse_one_by_one | 10 | 100 | 1.0 | all different |
| batch_read | 2 | 2 | 0 | - |
| batch_create | 4 | 4 | 0 | - |

Dominant cost: in both loop cases, one query shape is all of the SQL time. In `batch_create` 100, the `UPDATE` (5.54 ms) and `INSERT` (3.72 ms) lead, from run 1.

## 6. ORM inefficiency and batching

- **Confirmed:** the two loop workloads send one query per record.
- **Batching chance (not tried):** `search_in_loop` could be one `_read_group`. `browse_one_by_one` could browse all ids once. We have not measured the fixed versions.
- **Caution:** `browse_one_by_one` is artificial. A normal `for record in records` loop is prefetched by Odoo and would not do this. This must be a negative test.

## 7. Scaling

Ten times the records gave, on median total time: create 6.6 times, loop browse 11.5, loop search 6.3, batch read 1.9. Two points cannot show the shape of a curve.

## 8. Problems found for the design

1. **Delayed writes lose the call site.** The `UPDATE` ran at `flush_all`, with no application frame. It cannot be tied to the line that caused it.
2. **Odoo passes a whole row as one `%s`** (`VALUES %s, %s, ...`). The first fingerprint rule gave different ids for 10 and 100 records. Collapsing the row list fixed it. The spec rule must say this.
3. **`<string>` frames are ambiguous.** The shell runs the script as `<string>`, and Python's generated code uses the same name. A `<lambda>:1` frame was picked as the call site. Real addon files are needed.
4. **The files do not describe themselves.** The tool needs size from the user, or a small header written by the recording snippet.

## 9. Hypotheses still to test

- Call sites are right in a real addon file, with source text present.
- Inserts above 100 rows split into batches and give small growth.
- Byte-string queries appear (none here).
- Computed fields and one2many loops look the same way in profiles.
- A prefetched loop gives no finding.
- Profiler overhead is acceptable.

## 10. Answers

| Question | Answer |
|---|---|
| What do they prove? | On this setup, `profiler.json()` gives complete query lists with stacks, counts are repeatable, and the two loops grow by one query per record |
| What do they suggest? | Growth across sizes is a good N+1 signal |
| What do they not prove? | Anything about production, real addons, computed fields, timing, overhead, or false positive rate |
| Enough to start SQL fingerprinting? | Yes, to start. Not enough to finish: no byte strings, no large inserts, few query types |
| Enough to build the N+1 detector? | Enough for a first version and two positive cases. Not enough to trust it |
| More workloads needed? | Prefetched `for` loop (negative), 1,000 record create, computed field with a query, one2many loop, `write` in a loop, related records shared between rows, same value repeated, all as a real addon module |
| Next milestone | Repository and data model (Step 3), with these samples as test data. Before the detector, record the workloads above |

Installing that small bench module needs your yes.
