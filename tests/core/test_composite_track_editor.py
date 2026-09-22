"""Final composite-model Track-structure editor atomicity regressions.

The pre-cutover ``tests/core/test_track.py`` and ``test_editor.py`` covered
editor-level Track Add/Reorder validation. The composite ``TimelineEditor``
still owns those rules, so this keeps a focused final-model oracle for the
duplicate-ID, invalid-ordinal and reorder paths that the old files exercised.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
)
from movix.core._clip import TrackKind


def _project() -> Project:
    return Project.create(
        name="Track editor",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )


def test_add_track_appends_and_rejects_a_duplicate_id_atomically() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)
    before = project.timeline.tracks

    with pytest.raises(CoreError) as error:
        editor.add_track(track_id="track-1", name="M3", kind=TrackKind.MEDIA)

    assert error.value.code is ErrorCode.DUPLICATE_ID
    assert project.timeline.tracks == before


def test_reorder_track_moves_a_track_to_a_new_index() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)

    editor.reorder_track("track-2", 0)

    assert [track.id for track in project.timeline.tracks] == [
        "track-2",
        "track-1",
    ]


def test_reorder_track_rejects_invalid_indices_atomically() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)
    before = project.timeline.tracks

    for to_index in (-1, 2):
        with pytest.raises(CoreError) as error:
            editor.reorder_track("track-2", to_index)
        assert error.value.code is ErrorCode.INVALID_TRACK

    with pytest.raises(CoreError) as non_integer:
        editor.reorder_track("track-2", True)  # type: ignore[arg-type]
    assert non_integer.value.code is ErrorCode.INVALID_TRACK

    assert project.timeline.tracks == before


def test_reorder_track_to_the_same_ordinal_keeps_order() -> None:
    project = _project()
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)

    editor.reorder_track("track-2", 1)

    assert [track.id for track in project.timeline.tracks] == [
        "track-1",
        "track-2",
    ]
