"""Semantic Workspace coverage for the dual-source Program hard cut.

The formal Workspace Program Monitor is driven through the existing
``WorkspaceDriver``/``PreviewDriver`` user path across a V1 -> V2 source cut.
The bounded cut prewarm is issued from the Program execution window, the
accepted frame follows the Program contribution, and no stale frame from the
previous source survives the cut.  Offscreen passing here is regression
evidence only, not physical GUI/audio acceptance.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import shutil

import pytest
from PySide6.QtWidgets import QApplication

from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_CUT = Time(13, 25)


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _copy_fixture(name: str, tmp_path: Path) -> Path:
    source = (_FIXTURES / name).resolve()
    destination = tmp_path / name
    shutil.copy2(source, destination)
    return destination


def _prepare_hard_cut_project(tmp_path: Path) -> Path:
    _copy_fixture("preview_25fps.mp4", tmp_path)
    _copy_fixture("video_only.mp4", tmp_path)
    return _copy_fixture("preview_hard_cut_project.movix.json", tmp_path)


def test_workspace_dual_source_hard_cut_is_program_read_only(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    project_file = _prepare_hard_cut_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()

    window.open_project(project_file)
    driver.process_events()

    runtime = window._current_runtime()
    assert runtime is not None
    session_owner = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    initial = session_owner.observe()
    assert not initial.state.is_dirty

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    coordinator = window._current_runtime().preview_runtime.coordinator

    preview.click_play()
    preview.wait_for_playing(True)

    # While playing the first source, the bounded window already reaches the
    # next contribution, so the cut prewarm targets V2 at the exact cut point.
    prewarm = coordinator._video_cut_prewarm_request
    assert prewarm is not None
    assert prewarm.clip_id == "clip-b"
    assert prewarm.timeline_time == _CUT

    # AV Preview §9/§27.5: crossing the cut clears the previous contribution's
    # frame and the next contribution's frame is accepted asynchronously (the
    # cut prewarm is bounded best-effort), so `video_time > CUT` alone does not
    # mean the V2 frame has been accepted yet.  Observe every state sample from
    # before the cut until a V2 frame matching the current demand is accepted
    # and presented, and check the whole window for a stale V1 frame.
    observed: list[tuple[Time, str | None]] = []

    def v2_accepted_and_presented() -> bool:
        state = coordinator.state
        request = state.video_request
        accepted_clip = None if state.frame is None else state.frame.clip_id
        observed.append((state.video_time, accepted_clip))
        presented = preview.root.qt_av_frame
        presented_clip = None if presented is None else presented.frame.clip_id
        return (
            state.video_time >= _CUT
            and request is not None
            and request.clip_id == "clip-b"
            and accepted_clip == "clip-b"
            and presented_clip == "clip-b"
        )

    driver.wait_for(
        v2_accepted_and_presented,
        description=(
            "V2 frame to be accepted and presented at or after the V1 -> V2 cut"
        ),
        timeout_ms=15_000,
    )

    # After the cut the authoritative Program contribution is V2, and no
    # accepted frame from V1 is observed at or past the cut for the whole
    # window up to (and including) V2 acceptance.
    assert coordinator.state.video_request is not None
    assert coordinator.state.video_request.clip_id == "clip-b"
    stale = [
        clip_id
        for video_time, clip_id in observed
        if video_time >= _CUT and clip_id == "clip-a"
    ]
    assert stale == [], f"stale V1 frames past the cut: {stale}"
    assert any(
        video_time >= _CUT and clip_id == "clip-b"
        for video_time, clip_id in observed
    )

    preview.click_pause()
    preview.wait_for_playing(False)

    # Seek back before the cut restores the V1 contribution.
    preview.seek_to_time(Time.seconds(Fraction(1, 5)))
    assert coordinator.state.video_request is not None
    assert coordinator.state.video_request.clip_id == "clip-a"

    current = session_owner.observe()
    assert not current.state.is_dirty
    assert current.state.project_revision == initial.state.project_revision
    assert current.semantic_snapshot.sha256 == initial.semantic_snapshot.sha256
    assert current.editing.history == initial.editing.history

    window.close()
    driver.process_events()
