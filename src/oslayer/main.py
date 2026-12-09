"""Source-mode entry point for the CLI and standalone system tray."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

import pyperclip

from oslayer.core.config import AppConfig, ConfigError, ConfigStore
from oslayer.core.contracts import ActionMode, TextRequest
from oslayer.core.orchestrator import Orchestrator
from oslayer.core.paths import PathConfigurationError, default_config_path
from oslayer.inference.base import InferenceError
from oslayer.inference.model_manager import ModelManager
from oslayer.inference.ollama_client import OllamaClient
from oslayer.platform.base import DesktopPlatformError
from oslayer.utils.logging import configure_logging, log_event


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="oslayer",
        description="Run the OS-Layer AI text pipeline or launch the system tray.",
    )
    input_source = parser.add_mutually_exclusive_group()
    input_source.add_argument("--text", help="Text to process.")
    input_source.add_argument(
        "--clipboard",
        action="store_true",
        help="Read copied text from the clipboard.",
    )
    input_source.add_argument(
        "--tray",
        action="store_true",
        help="Run OS-Layer AI in the system tray until you choose Quit.",
    )
    input_source.add_argument("--desktop", action="store_true", help="Run the Windows desktop app.")
    input_source.add_argument(
        "--dev", action="store_true", help="Run the macOS desktop dev trigger."
    )
    parser.add_argument("--model", help="Installed Ollama model name; overrides settings.")
    parser.add_argument(
        "--action",
        choices=[mode.value for mode in ActionMode],
        help="Text action; overrides settings.",
    )
    parser.add_argument("--instruction", help="Instruction required by custom mode.")
    parser.add_argument("--config", type=Path, help="Optional settings JSON path.")
    parser.add_argument("--list-models", action="store_true", help="List installed Ollama models.")
    parser.add_argument(
        "--unload-model",
        metavar="MODEL",
        help="Unload a model from Ollama memory.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.tray and (
        args.list_models
        or any(
            value is not None
            for value in (args.model, args.action, args.instruction, args.config, args.unload_model)
        )
    ):
        parser.error("--tray only accepts --log-level alongside it.")
    if (args.desktop or args.dev) and (
        args.list_models
        or any(
            value is not None
            for value in (args.model, args.action, args.instruction, args.unload_model)
        )
    ):
        parser.error("Desktop modes accept settings from --config and logging from --log-level.")
    configure_logging(args.log_level)

    try:
        if args.tray:
            # Keep desktop imports and event loops out of CLI-only runs.
            from oslayer.ui.tray import TrayError, run_tray

            try:
                run_tray()
            except TrayError as exc:
                print(f"Tray error: {exc}", file=sys.stderr)
                return 1
            print("OS-Layer AI tray closed.")
            return 0

        if args.desktop or args.dev:
            _run_desktop(args.config, development=args.dev)
            print("OS-Layer AI desktop closed.")
            return 0

        config_path = args.config or default_config_path()
        config = ConfigStore(config_path).load()
        return asyncio.run(_run(args, config))
    except (ConfigError, PathConfigurationError) as exc:
        print(f"Settings error: {exc}", file=sys.stderr)
        return 2
    except DesktopPlatformError as exc:
        log_event(
            logging.getLogger(__name__),
            logging.ERROR,
            "desktop_failed",
            error_type=type(exc).__name__,
        )
        print(f"Desktop error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Tray interrupted." if args.tray else "Request cancelled.", file=sys.stderr)
        return 130


def _run_desktop(config_path: Path | None, *, development: bool) -> None:
    expected = "darwin" if development else "win32"
    if sys.platform != expected:
        flag, system = ("--dev", "macOS") if development else ("--desktop", "Windows")
        raise DesktopPlatformError(f"{flag} requires {system}. Use the CLI on this host.")

    from oslayer.core.action_history import ActionHistory
    from oslayer.core.file_read import FileReadError, FileReadService
    from oslayer.platform.windows.clipboard import read_clipboard
    from oslayer.ui.app import run_desktop

    if development:
        from oslayer.platform.dev.file_read import DevFileAdapter
        from oslayer.platform.dev.paths import settings_path

        profile = settings_path()
        run_desktop(
            ConfigStore(config_path or profile),
            capture=read_clipboard,
            make_trigger=_unused_windows_trigger,
            development=True,
            file_service=FileReadService(DevFileAdapter()),
            action_history=ActionHistory(profile.with_name("actions.db")),
        )
    else:
        from oslayer.platform.windows.file_read import WindowsFileAdapter
        from oslayer.platform.windows.hotkey import WindowsHotkey
        from oslayer.platform.windows.paths import settings_path
        from oslayer.platform.windows.single_instance import desktop_mutex

        with desktop_mutex():
            profile = settings_path()
            try:
                file_service = FileReadService(WindowsFileAdapter())
            except FileReadError as exc:
                raise DesktopPlatformError("Could not initialize the Windows file reader.") from exc
            run_desktop(
                ConfigStore(config_path or profile),
                capture=read_clipboard,
                make_trigger=lambda chord, error: WindowsHotkey(chord, on_error=error),
                development=False,
                file_service=file_service,
                action_history=ActionHistory(profile.with_name("actions.db")),
            )


def _unused_windows_trigger(*_: object):
    raise DesktopPlatformError("The Windows hotkey is unavailable in macOS development mode.")


async def _run(args: argparse.Namespace, config: AppConfig) -> int:
    async with OllamaClient(config.ollama_base_url, config.request_timeout_seconds) as client:
        manager = ModelManager(client)
        try:
            if args.list_models:
                models = await manager.installed_models()
                if not models:
                    print("No Ollama models are installed.")
                    return 0
                for model in models:
                    details = " / ".join(
                        value for value in (model.parameter_size, model.quantization_level) if value
                    )
                    print(f"{model.name}{f' ({details})' if details else ''}")
                return 0

            if args.unload_model:
                await manager.unload(args.unload_model)
                print(f'Model "{args.unload_model}" was unloaded from memory.')
                return 0

            source_text = args.text
            if args.clipboard:
                try:
                    source_text = pyperclip.paste()
                except (pyperclip.PyperclipException, OSError):
                    print("Could not read the clipboard. Use --text instead.", file=sys.stderr)
                    return 2
                if not source_text.strip():
                    print("Clipboard is empty. Copy some text and try again.", file=sys.stderr)
                    return 2

            if source_text is None:
                print("Provide text with --text or --clipboard.", file=sys.stderr)
                return 2

            model = args.model or config.default_model
            action = ActionMode(args.action) if args.action else config.default_action
            orchestrator = Orchestrator(
                client,
                options=config.generation,
                max_input_chars=config.max_input_chars,
            )
            result = await orchestrator.process(
                TextRequest(
                    source_text=source_text,
                    action=action,
                    model=model,
                    custom_instruction=args.instruction,
                )
            )
            if result.is_success:
                print(result.response_text)
                return 0
            print(result.message, file=sys.stderr)
            return 1
        except InferenceError as exc:
            print(str(exc), file=sys.stderr)
            return 1
