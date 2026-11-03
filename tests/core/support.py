from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from os import name as os_name
from pathlib import Path
from typing import Iterator
from unittest import TestCase

from movix.core import (
    Asset,
    AudioStream,
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    ElementKind,
    ErrorCode,
    ExpectedMediaBaseline,
    FrameRate,
    PhysicalStreamSignature,
    PlacementComponent,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    Timeline,
    TimelineEditor,
    Track,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    assemble_clip,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    VideoElement,
)
from movix.core._project_codec import project_from_bytes, project_from_dict, project_to_bytes
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor


def insert_media_clip(
    editor,
    project,
    *,
    track_id: str,
    clip_id: str,
    asset_id: str,
    stream_id: str,
    at: Time,
    source_range: TimeRange,
    conform: ConformPolicy = ConformPolicy.NONE,
    muted: bool = False,
    timeline_range: TimeRange | None = None,
    element_id: str | None = None,
    name: str | None = None,
) -> Clip:
    """Insert one single-Element composite Clip (test helper)."""

    asset = project.get_asset(asset_id)
    stream = asset.get_stream(stream_id)
    duration = source_range.duration
    local_range = TimeRange(Time.zero(), duration)
    resolved_element_id = element_id or f"{clip_id}-element"
    if isinstance(stream, VideoStream):
        element = VideoElement(
            resolved_element_id, asset_id, stream_id, source_range, local_range, conform
        )
    else:
        element = AudioElement(
            resolved_element_id,
            asset_id,
            stream_id,
            source_range,
            local_range,
            ConformPolicy.NONE,
            muted=muted,
        )
    clip = Clip(
        clip_id,
        name or clip_id,
        TimeRange(at, duration) if timeline_range is None else timeline_range,
        (element,),
        primary_element_id=resolved_element_id,
        compositing=(
            ClipCompositing() if isinstance(stream, VideoStream) else None
        ),
    )
    return editor.insert_clip(track_id, clip)


def make_caption_track(
    *,
    language: str = "en",
    font_family: str = "Inter",
    cues: tuple[CaptionCue, ...] = (),
) -> CaptionTrack:
    """Build the Track-owned CaptionTrack payload (test helper)."""

    return CaptionTrack(
        CaptionLanguage(language),
        CaptionStyle.default(font_family=font_family),
        cues,
    )


def insert_caption_track(
    editor,
    *,
    track_id: str,
    name: str | None = None,
    language: str = "en",
    font_family: str = "Inter",
    cues: tuple[CaptionCue, ...] = (),
    index: int | None = None,
) -> Track:
    """Add one Caption Track carrying an optional cue set (test helper)."""

    track = editor.add_track(
        track_id=track_id,
        name=name or track_id,
        kind=TrackKind.CAPTION,
        caption=make_caption_track(
            language=language,
            font_family=font_family,
            cues=cues,
        ),
    )
    if index is not None:
        editor.reorder_track(track_id, index)
    return track


def insert_av_clip(
    editor,
    *,
    video_track_id: str,
    audio_track_id: str | None = None,
    asset_id: str,
    video_stream_id: str,
    audio_stream_id: str,
    at: Time,
    asset_source_range: TimeRange,
    video_clip_id: str | None = None,
    audio_clip_id: str | None = None,
    link_id: str | None = None,
    video_conform: ConformPolicy = ConformPolicy.NONE,
    **_ignored,
) -> AvClipElements:
    """Insert one composite Clip owning a Video and an Audio Element.

    The composite model has no linked pair: one Clip carries both elements, so
    the removed ``insert_av_clip`` scenario becomes a single-card clip.
    Both components reuse the official Core ``assemble_clip`` conversion, so
    stream-local ``source_range`` is derived exactly like production.
    """

    clip_id = video_clip_id or "clip-video-left"
    project = editor.project
    asset = project.get_asset(asset_id)
    video_stream = asset.get_stream(video_stream_id)
    audio_stream = asset.get_stream(audio_stream_id)
    components = (
        PlacementComponent(
            f"{clip_id}-element-v",
            asset_id,
            video_stream_id,
            ElementKind.VIDEO,
            asset_source_range,
            presentation_offset=video_stream.presentation_offset,
            stream_duration=video_stream.duration,
            conform=video_conform,
        ),
        PlacementComponent(
            f"{clip_id}-element-a",
            asset_id,
            audio_stream_id,
            ElementKind.AUDIO,
            asset_source_range,
            presentation_offset=audio_stream.presentation_offset,
            stream_duration=audio_stream.duration,
        ),
    )
    clip = assemble_clip(
        clip_id=clip_id,
        name=clip_id,
        at=at,
        components=components,
    )
    editor.insert_clip(video_track_id, clip)
    return AvClipElements(clip)


