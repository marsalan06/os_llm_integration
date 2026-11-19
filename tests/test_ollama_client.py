import json

import httpx
import pytest

from oslayer.core.contracts import GenerationOptions
from oslayer.inference.base import (
    InferenceBackendError,
    InferenceTimeoutError,
    InvalidInferenceResponseError,
    ModelNotFoundError,
    OllamaUnavailableError,
)
from oslayer.inference.ollama_client import OllamaClient


def make_client(handler) -> OllamaClient:
    transport = httpx.MockTransport(handler)
    http_client = httpx.AsyncClient(base_url="http://127.0.0.1:11434", transport=transport)
    return OllamaClient("http://127.0.0.1:11434", 10, client=http_client)


@pytest.mark.asyncio
async def test_list_models_normalizes_metadata() -> None:
    client = make_client(
        lambda request: httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "small-model",
                        "size": 123,
                        "details": {"parameter_size": "3B", "quantization_level": "Q4_K_M"},
                    }
                ]
            },
        )
    )

    models = await client.list_models()

    assert models[0].name == "small-model"
    assert models[0].size_bytes == 123
    assert models[0].quantization_level == "Q4_K_M"
    await client._client.aclose()  # injected test client remains caller-owned


@pytest.mark.asyncio
async def test_generate_sends_bounded_non_streaming_request() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "model": "small-model",
                "response": "Useful answer",
                "done": True,
                "done_reason": "stop",
                "total_duration": 10,
                "load_duration": 2,
                "prompt_eval_count": 5,
                "eval_count": 7,
            },
        )

    client = make_client(handler)
    result = await client.generate(
        model="small-model",
        system="System",
        prompt="Prompt",
        options=GenerationOptions(temperature=0.2, max_tokens=100, keep_alive="2m"),
    )

    assert captured["stream"] is False
    assert captured["keep_alive"] == "2m"
    assert captured["options"] == {"temperature": 0.2, "num_predict": 100}
    assert result.text == "Useful answer"
    assert result.metrics.output_token_count == 7
    await client._client.aclose()


@pytest.mark.asyncio
async def test_unload_uses_zero_keep_alive() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"done": True})

    client = make_client(handler)
    await client.unload_model("small-model")

    assert captured == {"model": "small-model", "keep_alive": 0}
    await client._client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("handler", "error_type", "message"),
    [
        (
            lambda request: (_ for _ in ()).throw(httpx.ConnectError("offline", request=request)),
            OllamaUnavailableError,
            "not running",
        ),
        (
            lambda request: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=request)),
            InferenceTimeoutError,
            "too long",
        ),
        (lambda request: httpx.Response(404), ModelNotFoundError, "not installed"),
        (lambda request: httpx.Response(500), InferenceBackendError, "HTTP 500"),
    ],
)
async def test_request_failures_are_human_readable(handler, error_type, message) -> None:
    client = make_client(handler)

    with pytest.raises(error_type, match=message):
        await client.generate(
            model="missing-model",
            system="System",
            prompt="Prompt",
            options=GenerationOptions(),
        )
    await client._client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"response": "", "done": True}),
        httpx.Response(200, json={"response": "partial", "done": False}),
    ],
)
async def test_invalid_generation_responses_are_rejected(response) -> None:
    client = make_client(lambda request: response)

    with pytest.raises(InvalidInferenceResponseError):
        await client.generate(
            model="small-model",
            system="System",
            prompt="Prompt",
            options=GenerationOptions(),
        )
    await client._client.aclose()


@pytest.mark.asyncio
async def test_invalid_model_list_is_rejected() -> None:
    client = make_client(lambda request: httpx.Response(200, json={"models": [{}]}))

    with pytest.raises(InvalidInferenceResponseError, match="without a name"):
        await client.list_models()
    await client._client.aclose()
