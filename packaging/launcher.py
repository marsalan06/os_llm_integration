"""Explicit desktop entry point for the windowed Windows artifact."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from contextlib import redirect_stderr

from oslayer.main import main


class _StartupMessages:
    """Retain the latest diagnostics without growing for the life of the tray."""

    def __init__(self) -> None:
        self.lines: deque[str] = deque(maxlen=12)

    def write(self, text: str) -> int:
        self.lines.extend(line[-500:] for line in text.splitlines() if line.strip())
        return len(text)

    def flush(self) -> None:
        pass


def _show_error(message: str) -> None:
    import ctypes

    # This also works if Tk itself failed to initialize.
    ctypes.windll.user32.MessageBoxW(None, message, "OS-Layer AI", 0x10)


def launch(
    run: Callable[[list[str]], int] = main,
    show_error: Callable[[str], None] = _show_error,
) -> int:
    stderr = _StartupMessages()
    try:
        with redirect_stderr(stderr):
            code = run(["--desktop"])
    except Exception:
        show_error("OS-Layer AI could not start. Try running the source launcher for diagnostics.")
        return 1
    if code:
        show_error(stderr.lines[-1] if stderr.lines else "OS-Layer AI closed with an error.")
    return code


if __name__ == "__main__":
    raise SystemExit(launch())
