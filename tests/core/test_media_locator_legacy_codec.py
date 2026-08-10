from __future__ import annotations

from dataclasses import fields

import os
from pathlib import Path

import pytest

from movix.core import __all__ as core_public_names
from movix.core._media_locator_codec import (
    ProjectDocumentContext,
    MediaLocatorCodecError,
    decode_legacy_media_locator,
)
from movix.core._media_target import (
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    MediaPathFlavor,
)


def _context(flavor: MediaPathFlavor, path: str) -> ProjectDocumentContext:
    return ProjectDocumentContext(flavor, path)


def _local(
    value: object, flavor: MediaPathFlavor, path: str
) -> None:
    assert isinstance(value, LocalSemanticMediaTarget)
    assert value.path_flavor is flavor
    assert value.normalized_absolute_path == path


def test_context_is_frozen_slotted_and_derives_directory_lexically() -> None:
    windows = _context(MediaPathFlavor.WINDOWS, "C:/Projects/Edit.mov")
    posix = _context(MediaPathFlavor.POSIX, "/home/projects/Edit.mov")
    unc = _context(MediaPathFlavor.WINDOWS, "//server/share/Projects/Edit.mov")

    assert windows.document_directory == "C:/Projects"
    assert posix.document_directory == "/home/projects"
    assert unc.document_directory == "//server/share/Projects"
    assert tuple(field.name for field in fields(windows)) == (
        "path_flavor",
        "document_path",
    )
    assert not hasattr(windows, "__dict__")


@pytest.mark.parametrize(
    ("flavor", "document_path", "directory"),
    (
        (MediaPathFlavor.WINDOWS, "C:/project.mov", "C:/"),
        (MediaPathFlavor.WINDOWS, "//server/share/project.mov", "//server/share"),
    ),
)
def test_document_directory_handles_windows_root_boundaries(
    flavor: MediaPathFlavor, document_path: str, directory: str
) -> None:
    context = _context(flavor, document_path)

    assert context.document_directory == directory


@pytest.mark.parametrize(
    ("context", "locator", "path"),
    (
        (
            _context(MediaPathFlavor.WINDOWS, "C:/project.mov"),
            "media/clip.mov",
            "C:/media/clip.mov",
        ),
        (
            _context(MediaPathFlavor.WINDOWS, "//server/share/project.mov"),
            "media/clip.mov",
            "//server/share/media/clip.mov",
        ),
    ),
)
def test_relative_locator_resolves_from_windows_root_boundaries(
    context: ProjectDocumentContext, locator: str, path: str
) -> None:
    _local(
        decode_legacy_media_locator(locator, context),
        MediaPathFlavor.WINDOWS,
        path,
    )


@pytest.mark.parametrize(
    ("locator", "flavor", "path"),
    (
        ("file:///C:/Media/clip.mov", MediaPathFlavor.WINDOWS, "C:/Media/clip.mov"),
        ("FiLe:///c:/Media/clip.mov", MediaPathFlavor.WINDOWS, "C:/Media/clip.mov"),
        ("file://server/share/Media/clip.mov", MediaPathFlavor.WINDOWS, "//server/share/Media/clip.mov"),
        ("file:///var/media/clip.mov", MediaPathFlavor.POSIX, "/var/media/clip.mov"),
        ("file://LOCALHOST/var/media/clip.mov", MediaPathFlavor.POSIX, "/var/media/clip.mov"),
    ),
)
def test_file_uri_forms_decode_to_canonical_local_targets(
    locator: str, flavor: MediaPathFlavor, path: str
) -> None:
    value = decode_legacy_media_locator(locator, _context(MediaPathFlavor.POSIX, "/doc.mov"))

    _local(value, flavor, path)


@pytest.mark.parametrize(
    ("locator", "flavor", "path"),
    (
        ("C:/Media/./clip.mov", MediaPathFlavor.WINDOWS, "C:/Media/clip.mov"),
        ("c:\\Media\\..\\clip.mov", MediaPathFlavor.WINDOWS, "C:/clip.mov"),
        ("\\\\server\\share\\Media\\clip.mov", MediaPathFlavor.WINDOWS, "//server/share/Media/clip.mov"),
        ("//server/share/Media/clip.mov", MediaPathFlavor.WINDOWS, "//server/share/Media/clip.mov"),
        ("/var/media/../clip.mov", MediaPathFlavor.POSIX, "/var/clip.mov"),
    ),
)
def test_raw_absolute_paths_are_host_independent(
    locator: str, flavor: MediaPathFlavor, path: str
) -> None:
    value = decode_legacy_media_locator(locator, _context(MediaPathFlavor.WINDOWS, "C:/doc.mov"))

    _local(value, flavor, path)


def test_relative_windows_path_accepts_backslashes_and_dot_segments() -> None:
    context = _context(MediaPathFlavor.WINDOWS, "C:/Projects/Sequence/Edit.mov")

    _local(
        decode_legacy_media_locator(".\\media\\clip.mov", context),
        MediaPathFlavor.WINDOWS,
        "C:/Projects/Sequence/media/clip.mov",
    )
    _local(
        decode_legacy_media_locator("..\\media\\clip.mov", context),
        MediaPathFlavor.WINDOWS,
        "C:/Projects/media/clip.mov",
    )


def test_relative_posix_path_can_resolve_outside_document_directory() -> None:
    context = _context(MediaPathFlavor.POSIX, "/home/project/Sequence/Edit.mov")

    _local(
        decode_legacy_media_locator("../../shared/clip.mov", context),
        MediaPathFlavor.POSIX,
        "/home/shared/clip.mov",
    )


