from __future__ import annotations

from dataclasses import FrozenInstanceError, fields
from fractions import Fraction

import pytest

import movix.editing as editing
from movix.core import FrameRate, Time
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.editing.project_edits import (
    AddTrackEdit,
    AppendClipsEdit,
    DeleteClipEdit,
    InsertClipsEdit,
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditRequest,
    RemoveTrackEdit,
    ReorderTrackEdit,
    RenameTrackEdit,
    ReplaceProgramSettingsEdit,
    RippleTrimClipEndEdit,
    RippleTrimClipStartEdit,
    RollTrimEdit,
    SlideClipEdit,
    SlipClipEdit,
    SetClipMuteEdit,
    SetMainVideoTrackEdit,
    SetTrackLockEdit,
    SetTrackMuteEdit,
    SetTrackSoloEdit,
    SetTrackSyncLockEdit,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
    UnlinkAVClipsEdit,
)
from movix.editing.project_history import ProjectMutationOrigin
from movix.editing.project_result import (
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from movix.editing.project_session import ProjectEditVersion


def version() -> ProjectEditVersion:
    return ProjectEditVersion("session", "project", "sequence", "graph", 0)


def test_native_dto_and_enum_shapes_remain_frozen_and_exact() -> None:
    operations = (
        MoveClipEdit("clip", Time.seconds(1)),
        MoveClipsEdit((MoveClipEdit("clip", Time.seconds(1)),)),
        TrimClipStartEdit("clip", Time.seconds(1)),
        TrimClipEndEdit("clip", Time.seconds(2)),
        DeleteClipEdit("clip"),
        SplitClipEdit("clip", Time.seconds(1)),
        UnlinkAVClipsEdit("clip"),
        RenameTrackEdit("track", "Renamed"),
        ReorderTrackEdit("track", 0),
        ReplaceProgramSettingsEdit(
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            )
        ),
    )
    request = ProjectEditRequest(version(), operations, "Edit")
    assert request.origin is ProjectMutationOrigin.MANUAL
    with pytest.raises(FrozenInstanceError):
        request.name = "changed"  # type: ignore[misc]
    assert tuple(item.name for item in fields(ProjectEditVersion)) == (
        "session_id",
        "project_id",
        "sequence_id",
        "graph_id",
        "project_revision",
    )
    assert {value.value for value in ProjectEditStatus} == {
        "committed",
        "no_op",
        "cancelled",
        "rejected",
    }
    assert ProjectEditingErrorCode.SESSION_STALE.value == "session_stale"
    assert ProjectEditingErrorCode.SESSION_NOT_EDITABLE.value == "session_not_editable"


@pytest.mark.parametrize(
    "kwargs",
    (
        {"operations": ()},
        {"name": "   "},
        {"operations": []},
    ),
)
def test_native_request_rejects_invalid_closed_shape(kwargs) -> None:
    values = {
        "expected": version(),
        "operations": (DeleteClipEdit("clip"),),
        "name": "Delete",
    }
    values.update(kwargs)
    with pytest.raises((TypeError, ValueError)):
        ProjectEditRequest(**values)


@pytest.mark.parametrize(
    "moves",
    (
        (),
        (MoveClipEdit("clip-a", Time.seconds(1)), MoveClipEdit("clip-a", Time.seconds(2))),
        (DeleteClipEdit("clip-a"),),
    ),
    ids=("empty", "duplicate-clip", "wrong-member-type"),
)
def test_move_clips_edit_rejects_invalid_batch_shape(moves) -> None:
    with pytest.raises((TypeError, ValueError)):
        MoveClipsEdit(moves)


def test_move_clips_edit_is_frozen_and_preserves_member_order() -> None:
    edit = MoveClipsEdit(
        (
            MoveClipEdit("clip-a", Time.seconds(1), target_track_id="track-b"),
            MoveClipEdit("clip-c", Time.seconds(1)),
        )
    )
    assert tuple(move.clip_id for move in edit.moves) == ("clip-a", "clip-c")
    with pytest.raises(FrozenInstanceError):
        edit.moves = ()  # type: ignore[misc]


def test_native_names_are_public_after_atomic_cutover() -> None:
    expected_public = {
        "ProjectEditSession",
        "ProjectEditVersion",
        "ProjectEditObservation",
        "ProjectEditRequest",
        "ProjectEditResult",
        "ProjectMutationOrigin",
    }
    assert expected_public.issubset(editing.__all__)
    assert "RenameTrackEdit" in editing.__all__
    assert editing.RenameTrackEdit is RenameTrackEdit
    assert "ReorderTrackEdit" in editing.__all__
    assert editing.ReorderTrackEdit is ReorderTrackEdit
    assert "AddTrackEdit" in editing.__all__
    assert editing.AddTrackEdit is AddTrackEdit
    assert "RemoveTrackEdit" in editing.__all__
    assert editing.RemoveTrackEdit is RemoveTrackEdit
    assert "SetTrackLockEdit" in editing.__all__
    assert editing.SetTrackLockEdit is SetTrackLockEdit
    assert "SetTrackSyncLockEdit" in editing.__all__
    assert editing.SetTrackSyncLockEdit is SetTrackSyncLockEdit
    assert "SetTrackMuteEdit" in editing.__all__
    assert editing.SetTrackMuteEdit is SetTrackMuteEdit
    assert "SetTrackSoloEdit" in editing.__all__
    assert editing.SetTrackSoloEdit is SetTrackSoloEdit
    assert "SetClipMuteEdit" in editing.__all__
    assert editing.SetClipMuteEdit is SetClipMuteEdit
    assert "MoveClipsEdit" in editing.__all__
    assert editing.MoveClipsEdit is MoveClipsEdit
    assert "AppendClipsEdit" in editing.__all__
    assert editing.AppendClipsEdit is AppendClipsEdit
    assert "InsertClipsEdit" in editing.__all__
    assert editing.InsertClipsEdit is InsertClipsEdit
    assert "RippleTrimClipStartEdit" in editing.__all__
    assert editing.RippleTrimClipStartEdit is RippleTrimClipStartEdit
    assert "RippleTrimClipEndEdit" in editing.__all__
    assert editing.RippleTrimClipEndEdit is RippleTrimClipEndEdit
    assert "RollTrimEdit" in editing.__all__
    assert editing.RollTrimEdit is RollTrimEdit
    assert "SlipClipEdit" in editing.__all__
    assert editing.SlipClipEdit is SlipClipEdit
    assert "SlideClipEdit" in editing.__all__
    assert editing.SlideClipEdit is SlideClipEdit
    assert "UnlinkAVClipsEdit" in editing.__all__
    assert editing.UnlinkAVClipsEdit is UnlinkAVClipsEdit
    assert "SetMainVideoTrackEdit" in editing.__all__
    assert editing.SetMainVideoTrackEdit is SetMainVideoTrackEdit
    assert len(editing.__all__) == len(set(editing.__all__)) == 49
