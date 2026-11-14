"""The two ordered Preview layer identity rules and the scenarios they serve.

One rule asks "would these two demands compose the same picture" and the other
"may one decode run continue into the other".  They differ exactly in the
per-frame transition weight, so these tests pin the scenarios that must not be
confused: a compositing edit never matches, while a Cross Dissolve keeps
lookahead prefetch and the bounded in-flight merge alive.
"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

from movix.app import (
    same_preview_compositing_inputs,
    same_preview_decode_continuation,
)
from movix.core import (
    ClipBlendMode,
    ClipColorAdjustments,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    ContainerStreamBinding,
    CropEffectParams,
    FrameRate,
    ProgramCanvas,
    StreamKind,
    Time,
    Timeline,
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
    VideoDisplayTransform,
)
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.program import (
    ProgramExecutionWindowVideo,
    ProgramExecutionWindowVideoSample,
    ProgramInputCorrelation,
    ProgramSourceKey,
    compile_program_execution_window,
    evaluate_full_program,
)
from movix.ui import PreviewCreativeLut, PreviewLayerRequest, PreviewRequest

from tests.app.test_av_preview_coordinator import _harness
from tests.app.test_transition_inspection import _cut_project
from tests.core.support import local_media_target


def _layer_request(**overrides: object) -> PreviewLayerRequest:
    target = local_media_target("media/camera.mp4")
    binding = ContainerStreamBinding(0, StreamKind.VIDEO, 10)
    values: dict[str, object] = {
        "track_id": "track-v1",
        "clip_id": "clip-video",
        "element_id": "element-v1",
        "asset_id": "asset-1",
        "stream_id": "video-0",
        "media_target": target,
        "binding": binding,
        "source_revision": 3,
        "source_time": Time(1, 25),
        "sample_time": Time(1, 25),
        "source_frame": 1,
        "display_transform": VideoDisplayTransform(),
        "transform": ClipTransform(),
        "opacity": Fraction(1),
        "blend_mode": ClipBlendMode.NORMAL,
        "window_sample": None,
        "source_pixel_aspect_ratio": Fraction(1),
    }
    values.update(overrides)
    return PreviewLayerRequest(**values)


def _request(
    layer: PreviewLayerRequest | None = None,
    **request_overrides: object,
) -> PreviewRequest:
    values: dict[str, object] = {
        "generation": 1,
        "timeline_id": "timeline-1",
        "timeline_time": Time(1, 25),
        "canvas": ProgramCanvas(1_920, 1_080, Fraction(1)),
        "layers": (_layer_request() if layer is None else layer,),
    }
    values.update(request_overrides)
    return PreviewRequest(**values)


def _base() -> PreviewRequest:
    return _request()


def _with_layer(**overrides: object) -> PreviewRequest:
    base = _base()
    return replace(base, layers=(replace(base.layers[0], **overrides),))


_TRANSITION_GROUP = 7
_LUT = PreviewCreativeLut(
    lut_id="a" * 64,
    size=2,
    intensity=Fraction(1),
    data=bytes(2**3 * 3 * 4),
)


# --------------------------------------------------------------- same picture
_COMPOSITING_INPUT_CHANGES: dict[str, dict[str, object]] = {
    "track": {"track_id": "track-v2"},
    "clip": {"clip_id": "clip-other"},
    "element": {"element_id": "element-other"},
    "asset": {"asset_id": "asset-2"},
    "stream": {"stream_id": "video-1"},
    "media_target": {"media_target": local_media_target("media/other.mp4")},
    "binding": {"binding": ContainerStreamBinding(1, StreamKind.VIDEO, 11)},
    "source_revision": {"source_revision": 4},
    "display_transform": {
        "display_transform": VideoDisplayTransform(rotation_degrees_cw=90)
    },
    "transform": {"transform": ClipTransform(scale=Fraction(3, 2))},
    "opacity": {"opacity": Fraction(1, 2)},
    "blend": {"blend_mode": ClipBlendMode.SCREEN},
    "pixel_aspect": {"source_pixel_aspect_ratio": Fraction(4, 3)},
    "transition_group": {
        "transition_group": _TRANSITION_GROUP,
        "fade_color": TransitionColor(1, 2, 3),
    },
    "mix_weight": {
        "transition_group": _TRANSITION_GROUP,
        "mix_weight": Fraction(2, 5),
    },
    "fade_color": {
        "transition_group": _TRANSITION_GROUP,
        "fade_color": TransitionColor(9, 8, 7),
    },
    "effects": {
        "effects": (
            ClipEffect(
                "effect-1",
                ClipEffectKind.CROP,
                CropEffectParams(
                    left=Fraction(0),
                    top=Fraction(0),
                    right=Fraction(1, 2),
                    bottom=Fraction(0),
                ),
                True,
            ),
        )
    },
    "color": {
        "color": ClipColorAdjustments(exposure_stops=Fraction(1, 10)),
    },
    "lut": {"lut": _LUT},
}


@pytest.mark.parametrize(
    ("name", "overrides"),
    sorted(_COMPOSITING_INPUT_CHANGES.items()),
)
def test_every_compositing_input_change_is_a_different_picture(
    name: str,
    overrides: dict[str, object],
) -> None:
    base = _base()
    changed = _with_layer(**overrides)

    assert not same_preview_compositing_inputs(base, changed), name


def test_sample_only_change_composes_the_same_picture_and_continues() -> None:
    base = _base()
    changed = _with_layer(
        source_time=Time(2, 25),
        sample_time=Time(2, 25),
        source_frame=2,
    )

    assert same_preview_compositing_inputs(base, changed)
    assert same_preview_decode_continuation(base, changed)


def test_layer_order_and_count_are_part_of_both_rules() -> None:
    first = _layer_request()
    second = _layer_request(clip_id="clip-overlay", element_id="element-over")
    two_layers = _request(
        layers=(first, second),
    )
    reversed_layers = _request(layers=(second, first))

    assert not same_preview_compositing_inputs(two_layers, reversed_layers)
    assert not same_preview_decode_continuation(two_layers, reversed_layers)
    assert not same_preview_compositing_inputs(
        two_layers, _request(layers=(first,))
    )
    assert not same_preview_decode_continuation(
        two_layers, _request(layers=(first,))
    )


def test_transition_weight_is_a_picture_input_but_not_a_decode_break() -> None:
    base = _with_layer(
        transition_group=_TRANSITION_GROUP,
        mix_weight=Fraction(4, 5),
    )
    next_frame = replace(
        base,
        timeline_time=Time(2, 25),
        layers=(replace(base.layers[0], mix_weight=Fraction(3, 5)),),
    )

    # The next frame of the same transition composes another picture...
    assert not same_preview_compositing_inputs(base, next_frame)
    # ...but the same decoders still answer it.
    assert same_preview_decode_continuation(base, next_frame)


def test_identity_rules_reject_non_requests() -> None:
    with pytest.raises(TypeError):
        same_preview_compositing_inputs(  # type: ignore[arg-type]
            _base(), object()
        )
    with pytest.raises(TypeError):
        same_preview_decode_continuation(  # type: ignore[arg-type]
            object(), _base()
        )


# ------------------------------------- lookahead and in-flight merge
def _transition_project(*, duration: int = 5):
    project = _cut_project()
    project._replace_timeline(
        Timeline(
            project.timeline.id,
            project.timeline.name,
            project.timeline.tracks,
            project.timeline.metadata,
            transitions=(
                Transition(
                    "transition-cross",
                    TransitionKind.CROSS_DISSOLVE,
                    "track",
                    "clip-0",
                    duration,
                    TransitionAlignment.CENTER,
                    right_clip_id="clip-1",
                ),
            ),
        )
    )
    return project


def test_cross_dissolve_lookahead_still_prefetches_the_next_weight() -> None:
    project = _transition_project()
    edit_rate = FrameRate(25)
    # Frame 48 is the first frame that carries the transition pair.
    harness = _harness(
        project,
        project.timeline.id,
        initial_position=Time.frames(48, edit_rate),
    )
    coordinator = harness.coordinator
    current = coordinator.state.video_request
    assert current is not None
    assert len(current.layers) == 2
    assert current.layers[0].transition_group is not None

    coordinator.play()

    window = harness.video_decoder.pending_prefetch
    # The per-frame transition weight must not end the same-source window: the
    # next edit frames of one unchanged pair are exactly what prefetch is for.
    assert window
    for lookahead in window:
        assert len(lookahead.layers) == 2
        assert (
            lookahead.layers[0].transition_group
            == current.layers[0].transition_group
        )
        assert lookahead.layers[0].mix_weight != current.layers[0].mix_weight


def test_cross_dissolve_playback_still_merges_the_in_flight_tick() -> None:
    project = _transition_project()
    edit_rate = FrameRate(25)
    harness = _harness(
        project,
        project.timeline.id,
        initial_position=Time.frames(48, edit_rate),
    )
    coordinator = harness.coordinator
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    coordinator.play()
    harness.clock.advance(edit_rate.frame_duration)
    coordinator.pump()
    pending = harness.video_decoder.pending_request
    assert pending is not None
    assert pending.timeline_time == Time.frames(49, edit_rate)
    issued = len(harness.video_decoder.requests)

    harness.clock.advance(edit_rate.frame_duration)
    advanced = coordinator.pump()

    # The next transition frame is a new picture but the same decode run, so it
    # is merged into the in-flight demand instead of being issued and dropped.
    assert advanced.video_request is not None
    assert advanced.video_request.timeline_time == Time.frames(50, edit_rate)
    assert (
        advanced.video_request.layers[0].mix_weight
        != pending.layers[0].mix_weight
    )
    assert harness.video_decoder.pending_request == pending
    assert len(harness.video_decoder.requests) == issued
