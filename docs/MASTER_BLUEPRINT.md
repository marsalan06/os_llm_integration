# OS-Layer AI — Master Blueprint
**Project Codename:** OS-Layer AI (Windows Super-User Assistant)  
**Document Type:** Master Architecture & Decision Snapshot  
**Last Updated:** 19 November 2026  
**Status:** Pre-implementation locked reference

---

## 1. Vision & Goal

Build a **completely private, system-wide AI utility** that runs fully offline on a “common man computer” (Intel Core i5, 4–8 GB RAM, integrated Intel GPU).

**Primary identity:**  
A **Windows Super-User Assistant** — not another coding agent, not another chat window.

**Desired feeling:**  
Almost invisible. Lives in the system tray. Appears as a small Orb when needed. Activated by global hotkey. Helps with text, later with system actions, always under explicit permission.

**Core promise:**
- No subscription
- No cloud dependency for reasoning
- Works on modest hardware without freezing the machine
- Privacy by default
- Feels native to Windows

---

## 2. Pain Points We Are Solving

| Pain Point | Current Reality | Our Solution Direction |
|------------|-----------------|------------------------|
| Subscription & cloud lock-in | Most useful AI requires monthly fees or API keys | Fully local inference |
| High resource usage | Many local tools stutter or freeze on 8 GB RAM | Strict Q3/Q4 GGUF + careful model lifecycle |
| “Another ChatGPT window” | Most tools force a full chat UI | Tray + Orb + hotkey-first interaction |
| Weak Windows integration | Local AI tools rarely feel system-native | Global hotkey, clipboard, later PowerShell/file actions |
| Dangerous agents | Many agent projects can mutate the system with little control | Deny-by-default permission system + action log |
| No “select text → instant help” flow | Users still copy → open app → paste → wait | Hotkey on selected/clipboard text → response near Orb |
| Complex setup | Heavy installers and configuration | Lightweight, progressive stages |

---

## 3. Competitive Landscape (Deep Snapshot)

### Major Players

| Name | Approx. Stars (Nov 2026) | Core Tech | Primary Focus | Pros | Cons | Relevance |
|------|---------------------------|-----------|---------------|------|------|---------|
| **Ollama** | ~187k | Go + llama.cpp | Local model runner + API | Simple, reliable, huge model library, lightweight service | No UI, no system integration | Preferred inference backend |
| **AnythingLLM** | ~68k | JS/TS + vector DBs | Private document workspace + agents | Strong RAG, workspaces, citations, desktop app | Full app feel, heavier | Reference for later memory stages |
| **Jan** | ~45.7k | Tauri (Rust + web) | Offline ChatGPT alternative | Fully open source, clean UI, local API | Still a full chat window | Good open-source desktop reference |
| **GPT4All** | ~77k | C++/Qt + llama.cpp | Simple offline chat + LocalDocs | Easy on modest hardware | Less active momentum recently | Low-RAM inspiration |
| **PrivateGPT** | ~57.6k | Python + FastAPI | Private RAG / API layer | Strong privacy + API-first | Not a polished consumer desktop | RAG architecture ideas |
| **LM Studio** | High (proprietary) | llama.cpp + MLX | Model browser + local server | Excellent UX for model management | Closed-source main app | Model management UX reference |

### Closer System-Level / Tray Projects (High Relevance)

| Name | Maturity | Key Idea | Notes |
|------|----------|----------|-------|
| **Hotkeys (sprawf)** | Early but focused | Select text → hotkey → AI refine + paste back | Extremely close to our Stage 1 interaction model |
| **Sirius AI Tray** | Early | Tray + clipboard + screenshots + local backends | Practical tray design |
| **TrayMinion** | Early | Tray + on-device Windows AI (Phi Silica) | Native Windows AI path on Copilot+ PCs |
| **AiWinAssistant / WinAssistant** | Early | Offline WPF assistant that can launch apps & search files | Native Windows UI + system control direction |
| **FullyLocal Desktop Companion** | Early | Screen-aware companion via Ollama | Strong privacy + “almost invisible” inspiration |
| **agentic-ai-desktop-suite** | Early | Offline multimodal agent with safety layer | Good safety/allowlist patterns |
| **Alfred, Pyline, ZYRO, VoiceRefine** | Very early | Various tray/hotkey/agent experiments | Useful for patterns, not production maturity |

