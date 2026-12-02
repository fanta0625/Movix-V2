"""Fresh-media admission for a Direct edit that adds a Timeline transition.

A Chat edit message that adds a Cross Dissolve writes only after the same
transition admission the interactive editor uses has proved the exact candidate
cut: the fresh observation of every participating source, the current source
mapping and the extreme handle frames. These tests drive the real
``MediaObservationOwner`` and ``TransitionHandleOwner`` through the one
sequencer, then the unique ``WorkspaceCommandRouter``, and assert that a legal
declared range alone never commits: decode failure, a media change during the
proof, a missing dependency, a changed Project revision or an offline source
reject the whole message with zero side effects, while a proven candidate is
one history transaction with one Undo and one Redo.
"""

from __future__ import annotations

from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
from threading import Event

import pytest

pytest.importorskip("av")

from movix.app import (  # noqa: E402
    ApplyAiIncrementalCandidatePayload,
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
    clip_paste_observation_scope,
)
from movix.app._ai_candidate_plan import (  # noqa: E402
    build_candidate_edit_request,
    resolve_candidate_snapshot,
)
from movix.app._ai_chat_edit import (  # noqa: E402
    CHAT_EDIT_SCHEMA,
    AiChatEditLocalContext,
    build_chat_edit_context,
    parse_chat_edit_response,
    resolve_chat_edit_target,
)
from movix.app._transition_admission import (  # noqa: E402
    TransitionMediaAdmissionLifecycle,
    begin_transition_media_admission,
    prepare_transition_media_admission,
    transition_admission_is_current,
)
from movix.core import (  # noqa: E402
    ClipTransform,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.core._clip import ElementKind  # noqa: E402
from movix.core._placement import PlacementComponent  # noqa: E402
from movix.editing import (  # noqa: E402
    AddTimelineTransitionEdit,
    AddTrackEdit,
    PlaceClipsEdit,
    ProjectEditRequest,
    SetMainMediaTrackEdit,
    SetTrackMuteEdit,
    build_edit_candidate,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    media_file_identity,
    probe_local_media,
)

_MEDIA_NAME = "av_sync_preview.mp4"
_MEDIA_ROOT = (Path(__file__).parents[1] / "fixtures" / "media" / _MEDIA_NAME)
_ASSET_ID = "asset-cut"
_STREAM_ID = "stream-cut"
_EDIT_RATE = FrameRate(25, 1)
_CUT_FRAMES = 5


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _component(
    element_id: str, source: TimeRange, transform: ClipTransform
) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        _ASSET_ID,
        _STREAM_ID,
        ElementKind.VIDEO,
        source,
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(32),
        video_transform=transform,
    )


def _project(directory: Path) -> Project:
    """One real 25 fps Asset cut into two adjacent Clips on one Media Track."""

    media = directory / _MEDIA_NAME
    shutil.copy2(_MEDIA_ROOT, media)
    stat = media.stat()
    probe = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    project = Project.create(
        name="Direct edit transition admission",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-chat-transition",
    )
    import_probed_asset(
        project,
        probe,
        asset_id=_ASSET_ID,
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(), str(media.resolve()).replace(os.sep, "/")
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: _STREAM_ID},
        confirmed_stream_ids=(_STREAM_ID,),
    )
    transform = ClipTransform()
    return build_edit_candidate(
        project,
        (
            AddTrackEdit(kind=TrackKind.MEDIA, name="V1", track_id="track-v1"),
            SetMainMediaTrackEdit("track-v1"),
            PlaceClipsEdit(
                components=(
                    _component(
                        "clip-1-v",
                        TimeRange(Time.zero(), Time.seconds(1)),
                        transform,
                    ),
                ),
                clip_id="clip-1",
                name="First",
                track_id="track-v1",
                at=Time.zero(),
                primary_element_id="clip-1-v",
            ),
            PlaceClipsEdit(
                components=(
                    _component(
                        "clip-2-v",
                        TimeRange(Time.seconds(1), Time.seconds(1)),
                        transform,
                    ),
                ),
                clip_id="clip-2",
                name="Second",
                track_id="track-v1",
                at=Time.seconds(1),
                primary_element_id="clip-2-v",
            ),
        ),
    )


