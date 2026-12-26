import json
import shutil
from pathlib import Path

import pytest

from opit.cli import main
from opit.compare import compare, to_markdown
from opit.model import Frame, Query, Run

FIXTURE = Path(__file__).parents[1] / "fixtures" / "odoo20_search_in_loop_10.json"
PROOF = Path(__file__).parents[2] / "proof"
APP = (Frame("/srv/odoo/addons/demo/m.py", 7, "go"),)


def runs(counts, duration=0.01, times=3, operation="op", line=7, sql="SELECT a FROM t WHERE i=%s"):
    stack = (Frame("/srv/odoo/addons/demo/m.py", line, "go"),)
    return [
        Run(
            operation,
            duration,
            tuple(Query(i, sql, 0.001, stack, f"h{i}") for i in range(count)),
            size=size,
        )
        for size, count in counts.items()
        for _ in range(times)
    ]


LOOP = {10: 10, 100: 100}
BATCH = {10: 1, 100: 1}


def test_fix_is_an_improvement():
    result = compare(runs(LOOP), runs(BATCH, sql="SELECT a FROM t WHERE i IN %s"))
    assert (result["result"], result["comparability"]) == ("improvement", "comparable")
    assert len(result["findings"]["resolved"]) == 1 and result["findings"]["new"] == []
    assert result["regression_reasons"] == []
    assert [c["before"] for c in result["workloads"][0]["changed_queries"]] == [10, 0]


def test_a_new_loop_is_a_regression():
    result = compare(runs(BATCH), runs(LOOP))
    assert result["result"] == "regression"
    assert len(result["findings"]["new"]) == 1
    assert any("10 -> 100" not in r for r in result["regression_reasons"])


def test_moved_code_is_not_a_change():
    result = compare(runs(LOOP, line=7), runs(LOOP, line=40))
    assert result["result"] == "unchanged"
    assert result["findings"]["new"] == [] and len(result["findings"]["persistent"]) == 1


def test_allowed_margin_and_mixed():
    assert compare(runs({10: 2}), runs({10: 3}), allow=1)["result"] == "unchanged"
    before = runs({10: 2}) + runs({10: 4}, operation="other")
    after = runs({10: 3}) + runs({10: 2}, operation="other")
    assert compare(before, after)["result"] == "mixed"


@pytest.mark.parametrize(
    ("old", "new", "judgement"),
    [
        (runs(BATCH, 0.01), runs(BATCH, 0.10), "slower"),
        (runs(BATCH, 0.10), runs(BATCH, 0.01), "faster"),
        (runs(BATCH, 0.010), runs(BATCH, 0.012), "no_clear_change"),
        (runs(BATCH, 0.01, times=1), runs(BATCH, 0.10, times=1), "too_few_runs"),
    ],
)
def test_time_is_reported_but_never_a_regression(old, new, judgement):
    result = compare(old, new)
    assert result["workloads"][0]["time"]["judgement"] == judgement
    assert result["regression_reasons"] == []


def test_different_workloads_are_not_compared():
    result = compare(runs({10: 1}), runs({50: 1}))
    assert (result["comparability"], result["result"]) == ("not_comparable", "not_comparable")
    partial = compare(runs(BATCH), runs({10: 1}))
    assert partial["comparability"] == "partially_comparable"
    assert "Only in the before runs" in to_markdown(partial)
    unsized = [Run("op", 1.0, ())]
    assert compare(unsized, unsized)["comparability"] == "insufficient_metadata"


def test_markdown_keeps_profile_text_harmless():
    text = to_markdown(compare(runs({10: 1}, operation="<b>|x"), runs({10: 1}, operation="<b>|x")))
    assert "<b>" not in text and "&lt;b&gt;\\|x" in text


def make_folder(tmp_path, name, sizes):
    folder = tmp_path / name
    folder.mkdir()
    for size in sizes:
        shutil.copy(FIXTURE, folder / f"loop_{size}_1.json")
    return folder


def test_command_exit_codes(tmp_path, capsys):
    small = make_folder(tmp_path, "small", [10])
    both = make_folder(tmp_path, "both", [10, 100])
    more = make_folder(tmp_path, "more", [10])
    document = json.loads(FIXTURE.read_text())
    document["collectors"]["sql"] *= 2
    (more / "loop_10_1.json").write_text(json.dumps(document))
    out = ["--out", str(tmp_path / "out")]
    fail = "--fail-on-regression"

    assert main(["compare", str(small), str(small), *out, fail]) == 0
    assert main(["compare", str(small), str(more), *out]) == 0
    assert main(["compare", str(small), str(more), *out, fail]) == 1
    assert "regression" in capsys.readouterr().out
    assert main(["compare", str(small), str(more), *out, fail, "--allow", "10"]) == 0
    assert main(["compare", str(both), str(small), *out, fail]) == 2
    assert main(["compare", str(small), str(tmp_path / "none"), *out]) == 2
    assert main(["compare", str(small), str(small), *out, "--allow", "-1"]) == 2
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["compare.json", "compare.md"]


@pytest.mark.skipif(not (PROOF / "bench_after").is_dir(), reason="local samples not in git")
def test_real_fix_of_two_addons(tmp_path):
    before, after = str(PROOF / "bench_samples"), str(PROOF / "bench_after")
    fail = ["--fail-on-regression", "--out", str(tmp_path)]
    assert main(["compare", before, after, *fail]) == 0
    assert json.loads((tmp_path / "compare.json").read_text())["result"] == "improvement"
    assert main(["compare", after, before, *fail]) == 1
