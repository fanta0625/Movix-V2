"""AI incremental Timeline candidate: context, parse, expand, preview and apply.

These tests pin the local authority of an edit to an existing, non-empty
Timeline: only the authorized Clips/Tracks may be touched, every identity and
baseline fact is minted locally, a malformed, forged, conflicting or illegal
answer refuses the whole candidate, the isolated preview and the committed batch
are produced by the same expansion, and Apply is one editing transaction.
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    AiCandidateError,
    AiCandidateErrorCode,
    AiCandidateKind,
    AiCandidateOwner,
    build_candidate_edit_request,
    candidate_edit_operations,
    candidate_kind,
    candidate_preview_project,
    refresh_candidate_plan,
    resolve_candidate_snapshot,
    validate_candidate_against,
)
from movix.app._ai_incremental_candidate import (
    INCREMENTAL_SCHEMA,
    MAX_INCREMENTAL_OPERATIONS,
    MAX_TIMELINE_CLIPS,
    AiIncrementalOperationKind,
    build_incremental_request_context,
    parse_incremental_response,
    resolve_incremental_target,
    review_incremental_candidate,
    validate_incremental_candidate_against,
)
from movix.app.project_session import (
    DocumentSourceKind,
    _StageProjectSessionRequest,
    _stage_project_session,
)
from movix.core import (
    PROJECT_JSON_SCHEMA,
    Asset,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    MediaValidationRecord,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.core._clip import ElementKind
from movix.core._placement import PlacementComponent
from movix.editing import (
    ProjectEditRequest,
    SetTrackLockEdit,
    AddTrackEdit,
    DeleteClipEdit,
    MoveClipEdit,
    MoveClipsEdit,
    PlaceClipsEdit,
    ProjectEditVersion,
    SetMainMediaTrackEdit,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
    build_edit_candidate,
)

from tests.core.support import local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(25)


# -- fixtures --------------------------------------------------------------


def _project() -> Project:
    project = Project.create(
        name="Incremental",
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
            presentation_offset=Time.zero(),
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    return project


def _component(
    element_id: str,
    kind: ElementKind,
    at: Time,
    duration: Time,
) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "stream-v" if kind is ElementKind.VIDEO else "stream-a1",
        kind,
        TimeRange(at, duration),
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(20),
    )


def _two_clips(project: Project) -> Project:
    """One Media track with two placed Clip/Element groups (2 s and 4 s)."""

    operations = (
        AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
        # Confirming the main track compacts it, so it happens before placement:
        # these fixtures describe an explicit gap before `clip-2`.
        SetMainMediaTrackEdit("track-1"),
        PlaceClipsEdit(
            components=(
                _component("el-v1", ElementKind.VIDEO, Time.zero(), Time.seconds(2)),
                _component("el-a1", ElementKind.AUDIO, Time.zero(), Time.seconds(2)),
            ),
            clip_id="clip-1",
            name="First",
            track_id="track-1",
            at=Time.zero(),
            primary_element_id="el-v1",
        ),
        PlaceClipsEdit(
            components=(
                _component("el-v2", ElementKind.VIDEO, Time.seconds(4), Time.seconds(4)),
                _component("el-a2", ElementKind.AUDIO, Time.seconds(4), Time.seconds(4)),
            ),
            clip_id="clip-2",
            name="Second",
            track_id="track-1",
            at=Time.seconds(3),
            primary_element_id="el-v2",
        ),
    )
    return build_edit_candidate(project, operations)


def _version(revision: int = 0) -> ProjectEditVersion:
    return ProjectEditVersion(
        "session-1", "project-1", "sequence-1", "timeline-1", revision
    )


def _snapshot(project: Project, *, revision: int = 0):
    return resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project,
        edit_version=_version(revision),
    )


def _context(
    project: Project,
    *,
    scope: AiAssetContextScope = AiAssetContextScope.PROJECT,
    selected: tuple[str, ...] = (),
):
    target = resolve_incremental_target(
        _snapshot(project), scope=scope, selected_asset_ids=selected
    )
    return build_incremental_request_context(
        target=target, scope=scope, selected_asset_ids=selected
    )


def _clip(context, clip_id: str):
    return next(item for item in context.clips if item.clip_id == clip_id)


def _record(clip) -> dict[str, str]:
    from movix.app._ai_incremental_candidate import format_exact_seconds

    return {
        "start": format_exact_seconds(clip.record_range.start),
        "duration": format_exact_seconds(clip.record_range.duration),
    }


def _response(context, operations: list[dict[str, object]], **extra) -> str:
    document = {
        "schema": INCREMENTAL_SCHEMA,
        "authorization_id": context.authorization_id,
        "target": {
            "project_id": context.binding.project_id,
            "sequence_id": context.binding.sequence_id,
            "timeline_id": context.binding.graph_id,
            "editing_version": context.binding.project_revision,
        },
        "operations": operations,
        "assumptions": extra.get("assumptions", []),
        "unsupported": extra.get("unsupported", []),
        "warnings": extra.get("warnings", []),
    }
    return "Here is the edit.\n\n```json\n" + json.dumps(document) + "\n```"


def _parse(text: str, project: Project, context=None):
    context = _context(project) if context is None else context
    return parse_incremental_response(
        text, context=context, project=project, request_id="request-1"
    )


def _trim_end(context, clip_id: str, new_end: str) -> dict[str, object]:
    clip = _clip(context, clip_id)
    return {
        "id": f"op-{clip_id}",
        "kind": "trim_end",
        "clip_id": clip_id,
        "track_id": clip.track_id,
        "record_range": _record(clip),
        "new_record_end": new_end,
    }


# -- authorization context -------------------------------------------------


def test_context_carries_only_authorized_timeline_structure() -> None:
    project = _two_clips(_project())
    editor = project.edit_timeline("timeline-1")
    # An empty Media Track is described (the model must know it exists) but
    # owns no Clip, so it is not an operation target either.
    editor.add_track(track_id="track-empty", name="M2", kind=TrackKind.MEDIA)
    context = _context(project)
    assert context.binding.authorized_clip_ids == ("clip-1", "clip-2")
    assert context.binding.authorized_track_ids == ("track-1",)
    assert set(context.binding.authorized_track_ids) == {"track-1"}
    payload = json.loads(
        context.prompt.split(
            "AUTHORIZED TIMELINE AND CLIP CONTEXT (JSON, "
            f"{INCREMENTAL_SCHEMA}):\n",
            1,
        )[1]
    )
    assert payload["read_only"] is True
    assert payload["target"]["editing_version"] == 0
    assert payload["target"]["edit_rate"] == "25/1"
    assert [item["track_id"] for item in payload["tracks"]] == [
        "track-1",
        "track-empty",
    ]
    assert [item["clip_id"] for item in payload["clips"]] == ["clip-1", "clip-2"]
    element = payload["clips"][0]["elements"][0]
    assert element["kind"] == "video"
    assert element["source_start_seconds"] == "0"
    # Nothing about the Workspace, the file or unselected assets may leave.
    assert "path" not in context.prompt.lower() or "media/camera" not in (
        context.prompt
    )
    assert "camera.mov" not in context.prompt
    assert "selection" not in payload
    assert payload["authorized"]["asset_ids"] == ["asset-1"]
    assert "watched" in context.prompt


def test_context_omits_assets_when_the_scope_authorizes_none() -> None:
    project = _two_clips(_project())
    context = _context(project, scope=AiAssetContextScope.NONE)
    payload = json.loads(
        context.prompt.split("CONTEXT (JSON, ", 1)[1].split("):\n", 1)[1]
    )
    assert "assets" not in payload
    assert payload["authorized"]["asset_ids"] == []
    assert context.asset_count == 0


def test_context_rejects_a_scope_change_after_the_target_was_frozen() -> None:
    project = _two_clips(_project())
    target = resolve_incremental_target(
        _snapshot(project), scope=AiAssetContextScope.NONE
    )
    with pytest.raises(AiCandidateError) as error:
        build_incremental_request_context(
            target=target, scope=AiAssetContextScope.PROJECT
        )
    assert error.value.code is AiCandidateErrorCode.UNAUTHORIZED_ASSET


def test_target_requires_a_non_empty_timeline() -> None:
    with pytest.raises(AiCandidateError) as error:
        resolve_incremental_target(
            _snapshot(_project()), scope=AiAssetContextScope.PROJECT
        )
    assert error.value.code is AiCandidateErrorCode.TARGET_SEQUENCE_EMPTY


def test_target_refuses_a_timeline_with_only_locked_media_tracks() -> None:
    project = _two_clips(_project())
    editor = project.edit_timeline("timeline-1")
    editor.set_track_locked("track-1", True)
    with pytest.raises(AiCandidateError) as error:
        resolve_incremental_target(
            _snapshot(project), scope=AiAssetContextScope.PROJECT
        )
    assert error.value.code is AiCandidateErrorCode.TARGET_TRACK_LOCKED


def test_authorized_analysis_is_carried_as_read_only_basis() -> None:
    from movix.app._ai_visual_analysis import (
        build_visual_context,
        build_visual_sampling_plan,
        parse_visual_analysis,
    )

    from tests.app.test_ai_visual_analysis import (
        _ENDPOINT,
        _VISION_MODEL,
        _full_response,
        _samples,
    )

    project = _two_clips(_project())
    target = resolve_incremental_target(
        _snapshot(project), scope=AiAssetContextScope.PROJECT
    )
    plan = build_visual_sampling_plan(
        _snapshot(project),
        scope=AiAssetContextScope.PROJECT,
        selected_asset_ids=(),
        vision_model=_VISION_MODEL,
        endpoint=_ENDPOINT,
    )
    visual_context = build_visual_context(_samples(plan))
    analysis = parse_visual_analysis(
        _full_response(visual_context),
        context=visual_context,
        project=project,
        request_id="analysis-1",
    )
    context = build_incremental_request_context(
        target=target, scope=AiAssetContextScope.PROJECT, analysis=analysis
    )
    payload = json.loads(
        context.prompt.split("CONTEXT (JSON, ", 1)[1].split("):\n", 1)[1]
    )
    assert "analysis" in payload
    assert "representative frames" in context.prompt
    parsed = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    review = review_incremental_candidate(parsed)
    assert review.analysis_asset_count >= 1
    assert review.analysis_frame_count >= 1
    assert review.analysis_assets[0].description
    assert review.analysis_assets[0].frame_count >= 1


def test_context_budget_is_refused_not_truncated() -> None:
    project = _project()
    operations = [
        AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
    ]
    frame = Time.seconds(Fraction(1, 25))
    for index in range(MAX_TIMELINE_CLIPS + 1):
        at = Time.seconds(Fraction(index, 25))
        operations.append(
            PlaceClipsEdit(
                components=(
                    _component(f"el-{index}", ElementKind.VIDEO, at, frame),
                ),
                clip_id=f"clip-{index}",
                name=f"Clip {index}",
                track_id="track-1",
                at=at,
                primary_element_id=f"el-{index}",
            )
        )
    many = build_edit_candidate(project, tuple(operations))
    with pytest.raises(AiCandidateError) as error:
        resolve_incremental_target(
            _snapshot(many), scope=AiAssetContextScope.PROJECT
        )
    assert error.value.code is AiCandidateErrorCode.TIMELINE_CONTEXT_LIMIT


# -- legal plans -----------------------------------------------------------


def test_legal_trim_plan_parses_into_one_expanded_batch() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    assert plan.kind is AiCandidateKind.TIMELINE_EDIT
    assert plan.operations[0].kind is AiIncrementalOperationKind.TRIM_END
    assert plan.edits == (TrimClipEndEdit("clip-2", Time.seconds(5)),)
    # The base candidate owner treats both formats uniformly.
    assert candidate_edit_operations(plan) == plan.edits
    assert candidate_kind(plan) is AiCandidateKind.TIMELINE_EDIT
    preview = candidate_preview_project(plan, project=project)
    assert preview.timeline.get_clip("clip-2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(2)
    )
    review = review_incremental_candidate(plan)
    operation = review.operations[0]
    assert operation.kind == "trim_end"
    assert operation.changes[0].record_before == "3 - 7"
    assert operation.changes[0].record_after == "3 - 5"
    assert "bound" in operation.changes[0].binding
    assert operation.creates_gap is False


def test_trim_start_keeps_the_source_window_aligned() -> None:
    project = _two_clips(_project())
    context = _context(project)
    clip = _clip(context, "clip-2")
    document = {
        "id": "op-1",
        "kind": "trim_start",
        "clip_id": "clip-2",
        "track_id": "track-1",
        "record_range": _record(clip),
        "new_record_start": "4",
    }
    plan = _parse(_response(context, [document]), project, context)
    assert plan.edits == (TrimClipStartEdit("clip-2", Time.seconds(4)),)


def test_delete_range_keeps_both_residues_and_reports_the_gap() -> None:
    project = _two_clips(_project())
    context = _context(project)
    clip = _clip(context, "clip-2")
    document = {
        "id": "op-1",
        "kind": "delete_range",
        "clip_id": "clip-2",
        "track_id": "track-1",
        "record_range": _record(clip),
        "range": {"start": "4", "end": "5"},
    }
    plan = _parse(_response(context, [document]), project, context)
    operation = plan.operations[0]
    # Two splits and one delete, with minted identities frozen in the plan.
    assert len(operation.minted) == 2
    middle, tail = operation.minted
    assert plan.edits == (
        SplitClipEdit(
            "clip-2",
            Time.seconds(4),
            new_clip_id=middle.clip_id,
            new_element_ids=middle.element_ids,
        ),
        SplitClipEdit(
            middle.clip_id,
            Time.seconds(5),
            new_clip_id=tail.clip_id,
            new_element_ids=tail.element_ids,
        ),
        DeleteClipEdit(middle.clip_id),
    )
    preview = candidate_preview_project(plan, project=project)
    assert {
        clip.id: clip.timeline_range
        for clip in preview.timeline.get_track("track-1").items
    } == {
        "clip-1": TimeRange(Time.zero(), Time.seconds(2)),
        "clip-2": TimeRange(Time.seconds(3), Time.seconds(1)),
        tail.clip_id: TimeRange(Time.seconds(5), Time.seconds(2)),
    }
    review = review_incremental_candidate(plan).operations[0]
    assert review.creates_gap is True
    # The fixture already has a 1 s gap before `clip-2`; the cut adds another.
    assert review.gap_before == "1"
    assert review.gap_after == "2"
    assert review.changes[0].record_after == "3 - 4 + 5 - 7"
    assert "each kept Clip" in review.changes[0].binding


def test_keep_clips_deletes_only_the_enumerated_candidates() -> None:
    project = _two_clips(_project())
    context = _context(project)
    document = {
        "id": "op-1",
        "kind": "keep_clips",
        "track_id": "track-1",
        "candidate_clip_ids": ["clip-1", "clip-2"],
        "keep_clip_ids": ["clip-2"],
    }
    plan = _parse(_response(context, [document]), project, context)
    assert plan.edits == (DeleteClipEdit("clip-1"),)
    review = review_incremental_candidate(plan).operations[0]
    assert review.changes[0].record_after == "removed"
    assert review.creates_gap is True


def test_keep_clips_never_deletes_an_unnamed_clip() -> None:
    """Only enumerated candidates may be removed, even on an authorized track."""

    project = _two_clips(_project())
    context = _context(project)
    document = {
        "id": "op-1",
        "kind": "keep_clips",
        "track_id": "track-1",
        # `clip-1` is deliberately not a candidate for removal.
        "candidate_clip_ids": ["clip-2"],
        "keep_clip_ids": ["clip-2"],
    }
    with pytest.raises(AiCandidateError) as error:
        _parse(_response(context, [document]), project, context)
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION


def test_move_clip_stays_on_its_own_track() -> None:
    project = _two_clips(_project())
    context = _context(project)
    clip = _clip(context, "clip-1")
    document = {
        "id": "op-1",
        "kind": "move_clip",
        "clip_id": "clip-1",
        "track_id": "track-1",
        "record_range": _record(clip),
        "new_record_start": "10",
    }
    plan = _parse(_response(context, [document]), project, context)
    assert plan.edits == (MoveClipEdit("clip-1", "track-1", Time.seconds(10)),)
    review = review_incremental_candidate(plan).operations[0]
    assert review.changes[0].record_after == "10 - 12"
    assert review.creates_gap is True


def test_close_gap_moves_only_the_named_track_and_states_the_others() -> None:
    project = _project()
    operations = (
        AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
        AddTrackEdit(kind=TrackKind.MEDIA, name="M2", track_id="track-2"),
        SetMainMediaTrackEdit("track-1"),
        PlaceClipsEdit(
            components=(_component("el-v1", ElementKind.VIDEO, Time.zero(), Time.seconds(2)),),
            clip_id="clip-1",
            name="First",
            track_id="track-1",
            at=Time.zero(),
            primary_element_id="el-v1",
        ),
        PlaceClipsEdit(
            components=(_component("el-v2", ElementKind.VIDEO, Time.seconds(2), Time.seconds(2)),),
            clip_id="clip-2",
            name="Second",
            track_id="track-1",
            at=Time.seconds(4),
            primary_element_id="el-v2",
        ),
        PlaceClipsEdit(
            components=(_component("el-v3", ElementKind.VIDEO, Time.seconds(6), Time.seconds(2)),),
            clip_id="clip-3",
            name="Other",
            track_id="track-2",
            at=Time.seconds(6),
            primary_element_id="el-v3",
        ),
        PlaceClipsEdit(
            components=(_component("el-v4", ElementKind.VIDEO, Time.seconds(8), Time.seconds(2)),),
            clip_id="clip-4",
            name="Tail",
            track_id="track-1",
            at=Time.seconds(7),
            primary_element_id="el-v4",
        ),
    )
    project = build_edit_candidate(project, operations)
    context = _context(project)
    document = [
        {
            "id": "delete",
            "kind": "delete_clip",
            "clip_id": "clip-2",
            "track_id": "track-1",
            "record_range": {"start": "4", "duration": "2"},
        },
        {
            "id": "gap",
            "kind": "close_gap",
            "track_id": "track-1",
            "depends_on": ["delete"],
        },
    ]
    plan = _parse(_response(context, document), project, context)
    assert len(plan.edits) == 2
    assert isinstance(plan.edits[1], MoveClipsEdit)
    preview = candidate_preview_project(plan, project=project)
    assert preview.timeline.get_clip("clip-1").timeline_range == TimeRange(
        Time.zero(), Time.seconds(2)
    )
    assert preview.timeline.get_clip("clip-3").timeline_range == TimeRange(
        Time.seconds(6), Time.seconds(2)
    )
    assert preview.timeline.get_clip("clip-4").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(2)
    )
    review = review_incremental_candidate(plan).operations[1]
    assert review.closes_gap is True
    assert review.gap_before == "5"
    assert review.gap_after == "0"
    assert review.unshifted_tracks == ("M2",)


# -- refusals --------------------------------------------------------------


def _refusal(project, context, operations, code, **extra) -> None:
    with pytest.raises(AiCandidateError) as error:
        _parse(_response(context, operations, **extra), project, context)
    assert error.value.code is code
    assert error.value.item_index is None or isinstance(
        error.value.item_index, int
    )


def test_unknown_fields_and_missing_fields_refuse_the_whole_plan() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operation = _trim_end(context, "clip-2", "5")
    operation["extra"] = 1
    _refusal(project, context, [operation], AiCandidateErrorCode.UNKNOWN_FIELD)
    operation = _trim_end(context, "clip-2", "5")
    del operation["new_record_end"]
    _refusal(project, context, [operation], AiCandidateErrorCode.MISSING_FIELD)
    operation = _trim_end(context, "clip-2", "5")
    operation["new_record_end"] = 5
    _refusal(project, context, [operation], AiCandidateErrorCode.FIELD_TYPE)
    _refusal(project, context, [], AiCandidateErrorCode.OPERATION_EMPTY)
    _refusal(
        project,
        context,
        [_trim_end(context, "clip-2", "5")] * (MAX_INCREMENTAL_OPERATIONS + 1),
        AiCandidateErrorCode.OPERATION_LIMIT,
    )


def test_forged_or_unknown_identity_refuses_the_whole_plan() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operation = _trim_end(context, "clip-2", "5")
    operation["clip_id"] = "clip-ghost"
    _refusal(project, context, [operation], AiCandidateErrorCode.UNKNOWN_CLIP)
    operation = _trim_end(context, "clip-2", "5")
    operation["track_id"] = "track-ghost"
    _refusal(project, context, [operation], AiCandidateErrorCode.TRACK_MISMATCH)
    operation = _trim_end(context, "clip-2", "5")
    operation["record_range"] = {"start": "0", "duration": "4"}
    _refusal(
        project,
        context,
        [operation],
        AiCandidateErrorCode.CLIP_RANGE_MISMATCH,
    )
    operation = _trim_end(context, "clip-2", "5")
    operation["kind"] = "reorder_everything"
    _refusal(project, context, [operation], AiCandidateErrorCode.UNKNOWN_OPERATION)


def test_unauthorized_clip_on_a_locked_track_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    editor = project.edit_timeline("timeline-1")
    editor.set_track_locked("track-1", True)
    operation = {
        "id": "op-1",
        "kind": "delete_clip",
        "clip_id": "clip-1",
        "track_id": "track-1",
        "record_range": {"start": "0", "duration": "2"},
    }
    with pytest.raises(AiCandidateError) as error:
        _parse(_response(context, [operation]), project, context)
    # The Project moved after the context was frozen, so nothing is parsed.
    assert error.value.code is AiCandidateErrorCode.STALE


def test_locked_target_track_in_the_frozen_context_is_refused() -> None:
    project = _project()
    operations = (
        AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
        AddTrackEdit(kind=TrackKind.MEDIA, name="M2", track_id="track-2"),
        PlaceClipsEdit(
            components=(_component("el-v1", ElementKind.VIDEO, Time.zero(), Time.seconds(2)),),
            clip_id="clip-1",
            name="First",
            track_id="track-1",
            at=Time.zero(),
            primary_element_id="el-v1",
        ),
        PlaceClipsEdit(
            components=(_component("el-v2", ElementKind.VIDEO, Time.seconds(4), Time.seconds(2)),),
            clip_id="clip-2",
            name="Second",
            track_id="track-2",
            at=Time.seconds(4),
            primary_element_id="el-v2",
        ),
        SetMainMediaTrackEdit("track-1"),
    )
    project = build_edit_candidate(project, operations)
    # A locked Media Track is described to the model but never authorized, so a
    # plan that changes it cannot even be reviewed.
    editor = project.edit_timeline("timeline-1")
    editor.set_track_locked("track-2", True)
    context = _context(project)
    operation = {
        "id": "op-1",
        "kind": "delete_clip",
        "clip_id": "clip-2",
        "track_id": "track-2",
        "record_range": {"start": "4", "duration": "2"},
    }
    with pytest.raises(AiCandidateError) as error:
        _parse(_response(context, [operation]), project, context)
    assert error.value.code is AiCandidateErrorCode.TARGET_TRACK_LOCKED


def test_illegal_ranges_refuse_the_whole_plan() -> None:
    project = _two_clips(_project())
    context = _context(project)
    clip = _clip(context, "clip-2")
    base = {
        "id": "op-1",
        "kind": "delete_range",
        "clip_id": "clip-2",
        "track_id": "track-1",
        "record_range": _record(clip),
    }
    _refusal(
        project,
        context,
        [dict(base, range={"start": "4.02", "end": "5"})],
        AiCandidateErrorCode.RANGE_NOT_ALIGNED,
    )
    _refusal(
        project,
        context,
        [dict(base, range={"start": "2", "end": "5"})],
        AiCandidateErrorCode.ILLEGAL_RANGE,
    )
    _refusal(
        project,
        context,
        [dict(base, range={"start": "5", "end": "4"})],
        AiCandidateErrorCode.ILLEGAL_RANGE,
    )
    _refusal(
        project,
        context,
        [_trim_end(context, "clip-1", "0")],
        AiCandidateErrorCode.ILLEGAL_RANGE,
    )


def test_conflicts_duplicates_and_open_dependencies_are_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    _refusal(
        project,
        context,
        [
            _trim_end(context, "clip-2", "5"),
            dict(_trim_end(context, "clip-2", "6"), id="op-2"),
        ],
        AiCandidateErrorCode.OPERATION_CONFLICT,
    )
    _refusal(
        project,
        context,
        [
            dict(_trim_end(context, "clip-2", "5"), id="same"),
            dict(_trim_end(context, "clip-1", "1"), id="same"),
        ],
        AiCandidateErrorCode.DUPLICATE_OPERATION,
    )
    _refusal(
        project,
        context,
        [
            dict(
                _trim_end(context, "clip-2", "5"),
                depends_on=["ghost"],
            )
        ],
        AiCandidateErrorCode.UNKNOWN_DEPENDENCY,
    )
    _refusal(
        project,
        context,
        [{"id": "gap", "kind": "close_gap", "track_id": "track-1"}],
        AiCandidateErrorCode.DEPENDENCY_ORDER,
    )
    _refusal(
        project,
        context,
        [
            {
                "id": "gap",
                "kind": "close_gap",
                "track_id": "track-1",
                "depends_on": ["later"],
            },
            dict(_trim_end(context, "clip-2", "5"), id="later"),
        ],
        AiCandidateErrorCode.UNKNOWN_DEPENDENCY,
    )


def test_overlapping_layout_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    clip = _clip(context, "clip-1")
    _refusal(
        project,
        context,
        [
            {
                "id": "op-1",
                "kind": "move_clip",
                "clip_id": "clip-1",
                "track_id": "track-1",
                "record_range": _record(clip),
                "new_record_start": "2",
            }
        ],
        AiCandidateErrorCode.ILLEGAL_LAYOUT,
    )


def test_forged_baseline_or_authorization_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    document = json.loads(_response(context, [_trim_end(context, "clip-2", "5")]).split("```json\n")[1].split("\n```")[0])
    document["authorization_id"] = "0" * 64
    with pytest.raises(AiCandidateError) as error:
        _parse("```json\n" + json.dumps(document) + "\n```", project, context)
    assert error.value.code is AiCandidateErrorCode.AUTHORIZATION_MISMATCH
    document = json.loads(_response(context, [_trim_end(context, "clip-2", "5")]).split("```json\n")[1].split("\n```")[0])
    document["target"]["editing_version"] = 9
    with pytest.raises(AiCandidateError) as error:
        _parse("```json\n" + json.dumps(document) + "\n```", project, context)
    assert error.value.code is AiCandidateErrorCode.STALE
    document = json.loads(_response(context, [_trim_end(context, "clip-2", "5")]).split("```json\n")[1].split("\n```")[0])
    document["unknown"] = 1
    with pytest.raises(AiCandidateError) as error:
        _parse("```json\n" + json.dumps(document) + "\n```", project, context)
    assert error.value.code is AiCandidateErrorCode.UNKNOWN_FIELD


def test_a_project_change_after_the_freeze_is_stale() -> None:
    project = _two_clips(_project())
    context = _context(project)
    changed = build_edit_candidate(
        project, (TrimClipEndEdit("clip-1", Time.seconds(1)),)
    )
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _response(context, [_trim_end(context, "clip-2", "5")]),
            changed,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.STALE


# -- freshness and the single owner ---------------------------------------


def test_plan_is_stale_after_any_project_or_identity_change() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    assert validate_incremental_candidate_against(
        plan, snapshot=_snapshot(project)
    ) is None
    assert validate_candidate_against(plan, snapshot=_snapshot(project)) is None
    changed = build_edit_candidate(
        project, (DeleteClipEdit("clip-1"),)
    )
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(changed, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )
    other_tab = resolve_candidate_snapshot(
        tab_id="tab-2",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project,
        edit_version=_version(),
    )
    assert (
        validate_incremental_candidate_against(plan, snapshot=other_tab)
        is AiCandidateErrorCode.STALE
    )
    locked = build_edit_candidate(
        project, (SetTrackLockEdit("track-1", True),)
    )
    editor = locked.edit_timeline("timeline-1")
    editor.set_track_locked("track-1", True)
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(locked)
        )
        is AiCandidateErrorCode.TARGET_TRACK_LOCKED
    )


def test_a_revision_only_commit_keeps_the_candidate_usable() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(project, revision=4)
        )
        is None
    )
    refreshed, code = refresh_candidate_plan(
        plan, snapshot=_snapshot(project, revision=4)
    )
    assert code is None
    assert refreshed.binding.project_revision == 4
    assert refreshed.edits == plan.edits
    assert refreshed.operations == plan.operations


def _provisional_project() -> Project:
    """The incremental Project while asset-1's cadence is only an index."""

    project = _project()
    asset = project.get_asset("asset-1")
    clone = project._clone_for_edit()
    clone._replace_asset(
        asset_id=asset.id,
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=(
                VideoStream(
                    "stream-v",
                    Time.seconds(20),
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
                AudioStream("stream-a1", Time.seconds(20), 48_000),
            ),
            expected_media_baseline=video_baseline_for(
                duration=Time.seconds(20)
            ),
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            validation=MediaValidationRecord.pending(_EDIT_RATE),
        ),
    )
    return clone


