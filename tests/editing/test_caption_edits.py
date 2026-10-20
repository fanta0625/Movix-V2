"""Caption editing transactions: history, identity, locks and structure edits."""

from __future__ import annotations

from fractions import Fraction
from itertools import count

from movix.core import (
    CaptionCue,
    CaptionFont,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.editing import (
    AddCaptionTrackEdit,
    InsertCaptionCuesEdit,
    MergeCaptionCuesEdit,
    RemoveCaptionTrackEdit,
    ReplaceCaptionFontEdit,
    SetCaptionCueEdit,
    SetMainCaptionTrackEdit,
    SetTrackLockEdit,
    SplitCaptionCueEdit,
)
from movix.editing._project_history import ProjectEditStatus
from movix.editing._snapshots import thaw_json

from tests.editing.composite_support import execute, fresh_state, redo, undo

_rate = FrameRate(25)
_ids = count(1)


def _ids_pair() -> tuple[str, str]:
    value = next(_ids)
    return f"entry-{value}", f"prepare-{value}"


def _cue(cue_id: str, start: int, duration: int, text: str = "line one") -> CaptionCue:
    return CaptionCue(
        cue_id,
        text,
        TimeRange(Time.frames(start, _rate), Time.frames(duration, _rate)),
    )


def _style(family: str = "Segoe UI") -> CaptionStyle:
    return CaptionStyle.default(font_family=family)


def _project(*, main: bool = True) -> Project:
    project = Project.create(
        name="Captions",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _rate, ProgramCanvas(1280, 720, Fraction(1))
        ),
        project_id="project-caption",
        sequence_id="sequence-caption",
        timeline_id="timeline-caption",
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-caption",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("zh-Hans"),
            _style(),
            (_cue("cue-a", 0, 25, "你好"),),
        ),
    )
    if main:
        project.edit_timeline(project.timeline.id).set_main_caption_track(
            "track-caption"
        )
    return project


def _run(state, operation):
    entry_id, prepare_id = _ids_pair()
    return execute(state, operation, entry_id=entry_id, prepare_id=prepare_id)


def _assert_committed(result) -> None:
    assert not hasattr(result, "status") or result.status is not ProjectEditStatus.REJECTED, getattr(
        result, "error", None
    )


def test_add_caption_track_with_cues_is_one_reversible_transaction() -> None:
    state = fresh_state(_project(), session_id="session")
    before = create_project_semantic_snapshot(state.project)
    result = _run(
        state,
        AddCaptionTrackEdit(
            track_id="track-caption-2",
            name="English",
            language=CaptionLanguage("en-US"),
            style=_style("Arial"),
            cues=(_cue("cue-en", 0, 25, "Hello"),),
        ),
    )
    _assert_committed(result)
    assert isinstance(result, type(state))
    assert len(result.history.entries) == 1
    assert tuple(track.id for track in result.project.timeline.caption_tracks) == (
        "track-caption",
        "track-caption-2",
    )
    _, prepare_id = _ids_pair()
    undone = undo(result, prepare_id=prepare_id)
    assert isinstance(undone, type(state))
    assert create_project_semantic_snapshot(undone.project) == before
    _, prepare_id = _ids_pair()
    redone = redo(undone, prepare_id=prepare_id)
    assert isinstance(redone, type(state))
    assert redone.project.timeline.get_track("track-caption-2").caption.cues[0].text == "Hello"


def test_set_main_caption_track_is_persistent_and_noop_is_free() -> None:
    project = _project(main=False)
    state = fresh_state(project, session_id="session")
    result = _run(state, SetMainCaptionTrackEdit("track-caption"))
    assert isinstance(result, type(state))
    assert result.project.sequence.main_caption_track_id == "track-caption"
    noop = _run(result, SetMainCaptionTrackEdit("track-caption"))
    assert noop.status is ProjectEditStatus.NO_OP
    assert len(result.history.entries) == 1


