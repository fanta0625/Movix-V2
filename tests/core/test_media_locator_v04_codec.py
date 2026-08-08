from __future__ import annotations

from dataclasses import FrozenInstanceError, fields
import os
from pathlib import Path

import pytest

from movix.core import __all__ as core_public_names
from movix.core import _media_locator_codec as codec
from movix.core._media_locator_codec import (
    EncodedMediaLocator,
    MediaUriKind,
    ProjectDocumentContext,
    _MediaLocatorCodecError,
    decode_v04_locator,
    encode_v04_locator,
)
from movix.core._media_target import (
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    _PathFlavor,
)


def _context(flavor: _PathFlavor, path: str) -> ProjectDocumentContext:
    return ProjectDocumentContext(flavor, path)


def _local(
    value: object, flavor: _PathFlavor, path: str
) -> LocalSemanticMediaTarget:
    assert isinstance(value, LocalSemanticMediaTarget)
    assert value.path_flavor is flavor
    assert value.normalized_absolute_path == path
    return value


@pytest.mark.parametrize(
    ("context", "target", "uri_kind", "uri"),
    (
        (
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.POSIX, "/project/media/clip.mov"),
            MediaUriKind.PROJECT_RELATIVE,
            "media/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            LocalSemanticMediaTarget(
                _PathFlavor.WINDOWS, "C:/project/media/clip.mov"
            ),
            MediaUriKind.PROJECT_RELATIVE,
            "media/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/project/Edit.mov"),
            LocalSemanticMediaTarget(
                _PathFlavor.WINDOWS, "//server/share/project/media/clip.mov"
            ),
            MediaUriKind.PROJECT_RELATIVE,
            "media/clip.mov",
        ),
        (
            _context(_PathFlavor.POSIX, "/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.POSIX, "/media/clip.mov"),
            MediaUriKind.PROJECT_RELATIVE,
            "media/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.WINDOWS, "C:/media/clip.mov"),
            MediaUriKind.PROJECT_RELATIVE,
            "media/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/Edit.mov"),
            LocalSemanticMediaTarget(
                _PathFlavor.WINDOWS, "//server/share/media/clip.mov"
            ),
            MediaUriKind.PROJECT_RELATIVE,
            "media/clip.mov",
        ),
        (
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.POSIX, "/outside/clip.mov"),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///outside/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.WINDOWS, "D:/outside/clip.mov"),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///D:/outside/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.WINDOWS, "//server/other/clip.mov"),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file://server/other/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.WINDOWS, "//other/share/clip.mov"),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file://other/share/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.POSIX, "/outside/clip.mov"),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///outside/clip.mov",
        ),
        (
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.WINDOWS, "C:/outside/clip.mov"),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///C:/outside/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "D:/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.WINDOWS, "C:/"),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///C:/",
        ),
    ),
)
def test_encode_v04_locator_uses_relative_or_absolute_kind(
    context: ProjectDocumentContext,
    target: LocalSemanticMediaTarget,
    uri_kind: MediaUriKind,
    uri: str,
) -> None:
    encoded = encode_v04_locator(target, context)

    assert encoded == EncodedMediaLocator(uri_kind, uri)
    assert encoded.uri_kind is uri_kind
    assert encoded.uri == uri


@pytest.mark.parametrize(
    ("context", "target", "uri_kind", "uri"),
    (
        (
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            LocalSemanticMediaTarget(
                _PathFlavor.POSIX, "/project/caf\u00e9/%#?.mov"
            ),
            MediaUriKind.PROJECT_RELATIVE,
            "caf%C3%A9/%25%23%3F.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            LocalSemanticMediaTarget(
                _PathFlavor.WINDOWS, "C:/project/caf\u00e9/%#?.mov"
            ),
            MediaUriKind.PROJECT_RELATIVE,
            "caf%C3%A9/%25%23%3F.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//srv name/share/project/Edit.mov"),
            LocalSemanticMediaTarget(
                _PathFlavor.WINDOWS, "//srv name/share/other/caf\u00e9.mov"
            ),
            MediaUriKind.ABSOLUTE_LOCAL,
            "file://srv%20name/share/other/caf%C3%A9.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            LocalSemanticMediaTarget(_PathFlavor.WINDOWS, "C:/project/a:b~.mov"),
            MediaUriKind.PROJECT_RELATIVE,
            "a%3Ab~.mov",
        ),
    ),
)
def test_encode_v04_locator_uses_utf8_uppercase_percent_encoding(
    context: ProjectDocumentContext,
    target: LocalSemanticMediaTarget,
    uri_kind: MediaUriKind,
    uri: str,
) -> None:
    encoded = encode_v04_locator(target, context)

    assert encoded.uri_kind is uri_kind
    assert encoded.uri == uri


