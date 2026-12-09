import ctypes
import sys
from ctypes import wintypes
from dataclasses import replace

import pytest

from oslayer.core.file_read import MAX_FILE_BYTES, FileReadCode, FileReadError, FileReadService
from oslayer.platform.windows import file_read as windows

PATH = r"C:\Documents\approved.TXT"
VOLUME = "\\\\?\\Volume{12345678-1234-1234-1234-123456789abc}\\"


class FileApi:
    def __init__(self):
        self.opens = []
        self.closes = []
        self.reads = []
        self.drive_checks = []
        self.info = windows._FileInfo(0, 2, b"\x01" * 16, 4, 8)
        self.directory_info = windows._FileInfo(0x10, 2, b"\x02" * 16, 0, 8)
        self.root_info = replace(self.directory_info, file_id=b"\x03" * 16)
        self.mapping = VOLUME
        self.root_path = VOLUME
        self.directory_destination = None
        self.handles = {}
        self.path = "\\\\?\\" + PATH
        self.kind = 1
        self.error = None
        self.read_error = None

    def drive_type(self, root):
        self.drive_checks.append(root)
        return 3 if root.upper() == "C:\\" else 4

    def volume_root(self, drive):
        assert drive == "C:\\"
        return self.mapping

    def open_root(self, volume):
        self.opens.append((volume,))
        handle = len(self.opens)
        self.handles[handle] = "root"
        return handle

    def open_child(self, parent, name, *, metadata_only, directory):
        assert parent in self.handles and parent not in self.closes
        assert all(separator not in name for separator in "\\/:")
        assert self.handles[parent] != "directory" or self.directory_destination is None
        self.opens.append((parent, name, metadata_only, directory))
        if self.error is not None and not directory:
            raise FileReadError(self.error)
        handle = len(self.opens)
        self.handles[handle] = "directory" if directory else "file"
        return handle

    def close(self, handle):
        self.closes.append(handle)

    def file_type(self, handle):
        return self.kind if self.handles[handle] == "file" else 1

    def file_info(self, handle):
        kind = self.handles[handle]
        if kind == "root":
            return self.root_info
        if kind == "directory":
            if self.directory_destination is not None:
                return replace(self.directory_info, attributes=0x410)
            return self.directory_info
        return self.info

    def final_path(self, handle, *, guid=False):
        assert guid == (self.handles[handle] == "root")
        return self.root_path if guid else self.path

    def read(self, handle, limit):
        self.reads.append((handle, limit))
        if self.read_error is not None:
            raise FileReadError(self.read_error)
        return b"text"


def test_resolved_path_is_previewed_and_approved_handle_is_the_only_one_read():
    api = FileApi()
    adapter = windows.WindowsFileAdapter(api)
    service = FileReadService(adapter)
    chosen_path = r"c:\documents\approved.txt"
    preview = service.prepare(chosen_path)
    assert preview.path == PATH
    assert api.opens == [(VOLUME,), (1, "documents", True, True), (2, "approved.txt", True, False)]
    assert api.closes == [3, 2, 1]
    assert api.reads == []

    result = service.allow_once(preview.request_id)
    assert result.code is FileReadCode.SUCCESS
    assert result.text == "text"
    assert api.opens[3:] == [
        (VOLUME,),
        (4, "Documents", True, True),
        (5, "approved.TXT", False, False),
    ]
    assert api.reads == [(6, MAX_FILE_BYTES + 1)]
    assert api.closes == [3, 2, 1, 6, 5, 4]


def test_nested_traversal_uses_the_immediate_parent_for_each_component():
    api = FileApi()
    path = r"C:\Documents\Nested\approved.TXT"
    api.path = "\\\\?\\" + path
    target = windows.WindowsFileAdapter(api).inspect(path)
    assert target.path == path
    assert api.opens == [
        (VOLUME,),
        (1, "Documents", True, True),
        (2, "Nested", True, True),
        (3, "approved.TXT", True, False),
    ]
    assert api.closes == [4, 3, 2, 1]


@pytest.mark.parametrize("destination", [r"C:\Other folder", r"\\server\share"])
@pytest.mark.parametrize("during_approval", [False, True])
def test_directory_link_stops_before_any_descendant_open(destination, during_approval):
    api = FileApi()
    service = FileReadService(windows.WindowsFileAdapter(api))
    if during_approval:
        preview = service.prepare(PATH)
    api.directory_destination = destination
    result = service.allow_once(preview.request_id) if during_approval else service.prepare(PATH)
    assert result.code is FileReadCode.UNSUPPORTED_TARGET
    assert api.opens[-1] == (4 if during_approval else 1, "Documents", True, True)
    assert api.closes == ([3, 2, 1, 5, 4] if during_approval else [2, 1])
    assert api.reads == []


