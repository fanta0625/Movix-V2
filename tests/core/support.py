from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from copy import deepcopy
from typing import Iterator
from typing import Any
from unittest import TestCase

from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    LinkedAVClips,
    ProgramCanvas,
    ProgramSettings,
    ProjectMigrationIntent,
    ProjectMigrationMode,
    Project,
    StreamKind,
    Time,
    TimeRange,
    Timeline,
    TimelineEditor,
    Track,
    TrackKind,
    VideoStream,
    migrate_legacy_project,
)
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor
from movix.core._project_document_fields import (
    _link_document,
    _metadata_document,
    _rate_document,
    _stream_document,
    _track_document,
)
from movix.core.models import (
    MediaClip as LegacyMediaClip,
    Project as LegacyProject,
    TextClip as LegacyTextClip,
)


@dataclass(frozen=True, slots=True)
class Scenario:
    project: Project
    asset: Asset
    timeline: Timeline
    editor: TimelineEditor
    video_track: Track
    audio_track: Track
    subtitle_track: Track


@dataclass(frozen=True, slots=True)
class LinkedAVScenario:
    project: Project
    asset: Asset
    timeline: Timeline
    editor: TimelineEditor
    video_track: Track
    audio_track: Track
    pair: LinkedAVClips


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


def migrate_vector_project(document: dict[str, Any]) -> Project:
    """Explicitly migrate one historical single-graph test vector to v0.3."""
    timelines = document["timelines"]
    if len(timelines) != 1:
        raise ValueError("vector helper requires exactly one explicit Timeline")
    timeline = timelines[0]
    rate = timeline["edit_rate"]
    return migrate_legacy_project(
        document,
        source_context=ProjectDocumentContext(
            MediaPathFlavor.POSIX, "/project/Edit.mov"
        ),
        intent=ProjectMigrationIntent(
            mode=ProjectMigrationMode.USE_EXISTING_GRAPH,
            sequence_id="sequence-vector",
            sequence_name="Program",
            timeline_id=timeline["id"],
            timeline_name=None,
            program_settings=ProgramSettings(
                FrameRate(rate["numerator"], rate["denominator"]),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
        ),
    ).project


def legacy_project_to_dict(
    project: LegacyProject,
    *,
    asset_locators: Mapping[str, str],
) -> dict[str, Any]:
    """Serialize a legacy fixture using caller-supplied historical locators.

    This helper intentionally does not inspect semantic media targets.  Legacy
    fixture documents must state the exact URI grammar they are exercising.
    """

    if not isinstance(project, LegacyProject):
        raise TypeError("project must be a legacy Project")
    expected_ids = {asset.id for asset in project.assets}
    if set(asset_locators) != expected_ids:
        raise AssertionError("asset_locators must cover exactly the Project assets")
    if any(not isinstance(locator, str) or not locator for locator in asset_locators.values()):
        raise AssertionError("legacy asset locators must be non-empty strings")
    return {
        "schema": "movix.project.v0.2",
        "id": project.id,
        "name": project.name,
        "main_timeline_id": project.main_timeline_id,
        "metadata": deepcopy(dict(project.metadata)),
        "assets": [
            _legacy_asset_to_dict(asset, asset_locators[asset.id])
            for asset in project.assets
        ],
        "timelines": [_legacy_timeline_to_dict(timeline) for timeline in project.timelines],
    }


def legacy_v03_project_to_dict(
    project: Project,
    *,
    asset_locators: Mapping[str, str],
) -> dict[str, Any]:
    """Serialize a v0.3 fixture using caller-supplied historical locators."""

    if not isinstance(project, Project):
        raise TypeError("project must be a target Project")
    expected_ids = {asset.id for asset in project.assets}
    if set(asset_locators) != expected_ids:
        raise AssertionError("asset_locators must cover exactly the Project assets")
    if any(not isinstance(locator, str) or not locator for locator in asset_locators.values()):
        raise AssertionError("v0.3 asset locators must be non-empty strings")
    settings = project.sequence.program_settings
    canvas = settings.canvas
    return {
        "schema": "movix.project.v0.3",
        "id": project.id,
        "name": project.name,
        "metadata": _metadata_document(project.metadata),
        "assets": [
            {
                "id": asset.id,
                "name": asset.name,
                "uri": asset_locators[asset.id],
                "metadata": _metadata_document(asset.metadata),
                "streams": [_stream_document(stream) for stream in asset.streams],
            }
            for asset in project.assets
        ],
        "sequence": {
            "id": project.sequence.id,
            "name": project.sequence.name,
            "timeline_id": project.sequence.timeline_id,
            "program_settings": {
                "edit_rate": _rate_document(settings.edit_rate),
                "canvas": {
                    "width_pixels": canvas.width_pixels,
                    "height_pixels": canvas.height_pixels,
                    "pixel_aspect_ratio": {
                        "numerator": canvas.pixel_aspect_ratio.numerator,
                        "denominator": canvas.pixel_aspect_ratio.denominator,
                    },
                },
            },
        },
        "timeline": {
            "id": project.timeline.id,
            "name": project.timeline.name,
            "metadata": _metadata_document(project.timeline.metadata),
            "tracks": [_track_document(track) for track in project.timeline.tracks],
            "av_clip_links": [
                _link_document(link) for link in project.timeline.av_clip_links
            ],
        },
    }


def _legacy_asset_to_dict(asset: object, locator: str) -> dict[str, Any]:
    return {
        "id": asset.id,
        "name": asset.name,
        "uri": locator,
        "metadata": deepcopy(dict(asset.metadata)),
        "streams": [_legacy_stream_to_dict(stream) for stream in asset.streams],
    }


def _legacy_stream_to_dict(stream: object) -> dict[str, Any]:
    result: dict[str, Any] = {
        "kind": stream.kind.value,
        "id": stream.id,
        "duration": _legacy_optional_time(stream.duration),
        "presentation_offset": _legacy_time(stream.presentation_offset),
    }
    if isinstance(stream, VideoStream):
        result["frame_rate_mode"] = stream.frame_rate_mode.value
        result["frame_rate"] = (
            None if stream.frame_rate is None else _legacy_rate(stream.frame_rate)
        )
        result["display_transform"] = {
            "rotation_degrees_cw": stream.display_transform.rotation_degrees_cw,
            "mirrored_horizontally": stream.display_transform.mirrored_horizontally,
        }
    else:
        result["sample_rate"] = stream.sample_rate
    binding = stream.binding
    result["binding"] = (
        None
        if binding is None
        else {
            "type": "container_stream",
            "container_stream_index": binding.container_stream_index,
            "kind": binding.kind.value,
            "format_stream_id": binding.format_stream_id,
        }
    )
    result["metadata"] = deepcopy(dict(stream.metadata))
    return result


def _legacy_timeline_to_dict(timeline: object) -> dict[str, Any]:
    return {
        "id": timeline.id,
        "name": timeline.name,
        "edit_rate": _legacy_rate(timeline.edit_rate),
        "metadata": deepcopy(dict(timeline.metadata)),
        "tracks": [_legacy_track_to_dict(track) for track in timeline.tracks],
        "av_clip_links": [
            {
                "id": link.id,
                "video_clip_id": link.video_clip_id,
                "audio_clip_id": link.audio_clip_id,
            }
            for link in timeline.av_clip_links
        ],
    }


def _legacy_track_to_dict(track: object) -> dict[str, Any]:
    return {
        "id": track.id,
        "name": track.name,
        "kind": track.kind.value,
        "metadata": deepcopy(dict(track.metadata)),
        "items": [_legacy_item_to_dict(item) for item in track.items],
    }


def _legacy_item_to_dict(item: object) -> dict[str, Any]:
    if isinstance(item, LegacyMediaClip):
        return {
            "type": "media",
            "id": item.id,
            "name": item.name,
            "asset_id": item.asset_id,
            "stream_id": item.stream_id,
            "source_range": _legacy_range(item.source_range),
            "timeline_range": _legacy_range(item.timeline_range),
            "conform": item.conform.value,
            "metadata": deepcopy(dict(item.metadata)),
        }
    if isinstance(item, LegacyTextClip):
        return {
            "type": "text",
            "id": item.id,
            "name": item.name,
            "text": item.text,
            "timeline_range": _legacy_range(item.timeline_range),
            "metadata": deepcopy(dict(item.metadata)),
        }
    raise TypeError(f"unsupported legacy TimelineItem: {type(item).__name__}")


def _legacy_time(value: Time) -> dict[str, int]:
    return {"value": value.value, "timescale": value.timescale}


def _legacy_optional_time(value: Time | None) -> dict[str, int] | None:
    return None if value is None else _legacy_time(value)


def _legacy_rate(value: FrameRate) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _legacy_range(value: TimeRange) -> dict[str, Any]:
    return {"start": _legacy_time(value.start), "duration": _legacy_time(value.duration)}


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
        track_id="track-v1", name="V1", kind=TrackKind.VIDEO
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.AUDIO
    )
    subtitle_track = editor.add_track(
        track_id="track-s1", name="S1", kind=TrackKind.SUBTITLE
    )
    return Scenario(
        project=project,
        asset=asset,
        timeline=timeline,
        editor=editor,
        video_track=video_track,
        audio_track=audio_track,
        subtitle_track=subtitle_track,
    )


def make_linked_av_scenario(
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
) -> LinkedAVScenario:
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
        kind=TrackKind.VIDEO,
    )
    audio_track = editor.add_track(
        track_id="track-a1",
        name="A1",
        kind=TrackKind.AUDIO,
    )
    pair = editor.insert_linked_av_clips(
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
        video_name="Camera",
        audio_name="Camera audio",
        video_metadata={"movix.test": {"take": 1}},
        audio_metadata={"movix.test": {"channels": [1, 2]}},
    )
    return LinkedAVScenario(
        project=project,
        asset=asset,
        timeline=timeline,
        editor=editor,
        video_track=video_track,
        audio_track=audio_track,
        pair=pair,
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
        (item.id, getattr(item, "source_range", None), item.timeline_range)
        for item in track.items
    )
