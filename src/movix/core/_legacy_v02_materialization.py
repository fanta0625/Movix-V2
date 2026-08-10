from __future__ import annotations

from dataclasses import dataclass

from ._sequence_program import (
    ProgramSettings,
    Sequence,
    SequenceProgramModel,
    _model_error,
)
from ._types import EntityId
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode
from .models import (
    AVClipLink,
    AssetStream,
    AudioStream,
    MediaClip,
    Project,
    TextClip,
    Timeline,
    TimelineItem,
    Track,
    VideoDisplayTransform,
    VideoStream,
)


@dataclass(frozen=True, slots=True)
class LegacyV02SequenceProgramCandidate:
    project: Project
    model: SequenceProgramModel
    project_id: EntityId
    sequence_id: EntityId
    timeline_id: EntityId
    program_settings: ProgramSettings


def materialize_legacy_v02_sequence_program_candidate(
    *,
    legacy_project: Project,
    sequence_id: EntityId,
    sequence_name: str,
    timeline_id: EntityId,
    program_settings: ProgramSettings,
) -> LegacyV02SequenceProgramCandidate:
    if not isinstance(legacy_project, Project):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_legacy_v02_project",
            "legacy_project must be a Core Project",
            details={"value_type": type(legacy_project).__name__},
        )

    timelines = legacy_project.timelines
    if len(timelines) != 1:
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "legacy_v02_shape_unsupported",
            "Legacy v0.2 materialization requires exactly one Timeline",
            path="timelines",
            details={"timeline_count": len(timelines)},
        )

    resolved_timeline_id = validate_entity_id(timeline_id)
    source_timeline = timelines[0]
    if source_timeline.id != resolved_timeline_id:
        raise _model_error(
            ErrorCode.ENTITY_NOT_FOUND,
            "mutation_target_mismatch",
            "Explicit Timeline target does not match the only legacy Timeline",
            entity_id=resolved_timeline_id,
            path=f"timelines.{resolved_timeline_id}",
            details={"legacy_timeline_id": source_timeline.id},
        )

    if not isinstance(program_settings, ProgramSettings):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_program_settings",
            "program_settings must be a complete ProgramSettings value",
            path="program_settings",
            details={"value_type": type(program_settings).__name__},
        )
    if program_settings.edit_rate != source_timeline.edit_rate:
        raise _model_error(
            ErrorCode.INVALID_TIME,
            "edit_rate_mismatch",
            "ProgramSettings edit_rate must equal the explicit Timeline edit_rate",
            entity_id=resolved_timeline_id,
            path="program_settings.edit_rate",
            details={
                "program_edit_rate": repr(program_settings.edit_rate),
                "timeline_edit_rate": repr(source_timeline.edit_rate),
            },
        )

    sequence = Sequence(
        id=sequence_id,
        name=sequence_name,
        timeline_id=resolved_timeline_id,
        program_settings=program_settings,
    )
    candidate_project = _clone_supported_legacy_project(
        legacy_project,
        source_timeline=source_timeline,
    )
    candidate_project.validate()
    model = SequenceProgramModel(
        sequences=(sequence,),
        timeline_graph_ids=(resolved_timeline_id,),
    )
    return LegacyV02SequenceProgramCandidate(
        project=candidate_project,
        model=model,
        project_id=candidate_project.id,
        sequence_id=sequence.id,
        timeline_id=sequence.timeline_id,
        program_settings=sequence.program_settings,
    )


def _clone_supported_legacy_project(
    legacy_project: Project,
    *,
    source_timeline: Timeline,
) -> Project:
    candidate = Project(
        id=legacy_project.id,
        name=legacy_project.name,
        metadata=legacy_project.metadata,
    )
    for asset in legacy_project.assets:
        candidate.add_asset(
            asset_id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            expected_media_baseline=None,
            streams=tuple(_clone_stream(stream) for stream in asset.streams),
            metadata=asset.metadata,
        )

    candidate.create_timeline(
        timeline_id=source_timeline.id,
        name=source_timeline.name,
        edit_rate=source_timeline.edit_rate,
        metadata=source_timeline.metadata,
    )
    candidate._replace_timeline(_clone_timeline(source_timeline))
    return candidate


def _clone_stream(stream: AssetStream) -> AssetStream:
    if isinstance(stream, VideoStream):
        binding = stream.binding
        display_transform = stream.display_transform
        return VideoStream(
            id=stream.id,
            duration=stream.duration,
            frame_rate=stream.frame_rate,
            metadata=stream.metadata,
            presentation_offset=stream.presentation_offset,
            frame_rate_mode=stream.frame_rate_mode,
            display_transform=VideoDisplayTransform(
                rotation_degrees_cw=display_transform.rotation_degrees_cw,
                mirrored_horizontally=display_transform.mirrored_horizontally,
            ),
            binding=binding,
        )
    if isinstance(stream, AudioStream):
        return AudioStream(
            id=stream.id,
            duration=stream.duration,
            sample_rate=stream.sample_rate,
            metadata=stream.metadata,
            presentation_offset=stream.presentation_offset,
            binding=stream.binding,
        )
    raise CoreError(
        ErrorCode.INVALID_ASSET,
        "Legacy Project contains an unsupported AssetStream value",
        details={"value_type": type(stream).__name__},
    )


def _clone_timeline(timeline: Timeline) -> Timeline:
    return Timeline(
        id=timeline.id,
        name=timeline.name,
        edit_rate=timeline.edit_rate,
        tracks=tuple(_clone_track(track) for track in timeline.tracks),
        metadata=timeline.metadata,
        av_clip_links=tuple(
            AVClipLink(
                id=link.id,
                video_clip_id=link.video_clip_id,
                audio_clip_id=link.audio_clip_id,
            )
            for link in timeline.av_clip_links
        ),
    )


def _clone_track(track: Track) -> Track:
    return Track(
        id=track.id,
        name=track.name,
        kind=track.kind,
        items=tuple(_clone_item(item) for item in track.items),
        metadata=track.metadata,
    )


def _clone_item(item: TimelineItem) -> TimelineItem:
    if isinstance(item, MediaClip):
        return MediaClip(
            id=item.id,
            name=item.name,
            asset_id=item.asset_id,
            stream_id=item.stream_id,
            source_range=item.source_range,
            timeline_range=item.timeline_range,
            conform=item.conform,
            metadata=item.metadata,
        )
    if isinstance(item, TextClip):
        return TextClip(
            id=item.id,
            name=item.name,
            text=item.text,
            timeline_range=item.timeline_range,
            metadata=item.metadata,
        )
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        "Legacy Timeline contains an unsupported TimelineItem value",
        details={"value_type": type(item).__name__},
    )
