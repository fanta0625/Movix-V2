"""Timeline seam block and library feedback against the reference editor.

Every assertion goes through real Workspace controls and real pointer input.
The seam block is a presentation of one Timeline-owned transition, so the
tests check the same three things the reference recording shows: the drawn
coverage, the value shown next to it, and the object a pointer press resolves.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import FrameRate, StreamKind, Time, TrackKind
from movix.core._project_codec import project_to_bytes
from movix.media import CadenceProbeMode, import_probed_asset, probe_local_media
from movix.ui.viewmodel.timeline import _format_decimal_seconds_label
from tests.core.support import make_empty_project, project_document_context
from tests.ui.support import WorkspaceDriver
from tests.ui.support.composite import video_clip
from tests.ui.test_qt_workspace_window import _dispose_window

pytest.importorskip("PySide6")

RATE = FrameRate(25)
CLIP_FRAMES = 50
MEDIA = (
    Path(__file__).resolve().parents[1] / "fixtures/media/av_sync_preview.mp4"
)


def _write(path: Path, project: object) -> Path:
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def _cut_project() -> object:
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    project = make_empty_project(
        name="Seam block", project_id="seam-block", edit_rate=RATE,
    )
    probe = probe_local_media(
        MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    video = next(
        stream for stream in probe.streams if stream.kind is StreamKind.VIDEO
    )
    stream_id = f"video-stream-{video.container_stream_index}"
    asset = import_probed_asset(
        project, probe, asset_id="camera", name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, MEDIA.as_posix(),
        ),
        confirmed_stream_ids=(stream_id,),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    for index, source_start in enumerate((0, CLIP_FRAMES)):
        editor.insert_clip("track", video_clip(
            f"clip-{index}", asset.id, stream_id,
            duration=Time.frames(CLIP_FRAMES, RATE),
            timeline_start=Time.frames(index * CLIP_FRAMES, RATE),
            source_start=Time.frames(source_start, RATE),
        ))
    return project


def _session(window: object) -> object:
    tab = next(tab for tab in window.workspace.observe().tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )


def _open(qt_application, tmp_path: Path, *, zoom: bool = True):
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "seam.movix", _cut_project())
    window = WorkspaceWindow()
    try:
        assert window.open_project(path)
    except BaseException:
        window.deleteLater()
        raise
    window.resize(1600, 900)
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    timeline = driver.timeline()
    if zoom:
        timeline.zoom_in_until_scale_at_least(2)
    driver.wait_for(
        lambda: timeline.root._input_envelope() is not None,
        description="first accepted Timeline envelope",
        timeout_ms=30_000,
    )
    for _ in range(40):
        qt_application.processEvents()
    return window, driver, timeline


def _cues(timeline: object, kind: str) -> list:
    envelope = timeline.root._input_envelope()
    if envelope is None:
        return []
    return [
        cue for cue in envelope.snapshot.caption_cues if cue.kind == kind
    ]


def _place_transition(application, driver: WorkspaceDriver, timeline) -> list:
    driver.drag_library_card_to_clip(
        "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
    )
    driver.wait_for(
        lambda: bool(_cues(timeline, "transition")),
        description="placed transition overlay (media admission)",
        timeout_ms=60_000,
    )
    for _ in range(20):
        application.processEvents()
    cues = _cues(timeline, "transition")
    assert cues, "the transition overlay is missing (media admission)"
    return cues


def _qml_cue(timeline: object, cue_key: str) -> dict:
    payload = timeline.root._quick_view.rootObject().property("captionCues")
    return next(item for item in payload if item["cueKey"] == cue_key)


def _window_geometry(
    timeline: object, cue: object,
) -> tuple[float, float, float, float]:
    """Read one cue's accepted window geometry through the adapter mapping.

    This is the exact mapping the hit test resolves against, so a click point
    derived from it is a real projection value instead of a screen guess.
    """

    envelope = timeline.root._input_envelope()
    assert envelope is not None
    left, top, width, height = timeline.root._caption_cue_window_geometry(
        cue, envelope,
    )
    return float(left), float(top), float(width), float(height)


def _overlay_identity(timeline: object, cue: object) -> str:
    """Resolve the Timeline object identity behind one overlay rectangle."""

    target = timeline.root._caption_cue_target(cue.visual_key)
    assert target is not None
    return str(target.cue_id)


def _scale(timeline: object) -> float:
    return float(timeline.viewport_scale())


def test_placed_seam_block_geometry_and_value_follow_the_exact_duration(
    qt_application, tmp_path: Path,
) -> None:
    """The block is centred on the cut and as wide as the duration really is."""

    window, driver, timeline = _open(qt_application, tmp_path)
    try:
        cues = _place_transition(qt_application, driver, timeline)
        cue = cues[0]
        scale = _scale(timeline)
        drawn_width = float(cue.geometry.width) * scale
        drawn_left = float(cue.geometry.x) * scale
        assert cue.duration.to_fraction() == 1.0
        # One second at the accepted density, never a decorative minimum.
        assert drawn_width == pytest.approx(100.0 * scale, abs=0.5)
        # The block straddles the cut. Core puts the odd extra frame after the
        # cut for a centred dissolve, so the centre sits half a frame later
        # rather than on a decorative symmetric position.
        cut_x = float(Time.frames(CLIP_FRAMES, RATE).to_fraction()) * 100 * scale
        assert drawn_left < cut_x < drawn_left + drawn_width
        pre = 25 // 2
        extra = (25 - 2 * pre) * float(RATE.frame_duration.to_fraction()) / 2
        assert drawn_left + drawn_width / 2 == pytest.approx(
            cut_x + extra * 100 * scale, abs=1.0,
        )
        payload = _qml_cue(timeline, cue.visual_key)
        assert payload["durationLabel"] == _format_decimal_seconds_label(
            Time.frames(25, RATE)
        )
        assert payload["durationLabel"] == "1s"
    finally:
        _dispose_window(window, qt_application)


def test_one_frame_seam_is_reachable_only_inside_the_widened_hit_lane(
    qt_application, tmp_path: Path,
) -> None:
    """A sub-pixel seam is reachable inside its hit lane and never wider.

    The block keeps the width its duration really maps to, so at the reference
    editing density one frame is far below one logical pixel. This case proves
    **reachability only**: a press outside the drawn rectangle but inside the
    centred minimum lane selects the seam, and a press outside that lane does
    not. It deliberately presses outside the block, so it says nothing about
    which operation the visible border resolves to; that is proved from the
    painted rectangle and grips on a one-second block by
    ``test_transition_block_manipulation_semantic.py``.
    """

    from math import floor

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QSpinBox

    from movix.ui.qt._timeline_quick_adapter import (
        _MIN_TIMED_RECT_HIT_WIDTH,
        _TIMED_RECT_GRIP_REACH,
    )

    window, driver, timeline = _open(
        qt_application, tmp_path, zoom=False,
    )
    try:
        _place_transition(qt_application, driver, timeline)
        page = driver._tabs.currentWidget()
        duration = page.findChild(QSpinBox, "transitionInspectionDuration")
        assert duration is not None
        driver.set_transition_duration(1)
        driver.click_transition_apply()
        driver.wait_for(
            lambda: any(
                cue.duration.to_fraction()
                == Time.frames(1, RATE).to_fraction()
                for cue in _cues(timeline, "transition")
            ),
            description="one-frame seam to commit",
            timeout_ms=60_000,
        )
        driver.process_events()
        session = _session(window)
        cue = _cues(timeline, "transition")[0]
        baseline = session.observe()

        # Real projection geometry: the same mapping the adapter hit-tests.
        left, top, drawn_width, height = _window_geometry(timeline, cue)
        assert drawn_width < _MIN_TIMED_RECT_HIT_WIDTH, drawn_width
        # The leaf paints from the same left edge and never wider than one
        # logical pixel, so the press below is outside both rectangles.
        painted = timeline.caption_cue_rendered_geometry(cue.visual_key)
        assert painted["width"] == pytest.approx(
            max(1.0, drawn_width), abs=0.01,
        )
        assert painted["width"] < _MIN_TIMED_RECT_HIT_WIDTH
        grow = max(
            float(_TIMED_RECT_GRIP_REACH),
            (_MIN_TIMED_RECT_HIT_WIDTH - drawn_width) / 2,
        )
        # At least two whole logical pixels of lane exist on each side, so the
        # outside press below cannot be dismissed as rounding.
        assert grow >= 2.0
        lane_left = left - grow
        lane_right = left + drawn_width + grow

        outside_x = floor(left) - 1
        assert outside_x < left  # strictly outside the drawn rectangle
        assert lane_left <= outside_x <= lane_right
        point = QPoint(round(outside_x), round(top + height / 2))
        QTest.mouseClick(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            point,
        )
        driver.process_events()

        runtime = window._current_runtime()
        # The press resolved the seam itself, not the host Clip body.
        assert runtime.selected_overlay_id == _overlay_identity(
            timeline, cue,
        )
        assert _qml_cue(timeline, cue.visual_key)["selected"] is True
        assert runtime.program_settings_panel.inspector.current_page() == (
            "transitions"
        )
        assert runtime.transition_inspection_panel.duration.value() == 1

        # Selection is not an edit: geometry, persisted duration, history,
        # dirty and revision are all still the accepted baseline.
        after = session.observe()
        assert after.state == baseline.state
        assert after.editing == baseline.editing
        still = _cues(timeline, "transition")[0]
        assert still.duration.to_fraction() == Time.frames(1, RATE).to_fraction()
        assert _window_geometry(timeline, still) == pytest.approx(
            (left, top, drawn_width, height),
        )

        # The lane is bounded: a press outside it leaves the seam unselected
        # instead of extending the target indefinitely.
        beyond_x = floor(lane_left) - 3
        assert beyond_x < lane_left
        QTest.mouseClick(
            timeline.quick_view,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(beyond_x, point.y()),
        )
        driver.process_events()
        # A non-overlay press clears the overlay selection (the shell publishes
        # the empty identity for a plain Clip hit).
        assert not window._current_runtime().selected_overlay_id
        assert _qml_cue(timeline, cue.visual_key)["selected"] is False
        assert session.observe().state == baseline.state
    finally:
        _dispose_window(window, qt_application)


def test_duration_slider_and_exact_frames_describe_the_same_seam(
    qt_application, tmp_path: Path,
) -> None:
    """Coarse entry, exact frames, legal range and coverage stay one value."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLabel, QSlider, QSpinBox

    window, driver, timeline = _open(qt_application, tmp_path)
    try:
        _place_transition(qt_application, driver, timeline)
        page = driver._tabs.currentWidget()
        cue = _cues(timeline, "transition")[0]
        timeline.click_caption_cue(cue.visual_key)
        driver.process_events()
        slider = page.findChild(QSlider, "transitionInspectionDurationSlider")
        duration = page.findChild(QSpinBox, "transitionInspectionDuration")
        seconds = page.findChild(QLabel, "transitionInspectionDurationSeconds")
        assert slider is not None and duration is not None
        assert seconds is not None
        assert slider.isEnabled()
        assert slider.value() == duration.value() == 25
        assert seconds.text() == "1s"

        # Drag the coarse entry with real pointer input and read the exact
        # frame editor back, so the two entries can never disagree.
        target = 50
        assert slider.maximum() >= target
        groove = slider.width() - 24
        span = slider.maximum() - slider.minimum()
        x = round(12 + groove * (target - slider.minimum()) / span)
        QTest.mouseClick(
            slider, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            slider.rect().center().__class__(x, slider.height() // 2),
        )
        driver.process_events()
        assert duration.value() == slider.value()
        assert seconds.text() == _format_decimal_seconds_label(
            Time.frames(duration.value(), RATE)
        )
        committed = duration.value()
        assert committed != 25

        driver.click_transition_apply()
        driver.wait_for(
            lambda: any(
                item.duration.to_fraction()
                == Time.frames(committed, RATE).to_fraction()
                for item in _cues(timeline, "transition")
            ),
            description="slider duration to commit",
            timeout_ms=60_000,
        )
        placed = _cues(timeline, "transition")[0]
        scale = _scale(timeline)
        assert float(placed.geometry.width) * scale == pytest.approx(
            float(Time.frames(committed, RATE).to_fraction()) * 100 * scale,
            abs=0.5,
        )
        assert _qml_cue(timeline, placed.visual_key)["durationLabel"] == (
            _format_decimal_seconds_label(Time.frames(committed, RATE))
        )
        assert seconds.text() == _format_decimal_seconds_label(
            Time.frames(committed, RATE)
        )

        # One coarse entry, one transaction: Undo returns the seam block and the
        # Inspector's own value to the committed duration before it.
        timeline.click_undo()
        driver.wait_for(
            lambda: any(
                item.duration.to_fraction()
                == Time.frames(25, RATE).to_fraction()
                for item in _cues(timeline, "transition")
            ),
            description="duration edit to undo as one transaction",
            timeout_ms=30_000,
        )
        restored = _cues(timeline, "transition")[0]
        assert float(restored.geometry.width) * _scale(timeline) == (
            pytest.approx(100.0 * _scale(timeline), abs=0.5)
        )
        assert duration.value() == 25
        assert seconds.text() == "1s"
    finally:
        _dispose_window(window, qt_application)


def test_library_cards_are_sixteen_by_nine_frames_with_drop_feedback(
    qt_application, tmp_path: Path,
) -> None:
    """Card proportion and in-flight drop feedback come from real controls."""

    from PySide6.QtCore import Qt

    _DRAG_CURSORS = (
        Qt.CursorShape.DragCopyCursor, Qt.CursorShape.ForbiddenCursor,
    )

    def _DRAG_HINTS(library: object) -> tuple[str, str]:
        return (
            library.tr("Release on a clip to apply the effect."),
            library.tr("This target cannot take this item."),
        )

    window, driver, timeline = _open(qt_application, tmp_path)
    try:
        driver.open_library_section("effects")
        library = window._current_runtime().workspace_layout.library
        icon = library.grid.iconSize()
        assert icon.width() > icon.height()
        assert icon.width() / icon.height() == pytest.approx(16 / 9, abs=0.02)
        cell = library.grid.gridSize()
        assert cell.height() >= icon.height() + 24  # name row inside the cell
        seen: list[str] = []

        def _cursor() -> object:
            return library.grid.viewport().cursor().shape()

        def _observe() -> None:
            seen.append(library.hint.text())
            assert _cursor() in (
                Qt.CursorShape.DragCopyCursor,
                Qt.CursorShape.ForbiddenCursor,
            )

        driver.drag_library_card_to_clip(
            "effects", "blur", timeline, "clip-1",
            before_release=_observe,
        )
        driver.process_events()
        assert seen == [library.tr("Release on a clip to apply the effect.")]
        # A finished gesture never leaves the in-flight promise behind: the
        # resting browse hint (or the Workspace's own next step) comes back.
        assert library.hint.text() not in _DRAG_HINTS(library)
        assert _cursor() not in _DRAG_CURSORS

        # The same gesture over a locked Track reports the refusal instead of
        # pretending the drop would land, and a cancel is still zero-edit.
        refused: list[str] = []

        def _observe_refused() -> None:
            refused.append(library.hint.text())

        timeline.toggle_track_lock(0)
        try:
            driver.drag_library_card_to_clip(
                "effects", "sharpen", timeline, "clip-1",
                before_release=_observe_refused, cancel=True,
            )
        finally:
            timeline.toggle_track_lock(0)
        driver.process_events()
        assert refused == [library.tr("This target cannot take this item.")]
        assert library.hint.text() not in _DRAG_HINTS(library)
        assert _cursor() not in _DRAG_CURSORS
    finally:
        _dispose_window(window, qt_application)
