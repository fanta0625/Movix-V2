from __future__ import annotations

from tests.core.support import local_media_target, round_trip_project_v04

from movix.core import create_project_semantic_snapshot

from dataclasses import dataclass
from typing import Callable

import pytest

from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    LinkedAVClips,
    LinkedAVSplitIds,
    LinkedAVSplitResult,
    Project,
    StreamKind,
    Time,
    TimelineEditor,
    TimeRange,
    Track,
    TrackKind,
    VideoFrameRateMode,
    VideoStream,
)
from tests.core.support import make_empty_project


@dataclass(frozen=True, slots=True)
class LinkedScenario:
    project: Project
    editor: TimelineEditor
    video_track: Track
    audio_track: Track
    pair: LinkedAVClips


def _make_scenario(
    *,
    video_bound: bool = False,
    audio_bound: bool = False,
    edit_rate: FrameRate = FrameRate(25, 1),
    video_frame_rate: FrameRate | None = FrameRate(25, 1),
    frame_rate_mode: VideoFrameRateMode | None = None,
    presentation_offset: Time = Time.seconds(1),
    asset_start: Time = Time.seconds(2),
    duration: Time = Time.seconds(4),
    video_name: str = "Camera",
    audio_name: str = "Camera audio",
    video_metadata: dict[str, object] | None = None,
    audio_metadata: dict[str, object] | None = None,
) -> LinkedScenario:
    project = make_empty_project(
        name="Linked edit",
        project_id="project-linked-edit",
        edit_rate=edit_rate,
    )
    video_kwargs: dict[str, object] = {}
    if frame_rate_mode is not None:
        video_kwargs["frame_rate_mode"] = frame_rate_mode
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mp4"),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=video_frame_rate,
                presentation_offset=presentation_offset,
                binding=(
                    ContainerStreamBinding(2, StreamKind.VIDEO, 101)
                    if video_bound
                    else None
                ),
                **video_kwargs,
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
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
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.zero(),
        asset_source_range=TimeRange(asset_start, duration),
        video_clip_id="clip-video-left",
        audio_clip_id="clip-audio-left",
        link_id="link-left",
        video_name=video_name,
        audio_name=audio_name,
        video_metadata=video_metadata,
        audio_metadata=audio_metadata,
    )
    return LinkedScenario(
        project=project,
        editor=editor,
        video_track=video_track,
        audio_track=audio_track,
        pair=pair,
    )


def _assert_atomic_error(
    scenario: LinkedScenario,
    code: ErrorCode,
    operation: Callable[[], object],
) -> CoreError:
    before = create_project_semantic_snapshot(scenario.project)
    with pytest.raises(CoreError) as raised:
        operation()
    assert raised.value.code is code
    assert create_project_semantic_snapshot(scenario.project) == before
    return raised.value


@pytest.mark.parametrize(
    ("video_bound", "audio_bound"),
    [(True, True), (False, False), (True, False), (False, True)],
)
def test_linked_edit_lifecycle_is_independent_of_binding(
    video_bound: bool,
    audio_bound: bool,
) -> None:
    scenario = _make_scenario(
        video_bound=video_bound,
        audio_bound=audio_bound,
    )

    moved = scenario.editor.move_linked_av(
        "link-left",
        new_start=Time.seconds(5),
    )
    assert moved.video.timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(4)
    )
    assert moved.video.source_range == TimeRange(
        Time.seconds(1), Time.seconds(4)
    )
    assert moved.audio.source_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )

    start_trimmed = scenario.editor.trim_linked_av_start(
        "link-left",
        Time.seconds(6),
    )
    assert start_trimmed.video.timeline_range == TimeRange(
        Time.seconds(6), Time.seconds(3)
    )
    assert start_trimmed.video.source_range == TimeRange(
        Time.seconds(2), Time.seconds(3)
    )
    assert start_trimmed.audio.source_range == TimeRange(
        Time.seconds(3), Time.seconds(3)
    )

    end_trimmed = scenario.editor.trim_linked_av_end(
        "link-left",
        Time.seconds(8),
    )
    assert end_trimmed.video.timeline_range == TimeRange(
        Time.seconds(6), Time.seconds(2)
    )
    assert end_trimmed.video.source_range == TimeRange(
        Time.seconds(2), Time.seconds(2)
    )
    assert end_trimmed.audio.source_range == TimeRange(
        Time.seconds(3), Time.seconds(2)
    )

    before_split = create_project_semantic_snapshot(scenario.project)
    parts = scenario.editor.split_linked_av(
        "link-left",
        Time.seconds(7),
        right_ids=LinkedAVSplitIds(
            right_video_clip_id="clip-video-right",
            right_audio_clip_id="clip-audio-right",
            right_link_id="link-right",
        ),
    )
    assert parts.left.link.id == "link-left"
    assert parts.left.video.id == "clip-video-left"
    assert parts.left.audio.id == "clip-audio-left"
    assert parts.right.link.id == "link-right"
    assert parts.right.video.id == "clip-video-right"
    assert parts.right.audio.id == "clip-audio-right"

    merged = scenario.editor.merge_linked_av_split("link-left", "link-right")
    assert merged == end_trimmed
    assert create_project_semantic_snapshot(scenario.project) == before_split

    deleted = scenario.editor.delete_linked_av("link-left")
    assert deleted == merged
    timeline = scenario.editor.timeline
    assert timeline.av_clip_links == ()
    assert timeline.get_track(scenario.video_track.id).items == ()
    assert timeline.get_track(scenario.audio_track.id).items == ()


