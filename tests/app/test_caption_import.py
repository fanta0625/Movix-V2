"""SRT candidate parsing, correction, diagnostics and atomic commit requests."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from uuid import uuid4

import pytest

from movix.app import (
    CaptionImportOwner,
    CaptionImportRequest,
    CaptionImportTarget,
    build_caption_import_request,
    decode_srt_bytes,
    parse_srt_text,
)
from movix.app.caption_commands import validate_caption_import_binding
from movix.core import (
    CaptionCue,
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
)
from movix.editing import (
    AddCaptionTrackEdit,
    ProjectEditStatus,
    ProjectEditVersion,
    SetMainCaptionTrackEdit,
)
from movix.editing._project_history import ProjectHistoryState
from movix.editing._project_history_engine import (
    PreparedProjectCommit,
    prepare_project_execute,
)
from movix.editing.project_edits import build_transaction_for_operations

_RATE = FrameRate(25)


def _project() -> Project:
    project = Project.create(
        name="SRT",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _RATE, ProgramCanvas(640, 360, Fraction(1))
        ),
        project_id="project-srt",
        sequence_id="sequence-srt",
        timeline_id="timeline-srt",
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-existing",
        name="Existing",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en"),
            CaptionStyle.default(font_family="Segoe UI"),
            (
                CaptionCue(
                    "existing-cue",
                    "existing",
                    TimeRange(Time.frames(0, _RATE), Time.frames(25, _RATE)),
                ),
            ),
        ),
    )
    return project


def _version(project: Project) -> ProjectEditVersion:
    return ProjectEditVersion(
        session_id="session",
        project_id=project.id,
        project_revision=4,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
    )


def _request(
    project: Project,
    *,
    existing_track: bool = False,
    new_track: bool = True,
    set_as_main: bool = True,
    request_id: str | None = None,
) -> CaptionImportRequest:
    if existing_track:
        target = CaptionImportTarget(track_id="track-existing")
        existing = (
            project.timeline.get_track("track-existing").caption.cues
        )
    else:
        target = CaptionImportTarget(
            new_track_id="track-imported",
            new_track_name="Imported",
            language=CaptionLanguage("zh-Hans"),
            style=CaptionStyle.default(font_family="Microsoft YaHei"),
            set_as_main=set_as_main,
        )
        existing = ()
    return CaptionImportRequest(
        request_id=request_id or f"request-{uuid4().hex}",
        tab_id="tab",
        runtime_id="runtime",
        runtime_generation=1,
        version=_version(project),
        edit_rate=_RATE,
        target=target,
        source_path="E:/work/captions.srt",
        existing_cues=tuple(existing),
    )


_VALID_SRT = (
    "1\r\n"
    "00:00:01,000 --> 00:00:02,000\r\n"
    "你好，世界\r\n"
    "第二行\r\n"
    "\r\n"
    "2\r\n"
    "00:00:03,500 --> 00:00:04,000\r\n"
    "Hello\r\n"
)


def test_valid_srt_parses_chinese_and_multiline_with_visible_conversion() -> None:
    project = _project()
    candidate = parse_srt_text(_VALID_SRT, _request(project))
    assert candidate.ready
    assert len(candidate.cues) == 2
    first = candidate.cues[0]
    assert first.text == "你好，世界\n第二行"
    assert first.original_start_ms == 1000
    assert first.start == Time.seconds(1)
    assert first.duration == Time.seconds(1)
    conversion = [
        diagnostic
        for diagnostic in first.diagnostics
        if diagnostic.code.value == "srt_frame_conversion"
    ]
    assert conversion and conversion[0].original_ms == 1000
    request = build_caption_import_request(candidate)
    assert not isinstance(request, str)
    assert len(request.operations) == 2
    assert isinstance(request.operations[0], AddCaptionTrackEdit)
    assert isinstance(request.operations[1], SetMainCaptionTrackEdit)
    # The candidate itself never mutates the Project.
    assert project.timeline.caption_tracks[0].id == "track-existing"


def test_commit_request_is_one_transaction_and_creates_no_duplicate_track() -> None:
    project = _project()
    candidate = parse_srt_text(_VALID_SRT, _request(project))
    request = build_caption_import_request(candidate)
    assert not isinstance(request, str)
    transaction = build_transaction_for_operations(
        project=project,
        session_id="session",
        expected_project_revision=4,
        operations=request.operations,
        name=request.name,
    )
    prepared = prepare_project_execute(
        candidate=project,
        history=ProjectHistoryState(
            session_id="session",
            project_id=project.id,
            sequence_id=project.sequence.id,
        ),
        project_revision=4,
        session_id="session",
        base_state_id="state-4",
        transaction=transaction,
        entry_id="entry-import",
        prepare_id="prepare-import",
    )
    assert isinstance(prepared, PreparedProjectCommit)
    committed = prepared.next_candidate
    assert committed.sequence.main_caption_track_id == "track-imported"
    assert len(committed.timeline.get_track("track-imported").caption.cues) == 2
    assert len(prepared.next_history.entries) == 1


def test_invalid_times_and_empty_text_stay_in_the_candidate() -> None:
    srt = (
        "1\n"
        "00:00:02,000 --> 00:00:01,000\n"
        "reversed\n\n"
        "2\n"
        "00:00:05,000 --> 00:00:05,000\n"
        "zero\n\n"
        "3\n"
        "not-a-time\n"
        "broken\n\n"
        "4\n"
        "00:00:06,000 --> 00:00:07,000\n"
        "   \n"
    )
    candidate = parse_srt_text(srt, _request(_project()))
    assert not candidate.ready
    codes = {
        diagnostic.code.value
        for cue in candidate.cues
        for diagnostic in cue.diagnostics
    }
    assert "srt_reversed_time" in codes
    assert "srt_zero_duration" in codes
    assert "srt_missing_timecode" in codes or "srt_invalid_timecode" in codes
    assert "srt_empty_text" in codes
    assert isinstance(build_caption_import_request(candidate), str)


def test_candidate_overlap_can_be_fixed_by_removing_one_cue() -> None:
    srt = (
        "1\n00:00:01,000 --> 00:00:03,000\nA\n\n"
        "2\n00:00:02,000 --> 00:00:04,000\nB\n"
    )
    candidate = parse_srt_text(srt, _request(_project()))
    assert not candidate.ready
    assert candidate.cues[1].diagnostics[-1].code.value == "srt_overlap_candidate"
    fixed = candidate.without_cue(2)
    assert fixed.ready


def test_overlap_with_existing_cue_is_reported_and_fixable() -> None:
    srt = "1\n00:00:00,500 --> 00:00:01,500\noverlap\n"
    candidate = parse_srt_text(srt, _request(_project(), existing_track=True))
    assert not candidate.ready
    assert candidate.cues[0].diagnostics[-1].code.value == "srt_overlap_existing"
    fixed = candidate.with_cue(
        1,
        start=Time.frames(25, _RATE),
        duration=Time.frames(25, _RATE),
    )
    assert fixed.ready
    request = build_caption_import_request(fixed)
    assert not isinstance(request, str)
    assert len(request.operations) == 1


def test_text_correction_reenables_a_cue() -> None:
    srt = "1\n00:00:01,000 --> 00:00:02,000\n   \n"
    candidate = parse_srt_text(srt, _request(_project()))
    assert not candidate.ready
    fixed = candidate.with_cue(1, text="修正后的文本")
    assert fixed.ready
    assert fixed.cues[0].text == "修正后的文本"


def test_encodings_are_detected_without_silent_replacement() -> None:
    text, encoding = decode_srt_bytes(_VALID_SRT.encode("utf-8-sig"))
    assert encoding == "utf-8-sig" and "你好" in text
    text, encoding = decode_srt_bytes(_VALID_SRT.encode("utf-16"))
    assert encoding.startswith("utf-16")
    assert "你好" in text
    text, encoding = decode_srt_bytes(_VALID_SRT.encode("gb18030"))
    assert encoding == "gb18030" and "你好" in text
    with pytest.raises(ValueError):
        decode_srt_bytes(b"\xff\x00\xff\x00")


def test_owner_discards_late_and_cancelled_results(tmp_path: Path) -> None:
    project = _project()
    source = tmp_path / "captions.srt"
    source.write_bytes(_VALID_SRT.encode("utf-8"))
    owner = CaptionImportOwner()
    try:
        request_id = owner.submit(source, _request(project))
        assert request_id
        for _ in range(200):
            candidate = owner.take_completed()
            if candidate is not None:
                break
            import time as _time

            _time.sleep(0.01)
        assert candidate is not None and candidate.ready

        request_id = owner.submit(source, _request(project))
        owner.cancel()
        import time as _time

        _time.sleep(0.1)
        assert owner.take_completed() is None
        assert request_id
    finally:
        owner.close()


def test_import_binding_rejects_stale_revision_and_wrong_tab() -> None:
    project = _project()
    request = _request(project)
    candidate = parse_srt_text(_VALID_SRT, request)
    ok = validate_caption_import_binding(
        candidate,
        project,
        tab_id="tab",
        session_id="session",
        runtime_id="runtime",
        runtime_generation=1,
        current=_version(project),
    )
    assert ok is None
    stale_version = ProjectEditVersion(
        session_id="session",
        project_id=project.id,
        project_revision=5,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
    )
    assert (
        validate_caption_import_binding(
            candidate,
            project,
            tab_id="tab",
            session_id="session",
            runtime_id="runtime",
            runtime_generation=1,
            current=stale_version,
        )
        == "caption_import_project_stale"
    )
    assert (
        validate_caption_import_binding(
            candidate,
            project,
            tab_id="other-tab",
            session_id="session",
            runtime_id="runtime",
            runtime_generation=1,
            current=_version(project),
        )
        == "caption_import_tab_stale"
    )
