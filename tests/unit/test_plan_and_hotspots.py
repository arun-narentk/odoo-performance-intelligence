import json
from pathlib import Path

import pytest

from opit.cli import main
from opit.config import Config
from opit.hotspots import hotspots
from opit.model import Frame, Query, Run, ValidationError, Verdict
from opit.plan import analyze_plan, load_plan

PLANS = Path(__file__).parents[1] / "fixtures" / "plans"
PROFILE = Path(__file__).parents[1] / "fixtures" / "odoo20_search_in_loop_10.json"
LIMIT = 10_000_000


@pytest.mark.parametrize(
    ("name", "rules"),
    [
        ("seq_scan", {"seq_scan"}),
        ("index_scan", set()),
        ("disk_sort", {"disk_sort"}),
        ("nested_loop", {"nested_loop", "seq_scan"}),  # b is scanned for id <= 2000
        ("bad_estimate", {"row_estimate", "seq_scan"}),
        ("no_analyze", set()),
    ],
)
def test_real_postgresql_plans(name, rules):
    report = load_plan(PLANS / f"{name}.json", LIMIT)
    assert {note.rule for note in report.notes} == rules
    assert report.analyzed is (name != "no_analyze")


def test_values_in_conditions_are_masked(tmp_path, capsys):
    assert main(["plan", str(PLANS / "seq_scan.json"), "--out", str(tmp_path)]) == 0
    text = capsys.readouterr().out + (tmp_path / "plan.json").read_text()
    assert "n42" not in text and "?" in text
    assert main(["plan", str(PLANS / "no_analyze.json")]) == 0
    out = capsys.readouterr().out
    assert "secret@example.com" not in out and "estimates only" in out


@pytest.mark.parametrize(
    "content",
    ["{", "[]", '{"Plan": 1}', '{"Plan": {}}', '{"Plan": {"Node Type": "x", "Plans": 1}}'],
)
def test_bad_plan(tmp_path, content):
    path = tmp_path / "p.json"
    path.write_text(content)
    with pytest.raises(ValidationError):
        load_plan(path, LIMIT)
    assert main(["plan", str(path)]) == 2


def test_plan_limits(tmp_path):
    with pytest.raises(ValidationError, match="larger"):
        load_plan(PLANS / "seq_scan.json", 10)
    with pytest.raises(ValidationError, match="cannot read"):
        load_plan(tmp_path / "none.json", LIMIT)
    node: dict = {"Node Type": "x"}
    for _ in range(300):
        node = {"Node Type": "x", "Plans": [node]}
    with pytest.raises(ValidationError, match="deeply"):
        analyze_plan({"Plan": node})


def make(times, operation="op"):
    stack = (Frame("/srv/addons/d/m.py", 3, "go", "self.search([])"),)
    queries = tuple(Query(i, f"SELECT c{i} FROM t", t, stack, "h") for i, t in enumerate(times))
    return Run(operation, 1.0, queries)


def test_slow_and_heavy_queries():
    found = hotspots([make([0.2, 0.001])])
    assert [f.verdict for f in found] == [Verdict.SLOW_QUERY, Verdict.HIGH_SQL_TIME]
    assert found[0].location.path == "d/m.py" and found[0].id != found[1].id
    assert hotspots([make([0.2, 0.001])], Config(include_source=False))[0].location.source == ""


def test_small_and_unknown_times_are_quiet():
    assert hotspots([make([0.002, 0.001])]) == []
    assert hotspots([make([None])]) == []
    assert hotspots([Run("op", 1, (Query(0, "SELECT 'x", 9.0),))]) == []


def test_repeat_runs_give_one_finding_from_the_worst():
    found = hotspots([make([0.02]), make([0.05])])
    assert len(found) == 1 and "50.0 ms" in found[0].description


@pytest.mark.parametrize("setting", ["slow_query_seconds", "min_hot_seconds"])
def test_bad_limits(setting):
    with pytest.raises(ValidationError, match=setting):
        Config(**{setting: 0})


def test_validate_command(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"name": "x"}))
    assert main(["validate", str(PROFILE)]) == 0
    assert "10 queries, 0 skipped" in capsys.readouterr().out
    assert main(["validate", str(PROFILE), str(bad)]) == 2
    assert "cannot analyse" in capsys.readouterr().out
