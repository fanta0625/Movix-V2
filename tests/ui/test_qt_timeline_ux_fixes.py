"""Focused tests for the four timeline editing and viewport UX fixes:
1. Main track start trim shrink and restore (single gesture roundtrip & re-drag).
2. Content shortening shrinks navigation tail and clamps overflowing playhead.
3. Default visible timeline span around 120 seconds without jumpy zoom.
4. Continuous playhead line covering the visible editing canvas down to the bottom.
"""

from __future__ import annotations

from fractions import Fraction
import os
from pathlib import Path
import shutil

import pytest

from movix.core import (
    FrameRate,
    MediaPathFlavor,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._project_codec import (
    project_from_bytes,
    project_to_bytes,
)

from tests.ui.support.composite import audio_clip, av_clip, video_clip
from tests.ui.support.semantic import WorkspaceDriver

pytest.importorskip("PySide6")

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_RATE = FrameRate(30, 1)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _seconds(value: int) -> Time:
    return Time.frames(value * 30, _RATE)


def _dispose(window: object, application: object) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    window.hide()
    window.deleteLater()
    if application is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        application.processEvents()


def _make_project_with_handles(
    tmp_path: Path,
    *,
    filename: str = "trim_handles.movix.json",
    link_audio: bool = False,
) -> Path:
    """Project with source handles available for inward and outward start trims.

    Track V1 (main):
      clip-a: at=0s, source_range=[2s, 5s) (duration 3s, has 2s left handle, 27s right handle)
      clip-b: at=3s, source_range=[2s, 6s) (duration 4s, has 2s left handle)
      clip-c: at=7s, source_range=[0s, 2s) (duration 2s)
    Track V2 (overlay):
      overlay-d: at=7s, source_range=[0s, 2s) (sync_locked on V2 will shift with V1)
    """
    fixture = _FIXTURES / "av_sync_preview_project.movix.json"
    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    source_context = ProjectDocumentContext(
        _flavor(), str(fixture.resolve()).replace("\\", "/")
    )
    project = project_from_bytes(
        fixture.read_bytes(), source_context=source_context
    )
    editor = project.edit_timeline(project.timeline.id)
    for track in tuple(project.timeline.tracks):
        for item in tuple(track.items):
            editor.remove_clip(item.id)
    for track in tuple(project.timeline.tracks):
        editor.remove_track(track.id)

    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")

    editor.insert_clip(
        "track-v1",
        (
            av_clip(
                "clip-a",
                "sync-asset",
                "video-stream-0",
                "audio-stream-1",
                duration=_seconds(3),
                timeline_start=_seconds(0),
                source_start=_seconds(2),
            )
            if link_audio
            else video_clip(
                "clip-a",
                "sync-asset",
                "video-stream-0",
                duration=_seconds(3),
                timeline_start=_seconds(0),
                source_start=_seconds(2),
            )
        ),
    )
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-b",
            "sync-asset",
            "video-stream-0",
            duration=_seconds(4),
            timeline_start=_seconds(3),
            source_start=_seconds(2),
        ),
    )
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-c",
            "sync-asset",
            "video-stream-0",
            duration=_seconds(2),
            timeline_start=_seconds(7),
        ),
    )
    editor.insert_clip(
        "track-v2",
        video_clip(
            "overlay-d",
            "sync-asset",
            "video-stream-0",
            duration=_seconds(2),
            timeline_start=_seconds(7),
        ),
    )
    editor.set_main_media_track("track-v1")

    path = tmp_path / filename
    target_context = ProjectDocumentContext(
        _flavor(), str(path.resolve()).replace("\\", "/")
    )
    path.write_bytes(
        project_to_bytes(project, target_context=target_context)
    )
    return path


