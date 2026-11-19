from unittest.mock import AsyncMock

import pytest

from oslayer.inference.base import ModelNotFoundError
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
