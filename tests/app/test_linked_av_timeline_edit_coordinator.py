from __future__ import annotations

from pathlib import Path

import pytest

from movix.app import TimelineEditCoordinator
from movix.core import FrameRate, Time, TimeRange
from movix.ui import (
    MoveClipIntent,
    SplitClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)

from tests.core.support import make_linked_av_scenario


def test_either_member_intent_updates_pair_view_model_and_preview_generation() -> None:
    scenario = make_linked_av_scenario()
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id="timeline-1",
    )
    initial_generation = coordinator.preview.state.generation

    result = coordinator.apply_move_intent(
        MoveClipIntent("clip-audio-left", Time.seconds(5))
    )

    assert result.accepted
    assert result.preview_state.generation > initial_generation
    clips = {clip.id: clip for clip in result.view_model.clips}
    assert clips["clip-video-left"].start == Time.seconds(5)
    assert clips["clip-audio-left"].start == Time.seconds(5)
    assert clips["clip-video-left"].av_link_id == "link-left"
    assert clips["clip-video-left"].linked_partner_clip_id == "clip-audio-left"
    assert clips["clip-audio-left"].linked_partner_clip_id == "clip-video-left"
    assert clips["clip-video-left"].is_linked
    assert clips["clip-audio-left"].is_linked


def test_linked_trim_start_clamp_intersects_both_tracks() -> None:
    scenario = make_linked_av_scenario(
        edit_rate=FrameRate(2, 1),
        source_rate=FrameRate(2, 1),
    )
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id="timeline-1",
    )
    assert coordinator.apply_trim_start_intent(
        TrimClipStartIntent("clip-video-left", Time.seconds(2))
    ).accepted
    scenario.editor.insert_media_clip(
        clip_id="video-before",
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
    )
    scenario.editor.insert_media_clip(
        clip_id="audio-before",
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(10), Time.seconds("3/2")),
    )

    result = coordinator.apply_trim_start_intent(
        TrimClipStartIntent("clip-audio-left", Time.zero())
    )

    assert result.accepted
    timeline = scenario.project.get_timeline("timeline-1")
    assert timeline.get_item("clip-video-left").timeline_range.start == Time.seconds(
        "3/2"
    )
    assert timeline.get_item("clip-audio-left").timeline_range.start == Time.seconds(
        "3/2"
    )


def test_linked_trim_end_clamp_intersects_both_tracks_and_stream_durations() -> None:
    scenario = make_linked_av_scenario(
        edit_rate=FrameRate(2, 1),
        source_rate=FrameRate(2, 1),
        video_duration=Time.seconds(5),
        audio_duration=Time.seconds(20),
    )
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id="timeline-1",
    )
    assert coordinator.apply_trim_end_intent(
        TrimClipEndIntent("clip-audio-left", Time.seconds(2))
    ).accepted
    scenario.editor.insert_media_clip(
        clip_id="video-after",
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds("9/2"),
        source_range=TimeRange(Time.seconds(3), Time.seconds("1/2")),
    )
    scenario.editor.insert_media_clip(
        clip_id="audio-after",
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.seconds("7/2"),
        source_range=TimeRange(Time.seconds(10), Time.seconds("1/2")),
    )

    result = coordinator.apply_trim_end_intent(
        TrimClipEndIntent("clip-video-left", Time.seconds(10))
    )

    assert result.accepted
    timeline = scenario.project.get_timeline("timeline-1")
    assert timeline.get_item("clip-video-left").timeline_range.end == Time.seconds(
        "7/2"
    )
    assert timeline.get_item("clip-audio-left").timeline_range.end == Time.seconds(
        "7/2"
    )


def test_linked_split_undo_redo_uses_fixed_ids_through_app() -> None:
    scenario = make_linked_av_scenario()
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id="timeline-1",
    )

    split = coordinator.apply_split_intent(
        SplitClipIntent("clip-audio-left", Time.seconds(2))
    )
    split_timeline = scenario.project.get_timeline("timeline-1")
    right_link = next(
        link for link in split_timeline.av_clip_links if link.id != "link-left"
    )
    right_ids = (right_link.video_clip_id, right_link.audio_clip_id, right_link.id)
    undone = coordinator.undo()
    redone = coordinator.redo()

    assert split.accepted and undone.accepted and redone.accepted
    ids = {clip.id for clip in redone.view_model.clips}
    assert right_ids[0] in ids
    assert right_ids[1] in ids
    assert scenario.project.get_timeline("timeline-1").get_av_clip_link(
        right_ids[2]
    )


def test_bound_and_unbound_pairs_have_identical_app_edit_results() -> None:
    project_states = []
    for bound in (False, True):
        scenario = make_linked_av_scenario(
            video_bound=bound,
            audio_bound=bound,
        )
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id="timeline-1",
        )
        assert coordinator.apply_move_intent(
            MoveClipIntent("clip-video-left", Time.seconds(5))
        ).accepted
        assert coordinator.apply_trim_end_intent(
            TrimClipEndIntent("clip-audio-left", Time.seconds(8))
        ).accepted
        timeline = scenario.project.get_timeline("timeline-1")
        project_states.append(
            (
                timeline.get_item("clip-video-left").timeline_range,
                timeline.get_item("clip-video-left").source_range,
                timeline.get_item("clip-audio-left").timeline_range,
                timeline.get_item("clip-audio-left").source_range,
            )
        )
    assert project_states[0] == project_states[1]


def test_failed_project_save_does_not_mark_linked_history_saved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = make_linked_av_scenario()
    target = tmp_path / "project.movix.json"
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id="timeline-1",
        project_json_path=target,
    )
    assert coordinator.apply_move_intent(
        MoveClipIntent("clip-video-left", Time.seconds(5))
    ).accepted

    def fail_save(path: object) -> None:
        raise OSError("simulated save failure")

    monkeypatch.setattr(scenario.project, "save_json", fail_save)
    with pytest.raises(OSError, match="simulated save failure"):
        coordinator.save_project()

    assert coordinator.is_dirty
    assert coordinator.can_undo
    assert not target.exists()


def test_linked_history_conflict_rebuilds_latest_view_model_and_preview() -> None:
    scenario = make_linked_av_scenario()
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id="timeline-1",
    )
    assert coordinator.apply_move_intent(
        MoveClipIntent("clip-video-left", Time.seconds(5))
    ).accepted
    scenario.editor.trim_linked_av_end("link-left", Time.seconds(8))
    generation = coordinator.preview.state.generation

    result = coordinator.undo()

    assert not result.accepted
    assert result.error is not None
    assert result.error.code == "history_conflict"
    assert result.preview_state.generation > generation
    clips = {clip.id: clip for clip in result.view_model.clips}
    assert clips["clip-video-left"].start == Time.seconds(5)
    assert clips["clip-video-left"].duration == Time.seconds(3)
    assert clips["clip-audio-left"].duration == Time.seconds(3)
