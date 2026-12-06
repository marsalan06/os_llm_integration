from unittest.mock import AsyncMock

import pytest

from oslayer.inference.base import LocalModelRequiredError, ModelNotFoundError
from oslayer.inference.model_manager import ModelManager
from oslayer.inference.ollama_client import ModelInfo


@pytest.mark.asyncio
async def test_require_installed_returns_matching_model() -> None:
    client = AsyncMock()
    client.list_models.return_value = (ModelInfo(name="small-model"),)
    manager = ModelManager(client)

    result = await manager.require_installed("small-model")

    assert result.name == "small-model"


@pytest.mark.asyncio
async def test_require_installed_rejects_empty_and_missing_model() -> None:
    client = AsyncMock()
    client.list_models.return_value = ()
    manager = ModelManager(client)

    with pytest.raises(ModelNotFoundError, match="Choose"):
        await manager.require_installed(" ")
    with pytest.raises(ModelNotFoundError, match="not installed"):
        await manager.require_installed("missing")


@pytest.mark.asyncio
async def test_unload_delegates_to_client() -> None:
    client = AsyncMock()
    manager = ModelManager(client)

    await manager.unload(" small-model ")

    client.unload_model.assert_awaited_once_with("small-model")


@pytest.mark.asyncio
async def test_preload_validates_install_and_running_status() -> None:
    client = AsyncMock()
    info = ModelInfo(name="small-model")
    client.list_models.return_value = (info,)
    client.loaded_models.return_value = (info,)
    manager = ModelManager(client)
    await manager.load(" small-model ", "10s")
    client.load_model.assert_awaited_once_with("small-model", "10s")
    assert await manager.loaded_models() == (info,)

    with pytest.raises(ModelNotFoundError):
        await manager.load("other", "10s")
    client.load_model.assert_awaited_once()


@pytest.mark.asyncio
async def test_installed_choices_exclude_remote_and_unverified_aliases():
    client = AsyncMock()
    local = ModelInfo(name="local")
    client.list_models.return_value = (
        ModelInfo("remote", remote=True),
        ModelInfo("unknown"),
        local,
    )
    client.require_local_model.side_effect = [LocalModelRequiredError("Unverified."), "local:local"]

    assert await ModelManager(client).installed_models() == (local,)
    assert [call.args for call in client.require_local_model.await_args_list] == [
        ("unknown",),
        ("local",),
    ]
