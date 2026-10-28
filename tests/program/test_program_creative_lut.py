"""Program semantics carry the Clip creative LUT reference.

Owner: ``movix.program``. Program never resolves LUT content; it only carries the
exact persistent reference on the video layer and declares the capability the
consumer must support when a creative LUT is present (Color Contract §12).
"""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256

from movix.core import Clip, ClipCreativeLut, Time, TrackKind
from movix.program import (
    ProgramCapabilityKind,
    ProgramEvaluationSuccess,
    ProgramInstantSemantics,
    evaluate_program_at,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_video,
    make_correlation,
    make_project,
)


def _reference(intensity: Fraction = Fraction(1)) -> ClipCreativeLut:
    return ClipCreativeLut(
        lut_id="sha256:" + sha256(b"warm").hexdigest(),
        name="Warm Film",
        size=17,
        intensity=intensity,
    )


def _program_with_lut(
    reference: ClipCreativeLut | None,
) -> ProgramEvaluationSuccess:
    project = make_project()
    add_asset(project, asset_id="video", video_id="video-stream")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="video",
        stream_id="video-stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    editor = project.edit_timeline(project.timeline.id)
    clip = project.timeline.get_clip("clip")
    track = project.timeline.find_track_for_clip(clip.id)
    editor.remove_clip(clip.id)
    editor.insert_clip(
        track.id,
        Clip(
            clip.id,
            clip.name,
            clip.timeline_range,
            clip.elements,
            primary_element_id=clip.primary_element_id,
            metadata=clip.metadata,
            compositing=clip.compositing,
            effects=clip.effects,
            color=clip.color,
            lut=reference,
            audio_fade=clip.audio_fade,
            time_map=clip.time_map,
        ),
    )
    result = evaluate_program_at(
        project,
        at=Time.zero(),
        correlation=make_correlation(project),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    assert isinstance(result.semantics, ProgramInstantSemantics)
    return result


def _kinds(program: ProgramEvaluationSuccess) -> set[ProgramCapabilityKind]:
    return {
        requirement.kind for requirement in program.capability_requirements
    }


def test_video_layer_carries_the_reference_and_declares_the_capability() -> None:
    program = _program_with_lut(_reference(Fraction(3, 5)))

    layer = program.semantics.video_layers[0]

    assert layer.lut == _reference(Fraction(3, 5))
    assert ProgramCapabilityKind.VIDEO_CLIP_CREATIVE_LUT in _kinds(program)


def test_no_lut_declares_no_capability() -> None:
    program = _program_with_lut(None)

    layer = program.semantics.video_layers[0]

    assert layer.lut is None
    assert ProgramCapabilityKind.VIDEO_CLIP_CREATIVE_LUT not in _kinds(program)
