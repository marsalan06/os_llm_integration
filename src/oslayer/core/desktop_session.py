"""Bridge explicit desktop input to a single background request slot."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, replace
from typing import Literal

from oslayer.core.action_history import ActionHistory, HistoryEvent, HistoryWorker
from oslayer.core.config import AppConfig
from oslayer.core.contracts import AppState, TextRequest
from oslayer.core.desktop_file_read import DesktopFileRead, FileReadEvent
from oslayer.core.file_read import FileReadService
from oslayer.core.orchestrator import Orchestrator
from oslayer.core.worker import InferenceWorker, WorkerBusyError, WorkerError
from oslayer.inference.base import InferenceError
from oslayer.inference.model_manager import ModelManager
from oslayer.inference.ollama_client import OllamaClient
from oslayer.platform.base import DesktopPlatformError
from oslayer.utils.logging import log_event

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DesktopEvent:
    kind: Literal["state", "busy", "model", "models", "show", "quit", "fatal"]
    message: str = ""
    state: AppState | None = None
    answer: str | None = None
    models: tuple[str, ...] = ()


class DesktopSession:
    def __init__(
        self,
        config: AppConfig,
        *,
        capture: Callable[[], str],
        publish: Callable[[DesktopEvent | FileReadEvent | HistoryEvent], None],
        file_service: FileReadService | None = None,
        action_history: ActionHistory | None = None,
        make_client: Callable[[str, float], OllamaClient] = OllamaClient,
        schedule_idle: Callable[[float, Callable[[], None]], asyncio.TimerHandle] | None = None,
    ) -> None:
        self.config = config
        self._capture = capture
        self._publish = publish
        self._make_client = make_client
        self._schedule_idle = schedule_idle
        self._closing = threading.Event()
        self._request_gate = threading.Lock()
        self._clipboard_job: Future[None] | None = None
        self.history = HistoryWorker(action_history, self._emit) if action_history else None
        self.file_read = (
            DesktopFileRead(
                file_service, self._emit, record=self.history.record if self.history else None
            )
            if file_service
            else None
        )
        self._worker = InferenceWorker(cleanup=self._cleanup)
        self._client: OllamaClient | None = None
        self._idle: asyncio.TimerHandle | None = None
        self._unloads: set[asyncio.Task[None]] = set()
        self._model_lock = asyncio.Lock()
        self._model: str | None = None
        self._uncertain_models: set[str] = set()

    def start(self) -> None:
        self._worker.start()
        if self.history is not None:
            self.history.start()
        self._emit(DesktopEvent("state", "Ready", AppState.IDLE))
        if self.config.auto_load_model:
            self._worker.submit_job(self._startup_load)

    def activate(self, instruction: str | None = None) -> bool:
        def accept():
            self._emit(DesktopEvent("state", "Thinking…", AppState.THINKING))
            return self._generate(instruction)

        try:
            with self._request_gate:
                if self._closing.is_set():
                    return False
                if self.file_read is not None and self.file_read.busy:
                    raise WorkerBusyError("Finish or cancel the file request first.")
                self._clipboard_job = self._worker.submit_job(accept)
        except WorkerBusyError as exc:
            self._emit(DesktopEvent("busy", str(exc)))
            return False
        except WorkerError as exc:
            self._emit(DesktopEvent("state", str(exc), AppState.ERROR))
            return False
        return True

    def begin_file_read(self) -> int | None:
        with self._request_gate:
            if self._closing.is_set() or self.file_read is None:
                return None
            if self._clipboard_job is not None and not self._clipboard_job.done():
                return None
            return self.file_read.begin()

    def list_models(self) -> None:
        try:
            self._worker.submit_job(self._list_models)
        except WorkerError as exc:
            self._emit(DesktopEvent("models", str(exc)))

    def apply_settings(self, config: AppConfig, save: Callable[[AppConfig], None]) -> None:
        # Persist only after the caller successfully reserves the new shortcut.
        # Enter the same worker slot to avoid changing model policy mid-request.
        async def change() -> None:
            async with self._model_lock:
                self._cancel_idle()
                if self._model and self._model != config.default_model.strip():
                    await self._unload(self._model)
                self.config = config
                if self._model:
                    self._arm_idle(self._model)

        # Gate the worker admission and persisted snapshot together. The worker
        # never starts applying settings that the store failed to save.
        def accept():
            save(config)
            return change()

        self._worker.submit_job(accept)

    def stop(self) -> None:
        with self._request_gate:
            self._closing.set()
            if self.file_read is not None:
                self.file_read.stop()
        try:
            self._worker.stop()
        finally:
            if self.history is not None:
                self.history.stop()

    def _emit(self, event: DesktopEvent | FileReadEvent | HistoryEvent) -> None:
        if not self._closing.is_set():
            self._publish(event)

    def _backend(self) -> OllamaClient:
        if self._client is None:
            self._client = self._make_client(
                self.config.ollama_base_url, self.config.request_timeout_seconds
            )
        return self._client

    def _keep_alive(self) -> str:
        seconds = self.config.idle_unload_seconds
        return f"{seconds}s" if seconds else "-1s"

    async def _generate(self, instruction: str | None) -> None:
        try:
            text = self._capture()
            config = self.config
            model = config.default_model.strip()
            async with self._model_lock:
                self._cancel_idle()
                try:
                    processor = Orchestrator(
                        self._backend(),
                        options=replace(config.generation, keep_alive=self._keep_alive()),
                        max_input_chars=config.max_input_chars,
                    )
                    result = await processor.process(
                        TextRequest(text, config.default_action, model, instruction)
                    )
                    if result.is_success:
                        self._model = model
                        self._uncertain_models.discard(model)
                        if not self._uncertain_models:
                            self._report_model_status("Model loaded")
                    self._emit(
                        DesktopEvent("state", result.message, result.state, result.response_text)
                    )
                    if result.is_success and self._uncertain_models:
                        await self._reconcile_unloads()
                        self._report_model_status("Model loaded")
                finally:
                    if self._model:
                        self._arm_idle(self._model)
        except DesktopPlatformError as exc:
            log_event(_LOG, logging.INFO, "desktop_capture_rejected", error_type=type(exc).__name__)
            self._emit(DesktopEvent("state", str(exc), AppState.ERROR))
        except Exception as exc:
            log_event(_LOG, logging.ERROR, "desktop_request_failed", error_type=type(exc).__name__)
            self._emit(
                DesktopEvent("state", "Could not process copied text. Try again.", AppState.ERROR)
            )

    async def _startup_load(self) -> None:
        self._emit(DesktopEvent("model", "Loading model…"))
        try:
            manager = ModelManager(self._backend())
            model = self.config.default_model.strip()
            await manager.load(model, self._keep_alive())
            if model in {item.name for item in await manager.loaded_models()}:
                self._model = model
                self._emit(DesktopEvent("model", "Model loaded"))
                self._arm_idle(model)
            else:
                self._emit(DesktopEvent("model", "Ollama did not report the model as loaded."))
        except InferenceError as exc:
            self._emit(DesktopEvent("model", str(exc)))
        except Exception as exc:
            log_event(_LOG, logging.ERROR, "desktop_preload_failed", error_type=type(exc).__name__)
            self._emit(DesktopEvent("model", "Could not load the model at startup."))

    async def _list_models(self) -> None:
        try:
            models = await ModelManager(self._backend()).installed_models()
            self._emit(DesktopEvent("models", models=tuple(model.name for model in models)))
        except InferenceError as exc:
            self._emit(DesktopEvent("models", str(exc)))
        except Exception as exc:
            log_event(
                _LOG, logging.ERROR, "desktop_model_list_failed", error_type=type(exc).__name__
            )
            self._emit(DesktopEvent("models", "Could not list installed models."))

    def _cancel_idle(self) -> None:
        if self._idle:
            self._idle.cancel()
            self._idle = None

    def _arm_idle(self, model: str) -> None:
        self._cancel_idle()
        seconds = self.config.idle_unload_seconds
        if seconds and not self._closing.is_set():
            loop = asyncio.get_running_loop()

            # The handle identity prevents a previously queued timer from
            # unloading after a newer request or settings change.
            def expired() -> None:
                task = loop.create_task(self._expire(handle, model))
                self._unloads.add(task)
                task.add_done_callback(self._unloads.discard)

            schedule = self._schedule_idle or loop.call_later
            handle = schedule(seconds, expired)
            self._idle = handle

    async def _expire(self, timer: asyncio.TimerHandle, model: str) -> None:
        async with self._model_lock:
            if self._idle is timer and self._model == model and not self._closing.is_set():
                self._idle = None
                await self._unload(model)

    async def _unload(self, model: str) -> None:
        try:
            await ModelManager(self._backend()).unload(model)
        except Exception as exc:
            self._uncertain_models.add(model)
            log_event(_LOG, logging.WARNING, "desktop_unload_failed", error_type=type(exc).__name__)
            self._report_model_status("Could not confirm unload")
        else:
            if self._model == model:
                self._model = None
            self._uncertain_models.discard(model)
            self._report_model_status("Model unloaded")

    async def _reconcile_unloads(self) -> None:
        try:
            loaded = await ModelManager(self._backend()).loaded_models()
        except Exception as exc:
            log_event(
                _LOG,
                logging.WARNING,
                "desktop_model_status_failed",
                error_type=type(exc).__name__,
            )
        else:
            loaded_names = {_model_identity(item.name) for item in loaded}
            self._uncertain_models = {
                model for model in self._uncertain_models if _model_identity(model) in loaded_names
            }

    def _report_model_status(self, status: str) -> None:
        if self._uncertain_models:
            names = ", ".join(sorted(self._uncertain_models))
            status = f"{status}. {names} may still be loaded. Check Ollama."
        self._emit(DesktopEvent("model", status))

    async def _cleanup(self) -> None:
        self._cancel_idle()
        if self._client:
            await self._client.close()
            self._client = None


def _model_identity(name: str) -> str:
    # Ollama may report a fully tagged name for an unqualified saved reference.
    name = name.strip().lower().removesuffix(":local").removeprefix("registry.ollama.ai/")
    name = name.removeprefix("library/")
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"
