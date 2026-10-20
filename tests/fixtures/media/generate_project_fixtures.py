"""Generate the current v0.10 media Project fixtures without encoding media."""

from __future__ import annotations
from tests.core.support import insert_av_clip, insert_media_clip

import argparse
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from os import name as os_name
from pathlib import Path

from movix.core import (
    AudioElementMix,
    AudioStream,
    ColorInterpretationOrigin,
    VideoColorInterpretation,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, VideoElement
from movix.core import Project
from movix.core.enums import ConformPolicy
from movix.media import observe_video_color


DEFAULT_OUTPUT_DIRECTORY = Path(__file__).parent
_LANDSCAPE_SETTINGS = ProgramSettings(
    FrameRate(25, 1),
    ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
)


class _Editor:
    """Fixture-local wrapper mapping fixture verbs onto the real editor.

    It intentionally owns no graph-building algebra: every Clip and Element is
    assembled by the official ``tests.core.support`` helpers / Core
    ``TimelineEditor`` so fixtures cannot drift from production semantics.
    """

    def __init__(self, project: Project) -> None:
        self.project = project
        self._editor = project.edit_timeline(project.timeline.id)

    @property
    def timeline(self):
        return self._editor.timeline

    def insert_clip(self, track_id, clip):
        return self._editor.insert_clip(track_id, clip)

    def remove_clip(self, clip_id):
        return self._editor.remove_clip(clip_id)

    def add_track(self, *, track_id, name, kind, **kwargs):
        resolved = (
            TrackKind.SUBTITLE if kind is TrackKind.SUBTITLE else TrackKind.MEDIA
        )
        return self._editor.add_track(
            track_id=track_id, name=name, kind=resolved, **kwargs
        )

    def insert_media_clip(self, **kwargs):
        return insert_media_clip(self._editor, self.project, **kwargs)

    def insert_av_clip(self, **kwargs):
        return insert_av_clip(self._editor, **kwargs)


def _local_target(path: Path) -> LocalSemanticMediaTarget:
    flavor = MediaPathFlavor.WINDOWS if os_name == "nt" else MediaPathFlavor.POSIX
    return LocalSemanticMediaTarget(flavor, str(path.resolve()).replace("\\", "/"))


def _project(
    *,
    name: str,
    project_id: str,
    sequence_id: str,
    timeline_id: str,
    timeline_name: str,
) -> Project:
    return Project.create(
        name=name,
        sequence_name="Program",
        timeline_name=timeline_name,
        program_settings=_LANDSCAPE_SETTINGS,
        project_id=project_id,
        sequence_id=sequence_id,
        timeline_id=timeline_id,
    )


def _confirm_missing_colors(project: Project) -> None:
    """Persist the explicit confirmation a user must give for untagged media.

    Fixture Projects represent saved user state; untagged video without a
    confirmed interpretation would now be rejected by Program admission.
    """

    for asset in project.assets:
        for stream in asset.streams:
            if stream.kind is not StreamKind.VIDEO or stream.binding is None:
                continue
            path = Path(asset.semantic_media_target.normalized_absolute_path)
            if not path.is_file():
                continue
            facts = observe_video_color(
                path, stream.binding.container_stream_index
            )
            if facts.state.value != "missing":
                continue
            project.set_color_interpretation(
                VideoColorInterpretation(
                    asset.id,
                    stream.id,
                    origin=ColorInterpretationOrigin.CONFIRMED,
                    confirmed_fields=facts.missing_fields,
                    source_size_bytes=facts.media_size_bytes,
                    source_modified_time_ns=facts.media_modified_time_ns,
                )
            )


def build_preview_project(media_path: Path) -> Project:
    project = _project(
        name="Movix v0.8.3 Real Preview Fixture",
        project_id="project-real-preview",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
        timeline_name="Real Preview Acceptance",
    )
    project.add_asset(
        asset_id="asset-preview",
        name="Generated frame-number video",
        semantic_media_target=_local_target(media_path),
        streams=(
            VideoStream(
                id="video-preview",
                duration=Time.seconds(2),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
    )
    editor = _Editor(project)
    base = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    overlay = editor.add_track(
        track_id="track-v2",
        name="V2 visible overlay",
        kind=TrackKind.MEDIA,
    )
    for clip_id, name, at, source_start, duration in (
        ("clip-base-a", "Base crop A", Time.zero(), Time(1, 5), Time(3, 5)),
        ("clip-base-b", "Base crop B", Time.seconds(1), Time.seconds(1), Time(2, 5)),
        ("clip-base-c", "Adjacent crop C", Time(7, 5), Time(3, 5), Time(2, 5)),
    ):
        insert_media_clip(editor, editor.project,
            track_id=base.id,
            asset_id="asset-preview",
            stream_id="video-preview",
            at=at,
            source_range=TimeRange(source_start, duration),
            name=name,
            clip_id=clip_id,
        )
    insert_media_clip(editor, editor.project,
        track_id=overlay.id,
        asset_id="asset-preview",
        stream_id="video-preview",
        at=Time(1, 5),
        source_range=TimeRange(Time(7, 5), Time(8, 25)),
        name="Upper-track crop",
        clip_id="clip-overlay",
    )
    return project


def build_linked_av_project(media_path: Path) -> Project:
    project = _project(
        name="Movix Linked A/V Bound Sample",
        project_id="project-main",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
        timeline_name="Main",
    )
    project.add_asset(
        asset_id="asset-main",
        name="Bound multistream A/V",
        semantic_media_target=_local_target(media_path),
        streams=(
            VideoStream(
                id="video-stream-0",
                duration=Time(12, 25),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-stream-1",
                duration=Time(213, 500),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
            VideoStream(
                id="video-stream-2",
                duration=Time(12, 25),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(2, StreamKind.VIDEO, 3),
            ),
            AudioStream(
                id="audio-stream-3",
                duration=Time(10_231, 22_050),
                sample_rate=44_100,
                binding=ContainerStreamBinding(3, StreamKind.AUDIO, 4),
            ),
        ),
    )
    editor = _Editor(project)
    # The composite Clip owns its Audio Element, so no separate empty A1
    # Track is materialized for this bound sample.
    video = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    for video_id, audio_id, link_id, at, source_start, duration in (
        (
            "clip-video-1",
            "clip-audio-1",
            "link-av-1",
            Time.zero(),
            Time.zero(),
            Time(1, 25),
        ),
        (
            "8b8cda5a-0d4a-4416-9b26-483f8c550d51",
            "7afdbd21-da46-4a0a-ba13-6a409c9edb37",
            "c138e59a-339a-408b-9a97-c97cc11d81fc",
            Time(7, 25),
            Time.zero(),
            Time(3, 25),
        ),
        (
            "854a3c7a-785c-4936-bfa5-e8122b676357",
            "69518469-f991-41b9-9cb3-ad8e35614b29",
            "db536ea3-e51d-4103-9366-a3c5b52e7d84",
            Time(58, 25),
            Time(3, 25),
            Time(8, 25),
        ),
    ):
        insert_av_clip(editor,
            video_track_id=video.id,
            asset_id="asset-main",
            video_stream_id="video-stream-2",
            audio_stream_id="audio-stream-3",
            at=at,
            asset_source_range=TimeRange(source_start, duration),
            video_clip_id=video_id,
            audio_clip_id=audio_id,
            link_id=link_id,
            video_name="Bound multistream A/V",
            audio_name="Bound multistream A/V audio",
        )
    _confirm_missing_colors(project)
    return project


def build_linked_av_unbound_project(media_path: Path) -> Project:
    project = _project(
        name="Movix Linked A/V Unbound Sample",
        project_id="project-unbound",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
        timeline_name="Main",
    )
    project.add_asset(
        asset_id="asset-main",
        name="Unbound A/V",
        semantic_media_target=_local_target(media_path),
        streams=(
            VideoStream(id="video-unbound", duration=Time(12, 25)),
            AudioStream(
                id="audio-unbound",
                duration=Time(10_231, 22_050),
                sample_rate=44_100,
            ),
        ),
    )
    editor = _Editor(project)
    video = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    audio = editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.MEDIA)
    insert_av_clip(editor,
        video_track_id=video.id,
        audio_track_id=audio.id,
        asset_id="asset-main",
        video_stream_id="video-unbound",
        audio_stream_id="audio-unbound",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time(10, 25)),
        video_clip_id="clip-video-1",
        audio_clip_id="clip-audio-1",
        link_id="link-av-1",
        video_name="Unbound A/V",
        audio_name="Unbound A/V audio",
    )
    return project


def build_av_sync_project(
    media_path: Path,
    *,
    include_links: bool = True,
) -> Project:
    project = _project(
        name="v0.10 A/V sync preview",
        project_id="sync-project",
        sequence_id="sync-sequence",
        timeline_id="sync-timeline",
        timeline_name="Hard cut and gap",
    )
    project.add_asset(
        asset_id="sync-asset",
        name="Flash and tone markers",
        semantic_media_target=_local_target(media_path),
        streams=(
            VideoStream(
                id="video-stream-0",
                duration=Time.seconds(32),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-stream-1",
                duration=Time.seconds(32),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = _Editor(project)
    video = editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    audio = editor.add_track(track_id="a1", name="A1", kind=TrackKind.MEDIA)
    for suffix, at, source_start, duration in (
        ("a", Time.zero(), Time.zero(), Time.seconds(10)),
        ("b", Time(262, 25), Time.seconds(10), Time.seconds(10)),
        ("c", Time(512, 25), Time.seconds(22), Time(238, 25)),
    ):
        source_range = TimeRange(source_start, duration)
        if include_links:
            insert_av_clip(editor,
                video_track_id=video.id,
                audio_track_id=audio.id,
                asset_id="sync-asset",
                video_stream_id="video-stream-0",
                audio_stream_id="audio-stream-1",
                at=at,
                asset_source_range=source_range,
                video_clip_id=f"video-{suffix}",
                audio_clip_id=f"audio-{suffix}",
                link_id=f"link-{suffix}",
            )
        else:
            insert_media_clip(editor, editor.project,
                track_id=video.id,
                asset_id="sync-asset",
                stream_id="video-stream-0",
                at=at,
                source_range=source_range,
                clip_id=f"video-{suffix}",
            )
            insert_media_clip(editor, editor.project,
                track_id=audio.id,
                asset_id="sync-asset",
                stream_id="audio-stream-1",
                at=at,
                source_range=source_range,
                clip_id=f"audio-{suffix}",
            )
    return project


def build_audio_only_project(media_path: Path) -> Project:
    project = _project(
        name="Movix Audio-only Acceptance",
        project_id="audio-only-project",
        sequence_id="audio-only-sequence",
        timeline_id="audio-only-timeline",
        timeline_name="Audio-only Program",
    )
    project.add_asset(
        asset_id="audio-only-asset",
        name="A/V fixture audio stream",
        semantic_media_target=_local_target(media_path),
        streams=(
            AudioStream(
                id="audio-only-stream",
                duration=Time.seconds(32),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = _Editor(project)
    audio = editor.add_track(
        track_id="audio-only-a1",
        name="A1",
        kind=TrackKind.MEDIA,
    )
    insert_media_clip(editor, editor.project,
        track_id=audio.id,
        asset_id="audio-only-asset",
        stream_id="audio-only-stream",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
        name="Audio-only program",
        clip_id="audio-only-clip",
    )
    return project


def build_independent_audio_project(media_path: Path) -> Project:
    project = _project(
        name="Movix Independent Audio Acceptance",
        project_id="independent-audio-project",
        sequence_id="independent-audio-sequence",
        timeline_id="independent-audio-timeline",
        timeline_name="Independent Audio Program",
    )
    project.add_asset(
        asset_id="independent-audio-asset",
        name="A/V fixture independent audio",
        semantic_media_target=_local_target(media_path),
        streams=(
            VideoStream(
                id="independent-video-stream",
                duration=Time.seconds(32),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="independent-audio-stream",
                duration=Time.seconds(32),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = _Editor(project)
    video = editor.add_track(
        track_id="independent-v1",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    audio = editor.add_track(
        track_id="independent-a1",
        name="A1",
        kind=TrackKind.MEDIA,
    )
    program_range = TimeRange(Time.zero(), Time.seconds(10))
    insert_media_clip(editor, editor.project,
        track_id=video.id,
        asset_id="independent-audio-asset",
        stream_id="independent-video-stream",
        at=Time.zero(),
        source_range=program_range,
        name="Independent video program",
        clip_id="independent-video-clip",
    )
    insert_media_clip(editor, editor.project,
        track_id=audio.id,
        asset_id="independent-audio-asset",
        stream_id="independent-audio-stream",
        at=Time.zero(),
        source_range=program_range,
        name="Independent audio program",
        clip_id="independent-audio-clip",
    )
    return project


def build_multi_audio_project(media_path: Path) -> Project:
    project = _project(
        name="Movix Multi-audio Acceptance",
        project_id="multi-audio-project",
        sequence_id="multi-audio-sequence",
        timeline_id="multi-audio-timeline",
        timeline_name="Multi-audio Program",
    )
    project.add_asset(
        asset_id="multi-audio-asset",
        name="A/V fixture mix source",
        semantic_media_target=_local_target(media_path),
        streams=(
            AudioStream(
                id="multi-audio-stream",
                duration=Time.seconds(32),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = _Editor(project)
    first = editor.add_track(
        track_id="multi-audio-a1",
        name="A1",
        kind=TrackKind.MEDIA,
    )
    second = editor.add_track(
        track_id="multi-audio-a2",
        name="A2",
        kind=TrackKind.MEDIA,
    )
    insert_media_clip(editor, editor.project,
        track_id=first.id,
        asset_id="multi-audio-asset",
        stream_id="multi-audio-stream",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
        name="First audio contribution",
        clip_id="multi-audio-clip-a1",
    )
    insert_media_clip(editor, editor.project,
        track_id=second.id,
        asset_id="multi-audio-asset",
        stream_id="multi-audio-stream",
        at=Time.seconds(2),
        source_range=TimeRange(Time(9, 2), Time.seconds(3)),
        name="Second audio contribution",
        clip_id="multi-audio-clip-a2",
    )
    return project


def build_smoke_b_project(media_path: Path) -> Project:
    project = Project.create(
        name="Smoke B Portrait",
        sequence_name="Program",
        timeline_name="Smoke Timeline",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
        ),
        project_id="smoke-b",
        sequence_id="smoke-b-sequence",
        timeline_id="smoke-b-timeline",
    )
    project.add_asset(
        asset_id="smoke-b-asset",
        name="Smoke B Portrait bound A/V",
        semantic_media_target=_local_target(media_path),
        streams=(
            VideoStream(
                id="video-stream-0",
                duration=Time.seconds(32),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-stream-1",
                duration=Time.seconds(32),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = _Editor(project)
    video = editor.add_track(
        track_id="smoke-b-v1",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    audio = editor.add_track(
        track_id="smoke-b-a1",
        name="A1",
        kind=TrackKind.MEDIA,
    )
    for suffix, at, source_start in (
        ("1", Time.zero(), Time.zero()),
        ("2", Time.seconds(10), Time.seconds(10)),
        ("3", Time.seconds(18), Time.seconds(22)),
    ):
        insert_av_clip(editor,
            video_track_id=video.id,
            audio_track_id=audio.id,
            asset_id="smoke-b-asset",
            video_stream_id="video-stream-0",
            audio_stream_id="audio-stream-1",
            at=at,
            asset_source_range=TimeRange(source_start, Time.seconds(8)),
            video_clip_id=f"smoke-b-video-{suffix}",
            audio_clip_id=f"smoke-b-audio-{suffix}",
            link_id=f"smoke-b-link-{suffix}",
            video_name=f"Smoke B Portrait Clip {suffix}",
            audio_name=f"Smoke B Portrait Audio {suffix}",
        )
    return project


def build_audio_mix_controls_project(media_path: Path) -> Project:
    """Saved smoke state with a detached, offset Audio Element."""
    project = build_multi_audio_project(media_path)
    editor = project.edit_timeline(project.timeline.id)
    clip = project.timeline.get_clip("multi-audio-clip-a1")
    first = clip.elements[0]
    extra = replace(
        first, id="audio-mix-second-element",
        mix=AudioElementMix(Fraction(-6), (0, 0)),
    )
    editor.remove_clip(clip.id)
    editor.insert_clip("multi-audio-a1", Clip(
        clip.id, clip.name, clip.timeline_range, (first, extra),
        primary_element_id=first.id,
    ))
    detached_clip_id = "ddac47c7-0958-4f5d-8a94-5df66f1d4a4b"
    detached_track_id = "91c5e561-eb56-4816-b2fb-47d4e810ff55"
    editor.detach_clip(
        clip.id, (extra.id,),
        new_clip_ids=(detached_clip_id,),
        new_track_ids=(detached_track_id,),
        new_track_names=("A1",),
    )
    editor.move_clip(
        detached_clip_id,
        target_track_id=detached_track_id,
        at=Time(104, 25),
    )
    return project


def generate_projects(output_directory: Path) -> tuple[Path, ...]:
    output_directory.mkdir(parents=True, exist_ok=True)
    fixtures = (
        (
            "preview_project.movix.json",
            build_preview_project(output_directory / "preview_25fps.mp4"),
        ),
        (
            "linked_av_project.movix.json",
            build_linked_av_project(output_directory / "av_multistream.mp4"),
        ),
        (
            "linked_av_unbound_project.movix.json",
            build_linked_av_unbound_project(output_directory / "av_multistream.mp4"),
        ),
        (
            "av_sync_preview_project.movix.json",
            build_av_sync_project(output_directory / "av_sync_preview.mp4"),
        ),
        (
            "audio_only_project.movix.json",
            build_audio_only_project(output_directory / "av_sync_preview.mp4"),
        ),
        (
            "independent_audio_project.movix.json",
            build_independent_audio_project(
                output_directory / "av_sync_preview.mp4"
            ),
        ),
        (
            "av_sync_unlinked_project.movix.json",
            build_av_sync_project(
                output_directory / "av_sync_preview.mp4",
                include_links=False,
            ),
        ),
        (
            "multi_audio_project.movix.json",
            build_multi_audio_project(output_directory / "av_sync_preview.mp4"),
        ),
        (
            "audio_mix_controls_project.movix.json",
            build_audio_mix_controls_project(
                output_directory / "av_sync_preview.mp4",
            ),
        ),
    )
    paths = []
    for name, project in fixtures:
        path = output_directory / name
        _confirm_missing_colors(project)
        project.save_json(path)
        paths.append(path)
    return tuple(paths)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-directory",
        type=Path,
        default=DEFAULT_OUTPUT_DIRECTORY,
    )
    parser.add_argument(
        "--smoke-b-project",
        type=Path,
        help="rebuild only the explicitly named local B smoke Project",
    )
    args = parser.parse_args()
    if args.smoke_b_project is not None:
        path = args.smoke_b_project.resolve()
        build_smoke_b_project(path.parent / "media" / "shared.mp4").save_json(path)
        print(f"{sha256(path.read_bytes()).hexdigest()}  {path}")
        return 0
    for path in generate_projects(args.output_directory):
        print(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
