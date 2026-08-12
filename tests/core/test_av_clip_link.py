from __future__ import annotations

from tests.core.support import local_media_target, round_trip_project_v04

from movix.core import create_project_semantic_snapshot

from collections.abc import Callable

import pytest

from movix.core import (
    AVClipLink,
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    LinkedAVClips,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from tests.core.support import make_empty_project


def _make_link_project(
    *,
    video_bound: bool = False,
    audio_bound: bool = False,
) -> tuple[Project, object, str, str]:
    project = make_empty_project(name="Linked A/V", project_id="project-linked")
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mp4"),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                frame_rate=FrameRate(25, 1),
                presentation_offset=Time.seconds(1),
                binding=(
                    ContainerStreamBinding(2, StreamKind.VIDEO, 101)
                    if video_bound
                    else None
                ),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(12),
                sample_rate=48_000,
                presentation_offset=Time.zero(),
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
        track_id="track-v1", name="V1", kind=TrackKind.VIDEO
    )
    audio_track = editor.add_track(
        track_id="track-a1", name="A1", kind=TrackKind.AUDIO
    )
    return project, editor, video_track.id, audio_track.id


def _insert_pair(
    editor: object,
    video_track_id: str,
    audio_track_id: str,
    *,
    suffix: str = "1",
    at: Time = Time.zero(),
    asset_start: Time = Time.seconds(2),
) -> LinkedAVClips:
    return editor.insert_linked_av_clips(  # type: ignore[union-attr]
        video_track_id=video_track_id,
        audio_track_id=audio_track_id,
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=at,
        asset_source_range=TimeRange(asset_start, Time.seconds(2)),
        video_clip_id=f"clip-video-{suffix}",
        audio_clip_id=f"clip-audio-{suffix}",
        link_id=f"link-{suffix}",
    )


def test_av_clip_link_requires_distinct_valid_member_ids() -> None:
    with pytest.raises(CoreError) as raised:
        AVClipLink(
            id="link-1",
            video_clip_id="clip-1",
            audio_clip_id="clip-1",
        )

    assert raised.value.code is ErrorCode.INVALID_AV_LINK


@pytest.mark.parametrize(
    ("video_bound", "audio_bound"),
    [(True, True), (False, False), (True, False), (False, True)],
)
def test_insert_linked_av_clips_accepts_bound_unbound_and_mixed_streams(
    video_bound: bool, audio_bound: bool
) -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project(
        video_bound=video_bound,
        audio_bound=audio_bound,
    )

    result = _insert_pair(editor, video_track_id, audio_track_id)
    timeline = project.get_timeline("timeline-1")

    assert result.link == AVClipLink(
        id="link-1",
        video_clip_id="clip-video-1",
        audio_clip_id="clip-audio-1",
    )
    assert result.video.source_range == TimeRange(
        Time.seconds(1), Time.seconds(2)
    )
    assert result.audio.source_range == TimeRange(
        Time.seconds(2), Time.seconds(2)
    )
    assert result.video.timeline_range == result.audio.timeline_range
    assert timeline.get_av_clip_link("link-1") == result.link
    assert timeline.find_av_clip_link_for_clip("clip-video-1") == result.link
    assert timeline.find_av_clip_link_for_clip("clip-audio-1") == result.link
    project.validate()


def test_link_av_clips_links_existing_members_and_sorts_links_by_id() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    first = _insert_pair(
        editor,
        video_track_id,
        audio_track_id,
        suffix="z",
        at=Time.zero(),
    )
    editor.insert_media_clip(
        track_id=video_track_id,
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(4), Time.seconds(1)),
        clip_id="clip-video-a",
    )
    editor.insert_media_clip(
        track_id=audio_track_id,
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
        clip_id="clip-audio-a",
    )

    second = editor.link_av_clips(
        video_clip_id="clip-video-a",
        audio_clip_id="clip-audio-a",
        link_id="link-a",
    )
    timeline = project.get_timeline("timeline-1")

    assert first.link.id == "link-z"
    assert second.id == "link-a"
    assert [link.id for link in timeline.av_clip_links] == ["link-a", "link-z"]


def test_find_av_clip_link_requires_an_existing_clip() -> None:
    project, _, _, _ = _make_link_project()

    with pytest.raises(CoreError) as raised:
        project.get_timeline("timeline-1").find_av_clip_link_for_clip("missing")

    assert raised.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_link_rejects_different_asset_presentation_ranges_atomically() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    editor.insert_media_clip(
        track_id=video_track_id,
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        clip_id="clip-video",
    )
    editor.insert_media_clip(
        track_id=audio_track_id,
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(3), Time.seconds(2)),
        clip_id="clip-audio",
    )
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as raised:
        editor.link_av_clips(
            video_clip_id="clip-video",
            audio_clip_id="clip-audio",
            link_id="link-invalid",
        )

    assert raised.value.code is ErrorCode.INVALID_AV_LINK
    assert create_project_semantic_snapshot(project) == before