def test_linked_trim_extends_outward_within_source_bounds() -> None:
    scenario = _make_scenario()
    scenario.editor.move_linked_av("link-left", new_start=Time.seconds(6))

    start_extended = scenario.editor.trim_linked_av_start(
        "link-left",
        Time.seconds(5),
    )
    # Video local source starts one second before Audio local source, so both
    # members extend by the same Timeline delta while keeping their own mapping.
    assert start_extended.video.timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(5)
    )
    assert start_extended.video.source_range == TimeRange(
        Time.zero(), Time.seconds(5)
    )
    assert start_extended.audio.timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(5)
    )
    assert start_extended.audio.source_range == TimeRange(
        Time.seconds(1), Time.seconds(5)
    )

    end_extended = scenario.editor.trim_linked_av_end(
        "link-left",
        Time.seconds(12),
    )
    assert end_extended.video.timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(7)
    )
    assert end_extended.video.source_range == TimeRange(
        Time.zero(), Time.seconds(7)
    )
    assert end_extended.audio.source_range == TimeRange(
        Time.seconds(1), Time.seconds(7)
    )
    assert (
        scenario.editor.timeline.find_av_clip_link_for_clip("clip-video-left")
        is not None
    )


def test_move_linked_av_can_move_members_to_tracks_independently() -> None:
    scenario = _make_scenario()
    video_track_2 = scenario.editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.VIDEO
    )
    audio_track_2 = scenario.editor.add_track(
        track_id="track-a2", name="A2", kind=TrackKind.AUDIO
    )

    video_moved = scenario.editor.move_linked_av(
        "link-left",
        new_start=Time.seconds(5),
        target_video_track_id=video_track_2.id,
    )
    assert scenario.editor.timeline.get_track(scenario.video_track.id).items == ()
    assert scenario.editor.timeline.get_track(video_track_2.id).items == (
        video_moved.video,
    )
    assert scenario.editor.timeline.get_track(scenario.audio_track.id).items == (
        video_moved.audio,
    )

    both_moved = scenario.editor.move_linked_av(
        "link-left",
        new_start=Time.seconds(8),
        target_audio_track_id=audio_track_2.id,
    )
    assert scenario.editor.timeline.get_track(video_track_2.id).items == (
        both_moved.video,
    )
    assert scenario.editor.timeline.get_track(scenario.audio_track.id).items == ()
    assert scenario.editor.timeline.get_track(audio_track_2.id).items == (
        both_moved.audio,
    )


@pytest.mark.parametrize("blocking_role", ["video", "audio"])
def test_move_linked_av_rejects_either_track_overlap_atomically(
    blocking_role: str,
) -> None:
    scenario = _make_scenario()
    track = (
        scenario.video_track
        if blocking_role == "video"
        else scenario.audio_track
    )
    stream_id = "video-0" if blocking_role == "video" else "audio-0"
    scenario.editor.insert_media_clip(
        track_id=track.id,
        asset_id="asset-1",
        stream_id=stream_id,
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(10), Time.seconds(2)),
        clip_id=f"blocker-{blocking_role}",
    )

    _assert_atomic_error(
        scenario,
        ErrorCode.CLIP_OVERLAP,
        lambda: scenario.editor.move_linked_av(
            "link-left", new_start=Time.seconds(5)
        ),
    )


