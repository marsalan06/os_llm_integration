"""Keep one desktop instance per Windows login session."""

from __future__ import annotations

import ctypes
from contextlib import contextmanager
from ctypes import wintypes
from typing import TYPE_CHECKING

from oslayer.platform.base import DesktopPlatformError

if TYPE_CHECKING:
    from collections.abc import Iterator


@contextmanager
def desktop_mutex(api=None) -> Iterator[None]:
    if api is None:
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        api.CreateMutexW.restype = wintypes.HANDLE
        api.CloseHandle.argtypes = (wintypes.HANDLE,)
        api.CloseHandle.restype = wintypes.BOOL
        ctypes.set_last_error(0)
        get_error = ctypes.get_last_error
    else:
        get_error = api.get_last_error
    handle = api.CreateMutexW(None, False, r"Local\OSLayerAI.Desktop")
    error = get_error()
    if not handle:
        raise DesktopPlatformError("Windows could not reserve the desktop session. Try again.")
    try:
        if error == 183:  # ERROR_ALREADY_EXISTS; this call still owns a handle to close.
            raise DesktopPlatformError("OS-Layer AI is already open. Look in the system tray.")
        yield
    finally:
        api.CloseHandle(handle)
