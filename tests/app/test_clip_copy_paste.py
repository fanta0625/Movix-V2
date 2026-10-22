'''App / Router tests for the Clip Copy / Paste / Duplicate product loop.

Locks down OPEN-055 through the unique WorkspaceCommandRouter: the copy
cache is per-tab session state with no Project/history/dirty/revision
change, Paste maps the captured group onto its source Tracks at the
playhead with fresh identity in one atomic transaction, Duplicate lands the
group right after the anchor, and every rejection (collision, locked target,
cross-tab source, empty cache) leaves Project, history and revision intact.
'''

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

from movix.app import (
    ClipCopyCapture,
    CommandId,
    CommandReasonCode,
    CommandResultStatus,
    FocusScope,
    OpenWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    capture_clip_copy,
    paste_edit_for_plan,
    plan_clip_duplicate,
    plan_clip_paste,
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
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    Timeline,
    TrackKind,
    Transition,
    TransitionAlignment,
    TransitionKind,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, VideoElement
from movix.core._project_codec import project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    build_paste_candidate,
)
from movix.editing._edits import SetTrackLockEdit
from tests.core.support import insert_media_clip


def _open_project(
    router: WorkspaceCommandRouter, project: Project, path: Path
) -> None:
    context = ProjectDocumentContext(
        MediaPathFlavor.WINDOWS,
        str(path.resolve()).replace('\\', '/'),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            f'open-{path.stem}-{uuid4().hex}',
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


def make_project(
    name: str,
    *,
    pair: bool = True,
    second_at: Time = Time.seconds(2),
) -> Project:
    project = Project.create(
        name=name,
        sequence_name='Main',
        timeline_name='Timeline',
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id='asset-1',
        name='Copy media',
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            '/media/copy.mov',
        ),
        streams=(
            VideoStream(
                id='video-0',
                duration=Time.seconds(30),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id='audio-0',
                duration=Time.seconds(30),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=('video-0', 'audio-0'),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name='V1', kind=TrackKind.MEDIA, track_id='track-v1')
    if pair:
        source_range = TimeRange(Time.seconds(1), Time.seconds(2))
        local_range = TimeRange(Time.zero(), Time.seconds(2))
        video = VideoElement(
            'clip-v1-element-v',
            'asset-1',
            'video-0',
            source_range,
            local_range,
        )
        audio = AudioElement(
            'clip-v1-element-a',
            'asset-1',
            'audio-0',
            source_range,
            local_range,
        )
        editor.insert_clip(
            'track-v1',
            Clip(
                'clip-v1',
                'clip-v1',
                TimeRange(Time.seconds(0), Time.seconds(2)),
                (video, audio),
                primary_element_id=video.id,
                compositing=ClipCompositing(),
            ),
        )
        insert_media_clip(
            editor,
            project,
            track_id='track-v1',
            clip_id='clip-v2',
            asset_id='asset-1',
            stream_id='video-0',
            at=second_at,
            source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        )
    return project


def _session(workspace: Workspace, target):
    return workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _select(
    router: WorkspaceCommandRouter,
    *,
    selected: tuple[str, ...],
    primary: str | None,
    playhead: Time,
    target_tracks: tuple[str, ...] = ('track-v1',),
) -> None:
    target = router.snapshot().current_target
    router.update_interaction(
        target=target,
        focus_scope=FocusScope.TIMELINE,
        selected_clip_ids=selected,
        primary_clip_id=primary,
        playhead=playhead,
        target_media_track_ids=target_tracks,
    )


def _dispatch(
    router: WorkspaceCommandRouter,
    command_id: CommandId,
    *,
    payload: object = None,
):
    snapshot = router.snapshot()
    return router.dispatch(
        WorkspaceCommandInvocation(
            f'{command_id.value}-{uuid4().hex}',
            command_id,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=payload,
        )
    )


def test_copy_is_pure_session_state_and_enables_paste(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, make_project('Copy'), tmp_path / 'copy.movix')
    target = router.snapshot().current_target
    session = _session(workspace, target)
    before = session.observe()
    target = router.snapshot().current_target
    router.update_interaction(target=target, focus_scope=FocusScope.TIMELINE)
    assert not router.snapshot().state_for(CommandId.EDIT_PASTE).enabled
    assert (
        router.snapshot().state_for(CommandId.EDIT_PASTE).reason_code
        is CommandReasonCode.CLIPBOARD_EMPTY
    )

    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.seconds(4),
    )
    result = _dispatch(router, CommandId.EDIT_COPY)

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is None
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history == before.editing.history
    assert not workspace.observe().tabs[0].is_dirty
    assert (
        router.snapshot().state_for(CommandId.EDIT_UNDO).enabled is False
    )
    capture = router.clip_copy(tab_id=target.tab_id)
    assert capture is not None
    assert capture.clip_count == 1
    assert capture.anchor_clip_id == 'clip-v1'
    state = router.snapshot().state_for(CommandId.EDIT_PASTE)
    assert state.enabled


def test_paste_lands_the_snapshot_at_the_playhead_with_new_identity(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, make_project('Paste'), tmp_path / 'paste.movix')
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.seconds(4),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )

    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.seconds(10),
    )
    result = _dispatch(router, CommandId.EDIT_PASTE)

    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result is not None
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    copies = [
        clip
        for clip in timeline.get_track('track-v1').items
        if clip.id not in {'clip-v1', 'clip-v2'}
    ]
    assert len(copies) == 1
    copy = copies[0]
    assert copy.timeline_range == TimeRange(Time.seconds(10), Time.seconds(2))
    assert [element.id for element in copy.elements] != [
        element.id for element in timeline.get_clip('clip-v1').elements
    ]
    assert copy.elements[0].source_range == TimeRange(
        Time.seconds(1), Time.seconds(2)
    )
    # The new copy is selected and the playhead is untouched.
    projection = router._projection.tab_projection(router.snapshot().current_target)
    assert projection.interaction.selection.selected_clip_ids == (copy.id,)
    assert projection.interaction.selection.primary_clip_id == copy.id
    assert projection.playhead == Time.seconds(10)


