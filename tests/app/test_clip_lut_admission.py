"""Creative LUT admission: Preview and Export block on unavailable content.

Owner: ``movix.app`` / ``movix.preflight``. A persistent LUT reference names
exact content, so both consumers must refuse to produce a Program frame or start
an Export job when that content is not in the library, instead of rendering the
Clip unfiltered (Color Contract §12).
"""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pytest

from movix.app import evaluate_preview_program_preflight
from movix.app.clip_lut import build_clip_lut_target, build_lut_library_items
from movix.core import Clip, ClipCreativeLut
from movix.export import evaluate_export_program_preflight
from movix.media import LutLibrary, parse_cube_lut
from movix.preflight import (
    ProgramPreflightBlocked,
    ProgramPreflightBlockedCode,
    ProgramPreflightLutIssue,
    ProgramPreflightReady,
)
from tests.media.test_independent_audio_product_fixtures import (
    FIXTURE_ROOT,
    _media_batch,
    _load,
)

_FIXTURE = "av_sync_preview_project.movix.json"
_CLIP_ID = "video-a"

IDENTITY_ROWS = (
    "0.0 0.0 0.0",
    "1.0 0.0 0.0",
    "0.0 1.0 0.0",
    "1.0 1.0 0.0",
    "0.0 0.0 1.0",
    "1.0 0.0 1.0",
    "0.0 1.0 1.0",
    "1.0 1.0 1.0",
)


def _cube() -> bytes:
    return (
        'TITLE "Admission"\n'
        "LUT_3D_SIZE 2\n" + "\n".join(IDENTITY_ROWS) + "\n"
    ).encode("utf-8")


def _library(tmp_path: Path) -> tuple[LutLibrary, ClipCreativeLut]:
    raw = _cube()
    root = tmp_path / "luts"
    root.mkdir(parents=True, exist_ok=True)
    (root / "admission.cube").write_bytes(raw)
    reference = ClipCreativeLut(
        lut_id="sha256:" + sha256(raw).hexdigest(),
        name="Admission",
        size=2,
        intensity=Fraction(1),
    )
    return LutLibrary([root]), reference


def _project_with_lut(reference: ClipCreativeLut):
    project = _load(_FIXTURE)
    editor = project.edit_timeline(project.timeline.id)
    clip = project.timeline.get_clip(_CLIP_ID)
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
    return project


def _preflight(project, *, consumer: str, library: LutLibrary):
    prefix = f"lut-{consumer}"
    batch = _media_batch(project, prefix=prefix)
    kwargs = dict(
        session_id=f"{prefix}-session",
        project_revision=0,
        tab_id=f"{prefix}-tab",
        runtime_id=f"{prefix}-runtime",
        runtime_generation=0,
        source_context_id=f"{prefix}-source",
        source_context_revision=0,
        request_id=f"{prefix}-request",
        batch=batch,
        lut_library=library,
    )
    return (
        evaluate_preview_program_preflight(project, **kwargs)
        if consumer == "preview"
        else evaluate_export_program_preflight(project, **kwargs)
    )


@pytest.mark.parametrize("consumer", ("preview", "export"))
def test_unavailable_lut_content_blocks_both_consumers(
    tmp_path: Path, consumer: str
) -> None:
    library, reference = _library(tmp_path)
    project = _project_with_lut(reference)
    empty = LutLibrary([tmp_path / "absent"])

    result = _preflight(project, consumer=consumer, library=empty)

    assert isinstance(result.result, ProgramPreflightBlocked)
    assert result.program is None
    issues = [
        issue
        for issue in result.result.issues
        if isinstance(issue, ProgramPreflightLutIssue)
    ]
    assert len(issues) == 1
    assert issues[0].code is ProgramPreflightBlockedCode.LUT_MISSING
    assert issues[0].clip_id == _CLIP_ID
    assert issues[0].lut_id == reference.lut_id


@pytest.mark.parametrize("consumer", ("preview", "export"))
def test_present_lut_content_is_admitted(
    tmp_path: Path, consumer: str
) -> None:
    library, reference = _library(tmp_path)
    project = _project_with_lut(reference)

    result = _preflight(project, consumer=consumer, library=library)

    assert isinstance(result.result, ProgramPreflightReady)
    assert result.program is result.result.program


@pytest.mark.parametrize("consumer", ("preview", "export"))
def test_applied_content_removed_after_admission_blocks_the_next_one(
    tmp_path: Path, consumer: str
) -> None:
    """Neither consumer refreshes the library before resolving.

    After a successful admission the applied file is deleted, so the very next
    admission of the same library instance has to block instead of reusing the
    index it scanned earlier.
    """

    library, reference = _library(tmp_path)
    project = _project_with_lut(reference)
    assert isinstance(
        _preflight(project, consumer=consumer, library=library).result,
        ProgramPreflightReady,
    )

    (tmp_path / "luts" / "admission.cube").unlink()

    result = _preflight(project, consumer=consumer, library=library)

    assert isinstance(result.result, ProgramPreflightBlocked)
    assert result.program is None
    issues = [
        issue
        for issue in result.result.issues
        if isinstance(issue, ProgramPreflightLutIssue)
    ]
    assert len(issues) == 1
    assert issues[0].code is ProgramPreflightBlockedCode.LUT_MISSING
    assert issues[0].clip_id == _CLIP_ID
    assert issues[0].lut_id == reference.lut_id


def test_identity_intensity_needs_no_content(tmp_path: Path) -> None:
    _library_root, reference = _library(tmp_path)
    project = _project_with_lut(reference.with_intensity(Fraction(0)))
    empty = LutLibrary([tmp_path / "absent"])

    result = _preflight(project, consumer="preview", library=empty)

    assert isinstance(result.result, ProgramPreflightReady)


def test_clip_lut_projection_reports_availability(tmp_path: Path) -> None:
    library, reference = _library(tmp_path)
    project = _project_with_lut(reference)

    available = build_clip_lut_target(project, _CLIP_ID, 0, library)
    missing = build_clip_lut_target(
        project, _CLIP_ID, 0, LutLibrary([tmp_path / "absent"])
    )

    assert available is not None and available.projection.available
    assert available.projection.lut == reference
    assert missing is not None and not missing.projection.available
    assert missing.projection.lut == reference


def test_projection_availability_follows_the_physical_file(
    tmp_path: Path,
) -> None:
    """The inspector's availability flag tracks the file, not the index."""

    library, reference = _library(tmp_path)
    project = _project_with_lut(reference)
    path = tmp_path / "luts" / "admission.cube"
    assert build_clip_lut_target(
        project, _CLIP_ID, 0, library
    ).projection.available

    path.unlink()
    deleted = build_clip_lut_target(project, _CLIP_ID, 0, library)
    assert deleted is not None and not deleted.projection.available
    assert deleted.projection.lut == reference

    # Restoring the applied content makes the same reference usable again.
    path.write_bytes(_cube())
    assert build_clip_lut_target(
        project, _CLIP_ID, 0, library
    ).projection.available


def test_library_items_are_the_browsable_surface(tmp_path: Path) -> None:
    library, _reference = _library(tmp_path)

    items = build_lut_library_items(library)

    assert len(items) == 1
    assert items[0].name == "Admission"
    assert items[0].size == 2
    assert parse_cube_lut(_cube()).grid.lut_id == items[0].lut_id
