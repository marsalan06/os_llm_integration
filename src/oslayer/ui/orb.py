"""Inline request status for the shared desktop window."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import tkinter as tk


class Orb:
    def __init__(self, parent: tk.Misc) -> None:
        from tkinter import ttk

        self._label = ttk.Label(parent, padding=(14, 8), wraplength=390, style="Muted.TLabel")
        self._label.pack(fill="x")

    def render(self, message: str) -> None:
        self._label.configure(text=message)
