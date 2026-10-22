'''Editing tests for the atomic PasteClipsEdit (OPEN-055).

A paste places already-built Clip copies (new identity, complete Clip-owned
content) on their target Tracks as exactly one transaction: all-or-nothing,
never displacing existing content, with Undo/Redo and Save/Reopen replaying
the same identities. Copied Timeline transitions travel in the same request,
so the shared transition owner validates them together with the copies.
'''

from __future__ import annotations

from fractions import Fraction

import pytest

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
    copy_clip,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    AddTimelineTransitionEdit,
    ProjectEditingErrorCode,
    PasteClipPlacement,
    PasteClipsEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip


def make_project() -> Project:
    project = Project.create(
        name='Clip Copy',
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
    editor.add_track(name='V2', kind=TrackKind.MEDIA, track_id='track-v2')
    return project


def add_adjacent_pair(project: Project) -> None:
    '''Add two adjacent Video Clips with legal transition source handles.'''

    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor,
        project,
        track_id='track-v1',
        clip_id='clip-left',
        asset_id='asset-1',
        stream_id='video-0',
        at=Time.seconds(0),
        source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
    )
    insert_media_clip(
        editor,
        project,
        track_id='track-v1',
        clip_id='clip-right',
        asset_id='asset-1',
        stream_id='video-0',
        at=Time.seconds(2),
        source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
    )


def cross_dissolve() -> Transition:
    return Transition(
        'transition-1',
        TransitionKind.CROSS_DISSOLVE,
        'track-v1',
        'clip-left',
        10,
        TransitionAlignment.CENTER,
        'clip-right',
    )


def copy_of(project: Project, clip_id: str, *, at: Time, suffix: str):
    source = project.timeline.get_clip(clip_id)
    return copy_clip(
        source,
        new_clip_id=f'clip-copy-{suffix}',
        new_element_ids=tuple(
            f'{element.id}-copy-{suffix}' for element in source.elements
        ),
        start=at,
    )


def _execute(session, operations, *, name: str):
    return session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=tuple(operations),
            name=name,
        )
    )


def test_paste_commits_one_transaction_and_replays_identity() -> None:
    project = make_project()
    add_adjacent_pair(project)
    _, session = stage_session(project=project)
    copied = copy_of(project, 'clip-left', at=Time.seconds(10), suffix='a')

    result = _execute(
        session,
        [PasteClipsEdit((PasteClipPlacement('track-v1', copied),))],
        name='Paste Clips',
    )

    assert result.status is ProjectEditStatus.COMMITTED
    assert result.observation.history.entry_count == 1
    assert result.observation.history.cursor == 1
    timeline = session.observe().project.timeline
    pasted = timeline.get_clip(copied.id)
    assert pasted.timeline_range == TimeRange(Time.seconds(10), Time.seconds(2))
    assert pasted.elements[0].source_range == TimeRange(
        Time.seconds(1), Time.seconds(2)
    )
    assert timeline.get_clip('clip-left').timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )

    undone = session.editing.undo(expected=session.observe().editing.version)
    assert undone is not None
    assert len(
        session.observe().project.timeline.get_track('track-v1').items
    ) == 2
    redone = session.editing.redo(expected=session.observe().editing.version)
    assert redone is not None
    restored = session.observe().project.timeline.get_clip(copied.id)
    assert restored.timeline_range == pasted.timeline_range
    assert [element.id for element in restored.elements] == [
        element.id for element in pasted.elements
    ]


