"""Provider protocol and typed inference failures."""

from __future__ import annotations

from typing import Protocol

from oslayer.core.contracts import GenerationOptions, InferenceResponse


class InferenceError(RuntimeError):
    """Base class for expected local inference failures."""


class OllamaUnavailableError(InferenceError):
    """The local Ollama service could not be reached."""


class ModelNotFoundError(InferenceError):
    """The selected model is not installed in Ollama."""


class LocalModelRequiredError(InferenceError):
    """The model is cloud-backed or cannot be confirmed to run on this machine."""


class InferenceTimeoutError(InferenceError):
    """The local request exceeded its configured timeout."""


class InvalidInferenceResponseError(InferenceError):
    """Ollama returned a response that violates the expected contract."""


class InferenceBackendError(InferenceError):
    """Ollama responded but could not complete the requested operation."""


class InferenceProvider(Protocol):
    """Replaceable provider boundary used by the orchestrator."""

    async def generate(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        options: GenerationOptions,
    ) -> InferenceResponse: ...
