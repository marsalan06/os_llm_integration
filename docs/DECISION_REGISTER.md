# OS-Layer AI Decision Register

**Updated:** 7 December 2026
**Purpose:** Canonical ledger for approved project decisions, their lifecycle,
verification state, and associated implementation commits.

## Reference Hierarchy

1. `docs/MASTER_BLUEPRINT.md` defines product vision, locked principles,
   architecture, safety constraints, and roadmap authority.
2. Phase execution plans, currently `docs/PHASE1_EXECUTION_PLAN.md`, define the
   actionable scope, sequencing, and acceptance contract for a phase.
3. This register is the canonical traceability ledger. It records decision
   status and links each decision to its authoritative source, plan,
   verification, and implementation commits; it does not silently override the
   linked source.
4. `.codex/KNOWLEDGE_BASE.md` is a derived working summary and must be updated
   after canonical decision changes.
5. `.codex/README.md` defines agent workflow and read order, not product policy.

If a register summary conflicts with its linked canonical source, the source
wins for decision content and this register must be corrected. This register
wins for decision lifecycle and commit-traceability state.

## Register Rules

- Use a stable ID such as `S1-FP-001`, where the prefix identifies the stage or
  cross-project scope, the middle token identifies the decision area, and the
  final number is monotonic within that area.
- Record architecture, privacy/security, permissions, data or API contracts,
  platform/runtime boundaries, packaging/release behavior, migrations,
  rollback behavior, and other decisions that constrain multiple changes.
- Routine implementation details and reversible local refactors do not need a
  register entry unless the project owner explicitly promotes them.
- Never change a locked decision silently. Add rationale and approval evidence
  for amendments; preserve superseded decisions and point them to replacements.
- Never invent, predict, or abbreviate a commit hash in this register. Use the
  full hash, followed by a short scope note, only after the commit exists.
- Implementation commits should include one `Decision-ID: <ID>` Git trailer
  per associated decision so all related commits remain discoverable with Git.
- A commit cannot record its own final hash. Create the implementation commit,
  capture its full hash, then backfill the relevant entry in a follow-up
  traceability commit.
- The follow-up documentation commit does not need to record its own hash here;
  its `Decision-ID:` trailer and Git history provide that link and avoid an
  infinite self-reference chain.
- Append corrective, completion, rollback, and reimplementation hashes. Do not
  replace earlier implementation history.
- Mark implementation or verification complete only when the full decision or
  stated verification has actually been delivered.

## Status Vocabulary

### Decision status

- `Proposed`: under discussion and not approved.
- `Accepted`: approved but still intentionally revisable.
- `Locked`: approved project constraint; explicit approval is required to
  amend or supersede it.
- `Superseded`: retained for history and linked to its replacement.
- `Rejected`: considered and intentionally not adopted.

### Implementation status

- `Pending`: no implementation commit recorded.
- `Partial`: some required scope exists; remaining work is stated.
- `Implemented`: the complete decision is represented in implementation.
- `Rolled Back`: implementation was reverted; the decision entry explains its
  current disposition.

### Verification status

- `Pending`: required checks have not run.
- `Partial`: only listed checks have passed; remaining checks are explicit.
- `Verified`: all acceptance evidence defined by the decision has passed.
- `Failed`: evidence disproved the current implementation or assumption and a
  follow-up is required.

## Entry Template

```markdown
## <DECISION-ID> — <Title>

- **Decision status:** Proposed | Accepted | Locked | Superseded | Rejected
- **Decision date:** YYYY-MM-DD
- **Category:** Architecture | Privacy | Runtime | Packaging | UX | ...
- **Approval evidence:** Who approved it and where
- **Canonical source:** File and heading
- **Related plan:** File and heading
- **Affected areas:** Packages, modules, workflows, or stages
- **Implementation status:** Pending | Partial | Implemented | Rolled Back
- **Verification status:** Pending | Partial | Verified | Failed

### Decision

Concise statement of the adopted constraint or behavior.

### Rationale

Why the decision was made.

### Alternatives considered

- Alternative and why it was not selected.

### Implementation commits

- `Pending`, or `<full-commit-hash>` — scope note

### Verification evidence

- `Pending`, or exact checks/results

### Corrective, completion, or rollback commits

- `None`, or `<full-commit-hash>` — scope note
```

## Registered Decisions

## XP-UI-001 — Shared Amber Glass Desktop Theme

