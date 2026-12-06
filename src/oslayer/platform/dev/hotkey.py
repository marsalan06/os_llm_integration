"""Trigger the desktop request from a Mac development window."""

from collections.abc import Callable


class DevTrigger:
    def __init__(self) -> None:
        self._callback: Callable[[], None] | None = None

    def start(self, callback: Callable[[], None]) -> None:
        self._callback = callback

    def activate(self) -> None:
        if self._callback:
            self._callback()

    def stop(self) -> None:
        self._callback = None
