"""AI Candidate Edit Plan domain: parse, validate, preview and apply request.

These tests pin the local authority of the sequential rough cut: only the
authorized Assets of one tab may be used, every identity/baseline/revision fact
is minted locally, a malformed or illegal answer is refused whole, the isolated
preview Project and the committed batch are produced by the same primitive, and
the session runtime can apply a candidate at most once.
"""

from __future__ import annotations

import json
from dataclasses import replace
from fractions import Fraction

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    AiCandidateAudioMode,
    AiCandidateError,
    AiCandidateErrorCode,
    AiCandidateOwner,
    AiCandidateSnapshot,
    MAX_NOTE_CHARACTERS,
    MAX_NOTES,
    build_candidate_edit_request,
    build_candidate_request_context,
    candidate_edit_operations,
    candidate_preview_project,
    extract_candidate_json,
    format_exact_seconds,
    parse_candidate_response,
    refresh_candidate_plan,
    resolve_candidate_snapshot,
    resolve_candidate_target,
    review_candidate,
    validate_candidate_against,
)
from movix.core import (
    Asset,
    AssetUserMetadata,
    AudioStream,
    create_project_semantic_snapshot,
    ContainerStreamBinding,
    CoreError,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    MediaValidationRecord,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.editing import (
    AddTrackEdit,
    PlaceClipsEdit,
    ProjectEditRequest,
    ProjectEditVersion,
    SetMainMediaTrackEdit,
    build_edit_candidate,
)
from tests.core.support import local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(25)
_OFFSET = Time.seconds(1)


def _project() -> Project:
    project = Project.create(
        name="Rough cut",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    project.add_asset(
        asset_id="asset-2",
        name="Second",
        semantic_media_target=local_media_target("media/second.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(10),
            presentation_offset=Time.zero(),
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-2v",
                Time.seconds(10),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-2v",),
    )
    return project


def _version(revision: int = 0) -> ProjectEditVersion:
    return ProjectEditVersion(
        "session-1",
        "project-1",
        "sequence-1",
        "timeline-1",
        revision,
    )


def _snapshot(project: Project | None = None, *, revision: int = 0):
    return resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project if project is not None else _project(),
        edit_version=_version(revision),
    )


def _scope(scope: AiAssetContextScope = AiAssetContextScope.PROJECT):
    return scope


def _context(project: Project | None = None):
    snapshot = _snapshot(project)
    target = resolve_candidate_target(
        snapshot, scope=AiAssetContextScope.PROJECT
    )
    return build_candidate_request_context(
        target=target, scope=AiAssetContextScope.PROJECT
    )


def _response(segments, **extra) -> str:
    document = {
        "schema": "movix.ai.rough-cut.v1",
        "segments": segments,
        "assumptions": extra.get("assumptions", []),
        "unsupported": extra.get("unsupported", []),
    }
    return "Here is the plan.\n\n```json\n" + json.dumps(document) + "\n```\n"


def _segment(
    *,
    asset_id: str = "asset-1",
    stream_id: str = "stream-v",
    start: str = "1",
    end: str = "4",
    audio: str | None = "original",
    note: str | None = None,
) -> dict[str, object]:
    segment: dict[str, object] = {
        "asset_id": asset_id,
        "stream_id": stream_id,
        "source_in_seconds": start,
        "source_out_seconds": end,
    }
    if audio is not None:
        segment["audio"] = audio
    if note is not None:
        segment["note"] = note
    return segment


def _parse(text: str, project: Project | None = None, context=None):
    return parse_candidate_response(
        text,
        context=context if context is not None else _context(project),
        project=project if project is not None else _project(),
        request_id="request-1",
    )


def _replace_asset(
    project: Project,
    *,
    asset_id: str = "asset-1",
    streams=(),
    expected_media_baseline=None,
    validation=None,
    user_metadata=None,
    semantic_media_target=None,
) -> Project:
    """Clone one Project with exactly the named Asset facts of this scenario."""

    asset = project.get_asset(asset_id)
    clone = project._clone_for_edit()
    clone._replace_asset(
        asset_id=asset_id,
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=(
                asset.semantic_media_target
                if semantic_media_target is None
                else semantic_media_target
            ),
            streams=asset.streams if not streams else tuple(streams),
            expected_media_baseline=(
                asset.expected_media_baseline
                if expected_media_baseline is None
                else expected_media_baseline
            ),
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            user_metadata=(
                asset.user_metadata if user_metadata is None else user_metadata
            ),
            validation=(
                asset.validation if validation is None else validation
            ),
        ),
    )
    return clone


def _provisional_project() -> Project:
    """The same Project while asset-1's cadence is only a pending index."""

    return _replace_asset(
        _project(),
        streams=(
            VideoStream(
                "stream-v",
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
        validation=MediaValidationRecord.pending(_EDIT_RATE),
    )


def _verified_provisional_project() -> Project:
    """The same Asset after its background full verification completed."""

    provisional = _provisional_project()
    return _replace_asset(
        provisional,
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
        validation=MediaValidationRecord.ready(),
    )


# -- context ---------------------------------------------------------------


def test_context_carries_only_authorized_assets_and_target_state() -> None:
    project = _project()
    snapshot = _snapshot(project)
    target = resolve_candidate_target(
        snapshot,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-2",),
    )
    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-2",),
    )
    assert target.binding.authorized_asset_ids == ("asset-2",)
    assert context.asset_count == 1
    assert context.assets[0].asset_id == "asset-2"
    payload = json.loads(
        context.prompt.split(
            "AUTHORIZED PROJECT AND ASSET CONTEXT (JSON, "
            "movix.ai.rough-cut.v1):\n",
            1,
        )[1]
    )
    assert payload["schema"] == "movix.ai.rough-cut.v1"
    assert payload["target_sequence"]["empty"] is True
    assert payload["target_sequence"]["edit_rate"] == "25/1"
    assert [asset["asset_id"] for asset in payload["assets"]] == ["asset-2"]
    assert "watched" in context.prompt
    assert "Never pad" in context.prompt


def test_context_rejects_a_scope_change_after_the_target_was_frozen() -> None:
    snapshot = _snapshot()
    target = resolve_candidate_target(
        snapshot, scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-1",),
    )
    with pytest.raises(AiCandidateError) as error:
        build_candidate_request_context(
            target=target,
            scope=AiAssetContextScope.PROJECT,
        )
    assert error.value.code is AiCandidateErrorCode.UNAUTHORIZED_ASSET


def test_context_refuses_an_empty_selection_without_sending() -> None:
    snapshot = _snapshot()
    with pytest.raises(AiCandidateError) as selecting_nothing:
        resolve_candidate_target(
            snapshot,
            scope=AiAssetContextScope.SELECTION,
            selected_asset_ids=(),
        )
    assert (
        selecting_nothing.value.code
        is AiCandidateErrorCode.UNAUTHORIZED_ASSET
    )
    with pytest.raises(AiCandidateError) as no_scope:
        resolve_candidate_target(
            snapshot, scope=AiAssetContextScope.NONE
        )
    assert no_scope.value.code is AiCandidateErrorCode.UNSUPPORTED_MEDIA


def test_target_refuses_a_sequence_that_already_has_content() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    filled = candidate_preview_project(plan, project=project)
    with pytest.raises(AiCandidateError) as error:
        resolve_candidate_target(
            _snapshot(filled), scope=AiAssetContextScope.PROJECT
        )
    assert error.value.code is AiCandidateErrorCode.TARGET_SEQUENCE_NOT_EMPTY


def test_target_refuses_a_second_media_track_next_to_content() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)
    with pytest.raises(AiCandidateError) as error:
        resolve_candidate_target(
            _snapshot(project), scope=AiAssetContextScope.PROJECT
        )
    assert error.value.code is AiCandidateErrorCode.TARGET_TRACK_UNAVAILABLE


def test_target_reuses_an_empty_main_media_track() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="Main", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    context = _context(project)
    plan = _parse(_response([_segment()]), project, context)
    assert plan.create_track is False
    assert plan.target_track_id == "track-1"
    operations = candidate_edit_operations(plan)
    assert all(not isinstance(item, AddTrackEdit) for item in operations)
    assert all(not isinstance(item, SetMainMediaTrackEdit) for item in operations)


# -- extraction ------------------------------------------------------------


def test_extraction_requires_exactly_one_json_fence() -> None:
    with pytest.raises(AiCandidateError) as missing:
        extract_candidate_json("I cannot help with that.")
    assert missing.value.code is AiCandidateErrorCode.RESPONSE_MISSING
    with pytest.raises(AiCandidateError) as ambiguous:
        extract_candidate_json("```json\n{}\n```\n```json\n{}\n```")
    assert ambiguous.value.code is AiCandidateErrorCode.RESPONSE_AMBIGUOUS
    with pytest.raises(AiCandidateError) as empty:
        extract_candidate_json("```json\n\n```")
    assert empty.value.code is AiCandidateErrorCode.RESPONSE_UNREADABLE


def test_prose_without_a_fence_is_never_treated_as_a_plan() -> None:
    with pytest.raises(AiCandidateError) as error:
        _parse("Cut asset-1 from 1s to 4s, then asset-2.")
    assert error.value.code is AiCandidateErrorCode.RESPONSE_MISSING


# -- strict parse matrix ---------------------------------------------------


@pytest.mark.parametrize(
    "document_code",
    [
        "schema",
        "unknown_field",
        "missing_field",
        "wrong_type",
        "unreadable",
    ],
)
def test_strict_document_rejections(document_code: str) -> None:
    document = {
        "schema": "movix.ai.rough-cut.v1",
        "segments": [_segment()],
        "assumptions": [],
        "unsupported": [],
    }
    if document_code == "schema":
        document["schema"] = "movix.ai.rough-cut.v2"
        expected = AiCandidateErrorCode.SCHEMA_MISMATCH
    elif document_code == "unknown_field":
        document["operations"] = [{"kind": "delete"}]
        expected = AiCandidateErrorCode.UNKNOWN_FIELD
    elif document_code == "missing_field":
        document.pop("segments")
        expected = AiCandidateErrorCode.MISSING_FIELD
    elif document_code == "wrong_type":
        document["segments"] = {"0": _segment()}
        expected = AiCandidateErrorCode.FIELD_TYPE
    else:
        expected = AiCandidateErrorCode.RESPONSE_UNREADABLE
        text = "```json\n{not json}\n```"
        with pytest.raises(AiCandidateError) as error:
            _parse(text)
        assert error.value.code is expected
        return
    text = "```json\n" + json.dumps(document) + "\n```"
    with pytest.raises(AiCandidateError) as error:
        _parse(text)
    assert error.value.code is expected


def test_plan_is_rejected_when_it_uses_an_unauthorized_asset() -> None:
    project = _project()
    target = resolve_candidate_target(
        _snapshot(project),
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-1",),
    )
    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.SELECTION,
        selected_asset_ids=("asset-1",),
    )
    # asset-2 exists in the Project but is not in the authorized binding.
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _response(
                [
                    _segment(
                        asset_id="asset-2", stream_id="stream-2v", start="0"
                    )
                ]
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.UNAUTHORIZED_ASSET


def test_plan_is_rejected_for_unknown_identity_or_stream() -> None:
    with pytest.raises(AiCandidateError) as unknown_asset:
        _parse(_response([_segment(asset_id="asset-9")]))
    assert unknown_asset.value.code in (
        AiCandidateErrorCode.UNAUTHORIZED_ASSET,
        AiCandidateErrorCode.UNKNOWN_ASSET,
    )
    with pytest.raises(AiCandidateError) as unknown_stream:
        _parse(_response([_segment(stream_id="stream-9")]))
    assert unknown_stream.value.code is AiCandidateErrorCode.UNKNOWN_STREAM
    with pytest.raises(AiCandidateError) as audio_stream:
        _parse(_response([_segment(stream_id="stream-a1")]))
    assert audio_stream.value.code is AiCandidateErrorCode.UNSUPPORTED_MEDIA


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("4", "4", AiCandidateErrorCode.ILLEGAL_RANGE),
        ("5", "4", AiCandidateErrorCode.ILLEGAL_RANGE),
        ("-1", "4", AiCandidateErrorCode.ILLEGAL_RANGE),
        ("1.001", "4.501", AiCandidateErrorCode.RANGE_NOT_ALIGNED),
        ("0", "4", AiCandidateErrorCode.RANGE_OUT_OF_BOUNDS),
        ("1", "30", AiCandidateErrorCode.RANGE_OUT_OF_BOUNDS),
        ("abc", "4", AiCandidateErrorCode.FIELD_TYPE),
    ],
)
def test_source_ranges_must_be_exact_positive_aligned_and_inside(
    start: str, end: str, expected: AiCandidateErrorCode
) -> None:
    with pytest.raises(AiCandidateError) as error:
        _parse(_response([_segment(start=start, end=end)]))
    assert error.value.code is expected


