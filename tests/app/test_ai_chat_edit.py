"""Chat edit command: one message, one strict command, one transaction.

These tests pin the local authority of the Direct-edit entry: only the
authorized Clips/Tracks may be touched, a forged or malformed answer refuses the
whole message, the closed reference tokens are resolved from the frozen local
context instead of guessed, every supported operation expands deterministically
into the editing operations that already exist, the isolated preview and the
committed batch are the same value, and the commit is one editing transaction
with one Undo and one Redo.

Every refusal is proven to leave the Project, history, dirty flag, revision and
redo branch exactly as they were.
"""

from __future__ import annotations

from dataclasses import replace
import json
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    ApplyAiIncrementalCandidatePayload,
    CommandId,
    CommandResultStatus,
    OpenWorkspaceProjectRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandRouter,
)
from movix.app._ai_candidate_plan import (
    AiCandidateError,
    AiCandidateErrorCode,
    AiCandidateKind,
    build_candidate_edit_request,
    candidate_edit_operations,
    candidate_kind,
    candidate_preview_project,
    resolve_candidate_snapshot,
    validate_candidate_against,
)
from movix.app._ai_chat_edit import (
    CHAT_EDIT_SCHEMA,
    MAX_CHAT_EDIT_OPERATIONS,
    AiChatEditLocalContext,
    AiChatEditOperationKind,
    build_chat_edit_context,
    parse_chat_edit_response,
    resolve_chat_edit_target,
    review_chat_edit_candidate,
    validate_chat_edit_candidate_against,
)
from movix.app._ai_incremental_candidate import format_exact_seconds
from movix.core import (
    AnimatableParameter,
    AssetUserMetadata,
    AudioStream,
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    ClipColorAdjustments,
    ClipEffectKind,
    ContainerStreamBinding,
    FrameRate,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.core._clip import ElementKind
from movix.core._placement import PlacementComponent
from movix.editing import (
    AddCaptionTrackEdit,
    AddClipEffectEdit,
    AddClipKeyframesEdit,
    AddTimelineTransitionEdit,
    AddTrackEdit,
    InsertCaptionCuesEdit,
    MoveClipEdit,
    PasteClipsEdit,
    PlaceClipsEdit,
    RemoveTrackEdit,
    ReorderTrackEdit,
    SetAssetUserMetadataEdit,
    SetClipColorEdit,
    SetClipLutEdit,
    SetClipOpacityEdit,
    SetMainCaptionTrackEdit,
    SetMainMediaTrackEdit,
    SetTrackLockEdit,
    SetTrackMuteEdit,
    SetTrackSoloEdit,
    SplitClipEdit,
    build_edit_candidate,
)

from tests.app.test_ai_candidate_plan import _replace_asset
from tests.app.test_ai_incremental_candidate import (
    _component,
    _project,
    _provisional_project,
    _two_clips,
    _version,
)
from tests.core.support import video_baseline_for

# -- fixtures --------------------------------------------------------------


def _snapshot(project, *, revision: int = 0):
    return resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project,
        edit_version=_version(revision),
    )


def _local_context(
    *,
    selection: tuple[str, ...] = (),
    primary: str | None = None,
    playhead: str = "0",
) -> AiChatEditLocalContext:
    return AiChatEditLocalContext(
        selection_clip_ids=selection,
        primary_clip_id=primary,
        playhead=Time.seconds(playhead),
    )


def _context(
    project,
    *,
    command: str = "trim the second clip",
    local: AiChatEditLocalContext | None = None,
):
    target = resolve_chat_edit_target(
        _snapshot(project),
        local_context=local or _local_context(),
    )
    return build_chat_edit_context(target=target, command=command)


def _clip(context, clip_id: str):
    return next(item for item in context.clips if item.clip_id == clip_id)


def _record(context, clip_id: str) -> dict[str, str]:
    clip = _clip(context, clip_id)
    return {
        "start": format_exact_seconds(clip.record_range.start),
        "duration": format_exact_seconds(clip.record_range.duration),
    }


def _document(context, operations: list[dict[str, object]], **extra):
    return {
        "schema": CHAT_EDIT_SCHEMA,
        "authorization_id": extra.pop(
            "authorization_id", context.authorization_id
        ),
        "target": extra.pop(
            "target",
            {
                "project_id": context.binding.project_id,
                "sequence_id": context.binding.sequence_id,
                "timeline_id": context.binding.graph_id,
                "editing_version": context.binding.project_revision,
            },
        ),
        "operations": operations,
        "assumptions": extra.get("assumptions", []),
        "unsupported": extra.get("unsupported", []),
        "warnings": extra.get("warnings", []),
    }


def _fence(document: dict[str, object]) -> str:
    return "Here is the edit.\n\n```json\n" + json.dumps(document) + "\n```"


def _parse(text: str, project, context):
    return parse_chat_edit_response(
        text, context=context, project=project, request_id="request-1"
    )


def _op(context, kind: str, clip_id: str, **fields) -> dict[str, object]:
    clip = _clip(context, clip_id)
    return {
        "id": fields.pop("id", f"op-{kind}-{clip_id}"),
        "kind": kind,
        "clip_id": clip_id,
        "track_id": clip.track_id,
        "record_range": _record(context, clip_id),
        **fields,
    }


# -- authorization boundary ------------------------------------------------


def test_target_requires_a_timeline_with_content() -> None:
    with pytest.raises(AiCandidateError) as error:
        resolve_chat_edit_target(
            _snapshot(_project()),
            local_context=_local_context(),
        )
    assert error.value.code is AiCandidateErrorCode.TARGET_SEQUENCE_EMPTY


def test_target_refuses_a_timeline_whose_content_is_all_locked() -> None:
    project = _two_clips(_project())
    project.edit_timeline("timeline-1").set_track_locked("track-1", True)
    with pytest.raises(AiCandidateError) as error:
        resolve_chat_edit_target(
            _snapshot(project),
            local_context=_local_context(),
        )
    assert error.value.code is AiCandidateErrorCode.TARGET_TRACK_LOCKED


def test_target_refuses_a_selection_outside_the_authorized_clips() -> None:
    project = _two_clips(_project())
    with pytest.raises(AiCandidateError) as error:
        resolve_chat_edit_target(
            _snapshot(project),
            local_context=_local_context(selection=("clip-missing",)),
        )
    assert error.value.code is AiCandidateErrorCode.UNKNOWN_CLIP


def test_context_carries_only_authorized_facts_and_the_local_context() -> None:
    project = _two_clips(_project())
    context = _context(
        project,
        command="shorten the second clip to five seconds",
        local=_local_context(selection=("clip-2",), primary="clip-2", playhead="3"),
    )
    assert context.binding.authorized_clip_ids == ("clip-1", "clip-2")
    assert context.binding.authorized_track_ids == ("track-1",)
    payload = json.loads(
        context.prompt.split(
            f"AUTHORIZED TIMELINE CONTEXT (JSON, {CHAT_EDIT_SCHEMA}):\n", 1
        )[1]
    )
    assert payload["read_only"] is True
    assert payload["command"] == "shorten the second clip to five seconds"
    assert payload["local_context"] == {
        "selected_clip_ids": ["clip-2"],
        "primary_clip_id": "clip-2",
        "playhead_seconds": "3",
    }
    assert payload["authorized"]["clip_ids"] == ["clip-1", "clip-2"]
    assert payload["target"]["edit_rate"] == "25/1"
    clip = payload["clips"][0]
    # The committed property facts are readable context, not a goal.
    assert clip["properties"]["opacity"] == "1"
    assert clip["properties"]["blend_mode"] == "normal"
    assert [item["level_db"] for item in clip["properties"]["audio"]] == ["0"]
    # Nothing about the file or another tab may leave the device.
    assert "camera.mov" not in context.prompt
    assert "media/camera" not in context.prompt
    assert "assets" not in payload
    assert "watched" in context.prompt