def move_av_clip(editor, clip_id: str, *, new_start: Time) -> Clip:
    """Move one composite linked Clip to ``new_start`` on its own Track."""

    track = editor.timeline.find_track_for_clip(clip_id)
    editor.move_clip(clip_id, target_track_id=track.id, at=new_start)
    return editor.timeline.get_clip(clip_id)


def local_media_target(path: str | Path) -> LocalSemanticMediaTarget:
    """Return a local media target whose path flavor follows the path itself.

    Accepting a ``Path`` as well as a string keeps host-path fixtures honest on
    every platform: ``E:/x`` is a Windows target and ``/x`` is a POSIX one.
    """

    normalized = str(path).replace("\\", "/")
    if len(normalized) >= 3 and normalized[1:3] == ":/":
        return LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, normalized)
    if not normalized.startswith("/"):
        normalized = (
            f"/project/{normalized}"
            if normalized.startswith("media/")
            else f"/project/media/{normalized}"
        )
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, normalized)


def project_document_context(path: Path) -> ProjectDocumentContext:
    normalized = str(path.resolve()).replace("\\", "/")
    flavor = MediaPathFlavor.WINDOWS if os_name == "nt" else MediaPathFlavor.POSIX
    return ProjectDocumentContext(flavor, normalized)


def save_project(project: Project, path: Path) -> None:
    context = project_document_context(path)
    path.write_bytes(project_to_bytes(project, target_context=context))


def load_project(path: Path) -> Project:
    return project_from_bytes(
        path.read_bytes(),
        source_context=project_document_context(path),
    )


def round_trip_project(project: Project) -> Project:
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    return project_from_bytes(
        project_to_bytes(project, target_context=context),
        source_context=context,
    )


def load_vector_project(document: dict[str, object]) -> Project:
    return project_from_dict(
        document,
        source_context=ProjectDocumentContext(
            MediaPathFlavor.POSIX, "/project/Edit.movix"
        ),
    )


def snapshot_project(project: Project):
    return create_project_semantic_snapshot(project)


@dataclass(frozen=True, slots=True)
class Scenario:
    project: Project
    asset: Asset
    timeline: Timeline
    editor: TimelineEditor
    video_track: Track
    audio_track: Track
    caption_track: Track


@dataclass(frozen=True, slots=True)
class AvClipScenario:
    project: Project
    asset: Asset
    timeline: Timeline
    editor: TimelineEditor
    video_track: Track
    audio_track: Track
    pair: "AvClipElements"


@dataclass(frozen=True, slots=True)
class AvClipElements:
    """A single composite Clip carrying its Video and Audio Element roles."""

    clip: Clip

    @property
    def id(self) -> str:
        return self.clip.id


