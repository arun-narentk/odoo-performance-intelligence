# Development set-up

Needs Python 3.12 or newer. Tested with 3.12.16.

```bash
python3.12 -m venv .venv
```

```bash
.venv/bin/pip install -e '.[dev]'
```

Checks:

```bash
.venv/bin/pytest --cov
```

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

```bash
.venv/bin/mypy
```
