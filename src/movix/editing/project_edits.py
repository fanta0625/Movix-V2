"""Public native Project editing operations and edit request.

The operation family is a single set: the graph operations live in
:mod:`._edits` and the model-independent Asset operations live here. Both are
part of the same :data:`ProjectEditOperation` union and the same
``ProjectMutationTransaction`` builder; there is no v0.4 or composite variant.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias
from uuid import uuid4

from movix.core import (
    AnimationResource,
    Asset,
    AssetStream,
    AssetUserMetadata,
    AudioStream,
    EntityId,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    MediaBin,
    MediaValidationRecord,
    VideoStream,
)

from ._edits import (
    AddCaptionTrackEdit,
    AddGraphicsTrackEdit,
    DuplicateGraphicsObjectEdit,
    InsertGraphicsObjectsEdit,
    MoveGraphicsObjectEdit,
    RemoveGraphicsObjectsEdit,
    SetGraphicsFadeEdit,
    SetGraphicsObjectEdit,
    SetGraphicsTextAnimationEdit,
    SplitGraphicsObjectEdit,
    TrimGraphicsObjectEndEdit,
    TrimGraphicsObjectStartEdit,
    AddClipKeyframeEdit,
    AddClipKeyframesEdit,
    AddSequenceMarkerEdit,
    AddTimelineTransitionEdit,
    AddTrackEdit,
    AppendClipsEdit,
    build_edit_candidate,
    build_media_validation_candidate,
    build_paste_candidate,
    DeleteClipEdit,
    DeleteSequenceMarkerEdit,
    DetachClipEdit,
    GraphEditOperation,
    InsertCaptionCuesEdit,
    InsertClipsEdit,
    MergeCaptionCuesEdit,
    MoveClipEdit,
    MoveClipKeyframeEdit,
    MoveClipsEdit,
    MoveSequenceMarkerEdit,
    OverwriteClipsEdit,
    PasteClipPlacement,
    PasteClipsEdit,
    PlaceClipsEdit,
    RecolorSequenceMarkerEdit,
    RemoveClipKeyframeEdit,
    RenameSequenceMarkerEdit,
    RenameTrackEdit,
    RemoveCaptionCuesEdit,
    RemoveCaptionTrackEdit,
    RemoveTimelineTransitionEdit,
    RemoveTrackEdit,
    ReplaceCaptionFontEdit,
    ReorderTrackEdit,
    ReplaceProgramSettingsEdit,
    ResetClipCompositingEdit,
    RippleTrimClipEndEdit,
    RippleTrimClipStartEdit,
    RollTrimEdit,
    SetClipKeyframeInterpolationEdit,
    SetElementMuteEdit,
    AddClipEffectEdit,
    MoveClipEffectEdit,
    RemoveClipEffectEdit,
    RemoveClipEffectMaskEdit,
    SetClipEffectEnabledEdit,
    SetClipEffectMaskEdit,
    SetClipEffectParamsEdit,
    SetClipEffectRangeEdit,
    SetClipBlendModeEdit,
    SetClipAudioFadeEdit,
    SetClipSpeedEdit,
    CreateFreezeFrameEdit,
    SetClipMirrorEdit,
    SetClipColorEdit,
    SetClipLutEdit,
    SetSequenceCoverFrameEdit,
    SetVideoColorInterpretationEdit,
    RemoveVideoColorInterpretationEdit,
    SetClipOpacityEdit,
    SetAudioElementEffectsEdit,
    SetAudioElementMixEdit,
    SetProgramAudioLimiterEdit,
    SetTrackAudioLevelEdit,
    SetCaptionCueEdit,
    SetCaptionLanguageEdit,
    SetCaptionStyleEdit,
    SetClipTransformEdit,
    SetMainCaptionTrackEdit,
    SetMainMediaTrackEdit,
    SetTrackLockEdit,
    SetTrackMuteEdit,
    SetTrackSoloEdit,
    SetTrackSyncLockEdit,
    SlideClipEdit,
    SlipClipEdit,
    SplitCaptionCueEdit,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
    UpdateClipKeyframeEdit,
    UpdateTimelineTransitionEdit,
    build_transaction_for_operations,
)
from ._project_history import ProjectMutationTransaction
from .project_history import ProjectMutationOrigin
from .project_session import ProjectEditVersion


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string EntityId")
    if not value:
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


@dataclass(frozen=True, slots=True)
class ImportAnimationResourceEdit:
    """Add one controlled animation resource to the Project."""

    resource: AnimationResource

    def __post_init__(self) -> None:
        if not isinstance(self.resource, AnimationResource):
            raise TypeError("resource must be an AnimationResource")


@dataclass(frozen=True, slots=True)
class RemoveAnimationResourceEdit:
    """Remove one unreferenced animation resource from the Project."""

    resource_id: EntityId

    def __post_init__(self) -> None:
        _require_entity_id(self.resource_id, field_name="resource_id")


@dataclass(frozen=True, slots=True)
class ImportMediaAssetsEdit:
    assets: tuple[Asset, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.assets, tuple) or not self.assets:
            raise TypeError("assets must be a non-empty tuple")
        if any(type(asset) is not Asset for asset in self.assets):
            raise TypeError("assets must contain exact Asset values")
        asset_ids = tuple(asset.id for asset in self.assets)
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("assets must contain unique Asset IDs")


@dataclass(frozen=True, slots=True)
class RemoveMediaAssetEdit:
    """Remove one unreferenced Asset from the Project collection.

    The Core owner still enforces the reference invariant: any Asset that a
    Clip Element references is rejected with ``ENTITY_IN_USE`` instead of
    cascading into Clip, Track or Sequence mutations. The edit only changes the
    ordered Asset collection, so undo restores the exact Asset value and its
    original position.
    """

    asset_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )


@dataclass(frozen=True, slots=True)
class RelinkMediaAssetEdit:
    """Change one Asset's semantic location while preserving its identity."""

    asset_id: EntityId
    semantic_media_target: LocalSemanticMediaTarget

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(
            self.semantic_media_target,
            LocalSemanticMediaTarget,
        ):
            raise TypeError(
                "semantic_media_target must be a LocalSemanticMediaTarget"
            )


