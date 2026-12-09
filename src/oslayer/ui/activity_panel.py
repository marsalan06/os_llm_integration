"""Recent action outcomes in the desktop window."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from oslayer.core.action_history import ActionEntry, HistoryEvent
from oslayer.ui.style import THEME

if TYPE_CHECKING:
    import tkinter as tk


class ActivityPanel:
    def __init__(
        self,
        parent: tk.Misc,
        *,
        load: Callable[[int], None],
        clear: Callable[[int], None],
        confirm: Callable[[], bool],
    ) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._load = load
        self._clear = clear
        self._confirm = confirm
        self._token = 0
        self._pending = False
        self._refresh_needed = False
        self._visible = False
        self._frame = ttk.Frame(
            parent, padding=(THEME.panel_padding, 0, THEME.panel_padding, THEME.gap)
        )
        row = ttk.Frame(self._frame)
        row.pack(fill="x", pady=(0, 6))
        self._refresh = ttk.Button(row, text="Refresh", command=self.refresh)
        self._refresh.pack(side="left")
        self._clear_button = ttk.Button(row, text="Clear history", command=self._confirm_clear)
        self._clear_button.pack(side="left", padx=(4, 0))
        self._status = ttk.Label(self._frame, style="Muted.TLabel", wraplength=400)
        self._status.pack(fill="x", pady=(0, 4))
        self._notice = ttk.Label(self._frame, style="Muted.TLabel", wraplength=400)
        table = ttk.Frame(self._frame)
        table.pack(fill="both", expand=True)
        columns = ("time", "action", "target", "approval", "outcome")
        widths = (125, 64, 170, 76, 68)
        self._rows = ttk.Treeview(table, columns=columns, show="headings", selectmode="browse")
        for name, width in zip(columns, widths, strict=True):
            self._rows.heading(name, text=name.title())
            self._rows.column(name, width=width, minwidth=54, stretch=False)
        # A selected row shows its full path below the table, so the target can
        # yield space to the approval and outcome columns at small window sizes.
        fixed_width = sum(widths) - widths[2] + 2
        self._rows.bind(
            "<Configure>",
            lambda event: self._rows.column("target", width=max(54, event.width - fixed_width)),
            add="+",
        )
        vertical = ttk.Scrollbar(table, orient="vertical", command=self._rows.yview)
        horizontal = ttk.Scrollbar(table, orient="horizontal", command=self._rows.xview)
        self._rows.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        vertical.pack(side="right", fill="y")
        horizontal.pack(side="bottom", fill="x")
        self._rows.pack(fill="both", expand=True)
        self._rows.tag_configure("stripe", background=THEME.inset)
        self._target = tk.StringVar(master=self._frame)
        detail = ttk.Frame(self._frame)
        detail.pack(side="bottom", fill="x", pady=(THEME.gap, 0), before=table)
        ttk.Label(detail, text="Target", style="Muted.TLabel").pack(
            side="left", padx=(0, THEME.gap)
        )
        ttk.Entry(detail, textvariable=self._target, state="readonly").pack(fill="x", expand=True)
        self._rows.bind("<<TreeviewSelect>>", self._show_target, add="+")

    def _show_target(self, _event=None) -> None:
        selected = self._rows.selection()
        self._target.set(self._rows.set(selected[0], "target") if selected else "")

    def show(self) -> None:
        self._visible = True
        self._frame.pack(fill="both", expand=True)
        if not self._pending:
            self.refresh()

    def hide(self) -> None:
        self._visible = False
        self._frame.pack_forget()

    def refresh(self) -> None:
        if self._pending:
            return
        self._load(self._begin("Loading Activity history…"))

    def render(self, event: HistoryEvent) -> None:
        if event.kind == "save_failed":
            self._notice.configure(text=event.message)
            self._notice.pack(fill="x", before=self._rows.master, pady=(0, 4))
            return
        if event.kind == "saved":
            if self._visible:
                if self._pending:
                    self._refresh_needed = True
                else:
                    self.refresh()
            return
        if event.token != self._token:
            return
        self._pending = False
        self._buttons("normal")
        if not event.failed:
            self._display(event.entries)
        self._status.configure(text=event.message or ("" if event.entries else "No actions yet."))
        if self._visible and self._refresh_needed:
            self._refresh_needed = False
            self.refresh()

    def _confirm_clear(self) -> None:
        if not self._pending and self._confirm():
            self._clear(self._begin("Clearing Activity history…"))

    def _begin(self, status: str) -> int:
        self._pending = True
        self._refresh_needed = False
        self._token += 1
        self._buttons("disabled")
        self._status.configure(text=status)
        return self._token

    def _buttons(self, state: str) -> None:
        self._refresh.configure(state=state)
        self._clear_button.configure(state=state)

    def _display(self, entries: tuple[ActionEntry, ...]) -> None:
        self._rows.delete(*self._rows.get_children())
        self._target.set("")
        for index, entry in enumerate(entries):
            stamp = datetime.fromtimestamp(entry.occurred_at).strftime("%Y-%m-%d %H:%M")
            self._rows.insert(
                "",
                "end",
                tags=("stripe",) if index % 2 else (),
                values=(
                    stamp,
                    entry.action.replace("_", " ").capitalize(),
                    entry.target,
                    "Folder permission"
                    if entry.source == "folder_grant"
                    else entry.approval.replace("_", " ").capitalize(),
                    entry.outcome.replace("_", " ").capitalize(),
                ),
            )
