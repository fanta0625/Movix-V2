from __future__ import annotations

from dataclasses import dataclass
from typing import Final, TypeAlias

from movix.core import (
    AVClipLink,
    Asset,
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    FrameRate,
    MediaClip,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectSemanticSnapshot,
    Sequence,
    StreamKind,
    TextClip,
    Time,
    Timeline,
    TimeRange,
    Track,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    create_project_semantic_snapshot,
)

from .models import (
    FullProgramQuery,
    ProgramContentKind,
    ProgramEvaluationInvalid,
    ProgramEvaluationIssue,
    ProgramEvaluationQuery,
    ProgramEvaluationUnknown,
    ProgramEvaluationUnsupported,
    ProgramInputCorrelation,
    ProgramInvalidCode,
    ProgramRangeRequest,
    ProgramTimeQuery,
    ProgramUnknownCode,
    ProgramUnsupportedCode,
)


__all__: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _ProgramEvaluationAdmission:
    project: Project
    correlation: ProgramInputCorrelation
    query: ProgramEvaluationQuery
    project_snapshot: ProjectSemanticSnapshot
    content_end: Time
    requested_range: TimeRange | None


_ProgramEvaluationAdmissionResult: TypeAlias = (
    _ProgramEvaluationAdmission
    | ProgramEvaluationInvalid
    | ProgramEvaluationUnsupported
    | ProgramEvaluationUnknown
)


_CORE_RELATED_ENTITY_DETAIL_KEYS: Final = (
    "asset_id",
    "audio_asset_id",
    "audio_clip_id",
    "audio_stream_id",
    "clip_id",
    "conflicting_item_id",
    "conflicting_link_id",
    "conflicting_sequence_id",
    "first_sequence_id",
    "left_audio_clip_id",
    "left_link_id",
    "left_video_clip_id",
    "link_id",
    "project_id",
    "right_audio_clip_id",
    "right_clip_id",
    "right_link_id",
    "right_video_clip_id",
    "sequence_id",
    "source_timeline_id",
    "stream_id",
    "timeline_id",
    "track_id",
    "video_asset_id",
    "video_clip_id",
    "video_stream_id",
)


def _admit_program_evaluation(
    project: object,
    *,
    correlation: ProgramInputCorrelation,
    query: ProgramEvaluationQuery,
) -> _ProgramEvaluationAdmissionResult:
    if not isinstance(project, Project):
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=(
                ProgramEvaluationIssue(
                    code=ProgramInvalidCode.INVALID_PROJECT_TYPE,
                    path="project",
                ),
            ),
        )

    try:
        project.validate()
    except CoreError as error:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=(_core_graph_issue(error),),
        )

    project_snapshot = create_project_semantic_snapshot(project)
    correlation_issues = _validate_correlation(
        project,
        correlation=correlation,
        project_snapshot=project_snapshot,
    )
    if correlation_issues:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=correlation_issues,
        )

    query_issues, requested_range = _validate_query(
        query,
        content_end=project.timeline.duration,
    )
    if query_issues:
        return ProgramEvaluationInvalid(
            correlation=correlation,
            query=query,
            issues=query_issues,
        )

    unknown_issues = _scan_program_unknowns(project)
    if unknown_issues:
        return ProgramEvaluationUnknown(
            correlation=correlation,
            query=query,
            issues=unknown_issues,
        )

    unsupported_issues = _scan_program_unsupported(project)
    if unsupported_issues:
        return ProgramEvaluationUnsupported(
            correlation=correlation,
            query=query,
            issues=unsupported_issues,
        )

    return _ProgramEvaluationAdmission(
        project=project,
        correlation=correlation,
        query=query,
        project_snapshot=project_snapshot,
        content_end=project.timeline.duration,
        requested_range=requested_range,
    )


def _core_graph_issue(error: CoreError) -> ProgramEvaluationIssue:
    path = (
        error.path
        if isinstance(error.path, str) and error.path.strip()
        else "project"
    )
    related_entity_ids = tuple(
        value
        for key in _CORE_RELATED_ENTITY_DETAIL_KEYS
        if isinstance((value := error.details.get(key)), str)
        and value.strip()
        and value != error.entity_id
    )
    return ProgramEvaluationIssue(
        code=ProgramInvalidCode.CORE_GRAPH_INVALID,
        path=path,
        entity_id=(
            error.entity_id
            if isinstance(error.entity_id, str) and error.entity_id.strip()
            else None
        ),
        related_entity_ids=related_entity_ids,
    )


