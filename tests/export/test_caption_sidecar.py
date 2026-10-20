"""SRT sidecar: freeze, format, atomic publish and independent readiness."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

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
from movix.export import (
    CaptionBurnInReadiness,
    CaptionSidecarBlockReason,
    ExportBackendError,
    ExportBackendErrorCode,
    build_caption_sidecar_plan,
    evaluate_caption_burn_in,
    evaluate_caption_sidecar,
    export_caption_sidecar,
    format_srt_cues,
    observe_local_file,
)
from movix.app import parse_srt_text, CaptionImportRequest, CaptionImportTarget

_RATE = FrameRate(25)


def _project(*, cues: bool = True, main: bool = True) -> Project:
    project = Project.create(
        name="Sidecar",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _RATE, ProgramCanvas(640, 360, Fraction(1))
        ),
        project_id="project-sidecar",
        sequence_id="sequence-sidecar",
        timeline_id="timeline-sidecar",
    )
    track = CaptionTrack(
        CaptionLanguage("zh-Hans"),
        CaptionStyle.default(font_family="Microsoft YaHei"),
        (
            (
                CaptionCue(
                    "cue-1",
                    "第一句\nsecond line",
                    TimeRange(Time.frames(25, _RATE), Time.frames(25, _RATE)),
                ),
                CaptionCue(
                    "cue-2",
                    "第二句",
                    TimeRange(Time.frames(75, _RATE), Time.frames(25, _RATE)),
                ),
            )
            if cues
            else ()
        ),
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-sidecar",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=track,
    )
    if main:
        project.edit_timeline(project.timeline.id).set_main_caption_track(
            "track-sidecar"
        )
    return project


def _plan(project: Project, target: Path, *, job_id: str = "job-sidecar"):
    return build_caption_sidecar_plan(
        project,
        job_id=job_id,
        project_revision=7,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )


def test_sidecar_contains_only_text_and_exact_time_and_round_trips(tmp_path: Path) -> None:
    project = _project()
    target = tmp_path / "captions.srt"
    plan = _plan(project, target)
    text = format_srt_cues(plan.cues)
    assert "00:00:01,000 --> 00:00:02,000" in text
    assert "第一句\nsecond line" in text
    receipt = export_caption_sidecar(plan)
    assert receipt.cue_count == 2
    assert receipt.target_path == str(target.resolve())
    assert receipt.publication.temporary_cleaned is True
    written = target.read_bytes().decode("utf-8")

    # Re-parse through the same SRT owner to prove text/time survive export.
    from movix.editing import ProjectEditVersion

    request = CaptionImportRequest(
        request_id="request-verify",
        tab_id="tab",
        runtime_id="runtime",
        runtime_generation=1,
        version=ProjectEditVersion(
            session_id="session",
            project_id=project.id,
            project_revision=7,
            sequence_id=project.sequence.id,
            graph_id=project.timeline.id,
        ),
        edit_rate=_RATE,
        target=CaptionImportTarget(
            new_track_id="track-verify",
            new_track_name="Verify",
            language=CaptionLanguage("zh-Hans"),
            style=CaptionStyle.default(font_family="Microsoft YaHei"),
        ),
        source_path=str(target),
    )
    candidate = parse_srt_text(written, request)
    assert candidate.ready
    assert [cue.text for cue in candidate.cues] == [
        "第一句\nsecond line",
        "第二句",
    ]
    assert [cue.start for cue in candidate.cues] == [
        Time.frames(25, _RATE),
        Time.frames(75, _RATE),
    ]


def test_sidecar_publish_is_atomic_and_no_clobber(tmp_path: Path) -> None:
    project = _project()
    target = tmp_path / "captions.srt"
    plan = _plan(project, target)
    export_caption_sidecar(plan)
    with pytest.raises(ExportBackendError) as raised:
        # The same frozen observation says the target was missing; a racing
        # appearance must never be overwritten silently.
        export_caption_sidecar(plan)
    assert raised.value.publication is not None
    assert raised.value.publication.temporary_cleaned is True
    assert target.read_bytes().decode("utf-8").startswith("1\n")


def test_sidecar_overwrite_requires_a_fresh_observation(tmp_path: Path) -> None:
    project = _project()
    target = tmp_path / "captions.srt"
    export_caption_sidecar(_plan(project, target))
    observed = observe_local_file(target)
    plan = build_caption_sidecar_plan(
        project,
        job_id="job-overwrite",
        project_revision=8,
        target_path=str(target),
        target_observation=observed,
    )
    export_caption_sidecar(plan)
    assert target.is_file()


def test_sidecar_cancel_leaves_no_file(tmp_path: Path) -> None:
    project = _project()
    target = tmp_path / "captions.srt"
    plan = _plan(project, target)
    with pytest.raises(ExportBackendError) as raised:
        export_caption_sidecar(plan, cancelled=lambda: True)
    assert raised.value.code is ExportBackendErrorCode.CANCELLED
    assert not target.exists()
    assert not list(tmp_path.iterdir())


def test_sidecar_blocks_without_main_track_or_cues(tmp_path: Path) -> None:
    with pytest.raises(ExportBackendError) as raised:
        _plan(_project(main=False), tmp_path / "a.srt")
    assert raised.value.code is ExportBackendErrorCode.CAPTION_NO_MAIN_TRACK
    with pytest.raises(ExportBackendError) as raised:
        _plan(_project(cues=False), tmp_path / "b.srt")
    assert raised.value.code is ExportBackendErrorCode.CAPTION_NO_CUES


def test_sidecar_rejects_a_non_srt_target(tmp_path: Path) -> None:
    with pytest.raises(ExportBackendError) as raised:
        _plan(_project(), tmp_path / "captions.txt")
    assert (
        raised.value.code
        is ExportBackendErrorCode.CAPTION_SIDECAR_UNREPRESENTABLE
    )


def test_burn_in_and_sidecar_readiness_are_independent() -> None:
    project = _project()
    sidecar = evaluate_caption_sidecar(project)
    assert sidecar.ready and sidecar.cue_count == 2
    missing_font = evaluate_caption_burn_in(
        project,
        font_observer=lambda font: type(
            "Observation", (), {"available": False}
        )(),
        glyph_checker=lambda font, texts: (),
    )
    assert (
        missing_font.reason.value == "caption_burn_in_font_missing"
    )
    assert evaluate_caption_sidecar(project).ready

    glyph_missing = evaluate_caption_burn_in(
        project,
        font_observer=lambda font: type(
            "Observation", (), {"available": True}
        )(),
        glyph_checker=lambda font, texts: (0x1F600,),
    )
    assert glyph_missing.reason.value == "caption_burn_in_glyph_missing"
    assert glyph_missing.missing_glyphs == (0x1F600,)
    assert len(glyph_missing.affected_cue_ids) == 2
    assert evaluate_caption_sidecar(project).ready


def test_sidecar_and_burn_in_block_without_main_selection() -> None:
    project = _project(main=False)
    assert evaluate_caption_sidecar(project).reason is (
        CaptionSidecarBlockReason.NO_MAIN_TRACK
    )
    readiness = evaluate_caption_burn_in(
        project,
        font_observer=lambda font: type(
            "Observation", (), {"available": True}
        )(),
        glyph_checker=lambda font, texts: (),
    )
    assert readiness.reason.value == "caption_burn_in_no_main_track"
