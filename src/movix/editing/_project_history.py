from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import TypeAlias, TypeVar

from movix.core import Asset, EntityId
from movix.core._project import Project, Sequence as ProjectSequence
from movix.core._project_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.core._timeline import Timeline
from movix.core._validation import validate_entity_id

from ._snapshots import FrozenJSONDict, freeze_json
from .project_history import ProjectMutationOrigin


_T = TypeVar("_T")


def _require_non_negative_int(value: object, *, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-bool non-negative integer")
    return value


def _require_string(value: object, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string")
    return value


def _require_ordered_sequence(
    value: Sequence[_T],
    *,
    field_name: str,
) -> tuple[_T, ...]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        raise TypeError(f"{field_name} must be an ordered non-string Sequence")
    return tuple(value)


def _validate_finite_error_details(value: object, *, path: str) -> None:
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError(f"{path} must contain only finite numbers")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_finite_error_details(item, path=f"{path}[{index}]")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _validate_finite_error_details(item, path=f"{path}.{key!s}")


@dataclass(frozen=True, slots=True)
class TimelineChange:
    """One whole-graph replacement for the composite Timeline model.

    The composite operations (Append/Place/Insert/Overwrite/Detach/Move) build a
    complete candidate Timeline and return it; this change stores the exact
    before/after graph and the Sequence-owned ``main_media_track_id`` so Undo
    and Redo restore identity, element order and precise time value for value.
    It is the composite counterpart of the v0.4 ``TimelineGraphChange`` family
    inside the same history engine, not a second history owner.
    """

    sequence_id: EntityId
    before_timeline: Timeline
    after_timeline: Timeline
    before_main_media_track_id: EntityId | None = None
    after_main_media_track_id: EntityId | None = None
    before_main_caption_track_id: EntityId | None = None
    after_main_caption_track_id: EntityId | None = None

    def __post_init__(self) -> None:
        sequence_id = validate_entity_id(self.sequence_id)
        if not isinstance(self.before_timeline, Timeline) or not isinstance(
            self.after_timeline, Timeline
        ):
            raise TypeError(
                "TimelineChange states must be Timeline values"
            )
        if self.before_timeline.id != self.after_timeline.id:
            raise ValueError("TimelineChange must keep the Timeline identity")
        before_main = self.before_main_media_track_id
        after_main = self.after_main_media_track_id
        if before_main is not None:
            before_main = validate_entity_id(before_main)
        if after_main is not None:
            after_main = validate_entity_id(after_main)
        before_caption = self.before_main_caption_track_id
        after_caption = self.after_main_caption_track_id
        if before_caption is not None:
            before_caption = validate_entity_id(before_caption)
        if after_caption is not None:
            after_caption = validate_entity_id(after_caption)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "before_main_media_track_id", before_main)
        object.__setattr__(self, "after_main_media_track_id", after_main)
        object.__setattr__(
            self, "before_main_caption_track_id", before_caption
        )
        object.__setattr__(
            self, "after_main_caption_track_id", after_caption
        )

    @property
    def timeline_id(self) -> EntityId:
        return self.before_timeline.id

    @property
    def is_no_op(self) -> bool:
        return (
            self.before_timeline == self.after_timeline
            and self.before_main_media_track_id
            == self.after_main_media_track_id
            and self.before_main_caption_track_id
            == self.after_main_caption_track_id
        )

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("composite_timeline", self.timeline_id)


@dataclass(frozen=True, slots=True)
class SequenceChange:
    """One whole-Sequence replacement for program settings and/or markers.

    ``TimelineChange`` owns the graph and the main Media Track identity;
    this change owns the rest of the Sequence (markers, ``program_settings``) so
    those edits need no compatibility field and no second Sequence writer.
    """

    sequence_id: EntityId
    before: ProjectSequence
    after: ProjectSequence

    def __post_init__(self) -> None:
        sequence_id = validate_entity_id(self.sequence_id)
        if not isinstance(self.before, ProjectSequence) or not isinstance(
            self.after, ProjectSequence
        ):
            raise TypeError(
                "SequenceChange states must be Sequence values"
            )
        if self.before.id != self.after.id:
            raise ValueError("SequenceChange must keep the Sequence identity")
        if self.before.timeline_id != self.after.timeline_id:
            raise ValueError("SequenceChange must keep the Timeline identity")
        object.__setattr__(self, "sequence_id", sequence_id)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("composite_sequence", self.sequence_id)


@dataclass(frozen=True, slots=True, init=False)
class AssetCollectionChange:
    project_id: EntityId
    before: tuple[Asset, ...]
    after: tuple[Asset, ...]

    def __init__(
        self,
        *,
        project_id: EntityId,
        before: Sequence[Asset],
        after: Sequence[Asset],
    ) -> None:
        resolved_project_id = validate_entity_id(project_id)
        before_values = _require_ordered_sequence(before, field_name="before")
        after_values = _require_ordered_sequence(after, field_name="after")
        for side_name, assets in (("before", before_values), ("after", after_values)):
            if any(type(asset) is not Asset for asset in assets):
                raise TypeError(f"{side_name} must contain exact Asset values")
            asset_ids = [asset.id for asset in assets]
            if len(asset_ids) != len(set(asset_ids)):
                raise ValueError(f"{side_name} Asset IDs must be unique")
        object.__setattr__(self, "project_id", resolved_project_id)
        object.__setattr__(self, "before", before_values)
        object.__setattr__(self, "after", after_values)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("assets", self.project_id)


@dataclass(frozen=True, slots=True, init=False)
class AnimationResourceCollectionChange:
    """The Project-owned animation resource set before/after one edit."""

    project_id: EntityId
    before: tuple[object, ...]
    after: tuple[object, ...]

    def __init__(
        self,
        *,
        project_id: EntityId,
        before: Sequence[object],
        after: Sequence[object],
    ) -> None:
        from movix.core import AnimationResource

        resolved_project_id = validate_entity_id(project_id)
        before_values = _require_ordered_sequence(before, field_name="before")
        after_values = _require_ordered_sequence(after, field_name="after")
        for side_name, resources in (
            ("before", before_values),
            ("after", after_values),
        ):
            if any(
                not isinstance(resource, AnimationResource)
                for resource in resources
            ):
                raise TypeError(
                    f"{side_name} must contain AnimationResource values"
                )
            resource_ids = [resource.id for resource in resources]
            if len(resource_ids) != len(set(resource_ids)):
                raise ValueError(
                    f"{side_name} animation resource IDs must be unique"
                )
        object.__setattr__(self, "project_id", resolved_project_id)
        object.__setattr__(self, "before", before_values)
        object.__setattr__(self, "after", after_values)

    @property
    def is_no_op(self) -> bool:
        return self.before == self.after

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("animation_resources", self.project_id)


class MediaOrganizationChange:
    """The Project-owned media bins and the Asset set before/after one edit.

    Creating, renaming, re-parenting or deleting a bin changes the bin
    collection; deleting a non-empty bin also re-parents its child bins and
    moves its Assets in the same commit. Both collections therefore live in one
    change so undo/redo restores a valid Project in a single step instead of
    exposing an Asset that references a bin which does not exist yet.
    """

    project_id: EntityId
    before_bins: tuple[object, ...]
    after_bins: tuple[object, ...]
    before_assets: tuple[Asset, ...]
    after_assets: tuple[Asset, ...]

    def __init__(
        self,
        *,
        project_id: EntityId,
        before_bins: Sequence[object],
        after_bins: Sequence[object],
        before_assets: Sequence[Asset],
        after_assets: Sequence[Asset],
    ) -> None:
        from movix.core import MediaBin

        resolved_project_id = validate_entity_id(project_id)
        bin_sides = (
            ("before_bins", before_bins),
            ("after_bins", after_bins),
        )
        for side_name, bins in bin_sides:
            values = _require_ordered_sequence(bins, field_name=side_name)
            if any(not isinstance(value, MediaBin) for value in values):
                raise TypeError(f"{side_name} must contain MediaBin values")
            bin_ids = [value.id for value in values]
            if len(bin_ids) != len(set(bin_ids)):
                raise ValueError(f"{side_name} bin IDs must be unique")
        for side_name, assets in (
            ("before_assets", before_assets),
            ("after_assets", after_assets),
        ):
            values = _require_ordered_sequence(assets, field_name=side_name)
            if any(type(asset) is not Asset for asset in values):
                raise TypeError(
                    f"{side_name} must contain exact Asset values"
                )
            asset_ids = [asset.id for asset in values]
            if len(asset_ids) != len(set(asset_ids)):
                raise ValueError(f"{side_name} Asset IDs must be unique")
        object.__setattr__(self, "project_id", resolved_project_id)
        object.__setattr__(
            self, "before_bins", _require_ordered_sequence(
                before_bins, field_name="before_bins"
            )
        )
        object.__setattr__(
            self, "after_bins", _require_ordered_sequence(
                after_bins, field_name="after_bins"
            )
        )
        object.__setattr__(
            self, "before_assets", _require_ordered_sequence(
                before_assets, field_name="before_assets"
            )
        )
        object.__setattr__(
            self, "after_assets", _require_ordered_sequence(
                after_assets, field_name="after_assets"
            )
        )

    @property
    def is_no_op(self) -> bool:
        return (
            self.before_bins == self.after_bins
            and self.before_assets == self.after_assets
        )

    @property
    def canonical_target(self) -> tuple[str, EntityId]:
        return ("media_organization", self.project_id)


ProjectChange: TypeAlias = (
    AssetCollectionChange
    | AnimationResourceCollectionChange
    | MediaOrganizationChange
    | SequenceChange
    | TimelineChange
)


def _merge_changes(
    previous: ProjectChange,
    current: ProjectChange,
) -> ProjectChange | None:
    if isinstance(previous, SequenceChange) and isinstance(
        current, SequenceChange
    ):
        if previous.sequence_id != current.sequence_id:
            raise ValueError(
                "Consecutive composite Sequence changes must keep identity"
            )
        if previous.after != current.before:
            raise ValueError(
                "Consecutive composite Sequence changes must be continuous"
            )
        return SequenceChange(
            sequence_id=previous.sequence_id,
            before=previous.before,
            after=current.after,
        )
    if isinstance(previous, TimelineChange) and isinstance(
        current, TimelineChange
    ):
        if previous.sequence_id != current.sequence_id:
            raise ValueError(
                "Consecutive composite Timeline changes must keep Sequence identity"
            )
        if previous.after_timeline != current.before_timeline:
            raise ValueError(
                "Consecutive composite Timeline changes must have a continuous state"
            )
        return TimelineChange(
            sequence_id=previous.sequence_id,
            before_timeline=previous.before_timeline,
            after_timeline=current.after_timeline,
            before_main_media_track_id=previous.before_main_media_track_id,
            after_main_media_track_id=current.after_main_media_track_id,
        )
    if isinstance(previous, AnimationResourceCollectionChange) and isinstance(
        current, AnimationResourceCollectionChange
    ):
        if previous.project_id != current.project_id:            raise ValueError(
                "Consecutive animation resource changes must keep Project "
                "identity"
            )
        if previous.after != current.before:
            raise ValueError(
                "Consecutive animation resource changes must be continuous"
            )
        return AnimationResourceCollectionChange(
            project_id=previous.project_id,
            before=previous.before,
            after=current.after,
        )
    if isinstance(previous, MediaOrganizationChange) and isinstance(
        current, MediaOrganizationChange
    ):
        if previous.project_id != current.project_id:
            raise ValueError(
                "Consecutive media organization changes must keep Project "
                "identity"
            )
        if (
            previous.after_bins != current.before_bins
            or previous.after_assets != current.before_assets
        ):
            raise ValueError(
                "Consecutive media organization changes must be continuous"
            )
        return MediaOrganizationChange(
            project_id=previous.project_id,
            before_bins=previous.before_bins,
            after_bins=current.after_bins,
            before_assets=previous.before_assets,
            after_assets=current.after_assets,
        )
    if isinstance(previous, AssetCollectionChange) and isinstance(
        current, AssetCollectionChange
    ):
        if previous.project_id != current.project_id:
            raise ValueError(
                "Consecutive Asset collection changes must keep Project identity"
            )
        if previous.after != current.before:
            raise ValueError(
                "Consecutive Asset collection changes must be continuous"
            )
        return AssetCollectionChange(
            project_id=previous.project_id,
            before=previous.before,
            after=current.after,
        )
    raise ValueError("Only changes from the same closed family can be merged")


@dataclass(frozen=True, slots=True, init=False)
class ProjectChangeSet:
    application_order: tuple[ProjectChange, ...]
    canonical_changes: tuple[ProjectChange, ...]

    def __init__(self, application_order: Sequence[ProjectChange]) -> None:
        values = _require_ordered_sequence(
            application_order,
            field_name="application_order",
        )
        normalized: list[ProjectChange] = []
        seen_targets: set[tuple[str, EntityId]] = set()

        for change in values:
            if not isinstance(
                change,
                (
                    SequenceChange,
                    TimelineChange,
                    AssetCollectionChange,
                    AnimationResourceCollectionChange,
                    MediaOrganizationChange,
                ),
            ):
                raise TypeError("ProjectChangeSet accepts only closed Project changes")
            if change.is_no_op:
                continue

            target = change.canonical_target
            if normalized and normalized[-1].canonical_target == target:
                merged = _merge_changes(normalized[-1], change)
                if merged is None or merged.is_no_op:
                    normalized.pop()
                    if not any(
                        value.canonical_target == target
                        for value in normalized
                    ):
                        seen_targets.remove(target)
                else:
                    normalized[-1] = merged
                continue
            if target in seen_targets:
                raise ValueError(
                    "Repeated Project change targets must be consecutive for normalization"
                )
            normalized.append(change)
            seen_targets.add(target)

        application_values = tuple(normalized)
        canonical_values = tuple(
            sorted(application_values, key=lambda value: value.canonical_target)
        )
        object.__setattr__(self, "application_order", application_values)
        object.__setattr__(self, "canonical_changes", canonical_values)

    @property
    def is_no_op(self) -> bool:
        return not self.application_order


def _validate_change_correlation(
    *,
    project_id: EntityId,
    sequence_id: EntityId,
    graph_id: EntityId | None,
    changes: ProjectChangeSet,
) -> EntityId | None:
    asset_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, AssetCollectionChange)
    )
    organization_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, MediaOrganizationChange)
    )
    timeline_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, TimelineChange)
    )
    composite_sequence_changes = tuple(
        change
        for change in changes.application_order
        if isinstance(change, SequenceChange)
    )
    if any(
        change.sequence_id != sequence_id
        for change in composite_sequence_changes
    ):
        raise ValueError(
            "Composite Sequence changes must match the correlated Sequence"
        )
    if any(change.project_id != project_id for change in asset_changes):
        raise ValueError("Asset changes must match the correlated Project")
    if any(
        change.project_id != project_id for change in organization_changes
    ):
        raise ValueError(
            "Media organization changes must match the correlated Project"
        )

    if timeline_changes:
        if graph_id is None:
            raise ValueError("graph_id is required for Timeline graph changes")
        resolved_graph_id = validate_entity_id(graph_id)
        if any(change.timeline_id != resolved_graph_id for change in timeline_changes):
            raise ValueError("Timeline changes must match the correlated graph")
        return resolved_graph_id
    if graph_id is not None:
        raise ValueError("graph_id must be omitted when no Timeline graph changes exist")
    return None


