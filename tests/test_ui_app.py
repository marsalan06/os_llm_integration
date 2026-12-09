import sys
from dataclasses import replace
from threading import Thread, get_ident
from time import monotonic
from types import SimpleNamespace

import pytest

from oslayer.core.config import AppConfig, ConfigError, ConfigStore
from oslayer.core.contracts import AppState
from oslayer.core.desktop_file_read import FileReadEvent
from oslayer.core.desktop_session import DesktopEvent
from oslayer.core.file_read import FileReadCode, FileReadPreview, FileReadResult
from oslayer.platform.base import DesktopPlatformError
from oslayer.platform.dev.hotkey import DevTrigger
from oslayer.ui import app
from oslayer.ui.app import EventDrain
from oslayer.ui.style import workspace_bounds


def test_dev_trigger_only_dispatches_explicit_activation_after_start():
    calls = []
    trigger = DevTrigger()
    trigger.activate()
    trigger.start(lambda: calls.append("activate"))
    trigger.activate()
    trigger.stop()
    trigger.activate()
    assert calls == ["activate"]


def test_workspace_keeps_gutters_and_caps_fullscreen_content():
    assert workspace_bounds(490, 420) == (16, 450, 388)
    assert workspace_bounds(580, 460) == (16, 540, 428)
    assert workspace_bounds(1920, 1080) == (270, 620, 540)
    assert workspace_bounds(1920, 1080, 280) == (400, 620, 280)


def test_missing_tk_fails_with_actionable_error(monkeypatch):
    store = SimpleNamespace(load_desktop=lambda: (AppConfig(), None))
    monkeypatch.setitem(sys.modules, "tkinter", None)
    with pytest.raises(DesktopPlatformError, match="has no Tk support"):
        app.run_desktop(
            store, capture=lambda: "text", make_trigger=lambda *_: None, development=True
        )


def test_drain_orders_states_on_owner_and_ignores_events_after_close():
    scheduled = []
    rendered = []
    owner = get_ident()
    drain = EventDrain(
        lambda _, callback: scheduled.append(callback),
        lambda event: rendered.append((get_ident(), event.state)),
    )
    states = [AppState.IDLE, AppState.THINKING, AppState.RESULT, AppState.ERROR]

    def publish():
        for state in states:
            drain.post(DesktopEvent("state", state=state))

    producer = Thread(target=publish)
    producer.start()
    producer.join()
    assert not rendered
    drain.start()
    scheduled.pop(0)()
    assert rendered == [(owner, state) for state in states]
    drain.close()
    drain.post(DesktopEvent("state", state=AppState.RESULT))
    scheduled.pop(0)()
    assert rendered == [(owner, state) for state in states]
    assert not scheduled


@pytest.mark.parametrize("notice_fails", [False, True])
def test_render_fault_keeps_draining_and_quit_discards_late_events(caplog, notice_fails):
    scheduled = []
    rendered = []
    notices = []

    def render(event):
        rendered.append(event.kind)
        if event.kind == "state":
            raise RuntimeError("private exception text")
        if event.kind == "quit":
            drain.close()

    def show_notice():
        notices.append(True)
        if notice_fails:
            raise RuntimeError("private notice exception")

    drain = EventDrain(lambda _, callback: scheduled.append(callback), render, show_notice)
    drain.start()
    drain.post(DesktopEvent("state", answer="private answer"))
    drain.post(DesktopEvent("show"))
    scheduled.pop()()
    assert rendered == ["state", "show"]
    assert notices == [True]
    drain.post(DesktopEvent("quit"))
    drain.post(DesktopEvent("show"))
    scheduled.pop()()
    assert rendered == ["state", "show", "quit"]
    assert not scheduled
    assert "desktop_render_failed" in caplog.text
    assert "RuntimeError" in caplog.text
    assert "private exception text" not in caplog.text
    assert "private answer" not in caplog.text
    assert "private notice exception" not in caplog.text


