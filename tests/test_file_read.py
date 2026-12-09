import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from threading import Event

import pytest

from oslayer.core.file_read import (
    APPROVAL_SECONDS,
    EXECUTION_SECONDS,
    MAX_FILE_BYTES,
    FileReadCode,
    FileReadError,
    FileReadPreview,
    FileReadService,
    FileTarget,
    OpenFile,
)

PATH = r"C:\Sensitive\chosen.txt"
FOLDER = r"C:\Sensitive"


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class FileAdapter:
    def __init__(self, body=b"private file text"):
        self.body = body
        self.target = FileTarget(PATH, 1, b"file-id", len(body), 123)
        self.metadata_checks = []
        self.opened = []
        self.closed = 0
        self.reads = []
        self.on_inspect = lambda: None
        self.on_open = lambda: None
        self.on_read = lambda: None
        self.on_close = lambda: None

    def inspect(self, path):
        self.metadata_checks.append(path)
        self.on_inspect()
        return self.target

    @contextmanager
    def open_read(self, path):
        self.opened.append(path)
        try:
            self.on_open()
            yield OpenFile(self.target, self.read)
        finally:
            self.closed += 1
            self.on_close()

    def read(self, limit):
        self.reads.append(limit)
        self.on_read()
        return self.body[:limit]


def preview(service):
    result = service.prepare(PATH)
    assert isinstance(result, FileReadPreview)
    assert result.path == PATH
    return result


def test_prepare_reads_only_metadata_and_allow_reads_once_without_logging_content(caplog):
    adapter = FileAdapter()
    service = FileReadService(adapter)
    with caplog.at_level(logging.INFO):
        request = preview(service)
        assert adapter.metadata_checks == [PATH]
        assert adapter.opened == adapter.reads == []
        result = service.allow_once(request.request_id)
        assert service.allow_once(request.request_id).code is FileReadCode.INVALID_REQUEST

    assert result.code is FileReadCode.SUCCESS
    assert result.message == "File read successfully."
    assert result.text == adapter.body.decode()
    assert adapter.opened == [PATH]
    assert adapter.reads == [MAX_FILE_BYTES + 1]
    assert adapter.closed == 1
    assert "file_read_preview_ready" in caplog.text
    assert "outcome='success'" in caplog.text
    for private in (PATH, result.text):
        assert private not in repr(result)
        assert private not in repr(request)
        assert private not in caplog.text
        assert private not in result.message
    assert "Sensitive" not in caplog.text
    assert preview(service).request_id != request.request_id


@pytest.mark.parametrize(
    ("method", "advance", "code"),
    [
        ("deny", 0, FileReadCode.DENIED),
        ("cancel", 0, FileReadCode.CANCELLED),
        ("allow_once", APPROVAL_SECONDS, FileReadCode.EXPIRED),
        ("allow_once", APPROVAL_SECONDS + 1, FileReadCode.EXPIRED),
    ],
)
def test_terminal_approval_outcomes_release_slot_without_opening(method, advance, code):
    clock = Clock()
    adapter = FileAdapter()
    service = FileReadService(adapter, clock=clock)
    request = preview(service)
    clock.now += advance
    result = getattr(service, method)(request.request_id)
    assert result.code is code
    assert result.text is None
    assert adapter.opened == adapter.reads == []
    assert service.allow_once(request.request_id).code is FileReadCode.INVALID_REQUEST
    assert preview(service).request_id != request.request_id


def test_prepare_replaces_an_expired_request_and_unknown_ids_do_not_change_it():
    clock = Clock()
    adapter = FileAdapter()
    service = FileReadService(adapter, clock=clock)
    expired = preview(service)
    assert service.prepare(PATH).code is FileReadCode.BUSY
    clock.now += APPROVAL_SECONDS
    active = preview(service)
    for decide in (service.allow_once, service.deny, service.cancel):
        assert decide(expired.request_id).code is FileReadCode.INVALID_REQUEST
    assert adapter.opened == []
    assert service.allow_once(active.request_id).code is FileReadCode.SUCCESS


def test_approval_timer_starts_after_metadata_inspection():
    clock = Clock()
    adapter = FileAdapter()
    adapter.on_inspect = lambda: setattr(clock, "now", clock.now + 100)
    service = FileReadService(adapter, clock=clock)
    request = preview(service)
    assert request.deadline == clock.now + APPROVAL_SECONDS
    clock.now += APPROVAL_SECONDS - 0.001
    assert service.allow_once(request.request_id).code is FileReadCode.SUCCESS


@pytest.fixture
def folder_service():
    adapter = FileAdapter()
    adapter.target = replace(adapter.target, parent_ids=(b"volume-root", b"folder"))
    return FileReadService(adapter), adapter


