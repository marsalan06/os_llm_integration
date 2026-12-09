"""Inspect and read an approved Windows file using the same verified handle."""

from __future__ import annotations

import ctypes
import ntpath
import re
import sys
from contextlib import ExitStack, contextmanager
from ctypes import wintypes
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Protocol

from oslayer.core.file_read import FileReadCode, FileReadError, FileTarget, OpenFile

if TYPE_CHECKING:
    from collections.abc import Iterator

_DRIVE_FIXED = 3
_FILE_TYPE_DISK = 1
_FILE_ATTRIBUTE_DIRECTORY = 0x10
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_FILE_READ_ATTRIBUTES = 0x80
_FILE_TRAVERSE = 0x20
_SYNCHRONIZE = 0x00100000
_GENERIC_READ = 0x80000000
_FILE_SHARE_READ = 1
_FILE_SHARE_WRITE = 2
_OPEN_EXISTING = 3
_NT_FILE_OPEN = 1
_FILE_SYNCHRONOUS_IO_NONALERT = 0x20
_OBJ_CASE_INSENSITIVE = 0x40
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_FILE_BASIC_INFO = 0
_FILE_ID_INFO = 18
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_EXTENDED_PREFIX = "\\\\?\\"
_VOLUME_GUID = re.compile(
    re.escape(_EXTENDED_PREFIX + "Volume{") + r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}\\",
    re.IGNORECASE | re.ASCII,
)
_DEVICE_NAMES = {
    "AUX",
    "CON",
    "CONIN$",
    "CONOUT$",
    "NUL",
    "PRN",
    *(f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "0123456789¹²³"),
}


@dataclass(frozen=True, slots=True)
class _FileInfo:
    attributes: int
    volume_id: int
    file_id: bytes
    size: int
    last_write_time: int


class _FileApi(Protocol):
    def drive_type(self, root: str) -> int: ...

    def volume_root(self, drive: str) -> str: ...

    def open_root(self, volume: str) -> int: ...

    def open_child(
        self, parent: int, name: str, *, metadata_only: bool, directory: bool
    ) -> int: ...

    def close(self, handle: int) -> None: ...

    def file_type(self, handle: int) -> int: ...

    def file_info(self, handle: int) -> _FileInfo: ...

    def final_path(self, handle: int, *, guid: bool = False) -> str: ...

    def read(self, handle: int, limit: int) -> bytes: ...


class WindowsFileAdapter:
    """Read only regular local text files with verifiable Windows file IDs."""

    def __init__(self, api: _FileApi | None = None) -> None:
        self._api = api if api is not None else _Win32FileApi()

    def inspect(self, path: str) -> FileTarget:
        with self._open(path, metadata_only=True) as (handle, volume_id, parent_ids):
            return self._inspect_handle(handle, volume_id, parent_ids)

    @contextmanager
    def open_read(self, path: str) -> Iterator[OpenFile]:
        with self._open(path, metadata_only=False) as (handle, volume_id, parent_ids):
            target = self._inspect_handle(handle, volume_id, parent_ids)
            yield OpenFile(target, partial(self._api.read, handle))

    @contextmanager
    def _open(
        self, path: str, *, metadata_only: bool
    ) -> Iterator[tuple[int, int, tuple[bytes, ...]]]:
        path = self._local_text_path(path)
        volume = self._api.volume_root(path[:3])
        if not _VOLUME_GUID.fullmatch(volume):
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        *directories, filename = path[3:].split("\\")
        with ExitStack() as handles:
            parent = self._api.open_root(volume)
            handles.callback(self._api.close, parent)
            root = self._inspect_directory(parent)
            parent_ids = [root.file_id]
            if self._api.final_path(parent, guid=True).rstrip("\\").casefold() != (
                volume.rstrip("\\").casefold()
            ):
                raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
            # Retain each directory handle while its children are in use. An
            # untrusted component must pass validation before the next open.
            for name in directories:
                parent = self._api.open_child(parent, name, metadata_only=True, directory=True)
                handles.callback(self._api.close, parent)
                directory = self._inspect_directory(parent)
                if directory.volume_id != root.volume_id:
                    raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
                parent_ids.append(directory.file_id)
            handle = self._api.open_child(
                parent, filename, metadata_only=metadata_only, directory=False
            )
            handles.callback(self._api.close, handle)
            yield handle, root.volume_id, tuple(parent_ids)

    def _info(self, handle: int) -> _FileInfo:
        if self._api.file_type(handle) != _FILE_TYPE_DISK:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        info = self._api.file_info(handle)
        if info.attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        if len(info.file_id) != 16 or not any(info.file_id) or info.size < 0:
            raise FileReadError(FileReadCode.READ_FAILED)
        return info

    def _inspect_directory(self, handle: int) -> _FileInfo:
        info = self._info(handle)
        if not info.attributes & _FILE_ATTRIBUTE_DIRECTORY:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        return info

    def _inspect_handle(
        self, handle: int, volume_id: int, parent_ids: tuple[bytes, ...]
    ) -> FileTarget:
        info = self._info(handle)
        if info.attributes & _FILE_ATTRIBUTE_DIRECTORY or info.volume_id != volume_id:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        # Only drop the namespace prefix from a path returned by Windows.
        # If it resolves to a UNC path, the drive-letter check still rejects it.
        path = self._api.final_path(handle).removeprefix(_EXTENDED_PREFIX)
        path = self._local_text_path(path)
        return FileTarget(
            path, info.volume_id, info.file_id, info.size, info.last_write_time, parent_ids
        )

    def _local_text_path(self, path: str) -> str:
        path = path.replace("/", "\\")
        drive, tail = ntpath.splitdrive(path)
        if (
            len(drive) != 2
            or not drive[0].isascii()
            or not drive[0].isalpha()
            or drive[1] != ":"
            or not tail.startswith("\\")
            or ntpath.splitext(tail)[1].lower() != ".txt"
        ):
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        # Reject path aliases and device names before adding the internal
        # extended path prefix. Alternate streams also contain a colon here.
        for component in tail[1:].split("\\"):
            if (
                not component
                or component.endswith((" ", "."))
                or component.split(".", 1)[0].rstrip(" ").upper() in _DEVICE_NAMES
                or any(char in '<>:"|?*' or ord(char) < 32 for char in component)
            ):
                raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        if self._api.drive_type(drive + "\\") != _DRIVE_FIXED:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        return drive.upper() + tail