def test_plan_is_rejected_when_it_repeats_a_source_range() -> None:
    with pytest.raises(AiCandidateError) as error:
        _parse(_response([_segment(), _segment()]))
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_RANGE


def test_plan_is_rejected_above_the_segment_budget() -> None:
    segments = [
        _segment(start=str(1 + index), end=str(2 + index))
        for index in range(61)
    ]
    with pytest.raises(AiCandidateError) as error:
        _parse(_response(segments))
    assert error.value.code is AiCandidateErrorCode.SEGMENT_LIMIT


def test_unknown_audio_token_and_illegal_note_type_are_refused() -> None:
    with pytest.raises(AiCandidateError) as audio:
        _parse(_response([_segment(audio="music")]))
    assert audio.value.code is AiCandidateErrorCode.FIELD_TYPE
    with pytest.raises(AiCandidateError) as note:
        _parse(_response([{**_segment(), "note": 5}]))
    assert note.value.code is AiCandidateErrorCode.FIELD_TYPE


def test_segment_note_is_bounded_and_kept_whole() -> None:
    limit = MAX_NOTE_CHARACTERS
    legal = "a" * limit
    plan = _parse(_response([_segment(note=legal)]))
    # A legal note is kept verbatim: the review never shows a shortened one.
    assert plan.segments[0].note == legal

    # Whitespace is not content: it is neither counted nor preserved, so a
    # note padded past the limit is still the same legal note.
    plan = _parse(_response([_segment(note="  " + "b" * limit + "\n")]))
    assert plan.segments[0].note == "b" * limit
    plan = _parse(_response([_segment(note=" \n\t ")]))
    assert plan.segments[0].note is None

    # One character above the limit refuses the whole candidate instead of
    # being truncated to 400 characters.
    with pytest.raises(AiCandidateError) as error:
        _parse(_response([_segment(note="c" * (limit + 1))]))
    assert error.value.code is AiCandidateErrorCode.NOTE_TOO_LONG
    assert error.value.segment_index == 0