def test_repeated_paste_produces_independent_identity_and_history(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, make_project('Repeat'), tmp_path / 'repeat.movix')
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.seconds(10),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )

    first = _dispatch(router, CommandId.EDIT_PASTE)
    assert first.status is CommandResultStatus.EXECUTED
    # A second paste at the same playhead would overlap the first copy.
    collided = _dispatch(router, CommandId.EDIT_PASTE)
    assert collided.status is CommandResultStatus.OWNER_ERROR
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.seconds(20),
    )
    second = _dispatch(router, CommandId.EDIT_PASTE)
    assert second.status is CommandResultStatus.EXECUTED

    timeline = session.observe().project.timeline
    copies = [
        clip
        for clip in timeline.get_track('track-v1').items
        if clip.id not in {'clip-v1', 'clip-v2'}
    ]
    assert len(copies) == 2
    assert copies[0].id != copies[1].id
    assert copies[0].elements[0].id != copies[1].elements[0].id
    assert copies[0].timeline_range.start == Time.seconds(10)
    assert copies[1].timeline_range.start == Time.seconds(20)
    history = session.observe().editing.history
    assert history.entry_count == 2


def test_duplicate_places_the_group_right_after_the_anchor(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project = make_project('Duplicate', second_at=Time.seconds(10))
    _open_project(router, project, tmp_path / 'dup.movix')
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.zero(),
    )
    result = _dispatch(router, CommandId.EDIT_DUPLICATE)
    assert result.status is CommandResultStatus.EXECUTED
    timeline = session.observe().project.timeline
    copies = [
        clip
        for clip in timeline.get_track('track-v1').items
        if clip.id not in {'clip-v1', 'clip-v2'}
    ]
    assert len(copies) == 1
    assert copies[0].timeline_range == TimeRange(Time.seconds(2), Time.seconds(2))
    # Duplicate does not move the shared playhead or the source Clip.
    assert timeline.get_clip('clip-v1').timeline_range == TimeRange(
        Time.zero(), Time.seconds(2)
    )
    projection = router._projection.tab_projection(
        router.snapshot().current_target
    )
    assert projection.interaction.selection.primary_clip_id == copies[0].id


def test_duplicate_onto_an_occupied_range_is_refused_with_zero_side_effects(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, make_project('Duplicate Busy'), tmp_path / 'busy.movix')
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.zero(),
    )
    before = session.observe()
    result = _dispatch(router, CommandId.EDIT_DUPLICATE)
    assert result.status is CommandResultStatus.OWNER_ERROR
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history == before.editing.history
    assert after.project.timeline.tracks == before.project.timeline.tracks

