"""Child process entry used by the cross-process recovery acceptance test.

The parent starts this module twice with the *real* product composition, a real
workspace directory and a real recovery directory:

``protect``
    Opens a real Workspace window, applies one real persistent edit through the
    ProjectSession, lets the recovery owner publish a usable candidate, then
    terminates the process without any normal Close/Exit so exactly an abnormal
    exit is simulated.

``recover``
    Starts a fresh process against the same recovery directory, discovers the
    already published candidate, restores it into a new tab through the real
    Router command, and reports the resulting tab state as one JSON line.

Both modes print one JSON line and never touch the user's real recovery data:
the recovery directory is supplied by the parent test as an explicit root.
"""

from __future__ import annotations

import json
import os
import sys
from fractions import Fraction
from pathlib import Path


def _settings():
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings

    return ProgramSettings(
        FrameRate(25, 1),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )


def _require_headless_qt() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _create_owner(root: Path, clock: list[float]):
    from movix.app import ProjectRecoveryOwner

    return ProjectRecoveryOwner(
        root=root,
        _monotonic=lambda: clock[0],
        _wall_clock=lambda: 1_700_000_000.0 + (clock[0] - 1_000.0),
    )


def _protect(workspace_dir: Path, recovery_root: Path) -> int:
    _require_headless_qt()
    from PySide6.QtWidgets import QApplication

    from movix.app import NewWorkspaceProjectRequest, Workspace
    from movix.editing import ProjectEditRequest, ReplaceProgramSettingsEdit
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._project_recovery_binding import _bind_project_recovery_root

    application = QApplication.instance() or QApplication([])
    _bind_project_recovery_root(application, recovery_root)
    clock = [1_000.0]
    recovery = _create_owner(recovery_root, clock)
    window = WorkspaceWindow(Workspace(_project_recovery=recovery))
    window.show()
    application.processEvents()

    target = workspace_dir / "Crash Project.movix"
    created = window.workspace.new_project(
        NewWorkspaceProjectRequest(
            project_name="Crash Project",
            sequence_name="Sequence",
            timeline_name="Timeline",
            target=target,
            replace_existing=False,
            program_settings=_settings(),
            expected_workspace_revision=(
                window.workspace.observe().workspace_revision
            ),
        )
    )
    if created.status.value != "committed":
        print(json.dumps({"mode": "protect", "error": "new_project failed"}))
        return 2
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    current = observation.project.sequence.program_settings
    from movix.core import ProgramCanvas, ProgramSettings

    changed = ProgramSettings(
        current.edit_rate,
        ProgramCanvas(
            current.canvas.width_pixels + 16,
            current.canvas.height_pixels,
            current.canvas.pixel_aspect_ratio,
        ),
    )
    edit = session.editing.execute(
        ProjectEditRequest(
            observation.editing.version,
            (ReplaceProgramSettingsEdit(changed),),
            "Unsynced edit",
        )
    )
    if edit.status.value != "committed":
        print(json.dumps({"mode": "protect", "error": "edit failed"}))
        return 2
    window._sync_from_workspace()
    application.processEvents()

    # Advance the injected monotonic clock past the two-minute promise and let
    # the real background writer publish one usable candidate.
    clock[0] += 120.0
    recovery.tick()
    if not recovery.flush(20.0):
        print(json.dumps({"mode": "protect", "error": "writer did not settle"}))
        return 2
    recovery.tick()
    state = recovery.observe()
    if not state.candidates:
        print(json.dumps({"mode": "protect", "error": "no candidate"}))
        return 2
    candidate = state.candidates[0]
    source_bytes = target.read_bytes()
    print(
        json.dumps(
            {
                "mode": "protect",
                "candidate_id": candidate.candidate_id,
                "state": candidate.state.value,
                "display_name": candidate.display_name,
                "project_file_size": len(source_bytes),
                "protections": len(state.protections),
            }
        ),
        flush=True,
    )
    # Abnormal termination: no Close, no Exit, no further recovery write.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(1)


def _recover(workspace_dir: Path, recovery_root: Path) -> int:
    _require_headless_qt()
    from PySide6.QtWidgets import QApplication

    from movix.app import RestoreRecoveredProjectRequest, Workspace
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._project_recovery_binding import _bind_project_recovery_root

    application = QApplication.instance() or QApplication([])
    _bind_project_recovery_root(application, recovery_root)
    clock = [1_000.0]
    recovery = _create_owner(recovery_root, clock)
    window = WorkspaceWindow(Workspace(_project_recovery=recovery))
    window.show()
    application.processEvents()
    recovery.refresh()
    state = recovery.observe()
    usable = [item for item in state.candidates if item.recoverable]
    if not usable:
        print(
            json.dumps(
                {
                    "mode": "recover",
                    "error": "no usable candidate",
                    "states": [item.state.value for item in state.candidates],
                }
            ),
            flush=True,
        )
        return 2
    candidate = usable[0]
    content = recovery.load_candidate(candidate.candidate_id)
    result = window.workspace.restore_recovered_project(
        RestoreRecoveredProjectRequest(
            candidate_id=candidate.candidate_id,
            project=content.project,
            source_path=content.candidate.source_path,
            source_schema=content.candidate.source_schema,
            display_name=content.candidate.display_name,
            snapshot_time=content.candidate.snapshot_time,
            expected_workspace_revision=(
                window.workspace.observe().workspace_revision
            ),
        )
    )
    tabs = window.workspace.observe().tabs
    recovered = [
        item for item in tabs if item.source_kind.value == "recovered"
    ]
    source_file = workspace_dir / "Crash Project.movix"
    print(
        json.dumps(
            {
                "mode": "recover",
                "restore_status": result.status.value,
                "recovered_tabs": len(recovered),
                "is_dirty": bool(recovered and recovered[0].is_dirty),
                "display_name": recovered[0].display_name if recovered else None,
                "source_file_exists": source_file.is_file(),
                "source_file_size": (
                    source_file.stat().st_size if source_file.is_file() else None
                ),
                "candidate_states": [
                    item.state.value for item in recovery.observe().candidates
                ],
            }
        ),
        flush=True,
    )
    window._close_project_recovery(timeout=5.0)
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        raise SystemExit("usage: <protect|recover> <workspace-dir> <recovery-root>")
    mode, workspace, recovery = argv
    if mode == "protect":
        return _protect(Path(workspace), Path(recovery))
    if mode == "recover":
        return _recover(Path(workspace), Path(recovery))
    raise SystemExit(f"unknown mode: {mode}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
