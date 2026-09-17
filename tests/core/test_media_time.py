from tests.core.support import local_media_target, round_trip_project_v04
from movix.core import create_project_semantic_snapshot
from dataclasses import FrozenInstanceError

import pytest

from movix.core import (
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    MediaClip,
    Project,
    ResolvedVideoContent,
    ResolvedVideoGap,
    ResolvedVideoOutsideTimeline,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    resolve_video_at,
    resolve_clip_video_sample,
)
from tests.core.support import make_empty_project, make_scenario


def _insert_video(
    *,
    source_rate: FrameRate | None = FrameRate(25),
    edit_rate: FrameRate = FrameRate(25),
    source_start: Time = Time.seconds(5),
    duration: Time = Time.seconds(1),
    at: Time = Time.zero(),
    conform: ConformPolicy = ConformPolicy.NONE,
):
    scenario = make_scenario(source_rate=source_rate, edit_rate=edit_rate)
    clip = scenario.editor.insert_media_clip(
        clip_id="clip-1",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=at,
        source_range=TimeRange(source_start, duration),
        conform=conform,
    )
    return scenario, clip


def _content(project: Project, timeline_id: str, at: Time) -> ResolvedVideoContent:
    result = resolve_video_at(project, timeline_id, at)
    assert isinstance(result, ResolvedVideoContent)
    return result


def test_resolves_clip_boundaries_and_adjacent_cut() -> None:
    scenario, first = _insert_video(duration=Time.seconds(2))
    second = scenario.editor.insert_media_clip(
        clip_id="clip-2",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(2),
        source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
    )

    start = _content(scenario.project, scenario.timeline.id, Time.zero()).visible
    internal = _content(
        scenario.project, scenario.timeline.id, Time.frames(1, FrameRate(25))
    ).visible
    last = _content(
        scenario.project, scenario.timeline.id, Time.frames(49, FrameRate(25))
    ).visible
    cut = _content(scenario.project, scenario.timeline.id, Time.seconds(2)).visible

    assert (start.clip_id, start.source_time, start.source_frame) == (
        first.id,
        Time.seconds(5),
        125,
    )
    assert internal.source_time == Time(126, 25)
    assert last.source_time == Time(174, 25)
    assert (cut.clip_id, cut.source_time) == (second.id, Time.seconds(10))
    assert isinstance(
        resolve_video_at(scenario.project, scenario.timeline.id, Time.seconds(3)),
        ResolvedVideoOutsideTimeline,
    )


def test_distinguishes_gap_empty_and_outside_timeline() -> None:
    scenario, _ = _insert_video(at=Time.seconds(1))
    scenario.editor.insert_text_clip(
        clip_id="text-1",
        track_id=scenario.subtitle_track.id,
        text="extends duration",
        timeline_range=TimeRange(Time.zero(), Time.seconds(3)),
    )

    assert isinstance(
        resolve_video_at(scenario.project, scenario.timeline.id, Time.zero()),
        ResolvedVideoGap,
    )
    assert isinstance(
        resolve_video_at(scenario.project, scenario.timeline.id, Time.seconds(2)),
        ResolvedVideoGap,
    )
    at_end = resolve_video_at(
        scenario.project, scenario.timeline.id, Time.seconds(3)
    )
    assert at_end == ResolvedVideoOutsideTimeline(
        timeline_id=scenario.timeline.id,
        timeline_time=Time.seconds(3),
        timeline_duration=Time.seconds(3),
    )

    empty = make_scenario()
    assert resolve_video_at(empty.project, empty.timeline.id, Time.zero()) == (
        ResolvedVideoOutsideTimeline(
            timeline_id=empty.timeline.id,
            timeline_time=Time.zero(),
            timeline_duration=Time.zero(),
        )
    )


@pytest.mark.parametrize(
    ("at", "code"),
    [
        (Time(-1, 25), ErrorCode.INVALID_TIME),
        (Time(1, 100), ErrorCode.FRAME_MISALIGNED),
    ],
)
def test_rejects_negative_and_in_range_misaligned_time(
    at: Time, code: ErrorCode
) -> None:
    scenario, _ = _insert_video()
    with pytest.raises(CoreError) as raised:
        resolve_video_at(scenario.project, scenario.timeline.id, at)
    assert raised.value.code is code


def test_outside_time_does_not_require_edit_rate_alignment() -> None:
    scenario, _ = _insert_video()
    result = resolve_video_at(scenario.project, scenario.timeline.id, Time(101, 100))
    assert isinstance(result, ResolvedVideoOutsideTimeline)


