"""Compose desktop adapters and drain UI events on the Tk owner thread."""

from __future__ import annotations

import logging
from collections.abc import Callable
from queue import Empty, SimpleQueue
from threading import Lock

from oslayer.core.action_history import ActionHistory, HistoryEvent
from oslayer.core.config import AppConfig, ConfigStore
from oslayer.core.contracts import AppState
from oslayer.core.desktop_file_read import FileReadEvent
from oslayer.core.desktop_session import DesktopEvent, DesktopSession
from oslayer.core.file_read import FileReadService
from oslayer.platform.base import DesktopPlatformError, Trigger
from oslayer.ui.activity_panel import ActivityPanel
from oslayer.ui.file_read_panel import FileReadPanel
from oslayer.ui.orb import Orb, OrbState
from oslayer.ui.response_panel import ResponsePanel
from oslayer.ui.settings_panel import SettingsPanel
from oslayer.ui.style import (
    PRIMARY_BUTTON,
    SELECTED_TAB,
    TAB_BUTTON,
    THEME,
    configure_theme,
    stack_navigation,
    workspace_bounds,
)
from oslayer.ui.tray import MacDesktopTray, WindowsDesktopTray
from oslayer.utils.logging import log_event

_LOG = logging.getLogger(__name__)
DesktopMessage = DesktopEvent | FileReadEvent | HistoryEvent


def _pick_text_file(parent) -> str:
    from tkinter.filedialog import askopenfilename

    return askopenfilename(
        parent=parent,
        title="Select a text file",
        filetypes=[
            ("Text files", ("*.txt", "*.TXT")),
        ],
    )


def _confirm_clear_history(parent) -> bool:
    from tkinter.messagebox import askyesno

    return askyesno(
        "Clear Activity history?",
        "Delete all saved actions from this device?",
        parent=parent,
        default="no",
    )


class EventDrain:
    """Background callbacks only enqueue; the Tk scheduler alone calls render."""

    def __init__(
        self,
        schedule: Callable[[int, Callable[[], None]], object],
        render: Callable[[DesktopMessage], None],
        on_render_error: Callable[[], None] | None = None,
    ) -> None:
        self._queue = SimpleQueue[DesktopMessage]()
        self._schedule = schedule
        self._render = render
        self._on_render_error = on_render_error
        self._closed = False
        self._gate = Lock()

    def post(self, event: DesktopMessage) -> None:
        with self._gate:
            if not self._closed:
                self._queue.put(event)

    def start(self) -> None:
        self._schedule(0, self.drain)

    def drain(self) -> None:
        # Bound each pass so Tk can service its own input between batches.
        for _ in range(32):
            if self._closed:
                return
            try:
                event = self._queue.get_nowait()
            except Empty:
                break
            try:
                self._render(event)
            except Exception as exc:
                log_event(
                    _LOG,
                    logging.ERROR,
                    "desktop_render_failed",
                    event_kind=event.kind,
                    error_type=type(exc).__name__,
                )
                # Reporting uses a direct callback rather than putting a
                # second render event on this queue.
                if not self._closed and self._on_render_error:
                    try:
                        self._on_render_error()
                    except Exception as notice_error:
                        log_event(
                            _LOG,
                            logging.ERROR,
                            "desktop_render_notice_failed",
                            error_type=type(notice_error).__name__,
                        )
        if not self._closed:
            self._schedule(40, self.drain)

    def close(self) -> None:
        with self._gate:
            self._closed = True
            while not self._queue.empty():
                self._queue.get_nowait()


