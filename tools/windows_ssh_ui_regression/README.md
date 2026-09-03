# Windows SSH UI Regression Harness v0.1

This developer tool starts the formal `movix` entry on an already logged-in,
unlocked Windows desktop while the controller is invoked through SSH. It is
intended for repeatable technical regression at the end of UI implementation.
It does not replace physical-console product acceptance.

There is no direct Product or PRD requirement for this harness. Its owner is
the repository test/tooling surface. It does not change Movix production code,
public API, Project data, editing history, or the accessibility deferral in
`REVIEW-DESIGN-DESKTOP-ACCESSIBILITY-DEFERRAL-006N`.

## Coverage

The v0.1 runner verifies the following through the formal entry:

- a run-local `movix.exe` opens the requested Project in a new Qt product
  window;
- the Timeline title and viewport buttons are exposed through Windows UIA;
- `Fit Sequence` accepts a real pointer click;
- Product Menu opens, exposes File and Edit, and closes with Escape;
- a non-empty workspace screenshot is captured;
- the window closes normally with exit code zero and no traceback or fatal
  console output;
- the branch stays `main` and the complete Git working-tree fingerprint is
  unchanged.

The embedded QQuick Timeline currently does not expose stable child UIA
controls. The Product Menu button and some panel headings also lack stable UIA
names, so the menu check uses its production `Alt+M` shortcut. Snap, Clip
drag/trim, overlays, and other QML-internal behavior remain owned by the
existing PySide6/QTest regressions. Visible DPI, hover, focus, native dialogs,
RHI/backend/device behavior, visual quality, and final product judgment still
require the formal `movix` command at the physical console.

## Prerequisites

- Run on Windows from an SSH session using the same account that owns the
  interactive desktop.
- Keep that account logged in and the desktop unlocked, with Explorer running.
- Prefer a dedicated non-administrator test account. The scheduled task always
  requests `Interactive` logon with `Limited` run level and stores no password.
- Close every existing Movix product window before starting.
- Ensure `python.exe`, Git, PySide6, and the current Movix desktop dependencies
  are available to the account. The controller resolves the real Python image
  before scheduling and never puts a Microsoft Store alias in the task action.
- The first run may need package-index access to install the pinned harness
  dependencies. Nothing is uploaded by the harness.

The screenshot contains whatever the selected Project displays. All artifacts
stay locally under the ignored `tests/.tmp/` tree; review and remove them when
they are no longer needed.

## Run From SSH

From the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  tools\windows_ssh_ui_regression\run.ps1
```

The default Project is the checked-in linked A/V fixture. To select another
Project or a specific real base interpreter:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  tools\windows_ssh_ui_regression\run.ps1 `
  -ProjectPath E:\path\to\project.movix.json `
  -BasePython C:\path\to\python.exe `
  -TimeoutSeconds 120
```

The controller creates a unique per-run virtual environment under
`tests/.tmp/windows-ssh-ui-*/`, installs the current working tree as a wheel,
and schedules the exact run-local Python and `movix.exe`. Therefore source and
package-data changes included by the existing build configuration are tested
even when they have not been committed or pushed. The fingerprint still covers
all tracked, staged, and untracked repository content. Any repository change
during environment creation or execution fails the run instead of mixing two
source snapshots.

The scheduled task has no trigger, runs only on demand, has a bounded execution
time, and is unregistered in controller cleanup. The run-local environment and
raw configuration are deleted; the compact JSON report, console capture, and
screenshot remain in the printed artifact directory.

## Results And Authority

Exit code zero and `status: VERIFIED` mean the v0.1 technical checks passed.
`status: CONFLICT` means a prerequisite, identity, interaction, process,
console, cleanup, or Git invariant failed. Inspect `controller-summary.json`,
`report.json`, and the local console files in the printed artifact directory.

This evidence can close only the checks named in the report. It cannot close a
Product scenario, the full Timeline/Desktop UI, accessibility, performance,
Windows platform support, release readiness, or a physical GUI smoke item.
