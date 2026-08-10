from dataclasses import FrozenInstanceError, fields
from fractions import Fraction
from typing import get_args

import pytest

import movix.program as program
from movix.core import (
    ConformPolicy,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
)
from movix.program.models import (
    FullProgramQuery,
    ProgramAudioKind,
    ProgramAudioSilence,
    ProgramAudioSpan,
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramContentKind,
    ProgramEvaluationInvalid,
    ProgramEvaluationIssue,
    ProgramEvaluationResult,
    ProgramEvaluationStatus,
    ProgramEvaluationSuccess,
    ProgramEvaluationUnknown,
    ProgramEvaluationUnsupported,
    ProgramFullSemantics,
    ProgramHeader,
    ProgramInstantAudio,
    ProgramInstantSemantics,
    ProgramInstantSilence,
    ProgramInstantVideo,
    ProgramInvalidCode,
    ProgramRangeRequest,
    ProgramRangeSemantics,
    ProgramSegment,
    ProgramSegmentAudio,
    ProgramSemantics,
    ProgramSilenceReason,
    ProgramSourceKey,
    ProgramTimeQuery,
    ProgramTimeState,
    ProgramUnknownCode,
    ProgramUnsupportedCode,
    ProgramVideoSpan,
)
from tests.program.test_program_models_foundation import (
    AUDIO_SOURCE,
    VIDEO_SOURCE,
    make_audio_dependency,
    make_correlation,
    make_header,
    make_video_dependency,
)


BASE_RANGE = TimeRange(Time.zero(), Time.seconds(2))


def make_video_span(**overrides: object) -> ProgramVideoSpan:
    values: dict[str, object] = {
        "track_id": "video-track-1",
        "clip_id": "video-clip-1",
        "source": VIDEO_SOURCE,
        "timeline_range": BASE_RANGE,
        "source_range": TimeRange(Time.seconds(5), Time.seconds(2)),
        "conform": ConformPolicy.NONE,
    }
    values.update(overrides)
    return ProgramVideoSpan(**values)  # type: ignore[arg-type]


def make_audio_span(**overrides: object) -> ProgramAudioSpan:
    values: dict[str, object] = {
        "link_id": "link-1",
        "track_id": "audio-track-1",
        "clip_id": "audio-clip-1",
        "source": AUDIO_SOURCE,
        "linked_video_source": VIDEO_SOURCE,
        "timeline_range": BASE_RANGE,
        "source_range": TimeRange(Time.seconds(5), Time.seconds(2)),
    }
    values.update(overrides)
    return ProgramAudioSpan(**values)  # type: ignore[arg-type]


def make_segment(
    timeline_range: TimeRange = BASE_RANGE,
    *,
    content_kind: ProgramContentKind = ProgramContentKind.VIDEO_ONLY,
    silence_reason: ProgramSilenceReason = ProgramSilenceReason.VIDEO_ONLY_ASSET,
) -> ProgramSegment:
    if content_kind is ProgramContentKind.GAP:
        return ProgramSegment(
            timeline_range=timeline_range,
            content_kind=content_kind,
            video=None,
            audio=ProgramAudioSilence(timeline_range, silence_reason),
        )

    video = make_video_span(
        timeline_range=timeline_range,
        source_range=TimeRange(Time.seconds(5), timeline_range.duration),
    )
    if content_kind is ProgramContentKind.VIDEO_AUDIO:
        audio: ProgramSegmentAudio = make_audio_span(
            timeline_range=timeline_range,
            source_range=TimeRange(Time.seconds(5), timeline_range.duration),
        )
    else:
        audio = ProgramAudioSilence(timeline_range, silence_reason)
    return ProgramSegment(timeline_range, content_kind, video, audio)


def make_instant_header(
    *,
    eos: Time = Time.seconds(4),
    edit_rate: FrameRate = FrameRate(2, 1),
) -> ProgramHeader:
    return make_header(content_end=eos, eos=eos, edit_rate=edit_rate)