def test_a_media_verification_does_not_stale_the_candidate() -> None:
    provisional = _two_clips(_provisional_project())
    verified = _two_clips(_project())
    context = _context(provisional)
    text = _response(context, [_trim_end(context, "clip-2", "5")])
    plan = _parse(text, provisional, context)
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(verified, revision=1)
        )
        is None
    )
    # The finished answer still belongs to the verified baseline: the
    # authorization identity covers the facts, not the evidence level.
    reparsed = _parse(text, verified, context)
    assert reparsed.edits == plan.edits
    refreshed, code = refresh_candidate_plan(
        plan, snapshot=_snapshot(verified, revision=1)
    )
    assert code is None
    assert refreshed.binding.project_revision == 1
    assert refreshed.edits == plan.edits


def test_an_incremental_candidate_refuses_a_changed_authorized_asset() -> None:
    from tests.app.test_ai_candidate_plan import _replace_asset

    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    relinked = _replace_asset(
        project,
        semantic_media_target=local_media_target("media/other-camera.mov"),
    )
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(relinked, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )


def test_an_unconfirmed_stream_is_not_a_dependency_fact() -> None:
    """Only confirmed Streams may refuse an incremental candidate."""

    from tests.app.test_ai_candidate_plan import (
        _camera_streams,
        _replace_asset,
    )

    base = _two_clips(
        _replace_asset(
            _project(),
            streams=_camera_streams(
                unconfirmed_audio=(Time.seconds(20), 48_000)
            ),
        )
    )
    context = _context(base)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        base,
        context,
    )
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(base)
        )
        is None
    )

    # The unconfirmed Stream is re-observed with different facts and another
    # unconfirmed Stream appears while the request is in flight.
    changed = _two_clips(
        _replace_asset(
            _project(),
            streams=_camera_streams(
                unconfirmed_audio=(Time.seconds(9), 44_100),
                extra_unconfirmed_audio=2,
            ),
        )
    )
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(changed, revision=3)
        )
        is None
    )
    refreshed, code = refresh_candidate_plan(
        plan, snapshot=_snapshot(changed, revision=3)
    )
    assert code is None
    assert refreshed.edits == plan.edits
    assert refreshed.operations == plan.operations

    # A confirmed Stream fact still refuses the same candidate.
    confirmed_changed = _two_clips(
        _replace_asset(
            _project(),
            streams=_camera_streams(
                display_transform=VideoDisplayTransform(
                    rotation_degrees_cw=90
                ),
                unconfirmed_audio=(Time.seconds(9), 44_100),
            ),
        )
    )
    assert (
        validate_incremental_candidate_against(
            plan, snapshot=_snapshot(confirmed_changed, revision=3)
        )
        is AiCandidateErrorCode.STALE
    )


