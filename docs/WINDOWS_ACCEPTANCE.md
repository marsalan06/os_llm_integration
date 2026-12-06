# Phase 1 Windows Acceptance

Status: pending interactive Windows verification and physical 8 GB testing.

## Build and startup

On Windows, install Python 3.11+, create a virtual environment with the project
and its dev extras, and install PyInstaller as build tooling. Ollama and an
installed local text model are separate prerequisites.

```powershell
python -m pytest
python -m PyInstaller --noconfirm packaging/oslayer.spec
.\dist\OSLayerAI\OSLayerAI.exe
```

Keep the entire onedir folder together. Open **Settings** from the tray to
choose a model. A desktop smoke run should cover startup, the tray tooltip,
duplicate launch, Quit, and a clean relaunch. Record the Windows version,
artifact revision and outcome.

## Interactive and hardware results

Record the Win32 checks in [Phase 1's test matrix](PHASE1_EXECUTION_PLAN.md#13-testing-plan-phase-1)
using a standard account, including conflicts, host applications, focus/DPI,
clipboard error cases, copy, settings persistence, and shutdown during generation.

| Evidence | Result |
| --- | --- |
| Windows CI and onedir artifact | Pending |
| Interactive Windows 10/11, standard account | Pending |
| Physical 8 GB Windows device | Pending |
| Model recommendation and accepted budgets | Pending |

On the 8 GB target, record hardware, Ollama/model versions, model tags,
representative inputs and answer quality, cold/warm latency, idle/peak CPU and
RAM, and unload/reload behavior. Also record responsiveness while inference
runs. Use the same inputs for each candidate. The small smoke-test model is
useful for verifying the pipeline.

Known limitation: copy text explicitly before pressing the shortcut. Direct
selection capture varies across host applications and is outside this baseline.
