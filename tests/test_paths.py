from pathlib import Path

import pytest

from oslayer.core.paths import PathConfigurationError, app_data_directory, default_config_path
from oslayer.platform.dev.paths import settings_path as dev_settings_path
from oslayer.platform.windows.paths import settings_path as windows_settings_path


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


def test_desktop_paths_match_existing_contract(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert windows_settings_path() == tmp_path / "OSLayerAI" / "settings.json"
    assert dev_settings_path() == default_config_path(platform="darwin")
