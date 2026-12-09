"""Single-use approval and bounded text reading, independent of the desktop UI."""

from __future__ import annotations

import logging
import ntpath
import posixpath
from dataclasses import dataclass, field
from enum import StrEnum
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING, Protocol
from uuid import uuid4

from oslayer.utils.logging import log_event

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

MAX_FILE_BYTES = 8_192
APPROVAL_SECONDS = 60
EXECUTION_SECONDS = 5
_LOG = logging.getLogger(__name__)


class FileReadCode(StrEnum):
    SUCCESS = "success"
    BUSY = "busy"
    INVALID_REQUEST = "invalid_request"
    DENIED = "denied"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    TIMED_OUT = "timed_out"
    UNSUPPORTED_TARGET = "unsupported_target"
    TARGET_CHANGED = "target_changed"
    NOT_FOUND = "not_found"
    ACCESS_DENIED = "access_denied"
    FILE_IN_USE = "file_in_use"
    FILE_TOO_LARGE = "file_too_large"
    INVALID_UTF8 = "invalid_utf8"
    FOLDER_PERMISSION_UNAVAILABLE = "folder_permission_unavailable"
    FOLDER_PERMISSION_REVOKED = "folder_permission_revoked"
    READ_FAILED = "read_failed"


_MESSAGES = {
    FileReadCode.SUCCESS: "File read successfully.",
    FileReadCode.BUSY: "Finish or cancel the current file request first.",
    FileReadCode.INVALID_REQUEST: "This file request is no longer active. Select the file again.",
    FileReadCode.DENIED: "File access was denied. No file text was read.",
    FileReadCode.CANCELLED: "File read cancelled.",
    FileReadCode.EXPIRED: "Approval expired. Select the file again.",
    FileReadCode.TIMED_OUT: "The file read timed out. Select the file to try again.",
    FileReadCode.UNSUPPORTED_TARGET: "Select a regular .txt file on a local fixed drive.",
    FileReadCode.TARGET_CHANGED: "The file changed. Select it again before allowing access.",
    FileReadCode.NOT_FOUND: "The file is no longer available. Select it again.",
    FileReadCode.ACCESS_DENIED: "Windows denied access. Check your file permissions.",
    FileReadCode.FILE_IN_USE: "Another app is using the file. Close it there and try again.",
    FileReadCode.FILE_TOO_LARGE: "The file exceeds the 8 KiB limit. Select a smaller text file.",
    FileReadCode.INVALID_UTF8: "The file is not valid UTF-8. Select a UTF-8 text file.",
    FileReadCode.FOLDER_PERMISSION_UNAVAILABLE: "This folder cannot be verified for permission.",
    FileReadCode.FOLDER_PERMISSION_REVOKED: "Folder permission changed. Select the file again.",
    FileReadCode.READ_FAILED: "Could not read the file. Select it again to retry.",
}


class FileReadError(RuntimeError):
    """An adapter failure that can be reported without exposing paths or file text."""

    def __init__(self, code: FileReadCode) -> None:
        self.code = code
        super().__init__(_MESSAGES[code])


@dataclass(frozen=True, slots=True)
class FileTarget:
    path: str = field(repr=False)
    volume_id: int
    file_id: bytes = field(repr=False)
    size: int
    last_write_time: int
    parent_ids: tuple[bytes, ...] = field(default=(), repr=False)


@dataclass(frozen=True, slots=True)
class FileReadPreview:
    request_id: str
    path: str = field(repr=False)
    deadline: float
    folder: str | None = field(default=None, repr=False)
    folder_grant_id: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class FileReadResult:
    code: FileReadCode
    message: str
    text: str | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class OpenFile:
    """A snapshot and byte reader for the same open handle."""

    target: FileTarget
    read: Callable[[int], bytes] = field(repr=False)


class FileAdapter(Protocol):
    def inspect(self, path: str) -> FileTarget: ...

    def open_read(self, path: str) -> AbstractContextManager[OpenFile]: ...


@dataclass(frozen=True, slots=True)
class _FolderScope:
    path: str = field(repr=False)
    volume_id: int
    parent_ids: tuple[bytes, ...] = field(repr=False)

    @classmethod
    def from_target(cls, target: FileTarget) -> _FolderScope | None:
        if not target.parent_ids or not all(target.parent_ids):
            return None
        # Adapter snapshots contain either a Windows drive path or a POSIX path.
        split = posixpath if target.path.startswith("/") else ntpath
        return cls(split.dirname(target.path), target.volume_id, target.parent_ids)


