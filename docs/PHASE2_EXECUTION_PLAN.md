# Phase 2 Execution Plan

## 1. First Slice — One Approved Text File Read

Build a backend that can read one user-selected local UTF-8 `.txt` file after
**Allow once**. Use the [Master Blueprint](MASTER_BLUEPRINT.md#93-post-mvp-design-and-acceptance)
and proposed decision `XP-ACT-001` as the policy reference. Phase 1 Windows
acceptance continues in parallel on the Phase 1 build.

This slice delivers the approval logic, Windows reader, and automated tests.
The [Orb integration](#4-orb-and-worker-integration) can be developed and
tested in macOS development mode while
[native Windows verification](#3-native-windows-verification) is pending.
Native results still gate Windows acceptance. Activity, SQLite, Ollama
context, writes, folder grants, large files, and multi-file requests are
outside this backend slice.

### Required Code Changes

| File | Change |
|---|---|
| `src/oslayer/core/file_read.py` (new) | Add `FileReadService` with `prepare`, `allow_once`, `deny`, and `cancel`. Define typed preview, target snapshot, result, and error codes. Inject a monotonic clock and a narrow file adapter. Keep OS calls outside the service. Keep the content field out of result representations used for debugging. |
| `src/oslayer/platform/windows/file_read.py` (new) | Implement metadata inspection, verified read-handle opening, and bounded byte reading. Load Win32 bindings only when constructing the Windows adapter. Keep native errors behind typed file-read errors. |
| `tests/test_file_read.py` (new) | Test the approval state machine, bounded UTF-8 decode, timeouts, cancellation, and result privacy with a fake adapter and clock. |
| `tests/test_windows_file_read.py` (new) | Test handle ownership and Windows path and identity checks with a fake Win32 API. Add Windows-only temporary-file checks for a real read and replacement between preview and approval. |

Keep `TextRequest`, `Orchestrator`, `DesktopSession`, `InferenceWorker`, Tk,
and CLI dispatch as they are for this slice. The existing request contracts
and worker are designed for text inference. The new service is synchronous and
callable from a background thread when the UI integration is added.

### Logic and Limits

1. **Prepare the preview.** Take one absolute file path from the trusted
   application caller. Reserve one request slot during preparation, approval,
   and reading. Accept a regular local fixed-drive file with a `.txt`
   extension, case-insensitive, and reject network paths, devices, alternate
   streams, directories, reparse-point files, and unsupported extensions.
   Inspect metadata with a read-attributes handle, close it, and retain the
   resolved display path, volume and file ID, length, and last-write time.
   Check the resolved path as well as the input. Return an opaque request ID
   and the resolved path for preview. Preparation reads zero content bytes.
   Apply the handle-relative path traversal in §2 to preview and execution.
2. **Accept one decision.** Use the opaque request ID for every decision.
   Start a monotonic approval deadline when the preview is ready. Default to
   **60 seconds**. A lock makes the transition from pending to approved and
   consumed atomic. Duplicate, unknown, expired, denied, or cancelled
   requests cannot open a content reader. A second request while the slot is
   active returns **Busy**. Release the slot on terminal outcomes, and expire
   stale approvals when the next operation checks them. No timer thread is
   needed for this backend slice.
3. **Reopen and verify the handle.** Open the previewed path with read-only
   access and read sharing only. Compare the resolved path, identity, and
   revision metadata from that open handle against the preview snapshot.
   Reject a missing, replaced, redirected, or changed target before reading
   bytes. Read through that same verified handle and close it on every exit.
   Use handle-based inspection and file identity rather than relying on a
   path-only check. [Windows file open and sharing rules](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) · [Resolved path from a handle](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfinalpathnamebyhandlew) · [Windows file identity](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info)
4. **Read at most 8,193 bytes.** Reject a file known to be over **8,192 bytes**
   by metadata. Also enforce the byte cap on the read itself to detect an
   oversized result. Decode strict UTF-8, accepting an optional UTF-8 BOM.
   The cap includes any BOM. Return a typed result with the text on success.
   Return a clear error for unsupported input, a changed or unavailable
   target, denied access, an oversized file, or invalid UTF-8. Keep the file
   text in memory and record only event type, outcome, and error category in
   diagnostic logs. The result supplies the outcome for later Activity wiring.
5. **Handle cancellation and deadlines.** Start a separate **5-second**
   execution deadline when approval is consumed. Check cancellation and the
   deadline before open and after I/O returns. After handle verification,
   use the same lock to check cancellation and the deadline and mark the
   content read as started. Keep the actual I/O outside the lock. If
   cancellation or timeout wins before that transition, read zero bytes.
   If the read already started, discard any returned text and clean up when
   the operation returns.
   This synchronous slice uses cooperative deadlines. A hard deadline for
   stalled Windows I/O would require a separate native I/O design.

The deadlines and size limit are initial defaults. Revision metadata detects
normal edits and replacement. It does not prove the original byte content was
unchanged, since the approval preview performs no content read. Windows drive
and handle checks must fail closed when identity cannot be established.

### Unit Test Acceptance

| Case | Expected result |
|---|---|
| Prepare a valid path, then allow once | Preview contains its resolved path and reads zero bytes. Approval opens and verifies one read handle, returns the UTF-8 text, and closes the handle. A fresh request can follow. |
| Deny, cancel before read, or allow at/after the approval deadline | Return the matching outcome. The content reader receives zero calls. An expired pending request releases the slot. |
| Unknown request ID, duplicate approval, and two concurrent approvals | Invalid IDs cannot affect the active request. Exactly one caller consumes approval and reads the file. A second active request returns Busy without replacing the first. |
| File replaced, removed, edited, or redirected after preview | Return a target or access error. No bytes are read. Any opened handle closes. The slot is reusable after failure. |
| Invalid path forms and file types | Reject relative, network or mapped-drive, device, alternate-stream, directory, reparse-point, and non-`.txt` selections. Assert zero content reads. Test `.TXT` as valid. |
| File size and encoding | Accept empty, Unicode, UTF-8 BOM, and exactly 8,192-byte inputs. Reject a known oversized file before content read and an oversized result after at most 8,193 bytes. Reject invalid UTF-8 without returning partial text. |
| Execution timeout and cancellation races | Use a fake clock and synchronization events. Prove a cancellation or deadline before read causes zero content reads. A late result is discarded and handles close. |
| Windows open/read failures and privacy | Missing, denied, and sharing-error cases return actionable outcomes. Every owned handle closes once. Captured diagnostics and result representations exclude the file body and raw path. |

Run focused tests on macOS using the fakes, then the full suite and Ruff
checks. Run the Windows-only tests on Windows CI or VDI to verify native
handle identity and reads. A passing fake adapter suite provides portable
logic coverage. Native Windows behavior requires Windows evidence.

```text
python -m pytest tests/test_file_read.py tests/test_windows_file_read.py
python -m pytest
python -m ruff check .
python -m ruff format --check .
```

**Done:** The backend and tests pass, the Windows-only results are recorded,
and existing Phase 1 entry points still pass their regressions. Reverting
this slice requires no data migration because the backend adds no persistent
state or production entry point.

## 2. Windows Path Hardening

The current reader rejects a redirected target after opening its handle.
A directory link can redirect the initial metadata open. The handle-relative
traversal below addresses it. Verify this path before Windows acceptance.

- **`src/oslayer/platform/windows/file_read.py`:** Keep the existing absolute
  drive-letter and filename validation. Resolve the selected fixed drive to its
  local volume GUID root and open and validate that root as a directory. Fail
  closed if that mapping or validation fails. On both preview and approval,
  open each path component relative to the validated parent handle using one
  name per `NtCreateFile` call and `FILE_OPEN_REPARSE_POINT`. Verify each
  intermediate handle is a regular directory on the same local volume and
  reject reparse points before opening the next component. Use metadata-only
  access for preview and a read-only handle on approval. Keep the same
  verified final handle for the bounded read. Close every owned handle on
  success and failure. Return a typed unsupported-target error for reparse
  points. A failed relative open ends the request. [Relative opens and reparse options](https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntcreatefile) · [Volume GUID lookup](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getvolumenameforvolumemountpointw)
- **`tests/test_windows_file_read.py`:** Extend the fake API to verify the
  parent handle and one-component name on every open. Test a normal nested
  path, a final symlink, a directory link to another local directory, a
  directory link to a simulated UNC target, and a parent replaced between
  preview and execution. The traversal must stop at a reparse point, attempt
  zero descendant opens through it, read zero content bytes, and close every
  owned handle once. Test a root validation failure and prove there is no
  fallback to an absolute-path open. Keep target identity checks from §1.

## 3. Native Windows Verification

- **`tests/test_windows_file_read.py`:** Run the existing real read and
  same-size replacement tests. Add a sharing-violation test that holds a
  handle with incompatible sharing after preview and expects `FILE_IN_USE`
  on approval with no returned text. Add native UTF-8 tests at exactly 8,192
  bytes and at 8,193
  bytes. Include a multibyte character at the valid byte boundary. Verify
  oversized files are rejected and successful handles can be closed and files
  removed. Exercise a real local directory link on a Windows runner or VDI
  that can create it. Use the fake API for the UNC redirect case.
- **Windows CI or VDI:** Run the focused suite from §1 and record the Windows
  version, revision, and native pass/skip results in this plan. A skipped
  native case still needs evidence from a Windows environment that supports it.

## 4. Orb and Worker Integration

Develop and test the UI before the native Windows run. The macOS `--dev`
entry point uses a development adapter that reads selected files through the
same approval service. Windows uses the native adapter. Keep the existing
single Tk window and render status on the UI thread.

- **`src/oslayer/ui/app.py` and `src/oslayer/ui/file_read_panel.py` (new):** Add
  a **Read file** control in the existing window. Show the exact path
  and **Allow once / Deny / Cancel** in the panel. Disable approval while
  preparing or reading and after expiry. Use a Tk timer to show expiry while
  the preview is visible. The backend remains the authority on approval
  validity. Display the outcome in the same panel.
- **`src/oslayer/core/file_read.py`:** Include the monotonic approval deadline
  in the preview. Notify the desktop caller when approval is consumed, with
  the request ID and execution deadline. Send the notification outside the
  service lock and before opening the content handle. The UI timers use these
  deadlines and the UI ignores timer events from older requests.
- **`src/oslayer/core/desktop_session.py`:** Own one admission decision for
  clipboard requests and file requests. While the picker, preview, or read is
  active, a clipboard hotkey or second file request shows Busy. Block new file
  requests while clipboard inference runs. Run metadata and content I/O in a
  bounded background file worker and post events through the existing desktop
  handoff. Keep synchronous file I/O off both the Tk thread and the inference
  event loop. Use one daemon file worker so an uninterruptible native call
  cannot keep the process alive on Quit. Track the request ID and ignore late
  events for cancelled or superseded requests. If cancellation happens before
  the preview returns, cancel that preview as soon as preparation returns.
- **Close, Quit, Cancel, and timeout:** Closing the file view hides it and
  cancels the active request. Cancel keeps the panel open. Quit stops new
  work, cancels the active request, and closes the UI without waiting for
  stalled file I/O. Invalidate a pending preview immediately. If I/O is still
  running at the five-second execution deadline, show **Timed out. Waiting
  for the file operation to finish.** Keep retry disabled until the worker
  returns and releases its handles. Discard late file content in every case.
- **Acceptance in `tests/test_ui_app.py` and `tests/test_desktop_session.py`:**
  Verify the preview and decision controls use the same window. Test the
  shared Busy rule in both directions, picker cancel, approval expiry, close
  and quit during pending approval and blocked I/O, and retry after cleanup.
  Verify Quit completes with a blocked fake reader, and a late result never
  reopens the panel or displays file text. Run the existing clipboard and tray
  tests as regressions.

**Mac smoke test:** Launch with `.venv/bin/python -m oslayer --dev`, then use
**Control → Read file** to select a local UTF-8 `.txt` file under 8 KiB.
Check the displayed path, choose **Allow once**, and verify the text appears
in the same window. Repeat and choose **Deny** to verify the text stays hidden.
An automated live Tk smoke test displayed a real Mac file after approval. It
injected the tray action and file selection. Native Windows checks are pending.

## 5. Activity Storage and User Controls

Activity follows the file-read flow. The initial retention policy is
**30 days and at most 1,000 entries**.

- **`src/oslayer/core/action_history.py` (new) and Windows paths:** Use Python
  `sqlite3` with a per-user database under `%LOCALAPPDATA%/OSLayerAI/`.
  Save one row per completed action request with a request ID, timestamp,
  action type, target, approval decision and source, and outcome code. Exclude
  file contents, clipboard text, prompts, and model replies. Serialize inserts,
  pruning, and clearing outside Tk. Prune old rows when opening history and
  after writes. Retain the newest rows when applying the count limit.
- **`src/oslayer/ui/activity_panel.py` (new) and `ui/app.py`:** Show recent
  entries newest first in the existing window. Provide **Clear history** with
  confirmation. Clear committed entries only. Actions that finish after
  clearing can add new entries. If a history write fails, keep the actual
  file-read result and show **Activity history could not be saved**. Never
  retry the file read to recover a history write.
- **Acceptance in `tests/test_action_history.py` (new) and `tests/test_ui_app.py`:**
  Verify persistence across restart, one row per request, both retention
  limits, clear confirmation and cancellation, and writes that finish after
  clear. Simulate storage failure and confirm the UI keeps the real result and
  reports the missing history row. Opening or clearing Activity makes zero
  model calls.

**Mac smoke test:** In `--dev`, complete one approved and one denied read.
Open **Activity** and verify both outcomes appear. Quit and relaunch to check
that the entries persist. Use **Clear history** and test both confirmation
choices with disposable history entries. Windows VDI acceptance is pending.
An automated live Tk smoke test verified the Activity row and confirmed Clear
history against a temporary database. The test supplied the file selection and
confirmation programmatically.

## 6. Session Folder Read Permissions

Add **Allow for this folder** to the file preview. It grants read permission
for eligible `.txt` files directly in the displayed folder until the app
quits. The user still picks a file for every read. Subfolders and other
folders require their own approval. Use the same per-file size limit and
identity checks as **Allow once**.

Bind the grant to the resolved folder path, volume, and validated directory
chain. Recheck the grant and the open file before reading. Revoking a grant
prevents reads that have yet to start. Discard text returned from an in-flight
read if its grant was revoked. Settings lists the current session folders
and provides **Revoke**. Activity records whether the user approved the
folder or the read reused a folder grant.

**Mac smoke test:** Approve one file with **Allow for this folder**. Select
another `.txt` file from the same folder and verify it opens using the grant.
Select a `.txt` file from a subfolder and verify it still asks for approval.
Open **Settings → Folder permissions**, select the folder, and click **Revoke**.
Selecting a file directly in that folder now prompts for approval again.
Repeat these checks on Windows VDI after the native path tests pass.

## 7. Amber Glass Desktop Theme

The project owner selected Amber Glass as the design direction for the four
existing screens. Use the saved mockups as visual references:
[Response](design/amber-glass/response.png),
[Read file](design/amber-glass/read-file.png),
[Activity](design/amber-glass/activity.png), and
[Settings](design/amber-glass/settings.png). Use the existing Tk/TTK app and
its one-window, tray-first interaction. The mockups are documentation assets.

### A. Shared Theme and Window Shell

- **`src/oslayer/ui/style.py`:** Keep `configure_theme` as the single entry point.
  Define one immutable theme with semantic colors, fonts, spacing, control
  sizes, and status colors. Register Tk named fonts and TTK styles once per
  root. Use the same tokens for classic Tk widgets through a shared function
  that supplies text widget options. Use platform UI fonts with a Tk default
  fallback and preserve Tk scaling. Put button, navigation, text field, combo
  box, checkbox, table, scrollbar, selection, disabled, and focus states here.
  Panels select styles by role. They share the palette and spacing values.
- **Initial palette targets:** canvas `#0F111B`, surface `#1A1D2E`, input and
  table surface `#22263A`, main text `#F3F1F7`, muted text `#B6B9CF`, violet rim
  `#7775E9`, amber `#FFC356`, focus `#ADA8FF`, and error `#FF8794`. Use opaque
  slate surfaces and a thin rim to suggest glass while keeping text contrast
  consistent. Keep native window controls. Tune these values after comparing
  Mac and Windows screen captures.
- **`src/oslayer/ui/app.py`:** Build one shared header with the small Orb,
  OS-Layer AI title, and existing **Response / Settings / Read file / Activity**
  navigation. Use the theme's selected, hover, and focus styles. Preserve the
  tray-first startup and use the same Tk root for every view. Let the header
  wrap to two rows below 560 logical pixels of content width. Size the workspace
  for the active screen, keep it centered at large sizes, and let taller forms
  scroll within the window when needed. Keep the response panel compact.
- **Acceptance:** `tests/test_ui_style.py` checks named widget styles and state
  colors, normal text contrast of at least 4.5:1, and shell layout at narrow,
  normal, and wide sizes. Extend `tests/test_ui_app.py` for shared navigation,
  one-root reuse, hidden startup, and Close/Quit behavior. Inspect the frame
  with minimum-size and maximized windows on both platforms.

### B. Orb Asset and States

- **`src/oslayer/ui/orb.py`:** Replace the status-only label with a small
  smoke-glass Orb and an accessible text status. Use typed visual states
  **Ready**, **Working**, **Awaiting approval**, **Result**, and **Error**.
  `ui/app.py` maps desktop events to these states. `ui/file_read_panel.py`
  sends explicit states for checking, awaiting approval, reading, and outcome.
  Keep state selection independent of the wording of status messages.
- Use a small transparent runtime PNG and cache images for the supported display
  scales using existing Pillow support. Draw the warm core and violet rim from
  the approved direction. If the Working state animates, use one local Tk
  timer capped at 12 frames per second, with a static indicator for reduced
  motion. Set `OSLAYER_REDUCE_MOTION=1` before launch for the static indicator.
  Stop drawing updates when leaving Working, hiding the window, or
  shutting down. Keep written labels visible for all states.
- **`src/oslayer/ui/assets/amber-orb.png`, `pyproject.toml`, and
  `packaging/oslayer.spec`:** Produce a standalone transparent icon-sized
  asset based on the reference. Load it via `importlib.resources`, declare it
  as package data, and collect it into the Windows bundle. Provide a simple
  drawn status dot with the same text label if the resource cannot load.
- **Acceptance:** `tests/test_orb.py` covers each state, scheduling one active
  timer, stopping it on state change or hide, static behavior, and fallback
  when the resource is unavailable. Verify the Orb in source mode and from
  the packaged Windows `.exe`. Check its readability at 100%, 150%, and 200%
  display scaling.

### C. Apply the Theme to the Four Screens

| File | Exact visual change | Acceptance |
|---|---|---|
| `src/oslayer/ui/response_panel.py` | Inset dark answer area using the shared text styles. Give **Copy** the primary style and **Close** the secondary style. Keep text selection and scrolling. | `tests/test_response_panel.py` covers selection and the existing Copy/Close behavior. Verify a short answer stays compact and long text scrolls. |
| `src/oslayer/ui/file_read_panel.py` | Use an inset full-path area, the shared status styles, and a wrapped action row. Style **Allow once** as primary. Keep **Allow for this folder**, **Deny**, **Cancel**, and **Close** readable. Preserve the folder scope and approval expiry feedback. | `tests/test_file_read_panel.py` covers approval, disabled controls, timeout, and late-result handling. Verify long paths wrap or scroll and all action buttons remain reachable at the minimum window width. |
| `src/oslayer/ui/activity_panel.py` | Apply the shared table styles for headers, row striping, focus, and selection. Style **Refresh** and **Clear history**, and keep the five existing columns. | Extend the panel checks in `tests/test_action_history.py` for row rendering, focus and scroll access to the full target, and confirmation before clearing. |
| `src/oslayer/ui/settings_panel.py` | Align fields and labels with shared form padding. Style model and action selectors, the disabled Custom instruction field, Save, and the session folder permission selector and Revoke. Retain the full selected folder path. | `tests/test_settings_panel.py` covers input states and revocation. Verify the long form remains reachable at small sizes and high DPI. |

### D. Rollout and Regressions

Implement A, B, and C as reviewable slices that can each be reverted. Review
Mac development screenshots first, then repeat at Windows VDI display scales
and in the packaged build. Exercise hotkey response, file approval and denial,
Activity and Clear history, model settings, folder revocation, and closing or
quitting mid-request. Check keyboard navigation, visible focus, and long
paths. Measure idle responsiveness and resource use against the existing UI
on the 8 GB target. Keep answers and pending approvals visible until the user
acts. The planned change is presentation only and requires no config or
Activity database migration.