def _open(directory: Path):
    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    path = directory / "chat-transition.movix"
    _project(directory).save_json(path)
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "open-chat-transition",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            path.resolve(), initial.origin.captured_workspace_revision
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id, session_id=target.session_id
    )
    return workspace, router, session


def _document(context, *, duration_frames: int = _CUT_FRAMES) -> str:
    document = {
        "schema": CHAT_EDIT_SCHEMA,
        "authorization_id": context.authorization_id,
        "target": {
            "project_id": context.binding.project_id,
            "sequence_id": context.binding.sequence_id,
            "timeline_id": context.binding.graph_id,
            "editing_version": context.binding.project_revision,
        },
        "operations": [
            {
                "id": "op-dissolve",
                "kind": "add_transition",
                "track_id": "track-v1",
                "left_clip_id": "clip-1",
                "right_clip_id": "clip-2",
                "duration_frames": duration_frames,
            }
        ],
        "assumptions": [],
        "unsupported": [],
        "warnings": [],
    }
    return (
        "Here is the edit.\n\n```json\n"
        + json.dumps(document)
        + "\n```"
    )


def _live_snapshot(router, session):
    observation = session.observe()
    target = router.snapshot().current_target
    return resolve_candidate_snapshot(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
        project=observation.project,
        edit_version=observation.editing.version,
    )


def _plan(router, session, *, duration_frames: int = _CUT_FRAMES):
    snapshot = _live_snapshot(router, session)
    context = build_chat_edit_context(
        target=resolve_chat_edit_target(
            snapshot,
            local_context=AiChatEditLocalContext(
                selection_clip_ids=("clip-1",),
                primary_clip_id="clip-1",
                playhead=Time.seconds(1),
            ),
        ),
        command="add a short cross dissolve at the cut",
    )
    plan = parse_chat_edit_response(
        _document(context, duration_frames=duration_frames),
        context=context,
        project=snapshot.project,
        request_id="request-dissolve",
    )
    return snapshot, plan


def _scope(workspace, router, session):
    target = router.snapshot().current_target
    return clip_paste_observation_scope(
        session,
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )


def _admission_request(workspace, router, session, snapshot, plan):
    candidate = build_edit_candidate(snapshot.project, plan.edits)
    transitions = tuple(
        edit.transition
        for edit in plan.edits
        if isinstance(edit, AddTimelineTransitionEdit)
    )
    scope = _scope(workspace, router, session)
    assert scope is not None
    return prepare_transition_media_admission(
        candidate,
        transitions,
        scope=scope,
        expected=snapshot.identity.edit_version,
    )


def _admit(workspace, request):
    deliveries: list = []
    done = Event()

    def continuation(delivery) -> None:
        deliveries.append(delivery)
        done.set()

    runner = begin_transition_media_admission(
        observation_owner=workspace.media_observation_owner,
        handle_owner=workspace.transition_handle_owner,
        request=request,
        continuation=continuation,
    )
    return runner, deliveries, done


def _wait(done, timeout: float = 60.0) -> None:
    assert done.wait(timeout), "transition admission did not deliver"


def _dispatch(router, command_id, payload=None):
    snapshot = router.snapshot()
    return router.dispatch(
        WorkspaceCommandInvocation(
            f"{command_id.value}-{snapshot.workspace_revision}",
            command_id,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=payload,
        )
    )


def _facts(observation) -> dict[str, object]:
    return {
        "project": create_project_semantic_snapshot(observation.project),
        "history": observation.editing.history,
        "dirty": observation.state.is_dirty,
        "revision": observation.state.project_revision,
        "version": observation.editing.version,
    }