def test_folder_grant_reuses_exact_parent_scope_and_is_session_only(folder_service):
    service, adapter = folder_service
    request = preview(service)
    assert request.folder == FOLDER and request.folder_grant_id is None
    assert service.allow_folder(request.request_id).code is FileReadCode.SUCCESS
    assert service.folder_permissions() == (FOLDER,)

    sibling = FOLDER + r"\sibling.txt"
    adapter.target = replace(adapter.target, path=sibling, file_id=b"sibling")
    request = service.prepare(sibling)
    assert request.folder_grant_id is not None
    assert service.use_folder_permission(request.request_id, request.folder_grant_id).text
    assert adapter.opened == [PATH, sibling]
    assert service.use_folder_permission(request.request_id, request.folder_grant_id).code is (
        FileReadCode.INVALID_REQUEST
    )
    assert FileReadService(adapter).prepare(sibling).folder_grant_id is None


@pytest.mark.parametrize(
    ("path", "volume", "parents"),
    [
        (r"C:\Sensitive\nested\file.txt", 1, (b"volume-root", b"folder", b"nested")),
        (r"C:\Sensitive2\file.txt", 1, (b"volume-root", b"folder")),
        (PATH, 2, (b"volume-root", b"folder")),
        (PATH, 1, (b"volume-root", b"replaced-folder")),
    ],
)
def test_existing_grant_cannot_read_outside_its_verified_scope(
    folder_service, path, volume, parents
):
    service, adapter = folder_service
    assert service.allow_folder(preview(service).request_id).code is FileReadCode.SUCCESS
    granted = preview(service)
    service.cancel(granted.request_id)
    adapter.target = replace(adapter.target, path=path, volume_id=volume, parent_ids=parents)
    changed = service.prepare(path)
    assert changed.folder_grant_id is None
    result = service.use_folder_permission(changed.request_id, granted.folder_grant_id)
    assert result.code is FileReadCode.FOLDER_PERMISSION_REVOKED and result.text is None
    assert adapter.opened == [PATH]
    assert len(adapter.reads) == 1


@pytest.mark.parametrize("when", ["before_open", "open", "read"])
def test_revocation_blocks_new_reads_and_discards_an_inflight_result(folder_service, when):
    service, adapter = folder_service
    assert service.allow_folder(preview(service).request_id).code is FileReadCode.SUCCESS
    request = preview(service)

    def revoke():
        assert service.revoke_folder(FOLDER)

    if when == "before_open":
        revoke()
    else:
        setattr(adapter, f"on_{when}", revoke)
    result = service.use_folder_permission(request.request_id, request.folder_grant_id)
    assert result.code is FileReadCode.FOLDER_PERMISSION_REVOKED and result.text is None
    assert len(adapter.reads) == (2 if when == "read" else 1)
    assert service.folder_permissions() == ()
    assert preview(service).folder_grant_id is None


def test_expired_unsupported_or_replaced_target_cannot_create_a_folder_grant(folder_service):
    unverified = FileAdapter()
    service = FileReadService(unverified)
    request = preview(service)
    assert request.folder is None
    assert (
        service.allow_folder(request.request_id).code is FileReadCode.FOLDER_PERMISSION_UNAVAILABLE
    )
    assert unverified.reads == []

    _, adapter = folder_service
    clock = Clock()
    service = FileReadService(adapter, clock=clock)
    request = preview(service)
    clock.now += APPROVAL_SECONDS
    assert service.allow_folder(request.request_id).code is FileReadCode.EXPIRED
    request = preview(service)
    adapter.target = replace(adapter.target, parent_ids=(b"volume-root", b"replacement"))
    assert service.allow_folder(request.request_id).code is FileReadCode.TARGET_CHANGED
    assert service.folder_permissions() == ()
    assert adapter.reads == []


def test_execution_notification_has_deadline_and_can_cancel_before_open():
    clock = Clock()
    adapter = FileAdapter()
    service = FileReadService(adapter, clock=clock)
    request = preview(service)

    def notify(deadline):
        assert deadline == clock.now + EXECUTION_SECONDS
        assert service.cancel(request.request_id).code is FileReadCode.CANCELLED

    result = service.allow_once(request.request_id, started=notify)
    assert result.code is FileReadCode.CANCELLED
    assert adapter.opened == adapter.reads == []


@pytest.mark.parametrize(
    "changed",
    [
        {"path": r"C:\Sensitive\redirected.txt"},
        {"volume_id": 2},
        {"file_id": b"replacement"},
        {"last_write_time": 999},
        {"size": 42},
    ],
)
def test_approved_snapshot_must_match_the_open_handle(changed):
    adapter = FileAdapter()
    service = FileReadService(adapter)
    request = preview(service)
    adapter.target = replace(adapter.target, **changed)
    result = service.allow_once(request.request_id)
    assert result.code is FileReadCode.TARGET_CHANGED
    assert result.text is None
    assert adapter.opened == [PATH]
    assert adapter.closed == 1
    assert adapter.reads == []
    assert service.allow_once(request.request_id).code is FileReadCode.INVALID_REQUEST
    assert isinstance(service.prepare(PATH), FileReadPreview)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"", ""),
        ("café 🌍".encode(), "café 🌍"),
        (b"\xef\xbb\xbfx", "x"),
        (b"x" * MAX_FILE_BYTES, "x" * MAX_FILE_BYTES),
    ],
)
def test_accepts_utf8_including_bom_and_size_boundary(body, expected):
    adapter = FileAdapter(body)
    service = FileReadService(adapter)
    result = service.allow_once(preview(service).request_id)
    assert result.code is FileReadCode.SUCCESS
    assert result.text == expected
    assert adapter.reads == [MAX_FILE_BYTES + 1]
    assert adapter.closed == 1


