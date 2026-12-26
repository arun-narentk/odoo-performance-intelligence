"""Read the JSON written by Odoo 20's ``Profiler.json()``.

This is the only module that knows Odoo's format. SQL values are hashed here and
never kept.
"""

import hashlib
import json
import re
import secrets
from pathlib import Path
from typing import Any

from opit.callsite import short_path
from opit.logs import logger
from opit.model import Frame, Query, Run, ValidationError

_SIZE_IN_NAME = re.compile(r"_(\d{1,9})_\d+\.json$")
# Odoo names a profile "function (/full/path.py:12)" or after the URL with its query string
_PATH_IN_NAME = re.compile(r"\(([^()]*[/\\][^()]*):(\d+)\)")
_URL_QUERY = re.compile(r"\?\S*")


def size_from_name(path: Path) -> int | None:
    """Record count from a name like ``<operation>_<size>_<run>.json``."""
    match = _SIZE_IN_NAME.search(path.name)
    return int(match[1]) or None if match else None


def _public_name(name: Any) -> Any:
    """Remove local folders and URL parameters, which can hold secrets."""
    if not isinstance(name, str):
        return name  # the model rejects it
    name = _PATH_IN_NAME.sub(lambda m: f"({short_path(m[1])}:{m[2]})", name)
    return _URL_QUERY.sub("", name)


def load_profile(
    path: Path, max_bytes: int, size: int | None = None, salt: bytes | None = None
) -> Run:
    """Load one profile file.

    ``salt`` makes value hashes repeatable. By default it is random for each call,
    so hashes can be compared inside one run only.
    """
    document = _read_json(path, max_bytes)
    if not isinstance(document, dict):
        raise ValidationError(f"{path}: expected a JSON object")
    for key in ("name", "duration", "collectors"):
        if key not in document:
            raise ValidationError(f"{path}: missing '{key}'")
    collectors = document["collectors"]
    if not isinstance(collectors, dict) or not isinstance(collectors.get("sql"), list):
        raise ValidationError(f"{path}: missing 'collectors.sql'. Record with collectors=['sql']")

    salt = secrets.token_bytes(16) if salt is None else salt
    queries: list[Query] = []
    skipped = without_time = 0
    for index, entry in enumerate(collectors["sql"]):
        try:
            query = _query(index, entry, salt)
        except ValidationError as error:
            logger.warning("%s: query %d skipped: %s", path.name, index, error)
            skipped += 1
            continue
        without_time += query.duration is None
        queries.append(query)
    if without_time:
        logger.warning("%s: %d queries have no usable time", path.name, without_time)

    try:
        return Run(
            operation=_public_name(document["name"]),
            duration=document["duration"],
            queries=tuple(queries),
            size=size,
            created=document.get("create_date") or None,
            session=document.get("session") or None,
            skipped=skipped,
        )
    except ValidationError as error:
        raise ValidationError(f"{path}: {error}") from None


def _read_json(path: Path, max_bytes: int) -> Any:
    try:
        with path.open("rb") as handle:
            raw = handle.read(max_bytes + 1)
    except OSError as error:
        raise ValidationError(f"cannot read {path}: {error.strerror}") from None
    if len(raw) > max_bytes:
        raise ValidationError(f"{path}: larger than the limit of {max_bytes} bytes")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValidationError(f"{path}: not valid UTF-8 JSON") from None
    except RecursionError:
        raise ValidationError(f"{path}: JSON is nested too deeply") from None


def _query(index: int, entry: Any, salt: bytes) -> Query:
    if not isinstance(entry, dict):
        raise ValidationError("entry is not an object")
    stack = entry.get("stack", [])
    if not isinstance(stack, list):
        raise ValidationError("stack is not a list")
    full_query = entry.get("full_query")
    values_hash = None
    if isinstance(full_query, str):
        data = full_query.encode("utf-8", "surrogatepass")
        values_hash = hashlib.blake2b(data, key=salt, digest_size=16).hexdigest()
    return Query(
        index=index,
        template=entry.get("query", ""),
        duration=_time(entry.get("time")),
        stack=tuple(_frame(item) for item in stack),
        values_hash=values_hash,
    )


def _time(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value < float("inf"):
        return float(value)
    return None


def _frame(item: Any) -> Frame:
    if not isinstance(item, list) or len(item) != 4:
        raise ValidationError("stack line is not [file, line, function, source]")
    file, line, function, source = item
    return Frame(file, line, function, "" if source is None else source)
