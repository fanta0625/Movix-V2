"""Persistent media organization: controlled hierarchy bins and user metadata.

Owner: ``movix.core``. This module owns the two persistent facts the Media Panel
needs to let a user *organize* an imported Asset without touching its media
identity:

* :class:`MediaBin` - one node of the Project-owned controlled hierarchy. Bins
  are project organization, never a disk directory: moving an Asset between bins
  never moves or copies a file and never changes an Asset/Stream/binding
  identity.
* :class:`AssetUserMetadata` - the closed set of low-risk user overrides
  (``display_name``, ``notes``, ``tags``). The original media facts stay in
  ``Asset.name``, the probed Streams and the observation metadata, so a cleared
  override always shows the imported value again.

Relationship model
------------------
An Asset belongs to **at most one** bin (folder semantics, ``Asset.media_bin_id``
is ``None`` for unclassified). A many-to-many tag database is deliberately not
introduced: ``tags`` above are presentation-level labels owned by the Asset, not
a second persistent organization graph.

Ordering
--------
Sibling order is the order of ``Project.media_bins`` (creation / first
appearance). This increment has no manual bin reordering; the order is stable
and saved with the document.

Hierarchy limits
----------------
``MEDIA_BIN_MAX_DEPTH`` bounds the tree (the maximum number of nesting levels,
counting the root bin) so a corrupt or adversarial document cannot create an
unbounded chain. Sibling names are unique case-insensitively so
navigation is unambiguous; the same name may exist under different parents.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ._types import EntityId
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode

__all__ = (
    "ASSET_METADATA_DISPLAY_NAME_MAX_LENGTH",
    "ASSET_METADATA_NOTES_MAX_LENGTH",
    "ASSET_METADATA_TAG_MAX_LENGTH",
    "ASSET_METADATA_TAG_MAX_COUNT",
    "AssetUserMetadata",
    "MEDIA_BIN_MAX_DEPTH",
    "MEDIA_BIN_NAME_MAX_LENGTH",
    "MediaBin",
    "media_bin_path",
    "media_bin_path_label",
    "media_bin_subtree_ids",
    "normalize_asset_tags",
    "validate_media_bins",
)

MEDIA_BIN_NAME_MAX_LENGTH = 100
MEDIA_BIN_MAX_DEPTH = 8
ASSET_METADATA_DISPLAY_NAME_MAX_LENGTH = 200
ASSET_METADATA_NOTES_MAX_LENGTH = 4_000
ASSET_METADATA_TAG_MAX_LENGTH = 64
ASSET_METADATA_TAG_MAX_COUNT = 32

_CONTROL_CHARACTERS = frozenset(
    chr(code) for code in (*range(0x00, 0x20), 0x7F)
)


def _require_text(
    value: object,
    *,
    field_name: str,
    max_length: int,
    code: ErrorCode,
    entity_id: EntityId | None = None,
    path: str | None = None,
) -> str:
    if not isinstance(value, str):
        raise CoreError(
            code,
            f"{field_name} must be a string",
            entity_id=entity_id,
            path=path,
            details={"reason": f"{field_name}_invalid", "value": repr(value)},
        )
    cleaned = value.strip()
    if not cleaned:
        raise CoreError(
            code,
            f"{field_name} must not be empty",
            entity_id=entity_id,
            path=path,
            details={"reason": f"{field_name}_empty"},
        )
    if len(cleaned) > max_length:
        raise CoreError(
            code,
            f"{field_name} is too long",
            entity_id=entity_id,
            path=path,
            details={
                "reason": f"{field_name}_too_long",
                "max_length": max_length,
                "length": len(cleaned),
            },
        )
    if any(character in _CONTROL_CHARACTERS for character in cleaned):
        raise CoreError(
            code,
            f"{field_name} must not contain control characters",
            entity_id=entity_id,
            path=path,
            details={"reason": f"{field_name}_control_character"},
        )
    return cleaned


@dataclass(frozen=True, slots=True)
class MediaBin:
    """One node of the Project-owned controlled media-bin hierarchy."""

    id: EntityId
    name: str
    parent_id: EntityId | None = None

    def __init__(
        self,
        id: EntityId,
        name: str,
        parent_id: EntityId | None = None,
    ) -> None:
        bin_id = validate_entity_id(id)
        cleaned = _require_text(
            name,
            field_name="media_bin_name",
            max_length=MEDIA_BIN_NAME_MAX_LENGTH,
            code=ErrorCode.INVALID_MEDIA_BIN,
            entity_id=bin_id,
            path=f"media_bins.{bin_id}.name",
        )
        resolved_parent: EntityId | None = None
        if parent_id is not None:
            resolved_parent = validate_entity_id(parent_id)
            if resolved_parent == bin_id:
                raise CoreError(
                    ErrorCode.INVALID_MEDIA_BIN,
                    "A media bin cannot be its own parent",
                    entity_id=bin_id,
                    path=f"media_bins.{bin_id}.parent_id",
                    details={"reason": "media_bin_cycle"},
                )
        object.__setattr__(self, "id", bin_id)
        object.__setattr__(self, "name", cleaned)
        object.__setattr__(self, "parent_id", resolved_parent)


def normalize_asset_tags(tags: Sequence[str]) -> tuple[str, ...]:
    """Return the canonical tag tuple for one user override.

    Tags are trimmed, must be short single-line labels, and are de-duplicated
    case-insensitively while keeping the first spelling the user typed. Order is
    the user's order, so a re-opened Project shows the same sequence.
    """

    if isinstance(tags, str) or not isinstance(tags, Sequence):
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "Asset tags must be a sequence of strings",
            path="user_metadata.tags",
            details={"reason": "asset_tags_invalid"},
        )
    normalized: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        cleaned = _require_text(
            tag,
            field_name="asset_tag",
            max_length=ASSET_METADATA_TAG_MAX_LENGTH,
            code=ErrorCode.INVALID_ASSET,
            path="user_metadata.tags",
        )
        if "," in cleaned:
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "An Asset tag must not contain a comma",
                path="user_metadata.tags",
                details={"reason": "asset_tag_separator", "tag": cleaned},
            )
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(cleaned)
    if len(normalized) > ASSET_METADATA_TAG_MAX_COUNT:
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "An Asset has too many tags",
            path="user_metadata.tags",
            details={
                "reason": "asset_tags_too_many",
                "max_count": ASSET_METADATA_TAG_MAX_COUNT,
                "count": len(normalized),
            },
        )
    return tuple(normalized)


@dataclass(frozen=True, slots=True)
class AssetUserMetadata:
    """Low-risk user overrides of one Asset; empty means "no override".

    ``None`` for ``display_name``/``notes`` means "show the original fact" so a
    cleared override is not the same as an empty string. ``tags`` has no original
    counterpart, so an empty tuple is simply "no tags".
    """

    display_name: str | None = None
    notes: str | None = None
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.display_name is not None:
            object.__setattr__(
                self,
                "display_name",
                _require_text(
                    self.display_name,
                    field_name="display_name",
                    max_length=ASSET_METADATA_DISPLAY_NAME_MAX_LENGTH,
                    code=ErrorCode.INVALID_ASSET,
                    path="user_metadata.display_name",
                ),
            )
        if self.notes is not None:
            if not isinstance(self.notes, str):
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Asset notes must be a string or None",
                    path="user_metadata.notes",
                    details={"reason": "asset_notes_invalid"},
                )
            if any(
                character in _CONTROL_CHARACTERS
                and character not in {"\n", "\t"}
                for character in self.notes
            ):
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Asset notes must not contain control characters",
                    path="user_metadata.notes",
                    details={"reason": "asset_notes_control_character"},
                )
            cleaned_notes = self.notes.strip()
            if not cleaned_notes:
                cleaned_notes = None
            elif len(cleaned_notes) > ASSET_METADATA_NOTES_MAX_LENGTH:
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Asset notes are too long",
                    path="user_metadata.notes",
                    details={
                        "reason": "asset_notes_too_long",
                        "max_length": ASSET_METADATA_NOTES_MAX_LENGTH,
                    },
                )
            object.__setattr__(self, "notes", cleaned_notes)
        object.__setattr__(
            self,
            "tags",
            normalize_asset_tags(tuple(self.tags)),
        )

    @property
    def is_empty(self) -> bool:
        """Whether this value carries no user override at all."""

        return (
            self.display_name is None
            and self.notes is None
            and not self.tags
        )

    def display_name_for(self, original: str) -> str:
        """The name a consumer must show for one Asset's original name."""

        return original if self.display_name is None else self.display_name


