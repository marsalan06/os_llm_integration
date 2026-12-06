import logging
import sys
from types import SimpleNamespace

import pytest

from oslayer.ui import tray
from oslayer.ui.tray import TrayError, run_tray


class FakeIcon:
    """Run the callbacks synchronously without opening a desktop session."""

    def __init__(self, name, *, icon, title, menu):
        self.name = name
        self.image = icon
        self.title = title
        self.menu = menu
        self.visible = False
        self.stop_calls = 0

    def run(self, *, setup):
        setup(self)
        item = self.menu[0]
        item.action(self, item)

    def stop(self):
        self.stop_calls += 1


@pytest.fixture
def backend(monkeypatch):
    icons = []
    monkeypatch.setattr(tray, "_IS_MACOS", False)

    def make_icon(*args, **kwargs):
        icon = FakeIcon(*args, **kwargs)
        icons.append(icon)
        return icon

    fake_backend = SimpleNamespace(
        Icon=make_icon,
        Menu=lambda *items: items,
        MenuItem=lambda label, action: SimpleNamespace(label=label, action=action),
    )
    monkeypatch.setitem(sys.modules, "pystray", fake_backend)
    return fake_backend, icons


@pytest.fixture
def macos(backend, monkeypatch):
    monkeypatch.setattr(tray, "_IS_MACOS", True)
    calls = []
    app = SimpleNamespace(setActivationPolicy_=lambda policy: calls.append(policy) or True)
    policy = object()
    monkeypatch.setitem(
        sys.modules,
        "AppKit",
        SimpleNamespace(
            NSApplication=SimpleNamespace(sharedApplication=lambda: app),
            NSApplicationActivationPolicyAccessory=policy,
        ),
    )
    return app, policy, calls


def test_tray_shows_icon_and_quits(backend, caplog):
    _, icons = backend

    with caplog.at_level(logging.INFO):
        run_tray()

    (icon,) = icons
    assert icon.name == "oslayer"
    assert icon.title == "OS-Layer AI - Ready"
    assert icon.image.mode == "RGBA"
    assert icon.image.size == (64, 64)
    assert icon.image.getbbox() is not None
    assert icon.visible
    assert [item.label for item in icon.menu] == ["Quit"]
    assert icon.stop_calls == 1
    assert caplog.messages == ["tray_started", "tray_stopped"]


def test_macos_enables_accessory_mode_before_creating_icon(backend, macos, monkeypatch):
    fake_backend, _ = backend
    _, policy, calls = macos
    create_icon = fake_backend.Icon
    pending = []

    def create_interactive_icon(*args, **kwargs):
        assert calls == [policy]
        return create_icon(*args, **kwargs)

    monkeypatch.setattr(fake_backend, "Icon", create_interactive_icon)
    monkeypatch.setitem(
        sys.modules,
        "PyObjCTools.AppHelper",
        SimpleNamespace(callAfter=lambda callback, icon: pending.append((callback, icon))),
    )

    def run(icon, *, setup):
        setup(icon)
        assert not icon.visible
        ((callback, target),) = pending
        assert target is icon
        callback(target)
        assert icon.visible
        (item,) = icon.menu
        item.action(icon, item)

    monkeypatch.setattr(FakeIcon, "run", run)
    run_tray()


def test_macos_dispatch_failure_reports_startup_error(backend, macos, monkeypatch, caplog):
    _, icons = backend

    def fail(*args):
        raise RuntimeError("AppKit could not dispatch the callback")

    monkeypatch.setitem(sys.modules, "PyObjCTools.AppHelper", SimpleNamespace(callAfter=fail))
    monkeypatch.setattr(FakeIcon, "run", lambda self, *, setup: setup(self))

    with pytest.raises(TrayError, match="Could not show the tray icon"):
        run_tray()

    assert icons[0].stop_calls == 1
    assert "tray_icon_failed" in caplog.text


def test_macos_rejected_accessory_mode_exits_before_creating_icon(
    backend, macos, monkeypatch, caplog
):
    _, icons = backend
    app, _, _ = macos
    monkeypatch.setattr(app, "setActivationPolicy_", lambda policy: False)
    monkeypatch.setitem(sys.modules, "PyObjCTools.AppHelper", SimpleNamespace(callAfter=object()))

    with pytest.raises(TrayError, match="Could not enable the macOS menu bar"):
        run_tray()

    assert not icons
    assert "tray_macos_accessory_failed" in caplog.text


def test_missing_backend_is_actionable(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "pystray", None)

    with pytest.raises(TrayError, match="backend is unavailable"):
        run_tray()

    assert "tray_backend_unavailable" in caplog.text


@pytest.mark.parametrize("failure_at", ["construction", "event loop"])
def test_backend_exceptions_are_reported(backend, monkeypatch, caplog, failure_at):
    fake_backend, _ = backend

    def fail(*args, **kwargs):
        raise OSError("Native tray failed")

    if failure_at == "construction":
        fake_backend.Icon = fail
    else:
        monkeypatch.setattr(FakeIcon, "run", fail)

    with pytest.raises(TrayError, match="Could not run the system tray") as error:
        run_tray()

    assert isinstance(error.value.__cause__, OSError)
    assert "tray_run_failed" in caplog.text
    assert "Native tray failed" not in caplog.text


@pytest.mark.parametrize("stop_fails", [False, True])
def test_icon_visibility_failure_requests_stop(backend, monkeypatch, caplog, stop_fails):
    _, icons = backend

    def run(icon, *, setup):
        class InvisibleIcon:
            @property
            def visible(self):
                return False

            @visible.setter
            def visible(self, value):
                raise OSError("No notification area")

            def stop(self):
                icon.stop()
                if stop_fails:
                    raise OSError("Stop failed")

        setup(InvisibleIcon())

    monkeypatch.setattr(FakeIcon, "run", run)

    with (
        caplog.at_level(logging.INFO),
        pytest.raises(TrayError, match="Could not show the tray icon"),
    ):
        run_tray()

    assert icons[0].stop_calls == 1
    assert "tray_icon_failed" in caplog.text
    assert ("tray_stop_failed" in caplog.text) is stop_fails
    assert "tray_started" not in caplog.text


def test_unexpected_loop_exit_is_not_success(backend, monkeypatch, caplog):
    monkeypatch.setattr(FakeIcon, "run", lambda self, *, setup: setup(self))

    with pytest.raises(TrayError, match="stopped unexpectedly"):
        run_tray()

    assert "tray_exited_unexpectedly" in caplog.text


def test_failed_quit_can_be_retried(backend, monkeypatch, caplog):
    _, icons = backend
    stop = FakeIcon.stop

    def fail_once(icon):
        stop(icon)
        if icon.stop_calls == 1:
            raise OSError("Stop failed")

    def run(icon, *, setup):
        setup(icon)
        (item,) = icon.menu
        item.action(icon, item)
        item.action(icon, item)

    monkeypatch.setattr(FakeIcon, "stop", fail_once)
    monkeypatch.setattr(FakeIcon, "run", run)

    with caplog.at_level(logging.INFO):
        run_tray()

    assert icons[0].stop_calls == 2
    assert caplog.messages == [
        "tray_started",
        "tray_quit_failed error_type='OSError' recovery='Select Quit again.'",
        "tray_stopped",
    ]
