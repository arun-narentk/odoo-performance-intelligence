import json
import shutil
from pathlib import Path

import pytest

from opit.cli import main

FIXTURE = Path(__file__).parents[1] / "fixtures" / "odoo20_search_in_loop_10.json"


@pytest.fixture
def profiles(tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    shutil.copy(FIXTURE, folder / "loop_10_1.json")
    return folder


def analyze(tmp_path, *extra):
    out = tmp_path / "out"
    code = main(["analyze", *extra, "--out", str(out)])
    return code, out


def test_analyze_a_real_profile(tmp_path, profiles, capsys):
    code, out = analyze(tmp_path, str(profiles))
    assert code == 0
    report = json.loads((out / "report.json").read_text())
    assert [f["verdict"] for f in report["findings"] if "n_plus" in f["verdict"]] == [
        "possible_n_plus_one"
    ]
    page = (out / "report.html").read_text()
    assert "possible_n_plus_one" in page and "<script" not in page
    assert "value 0" not in page + json.dumps(report)  # values from the fixture
    assert "1 run(s), 10 queries, 1 finding(s)" in capsys.readouterr().out
    assert sorted(path.name for path in out.iterdir()) == ["report.html", "report.json"]


def test_output_is_the_same_each_time(tmp_path, profiles):
    analyze(tmp_path, str(profiles))
    first = (tmp_path / "out" / "report.html").read_text()
    analyze(tmp_path, str(profiles))
    assert (tmp_path / "out" / "report.html").read_text() == first


def test_text_from_the_profile_cannot_become_html(tmp_path):
    document = json.loads(FIXTURE.read_text())
    document["name"] = "<script>alert(1)</script>"
    path = tmp_path / "x_10_1.json"
    path.write_text(json.dumps(document))
    _, out = analyze(tmp_path, str(path))
    page = (out / "report.html").read_text()
    assert "<script" not in page and "&lt;script&gt;" in page


def test_sizes_and_settings(tmp_path, capsys):
    settings = tmp_path / "opit.toml"
    settings.write_text("min_repeats = 50\n")
    code, out = analyze(tmp_path, str(FIXTURE), "--sizes", "10", "--config", str(settings))
    assert code == 0
    assert "No finding." in (out / "report.html").read_text()
    code, _ = analyze(tmp_path, str(FIXTURE), "--no-source", "--log-level", "ERROR")
    assert code == 0
    assert "growth cannot be checked" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["none.json"], "cannot read"),
        ([str(FIXTURE), "--sizes", "a"], "whole numbers"),
        ([str(FIXTURE), "--sizes", "1,2"], "2 numbers for 1 files"),
        ([str(FIXTURE), "--sizes", "0"], "size"),
    ],
)
def test_bad_input_exits_2_without_a_trace(tmp_path, capsys, arguments, message):
    code, out = analyze(tmp_path, *arguments)
    error = capsys.readouterr().err
    assert code == 2 and message in error and "Traceback" not in error
    assert not out.exists()


def test_empty_folder_and_debug(tmp_path):
    assert analyze(tmp_path, str(tmp_path))[0] == 2
    with pytest.raises(ValueError):
        main(["analyze", str(tmp_path), "--debug"])


@pytest.mark.parametrize("arguments", [["--help"], ["--version"], ["analyze", "--help"]])
def test_help_and_version(arguments, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(arguments)
    assert stopped.value.code == 0
    assert "opit" in capsys.readouterr().out
