# OPIT Phase 1: feasibility and architecture

Date: 27-Dec-2026. Some points were corrected in [phase2-mvp-spec.md](phase2-mvp-spec.md). No code written. Nothing installed. Nothing was run or measured.

Source read: a local copy of Odoo `20.0.0 final`. It is not a git checkout, so it was not compared with the latest GitHub `20.0`. Line numbers are from this copy. Upstream: https://github.com/odoo/odoo/tree/20.0

Marks used: **Fact** = read in source or a public page. **Guess** = not yet proved.

## 1. Executive summary

- The project is possible. A useful first version needs no Odoo patching.
- The original wide vision is **already largely sold** for Odoo 20 by [Auspex](https://apps.odoo.com/apps/modules/20.0/auspex): N+1 with proof, line of code, percentiles, before and after module update, dashboard. It is paid (OPL-1) and says it is beta.
- So do not build another dashboard or monitor.
- The open space we found: a **free, open-source, offline analyser** for Odoo's own profiler data, with a command line and a pass/fail check for CI (automatic test run on every code change).
- Recommended MVP: one detector (repeated queries and N+1), done very accurately, plus before/after compare.
- Honest limit: this is a small niche. If the goal is a product with a screen, we are late.

## 2. Odoo 20 native profiler

| Component | Source | Type | What it gives | Limit | How to extend |
|---|---|---|---|---|---|
| `Profiler` | `tools/profiler.py:460` | Documented | Context manager, wall and CPU time, saves to `ir.profile` | Stores raw data, no findings. Saved only at end | Pass own collectors |
| `Collector` | `tools/profiler.py:80` | Internal base class | Registry by name, `add()`, `post_process()` | No promise of stability | Subclass it |
| `SQLCollector` | `tools/profiler.py:162` | Documented by name `sql` | Query template, full query, start, time, Python stack, context | No row count, no ORM field name | Subclass, or read its output |
| `PeriodicCollector` | `tools/profiler.py:248` | Documented (`traces_async`) | Stack samples from a side thread, optional RSS memory | Sampling, misses short calls. Long C calls can freeze it | Interval setting |
| `QwebCollector` | `tools/profiler.py:344` | Documented (`qweb`) | Time and queries per template directive | QWeb only | Not needed for MVP |
| `ExecutionContext` | `tools/profiler.py:441` | Internal | Adds labels to stack levels | In source, only QWeb uses it (`ir_qweb.py:1028`) | Could label our own blocks |
| `ir.profile` | `ir_profile.py:21` | Model | `sql`, `traces_async`, `qweb` as JSON text, `sql_count`, `duration`, `cpu_duration` | Removed after 30 days (`:53`). System admin only | Export rows |
| `ir.profile.query` | `ir_profile_query.py:45` | Model | One row per query, `EXPLAIN ANALYZE` inside a savepoint | Manual, one record at a time | Reuse for plans, do not copy |
| Sessions | `ir_profile.py:193`, `http/router.py:462` | UI and RPC | Turn on per user, with expiry | Off for websocket and evented server. Wraps `serve_db` only | Use as it is |
| Stack traces | `tools/profiler.py:42` | Internal | file, line number, function, source line | Cut at the profiler start frame (kept in `init_stack_trace`) | Enough to group by call site |
| Speedscope | `tools/speedscope.py`, `web/controllers/profiling.py` | UI and download | Flame graph. Options `aggregate_sql`, `constant_time` | Picture only, no ranking. Viewer loads from a CDN by default | Do not rebuild |
| Query count tests | `tests/common.py:851`, `:880` | Test API | `assertQueries`, `assertQueryCount` | You must already know the right number. No cause given | Our CI check adds cause |
| Test profiling | `tests/common.py:1060` | Test API | `self.profile()` marks warm or cold | Manual reading | Main input for benchmarks |
| Request log | `http/server_log.py:116` | Log line | Query count, query time, other time per request | No detail | Good for finding which request to profile |
| SQL debug log | `sql_db.py:398` onward | Log | Every query at DEBUG, per table totals | Noisy, no stack | Not needed |
| Preload profiling | `service/server.py:1511` | Env variables | Profiles server start and module load | Start-up only | Leave alone |

Scheduled actions: we saw no profiler use in `ir_cron.py`. To profile a cron, wrap the call in `Profiler` yourself.

### Three findings that shape the design

1. **Query templates are already there.** `SQLCollector` stores `query` (with `%s`) apart from `full_query` (`profiler.py:177`). Grouping similar queries is cheap. Two cases still need cleaning: `execute_values` sends a finished byte string with values inside (`sql_db.py:459`), and multi-row inserts differ by row count.
2. **Every query already carries its Python stack.** N+1 can be judged offline from saved profiles.
3. **The field name is not in the stack.** A frame has function name only. We can report the compute method and line, but "which field" is a guess unless read from source.

## 3. Existing tools

| Tool | What it does | Good | Limit | Active? | Odoo 20 | Our stand |
|---|---|---|---|---|---|---|
| Odoo profiler | Section 2 | Built in | Raw data | Yes | Yes | Read its data |
| [Auspex](https://apps.odoo.com/apps/modules/20.0/auspex) | Always-on request monitor inside Odoo, N+1 proof, alerts, database health | Very close to our vision. States no monkey-patching, about 2 ms on 100-query requests (their number, on Odoo 18) | Paid OPL-1, beta 0.13, needs install on the server. We saw no CI command line | Yes | Yes | Do not copy |
| [SQL-Log-Analyzer](https://github.com/sabr-odoo/SQL-Log-Analyzer) | Browser extension. Reads SQL logs or profiler JSON, finds repeats (5 or more), heavy queries, index ideas | Local only, plain language | Fixed thresholds. No licence file seen by GitHub. No CI use seen. 0 stars | Pushed Nov-2026 | Not stated | Closest free rival. Do better on proof and CI |
| Performance Studio (Apps store) | Monitoring dashboard, slow queries, alerts | Broad | Listing seen for 14 to 19 | Not checked | Not seen | Do not copy |
| Slow Page Finder (19.0) | Slow request list | Simple | No root cause | Not checked | Not seen | Ignore |
| Smile Perf Analyzer | Logs slow RPC, SQL, recompute | Open source AGPL | Listings up to 14 only | Looks old | No | Ignore |
| OCA `server-tools` profiler | cProfile and PostgreSQL log | Open | No `profiler` folder on branches 17.0 to 20.0 | Old | No | Ignore |
| New Relic, OpenTelemetry modules | Send traces to outside services | Production view | Generic, no ORM diagnosis | Not checked | Not seen | Later export at most |
| [py-spy](https://github.com/benfred/py-spy), [austin](https://github.com/P403n1x87/austin), [scalene](https://github.com/plasma-umass/scalene) | Python CPU profilers | Mature, low cost | Know nothing about ORM or SQL | Pushed Dec-2026 | Any | Recommend, do not copy |
| [PoWA](https://github.com/powa-team/powa), `pg_stat_statements`, [pev2](https://github.com/dalibo/pev2), pganalyze | PostgreSQL workload and plans | Strong on the database | Cannot point to Odoo code | Yes (GitHub dates) | Any | Link to them |
| [nplusone](https://github.com/jmcarp/nplusone) | N+1 finder for other Python ORMs | Idea reference | Not for Odoo, last push 2022 | No | No | Read only |

Search was short. There may be private tools or ones we did not find. Store listings were read from the public page, not tried.

## 4. Feature gap and scores

1 = low, 5 = high. For difficulty, overhead and false alarm risk, **low is better**. These scores are our judgement.

| Idea | Feasible | Useful | Unique | Difficulty | Overhead | False alarms | Adoption |
|---|---|---|---|---|---|---|---|
| A. Analyse profiler output | 5 | 4 | 3 | 2 | 1 | 2 | 4 |
| B. Repeated query fingerprints | 5 | 4 | 2 | 1 | 1 | 3 | 3 |
| C. Map SQL to ORM and source | 4 | 4 | 2 | 3 | 1 | 3 | 3 |
| D. N+1 with evidence | 4 | 5 | 2 | 3 | 1 | 2 with two data sizes | 4 |
| E. Costly computed and relational fields | 3 | 4 | 3 | 4 | 2 | 4 | 3 |
| F. Python time against SQL time | 4 | 3 | 1 | 2 | 2 | 2 | 2 |
| G. Rank by impact and confidence | 4 | 4 | 3 | 3 | 1 | 3 | 3 |
| H. Before and after compare | 5 | 4 | 3 | 2 | 1 | 2 | 4 |
| I. CI regression check | 4 | 5 | 4 | 3 | 1 | 2 for counts, 5 for time | 4 |
| J. Explained advice from evidence | 3 | 3 | 2 | 4 | 1 | 4 | 3 |

## 5. Product direction

**"Find N+1 and query growth from Odoo's own profiles, and fail the build when it gets worse."**

- Input: profiles Odoo already makes.
- Output: short ranked findings with proof.
- Strongest proof: run the same operation with 10 and with 100 records. If queries at one call site grow with records, it is real. Auspex does a similar thing on live traffic; we do it on purpose in tests.
- Open source. LGPL-3 suits Odoo users. MIT is fine if the core imports nothing from Odoo.
- The name uses "Odoo". Check Odoo's trademark rules before release.

## 6. Instrumentation points

Common points: thread safe means "safe when each thread keeps its own data".

| Point | Source | API | Hook exists? | Patch needed? | Threads / workers | Transaction risk | Clash with profiler | Overhead | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| SQL execute | `sql_db.py:398`, hooks `:411` | Internal | Yes, `thread.query_hooks` | No | Per thread, per worker | Hook must not raise or query | No if added alongside | Yes, not measured | **Use through `SQLCollector`** |
| Query counters | `sql_db.py:433` | Internal | Read only | No | Per thread | None | None | Tiny | Use in tests |
| HTTP request | `http/router.py:278`, `:462` | Internal | Profiler sessions | No | Per thread | None | It is the profiler | As profiler | Use sessions |
| RPC method | `service/model.py:31` `call_kw` | Internal | No | Yes | OK | Retry runs code again | Adds stack frames | Small | Not needed, request name is enough |
| ORM search, fetch, create, write | `orm/models.py:1452`, `:3098`, `:4088`, `:3805` | Public methods | `_inherit` per model | For all models, override `base` or patch | OK | A bug changes data behaviour | Adds frames | On every call | **Avoid**, stacks already show them |
| Computed fields | `orm/fields.py:2073`, `orm/models.py:4452` | Internal | `_compute_field_value` can be overridden | For field name, override on `base` | OK | Inside recompute, risky | Adds frames | On every compute | Avoid in MVP |
| Field read and cache | `orm/fields.py:1816`, `_to_prefetch` `:1762` | Internal | No | Yes | OK | High risk | Yes | Very high | **Never** |
| Python functions | `tools/profiler.py:248` | Documented | `traces_async` | No | Side thread | None | Is the profiler | Sampling cost | Use as it is |
| Transaction | `sql_db.py:554`, `:567`, `service/model.py` | Internal | `cr.precommit`, `postcommit` (**Guess**, not read) | Unclear | Per cursor | High | None | Small | Out of scope |
| Workers | `service/server.py` | Internal | `post_load` (`modules/module.py:547`) | For anything more, yes | Fork and gevent differ | None | Gevent profiling is off | - | Out of scope |
| Cron jobs | `ir_cron.py:402`, `:461` | Internal | No | Yes, or wrap in the job | Per thread | Own commits | None | - | Document manual wrap |

**Result: the MVP needs no runtime hook and no patch.** The test run for the two-size check uses the public profiler context manager.

Where offline analysis is not enough (later, only if needed):
- exact field name behind a query,
- row counts returned,
- cache hits, since a cache hit makes no query and leaves no trace.

A small custom `Collector` can add row counts later (**Guess**: the cursor row count may not be ready inside the current hook, which runs before and after `execute` without the result).

## 7. Architecture

```
Odoo profiler -> ir.profile rows -> exporter -> profile.json
                                                   |
                       loader (version adapter) -> model
                                                   |
                    fingerprint -> group by call site -> detectors
                                                   |
                     findings -> ranking -> report (md, json) / CI exit code
```

| Part | Job | Depends on |
|---|---|---|
| `adapters/odoo20` | Only place that knows Odoo's JSON shape | Input file |
| `model` | Query, frame, profile, finding | Nothing |
| `fingerprint` | Normalise SQL | model |
| `callsite` | First non-framework frame, plus the loop frame | model |
| `detectors` | One class each, returns findings with proof | model |
| `compare` | Before and after, growth with record count | findings |
| `report` | Markdown and JSON | findings |
| `cli` | `analyze`, `compare`, `check` | all |
| `exporter` | Read `ir_profile` rows with a read-only `SELECT` | Database, optional |

- **Extension:** new detector = new class in a registry.
- **Config:** one TOML file (thresholds, ignore list, own addon paths).
- **Lifecycle:** run, report, exit. No service, no database of its own.
- **Errors:** unknown format stops with a clear message. A broken entry is skipped and counted in the report.
- **Storage:** plain files.
- **Privacy:** drop `full_query` and `memory` by default. Mask literals in fingerprints. No network calls. No telemetry. Profile files can hold customer data: say so in the README.
- **Safety:** never run SQL from a profile file. Plan checks stay inside Odoo's own `ir.profile.query`.
- Dashboard, plan analysis, advice engine: not in MVP.

## 8. Risks

| Risk | Level | Answer |
|---|---|---|
| Auspex or Odoo covers the same ground | High | Stay small: open, offline, CI |
| Few people use it | High | Show results on 3 real modules before polishing. Ask 5 developers in week 1 |
| False alarms destroy trust | High | Show proof and confidence. "Confirmed" only with growth across sizes |
| Odoo changes the JSON shape | Medium | One adapter, sample files in tests |
| Repeated queries that are correct (batches of 1000, sequences, savepoints) | Medium | Ignore list, look at call site and growth |
| Profiler itself slows and changes timing | Medium | Judge on counts first, time second |
| Sensitive data in profiles | Medium | Section 7 privacy rules |
| Cache state changes counts | Medium | Warm up, then measure; report cold apart |
| One developer, part time | Medium | One detector only |

## 9. MVP scope

**In**
- Load exported profiles (`sql` collector; `traces_async` only to show total Python time).
- Fingerprints, call sites, repeated query groups, N+1 verdict.
- `analyze` (one profile), `compare` (two profiles), `check` (CI, fails on growth).
- Markdown and JSON report.

**Out:** dashboard, live monitoring, automatic fixes, AI advice, index advice, `EXPLAIN` analysis, memory analysis, cron hooks, Odoo 19 and older.

| Item | Decision |
|---|---|
| Environment | Python same as Odoo 20 needs (check `release.py` minimum), PostgreSQL supported by Odoo 20, Linux and macOS |
| Install | `pip install` from source. No Odoo module to install |
| Input | JSON file made from `ir_profile` rows |
| Output | `report.md`, `report.json`, exit code 0 or 1 |
| Performance | **Target:** 10,000 queries analysed in under 10 seconds, under 500 MB. To be measured |
| Security | No network, no SQL execution, values removed by default |

## 10. Roadmap (about 10 to 12 hours a week)

| Week | Work | Gate to move ahead |
|---|---|---|
| 1 | Make real profiles on Odoo 20, save samples, ask developers | Data shape proved. People want it |
| 2 | Loader, fingerprint, call site | Unit tests pass on real samples |
| 3 | N+1 detector, `analyze` | Finds all planted cases |
| 4 | `compare`, `check`, report | CI run fails on a planted regression |
| 5 | Try on real standard and custom modules, tune | False alarm rate known |
| 6 | Docs, licence, first release | Acceptance list met |

## 11. First 10 tasks

1. Make a throwaway Odoo 20 database (needs your yes for any module install).
2. Record profiles of 3 operations; save the raw JSON.
3. Write down the exact JSON shape and the `execute_values` case.
4. Compare `sql_count` with the request log count for the same request.
5. Measure time with profiler off, `sql` only, `sql` plus `traces_async`.
6. Agree the finding format (fields, confidence levels).
7. Loader and adapter with sample tests.
8. Fingerprint with tests (`IN`, `ANY`, multi-row `VALUES`, byte strings).
9. Call site rule (skip `odoo/orm`, find the loop line).
10. Benchmark module with planted good and bad cases.

## 12. Testing and benchmarks

Workloads: batch ORM (good case), query inside a loop, one `browse` per id, computed field with search inside, `pg_sleep` slow query, CPU-heavy method, same read cold and warm. Each at 1, 10, 100, 1000 records.

| Measure | How |
|---|---|
| Query count | `cr.sql_log_count` difference, matched with `ir.profile.sql_count` |
| SQL time | Sum of entry `time`, cross-checked with `pg_stat_statements` |
| Request time | `ir.profile.duration` and the request log |
| Python time | `duration` minus SQL time (includes waiting, say so). `cpu_duration` as second view |
| Memory | Profiler `memory_profile` RSS, plus peak RSS of our CLI |
| Profiler overhead | Same run off / `sql` / both, 30 repeats, median and 95th percentile |
| Detection accuracy | Planted cases found / planted cases |
| False alarm rate | Wrong findings / all findings, checked by hand on standard Odoo operations |

Keep a fixed data seed, same machine, one worker, and record versions. No numbers exist yet.

## 13. Repository structure

```
opit/
  pyproject.toml
  README.md  LICENSE  SECURITY.md  CONTRIBUTING.md
  src/opit/
    cli.py  model.py  fingerprint.py  callsite.py  compare.py
    adapters/odoo20.py
    detectors/nplus1.py
    report/markdown.py  report/json.py
    export/ir_profile.py
  tests/unit/  tests/fixtures/
  bench/opit_bench/        Odoo module for planted cases
  docs/
```

Keep it as its own repository, apart from any addons.

## 14. Acceptance criteria

- Reads profiles from Odoo 20.0 without changing Odoo.
- Finds every planted N+1 case at 10 and 100 records.
- No "confirmed" finding on the planted good batch cases.
- False alarm rate on 10 standard operations is measured and written down; target below 1 in 10 for "confirmed".
- Each finding shows query shape, count, total time, file and line, and why.
- `check` returns 1 on a planted regression and 0 on an unchanged run, 20 times in a row.
- Default report has no record values.
- A new user gets the first report within 15 minutes using the README.

## 15. Open questions

1. Is Auspex good enough for you already? Try it on a copy database (paid, your decision).
2. Who is the user: you, or the community? This decides how much polish.
3. How large do `ir.profile.sql` rows get on heavy operations?
4. What does the profiler cost on Odoo 20?
5. How often does a call site hide inside a lambda or `mapped`, giving a poor line?
6. Does the Speedscope download keep enough data to be a second input? (Today we plan to use `ir_profile` rows.)
7. Has latest GitHub `20.0` changed any line above?
8. Is there demand for CI query checks beyond `assertQueryCount`?
