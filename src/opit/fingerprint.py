"""A stable id for a normalised query."""

import hashlib
from dataclasses import dataclass

from opit.normalize import normalize

# Raise this when a rule in normalize.py changes, as old ids stop matching.
RULES_VERSION = 1


@dataclass(frozen=True, slots=True)
class Fingerprint:
    id: str  # full SHA-256, so two different texts will not share an id
    sql: str
    had_literals: bool


def fingerprint(template: str) -> Fingerprint:
    normalized = normalize(template)
    digest = hashlib.sha256(f"{RULES_VERSION}\n{normalized.sql}".encode()).hexdigest()
    return Fingerprint(digest, normalized.sql, normalized.had_literals)
