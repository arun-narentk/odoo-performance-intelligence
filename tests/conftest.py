import pytest

from opit.model import (
    Evidence,
    Finding,
    Frame,
    Level,
    Query,
    Run,
    SourceLocation,
    Verdict,
)


@pytest.fixture
def run() -> Run:
    frame = Frame("addons/demo/models/demo.py", 12, "compute", "self.search([])")
    query = Query(0, "SELECT id FROM t WHERE a = %s", 0.002, (frame,), "abc123")
    return Run("demo", 0.01, (query, Query(1, "SELECT 1")), size=10)


@pytest.fixture
def finding() -> Finding:
    location = SourceLocation("demo/models/demo.py", "compute", 12)
    return Finding(
        id="f1",
        rule="OPIT001",
        title="Query per record",
        description="10 queries for 10 records",
        verdict=Verdict.LIKELY_N_PLUS_ONE,
        severity=Level.HIGH,
        confidence=Level.HIGH,
        evidence=Evidence((10, 100), (10, 100), (10, 100), (0.01, None), 1.0),
        fingerprint="SELECT ?",
        location=location,
        callers=(location,),
        limitations=("example",),
    )
