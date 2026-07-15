from __future__ import annotations

from copy import deepcopy

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    PROJECT_JSON_LEGACY_SCHEMAS,
    PROJECT_JSON_SCHEMA,
    PROJECT_JSON_SUPPORTED_SCHEMAS,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)


def _make_v02_linked_project() -> Project:
    project = Project.create(name="Project JSON v0.2", project_id="project-v02")
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        uri="media/camera.mp4",
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(8),
                frame_rate_mode=VideoFrameRateMode.VARIABLE,
                presentation_offset=Time(1, 10),
                display_transform=VideoDisplayTransform(90, True),
                binding=ContainerStreamBinding(2, StreamKind.VIDEO, 11),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(8),
                sample_rate=48_000,
                presentation_offset=Time.zero(),
                binding=None,
            ),
        ),
    )
    timeline = project.create_timeline(
        timeline_id="timeline-1",
        name="Main",
        edit_rate=FrameRate(25, 1),
    )
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="track-v1", name="V1", kind=TrackKind.VIDEO
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.AUDIO
    )
    editor.insert_linked_av_clips(
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time(1, 10), Time.seconds(2)),
        video_clip_id="clip-video",
        audio_clip_id="clip-audio",
        link_id="link-1",
    )
    project.set_main_timeline(timeline.id)
    return project


def _legacy_v01_project() -> dict[str, object]:
    return {
        "schema": "movix.project.v0.1",
        "id": "project-v01",
        "name": "Legacy",
        "main_timeline_id": "timeline-1",
        "metadata": {},
        "assets": [
            {
                "id": "asset-1",
                "name": "Camera",
                "uri": "media/camera.mp4",
                "metadata": {},
                "streams": [
                    {
                        "kind": "video",
                        "id": "video-0",
                        "duration": {"value": 10, "timescale": 1},
                        "frame_rate": {"numerator": 25, "denominator": 1},
                        "metadata": {},
                        "presentation_offset": {"value": 9, "timescale": 1},
                        "binding": {
                            "type": "container_stream",
                            "container_stream_index": 7,
                            "kind": "video",
                            "format_stream_id": 8,
                        },
                        "display_transform": {
                            "rotation_degrees_cw": 90,
                            "mirrored_horizontally": True,
                        },
                    },
                    {
                        "kind": "audio",
                        "id": "audio-0",
                        "duration": {"value": 10, "timescale": 1},
                        "sample_rate": 48_000,
                        "metadata": {},
                    },
                ],
            }
        ],
        "timelines": [
            {
                "id": "timeline-1",
                "name": "Main",
                "edit_rate": {"numerator": 25, "denominator": 1},
                "metadata": {},
                "tracks": [
                    {
                        "id": "track-v1",
                        "name": "V1",
                        "kind": "video",
                        "metadata": {},
                        "items": [
                            {
                                "type": "media",
                                "id": "clip-video",
                                "name": "Video",
                                "asset_id": "asset-1",
                                "stream_id": "video-0",
                                "source_range": {
                                    "start": {"value": 1, "timescale": 1},
                                    "duration": {"value": 2, "timescale": 1},
                                },
                                "timeline_range": {
                                    "start": {"value": 0, "timescale": 1},
                                    "duration": {"value": 2, "timescale": 1},
                                },
                                "conform": "none",
                                "metadata": {},
                            }
                        ],
                    },
                    {
                        "id": "track-a1",
                        "name": "A1",
                        "kind": "audio",
                        "metadata": {},
                        "items": [
                            {
                                "type": "media",
                                "id": "clip-audio",
                                "name": "Audio",
                                "asset_id": "asset-1",
                                "stream_id": "audio-0",
                                "source_range": {
                                    "start": {"value": 1, "timescale": 1},
                                    "duration": {"value": 2, "timescale": 1},
                                },
                                "timeline_range": {
                                    "start": {"value": 0, "timescale": 1},
                                    "duration": {"value": 2, "timescale": 1},
                                },
                                "conform": "none",
                                "metadata": {},
                            }
                        ],
                    },
                ],
                "av_clip_links": [
                    {
                        "id": "legacy-lookalike-link",
                        "video_clip_id": "clip-video",
                        "audio_clip_id": "clip-audio",
                    }
                ],
            }
        ],
    }


def test_schema_constants_expose_current_and_legacy_read_support() -> None:
    assert PROJECT_JSON_SCHEMA == "movix.project.v0.2"
    assert PROJECT_JSON_LEGACY_SCHEMAS == ("movix.project.v0.1",)
    assert PROJECT_JSON_SUPPORTED_SCHEMAS == (
        "movix.project.v0.2",
        "movix.project.v0.1",
    )


