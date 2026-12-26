"""Find repeated query patterns and say how strong the N+1 evidence is.

Queries are grouped by operation, call site and fingerprint. Every verdict is a
suspicion with its reasons, never a proof. Rules are in docs/detection.md.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field

from opit.callsite import application_frame, short_path
from opit.config import Config
from opit.fingerprint import Fingerprint, fingerprint
from opit.logs import logger
from opit.model import Evidence, Finding, Level, Query, Run, SourceLocation, Verdict

# Statements Odoo sends by itself. Repeating them says nothing about the ORM code.
_FRAMEWORK_SQL = ("savepoint ", "release ", "rollback ", "set ", "select nextval")
_DISTINCT_SHARE = 0.9  # "values differ" means at least this share is different

_REFERENCE = "https://www.odoo.com/documentation/20.0/developer/reference/backend/performance.html"

_TITLES = {
    Verdict.LIKELY_N_PLUS_ONE: ("OPIT001", "Likely N+1: one query per record"),
    Verdict.POSSIBLE_N_PLUS_ONE: ("OPIT002", "Possible N+1: repeated query"),
    Verdict.REPEATED_QUERY: ("OPIT003", "Repeated query"),
    Verdict.INSUFFICIENT_EVIDENCE: ("OPIT004", "Repeated query, not enough evidence"),
}

# operation, has a record count, call site, fingerprint
Key = tuple[str, bool, tuple[str, str, int] | None, str]


@dataclass
class _Group:
    mark: Fingerprint
    source: str = ""
    # (size, run position) -> queries
    by_run: dict[tuple[int | None, int], list[Query]] = field(default_factory=dict)
    callers: tuple[SourceLocation, ...] = ()


def detect(runs: Sequence[Run], config: Config | None = None) -> list[Finding]:
    config = config or Config()
    groups, sql_time = _group(runs)
    # runs without a record count are judged apart, so they are not lost
    sizes_by_operation: dict[tuple[str, bool], set[int | None]] = {}
    for run in runs:
        sizes_by_operation.setdefault((run.operation, run.size is not None), set()).add(run.size)

    findings = []
    for key, group in groups.items():
        finding = _judge(key, group, sizes_by_operation[key[0], key[1]], sql_time, config)
        if finding is not None:
            findings.append(finding)
    order = list(Verdict)
    levels = [Level.HIGH, Level.MEDIUM, Level.LOW]
    findings.sort(key=lambda f: (order.index(f.verdict), levels.index(f.severity), f.id))
    return findings


def _group(runs: Sequence[Run]) -> tuple[dict[Key, _Group], dict[tuple[str, int | None], float]]:
    groups: dict[Key, _Group] = {}
    sql_time: dict[tuple[str, int | None], float] = {}  # largest SQL time of one run
    cache: dict[str, Fingerprint | None] = {}
    unreadable = 0
    for number, run in enumerate(runs):
        total = sum(query.duration or 0.0 for query in run.queries)
        sql_time[run.operation, run.size] = max(total, sql_time.get((run.operation, run.size), 0.0))
        for query in run.queries:
            if query.template not in cache:
                try:
                    cache[query.template] = fingerprint(query.template)
                except ValueError:
                    cache[query.template] = None
            mark = cache[query.template]
            if mark is None:
                unreadable += 1
                continue
            frame = application_frame(query.stack)
            site = (short_path(frame.file), frame.function, frame.line) if frame else None
            group = groups.setdefault(
                (run.operation, run.size is not None, site, mark.id), _Group(mark)
            )
            group.by_run.setdefault((run.size, number), []).append(query)
            if frame and not group.callers:
                group.source = frame.source.strip()
                group.callers = _callers(query)
    if unreadable:
        logger.warning("%d queries could not be read as SQL and were not judged", unreadable)
    return groups, sql_time


def _callers(query: Query) -> tuple[SourceLocation, ...]:
    """Application frames of one query, innermost first, at most five."""
    found: list[SourceLocation] = []
    stack = query.stack
    while stack and len(found) < 5:
        frame = application_frame(stack)
        if frame is None:
            break
        found.append(SourceLocation(short_path(frame.file), frame.function, frame.line))
        stack = stack[: stack.index(frame)]
    return tuple(found)


def _judge(
    key: Key,
    group: _Group,
    all_sizes: set[int | None],
    sql_time: dict[tuple[str, int | None], float],
    config: Config,
) -> Finding | None:
    operation, sized, site, _ = key
    sizes = sorted(size for size in all_sizes if size is not None)
    # for each size take the run where this group ran most often
    worst: dict[int | None, list[Query]] = {}
    keys: list[int | None] = [*sizes] or [None]  # None: size not given
    for size in keys:
        found = [queries for (s, _), queries in group.by_run.items() if s == size]
        worst[size] = max(found, key=len, default=[])
    counts = [len(worst[size]) for size in keys]
    largest = sizes[-1] if sizes else None
    scaled = len(sizes) >= 2
    growth = (counts[-1] - counts[0]) / (sizes[-1] - sizes[0]) if scaled else None
    rising = scaled and all(a < b for a, b in zip(counts, counts[1:], strict=False))
    most = max(counts)
    if most < config.min_repeats and not (rising and (growth or 0) >= config.min_growth):
        return None

    top = worst[largest]
    hashes = [query.values_hash for query in top if query.values_hash is not None]
    values_known = len(hashes) == len(top) and bool(top)
    distinct = len(set(hashes))
    differ = values_known and distinct >= _DISTINCT_SHARE * len(top)
    read = group.mark.sql.startswith(("select", "with"))
    framework = group.mark.sql.startswith(_FRAMEWORK_SQL)

    matched: list[str] = []
    missing: list[str] = []
    if most >= config.min_repeats:
        matched.append(f"ran {most} times in one run")
    if growth is None:
        missing.append("runs at two or more record counts")
    elif growth >= config.min_growth and rising:
        matched.append(f"count rises with records ({growth:.2f} more queries per record)")
    if not values_known:
        missing.append("hashes of the query values")
    elif differ:
        matched.append(f"values differ ({distinct} distinct in {len(top)})")
    if site is None:
        missing.append("an application line in the stack")
    else:
        matched.append("all from one application line")
    if read:
        matched.append("it is a read")

    verdict, confidence, why = _classify(
        framework, growth, rising, values_known, differ, site is not None, read, len(sizes), config
    )
    times = [_total(worst[size]) for size in keys]
    share_base = sql_time.get((operation, largest), 0.0)
    share = times[-1] / share_base if times[-1] is not None and share_base > 0 else None
    if share is None:
        severity = Level.LOW
        missing.append("query times, so severity is left low")
    elif share >= config.high_time_share:
        severity = Level.HIGH
    elif share >= config.medium_time_share:
        severity = Level.MEDIUM
    else:
        severity = Level.LOW

    rule, title = _TITLES[verdict]
    location = None
    if site is not None:
        source = group.source if config.include_source else ""
        location = SourceLocation(site[0], site[1], site[2], source)
    where = f"{site[0]}:{site[2]}" if site else "an unknown place"
    per_size = ", ".join(
        f"{count} at {size} records" if size else f"{count} queries"
        for size, count in zip(keys, counts, strict=True)
    )
    identity = f"{operation}|{site}|{group.mark.id}" + ("" if sized else "|no size")
    n_plus_one = verdict in (Verdict.LIKELY_N_PLUS_ONE, Verdict.POSSIBLE_N_PLUS_ONE)
    # Evidence needs sizes; 1 stands for "size not given"
    evidence = Evidence(
        tuple(sizes) or (1,),
        tuple(counts),
        tuple(len({q.values_hash for q in worst[s] if q.values_hash}) for s in keys),
        tuple(times),
        growth,
    )
    return Finding(
        id=hashlib.sha256(identity.encode()).hexdigest()[:16],
        rule=rule,
        title=title,
        description=f"{operation}: {where} sent this query {per_size}. {why}",
        verdict=verdict,
        severity=severity,
        confidence=confidence,
        evidence=evidence,
        fingerprint=group.mark.sql,
        location=location,
        callers=group.callers,
        impact=f"{counts[-1]} database round trips at the largest size measured",
        investigate=(
            "Look for a loop around this line that reads or searches one record at a time."
            if n_plus_one
            else "Check whether the same result can be asked once and reused."
        ),
        optimise=(
            "Read or search all ids in one call, or group with _read_group."
            if n_plus_one
            else "No change is advised from this evidence alone."
        ),
        operation=operation,
        functional_risk="Batching can change ordering, access checks or error handling. Test it.",
        matched=tuple(matched),
        missing=tuple(missing),
        limitations=(
            "SQL counts cannot prove N+1.",
            "A loop that must query once per record looks the same as a mistake.",
        ),
        references=(_REFERENCE,),
    )


def _classify(
    framework: bool,
    growth: float | None,
    rising: bool,
    values_known: bool,
    differ: bool,
    has_site: bool,
    read: bool,
    size_count: int,
    config: Config,
) -> tuple[Verdict, Level, str]:
    if framework:
        return Verdict.REPEATED_QUERY, Level.HIGH, "Odoo sends this statement by itself."
    if values_known and not differ:
        return (
            Verdict.REPEATED_QUERY,
            Level.MEDIUM,
            "Many calls ask with the same values, so it is repeated work, not one per record.",
        )
    if growth is None:
        if differ and has_site:
            return (
                Verdict.POSSIBLE_N_PLUS_ONE,
                Level.LOW,
                "Values differ, but with one size we cannot see growth.",
            )
        return (
            Verdict.INSUFFICIENT_EVIDENCE,
            Level.LOW,
            "One size only, and values or line are unknown.",
        )
    if rising and growth >= config.min_growth:
        if differ and has_site and read:
            level = Level.HIGH if size_count >= 3 else Level.MEDIUM
            return Verdict.LIKELY_N_PLUS_ONE, level, "The count follows the number of records."
        reason = "it writes" if not read else "values or line are unknown"
        return (
            Verdict.POSSIBLE_N_PLUS_ONE,
            Level.MEDIUM,
            f"The count follows records, but {reason}.",
        )
    return (
        Verdict.REPEATED_QUERY,
        Level.MEDIUM,
        "The count does not follow the number of records closely.",
    )


def _total(queries: list[Query]) -> float | None:
    times = [query.duration for query in queries if query.duration is not None]
    return sum(times) if times else None
