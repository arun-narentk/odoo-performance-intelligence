# Query plan notes

```bash
psql -X -q -At -d yourdb -c "EXPLAIN (FORMAT JSON) SELECT ..." > plan.json
opit plan plan.json
```

`ANALYZE` adds real row counts but **runs the query**. Use it only on a test database, and never
for a statement that writes. The tool itself never connects to a database.

| Note | When |
|---|---|
| `seq_scan` | a filter threw away 1,000 rows or more per loop |
| `row_estimate` | expected and real rows differ 10 times or more |
| `nested_loop` | the inner side ran 100 times or more |
| `disk_sort` | a sort used disk |

All except parts of the plan shape need `ANALYZE`. A note is a place to look, not a fault.
Not done: linking a plan to a finding (a plan file does not hold its SQL), buffers analysis,
plan comparison. Tested with PostgreSQL 16 plans made from temporary tables.