@dataclass(frozen=True, slots=True)
class ProjectMutationTransaction:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId | None
    expected_project_revision: int
    transaction_id: EntityId
    name: str
    impact_summary: tuple[str, ...]
    origin: ProjectMutationOrigin
    changes: ProjectChangeSet

    def __post_init__(self) -> None:
        session_id = validate_entity_id(self.session_id)
        project_id = validate_entity_id(self.project_id)
        sequence_id = validate_entity_id(self.sequence_id)
        transaction_id = validate_entity_id(self.transaction_id)
        revision = _require_non_negative_int(
            self.expected_project_revision,
            field_name="expected_project_revision",
        )
        name = _require_string(self.name, field_name="name")
        summary = _require_ordered_sequence(
            self.impact_summary,
            field_name="impact_summary",
        )
        if any(not isinstance(item, str) for item in summary):
            raise TypeError("impact_summary must contain strings")
        if not isinstance(self.origin, ProjectMutationOrigin):
            raise TypeError("origin must be a ProjectMutationOrigin")
        if not isinstance(self.changes, ProjectChangeSet):
            raise TypeError("changes must be a ProjectChangeSet")
        graph_id = _validate_change_correlation(
            project_id=project_id,
            sequence_id=sequence_id,
            graph_id=self.graph_id,
            changes=self.changes,
        )

        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "project_id", project_id)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "graph_id", graph_id)
        object.__setattr__(self, "expected_project_revision", revision)
        object.__setattr__(self, "transaction_id", transaction_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "impact_summary", summary)

    @property
    def is_no_op(self) -> bool:
        return self.changes.is_no_op


