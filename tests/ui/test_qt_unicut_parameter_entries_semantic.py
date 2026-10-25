"""UniCut-alignment batch 1: inline keyframe entry, canvas alignment,
animation presets and the Program canvas context menu.

Every persistent change goes through the real Workspace controls, the real
``WorkspaceCommandInvocation`` command bus and the single unified history
engine. No test writes Project state, calls a private intent handler or reads a
second keyframe owner.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    AnimatableParameter,
    ClipEffect,
    ClipEffectKind,
    ContainerStreamBinding,
    CropEffectParams,
    ExpectedMediaBaseline,
    FrameRate,
    LocalSemanticMediaTarget,
    PhysicalStreamSignature,
    PositionValue,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._clip import Clip, ClipCompositing, VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402

from tests.ui.test_clip_compositing_editor_semantic import (  # noqa: E402
    _flavor,
    _project,
    _select,
)

_EDIT_RATE = FrameRate(25)
# The fixture Clip occupies frames 25..50 of the Sequence.
_CLIP_START_FRAME = 25
_PRESET_DOT = "movix-preview-keyframe-dot"


def _at(frame: int) -> Time:
    return Time.frames(frame, _EDIT_RATE)


def _clip(session):
    return session.observe().project.timeline.get_clip("clip-v1")


def _compositing(session):
    return _clip(session).compositing


def _history(session) -> int:
    return int(session.observe().editing.history.entry_count)


def _cursor(session) -> int:
    return int(session.observe().editing.history.cursor)


def _seek_into_clip(workspace, preview, frame: int = _CLIP_START_FRAME + 5) -> None:
    preview.set_program_playhead(_at(frame))
    workspace.process_events()


def _baseline_with_size(width: int, height: int) -> ExpectedMediaBaseline:
    """Return an admitted baseline for one coded resolution at 25 fps."""

    return ExpectedMediaBaseline(
        "lightweight_file_stream.v0.1",
        "inode:1",
        10,
        20,
        (
            PhysicalStreamSignature(
                0,
                11,
                StreamKind.VIDEO,
                Fraction(1, 90_000),
                Time.zero(),
                Time.zero(),
                Time.seconds(1),
                VideoFrameRateMode.CONSTANT,
                _EDIT_RATE,
                VideoDisplayTransform(),
                width,
                height,
                Fraction(1, 1),
                None,
            ),
        ),
    )


def _effect_project(
    path: Path,
    *,
    baseline: ExpectedMediaBaseline | None = None,
    effects: tuple[object, ...] = (),
) -> Path:
    """Fixture Project: clip-v1 spans 1s..2s with optional Clip effects.

    The source resolution comes from the admitted baseline, so a caller can
    build a 4096x2160 source the same way the product admits real media.
    """

    project = Project.create(
        name="Alignment geometry",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    media_path = path.parent / "clip.mov"
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media_path.resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(1),
                frame_rate=_EDIT_RATE,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=baseline or _baseline_with_size(1_920, 1_080),
        confirmed_stream_ids=("video-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    element = VideoElement(
        "clip-v1-element",
        "asset-1",
        "video-0",
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
    )
    editor.insert_clip(
        "track-v1",
        Clip(
            id="clip-v1",
            name="clip-v1",
            timeline_range=TimeRange(Time.seconds(1), Time.seconds(1)),
            elements=(element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(),
            effects=tuple(effects),
        ),
    )
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


# --- 1. Inline keyframe entry ------------------------------------------------


def test_inline_keyframe_entry_adds_and_deletes_one_point_per_click(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "dot.movix")
        )
        _seek_into_clip(workspace, preview)
        assert _history(session) == 0

        # Static parameter: the entry is an outline and offers the first point.
        assert preview.keyframe_dot_state("opacity") == "none"
        assert preview.keyframe_dot_enabled("opacity") is True
        assert preview.keyframe_dot_enabled("position") is True

        # One click records exactly one transaction holding the current value.
        preview.click_keyframe_dot("opacity")
        workspace.wait_for(
            lambda: _compositing(session).animation is not None,
            description="the inline entry to add the first keyframe",
            observe=lambda: _compositing(session).animation,
        )
        assert _history(session) == 1
        track = _compositing(session).animation.opacity
        assert track is not None
        assert len(track.keyframes) == 1
        assert track.keyframes[0].value == Fraction(1)
        assert track.keyframes[0].time == _at(_CLIP_START_FRAME + 5) - _at(
            _CLIP_START_FRAME
        )
        assert preview.keyframe_dot_state("opacity") == "on_keyframe"

        # Another frame of the same parameter is animated without a point.
        _seek_into_clip(workspace, preview, _CLIP_START_FRAME + 8)
        assert preview.keyframe_dot_state("opacity") == "animated"

        # Clicking the point again deletes it; the value stays as the static one.
        _seek_into_clip(workspace, preview, _CLIP_START_FRAME + 5)
        preview.click_keyframe_dot("opacity")
        workspace.wait_for(
            lambda: _compositing(session).animation is None,
            description="the inline entry to delete the last keyframe",
            observe=lambda: _compositing(session).animation,
        )
        assert _history(session) == 2
        assert _compositing(session).opacity == Fraction(1)
        assert preview.keyframe_dot_state("opacity") == "none"
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


def test_inline_keyframe_entry_reports_locked_and_outside_states(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "dot-locked.movix")
        )
        # Outside the Clip the entry is still editable, but the domain refuses
        # and no transaction is recorded.
        preview.set_program_playhead(Time.zero())
        workspace.process_events()
        assert preview.keyframe_dot_enabled("scale") is True
        preview.click_keyframe_dot("scale")
        workspace.process_events()
        assert _compositing(session).animation is None
        assert _history(session) == 0

        # A locked Track disables every inline entry instead of faking one.
        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: session.observe().project.timeline.get_track(
                "track-v1"
            ).locked,
            description="the Track to become locked",
        )
        _seek_into_clip(workspace, preview)
        for parameter in ("position", "scale", "rotation", "opacity"):
            assert preview.keyframe_dot_enabled(parameter) is False
        assert preview.align_enabled("left") is False
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


# --- 2. Single-object canvas alignment --------------------------------------


def test_canvas_alignment_uses_explicit_bounds_and_one_history_entry(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "align.movix")
        )
        # A 1920x1080 source at scale 1/2 on a 1920x1080 canvas covers
        # x in [480, 1440] and y in [270, 810] at position (0, 0). Each value
        # below is the expected *persistent* position, written independently of
        # the geometry helper under test.
        preview.set_compositing_field("movix-preview-transform-scale", "1/2")
        workspace.wait_for(
            lambda: _compositing(session).transform.scale == Fraction(1, 2),
            description="the scale field to commit",
            observe=lambda: _compositing(session).transform.scale,
        )
        baseline = _history(session)
        steps = (
            ("left", Fraction(-480), Fraction(0)),
            ("center_horizontal", Fraction(0), Fraction(0)),
            ("right", Fraction(480), Fraction(0)),
            ("top", Fraction(480), Fraction(-270)),
            ("center_vertical", Fraction(480), Fraction(0)),
            ("bottom", Fraction(480), Fraction(270)),
        )
        for index, (alignment, expected_x, expected_y) in enumerate(steps):
            before = _history(session)
            preview.click_align(alignment)
            workspace.process_events()
            transform = _compositing(session).transform
            assert (transform.position_x, transform.position_y) == (
                expected_x,
                expected_y,
            ), alignment
            # Exactly one history entry per alignment; scale is untouched.
            assert _history(session) == before + 1, alignment
            assert transform.scale == Fraction(1, 2)
            assert _history(session) == baseline + index + 1

        # Repeating the last alignment is a real no-op: no history entry.
        repeated = _history(session)
        preview.click_align("bottom")
        workspace.process_events()
        assert _history(session) == repeated
        transform = _compositing(session).transform
        assert (transform.position_x, transform.position_y) == (
            Fraction(480),
            Fraction(270),
        )

        # One Undo restores the state before the last alignment only.
        timeline.click_undo()
        workspace.process_events()
        transform = _compositing(session).transform
        assert (transform.position_x, transform.position_y) == (
            Fraction(480),
            Fraction(0),
        )
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


def test_canvas_alignment_uses_the_crop_active_at_the_current_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Only the Crop that is active at the current Clip-local instant counts.

    Crop window left=1/4, right=1/4 on a 1920x1080 source at scale 1/2 leaves
    x in [720, 1200] while it is active and x in [480, 1440] while it is not,
    so aligning left must land on -720 or -480 respectively. The entry's own
    range is the half-open Clip-local interval [10, 20) frames.
    """

    from movix.ui.qt import WorkspaceWindow

    crop = ClipEffect(
        "effect-crop",
        ClipEffectKind.CROP,
        CropEffectParams(left=Fraction(1, 4), right=Fraction(1, 4)),
        active_range=TimeRange(_at(10), _at(10)),
    )
    path = _effect_project(tmp_path / "align-crop.movix", effects=(crop,))
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.set_compositing_field("movix-preview-transform-scale", "1/2")
        workspace.wait_for(
            lambda: _compositing(session).transform.scale == Fraction(1, 2),
            description="the scale field to commit",
            observe=lambda: _compositing(session).transform.scale,
        )
        assert len(_clip(session).effects) == 1

        # 1. Before the range (Clip-local frame 5): the Crop does not take part.
        _seek_into_clip(workspace, preview, _CLIP_START_FRAME + 5)
        before = _cursor(session)
        preview.click_align("left")
        workspace.process_events()
        assert _compositing(session).transform.position_x == Fraction(-480)
        assert _cursor(session) == before + 1
        timeline.click_undo()
        workspace.process_events()
        assert _compositing(session).transform.position_x == Fraction(0)

        # 2. Inside the range (Clip-local frame 15): the Crop does take part.
        _seek_into_clip(workspace, preview, _CLIP_START_FRAME + 15)
        before = _cursor(session)
        preview.click_align("left")
        workspace.process_events()
        assert _compositing(session).transform.position_x == Fraction(-720)
        assert _cursor(session) == before + 1
        timeline.click_undo()
        workspace.process_events()
        assert _compositing(session).transform.position_x == Fraction(0)

        # 3. The half-open end (Clip-local frame 20) is already outside.
        _seek_into_clip(workspace, preview, _CLIP_START_FRAME + 20)
        before = _cursor(session)
        preview.click_align("left")
        workspace.process_events()
        assert _compositing(session).transform.position_x == Fraction(-480)
        assert _cursor(session) == before + 1

        # The non-active entry stays a normal stack member throughout: aligning
        # never edits or removes it from the effect editor's projection.
        clip = _clip(session)
        assert [effect.id for effect in clip.effects] == ["effect-crop"]
        assert clip.effects[0].active_range == TimeRange(_at(10), _at(10))
        assert preview.effect_projection() is not None
        assert [effect.id for effect in preview.effect_projection().effects] == [
            "effect-crop"
        ]
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