def _session(window: Any) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _make_long_project_file(
    tmp_path: Path,
    *,
    main_duration: int = 600,
    audio_duration: int | None = None,
    audio_sync_locked: bool = True,
    extra_tracks: int = 0,
    filename: str = "long_project.movix.json",
) -> Path:
    fixture = _FIXTURES / "av_sync_preview_project.movix.json"
    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    source_context = ProjectDocumentContext(
        _flavor(), str(fixture.resolve()).replace("\\", "/")
    )
    project = project_from_bytes(
        fixture.read_bytes(), source_context=source_context
    )
    editor = project.edit_timeline(project.timeline.id)
    for track in tuple(project.timeline.tracks):
        for item in tuple(track.items):
            editor.remove_clip(item.id)
        editor.remove_track(track.id)

    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    if not audio_sync_locked:
        editor.set_track_sync_locked("track-a1", False)
    for i in range(extra_tracks):
        editor.add_track(
            name=f"M{i + 2}", kind=TrackKind.MEDIA, track_id=f"track-v{i + 2}"
        )

    cur = 0
    idx = 0
    tail_dur = 20
    while cur < main_duration - tail_dur:
        dur = min(20, (main_duration - tail_dur) - cur)
        editor.insert_clip(
            "track-v1",
            video_clip(
                f"clip-v-{idx}",
                "sync-asset",
                "video-stream-0",
                duration=_seconds(dur),
                timeline_start=_seconds(cur),
            ),
        )
        cur += dur
        idx += 1
    if cur < main_duration:
        editor.insert_clip(
            "track-v1",
            video_clip(
                "clip-tail",
                "sync-asset",
                "video-stream-0",
                duration=_seconds(main_duration - cur),
                timeline_start=_seconds(cur),
            ),
        )

    if audio_duration is not None:
        cur_a = 0
        a_idx = 0
        while cur_a < audio_duration:
            dur = min(20, audio_duration - cur_a)
            editor.insert_clip(
                "track-a1",
                audio_clip(
                    f"clip-a-{a_idx}",
                    "sync-asset",
                    "audio-stream-1",
                    duration=_seconds(dur),
                    timeline_start=_seconds(cur_a),
                ),
            )
            cur_a += dur
            a_idx += 1

    editor.set_main_media_track("track-v1")
    path = tmp_path / filename
    target_context = ProjectDocumentContext(
        _flavor(), str(path.resolve()).replace("\\", "/")
    )
    path.write_bytes(
        project_to_bytes(project, target_context=target_context)
    )
    return path


def _clip_ids(window: Any) -> tuple[str, ...]:
    """Every Clip id in the accepted Project, whatever Track still owns it."""

    project = _session(window).observe().project
    return tuple(
        item.id for track in project.timeline.tracks for item in track.items
    )


def _starts(window: Any, track_id: str) -> dict[str, Time]:
    project = _session(window).observe().project
    return {
        item.id: item.timeline_range.start
        for item in project.timeline.get_track(track_id).items
    }


def _durations(window: Any, track_id: str) -> dict[str, Time]:
    project = _session(window).observe().project
    return {
        item.id: item.timeline_range.duration
        for item in project.timeline.get_track(track_id).items
    }


def _clip(window: Any, clip_id: str) -> Any:
    return _session(window).observe().project.timeline.get_clip(clip_id)


def _sources(window: Any, track_id: str) -> dict[str, TimeRange]:
    project = _session(window).observe().project
    return {
        item.id: item.elements[0].source_range
        for item in project.timeline.get_track(track_id).items
    }


def _wait_for_render_ready(
    workspace: WorkspaceDriver,
    timeline: Any,
    *,
    stable_ms: float = 150.0,
    timeout_ms: int = 5_000,
) -> None:
    import time
    adapter = timeline.root
    state: dict[str, Any] = {"generation": None, "since": None}

    def settled() -> bool:
        envelope = adapter._input_envelope()
        current = None if envelope is None else envelope.render_generation
        now = time.monotonic()
        if current is None:
            state["generation"] = None
            state["since"] = None
            return False
        if current != state["generation"]:
            state["generation"] = current
            state["since"] = now
            return False
        return (
            state["since"] is not None
            and (now - state["since"]) * 1_000.0 >= stable_ms
        )

    workspace.wait_for(
        settled,
        description="a quiescent Timeline render generation",
        observe=lambda: state["generation"],
        timeout_ms=timeout_ms,
    )


def _open(
    window: Any,
    application: Any,
    project_file: Path,
    *,
    expected_tracks: int = 3,
) -> WorkspaceDriver:
    from PySide6.QtCore import QSize

    window.resize(QSize(1280, 800))
    opened = window.open_project(project_file)
    assert opened is not None
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.track_count() == expected_tracks,
        description=f"{expected_tracks} tracks rendered",
        observe=timeline.track_count,
    )
    _wait_for_render_ready(workspace, timeline)
    return workspace


def _zoom_in_to(workspace: WorkspaceDriver, timeline: Any, target_scale: Fraction) -> None:
    adapter = timeline.root
    while adapter._input_envelope().viewport.horizontal_scale < target_scale:
        cur = adapter._input_envelope().viewport.horizontal_scale
        timeline.click_zoom_in()
        workspace.wait_for(
            lambda: adapter._input_envelope().viewport.horizontal_scale > cur,
            description="zoom in stepped",
            timeout_ms=3_000,
        )


