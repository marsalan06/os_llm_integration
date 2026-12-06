"""Shared colors and a bounded content area for the Tk desktop."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tkinter import Tk

CANVAS = "#edf2f7"
SURFACE = "#ffffff"
INK = "#182638"
MUTED = "#42566e"
BORDER = "#b9c6d6"
ACCENT = "#214e80"
SELECTION = "#dceaf9"


def workspace_bounds(width: int, height: int, requested_height: int = 540) -> tuple[int, int, int]:
    """Return top offset, width and height of the centered workspace."""
    gutter = 20 if width < 720 else 36
    content_height = max(1, min(height - 32, max(160, requested_height), 540))
    return (height - content_height) // 2, max(1, min(width - 2 * gutter, 620)), content_height


def configure_theme(root: Tk) -> None:
    from tkinter import ttk

    root.configure(background=CANVAS)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TFrame", background=SURFACE)
    style.configure("TLabel", background=SURFACE, foreground=INK)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("TCheckbutton", background=SURFACE, foreground=INK)
    style.map("TCheckbutton", background=[("active", SURFACE)])
    style.configure("TButton", width=0, padding=(10, 6), background=SURFACE, foreground=INK)
    style.map("TButton", background=[("pressed", SELECTION), ("active", CANVAS)])
    style.configure("Selected.TButton", background=SELECTION, foreground=ACCENT)
    style.map("Selected.TButton", background=[("active", SELECTION)])
    style.configure("Primary.TButton", background=ACCENT, foreground=SURFACE)
    style.map("Primary.TButton", background=[("active", "#183c64")])
    style.configure("TEntry", padding=5, fieldbackground=SURFACE, foreground=INK)
    style.configure("TCombobox", padding=5, fieldbackground=SURFACE, foreground=INK)
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
    style.configure("Workspace.TFrame", background=SURFACE, borderwidth=1, relief="solid")
