"""App-level tests for Media Panel drop identity and placement planning.

Covers the direct-manipulation placement rules: ``TE-REQ-021A``,
``TE-REQ-046``-``TE-REQ-051`` and ``MA-SC-026``.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    InsertCommandPayload,
    MediaDragIdentity,
    MediaDropNewTrack,
    OpenWorkspaceProjectRequest,
    PatchComponent,
    PlaceCommandPayload,
    SourceAvailability,
    SourceComponent,
    TargetPatchBlockerCode,
    TargetPatchSession,
    TargetTrackView,
    TimelineEditCoordinator,
    TrackTargetState,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    media_drag_identity,
    place_payload_from_drop_plan,
    resolve_media_drop_plan,
    target_track_views,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    target_project_to_v04_bytes,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(name: str = "Drop App Project") -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")

    project.add_asset(
        asset_id="asset-1",
        name="Media Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/app.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                frame_rate=FrameRate(30, 1),
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    return project


def _tracks() -> tuple[TargetTrackView, ...]:
    return (
        TargetTrackView("track-v1", TrackKind.VIDEO, 0, False, "V1"),
        TargetTrackView("track-a1", TrackKind.AUDIO, 1, False, "A1"),
    )


def _availability(
    *,
    components: tuple[SourceComponent, ...],
    common_range: TimeRange | None = None,
    source_range: TimeRange | None = None,
    stream_ranges: tuple[tuple[str, TimeRange], ...] = (),
) -> SourceAvailability:
    return SourceAvailability(
        asset_id="asset-1",
        components=components,
        common_range=common_range,
        source_range=source_range,
        stream_ranges=stream_ranges,
    )


_AV_COMPONENTS = (
    SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
    SourceComponent(PatchComponent.AUDIO, ("audio-0",), None, True),
)
_AV_RANGE = TimeRange(Time.zero(), Time.seconds(10))
_AV_STREAM_RANGES = (
    ("video-0", _AV_RANGE),
    ("audio-0", _AV_RANGE),
)


def test_media_drag_identity_reads_confirmed_components() -> None:
    project = _make_project()
    identity = media_drag_identity(project, "asset-1", tab_id="tab-1")
    assert identity == MediaDragIdentity(
        tab_id="tab-1",
        asset_id="asset-1",
        label="Media Asset",
        has_video=True,
        has_audio=True,
        duration=Time.seconds(10),
    )
    assert media_drag_identity(project, "missing", tab_id="tab-1") is None


def _linked_video_tracks(
    linked_audio_track_id: str = "track-a2",
) -> tuple[TargetTrackView, ...]:
    """V1 with a real linked Audio companion plus an unrelated A1/A2."""

    return (
        TargetTrackView(
            "track-v1",
            TrackKind.VIDEO,
            0,
            False,
            "V1",
            (linked_audio_track_id,),
        ),
        TargetTrackView("track-a1", TrackKind.AUDIO, 1, False, "A1"),
        TargetTrackView("track-a2", TrackKind.AUDIO, 2, False, "A2"),
    )


def test_drop_on_an_empty_video_track_creates_the_audio_companion() -> None:
    """``TE-REQ-125``: no linked Clip means a new Audio companion Track."""

    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(2),
    )
    assert evaluation.is_ready
    plan = evaluation.plan
    assert plan is not None
    assert plan.video_track_id == "track-v1"
    assert plan.video_stream_id == "video-0"
    # V1 has no linked Clip, so the Audio companion is created instead of
    # guessing the single existing A1.
    assert plan.audio_track_id not in (None, "track-a1")
    assert plan.audio_stream_id == "audio-0"
    assert [track.kind for track in plan.new_tracks] == [TrackKind.AUDIO]
    assert plan.new_tracks[0].track_id == plan.audio_track_id
    assert plan.at == Time.seconds(2)
    assert plan.source_range == _AV_RANGE
    payload = place_payload_from_drop_plan(plan)
    assert isinstance(payload, PlaceCommandPayload)
    assert payload.at == Time.seconds(2)
    assert payload.source_range == _AV_RANGE
    assert payload.new_tracks == plan.new_tracks


def test_drop_on_a_linked_video_track_reuses_its_audio_companion() -> None:
    """``TE-REQ-125``: the real link on V1 wins over an unrelated A1/A2."""
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_linked_video_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.audio_track_id == "track-a2"
    assert evaluation.plan.new_tracks == ()


def _insert_linked_pair(
    project: Project,
    *,
    at: int,
    video_track_id: str,
    audio_track_id: str,
    video_clip_id: str,
    audio_clip_id: str,
    link_id: str,
) -> None:
    project.edit_timeline(project.timeline.id).insert_clips(
        at=Time.seconds(at),
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
        video_track_id=video_track_id,
        video_stream_id="video-0",
        audio_track_id=audio_track_id,
        audio_stream_id="audio-0",
        video_clip_id=video_clip_id,
        audio_clip_id=audio_clip_id,
        link_id=link_id,
    )


def test_target_track_views_project_the_real_linked_companion() -> None:
    """``TE-REQ-125``: the app, not Qt, owns the linked-companion projection."""

    project = _make_project()
    project.edit_timeline(project.timeline.id).add_track(
        name="A2", kind=TrackKind.AUDIO, track_id="track-a2"
    )
    _insert_linked_pair(
        project,
        at=0,
        video_track_id="track-v1",
        audio_track_id="track-a2",
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
    )
    _insert_linked_pair(
        project,
        at=5,
        video_track_id="track-v1",
        audio_track_id="track-a2",
        video_clip_id="clip-v2",
        audio_clip_id="clip-a2",
        link_id="link-2",
    )

    views = {view.track_id: view for view in target_track_views(project)}
    # Several linked Clips on the same companion collapse to one real Track.
    assert views["track-v1"].linked_audio_track_ids == ("track-a2",)
    # Unlinked Audio Tracks never claim a relation.
    assert views["track-a1"].linked_audio_track_ids == ()
    assert views["track-a2"].linked_audio_track_ids == ()


def test_target_track_views_report_scattered_companions() -> None:
    """``TE-REQ-125``: companions on two Audio Tracks stay distinguishable."""

    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2")
    _insert_linked_pair(
        project,
        at=0,
        video_track_id="track-v1",
        audio_track_id="track-a1",
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
    )
    _insert_linked_pair(
        project,
        at=5,
        video_track_id="track-v1",
        audio_track_id="track-a2",
        video_clip_id="clip-v2",
        audio_clip_id="clip-a2",
        link_id="link-2",
    )

    views = {view.track_id: view for view in target_track_views(project)}
    assert set(views["track-v1"].linked_audio_track_ids) == {
        "track-a1",
        "track-a2",
    }


def test_drop_lane_decides_the_directly_placed_component() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-a1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.audio_track_id == "track-a1"
    assert evaluation.plan.video_track_id == "track-v1"


def test_video_only_drop_uses_the_lane_target() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("video-0", _AV_RANGE),),
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.video_track_id == "track-v1"
    assert evaluation.plan.audio_track_id is None


def test_incompatible_lane_is_blocked() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("video-0", _AV_RANGE),),
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-a1",
        at=Time.seconds(1),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE)


def test_ambiguous_multi_stream_never_guesses() -> None:
    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(
                    PatchComponent.VIDEO,
                    ("video-0", "video-1"),
                    None,
                    True,
                ),
            ),
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.STREAM_AMBIGUOUS)


def test_explicit_disabled_patch_excludes_a_component() -> None:
    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.audio_track_id is None


def test_scattered_linked_companions_create_a_new_audio_track() -> None:
    """``TE-REQ-125``: companions on several Audio Tracks never pick one."""

    session = TargetPatchSession()
    tracks = (
        TargetTrackView(
            "track-v1",
            TrackKind.VIDEO,
            0,
            False,
            "V1",
            ("track-a1", "track-a2"),
        ),
        TargetTrackView("track-a1", TrackKind.AUDIO, 1, False, "A1"),
        TargetTrackView("track-a2", TrackKind.AUDIO, 2, False, "A2"),
    )
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=tracks,
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.audio_track_id not in (None, "track-a1", "track-a2")
    assert [track.kind for track in evaluation.plan.new_tracks] == [TrackKind.AUDIO]


def test_explicit_audio_patch_target_wins_over_the_linked_companion() -> None:
    """``TE-REQ-125``: a user-declared Audio target is respected exactly."""

    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-v1",
        stream_id="video-0",
    )
    session.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-a1",
        stream_id="audio-0",
    )
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_linked_video_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.audio_track_id == "track-a1"
    assert evaluation.plan.new_tracks == ()


def test_explicit_audio_patch_target_must_exist_and_be_unlocked() -> None:
    """``TE-REQ-125``: a bad explicit target rejects; it never creates a Track."""

    missing = TargetPatchSession()
    missing.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-v1",
        stream_id="video-0",
    )
    missing.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-gone",
        stream_id="audio-0",
    )
    gone = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=missing,
        tracks=_linked_video_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert not gone.is_ready
    assert gone.has_blocker(TargetPatchBlockerCode.TARGET_NOT_FOUND)

    tracks = (
        TargetTrackView("track-v1", TrackKind.VIDEO, 0, False, "V1"),
        TargetTrackView("track-a1", TrackKind.AUDIO, 1, True, "A1"),
    )
    locked = TargetPatchSession()
    locked.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-v1",
        stream_id="video-0",
    )
    locked.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-a1",
        stream_id="audio-0",
    )
    locked_eval = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=locked,
        tracks=tracks,
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert not locked_eval.is_ready
    assert locked_eval.has_blocker(TargetPatchBlockerCode.TARGET_LOCKED)


def test_locked_linked_companion_blocks_without_createing_a_track() -> None:
    """``TE-REQ-125``: a locked unique companion rejects, never routes around it."""

    session = TargetPatchSession()
    tracks = (
        TargetTrackView(
            "track-v1",
            TrackKind.VIDEO,
            0,
            False,
            "V1",
            ("track-a2",),
        ),
        TargetTrackView("track-a1", TrackKind.AUDIO, 1, False, "A1"),
        TargetTrackView("track-a2", TrackKind.AUDIO, 2, True, "A2"),
    )
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=tracks,
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.TARGET_LOCKED)


def test_linked_asset_on_an_audio_lane_keeps_the_unique_video_rule() -> None:
    """``TE-REQ-114``: the Audio lane companion rule is unchanged."""

    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=(
            TargetTrackView("track-v1", TrackKind.VIDEO, 0, False, "V1"),
            TargetTrackView("track-v2", TrackKind.VIDEO, 1, False, "V2"),
            TargetTrackView("track-a1", TrackKind.AUDIO, 2, False, "A1"),
        ),
        target_track_id="track-a1",
        at=Time.seconds(1),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.PATCH_TARGET_MISSING)


def test_locked_video_lane_is_blocked() -> None:
    session = TargetPatchSession()
    locked_tracks = (
        TargetTrackView("track-v1", TrackKind.VIDEO, 0, True, "V1"),
        TargetTrackView("track-a1", TrackKind.AUDIO, 1, False, "A1"),
    )
    locked = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=locked_tracks,
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert locked.has_blocker(TargetPatchBlockerCode.TARGET_LOCKED)


def test_explicit_range_and_missing_range() -> None:
    session = TargetPatchSession()
    explicit = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(4),
    )
    assert explicit.is_ready and explicit.plan is not None
    assert explicit.plan.source_range == TimeRange(Time.seconds(1), Time.seconds(2))

    missing = resolve_media_drop_plan(
        availability=_availability(components=_AV_COMPONENTS),
        session=session,
        tracks=_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(4),
    )
    assert missing.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)


def test_unready_component_is_blocked() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.VIDEO, ("video-0",), None, False),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("video-0", _AV_RANGE),),
        ),
        session=session,
        tracks=_tracks(),
        target_track_id="track-v1",
        at=Time.seconds(1),
    )
    assert evaluation.has_blocker(TargetPatchBlockerCode.SOURCE_NOT_READY)


def test_resolver_rejects_invalid_arguments() -> None:
    session = TargetPatchSession()
    with pytest.raises(TypeError):
        resolve_media_drop_plan(
            availability="nope",
            session=session,
            tracks=_tracks(),
            target_track_id="track-v1",
            at=Time.seconds(1),
        )
    with pytest.raises(TypeError):
        resolve_media_drop_plan(
            availability=_availability(
                components=_AV_COMPONENTS,
                common_range=_AV_RANGE,
                stream_ranges=_AV_STREAM_RANGES,
            ),
            session=session,
            tracks=_tracks(),
            target_track_id="track-v1",
            at="1s",
        )


def test_router_place_command_places_linked_pair(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project = _make_project("Place Router")
    import os

    context = ProjectDocumentContext(
        (
            MediaPathFlavor.WINDOWS
            if os.name == "nt"
            else MediaPathFlavor.POSIX
        ),
        str((tmp_path / "place.movix").resolve()).replace("\\", "/"),
    )
    (tmp_path / "place.movix").write_bytes(
        target_project_to_v04_bytes(project, target_context=context)
    )
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "open-place",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            (tmp_path / "place.movix").resolve(),
            initial.origin.captured_workspace_revision,
        ),
    )
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None

    payload = PlaceCommandPayload(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(3),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"place-{uuid4().hex}",
            CommandId.EDIT_PLACE,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    timeline = session.observe().project.timeline
    video_items = timeline.get_track("track-v1").items
    audio_items = timeline.get_track("track-a1").items
    assert len(video_items) == 1 and len(audio_items) == 1
    assert video_items[0].timeline_range == TimeRange(Time.seconds(3), Time.seconds(2))
    assert timeline.find_av_clip_link_for_clip(video_items[0].id) is not None
    assert session.observe().editing.history.entry_count == 1


def test_coordinator_place_collision_is_rejected_atomically() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    first = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(1),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    assert first.status.value == "committed"
    items_before = tuple(
        item.id for item in session.observe().project.timeline.get_track("track-v1").items
    )
    second = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(1),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    assert second.status.value == "rejected"
    items_after = tuple(
        item.id for item in session.observe().project.timeline.get_track("track-v1").items
    )
    assert items_before == items_after
    assert session.observe().editing.history.entry_count == 1


def test_coordinator_place_is_frame_aligned_and_undoable() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        at=Time(1, 40),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status.value == "rejected"

    committed = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        at=Time.seconds(2),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert committed.status.value == "committed"
    assert len(session.observe().project.timeline.get_track("track-v1").items) == 1


# --- TE-REQ-052A empty-Timeline direct placement -----------------------------


def _empty_timeline_project(name: str = "Empty Timeline Drop") -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Media Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/app.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                frame_rate=FrameRate(30, 1),
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    return project


def test_empty_timeline_plan_creates_the_required_tracks() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=(),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert [track.kind for track in plan.new_tracks] == [
        TrackKind.VIDEO,
        TrackKind.AUDIO,
    ]
    assert [track.name for track in plan.new_tracks] == ["", ""]
    assert plan.video_track_id == plan.new_tracks[0].track_id
    assert plan.audio_track_id == plan.new_tracks[1].track_id
    assert plan.video_stream_id == "video-0"
    assert plan.audio_stream_id == "audio-0"


def test_empty_timeline_video_only_creates_only_a_video_track() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("video-0", _AV_RANGE),),
        ),
        session=session,
        tracks=(),
        target_track_id=None,
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert [track.kind for track in plan.new_tracks] == [TrackKind.VIDEO]
    assert plan.audio_track_id is None
    assert plan.audio_stream_id is None


def test_empty_timeline_audio_only_creates_only_an_audio_track() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.AUDIO, ("audio-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("audio-0", _AV_RANGE),),
        ),
        session=session,
        tracks=(),
        target_track_id=None,
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert [track.kind for track in plan.new_tracks] == [TrackKind.AUDIO]
    assert plan.video_track_id is None
    assert plan.video_stream_id is None


def test_empty_timeline_never_ignores_an_explicitly_disabled_component() -> None:
    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=(),
        target_track_id=None,
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [track.kind for track in evaluation.plan.new_tracks] == [
        TrackKind.VIDEO
    ]


def test_new_track_canvas_creates_only_the_video_track_per_fresh_pair() -> None:
    """``TE-REQ-118``: linked A/V without a declared target makes a companion."""

    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_tracks(),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert plan.at == Time.seconds(2)
    assert [track.kind for track in plan.new_tracks] == [
        TrackKind.VIDEO,
        TrackKind.AUDIO,
    ]
    assert plan.video_track_id == plan.new_tracks[0].track_id
    assert plan.audio_track_id == plan.new_tracks[1].track_id
    assert plan.audio_track_id != "track-a1"


def test_new_track_canvas_reuses_a_declared_audio_patch_target() -> None:
    """``TE-REQ-118``: an explicit Audio target is used exactly and validated."""

    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.enable_patch("asset-1", PatchComponent.AUDIO, "track-a1")
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_tracks(),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert [track.kind for track in plan.new_tracks] == [TrackKind.VIDEO]
    assert plan.audio_track_id == "track-a1"
    assert plan.video_track_id == plan.new_tracks[0].track_id
    assert plan.audio_stream_id == "audio-0"


def test_new_track_canvas_rejects_a_locked_declared_audio_target() -> None:
    """A locked explicit companion is rejected as a whole, never re-targeted."""

    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.enable_patch("asset-1", PatchComponent.AUDIO, "track-a1")
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=(
            TargetTrackView("track-v1", TrackKind.VIDEO, 0, False, "V1"),
            TargetTrackView("track-a1", TrackKind.AUDIO, 1, True, "A1"),
        ),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.TARGET_LOCKED)


def test_new_track_canvas_never_re_enables_a_disabled_component() -> None:
    """``TE-REQ-021A`` still wins: a disabled Audio component is not created."""

    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=session,
        tracks=_tracks(),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [track.kind for track in evaluation.plan.new_tracks] == [
        TrackKind.VIDEO
    ]
    assert evaluation.plan.audio_track_id is None


def test_empty_timeline_requires_a_provable_source_range() -> None:
    session = TargetPatchSession()
    evaluation = resolve_media_drop_plan(
        availability=_availability(components=_AV_COMPONENTS),
        session=session,
        tracks=(),
        target_track_id=None,
        at=Time.seconds(1),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)


def test_media_drag_identity_reflects_patch_participation() -> None:
    project = _make_project()
    session = TargetPatchSession()
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=session,
    )
    assert identity is not None
    assert identity.video_enabled is True and identity.audio_enabled is True

    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    changed = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=session,
    )
    assert changed is not None
    assert changed.video_enabled is True and changed.audio_enabled is False


def test_coordinator_empty_timeline_place_is_one_undoable_transaction() -> None:
    project = _empty_timeline_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    plan = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=(),
        target_track_id=None,
        at=Time.seconds(2),
    ).plan
    assert plan is not None

    result = coordinator.place(
        asset_id=plan.asset_id,
        source_range=plan.source_range,
        at=plan.at,
        video_track_id=plan.video_track_id,
        video_stream_id=plan.video_stream_id,
        audio_track_id=plan.audio_track_id,
        audio_stream_id=plan.audio_stream_id,
        new_tracks=plan.new_tracks,
    )
    assert result.status.value == "committed"
    state = session.observe()
    assert state.editing.history.entry_count == 1
    timeline = state.project.timeline
    assert [track.name for track in timeline.tracks] == ["V1", "A1"]
    video_clip = timeline.tracks[0].items[0]
    assert video_clip.timeline_range.start == Time.seconds(2)
    assert timeline.find_av_clip_link_for_clip(video_clip.id) is not None
    clip_ids = {item.id for track in timeline.tracks for item in track.items}

    session.editing.undo(expected=session.observe().editing.version)
    assert tuple(session.observe().project.timeline.tracks) == ()
    assert session.observe().editing.history.entry_count == 1

    session.editing.redo(expected=session.observe().editing.version)
    restored = session.observe().project.timeline
    assert [track.name for track in restored.tracks] == ["V1", "A1"]
    assert {item.id for track in restored.tracks for item in track.items} == clip_ids
    assert restored.find_av_clip_link_for_clip(next(iter(clip_ids))) is not None


def test_new_track_canvas_place_is_one_atomic_undoable_entry() -> None:
    """``TE-REQ-115``--``TE-REQ-119``: a secondary Track is one transaction."""

    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = session.observe()
    before_track_ids = tuple(
        track.id for track in before.project.timeline.tracks
    )
    assert before.project.sequence.main_video_track_id is None

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(2),
        video_track_id="track-new",
        video_stream_id="video-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new", kind=TrackKind.VIDEO),
        ),
    )

    assert result.status.value == "committed"
    after = session.observe()
    assert after.editing.history.entry_count == 1
    timeline = after.project.timeline
    # The new secondary Track is inserted by the existing Track Add same-kind
    # default order (right after the last Video Track) and named by the
    # existing Track Add default rule; the previous Tracks and the (unset)
    # main-Track identity are untouched.
    assert tuple(track.id for track in timeline.tracks) == (
        "track-v1",
        "track-new",
        "track-a1",
    )
    assert [track.name for track in timeline.tracks] == ["V1", "V2", "A1"]
    assert after.project.sequence.main_video_track_id is None
    placed = timeline.get_track("track-new").items[0]
    assert placed.timeline_range.start == Time.seconds(2)
    assert timeline.get_track("track-v1").items == ()

    session.editing.undo(expected=session.observe().editing.version)
    undone = session.observe().project.timeline
    assert tuple(track.id for track in undone.tracks) == before_track_ids
    session.editing.redo(expected=session.observe().editing.version)
    assert [track.id for track in session.observe().project.timeline.tracks] == [
        "track-v1",
        "track-new",
        "track-a1",
    ]


def test_new_tracks_are_rejected_when_the_direct_component_is_existing() -> None:
    """The new-Track canvas must place its direct component on a created Track."""

    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = session.observe()
    before_track_ids = tuple(
        track.id for track in before.project.timeline.tracks
    )

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(2),
        video_track_id="track-v1",
        video_stream_id="video-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new", kind=TrackKind.VIDEO),
        ),
    )

    assert result.status.value == "rejected"
    assert result.error is not None
    assert result.error.code.value == "invalid_request"
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.editing.version == before.editing.version
    assert after.state.is_dirty == before.state.is_dirty
    assert tuple(
        track.id for track in after.project.timeline.tracks
    ) == before_track_ids
    assert len(after.project.timeline.get_track("track-v1").items) == 0


def test_new_tracks_are_rejected_for_a_created_but_unused_companion() -> None:
    """``TE-REQ-126``: an unused created Track is never silently dropped."""

    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = session.observe()

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(2),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new-a", kind=TrackKind.AUDIO),
        ),
    )

    assert result.status.value == "rejected"
    after = session.observe()
    assert after.editing.history.entry_count == 0
    assert after.editing.version == before.editing.version
    assert "track-new-a" not in [
        track.id for track in after.project.timeline.tracks
    ]


def test_existing_video_lane_may_create_only_its_audio_companion() -> None:
    """``TE-REQ-126``: one transaction adds the companion Track and both Clips."""

    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = session.observe()
    before_track_ids = tuple(
        track.id for track in before.project.timeline.tracks
    )

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(2),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-new-a",
        audio_stream_id="audio-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new-a", kind=TrackKind.AUDIO),
        ),
    )

    assert result.status.value == "committed"
    after = session.observe()
    assert after.editing.history.entry_count == 1
    timeline = after.project.timeline
    assert tuple(track.id for track in timeline.tracks) == (
        "track-v1",
        "track-a1",
        "track-new-a",
    )
    video_items = timeline.get_track("track-v1").items
    audio_items = timeline.get_track("track-new-a").items
    assert len(video_items) == 1 and len(audio_items) == 1
    assert video_items[0].timeline_range == audio_items[0].timeline_range
    assert timeline.find_av_clip_link_for_clip(video_items[0].id) is not None

    session.editing.undo(expected=session.observe().editing.version)
    undone = session.observe().project.timeline
    assert tuple(track.id for track in undone.tracks) == before_track_ids
    assert undone.get_track("track-v1").items == ()


def test_media_drag_identity_uses_the_app_effective_range_and_participation() -> None:
    project = _make_project()
    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    explicit = TimeRange(Time.seconds(2), Time.seconds(3))
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=session,
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            source_range=explicit,
            stream_ranges=_AV_STREAM_RANGES,
        ),
    )
    assert identity is not None
    assert identity.audio_enabled is False
    assert identity.video_enabled is True
    assert identity.effective_range == explicit
    assert identity.duration == explicit.duration
    assert identity.drop_blocker is None


def test_media_drag_identity_reports_an_unprovable_range() -> None:
    project = _make_project()
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(components=_AV_COMPONENTS),
    )
    assert identity is not None
    assert identity.effective_range is None
    assert identity.duration is None
    assert identity.drop_blocker is TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
    # Without an app-projected Track set the ghost must not guess a lane blocker.
    assert identity.video_lane_blocker is None
    assert identity.audio_lane_blocker is None


def test_drag_identity_lane_blockers_report_an_unprovable_range() -> None:
    """An unprovable range blocks every lane even with compatible Tracks."""

    project = _make_project()
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(components=_AV_COMPONENTS),
        tracks=_tracks(),
    )
    assert identity is not None
    assert identity.video_lane_blocker is TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
    assert identity.audio_lane_blocker is TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE


def test_drag_identity_lane_blockers_allow_only_participating_kinds() -> None:
    """A video-only drag must preview the video lane and block the audio lane."""

    project = _make_project()
    session = TargetPatchSession()
    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=session,
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        tracks=_tracks(),
    )
    assert identity is not None
    assert identity.video_enabled is True and identity.audio_enabled is False
    assert identity.video_lane_blocker is None
    assert (
        identity.audio_lane_blocker
        is TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE
    )


def test_drag_identity_creates_a_companion_for_a_video_lane_without_a_link() -> None:
    """``TE-REQ-125``: no linked Clip means the Video lane creates a companion."""

    project = _make_project()
    tracks = (
        TargetTrackView("track-v1", TrackKind.VIDEO, 0, False, "V1"),
        TargetTrackView("track-a1", TrackKind.AUDIO, 1, False, "A1"),
        TargetTrackView("track-a2", TrackKind.AUDIO, 2, False, "A2"),
    )
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        tracks=tracks,
    )
    assert identity is not None
    assert identity.video_lane_blocker is None
    lane = identity.video_lane_companions[0]
    assert lane.video_track_id == "track-v1"
    assert lane.blocker is None
    assert lane.creates_companion is True
    assert lane.companion_track_id is None
    # Dropping on an audio lane keeps the unique video companion rule.
    assert identity.audio_lane_blocker is None
    assert identity.audio_lane_companion_track_id == "track-v1"


def test_drag_identity_reuses_the_linked_companion_per_video_track() -> None:
    """The ghost receives the exact companion Track a linked Video Track reuses."""

    project = _make_project()
    tracks = (
        TargetTrackView(
            "track-v1",
            TrackKind.VIDEO,
            0,
            False,
            "V1",
            ("track-a2",),
        ),
        TargetTrackView("track-v2", TrackKind.VIDEO, 1, False, "V2"),
        TargetTrackView("track-a1", TrackKind.AUDIO, 2, False, "A1"),
        TargetTrackView("track-a2", TrackKind.AUDIO, 3, False, "A2"),
    )
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        tracks=tracks,
    )
    assert identity is not None
    assert identity.video_lane_blocker is None
    by_track = {
        lane.video_track_id: lane for lane in identity.video_lane_companions
    }
    assert by_track["track-v1"].companion_track_id == "track-a2"
    assert by_track["track-v1"].creates_companion is False
    assert by_track["track-v2"].creates_companion is True
    assert identity.audio_lane_companion_track_id is None
    assert identity.audio_lane_blocker is TargetPatchBlockerCode.PATCH_TARGET_MISSING


def test_drag_identity_blocks_only_the_lane_with_a_locked_linked_companion() -> None:
    """A locked derived companion blocks its own Video Track and no other one."""

    project = _make_project()
    tracks = (
        TargetTrackView(
            "track-v1",
            TrackKind.VIDEO,
            0,
            False,
            "V1",
            ("track-a1",),
        ),
        TargetTrackView("track-v2", TrackKind.VIDEO, 1, False, "V2"),
        TargetTrackView("track-a1", TrackKind.AUDIO, 2, True, "A1"),
    )
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        tracks=tracks,
    )
    assert identity is not None
    assert identity.video_lane_blocker is None
    by_track = {
        lane.video_track_id: lane for lane in identity.video_lane_companions
    }
    assert by_track["track-v1"].blocker is TargetPatchBlockerCode.TARGET_LOCKED
    assert by_track["track-v2"].creates_companion is True


def test_drag_identity_no_tracks_has_no_lane_or_companion_projection() -> None:
    """Without an app-projected Track set the ghost must not guess a lane."""

    project = _make_project()
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
    )
    assert identity is not None
    assert identity.video_lane_blocker is None
    assert identity.audio_lane_blocker is None
    assert identity.video_lane_companions == ()
    assert identity.audio_lane_companion_track_id is None


def test_drag_identity_lane_blockers_share_a_participant_blocker() -> None:
    """An ambiguous component blocks every lane, exactly like the resolver."""

    project = _make_project()
    ambiguous = (
        SourceComponent(
            PatchComponent.VIDEO,
            ("video-0", "video-1"),
            None,
            True,
        ),
        SourceComponent(PatchComponent.AUDIO, ("audio-0",), None, True),
    )
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(
            components=ambiguous,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        tracks=_tracks(),
    )
    assert identity is not None
    assert identity.video_lane_blocker is TargetPatchBlockerCode.STREAM_AMBIGUOUS
    assert identity.video_lane_companions == ()
    assert identity.audio_lane_blocker is TargetPatchBlockerCode.STREAM_AMBIGUOUS


def test_resolver_places_a_secondary_video_lane_with_its_linked_companion() -> None:
    """The vertical target lane owns the direct component on a second Track."""

    tracks = (
        TargetTrackView("track-v1", TrackKind.VIDEO, 0, False, "V1"),
        TargetTrackView(
            "track-v2",
            TrackKind.VIDEO,
            1,
            False,
            "V2",
            ("track-a1",),
        ),
        TargetTrackView("track-a1", TrackKind.AUDIO, 2, False, "A1"),
    )
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=tracks,
        target_track_id="track-v2",
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.video_track_id == "track-v2"
    assert evaluation.plan.audio_track_id == "track-a1"
    assert evaluation.plan.new_tracks == ()

def _open_router_project(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
    project: Project,
    tmp_path: Path,
    name: str,
) -> tuple[object, object]:
    """Open one written Project through the real Router document flow."""

    import os

    context = ProjectDocumentContext(
        (
            MediaPathFlavor.WINDOWS
            if os.name == "nt"
            else MediaPathFlavor.POSIX
        ),
        str((tmp_path / f"{name}.movix").resolve()).replace("\\", "/"),
    )
    (tmp_path / f"{name}.movix").write_bytes(
        target_project_to_v04_bytes(project, target_context=context)
    )
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-{name}",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            (tmp_path / f"{name}.movix").resolve(),
            initial.origin.captured_workspace_revision,
        ),
    )
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    return snapshot, target


def test_router_place_command_places_a_new_secondary_track(
    tmp_path: Path,
) -> None:
    """``TE-REQ-115``/``TE-REQ-119``: the app command entry creates the Track."""

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    snapshot, target = _open_router_project(
        workspace,
        router,
        _make_project("Router New Track"),
        tmp_path,
        "router-new-track",
    )

    payload = PlaceCommandPayload(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(3),
        video_track_id="track-new",
        video_stream_id="video-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new", kind=TrackKind.VIDEO),
        ),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"place-new-track-{uuid4().hex}",
            CommandId.EDIT_PLACE,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    state = session.observe()
    assert state.editing.history.entry_count == 1
    timeline = state.project.timeline
    assert [track.id for track in timeline.tracks] == [
        "track-v1",
        "track-new",
        "track-a1",
    ]
    assert state.project.sequence.main_video_track_id is None
    assert timeline.get_track("track-new").items[0].timeline_range.start == (
        Time.seconds(3)
    )
    assert timeline.get_track("track-v1").items == ()


def test_router_insert_command_rejects_a_created_direct_track(
    tmp_path: Path,
) -> None:
    """``TE-REQ-126``: a magnetic Insert only ever creates the Audio companion."""

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    snapshot, target = _open_router_project(
        workspace,
        router,
        _make_project("Router Reject New Track"),
        tmp_path,
        "router-reject-new-track",
    )

    payload = InsertCommandPayload(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        record_time=Time.seconds(3),
        video_track_id="track-new",
        video_stream_id="video-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new", kind=TrackKind.VIDEO),
        ),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"insert-bad-new-track-{uuid4().hex}",
            CommandId.EDIT_INSERT,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.OWNER_ERROR
    assert result.owner_error is not None
    assert result.owner_error.code == "invalid_request"
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    state = session.observe()
    assert state.editing.history.entry_count == 0
    assert "track-new" not in [
        track.id for track in state.project.timeline.tracks
    ]
    assert len(state.project.timeline.get_track("track-v1").items) == 0


def test_place_command_payload_rejects_a_created_track_that_is_not_its_target() -> None:
    """``TE-REQ-119``: the payload guard keeps ``new_tracks`` consistent."""

    with pytest.raises(ValueError):
        PlaceCommandPayload(
            asset_id="asset-1",
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            at=Time.seconds(3),
            video_track_id="track-v1",
            video_stream_id="video-0",
            new_tracks=(
                MediaDropNewTrack(track_id="track-new", kind=TrackKind.VIDEO),
            ),
        )


def test_router_place_command_creates_only_the_audio_companion(
    tmp_path: Path,
) -> None:
    """``TE-REQ-126``: the app command entry creates the Audio companion."""

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    snapshot, target = _open_router_project(
        workspace,
        router,
        _make_project("Router Companion Track"),
        tmp_path,
        "router-companion-track",
    )

    payload = PlaceCommandPayload(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(3),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-new-a",
        audio_stream_id="audio-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new-a", kind=TrackKind.AUDIO),
        ),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"place-companion-{uuid4().hex}",
            CommandId.EDIT_PLACE,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    state = session.observe()
    assert state.editing.history.entry_count == 1
    timeline = state.project.timeline
    assert [track.id for track in timeline.tracks] == [
        "track-v1",
        "track-a1",
        "track-new-a",
    ]
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.get_track("track-new-a").items) == 1
    assert state.project.sequence.main_video_track_id is None


def _subtitle_only_project() -> Project:
    project = _empty_timeline_project("Subtitle Only Drop")
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="S1", kind=TrackKind.SUBTITLE, track_id="sub-1")
    return project


def test_media_drag_identity_reads_timeline_empty_from_the_complete_tracks() -> None:
    empty = media_drag_identity(
        _empty_timeline_project(),
        "asset-1",
        tab_id="tab-1",
    )
    assert empty is not None and empty.timeline_empty is True

    subtitle = media_drag_identity(
        _subtitle_only_project(),
        "asset-1",
        tab_id="tab-1",
    )
    assert subtitle is not None and subtitle.timeline_empty is False


def test_new_track_canvas_creates_a_video_track_on_a_subtitle_only_timeline() -> None:
    """``TE-REQ-115``: any real lane outside the new-Track canvas is still a lane,
    but a subtitle-only Timeline has none, so the blank canvas creates Video."""

    project = _subtitle_only_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = session.observe()
    before_track_ids = tuple(track.id for track in before.project.timeline.tracks)

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(2),
        video_track_id="track-new",
        video_stream_id="video-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new", kind=TrackKind.VIDEO),
        ),
    )

    assert result.status.value == "committed"
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert tuple(track.id for track in after.project.timeline.tracks) == (
        "track-new",
        "sub-1",
    )
    # A new secondary Track never becomes the main video Track.
    assert after.project.sequence.main_video_track_id is None
    assert after.project.timeline.get_track("sub-1").items == ()
    assert (
        after.project.timeline.get_track("track-new").items[0]
        .timeline_range.start
        == Time.seconds(2)
    )


def test_router_place_command_places_a_video_track_on_a_subtitle_only_timeline(
    tmp_path: Path,
) -> None:
    """``TE-REQ-115``: a non-empty Timeline with no compatible lane is still a
    new-Track canvas; the previous ``timeline_not_empty`` blanket limit is
    superseded and only the created direct target is required."""

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    snapshot, target = _open_router_project(
        workspace,
        router,
        _subtitle_only_project(),
        tmp_path,
        "router-subtitle",
    )

    payload = PlaceCommandPayload(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        at=Time.seconds(3),
        video_track_id="track-new",
        video_stream_id="video-0",
        new_tracks=(
            MediaDropNewTrack(track_id="track-new", kind=TrackKind.VIDEO),
        ),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"place-subtitle-{uuid4().hex}",
            CommandId.EDIT_PLACE,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    state = session.observe()
    assert state.editing.history.entry_count == 1
    assert [track.id for track in state.project.timeline.tracks] == [
        "track-new",
        "sub-1",
    ]
    assert state.project.sequence.main_video_track_id is None
    assert state.project.timeline.get_track("sub-1").items == ()