def test_issue1_first_clip_start_trim_shrink_and_restore(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 1: First clip on main track (at 0s) shrinks right then restores left."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pps = timeline.pixels_per_second()
        adapter = timeline.root

        # Zoom in step-by-step so 1 second has ample pixel resolution for precise 1s trims
        _zoom_in_to(workspace, timeline, Fraction(1, 1))
        scale = adapter._input_envelope().viewport.horizontal_scale
        one_sec_dx = float(Fraction(pps) * scale)

        # 1. Shrink clip-a start by 1 second (drag left edge right by +one_sec_dx)
        timeline.trim_clip_start("clip-a", one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(2),
            description="clip-a duration shrunk to 2s",
            observe=lambda: _durations(window, "track-v1"),
            timeout_ms=10_000,
        )
        assert _starts(window, "track-v1").get("clip-a") == _seconds(0)
        assert _sources(window, "track-v1").get("clip-a") == TimeRange(_seconds(3), _seconds(2))
        # Downstream clips shifted left by 1s
        assert _starts(window, "track-v1").get("clip-b") == _seconds(2)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(6)

        # 2. Restore clip-a start by dragging left edge back left by 1 second (-one_sec_dx)
        timeline.trim_clip_start("clip-a", -one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(3),
            description="clip-a duration restored to 3s",
            observe=lambda: _durations(window, "track-v1"),
            timeout_ms=10_000,
        )
        assert _starts(window, "track-v1").get("clip-a") == _seconds(0)
        assert _sources(window, "track-v1").get("clip-a") == TimeRange(_seconds(2), _seconds(3))
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_issue1_middle_clip_start_trim_shrink_and_restore(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 1: Middle clip (clip-b at 3s) shrinks right and restores left."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pps = timeline.pixels_per_second()
        adapter = timeline.root

        _zoom_in_to(workspace, timeline, Fraction(1, 1))
        scale = adapter._input_envelope().viewport.horizontal_scale
        one_sec_dx = float(Fraction(pps) * scale)

        # Shrink clip-b start by 1s
        timeline.trim_clip_start("clip-b", one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-b") == _seconds(3),
            description="clip-b duration shrunk to 3s",
            observe=lambda: _durations(window, "track-v1"),
            timeout_ms=10_000,
        )
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _sources(window, "track-v1").get("clip-b") == TimeRange(_seconds(3), _seconds(3))
        assert _starts(window, "track-v1").get("clip-c") == _seconds(6)

        # Restore clip-b start by 1s
        timeline.trim_clip_start("clip-b", -one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-b") == _seconds(4),
            description="clip-b duration restored to 4s",
            observe=lambda: _durations(window, "track-v1"),
            timeout_ms=10_000,
        )
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
        assert _sources(window, "track-v1").get("clip-b") == TimeRange(_seconds(2), _seconds(4))
        assert _starts(window, "track-v1").get("clip-c") == _seconds(7)
    finally:
        _dispose(window, qt_application)


def test_issue2_content_shorten_clamps_playhead_and_shrinks_tail(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 2: Deleting trailing content clamps overflowing playhead and shrinks tail high-water."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        target = window._command_router.snapshot().current_target
        assert target is not None
        runtime = window._tabs_by_id[target.tab_id]

        # Initially total duration is 9s (clip-a 3s + clip-b 4s + clip-c 2s, plus overlay-d 2s at 7s).
        # First seek playhead to 8.5s (inside clip-c / overlay-d, beyond new_end=7s).
        window._dispatch_preview_seek(runtime, _seconds(8) + Time.frames(15, _RATE))
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead > _seconds(8),
            description="playhead at 8.5s",
            observe=lambda: runtime.render_owner.projection._playhead,
            timeout_ms=5_000,
        )

        # Delete clip-c and overlay-d so the program shrinks from 9s to 7s
        timeline.select_clip("clip-c")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "clip-c" not in _starts(window, "track-v1"),
            description="clip-c deleted",
            timeout_ms=5_000,
        )
        timeline.select_clip("overlay-d")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "overlay-d" not in _clip_ids(window),
            # ``overlay-d`` was the only Clip of ``track-v2``, so the same
            # entry removes that emptied Track (``TE-REQ-017``).
            description="overlay-d deleted",
            timeout_ms=5_000,
        )

        # Program new_end is now 7s.
        # Playhead was at 8.5s (> 7s), must be clamped to 7s!
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead == _seconds(7),
            description="playhead clamped to new_end (7s)",
            observe=lambda: runtime.render_owner.projection._playhead,
            timeout_ms=5_000,
        )
        assert runtime.render_owner.projection._playhead == _seconds(7)

        # High-water must shrink: no longer kept at >= 9s!
        adapter = timeline.root
        hw = adapter.navigation_tail_high_water
        assert hw is None or hw <= Fraction(7, 1)
    finally:
        _dispose(window, qt_application)


