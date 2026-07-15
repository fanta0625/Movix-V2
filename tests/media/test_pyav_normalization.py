from __future__ import annotations

from fractions import Fraction
from struct import pack, pack_into

import pytest

from movix.core import FrameRate, VideoDisplayTransform, VideoFrameRateMode
from movix.media import MediaError
from movix.media._pyav import (
    _classify_cadence,
    _display_transform,
    _normalize_display_matrix,
)


def display_matrix(
    a: int,
    b: int,
    c: int,
    d: int,
    *,
    u: int = 0,
    v: int = 0,
    x: int = 0,
    y: int = 0,
    w: int = 1 << 30,
) -> bytes:
    scale = 1 << 16
    return pack(
        "=9i",
        a * scale,
        b * scale,
        u,
        c * scale,
        d * scale,
        v,
        x,
        y,
        w,
    )


@pytest.mark.parametrize(
    ("coefficients", "expected"),
    [
        ((1, 0, 0, 1), VideoDisplayTransform(0, False)),
        ((0, 1, -1, 0), VideoDisplayTransform(90, False)),
        ((-1, 0, 0, -1), VideoDisplayTransform(180, False)),
        ((0, -1, 1, 0), VideoDisplayTransform(270, False)),
        ((-1, 0, 0, 1), VideoDisplayTransform(0, True)),
        ((0, 1, 1, 0), VideoDisplayTransform(90, True)),
        ((1, 0, 0, -1), VideoDisplayTransform(180, True)),
        ((0, -1, -1, 0), VideoDisplayTransform(270, True)),
    ],
)
def test_all_eight_orthogonal_display_matrices_are_normalized(
    coefficients: tuple[int, int, int, int],
    expected: VideoDisplayTransform,
) -> None:
    assert _normalize_display_matrix(display_matrix(*coefficients), 4) == expected


def test_non_orthogonal_display_matrix_fails_instead_of_becoming_identity() -> None:
    values = bytearray(display_matrix(1, 0, 0, 1))
    pack_into("=i", values, 4, 1)

    with pytest.raises(MediaError) as raised:
        _normalize_display_matrix(bytes(values), 4)

    assert raised.value.code == "unsupported_display_transform"


@pytest.mark.parametrize(
    ("component", "matrix_values", "expected_message"),
    [
        ("u", {"u": 1}, "Perspective"),
        ("v", {"v": 1}, "Perspective"),
        ("w", {"w": (1 << 30) - 1}, "Perspective"),
        ("x", {"x": 1}, "translation"),
        ("y", {"y": 1}, "translation"),
    ],
)
def test_perspective_and_translation_are_never_downgraded_to_identity(
    component: str,
    matrix_values: dict[str, int],
    expected_message: str,
) -> None:
    with pytest.raises(MediaError) as raised:
        _normalize_display_matrix(
            display_matrix(1, 0, 0, 1, **matrix_values),
            4,
        )

    assert raised.value.code == "unsupported_display_transform"
    assert expected_message in raised.value.message
    assert dict(raised.value.details)[component] != "0"


def test_display_matrix_wins_over_conflicting_rotate_tag_with_diagnostic() -> None:
    transform, diagnostics = _display_transform(
        display_matrix(0, 1, -1, 0),
        (("rotate", "180"),),
        2,
    )

    assert transform == VideoDisplayTransform(90, False)
    assert [diagnostic.code for diagnostic in diagnostics] == [
        "display_transform_conflict"
    ]


def test_rotate_tag_is_fallback_only_and_must_be_orthogonal() -> None:
    transform, diagnostics = _display_transform(None, (("rotate", "270"),), 0)

    assert transform == VideoDisplayTransform(270, False)
    assert diagnostics == ()
    with pytest.raises(MediaError) as raised:
        _display_transform(None, (("rotate", "45"),), 0)
    assert raised.value.code == "unsupported_display_transform"


@pytest.mark.parametrize(
    ("pts", "complete", "expected_mode", "expected_rate"),
    [
        (
            [Fraction(0), Fraction(1_001, 30_000), Fraction(2_002, 30_000)],
            True,
            VideoFrameRateMode.CONSTANT,
            FrameRate(30_000, 1_001),
        ),
        (
            [Fraction(0), Fraction(1, 30), Fraction(3, 30)],
            True,
            VideoFrameRateMode.VARIABLE,
            None,
        ),
        (
            [Fraction(0), Fraction(1, 30), Fraction(2, 30)],
            False,
            VideoFrameRateMode.UNKNOWN,
            None,
        ),
        (
            [Fraction(0), Fraction(1, 30), Fraction(1, 30)],
            True,
            VideoFrameRateMode.UNKNOWN,
            None,
        ),
        (
            [Fraction(0), Fraction(1, 30)],
            True,
            VideoFrameRateMode.UNKNOWN,
            None,
        ),
    ],
)
def test_cadence_classifier_requires_complete_sufficient_positive_pts_evidence(
    pts: list[Fraction],
    complete: bool,
    expected_mode: VideoFrameRateMode,
    expected_rate: FrameRate | None,
) -> None:
    assert _classify_cadence(pts, complete=complete) == (
        expected_mode,
        expected_rate,
    )