def _validate_correlation(
    project: Project,
    *,
    correlation: ProgramInputCorrelation,
    project_snapshot: ProjectSemanticSnapshot,
) -> tuple[ProgramEvaluationIssue, ...]:
    issues: list[ProgramEvaluationIssue] = []
    if not _snapshots_match(correlation.project_snapshot, project_snapshot):
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.PROJECT_SNAPSHOT_MISMATCH,
                path="correlation.project_snapshot",
            )
        )

    for code, path, expected_id, actual_id in (
        (
            ProgramInvalidCode.PROJECT_ID_MISMATCH,
            "project.id",
            correlation.project_id,
            project.id,
        ),
        (
            ProgramInvalidCode.SEQUENCE_ID_MISMATCH,
            "sequence.id",
            correlation.sequence_id,
            project.sequence.id,
        ),
        (
            ProgramInvalidCode.GRAPH_ID_MISMATCH,
            "timeline.id",
            correlation.graph_id,
            project.sequence.timeline_id,
        ),
    ):
        if expected_id != actual_id:
            issues.append(
                ProgramEvaluationIssue(
                    code=code,
                    path=path,
                    expected_id=expected_id,
                    actual_id=actual_id,
                )
            )
    return tuple(issues)


def _snapshots_match(
    expected: ProjectSemanticSnapshot,
    actual: ProjectSemanticSnapshot,
) -> bool:
    return (
        expected.schema == actual.schema
        and expected.sha256 == actual.sha256
        and expected.normalized_bytes == actual.normalized_bytes
    )


def _validate_query(
    query: ProgramEvaluationQuery,
    *,
    content_end: Time,
) -> tuple[tuple[ProgramEvaluationIssue, ...], TimeRange | None]:
    if isinstance(query, FullProgramQuery):
        return (), None
    if isinstance(query, ProgramTimeQuery):
        if query.at < Time.zero():
            return (
                (
                    ProgramEvaluationIssue(
                        code=ProgramInvalidCode.NEGATIVE_TIME,
                        path="query.at",
                        at=query.at,
                    ),
                ),
                None,
            )
        return (), None

    issues: list[ProgramEvaluationIssue] = []
    if query.start < Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.NEGATIVE_TIME,
                path="query.start",
                at=query.start,
            )
        )

    if query.duration == Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_EMPTY,
                path="query.duration",
                at=query.duration,
            )
        )
        return tuple(issues), None
    if query.duration < Time.zero():
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_REVERSED,
                path="query.duration",
                at=query.duration,
            )
        )
        return tuple(issues), None

    requested_range = TimeRange(start=query.start, duration=query.duration)
    if content_end == Time.zero() or query.start >= content_end:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_STARTS_AT_OR_AFTER_EOS,
                path="query.range",
                at=query.start,
                time_range=requested_range,
            )
        )
    elif requested_range.end > content_end:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramInvalidCode.RANGE_CROSSES_EOS,
                path="query.range",
                at=content_end,
                time_range=requested_range,
            )
        )
    return tuple(issues), requested_range