def video_baseline(
    stream: VideoStream,
    *,
    width: int = 1_920,
    height: int = 1_080,
    pixel_aspect_ratio: Fraction = Fraction(1, 1),
    display_transform: VideoDisplayTransform | None = None,
    container_stream_index: int | None = None,
    format_stream_id: int = 1,
) -> ExpectedMediaBaseline:
    """Standard admitted baseline for one synthetic test video stream.

    A placed video Clip derives its default composition from admitted media
    facts, so a placement fixture must declare the source geometry it claims.
    The default is the shared scenario canvas (1920×1080, square pixels, no
    display rotation), which makes the documented placement default resolve to
    an exact ``scale = 1`` and keeps older expectations meaningful.
    """

    if not isinstance(stream, VideoStream):
        raise TypeError("video_baseline requires a VideoStream")
    index = (
        stream.binding.container_stream_index
        if container_stream_index is None and stream.binding is not None
        else (0 if container_stream_index is None else container_stream_index)
    )
    return video_baseline_for(
        duration=stream.duration,
        presentation_offset=stream.presentation_offset,
        frame_rate=stream.frame_rate,
        frame_rate_mode=stream.frame_rate_mode,
        width=width,
        height=height,
        pixel_aspect_ratio=pixel_aspect_ratio,
        display_transform=(
            stream.display_transform
            if display_transform is None
            else display_transform
        ),
        container_stream_index=index,
        format_stream_id=format_stream_id,
    )


def video_baseline_for(
    *,
    duration: Time | None = None,
    presentation_offset: Time = Time.zero(),
    frame_rate: FrameRate | None = None,
    frame_rate_mode: VideoFrameRateMode | None = None,
    width: int = 1_920,
    height: int = 1_080,
    pixel_aspect_ratio: Fraction = Fraction(1, 1),
    display_transform: VideoDisplayTransform | None = None,
    container_stream_index: int = 0,
    format_stream_id: int = 1,
) -> ExpectedMediaBaseline:
    """Declared admission facts for one synthetic test video stream."""

    resolved_mode = frame_rate_mode or (
        VideoFrameRateMode.CONSTANT
        if frame_rate is not None
        else VideoFrameRateMode.UNKNOWN
    )
    return ExpectedMediaBaseline(
        "lightweight_file_stream.v0.1",
        "inode:1",
        10,
        20,
        (
            PhysicalStreamSignature(
                container_stream_index,
                format_stream_id,
                StreamKind.VIDEO,
                Fraction(1, 90_000),
                Time.zero(),
                presentation_offset,
                duration,
                resolved_mode,
                frame_rate,
                (
                    VideoDisplayTransform()
                    if display_transform is None
                    else display_transform
                ),
                width,
                height,
                pixel_aspect_ratio,
                None,
            ),
        ),
    )


def make_empty_project(
    *,
    name: str,
    project_id: str,
    edit_rate: FrameRate = FrameRate(25, 1),
) -> Project:
    return Project.create(
        name=name,
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id=project_id,
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )


def make_scenario(
    *,
    source_rate: FrameRate | None = FrameRate(25, 1),
    edit_rate: FrameRate = FrameRate(25, 1),
) -> Scenario:
    project = Project.create(
        name="Contract project",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Camera A",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-a.mp4",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=source_rate,
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
            ),
        ),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1", name="V1", kind=TrackKind.MEDIA
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.MEDIA
    )
    caption_track = insert_caption_track(
        editor, track_id="track-s1", name="S1"
    )
    return Scenario(
        project=project,
        asset=asset,
        timeline=timeline,
        editor=_CompositeScenarioEditor(project),
        video_track=video_track,
        audio_track=audio_track,
        caption_track=caption_track,
    )