@dataclass(frozen=True, slots=True)
class ReplaceMediaAssetEdit:
    """Replace one Asset's content while preserving stream identities."""

    asset_id: EntityId
    semantic_media_target: LocalSemanticMediaTarget
    streams: tuple[AssetStream, ...]
    expected_media_baseline: ExpectedMediaBaseline

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(
            self.semantic_media_target,
            LocalSemanticMediaTarget,
        ):
            raise TypeError(
                "semantic_media_target must be a LocalSemanticMediaTarget"
            )
        if not isinstance(self.streams, tuple) or not self.streams:
            raise TypeError("streams must be a non-empty tuple")
        if any(
            not isinstance(stream, (VideoStream, AudioStream))
            for stream in self.streams
        ):
            raise TypeError("streams must contain AssetStream values")
        stream_ids = tuple(stream.id for stream in self.streams)
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("streams must contain unique stream IDs")
        if not isinstance(self.expected_media_baseline, ExpectedMediaBaseline):
            raise TypeError(
                "expected_media_baseline must be an ExpectedMediaBaseline"
            )


@dataclass(frozen=True, slots=True)
class ReselectMediaStreamsEdit:
    """Change explicit physical bindings and confirmed stream selection."""

    asset_id: EntityId
    streams: tuple[AssetStream, ...]
    confirmed_stream_ids: tuple[EntityId, ...]
    expected_media_baseline: ExpectedMediaBaseline | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(self.streams, tuple) or not self.streams:
            raise TypeError("streams must be a non-empty tuple")
        if any(
            not isinstance(stream, (VideoStream, AudioStream))
            for stream in self.streams
        ):
            raise TypeError("streams must contain AssetStream values")
        stream_ids = tuple(stream.id for stream in self.streams)
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("streams must contain unique stream IDs")
        confirmed = tuple(self.confirmed_stream_ids)
        if not confirmed or any(not isinstance(value, str) for value in confirmed):
            raise TypeError(
                "confirmed_stream_ids must contain at least one string"
            )
        if len(confirmed) != len(set(confirmed)):
            raise ValueError("confirmed_stream_ids must be unique")
        if not set(confirmed).issubset(set(stream_ids)):
            raise ValueError(
                "confirmed_stream_ids must refer to streams in the edit"
            )
        object.__setattr__(self, "confirmed_stream_ids", confirmed)
        if self.expected_media_baseline is not None and not isinstance(
            self.expected_media_baseline,
            ExpectedMediaBaseline,
        ):
            raise TypeError(
                "expected_media_baseline must be an ExpectedMediaBaseline or None"
            )