def test_paste_collision_and_locked_target_leave_no_side_effect(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    _open_project(router, make_project('Reject'), tmp_path / 'reject.movix')
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.zero(),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    tainted = Time.seconds(1)
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=tainted,
    )
    before = session.observe()
    rejected = _dispatch(router, CommandId.EDIT_PASTE)
    assert rejected.status is CommandResultStatus.OWNER_ERROR
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history == before.editing.history
    assert after.project.timeline.tracks == before.project.timeline.tracks

    locked = session.editing.execute(
        ProjectEditRequest(
            session.observe().editing.version,
            (SetTrackLockEdit('track-v1', True),),
            'Lock track',
        )
    )
    assert locked.status is ProjectEditStatus.COMMITTED
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.seconds(10),
    )
    before = session.observe()
    rejected = _dispatch(router, CommandId.EDIT_PASTE)
    assert rejected.status is CommandResultStatus.REJECTED
    assert rejected.command_rejection is not None
    assert ('reason_code', 'paste_target_locked') in (
        rejected.command_rejection.details
    )
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.project.timeline.tracks == before.project.timeline.tracks


def test_paste_with_a_transition_requires_the_fresh_admission(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    project = make_project('Transition', pair=True)
    timeline = project.timeline
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(
                Transition(
                    'transition-1',
                    TransitionKind.CROSS_DISSOLVE,
                    'track-v1',
                    'clip-v1',
                    10,
                    TransitionAlignment.CENTER,
                    'clip-v2',
                ),
            ),
        )
    )
    _open_project(router, project, tmp_path / 'transition.movix')
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1', 'clip-v2'),
        primary='clip-v1',
        playhead=Time.zero(),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    _select(
        router,
        selected=('clip-v1', 'clip-v2'),
        primary='clip-v1',
        playhead=Time.seconds(10),
    )
    # A plan that copies a transition never commits on the direct path: the
    # fresh-media and handle admission evidence is mandatory.
    before = session.observe()
    result = _dispatch(router, CommandId.EDIT_PASTE)
    assert result.status is CommandResultStatus.REJECTED
    assert result.command_rejection is not None
    assert ('reason', 'transition_admission_required') in (
        result.command_rejection.details
    )
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history == before.editing.history
    assert after.project.timeline == before.project.timeline


def test_copy_cache_is_isolated_per_tab(tmp_path: Path) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    first = make_project('First')
    second = make_project('Second')
    _open_project(router, first, tmp_path / 'first.movix')
    first_target = router.snapshot().current_target
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.zero(),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    _open_project(router, second, tmp_path / 'second.movix')
    second_target = router.snapshot().current_target
    assert second_target.tab_id != first_target.tab_id
    _select(
        router,
        selected=('clip-v1',),
        primary='clip-v1',
        playhead=Time.seconds(10),
    )
    assert not router.snapshot().state_for(CommandId.EDIT_PASTE).enabled
    rejected = _dispatch(router, CommandId.EDIT_PASTE)
    assert rejected.status is CommandResultStatus.REJECTED
    assert rejected.command_rejection is not None
    assert (
        ('reason_code', 'clipboard_empty')
        in rejected.command_rejection.details
    )
    second_session = _session(workspace, second_target)
    assert second_session.observe().editing.history.entry_count == 0


def test_capture_rejects_a_cross_session_or_cross_project_source() -> None:
    project = make_project('Sources')
    capture = capture_clip_copy(
        project=project,
        session_id='session-a',
        selected_clip_ids=('clip-v1',),
        primary_clip_id='clip-v1',
    )
    assert isinstance(capture, ClipCopyCapture)
    assert capture.anchor_clip_id == 'clip-v1'
    assert capture.transitions == ()

    assert (
        plan_clip_paste(
            project=project,
            capture=capture,
            session_id='session-b',
            at=Time.seconds(10),
            target_track_id='track-v1',
        )
        == 'clipboard_source_mismatch'
    )
    assert (
        plan_clip_duplicate(
            project=project,
            capture=capture,
            session_id='session-b',
        )
        == 'clipboard_source_mismatch'
    )

    plan = plan_clip_duplicate(
        project=project,
        capture=capture,
        session_id='session-a',
    )
    assert not isinstance(plan, str)
    placed_track, placed = plan.placements[0]
    assert placed_track == 'track-v1'
    assert placed.timeline_range == TimeRange(Time.seconds(2), Time.seconds(2))
    assert placed.id != 'clip-v1'