def test_link_rejects_members_from_different_assets_atomically() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    project.add_asset(
        asset_id="asset-2",
        name="Other audio",
        semantic_media_target=local_media_target("media/other.wav"),
        streams=(
            AudioStream(
                id="audio-0",
                duration=Time.seconds(12),
                sample_rate=48_000,
            ),
        ),
    )
    editor.insert_media_clip(
        track_id=video_track_id,
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
        clip_id="clip-video",
    )
    editor.insert_media_clip(
        track_id=audio_track_id,
        asset_id="asset-2",
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
        clip_id="clip-audio",
    )
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as raised:
        editor.link_av_clips(
            video_clip_id="clip-video",
            audio_clip_id="clip-audio",
            link_id="link-invalid",
        )

    assert raised.value.code is ErrorCode.INVALID_AV_LINK
    assert create_project_semantic_snapshot(project) == before


def test_link_rejects_different_timeline_ranges_atomically() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    editor.insert_media_clip(
        track_id=video_track_id,
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
        clip_id="clip-video",
    )
    editor.insert_media_clip(
        track_id=audio_track_id,
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
        clip_id="clip-audio",
    )
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as raised:
        editor.link_av_clips(
            video_clip_id="clip-video",
            audio_clip_id="clip-audio",
            link_id="link-invalid",
        )

    assert raised.value.code is ErrorCode.INVALID_AV_LINK
    assert create_project_semantic_snapshot(project) == before


def test_link_rejects_swapped_video_and_audio_roles_atomically() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    pair = _insert_pair(editor, video_track_id, audio_track_id)
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as raised:
        editor.link_av_clips(
            video_clip_id=pair.audio.id,
            audio_clip_id=pair.video.id,
            link_id="link-swapped",
        )

    assert raised.value.code is ErrorCode.TRACK_TYPE_MISMATCH
    assert create_project_semantic_snapshot(project) == before


def test_link_rejects_a_member_that_is_already_linked_atomically() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    pair = _insert_pair(editor, video_track_id, audio_track_id)
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as raised:
        editor.link_av_clips(
            video_clip_id=pair.video.id,
            audio_clip_id=pair.audio.id,
            link_id="link-duplicate-members",
        )

    assert raised.value.code is ErrorCode.INVALID_AV_LINK
    assert create_project_semantic_snapshot(project) == before


def test_linked_insertion_overlap_failure_is_atomic() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    _insert_pair(editor, video_track_id, audio_track_id)
    before = create_project_semantic_snapshot(project)

    with pytest.raises(CoreError) as raised:
        _insert_pair(
            editor,
            video_track_id,
            audio_track_id,
            suffix="overlap",
            at=Time.seconds(1),
            asset_start=Time.seconds(4),
        )

    assert raised.value.code is ErrorCode.CLIP_OVERLAP
    assert create_project_semantic_snapshot(project) == before


def test_single_clip_edit_apis_protect_link_members_atomically() -> None:
    project, editor, video_track_id, audio_track_id = _make_link_project()
    pair = _insert_pair(editor, video_track_id, audio_track_id)
    operations: tuple[Callable[[], object], ...] = (
        lambda: editor.move(pair.video.id, new_start=Time.seconds(3)),
        lambda: editor.trim_start(pair.audio.id, Time.seconds(1)),
        lambda: editor.trim_end(pair.video.id, Time.seconds(1)),
        lambda: editor.split(pair.audio.id, Time.seconds(1)),
        lambda: editor.delete_clip(pair.video.id),
        lambda: editor.merge_split(pair.video.id, pair.audio.id),
        lambda: editor.merge_split(pair.video.id, pair.video.id),
        lambda: editor.merge_split(pair.video.id, "missing"),
    )

    for operation in operations:
        before = create_project_semantic_snapshot(project)
        with pytest.raises(CoreError) as raised:
            operation()
        assert raised.value.code is ErrorCode.LINKED_EDIT_REQUIRED
        assert create_project_semantic_snapshot(project) == before


def test_30000_1001_and_48khz_keep_exact_logical_audio_time() -> None:
    rate = FrameRate(30_000, 1_001)
    project = make_empty_project(
        name="Exact logical time",
        project_id="project-exact",
        edit_rate=rate,
    )
    frame = Time(1_001, 30_000)
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mp4"),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(10),
                frame_rate=rate,
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(10),
                sample_rate=48_000,
            ),
        ),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    video_track = editor.add_track(name="V1", kind=TrackKind.VIDEO)
    audio_track = editor.add_track(name="A1", kind=TrackKind.AUDIO)

    pair = editor.insert_linked_av_clips(
        video_track_id=video_track.id,
        audio_track_id=audio_track.id,
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(frame, frame),
        video_clip_id="clip-video",
        audio_clip_id="clip-audio",
        link_id="link-1",
    )

    assert (pair.audio.source_range.start.to_fraction() * 48_000).denominator != 1
    assert pair.audio.source_range == TimeRange(frame, frame)
    restored = round_trip_project_v04(project)
    restored_audio = restored.get_timeline("timeline-1").get_item("clip-audio")
    assert restored_audio.source_range == TimeRange(frame, frame)  # type: ignore[union-attr]
