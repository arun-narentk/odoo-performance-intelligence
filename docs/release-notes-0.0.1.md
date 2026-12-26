# 0.0.1, experimental

For Odoo 20.0. Offline: reads files, connects to nothing.

- `opit analyze`: N+1 suspicion, repeated queries, slow queries, high SQL time. HTML and JSON.
- `opit compare`: before and after, exit code for CI.
- `opit validate`: check profile files.
- `opit plan`: notes on a saved PostgreSQL JSON plan.

Not for production diagnosis. Tried only by its author, on controlled cases and two addons.
See [evidence](evidence/) for what was measured and what was not.