@pytest.mark.parametrize("invalid", ["mapping", "redirected_root", "non_directory", "other_volume"])
def test_invalid_root_or_directory_ends_traversal_without_fallback(invalid):
    api = FileApi()
    if invalid == "mapping":
        api.mapping = r"\\server\share"
    elif invalid == "redirected_root":
        api.root_path = VOLUME.replace("12345678", "00000000")
    elif invalid == "non_directory":
        api.root_info = replace(api.root_info, attributes=0)
    else:
        api.directory_info = replace(api.directory_info, volume_id=999)
    result = FileReadService(windows.WindowsFileAdapter(api)).prepare(PATH)
    assert result.code is FileReadCode.UNSUPPORTED_TARGET
    assert len(api.opens) == {"mapping": 0, "other_volume": 2}.get(invalid, 1)
    assert api.closes == list(range(len(api.opens), 0, -1))
    assert api.reads == []


@pytest.mark.parametrize(
    "path",
    [
        "relative.txt",
        r"C:relative.txt",
        r"\relative.txt",
        r"\\server\share\file.txt",
        r"Z:\mapped.txt",
        r"\\.\C:\device.txt",
        r"\\?\C:\device.txt",
        r"C:\file.txt:stream.txt",
        r"C:\folder\..\file.txt",
        r"C:\nul.txt",
        r"C:\folder\COM¹.txt",
        r"C:\folder.\file.txt",
        r"C:\folder\file.csv",
        r"C:\folder\*.txt",
        "C:\\nul\x00name.txt",
    ],
)
def test_rejects_unsupported_input_paths_without_a_handle(path):
    api = FileApi()
    adapter = windows.WindowsFileAdapter(api)
    with pytest.raises(FileReadError, match=r"regular \.txt file") as exc:
        adapter.inspect(path)
    assert exc.value.code is FileReadCode.UNSUPPORTED_TARGET
    assert api.opens == api.closes == api.reads == []


@pytest.mark.parametrize(
    ("kind", "attributes", "path", "file_id", "code"),
    [
        (2, 0, PATH, b"\x01" * 16, FileReadCode.UNSUPPORTED_TARGET),
        (1, 0x10, PATH, b"\x01" * 16, FileReadCode.UNSUPPORTED_TARGET),
        (1, 0x400, PATH, b"\x01" * 16, FileReadCode.UNSUPPORTED_TARGET),
        (1, 0, r"\\?\UNC\server\share\file.txt", b"\x01" * 16, FileReadCode.UNSUPPORTED_TARGET),
        (1, 0, r"\\?\Z:\mapped.txt", b"\x01" * 16, FileReadCode.UNSUPPORTED_TARGET),
        (1, 0, PATH, b"\x00" * 16, FileReadCode.READ_FAILED),
    ],
)
def test_unsupported_open_handle_is_closed_without_content_read(
    kind, attributes, path, file_id, code
):
    api = FileApi()
    api.kind = kind
    api.info = replace(api.info, attributes=attributes, file_id=file_id)
    api.path = path
    adapter = windows.WindowsFileAdapter(api)
    with pytest.raises(FileReadError) as exc:
        adapter.inspect(PATH)
    assert exc.value.code is code
    assert api.opens[-1] == (2, "approved.TXT", True, False)
    assert api.closes == [3, 2, 1]
    assert api.reads == []


@pytest.mark.parametrize(
    "code", [FileReadCode.NOT_FOUND, FileReadCode.ACCESS_DENIED, FileReadCode.FILE_IN_USE]
)
def test_failed_open_after_preview_preserves_a_meaningful_error_and_owns_no_handle(code):
    api = FileApi()
    service = FileReadService(windows.WindowsFileAdapter(api))
    preview = service.prepare(PATH)
    api.error = code
    result = service.allow_once(preview.request_id)
    assert result.code is code
    assert result.message and result.text is None
    assert api.opens[-1] == (5, "approved.TXT", False, False)
    assert api.closes == [3, 2, 1, 5, 4]
    assert api.reads == []


@pytest.mark.parametrize("target", ["info", "directory_info"])
def test_replacement_is_rejected_before_a_read_from_the_new_handle(target):
    api = FileApi()
    service = FileReadService(windows.WindowsFileAdapter(api))
    preview = service.prepare(PATH)
    setattr(api, target, replace(getattr(api, target), file_id=b"\x04" * 16))
    assert service.allow_once(preview.request_id).code is FileReadCode.TARGET_CHANGED
    assert api.reads == []
    assert api.closes == [3, 2, 1, 6, 5, 4]


