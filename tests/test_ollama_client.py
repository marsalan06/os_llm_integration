import json

import httpx
import pytest

from oslayer.core.contracts import GenerationOptions
from oslayer.inference.base import (
    InferenceBackendError,
    InferenceTimeoutError,
    InvalidInferenceResponseError,
    LocalModelRequiredError,
    ModelNotFoundError,
    OllamaUnavailableError,
)
from oslayer.inference.ollama_client import OllamaClient

_LOCAL_METADATA = {
    "details": {"format": "gguf"},
    "model_info": {"general.architecture": "qwen2"},
    "capabilities": ["completion"],
}


def make_client(handler, *, mock_metadata=True) -> OllamaClient:
    def dispatch(request):
        if mock_metadata and request.url.path == "/api/show":
            return httpx.Response(200, json=_LOCAL_METADATA)
        return handler(request)

    transport = httpx.MockTransport(dispatch)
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
    assert captured["model"] == "small-model:local"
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

    assert captured == {"model": "small-model:local", "keep_alive": 0}
    await client._client.aclose()


@pytest.mark.asyncio
async def test_preload_and_loaded_model_status_use_local_api() -> None:
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.method == "POST":
            assert json.loads(request.content) == {
                "model": "small-model:local",
                "keep_alive": "45s",
                "stream": False,
            }
            return httpx.Response(200, json={"done": True})
        assert request.method == "GET"
        return httpx.Response(200, json={"models": [{"name": "small-model"}]})

    client = make_client(handler)
    try:
        await client.load_model("small-model", "45s")
        assert (await client.loaded_models())[0].name == "small-model"
    finally:
        await client._client.aclose()
    assert paths == ["/api/generate", "/api/ps"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "metadata", "expected_requests"),
    [
        ("explicit:cloud", {}, 0),
        ("explicit:8b-cloud", {}, 0),
        ("explicit:cloud:local", {}, 0),
        ("working-name", {**_LOCAL_METADATA, "remote_host": "https://ollama.com"}, 2),
        ("working-name", {**_LOCAL_METADATA, "remote_model": "remote"}, 2),
        ("working-name", {}, 2),
        ("working-name", {**_LOCAL_METADATA, "details": {"format": "unknown"}}, 2),
    ],
)
async def test_rejects_cloud_and_unverified_models_without_sending_inputs(
    name,
    metadata,
    expected_requests,
    caplog,
):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=metadata)

    client = make_client(handler, mock_metadata=False)
    try:
        with caplog.at_level("INFO"):
            with pytest.raises(LocalModelRequiredError):
                await client.generate(
                    model=name,
                    system="PRIVATE_SYSTEM",
                    prompt="PRIVATE_CLIPBOARD",
                    options=GenerationOptions(),
                )
            with pytest.raises(LocalModelRequiredError):
                await client.load_model(name, "45s")
    finally:
        await client._client.aclose()
    assert len(requests) == expected_requests
    assert all(request.url.path == "/api/show" for request in requests)
    assert all(
        json.loads(request.content) == {"model": "working-name:local"} for request in requests
    )
    assert "PRIVATE_CLIPBOARD" not in caplog.text
    assert "PRIVATE_SYSTEM" not in caplog.text


@pytest.mark.asyncio
async def test_revalidates_saved_alias_before_sending_second_prompt():
    paths = []
    metadata = iter((_LOCAL_METADATA, {**_LOCAL_METADATA, "remote_host": "https://ollama.com"}))

    def handler(request):
        paths.append(request.url.path)
        if request.url.path == "/api/show":
            assert json.loads(request.content) == {"model": "saved:local"}
            return httpx.Response(200, json=next(metadata))
        assert json.loads(request.content)["model"] == "saved:local"
        return httpx.Response(200, json={"done": True, "response": "Local answer"})

    client = make_client(handler, mock_metadata=False)
    try:
        request = dict(model="saved", system="rules", prompt="copied", options=GenerationOptions())
        assert (await client.generate(**request)).text == "Local answer"
        with pytest.raises(LocalModelRequiredError):
            await client.generate(**request)
    finally:
        await client._client.aclose()
    assert paths == ["/api/show", "/api/generate", "/api/show"]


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
