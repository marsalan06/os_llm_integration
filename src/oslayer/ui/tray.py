"""Standalone tray lifecycle for the first desktop slice."""

from __future__ import annotations

import logging
import sys
import threading
from collections.abc import Callable
from functools import cache
from io import BytesIO
from typing import TYPE_CHECKING

from oslayer.platform.base import DesktopPlatformError
from oslayer.utils.logging import log_event

if TYPE_CHECKING:
    from PIL import Image
    from pystray import Icon, MenuItem

_LOGGER = logging.getLogger(__name__)
_IS_MACOS = sys.platform == "darwin"


class TrayError(DesktopPlatformError):
    """A tray failure with an actionable message for the CLI."""


def run_tray() -> None:
    """Run the blocking tray loop on the main thread until Quit succeeds."""
    try:
        # pystray selects a desktop backend at import time.
        from pystray import Icon, Menu, MenuItem

        if _IS_MACOS:
            from PyObjCTools.AppHelper import callAfter
    except Exception as exc:
        log_event(_LOGGER, logging.ERROR, "tray_backend_unavailable", error_type=type(exc).__name__)
        raise TrayError(
            "The system tray backend is unavailable. Run --tray from a supported desktop session."
        ) from exc

    if _IS_MACOS:
        _enable_macos_accessory_mode()

    setup_error: Exception | None = None
    quit_requested = False

    def fail_setup(icon: Icon, exc: Exception) -> None:
        nonlocal setup_error
        setup_error = exc
        log_event(_LOGGER, logging.ERROR, "tray_icon_failed", error_type=type(exc).__name__)
        try:
            icon.stop()
        except Exception as stop_error:
            log_event(
                _LOGGER, logging.ERROR, "tray_stop_failed", error_type=type(stop_error).__name__
            )

    def show(icon: Icon) -> None:
        try:
            icon.visible = True
        except Exception as exc:
            fail_setup(icon, exc)
        else:
            log_event(_LOGGER, logging.INFO, "tray_started")

    def setup(icon: Icon) -> None:
        if _IS_MACOS:
            # pystray runs setup on a worker thread. Showing the icon updates
            # its AppKit button and tooltip, which belong on the main thread.
            try:
                callAfter(show, icon)
            except Exception as exc:
                fail_setup(icon, exc)
        else:
            show(icon)

    def quit_tray(icon: Icon, _item: MenuItem) -> None:
        nonlocal quit_requested
        try:
            icon.stop()
        except Exception as exc:
            # Keep the menu usable if the desktop backend rejects the stop.
            log_event(
                _LOGGER,
                logging.ERROR,
                "tray_quit_failed",
                error_type=type(exc).__name__,
                recovery="Select Quit again.",
            )
        else:
            quit_requested = True

    try:
        icon = Icon(
            "oslayer",
            icon=_make_icon(),
            title="OS-Layer AI - Ready",
            menu=Menu(MenuItem("Quit", quit_tray)),
        )
        icon.run(setup=setup)
    except Exception as exc:
        log_event(_LOGGER, logging.ERROR, "tray_run_failed", error_type=type(exc).__name__)
        raise TrayError(
            "Could not run the system tray. Check that your desktop session supports tray icons."
        ) from exc

    if setup_error is not None:
        raise TrayError(
            "Could not show the tray icon. Check that the system tray is available."
        ) from setup_error
    if not quit_requested:
        log_event(_LOGGER, logging.ERROR, "tray_exited_unexpectedly")
        raise TrayError("The system tray stopped unexpectedly. Run --tray to try again.")
    log_event(_LOGGER, logging.INFO, "tray_stopped")


def _enable_macos_accessory_mode():
    """Register the source-mode process as an interactive menu-bar app."""
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

        # A terminal-launched Python process can show a status item without
        # receiving its click or hover events. Enable interaction before Icon
        # creates the native status item.
        app = NSApplication.sharedApplication()
        if not app.setActivationPolicy_(NSApplicationActivationPolicyAccessory):
            raise RuntimeError("AppKit rejected accessory activation policy")
    except Exception as exc:
        log_event(
            _LOGGER, logging.ERROR, "tray_macos_accessory_failed", error_type=type(exc).__name__
        )
        raise TrayError(
            "Could not enable the macOS menu bar. Run from a signed-in desktop session."
        ) from exc
    log_event(_LOGGER, logging.DEBUG, "tray_macos_accessory_enabled")
    return app


def _make_icon() -> Image.Image:
    """Build a high-contrast icon with no external asset dependency."""
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    draw.ellipse((5, 5, 58, 58), fill="#173452", outline="#ffffff", width=3)
    draw.ellipse((23, 23, 40, 40), fill="#ffffff")
    return image


@cache
def _mac_menu_target_class():
    import objc
    from Foundation import NSObject

    # Objective-C classes are registered by name across the process.
    class OSLayerDesktopMenuTarget(NSObject):
        @objc.typedSelector(b"v@:@")
        def oslayerDesktopAction_(self, item):
            if self.publish is not None:
                self.publish(str(item.representedObject()))

    return OSLayerDesktopMenuTarget


