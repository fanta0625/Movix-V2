"""Placement-time frame-size default for new video Clips.

Owner: ``movix.app``. A newly placed video Clip receives the uniform scale that
shows its whole admitted source picture inside the current Sequence canvas,
centered by the existing Transform anchor. The default is resolved once by the
placement plan owner (``placement_video_transform``) and frozen into the frozen
placement request, so the insertion and its composition are one history entry
and one Undo, and Copy/Paste, Duplicate, detach and reopening never re-fit an
existing composition.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app import TimelineEditCoordinator
from movix.app.placement import (
    PLACEMENT_FRAME_SIZE_OUT_OF_RANGE,
    PLACEMENT_SOURCE_DISPLAY_SIZE_UNKNOWN,
    PlacementRequest,
    placement_video_transform,
    plan_source_placement_request,
)
from movix.app.target_patch import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetPatchSession,
    TargetTrackView,
    resolve_media_drop_plan,
)
from movix.app.source_range import SourceRangeSession
from movix.core import (
    AudioElementMix,
    AudioStream,
    ClipCompositing,
    ClipTransform,
    ContainerStreamBinding,
    CoreError,
    ElementKind,
    ErrorCode,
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
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import ProjectEditRequest, ProjectEditStatus, SetClipTransformEdit
from movix.editing.project_history import ProjectMutationOrigin
from tests.app.test_track_add_remove import stage_session
from tests.core.support import video_baseline_for

_EDIT_RATE = FrameRate(25)
_FULL_HD = ProgramCanvas(1_920, 1_080, Fraction(1, 1))


def _project(
    *,
    canvas: ProgramCanvas = _FULL_HD,
    width: int = 1_920,
    height: int = 1_080,
    par: Fraction = Fraction(1, 1),
    rotation: int = 0,
    baseline: bool = True,
) -> Project:
    project = Project.create(
        name="Frame size placement",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(_EDIT_RATE, canvas),
    )
    video = VideoStream(
        "video-0",
        Time.seconds(10),
        frame_rate=_EDIT_RATE,
        display_transform=VideoDisplayTransform(rotation_degrees_cw=rotation),
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/camera.mp4"
        ),
        expected_media_baseline=(
            video_baseline_for(
                duration=Time.seconds(10),
                frame_rate=_EDIT_RATE,
                width=width,
                height=height,
                pixel_aspect_ratio=par,
                display_transform=VideoDisplayTransform(
                    rotation_degrees_cw=rotation
                ),
            )
            if baseline
            else None
        ),
        streams=(
            video,
            AudioStream(
                "audio-0",
                Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    return project


class _Observation:
    """Minimal fresh-observation stand-in: it only carries admitted facts."""

    def __init__(self, baseline: object) -> None:
        self.revision_signature = baseline


def _observation(
    *,
    width: int = 1_920,
    height: int = 1_080,
    par: Fraction = Fraction(1, 1),
    rotation: int = 0,
) -> _Observation:
    return _Observation(
        video_baseline_for(
            duration=Time.seconds(10),
            frame_rate=_EDIT_RATE,
            width=width,
            height=height,
            pixel_aspect_ratio=par,
            display_transform=VideoDisplayTransform(rotation_degrees_cw=rotation),
        )
    )


def _session(*, audio: bool = True) -> TargetPatchSession:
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
        enabled=audio,
        target_track_id="track-v1",
        stream_id="audio-0",
    )
    return session


def _request(
    project: Project,
    *,
    canvas: ProgramCanvas | None = None,
    observation: object | None = None,
    audio: bool = True,
) -> PlacementRequest:
    return plan_source_placement_request(
        session=_session(audio=audio),
        asset=project.get_asset("asset-1"),
        availability=SourceAvailability(
            asset_id="asset-1",
            components=(
                SourceComponent(
                    PatchComponent.VIDEO, ("video-0",), "video-0", True
                ),
                (
                    SourceComponent(
                        PatchComponent.AUDIO, ("audio-0",), "audio-0", True
                    )
                    if audio
                    else SourceComponent(
                        PatchComponent.AUDIO, (), None, False
                    )
                ),
            ),
            common_range=TimeRange(Time.zero(), Time.seconds(2)),
            stream_ranges=(
                ("video-0", TimeRange(Time.zero(), Time.seconds(10))),
                ("audio-0", TimeRange(Time.zero(), Time.seconds(10))),
            ),
            edit_rate=_EDIT_RATE,
        ),
        range_session=SourceRangeSession(),
        at=Time.zero(),
        canvas=(
            project.sequence.program_settings.canvas if canvas is None else canvas
        ),
        observation=observation,
    )


def _place(project: Project, request: PlacementRequest):
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.place(request=request, at=Time.zero())
    assert result.status is ProjectEditStatus.COMMITTED, result.error
    clip = session.observe().project.timeline.get_clip(request.clip_id)
    assert clip is not None
    return session, clip


@pytest.mark.parametrize(
    ("width", "height", "par", "rotation", "expected_scale"),
    [
        # A small source is enlarged until one canvas axis is exact.
        (640, 360, Fraction(1, 1), 0, Fraction(3)),
        # A large source is reduced.
        (3_840, 2_160, Fraction(1, 1), 0, Fraction(1, 2)),
        # Identical aspect: exactly the identity, no bar and no crop.
        (1_920, 1_080, Fraction(1, 1), 0, Fraction(1)),
        # A vertical source keeps letterbox bars.
        (1_080, 1_920, Fraction(1, 1), 0, Fraction(9, 16)),
        # A display-rotated source is measured after the quarter turn.
        (1_920, 1_080, Fraction(1, 1), 90, Fraction(9, 16)),
        # A non-square PAR widens the display picture before fitting.
        (1_920, 1_080, Fraction(2, 1), 0, Fraction(1, 2)),
        # Rotated anamorphic: PAR applies once, on the display height.
        (1_440, 1_080, Fraction(4, 3), 90, Fraction(9, 16)),
    ],
)
def test_new_video_clip_is_fitted_to_the_canvas_and_centered(
    width: int,
    height: int,
    par: Fraction,
    rotation: int,
    expected_scale: Fraction,
) -> None:
    project = _project(width=width, height=height, par=par, rotation=rotation)
    _session_value, clip = _place(project, _request(project))

    compositing = clip.compositing
    assert isinstance(compositing, ClipCompositing)
    assert compositing.transform == ClipTransform(scale=expected_scale)
    # The existing anchor already means "centered": position stays 0 and is
    # never rewritten as half the canvas.
    assert compositing.transform.position_x == 0
    assert compositing.transform.position_y == 0
    assert compositing.opacity == 1
    assert compositing.animation is None
    assert clip.effects == ()


def test_default_uses_the_current_sequence_canvas() -> None:
    project = _project(
        canvas=ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
        width=1_920,
        height=1_080,
    )
    _session_value, clip = _place(project, _request(project))
    assert clip.compositing.transform.scale == Fraction(9, 16)


def test_fresh_observation_wins_over_the_persisted_baseline() -> None:
    # The project remembers a 1920x1080 source; the media now probes as
    # 960x540, which needs a 2x fit instead of the identity.
    project = _project(width=1_920, height=1_080)
    _session_value, clip = _place(
        project,
        _request(project, observation=_observation(width=960, height=540)),
    )
    assert clip.compositing.transform.scale == Fraction(2)


def test_persisted_baseline_is_the_fallback_without_an_observation() -> None:
    project = _project(width=640, height=360)
    _session_value, clip = _place(project, _request(project))
    assert clip.compositing.transform.scale == Fraction(3)


def test_placement_and_frame_size_are_one_history_entry() -> None:
    project = _project(width=640, height=360)
    session, clip = _place(project, _request(project))
    assert clip.compositing.transform.scale == Fraction(3)
    observe = session.observe()
    assert observe.editing.version.project_revision == 1

    undo = session.editing.undo(expected=observe.editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.clips == ()

    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    restored = session.observe().project.timeline.get_clip(
        # the plan identity is reused verbatim by redo
        session.observe().project.timeline.clips[0].id
    )
    assert restored.compositing.transform == ClipTransform(scale=Fraction(3))


@pytest.mark.parametrize("path", ["append", "insert", "overwrite", "place"])
def test_every_placement_path_applies_the_same_default(path: str) -> None:
    project = _project(width=640, height=360)
    request = _request(project)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    if path == "append":
        result = coordinator.append(request=request)
    elif path == "insert":
        result = coordinator.insert(request=request, record_time=Time.zero())
    elif path == "overwrite":
        result = coordinator.overwrite(
            request=request, record_time=Time.zero()
        )
    else:
        result = coordinator.place(request=request, at=Time.zero())
    assert result.status is ProjectEditStatus.COMMITTED, result.error
    clip = session.observe().project.timeline.get_clip(request.clip_id)
    assert clip.compositing.transform == ClipTransform(scale=Fraction(3))


def test_media_drop_plan_resolves_the_same_default() -> None:
    project = _project(width=640, height=360)
    evaluation = resolve_media_drop_plan(
        availability=SourceAvailability(
            asset_id="asset-1",
            components=(
                SourceComponent(
                    PatchComponent.VIDEO, ("video-0",), "video-0", True
                ),
                SourceComponent(
                    PatchComponent.AUDIO, ("audio-0",), "audio-0", True
                ),
            ),
            common_range=TimeRange(Time.zero(), Time.seconds(2)),
            stream_ranges=(
                ("video-0", TimeRange(Time.zero(), Time.seconds(10))),
                ("audio-0", TimeRange(Time.zero(), Time.seconds(10))),
            ),
            edit_rate=_EDIT_RATE,
        ),
        session=_session(),
        tracks=(TargetTrackView("track-v1", TrackKind.MEDIA, 0, False, "V1"),),
        target_track_id="track-v1",
        at=Time.zero(),
        asset=project.get_asset("asset-1"),
        canvas=project.sequence.program_settings.canvas,
    )
    assert evaluation.is_ready and evaluation.plan is not None
    video = evaluation.plan.request.components[0]
    assert video.kind is ElementKind.VIDEO
    assert video.video_transform == ClipTransform(scale=Fraction(3))
    # The audio component never carries a Transform.
    assert all(
        item.video_transform is None
        for item in evaluation.plan.request.components[1:]
    )


def test_media_drop_and_source_placement_agree() -> None:
    project = _project(width=1_280, height=720)
    source_video = _request(project).components[0]
    evaluation = resolve_media_drop_plan(
        availability=SourceAvailability(
            asset_id="asset-1",
            components=(
                SourceComponent(
                    PatchComponent.VIDEO, ("video-0",), "video-0", True
                ),
            ),
            common_range=TimeRange(Time.zero(), Time.seconds(2)),
            stream_ranges=(
                ("video-0", TimeRange(Time.zero(), Time.seconds(10))),
            ),
            edit_rate=_EDIT_RATE,
        ),
        session=TargetPatchSession(),
        tracks=(TargetTrackView("track-v1", TrackKind.MEDIA, 0, False, "V1"),),
        target_track_id="track-v1",
        at=Time.zero(),
        asset=project.get_asset("asset-1"),
        canvas=project.sequence.program_settings.canvas,
    )
    assert evaluation.is_ready and evaluation.plan is not None
    assert (
        evaluation.plan.request.components[0].video_transform
        == source_video.video_transform
    )
    assert source_video.video_transform == ClipTransform(scale=Fraction(3, 2))


def test_drop_plan_without_admitted_geometry_is_blocked_not_placed() -> None:
    project = _project(baseline=False)
    evaluation = resolve_media_drop_plan(
        availability=SourceAvailability(
            asset_id="asset-1",
            components=(
                SourceComponent(
                    PatchComponent.VIDEO, ("video-0",), "video-0", True
                ),
            ),
            common_range=TimeRange(Time.zero(), Time.seconds(2)),
            stream_ranges=(
                ("video-0", TimeRange(Time.zero(), Time.seconds(10))),
            ),
            edit_rate=_EDIT_RATE,
        ),
        session=TargetPatchSession(),
        tracks=(TargetTrackView("track-v1", TrackKind.MEDIA, 0, False, "V1"),),
        target_track_id="track-v1",
        at=Time.zero(),
        asset=project.get_asset("asset-1"),
        canvas=project.sequence.program_settings.canvas,
    )
    assert not evaluation.is_ready
    assert evaluation.plan is None
    assert evaluation.blockers
    assert evaluation.blockers[0].code.value == "source_not_ready"


def test_unprovable_source_display_size_is_rejected_without_side_effects() -> None:
    project = _project(baseline=False)
    with pytest.raises(CoreError) as error:
        _request(project)
    assert error.value.code is ErrorCode.INVALID_ASSET
    assert (
        error.value.details["reason"] == PLACEMENT_SOURCE_DISPLAY_SIZE_UNKNOWN
    )


def test_out_of_range_fit_scale_is_refused_not_clamped() -> None:
    project = _project(width=8, height=4)
    with pytest.raises(CoreError) as error:
        placement_video_transform(
            canvas=_FULL_HD,
            asset=project.get_asset("asset-1"),
            stream=project.get_asset("asset-1").get_stream("video-0"),
        )
    assert error.value.code is ErrorCode.INVALID_CLIP
    assert error.value.details["reason"] == PLACEMENT_FRAME_SIZE_OUT_OF_RANGE


def test_audio_component_is_untouched_by_the_frame_size_default() -> None:
    project = _project(width=640, height=360)
    session, clip = _place(project, _request(project))
    video = [
        element for element in clip.elements if element.kind is ElementKind.VIDEO
    ]
    audio = [
        element for element in clip.elements if element.kind is ElementKind.AUDIO
    ]
    assert len(video) == 1
    assert len(audio) == 1
    assert audio[0].muted is False
    assert audio[0].mix == AudioElementMix()
    assert audio[0].clip_range == TimeRange(Time.zero(), Time.seconds(2))
    assert audio[0].source_range == TimeRange(Time.zero(), Time.seconds(2))
    # The Clip's own time domain and Track are unchanged by the geometry.
    assert clip.timeline_range == TimeRange(Time.zero(), Time.seconds(2))
    owned = session.observe().project.timeline.find_track_for_clip(clip.id)
    assert owned.id == "track-v1"


def test_audio_only_placement_has_no_compositing() -> None:
    project = _project()
    request = _request(project, audio=True)
    audio_components = tuple(
        item for item in request.components if item.kind is ElementKind.AUDIO
    )
    assert audio_components
    audio_only = PlacementRequest(
        clip_id="clip-audio",
        name="clip-audio",
        track_id=request.track_id,
        components=audio_components,
        primary_element_id=audio_components[0].element_id,
    )
    _session_value, clip = _place(project, audio_only)
    assert clip.compositing is None


def test_placement_default_survives_save_and_reopen() -> None:
    project = _project(width=640, height=360)
    session, clip = _place(project, _request(project))
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/frame-size.movix")
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )
    restored = reopened.timeline.get_clip(clip.id)
    assert restored.compositing.transform == ClipTransform(scale=Fraction(3))


def test_existing_composition_is_not_refitted_on_reopen() -> None:
    """An already composed Clip keeps exactly what the document says."""

    project = _project(width=640, height=360)
    session, clip = _place(project, _request(project))
    user_transform = ClipTransform(
        position_x=Fraction(10),
        position_y=Fraction(-5),
        scale=Fraction(1, 2),
    )
    edited = session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=(SetClipTransformEdit(clip.id, user_transform),),
            name="Set clip transform",
            impact_summary=(clip.id,),
            origin=ProjectMutationOrigin.MANUAL,
            transaction_id=None,
        )
    )
    assert edited.status is ProjectEditStatus.COMMITTED, edited.error
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/frame-size.movix")
    reopened = project_from_bytes(
        project_to_bytes(session.observe().project, target_context=context),
        source_context=context,
    )
    restored = reopened.timeline.get_clip(clip.id)
    assert restored.compositing.transform == user_transform
