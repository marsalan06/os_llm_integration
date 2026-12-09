"""Own the picker, approval, and file I/O lifetime for a desktop request."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock, Thread
from time import time
from typing import Literal
from uuid import uuid4

from oslayer.core.action_history import ActionEntry
from oslayer.core.file_read import (
    FileReadCode,
    FileReadPreview,
    FileReadResult,
    FileReadService,
)


@dataclass(frozen=True, slots=True)
class FileReadEvent:
    token: int
    kind: Literal["preview", "reading", "result", "cancelling"]
    preview: FileReadPreview | None = None
    deadline: float | None = None
    result: FileReadResult | None = field(default=None, repr=False)
    reused_folder_grant: bool = False


@dataclass(slots=True)
class _Selection:
    token: int
    request_id: str = field(default_factory=lambda: uuid4().hex)
    target: str = field(default="", repr=False)
    approval: str = "none"
    approval_source: str = "none"
    stage: Literal["picker", "preparing", "approval", "reading"] = "picker"
    preview: FileReadPreview | None = None
    cancelled: bool = False


class DesktopFileRead:
    def __init__(
        self,
        service: FileReadService,
        publish: Callable[[FileReadEvent], None],
        *,
        record: Callable[[int, ActionEntry], None] | None = None,
    ) -> None:
        self._service = service
        self._publish = publish
        self._record = record
        self._lock = Lock()
        self._selection: _Selection | None = None
        self._next_token = 0
        self._stopped = False

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._selection is not None

    def begin(self) -> int | None:
        with self._lock:
            if self._selection is not None or self._stopped:
                return None
            self._next_token += 1
            self._selection = _Selection(self._next_token)
            return self._next_token

    def selected(self, token: int, path: str) -> None:
        if not path:
            self.cancel(token)
            return
        with self._lock:
            selection = self._matching(token)
            if selection is None or selection.stage != "picker":
                return
            selection.stage = "preparing"
            selection.target = path
            self._start_worker(selection, lambda: self._prepare(selection, path))

    def decide(self, token: int, *, allow: bool, folder: bool = False) -> None:
        with self._lock:
            selection = self._matching(token)
            if selection is None or selection.stage != "approval" or selection.preview is None:
                return
            request_id = selection.preview.request_id
            if allow:
                selection.stage = "reading"
                self._start_worker(
                    selection, lambda: self._read(selection, request_id, folder=folder)
                )
            else:
                result = self._service.deny(request_id)
                if result.code is FileReadCode.DENIED:
                    selection.approval = "deny"
                    selection.approval_source = "user"
                self._finish(selection, result)

    def cancel(self, token: int) -> None:
        with self._lock:
            selection = self._matching(token)
            if selection is not None:
                self._cancel(selection)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            if self._selection is not None and not self._selection.cancelled:
                self._cancel(self._selection)

    def _matching(self, token: int) -> _Selection | None:
        selection = self._selection
        if selection is not None and selection.token == token and not selection.cancelled:
            return selection
        return None

    def _cancel(self, selection: _Selection) -> None:
        selection.cancelled = True
        result = self._cancelled_result()
        if selection.preview is not None:
            result = self._service.cancel(selection.preview.request_id)
        if selection.stage in ("preparing", "reading"):
            self._emit(FileReadEvent(selection.token, "cancelling"))
        else:
            self._finish(selection, result)

    def _start_worker(self, selection: _Selection, work: Callable[[], None]) -> None:
        # Only the admitted selection can start I/O. It holds the slot until
        # the daemon returns, including after a cooperative cancellation.
        try:
            Thread(target=work, name="oslayer-file-read", daemon=True).start()
        except RuntimeError:
            if selection.preview is not None:
                self._service.cancel(selection.preview.request_id)
            self._finish(
                selection,
                FileReadResult(
                    FileReadCode.READ_FAILED, "Could not start the file operation. Try again."
                ),
            )

    def _prepare(self, selection: _Selection, path: str) -> None:
        result = self._service.prepare(path)
        grant_id = None
        with self._lock:
            if not isinstance(result, FileReadPreview):
                self._finish(selection, result)
            elif selection.cancelled:
                self._service.cancel(result.request_id)
                self._finish(selection, self._cancelled_result())
            else:
                selection.preview = result
                selection.target = result.path
                grant_id = result.folder_grant_id
                selection.stage = "reading" if grant_id is not None else "approval"
                self._emit(FileReadEvent(selection.token, "preview", preview=result))
        if grant_id is not None:
            self._read(selection, result.request_id, grant_id=grant_id)

    def _read(
        self,
        selection: _Selection,
        request_id: str,
        *,
        folder: bool = False,
        grant_id: str | None = None,
    ) -> None:
        def started(deadline: float) -> None:
            with self._lock:
                selection.approval = "allow_for_folder" if folder or grant_id else "allow_once"
                selection.approval_source = "folder_grant" if grant_id else "user"
                if not selection.cancelled:
                    self._emit(
                        FileReadEvent(
                            selection.token,
                            "reading",
                            deadline=deadline,
                            reused_folder_grant=grant_id is not None,
                        )
                    )

        if grant_id is not None:
            result = self._service.use_folder_permission(request_id, grant_id, started=started)
        elif folder:
            result = self._service.allow_folder(request_id, started=started)
        else:
            result = self._service.allow_once(request_id, started=started)
        with self._lock:
            self._finish(selection, result)

    def _finish(self, selection: _Selection, result: FileReadResult) -> None:
        self._selection = None
        if selection.cancelled and result.code not in (
            FileReadCode.EXPIRED,
            FileReadCode.TIMED_OUT,
        ):
            result = self._cancelled_result()
        self._emit(FileReadEvent(selection.token, "result", result=result))
        if self._record is not None and selection.target:
            self._record(
                selection.token,
                ActionEntry(
                    selection.request_id,
                    time(),
                    "read_file",
                    selection.target,
                    selection.approval,
                    selection.approval_source,
                    result.code.value,
                ),
            )

    def _emit(self, event: FileReadEvent) -> None:
        if not self._stopped:
            self._publish(event)

    @staticmethod
    def _cancelled_result() -> FileReadResult:
        return FileReadResult(FileReadCode.CANCELLED, "File read cancelled.")
