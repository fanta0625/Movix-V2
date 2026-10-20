from __future__ import annotations

from tests.core.support import local_media_target, insert_av_clip

from movix.core import create_project_semantic_snapshot

import pytest

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.media import (
    CadenceProbeMode,
    MediaError,
    MediaProbe,
    ProbedAudioStream,
    ProbedVideoStream,
    select_bound_stream,
)

from tests.core.support import make_empty_project
from tests.media.support import color_facts


def physical_table() -> MediaProbe:
    common = {
        "duration": Time.seconds(2),
        "first_presentation_time": Time.zero(),
        "presentation_offset": Time.zero(),
    }
    return MediaProbe(
        cadence_probe_mode=CadenceProbeMode.NONE,
        streams=(
            ProbedVideoStream(
                container_stream_index=0,
                format_stream_id=10,
                frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                frame_rate=None,
                display_transform=VideoDisplayTransform(),
                color=color_facts(),
                **common,
            ),
            ProbedAudioStream(
                container_stream_index=1,
                format_stream_id=20,
                sample_rate=48_000,
                **common,
            ),
            ProbedVideoStream(
                container_stream_index=2,
                format_stream_id=30,
                frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                frame_rate=None,
                display_transform=VideoDisplayTransform(),
                color=color_facts(),
                **common,
            ),
        ),
    )


def test_selection_uses_global_index_not_video_relative_index() -> None:
    stream = VideoStream(
        id="second-video",
        binding=ContainerStreamBinding(2, StreamKind.VIDEO, 30),
    )

    selected = select_bound_stream(physical_table(), stream)

    assert selected.container_stream_index == 2
    assert selected.kind is StreamKind.VIDEO


def test_unbound_stream_never_falls_back_to_the_only_compatible_stream() -> None:
    only_video = MediaProbe(
        cadence_probe_mode=CadenceProbeMode.NONE,
        streams=(physical_table().streams[0],),
    )

    with pytest.raises(MediaError) as raised:
        select_bound_stream(only_video, VideoStream(id="unbound"))

    assert raised.value.code == "media_binding_missing"


@pytest.mark.parametrize(
    ("stream", "expected_code"),
    [
        (
            VideoStream(
                id="missing-index",
                binding=ContainerStreamBinding(9, StreamKind.VIDEO),
            ),
            "media_binding_index_missing",
        ),
        (
            VideoStream(
                id="wrong-kind",
                binding=ContainerStreamBinding(1, StreamKind.VIDEO),
            ),
            "media_binding_kind_mismatch",
        ),
        (
            VideoStream(
                id="wrong-format-id",
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 999),
            ),
            "media_binding_id_mismatch",
        ),
    ],
)
def test_selection_reports_specific_binding_failure_without_fallback(
    stream: VideoStream,
    expected_code: str,
) -> None:
    with pytest.raises(MediaError) as raised:
        select_bound_stream(physical_table(), stream)

    assert raised.value.code == expected_code


def test_unbound_link_remains_valid_when_physical_selection_fails() -> None:
    project = make_empty_project(
        name="Unbound",
        project_id="project-1",
        edit_rate=FrameRate(25, 1),
    )
    asset = project.add_asset(
        asset_id="asset-1",
        name="Legacy",
        semantic_media_target=local_media_target("legacy.mp4"),
        streams=(
            VideoStream(
                id="video",
                duration=Time.seconds(2),
                frame_rate=FrameRate(25, 1),
            ),
            AudioStream(
                id="audio",
                duration=Time.seconds(2),
                sample_rate=48_000,
            ),
        ),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(
        track_id="v1", name="V1", kind=TrackKind.MEDIA
    )
    audio_track = editor.add_track(
        track_id="a1", name="A1", kind=TrackKind.MEDIA
    )
    pair = insert_av_clip(editor,
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id=asset.id,
        video_stream_id="video",
        audio_stream_id="audio",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(1)),
        video_clip_id="video-clip",
        audio_clip_id="audio-clip",
        link_id="link-1",
    )
    before = create_project_semantic_snapshot(project)

    with pytest.raises(MediaError) as raised:
        select_bound_stream(physical_table(), asset.get_stream("video"))

    assert raised.value.code == "media_binding_missing"
    assert create_project_semantic_snapshot(project) == before
    assert editor.timeline.get_clip(pair.id) == pair.clip
