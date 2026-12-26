# OPIT Step 2: final architecture and MVP specification

Date: 27-Dec-2026. Repository name: `odoo-performance-intelligence`. Target: Odoo 20.0 only. No tool code yet.

Marks: **Verified** = read in source or measured here. **Decision** = our choice. **Guess** = to be proved.

## 0. Evidence from real Odoo 20 profiles

Script `proof/record.py`, samples `proof/samples/` (40 files). A test database with `base` only, PostgreSQL 16, all changes rolled back.

| Operation | Records | Queries (5 runs) | Total ms | SQL ms | File KB |
|---|---|---|---|---|---|
| `search_count` in a loop | 10 / 100 | 10 / 100, same each run | 2.9 / 18.5 | 1.8 / 9.4 | 19 / 178 |
| `browse(id).name` one by one | 10 / 100 | 10 / 100, same | 4.9 / 56.2 | 1.6 / 23.4 | 51 / 499 |
| `mapped` batch read | 10 / 100 | 2 / 2, same | 1.2 / 2.3 | 0.5 / 1.0 | 11 / 12 |
| `create` a list | 10 / 100 | 4 / 4, same | 6.0 / 39.5 | 1.8 / 10.5 | 24 / 46 |

Times are medians on one Mac with the profiler on. They are not a benchmark.

**Verified**
- `json()` gives `name`, `session`, `create_date`, `init_stack_trace`, `duration`, `collectors`. Each query has `query`, `full_query`, `time`, `start`, `stack`, `exec_context`.
- Query counts were steady in all 5 runs.
- The two N+1 cases grow by 1 query per record. The batch cases stay flat.
- Call site line numbers matched the script.

**Found, and fixed in this design**
- Source line text is empty for files outside the addons path. So identity cannot depend only on source text (section 7).
- A frame from Python's `functools.py` was picked as application code. The rule must also skip the standard library and installed packages (section 7).
- Files grow by about 5 KB per query, so 10,000 queries is about 50 MB (**Guess** from these samples). The loader must handle it.

**Not yet verified:** byte-string queries (none seen), multi-batch inserts (over 100 records), call sites in a real addon file, profiler overhead.

## 1. Product

**Vision:** turn Odoo's own profile into a short list of proved problems, and stop them coming back.

