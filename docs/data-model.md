# Data model

All classes are frozen dataclasses in `opit.model`.

| Class | Holds | Required |
|---|---|---|
| `Frame` | one stack line | file, line, function |
| `Query` | one SQL execution | index, template |
| `Run` | one profiled operation | operation, duration, queries |
| `SourceLocation` | call site, relative path | path, function, line |
| `Evidence` | numbers for each size | sizes, counts, distinct_values, sql_time |
| `Finding` | one diagnosis | id, rule, title, description, verdict, severity, confidence, evidence, fingerprint |

Missing data is `None`, never a made-up zero. Times are in seconds.

**Why dataclasses:** no run-time dependency, typed, enough for this size. Pydantic would add a
dependency. Typed dictionaries do not check anything at run time.

**JSON form:** `{"schema_version": 1, "kind": "run" | "finding", "data": {...}}`, keys sorted.
Unknown or missing fields are errors. Error messages name the place, not the value.

**Sensitive data:** `Query` has no field for raw values, only `values_hash`. A `template` can
still contain literals written into the SQL. Fingerprinting masks them in summaries, but a saved `Run`
still holds the original template, so do not share saved runs.
