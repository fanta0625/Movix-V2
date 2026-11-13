"""The Router owns the post-edit selection, so no command names a gone Clip.

A committed Project edit can remove or replace the Clips the interaction still
names. The single ``WorkspaceCommandRouter`` prunes the live selection against
the accepted Project for every committed edit, so the Timeline projection, the
current Clip, the overlays and the render refresh can never keep showing or
targeting a Clip the Project no longer contains.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

from movix.app import (
    CommandId,
    CommandResultStatus,
    FocusScope,
    OpenWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.core import (
    AudioStream,
    CaptionCue,
    ClipCompositing,
    ContainerStreamBinding,
    FrameRate,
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
from movix.core._clip import AudioElement, Clip, VideoElement
from movix.core._project_codec import project_to_bytes

from tests.core.support import (
    insert_caption_track,
    make_caption_track,
    project_document_context,
)

_EDIT_RATE = FrameRate(25)
_SECOND = TimeRange(Time.zero(), Time.seconds(1))


def _project(*, caption_cue: bool = False) -> Project:
    project = Project.create(
        name="Selection",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-selection",
        sequence_id="sequence-selection",
        timeline_id="timeline-selection",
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
    editor = project.edit_timeline("timeline-selection")
    editor.add_track(track_id="track-main", name="V1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-overlay", name="V2", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-main")
    if caption_cue:
        editor.add_track(
            track_id="track-caption",
            name="S1",
            kind=TrackKind.CAPTION,
            caption=make_caption_track(
                cues=(
                    CaptionCue(
                        "cue-1",
                        "hello",
                        TimeRange(Time.zero(), Time.seconds(1)),
                    ),
                )
            ),
        )
    editor.insert_clip(
        "track-main",
        Clip(
            "clip-main",
            "Main",
            _SECOND,
            (
                VideoElement(
                    "clip-main-v", "asset-1", "stream-v", _SECOND, _SECOND
                ),
                AudioElement(
                    "clip-main-a", "asset-1", "stream-a", _SECOND, _SECOND
                ),
            ),
            primary_element_id="clip-main-v",
            compositing=ClipCompositing(),
        ),
    )
    editor.insert_clip(
        "track-overlay",
        Clip(
            "clip-overlay",
            "Overlay",
            TimeRange(Time.seconds(4), Time.seconds(1)),
            (
                VideoElement(
                    "clip-overlay-v", "asset-1", "stream-v", _SECOND, _SECOND
                ),
            ),
            primary_element_id="clip-overlay-v",
            compositing=ClipCompositing(),
        ),
    )
    return project


def _open(
    router: WorkspaceCommandRouter,
    project: Project,
    path: Path,
):
    context = project_document_context(path)
    path.write_bytes(project_to_bytes(project, target_context=context))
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
            path.resolve(), initial.origin.captured_workspace_revision
        ),
    )
    target = router.snapshot().current_target
    assert target is not None
    return target


def _select(
    router: WorkspaceCommandRouter,
    *clip_ids: str,
    magnetic: bool = True,
):
    router.update_interaction(
        target=router.snapshot().current_target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=tuple(clip_ids),
        primary_clip_id=clip_ids[0],
        magnetic_enabled=magnetic,
    )
    return router.snapshot().current_target


def _dispatch(router: WorkspaceCommandRouter, command_id: CommandId):
    target = router.snapshot().current_target
    assert target is not None
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"{command_id.value}-{uuid4().hex}",
            command_id,
            router.snapshot().workspace_revision,
            target=target,
        )
    )


def _selection(router: WorkspaceCommandRouter):
    target = router.snapshot().current_target
    assert target is not None
    projection = router._projection.tab_projection(target)
    assert projection is not None
    selection = projection.interaction.selection
    return None if selection is None else selection


def _clip_ids(project: Project) -> tuple[str, ...]:
    return tuple(
        clip.id for track in project.timeline.tracks for clip in track.items
    )


def _project_of(workspace: Workspace, target) -> Project:
    return workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id
    ).observe().project


def test_delete_clears_a_selection_that_named_the_deleted_clip(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(router, _project(), tmp_path / "selection.movix")
    _select(router, "clip-overlay")

    result = _dispatch(router, CommandId.EDIT_DELETE)
    assert result.status is CommandResultStatus.EXECUTED

    project = _project_of(workspace, target)
    assert _clip_ids(project) == ("clip-main",)
    # Other Tracks still own a Clip, so the emptied Track stays (TE-REQ-017);
    # what must never survive is the selection naming the deleted Clip.
    assert [track.id for track in project.timeline.tracks] == [
        "track-main",
        "track-overlay",
    ]
    selection = _selection(router)
    assert selection is not None
    assert selection.selected_clip_ids == ()
    assert selection.primary_clip_id is None


def test_undo_prunes_only_the_members_that_disappeared(
    tmp_path: Path,
) -> None:
    """A still-valid multi-selection survives; only the gone member is dropped."""

    from movix.app import DetachClipCommandPayload

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(router, _project(), tmp_path / "prune.movix")
    _select(router, "clip-main")
    target = router.snapshot().current_target
    assert target is not None
    detached = router.dispatch(
        WorkspaceCommandInvocation(
            f"detach-{uuid4().hex}",
            CommandId.EDIT_DETACH,
            router.snapshot().workspace_revision,
            target=target,
            payload=DetachClipCommandPayload("clip-main", ("clip-main-a",)),
        )
    )
    assert detached.status is CommandResultStatus.EXECUTED
    project = _project_of(workspace, target)
    detached_clip_id = next(
        clip.id
        for track in project.timeline.tracks
        for clip in track.items
        if clip.id != "clip-main"
    )

    # Select the detached result together with the remaining container.
    _select(router, detached_clip_id, "clip-main")

    # Undo removes the detached result, so the selection must keep only the
    # member the accepted Project still contains and promote it to primary.
    undone = _dispatch(router, CommandId.EDIT_UNDO)
    assert undone.status is CommandResultStatus.EXECUTED
    project = _project_of(workspace, target)
    assert _clip_ids(project) == ("clip-main", "clip-overlay")
    selection = _selection(router)
    assert selection is not None
    assert selection.selected_clip_ids == ("clip-main",)
    assert selection.primary_clip_id == "clip-main"


def test_delete_of_the_last_clip_clears_every_track_and_the_selection(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(router, _project(), tmp_path / "last.movix")
    _select(router, "clip-overlay")
    assert _dispatch(router, CommandId.EDIT_DELETE).status is (
        CommandResultStatus.EXECUTED
    )
    _select(router, "clip-main")

    result = _dispatch(router, CommandId.EDIT_DELETE)
    assert result.status is CommandResultStatus.EXECUTED
    project = _project_of(workspace, target)
    assert project.timeline.tracks == ()
    assert project.sequence.main_media_track_id is None
    selection = _selection(router)
    assert selection is not None
    assert selection.selected_clip_ids == ()


def test_delete_of_the_last_clip_succeeds_with_caption_cues(
    tmp_path: Path,
) -> None:
    """A Caption Track holding cues no longer fails the empty-Timeline cleanup."""

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(
        router, _project(caption_cue=True), tmp_path / "caption.movix"
    )
    _select(router, "clip-overlay")
    assert _dispatch(router, CommandId.EDIT_DELETE).status is (
        CommandResultStatus.EXECUTED
    )
    _select(router, "clip-main")

    result = _dispatch(router, CommandId.EDIT_DELETE)
    assert result.status is CommandResultStatus.EXECUTED
    assert result.owner_error is None
    project = _project_of(workspace, target)
    assert [track.id for track in project.timeline.tracks] == ["track-caption"]
    assert project.sequence.main_media_track_id is None
    assert project.timeline.get_track("track-caption").caption_cues[0].id == (
        "cue-1"
    )
    selection = _selection(router)
    assert selection is not None
    assert selection.selected_clip_ids == ()


def test_detach_keeps_the_result_clip_selected_and_undo_keeps_it_valid(
    tmp_path: Path,
) -> None:
    from movix.app import DetachClipCommandPayload

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    target = _open(router, _project(), tmp_path / "detach.movix")
    _select(router, "clip-main")

    target = router.snapshot().current_target
    assert target is not None
    detached = router.dispatch(
        WorkspaceCommandInvocation(
            f"detach-{uuid4().hex}",
            CommandId.EDIT_DETACH,
            router.snapshot().workspace_revision,
            target=target,
            payload=DetachClipCommandPayload("clip-main", ("clip-main-a",)),
        )
    )
    assert detached.status is CommandResultStatus.EXECUTED
    selection = _selection(router)
    assert selection is not None
    assert selection.selected_clip_ids == ("clip-main",)

    undone = _dispatch(router, CommandId.EDIT_UNDO)
    assert undone.status is CommandResultStatus.EXECUTED
    project = _project_of(workspace, target)
    assert tuple(
        element.id
        for element in project.timeline.get_clip("clip-main").elements
    ) == ("clip-main-v", "clip-main-a")
    selection = _selection(router)
    assert selection is not None
    assert selection.selected_clip_ids == ("clip-main",)
    assert selection.primary_clip_id == "clip-main"