@dataclass(frozen=True, slots=True)
class CreateMediaBinEdit:
    """Append one user-named node to the controlled media-bin hierarchy."""

    media_bin: MediaBin

    def __post_init__(self) -> None:
        if not isinstance(self.media_bin, MediaBin):
            raise TypeError("media_bin must be a MediaBin")


@dataclass(frozen=True, slots=True)
class RenameMediaBinEdit:
    """Rename one media bin; sibling-name rules stay enforced by Core."""

    bin_id: EntityId
    name: str

    def __post_init__(self) -> None:
        _require_entity_id(self.bin_id, field_name="bin_id")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")


@dataclass(frozen=True, slots=True)
class MoveMediaBinEdit:
    """Re-parent one media bin; self/descendant targets are rejected by Core."""

    bin_id: EntityId
    parent_id: EntityId | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.bin_id, field_name="bin_id")
        if self.parent_id is not None:
            _require_entity_id(self.parent_id, field_name="parent_id")


@dataclass(frozen=True, slots=True)
class DeleteMediaBinEdit:
    """Delete one media bin, promoting its child bins and Assets.

    The promotion policy is Core-owned: nothing is lost silently and no Asset,
    Clip or disk file is deleted. The whole promotion is one transaction.
    """

    bin_id: EntityId

    def __post_init__(self) -> None:
        _require_entity_id(self.bin_id, field_name="bin_id")


@dataclass(frozen=True, slots=True)
class MoveMediaAssetsToBinEdit:
    """Move a batch of Assets into one bin (``None`` = unclassified).

    The batch is one atomic assignment: an unknown target bin or Asset rejects
    the whole move instead of leaving a partially organized selection, and a
    batch that is already wholly in the target bin is a formal no-op.
    """

    asset_ids: tuple[EntityId, ...]
    bin_id: EntityId | None = None

    def __post_init__(self) -> None:
        asset_ids = tuple(
            _require_entity_id(value, field_name="asset_ids")
            for value in self.asset_ids
        )
        if not asset_ids:
            raise ValueError("asset_ids must be a non-empty tuple")
        if len(set(asset_ids)) != len(asset_ids):
            raise ValueError("asset_ids must be unique")
        object.__setattr__(self, "asset_ids", asset_ids)
        if self.bin_id is not None:
            object.__setattr__(
                self,
                "bin_id",
                _require_entity_id(self.bin_id, field_name="bin_id"),
            )


@dataclass(frozen=True, slots=True)
class SetAssetUserMetadataEdit:
    """Replace one Asset's low-risk user overrides (``None`` clears them)."""

    asset_id: EntityId
    user_metadata: AssetUserMetadata | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.asset_id, field_name="asset_id")
        if self.user_metadata is not None and not isinstance(
            self.user_metadata, AssetUserMetadata
        ):
            raise TypeError(
                "user_metadata must be an AssetUserMetadata or None"
            )


