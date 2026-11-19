import asyncio

import pytest

from oslayer.core.contracts import (
    ActionMode,
    GenerationMetrics,
    GenerationOptions,
    InferenceResponse,
    TextRequest,
)
from oslayer.core.orchestrator import Orchestrator
from oslayer.core.worker import InferenceWorker, WorkerBusyError, WorkerNotRunningError


class DelayedProvider:
    async def generate(self, **kwargs):
        await asyncio.sleep(0.05)
        return InferenceResponse(
            text="Answer",
            model=kwargs["model"],
            done_reason="stop",
            metrics=GenerationMetrics(),
        )


class ImmediateProvider:
    async def generate(self, **kwargs):
        return InferenceResponse(
            text="Immediate answer",
            model=kwargs["model"],
            done_reason="stop",
            metrics=GenerationMetrics(),
        )


def request() -> TextRequest:
    return TextRequest("Source", ActionMode.SUMMARIZE, "small-model")


def worker() -> InferenceWorker:
    orchestrator = Orchestrator(
        DelayedProvider(),
        options=GenerationOptions(),
        max_input_chars=100,
    )
    return InferenceWorker(orchestrator)


def test_worker_requires_start_and_processes_one_request() -> None:
    instance = worker()
    with pytest.raises(WorkerNotRunningError, match="not running"):
        instance.submit(request())

    instance.start()
    try:
        result = instance.submit(request()).result(timeout=1)
        assert result.is_success
    finally:
        instance.stop()


def test_worker_rejects_parallel_submission() -> None:
    instance = worker()
    instance.start()
    try:
        first = instance.submit(request())
        with pytest.raises(WorkerBusyError, match="already processing"):
            instance.submit(request())
        assert first.result(timeout=1).is_success
    finally:
        instance.stop()


def test_start_and_stop_are_idempotent() -> None:
    instance = worker()
    instance.start()
    instance.start()
    instance.stop()
    instance.stop()


def test_immediate_completion_does_not_deadlock_callback_cleanup() -> None:
    orchestrator = Orchestrator(
        ImmediateProvider(),
        options=GenerationOptions(),
        max_input_chars=100,
    )
    instance = InferenceWorker(orchestrator)
    instance.start()
    try:
        assert instance.submit(request()).result(timeout=1).is_success
        assert instance.submit(request()).result(timeout=1).is_success
    finally:
        instance.stop()