# -- closed response parsing ----------------------------------------------


def test_unknown_and_missing_fields_refuse_the_whole_message() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operation = _op(context, "delete_clip", "clip-1")
    operation["extra"] = True
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, [operation])), project, context)
    assert error.value.code is AiCandidateErrorCode.UNKNOWN_FIELD
    broken = dict(operation)
    broken.pop("extra")
    broken.pop("record_range")
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, [broken])), project, context)
    assert error.value.code is AiCandidateErrorCode.MISSING_FIELD


def test_forged_identity_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operations = [_op(context, "delete_clip", "clip-1")]
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(_document(context, operations, authorization_id="forged")),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.AUTHORIZATION_MISMATCH
    target = _document(context, operations)["target"]
    assert isinstance(target, dict)
    forged = {**target, "timeline_id": "timeline-2"}
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(_document(context, operations, target=forged)),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.AUTHORIZATION_MISMATCH
    stale = {**target, "editing_version": 4}
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(_document(context, operations, target=stale)),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.STALE


def test_schema_and_response_extraction_are_closed() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operations = [_op(context, "delete_clip", "clip-1")]
    document = _document(context, operations)
    document["schema"] = "movix.ai.timeline-edit.v1"
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(document), project, context)
    assert error.value.code is AiCandidateErrorCode.SCHEMA_MISMATCH
    with pytest.raises(AiCandidateError) as error:
        _parse("no fenced block here", project, context)
    assert error.value.code is AiCandidateErrorCode.RESPONSE_MISSING
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(_document(context, operations)) * 2, project, context
        )
    assert error.value.code is AiCandidateErrorCode.RESPONSE_AMBIGUOUS


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda op: op.update(kind="explode"), AiCandidateErrorCode.UNKNOWN_OPERATION),
        (lambda op: op.update(track_id="track-9"), AiCandidateErrorCode.TRACK_MISMATCH),
        (lambda op: op.update(clip_id="clip-9"), AiCandidateErrorCode.UNKNOWN_CLIP),
        (
            lambda op: op.update(record_range={"start": "1", "duration": "2"}),
            AiCandidateErrorCode.CLIP_RANGE_MISMATCH,
        ),
        (
            lambda op: op.update(new_record_end="7"),
            AiCandidateErrorCode.ILLEGAL_RANGE,
        ),
        (
            lambda op: op.update(new_record_end="4.01"),
            AiCandidateErrorCode.RANGE_NOT_ALIGNED,
        ),
    ],
)
def test_each_illegal_operation_refuses_the_message(mutate, expected) -> None:
    project = _two_clips(_project())
    context = _context(project)
    operation = _op(context, "trim_end", "clip-1", new_record_end="1")
    mutate(operation)
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, [operation])), project, context)
    assert error.value.code is expected


def test_operation_count_is_bounded_and_ids_are_unique() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operations = [
        _op(context, "set_opacity", "clip-1", id=f"op-{index}", opacity="1/2")
        for index in range(MAX_CHAT_EDIT_OPERATIONS + 1)
    ]
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, operations)), project, context)
    assert error.value.code is AiCandidateErrorCode.OPERATION_LIMIT
    duplicate = [
        _op(context, "set_opacity", "clip-1", opacity="1/2"),
        _op(context, "set_audio_level", "clip-1", level_db="-6"),
    ]
    duplicate[1]["id"] = duplicate[0]["id"]
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, duplicate)), project, context)
    assert error.value.code is AiCandidateErrorCode.DUPLICATE_OPERATION


def test_conflicting_operations_on_one_clip_are_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operations = [
        _op(context, "trim_end", "clip-1", new_record_end="1"),
        _op(context, "set_opacity", "clip-1", opacity="1/2"),
    ]
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, operations)), project, context)
    assert error.value.code is AiCandidateErrorCode.OPERATION_CONFLICT
    twice = [
        _op(context, "set_opacity", "clip-1", id="op-a", opacity="1/2"),
        _op(context, "set_opacity", "clip-1", id="op-b", opacity="1/3"),
    ]
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, twice)), project, context)
    assert error.value.code is AiCandidateErrorCode.OPERATION_CONFLICT


def test_dependencies_must_name_earlier_operations_of_the_same_track() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operations = [
        {
            "id": "op-gap",
            "kind": "close_gap",
            "track_id": "track-1",
        }
    ]
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, operations)), project, context)
    assert error.value.code is AiCandidateErrorCode.DEPENDENCY_ORDER
    unknown = [
        {
            "id": "op-gap",
            "kind": "close_gap",
            "track_id": "track-1",
            "depends_on": ["op-missing"],
        }
    ]
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(context, unknown)), project, context)
    assert error.value.code is AiCandidateErrorCode.UNKNOWN_DEPENDENCY


def test_local_reference_tokens_are_resolved_or_refused() -> None:
    project = _two_clips(_project())
    context = _context(
        project,
        local=_local_context(
            selection=("clip-2",), primary="clip-2", playhead="5"
        ),
    )
    operation = _op(context, "trim_end", "clip-2", new_record_end="@playhead")
    operation["clip_id"] = "@primary"
    plan = _parse(_fence(_document(context, [operation])), project, context)
    assert plan.operations[0].clip_ids == ("clip-2",)
    assert plan.operations[0].boundary == Time.seconds(5)
    # The reviewed reference is resolved by the frozen context, never by the
    # provider: a selection that is empty or ambiguous refuses the message.
    ambiguous = _context(
        project,
        local=_local_context(selection=("clip-1", "clip-2"), playhead="3"),
    )
    operation = _op(ambiguous, "trim_end", "clip-2", new_record_end="5")
    operation["clip_id"] = "@selected"
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(_document(ambiguous, [operation])), project, ambiguous)
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION
    assert "exactly one selected Clip" in error.value.details


# -- deterministic expansion ----------------------------------------------


def _preview(project, context, operations):
    plan = _parse(_fence(_document(context, operations)), project, context)
    preview = candidate_preview_project(plan, project=project)
    return plan, preview


def _clips(project) -> dict[str, tuple[Time, Time]]:
    return {
        clip.id: (clip.timeline_range.start, clip.timeline_range.end)
        for track in project.timeline.tracks
        for clip in track.items
    }


