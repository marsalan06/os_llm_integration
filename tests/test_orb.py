import sys
from importlib.resources import files
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from PIL import Image

from oslayer.ui import orb
from oslayer.ui.orb import Orb, OrbState
from oslayer.ui.style import STATUS_COLORS


@pytest.fixture
def status_widget(monkeypatch):
    canvas = Mock()
    canvas.create_arc.return_value = "arc"
    canvas.create_oval.return_value = "dot"
    canvas.after.return_value = "timer"
    label = Mock()
    monkeypatch.setitem(
        sys.modules,
        "tkinter",
        SimpleNamespace(
            Canvas=lambda *_, **__: canvas, ttk=SimpleNamespace(Label=lambda *_, **__: label)
        ),
    )
    parent = SimpleNamespace(winfo_fpixels=lambda _: 96)
    return parent, canvas, label


def test_status_states_keep_text_and_support_a_missing_asset(status_widget, monkeypatch):
    parent, canvas, label = status_widget
    monkeypatch.setattr(orb, "_load_orb", lambda *_: None)
    indicator = Orb(parent, parent)
    canvas.create_oval.assert_called_once()
    canvas.create_image.assert_not_called()

    for state in OrbState:
        indicator.render("Status details", state)
        assert call(text="Status details") in label.configure.call_args_list
        assert call(style=f"Status.{state.value}.TLabel") in label.configure.call_args_list
        assert canvas.itemconfigure.call_args == call("dot", fill=STATUS_COLORS[state])
    canvas.after.assert_not_called()


@pytest.mark.parametrize("stop", ["<Unmap>", "<Destroy>", "change state"])
def test_working_animation_runs_one_timer_and_stops(status_widget, monkeypatch, stop):
    parent, canvas, _ = status_widget
    monkeypatch.setattr(orb, "_load_orb", lambda *_: object())
    indicator = Orb(parent, parent, reduce_motion=False)
    bindings = {binding.args[0]: binding.args[1] for binding in canvas.bind.call_args_list}
    indicator.render("Working", OrbState.WORKING)
    canvas.after.assert_not_called()
    bindings["<Map>"](None)
    indicator.render("Still working", OrbState.WORKING)
    canvas.after.assert_called_once()
    delay, tick = canvas.after.call_args.args
    assert delay >= 1000 / 12
    tick()
    assert canvas.itemconfigure.call_args == call("arc", start=14)
    assert canvas.after.call_count == 2
    if stop == "change state":
        indicator.render("Ready", OrbState.READY)
    else:
        bindings[stop](None)
    canvas.after_cancel.assert_called_once_with("timer")


def test_reduced_motion_preserves_working_indicator(status_widget, monkeypatch):
    parent, canvas, label = status_widget
    monkeypatch.setenv("OSLAYER_REDUCE_MOTION", "1")
    monkeypatch.setattr(orb, "_load_orb", lambda *_: object())
    indicator = Orb(parent, parent)
    indicator._map(None)
    indicator.render("Checking the selected file", OrbState.WORKING)
    assert label.configure.call_args == call(style="Status.working.TLabel")
    assert canvas.itemconfigure.call_args.kwargs["state"] == "normal"
    canvas.after.assert_not_called()


def test_packaged_source_asset_has_transparency():
    resource = files("oslayer.ui").joinpath("assets", "amber-orb.png")
    with resource.open("rb") as stream, Image.open(stream) as image:
        assert image.format == "PNG"
        assert image.convert("RGBA").getchannel("A").getextrema() == (0, 255)
