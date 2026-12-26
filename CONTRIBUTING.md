# Contributing

1. Set up as in [docs/development-setup.md](docs/development-setup.md).
2. One change, with its tests.
3. Before sending: `pytest --cov`, `ruff check`, `ruff format --check`, `mypy` must pass.
4. No new run-time dependency without discussion.
5. Never put real profiler files, customer data or SQL values in the repository, tests or issues.
