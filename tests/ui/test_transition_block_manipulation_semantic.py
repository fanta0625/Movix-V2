"""Real Workspace proof for the unified transition block.

Every case uses the **default** editing density (no test-side zoom), a real
video+audio composite Clip pair, real library drags and real ``QTest`` pointer
input. The assertions read the accepted Core Project, the unified history and
the accepted render envelope, so a block is only "there" when the production
pipeline produced it.

Covered: all three supported kinds produce one visible, independently
selectable block; body drag moves a two-Clip seam; edge drag changes a duration;
a one-sided Fade body is selection-only while its free edge trims; live draft on
drag, one commit on release, Escape cancels, Undo restores one step; a refused
drop names its reason.
"""

from __future__ import annotations

from fractions import Fraction
from math import ceil, floor
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from movix.core import (  # noqa: E402
    BlurEffectParams,
    ClipEffect,
    ClipEffectKind,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    transition_program_range,
)
from movix.core._project_codec import project_to_bytes  # noqa: E402
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    import_probed_asset,
    probe_local_media,
)
from movix.ui.qt._timeline_quick_adapter import (  # noqa: E402
    _MIN_TIMED_RECT_HIT_WIDTH,
    _TIMED_RECT_GRIP_REACH,
)
from tests.core.support import (  # noqa: E402
    make_empty_project,
    project_document_context,
)
from tests.ui.support import WorkspaceDriver  # noqa: E402
from tests.ui.support.composite import av_clip  # noqa: E402
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

RATE = FrameRate(25)
CLIP_FRAMES = 100
MEDIA = (
    Path(__file__).resolve().parents[1] / "fixtures/media/av_sync_preview.mp4"
)


