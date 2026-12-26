import logging
from pathlib import Path

import pytest

from opit.config import Config, load_config
from opit.logs import configure_logging, logger
from opit.model import ValidationError


def test_defaults():
    config = Config()
    assert config.input_file is None
    assert config.output_dir == Path("opit-report")
    assert (config.log_level, config.min_growth, config.min_repeats) == ("WARNING", 0.5, 5)
    assert config.max_input_bytes == 209_715_200
    assert config.include_source is True


def test_load_config(tmp_path):
    path = tmp_path / "opit.toml"
    path.write_text('input_file = "run.json"\nlog_level = "DEBUG"\n', encoding="utf-8")
    config = load_config(path)
    assert (config.input_file, config.log_level) == (Path("run.json"), "DEBUG")


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('log_level = "LOUD"', "log_level"),
        ("max_input_bytes = 0", "max_input_bytes"),
        ("include_source = 1", "include_source"),
        ("min_repeats = 1", "min_repeats"),
        ("min_growth = 2", "min_growth"),
        ("medium_time_share = 0.9", "medium_time_share"),
        ("output_dir = 3", "output_dir"),
        ("min_grow = 0.5", "unknown setting"),
        ("= broken", "not a valid TOML"),
    ],
)
def test_bad_config(tmp_path, content, message):
    path = tmp_path / "opit.toml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValidationError, match=message):
        load_config(path)


def test_missing_config_file(tmp_path):
    with pytest.raises(ValidationError, match="cannot read"):
        load_config(tmp_path / "none.toml")


def test_logging_level_and_single_handler(capsys):
    configure_logging("ERROR")
    configure_logging("INFO")
    logger.debug("hidden")
    logger.info("shown")
    error = capsys.readouterr().err
    assert error.count("shown") == 1
    assert "hidden" not in error
    for handler in list(logger.handlers):
        if not isinstance(handler, logging.NullHandler):
            logger.removeHandler(handler)
    logger.setLevel(logging.NOTSET)
