"""Read plaintext only when the desktop request explicitly asks for it."""

from collections.abc import Callable

import pyperclip

from oslayer.platform.base import DesktopPlatformError


class ClipboardError(DesktopPlatformError):
    """The desktop clipboard could not provide readable text."""


def read_clipboard(paste: Callable[[], object] | None = None) -> str:
    try:
        copied = (paste if paste is not None else pyperclip.paste)()
    except (pyperclip.PyperclipException, OSError, UnicodeError) as exc:
        raise ClipboardError("Could not read the clipboard. Copy the text again.") from exc
    if not isinstance(copied, str) or not copied.strip() or "\x00" in copied:
        raise ClipboardError("Copy some plain text before using OS-Layer AI.")
    return copied
