import asyncio

import pytest

from oslayer.core.contracts import (
    ActionMode,
    ErrorCode,
    GenerationMetrics,
    GenerationOptions,
    InferenceResponse,
    TextRequest,
)
from oslayer.core.orchestrator import Orchestrator
from oslayer.inference.base import (
    InferenceBackendError,
    InferenceTimeoutError,
    InvalidInferenceResponseError,
    ModelNotFoundError,
    OllamaUnavailableError,
)


class FakeProvider:
    def __init__(self, response=None, error=None, gate=None) -> None:
        self.response = response or InferenceResponse(
            text="Answer",
            model="small-model",
            done_reason="stop",
            metrics=GenerationMetrics(total_duration_ns=10),
        )
        self.error = error
        self.gate = gate
        self.calls = []

    async def generate(self, **kwargs):
        self.calls.append(kwargs)
        if self.gate is not None:
            await self.gate.wait()
        if self.error is not None:
            raise self.error
        return self.response


def make_request(**overrides) -> TextRequest:
    values = {
        "source_text": "Source text",
        "action": ActionMode.SUMMARIZE,
        "model": "small-model",
    }
    values.update(overrides)
    return TextRequest(**values)


def make_orchestrator(provider, max_chars=100) -> Orchestrator:
    return Orchestrator(provider, options=GenerationOptions(), max_input_chars=max_chars)


@pytest.mark.asyncio
async def test_success_returns_response_without_exposing_prompt_in_message() -> None:
    provider = FakeProvider()
    result = await make_orchestrator(provider).process(make_request())

    assert result.is_success
    assert result.response_text == "Answer"
    assert result.message == "Your local AI response is ready."
    assert provider.calls[0]["model"] == "small-model"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text_request", "code", "message"),
    [
        (make_request(source_text=" "), ErrorCode.EMPTY_INPUT, "Copy some text"),
        (make_request(source_text="x" * 101), ErrorCode.INPUT_TOO_LONG, "100 characters"),
        (make_request(model=" "), ErrorCode.MODEL_REQUIRED, "Choose a local model"),
        (
            make_request(action=ActionMode.CUSTOM, custom_instruction=" "),
            ErrorCode.CUSTOM_INSTRUCTION_REQUIRED,
            "custom instruction",
        ),
    ],
)
async def test_validation_errors_do_not_call_provider(text_request, code, message) -> None:
    provider = FakeProvider()
    result = await make_orchestrator(provider).process(text_request)

    assert result.error_code is code
    assert message in result.message
    assert provider.calls == []


@pytest.mark.asyncio
async def test_second_request_is_rejected_while_first_is_active() -> None:
    gate = asyncio.Event()
    orchestrator = make_orchestrator(FakeProvider(gate=gate))
    first = asyncio.create_task(orchestrator.process(make_request()))
    await asyncio.sleep(0)

    busy = await orchestrator.process(make_request(source_text="Second"))
    gate.set()
    completed = await first

    assert busy.error_code is ErrorCode.BUSY
    assert "already processing" in busy.message
    assert completed.is_success


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "code"),
    [
        (OllamaUnavailableError("Start Ollama."), ErrorCode.OLLAMA_UNAVAILABLE),
        (ModelNotFoundError("Install the model."), ErrorCode.MODEL_NOT_FOUND),
        (InferenceTimeoutError("Try a smaller model."), ErrorCode.TIMEOUT),
        (InvalidInferenceResponseError("Invalid response."), ErrorCode.INVALID_RESPONSE),
        (InferenceBackendError("Backend failed."), ErrorCode.BACKEND_ERROR),
    ],
)
async def test_expected_provider_errors_are_mapped(error, code) -> None:
    result = await make_orchestrator(FakeProvider(error=error)).process(make_request())

    assert result.error_code is code
    assert result.message == str(error)


@pytest.mark.asyncio
async def test_unexpected_error_returns_and_logs_only_safe_metadata(caplog) -> None:
    with caplog.at_level("ERROR"):
        result = await make_orchestrator(
            FakeProvider(error=RuntimeError("private source details"))
        ).process(make_request())

    assert result.error_code is ErrorCode.UNEXPECTED
    assert "private source details" not in result.message
    assert "private source details" not in caplog.text
    assert "error_type='RuntimeError'" in caplog.text
