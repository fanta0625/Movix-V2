"""Clip-owned creative LUT reference: Core value, codec and propagation.

Owner: ``movix.core``. The creative LUT is one optional Clip-owned reference to
an exact content identity, so the Core invariants under test are: the closed
value validation, the video-only existence rule, the v0.14 document round trip,
and the propagation of the reference through every structural rebuild
(Color Contract §12).
"""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256

import pytest

from movix.core import (
    CLIP_LUT_MAX_SIZE,
    Clip,
    CLIP_LUT_MIN_SIZE,
    CLIP_LUT_NAME_MAX_LENGTH,
    ClipCreativeLut,
    CoreError,
    ErrorCode,
    MediaPathFlavor,
    Project,
    ProjectDocumentContext,
    Time,
    copy_clip,
)
from movix.core._clip_edit import split_clip, trim_clip_end, trim_clip_start
from movix.core._project_codec import project_from_bytes, project_to_bytes
from tests.editing.test_clip_compositing_edit import (
    _audio_only_project,
    _project,
)


def lut_id(seed: str) -> str:
    """Return one valid content-identity token derived from ``seed``."""

    return "sha256:" + sha256(seed.encode("utf-8")).hexdigest()


def reference(intensity: Fraction = Fraction(1), seed: str = "warm") -> ClipCreativeLut:
    return ClipCreativeLut(
        lut_id=lut_id(seed),
        name="Warm Film",
        size=17,
        intensity=intensity,
    )


def _context(project: Project) -> ProjectDocumentContext:
    return ProjectDocumentContext(
        MediaPathFlavor.POSIX, f"/projects/{project.id}.movix.json"
    )


def _round_trip(project: Project) -> Project:
    document = project_to_bytes(project, target_context=_context(project))
    return project_from_bytes(document, source_context=_context(project))


def _with_lut(project: Project, value: ClipCreativeLut) -> Project:
    """Rebuild the fixture Clip with one creative LUT through public Core API."""

    editor = project.edit_timeline(project.timeline.id)
    clip = project.timeline.get_clip("clip-v1")
    track = project.timeline.find_track_for_clip(clip.id)
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=clip.effects,
        color=clip.color,
        lut=value,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )
    editor.remove_clip(clip.id)
    editor.insert_clip(track.id, updated)
    return project


# --- value validation ------------------------------------------------------


def test_reference_normalizes_name_and_keeps_exact_intensity() -> None:
    value = ClipCreativeLut(
        lut_id=lut_id("a"),
        name="  Warm Film  ",
        size=CLIP_LUT_MIN_SIZE,
        intensity=Fraction(1, 3),
    )

    assert value.name == "Warm Film"
    assert value.intensity == Fraction(1, 3)
    assert not value.is_identity
    assert value.with_intensity(Fraction(0)).is_identity


@pytest.mark.parametrize(
    "field_name, value",
    (
        ("lut_id", "warm"),
        ("lut_id", "sha256:abc"),
        ("lut_id", "sha256:" + "A" * 64),
        ("lut_id", "sha256:" + "g" * 64),
        ("name", ""),
        ("name", "   "),
        ("name", "x" * (CLIP_LUT_NAME_MAX_LENGTH + 1)),
        ("name", "bad\nname"),
        ("size", CLIP_LUT_MIN_SIZE - 1),
        ("size", CLIP_LUT_MAX_SIZE + 1),
        ("size", True),
        ("size", 17.0),
        ("intensity", Fraction(-1, 2)),
        ("intensity", Fraction(3, 2)),
        ("intensity", 0.5),
        ("intensity", True),
    ),
)
def test_reference_rejects_invalid_values(field_name: str, value: object) -> None:
    fields = {
        "lut_id": lut_id("a"),
        "name": "Warm Film",
        "size": 17,
        "intensity": Fraction(1),
    }
    fields[field_name] = value

    with pytest.raises(CoreError) as raised:
        ClipCreativeLut(**fields)  # type: ignore[arg-type]

    assert raised.value.code is ErrorCode.INVALID_CLIP
    assert raised.value.details["reason"].startswith("invalid_clip_lut")