def _write(path: Path, project: object) -> Path:
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def _composite_cut_project(
    *,
    clip0_effects: tuple[ClipEffect, ...] = (),
) -> object:
    """Two touching Clips that each own a Video *and* an Audio Element."""

    project = make_empty_project(
        name="Transition block", project_id="transition-block", edit_rate=RATE,
    )
    probe = probe_local_media(
        MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    video = next(
        stream for stream in probe.streams if stream.kind is StreamKind.VIDEO
    )
    audio = next(
        stream for stream in probe.streams if stream.kind is StreamKind.AUDIO
    )
    video_stream = f"video-stream-{video.container_stream_index}"
    audio_stream = f"audio-stream-{audio.container_stream_index}"
    asset = import_probed_asset(
        project, probe, asset_id="camera", name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, MEDIA.as_posix(),
        ),
        confirmed_stream_ids=(video_stream, audio_stream),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    for index, source_start in enumerate((0, CLIP_FRAMES)):
        editor.insert_clip("track", av_clip(
            f"clip-{index}", asset.id, video_stream, audio_stream,
            duration=Time.frames(CLIP_FRAMES, RATE),
            timeline_start=Time.frames(index * CLIP_FRAMES, RATE),
            source_start=Time.frames(source_start, RATE),
            effects=clip0_effects if index == 0 else (),
        ))
    return project


def _open(
    qt_application,
    tmp_path: Path,
    name: str = "block.movix",
    *,
    project: object | None = None,
):
    from movix.ui.qt import WorkspaceWindow

    path = _write(
        tmp_path / name,
        _composite_cut_project() if project is None else project,
    )
    window = WorkspaceWindow()
    assert window.open_project(path)
    window.resize(1600, 900)
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    timeline = driver.timeline()
    # No zoom: the default editing density is part of what is under test.
    driver.wait_for(
        lambda: timeline.root._input_envelope() is not None,
        description="first accepted Timeline envelope",
        timeout_ms=30_000,
    )
    for _ in range(60):
        qt_application.processEvents()
    return window, driver, timeline


def _session(window: object) -> object:
    tab = next(tab for tab in window.workspace.observe().tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )


def _project(window: object) -> object:
    project = _session(window).observe().project
    assert project is not None
    return project


def _cues(timeline: object, kind: str = "transition") -> list:
    envelope = timeline.root._input_envelope()
    if envelope is None:
        return []
    return [
        cue for cue in envelope.snapshot.caption_cues if cue.kind == kind
    ]


def _cue_for(timeline: object, label: str):
    return next(cue for cue in _cues(timeline) if cue.label == label)


def _window_geometry(timeline: object, cue: object) -> tuple[float, ...]:
    envelope = timeline.root._input_envelope()
    assert envelope is not None
    left, top, width, height = timeline.root._caption_cue_window_geometry(
        cue, envelope,
    )
    return float(left), float(top), float(width), float(height)


def _lane(width: float) -> tuple[float, float]:
    """Return the pointer lane of one drawn rectangle.

    It is the drawn rectangle plus the visible grip reach, widened to the shared
    minimum lane when the block is narrower than that lane.
    """

    grow = float(_TIMED_RECT_GRIP_REACH)
    if width < float(_MIN_TIMED_RECT_HIT_WIDTH):
        grow = max(
            grow, (float(_MIN_TIMED_RECT_HIT_WIDTH) - width) / 2,
        )
    return -grow, width + grow


def _painted_rect(timeline: object, cue: object) -> dict[str, object]:
    """The rectangle the real QML leaf paints, in window coordinates."""

    rendered = timeline.caption_cue_rendered_window_rect(cue.visual_key)
    assert rendered["visible"] is True, rendered
    return rendered


def _visible_point(timeline: object, cue: object, *, region: str) -> QPoint:
    """A pointer target taken from the painted rectangle itself.

    ``start``/``end`` are the visible trim borders (the 4 px grips the leaf
    paints are centred on them) and ``body`` is the visible centre. No test
    point is taken from the widened hit lane.
    """

    rendered = _painted_rect(timeline, cue)
    left = float(rendered["x"])
    top = float(rendered["y"])
    width = float(rendered["width"])
    height = float(rendered["height"])
    if region == "start":
        x = ceil(left)
    elif region == "end":
        x = floor(left + width)
    elif region == "body":
        x = round(left + width / 2)
    else:
        raise ValueError(f"unknown region {region!r}")
    return QPoint(int(x), round(top + height / 2))


def _grip_point(timeline: object, cue: object, *, edge: str) -> QPoint:
    """The centre of the grip the leaf paints on one visible border."""

    rendered = timeline.caption_cue_grip_rendered_window_rect(
        cue.visual_key, edge=edge,
    )
    assert rendered["visible"] is True, rendered
    return QPoint(
        round(float(rendered["x"]) + float(rendered["width"]) / 2),
        round(float(rendered["y"]) + float(rendered["height"]) / 2),
    )


def _grips_visible(timeline: object, cue: object) -> bool:
    return all(
        timeline.caption_cue_grip_rendered_window_rect(
            cue.visual_key, edge=edge,
        )["visible"]
        for edge in ("start", "end")
    )


def _drag(
    application,
    timeline: object,
    point: QPoint,
    dx: int,
    *,
    steps: int = 4,
) -> tuple[dict[str, object], ...]:
    """One held drag with real pointer input; returns the live drafts seen."""

    from PySide6.QtWidgets import QApplication

    assert abs(dx) >= QApplication.startDragDistance() + 2
    drafts: list[dict[str, object]] = []
    QTest.mousePress(
        timeline.quick_view, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier, point,
    )
    timeline.process_events()
    for index in range(1, steps + 1):
        QTest.mouseMove(
            timeline.quick_view,
            QPoint(point.x() + round(dx * index / steps), point.y()),
        )
        timeline.process_events()
        draft = timeline.caption_cue_drag_visual()
        if draft:
            drafts.append(dict(draft))
    QTest.mouseRelease(
        timeline.quick_view, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier, QPoint(point.x() + dx, point.y()),
    )
    for _ in range(60):
        application.processEvents()
    assert timeline.active_caption_cue_drag() is False
    return tuple(drafts)


def _drop(
    application, driver: WorkspaceDriver, timeline: object, tool: str,
    clip_id: str, *, edge: str | None = None,
) -> None:
    """Place one transition through the real feature library."""

    before = len(_cues(timeline))
    driver.drag_library_card_to_clip(
        "transitions", tool, timeline, clip_id, edge=edge,
    )
    driver.wait_for(
        lambda: len(_cues(timeline)) == before + 1,
        description=f"{tool} block to appear (media admission)",
        timeout_ms=60_000,
    )
    for _ in range(40):
        application.processEvents()


def _wait_transition(driver, window, kind: str, predicate, description: str):
    driver.wait_for(
        lambda: predicate(_transition(_project(window), kind)),
        description=description,
        timeout_ms=60_000,
    )
    return _transition(_project(window), kind)


def _transition(project: object, kind: str):
    return next(
        item for item in project.timeline.transitions
        if item.kind.value == kind
    )


def _history_cursor(window: object) -> int:
    """Return the unified history cursor: one committed gesture advances it."""

    return int(_session(window).observe().editing.history.cursor)


def _clip_ranges(project: object) -> tuple:
    return tuple(
        (clip.id, clip.timeline_range) for clip in project.timeline.clips
    )


@pytest.mark.parametrize(
    ("tool", "clip_id", "edge", "left_clip", "right_clip"),
    (
        ("cross_dissolve", "clip-0", "end", "clip-0", "clip-1"),
        ("fade_from_color", "clip-1", "start", "clip-1", None),
        ("fade_to_color", "clip-0", "end", "clip-0", None),
    ),
)
def test_every_supported_transition_draws_a_selectable_block(
    qt_application, tmp_path: Path, tool: str, clip_id: str,
    edge: str, left_clip: str, right_clip: str | None,
) -> None:
    """Each kind paints one block and binds the exact Clip/edge it claims."""

    from movix.ui.qt._timeline_quick_adapter import _card_overlay_band

    window, driver, timeline = _open(
        qt_application, tmp_path, f"{tool}.movix",
    )
    try:
        _drop(qt_application, driver, timeline, tool, clip_id, edge=edge)
        project = _project(window)
        transition = _transition(project, tool)
        cues = _cues(timeline)
        assert len(cues) == 1
        cue = cues[0]
        # The block is not just present: it owns the declared Track, the exact
        # left/right Clip binding of its kind and the real Program range of that
        # binding, and the drawn rectangle starts where that range starts.
        program = transition_program_range(project, transition)
        anchor = project.timeline.get_clip(left_clip)
        assert transition.track_id == "track"
        assert transition.left_clip_id == left_clip
        assert transition.right_clip_id == right_clip
        assert cue.start == program.start
        assert cue.duration == program.duration
        if tool == "fade_from_color":
            # Fade In is anchored to its own Clip start.
            assert program.start == anchor.timeline_range.start
            assert program.end == (
                anchor.timeline_range.start + Time.frames(25, RATE)
            )
        elif tool == "fade_to_color":
            # Fade Out is anchored to its own Clip end, never the neighbour's.
            assert program.end == anchor.timeline_range.end
            assert program.start == (
                anchor.timeline_range.end - Time.frames(25, RATE)
            )
        else:
            cut = project.timeline.get_clip("clip-0").timeline_range.end
            assert program.start < cut < program.end
            assert program.duration == Time.frames(25, RATE)
        left, top, width, height = _window_geometry(timeline, cue)
        painted = _painted_rect(timeline, cue)
        # Drawn width is the exact duration at the accepted density - never a
        # decorative minimum.
        scale = float(timeline.viewport_scale())
        assert width == pytest.approx(
            float(transition.duration_frames) * 100 * scale
            / (RATE.numerator / RATE.denominator), abs=0.6,
        )
        # The real leaf rectangle is the same rectangle the adapter maps, and a
        # one-second block at the default density is narrower than the widened
        # hit lane: exactly the case where the lane must not own the borders.
        assert painted["x"] == pytest.approx(left, abs=0.6)
        assert painted["y"] == pytest.approx(top, abs=0.6)
        assert painted["width"] == pytest.approx(max(1.0, width), abs=0.6)
        assert painted["height"] == pytest.approx(max(1.0, height), abs=0.6)
        assert painted["width"] < float(_MIN_TIMED_RECT_HIT_WIDTH)
        # The block covers the Clip's video picture band, not the name band and
        # not the composite Clip's audio band.
        card = next(
            item for item in
            timeline.root._input_envelope().snapshot.cards
            if item.role == "video"
        )
        band_top, band_bottom = _card_overlay_band(
            float(card.geometry.y), card.geometry.height,
            has_video=True, has_audio=card.has_audio,
        )
        drawn_top = float(
            timeline.root._input_envelope().snapshot.tracks[0].geometry.y
        )
        assert height == pytest.approx(float(band_bottom - band_top), abs=0.6)
        assert top >= drawn_top + 19.0
        # Its own span is the real Program range of that transition.
        assert float(cue.duration.to_fraction()) == pytest.approx(
            float(transition.duration_frames)
            / (RATE.numerator / RATE.denominator), abs=1e-9,
        )

        baseline = _session(window).observe()
        QTest.mouseClick(
            timeline.quick_view, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            _visible_point(timeline, cue, region="body"),
        )
        driver.wait_for(
            lambda: _grips_visible(timeline, cue),
            description="the selected block to paint both trim grips",
        )
        runtime = window._current_runtime()
        assert runtime.selected_overlay_id == transition.id
        payload = timeline.root._quick_view.rootObject().property("captionCues")
        assert [item["selected"] for item in payload] == [True]
        assert runtime.program_settings_panel.inspector.current_page() == (
            "transitions"
        )
        # The grips the leaf paints are centred on the visible borders, so the
        # handle the user sees is the trim target the adapter resolves.
        for grip_edge, border in (
            ("start", painted["x"]),
            ("end", float(painted["x"]) + float(painted["width"])),
        ):
            grip = timeline.caption_cue_grip_rendered_window_rect(
                cue.visual_key, edge=grip_edge,
            )
            assert grip["visible"] is True
            assert (
                float(grip["x"]) + float(grip["width"]) / 2
            ) == pytest.approx(border, abs=0.6)
        after = _session(window).observe()
        assert after.state == baseline.state
        assert after.editing == baseline.editing
    finally:
        _dispose_window(window, qt_application)


def test_body_drag_moves_the_seam_and_edge_drag_changes_duration(
    qt_application, tmp_path: Path,
) -> None:
    """A two-Clip seam moves by offset and resizes from both ends."""

    window, driver, timeline = _open(qt_application, tmp_path, "move.movix")
    try:
        _drop(
            qt_application, driver, timeline, "cross_dissolve", "clip-0",
            edge="end",
        )
        project = _project(window)
        clips_before = _clip_ranges(project)
        cue = _cue_for(timeline, "cross_dissolve")
        body = _visible_point(timeline, cue, region="body")
        # A drag must exceed the platform drag threshold, so the pointer delta
        # is expressed in real window pixels for a known frame count.
        dx = round(float(
            timeline.window_pixels_for_seconds(Time.frames(45, RATE))
        ))
        assert abs(dx) > 10
        grow_dx = max(dx, QApplication.startDragDistance() + 2)
        painted_before = _painted_rect(timeline, cue)
        assert painted_before["width"] < float(_MIN_TIMED_RECT_HIT_WIDTH)
        assert _history_cursor(window) == 1  # the drop itself

        # A selection is not an edit; it is what makes the two grips visible.
        QTest.mouseClick(
            timeline.quick_view, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, body,
        )
        driver.wait_for(
            lambda: _grips_visible(timeline, cue),
            description="the selected block to paint both trim grips",
        )
        assert window._current_runtime().selected_overlay_id == (
            _transition(_project(window), "cross_dissolve").id
        )
        assert _history_cursor(window) == 1

        # 1. The visible start grip trims the start earlier: the block grows, the
        # end does not move and the host Clips never move.
        start_grip = _grip_point(timeline, cue, edge="start")
        start_drafts = _drag(qt_application, timeline, start_grip, -grow_dx)
        assert start_drafts
        assert {draft["mode"] for draft in start_drafts} == {"trim_start"}
        assert {draft["visualKey"] for draft in start_drafts} == {
            cue.visual_key
        }
        grown = _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.duration_frames > 25,
            "the start grip to commit a longer duration",
        )
        # A visible-border trim changes the duration only: the cut, the two
        # Clips and their ranges stay where they were.
        assert grown.duration_frames > 25
        assert (grown.left_clip_id, grown.right_clip_id) == ("clip-0", "clip-1")
        assert _history_cursor(window) == 2  # one transaction, not one per move
        assert _clip_ranges(_project(window)) == clips_before
        timeline.click_undo()
        _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.duration_frames == 25,
            "Undo to restore the dropped duration",
        )
        assert _history_cursor(window) == 1

        # 2. The visible centre is the body: the seam moves, the duration and the
        # host Clips never change.
        cue = _cue_for(timeline, "cross_dissolve")
        body = _visible_point(timeline, cue, region="body")
        body_drafts = _drag(qt_application, timeline, body, dx)
        assert body_drafts
        assert {draft["mode"] for draft in body_drafts} == {"move"}
        assert {
            round(float(draft["width"]), 3) for draft in body_drafts
        } == {round(float(cue.geometry.width), 3)}
        moved = _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.offset_frames > 0,
            "the body drag to commit a new seam offset",
        )
        assert moved.duration_frames == 25
        assert _history_cursor(window) == 2
        assert _clip_ranges(_project(window)) == clips_before

        # 3. The visible end grip resizes the block. The pointer is the 4 px grip
        # the leaf paints on the border, which is inside the widened lane but
        # must still be a trim, never a body move. The legal target comes from
        # the same estimator the transition inspector uses, so the gesture asks
        # for a duration that really exists.
        from movix.app._transition_inspection import _inspect_transition
        from movix.core import TransitionAlignment, TransitionKind

        estimate = _inspect_transition(
            _project(window), ("clip-0", "clip-1"), 25,
            TransitionAlignment.CENTER, TransitionKind.CROSS_DISSOLVE,
        )
        maximum = estimate.maximum_frames
        assert maximum is not None and maximum > 25, estimate.reason
        cue = _cue_for(timeline, "cross_dissolve")
        end_grip = _grip_point(timeline, cue, edge="end")
        edge_drafts = _drag(qt_application, timeline, end_grip, grow_dx)
        assert edge_drafts
        assert {draft["mode"] for draft in edge_drafts} == {"trim_end"}
        widths = [float(draft["width"]) for draft in edge_drafts]
        assert widths == sorted(widths)
        assert widths[-1] > float(cue.geometry.width)
        resized = _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.duration_frames > moved.duration_frames,
            "the end grip to commit a longer duration",
        )
        assert resized.duration_frames <= maximum
        assert _history_cursor(window) == 3
        assert _clip_ranges(_project(window)) == clips_before

        # The same visible grip trims back down while the block keeps containing
        # the cut.
        cue = _cue_for(timeline, "cross_dissolve")
        end_grip = _grip_point(timeline, cue, edge="end")
        shrink_drafts = _drag(qt_application, timeline, end_grip, -grow_dx)
        assert shrink_drafts
        assert {draft["mode"] for draft in shrink_drafts} == {"trim_end"}
        shrunk = _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.duration_frames < resized.duration_frames,
            "the end grip drag back to commit a shorter duration",
        )
        assert shrunk.duration_frames >= 25
        assert _history_cursor(window) == 4
        assert _clip_ranges(_project(window)) == clips_before

        # One held gesture is one history step, so Undo walks back one at a time.
        timeline.click_undo()
        _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.duration_frames == resized.duration_frames,
            "the first Undo to restore the longer duration",
        )
        assert _history_cursor(window) == 3
        timeline.click_undo()
        _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.duration_frames == moved.duration_frames,
            "the second Undo to restore the moved duration",
        )
        assert _history_cursor(window) == 2
        timeline.click_undo()
        _wait_transition(
            driver, window, "cross_dissolve",
            lambda item: item.duration_frames == 25,
            "the third Undo to restore the dropped duration",
        )
        assert _history_cursor(window) == 1
        restored = _transition(_project(window), "cross_dissolve")
        assert restored.duration_frames == 25
        assert restored.offset_frames == 0
        assert _clip_ranges(_project(window)) == clips_before
    finally:
        _dispose_window(window, qt_application)