@dataclass(frozen=True, slots=True)
class SetAssetMediaValidationEdit:
    """Publish one Asset's media validation evidence level.

    A finalize attempt carries the full-scan Stream facts and the full-scan
    baseline together with ``FULL_SCAN_READY`` so the persisted cadence and the
    persisted revision signature change in one transaction. A failure update
    carries neither: the quick facts and quick baseline stay exactly as
    imported, so a failed verification can never be mistaken for verified media.
    """

    asset_id: EntityId
    validation: MediaValidationRecord
    streams: tuple[AssetStream, ...] | None = None
    expected_media_baseline: ExpectedMediaBaseline | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "asset_id",
            _require_entity_id(self.asset_id, field_name="asset_id"),
        )
        if not isinstance(self.validation, MediaValidationRecord):
            raise TypeError("validation must be a MediaValidationRecord")
        if self.streams is not None:
            if not isinstance(self.streams, tuple) or not self.streams:
                raise TypeError("streams must be a non-empty tuple")
            if any(
                not isinstance(stream, (VideoStream, AudioStream))
                for stream in self.streams
            ):
                raise TypeError("streams must contain AssetStream values")
            stream_ids = tuple(stream.id for stream in self.streams)
            if len(stream_ids) != len(set(stream_ids)):
                raise ValueError("streams must contain unique stream IDs")
            if not isinstance(
                self.expected_media_baseline,
                ExpectedMediaBaseline,
            ):
                raise TypeError(
                    "a Stream update requires its exact full-scan baseline"
                )
        elif self.expected_media_baseline is not None:
            raise ValueError("a baseline update requires its Stream facts")


AssetEditOperation: TypeAlias = (
    ImportAnimationResourceEdit
    | RemoveAnimationResourceEdit
    | ImportMediaAssetsEdit
    | RemoveMediaAssetEdit
    | RelinkMediaAssetEdit
    | ReplaceMediaAssetEdit
    | ReselectMediaStreamsEdit
    | CreateMediaBinEdit
    | RenameMediaBinEdit
    | MoveMediaBinEdit
    | DeleteMediaBinEdit
    | MoveMediaAssetsToBinEdit
    | SetAssetUserMetadataEdit
    | SetAssetMediaValidationEdit
)

ProjectEditOperation: TypeAlias = GraphEditOperation | AssetEditOperation

_OPERATION_TYPES = GraphEditOperation.__args__ + AssetEditOperation.__args__


@dataclass(frozen=True, slots=True)
class ProjectEditRequest:
    expected: ProjectEditVersion
    operations: tuple[ProjectEditOperation, ...]
    name: str
    impact_summary: tuple[str, ...] = ()
    origin: ProjectMutationOrigin = ProjectMutationOrigin.MANUAL
    transaction_id: EntityId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        if not isinstance(self.operations, tuple):
            raise TypeError("operations must be a tuple")
        if not self.operations:
            raise ValueError("operations must be non-empty")
        if any(not isinstance(operation, _OPERATION_TYPES) for operation in self.operations):
            raise TypeError("operations must contain only ProjectEditOperation values")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not self.name.strip():
            raise ValueError("name must be non-empty after stripping whitespace")
        if not isinstance(self.impact_summary, tuple):
            raise TypeError("impact_summary must be a tuple")
        if any(not isinstance(item, str) for item in self.impact_summary):
            raise TypeError("impact_summary must contain strings")
        if not isinstance(self.origin, ProjectMutationOrigin):
            raise TypeError("origin must be a ProjectMutationOrigin")
        if self.transaction_id is not None:
            object.__setattr__(
                self,
                "transaction_id",
                _require_entity_id(self.transaction_id, field_name="transaction_id"),
            )


def _new_transaction_id() -> EntityId:
    return f"transaction-{uuid4().hex}"


def _build_project_mutation_transaction(
    *,
    candidate,
    session_id: EntityId,
    project_revision: int,
    request: ProjectEditRequest,
    transaction_id: EntityId,
) -> ProjectMutationTransaction:
    """Build the single transaction for one product edit request."""

    from movix.core._project import Project

    if not isinstance(candidate, Project):
        raise ValueError("edit operations require a Project")
    return build_transaction_for_operations(
        project=candidate,
        session_id=session_id,
        expected_project_revision=project_revision,
        operations=request.operations,
        name=request.name,
        impact_summary=request.impact_summary,
        origin=request.origin,
        transaction_id=transaction_id,
    )


