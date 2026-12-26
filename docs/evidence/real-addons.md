# First test on real addon code

Date: 27-Dec-2026. Two addons (restaurant and real estate) on Odoo 20.0, in a
test database. Script `proof/bench.py`: 2 compute methods, 10/50/100 records, 3 runs. Rolled back.

| Line | Code | Queries at 10/50/100 | Result |
|---|---|---|---|
| `restaurant.py:59` | `search_count` of tables per restaurant | 10/50/100 | likely_n_plus_one |
| `restaurant.py:60` | `search_count` of menu items per restaurant | 10/50/100 | likely_n_plus_one |
| `developer.py:71` | `search_count` of units per developer | 10/50/100 | likely_n_plus_one |
| `developer.py:72` | `search_count` of available units per developer | 10/50/100 | likely_n_plus_one |

All four match the code. No other finding was reported.

## After the fix

Both methods now use `_read_group`. Median of 3 runs, profiler on, all counts zero.

| Operation | Records | Queries before -> after | ms before -> after |
|---|---|---|---|
| restaurant counts | 10 / 50 / 100 | 21/101/201 -> 3/3/3 | 15.7/80.5/128.6 -> 1.3/1.9/2.7 |
| developer units | 10 / 50 / 100 | 20/100/200 -> 2/2/2 | 11.0/64.7/133.8 -> 0.9/1.4/1.7 |

`opit analyze` reports 0 findings on the new profiles. With real tables, items and units, the new
counts equal the old `search_count` results, also for an unsaved record.

Not measured: screen load time, large child tables. These four were chosen by reading the code, so this shows that known
cases are found. It does not show how many unknown cases are missed.