def test_rejects_invalid_project_time_and_timeline_reference() -> None:
    scenario, _ = _insert_video()
    with pytest.raises(CoreError) as invalid_project:
        resolve_video_at(object(), scenario.timeline.id, Time.zero())  # type: ignore[arg-type]
    assert invalid_project.value.code is ErrorCode.INVALID_PROJECT

    with pytest.raises(CoreError) as invalid_time:
        resolve_video_at(scenario.project, scenario.timeline.id, "0")  # type: ignore[arg-type]
    assert invalid_time.value.code is ErrorCode.INVALID_TIME

    with pytest.raises(CoreError) as missing_timeline:
        resolve_video_at(scenario.project, "missing", Time.zero())
    assert missing_timeline.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_move_trim_and_split_preserve_source_mapping() -> None:
    scenario, clip = _insert_video(duration=Time.seconds(4))
    scenario.editor.move(clip.id, new_start=Time.seconds(2))
    assert _content(
        scenario.project, scenario.timeline.id, Time.seconds(2)
    ).visible.source_time == Time.seconds(5)

    scenario.editor.trim_start(clip.id, Time.seconds(3))
    assert _content(
        scenario.project, scenario.timeline.id, Time.seconds(3)
    ).visible.source_time == Time.seconds(6)

    scenario.editor.trim_end(clip.id, Time.seconds(5))
    parts = scenario.editor.split(
        clip.id, Time.seconds(4), right_clip_id="clip-right"
    )
    assert _content(
        scenario.project, scenario.timeline.id, Time.frames(99, FrameRate(25))
    ).visible.clip_id == parts.left.id
    right = _content(
        scenario.project, scenario.timeline.id, Time.seconds(4)
    ).visible
    assert (right.clip_id, right.source_time) == (parts.right.id, Time.seconds(7))


def test_conform_none_with_known_and_unknown_frame_rate() -> None:
    known, _ = _insert_video(
        source_rate=FrameRate(50),
        edit_rate=FrameRate(25),
        source_start=Time.seconds(1),
    )
    known_layer = _content(
        known.project, known.timeline.id, Time.frames(1, FrameRate(25))
    ).visible
    assert known_layer.source_time == Time(26, 25)
    assert known_layer.sample_time == known_layer.source_time
    assert known_layer.source_frame == 52

    unknown, _ = _insert_video(source_rate=None, source_start=Time(1, 7))
    unknown_layer = _content(
        unknown.project, unknown.timeline.id, Time.zero()
    ).visible
    assert unknown_layer.sample_time == unknown_layer.source_time == Time(1, 7)
    assert unknown_layer.source_frame is None


