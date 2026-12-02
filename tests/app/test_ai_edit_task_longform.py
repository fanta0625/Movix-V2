"""Edit-task phases for the confirmed long-form scan and closer look.

The task owner only names the next step; the media, provider, candidate and
editing owners stay where they are. These tests pin the new step order, that a
failed batch can be retried without re-running successful batches, and that a
withdrawn or budget-exhausted task can never advance to a write.
"""

from __future__ import annotations

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import AiCandidateKind
from movix.app._ai_edit_task import (
    AiEditFailureStage,
    AiEditServiceTarget,
    AiEditTaskError,
    AiEditTaskOwner,
    AiEditTaskPhase,
    AiEditTaskRequirements,
    AiEditTaskStep,
    compose_edit_request_text,
)
from movix.app._ai_longform import (
    AiLongformBudget,
    build_longform_plan,
)
from tests.app.test_ai_edit_task import (
    _project,
    _snapshot,
    _target,
)

_ENDPOINT = "https://gateway.example/v1"
_MODEL = "vision-test"


def _service() -> AiEditServiceTarget:
    return AiEditServiceTarget(
        provider="deepseek",
        endpoint=_ENDPOINT,
        model="text-test",
        vision_model=_MODEL,
    )


def _begin(owner: AiEditTaskOwner) -> object:
    project = _project()
    target = _target(project)
    plan = build_longform_plan(
        _snapshot(project),
        scope=AiAssetContextScope.PROJECT,
        selected_asset_ids=target.binding.authorized_asset_ids,
        vision_model=_MODEL,
        endpoint=_ENDPOINT,
        request_text=compose_edit_request_text(
            "Make a 60 second highlight reel.", AiEditTaskRequirements()
        ),
        budget=AiLongformBudget(max_coarse_images=6),
    )
    return owner.begin(
        kind=AiCandidateKind.ROUGH_CUT,
        target=target,
        scope=AiAssetContextScope.PROJECT,
        selected_asset_ids=target.binding.authorized_asset_ids,
        request_text="Make a 60 second highlight reel.",
        requirements=AiEditTaskRequirements(),
        service=_service(),
        visual_plan=None,
        longform_plan=plan,
    )


def test_confirmed_task_walks_scan_inspect_generate_apply() -> None:
    owner = AiEditTaskOwner()
    task = _begin(owner)
    assert owner.confirm(task.task_id) is AiEditTaskStep.SCAN
    assert owner.phase is AiEditTaskPhase.SCANNING
    assert owner.scan_succeeded(task.task_id, needs_inspection=True) is (
        AiEditTaskStep.INSPECT
    )
    assert owner.phase is AiEditTaskPhase.INSPECTING
    assert owner.inspection_succeeded(task.task_id) is AiEditTaskStep.GENERATE
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.applied(task.task_id)
    assert owner.phase is AiEditTaskPhase.APPLIED
    assert not owner.cancel(task.task_id)


def test_failed_batches_retry_only_their_own_step() -> None:
    owner = AiEditTaskOwner()
    task = _begin(owner)
    owner.confirm(task.task_id)
    assert owner.scan_failed(task.task_id, "provider", retryable=True)
    assert owner.failure.stage is AiEditFailureStage.COARSE
    assert owner.retry(task.task_id) is AiEditTaskStep.SCAN
    assert owner.scan_succeeded(task.task_id, needs_inspection=True) is (
        AiEditTaskStep.INSPECT
    )
    assert owner.inspection_failed(task.task_id, "parse", retryable=True)
    assert owner.failure.stage is AiEditFailureStage.DETAIL
    assert owner.retry(task.task_id) is AiEditTaskStep.INSPECT
    assert owner.inspection_succeeded(task.task_id) is AiEditTaskStep.GENERATE


def test_budget_stop_cancel_and_late_ids_never_advance() -> None:
    owner = AiEditTaskOwner()
    task = _begin(owner)
    owner.confirm(task.task_id)
    assert owner.budget_exhausted(task.task_id, "ai_longform_budget_exceeded")
    assert owner.phase is AiEditTaskPhase.BUDGET_EXHAUSTED
    assert owner.failure.stage is AiEditFailureStage.COARSE
    assert not owner.retry_available
    assert owner.scan_succeeded(task.task_id, needs_inspection=True) is (
        AiEditTaskStep.NONE
    )
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.NONE

    another = _begin(owner)
    owner.confirm(another.task_id)
    assert owner.cancel(task.task_id) is False
    assert owner.cancel(another.task_id)
    assert owner.scan_succeeded(another.task_id, needs_inspection=True) is (
        AiEditTaskStep.NONE
    )
    assert owner.phase is AiEditTaskPhase.CANCELLED
    assert owner.generation_succeeded(another.task_id) is AiEditTaskStep.NONE


def test_longform_plan_must_belong_to_the_frozen_authorization() -> None:
    owner = AiEditTaskOwner()
    project = _project()
    target = _target(project)
    plan = build_longform_plan(
        _snapshot(project, revision=7),
        scope=AiAssetContextScope.PROJECT,
        selected_asset_ids=target.binding.authorized_asset_ids,
        vision_model=_MODEL,
        endpoint=_ENDPOINT,
        request_text="Make a highlight reel.",
    )
    with pytest.raises(ValueError):
        owner.begin(
            kind=AiCandidateKind.ROUGH_CUT,
            target=target,
            scope=AiAssetContextScope.PROJECT,
            selected_asset_ids=target.binding.authorized_asset_ids,
            request_text="Make a highlight reel.",
            requirements=AiEditTaskRequirements(),
            service=_service(),
            visual_plan=None,
            longform_plan=plan,
        )