def test_plan_notes_are_bounded_and_kept_whole() -> None:
    limit = MAX_NOTE_CHARACTERS
    legal = "x" * limit
    plan = _parse(
        _response(
            [_segment()],
            assumptions=[legal],
            unsupported=["  ", " y "],
        )
    )
    assert plan.assumptions == (legal,)
    assert plan.unsupported == ("y",)

    for field_name in ("assumptions", "unsupported"):
        with pytest.raises(AiCandidateError) as error:
            _parse(
                _response([_segment()], **{field_name: ["z" * (limit + 1)]})
            )
        assert error.value.code is AiCandidateErrorCode.NOTE_TOO_LONG

    with pytest.raises(AiCandidateError) as too_many:
        _parse(
            _response(
                [_segment()],
                assumptions=[f"note {index}" for index in range(MAX_NOTES + 1)],
            )
        )
    assert too_many.value.code is AiCandidateErrorCode.NOTE_TOO_LONG


# -- resolved plan ---------------------------------------------------------


def test_valid_plan_freezes_identity_ranges_and_audio_policy() -> None:
    plan = _parse(
        _response(
            [
                _segment(start="1", end="4", note="opening"),
                _segment(
                    asset_id="asset-2",
                    stream_id="stream-2v",
                    start="0",
                    end="2",
                    audio="silent",
                ),
            ],
            assumptions=["30s cannot be reached"],
            unsupported=["transitions"],
        )
    )
    # Record placement is deterministic: back to back from 0:00:00:00, in the
    # order the plan declared, with no gaps.
    assert plan.clips[0].record_range.start == Time.zero()
    assert plan.clips[0].record_range.duration == Time.seconds(3)
    assert plan.clips[1].record_range.start == Time.seconds(3)
    assert plan.clips[1].record_range.duration == Time.seconds(2)
    assert plan.total_duration == Time.seconds(5)
    assert plan.segments[0].audio_mode is AiCandidateAudioMode.ORIGINAL
    assert plan.segments[1].audio_mode is AiCandidateAudioMode.SILENT
    assert plan.clips[0].audio_element_ids
    assert plan.clips[1].audio_element_ids == ()
    assert plan.assumptions == ("30s cannot be reached",)
    assert plan.unsupported == ("transitions",)
    assert plan.binding.authorized_asset_ids == ("asset-1", "asset-2")
    assert plan.binding.project_revision == 0
    assert plan.binding.tab_id == "tab-1"
    assert format_exact_seconds(plan.total_duration) == "5"
    # Every Clip keeps a video component with the placement frame-size default.
    for clip in plan.clips:
        video = clip.components[0]
        assert video.video_transform is not None
        assert video.video_transform.scale == Fraction(1, 1)


