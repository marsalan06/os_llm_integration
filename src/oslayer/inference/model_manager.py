"""Model discovery and lifecycle operations independent of presentation code."""

from __future__ import annotations

from oslayer.inference.base import LocalModelRequiredError, ModelNotFoundError
from oslayer.inference.ollama_client import ModelInfo, OllamaClient


class ModelManager:
    def __init__(self, client: OllamaClient) -> None:
        self._client = client

    async def installed_models(self) -> tuple[ModelInfo, ...]:
        local = []
        for info in await self._client.list_models():
            if info.remote:
                continue
            try:
                await self._client.require_local_model(info.name)
            except LocalModelRequiredError:
                continue
            local.append(info)
        return tuple(local)

    async def loaded_models(self) -> tuple[ModelInfo, ...]:
        return await self._client.loaded_models()

    async def load(self, model: str, keep_alive: str) -> None:
        installed = await self.require_installed(model)
        await self._client.load_model(installed.name, keep_alive)

    async def require_installed(self, model: str) -> ModelInfo:
        requested = model.strip()
        if not requested:
            raise ModelNotFoundError("Choose a local model before sending a request.")
        for installed in await self._client.list_models():
            if installed.name == requested:
                return installed
        raise ModelNotFoundError(
            f'The model "{requested}" is not installed in Ollama. '
            "Install it or choose another model."
        )

    async def unload(self, model: str) -> None:
        requested = model.strip()
        if not requested:
            raise ModelNotFoundError("Choose a model before trying to unload it.")
        await self._client.unload_model(requested)