@dataclass(frozen=True, slots=True)
class _FolderGrant:
    id: str
    scope: _FolderScope


@dataclass(slots=True)
class _Request:
    request_id: str
    target: FileTarget | None = None
    approval_deadline: float | None = None
    execution_deadline: float | None = None
    read_started: bool = False
    cancelled: bool = False
    folder: _FolderScope | None = None
    create_folder_grant: bool = False
    folder_grant_id: str | None = None


class FileReadService:
    """Reserve one file request and allow its content to be read at most once."""

    def __init__(self, adapter: FileAdapter, *, clock: Callable[[], float] = monotonic) -> None:
        self._adapter = adapter
        self._clock = clock
        self._lock = Lock()
        self._active: _Request | None = None
        self._folder_grants: dict[str, _FolderGrant] = {}

    def folder_permissions(self) -> tuple[str, ...]:
        """Return the paths currently granted for this app session."""
        with self._lock:
            return tuple(sorted(self._folder_grants))

    def revoke_folder(self, path: str) -> bool:
        with self._lock:
            revoked = self._folder_grants.pop(path, None) is not None
        if revoked:
            log_event(_LOG, logging.INFO, "file_read_folder_permission_revoked")
        return revoked

    def prepare(self, path: str) -> FileReadPreview | FileReadResult:
        with self._lock:
            expired = self._expire_pending()
            request = None
            if self._active is None:
                request = self._active = _Request(uuid4().hex)
        if expired:
            self._result(FileReadCode.EXPIRED)
        if request is None:
            return self._result(FileReadCode.BUSY)

        try:
            target = self._adapter.inspect(path)
            if target.size > MAX_FILE_BYTES:
                raise FileReadError(FileReadCode.FILE_TOO_LARGE)
        except FileReadError as exc:
            return self._finish(request, exc.code)
        except Exception:
            return self._finish(request, FileReadCode.READ_FAILED)

        with self._lock:
            request.target = target
            folder = request.folder = _FolderScope.from_target(target)
            grant = self._folder_grants.get(folder.path) if folder is not None else None
            if grant is not None and grant.scope != folder:
                # An observed replacement invalidates the old folder grant.
                del self._folder_grants[grant.scope.path]
                grant = None
            deadline = request.approval_deadline = self._clock() + APPROVAL_SECONDS
        log_event(_LOG, logging.INFO, "file_read_preview_ready")
        return FileReadPreview(
            request.request_id,
            target.path,
            deadline,
            folder.path if folder else None,
            grant.id if grant else None,
        )

    def allow_once(
        self, request_id: str, *, started: Callable[[float], None] | None = None
    ) -> FileReadResult:
        return self._allow(request_id, started=started)

    def allow_folder(
        self, request_id: str, *, started: Callable[[float], None] | None = None
    ) -> FileReadResult:
        return self._allow(request_id, create_folder_grant=True, started=started)

    def use_folder_permission(
        self, request_id: str, grant_id: str, *, started: Callable[[float], None] | None = None
    ) -> FileReadResult:
        return self._allow(request_id, grant_id=grant_id, started=started)

    def _allow(
        self,
        request_id: str,
        *,
        create_folder_grant: bool = False,
        grant_id: str | None = None,
        started: Callable[[float], None] | None = None,
    ) -> FileReadResult:
        with self._lock:
            request, code = self._pending(request_id)
            if request is not None:
                request.create_folder_grant = create_folder_grant
                request.folder_grant_id = grant_id
                # Consume the grant before opening a content handle. Concurrent
                # callers cannot repeat the read, even if the first one fails.
                deadline = request.execution_deadline = self._clock() + EXECUTION_SECONDS
        if request is None:
            return self._result(code)

        try:
            if create_folder_grant and request.folder is None:
                raise FileReadError(FileReadCode.FOLDER_PERMISSION_UNAVAILABLE)
            self._check_execution(request)
            if started is not None:
                started(deadline)
            text = self._read(request)
        except FileReadError as exc:
            return self._finish(request, exc.code)
        except UnicodeDecodeError:
            return self._finish(request, FileReadCode.INVALID_UTF8)
        except Exception:
            return self._finish(request, FileReadCode.READ_FAILED)
        return self._finish(request, FileReadCode.SUCCESS, text)

    def deny(self, request_id: str) -> FileReadResult:
        with self._lock:
            request, code = self._pending(request_id)
            if request is not None:
                self._active = None
                code = FileReadCode.DENIED
        return self._result(code)

    def cancel(self, request_id: str) -> FileReadResult:
        with self._lock:
            active = self._active
            if (
                active is not None
                and active.request_id == request_id
                and active.execution_deadline is not None
            ):
                code = self._execution_outcome(active) or FileReadCode.CANCELLED
                if code is FileReadCode.CANCELLED:
                    active.cancelled = True
                # Keep the slot until the worker returns and closes its handle.
                message = _MESSAGES[code]
                if code is FileReadCode.CANCELLED and active.read_started:
                    message = "Cancellation requested. Any text from the active read is discarded."
                return FileReadResult(code, message)
            request, code = self._pending(request_id)
            if request is not None:
                self._active = None
                code = FileReadCode.CANCELLED
        return self._result(code)

    def _pending(self, request_id: str) -> tuple[_Request | None, FileReadCode]:
        """Look up an undecided request while the caller holds the lock."""
        active = self._active
        if (
            active is None
            or active.request_id != request_id
            or active.execution_deadline is not None
        ):
            return None, FileReadCode.INVALID_REQUEST
        if active.approval_deadline is None:
            return None, FileReadCode.INVALID_REQUEST
        if self._expire_pending():
            return None, FileReadCode.EXPIRED
        return active, FileReadCode.SUCCESS

    def _expire_pending(self) -> bool:
        active = self._active
        if (
            active is not None
            and active.execution_deadline is None
            and active.approval_deadline is not None
            and self._clock() >= active.approval_deadline
        ):
            self._active = None
            return True
        return False

    def _read(self, request: _Request) -> str:
        target = request.target
        if target is None:
            raise FileReadError(FileReadCode.INVALID_REQUEST)
        self._check_execution(request)
        with self._adapter.open_read(target.path) as opened:
            if opened.target != target:
                raise FileReadError(FileReadCode.TARGET_CHANGED)
            # This locked check is the start of the read. Cancellation that
            # wins before it prevents I/O. Later cancellation discards the result.
            self._check_execution(request, start_read=True)
            body = opened.read(MAX_FILE_BYTES + 1)
            self._check_execution(request)
        if len(body) > MAX_FILE_BYTES:
            raise FileReadError(FileReadCode.FILE_TOO_LARGE)
        if len(body) != target.size:
            raise FileReadError(FileReadCode.TARGET_CHANGED)
        return body.decode("utf-8-sig", errors="strict")

    def _check_execution(self, request: _Request, *, start_read: bool = False) -> None:
        granted = False
        with self._lock:
            code = self._execution_outcome(request)
            if code is None and start_read:
                request.read_started = True
                folder = request.folder
                if request.create_folder_grant and folder is not None:
                    grant = _FolderGrant(uuid4().hex, folder)
                    self._folder_grants[folder.path] = grant
                    request.folder_grant_id = grant.id
                    granted = True
        if granted:
            log_event(_LOG, logging.INFO, "file_read_folder_permission_granted")
        if code is not None:
            raise FileReadError(code)

    def _execution_outcome(self, request: _Request) -> FileReadCode | None:
        if request.cancelled:
            return FileReadCode.CANCELLED
        if request.execution_deadline is not None and self._clock() >= request.execution_deadline:
            return FileReadCode.TIMED_OUT
        if request.folder_grant_id is not None:
            grant = (
                self._folder_grants.get(request.folder.path) if request.folder is not None else None
            )
            if (
                grant is None
                or grant.id != request.folder_grant_id
                or grant.scope != request.folder
            ):
                return FileReadCode.FOLDER_PERMISSION_REVOKED
        return None

    def _finish(
        self, request: _Request, code: FileReadCode, text: str | None = None
    ) -> FileReadResult:
        with self._lock:
            code = self._execution_outcome(request) or code
            self._active = None
        return self._result(code, text if code is FileReadCode.SUCCESS else None)

    @staticmethod
    def _result(code: FileReadCode, text: str | None = None) -> FileReadResult:
        level = (
            logging.WARNING
            if code in {FileReadCode.READ_FAILED, FileReadCode.TIMED_OUT}
            else logging.INFO
        )
        log_event(_LOG, level, "file_read_outcome", outcome=code.value)
        return FileReadResult(code, _MESSAGES[code], text)