class _BasicInfo(ctypes.Structure):
    _fields_ = [
        ("creation_time", ctypes.c_int64),
        ("last_access_time", ctypes.c_int64),
        ("last_write_time", ctypes.c_int64),
        ("change_time", ctypes.c_int64),
        ("attributes", ctypes.c_uint32),
    ]


class _FileIdInfo(ctypes.Structure):
    _fields_ = [("volume_id", ctypes.c_uint64), ("file_id", ctypes.c_ubyte * 16)]


class _UnicodeString(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_uint16),
        ("maximum_length", ctypes.c_uint16),
        ("buffer", ctypes.c_void_p),
    ]


class _ObjectAttributes(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_uint32),
        ("root_directory", wintypes.HANDLE),
        ("object_name", ctypes.POINTER(_UnicodeString)),
        ("attributes", ctypes.c_uint32),
        ("security_descriptor", ctypes.c_void_p),
        ("security_quality", ctypes.c_void_p),
    ]


class _IoStatusBlock(ctypes.Structure):
    # The native first field is a union of NTSTATUS and a pointer.
    _fields_ = [("status_or_pointer", ctypes.c_void_p), ("information", ctypes.c_size_t)]


def _native_error(error: int | None = None) -> FileReadError:
    codes = {
        2: FileReadCode.NOT_FOUND,  # ERROR_FILE_NOT_FOUND
        3: FileReadCode.NOT_FOUND,  # ERROR_PATH_NOT_FOUND
        5: FileReadCode.ACCESS_DENIED,
        32: FileReadCode.FILE_IN_USE,  # ERROR_SHARING_VIOLATION
        33: FileReadCode.FILE_IN_USE,  # ERROR_LOCK_VIOLATION
    }
    return FileReadError(
        codes.get(ctypes.get_last_error() if error is None else error, FileReadCode.READ_FAILED)
    )