def _scan_program_unknowns(
    project: Project,
) -> tuple[ProgramEvaluationIssue, ...]:
    issues: list[ProgramEvaluationIssue] = []
    _append_unknown_object(
        issues,
        value=project,
        expected_types=(Project,),
        path="project",
        entity_id=project.id,
    )

    sequence = project.sequence
    sequence_path = f"sequences.{sequence.id}"
    _append_unknown_object(
        issues,
        value=sequence,
        expected_types=(Sequence,),
        path=sequence_path,
        entity_id=sequence.id,
        related_entity_ids=(project.id,),
    )
    settings = sequence.program_settings
    settings_path = f"{sequence_path}.program_settings"
    _append_unknown_object(
        issues,
        value=settings,
        expected_types=(ProgramSettings,),
        path=settings_path,
        entity_id=sequence.id,
    )
    _append_unknown_object(
        issues,
        value=settings.edit_rate,
        expected_types=(FrameRate,),
        path=f"{settings_path}.edit_rate",
        entity_id=sequence.id,
    )
    _append_unknown_object(
        issues,
        value=settings.canvas,
        expected_types=(ProgramCanvas,),
        path=f"{settings_path}.canvas",
        entity_id=sequence.id,
    )

    for asset in project.assets:
        asset_path = f"assets.{asset.id}"
        _append_unknown_object(
            issues,
            value=asset,
            expected_types=(Asset,),
            path=asset_path,
            entity_id=asset.id,
            related_entity_ids=(project.id,),
        )
        for stream in asset.streams:
            stream_path = f"{asset_path}.streams.{stream.id}"
            _append_unknown_object(
                issues,
                value=stream,
                expected_types=(VideoStream, AudioStream),
                path=stream_path,
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            _append_unknown_enum(
                issues,
                value=stream.kind,
                expected_type=StreamKind,
                path=f"{stream_path}.kind",
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            if stream.duration is not None:
                _append_unknown_object(
                    issues,
                    value=stream.duration,
                    expected_types=(Time,),
                    path=f"{stream_path}.duration",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
            _append_unknown_object(
                issues,
                value=stream.presentation_offset,
                expected_types=(Time,),
                path=f"{stream_path}.presentation_offset",
                entity_id=stream.id,
                related_entity_ids=(asset.id,),
            )
            if stream.binding is not None:
                binding_path = f"{stream_path}.binding"
                _append_unknown_object(
                    issues,
                    value=stream.binding,
                    expected_types=(ContainerStreamBinding,),
                    path=binding_path,
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
                _append_unknown_enum(
                    issues,
                    value=stream.binding.kind,
                    expected_type=StreamKind,
                    path=f"{binding_path}.kind",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
            if isinstance(stream, VideoStream):
                _append_unknown_enum(
                    issues,
                    value=stream.frame_rate_mode,
                    expected_type=VideoFrameRateMode,
                    path=f"{stream_path}.frame_rate_mode",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )
                if stream.frame_rate is not None:
                    _append_unknown_object(
                        issues,
                        value=stream.frame_rate,
                        expected_types=(FrameRate,),
                        path=f"{stream_path}.frame_rate",
                        entity_id=stream.id,
                        related_entity_ids=(asset.id,),
                    )
                _append_unknown_object(
                    issues,
                    value=stream.display_transform,
                    expected_types=(VideoDisplayTransform,),
                    path=f"{stream_path}.display_transform",
                    entity_id=stream.id,
                    related_entity_ids=(asset.id,),
                )

    timeline = project.timeline
    timeline_path = f"timelines.{timeline.id}"
    _append_unknown_object(
        issues,
        value=timeline,
        expected_types=(Timeline,),
        path=timeline_path,
        entity_id=timeline.id,
        related_entity_ids=(sequence.id,),
    )
    for track in timeline.tracks:
        track_path = f"{timeline_path}.tracks.{track.id}"
        _append_unknown_object(
            issues,
            value=track,
            expected_types=(Track,),
            path=track_path,
            entity_id=track.id,
            related_entity_ids=(timeline.id,),
        )
        _append_unknown_enum(
            issues,
            value=track.kind,
            expected_type=TrackKind,
            path=f"{track_path}.kind",
            entity_id=track.id,
            related_entity_ids=(timeline.id,),
        )
        for item in track.items:
            item_path = f"{track_path}.items.{item.id}"
            _append_unknown_object(
                issues,
                value=item,
                expected_types=(MediaClip, TextClip),
                path=item_path,
                entity_id=item.id,
                related_entity_ids=(track.id,),
            )
            _scan_item_value_objects(
                issues,
                item=item,
                path=item_path,
                track_id=track.id,
            )

    for link in timeline.av_clip_links:
        _append_unknown_object(
            issues,
            value=link,
            expected_types=(AVClipLink,),
            path=f"{timeline_path}.av_clip_links.{link.id}",
            entity_id=link.id,
            related_entity_ids=(link.video_clip_id, link.audio_clip_id),
        )
    return tuple(issues)


def _scan_item_value_objects(
    issues: list[ProgramEvaluationIssue],
    *,
    item: MediaClip | TextClip,
    path: str,
    track_id: str,
) -> None:
    _scan_time_range(
        issues,
        value=item.timeline_range,
        path=f"{path}.timeline_range",
        entity_id=item.id,
        related_entity_ids=(track_id,),
    )
    if isinstance(item, MediaClip):
        _scan_time_range(
            issues,
            value=item.source_range,
            path=f"{path}.source_range",
            entity_id=item.id,
            related_entity_ids=(track_id,),
        )
        _append_unknown_enum(
            issues,
            value=item.conform,
            expected_type=ConformPolicy,
            path=f"{path}.conform",
            entity_id=item.id,
            related_entity_ids=(track_id,),
        )


def _scan_time_range(
    issues: list[ProgramEvaluationIssue],
    *,
    value: TimeRange,
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...],
) -> None:
    _append_unknown_object(
        issues,
        value=value,
        expected_types=(TimeRange,),
        path=path,
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )
    _append_unknown_object(
        issues,
        value=value.start,
        expected_types=(Time,),
        path=f"{path}.start",
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )
    _append_unknown_object(
        issues,
        value=value.duration,
        expected_types=(Time,),
        path=f"{path}.duration",
        entity_id=entity_id,
        related_entity_ids=related_entity_ids,
    )


def _append_unknown_object(
    issues: list[ProgramEvaluationIssue],
    *,
    value: object,
    expected_types: tuple[type[object], ...],
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...] = (),
) -> None:
    if type(value) in expected_types:
        return
    issues.append(
        ProgramEvaluationIssue(
            code=ProgramUnknownCode.UNRECOGNIZED_CORE_OBJECT,
            path=path,
            entity_id=entity_id,
            related_entity_ids=related_entity_ids,
        )
    )


def _append_unknown_enum(
    issues: list[ProgramEvaluationIssue],
    *,
    value: object,
    expected_type: type[object],
    path: str,
    entity_id: str,
    related_entity_ids: tuple[str, ...] = (),
) -> None:
    if type(value) is expected_type:
        return
    issues.append(
        ProgramEvaluationIssue(
            code=ProgramUnknownCode.UNRECOGNIZED_CORE_ENUM,
            path=path,
            entity_id=entity_id,
            related_entity_ids=related_entity_ids,
        )
    )


def _scan_program_unsupported(
    project: Project,
) -> tuple[ProgramEvaluationIssue, ...]:
    timeline = project.timeline
    timeline_path = f"timelines.{timeline.id}"
    video_clips: list[MediaClip] = []
    audio_clips: list[tuple[Track, MediaClip]] = []
    text_clips: list[tuple[Track, TextClip]] = []

    for track in timeline.tracks:
        for item in track.items:
            if isinstance(item, TextClip):
                text_clips.append((track, item))
                continue
            stream = project.get_asset(item.asset_id).get_stream(item.stream_id)
            if isinstance(stream, VideoStream):
                video_clips.append(item)
            else:
                audio_clips.append((track, item))

    issues: list[ProgramEvaluationIssue] = []
    if audio_clips and not video_clips:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramUnsupportedCode.AUDIO_ONLY_PROGRAM,
                path=timeline_path,
                entity_id=timeline.id,
                detected_content_kind=ProgramContentKind.AUDIO_ONLY,
                related_entity_ids=tuple(clip.id for _, clip in audio_clips),
            )
        )
    elif video_clips:
        linked_audio_clip_ids = {
            link.audio_clip_id for link in timeline.av_clip_links
        }
        for track, clip in audio_clips:
            if clip.id not in linked_audio_clip_ids:
                issues.append(
                    ProgramEvaluationIssue(
                        code=ProgramUnsupportedCode.INDEPENDENT_AUDIO_CLIP,
                        path=(
                            f"{timeline_path}.tracks.{track.id}.items.{clip.id}"
                        ),
                        entity_id=clip.id,
                        detected_content_kind=ProgramContentKind.AUDIO_ONLY,
                    )
                )

    for track, clip in text_clips:
        issues.append(
            ProgramEvaluationIssue(
                code=ProgramUnsupportedCode.TEXT_CLIP,
                path=f"{timeline_path}.tracks.{track.id}.items.{clip.id}",
                entity_id=clip.id,
            )
        )
    return tuple(issues)
