"""Fresh media + handle admission for pasted Timeline transitions.

A paste that copies a transition must prove the candidate cut against real
media before anything is committed. These tests drive the real
MediaObservationOwner and TransitionHandleOwner through the app admission
owner, then the unique WorkspaceCommandRouter, and assert that every failure
/ cancel / stale / late path leaves Project, history, revision, dirty and
selection untouched.
"""

from __future__ import annotations

from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest

from movix.app import (
    ClipPasteAdmissionFailure,
    ClipPasteAdmissionLifecycle,
    ClipPasteKind,
    CommandId,
    CommandResultStatus,
    PasteClipsCommandPayload,
    Workspace,
    WorkspaceCommandRouter,
    begin_clip_paste_admission,
    capture_clip_copy,
    clip_paste_observation_scope,
    prepare_clip_paste_admission,
)
from movix.core import (
    FrameRate,
    StreamKind,
    Time,
    TrackKind,
    Transition,
    TransitionAlignment,
    TransitionKind,
    create_project_semantic_snapshot,
)
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackMuteEdit,
)
from movix.media import (
    CadenceProbeMode,
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationDelivery,
    MediaObservationFailure,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    import_probed_asset,
    probe_local_media,
)
from tests.app.test_clip_copy_paste import (
    _dispatch,
    _open_project,
    _select,
    _session,
)
from tests.core.support import local_media_target, make_empty_project
from tests.ui.support.composite import video_clip

pytest.importorskip('av')

_MEDIA = (Path(__file__).parents[1] / 'fixtures/media/av_sync_preview.mp4').resolve()