def test_read_failure_closes_the_verified_handle_once():
    api = FileApi()
    service = FileReadService(windows.WindowsFileAdapter(api))
    preview = service.prepare(PATH)
    api.read_error = FileReadCode.ACCESS_DENIED
    assert service.allow_once(preview.request_id).code is FileReadCode.ACCESS_DENIED
    assert api.reads == [(6, MAX_FILE_BYTES + 1)]
    assert api.closes == [3, 2, 1, 6, 5, 4]


class NativeCall:
    def __init__(self, result=1):
        self.result = result
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.result(*args) if callable(self.result) else self.result


@pytest.fixture
def native_api(monkeypatch):
    class Kernel:
        GetDriveTypeW = NativeCall(3)
        GetVolumeNameForVolumeMountPointW = NativeCall()
        CreateFileW = NativeCall(7)
        NtCreateFile = NativeCall()
        RtlNtStatusToDosError = NativeCall()
        CloseHandle = NativeCall()
        GetFileType = NativeCall()
        GetFileInformationByHandleEx = NativeCall()
        GetFileSizeEx = NativeCall()
        GetFinalPathNameByHandleW = NativeCall()
        ReadFile = NativeCall()

    kernel = Kernel()
    with monkeypatch.context() as patch:
        patch.setattr(windows.sys, "platform", "win32")
        patch.setattr(ctypes, "WinDLL", lambda *_, **__: kernel, raising=False)
        yield windows._Win32FileApi(), kernel


def test_native_open_only_uses_absolute_path_for_validated_volume_root(native_api):
    api, kernel = native_api

    def fill_volume(drive, buffer, length):
        assert drive == "C:\\" and length == len(buffer)
        buffer.value = VOLUME
        return 1

    kernel.GetVolumeNameForVolumeMountPointW.result = fill_volume
    assert api.volume_root("C:\\") == VOLUME
    assert api.open_root(VOLUME) == 7
    [args] = kernel.CreateFileW.calls
    assert args == (VOLUME, 0xA0, 3, None, 3, 0x02200000, None)


def test_native_relative_open_uses_one_name_and_parent_with_no_reparse_follow(native_api):
    api, kernel = native_api
    observed = []

    def open_child(out_handle, access, object_attributes, _, *args):
        attributes = ctypes.cast(
            object_attributes, ctypes.POINTER(windows._ObjectAttributes)
        ).contents
        name = attributes.object_name.contents
        decoded = ctypes.string_at(name.buffer, name.length).decode("utf-16-le")
        observed.append((attributes.root_directory, decoded, access, *args))
        ctypes.cast(out_handle, ctypes.POINTER(wintypes.HANDLE)).contents.value = 8
        return 0

    kernel.NtCreateFile.result = open_child
    assert api.open_child(7, "D📁", metadata_only=True, directory=True) == 8
    assert api.open_child(8, "approved.TXT", metadata_only=True, directory=False) == 8
    assert api.open_child(8, "approved.TXT", metadata_only=False, directory=False) == 8
    assert observed == [
        (7, "D📁", 0x1000A0, None, 0, 3, 1, 0x00200020, None, 0),
        (8, "approved.TXT", 0x100080, None, 0, 1, 1, 0x00200020, None, 0),
        (8, "approved.TXT", 0x80100000, None, 0, 1, 1, 0x00200020, None, 0),
    ]
    assert kernel.CreateFileW.calls == []


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (2, FileReadCode.NOT_FOUND),
        (3, FileReadCode.NOT_FOUND),
        (5, FileReadCode.ACCESS_DENIED),
        (32, FileReadCode.FILE_IN_USE),
        (33, FileReadCode.FILE_IN_USE),
        (123, FileReadCode.READ_FAILED),
    ],
)
def test_native_invalid_handle_is_translated(native_api, monkeypatch, error, expected):
    api, kernel = native_api
    kernel.CreateFileW.result = ctypes.c_void_p(-1).value
    monkeypatch.setattr(ctypes, "get_last_error", lambda: error, raising=False)
    with pytest.raises(FileReadError) as exc:
        api.open_root(VOLUME)
    assert exc.value.code is expected
    kernel.NtCreateFile.result = -1
    kernel.RtlNtStatusToDosError.result = error
    with pytest.raises(FileReadError) as exc:
        api.open_child(7, "approved.TXT", metadata_only=False, directory=False)
    assert exc.value.code is expected
    assert kernel.CloseHandle.calls == []


