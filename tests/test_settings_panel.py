import sys
from dataclasses import replace
from types import SimpleNamespace

import pytest

from oslayer.core.config import AppConfig, ConfigError, ConfigStore
from oslayer.core.contracts import ActionMode
from oslayer.ui.settings_panel import SettingsPanel, settings_from_fields


def test_valid_settings_round_trip(tmp_path):
    store = ConfigStore(tmp_path / "settings.json")
    config = settings_from_fields(AppConfig(), "ctrl+f9", "local", "rewrite", True, "45")
    store.save(config)
    assert store.load() == config
    assert config.default_action is ActionMode.REWRITE
    assert config.idle_unload_seconds == 45


@pytest.mark.parametrize(
    ("action", "idle"), [("bad", "1"), ("summarize", "-1"), ("rewrite", "NaN")]
)
def test_invalid_settings_preserve_current_values(action, idle):
    original = AppConfig()
    with pytest.raises(ConfigError):
        settings_from_fields(original, "ctrl+f9", "new", action, False, idle)
    assert original.default_model == ""


def test_custom_instruction_editing_and_session_folder_revocation(monkeypatch):
    class Variable:
        value = ""
        on_write = None

        def __init__(self, **_options): ...

        def get(self):
            return self.value

        def set(self, value):
            self.value = value
            if self.on_write is not None:
                self.on_write("variable", "", "write")

        def trace_add(self, mode, callback):
            assert mode == "write"
            self.on_write = callback

    class Widget:
        value = ""

        def __init__(self, _parent, **options):
            self.options = options

        def configure(self, **options):
            self.options.update(options)

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

        def pack(self, **_options): ...

        def grid(self, **_options): ...

        def columnconfigure(self, *_args, **_options): ...
        def bind(self, *_args, **_options): ...
        def create_window(self, *_args, **_options):
            return 1

        def yview(self, *_args): ...
        def winfo_children(self):
            return ()

    ttk = SimpleNamespace(
        **dict.fromkeys(
            ("Frame", "Combobox", "Button", "Entry", "Label", "Checkbutton", "Scrollbar"), Widget
        )
    )
    monkeypatch.setitem(
        sys.modules,
        "tkinter",
        SimpleNamespace(
            ttk=ttk,
            Canvas=Widget,
            StringVar=Variable,
            BooleanVar=Variable,
        ),
    )
    grants = ["/first", "/second"]

    def revoke(path):
        grants.remove(path)
        return True

    panel = SettingsPanel(
        object(),
        save=lambda *_: None,
        refresh=lambda: None,
        file_service=SimpleNamespace(
            folder_permissions=lambda: tuple(grants), revoke_folder=revoke
        ),
    )
    entry = panel._instruction_entry

    assert entry.options["state"] == "disabled"
    panel.show(replace(AppConfig(), default_action=ActionMode.CUSTOM), "Keep this draft")
    assert entry.options["state"] == "normal"
    for action in (
        ActionMode.SUMMARIZE,
        ActionMode.REWRITE,
        ActionMode.EXPLAIN,
        ActionMode.FIX_GRAMMAR,
    ):
        panel._action.set(action.value)
        assert entry.options["state"] == "disabled"
    panel._action.set(ActionMode.CUSTOM.value)
    assert entry.options["state"] == "normal"
    assert panel._instruction.get() == "Keep this draft"
    assert panel._folders.options["values"] == ("/first", "/second")
    panel._folders.set("/second")
    panel._revoke_folder()
    assert grants == ["/first"]
    panel._revoke_folder()
    assert panel._revoke.options["state"] == "disabled"
    assert panel._status.get() == "Folder permission revoked."
