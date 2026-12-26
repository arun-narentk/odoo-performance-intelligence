"""JSON form of the internal model (not of Odoo's profiler files)."""

import json
from collections.abc import Callable
from dataclasses import MISSING, asdict, fields
from pathlib import Path
from typing import Any

from opit.model import (
    Evidence,
    Finding,
    Frame,
    Level,
    Query,
    Run,
    SourceLocation,
    ValidationError,
    Verdict,
)

SCHEMA_VERSION = 1
_KINDS: dict[str, type[Run] | type[Finding]] = {"run": Run, "finding": Finding}

Converter = Callable[[Any, str], Any]


def dumps(item: Run | Finding) -> str:
    """Return the same text for the same object."""
    kind = next(name for name, cls in _KINDS.items() if type(item) is cls)
    document = {"schema_version": SCHEMA_VERSION, "kind": kind, "data": asdict(item)}
    return json.dumps(document, sort_keys=True, indent=2, allow_nan=False)


def loads(text: str) -> Run | Finding:
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValidationError(
            f"not valid JSON at line {error.lineno}, column {error.colno}"
        ) from None
    except RecursionError:
        raise ValidationError("JSON is nested too deeply") from None
    if not isinstance(document, dict) or set(document) != {"schema_version", "kind", "data"}:
        raise ValidationError("expected an object with schema_version, kind and data")
    if document["schema_version"] != SCHEMA_VERSION:
        raise ValidationError(f"schema_version: only {SCHEMA_VERSION} is supported")
    if document["kind"] == "run":
        return _run(document["data"], "data")
    if document["kind"] == "finding":
        return _finding(document["data"], "data")
    raise ValidationError("kind: expected 'run' or 'finding'")


def load_file(path: Path, max_bytes: int) -> Run | Finding:
    try:
        with path.open("rb") as handle:
            raw = handle.read(max_bytes + 1)
    except OSError as error:
        raise ValidationError(f"cannot read {path}: {error.strerror}") from None
    if len(raw) > max_bytes:
        raise ValidationError(f"{path}: larger than the limit of {max_bytes} bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ValidationError(f"{path}: not UTF-8 text") from None
    return loads(text)


def _build(cls: type, data: Any, where: str, converters: dict[str, Converter]) -> Any:
    if not isinstance(data, dict):
        raise ValidationError(f"{where}: expected an object")
    known = {field.name: field for field in fields(cls)}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise ValidationError(f"{where}: {len(unknown)} unknown field(s)")
    missing = [name for name, f in known.items() if f.default is MISSING and name not in data]
    if missing:
        raise ValidationError(f"{where}: missing {', '.join(missing)}")
    values = {
        name: converters[name](value, f"{where}.{name}")
        if name in converters and value is not None
        else value
        for name, value in data.items()
    }
    try:
        return cls(**values)
    except ValidationError as error:
        raise ValidationError(f"{where}.{error}") from None


def _list(convert: Converter | None = None) -> Converter:
    def read(value: Any, where: str) -> tuple[Any, ...]:
        if not isinstance(value, list):
            raise ValidationError(f"{where}: expected a list")
        if convert is None:
            return tuple(value)
        return tuple(convert(item, f"{where}[{number}]") for number, item in enumerate(value))

    return read


def _choice(cls: type[Verdict] | type[Level]) -> Converter:
    def read(value: Any, where: str) -> Any:
        try:
            return cls(value)
        except ValueError:
            raise ValidationError(f"{where}: not one of the allowed values") from None

    return read


def _frame(data: Any, where: str) -> Frame:
    frame: Frame = _build(Frame, data, where, {})
    return frame


def _query(data: Any, where: str) -> Query:
    query: Query = _build(Query, data, where, {"stack": _list(_frame)})
    return query


def _run(data: Any, where: str) -> Run:
    run: Run = _build(Run, data, where, {"queries": _list(_query)})
    return run


def _location(data: Any, where: str) -> SourceLocation:
    location: SourceLocation = _build(SourceLocation, data, where, {})
    return location


def _evidence(data: Any, where: str) -> Evidence:
    lists = {name: _list() for name in ("sizes", "counts", "distinct_values", "sql_time")}
    evidence: Evidence = _build(Evidence, data, where, lists)
    return evidence


def _finding(data: Any, where: str) -> Finding:
    finding: Finding = _build(
        Finding,
        data,
        where,
        {
            "verdict": _choice(Verdict),
            "severity": _choice(Level),
            "confidence": _choice(Level),
            "evidence": _evidence,
            "location": _location,
            "callers": _list(_location),
            "matched": _list(),
            "missing": _list(),
            "limitations": _list(),
            "references": _list(),
        },
    )
    return finding
