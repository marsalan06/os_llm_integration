"""Contracts shared by the real hotkey and the development trigger."""

from collections.abc import Callable
from typing import Protocol


class DesktopPlatformError(RuntimeError):
    """An actionable desktop adapter failure."""


class Trigger(Protocol):
    def start(self, callback: Callable[[], None]) -> None: ...

    def stop(self) -> None: ...
