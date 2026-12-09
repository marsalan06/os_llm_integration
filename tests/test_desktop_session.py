import asyncio
from contextlib import contextmanager
from dataclasses import replace
from queue import Queue
from threading import Event, get_ident
from types import SimpleNamespace

import pytest

from oslayer.core.action_history import ActionHistory, HistoryEvent
from oslayer.core.config import AppConfig, ConfigError
from oslayer.core.contracts import AppState, GenerationMetrics, InferenceResponse
from oslayer.core.desktop_file_read import FileReadEvent
from oslayer.core.desktop_session import DesktopSession
from oslayer.core.file_read import (
    EXECUTION_SECONDS,
    FileReadCode,
    FileReadService,
    FileTarget,
    OpenFile,
)
from oslayer.inference.base import (
    InferenceTimeoutError,
    LocalModelRequiredError,
    ModelNotFoundError,
    OllamaUnavailableError,
)
from oslayer.platform.windows.clipboard import ClipboardError


class Client:
    def __init__(self):
        self.generated = []
        self.closed_on = None
        self.generated_on = None
        self.loaded = []
        self.unloaded = []

    async def generate(self, **kwargs):
        self.generated_on = get_ident()
        self.generated.append(kwargs)
        return InferenceResponse("An answer", "local", "stop", GenerationMetrics())

    async def close(self):
        self.closed_on = get_ident()

    async def list_models(self):
        return (SimpleNamespace(name="local"),)

    async def loaded_models(self):
        return tuple(SimpleNamespace(name=name) for name in self.loaded)

    async def load_model(self, model, keep_alive):
        self.loaded.append(model)

    async def unload_model(self, model):
        self.unloaded.append(model)
        if model in self.loaded:
            self.loaded.remove(model)


def next_event(events, test):
    while True:
        event = events.get(timeout=2)
        if test(event):
            return event


class ApprovedFile:
    target = FileTarget("/notes.txt", 1, b"file", 4, 0)

    def __init__(self):
        self.read_started = Event()
        self.release = Event()
        self.closed = Event()

    def inspect(self, path):
        assert path == self.target.path
        return self.target

    @contextmanager
    def open_read(self, path):
        try:
            yield OpenFile(self.target, self.read)
        finally:
            self.closed.set()

    def read(self, limit):
        self.read_started.set()
        assert self.release.wait(3)
        return b"text"


@pytest.mark.parametrize("storage_available", [True, False])
def test_desktop_saves_action_metadata_without_changing_the_file_result_or_calling_model(
    tmp_path, storage_available
):
    path = tmp_path / "actions.db"
    if not storage_available:
        path.mkdir()
    store = ActionHistory(path)
    adapter = ApprovedFile()
    adapter.release.set()
    events = Queue()
    model_calls = []
    session = DesktopSession(
        AppConfig(),
        capture=lambda: "",
        publish=events.put,
        file_service=FileReadService(adapter),
        action_history=store,
        make_client=lambda *_: model_calls.append("model"),
    )
    session.start()
    try:
        assert session.file_read is not None and session.history is not None
        token = session.begin_file_read()
        session.file_read.selected(token, adapter.target.path)
        next_event(events, lambda ev: ev.kind == "preview")
        session.file_read.decide(token, allow=True)
        outcome = next_event(events, lambda ev: ev.kind == "result").result
        assert outcome.code is FileReadCode.SUCCESS and outcome.text == "text"
        saved = next_event(events, lambda ev: isinstance(ev, HistoryEvent))
        assert saved.kind == ("saved" if storage_available else "save_failed")
        assert saved.token == token
        if storage_available:
            session.history.recent(1)
            (item,) = next_event(events, lambda ev: ev.kind == "recent").entries
            assert (item.action, item.target, item.approval, item.source, item.outcome) == (
                "read_file",
                adapter.target.path,
                "allow_once",
                "user",
                "success",
            )
            token = session.begin_file_read()
            session.file_read.selected(token, adapter.target.path)
            next_event(events, lambda ev: ev.kind == "preview")
            session.file_read.decide(token, allow=False)
            next_event(events, lambda ev: ev.kind == "saved")
            session.history.recent(2)
            denied, previous = next_event(events, lambda ev: ev.kind == "recent").entries
            assert (denied.approval, denied.outcome) == ("deny", "denied")
            assert denied.request_id != previous.request_id
            session.history.clear(3)
            assert next_event(events, lambda ev: ev.kind == "clear").failed is False
            assert store.recent() == ()
    finally:
        session.stop()
    assert model_calls == []