def test_issue3_default_viewport_around_120_seconds(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 3: Default visible span is ~120s, zoom步进平滑不跳变."""
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._timeline_quick_adapter import _TIMELINE_GUTTER_WIDTH

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        adapter = timeline.root

        # Wait for initial layout
        envelope = adapter._input_envelope()
        assert envelope is not None
        scale = envelope.viewport.horizontal_scale
        pps = adapter._render_owner.projection._pixels_per_second

        # Check visible time span
        container = adapter._container
        assert container is not None
        usable_width = (
            Fraction(container.width())
            - _TIMELINE_GUTTER_WIDTH
            - 2 * envelope.viewport.framing_inset_x
        )
        visible_seconds = float(usable_width / (scale * pps))
        # The usable editing canvas initially spans two minutes.
        assert visible_seconds == pytest.approx(120.0, rel=0.02)

        # One minute occupies half of the usable editing canvas.
        sixty_sec_px = float(60 * pps * scale)
        assert sixty_sec_px == pytest.approx(
            float(usable_width) / 2, rel=0.02
        )

        # Zoom in (+) and zoom out (-) should step smoothly by 1.2x without jump
        initial_scale = scale
        timeline.click_zoom_in()
        workspace.wait_for(
            lambda: adapter._input_envelope().viewport.horizontal_scale > initial_scale,
            description="zoom in steps up",
            timeout_ms=5_000,
        )
        new_scale = adapter._input_envelope().viewport.horizontal_scale
        # Must be close to initial_scale * 1.2, definitely not jumped to 0.5 or 1.0!
        assert float(new_scale) == pytest.approx(float(initial_scale * Fraction(6, 5)), rel=0.05)
        timeline.click_zoom_out()
        workspace.wait_for(
            lambda: (
                adapter._input_envelope().viewport.horizontal_scale
                == initial_scale
            ),
            description="zoom out restores the initial scale",
            timeout_ms=5_000,
        )
        timeline.click_zoom_in()
        workspace.wait_for(
            lambda: (
                adapter._input_envelope().viewport.horizontal_scale
                == new_scale
            ),
            description="user zoom before resize",
            timeout_ms=5_000,
        )
        window.resize(1600, 900)
        workspace.process_events()
        assert (
            adapter._input_envelope().viewport.horizontal_scale == new_scale
        )
    finally:
        _dispose(window, qt_application)


def test_issue1_single_gesture_roundtrip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 1: Single gesture roundtrip (drag right then drag left before release)."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pps = timeline.pixels_per_second()
        adapter = timeline.root

        _zoom_in_to(workspace, timeline, Fraction(1, 1))
        scale = adapter._input_envelope().viewport.horizontal_scale
        one_sec_dx = float(Fraction(pps) * scale)

        initial_history_count = _session(window).observe().editing.history.entry_count

        # Press left edge, move right by 1s, then move back left by 1s, then release
        timeline.press_clip_edge("clip-a", "start")
        timeline.move_drag_pointer(dx=one_sec_dx)
        timeline.move_drag_pointer(dx=-one_sec_dx)
        timeline.release_drag_pointer()

        workspace.process_events()
        # Clip-a duration remains 3s, source range unchanged, no history entry created
        assert _durations(window, "track-v1").get("clip-a") == _seconds(3)
        assert _sources(window, "track-v1").get("clip-a") == TimeRange(_seconds(2), _seconds(3))
        assert _session(window).observe().editing.history.entry_count == initial_history_count
    finally:
        _dispose(window, qt_application)


def test_issue1_linked_av_start_trim_shrink_and_restore(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 1: Linked A/V pair on main track shrinks right and restores left together."""
    from movix.ui.qt import WorkspaceWindow

    # Create project with linked video and audio in one composite Clip.
    project_file = _make_project_with_handles(tmp_path, link_audio=True)

    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file, expected_tracks=3)
        timeline = workspace.timeline()
        pps = timeline.pixels_per_second()
        adapter = timeline.root

        _zoom_in_to(workspace, timeline, Fraction(1, 1))
        scale = adapter._input_envelope().viewport.horizontal_scale
        one_sec_dx = float(Fraction(pps) * scale)

        # Shrink linked pair start by 1s
        timeline.trim_clip_start("clip-a", one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(2),
            description="linked pair video shrunk to 2s",
            observe=lambda: _durations(window, "track-v1"),
            timeout_ms=10_000,
        )
        assert _durations(window, "track-v1").get("clip-a") == _seconds(2)
        audio_element = next(
            element
            for element in _clip(window, "clip-a").elements
            if element.kind.value == "audio"
        )
        assert audio_element.clip_range.duration == _seconds(2)

        # Restore linked pair start by 1s
        timeline.trim_clip_start("clip-a", -one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(3),
            description="linked pair video restored to 3s",
            observe=lambda: _durations(window, "track-v1"),
            timeout_ms=10_000,
        )
        assert _durations(window, "track-v1").get("clip-a") == _seconds(3)
        audio_element = next(
            element
            for element in _clip(window, "clip-a").elements
            if element.kind.value == "audio"
        )
        assert audio_element.clip_range.duration == _seconds(3)
        assert _starts(window, "track-v1").get("clip-b") == _seconds(3)
    finally:
        _dispose(window, qt_application)


