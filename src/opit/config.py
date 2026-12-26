"""Settings, with defaults from the MVP specification."""

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from opit.model import ValidationError

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


@dataclass(frozen=True, slots=True)
class Config:
    input_file: Path | None = None
    output_dir: Path = Path("opit-report")
    log_level: str = "WARNING"
    max_input_bytes: int = 200 * 1024 * 1024
    # False removes Python source lines from output. SQL values are never kept.
    include_source: bool = True
    # Analysis limits. Starting guesses, not yet tuned.
    min_growth: float = 0.5
    min_repeats: int = 5
    high_time_share: float = 0.3
    medium_time_share: float = 0.1
    # one call at least this long is reported as slow
    slow_query_seconds: float = 0.1
    # a query shape needs this much SQL time before its share is reported
    min_hot_seconds: float = 0.01

    def __post_init__(self) -> None:
        if self.log_level not in LOG_LEVELS:
            raise ValidationError(f"log_level: expected one of {', '.join(LOG_LEVELS)}")
        if type(self.max_input_bytes) is not int or self.max_input_bytes < 1:
            raise ValidationError("max_input_bytes: expected an integer, 1 or more")
        if type(self.include_source) is not bool:
            raise ValidationError("include_source: expected true or false")
        if type(self.min_repeats) is not int or self.min_repeats < 2:
            raise ValidationError("min_repeats: expected an integer, 2 or more")
        for name in ("min_growth", "high_time_share", "medium_time_share"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not 0 < value <= 1:
                raise ValidationError(f"{name}: expected a number above 0, up to 1")
        for name in ("slow_query_seconds", "min_hot_seconds"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not value > 0:
                raise ValidationError(f"{name}: expected a number above 0")
        if self.medium_time_share > self.high_time_share:
            raise ValidationError("medium_time_share: cannot be above high_time_share")


def load_config(path: Path) -> Config:
    """Read a TOML file. Unknown keys are errors, so typing mistakes are seen."""
    try:
        with path.open("rb") as handle:
            data: dict[str, Any] = tomllib.load(handle)
    except OSError as error:
        raise ValidationError(f"cannot read {path}: {error.strerror}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise ValidationError(f"{path}: not a valid TOML file") from None
    unknown = sorted(set(data) - {field.name for field in fields(Config)})
    if unknown:
        raise ValidationError(f"{path}: unknown setting(s) {', '.join(unknown)}")
    for name in ("input_file", "output_dir"):
        if name in data:
            if not isinstance(data[name], str) or not data[name]:
                raise ValidationError(f"{name}: expected a non-empty string")
            data[name] = Path(data[name])
    return Config(**data)