@pytest.mark.parametrize(
    "locator",
    (
        "s3://bucket/clip.mov",
        "FILE:///C:/bad%ZZ.mov",
        "file:///C:/bad%FF.mov",
        "file:///C:/clip.mov?query=1",
        "file:///C:/clip.mov#fragment",
        "file://server/share/../clip.mov",
        "C:relative\\clip.mov",
        "C:",
        "C:/clip\x00.mov",
    ),
)
def test_unsafe_legacy_values_are_preserved_as_exact_opaque_targets(
    locator: str,
) -> None:
    value = decode_legacy_media_locator(
        locator,
        _context(MediaPathFlavor.WINDOWS, "C:/Projects/Edit.mov"),
    )

    assert isinstance(value, OpaqueLegacyMediaTarget)
    assert value.locator == locator
    assert not hasattr(value, "resolved_location_key")


def test_drive_absolute_is_checked_before_uri_scheme() -> None:
    value = decode_legacy_media_locator(
        "C:/Media/clip.mov",
        _context(MediaPathFlavor.POSIX, "/project/Edit.mov"),
    )

    _local(value, MediaPathFlavor.WINDOWS, "C:/Media/clip.mov")


def test_missing_context_is_a_typed_refusal_even_for_absolute_locator() -> None:
    with pytest.raises(MediaLocatorCodecError) as raised:
        decode_legacy_media_locator("/media/clip.mov")

    assert raised.value.reason == "document_context_missing"
    assert raised.value.field == "source_context"


def test_unknown_context_flavor_and_path_mismatch_are_typed_refusals() -> None:
    with pytest.raises(MediaLocatorCodecError) as unknown:
        ProjectDocumentContext("windows-native", "C:/Edit.mov")  # type: ignore[arg-type]
    assert unknown.value.reason == "unsupported_path_flavor"
    assert unknown.value.field == "path_flavor"

    with pytest.raises(MediaLocatorCodecError) as mismatch:
        ProjectDocumentContext(MediaPathFlavor.POSIX, "C:/Edit.mov")
    assert mismatch.value.reason == "context_path_flavor_mismatch"
    assert mismatch.value.field == "document_path"


@pytest.mark.parametrize(
    ("context", "locator"),
    (
        (_context(MediaPathFlavor.WINDOWS, "C:/Project/Edit.mov"), "../../outside.mov"),
        (_context(MediaPathFlavor.POSIX, "/project/Edit.mov"), "../../outside.mov"),
        (_context(MediaPathFlavor.WINDOWS, "//server/share/dir/Edit.mov"), "../../outside.mov"),
    ),
)
def test_relative_root_escape_stays_open_as_exact_opaque(
    context: ProjectDocumentContext, locator: str
) -> None:
    value = decode_legacy_media_locator(locator, context)

    assert isinstance(value, OpaqueLegacyMediaTarget)
    assert value.locator == locator


def test_foreign_host_absolute_targets_remain_local_targets() -> None:
    windows_on_posix = decode_legacy_media_locator(
        "C:/foreign/clip.mov",
        _context(MediaPathFlavor.POSIX, "/project/Edit.mov"),
    )
    posix_on_windows = decode_legacy_media_locator(
        "/foreign/clip.mov",
        _context(MediaPathFlavor.WINDOWS, "C:/project/Edit.mov"),
    )

    assert isinstance(windows_on_posix, LocalSemanticMediaTarget)
    assert isinstance(posix_on_windows, LocalSemanticMediaTarget)
    assert windows_on_posix.path_flavor is MediaPathFlavor.WINDOWS
    assert posix_on_windows.path_flavor is MediaPathFlavor.POSIX


def test_decode_does_not_use_cwd_or_filesystem_apis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("cwd or filesystem access is forbidden")

    monkeypatch.setattr(os, "getcwd", fail)
    monkeypatch.setattr(os, "stat", fail)
    monkeypatch.setattr(Path, "cwd", fail)
    monkeypatch.setattr(Path, "resolve", fail)
    monkeypatch.setattr(Path, "is_absolute", fail)

    value = decode_legacy_media_locator(
        "../media/clip.mov",
        _context(MediaPathFlavor.POSIX, "/project/Edit.mov"),
    )

    _local(value, MediaPathFlavor.POSIX, "/media/clip.mov")


def test_codec_does_not_change_public_core_surface_or_002a_union_invariants() -> None:
    assert {
        "MediaPathFlavor",
        "ProjectDocumentContext",
        "LocalSemanticMediaTarget",
        "OpaqueLegacyMediaTarget",
        "SemanticMediaTarget",
        "ExpectedMediaBaseline",
        "PhysicalStreamSignature",
        "MediaLocatorCodecError",
        "decode_legacy_media_locator",
    } <= set(core_public_names)
    local = decode_legacy_media_locator(
        "file:///C:/media/clip.mov",
        _context(MediaPathFlavor.POSIX, "/project/Edit.mov"),
    )
    opaque = decode_legacy_media_locator(
        "future://opaque/clip.mov",
        _context(MediaPathFlavor.POSIX, "/project/Edit.mov"),
    )

    assert isinstance(local, LocalSemanticMediaTarget)
    assert local.resolved_location_key == (
        "local-path.v0.1|windows|C:/media/clip.mov"
    )
    assert isinstance(opaque, OpaqueLegacyMediaTarget)
    assert opaque.locator == "future://opaque/clip.mov"
