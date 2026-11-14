from __future__ import annotations

from fractions import Fraction
from unittest import TestCase

from movix.core import FrameRate, Project, Time, TimeRange, TrackKind
from movix.ui.viewmodel import ClipKind, TimelineViewModel

from tests.core.support import make_empty_project, make_scenario


class TimelineViewModelContractTests(TestCase):
    def test_empty_timeline_generates_empty_tracks_and_clips(self) -> None:
        project = make_empty_project(
            name="Empty project", project_id="project-empty"
        )
        timeline = project.timeline

        view_model = TimelineViewModel.from_timeline(
            timeline, edit_rate=project.sequence.program_settings.edit_rate
        )

        self.assertEqual(view_model.timeline_id, "timeline-1")
        self.assertEqual(view_model.timeline_name, "Main")
        self.assertEqual(view_model.duration, Time.zero())
        self.assertEqual(view_model.tracks, ())
        self.assertEqual(view_model.clips, ())
        self.assertEqual(view_model.content_width, Fraction(0, 1))

    def test_track_order_and_y_coordinates_follow_core_timeline(self) -> None:
        scenario = make_scenario()
        timeline = scenario.editor.timeline

        view_model = TimelineViewModel.from_timeline(
            timeline,
            edit_rate=scenario.project.sequence.program_settings.edit_rate,
            track_height=40,
            track_gap=8,
            ruler_height=24,
        )

        # Stable visual hierarchy (offsets from the 40px baseline): empty
        # secondary Media tracks are shorter, an audio-only secondary Media
        # track shares that height, and Subtitle is the shortest lane. Y is the
        # cumulative sum of the ruler, the reserved new-Track band (TE-REQ-156),
        # each lane's own height and the gaps.
        self.assertEqual(
            [(track.id, track.index, track.y, track.height) for track in view_model.tracks],
            [
                ("track-v1", 0, Fraction(52, 1), 32),
                ("track-a1", 1, Fraction(92, 1), 32),
                ("track-s1", 2, Fraction(132, 1), 24),
            ],
        )
        self.assertEqual(view_model.new_track_band.y, Fraction(24, 1))
        self.assertEqual(view_model.new_track_band.height, 28)
        self.assertEqual(
            [track.kind for track in view_model.tracks],
            [TrackKind.MEDIA, TrackKind.MEDIA, TrackKind.CAPTION],
        )
        self.assertEqual(view_model.content_height, Fraction(156, 1))

    def test_main_media_track_is_the_tallest_lane(self) -> None:
        scenario = make_scenario()
        view_model = TimelineViewModel.from_timeline(
            scenario.editor.timeline,
            edit_rate=scenario.project.sequence.program_settings.edit_rate,
            track_height=64,
            main_media_track_id=scenario.video_track.id,
        )
        by_id = {track.id: track for track in view_model.tracks}
        self.assertEqual(by_id[scenario.video_track.id].height, 80)
        self.assertEqual(by_id[scenario.audio_track.id].height, 56)
        self.assertEqual(by_id[scenario.caption_track.id].height, 48)

    def test_clip_rectangles_are_derived_from_timeline_ranges(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-video",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(0), Time.seconds(3)),
            name="Camera A",
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-audio",
            track_id=scenario.audio_track.id,
            asset_id=scenario.asset.id,
            stream_id="audio-0",
            at=Time.seconds(1),
            source_range=TimeRange(Time.seconds(4), Time.seconds(2)),
            name="Audio A",
        )

        view_model = TimelineViewModel.from_timeline(
            scenario.editor.timeline,
            edit_rate=scenario.project.sequence.program_settings.edit_rate,
            pixels_per_second=50,
            track_height=32,
            track_gap=4,
            ruler_height=16,
        )

        clips_by_id = {clip.id: clip for clip in view_model.clips}
        video = clips_by_id["clip-video"]
        audio = clips_by_id["clip-audio"]

        self.assertEqual(video.kind, ClipKind.MEDIA)
        self.assertEqual(video.track_id, "track-v1")
        self.assertEqual(video.track_index, 0)
        self.assertEqual(video.label, "Camera A")
        self.assertEqual(video.x, Fraction(100, 1))
        self.assertEqual(video.y, Fraction(44, 1))
        self.assertEqual(video.width, Fraction(150, 1))
        self.assertEqual(video.height, 32)

        self.assertEqual(audio.track_id, "track-a1")
        self.assertEqual(audio.track_index, 1)
        self.assertEqual(audio.x, Fraction(50, 1))
        self.assertEqual(audio.y, Fraction(80, 1))
        self.assertEqual(audio.width, Fraction(100, 1))

    def test_caption_track_contributes_no_clip_card(self) -> None:
        from movix.core import CaptionCue

        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-video",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        )
        scenario.editor.replace_caption(
            scenario.caption_track.id,
            scenario.caption_track.caption.with_cues(
                (
                    CaptionCue(
                        "cue-1",
                        "Hello",
                        TimeRange(Time.seconds(0), Time.seconds(2)),
                    ),
                )
            ),
        )

        view_model = TimelineViewModel.from_timeline(
            scenario.editor.timeline,
            edit_rate=scenario.project.sequence.program_settings.edit_rate,
        )
        clips_by_id = {clip.id: clip for clip in view_model.clips}
        tracks_by_id = {track.id: track for track in view_model.tracks}

        self.assertEqual(tuple(clips_by_id), ("clip-video",))
        self.assertEqual(clips_by_id["clip-video"].kind, ClipKind.MEDIA)
        self.assertEqual(
            tracks_by_id["track-s1"].kind, TrackKind.CAPTION
        )

    def test_clip_color_legacy_display_hint_remains_unchanged(self) -> None:
        from movix.ui.viewmodel.timeline import _clip_color

        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-video",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-audio",
            track_id=scenario.audio_track.id,
            asset_id=scenario.asset.id,
            stream_id="audio-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
        )
        view_model = TimelineViewModel.from_timeline(
            scenario.editor.timeline,
            edit_rate=scenario.project.sequence.program_settings.edit_rate,
        )
        clips_by_id = {clip.id: clip for clip in view_model.clips}
        video_item = scenario.editor.timeline.get_track("track-v1").items[0]
        audio_item = scenario.editor.timeline.get_track("track-a1").items[0]

        self.assertEqual(clips_by_id["clip-video"].color, "#3b82f6")
        self.assertEqual(clips_by_id["clip-audio"].color, "#10b981")
        self.assertEqual(_clip_color(video_item), "#3b82f6")
        self.assertEqual(_clip_color(audio_item), "#10b981")

    def test_time_ticks_cover_timeline_duration(self) -> None:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-late",
            track_id=scenario.audio_track.id,
            asset_id=scenario.asset.id,
            stream_id="audio-0",
            at=Time.seconds(1),
            source_range=TimeRange(Time.seconds(1), Time.seconds(3)),
        )

        view_model = TimelineViewModel.from_timeline(
            scenario.editor.timeline,
            edit_rate=scenario.project.sequence.program_settings.edit_rate,
            pixels_per_second=25,
            tick_interval=Time.seconds(2),
        )

        self.assertEqual(
            [(tick.time, tick.x, tick.label) for tick in view_model.ticks],
            [
                (Time.seconds(0), Fraction(0, 1), "0s"),
                (Time.seconds(2), Fraction(50, 1), "2s"),
                (Time.seconds(4), Fraction(100, 1), "4s"),
            ],
        )
        self.assertEqual(view_model.duration, Time.seconds(4))
        self.assertEqual(view_model.content_width, Fraction(100, 1))


def test_decimal_seconds_label_is_exact_or_falls_back_to_the_fraction() -> None:
    """One duration text for the seam block and the Inspector.

    The label is a presentation of an exact ``Time``: a duration that is a
    finite decimal is shown as seconds (``15/30`` frames -> ``0.5s``) and
    anything else keeps the exact fraction form instead of rounding a frame
    away.
    """

    from movix.core import FrameRate, Time
    from movix.ui.viewmodel.timeline import _format_decimal_seconds_label

    assert _format_decimal_seconds_label(Time.frames(15, FrameRate(30))) == "0.5s"
    assert _format_decimal_seconds_label(Time.frames(12, FrameRate(25))) == "0.48s"
    assert _format_decimal_seconds_label(Time.frames(75, FrameRate(30))) == "2.5s"
    assert _format_decimal_seconds_label(Time.frames(1, FrameRate(30))) == (
        "1/30s"
    )
    assert _format_decimal_seconds_label(Time.frames(3, FrameRate(25))) == "0.12s"
