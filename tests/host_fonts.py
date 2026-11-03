"""Host system-font selection for tests that must rasterize real text.

Caption and graphics burn-in resolve font families from the host's installed
system fonts, so a test that hardcodes a Windows family name (``Segoe UI``,
``Microsoft YaHei``, ``Consolas``) cannot run on another host even though the
behavior under test is platform independent.  These helpers pick a family that
is actually installed instead of asserting one platform's font set, and they
skip only when the host has no font for the required coverage - a genuine
environment gap rather than a product failure.
"""

from __future__ import annotations

import pytest

from movix.core import CaptionFont
from movix.media import caption_font_families, caption_missing_glyphs

# Families a normal desktop install of each supported host provides, in the
# order a test should prefer them.
PREFERRED_FAMILIES = (
    "Segoe UI",
    "Arial",
    "Calibri",
    "DejaVu Sans",
    "Liberation Sans",
    "Noto Sans",
    "Cantarell",
)

__all__ = (
    "PREFERRED_FAMILIES",
    "family_covering",
    "family_missing",
    "first_installed",
    "installed_families",
    "latin_family",
)


def installed_families() -> dict[str, str]:
    """Return the installed caption families keyed by lower-case name."""

    return {family.lower(): family for family in caption_font_families()}


def first_installed(*candidates: str) -> str | None:
    """Return the canonical spelling of the first installed candidate."""

    families = installed_families()
    for candidate in candidates:
        canonical = families.get(candidate.lower())
        if canonical is not None:
            return canonical
    return None


def latin_family() -> str:
    """Return an installed family for Latin text, skipping when there is none."""

    family = first_installed(*PREFERRED_FAMILIES)
    if family is None:
        families = caption_font_families()
        if not families:  # pragma: no cover - defensive
            pytest.skip("the host exposes no system font family")
        family = families[0]
    return family


def family_covering(text: str) -> str:
    """Return an installed family covering every code point of ``text``."""

    for candidate in PREFERRED_FAMILIES:
        family = first_installed(candidate)
        if family is None:
            continue
        if not caption_missing_glyphs(CaptionFont(family), [text]):
            return family
    for family in caption_font_families():
        if not caption_missing_glyphs(CaptionFont(family), [text]):
            return family
    pytest.skip(f"no installed font covers the test text {text!r}")


def family_missing(text: str) -> str:
    """Return an installed family that lacks at least one code point of ``text``."""

    for candidate in PREFERRED_FAMILIES:
        family = first_installed(candidate)
        if family is None:
            continue
        if caption_missing_glyphs(CaptionFont(family), [text]):
            return family
    for family in caption_font_families():
        if caption_missing_glyphs(CaptionFont(family), [text]):
            return family
    pytest.skip(f"every installed font covers the test text {text!r}")