def test_preview_project_and_apply_request_use_the_same_batch() -> None:
    project = _project()
    plan = _parse(_response([_segment(), _segment(start="5", end="7")]), project)
    operations = candidate_edit_operations(plan)
    assert [type(item) for item in operations] == [
        AddTrackEdit,
        PlaceClipsEdit,
        PlaceClipsEdit,
        SetMainMediaTrackEdit,
    ]
    preview = candidate_preview_project(plan, project=project)
    assert project.timeline.tracks == ()
    assert preview.sequence.main_media_track_id == plan.target_track_id
    track = preview.timeline.get_track(plan.target_track_id)
    assert [clip.id for clip in track.items] == [
        clip.clip_id for clip in plan.clips
    ]
    assert preview.timeline.duration == plan.total_duration
    # The isolation is not a second mutation path: the same primitive produces
    # the same graph the transaction would commit.
    assert create_project_semantic_snapshot(
        build_edit_candidate(project, operations)
    ) == create_project_semantic_snapshot(preview)
    request = build_candidate_edit_request(
        plan, expected=plan.binding.edit_version
    )
    assert isinstance(request, ProjectEditRequest)
    assert request.operations == operations
    assert request.expected == _version()
    assert request.name == "AI rough cut"


def test_silent_segments_still_place_a_video_only_clip() -> None:
    plan = _parse(_response([_segment(audio="silent")]))
    assert plan.uses_audio is False
    assert [item.kind.value for item in plan.clips[0].components] == ["video"]