__all__ = [
    "AddCaptionTrackEdit",
    "ImportAnimationResourceEdit",
    "RemoveAnimationResourceEdit",
    "AddClipKeyframeEdit",
    "AddClipKeyframesEdit",
    "AddSequenceMarkerEdit",
    "AddTimelineTransitionEdit",
    "AddTrackEdit",
    "AppendClipsEdit",
    "AssetEditOperation",
    "CreateMediaBinEdit",
    "DeleteClipEdit",
    "DeleteMediaBinEdit",
    "DeleteSequenceMarkerEdit",
    "DetachClipEdit",
    "GraphEditOperation",
    "ImportMediaAssetsEdit",
    "InsertCaptionCuesEdit",
    "InsertClipsEdit",
    "MergeCaptionCuesEdit",
    "MoveClipEdit",
    "MoveClipsEdit",
    "MoveMediaAssetsToBinEdit",
    "MoveMediaBinEdit",
    "MoveSequenceMarkerEdit",
    "OverwriteClipsEdit",
    "PasteClipPlacement",
    "PasteClipsEdit",
    "build_edit_candidate",
    "build_media_validation_candidate",
    "build_paste_candidate",
    "PlaceClipsEdit",
    "ProjectEditOperation",
    "ProjectEditRequest",
    "RecolorSequenceMarkerEdit",
    "RelinkMediaAssetEdit",
    "RemoveMediaAssetEdit",
    "RemoveCaptionCuesEdit",
    "RemoveCaptionTrackEdit",
    "RemoveTimelineTransitionEdit",
    "RemoveTrackEdit",
    "RenameMediaBinEdit",
    "ReplaceCaptionFontEdit",
    "RenameSequenceMarkerEdit",
    "RenameTrackEdit",
    "ReorderTrackEdit",
    "ReplaceMediaAssetEdit",
    "ReplaceProgramSettingsEdit",
    "ReselectMediaStreamsEdit",
    "RippleTrimClipEndEdit",
    "RippleTrimClipStartEdit",
    "RollTrimEdit",
    "SetElementMuteEdit",
    "AddClipEffectEdit",
    "MoveClipEffectEdit",
    "MoveClipKeyframeEdit",
    "RemoveClipEffectEdit",
    "RemoveClipEffectMaskEdit",
    "RemoveClipKeyframeEdit",
    "ResetClipCompositingEdit",
    "SetClipKeyframeInterpolationEdit",
    "SetClipEffectEnabledEdit",
    "SetClipEffectMaskEdit",
    "SetClipEffectParamsEdit",
    "SetClipEffectRangeEdit",
    "SetClipBlendModeEdit",
    "SetClipAudioFadeEdit",
    "SetClipSpeedEdit",
    "SetAssetUserMetadataEdit",
    "CreateFreezeFrameEdit",
    "SetClipMirrorEdit",
    "SetClipColorEdit",
    "SetClipLutEdit",
    "SetVideoColorInterpretationEdit",
    "RemoveVideoColorInterpretationEdit",
    "SetClipOpacityEdit",
    "SetAudioElementEffectsEdit",
    "SetAudioElementMixEdit",
    "SetProgramAudioLimiterEdit",
    "SetTrackAudioLevelEdit",
    "SetCaptionCueEdit",
    "SetCaptionLanguageEdit",
    "SetCaptionStyleEdit",
    "SetClipTransformEdit",
    "SetMainCaptionTrackEdit",
    "SetMainMediaTrackEdit",
    "SetTrackLockEdit",
    "SetTrackMuteEdit",
    "SetTrackSoloEdit",
    "SetTrackSyncLockEdit",
    "SlideClipEdit",
    "SlipClipEdit",
    "SplitCaptionCueEdit",
    "SplitClipEdit",
    "TrimClipEndEdit",
    "TrimClipStartEdit",
    "UpdateClipKeyframeEdit",
    "UpdateTimelineTransitionEdit",
]
