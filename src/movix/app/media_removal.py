"""Pure reference projection for the Media Asset removal product command.

Removal itself stays with the Core ``Project.remove_asset`` invariant and the
single ``ProjectSession`` transaction. This module only answers, against the
complete current Project, whether one Asset is still referenced and by which
persistent objects, so the composition root can explain the impact before the
user confirms. It performs no media I/O and owns no reference or transaction
state.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import Project, Time
from movix.core._clip import AudioElement, VideoElement


class MediaAssetRemovalReasonCode(str, Enum):
    """Stable, user-facing admission reasons for one Asset removal attempt."""

    ASSET_NOT_FOUND = "asset_not_found"
    ASSET_REFERENCED = "asset_referenced"


@dataclass(frozen=True, slots=True)
class MediaAssetRemovalReference:
    """One persistent object that still references the selected Asset."""

    clip_id: str
    track_id: str
    track_name: str
    stream_id: str
    timeline_start: Time

    def __post_init__(self) -> None:
        for name in ("clip_id", "track_id", "stream_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if not isinstance(self.track_name, str):
            raise TypeError("track_name must be a string")
        if not isinstance(self.timeline_start, Time):
            raise TypeError("timeline_start must be a Time")


@dataclass(frozen=True, slots=True)
class MediaAssetRemovalCheck:
    """Immutable, complete-Project reference projection for one Asset."""

    asset_id: str
    asset_name: str
    accepted: bool
    reason_codes: tuple[MediaAssetRemovalReasonCode, ...] = ()
    references: tuple[MediaAssetRemovalReference, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id.strip():
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.asset_name, str):
            raise TypeError("asset_name must be a string")
        if not isinstance(self.accepted, bool):
            raise TypeError("accepted must be a boolean")
        codes = tuple(self.reason_codes)
        if any(
            not isinstance(code, MediaAssetRemovalReasonCode) for code in codes
        ):
            raise TypeError(
                "reason_codes must contain MediaAssetRemovalReasonCode values"
            )
        if self.accepted and codes:
            raise ValueError("accepted checks cannot carry rejection reasons")
        if not self.accepted and not codes:
            raise ValueError("rejected checks must carry a reason")
        references = tuple(self.references)
        if any(
            not isinstance(reference, MediaAssetRemovalReference)
            for reference in references
        ):
            raise TypeError(
                "references must contain MediaAssetRemovalReference values"
            )
        if len({reference.clip_id for reference in references}) != len(
            references
        ):
            raise ValueError("references must contain unique Clip ids")
        object.__setattr__(self, "reason_codes", codes)
        object.__setattr__(self, "references", references)


def evaluate_media_asset_removal(
    project: Project,
    *,
    asset_id: str,
) -> MediaAssetRemovalCheck:
    """Return the reference projection for one Asset in the current Project.

    The scan covers every Track of the complete Project, not just the visible
    Timeline area or the current Media Panel selection. The Core owner still
    re-validates the same invariant when the transaction is applied.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(asset_id, str) or not asset_id.strip():
        raise ValueError("asset_id must be a non-empty string")

    asset = next(
        (value for value in project.assets if value.id == asset_id),
        None,
    )
    if asset is None:
        return MediaAssetRemovalCheck(
            asset_id=asset_id,
            asset_name="",
            accepted=False,
            reason_codes=(MediaAssetRemovalReasonCode.ASSET_NOT_FOUND,),
        )

    references: list[MediaAssetRemovalReference] = []
    for track in project.timeline.tracks:
        for item in track.items:
            element = next(
                (
                    value
                    for value in item.elements
                    if isinstance(value, (VideoElement, AudioElement))
                    and value.asset_id == asset.id
                ),
                None,
            )
            if element is not None:
                references.append(
                    MediaAssetRemovalReference(
                        clip_id=item.id,
                        track_id=track.id,
                        track_name=track.name,
                        stream_id=element.stream_id,
                        timeline_start=item.timeline_range.start,
                    )
                )
    if references:
        return MediaAssetRemovalCheck(
            asset_id=asset.id,
            asset_name=asset.name,
            accepted=False,
            reason_codes=(MediaAssetRemovalReasonCode.ASSET_REFERENCED,),
            references=tuple(references),
        )
    return MediaAssetRemovalCheck(
        asset_id=asset.id,
        asset_name=asset.name,
        accepted=True,
    )


__all__ = [
    "MediaAssetRemovalCheck",
    "MediaAssetRemovalReasonCode",
    "MediaAssetRemovalReference",
    "evaluate_media_asset_removal",
]
