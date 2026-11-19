"""Application path contracts shared by platform adapters and the CLI."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path


class PathConfigurationError(RuntimeError):
    """Raised when the host does not provide a safe application-data path."""


def app_data_directory(
    *,
    platform: str | None = None,
    environment: Mapping[str, str] | None = None,
    home: Path | None = None,
) -> Path:
    """Return the OS-specific settings directory without creating it."""

    platform_name = platform or sys.platform
    values = environment if environment is not None else os.environ
    home_path = home or Path.home()

    if platform_name == "win32":
        local_app_data = values.get("LOCALAPPDATA", "").strip()
        if not local_app_data:
            raise PathConfigurationError(
                "Windows did not provide LOCALAPPDATA, so settings cannot be stored safely."
            )
        return Path(local_app_data) / "OSLayerAI"
    if platform_name == "darwin":
        return home_path / "Library" / "Application Support" / "OSLayerAI"
    return home_path / ".local" / "share" / "OSLayerAI"


def default_config_path(**kwargs: object) -> Path:
    return app_data_directory(**kwargs) / "settings.json"