def _assert_untouched(before, session) -> None:
    after = _facts(session.observe())
    for key, value in before.items():
        assert after[key] == value, key


def _payload(plan, snapshot, transitions=()):
    request = build_candidate_edit_request(
        plan, expected=snapshot.identity.edit_version
    )
    return request, ApplyAiIncrementalCandidatePayload(
        request, plan, plan.candidate_id, tuple(transitions)
    )


# -- the proof is required and every failure writes nothing -----------------


def test_a_legal_declared_range_with_a_decode_failure_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import _transition_admission as admission_module
    from movix.media import MediaError

    workspace, router, session = _open(tmp_path)
    snapshot, plan = _plan(router, session)
    assert plan.edits and isinstance(plan.edits[0], AddTimelineTransitionEdit)
    # The declared handles are legal: Core accepted the candidate already.
    build_edit_candidate(snapshot.project, plan.edits)

    class _Failing:
        def decode_at(self, source_time, *, generation, cancelled=None):
            raise MediaError("media_decode_failed", "decode failed")

        def close(self) -> None:
            return

    monkeypatch.setattr(
        admission_module,
        "open_preview_video_session",
        lambda source, *, cancel_token=None, **_kwargs: _Failing(),
    )
    before = _facts(session.observe())
    request = _admission_request(workspace, router, session, snapshot, plan)
    _runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery.lifecycle is TransitionMediaAdmissionLifecycle.FAILED
    assert delivery.failure is not None
    assert delivery.admission is None
    _assert_untouched(before, session)

    # And the same message cannot be written without that evidence.
    _request, payload = _payload(plan, snapshot)
    result = _dispatch(router, CommandId.EDIT_APPLY_AI_CANDIDATE, payload)
    assert result.status is not CommandResultStatus.EXECUTED
    _assert_untouched(before, session)
    assert session.observe().project.timeline.transitions == ()


def test_a_media_change_during_the_proof_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import _transition_admission as admission_module

    workspace, router, session = _open(tmp_path)
    snapshot, plan = _plan(router, session)
    media = tmp_path / _MEDIA_NAME
    before = _facts(session.observe())

    class _Changer:
        def __init__(self) -> None:
            self.touched = False

        def decode_at(self, source_time, *, generation, cancelled=None):
            if not self.touched:
                self.touched = True
                media.touch()
            return None

        def close(self) -> None:
            return

    monkeypatch.setattr(
        admission_module,
        "open_preview_video_session",
        lambda source, *, cancel_token=None, **_kwargs: _Changer(),
    )
    request = _admission_request(workspace, router, session, snapshot, plan)
    _runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert len(deliveries) == 1
    assert deliveries[0].lifecycle is TransitionMediaAdmissionLifecycle.FAILED
    assert deliveries[0].failure_detail == "media_revision_changed"
    _assert_untouched(before, session)


def test_a_source_that_goes_offline_after_the_proof_is_rejected(
    tmp_path: Path,
) -> None:
    workspace, router, session = _open(tmp_path)
    snapshot, plan = _plan(router, session)
    before = _facts(session.observe())
    request = _admission_request(workspace, router, session, snapshot, plan)
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert deliveries[0].lifecycle is TransitionMediaAdmissionLifecycle.READY
    admission = deliveries[0].admission
    assert admission is not None
    assert transition_admission_is_current(request.candidate, admission.transitions[0])
    (tmp_path / _MEDIA_NAME).unlink()
    _request, payload = _payload(plan, snapshot, admission.transitions)
    result = _dispatch(router, CommandId.EDIT_APPLY_AI_CANDIDATE, payload)
    assert result.status is not CommandResultStatus.EXECUTED
    _assert_untouched(before, session)
    assert session.observe().project.timeline.transitions == ()
    runner.cancel()