@pytest.mark.parametrize(
    ("at", "source_frame"),
    [
        (Time(1, 100), 0),
        (Time(2, 100), 0),
        (Time(3, 100), 1),
    ],
)
def test_nearest_frame_rounds_down_up_and_ties_earlier(
    at: Time, source_frame: int
) -> None:
    scenario, _ = _insert_video(
        edit_rate=FrameRate(100),
        source_start=Time.zero(),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    layer = _content(scenario.project, scenario.timeline.id, at).visible
    assert layer.source_frame == source_frame
    assert layer.sample_time == Time.frames(source_frame, FrameRate(25))


def test_nearest_frame_can_sample_outside_source_range_edges() -> None:
    lower, lower_clip = _insert_video(
        edit_rate=FrameRate(1000),
        source_start=Time(19, 1000),
        duration=Time(1, 1000),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    lower_layer = _content(lower.project, lower.timeline.id, Time.zero()).visible
    assert lower_layer.sample_time < lower_clip.source_range.start

    upper, upper_clip = _insert_video(
        edit_rate=FrameRate(1000),
        source_start=Time(1, 1000),
        duration=Time(21, 1000),
        conform=ConformPolicy.NEAREST_FRAME,
    )
    upper_layer = _content(
        upper.project, upper.timeline.id, Time(20, 1000)
    ).visible
    assert upper_layer.sample_time > upper_clip.source_range.end
    assert upper_layer.sample_time == Time(1, 25)


def test_nearest_frame_stays_inside_known_stream_duration() -> None:
    project = make_empty_project(
        name="edge",
        project_id="project-edge",
        edit_rate=FrameRate(1000),
    )
    asset = project.add_asset(
        asset_id="asset-edge",
        name="edge",
        semantic_media_target=local_media_target("edge.mp4"),
        streams=(
            VideoStream(
                id="video-edge",
                duration=Time(11, 100),
                frame_rate=FrameRate(25),
            ),
        ),
    )
    timeline = project.timeline
    editor = project.edit_timeline(timeline.id)
    track = editor.add_track(track_id="v1", name="V1", kind=TrackKind.VIDEO)
    editor.insert_media_clip(
        clip_id="clip-edge",
        track_id=track.id,
        asset_id=asset.id,
        stream_id="video-edge",
        at=Time.zero(),
        source_range=TimeRange(Time(109, 1000), Time(1, 1000)),
        conform=ConformPolicy.NEAREST_FRAME,
    )

    layer = _content(project, timeline.id, Time.zero()).visible
    assert layer.source_time == Time(109, 1000)
    assert layer.source_frame == 2
    assert layer.sample_time == Time(2, 25)
    assert layer.sample_time < Time(11, 100)


def test_returns_all_video_layers_bottom_to_top_and_ignores_other_tracks() -> None:
    scenario, _ = _insert_video()
    top_track = scenario.editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.VIDEO
    )
    scenario.editor.insert_media_clip(
        clip_id="clip-top",
        track_id=top_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
    )
    scenario.editor.insert_media_clip(
        clip_id="clip-audio",
        track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    scenario.editor.insert_text_clip(
        clip_id="clip-text",
        track_id=scenario.subtitle_track.id,
        text="ignored",
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
    )

    result = _content(scenario.project, scenario.timeline.id, Time.zero())
    assert [layer.track_id for layer in result.layers] == ["track-v1", "track-v2"]
    assert [layer.clip_id for layer in result.layers] == ["clip-1", "clip-top"]
    assert result.visible is result.layers[-1]


@pytest.mark.parametrize(
    ("corruption", "code"),
    [
        ("missing_asset", ErrorCode.ENTITY_NOT_FOUND),
        ("missing_stream", ErrorCode.ENTITY_NOT_FOUND),
        ("audio_stream", ErrorCode.TRACK_TYPE_MISMATCH),
        ("unknown_conform", ErrorCode.UNSUPPORTED_CONFORM),
    ],
)
def test_structured_failure_for_corrupted_hit_references(
    corruption: str, code: ErrorCode
) -> None:
    scenario, clip = _insert_video()
    if corruption == "missing_asset":
        object.__setattr__(clip, "asset_id", "missing")
    elif corruption == "missing_stream":
        object.__setattr__(clip, "stream_id", "missing")
    elif corruption == "audio_stream":
        object.__setattr__(clip, "stream_id", "audio-0")
    else:
        object.__setattr__(clip, "conform", "future_conform")

    with pytest.raises(CoreError) as raised:
        resolve_video_at(scenario.project, scenario.timeline.id, Time.zero())
    assert raised.value.code is code


def test_round_trip_result_equivalence_and_resolver_read_only() -> None:
    scenario, _ = _insert_video()
    before = create_project_semantic_snapshot(scenario.project)
    direct = resolve_video_at(scenario.project, scenario.timeline.id, Time.zero())
    assert create_project_semantic_snapshot(scenario.project) == before

    restored = round_trip_project_v04(scenario.project)
    loaded = resolve_video_at(restored, scenario.timeline.id, Time.zero())
    assert loaded == direct
    assert create_project_semantic_snapshot(restored) == before

    assert isinstance(direct, ResolvedVideoContent)
    with pytest.raises(FrozenInstanceError):
        direct.timeline_time = Time.seconds(1)  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        direct.visible.source_frame = 0  # type: ignore[misc]


def test_resolve_clip_video_sample_uses_own_mapping_even_when_occluded() -> None:
    scenario, clip = _insert_video(duration=Time.seconds(4))
    top_track = scenario.editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.VIDEO
    )
    scenario.editor.insert_media_clip(
        clip_id="clip-top",
        track_id=top_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(10), Time.seconds(4)),
    )

    occluded = resolve_clip_video_sample(
        scenario.project, clip.id, Time.seconds(1)
    )
    assert occluded.clip_id == clip.id
    assert occluded.track_id == scenario.video_track.id
    assert occluded.source_time == Time.seconds(6)

    top = resolve_clip_video_sample(
        scenario.project, "clip-top", Time.seconds(1)
    )
    assert top.source_time == Time.seconds(11)
    assert top.source_time != occluded.source_time


def test_resolve_clip_video_sample_rejects_unknown_and_out_of_range() -> None:
    scenario, clip = _insert_video(duration=Time.seconds(2))
    with pytest.raises(CoreError) as missing:
        resolve_clip_video_sample(scenario.project, "missing-clip", Time.zero())
    assert missing.value.code is ErrorCode.ENTITY_NOT_FOUND

    with pytest.raises(CoreError) as outside:
        resolve_clip_video_sample(
            scenario.project, clip.id, Time.seconds(5)
        )
    assert outside.value.code is ErrorCode.INVALID_TIME

    with pytest.raises(CoreError) as invalid_project:
        resolve_clip_video_sample(object(), clip.id, Time.zero())  # type: ignore[arg-type]
    assert invalid_project.value.code is ErrorCode.INVALID_PROJECT


def test_resolve_clip_video_sample_matches_timeline_resolver_mapping() -> None:
    scenario, clip = _insert_video(duration=Time.seconds(2))
    at = Time.frames(7, FrameRate(25))
    per_clip = resolve_clip_video_sample(scenario.project, clip.id, at)
    layered = resolve_video_at(scenario.project, scenario.timeline.id, at)
    assert isinstance(layered, ResolvedVideoContent)
    assert layered.visible.source_time == per_clip.source_time
    assert layered.visible.sample_time == per_clip.sample_time
    assert layered.visible.source_frame == per_clip.source_frame
