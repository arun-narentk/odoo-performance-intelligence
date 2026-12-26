import json

import pytest

from opit.model import Run, ValidationError
from opit.serialization import dumps, load_file, loads


def edit(item, change):
    document = json.loads(dumps(item))
    change(document)
    return json.dumps(document)


def test_round_trip_keeps_nested_data(run, finding):
    assert loads(dumps(run)) == run
    assert loads(dumps(finding)) == finding


def test_output_is_stable(finding):
    assert dumps(finding) == dumps(loads(dumps(finding)))


def test_optional_fields_may_be_left_out():
    text = json.dumps(
        {
            "schema_version": 1,
            "kind": "run",
            "data": {"operation": "op", "duration": 1, "queries": []},
        }
    )
    assert loads(text) == Run("op", 1, ())


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(schema_version=2), "schema_version"),
        (lambda d: d.update(kind="other"), "kind"),
        (lambda d: d.pop("data"), "schema_version, kind and data"),
        (lambda d: d.update(data=[]), "expected an object"),
        (lambda d: d["data"].pop("operation"), "missing operation"),
        (lambda d: d["data"].update(extra=1), "unknown field"),
        (lambda d: d["data"].update(queries={}), "expected a list"),
        (lambda d: d["data"]["queries"][0].pop("template"), r"queries\[0\]: missing template"),
        (lambda d: d["data"]["queries"][0]["stack"][0].update(line="1"), r"stack\[0\]\.line"),
    ],
)
def test_invalid_run_names_the_place(run, change, message):
    with pytest.raises(ValidationError, match=message):
        loads(edit(run, change))


def test_unknown_choice_is_rejected(finding):
    text = edit(finding, lambda d: d["data"].update(severity="urgent"))
    with pytest.raises(ValidationError, match="severity"):
        loads(text)


@pytest.mark.parametrize("text", ["", "{", "[1]", "[" * 100_000])
def test_broken_json_is_a_validation_error(text):
    with pytest.raises(ValidationError):
        loads(text)


def test_nan_in_input_is_rejected(run):
    text = dumps(run).replace('"duration": 0.01', '"duration": NaN')
    with pytest.raises(ValidationError, match="duration"):
        loads(text)


def test_load_file(tmp_path, run):
    path = tmp_path / "run.json"
    path.write_text(dumps(run), encoding="utf-8")
    assert load_file(path, max_bytes=10_000) == run
    with pytest.raises(ValidationError, match="larger than the limit"):
        load_file(path, max_bytes=10)
    with pytest.raises(ValidationError, match="cannot read"):
        load_file(tmp_path / "none.json", max_bytes=10)
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ValidationError, match="UTF-8"):
        load_file(path, max_bytes=10)
