"""Placement of material whose range is not a whole number of edit frames.

Root cause of the pre-fix ``frame_misaligned``: a *derived* full-material source
window (``SourceAvailability.effective_range`` with no explicit Source In/Out)
was consumed verbatim as the Clip container duration. Because a video Element's
``source_range.duration`` must equal its ``clip_range.duration`` (``Sequence /
Program Model §15.5``), a 799/25 s window on a 30/1 Project produced a container
end that did not land on the edit grid, so
``validate_clip_media_bindings`` rejected it.

The fix resolves the *derived* window onto the edit grid at the app plan owner
(``movix.app.placement.resolved_placement_window`` + ``movix.app._frame_time``):
the duration is floored to the last whole edit frame with the start preserved.
An explicit Source In/Out is the user's exact intent: it is never re-quantized
and is still validated/rejected by Core. Audio-only placements keep continuous
exact audio time and are never quantized.

The exact numbers used here: ``799/25`` source seconds at ``30/1`` covers
``799 * 30 / 25 = 958.8`` edit frames, so the placed window is ``958/30`` s
(``= 479/15`` s). Frames 0..957 are representable; program frame 958 would map
to source frame 799 which starts exactly at the stream end and is therefore not
selectable (``Timeline Core §4`` nearest_frame resolution).
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetPatchBlockerCode,
    TargetPatchSession,
    TargetTrackView,
    media_drag_identity,
    resolve_media_drop_plan,
)
from movix.app._frame_time import (
    align_window_to_edit_rate,
    ceil_time_to_frame,
    floor_time_to_frame,
)
from movix.app.placement import (
    resolve_placement_plan,
    resolved_placement_window,
)
from movix.app.project_session import (
    DocumentSourceKind,
    _StageProjectSessionRequest,
    _stage_project_session,
)
from movix.app.source_range import SourceRangeSession
from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    PROJECT_JSON_SCHEMA,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import ElementKind
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.editing._edits import (
    AppendClipsEdit,
    InsertClipsEdit,
    OverwriteClipsEdit,
    PlaceClipsEdit,
)
from movix.editing._project_history import ProjectEditStatus as _HARNESS_STATUS
from movix.editing.project_edits import ProjectEditRequest
from movix.editing.project_result import ProjectEditStatus
from tests.core.support import local_media_target, video_baseline_for
from tests.editing.composite_support import execute, fresh_state, redo, undo

_EDIT_RATE = FrameRate(30)
_SOURCE_RATE = FrameRate(25)
_WINDOW = Time(799, 25)  # 31.96 s == 799 source frames
_ALIGNED = Time(958, 30)  # floor(799/25 * 30) / 30
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_A2_OFFSET = Time.seconds(Fraction(5, 2))
_SESSION_ID = "session-boundary"


def _common(offsets: tuple[Time, ...]) -> TimeRange:
    """The derived common presentation window for the given stream offsets."""

    return TimeRange(max(offsets), _WINDOW)


def _make_project(
    *,
    video_rate: FrameRate = _SOURCE_RATE,
    duration: Time = Time.seconds(60),
) -> Project:
    project = Project.create(
        name="Boundary",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=duration,
            presentation_offset=Time.seconds(1),
            frame_rate=video_rate,
        ),
        streams=(
            VideoStream(
                "stream-v",
                duration,
                frame_rate=video_rate,
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1", duration, 48000, presentation_offset=Time.seconds(2)
            ),
            AudioStream(
                "stream-a2",
                duration,
                48000,
                presentation_offset=Time.seconds(Fraction(5, 2)),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    return project


def _availability(
    *,
    common_range: TimeRange | None = None,
    source_range: TimeRange | None = None,
    videos: tuple[str, ...] = ("stream-v",),
    audios: tuple[str, ...] = (),
    edit_rate: FrameRate | None = _EDIT_RATE,
) -> SourceAvailability:
    components: list[SourceComponent] = []
    stream_ranges: list[tuple[str, TimeRange]] = []
    if videos:
        components.append(SourceComponent(PatchComponent.VIDEO, videos, None, True))
        for stream_id in videos:
            stream_ranges.append((stream_id, TimeRange(_VIDEO_OFFSET, _WINDOW)))
    if audios:
        components.append(SourceComponent(PatchComponent.AUDIO, audios, None, True))
        for stream_id in audios:
            offset = _A1_OFFSET if stream_id == "stream-a1" else _A2_OFFSET
            stream_ranges.append((stream_id, TimeRange(offset, _WINDOW)))
    return SourceAvailability(
        asset_id="asset-1",
        components=tuple(components),
        common_range=common_range,
        source_range=source_range,
        stream_ranges=tuple(stream_ranges),
        edit_rate=edit_rate,
    )


def _session(*, videos: bool = True, audios: tuple[str, ...] = ()) -> TargetPatchSession:
    session = TargetPatchSession()
    if videos:
        session.set_patch(
            "asset-1",
            PatchComponent.VIDEO,
            enabled=True,
            target_track_id="track-1",
            stream_id="stream-v",
        )
    if audios:
        session.set_patch(
            "asset-1",
            PatchComponent.AUDIO,
            enabled=True,
            target_track_id="track-1",
            stream_id=audios[0],
        )
        session.set_audio_selection("asset-1", audios)
    return session


def _plan(
    *,
    clip_id: str = "clip-1",
    video_element_id: str = "element-v",
    session: TargetPatchSession | None = None,
    availability: SourceAvailability | None = None,
    at: Time = Time.zero(),
    with_audio: bool = False,
):
    audios = ("stream-a1", "stream-a2") if with_audio else ()
    return resolve_placement_plan(
        session=session if session is not None else _session(audios=audios),
        asset=_make_project().get_asset("asset-1"),
        availability=availability
        if availability is not None
        else _availability(
            common_range=(
                _common((_VIDEO_OFFSET, _A1_OFFSET, _A2_OFFSET))
                if with_audio
                else _common((_VIDEO_OFFSET,))
            ),
            audios=audios,
        ),
        range_session=SourceRangeSession(),
        at=at,
        track_id="track-1",
        clip_id=clip_id,
        video_element_id=video_element_id,
        audio_element_ids={
            "stream-a1": "element-a1",
            "stream-a2": "element-a2",
        },
        name="Shot",
    )


def _execute(project: Project, operation):
    return execute(
        fresh_state(project, session_id=_SESSION_ID),
        operation,
        entry_id="entry-1",
        prepare_id="prepare-1",
    )


# ---------------------------------------------------------------------------
# The quantization primitive
# ---------------------------------------------------------------------------


def test_floor_and_ceil_are_exact_and_idempotent() -> None:
    assert floor_time_to_frame(_WINDOW, _EDIT_RATE) == _ALIGNED
    assert floor_time_to_frame(_ALIGNED, _EDIT_RATE) == _ALIGNED
    assert ceil_time_to_frame(_ALIGNED, _EDIT_RATE) == _ALIGNED
    assert ceil_time_to_frame(_WINDOW, _EDIT_RATE) == Time(959, 30)
    # Exact rational time is preserved: no float rounding anywhere.
    assert _ALIGNED.to_fraction() == Fraction(479, 15)


def test_align_window_keeps_start_and_floors_duration() -> None:
    aligned = align_window_to_edit_rate(
        TimeRange(Time.seconds(Fraction(5, 2)), _WINDOW), edit_rate=_EDIT_RATE
    )
    assert aligned == TimeRange(Time.seconds(Fraction(5, 2)), _ALIGNED)
    # An already aligned window is returned unchanged (except identity).
    on_grid = TimeRange(Time.zero(), Time.seconds(4))
    assert align_window_to_edit_rate(on_grid, edit_rate=_EDIT_RATE) == on_grid
    # Less than one whole edit frame is unusable, not a zero-length range.
    assert (
        align_window_to_edit_rate(
            TimeRange(Time.zero(), Time(1, 60)), edit_rate=_EDIT_RATE
        )
        is None
    )


# ---------------------------------------------------------------------------
# resolved_placement_window: derived vs explicit, video vs audio
# ---------------------------------------------------------------------------


def test_derived_video_window_is_aligned() -> None:
    window = resolved_placement_window(
        _availability(common_range=TimeRange(Time.seconds(1), _WINDOW)),
        has_video=True,
    )
    assert window == TimeRange(Time.seconds(1), _ALIGNED)


def test_explicit_source_range_is_never_requantized() -> None:
    explicit = TimeRange(Time.zero(), _WINDOW)
    window = resolved_placement_window(
        _availability(common_range=TimeRange(Time.zero(), Time.seconds(10)), source_range=explicit),
        has_video=True,
    )
    assert window == explicit


def test_audio_only_window_keeps_continuous_exact_time() -> None:
    window = resolved_placement_window(
        _availability(common_range=TimeRange(Time.zero(), _WINDOW)),
        has_video=False,
    )
    assert window == TimeRange(Time.zero(), _WINDOW)


def test_unbound_edit_rate_leaves_the_window_exact() -> None:
    window = resolved_placement_window(
        _availability(common_range=TimeRange(Time.zero(), _WINDOW), edit_rate=None),
        has_video=True,
    )
    assert window == TimeRange(Time.zero(), _WINDOW)


# ---------------------------------------------------------------------------
# TargetPatchSession.evaluate uses the same resolved window
# ---------------------------------------------------------------------------


def _evaluate(session: TargetPatchSession, availability: SourceAvailability):
    return session.evaluate(
        availability,
        tracks=(TargetTrackView("track-1", TrackKind.MEDIA, 0, False, "M1"),),
        project_revision=1,
        expected_revision=1,
    )


def test_evaluate_aligns_derived_common_for_video() -> None:
    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-1",
        stream_id="stream-v",
    )
    evaluation = _evaluate(
        session,
        _availability(common_range=TimeRange(_VIDEO_OFFSET, _WINDOW)),
    )
    assert evaluation.is_ready
    assert evaluation.effective_range == TimeRange(_VIDEO_OFFSET, _ALIGNED)


def test_evaluate_keeps_explicit_range_exact() -> None:
    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-1",
        stream_id="stream-v",
    )
    explicit = TimeRange(_VIDEO_OFFSET, _WINDOW)
    evaluation = _evaluate(
        session,
        _availability(
            common_range=TimeRange(_VIDEO_OFFSET, Time.seconds(10)),
            source_range=explicit,
        ),
    )
    assert evaluation.is_ready
    assert evaluation.effective_range == explicit


# ---------------------------------------------------------------------------
# Media Panel drop plan + engine
# ---------------------------------------------------------------------------


def test_drop_plan_uses_the_aligned_window_and_commits() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(common_range=_common((_VIDEO_OFFSET,))),
        session=_session(),
        tracks=(TargetTrackView("track-1", TrackKind.MEDIA, 0, False, "M1"),),
        target_track_id="track-1",
        at=Time.zero(),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert plan.source_range == TimeRange(_VIDEO_OFFSET, _ALIGNED)

    state = _execute(
        _make_project(),
        PlaceClipsEdit(
            components=plan.request.components,
            clip_id=plan.request.clip_id,
            name=plan.request.name,
            track_id=plan.request.track_id,
            at=plan.at,
            primary_element_id=plan.request.primary_element_id,
        ),
    )
    assert isinstance(state, type(fresh_state(_make_project(), session_id="x")))
    clip = state.project.timeline.get_clip(plan.request.clip_id)
    assert clip.timeline_range == TimeRange(Time.zero(), _ALIGNED)
    video = next(
        element for element in clip.elements if element.id == plan.request.primary_element_id
    )
    assert video.source_range == TimeRange(Time.zero(), _ALIGNED)
    assert video.clip_range == TimeRange(Time.zero(), _ALIGNED)
    assert video.conform is ConformPolicy.NEAREST_FRAME
    assert len(state.history.entries) == 1


def test_drop_ghost_duration_matches_the_commit() -> None:
    project = _make_project()
    availability = _availability(common_range=_common((_VIDEO_OFFSET,)))
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=_session(),
        availability=availability,
    )
    assert identity is not None and identity.drop_blocker is None
    assert identity.duration == _ALIGNED
    assert identity.effective_range == TimeRange(_VIDEO_OFFSET, _ALIGNED)


# ---------------------------------------------------------------------------
# Four placement entry points
# ---------------------------------------------------------------------------


def _operation_for(plan, kind: str):
    if kind == "append":
        return AppendClipsEdit(
            components=plan.components,
            clip_id=plan.clip_id,
            name=plan.name,
            track_id=plan.track_id,
            primary_element_id=plan.primary_element_id,
        )
    if kind == "insert":
        return InsertClipsEdit(
            components=plan.components,
            clip_id=plan.clip_id,
            name=plan.name,
            track_id=plan.track_id,
            at=plan.at,
            primary_element_id=plan.primary_element_id,
        )
    if kind == "overwrite":
        return OverwriteClipsEdit(
            components=plan.components,
            clip_id=plan.clip_id,
            name=plan.name,
            track_id=plan.track_id,
            at=plan.at,
            primary_element_id=plan.primary_element_id,
        )
    return PlaceClipsEdit(
        components=plan.components,
        clip_id=plan.clip_id,
        name=plan.name,
        track_id=plan.track_id,
        at=plan.at,
        primary_element_id=plan.primary_element_id,
    )


@pytest.mark.parametrize("kind", ["append", "insert", "overwrite", "place"])
def test_all_four_placement_paths_commit_the_aligned_window(kind: str) -> None:
    plan = _plan(at=Time.zero())
    assert plan.components[0].asset_range == TimeRange(_VIDEO_OFFSET, _ALIGNED)
    state = _execute(_make_project(), _operation_for(plan, kind))
    assert not hasattr(state, "status")
    clip = state.project.timeline.get_clip("clip-1")
    assert clip.timeline_range.duration == _ALIGNED
    video = next(
        element for element in clip.elements if element.id == "element-v"
    )
    assert video.source_range.duration == _ALIGNED
    assert video.conform is ConformPolicy.NEAREST_FRAME
    assert len(state.history.entries) == 1


def test_video_plus_two_audio_keeps_offsets_and_aligned_duration() -> None:
    plan = _plan(with_audio=True)
    assert [component.kind for component in plan.components] == [
        ElementKind.VIDEO,
        ElementKind.AUDIO,
        ElementKind.AUDIO,
    ]
    state = _execute(_make_project(), _operation_for(plan, "place"))
    clip = state.project.timeline.get_clip("clip-1")
    # The derived window starts at the latest enabled presentation offset (2.5 s),
    # so the container is [0, 958/30) and every element subtracts its own offset.
    assert clip.timeline_range == TimeRange(Time.zero(), _ALIGNED)
    by_id = {element.id: element for element in clip.elements}
    # video offset 1 s, a1 offset 2 s, a2 offset 2.5 s; container start 2.5 s.
    assert by_id["element-v"].source_range == TimeRange(Time(3, 2), _ALIGNED)
    assert by_id["element-a1"].source_range == TimeRange(Time(1, 2), _ALIGNED)
    assert by_id["element-a2"].source_range == TimeRange(Time.zero(), _ALIGNED)


def test_insert_displaces_downstream_by_the_aligned_duration() -> None:
    project = _make_project()
    first = _plan(at=Time.zero())
    state = _execute(project, _operation_for(first, "place"))
    # Insert a second copy at 0 on the same track with sync-locked shifts.
    second = _plan(
        clip_id="clip-insert", video_element_id="element-insert-v", at=Time.zero()
    )
    inserted = execute(
        state,
        InsertClipsEdit(
            components=second.components,
            clip_id="clip-insert",
            name="Insert",
            track_id="track-1",
            at=Time.zero(),
            primary_element_id=second.primary_element_id,
        ),
        entry_id="entry-2",
        prepare_id="prepare-2",
    )
    assert not hasattr(inserted, "status")
    moved = inserted.project.timeline.get_clip(first.clip_id)
    assert moved.timeline_range.start == _ALIGNED


def test_overwrite_trims_residue_with_exact_source_mapping() -> None:
    project = _make_project()
    # First place a longer aligned clip so an overwrite leaves a right residue.
    long_plan = resolve_placement_plan(
        session=_session(),
        asset=project.get_asset("asset-1"),
        availability=_availability(
            common_range=TimeRange(_VIDEO_OFFSET, Time.seconds(40))
        ),
        range_session=SourceRangeSession(),
        at=Time.zero(),
        track_id="track-1",
        clip_id="clip-full",
        video_element_id="element-full-v",
        audio_element_ids={},
        name="Full",
    )
    state = _execute(project, _operation_for(long_plan, "place"))

    overwrite = _plan(
        clip_id="clip-over", video_element_id="element-over-v", at=Time.zero()
    )
    overwritten = execute(
        state,
        OverwriteClipsEdit(
            components=overwrite.components,
            clip_id="clip-over",
            name="Over",
            track_id="track-1",
            at=Time.zero(),
            primary_element_id=overwrite.primary_element_id,
        ),
        entry_id="entry-2",
        prepare_id="prepare-2",
    )
    assert not hasattr(overwritten, "status")
    residue = overwritten.project.timeline.get_clip("clip-full")
    assert residue.timeline_range.start == _ALIGNED
    video = residue.video_elements[0]
    # Residue source mapping advances by exactly the overwritten program span.
    assert video.source_range.start == _ALIGNED
    assert video.source_range.duration == Time.seconds(40) - _ALIGNED


# ---------------------------------------------------------------------------
# Negative cases stay structured rejections with zero residue
# ---------------------------------------------------------------------------


def test_too_short_derived_window_reports_source_range_unavailable() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            common_range=TimeRange(_VIDEO_OFFSET, Time(1, 60))
        ),
        session=_session(),
        tracks=(TargetTrackView("track-1", TrackKind.MEDIA, 0, False, "M1"),),
        target_track_id="track-1",
        at=Time.zero(),
    )
    assert evaluation.plan is None
    assert evaluation.has_blocker
    assert (
        evaluation.blockers[0].code
        is TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
    )


def test_explicit_non_aligned_range_is_still_rejected_without_residue() -> None:
    plan = resolve_placement_plan(
        session=_session(),
        asset=_make_project().get_asset("asset-1"),
        availability=_availability(
            common_range=TimeRange(_VIDEO_OFFSET, Time.seconds(10)),
            source_range=TimeRange(_VIDEO_OFFSET, _WINDOW),
        ),
        range_session=SourceRangeSession(),
        at=Time.zero(),
        track_id="track-1",
        clip_id="clip-1",
        video_element_id="element-v",
        audio_element_ids={},
        name="Shot",
    )
    state = fresh_state(_make_project(), session_id=_SESSION_ID)
    before = create_project_semantic_snapshot(state.project)
    result = execute(
        state,
        PlaceClipsEdit(
            components=plan.components,
            clip_id=plan.clip_id,
            name=plan.name,
            track_id=plan.track_id,
            at=plan.at,
            primary_element_id=plan.primary_element_id,
        ),
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert not isinstance(result, type(state))
    assert result.status is _HARNESS_STATUS.REJECTED
    assert (
        dict(result.error.details.items)["core_code"]
        == ErrorCode.FRAME_MISALIGNED.value
    )
    assert create_project_semantic_snapshot(state.project) == before
    assert state.history.entries == ()


def test_out_of_bounds_explicit_range_is_rejected() -> None:
    plan = resolve_placement_plan(
        session=_session(),
        asset=_make_project().get_asset("asset-1"),
        availability=_availability(
            common_range=TimeRange(_VIDEO_OFFSET, Time.seconds(10)),
            source_range=TimeRange(_VIDEO_OFFSET, Time.seconds(100)),
        ),
        range_session=SourceRangeSession(),
        at=Time.zero(),
        track_id="track-1",
        clip_id="clip-1",
        video_element_id="element-v",
        audio_element_ids={},
        name="Shot",
    )
    state = fresh_state(_make_project(), session_id=_SESSION_ID)
    before = create_project_semantic_snapshot(state.project)
    result = execute(
        state,
        PlaceClipsEdit(
            components=plan.components,
            clip_id=plan.clip_id,
            name=plan.name,
            track_id=plan.track_id,
            at=plan.at,
            primary_element_id=plan.primary_element_id,
        ),
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert not isinstance(result, type(state))
    assert result.status is _HARNESS_STATUS.REJECTED
    assert (
        dict(result.error.details.items)["core_code"]
        == ErrorCode.SOURCE_OUT_OF_BOUNDS.value
    )
    assert create_project_semantic_snapshot(state.project) == before
    assert state.history.entries == ()


# ---------------------------------------------------------------------------
# Undo/Redo and official session persistence
# ---------------------------------------------------------------------------


def test_undo_redo_restore_the_aligned_range_exactly() -> None:
    plan = _plan()
    state = _execute(_make_project(), _operation_for(plan, "place"))
    after = create_project_semantic_snapshot(state.project)
    undone = undo(state, prepare_id="prepare-2")
    assert isinstance(undone, type(state))
    assert undone.project.timeline.clips == ()
    redone = redo(undone, prepare_id="prepare-3")
    assert create_project_semantic_snapshot(redone.project) == after


def test_official_session_dirty_undo_and_save_reopen(tmp_path: Path) -> None:
    session = _stage_project_session(
        _StageProjectSessionRequest(
            operation_id="operation-1",
            session_id="session-1",
            project=_make_project(),
            semantic_snapshot=create_project_semantic_snapshot(_make_project()),
            source_kind=DocumentSourceKind.CANONICAL,
            source_schema=PROJECT_JSON_SCHEMA,
            path=(tmp_path / "boundary.movix").resolve(),
            saved_baseline=create_project_semantic_snapshot(_make_project()),
        )
    ).session
    assert session.observe().state.is_dirty is False

    plan = _plan()
    placed = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(
                PlaceClipsEdit(
                    components=plan.components,
                    clip_id=plan.clip_id,
                    name=plan.name,
                    track_id=plan.track_id,
                    at=plan.at,
                    primary_element_id=plan.primary_element_id,
                ),
            ),
            name="Place Clip",
        )
    )
    assert placed.status is ProjectEditStatus.COMMITTED
    assert session.observe().state.is_dirty is True
    clip = session.observe().project.timeline.get_clip("clip-1")
    assert clip.timeline_range == TimeRange(Time.zero(), _ALIGNED)

    undone = session.editing.undo(expected=session.editing.observe().version)
    assert undone.status is ProjectEditStatus.COMMITTED
    assert session.observe().state.is_dirty is False

    # Save/Reopen through the codec keeps the exact aligned values.
    import os

    from movix.core._project_codec import project_from_bytes, project_to_bytes
    from movix.core._media_locator_codec import ProjectDocumentContext
    from movix.core._media_target import MediaPathFlavor

    redone = session.editing.redo(expected=session.editing.observe().version)
    assert redone.status is ProjectEditStatus.COMMITTED
    target = (tmp_path / "saved.movix").resolve()
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(flavor, str(target).replace("\\", "/"))
    encoded = project_to_bytes(
        session.observe().project,
        target_context=context,
    )
    restored = project_from_bytes(encoded, source_context=context)
    restored_clip = restored.timeline.get_clip("clip-1")
    assert restored_clip.timeline_range == TimeRange(Time.zero(), _ALIGNED)
    assert restored_clip.video_elements[0].source_range == TimeRange(
        Time.zero(), _ALIGNED
    )


# ---------------------------------------------------------------------------
# Source-command payload and three-point record integration
# ---------------------------------------------------------------------------


def test_source_placement_request_freezes_the_aligned_components() -> None:
    from movix.app.placement import plan_source_placement_request

    request = plan_source_placement_request(
        session=_session(audios=("stream-a1", "stream-a2")),
        asset=_make_project().get_asset("asset-1"),
        availability=_availability(
            common_range=_common((_VIDEO_OFFSET, _A1_OFFSET, _A2_OFFSET)),
            audios=("stream-a1", "stream-a2"),
        ),
        range_session=SourceRangeSession(),
        at=Time.seconds(100),
    )
    assert request.track_id == "track-1"
    assert [item.kind for item in request.components] == [
        ElementKind.VIDEO,
        ElementKind.AUDIO,
        ElementKind.AUDIO,
    ]
    # Every component consumes the same resolved window; the plan never copies
    # an unaligned default over an explicit per-stream In/Out.
    resolved = TimeRange(_A2_OFFSET, _ALIGNED)
    assert all(item.asset_range == resolved for item in request.components)
    assert request.components[0].asset_range.duration == _ALIGNED


def test_three_point_record_derivation_uses_the_aligned_default() -> None:
    from movix.app.record_range import RecordRange, plan_record_points

    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-1",
        stream_id="stream-v",
    )
    evaluation = _evaluate(
        session,
        _availability(common_range=_common((_VIDEO_OFFSET,))),
    )
    assert evaluation.effective_range == TimeRange(_VIDEO_OFFSET, _ALIGNED)

    plan = plan_record_points(
        source_range=evaluation.effective_range,
        record_range=RecordRange(in_time=Time.seconds(100)),
        playhead=Time.zero(),
        edit_rate=_EDIT_RATE,
    )
    assert plan.is_ready
    assert plan.derived is True
    assert plan.record_time == Time.seconds(100)
    # Missing Record Out = Record In + the aligned source duration, on the grid.
    assert plan.record_range == TimeRange(Time.seconds(100), _ALIGNED)


def test_audio_only_placement_keeps_the_exact_non_aligned_duration() -> None:
    """Audio-only placements keep continuous exact time (no edit-grid floor)."""

    project = _make_project()
    plan = resolve_placement_plan(
        session=_session(videos=False, audios=("stream-a1",)),
        asset=project.get_asset("asset-1"),
        availability=_availability(
            videos=(),
            audios=("stream-a1",),
            common_range=TimeRange(_A1_OFFSET, _WINDOW),
        ),
        range_session=SourceRangeSession(),
        at=Time.zero(),
        track_id="track-1",
        clip_id="clip-audio",
        video_element_id=None,
        audio_element_ids={"stream-a1": "element-a1"},
        name="Audio",
    )
    assert [component.kind for component in plan.components] == [
        ElementKind.AUDIO
    ]
    # The window is not floored: the container end stays exact rational time.
    assert plan.components[0].asset_range == TimeRange(_A1_OFFSET, _WINDOW)
    state = _execute(
        project,
        PlaceClipsEdit(
            components=plan.components,
            clip_id=plan.clip_id,
            name=plan.name,
            track_id=plan.track_id,
            at=plan.at,
            primary_element_id=plan.primary_element_id,
        ),
    )
    clip = state.project.timeline.get_clip("clip-audio")
    assert clip.timeline_range == TimeRange(Time.zero(), _WINDOW)
    audio = clip.audio_elements[0]
    assert audio.source_range == TimeRange(Time.zero(), _WINDOW)
    assert audio.conform is ConformPolicy.NONE