@pytest.mark.parametrize("trim", ["start", "end"])
def test_linked_trim_rejects_either_neighbor_overlap_atomically(
    trim: str,
) -> None:
    scenario = _make_scenario()
    if trim == "start":
        scenario.editor.insert_media_clip(
            track_id=scenario.audio_track.id,
            asset_id="asset-1",
            stream_id="audio-0",
            at=Time.seconds(5),
            source_range=TimeRange(Time.seconds(12), Time.seconds(1)),
            clip_id="audio-before",
        )
        scenario.editor.move_linked_av("link-left", new_start=Time.seconds(6))
        operation = lambda: scenario.editor.trim_linked_av_start(
            "link-left", Time.seconds(5)
        )
    else:
        scenario.editor.insert_media_clip(
            track_id=scenario.video_track.id,
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(5),
            source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
            clip_id="video-after",
        )
        operation = lambda: scenario.editor.trim_linked_av_end(
            "link-left", Time.seconds(6)
        )

    _assert_atomic_error(scenario, ErrorCode.CLIP_OVERLAP, operation)


@pytest.mark.parametrize(
    "operation",
    [
        lambda editor: editor.trim_linked_av_start(
            "link-left", Time.seconds(-2)
        ),
        lambda editor: editor.trim_linked_av_end(
            "link-left", Time.seconds(20)
        ),
    ],
)
def test_linked_trim_rejects_common_source_bounds_atomically(
    operation: Callable[[TimelineEditor], object],
) -> None:
    scenario = _make_scenario()
    _assert_atomic_error(
        scenario,
        ErrorCode.SOURCE_OUT_OF_BOUNDS,
        lambda: operation(scenario.editor),
    )


def test_linked_edit_validates_parameter_and_id_errors_before_lookup() -> None:
    scenario = _make_scenario()
    _assert_atomic_error(
        scenario,
        ErrorCode.INVALID_TIME,
        lambda: scenario.editor.move_linked_av(  # type: ignore[arg-type]
            "missing", new_start="bad"
        ),
    )
    _assert_atomic_error(
        scenario,
        ErrorCode.INVALID_ID,
        lambda: scenario.editor.move_linked_av(
            "missing",
            new_start=Time.seconds(1),
            target_video_track_id="",
        ),
    )
    _assert_atomic_error(
        scenario,
        ErrorCode.DUPLICATE_ID,
        lambda: scenario.editor.split_linked_av(
            "missing",
            Time.seconds(1),
            right_ids=LinkedAVSplitIds(
                right_video_clip_id="clip-video-left",
                right_audio_clip_id="new-audio",
                right_link_id="new-link",
            ),
        ),
    )
    _assert_atomic_error(
        scenario,
        ErrorCode.ENTITY_NOT_FOUND,
        lambda: scenario.editor.split_linked_av(
            "missing",
            Time.seconds(1),
            right_ids=LinkedAVSplitIds(
                right_video_clip_id="new-video",
                right_audio_clip_id="new-audio",
                right_link_id="new-link",
            ),
        ),
    )


def test_move_linked_av_rejects_wrong_target_role_atomically() -> None:
    scenario = _make_scenario()
    error = _assert_atomic_error(
        scenario,
        ErrorCode.TRACK_TYPE_MISMATCH,
        lambda: scenario.editor.move_linked_av(
            "link-left",
            new_start=Time.seconds(5),
            target_video_track_id=scenario.audio_track.id,
        ),
    )
    assert error.details["link_id"] == "link-left"
    assert error.details["track_id"] == scenario.audio_track.id


