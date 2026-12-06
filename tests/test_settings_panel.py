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


def test_custom_instruction_only_editable_for_custom_action(monkeypatch):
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
        def __init__(self, _parent, **options):
            self.options = options

        def configure(self, **options):
            self.options.update(options)

        def pack(self, **_options): ...

        def grid(self, **_options): ...

        def columnconfigure(self, *_args, **_options): ...

    ttk = SimpleNamespace(
        **dict.fromkeys(("Frame", "Combobox", "Button", "Entry", "Label", "Checkbutton"), Widget)
    )
    monkeypatch.setitem(
        sys.modules,
        "tkinter",
        SimpleNamespace(
            ttk=ttk,
            StringVar=Variable,
            BooleanVar=Variable,
        ),
    )
    panel = SettingsPanel(object(), save=lambda *_: None, refresh=lambda: None)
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