def test_a_verified_baseline_still_applies_one_transaction() -> None:
    """The evidence commit does not cost the answered candidate its write."""

    provisional = _two_clips(_provisional_project())
    verified = _two_clips(_project())
    context = _context(provisional)
    text = _response(context, [_trim_end(context, "clip-2", "5")])
    plan = _parse(text, provisional, context)

    session = _stage(verified)
    before = session.observe()
    live = resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=before.project,
        edit_version=before.editing.version,
    )
    assert validate_candidate_against(plan, snapshot=live) is None
    plan, code = refresh_candidate_plan(plan, snapshot=live)
    assert code is None
    assert plan.binding.edit_version == live.identity.edit_version

    request = build_candidate_edit_request(
        plan, expected=live.identity.edit_version
    )
    result = session.editing.execute(request)
    assert result.status.value == "committed"
    after = session.observe()
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after.project.timeline.get_clip("clip-2").timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(2))
    )
    session.editing.undo(expected=after.editing.version)
    undone = session.observe()
    assert undone.project.timeline.get_clip("clip-2").timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(4))
    )
    session.editing.redo(expected=undone.editing.version)
    redone = session.observe()
    assert redone.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert redone.project.timeline.get_clip("clip-2").timeline_range == (
        TimeRange(Time.seconds(3), Time.seconds(2))
    )


