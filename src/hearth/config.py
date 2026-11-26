"""Settings from the environment, and where everything lives in the data folder.

The settings come from .env, which uv loads (`uv run --env-file .env ...`), so they
arrive here as ordinary environment variables.
"""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DATA_DIR = "data"
DEFAULT_DAILY_ALLOWANCE_USD = 3.00

# src/hearth/config.py -> the project folder, two levels above the package.
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    """A setting is missing or has a value hearth cannot use."""


@dataclass(frozen=True, slots=True)
class DataPaths:
    """Every place in the data folder, so no other module builds these paths."""

    root: Path

    @property
    def database(self) -> Path:
        return self.root / "hearth.sqlite3"

    @property
    def identity(self) -> Path:
        return self.root / "identity"

    @property
    def diary(self) -> Path:
        return self.root / "diary"

    @property
    def works(self) -> Path:
        return self.root / "works"

    @property
    def drawings(self) -> Path:
        return self.works / "drawings"

    @property
    def tunes(self) -> Path:
        return self.works / "tunes"

    @property
    def writing(self) -> Path:
        return self.works / "writing"

    @property
    def instruments(self) -> Path:
        return self.works / "instruments"

    @property
    def uploads(self) -> Path:
        return self.root / "uploads"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    def folders(self) -> tuple[Path, ...]:
        return (
            self.identity,
            self.diary,
            self.drawings,
            self.tunes,
            self.writing,
            self.instruments,
            self.uploads,
            self.backups,
            self.logs,
        )

    def create(self) -> None:
        """Create the folder tree. Year subfolders are made later, when needed."""
        for folder in self.folders():
            folder.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True, slots=True)
class Config:
    paths: DataPaths
    daily_allowance_usd: float


def load_config(environ: Mapping[str, str] = os.environ) -> Config:
    """Read hearth's settings. Empty or missing settings use their defaults."""
    data_dir = _resolve_data_dir(environ.get("HEARTH_DATA_DIR") or DEFAULT_DATA_DIR)
    allowance = _parse_allowance(environ.get("HEARTH_DAILY_ALLOWANCE_USD"))
    return Config(paths=DataPaths(data_dir), daily_allowance_usd=allowance)


def _resolve_data_dir(value: str) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    if not (PROJECT_ROOT / "pyproject.toml").is_file():
        raise ConfigError(
            f"HEARTH_DATA_DIR is a relative path ({value!r}), but hearth is not running "
            "from its project folder. Set HEARTH_DATA_DIR to an absolute path."
        )
    return PROJECT_ROOT / path


def _parse_allowance(value: str | None) -> float:
    if not value:
        return DEFAULT_DAILY_ALLOWANCE_USD
    try:
        allowance = float(value)
    except ValueError:
        raise ConfigError(
            f"HEARTH_DAILY_ALLOWANCE_USD must be a number of US dollars, not {value!r}."
        ) from None
    if not math.isfinite(allowance) or allowance < 0:
        raise ConfigError(
            f"HEARTH_DAILY_ALLOWANCE_USD must be zero or more, not {value!r}."
        )
    return allowance