@pytest.mark.parametrize(
    ("invalid", "development", "shortcut_conflict"),
    [
        (None, False, False),
        (b"{bad", False, False),
        (b'{"idle_unload_seconds":-1}', False, False),
        (None, True, False),
        (None, False, True),
    ],
)
def test_desktop_controls_and_settings_save(
    monkeypatch, tmp_path, invalid, development, shortcut_conflict
):
    calls = []
    config = AppConfig(default_model="local")
    scheduled = []
    triggers = []
    run_loop = None

    class Root:
        def __init__(self):
            self.mode = "normal"
            captured["root"] = self
            calls.append("root-created")

        def state(self):
            return self.mode

        def withdraw(self):
            self.mode = "withdrawn"
            calls.append("window-hidden")

        def deiconify(self):
            self.mode = "normal"
            calls.append("window-shown")

        def title(self, title): ...

        def protocol(self, event, callback):
            captured[event] = callback

        def lift(self):
            calls.append("window-raised")

        def geometry(self, size): ...

        def minsize(self, width, height): ...

        def bind(self, event, callback, **kwargs): ...

        def after(self, delay, callback):
            scheduled.append(callback)

        def after_idle(self, callback): ...

        def mainloop(self):
            assert run_loop is not None
            run_loop()

        def quit(self):
            calls.append("quit")

        def destroy(self):
            calls.append("destroy")

    class FakeTray:
        def __init__(self, publish, on_error):
            self.post = publish

        def start(self):
            calls.append("tray-start")

        def status(self, message):
            calls.append(message)

        def stop(self):
            calls.append("tray-stop")

    class FakeMacTray(FakeTray):
        def __init__(self, publish):
            super().__init__(publish, None)
            captured["tray"] = self

        def activate(self):
            calls.append("app-activated")

    class Trigger:
        def __init__(self, chord, error):
            self.chord = chord
            triggers.append(self)

        def start(self, callback):
            if shortcut_conflict and self.chord == config.hotkey:
                raise DesktopPlatformError("That shortcut is in use. Choose another in Settings.")
            self.callback = callback

        def stop(self):
            calls.append(("stop", self.chord))

    class Session:
        def __init__(self, config, *, capture, publish, file_service=None, action_history=None):
            calls.append(("initial", config))
            self.post = publish
            self.token = 0
            self.file_read = (
                SimpleNamespace(
                    selected=self.select_file,
                    decide=self.decide_file,
                    cancel=self.cancel_file,
                )
                if file_service
                else None
            )

        def begin_file_read(self):
            self.token += 1
            return self.token

        def select_file(self, token, path):
            self.post(
                FileReadEvent(
                    token,
                    "preview",
                    preview=FileReadPreview(
                        str(token),
                        path,
                        monotonic() + 60,
                    ),
                )
            )

        def decide_file(self, token, *, allow):
            assert allow
            self.post(
                FileReadEvent(
                    token,
                    "result",
                    result=FileReadResult(
                        FileReadCode.SUCCESS,
                        "File read successfully.",
                        "visible file text",
                    ),
                )
            )

        def cancel_file(self, token):
            calls.append(("file-cancelled", token))
            self.post(
                FileReadEvent(
                    token,
                    "result",
                    result=FileReadResult(
                        FileReadCode.SUCCESS,
                        "File read successfully.",
                        "late file text",
                    ),
                )
            )

        def start(self):
            self.post(DesktopEvent("state", "Ready", AppState.IDLE))
            if shortcut_conflict:
                self.post(DesktopEvent("model", "Model loaded"))

        def activate(self, instruction):
            self.post(DesktopEvent("state", "Thinking…", AppState.THINKING))
            self.post(DesktopEvent("busy", "Already processing"))
            self.post(DesktopEvent("state", "Done", AppState.RESULT, "answer"))

        def apply_settings(self, config, save):
            save(config)

        def list_models(self):
            calls.append("list-models")

        def stop(self):
            calls.append("session-stop")

    def fail(_):
        raise ConfigError("Settings were not saved.")

    path = tmp_path / "settings.json"
    if shortcut_conflict:
        store = ConfigStore(path)
        store.save(config)
    elif invalid is None:
        store = SimpleNamespace(load_desktop=lambda: (config, None), save=fail)
    else:
        path.write_bytes(invalid)
        store = ConfigStore(path)
    captured = {}

    def make_settings(parent, save, refresh, *, file_service=None):
        captured["save"] = save
        captured["refresh"] = refresh
        captured["settings_parent"] = parent
        return SimpleNamespace(
            set_recovery_notice=lambda message: calls.append(message),
            show=lambda config, instruction: calls.append("settings-shown"),
            hide=lambda: calls.append("settings-hidden"),
            loading_models=lambda: calls.append("checking-models"),
        )

    def make_response(parent, on_close):
        captured["close_result"] = on_close
        captured["response_parent"] = parent
        return SimpleNamespace(
            close=lambda: calls.append("panel-close"),
            show=lambda: calls.append("panel-shown"),
            hide=lambda: calls.append("panel-hidden"),
            present=lambda text: calls.append(("panel", text)),
        )

    def make_tray(publish, on_error):
        tray = FakeTray(publish, on_error)
        captured["tray"] = tray
        return tray

    def exercise_loop():
        scheduled.pop(0)()
        assert "window-shown" not in calls
        if shortcut_conflict:
            assert "That shortcut is in use. Choose another in Settings." in calls
            assert calls[-1] == "Shortcut unavailable. Open Control."
        captured["tray"].post("show")
        scheduled.pop(0)()
        assert calls.count("window-shown") == calls.count("window-raised") == 1
        assert "settings-shown" not in calls
        if development:
            assert "app-activated" in calls
            captured["Read file"]()
            scheduled.pop(0)()
            assert captured["picker_parent"] is captured["root"]
            assert "Waiting for approval…" in calls
            captured["Allow once"]()
            scheduled.pop(0)()
            assert ("insert", "visible file text") in calls

            captured["Read file"]()
            scheduled.pop(0)()
            captured["Close"]()
            scheduled.pop(0)()
            assert ("file-cancelled", 2) in calls
            assert ("insert", "late file text") not in calls
            assert calls.count("window-shown") == 1
            captured["Settings"]()
            assert "settings-shown" in calls
            captured["WM_DELETE_WINDOW"]()
            assert calls.count("window-hidden") == 2
            captured["tray"].post("show")
            scheduled.pop(0)()
            assert calls.count("window-shown") == 2
            captured["tray"].post("quit")
            scheduled.pop(0)()
            return
        captured["tray"].post("show")
        scheduled.pop(0)()
        assert calls.count("window-shown") == 1
        assert calls.count("window-raised") == 2
        captured["root"].mode = "iconic"
        captured["tray"].post("show")
        scheduled.pop(0)()
        assert calls.count("window-shown") == 2
        assert calls.count("window-raised") == 3
        captured["Settings"]()
        captured["Settings"]()
        assert calls.count("settings-shown") == calls.count("list-models") == 1
        captured["refresh"]()
        assert calls.count("checking-models") == calls.count("list-models") == 2
        assert captured["settings_parent"] is captured["response_parent"]
        candidate = replace(config, hotkey="ctrl+f9")
        if shortcut_conflict:
            captured["save"](candidate, "")
            assert calls[-1] == "Model loaded"
            assert store.load() == candidate
            triggers[-1].callback()
        elif invalid is None:
            with pytest.raises(ConfigError, match="not saved"):
                captured["save"](candidate, "")
            assert ("stop", "ctrl+f9") in calls
            assert ("stop", config.hotkey) not in calls
            triggers[0].callback()
        else:
            assert ("initial", AppConfig()) in calls
            assert path.read_bytes() == invalid
            assert any("Safe defaults" in item for item in calls if isinstance(item, str))
            captured["save"](candidate, "")
            assert store.load() == candidate
            (backup,) = tmp_path.glob("*.bak")
            assert backup.read_bytes() == invalid
            triggers[-1].callback()
        scheduled.pop(0)()
        assert ("panel", "answer") in calls
        assert "panel-shown" not in calls
        captured["Response"]()
        assert "settings-hidden" in calls
        assert "panel-shown" in calls
        assert calls.count("window-shown") == 2
        captured["close_result"]()
        assert calls.count("window-hidden") == 2
        captured["tray"].post("quit")
        captured["tray"].post("quit")
        scheduled.pop(0)()

    run_loop = exercise_loop

    def pick(parent):
        captured["picker_parent"] = parent
        return "/notes.txt"

    def widget(*args, **kwargs):
        if "command" in kwargs and "text" in kwargs:
            captured[kwargs["text"]] = kwargs["command"]
        return SimpleNamespace(
            pack=lambda **options: None,
            configure=lambda **options: None,
            place=lambda **options: None,
            grid=lambda **options: None,
            columnconfigure=lambda *args, **options: None,
            bind=lambda *args, **options: None,
            winfo_reqwidth=lambda: 80,
            winfo_reqheight=lambda: 300,
            pack_forget=lambda: None,
            insert=lambda _position, value: calls.append(("insert", value)),
            delete=lambda *_: None,
            yview=lambda *_: None,
            set=lambda *_: None,
            after=lambda *_: None,
        )

    monkeypatch.setitem(
        sys.modules,
        "tkinter",
        SimpleNamespace(
            Tk=Root,
            Frame=widget,
            StringVar=lambda **options: SimpleNamespace(set=lambda _value: None),
            Text=widget,
            ttk=SimpleNamespace(
                Frame=widget,
                Button=widget,
                Label=widget,
                Entry=widget,
                Scrollbar=widget,
                Separator=widget,
            ),
        ),
    )
    monkeypatch.setattr(app, "DesktopSession", Session)
    monkeypatch.setattr(app, "configure_theme", lambda root: None)
    monkeypatch.setattr(app, "SettingsPanel", make_settings)
    monkeypatch.setattr(app, "WindowsDesktopTray", make_tray)
    monkeypatch.setattr(app, "MacDesktopTray", FakeMacTray)
    monkeypatch.setattr(
        app,
        "Orb",
        lambda *_: SimpleNamespace(
            render=lambda message, state=None: calls.append(message),
            wrap_status=lambda width: None,
        ),
    )
    monkeypatch.setattr(app, "ResponsePanel", make_response)
    monkeypatch.setattr(app, "_pick_text_file", pick)

    app.run_desktop(
        store,
        capture=lambda: "text",
        make_trigger=Trigger,
        development=development,
        file_service=object() if development else None,
    )

    assert calls.count("quit") == calls.count("destroy") == 1
    assert calls.count("root-created") == 1
    assert calls.count("tray-stop") == calls.count("session-stop") == 1
    if not development:
        assert "Already processing" in calls
        stopped_hotkey = "ctrl+f9" if shortcut_conflict else config.hotkey
        assert ("stop", stopped_hotkey) in calls
