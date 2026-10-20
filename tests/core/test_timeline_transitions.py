"""Timeline-owned transitions: model, ranges, issues and v0.8 round-trip."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from movix.core import (
    CoreError,
    FrameRate,
    Project,
    Time,
    TimeRange,
    Timeline,
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
    create_project_semantic_snapshot,
    timeline_transition_issues,
    transition_program_range,
    transition_required_handles,
)
from movix.core._project_codec import (
    PROJECT_JSON_V11_SCHEMA,
    project_from_bytes,
    project_to_bytes,
)
from tests.app.test_transition_inspection import _cut_project
from tests.core.support import project_document_context


def _cross(project: Project, *, duration: int = 5, alignment=TransitionAlignment.CENTER) -> Transition:
    return Transition(
        "transition-cross",
        TransitionKind.CROSS_DISSOLVE,
        "track",
        "clip-0",
        duration,
        alignment,
        right_clip_id="clip-1",
    )


def _with_transition(project: Project, transition: Transition) -> Project:
    project._replace_timeline(
        Timeline(
            project.timeline.id,
            project.timeline.name,
            project.timeline.tracks,
            project.timeline.metadata,
            transitions=(transition,),
        )
    )
    return project


def test_transition_shape_is_closed_and_normalized() -> None:
    cross = _cross(_cut_project())
    assert cross.is_two_clip
    assert not cross.fade_edge_start
    fade = Transition(
        "fade",
        TransitionKind.FADE_FROM_COLOR,
        "track",
        "clip-0",
        4,
        color=TransitionColor.black(),
    )
    assert not fade.is_two_clip and fade.fade_edge_start
    with pytest.raises(CoreError):
        Transition(
            "bad", TransitionKind.CROSS_DISSOLVE, "track", "clip-0", 0,
            right_clip_id="clip-1",
        )
    with pytest.raises(CoreError):
        Transition(
            "bad", TransitionKind.FADE_FROM_COLOR, "track", "clip-0", 2,
            right_clip_id="clip-1", color=TransitionColor.black(),
        )
    with pytest.raises(CoreError):
        Transition(
            "bad", TransitionKind.CROSS_DISSOLVE, "track", "clip-0", 2,
            right_clip_id="clip-1", color=TransitionColor.black(),
        )


def test_program_range_and_handles_follow_alignment() -> None:
    project = _cut_project()
    rate = project.sequence.program_settings.edit_rate
    expected = {
        TransitionAlignment.CENTER: (3, 2, 48),
        TransitionAlignment.BEFORE_CUT: (0, 5, 45),
        TransitionAlignment.AFTER_CUT: (5, 0, 50),
    }
    for alignment, (left, right, start) in expected.items():
        transition = _cross(project, duration=5, alignment=alignment)
        assert transition_required_handles(transition) == (left, right)
        assert transition_program_range(project, transition) == TimeRange(
            Time.frames(start, rate), Time.frames(5, rate)
        )


def test_fade_range_is_exact_clip_edge() -> None:
    project = _cut_project()
    rate = project.sequence.program_settings.edit_rate
    from_color = Transition(
        "fade", TransitionKind.FADE_FROM_COLOR, "track", "clip-0", 5,
        color=TransitionColor(10, 20, 30),
    )
    to_color = Transition(
        "fade", TransitionKind.FADE_TO_COLOR, "track", "clip-0", 5,
        color=TransitionColor.black(),
    )
    assert transition_program_range(project, from_color) == TimeRange(
        Time.frames(0, rate), Time.frames(5, rate)
    )
    assert transition_program_range(project, to_color) == TimeRange(
        Time.frames(45, rate), Time.frames(5, rate)
    )


def test_structural_issues_cover_adjacency_duplicates_and_handles() -> None:
    project = _cut_project()
    transition = _cross(project, duration=5)
    _with_transition(project, transition)
    rate = project.sequence.program_settings.edit_rate
    assets = {asset.id: asset for asset in project.assets}
    assert timeline_transition_issues(project.timeline, edit_rate=rate) == ()
    assert (
        timeline_transition_issues(
            project.timeline, edit_rate=rate, assets=assets
        )
        == ()
    )

    missing = replace(transition, right_clip_id="missing")
    _with_transition(project, missing)
    issues = timeline_transition_issues(project.timeline, edit_rate=rate)
    assert [issue.reason for issue in issues] == ["clip_missing"]

    too_long = _cross(project, duration=45)
    _with_transition(project, too_long)
    issues = timeline_transition_issues(
        project.timeline, edit_rate=rate, assets=assets
    )
    assert issues and issues[0].reason == "insufficient_handles"


def test_v08_round_trip_preserves_transitions_and_old_schema_is_rejected() -> None:
    project = _with_transition(
        _cut_project(),
        Transition(
            "transition-cross",
            TransitionKind.CROSS_DISSOLVE,
            "track",
            "clip-0",
            5,
            TransitionAlignment.AFTER_CUT,
            right_clip_id="clip-1",
        ),
    )
    context = project_document_context(
        __import__("pathlib").Path("E:/projects/transition.movix")
    )
    document = project_to_bytes(project, target_context=context)
    assert PROJECT_JSON_V11_SCHEMA.encode() in document
    reopened = project_from_bytes(document, source_context=context)
    assert reopened.timeline.transitions == project.timeline.transitions
    changed = document.replace(
        b"movix.project.v0.11", b"movix.project.v0.7"
    )
    with pytest.raises(Exception):
        project_from_bytes(changed, source_context=context)


def test_semantic_snapshot_tracks_transition_content() -> None:
    project = _cut_project()
    base = create_project_semantic_snapshot(project)
    _with_transition(project, _cross(project))
    changed = create_project_semantic_snapshot(project)
    assert changed.sha256 != base.sha256