def test_delete_clip_and_delete_range_expand_deterministically() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan, preview = _preview(
        project, context, [_op(context, "delete_clip", "clip-1")]
    )
    assert [operation.edit_count for operation in plan.operations] == [1]
    assert set(_clips(preview)) == {"clip-2"}
    # An inner range keeps both residues: two splits and one delete.
    plan, preview = _preview(
        project,
        context,
        [
            _op(
                context,
                "delete_range",
                "clip-2",
                range={"start": "4", "end": "5"},
            )
        ],
    )
    assert [operation.edit_count for operation in plan.operations] == [3]
    # Both residues of an inner cut are new Clips whose identity was minted
    # once at parse time, so the reviewed batch replays verbatim.
    assert len(plan.operations[0].minted) == 2
    assert len(_clips(preview)) == 3


def test_trim_move_and_close_gap_expand_deterministically() -> None:
    project = _two_clips(_project())
    context = _context(project)
    _plan, preview = _preview(
        project,
        context,
        [_op(context, "trim_end", "clip-2", new_record_end="5")],
    )
    assert _clips(preview)["clip-2"] == (Time.seconds(3), Time.seconds(5))
    _plan, preview = _preview(
        project,
        context,
        [_op(context, "trim_start", "clip-2", new_record_start="4")],
    )
    assert _clips(preview)["clip-2"] == (Time.seconds(4), Time.seconds(7))
    _plan, preview = _preview(
        project,
        context,
        [_op(context, "move_clip", "clip-2", new_record_start="5")],
    )
    assert _clips(preview)["clip-2"] == (Time.seconds(5), Time.seconds(9))
    operations = [
        _op(context, "trim_end", "clip-1", new_record_end="1"),
        {"id": "op-gap", "kind": "close_gap", "track_id": "track-1",
         "depends_on": ["op-trim_end-clip-1"]},
    ]
    plan, preview = _preview(project, context, operations)
    # The explicit close_gap moved only the named Track's Clips.
    assert _clips(preview)["clip-1"] == (Time.zero(), Time.seconds(1))
    assert _clips(preview)["clip-2"] == (Time.seconds(1), Time.seconds(5))


def test_property_operations_expand_into_existing_edits() -> None:
    project = _two_clips(_project())
    context = _context(project)
    _plan, preview = _preview(
        project,
        context,
        [
            _op(context, "set_audio_level", "clip-1", level_db="-6"),
            _op(context, "set_audio_mute", "clip-2", muted=True),
            _op(
                context,
                "set_audio_fade",
                "clip-1",
                fade_in_seconds="0",
                fade_out_seconds="1",
            ),
            _op(context, "set_opacity", "clip-2", opacity="1/2"),
            _op(context, "set_blend_mode", "clip-2", blend_mode="screen"),
            _op(
                context,
                "set_transform",
                "clip-1",
                position_x="10",
                position_y="-5",
                scale="2",
                rotation_degrees="90",
            ),
            _op(context, "set_speed", "clip-1", speed="2"),
        ],
    )
    first = preview.timeline.get_clip("clip-1")
    second = preview.timeline.get_clip("clip-2")
    audio = [item for item in first.elements if item.kind.value == "audio"]
    assert audio[0].mix.level_db == -6
    assert first.audio_fade is not None
    assert first.audio_fade.fade_out == Time.seconds(1)
    assert first.compositing is not None
    transform = first.compositing.transform
    assert (transform.position_x, transform.position_y) == (10, -5)
    assert transform.scale == 2
    assert transform.rotation_degrees_cw == 90
    assert first.time_map is not None
    assert first.time_map.speed == 2
    assert second.compositing.opacity == Fraction(1, 2)
    assert second.compositing.blend_mode.value == "screen"
    muted = [item for item in second.elements if item.kind.value == "audio"]
    assert muted[0].muted is True


def test_track_operations_rename_and_lock() -> None:
    project = _two_clips(_project())
    context = _context(project)
    _plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-rename",
                "kind": "rename_track",
                "track_id": "track-1",
                "name": "Dialogue",
            },
            {
                "id": "op-lock",
                "kind": "set_track_lock",
                "track_id": "track-1",
                "locked": True,
                "depends_on": ["op-rename"],
            },
        ],
    )
    track = preview.timeline.get_track("track-1")
    assert track.name == "Dialogue"
    assert track.locked is True


def test_track_operations_mute_solo_and_unlock() -> None:
    project = _two_clips(_project())
    project.edit_timeline("timeline-1").set_track_locked("track-1", True)
    project.edit_timeline("timeline-1").set_track_locked("track-1", False)
    project.edit_timeline("timeline-1").set_track_muted("track-1", True)
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-unmute",
                "kind": "set_track_mute",
                "track_id": "track-1",
                "muted": False,
            },
            {
                "id": "op-solo",
                "kind": "set_track_solo",
                "track_id": "track-1",
                "soloed": True,
            },
        ],
    )
    track = preview.timeline.get_track("track-1")
    assert track.muted is False
    assert track.soloed is True
    review = review_chat_edit_candidate(plan)
    assert review.operations[0].kind is AiChatEditOperationKind.SET_TRACK_MUTE
    assert review.operations[0].muted is False
    assert review.operations[1].kind is AiChatEditOperationKind.SET_TRACK_SOLO
    assert review.operations[1].soloed is True


def test_preview_and_commit_use_the_same_operation_batch() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _fence(
            _document(
                context,
                [_op(context, "delete_clip", "clip-1")],
            )
        ),
        project,
        context,
    )
    request = build_candidate_edit_request(
        plan, expected=_snapshot(project).identity.edit_version
    )
    assert request.name == "AI chat edit"
    assert request.operations == candidate_edit_operations(plan)
    assert candidate_kind(plan) is AiCandidateKind.CHAT_EDIT
    assert create_project_semantic_snapshot(
        candidate_preview_project(plan, project=project)
    ) == create_project_semantic_snapshot(
        build_edit_candidate(project, request.operations)
    )
    review = review_chat_edit_candidate(plan)
    assert review.history_name == "AI chat edit"
    assert review.tracks == ("M1",)
    assert review.operations[0].kind is AiChatEditOperationKind.DELETE_CLIP
    assert review.operations[0].clip_ids == ("clip-1",)
    assert review.operations[0].track_name == "M1"


# -- freshness -------------------------------------------------------------


