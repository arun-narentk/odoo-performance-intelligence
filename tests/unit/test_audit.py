"""One test for each defect found in the audit."""

import json
from pathlib import Path

import pytest

from opit.cli import main
from opit.compare import compare, to_markdown
from opit.detect import detect
from opit.ingestion import load_profile, size_from_name
from opit.model import Frame, Query, Run
from opit.normalize import NormalizationError, normalize

APP = (Frame("/srv/addons/d/m.py", 7, "go"),)


def run(count, size, operation="op", skipped=0, sql="SELECT a FROM t WHERE i=%s"):
    queries = tuple(Query(i, sql, 0.001, APP, f"h{i}") for i in range(count))
    return Run(operation, 0.1, queries, size=size, skipped=skipped)


def profile(folder, count, name="op"):
    entry = {"query": "SELECT 1", "full_query": "SELECT 1", "time": 0.001, "stack": []}
    folder.mkdir(exist_ok=True)
    path = folder / "op_10_1.json"
    document = {"name": name, "duration": 1, "collectors": {"sql": [entry] * count}}
    path.write_text(json.dumps(document))
    return path


def test_empty_run_after_does_not_pass(tmp_path):
    before, after = profile(tmp_path / "a", 10), profile(tmp_path / "b", 0)
    out = ["--out", str(tmp_path / "o")]
    assert main(["compare", str(before), str(after), "--fail-on-regression", *out]) == 2
    assert "Incomplete runs" in (tmp_path / "o" / "compare.md").read_text()


@pytest.mark.parametrize(
    "after",
    [run(5, 10, skipped=50), run(5, 10, sql="SELECT 'open"), run(0, 10)],
)
def test_half_recorded_run_is_not_an_improvement(after):
    result = compare([run(10, 10)], [after])
    assert result["result"] == "incomplete" and result["incomplete"]
    assert "Incomplete runs" in to_markdown(result)


def test_loop_in_a_new_workload_is_a_regression():
    result = compare([run(1, 10)], [run(1, 10), run(50, 10, operation="added")])
    assert result["result"] == "regression"
    assert "added" in result["regression_reasons"][0]


@pytest.mark.parametrize(
    ("name", "public"),
    [
        ("test_x (/Users/someone/secret/addons/d/t.py:12)", "test_x (d/t.py:12)"),
        ("go (C:\\Users\\someone\\t.py:3)", "go (t.py:3)"),
        ("/web/x?token=SECRET&id=5", "/web/x"),
    ],
)
def test_names_lose_local_paths_and_url_parameters(tmp_path, name, public):
    assert load_profile(profile(tmp_path, 1, name), 10_000).operation == public


def test_runs_without_size_are_still_judged():
    found = detect([run(10, 10), run(100, 100), run(50, None, sql="SELECT b FROM u WHERE i=%s")])
    assert any("from u" in finding.fingerprint for finding in found)
    assert len({finding.id for finding in found}) == len(found)


def test_bytes_that_are_not_utf8_are_not_merged():
    with pytest.raises(NormalizationError):
        normalize("b'SELECT a FROM t \\xff'")


def test_long_literals_are_read():
    text = "x" * 2_000_000
    assert normalize(f"SELECT '{text}', E'{text}\\'', \"{text}\"").sql.startswith("select ?, ?,")


def test_huge_number_in_file_name():
    assert size_from_name(Path("op_" + "9" * 5000 + "_1.json")) is None