def test_escape_cancels_a_body_drag_without_a_transaction(
    qt_application, tmp_path: Path,
) -> None:
    """The live draft never commits when the gesture is cancelled."""

    window, driver, timeline = _open(qt_application, tmp_path, "escape.movix")
    try:
        _drop(
            qt_application, driver, timeline, "cross_dissolve", "clip-0",
            edge="end",
        )
        baseline = _session(window).observe()
        cue = _cue_for(timeline, "cross_dissolve")
        body = _visible_point(timeline, cue, region="body")
        dx = round(float(
            timeline.window_pixels_for_seconds(Time.frames(45, RATE))
        ))
        QTest.mousePress(
            timeline.quick_view, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, body,
        )
        timeline.process_events()
        drafts = []
        for index in range(1, 5):
            QTest.mouseMove(
                timeline.quick_view,
                QPoint(body.x() - round(dx * index / 4), body.y()),
            )
            timeline.process_events()
            draft = timeline.caption_cue_drag_visual()
            if draft:
                drafts.append(dict(draft))
        assert drafts
        assert {draft["mode"] for draft in drafts} == {"move"}
        assert timeline.active_caption_cue_drag() is True
        QTest.keyClick(timeline.quick_view, Qt.Key.Key_Escape)
        timeline.process_events()
        QTest.mouseRelease(
            timeline.quick_view, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(body.x() - dx, body.y()),
        )
        for _ in range(40):
            qt_application.processEvents()
        after = _session(window).observe()
        assert after.state == baseline.state
        assert after.editing == baseline.editing
        assert _transition(
            _project(window), "cross_dissolve"
        ).offset_frames == 0
    finally:
        _dispose_window(window, qt_application)