def test_encode_v04_locator_preserves_opaque_exactly() -> None:
    target = OpaqueLegacyMediaTarget("FILE:///C:/Media/%ZZ?# \u00e9")

    encoded = encode_v04_locator(
        target,
        _context(_PathFlavor.POSIX, "/project/Edit.mov"),
    )

    assert encoded == EncodedMediaLocator(MediaUriKind.OPAQUE_LEGACY, target.locator)
    assert decode_v04_locator(
        encoded.uri_kind,
        encoded.uri,
        _context(_PathFlavor.WINDOWS, "C:/other/Edit.mov"),
    ) == target


def test_encoded_media_locator_is_frozen_slotted_and_closed() -> None:
    encoded = EncodedMediaLocator("project_relative", "media/clip.mov")

    assert encoded.uri_kind is MediaUriKind.PROJECT_RELATIVE
    assert tuple(field.name for field in fields(encoded)) == ("uri_kind", "uri")
    assert not hasattr(encoded, "__dict__")
    with pytest.raises(FrozenInstanceError):
        encoded.uri = "other.mov"  # type: ignore[misc]


@pytest.mark.parametrize(
    ("uri_kind", "uri", "context", "flavor", "path"),
    (
        (
            MediaUriKind.PROJECT_RELATIVE,
            "media/caf%C3%A9%25%23%3F.mov",
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            _PathFlavor.POSIX,
            "/project/media/caf\u00e9%#?.mov",
        ),
        (
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///C:/media/caf%C3%A9%25%23%3F.mov",
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            _PathFlavor.WINDOWS,
            "C:/media/caf\u00e9%#?.mov",
        ),
        (
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///var/media/caf%C3%A9%25%23%3F.mov",
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            _PathFlavor.POSIX,
            "/var/media/caf\u00e9%#?.mov",
        ),
        (
            MediaUriKind.ABSOLUTE_LOCAL,
            "file://server/share/media/caf%C3%A9%25%23%3F.mov",
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            _PathFlavor.WINDOWS,
            "//server/share/media/caf\u00e9%#?.mov",
        ),
        (
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///C:/",
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            _PathFlavor.WINDOWS,
            "C:/",
        ),
        (
            MediaUriKind.ABSOLUTE_LOCAL,
            "file:///C%3A/clip.mov",
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            _PathFlavor.POSIX,
            "/C:/clip.mov",
        ),
    ),
)
def test_decode_v04_locator_accepts_only_canonical_writer_values(
    uri_kind: MediaUriKind,
    uri: str,
    context: ProjectDocumentContext,
    flavor: _PathFlavor,
    path: str,
) -> None:
    target = _local(decode_v04_locator(uri_kind, uri, context), flavor, path)

    assert encode_v04_locator(target, context) == EncodedMediaLocator(uri_kind, uri)


@pytest.mark.parametrize(
    ("context", "uri"),
    (
        (
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
            "file:///project/media/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/Edit.mov"),
            "file:///C:/project/media/clip.mov",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/project/Edit.mov"),
            "file://server/share/project/media/clip.mov",
        ),
    ),
)
def test_decode_v04_locator_rejects_in_context_absolute_local_pairs(
    context: ProjectDocumentContext, uri: str
) -> None:
    with pytest.raises(_MediaLocatorCodecError) as raised:
        decode_v04_locator(MediaUriKind.ABSOLUTE_LOCAL, uri, context)

    assert raised.value.reason == "document_invalid"
    assert raised.value.field == "uri"


@pytest.mark.parametrize(
    ("context", "uri"),
    (
        (
            _context(_PathFlavor.POSIX, "/project/dir/Edit.mov"),
            "file:///project/dir",
        ),
        (
            _context(_PathFlavor.POSIX, "/project/dir/Edit.mov"),
            "file:///project",
        ),
        (
            _context(_PathFlavor.POSIX, "/project/dir/Edit.mov"),
            "file:///",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/dir/Edit.mov"),
            "file:///C:/project/dir",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/dir/Edit.mov"),
            "file:///C:/project",
        ),
        (
            _context(_PathFlavor.WINDOWS, "C:/project/dir/Edit.mov"),
            "file:///C:/",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/project/dir/Edit.mov"),
            "file://server/share/project/dir",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/project/dir/Edit.mov"),
            "file://server/share/project",
        ),
        (
            _context(_PathFlavor.WINDOWS, "//server/share/project/dir/Edit.mov"),
            "file://server/share",
        ),
    ),
)
def test_decode_v04_locator_accepts_absolute_targets_without_nonempty_relative(
    context: ProjectDocumentContext, uri: str
) -> None:
    target = decode_v04_locator(MediaUriKind.ABSOLUTE_LOCAL, uri, context)

    assert encode_v04_locator(target, context) == EncodedMediaLocator(
        MediaUriKind.ABSOLUTE_LOCAL,
        uri,
    )


