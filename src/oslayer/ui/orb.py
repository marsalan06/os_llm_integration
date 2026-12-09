"""Amber Glass status indicator with a bounded, optional working animation."""

from __future__ import annotations

from enum import StrEnum
from importlib.resources import files
from os import getenv
from typing import TYPE_CHECKING

from oslayer.ui.style import STATUS_COLORS, THEME

if TYPE_CHECKING:
    import tkinter as tk


class OrbState(StrEnum):
    READY = "ready"
    WORKING = "working"
    APPROVAL = "approval"
    RESULT = "result"
    ERROR = "error"


def _load_orb(parent: tk.Misc, size: int):
    from PIL import Image, ImageTk

    asset = files("oslayer.ui").joinpath("assets", "amber-orb.png")
    try:
        with asset.open("rb") as stream, Image.open(stream) as source:
            image = source.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
    except OSError:
        return None
    return ImageTk.PhotoImage(image, master=parent)


class Orb:
    _FRAME_MS = 90

    def __init__(
        self, parent: tk.Misc, status_parent: tk.Misc, *, reduce_motion: bool | None = None
    ) -> None:
        import tkinter as tk
        from tkinter import ttk

        scale = max(1.0, min(3.0, parent.winfo_fpixels("1i") / 96))
        size = round(THEME.orb_size * scale)
        self._canvas = tk.Canvas(
            parent,
            width=size,
            height=size,
            background=THEME.surface,
            highlightthickness=0,
            borderwidth=0,
            takefocus=False,
        )
        self._canvas.pack(side="left")
        self._label = ttk.Label(
            status_parent,
            padding=(THEME.panel_padding, THEME.small),
            wraplength=400,
            style="Status.ready.TLabel",
        )
        self._label.pack(fill="x")
        self._image = _load_orb(self._canvas, size - 4)
        center = size / 2
        if self._image is not None:
            self._canvas.create_image(center, center, image=self._image)
            self._dot = None
        else:
            radius = size * 0.22
            self._dot = self._canvas.create_oval(
                center - radius, center - radius, center + radius, center + radius, width=0
            )
        self._ring = self._canvas.create_arc(
            2, 2, size - 2, size - 2, style="arc", width=1, extent=360, state="hidden"
        )
        self._reduce_motion = (
            getenv("OSLAYER_REDUCE_MOTION") == "1" if reduce_motion is None else reduce_motion
        )
        self._state = OrbState.READY
        self._angle = 0
        self._timer: str | None = None
        self._mapped = False
        self._canvas.bind("<Map>", self._map, add="+")
        self._canvas.bind("<Unmap>", self._unmap, add="+")
        self._canvas.bind("<Destroy>", self._unmap, add="+")
        self._draw_state()

    def render(self, message: str, state: OrbState | None = None) -> None:
        self._label.configure(text=message)
        if state is not None and state != self._state:
            self._state = state
            self._draw_state()
            self._manage_timer()

    def wrap_status(self, width: int) -> None:
        self._label.configure(wraplength=max(1, width - 2 * THEME.panel_padding))

    def _draw_state(self) -> None:
        color = STATUS_COLORS[self._state]
        self._label.configure(style=f"Status.{self._state.value}.TLabel")
        self._canvas.itemconfigure(
            self._ring,
            outline=color,
            start=self._angle if self._state is OrbState.WORKING else 0,
            extent=105 if self._state is OrbState.WORKING else 359,
            state="hidden" if self._state is OrbState.READY else "normal",
        )
        if self._dot is not None:
            self._canvas.itemconfigure(self._dot, fill=color)

    def _map(self, _event) -> None:
        self._mapped = True
        self._manage_timer()

    def _unmap(self, _event) -> None:
        self._mapped = False
        self._manage_timer()

    def _manage_timer(self) -> None:
        animating = self._mapped and self._state is OrbState.WORKING and not self._reduce_motion
        if animating and self._timer is None:
            self._timer = self._canvas.after(self._FRAME_MS, self._tick)
        elif not animating and self._timer is not None:
            self._canvas.after_cancel(self._timer)
            self._timer = None

    def _tick(self) -> None:
        self._timer = None
        if self._mapped and self._state is OrbState.WORKING:
            self._angle = (self._angle + 14) % 360
            self._canvas.itemconfigure(self._ring, start=self._angle)
        self._manage_timer()