@pytest.mark.parametrize("outcome", [FileReadCode.CANCELLED, FileReadCode.TIMED_OUT])
def test_activity_records_cancelled_and_timed_out_approved_reads(tmp_path, outcome):
    adapter = ApprovedFile()
    clock = SimpleNamespace(now=100.0)
    events = Queue()
    store = ActionHistory(tmp_path / "actions.db")
    session = DesktopSession(
        AppConfig(),
        capture=lambda: "",
        publish=events.put,
        file_service=FileReadService(adapter, clock=lambda: clock.now),
        action_history=store,
    )
    session.start()
    try:
        token = session.begin_file_read()
        session.file_read.selected(token, adapter.target.path)
        next_event(events, lambda ev: ev.kind == "preview")
        session.file_read.decide(token, allow=True)
        assert adapter.read_started.wait(2)
        if outcome is FileReadCode.CANCELLED:
            session.file_read.cancel(token)
        else:
            clock.now += EXECUTION_SECONDS
        adapter.release.set()
        result = next_event(events, lambda ev: ev.kind == "result").result
        assert result.code is outcome and result.text is None
        next_event(events, lambda ev: ev.kind == "saved")
        [row] = store.recent()
        assert (row.approval, row.outcome) == ("allow_once", outcome.value)
    finally:
        adapter.release.set()
        session.stop()


def test_desktop_reuses_folder_permission_only_for_an_explicit_selection(tmp_path):
    adapter = ApprovedFile()
    adapter.target = replace(
        adapter.target, path="/shared/notes.txt", parent_ids=(b"root", b"shared")
    )
    adapter.release.set()
    service = FileReadService(adapter)
    events = Queue()
    session = DesktopSession(
        AppConfig(),
        capture=lambda: "",
        publish=events.put,
        file_service=service,
        action_history=ActionHistory(tmp_path / "actions.db"),
    )
    session.start()
    try:
        reader = session.file_read
        token = session.begin_file_read()
        reader.selected(token, adapter.target.path)
        next_event(events, lambda ev: ev.kind == "preview")
        assert not adapter.read_started.is_set()
        reader.decide(token, allow=True, folder=True)
        assert next_event(events, lambda ev: ev.kind == "result").result.text == "text"
        next_event(events, lambda ev: ev.kind == "saved")

        adapter.target = replace(adapter.target, path="/shared/next.txt", file_id=b"another-file")
        token = session.begin_file_read()
        reader.selected(token, adapter.target.path)
        assert next_event(events, lambda ev: ev.kind == "preview").preview.folder_grant_id
        assert next_event(events, lambda ev: ev.kind == "reading").reused_folder_grant
        assert next_event(events, lambda ev: ev.kind == "result").result.text == "text"
        next_event(events, lambda ev: ev.kind == "saved")
        session.history.recent(1)
        second, first = next_event(events, lambda ev: ev.kind == "recent").entries
        assert (first.approval, first.source) == ("allow_for_folder", "user")
        assert (second.approval, second.source) == ("allow_for_folder", "folder_grant")

        assert service.revoke_folder("/shared")
        token = session.begin_file_read()
        reader.selected(token, adapter.target.path)
        assert next_event(events, lambda ev: ev.kind == "preview").preview.folder_grant_id is None
        reader.decide(token, allow=False)
        assert next_event(events, lambda ev: ev.kind == "result").result.code is FileReadCode.DENIED
    finally:
        session.stop()


def test_file_and_clipboard_share_admission_until_cancelled_read_finishes():
    adapter = ApprovedFile()
    clipboard_started = Event()
    clipboard_release = Event()
    events = Queue()

    def capture():
        clipboard_started.set()
        assert clipboard_release.wait(3)
        return "clipboard text"

    session = DesktopSession(
        AppConfig(), capture=capture, publish=events.put, file_service=FileReadService(adapter)
    )
    session.start()
    try:
        assert session.activate()
        assert clipboard_started.wait(2)
        assert session.begin_file_read() is None
        clipboard_release.set()
        next_event(events, lambda ev: ev.state is AppState.ERROR)
        reader = session.file_read
        # The terminal clipboard event can precede the Future's completion.
        session._clipboard_job.result(timeout=2)
        picker = session.begin_file_read()
        assert picker is not None and not session.activate()
        assert session.begin_file_read() is None
        reader.selected(picker, "")
        assert (
            next_event(events, lambda ev: ev.kind == "result").result.code is FileReadCode.CANCELLED
        )

        token = session.begin_file_read()
        reader.selected(token, adapter.target.path)
        preview = next_event(events, lambda ev: ev.kind == "preview")
        assert preview.preview.path == adapter.target.path
        assert not session.activate()
        reader.decide(token, allow=True)
        assert adapter.read_started.wait(2)
        reader.cancel(token)
        assert session.begin_file_read() is None
        adapter.release.set()
        outcome = next_event(events, lambda ev: ev.kind == "result").result
        assert outcome.code is FileReadCode.CANCELLED and outcome.text is None
        assert adapter.closed.is_set()
        assert session.begin_file_read() is not None
    finally:
        clipboard_release.set()
        adapter.release.set()
        session.stop()


