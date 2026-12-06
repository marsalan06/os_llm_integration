"""Desktop settings path for the macOS development profile."""

from pathlib import Path

from oslayer.core.paths import default_config_path


def settings_path() -> Path:
    return default_config_path(platform="darwin")
