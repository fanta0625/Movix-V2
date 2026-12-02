"""Voice-over fine cut: task steps, evidence freezing and cut validation.

The take and the transcript come from the local voice-over evidence module, so
these tests pin the whole local chain: the task cannot generate before its
evidence step ran, evidence of another take changes nothing, and a candidate
whose boundary falls inside an utterance is refused instead of clipping a word.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    AiCandidateError,
    AiCandidateErrorCode as _CandidateCode,
    AiCandidateKind,
    AiCandidateErrorCode,
    build_candidate_request_context,
    parse_candidate_response,
    resolve_candidate_snapshot,
    resolve_candidate_target,
    review_candidate,
)
from movix.app._ai_edit_task import (
    AiEditAudioPolicy,
    AiEditFailureStage,
    AiEditServiceTarget,
    AiEditTaskError,
    AiEditTaskErrorCode,
    AiEditTaskPhase,
    AiEditTaskRequirements,
    AiEditTaskStep,
    AiEditTaskOwner,
)
from movix.app._ai_voiceover import (
    AiSpeechEvidence,
    AiTranscriptSelection,
    AiVoiceoverError,
    AiVoiceoverErrorCode,
    _align_boundary,
    build_speech_evidence,
    resolve_voiceover_asset,
)
from movix.editing import ProjectEditVersion
from movix.core import (
    ContainerStreamBinding,
    StreamKind,
    Time,
    VideoStream,
)
from tests.app.test_ai_voiceover import (  # noqa: F401
    EDIT_RATE,
    TRANSCRIPT,
    _evidence,
    _project,
    take,
)

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)

_SERVICE = AiEditServiceTarget(
    provider="api_key",
    endpoint="https://api.example.com/v1",
    model="gpt-test",
    vision_model="",
)


def _selection() -> AiTranscriptSelection:
    return AiTranscriptSelection(path="take.srt", name="take.srt")


def _requirements() -> AiEditTaskRequirements:
    return AiEditTaskRequirements(
        target_seconds=Time.seconds("4.5"),
        audio=AiEditAudioPolicy.ORIGINAL,
        transcript=_selection(),
    )


def _version(project) -> ProjectEditVersion:
    return ProjectEditVersion(
        "session-1",
        project.id,
        project.sequence.id,
        project.timeline.id,
        0,
    )


def _snapshot(path: Path):
    project = _project(path)
    return resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project,
        edit_version=_version(project),
    )


def _begin(path: Path):
    snapshot = _snapshot(path)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
    )
    voiceover = resolve_voiceover_asset(target.project, "asset-take")
    owner = AiEditTaskOwner()
    task = owner.begin(
        kind=AiCandidateKind.ROUGH_CUT,
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
        request_text="Cut this take to the conclusion.",
        requirements=_requirements(),
        service=_SERVICE,
        visual_plan=None,
        voiceover=voiceover,
    )
    return owner, task, target


def test_the_task_reads_the_transcript_before_it_generates(
    take: Path,
) -> None:
    owner, task, _target = _begin(take)

    assert owner.phase is AiEditTaskPhase.REVIEW
    assert owner.confirm(task.task_id) is AiEditTaskStep.TRANSCRIBE
    assert owner.phase is AiEditTaskPhase.TRANSCRIBING
    assert owner.task is not None and owner.task.speech is None
    # A generation step is impossible before the evidence exists.
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.NONE


def test_accepted_evidence_advances_to_generation(take: Path) -> None:
    owner, task, _target = _begin(take)
    owner.confirm(task.task_id)
    _asset, evidence = _evidence(take)

    step = owner.speech_succeeded(task.task_id, evidence)

    assert step is AiEditTaskStep.GENERATE
    assert owner.phase is AiEditTaskPhase.GENERATING
    assert owner.task is not None
    assert owner.task.speech == evidence


def test_evidence_of_another_take_is_ignored(take: Path) -> None:
    owner, task, _target = _begin(take)
    owner.confirm(task.task_id)
    _asset, evidence = _evidence(take)
    foreign = AiSpeechEvidence(
        asset=type(evidence.asset)(
            asset_id="asset-take",
            display_name="口播",
            video_stream_id=evidence.asset.video_stream_id,
            audio_stream_id="stream-other",
            duration=evidence.asset.duration,
            analysis_request=evidence.asset.analysis_request,
        ),
        cues=evidence.cues,
        analysis=evidence.analysis,
        transcript_name=evidence.transcript_name,
        transcript_digest=evidence.transcript_digest,
    )

    assert owner.speech_succeeded(task.task_id, foreign) is AiEditTaskStep.NONE
    assert owner.phase is AiEditTaskPhase.TRANSCRIBING
    assert owner.task is not None and owner.task.speech is None


def test_a_failed_transcript_step_is_retried_with_the_same_selection(
    take: Path,
) -> None:
    owner, task, _target = _begin(take)
    owner.confirm(task.task_id)

    assert owner.speech_failed(
        task.task_id,
        AiVoiceoverErrorCode.TRANSCRIPT_UNREADABLE.value,
    )
    assert owner.phase is AiEditTaskPhase.FAILED
    assert owner.failure is not None
    assert owner.failure.stage is AiEditFailureStage.SPEECH
    assert owner.failure.retryable is True
    assert owner.retry(task.task_id) is AiEditTaskStep.TRANSCRIBE
    assert owner.task is not None
    assert owner.task.requirements.transcript == _selection()


def test_a_cancelled_evidence_step_cannot_be_advanced(take: Path) -> None:
    owner, task, _target = _begin(take)
    owner.confirm(task.task_id)
    owner.cancel(task.task_id)
    _asset, evidence = _evidence(take)

    assert owner.speech_succeeded(task.task_id, evidence) is AiEditTaskStep.NONE
    assert owner.phase is AiEditTaskPhase.CANCELLED


def test_a_transcript_selection_without_a_take_is_refused(take: Path) -> None:
    snapshot = _snapshot(take)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
    )
    owner = AiEditTaskOwner()

    with pytest.raises(ValueError):
        owner.begin(
            kind=AiCandidateKind.ROUGH_CUT,
            target=target,
            scope=AiAssetContextScope.SELECTION,
            selected_asset_ids=("asset-take",),
            request_text="Cut this take.",
            requirements=_requirements(),
            service=_SERVICE,
            visual_plan=None,
        )


def _plan_document(*, out_seconds: str) -> str:
    document = {
        "schema": "movix.ai.rough-cut.v1",
        "segments": [
            {
                "asset_id": "asset-take",
                "stream_id": "stream-v",
                "source_in_seconds": "0",
                "source_out_seconds": out_seconds,
                "audio": "original",
                "note": "keeps the conclusion",
            }
        ],
        "assumptions": [],
        "unsupported": [],
    }
    return "Here it is." + chr(10) * 2 + "```json" + chr(10) + json.dumps(
        document
    ) + chr(10) + "```"


def test_the_request_carries_the_measured_evidence(take: Path) -> None:
    asset, evidence = _evidence(take)
    snapshot = _snapshot(take)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
    )

    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
        speech=evidence,
    )

    assert context.speech == evidence
    assert "voiceover-evidence.v1" in context.prompt
    assert "结论先说" in context.prompt
    assert '"pauses_seconds"' in context.prompt
    assert asset.asset_id in context.prompt
    # The local media path never enters the request.
    assert "take.wav" not in context.prompt


def test_a_pause_aligned_cut_is_accepted_as_claimed(take: Path) -> None:
    _asset, evidence = _evidence(take)
    snapshot = _snapshot(take)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
    )
    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
        speech=evidence,
    )

    plan = parse_candidate_response(
        _plan_document(out_seconds="4.2"),
        context=context,
        project=target.project,
        request_id="request-1",
    )

    segment = plan.segments[0]
    assert segment.source_range.end == Time(21, 5)
    assert segment.cut_adjustments == ()
    assert any("结论" in line for line in segment.kept_transcript)
    assert plan.speech == evidence
    review = review_candidate(plan)
    assert review.speech_transcript_name == "take.srt"
    assert review.speech_pause_count == evidence.pause_count
    assert review.segments[0].kept_transcript


def test_a_cut_inside_a_sentence_is_refused(take: Path) -> None:
    _asset, evidence = _evidence(take)
    snapshot = _snapshot(take)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
    )
    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
        speech=evidence,
    )

    with pytest.raises(AiCandidateError) as error:
        parse_candidate_response(
            _plan_document(out_seconds="1.92"),
            context=context,
            project=target.project,
            request_id="request-2",
        )
    assert error.value.code is AiCandidateErrorCode.CUT_NOT_ON_PAUSE
    assert error.value.segment_index == 0


def test_a_near_miss_is_moved_into_the_pause_and_reported(take: Path) -> None:
    _asset, evidence = _evidence(take)
    snapshot = _snapshot(take)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
    )
    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
        speech=evidence,
    )

    plan = parse_candidate_response(
        _plan_document(out_seconds="4.24"),
        context=context,
        project=target.project,
        request_id="request-3",
    )

    segment = plan.segments[0]
    assert segment.source_range.end == Time(21, 5)
    assert len(segment.cut_adjustments) == 1
    assert "measured pause" in segment.cut_adjustments[0]
    assert any("segment 1" in warning for warning in plan.warnings)
    review = review_candidate(plan)
    assert review.segments[0].cut_adjustments == segment.cut_adjustments


def test_evidence_of_an_unauthorized_asset_is_refused(take: Path) -> None:
    _asset, evidence = _evidence(take)
    project = _project(take)
    project.add_asset(
        asset_id="asset-other",
        name="other.wav",
        semantic_media_target=_project(take).assets[0].semantic_media_target,
        streams=(
            VideoStream(
                "stream-other",
                Time.seconds("5.5"),
                frame_rate=EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-other",),
    )
    snapshot = resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project,
        edit_version=_version(project),
    )
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-other",),
    )

    with pytest.raises(AiCandidateError) as error:
        build_candidate_request_context(
            target=target,
            scope=AiAssetContextScope.SELECTION,
            selected_asset_ids=("asset-other",),
            speech=evidence,
        )
    assert error.value.code is AiCandidateErrorCode.UNAUTHORIZED_ASSET


def test_alignment_never_claims_a_pause_that_is_not_measured(
    take: Path,
) -> None:
    _asset, evidence = _evidence(take)

    time, basis = _align_boundary(
        Time.seconds("1.8"),
        evidence.analysis,
        EDIT_RATE,
        is_start=False,
    )

    assert basis == "utterance"
    assert time == Time.seconds("1.8")


def _generated_voiceover_task(path: Path):
    """A voice-over task that already ran its evidence and generation."""

    owner, task, _target = _begin(path)
    owner.confirm(task.task_id)
    _asset, evidence = _evidence(path)
    assert owner.speech_succeeded(task.task_id, evidence) is (
        AiEditTaskStep.GENERATE
    )
    return owner, task


def test_a_voiceover_candidate_rests_on_the_preview(take: Path) -> None:
    """The cut is presented, not written: the step is the user's own Apply."""

    owner, task = _generated_voiceover_task(take)
    assert owner.task is not None
    assert owner.task.preview_before_apply is True

    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.NONE
    assert owner.phase is AiEditTaskPhase.PREVIEW
    # No automatic Apply was named, and the task still owns its candidacy.
    assert owner.in_flight is True
    assert owner.retry_available is False


