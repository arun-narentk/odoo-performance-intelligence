# Security and privacy

## Profiler files are sensitive
They hold SQL with real values, source lines and local paths. Do not commit them, attach them to
issues or send them to anyone.

## What the tool does
No network, no database connection, no SQL execution, no change to Odoo or your code.
Values are hashed with a random salt and dropped. Reports mask literals. Local folders in profile
names and URL parameters are removed.

## What a report can still show
Table and column names, JSON keys used with `->>`, Python source lines (`--no-source` removes
them), file names, operation names, and ids inside a URL path. Read a report before sharing it.
JSON written with `opit.serialization` from a `Run` keeps the original SQL templates.

## Reporting a problem
Mail info@armorait.com. Do not include real data.
