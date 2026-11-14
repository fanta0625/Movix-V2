"""The ordered-layer identity rules of one Program Preview demand.

Three different questions are asked about two ``PreviewRequest`` values in the
Preview path, and they are *not* the same question:

* **same compositing inputs** (:func:`same_preview_compositing_inputs`) —
  every value that decides the composited pixels of the ordered stack is
  equal, so two demands would compose the same picture.  Only the exact source
  samples may differ.  This is the identity a consumer needs before it may
  keep pixels on screen for another demand, or before it may claim that a
  re-resolved demand is the picture already accepted.
* **same decode continuation** (:func:`same_preview_decode_continuation`) —
  the two demands decode the same ordered physical sources with the same static
  compositing inputs, so one decode run may continue into the other.  The exact
  sample *and* the per-frame transition weight may differ: a Cross Dissolve or
  a Fade changes ``mix_weight`` on every Program frame of the same unchanged
  contribution pair, and treating that per-frame weight as a different stack
  would break continuous playback, lookahead prefetch and the bounded
  in-flight merge exactly during transitions.
* **same exact sample** — which source sample each layer selects.  It is
  owned by the consumers that must be exact (a frame may only be claimed as
  the target's own picture when it shows that target's sample), not here.

The generation, Timeline, Canvas, main Caption cue, Title/Graphics objects and
the preview raster tier are separate facts of a demand, and stay at the call
sites that need them; this module never re-plans or re-orders layers and never
touches decoding, admission or compositing.
"""

from __future__ import annotations

from movix.ui import PreviewLayerRequest, PreviewRequest


def same_preview_compositing_inputs(
    left: PreviewRequest,
    right: PreviewRequest,
) -> bool:
    """True when two demands compose the same ordered picture.

    Every Program contribution identity, physical source identity, binding,
    observation revision, Core display transform, admitted source pixel aspect
    and every Clip-owned compositing input (Transform, Opacity, blend, effect
    stack, colour grade, creative LUT, transition group/weight/fade colour)
    must match exactly, layer by layer, in the same bottom-to-top order.  Only
    the
    exact source samples and the Program sample objects may differ.
    """

    _require_requests(left, right)
    if len(left.layers) != len(right.layers):
        return False
    return all(
        _same_composited_layer(first, second, per_frame_weight=True)
        for first, second in zip(left.layers, right.layers)
    )


def same_preview_decode_continuation(
    left: PreviewRequest,
    right: PreviewRequest,
) -> bool:
    """True when one decode run may continue from one demand into the other.

    This is the rule of the lookahead window, the in-flight playback merge and
    the cut prewarm: the ordered physical sources and their static compositing
    inputs must be the same, so the same decoders answer the next Program
    frame.  The exact samples and the transition weight may differ: the next
    edit frame of the same unchanged contribution legitimately selects another
    sample and another transition weight.
    """

    _require_requests(left, right)
    if len(left.layers) != len(right.layers):
        return False
    return all(
        _same_composited_layer(first, second, per_frame_weight=False)
        for first, second in zip(left.layers, right.layers)
    )


def _same_composited_layer(
    left: PreviewLayerRequest,
    right: PreviewLayerRequest,
    *,
    per_frame_weight: bool,
) -> bool:
    """Compare one layer's physical source and static compositing inputs."""

    if (
        left.track_id != right.track_id
        or left.clip_id != right.clip_id
        or left.element_id != right.element_id
        or left.asset_id != right.asset_id
        or left.stream_id != right.stream_id
        or left.media_target != right.media_target
        or left.binding != right.binding
        or left.source_revision != right.source_revision
        or left.display_transform != right.display_transform
        or left.transform != right.transform
        or left.opacity != right.opacity
        or left.blend_mode != right.blend_mode
        or left.source_pixel_aspect_ratio != right.source_pixel_aspect_ratio
        or left.transition_group != right.transition_group
        or left.fade_color != right.fade_color
        or left.effects != right.effects
        or left.color != right.color
        or left.lut != right.lut
    ):
        return False
    if not per_frame_weight:
        return True
    return left.mix_weight == right.mix_weight


def _require_requests(left: object, right: object) -> None:
    if not isinstance(left, PreviewRequest):
        raise TypeError("left must be a PreviewRequest")
    if not isinstance(right, PreviewRequest):
        raise TypeError("right must be a PreviewRequest")


__all__ = [
    "same_preview_compositing_inputs",
    "same_preview_decode_continuation",
]