@pytest.mark.parametrize(
    ("uri_kind", "uri", "reason"),
    (
        (MediaUriKind.PROJECT_RELATIVE, "../clip.mov", "relative_uri_escapes_document_directory"),
        (MediaUriKind.PROJECT_RELATIVE, "media/../clip.mov", "relative_uri_escapes_document_directory"),
        (MediaUriKind.PROJECT_RELATIVE, "./clip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media%2Fclip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media%2fclip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media%7Eclip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media%FF.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media\ud800.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media clip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media?clip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "media#clip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "/absolute/clip.mov", "document_invalid"),
        (MediaUriKind.PROJECT_RELATIVE, "file:///C:/clip.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "C:/clip.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "/clip.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "//server/share/clip.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "FILE:///C:/clip.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/a%7E.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/a%2Fb.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/a%FF.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/a?b.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/a#b.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/./a.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/../a.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///c:/a.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file:///C:/a/", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file://server/share/a%2Fb.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file://server/share/../a.mov", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file://server/share/", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file://server", "document_invalid"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file://localhost/share/a.mov", "target_not_representable"),
        (MediaUriKind.ABSOLUTE_LOCAL, "file://LOCALHOST/share/a.mov", "target_not_representable"),
        ("future_kind", "opaque", "invalid_uri_kind"),
    ),
)
def test_decode_v04_locator_rejects_noncanonical_or_unknown_values(
    uri_kind: object, uri: str, reason: str
) -> None:
    with pytest.raises(_MediaLocatorCodecError) as raised:
        decode_v04_locator(
            uri_kind,
            uri,
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
        )

    assert raised.value.reason == reason
    assert raised.value.field == ("uri_kind" if reason == "invalid_uri_kind" else "uri")


def test_v04_context_and_target_rejections_use_closed_reasons() -> None:
    with pytest.raises(_MediaLocatorCodecError) as missing_encode:
        encode_v04_locator(
            LocalSemanticMediaTarget(_PathFlavor.POSIX, "/project/clip.mov")
        )
    assert missing_encode.value.reason == "document_context_missing"
    assert missing_encode.value.field == "target_context"

    with pytest.raises(_MediaLocatorCodecError) as missing_decode:
        decode_v04_locator(MediaUriKind.ABSOLUTE_LOCAL, "file:///clip.mov")
    assert missing_decode.value.reason == "document_context_missing"
    assert missing_decode.value.field == "source_context"

    with pytest.raises(_MediaLocatorCodecError) as invalid_target:
        encode_v04_locator(
            object(),
            _context(_PathFlavor.POSIX, "/project/Edit.mov"),
        )
    assert invalid_target.value.reason == "semantic_target_invalid"
    assert invalid_target.value.field == "target"

    with pytest.raises(_MediaLocatorCodecError) as invalid_context:
        ProjectDocumentContext(_PathFlavor.POSIX, "C:/Edit.mov")
    assert invalid_context.value.reason == "context_path_flavor_mismatch"
    assert invalid_context.value.field == "document_path"


def test_v04_codec_does_not_use_cwd_or_filesystem_apis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("cwd or filesystem access is forbidden")

    monkeypatch.setattr(os, "getcwd", fail)
    monkeypatch.setattr(os, "stat", fail)
    monkeypatch.setattr(Path, "cwd", fail)
    monkeypatch.setattr(Path, "resolve", fail)
    monkeypatch.setattr(Path, "is_absolute", fail)

    context = _context(_PathFlavor.POSIX, "/project/Edit.mov")
    target = LocalSemanticMediaTarget(_PathFlavor.POSIX, "/project/media/clip.mov")
    encoded = encode_v04_locator(target, context)

    assert decode_v04_locator(encoded.uri_kind, encoded.uri, context) == target


def test_v04_foundation_stays_private_and_has_no_legacy_aliases() -> None:
    assert "MediaUriKind" not in core_public_names
    assert "EncodedMediaLocator" not in core_public_names
    assert "encode_v04_locator" not in core_public_names
    assert "decode_v04_locator" not in core_public_names
    assert not hasattr(codec, "decode_legacy_media_locator")
    assert not hasattr(codec, "_decode_legacy_locator")
    assert not hasattr(codec, "_LegacyLocatorCodecError")
