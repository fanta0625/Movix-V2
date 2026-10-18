"""Composite-Project builders for the Program evaluator tests (``OPEN-087``).

Program evaluation now consumes the composite Project; these helpers build
single/multi-Element Clips with the real ``assemble_clip`` primitive so the
evaluator produces Element-keyed spans from genuine Core values.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
    ClipCompositing,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    SemanticMediaTarget,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._clip import ElementKind
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.program import ProgramInputCorrelation


def local_target(path: str) -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, path)


def make_project(
    *,
    edit_rate: FrameRate = FrameRate(25, 1),
    canvas: ProgramCanvas = ProgramCanvas(
        1_920,
        1_080,
        Fraction(1, 1),
    ),
    metadata: dict[str, object] | None = None,
) -> Project:
    return Project.create(
        name="Program evaluation",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=edit_rate,
            canvas=canvas,
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
        metadata=metadata,
    )


def add_asset(
    project: Project,
    *,
    asset_id: str,
    semantic_media_target: SemanticMediaTarget | None = None,
    video_id: str | None = None,
    audio_id: str | None = None,
    duration: Time | None = Time.seconds(30),
    video_rate: FrameRate | None = FrameRate(25, 1),
    video_rate_mode: VideoFrameRateMode | None = None,
    video_offset: Time = Time.zero(),
    audio_offset: Time = Time.zero(),
    sample_rate: int | None = 48_000,
    transform: VideoDisplayTransform = VideoDisplayTransform(),
    video_binding: ContainerStreamBinding | None = None,
    audio_binding: ContainerStreamBinding | None = None,
) -> None:
    streams = []
    if video_id is not None:
        streams.append(
            VideoStream(
                id=video_id,
                duration=duration,
                frame_rate=video_rate,
                frame_rate_mode=video_rate_mode,
                presentation_offset=video_offset,
                display_transform=transform,
                binding=video_binding,
            )
        )
    if audio_id is not None:
        streams.append(
            AudioStream(
                id=audio_id,
                duration=duration,
                sample_rate=sample_rate,
                presentation_offset=audio_offset,
                binding=audio_binding,
            )
        )
    project.add_asset(
        asset_id=asset_id,
        name=asset_id,
        semantic_media_target=(
            semantic_media_target
            or local_target(f"/program/media/{asset_id}.mov")
        ),
        streams=tuple(streams),
        confirmed_stream_ids=tuple(stream.id for stream in streams),
    )


def add_track(project: Project, track_id: str, kind: TrackKind) -> None:
    # The composite model classifies by content compatibility; the v0.1 test
    # call sites still pass VIDEO/AUDIO and both map to a Media Track.
    resolved = TrackKind.SUBTITLE if kind is TrackKind.SUBTITLE else TrackKind.MEDIA
    project.edit_timeline(project.timeline.id).add_track(
        track_id=track_id,
        name=track_id,
        kind=resolved,
    )


def _media_component(
    project: Project,
    *,
    element_id: str,
    asset_id: str,
    stream_id: str,
    kind: ElementKind,
    source_start: Time,
    duration: Time,
    conform: ConformPolicy = ConformPolicy.NONE,
) -> PlacementComponent:
    asset = project.get_asset(asset_id)
    stream = asset.get_stream(stream_id)
    offset = getattr(stream, "presentation_offset", Time.zero())
    return PlacementComponent(
        element_id,
        asset_id,
        stream_id,
        kind,
        TimeRange(source_start + offset, duration),
        presentation_offset=offset,
        stream_duration=stream.duration,
        conform=conform,
    )


def _insert(
    project: Project,
    *,
    track_id: str,
    clip_id: str,
    at: Time,
    components: tuple[PlacementComponent, ...],
    compositing: ClipCompositing | None = None,
    effects: tuple[object, ...] = (),
) -> None:
    clip = assemble_clip(
        clip_id=clip_id,
        name=clip_id,
        at=at,
        components=components,
        primary_element_id=components[0].element_id,
    )
    if compositing is not None:
        object.__setattr__(clip, "compositing", compositing)
    if effects:
        object.__setattr__(clip, "effects", tuple(effects))
    project.edit_timeline(project.timeline.id).insert_clip(track_id, clip)


def insert_video(
    project: Project,
    *,
    track_id: str,
    asset_id: str,
    stream_id: str,
    clip_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
    conform: ConformPolicy = ConformPolicy.NONE,
    element_id: str | None = None,
    compositing: ClipCompositing | None = None,
    effects: tuple[object, ...] = (),
) -> None:
    component = _media_component(
        project,
        element_id=element_id or f"{clip_id}-element-v",
        asset_id=asset_id,
        stream_id=stream_id,
        kind=ElementKind.VIDEO,
        source_start=source_start,
        duration=duration,
        conform=conform,
    )
    _insert(
        project,
        track_id=track_id,
        clip_id=clip_id,
        at=at,
        components=(component,),
        compositing=compositing,
        effects=effects,
    )


def insert_audio(
    project: Project,
    *,
    track_id: str,
    asset_id: str,
    stream_id: str,
    clip_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
    element_id: str | None = None,
) -> None:
    component = _media_component(
        project,
        element_id=element_id or f"{clip_id}-element-a",
        asset_id=asset_id,
        stream_id=stream_id,
        kind=ElementKind.AUDIO,
        source_start=source_start,
        duration=duration,
    )
    _insert(project, track_id=track_id, clip_id=clip_id, at=at, components=(component,))


def insert_linked_av(
    project: Project,
    *,
    video_track_id: str,
    audio_track_id: str,
    asset_id: str,
    video_stream_id: str,
    audio_stream_id: str,
    video_clip_id: str,
    audio_clip_id: str,
    link_id: str,
    at: Time,
    duration: Time,
    source_start: Time = Time.zero(),
    conform: ConformPolicy = ConformPolicy.NONE,
    element_id: str | None = None,
) -> None:
    """Insert one composite Clip with a Video and an Audio Element.

    The composite single-card model keeps both elements on one Media Track, so
    the caller's video Track holds the Clip and ``audio_track_id``/``link_id``
    are accepted only for call-site compatibility with the v0.1 helpers.
    """

    component = _media_component(
        project,
        element_id=element_id or f"{video_clip_id}-element-v",
        asset_id=asset_id,
        stream_id=video_stream_id,
        kind=ElementKind.VIDEO,
        source_start=source_start,
        duration=duration,
        conform=conform,
    )
    audio_component = _media_component(
        project,
        element_id=f"{video_clip_id}-element-a",
        asset_id=asset_id,
        stream_id=audio_stream_id,
        kind=ElementKind.AUDIO,
        source_start=source_start,
        duration=duration,
    )
    _insert(
        project,
        track_id=video_track_id,
        clip_id=video_clip_id,
        at=at,
        components=(component, audio_component),
    )


def make_correlation(
    project: Project,
    *,
    session_id: str = "session-1",
    project_revision: int = 7,
) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        session_id=session_id,
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=project_revision,
        project_snapshot=create_project_semantic_snapshot(project),
    )


def video_binding(index: int, format_stream_id: int | None) -> ContainerStreamBinding:
    return ContainerStreamBinding(
        container_stream_index=index,
        kind=StreamKind.VIDEO,
        format_stream_id=format_stream_id,
    )


def audio_binding(index: int, format_stream_id: int | None) -> ContainerStreamBinding:
    return ContainerStreamBinding(
        container_stream_index=index,
        kind=StreamKind.AUDIO,
        format_stream_id=format_stream_id,
    )
