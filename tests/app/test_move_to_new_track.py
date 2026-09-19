"""Atomic track creation, exact Move and source cleanup regressions."""

from pathlib import Path

import pytest

from movix.app import TimelineEditCoordinator
from movix.core import Time, TimeRange
from movix.editing import (
    AddTrackEdit,
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditStatus,
)
from tests.app.test_timeline_cross_track_move import _make_project
from tests.app.test_track_add_remove import stage_session


@pytest.mark.parametrize("new_start", [Time.zero(), Time.seconds(5)])
def test_first_main_clip_moves_to_new_track_while_tail_compacts(
    new_start: Time,
) -> None:
    project = _make_project(linked=False)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(2),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-v1-tail",
    )
    project._replace_main_video_track("track-v1")
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1", ("clip-v1",), expected=before.editing.version
    )

    candidate = coordinator._batch_move_candidate_at(
        plan,
        target_track_id=plan.new_track.id,
        new_start=new_start,
        expected=before.editing.version,
        magnetic_main_track_id="track-v1",
    )

    assert candidate is not None
    assert candidate.blocker is None
    result = coordinator.execute(
        AddTrackEdit(
            kind=plan.new_track.kind,
            name=plan.new_track.name,
            track_id=plan.new_track.id,
        ),
        candidate.operation,
        name="Move first main clip to new track",
        expected=before.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.project.sequence.main_video_track_id == "track-v1"
    assert after.project.timeline.get_item("clip-v1-tail").timeline_range.start == (
        Time.zero()
    )
    assert after.project.timeline.get_track(plan.new_track.id).items[0].id == (
        "clip-v1"
    )
    assert after.project.timeline.get_item("clip-v1").timeline_range.start == (
        new_start
    )
    assert session.editing.undo(
        expected=after.editing.version
    ).status is ProjectEditStatus.COMMITTED
    assert coordinator.observe().project.timeline == before.project.timeline


@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("main", [False, True])
def test_new_track_move_is_one_reversible_transaction(
    linked: bool, main: bool
) -> None:
    project = _make_project(linked=linked)
    if main:
        project._replace_main_video_track("track-v1")
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1", ("clip-v1",), expected=before.editing.version
    )
    track = plan.new_track
    assert track.name == "V4"
    candidate = coordinator._batch_move_candidate_at(
        plan,
        target_track_id=track.id,
        new_start=Time.seconds(9),
        expected=before.editing.version,
        magnetic_main_track_id="track-v1" if main else None,
    )
    assert candidate.blocker is None
    assert coordinator.observe().editing == before.editing
    result = coordinator.execute(
        *(
            AddTrackEdit(kind=item.kind, name=item.name, track_id=item.id)
            for item in (track, plan.new_companion_track)
            if item is not None
        ),
        candidate.operation,
        name="Move to new track",
        expected=before.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.project.timeline.get_track(track.id).items[0].id == "clip-v1"
    assert after.project.timeline.get_item("clip-v1").timeline_range.start == (
        Time.seconds(9)
    )
    assert "track-v1" not in {t.id for t in after.project.timeline.tracks}
    assert after.project.sequence.main_video_track_id is None
    if linked:
        assert after.project.timeline.get_item("clip-a1").timeline_range == (
            after.project.timeline.get_item("clip-v1").timeline_range
        )
        assert after.project.timeline.get_track(
            plan.new_companion_track.id
        ).items[0].id == "clip-a1"
    assert session.editing.undo(
        expected=after.editing.version
    ).status is ProjectEditStatus.COMMITTED
    assert coordinator.observe().project.sequence == before.project.sequence
    assert coordinator.observe().project.timeline == before.project.timeline
    assert session.editing.redo(
        expected=coordinator.observe().editing.version
    ).status is ProjectEditStatus.COMMITTED
    assert coordinator.observe().project.sequence == after.project.sequence
    assert coordinator.observe().project.timeline == after.project.timeline


def test_new_track_move_locked_companion_has_no_candidate() -> None:
    project = _make_project(linked=True)
    project.edit_timeline(project.timeline.id).set_track_lock("track-a1", True)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1", ("clip-v1",), expected=before.editing.version
    )
    candidate = coordinator._batch_move_candidate_at(
        plan,
        target_track_id=plan.new_track.id,
        new_start=Time.seconds(9),
        expected=before.editing.version,
    )
    assert candidate.blocker == "track_locked"
    assert coordinator.observe().project.sequence == before.project.sequence
    assert coordinator.observe().project.timeline == before.project.timeline