def test_known_oversized_file_never_opens_for_content():
    adapter = FileAdapter(b"x" * (MAX_FILE_BYTES + 1))
    service = FileReadService(adapter)
    assert service.prepare(PATH).code is FileReadCode.FILE_TOO_LARGE
    assert adapter.opened == adapter.reads == []
    adapter.target = replace(adapter.target, size=0)
    preview(service)


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (b"x" * (MAX_FILE_BYTES + 100), FileReadCode.FILE_TOO_LARGE),
        (b"private text\xff", FileReadCode.INVALID_UTF8),
        (b"short", FileReadCode.TARGET_CHANGED),
    ],
)
def test_bounded_read_reports_bad_content_without_partial_text(body, code):
    adapter = FileAdapter(b"private text!")
    service = FileReadService(adapter)
    request = preview(service)
    adapter.body = body
    result = service.allow_once(request.request_id)
    assert result.code is code
    assert result.text is None
    assert adapter.reads == [MAX_FILE_BYTES + 1]
    assert adapter.closed == 1


@pytest.mark.parametrize("stage", ["inspect", "open", "read", "close"])
@pytest.mark.parametrize("typed", [True, False])
def test_adapter_errors_report_an_actionable_result_release_slot_and_keep_logs_private(
    stage, typed, monkeypatch, caplog
):
    adapter = FileAdapter()
    service = FileReadService(adapter)

    def fail():
        if typed:
            raise FileReadError(FileReadCode.ACCESS_DENIED)
        raise OSError(f"Private detail: {PATH}, {adapter.body!r}")

    method = f"on_{stage}"
    with caplog.at_level(logging.INFO), monkeypatch.context() as patch:
        patch.setattr(adapter, method, fail)
        if stage == "inspect":
            result = service.prepare(PATH)
        else:
            result = service.allow_once(preview(service).request_id)
    assert result.code is (FileReadCode.ACCESS_DENIED if typed else FileReadCode.READ_FAILED)
    assert result.message and result.text is None
    assert adapter.closed == (0 if stage == "inspect" else 1)
    assert PATH not in caplog.text
    assert adapter.body.decode() not in caplog.text
    preview(service)


def test_prepare_reserves_the_slot_while_metadata_is_being_checked():
    adapter = FileAdapter()
    service = FileReadService(adapter)
    started = Event()
    resume = Event()

    def pause():
        started.set()
        assert resume.wait(3)

    adapter.on_inspect = pause
    with ThreadPoolExecutor() as pool:
        preparing = pool.submit(service.prepare, PATH)
        try:
            assert started.wait(3)
            assert service.prepare(PATH).code is FileReadCode.BUSY
        finally:
            resume.set()
        assert isinstance(preparing.result(timeout=3), FileReadPreview)
    assert adapter.metadata_checks == [PATH]


@pytest.mark.parametrize("stage", ["open", "read"])
@pytest.mark.parametrize("interrupt", [None, "cancel", "timeout"])
def test_concurrent_decisions_admit_one_read_and_late_results_are_discarded(stage, interrupt):
    clock = Clock()
    adapter = FileAdapter()
    service = FileReadService(adapter, clock=clock)
    request = preview(service)
    started = Event()
    resume = Event()

    def pause():
        started.set()
        assert resume.wait(3)

    setattr(adapter, f"on_{stage}", pause)
    with ThreadPoolExecutor() as pool:
        approved = pool.submit(service.allow_once, request.request_id)
        try:
            assert started.wait(3)
            assert service.allow_once(request.request_id).code is FileReadCode.INVALID_REQUEST
            assert service.deny(request.request_id).code is FileReadCode.INVALID_REQUEST
            assert service.prepare(PATH).code is FileReadCode.BUSY
            if interrupt == "cancel":
                assert service.cancel(request.request_id).code is FileReadCode.CANCELLED
            if interrupt == "timeout":
                clock.now += EXECUTION_SECONDS
                assert service.cancel(request.request_id).code is FileReadCode.TIMED_OUT
            assert service.prepare(PATH).code is FileReadCode.BUSY
        finally:
            resume.set()
        result = approved.result(timeout=3)
    expected = {
        None: FileReadCode.SUCCESS,
        "cancel": FileReadCode.CANCELLED,
        "timeout": FileReadCode.TIMED_OUT,
    }
    assert result.code is expected[interrupt]
    assert (result.text is not None) == (interrupt is None)
    assert len(adapter.reads) == (1 if stage == "read" or interrupt is None else 0)
    assert adapter.closed == 1
    assert preview(service).request_id != request.request_id
