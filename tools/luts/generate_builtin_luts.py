"""Generate the shipped creative 3D LUT presets (``movix.media/luts``).

Owner: tools. The generated ``.cube`` files are the shipped library content;
this script only documents how they were produced so the exact same bytes can
be regenerated. It is not part of the runtime and is never imported by Movix.

Usage:
    python tools/luts/generate_builtin_luts.py

Every preset is a size-17 3D grid over the identity domain with values inside
``[0, 1]``, written with the red index changing fastest (the ``.cube`` order).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

GRID_SIZE = 17
OUTPUT_DIRECTORY = (
    Path(__file__).resolve().parents[2] / "src" / "movix" / "media" / "luts"
)

Triple = tuple[float, float, float]


def _clamp(value: float) -> float:
    return 0.0 if value < 0.0 else 1.0 if value > 1.0 else value


def _smooth(value: float) -> float:
    """One gentle S-curve around the midpoint, monotonic on ``[0, 1]``."""

    return value * value * (3.0 - 2.0 * value)


def _identity(red: float, green: float, blue: float) -> Triple:
    return red, green, blue


def _warm_film(red: float, green: float, blue: float) -> Triple:
    return (
        _clamp(_smooth(red) * 0.94 + red * 0.06 + 0.018),
        _clamp(_smooth(green) * 0.94 + green * 0.06 + 0.006),
        _clamp(_smooth(blue) * 0.94 + blue * 0.06 - 0.012),
    )


def _cool_teal(red: float, green: float, blue: float) -> Triple:
    luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    shadow = 1.0 - _smooth(luma)
    return (
        _clamp(red + 0.045 * (1.0 - shadow) - 0.02 * shadow),
        _clamp(green + 0.012 * (1.0 - shadow)),
        _clamp(blue + 0.055 * shadow),
    )


def _monochrome(red: float, green: float, blue: float) -> Triple:
    luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    curved = _smooth(luma) * 0.85 + luma * 0.15
    return curved, curved, curved


PRESETS: tuple[tuple[str, str, Callable[[float, float, float], Triple]], ...] = (
    ("identity.cube", "Identity (reference)", _identity),
    ("warm_film.cube", "Warm Film", _warm_film),
    ("cool_teal.cube", "Cool Teal", _cool_teal),
    ("monochrome.cube", "Monochrome", _monochrome),
)


def _render(title: str, mapping: Callable[[float, float, float], Triple]) -> str:
    lines = [
        f'TITLE "{title}"',
        f"LUT_3D_SIZE {GRID_SIZE}",
        "DOMAIN_MIN 0.0 0.0 0.0",
        "DOMAIN_MAX 1.0 1.0 1.0",
        "",
    ]
    step = 1.0 / (GRID_SIZE - 1)
    for blue_index in range(GRID_SIZE):
        for green_index in range(GRID_SIZE):
            for red_index in range(GRID_SIZE):
                red = red_index * step
                green = green_index * step
                blue = blue_index * step
                output = mapping(red, green, blue)
                lines.append(
                    " ".join(f"{_clamp(value):.6f}" for value in output)
                )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    OUTPUT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    for filename, title, mapping in PRESETS:
        target = OUTPUT_DIRECTORY / filename
        # Explicit LF: the LUT content is content-addressed (sha256), so the
        # committed bytes must not depend on the checkout line ending.
        target.write_text(
            _render(title, mapping),
            encoding="utf-8",
            newline="\n",
        )
        print(f"wrote {target}")


if __name__ == "__main__":
    main()