def test_a_moved_dependency_refuses_the_reviewed_message() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _fence(_document(context, [_op(context, "delete_clip", "clip-1")])),
        project,
        context,
    )
    assert validate_candidate_against(plan, snapshot=_snapshot(project)) is None
    moved = build_edit_candidate(
        project,
        (
            SetAssetUserMetadataEdit(
                "asset-1", AssetUserMetadata(display_name="Renamed")
            ),
        ),
    )
    assert (
        validate_chat_edit_candidate_against(
            plan, snapshot=_snapshot(moved, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )


def test_evidence_only_commit_and_revision_bump_keep_the_message_valid() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _fence(
            _document(
                context,
                [
                    _op(context, "set_opacity", "clip-2", opacity="1/2"),
                    _op(context, "set_audio_level", "clip-1", level_db="-3"),
                ],
            )
        ),
        project,
        context,
    )
    # A revision that moved for any other reason is not a staleness judgement
    # on its own: the dependency facts are compared, not the revision.
    assert (
        validate_chat_edit_candidate_against(
            plan, snapshot=_snapshot(project, revision=9)
        )
        is None
    )


def test_a_media_verification_does_not_stale_the_chat_message() -> None:
    provisional = _two_clips(_provisional_project())
    verified = _two_clips(_project())
    context = _context(provisional)
    operations = [_op(context, "trim_end", "clip-2", new_record_end="5")]
    text = _fence(_document(context, operations))
    plan = _parse(text, provisional, context)
    # The background full scan moves the revision and the Asset evidence level
    # only; it is not a fact this message or Apply reads.
    assert (
        validate_chat_edit_candidate_against(
            plan, snapshot=_snapshot(verified, revision=1)
        )
        is None
    )
    # The finished answer still belongs to the verified baseline: the
    # authorization identity covers the facts, not the evidence level.
    reparsed = _parse(text, verified, context)
    assert reparsed.edits == plan.edits


def test_a_changed_clip_property_refuses_a_property_message() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _fence(
            _document(
                context,
                [_op(context, "set_opacity", "clip-2", opacity="1/2")],
            )
        ),
        project,
        context,
    )
    changed = build_edit_candidate(
        project, (SetClipOpacityEdit("clip-2", Fraction(1, 3)),)
    )
    assert (
        validate_chat_edit_candidate_against(
            plan, snapshot=_snapshot(changed, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )


@pytest.mark.parametrize(
    "replace",
    ["duration", "baseline"],
)
def test_a_changed_media_fact_refuses_the_message(replace: str) -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _fence(_document(context, [_op(context, "delete_clip", "clip-1")])),
        project,
        context,
    )
    streams = (
        VideoStream(
            "stream-v",
            Time.seconds(30),
            frame_rate=FrameRate(25),
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        ),
        AudioStream("stream-a1", Time.seconds(20), 48_000),
    )
    moved = _replace_asset(
        project,
        streams=streams if replace == "duration" else (),
        expected_media_baseline=(
            video_baseline_for(duration=Time.seconds(30))
            if replace == "baseline"
            else None
        ),
    )
    assert (
        validate_chat_edit_candidate_against(
            plan, snapshot=_snapshot(moved, revision=1)
        )
        is AiCandidateErrorCode.STALE
    )


def test_the_chat_and_incremental_formats_stay_isolated() -> None:
    from movix.app._ai_asset_context import AiAssetContextScope
    from movix.app._ai_incremental_candidate import (
        build_incremental_request_context,
        parse_incremental_response,
        resolve_incremental_target,
    )

    project = _two_clips(_project())
    context = _context(project)
    chat_text = _fence(
        _document(context, [_op(context, "delete_clip", "clip-1")])
    )
    # The incremental format never accepts a Chat edit answer...
    incremental_context = build_incremental_request_context(
        target=resolve_incremental_target(
            _snapshot(project), scope=AiAssetContextScope.PROJECT
        ),
        scope=AiAssetContextScope.PROJECT,
    )
    with pytest.raises(AiCandidateError) as error:
        parse_incremental_response(
            chat_text,
            context=incremental_context,
            project=project,
            request_id="request-1",
        )
    assert error.value.code in {
        AiCandidateErrorCode.SCHEMA_MISMATCH,
        AiCandidateErrorCode.AUTHORIZATION_MISMATCH,
        AiCandidateErrorCode.RESPONSE_UNREADABLE,
    }
    # ...and the Chat format never accepts the incremental schema.
    incremental_document = {
        "schema": "movix.ai.timeline-edit.v1",
        "authorization_id": context.authorization_id,
        "target": _document(context, [])["target"],
        "operations": [],
    }
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(incremental_document), project, context)
    assert error.value.code in {
        AiCandidateErrorCode.SCHEMA_MISMATCH,
        AiCandidateErrorCode.AUTHORIZATION_MISMATCH,
    }


# -- close_gap over more than two Clips -----------------------------------


def _gapped_project():
    """Three gapped Clips on one Media Track plus one Clip on another."""

    def component(
        element_id: str, kind: ElementKind, at: Time, duration: Time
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

    def clip(
        clip_id: str,
        track_id: str,
        at: str,
        duration: str,
        *,
        source_at: str = "0",
    ):
        window = TimeRange(Time.seconds(at), Time.seconds(duration))
        source = TimeRange(
            Time.seconds(source_at), Time.seconds(duration)
        )
        return PlaceClipsEdit(
            components=(
                PlacementComponent(
                    f"{clip_id}-v",
                    "asset-1",
                    "stream-v",
                    ElementKind.VIDEO,
                    source,
                    presentation_offset=Time.zero(),
                    stream_duration=Time.seconds(20),
                ),
                PlacementComponent(
                    f"{clip_id}-a",
                    "asset-1",
                    "stream-a1",
                    ElementKind.AUDIO,
                    source,
                    presentation_offset=Time.zero(),
                    stream_duration=Time.seconds(20),
                ),
            ),
            clip_id=clip_id,
            name=clip_id,
            track_id=track_id,
            at=window.start,
            primary_element_id=f"{clip_id}-v",
        )

    project = _project()
    del component
    operations = (
        AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
        SetMainMediaTrackEdit("track-1"),
        clip("clip-1", "track-1", "0", "2"),
        clip("clip-2", "track-1", "3", "2", source_at="3"),
        clip("clip-3", "track-1", "7", "2", source_at="7"),
    )
    with_second_track = build_edit_candidate(project, operations)
    return build_edit_candidate(
        with_second_track,
        (
            AddTrackEdit(kind=TrackKind.MEDIA, name="M2", track_id="track-2"),
            clip("clip-9", "track-2", "0", "1"),
        ),
    )


def _layout(project, track_id: str) -> tuple[tuple[Time, Time], ...]:
    track = project.timeline.get_track(track_id)
    return tuple(
        sorted(
            (item.timeline_range.start, item.timeline_range.end)
            for item in track.items
        )
    )


def _assert_contiguous(
    layout: tuple[tuple[Time, Time], ...], expected: tuple[tuple[str, str], ...]
) -> None:
    assert layout == tuple(
        (Time.seconds(start), Time.seconds(end)) for start, end in expected
    )


def _gap_op(context, depends_on: tuple[str, ...]) -> dict[str, object]:
    return {
        "id": "op-gap",
        "kind": "close_gap",
        "track_id": "track-1",
        "depends_on": list(depends_on),
    }


def test_close_gap_makes_three_clips_contiguous_after_a_trim() -> None:
    project = _gapped_project()
    context = _context(project)
    _plan, preview = _preview(
        project,
        context,
        [
            _op(context, "trim_end", "clip-1", new_record_end="1"),
            _gap_op(context, ("op-trim_end-clip-1",)),
        ],
    )
    _assert_contiguous(
        _layout(preview, "track-1"),
        (("0", "1"), ("1", "3"), ("3", "5")),
    )
    # The explicitly named Track is the only one that moves.
    _assert_contiguous(_layout(preview, "track-2"), (("0", "1"),))


def test_close_gap_makes_three_clips_contiguous_after_deleting_the_first() -> None:
    project = _gapped_project()
    context = _context(project)
    _plan, preview = _preview(
        project,
        context,
        [
            _op(context, "delete_clip", "clip-1"),
            _gap_op(context, ("op-delete_clip-clip-1",)),
        ],
    )
    _assert_contiguous(
        _layout(preview, "track-1"), (("0", "2"), ("2", "4"))
    )
    _assert_contiguous(_layout(preview, "track-2"), (("0", "1"),))


def test_close_gap_makes_three_clips_contiguous_after_an_inner_cut() -> None:
    project = _gapped_project()
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            _op(
                context,
                "delete_range",
                "clip-2",
                range={"start": "3.6", "end": "4.4"},
            ),
            _gap_op(context, ("op-delete_range-clip-2",)),
        ],
    )
    assert len(plan.operations[0].minted) == 2
    _assert_contiguous(
        _layout(preview, "track-1"),
        (("0", "2"), ("2", "13/5"), ("13/5", "16/5"), ("16/5", "26/5")),
    )
    _assert_contiguous(_layout(preview, "track-2"), (("0", "1"),))


