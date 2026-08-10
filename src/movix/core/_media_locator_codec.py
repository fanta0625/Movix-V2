"""Private host-independent decoding for legacy media locators.

This module is intentionally limited to source-context validation and lexical
legacy decoding.  It does not read the filesystem or participate in Project
serialization yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from urllib.parse import unquote_to_bytes, urlsplit

from ._media_target import (
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    SemanticMediaTarget,
    _MediaTargetValidationError,
    MediaPathFlavor,
    _coerce_path_flavor,
)


_CODEC_REASONS = frozenset(
    {
        "document_context_missing",
        "unsupported_path_flavor",
        "context_path_flavor_mismatch",
        "invalid_document_uri",
        "invalid_uri_kind",
        "relative_uri_escapes_document_directory",
        "semantic_target_invalid",
        "target_not_representable",
        "document_invalid",
    }
)


class MediaLocatorCodecError(ValueError):
    """Structured rejection for codec input or document context."""

    def __init__(self, message: str, *, reason: str, field: str) -> None:
        if reason not in _CODEC_REASONS:
            raise ValueError(f"Unknown codec rejection reason: {reason}")
        if not isinstance(field, str) or not field:
            raise ValueError("Codec rejection field must be a non-empty string")
        super().__init__(message)
        self.reason = reason
        self.field = field


class MediaUriKind(str, Enum):
    PROJECT_RELATIVE = "project_relative"
    ABSOLUTE_LOCAL = "absolute_local"
    OPAQUE_LEGACY = "opaque_legacy"


@dataclass(frozen=True, slots=True)
class EncodedMediaLocator:
    uri_kind: MediaUriKind
    uri: str

    def __post_init__(self) -> None:
        kind = _coerce_uri_kind(self.uri_kind)
        if not isinstance(self.uri, str) or not self.uri.strip():
            raise MediaLocatorCodecError(
                "Encoded media locator URI must be a non-empty string",
                reason="document_invalid",
                field="uri",
            )
        object.__setattr__(self, "uri_kind", kind)


@dataclass(frozen=True, slots=True)
class ProjectDocumentContext:
    """Canonical source document facts needed by a legacy locator decode."""

    path_flavor: MediaPathFlavor
    document_path: str

    def __post_init__(self) -> None:
        try:
            flavor = _coerce_path_flavor(self.path_flavor)
        except _MediaTargetValidationError as error:
            raise MediaLocatorCodecError(
                "Project document context has an unknown path flavor",
                reason="unsupported_path_flavor",
                field="path_flavor",
            ) from error

        if not isinstance(self.document_path, str):
            raise MediaLocatorCodecError(
                "Project document path must be a canonical absolute path",
                reason="invalid_document_uri",
                field="document_path",
            )

        actual_flavor = _absolute_path_flavor(self.document_path)
        if actual_flavor is not flavor:
            if actual_flavor is not None:
                raise MediaLocatorCodecError(
                    "Project document path does not match its path flavor",
                    reason="context_path_flavor_mismatch",
                    field="document_path",
                )
            raise MediaLocatorCodecError(
                "Project document path must be a canonical absolute path",
                reason="invalid_document_uri",
                field="document_path",
            )

        try:
            LocalSemanticMediaTarget(flavor, self.document_path)
        except _MediaTargetValidationError as error:
            raise MediaLocatorCodecError(
                "Project document path must be a canonical absolute path",
                reason="invalid_document_uri",
                field="document_path",
            ) from error

        object.__setattr__(self, "path_flavor", flavor)

    @property
    def document_directory(self) -> str:
        return _document_directory(self.path_flavor, self.document_path)


def decode_legacy_media_locator(
    locator: object,
    source_context: ProjectDocumentContext | None = None,
) -> SemanticMediaTarget:
    """Decode one non-empty v0.1-v0.3 Asset URI without performing I/O.

    The source context is required even when the locator is already absolute;
    this keeps every Project-open call on the same explicit context contract.
    Unsafe but historically legal locator strings are retained exactly as an
    :class:`OpaqueLegacyMediaTarget`.
    """

    source_context = _require_source_context(source_context)

    if not isinstance(locator, str) or not locator.strip():
        raise MediaLocatorCodecError(
            "Legacy media locator must be a non-empty string",
            reason="document_invalid",
            field="locator",
        )

    if "\x00" in locator:
        return OpaqueLegacyMediaTarget(locator)

    raw_kind = _raw_absolute_kind(locator)
    if raw_kind is not None:
        target = _decode_raw_absolute(locator, raw_kind)
        return target if target is not None else OpaqueLegacyMediaTarget(locator)

    if _is_drive_relative(locator) or locator.startswith("\\"):
        return OpaqueLegacyMediaTarget(locator)

    scheme = _uri_scheme(locator)
    if scheme is not None:
        if _ascii_lower(scheme) != "file":
            return OpaqueLegacyMediaTarget(locator)
        target = _decode_file_uri(locator, scheme)
        return target if target is not None else OpaqueLegacyMediaTarget(locator)

    target = _decode_relative(locator, source_context)
    return target if target is not None else OpaqueLegacyMediaTarget(locator)


def encode_v04_locator(
    target: object,
    target_context: ProjectDocumentContext | None = None,
) -> EncodedMediaLocator:
    """Encode one semantic target using the strict v0.4 locator grammar."""

    context = _require_source_context(target_context, field="target_context")
    if isinstance(target, OpaqueLegacyMediaTarget):
        return EncodedMediaLocator(MediaUriKind.OPAQUE_LEGACY, target.locator)
    if not isinstance(target, LocalSemanticMediaTarget):
        raise MediaLocatorCodecError(
            "v0.4 locator encoding requires a semantic media target",
            reason="semantic_target_invalid",
            field="target",
        )

    relative_segments = _relative_segments(target, context)
    if relative_segments is not None:
        try:
            relative_uri = _encode_uri_segments(relative_segments)
        except UnicodeEncodeError as error:
            raise MediaLocatorCodecError(
                "Local target cannot be represented as a UTF-8 URI",
                reason="target_not_representable",
                field="target",
            ) from error
        return EncodedMediaLocator(MediaUriKind.PROJECT_RELATIVE, relative_uri)

    try:
        absolute_uri = _encode_absolute_local(target)
    except UnicodeEncodeError as error:
        raise MediaLocatorCodecError(
            "Local target cannot be represented as a UTF-8 URI",
            reason="target_not_representable",
            field="target",
        ) from error
    return EncodedMediaLocator(MediaUriKind.ABSOLUTE_LOCAL, absolute_uri)


def decode_v04_locator(
    uri_kind: object,
    uri: object,
    source_context: ProjectDocumentContext | None = None,
) -> SemanticMediaTarget:
    """Decode one strict v0.4 locator without falling back to legacy grammar."""

    source_context = _require_source_context(source_context)
    kind = _coerce_uri_kind(uri_kind)
    if not isinstance(uri, str) or not uri.strip():
        raise MediaLocatorCodecError(
            "v0.4 locator URI must be a non-empty string",
            reason="document_invalid",
            field="uri",
        )
    if kind is MediaUriKind.OPAQUE_LEGACY:
        try:
            return OpaqueLegacyMediaTarget(uri)
        except _MediaTargetValidationError as error:
            raise MediaLocatorCodecError(
                "opaque_legacy URI must be a non-empty exact locator",
                reason="document_invalid",
                field="uri",
            ) from error
    if kind is MediaUriKind.PROJECT_RELATIVE:
        target = _decode_v04_relative(uri, source_context)
    else:
        target = _decode_v04_absolute_local(uri)

    encoded = encode_v04_locator(target, source_context)
    if encoded.uri_kind is not kind or encoded.uri != uri:
        raise MediaLocatorCodecError(
            "v0.4 locator is not the canonical pair for its source context",
            reason="document_invalid",
            field="uri",
        )
    return target


def _require_source_context(
    source_context: ProjectDocumentContext | None,
    *,
    field: str = "source_context",
) -> ProjectDocumentContext:
    if source_context is None:
        raise MediaLocatorCodecError(
            "Legacy locator decode requires a source document context",
            reason="document_context_missing",
            field=field,
        )
    if not isinstance(source_context, ProjectDocumentContext):
        raise MediaLocatorCodecError(
            "Source context must be a ProjectDocumentContext",
            reason="document_invalid",
            field=field,
        )
    return source_context


def _coerce_uri_kind(value: object) -> MediaUriKind:
    if isinstance(value, MediaUriKind):
        return value
    if isinstance(value, str):
        try:
            return MediaUriKind(value)
        except ValueError:
            pass
    raise MediaLocatorCodecError(
        "v0.4 locator has an unknown uri_kind",
        reason="invalid_uri_kind",
        field="uri_kind",
    )


def _relative_segments(
    target: LocalSemanticMediaTarget,
    context: ProjectDocumentContext,
) -> tuple[str, ...] | None:
    if target.path_flavor is not context.path_flavor:
        return None
    target_root, target_segments = _path_root_and_segments(
        target.path_flavor, target.normalized_absolute_path
    )
    context_root, context_segments = _path_root_and_segments(
        context.path_flavor, context.document_directory
    )
    if target_root != context_root:
        return None
    if len(target_segments) <= len(context_segments):
        return None
    if target_segments[: len(context_segments)] != context_segments:
        return None
    return target_segments[len(context_segments) :]


def _path_root_and_segments(
    flavor: MediaPathFlavor, path: str
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if flavor is MediaPathFlavor.POSIX:
        return (
            ("posix",),
            () if path == "/" else tuple(path[1:].split("/")),
        )
    if path.startswith("//"):
        parts = path[2:].split("/")
        return (
            ("windows-unc", parts[0], parts[1]),
            tuple(parts[2:]),
        )
    return (
        ("windows-drive", path[:2]),
        () if path == path[:3] else tuple(path[3:].split("/")),
    )


def _encode_uri_segments(segments: tuple[str, ...]) -> str:
    return "/".join(_percent_encode(segment) for segment in segments)


def _encode_absolute_local(target: LocalSemanticMediaTarget) -> str:
    root, segments = _path_root_and_segments(
        target.path_flavor, target.normalized_absolute_path
    )
    if root[0] == "posix":
        return "file:///" + _encode_uri_segments(segments)
    if root[0] == "windows-drive":
        return "file:///" + root[1] + "/" + _encode_uri_segments(segments)
    server = root[1]
    if _ascii_lower(server) == "localhost":
        raise MediaLocatorCodecError(
            "UNC server localhost is ambiguous in the canonical file URI",
            reason="target_not_representable",
            field="target",
        )
    return "file://" + _percent_encode(server) + "/" + _encode_uri_segments(
        (root[2], *segments)
    )


def _percent_encode(value: str) -> str:
    encoded = value.encode("utf-8")
    return "".join(
        chr(byte) if _is_uri_unreserved_byte(byte) else f"%{byte:02X}"
        for byte in encoded
    )


def _is_uri_unreserved_byte(value: int) -> bool:
    return (
        0x30 <= value <= 0x39
        or 0x41 <= value <= 0x5A
        or 0x61 <= value <= 0x7A
        or value in (0x2D, 0x2E, 0x5F, 0x7E)
    )


def _decode_v04_relative(
    uri: str, context: ProjectDocumentContext
) -> LocalSemanticMediaTarget:
    if not uri or uri.startswith("/") or "\\" in uri:
        raise MediaLocatorCodecError(
            "v0.4 project_relative URI must be a relative slash path",
            reason="document_invalid",
            field="uri",
        )
    if "?" in uri or "#" in uri:
        raise MediaLocatorCodecError(
            "v0.4 project_relative URI cannot contain query or fragment text",
            reason="document_invalid",
            field="uri",
        )

    decoded_segments: list[str] = []
    for raw_segment in uri.split("/"):
        if not raw_segment:
            raise MediaLocatorCodecError(
                "v0.4 project_relative URI cannot contain empty segments",
                reason="document_invalid",
                field="uri",
            )
        segment = _decode_canonical_component(raw_segment)
        if segment == "..":
            raise MediaLocatorCodecError(
                "v0.4 project_relative URI escapes the document directory",
                reason="relative_uri_escapes_document_directory",
                field="uri",
            )
        if segment == ".":
            raise MediaLocatorCodecError(
                "v0.4 project_relative URI cannot contain dot segments",
                reason="document_invalid",
                field="uri",
            )
        decoded_segments.append(segment)

    relative = "/".join(decoded_segments)
    combined = _join_directory(context.document_directory, relative)
    target = (
        _normalize_windows_drive(combined)
        if context.path_flavor is MediaPathFlavor.WINDOWS
        and _is_drive_absolute(combined)
        else (
            _normalize_windows_unc(combined)
            if context.path_flavor is MediaPathFlavor.WINDOWS
            and _is_unc(combined)
            else (
                _normalize_posix(combined)
                if context.path_flavor is MediaPathFlavor.POSIX
                else None
            )
        )
    )
    if target is None:
        raise MediaLocatorCodecError(
            "v0.4 project_relative URI cannot form a local target",
            reason="document_invalid",
            field="uri",
        )
    return target


def _decode_v04_absolute_local(uri: str) -> LocalSemanticMediaTarget:
    if "?" in uri or "#" in uri:
        raise MediaLocatorCodecError(
            "v0.4 absolute_local URI cannot contain query or fragment text",
            reason="document_invalid",
            field="uri",
        )
    if not uri.startswith("file://"):
        raise MediaLocatorCodecError(
            "v0.4 absolute_local URI must use the canonical file scheme",
            reason="document_invalid",
            field="uri",
        )
    body = uri[len("file://") :]
    if not body:
        raise MediaLocatorCodecError(
            "v0.4 absolute_local URI is missing its path",
            reason="document_invalid",
            field="uri",
        )
    if body.startswith("/"):
        authority = ""
        raw_path = body
    else:
        separator = body.find("/")
        if separator <= 0:
            raise MediaLocatorCodecError(
                "v0.4 UNC URI must contain an authority and path",
                reason="document_invalid",
                field="uri",
            )
        authority = body[:separator]
        raw_path = body[separator:]
    if authority:
        target = _decode_v04_unc_uri(authority, raw_path)
    else:
        target = _decode_v04_local_path(raw_path)
    try:
        canonical_uri = _encode_absolute_local(target)
    except UnicodeEncodeError as error:
        raise MediaLocatorCodecError(
            "v0.4 absolute_local URI cannot represent its target as UTF-8",
            reason="target_not_representable",
            field="uri",
        ) from error
    if canonical_uri != uri:
        raise MediaLocatorCodecError(
            "v0.4 absolute_local URI is not canonical",
            reason="document_invalid",
            field="uri",
        )
    return target


def _decode_v04_local_path(raw_path: str) -> LocalSemanticMediaTarget:
    if not raw_path.startswith("/") or raw_path.startswith("//"):
        raise MediaLocatorCodecError(
            "v0.4 local file URI has an invalid root",
            reason="document_invalid",
            field="uri",
        )
    if raw_path == "/":
        return _local_target_or_document_error(MediaPathFlavor.POSIX, "/")

    raw_segments = raw_path[1:].split("/")
    if raw_segments[-1] == "":
        if len(raw_segments) != 2 or not _is_drive_literal(raw_segments[0]):
            raise MediaLocatorCodecError(
                "v0.4 local file URI has a non-canonical trailing separator",
                reason="document_invalid",
                field="uri",
            )
        drive = _decode_drive_literal(raw_segments[0])
        return _local_target_or_document_error(MediaPathFlavor.WINDOWS, drive + "/")

    if _is_drive_literal(raw_segments[0]):
        drive = _decode_drive_literal(raw_segments[0])
        tail = tuple(
            _decode_canonical_component(segment) for segment in raw_segments[1:]
        )
        _reject_dot_or_empty_segments(tail)
        return _local_target_or_document_error(
            MediaPathFlavor.WINDOWS,
            drive + "/" + _encode_decoded_segments_for_path(tail),
        )

    segments = tuple(
        _decode_canonical_component(segment) for segment in raw_segments
    )
    _reject_dot_or_empty_segments(segments)
    return _local_target_or_document_error(
        MediaPathFlavor.POSIX,
        "/" + _encode_decoded_segments_for_path(segments),
    )


def _decode_v04_unc_uri(
    raw_authority: str, raw_path: str
) -> LocalSemanticMediaTarget:
    if not raw_path.startswith("/") or raw_path.startswith("//"):
        raise MediaLocatorCodecError(
            "v0.4 UNC URI has an invalid path root",
            reason="document_invalid",
            field="uri",
        )
    if not raw_path[1:] or raw_path.endswith("/"):
        raise MediaLocatorCodecError(
            "v0.4 UNC URI must contain a canonical share path",
            reason="document_invalid",
            field="uri",
        )
    server = _decode_canonical_component(raw_authority)
    if server in (".", ".."):
        raise MediaLocatorCodecError(
            "v0.4 UNC URI has an invalid server",
            reason="document_invalid",
            field="uri",
        )
    if _ascii_lower(server) == "localhost":
        raise MediaLocatorCodecError(
            "UNC server localhost is ambiguous in the canonical file URI",
            reason="target_not_representable",
            field="uri",
        )
    raw_segments = raw_path[1:].split("/")
    segments = tuple(
        _decode_canonical_component(segment) for segment in raw_segments
    )
    _reject_dot_or_empty_segments(segments)
    share, *tail = segments
    return _local_target_or_document_error(
        MediaPathFlavor.WINDOWS,
        "//" + server + "/" + _encode_decoded_segments_for_path(
            (share, *tail)
        ),
    )


def _decode_canonical_component(raw: str) -> str:
    decoded = _decode_uri_component(raw)
    if decoded is None or "\x00" in decoded:
        raise MediaLocatorCodecError(
            "v0.4 URI component is not valid UTF-8",
            reason="document_invalid",
            field="uri",
        )
    if "/" in decoded or "\\" in decoded:
        raise MediaLocatorCodecError(
            "v0.4 URI component contains an encoded separator",
            reason="document_invalid",
            field="uri",
        )
    try:
        canonical = _percent_encode(decoded)
    except UnicodeEncodeError as error:
        raise MediaLocatorCodecError(
            "v0.4 URI component cannot be represented as UTF-8",
            reason="document_invalid",
            field="uri",
        ) from error
    if canonical != raw:
        raise MediaLocatorCodecError(
            "v0.4 URI component is not canonical",
            reason="document_invalid",
            field="uri",
        )
    return decoded


def _is_drive_literal(value: str) -> bool:
    return (
        len(value) == 2
        and "A" <= value[0] <= "Z"
        and value[1] == ":"
    )


def _decode_drive_literal(value: str) -> str:
    if not _is_drive_literal(value):
        raise MediaLocatorCodecError(
            "v0.4 drive root must use an uppercase literal drive and colon",
            reason="document_invalid",
            field="uri",
        )
    return value


def _reject_dot_or_empty_segments(segments: tuple[str, ...]) -> None:
    if any(not segment for segment in segments):
        raise MediaLocatorCodecError(
            "v0.4 URI cannot contain empty path segments",
            reason="document_invalid",
            field="uri",
        )
    if any(segment in (".", "..") for segment in segments):
        raise MediaLocatorCodecError(
            "v0.4 URI cannot contain dot segments",
            reason="document_invalid",
            field="uri",
        )


def _encode_decoded_segments_for_path(segments: tuple[str, ...]) -> str:
    return "/".join(segments)


def _local_target_or_document_error(
    flavor: MediaPathFlavor, path: str
) -> LocalSemanticMediaTarget:
    try:
        return LocalSemanticMediaTarget(flavor, path)
    except _MediaTargetValidationError as error:
        raise MediaLocatorCodecError(
            "v0.4 URI does not form a canonical local target",
            reason="document_invalid",
            field="uri",
        ) from error


def _raw_absolute_kind(locator: str) -> str | None:
    if _is_drive_absolute(locator):
        return "windows_drive"
    if _is_unc(locator):
        return "windows_unc"
    if locator.startswith("/"):
        return "posix"
    return None


def _decode_raw_absolute(locator: str, kind: str) -> LocalSemanticMediaTarget | None:
    if kind == "windows_drive":
        return _normalize_windows_drive(locator)
    if kind == "windows_unc":
        return _normalize_windows_unc(locator)
    return _normalize_posix(locator)


def _decode_relative(
    locator: str, context: ProjectDocumentContext
) -> LocalSemanticMediaTarget | None:
    if context.path_flavor is MediaPathFlavor.WINDOWS:
        if locator.startswith("/") or "\x00" in locator:
            return None
        normalized_locator = locator.replace("\\", "/")
    else:
        if "\\" in locator or "\x00" in locator:
            return None
        normalized_locator = locator

    combined = _join_directory(context.document_directory, normalized_locator)
    if context.path_flavor is MediaPathFlavor.WINDOWS:
        if _is_drive_absolute(combined):
            return _normalize_windows_drive(combined)
        return _normalize_windows_unc(combined) if _is_unc(combined) else None
    return _normalize_posix(combined)


def _decode_file_uri(locator: str, scheme: str) -> LocalSemanticMediaTarget | None:
    body = locator[len(scheme) + 1 :]
    if not body.startswith("//") or "?" in body or "#" in body:
        return None
    try:
        parts = urlsplit(locator)
    except ValueError:
        return None

    authority = _decode_uri_component(parts.netloc)
    path = _decode_uri_component(parts.path)
    if authority is None or path is None:
        return None
    if "\x00" in authority or "\x00" in path:
        return None

    if _ascii_lower(authority) == "localhost" or authority == "":
        if not path.startswith("/") or path.startswith("//"):
            return None
        drive_path = path[1:]
        if _is_drive_absolute(drive_path):
            return _normalize_windows_drive(drive_path)
        if _is_drive_relative(drive_path):
            return None
        return _normalize_posix(path)

    if not path.startswith("/") or "/" in authority or "\\" in authority:
        return None
    return _normalize_windows_unc("//" + authority + path)


def _decode_uri_component(value: str) -> str | None:
    if not _valid_percent_triplets(value):
        return None
    try:
        return unquote_to_bytes(value).decode("utf-8", errors="strict")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return None


def _valid_percent_triplets(value: str) -> bool:
    index = 0
    while index < len(value):
        if value[index] == "%":
            if (
                index + 2 >= len(value)
                or _hex_value(value[index + 1]) is None
                or _hex_value(value[index + 2]) is None
            ):
                return False
            index += 3
        else:
            index += 1
    return True


def _hex_value(value: str) -> int | None:
    if "0" <= value <= "9":
        return ord(value) - ord("0")
    if "A" <= value <= "F":
        return ord(value) - ord("A") + 10
    if "a" <= value <= "f":
        return ord(value) - ord("a") + 10
    return None


def _uri_scheme(locator: str) -> str | None:
    if not locator or not _is_ascii_alpha(locator[0]):
        return None
    index = 1
    while index < len(locator):
        value = locator[index]
        if value == ":":
            return locator[:index]
        if not (_is_ascii_alpha(value) or _is_ascii_digit(value) or value in "+-."):
            return None
        index += 1
    return None


def _is_drive_absolute(value: str) -> bool:
    return (
        len(value) >= 3
        and _is_ascii_alpha(value[0])
        and value[1] == ":"
        and value[2] in "/\\"
    )


def _is_drive_relative(value: str) -> bool:
    return (
        len(value) >= 2
        and _is_ascii_alpha(value[0])
        and value[1] == ":"
        and not _is_drive_absolute(value)
    )


def _is_unc(value: str) -> bool:
    return value.startswith("//") or value.startswith("\\\\")


def _normalize_windows_drive(value: str) -> LocalSemanticMediaTarget | None:
    if not _is_drive_absolute(value):
        return None
    normalized = value.replace("\\", "/")
    drive = _ascii_upper(normalized[0]) + ":/"
    tail = normalized[3:]
    segments = _resolve_segments(tail.split("/"), root_depth=0)
    if segments is None:
        return None
    path = drive + "/".join(segments)
    return _local_target(MediaPathFlavor.WINDOWS, path)


def _normalize_windows_unc(value: str) -> LocalSemanticMediaTarget | None:
    if not _is_unc(value):
        return None
    normalized = value.replace("\\", "/")
    if normalized.startswith("///"):
        return None
    raw_segments = normalized[2:].split("/")
    if len(raw_segments) < 2:
        return None
    server, share = raw_segments[0], raw_segments[1]
    if not server or not share or server in (".", "..") or share in (".", ".."):
        return None
    tail = _resolve_segments(raw_segments[2:], root_depth=0)
    if tail is None:
        return None
    path_segments = [server, share, *tail]
    path = "//" + "/".join(path_segments)
    return _local_target(MediaPathFlavor.WINDOWS, path)


def _normalize_posix(value: str) -> LocalSemanticMediaTarget | None:
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return None
    segments = _resolve_segments(value[1:].split("/"), root_depth=0)
    if segments is None:
        return None
    path = "/" if not segments else "/" + "/".join(segments)
    return _local_target(MediaPathFlavor.POSIX, path)


def _resolve_segments(segments: list[str], *, root_depth: int) -> list[str] | None:
    resolved: list[str] = []
    for segment in segments:
        if not segment or segment == ".":
            continue
        if "\x00" in segment:
            return None
        if segment == "..":
            if len(resolved) <= root_depth:
                return None
            resolved.pop()
            continue
        resolved.append(segment)
    return resolved


def _local_target(
    flavor: MediaPathFlavor, path: str
) -> LocalSemanticMediaTarget | None:
    try:
        return LocalSemanticMediaTarget(flavor, path)
    except _MediaTargetValidationError:
        return None


def _absolute_path_flavor(path: str) -> MediaPathFlavor | None:
    if _is_drive_absolute(path) or _is_unc(path):
        return MediaPathFlavor.WINDOWS
    if path.startswith("/"):
        return MediaPathFlavor.POSIX
    return None


def _document_directory(flavor: MediaPathFlavor, path: str) -> str:
    separator = path.rfind("/")
    if flavor is MediaPathFlavor.POSIX:
        return "/" if separator <= 0 else path[:separator]

    if path[1] == ":":
        return path[:3] if separator <= 2 else path[:separator]

    share_end = path.find("/", path.find("/", 2) + 1)
    if share_end < 0:
        return path
    return path[:separator]


def _join_directory(directory: str, relative: str) -> str:
    if not relative:
        return directory
    if directory.endswith("/"):
        return directory + relative
    return directory + "/" + relative


def _is_ascii_alpha(value: str) -> bool:
    return ("A" <= value <= "Z") or ("a" <= value <= "z")


def _is_ascii_digit(value: str) -> bool:
    return "0" <= value <= "9"


def _ascii_lower(value: str) -> str:
    return "".join(
        chr(ord(character) + (ord("a") - ord("A")))
        if "A" <= character <= "Z"
        else character
        for character in value
    )


def _ascii_upper(value: str) -> str:
    return "".join(
        chr(ord(character) - (ord("a") - ord("A")))
        if "a" <= character <= "z"
        else character
        for character in value
    )
