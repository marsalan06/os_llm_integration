"""Validated JSON configuration with safe defaults and atomic persistence."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from oslayer.core.contracts import ActionMode, GenerationOptions


class ConfigError(ValueError):
    """Raised when settings cannot be read, validated, or saved safely."""


@dataclass(frozen=True, slots=True)
class AppConfig:
    """Stage 1 settings independent of any UI implementation."""

    hotkey: str = "ctrl+alt+space"
    default_model: str = ""
    default_action: ActionMode = ActionMode.SUMMARIZE
    auto_load_model: bool = False
    idle_unload_seconds: int = 300
    ollama_base_url: str = "http://127.0.0.1:11434"
    request_timeout_seconds: float = 120.0
    max_input_chars: int = 12_000
    generation: GenerationOptions = field(default_factory=GenerationOptions)

    def validate(self) -> None:
        if not isinstance(self.hotkey, str) or not self.hotkey.strip():
            raise ConfigError("The hotkey cannot be empty.")
        if not isinstance(self.default_model, str):
            raise ConfigError("The default model must be text.")
        if not isinstance(self.default_action, ActionMode):
            raise ConfigError("The default action is not supported.")
        if not isinstance(self.auto_load_model, bool):
            raise ConfigError("The auto-load setting must be true or false.")
        if (
            not isinstance(self.idle_unload_seconds, int)
            or isinstance(self.idle_unload_seconds, bool)
            or self.idle_unload_seconds < 0
        ):
            raise ConfigError("The idle unload time cannot be negative.")
        if (
            not isinstance(self.request_timeout_seconds, int | float)
            or isinstance(self.request_timeout_seconds, bool)
            or self.request_timeout_seconds <= 0
        ):
            raise ConfigError("The request timeout must be greater than zero.")
        if (
            not isinstance(self.max_input_chars, int)
            or isinstance(self.max_input_chars, bool)
            or self.max_input_chars < 1
        ):
            raise ConfigError("The maximum input length must be at least one character.")
        if not isinstance(self.generation, GenerationOptions):
            raise ConfigError("The generation settings are invalid.")
        if (
            not isinstance(self.generation.temperature, int | float)
            or isinstance(self.generation.temperature, bool)
            or not 0 <= self.generation.temperature <= 2
        ):
            raise ConfigError("The temperature must be between 0 and 2.")
        if (
            not isinstance(self.generation.max_tokens, int)
            or isinstance(self.generation.max_tokens, bool)
            or self.generation.max_tokens < 1
        ):
            raise ConfigError("The output token limit must be at least one.")
        if (
            not isinstance(self.generation.keep_alive, str)
            or not self.generation.keep_alive.strip()
        ):
            raise ConfigError("The model keep-alive value cannot be empty.")
        if not isinstance(self.ollama_base_url, str):
            raise ConfigError("The Ollama address must be text.")
        _validate_loopback_url(self.ollama_base_url)


def _validate_loopback_url(value: str) -> None:
    parsed = urlparse(value)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ConfigError("Ollama must use a local HTTP address such as http://127.0.0.1:11434.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ConfigError("The Ollama address cannot contain credentials, a query, or a fragment.")
    if parsed.path not in {"", "/"}:
        raise ConfigError("The Ollama address cannot contain an API path.")


class ConfigStore:
    """Load and atomically save one JSON settings file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> AppConfig:
        if not self.path.exists():
            config = AppConfig()
            config.validate()
            return config

        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigError(f"Settings could not be read from {self.path}.") from exc
        except json.JSONDecodeError as exc:
            raise ConfigError(
                "Settings contain invalid JSON. Fix the file or remove it to use defaults."
            ) from exc

        if not isinstance(raw, dict):
            raise ConfigError("Settings must be a JSON object.")

        try:
            generation_raw = raw.pop("generation", {})
            if not isinstance(generation_raw, dict):
                raise ConfigError("The generation setting must be a JSON object.")
            action_raw = raw.pop("default_action", ActionMode.SUMMARIZE.value)
            config = AppConfig(
                default_action=ActionMode(action_raw),
                generation=GenerationOptions(**generation_raw),
                **raw,
            )
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"Settings contain an unsupported field or value: {exc}") from exc

        config.validate()
        return config

    def save(self, config: AppConfig) -> None:
        config.validate()
        payload = asdict(config)
        payload["default_action"] = config.default_action.value
        self.path.parent.mkdir(parents=True, exist_ok=True)

        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                delete=False,
            ) as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
                temporary_path = Path(handle.name)
            temporary_path.replace(self.path)
        except OSError as exc:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
            raise ConfigError(f"Settings could not be saved to {self.path}.") from exc
