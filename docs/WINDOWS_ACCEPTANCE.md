# Phase 1 Windows Acceptance

Status: partial. The project owner confirmed the basic hotkey flow in a
Windows VDI. Packaged build, remaining interactive checks, and physical
8 GB testing are pending.

Run these checks in parallel with the first Stage 2 development slice. Build
and test a recorded Phase 1 revision so the results apply to the Phase 1 app.

## Build and startup

Run these commands in Windows PowerShell from the repo root. Python 3.12
matches the Windows CI build. See the [packaged app setup](../README.md#run-the-packaged-app-on-windows)
for the Ollama and model prerequisites.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" "pyinstaller>=6,<7"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm packaging/oslayer.spec
```

After the build passes, quit any source-mode instance from the tray. Launch
the packaged build with `Start-Process .\dist\OSLayerAI\OSLayerAI.exe`.

Keep the entire onedir folder together. In the signed-in Windows VDI, check
the desktop flow against macOS development mode:

1. Start the app and verify the window stays hidden. Right-click the tray icon
   and verify the menu contains **Control** and **Quit**.
2. Select **Control** from the tray with the window hidden, minimized, and
   behind another app. Verify the same window comes forward each time.
3. Open **Settings** inside the window, choose a model, and switch back to
   **Response**. Verify the shared theme and centered maximized layout at 100%
   and 150% display scaling. Verify the instruction field is editable only
   with the **Custom** action selected.
4. Start with the configured hotkey already in use. Verify the window stays
   hidden, the tray tooltip reports that the shortcut is unavailable, and
   **Control** shows the error. Save an available shortcut in **Settings**
   and verify it works without restarting.
5. Verify duplicate launch, **Quit**, and a clean relaunch. Record the
   Windows version, artifact revision, and outcome.

## Interactive and hardware results

Record the Win32 checks in [Phase 1's test matrix](PHASE1_EXECUTION_PLAN.md#13-testing-plan-phase-1)
using a standard account, including conflicts, host applications, focus/DPI,
clipboard error cases, copy, settings persistence, and shutdown during generation.

| Evidence | Result |
| --- | --- |
| Interactive VDI, Notepad smoke test | Pass. The project owner saved `ctrl+shift+k`, copied text in Notepad, and triggered a response from a Mac keyboard connected to the VDI. |
| Windows CI and onedir artifact | Pending |
| Full interactive Windows 10/11 checklist, standard account | Pending |
| Physical 8 GB Windows device | Pending |
| Model recommendation and accepted budgets | Pending |

Record the Windows version, app revision, model tag, and account type with
the next run. Repeat the hotkey flow from the packaged `.exe` and in a second
host application. Run the tray checklist above and cover empty clipboard,
response Copy/Close, settings persistence, and Quit during generation.

On the 8 GB target, record hardware, Ollama/model versions, model tags,
representative inputs and answer quality, cold/warm latency, idle/peak CPU and
RAM, and unload/reload behavior. Also record responsiveness while inference
runs. Use the same inputs for each candidate. The small smoke-test model is
useful for verifying the pipeline.

Known limitation: copy text explicitly before pressing the shortcut. Direct
selection capture varies across host applications and is outside this baseline.
