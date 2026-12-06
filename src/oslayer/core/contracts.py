"""Typed contracts shared by orchestration, inference, and future UI adapters."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ActionMode(StrEnum):
    """Supported Stage 1 prompt modes."""

    SUMMARIZE = "summarize"
    REWRITE = "rewrite"
    EXPLAIN = "explain"
    FIX_GRAMMAR = "fix-grammar"
    CUSTOM = "custom"


class AppState(StrEnum):
    """Observable request lifecycle states."""

    IDLE = "idle"
    THINKING = "thinking"
    RESULT = "result"
    ERROR = "error"


class ErrorCode(StrEnum):
    """Stable error categories that presentation adapters can render."""

    EMPTY_INPUT = "empty_input"
    INPUT_TOO_LONG = "input_too_long"
    CUSTOM_INSTRUCTION_REQUIRED = "custom_instruction_required"
    MODEL_REQUIRED = "model_required"
    BUSY = "busy"
    OLLAMA_UNAVAILABLE = "ollama_unavailable"
    MODEL_NOT_FOUND = "model_not_found"
    LOCAL_MODEL_REQUIRED = "local_model_required"
    TIMEOUT = "timeout"
    INVALID_RESPONSE = "invalid_response"
    BACKEND_ERROR = "backend_error"
    UNEXPECTED = "unexpected"


@dataclass(frozen=True, slots=True)
class TextRequest:
    """One ephemeral user request. ``source_text`` must never be logged."""

    source_text: str
    action: ActionMode
    model: str
    custom_instruction: str | None = None


@dataclass(frozen=True, slots=True)
class GenerationOptions:
    """Bounded generation controls sent to the local inference provider."""

    temperature: float = 0.3
    max_tokens: int = 512
    keep_alive: str = "5m"


@dataclass(frozen=True, slots=True)
class GenerationMetrics:
    """Non-content metrics returned by Ollama for diagnostics."""

    total_duration_ns: int | None = None
    load_duration_ns: int | None = None
    prompt_token_count: int | None = None
    output_token_count: int | None = None


@dataclass(frozen=True, slots=True)
class InferenceResponse:
    """Normalized successful response from an inference provider."""

    text: str
    model: str
    done_reason: str | None
    metrics: GenerationMetrics


@dataclass(frozen=True, slots=True)
class TextResult:
    """Human-readable orchestration result safe for a CLI or future UI."""

    state: AppState
    message: str
    response_text: str | None = None
    error_code: ErrorCode | None = None
    metrics: GenerationMetrics | None = None

    @property
    def is_success(self) -> bool:
        return self.state is AppState.RESULT and self.error_code is None
