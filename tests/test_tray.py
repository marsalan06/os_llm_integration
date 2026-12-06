import logging
import sys
from threading import Event
from types import SimpleNamespace

import pytest

from oslayer.ui import tray
from oslayer.ui.tray import MacDesktopTray, TrayError, WindowsDesktopTray, run_tray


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


@pytest.fixture
def mac_desktop_backend(monkeypatch, macos):
    app, _, policies = macos
    activated, removed, titles, items = [], [], [], []
    app.activateIgnoringOtherApps_ = activated.append
    button = SimpleNamespace(setImage_=lambda image: None, setToolTip_=titles.append)
    item = SimpleNamespace(button=lambda: button, setMenu_=lambda menu: None)
    bar = SimpleNamespace(statusItemWithLength_=lambda size: item, removeStatusItem_=removed.append)
    image = SimpleNamespace(setSize_=lambda size: None)
    menu = SimpleNamespace(setAutoenablesItems_=lambda enabled: None, addItem_=items.append)
    target = SimpleNamespace(publish=None)

    def new_item(title, selector, key):
        assert selector == b"oslayerDesktopAction:"
        entry = SimpleNamespace(title=title)
        entry.setRepresentedObject_ = lambda action: setattr(entry, "action", action)
        entry.setTarget_ = lambda target: setattr(entry, "target", target)
        return entry

    monkeypatch.setattr(
        tray,
        "_mac_menu_target_class",
        lambda: SimpleNamespace(alloc=lambda: SimpleNamespace(init=lambda: target)),
    )
    appkit = sys.modules["AppKit"]
    appkit.NSStatusBar = SimpleNamespace(systemStatusBar=lambda: bar)
    appkit.NSSquareStatusItemLength = 1
    appkit.NSImage = SimpleNamespace(
        alloc=lambda: SimpleNamespace(initWithData_=lambda data: image)
    )
    appkit.NSMenu = SimpleNamespace(
        alloc=lambda: SimpleNamespace(initWithTitle_=lambda title: menu)
    )
    appkit.NSMenuItem = SimpleNamespace(
        alloc=lambda: SimpleNamespace(initWithTitle_action_keyEquivalent_=new_item)
    )
    monkeypatch.setitem(
        sys.modules,
        "Foundation",
        SimpleNamespace(NSData=lambda data: data, NSMakeSize=lambda width, height: (width, height)),
    )
    return SimpleNamespace(
        activated=activated,
        removed=removed,
        titles=titles,
        items=items,
        item=item,
        bar=bar,
        policies=policies,
    )


def test_mac_desktop_tray_publishes_menu_actions_and_removes_icon_once(mac_desktop_backend):
    actions = []
    desktop = MacDesktopTray(actions.append)
    desktop.start()
    desktop.start()
    desktop.activate()
    desktop.status("Thinking")
    backend = mac_desktop_backend
    assert backend.activated == [True]
    assert len(backend.policies) == 1
    assert backend.titles == ["OS-Layer AI - Ready", "OS-Layer AI - Thinking"]
    assert [entry.title for entry in backend.items] == ["Control", "Quit"]
    for entry in backend.items:
        entry.target.publish(entry.action)
    assert actions == ["show", "quit"]
    desktop.stop()
    desktop.stop()
    assert backend.removed == [backend.item]
    assert all(entry.target.publish is None for entry in backend.items)


def test_mac_desktop_tray_cleans_up_partial_start(mac_desktop_backend, monkeypatch):
    def fail(menu):
        raise RuntimeError("Native menu rejected")

    backend = mac_desktop_backend
    monkeypatch.setattr(backend.item, "setMenu_", fail)
    desktop = MacDesktopTray(lambda action: None)
    with pytest.raises(TrayError, match="Could not start the macOS menu bar"):
        desktop.start()
    assert backend.removed == [backend.item]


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


def test_windows_integrated_tray_posts_actions_to_ui_and_shuts_down(backend, monkeypatch):
    _, icons = backend
    ready = Event()
    stop = Event()
    actions = []
    errors = []
    default_stop = FakeIcon.stop

    def run(icon, *, setup):
        setup(icon)
        for item in icon.menu:
            item.action()
        ready.set()
        assert stop.wait(2)

    def release(icon):
        default_stop(icon)
        stop.set()

    monkeypatch.setattr(FakeIcon, "run", run)
    monkeypatch.setattr(FakeIcon, "stop", release)
    tray = WindowsDesktopTray(actions.append, errors.append)
    tray.start()
    try:
        assert ready.wait(2)
        assert [item.label for item in icons[0].menu] == ["Control", "Quit"]
        tray.status("Thinking")
        assert icons[0].title == "OS-Layer AI - Thinking"
    finally:
        tray.stop()
    assert actions == ["show", "quit"]
    assert errors == []
    assert icons[0].stop_calls == 1
