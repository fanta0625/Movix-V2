"""Clip interaction and display: effect/transition drops, overlays, volume line.

Every action goes through the real Workspace Qt Quick Timeline: library cards
are dragged with real pointer input, overlay rectangles are hovered, clicked,
trimmed and double-clicked, and volume lines are dragged vertically. The tests
assert the accepted projection and the one history transaction per gesture, not
a private handler.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import FrameRate, StreamKind, Time, TrackKind
from movix.core._project_codec import project_to_bytes
from movix.media import CadenceProbeMode, import_probed_asset, probe_local_media
from tests.core.support import make_empty_project, project_document_context
from tests.ui.support import WorkspaceDriver
from tests.ui.support.composite import av_clip
from tests.ui.test_transition_edit_semantic import (
    _MEDIA,
    _open,
    _real_cut_project,
    _session,
    _write,
)
from tests.ui.test_qt_workspace_library_add_semantic import _dispose

pytestmark = pytest.mark.usefixtures("fails_on_slot_exception")

_RATE = FrameRate(25)
_NAME_BAND = 20
_BOTTOM_INSET = 12


def _av_project():
    """One composite Clip: a real video stream plus its own audio stream."""

    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    project = make_empty_project(
        name="Clip interaction", project_id="clip-interaction", edit_rate=_RATE,
    )
    probe = probe_local_media(_MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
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
            MediaPathFlavor.WINDOWS, _MEDIA.as_posix(),
        ),
        confirmed_stream_ids=(video_stream, audio_stream),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip("track", av_clip(
        "clip-av", asset.id, video_stream, audio_stream,
        duration=Time.frames(50, _RATE),
    ))
    return project


def _av_two_audio_project():
    """One composite Clip owning a video stream and two Audio Elements."""

    from dataclasses import replace
    from fractions import Fraction

    from movix.core import (
        AudioElementMix, Clip, LocalSemanticMediaTarget, MediaPathFlavor,
    )

    project = make_empty_project(
        name="Two audio", project_id="two-audio", edit_rate=_RATE,
    )
    probe = probe_local_media(_MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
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
            MediaPathFlavor.WINDOWS, _MEDIA.as_posix(),
        ),
        confirmed_stream_ids=(video_stream, audio_stream),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    clip = av_clip(
        "clip-av", asset.id, video_stream, audio_stream,
        duration=Time.frames(50, _RATE),
    )
    second = replace(
        clip.elements[1],
        id="clip-av-audio-2",
        mix=AudioElementMix(Fraction(-6), None),
    )
    editor.insert_clip("track", Clip(
        id=clip.id,
        name=clip.name,
        timeline_range=clip.timeline_range,
        elements=(*clip.elements, second),
        primary_element_id=clip.primary_element_id,
        compositing=clip.compositing,
    ))
    return project


def _open_project(application: object, path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    workspace = _open(window, application, path)
    workspace.timeline().wait_for_accepted_render_generation()
    return window, workspace


def _cards(envelope):
    return {card.visual_key: card for card in envelope.snapshot.cards}


def _card_for_clip(timeline, clip_id):
    envelope = timeline.root._input_envelope()
    assert envelope is not None
    visual_key = timeline.card_visual_key(clip_id)
    return envelope, _cards(envelope)[visual_key]


def _cues(envelope, kind):
    return tuple(
        cue for cue in envelope.snapshot.caption_cues if cue.kind == kind
    )


# -- A. functional-library effect drop -------------------------------------


def test_effect_drag_outlines_the_clip_under_the_pointer(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "effect-target.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        timeline.select_clip("clip-0")
        outline = {}

        def capture() -> None:
            outline.update(timeline.library_drop_target_visual())

        workspace.drag_library_card_to_clip(
            "effects", "blur", timeline, "clip-1", before_release=capture,
        )
        envelope, card = _card_for_clip(timeline, "clip-1")
        left, top, width, height = timeline.root._card_window_geometry(
            card, envelope,
        )
        assert outline, "no receiving-target outline was published"
        assert outline["rejected"] is False
        assert abs(outline["x"] - float(left)) <= 1.0
        assert abs(outline["y"] - float(top)) <= 1.0
        assert abs(outline["width"] - float(width)) <= 1.0
        assert abs(outline["height"] - float(height)) <= 1.0
        # The hovered Clip received the effect, not the previous selection.
        assert session.observe().project.timeline.get_clip("clip-1").effects
        assert not session.observe().project.timeline.get_clip("clip-0").effects
        assert timeline.library_drop_target_visual() == {}, (
            "the drop outline survived the release"
        )
    finally:
        _dispose(window, qt_application)


def test_locked_clip_shows_a_refused_drop_and_never_edits(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "locked-target.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        timeline.toggle_track_lock(0)
        before = session.observe()
        outline = {}
        workspace.drag_library_card_to_clip(
            "effects", "blur", timeline, "clip-1",
            before_release=lambda: outline.update(
                timeline.library_drop_target_visual()
            ),
        )
        assert outline.get("rejected") is True, outline
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
    finally:
        _dispose(window, qt_application)


# -- B. transition drop candidate and placed overlay -----------------------


def test_transition_drag_previews_the_committed_coverage_and_cut(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.core import transition_program_range
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "candidate.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        candidate = {}
        workspace.drag_library_card_to_clip(
            "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
            before_release=lambda: candidate.update(
                timeline.transition_drop_candidate_visual()
            ),
        )
        assert candidate, "no transition drop candidate was drawn"
        assert candidate["accepted"] is True
        assert candidate["edge"] == "end"
        cut_x = candidate["cutX"]
        assert candidate["x"] < cut_x < candidate["x"] + candidate["width"]
        assert candidate["label"].endswith("25f")
        left0, _top0, width0, _height0 = timeline.root._card_window_geometry(
            _card_for_clip(timeline, "clip-0")[1],
            _card_for_clip(timeline, "clip-0")[0],
        )
        assert abs(cut_x - float(left0 + width0)) <= 1.0
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="dropped transition committed", timeout_ms=15000,
        )
        project = session.observe().project
        transition = project.timeline.transitions[0]
        # The previewed coverage is the committed transition's own range.
        envelope = timeline.root._input_envelope()
        cue = next(
            item for item in _cues(envelope, "transition")
            if item.visual_key == timeline.caption_cue_visual_key(
                transition.id
            )
        )
        left, _top, width, _height = timeline.root._caption_cue_window_geometry(
            cue, envelope,
        )
        assert abs(candidate["x"] - float(left)) <= 1.0
        assert abs(candidate["width"] - float(width)) <= 1.0
        assert transition_program_range(project, transition).duration == (
            Time.frames(25, _RATE)
        )
        assert timeline.transition_drop_candidate_visual() == {}, (
            "the candidate survived the drop"
        )
    finally:
        _dispose(window, qt_application)


def test_transition_candidate_refuses_a_locked_track(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "candidate-locked.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        timeline.toggle_track_lock(0)
        before = session.observe()
        candidate = {}
        workspace.drag_library_card_to_clip(
            "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
            before_release=lambda: candidate.update(
                timeline.transition_drop_candidate_visual()
            ),
        )
        assert candidate, "a refused target must still be shown"
        assert candidate["accepted"] is False
        assert session.observe().editing == before.editing
        assert session.observe().project.timeline.transitions == ()
    finally:
        _dispose(window, qt_application)


def test_placed_transition_covers_the_body_below_the_name_and_has_handles(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "transition-body.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        workspace.drag_library_card_to_clip(
            "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
        )
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="transition committed", timeout_ms=15000,
        )
        transition = session.observe().project.timeline.transitions[0]
        key = timeline.caption_cue_visual_key(transition.id)
        envelope, card = _card_for_clip(timeline, "clip-0")
        cue = next(
            item for item in _cues(envelope, "transition")
            if item.visual_key == key
        )
        # The overlay starts below the Clip name band and reaches the card end,
        # so the name stays readable and the covered body is obvious.
        assert cue.geometry.y == card.geometry.y + _NAME_BAND
        assert cue.geometry.height == (
            card.geometry.height - _NAME_BAND - _BOTTOM_INSET
        )
        assert timeline.caption_cue_child_visible(key, "timelineTransitionHatch")
        assert not timeline.caption_cue_child_visible(
            key, "timelineCaptionCueGripStart"
        )
        from PySide6.QtTest import QTest

        QTest.mouseMove(
            timeline.quick_view,
            timeline.caption_cue_window_point(key, fraction=0.5),
        )
        timeline.process_events()
        assert timeline.qml_root.property("captionCuePointer")["visualKey"] == key
        assert timeline.caption_cue_child_visible(
            key, "timelineCaptionCueGripStart"
        )
        assert timeline.caption_cue_child_visible(
            key, "timelineCaptionCueGripEnd"
        )
    finally:
        _dispose(window, qt_application)


def test_double_click_transition_focuses_the_frame_duration_editor(
    qt_application: object, tmp_path: Path,
) -> None:
    from PySide6.QtWidgets import QSpinBox

    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "transition-duration.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        workspace = _open(window, qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        workspace.drag_library_card_to_clip(
            "transitions", "cross_dissolve", timeline, "clip-0", edge="end",
        )
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="transition committed", timeout_ms=15000,
        )
        transition = session.observe().project.timeline.transitions[0]
        timeline.double_click_caption_cue(
            timeline.caption_cue_visual_key(transition.id),
        )
        duration = window.findChild(QSpinBox, "transitionInspectionDuration")
        assert duration is not None
        timeline.wait_for(
            duration.hasFocus,
            description="transition duration editor to take focus",
        )
        assert duration.value() == transition.duration_frames
        assert session.observe().project.timeline.transitions[0] == transition
    finally:
        _dispose(window, qt_application)


# -- C. Clip volume line ---------------------------------------------------


def test_each_audio_element_gets_its_own_bound_volume_line(
    qt_application: object, tmp_path: Path,
) -> None:
    path = _write(tmp_path / "two-lines.movix", _av_two_audio_project())
    window = None
    try:
        window, workspace = _open_project(qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        lines = timeline.card_volume_lines("clip-av")
        assert len(lines) == 2
        assert lines[0]["elementKey"] != lines[1]["elementKey"]
        assert lines[0]["position"] != lines[1]["position"]
        lane_height = float(lines[1]["laneHeight"])
        before = session.observe()
        # One full lane of travel clamps the second Element at its maximum.
        timeline.drag_card_volume_line(
            "clip-av", index=1, delta_pixels=lane_height + 1,
        )
        after = session.observe()
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        clip = after.project.timeline.get_clip("clip-av")
        assert clip.element("clip-av-audio-2").mix.level_db == 24
        assert clip.element("clip-av-audio").mix.level_db == 0
        assert after.project.timeline.get_track("track").audio_level_db == 0
        # Its own line moved; the other Element's line stayed at unity.
        updated = timeline.card_volume_lines("clip-av")
        assert updated[1]["position"] == 1.0
        assert abs(updated[0]["position"] - 0.76) < 1e-9
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_composite_clip_volume_line_sits_in_its_audio_band(
    qt_application: object, tmp_path: Path,
) -> None:
    path = _write(tmp_path / "volume-geometry.movix", _av_project())
    window = None
    try:
        window, workspace = _open_project(qt_application, path)
        timeline = workspace.timeline()
        lines = timeline.card_volume_lines("clip-av")
        assert len(lines) == 1
        _envelope, card = _card_for_clip(timeline, "clip-av")
        height = int(card.geometry.height)
        filmstrip = (height * 65 + 50) // 100
        assert lines[0]["laneTop"] == filmstrip
        assert lines[0]["laneHeight"] == height - filmstrip
        # Unity gain sits on the same taper position a mixer fader would show.
        assert abs(lines[0]["position"] - 0.76) < 1e-9
        assert lines[0]["muted"] is False
        # The line is really drawn inside the card's audio band.
        item = timeline.card_child_item(
            "clip-av",
            "timelineCardVolumeLine-" + lines[0]["elementKey"],
        )
        assert item is not None and item.isVisible()
        expected_y = float(lines[0]["laneTop"]) + float(
            lines[0]["laneHeight"]
        ) * (1.0 - 0.76)
        assert abs(item.y() - expected_y) <= 1.0
        assert abs(item.x()) <= 1.0
        assert not timeline.card_child_item(
            "clip-av", "timelineCardVolumeHandle"
        ).isVisible()
        timeline.hover_card_volume_line("clip-av")
        hover = timeline.volume_line_pointer_visual()
        assert hover["elementKey"] == lines[0]["elementKey"]
        assert hover["pressed"] is False
        assert timeline.card_child_item(
            "clip-av", "timelineCardVolumeHandle"
        ).isVisible()
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_volume_line_drag_commits_one_exact_element_level(
    qt_application: object, tmp_path: Path,
) -> None:
    path = _write(tmp_path / "volume-drag.movix", _av_project())
    window = None
    try:
        window, workspace = _open_project(qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        lines = timeline.card_volume_lines("clip-av")
        lane_height = float(lines[0]["laneHeight"])
        before = session.observe()
        element = before.project.timeline.get_clip("clip-av").element(
            "clip-av-audio"
        )
        assert element.mix.level_db == 0
        preview = {}

        # Half a lane of travel is 0.50 on the fader taper: unity (0.76) falls
        # to 0.26, which is exactly -32.57 dB on the shared level mapping.
        timeline.drag_card_volume_line(
            "clip-av", delta_pixels=-lane_height * 0.5,
            before_release=lambda: preview.update(
                timeline.volume_line_pointer_visual()
            ),
        )
        assert abs(preview["position"] - 0.26) < 1e-3
        assert preview["tipText"].endswith("dB")
        after = session.observe()
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        committed = after.project.timeline.get_clip("clip-av").element(
            "clip-av-audio"
        )
        assert committed.mix.level_db == Fraction(-3257, 100)
        assert committed.mix.channels == element.mix.channels
        assert after.project.timeline.get_track("track").audio_level_db == 0
        assert after.project.timeline.get_clip("clip-av").timeline_range == (
            before.project.timeline.get_clip("clip-av").timeline_range
        )
        assert after.project.timeline.get_track("track").items[0].id == (
            "clip-av"
        )
        # The line follows the committed level instead of its old position.
        assert abs(
            timeline.card_volume_lines("clip-av")[0]["position"] - 0.26
        ) < 1e-3
        timeline.focus_timeline()
        timeline.click_undo()
        assert session.observe().project.timeline.get_clip(
            "clip-av"
        ).element("clip-av-audio").mix.level_db == 0
        timeline.click_redo()
        assert (
            session.observe().project.timeline.get_clip("clip-av").element(
                "clip-av-audio"
            ).mix.level_db == Fraction(-3257, 100)
        )
        # Dragging back up returns the Element to unity through one transaction.
        entries = session.observe().editing.history.entry_count
        timeline.drag_card_volume_line(
            "clip-av", delta_pixels=lane_height * 0.5,
        )
        assert session.observe().editing.history.entry_count == entries + 1
        assert session.observe().project.timeline.get_clip(
            "clip-av"
        ).element("clip-av-audio").mix.level_db == 0
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_volume_line_escape_and_locked_track_leave_the_project_untouched(
    qt_application: object, tmp_path: Path,
) -> None:
    path = _write(tmp_path / "volume-noop.movix", _av_project())
    window = None
    try:
        window, workspace = _open_project(qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        lines = timeline.card_volume_lines("clip-av")
        lane_height = float(lines[0]["laneHeight"])
        before = session.observe()
        timeline.drag_card_volume_line(
            "clip-av", delta_pixels=lane_height * 0.2, cancel=True,
        )
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
        assert timeline.volume_line_pointer_visual() == {}
        timeline.toggle_track_lock(0)
        locked = session.observe()
        timeline.drag_card_volume_line(
            "clip-av", delta_pixels=lane_height * 0.2,
        )
        assert session.observe().editing == locked.editing
        assert session.observe().state == locked.state
        assert session.observe().project.timeline.get_clip(
            "clip-av"
        ).element("clip-av-audio").mix.level_db == 0
    finally:
        if window is not None:
            _dispose(window, qt_application)

# -- D. Draft lifecycle and gesture notifications --------------------------


def _coordinator(window):
    return window._current_runtime().preview_runtime._coordinator


def _escape_shortcut(window):
    return window._window_chrome.titlebar._fullscreen_escape


def _shared_audio_level(window, at=Time.seconds(1)):
    """Resolve the audio content the shared mixer would consume at ``at``."""

    coordinator = _coordinator(window)
    coordinator.refresh()
    return coordinator._resolve_audio_at(at).level_db


def _press_volume_line(timeline, clip_id, *, lanes=0.5):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    point = timeline.card_volume_line_point(clip_id)
    lane = float(timeline.card_volume_lines(clip_id)[0]["laneHeight"])
    QTest.mousePress(
        timeline.quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        point,
    )
    timeline.process_events()
    target = QPoint(point.x(), round(point.y() + lane * lanes))
    QTest.mouseMove(timeline.quick_view, target)
    timeline.process_events()
    return target


def _release_at(timeline, target):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.mouseRelease(
        timeline.quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        target,
    )
    timeline.process_events()


def _external_track_mute_edit(window, muted=True):
    """One unrelated Project mutation through the unique Router."""

    from movix.app import CommandId
    from movix.app.workspace_commands import SetTrackMuteCommandPayload

    return window._dispatch_clip_compositing(
        window._current_runtime(),
        CommandId.EDIT_SET_TRACK_MUTE,
        SetTrackMuteCommandPayload("track", muted),
    )


def test_volume_line_draft_is_the_live_audio_request_and_commits_once(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.app import MonitorAudioLevelDraft

    path = _write(tmp_path / "volume-draft.movix", _av_project())
    window = None
    try:
        window, workspace = _open_project(qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        coordinator = _coordinator(window)
        before = session.observe()
        assert _shared_audio_level(window) == 0

        target = _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the dragged level to reach the one draft owner",
        )
        draft = coordinator._monitor_draft
        assert isinstance(draft, MonitorAudioLevelDraft)
        assert draft.clip_id == "clip-av"
        assert draft.element_id == "clip-av-audio"
        assert draft.element_level_adjustment_db == Fraction(-3257, 100)
        # The same resolved audio content the shared mixer consumes now
        # carries the drafted level, and the Project/history never changed.
        assert _shared_audio_level(window) == Fraction(-3257, 100)
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state

        _release_at(timeline, target)
        after = session.observe()
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        assert after.project.timeline.get_clip("clip-av").element(
            "clip-av-audio"
        ).mix.level_db == Fraction(-3257, 100)
        first_commit = after.editing.history.next_undo.transaction_id
        # The accepted value replaced the draft: the re-admitted Program
        # carries the committed level exactly once, never a stacked one.
        timeline.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="the committed level to replace its monitor draft",
        )
        timeline.wait_for(
            lambda: _shared_audio_level(window) == Fraction(-3257, 100),
            description="the committed level to reach the shared audio path",
            timeout_ms=30_000,
        )

        timeline.focus_timeline()
        timeline.click_undo()
        timeline.wait_for(
            lambda: _shared_audio_level(window) == 0,
            description="the undone level to reach the shared audio path",
            timeout_ms=30_000,
        )
        assert session.observe().project.timeline.get_clip("clip-av").element(
            "clip-av-audio"
        ).mix.level_db == 0

        # Escape cancels the next gesture without touching Project or audio.
        entries = session.observe().editing.history.entry_count
        _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the cancelled level draft",
        )
        timeline.cancel_drag_with_escape()
        timeline.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="the cancelled draft to be reclaimed",
        )
        assert _shared_audio_level(window) == 0
        _release_at(timeline, timeline.card_volume_line_point("clip-av"))
        assert session.observe().editing.history.entry_count == entries
        assert session.observe().project.timeline.get_clip(
            "clip-av"
        ).element("clip-av-audio").mix.level_db == 0

        # The next gesture after a cancel is a normal commit again. It replaces
        # the undone redo branch, so the entry count stays and a new entry id
        # becomes the next undo step.
        target = _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the next drag draft",
        )
        _release_at(timeline, target)
        committed = session.observe()
        assert committed.project.timeline.get_clip("clip-av").element(
            "clip-av-audio"
        ).mix.level_db == Fraction(-3257, 100)
        assert committed.editing.history.next_undo is not None
        assert (
            committed.editing.history.next_undo.transaction_id
            != first_commit
        )
        assert committed.editing.history.can_redo is False
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_volume_gesture_notifications_pair_and_restore_escape(
    qt_application: object, tmp_path: Path,
) -> None:
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    path = _write(tmp_path / "volume-cancel.movix", _av_project())
    second = tmp_path / "volume-cancel-second.movix"
    second.write_bytes(path.read_bytes())
    window = None
    try:
        window, workspace = _open_project(qt_application, path)
        timeline = workspace.timeline()
        session = _session(window)
        coordinator = _coordinator(window)
        bursts: list[bool] = []
        timeline.root.audio_level_gesture_changed.connect(bursts.append)
        escape = _escape_shortcut(window)
        assert escape.isEnabled() is True

        # 1. Losing focus cancels: the gesture ends exactly once and the window
        #    Escape shortcut is restored by the volume gesture itself.
        _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the focused-drag draft",
        )
        assert bursts == [True]
        assert escape.isEnabled() is False
        QApplication.sendEvent(timeline.quick_view, QEvent(QEvent.Type.FocusOut))
        timeline.process_events()
        assert bursts == [True, False], bursts
        assert escape.isEnabled() is True
        timeline.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="the focus-out draft to be reclaimed",
        )
        assert session.observe().editing.history.entry_count == 0

        # 2. Escape is the same pair, and stays a single end.
        _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the escape-drag draft",
        )
        timeline.cancel_drag_with_escape()
        timeline.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="the escape draft to be reclaimed",
        )
        assert bursts == [True, False, True, False], bursts
        assert escape.isEnabled() is True

        # 3. An unrelated Project mutation (revision change) ends the gesture,
        #    reclaims the draft and refuses the late release.
        _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the revision-drag draft",
        )
        assert _external_track_mute_edit(window) is not None
        timeline.process_events()
        assert bursts == [True, False, True, False, True, False], bursts
        assert escape.isEnabled() is True
        timeline.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="the stale-revision draft to be reclaimed",
        )
        history = session.observe().editing.history.entry_count
        _release_at(timeline, timeline.card_volume_line_point("clip-av"))
        assert session.observe().editing.history.entry_count == history
        assert session.observe().project.timeline.get_clip("clip-av").element(
            "clip-av-audio"
        ).mix.level_db == 0

        # 4. Switching tabs revokes the same way; the first tab keeps no draft.
        runtime = window._current_runtime()
        _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the tab-switch draft",
        )
        assert window.open_project(second) is not None
        timeline.process_events()
        assert window._current_runtime() is not runtime
        assert runtime.preview_runtime._coordinator._monitor_draft is None
        assert bursts[-2:] == [True, False], bursts
        assert escape.isEnabled() is True
        timeline.root._cancel_pointer_interaction()
        assert bursts[-2:] == [True, False], bursts

        # 5. The next drag in the first tab is a normal commit again.
        workspace.select_tab(0)
        workspace.wait_for(
            lambda: window._current_runtime() is runtime,
            description="the first tab to become current again",
        )
        timeline = workspace.timeline()
        entries = session.observe().editing.history.entry_count
        target = _press_volume_line(timeline, "clip-av")
        timeline.wait_for(
            lambda: runtime.preview_runtime._coordinator._monitor_draft
            is not None,
            description="the post-switch drag draft",
        )
        _release_at(timeline, target)
        assert session.observe().editing.history.entry_count == entries + 1
        assert runtime.preview_runtime._coordinator._monitor_draft is None
    finally:
        if window is not None:
            _dispose(window, qt_application)
