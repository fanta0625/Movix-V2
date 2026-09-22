"""Real-control Qt proof that a non-frame-aligned material window places.

The formal Media Panel drag must show a ghost whose width and whose committed
Clip agree with the app-resolved placement window. For a 25/1 source of
``799/25`` s on a ``30/1`` Project the derived window is floored to ``958/30`` s
(``movix.app._frame_time``); the source stays exact and the video Element is
conformed with ``NEAREST_FRAME``. This is the UI-level companion to
``tests/app/test_placement_frame_boundary.py`` (``TE-REQ-052A``,
``TE-REQ-113``, ``Sequence / Program Model §15.5``).
"""

from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
import shutil
from typing import Any

import pytest

from movix.core import ConformPolicy, Time, TimeRange

pytest.importorskip("PySide6")

from movix.ui.qt import WorkspaceWindow  # noqa: E402

from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_FIXTURE_PROJECT = "av_sync_preview_project.movix.json"
_FIXTURE_MEDIA = "av_sync_preview.mp4"
_ALIGNED = Time(958, 30)


def _application() -> Any:
    from PySide6.QtWidgets import QApplication

    return QApplication.instance()


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _non_aligned_project(tmp_path: Path) -> Path:
    data = json.loads((_FIXTURES / _FIXTURE_PROJECT).read_text(encoding="utf-8"))
    data["sequence"]["program_settings"]["edit_rate"] = {
        "numerator": 30,
        "denominator": 1,
    }
    data["timeline"]["tracks"] = []
    data["sequence"]["main_media_track_id"] = None
    for asset in data["assets"]:
        for stream in asset["streams"]:
            stream["duration"] = {"value": 799, "timescale": 25}
            if stream["kind"] == "video":
                stream["frame_rate"] = {"numerator": 25, "denominator": 1}
    target = tmp_path / "boundary.movix.json"
    target.write_text(json.dumps(data), encoding="utf-8")
    shutil.copy2((_FIXTURES / _FIXTURE_MEDIA).resolve(), tmp_path / _FIXTURE_MEDIA)
    return target


def _open(window: WorkspaceWindow, project_file: Path) -> WorkspaceDriver:
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(project_file) is not None
    driver = WorkspaceDriver(window, application=_application())
    driver.process_events()
    timeline = driver.timeline()
    envelope = timeline.root._input_envelope()
    if envelope is not None and envelope.viewport.horizontal_scale != Fraction(1, 1):
        timeline.root._propose_horizontal_scale(Fraction(1, 1))
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
        driver.process_events()
    return driver


def _session(window: WorkspaceWindow) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _asset_ids(driver: WorkspaceDriver) -> tuple[str, ...]:
    return tuple(
        str(projection.asset_id)
        for projection in driver.media_panel().root.projections
    )


def test_non_aligned_drop_ghost_and_commit_agree(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _non_aligned_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]

        target = timeline.canvas_global_point(Time.seconds(3))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True, ghost
        # 1x zoom is 100 logical px/s; the ghost width is the resolved duration.
        expected_width = float(_ALIGNED.to_fraction()) * 100.0
        assert abs(float(ghost["width"]) - expected_width) < 1e-6

        media.release_asset_drag(target)
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="non-aligned composite drop committed",
            observe=timeline.rendered_card_keys,
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        tracks = tuple(state.project.timeline.tracks)
        assert len(tracks) == 1
        clip = tracks[0].items[0]
        assert clip.timeline_range == TimeRange(Time.zero(), _ALIGNED)
        video = clip.video_elements[0]
        assert video.source_range == TimeRange(Time.zero(), _ALIGNED)
        assert video.conform is ConformPolicy.NEAREST_FRAME
        audio = clip.audio_elements[0]
        assert audio.source_range == TimeRange(Time.zero(), _ALIGNED)

        # Undo/Redo restore the exact aligned values.
        timeline.click_undo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes the non-aligned placement",
            observe=timeline.rendered_card_keys,
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores the non-aligned placement",
            observe=timeline.rendered_card_keys,
        )
        redone = tuple(_session(window).observe().project.timeline.tracks)[0]
        assert redone.items[0].timeline_range == TimeRange(Time.zero(), _ALIGNED)
    finally:
        _dispose(window, qt_application)
