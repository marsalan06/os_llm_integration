# OS-Layer AI

OS-Layer AI is a private, local-first Windows text assistant. Stage 1 is under
active development. The CLI accepts typed or copied text. A standalone tray
mode provides a status icon and Quit. Desktop mode adds the Orb, settings, and
the Windows global hotkey.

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

Launch with `python -m oslayer --dev` on macOS or `python -m oslayer --desktop`
on Windows. Both start with the window hidden. Click the macOS menu-bar icon
or right-click the Windows tray icon, then choose **Control** to open the app
or **Quit** to exit. Inside the app, open **Settings** to choose an installed
model. Copy text and select **Process copied text** on macOS or press the
configured hotkey on Windows (default `Ctrl+Alt+Space`). Desktop mode
requires Python with Tk support. Use `python -m tkinter` to check the active
interpreter if startup reports that Tk is missing.

Closing the window keeps the icon available. If the Windows startup shortcut
is unavailable, open **Control**, then change it in **Settings**.

Settings, request status, and the response use the same desktop window. Use
**Response** to return from Settings and **Refresh** to retry model discovery.
On Windows, closing the response hides the window and keeps the tray running.

See the [Windows acceptance record](docs/WINDOWS_ACCEPTANCE.md) for the build
command and remaining native checks.

## Run the packaged app on Windows

1. Install [Ollama for Windows](https://docs.ollama.com/windows) and open Ollama
   from the Start menu. Run `ollama ls` to check the installed models. For a
   first smoke test, run `ollama pull qwen2.5:1.5b` if the model is missing.
2. Extract the Windows build and keep the entire `OSLayerAI` folder together.
   Open `OSLayerAI.exe`. The packaged app includes Python and starts in the
   system tray.
3. Right-click the tray icon, choose **Control → Settings**, select the
   installed model, and save. Copy text in Notepad and press the configured
   shortcut. The default is `Ctrl+Alt+Space`.

`qwen2.5:1.5b` is the smoke-test model. The recommended model is pending the
physical 8 GB Windows benchmark. Copy text explicitly before invoking the app.

## Project References

- `docs/MASTER_BLUEPRINT.md`
- `docs/PHASE1_EXECUTION_PLAN.md`
- `docs/DECISION_REGISTER.md`
- `.codex/KNOWLEDGE_BASE.md`
