"""AI Candidate Edit Plan domain: parse, validate, preview and apply request.

These tests pin the local authority of the sequential rough cut: only the
authorized Assets of one tab may be used, every identity/baseline/revision fact
is minted locally, a malformed or illegal answer is refused whole, the isolated
preview Project and the committed batch are produced by the same primitive, and
the session runtime can apply a candidate at most once.
"""

from __future__ import annotations

import json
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
    resolve_candidate_snapshot,
    resolve_candidate_target,
    validate_candidate_against,
)
from movix.core import (
    AudioStream,
    create_project_semantic_snapshot,
    ContainerStreamBinding,
    CoreError,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TrackKind,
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


def test_validation_reports_stale_after_the_baseline_moves() -> None:
    project = _project()
    plan = _parse(_response([_segment()]), project)
    assert validate_candidate_against(plan, snapshot=_snapshot(project)) is None
    assert (
        validate_candidate_against(plan, snapshot=_snapshot(project, revision=1))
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
    project = _project()
    plan = _parse(_response([_segment()]), project)
    owner = AiCandidateOwner()
    owner.present(plan)
    owner.refresh(snapshot=_snapshot(project, revision=3))
    status = owner.status
    assert status.blocked is AiCandidateErrorCode.STALE
    assert status.can_apply is False
    assert status.plan is plan
    # Re-evaluation always uses the snapshot it is given: the same stale
    # baseline keeps the candidate blocked instead of reviving it.
    owner.refresh(snapshot=_snapshot(project, revision=3))
    assert owner.status.blocked is AiCandidateErrorCode.STALE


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