@pytest.mark.parametrize(
    "right_ids",
    [
        LinkedAVSplitIds("clip-video-left", "right-audio", "right-link"),
        LinkedAVSplitIds("right-video", "clip-audio-left", "right-link"),
        LinkedAVSplitIds("right-video", "right-audio", "link-left"),
    ],
)
def test_split_linked_av_rejects_each_occupied_explicit_id_atomically(
    right_ids: LinkedAVSplitIds,
) -> None:
    scenario = _make_scenario()
    _assert_atomic_error(
        scenario,
        ErrorCode.DUPLICATE_ID,
        lambda: scenario.editor.split_linked_av(
            "link-left", Time.seconds(2), right_ids=right_ids
        ),
    )


def test_split_linked_av_rejects_duplicate_right_clip_ids() -> None:
    with pytest.raises(CoreError) as raised:
        LinkedAVSplitIds("same", "same", "link-right")
    assert raised.value.code is ErrorCode.DUPLICATE_ID


def test_split_linked_av_generates_and_returns_three_available_ids() -> None:
    scenario = _make_scenario()

    result = scenario.editor.split_linked_av("link-left", Time.seconds(2))

    assert result.right.video.id not in {
        result.left.video.id,
        result.left.audio.id,
        result.right.audio.id,
    }
    assert result.right.audio.id not in {
        result.left.video.id,
        result.left.audio.id,
    }
    assert result.right.link.id != result.left.link.id
    assert scenario.editor.timeline.get_item(result.right.video.id) == result.right.video
    assert scenario.editor.timeline.get_item(result.right.audio.id) == result.right.audio
    assert (
        scenario.editor.timeline.get_av_clip_link(result.right.link.id)
        == result.right.link
    )


@pytest.mark.parametrize("at", [Time.zero(), Time.seconds(4)])
def test_split_linked_av_requires_a_strictly_internal_time_atomically(
    at: Time,
) -> None:
    scenario = _make_scenario()
    _assert_atomic_error(
        scenario,
        ErrorCode.INVALID_TIME_RANGE,
        lambda: scenario.editor.split_linked_av("link-left", at),
    )


def test_split_and_merge_reuse_all_six_stable_ids_across_replays() -> None:
    scenario = _make_scenario(
        video_metadata={"movix.test": {"take": 1}},
        audio_metadata={"movix.test": {"channel": "original"}},
    )
    before = create_project_semantic_snapshot(scenario.project)
    ids = LinkedAVSplitIds(
        "clip-video-right",
        "clip-audio-right",
        "link-right",
    )

    for _ in range(2):
        result = scenario.editor.split_linked_av(
            "link-left", Time.seconds(2), right_ids=ids
        )
        assert isinstance(result, LinkedAVSplitResult)
        assert (
            result.left.video.id,
            result.left.audio.id,
            result.left.link.id,
            result.right.video.id,
            result.right.audio.id,
            result.right.link.id,
        ) == (
            "clip-video-left",
            "clip-audio-left",
            "link-left",
            "clip-video-right",
            "clip-audio-right",
            "link-right",
        )
        scenario.editor.merge_linked_av_split("link-left", "link-right")
        assert create_project_semantic_snapshot(scenario.project) == before


def _insert_adjacent_pair(
    scenario: LinkedScenario,
    *,
    video_track_id: str | None = None,
    audio_track_id: str | None = None,
    asset_id: str = "asset-1",
    asset_start: Time = Time.seconds(6),
    video_name: str = "Camera",
    audio_name: str = "Camera audio",
    video_conform: ConformPolicy = ConformPolicy.NONE,
    video_metadata: dict[str, object] | None = None,
) -> LinkedAVClips:
    return scenario.editor.insert_linked_av_clips(
        video_track_id=video_track_id or scenario.video_track.id,
        audio_track_id=audio_track_id or scenario.audio_track.id,
        asset_id=asset_id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(4),
        asset_source_range=TimeRange(asset_start, Time.seconds(2)),
        video_clip_id="clip-video-right",
        audio_clip_id="clip-audio-right",
        link_id="link-right",
        video_name=video_name,
        audio_name=audio_name,
        video_conform=video_conform,
        video_metadata=video_metadata,
    )