def make_av_clip_scenario(
    *,
    edit_rate: FrameRate = FrameRate(25, 1),
    source_rate: FrameRate | None = FrameRate(25, 1),
    video_bound: bool = False,
    audio_bound: bool = False,
    video_presentation_offset: Time = Time.seconds(1),
    audio_presentation_offset: Time = Time.zero(),
    asset_start: Time = Time.seconds(2),
    duration: Time = Time.seconds(4),
    video_duration: Time = Time.seconds(20),
    audio_duration: Time = Time.seconds(20),
) -> AvClipScenario:
    project = Project.create(
        name="Linked contract",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-linked",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Linked camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-av.mp4",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=video_duration,
                frame_rate=source_rate,
                presentation_offset=video_presentation_offset,
                binding=(
                    ContainerStreamBinding(2, StreamKind.VIDEO, 101)
                    if video_bound
                    else None
                ),
            ),
            AudioStream(
                id="audio-0",
                duration=audio_duration,
                sample_rate=48_000,
                presentation_offset=audio_presentation_offset,
                binding=(
                    ContainerStreamBinding(5, StreamKind.AUDIO, 102)
                    if audio_bound
                    else None
                ),
            ),
        ),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    # A composite linked Clip owns its Audio Element, so there is no separate
    # Audio companion Track to create or hide.
    audio_track = video_track
    local_range = TimeRange(Time.zero(), duration)
    clip = Clip(
        "clip-video-left",
        "Camera",
        TimeRange(Time.zero(), duration),
        (
            VideoElement(
                "clip-video-left-video",
                asset.id,
                "video-0",
                TimeRange(asset_start, duration),
                local_range,
                ConformPolicy.NONE,
            ),
            AudioElement(
                "clip-video-left-audio",
                asset.id,
                "audio-0",
                TimeRange(asset_start, duration),
                local_range,
                ConformPolicy.NONE,
            ),
        ),
        primary_element_id="clip-video-left-video",
        compositing=ClipCompositing(),
    )
    editor.insert_clip(video_track.id, clip)
    return AvClipScenario(
        project=project,
        asset=asset,
        timeline=timeline,
        editor=_CompositeLinkedEditor(project),
        video_track=video_track,
        audio_track=audio_track,
        pair=AvClipElements(clip),
    )


@contextmanager
def expect_core_error(
    test_case: TestCase, expected_code: ErrorCode
) -> Iterator[None]:
    with test_case.assertRaises(CoreError) as raised:
        yield
    test_case.assertEqual(raised.exception.code, expected_code)


def item_state(editor: TimelineEditor, track_id: str) -> tuple[object, ...]:
    track = editor.timeline.get_track(track_id)
    return tuple(
        (
            clip.id,
            tuple(
                getattr(element, "source_range", None)
                for element in clip.elements
            ),
            clip.timeline_range,
        )
        for clip in track.items
    )


@dataclass(frozen=True, slots=True)
class CompositeScenario:
    project: Project
    asset: Asset
    timeline: object
    editor: object
    video_track: object
    audio_track: object


class _CompositeScenarioEditor:
    """Test shim exposing the v0.4 scenario editor method names on composite."""

    def __init__(self, project: Project) -> None:
        self.project = project
        self.editor = project.edit_timeline(project.timeline.id)

    def add_track(self, *, track_id, name, kind, index=None, **kwargs):
        track = self.editor.add_track(
            track_id=track_id, name=name, kind=kind, **kwargs
        )
        if index is not None:
            self.editor.reorder_track(track_id, index)
        return track

    def insert_media_clip(
        self,
        *,
        track_id,
        asset_id,
        stream_id,
        at,
        source_range,
        conform=ConformPolicy.NONE,
        clip_id,
        muted=False,
        name=None,
        **kwargs,
    ):
        return insert_media_clip(
            self.editor,
            self.project,
            track_id=track_id,
            clip_id=clip_id,
            asset_id=asset_id,
            stream_id=stream_id,
            at=at,
            source_range=source_range,
            conform=conform,
            muted=muted,
            name=name,
        )

    def move_av_clip(self, clip_id, *, new_start):
        track = self.project.timeline.find_track_for_clip(clip_id)
        return self.editor.move_clip(clip_id, target_track_id=track.id, at=new_start)

    def __getattr__(self, name):
        # Delegate every real editor verb to the wrapped TimelineEditor.
        return getattr(self.__dict__["editor"], name)