def test_stop_returns_while_file_io_is_blocked_and_discards_late_result():
    adapter = ApprovedFile()
    events = Queue()
    session = DesktopSession(
        AppConfig(), capture=lambda: "", publish=events.put, file_service=FileReadService(adapter)
    )
    session.start()
    try:
        token = session.begin_file_read()
        session.file_read.selected(token, adapter.target.path)
        next_event(events, lambda ev: ev.kind == "preview")
        session.file_read.decide(token, allow=True)
        assert adapter.read_started.wait(2)
        next_event(events, lambda ev: ev.kind == "reading")
        session.stop()
        assert not adapter.closed.is_set()
        assert session.begin_file_read() is None
    finally:
        adapter.release.set()
        session.stop()
    assert adapter.closed.wait(2)
    assert events.empty()


def test_close_during_preparation_discards_preview_and_releases_approval():
    adapter = ApprovedFile()
    inspect = adapter.inspect

    def pause(path):
        adapter.read_started.set()
        assert adapter.release.wait(3)
        return inspect(path)

    adapter.inspect = pause
    events: Queue[FileReadEvent] = Queue()
    session = DesktopSession(
        AppConfig(), capture=lambda: "", publish=events.put, file_service=FileReadService(adapter)
    )
    session.start()
    try:
        token = session.begin_file_read()
        reader = session.file_read
        reader.selected(token, adapter.target.path)
        assert adapter.read_started.wait(2)
        reader.cancel(token)
        adapter.release.set()
        event = next_event(events, lambda ev: isinstance(ev, FileReadEvent) and ev.kind == "result")
        assert event.result.code is FileReadCode.CANCELLED
        assert not adapter.closed.is_set()
        retry = session.begin_file_read()
        reader.selected(retry, adapter.target.path)
        next_event(events, lambda ev: ev.kind == "preview")
        reader.decide(retry, allow=False)
        assert next_event(events, lambda ev: ev.kind == "result").result.code is FileReadCode.DENIED
    finally:
        adapter.release.set()
        session.stop()


def test_single_slot_covers_clipboard_and_closes_client_on_worker(caplog):
    reads = []
    entered = Event()
    release = Event()
    events = Queue()
    client = Client()

    def capture():
        reads.append(get_ident())
        entered.set()
        assert release.wait(2)
        return "سلام\nprivate example"

    session = DesktopSession(
        AppConfig(default_model="local"),
        capture=capture,
        publish=events.put,
        make_client=lambda *_: client,
    )
    session.start()
    try:
        assert not reads
        assert not client.loaded
        assert session.activate()
        assert entered.wait(2)
        assert not session.activate()
        assert next_event(events, lambda event: event.kind == "busy").message
        release.set()
        assert (
            next_event(events, lambda event: event.state is AppState.RESULT).answer == "An answer"
        )
    finally:
        release.set()
        session.stop()
    assert len(reads) == len(client.generated) == 1
    assert reads[0] == client.generated_on == client.closed_on != get_ident()
    assert "سلام\nprivate example" in client.generated[0]["prompt"]
    assert "private example" not in caplog.text
    assert "An answer" not in caplog.text


@pytest.mark.parametrize("first_input", ["", "toolong", ClipboardError("Clipboard unavailable")])
def test_invalid_capture_never_infers_and_subsequent_request_works(first_input):
    client = Client()
    events = Queue()
    copies = iter([first_input, "ok"])

    def capture():
        copied = next(copies)
        if isinstance(copied, ClipboardError):
            raise copied
        return copied

    session = DesktopSession(
        AppConfig(default_model="local", max_input_chars=3),
        capture=capture,
        publish=events.put,
        make_client=lambda *_: client,
    )
    session.start()
    try:
        assert session._worker.submit_job(lambda: session._generate(None)).result(timeout=2) is None
        assert next_event(events, lambda event: event.state is AppState.ERROR).message
        assert not client.generated
        assert session.activate()
        assert next_event(events, lambda event: event.state is AppState.RESULT).answer
    finally:
        session.stop()


@pytest.mark.parametrize(
    "failure",
    [
        OllamaUnavailableError("Start Ollama."),
        ModelNotFoundError("Choose model."),
        InferenceTimeoutError("Model timed out."),
        LocalModelRequiredError("Choose an installed local GGUF text model."),
    ],
)
def test_backend_error_is_visible_without_generated_answer(failure):
    events = Queue()

    class Broken(Client):
        async def generate(self, **kwargs):
            raise failure

    session = DesktopSession(
        AppConfig(default_model="local"),
        capture=lambda: "text",
        publish=events.put,
        make_client=lambda *_: Broken(),
    )
    session.start()
    try:
        assert session.activate()
        error = next_event(events, lambda event: event.state is AppState.ERROR)
        assert error.message == str(failure)
        assert error.answer is None
    finally:
        session.stop()


