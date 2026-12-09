import sys
from argparse import Namespace
from contextlib import contextmanager

import pytest

import oslayer.main as app_main
from oslayer.core.config import AppConfig
from oslayer.core.contracts import ActionMode, GenerationMetrics, InferenceResponse
from oslayer.inference.base import LocalModelRequiredError
from oslayer.inference.ollama_client import ModelInfo
from oslayer.ui import tray


class FakeClient:
    def __init__(self, *args, **kwargs) -> None:
        self.unloaded = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def list_models(self):
        return (ModelInfo(name="small-model", parameter_size="3B", quantization_level="Q4"),)

    async def require_local_model(self, model):
        return f"{model}:local"

    async def unload_model(self, model):
        self.unloaded = model

    async def generate(self, **kwargs):
        return InferenceResponse(
            text="CLI answer",
            model=kwargs["model"],
            done_reason="stop",
            metrics=GenerationMetrics(),
        )


def args(**overrides) -> Namespace:
    values = {
        "text": "Source",
        "clipboard": False,
        "model": "small-model",
        "action": ActionMode.SUMMARIZE.value,
        "instruction": None,
        "config": None,
        "list_models": False,
        "unload_model": None,
        "log_level": "INFO",
    }
    values.update(overrides)
    return Namespace(**values)


@pytest.mark.asyncio
async def test_cli_run_generates_and_prints_answer(monkeypatch, capsys) -> None:
    monkeypatch.setitem(sys.modules, "pystray", None)
    monkeypatch.setattr(app_main, "OllamaClient", FakeClient)

    code = await app_main._run(args(), AppConfig())

    assert code == 0
    assert capsys.readouterr().out.strip() == "CLI answer"


def test_cli_uses_copied_unicode_text(monkeypatch, capsys) -> None:
    copied = "یہ ایک رپورٹ ہے"

    class ClipboardClient(FakeClient):
        async def generate(self, **kwargs):
            assert copied in kwargs["prompt"]
            return await super().generate(**kwargs)

    monkeypatch.setattr(app_main, "OllamaClient", ClipboardClient)
    monkeypatch.setattr(app_main.pyperclip, "paste", lambda: copied)

    code = app_main.main(["--clipboard", "--model", "small-model", "--action", "summarize"])

    assert code == 0
    assert capsys.readouterr().out.strip() == "CLI answer"


def test_cli_surfaces_local_model_policy_failure(monkeypatch, capsys, tmp_path):
    class CloudClient(FakeClient):
        async def generate(self, **kwargs):
            raise LocalModelRequiredError("Choose an installed local GGUF text model.")

    monkeypatch.setattr(app_main, "OllamaClient", CloudClient)
    assert (
        app_main.main(
            ["--config", str(tmp_path / "settings.json"), "--text", "example", "--model", "saved"]
        )
        == 1
    )
    assert "Choose an installed local GGUF text model" in capsys.readouterr().err


@pytest.mark.parametrize("clipboard_error", [False, True])
def test_cli_rejects_unavailable_clipboard_text(monkeypatch, capsys, clipboard_error) -> None:
    def paste() -> str:
        if clipboard_error:
            raise app_main.pyperclip.PyperclipException("Clipboard unavailable")
        return "  \n"

    class NoGenerationClient(FakeClient):
        async def generate(self, **kwargs):
            pytest.fail("Ollama should not be called without valid clipboard text")

    monkeypatch.setattr(app_main, "OllamaClient", NoGenerationClient)
    monkeypatch.setattr(app_main.pyperclip, "paste", paste)

    assert app_main.main(["--clipboard", "--model", "small-model"]) == 2
    expected = "Could not read the clipboard" if clipboard_error else "Clipboard is empty"
    assert expected in capsys.readouterr().err


