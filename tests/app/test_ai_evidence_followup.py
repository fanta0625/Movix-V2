"""The restricted, enumerated evidence follow-up of one confirmed task.

Only the three local read-only actions may be requested, only inside the frozen
authorization, only within the small round/request/frame/range/text budget, and
only by a session whose task is still live. Everything here is pure Python: no
widget, no provider, no decode and no Project write.
"""

from __future__ import annotations

import json

import pytest

from movix.app._ai_candidate_plan import AiCandidateIdentity, AiEvidenceSupplement
from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_evidence_followup import (
    CANDIDATE_REVISION_SCHEMA,
    EVIDENCE_FOLLOWUP_SCHEMA,
    MAX_EVIDENCE_ROUNDS,
    MAX_EVIDENCE_TEXT_CHARACTERS,
    AiCandidateRevision,
    AiEvidenceBinding,
    AiEvidenceCategory,
    AiEvidenceDelivery,
    AiEvidenceFollowupError,
    AiEvidenceFollowupErrorCode,
    AiEvidenceFollowupOwner,
    AiEvidenceIncompleteCode,
    AiEvidenceLimits,
    AiEvidenceRequestKind,
    AiEvidenceService,
    AiEvidenceStream,
    AiRevisionReason,
    evidence_supplement,
    parse_followup_answer,
    revision_payload,
    revision_supplement,
)
from movix.app._ai_voiceover import (
    pause_detail_payload,
    transcript_window_payload,
)
from movix.core import FrameRate, Time, TimeRange
from movix.editing import ProjectEditVersion

_EDIT_RATE = FrameRate(25, 1)
_SERVICE = AiEvidenceService(
    provider="deepseek",
    endpoint="https://api.deepseek.com",
    model="deepseek-chat",
    vision_model="",
)


def _identity() -> AiCandidateIdentity:
    return AiCandidateIdentity(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        edit_version=ProjectEditVersion(
            session_id="session-1",
            project_id="project-1",
            sequence_id="sequence-1",
            graph_id="timeline-1",
            project_revision=0,
        ),
    )


def _binding(
    *,
    categories: frozenset[AiEvidenceCategory] = frozenset(
        {AiEvidenceCategory.TRANSCRIPT, AiEvidenceCategory.PAUSE}
    ),
    grantable: frozenset[AiEvidenceCategory] = frozenset(),
    limits: AiEvidenceLimits | None = None,
    service: AiEvidenceService = _SERVICE,
    source_range: TimeRange | None = None,
    transcript_available: bool = True,
    media_token: str = "media-token-1",
) -> AiEvidenceBinding:
    return AiEvidenceBinding(
        task_id="ai-edit-task-1",
        identity=_identity(),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
        edit_rate=_EDIT_RATE,
        streams=(
            AiEvidenceStream(
                asset_id="asset-1",
                video_stream_id="stream-v",
                audio_stream_id="stream-a",
                source_range=source_range
                or TimeRange(Time.zero(), Time.seconds("5.5")),
                media_token=media_token,
                transcript_available=transcript_available,
            ),
        ),
        categories=categories,
        grantable=grantable,
        service=service,
        limits=limits or AiEvidenceLimits(),
    )


def _owner(
    binding: AiEvidenceBinding | None = None,
    *,
    service: AiEvidenceService = _SERVICE,
) -> AiEvidenceFollowupOwner:
    owner = AiEvidenceFollowupOwner()
    owner.begin(binding or _binding(), service=service)
    return owner


def _fence(document: dict[str, object]) -> str:
    return "Sure.\n\n```json\n" + json.dumps(document) + "\n```"