def test_paste_keeps_relative_time_across_tracks() -> None:
    project = make_project()
    add_adjacent_pair(project)
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(
        editor,
        project,
        track_id='track-v2',
        clip_id='clip-upper',
        asset_id='asset-1',
        stream_id='video-0',
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(4), Time.seconds(2)),
    )
    _, session = stage_session(project=project)
    lower = copy_of(project, 'clip-left', at=Time.seconds(10), suffix='l')
    upper = copy_of(project, 'clip-upper', at=Time.seconds(11), suffix='u')

    result = _execute(
        session,
        [
            PasteClipsEdit(
                (
                    PasteClipPlacement('track-v1', lower),
                    PasteClipPlacement('track-v2', upper),
                )
            )
        ],
        name='Paste Clips',
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip(lower.id).timeline_range.start == Time.seconds(10)
    assert timeline.get_clip(upper.id).timeline_range.start == Time.seconds(11)
    assert timeline.find_track_for_clip(lower.id).id == 'track-v1'
    assert timeline.find_track_for_clip(upper.id).id == 'track-v2'


def test_paste_collision_is_a_structured_refusal_with_zero_side_effects() -> None:
    project = make_project()
    add_adjacent_pair(project)
    _, session = stage_session(project=project)
    before = session.observe()
    copied = copy_of(project, 'clip-left', at=Time.seconds(1), suffix='c')

    rejected = _execute(
        session,
        [PasteClipsEdit((PasteClipPlacement('track-v1', copied),))],
        name='Paste Clips',
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.cause_code == 'clip_overlap'
    after = session.observe()
    assert after.project.timeline.tracks == before.project.timeline.tracks
    assert after.editing.history == before.editing.history
    assert after.editing.version == before.editing.version


def test_paste_onto_locked_track_is_rejected_with_zero_side_effects() -> None:
    project = make_project()
    add_adjacent_pair(project)
    _, session = stage_session(project=project)
    locked = _execute(
        session,
        [SetTrackLockEdit('track-v1', True)],
        name='Lock track',
    )
    assert locked.status is ProjectEditStatus.COMMITTED
    before = session.observe()
    copied = copy_of(project, 'clip-left', at=Time.seconds(10), suffix='k')

    rejected = _execute(
        session,
        [PasteClipsEdit((PasteClipPlacement('track-v1', copied),))],
        name='Paste Clips',
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    assert rejected.error is not None
    assert rejected.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history == before.editing.history


def test_paste_copies_timeline_transitions_in_the_same_transaction() -> None:
    project = make_project()
    add_adjacent_pair(project)
    original = cross_dissolve()
    timeline = project.timeline
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(original,),
        )
    )
    _, session = stage_session(project=project)
    left = copy_of(project, 'clip-left', at=Time.seconds(10), suffix='tl')
    right = copy_of(project, 'clip-right', at=Time.seconds(12), suffix='tr')
    copied_transition = Transition(
        'transition-copy',
        original.kind,
        original.track_id,
        left.id,
        original.duration_frames,
        original.alignment,
        right.id,
    )

    result = _execute(
        session,
        [
            PasteClipsEdit(
                (
                    PasteClipPlacement('track-v1', left),
                    PasteClipPlacement('track-v1', right),
                )
            ),
            AddTimelineTransitionEdit(copied_transition),
        ],
        name='Paste Clips',
    )

    assert result.status is ProjectEditStatus.COMMITTED
    assert result.observation.history.entry_count == 1
    fresh = session.observe().project.timeline
    assert {item.id for item in fresh.transitions} == {
        'transition-1',
        'transition-copy',
    }
    pasted = fresh.get_transition('transition-copy')
    assert pasted.left_clip_id == left.id
    assert pasted.right_clip_id == right.id
    assert pasted.duration_frames == original.duration_frames
    assert pasted.alignment is original.alignment


def test_paste_round_trips_through_save_and_reopen() -> None:
    project = make_project()
    add_adjacent_pair(project)
    _, session = stage_session(project=project)
    copied = copy_of(project, 'clip-left', at=Time.seconds(10), suffix='s')
    result = _execute(
        session,
        [PasteClipsEdit((PasteClipPlacement('track-v1', copied),))],
        name='Paste Clips',
    )
    assert result.status is ProjectEditStatus.COMMITTED
    saved = session.observe().project

    encoded = project_to_bytes(
        saved,
        target_context=ProjectDocumentContext(
            MediaPathFlavor.POSIX,
            '/media/copy.mov',
        ),
    )
    reopened = project_from_bytes(
        encoded,
        source_context=ProjectDocumentContext(
            MediaPathFlavor.POSIX,
            '/media/copy.mov',
        ),
    )
    restored = reopened.timeline.get_clip(copied.id)
    assert restored.timeline_range == TimeRange(
        Time.seconds(10), Time.seconds(2)
    )
    assert [element.id for element in restored.elements] == [
        element.id for element in copied.elements
    ]
    assert restored.compositing == copied.compositing