def test_fade_body_is_selection_only_and_its_free_edge_trims(
    qt_application, tmp_path: Path,
) -> None:
    """A one-sided Fade never fakes a free move but still resizes."""

    window, driver, timeline = _open(qt_application, tmp_path, "fade.movix")
    try:
        _drop(
            qt_application, driver, timeline, "fade_from_color", "clip-1",
            edge="start",
        )
        baseline = _session(window).observe()
        cue = _cue_for(timeline, "fade_from_color")
        body = _visible_point(timeline, cue, region="body")
        dx = max(
            round(float(timeline.window_pixels_for_seconds(
                Time.frames(40, RATE)
            ))),
            QApplication.startDragDistance() + 2,
        )
        body_drafts = _drag(qt_application, timeline, body, dx)
        # The visible centre is the body, and a Fade body never arms a gesture:
        # no draft is ever published and the Fade stays anchored.
        assert body_drafts == ()
        after = _session(window).observe()
        assert after.state == baseline.state
        assert after.editing == baseline.editing
        fade = _transition(_project(window), "fade_from_color")
        assert fade.offset_frames == 0
        assert fade.duration_frames == 25
        runtime = window._current_runtime()
        assert runtime.selected_overlay_id == fade.id
        driver.wait_for(
            lambda: _grips_visible(timeline, cue),
            description="the selected Fade to paint both trim grips",
        )

        # The anchored edge is the visible grip on the Clip start. Dragging it
        # still only selects: the Fade may not move or grow into the Clip.
        anchored = _grip_point(timeline, cue, edge="start")
        anchored_drafts = _drag(qt_application, timeline, anchored, dx)
        assert anchored_drafts
        assert {draft["mode"] for draft in anchored_drafts} == {"trim_start"}
        assert {
            round(float(draft["width"]), 3) for draft in anchored_drafts
        } == {round(float(cue.geometry.width), 3)}
        pinned = _session(window).observe()
        assert pinned.state == baseline.state
        assert pinned.editing == baseline.editing
        fade = _transition(_project(window), "fade_from_color")
        assert fade.offset_frames == 0
        assert fade.duration_frames == 25

        # Its free edge (the inner one, away from the anchored Clip start) is
        # the other visible grip and really resizes the fade.
        cue = _cue_for(timeline, "fade_from_color")
        free_edge = _grip_point(timeline, cue, edge="end")
        free_drafts = _drag(qt_application, timeline, free_edge, dx)
        assert free_drafts
        assert {draft["mode"] for draft in free_drafts} == {"trim_end"}
        widths = [float(draft["width"]) for draft in free_drafts]
        assert widths == sorted(widths)
        resized = _wait_transition(
            driver, window, "fade_from_color",
            lambda item: item.duration_frames > 25,
            "the Fade's free edge to commit a longer duration",
        )
        assert resized.offset_frames == 0
        assert _session(window).observe().editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        timeline.click_undo()
        _wait_transition(
            driver, window, "fade_from_color",
            lambda item: item.duration_frames == 25,
            "Undo to restore the Fade duration",
        )
    finally:
        _dispose_window(window, qt_application)


