"""Complete-Project impact projection for a Media Bin deletion.

Deleting a bin never deletes media, Asset identity, Clip or Timeline content.
The Core owner promotes the bin's direct children and its directly contained
Assets to the parent bin (unclassified at the root), so the only thing a
confirmation must explain is *where* those members go. This module answers that
against the complete current Project; it performs no media I/O and owns no
organization or transaction state.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import MediaBin, Project, media_bin_subtree_ids

__all__ = (
    "MediaBinDeletionCheck",
    "MediaBinDeletionImpact",
    "MediaBinDeletionReasonCode",
    "evaluate_media_bin_deletion",
)


class MediaBinDeletionReasonCode(str, Enum):
    """Stable, user-facing admission reasons for one bin deletion."""

    BIN_NOT_FOUND = "media_bin_not_found"


@dataclass(frozen=True, slots=True)
class MediaBinDeletionImpact:
    """What the user must know before confirming one bin deletion.

    ``member_asset_ids`` are the Assets this deletion re-homes (the bin's direct
    members). Assets inside child bins stay in those bins; they are counted
    separately so the sentence can say "the child bins move up with their
    contents" without pretending those Assets change owner.
    """

    bin_id: str
    bin_name: str
    parent_id: str | None
    parent_name: str | None
    child_bin_ids: tuple[str, ...]
    child_bin_names: tuple[str, ...]
    member_asset_ids: tuple[str, ...]
    descendant_asset_count: int

    def __post_init__(self) -> None:
        for name in ("bin_id", "bin_name"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.parent_id is not None:
            if not isinstance(self.parent_id, str) or not self.parent_id.strip():
                raise ValueError("parent_id must be a non-empty string or None")
        if self.parent_name is not None and not isinstance(
            self.parent_name, str
        ):
            raise TypeError("parent_name must be a string or None")
        for name in ("child_bin_ids", "child_bin_names", "member_asset_ids"):
            values = getattr(self, name)
            if not isinstance(values, tuple) or any(
                not isinstance(value, str) for value in values
            ):
                raise TypeError(f"{name} must be a tuple of strings")
        if not isinstance(self.descendant_asset_count, int) or isinstance(
            self.descendant_asset_count, bool
        ):
            raise TypeError("descendant_asset_count must be an integer")
        if self.descendant_asset_count < 0:
            raise ValueError("descendant_asset_count must not be negative")

    @property
    def is_empty(self) -> bool:
        """Whether the bin holds no child bin and no directly contained Asset."""

        return not self.child_bin_ids and not self.member_asset_ids


@dataclass(frozen=True, slots=True)
class MediaBinDeletionCheck:
    """Immutable, complete-Project deletion projection for one bin."""

    bin_id: str
    accepted: bool
    impact: MediaBinDeletionImpact | None = None
    reason_codes: tuple[MediaBinDeletionReasonCode, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.bin_id, str) or not self.bin_id.strip():
            raise ValueError("bin_id must be a non-empty string")
        if not isinstance(self.accepted, bool):
            raise TypeError("accepted must be a boolean")
        codes = tuple(self.reason_codes)
        if any(
            not isinstance(code, MediaBinDeletionReasonCode) for code in codes
        ):
            raise TypeError(
                "reason_codes must contain MediaBinDeletionReasonCode values"
            )
        if self.accepted and codes:
            raise ValueError("accepted checks cannot carry rejection reasons")
        if not self.accepted and not codes:
            raise ValueError("rejected checks must carry a reason")
        if self.accepted and self.impact is None:
            raise ValueError("accepted checks must carry an impact projection")
        if self.impact is not None and not isinstance(
            self.impact, MediaBinDeletionImpact
        ):
            raise TypeError("impact must be a MediaBinDeletionImpact or None")


def evaluate_media_bin_deletion(
    project: Project,
    *,
    bin_id: str,
) -> MediaBinDeletionCheck:
    """Project the exact impact of deleting one bin from the current Project."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(bin_id, str) or not bin_id.strip():
        raise ValueError("bin_id must be a non-empty string")
    target = project.find_media_bin(bin_id)
    if target is None:
        return MediaBinDeletionCheck(
            bin_id,
            accepted=False,
            reason_codes=(MediaBinDeletionReasonCode.BIN_NOT_FOUND,),
        )
    subtree = media_bin_subtree_ids(project.media_bins, target.id)
    child_bins = _child_bins(project.media_bins, target.id)
    member_asset_ids = tuple(
        asset.id for asset in project.assets if asset.media_bin_id == target.id
    )
    descendant_asset_count = sum(
        1
        for asset in project.assets
        if asset.media_bin_id in subtree and asset.media_bin_id != target.id
    )
    parent = (
        None
        if target.parent_id is None
        else project.find_media_bin(target.parent_id)
    )
    return MediaBinDeletionCheck(
        bin_id,
        accepted=True,
        impact=MediaBinDeletionImpact(
            bin_id=target.id,
            bin_name=target.name,
            parent_id=target.parent_id,
            parent_name=None if parent is None else parent.name,
            child_bin_ids=tuple(value.id for value in child_bins),
            child_bin_names=tuple(value.name for value in child_bins),
            member_asset_ids=member_asset_ids,
            descendant_asset_count=descendant_asset_count,
        ),
    )


def _child_bins(
    bins: tuple[MediaBin, ...],
    bin_id: str,
) -> tuple[MediaBin, ...]:
    return tuple(value for value in bins if value.parent_id == bin_id)
