from __future__ import annotations

import pytest

from movix.core import StreamKind
from movix.program import (
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramContentKind,
    ProgramEvaluationIssue,
    ProgramInvalidCode,
    ProgramSourceKey,
    ProgramUnsupportedCode,
)


def test_audio_capability_requires_exact_audio_source() -> None:
    source = ProgramSourceKey("asset", "audio", StreamKind.AUDIO)
    assert ProgramCapabilityRequirement(
        ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
        source=source,
    ).source == source
    with pytest.raises(ValueError, match="exact AUDIO"):
        ProgramCapabilityRequirement(
            ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
            source=ProgramSourceKey("asset", "video", StreamKind.VIDEO),
        )


def test_unsupported_code_only_retains_text_clip() -> None:
    assert tuple(ProgramUnsupportedCode) == (ProgramUnsupportedCode.TEXT_CLIP,)
    issue = ProgramEvaluationIssue(
        code=ProgramUnsupportedCode.TEXT_CLIP,
        path="timelines.timeline-1.tracks.subtitle.items.text-1",
        entity_id="text-1",
    )
    assert issue.detected_content_kind is None
    assert ProgramInvalidCode.CORE_GRAPH_INVALID is not issue.code


def test_audio_content_kind_is_public_and_old_audio_aliases_are_absent() -> None:
    assert ProgramContentKind.AUDIO_ONLY.value == "audio_only"
    import movix.program as program

    for name in (
        "ProgramAudioKind",
        "ProgramSilenceReason",
        "ProgramAudioSilence",
        "ProgramInstantSilence",
        "ProgramSegmentAudio",
    ):
        assert name not in program.__all__
        assert not hasattr(program, name)