def test_the_tab_owner_holds_one_candidate_and_applies_it_once() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    owner = AiCandidateOwner()
    status = owner.present(plan)
    assert status.plan is plan
    assert status.can_apply is True
    assert owner.begin_apply(plan.candidate_id) is None
    owner.mark_applied(plan.candidate_id)
    assert owner.begin_apply(plan.candidate_id) is AiCandidateErrorCode.APPLIED
    assert owner.status.can_apply is False
    owner.close()
    assert owner.closed is True


# -- one transaction, one undo --------------------------------------------


def _stage(project: Project):
    snapshot = create_project_semantic_snapshot(project)
    staged = _stage_project_session(
        _StageProjectSessionRequest(
            operation_id="operation-1",
            session_id="session-1",
            project=project,
            semantic_snapshot=snapshot,
            source_kind=DocumentSourceKind.CANONICAL,
            source_schema=PROJECT_JSON_SCHEMA,
            path=(
                Path(__file__).resolve().parent / "_incremental_session.movix"
            ).resolve(),
            saved_baseline=snapshot,
        )
    )
    return staged.session


def test_apply_is_one_transaction_with_one_undo_and_one_redo() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(
            context,
            [
                _trim_end(context, "clip-2", "5"),
                {
                    "id": "delete",
                    "kind": "delete_clip",
                    "clip_id": "clip-1",
                    "track_id": "track-1",
                    "record_range": {"start": "0", "duration": "2"},
                },
            ],
        ),
        project,
        context,
    )
    session = _stage(project)
    before = session.observe()
    request = build_candidate_edit_request(
        plan, expected=before.editing.version
    )
    assert request.name == "AI timeline edit"
    result = session.editing.execute(request)
    assert result.status.value == "committed"
    after = session.observe()
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after.state.is_dirty is True
    assert "clip-1" not in {
        clip.id for clip in after.project.timeline.clips
    }
    assert after.project.timeline.get_clip("clip-2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(2)
    )
    session.editing.undo(expected=after.editing.version)
    undone = session.observe()
    assert "clip-1" in {
        clip.id for clip in undone.project.timeline.clips
    }
    assert undone.project.timeline.get_clip("clip-2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )
    session.editing.redo(expected=undone.editing.version)
    redone = session.observe()
    assert "clip-1" not in {
        clip.id for clip in redone.project.timeline.clips
    }
    assert redone.project.timeline.get_clip("clip-2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(2)
    )


def test_a_stale_request_is_refused_with_no_transaction() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    session = _stage(project)
    stale = build_candidate_edit_request(
        plan, expected=_version(revision=99)
    )
    before = session.observe()
    result = session.editing.execute(stale)
    assert result.status.value != "applied"
    after = session.observe()
    assert create_project_semantic_snapshot(
        after.project
    ) == create_project_semantic_snapshot(before.project)
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count
    )
    assert after.editing.history.cursor == before.editing.history.cursor
    assert after.state.is_dirty is False