def test_a_dependency_change_during_the_proof_is_rejected(
    tmp_path: Path,
) -> None:
    workspace, router, session = _open(tmp_path)
    snapshot, plan = _plan(router, session)
    request = _admission_request(workspace, router, session, snapshot, plan)
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    assert deliveries[0].lifecycle is TransitionMediaAdmissionLifecycle.READY
    admission = deliveries[0].admission
    assert admission is not None
    # The user edits the Project while the proof is in flight: the frozen plan
    # and the delivered identities no longer describe the Timeline Apply reads.
    session.editing.execute(
        ProjectEditRequest(
            session.observe().editing.version,
            (SetTrackMuteEdit("track-v1", True),),
            "manual change",
        )
    )
    before = _facts(session.observe())
    _request, payload = _payload(plan, snapshot, admission.transitions)
    result = _dispatch(router, CommandId.EDIT_APPLY_AI_CANDIDATE, payload)
    assert result.status is not CommandResultStatus.EXECUTED
    _assert_untouched(before, session)
    # Re-binding only the request baseline is not enough either: the identities
    # still describe the earlier candidate graph.
    current = _live_snapshot(router, session)
    request_now = build_candidate_edit_request(
        plan, expected=current.identity.edit_version
    )
    _request, payload_now = _payload(plan, current, admission.transitions)
    result = _dispatch(router, CommandId.EDIT_APPLY_AI_CANDIDATE, payload_now)
    assert result.status is not CommandResultStatus.EXECUTED
    _assert_untouched(before, session)
    assert request_now.expected == current.identity.edit_version
    assert session.observe().project.timeline.transitions == ()
    runner.cancel()


def test_a_transition_plan_without_identities_is_refused(
    tmp_path: Path,
) -> None:
    workspace, router, session = _open(tmp_path)
    snapshot, plan = _plan(router, session)
    before = _facts(session.observe())
    _request, payload = _payload(plan, snapshot)
    result = _dispatch(router, CommandId.EDIT_APPLY_AI_CANDIDATE, payload)
    assert result.status is not CommandResultStatus.EXECUTED
    rejection = result.command_rejection
    assert rejection is not None
    details = dict(rejection.details)
    assert details.get("reason") == "ai_candidate_stale"
    assert details.get("code") == "transition_admission_required"
    _assert_untouched(before, session)
    assert session.observe().project.timeline.transitions == ()


def test_an_admitted_transition_is_one_transaction_with_one_undo_and_redo(
    tmp_path: Path,
) -> None:
    workspace, router, session = _open(tmp_path)
    snapshot, plan = _plan(router, session)
    request = _admission_request(workspace, router, session, snapshot, plan)
    runner, deliveries, done = _admit(workspace, request)
    _wait(done)
    delivery = deliveries[0]
    assert delivery.lifecycle is TransitionMediaAdmissionLifecycle.READY
    admission = delivery.admission
    assert admission is not None
    assert transition_admission_is_current(request.candidate, admission.transitions[0])

    _request, payload = _payload(plan, snapshot, admission.transitions)
    result = _dispatch(router, CommandId.EDIT_APPLY_AI_CANDIDATE, payload)
    assert result.status is CommandResultStatus.EXECUTED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.editing.history.next_undo.name == "AI chat edit"
    assert after.state.is_dirty is True
    transitions = after.project.timeline.transitions
    assert len(transitions) == 1
    assert transitions[0].left_clip_id == "clip-1"
    assert transitions[0].right_clip_id == "clip-2"
    assert transitions[0].duration_frames == _CUT_FRAMES
    assert transitions[0].id == admission.transitions[0].transition.id

    undone = _dispatch(router, CommandId.EDIT_UNDO)
    assert undone.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.transitions == ()
    redone = _dispatch(router, CommandId.EDIT_REDO)
    assert redone.status is CommandResultStatus.EXECUTED
    assert session.observe().project.timeline.transitions == transitions
    assert session.observe().editing.history.entry_count == 1
    runner.cancel()
