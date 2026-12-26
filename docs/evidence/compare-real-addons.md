# Performance comparison

Result: **improvement**. Comparability: **comparable**.

## Workloads

| Operation | Records | Queries before | Queries after | ms before | ms after | Time |
|---|---|---|---|---|---|---|
| developer_units | 10 | 20 | 2 | 11.0 | 0.9 | faster |
| developer_units | 50 | 100 | 2 | 64.7 | 1.4 | faster |
| developer_units | 100 | 200 | 2 | 133.8 | 1.7 | faster |
| restaurant_counts | 10 | 21 | 3 | 15.7 | 1.3 | faster |
| restaurant_counts | 50 | 101 | 3 | 80.5 | 1.9 | faster |
| restaurant_counts | 100 | 201 | 3 | 128.6 | 2.7 | faster |

## New findings: 0


## Resolved findings: 4

- likely_n_plus_one in developer_units at developer.py:72
- likely_n_plus_one in developer_units at developer.py:71
- likely_n_plus_one in restaurant_counts at restaurant.py:60
- likely_n_plus_one in restaurant_counts at restaurant.py:59

## Still there findings: 0


## Limits

- Odoo, PostgreSQL and data set are not recorded in the profiles, so not checked.
- A difference does not prove what caused it.