def run_desktop(
    store: ConfigStore,
    *,
    capture: Callable[[], str],
    make_trigger: Callable[[str, Callable[[str], None]], Trigger],
    development: bool,
    file_service: FileReadService | None = None,
    action_history: ActionHistory | None = None,
) -> None:
    config, invalid_original = store.load_desktop()
    try:
        import tkinter as tk
        from tkinter import ttk
    except ImportError as exc:
        raise DesktopPlatformError(
            "This Python installation has no Tk support. Install Tk for this Python version."
        ) from exc
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise DesktopPlatformError(
            "Could not open the desktop UI. Run from a signed-in desktop session."
        ) from exc

    root.withdraw()
    root.title("OS-Layer AI" if not development else "OS-Layer AI development")
    trigger: Trigger | None = None
    tray: MacDesktopTray | WindowsDesktopTray | None = None
    instruction = ""
    state = AppState.IDLE
    model_status = ""
    startup_shortcut_error = ""
    closing = False
    fatal_message = ""
    settings_open = False
    file_open = False
    file_token: int | None = None
    file_panel: FileReadPanel | None = None
    activity_panel: ActivityPanel | None = None
    activity_open = False
    orb_states = {
        AppState.IDLE: OrbState.READY,
        AppState.THINKING: OrbState.WORKING,
        AppState.RESULT: OrbState.RESULT,
        AppState.ERROR: OrbState.ERROR,
    }

    def hide_activity() -> None:
        nonlocal activity_open
        if activity_open and activity_panel is not None:
            activity_open = False
            activity_panel.hide()
            activity_button.configure(style=TAB_BUTTON)

    def open_activity() -> None:
        nonlocal activity_open, settings_open
        if activity_panel is None or activity_open:
            return
        hide_file()
        settings_open = False
        settings.hide()
        response.hide()
        response_button.configure(style=TAB_BUTTON)
        settings_button.configure(style=TAB_BUTTON)
        activity_button.configure(style=SELECTED_TAB)
        activity_open = True
        activity_panel.show()
        root.after_idle(layout_workspace)

    def load_activity(token: int) -> None:
        if session.history is not None:
            session.history.recent(token)

    def clear_activity(token: int) -> None:
        if session.history is not None:
            session.history.clear(token)

    def decide_file(token: int, allow: bool) -> None:
        if session.file_read is not None:
            session.file_read.decide(token, allow=allow)

    def allow_file_folder(token: int) -> None:
        if session.file_read is not None:
            session.file_read.decide(token, allow=True, folder=True)

    def cancel_file(token: int) -> None:
        if session.file_read is not None:
            session.file_read.cancel(token)

    def hide_file() -> None:
        nonlocal file_open
        if file_open and file_panel is not None:
            file_open = False
            file_panel.hide()
            file_button.configure(style=TAB_BUTTON)
            if file_token is not None and session.file_read is not None:
                session.file_read.cancel(file_token)
            orb.render(ready_message(), OrbState.READY)

    def close_window() -> None:
        if file_open or activity_open:
            close_settings()
        root.withdraw()

    def open_file() -> None:
        nonlocal file_open, settings_open, file_token, state
        reader = session.file_read
        if file_panel is None or reader is None:
            return
        token = session.begin_file_read()
        if token is None:
            orb.render("OS-Layer AI is already processing another request.")
            return
        file_token = token
        file_open = True
        hide_activity()
        settings_open = False
        settings.hide()
        response.close()
        state = AppState.IDLE
        settings_button.configure(style=TAB_BUTTON)
        response_button.configure(style=TAB_BUTTON)
        file_button.configure(style=SELECTED_TAB, state="disabled")
        file_panel.begin(token)
        root.after_idle(layout_workspace)
        path = ""
        try:
            path = _pick_text_file(root)
        finally:
            if path:
                file_panel.preparing(token)
            reader.selected(token, path)

    def activate() -> None:
        session.activate(instruction)

    def error(message: str) -> None:
        events.post(DesktopEvent("state", message, AppState.ERROR))

    def show_window() -> None:
        if root.state() in ("withdrawn", "iconic"):
            root.deiconify()

    def show_from_tray() -> None:
        show_window()
        if isinstance(tray, MacDesktopTray):
            tray.activate()
        root.lift()

    def open_settings() -> None:
        nonlocal settings_open
        show_window()
        if settings_open:
            return
        hide_file()
        hide_activity()
        settings.show(config, instruction)
        settings_open = True
        response.hide()
        settings_button.configure(style=SELECTED_TAB)
        response_button.configure(style=TAB_BUTTON)
        refresh_models()
        root.after_idle(layout_workspace)

    def close_settings() -> None:
        nonlocal settings_open
        settings_open = False
        hide_file()
        hide_activity()
        settings.hide()
        response.show()
        response_button.configure(style=SELECTED_TAB)
        settings_button.configure(style=TAB_BUTTON)
        root.after_idle(layout_workspace)

    def refresh_models() -> None:
        settings.loading_models()
        session.list_models()

    def ready_message() -> str:
        if startup_shortcut_error:
            return startup_shortcut_error
        if development:
            return "Copy some text, then select Process copied text."
        return f"Copy some text, then press {config.hotkey}."

    def idle_tray_status() -> str:
        if startup_shortcut_error:
            return "Shortcut unavailable. Open Control."
        return model_status or "Ready"

    def close_result() -> None:
        nonlocal state
        response.close()
        state = AppState.IDLE
        orb.render(ready_message(), OrbState.READY)
        if tray:
            tray.status(idle_tray_status())
        if not development:
            root.withdraw()
        root.after_idle(layout_workspace)

    def persist(candidate: AppConfig) -> None:
        nonlocal invalid_original
        if invalid_original is None:
            store.save(candidate)
        else:
            store.save_recovered(candidate, invalid_original)
            invalid_original = None

    def save(candidate: AppConfig, custom_instruction: str) -> None:
        nonlocal trigger, config, instruction, startup_shortcut_error
        replacement = None
        if not development and (trigger is None or candidate.hotkey != config.hotkey):
            proposed = make_trigger(candidate.hotkey, error)
            binding = getattr(proposed, "binding", None)
            if binding is None or binding != getattr(trigger, "binding", None):
                # Admit the replacement before touching the working registration.
                # Its callback stays inactive until the save has succeeded.
                proposed.start(lambda: activate() if trigger is proposed else None)
                replacement = proposed
        try:
            recovering = invalid_original is not None
            session.apply_settings(candidate, persist)
        except Exception:
            if replacement:
                try:
                    replacement.stop()
                except DesktopPlatformError as exc:
                    log_event(
                        _LOG, logging.ERROR, "hotkey_rollback_failed", error_type=type(exc).__name__
                    )
                    error("Could not release the proposed shortcut. Restart OS-Layer AI.")
            raise
        config, instruction = candidate, custom_instruction
        if replacement:
            previous, trigger = trigger, replacement
            if startup_shortcut_error:
                startup_shortcut_error = ""
                orb.render(ready_message(), OrbState.READY)
                if tray:
                    tray.status(idle_tray_status())
            if previous:
                try:
                    previous.stop()
                except DesktopPlatformError as exc:
                    error(str(exc))
        if recovering:
            settings.set_recovery_notice("The previous invalid settings were backed up.")
        log_event(_LOG, logging.INFO, "desktop_settings_saved")

    def quit_app() -> None:
        nonlocal closing
        if not closing:
            closing = True
            hide_file()
            events.close()
            root.quit()

    def render(event: DesktopMessage) -> None:
        nonlocal state, model_status, fatal_message, file_token
        if isinstance(event, FileReadEvent):
            if file_panel is not None and event.token == file_token:
                if event.kind == "result":
                    file_token = None
                    file_button.configure(state="normal")
                file_panel.render(event)
        elif isinstance(event, HistoryEvent):
            if event.kind == "save_failed" and file_panel is not None:
                file_panel.history_failed(event.token, event.message)
            if activity_panel is not None:
                activity_panel.render(event)
        elif event.kind == "quit":
            quit_app()
        elif event.kind == "fatal":
            fatal_message = event.message
            quit_app()
        elif event.kind == "show":
            show_from_tray()
        elif event.kind == "models":
            settings.models(event.models, event.message)
            root.after_idle(layout_workspace)
        elif event.kind == "busy":
            if state is AppState.THINKING or file_open:
                orb.render(event.message)
        elif event.kind == "model":
            model_status = event.message
            if tray and state is not AppState.THINKING:
                tray.status(idle_tray_status())
        elif event.state is not None:
            if file_open and file_token is not None:
                return
            state = event.state
            if state is AppState.THINKING:
                if file_open or activity_open:
                    close_settings()
                response.close()
            visual_state = (
                OrbState.ERROR
                if state is AppState.IDLE and startup_shortcut_error
                else orb_states[state]
            )
            orb.render(ready_message() if state is AppState.IDLE else event.message, visual_state)
            if state is not AppState.IDLE:
                show_window()
            if event.answer is not None:
                response.present(event.answer)
                if not settings_open and not file_open and not activity_open:
                    response.show()
            root.after_idle(layout_workspace)
            if tray:
                title = {
                    AppState.IDLE: idle_tray_status(),
                    AppState.THINKING: "Thinking",
                    AppState.RESULT: "Response ready",
                    AppState.ERROR: "Needs attention",
                }
                tray.status(title[state])

    def show_render_error() -> None:
        show_window()
        orb.render("Could not update the desktop view. Try again or use Quit.", OrbState.ERROR)

    events = EventDrain(root.after, render, show_render_error)

    def callback_error(exc_type, _exc, _traceback) -> None:
        log_event(_LOG, logging.ERROR, "desktop_ui_callback_failed", error_type=exc_type.__name__)
        error("A desktop action failed. Try again or restart OS-Layer AI.")

    try:
        configure_theme(root)
        root.geometry("580x460")
        root.minsize(490, 450)
        workspace = tk.Frame(
            root,
            background=THEME.surface,
            highlightthickness=1,
            highlightbackground=THEME.rim,
            highlightcolor=THEME.rim,
        )
        stacked: bool | None = None

        def layout_workspace(width: int | None = None, height: int | None = None) -> None:
            nonlocal stacked
            if closing:
                return
            # Size for the active view. A just-hidden frame can retain its
            # requested geometry until Tk finishes the next idle layout.
            requested_height = (
                430
                if settings_open or file_open or activity_open
                else 330
                if state is AppState.RESULT
                else 190
            )
            top, content_width, content_height = workspace_bounds(
                width or root.winfo_width(),
                height or root.winfo_height(),
                requested_height,
            )
            workspace.place(relx=0.5, y=top, anchor="n", width=content_width, height=content_height)
            wrap_header = stack_navigation(content_width)
            if stacked != wrap_header:
                stacked = wrap_header
                brand.grid(row=0, column=0, columnspan=2 if stacked else 1, sticky="w")
                navigation.grid(
                    row=1 if stacked else 0,
                    column=0 if stacked else 1,
                    columnspan=2 if stacked else 1,
                    sticky="w" if stacked else "e",
                )
            orb.wrap_status(content_width)

        def resize_workspace(event) -> None:
            if event.widget is root:
                layout_workspace(event.width, event.height)

        header = ttk.Frame(
            workspace, padding=(THEME.panel_padding, THEME.gap, THEME.panel_padding, THEME.small)
        )
        header.pack(fill="x")
        header.columnconfigure(1, weight=1)
        brand = ttk.Frame(header)
        navigation = ttk.Frame(header)
        ttk.Separator(workspace).pack(fill="x", padx=THEME.panel_padding)
        controls = ttk.Frame(
            workspace, padding=(THEME.panel_padding, THEME.small, THEME.panel_padding, 0)
        )
        if development:
            controls.pack(fill="x")
        orb = Orb(brand, workspace)
        ttk.Label(brand, text="OS-Layer AI", style="Title.TLabel").pack(
            side="left", padx=(THEME.gap, 0)
        )
        response_button = ttk.Button(
            navigation, text="Response", command=close_settings, style=SELECTED_TAB, width=0
        )
        response_button.pack(side="left")
        settings_button = ttk.Button(
            navigation, text="Settings", command=open_settings, style=TAB_BUTTON, width=0
        )
        settings_button.pack(side="left", padx=(4, 0))
        body = ttk.Frame(workspace)
        body.pack(fill="both", expand=True)
        response = ResponsePanel(body, close_result)
        settings = SettingsPanel(body, save, refresh_models, file_service=file_service)
        if file_service is not None:
            file_button = ttk.Button(
                navigation, text="Read file", command=open_file, style=TAB_BUTTON, width=0
            )
            file_button.pack(side="left", padx=(4, 0))
            file_panel = FileReadPanel(
                body,
                decide=decide_file,
                cancel=cancel_file,
                close=close_settings,
                status=orb.render,
                allow_folder=allow_file_folder,
            )
        if action_history is not None:
            activity_button = ttk.Button(
                navigation, text="Activity", command=open_activity, style=TAB_BUTTON, width=0
            )
            activity_button.pack(side="left", padx=(4, 0))
            activity_panel = ActivityPanel(
                body,
                load=load_activity,
                clear=clear_activity,
                confirm=lambda: _confirm_clear_history(root),
            )
        if invalid_original is not None:
            settings.set_recovery_notice(
                "Settings are invalid. Safe defaults are active. Save to back up the old file."
            )
            log_event(_LOG, logging.WARNING, "desktop_settings_recovery_started")
        root.protocol("WM_DELETE_WINDOW", close_window)
        layout_workspace(580, 460)
        root.bind("<Configure>", resize_workspace, add="+")
    except tk.TclError as exc:
        root.destroy()
        raise DesktopPlatformError("Could not initialize the desktop controls.") from exc
    session = DesktopSession(
        config,
        capture=capture,
        publish=events.post,
        file_service=file_service,
        action_history=action_history,
    )
    root.report_callback_exception = callback_error
    try:
        session.start()
        if development:
            from oslayer.platform.dev.hotkey import DevTrigger

            dev_trigger = DevTrigger()
            trigger = dev_trigger
            trigger.start(activate)
            tray = MacDesktopTray(lambda action: events.post(DesktopEvent(action)))
            tray.start()
            ttk.Button(controls, text="Quit", command=quit_app, width=0).pack(side="right")
            ttk.Button(
                controls,
                text="Process copied text",
                command=dev_trigger.activate,
                style=PRIMARY_BUTTON,
                width=0,
            ).pack(side="right", padx=(4, 6))
        else:
            tray = WindowsDesktopTray(
                lambda action: events.post(DesktopEvent(action)),
                lambda message: events.post(DesktopEvent("fatal", message)),
            )
            tray.start()
            try:
                trigger = make_trigger(config.hotkey, error)
                trigger.start(activate)
            except DesktopPlatformError as exc:
                trigger = None
                # Keep startup in the tray. The pending Ready event shows the
                # registration error in Control, where the shortcut can be changed.
                startup_shortcut_error = str(exc)
                log_event(
                    _LOG,
                    logging.WARNING,
                    "desktop_shortcut_unavailable",
                    error_type=type(exc).__name__,
                )
        events.start()
        root.mainloop()
        if fatal_message:
            raise DesktopPlatformError(fatal_message)
    finally:
        events.close()
        shutdown_errors = []
        for stop in (trigger.stop if trigger else None, tray.stop if tray else None, session.stop):
            if stop is not None:
                try:
                    stop()
                except Exception as exc:
                    shutdown_errors.append(exc)
                    log_event(
                        _LOG,
                        logging.ERROR,
                        "desktop_shutdown_failed",
                        error_type=type(exc).__name__,
                    )
        root.destroy()
        if shutdown_errors:
            raise DesktopPlatformError(
                "A desktop component did not shut down cleanly."
            ) from shutdown_errors[0]
        log_event(_LOG, logging.INFO, "desktop_stopped")
