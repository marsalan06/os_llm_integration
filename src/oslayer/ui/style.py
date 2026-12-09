"""Semantic colors, spacing, and Tk widget styles for the desktop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tkinter import Tk


@dataclass(frozen=True, slots=True)
class DesktopTheme:
    canvas: str = "#0F111B"
    surface: str = "#1A1D2E"
    inset: str = "#22263A"
    hover: str = "#30354E"
    selection: str = "#3C4267"
    text: str = "#F3F1F7"
    muted: str = "#B6B9CF"
    disabled: str = "#9198B2"
    rim: str = "#7775E9"
    border: str = "#555C7E"
    accent: str = "#FFC356"
    focus: str = "#ADA8FF"
    error: str = "#FF8794"
    primary_text: str = "#151827"
    small: int = 4
    gap: int = 8
    panel_padding: int = 14
    nav_breakpoint: int = 560
    orb_size: int = 38
    body_font: str = "OSLayerBody"
    title_font: str = "OSLayerTitle"
    heading_font: str = "OSLayerHeading"


THEME = DesktopTheme()
TAB_BUTTON = "Nav.TButton"
SELECTED_TAB = "Selected.Nav.TButton"
PRIMARY_BUTTON = "Primary.TButton"
STATUS_COLORS = {
    "ready": THEME.muted,
    "working": THEME.focus,
    "approval": THEME.accent,
    "result": THEME.accent,
    "error": THEME.error,
}


def workspace_bounds(width: int, height: int, requested_height: int = 540) -> tuple[int, int, int]:
    """Return top offset, width and height of the centered workspace."""
    gutter = 20 if width < 720 else 36
    content_height = max(1, min(height - 32, max(160, requested_height), 540))
    return (height - content_height) // 2, max(1, min(width - 2 * gutter, 620)), content_height


def stack_navigation(content_width: int) -> bool:
    return content_width < THEME.nav_breakpoint


def text_options() -> dict[str, str | int]:
    """Style selectable read-only text, outside the TTK style system."""
    c = THEME
    return {
        "font": c.body_font,
        "background": c.inset,
        "foreground": c.text,
        "selectbackground": c.selection,
        "selectforeground": c.text,
        "insertbackground": c.text,
        "padx": c.gap,
        "pady": c.gap,
        "relief": "flat",
        "highlightthickness": 1,
        "highlightbackground": c.border,
        "highlightcolor": c.focus,
    }


def configure_theme(root: Tk) -> None:
    from tkinter import font, ttk

    if getattr(root, "_oslayer_fonts", None) is not None:
        return
    c = THEME
    default = font.nametofont("TkDefaultFont", root=root)
    family, size = default.actual("family"), max(10, abs(default.actual("size")))
    # Tk drops named fonts when their Python owners are collected.
    root._oslayer_fonts = (
        font.Font(root, name=c.body_font, family=family, size=size),
        font.Font(root, name=c.title_font, family=family, size=size + 3, weight="bold"),
        font.Font(root, name=c.heading_font, family=family, size=size, weight="bold"),
    )
    root.configure(background=c.canvas)
    root.option_add("*TCombobox*Listbox.background", c.inset)
    root.option_add("*TCombobox*Listbox.foreground", c.text)
    root.option_add("*TCombobox*Listbox.selectBackground", c.selection)
    root.option_add("*TCombobox*Listbox.selectForeground", c.text)
    root.option_add("*TCombobox*Listbox.font", c.body_font)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=c.body_font, foreground=c.text, background=c.surface)
    style.configure("TFrame", background=c.surface)
    style.configure("TLabel", background=c.surface, foreground=c.text)
    style.configure("Title.TLabel", font=c.title_font)
    style.configure("Muted.TLabel", foreground=c.muted)
    style.configure("TSeparator", background=c.border)
    for state, color in STATUS_COLORS.items():
        style.configure(f"Status.{state}.TLabel", foreground=color)

    style.configure(
        "TButton",
        width=0,
        padding=(10, 6),
        background=c.inset,
        foreground=c.text,
        bordercolor=c.border,
        lightcolor=c.inset,
        darkcolor=c.inset,
        focuscolor=c.focus,
    )
    style.map(
        "TButton",
        background=[("disabled", c.surface), ("pressed", c.selection), ("active", c.hover)],
        foreground=[("disabled", c.disabled)],
        bordercolor=[("focus", c.focus)],
    )
    style.configure(TAB_BUTTON, background=c.surface, bordercolor=c.surface, padding=(8, 6))
    style.configure(SELECTED_TAB, background=c.selection, foreground=c.accent, bordercolor=c.rim)
    style.map(
        SELECTED_TAB,
        foreground=[("disabled", c.muted), ("!disabled", c.accent)],
        background=[("disabled", c.inset), ("active", c.hover), ("!disabled", c.selection)],
        bordercolor=[("focus", c.focus)],
    )
    style.configure(
        PRIMARY_BUTTON,
        background=c.text,
        foreground=c.primary_text,
        bordercolor=c.text,
        lightcolor=c.text,
        darkcolor=c.text,
    )
    style.map(
        PRIMARY_BUTTON,
        background=[("disabled", c.inset), ("pressed", c.muted), ("active", c.accent)],
        foreground=[("disabled", c.disabled), ("!disabled", c.primary_text)],
        bordercolor=[("focus", c.focus)],
    )

    for name in ("TEntry", "TCombobox"):
        style.configure(
            name,
            padding=5,
            fieldbackground=c.inset,
            foreground=c.text,
            background=c.hover,
            bordercolor=c.border,
            insertcolor=c.text,
            selectbackground=c.selection,
            selectforeground=c.text,
            arrowcolor=c.muted,
            lightcolor=c.inset,
            darkcolor=c.inset,
        )
        style.map(
            name,
            fieldbackground=[("disabled", c.surface), ("readonly", c.inset)],
            foreground=[("disabled", c.disabled)],
            bordercolor=[("focus", c.focus)],
        )
    style.configure("TCheckbutton", indicatorcolor=c.inset, focuscolor=c.focus)
    style.map(
        "TCheckbutton",
        indicatorcolor=[("selected", c.accent)],
        background=[("active", c.hover)],
        foreground=[("disabled", c.disabled)],
    )
    style.configure(
        "TScrollbar",
        background=c.hover,
        troughcolor=c.inset,
        bordercolor=c.inset,
        arrowcolor=c.muted,
        lightcolor=c.hover,
        darkcolor=c.hover,
    )
    style.map("TScrollbar", background=[("active", c.selection)])
    style.configure(
        "Treeview",
        background=c.surface,
        fieldbackground=c.surface,
        foreground=c.text,
        bordercolor=c.border,
        rowheight=default.metrics("linespace") + c.gap,
    )
    style.map(
        "Treeview",
        background=[("selected", c.selection)],
        foreground=[("selected", c.text)],
        bordercolor=[("focus", c.focus)],
    )
    style.configure(
        "Treeview.Heading",
        background=c.inset,
        foreground=c.text,
        font=c.heading_font,
        relief="flat",
        padding=(c.gap, c.small),
    )
    style.map("Treeview.Heading", background=[("active", c.hover)])
