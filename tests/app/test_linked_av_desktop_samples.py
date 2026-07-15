from __future__ import annotations

from pathlib import Path

from movix.app import TimelineEditCoordinator
from movix.core import Project, Time
from movix.ui import MoveClipIntent


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "media"
BOUND_PROJECT = FIXTURE_ROOT / "linked_av_project.movix.json"
UNBOUND_PROJECT = FIXTURE_ROOT / "linked_av_unbound_project.movix.json"


def test_bound_desktop_sample_selects_second_global_video_stream() -> None:
    project = Project.load_json(BOUND_PROJECT)
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id="timeline-main",
        project_json_path=BOUND_PROJECT,
    )
    state = coordinator.preview.seek(Time.zero())

    assert state.request is not None
    assert state.request.stream_id == "video-stream-2"
    assert state.request.binding is not None
    assert state.request.binding.container_stream_index == 2
    assert state.request.binding.format_stream_id == 3
    assert state.request.display_transform.rotation_degrees_cw == 0
    clips = {clip.id: clip for clip in coordinator.build_view_model().clips}
    assert clips["clip-video-1"].linked_partner_clip_id == "clip-audio-1"
    assert clips["clip-audio-1"].linked_partner_clip_id == "clip-video-1"


def test_unbound_desktop_sample_edits_history_but_requests_no_physical_fallback() -> None:
    project = Project.load_json(UNBOUND_PROJECT)
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id="timeline-main",
        project_json_path=UNBOUND_PROJECT,
    )
    state = coordinator.preview.seek(Time.zero())
    assert state.request is not None
    assert state.request.binding is None

    moved = coordinator.apply_move_intent(
        MoveClipIntent("clip-audio-1", Time.seconds(1))
    )
    undone = coordinator.undo()
    redone = coordinator.redo()

    assert moved.accepted and undone.accepted and redone.accepted
    timeline = project.get_timeline("timeline-main")
    assert timeline.get_item("clip-video-1").timeline_range.start == Time.seconds(1)
    assert timeline.get_item("clip-audio-1").timeline_range.start == Time.seconds(1)