def test_capture_ignores_a_transition_that_binds_a_clip_outside_the_selection() -> None:
    project = make_project('Boundary', pair=True)
    timeline = project.timeline
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(
                Transition(
                    'transition-1',
                    TransitionKind.CROSS_DISSOLVE,
                    'track-v1',
                    'clip-v1',
                    10,
                    TransitionAlignment.CENTER,
                    'clip-v2',
                ),
            ),
        )
    )
    capture = capture_clip_copy(
        project=project,
        session_id='session-a',
        selected_clip_ids=('clip-v1',),
        primary_clip_id='clip-v1',
    )
    assert isinstance(capture, ClipCopyCapture)
    assert capture.transitions == ()

    plan = plan_clip_paste(
        project=project,
        capture=capture,
        session_id='session-a',
        at=Time.seconds(10),
        target_track_id='track-v1',
    )
    assert not isinstance(plan, str)
    assert plan.transitions == ()


def _three_track_project(name: str) -> Project:
    project = make_project(name, pair=False)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name='V2', kind=TrackKind.MEDIA, track_id='track-v2')
    editor.add_track(name='V3', kind=TrackKind.MEDIA, track_id='track-v3')
    insert_media_clip(
        editor, project, track_id='track-v2', clip_id='clip-v2a',
        asset_id='asset-1', stream_id='video-0',
        at=Time.seconds(0), source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
    )
    insert_media_clip(
        editor, project, track_id='track-v1', clip_id='clip-v1a',
        asset_id='asset-1', stream_id='video-0',
        at=Time.seconds(0), source_range=TimeRange(Time.seconds(3), Time.seconds(2)),
    )
    insert_media_clip(
        editor, project, track_id='track-v3', clip_id='clip-v3a',
        asset_id='asset-1', stream_id='video-0',
        at=Time.seconds(4), source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
    )
    return project


