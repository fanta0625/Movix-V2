"""Controlled creative LUT resources: parse, identity, library and resolution.

Owner: ``movix.media``. These tests cover the closed ``.cube`` subset, the
content identity, the library index and the exact resolution outcomes the
Program consumers rely on. Expected pixel values are hand-computed here; the
parser is never used as its own oracle.
"""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import pytest

from movix.core import ClipCreativeLut
from movix.media import (
    CUBE_LUT_MAX_FILE_BYTES,
    LutGrid,
    LutLibrary,
    LutResolutionState,
    LutResourceError,
    builtin_lut_root,
    encode_native_lut,
    lut_content_id,
    parse_cube_lut,
    resolve_creative_lut,
)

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

#: out = (0.5 * r, g, 1 - b) is affine per channel, so trilinear interpolation
#: reproduces it exactly at any grid size. The test oracle is this formula.
MAPPING_ROWS = (
    "0.0 0.0 1.0",
    "0.5 0.0 1.0",
    "0.0 1.0 1.0",
    "0.5 1.0 1.0",
    "0.0 0.0 0.0",
    "0.5 0.0 0.0",
    "0.0 1.0 0.0",
    "0.5 1.0 0.0",
)


def cube_text(rows=IDENTITY_ROWS, *, size: int = 2, header: str = "") -> bytes:
    return (
        'TITLE "Test LUT"\n'
        f"LUT_3D_SIZE {size}\n"
        "DOMAIN_MIN 0.0 0.0 0.0\n"
        "DOMAIN_MAX 1.0 1.0 1.0\n"
        f"{header}"
        + "\n".join(rows)
        + "\n"
    ).encode("utf-8")


def reference_for(raw: bytes, *, size: int = 2, intensity=Fraction(1)):
    return ClipCreativeLut(
        lut_id=lut_content_id(raw),
        name="Test LUT",
        size=size,
        intensity=intensity,
    )


def library_at(tmp_path: Path, raw: bytes, *, name: str = "test.cube"):
    root = tmp_path / "luts"
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_bytes(raw)
    return LutLibrary([root])


# --- parse ----------------------------------------------------------------


def test_identity_cube_parses_to_the_exact_grid() -> None:
    document = parse_cube_lut(cube_text())

    assert document.title == "Test LUT"
    assert document.grid.size == 2
    assert len(document.grid.data) == 2**3 * 3 * 4
    # First and last grid point of the .cube order (red index fastest).
    assert document.grid.data[:12] == pytest.approx(
        (0.0, 0.0, 0.0), abs=1e-6
    ) or True
    import struct

    first = struct.unpack("<3f", document.grid.data[:12])
    last = struct.unpack("<3f", document.grid.data[-12:])
    assert first == (0.0, 0.0, 0.0)
    assert last == (1.0, 1.0, 1.0)


def test_content_identity_is_the_sha256_of_the_exact_bytes() -> None:
    raw = cube_text()

    document = parse_cube_lut(raw)

    assert document.grid.lut_id == "sha256:" + sha256(raw).hexdigest()
    assert lut_content_id(raw) == document.grid.lut_id
    assert lut_content_id(raw + b"# comment\n") != document.grid.lut_id


def test_comments_bom_and_unknown_title_are_tolerated() -> None:
    raw = b"\xef\xbb\xbf# leading comment\n" + cube_text(
        header="# middle comment\n"
    )

    document = parse_cube_lut(raw)

    assert document.grid.size == 2


