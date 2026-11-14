"""App-level tests for Media Panel drop identity and placement planning.

Covers the direct-manipulation placement rules for the single composite model
(ADR-0008): one ``MEDIA`` Track hosts one composite ``Clip`` with video and
every selected audio Element. There is no companion Track, no scalar stream
placement and no second ``Project`` model. Product anchors:
``TE-REQ-016``, ``TE-REQ-021A``, ``TE-REQ-046``-``TE-REQ-055`` and
``MA-SC-026``.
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
    OverwriteCommandPayload,
    PatchComponent,
    PlaceCommandPayload,
    SaveWorkspaceProjectRequest,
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
from movix.app.placement import PlacementRequest
from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    ElementKind,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._placement import PlacementComponent
from tests.app.test_track_add_remove import stage_session
from tests.core.support import project_document_context, insert_caption_track, video_baseline_for


def _placement_request(
    *,
    clip_id: str,
    track_id: str,
    source: TimeRange,
    video: bool = True,
    audio_stream_ids: tuple[str, ...] = ("audio-0",),
    offset: Time = Time.zero(),
) -> PlacementRequest:
    """Build one frozen composite placement request for the drop tests."""

    components: list[PlacementComponent] = []
    if video:
        components.append(
            PlacementComponent(
                f"{clip_id}-v",
                "asset-1",
                "video-0",
                ElementKind.VIDEO,
                source,
                presentation_offset=offset,
                stream_duration=Time.seconds(10),
            )
        )
    for index, stream_id in enumerate(audio_stream_ids):
        components.append(
            PlacementComponent(
                f"{clip_id}-a{index}",
                "asset-1",
                stream_id,
                ElementKind.AUDIO,
                source,
                presentation_offset=offset,
                stream_duration=Time.seconds(10),
            )
        )
    if not components:
        raise ValueError("a placement request needs at least one component")
    return PlacementRequest(
        clip_id=clip_id,
        name=clip_id,
        track_id=track_id,
        components=tuple(components),
        primary_element_id=components[0].element_id,
    )


def _make_project(
    name: str = "Drop App Project",
    *,
    tracks: tuple[tuple[str, str], ...] = (
        ("track-m1", "M1"),
        ("track-m2", "M2"),
    ),
    caption_tracks: tuple[tuple[str, str], ...] = (),
    video_rate: FrameRate = FrameRate(30, 1),
    media_duration: Time = Time.seconds(10),
):
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            FrameRate(30, 1),
            ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
        project_id="project-drop",
        sequence_id="sequence-drop",
        timeline_id="timeline-drop",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Media Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/app.mov",
        ),
        expected_media_baseline=video_baseline_for(
            duration=media_duration,
            frame_rate=video_rate,
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=media_duration,
                frame_rate=video_rate,
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=media_duration,
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
            AudioStream(
                id="audio-2",
                duration=media_duration,
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0", "audio-2"),
    )
    editor = project.edit_timeline("timeline-drop")
    for track_id, track_name in tracks:
        editor.add_track(track_id=track_id, name=track_name, kind=TrackKind.MEDIA)
    for track_id, track_name in caption_tracks:
        insert_caption_track(editor, track_id=track_id, name=track_name)
    return project


def _empty_timeline_project(name: str = "Empty Timeline Drop") -> Project:
    return _make_project(name, tracks=())


def _write_project(tmp_path: Path, project: Project, name: str) -> Path:
    """Write one composite Project to disk and return the exact path."""

    import os

    from movix.core._project_codec import project_to_bytes

    path = (tmp_path / f"{name}.movix").resolve()
    context = project_document_context(path)
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _open_written_project(
    router: WorkspaceCommandRouter,
    path: Path,
    name: str,
) -> tuple[object, object]:
    """Open an already-written Project through the real document flow."""

    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-{name}-{uuid4().hex}",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            path,
            initial.origin.captured_workspace_revision,
        ),
    )
    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None
    return snapshot, target


def _open_composite_router_project(
    workspace: Workspace,
    router: WorkspaceCommandRouter,
    project: Project,
    tmp_path: Path,
    name: str,
) -> tuple[object, object]:
    """Open one written composite Project through the real document flow."""

    path = _write_project(tmp_path, project, name)
    return _open_written_project(router, path, name)


def _media_tracks(*track_ids: str) -> tuple[TargetTrackView, ...]:
    return tuple(
        TargetTrackView(track_id, TrackKind.MEDIA, ordinal, False, track_id)
        for ordinal, track_id in enumerate(track_ids)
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
_AV_STREAM_RANGES = (("video-0", _AV_RANGE), ("audio-0", _AV_RANGE))
_MULTI_AUDIO_COMPONENTS = (
    SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
    SourceComponent(PatchComponent.AUDIO, ("audio-0", "audio-2"), None, True),
)
_MULTI_AUDIO_STREAM_RANGES = (
    ("video-0", _AV_RANGE),
    ("audio-0", _AV_RANGE),
    ("audio-2", _AV_RANGE),
)


# ---------------------------------------------------------------------------
# Media drag identity
# ---------------------------------------------------------------------------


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


def test_media_drag_identity_reflects_patch_participation() -> None:
    project = _make_project()
    session = TargetPatchSession()
    identity = media_drag_identity(
        project, "asset-1", tab_id="tab-1", patch=session
    )
    assert identity is not None
    assert identity.video_enabled is True and identity.audio_enabled is True

    session.enable_patch("asset-1", PatchComponent.VIDEO)
    session.disable_patch("asset-1", PatchComponent.AUDIO)
    changed = media_drag_identity(
        project, "asset-1", tab_id="tab-1", patch=session
    )
    assert changed is not None
    assert changed.video_enabled is True and changed.audio_enabled is False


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
    assert identity.effective_range == explicit
    assert identity.drop_blocker is None
    assert identity.audio_enabled is False
    assert identity.timeline_empty is False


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
    assert identity.drop_blocker is TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE


def test_media_drag_identity_shares_a_participant_blocker() -> None:
    project = _make_project()
    identity = media_drag_identity(
        project,
        "asset-1",
        tab_id="tab-1",
        patch=TargetPatchSession(),
        availability=_availability(
            components=(
                SourceComponent(
                    PatchComponent.VIDEO, ("video-0", "video-1"), None, True
                ),
            ),
        ),
    )
    assert identity is not None
    assert identity.drop_blocker is TargetPatchBlockerCode.STREAM_AMBIGUOUS


def test_media_drag_identity_timeline_empty_reads_the_complete_track_list() -> None:
    empty = _empty_timeline_project()
    assert media_drag_identity(empty, "asset-1", tab_id="tab-1").timeline_empty

    with_caption = _make_project(tracks=(), caption_tracks=(("cap-1", "C1"),))
    identity = media_drag_identity(with_caption, "asset-1", tab_id="tab-1")
    assert identity is not None
    assert identity.timeline_empty is False


# ---------------------------------------------------------------------------
# Target track projection and default-target rule
# ---------------------------------------------------------------------------


def test_target_track_views_project_media_and_caption_tracks() -> None:
    project = _make_project(
        tracks=(("track-m1", "M1"),), caption_tracks=(("cap-1", "C1"),)
    )
    views = target_track_views(project)
    assert [(view.track_id, view.kind) for view in views] == [
        ("track-m1", TrackKind.MEDIA),
        ("cap-1", TrackKind.CAPTION),
    ]
    assert all(view.is_main is False for view in views)


def test_track_target_state_is_a_single_media_bucket() -> None:
    state = TrackTargetState()
    assert state.track_ids_for(TrackKind.MEDIA) == ()
    state = state.with_toggled(TrackKind.MEDIA, "m1")
    assert state.is_target("m1")
    with pytest.raises(ValueError):
        state.with_toggled(TrackKind.CAPTION, "c1")


def test_default_target_for_uses_the_single_main_media_track() -> None:
    session = TargetPatchSession()
    main = TargetTrackView("m1", TrackKind.MEDIA, 0, False, "M1", is_main=True)
    other = TargetTrackView("m2", TrackKind.MEDIA, 1, False, "M2")
    assert session.default_target_for(PatchComponent.VIDEO, (main, other)) == "m1"
    # Two Media Tracks without a main identity never pick the first.
    assert session.default_target_for(PatchComponent.VIDEO, (other,)) == "m2"
    no_main = (
        TargetTrackView("m1", TrackKind.MEDIA, 0, False, "M1"),
        TargetTrackView("m2", TrackKind.MEDIA, 1, False, "M2"),
    )
    assert session.default_target_for(PatchComponent.VIDEO, no_main) is None


# ---------------------------------------------------------------------------
# resolve_media_drop_plan: existing Media lane
# ---------------------------------------------------------------------------


def test_drop_on_an_existing_media_lane_places_one_composite_clip() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert plan.track_id == "track-m1"
    assert plan.new_tracks == ()
    assert plan.at == Time.seconds(2)
    assert plan.source_range == _AV_RANGE
    assert plan.request.track_id == "track-m1"
    assert [item.kind for item in plan.request.components] == [
        ElementKind.VIDEO,
        ElementKind.AUDIO,
    ]


def test_drop_lane_is_the_only_target_and_no_companion_is_created() -> None:
    """Even with several Media Tracks, the hovered lane is the target."""

    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1", "track-m2"),
        target_track_id="track-m2",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert evaluation.plan.track_id == "track-m2"
    assert evaluation.plan.new_tracks == ()


def test_video_only_drop_on_a_media_lane() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("video-0", _AV_RANGE),),
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [item.kind for item in evaluation.plan.request.components] == [
        ElementKind.VIDEO
    ]


def test_audio_only_drop_on_a_media_lane() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.AUDIO, ("audio-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("audio-0", _AV_RANGE),),
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [item.kind for item in evaluation.plan.request.components] == [
        ElementKind.AUDIO
    ]


def test_video_plus_ordered_multi_audio_lands_on_one_track() -> None:
    session = TargetPatchSession()
    session.set_audio_selection("asset-1", ("audio-2", "audio-0"))
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_MULTI_AUDIO_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_MULTI_AUDIO_STREAM_RANGES,
        ),
        session=session,
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    request = evaluation.plan.request
    # Video first, then the ordered selection in the Asset's own Stream order.
    assert [item.kind for item in request.components] == [
        ElementKind.VIDEO,
        ElementKind.AUDIO,
        ElementKind.AUDIO,
    ]
    assert [item.stream_id for item in request.components] == [
        "video-0",
        "audio-0",
        "audio-2",
    ]
    assert request.primary_element_id == request.components[0].element_id


def test_invalid_audio_selection_rejects_the_whole_drop() -> None:
    session = TargetPatchSession()
    session.set_audio_selection("asset-1", ("audio-0", "audio-unknown"))
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_MULTI_AUDIO_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_MULTI_AUDIO_STREAM_RANGES,
        ),
        session=session,
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(2),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.COMPONENT_UNAVAILABLE)


def test_caption_lane_is_incompatible() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=(TargetTrackView("cap-1", TrackKind.CAPTION, 0, False, "C1"),),
        target_track_id="cap-1",
        at=Time.seconds(1),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.NO_COMPATIBLE_TARGET)


def test_locked_media_lane_is_rejected() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=(
            TargetTrackView("track-m1", TrackKind.MEDIA, 0, True, "M1"),
        ),
        target_track_id="track-m1",
        at=Time.seconds(2),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.TARGET_LOCKED)


def test_missing_lane_is_rejected() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id="track-missing",
        at=Time.seconds(2),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.TARGET_NOT_FOUND)


def test_ambiguous_multi_stream_never_guesses() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(
                    PatchComponent.VIDEO, ("video-0", "video-1"), None, True
                ),
            ),
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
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
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [item.kind for item in evaluation.plan.request.components] == [
        ElementKind.VIDEO
    ]


def test_unprovable_range_is_rejected() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(components=_AV_COMPONENTS),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(1),
    )
    assert not evaluation.is_ready
    assert evaluation.has_blocker(TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE)


# ---------------------------------------------------------------------------
# resolve_media_drop_plan: empty Timeline and new-Track canvas
# ---------------------------------------------------------------------------


def test_empty_timeline_drop_creates_one_media_track() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=(),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert len(plan.new_tracks) == 1
    created = plan.new_tracks[0]
    assert created.kind is TrackKind.MEDIA
    assert plan.track_id == created.track_id
    assert [item.kind for item in plan.request.components] == [
        ElementKind.VIDEO,
        ElementKind.AUDIO,
    ]


def test_empty_timeline_video_only_creates_one_media_track() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("video-0", _AV_RANGE),),
        ),
        session=TargetPatchSession(),
        tracks=(),
        target_track_id=None,
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [track.kind for track in evaluation.plan.new_tracks] == [
        TrackKind.MEDIA
    ]
    assert [item.kind for item in evaluation.plan.request.components] == [
        ElementKind.VIDEO
    ]


def test_empty_timeline_audio_only_creates_one_media_track() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.AUDIO, ("audio-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("audio-0", _AV_RANGE),),
        ),
        session=TargetPatchSession(),
        tracks=(),
        target_track_id=None,
        at=Time.seconds(1),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [track.kind for track in evaluation.plan.new_tracks] == [
        TrackKind.MEDIA
    ]
    assert [item.kind for item in evaluation.plan.request.components] == [
        ElementKind.AUDIO
    ]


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
    assert [item.kind for item in evaluation.plan.request.components] == [
        ElementKind.VIDEO
    ]


def test_new_track_canvas_creates_one_media_track() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    plan = evaluation.plan
    assert plan.at == Time.seconds(2)
    assert len(plan.new_tracks) == 1
    assert plan.new_tracks[0].kind is TrackKind.MEDIA
    assert plan.track_id == plan.new_tracks[0].track_id
    # The new Track is not the existing lane.
    assert plan.track_id != "track-m1"


def test_new_track_canvas_on_a_caption_only_timeline() -> None:
    evaluation = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=(TargetTrackView("cap-1", TrackKind.CAPTION, 0, False, "C1"),),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert [track.kind for track in evaluation.plan.new_tracks] == [
        TrackKind.MEDIA
    ]


# ---------------------------------------------------------------------------
# Payload shape
# ---------------------------------------------------------------------------


def test_place_payload_reuses_the_frozen_request() -> None:
    plan = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id="track-m1",
        at=Time.seconds(2),
    ).plan
    assert plan is not None
    payload = place_payload_from_drop_plan(plan)
    assert isinstance(payload, PlaceCommandPayload)
    assert payload.at == Time.seconds(2)
    assert payload.request is plan.request
    assert payload.new_tracks == ()


def test_placement_payloads_reject_scalar_fields() -> None:
    source_range = TimeRange(Time.zero(), Time.seconds(2))
    for payload_type, extra in (
        (PlaceCommandPayload, {"at": Time.seconds(1)}),
        (InsertCommandPayload, {"record_time": Time.seconds(1)}),
        (OverwriteCommandPayload, {"record_time": Time.seconds(1)}),
    ):
        with pytest.raises(TypeError):
            payload_type(
                asset_id="asset-1",
                source_range=source_range,
                video_track_id="track-m1",
                video_stream_id="video-0",
                **extra,
            )


def test_payload_requires_a_placement_request() -> None:
    with pytest.raises(TypeError):
        PlaceCommandPayload(at=Time.seconds(1))
    with pytest.raises(TypeError):
        InsertCommandPayload(record_time=Time.seconds(1))
    with pytest.raises(TypeError):
        OverwriteCommandPayload(record_time=Time.seconds(1))


def test_new_track_payload_must_target_the_request_track() -> None:
    request = _placement_request(
        clip_id="clip-1",
        track_id="track-m1",
        source=TimeRange(Time.zero(), Time.seconds(2)),
    )
    with pytest.raises(ValueError):
        PlaceCommandPayload(
            at=Time.seconds(1),
            request=request,
            new_tracks=(MediaDropNewTrack("track-other", TrackKind.MEDIA),),
        )


def test_created_media_drop_track_must_be_media() -> None:
    with pytest.raises(ValueError):
        MediaDropNewTrack("sub-1", TrackKind.CAPTION)


# ---------------------------------------------------------------------------
# Coordinator and Router integration
# ---------------------------------------------------------------------------


def test_coordinator_place_is_frame_aligned_and_undoable() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    rejected = coordinator.place(
        request=_placement_request(
            clip_id="clip-bad",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(1)),
        ),
        at=Time(1, 40),
    )
    assert rejected.status.value == "rejected"

    committed = coordinator.place(
        request=_placement_request(
            clip_id="clip-ok",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(1)),
        ),
        at=Time.seconds(2),
    )
    assert committed.status.value == "committed"
    items = session.observe().project.timeline.get_track("track-m1").items
    assert len(items) == 1
    assert items[0].timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))


def test_coordinator_place_collision_is_rejected_atomically() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    first = coordinator.place(
        request=_placement_request(
            clip_id="clip-first",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(2)),
        ),
        at=Time.seconds(1),
    )
    assert first.status.value == "committed"
    before = tuple(
        item.id
        for item in session.observe().project.timeline.get_track("track-m1").items
    )
    second = coordinator.place(
        request=_placement_request(
            clip_id="clip-second",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(2)),
        ),
        at=Time.seconds(1),
    )
    assert second.status.value == "rejected"
    after = tuple(
        item.id
        for item in session.observe().project.timeline.get_track("track-m1").items
    )
    assert before == after
    assert session.observe().editing.history.entry_count == 1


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
        request=plan.request,
        at=plan.at,
        new_tracks=plan.new_tracks,
    )
    assert result.status.value == "committed"
    state = session.observe()
    assert state.editing.history.entry_count == 1
    timeline = state.project.timeline
    assert [track.name for track in timeline.tracks] == ["M1"]
    assert state.project.sequence.main_media_track_id == timeline.tracks[0].id
    clip = timeline.tracks[0].items[0]
    assert clip.timeline_range.start == Time.seconds(2)
    clip_id = clip.id

    session.editing.undo(expected=session.observe().editing.version)
    assert tuple(session.observe().project.timeline.tracks) == ()
    assert session.observe().project.sequence.main_media_track_id is None
    assert session.observe().editing.history.entry_count == 1

    session.editing.redo(expected=session.observe().editing.version)
    restored = session.observe().project.timeline
    assert [item.id for track in restored.tracks for item in track.items] == [
        clip_id
    ]


def test_new_track_canvas_place_is_one_atomic_undoable_entry() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = session.observe()
    before_track_ids = tuple(track.id for track in before.project.timeline.tracks)
    assert before.project.sequence.main_media_track_id is None

    plan = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id=None,
        at=Time.seconds(2),
    ).plan
    assert plan is not None

    result = coordinator.place(
        request=plan.request,
        at=plan.at,
        new_tracks=plan.new_tracks,
    )
    assert result.status.value == "committed"
    after = session.observe()
    assert after.editing.history.entry_count == 1
    timeline = after.project.timeline
    assert len(timeline.tracks) == len(before_track_ids) + 1
    # A new secondary Track never becomes main.
    assert after.project.sequence.main_media_track_id is None
    placed = timeline.get_track(plan.track_id).items[0]
    assert placed.timeline_range.start == Time.seconds(2)

    session.editing.undo(expected=session.observe().editing.version)
    undone = session.observe().project.timeline
    assert tuple(track.id for track in undone.tracks) == before_track_ids


def test_video_band_top_plan_marks_the_created_track() -> None:
    """``TE-REQ-156``: only the reserved band asks for the video-band-top slot."""

    band = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id=None,
        at=Time.seconds(2),
        video_band_top=True,
    )
    assert band.is_ready and band.plan is not None
    assert [track.video_band_top for track in band.plan.new_tracks] == [True]

    appended = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id=None,
        at=Time.seconds(2),
    )
    assert appended.is_ready and appended.plan is not None
    assert [track.video_band_top for track in appended.plan.new_tracks] == [
        False
    ]


def test_video_band_top_drop_inserts_the_track_above_the_video_band() -> None:
    """``TE-REQ-157``: the band drop is a real Track order in one entry."""

    from tests.core.support import insert_media_clip

    project = _make_project(tracks=(("track-m1", "M1"), ("track-m2", "M2")))
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor,
        project,
        track_id="track-m2",
        clip_id="clip-existing",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    plan = resolve_media_drop_plan(
        availability=_availability(
            components=(
                SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
            ),
            common_range=_AV_RANGE,
            stream_ranges=(("video-0", _AV_RANGE),),
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1", "track-m2"),
        target_track_id=None,
        at=Time.seconds(2),
        video_band_top=True,
    ).plan
    assert plan is not None

    result = coordinator.place(
        request=plan.request,
        at=plan.at,
        new_tracks=plan.new_tracks,
    )
    assert result.status.value == "committed"
    state = session.observe()
    assert state.editing.history.entry_count == 1
    # ``track-m2`` owns video content and therefore is the current top video
    # layer; the drop places the created Track above it in the canonical
    # bottom-to-top order instead of below it.
    assert [track.id for track in state.project.timeline.tracks] == [
        "track-m1",
        "track-m2",
        plan.track_id,
    ]
    assert (
        state.project.timeline.get_track(plan.track_id).items[0].id
        == plan.request.clip_id
    )
    assert state.project.sequence.main_media_track_id is None

    session.editing.undo(expected=session.observe().editing.version)
    restored = session.observe().project.timeline
    assert [track.id for track in restored.tracks] == [
        "track-m1",
        "track-m2",
    ]


def test_repeated_placement_of_the_same_asset_has_unique_identity() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    first = coordinator.place(
        request=_placement_request(
            clip_id="clip-1",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(2)),
        ),
        at=Time.seconds(0),
    )
    second = coordinator.place(
        request=_placement_request(
            clip_id="clip-2",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(2)),
        ),
        at=Time.seconds(3),
    )
    assert first.status.value == "committed"
    assert second.status.value == "committed"
    items = session.observe().project.timeline.get_track("track-m1").items
    assert [item.id for item in items] == ["clip-1", "clip-2"]
    element_ids = [element.id for item in items for element in item.elements]
    assert len(element_ids) == len(set(element_ids))


def test_router_place_command_places_one_composite_clip(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    snapshot, target = _open_composite_router_project(
        workspace, router, _make_project("Place Router"), tmp_path, "place"
    )

    payload = PlaceCommandPayload(
        at=Time.seconds(3),
        request=_placement_request(
            clip_id="clip-place",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(2)),
        ),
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
        tab_id=target.tab_id, session_id=target.session_id
    )
    state = session.observe()
    items = state.project.timeline.get_track("track-m1").items
    assert len(items) == 1
    clip = items[0]
    assert clip.timeline_range == TimeRange(Time.seconds(3), Time.seconds(2))
    assert [element.kind.value for element in clip.elements] == [
        "video",
        "audio",
    ]
    assert state.project.timeline.get_track("track-m2").items == ()
    assert state.editing.history.entry_count == 1


def test_router_place_command_creates_its_direct_target_track(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    snapshot, target = _open_composite_router_project(
        workspace, router, _make_project("New Track Router"), tmp_path, "new-track"
    )
    plan = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=_AV_RANGE,
            stream_ranges=_AV_STREAM_RANGES,
        ),
        session=TargetPatchSession(),
        tracks=_media_tracks("track-m1"),
        target_track_id=None,
        at=Time.seconds(4),
    ).plan
    assert plan is not None

    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"place-new-{uuid4().hex}",
            CommandId.EDIT_PLACE,
            snapshot.workspace_revision,
            target=target,
            payload=place_payload_from_drop_plan(plan),
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id
    )
    state = session.observe()
    assert state.editing.history.entry_count == 1
    assert state.project.timeline.get_track(plan.track_id).items[0].timeline_range == (
        TimeRange(Time.seconds(4), _AV_RANGE.duration)
    )


def test_router_place_command_on_a_caption_only_timeline(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project = _make_project(
        "Caption Only", tracks=(), caption_tracks=(("cap-1", "C1"),)
    )
    snapshot, target = _open_composite_router_project(
        workspace, router, project, tmp_path, "caption-only"
    )
    payload = PlaceCommandPayload(
        at=Time.seconds(2),
        request=_placement_request(
            clip_id="clip-caption",
            track_id="track-new",
            source=TimeRange(Time.zero(), Time.seconds(2)),
        ),
        new_tracks=(MediaDropNewTrack("track-new", TrackKind.MEDIA),),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"place-caption-{uuid4().hex}",
            CommandId.EDIT_PLACE,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED
    session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id
    )
    state = session.observe()
    assert state.editing.history.entry_count == 1
    assert [track.id for track in state.project.timeline.tracks] == [
        "cap-1",
        "track-new",
    ]
    assert state.project.sequence.main_media_track_id is None
    assert state.project.timeline.get_track("cap-1").items == ()
    assert state.project.timeline.get_track("cap-1").caption_cues == ()


def test_router_save_reopen_preserves_the_composite_clip(tmp_path: Path) -> None:
    project = _make_project("Reopen Router")
    path = _write_project(tmp_path, project, "reopen")
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    snapshot, target = _open_written_project(router, path, "reopen")
    payload = PlaceCommandPayload(
        at=Time.seconds(1),
        request=_placement_request(
            clip_id="clip-reopen",
            track_id="track-m1",
            source=TimeRange(Time.zero(), Time.seconds(2)),
        ),
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"place-reopen-{uuid4().hex}",
            CommandId.EDIT_PLACE,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED

    after_place = router.snapshot()
    save_target = after_place.current_target
    assert save_target is not None
    saved = router.dispatch(
        WorkspaceCommandInvocation(
            f"save-{uuid4().hex}",
            CommandId.DOCUMENT_SAVE,
            after_place.workspace_revision,
            target=save_target,
            payload=SaveWorkspaceProjectRequest(
                save_target.tab_id,
                save_target.session_id,
                save_target.expected_tab_revision,
                save_target.expected_session_revision,
                save_target.expected_project_revision,
            ),
        )
    )
    assert saved.status is CommandResultStatus.EXECUTED

    reopened = Workspace()
    from movix.app import WorkspaceLifecycleResultStatus

    open_result = reopened.open_project(
        OpenWorkspaceProjectRequest(
            path, reopened.observe().workspace_revision
        )
    )
    assert open_result.status is WorkspaceLifecycleResultStatus.COMMITTED
    reopened_tab = reopened.observe().tabs[0]
    session = reopened.get_project_session(
        tab_id=reopened_tab.tab_id, session_id=reopened_tab.session_id
    )
    items = session.observe().project.timeline.get_track("track-m1").items
    assert [item.id for item in items] == ["clip-reopen"]
    assert [element.stream_id for element in items[0].elements] == [
        "video-0",
        "audio-0",
    ]


# ---------------------------------------------------------------------------
# Auto nearest-frame conform on the composite placement candidate
# ---------------------------------------------------------------------------


def test_empty_timeline_drop_conforms_an_incompatible_source_video_rate() -> None:
    """A 16 fps Asset in a 30 fps project commits with nearest-frame conform.

    The composite cutover dropped the long-standing editing rule that an
    incompatible but *known* source frame rate is placed with
    ``ConformPolicy.NEAREST_FRAME``. Core then rejected the whole drop with
    ``conform_required``, which the product entry reported only as
    ``Workspace operation failed``.
    """

    duration = Time.seconds(40)
    project = _make_project(
        "Conform Drop",
        tracks=(),
        video_rate=FrameRate(16, 1),
        media_duration=duration,
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    common = TimeRange(Time.zero(), duration)
    plan = resolve_media_drop_plan(
        availability=_availability(
            components=_AV_COMPONENTS,
            common_range=common,
            stream_ranges=(
                ("video-0", common),
                ("audio-0", common),
            ),
        ),
        session=TargetPatchSession(),
        tracks=(),
        target_track_id=None,
        at=Time.zero(),
    ).plan
    assert plan is not None

    result = coordinator.place(
        request=plan.request,
        at=plan.at,
        new_tracks=plan.new_tracks,
    )
    assert result.status.value == "committed"
    state = session.observe()
    assert state.editing.history.entry_count == 1
    tracks = state.project.timeline.tracks
    assert [track.kind for track in tracks] == [TrackKind.MEDIA]
    assert state.project.sequence.main_media_track_id == tracks[0].id
    clip = tracks[0].items[0]
    assert clip.timeline_range.start == Time.zero()
    video = clip.elements[0]
    assert video.kind is ElementKind.VIDEO
    assert video.conform is ConformPolicy.NEAREST_FRAME
    assert clip.elements[1].kind is ElementKind.AUDIO
    assert clip.elements[1].conform is ConformPolicy.NONE

    session.editing.undo(expected=state.editing.version)
    undone = session.observe()
    assert tuple(undone.project.timeline.tracks) == ()
    assert undone.project.sequence.main_media_track_id is None


def test_empty_timeline_drop_keeps_none_conform_for_a_compatible_rate() -> None:
    """A source rate already compatible with the edit rate is never conformed."""

    project = _make_project("Compatible Drop", tracks=())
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
        at=Time.zero(),
    ).plan
    assert plan is not None

    result = coordinator.place(
        request=plan.request,
        at=plan.at,
        new_tracks=plan.new_tracks,
    )
    assert result.status.value == "committed"
    clip = session.observe().project.timeline.tracks[0].items[0]
    assert clip.elements[0].conform is ConformPolicy.NONE
