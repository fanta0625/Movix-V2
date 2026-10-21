"""Project fixtures for the Program Preview caption burn-in tests.

Owner: tests/ui. The helper derives two real Project JSON v0.11 documents from
the existing ``preview_project.movix.json`` media fixture: an unmodified control
and the same project plus one Caption Track that is the main caption track.
Both address the same physical source file, so the only difference between the
two decodes is the caption burn-in itself.

The cue ranges deliberately leave a video-visible frame before the first cue,
between the cues and after the last cue, so the tests can prove the shared
caption stage never paints outside a visible cue.
"""

from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
import shutil

_FIXTURES = Path(__file__).parents[2] / "fixtures" / "media"

PREVIEW_MEDIA_NAME = "preview_25fps.mp4"
PREVIEW_PROJECT_NAME = "preview_project.movix.json"

CAPTION_TRACK_ID = "track-caption"
CAPTION_TRACK_NAME = "C1"
MISSING_FONT_FAMILY = "Movix Missing Caption Face"

CAPTION_FONT_SIZE_FRACTION = Fraction(6, 100)
CAPTION_POSITION = (Fraction(1, 2), Fraction(9, 10))

CUE_FIRST = ("cue-first", "FIRST CAPTION", Fraction(1, 5), Fraction(1, 5))
CUE_SECOND = ("cue-second", "SECOND CAPTION", Fraction(28, 25), Fraction(6, 25))

# Frames inside the fixture Program: clip A covers [0, 3/5) and clip B covers
# [1, 7/5), so every sample time below has real video at the playhead.
BEFORE_FIRST_CUE = Fraction(0)
INSIDE_FIRST_CUE = Fraction(7, 25)
GAP_BETWEEN_CUES = Fraction(12, 25)
INSIDE_SECOND_CUE = Fraction(6, 5)
AFTER_LAST_CUE = Fraction(34, 25)

# The caption block sits at 9/10 of the canvas height with a 6/100 font size, so
# every painted glyph row stays inside this vertical band.
CAPTION_BAND_TOP = 880
CAPTION_BAND_BOTTOM = 1_060


def _rational(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _time_document(value: Fraction) -> dict[str, int]:
    return {"value": value.numerator, "timescale": value.denominator}


def _range_document(start: Fraction, duration: Fraction) -> dict[str, object]:
    return {
        "start": _time_document(start),
        "duration": _time_document(duration),
    }


def _color_document(
    red: int,
    green: int,
    blue: int,
    alpha: int,
) -> dict[str, int]:
    return {"red": red, "green": green, "blue": blue, "alpha": alpha}


def caption_style_document(family: str) -> dict[str, object]:
    """One valid closed CaptionStyle document for the shared style fields."""

    return {
        "font": {"family": family, "weight": 400, "italic": False},
        "size_fraction": _rational(CAPTION_FONT_SIZE_FRACTION),
        "color": _color_document(255, 255, 255, 255),
        "alignment": "center",
        "outline": {
            "enabled": True,
            "width_fraction": _rational(Fraction(1, 500)),
            "color": _color_document(0, 0, 0, 255),
        },
        "shadow": {
            "enabled": False,
            "offset_x_fraction": _rational(Fraction(3, 1000)),
            "offset_y_fraction": _rational(Fraction(3, 1000)),
            "color": _color_document(0, 0, 0, 160),
        },
        "background": {
            "enabled": False,
            "color": _color_document(0, 0, 0, 160),
            "padding_fraction": _rational(Fraction(1, 125)),
        },
        "position": {
            "x_fraction": _rational(CAPTION_POSITION[0]),
            "y_fraction": _rational(CAPTION_POSITION[1]),
        },
        "max_width_fraction": _rational(Fraction(4, 5)),
    }


def caption_track_document(
    family: str,
    cues: tuple[tuple[str, str, Fraction, Fraction], ...],
) -> dict[str, object]:
    """One closed Caption Track document with the given cues."""

    return {
        "id": CAPTION_TRACK_ID,
        "name": CAPTION_TRACK_NAME,
        "kind": "caption",
        "locked": False,
        "sync_locked": True,
        "muted": False,
        "soloed": False,
        "audio_level_db": _rational(Fraction(0)),
        "metadata": {},
        "graphics": None,
        "caption": {
            "language": "en-US",
            "style": caption_style_document(family),
            "cues": [
                {
                    "id": cue_id,
                    "text": text,
                    "timeline_range": _range_document(start, duration),
                }
                for cue_id, text, start, duration in cues
            ],
        },
        "items": [],
    }


def preview_caption_projects(
    directory: Path,
    *,
    family: str,
    cues: tuple[tuple[str, str, Fraction, Fraction], ...] = (
        CUE_FIRST,
        CUE_SECOND,
    ),
) -> tuple[Path, Path]:
    """Write the control and caption Projects into ``directory``.

    Returns ``(control_project, caption_project)``.  The control document is the
    unmodified fixture; the caption document is the same document plus the main
    Caption Track.  Both reference the same copied physical media file.
    """

    source_media = (_FIXTURES / PREVIEW_MEDIA_NAME).resolve()
    source_project = (_FIXTURES / PREVIEW_PROJECT_NAME).resolve()
    assert source_media.is_file() and source_project.is_file()
    directory.mkdir(parents=True, exist_ok=True)
    for name in (PREVIEW_MEDIA_NAME, PREVIEW_PROJECT_NAME):
        shutil.copy2((_FIXTURES / name).resolve(), directory / name)

    document = json.loads(source_project.read_text(encoding="utf-8"))
    control = directory / "preview_caption_control.movix.json"
    control.write_text(
        json.dumps(document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    caption_document = json.loads(source_project.read_text(encoding="utf-8"))
    caption_document["id"] = "project-preview-caption"
    caption_document["name"] = "Movix Preview Caption Fixture"
    caption_document["sequence"]["main_caption_track_id"] = CAPTION_TRACK_ID
    caption_document["timeline"]["tracks"].append(
        caption_track_document(family, cues)
    )
    caption = directory / "preview_caption_burnin.movix.json"
    caption.write_text(
        json.dumps(caption_document, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return control, caption