def test_canvas_alignment_refuses_a_position_outside_the_core_range(
    qt_application: object,
    tmp_path: Path,
    fails_on_slot_exception: None,
) -> None:
    """A 4096x2160 source at scale 100 cannot be aligned without leaving range.

    The candidate position would be ~203840 square pixels from the canvas
    centre, above ``CLIP_TRANSFORM_POSITION_LIMIT``; the alignment must be a
    structured refusal: no exception out of the slot, no clamping, and no
    Project/history/dirty/revision change.
    """

    from movix.ui.qt import WorkspaceWindow

    path = _effect_project(
        tmp_path / "align-out-of-range.movix",
        baseline=_baseline_with_size(4_096, 2_160),
    )
    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, path
        )
        preview.set_compositing_field("movix-preview-transform-scale", "100")
        workspace.wait_for(
            lambda: _compositing(session).transform.scale == Fraction(100),
            description="the hundred-fold scale to commit",
            observe=lambda: _compositing(session).transform.scale,
        )
        before = session.observe()
        history_before = _history(session)

        for alignment in ("left", "right"):
            preview.click_align(alignment)
            workspace.process_events()
            after = session.observe()
            # No history, dirty or revision change and no clamped position.
            assert _history(session) == history_before, alignment
            assert after.state.project_revision == before.state.project_revision
            assert after.editing.history.cursor == before.editing.history.cursor
            transform = _compositing(session).transform
            assert (transform.position_x, transform.position_y) == (
                Fraction(0),
                Fraction(0),
            ), alignment
            assert transform.scale == Fraction(100)
            message = window.statusBar().currentMessage()
            assert "outside the supported transform range" in message

        # A feasible alignment on the same object still works and a no-op value
        # still produces no history entry.
        preview.click_align("center_horizontal")
        workspace.process_events()
        assert _history(session) == history_before
        transform = _compositing(session).transform
        assert transform.position_x == Fraction(0)
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