# -- unsupported must refuse the whole message ----------------------------


def test_a_supported_operation_beside_an_unsupported_one_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    document = _document(
        context,
        [_op(context, "delete_clip", "clip-1")],
        unsupported=["add a cross dissolve between the clips"],
    )
    with pytest.raises(AiCandidateError) as error:
        _parse(_fence(document), project, context)
    assert error.value.code is AiCandidateErrorCode.UNSUPPORTED_OPERATION
    assert "add a cross dissolve" in error.value.details


def test_the_apply_gate_also_refuses_a_plan_with_unsupported_items() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _fence(_document(context, [_op(context, "delete_clip", "clip-1")])),
        project,
        context,
    )
    unsupported_plan = replace(
        plan, unsupported=("make every clip blue",)
    )
    assert (
        validate_chat_edit_candidate_against(
            unsupported_plan, snapshot=_snapshot(project)
        )
        is AiCandidateErrorCode.UNSUPPORTED_OPERATION
    )


# -- audio-only constant speed --------------------------------------------


def _audio_only_project():
    """One Media Track with one audio-only Clip (no video Element)."""

    project = _project()
    component = PlacementComponent(
        "audio-el",
        "asset-1",
        "stream-a1",
        ElementKind.AUDIO,
        TimeRange(Time.zero(), Time.seconds(4)),
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(20),
    )
    return build_edit_candidate(
        project,
        (
            AddTrackEdit(kind=TrackKind.MEDIA, name="A1", track_id="track-a"),
            SetMainMediaTrackEdit("track-a"),
            PlaceClipsEdit(
                components=(component,),
                clip_id="clip-audio",
                name="Voice",
                track_id="track-a",
                at=Time.zero(),
                primary_element_id="audio-el",
            ),
        ),
    )


def test_an_audio_only_clip_accepts_a_constant_speed() -> None:
    project = _audio_only_project()
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [_op(context, "set_speed", "clip-audio", speed="2")],
    )
    clip = preview.timeline.get_clip("clip-audio")
    assert clip.compositing is None
    assert clip.speed == Fraction(2)
    # The Program window follows the retained source window at the new speed.
    assert clip.timeline_range == TimeRange(
        Time.zero(), Time.seconds(2)
    )
    assert [item.edit_count for item in plan.operations] == [1]


def test_an_unsupported_speed_is_refused_with_a_typed_reason() -> None:
    project = _audio_only_project()
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [_op(context, "set_speed", "clip-audio", speed="20")],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION

# -- structural coverage: split, duplicate, cross-Track move ----------------


def _adjacent_two_clips(project):
    """One Media Track with two Clips that share exactly one cut at 2 s."""

    operations = (
        AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
        SetMainMediaTrackEdit("track-1"),
        PlaceClipsEdit(
            components=(
                _component(
                    "el-v1", ElementKind.VIDEO, Time.zero(), Time.seconds(2)
                ),
                _component(
                    "el-a1", ElementKind.AUDIO, Time.zero(), Time.seconds(2)
                ),
            ),
            clip_id="clip-1",
            name="First",
            track_id="track-1",
            at=Time.zero(),
            primary_element_id="el-v1",
        ),
        PlaceClipsEdit(
            components=(
                _component(
                    "el-v2", ElementKind.VIDEO, Time.seconds(2), Time.seconds(4)
                ),
                _component(
                    "el-a2", ElementKind.AUDIO, Time.seconds(2), Time.seconds(4)
                ),
            ),
            clip_id="clip-2",
            name="Second",
            track_id="track-1",
            at=Time.seconds(2),
            primary_element_id="el-v2",
        ),
    )
    return build_edit_candidate(project, operations)


def _two_media_tracks(project):
    """Two Media Tracks: `clip-1` on the first, the second one empty."""

    project = build_edit_candidate(
        project,
        (
            AddTrackEdit(kind=TrackKind.MEDIA, name="M1", track_id="track-1"),
            SetMainMediaTrackEdit("track-1"),
            PlaceClipsEdit(
                components=(
                    _component(
                        "el-v1", ElementKind.VIDEO, Time.zero(), Time.seconds(2)
                    ),
                    _component(
                        "el-a1", ElementKind.AUDIO, Time.zero(), Time.seconds(2)
                    ),
                ),
                clip_id="clip-1",
                name="First",
                track_id="track-1",
                at=Time.zero(),
                primary_element_id="el-v1",
            ),
        ),
    )
    # A Track created by one request has to be used by that request, so the
    # empty second Track is appended through the Core editor instead.
    project.edit_timeline("timeline-1").add_track(
        track_id="track-2", name="M2", kind=TrackKind.MEDIA
    )
    return project


def test_split_at_the_playhead_freezes_one_new_identity() -> None:
    project = _two_clips(_project())
    context = _context(
        project,
        local=_local_context(
            selection=("clip-1",), primary="clip-1", playhead="1"
        ),
    )
    operation = _op(context, "split_clip", "clip-1", at="@playhead")
    plan, preview = _preview(project, context, [operation])
    assert [item.edit_count for item in plan.operations] == [1]
    split = plan.edits[0]
    assert isinstance(split, SplitClipEdit)
    assert split.at == Time.seconds(1)
    assert split.new_clip_id == plan.operations[0].minted[0].clip_id
    ranges = sorted(
        (clip.timeline_range.start, clip.timeline_range.end)
        for clip in preview.timeline.get_track("track-1").items
    )
    assert ranges == [
        (Time.zero(), Time.seconds(1)),
        (Time.seconds(1), Time.seconds(2)),
        (Time.seconds(3), Time.seconds(7)),
    ]
    review = review_chat_edit_candidate(plan)
    assert review.operations[0].kind is AiChatEditOperationKind.SPLIT_CLIP
    assert review.operations[0].target_time == Time.seconds(1)


def test_a_split_outside_the_clip_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    for at in ("0", "2", "5"):
        with pytest.raises(AiCandidateError) as error:
            _parse(
                _fence(
                    _document(
                        context, [_op(context, "split_clip", "clip-1", at=at)]
                    )
                ),
                project,
                context,
            )
        assert error.value.code is AiCandidateErrorCode.ILLEGAL_RANGE


