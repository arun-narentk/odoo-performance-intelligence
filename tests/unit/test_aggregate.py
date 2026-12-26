import json
from pathlib import Path

import pytest

from opit.aggregate import aggregate
from opit.callsite import application_frame, short_path
from opit.ingestion import load_profile, size_from_name
from opit.model import Frame, Query, Run
from opit.summary import summarize, to_json

FIXTURE = Path(__file__).parents[1] / "fixtures" / "odoo20_search_in_loop_10.json"
SAMPLES = Path(__file__).parents[2] / "proof" / "samples"


def make_run(*queries):
    return Run("op", 1.0, tuple(queries))


def test_counts_times_and_share():
    frame = Frame("/srv/odoo/addons/demo/models/m.py", 4, "go")
    first = make_run(
        Query(0, "SELECT 1", 0.001, (frame,), "a"),
        Query(1, "SELECT 2", 0.003, (frame,), "b"),
        Query(2, "DELETE FROM t", 0.004),
    )
    second = make_run(Query(0, "SELECT 3", None, (), "a"))
    family, other = aggregate([first, second]).families
    assert (family.count, family.counts_by_run, family.distinct_values) == (3, {0: 2, 1: 1}, 2)
    assert (family.timed_count, family.total_time, family.average_time) == (2, 0.004, 0.002)
    assert (family.min_time, family.max_time, family.time_share) == (0.001, 0.003, 0.5)
    assert family.examples == ()  # values were written in the SQL
    assert [(s.path, s.line, s.count) for s in family.sources] == [("demo/models/m.py", 4, 2)]
    assert other.examples == ("DELETE FROM t",)


def test_no_timing_is_not_invented():
    family = aggregate([make_run(Query(0, "SELECT a"))]).families[0]
    assert (family.total_time, family.average_time, family.time_share) == (None, None, None)


def test_unreadable_queries_are_counted(caplog):
    result = aggregate([make_run(Query(0, "SELECT 'x"), Query(1, "SELECT 'x"))])
    assert (result.unreadable, result.families) == (2, ())
    assert "SELECT" not in caplog.text


def test_call_site_skips_framework_and_generated_code():
    app = Frame("/srv/odoo/addons/demo/m.py", 1, "go")
    stack = (
        app,
        Frame("/srv/odoo/odoo/orm/models.py", 2, "search"),
        Frame("/usr/lib/python3.12/functools.py", 3, "__get__"),
        Frame("<string>", 1, "<lambda>"),
    )
    assert application_frame(stack) == app
    assert application_frame(stack[1:]) is None
    assert short_path("/x/y/script.py") == "script.py"
    assert short_path("<string>") == "<string>"


def test_summary_of_a_real_profile():
    run = load_profile(FIXTURE, 10_000_000, size=10, salt=b"test")
    summary = summarize([run, run])
    family = summary["families"][0]
    assert family["count"] == 20
    assert summary["repeated_within_a_run"] == [
        {"fingerprint": family["fingerprint"], "most_in_one_run": 10, "distinct_values": 10}
    ]
    assert summary["in_more_than_one_run"] == [family["fingerprint"]]
    assert summary["highest_total_time"] == summary["highest_average_time"]
    assert to_json(summary) == to_json(summarize([run, run]))
    assert json.loads(to_json(summary))["unreadable_queries"] == 0


@pytest.mark.skipif(not SAMPLES.is_dir(), reason="local profiler samples are not in git")
def test_all_local_samples():
    runs = {
        path.stem: load_profile(path, 10_000_000, size=size_from_name(path))
        for path in sorted(SAMPLES.glob("*.json"))
    }
    assert len(runs) == 40
    result = aggregate(list(runs.values()))
    assert result.unreadable == 0
    assert sum(run.skipped for run in runs.values()) == 0
    assert sum(f.count for f in result.families) == sum(len(r.queries) for r in runs.values())
    # the same operation must give the same ids at 10 and 100 records
    for name in ("batch_create", "batch_read", "browse_one_by_one", "search_in_loop"):
        ids = [
            {f.fingerprint for f in aggregate([runs[f"{name}_{size}_1"]]).families}
            for size in (10, 100)
        ]
        assert ids[0] == ids[1], name
