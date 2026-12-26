# Demo: a query for every record

Needs an Odoo 20 test database with only `base`. All changes are rolled back.
The workloads are made for this demo. They are not production measurements.

1. Put this repository in the Odoo source folder as `opit/` and install it.
2. Record the profiles (from the Odoo source folder):

```bash
echo "p='opit/proof/workloads.py'; exec(compile(open(p).read(), p, 'exec'))" | python odoo-bin shell -c odoo.conf --no-http --log-level=warn
```

3. Analyse them:

```bash
opit analyze opit/proof/workload_samples --out demo-report
```

Expect `likely_n_plus_one` for `read_one_by_one` and `search_per_record`, `possible_n_plus_one`
for `write_per_record`, `repeated_query` for three others, and nothing for the prefetched loop
and the report totals. `lookup_shared_value` is a per record lookup that the tool misses.

4. Compare a bad and a good version: keep one case in each folder under the same file names and
   run `opit compare before/ after/ --fail-on-regression`. A measured example on two real addons
   is in [evidence/compare-real-addons.md](evidence/compare-real-addons.md).

## Talking points
1. Odoo's profiler shows every query. It does not say which ones grow with data.
2. Record the same action with 10 and 100 records.
3. Read the finding: line, counts, what matched, what is missing.
4. Fix, record again, compare.
