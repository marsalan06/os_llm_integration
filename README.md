# OS-Layer AI

OS-Layer AI is a private, local-first Windows text assistant. Stage 1 is under
active development. The CLI accepts typed or copied text. A standalone tray
mode provides a status icon and Quit. The Orb and Windows hotkey are upcoming
implementation slices.

## Development

Python 3.11 or newer is required. On this macOS development host, use the
available Python 3.12 interpreter:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
```

With Ollama running locally and a model installed:

```bash
.venv/bin/python -m oslayer --model <MODEL> --action summarize --text "Text to summarize"
```

To summarize copied text, copy a sentence and run:

```bash
.venv/bin/python -m oslayer --model <MODEL> --action summarize --clipboard
```

Use one input flag per request. See the [Ollama commands guide](docs/Ollama_Commands.md)
for local setup.

The application calls only the configured loopback Ollama endpoint. It does
not log or persist source text, prompts, or generated answers.

## Standalone tray

In a signed-in desktop session, run `python -m oslayer --tray` with the
project virtual environment active. On macOS, click the menu-bar icon to
find **Quit**. On Windows, right-click the notification-area icon. Hover over
the icon for **Ready**, which means the tray is running.

Tray mode runs independently of Ollama and the clipboard. The project owner
confirmed the tooltip and Quit on macOS with AppKit accessory mode enabled.
The tray now enables that mode automatically. Interactive Windows verification
is pending.

## Desktop flow

Launch with `python -m oslayer --desktop` on Windows. Open **Settings** from
the tray to choose an installed model, then copy text and press the configured
hotkey (default `Ctrl+Alt+Space`). On macOS, `python -m oslayer --dev` opens
an explicit development trigger for the same local request flow. Desktop mode
requires Python with Tk support. Use `python -m tkinter` to check the active
interpreter if startup reports that Tk is missing.

On macOS, `--dev` starts in the menu bar with the window hidden. Click the
icon and select **Control** to open the window or **Quit** to exit. Settings
is inside the window. Closing the window keeps the icon available.

Settings, request status, and the response use the same desktop window. Use
**Response** to return from Settings and **Refresh** to retry model discovery.
On Windows, closing the response hides the window and keeps the tray running.

See the [Windows acceptance record](docs/WINDOWS_ACCEPTANCE.md) for the build
command and remaining native checks.

## Project References

- `docs/MASTER_BLUEPRINT.md`
- `docs/PHASE1_EXECUTION_PLAN.md`
- `docs/DECISION_REGISTER.md`
- `.codex/KNOWLEDGE_BASE.md`
