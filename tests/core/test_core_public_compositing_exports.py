"""Public import surface for the Clip compositing value objects."""

from __future__ import annotations

from fractions import Fraction

import movix.core as core
from movix.core._clip import (
    CLIP_TRANSFORM_POSITION_LIMIT as CLIP_TRANSFORM_POSITION_LIMIT_INTERNAL,
)
from movix.core._clip import (
    CLIP_TRANSFORM_SCALE_MAX as CLIP_TRANSFORM_SCALE_MAX_INTERNAL,
)
from movix.core._clip import (
    CLIP_TRANSFORM_SCALE_MIN as CLIP_TRANSFORM_SCALE_MIN_INTERNAL,
)
from movix.core._clip import (
    ClipCompositing as ClipCompositingInternal,
)
from movix.core._clip import (
    ClipTransform as ClipTransformInternal,
)


def test_compositing_names_are_unique_public_names() -> None:
    assert len(set(core.__all__)) == len(core.__all__)
    for name in (
        "ClipTransform",
        "ClipCompositing",
        "ClipBlendMode",
        "CLIP_TRANSFORM_POSITION_LIMIT",
        "CLIP_TRANSFORM_SCALE_MIN",
        "CLIP_TRANSFORM_SCALE_MAX",
    ):
        assert name in core.__all__
        assert hasattr(core, name)


def test_compositing_public_objects_are_the_owner_objects() -> None:
    assert core.ClipTransform is ClipTransformInternal
    assert core.ClipCompositing is ClipCompositingInternal
    assert core.CLIP_TRANSFORM_POSITION_LIMIT is (
        CLIP_TRANSFORM_POSITION_LIMIT_INTERNAL
    )
    assert core.CLIP_TRANSFORM_SCALE_MIN is CLIP_TRANSFORM_SCALE_MIN_INTERNAL
    assert core.CLIP_TRANSFORM_SCALE_MAX is CLIP_TRANSFORM_SCALE_MAX_INTERNAL


def test_exported_range_constants_are_exact() -> None:
    assert core.CLIP_TRANSFORM_POSITION_LIMIT == Fraction(100_000)
    assert core.CLIP_TRANSFORM_SCALE_MIN == Fraction(1, 100)
    assert core.CLIP_TRANSFORM_SCALE_MAX == Fraction(100)