# -- freshness -------------------------------------------------------------


def test_validation_reports_stale_after_a_revision_only_commit() -> None:
    """A commit that changes no dependent fact keeps the candidate usable."""

    project = _project()
    plan = _parse(_response([_segment()]), project)
    assert validate_candidate_against(plan, snapshot=_snapshot(project)) is None
    # A background media verification moves the revision and the evidence
    # level only: the reviewed candidate is still exactly applicable.
    advanced = _snapshot(project, revision=1)
    assert validate_candidate_against(plan, snapshot=advanced) is None


def test_refresh_advances_only_the_baseline_bookkeeping() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    advanced = _snapshot(project, revision=7)
    refreshed, code = refresh_candidate_plan(plan, snapshot=advanced)
    assert code is None
    assert refreshed.candidate_id == plan.candidate_id
    assert refreshed.binding.project_revision == 7
    # Every reviewed value is the frozen one: no segment, Clip, range, time,
    # audio policy or identity is rebased onto the new baseline.
    assert refreshed.segments == plan.segments
    assert refreshed.clips == plan.clips
    assert refreshed.total_duration == plan.total_duration
    assert refreshed.target_track_id == plan.target_track_id
    assert candidate_edit_operations(refreshed) == candidate_edit_operations(
        plan
    )
    assert build_candidate_edit_request(
        refreshed, expected=advanced.identity.edit_version
    ).expected == advanced.identity.edit_version


