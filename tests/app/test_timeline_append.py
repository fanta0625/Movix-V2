"""App-level command and coordinator tests for Timeline Append.

Migrated to the sole composite ``Clip -> Element`` model: the command payload
carries one frozen ``PlacementRequest`` and the coordinator commits exactly one
composite Clip.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    AppendCommandPayload,
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    SwitchCurrentTabRequest,
    TimelineEditCoordinator,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.app.placement import PlacementRequest
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ElementKind,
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
)
from movix.core._placement import PlacementComponent
from movix.core._project_codec import project_to_bytes
from movix.editing import ProjectEditingErrorCode, ProjectEditStatus
from tests.app.test_track_add_remove import stage_session
from tests.core.support import video_baseline_for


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
    path.write_bytes(project_to_bytes(project, target_context=context))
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


def _make_project(name: str = "Append App Project") -> Project:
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
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")

    project.add_asset(
        asset_id="asset-1",
        name="Media Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/app.mov",
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(30),
            frame_rate=FrameRate(30, 1),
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


def _request(
    source: TimeRange,
    *,
    clip_id: str = "clip-append",
    track_id: str = "track-v1",
    audio: bool = True,
) -> PlacementRequest:
    components = [
        PlacementComponent(
            f"{clip_id}-v",
            "asset-1",
            "video-0",
            ElementKind.VIDEO,
            source,
            stream_duration=Time.seconds(30),
        )
    ]
    if audio:
        components.append(
            PlacementComponent(
                f"{clip_id}-a",
                "asset-1",
                "audio-0",
                ElementKind.AUDIO,
                source,
                stream_duration=Time.seconds(30),
            )
        )
    return PlacementRequest(
        clip_id=clip_id,
        name=clip_id,
        track_id=track_id,
        components=tuple(components),
        primary_element_id=f"{clip_id}-v",
    )


def test_coordinator_append_stale_revision_rejected() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    stale_version = session.observe().editing.version
    coordinator.add_track(kind=TrackKind.MEDIA, name="V2")
    assert session.observe().editing.version.project_revision == 1

    result = coordinator.append(
        request=_request(TimeRange(Time.seconds(1), Time.seconds(3))),
        expected=stale_version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE


def test_coordinator_append_requires_a_placement_request() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    with pytest.raises(TypeError):
        coordinator.append()  # type: ignore[call-arg]
    with pytest.raises(Exception):
        PlacementRequest(
            clip_id="clip-1",
            name="clip-1",
            track_id="track-v1",
            components=(),
            primary_element_id="clip-1-v",
        )


def test_router_dispatch_append_success(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)

    p = _make_project("Tab One")
    _open_project(router, p, tmp_path / "tab1.movix")

    snapshot = router.snapshot()
    target = snapshot.current_target
    assert target is not None

    payload = AppendCommandPayload(
        request=_request(TimeRange(Time.seconds(2), Time.seconds(5)))
    )

    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"append-{uuid4().hex}",
            CommandId.EDIT_APPEND,
            snapshot.workspace_revision,
            target=target,
            payload=payload,
        )
    )

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED

    tab_session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id
    )
    timeline = tab_session.observe().project.timeline
    assert timeline.duration == Time.seconds(5)
    assert len(timeline.get_track("track-v1").items) == 1
    appended = timeline.get_clip("clip-append")
    assert len(appended.video_elements) == 1
    assert len(appended.audio_elements) == 1


def test_append_command_payload_validation() -> None:
    with pytest.raises(TypeError, match="request must be a PlacementRequest"):
        AppendCommandPayload(request=object())  # type: ignore[arg-type]


def test_append_multi_tab_isolation(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)

    p_a = _make_project("Tab A")
    _open_project(router, p_a, tmp_path / "tab_a.movix")
    tab_a_id = workspace.observe().tabs[0].tab_id

    p_b = _make_project("Tab B")
    _open_project(router, p_b, tmp_path / "tab_b.movix")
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

    payload = AppendCommandPayload(
        request=_request(
            TimeRange(Time.zero(), Time.seconds(4)),
            track_id="track-v1",
            audio=False,
        )
    )
    res_a = router.dispatch(
        WorkspaceCommandInvocation(
            f"append-{uuid4().hex}",
            CommandId.EDIT_APPEND,
            snapshot.workspace_revision,
            target=target_a,
            payload=payload,
        )
    )
    assert res_a.status is CommandResultStatus.EXECUTED

    session_a = workspace.get_project_session(
        tab_id=tab_a_id, session_id=workspace.observe().tabs[0].session_id
    )
    session_b = workspace.get_project_session(
        tab_id=tab_b_id, session_id=workspace.observe().tabs[1].session_id
    )
    assert len(session_a.observe().project.timeline.get_track("track-v1").items) == 1
    assert len(session_b.observe().project.timeline.get_track("track-v1").items) == 0
    assert session_a.observe().project.timeline.duration == Time.seconds(4)
    assert session_b.observe().project.timeline.duration == Time.zero()
