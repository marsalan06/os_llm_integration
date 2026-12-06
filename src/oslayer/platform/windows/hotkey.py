"""Register one hotkey on a dedicated Win32 message-loop thread."""

from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass

from oslayer.platform.base import DesktopPlatformError
from oslayer.utils.logging import log_event

_LOG = logging.getLogger(__name__)
_MODIFIERS = {"alt": 1, "ctrl": 2, "shift": 4, "win": 8}
_NO_REPEAT = 0x4000
_HOTKEY_ID = 1
_WM_HOTKEY = 0x0312
_WM_QUIT = 0x0012
_ALREADY_REGISTERED = 1409


class HotkeyError(DesktopPlatformError):
    """A shortcut could not be configured or listened to."""


class HotkeyConflict(HotkeyError):
    """Windows reports that the requested chord is already registered."""


@dataclass(frozen=True, slots=True)
class Hotkey:
    modifiers: int
    key: int


def parse_hotkey(value: str) -> Hotkey:
    *modifiers, key = (part.strip().lower() for part in value.split("+"))
    key_code = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B}.get(key)
    if len(key) == 1 and key.isascii() and key.isalnum():
        key_code = ord(key.upper())
    if key in tuple(f"f{index}" for index in range(1, 12)):
        key_code = 0x70 + int(key[1:]) - 1
    if (
        key_code is None
        or not modifiers
        or len(set(modifiers)) != len(modifiers)
        or any(part not in _MODIFIERS for part in modifiers)
    ):
        raise HotkeyError("Use a shortcut such as Ctrl+Alt+Space or Ctrl+Shift+F9.")
    return Hotkey(sum(_MODIFIERS[part] for part in modifiers), key_code)


class Win32HotkeyApi:
    """Small ctypes boundary. Construct only on Windows."""

    def __init__(self) -> None:
        self._user = ctypes.WinDLL("user32", use_last_error=True)
        self._message = wintypes.MSG()
        for name, args, result in (
            (
                "PeekMessageW",
                (ctypes.POINTER(wintypes.MSG), wintypes.HWND, *([wintypes.UINT] * 3)),
                wintypes.BOOL,
            ),
            (
                "RegisterHotKey",
                (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT),
                wintypes.BOOL,
            ),
            ("UnregisterHotKey", (wintypes.HWND, ctypes.c_int), wintypes.BOOL),
            (
                "GetMessageW",
                (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT),
                ctypes.c_int,
            ),
            (
                "PostThreadMessageW",
                (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM),
                wintypes.BOOL,
            ),
        ):
            function = getattr(self._user, name)
            function.argtypes, function.restype = args, result

    def prepare(self) -> None:
        # A message queue must exist before another thread can wake GetMessage.
        self._user.PeekMessageW(ctypes.byref(self._message), None, 0, 0, 0)

    def register(self, hotkey: Hotkey) -> int:
        if self._user.RegisterHotKey(None, _HOTKEY_ID, hotkey.modifiers | _NO_REPEAT, hotkey.key):
            return 0
        return ctypes.get_last_error() or -1

    def unregister(self) -> None:
        if not self._user.UnregisterHotKey(None, _HOTKEY_ID):
            log_event(
                _LOG, logging.WARNING, "hotkey_unregister_failed", code=ctypes.get_last_error()
            )

    def next_message(self) -> tuple[int, int] | None:
        result = self._user.GetMessageW(ctypes.byref(self._message), None, 0, 0)
        if result == -1:
            raise HotkeyError("The Windows hotkey stopped listening. Restart OS-Layer AI.")
        return (self._message.message, self._message.wParam) if result else None

    def wake(self, thread_id: int) -> None:
        if not self._user.PostThreadMessageW(thread_id, _WM_QUIT, 0, 0):
            raise HotkeyError("Windows could not stop the hotkey listener.")


class WindowsHotkey:
    def __init__(
        self,
        chord: str,
        *,
        api: Win32HotkeyApi | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.binding = parse_hotkey(chord)
        try:
            self._api = api if api is not None else Win32HotkeyApi()
        except (OSError, AttributeError) as exc:
            raise HotkeyError("Windows hotkey support could not be initialized.") from exc
        self._on_error = on_error
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._failure: HotkeyError | None = None

    def start(self, callback: Callable[[], None]) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._ready.clear()
        self._stop.clear()
        self._failure = None
        self._thread = threading.Thread(
            target=self._listen, args=(callback,), name="oslayer-hotkey", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(3):
            try:
                self.stop()
            except HotkeyError:
                log_event(_LOG, logging.ERROR, "hotkey_startup_cleanup_failed")
            raise HotkeyError("Windows did not start the hotkey listener in time.")
        if self._failure is not None:
            self._thread.join(3)
            raise self._failure

    def stop(self) -> None:
        thread = self._thread
        self._stop.set()
        if not thread or not thread.is_alive():
            return
        if self._ready.is_set() and self._failure is None and thread.native_id is not None:
            try:
                self._api.wake(thread.native_id)
            except HotkeyError:
                if thread.is_alive():
                    raise
        thread.join(3)
        if thread.is_alive():
            raise HotkeyError("The Windows hotkey listener did not shut down in time.")

    def _listen(self, callback: Callable[[], None]) -> None:
        registered = False
        try:
            self._api.prepare()
            code = self._api.register(self.binding)
            if code == _ALREADY_REGISTERED:
                raise HotkeyConflict("That shortcut is in use. Choose another in Settings.")
            if code:
                raise HotkeyError(f"Windows rejected the shortcut (error {code}). Try another.")
            registered = True
            log_event(_LOG, logging.INFO, "hotkey_registered")
            self._ready.set()
            while not self._stop.is_set():
                message = self._api.next_message()
                if message is None:
                    break
                if message == (_WM_HOTKEY, _HOTKEY_ID) and not self._stop.is_set():
                    log_event(_LOG, logging.DEBUG, "hotkey_pressed")
                    callback()
        except Exception as exc:
            message = (
                exc
                if isinstance(exc, HotkeyError)
                else HotkeyError("The Windows hotkey listener failed. Restart OS-Layer AI.")
            )
            log_event(_LOG, logging.ERROR, "hotkey_failed", error_type=type(exc).__name__)
            if self._ready.is_set():
                if self._on_error:
                    self._on_error(str(message))
            else:
                self._failure = message
        finally:
            try:
                if registered:
                    self._api.unregister()
            finally:
                self._ready.set()