def test_duplicate_places_the_copy_right_after_the_clip() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan, preview = _preview(
        project, context, [_op(context, "duplicate_clip", "clip-2")]
    )
    assert [item.edit_count for item in plan.operations] == [1]
    paste = plan.edits[0]
    assert isinstance(paste, PasteClipsEdit)
    copy = paste.placements[0].clip
    assert copy.id == plan.operations[0].minted[0].clip_id
    assert copy.timeline_range == TimeRange(Time.seconds(7), Time.seconds(4))
    source = project.timeline.get_clip("clip-2")
    assert [element.id for element in copy.elements] == list(
        plan.operations[0].minted[0].element_ids
    )
    assert copy.elements[0].source_range == source.elements[0].source_range
    assert copy.elements[0].asset_id == source.elements[0].asset_id
    assert preview.timeline.get_track("track-1").items[-1].id == copy.id


def test_duplicate_into_an_occupied_position_is_refused() -> None:
    project = _adjacent_two_clips(_project())
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context, [_op(context, "duplicate_clip", "clip-1")]
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_LAYOUT


def test_a_cross_track_move_lands_on_the_named_track() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    operation = _op(
        context,
        "move_clip",
        "clip-1",
        new_record_start="1",
        target_track_id="track-2",
    )
    plan, preview = _preview(project, context, [operation])
    assert plan.edits == (
        MoveClipEdit("clip-1", "track-2", Time.seconds(1)),
    )
    assert [clip.id for clip in preview.timeline.get_track("track-2").items] == [
        "clip-1"
    ]
    assert preview.timeline.get_track("track-1").items == ()
    # The review projection names exactly where the Clip goes, and the message
    # lists both the source and the destination Track.
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.MOVE_CLIP
    assert reviewed.source_track_id == "track-1"
    assert reviewed.source_track_name == "M1"
    assert reviewed.target_track_id == "track-2"
    assert reviewed.target_track_name == "M2"
    assert reviewed.target_time == Time.seconds(1)
    move = plan.edits[0]
    assert isinstance(move, MoveClipEdit)
    committed = preview.timeline.get_clip("clip-1")
    assert reviewed.target_track_id == move.target_track_id
    assert move.target_track_id == "track-2"
    assert committed.timeline_range.start == reviewed.target_time
    assert review_chat_edit_candidate(plan).tracks == ("M1", "M2")


def test_a_same_track_move_keeps_one_accurate_track_description() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [_op(context, "move_clip", "clip-1", new_record_start="1")],
    )
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.MOVE_CLIP
    assert reviewed.source_track_id == "track-1"
    assert reviewed.target_track_id == "track-1"
    assert reviewed.target_track_name == "M1"
    assert reviewed.target_time == Time.seconds(1)
    assert review_chat_edit_candidate(plan).tracks == ("M1",)
    move = plan.edits[0]
    assert isinstance(move, MoveClipEdit)
    assert preview.timeline.get_clip("clip-1").timeline_range.start == (
        move.at
    )


def test_a_cross_track_move_must_name_another_authorized_track() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    for target, expected in (
        ("track-1", AiCandidateErrorCode.ILLEGAL_OPERATION),
        ("track-missing", AiCandidateErrorCode.TRACK_MISMATCH),
    ):
        with pytest.raises(AiCandidateError) as error:
            _parse(
                _fence(
                    _document(
                        context,
                        [
                            _op(
                                context,
                                "move_clip",
                                "clip-1",
                                new_record_start="1",
                                target_track_id=target,
                            )
                        ],
                    )
                ),
                project,
                context,
            )
        assert error.value.code is expected

# -- Track structure -------------------------------------------------------


def test_add_reorder_and_solo_track_expand_into_existing_edits() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            {"id": "op-add", "kind": "add_track", "track_kind": "media"},
            {
                "id": "op-solo",
                "kind": "set_track_solo",
                "track_id": "track-2",
                "soloed": True,
            },
            {
                "id": "op-reorder",
                "kind": "reorder_track",
                "track_id": "track-2",
                "to_index": 0,
            },
        ],
    )
    assert isinstance(plan.edits[0], AddTrackEdit)
    assert plan.edits[0].name == "M3"
    assert plan.edits[0].track_id == plan.operations[0].minted_ids[0]
    assert plan.edits[1] == SetTrackSoloEdit("track-2", True)
    assert plan.edits[2] == ReorderTrackEdit("track-2", 0)
    assert [track.id for track in preview.timeline.tracks][:2] == [
        "track-2",
        "track-1",
    ]
    assert preview.timeline.get_track("track-2").soloed is True
    review = review_chat_edit_candidate(plan)
    assert review.tracks[0] == "M3"


def test_an_occupied_track_cannot_be_removed() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        {
                            "id": "op-remove",
                            "kind": "remove_track",
                            "track_id": "track-1",
                        }
                    ],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION


def test_an_empty_track_is_removed_and_a_bad_reorder_is_refused() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-remove",
                "kind": "remove_track",
                "track_id": "track-2",
            }
        ],
    )
    assert plan.edits == (RemoveTrackEdit("track-2"),)
    assert [track.id for track in preview.timeline.tracks] == ["track-1"]
    for to_index in (2, -1):
        with pytest.raises(AiCandidateError) as error:
            _parse(
                _fence(
                    _document(
                        context,
                        [
                            {
                                "id": "op-reorder",
                                "kind": "reorder_track",
                                "track_id": "track-2",
                                "to_index": to_index,
                            }
                        ],
                    )
                ),
                project,
                context,
            )
        assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION


def test_a_caption_or_graphics_track_is_not_added_by_chat() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    for track_kind in ("caption", "graphics"):
        with pytest.raises(AiCandidateError) as error:
            _parse(
                _fence(
                    _document(
                        context,
                        [
                            {
                                "id": "op-add",
                                "kind": "add_track",
                                "track_kind": track_kind,
                            }
                        ],
                    )
                ),
                project,
                context,
            )
        assert error.value.code is AiCandidateErrorCode.UNSUPPORTED_OPERATION


def test_a_locked_track_refuses_a_later_operation() -> None:
    project = _two_media_tracks(_project())
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        {
                            "id": "op-lock",
                            "kind": "set_track_lock",
                            "track_id": "track-1",
                            "locked": True,
                        },
                        {
                            "id": "op-mute",
                            "kind": "set_track_mute",
                            "track_id": "track-1",
                            "muted": True,
                        },
                    ],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.OPERATION_CONFLICT


def test_mute_and_unmute_expand_into_the_existing_track_edits() -> None:
    project = _two_media_tracks(_project())
    project.edit_timeline("timeline-1").set_track_muted("track-1", True)
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-mute",
                "kind": "set_track_mute",
                "track_id": "track-1",
                "muted": False,
            }
        ],
    )
    assert plan.edits == (SetTrackMuteEdit("track-1", False),)
    assert preview.timeline.get_track("track-1").muted is False
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.SET_TRACK_MUTE
    assert reviewed.muted is False

# -- effects, transitions, captions, keyframes, grade and LUT ---------------