def frame_time(at: Time, rate: FrameRate) -> Time:
    position = at.to_fraction() * Fraction(rate.numerator, rate.denominator)
    return Time.frames(position.numerator // position.denominator, rate)


def make_instant_video(
    at: Time = Time.seconds(Fraction(3, 4)),
    *,
    rate: FrameRate = FrameRate(2, 1),
    **overrides: object,
) -> ProgramInstantVideo:
    values: dict[str, object] = {
        "track_id": "video-track-1",
        "clip_id": "video-clip-1",
        "source": VIDEO_SOURCE,
        "frame_time": frame_time(at, rate),
        "source_time": Time.seconds(5),
        "sample_time": Time.seconds(5),
        "source_frame": 10,
        "conform": ConformPolicy.NONE,
    }
    values.update(overrides)
    return ProgramInstantVideo(**values)  # type: ignore[arg-type]


def make_instant_audio(at: Time, **overrides: object) -> ProgramInstantAudio:
    values: dict[str, object] = {
        "link_id": "link-1",
        "track_id": "audio-track-1",
        "clip_id": "audio-clip-1",
        "source": AUDIO_SOURCE,
        "linked_video_source": VIDEO_SOURCE,
        "program_time": at,
        "source_time": Time.seconds(5),
    }
    values.update(overrides)
    return ProgramInstantAudio(**values)  # type: ignore[arg-type]


def make_full_semantics() -> ProgramFullSemantics:
    header = make_instant_header(eos=Time.seconds(2))
    return ProgramFullSemantics(
        header=header,
        is_empty=False,
        segments=(make_segment(),),
    )


def test_semantic_dataclass_fields_and_aliases_match_contract() -> None:
    expected = {
        ProgramVideoSpan: (
            "track_id",
            "clip_id",
            "source",
            "timeline_range",
            "source_range",
            "conform",
        ),
        ProgramAudioSpan: (
            "link_id",
            "track_id",
            "clip_id",
            "source",
            "linked_video_source",
            "timeline_range",
            "source_range",
        ),
        ProgramAudioSilence: ("timeline_range", "reason"),
        ProgramSegment: ("timeline_range", "content_kind", "video", "audio"),
        ProgramInstantVideo: (
            "track_id",
            "clip_id",
            "source",
            "frame_time",
            "source_time",
            "sample_time",
            "source_frame",
            "conform",
        ),
        ProgramInstantAudio: (
            "link_id",
            "track_id",
            "clip_id",
            "source",
            "linked_video_source",
            "program_time",
            "source_time",
            "kind",
        ),
        ProgramInstantSilence: ("reason", "program_time", "kind"),
        ProgramInstantSemantics: (
            "header",
            "at",
            "state",
            "content_kind",
            "video",
            "audio",
        ),
        ProgramFullSemantics: ("header", "is_empty", "segments"),
        ProgramRangeSemantics: ("header", "requested_range", "segments"),
        ProgramEvaluationSuccess: (
            "correlation",
            "query",
            "semantics",
            "source_dependencies",
            "capability_requirements",
            "issues",
            "status",
        ),
        ProgramEvaluationInvalid: (
            "correlation",
            "query",
            "issues",
            "semantics",
            "source_dependencies",
            "capability_requirements",
            "status",
        ),
        ProgramEvaluationUnsupported: (
            "correlation",
            "query",
            "issues",
            "semantics",
            "source_dependencies",
            "capability_requirements",
            "status",
        ),
        ProgramEvaluationUnknown: (
            "correlation",
            "query",
            "issues",
            "semantics",
            "source_dependencies",
            "capability_requirements",
            "status",
        ),
    }

    for model_type, field_names in expected.items():
        assert tuple(value.name for value in fields(model_type)) == field_names

    assert get_args(ProgramSegmentAudio) == (ProgramAudioSpan, ProgramAudioSilence)
    assert get_args(ProgramSemantics) == (
        ProgramFullSemantics,
        ProgramInstantSemantics,
        ProgramRangeSemantics,
    )
    assert get_args(ProgramEvaluationResult) == (
        ProgramEvaluationSuccess,
        ProgramEvaluationInvalid,
        ProgramEvaluationUnsupported,
        ProgramEvaluationUnknown,
    )


def test_program_package_root_publishes_semantic_models() -> None:
    for name in (
        "ProgramVideoSpan",
        "ProgramSegment",
        "ProgramInstantSemantics",
        "ProgramFullSemantics",
        "ProgramEvaluationSuccess",
        "ProgramEvaluationResult",
    ):
        assert name in program.__all__
        assert getattr(program, name) is globals()[name]


@pytest.mark.parametrize(
    "instance",
    (
        make_video_span(),
        make_audio_span(),
        ProgramAudioSilence(BASE_RANGE, ProgramSilenceReason.PROGRAM_GAP),
        make_segment(),
        make_instant_video(),
        make_instant_audio(Time.zero()),
        ProgramInstantSilence(ProgramSilenceReason.PROGRAM_GAP, Time.zero()),
        ProgramInstantSemantics(
            make_instant_header(eos=Time.zero()),
            Time.zero(),
            ProgramTimeState.EMPTY,
            None,
            None,
            None,
        ),
        ProgramFullSemantics(
            make_instant_header(eos=Time.zero()),
            True,
            (),
        ),
        ProgramRangeSemantics(
            make_instant_header(),
            BASE_RANGE,
            (make_segment(),),
        ),
        ProgramEvaluationSuccess(
            make_correlation(),
            FullProgramQuery(),
            make_full_semantics(),
            (),
            (),
        ),
        ProgramEvaluationInvalid(
            make_correlation(),
            FullProgramQuery(),
            (
                ProgramEvaluationIssue(
                    ProgramInvalidCode.INVALID_PROJECT_TYPE,
                    "project",
                ),
            ),
        ),
        ProgramEvaluationUnsupported(
            make_correlation(),
            FullProgramQuery(),
            (
                ProgramEvaluationIssue(
                    ProgramUnsupportedCode.TEXT_CLIP,
                    "timeline.items.text-1",
                ),
            ),
        ),
        ProgramEvaluationUnknown(
            make_correlation(),
            FullProgramQuery(),
            (
                ProgramEvaluationIssue(
                    ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
                    "timeline.items.future-1",
                ),
            ),
        ),
    ),
)
def test_semantic_and_result_dataclasses_are_frozen_slotted_without_payload(
    instance: object,
) -> None:
    assert not hasattr(instance, "__dict__")
    first_field = fields(instance)[0].name
    with pytest.raises(FrozenInstanceError):
        setattr(instance, first_field, getattr(instance, first_field))

    assert "payload" not in {value.name for value in fields(instance)}


def test_spans_and_silence_accept_exact_core_types() -> None:
    video = make_video_span()
    audio = make_audio_span()
    silence = ProgramAudioSilence(
        BASE_RANGE,
        ProgramSilenceReason.PROGRAM_GAP,
    )

    assert video.source.kind is StreamKind.VIDEO
    assert video.timeline_range.duration == video.source_range.duration
    assert audio.source.kind is StreamKind.AUDIO
    assert audio.linked_video_source == video.source
    assert audio.timeline_range.duration == audio.source_range.duration
    assert not hasattr(silence, "source")
    assert not hasattr(silence, "link_id")


@pytest.mark.parametrize(
    "overrides",
    (
        {"track_id": ""},
        {"clip_id": 1},
        {"source": AUDIO_SOURCE},
        {"source": None},
        {"timeline_range": None},
        {
            "timeline_range": TimeRange(
                Time.seconds(-1),
                Time.seconds(2),
            )
        },
        {"source_range": TimeRange(Time.zero(), Time.seconds(1))},
        {"conform": "none"},
    ),
)
def test_video_span_rejects_invalid_type_kind_or_range(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_video_span(**overrides)


@pytest.mark.parametrize(
    "overrides",
    (
        {"link_id": ""},
        {"track_id": None},
        {"clip_id": 1},
        {"source": VIDEO_SOURCE},
        {"linked_video_source": AUDIO_SOURCE},
        {
            "source": ProgramSourceKey(
                "different-asset",
                "audio-1",
                StreamKind.AUDIO,
            )
        },
        {"timeline_range": None},
        {"source_range": TimeRange(Time.zero(), Time.seconds(1))},
    ),
)
def test_audio_span_rejects_invalid_link_source_or_range(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_audio_span(**overrides)


@pytest.mark.parametrize(
    "arguments",
    (
        (None, ProgramSilenceReason.PROGRAM_GAP),
        (
            TimeRange(Time.seconds(-1), Time.seconds(1)),
            ProgramSilenceReason.PROGRAM_GAP,
        ),
        (BASE_RANGE, "program_gap"),
    ),
)
def test_audio_silence_rejects_invalid_range_or_reason(
    arguments: tuple[object, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        ProgramAudioSilence(*arguments)  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        ProgramAudioSilence(
            BASE_RANGE,
            ProgramSilenceReason.PROGRAM_GAP,
            source=VIDEO_SOURCE,  # type: ignore[call-arg]
        )


@pytest.mark.parametrize(
    ("content_kind", "has_video", "audio_kind", "reason", "allowed"),
    tuple(
        (
            content_kind,
            has_video,
            audio_kind,
            reason,
            (
                content_kind is ProgramContentKind.GAP
                and not has_video
                and audio_kind == "silence"
                and reason is ProgramSilenceReason.PROGRAM_GAP
            )
            or (
                content_kind is ProgramContentKind.VIDEO_ONLY
                and has_video
                and audio_kind == "silence"
                and reason
                in (
                    ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
                    ProgramSilenceReason.VIDEO_ONLY_ASSET,
                )
            )
            or (
                content_kind is ProgramContentKind.VIDEO_AUDIO
                and has_video
                and audio_kind == "linked"
            ),
        )
        for content_kind in ProgramContentKind
        for has_video in (False, True)
        for audio_kind, reason in (
            ("silence", ProgramSilenceReason.PROGRAM_GAP),
            ("silence", ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED),
            ("silence", ProgramSilenceReason.VIDEO_ONLY_ASSET),
            ("linked", None),
        )
    ),
)
def test_program_segment_enforces_complete_v01_combination_matrix(
    content_kind: ProgramContentKind,
    has_video: bool,
    audio_kind: str,
    reason: ProgramSilenceReason | None,
    allowed: bool,
) -> None:
    video = make_video_span() if has_video else None
    audio: ProgramSegmentAudio
    if audio_kind == "linked":
        audio = make_audio_span()
    else:
        assert reason is not None
        audio = ProgramAudioSilence(BASE_RANGE, reason)

    if allowed:
        segment = ProgramSegment(BASE_RANGE, content_kind, video, audio)
        assert segment.content_kind is content_kind
    else:
        with pytest.raises(ValueError):
            ProgramSegment(BASE_RANGE, content_kind, video, audio)


def test_program_segment_rejects_range_source_or_link_mismatch() -> None:
    other_range = TimeRange(Time.seconds(1), Time.seconds(1))
    with pytest.raises(ValueError):
        ProgramSegment(
            BASE_RANGE,
            ProgramContentKind.VIDEO_ONLY,
            make_video_span(timeline_range=other_range),
            ProgramAudioSilence(
                BASE_RANGE,
                ProgramSilenceReason.VIDEO_ONLY_ASSET,
            ),
        )

    other_video = ProgramSourceKey(
        "asset-other",
        "video-2",
        StreamKind.VIDEO,
    )
    with pytest.raises(ValueError):
        ProgramSegment(
            BASE_RANGE,
            ProgramContentKind.VIDEO_AUDIO,
            make_video_span(source=other_video),
            make_audio_span(),
        )

    with pytest.raises(ValueError):
        ProgramSegment(
            BASE_RANGE,
            ProgramContentKind.VIDEO_AUDIO,
            make_video_span(),
            make_audio_span(track_id="video-track-1"),
        )
    with pytest.raises(ValueError):
        ProgramSegment(
            BASE_RANGE,
            ProgramContentKind.VIDEO_AUDIO,
            make_video_span(),
            make_audio_span(clip_id="video-clip-1"),
        )


def test_instant_leaf_dtos_accept_closed_combinations_and_fix_kinds() -> None:
    none_video = make_instant_video(source_frame=None)
    nearest_video = make_instant_video(
        sample_time=Time.seconds(Fraction(21, 4)),
        source_frame=21,
        conform=ConformPolicy.NEAREST_FRAME,
    )
    audio = make_instant_audio(Time.seconds(1))
    silence = ProgramInstantSilence(
        ProgramSilenceReason.PROGRAM_GAP,
        Time.seconds(1),
    )

    assert none_video.sample_time == none_video.source_time
    assert nearest_video.source_frame == 21
    assert audio.kind is ProgramAudioKind.LINKED_ORIGINAL
    assert silence.kind is ProgramAudioKind.CANONICAL_SILENCE
    assert fields(ProgramInstantAudio)[-1].init is False
    assert fields(ProgramInstantSilence)[-1].init is False
    with pytest.raises(TypeError):
        make_instant_audio(
            Time.zero(),
            kind=ProgramAudioKind.CANONICAL_SILENCE,
        )


@pytest.mark.parametrize(
    "overrides",
    (
        {"track_id": ""},
        {"clip_id": None},
        {"source": AUDIO_SOURCE},
        {"frame_time": 0},
        {"frame_time": Time.seconds(-1)},
        {"source_time": Time.seconds(-1)},
        {"sample_time": Time.seconds(-1)},
        {"source_frame": True},
        {"source_frame": -1},
        {"source_frame": 1.0},
        {"conform": "none"},
        {"sample_time": Time.seconds(6)},
        {"conform": ConformPolicy.NEAREST_FRAME, "source_frame": None},
    ),
)
def test_instant_video_rejects_invalid_leaf_values(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_instant_video(**overrides)


@pytest.mark.parametrize(
    "overrides",
    (
        {"link_id": ""},
        {"track_id": 1},
        {"clip_id": None},
        {"source": VIDEO_SOURCE},
        {"linked_video_source": AUDIO_SOURCE},
        {
            "source": ProgramSourceKey(
                "asset-other",
                "audio-other",
                StreamKind.AUDIO,
            )
        },
        {"program_time": 0},
        {"program_time": Time.seconds(-1)},
        {"source_time": Time.seconds(-1)},
    ),
)
def test_instant_audio_rejects_invalid_leaf_values(
    overrides: dict[str, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        make_instant_audio(Time.zero(), **overrides)


@pytest.mark.parametrize(
    "arguments",
    (
        ("program_gap", Time.zero()),
        (ProgramSilenceReason.PROGRAM_GAP, 0),
        (ProgramSilenceReason.PROGRAM_GAP, Time.seconds(-1)),
    ),
)
def test_instant_silence_rejects_invalid_leaf_values(
    arguments: tuple[object, object],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        ProgramInstantSilence(*arguments)  # type: ignore[arg-type]


def test_instant_semantics_accepts_complete_state_matrix_and_boundaries() -> None:
    empty_header = make_instant_header(eos=Time.zero())
    header = make_instant_header()
    at = Time.seconds(Fraction(3, 4))
    video = make_instant_video(at)

    values = (
        ProgramInstantSemantics(
            empty_header,
            Time.zero(),
            ProgramTimeState.EMPTY,
            None,
            None,
            None,
        ),
        ProgramInstantSemantics(
            empty_header,
            Time.seconds(1),
            ProgramTimeState.AFTER_EOS,
            None,
            None,
            None,
        ),
        ProgramInstantSemantics(
            header,
            at,
            ProgramTimeState.GAP,
            ProgramContentKind.GAP,
            None,
            ProgramInstantSilence(ProgramSilenceReason.PROGRAM_GAP, at),
        ),
        ProgramInstantSemantics(
            header,
            at,
            ProgramTimeState.CONTENT,
            ProgramContentKind.VIDEO_ONLY,
            video,
            ProgramInstantSilence(
                ProgramSilenceReason.VIDEO_ONLY_ASSET,
                at,
            ),
        ),
        ProgramInstantSemantics(
            header,
            at,
            ProgramTimeState.CONTENT,
            ProgramContentKind.VIDEO_AUDIO,
            video,
            make_instant_audio(at),
        ),
        ProgramInstantSemantics(
            header,
            header.eos,
            ProgramTimeState.EOS,
            None,
            None,
            None,
        ),
        ProgramInstantSemantics(
            header,
            Time.seconds(5),
            ProgramTimeState.AFTER_EOS,
            None,
            None,
            None,
        ),
    )

    assert tuple(value.state for value in values) == (
        ProgramTimeState.EMPTY,
        ProgramTimeState.AFTER_EOS,
        ProgramTimeState.GAP,
        ProgramTimeState.CONTENT,
        ProgramTimeState.CONTENT,
        ProgramTimeState.EOS,
        ProgramTimeState.AFTER_EOS,
    )


@pytest.mark.parametrize(
    ("header", "at", "state", "content_kind", "video", "audio"),
    (
        (
            make_instant_header(eos=Time.zero()),
            Time.zero(),
            ProgramTimeState.EOS,
            None,
            None,
            None,
        ),
        (
            make_instant_header(),
            Time.zero(),
            ProgramTimeState.EMPTY,
            None,
            None,
            None,
        ),
        (
            make_instant_header(),
            Time.seconds(4),
            ProgramTimeState.CONTENT,
            ProgramContentKind.VIDEO_ONLY,
            make_instant_video(Time.seconds(4)),
            ProgramInstantSilence(
                ProgramSilenceReason.VIDEO_ONLY_ASSET,
                Time.seconds(4),
            ),
        ),
        (
            make_instant_header(),
            Time.seconds(5),
            ProgramTimeState.EOS,
            None,
            None,
            None,
        ),
        (
            make_instant_header(),
            Time.zero(),
            ProgramTimeState.GAP,
            ProgramContentKind.GAP,
            None,
            ProgramInstantSilence(
                ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
                Time.zero(),
            ),
        ),
        (
            make_instant_header(),
            Time.zero(),
            ProgramTimeState.CONTENT,
            ProgramContentKind.AUDIO_ONLY,
            None,
            ProgramInstantSilence(
                ProgramSilenceReason.VISIBLE_VIDEO_UNLINKED,
                Time.zero(),
            ),
        ),
        (
            make_instant_header(),
            Time.zero(),
            ProgramTimeState.CONTENT,
            ProgramContentKind.VIDEO_ONLY,
            make_instant_video(Time.zero()),
            ProgramInstantSilence(
                ProgramSilenceReason.PROGRAM_GAP,
                Time.zero(),
            ),
        ),
        (
            make_instant_header(),
            Time.zero(),
            ProgramTimeState.CONTENT,
            ProgramContentKind.VIDEO_AUDIO,
            make_instant_video(Time.zero()),
            make_instant_audio(Time.seconds(1)),
        ),
        (
            make_instant_header(),
            Time.zero(),
            ProgramTimeState.CONTENT,
            ProgramContentKind.VIDEO_ONLY,
            make_instant_video(Time.zero(), frame_time=Time.seconds(1)),
            ProgramInstantSilence(
                ProgramSilenceReason.VIDEO_ONLY_ASSET,
                Time.zero(),
            ),
        ),
    ),
)
def test_instant_semantics_rejects_invalid_state_content_or_time_relation(
    header: ProgramHeader,
    at: Time,
    state: ProgramTimeState,
    content_kind: ProgramContentKind | None,
    video: ProgramInstantVideo | None,
    audio: ProgramInstantAudio | ProgramInstantSilence | None,
) -> None:
    with pytest.raises(ValueError):
        ProgramInstantSemantics(
            header,
            at,
            state,
            content_kind,
            video,
            audio,
        )


def test_instant_semantics_rejects_negative_at_and_linked_source_mismatch() -> None:
    with pytest.raises(ValueError):
        ProgramInstantSemantics(
            make_instant_header(),
            Time.seconds(-1),
            ProgramTimeState.GAP,
            ProgramContentKind.GAP,
            None,
            ProgramInstantSilence(
                ProgramSilenceReason.PROGRAM_GAP,
                Time.zero(),
            ),
        )

    at = Time.seconds(1)
    other_video = ProgramSourceKey(
        "asset-video",
        "video-other",
        StreamKind.VIDEO,
    )
    with pytest.raises(ValueError):
        ProgramInstantSemantics(
            make_instant_header(),
            at,
            ProgramTimeState.CONTENT,
            ProgramContentKind.VIDEO_AUDIO,
            make_instant_video(at, source=other_video),
            make_instant_audio(at),
        )


def test_full_semantics_enforces_empty_and_non_empty_exact_partition() -> None:
    empty_header = make_instant_header(eos=Time.zero())
    empty = ProgramFullSemantics(empty_header, True, ())
    assert empty.is_empty is True
    assert empty.segments == ()

    header = make_instant_header(eos=Time.seconds(4))
    first_range = TimeRange(Time.zero(), Time.seconds(1))
    second_range = TimeRange(Time.seconds(1), Time.seconds(3))
    full = ProgramFullSemantics(
        header,
        False,
        (
            make_segment(
                first_range,
                content_kind=ProgramContentKind.GAP,
                silence_reason=ProgramSilenceReason.PROGRAM_GAP,
            ),
            make_segment(second_range),
        ),
    )
    assert full.segments[0].timeline_range.end == full.segments[1].timeline_range.start
    assert full.segments[-1].timeline_range.end == header.eos


@pytest.mark.parametrize(
    ("header", "is_empty", "segments"),
    (
        (make_instant_header(eos=Time.zero()), False, ()),
        (
            make_instant_header(eos=Time.zero()),
            True,
            (make_segment(),),
        ),
        (make_instant_header(eos=Time.seconds(2)), True, (make_segment(),)),
        (make_instant_header(eos=Time.seconds(2)), False, ()),
        (
            make_instant_header(eos=Time.seconds(3)),
            False,
            (make_segment(),),
        ),
        (
            make_instant_header(eos=Time.seconds(4)),
            False,
            (
                make_segment(
                    TimeRange(Time.seconds(2), Time.seconds(2)),
                ),
                make_segment(),
            ),
        ),
    ),
)
def test_full_semantics_rejects_false_empty_or_non_partition(
    header: ProgramHeader,
    is_empty: bool,
    segments: tuple[ProgramSegment, ...],
) -> None:
    with pytest.raises(ValueError):
        ProgramFullSemantics(header, is_empty, segments)


def test_full_semantics_requires_exact_bool_and_tuple() -> None:
    with pytest.raises(TypeError):
        ProgramFullSemantics(make_instant_header(eos=Time.zero()), 1, ())
    with pytest.raises(TypeError):
        ProgramFullSemantics(
            make_instant_header(eos=Time.seconds(2)),
            False,
            [make_segment()],  # type: ignore[arg-type]
        )


def test_range_semantics_enforces_exact_partition_and_eos_boundary() -> None:
    header = make_instant_header(eos=Time.seconds(4))
    requested = TimeRange(Time.seconds(1), Time.seconds(3))
    first_range = TimeRange(Time.seconds(1), Time.seconds(1))
    second_range = TimeRange(Time.seconds(2), Time.seconds(2))
    semantics = ProgramRangeSemantics(
        header,
        requested,
        (
            make_segment(first_range),
            make_segment(
                second_range,
                content_kind=ProgramContentKind.GAP,
                silence_reason=ProgramSilenceReason.PROGRAM_GAP,
            ),
        ),
    )

    assert semantics.segments[0].timeline_range.start == requested.start
    assert semantics.segments[-1].timeline_range.end == header.eos


@pytest.mark.parametrize(
    ("header", "requested", "segments"),
    (
        (
            make_instant_header(eos=Time.zero()),
            TimeRange(Time.zero(), Time.seconds(1)),
            (),
        ),
        (
            make_instant_header(eos=Time.seconds(4)),
            TimeRange(Time.seconds(4), Time.seconds(1)),
            (make_segment(TimeRange(Time.seconds(4), Time.seconds(1))),),
        ),
        (
            make_instant_header(eos=Time.seconds(4)),
            TimeRange(Time.seconds(3), Time.seconds(2)),
            (make_segment(TimeRange(Time.seconds(3), Time.seconds(2))),),
        ),
        (
            make_instant_header(eos=Time.seconds(4)),
            TimeRange(Time.seconds(1), Time.seconds(2)),
            (),
        ),
        (
            make_instant_header(eos=Time.seconds(4)),
            TimeRange(Time.seconds(1), Time.seconds(2)),
            (make_segment(TimeRange(Time.seconds(2), Time.seconds(1))),),
        ),
        (
            make_instant_header(eos=Time.seconds(4)),
            TimeRange(Time.seconds(1), Time.seconds(2)),
            (make_segment(TimeRange(Time.seconds(1), Time.seconds(1))),),
        ),
    ),
)
def test_range_semantics_rejects_empty_cross_eos_or_non_partition(
    header: ProgramHeader,
    requested: TimeRange,
    segments: tuple[ProgramSegment, ...],
) -> None:
    with pytest.raises(ValueError):
        ProgramRangeSemantics(header, requested, segments)


def test_range_semantics_rejects_negative_start_or_non_tuple() -> None:
    with pytest.raises(ValueError):
        ProgramRangeSemantics(
            make_instant_header(),
            TimeRange(Time.seconds(-1), Time.seconds(1)),
            (make_segment(TimeRange(Time.zero(), Time.seconds(1))),),
        )
    with pytest.raises(TypeError):
        ProgramRangeSemantics(
            make_instant_header(),
            BASE_RANGE,
            [make_segment()],  # type: ignore[arg-type]
        )


def test_success_accepts_each_query_mode_and_exact_semantics() -> None:
    correlation = make_correlation()
    full = make_full_semantics()
    at = Time.seconds(Fraction(3, 4))
    instant = ProgramInstantSemantics(
        make_instant_header(),
        at,
        ProgramTimeState.CONTENT,
        ProgramContentKind.VIDEO_ONLY,
        make_instant_video(at),
        ProgramInstantSilence(ProgramSilenceReason.VIDEO_ONLY_ASSET, at),
    )
    requested = TimeRange(Time.zero(), Time.seconds(2))
    range_semantics = ProgramRangeSemantics(
        make_instant_header(),
        requested,
        (make_segment(),),
    )

    results = (
        ProgramEvaluationSuccess(
            correlation,
            FullProgramQuery(),
            full,
            (),
            (),
        ),
        ProgramEvaluationSuccess(
            correlation,
            ProgramTimeQuery(at),
            instant,
            (),
            (),
        ),
        ProgramEvaluationSuccess(
            correlation,
            ProgramRangeRequest(requested.start, requested.duration),
            range_semantics,
            (),
            (),
        ),
    )

    assert all(result.status is ProgramEvaluationStatus.SUCCESS for result in results)
    assert all(result.issues == () for result in results)


@pytest.mark.parametrize(
    ("query", "semantics"),
    (
        (
            FullProgramQuery(),
            ProgramFullSemantics(
                make_instant_header(eos=Time.zero()),
                True,
                (),
            ),
        ),
        (FullProgramQuery(), None),
        (
            ProgramTimeQuery(Time.zero()),
            ProgramInstantSemantics(
                make_instant_header(eos=Time.zero()),
                Time.seconds(1),
                ProgramTimeState.AFTER_EOS,
                None,
                None,
                None,
            ),
        ),
        (
            ProgramRangeRequest(Time.zero(), Time.seconds(1)),
            ProgramRangeSemantics(
                make_instant_header(),
                BASE_RANGE,
                (make_segment(),),
            ),
        ),
    ),
)
def test_success_rejects_wrong_semantics_type_or_exact_query_value(
    query: object,
    semantics: object,
) -> None:
    if isinstance(query, FullProgramQuery) and isinstance(
        semantics,
        ProgramFullSemantics,
    ):
        wrong_semantics: object = ProgramInstantSemantics(
            make_instant_header(eos=Time.zero()),
            Time.zero(),
            ProgramTimeState.EMPTY,
            None,
            None,
            None,
        )
    else:
        wrong_semantics = semantics
    with pytest.raises((TypeError, ValueError)):
        ProgramEvaluationSuccess(
            make_correlation(),
            query,  # type: ignore[arg-type]
            wrong_semantics,  # type: ignore[arg-type]
            (),
            (),
        )


def test_success_rejects_issues_or_wrong_result_input_types() -> None:
    issue = ProgramEvaluationIssue(
        ProgramInvalidCode.INVALID_PROJECT_TYPE,
        "project",
    )
    with pytest.raises(ValueError):
        ProgramEvaluationSuccess(
            make_correlation(),
            FullProgramQuery(),
            make_full_semantics(),
            (),
            (),
            (issue,),
        )
    with pytest.raises(TypeError):
        ProgramEvaluationSuccess(
            None,  # type: ignore[arg-type]
            FullProgramQuery(),
            make_full_semantics(),
            (),
            (),
        )
    with pytest.raises(TypeError):
        ProgramEvaluationSuccess(
            make_correlation(),
            "full",  # type: ignore[arg-type]
            make_full_semantics(),
            (),
            (),
        )


@pytest.mark.parametrize(
    ("result_type", "code", "status"),
    (
        (
            ProgramEvaluationInvalid,
            ProgramInvalidCode.CORE_GRAPH_INVALID,
            ProgramEvaluationStatus.INVALID,
        ),
        (
            ProgramEvaluationUnsupported,
            ProgramUnsupportedCode.TEXT_CLIP,
            ProgramEvaluationStatus.UNSUPPORTED,
        ),
        (
            ProgramEvaluationUnknown,
            ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
            ProgramEvaluationStatus.UNKNOWN,
        ),
    ),
)
def test_failure_results_fix_fields_and_accept_only_own_issue_family(
    result_type: type,
    code: ProgramInvalidCode | ProgramUnsupportedCode | ProgramUnknownCode,
    status: ProgramEvaluationStatus,
) -> None:
    issue = ProgramEvaluationIssue(code, "timeline")
    result = result_type(
        make_correlation(),
        FullProgramQuery(),
        (issue, issue),
    )

    assert result.status is status
    assert result.semantics is None
    assert result.source_dependencies == ()
    assert result.capability_requirements == ()
    assert result.issues == (issue,)
    for fixed_name in (
        "semantics",
        "source_dependencies",
        "capability_requirements",
        "status",
    ):
        assert fields(result_type)[
            tuple(value.name for value in fields(result_type)).index(fixed_name)
        ].init is False


@pytest.mark.parametrize(
    ("result_type", "issue"),
    (
        (
            ProgramEvaluationInvalid,
            ProgramEvaluationIssue(
                ProgramUnsupportedCode.TEXT_CLIP,
                "timeline",
            ),
        ),
        (
            ProgramEvaluationUnsupported,
            ProgramEvaluationIssue(
                ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
                "timeline",
            ),
        ),
        (
            ProgramEvaluationUnknown,
            ProgramEvaluationIssue(
                ProgramInvalidCode.CORE_GRAPH_INVALID,
                "timeline",
            ),
        ),
    ),
)
def test_failure_results_reject_empty_or_wrong_issue_family(
    result_type: type,
    issue: ProgramEvaluationIssue,
) -> None:
    with pytest.raises(ValueError):
        result_type(make_correlation(), FullProgramQuery(), ())
    with pytest.raises(ValueError):
        result_type(make_correlation(), FullProgramQuery(), (issue,))
    with pytest.raises(TypeError):
        result_type(make_correlation(), FullProgramQuery(), [issue])


def test_result_tuples_are_sorted_deduplicated_and_unicode_scalar_ordered() -> None:
    source_ids = ("𐀀", "中", "Ω", "A")
    video_dependencies = tuple(
        make_video_dependency(
            source=ProgramSourceKey(asset_id, "video", StreamKind.VIDEO),
        )
        for asset_id in source_ids
    )
    audio_dependency = make_audio_dependency(
        source=ProgramSourceKey("𐀀", "audio", StreamKind.AUDIO),
    )
    requirements = tuple(
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
            source=dependency.source,
        )
        for dependency in reversed(video_dependencies)
    )
    background = ProgramCapabilityRequirement(
        ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND
    )

    result = ProgramEvaluationSuccess(
        make_correlation(),
        FullProgramQuery(),
        make_full_semantics(),
        video_dependencies
        + (audio_dependency, video_dependencies[0], audio_dependency),
        (background,) + requirements + (requirements[0], background),
    )

    assert tuple(
        dependency.source.kind for dependency in result.source_dependencies
    ) == (StreamKind.AUDIO,) + (StreamKind.VIDEO,) * 4
    assert tuple(
        dependency.source.asset_id
        for dependency in result.source_dependencies[1:]
    ) == ("A", "Ω", "中", "𐀀")
    assert tuple(
        requirement.source.asset_id
        for requirement in result.capability_requirements[:-1]
        if requirement.source is not None
    ) == ("A", "Ω", "中", "𐀀")
    assert result.capability_requirements[-1] == background

    issues = tuple(
        ProgramEvaluationIssue(
            ProgramInvalidCode.CORE_GRAPH_INVALID,
            path,
            entity_id=f"entity-{path}",
            related_entity_ids=("关联-𐀀", "关联-A", "关联-𐀀"),
        )
        for path in source_ids
    )
    invalid = ProgramEvaluationInvalid(
        make_correlation(),
        FullProgramQuery(),
        tuple(reversed(issues)) + (issues[0],),
    )
    assert tuple(issue.path for issue in invalid.issues) == (
        "A",
        "Ω",
        "中",
        "𐀀",
    )
    assert all(
        issue.related_entity_ids == ("关联-A", "关联-𐀀")
        for issue in invalid.issues
    )


def test_result_tuple_normalization_rejects_wrong_elements_or_conflicts() -> None:
    with pytest.raises(TypeError):
        ProgramEvaluationSuccess(
            make_correlation(),
            FullProgramQuery(),
            make_full_semantics(),
            [make_video_dependency()],  # type: ignore[arg-type]
            (),
        )
    with pytest.raises(TypeError):
        ProgramEvaluationSuccess(
            make_correlation(),
            FullProgramQuery(),
            make_full_semantics(),
            (),
            ("black",),  # type: ignore[arg-type]
        )

    conflicting = make_video_dependency(
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/program/media/other.mov",
        )
    )
    with pytest.raises(ValueError):
        ProgramEvaluationSuccess(
            make_correlation(),
            FullProgramQuery(),
            make_full_semantics(),
            (make_video_dependency(), conflicting),
            (),
        )

    first = ProgramEvaluationIssue(
        ProgramInvalidCode.NEGATIVE_TIME,
        "query.at",
        at=Time.seconds(-1),
    )
    same_sort_key = ProgramEvaluationIssue(
        ProgramInvalidCode.NEGATIVE_TIME,
        "query.at",
        at=Time.seconds(-2),
    )
    with pytest.raises(ValueError):
        ProgramEvaluationInvalid(
            make_correlation(),
            ProgramTimeQuery(Time.seconds(-1)),
            (first, same_sort_key),
        )


def test_semantic_models_reject_open_payload_fields() -> None:
    with pytest.raises(TypeError):
        ProgramVideoSpan(
            track_id="video-track-1",
            clip_id="video-clip-1",
            source=VIDEO_SOURCE,
            timeline_range=BASE_RANGE,
            source_range=BASE_RANGE,
            conform=ConformPolicy.NONE,
            payload={},  # type: ignore[call-arg]
        )
    with pytest.raises(TypeError):
        ProgramEvaluationInvalid(
            make_correlation(),
            FullProgramQuery(),
            (
                ProgramEvaluationIssue(
                    ProgramInvalidCode.INVALID_PROJECT_TYPE,
                    "project",
                ),
            ),
            payload={},  # type: ignore[call-arg]
        )