### Strategic Gap We Target

The market has:
- Excellent **model runners** (Ollama)
- Strong **document/RAG workspaces** (AnythingLLM)
- Decent **full chat desktops** (Jan, GPT4All)

It is still weak on:
- Lightweight, **hotkey-first**, almost-invisible Windows tools
- True **super-user** feel with strong permission gates
- Reliable experience on **4–8 GB RAM** machines without stuttering

**Our positioning:** The quiet, always-available Windows super-user that lives in the tray and only appears when called.

---

## 4. Core Design Principles (Locked Decisions)

1. **Offline-first for reasoning**  
   Main model stays local. Internet tools only when explicitly enabled and needed.

2. **Hardware honesty**  
   Target real common hardware (i5 + 4–8 GB). Quantization is mandatory (Q3/Q4 GGUF).

3. **Invisible by default**  
   System tray + small Orb. No permanent large window.

4. **Hotkey + Clipboard as primary input**  
   Select text or use clipboard → global hotkey → help appears near Orb.

5. **Windows Super-User, not Coding Agent (primary identity)**  
   Coding features come later and remain secondary.

6. **Safety is highest priority**  
   Every mutating action is permission-gated and logged. Deny-by-default.

7. **Progressive stages**  
   Ship useful value early. Do not build full agent before the interaction loop feels good.

8. **Simple, deliberate tech stack**  
   Prefer maintainable and lightweight over trendy complexity.

### 4.1 Stage 1 First Principles (Locked Decision `S1-FP-001`)

**Status:** Locked  
**Approved:** 19 November 2026, by the project owner in planning discussion  
**Implementation:** Pending  
**Verification:** Pending implementation and real Windows 10/11 testing

These principles govern every Stage 1 product, architecture, dependency, and
acceptance decision:

1. **Explicit invocation only**  
   The assistant acts only after a user hotkey. There is no continuous screen,
   clipboard, microphone, or background-content monitoring.

2. **Local or fail clearly**  
   Phase 1 reasoning stays on the machine. If the local backend or model is
   unavailable, show an actionable error; never silently use cloud inference.

3. **Read-only and side-effect free**  
   Phase 1 accepts text and returns text. It does not access files, run commands,
   control applications, or automatically paste/replace content. The user may
   explicitly copy the result.

4. **Clipboard is the reliable input contract**  
   Copied clipboard text is the guaranteed baseline. Direct selected-text
   capture is a best-effort enhancement and cannot be required for Phase 1 to
   work reliably.

5. **Responsiveness over intelligence**  
   Desktop responsiveness, non-blocking feedback, and acceptable latency take
   priority over using a larger model or maximizing answer quality.

6. **One active request, one result**  
   Phase 1 runs at most one inference request at a time. A repeated hotkey while
   busy does not queue or replace work; it shows clear "already processing"
   feedback.

7. **The UI thread never performs model work**  
   Clipboard processing, model lifecycle work, and inference run behind a
   worker/async boundary so the Orb, panel, and Quit action remain responsive.

8. **User content is ephemeral**  
   Clipboard input and generated output are not persisted or content-logged by
   default. At most, the current result may remain in memory for the active UI
   session.

9. **Resource use has an explicit budget**  
   Idle and inference CPU/RAM, latency, input/output bounds, and unload behavior
   must be measured and accepted on target hardware. Exact thresholds are set
   from real-device evidence, not guesses.

10. **Failure is a designed product state**  
    Empty/non-text input, unavailable Ollama, missing models, timeouts, invalid
    config, hotkey conflicts, and duplicate instances produce concise,
    actionable states rather than crashes or silent failure.

11. **Core boundaries remain replaceable**  
    Text capture, orchestration, inference, and presentation are separate
    contracts. Ollama and the selected UI/hotkey libraries are adapters, not
    places to embed core product behavior.