def test_add_effect_uses_the_documented_default_entry() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan, preview = _preview(
        project, context, [_op(context, "add_effect", "clip-1", effect="blur")]
    )
    effect_edit = plan.edits[0]
    assert isinstance(effect_edit, AddClipEffectEdit)
    assert effect_edit.effect.kind is ClipEffectKind.BLUR
    assert effect_edit.effect.id == plan.operations[0].minted_ids[0]
    assert plan.operations[0].minted_ids[0].startswith("ai-chat-effect-")
    clip = preview.timeline.get_clip("clip-1")
    assert [item.kind for item in clip.effects] == [ClipEffectKind.BLUR]
    assert clip.effect(effect_edit.effect.id).params == effect_edit.effect.params
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.ADD_EFFECT
    assert reviewed.effect_kind == "blur"


def test_two_effect_kinds_are_allowed_but_one_kind_twice_is_not() -> None:
    project = _two_clips(_project())
    context = _context(project)
    _plan, preview = _preview(
        project,
        context,
        [
            _op(context, "add_effect", "clip-1", id="op-blur", effect="blur"),
            _op(
                context,
                "add_effect",
                "clip-1",
                id="op-sharpen",
                effect="sharpen",
            ),
        ],
    )
    assert [
        item.kind for item in preview.timeline.get_clip("clip-1").effects
    ] == [ClipEffectKind.BLUR, ClipEffectKind.SHARPEN]
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        _op(
                            context,
                            "add_effect",
                            "clip-1",
                            id="op-blur-a",
                            effect="blur",
                        ),
                        _op(
                            context,
                            "add_effect",
                            "clip-1",
                            id="op-blur-b",
                            effect="blur",
                        ),
                    ],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.OPERATION_CONFLICT


def test_an_unknown_effect_kind_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        _op(
                            context,
                            "add_effect",
                            "clip-1",
                            effect="glow",
                        )
                    ],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.UNSUPPORTED_OPERATION


def test_a_cross_dissolve_needs_one_cut_and_no_existing_transition() -> None:
    project = _adjacent_two_clips(_project())
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-dissolve",
                "kind": "add_transition",
                "track_id": "track-1",
                "left_clip_id": "clip-1",
                "right_clip_id": "clip-2",
                "duration_frames": 4,
            }
        ],
    )
    transition_edit = plan.edits[0]
    assert isinstance(transition_edit, AddTimelineTransitionEdit)
    assert transition_edit.transition.id == plan.operations[0].minted_ids[0]
    assert transition_edit.transition.left_clip_id == "clip-1"
    assert transition_edit.transition.right_clip_id == "clip-2"
    assert transition_edit.transition.duration_frames == 4
    assert len(preview.timeline.transitions) == 1
    # The same cut cannot carry a second transition: the reviewed message is
    # refused instead of writing an ambiguous pair.
    second = _context(preview)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    second,
                    [
                        {
                            "id": "op-dissolve",
                            "kind": "add_transition",
                            "track_id": "track-1",
                            "left_clip_id": "clip-1",
                            "right_clip_id": "clip-2",
                            "duration_frames": 4,
                        }
                    ],
                )
            ),
            preview,
            second,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION


def test_a_cross_dissolve_between_non_adjacent_clips_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        {
                            "id": "op-dissolve",
                            "kind": "add_transition",
                            "track_id": "track-1",
                            "left_clip_id": "clip-1",
                            "right_clip_id": "clip-2",
                            "duration_frames": 4,
                        }
                    ],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_RANGE

def _caption_project(project):
    """The two-Clip fixture plus one empty main Caption Track."""

    return build_edit_candidate(
        project,
        (
            AddCaptionTrackEdit(
                track_id="caption-1",
                name="C1",
                language=CaptionLanguage("zh-CN"),
                style=CaptionStyle.default(font_family="Segoe UI"),
            ),
            SetMainCaptionTrackEdit("caption-1"),
        ),
    )


def test_a_caption_cue_lands_on_the_existing_caption_track() -> None:
    project = _caption_project(_two_clips(_project()))
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-cue",
                "kind": "add_caption_cue",
                "track_id": "caption-1",
                "text": "第一句",
                "range": {"start": "1", "end": "2"},
            }
        ],
    )
    cue_edit = plan.edits[0]
    assert isinstance(cue_edit, InsertCaptionCuesEdit)
    cue = cue_edit.cues[0]
    assert cue.id == plan.operations[0].minted_ids[0]
    assert cue.text == "第一句"
    assert cue.timeline_range == TimeRange.from_start_end(
        Time.seconds(1), Time.seconds(2)
    )
    cues = preview.timeline.get_track("caption-1").caption_cues
    assert [(item.text, item.start) for item in cues] == [
        ("第一句", Time.seconds(1))
    ]
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.text == "第一句"
    assert reviewed.range == TimeRange.from_start_end(
        Time.seconds(1), Time.seconds(2)
    )


def test_a_caption_cue_needs_a_caption_track_and_no_overlap() -> None:
    project = _caption_project(_two_clips(_project()))
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        {
                            "id": "op-cue",
                            "kind": "add_caption_cue",
                            "track_id": "track-1",
                            "text": "Wrong track",
                            "range": {"start": "1", "end": "2"},
                        }
                    ],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.UNSUPPORTED_OPERATION
    _plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-cue",
                "kind": "add_caption_cue",
                "track_id": "caption-1",
                "text": "First",
                "range": {"start": "1", "end": "2"},
            }
        ],
    )
    with_overlap = _context(preview)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    with_overlap,
                    [
                        {
                            "id": "op-cue",
                            "kind": "add_caption_cue",
                            "track_id": "caption-1",
                            "text": "Second",
                            "range": {"start": "1", "end": "2"},
                        }
                    ],
                )
            ),
            preview,
            with_overlap,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION


def test_opacity_keyframes_can_fade_a_clip_out() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            _op(
                context,
                "add_keyframes",
                "clip-1",
                parameter="opacity",
                keyframes=[
                    {"time": "@clip_start", "value": "1"},
                    {"time": "@clip_end", "value": "0"},
                ],
            )
        ],
    )
    keyframe_edit = plan.edits[0]
    assert isinstance(keyframe_edit, AddClipKeyframesEdit)
    assert keyframe_edit.parameter is AnimatableParameter.OPACITY
    assert [item.time for item in keyframe_edit.keyframes] == [
        Time.zero(),
        Time.seconds(2) - Time.frames(1, FrameRate(25, 1)),
    ]
    assert [item.value for item in keyframe_edit.keyframes] == [
        Fraction(1),
        Fraction(0),
    ]
    assert [item.id for item in keyframe_edit.keyframes] == list(
        plan.operations[0].minted_ids
    )
    animation = preview.timeline.get_clip("clip-1").compositing.animation
    assert animation is not None
    assert len(animation.track(AnimatableParameter.OPACITY).keyframes) == 2
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.ADD_KEYFRAMES
    assert reviewed.parameter == "opacity"
    assert reviewed.keyframe_count == 2