def test_canvas_alignment_respects_the_explicit_keyframe_policy(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "align-animated.movix")
        )
        preview.set_compositing_field("movix-preview-transform-scale", "1/2")
        workspace.process_events()
        _seek_into_clip(workspace, preview)
        # Animate position: a point exists on this frame.
        preview.click_keyframe_dot("position")
        workspace.wait_for(
            lambda: _compositing(session).animation is not None
            and _compositing(session).animation.position is not None,
            description="the position point to commit",
        )
        point_id = _compositing(session).animation.position.keyframes[0].id
        before = _history(session)

        # Aligning on the frame that carries the point updates that point
        # instead of rewriting the hidden static value.
        preview.click_align("left")
        workspace.wait_for(
            lambda: _compositing(session).animation.position.keyframes[
                0
            ].value.x < Fraction(0),
            description="the align to update the existing point",
        )
        assert _history(session) == before + 1
        track = _compositing(session).animation.position
        assert track is not None
        assert track.keyframes[0].id == point_id
        assert isinstance(track.keyframes[0].value, PositionValue)
        assert _compositing(session).transform.position_x == Fraction(0)

        # On a frame without a point there is no automatic keyframe: the align
        # is refused, the static value stays and no transaction is recorded.
        _seek_into_clip(workspace, preview, _CLIP_START_FRAME + 8)
        refused = _history(session)
        preview.click_align("right")
        workspace.process_events()
        assert _history(session) == refused
        assert _compositing(session).animation.position.keyframes[0].id == point_id
        assert _compositing(session).transform.position_x == Fraction(0)
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


