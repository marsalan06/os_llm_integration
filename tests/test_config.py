import json
from dataclasses import replace

import pytest

from oslayer.core.config import AppConfig, ConfigError, ConfigStore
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