def test_v02_writer_emits_all_canonical_stream_and_link_fields() -> None:
    data = _make_v02_linked_project().to_dict()
    asset = data["assets"][0]  # type: ignore[index]
    video = asset["streams"][0]  # type: ignore[index]
    audio = asset["streams"][1]  # type: ignore[index]
    timeline = data["timelines"][0]  # type: ignore[index]

    assert data["schema"] == "movix.project.v0.2"
    assert video["presentation_offset"] == {"value": 1, "timescale": 10}
    assert video["frame_rate_mode"] == "variable"
    assert video["frame_rate"] is None
    assert video["display_transform"] == {
        "rotation_degrees_cw": 90,
        "mirrored_horizontally": True,
    }
    assert video["binding"] == {
        "type": "container_stream",
        "container_stream_index": 2,
        "kind": "video",
        "format_stream_id": 11,
    }
    assert audio["presentation_offset"] == {"value": 0, "timescale": 1}
    assert audio["binding"] is None
    assert timeline["av_clip_links"] == [
        {
            "id": "link-1",
            "video_clip_id": "clip-video",
            "audio_clip_id": "clip-audio",
        }
    ]


def test_v02_round_trip_preserves_mixed_binding_and_link() -> None:
    project = _make_v02_linked_project()
    data = project.to_dict()

    restored = Project.from_dict(deepcopy(data))

    assert restored.to_dict() == data
    restored_asset = restored.get_asset("asset-1")
    assert restored_asset.get_stream("video-0").binding is not None  # type: ignore[union-attr]
    assert restored_asset.get_stream("audio-0").binding is None  # type: ignore[union-attr]
    assert restored.get_timeline("timeline-1").get_av_clip_link("link-1").id == "link-1"


def test_v01_load_migrates_only_legacy_semantics_and_writes_v02() -> None:
    restored = Project.from_dict(_legacy_v01_project())
    video = restored.get_asset("asset-1").get_stream("video-0")
    audio = restored.get_asset("asset-1").get_stream("audio-0")
    timeline = restored.get_timeline("timeline-1")

    assert video.presentation_offset == Time.zero()  # type: ignore[union-attr]
    assert video.binding is None  # type: ignore[union-attr]
    assert video.frame_rate_mode is VideoFrameRateMode.CONSTANT  # type: ignore[union-attr]
    assert video.display_transform == VideoDisplayTransform()  # type: ignore[union-attr]
    assert audio.presentation_offset == Time.zero()  # type: ignore[union-attr]
    assert audio.binding is None  # type: ignore[union-attr]
    assert timeline.av_clip_links == ()
    assert restored.to_dict()["schema"] == "movix.project.v0.2"


def test_v01_reader_still_rejects_a_v01_invalid_audio_sample_boundary() -> None:
    data = _legacy_v01_project()
    audio_clip = data["timelines"][0]["tracks"][1]["items"][0]  # type: ignore[index]
    audio_clip["source_range"]["start"] = {  # type: ignore[index]
        "value": 1,
        "timescale": 44_100,
    }

    with pytest.raises(CoreError) as raised:
        Project.from_dict(data)

    assert raised.value.code is ErrorCode.FRAME_MISALIGNED


def test_unknown_binding_type_is_rejected_without_mutating_source_project() -> None:
    project = _make_v02_linked_project()
    before = project.to_dict()
    invalid = deepcopy(before)
    invalid_video = invalid["assets"][0]["streams"][0]  # type: ignore[index]
    invalid_video["binding"]["type"] = "future_binding"  # type: ignore[index]

    with pytest.raises(CoreError) as raised:
        Project.from_dict(invalid)

    assert raised.value.code is ErrorCode.UNSUPPORTED_OPERATION
    assert project.to_dict() == before


def test_invalid_non_empty_binding_is_rejected_atomically() -> None:
    project = _make_v02_linked_project()
    before = project.to_dict()
    invalid = deepcopy(before)
    invalid_video = invalid["assets"][0]["streams"][0]  # type: ignore[index]
    invalid_video["binding"]["container_stream_index"] = -1  # type: ignore[index]

    with pytest.raises(CoreError) as raised:
        Project.from_dict(invalid)

    assert raised.value.code is ErrorCode.INVALID_STREAM_BINDING
    assert project.to_dict() == before


def test_invalid_link_is_rejected_atomically() -> None:
    project = _make_v02_linked_project()
    before = project.to_dict()
    invalid = deepcopy(before)
    audio_track = invalid["timelines"][0]["tracks"][1]  # type: ignore[index]
    audio_clip = audio_track["items"][0]  # type: ignore[index]
    audio_clip["source_range"]["start"] = {"value": 1, "timescale": 1}  # type: ignore[index]

    with pytest.raises(CoreError) as raised:
        Project.from_dict(invalid)

    assert raised.value.code is ErrorCode.INVALID_AV_LINK
    assert project.to_dict() == before