def test_issue1_undo_redo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 1: Undo and redo for restore start trim."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        pps = timeline.pixels_per_second()
        adapter = timeline.root

        _zoom_in_to(workspace, timeline, Fraction(1, 1))
        scale = adapter._input_envelope().viewport.horizontal_scale
        one_sec_dx = float(Fraction(pps) * scale)

        # Shrink clip-a by 1s
        timeline.trim_clip_start("clip-a", one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(2),
            description="shrunk to 2s",
            timeout_ms=10_000,
        )

        # Restore clip-a by 1s
        timeline.trim_clip_start("clip-a", -one_sec_dx)
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(3),
            description="restored to 3s",
            timeout_ms=10_000,
        )

        # Undo restore -> back to 2s
        timeline.click_undo()
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(2),
            description="undo back to 2s",
            timeout_ms=5_000,
        )

        # Redo restore -> back to 3s
        timeline.click_redo()
        workspace.wait_for(
            lambda: _durations(window, "track-v1").get("clip-a") == _seconds(3),
            description="redo back to 3s",
            timeout_ms=5_000,
        )
    finally:
        _dispose(window, qt_application)


def test_issue2_playhead_before_new_end_stays_untouched(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 2: Playhead positioned before new_end stays untouched when trailing content is deleted."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        target = window._command_router.snapshot().current_target
        assert target is not None
        runtime = window._tabs_by_id[target.tab_id]

        # Seek playhead to 5s (well within clip-b [3s, 7s), before new_end=7s)
        window._dispatch_preview_seek(runtime, _seconds(5))
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead == _seconds(5),
            description="playhead at 5s",
            timeout_ms=5_000,
        )

        # Delete clip-c and overlay-d so program shrinks from 9s to 7s
        timeline.select_clip("clip-c")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "clip-c" not in _starts(window, "track-v1"),
            description="clip-c deleted",
            timeout_ms=5_000,
        )
        timeline.select_clip("overlay-d")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "overlay-d" not in _clip_ids(window),
            # ``overlay-d`` was the only Clip of ``track-v2``, so the same
            # entry removes that emptied Track (``TE-REQ-017``).
            description="overlay-d deleted",
            timeout_ms=5_000,
        )

        # Playhead must stay untouched at 5s!
        assert runtime.render_owner.projection._playhead == _seconds(5)
    finally:
        _dispose(window, qt_application)


def test_issue2_delete_all_resets_playhead_to_zero(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 2: Deleting all content resets playhead to 0s."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        target = window._command_router.snapshot().current_target
        assert target is not None
        runtime = window._tabs_by_id[target.tab_id]

        window._dispatch_preview_seek(runtime, _seconds(3))
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead == _seconds(3),
            description="playhead at 3s",
            timeout_ms=5_000,
        )

        # Delete all clips one by one
        for clip in ("overlay-d", "clip-c", "clip-b", "clip-a"):
            timeline.select_clip(clip)
            timeline.press_delete_key()
            workspace.process_events()

        # All content deleted, playhead must be clamped to 0s!
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead == Time.zero(),
            description="playhead reset to 0s",
            observe=lambda: runtime.render_owner.projection._playhead,
            timeout_ms=5_000,
        )
        assert runtime.render_owner.projection._playhead == Time.zero()
    finally:
        _dispose(window, qt_application)


