"""Caption domain, codec and Program-time policy regressions."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CaptionCue,
    CaptionFont,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    caption_frame_for_milliseconds,
    caption_milliseconds_for_time,
    caption_time_for_frame,
)
from movix.core._media_locator_codec import ProjectDocumentContext
from movix.core._media_target import MediaPathFlavor
from movix.core._project_codec import (
    PROJECT_JSON_V11_SCHEMA,
    project_from_dict,
    project_to_dict,
)


def _style(family: str = "Segoe UI") -> CaptionStyle:
    return CaptionStyle.default(font_family=family)


def _cue(
    cue_id: str,
    start_frames: int,
    duration_frames: int,
    text: str = "你好\nHello",
    rate: FrameRate = FrameRate(25),
) -> CaptionCue:
    return CaptionCue(
        cue_id,
        text,
        TimeRange(Time.frames(start_frames, rate), Time.frames(duration_frames, rate)),
    )


def _project(
    *,
    language: str = "zh-Hans",
    cues: tuple[CaptionCue, ...] | None = None,
    main: bool = True,
) -> Project:
    project = Project.create(
        name="Captions",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1920, 1080, Fraction(1)),
        ),
        project_id="project-caption",
        sequence_id="sequence-caption",
        timeline_id="timeline-caption",
    )
    editor = project.edit_timeline(project.timeline.id)
    caption = CaptionTrack(
        CaptionLanguage(language),
        _style(),
        (_cue("cue-a", 0, 50),) if cues is None else cues,
    )
    editor.add_track(track_id="track-caption", name="Captions", kind=TrackKind.CAPTION, caption=caption)
    if main:
        editor.set_main_caption_track("track-caption")
    return project


def _context() -> ProjectDocumentContext:
    return ProjectDocumentContext(MediaPathFlavor.WINDOWS, "C:/work/captions.movix")


def test_language_tags_normalise_and_never_guess() -> None:
    assert CaptionLanguage("ZH-hans").tag == "zh-Hans"
    assert CaptionLanguage("en-us").tag == "en-US"
    assert CaptionLanguage("zh-hant-hk").tag == "zh-Hant-HK"
    assert CaptionLanguage("JP").tag == "jp"
    for invalid in ("", " x", "x", "zh_Hans", "zh-", "-Hans"):
        with pytest.raises(CoreError) as raised:
            CaptionLanguage(invalid)
        assert raised.value.code is ErrorCode.INVALID_CAPTION


def test_cue_rejects_empty_text_and_non_positive_range() -> None:
    with pytest.raises(CoreError) as raised:
        CaptionCue("cue", "   ", TimeRange(Time.zero(), Time.frames(2, FrameRate(25))))
    assert raised.value.code is ErrorCode.INVALID_CAPTION
    assert raised.value.details["reason"] == "caption_text_empty"
    with pytest.raises(CoreError):
        CaptionCue("cue", "x", TimeRange(Time.zero(), Time.zero()))


def test_same_track_cues_cannot_overlap_and_are_sorted() -> None:
    caption = CaptionTrack(
        CaptionLanguage("en"),
        _style(),
        (_cue("cue-b", 50, 20), _cue("cue-a", 0, 50)),
    )
    assert tuple(cue.id for cue in caption.cues) == ("cue-a", "cue-b")
    with pytest.raises(CoreError) as raised:
        CaptionTrack(
            CaptionLanguage("en"),
            _style(),
            (_cue("cue-a", 0, 50), _cue("cue-b", 49, 10)),
        )
    assert raised.value.code is ErrorCode.CAPTION_OVERLAP
    assert raised.value.details["conflicting_cue_id"] == "cue-a"


def test_caption_track_requires_payload_and_media_track_forbids_it() -> None:
    project = _project()
    with pytest.raises(CoreError):
        project.edit_timeline(project.timeline.id).add_track(
            track_id="track-caption-2", name="No payload", kind=TrackKind.CAPTION
        )
    with pytest.raises(CoreError):
        project.edit_timeline(project.timeline.id).add_track(
            track_id="track-media",
            name="Media",
            kind=TrackKind.MEDIA,
            caption=CaptionTrack(CaptionLanguage("en"), _style()),
        )


def test_main_caption_track_is_persistent_and_validated() -> None:
    project = _project()
    assert project.sequence.main_caption_track_id == "track-caption"
    with pytest.raises(CoreError):
        project.edit_timeline(project.timeline.id).set_main_caption_track("missing")
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-media", name="V1", kind=TrackKind.MEDIA)
    with pytest.raises(CoreError):
        project.edit_timeline(project.timeline.id).set_main_caption_track(
            "track-media"
        )


def test_frame_misaligned_cue_is_rejected_by_the_project() -> None:
    caption = CaptionTrack(
        CaptionLanguage("en"),
        _style(),
        (
            CaptionCue(
                "cue-misaligned",
                "x",
                TimeRange(Time(1, 1000), Time.frames(1, FrameRate(25))),
            ),
        ),
    )
    project = _project(cues=())
    with pytest.raises(CoreError) as raised:
        project.edit_timeline(project.timeline.id).replace_caption(
            "track-caption", caption
        )
    assert raised.value.code is ErrorCode.FRAME_MISALIGNED


def test_codec_roundtrip_preserves_caption_language_style_and_cues() -> None:
    project = _project()
    document = project_to_dict(project, target_context=_context())
    assert document["schema"] == PROJECT_JSON_V11_SCHEMA
    assert document["sequence"]["main_caption_track_id"] == "track-caption"
    restored = project_from_dict(document, source_context=_context())
    assert restored.timeline == project.timeline
    assert restored.sequence.main_caption_track_id == "track-caption"
    assert restored.timeline.get_track("track-caption").caption == (
        project.timeline.get_track("track-caption").caption
    )


def test_codec_rejects_unknown_caption_fields_and_old_schema() -> None:
    project = _project()
    document = project_to_dict(project, target_context=_context())
    track = document["timeline"]["tracks"][0]
    track["caption"]["style"]["weight_guess"] = 600
    with pytest.raises(Exception) as raised:
        project_from_dict(document, source_context=_context())
    assert "unknown" in str(raised.value) or getattr(
        getattr(raised.value, "code", None), "value", ""
    ).endswith("unknown_field")

    document = project_to_dict(project, target_context=_context())
    document["schema"] = "movix.project.v0.10"
    with pytest.raises(Exception) as raised:
        project_from_dict(document, source_context=_context())
    assert getattr(getattr(raised.value, "code", None), "value", "") == (
        "project_format_unsupported_schema"
    )


def test_srt_frame_policy_is_exact_round_half_up() -> None:
    rate_25 = FrameRate(25)
    rate_24 = FrameRate(24)
    assert caption_frame_for_milliseconds(0, rate_25) == 0
    assert caption_frame_for_milliseconds(20, rate_25) == 1
    assert caption_frame_for_milliseconds(19, rate_25) == 0
    assert caption_frame_for_milliseconds(41, rate_25) == 1
    assert caption_frame_for_milliseconds(1000, rate_25) == 25
    assert caption_frame_for_milliseconds(1000, rate_24) == 24
    assert caption_time_for_frame(25, rate_25) == Time.seconds(1)
    assert caption_milliseconds_for_time(Time.seconds(1)) == 1000
    assert caption_milliseconds_for_time(Time(1, 3)) == 333