def test_native_inspection_reads_metadata_and_native_content_read_is_bounded(native_api):
    api, kernel = native_api

    def fill_info(handle, kind, pointer, size):
        assert handle == 7
        if kind == 0:
            basic = ctypes.cast(pointer, ctypes.POINTER(windows._BasicInfo)).contents
            basic.last_write_time = 12
        else:
            assert kind == 18
            file_id = ctypes.cast(pointer, ctypes.POINTER(windows._FileIdInfo)).contents
            file_id.volume_id = 1
            file_id.file_id[0] = 2
        return 1

    def fill_size(handle, pointer):
        ctypes.cast(pointer, ctypes.POINTER(ctypes.c_int64)).contents.value = 4
        return 1

    def fill_path(handle, buffer, capacity, flags):
        if buffer is None:
            return len(PATH) + 1
        buffer.value = PATH
        return len(PATH)

    def fill_read(handle, buffer, limit, count, overlapped):
        assert limit == MAX_FILE_BYTES + 1
        assert overlapped is None
        ctypes.memmove(buffer, b"text", 4)
        ctypes.cast(count, ctypes.POINTER(wintypes.DWORD)).contents.value = 4
        return 1

    kernel.GetFileInformationByHandleEx.result = fill_info
    kernel.GetFileSizeEx.result = fill_size
    kernel.GetFinalPathNameByHandleW.result = fill_path
    kernel.ReadFile.result = fill_read
    assert api.file_info(7) == windows._FileInfo(0, 1, b"\x02" + bytes(15), 4, 12)
    assert api.final_path(7) == PATH
    assert kernel.ReadFile.calls == []
    assert api.read(7, MAX_FILE_BYTES + 1) == b"text"


@pytest.mark.skipif(sys.platform == "win32", reason="checks the non-Windows entry point")
def test_windows_api_is_only_required_when_constructing_native_adapter():
    with pytest.raises(FileReadError) as exc:
        windows.WindowsFileAdapter()
    assert exc.value.code is FileReadCode.UNSUPPORTED_TARGET


@pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows file handles")
def test_native_windows_can_read_an_approved_temporary_file(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_bytes("hello 🌍".encode())
    service = FileReadService(windows.WindowsFileAdapter())
    preview = service.prepare(str(path))
    result = service.allow_once(preview.request_id)
    assert result.code is FileReadCode.SUCCESS
    assert result.text == "hello 🌍"
    path.unlink()


@pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows file handles")
def test_native_windows_rejects_same_size_replacement_at_approved_path(tmp_path):
    path = tmp_path / "sample.txt"
    path.write_bytes(b"old!")
    service = FileReadService(windows.WindowsFileAdapter())
    preview = service.prepare(str(path))
    replacement = tmp_path / "replacement.txt"
    replacement.write_bytes(b"new!")
    replacement.replace(path)
    result = service.allow_once(preview.request_id)
    assert result.code is FileReadCode.TARGET_CHANGED
    assert result.text is None
    path.unlink()


@pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows file handles")
def test_native_windows_reports_file_locked_after_preview(tmp_path):
    path = tmp_path / "locked.txt"
    path.write_bytes(b"contents")
    api = windows._Win32FileApi()
    service = FileReadService(windows.WindowsFileAdapter(api))
    preview = service.prepare(str(path))
    handle = api._kernel.CreateFileW(str(path), 0x40000000, 0, None, 3, 0, None)
    assert handle not in (None, ctypes.c_void_p(-1).value)
    try:
        result = service.allow_once(preview.request_id)
        assert result.code is FileReadCode.FILE_IN_USE
        assert result.text is None
    finally:
        api.close(handle)
    path.unlink()


@pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows file handles")
@pytest.mark.parametrize("extra", [0, 1])
def test_native_windows_utf8_byte_boundary(tmp_path, extra):
    path = tmp_path / "boundary.TXT"
    body = b"a" * (MAX_FILE_BYTES - 4 + extra) + "🌍".encode()
    path.write_bytes(body)
    service = FileReadService(windows.WindowsFileAdapter())
    preview = service.prepare(str(path))
    if extra:
        assert preview.code is FileReadCode.FILE_TOO_LARGE
    else:
        result = service.allow_once(preview.request_id)
        assert result.code is FileReadCode.SUCCESS
        assert result.text == body.decode()
    path.unlink()


@pytest.mark.skipif(sys.platform != "win32", reason="requires native Windows file handles")
def test_native_windows_rejects_local_directory_link(tmp_path):
    folder = tmp_path / "original"
    folder.mkdir()
    (folder / "sample.txt").write_bytes(b"contents")
    link = tmp_path / "link"
    try:
        link.symlink_to(folder, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            pytest.skip("Windows account cannot create a directory symlink")
        raise
    result = FileReadService(windows.WindowsFileAdapter()).prepare(str(link / "sample.txt"))
    assert result.code is FileReadCode.UNSUPPORTED_TARGET
    assert result.text is None