def validate_media_bins(bins: Sequence[MediaBin]) -> tuple[MediaBin, ...]:
    """Validate the complete bin collection or raise a typed ``CoreError``.

    Enforced invariants: unique identity, resolvable parents, no cycles, the
    depth bound and case-insensitive unique sibling names.
    """

    try:
        values = tuple(bins)
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_MEDIA_BIN,
            "media_bins must be a sequence",
            path="media_bins",
            details={"reason": "media_bins_invalid"},
        ) from error
    by_id: dict[EntityId, MediaBin] = {}
    for value in values:
        if not isinstance(value, MediaBin):
            raise CoreError(
                ErrorCode.INVALID_MEDIA_BIN,
                "media_bins must contain MediaBin values",
                path="media_bins",
                details={"reason": "media_bins_invalid"},
            )
        if value.id in by_id:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Media bin IDs must be unique",
                entity_id=value.id,
                path=f"media_bins.{value.id}",
            )
        by_id[value.id] = value
    for value in values:
        parent_id = value.parent_id
        if parent_id is not None and parent_id not in by_id:
            raise CoreError(
                ErrorCode.INVALID_MEDIA_BIN,
                "A media bin parent must exist in the Project",
                entity_id=value.id,
                path=f"media_bins.{value.id}.parent_id",
                details={"reason": "media_bin_parent_missing"},
            )
        depth = 1
        current = value
        visited: set[EntityId] = set()
        while current.parent_id is not None:
            if current.id in visited:
                raise CoreError(
                    ErrorCode.INVALID_MEDIA_BIN,
                    "A media bin hierarchy must not contain a cycle",
                    entity_id=value.id,
                    path=f"media_bins.{value.id}.parent_id",
                    details={"reason": "media_bin_cycle"},
                )
            visited.add(current.id)
            parent = by_id[current.parent_id]
            depth += 1
            if depth > MEDIA_BIN_MAX_DEPTH:
                raise CoreError(
                    ErrorCode.INVALID_MEDIA_BIN,
                    "A media bin hierarchy is too deep",
                    entity_id=value.id,
                    path=f"media_bins.{value.id}.parent_id",
                    details={
                        "reason": "media_bin_depth_exceeded",
                        "max_depth": MEDIA_BIN_MAX_DEPTH,
                    },
                )
            current = parent
    sibling_names: set[tuple[EntityId | None, str]] = set()
    for value in values:
        key = (
            value.parent_id,
            value.name.casefold(),
        )
        if key in sibling_names:
            raise CoreError(
                ErrorCode.INVALID_MEDIA_BIN,
                "Sibling media bins must have distinct names",
                entity_id=value.id,
                path=f"media_bins.{value.id}.name",
                details={"reason": "media_bin_name_duplicate"},
            )
        sibling_names.add(key)
    return values


def media_bin_path(
    bins: Sequence[MediaBin],
    bin_id: EntityId,
) -> tuple[MediaBin, ...]:
    """Return the root-first path of one bin, or an empty tuple if unknown."""

    by_id = {value.id: value for value in bins}
    requested = bin_id
    path: list[MediaBin] = []
    seen: set[EntityId] = set()
    while requested is not None:
        value = by_id.get(requested)
        if value is None or value.id in seen:
            return ()
        seen.add(value.id)
        path.append(value)
        requested = value.parent_id
    return tuple(reversed(path))


def media_bin_path_label(
    bins: Sequence[MediaBin],
    bin_id: EntityId,
    *,
    separator: str = " / ",
) -> str:
    """Stable, user-facing path label of one bin (empty when unknown)."""

    return separator.join(value.name for value in media_bin_path(bins, bin_id))


def media_bin_subtree_ids(
    bins: Sequence[MediaBin],
    bin_id: EntityId,
) -> frozenset[EntityId]:
    """The bin itself plus every descendant bin identity."""

    members: set[EntityId] = {bin_id}
    changed = True
    while changed:
        changed = False
        for value in bins:
            if value.parent_id in members and value.id not in members:
                members.add(value.id)
                changed = True
    return frozenset(members)