def test_narrow_effect_bar_visible_borders_trim_and_centre_moves(
    qt_application, tmp_path: Path,
) -> None:
    """The shared lane also serves a Clip effect bar without swallowing it."""

    effect = ClipEffect(
        "effect-narrow",
        ClipEffectKind.BLUR,
        BlurEffectParams(Fraction(24)),
        active_range=TimeRange.from_start_end(
            Time.frames(50, RATE), Time.frames(53, RATE),
        ),
    )
    window, driver, timeline = _open(
        qt_application,
        tmp_path,
        "effect.movix",
        project=_composite_cut_project(clip0_effects=(effect,)),
    )
    try:
        # One editing density makes one frame four logical pixels, so a
        # three-frame bar paints twelve and stays narrower than the lane.
        timeline.use_horizontal_scale_1x()
        key = timeline.effect_overlay_visual_key("clip-0", effect.id)
        cue = next(
            item for item in _cues(timeline, "clip_effect")
            if item.visual_key == key
        )
        painted = _painted_rect(timeline, cue)
        # One second of effect range at the default density is narrower than the
        # widened hit lane, so this is the affected shape.
        assert painted["width"] < float(_MIN_TIMED_RECT_HIT_WIDTH)
        clips_before = _clip_ranges(_project(window))
        baseline_history = _session(window).observe().editing.history.entry_count

        def _active_range() -> TimeRange:
            project = _project(window)
            entry = next(
                item for item in project.timeline.get_clip("clip-0").effects
                if item.id == effect.id
            )
            assert entry.active_range is not None
            return entry.active_range

        # The painted start border is a trim, not the body.
        start_drafts = _drag(
            qt_application,
            timeline,
            _visible_point(timeline, cue, region="start"),
            round(float(timeline.window_pixels_for_seconds(
                Time.frames(3, RATE)
            ))),
        )
        assert start_drafts
        assert {draft["mode"] for draft in start_drafts} == {"trim_start"}
        driver.wait_for(
            lambda: _active_range().start == Time.frames(52, RATE),
            description="the effect bar start border to trim to one frame",
        )
        assert _active_range().duration == Time.frames(1, RATE)
        assert _session(window).observe().editing.history.entry_count == (
            baseline_history + 1
        )
        assert _clip_ranges(_project(window)) == clips_before

        timeline.click_undo()
        driver.wait_for(
            lambda: _active_range().start == Time.frames(50, RATE),
            description="Undo to restore the effect bar start",
        )

        # The painted centre moves the whole bar without changing its range.
        cue = next(
            item for item in _cues(timeline, "clip_effect")
            if item.visual_key == key
        )
        body_drafts = _drag(
            qt_application,
            timeline,
            _visible_point(timeline, cue, region="body"),
            round(float(timeline.window_pixels_for_seconds(
                Time.frames(3, RATE)
            ))),
        )
        assert body_drafts
        assert {draft["mode"] for draft in body_drafts} == {"move"}
        assert {
            round(float(draft["width"]), 3) for draft in body_drafts
        } == {round(float(cue.geometry.width), 3)}
        driver.wait_for(
            lambda: _active_range().start == Time.frames(53, RATE),
            description="the effect bar body to move by three frames",
        )
        assert _active_range().duration == Time.frames(3, RATE)
        assert _session(window).observe().editing.history.entry_count == (
            baseline_history + 1
        )
        assert _clip_ranges(_project(window)) == clips_before
        timeline.click_undo()
        driver.wait_for(
            lambda: _active_range().start == Time.frames(50, RATE),
            description="Undo to restore the effect bar move",
        )
        assert _clip_ranges(_project(window)) == clips_before
    finally:
        _dispose_window(window, qt_application)