def make_composite_scenario(
    *,
    source_rate: FrameRate | None = FrameRate(25, 1),
    edit_rate: FrameRate = FrameRate(25, 1),
) -> CompositeScenario:
    project = Project.create(
        name="Composite contract project",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Camera A",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-a.mp4",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=source_rate,
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = _CompositeScenarioEditor(project)
    video_track = editor.add_track(
        track_id="track-v1", name="V1", kind=TrackKind.MEDIA
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.MEDIA
    )
    insert_caption_track(editor, track_id="track-s1", name="S1")
    return CompositeScenario(
        project=project,
        asset=asset,
        timeline=project.timeline,
        editor=editor,
        video_track=video_track,
        audio_track=audio_track,
    )


@dataclass(frozen=True, slots=True)
class CompositeAvClipScenario:
    project: Project
    asset: Asset
    timeline: object
    editor: object
    video_track: object
    audio_track: object
    pair: AvClipElements


class _CompositeLinkedEditor(_CompositeScenarioEditor):
    def insert_av_clip(
        self,
        *,
        video_track_id,
        audio_track_id,
        asset_id,
        video_stream_id,
        audio_stream_id,
        at,
        asset_source_range,
        video_clip_id,
        audio_clip_id,
        link_id,
        video_conform=ConformPolicy.NONE,
        **kwargs,
    ):
        return insert_av_clip(
            self.editor,
            video_track_id=video_track_id,
            audio_track_id=audio_track_id,
            asset_id=asset_id,
            video_stream_id=video_stream_id,
            audio_stream_id=audio_stream_id,
            at=at,
            asset_source_range=asset_source_range,
            video_clip_id=video_clip_id,
            audio_clip_id=audio_clip_id,
            link_id=link_id,
            video_conform=video_conform,
        )

    def move_av_clip(self, link_id, *, new_start):
        track = self.project.timeline.find_track_for_clip(link_id)
        return self.editor.move_clip(link_id, target_track_id=track.id, at=new_start)


def make_composite_av_clip_scenario(
    *,
    edit_rate: FrameRate = FrameRate(25, 1),
    source_rate: FrameRate | None = FrameRate(25, 1),
    video_bound: bool = False,
    audio_bound: bool = False,
    video_presentation_offset: Time = Time.seconds(1),
    audio_presentation_offset: Time = Time.zero(),
    asset_start: Time = Time.seconds(2),
    duration: Time = Time.seconds(4),
    video_duration: Time = Time.seconds(20),
    audio_duration: Time = Time.seconds(20),
) -> CompositeAvClipScenario:
    project = Project.create(
        name="Composite linked contract",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-linked",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Linked camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/camera-av.mp4",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=video_duration,
                frame_rate=source_rate,
                presentation_offset=video_presentation_offset,
                binding=(
                    ContainerStreamBinding(2, StreamKind.VIDEO, 101)
                    if video_bound
                    else None
                ),
            ),
            AudioStream(
                id="audio-0",
                duration=audio_duration,
                sample_rate=48_000,
                presentation_offset=audio_presentation_offset,
                binding=(
                    ContainerStreamBinding(5, StreamKind.AUDIO, 102)
                    if audio_bound
                    else None
                ),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = _CompositeLinkedEditor(project)
    video_track = editor.add_track(
        track_id="track-v1", name="V1", kind=TrackKind.MEDIA
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.MEDIA
    )
    pair = editor.insert_av_clip(
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id=asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(asset_start, duration),
        video_clip_id="clip-video-left",
        audio_clip_id="clip-audio-left",
        link_id="link-left",
    )
    return CompositeAvClipScenario(
        project=project,
        asset=asset,
        timeline=project.timeline,
        editor=editor,
        video_track=video_track,
        audio_track=audio_track,
        pair=pair,
    )