def test_router_recheck_refuses_a_plan_that_no_longer_matches() -> None:
    from movix.app.workspace_commands import _incremental_candidate_refusal
    from movix.app.workspace_commands import (
        ApplyAiIncrementalCandidatePayload,
    )

    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _response(context, [_trim_end(context, "clip-2", "5")]),
        project,
        context,
    )
    session = _stage(project)
    request = build_candidate_edit_request(
        plan, expected=session.observe().editing.version
    )
    payload = ApplyAiIncrementalCandidatePayload(
        request, plan, plan.candidate_id
    )
    assert (
        _incremental_candidate_refusal(
            payload,
            workspace_snapshot=_FakeProjection(session.observe()),
            target=_target(),
        )
        is None
    )
    moved = build_edit_candidate(
        project, (TrimClipEndEdit("clip-2", Time.seconds(6)),)
    )
    moved_session = _stage(moved)
    moved_before = moved_session.observe()
    moved_session.editing.execute(
        ProjectEditRequest(
            expected=moved_before.editing.version,
            operations=(TrimClipStartEdit("clip-2", Time.seconds(4)),),
            name="Director trim",
        )
    )
    assert (
        _incremental_candidate_refusal(
            payload,
            workspace_snapshot=_FakeProjection(moved_session.observe()),
            target=_target(),
        )
        is AiCandidateErrorCode.STALE.value
    )