def test_locked_caption_track_rejects_cue_edit_without_change() -> None:
    state = fresh_state(_project(), session_id="session")
    locked = _run(state, SetTrackLockEdit("track-caption", True))
    assert isinstance(locked, type(state))
    before = create_project_semantic_snapshot(locked.project)
    entries_before = len(locked.history.entries)
    result = _run(
        locked,
        InsertCaptionCuesEdit("track-caption", (_cue("cue-b", 25, 25),)),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert thaw_json(result.error.details)["reason"] == "track_locked"
    assert create_project_semantic_snapshot(locked.project) == before
    assert len(locked.history.entries) == entries_before


def test_overlapping_cue_insert_is_rejected_atomically() -> None:
    state = fresh_state(_project(), session_id="session")
    before = create_project_semantic_snapshot(state.project)
    result = _run(
        state,
        InsertCaptionCuesEdit("track-caption", (_cue("cue-b", 24, 25),)),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert thaw_json(result.error.details)["reason"] == "caption_overlap"
    assert create_project_semantic_snapshot(state.project) == before


def test_split_preserves_identity_and_visible_text_assignment() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        SplitCaptionCueEdit(
            track_id="track-caption",
            cue_id="cue-a",
            at=Time.frames(10, _rate),
            left_text="上半句",
            right_text="下半句",
            right_cue_id="cue-a-right",
        ),
    )
    assert isinstance(result, type(state))
    caption = result.project.timeline.get_track("track-caption").caption
    assert tuple(cue.id for cue in caption.cues) == ("cue-a", "cue-a-right")
    assert caption.cues[0].text == "上半句"
    assert caption.cues[0].timeline_range == TimeRange(
        Time.zero(), Time.frames(10, _rate)
    )
    assert caption.cues[1].text == "下半句"
    assert caption.cues[1].timeline_range == TimeRange(
        Time.frames(10, _rate), Time.frames(15, _rate)
    )


def test_merge_keeps_earlier_identity_and_removes_the_other_cue() -> None:
    project = _project()
    project.edit_timeline(project.timeline.id).replace_caption(
        "track-caption",
        CaptionTrack(
            CaptionLanguage("zh-Hans"),
            _style(),
            (_cue("cue-a", 0, 10, "A"), _cue("cue-b", 12, 8, "B")),
        ),
    )
    state = fresh_state(project, session_id="session")
    result = _run(
        state,
        MergeCaptionCuesEdit(
            track_id="track-caption",
            first_cue_id="cue-a",
            second_cue_id="cue-b",
            text="A\nB",
        ),
    )
    assert isinstance(result, type(state))
    caption = result.project.timeline.get_track("track-caption").caption
    assert tuple(cue.id for cue in caption.cues) == ("cue-a",)
    assert caption.cues[0].timeline_range == TimeRange(
        Time.zero(), Time.frames(20, _rate)
    )
    assert caption.cues[0].text == "A\nB"


def test_remove_main_caption_track_requires_explicit_decision() -> None:
    state = fresh_state(_project(), session_id="session")
    before = create_project_semantic_snapshot(state.project)
    rejected = _run(state, RemoveCaptionTrackEdit("track-caption"))
    assert rejected.status is ProjectEditStatus.REJECTED
    assert (
        thaw_json(rejected.error.details)["reason"]
        == "caption_main_track_requires_decision"
    )
    assert create_project_semantic_snapshot(state.project) == before
    result = _run(
        state,
        RemoveCaptionTrackEdit("track-caption", clears_main_caption_track=True),
    )
    assert isinstance(result, type(state))
    assert result.project.sequence.main_caption_track_id is None
    assert result.project.timeline.caption_tracks == ()


def test_replace_font_across_tracks_is_one_transaction_and_carries_undo() -> None:
    project = _project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-caption-2",
        name="English",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(CaptionLanguage("en"), _style("Arial"), ()),
    )
    state = fresh_state(project, session_id="session")
    before = create_project_semantic_snapshot(state.project)
    result = _run(
        state,
        ReplaceCaptionFontEdit(
            ("track-caption", "track-caption-2"),
            CaptionFont("Microsoft YaHei", weight=600),
        ),
    )
    assert isinstance(result, type(state))
    for track_id in ("track-caption", "track-caption-2"):
        font = (
            result.project.timeline.get_track(track_id)
            .caption.style.font
        )
        assert font.family == "Microsoft YaHei"
        assert font.weight == 600
    _, prepare_id = _ids_pair()
    undone = undo(result, prepare_id=prepare_id)
    assert isinstance(undone, type(state))
    assert create_project_semantic_snapshot(undone.project) == before


def test_cue_text_update_and_noop_keep_history_stable() -> None:
    state = fresh_state(_project(), session_id="session")
    result = _run(
        state,
        SetCaptionCueEdit("track-caption", _cue("cue-a", 0, 25, "更新后的文本")),
    )
    assert isinstance(result, type(state))
    assert (
        result.project.timeline.get_track("track-caption").caption.cues[0].text
        == "更新后的文本"
    )
    noop = _run(
        result,
        SetCaptionCueEdit("track-caption", _cue("cue-a", 0, 25, "更新后的文本")),
    )
    assert noop.status is ProjectEditStatus.NO_OP
    assert len(result.history.entries) == 1