@pytest.mark.parametrize(
    ("tool", "edge", "bound_clip", "attachment"),
    (
        ("fade_to_color", "end", "clip-0", "end"),
        ("fade_from_color", "start", "clip-1", "start"),
    ),
)
def test_shared_cut_fade_binds_its_own_clip_and_the_preview_matches(
    qt_application,
    tmp_path: Path,
    tool: str,
    edge: str,
    bound_clip: str,
    attachment: str,
) -> None:
    """A Fade dropped on a shared cut binds the Clip its own edge belongs to.

    Both Clips match the pointer at ``clip-0.end == clip-1.start``. A Fade Out
    must rank by the distance to candidate *end* (so it stays on the outgoing
    Clip) and a Fade In by the distance to candidate *start* (so it lands on the
    incoming Clip); the drag preview drawn mid-drag is the committed block.
    """

    window, driver, timeline = _open(
        qt_application, tmp_path, f"{tool}-shared.movix",
    )
    try:
        clips_before = _clip_ranges(_project(window))
        candidate: dict[str, object] = {}
        driver.drag_library_card_to_clip(
            "transitions", tool, timeline, "clip-0", edge="end",
            before_release=lambda: candidate.update(
                timeline.transition_drop_candidate_visual()
            ),
        )
        driver.wait_for(
            lambda: len(_cues(timeline)) == 1,
            description=f"{tool} block to appear (media admission)",
            timeout_ms=60_000,
        )
        driver.process_events()

        assert candidate, "no transition drop candidate was drawn"
        assert candidate["accepted"] is True
        assert candidate["edge"] == edge

        project = _project(window)
        transition = _transition(project, tool)
        anchor = project.timeline.get_clip(bound_clip)
        program = transition_program_range(project, transition)
        assert transition.track_id == "track"
        assert transition.left_clip_id == bound_clip
        assert transition.right_clip_id is None
        if attachment == "end":
            assert program.end == anchor.timeline_range.end
            assert program.start == (
                anchor.timeline_range.end - Time.frames(25, RATE)
            )
        else:
            assert program.start == anchor.timeline_range.start
            assert program.end == (
                anchor.timeline_range.start + Time.frames(25, RATE)
            )
        # Only one transition exists, so the neighbour never received a block.
        assert [item.id for item in project.timeline.transitions] == [
            transition.id
        ]

        # The candidate drawn while the pointer was down is the committed block.
        cue = _cues(timeline)[0]
        painted = _painted_rect(timeline, cue)
        assert cue.start == program.start
        assert float(candidate["x"]) == pytest.approx(
            float(painted["x"]), abs=1.0,
        )
        assert float(candidate["width"]) == pytest.approx(
            float(painted["width"]), abs=1.0,
        )
        # One drop, one transaction, and the host Clips never moved.
        assert _history_cursor(window) == 1
        assert _clip_ranges(_project(window)) == clips_before

        timeline.click_undo()
        driver.wait_for(
            lambda: _project(window).timeline.transitions == (),
            description="Undo to remove the dropped Fade",
        )
        assert _history_cursor(window) == 0
        assert _clip_ranges(_project(window)) == clips_before
    finally:
        _dispose_window(window, qt_application)


