"""One background asyncio worker for keeping future UI callbacks responsive."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable, Coroutine
from concurrent.futures import Future
from typing import Any, TypeVar

from oslayer.core.contracts import TextRequest, TextResult
from oslayer.core.orchestrator import Orchestrator
from oslayer.utils.logging import log_event

_T = TypeVar("_T")


class WorkerError(RuntimeError):
    """Base class for human-readable worker lifecycle errors."""


class WorkerNotRunningError(WorkerError):
    pass


class WorkerBusyError(WorkerError):
    pass


class InferenceWorker:
    """Own an event loop thread and accept at most one active request."""

    def __init__(
        self,
        orchestrator: Orchestrator | None = None,
        *,
        cleanup: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._cleanup = cleanup
        self._cleanup_failed = False
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._active: Future[Any] | None = None
        # A future may finish before add_done_callback returns; RLock makes that
        # synchronous callback path safe without widening the critical section.
        self._lifecycle_lock = threading.RLock()
        self._ready = threading.Event()
        self._logger = logging.getLogger(__name__)

    def start(self, timeout_seconds: float = 5.0) -> None:
        with self._lifecycle_lock:
            if self._thread and self._thread.is_alive():
                return
            self._cleanup_failed = False
            self._ready.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="oslayer-inference",
                daemon=True,
            )
            self._thread.start()
        if not self._ready.wait(timeout_seconds):
            raise WorkerError(
                "The local inference worker could not start. Restart the application."
            )
        log_event(self._logger, logging.INFO, "inference_worker_started")

    def submit(self, request: TextRequest) -> Future[TextResult]:
        orchestrator = self._orchestrator
        if orchestrator is None:
            raise WorkerError("No request processor is configured for this worker.")
        return self.submit_job(lambda: orchestrator.process(request))

    def submit_job(self, job: Callable[[], Coroutine[Any, Any, _T]]) -> Future[_T]:
        """Reserve the single slot before creating the request coroutine."""
        with self._lifecycle_lock:
            if self._loop is None or self._thread is None or not self._thread.is_alive():
                raise WorkerNotRunningError(
                    "The local inference worker is not running. Restart the application."
                )
            if self._active is not None and not self._active.done():
                raise WorkerBusyError("OS-Layer AI is already processing another request.")
            future = asyncio.run_coroutine_threadsafe(job(), self._loop)
            self._active = future
            future.add_done_callback(self._clear_active)
            return future

    def stop(self, timeout_seconds: float = 5.0) -> None:
        with self._lifecycle_lock:
            loop = self._loop
            thread = self._thread
            active = self._active
            if loop is None or thread is None:
                return
            if active is not None and not active.done():
                active.cancel()
            loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout_seconds)
        if thread.is_alive():
            raise WorkerError("The local inference worker did not stop cleanly.")
        with self._lifecycle_lock:
            self._thread = None
            self._loop = None
            self._active = None
        if self._cleanup_failed:
            raise WorkerError("The local inference connection could not be closed cleanly.")
        log_event(self._logger, logging.INFO, "inference_worker_stopped")

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        with self._lifecycle_lock:
            self._loop = loop
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            try:
                if self._cleanup:
                    loop.run_until_complete(self._cleanup())
            except Exception as exc:
                self._cleanup_failed = True
                log_event(
                    self._logger,
                    logging.ERROR,
                    "worker_cleanup_failed",
                    error_type=type(exc).__name__,
                )
            finally:
                loop.close()

    def _clear_active(self, future: Future[Any]) -> None:
        with self._lifecycle_lock:
            if self._active is future:
                self._active = None