class _FakeProjection:
    """The two projection fields the Router re-check reads."""

    def __init__(self, observation) -> None:
        self.session = observation


def _target():
    from movix.app.workspace_commands import WorkspaceCommandTarget

    return WorkspaceCommandTarget(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        expected_tab_revision=0,
        expected_session_revision=0,
        expected_project_revision=0,
        expected_runtime_revision=0,
        expected_command_revision=0,
    )


# -- the real Router boundary ---------------------------------------------


def _open_via_router(tmp_path: Path):
    """Open one project through the real Workspace/Router lifecycle."""

    from movix.app import (
        CommandId,
        CommandResultStatus,
        OpenWorkspaceProjectRequest,
        Workspace,
        WorkspaceCommandInvocation,
        WorkspaceCommandRouter,
    )

    workspace = Workspace()
    router = WorkspaceCommandRouter(workspace)
    source = tmp_path / "incremental-router.movix"
    _two_clips(_project()).save_json(source)
    before = router.snapshot()
    initial = router.dispatch(
        WorkspaceCommandInvocation(
            "open-incremental",
            CommandId.DOCUMENT_OPEN,
            before.workspace_revision,
        )
    )
    result = router.continue_pending(
        continuation=initial.continuation,
        payload=OpenWorkspaceProjectRequest(
            source.resolve(), initial.origin.captured_workspace_revision
        ),
    )
    assert result.status is CommandResultStatus.EXECUTED
    target = router.snapshot().current_target
    session = workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )
    return workspace, router, session