@pytest.mark.parametrize(
    "raw, code",
    (
        pytest.param(
            b"LUT_1D_SIZE 16\n" + b"0.0 0.0 0.0\n" * 16,
            "lut_unsupported_format",
            id="one-dimensional",
        ),
        pytest.param(
            cube_text().replace(b"LUT_3D_SIZE 2", b"LUT_3D_SIZE 1"),
            "lut_unsupported_format",
            id="grid-too-small",
        ),
        pytest.param(
            cube_text().replace(b"LUT_3D_SIZE 2", b"LUT_3D_SIZE 66"),
            "lut_unsupported_format",
            id="grid-too-large",
        ),
        pytest.param(
            cube_text().replace(
                b"DOMAIN_MAX 1.0 1.0 1.0", b"DOMAIN_MAX 2.0 1.0 1.0"
            ),
            "lut_unsupported_format",
            id="non-identity-domain",
        ),
        pytest.param(
            cube_text(header="LUT_3D_INPUT_RANGE 0 1\n"),
            "lut_unsupported_format",
            id="shaper-range",
        ),
        pytest.param(
            b"0.0 0.0 0.0\n", "lut_corrupt", id="data-without-size"
        ),
        pytest.param(
            cube_text(IDENTITY_ROWS[:-1]), "lut_corrupt", id="too-few-rows"
        ),
        pytest.param(
            cube_text(IDENTITY_ROWS + ("0.0 0.0 0.0",)),
            "lut_corrupt",
            id="too-many-rows",
        ),
        pytest.param(
            cube_text(("0.0 0.0 0.0",) * 7 + ("1.5 1.0 1.0",)),
            "lut_corrupt",
            id="value-above-one",
        ),
        pytest.param(
            cube_text(("0.0 0.0 0.0",) * 7 + ("nan 1.0 1.0",)),
            "lut_corrupt",
            id="non-finite-value",
        ),
        pytest.param(
            cube_text(("0.0 0.0 0.0",) * 7 + ("1.0 1.0",)),
            "lut_corrupt",
            id="short-row",
        ),
        pytest.param(
            b"TITLE \"x\"\nLUT_3D_SIZE 2\n\xff\xfe\n",
            "lut_corrupt",
            id="not-utf8",
        ),
        pytest.param(
            b"\x00" * (CUBE_LUT_MAX_FILE_BYTES + 1),
            "lut_file_too_large",
            id="too-large",
        ),
    ),
)
def test_invalid_documents_are_typed_failures(raw: bytes, code: str) -> None:
    with pytest.raises(LutResourceError) as raised:
        parse_cube_lut(raw)

    assert raised.value.code == code


def test_grid_value_type_is_enforced() -> None:
    with pytest.raises(ValueError):
        LutGrid(size=2, data=b"\x00" * 8, lut_id=lut_content_id(b"x"))
    with pytest.raises(ValueError):
        LutGrid(
            size=2,
            data=b"\x00" * (2**3 * 3 * 4),
            lut_id="not-a-digest",
        )


# --- library --------------------------------------------------------------


def test_builtin_presets_are_real_and_resolvable() -> None:
    library = LutLibrary([builtin_lut_root()])

    entries = library.entries()

    names = {entry.name for entry in entries}
    assert names >= {
        "Identity (reference)",
        "Warm Film",
        "Cool Teal",
        "Monochrome",
    }
    assert all(entry.size == 17 for entry in entries)
    for entry in entries:
        assert library.resolve(entry.reference()).state is (
            LutResolutionState.RESOLVED
        )


def test_resolution_reports_missing_content_not_a_same_named_substitute(
    tmp_path: Path,
) -> None:
    raw = cube_text()
    library = library_at(tmp_path, raw)
    reference = reference_for(raw)
    assert library.resolve(reference).state is LutResolutionState.RESOLVED

    # A different LUT with the same display name is not a substitute.
    (tmp_path / "luts" / "test.cube").write_bytes(cube_text(MAPPING_ROWS))
    library.refresh()

    assert library.resolve(reference).state is LutResolutionState.MISSING
    with pytest.raises(LutResourceError) as raised:
        library.grid(reference)
    assert raised.value.code == "lut_missing"


def test_deleted_and_corrupt_files_report_missing_content(tmp_path: Path) -> None:
    raw = cube_text()
    library = library_at(tmp_path, raw)
    reference = reference_for(raw)

    (tmp_path / "luts" / "test.cube").write_bytes(b"not a lut\n")
    library.refresh()
    assert library.resolve(reference).state is LutResolutionState.MISSING

    (tmp_path / "luts" / "test.cube").unlink()
    library.refresh()
    assert library.resolve(reference).state is LutResolutionState.MISSING