# --- 3. Animation presets ---------------------------------------------------


def test_animation_preset_expands_into_keyframes_in_one_transaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "preset.movix")
        )
        assert preview.animation_preset_names() == [
            "Fade in",
            "Fade out",
            "Slide in",
            "Slide out",
            "Zoom in",
            "Zoom out",
        ]
        # The duration control can never propose more frames than the Clip has.
        assert preview.animation_duration_limits() == (1, 25)

        preview.select_animation_preset("fade_in")
        preview.set_animation_duration(10)
        preview.click_animation_apply()
        workspace.wait_for(
            lambda: _compositing(session).animation is not None
            and _compositing(session).animation.opacity is not None,
            description="the fade-in preset to expand into keyframes",
            observe=lambda: _compositing(session).animation,
        )
        assert _history(session) == 1
        track = _compositing(session).animation.opacity
        assert track is not None
        assert len(track.keyframes) == 2
        assert track.keyframes[0].time == Time.zero()
        assert track.keyframes[0].value == Fraction(0)
        assert track.keyframes[1].time == _at(10)
        assert track.keyframes[1].value == Fraction(1)
        assert preview.animation_feedback() == ""

        # The generated points are ordinary keyframes: the inline entry shows
        # the evaluated value at the Clip start and the panel can edit them.
        _seek_into_clip(workspace, preview, _CLIP_START_FRAME)
        assert preview.keyframe_dot_state("opacity") == "on_keyframe"

        # Applying a preset to a parameter that already animates is refused
        # with an explicit reason and zero side effects.
        _seek_into_clip(workspace, preview)
        refused = _history(session)
        preview.click_animation_apply()
        workspace.process_events()
        assert _history(session) == refused
        assert preview.animation_feedback() != ""
        assert len(_compositing(session).animation.opacity.keyframes) == 2

        # One Undo restores the state before the whole preset; the next Redo
        # puts the exact same keyframes back.
        timeline.click_undo()
        workspace.process_events()
        assert _compositing(session).animation is None
        timeline.click_redo()
        workspace.process_events()
        restored = _compositing(session).animation
        assert restored is not None and restored.opacity is not None
        assert len(restored.opacity.keyframes) == 2
        assert restored.opacity.keyframes[1].time == _at(10)
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