def test_strict_merge_accepts_observably_split_compatible_pairs() -> None:
    scenario = _make_scenario()
    _insert_adjacent_pair(scenario)

    merged = scenario.editor.merge_linked_av_split("link-left", "link-right")

    assert merged.video.timeline_range == TimeRange(
        Time.zero(), Time.seconds(6)
    )
    assert merged.video.source_range == TimeRange(
        Time.seconds(1), Time.seconds(6)
    )
    assert merged.audio.source_range == TimeRange(
        Time.seconds(2), Time.seconds(6)
    )
    assert [link.id for link in scenario.editor.timeline.av_clip_links] == [
        "link-left"
    ]


@pytest.mark.parametrize(
    "incompatibility",
    ["tracks", "asset", "name", "metadata", "conform", "source"],
)
def test_strict_merge_rejects_incompatible_linked_pairs_atomically(
    incompatibility: str,
) -> None:
    scenario = _make_scenario()
    kwargs: dict[str, object] = {}
    if incompatibility == "tracks":
        kwargs["video_track_id"] = scenario.editor.add_track(
            track_id="track-v2", name="V2", kind=TrackKind.VIDEO
        ).id
        kwargs["audio_track_id"] = scenario.editor.add_track(
            track_id="track-a2", name="A2", kind=TrackKind.AUDIO
        ).id
    elif incompatibility == "asset":
        scenario.project.add_asset(
            asset_id="asset-2",
            name="Other camera",
            semantic_media_target=local_media_target("media/other.mp4"),
            streams=(
                VideoStream(
                    id="video-0",
                    duration=Time.seconds(20),
                    frame_rate=FrameRate(25, 1),
                    presentation_offset=Time.seconds(1),
                ),
                AudioStream(
                    id="audio-0",
                    duration=Time.seconds(20),
                    sample_rate=48_000,
                ),
            ),
        )
        kwargs["asset_id"] = "asset-2"
    elif incompatibility == "name":
        kwargs["video_name"] = "Different"
    elif incompatibility == "metadata":
        kwargs["video_metadata"] = {"movix.test": {"take": 2}}
    elif incompatibility == "conform":
        kwargs["video_conform"] = ConformPolicy.NEAREST_FRAME
    elif incompatibility == "source":
        kwargs["asset_start"] = Time.seconds(7)
    _insert_adjacent_pair(scenario, **kwargs)  # type: ignore[arg-type]

    _assert_atomic_error(
        scenario,
        ErrorCode.INVALID_AV_LINK,
        lambda: scenario.editor.merge_linked_av_split(
            "link-left", "link-right"
        ),
    )


def test_strict_merge_rejects_the_same_or_missing_link_atomically() -> None:
    scenario = _make_scenario()
    _assert_atomic_error(
        scenario,
        ErrorCode.INVALID_AV_LINK,
        lambda: scenario.editor.merge_linked_av_split(
            "link-left", "link-left"
        ),
    )
    _assert_atomic_error(
        scenario,
        ErrorCode.ENTITY_NOT_FOUND,
        lambda: scenario.editor.merge_linked_av_split("link-left", "missing"),
    )


def test_delete_linked_av_missing_link_is_atomic() -> None:
    scenario = _make_scenario()
    _assert_atomic_error(
        scenario,
        ErrorCode.ENTITY_NOT_FOUND,
        lambda: scenario.editor.delete_linked_av("missing"),
    )


def test_unlink_av_clips_removes_only_the_exact_link() -> None:
    scenario = _make_scenario()
    timeline = scenario.editor.timeline
    before_tracks = timeline.tracks
    before_video = timeline.get_item("clip-video-left")
    before_audio = timeline.get_item("clip-audio-left")

    removed = scenario.editor.unlink_av_clips("link-left")

    assert removed == scenario.pair.link
    timeline = scenario.editor.timeline
    assert timeline.av_clip_links == ()
    assert timeline.tracks == before_tracks
    assert timeline.get_item("clip-video-left") == before_video
    assert timeline.get_item("clip-audio-left") == before_audio
    assert timeline.find_av_clip_link_for_clip("clip-video-left") is None
    assert timeline.find_av_clip_link_for_clip("clip-audio-left") is None


def test_unlink_av_clips_missing_link_is_atomic() -> None:
    scenario = _make_scenario()
    _assert_atomic_error(
        scenario,
        ErrorCode.ENTITY_NOT_FOUND,
        lambda: scenario.editor.unlink_av_clips("missing"),
    )


