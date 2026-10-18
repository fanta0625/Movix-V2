"""Explicit channel intent is validated against fresh physical counts."""

from fractions import Fraction

import pytest

from movix.core import PhysicalStreamSignature, StreamKind, Time
from movix.preflight import ProgramPreflightBlockedCode
from movix.preflight._evaluation import _validate_audio_layout
from tests.editing.test_clip_compositing_edit import _audio_only_project
from tests.program.test_program_execution_window import _program


@pytest.mark.parametrize("count, selections, blocked", [
    (None, ((0, 0),), True),
    (1, ((0, 0),), False),
    (1, ((1, 0),), True),
    (2, (None, (1, 0)), False),
    (4, (None,), True),
    (4, ((3, 2), (0, 0)), False),
    (4, ((3, 2), None), True),
    (4, ((4, 2),), True),
])
def test_fresh_channel_layout_checks_every_contribution(
    count: int | None,
    selections: tuple[tuple[int, int] | None, ...],
    blocked: bool,
) -> None:
    dependency = _program(_audio_only_project()).source_dependencies[0]
    actual = PhysicalStreamSignature(
        container_stream_index=0, format_stream_id=None,
        kind=StreamKind.AUDIO, time_base=Fraction(1, 48_000),
        first_presentation_time=Time.zero(), presentation_offset=Time.zero(),
        duration=Time.seconds(10), frame_rate_mode=None, frame_rate=None,
        display_transform=None, coded_width_pixels=None,
        coded_height_pixels=None, pixel_aspect_ratio=None,
        sample_rate=48_000, channel_count=count,
    )
    issues = []
    _validate_audio_layout(dependency, actual, issues, selections)
    assert bool(issues) is blocked
    if issues:
        assert issues[0].code in {
            ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNKNOWN,
            ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNSUPPORTED,
        }