class _Win32FileApi:
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        try:
            self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self._ntdll = ctypes.WinDLL("ntdll")
            self._bind()
        except (AttributeError, OSError) as exc:
            raise FileReadError(FileReadCode.READ_FAILED) from exc

    def _bind(self) -> None:
        handle, dword, pointer = wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p
        for name, argtypes, restype in (
            ("GetDriveTypeW", (wintypes.LPCWSTR,), wintypes.UINT),
            (
                "GetVolumeNameForVolumeMountPointW",
                (wintypes.LPCWSTR, wintypes.LPWSTR, dword),
                wintypes.BOOL,
            ),
            (
                "CreateFileW",
                (wintypes.LPCWSTR, dword, dword, pointer, dword, dword, handle),
                handle,
            ),
            ("CloseHandle", (handle,), wintypes.BOOL),
            ("GetFileType", (handle,), dword),
            ("GetFileInformationByHandleEx", (handle, ctypes.c_int, pointer, dword), wintypes.BOOL),
            ("GetFileSizeEx", (handle, ctypes.POINTER(ctypes.c_int64)), wintypes.BOOL),
            ("GetFinalPathNameByHandleW", (handle, wintypes.LPWSTR, dword, dword), dword),
            ("ReadFile", (handle, pointer, dword, ctypes.POINTER(dword), pointer), wintypes.BOOL),
        ):
            fn = getattr(self._kernel, name)
            fn.argtypes = argtypes
            fn.restype = restype
        self._ntdll.NtCreateFile.argtypes = (
            ctypes.POINTER(handle),
            dword,
            ctypes.POINTER(_ObjectAttributes),
            ctypes.POINTER(_IoStatusBlock),
            pointer,
            dword,
            dword,
            dword,
            dword,
            pointer,
            dword,
        )
        self._ntdll.NtCreateFile.restype = ctypes.c_int32
        self._ntdll.RtlNtStatusToDosError.argtypes = (ctypes.c_int32,)
        self._ntdll.RtlNtStatusToDosError.restype = dword

    def drive_type(self, root: str) -> int:
        return self._kernel.GetDriveTypeW(root)

    def volume_root(self, drive: str) -> str:
        # The trailing backslash makes the path 49 characters before NUL.
        root = ctypes.create_unicode_buffer(50)
        if not self._kernel.GetVolumeNameForVolumeMountPointW(drive, root, len(root)):
            raise _native_error()
        return root.value

    def open_root(self, volume: str) -> int:
        handle = self._kernel.CreateFileW(
            volume,
            _FILE_READ_ATTRIBUTES | _FILE_TRAVERSE,
            _FILE_SHARE_READ | _FILE_SHARE_WRITE,
            None,
            _OPEN_EXISTING,
            _FILE_FLAG_OPEN_REPARSE_POINT | _FILE_FLAG_BACKUP_SEMANTICS,
            None,
        )
        if handle is None or handle == _INVALID_HANDLE:
            raise _native_error()
        return handle

    def open_child(self, parent: int, name: str, *, metadata_only: bool, directory: bool) -> int:
        encoded = name.encode("utf-16-le", errors="surrogatepass")
        if len(encoded) > 65_532:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        buffer = ctypes.create_string_buffer(encoded, len(encoded) + 2)
        unicode_name = _UnicodeString(len(encoded), len(buffer), ctypes.addressof(buffer))
        attributes = _ObjectAttributes(
            ctypes.sizeof(_ObjectAttributes),
            parent,
            ctypes.pointer(unicode_name),
            _OBJ_CASE_INSENSITIVE,
            None,
            None,
        )
        access = _SYNCHRONIZE | (_FILE_READ_ATTRIBUTES if metadata_only else _GENERIC_READ)
        sharing = _FILE_SHARE_READ
        if directory:
            access |= _FILE_TRAVERSE
            sharing |= _FILE_SHARE_WRITE
        handle = wintypes.HANDLE()
        status = self._ntdll.NtCreateFile(
            ctypes.byref(handle),
            access,
            ctypes.byref(attributes),
            ctypes.byref(_IoStatusBlock()),
            None,
            0,
            sharing,
            _NT_FILE_OPEN,
            _FILE_FLAG_OPEN_REPARSE_POINT | _FILE_SYNCHRONOUS_IO_NONALERT,
            None,
            0,
        )
        if status < 0:
            raise _native_error(self._ntdll.RtlNtStatusToDosError(status))
        if handle.value is None or handle.value == _INVALID_HANDLE:
            raise FileReadError(FileReadCode.READ_FAILED)
        return handle.value

    def close(self, handle: int) -> None:
        if not self._kernel.CloseHandle(handle):
            raise _native_error()

    def file_type(self, handle: int) -> int:
        return self._kernel.GetFileType(handle)

    def file_info(self, handle: int) -> _FileInfo:
        basic = _BasicInfo()
        get_info = self._kernel.GetFileInformationByHandleEx
        if not get_info(handle, _FILE_BASIC_INFO, ctypes.byref(basic), ctypes.sizeof(basic)):
            raise _native_error()
        if basic.attributes & _FILE_ATTRIBUTE_REPARSE_POINT:
            raise FileReadError(FileReadCode.UNSUPPORTED_TARGET)
        file_id = _FileIdInfo()
        if not get_info(handle, _FILE_ID_INFO, ctypes.byref(file_id), ctypes.sizeof(file_id)):
            raise _native_error()
        size = ctypes.c_int64()
        if not basic.attributes & _FILE_ATTRIBUTE_DIRECTORY and not self._kernel.GetFileSizeEx(
            handle, ctypes.byref(size)
        ):
            raise _native_error()
        return _FileInfo(
            basic.attributes,
            file_id.volume_id,
            bytes(file_id.file_id),
            size.value,
            basic.last_write_time,
        )

    def final_path(self, handle: int, *, guid: bool = False) -> str:
        get_path = self._kernel.GetFinalPathNameByHandleW
        flags = 1 if guid else 0  # VOLUME_NAME_GUID or VOLUME_NAME_DOS
        capacity = get_path(handle, None, 0, flags)
        if not capacity:
            raise _native_error()
        buffer = ctypes.create_unicode_buffer(capacity)
        written = get_path(handle, buffer, capacity, flags)
        if not written:
            raise _native_error()
        if written >= capacity:
            raise FileReadError(FileReadCode.TARGET_CHANGED)
        return buffer.value

    def read(self, handle: int, limit: int) -> bytes:
        buffer = ctypes.create_string_buffer(limit)
        count = wintypes.DWORD()
        if not self._kernel.ReadFile(handle, buffer, limit, ctypes.byref(count), None):
            raise _native_error()
        return buffer.raw[: count.value]