def test_vfr_linked_edit_keeps_explicit_frame_rate_mode() -> None:
    scenario = _make_scenario(
        video_frame_rate=None,
        frame_rate_mode=VideoFrameRateMode.VARIABLE,
    )

    scenario.editor.trim_linked_av_start("link-left", Time.seconds(1))
    parts = scenario.editor.split_linked_av(
        "link-left",
        Time.seconds(2),
        right_ids=LinkedAVSplitIds("video-right", "audio-right", "link-right"),
    )

    stream = scenario.project.get_asset("asset-1").get_stream("video-0")
    assert isinstance(stream, VideoStream)
    assert stream.frame_rate_mode is VideoFrameRateMode.VARIABLE
    assert stream.frame_rate is None
    assert parts.left.video.timeline_range == parts.left.audio.timeline_range
    assert parts.right.video.timeline_range == parts.right.audio.timeline_range


def test_30000_1001_and_48khz_linked_edits_preserve_exact_logical_time() -> None:
    rate = FrameRate(30_000, 1_001)
    frame = Time(1_001, 30_000)
    scenario = _make_scenario(
        edit_rate=rate,
        video_frame_rate=rate,
        presentation_offset=frame,
        asset_start=frame + frame,
        duration=Time(frame.value * 6, frame.timescale),
    )

    trimmed = scenario.editor.trim_linked_av_start("link-left", frame)
    assert trimmed.audio.source_range.start == Time(frame.value * 3, frame.timescale)
    parts = scenario.editor.split_linked_av(
        "link-left",
        Time(frame.value * 3, frame.timescale),
        right_ids=LinkedAVSplitIds("video-right", "audio-right", "link-right"),
    )
    assert parts.right.audio.source_range.start == Time(
        frame.value * 5, frame.timescale
    )

    merged = scenario.editor.merge_linked_av_split("link-left", "link-right")
    restored = round_trip_project_v04(scenario.project)
    restored_audio = restored.get_timeline("timeline-1").get_item(merged.audio.id)
    assert restored_audio.source_range == merged.audio.source_range  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "operation",
    ["move", "trim_start", "trim_end", "split", "merge", "delete"],
)
def test_each_linked_success_replaces_timeline_exactly_once(
    operation: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = _make_scenario()
    if operation == "merge":
        scenario.editor.split_linked_av(
            "link-left",
            Time.seconds(2),
            right_ids=LinkedAVSplitIds(
                "video-right", "audio-right", "link-right"
            ),
        )

    replacements = 0
    original = scenario.project._replace_timeline

    def counted_replacement(timeline: object) -> None:
        nonlocal replacements
        replacements += 1
        original(timeline)  # type: ignore[arg-type]

    monkeypatch.setattr(scenario.project, "_replace_timeline", counted_replacement)
    if operation == "move":
        scenario.editor.move_linked_av("link-left", new_start=Time.seconds(5))
    elif operation == "trim_start":
        scenario.editor.trim_linked_av_start("link-left", Time.seconds(1))
    elif operation == "trim_end":
        scenario.editor.trim_linked_av_end("link-left", Time.seconds(3))
    elif operation == "split":
        scenario.editor.split_linked_av(
            "link-left",
            Time.seconds(2),
            right_ids=LinkedAVSplitIds(
                "video-right", "audio-right", "link-right"
            ),
        )
    elif operation == "merge":
        scenario.editor.merge_linked_av_split("link-left", "link-right")
    else:
        scenario.editor.delete_linked_av("link-left")

    assert replacements == 1


def test_unlinked_single_clip_edit_regression() -> None:
    scenario = _make_scenario()
    clip = scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(10), Time.seconds(4)),
        clip_id="unlinked",
    )

    moved = scenario.editor.move(clip.id, new_start=Time.seconds(8))
    scenario.editor.trim_start(moved.id, Time.seconds(9))
    scenario.editor.trim_end(moved.id, Time.seconds(11))
    parts = scenario.editor.split(moved.id, Time.seconds(10), right_clip_id="right")
    merged = scenario.editor.merge_split(parts.left.id, parts.right.id)
    deleted = scenario.editor.delete_clip(merged.id)

    assert deleted.id == "unlinked"
    assert scenario.editor.timeline.find_av_clip_link_for_clip(
        "clip-video-left"
    ) == scenario.pair.link
