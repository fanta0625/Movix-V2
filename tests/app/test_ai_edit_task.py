"""Edit-mode task domain: mode routing, frozen input, steps and phases.

These tests pin the one thing the new orchestration layer owns. An Edit-mode
Send freezes exactly one request (text, requirements, authorized assets, target
Sequence, optional frame analysis) and reports one honest phase; the steps
themselves stay with the analysis and candidate owners, which this module never
duplicates. A late result of a replaced, cancelled or closed task changes
nothing, and no step may run before the one that produces its input succeeded.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import json

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    AiCandidateError,
    AiCandidateErrorCode,
    AiCandidateKind,
    AiCandidateTarget,
    build_candidate_request_context,
    candidate_preview_project,
    parse_candidate_response,
    resolve_candidate_snapshot,
    resolve_candidate_target,
)
from movix.app._ai_edit_task import (
    AiAssistantMode,
    AiEditAudioPolicy,
    AiEditFailureStage,
    AiEditServiceTarget,
    AiEditTaskError,
    AiEditTaskErrorCode,
    AiEditTaskOwner,
    AiEditTaskPhase,
    AiEditTaskRequirements,
    AiEditTaskStep,
    compose_edit_request_text,
    plan_matches_authorization,
    service_target_from_config,
)
from movix.app._ai_provider import (
    AiAuthMode,
    AiProviderConfig,
    AiProviderConfigError,
    AiProviderConfigErrorCode,
    AiProviderKind,
)
from movix.app._ai_visual_analysis import (
    AiVisualErrorCode,
    AiVisualRequestKind,
    build_visual_sampling_plan,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    VideoStream,
)
from tests.core.support import local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(25)
_OFFSET = Time.seconds(1)
_VISION_MODEL = "vision-test"
_ENDPOINT = "https://api.example.com/v1"


def _project() -> Project:
    project = Project.create(
        name="Edit mode",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-edit",
        sequence_id="sequence-edit",
        timeline_id="timeline-edit",
    )
    project.add_asset(
        asset_id="asset-a",
        name="Camera A",
        semantic_media_target=local_media_target("media/a.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-a",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        confirmed_stream_ids=("stream-a", "stream-a1"),
    )
    project.add_asset(
        asset_id="asset-b",
        name="Camera B",
        semantic_media_target=local_media_target("media/b.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(10),
            presentation_offset=Time.zero(),
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-b",
                Time.seconds(10),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-b",),
    )
    return project


def _project_with_unanalyzable_asset() -> Project:
    project = _project()
    project.add_asset(
        asset_id="asset-audio",
        name="Music",
        semantic_media_target=local_media_target("media/music.m4a"),
        streams=(AudioStream("stream-music", Time.seconds(30), 48_000),),
        confirmed_stream_ids=("stream-music",),
    )
    return project


def _snapshot(project: Project, *, revision: int = 0, tab_id: str = "tab-a"):
    version = _version(revision, tab_id=tab_id)
    return resolve_candidate_snapshot(
        tab_id=tab_id,
        session_id=f"session-{tab_id}",
        runtime_id=f"runtime-{tab_id}",
        runtime_generation=1,
        project=project,
        edit_version=version,
    )


def _version(revision: int = 0, *, tab_id: str = "tab-a"):
    from movix.editing import ProjectEditVersion

    return ProjectEditVersion(
        session_id=f"session-{tab_id}",
        project_id="project-edit",
        sequence_id="sequence-edit",
        graph_id="timeline-edit",
        project_revision=revision,
    )


def _target(project: Project, *, scope=AiAssetContextScope.PROJECT, selected=()):
    return resolve_candidate_target(
        _snapshot(project),
        scope=scope,
        selected_asset_ids=selected,
    )


def _plan(project: Project, *, scope=AiAssetContextScope.PROJECT, selected=()):
    return build_visual_sampling_plan(
        _snapshot(project),
        scope=scope,
        selected_asset_ids=selected,
        vision_model=_VISION_MODEL,
        endpoint=_ENDPOINT,
    )


def _requirements(**kwargs) -> AiEditTaskRequirements:
    return AiEditTaskRequirements(**kwargs)


def _service(**kwargs) -> AiEditServiceTarget:
    values = {
        "provider": "api_key",
        "endpoint": _ENDPOINT,
        "model": "gpt-test",
        "vision_model": _VISION_MODEL,
    }
    values.update(kwargs)
    return AiEditServiceTarget(**values)


def _begin(owner: AiEditTaskOwner, project: Project, **kwargs):
    target = kwargs.pop("target", None) or _target(project)
    return owner.begin(
        kind=kwargs.pop("kind", AiCandidateKind.ROUGH_CUT),
        target=target,
        scope=kwargs.pop("scope", AiAssetContextScope.PROJECT),
        selected_asset_ids=kwargs.pop("selected_asset_ids", ()),
        request_text=kwargs.pop(
            "request_text", "Make a 60 second highlight reel."
        ),
        requirements=kwargs.pop("requirements", _requirements()),
        service=kwargs.pop("service", _service()),
        visual_plan=kwargs.pop("visual_plan", None),
    )


# -- mode ------------------------------------------------------------------


def test_mode_routing_defaults_to_chat_and_never_authorizes_by_itself() -> None:
    owner = AiEditTaskOwner()
    assert owner.mode is AiAssistantMode.CHAT
    assert owner.phase is AiEditTaskPhase.IDLE
    assert owner.task is None
    assert owner.set_mode(AiAssistantMode.EDIT) is AiAssistantMode.EDIT
    # Switching the mode is routing only: no task, no phase, no failure.
    assert owner.task is None
    assert owner.phase is AiEditTaskPhase.IDLE
    with pytest.raises(TypeError):
        owner.set_mode("edit")


def test_mode_change_is_ignored_while_a_step_is_in_flight() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    owner.set_mode(AiAssistantMode.EDIT)
    task = _begin(owner, project, visual_plan=_plan(project))
    owner.confirm(task.task_id)
    assert owner.phase is AiEditTaskPhase.ANALYZING
    assert owner.in_flight is True
    # The running task keeps its visible surface: the mode cannot change under
    # a request whose review already authorized it.
    assert owner.set_mode(AiAssistantMode.CHAT) is AiAssistantMode.EDIT
    assert owner.mode is AiAssistantMode.EDIT
    owner.frames_succeeded(task.task_id)
    assert owner.set_mode(AiAssistantMode.CHAT) is AiAssistantMode.EDIT
    # The Apply step is still a running step of the same confirmed task.
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.set_mode(AiAssistantMode.CHAT) is AiAssistantMode.EDIT
    # Once no step is running the routing may change again.
    assert owner.applied(task.task_id) is True
    assert owner.set_mode(AiAssistantMode.CHAT) is AiAssistantMode.CHAT


# -- freeze ----------------------------------------------------------------


def test_one_review_freezes_text_requirements_and_authorization() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    plan = _plan(project)
    task = _begin(
        owner,
        project,
        visual_plan=plan,
        requirements=_requirements(
            target_seconds=Time.seconds(60),
            audio=AiEditAudioPolicy.ORIGINAL,
        ),
    )
    assert owner.phase is AiEditTaskPhase.REVIEW
    assert task.task_id == "ai-edit-task-1"
    assert task.authorized_asset_ids == ("asset-a", "asset-b")
    assert task.analyze_frames is True
    assert task.vision_model == _VISION_MODEL
    assert task.endpoint == _ENDPOINT
    assert task.message.startswith("Make a 60 second highlight reel.")
    assert "Target total duration: about 60 s." in task.message
    assert "keep each clip's own original audio streams" in task.message
    # The frozen Project value is the same one the review described.
    assert task.target.project is project


def test_requirements_are_reviewable_defaults_and_re_translatable() -> None:
    text = compose_edit_request_text(
        "  Cut this.  ",
        _requirements(audio=AiEditAudioPolicy.ASSISTANT),
    )
    assert text.startswith("Cut this.")
    assert "choose the audio handling per segment" in text
    assert "Target total duration" not in text
    silent = compose_edit_request_text(
        "Cut this.",
        _requirements(
            target_seconds=Time.seconds(30),
            audio=AiEditAudioPolicy.SILENT,
        ),
    )
    assert "about 30 s" in silent
    assert "make every segment silent" in silent
    with pytest.raises(AiEditTaskError) as empty:
        compose_edit_request_text("   ", _requirements())
    assert empty.value.code is AiEditTaskErrorCode.EMPTY_REQUEST
    with pytest.raises(AiEditTaskError) as duration:
        _requirements(target_seconds=Time.zero())
    assert duration.value.code is AiEditTaskErrorCode.ILLEGAL_DURATION


def test_update_review_recomposes_the_message_before_confirmation() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=_plan(project))
    updated = owner.update_review(
        requirements=_requirements(
            target_seconds=Time.seconds(12),
            audio=AiEditAudioPolicy.SILENT,
        ),
        visual_plan=None,
    )
    assert updated.message != task.message
    assert "about 12 s" in updated.message
    assert "silent" in updated.message
    assert updated.visual_plan is None
    assert owner.phase is AiEditTaskPhase.REVIEW
    # A frozen request can no longer be edited.
    owner.confirm(updated.task_id)
    with pytest.raises(AiEditTaskError) as refused:
        owner.update_review(
            requirements=_requirements(), visual_plan=None
        )
    assert refused.value.code is AiEditTaskErrorCode.PHASE


def test_a_used_sequence_is_refused_before_any_task_exists() -> None:
    project = _filled_project()
    owner = AiEditTaskOwner()
    owner.set_mode(AiAssistantMode.EDIT)
    with pytest.raises(AiCandidateError) as refused:
        resolve_candidate_target(
            _snapshot_of(project), scope=AiAssetContextScope.PROJECT
        )
    assert refused.value.code is AiCandidateErrorCode.TARGET_SEQUENCE_NOT_EMPTY
    # Nothing was frozen: the Edit mode refused instead of clearing the
    # Sequence or silently turning the request into a different candidate.
    assert owner.task is None
    assert owner.phase is AiEditTaskPhase.IDLE
    # The existing content is untouched by the refusal itself.
    assert project.timeline.get_track(
        project.sequence.main_media_track_id
    ).items


def _filled_project() -> Project:
    project = _project()
    target = _target(project)
    context = build_candidate_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )
    response = json.dumps(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": "asset-a",
                    "stream_id": "stream-a",
                    "source_in_seconds": "1",
                    "source_out_seconds": "3",
                    "audio": "original",
                }
            ],
            "assumptions": [],
            "unsupported": [],
        }
    )
    fence = chr(96) * 3
    newline = chr(10)
    fenced = fence + "json" + newline + response + newline + fence
    plan = parse_candidate_response(
        fenced,
        context=context,
        project=project,
        request_id="request-1",
    )
    return candidate_preview_project(plan, project=project)


def _snapshot_of(project: Project):
    return resolve_candidate_snapshot(
        tab_id="tab-a",
        session_id="session-tab-a",
        runtime_id="runtime-tab-a",
        runtime_generation=1,
        project=project,
        edit_version=_version(1),
    )


def test_a_task_needs_an_authorized_video_target() -> None:
    project = _project()
    owner = AiEditTaskOwner()
    owner.set_mode(AiAssistantMode.EDIT)
    # No scope: there is nothing to authorize, so no task is frozen.
    with pytest.raises(AiCandidateError) as no_scope:
        resolve_candidate_target(
            _snapshot(project), scope=AiAssetContextScope.NONE
        )
    assert no_scope.value.code is AiCandidateErrorCode.UNSUPPORTED_MEDIA
    # A selection that names no committed Asset is refused the same way.
    with pytest.raises(AiCandidateError) as empty_selection:
        resolve_candidate_target(
            _snapshot(project),
            scope=AiAssetContextScope.SELECTION,
            selected_asset_ids=("asset-missing",),
        )
    assert (
        empty_selection.value.code is AiCandidateErrorCode.UNAUTHORIZED_ASSET
    )
    assert owner.task is None
    assert owner.phase is AiEditTaskPhase.IDLE


def test_analysis_must_cover_exactly_the_authorized_assets() -> None:
    project = _project_with_unanalyzable_asset()
    target = _target(project)
    plan = _plan(project)
    # The music Asset has no video stream, so the plan can only describe two of
    # the three authorized Assets: it cannot be attached to this candidate.
    assert plan.authorized_asset_ids == ("asset-a", "asset-b")
    assert target.binding.authorized_asset_ids == (
        "asset-a",
        "asset-b",
        "asset-audio",
    )
    assert plan_matches_authorization(target, plan) is False
    assert plan_matches_authorization(target, None) is False
    owner = AiEditTaskOwner()
    with pytest.raises(ValueError):
        _begin(owner, project, target=target, visual_plan=plan)


def test_a_local_range_plan_is_not_a_task_authorization() -> None:
    project = _project()
    target = _target(project)
    plan = _plan(project)
    local = replace(
        plan,
        kind=AiVisualRequestKind.LOCAL_RANGE,
        analysis_range=TimeRange(Time.zero(), Time.seconds(1)),
        streams=(plan.streams[0],),
    )
    assert local.is_local is True
    assert plan_matches_authorization(target, local) is False
    owner = AiEditTaskOwner()
    with pytest.raises(ValueError):
        _begin(owner, project, target=target, visual_plan=local)
    # A whole-asset plan of exactly the authorized assets is accepted.
    task = _begin(owner, project, target=target, visual_plan=plan)
    assert task.visual_plan == plan


# -- steps -----------------------------------------------------------------


def test_one_confirmation_walks_analyze_generate_apply_and_applied() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=_plan(project))
    assert owner.confirm(task.task_id) is AiEditTaskStep.ANALYZE
    assert owner.phase is AiEditTaskPhase.ANALYZING
    assert owner.frames_succeeded(task.task_id) is AiEditTaskStep.GENERATE
    assert owner.phase is AiEditTaskPhase.GENERATING
    # A validated candidate continues into the confirmed write: the task never
    # rests on a review that would need a second confirmation.
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.phase is AiEditTaskPhase.APPLYING
    assert owner.in_flight is True
    assert owner.applied(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.APPLIED
    assert owner.in_flight is False


def test_metadata_only_task_goes_straight_to_generation() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=None)
    assert task.analyze_frames is False
    assert owner.confirm(task.task_id) is AiEditTaskStep.GENERATE
    assert owner.phase is AiEditTaskPhase.GENERATING
    # There is no frame step to skip into: the task never claims one.
    assert owner.frames_succeeded(task.task_id) is AiEditTaskStep.NONE


def test_a_failed_frame_step_never_continues_into_generation() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=_plan(project))
    owner.confirm(task.task_id)
    assert owner.frames_failed(
        task.task_id, AiVisualErrorCode.SAMPLING_FAILED.value, retryable=True
    )
    assert owner.phase is AiEditTaskPhase.FAILED
    assert owner.failure is not None
    assert owner.failure.stage is AiEditFailureStage.FRAMES
    assert owner.frames_succeeded(task.task_id) is AiEditTaskStep.NONE
    assert owner.phase is AiEditTaskPhase.FAILED
    # Retry repeats only the frozen frames step.
    assert owner.retry(task.task_id) is AiEditTaskStep.ANALYZE
    assert owner.phase is AiEditTaskPhase.ANALYZING


def test_a_failed_generation_keeps_the_analysis_and_retries_generation() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=_plan(project))
    owner.confirm(task.task_id)
    owner.frames_succeeded(task.task_id)
    assert owner.generation_failed(
        task.task_id,
        AiCandidateErrorCode.RESPONSE_UNREADABLE.value,
        retryable=True,
    )
    assert owner.phase is AiEditTaskPhase.FAILED
    assert owner.failure.stage is AiEditFailureStage.GENERATION
    assert owner.retry(task.task_id) is AiEditTaskStep.GENERATE
    assert owner.phase is AiEditTaskPhase.GENERATING
    # The frozen plan is untouched, so the next generation still carries it.
    assert owner.task is not None
    assert owner.task.visual_plan is not None


def test_a_stale_failure_is_not_retryable() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=_plan(project))
    owner.confirm(task.task_id)
    owner.frames_succeeded(task.task_id)
    owner.generation_failed(
        task.task_id, AiCandidateErrorCode.STALE.value, retryable=False
    )
    assert owner.retry_available is False
    with pytest.raises(AiEditTaskError):
        owner.retry(task.task_id)


# -- lifecycle -------------------------------------------------------------


def test_a_late_result_of_a_replaced_task_changes_nothing() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    first = _begin(owner, project, visual_plan=_plan(project))
    owner.confirm(first.task_id)
    second_owner_target = _target(project)
    # A second review may only start once nothing is in flight.
    with pytest.raises(AiEditTaskError) as busy:
        _begin(owner, project, target=second_owner_target, visual_plan=None)
    assert busy.value.code is AiEditTaskErrorCode.BUSY
    owner.cancel(first.task_id)
    second = _begin(owner, project, visual_plan=None)
    assert second.task_id != first.task_id
    with pytest.raises(AiEditTaskError):
        owner.frames_succeeded(first.task_id)
    with pytest.raises(AiEditTaskError):
        owner.generation_succeeded(first.task_id)
    assert owner.phase is AiEditTaskPhase.REVIEW
    assert owner.task is second


def test_cancel_withdraws_the_acceptance_right_of_every_step() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=_plan(project))
    owner.confirm(task.task_id)
    assert owner.cancel(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.CANCELLED
    assert owner.in_flight is False
    assert owner.frames_succeeded(task.task_id) is AiEditTaskStep.NONE
    # Cancelling twice is not a second event.
    assert owner.cancel(task.task_id) is False


def test_stale_marks_the_task_and_keeps_it_review_only() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=None)
    owner.confirm(task.task_id)
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.phase is AiEditTaskPhase.APPLYING
    assert owner.mark_stale() is True
    assert owner.phase is AiEditTaskPhase.STALE
    # A stale task can never claim to have been applied.
    assert owner.applied(task.task_id) is False
    assert owner.retry_available is False
    assert owner.phase is AiEditTaskPhase.STALE


def test_close_ends_the_task_and_refuses_every_late_step() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=None)
    owner.confirm(task.task_id)
    owner.close()
    assert owner.closed is True
    assert owner.task is None
    for call in (
        lambda: owner.generation_succeeded(task.task_id),
        lambda: owner.applied(task.task_id),
        lambda: owner.set_mode(AiAssistantMode.EDIT),
    ):
        with pytest.raises(AiEditTaskError) as refused:
            call()
        assert refused.value.code is AiEditTaskErrorCode.CLOSED
    # The closed task holds no acceptance right, so these report "nothing to
    # do" instead of raising: no late answer can revive it either way.
    assert owner.mark_stale() is False
    assert owner.cancel(task.task_id) is False


def test_an_evidence_only_commit_keeps_the_frozen_target_accepted() -> None:
    """A background media verification never ends a confirmed task."""

    from movix.core import Asset, MediaValidationRecord

    provisional = _project()
    asset = provisional.get_asset("asset-a")
    clone = provisional._clone_for_edit()
    clone._replace_asset(
        asset_id=asset.id,
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=(
                VideoStream(
                    "stream-a",
                    Time.seconds(20),
                    presentation_offset=_OFFSET,
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
                AudioStream("stream-a1", Time.seconds(20), 48_000),
            ),
            expected_media_baseline=video_baseline_for(
                duration=Time.seconds(20),
                presentation_offset=_OFFSET,
            ),
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            validation=MediaValidationRecord.pending(_EDIT_RATE),
        ),
    )
    owner = AiEditTaskOwner()
    task = _begin(owner, clone)
    # The verification completed: cadence, baseline and evidence level moved,
    # while every fact the task depends on is unchanged.
    assert owner.accepts_target(_target(_project())) is True
    # A real Stream fact changing still refuses the same target.
    moved = _project()
    editor = moved._clone_for_edit()
    source = moved.get_asset("asset-a")
    editor._replace_asset(
        asset_id=source.id,
        replacement=Asset(
            id=source.id,
            name=source.name,
            semantic_media_target=source.semantic_media_target,
            streams=(
                VideoStream(
                    "stream-a",
                    Time.seconds(20),
                    frame_rate=_EDIT_RATE,
                    presentation_offset=Time.seconds(2),
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
                AudioStream("stream-a1", Time.seconds(20), 48_000),
            ),
            expected_media_baseline=source.expected_media_baseline,
            confirmed_stream_ids=source.confirmed_stream_ids,
            metadata=source.metadata,
        ),
    )
    assert owner.accepts_target(_target(editor)) is False
    assert owner.phase is AiEditTaskPhase.REVIEW
    assert task.task_id == owner.task.task_id


def test_an_unconfirmed_stream_never_refuses_the_frozen_target() -> None:
    """The task freezes only the Streams a candidate could place."""

    from tests.app.test_ai_candidate_plan import _replace_asset

    def with_unconfirmed_audio(
        *,
        video_duration: Time = Time.seconds(20),
        unconfirmed: tuple[Time, int] = (Time.seconds(20), 48_000),
        extra: int = 0,
    ):
        extra_duration, extra_sample_rate = unconfirmed
        streams = [
            VideoStream(
                "stream-a",
                video_duration,
                frame_rate=_EDIT_RATE,
                presentation_offset=_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
            AudioStream("stream-unconfirmed", extra_duration, extra_sample_rate),
        ]
        for index in range(extra):
            streams.append(
                AudioStream(
                    f"stream-unconfirmed-{index}",
                    Time.seconds(2 + index),
                    44_100,
                )
            )
        return _replace_asset(
            _project(), asset_id="asset-a", streams=tuple(streams)
        )

    owner = AiEditTaskOwner()
    _begin(owner, with_unconfirmed_audio())
    # The unconfirmed Stream is re-observed with other facts and another one
    # appears: none of it is a fact this task depends on.
    assert (
        owner.accepts_target(
            _target(
                with_unconfirmed_audio(
                    unconfirmed=(Time.seconds(9), 44_100), extra=2
                )
            )
        )
        is True
    )
    assert owner.phase is AiEditTaskPhase.REVIEW
    # A confirmed Stream fact still refuses the same target.
    assert (
        owner.accepts_target(
            _target(with_unconfirmed_audio(video_duration=Time.seconds(19)))
        )
        is False
    )


def test_two_tabs_never_share_a_task_or_a_binding() -> None:
    project = _project()
    first = AiEditTaskOwner()
    second = AiEditTaskOwner()
    task = _begin(first, project, target=_target_tab(project, "tab-a"))
    other = _target_tab(project, "tab-b")
    assert first.accepts_target(task.target) is True
    assert first.accepts_target(other) is False
    assert second.accepts_target(task.target) is False
    assert second.task is None
    assert first.accepts_task(task.task_id) is True
    assert second.accepts_task(task.task_id) is False


def _target_tab(project: Project, tab_id: str) -> AiCandidateTarget:
    return resolve_candidate_target(
        _snapshot(project, tab_id=tab_id), scope=AiAssetContextScope.PROJECT
    )


def test_the_selection_is_frozen_before_generation() -> None:
    project = _project()
    owner = AiEditTaskOwner()
    only_a = resolve_candidate_target(
        _snapshot(project),
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-a",),
    )
    task = _begin(owner, project, target=only_a, scope=AiAssetContextScope.SELECTION, selected_asset_ids=("asset-a",))
    assert task.authorized_asset_ids == ("asset-a",)
    # A later selection change names no part of the frozen request.
    only_b = resolve_candidate_target(
        _snapshot(project),
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-b",),
    )
    assert owner.accepts_target(only_b) is False
    assert task.authorized_asset_ids == ("asset-a",)
    assert task.selected_asset_ids == ("asset-a",)


def test_a_failed_apply_is_not_retryable() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=None)
    owner.confirm(task.task_id)
    assert owner.apply_failed(task.task_id, "ai_candidate_stale") is False
    assert owner.phase is AiEditTaskPhase.GENERATING
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.apply_failed(task.task_id, "ai_candidate_stale") is True
    assert owner.phase is AiEditTaskPhase.FAILED
    assert owner.failure is not None
    assert owner.failure.stage is AiEditFailureStage.APPLY
    assert owner.retry_available is False


# -- frozen service target -------------------------------------------------


def _config(**kwargs) -> AiProviderConfig:
    values = {
        "provider": AiProviderKind.API_KEY,
        "auth_mode": AiAuthMode.API_KEY,
        "model": "gpt-test",
        "endpoint": _ENDPOINT,
        "vision_model": _VISION_MODEL,
    }
    values.update(kwargs)
    return AiProviderConfig(**values)


def test_the_service_target_is_frozen_from_a_validated_config() -> None:
    target = service_target_from_config(
        _config(
            endpoint="  https://api.example.com/v1/  ",
            model=" gpt-test ",
        )
    )
    # Normalization matches the saved configuration, so a cosmetic difference
    # is not reported as a change of destination.
    assert target == _service()
    assert target.provider == "api_key"
    with pytest.raises(AiProviderConfigError) as invalid:
        service_target_from_config(_config(endpoint=""))
    assert invalid.value.code is AiProviderConfigErrorCode.INVALID_ENDPOINT
    with pytest.raises(TypeError):
        service_target_from_config("not a config")


def test_a_changed_service_target_ends_the_confirmed_task() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=_plan(project))
    assert owner.phase is AiEditTaskPhase.REVIEW
    # The same destination is not a change.
    owner.require_service(task.task_id, _service())
    assert owner.phase is AiEditTaskPhase.REVIEW
    # A different endpoint stops the task before anything is sent.
    with pytest.raises(AiEditTaskError) as changed:
        owner.require_service(
            task.task_id, _service(endpoint="https://other.example.com/v1")
        )
    assert changed.value.code is AiEditTaskErrorCode.SERVICE_TARGET_CHANGED
    assert owner.phase is AiEditTaskPhase.TARGET_CHANGED
    # The stopped task can no longer be confirmed, advanced, retried or applied.
    with pytest.raises(AiEditTaskError):
        owner.confirm(task.task_id)
    assert owner.frames_succeeded(task.task_id) is AiEditTaskStep.NONE
    assert owner.failure is None
    assert owner.retry_available is False
    assert owner.applied(task.task_id) is False
    # A new review is the only way forward, and it freezes the new target.
    fresh = _begin(
        owner, project, service=_service(endpoint="https://other.example.com/v1")
    )
    assert fresh.task_id != task.task_id
    assert fresh.service.endpoint == "https://other.example.com/v1"


def test_a_changed_model_or_image_model_is_a_changed_destination() -> None:
    for changed in (
        {"model": "other-model"},
        {"vision_model": "other-vision"},
        {"provider": "fake"},
    ):
        owner = AiEditTaskOwner()
        project = _project()
        task = _begin(owner, project, visual_plan=None)
        with pytest.raises(AiEditTaskError):
            owner.require_service(task.task_id, _service(**changed))
        assert owner.phase is AiEditTaskPhase.TARGET_CHANGED


def test_an_unreadable_target_can_abandon_a_live_task() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    task = _begin(owner, project, visual_plan=None)
    assert owner.abandon_target_changed(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.TARGET_CHANGED
    # A settled task is not rewritten by a later settings change.
    assert owner.abandon_target_changed(task.task_id) is False
    # A cancelled task also stays cancelled.
    other = _begin(owner, project, visual_plan=None)
    owner.cancel(other.task_id)
    assert owner.abandon_target_changed(other.task_id) is False
    assert owner.phase is AiEditTaskPhase.CANCELLED


def test_a_plan_of_another_service_cannot_be_reviewed() -> None:
    project = _project()
    foreign = build_visual_sampling_plan(
        _snapshot(project),
        scope=AiAssetContextScope.PROJECT,
        vision_model="other-vision",
        endpoint="https://other.example.com/v1",
    )
    owner = AiEditTaskOwner()
    # The frozen plan and the frozen destination must agree.
    with pytest.raises(ValueError):
        _begin(owner, project, visual_plan=foreign)
    task = _begin(owner, project, visual_plan=None)
    with pytest.raises(AiEditTaskError) as refused:
        owner.update_review(
            requirements=_requirements(), visual_plan=foreign
        )
    assert refused.value.code is AiEditTaskErrorCode.SERVICE_TARGET_CHANGED
    # Nothing changed on the frozen task.
    assert owner.task is task
    assert owner.phase is AiEditTaskPhase.REVIEW


# -- the two closed candidate formats --------------------------------------


def _incremental_target(project: Project, *, tab_id: str = "tab-a"):
    from movix.app._ai_incremental_candidate import (
        resolve_incremental_target,
    )

    return resolve_incremental_target(
        _snapshot(project, tab_id=tab_id),
        scope=AiAssetContextScope.PROJECT,
    )


def test_a_non_empty_sequence_freezes_the_incremental_format() -> None:
    project = _filled_project()
    target = _incremental_target(project)
    owner = AiEditTaskOwner()
    task = _begin(
        owner,
        project,
        kind=AiCandidateKind.TIMELINE_EDIT,
        target=target,
    )
    # The task keeps exactly the format the review named, so the request and
    # the parsed candidate can never belong to the other closed format.
    assert task.kind is AiCandidateKind.TIMELINE_EDIT
    assert task.target is target
    assert task.authorized_asset_ids == ("asset-a", "asset-b")
    assert task.identity == target.binding.identity
    assert owner.confirm(task.task_id) is AiEditTaskStep.GENERATE
    assert owner.phase is AiEditTaskPhase.GENERATING
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.applied(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.APPLIED


def test_the_format_and_the_target_must_agree() -> None:
    project = _filled_project()
    empty = _project()
    owner = AiEditTaskOwner()
    with pytest.raises(TypeError):
        _begin(
            owner,
            empty,
            kind=AiCandidateKind.TIMELINE_EDIT,
            target=_target(empty),
        )
    with pytest.raises(TypeError):
        _begin(
            owner,
            project,
            kind=AiCandidateKind.ROUGH_CUT,
            target=_incremental_target(project),
        )
    assert owner.task is None
    assert owner.phase is AiEditTaskPhase.IDLE


def test_an_incremental_task_never_accepts_another_tab_target() -> None:
    project = _filled_project()
    owner = AiEditTaskOwner()
    task = _begin(
        owner,
        project,
        kind=AiCandidateKind.TIMELINE_EDIT,
        target=_incremental_target(project, tab_id="tab-a"),
    )
    assert owner.accepts_target(task.target) is True
    assert owner.accepts_target(
        _incremental_target(project, tab_id="tab-b")
    ) is False
    with pytest.raises(TypeError):
        owner.accepts_target("not a target")


def test_the_incremental_format_attaches_only_its_own_analysis() -> None:
    project = _filled_project()
    target = _incremental_target(project)
    plan = build_visual_sampling_plan(
        _snapshot(project),
        scope=AiAssetContextScope.PROJECT,
        vision_model=_VISION_MODEL,
        endpoint=_ENDPOINT,
    )
    # The analysis plan describes the same authorized Assets, so the same
    # review can attach it to either frozen target of that authorization.
    assert plan_matches_authorization(target, plan) is True
    assert plan_matches_authorization(target, None) is False
    with pytest.raises(TypeError):
        plan_matches_authorization("not a target", plan)