@dataclass(frozen=True, slots=True)
class ProjectHistoryEntry:
    entry_id: EntityId
    transaction_id: EntityId
    name: str
    impact_summary: tuple[str, ...]
    origin: ProjectMutationOrigin
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId | None
    change_set: ProjectChangeSet
    committed_from_revision: int
    committed_to_revision: int

    def __post_init__(self) -> None:
        entry_id = validate_entity_id(self.entry_id)
        transaction_id = validate_entity_id(self.transaction_id)
        project_id = validate_entity_id(self.project_id)
        sequence_id = validate_entity_id(self.sequence_id)
        name = _require_string(self.name, field_name="name")
        summary = _require_ordered_sequence(
            self.impact_summary,
            field_name="impact_summary",
        )
        if any(not isinstance(item, str) for item in summary):
            raise TypeError("impact_summary must contain strings")
        if not isinstance(self.origin, ProjectMutationOrigin):
            raise TypeError("origin must be a ProjectMutationOrigin")
        if not isinstance(self.change_set, ProjectChangeSet):
            raise TypeError("change_set must be a ProjectChangeSet")
        if self.change_set.is_no_op:
            raise ValueError("A no-op transaction cannot become a history entry")
        graph_id = _validate_change_correlation(
            project_id=project_id,
            sequence_id=sequence_id,
            graph_id=self.graph_id,
            changes=self.change_set,
        )
        from_revision = _require_non_negative_int(
            self.committed_from_revision,
            field_name="committed_from_revision",
        )
        to_revision = _require_non_negative_int(
            self.committed_to_revision,
            field_name="committed_to_revision",
        )
        if to_revision != from_revision + 1:
            raise ValueError("A committed history entry must advance revision exactly once")

        object.__setattr__(self, "entry_id", entry_id)
        object.__setattr__(self, "transaction_id", transaction_id)
        object.__setattr__(self, "project_id", project_id)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "graph_id", graph_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "impact_summary", summary)
        object.__setattr__(self, "committed_from_revision", from_revision)
        object.__setattr__(self, "committed_to_revision", to_revision)

    @property
    def changes(self) -> tuple[ProjectChange, ...]:
        return self.change_set.canonical_changes

    @property
    def changes_in_application_order(self) -> tuple[ProjectChange, ...]:
        return self.change_set.application_order