def test_visible_block_is_not_stolen_by_a_neighbours_hit_lane(
    qt_application, tmp_path: Path,
) -> None:
    """A drawn rectangle always wins over a neighbour's widened lane."""

    window, driver, timeline = _open(qt_application, tmp_path, "overlap.movix")
    try:
        # A centred dissolve and a Fade from the incoming Clip's start share the
        # same cut: the Fade's drawn block reaches further right than the
        # dissolve's drawn block but sits inside the dissolve's widened lane.
        _drop(
            qt_application, driver, timeline, "cross_dissolve", "clip-0",
            edge="end",
        )
        _drop(
            qt_application, driver, timeline, "fade_from_color", "clip-1",
            edge="start",
        )
        dissolve = _cue_for(timeline, "cross_dissolve")
        fade = _cue_for(timeline, "fade_from_color")
        fade_painted = _painted_rect(timeline, fade)
        fade_right_border = _visible_point(timeline, fade, region="end")
        dissolve_left, _top, dissolve_width, _height = _window_geometry(
            timeline, dissolve
        )
        dissolve_start, dissolve_end = _lane(dissolve_width)
        lane_left = dissolve_left + dissolve_start
        lane_right = dissolve_left + dissolve_end
        # The pressed point is inside the Fade's drawn block, outside the
        # dissolve's drawn block, and inside the dissolve's widened lane.
        assert fade_painted["x"] <= fade_right_border.x() <= (
            float(fade_painted["x"]) + float(fade_painted["width"])
        )
        assert not (
            dissolve_left <= fade_right_border.x()
            <= dissolve_left + dissolve_width
        )
        assert lane_left <= fade_right_border.x() <= lane_right
        fade_geometry_before = _transition(
            _project(window), "fade_from_color"
        )
        dissolve_geometry_before = _transition(
            _project(window), "cross_dissolve"
        )
        baseline_history = _session(window).observe().editing.history.entry_count

        dx = round(float(timeline.window_pixels_for_seconds(
            Time.frames(45, RATE)
        )))
        drafts = _drag(qt_application, timeline, fade_right_border, dx)
        assert drafts
        assert {draft["mode"] for draft in drafts} == {"trim_end"}
        assert {draft["visualKey"] for draft in drafts} == {fade.visual_key}
        runtime = window._current_runtime()
        assert runtime.selected_overlay_id == fade_geometry_before.id
        driver.wait_for(
            lambda: _transition(
                _project(window), "fade_from_color"
            ).duration_frames > fade_geometry_before.duration_frames,
            description="the visible Fade block to trim itself",
        )
        assert _transition(
            _project(window), "cross_dissolve"
        ) == dissolve_geometry_before
        assert _session(window).observe().editing.history.entry_count == (
            baseline_history + 1
        )
        timeline.click_undo()
        driver.wait_for(
            lambda: _transition(
                _project(window), "fade_from_color"
            ) == fade_geometry_before,
            description="Undo to restore the Fade duration",
        )
    finally:
        _dispose_window(window, qt_application)