def test_issue3_resize_preserves_user_zoom(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 3: Resizing the window does not reset user zoom."""
    from movix.ui.qt import WorkspaceWindow
    from PySide6.QtCore import QSize

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        adapter = timeline.root

        # User performs zoom in
        initial_scale = adapter._input_envelope().viewport.horizontal_scale
        timeline.click_zoom_in()
        workspace.wait_for(
            lambda: adapter._input_envelope().viewport.horizontal_scale > initial_scale,
            description="zoomed in",
            timeout_ms=5_000,
        )
        user_scale = adapter._input_envelope().viewport.horizontal_scale

        # Resize window
        window.resize(QSize(1600, 900))
        workspace.process_events()

        # Scale must remain user_scale! Not reset to 120s!
        assert adapter._input_envelope().viewport.horizontal_scale == user_scale
    finally:
        _dispose(window, qt_application)


def test_preview_position_preserved_during_refresh_and_clamped_on_shorten(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 1返修验证: Review/refresh期间位置保持，绝不返回0秒；缩短钳制不提前调用coordinator.seek启动旧解码；新Program就绪后恢复正确位置与解码."""
    from movix.ui.qt import WorkspaceWindow
    from movix.app.av_preview import PlaybackStatus

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        target = window._command_router.snapshot().current_target
        assert target is not None
        runtime = window._tabs_by_id[target.tab_id]
        preview = runtime.preview_runtime
        assert preview is not None

        # 1. Seek to 5 seconds via semantic preview driver
        workspace.preview().seek_to_time(_seconds(5))
        workspace.wait_for(
            lambda: preview.observe_preview().video_time == _seconds(5),
            description="preview position is 5s",
            timeout_ms=5_000,
        )

        old_coordinator = preview._coordinator
        assert old_coordinator is not None
        old_generation = old_coordinator._generation

        # 2. Trigger refresh_project: while waiting for media admission, it enters _blocked_state
        # Position must be PRESERVED at 5s, NOT 0s!
        preview.refresh_project(
            _session(window).observe().project,
            Path(project_file.resolve()),
            runtime.project_revision + 1,
        )
        gen_after_begin_refresh = old_coordinator._generation
        # Position during refresh pending must remain 5s!
        obs_during_refresh = preview.observe_preview()
        assert obs_during_refresh.video_time == _seconds(5)

        # 3. Simulate content shorten clamp during blocked refresh to 4s
        obs_after_clamp = preview._seek(_seconds(4))
        assert obs_after_clamp.video_time == _seconds(4)
        assert preview.observe_preview().video_time == _seconds(4)

        # Assert old coordinator was NOT called for seek during refresh (generation unchanged)
        assert old_coordinator._generation == gen_after_begin_refresh

        # 4. Wait for media admission completion and preview recovery
        workspace.wait_for(
            lambda: preview.observe_preview().playback_status is not PlaybackStatus.ERROR,
            description="preview recovered after media admission",
            timeout_ms=10_000,
        )
        # Position after recovery must remain 4s, NOT reset to 0s!
        assert preview.observe_preview().video_time == _seconds(4)
        assert preview._coordinator.state.position == _seconds(4)
        assert preview._coordinator.state.video_time == _seconds(4)

        # 5. Test reconstruction after media failure without coordinator (_start_stack retains target position)
        current_program = preview._coordinator.program
        preview._set_blocked("media_missing", "File missing")
        assert preview._coordinator is None
        # Position in blocked state is preserved at 4s
        assert preview.observe_preview().video_time == _seconds(4)
        # Set target to 3s while coordinator is None
        preview._seek(_seconds(3))
        assert preview.observe_preview().video_time == _seconds(3)
        # Call _start_stack to rebuild stack upon new admission
        preview._start_stack(
            current_program,
            {
                dependency.source.asset_id: 1
                for dependency in current_program.source_dependencies
            },
            {
                (
                    dependency.source.asset_id,
                    dependency.binding.container_stream_index,
                ): Fraction(1, 1)
                for dependency in current_program.source_dependencies
                if dependency.source.kind is StreamKind.VIDEO
                and dependency.binding is not None
            },
        )
        assert preview._coordinator is not None
        # Must retain 3s after rebuild, NOT reset to 0s!
        assert preview.observe_preview().video_time == _seconds(3)
        assert preview._coordinator.state.position == _seconds(3)
    finally:
        _dispose(window, qt_application)


def test_playhead_line_continuous_from_handle_through_ruler_to_body_bottom(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 2返修验证: 验证指示头(y=0~12) -> 标尺连接段stem(y=12~32) -> body line(y=32~底部)无缝连续."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_with_handles(tmp_path)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file)
        timeline = workspace.timeline()
        adapter = timeline.root
        quick_view = adapter._quick_view
        assert quick_view is not None
        root = quick_view.rootObject()
        assert root is not None

        handle = root.findChild(object, "timelinePlayheadHandle")
        stem = root.findChild(object, "timelinePlayheadRulerStem")
        line = root.findChild(object, "timelinePlayheadLine")
        ruler_layer = root.findChild(object, "timelineRulerLayer")
        body_viewport = root.findChild(object, "timelineBodyViewport")
        overlay = root.findChild(object, "timelinePlayheadBodyOverlay")
        assert handle is not None
        assert stem is not None
        assert line is not None
        assert ruler_layer is not None
        assert body_viewport is not None
        assert overlay is not None

        # 1. Handle starts at 0, has height 12
        assert handle.y() == pytest.approx(0.0)
        assert handle.height() == pytest.approx(12.0)

        # 2. Stem starts at handle bottom (12), height covers ruler bottom (32 - 12 = 20)
        assert stem.y() == pytest.approx(float(handle.height()))
        assert stem.y() + stem.height() == pytest.approx(float(ruler_layer.height()))

        # 3. Horizontal alignment: handle center aligns with stem and body line
        assert handle.x() + handle.width() / 2 == pytest.approx(stem.x() + stem.width() / 2, abs=1.0)
        assert stem.x() == pytest.approx(overlay.x() + line.x(), abs=1.0)

        # 4. Body line starts at 0 (flush with ruler bottom / body top) and covers entire body height
        assert line.y() == pytest.approx(0.0)
        assert line.height() == pytest.approx(float(body_viewport.height()), abs=2.0)
    finally:
        _dispose(window, qt_application)


def test_horizontal_overflow_scrollbar_range_shrinks_and_playhead_clamped_at_right_edge(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 3返修验证: 600秒长工程产生真实水平overflow，滚到右端删除尾部，验证scrollbar范围收缩、offset钳制与Undo/Redo."""
    from movix.ui.qt import WorkspaceWindow

    project_file = _make_long_project_file(tmp_path, main_duration=600)
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file, expected_tracks=2)
        timeline = workspace.timeline()
        adapter = timeline.root
        target = window._command_router.snapshot().current_target
        assert target is not None
        runtime = window._tabs_by_id[target.tab_id]

        # 1. Horizontal scrollbar must be active due to 600s content vs ~120s viewport
        h_bar = adapter._horizontal_scrollbar
        workspace.wait_for(
            lambda: h_bar.isVisible() and h_bar.isEnabled() and h_bar.maximum() > 0,
            description="horizontal scrollbar active with overflow",
            timeout_ms=5_000,
        )
        initial_max_offset = adapter._scrollbar_layout.horizontal_max_offset
        initial_page_step = h_bar.pageStep()
        initial_scale = timeline.viewport_scale()

        # 2. Drag horizontal scrollbar to far right end
        while h_bar.value() < h_bar.maximum():
            prev_val = h_bar.value()
            timeline.drag_horizontal_scrollbar(300.0, steps=6)
            workspace.process_events()
            if h_bar.value() == prev_val:
                break
        workspace.wait_for(
            lambda: adapter._input_envelope().viewport.offset_x == initial_max_offset,
            description="accepted offset reached old maximum offset",
            timeout_ms=5_000,
        )
        assert adapter._input_envelope().viewport.offset_x == initial_max_offset

        # 3. Position playhead near trailing end (590s) via semantic preview driver
        workspace.preview().seek_to_time(_seconds(590))
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead >= _seconds(585),
            description="playhead past 585s (in trailing clip-tail)",
            timeout_ms=5_000,
        )

        # 4. Delete the trailing clip-tail (from 580s to 600s)
        # Total duration will shrink from 600s to 580s in one atomic edit!
        timeline.select_clip("clip-tail")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "clip-tail" not in _starts(window, "track-v1"),
            description="clip-tail deleted",
            timeout_ms=5_000,
        )

        # 5. Verify playhead clamped to new_end (580s)!
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead == _seconds(580),
            description="playhead clamped to 580s",
            observe=lambda: runtime.render_owner.projection._playhead,
            timeout_ms=5_000,
        )
        assert runtime.render_owner.projection._playhead == _seconds(580)

        # 6. Verify scrollbar range shrunk!
        workspace.wait_for(
            lambda: adapter._scrollbar_layout.horizontal_max_offset < initial_max_offset,
            description="scrollbar horizontal_max_offset shrunk",
            observe=lambda: adapter._scrollbar_layout.horizontal_max_offset,
            timeout_ms=5_000,
        )
        assert adapter._scrollbar_layout.horizontal_max_offset < initial_max_offset

        # 7. Verify accepted offset_x is clamped within new legal range
        assert adapter._input_envelope().viewport.offset_x <= adapter._scrollbar_layout.horizontal_max_offset

        # 8. Verify playhead screen position actually falls inside the visible editing canvas
        quick_view = adapter._quick_view
        root = quick_view.rootObject()
        line = root.findChild(object, "timelinePlayheadLine")
        overlay = root.findChild(object, "timelinePlayheadBodyOverlay")
        assert line is not None and overlay is not None
        window_playhead_x = overlay.x() + line.x()
        assert overlay.x() <= window_playhead_x <= overlay.x() + overlay.width()
        assert line.isVisible() is True

        # 9. Verify zoom scale strictly preserved
        assert timeline.viewport_scale() == initial_scale

        # 9. Test Undo: content restored to 600s, scrollbar range expands back
        timeline.click_undo()
        workspace.wait_for(
            lambda: adapter._scrollbar_layout.horizontal_max_offset == initial_max_offset,
            description="undo restores content and scrollbar expands",
            observe=lambda: adapter._scrollbar_layout.horizontal_max_offset,
            timeout_ms=5_000,
        )

        # 10. Test Redo: content deleted again, range shrinks back
        timeline.click_redo()
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead == _seconds(580),
            description="redo clamps playhead to 580s again",
            observe=lambda: runtime.render_owner.projection._playhead,
            timeout_ms=5_000,
        )
        assert adapter._scrollbar_layout.horizontal_max_offset < initial_max_offset
    finally:
        _dispose(window, qt_application)


def test_audio_longest_content_determines_eos_and_prevents_false_playhead_clamp(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 3返修验证: 最长内容来自音频轨时使用正确EOS，视频缩短不误钳制位于音频有效区间内的播放头."""
    from movix.ui.qt import WorkspaceWindow

    # Video on V1 is 60s, Audio on A1 is 120s!
    project_file = _make_long_project_file(
        tmp_path,
        main_duration=60,
        audio_duration=120,
        audio_sync_locked=False,
    )
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file, expected_tracks=2)
        timeline = workspace.timeline()
        target = window._command_router.snapshot().current_target
        assert target is not None
        runtime = window._tabs_by_id[target.tab_id]

        # Seek playhead to 90s (beyond video 60s, but within audio 120s)
        window._dispatch_preview_seek(runtime, _seconds(90))
        workspace.wait_for(
            lambda: runtime.render_owner.projection._playhead == _seconds(90),
            description="playhead at 90s",
            timeout_ms=5_000,
        )

        # Delete clip-tail (at 40s~60s), shortening video to 40s
        timeline.select_clip("clip-tail")
        timeline.press_delete_key()
        workspace.wait_for(
            lambda: "clip-tail" not in _starts(window, "track-v1"),
            description="clip-tail deleted",
            observe=lambda: _starts(window, "track-v1"),
            timeout_ms=5_000,
        )

        # Whole project EOS is still 120s (from A1)!
        # Playhead at 90s must NOT be falsely clamped to 40s!
        assert runtime.render_owner.projection._playhead == _seconds(90)
    finally:
        _dispose(window, qt_application)


def test_vertical_scroll_with_many_tracks_using_semantic_driver(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Issue 4返修验证: 多轨垂直滚动使用真实语义Driver拖拽，播放头线固定覆盖可见画布不随内容滚走."""
    from movix.ui.qt import WorkspaceWindow

    # 8 video tracks to guarantee vertical overflow
    project_file = _make_long_project_file(
        tmp_path,
        main_duration=60,
        extra_tracks=7,
    )
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, project_file, expected_tracks=9)
        timeline = workspace.timeline()
        adapter = timeline.root
        quick_view = adapter._quick_view
        assert quick_view is not None
        root = quick_view.rootObject()
        assert root is not None

        v_bar = adapter._vertical_scrollbar
        workspace.wait_for(
            lambda: v_bar.isVisible() and v_bar.isEnabled() and v_bar.maximum() > 0,
            description="vertical scrollbar active",
            timeout_ms=5_000,
        )

        line = root.findChild(object, "timelinePlayheadLine")
        body_viewport = root.findChild(object, "timelineBodyViewport")
        stem = root.findChild(object, "timelinePlayheadRulerStem")
        overlay = root.findChild(object, "timelinePlayheadBodyOverlay")
        assert line is not None
        assert body_viewport is not None
        assert stem is not None
        assert overlay is not None

        # Before scroll: y=0, height=body_viewport.height
        assert line.y() == pytest.approx(0.0)
        assert line.height() == pytest.approx(float(body_viewport.height()), abs=2.0)

        # Real vertical scrollbar drag using semantic driver!
        timeline.drag_vertical_scrollbar(40.0, steps=4)
        workspace.wait_for(
            lambda: adapter._input_envelope().viewport.offset_y > Fraction(0, 1),
            description="timeline vertically scrolled",
            timeout_ms=5_000,
        )

        # After vertical scroll: y is STILL 0 and line height STILL covers full body_viewport!
        assert line.y() == pytest.approx(0.0)
        assert line.height() == pytest.approx(float(body_viewport.height()), abs=2.0)
        assert stem.x() == pytest.approx(overlay.x() + line.x(), abs=1.0)
    finally:
        _dispose(window, qt_application)