def test_animation_preset_refuses_a_duration_longer_than_the_clip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.app import ClipAnimationPreset
    from movix.app.clip_animation_presets import plan_clip_animation_preset

    # Domain-level: a longer-than-Clip duration is a stable refusal, not a
    # clamp, so no partial animation can ever be committed.
    window_path = _project(tmp_path / "preset-domain.movix")
    assert window_path.exists()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _, workspace, timeline, session, preview = _select(
            window, qt_application, window_path
        )
        project = session.observe().project
        plan = plan_clip_animation_preset(
            _clip(session),
            ClipAnimationPreset.FADE_IN,
            Time.seconds(2),
            canvas=project.sequence.program_settings.canvas,
            edit_rate=_EDIT_RATE,
        )
        assert plan == "clip_animation_preset_duration_invalid"
        assert preview.click_animation_apply is not None
        assert _history(session) == 0
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)


# --- 4. Canvas context menu -------------------------------------------------


def test_canvas_context_menu_reuses_actions_and_restores_focus(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "context-menu.movix")
        )
        preview.focus_composition()
        workspace.process_events()
        assert _history(session) == 0

        preview.open_canvas_context_menu()
        workspace.wait_for(
            lambda: preview.canvas_context_menu() is not None,
            description="the canvas context menu to open",
        )
        assert preview.canvas_context_entry_names() == [
            "movix-canvas-context-copy",
            "movix-canvas-context-duplicate",
            "movix-canvas-context-delete",
        ]
        # Copy is a session-only snapshot, so it never writes history.
        preview.trigger_canvas_context_entry("movix-canvas-context-copy")
        workspace.process_events()
        assert _history(session) == 0

        # Duplicate creates one new Clip in exactly one transaction.
        preview.open_canvas_context_menu()
        workspace.wait_for(
            lambda: preview.canvas_context_menu() is not None,
            description="the canvas context menu to reopen",
        )
        preview.trigger_canvas_context_entry(
            "movix-canvas-context-duplicate"
        )
        workspace.wait_for(
            lambda: _history(session) == 1,
            description="the duplicate entry to commit one transaction",
        )
        assert _history(session) == 1

        # Dismissing without activating anything returns the keyboard to the
        # canvas and never touches the Project.
        preview.open_canvas_context_menu()
        workspace.wait_for(
            lambda: preview.canvas_context_menu() is not None,
            description="the canvas context menu to reopen again",
        )
        preview.dismiss_canvas_context_menu()
        workspace.wait_for(
            lambda: preview.canvas_context_menu() is None,
            description="the canvas context menu to close",
        )
        assert _history(session) == 1
        assert preview.canvas_has_focus() is True
    finally:
        from tests.ui.test_qt_workspace_window import _dispose_window

        _dispose_window(window, qt_application)
