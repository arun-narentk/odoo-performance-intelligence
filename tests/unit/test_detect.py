from pathlib import Path

import pytest

from opit.config import Config
from opit.detect import detect
from opit.ingestion import load_profile, size_from_name
from opit.model import Frame, Level, Query, Run, Verdict
from opit.serialization import dumps, loads

PROOF = Path(__file__).parents[2] / "proof"
APP = (Frame("/srv/odoo/addons/demo/m.py", 7, "go", "self.search(x)"),)
SELECT = "SELECT a FROM t WHERE id = %s"


def runs(counts, sql=SELECT, stack=APP, values="differ", duration=0.001, sized=True):
    """One run for each size; ``counts`` maps size to number of queries."""
    made = []
    for size, count in counts.items():
        queries = tuple(
            Query(
                i,
                sql,
                duration,
                stack,
                {"differ": f"h{i}", "same": "h", "none": None}[values],
            )
            for i in range(count)
        )
        made.append(Run("op", 1.0, queries, size=size if sized else None))
    return made


def only(found):
    assert len(found) == 1
    return found[0]


def test_growth_with_different_values_is_likely():
    finding = only(detect(runs({10: 10, 50: 50, 100: 100})))
    assert (finding.verdict, finding.confidence) == (Verdict.LIKELY_N_PLUS_ONE, Level.HIGH)
    assert (finding.evidence.counts, finding.evidence.growth) == ((10, 50, 100), 1.0)
    assert (finding.location.path, finding.location.line) == ("demo/m.py", 7)
    assert finding.severity == Level.HIGH and finding.missing == ()
    assert loads(dumps(finding)) == finding


def test_two_sizes_give_medium_confidence():
    assert only(detect(runs({10: 10, 100: 100}))).confidence == Level.MEDIUM


@pytest.mark.parametrize(
    ("made", "verdict"),
    [
        (runs({10: 10, 100: 100}, values="same"), Verdict.REPEATED_QUERY),
        (runs({10: 8, 100: 8}), Verdict.REPEATED_QUERY),
        (runs({100: 5, 300: 7}), Verdict.REPEATED_QUERY),
        (runs({10: 10, 100: 100}, sql='SAVEPOINT "x"', values="none"), Verdict.REPEATED_QUERY),
        (runs({10: 10, 100: 100}, sql="UPDATE t SET a = %s"), Verdict.POSSIBLE_N_PLUS_ONE),
        (runs({10: 10, 100: 100}, stack=()), Verdict.POSSIBLE_N_PLUS_ONE),
        (runs({10: 10, 100: 100}, values="none"), Verdict.POSSIBLE_N_PLUS_ONE),
        (runs({10: 10}), Verdict.POSSIBLE_N_PLUS_ONE),
        (runs({10: 10}, sized=False), Verdict.POSSIBLE_N_PLUS_ONE),
        (runs({10: 10}, stack=()), Verdict.INSUFFICIENT_EVIDENCE),
        (runs({10: 10}, values="none"), Verdict.INSUFFICIENT_EVIDENCE),
    ],
)
def test_it_does_not_over_claim(made, verdict):
    assert only(detect(made)).verdict == verdict


def test_a_few_queries_are_not_reported():
    assert detect(runs({10: 2, 100: 2})) == []
    assert detect(runs({10: 4})) == []
    assert detect([]) == []
    assert detect([Run("op", 1.0, ())]) == []


def test_missing_time_is_said():
    finding = only(detect(runs({10: 10, 100: 100}, duration=None)))
    assert finding.severity == Level.LOW
    assert finding.evidence.sql_time == (None, None)
    assert any("times" in item for item in finding.missing)


def test_source_can_be_left_out():
    finding = only(detect(runs({10: 10}), Config(include_source=False)))
    assert finding.location.source == ""


def test_repeat_runs_give_the_same_single_finding():
    made = runs({10: 10, 100: 100})
    assert detect(made * 3) == detect(made)


def test_unreadable_sql_is_logged_not_judged(caplog):
    assert detect(runs({10: 10}, sql="SELECT 'x")) == []
    assert "could not be read" in caplog.text


def load(folder):
    return [
        load_profile(path, 10_000_000, size_from_name(path), salt=b"t")
        for path in sorted((PROOF / folder).glob("*.json"))
    ]


@pytest.mark.skipif(not (PROOF / "workload_samples").is_dir(), reason="local samples not in git")
def test_controlled_odoo_workloads():
    found: dict[str, set[Verdict]] = {}
    for finding in detect(load("workload_samples")):
        found.setdefault(finding.description.split(":")[0], set()).add(finding.verdict)
    assert found == {
        "read_one_by_one": {Verdict.LIKELY_N_PLUS_ONE},
        "search_per_record": {Verdict.LIKELY_N_PLUS_ONE},
        "write_per_record": {Verdict.POSSIBLE_N_PLUS_ONE},
        "same_question": {Verdict.REPEATED_QUERY},
        "lookup_shared_value": {Verdict.REPEATED_QUERY},  # known miss
        "create_batched": {Verdict.REPEATED_QUERY},
    }
