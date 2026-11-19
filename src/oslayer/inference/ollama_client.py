"""Direct async HTTP client for the loopback Ollama API."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from oslayer.core.contracts import (
    GenerationMetrics,
    GenerationOptions,
    InferenceResponse,
)
from oslayer.inference.base import (
    InferenceBackendError,
    InferenceTimeoutError,
    InvalidInferenceResponseError,
    ModelNotFoundError,
    OllamaUnavailableError,
)
from oslayer.utils.logging import log_event


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """Installed model metadata safe to show in settings/status UI."""

    name: str
    size_bytes: int | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None


class OllamaClient:
    """Own one reusable HTTP client and normalize Ollama's public API."""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._logger = logging.getLogger(__name__)
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 5.0)),
            trust_env=False,
        )

    async def __aenter__(self) -> OllamaClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def list_models(self) -> tuple[ModelInfo, ...]:
        response = await self._request("GET", "/api/tags", operation="list_models")
        payload = _parse_json_object(response)
        raw_models = payload.get("models")
        if not isinstance(raw_models, list):
            raise InvalidInferenceResponseError(
                "Ollama returned an invalid model list. Restart Ollama and try again."
            )

        models: list[ModelInfo] = []
        for item in raw_models:
            if not isinstance(item, dict):
                raise InvalidInferenceResponseError(
                    "Ollama returned an invalid model entry. Restart Ollama and try again."
                )
            name = item.get("name") or item.get("model")
            if not isinstance(name, str) or not name.strip():
                raise InvalidInferenceResponseError(
                    "Ollama returned a model without a name. Restart Ollama and try again."
                )
            details = item.get("details") if isinstance(item.get("details"), dict) else {}
            models.append(
                ModelInfo(
                    name=name,
                    size_bytes=_optional_int(item.get("size")),
                    parameter_size=_optional_str(details.get("parameter_size")),
                    quantization_level=_optional_str(details.get("quantization_level")),
                )
            )

        log_event(self._logger, logging.INFO, "ollama_models_listed", count=len(models))
        return tuple(models)

    async def generate(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        options: GenerationOptions,
    ) -> InferenceResponse:
        payload = {
            "model": model,
            "system": system,
            "prompt": prompt,
            "stream": False,
            "keep_alive": options.keep_alive,
            "options": {
                "temperature": options.temperature,
                "num_predict": options.max_tokens,
            },
        }
        log_event(
            self._logger,
            logging.INFO,
            "ollama_generation_started",
            model=model,
            prompt_chars=len(prompt),
            max_tokens=options.max_tokens,
        )
        response = await self._request(
            "POST",
            "/api/generate",
            operation="generate",
            model=model,
            json=payload,
        )
        body = _parse_json_object(response)
        generated = body.get("response")
        if not isinstance(generated, str) or not generated.strip():
            raise InvalidInferenceResponseError(
                "Ollama finished without returning an answer. Try again or choose another model."
            )
        if body.get("done") is not True:
            raise InvalidInferenceResponseError(
                "Ollama returned an incomplete answer. Try the request again."
            )

        metrics = GenerationMetrics(
            total_duration_ns=_optional_int(body.get("total_duration")),
            load_duration_ns=_optional_int(body.get("load_duration")),
            prompt_token_count=_optional_int(body.get("prompt_eval_count")),
            output_token_count=_optional_int(body.get("eval_count")),
        )
        log_event(
            self._logger,
            logging.INFO,
            "ollama_generation_completed",
            model=model,
            output_chars=len(generated),
            total_duration_ns=metrics.total_duration_ns,
        )
        return InferenceResponse(
            text=generated.strip(),
            model=_optional_str(body.get("model")) or model,
            done_reason=_optional_str(body.get("done_reason")),
            metrics=metrics,
        )

    async def unload_model(self, model: str) -> None:
        payload = {"model": model, "keep_alive": 0}
        await self._request(
            "POST",
            "/api/generate",
            operation="unload_model",
            model=model,
            json=payload,
        )
        log_event(self._logger, logging.INFO, "ollama_model_unloaded", model=model)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        operation: str,
        model: str | None = None,
        **kwargs: Any,
    ) -> httpx.Response:
        try:
            response = await self._client.request(method, path, **kwargs)
            response.raise_for_status()
            return response
        except httpx.TimeoutException as exc:
            log_event(self._logger, logging.WARNING, "ollama_request_timeout", operation=operation)
            raise InferenceTimeoutError(
                "The local model took too long to respond. Try again or choose a smaller model."
            ) from exc
        except httpx.ConnectError as exc:
            log_event(
                self._logger,
                logging.WARNING,
                "ollama_connection_failed",
                operation=operation,
            )
            raise OllamaUnavailableError(
                "Ollama is not running. Start Ollama, then try again."
            ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            log_event(
                self._logger,
                logging.WARNING,
                "ollama_http_error",
                operation=operation,
                status=status,
                model=model,
            )
            if status == 404 and model:
                raise ModelNotFoundError(
                    f'The model "{model}" is not installed in Ollama. '
                    "Install it or choose another model."
                ) from exc
            raise InferenceBackendError(
                f"Ollama could not complete the request (HTTP {status}). Try again shortly."
            ) from exc
        except httpx.RequestError as exc:
            log_event(
                self._logger,
                logging.WARNING,
                "ollama_request_failed",
                operation=operation,
                error_type=type(exc).__name__,
            )
            raise OllamaUnavailableError(
                "OS-Layer AI could not reach the local Ollama service. Check Ollama and try again."
            ) from exc


def _parse_json_object(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InvalidInferenceResponseError(
            "Ollama returned unreadable data. Restart Ollama and try again."
        ) from exc
    if not isinstance(payload, dict):
        raise InvalidInferenceResponseError(
            "Ollama returned an unexpected response. Restart Ollama and try again."
        )
    return payload


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _optional_str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