@dataclass(frozen=True, slots=True, init=False)
class ProjectHistoryState:
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    entries: tuple[ProjectHistoryEntry, ...]
    cursor: int

    def __init__(
        self,
        *,
        session_id: EntityId,
        project_id: EntityId,
        sequence_id: EntityId,
        entries: Sequence[ProjectHistoryEntry] = (),
        cursor: int = 0,
    ) -> None:
        resolved_session_id = validate_entity_id(session_id)
        resolved_project_id = validate_entity_id(project_id)
        resolved_sequence_id = validate_entity_id(sequence_id)
        entry_values = _require_ordered_sequence(entries, field_name="entries")
        resolved_cursor = _require_non_negative_int(cursor, field_name="cursor")
        if resolved_cursor > len(entry_values):
            raise ValueError("cursor must be within the history entry range")

        entry_ids: set[EntityId] = set()
        for entry in entry_values:
            if not isinstance(entry, ProjectHistoryEntry):
                raise TypeError("entries must contain ProjectHistoryEntry values")
            if entry.project_id != resolved_project_id:
                raise ValueError("History entries must match the history Project")
            if entry.sequence_id != resolved_sequence_id:
                raise ValueError("History entries must match the history Sequence")
            if entry.entry_id in entry_ids:
                raise ValueError("History entry IDs must be unique")
            entry_ids.add(entry.entry_id)

        object.__setattr__(self, "session_id", resolved_session_id)
        object.__setattr__(self, "project_id", resolved_project_id)
        object.__setattr__(self, "sequence_id", resolved_sequence_id)
        object.__setattr__(self, "entries", entry_values)
        object.__setattr__(self, "cursor", resolved_cursor)

    @property
    def can_undo(self) -> bool:
        return self.cursor > 0

    @property
    def can_redo(self) -> bool:
        return self.cursor < len(self.entries)

    def append(self, entry: ProjectHistoryEntry) -> ProjectHistoryState:
        if not isinstance(entry, ProjectHistoryEntry):
            raise TypeError("entry must be a ProjectHistoryEntry")
        next_entries = (*self.entries[: self.cursor], entry)
        return ProjectHistoryState(
            session_id=self.session_id,
            project_id=self.project_id,
            sequence_id=self.sequence_id,
            entries=next_entries,
            cursor=len(next_entries),
        )

    def after_undo(self) -> ProjectHistoryState:
        if not self.can_undo:
            raise ValueError("nothing_to_undo")
        return ProjectHistoryState(
            session_id=self.session_id,
            project_id=self.project_id,
            sequence_id=self.sequence_id,
            entries=self.entries,
            cursor=self.cursor - 1,
        )

    def after_redo(self) -> ProjectHistoryState:
        if not self.can_redo:
            raise ValueError("nothing_to_redo")
        return ProjectHistoryState(
            session_id=self.session_id,
            project_id=self.project_id,
            sequence_id=self.sequence_id,
            entries=self.entries,
            cursor=self.cursor + 1,
        )