def test_media_verification_clears_the_pending_warning_only() -> None:
    provisional = _provisional_project()
    plan = _parse(_response([_segment()]), provisional)
    assert plan.warnings == ("asset-1",)
    assert review_candidate(plan).media_verification_pending is True
    verified = _verified_provisional_project()
    advanced = _snapshot(verified, revision=1)
    assert validate_candidate_against(plan, snapshot=advanced) is None
    refreshed, code = refresh_candidate_plan(
        plan, snapshot=_snapshot(verified, revision=1)
    )
    assert code is None
    assert refreshed.warnings == ()
    assert review_candidate(refreshed).media_verification_pending is False
    assert refreshed.segments == plan.segments
    assert refreshed.clips == plan.clips
    assert candidate_edit_operations(refreshed) == candidate_edit_operations(
        plan
    )


def test_validation_reports_stale_after_a_stream_fact_changes() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    moved = _replace_asset(
        project,
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=Time.seconds(2),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
    )
    assert (
        validate_candidate_against(plan, snapshot=_snapshot(moved, revision=1))
        is AiCandidateErrorCode.STALE
    )


def _camera_streams(
    *,
    duration: Time = Time.seconds(20),
    frame_rate: FrameRate | None = _EDIT_RATE,
    presentation_offset: Time = _OFFSET,
    display_transform: VideoDisplayTransform | None = None,
    unconfirmed_audio: tuple[Time, int] | None = None,
    extra_unconfirmed_audio: int = 0,
) -> tuple[object, ...]:
    """The camera's Streams, optionally with Streams nobody confirmed."""

    streams: list[object] = [
        VideoStream(
            "stream-v",
            duration,
            frame_rate=frame_rate,
            presentation_offset=presentation_offset,
            display_transform=(
                VideoDisplayTransform()
                if display_transform is None
                else display_transform
            ),
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        ),
        AudioStream("stream-a1", duration, 48_000),
    ]
    if unconfirmed_audio is not None:
        extra_duration, extra_sample_rate = unconfirmed_audio
        streams.append(
            AudioStream("stream-unconfirmed", extra_duration, extra_sample_rate)
        )
    for index in range(extra_unconfirmed_audio):
        streams.append(
            AudioStream(
                f"stream-unconfirmed-{index}",
                Time.seconds(3 + index),
                44_100,
            )
        )
    return tuple(streams)


@pytest.mark.parametrize(
    "streams",
    [
        pytest.param(
            _camera_streams(duration=Time.seconds(19)),
            id="duration",
        ),
        pytest.param(
            _camera_streams(frame_rate=FrameRate(24)),
            id="frame_rate",
        ),
        pytest.param(
            _camera_streams(presentation_offset=Time.seconds(3)),
            id="presentation_offset",
        ),
        pytest.param(
            _camera_streams(
                display_transform=VideoDisplayTransform(rotation_degrees_cw=90)
            ),
            id="display_transform",
        ),
    ],
)
def test_validation_reports_stale_for_every_stream_fact(
    streams: tuple[object, ...],
) -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    changed = _replace_asset(project, streams=streams)
    advanced = _snapshot(changed, revision=1)
    assert (
        validate_candidate_against(plan, snapshot=advanced)
        is AiCandidateErrorCode.STALE
    )
    assert (
        refresh_candidate_plan(plan, snapshot=_snapshot(changed, revision=1))[1]
        is AiCandidateErrorCode.STALE
    )


