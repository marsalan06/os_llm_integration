import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from oslayer.ui.style import (
    PRIMARY_BUTTON,
    SELECTED_TAB,
    STATUS_COLORS,
    THEME,
    configure_theme,
    stack_navigation,
    text_options,
    workspace_bounds,
)


def test_theme_registers_named_fonts_and_widget_states_once(monkeypatch):
    font, style, root = Mock(), Mock(), SimpleNamespace(configure=Mock(), option_add=Mock())
    font.nametofont.return_value.actual.side_effect = {"family": "System", "size": 12}.__getitem__
    font.nametofont.return_value.metrics.return_value = 16
    monkeypatch.setitem(
        sys.modules,
        "tkinter",
        SimpleNamespace(font=font, ttk=SimpleNamespace(Style=lambda _: style)),
    )

    configure_theme(root)
    configure_theme(root)

    assert [call.kwargs["name"] for call in font.Font.call_args_list] == [
        THEME.body_font,
        THEME.title_font,
        THEME.heading_font,
    ]
    style.theme_use.assert_called_once_with("clam")
    assert root.configure.call_args.kwargs["background"] == THEME.canvas
    styles = {call.args[0]: call.kwargs for call in style.configure.call_args_list}
    states = {call.args[0]: call.kwargs for call in style.map.call_args_list}
    assert styles["Treeview"]["rowheight"] == 16 + THEME.gap
    assert styles["TEntry"]["fieldbackground"] == text_options()["background"]
    assert states["TEntry"]["bordercolor"] == [("focus", THEME.focus)]
    assert ("selected", THEME.selection) in states["Treeview"]["background"]
    assert ("!disabled", THEME.accent) in states[SELECTED_TAB]["foreground"]
    assert ("disabled", THEME.disabled) in states[PRIMARY_BUTTON]["foreground"]
    for state, color in STATUS_COLORS.items():
        assert styles[f"Status.{state}.TLabel"]["foreground"] == color


def test_text_and_status_contrast():
    def luminance(color):
        channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            for value in channels
        ]
        return sum(
            value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
        )

    pairs = [
        (THEME.text, THEME.inset),
        (THEME.text, THEME.selection),
        (THEME.accent, THEME.selection),
        (THEME.primary_text, THEME.text),
        (THEME.primary_text, THEME.accent),
        *((color, THEME.surface) for color in STATUS_COLORS.values()),
    ]
    for foreground, background in pairs:
        low, high = sorted((luminance(foreground), luminance(background)))
        assert (high + 0.05) / (low + 0.05) >= 4.5


@pytest.mark.parametrize(("width", "stacked"), [(490, True), (600, False), (1440, False)])
def test_shell_wraps_using_content_width(width, stacked):
    _, content_width, _ = workspace_bounds(width, 600)
    assert stack_navigation(content_width) is stacked