class MacDesktopTray:
    """Attach a native menu item to the AppKit loop already owned by Tk."""

    def __init__(self, publish: Callable[[str], None]) -> None:
        self._publish = publish
        self._app = None
        self._bar = None
        self._item = None
        self._target = None

    def start(self) -> None:
        if self._item is not None:
            return
        try:
            from AppKit import NSImage, NSMenu, NSMenuItem, NSSquareStatusItemLength, NSStatusBar
            from Foundation import NSData, NSMakeSize

            # Sharing Tk's AppKit loop lets Quit remove just this status item.
            self._app = _enable_macos_accessory_mode()
            self._bar = NSStatusBar.systemStatusBar()
            self._item = self._bar.statusItemWithLength_(NSSquareStatusItemLength)
            buffer = BytesIO()
            _make_icon().save(buffer, format="PNG")
            image = NSImage.alloc().initWithData_(NSData(buffer.getvalue()))
            image.setSize_(NSMakeSize(18, 18))
            self._item.button().setImage_(image)
            self.status("Ready")
            self._target = _mac_menu_target_class().alloc().init()
            self._target.publish = self._publish
            menu = NSMenu.alloc().initWithTitle_("OS-Layer AI")
            menu.setAutoenablesItems_(False)
            for title, action in (("Control", "show"), ("Quit", "quit")):
                item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                    title, b"oslayerDesktopAction:", ""
                )
                item.setRepresentedObject_(action)
                item.setTarget_(self._target)
                menu.addItem_(item)
            self._item.setMenu_(menu)
        except Exception as exc:
            log_event(
                _LOGGER, logging.ERROR, "mac_desktop_tray_failed", error_type=type(exc).__name__
            )
            try:
                self.stop()
            except Exception as cleanup_error:
                log_event(
                    _LOGGER,
                    logging.ERROR,
                    "mac_desktop_tray_cleanup_failed",
                    error_type=type(cleanup_error).__name__,
                )
            raise TrayError(
                "Could not start the macOS menu bar. Run from a signed-in desktop session."
            ) from exc
        log_event(_LOGGER, logging.INFO, "mac_desktop_tray_started")

    def activate(self) -> None:
        if self._app is not None:
            self._app.activateIgnoringOtherApps_(True)

    def status(self, message: str) -> None:
        if self._item is not None:
            self._item.button().setToolTip_(f"OS-Layer AI - {message}"[:120])

    def stop(self) -> None:
        if self._target is not None:
            self._target.publish = None
        if self._item is not None:
            self._bar.removeStatusItem_(self._item)
            log_event(_LOGGER, logging.INFO, "mac_desktop_tray_stopped")
        self._item = self._bar = self._target = self._app = None


class WindowsDesktopTray:
    """Windows integrates pystray on its own loop, leaving Tk on the main thread."""

    def __init__(self, publish: Callable[[str], None], on_error: Callable[[str], None]) -> None:
        self._publish = publish
        self._on_error = on_error
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._closing = threading.Event()
        self._icon: Icon | None = None
        self._stop_lock = threading.Lock()
        self._stop_requested = False

    def start(self) -> None:
        try:
            from pystray import Icon, Menu, MenuItem

            self._icon = Icon(
                "oslayer",
                icon=_make_icon(),
                title="OS-Layer AI - Ready",
                menu=Menu(
                    MenuItem("Show", lambda: self._publish("show")),
                    MenuItem("Settings", lambda: self._publish("settings")),
                    MenuItem("Quit", lambda: self._publish("quit")),
                ),
            )
        except Exception as exc:
            raise TrayError("Could not create the Windows notification-area icon.") from exc
        self._thread = threading.Thread(target=self._run, name="oslayer-tray", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        def setup(icon: Icon) -> None:
            try:
                if not self._closing.is_set():
                    icon.visible = True
                    log_event(_LOGGER, logging.INFO, "desktop_tray_started")
            except Exception as exc:
                log_event(
                    _LOGGER,
                    logging.ERROR,
                    "desktop_tray_visibility_failed",
                    error_type=type(exc).__name__,
                )
                self._on_error("Could not show the Windows tray icon.")
            finally:
                self._ready.set()
            if self._closing.is_set():
                self._stop_icon()

        try:
            if self._icon:
                self._icon.run(setup=setup)
        except Exception as exc:
            log_event(_LOGGER, logging.ERROR, "desktop_tray_failed", error_type=type(exc).__name__)
        finally:
            self._ready.set()
            if not self._closing.is_set():
                self._on_error("The Windows tray stopped unexpectedly.")

    def status(self, message: str) -> None:
        if self._ready.is_set() and self._icon and not self._closing.is_set():
            try:
                self._icon.title = f"OS-Layer AI - {message}"[:120]
            except Exception as exc:
                log_event(
                    _LOGGER,
                    logging.WARNING,
                    "desktop_tray_status_failed",
                    error_type=type(exc).__name__,
                )

    def stop(self) -> None:
        self._closing.set()
        if self._thread and self._thread.is_alive():
            if self._ready.wait(2) and self._icon:
                self._stop_icon()
            self._thread.join(3)
            if self._thread.is_alive():
                raise TrayError("The Windows tray did not shut down in time.")
            log_event(_LOGGER, logging.INFO, "desktop_tray_stopped")

    def _stop_icon(self) -> None:
        with self._stop_lock:
            if self._stop_requested or self._icon is None:
                return
            self._stop_requested = True
        try:
            # Do not hold the lock while pystray joins its setup callback.
            self._icon.stop()
        except Exception as exc:
            with self._stop_lock:
                self._stop_requested = False
            raise TrayError("Could not release the Windows tray icon.") from exc