def test_new_track_move_uses_fresh_companion_track_to_avoid_collision() -> None:
    project = _make_project(linked=True)
    project.edit_timeline(project.timeline.id).insert_media_clip(
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.seconds(9),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="audio-obstacle",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1", ("clip-v1",), expected=before.editing.version
    )
    candidate = coordinator._batch_move_candidate_at(
        plan,
        target_track_id=plan.new_track.id,
        new_start=Time.seconds(9),
        expected=before.editing.version,
    )
    assert candidate.blocker is None
    result = coordinator.execute(
        AddTrackEdit(
            kind=plan.new_track.kind,
            name=plan.new_track.name,
            track_id=plan.new_track.id,
        ),
        AddTrackEdit(
            kind=plan.new_companion_track.kind,
            name=plan.new_companion_track.name,
            track_id=plan.new_companion_track.id,
        ),
        candidate.operation,
        name="Move linked pair to fresh tracks",
        expected=before.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.project.timeline.get_track(plan.new_track.id).items[0].id == (
        "clip-v1"
    )
    assert after.project.timeline.get_track(
        plan.new_companion_track.id
    ).items[0].id == "clip-a1"
    assert after.project.timeline.get_item("audio-obstacle").timeline_range == (
        before.project.timeline.get_item("audio-obstacle").timeline_range
    )


def test_first_linked_main_clip_moves_to_fresh_companion_tracks() -> None:
    project = _make_project(linked=True)
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(2),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1-tail",
        audio_clip_id="clip-a1-tail",
        link_id="link-tail",
    )
    project._replace_main_video_track("track-v1")
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1", ("clip-v1",), expected=before.editing.version
    )
    candidate = coordinator._batch_move_candidate_at(
        plan,
        target_track_id=plan.new_track.id,
        new_start=Time.zero(),
        expected=before.editing.version,
        magnetic_main_track_id="track-v1",
    )

    assert candidate is not None
    assert candidate.blocker is None
    result = coordinator.execute(
        AddTrackEdit(
            kind=plan.new_track.kind,
            name=plan.new_track.name,
            track_id=plan.new_track.id,
        ),
        AddTrackEdit(
            kind=plan.new_companion_track.kind,
            name=plan.new_companion_track.name,
            track_id=plan.new_companion_track.id,
        ),
        candidate.operation,
        name="Move first linked main clip to new tracks",
        expected=before.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.project.timeline.get_item("clip-v1-tail").timeline_range.start == (
        Time.zero()
    )
    assert after.project.timeline.get_item("clip-a1-tail").timeline_range.start == (
        Time.zero()
    )
    assert after.project.timeline.get_track(plan.new_track.id).items[0].id == (
        "clip-v1"
    )
    assert after.project.timeline.get_track(
        plan.new_companion_track.id
    ).items[0].id == "clip-a1"


@pytest.mark.parametrize("explicit_id", [False, True])
def test_add_track_move_cannot_create_an_unused_track(
    explicit_id: bool,
) -> None:
    _, session = stage_session(project=_make_project(linked=False))
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1", ("clip-v1",), expected=before.editing.version
    )
    result = coordinator.execute(
        AddTrackEdit(
            kind=plan.new_track.kind,
            name=plan.new_track.name,
            track_id=plan.new_track.id if explicit_id else None,
        ),
        MoveClipsEdit((MoveClipEdit("clip-v1", Time.seconds(4)),)),
        name="Invalid unused track",
        expected=before.editing.version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert coordinator.observe().editing == before.editing
    assert coordinator.observe().project.timeline == before.project.timeline


def test_add_track_move_rejects_an_unused_companion_track() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    coordinator = TimelineEditCoordinator(project_session=session)
    before = coordinator.observe()
    plan = coordinator._batch_move_plan_at(
        "clip-v1", ("clip-v1",), expected=before.editing.version
    )
    result = coordinator.execute(
        AddTrackEdit(
            kind=plan.new_track.kind,
            name=plan.new_track.name,
            track_id=plan.new_track.id,
        ),
        AddTrackEdit(
            kind=plan.new_companion_track.kind,
            name=plan.new_companion_track.name,
            track_id=plan.new_companion_track.id,
        ),
        MoveClipsEdit(
            (
                MoveClipEdit(
                    "clip-v1", Time.seconds(4), plan.new_track.id
                ),
                MoveClipEdit("clip-a1", Time.seconds(4)),
            )
        ),
        name="Invalid unused companion track",
        expected=before.editing.version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert coordinator.observe().editing == before.editing
    assert coordinator.observe().project.timeline == before.project.timeline


@pytest.mark.parametrize("invalidation", ["cancel", "modal", "selection"])
def test_move_vertical_scroll_requires_the_exact_live_binding(
    tmp_path: Path, invalidation: str
) -> None:
    from movix.app import Workspace, WorkspaceCommandRouter
    from tests.app.test_workspace_commands import (
        _begin_timeline_drag,
        _open_compiled,
    )

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_compiled(router, (tmp_path / "scroll.movix").resolve())
    _owner, binding, target = _begin_timeline_drag(workspace, router)
    session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id
    )
    before = session.observe().editing
    assert binding.vertical_scroll_target() == target
    if invalidation == "cancel":
        binding.cancel()
    elif invalidation == "modal":
        router.update_interaction(target=target, modal_active=True)
    else:
        router.update_interaction(
            target=target, selected_clip_ids=(), primary_clip_id=None
        )
    assert binding.vertical_scroll_target() is None
    assert session.observe().editing == before
