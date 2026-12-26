import json
from pathlib import Path

import pytest

from opit.ingestion import load_profile, size_from_name
from opit.model import ValidationError
from opit.serialization import dumps

FIXTURE = Path(__file__).parents[1] / "fixtures" / "odoo20_search_in_loop_10.json"
LIMIT = 10_000_000
SECRET = "secret@example.com"


def entry(**changes):
    base = {
        "query": "SELECT id FROM t WHERE a = %s",
        "full_query": f"SELECT id FROM t WHERE a = '{SECRET}'",
        "time": 0.001,
        "start": 1.0,
        "stack": [["/srv/addons/demo/m.py", 3, "f", None]],
        "exec_context": [],
    }
    return {**base, **changes}


def write(tmp_path, entries=None, **changes):
    document = {"name": "op", "duration": 0.5, "collectors": {"sql": entries or []}}
    path = tmp_path / "op_10_1.json"
    path.write_text(json.dumps({**document, **changes}), encoding="utf-8")
    return path


def test_real_odoo20_file():
    run = load_profile(FIXTURE, LIMIT, size=10)
    assert (run.operation, run.size, len(run.queries), run.skipped) == ("search_in_loop", 10, 10, 0)
    assert len({query.template for query in run.queries}) == 1
    assert len({query.values_hash for query in run.queries}) == 10
    assert all(query.duration is not None and query.stack for query in run.queries)


def test_values_are_hashed_and_not_kept(tmp_path, caplog):
    path = write(tmp_path, [entry(), entry(), entry(stack="bad")])
    run = load_profile(path, LIMIT)
    assert SECRET not in dumps(run)
    assert SECRET not in caplog.text
    assert run.queries[0].values_hash == run.queries[1].values_hash
    assert run.queries[0].stack[0].source == ""


def test_salt_controls_the_hash(tmp_path):
    path = write(tmp_path, [entry()])
    assert load_profile(path, LIMIT, salt=b"a") == load_profile(path, LIMIT, salt=b"a")
    assert load_profile(path, LIMIT) != load_profile(path, LIMIT)


@pytest.mark.parametrize(
    "bad",
    [
        "text",
        entry(query=""),
        entry(query=None),
        entry(stack={}),
        entry(stack=[["a", 1, "f"]]),
        entry(stack=[["a", "1", "f", ""]]),
    ],
)
def test_broken_query_is_counted_and_logged(tmp_path, caplog, bad):
    run = load_profile(write(tmp_path, [entry(), bad]), LIMIT)
    assert (len(run.queries), run.skipped) == (1, 1)
    assert "query 1 skipped" in caplog.text


@pytest.mark.parametrize("time", [None, -1, "1", True, float("inf")])
def test_unusable_time_is_unknown(tmp_path, caplog, time):
    run = load_profile(write(tmp_path, [entry(time=time)]), LIMIT)
    assert run.queries[0].duration is None
    assert "no usable time" in caplog.text


def test_missing_full_query_has_no_hash(tmp_path):
    item = entry()
    del item["full_query"]
    assert load_profile(write(tmp_path, [item]), LIMIT).queries[0].values_hash is None


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"[]", "expected a JSON object"),
        (b"{}", "missing 'name'"),
        (b'{"name": "a", "duration": 1, "collectors": {}}', "collectors.sql"),
        (b'{"name": "", "duration": 1, "collectors": {"sql": []}}', "operation"),
        (b'{"name": "a", "duration": -1, "collectors": {"sql": []}}', "duration"),
        (b"{broken", "not valid UTF-8 JSON"),
        (b"\xff", "not valid UTF-8 JSON"),
        (b"[" * 100_000, "nested too deeply"),
    ],
)
def test_bad_file(tmp_path, content, message):
    path = tmp_path / "bad.json"
    path.write_bytes(content)
    with pytest.raises(ValidationError, match=message):
        load_profile(path, LIMIT)


def test_size_limit_and_missing_file(tmp_path):
    with pytest.raises(ValidationError, match="larger than the limit"):
        load_profile(FIXTURE, max_bytes=100)
    with pytest.raises(ValidationError, match="cannot read"):
        load_profile(tmp_path / "none.json", LIMIT)


@pytest.mark.parametrize(
    ("name", "size"),
    [("a_b_100_3.json", 100), ("a.json", None), ("a_0_1.json", None)],
)
def test_size_from_name(name, size):
    assert size_from_name(Path(name)) == size
