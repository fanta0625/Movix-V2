"""Public pure-value boundary for the three first-generation scopes.

Owner: movix.media. This module accepts the final Program Canvas RGB24 bytes
that the single shared compositor produced and returns measured scope grids.
It never selects a frame, never reads a Project, never adds a Qt/timer/cache
concept and never reports a measurement it did not just compute. The caller
owns request identity, freshness and lifetime.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ._native import load_native_module
from .errors import _media_error

__all__ = [
    "PROGRAM_SCOPE_GRID_SIZE",
    "PROGRAM_SCOPE_PARADE_WIDTH",
    "ProgramScopeKind",
    "ProgramScopeMeasurement",
    "measure_program_scopes",
]

PROGRAM_SCOPE_GRID_SIZE = 256
PROGRAM_SCOPE_PARADE_WIDTH = PROGRAM_SCOPE_GRID_SIZE * 3


class ProgramScopeKind(str, Enum):
    """The three delivered Program measurement kinds."""

    LUMA_WAVEFORM = "luma_waveform"
    RGB_PARADE = "rgb_parade"
    VECTORSCOPE = "vectorscope"


@dataclass(frozen=True, slots=True)
class ProgramScopeMeasurement:
    """One fresh native measurement of a Program Canvas frame.

    All grids are 8-bit coverage maps for painting; the luma histogram is the
    exact per-code-value count. The value is discardable runtime output and is
    never Project content.
    """

    width: int
    height: int
    luma_histogram: tuple[int, ...]
    waveform: bytes
    parade: bytes
    vectorscope: bytes

    def __post_init__(self) -> None:
        for field_name in ("width", "height"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(
                    f"ProgramScopeMeasurement {field_name} must be positive"
                )
        if len(self.luma_histogram) != PROGRAM_SCOPE_GRID_SIZE:
            raise ValueError("luma_histogram must contain 256 bins")
        expected = PROGRAM_SCOPE_GRID_SIZE * PROGRAM_SCOPE_GRID_SIZE
        if len(self.waveform) != expected or len(self.vectorscope) != expected:
            raise ValueError("scope grids must be 256x256")
        if len(self.parade) != PROGRAM_SCOPE_PARADE_WIDTH * PROGRAM_SCOPE_GRID_SIZE:
            raise ValueError("RGB parade must be 768x256")

    @property
    def pixel_count(self) -> int:
        return self.width * self.height

    def grid(self, kind: ProgramScopeKind) -> bytes:
        if not isinstance(kind, ProgramScopeKind):
            raise TypeError("kind must be a ProgramScopeKind")
        if kind is ProgramScopeKind.LUMA_WAVEFORM:
            return self.waveform
        if kind is ProgramScopeKind.RGB_PARADE:
            return self.parade
        return self.vectorscope


def measure_program_scopes(
    canvas_rgb24: bytes,
    width: int,
    height: int,
) -> ProgramScopeMeasurement:
    """Measure the three scopes from one tightly packed Program canvas.

    The caller must pass the exact bytes the shared compositor returned for the
    current Program frame. A mismatch between the declared dimensions and the
    buffer is a typed media failure, never a partial measurement.
    """

    if not isinstance(canvas_rgb24, bytes):
        raise TypeError("canvas_rgb24 must be bytes")
    for field_name, value in (("width", width), ("height", height)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise _media_error(
                "media_scope_failed",
                f"Scope {field_name} must be a positive integer",
            )
    if len(canvas_rgb24) != width * height * 3:
        raise _media_error(
            "media_scope_failed",
            "Scope input must be tightly packed RGB24 for the declared size",
        )
    module = load_native_module()
    try:
        measured = module.measure_program_scopes(canvas_rgb24, width, height)
    except module.NativeMediaError as error:
        args = getattr(error, "args", ())
        message = str(args[0]) if args else "scope measurement failed"
        raise _media_error("media_scope_failed", message) from None
    return ProgramScopeMeasurement(
        width=int(measured.width),
        height=int(measured.height),
        luma_histogram=tuple(int(value) for value in measured.luma_histogram),
        waveform=bytes(measured.waveform),
        parade=bytes(measured.parade),
        vectorscope=bytes(measured.vectorscope),
    )
