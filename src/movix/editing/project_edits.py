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
    AudioStream,
    EntityId,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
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


AssetEditOperation: TypeAlias = (
    ImportAnimationResourceEdit
    | RemoveAnimationResourceEdit
    | ImportMediaAssetsEdit
    | RemoveMediaAssetEdit
    | RelinkMediaAssetEdit
    | ReplaceMediaAssetEdit
    | ReselectMediaStreamsEdit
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
    "DeleteClipEdit",
    "DeleteSequenceMarkerEdit",
    "DetachClipEdit",
    "GraphEditOperation",
    "ImportMediaAssetsEdit",
    "InsertCaptionCuesEdit",
    "InsertClipsEdit",
    "MergeCaptionCuesEdit",
    "MoveClipEdit",
    "MoveClipsEdit",
    "MoveSequenceMarkerEdit",
    "OverwriteClipsEdit",
    "PasteClipPlacement",
    "PasteClipsEdit",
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
