"""Standalone tray lifecycle for the first desktop slice."""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

from oslayer.utils.logging import log_event

if TYPE_CHECKING:
    from PIL import Image
    from pystray import Icon, MenuItem

_LOGGER = logging.getLogger(__name__)
_IS_MACOS = sys.platform == "darwin"


class TrayError(RuntimeError):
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


def _enable_macos_accessory_mode() -> None:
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
            "Could not enable the macOS menu bar. Run --tray from a signed-in desktop session."
        ) from exc
    log_event(_LOGGER, logging.DEBUG, "tray_macos_accessory_enabled")


def _make_icon() -> Image.Image:
    """Build a high-contrast icon with no external asset dependency."""
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    draw.ellipse((5, 5, 58, 58), fill="#173452", outline="#ffffff", width=3)
    draw.ellipse((23, 23, 40, 40), fill="#ffffff")
    return image
