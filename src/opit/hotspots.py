"""Queries that cost a lot of time, whether or not they repeat.

Times come from one machine with the profiler on, so these are places to look, not faults.
"""

import hashlib
from collections.abc import Sequence

from opit.callsite import application_frame, short_path
from opit.config import Config
from opit.fingerprint import fingerprint
from opit.model import Evidence, Finding, Level, Query, Run, SourceLocation, Verdict

_REFERENCE = "https://www.odoo.com/documentation/20.0/developer/reference/backend/performance.html"


def hotspots(runs: Sequence[Run], config: Config | None = None) -> list[Finding]:
    """One finding per operation, query shape and kind, from its worst run."""
    config = config or Config()
    found: dict[tuple[str, str, Verdict], tuple[float, Finding]] = {}
    for run in runs:
        groups: dict[str, list[Query]] = {}
        for query in run.queries:
            if query.duration is None:
                continue
            try:
                groups.setdefault(fingerprint(query.template).sql, []).append(query)
            except ValueError:
                continue
        total = sum(q.duration or 0.0 for queries in groups.values() for q in queries)
        for sql, queries in groups.items():
            spent = sum(q.duration or 0.0 for q in queries)
            slowest = max(queries, key=lambda q: q.duration or 0.0)
            share = spent / total if total else 0.0
            checks = (
                (Verdict.SLOW_QUERY, (slowest.duration or 0.0) >= config.slow_query_seconds),
                (
                    Verdict.HIGH_SQL_TIME,
                    spent >= config.min_hot_seconds and share >= config.high_time_share,
                ),
            )
            for verdict, matched in checks:
                key = (run.operation, sql, verdict)
                if matched and (key not in found or spent > found[key][0]):
                    finding = _finding(run, sql, verdict, queries, slowest, share, config)
                    found[key] = (spent, finding)
    return [finding for _, finding in sorted(found.values(), key=lambda item: -item[0])]


def _finding(
    run: Run,
    sql: str,
    verdict: Verdict,
    queries: list[Query],
    slowest: Query,
    share: float,
    config: Config,
) -> Finding:
    spent = sum(q.duration or 0.0 for q in queries)
    worst = slowest.duration or 0.0
    frame = application_frame(slowest.stack)
    location = None
    if frame is not None:
        source = frame.source.strip() if config.include_source else ""
        location = SourceLocation(short_path(frame.file), frame.function, frame.line, source)
    slow = verdict == Verdict.SLOW_QUERY
    size = run.size or 1
    values = len({q.values_hash for q in queries if q.values_hash})
    identity = f"{run.operation}|{sql}|{verdict}"
    return Finding(
        id=hashlib.sha256(identity.encode()).hexdigest()[:16],
        rule="OPIT006" if slow else "OPIT007",
        title="Slow query" if slow else "Much of the SQL time is in one query shape",
        description=(
            f"{run.operation}: one call took {worst * 1000:.1f} ms."
            if slow
            else f"{run.operation}: {len(queries)} call(s) took {spent * 1000:.1f} ms, "
            f"{share:.0%} of the SQL time."
        ),
        verdict=verdict,
        severity=Level.HIGH if share >= config.high_time_share else Level.MEDIUM,
        confidence=Level.LOW,
        evidence=Evidence((size,), (len(queries),), (values,), (spent,)),
        fingerprint=sql,
        location=location,
        operation=run.operation,
        impact=f"{spent * 1000:.1f} ms of SQL time in the worst run",
        investigate="Look at the query plan in Odoo (Profiles > SQL queries) or with opit plan.",
        optimise="No change is advised before the plan is read.",
        functional_risk="None until something is changed.",
        matched=(f"slowest call {worst * 1000:.1f} ms", f"share of SQL time {share:.0%}"),
        missing=("the query plan", "timings from a server with real data"),
        limitations=("Times vary with load, cache and data size.",),
        references=(_REFERENCE,),
    )