def test_keyframes_refuse_an_occupied_time_and_a_bad_value() -> None:
    project = _two_clips(_project())
    context = _context(project)
    operation = _op(
        context,
        "add_keyframes",
        "clip-1",
        parameter="opacity",
        keyframes=[{"time": "0", "value": "1"}],
    )
    plan, preview = _preview(project, context, [operation])
    del plan
    occupied = _context(preview)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    occupied,
                    [
                        _op(
                            occupied,
                            "add_keyframes",
                            "clip-1",
                            parameter="opacity",
                            keyframes=[{"time": "0", "value": "0"}],
                        )
                    ],
                )
            ),
            preview,
            occupied,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION
    refused = (
        # Outside the Clip.
        ("opacity", [{"time": "2", "value": "1"}]),
        # Two points at one Clip-local time.
        (
            "opacity",
            [{"time": "0", "value": "1"}, {"time": "0", "value": "0"}],
        ),
        # A position point is not a scalar value.
        ("opacity", [{"time": "0", "value": {"x": "1", "y": "2"}}]),
        # An unknown field is refused rather than ignored.
        ("opacity", [{"time": "0", "value": "1", "extra": "no"}]),
        # A parameter that carries no keyframes is refused.
        ("blur", [{"time": "0", "value": "1"}]),
    )
    for parameter, keyframes in refused:
        with pytest.raises(AiCandidateError):
            _parse(
                _fence(
                    _document(
                        context,
                        [
                            _op(
                                context,
                                "add_keyframes",
                                "clip-1",
                                parameter=parameter,
                                keyframes=keyframes,
                            )
                        ],
                    )
                ),
                project,
                context,
            )

def test_grading_sets_only_the_named_parameters() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            _op(
                context,
                "set_color",
                "clip-1",
                exposure_stops="1/2",
                saturation="3/2",
            )
        ],
    )
    color_edit = plan.edits[0]
    assert isinstance(color_edit, SetClipColorEdit)
    assert color_edit.color.exposure_stops == Fraction(1, 2)
    assert color_edit.color.saturation == Fraction(3, 2)
    # Every unnamed parameter keeps its committed value.
    assert color_edit.color.contrast == Fraction(1)
    assert color_edit.color.temperature_kelvin == Fraction(6500)
    assert color_edit.color.tint == Fraction(0)
    clip = preview.timeline.get_clip("clip-1")
    assert clip.color.exposure_stops == Fraction(1, 2)
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.SET_COLOR
    assert ("exposure_stops", "1/2") in reviewed.color_overrides


def test_grading_refuses_a_neutral_or_out_of_range_value() -> None:
    project = _two_clips(_project())
    context = _context(project)
    for fields in (
        {"exposure_stops": "0"},
        {"exposure_stops": "9"},
        {"contrast": "-1"},
        {"temperature_kelvin": "100"},
    ):
        with pytest.raises(AiCandidateError) as error:
            _parse(
                _fence(
                    _document(
                        context,
                        [_op(context, "set_color", "clip-1", **fields)],
                    )
                ),
                project,
                context,
            )
        assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION


def test_a_library_lut_is_applied_by_its_display_name() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan, preview = _preview(
        project,
        context,
        [
            _op(
                context,
                "set_lut",
                "clip-1",
                lut_name="Monochrome",
                intensity="1/2",
            )
        ],
    )
    lut_edit = plan.edits[0]
    assert isinstance(lut_edit, SetClipLutEdit)
    assert lut_edit.lut is not None
    assert lut_edit.lut.name == "Monochrome"
    assert lut_edit.lut.intensity == Fraction(1, 2)
    assert lut_edit.lut.size > 1
    clip = preview.timeline.get_clip("clip-1")
    assert clip.lut == lut_edit.lut
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.SET_LUT
    assert reviewed.lut_name == "Monochrome"
    assert reviewed.lut_intensity == Fraction(1, 2)


def test_an_unknown_lut_name_is_refused() -> None:
    project = _two_clips(_project())
    context = _context(project)
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        _op(
                            context,
                            "set_lut",
                            "clip-1",
                            lut_name="No Such Grade",
                        )
                    ],
                )
            ),
            project,
            context,
        )
    assert error.value.code is AiCandidateErrorCode.ILLEGAL_OPERATION


def test_a_changed_grading_value_between_review_and_apply_is_stale() -> None:
    project = _two_clips(_project())
    context = _context(project)
    plan = _parse(
        _fence(
            _document(
                context,
                [_op(context, "set_color", "clip-1", exposure_stops="1")],
            )
        ),
        project,
        context,
    )
    moved = build_edit_candidate(
        project,
        (
            SetClipColorEdit(
                "clip-1",
                ClipColorAdjustments(saturation=Fraction(3, 2)),
            ),
        ),
    )
    assert (
        validate_chat_edit_candidate_against(
            plan, snapshot=_snapshot(moved)
        )
        is AiCandidateErrorCode.STALE
    )

def test_a_locked_track_can_be_unlocked_but_not_edited() -> None:
    project = _two_media_tracks(_project())
    project.edit_timeline("timeline-1").set_track_locked("track-2", True)
    context = _context(project)
    assert "track-2" not in context.binding.authorized_track_ids
    assert "track-2" in context.binding.unlockable_track_ids
    plan, preview = _preview(
        project,
        context,
        [
            {
                "id": "op-unlock",
                "kind": "set_track_lock",
                "track_id": "track-2",
                "locked": False,
            }
        ],
    )
    assert plan.edits == (SetTrackLockEdit("track-2", False),)
    assert preview.timeline.get_track("track-2").locked is False
    reviewed = review_chat_edit_candidate(plan).operations[0]
    assert reviewed.kind is AiChatEditOperationKind.SET_TRACK_LOCK
    assert reviewed.locked is False
    # Everything else on that Track stays refused in the same message, because
    # the committed Track is locked when the message is parsed.
    with pytest.raises(AiCandidateError) as error:
        _parse(
            _fence(
                _document(
                    context,
                    [
                        {
                            "id": "op-unlock",
                            "kind": "set_track_lock",
                            "track_id": "track-2",
                            "locked": False,
                        },
                        {
                            "id": "op-rename",
                            "kind": "rename_track",
                            "track_id": "track-2",
                            "name": "Renamed",
                        },
                    ],
                )
            ),
            project,
            context,
        )
    # A locked Track is not authorized for anything except releasing the lock.
    assert error.value.code is AiCandidateErrorCode.TRACK_MISMATCH


def test_requesting_the_track_state_it_already_has_is_refused() -> None:
    project = _two_media_tracks(_project())
    project.edit_timeline("timeline-1").set_track_muted("track-2", True)
    context = _context(project)
    for operation in (
        {
            "id": "op-mute",
            "kind": "set_track_mute",
            "track_id": "track-2",
            "muted": True,
        },
        {
            "id": "op-solo",
            "kind": "set_track_solo",
            "track_id": "track-2",
            "soloed": False,
        },
        {
            "id": "op-lock",
            "kind": "set_track_lock",
            "track_id": "track-2",
            "locked": False,
        },
    ):
        with pytest.raises(AiCandidateError) as error:
            _parse(
                _fence(_document(context, [operation])), project, context
            )
        assert error.value.code in {
            AiCandidateErrorCode.ILLEGAL_OPERATION,
            AiCandidateErrorCode.TRACK_MISMATCH,
        }