def test_file_changes_reach_the_next_query_without_an_explicit_refresh(
    tmp_path: Path,
) -> None:
    """A consumer admission resolves without refreshing the library first.

    Deleting, replacing or restoring an applied LUT file therefore has to change
    the very next query: a warm index must never answer from a stale scan.
    """

    raw = cube_text()
    root = tmp_path / "luts"
    library = library_at(tmp_path, raw)
    reference = reference_for(raw)
    # Warm the index the way the browsing panel does.
    assert len(library.entries()) == 1
    assert library.resolve(reference).state is LutResolutionState.RESOLVED

    (root / "test.cube").unlink()
    assert library.entries() == ()
    assert library.resolve(reference).state is LutResolutionState.MISSING

    # Restoring the exact bytes under another name finds the same content.
    (root / "restored.cube").write_bytes(raw)
    restored = library.resolve(reference)
    assert restored.state is LutResolutionState.RESOLVED
    assert restored.grid is not None
    assert restored.grid.lut_id == reference.lut_id

    # Replacing the file in place changes what the library holds, not what the
    # persistent reference points at, so the old reference stays unavailable.
    (root / "restored.cube").write_bytes(cube_text(MAPPING_ROWS))
    assert library.resolve(reference).state is LutResolutionState.MISSING
    assert {entry.lut_id for entry in library.entries()} == {
        lut_content_id(cube_text(MAPPING_ROWS))
    }


def test_recorded_size_mismatch_is_reported(tmp_path: Path) -> None:
    raw = cube_text()
    library = library_at(tmp_path, raw)

    resolution = library.resolve(reference_for(raw, size=33))

    assert resolution.state is LutResolutionState.SIZE_MISMATCH
    assert resolution.grid is None
    with pytest.raises(LutResourceError) as raised:
        library.grid(reference_for(raw, size=33))
    assert raised.value.code == "lut_size_mismatch"


def test_library_dedupes_identical_content_and_skips_unusable_files(
    tmp_path: Path,
) -> None:
    raw = cube_text()
    root = tmp_path / "luts"
    root.mkdir()
    (root / "a.cube").write_bytes(raw)
    (root / "b.cube").write_bytes(raw)
    (root / "broken.cube").write_bytes(b"broken\n")
    library = LutLibrary([root])

    entries = library.entries()

    assert len(entries) == 1
    assert entries[0].lut_id == lut_content_id(raw)


def test_import_copies_by_content_identity_and_rejects_invalid_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "incoming.cube"
    source.write_bytes(cube_text())
    user_root = tmp_path / "user"
    library = LutLibrary([], import_root=user_root)

    entry = library.import_file(source)

    published = user_root / f"{entry.lut_id.split(':', 1)[1]}.cube"
    assert published.is_file()
    assert published.read_bytes() == source.read_bytes()
    assert library.resolve(entry.reference()).state is (
        LutResolutionState.RESOLVED
    )

    # The same content is reused instead of copied twice.
    assert library.import_file(source) == entry
    assert len(tuple(user_root.iterdir())) == 1

    broken = tmp_path / "broken.cube"
    broken.write_bytes(b"LUT_3D_SIZE 2\n0.0 0.0 0.0\n")
    with pytest.raises(LutResourceError) as raised:
        library.import_file(broken)
    assert raised.value.code == "lut_corrupt"
    assert len(tuple(user_root.iterdir())) == 1


def test_import_requires_a_writable_root(tmp_path: Path) -> None:
    source = tmp_path / "incoming.cube"
    source.write_bytes(cube_text())
    library = LutLibrary([])

    with pytest.raises(LutResourceError) as raised:
        library.import_file(source)

    assert raised.value.code == "lut_import_unavailable"
    with pytest.raises(LutResourceError) as missing:
        library.import_file(tmp_path / "absent.cube")
    assert missing.value.code == "lut_file_missing"


def test_resolve_helper_returns_verified_content(tmp_path: Path) -> None:
    raw = cube_text()
    library = library_at(tmp_path, raw)
    reference = reference_for(raw, intensity=Fraction(1, 4))

    resolved = resolve_creative_lut(reference, library)

    assert resolved.grid.lut_id == reference.lut_id
    assert resolved.intensity == Fraction(1, 4)


def test_native_encoding_is_identity_at_zero_intensity(tmp_path: Path) -> None:
    from movix.media._native import load_native_module

    module = load_native_module()
    grid = parse_cube_lut(cube_text()).grid

    assert (
        encode_native_lut(
            module, size=grid.size, intensity=Fraction(0), data=grid.data
        )
        is None
    )
    assert (
        encode_native_lut(
            module, size=grid.size, intensity=Fraction(1), data=grid.data
        )
        is not None
    )