def test_validation_reports_stale_when_the_media_baseline_changes() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    asset = project.get_asset("asset-1")
    replaced = _replace_asset(
        project,
        expected_media_baseline=replace(
            asset.expected_media_baseline, size_bytes=11
        ),
    )
    assert (
        validate_candidate_against(
            plan, snapshot=_snapshot(replaced, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )


def test_an_unconfirmed_stream_is_not_a_dependency_fact() -> None:
    """Only confirmed Streams may refuse a candidate.

    A rough cut can only place confirmed Streams, so an unconfirmed Stream
    appearing, being replaced or being re-observed says nothing about what
    Apply would write.
    """

    base = _replace_asset(
        _project(),
        streams=_camera_streams(
            unconfirmed_audio=(Time.seconds(20), 48_000)
        ),
    )
    plan = _parse(_response([_segment()]), base)
    assert validate_candidate_against(plan, snapshot=_snapshot(base)) is None

    # The unconfirmed Stream is re-observed with different facts and another
    # unconfirmed Stream appears while the request is in flight.
    changed = _replace_asset(
        _project(),
        streams=_camera_streams(
            unconfirmed_audio=(Time.seconds(9), 44_100),
            extra_unconfirmed_audio=2,
        ),
    )
    advanced = _snapshot(changed, revision=5)
    assert validate_candidate_against(plan, snapshot=advanced) is None
    refreshed, code = refresh_candidate_plan(plan, snapshot=advanced)
    assert code is None
    assert refreshed.binding.project_revision == 5
    assert refreshed.warnings == plan.warnings
    assert refreshed.segments == plan.segments
    assert refreshed.clips == plan.clips
    assert candidate_edit_operations(refreshed) == candidate_edit_operations(
        plan
    )

    # A confirmed Stream fact still refuses the same candidate.
    for streams in (
        _camera_streams(
            duration=Time.seconds(19),
            unconfirmed_audio=(Time.seconds(9), 44_100),
        ),
        _camera_streams(
            display_transform=VideoDisplayTransform(rotation_degrees_cw=90),
            unconfirmed_audio=(Time.seconds(9), 44_100),
        ),
    ):
        confirmed_changed = _replace_asset(_project(), streams=streams)
        assert (
            validate_candidate_against(
                plan, snapshot=_snapshot(confirmed_changed, revision=5)
            )
            is AiCandidateErrorCode.STALE
        )


def test_validation_reports_stale_after_a_relink_or_rename() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    relinked = _replace_asset(
        project,
        semantic_media_target=local_media_target("media/other-camera.mov"),
    )
    assert (
        validate_candidate_against(
            plan, snapshot=_snapshot(relinked, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )
    # The Clip name of a rough cut comes from the Asset display name, so a
    # rename changes what the reviewed candidate would write.
    renamed = _replace_asset(
        project,
        user_metadata=AssetUserMetadata(display_name="Renamed camera"),
    )
    assert (
        validate_candidate_against(
            plan, snapshot=_snapshot(renamed, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )


def test_validation_reports_stale_after_the_target_gains_content() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    preview = candidate_preview_project(plan, project=project)
    # Committing the candidate makes its own target no longer empty.
    assert preview.timeline.get_track(plan.target_track_id).items
    assert (
        validate_candidate_against(plan, snapshot=_snapshot(preview))
        is AiCandidateErrorCode.TARGET_SEQUENCE_NOT_EMPTY
    )


def test_validation_reports_stale_when_the_authorized_asset_disappears() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    trimmed = project._clone_for_edit()
    trimmed.remove_asset("asset-1")
    assert (
        validate_candidate_against(plan, snapshot=_snapshot(trimmed))
        is AiCandidateErrorCode.STALE
    )


def test_validation_reports_stale_when_the_edit_rate_changes() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    changed = Project.create(
        name="Rough cut",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(30), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    for asset in project.assets:
        changed._replace_assets((*changed.assets, asset))
    assert (
        validate_candidate_against(plan, snapshot=_snapshot(changed))
        is AiCandidateErrorCode.STALE
    )


def test_snapshot_rejects_a_project_from_another_identity() -> None:
    project = _project()
    snapshot = _snapshot(project)
    assert isinstance(snapshot, AiCandidateSnapshot)
    with pytest.raises(ValueError):
        AiCandidateSnapshot(
            identity=snapshot.identity,
            project=make_other_project(),
        )


def make_other_project() -> Project:
    return Project.create(
        name="Other",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-2",
        sequence_id="sequence-2",
        timeline_id="timeline-2",
    )


# -- session runtime -------------------------------------------------------


def test_owner_applies_a_candidate_at_most_once() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    owner = AiCandidateOwner()
    status = owner.present(plan)
    assert status.can_apply is True
    assert owner.begin_apply("other-candidate") is AiCandidateErrorCode.STALE
    assert owner.begin_apply(plan.candidate_id) is None
    owner.mark_applied(plan.candidate_id)
    assert owner.status.applied is True
    assert owner.status.can_apply is False
    assert (
        owner.begin_apply(plan.candidate_id) is AiCandidateErrorCode.APPLIED
    )


def test_owner_blocks_rather_than_revives_a_stale_candidate() -> None:
    provisional = _provisional_project()
    plan = _parse(_response([_segment()]), provisional)
    owner = AiCandidateOwner()
    owner.present(plan)
    # A completed verification is a baseline advance, not a change of facts.
    owner.refresh(
        snapshot=_snapshot(_verified_provisional_project(), revision=1)
    )
    assert owner.status.blocked is None
    assert owner.status.plan.clips == plan.clips
    assert owner.status.plan.warnings == ()
    moved = _replace_asset(
        _verified_provisional_project(),
        user_metadata=AssetUserMetadata(display_name="Renamed camera"),
    )
    owner.refresh(snapshot=_snapshot(moved, revision=3))
    status = owner.status
    assert status.blocked is AiCandidateErrorCode.STALE
    assert status.can_apply is False
    # The reviewed value stays readable, it is just not applicable.
    assert status.plan.candidate_id == plan.candidate_id
    # Re-evaluation always uses the snapshot it is given: the same changed
    # facts keep the candidate blocked instead of reviving it.
    owner.refresh(snapshot=_snapshot(moved, revision=3))
    assert owner.status.blocked is AiCandidateErrorCode.STALE


def test_an_owner_refresh_advances_the_candidate_baseline() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    owner = AiCandidateOwner()
    owner.present(plan)
    status = owner.refresh(snapshot=_snapshot(project, revision=2))
    assert status.blocked is None
    assert status.can_apply is True
    assert status.plan is not plan
    assert status.plan.candidate_id == plan.candidate_id
    assert status.plan.binding.project_revision == 2
    assert status.plan.segments == plan.segments
    assert status.plan.clips == plan.clips
    assert owner.begin_apply(plan.candidate_id) is None


def test_owner_rejects_and_closes() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    owner = AiCandidateOwner()
    owner.present(plan)
    assert owner.set_preview_active(True).preview_active is True
    status = owner.reject()
    assert status.rejected is True
    assert status.preview_active is False
    assert owner.begin_apply(plan.candidate_id) is AiCandidateErrorCode.REJECTED
    owner.close()
    assert owner.status.plan is None
    with pytest.raises(AiCandidateError):
        owner.present(plan)


def test_candidate_plan_requires_a_real_project_build() -> None:
    project = _project()
    plan = _parse(
        _response([_segment(start="1", end="4")]),
        project,
    )
    with pytest.raises(AiCandidateError) as error:
        # A source range that ends past the Stream is refused, not clamped.
        parse_candidate_response(
            _response([_segment(start="18", end="40")]),
            context=_context(project),
            project=project,
            request_id="request-1",
        )
    assert error.value.code is AiCandidateErrorCode.RANGE_OUT_OF_BOUNDS


def test_a_rejected_batch_leaves_the_project_untouched() -> None:
    """The batch is all-or-nothing: a Core rejection never half-applies."""

    project = _project()
    plan = _parse(_response([_segment(), _segment(start="5", end="7")]), project)
    operations = candidate_edit_operations(plan)
    # Two Clips at the same time on the same Track is an overlap Core refuses.
    conflicting = tuple(
        PlaceClipsEdit(
            components=operation.components,
            clip_id=operation.clip_id,
            name=operation.name,
            track_id=operation.track_id,
            at=Time.zero(),
            primary_element_id=operation.primary_element_id,
        )
        if isinstance(operation, PlaceClipsEdit)
        else operation
        for operation in operations
    )
    before = create_project_semantic_snapshot(project)
    with pytest.raises(CoreError):
        build_edit_candidate(project, conflicting)
    assert create_project_semantic_snapshot(project) == before
    assert project.timeline.tracks == ()