def test_an_explicit_apply_settles_the_previewed_task(take: Path) -> None:
    owner, task = _generated_voiceover_task(take)
    owner.generation_succeeded(task.task_id)

    assert owner.applied(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.APPLIED


def test_a_previewing_task_can_be_cancelled_without_a_write(take: Path) -> None:
    owner, task = _generated_voiceover_task(take)
    owner.generation_succeeded(task.task_id)

    assert owner.cancel(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.CANCELLED
    assert owner.applied(task.task_id) is False
    assert owner.phase is AiEditTaskPhase.CANCELLED


def test_a_previewing_task_blocks_a_second_request(take: Path) -> None:
    owner, task = _generated_voiceover_task(take)
    owner.generation_succeeded(task.task_id)

    with pytest.raises(AiEditTaskError) as error:
        owner.begin(
            kind=AiCandidateKind.ROUGH_CUT,
            target=task.target,
            scope=AiAssetContextScope.SELECTION,
            selected_asset_ids=("asset-take",),
            request_text="Another cut.",
            requirements=_requirements(),
            service=_SERVICE,
            visual_plan=None,
            voiceover=task.voiceover,
        )
    assert error.value.code is AiEditTaskErrorCode.BUSY


def test_a_previewing_task_ends_stale_when_the_project_moves(
    take: Path,
) -> None:
    owner, task = _generated_voiceover_task(take)
    owner.generation_succeeded(task.task_id)

    assert owner.mark_stale(task.task_id) is True
    assert owner.phase is AiEditTaskPhase.STALE
    assert owner.applied(task.task_id) is False
    assert owner.phase is AiEditTaskPhase.STALE


def test_a_refused_preview_apply_is_a_typed_failure(take: Path) -> None:
    owner, task = _generated_voiceover_task(take)
    owner.generation_succeeded(task.task_id)

    assert owner.apply_failed(
        task.task_id, _CandidateCode.STALE.value
    )
    assert owner.phase is AiEditTaskPhase.FAILED
    assert owner.failure is not None
    assert owner.failure.stage is AiEditFailureStage.APPLY
    assert owner.failure.retryable is False


def test_only_a_voiceover_task_previews_before_writing(take: Path) -> None:
    snapshot = _snapshot(take)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
    )
    owner = AiEditTaskOwner()
    task = owner.begin(
        kind=AiCandidateKind.ROUGH_CUT,
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-take",),
        request_text="Cut this take.",
        requirements=AiEditTaskRequirements(),
        service=_SERVICE,
        visual_plan=None,
    )

    assert task.preview_before_apply is False
    assert owner.confirm(task.task_id) is AiEditTaskStep.GENERATE
    assert owner.generation_succeeded(task.task_id) is AiEditTaskStep.APPLY
    assert owner.phase is AiEditTaskPhase.APPLYING