| Item | Decision |
|---|---|
| Users | Odoo 20 addon developers, reviewers, CI owners |
| Use cases | Find N+1 in a feature; prove a fix; block query growth in CI |
| Non-goals | Monitoring, dashboard, replacing the profiler, automatic fixes, AI advice, database tuning |
| Against the native profiler | It records and draws. We group, judge and compare |
| Against [Auspex](https://apps.odoo.com/apps/modules/20.0/auspex) | Paid, installed in Odoo, watches live traffic. Ours: free, offline, deterministic test sizes, CI result |
| Against SQL-Log-Analyzer | It flags repeats by a fixed count. Ours: proof by growth across sizes |

We do not claim to be the only one. Our search was short.

## 2. MVP scope

| Idea | In? | Why |
|---|---|---|
| A, B Import and internal model | Yes | Needed |
| C Fingerprint | Yes | Needed |
| D Rank by cost | Yes | Cheap and useful |
| E, F Repeated patterns and N+1 | Yes | The main value |
| G Source location | Yes | Proven by samples |
| H, I Findings and advice | Yes, advice from fixed rule text only | Explainable |
| J HTML report | Yes, with JSON | One file, easy to share. Markdown dropped |
| K Compare and CI check | Yes | Main difference |
| L Query plans | No | Odoo already does it |

**Input:** `profiler.json()` with the `sql` collector. **Environment:** tool needs Python 3.12; recording needs Odoo 20 and PostgreSQL 16.
**Limits:** no field names, no cache hits, no live traffic, no cron unless wrapped, misses N+1 when test data repeats the same related records.

## 3. Architecture

```
+------------------ developer's Odoo 20 test ------------------+
|  Profiler(db=None, collectors=['sql'])  ->  run.json         |
+--------------------------------------------------------------+
                              |
   ingestion -> model -> normalise -> analyse -> findings -> report (HTML, JSON)
                                                    |
                                                baseline -> exit code
```

| Component | Core? | Needs Odoo | Needs PostgreSQL | Job |
|---|---|---|---|---|
| `ingestion` | Core | Knows its JSON only | No | Validate and load |
| `model` | Core | No | No | Data classes |
| `normalize` | Core | No | No | Fingerprint, call site |
| `analyze` | Core | No | No | Groups, verdict |
| `report` | Core | No | No | HTML, JSON |
| `baseline` | Core | No | No | Save and compare |
| `cli` | Core | No | No | Commands |
| `bench/` module | Optional | Yes | Yes | Planted cases |

Only `ingestion` knows Odoo's JSON shape. Standard library only.

## 4. Pipeline

| Stage | In | Out | On bad data |
|---|---|---|---|
| Validate | file | parsed JSON | stop, exit 2, name the missing key |
| Load | JSON | `Run` with `Query` list | skip a broken query, count it |
| Normalise | `Query` | fingerprint, call site | empty stack: `framework` |
| Group | queries of all runs | `Group` per (call site, fingerprint) | - |
| Judge | groups and sizes | `Finding` list | one size: only "suspected" |
| Report | findings | HTML, JSON | write whole file or nothing |

## 5. Data model

Frozen data classes. Five only.

| Entity | Required | Optional | Checks |
|---|---|---|---|
| `Run` | operation, duration, queries | size, created, skipped count | duration 0 or more; size 1 or more |
| `Query` | template, values hash, duration, stack | context | duration 0 or more |
| `SourceLocation` | path, function, line | source text, occurrence index | path made relative to addons |
| `Group` | location, fingerprint, counts by size, SQL time by size, distinct values by size | callers | counts match queries |
| `Finding` | section 8 | | verdict from the fixed list |

`Run` owns `Query`. `Group` points to queries of many runs. `Finding` comes from one `Group`.
A session is a folder of runs, so it needs no class. Trace, recommendation and benchmark result need no class in the MVP.
JSON output carries `schema_version`. Raw values are never serialised.
**Missing data:** no `time`: count the query, mark time unknown. No `full_query`: cannot tell values apart, verdict stays "suspected". Missing source text: use the rule in section 7.

## 6. SQL fingerprint

| Option | Good | Bad | Decision |
|---|---|---|---|
| `pglast` (real PostgreSQL parser) | Most correct | Compiled, GPL licence, clashes with MIT | No |
| `sqlglot` / `sqlparse` | Pure Python | Extra dependency; PostgreSQL gaps (**Guess**) | Not now |
| Small own tokenizer | No dependency, enough for templates | Not a parser | **Yes** |

We start from Odoo's template, which already has `%s`. So the job is small.

1. Byte string: decode it.
2. Tokenise: strings (including `E''` and `$$`), quoted names, numbers, comments, words, symbols. This is a token reader, not one large regular expression.
3. Strings, numbers and placeholders become `?`. Comments are dropped.
4. Keywords lower case. Quoted identifiers unchanged.
5. `IN (?, ?)` and repeated `VALUES` rows collapse to `(?+)`.
6. Join with single spaces. Fingerprint = first 16 hex of SHA-256.
7. Collision: if two different texts give one hash, use the full hash for both.

Limits: same meaning written differently gives two fingerprints. Table names built at run time give many.
`SAVEPOINT` names with random parts are normalised to one.

## 7. N+1 detection

**Application frame:** not in `odoo/orm`, `odoo/tools`, `odoo/sql_db.py`, `odoo/service`, `odoo/http`, Python's standard library or `site-packages`.
**Call site:** innermost application frame. Identity = relative path, function, source text. If source text is empty: path, function and the order of that call inside the function.

`growth = (count at n2 - count at n1) / (n2 - n1)`, using the smallest and largest size.

| Verdict | Condition | Fails CI | Confidence | Severity |
|---|---|---|---|---|
| Confirmed N+1 | growth 0.5 or more, values differ | Yes | High | by SQL time share |
| Confirmed repeat | growth 0.5 or more, same values | Yes | High | by SQL time share |
| Batched growth | growth above 0, below 0.5 | No | Medium | Low |
| Constant repeat | growth 0, 5 or more | No | Medium | Low |
| Suspected | one size, 5 or more, values differ | No | Low | Low |

Severity: High if the group takes 30% or more of SQL time at the largest size, Medium from 10%, else Low.
Confidence is three named levels, not a made-up number. With three or more sizes, "confirmed" also needs counts to rise at every step.
Not used: record access patterns and ORM operation names. The profile does not carry them.
All limits (0.5, 5, 30%, 10%) are **Guesses** to be tuned.

**Positive:** `search_count` in a loop: 10 and 100 queries, growth 1.0, values differ. Confirmed N+1.
**Negative:** `mapped('country_id.name')`: 2 and 2, growth 0. No finding.
**Negative:** `create` of a list: 4 and 4. No finding. At 1,000 records inserts split by 100, growth about 0.01: batched.
**False positive risk:** a loop over companies or journals that grows with test data by design. Answer: accept it in config with a reason.
**False negative:** related records shared between rows; a slow single query; a branch the data never takes.

## 8. Finding schema

| Field | Content |
|---|---|
| `id` | hash of identity and fingerprint |
| `rule` | `OPIT001` N+1, `OPIT002` repeat, `OPIT003` batched, `OPIT004` constant, `OPIT005` suspected |
| `title`, `description` | from the rule, filled with numbers |
| `severity`, `confidence`, `verdict` | section 7 |
| `evidence` | counts, growth, distinct values, SQL time, sizes |
| `query` | fingerprint text |
| `location`, `callers` | file, function, line; up to 5 |
| `impact` | "queries at size n: c". No promised speed gain |
| `investigate`, `optimise` | fixed text per rule, for example "read all ids in one `search` or `_read_group`" |
| `functional_risk` | for example "batching can change access rule or ordering behaviour; test it" |
| `limitations` | what this rule can get wrong |
| `references` | Odoo performance documentation link |

Ranking: verdict, then severity, then SQL time.

**Commands:** `opit analyze`, `opit compare before/ after/`, `opit baseline runs/`, `opit check runs/ --baseline file`.
Exit 0 pass, 1 worse, 2 bad input. `check` fails on a new confirmed finding, higher growth, or more total queries than allowed. Time never fails CI. Sizes come from `--sizes` or a file name ending `_<size>_<run>.json`.

## 9. Security and privacy

- No network. No AI service. No database connection. No SQL is executed. No `EXPLAIN`.
- No patching of Odoo.
- `full_query` is hashed with a random per-run salt and dropped.
- Reports hold templates and fingerprints only. Literals inside templates are masked too.
- HTML: every value escaped, no script, no outside links loaded, strict content security policy.
- Input limits: file size cap (default 200 MB), no `pickle`, no `eval`.
- Source lines are code, not data, but `--no-source` removes them.
- Input files hold real values: keep out of git. `.gitignore` covers them. The samples in `proof/` hold made-up data.

## 10. Risk register

| Risk | Chance | Effect | Answer |
|---|---|---|---|
| Odoo changes the JSON | Medium | High | One adapter, sample files tested |
| Uses internal Odoo behaviour | Medium | Medium | Pin tested Odoo date |
| Wrong fingerprint | Medium | High | Token reader with many cases |
| Call site lands on framework code | Medium | High | Skip list; test with a real addon |
| False positives | Medium | High | Growth proof, accept list |
| Incomplete profiles | Low | Medium | Section 5 rules, show skipped count |
| Large files and memory | Medium | Medium | Drop `full_query` early; measure |
| Sensitive data leaks | Medium | High | Section 9 and a test for it |
| Unsafe HTML | Low | High | Escape all; test with hostile input |
| Dependencies | Low | Low | None at run time |
| Future Odoo or Python | High | Medium | One adapter per Odoo version |
| Already covered by others | High | High | Stay narrow; ask users early |

## 11. Tests and benchmarks

| Test type | What |
|---|---|
| Unit | fingerprint, call site, verdict |
| Parser | real sample files, missing keys, wrong types, cut file |
| False positive and negative | planted cases, both directions |
| Integration | record on Odoo 20, run CLI, check exit code |
| Large | 10,000 and 1,00,000 generated queries |
| Report | same input gives same output |
| Security | marker values never appear in output; script text stays text |

| Measure | How |
|---|---|
| Load and analyse time | `time.perf_counter`, 10 runs, median |
| Memory | peak RSS of the CLI process |
| Size scaling | 100, 1,000, 10,000, 1,00,000 queries |
| Precision | correct confirmed / all confirmed, hand checked |
| Recall | planted found / planted |
| False positive rate | wrong / all findings on 10 standard operations |
| Recording overhead | same operation with and without profiler, 30 runs |

No expected numbers. **Targets:** 10,000 queries under 10 s and 500 MB.

## 12. Repository

```
odoo-performance-intelligence/
  pyproject.toml  README.md  LICENSE (MIT)  SECURITY.md  CONTRIBUTING.md
  src/opit/
    cli.py          commands
    model.py        data classes
    ingestion.py    Odoo 20 adapter
    normalize.py    fingerprint and call site
    analyze.py      groups, verdict, ranking
    report.py       HTML and JSON
    baseline.py     save and compare
    config.py       TOML settings
  tests/            unit/  integration/  fixtures/
  bench/opit_bench/ Odoo module with planted cases
  examples/         recording snippet
  docs/             spec, decisions, evidence
```

One file per job. Folders come only when a file grows too big.

## 13. Milestones

Each one ends with code, test output and, where it applies, measured numbers in `docs/evidence/`.

| M | Objective and files | Needs | Tests and acceptance | Risk | Done when |
|---|---|---|---|---|---|
| 0 | Proof of data: `record.py` | - | Counts steady | Data too poor | **Done**, except addon call site and byte strings |
| 1 | `pyproject`, `model`, `ingestion` | M0 | All 40 samples load; bad input exits 2 | Shape gaps | `pip install` works, tests pass |
| 2 | `normalize` | M1 | Fingerprint cases; call sites match known lines | Wrong frames | Tests pass |
| 3 | `analyze`, `cli analyze` | M2 | N+1 samples confirmed, batch samples clean | Thresholds | Same verdict 20 runs |
| 4 | `report` | M3 | Security tests | Leaks | No marker value in output |
| 5 | `baseline`, `check`, `compare` | M3 | Planted regression exits 1 | Noisy failures | Unchanged run exits 0 |
| 6 | `bench` module, real addons | M5 | Precision and recall recorded | False alarms | Numbers in evidence |
| 7 | README, licence, release | M6 | New user reaches a report in 15 minutes | Docs weak | Tag `0.1.0` |

Effort: M1 to M7 about 5 weeks part time (**Guess**). Installing `bench` needs your yes.

## 14. Decision records

| # | Decision | Other option | Trade-off |
|---|---|---|---|
| 1 | Read profiler files, keep the native profiler | Own collector | Less data, far less risk |
| 2 | Standalone Python | Odoo addon | No screen; easy CI |
| 3 | Fingerprint before analysis | Compare raw text | Needed for grouping |
| 4 | N+1 needs growth proof | Count repeats | User records two sizes |
| 5 | No patching | Patch ORM for field names | No field names |
| 6 | No AI advice | AI text | Plain but repeatable and private |
| 7 | No SQL parser dependency | `pglast`, `sqlglot` | Some rare queries split |
| 8 | HTML and JSON | Dashboard | Less to build |

## 15. Definition of done for the MVP

- Installs with `pip` on Python 3.12, no run-time dependency.
- All tests pass; planted cases give the expected verdicts.
- Precision, recall, time and memory measured and written down.
- No record value in any report.
- `check` works in one example CI job.
- README states the limits in section 2.
