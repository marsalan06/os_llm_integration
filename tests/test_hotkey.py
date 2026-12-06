from queue import Queue
from threading import Event

import pytest

from oslayer.platform.windows.hotkey import (
    HotkeyConflict,
    HotkeyError,
    WindowsHotkey,
    parse_hotkey,
)


class FakeWin32:
    def __init__(self, code=0):
        self.code = code
        self.events = Queue()
        self.releases = 0
        self.calls = []

    def prepare(self):
        self.calls.append("prepare")

    def register(self, chord):
        self.calls.append(chord)
        return self.code

    def unregister(self):
        self.releases += 1

    def wake(self, thread_id):
        assert thread_id
        self.events.put(None)

    def next_message(self):
        event = self.events.get(timeout=3)
        if isinstance(event, Exception):
            raise event
        return event


def test_default_shortcut():
    hotkey = parse_hotkey(" Ctrl + Alt + Space ")
    assert (hotkey.modifiers, hotkey.key) == (0x03, 0x20)


@pytest.mark.parametrize("value", ["space", "ctrl+ctrl+a", "ctrl++a", "ctrl+F12", "ctrl+é", "foo"])
def test_invalid_shortcuts_fail_before_registration(value):
    api = FakeWin32()
    with pytest.raises(HotkeyError, match="Use a shortcut"):
        WindowsHotkey(value, api=api)
    assert not api.calls


@pytest.mark.parametrize(("code", "error"), [(1409, HotkeyConflict), (5, HotkeyError)])
def test_registration_failures_are_actionable(code, error):
    api = FakeWin32(code)
    trigger = WindowsHotkey("ctrl+alt+space", api=api)
    with pytest.raises(error):
        trigger.start(lambda: None)
    trigger.stop()
    assert api.releases == 0


def test_only_matching_message_dispatches_and_stop_releases_once():
    api = FakeWin32()
    hit = Event()
    calls = []

    def callback():
        calls.append("hit")
        hit.set()

    trigger = WindowsHotkey("ctrl+alt+space", api=api)
    trigger.start(callback)
    try:
        for event in [(0, 1), (0x312, 2), (0x312, 1)]:
            api.events.put(event)
        assert hit.wait(2)
    finally:
        trigger.stop()
    trigger.stop()
    assert calls == ["hit"]
    assert api.releases == 1


def test_message_loop_failure_releases_registration():
    api = FakeWin32()
    errors = Queue()
    trigger = WindowsHotkey("ctrl+alt+space", api=api, on_error=errors.put)
    trigger.start(lambda: None)
    api.events.put(HotkeyError("The listener failed."))
    assert errors.get(timeout=2) == "The listener failed."
    trigger.stop()
    assert api.releases == 1
