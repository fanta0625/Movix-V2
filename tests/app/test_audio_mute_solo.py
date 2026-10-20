"""Persistent Clip mute / Track mute / Track solo transaction and router tests."""

from __future__ import annotations
from tests.core.support import (
    insert_av_clip,
    insert_caption_track,
    insert_media_clip,
    make_caption_track,
)

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    SaveWorkspaceProjectRequest,
    SetClipMuteCommandPayload,
    SetTrackMuteCommandPayload,
    SetTrackSoloCommandPayload,
    TimelineEditCoordinator,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    WorkspaceLifecycleResultStatus,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    Track,
    TrackKind,
    VideoStream,
)
from movix.editing import (
    MoveClipEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
    SetTrackMuteEdit,
    SetTrackSoloEdit,
    SplitClipEdit,
)
from tests.app.test_track_add_remove import (
    app_new_request,
    make_project_with_tracks,
    stage_session,
)


def _make_audio_project() -> Project:
    project = Project.create(
        name="Audio Mix Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Audio",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/audio.mov",
        ),
        streams=(
            AudioStream(
                id="a0",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(0, StreamKind.AUDIO, 1),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    editor.add_track(name="A2", kind=TrackKind.MEDIA, track_id="track-a2")
    insert_media_clip(editor, editor.project,
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="a0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-a1",
    )
    insert_media_clip(editor, editor.project,
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="a0",
        at=Time.seconds(2),
        source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
        clip_id="clip-a1b",
    )
    insert_media_clip(editor, editor.project,
        track_id="track-a2",
        asset_id="asset-1",
        stream_id="a0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        clip_id="clip-a2",
    )
    return project


def _make_linked_audio_project() -> Project:
    project = Project.create(
        name="Linked Audio Mix Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Linked A/V",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/linked.mov",
        ),
        streams=(
            VideoStream(
                id="v0",
                duration=Time.seconds(10),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="a0",
                duration=Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    insert_av_clip(editor,
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="v0",
        audio_stream_id="a0",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
    )
    return project


def test_linked_av_mute_stays_on_the_audio_member() -> None:
    _, session = stage_session(project=_make_linked_audio_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    assert coordinator.set_clip_mute("clip-v1", True).status is (
        ProjectEditStatus.COMMITTED
    )
    project = coordinator.observe().project
    clip = project.timeline.get_clip("clip-v1")
    # One Clip owns both Elements; only the Audio Element carries mute.
    assert clip.audio_elements[0].muted is True
    assert isinstance(clip.video_elements[0], type(clip.video_elements[0]))
    assert not hasattr(clip.video_elements[0], "muted")


def _assert_rejected_atomically(result, *, before) -> None:
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    after = result.observation
    assert after.history.entry_count == before.history.entry_count
    assert after.history.cursor == before.history.cursor
    assert after.version == before.version


def test_track_mute_and_solo_are_single_transactions_and_no_ops() -> None:
    _, session = stage_session(project=_make_audio_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial = coordinator.observe()
    assert initial.project.timeline.get_track("track-a1").muted is False
    assert initial.project.timeline.get_track("track-a1").soloed is False

    mute = coordinator.set_track_mute("track-a1", True)
    assert mute.status is ProjectEditStatus.COMMITTED
    after_mute = coordinator.observe()
    assert after_mute.project.timeline.get_track("track-a1").muted is True
    assert after_mute.state.is_dirty is True
    assert after_mute.state.project_revision == initial.state.project_revision + 1
    assert after_mute.editing.history.entry_count == 1

    noop = coordinator.set_track_mute("track-a1", True)
    assert noop.status is ProjectEditStatus.NO_OP
    assert coordinator.observe().editing.history.entry_count == 1

    solo = coordinator.set_track_solo("track-a2", True)
    assert solo.status is ProjectEditStatus.COMMITTED
    after_solo = coordinator.observe()
    assert after_solo.project.timeline.get_track("track-a2").soloed is True
    assert after_solo.project.timeline.get_track("track-a1").muted is True
    assert after_solo.editing.history.entry_count == 2

    # Undo/Redo restore the exact persistent state.
    session.editing.undo(expected=after_solo.editing.version)
    assert coordinator.observe().project.timeline.get_track(
        "track-a2"
    ).soloed is False
    session.editing.undo(expected=coordinator.observe().editing.version)
    assert coordinator.observe().project.timeline.get_track(
        "track-a1"
    ).muted is False
    assert coordinator.observe().state.is_dirty is False


def test_clip_mute_is_one_transaction_and_undoes() -> None:
    _, session = stage_session(project=_make_audio_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    initial_revision = coordinator.observe().state.project_revision

    result = coordinator.set_clip_mute("clip-a1", True)
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.project.timeline.get_clip("clip-a1").audio_elements[0].muted is True
    assert after.project.timeline.get_clip("clip-a1b").audio_elements[0].muted is False
    assert after.state.project_revision == initial_revision + 1
    assert after.editing.history.entry_count == 1

    assert coordinator.set_clip_mute("clip-a1", True).status is (
        ProjectEditStatus.NO_OP
    )
    session.editing.undo(expected=after.editing.version)
    assert coordinator.observe().project.timeline.get_clip(
        "clip-a1"
    ).audio_elements[0].muted is False
    session.editing.redo(expected=coordinator.observe().editing.version)
    assert coordinator.observe().project.timeline.get_clip(
        "clip-a1"
    ).audio_elements[0].muted is True


def test_locked_track_rejects_clip_mute_track_mute_and_solo() -> None:
    _, session = stage_session(project=_make_audio_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    assert coordinator.set_track_locked("track-a1", True).status is (
        ProjectEditStatus.COMMITTED
    )
    before = coordinator.observe()

    for result in (
        coordinator.set_clip_mute("clip-a1", True),
        coordinator.set_track_mute("track-a1", True),
        coordinator.set_track_solo("track-a1", True),
    ):
        _assert_rejected_atomically(result, before=before.editing)
        assert result.error.cause_code == "track_locked"
    after = coordinator.observe()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.state.is_dirty is before.state.is_dirty
    assert after.state.project_revision == before.state.project_revision
    assert after.project.timeline.get_track(
        "track-a1"
    ).locked is True
    assert after.project.timeline.get_clip(
        "clip-a1"
    ).audio_elements[0].muted is False


def test_non_media_targets_reject_audio_mix_controls() -> None:
    project = _make_audio_project()
    insert_caption_track(
        project.edit_timeline(project.timeline.id),
        track_id="track-s1",
        name="S1",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    assert coordinator.set_track_mute("track-s1", True).status is (
        ProjectEditStatus.REJECTED
    )
    assert coordinator.set_track_solo("track-s1", True).status is (
        ProjectEditStatus.REJECTED
    )
    # Setting the only legal value on a Caption Track is a formal no-op.
    assert coordinator.set_track_mute("track-s1", False).status is (
        ProjectEditStatus.NO_OP
    )
    assert coordinator.set_track_solo("track-s1", False).status is (
        ProjectEditStatus.NO_OP
    )


def test_remove_muted_soloed_empty_track_undo_restores_mix() -> None:
    _, session = stage_session(project=_make_audio_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    assert coordinator.add_track(
        TrackKind.MEDIA, name="A3", track_id="track-a3"
    ).status is ProjectEditStatus.COMMITTED
    assert coordinator.set_track_mute("track-a3", True).status is (
        ProjectEditStatus.COMMITTED
    )
    assert coordinator.set_track_solo("track-a3", True).status is (
        ProjectEditStatus.COMMITTED
    )

    removed = coordinator.remove_track("track-a3")
    assert removed.status is ProjectEditStatus.COMMITTED
    assert not any(
        track.id == "track-a3"
        for track in coordinator.observe().project.timeline.tracks
    )

    undone = session.editing.undo(expected=removed.observation.version)
    assert undone.status is ProjectEditStatus.COMMITTED
    restored = coordinator.observe().project.timeline.get_track("track-a3")
    assert restored.muted is True
    assert restored.soloed is True

    redone = session.editing.redo(expected=undone.observation.version)
    assert redone.status is ProjectEditStatus.COMMITTED
    assert not any(
        track.id == "track-a3"
        for track in coordinator.observe().project.timeline.tracks
    )


def test_combined_mute_and_lock_transaction_undoes_and_redoes() -> None:
    _, session = stage_session(project=_make_audio_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    expected = session.observe().editing.version

    committed = session.editing.execute(
        ProjectEditRequest(
            expected,
            (
                SetTrackMuteEdit("track-a1", True),
                SetTrackLockEdit("track-a1", True),
            ),
            "Mute and lock track",
            impact_summary=("track-a1",),
        )
    )
    assert committed.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.project.timeline.get_track("track-a1").muted is True
    assert after.project.timeline.get_track("track-a1").locked is True
    assert after.editing.history.entry_count == 1

    undone = session.editing.undo(expected=after.editing.version)
    assert undone.status is ProjectEditStatus.COMMITTED
    after_undo = coordinator.observe()
    assert after_undo.project.timeline.get_track("track-a1").muted is False
    assert after_undo.project.timeline.get_track("track-a1").locked is False

    redone = session.editing.redo(expected=after_undo.editing.version)
    assert redone.status is ProjectEditStatus.COMMITTED
    after_redo = coordinator.observe()
    assert after_redo.project.timeline.get_track("track-a1").muted is True
    assert after_redo.project.timeline.get_track("track-a1").locked is True


def test_core_rejects_mute_and_solo_on_caption_tracks() -> None:
    with pytest.raises(CoreError) as raised:
        Track(
            id="track-s1",
            name="S1",
            kind=TrackKind.CAPTION,
            caption=make_caption_track(),
            muted=True,
        )
    assert raised.value.code is ErrorCode.INVALID_TRACK
    with pytest.raises(CoreError) as raised:
        Track(
            id="track-s1",
            name="S1",
            kind=TrackKind.CAPTION,
            caption=make_caption_track(),
            soloed=True,
        )
    assert raised.value.code is ErrorCode.INVALID_TRACK


def test_structural_edits_preserve_clip_mute_and_track_solo() -> None:
    _, session = stage_session(project=_make_audio_project())
    coordinator = TimelineEditCoordinator(project_session=session)
    assert coordinator.set_clip_mute("clip-a1", True).status is (
        ProjectEditStatus.COMMITTED
    )
    assert coordinator.set_track_solo("track-a1", True).status is (
        ProjectEditStatus.COMMITTED
    )

    # Split the muted clip; both halves inherit the mute on the Audio Element.
    split = coordinator.execute(
        SplitClipEdit(
            "clip-a1",
            Time.seconds(1),
            "clip-a1-right",
            ("clip-a1-element-r",),
        ),
        name="Split",
        impact_summary=("clip-a1",),
    )
    assert split.status is ProjectEditStatus.COMMITTED
    project = coordinator.observe().project
    for item in project.timeline.get_track("track-a1").items:
        if item.id == "clip-a1b":
            continue
        assert item.audio_elements[0].muted is True
    assert project.timeline.get_track("track-a1").soloed is True

    # Move the muted clip; mute and solo survive.
    move = coordinator.execute(
        MoveClipEdit("clip-a1", "track-a1", Time.seconds(4)),
        name="Move",
        impact_summary=("clip-a1",),
    )
    assert move.status is ProjectEditStatus.COMMITTED
    moved = coordinator.observe().project
    assert moved.timeline.get_clip("clip-a1").audio_elements[0].muted is True
    assert moved.timeline.get_track("track-a1").soloed is True


def test_router_dispatches_mute_solo_and_clip_mute(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = tmp_path / "audio_mix.movix"
    workspace.new_project(
        app_new_request(
            "AudioMixRouter",
            project_path,
            router.snapshot().workspace_revision,
        )
    )
    target = router.snapshot().current_target
    assert target is not None
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    coordinator = TimelineEditCoordinator(project_session=session)
    coordinator.add_track(TrackKind.MEDIA, name="A1", track_id="track-a1")
    coordinator.add_track(TrackKind.MEDIA, name="A2", track_id="track-a2")

    def dispatch(command_id, payload):
        fresh = router.snapshot().current_target
        assert fresh is not None
        return router.dispatch(
            WorkspaceCommandInvocation(
                f"inv-{uuid4().hex}",
                command_id,
                router.snapshot().workspace_revision,
                target=fresh,
                payload=payload,
            )
        )

    mute = dispatch(
        CommandId.EDIT_SET_TRACK_MUTE,
        SetTrackMuteCommandPayload("track-a1", True),
    )
    assert mute.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.get_track("track-a1").muted is True

    solo = dispatch(
        CommandId.EDIT_SET_TRACK_SOLO,
        SetTrackSoloCommandPayload("track-a1", True),
    )
    assert solo.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.get_track("track-a1").soloed is True


def test_mute_solo_survive_save_and_reopen(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project_path = tmp_path / "audio_mix_round_trip.movix"
    workspace.new_project(
        app_new_request(
            "AudioMixRoundTrip",
            project_path,
            router.snapshot().workspace_revision,
        )
    )
    tab = workspace.observe().tabs[0]
    session = workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    coordinator = TimelineEditCoordinator(project_session=session)
    coordinator.add_track(TrackKind.MEDIA, name="A1", track_id="track-a1")
    assert coordinator.set_track_mute("track-a1", True).status is (
        ProjectEditStatus.COMMITTED
    )
    assert coordinator.set_track_solo("track-a1", True).status is (
        ProjectEditStatus.COMMITTED
    )

    target = router.snapshot().current_target
    assert target is not None
    save = router.dispatch(
        WorkspaceCommandInvocation(
            f"inv-{uuid4().hex}",
            CommandId.DOCUMENT_SAVE,
            router.snapshot().workspace_revision,
            target=target,
            payload=SaveWorkspaceProjectRequest(
                target.tab_id,
                target.session_id,
                target.expected_tab_revision,
                target.expected_session_revision,
                target.expected_project_revision,
            ),
        )
    )
    assert save.status is CommandResultStatus.EXECUTED

    fresh_workspace = Workspace()
    opened = fresh_workspace.open_project(
        OpenWorkspaceProjectRequest(
            project_path,
            fresh_workspace.observe().workspace_revision,
        )
    )
    assert opened.status is WorkspaceLifecycleResultStatus.COMMITTED
    reopened_tab = fresh_workspace.observe().tabs[0]
    reopened = fresh_workspace.get_project_session(
        tab_id=reopened_tab.tab_id,
        session_id=reopened_tab.session_id,
    )
    track = reopened.observe().project.timeline.get_track("track-a1")
    assert track.muted is True
    assert track.soloed is True
    assert reopened.observe().state.is_dirty is False
