from __future__ import annotations

import pytest

from movix.core import StreamKind
from movix.program import (
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramContentKind,
    ProgramSourceKey,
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


def test_unsupported_evaluation_route_is_fully_retired() -> None:
    import movix.program as program

    for name in ("ProgramUnsupportedCode", "ProgramEvaluationUnsupported"):
        assert name not in program.__all__
        assert not hasattr(program, name)
    with pytest.raises(ValueError):
        ProgramContentKind("unsupported")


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
