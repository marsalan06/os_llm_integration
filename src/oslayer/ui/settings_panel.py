"""Edit the settings already supported by the Stage 1 desktop runtime."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from oslayer.core.config import AppConfig, ConfigError
from oslayer.core.contracts import ActionMode
from oslayer.core.worker import WorkerError
from oslayer.platform.base import DesktopPlatformError
from oslayer.ui.style import PRIMARY_BUTTON, THEME

if TYPE_CHECKING:
    import tkinter as tk

    from oslayer.core.file_read import FileReadService


def settings_from_fields(
    current: AppConfig,
    hotkey: str,
    model: str,
    action: str,
    preload: bool,
    idle: str,
) -> AppConfig:
    try:
        config = replace(
            current,
            hotkey=hotkey.strip(),
            default_model=model.strip(),
            default_action=ActionMode(action),
            auto_load_model=preload,
            idle_unload_seconds=int(idle),
        )
    except ValueError as exc:
        raise ConfigError(
            "Choose a supported action and enter idle time in whole seconds."
        ) from exc
    config.validate()
    return config


class SettingsPanel:
    def __init__(
        self,
        parent: tk.Misc,
        save: Callable[[AppConfig, str], None],
        refresh: Callable[[], None],
        *,
        file_service: FileReadService | None = None,
    ) -> None:
        import tkinter as tk
        from tkinter import ttk

        self._frame = ttk.Frame(parent)
        self._viewport = tk.Canvas(
            self._frame,
            background=THEME.surface,
            highlightthickness=0,
            borderwidth=0,
            takefocus=False,
        )
        scrollbar = ttk.Scrollbar(self._frame, orient="vertical", command=self._viewport.yview)
        scrollbar.pack(side="right", fill="y")
        self._viewport.configure(yscrollcommand=scrollbar.set)
        self._viewport.pack(side="left", fill="both", expand=True)
        frame = ttk.Frame(
            self._viewport,
            padding=(THEME.panel_padding, THEME.small, THEME.panel_padding, THEME.gap),
        )
        content = self._viewport.create_window((0, 0), window=frame, anchor="nw")
        frame.bind(
            "<Configure>",
            lambda _: self._viewport.configure(scrollregion=self._viewport.bbox("all")),
            add="+",
        )
        self._viewport.bind(
            "<Configure>",
            lambda event: self._viewport.itemconfigure(content, width=event.width),
            add="+",
        )
        frame.columnconfigure(1, weight=1)
        self._save = save
        self._file_service = file_service
        self._config = AppConfig()
        self._hotkey = tk.StringVar(master=frame)
        self._model = tk.StringVar(master=frame)
        self._action = tk.StringVar(master=frame)
        self._idle = tk.StringVar(master=frame)
        self._instruction = tk.StringVar(master=frame)
        self._preload = tk.BooleanVar(master=frame)
        self._status = tk.StringVar(master=frame)
        self._recovery_notice = tk.StringVar(master=frame)
        model_field = ttk.Frame(frame)
        self._models = ttk.Combobox(
            model_field, textvariable=self._model, state="readonly", width=16
        )
        ttk.Button(model_field, text="Refresh", command=refresh).pack(
            side="right", padx=(THEME.small, 0)
        )
        self._models.pack(side="left", fill="x", expand=True)
        self._instruction_entry = ttk.Entry(frame, textvariable=self._instruction, state="disabled")
        # Track both combobox changes and the saved action assigned in show().
        self._action.trace_add("write", self._sync_instruction_state)
        fields = (
            ("Keyboard shortcut", ttk.Entry(frame, textvariable=self._hotkey)),
            ("Ollama model", model_field),
            (
                "Text action",
                ttk.Combobox(
                    frame,
                    textvariable=self._action,
                    values=tuple(ActionMode),
                    state="readonly",
                ),
            ),
            ("Idle seconds (0 = off)", ttk.Entry(frame, textvariable=self._idle)),
            ("Custom instruction (session)", self._instruction_entry),
        )
        for row, (label, widget) in enumerate(fields):
            ttk.Label(frame, text=label).grid(
                row=row, column=0, sticky="w", padx=THEME.gap, pady=THEME.small
            )
            widget.grid(row=row, column=1, sticky="ew", padx=THEME.gap, pady=THEME.small)
        ttk.Checkbutton(frame, variable=self._preload, text="Load model at startup").grid(
            row=5,
            columnspan=2,
            sticky="w",
            padx=8,
        )
        actions = ttk.Frame(frame)
        actions.grid(row=6, columnspan=2, sticky="w", padx=8, pady=8)
        ttk.Button(actions, text="Save", command=self._submit, style=PRIMARY_BUTTON).pack(
            side="left"
        )
        ttk.Label(frame, textvariable=self._status, wraplength=350).grid(row=7, columnspan=2)
        ttk.Label(frame, textvariable=self._recovery_notice, wraplength=350).grid(
            row=8,
            columnspan=2,
        )
        if file_service is not None:
            ttk.Label(frame, text="Folder permissions (session)").grid(
                row=9,
                column=0,
                sticky="w",
                padx=8,
                pady=4,
            )
            row = ttk.Frame(frame)
            row.grid(row=9, column=1, sticky="ew", padx=8, pady=4)
            self._folder_path = tk.StringVar(master=frame)
            self._folders = ttk.Combobox(
                row, state="readonly", width=16, textvariable=self._folder_path
            )
            self._revoke = ttk.Button(row, text="Revoke", command=self._revoke_folder)
            self._revoke.pack(side="right", padx=(THEME.small, 0))
            self._folders.pack(side="left", fill="x", expand=True)
            ttk.Entry(frame, textvariable=self._folder_path, state="readonly").grid(
                row=10,
                column=0,
                columnspan=2,
                sticky="ew",
                padx=THEME.gap,
                pady=(0, THEME.small),
            )

        # Focus can move to an off-screen field via Tab, including a child of a form row.
        def register_focus(widget) -> None:
            widget.bind("<FocusIn>", self._reveal_focus, add="+")
            for child in widget.winfo_children():
                register_focus(child)

        register_focus(frame)

    def _reveal_focus(self, event) -> None:
        viewport = self._viewport
        extent = viewport.bbox("all")
        if extent is None:
            return
        widget = event.widget
        top = viewport.canvasy(widget.winfo_rooty() - viewport.winfo_rooty())
        bottom = top + widget.winfo_height()
        visible_top = viewport.canvasy(0)
        visible_height = viewport.winfo_height()
        if top < visible_top:
            viewport.yview_moveto(top / max(1, extent[3]))
        elif bottom > visible_top + visible_height:
            viewport.yview_moveto((bottom - visible_height) / max(1, extent[3]))

    def set_recovery_notice(self, message: str) -> None:
        self._recovery_notice.set(message)

    def _sync_instruction_state(self, *_: str) -> None:
        state = "normal" if self._action.get() == ActionMode.CUSTOM.value else "disabled"
        self._instruction_entry.configure(state=state)

    def show(self, config: AppConfig, instruction: str) -> None:
        self._config = config
        self._hotkey.set(config.hotkey)
        self._model.set(config.default_model)
        self._action.set(config.default_action.value)
        self._idle.set(str(config.idle_unload_seconds))
        self._instruction.set(instruction)
        self._preload.set(config.auto_load_model)
        self._refresh_folders()
        self._frame.pack(fill="both", expand=True)

    def _refresh_folders(self) -> None:
        if self._file_service is None:
            return
        folders = self._file_service.folder_permissions()
        self._folders.configure(values=folders, state="readonly" if folders else "disabled")
        self._folders.set(folders[0] if folders else "No folder permissions")
        self._revoke.configure(state="normal" if folders else "disabled")

    def _revoke_folder(self) -> None:
        if self._file_service is not None:
            revoked = self._file_service.revoke_folder(self._folders.get())
            self._refresh_folders()
            self._status.set(
                "Folder permission revoked." if revoked else "Folder permission already ended."
            )

    def hide(self) -> None:
        self._frame.pack_forget()

    def loading_models(self) -> None:
        self._status.set("Checking local models…")

    def models(self, names: tuple[str, ...], message: str) -> None:
        self._models.configure(values=names)
        self._status.set(
            f"{message} Select Refresh to retry."
            if message
            else "Select an installed model."
            if names
            else "No local text models available. Install one in Ollama and select Refresh."
        )

    def _submit(self) -> None:
        try:
            config = settings_from_fields(
                self._config,
                self._hotkey.get(),
                self._model.get(),
                self._action.get(),
                self._preload.get(),
                self._idle.get(),
            )
            instruction = self._instruction.get().strip()
            if config.default_action is ActionMode.CUSTOM and not instruction:
                raise ConfigError("Enter an instruction for Custom mode.")
            self._save(config, instruction)
        except (ConfigError, DesktopPlatformError, WorkerError, OSError) as exc:
            self._status.set(str(exc))
        else:
            self._config = config
            self._status.set("Settings saved.")