def test_parser_rejects_both_input_sources(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        app_main.build_parser().parse_args(["--text", "Source", "--clipboard"])

    assert exc.value.code == 2
    assert "--clipboard" in capsys.readouterr().err


@pytest.mark.asyncio
async def test_cli_lists_models(monkeypatch, capsys) -> None:
    monkeypatch.setattr(app_main, "OllamaClient", FakeClient)

    code = await app_main._run(args(list_models=True, text=None), AppConfig())

    assert code == 0
    assert "small-model (3B / Q4)" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_cli_requires_text_for_generation(monkeypatch, capsys) -> None:
    monkeypatch.setattr(app_main, "OllamaClient", FakeClient)

    code = await app_main._run(args(text=None), AppConfig())

    assert code == 2
    assert "Provide text" in capsys.readouterr().err


def test_main_reports_invalid_settings(tmp_path, capsys) -> None:
    path = tmp_path / "settings.json"
    path.write_text("not-json")

    code = app_main.main(["--config", str(path), "--list-models"])

    assert code == 2
    assert "Settings error" in capsys.readouterr().err


def test_parser_rejects_unknown_action() -> None:
    with pytest.raises(SystemExit):
        app_main.build_parser().parse_args(["--action", "unknown", "--text", "Source"])


@pytest.mark.parametrize(
    ("failure", "code", "output"),
    [
        (None, 0, "OS-Layer AI tray closed."),
        (tray.TrayError("Desktop unavailable."), 1, "Tray error: Desktop unavailable."),
        (KeyboardInterrupt(), 130, "Tray interrupted."),
    ],
)
def test_tray_entrypoint_skips_cli_dependencies(monkeypatch, capsys, failure, code, output):
    def run_tray():
        if failure is not None:
            raise failure

    def unexpected(*args, **kwargs):
        pytest.fail("Tray mode should skip settings, clipboard, and the Ollama client")

    monkeypatch.setattr(tray, "run_tray", run_tray)
    monkeypatch.setattr(app_main, "ConfigStore", unexpected)
    monkeypatch.setattr(app_main, "OllamaClient", unexpected)
    monkeypatch.setattr(app_main.pyperclip, "paste", unexpected)

    assert app_main.main(["--tray", "--log-level", "DEBUG"]) == code
    captured = capsys.readouterr()
    assert (captured.err if code else captured.out).strip() == output


@pytest.mark.parametrize(
    "flags",
    [
        ["--clipboard"],
        ["--text", "Sample"],
        ["--list-models"],
        ["--unload-model", "example"],
        ["--model", "example"],
        ["--action", "summarize"],
        ["--instruction", "Be brief"],
        ["--config", "settings.json"],
    ],
)
def test_tray_entrypoint_rejects_cli_flags(flags, capsys):
    with pytest.raises(SystemExit) as exc:
        app_main.main(["--tray", *flags])

    assert exc.value.code == 2
    assert "--tray" in capsys.readouterr().err


def test_desktop_on_unsupported_host_never_imports_native_adapters(monkeypatch, capsys):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "oslayer.platform.windows.hotkey", None)
    assert app_main.main(["--desktop"]) == 1
    assert "requires Windows" in capsys.readouterr().err


def test_duplicate_desktop_exit_precedes_ui(monkeypatch, capsys):
    from oslayer.platform.windows import single_instance
    from oslayer.ui import app

    @contextmanager
    def duplicate():
        raise app_main.DesktopPlatformError("OS-Layer AI is already open.")
        yield

    def unexpected(*args, **kwargs):
        pytest.fail("The duplicate instance must never create a UI")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(single_instance, "desktop_mutex", duplicate)
    monkeypatch.setattr(app, "run_desktop", unexpected)
    assert app_main.main(["--desktop"]) == 1
    assert "already open" in capsys.readouterr().err


def test_dev_dispatch_does_not_load_windows_hotkey(monkeypatch, capsys, tmp_path):
    from oslayer.ui import app

    def launch(store, *, capture, make_trigger, development, file_service, action_history):
        assert development
        assert store.path == tmp_path / "custom.json"
        assert file_service is not None
        assert action_history is not None

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "oslayer.platform.windows.hotkey", None)
    monkeypatch.setattr(app, "run_desktop", launch)
    assert app_main.main(["--dev", "--config", str(tmp_path / "custom.json")]) == 0
    assert "desktop closed" in capsys.readouterr().out