def _dispatch(router, command_id, payload=None):
    from movix.app import WorkspaceCommandInvocation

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


def _live_plan(
    router, session, *, trim: str = "5", delete_clip: str | None = None
):
    """One legal plan built against the tab's own committed state."""

    observation = session.observe()
    command_target = router.snapshot().current_target
    snapshot = resolve_candidate_snapshot(
        tab_id=command_target.tab_id,
        session_id=command_target.session_id,
        runtime_id=command_target.runtime_id,
        runtime_generation=command_target.runtime_generation,
        project=observation.project,
        edit_version=observation.editing.version,
    )
    incremental = resolve_incremental_target(
        snapshot, scope=AiAssetContextScope.PROJECT
    )
    context = build_incremental_request_context(
        target=incremental, scope=AiAssetContextScope.PROJECT
    )
    operations: list[dict[str, object]] = [_trim_end(context, "clip-2", trim)]
    if delete_clip is not None:
        clip = _clip(context, delete_clip)
        operations.append(
            {
                "id": f"op-{delete_clip}",
                "kind": "delete_clip",
                "clip_id": delete_clip,
                "track_id": clip.track_id,
                "record_range": _record(clip),
            }
        )
    return _parse(_response(context, operations), observation.project, context)


def test_router_refuses_a_request_that_is_not_the_plans_batch(
    tmp_path: Path,
) -> None:
    """The execution boundary never trusts a request it did not just verify."""

    from movix.app import (
        ApplyAiIncrementalCandidatePayload,
        CommandId,
        CommandResultStatus,
    )

    workspace, router, session = _open_via_router(tmp_path)
    plan_a = _live_plan(router, session)
    plan_b = _live_plan(router, session, delete_clip="clip-1")
    assert plan_a.edits != plan_b.edits
    observation = session.observe()
    before_snapshot = create_project_semantic_snapshot(observation.project)
    before_history = observation.editing.history

    mismatched = build_candidate_edit_request(
        # B's batch, A's plan and A's identity.
        plan_b,
        expected=plan_a.binding.edit_version,
    )
    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            mismatched, plan_a, plan_a.candidate_id
        ),
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.command_rejection is not None
    assert (
        "code",
        "ai_candidate_payload_mismatch",
    ) in result.command_rejection.details
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_snapshot
    assert after.editing.history == before_history
    assert after.state.project_revision == observation.state.project_revision
    assert after.state.is_dirty is False


