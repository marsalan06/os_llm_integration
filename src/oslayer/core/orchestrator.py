"""Single-request, non-blocking orchestration for Stage 1 text assistance."""

from __future__ import annotations

import asyncio
import logging

from oslayer.core.contracts import (
    AppState,
    ErrorCode,
    GenerationOptions,
    TextRequest,
    TextResult,
)
from oslayer.core.prompts import PromptError, build_prompt
from oslayer.inference.base import (
    InferenceBackendError,
    InferenceProvider,
    InferenceTimeoutError,
    InvalidInferenceResponseError,
    LocalModelRequiredError,
    ModelNotFoundError,
    OllamaUnavailableError,
)
from oslayer.utils.logging import log_event


class Orchestrator:
    """Validate one ephemeral request and route it to local inference."""

    def __init__(
        self,
        provider: InferenceProvider,
        *,
        options: GenerationOptions,
        max_input_chars: int,
    ) -> None:
        if max_input_chars < 1:
            raise ValueError("The maximum input length must be at least one character.")
        self._provider = provider
        self._options = options
        self._max_input_chars = max_input_chars
        self._request_lock = asyncio.Lock()
        self._logger = logging.getLogger(__name__)

    async def process(self, request: TextRequest) -> TextResult:
        if self._request_lock.locked():
            return _error(ErrorCode.BUSY, "OS-Layer AI is already processing another request.")

        async with self._request_lock:
            validation_error = self._validate(request)
            if validation_error is not None:
                return validation_error

            try:
                prompt = build_prompt(
                    request.action,
                    request.source_text,
                    request.custom_instruction,
                )
                log_event(
                    self._logger,
                    logging.INFO,
                    "request_started",
                    action=request.action.value,
                    model=request.model,
                    input_chars=len(request.source_text),
                )
                response = await self._provider.generate(
                    model=request.model.strip(),
                    system=prompt.system,
                    prompt=prompt.user,
                    options=self._options,
                )
            except PromptError as exc:
                code = (
                    ErrorCode.CUSTOM_INSTRUCTION_REQUIRED
                    if request.action.value == "custom"
                    else ErrorCode.EMPTY_INPUT
                )
                return _error(code, str(exc))
            except OllamaUnavailableError as exc:
                return _error(ErrorCode.OLLAMA_UNAVAILABLE, str(exc))
            except ModelNotFoundError as exc:
                return _error(ErrorCode.MODEL_NOT_FOUND, str(exc))
            except LocalModelRequiredError as exc:
                return _error(ErrorCode.LOCAL_MODEL_REQUIRED, str(exc))
            except InferenceTimeoutError as exc:
                return _error(ErrorCode.TIMEOUT, str(exc))
            except InvalidInferenceResponseError as exc:
                return _error(ErrorCode.INVALID_RESPONSE, str(exc))
            except InferenceBackendError as exc:
                return _error(ErrorCode.BACKEND_ERROR, str(exc))
            except Exception as exc:
                # Exception messages can contain provider/user content, so log only its type.
                log_event(
                    self._logger,
                    logging.ERROR,
                    "request_failed_unexpectedly",
                    action=request.action.value,
                    model=request.model,
                    error_type=type(exc).__name__,
                )
                return _error(
                    ErrorCode.UNEXPECTED,
                    "Something unexpected went wrong. Please try again.",
                )

            log_event(
                self._logger,
                logging.INFO,
                "request_completed",
                action=request.action.value,
                model=response.model,
                output_chars=len(response.text),
                total_duration_ns=response.metrics.total_duration_ns,
            )
            return TextResult(
                state=AppState.RESULT,
                message="Your local AI response is ready.",
                response_text=response.text,
                metrics=response.metrics,
            )

    def _validate(self, request: TextRequest) -> TextResult | None:
        stripped = request.source_text.strip()
        if not stripped:
            return _error(
                ErrorCode.EMPTY_INPUT,
                "Copy some text before asking OS-Layer AI for help.",
            )
        if len(stripped) > self._max_input_chars:
            return _error(
                ErrorCode.INPUT_TOO_LONG,
                f"The copied text is too long. Use {self._max_input_chars:,} characters or fewer.",
            )
        if not request.model.strip():
            return _error(
                ErrorCode.MODEL_REQUIRED,
                "Choose a local model before sending a request.",
            )
        if request.action.value == "custom" and not (request.custom_instruction or "").strip():
            return _error(
                ErrorCode.CUSTOM_INSTRUCTION_REQUIRED,
                "Enter a custom instruction before using Custom mode.",
            )
        return None


def _error(code: ErrorCode, message: str) -> TextResult:
    return TextResult(state=AppState.ERROR, error_code=code, message=message)