def _request_text(
    kind: str,
    *,
    start: str = "1",
    end: str = "2",
    asset_id: str = "asset-1",
    stream_id: str = "stream-a",
    reason: str = "the cut needs the words around 1.5 s",
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    value: dict[str, object] = {
        "kind": kind,
        "asset_id": asset_id,
        "stream_id": stream_id,
        "start_seconds": start,
        "end_seconds": end,
        "reason": reason,
    }
    if extra:
        value.update(extra)
    return value


def _round(*requests: dict[str, object]) -> str:
    return _fence(
        {"schema": EVIDENCE_FOLLOWUP_SCHEMA, "requests": list(requests)}
    )


def test_the_three_read_only_actions_are_accepted_and_ledgered() -> None:
    owner = _owner()
    answer = parse_followup_answer(
        _round(
            _request_text("transcript_window"),
            _request_text("pause_detail", start="2", end="3"),
        )
    )
    round_value = owner.submit(answer)
    assert round_value is not None
    assert [item.kind for item in round_value.requests] == [
        AiEvidenceRequestKind.TRANSCRIPT_WINDOW,
        AiEvidenceRequestKind.PAUSE_DETAIL,
    ]
    assert round_value.pending_categories == ()
    assert round_value.requires_authorization is False
    assert round_value.budget_used.requests == 2
    assert round_value.budget_used.rounds == 1
    for request in round_value.requests:
        owner.record_delivery(
            AiEvidenceDelivery(
                request_id=request.request_id,
                kind=request.kind,
                covered_range=request.source_range,
                summary="two measured pauses",
                payload_json=json.dumps({"read_only": True}),
                cues=1,
                pauses=2,
                coverage_limits=("only this window was measured",),
            )
        )
    assert owner.round_complete is True
    assert owner.advance() == 2
    assert len(owner.ledger) == 2
    assert owner.ledger[0].request.kind is AiEvidenceRequestKind.TRANSCRIPT_WINDOW
    assert owner.ledger[0].delivery is not None
    assert owner.ledger[0].delivery.cues == 1
    assert owner.usage.requests == 2


def test_frames_need_their_own_authorization_before_anything_is_read() -> None:
    owner = _owner(
        _binding(
            categories=frozenset(
                {AiEvidenceCategory.TRANSCRIPT, AiEvidenceCategory.PAUSE}
            ),
            grantable=frozenset({AiEvidenceCategory.IMAGE}),
        )
    )
    round_value = owner.submit(
        parse_followup_answer(
            _round(
                _request_text(
                    "frames",
                    start="1",
                    end="1.4",
                    stream_id="stream-v",
                )
            )
        )
    )
    assert round_value is not None
    assert round_value.pending_categories == (AiEvidenceCategory.IMAGE,)
    assert round_value.requires_authorization is True
    assert owner.allows(AiEvidenceRequestKind.FRAMES) is False
    # The user refuses: nothing is read and the refusal is recorded.
    assert owner.decline_round(code="ai_evidence_image_refused") is True
    assert owner.round_complete is True
    assert owner.ledger[0].refusal is not None
    assert owner.usage.frames == 0
    # A refusal is not silently retried as another category.
    assert owner.allows(AiEvidenceRequestKind.FRAMES) is False

    # The user authorizes the category instead: the same kind is now allowed.
    owner.grant(AiEvidenceCategory.IMAGE)
    assert owner.allows(AiEvidenceRequestKind.FRAMES) is True


def test_unknown_actions_parameters_paths_and_scripts_are_refused() -> None:
    owner = _owner()
    with pytest.raises(AiEvidenceFollowupError) as unknown_kind:
        owner.submit(
            parse_followup_answer(
                _round(
                    _request_text("run_shell", reason="rm -rf /"),
                )
            )
        )
    assert unknown_kind.value.code is AiEvidenceFollowupErrorCode.UNKNOWN_KIND

    with pytest.raises(AiEvidenceFollowupError) as unknown_field:
        owner.submit(
            parse_followup_answer(
                _round(
                    _request_text(
                        "transcript_window",
                        extra={"path": "C:/secret/take.mp4"},
                    )
                )
            )
        )
    assert unknown_field.value.code is AiEvidenceFollowupErrorCode.UNKNOWN_FIELD

    with pytest.raises(AiEvidenceFollowupError) as unknown_document_field:
        parse_followup_answer(
            _fence(
                {
                    "schema": EVIDENCE_FOLLOWUP_SCHEMA,
                    "requests": [],
                    "tool": "project_api.write",
                }
            )
        )
    assert (
        unknown_document_field.value.code
        is AiEvidenceFollowupErrorCode.UNKNOWN_FIELD
    )

    with pytest.raises(AiEvidenceFollowupError) as wrong_type:
        owner.submit(
            parse_followup_answer(
                _round(
                    _request_text(
                        "transcript_window", start=1  # type: ignore[arg-type]
                    )
                )
            )
        )
    assert wrong_type.value.code is AiEvidenceFollowupErrorCode.FIELD_TYPE

    # An answer that is not this envelope at all is left to the candidate
    # parser; this protocol never reinterprets it.
    assert parse_followup_answer(
        _fence({"schema": "movix.ai.rough-cut.v1", "segments": []})
    ).is_followup is False
    assert owner.submit(
        parse_followup_answer(
            _fence({"schema": "movix.ai.rough-cut.v1", "segments": []})
        )
    ) is None


def test_range_asset_stream_and_label_escalation_are_refused() -> None:
    owner = _owner()
    cases = [
        (
            _request_text("transcript_window", start="5", end="6"),
            AiEvidenceFollowupErrorCode.RANGE_OUT_OF_BOUNDS,
        ),
        (
            _request_text("transcript_window", asset_id="asset-other"),
            AiEvidenceFollowupErrorCode.ASSET_NOT_AUTHORIZED,
        ),
        (
            _request_text("transcript_window", stream_id="stream-other"),
            AiEvidenceFollowupErrorCode.STREAM_NOT_AUTHORIZED,
        ),
        (
            _request_text("transcript_window", start="2", end="1"),
            AiEvidenceFollowupErrorCode.RANGE_OUT_OF_BOUNDS,
        ),
    ]
    for request, expected in cases:
        with pytest.raises(AiEvidenceFollowupError) as refusal:
            owner.submit(parse_followup_answer(_round(request)))
        assert refusal.value.code is expected

    # A window inside the media but beyond the per-request span budget is
    # refused as a range-budget refusal, not silently clipped.
    long_owner = _owner(
        _binding(
            source_range=TimeRange(Time.zero(), Time.seconds("60")),
        )
    )
    with pytest.raises(AiEvidenceFollowupError) as span_limit:
        long_owner.submit(
            parse_followup_answer(
                _round(_request_text("transcript_window", start="1", end="40"))
            )
        )
    assert span_limit.value.code is AiEvidenceFollowupErrorCode.RANGE_LIMIT

    # A media-only task may not ask for a transcript it never had.
    reader = _owner(
        _binding(
            categories=frozenset({AiEvidenceCategory.IMAGE}),
            transcript_available=False,
        )
    )
    with pytest.raises(AiEvidenceFollowupError) as no_transcript:
        reader.submit(
            parse_followup_answer(_round(_request_text("transcript_window")))
        )
    assert (
        no_transcript.value.code
        is AiEvidenceFollowupErrorCode.CATEGORY_NOT_AUTHORIZED
    )


def test_a_changed_send_target_ends_the_round() -> None:
    owner = _owner()
    with pytest.raises(AiEvidenceFollowupError) as changed:
        owner.require_service(
            AiEvidenceService(
                provider="deepseek",
                endpoint="https://example.invalid",
                model="deepseek-chat",
                vision_model="",
            )
        )
    assert (
        changed.value.code
        is AiEvidenceFollowupErrorCode.SERVICE_TARGET_CHANGED
    )


def test_round_request_frame_and_text_budgets_are_hard() -> None:
    owner = _owner()
    three = _round(
        _request_text("pause_detail", start="0", end="1"),
        _request_text("pause_detail", start="2", end="3"),
        _request_text("pause_detail", start="3", end="4"),
    )
    with pytest.raises(AiEvidenceFollowupError) as too_many:
        owner.submit(parse_followup_answer(three))
    assert too_many.value.code is AiEvidenceFollowupErrorCode.REQUEST_LIMIT

    with pytest.raises(AiEvidenceFollowupError) as duplicate:
        owner.submit(
            parse_followup_answer(
                _round(
                    _request_text("pause_detail", start="1", end="2"),
                    _request_text("pause_detail", start="1", end="2"),
                )
            )
        )
    assert duplicate.value.code is AiEvidenceFollowupErrorCode.DUPLICATE_REQUEST

    # Frames are budgeted by the whole session, not just by the round.
    frames = _owner(
        _binding(
            categories=frozenset({AiEvidenceCategory.IMAGE}),
            limits=AiEvidenceLimits(frames=8),
        )
    )
    for _ in range(2):
        round_value = frames.submit(
            parse_followup_answer(
                _round(
                    _request_text(
                        "frames",
                        start="0",
                        end="1",
                        stream_id="stream-v",
                    )
                )
            )
        )
        assert round_value is not None
        frames.record_delivery(
            AiEvidenceDelivery(
                request_id=round_value.requests[0].request_id,
                kind=AiEvidenceRequestKind.FRAMES,
                covered_range=round_value.requests[0].source_range,
                summary="two frames",
                payload_json=json.dumps({"frame_count": 2}),
                frames=4,
            )
        )
        frames.advance()
    with pytest.raises(AiEvidenceFollowupError) as frame_limit:
        frames.submit(
            parse_followup_answer(
                _round(
                    _request_text(
                        "frames", start="2", end="3", stream_id="stream-v"
                    )
                )
            )
        )
    assert frame_limit.value.code is AiEvidenceFollowupErrorCode.FRAME_LIMIT

    # A delivery that would exceed the text budget is refused, not truncated.
    texts = _owner()
    value = texts.submit(
        parse_followup_answer(_round(_request_text("pause_detail")))
    )
    assert value is not None
    with pytest.raises(AiEvidenceFollowupError) as text_limit:
        texts.record_delivery(
            AiEvidenceDelivery(
                request_id=value.requests[0].request_id,
                kind=AiEvidenceRequestKind.PAUSE_DETAIL,
                covered_range=value.requests[0].source_range,
                summary="x",
                payload_json=json.dumps({"blob": "x" * MAX_EVIDENCE_TEXT_CHARACTERS}),
            )
        )
    assert text_limit.value.code is AiEvidenceFollowupErrorCode.TEXT_LIMIT


def test_rounds_are_capped_and_exhaustion_is_a_typed_incomplete() -> None:
    owner = _owner()
    for index in range(MAX_EVIDENCE_ROUNDS):
        round_value = owner.submit(
            parse_followup_answer(
                _round(
                    _request_text(
                        "pause_detail",
                        start=str(index),
                        end=str(index + 1),
                    )
                )
            )
        )
        assert round_value is not None
        assert round_value.round_index == index + 1
        owner.record_delivery(
            AiEvidenceDelivery(
                request_id=round_value.requests[0].request_id,
                kind=AiEvidenceRequestKind.PAUSE_DETAIL,
                covered_range=round_value.requests[0].source_range,
                summary="one pause",
                payload_json=json.dumps({"pauses": []}),
                pauses=1,
            )
        )
        if index + 1 < MAX_EVIDENCE_ROUNDS:
            owner.advance()
    assert owner.usage.rounds == MAX_EVIDENCE_ROUNDS
    with pytest.raises(AiEvidenceFollowupError) as round_limit:
        owner.advance()
    assert round_limit.value.code is AiEvidenceFollowupErrorCode.ROUND_LIMIT
    incomplete = owner.mark_incomplete(
        AiEvidenceIncompleteCode.BUDGET_EXHAUSTED,
        detail="the asked-for evidence is not available in this task's budget",
    )
    assert incomplete.code == AiEvidenceIncompleteCode.BUDGET_EXHAUSTED.value
    assert len(incomplete.covered) == MAX_EVIDENCE_ROUNDS
    assert incomplete.detail
    assert any("bounded sample" in item for item in incomplete.missing)


def test_a_round_must_be_closed_before_another_opens() -> None:
    owner = _owner()
    first = owner.submit(
        parse_followup_answer(_round(_request_text("pause_detail")))
    )
    assert first is not None
    with pytest.raises(AiEvidenceFollowupError) as open_round:
        owner.submit(
            parse_followup_answer(
                _round(
                    _request_text("pause_detail", start="2", end="3")
                )
            )
        )
    assert open_round.value.code is AiEvidenceFollowupErrorCode.ROUND_OPEN
    with pytest.raises(AiEvidenceFollowupError) as not_complete:
        owner.advance()
    assert not_complete.value.code is AiEvidenceFollowupErrorCode.ROUND_NOT_COMPLETE


def test_late_results_of_a_closed_or_stale_session_change_nothing() -> None:
    owner = _owner()
    round_value = owner.submit(
        parse_followup_answer(_round(_request_text("pause_detail")))
    )
    assert round_value is not None
    request = round_value.requests[0]
    assert owner.invalidate(code="ai_edit_task_cancelled") is True
    assert owner.accepts("ai-edit-task-1") is False
    assert owner.record_delivery(
        AiEvidenceDelivery(
            request_id=request.request_id,
            kind=AiEvidenceRequestKind.PAUSE_DETAIL,
            covered_range=request.source_range,
            summary="late",
            payload_json=json.dumps({"late": True}),
            pauses=1,
        )
    ) is False
    assert owner.ledger == ()
    # A second invalidation of the same session is a no-op.
    assert owner.invalidate(code="again") is False

    other = _owner()
    assert other.watch_media({"asset-1": "media-token-2"}, task_id="ai-edit-task-1")
    assert other.accepts("ai-edit-task-1") is False
    assert other.record_delivery(
        AiEvidenceDelivery(
            request_id="missing",
            kind=AiEvidenceRequestKind.PAUSE_DETAIL,
            covered_range=TimeRange(Time.zero(), Time.seconds("1")),
            summary="late",
            payload_json=json.dumps({"late": True}),
            pauses=1,
        )
    ) is False


def test_same_media_revision_keeps_the_session_alive() -> None:
    owner = _owner()
    assert owner.watch_media(
        {"asset-1": "media-token-1"}, task_id="ai-edit-task-1"
    ) is False
    assert owner.accepts("ai-edit-task-1") is True
    # Another task's result belongs to nobody.
    assert owner.watch_media(
        {"asset-1": "media-token-1"}, task_id="ai-edit-task-2"
    ) is True


def test_the_evidence_payload_is_bounded_and_ledgered() -> None:
    owner = _owner()
    round_value = owner.submit(
        parse_followup_answer(_round(_request_text("pause_detail")))
    )
    assert round_value is not None
    owner.record_delivery(
        AiEvidenceDelivery(
            request_id=round_value.requests[0].request_id,
            kind=AiEvidenceRequestKind.PAUSE_DETAIL,
            covered_range=round_value.requests[0].source_range,
            summary="one pause",
            payload_json=json.dumps({"pauses_seconds": []}),
            pauses=1,
            coverage_limits=("a pause is not a sentence boundary",),
        )
    )
    payload = owner.evidence_payload()
    assert payload["schema"] == EVIDENCE_FOLLOWUP_SCHEMA
    assert payload["max_rounds"] == MAX_EVIDENCE_ROUNDS
    assert payload["max_requests_per_round"] == 2
    rounds = payload["rounds"]
    assert isinstance(rounds, list) and len(rounds) == 1
    item = rounds[0]["requests"][0]
    assert item["kind"] == "pause_detail"
    assert item["range_seconds"] == {"start": "1", "end": "2"}
    assert item["result"] == {"pauses_seconds": []}
    assert "a pause is not a sentence boundary" in payload["coverage_limits"]
    instructions = owner.instructions_text()
    assert EVIDENCE_FOLLOWUP_SCHEMA in instructions
    assert "transcript" in instructions


def test_a_supplement_is_the_only_thing_the_context_can_carry() -> None:
    owner = _owner()
    supplement = AiEvidenceSupplement(
        task_id="ai-edit-task-1",
        round_index=1,
        payload_json=json.dumps(owner.evidence_payload()),
        instructions=owner.instructions_text(),
    )
    assert supplement.payload["schema"] == EVIDENCE_FOLLOWUP_SCHEMA
    assert supplement.revision is None
    with pytest.raises(ValueError):
        AiEvidenceSupplement(
            task_id="ai-edit-task-1",
            round_index=1,
            payload_json="{not json",
            instructions="x",
        )


def test_revision_requests_are_structured_and_capped() -> None:
    owner = _owner()
    first = owner.begin_revision(
        candidate_id="ai-candidate-1",
        segments=(("asset-1", "0", "2.5"),),
        reasons=(
            AiRevisionReason.CUT_MID_SENTENCE,
            AiRevisionReason.DURATION_OFF_TARGET,
        ),
        note="keep the conclusion",
    )
    assert isinstance(first, AiCandidateRevision)
    assert first.revision_index == 1
    payload = revision_payload(first)
    assert payload["schema"] == CANDIDATE_REVISION_SCHEMA
    assert payload["reasons"] == ["cut_mid_sentence", "duration_off_target"]
    assert payload["segments"] == [
        {
            "asset_id": "asset-1",
            "source_in_seconds": "0",
            "source_out_seconds": "2.5",
        }
    ]
    assert "Revise ONLY the candidate" in payload["instructions"]
    owner.begin_revision(
        candidate_id="ai-candidate-1",
        segments=(("asset-1", "0", "2"),),
        reasons=(AiRevisionReason.PAUSE_TOO_SHORT,),
        note="",
    )
    with pytest.raises(AiEvidenceFollowupError):
        owner.begin_revision(
            candidate_id="ai-candidate-1",
            segments=(("asset-1", "0", "2"),),
            reasons=(AiRevisionReason.MISSING_CONTEXT,),
            note="",
        )


def test_local_window_payloads_carry_no_file_name_or_path() -> None:
    evidence = _speech_evidence()
    window = TimeRange(Time.zero(), Time.seconds("2.5"))
    cues = transcript_window_payload(evidence, window)
    assert cues["cue_count"] == 2
    assert [item["text"] for item in cues["transcript"]] == [
        "first line",
        "second line",
    ]
    assert cues["window_seconds"] == {"start": "0", "end": "5/2"}
    whole = json.dumps(cues, ensure_ascii=False)
    assert "take.srt" not in whole
    assert "C:/" not in whole

    pauses = pause_detail_payload(evidence, window)
    assert pauses["schema"] == "movix.ai.pause-detail.v1"
    assert pauses["pauses_seconds"] == [{"start": "2", "end": "3"}]
    assert pauses["speech_seconds"] == [{"start": "0", "end": "2"}]
    assert any("sentence" in item for item in pauses["coverage_limits"])


def _analysis_request():
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media._speech_evidence import (
        SPEECH_OUTPUT_SPEC,
        SpeechAnalysisRequest,
    )

    return SpeechAnalysisRequest(
        media_path="take.mp4",
        binding=ContainerStreamBinding(
            container_stream_index=1,
            kind=StreamKind.AUDIO,
        ),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=16_000,
        source_range=TimeRange(Time.zero(), Time.seconds("5.5")),
        output_spec=SPEECH_OUTPUT_SPEC,
    )


def _speech_evidence():
    """One frozen voice-over evidence value built from measured spans."""

    from movix.app._ai_voiceover import (
        AiSpeechEvidence,
        AiTranscriptCue,
        AiTranscriptInput,
        AiTranscriptSource,
        AiVoiceoverAsset,
    )
    from movix.media._speech_evidence import SpeechEvidenceAnalysis

    analysis = SpeechEvidenceAnalysis(
        analyzed_range=TimeRange(Time.zero(), Time.seconds("3")),
        speech=(TimeRange(Time.zero(), Time.seconds("2")),),
        pauses=(TimeRange(Time.seconds("2"), Time.seconds("1")),),
        hop=Time(1, 50),
        threshold_dbfs=-42.0,
        noise_floor_dbfs=-70.0,
    )
    return AiSpeechEvidence(
        asset=AiVoiceoverAsset(
            asset_id="asset-1",
            display_name="take",
            video_stream_id="stream-v",
            audio_stream_id="stream-a",
            duration=Time.seconds("5.5"),
            analysis_request=_analysis_request(),
        ),
        cues=(
            AiTranscriptCue(
                index=1,
                source_range=TimeRange(Time.zero(), Time.seconds("1")),
                text="first line",
                start_basis="media_edge",
                end_basis="pause",
            ),
            AiTranscriptCue(
                index=2,
                source_range=TimeRange(Time.seconds("1"), Time.seconds("1")),
                text="second line",
                start_basis="pause",
                end_basis="pause",
            ),
            AiTranscriptCue(
                index=3,
                source_range=TimeRange(Time.seconds("3"), Time.seconds("1")),
                text="outside the window",
                start_basis="pause",
                end_basis="media_edge",
            ),
        ),
        analysis=analysis,
        transcript=AiTranscriptInput(
            source=AiTranscriptSource.SRT_FILE,
            label="take.srt",
            cues=(
                (TimeRange(Time.zero(), Time.seconds("1")), "first line"),
                (
                    TimeRange(Time.seconds("1"), Time.seconds("1")),
                    "second line",
                ),
            ),
            digest="digest",
        ),
    )


def test_the_generation_context_carries_the_frozen_followup_block() -> None:
    """The one generation builder is also the one follow-up carrier."""

    from movix.app._ai_candidate_plan import build_candidate_request_context
    from tests.app.test_ai_edit_task import (
        _project,
        _service,
        _target,
    )

    owner = _owner()
    round_value = owner.submit(
        parse_followup_answer(_round(_request_text("pause_detail")))
    )
    assert round_value is not None
    owner.record_delivery(
        AiEvidenceDelivery(
            request_id=round_value.requests[0].request_id,
            kind=AiEvidenceRequestKind.PAUSE_DETAIL,
            covered_range=round_value.requests[0].source_range,
            summary="one pause",
            payload_json=json.dumps({"pauses_seconds": []}),
            pauses=1,
        )
    )
    supplement = evidence_supplement(owner)
    project = _project()
    plain = build_candidate_request_context(
        target=_target(project), scope=AiAssetContextScope.PROJECT
    )
    with_evidence = build_candidate_request_context(
        target=_target(project),
        scope=AiAssetContextScope.PROJECT,
        evidence=supplement,
    )
    assert "evidence_followup" not in plain.prompt
    assert "evidence_followup" in with_evidence.prompt
    assert EVIDENCE_FOLLOWUP_SCHEMA in with_evidence.prompt
    assert "pause_detail" in with_evidence.prompt
    # The epoch covers the evidence, so a different round is a different epoch.
    assert with_evidence.epoch != plain.epoch
    assert with_evidence.evidence is supplement
    # A revision is carried as its own closed block, not as a second format.
    revision = owner.begin_revision(
        candidate_id="ai-candidate-1",
        segments=(("asset-a", "0", "2"),),
        reasons=(AiRevisionReason.MISSING_CONTEXT,),
        note="",
    )
    revised = build_candidate_request_context(
        target=_target(project),
        scope=AiAssetContextScope.PROJECT,
        evidence=revision_supplement(
            task_id=owner.task_id or "ai-edit-task-1", revision=revision
        ),
    )
    assert CANDIDATE_REVISION_SCHEMA in revised.prompt
    assert "candidate_revision" in revised.prompt


def _frames_round(*ranges: tuple[str, str]) -> str:
    return _round(
        *(
            _request_text(
                "frames", start=start, end=end, stream_id="stream-v"
            )
            for start, end in ranges
        )
    )


def _frame_delivery(
    request,
    *,
    frames: int = 2,
) -> AiEvidenceDelivery:
    return AiEvidenceDelivery(
        request_id=request.request_id,
        kind=request.kind,
        covered_range=request.source_range,
        summary=f"{frames} frames",
        payload_json=json.dumps({"frame_count": frames}),
        frames=frames,
    )


def test_two_frame_requests_of_one_round_are_both_read() -> None:
    """A round may carry two frame requests; each is its own fact."""

    from movix.app._ai_visual_analysis import format_exact_seconds

    owner = _owner(
        _binding(categories=frozenset({AiEvidenceCategory.IMAGE}))
    )
    round_value = owner.submit(
        parse_followup_answer(_frames_round(("0.4", "0.6"), ("1", "1.2")))
    )
    assert round_value is not None
    assert [item.category for item in round_value.requests] == [
        AiEvidenceCategory.IMAGE,
        AiEvidenceCategory.IMAGE,
    ]
    first, second = round_value.requests
    assert first.request_id != second.request_id
    assert first.source_range.start < second.source_range.start
    # Nothing is read yet, so no frame is charged to the round.
    assert owner.usage.frames == 0
    assert round_value.budget_used.frames == 0

    assert owner.record_delivery(_frame_delivery(first)) is True
    assert owner.round_complete is False
    assert owner.usage.frames == 2
    assert owner.record_delivery(_frame_delivery(second)) is True
    assert owner.round_complete is True
    assert owner.usage.frames == 4
    assert owner.usage.requests == 2

    # Every local request has exactly one ledger entry, keyed by its identity.
    ledger = {entry.request.request_id: entry for entry in owner.ledger}
    assert set(ledger) == {first.request_id, second.request_id}
    assert all(entry.delivery is not None for entry in ledger.values())
    assert [entry.round_index for entry in owner.ledger] == [1, 1]

    payload = owner.evidence_payload()
    requests = payload["rounds"][0]["requests"]
    assert [item["range_seconds"] for item in requests] == [
        {
            "start": format_exact_seconds(first.source_range.start),
            "end": format_exact_seconds(
                first.source_range.start + first.source_range.duration
            ),
        },
        {
            "start": format_exact_seconds(second.source_range.start),
            "end": format_exact_seconds(
                second.source_range.start + second.source_range.duration
            ),
        },
    ]
    assert [item["result"]["frame_count"] for item in requests] == [2, 2]
    assert [item["range_seconds"]["start"] for item in requests] == [
        "0.4",
        "1",
    ]


def test_a_refused_frame_request_keeps_the_other_result() -> None:
    """One failure is a refusal of that request, not a dropped round."""

    owner = _owner(
        _binding(categories=frozenset({AiEvidenceCategory.IMAGE}))
    )
    round_value = owner.submit(
        parse_followup_answer(_frames_round(("0.4", "0.6"), ("1", "1.2")))
    )
    assert round_value is not None
    first, second = round_value.requests
    owner.record_delivery(_frame_delivery(first, frames=2))
    assert owner.refuse_request(
        second.request_id, code="ai_visual_media_not_ready"
    )
    assert owner.round_complete is True
    assert owner.usage.frames == 2
    payload = owner.evidence_payload()
    requests = payload["rounds"][0]["requests"]
    assert requests[0]["result"] == {"frame_count": 2}
    assert requests[1]["refused"] == "ai_visual_media_not_ready"
    ledger = {entry.request.request_id: entry for entry in owner.ledger}
    assert ledger[first.request_id].delivery is not None
    assert ledger[second.request_id].refusal is not None
    assert ledger[second.request_id].delivery is None
    assert len(ledger) == 2


def test_the_six_frame_cap_is_exact_even_across_two_requests() -> None:
    """The total budget is enforced on real deliveries, not lowered."""

    owner = _owner(
        _binding(
            categories=frozenset({AiEvidenceCategory.IMAGE}),
            limits=AiEvidenceLimits(frames=3),
        )
    )
    round_value = owner.submit(
        parse_followup_answer(_frames_round(("0.4", "0.6"), ("1", "1.2")))
    )
    assert round_value is not None
    first, second = round_value.requests
    assert owner.record_delivery(_frame_delivery(first, frames=2)) is True
    with pytest.raises(AiEvidenceFollowupError) as exceeded:
        owner.record_delivery(_frame_delivery(second, frames=2))
    assert exceeded.value.code is AiEvidenceFollowupErrorCode.FRAME_LIMIT
    # The accounting did not accept the refused delivery.
    assert owner.usage.frames == 2
    assert owner.round_complete is False
    assert owner.refuse_request(
        second.request_id, code=exceeded.value.code.value
    )
    assert owner.round_complete is True


def test_a_round_that_cannot_read_any_frame_is_refused_up_front() -> None:
    """No frame budget left means the round is refused, not silently trimmed."""

    owner = _owner(
        _binding(
            categories=frozenset({AiEvidenceCategory.IMAGE}),
            limits=AiEvidenceLimits(frames=1),
        )
    )
    # Every frame request reads at least one frame, so two of them can never fit
    # the one remaining frame: the whole round is refused instead of dropping a
    # request the model explicitly asked for.
    with pytest.raises(AiEvidenceFollowupError) as refused:
        owner.submit(
            parse_followup_answer(
                _frames_round(("0.4", "0.6"), ("1", "1.2"))
            )
        )
    assert refused.value.code is AiEvidenceFollowupErrorCode.FRAME_LIMIT
    assert owner.open_round is None
    assert owner.ledger == ()


def test_a_late_second_frame_result_is_dropped_after_the_first_is_read() -> None:
    """A closed or stale session keeps the first delivery and drops the rest."""

    owner = _owner(
        _binding(categories=frozenset({AiEvidenceCategory.IMAGE}))
    )
    round_value = owner.submit(
        parse_followup_answer(_frames_round(("0.4", "0.6"), ("1", "1.2")))
    )
    assert round_value is not None
    first, second = round_value.requests
    owner.record_delivery(_frame_delivery(first))
    assert owner.invalidate(code="ai_edit_task_cancelled") is True
    assert owner.record_delivery(_frame_delivery(second)) is False
    assert [entry.request.request_id for entry in owner.ledger] == [
        first.request_id
    ]
    assert owner.ledger[0].delivery is not None
