"""Present file approval and its result inside the existing desktop window."""

from __future__ import annotations

from collections.abc import Callable
from math import ceil
from time import monotonic
from typing import TYPE_CHECKING

from oslayer.core.desktop_file_read import FileReadEvent
from oslayer.core.file_read import FileReadCode
from oslayer.ui.orb import OrbState
from oslayer.ui.style import PRIMARY_BUTTON, THEME, text_options

if TYPE_CHECKING:
    import tkinter as tk


class FileReadPanel:
    def __init__(
        self,
        parent: tk.Misc,
        *,
        decide: Callable[[int, bool], None],
        cancel: Callable[[int], None],
        close: Callable[[], None],
        status: Callable[[str, OrbState], None],
        allow_folder: Callable[[int], None] | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._decide = decide
        self._cancel = cancel
        self._status = status
        self._allow_folder = allow_folder
        self._clock = clock
        self.token: int | None = None
        self._completed_token: int | None = None
        self._deadline: float | None = None
        self._cancel_requested = False
        self._awaiting_approval = False
        self._can_grant_folder = False
        self._frame = ttk.Frame(
            parent, padding=(THEME.panel_padding, 0, THEME.panel_padding, THEME.gap)
        )
        self._path_value = tk.StringVar(master=self._frame)
        self._path = ttk.Entry(self._frame, textvariable=self._path_value, state="readonly")
        self._path.pack(fill="x", pady=(0, THEME.gap))
        self._scope = ttk.Frame(self._frame)
        self._scope_label = ttk.Label(
            self._scope,
            text="Folder permission covers .txt files directly in this folder until Quit.",
            wraplength=400,
            style="Muted.TLabel",
        )
        self._scope_label.pack(fill="x")
        self._folder_value = tk.StringVar(master=self._scope)
        ttk.Entry(self._scope, textvariable=self._folder_value, state="readonly").pack(fill="x")
        self._history_notice = ttk.Label(self._frame, wraplength=400, style="Muted.TLabel")
        row = ttk.Frame(self._frame)
        row.pack(fill="x")
        self._allow = ttk.Button(
            row, text="Allow once", style=PRIMARY_BUTTON, command=lambda: self._decision(True)
        )
        self._folder = ttk.Button(row, text="Allow for this folder", command=self._grant_folder)
        self._deny = ttk.Button(row, text="Deny", command=lambda: self._decision(False))
        self._cancel_button = ttk.Button(row, text="Cancel", command=self._cancel_current)
        self._controls = (
            self._allow,
            self._folder,
            self._deny,
            self._cancel_button,
            ttk.Button(row, text="Close", command=close),
        )
        self._fit_controls(400)
        self._frame.bind("<Configure>", lambda event: self._fit_controls(event.width), add="+")
        self._result = ttk.Frame(self._frame)
        self._text = tk.Text(
            self._result,
            height=7,
            wrap="word",
            state="disabled",
            takefocus=True,
            **text_options(),
        )
        scroll = ttk.Scrollbar(self._result, orient="vertical", command=self._text.yview)
        self._text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self._text.pack(side="left", fill="both", expand=True)

    def begin(self, token: int) -> None:
        self.token = token
        self._completed_token = None
        self._history_notice.pack_forget()
        self._deadline = None
        self._cancel_requested = False
        self._path_value.set("")
        self._folder_value.set("")
        self._scope.pack_forget()
        self._show_text(None)
        self._buttons(cancel=True)
        self._frame.pack(fill="both", expand=True)
        self._status("Select a text file.", OrbState.READY)

    def preparing(self, token: int) -> None:
        if self.token == token:
            self._status("Checking the selected file…", OrbState.WORKING)

    def hide(self) -> None:
        self.token = None
        self._completed_token = None
        self._history_notice.pack_forget()
        self._deadline = None
        self._frame.pack_forget()
        self._path_value.set("")
        self._folder_value.set("")
        self._scope.pack_forget()
        self._show_text(None)

    def history_failed(self, token: int, message: str) -> None:
        if self._completed_token == token:
            self._history_notice.configure(text=message)
            self._history_notice.pack(fill="x")

    def render(self, event: FileReadEvent) -> None:
        if self.token != event.token:
            return
        if self._cancel_requested and event.kind in ("preview", "reading"):
            return
        if event.preview is not None:
            self._path_value.set(event.preview.path)
            if event.preview.folder_grant_id is not None:
                self._status("Using this session's folder permission…", OrbState.WORKING)
                self._buttons(cancel=True)
                return
            self._status("Waiting for approval…", OrbState.APPROVAL)
            folder = event.preview.folder
            can_grant = folder is not None and self._allow_folder is not None
            if can_grant:
                self._folder_value.set(folder)
                self._scope.pack(fill="x", after=self._path, pady=(0, 6))
            self._buttons(approve=True, cancel=True, folder=can_grant)
            self._schedule(event.token, event.preview.deadline, self._cancel_current)
        elif event.kind == "reading" and event.deadline is not None:
            self._status(
                "Reading with folder permission…" if event.reused_folder_grant else "Reading…",
                OrbState.WORKING,
            )
            self._schedule(event.token, event.deadline, self._show_timeout)
        elif event.kind == "cancelling":
            self._status("Cancelled. Waiting for the file operation to finish.", OrbState.READY)
        elif event.result is not None:
            self._deadline = None
            self._completed_token = event.token
            self.token = None
            self._buttons()
            if self._cancel_requested and event.result.code is FileReadCode.SUCCESS:
                self._status("File read cancelled.", OrbState.READY)
                self._show_text(None)
            else:
                state = OrbState.ERROR
                if event.result.code is FileReadCode.SUCCESS:
                    state = OrbState.RESULT
                elif event.result.code in (FileReadCode.DENIED, FileReadCode.CANCELLED):
                    state = OrbState.READY
                self._status(event.result.message, state)
                self._show_text(event.result.text)

    def _decision(self, allow: bool) -> None:
        token = self.token
        if token is not None and self._awaiting_approval:
            self._deadline = None
            self._buttons(cancel=allow)
            self._decide(token, allow)

    def _grant_folder(self) -> None:
        if self.token is not None and self._can_grant_folder and self._allow_folder is not None:
            self._deadline = None
            self._buttons(cancel=True)
            self._allow_folder(self.token)

    def _cancel_current(self) -> None:
        if self.token is not None:
            self._cancel_requested = True
            self._deadline = None
            self._buttons()
            self._cancel(self.token)

    def _show_timeout(self) -> None:
        self._buttons()
        self._status("Timed out. Waiting for the file operation to finish.", OrbState.ERROR)

    def _fit_controls(self, width: int) -> None:
        inner = max(1, width - 2 * THEME.panel_padding)
        self._scope_label.configure(wraplength=inner)
        columns = len(self._controls)
        if sum(widget.winfo_reqwidth() + THEME.small for widget in self._controls) > inner:
            columns = 2
        for index, widget in enumerate(self._controls):
            widget.grid(
                row=index // columns,
                column=index % columns,
                sticky="w",
                padx=(0, THEME.small),
                pady=(0, THEME.small),
            )

    def _schedule(self, token: int, deadline: float, expired: Callable[[], None]) -> None:
        self._deadline = deadline

        def check() -> None:
            if self.token == token and self._deadline == deadline:
                remaining = deadline - self._clock()
                if remaining > 0:
                    self._frame.after(max(1, ceil(remaining * 1000)), check)
                else:
                    self._deadline = None
                    expired()

        check()

    def _buttons(
        self, *, approve: bool = False, cancel: bool = False, folder: bool = False
    ) -> None:
        self._awaiting_approval = approve
        self._can_grant_folder = folder
        for widget in (self._allow, self._deny):
            widget.configure(state="normal" if approve else "disabled")
        self._cancel_button.configure(state="normal" if cancel else "disabled")
        self._folder.configure(state="normal" if folder else "disabled")

    def _show_text(self, value: str | None) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        if value is not None:
            self._text.insert("1.0", value)
            self._result.pack(fill="both", expand=True, pady=(8, 0))
        else:
            self._result.pack_forget()
        self._text.configure(state="disabled")
