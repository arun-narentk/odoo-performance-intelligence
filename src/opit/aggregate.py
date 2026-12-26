"""Group the queries of one or more runs by fingerprint. No judgement here."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from opit.callsite import application_frame, short_path
from opit.fingerprint import Fingerprint, fingerprint
from opit.logs import logger
from opit.model import Query, Run

MAX_EXAMPLES = 3


@dataclass(frozen=True, slots=True)
class Source:
    path: str
    function: str
    line: int
    count: int


@dataclass(frozen=True, slots=True)
class QueryFamily:
    """All queries with one fingerprint. Times are ``None`` when not recorded."""

    fingerprint: str
    sql: str
    count: int
    counts_by_run: dict[int, int]  # position of the run in the input -> count
    distinct_values: int  # most distinct values seen inside one run
    timed_count: int
    total_time: float | None
    average_time: float | None
    min_time: float | None
    max_time: float | None
    time_share: float | None
    examples: tuple[str, ...]
    sources: tuple[Source, ...]


@dataclass(frozen=True, slots=True)
class Aggregation:
    families: tuple[QueryFamily, ...]
    unreadable: int  # queries whose SQL could not be read, never dropped silently


@dataclass
class _Bucket:
    mark: Fingerprint
    queries: list[tuple[int, Query]] = field(default_factory=list)


def aggregate(runs: Sequence[Run]) -> Aggregation:
    buckets: dict[str, _Bucket] = {}
    cache: dict[str, Fingerprint | None] = {}
    unreadable = 0
    for number, run in enumerate(runs):
        for query in run.queries:
            if query.template not in cache:
                cache[query.template] = _read(query.template)
            mark = cache[query.template]
            if mark is None:
                unreadable += 1
                continue
            buckets.setdefault(mark.id, _Bucket(mark)).queries.append((number, query))
    if unreadable:
        logger.warning("%d queries could not be read as SQL", unreadable)

    all_time = sum(
        query.duration or 0.0 for bucket in buckets.values() for _, query in bucket.queries
    )
    families = [_family(bucket, all_time) for bucket in buckets.values()]
    families.sort(key=lambda family: (-family.count, family.fingerprint))
    return Aggregation(tuple(families), unreadable)


def _read(template: str) -> Fingerprint | None:
    try:
        return fingerprint(template)
    except ValueError:  # NormalizationError; the message holds no SQL
        return None


def _family(bucket: _Bucket, all_time: float) -> QueryFamily:
    times = [query.duration for _, query in bucket.queries if query.duration is not None]
    total = sum(times) if times else None
    values: dict[int, set[str]] = {}
    sources: Counter[tuple[str, str, int]] = Counter()
    examples: dict[str, None] = {}
    for number, query in bucket.queries:
        if query.values_hash is not None:
            values.setdefault(number, set()).add(query.values_hash)
        frame = application_frame(query.stack)
        if frame is not None:
            sources[short_path(frame.file), frame.function, frame.line] += 1
        # original text is shown only when no value is written inside it
        if not bucket.mark.had_literals and len(examples) < MAX_EXAMPLES:
            examples[query.template] = None
    return QueryFamily(
        fingerprint=bucket.mark.id,
        sql=bucket.mark.sql,
        count=len(bucket.queries),
        counts_by_run=dict(sorted(Counter(number for number, _ in bucket.queries).items())),
        distinct_values=max((len(found) for found in values.values()), default=0),
        timed_count=len(times),
        total_time=total,
        average_time=total / len(times) if total is not None else None,
        min_time=min(times, default=None),
        max_time=max(times, default=None),
        time_share=total / all_time if total is not None and all_time > 0 else None,
        examples=tuple(examples),
        sources=tuple(Source(*key, count) for key, count in sorted(sources.items())),
    )