def test_clip_accepts_one_lut_and_rejects_it_on_audio_only_clips() -> None:
    project = _project()
    clip = project.timeline.get_clip("clip-v1")
    assert clip.lut is None

    _with_lut(project, reference())
    assert project.timeline.get_clip("clip-v1").lut == reference()

    audio_only = _audio_only_project()
    audio_clip = audio_only.timeline.get_clip("clip-a1")
    with pytest.raises(CoreError) as raised:
        Clip(
            audio_clip.id,
            audio_clip.name,
            audio_clip.timeline_range,
            audio_clip.elements,
            primary_element_id=audio_clip.primary_element_id,
            metadata=audio_clip.metadata,
            compositing=audio_clip.compositing,
            effects=audio_clip.effects,
            color=audio_clip.color,
            lut=reference(),
            audio_fade=audio_clip.audio_fade,
            time_map=audio_clip.time_map,
        )
    assert raised.value.details["reason"] == "invalid_clip_lut"
    assert audio_only.timeline.get_clip("clip-a1").lut is None


# --- codec ----------------------------------------------------------------


def test_document_round_trip_preserves_the_reference() -> None:
    project = _with_lut(_project(), reference(Fraction(2, 5)))
    document = project_to_bytes(project, target_context=_context(project))

    assert b'"lut"' in document
    reopened = project_from_bytes(document, source_context=_context(project))

    assert reopened.timeline.get_clip("clip-v1").lut == reference(Fraction(2, 5))


def test_document_omits_the_field_without_a_lut() -> None:
    project = _project()
    document = project_to_bytes(project, target_context=_context(project))

    assert b'"lut"' not in document
    assert project_from_bytes(
        document, source_context=_context(project)
    ).timeline.get_clip("clip-v1").lut is None


@pytest.mark.parametrize(
    "lut_document",
    (
        {"lut_id": "warm", "name": "Warm", "size": 17, "intensity": {"numerator": 1, "denominator": 1}},
        {"lut_id": "sha256:" + "a" * 64, "name": "Warm", "size": 1, "intensity": {"numerator": 1, "denominator": 1}},
        {"lut_id": "sha256:" + "a" * 64, "name": "Warm", "size": 17, "intensity": {"numerator": 2, "denominator": 1}},
        {"lut_id": "sha256:" + "a" * 64, "name": "Warm", "size": 17},
        {
            "lut_id": "sha256:" + "a" * 64,
            "name": "Warm",
            "size": 17,
            "intensity": {"numerator": 1, "denominator": 1},
            "extra": 1,
        },
    ),
)
def test_document_rejects_invalid_lut_mappings(lut_document: dict) -> None:
    import json

    project = _project()
    document = json.loads(
        project_to_bytes(project, target_context=_context(project))
    )
    track = document["timeline"]["tracks"][0]
    track["items"][0]["lut"] = lut_document

    from movix.core import ProjectFormatError

    with pytest.raises(ProjectFormatError):
        project_from_bytes(
            json.dumps(document).encode("utf-8"),
            source_context=_context(project),
        )


def test_historical_schema_is_rejected() -> None:
    import json

    from movix.core import ProjectFormatError

    project = _project()
    document = json.loads(
        project_to_bytes(project, target_context=_context(project))
    )
    document["schema"] = "movix.project.v0.13"

    with pytest.raises(ProjectFormatError):
        project_from_bytes(
            json.dumps(document).encode("utf-8"),
            source_context=_context(project),
        )


# --- structural propagation ----------------------------------------------


def test_split_keeps_the_reference_on_both_sides() -> None:
    project = _with_lut(_project(), reference())
    editor = project.edit_timeline(project.timeline.id)
    editor.split_clip(
        "clip-v1",
        Time.seconds(3),
        new_clip_id="clip-v1-right",
        new_element_ids=("clip-v1-right-element",),
    )

    left = project.timeline.get_clip("clip-v1")
    right = project.timeline.get_clip("clip-v1-right")
    assert left.lut == reference()
    assert right.lut == reference()


def test_trim_and_copy_keep_the_reference() -> None:
    project = _with_lut(_project(), reference())
    clip = project.timeline.get_clip("clip-v1")

    trimmed = trim_clip_end(clip, Time.seconds(3))
    assert trimmed.lut == reference()
    assert trim_clip_start(clip, Time.seconds(3)).lut == reference()
    copied = copy_clip(
        clip,
        new_clip_id="clip-copy",
        new_element_ids=("copy-element",),
        start=Time.seconds(8),
    )
    assert copied.lut == reference()


def test_split_helper_drops_the_reference_when_no_video_remains() -> None:
    project = _audio_only_project()
    clip = project.timeline.get_clip("clip-a1")
    assert clip.lut is None
    first, _second = split_clip(
        clip,
        Time.seconds(3),
        new_clip_id="clip-a1-right",
        new_element_ids=("clip-a1-right-element",),
    )
    assert first.lut is None
