"""Retain only the result currently displayed by the desktop panel."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from oslayer.ui.style import PRIMARY_BUTTON, THEME, text_options

if TYPE_CHECKING:
    import tkinter as tk


class ResponseActions:
    def __init__(self, write: Callable[[str], None]) -> None:
        self._write = write
        self.answer: str | None = None

    def copy(self) -> str:
        if self.answer is None:
            return "There is no response to copy."
        try:
            self._write(self.answer)
        except OSError:
            return "Could not copy the response. Select and copy the text manually."
        return "Response copied."

    def close(self) -> None:
        self.answer = None


class ResponsePanel:
    def __init__(self, parent: tk.Misc, on_close: Callable[[], None]) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._frame = ttk.Frame(parent)
        self._actions = ResponseActions(self._copy)
        text_area = ttk.Frame(self._frame)
        text_area.pack(
            fill="both", expand=True, padx=THEME.panel_padding, pady=(THEME.small, THEME.gap)
        )
        self._body = tk.Text(
            text_area,
            width=40,
            height=7,
            wrap="word",
            state="disabled",
            takefocus=True,
            **text_options(),
        )
        scroll = ttk.Scrollbar(text_area, orient="vertical", command=self._body.yview)
        self._body.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self._body.pack(side="left", fill="both", expand=True)
        row = ttk.Frame(
            self._frame, padding=(THEME.panel_padding, 0, THEME.panel_padding, THEME.gap)
        )
        row.pack(side="bottom", fill="x", before=text_area)
        buttons = ttk.Frame(row)
        buttons.pack(side="right")
        ttk.Button(
            buttons,
            text="Copy",
            style=PRIMARY_BUTTON,
            command=lambda: self._status.configure(text=self._actions.copy()),
        ).pack(side="left", padx=(0, THEME.small))
        ttk.Button(buttons, text="Close", command=on_close).pack(side="left")
        self._status = ttk.Label(row)
        self._status.pack(side="left")

    def present(self, answer: str) -> None:
        self._actions.answer = answer
        self._set_body(answer)
        self._status.configure(text="")

    def show(self) -> None:
        if self._actions.answer is not None:
            self._frame.pack(fill="both", expand=True)

    def hide(self) -> None:
        self._frame.pack_forget()

    def close(self) -> None:
        self._actions.close()
        self._set_body("")
        self.hide()

    def _set_body(self, value: str) -> None:
        self._body.configure(state="normal")
        self._body.delete("1.0", "end")
        self._body.insert("1.0", value)
        self._body.configure(state="disabled")

    def _copy(self, answer: str) -> None:
        from tkinter import TclError

        try:
            self._frame.clipboard_clear()
            self._frame.clipboard_append(answer)
        except TclError as exc:
            raise OSError("Clipboard write failed") from exc
