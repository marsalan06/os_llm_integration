from pathlib import Path

import pytest

from oslayer.core.paths import PathConfigurationError, app_data_directory, default_config_path


def test_windows_path_uses_local_app_data() -> None:
    result = app_data_directory(
        platform="win32",
        environment={"LOCALAPPDATA": r"C:\Users\Person\AppData\Local"},
    )

    assert result == Path(r"C:\Users\Person\AppData\Local") / "OSLayerAI"


def test_windows_path_requires_local_app_data() -> None:
    with pytest.raises(PathConfigurationError, match="LOCALAPPDATA"):
        app_data_directory(platform="win32", environment={})


def test_macos_and_generic_paths_are_isolated() -> None:
    home = Path("/Users/example")

    assert app_data_directory(platform="darwin", home=home) == (
        home / "Library" / "Application Support" / "OSLayerAI"
    )
    assert default_config_path(platform="linux", home=home) == (
        home / ".local" / "share" / "OSLayerAI" / "settings.json"
    )