12. **Real Windows evidence decides technology**  
    Major dependency and acceptance decisions require Windows 10/11 evidence,
    including non-admin behavior, event-loop compatibility, footprint,
    packaging behavior, and clean shutdown. Non-Windows tests are supportive,
    not sufficient.

Rejected Stage 1 alternatives include ambient monitoring, required universal
selection capture, silent cloud fallback, automatic paste-back, concurrent or
queued inference, and persistent prompt/response history.

---

## 5. High-Level Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     User Interaction Layer                   │
│  Global Hotkey  │  System Tray  │  Orb UI  │  Clipboard     │
└────────────────────────────┬────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────┐
│                    Orchestrator (Async)                      │
│  - Single-request state machine                              │
│  - Context assembly                                          │
│  - Permission checks                                         │
│  - Response routing                                          │
└────────────┬───────────────────────────────┬────────────────┘
             │                               │
             ▼                               ▼
┌────────────────────────┐      ┌────────────────────────────┐
│   Inference Worker     │      │   Future Action Workers    │
│   (Ollama local HTTP)  │      │   (File, PowerShell, etc.) │
│   Q3/Q4 GGUF models    │      │   (Stage 2+)               │
└────────────────────────┘      └────────────────────────────┘
             │
             ▼
┌─────────────────────────────────────────────────────────────┐
│                 Persistence & Memory (later)                 │
│  Action Log │ Settings │ Vector DB │ Knowledge Graph        │
└─────────────────────────────────────────────────────────────┘
```

**Key architectural rules:**
- Orchestrator never blocks the UI thread.
- Model can be loaded/unloaded based on memory pressure.
- All side-effect actions go through a permission gate.
- Idle-time indexing only (never while user is actively working).

---

## 6. Stage 1 Runtime And Stack (Locked Decision `S1-STACK-001`)

**Status:** Locked  
**Approved:** 19 November 2026, by the project owner in planning discussion  
**Implementation:** Pending  
**Verification:** Pending implementation, Windows packaging, and target-device tests

Phase 1 runs as Python source during development and ships as a Windows app.
Ollama remains a separately installed local service; it and the selected model
are not bundled into the application.

| Layer | Locked Phase 1 choice | Reason |
|-------|-----------------------|--------|
| Language | Python 3.11+ | Fast iteration and good Windows/library support |
| User release | PyInstaller `--onedir --windowed` Windows app | No user Python requirement; simpler startup and diagnostics than one-file packaging |
| Inference service | Separately installed Ollama on `127.0.0.1:11434` | Local-only model lifecycle and HTTP API |
| Inference client | Direct HTTP with one reusable `httpx.AsyncClient` | Explicit contracts, streaming/timeouts, no Ollama SDK coupling |
| Model format | GGUF Q4 / Q3 through Ollama | Better fit for the target 4–8 GB class than larger models |
| UI | Standard-library Tkinter/TTK | Minimal dependency and adequate compact desktop UI |
| Tray | `pystray` + Pillow | Tray lifecycle/menu plus icon support |
| Clipboard | `pyperclip` for plaintext baseline | Small, direct Windows clipboard adapter |
| Hotkey | Win32 `RegisterHotKey` through `ctypes` | Native system-wide hotkey, conflict reporting, no keyboard-hook package |
| Single instance | Windows named mutex through `ctypes` | Native duplicate-instance guard |
| Concurrency | Tk main thread + one inference worker + bounded handoff | Responsive UI with no queued user requests |
| Config | JSON under `%LOCALAPPDATA%/OSLayerAI/` | Standard library, readable, simple recovery |
| Logging | Standard-library structured metadata logs | Diagnostics without input/output content persistence |
| Tests/tooling | `pytest`, `pytest-asyncio`, `ruff` | Focused async tests plus lint/format checks |

Initial runtime dependencies are limited to `httpx`, `pystray`, Pillow, and
`pyperclip`. Exact compatible versions will be pinned after the implementation
spike and Windows verification.

**Explicit Phase 1 non-choices:**
- Electron or another web runtime for the core application
- PySide/PyQt or CustomTkinter before standard Tkinter proves insufficient
- `keyboard` or `pynput` instead of the native hotkey API
- The Ollama Python SDK or `requests` in addition to `httpx`
- TOML/config libraries, Pydantic, `psutil`, databases, or vector stores
- Always-on large models or any cloud inference fallback

### 6.1 Development Host And Windows Evidence (`S1-DEV-001`)

**Status:** Locked  
**Approved:** 19 November 2026, by the project owner in planning discussion  
**Implementation:** Pending  
**Verification:** Pending CI/VM and physical Windows execution

Daily development may occur on macOS. Core contracts, configuration, prompts,
orchestration, Ollama HTTP integration, worker behavior, tests, and basic
Tkinter layout remain platform-independent. Windows-specific adapters must be
isolated behind platform contracts and must not be imported on macOS.

The development/verification path is:

1. Build and unit-test the platform-neutral core on macOS.
2. Use a dev trigger/adapter on macOS instead of pretending to validate the
   Windows global hotkey or named mutex.
3. Run Windows automated tests and a PyInstaller build in a Windows CI runner
   or VM for each meaningful integration slice.
4. Test the hotkey, tray, clipboard behavior, focus, DPI/multi-monitor behavior,
   shutdown, and packaged app on interactive Windows 10/11.
5. Perform final latency and CPU/RAM acceptance on a real 8 GB target-class
   Windows machine.

PyInstaller output is built on Windows; the macOS development host cannot
produce the accepted Windows executable. CI/VM results support, but do not
replace, physical Windows acceptance evidence.

---

## 7. Safety & Permissions Model

**Philosophy:** Deny by default. Explicit grant. Full audit.

- **Phase 1:** No mutating actions at all (read-only text help).
- **Later phases:** The model can propose a supported action. Application code
  validates the action, resolves its effective target, and shows the user what
  will happen. The application owns approval, execution, and auditing.
- **Approval choices:** Start with **Allow once** and **Deny**. Propose
  revocable **Allow for this folder/project** grants for specific read actions
  once scope enforcement passes. A standing grant for a specific action may
  be evaluated later. Keep explicit confirmation for each write, command, or
  other mutation. Expired, cancelled, or changed requests require fresh approval.
- **Execution and feedback:** Recheck the effective target and grant immediately
  before acting. Show approval, running, and outcome states in the panel. Log
  the timestamp, action, target, approval decision and actor or grant, and result.

Every future PowerShell, file-write, or mutating Windows action goes through
this gate. See [post-MVP design and acceptance](#93-post-mvp-design-and-acceptance).

---

## 8. Interaction Model (UX)

**Primary flow (Phase 1):**
1. User copies text to the clipboard. Direct selected-text capture may be used
   when it works reliably, but it is not the baseline contract.
2. Presses global hotkey.
3. Small Orb appears (or already visible in tray).
4. Local model processes the text (summarize, rewrite, explain, fix, etc.).
5. Response shown near the Orb or in a compact floating panel.
6. User can explicitly copy the result or dismiss it; the app does not
   automatically paste or replace text.

**Tray menu (basic):**
- Open Orb / Status
- Model status (loaded / unloaded)
- Quick settings
- Exit

**Design goals:**
- Sub-second feeling for simple requests where possible
- Never steal focus aggressively
- Clear loading / thinking state
- Easy to dismiss

---

## 9. Phase-Wise Roadmap

### Stage 1 – MVP (Current Focus)
- Global hotkey + clipboard → local model → response near Orb
- Basic system tray
- Local-only Ollama endpoint, clear model/server errors, and model load/unload
- No file writing, no system actions
- Goal: Prove the core interaction loop feels good and stays light on resources

### Stage 2
- Proper installer
- Settings UI
- [Reusable Amber Glass desktop theme](PHASE2_EXECUTION_PLAN.md#7-amber-glass-desktop-theme)
- Permission system foundation
- In-panel approval, progress, and outcome with an action log
- Read-only Activity view for recent action history in the existing window
- Simple file read (with permission)

### Stage 3
- Full text-file read/write with diff preview
- Large-file context management and safe, bounded file operations
- [Windows file type catalog and candidate rollout](PHASE3_WINDOWS_FILE_TYPES.md)
- Vector DB + basic Knowledge Graph
- Project detection heuristics
- Idle-only indexing

### Stage 4
- Coding-oriented features (multi-file awareness, command running)
- Controlled PowerShell actions
- Optional internet tools (user-gated)

### Stage 5
- Deep Windows integration polish
- Reliability, performance, edge cases
- Broader Windows API actions under the shared approval and audit flow

### 9.1 Proposed Post-MVP Inputs

The project owner requested screenshot analysis and a voice shortcut. The
recommended placement is Stage 2, after Phase 1 acceptance and the permission
foundation. The placement and runtime choices are proposed under
`XP-INPUT-001`. Both inputs use the same compact panel.

**Research TODO — one local multimodal model**

- Preferred direction: run one on-device model that accepts text, images,
  and audio. Reuse it across clipboard, screenshot, and voice requests.
  Avoid adding separate OCR or speech-to-text tools or background services
  by default. The current text pipeline remains the Phase 1 baseline.
- Start the spike with Gemma 4 E2B as a candidate. Verify that the exact
  Windows runtime and quantized build accept both image and audio input
  offline. Measure peak system RAM, CPU/iGPU load, cold/warm latency, and
  UI responsiveness on a physical 8 GB PC. Check clipboard output quality,
  small screenshot text, visual context, and Urdu-English commands.
  [Gemma 4 model variants](https://ollama.com/library/gemma4)
  and [llama.cpp multimodal support](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md)
- If one modality falls short, document the measured gap before proposing
  an optional per-feature fallback or leaving that feature disabled. Keep
  model/runtime selection and implementation pending until the spike is
  reviewed. Test 4 GB separately before claiming support.

**Screenshot analysis**

- A configurable shortcut opens a Windows picker. The first release captures
  one user-selected window, closes the capture session, and previews the image
  before analysis. Cancel discards it. Region selection can follow once window
  capture works across monitors and DPI settings. The
  [Windows capture API](https://learn.microsoft.com/en-us/windows/apps/develop/media-authoring-processing/screen-capture)
  provides a system picker and capture indication.
- Send the previewed image to the shared local model for text and visual
  interpretation. Treat screenshot content as untrusted input. If the
  model cannot read the image reliably, report that and offer another capture.

**Voice shortcut**

- A separate configurable chord starts a short recording. The same chord or
  an on-screen Stop ends it. Show when the mic is active and provide Cancel
  and an automatic time limit. The existing Win32 hotkey reports a press, so
  hold-to-talk release detection would need separate input integration.
  [Windows hotkey messages](https://learn.microsoft.com/en-us/windows/win32/inputdev/wm-hotkey)
- Use the shared local model to transcribe the audio and show editable text.
  Start with spoken prompts and
  existing read-only text actions, such as “summarize the copied text.”
  Require an explicit Run after review. Voice must follow the same permission
  and confirmation flow for future system actions. A wake word and combined
  voice-plus-screenshot requests are outside this first release.
- Handle silence, denied microphone access, and unavailable devices with
  clear feedback. Language support depends on the single-model benchmark.

**Shared acceptance**

- Capture begins only from explicit user input. Keep one active request across
  clipboard, screenshot, and voice. Cancelling, locking the session, or
  quitting releases capture resources and discards the data.
- Keep pixels, audio, and transcripts in memory for the active request.
  Exclude them from logs, telemetry, and persisted history. Use local models
  only, and cap image size and recording duration.
- Unit-test routing, cancellation, busy rejection, timeouts, cleanup, and
  zero model calls on denied, blank, or invalid input. Test that text in an
  image is data and that a transcript cannot execute an action by itself.
- Test the packaged Windows build as a standard user, with the network off
  after prerequisites are installed. Cover multi-monitor scaling, protected
  or empty frames, microphone permissions, and noisy speech. On a physical
  8 GB PC, compare latency, peak RAM, and responsiveness against the clipboard
  baseline. Keep both features optional and off by default until they pass.

### 9.2 Hermes Desktop Patterns to Evaluate

[Hermes Agent](https://github.com/NousResearch/hermes-agent) publishes its
source, including its desktop app, under the repository's
[MIT license](https://github.com/NousResearch/hermes-agent/blob/main/LICENSE).
If we reuse source code, check the license on the specific files and preserve
the required copyright and license notices. The items below are design
references for the existing hotkey and tray UI.

Hermes Desktop uses Electron, TypeScript, and React. Its desktop UI talks
to the Python agent in a separate process over JSON-RPC/WebSocket. The agent
builds model context, executes registered tools, and feeds each result back
to the model. It uses SQLite with FTS5 for session history. Ollama can serve
the selected local model. The tool approval and progress patterns apply to
our Python/Tk tray app without a desktop stack change.
[Hermes Desktop source](https://github.com/NousResearch/hermes-agent/blob/main/apps/desktop/README.md) ·
[Hermes architecture](https://hermes-agent.nousresearch.com/docs/developer-guide/architecture) ·
[Ollama integration](https://docs.ollama.com/integrations/hermes-desktop)

- **Stage 2, screenshot preview:** Hermes Desktop attaches a screenshot to a
  draft for review. Use the same review step in our compact response panel:
  pick one window, preview it, then explicitly run local analysis or cancel.
  Voice input follows the editable transcript flow in §9.1. Both depend on
  the one-model benchmark. [Hermes Desktop docs](https://github.com/NousResearch/hermes-agent/blob/main/apps/desktop/README.md)
- **Stage 2, visible action status:** For the planned permissioned file read,
  show the selected file and requested action before approval. Show running,
  completed, or failed status in the same panel and record the outcome in the
  action log. [Hermes tool execution](https://hermes-agent.nousresearch.com/docs/developer-guide/agent-loop)
- **Stage 3, reusable workflows:** Evaluate user-managed presets for common
  tasks alongside the planned project context and local memory. Keep saved
  preferences editable and removable. [Hermes skills and memory](https://hermes-agent.nousresearch.com/docs/user-guide/features/overview)

These ideas are post-MVP candidates. Evaluate them against the existing
keyboard-first workflow and the resource budget on a physical 8 GB Windows PC.
Keep one user-initiated action at a time. Keep multi-step agent loops, automatic
skill creation, self-improving user profiles, messaging gateways, subagents,
multiple terminal backends, heavyweight sandbox stacks, and always-on large
contexts outside this roadmap. Command isolation needs its own Phase 4 review.

### 9.3 Post-MVP Design and Acceptance

Stage 2 development starts with one permissioned file read while the
[Phase 1 closeout checks](PHASE1_EXECUTION_PLAN.md#15-exit-criteria--ready-for-stage-2)
continue on the Phase 1 build. The first slice validates the approval and
action log design before Stage 3 writes or Stage 4 commands use it. The
Windows build, VDI checks, and 8 GB benchmark remain Phase 1 sign-off criteria.
The [Phase 2 execution plan](PHASE2_EXECUTION_PLAN.md#1-first-slice--one-approved-text-file-read)
specifies the backend files, approval and read logic, and unit acceptance for
the first slice. Develop and test the Orb in macOS development mode while the
native Windows checks are pending. The plan also defines shared request admission,
cancellation and timeout behavior, and proposed Activity retention and clear
controls.

The proposed flow is **suggest → preview → approve → recheck → execute →
report**. The model can suggest a typed request for one supported action.
The application validates it against the supported actions, shows the exact
target or command, and binds approval to that request. The app reports
execution status from the actual tool result, such as `File read` or `Command
finished with exit code 0`. Denial, approval expiry, failure, and cancellation
have distinct outcomes. If a command is stopped after it begins, the outcome
shows that it started and may have already changed the system.

| Stage | Design to settle | Acceptance checks |
|---|---|---|
| 2 — permissioned file read | Start with one user-selected file and **Allow once / Deny**. Show the resolved path before approval. Set separate approval and execution timeouts. Show **Waiting for approval**, **Reading**, and the actual outcome. Record timestamp, action, target, who approved or which grant applied, and outcome. Add revocable folder/project read grants after scope checks pass. | Read an approved file once. Verify denial, approval expiry, cancellation before execution, a changed target, and out-of-scope requests cause zero file reads. For saved read grants, test revocation and scope rechecks. Verify audit results omit file contents and raw model prompts. |
| 2 — Activity history | After the first file read works, add a read-only **Activity** view in the existing window. Show recent actions with time, target, approval decision, and outcome. Propose a local `actions.db` using Python `sqlite3` under `%LOCALAPPDATA%/OSLayerAI/`, separate from diagnostic logs. Set a retention limit before release. Keep file contents, clipboard data, prompts, and model replies out of the history. | Verify recent entries appear newest first and survive restart. Cover success, denial, timeout, and cancellation. Verify opening Activity causes zero model calls and that expired entries are removed from the view and storage. |
| 2 — Windows installer | Define the install and update flow with separately installed Ollama. Show how to recover when Ollama or the selected model is missing. Specify what settings survive upgrades and what uninstall removes. | Test clean install with and without prerequisites, upgrade with existing settings, and uninstall. Verify the compact desktop flow from the installed build. |
| 3 — edits and recovery | Show a diff or before/after preview and provide Cancel. Bind explicit write confirmation to that exact diff and file revision. Define restore after a failed or unwanted write. | Exercise approval, cancellation, stale preview, interrupted write, and restore. Verify cancelled and stale edits leave the file intact. |
| 3 — memory and presets | Define what can be saved, what the user can edit or delete, and how saved data is removed from search. Set CPU, RAM, and storage budgets for idle indexing. Evaluate reusable presets for common tasks. | Edit and remove a saved item, then verify search reflects the change. Measure indexing on the 8 GB target and verify it yields when the user invokes the hotkey. |
| 4 — PowerShell and internet tools | Define allowed commands and an execution boundary. Preview the exact command and working directory. Require explicit confirmation, a timeout, and cancellation. Record the real exit status where available. Give optional internet tools a separate grant. | Verify denied, expired, and altered requests do not execute. Check working-directory scope, timeouts, cancellation, and audit outcomes. Confirm internet tools require their own grant. |
| 5 — Windows API actions | Define each supported action and its target. Show the effect before approval. Use the same execution-time checks, status, and audit record. | Test a permitted action, denial and cancellation before execution, and an API failure. Verify the actual result is reflected in the panel and log. |

For Stage 3, evaluate **Use as context** for Activity. The user selects and
previews specific entries. After confirmation, send only the reviewed fields
to the local model for that request. Treat the entries as data.

Screenshot and voice remain the research track in §9.1. Benchmark one local
text/image/audio model on the physical 8 GB target before choosing a runtime
or considering separate OCR or speech-to-text tools.

### 9.4 TODO — Windows Startup and Ollama Readiness

Evaluate this as part of Stage 2 installer and Settings work after Phase 1
acceptance. Keep one desktop experience with two processes. OS-Layer AI owns
the Windows tray, global hotkey, clipboard, response panel, and future action
approvals. The separately installed Ollama process serves local inference over
loopback and handles model loading and unloading.

- Offer an opt-in **Start at sign-in** setting. Start hidden in the Windows
  tray, with the global shortcut ready and no PowerShell window required.
- Check whether local Ollama is reachable and the selected model is available.
  Give a specific next step in the existing panel when Ollama is missing or
  stopped, or the model is missing. Let the user retry after setup.
- Verify that sign-in starts one tray instance, that the shortcut works from
  another app, and that readiness can recover without restarting OS-Layer AI.
  Leave bundling Ollama or model files as a separate decision.

### 9.5 Large-File Context and Read/Write Architecture

**Stage 2 baseline.** Read one approved UTF-8 `.txt` file per request, with an
initial 8 KiB (8,192-byte) limit. Use a bounded read to detect an oversized
file and return a clear error. Keep file access, permission checks, and future
model context assembly separate so the same approval flow can support larger
files later.

**Stage 3 design work.** Establish the architecture before lifting the
single-file limit or enabling general file writes:

- **Read in chunks.** Validate the approved file before reading it on a
  background worker. Bound memory, bytes scanned, and time. Support progress,
  cancellation, and handle cleanup. Keep track of source lines or ranges and
  handle UTF-8 characters that span chunk boundaries.
- **Build model context from approved content.** For a focused question,
  select relevant passages and keep their source locations. For a full
  summary, evaluate per-chunk summaries followed by a combined summary.
  Budget tokens for input and output, cap total model work, and tell the user
  when only part of a file was processed. Check scope before reusing any
  cached passages or index results.
- **Write from a reviewed diff.** Bind approval to the exact target, file
  revision, and proposed change. Revalidate before writing. Evaluate staging
  the edit and safely replacing the file on Windows. Define recovery from
  interrupted writes and preserve the original when an edit is cancelled or
  rejected. Show a fresh preview when the file changes after approval.
- **Verify on the 8 GB target.** Test large files, UTF-8 split points, token
  limits, cancellation, concurrent edits, interrupted writes, and restore.
  Measure peak RAM and UI responsiveness. Keep file content out of diagnostic
  logs and the action history.

Chunk sizes, token budgets, and the Windows write and recovery mechanism are
design choices to validate. Stage 4 can extend the same approval and context
rules to multiple files with a shared request budget.

Use the [Phase 3 Windows file type catalog](PHASE3_WINDOWS_FILE_TYPES.md#phase-3-rollout)
to choose the first text formats and evaluate read-only extraction for common
documents. Enable file formats per operation after their acceptance checks.

---

## 10. Key Risks & Pitfalls (Must Cover)

| Risk | Mitigation |
|------|------------|
| Model causes system freeze on low RAM | Strict quantization + unload when idle + memory monitoring |
| Hotkey conflicts / reliability on Windows | Test multiple libraries; provide configurable hotkey |
| UI feels laggy or “heavy” | Keep Orb extremely lightweight; avoid heavy frameworks early |
| Scope creep into full coding agent too early | Explicit Stage 1 non-goals; protect the super-user identity |
| Permission system becomes complex / ignored | Start simple, make every mutation require clear consent |
| Users expect cloud-level quality | Set expectations; focus on usefulness + privacy + speed of access |
| Packaging / distribution pain on Windows | Plan Stage 2 installer carefully; avoid fragile PyInstaller defaults |

---

## 11. Success Metrics (High Level)

**Stage 1 success looks like:**
- Hotkey reliably triggers on Windows 10/11
- Response appears near Orb without opening a full chat window
- Runs without freezing a real 8 GB machine using Q4 models
- Feels faster and more native than opening any existing local chat app
- Users understand it as “my Windows helper” rather than “another AI chatbot”

---

## 12. Document Hierarchy

- **This file (`docs/MASTER_BLUEPRINT.md`)** = Source of truth for vision, locked
  product/architecture decisions, safety constraints, competition, and roadmap.
- **`docs/PHASE1_EXECUTION_PLAN.md`** = Source of truth for the detailed, actionable
  scope and acceptance contract of the first release.
- **`docs/DECISION_REGISTER.md`** = Canonical decision lifecycle and
  traceability ledger. It links stable decision IDs to their source, plan,
  verification, and full implementation commit hashes without replacing the
  source decision content.
- **`.codex/KNOWLEDGE_BASE.md`** = Derived working summary for agents and
  contributors; it is updated after canonical sources or decision state change.
- **`.codex/README.md`** = Workflow/read-order guide, not product authority.
- Future phase documents will reference this master blueprint.

If the decision register conflicts with a linked canonical source, the source
wins for decision content and the register must be corrected. The register is
authoritative for decision lifecycle and commit-traceability state.

---

**End of Master Blueprint**  
All major decisions above are considered locked unless explicitly revisited.  
Next concrete artifact: Phase 1 Execution Plan.