def test_router_refuses_a_different_candidate_id(tmp_path: Path) -> None:
    from movix.app import (
        ApplyAiIncrementalCandidatePayload,
        CommandId,
        CommandResultStatus,
    )

    workspace, router, session = _open_via_router(tmp_path)
    plan = _live_plan(router, session)
    observation = session.observe()
    before_snapshot = create_project_semantic_snapshot(observation.project)
    request = build_candidate_edit_request(
        plan, expected=plan.binding.edit_version
    )
    result = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            request, plan, "ai-candidate-someone-else"
        ),
    )
    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.command_rejection is not None
    assert (
        "code",
        "ai_candidate_payload_mismatch",
    ) in result.command_rejection.details
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_snapshot
    assert after.editing.history.entry_count == 0
    assert after.state.is_dirty is False


def test_router_commits_one_transaction_with_one_undo_and_redo(
    tmp_path: Path,
) -> None:
    from movix.app import (
        ApplyAiIncrementalCandidatePayload,
        CommandId,
        CommandResultStatus,
    )
    from movix.editing import ProjectEditStatus

    workspace, router, session = _open_via_router(tmp_path)
    plan = _live_plan(router, session)
    observation = session.observe()
    request = build_candidate_edit_request(
        plan, expected=plan.binding.edit_version
    )
    committed = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(request, plan, plan.candidate_id),
    )
    assert committed.status is CommandResultStatus.EXECUTED
    assert committed.project_edit_result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.is_dirty is True
    assert after.project.timeline.get_clip("clip-2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(2)
    )

    undone = _dispatch(router, CommandId.EDIT_UNDO)
    assert undone.project_edit_result.status is ProjectEditStatus.COMMITTED
    undone_state = session.observe()
    assert undone_state.project.timeline.get_clip(
        "clip-2"
    ).timeline_range == TimeRange(Time.seconds(3), Time.seconds(4))
    assert undone_state.editing.history.can_redo is True

    # A request that is not this candidate's batch is refused without touching
    # the redo branch the user could still replay.
    other = _live_plan(router, session, delete_clip="clip-1")
    rejected = _dispatch(
        router,
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        ApplyAiIncrementalCandidatePayload(
            build_candidate_edit_request(
                other, expected=other.binding.edit_version
            ),
            plan,
            plan.candidate_id,
        ),
    )
    assert rejected.status is CommandResultStatus.COMMAND_STATE_STALE
    still = session.observe()
    assert still.editing.history == undone_state.editing.history
    assert still.state.project_revision == undone_state.state.project_revision
    assert still.state.is_dirty == undone_state.state.is_dirty

    redone = _dispatch(router, CommandId.EDIT_REDO)
    assert redone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.get_clip(
        "clip-2"
    ).timeline_range == TimeRange(Time.seconds(3), Time.seconds(2))