def test_refused_transition_drop_names_its_reason(
    qt_application, tmp_path: Path,
) -> None:
    """A drop that cannot land says why instead of doing nothing."""

    window, driver, timeline = _open(qt_application, tmp_path, "refuse.movix")
    try:
        library = window._current_runtime().workspace_layout.library
        # Track lock is persistent Project state, so each refusal is measured
        # against the history immediately before its own gesture.
        def _before() -> tuple[int, int]:
            observation = _session(window).observe()
            return (
                observation.editing.history.entry_count,
                observation.state.project_revision,
            )

        # 1. Locked Track.
        timeline.toggle_track_lock(0)
        locked_baseline = _before()
        try:
            driver.drag_library_card_to_clip(
                "transitions", "cross_dissolve", timeline, "clip-0",
                edge="end",
            )
        finally:
            timeline.toggle_track_lock(0)
        for _ in range(40):
            qt_application.processEvents()
        assert library.hint.text() == library.tr(
            "The target Track is locked; unlock it to drop here."
        )
        # The unlock toggle is a separate, explicit edit; measure the drag only.
        assert _before()[0] == locked_baseline[0] + 1

        # 2. Aimed edge without a neighbour.
        neighbor_baseline = _before()
        driver.drag_library_card_to_clip(
            "transitions", "cross_dissolve", timeline, "clip-0",
            edge="start",
        )
        for _ in range(40):
            qt_application.processEvents()
        assert library.hint.text() == library.tr(
            "A Cross Dissolve needs two touching video clips; this edge has "
            "no neighbour."
        )
        assert _before() == neighbor_baseline

        # 3. Not over any Clip at all.
        empty_baseline = _before()
        driver.open_library_section("transitions")
        driver.process_events()
        driver.drag_library_card_to_clip(
            "transitions", "cross_dissolve", timeline, None,
            new_track_at=Time.frames(600, RATE),
        )
        for _ in range(40):
            qt_application.processEvents()
        assert library.hint.text() == library.tr(
            "Drop a transition on the cut between two video clips."
        )
        assert _before() == empty_baseline
        assert _project(window).timeline.transitions == ()
    finally:
        _dispose_window(window, qt_application)