def _real_cut_project():
    project = make_empty_project(
        name='Copy admission', project_id='copy-admission',
        edit_rate=FrameRate(25),
    )
    probe = probe_local_media(
        _MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    video = next(
        stream for stream in probe.streams if stream.kind is StreamKind.VIDEO
    )
    stream_id = f'video-stream-{video.container_stream_index}'
    asset = import_probed_asset(
        project, probe, asset_id='camera', name='Camera',
        semantic_media_target=local_media_target(_MEDIA.as_posix()),
        confirmed_stream_ids=(stream_id,),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id='track', name='V1', kind=TrackKind.MEDIA)
    for index, start, source_start in ((0, 0, 25), (1, 25, 75)):
        editor.insert_clip('track', video_clip(
            f'clip-{index}', asset.id, stream_id,
            duration=Time.frames(25, FrameRate(25)),
            timeline_start=Time.frames(start, FrameRate(25)),
            source_start=Time.frames(source_start, FrameRate(25)),
        ))
    timeline = project.timeline
    project._replace_timeline(
        type(timeline)(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(
                Transition(
                    'transition-1',
                    TransitionKind.CROSS_DISSOLVE,
                    'track',
                    'clip-0',
                    5,
                    TransitionAlignment.CENTER,
                    'clip-1',
                ),
            ),
        )
    )
    return project


def _open(tmp_path: Path):
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / f'admission-{uuid4().hex}.movix'
    _open_project(router, _real_cut_project(), path)
    return workspace, router


def _prepare(workspace, router, *, kind: ClipPasteKind = ClipPasteKind.PASTE):
    # The real user flow always copies first: the paste command's enable state
    # requires a usable copy cache in the same tab.
    _select(
        router,
        selected=('clip-0', 'clip-1'),
        primary='clip-0',
        playhead=Time.zero(),
        target_tracks=('track',),
    )
    copied = _dispatch(router, CommandId.EDIT_COPY)
    assert copied.status is CommandResultStatus.EXECUTED, copied
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id,
    )
    observation = session.observe()
    scope = clip_paste_observation_scope(
        session,
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert scope is not None
    capture = capture_clip_copy(
        project=observation.project,
        session_id=observation.editing.version.session_id,
        selected_clip_ids=('clip-0', 'clip-1'),
        primary_clip_id='clip-0',
    )
    assert not isinstance(capture, str), capture
    request = prepare_clip_paste_admission(
        project=observation.project,
        capture=capture,
        session_id=observation.editing.version.session_id,
        kind=kind,
        at=Time.frames(50, FrameRate(25)),
        target_track_id='track',
        expected=observation.editing.version,
        scope=scope,
    )
    assert not isinstance(request, str), request
    return request, session, capture


def _admit(workspace, request):
    deliveries: list = []
    done = Event()

    def continuation(delivery):
        deliveries.append(delivery)
        done.set()

    runner = begin_clip_paste_admission(
        observation_owner=workspace.media_observation_owner,
        handle_owner=workspace.transition_handle_owner,
        request=request,
        continuation=continuation,
    )
    return runner, deliveries, done


def _wait(done, timeout: float = 30.0):
    assert done.wait(timeout), 'paste admission did not deliver'


def _assert_untouched(before, session):
    after = session.observe()
    assert after.editing.version == before.editing.version
    assert after.editing.history == before.editing.history
    assert after.state == before.state
    assert after.semantic_snapshot == before.semantic_snapshot


def test_admitted_paste_commits_copies_and_transition_together(
    tmp_path: Path,
) -> None:
    workspace, router = _open(tmp_path)
    request, session, capture = _prepare(workspace, router)
    assert len(request.plan.transitions) == 1
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery.lifecycle is ClipPasteAdmissionLifecycle.READY
    admission = delivery.admission
    assert admission is not None
    assert len(admission.transitions) == 1
    assert admission.media
    planned = request.plan.transitions[0]
    assert admission.transitions[0].transition.id == planned.id

    _select(
        router,
        selected=('clip-0', 'clip-1'),
        primary='clip-0',
        playhead=Time.frames(50, FrameRate(25)),
        target_tracks=('track',),
    )
    before = session.observe()
    result = _dispatch(
        router,
        CommandId.EDIT_PASTE,
        payload=PasteClipsCommandPayload(admission),
    )
    assert result.status is CommandResultStatus.EXECUTED, result
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == before.state.project_revision + 1
    timeline = after.project.timeline
    copies = [
        clip for clip in timeline.get_track('track').items
        if clip.id not in {'clip-0', 'clip-1'}
    ]
    assert len(copies) == 2
    starts = sorted(clip.timeline_range.start for clip in copies)
    assert starts == [Time.frames(50, FrameRate(25)), Time.frames(75, FrameRate(25))]
    assert len(timeline.transitions) == 2
    pasted = [
        item for item in timeline.transitions if item.id != 'transition-1'
    ][0]
    assert pasted.left_clip_id in {clip.id for clip in copies}
    assert pasted.right_clip_id in {clip.id for clip in copies}
    assert pasted.kind is TransitionKind.CROSS_DISSOLVE

    undone = session.editing.undo(expected=session.observe().editing.version)
    assert undone is not None and undone.status.value == 'committed'
    restored = session.observe().project.timeline
    assert len(restored.transitions) == 1
    assert len(restored.get_track('track').items) == 2
    redone = session.editing.redo(expected=session.observe().editing.version)
    assert redone is not None
    assert len(session.observe().project.timeline.transitions) == 2
    runner.cancel()


def test_source_media_change_during_handle_decode_rejects_the_whole_paste(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import _transition_admission as admission_module

    workspace, router = _open(tmp_path)
    request, session, _ = _prepare(workspace, router)
    _select(
        router,
        selected=('clip-0', 'clip-1'),
        primary='clip-0',
        playhead=Time.frames(50, FrameRate(25)),
        target_tracks=('track',),
    )
    before = session.observe()
    before_snapshot = create_project_semantic_snapshot(before.project)

    class _Changer:
        def __init__(self) -> None:
            self.touched = False

        def decode_at(self, source_time, *, generation, cancelled=None):
            if not self.touched:
                self.touched = True
                stat = _MEDIA.stat()
                _MEDIA.touch()
            return None

        def close(self) -> None:
            return

    def fake_open(source, *, cancel_token=None, **_kwargs):
        return _Changer()

    monkeypatch.setattr(
        admission_module, 'open_preview_video_session', fake_open
    )
    try:
        runner, deliveries, done = _admit(workspace, request)
        _wait(done)
    finally:
        pass
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery.lifecycle is ClipPasteAdmissionLifecycle.FAILED
    assert delivery.failure is ClipPasteAdmissionFailure.HANDLE_FAILED
    assert delivery.failure_detail == ('media_revision_changed')
    _assert_untouched(before, session)
    assert create_project_semantic_snapshot(session.observe().project) == (
        before_snapshot
    )
    assert session.observe().project.timeline.transitions == (
        before.project.timeline.transitions
    )
    runner.cancel()


def test_decode_failure_rejects_without_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import _transition_admission as admission_module
    from movix.media import MediaError

    workspace, router = _open(tmp_path)
    request, session, _ = _prepare(workspace, router)
    before = session.observe()

    class _Failing:
        def decode_at(self, source_time, *, generation, cancelled=None):
            raise MediaError('media_decode_failed', 'decode failed')

        def close(self) -> None:
            return

    monkeypatch.setattr(
        admission_module,
        'open_preview_video_session',
        lambda source, *, cancel_token=None, **_kwargs: _Failing(),
    )
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery.lifecycle is ClipPasteAdmissionLifecycle.FAILED
    assert delivery.failure is ClipPasteAdmissionFailure.HANDLE_FAILED
    assert delivery.failure_detail in (
        'transition_decode_unavailable',
        'transition_decode_failed',
    )
    _assert_untouched(before, session)
    runner.cancel()


def test_cancel_during_decode_delivers_once_and_never_commits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import _transition_admission as admission_module
    from movix.media import PreviewVideoDecodeCancelled

    workspace, router = _open(tmp_path)
    request, session, _ = _prepare(workspace, router)
    before = session.observe()
    started = Event()
    release = Event()

    class _Blocking:
        def decode_at(self, source_time, *, generation, cancelled=None):
            started.set()
            while not release.wait(0.01):
                if cancelled is not None and cancelled():
                    raise PreviewVideoDecodeCancelled()
            raise PreviewVideoDecodeCancelled()

        def close(self) -> None:
            return

    monkeypatch.setattr(
        admission_module,
        'open_preview_video_session',
        lambda source, *, cancel_token=None, **_kwargs: _Blocking(),
    )
    runner, deliveries, done = _admit(workspace, request)
    assert started.wait(30.0)
    monkeypatch.undo()
    assert runner.cancel() is True
    _wait(done)
    owner = workspace.transition_handle_owner
    assert owner.wait_until_idle(10.0)
    sleep(0.05)
    assert len(deliveries) == 1
    assert deliveries[0].lifecycle is ClipPasteAdmissionLifecycle.STALE
    assert deliveries[0].failure is ClipPasteAdmissionFailure.STALE
    _assert_untouched(before, session)
    release.set()


def test_late_handle_result_after_cancel_is_discarded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import _transition_admission as admission_module
    from movix.media import PreviewVideoDecodeCancelled

    workspace, router = _open(tmp_path)
    request, session, _ = _prepare(workspace, router)
    before = session.observe()
    started = Event()
    release = Event()

    class _Blocking:
        def decode_at(self, source_time, *, generation, cancelled=None):
            started.set()
            while not release.wait(0.01):
                if cancelled is not None and cancelled():
                    raise PreviewVideoDecodeCancelled()
            return None

        def close(self) -> None:
            return

    monkeypatch.setattr(
        admission_module,
        'open_preview_video_session',
        lambda source, *, cancel_token=None, **_kwargs: _Blocking(),
    )
    runner, deliveries, done = _admit(workspace, request)
    assert started.wait(30.0)
    monkeypatch.undo()
    runner.cancel()
    _wait(done)
    release.set()
    assert workspace.transition_handle_owner.wait_until_idle(10.0)
    sleep(0.1)
    assert len(deliveries) == 1
    _assert_untouched(before, session)


def test_stale_admission_is_rejected_by_the_router(
    tmp_path: Path,
) -> None:
    workspace, router = _open(tmp_path)
    request, session, _ = _prepare(workspace, router)
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    admission = deliveries[0].admission
    assert admission is not None
    _select(
        router,
        selected=('clip-0', 'clip-1'),
        primary='clip-0',
        playhead=Time.frames(50, FrameRate(25)),
        target_tracks=('track',),
    )
    # Any committed edit invalidates the admission revision without changing
    # the paste target itself.
    edited = session.editing.execute(
        ProjectEditRequest(
            session.observe().editing.version,
            (SetTrackMuteEdit('track', True),),
            'Touch project',
        )
    )
    assert edited.status is ProjectEditStatus.COMMITTED
    before = session.observe()
    result = _dispatch(
        router,
        CommandId.EDIT_PASTE,
        payload=PasteClipsCommandPayload(admission),
    )
    assert result.status is CommandResultStatus.REJECTED, result
    assert result.command_rejection is not None
    assert ('reason', 'command_state_stale') in (
        result.command_rejection.details
    )
    _assert_untouched(before, session)
    runner.cancel()


def test_native_cancel_token_failure_delivers_one_terminal_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A synchronous owner failure still terminates the paste admission.

    ``TransitionHandleOwner.submit`` reports an unusable native cancel token
    from inside the call, before it returns the subscription. The admission
    must deliver that single FAILED result instead of waiting forever, and it
    must not start a decode or touch the Project.
    """

    from movix.app import _transition_admission as admission_module

    workspace, router = _open(tmp_path)
    request, session, _ = _prepare(workspace, router)
    before = session.observe()
    token_attempted = Event()
    decodes: list[object] = []

    def fail_token() -> None:
        token_attempted.set()
        raise RuntimeError('deterministic native cancel token failure')

    def record_decode(source, *, cancel_token=None, **_kwargs):
        decodes.append(source)
        raise AssertionError('a failed cancel token must not start a decode')

    monkeypatch.setattr(
        admission_module, 'PreviewVideoCancelToken', fail_token
    )
    monkeypatch.setattr(
        admission_module, 'open_preview_video_session', record_decode
    )
    runner, deliveries, done = _admit(workspace, request)
    try:
        assert token_attempted.wait(30.0), 'the handle owner was never asked'
        _wait(done)
        assert decodes == []
        assert len(deliveries) == 1
        delivery = deliveries[0]
        assert delivery.lifecycle is ClipPasteAdmissionLifecycle.FAILED
        assert delivery.failure is ClipPasteAdmissionFailure.HANDLE_FAILED
        assert delivery.failure_detail == 'transition_worker_failed'
        assert delivery.admission is None
        # The failure is terminal: a later cancel cannot report a second
        # outcome and no handle work is left registered.
        assert runner.cancel() is False
        assert workspace.transition_handle_owner.active_count == 0
        assert workspace.transition_handle_owner.wait_until_idle(10.0)
        sleep(0.05)
        assert len(deliveries) == 1
        _assert_untouched(before, session)
        assert _selection_snapshot(router) == (('clip-0', 'clip-1'), 'clip-0')
    finally:
        runner.cancel()


def _selection_snapshot(router: WorkspaceCommandRouter):
    projection = router._projection.tab_projection(
        router.snapshot().current_target
    )
    selection = projection.interaction.selection
    assert selection is not None
    return selection.selected_clip_ids, selection.primary_clip_id


class _SynchronousBatchOwner:
    """Observation port stub that answers from inside ``subscribe_batch``."""

    def __init__(self) -> None:
        self.stale_calls: list[MediaObservationBatchSubscription] = []
        self.subscribed = 0

    def subscribe_batch(self, request, continuation):
        self.subscribed += 1
        item = request.requests[0]
        subscription = MediaObservationBatchSubscription(
            f'synchronous-batch-{self.subscribed}', request,
        )
        member = MediaObservationDelivery(
            f'synchronous-member-{self.subscribed}',
            item,
            item.work_key,
            MediaObservationLifecycle.FAILED,
            'synchronous-evidence',
            'synchronous-evidence-set',
            0,
            failure=MediaObservationFailure(
                MediaObservationFailureReason.WORKER_FAILED,
                'observation worker failed',
            ),
        )
        delivery = MediaObservationBatchDelivery(
            subscription.subscription_id,
            request,
            MediaObservationLifecycle.FAILED,
            'synchronous-evidence-set',
            0,
            (member,),
        )
        continuation(delivery)
        return subscription

    def mark_batch_stale(self, subscription) -> bool:
        self.stale_calls.append(subscription)
        return True


def test_synchronous_observation_failure_is_delivered_not_dropped(
    tmp_path: Path,
) -> None:
    """The same ordering rule holds for the observation subscription."""

    workspace, router = _open(tmp_path)
    request, session, _ = _prepare(workspace, router)
    before = session.observe()
    owner = _SynchronousBatchOwner()
    deliveries: list = []
    done = Event()

    def continuation(delivery) -> None:
        deliveries.append(delivery)
        done.set()

    runner = begin_clip_paste_admission(
        observation_owner=owner,
        handle_owner=workspace.transition_handle_owner,
        request=request,
        continuation=continuation,
    )
    try:
        _wait(done)
        assert owner.subscribed == 1
        assert len(deliveries) == 1
        delivery = deliveries[0]
        assert delivery.lifecycle is ClipPasteAdmissionLifecycle.FAILED
        assert delivery.failure is ClipPasteAdmissionFailure.OBSERVATION_FAILED
        assert delivery.failure_detail == 'failed'
        # The subscription is registered after the call returned, so the
        # deferred delivery terminates the admission instead of being read
        # against an unregistered subscription; the batch already reported its
        # own terminal state, so nothing is left to retire and no handle proof
        # is ever submitted.
        assert owner.stale_calls == []
        assert workspace.transition_handle_owner.active_count == 0
        assert runner.cancel() is False
        sleep(0.05)
        assert len(deliveries) == 1
        _assert_untouched(before, session)
        assert _selection_snapshot(router) == (('clip-0', 'clip-1'), 'clip-0')
    finally:
        runner.cancel()



def _two_transition_project():
    """Three adjacent Clips joined by two Cross Dissolves on one Track."""

    project = make_empty_project(
        name='Two cuts', project_id='copy-admission-two-cuts',
        edit_rate=FrameRate(25),
    )
    probe = probe_local_media(
        _MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    video = next(
        stream for stream in probe.streams if stream.kind is StreamKind.VIDEO
    )
    stream_id = f'video-stream-{video.container_stream_index}'
    asset = import_probed_asset(
        project, probe, asset_id='camera', name='Camera',
        semantic_media_target=local_media_target(_MEDIA.as_posix()),
        confirmed_stream_ids=(stream_id,),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id='track', name='V1', kind=TrackKind.MEDIA)
    for index, start, source_start in (
        (0, 0, 25), (1, 25, 75), (2, 50, 125),
    ):
        editor.insert_clip('track', video_clip(
            f'clip-{index}', asset.id, stream_id,
            duration=Time.frames(25, FrameRate(25)),
            timeline_start=Time.frames(start, FrameRate(25)),
            source_start=Time.frames(source_start, FrameRate(25)),
        ))
    timeline = project.timeline
    project._replace_timeline(
        type(timeline)(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(
                Transition(
                    'transition-1',
                    TransitionKind.CROSS_DISSOLVE,
                    'track',
                    'clip-0',
                    5,
                    TransitionAlignment.CENTER,
                    'clip-1',
                ),
                Transition(
                    'transition-2',
                    TransitionKind.CROSS_DISSOLVE,
                    'track',
                    'clip-1',
                    5,
                    TransitionAlignment.CENTER,
                    'clip-2',
                ),
            ),
        )
    )
    return project


def test_two_copied_transitions_are_admitted_in_plan_order_and_commit_once(
    tmp_path: Path,
) -> None:
    """Both copied cuts are proved in order, then commit in one transaction."""

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = tmp_path / 'two-cuts.movix'
    _open_project(router, _two_transition_project(), path)
    target = router.snapshot().current_target
    session = _session(workspace, target)
    selected = ('clip-0', 'clip-1', 'clip-2')
    _select(
        router,
        selected=selected,
        primary='clip-0',
        playhead=Time.zero(),
        target_tracks=('track',),
    )
    assert _dispatch(router, CommandId.EDIT_COPY).status is (
        CommandResultStatus.EXECUTED
    )
    observation = session.observe()
    scope = clip_paste_observation_scope(
        session,
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert scope is not None
    capture = capture_clip_copy(
        project=observation.project,
        session_id=observation.editing.version.session_id,
        selected_clip_ids=selected,
        primary_clip_id='clip-0',
    )
    assert not isinstance(capture, str), capture
    assert len(capture.transitions) == 2
    request = prepare_clip_paste_admission(
        project=observation.project,
        capture=capture,
        session_id=observation.editing.version.session_id,
        kind=ClipPasteKind.PASTE,
        at=Time.frames(75, FrameRate(25)),
        target_track_id='track',
        expected=observation.editing.version,
        scope=scope,
    )
    assert not isinstance(request, str), request
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery.lifecycle is ClipPasteAdmissionLifecycle.READY
    admission = delivery.admission
    assert admission is not None
    assert [item.transition.id for item in admission.transitions] == [
        item.id for item in request.plan.transitions
    ]

    _select(
        router,
        selected=selected,
        primary='clip-0',
        playhead=Time.frames(75, FrameRate(25)),
        target_tracks=('track',),
    )
    before = session.observe()
    result = _dispatch(
        router,
        CommandId.EDIT_PASTE,
        payload=PasteClipsCommandPayload(admission),
    )
    assert result.status is CommandResultStatus.EXECUTED, result
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == before.state.project_revision + 1
    timeline = after.project.timeline
    copies = [
        clip for clip in timeline.get_track('track').items
        if clip.id not in {'clip-0', 'clip-1', 'clip-2'}
    ]
    assert len(copies) == 3
    assert len(timeline.transitions) == 4
    pasted = {item.transition.id for item in admission.transitions}
    assert pasted <= {item.id for item in timeline.transitions}
    runner.cancel()


def test_a_paste_that_copies_no_transition_is_ready_immediately(
    tmp_path: Path,
) -> None:
    """The shared sequencer preserves the no-transition fast path."""

    workspace, router = _open(tmp_path)
    _select(
        router,
        selected=('clip-0',),
        primary='clip-0',
        playhead=Time.frames(50, FrameRate(25)),
        target_tracks=('track',),
    )
    copied = _dispatch(router, CommandId.EDIT_COPY)
    assert copied.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id,
    )
    observation = session.observe()
    scope = clip_paste_observation_scope(
        session,
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )
    assert scope is not None
    capture = capture_clip_copy(
        project=observation.project,
        session_id=observation.editing.version.session_id,
        selected_clip_ids=('clip-0',),
        primary_clip_id='clip-0',
    )
    assert not isinstance(capture, str)
    request = prepare_clip_paste_admission(
        project=observation.project,
        capture=capture,
        session_id=observation.editing.version.session_id,
        kind=ClipPasteKind.PASTE,
        at=Time.frames(50, FrameRate(25)),
        target_track_id='track',
        expected=observation.editing.version,
        scope=scope,
    )
    assert not isinstance(request, str), request
    assert request.observations == ()
    before = session.observe()
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert len(deliveries) == 1
    assert deliveries[0].lifecycle is ClipPasteAdmissionLifecycle.READY
    assert deliveries[0].admission is not None
    assert deliveries[0].admission.transitions == ()
    _assert_untouched(before, session)
    runner.cancel()
