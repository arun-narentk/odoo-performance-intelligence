"""Internal data model. Independent of the Odoo profiler format.

Every class checks its own values. Error messages name the field and never
repeat the value, because values may be sensitive.
"""

import math
from dataclasses import dataclass
from enum import StrEnum


class ValidationError(ValueError):
    """Data does not fit the model."""


class Verdict(StrEnum):
    """None of these is a proof. SQL counts alone cannot prove N+1."""

    LIKELY_N_PLUS_ONE = "likely_n_plus_one"
    POSSIBLE_N_PLUS_ONE = "possible_n_plus_one"
    REPEATED_QUERY = "repeated_query"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    SLOW_QUERY = "slow_query"
    HIGH_SQL_TIME = "high_sql_time"


class Level(StrEnum):
    """Used for both severity and confidence."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def _text(name: str, value: object, *, empty: bool = False) -> None:
    if not isinstance(value, str) or (not empty and not value):
        raise ValidationError(f"{name}: expected {'a' if empty else 'a non-empty'} string")


def _integer(name: str, value: object, minimum: int = 0) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValidationError(f"{name}: expected an integer, {minimum} or more")


def _number(name: str, value: object) -> None:
    if (
        not isinstance(value, int | float)
        or isinstance(value, bool)
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValidationError(f"{name}: expected a finite number, 0 or more")


def _items(name: str, value: object, kind: type) -> None:
    if not isinstance(value, tuple) or not all(isinstance(item, kind) for item in value):
        raise ValidationError(f"{name}: expected a list of {kind.__name__}")


def _instance(name: str, value: object, kind: type) -> None:
    if not isinstance(value, kind):
        raise ValidationError(f"{name}: expected {kind.__name__}")


@dataclass(frozen=True, slots=True)
class Frame:
    """One line of a Python stack. ``source`` is empty outside the addons path."""

    file: str
    line: int
    function: str
    source: str = ""

    def __post_init__(self) -> None:
        _text("file", self.file)
        _integer("line", self.line)
        _text("function", self.function)
        _text("source", self.source, empty=True)


@dataclass(frozen=True, slots=True)
class Query:
    """One SQL execution. Raw values are never kept, only their hash.

    ``duration`` is in seconds. ``None`` means the profile did not give it.
    """

    index: int
    template: str
    duration: float | None = None
    stack: tuple[Frame, ...] = ()
    values_hash: str | None = None

    def __post_init__(self) -> None:
        _integer("index", self.index)
        _text("template", self.template)
        if self.duration is not None:
            _number("duration", self.duration)
        _items("stack", self.stack, Frame)
        if self.values_hash is not None:
            _text("values_hash", self.values_hash)


@dataclass(frozen=True, slots=True)
class Run:
    """One profiled execution of one operation."""

    operation: str
    duration: float
    queries: tuple[Query, ...]
    size: int | None = None
    created: str | None = None
    session: str | None = None
    odoo_version: str | None = None
    python_version: str | None = None
    skipped: int = 0

    def __post_init__(self) -> None:
        _text("operation", self.operation)
        _number("duration", self.duration)
        _items("queries", self.queries, Query)
        if len({query.index for query in self.queries}) != len(self.queries):
            raise ValidationError("queries: index values must be unique")
        if self.size is not None:
            _integer("size", self.size, minimum=1)
        for name in ("created", "session", "odoo_version", "python_version"):
            if getattr(self, name) is not None:
                _text(name, getattr(self, name))
        _integer("skipped", self.skipped)


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """Where a query came from, with a path relative to the addons folder."""

    path: str
    function: str
    line: int
    source: str = ""
    occurrence: int | None = None

    def __post_init__(self) -> None:
        _text("path", self.path)
        if self.path.startswith(("/", "\\")):
            raise ValidationError("path: must be relative")
        _text("function", self.function)
        _integer("line", self.line)
        _text("source", self.source, empty=True)
        if self.occurrence is not None:
            _integer("occurrence", self.occurrence)


@dataclass(frozen=True, slots=True)
class Evidence:
    """Measured numbers behind a finding. All lists follow ``sizes``."""

    sizes: tuple[int, ...]
    counts: tuple[int, ...]
    distinct_values: tuple[int, ...]
    sql_time: tuple[float | None, ...]
    growth: float | None = None

    def __post_init__(self) -> None:
        for name in ("sizes", "counts", "distinct_values", "sql_time"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or not value:
                raise ValidationError(f"{name}: expected a non-empty list")
            if len(value) != len(self.sizes):
                raise ValidationError(f"{name}: must have one entry for each size")
        for size in self.sizes:
            _integer("sizes", size, minimum=1)
        if list(self.sizes) != sorted(set(self.sizes)):
            raise ValidationError("sizes: must be rising, without repeats")
        for count, distinct in zip(self.counts, self.distinct_values, strict=True):
            _integer("counts", count)
            _integer("distinct_values", distinct)
            if distinct > count:
                raise ValidationError("distinct_values: cannot be more than counts")
        for time in self.sql_time:
            if time is not None:
                _number("sql_time", time)
        # growth can be negative, so only check that it is a finite number
        if self.growth is not None and (
            not isinstance(self.growth, int | float) or not math.isfinite(self.growth)
        ):
            raise ValidationError("growth: expected a finite number")


@dataclass(frozen=True, slots=True)
class Finding:
    """One diagnosis. Advice text is fixed text chosen by the rule."""

    id: str
    rule: str
    title: str
    description: str
    verdict: Verdict
    severity: Level
    confidence: Level
    evidence: Evidence
    fingerprint: str
    location: SourceLocation | None = None
    callers: tuple[SourceLocation, ...] = ()
    impact: str = ""
    investigate: str = ""
    optimise: str = ""
    functional_risk: str = ""
    operation: str = ""
    matched: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    references: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("id", "rule", "title", "description", "fingerprint"):
            _text(name, getattr(self, name))
        _instance("verdict", self.verdict, Verdict)
        _instance("severity", self.severity, Level)
        _instance("confidence", self.confidence, Level)
        _instance("evidence", self.evidence, Evidence)
        if self.location is not None:
            _instance("location", self.location, SourceLocation)
        _items("callers", self.callers, SourceLocation)
        for name in ("impact", "investigate", "optimise", "functional_risk", "operation"):
            _text(name, getattr(self, name), empty=True)
        _items("matched", self.matched, str)
        _items("missing", self.missing, str)
        _items("limitations", self.limitations, str)
        _items("references", self.references, str)
