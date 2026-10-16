"""App-level Router tests for the atomic composite Detach command.

These replace the retired linked-A/V Unlink App tests: the target model has no
``AVClipLink``/companion Track, so the product separation entry is
``CommandId.EDIT_DETACH`` with an exact ``element_ids`` payload (``None`` = all).
The tests lock down ``TE-REQ-139``-``TE-REQ-155`` through the unique
``WorkspaceCommandRouter``: identity inheritance, Track placement, one history
entry, Undo/Redo, Save/Reopen and zero-side-effect rejections.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    CommandId,
    CommandReasonCode,
    CommandResultStatus,
    DetachClipCommandPayload,
    FocusScope,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    WorkspaceLifecycleResultStatus,
)
from movix.core import (
    AudioStream,
    ClipCompositing,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    SubtitleElement,
    VideoElement,
)
from movix.core import Project
from movix.core._project_codec import project_to_bytes

from movix.editing import ProjectEditRequest, ProjectEditStatus
from movix.editing.project_edits import ReplaceProgramSettingsEdit

_EDIT_RATE = FrameRate(25)
_ONE_SECOND = TimeRange(Time.zero(), Time.seconds(1))


def _project(
    *,
    elements: tuple[str, ...] = ("video", "audio"),
    primary: str | None = None,
    locked: bool = False,
    subtitle_track: bool = False,
) -> Project:
    project = Project.create(
        name="Detach",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-detach",
        sequence_id="sequence-detach",
        timeline_id="timeline-detach",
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
                "stream-a",
                Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a"),
    )
    editor = project.edit_timeline("timeline-detach")
    track_kind = (
        TrackKind.SUBTITLE
        if all(kind == "subtitle" for kind in elements)
        else TrackKind.MEDIA
    )
    editor.add_track(
        track_id="track-1",
        name="M1",
        kind=track_kind,
        sync_locked=False,
    )
    if track_kind is TrackKind.MEDIA:
        editor.set_main_media_track("track-1")
    if subtitle_track:
        editor.add_track(
            track_id="track-s1",
            name="S1",
            kind=TrackKind.SUBTITLE,
            sync_locked=False,
        )
    clip_elements = tuple(
        _element(kind, index) for index, kind in enumerate(elements)
    )
    resolved_primary = primary or elements[0]
    primary_id = clip_elements[elements.index(resolved_primary)].id
    editor.insert_clip(
        "track-1",
        Clip(
            id="clip-1",
            name="Shot",
            timeline_range=_ONE_SECOND,
            elements=clip_elements,
            primary_element_id=primary_id,
            compositing=(
                ClipCompositing() if "video" in elements else None
            ),
        ),
    )
    if locked:
        editor.set_track_locked("track-1", True)
    return project


def _element(kind: str, index: int):
    if kind == "video":
        return VideoElement(
            "el-video", "asset-1", "stream-v", _ONE_SECOND, _ONE_SECOND
        )
    if kind == "audio":
        return AudioElement(
            f"el-audio-{index}",
            "asset-1",
            "stream-a",
            _ONE_SECOND,
            _ONE_SECOND,
        )
    return SubtitleElement(f"el-subtitle-{index}", f"Cue {index}", _ONE_SECOND)


def _open(
    router: WorkspaceCommandRouter,
    project: Project,
    path: Path,
):
    import os

    context = ProjectDocumentContext(
        (
            MediaPathFlavor.WINDOWS
            if os.name == "nt"
            else MediaPathFlavor.POSIX
        ),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(
        project_to_bytes(project, target_context=context)
    )
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f"open-{uuid4().hex}",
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
    target = router.snapshot().current_target
    assert target is not None
    return target


def _select(router: WorkspaceCommandRouter, clip_id: str = "clip-1"):
    target = router.snapshot().current_target
    assert target is not None
    router.update_interaction(
        target=target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=(clip_id,),
        primary_clip_id=clip_id,
    )
    return router.snapshot().current_target


def _detach(
    router: WorkspaceCommandRouter,
    *,
    clip_id: str = "clip-1",
    element_ids: tuple[str, ...] | None = None,
):
    target = _select(router, clip_id)
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"detach-{uuid4().hex}",
            CommandId.EDIT_DETACH,
            router.snapshot().workspace_revision,
            target=target,
            payload=DetachClipCommandPayload(clip_id, element_ids),
        )
    )


def _session(workspace: Workspace, target):
    return workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _layout(project: Project):
    """Track id -> tuple of (clip id, primary element id, element ids)."""

    return tuple(
        (
            track.id,
            track.kind.value,
            tuple(
                (
                    clip.id,
                    clip.primary_element_id,
                    tuple(element.id for element in clip.elements),
                )
                for clip in track.items
            ),
        )
        for track in project.timeline.tracks
    )


def _history_cursor(workspace: Workspace, target) -> int:
    return _session(workspace, target).observe().editing.history.cursor


def test_router_detach_all_splits_every_element_once(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router, _project(elements=("video", "audio")), tmp_path / "all.movix"
    )

    result = _detach(router)
    assert result.status is CommandResultStatus.EXECUTED
    assert _history_cursor(workspace, target) == 1

    project = _session(workspace, target).observe().project
    layout = _layout(project)
    # Source Track keeps the original ID on the primary's result; the detached
    # Audio result gets a new Clip and a new Media Track directly below.
    assert layout[0][0] == "track-1"
    assert layout[0][2] == (("clip-1", "el-video", ("el-video",)),)
    assert layout[1][0] != "track-1"
    new_clip_id, new_primary, new_elements = layout[1][2][0]
    assert new_primary == new_elements[0] == "el-audio-1"
    assert project.timeline.get_clip("clip-1").timeline_range == _ONE_SECOND
    assert project.timeline.get_clip(new_clip_id).timeline_range == _ONE_SECOND
    assert project.sequence.main_media_track_id == "track-1"


def test_router_partial_detach_keeps_the_remaining_container(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router,
        _project(elements=("video", "audio")),
        tmp_path / "partial.movix",
    )

    result = _detach(router, element_ids=("el-audio-1",))
    assert result.status is CommandResultStatus.EXECUTED
    project = _session(workspace, target).observe().project
    remaining = project.timeline.get_clip("clip-1")
    assert remaining.id == "clip-1"
    assert tuple(element.id for element in remaining.elements) == ("el-video",)
    assert remaining.primary_element_id == "el-video"
    layout = _layout(project)
    assert layout[1][0] != "track-1"
    assert layout[1][2][0][0] != "clip-1"
    assert layout[1][2][0][2] == ("el-audio-1",)


@pytest.mark.parametrize("primary", ("video", "audio", "subtitle"))
def test_router_detach_all_inherits_the_primary_identity(
    tmp_path: Path,
    primary: str,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router,
        _project(
            elements=("video", "audio", "subtitle"),
            primary=primary,
        ),
        tmp_path / f"primary-{primary}.movix",
    )

    result = _detach(router)
    assert result.status is CommandResultStatus.EXECUTED
    project = _session(workspace, target).observe().project
    # Every element is now its own single-element Clip with a stable ID.
    all_clips = {
        clip.id: clip
        for track in project.timeline.tracks
        for clip in track.items
    }
    assert len(all_clips) == 3
    original = all_clips["clip-1"]
    primary_element = {
        "video": "el-video",
        "audio": "el-audio-1",
        "subtitle": "el-subtitle-2",
    }[primary]
    assert tuple(element.id for element in original.elements) == (
        primary_element,
    )
    assert original.primary_element_id == primary_element
    for clip in all_clips.values():
        assert clip.timeline_range == _ONE_SECOND


def test_router_detach_leaves_a_subtitle_only_container_on_a_subtitle_track(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router,
        _project(elements=("video", "subtitle")),
        tmp_path / "subtitle.movix",
    )

    result = _detach(router, element_ids=("el-video",))
    assert result.status is CommandResultStatus.EXECUTED
    project = _session(workspace, target).observe().project
    # Removing the video leaves a Subtitle-only container, which is not
    # compatible with the Media source Track, so it migrates to a new Subtitle
    # Track keeping the original Clip ID; the detached Video result gets its
    # own Media Track directly below.
    remaining = project.timeline.get_clip("clip-1")
    assert all(
        isinstance(element, SubtitleElement)
        for element in remaining.elements
    )
    remaining_track = project.timeline.find_track_for_clip("clip-1")
    assert remaining_track.kind is TrackKind.SUBTITLE
    media_clips = [
        clip
        for track in project.timeline.tracks
        if track.kind is TrackKind.MEDIA
        for clip in track.items
    ]
    assert len(media_clips) == 1
    assert isinstance(media_clips[0].elements[0], VideoElement)
    assert project.sequence.main_media_track_id == "track-1"


def test_router_detach_all_subtitle_only_uses_subtitle_tracks(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router,
        _project(elements=("subtitle", "subtitle")),
        tmp_path / "subtitle-only.movix",
    )

    result = _detach(router)
    assert result.status is CommandResultStatus.EXECUTED
    project = _session(workspace, target).observe().project
    # A pure-Subtitle Deck stays on Subtitle Tracks; no Subtitle result is ever
    # routed to a distant Media lane.
    assert all(
        track.kind is TrackKind.SUBTITLE
        for track in project.timeline.tracks
        if track.items
    )
    all_clips = [
        clip for track in project.timeline.tracks for clip in track.items
    ]
    assert len(all_clips) == 2
    assert "clip-1" in {clip.id for clip in all_clips}
    assert all(
        isinstance(clip.elements[0], SubtitleElement) for clip in all_clips
    )


def test_router_detach_rejects_unknown_empty_and_duplicate_elements(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router,
        _project(elements=("video", "audio")),
        tmp_path / "bad-elements.movix",
    )
    before = _layout(_session(workspace, target).observe().project)

    unknown = _detach(router, element_ids=("missing-element",))
    assert unknown.status is CommandResultStatus.REJECTED
    assert unknown.command_rejection is not None
    assert dict(unknown.command_rejection.details) == {
        "reason": "detach_elements_unknown"
    }

    assert _layout(_session(workspace, target).observe().project) == before
    assert _history_cursor(workspace, target) == 0

    with pytest.raises(ValueError):
        DetachClipCommandPayload("clip-1", ())
    with pytest.raises(ValueError):
        DetachClipCommandPayload("clip-1", ("el-video", "el-video"))


def test_router_detach_rejects_a_locked_track_with_zero_side_effects(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router,
        _project(elements=("video", "audio"), locked=True),
        tmp_path / "locked.movix",
    )
    before = _layout(_session(workspace, target).observe().project)

    result = _detach(router)
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    assert dict(result.command_rejection.details) == {
        "reason_code": "not_detachable"
    }
    assert _layout(_session(workspace, target).observe().project) == before
    assert _history_cursor(workspace, target) == 0
    assert router.snapshot().state_for(
        CommandId.EDIT_DETACH
    ).enabled is False


def test_router_detach_rejects_a_stale_revision(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router, _project(elements=("video", "audio")), tmp_path / "stale.movix"
    )
    before = _layout(_session(workspace, target).observe().project)
    _select(router)
    stale_target = router.snapshot().current_target

    session = _session(workspace, target)
    observation = session.observe()
    competing = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                ReplaceProgramSettingsEdit(
                    ProgramSettings(
                        FrameRate(25),
                        ProgramCanvas(1_280, 720, Fraction(1, 1)),
                    )
                ),
            ),
            name="Competing edit",
        )
    )
    assert competing.status is ProjectEditStatus.COMMITTED

    result = router.dispatch(
        WorkspaceCommandInvocation(
            f"detach-stale-{uuid4().hex}",
            CommandId.EDIT_DETACH,
            router.snapshot().workspace_revision,
            target=stale_target,
            payload=DetachClipCommandPayload("clip-1", None),
        )
    )
    assert result.status is not CommandResultStatus.EXECUTED
    assert _layout(_session(workspace, target).observe().project) == before
    assert _history_cursor(workspace, target) == 1


def test_router_detach_undo_redo_and_save_reopen(tmp_path: Path) -> None:
    project_path = tmp_path / "round-trip.movix"
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router,
        _project(elements=("video", "audio")),
        project_path,
    )

    result = _detach(router, element_ids=("el-audio-1",))
    assert result.status is CommandResultStatus.EXECUTED
    detached = _layout(_session(workspace, target).observe().project)

    undo = router.dispatch(
        WorkspaceCommandInvocation(
            f"undo-{uuid4().hex}",
            CommandId.EDIT_UNDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert undo.status is CommandResultStatus.EXECUTED
    restored = _session(workspace, target).observe().project
    assert len(restored.timeline.tracks) == 1
    assert tuple(
        element.id for element in restored.timeline.get_clip("clip-1").elements
    ) == ("el-video", "el-audio-1")
    assert restored.timeline.get_clip("clip-1").timeline_range == _ONE_SECOND

    redo = router.dispatch(
        WorkspaceCommandInvocation(
            f"redo-{uuid4().hex}",
            CommandId.EDIT_REDO,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
        )
    )
    assert redo.status is CommandResultStatus.EXECUTED
    assert _layout(_session(workspace, target).observe().project) == detached

    save = router.dispatch(
        WorkspaceCommandInvocation(
            f"save-{uuid4().hex}",
            CommandId.DOCUMENT_SAVE,
            router.snapshot().workspace_revision,
            target=router.snapshot().current_target,
            payload=SaveWorkspaceProjectRequest(
                target.tab_id,
                target.session_id,
                router.snapshot().current_target.expected_tab_revision,
                router.snapshot().current_target.expected_session_revision,
                router.snapshot().current_target.expected_project_revision,
            ),
        )
    )
    assert save.status is CommandResultStatus.EXECUTED
    assert _session(workspace, target).observe().state.is_dirty is False

    fresh = Workspace()
    opened = fresh.open_project(
        OpenWorkspaceProjectRequest(
            project_path,
            fresh.observe().workspace_revision,
        )
    )
    assert opened.status is WorkspaceLifecycleResultStatus.COMMITTED
    reopened_tab = fresh.observe().tabs[0]
    reopened = fresh.get_project_session(
        tab_id=reopened_tab.tab_id,
        session_id=reopened_tab.session_id,
    ).observe().project
    assert _layout(reopened) == detached


def test_detach_is_not_available_for_a_single_element_clip(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open(
        router,
        _project(elements=("video",)),
        tmp_path / "single.movix",
    )
    _select(router)
    command = router.snapshot().state_for(CommandId.EDIT_DETACH)
    assert command.enabled is False
    assert command.reason_code is CommandReasonCode.NOT_DETACHABLE