def test_paste_lands_the_anchor_on_the_explicit_target_track(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / 'target.movix'
    _open_project(router, _three_track_project('Target'), path)
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1a',),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=('track-v2',),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    result = _dispatch(router, CommandId.EDIT_PASTE)
    assert result.status is CommandResultStatus.EXECUTED, result
    timeline = session.observe().project.timeline
    copies = [
        clip
        for clip in timeline.get_track('track-v2').items
        if clip.id not in {'clip-v2a'}
    ]
    assert len(copies) == 1
    assert timeline.find_track_for_clip(copies[0].id).id == 'track-v2'
    assert copies[0].timeline_range.start == Time.seconds(10)
    # The source Track is untouched: the target decides the landing Track.
    assert len(timeline.get_track('track-v1').items) == 1


def test_multi_track_selection_keeps_the_media_track_relationship(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / 'relative.movix'
    _open_project(router, _three_track_project('Relative'), path)
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1a', 'clip-v2a'),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=('track-v2',),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    result = _dispatch(router, CommandId.EDIT_PASTE)
    assert result.status is CommandResultStatus.EXECUTED, result
    timeline = session.observe().project.timeline
    on_v2 = [
        clip for clip in timeline.get_track('track-v2').items
        if clip.id not in {'clip-v2a'}
    ]
    on_v3 = [
        clip for clip in timeline.get_track('track-v3').items
        if clip.id not in {'clip-v3a'}
    ]
    assert len(on_v2) == 1 and len(on_v3) == 1
    assert on_v2[0].timeline_range.start == Time.seconds(10)
    assert on_v3[0].timeline_range.start == Time.seconds(10)


def test_paste_without_or_with_ambiguous_target_is_refused(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / 'no-target.movix'
    _open_project(router, _three_track_project('NoTarget'), path)
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1a',),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=(),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    state = router.snapshot().state_for(CommandId.EDIT_PASTE)
    assert state.enabled is False
    assert state.reason_code is CommandReasonCode.PASTE_TARGET_MISSING
    before = session.observe()
    rejected = _dispatch(router, CommandId.EDIT_PASTE)
    assert rejected.status is CommandResultStatus.REJECTED
    assert rejected.command_rejection is not None
    assert ('reason_code', 'paste_target_missing') in (
        rejected.command_rejection.details
    )
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history == before.editing.history

    _select(
        router,
        selected=('clip-v1a',),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=('track-v1', 'track-v2'),
    )
    state = router.snapshot().state_for(CommandId.EDIT_PASTE)
    assert state.enabled is False
    assert state.reason_code is CommandReasonCode.PASTE_TARGET_AMBIGUOUS
    rejected = _dispatch(router, CommandId.EDIT_PASTE)
    assert rejected.status is CommandResultStatus.REJECTED
    assert rejected.command_rejection is not None
    assert ('reason_code', 'paste_target_ambiguous') in (
        rejected.command_rejection.details
    )
    after = session.observe()
    assert after.editing.version == before.editing.version


def test_paste_target_track_must_exist_and_be_a_media_track(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / 'bad-target.movix'
    _open_project(router, _three_track_project('BadTarget'), path)
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1a',),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=('track-v1',),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    _select(
        router,
        selected=('clip-v1a',),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=('track-missing',),
    )
    before = session.observe()
    rejected = _dispatch(router, CommandId.EDIT_PASTE)
    assert rejected.status is CommandResultStatus.REJECTED
    assert rejected.command_rejection is not None
    assert ('reason_code', 'paste_target_missing') in (
        rejected.command_rejection.details
    )
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.project.timeline == before.project.timeline


def test_paste_onto_a_locked_target_track_is_refused(
    tmp_path: Path,
) -> None:
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / 'locked-target.movix'
    _open_project(router, _three_track_project('LockedTarget'), path)
    target = router.snapshot().current_target
    session = _session(workspace, target)
    _select(
        router,
        selected=('clip-v1a',),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=('track-v1',),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    locked = session.editing.execute(
        ProjectEditRequest(
            session.observe().editing.version,
            (SetTrackLockEdit('track-v2', True),),
            'Lock target',
        )
    )
    assert locked.status is ProjectEditStatus.COMMITTED
    _select(
        router,
        selected=('clip-v1a',),
        primary='clip-v1a',
        playhead=Time.seconds(10),
        target_tracks=('track-v2',),
    )
    before = session.observe()
    state = router.snapshot().state_for(CommandId.EDIT_PASTE)
    assert state.enabled is False
    assert state.reason_code is CommandReasonCode.PASTE_TARGET_LOCKED
    rejected = _dispatch(router, CommandId.EDIT_PASTE)
    assert rejected.status is CommandResultStatus.REJECTED
    assert rejected.command_rejection is not None
    assert ('reason_code', 'paste_target_locked') in (
        rejected.command_rejection.details
    )
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.project.timeline == before.project.timeline


def test_planned_transition_binds_the_landing_track(tmp_path: Path) -> None:
    """A copied transition follows its Clips onto the target Media Track."""

    project = _three_track_project('Landing')
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor, project, track_id='track-v1', clip_id='clip-v1b',
        asset_id='asset-1', stream_id='video-0',
        at=Time.seconds(2),
        source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
    )
    timeline = project.timeline
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(
                Transition(
                    'transition-1',
                    TransitionKind.CROSS_DISSOLVE,
                    'track-v1',
                    'clip-v1a',
                    4,
                    TransitionAlignment.CENTER,
                    'clip-v1b',
                ),
            ),
        )
    )
    capture = capture_clip_copy(
        project=project,
        session_id='session',
        selected_clip_ids=('clip-v1a', 'clip-v1b'),
        primary_clip_id='clip-v1a',
    )
    assert not isinstance(capture, str), capture
    assert capture.transitions == (project.timeline.transitions[0],)
    plan = plan_clip_paste(
        project=project,
        capture=capture,
        session_id='session',
        at=Time.seconds(10),
        target_track_id='track-v2',
    )
    assert not isinstance(plan, str), plan
    assert len(plan.transitions) == 1
    planned = plan.transitions[0]
    assert planned.track_id == 'track-v2'
    assert planned.kind is TransitionKind.CROSS_DISSOLVE
    assert planned.alignment is TransitionAlignment.CENTER
    assert planned.duration_frames == 4
    assert {planned.left_clip_id, planned.right_clip_id} <= set(plan.clip_ids)
    # The frozen plan is a legal candidate graph on its own: the admission
    # decodes exactly these cuts before the Router commits them.
    candidate = build_paste_candidate(project, paste_edit_for_plan(plan))
    assert len(candidate.timeline.transitions) == 2
    pasted = [
        item
        for item in candidate.timeline.transitions
        if item.id != 'transition-1'
    ]
    assert len(pasted) == 1
    assert candidate.timeline.get_track('track-v2').items
