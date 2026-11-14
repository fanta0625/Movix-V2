"""Presentation-only Timeline lane order (``TE-REQ-014``/``TE-REQ-015``).

The Timeline shows secondary video lanes above the main Media lane, audio-only
Media lanes below it, dedicated Graphics lanes under the audio band and Caption
lanes at the very bottom. The order is a pure derivation of the single Project
graph by the one ViewModel owner: `timeline.tracks` keeps its persistent order,
Track identities keep their `track_id`, and every reorder ordinal stays a Core
index rather than a display position.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    CaptionCue,
    ContainerStreamBinding,
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsShapeStyle,
    GraphicsTrack,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, ClipCompositing, VideoElement
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderProjection,
)

from tests.core.support import insert_caption_track

_RATE = FrameRate(25)
_SECOND = TimeRange(Time.zero(), Time.seconds(1))


def _project() -> Project:
    project = Project.create(
        name="Lane order",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _RATE, ProgramCanvas(1920, 1080, Fraction(1, 1))
        ),
        project_id="project-order",
        sequence_id="sequence-order",
        timeline_id="timeline-order",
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
                frame_rate=_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a"),
    )
    return project


def _insert_video_clip(project: Project, track_id: str, clip_id: str) -> None:
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_clip(
        track_id,
        Clip(
            clip_id,
            clip_id,
            _SECOND,
            (VideoElement(f"{clip_id}-v", "asset-1", "stream-v", _SECOND, _SECOND),),
            primary_element_id=f"{clip_id}-v",
            compositing=ClipCompositing(),
        ),
    )


def _insert_audio_clip(project: Project, track_id: str, clip_id: str) -> None:
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_clip(
        track_id,
        Clip(
            clip_id,
            clip_id,
            _SECOND,
            (AudioElement(f"{clip_id}-a", "asset-1", "stream-a", _SECOND, _SECOND),),
            primary_element_id=f"{clip_id}-a",
        ),
    )


def _view(project: Project, *, pixels_per_second: int = 100) -> TimelineViewModel:
    return TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=pixels_per_second,
        main_media_track_id=project.sequence.main_media_track_id,
        main_caption_track_id=project.sequence.main_caption_track_id,
    )


def _mixed_project(*, caption_cues: tuple[CaptionCue, ...] = ()) -> Project:
    """Persistent order: main video, secondary video, audio, caption."""

    project = _project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-main", name="V1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-overlay", name="V2", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-audio", name="A1", kind=TrackKind.MEDIA)
    insert_caption_track(
        editor, track_id="track-caption", name="S1", cues=caption_cues
    )
    _insert_video_clip(project, "track-main", "clip-main")
    _insert_video_clip(project, "track-overlay", "clip-overlay")
    _insert_audio_clip(project, "track-audio", "clip-audio")
    project.edit_timeline(project.timeline.id).set_main_media_track("track-main")
    return project


def test_new_track_band_sits_above_the_video_band() -> None:
    """``TE-REQ-156``: the reserved band owns the space above the video band."""

    view = _view(_mixed_project())
    band = view.new_track_band
    assert band is not None
    assert band.y == Fraction(32)
    assert band.height == 28
    assert band.lane_group == "video"
    # Every lane starts below the band, so the band is real space rather than an
    # overlay on the first video row.
    assert band.y + band.height == view.tracks[0].y
    assert view.tracks[0].id == "track-overlay"
    # The band is not a Track: no identity, no extra lane, no Core order change.
    assert [track.id for track in view.tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-caption",
    ]
    assert view.content_height == view.tracks[-1].y + view.tracks[-1].height


def test_empty_timeline_reserves_no_new_track_band() -> None:
    """The zero-Track first drop keeps its existing rule (``TE-REQ-113``)."""

    project = Project.create(
        name="Empty band",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _RATE, ProgramCanvas(1920, 1080, Fraction(1, 1))
        ),
        project_id="project-empty-band",
        sequence_id="sequence-empty-band",
        timeline_id="timeline-empty-band",
    )
    view = _view(project)
    assert view.new_track_band is None
    assert view.tracks == ()
    assert view.content_height == Fraction(32)


def test_secondary_video_lanes_sit_above_the_main_media_lane() -> None:
    project = _mixed_project()
    view = _view(project)

    assert [track.id for track in view.tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-caption",
    ]
    # The lane heights keep the accepted 80/64/56/48 hierarchy for the lane
    # groups, and they follow the track rather than the display position.
    assert [track.height for track in view.tracks] == [64, 80, 56, 48]
    assert [track.lane_group for track in view.tracks] == [
        "video",
        "video",
        "audio",
        "caption",
    ]
    # Presentation-only: the Core order is untouched.
    assert [track.id for track in project.timeline.tracks] == [
        "track-main",
        "track-overlay",
        "track-audio",
        "track-caption",
    ]
    assert [track.persistent_index for track in view.tracks] == [1, 0, 2, 3]


def test_card_and_cue_indices_follow_the_display_lane_not_core_order() -> None:
    project = _mixed_project(
        caption_cues=(
            CaptionCue(
                "cue-1", "hello", TimeRange(Time.zero(), Time.seconds(1))
            ),
        )
    )
    view = _view(project)
    assert len(view.caption_cues) == 1

    lane_by_track = {track.id: track for track in view.tracks}
    for card in view.clips:
        lane = view.tracks[card.track_index]
        assert lane.id == card.track_id
        assert card.y == lane.y
        assert card.height <= lane.height
    for cue in view.caption_cues:
        assert view.tracks[cue.track_index].id == "track-caption"
    # The main lane still owns the tallest lane height even though it is no
    # longer the first one.
    assert lane_by_track["track-main"].height > lane_by_track["track-overlay"].height


def test_audio_only_media_lanes_sit_below_the_main_lane_in_core_order() -> None:
    project = _mixed_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-audio-2", name="A2", kind=TrackKind.MEDIA)
    _insert_audio_clip(project, "track-audio-2", "clip-audio-2")

    view = _view(project)
    assert [track.id for track in view.tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-audio-2",
        "track-caption",
    ]


def test_caption_lanes_stay_at_the_very_bottom_under_graphics() -> None:
    project = _mixed_project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-graphics",
        name="G1",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(
            (
                GraphicObject(
                    "graphic-1",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    GraphicsFade(),
                    GraphicsShapeStyle.solid(
                        GraphicsColor(10, 20, 30, 255), Fraction(1, 2)
                    ),
                ),
            )
        ),
    )

    view = _view(project)
    assert [track.id for track in view.tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-graphics",
        "track-caption",
    ]
    assert [track.lane_group for track in view.tracks] == [
        "video",
        "video",
        "audio",
        "graphics",
        "caption",
    ]
    assert view.tracks[view.graphics_objects[0].track_index].id == "track-graphics"


def test_empty_media_lane_is_an_audio_lane_below_the_main_lane() -> None:
    project = _mixed_project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-empty", name="A2", kind=TrackKind.MEDIA
    )

    view = _view(project)
    assert [track.id for track in view.tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-empty",
        "track-caption",
    ]
    assert view.tracks[3].lane_group == "audio"


def test_empty_media_lane_rebands_when_it_receives_a_video_clip() -> None:
    """An empty Media Track's band is derived from content, not persisted.

    A Media Track carries no band field of its own, so the lane it displays in
    is re-derived from the accepted Project: an empty Track shows in the audio
    band, receiving a Video Clip moves it into the video band, and removing
    that Clip puts it back in the audio band without touching the persistent
    ``timeline.tracks`` order or any Track identity.
    """

    project = _mixed_project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-empty", name="A2", kind=TrackKind.MEDIA
    )
    assert [track.id for track in _view(project).tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-empty",
        "track-caption",
    ]

    _insert_video_clip(project, "track-empty", "clip-empty")
    rebounded = _view(project)
    assert [track.id for track in rebounded.tracks] == [
        "track-empty",
        "track-overlay",
        "track-main",
        "track-audio",
        "track-caption",
    ]
    assert rebounded.tracks[0].lane_group == "video"
    assert [track.height for track in rebounded.tracks] == [64, 64, 80, 56, 48]
    # Only the presentation order moved.
    assert [track.id for track in project.timeline.tracks] == [
        "track-main",
        "track-overlay",
        "track-audio",
        "track-caption",
        "track-empty",
    ]
    assert rebounded.tracks[0].persistent_index == 4

    project.edit_timeline(project.timeline.id).remove_clip("clip-empty")
    restored = _view(project)
    assert [track.id for track in restored.tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-empty",
        "track-caption",
    ]
    assert restored.tracks[3].lane_group == "audio"
    assert restored.tracks[3].height == 56


def test_no_main_identity_keeps_the_reverse_layer_order_in_the_video_band() -> None:
    """Without a main identity the video band still reads top layer first."""

    project = _mixed_project()
    project.edit_timeline(project.timeline.id).set_main_media_track(None)

    view = _view(project)
    # Core order stays ``track-main`` (0) then ``track-overlay`` (1), so
    # ``track-overlay`` composites on top and therefore displays on top.
    assert [track.id for track in view.tracks] == [
        "track-overlay",
        "track-main",
        "track-audio",
        "track-caption",
    ]
    assert [track.height for track in view.tracks] == [64, 64, 56, 48]


def test_main_identity_moves_the_pinned_lane_without_reordering_core() -> None:
    project = _mixed_project()
    project.edit_timeline(project.timeline.id).set_main_media_track("track-overlay")

    view = _view(project)
    assert [track.id for track in view.tracks] == [
        "track-main",
        "track-overlay",
        "track-audio",
        "track-caption",
    ]
    assert [track.height for track in view.tracks] == [64, 80, 56, 48]
    assert [track.id for track in project.timeline.tracks] == [
        "track-main",
        "track-overlay",
        "track-audio",
        "track-caption",
    ]


def test_display_order_is_independent_of_zoom() -> None:
    project = _mixed_project()
    for pixels_per_second in (17, 100, 480):
        view = _view(project, pixels_per_second=pixels_per_second)
        assert [track.id for track in view.tracks] == [
            "track-overlay",
            "track-main",
            "track-audio",
            "track-caption",
        ]
        # Vertical geometry never depends on horizontal zoom; the reserved
        # new-Track band (TE-REQ-156) shifts every lane down by its height.
        assert view.new_track_band is not None
        assert view.new_track_band.y == Fraction(32)
        assert view.new_track_band.height == 28
        assert [track.y for track in view.tracks] == [
            Fraction(60),
            Fraction(128),
            Fraction(212),
            Fraction(272),
        ]


def test_reorder_ordinals_are_core_indices_of_the_lane_group() -> None:
    project = _mixed_project()
    view = _view(project)
    projection = _TimelineRenderProjection(view)
    by_id = {
        track.id: projection._resolve_track_target(
            projection.snapshot.tracks[track.index].visual_key
        )
        for track in view.tracks
    }

    # The main Media lane is pinned by identity, so it is never a reorder
    # neighbour of a secondary video lane.
    assert by_id["track-main"].move_up_ordinal is None
    assert by_id["track-main"].move_down_ordinal is None
    # One secondary video lane: nothing to swap with inside the video band.
    assert by_id["track-overlay"].move_up_ordinal is None
    assert by_id["track-overlay"].move_down_ordinal is None
    # The audio band reorders with Core indices (persistent index 2).
    assert by_id["track-audio"].move_up_ordinal is None
    assert by_id["track-audio"].move_down_ordinal is None
    # Caption lanes keep their own band.
    assert by_id["track-caption"].move_up_ordinal is None
    assert by_id["track-caption"].move_down_ordinal is None


def test_reorder_ordinals_swap_adjacent_lanes_inside_one_group() -> None:
    project = _mixed_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-audio-2", name="A2", kind=TrackKind.MEDIA)
    _insert_audio_clip(project, "track-audio-2", "clip-audio-2")
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-overlay-2", name="V3", kind=TrackKind.MEDIA)
    _insert_video_clip(project, "track-overlay-2", "clip-overlay-2")

    # Core order: main(0), overlay(1), audio(2), caption(3), audio-2(4),
    # overlay-2(5). The presentation order regroups them without reordering.
    assert [track.id for track in project.timeline.tracks] == [
        "track-main",
        "track-overlay",
        "track-audio",
        "track-caption",
        "track-audio-2",
        "track-overlay-2",
    ]
    view = _view(project)
    # The video band reads top-to-bottom as the reverse of the canonical layer
    # order: ``track-overlay-2`` owns the highest Core index and therefore
    # composites - and displays - above ``track-overlay`` and the main lane.
    assert [track.id for track in view.tracks] == [
        "track-overlay-2",
        "track-overlay",
        "track-main",
        "track-audio",
        "track-audio-2",
        "track-caption",
    ]
    projection = _TimelineRenderProjection(view)
    by_id = {
        track.id: projection._resolve_track_target(
            projection.snapshot.tracks[track.index].visual_key
        )
        for track in view.tracks
    }
    # Secondary video lanes reorder among themselves: swapping the first two
    # video lanes writes the neighbouring Core index, never a display position.
    assert by_id["track-overlay-2"].move_up_ordinal is None
    assert by_id["track-overlay-2"].move_down_ordinal == 1
    assert by_id["track-overlay"].move_up_ordinal == 5
    assert by_id["track-overlay"].move_down_ordinal is None
    # Audio lanes: persistent 2 and 4.
    assert by_id["track-audio"].move_up_ordinal is None
    assert by_id["track-audio"].move_down_ordinal == 4
    assert by_id["track-audio-2"].move_up_ordinal == 2
    assert by_id["track-audio-2"].move_down_ordinal is None

    # Applying the ordinal really swaps the two displayed video lanes and the
    # composite order they project.
    project.edit_timeline(project.timeline.id).reorder_track(
        "track-overlay-2",
        by_id["track-overlay-2"].move_down_ordinal,
    )
    reordered = _view(project)
    assert [track.id for track in reordered.tracks] == [
        "track-overlay",
        "track-overlay-2",
        "track-main",
        "track-audio",
        "track-audio-2",
        "track-caption",
    ]
    assert [track.id for track in project.timeline.tracks] == [
        "track-main",
        "track-overlay-2",
        "track-overlay",
        "track-audio",
        "track-caption",
        "track-audio-2",
    ]


def test_track_visual_keys_follow_persistent_identity() -> None:
    project = _mixed_project()
    view = _view(project)
    projection = _TimelineRenderProjection(view)

    keys = {
        track.id: projection.snapshot.tracks[track.index].visual_key
        for track in view.tracks
    }
    # Display position 0 is the secondary lane but the key still names the Core
    # index of that Track, so a lane order change never invents a new identity.
    assert keys["track-overlay"] == "track-00000001"
    assert keys["track-main"] == "track-00000000"
    assert keys["track-audio"] == "track-00000002"
    assert keys["track-caption"] == "track-00000003"


@pytest.mark.parametrize("main_track_id", ("track-main", "track-overlay"))
def test_card_geometry_stays_inside_its_own_lane(main_track_id: str) -> None:
    project = _mixed_project()
    project.edit_timeline(project.timeline.id).set_main_media_track(main_track_id)
    view = _view(project)
    lanes = {track.id: track for track in view.tracks}
    for card in view.clips:
        lane = lanes[card.track_id]
        assert lane.y <= card.y
        assert card.y + card.height <= lane.y + lane.height