def test_cancel_suppresses_late_result_and_closes_client():
    entered = Event()
    events = Queue()

    class Slow(Client):
        async def generate(self, **kwargs):
            self.generated_on = get_ident()
            entered.set()
            await asyncio.Future()

    client = Slow()
    session = DesktopSession(
        AppConfig(default_model="local"),
        capture=lambda: "text",
        publish=events.put,
        make_client=lambda *_: client,
    )
    session.start()
    try:
        assert session.activate()
        assert entered.wait(2)
        assert not session.activate()
    finally:
        session.stop()
    assert not session.activate()
    assert client.closed_on == client.generated_on
    assert all(event.state is not AppState.RESULT for event in list(events.queue))


@pytest.mark.asyncio
async def test_idle_expiry_resets_and_does_not_run_during_generation():
    class Timer:
        def __init__(self, callback):
            self.callback = callback
            self.cancelled = False

        def cancel(self):
            self.cancelled = True

    timers = []
    events = []
    client = Client()

    def schedule(seconds, callback):
        assert seconds == 45
        handle = Timer(callback)
        timers.append(handle)
        return handle

    config = AppConfig(default_model="local", auto_load_model=True, idle_unload_seconds=45)
    session = DesktopSession(
        config,
        capture=lambda: "text",
        publish=events.append,
        make_client=lambda *_: client,
        schedule_idle=schedule,
    )
    await session._startup_load()
    first = timers[-1]
    assert client.loaded == ["local"]
    await session._generate(None)
    second = timers[-1]
    assert first.cancelled
    await session._expire(first, "local")
    assert not client.unloaded
    await session._expire(second, "local")
    await session._expire(second, "local")
    assert client.unloaded == ["local"]
    await session._generate(None)
    assert len(client.generated) == 2
    assert client.generated[-1]["options"].keep_alive == "45s"
    await session._cleanup()
    assert timers[-1].cancelled


@pytest.mark.asyncio
async def test_stale_timer_cannot_unload_while_generation_holds_model_lock():
    entered = asyncio.Event()
    release = asyncio.Event()

    class Slow(Client):
        async def generate(self, **kwargs):
            entered.set()
            await release.wait()
            return await super().generate(**kwargs)

    events = []
    client = Slow()
    config = AppConfig(default_model="local", auto_load_model=True)
    session = DesktopSession(
        config, capture=lambda: "text", publish=events.append, make_client=lambda *_: client
    )
    try:
        await session._startup_load()
        expired = session._idle
        assert expired is not None
        generation = asyncio.create_task(session._generate(None))
        await asyncio.wait_for(entered.wait(), 1)
        expiration = asyncio.create_task(session._expire(expired, "local"))
        await asyncio.sleep(0)
        assert not expiration.done()
        assert client.unloaded == []
        release.set()
        await generation
        await expiration
        assert client.unloaded == []
    finally:
        await session._cleanup()


@pytest.mark.asyncio
async def test_failed_unload_remains_unknown_during_switch_and_successful_retry_clears_it():
    events = []

    class Intermittent(Client):
        fail = True

        async def unload_model(self, model):
            if self.fail:
                raise OllamaUnavailableError("Private raw backend exception")
            await super().unload_model(model)

    client = Intermittent()
    session = DesktopSession(
        AppConfig(default_model="local"),
        capture=lambda: "text",
        publish=events.append,
        make_client=lambda *_: client,
    )
    try:
        await session._generate(None)
        old_timer = session._idle
        await session._expire(old_timer, "local")
        assert session._model == "local"
        assert session._uncertain_models == {"local"}
        assert "may still be loaded" in events[-1].message
        client.loaded = ["local:latest"]
        session.config = replace(session.config, default_model="new")
        await session._generate(None)
        assert session._model == "new"
        assert session._uncertain_models == {"local"}
        assert "may still be loaded" in events[-1].message

        client.fail = False
        await session._expire(old_timer, "local")
        assert client.unloaded == []
        await session._unload("local")
        assert session._model == "new"
        assert session._uncertain_models == set()
        assert client.unloaded == ["local"]
    finally:
        await session._cleanup()


def test_settings_save_failure_keeps_current_config():
    session = DesktopSession(AppConfig(), capture=lambda: "text", publish=lambda _: None)
    session.start()

    def fail(_):
        raise ConfigError("Cannot save.")

    try:
        with pytest.raises(ConfigError, match="Cannot save"):
            session.apply_settings(replace(session.config, default_model="new"), fail)
        assert not session.config.default_model
    finally:
        session.stop()
