"""Core package for the Community Plastic Waste Collection, Reduction & Impact Monitoring System."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.toml"


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """Load application configuration from ``config.toml``."""
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    with path.open("rb") as fh:
        return tomllib.load(fh)