- **Decision status:** Proposed
- **Decision date:** 2026-12-10
- **Category:** Desktop design and shared UI architecture
- **Approval evidence:** The project owner selected Amber Glass as the visual direction and requested a central theme plan for the four current screens.
- **Canonical source:** `docs/MASTER_BLUEPRINT.md` — Stage 2 roadmap
- **Related plan:** [Phase 2 Amber Glass desktop theme](PHASE2_EXECUTION_PLAN.md#7-amber-glass-desktop-theme)
- **Affected areas:** Tk/TTK styles, window layout, Orb, Response, Read file, Activity, Settings, and runtime asset packaging
- **Implementation status:** Implemented
- **Verification status:** Partial

### Decision

Use the Amber Glass mockups to guide a single shared theme in `ui/style.py`.
Keep the existing tray-first Tk/TTK window. Use semantic colors and named
styles across the four screens. Give the Orb a visual indicator and a text
status. Treat implementation palette, sizing, and animation details as
proposed until verified on Mac and Windows.

### Rationale

A central theme supports consistent controls, navigation, and accessibility
while keeping the desktop dependency and resource footprint small.

### Alternatives considered

- Per-screen palettes and widget overrides, which make maintenance and visual
  consistency harder.
- A new desktop toolkit or a composited overlay, which adds implementation and
  packaging work beyond the theme update.

### Implementation commits

- `5b4b6b3d0192d8dab571412af416e56612dfc740` — shared Tk/TTK theme, Orb and runtime asset, four desktop views, design references, and regression tests.

### Verification evidence

- `.venv/bin/python -m pytest -q --tb=short` passed 303 tests and skipped six
  native Windows tests. Ruff passed. The live Mac Tk check covered the four
  views, minimum and wide layouts, response selection and Copy, folder
  approval and revocation, and clearing Activity. The Windows VDI display
  scales, packaged build, and 8 GB resource check remain open.

### Corrective, completion, or rollback commits

- `None`

## XP-ACT-001 — Approval and Execution for OS Actions

- **Decision status:** Proposed
- **Decision date:** 2026-12-08
- **Category:** Action architecture, permissions, and auditing
- **Approval evidence:** Project owner requested a roadmap realignment around approval, previews, action feedback, and auditing. The rollout details are proposed.
- **Canonical source:** `docs/MASTER_BLUEPRINT.md` — “Safety & Permissions Model”
- **Related plan:** `docs/MASTER_BLUEPRINT.md` §§9.3 and 9.5, and [Phase 2 Execution Plan](PHASE2_EXECUTION_PLAN.md)
- **Affected areas:** Action validation, permission scoping, UI status, audit records, file operations, PowerShell, and Windows adapters
- **Implementation status:** Partial
- **Verification status:** Partial

### Decision

Start with one permissioned file read in Stage 2. The model can propose a
supported action. The application validates it, previews the effective
target, collects explicit approval, rechecks scope at execution time, and
reports and audits the actual outcome. Start with **Allow once** and **Deny**.
Evaluate revocable scoped read grants after single-use approval is verified.
Reuse the flow for diff-approved writes, controlled commands, and deeper
Windows actions. Mutating requests require individual confirmation.

Add a read-only Activity view in Stage 2 for recent action outcomes. Propose
local SQLite storage for structured metadata and a retention limit. Evaluate
explicit, user-selected sharing of individual entries with the local model in
Stage 3.

Keep the Stage 2 file read bounded to one UTF-8 text file. Before extending
it to large files, design separate file access and model context assembly,
with scoped reads and revision-bound writes. The blueprint lists the open
limits and recovery checks.

The Phase 2 plan proposes rejecting redirected directory components during
Windows traversal. The project owner requested testing the Orb integration on
Mac before the native Windows run. The plan also specifies the shared Busy
rule, late-result handling, and the first Activity retention, clear, and
storage-failure behavior. Native Windows verification remains pending.

### Rationale

A small first action lets us verify permission checks, cancellation, and user
feedback on the existing tray and panel workflow before adding side effects.

### Alternatives considered

- Broad standing grants — defer until narrow grants and revocation are proven.
- A general agent loop with direct tool execution — outside the proposed
  single-action workflow and lightweight desktop target.

### Implementation commits

- `432e7fc78d0113494c880eae1ad3521e99938f49` — bounded text reads,
  single-use and session-folder approvals, and handle-based Windows traversal.
- `74242708969c2c65956d87f946f97b56e7698728` — local SQLite Activity history,
  retention, and the Activity view.
- `8caf6edd8d221d2d5464c2f1d12d6bf5c2c62e5a` — desktop file approval, shared
  request admission, folder revocation in Settings, and Activity integration.

### Verification evidence

- macOS: 292 automated tests passed. Ruff lint and formatting checks passed.
- The project owner reported passing the Mac desktop test from Ollama startup
  through clipboard processing, file approval, and Activity. Automated live
  Tk checks also passed grant, reuse, revoke, and fresh approval.
- Pending: six native Windows tests and the packaged Windows desktop flow.
  Write, command, and deeper OS actions remain future scope.

### Corrective, completion, or rollback commits

- `None`

## XP-INPUT-001 — On-Demand Screenshot and Voice Inputs

- **Decision status:** Proposed
- **Decision date:** 2026-12-06
- **Category:** Input UX, privacy, platform integration, and resource use
- **Approval evidence:** Project owner requested both features and confirmed one local model as the research direction. Stage placement and runtime selection remain proposed.
- **Canonical source:** `docs/MASTER_BLUEPRINT.md` — “Proposed Post-MVP Inputs”
- **Related plan:** `docs/MASTER_BLUEPRINT.md` §9.1, pending a post-MVP execution plan
- **Affected areas:** Windows capture/hotkeys, microphone, local multimodal inference, worker, and UI
- **Implementation status:** Pending
- **Verification status:** Pending

### Decision

Research one on-device multimodal model for text, one-shot screenshot analysis,
and a separate voice shortcut after Phase 1. Keep independent OCR and
speech-to-text tools out of the default stack. Use explicit activation,
temporary input in memory, and review before running a request. Recommend
Stage 2 after its permission foundation. The Windows hardware spike is a TODO.

### Rationale

One shared model could extend the tray workflow with fewer runtime dependencies.
Measure privacy, packaging, and resource costs on target Windows hardware
before committing to a runtime.

### Alternatives considered

- Separate OCR and speech engines — optional, per-feature fallbacks only if
  measurements justify them.
- Always-on listening or capture — conflicts with explicit invocation.
- Cloud OCR or speech — conflicts with local processing for these inputs.

### Implementation commits

- `Pending`

### Verification evidence

- `Pending`

### Corrective, completion, or rollback commits

- `None`

## S1-FP-001 — Stage 1 First Principles

- **Decision status:** Locked
- **Decision date:** 2026-11-19
- **Category:** Product architecture, privacy, UX, and resource safety
- **Approval evidence:** Project-owner approval in the Stage 1 planning discussion
- **Canonical source:** `docs/MASTER_BLUEPRINT.md` — “Stage 1 First Principles”
- **Related plan:** `docs/PHASE1_EXECUTION_PLAN.md` — “Locked Stage 1 First Principles”
- **Affected areas:** All Stage 1 components, dependencies, UX, logging, testing, and acceptance
- **Implementation status:** Partial
- **Verification status:** Partial

### Decision

Stage 1 uses explicit invocation, fully local reasoning, read-only behavior,
clipboard-first input, one active request, non-blocking UI work, ephemeral user
content, measurable resource budgets, designed failure states, replaceable
boundaries, and real Windows acceptance evidence.

### Rationale

The MVP must prove a private, lightweight interaction kernel before adding
agent actions, persistence, or broader automation.

### Alternatives considered

- Ambient monitoring — rejected for privacy and idle-resource reasons.
- Cloud fallback — rejected because Phase 1 guarantees local reasoning.
- Automatic paste-back and side effects — rejected to preserve read-only safety.
- Concurrent/queued inference — rejected for predictability and low-RAM behavior.

### Implementation commits

- `529b8fa4fe0e7a47b515a593ea657b48833a28f0` — package scaffold, typed
  contracts, configuration, prompts, paths, and safe logging foundation.
- `b96f1771ab83c86ca099d04f485f7b3e3c852a9e` — loopback-only Ollama
  client and explicit model lifecycle boundary.
- `8ea79db2b1a5595cc5e7e4ad7e276aa9b5c6592b` — single-request
  orchestration, worker lifecycle, and source-mode CLI.
- `0a4bfcc00dad469c3a0ffed201af4dea90c33d14` — explicit clipboard input for
  the source-mode CLI, with empty and unavailable clipboard handling.
- `fad5a83750a677fc4b6138aed352462ee50a87ed` — standalone tray lifecycle with
  explicit Quit, actionable failures, and metadata-only diagnostics.
- `a8e39aa7182b52d52192adef478e2f466a6716b2` — explicit desktop capture,
  native hotkey/mutex adapters, safe settings recovery, and a single worker slot.
- `5156e2168e43428bff898cabb59211a2c5e16fd1` — local-only model enforcement
  and the clipboard desktop flow with one window and explicit Copy.

### Verification evidence

- macOS/Python 3.12: 78 unit tests passed; Ruff lint/format, compileall,
  dependency consistency, and CLI help passed.
- Clipboard slice: 82 unit tests and Ruff lint/format passed. The project owner
  confirmed a live clipboard-to-summary run on macOS.
- Tray slice: 104 unit tests and Ruff lint/format passed, including checks
  that tray mode leaves the clipboard and inference path idle.
- Desktop closeout: 184 unit tests and Ruff lint/format passed. A live macOS
  run with synthetic input showed a local Ollama response and closed cleanly.
- The project owner confirmed the Notepad clipboard-to-response flow in
  Windows VDI with `Ctrl+Shift+K`. Remaining Windows checks and physical
  target-class testing are tracked in [Windows Acceptance](WINDOWS_ACCEPTANCE.md).

### Corrective, completion, or rollback commits

- `None`

## S1-STACK-001 — Stage 1 Runtime, Stack, And Packaging

- **Decision status:** Locked
- **Decision date:** 2026-11-19
- **Category:** Runtime architecture, dependencies, and packaging
- **Approval evidence:** Project-owner approval in the Stage 1 technical-stack discussion
- **Canonical source:** `docs/MASTER_BLUEPRINT.md` — “Stage 1 Runtime And Stack”
- **Related plan:** `docs/PHASE1_EXECUTION_PLAN.md` — “Locked Tech Choices For Phase 1” and “Locked Folder Structure”
- **Affected areas:** Package layout, runtime dependencies, Ollama boundary, Windows adapters, UI, configuration, build output
- **Implementation status:** Partial
- **Verification status:** Partial

### Decision

Develop with Python 3.11+ and ship a Windows PyInstaller `--onedir --windowed`
app. Use a separately installed local Ollama service through direct `httpx`
calls, Tkinter/TTK, `pystray`, Pillow, `pyperclip`, Win32 hotkey/mutex adapters
through `ctypes`, JSON settings, and a bounded single-worker handoff.

### Rationale

This stack minimizes dependencies, keeps platform behavior explicit, preserves
replaceable boundaries, and supports the low-resource target.

### Alternatives considered

- Ollama SDK or duplicate HTTP clients — rejected to keep one explicit boundary.
- PySide/PyQt, CustomTkinter, or Electron — rejected for the initial lightweight baseline.
- `keyboard`/`pynput` — rejected in favor of the native Windows hotkey API.
- One-file packaging — not selected for the Phase 1 baseline due to startup and diagnostic tradeoffs.

### Implementation commits

- `529b8fa4fe0e7a47b515a593ea657b48833a28f0` — Python package and the
  framework-independent Stage 1 core.
- `b96f1771ab83c86ca099d04f485f7b3e3c852a9e` — typed HTTP boundary for
  Ollama generation and model load/unload operations.
- `8ea79db2b1a5595cc5e7e4ad7e276aa9b5c6592b` — CLI entry point and
  orchestration flow connecting core contracts to Ollama.
- `0a4bfcc00dad469c3a0ffed201af4dea90c33d14` — wired the approved `pyperclip`
  dependency into the source-mode CLI.
- `fad5a83750a677fc4b6138aed352462ee50a87ed` — standalone tray mode using
  the approved `pystray` and Pillow stack.
- `a8e39aa7182b52d52192adef478e2f466a6716b2` — Windows adapters, desktop
  settings, and bounded worker lifecycle.
- `2bc942d183792b7a17571a2d93d871993b96b222` — Windows `pystray` and macOS
  AppKit menu integration for the desktop host.
- `5156e2168e43428bff898cabb59211a2c5e16fd1` — Tk/TTK desktop UI and
  Ollama model verification, status, and idle unload.
- `703cb14ab94726eef34c925d0f77095b8b2d802e` — windowed launcher,
  PyInstaller onedir spec, and Windows CI workflow.

### Verification evidence

- macOS/Python 3.12: package install, 78 unit tests, Ruff lint/format,
  compileall, dependency consistency, and CLI help passed.
- Live macOS CLI generation passed with local Ollama and `qwen2.5:1.5b`.
  The suite reached 82 unit tests, including clipboard coverage.
- Tray slice: 104 unit tests passed, including mocked backend startup,
  shutdown, and failure handling. Interactive Windows tray testing is pending.
- Desktop closeout: 184 unit tests and Ruff lint/format passed. Workflow YAML
  and PyInstaller spec syntax were checked locally.
- Tray consistency: 185 unit tests and Ruff lint/format passed, including
  mocked Windows tray actions and startup shortcut recovery.
- Windows VDI: the project owner confirmed a response from copied Notepad
  text using `Ctrl+Shift+K`. Packaged Windows build, remaining Win32/UI
  checks, and physical 8 GB acceptance are pending.

### Corrective, completion, or rollback commits

- `92ee5db1f67a6ecad885dd06d37026b73ca67232` — aligned the Windows Tk and
  tray flow with macOS Control/Quit and kept shortcut recovery in the app.

## S1-DEV-001 — macOS Development And Windows Verification

- **Decision status:** Locked
- **Decision date:** 2026-11-19
- **Category:** Development workflow and platform verification
- **Approval evidence:** Project-owner approval in the macOS development discussion
- **Canonical source:** `docs/MASTER_BLUEPRINT.md` — “Development Host And Windows Evidence”
- **Related plan:** `docs/PHASE1_EXECUTION_PLAN.md` — “macOS Development And Windows Verification”
- **Affected areas:** Platform adapters, development mode, CI/VM checks, packaging, manual acceptance
- **Implementation status:** Partial
- **Verification status:** Partial

### Decision

Use macOS for platform-neutral development with a dev adapter, Windows CI/VM
for automated tests and packaging, interactive Windows for integration, and a
physical 8 GB target-class Windows machine for final performance acceptance.
The accepted Windows package must be built on Windows.

### Rationale

Core development can proceed efficiently on macOS, but Win32 integrations,
packaging, desktop behavior, and low-resource acceptance require Windows
evidence and must not be deferred until release.

### Alternatives considered

- Treating macOS behavior as Windows evidence — rejected because platform APIs and desktop behavior differ.
- Deferring all Windows tests until the end — rejected because integration risk would accumulate.
- Treating CI/VM as final UX/resource evidence — rejected because interactive and physical hardware behavior is required.

### Implementation commits

- `529b8fa4fe0e7a47b515a593ea657b48833a28f0` — macOS-compatible Python
  package, configuration, core contracts, and unit-test foundation.
- `8ea79db2b1a5595cc5e7e4ad7e276aa9b5c6592b` — source-mode local request
  flow that remains independent of future Windows adapters.
- `fad5a83750a677fc4b6138aed352462ee50a87ed` — macOS tray development support
  with accessory activation and main-thread icon visibility.
- `a8e39aa7182b52d52192adef478e2f466a6716b2` — isolated macOS development
  trigger and paths alongside Windows adapters.
- `2bc942d183792b7a17571a2d93d871993b96b222` — native macOS menu-bar adapter.
- `5156e2168e43428bff898cabb59211a2c5e16fd1` — tray-first macOS development
  launch with the same local desktop workflow.
- `703cb14ab94726eef34c925d0f77095b8b2d802e` — Windows CI build and
  packaging workflow for future native verification.

### Verification evidence

- macOS/Python 3.12: platform-neutral package, tests, and CLI checks passed.
- The project owner confirmed the tooltip and Quit with accessory mode enabled
  explicitly on macOS. Unit tests cover enabling it at startup.
- Native macOS smoke checks passed for live local generation with synthetic
  input, single-window layout, and tray Control/Quit with hidden startup.
- Tray consistency: 185 unit tests passed on macOS. The Windows VDI checklist
  covers Control/Quit, hidden startup, focus, DPI, and shortcut recovery.
- Windows VDI: the project owner confirmed the basic Notepad hotkey flow
  using a Mac keyboard. Windows CI, PyInstaller build, the remaining
  interactive checks, and physical target-device evidence are pending.

### Corrective, completion, or rollback commits

- `92ee5db1f67a6ecad885dd06d37026b73ca67232` — applied the macOS interaction
  baseline to Windows and documented the matching VDI acceptance checks.
