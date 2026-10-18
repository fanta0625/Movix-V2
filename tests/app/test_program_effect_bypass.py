"""Preview demand filtering for the session-only monitor effect bypass."""

from __future__ import annotations

from fractions import Fraction

from movix.app._program_preview import _ProgramPreviewProjection
from movix.core import BlurEffectParams, ClipEffect, ClipEffectKind, Time
from movix.program.execution_window import compile_program_execution_window
from tests.program.test_program_effects import _evaluate, _project


def test_monitor_bypass_filters_only_the_explicit_effect_identity() -> None:
    blur = ClipEffect("blur", ClipEffectKind.BLUR, BlurEffectParams(Fraction(4)))
    crop = ClipEffect("crop", ClipEffectKind.CROP)
    project = _project((blur, crop))
    program = _evaluate(project)
    window = compile_program_execution_window(
        program, source_revisions={"asset-v": 1}
    )
    projection = _ProgramPreviewProjection(
        program,
        window,
        monitor_bypass=frozenset({("clip-v", "blur")}),
    )
    request = projection.resolve_video_request(Time.zero(), generation=0)
    assert request is not None
    assert request.layers[0].effects == (crop,)
    # The window and the Program semantics still carry the complete stack.
    assert window.video_samples_at(Time.zero())[0].video.effects == (blur, crop)
    assert program.semantics.segments[0].video_layers[0].effects == (blur, crop)