class ProjectEditingErrorCode(str, Enum):
    NOTHING_TO_UNDO = "nothing_to_undo"
    NOTHING_TO_REDO = "nothing_to_redo"
    SESSION_STALE = "session_stale"
    PROJECT_STALE = "project_stale"
    TARGET_STALE = "target_stale"
    MUTATION_CONFLICT = "mutation_conflict"
    HISTORY_CONFLICT = "history_conflict"
    INVALID_TRANSACTION = "invalid_transaction"
    TRANSACTION_FAILED = "transaction_failed"


@dataclass(frozen=True, slots=True)
class ProjectEditingError:
    code: ProjectEditingErrorCode
    message: str
    details: FrozenJSONDict

    def __post_init__(self) -> None:
        if not isinstance(self.code, ProjectEditingErrorCode):
            raise TypeError("code must be a ProjectEditingErrorCode")
        _require_string(self.message, field_name="message")
        if not isinstance(self.details, FrozenJSONDict):
            raise TypeError("details must be a FrozenJSONDict")

    @classmethod
    def from_details(
        cls,
        code: ProjectEditingErrorCode,
        message: str,
        details: Mapping[str, object] | None = None,
    ) -> ProjectEditingError:
        source = dict(details or {})
        _validate_finite_error_details(source, path="details")
        frozen = freeze_json(source)
        if not isinstance(frozen, FrozenJSONDict):
            raise AssertionError("Project error details must be an object")
        return cls(code=code, message=message, details=frozen)


class ProjectEditStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class ProjectEditResult:
    status: ProjectEditStatus
    transaction_id: EntityId | None = None
    entry_id: EntityId | None = None
    error: ProjectEditingError | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, ProjectEditStatus):
            raise TypeError("status must be a ProjectEditStatus")
        if self.error is not None and not isinstance(
            self.error, ProjectEditingError
        ):
            raise TypeError("error must be a ProjectEditingError")
        if self.transaction_id is not None:
            object.__setattr__(
                self,
                "transaction_id",
                validate_entity_id(self.transaction_id),
            )
        if self.status == ProjectEditStatus.COMMITTED:
            if self.entry_id is None or self.error is not None:
                raise ValueError("COMMITTED requires entry_id and no error")
            object.__setattr__(self, "entry_id", validate_entity_id(self.entry_id))
        elif self.status == ProjectEditStatus.REJECTED:
            if self.error is None or self.entry_id is not None:
                raise ValueError("REJECTED requires an error and no entry_id")
        elif self.entry_id is not None or self.error is not None:
            raise ValueError("NO_OP and CANCELLED cannot carry entry or error")


@dataclass(frozen=True, slots=True)
class PreparedProjectCommit:
    session_id: EntityId
    base_state_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    graph_id: EntityId | None
    expected_project_revision: int
    prepare_id: EntityId
    transaction_id: EntityId
    next_candidate: Project
    next_candidate_snapshot: ProjectSemanticSnapshot
    next_project_revision: int
    next_history: ProjectHistoryState

    def __post_init__(self) -> None:
        session_id = validate_entity_id(self.session_id)
        base_state_id = validate_entity_id(self.base_state_id)
        project_id = validate_entity_id(self.project_id)
        sequence_id = validate_entity_id(self.sequence_id)
        graph_id = (
            None if self.graph_id is None else validate_entity_id(self.graph_id)
        )
        prepare_id = validate_entity_id(self.prepare_id)
        transaction_id = validate_entity_id(self.transaction_id)
        if not isinstance(self.next_candidate, Project):
            raise TypeError("next_candidate must be a Project")
        if not isinstance(
            self.next_candidate_snapshot,
            ProjectSemanticSnapshot,
        ):
            raise TypeError(
                "next_candidate_snapshot must be a ProjectSemanticSnapshot"
            )
        if (
            create_project_semantic_snapshot(self.next_candidate)
            != self.next_candidate_snapshot
        ):
            raise ValueError(
                "next_candidate_snapshot must match the prepared Project"
            )
        expected_revision = _require_non_negative_int(
            self.expected_project_revision,
            field_name="expected_project_revision",
        )
        next_revision = _require_non_negative_int(
            self.next_project_revision,
            field_name="next_project_revision",
        )
        if next_revision != expected_revision + 1:
            raise ValueError("Prepared commit must advance Project revision exactly once")
        if not isinstance(self.next_history, ProjectHistoryState):
            raise TypeError("next_history must be a ProjectHistoryState")
        if (
            self.next_history.session_id != session_id
            or self.next_history.project_id != project_id
            or self.next_history.sequence_id != sequence_id
        ):
            raise ValueError("Prepared history must match exact commit correlation")
        if (
            self.next_candidate.id != project_id
            or self.next_candidate.sequence.id != sequence_id
        ):
            raise ValueError("Prepared candidate must match exact commit correlation")
        if (
            graph_id is not None
            and self.next_candidate.timeline.id != graph_id
        ):
            raise ValueError("Prepared candidate graph must match commit correlation")

        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "base_state_id", base_state_id)
        object.__setattr__(self, "project_id", project_id)
        object.__setattr__(self, "sequence_id", sequence_id)
        object.__setattr__(self, "graph_id", graph_id)
        object.__setattr__(self, "expected_project_revision", expected_revision)
        object.__setattr__(self, "prepare_id", prepare_id)
        object.__setattr__(self, "transaction_id", transaction_id)
        object.__setattr__(self, "next_project_revision", next_revision)

    @property
    def acceptance_key(self) -> tuple[EntityId, EntityId, EntityId, int, EntityId]:
        return (
            self.session_id,
            self.base_state_id,
            self.project_id,
            self.expected_project_revision,
            self.prepare_id,
        )
