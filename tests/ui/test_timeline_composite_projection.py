"""Composite Timeline projection tests for the formal consumer path.

These cover the first product vertical slice of the composite Timeline
consumer: one composite ``Clip`` projects to exactly one ``ClipView`` and one
visible card, element identity survives into the private view-model envelope,
and the card's visual key resolves back to the real Clip/Track identity
(``TE-REQ-139``-``TE-REQ-144``). This module is pure Python and needs no Qt.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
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
from movix.core._clip import (
    AudioElement,
    Clip,
    ClipCompositing,
    VideoElement,
)
from movix.core import Project
from tests.core.support import insert_caption_track
from movix.ui.viewmodel import ClipKind, TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderProjection,
    _TimelineViewportPayload,
)

_EDIT_RATE = FrameRate(25)
_LOCAL = TimeRange(Time.zero(), Time.seconds(1))


def _project() -> Project:
    project = Project.create(
        name="Composite Projection",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/camera.mov"
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(2, StreamKind.AUDIO, 3),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    insert_caption_track(editor, track_id="track-s1", name="S1")
    editor.add_track(track_id="track-m2", name="M2", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")

    local = _LOCAL
    editor.insert_clip(
        "track-m1",
        Clip(
            id="clip-av",
            name="A/V Shot",
            timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
            elements=(
                VideoElement(
                    "el-video",
                    "asset-1",
                    "stream-v",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                ),
                AudioElement(
                    "el-audio-1",
                    "asset-1",
                    "stream-a1",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                ),
                AudioElement(
                    "el-audio-2",
                    "asset-1",
                    "stream-a2",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                ),
            ),
            primary_element_id="el-video",
            compositing=ClipCompositing(),
        ),
    )

    editor.insert_clip(
        "track-m2",
        Clip(
            id="clip-audio-only",
            name="VO",
            timeline_range=TimeRange(Time.seconds(3), Time.seconds(1)),
            elements=(
                AudioElement(
                    "el-vo",
                    "asset-1",
                    "stream-a1",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    local,
                ),
            ),
            primary_element_id="el-vo",
        ),
    )
    return project


def _view_model(*, track_height: int = 64) -> TimelineViewModel:
    project = _project()
    return TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        track_height=track_height,
        main_media_track_id=project.sequence.main_media_track_id,
    )


def _projection(*, track_height: int = 64) -> _TimelineRenderProjection:
    projection = _TimelineRenderProjection(
        _view_model(track_height=track_height)
    )
    payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(1, 1),
        offset=(Fraction(0, 1), Fraction(0, 1)),
        logical_viewport_size=(Fraction(800, 1), Fraction(360, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(Time.zero(), Time.seconds(8)),
    )
    return projection._with_viewport(payload)


def _plan_for_clip(projection: _TimelineRenderProjection, clip_id: str):
    card = next(
        card
        for card in projection.snapshot.cards
        if projection._resolve_clip_id(card.visual_key) == clip_id
    )
    return card, projection._waveform_plans[card.visual_key]


def test_one_clip_projects_to_one_clip_view() -> None:
    view_model = _view_model()
    assert len(view_model.clips) == 2

    clip = next(item for item in view_model.clips if item.id == "clip-av")
    assert clip.kind is ClipKind.MEDIA
    assert clip.has_video is True
    assert clip.has_audio is True
    assert clip.element_ids == ("el-video", "el-audio-1", "el-audio-2")
    assert clip.primary_element_id == "el-video"
    # Real Clip/Track identity is preserved and the card stays one card.
    assert clip.track_id == "track-m1"
    assert clip.track_kind is TrackKind.MEDIA
    assert clip.start == Time.zero()
    assert clip.duration == Time.seconds(2)
    assert isinstance(clip.start, Time)


def test_track_kinds_and_order_follow_the_composite_graph() -> None:
    view_model = _view_model()
    # The persistent graph is ``main Media, Caption, audio-only Media``; the
    # presentation order puts the audio lane under the main lane and the
    # Caption lane at the very bottom without reordering the Project.
    assert [
        (track.id, track.persistent_index, track.kind, track.lane_group)
        for track in view_model.tracks
    ] == [
        ("track-m1", 0, TrackKind.MEDIA, "video"),
        ("track-m2", 2, TrackKind.MEDIA, "audio"),
        ("track-s1", 1, TrackKind.CAPTION, "caption"),
    ]
    assert [track.index for track in view_model.tracks] == [0, 1, 2]
    assert view_model.main_media_track_id == "track-m1"


def test_caption_track_owns_no_clip_card() -> None:
    from movix.core import CaptionCue

    project = _project()
    editor = project.edit_timeline(project.timeline.id)
    track = project.timeline.get_track("track-s1")
    editor.replace_caption(
        "track-s1",
        track.caption.with_cues(
            (
                CaptionCue(
                    "cue-1",
                    "Hello",
                    TimeRange(Time.zero(), Time.seconds(1)),
                ),
            )
        ),
    )
    view_model = TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        track_height=64,
        main_media_track_id="track-m1",
    )
    assert all(item.track_id != "track-s1" for item in view_model.clips)
    lanes = {track.id: track for track in view_model.tracks}
    assert lanes["track-s1"].kind is TrackKind.CAPTION


def test_audio_only_clip_projects_its_audio_element_identity() -> None:
    view_model = _view_model()
    clip = next(
        item for item in view_model.clips if item.id == "clip-audio-only"
    )
    assert clip.kind is ClipKind.MEDIA
    assert clip.has_video is False
    assert clip.has_audio is True
    assert clip.audio_asset_id == "asset-1"
    assert clip.audio_stream_id == "stream-a1"


def test_each_clip_projects_to_exactly_one_visible_card() -> None:
    projection = _TimelineRenderProjection(_view_model())
    snapshot = projection.snapshot
    assert len(snapshot.cards) == 2
    # A composite A/V Clip with one video and two audio elements is one card,
    # never three member cards; a Caption Track contributes no card at all.
    assert len(snapshot.clips) == 2
    card_clip_ids = {
        projection._resolve_clip_id(card.visual_key)
        for card in snapshot.cards
    }
    assert card_clip_ids == {"clip-av", "clip-audio-only"}


def test_audio_only_clip_waveform_source_carries_the_audio_element_id() -> None:
    projection = _TimelineRenderProjection(_view_model())
    sources = [
        source
        for lane_sources in projection._waveform_sources.values()
        for source in lane_sources
        if source.audio_clip_id == "clip-audio-only"
    ]
    assert len(sources) == 1
    assert sources[0].element_id == "el-vo"
    assert sources[0].asset_id == "asset-1"
    assert sources[0].stream_id == "stream-a1"
    assert sources[0].lane_index == 0


def test_multi_audio_clip_plans_every_element_as_a_stable_lane() -> None:
    projection = _TimelineRenderProjection(_view_model())
    clip_lanes = [
        lane_sources
        for lane_sources in projection._waveform_sources.values()
        if any(
            source.audio_clip_id == "clip-av" for source in lane_sources
        )
    ]
    assert len(clip_lanes) == 1
    lanes = clip_lanes[0]
    # Every Audio Element is planned, in Clip.elements order, with its own
    # exact identity and source mapping.
    assert [lane.element_id for lane in lanes] == ["el-audio-1", "el-audio-2"]
    assert [lane.lane_index for lane in lanes] == [0, 1]
    assert [lane.stream_id for lane in lanes] == ["stream-a1", "stream-a2"]
    # The card still owns a single coherent video/audio region.
    assert all(lane.card_visual_key == lanes[0].card_visual_key for lane in lanes)


def test_caption_track_produces_no_waveform_lane() -> None:
    projection = _TimelineRenderProjection(_view_model())
    caption_cards = {
        card.visual_key
        for card in projection.snapshot.cards
        if projection._resolve_clip_id(card.visual_key) == "clip-subtitle"
    }
    assert caption_cards == set()
    assert all(
        projection._resolve_clip_id(card_key) != "clip-subtitle"
        for card_key in projection._waveform_sources
    )


def test_video_card_waveform_plans_every_audio_element_as_band_lanes() -> None:
    projection = _projection()
    _card, plan = _plan_for_clip(projection, "clip-av")
    # A card that owns a Video Element keeps the fixed lower audio band.
    assert plan.layout == "band"
    assert plan.lane_count == 2
    assert plan.mode == "detailed"
    assert [lane.element_id for lane in plan.lanes] == [
        "el-audio-1",
        "el-audio-2",
    ]
    assert [lane.stream_id for lane in plan.lanes] == [
        "stream-a1",
        "stream-a2",
    ]
    assert [lane.lane_index for lane in plan.lanes] == [0, 1]
    # Each lane keeps its own exact element source window.
    assert all(lane.cells for lane in plan.lanes)


def test_audio_only_card_waveform_uses_the_whole_card() -> None:
    projection = _projection()
    _card, plan = _plan_for_clip(projection, "clip-audio-only")
    assert plan.layout == "full"
    assert plan.lane_count == 1
    assert plan.lanes[0].element_id == "el-vo"


def test_multi_lane_waveform_samples_carry_stable_lane_identity() -> None:
    projection = _projection()
    _card, plan = _plan_for_clip(projection, "clip-av")
    visual = next(
        value
        for value in projection.snapshot.waveform_visuals
        if value.card_visual_key == plan.card_visual_key
    )
    assert visual.layout == "band"
    assert visual.mode == "detailed"
    assert visual.lane_count == 2
    assert {
        (sample.lane_index, sample.lane_count)
        for sample in visual.samples
    } == {(0, 2), (1, 2)}
    expected = tuple(
        (lane.lane_index, cell.local_x, cell.local_width)
        for lane in plan.lanes
        for cell in lane.cells
    )
    assert tuple(
        (sample.lane_index, sample.local_x, sample.local_width)
        for sample in visual.samples
    ) == expected


def test_compact_mode_when_the_band_cannot_give_every_lane_height() -> None:
    projection = _projection(track_height=16)
    _card, plan = _plan_for_clip(projection, "clip-av")
    assert plan.layout == "band"
    assert plan.lane_count == 2
    # 16px card => ~5.6px band => ~2.8px per lane, below the visible minimum.
    assert plan.mode == "compact"


def test_two_elements_on_one_stream_share_the_physical_cache_identity() -> None:
    project = _project()
    # A second audio element reading the same stream/window as the first: the
    # plan lane identity differs but the physical source identity is shared, so
    # both lanes reuse one decoded chunk.
    editor = project.edit_timeline("timeline-1")
    editor.insert_clip(
        "track-m2",
        Clip(
            id="clip-shared",
            name="Shared source",
            timeline_range=TimeRange(Time.seconds(6), Time.seconds(1)),
            elements=(
                AudioElement(
                    "el-shared-1",
                    "asset-1",
                    "stream-a1",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    TimeRange(Time.zero(), Time.seconds(1)),
                ),
                AudioElement(
                    "el-shared-2",
                    "asset-1",
                    "stream-a1",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    TimeRange(Time.zero(), Time.seconds(1)),
                ),
            ),
            primary_element_id="el-shared-1",
        ),
    )
    projection = _TimelineRenderProjection(
        TimelineViewModel.from_timeline(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
            main_media_track_id=project.sequence.main_media_track_id,
        )
    )
    lanes = next(
        lane_sources
        for lane_sources in projection._waveform_sources.values()
        if any(source.element_id == "el-shared-1" for source in lane_sources)
    )
    assert [lane.element_id for lane in lanes] == [
        "el-shared-1",
        "el-shared-2",
    ]
    physical = {
        (lane.asset_id, lane.stream_id, lane.source_start, lane.duration)
        for lane in lanes
    }
    assert len(physical) == 1


def test_card_visual_keys_resolve_to_real_track_identity() -> None:
    projection = _TimelineRenderProjection(_view_model())
    snapshot = projection.snapshot
    by_clip: dict[str, str] = {}
    for card in snapshot.cards:
        clip_id = projection._resolve_clip_id(card.visual_key)
        track_id = projection._member_track_id(card.visual_key)
        assert track_id is not None
        by_clip[clip_id] = track_id
        assert projection._resolve_visual_key(clip_id) == card.visual_key
    assert by_clip == {
        "clip-av": "track-m1",
        "clip-audio-only": "track-m2",
    }


def test_card_has_audio_flag_drives_the_filmstrip_region() -> None:
    """Goal 1: the leaf needs to know whether a card owns any Audio Element.

    A card with audio keeps the 65/35 filmstrip/band split; a video-only card
    uses the whole card for the filmstrip. The flag is a pure projection of the
    Clip's element composition, so Detach of the last Audio Element flips it.
    """

    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.insert_clip(
        "track-m2",
        Clip(
            id="clip-video-only",
            name="Video only",
            timeline_range=TimeRange(Time.seconds(6), Time.seconds(1)),
            elements=(
                VideoElement(
                    "el-video-only",
                    "asset-1",
                    "stream-v",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    TimeRange(Time.zero(), Time.seconds(1)),
                ),
            ),
            primary_element_id="el-video-only",
            compositing=ClipCompositing(),
        ),
    )
    projection = _TimelineRenderProjection(
        TimelineViewModel.from_timeline(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
            main_media_track_id=project.sequence.main_media_track_id,
        )
    )
    has_audio = {
        projection._resolve_clip_id(card.visual_key): card.has_audio
        for card in projection.snapshot.cards
    }
    assert has_audio["clip-av"] is True
    assert has_audio["clip-audio-only"] is True
    assert has_audio["clip-video-only"] is False

    # No waveform lane is planned for a video-only card.
    assert "clip-video-only" not in {
        projection._resolve_clip_id(key)
        for key in projection._waveform_sources
    }
