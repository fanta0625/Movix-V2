"""App-level command and coordinator tests for Timeline Overwrite."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    OverwriteCommandPayload,
    SwitchCurrentTabRequest,
    TimelineEditCoordinator,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    target_project_to_v04_bytes,
)
from movix.editing import ProjectEditStatus


def _open_project(router: WorkspaceCommandRouter, project: Project, path: Path) -> None:
    flavor = (
        MediaPathFlavor.WINDOWS
        if "\\" in str(path) or ":" in str(path)
        else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(target_project_to_v04_bytes(project, target_context=context))
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-{path.stem}",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    assert initial.status is CommandResultStatus.DIALOG_REQUIRED
    router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            path.resolve(),
            initial.origin.captured_workspace_revision,
        ),
    )


def _make_project(name: str = "Overwrite App Project") -> Project:
    project = Project.create(
        name=name,
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")

    project.add_asset(
        asset_id="asset-1",
        name="Media Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/app.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(30),
                frame_rate=FrameRate(30, 1),
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(30),
                presentation_offset=Time.seconds(0),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    return project


def test_router_dispatch_overwrite_success(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, _make_project("Tab One"), tmp_path / "tab1.movix")

    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None

    payload = OverwriteCommandPayload(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(5)),
        record_time=Time.seconds(4),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"overwrite-{uuid4().hex}",
            CommandId.EDIT_OVERWRITE,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED

    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    timeline = session.observe().project.timeline
    assert timeline.get_track("track-v1").items[0].timeline_range == (
        TimeRange(Time.seconds(4), Time.seconds(5))
    )
    assert timeline.get_track("track-a1").items[0].timeline_range == (
        TimeRange(Time.seconds(4), Time.seconds(5))
    )
    assert len(timeline.av_clip_links) == 1
    assert timeline.duration == Time.seconds(9)


def test_overwrite_command_payload_validation() -> None:
    with pytest.raises(ValueError, match="at least one"):
        OverwriteCommandPayload(
            asset_id="asset-1",
            source_range=TimeRange(Time.zero(), Time.seconds(5)),
            record_time=Time.zero(),
        )

    with pytest.raises(ValueError, match="video_track_id and video_stream_id"):
        OverwriteCommandPayload(
            asset_id="asset-1",
            source_range=TimeRange(Time.zero(), Time.seconds(5)),
            record_time=Time.zero(),
            video_track_id="track-v1",
            video_stream_id=None,
        )

    with pytest.raises(TypeError, match="record_time must be a Time"):
        OverwriteCommandPayload(
            asset_id="asset-1",
            source_range=TimeRange(Time.zero(), Time.seconds(5)),
            record_time="0",  # type: ignore[arg-type]
            video_track_id="track-v1",
            video_stream_id="video-0",
        )


def test_overwrite_multi_tab_isolation(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)

    _open_project(router, _make_project("Tab A"), tmp_path / "tab_a.movix")
    tab_a_id = workspace.observe().tabs[0].tab_id
    _open_project(router, _make_project("Tab B"), tmp_path / "tab_b.movix")
    tab_b_id = workspace.observe().tabs[1].tab_id

    snapshot = router.snapshot()
    workspace.switch_current_tab(
        SwitchCurrentTabRequest(
            tab_id=tab_a_id,
            expected_workspace_revision=snapshot.workspace_revision,
        )
    )
    snapshot = router.snapshot()
    target_a = snapshot.current_target
    assert target_a is not None and target_a.tab_id == tab_a_id

    payload = OverwriteCommandPayload(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"overwrite-{uuid4().hex}",
            CommandId.EDIT_OVERWRITE,
            snapshot.workspace_revision,
            target=target_a,
            payload=payload,
        )
    )
    assert result.status is CommandResultStatus.EXECUTED

    tabs = workspace.observe().tabs
    session_a = workspace.get_project_session(
        tab_id=tab_a_id, session_id=tabs[0].session_id
    )
    session_b = workspace.get_project_session(
        tab_id=tab_b_id, session_id=tabs[1].session_id
    )
    assert len(session_a.observe().project.timeline.get_track("track-v1").items) == 1
    assert len(session_b.observe().project.timeline.get_track("track-v1").items) == 0


def test_overwrite_coordinator_requires_record_time() -> None:
    project = _make_project()
    from tests.app.test_track_add_remove import stage_session

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    with pytest.raises(TypeError):
        coordinator.overwrite(  # type: ignore[call-arg]
            asset_id="asset-1",
            source_range=TimeRange(Time.zero(), Time.seconds(4)),
            video_track_id="track-v1",
            video_stream_id="video-0",
        )
