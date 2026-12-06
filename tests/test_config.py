import json
from dataclasses import replace
from pathlib import Path

import pytest

from oslayer.core.config import (
    AppConfig,
    ConfigAccessError,
    ConfigError,
    ConfigStore,
    InvalidConfigData,
)
from oslayer.core.contracts import ActionMode, GenerationOptions


def test_missing_config_returns_valid_defaults(tmp_path) -> None:
    config = ConfigStore(tmp_path / "settings.json").load()

    assert config.default_action is ActionMode.SUMMARIZE
    assert config.ollama_base_url == "http://127.0.0.1:11434"
    assert not (tmp_path / "settings.json").exists()


def test_save_and_load_round_trip(tmp_path) -> None:
    path = tmp_path / "nested" / "settings.json"
    expected = AppConfig(
        default_model="small-local-model",
        default_action=ActionMode.EXPLAIN,
        generation=GenerationOptions(temperature=0.2, max_tokens=256, keep_alive="2m"),
    )

    store = ConfigStore(path)
    store.save(expected)

    assert store.load() == expected
    assert json.loads(path.read_text())["default_action"] == "explain"


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("not-json", "invalid JSON"),
        ("[]", "JSON object"),
        ('{"unknown": true}', "unsupported field"),
        ('{"generation": []}', "generation setting"),
        ('{"default_action": "unknown"}', "unsupported field or value"),
    ],
)
def test_invalid_config_has_human_readable_error(tmp_path, payload, message) -> None:
    path = tmp_path / "settings.json"
    path.write_text(payload)

    with pytest.raises(ConfigError, match=message):
        ConfigStore(path).load()


@pytest.mark.parametrize("invalid", [b"", b"{broken", b'{"idle_unload_seconds":-1}', b"\xff"])
def test_desktop_recovers_in_memory_and_explicit_save_preserves_original(tmp_path, invalid):
    path = tmp_path / "settings.json"
    path.write_bytes(invalid)
    store = ConfigStore(path)
    with pytest.raises(InvalidConfigData):
        store.load()
    defaults, original = store.load_desktop()
    assert defaults == AppConfig()
    assert original == invalid
    assert path.read_bytes() == invalid
    assert list(tmp_path.iterdir()) == [path]

    expected = replace(defaults, default_model="local")
    backup = store.save_recovered(expected, original)
    assert backup != path and backup.read_bytes() == invalid
    assert store.load() == expected


def test_desktop_missing_and_unreadable_config_are_distinct(tmp_path):
    path = tmp_path / "settings.json"
    store = ConfigStore(path)
    assert store.load_desktop() == (AppConfig(), None)
    path.mkdir()
    with pytest.raises(ConfigAccessError, match="could not be read"):
        store.load_desktop()


@pytest.mark.parametrize("failure_at", ["backup", "replace"])
def test_failed_backup_or_save_never_overwrites_original(tmp_path, monkeypatch, failure_at):
    from oslayer.core import config as config_module

    path = tmp_path / "settings.json"
    path.write_bytes(b"bad")
    store = ConfigStore(path)
    defaults, original = store.load_desktop()

    def fail(*args, **kwargs):
        raise PermissionError

    if failure_at == "backup":
        monkeypatch.setattr(config_module.tempfile, "NamedTemporaryFile", fail)
    else:
        monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(ConfigAccessError):
        store.save_recovered(defaults, original)
    assert path.read_bytes() == b"bad"
    assert not list(tmp_path.glob("*.tmp"))


def test_recovery_never_replaces_a_file_changed_after_startup(tmp_path):
    path = tmp_path / "settings.json"
    path.write_bytes(b"bad")
    store = ConfigStore(path)
    defaults, original = store.load_desktop()
    path.write_bytes(b'{"default_model":"elsewhere"}')
    with pytest.raises(ConfigAccessError, match="changed on disk"):
        store.save_recovered(defaults, original)
    assert store.load().default_model == "elsewhere"


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1:11434",
        "http://example.com:11434",
        "http://user:secret@127.0.0.1:11434",
        "http://127.0.0.1:11434?token=secret",
        "http://127.0.0.1:11434/api",
    ],
)
def test_config_rejects_nonlocal_or_credentialed_ollama_url(url) -> None:
    with pytest.raises(ConfigError, match=r"local HTTP address|cannot contain"):
        replace(AppConfig(), ollama_base_url=url).validate()


@pytest.mark.parametrize(
    "config",
    [
        replace(AppConfig(), hotkey=""),
        replace(AppConfig(), idle_unload_seconds=-1),
        replace(AppConfig(), request_timeout_seconds=0),
        replace(AppConfig(), max_input_chars=0),
        replace(AppConfig(), generation=GenerationOptions(temperature=3)),
        replace(AppConfig(), generation=GenerationOptions(max_tokens=0)),
        replace(AppConfig(), generation=GenerationOptions(keep_alive="")),
        replace(AppConfig(), auto_load_model="false"),
        replace(AppConfig(), idle_unload_seconds=True),
        replace(AppConfig(), request_timeout_seconds="120"),
        replace(AppConfig(), max_input_chars="12000"),
        replace(AppConfig(), generation=GenerationOptions(temperature="0.3")),
        replace(AppConfig(), generation=GenerationOptions(max_tokens=True)),
    ],
)
def test_config_validation_rejects_invalid_bounds(config) -> None:
    with pytest.raises(ConfigError):
        config.validate()
