"""Desktop settings path for the Windows user profile."""

from pathlib import Path

from oslayer.core.paths import default_config_path


def settings_path() -> Path:
    return default_config_path(platform="win32")
