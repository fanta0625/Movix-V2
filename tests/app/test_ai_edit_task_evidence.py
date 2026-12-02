"""Edit-task ordering of the bounded evidence follow-up and candidate revision.

This file pins only the task owner's share: which step follows a follow-up
answer, that a budget end is a typed incomplete result, that a revision is
capped, and that a cancelled or stale task never advances again. The protocol,
budgets and ledger are covered by ``test_ai_evidence_followup``.
"""

from __future__ import annotations

import json

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    AiCandidateKind,
    AiEvidenceSupplement,
)
from movix.app._ai_edit_task import (
    AiEditAudioPolicy,
    AiEditFailureStage,
    AiEditServiceTarget,
    AiEditTaskError,
    AiEditTaskOwner,
    AiEditTaskPhase,
    AiEditTaskRequirements,
    AiEditTaskStep,
)
from movix.app._ai_evidence_followup import (
    MAX_CANDIDATE_REVISIONS,
    AiCandidateRevision,
    AiRevisionReason,
)
from movix.app._ai_voiceover import (
    AiSpeechEvidence,
    AiTranscriptCue,
    AiTranscriptInput,
    AiTranscriptSource,
    AiVoiceoverAsset,
    srt_transcript_selection,
)
from movix.core import (
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media._speech_evidence import (
    SPEECH_OUTPUT_SPEC,
    SpeechAnalysisRequest,
    SpeechEvidenceAnalysis,
)
from tests.app.test_ai_edit_task import _begin, _project, _service, _target

_TAKE_SECONDS = Time.seconds("5.5")


def _confirmed_owner() -> tuple[AiEditTaskOwner, str]:
    owner = AiEditTaskOwner()
    task = _begin(owner, _project())
    assert owner.confirm(task.task_id) is AiEditTaskStep.GENERATE
    return owner, task.task_id


def _supplement(task_id: str, *, round_index: int = 1) -> AiEvidenceSupplement:
    return AiEvidenceSupplement(
        task_id=task_id,
        round_index=round_index,
        payload_json=json.dumps(
            {
                "schema": "movix.ai.evidence-followup.v1",
                "rounds_used": round_index,
            }
        ),
        instructions="\nFollow-up rules.\n",
    )


def test_an_evidence_answer_opens_one_round_then_generates_again() -> None:
    owner, task_id = _confirmed_owner()
    assert owner.evidence_requested(task_id) is AiEditTaskStep.EVIDENCE
    assert owner.phase is AiEditTaskPhase.EVIDENCE
    assert owner.in_flight is True
    supplement = _supplement(task_id)
    assert owner.evidence_succeeded(task_id, supplement) is (
        AiEditTaskStep.GENERATE
    )
    assert owner.phase is AiEditTaskPhase.GENERATING
    task = owner.task
    assert task is not None and task.evidence is supplement
    assert owner.generation_succeeded(task_id) is AiEditTaskStep.APPLY
    assert owner.task is not None and owner.task.evidence is None


def test_an_evidence_round_cannot_open_outside_generation() -> None:
    owner, task_id = _confirmed_owner()
    assert owner.evidence_requested(task_id) is AiEditTaskStep.EVIDENCE
    assert owner.evidence_requested(task_id) is AiEditTaskStep.NONE
    assert owner.phase is AiEditTaskPhase.EVIDENCE


def test_a_failed_or_exhausted_evidence_step_is_typed_and_stops_generation() -> None:
    owner, task_id = _confirmed_owner()
    owner.evidence_requested(task_id)
    assert owner.evidence_failed(
        task_id, "ai_evidence_unknown_field", retryable=True
    )
    assert owner.phase is AiEditTaskPhase.FAILED
    failure = owner.failure
    assert failure is not None
    assert failure.stage is AiEditFailureStage.EVIDENCE
    assert owner.retry_available is True
    # Retry repeats the generation request, not the protocol answer.
    assert owner.retry(task_id) is AiEditTaskStep.GENERATE

    other, other_id = _confirmed_owner()
    other.evidence_requested(other_id)
    assert other.evidence_incomplete(other_id, "ai_evidence_budget_exhausted")
    assert other.phase is AiEditTaskPhase.BUDGET_EXHAUSTED
    assert other.retry_available is False
    assert other.failure is not None
    assert other.failure.code == "ai_evidence_budget_exhausted"


def test_a_cancelled_or_stale_task_never_finishes_a_round() -> None:
    owner, task_id = _confirmed_owner()
    owner.evidence_requested(task_id)
    assert owner.cancel(task_id) is True
    assert owner.evidence_succeeded(task_id, _supplement(task_id)) is (
        AiEditTaskStep.NONE
    )
    assert owner.phase is AiEditTaskPhase.CANCELLED
    assert (
        owner.evidence_incomplete(task_id, "ai_evidence_budget_exhausted")
        is False
    )

    stale, stale_id = _confirmed_owner()
    stale.evidence_requested(stale_id)
    assert stale.mark_stale(stale_id) is True
    assert stale.evidence_succeeded(stale_id, _supplement(stale_id)) is (
        AiEditTaskStep.NONE
    )
    assert stale.phase is AiEditTaskPhase.STALE


def test_bytes_of_another_task_cannot_be_frozen_into_this_one() -> None:
    owner, task_id = _confirmed_owner()
    with pytest.raises(TypeError):
        owner.evidence_succeeded(task_id, "not-a-supplement")  # type: ignore[arg-type]


def _voiceover_task() -> tuple[AiEditTaskOwner, str]:
    project = _project()
    target = _target(project)
    owner = AiEditTaskOwner()
    task = owner.begin(
        kind=AiCandidateKind.ROUGH_CUT,
        target=target,
        scope=AiAssetContextScope.PROJECT,
        selected_asset_ids=(),
        request_text="Cut this take to the conclusion.",
        requirements=AiEditTaskRequirements(
            target_seconds=Time.seconds("4.2"),
            audio=AiEditAudioPolicy.ORIGINAL,
            transcript=srt_transcript_selection("take.srt"),
        ),
        service=_service(vision_model=""),
        visual_plan=None,
        voiceover=_voiceover_asset(),
    )
    assert owner.confirm(task.task_id) is AiEditTaskStep.TRANSCRIBE
    assert owner.speech_succeeded(task.task_id, _speech_evidence()) is (
        AiEditTaskStep.GENERATE
    )
    return owner, task.task_id


def _voiceover_asset() -> AiVoiceoverAsset:
    return AiVoiceoverAsset(
        asset_id="asset-a",
        display_name="Camera A",
        video_stream_id="stream-a",
        audio_stream_id="stream-a1",
        duration=_TAKE_SECONDS,
        analysis_request=SpeechAnalysisRequest(
            media_path="take.mp4",
            binding=ContainerStreamBinding(1, StreamKind.AUDIO),
            physical_first_presentation_time=Time.zero(),
            source_sample_rate=16_000,
            source_range=TimeRange(Time.zero(), _TAKE_SECONDS),
            output_spec=SPEECH_OUTPUT_SPEC,
        ),
    )


def _speech_evidence() -> AiSpeechEvidence:
    return AiSpeechEvidence(
        asset=_voiceover_asset(),
        cues=(
            AiTranscriptCue(
                index=1,
                source_range=TimeRange(Time.zero(), Time.seconds("2")),
                text="the conclusion",
                start_basis="media_edge",
                end_basis="pause",
            ),
        ),
        analysis=SpeechEvidenceAnalysis(
            analyzed_range=TimeRange(Time.zero(), _TAKE_SECONDS),
            speech=(TimeRange(Time.zero(), Time.seconds("2")),),
            pauses=(
                TimeRange(Time.seconds("2"), Time.seconds("1")),
                TimeRange(Time.seconds("3.5"), Time.seconds("2")),
            ),
            hop=Time(1, 50),
            threshold_dbfs=-42.0,
            noise_floor_dbfs=-70.0,
        ),
        transcript=AiTranscriptInput(
            source=AiTranscriptSource.SRT_FILE,
            label="take.srt",
            cues=(
                (TimeRange.from_start_end(Time.zero(), Time(1, 1)), "line"),
            ),
            digest="digest",
        ),
    )


def _revision(index: int) -> AiCandidateRevision:
    return AiCandidateRevision(
        revision_index=index,
        reasons=(AiRevisionReason.CUT_MID_SENTENCE,),
        note="",
        candidate_id="ai-candidate-1",
        segments=(
            ("asset-a", TimeRange(Time.zero(), Time.seconds("4.2"))),
        ),
    )


def test_preview_revision_is_capped_and_the_preview_still_applies() -> None:
    owner, task_id = _voiceover_task()
    assert owner.generation_succeeded(task_id) is AiEditTaskStep.NONE
    assert owner.phase is AiEditTaskPhase.PREVIEW

    for index in range(1, MAX_CANDIDATE_REVISIONS + 1):
        assert owner.revision_requested(task_id, _revision(index)) is (
            AiEditTaskStep.GENERATE
        )
        assert owner.phase is AiEditTaskPhase.GENERATING
        assert owner.task is not None
        assert owner.task.revision is not None
        assert owner.generation_succeeded(task_id) is AiEditTaskStep.NONE
        assert owner.phase is AiEditTaskPhase.PREVIEW
        # A presented candidate no longer carries the request that made it.
        assert owner.task is not None and owner.task.revision is None

    # The cap is owned by the evidence session, not by the task: a third
    # revision request is refused there and the preview stays applicable.
    from movix.app._ai_evidence_followup import (
        AiEvidenceFollowupError,
        AiEvidenceFollowupOwner,
    )

    session = AiEvidenceFollowupOwner()
    session._revisions = MAX_CANDIDATE_REVISIONS  # noqa: SLF001 - cap probe
    with pytest.raises(AiEvidenceFollowupError):
        session.begin_revision(
            candidate_id="ai-candidate-1",
            segments=(("asset-a", "0", "4.2"),),
            reasons=(AiRevisionReason.PAUSE_TOO_SHORT,),
            note="",
        )
    assert owner.applied(task_id) is True
    assert owner.phase is AiEditTaskPhase.APPLIED


def test_only_a_previewed_candidate_may_be_revised() -> None:
    owner, task_id = _confirmed_owner()
    with pytest.raises(AiEditTaskError):
        owner.revision_requested(task_id, _revision(1))
    assert owner.phase is AiEditTaskPhase.GENERATING
