import sys
from types import SimpleNamespace

from oslayer.core.desktop_file_read import FileReadEvent
from oslayer.core.file_read import FileReadCode, FileReadPreview, FileReadResult, FileReadService
from oslayer.platform.dev.file_read import DevFileAdapter
from oslayer.ui.file_read_panel import FileReadPanel
from oslayer.ui.orb import OrbState


def test_deadlines_and_cancellation_keep_controls_and_text_consistent(monkeypatch):
    scheduled = []
    outcomes = []
    states = []
    buttons = {}
    inserted = []
    clock = SimpleNamespace(now=100)

    class Widget:
        def __init__(self, parent, **options):
            self.options = options
            if "command" in options and "text" in options:
                buttons[options["text"]] = self

        def configure(self, **options):
            self.options.update(options)

        def cget(self, name):
            return self.options[name]

        def after(self, delay, callback):
            scheduled.append((delay, callback))

        def insert(self, where, value):
            inserted.append(value)

        def pack(self, **kwargs): ...
        def pack_forget(self): ...
        def bind(self, *args, **kwargs): ...
        def winfo_reqwidth(self):
            return 108

        def grid(self, **options):
            self.position = options

        def delete(self, *_): ...
        def yview(self, *_): ...
        def set(self, *_): ...

    class Variable:
        def __init__(self, **options): ...

        def set(self, value):
            self.value = value

    ttk = SimpleNamespace(Frame=Widget, Label=Widget, Button=Widget, Scrollbar=Widget, Entry=Widget)
    monkeypatch.setitem(
        sys.modules, "tkinter", SimpleNamespace(Text=Widget, StringVar=Variable, ttk=ttk)
    )
    panel = FileReadPanel(
        None,
        decide=lambda *args: outcomes.append(args),
        cancel=outcomes.append,
        close=outcomes.clear,
        status=lambda message, state: (outcomes.append(message), states.append(state)),
        clock=lambda: clock.now,
        allow_folder=lambda token: outcomes.append((token, "folder")),
    )
    panel._fit_controls(430)
    assert [widget.position["row"] for widget in panel._controls] == [0, 0, 1, 1, 2]
    panel._fit_controls(620)
    assert all(widget.position["row"] == 0 for widget in panel._controls)
    panel.begin(1)
    panel.render(FileReadEvent(1, "preview", preview=FileReadPreview("1", "/notes.txt", 160)))
    assert buttons["Allow once"].options["state"] == "normal"
    assert states[-1] is OrbState.APPROVAL
    delay, expire = scheduled.pop()
    assert delay == 60_000
    clock.now = 160
    expire()
    assert outcomes[-1] == 1
    assert buttons["Allow once"].options["state"] == "disabled"

    panel.begin(2)
    panel.render(FileReadEvent(2, "preview", preview=FileReadPreview("2", "/notes.txt", 220)))
    buttons["Allow once"].options["command"]()
    assert outcomes[-1] == (2, True)
    panel.render(FileReadEvent(2, "reading", deadline=165))
    delay, timed_out = scheduled.pop()
    assert delay == 5_000
    clock.now = 165
    timed_out()
    assert outcomes[-1] == "Timed out. Waiting for the file operation to finish."
    assert states[-1] is OrbState.ERROR
    assert buttons["Cancel"].options["state"] == "disabled"
    panel.hide()
    success = FileReadResult(FileReadCode.SUCCESS, "Read", "private text")
    panel.render(FileReadEvent(2, "result", result=success))
    assert inserted == []

    panel.begin(3)
    buttons["Cancel"].options["command"]()
    panel.render(FileReadEvent(3, "result", result=success))
    assert inserted == []
    assert outcomes[-1] == "File read cancelled."

    panel.begin(4)
    panel.render(FileReadEvent(4, "result", result=success))
    panel.history_failed(4, "Activity history could not be saved.")
    assert inserted == ["private text"]
    assert outcomes[-1] == "Read"
    assert states[-1] is OrbState.RESULT
    assert panel._history_notice.options["text"] == "Activity history could not be saved."

    panel.begin(5)
    panel.render(
        FileReadEvent(
            5,
            "preview",
            preview=FileReadPreview(
                "5",
                "/shared/notes.txt",
                220,
                folder="/shared",
            ),
        )
    )
    assert panel._path_value.value == "/shared/notes.txt"
    assert panel._folder_value.value == "/shared"
    buttons["Allow for this folder"].options["command"]()
    assert outcomes[-1] == (5, "folder")
    assert buttons["Allow once"].options["state"] == "disabled"

    panel.begin(6)
    panel.render(
        FileReadEvent(
            6,
            "preview",
            preview=FileReadPreview(
                "6",
                "/shared/next.txt",
                220,
                folder="/shared",
                folder_grant_id="grant",
            ),
        )
    )
    assert buttons["Allow for this folder"].options["state"] == "disabled"
    assert "folder permission" in outcomes[-1]


def test_mac_dev_adapter_reads_a_real_file_only_after_approval(tmp_path):
    if sys.platform == "win32":
        import pytest

        pytest.skip("development adapter requires Unix directory handles")
    path = tmp_path.resolve() / "notes.txt"
    path.write_text("An actual file", encoding="utf-8")
    service = FileReadService(DevFileAdapter())
    request = service.prepare(str(path))
    assert service.deny(request.request_id).code is FileReadCode.DENIED
    request = service.prepare(str(path))
    assert service.allow_once(request.request_id).text == "An actual file"
    request = service.prepare(str(path))
    replacement = path.with_name("replacement.txt")
    replacement.write_text("Different text", encoding="utf-8")
    replacement.replace(path)
    assert service.allow_once(request.request_id).code is FileReadCode.TARGET_CHANGED
