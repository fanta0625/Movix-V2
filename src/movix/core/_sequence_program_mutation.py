from __future__ import annotations

from ._legacy_v02_materialization import (
    LegacyV02SequenceProgramCandidate,
    _clone_supported_legacy_project,
)
from ._sequence_program import (
    ProgramSettings,
    Sequence,
    SequenceProgramModel,
    _model_error,
    validate_sequence_program_model,
)
from ._types import EntityId, JSONValue
from ._validation import validate_entity_id
from .editor import TimelineEditor
from .errors import CoreError, ErrorCode
from .models import MediaClip, Project, TextClip, Timeline


def replace_program_settings(
    *,
    candidate: LegacyV02SequenceProgramCandidate,
    project_id: EntityId,
    sequence_id: EntityId,
    timeline_id: EntityId,
    before_program_settings: ProgramSettings,
    after_program_settings: ProgramSettings,
) -> LegacyV02SequenceProgramCandidate:
    """Return a fully validated isolated candidate with replaced settings."""
    if not isinstance(candidate, LegacyV02SequenceProgramCandidate):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_sequence_program_candidate",
            "candidate must be a LegacyV02SequenceProgramCandidate",
            details={"value_type": type(candidate).__name__},
        )
    if not isinstance(candidate.project, Project):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_sequence_program_candidate",
            "candidate project must be a Core Project",
            path="candidate.project",
            details={"value_type": type(candidate.project).__name__},
        )
    if not isinstance(before_program_settings, ProgramSettings):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_program_settings",
            "before_program_settings must be a ProgramSettings value",
            path="before_program_settings",
            details={"value_type": type(before_program_settings).__name__},
        )
    if not isinstance(after_program_settings, ProgramSettings):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_program_settings",
            "after_program_settings must be a ProgramSettings value",
            path="after_program_settings",
            details={"value_type": type(after_program_settings).__name__},
        )

    resolved_project_id = validate_entity_id(project_id)
    resolved_sequence_id = validate_entity_id(sequence_id)
    resolved_timeline_id = validate_entity_id(timeline_id)
    sequence, timeline = _resolve_exact_target(
        candidate,
        project_id=resolved_project_id,
        sequence_id=resolved_sequence_id,
        timeline_id=resolved_timeline_id,
        before_program_settings=before_program_settings,
    )

    try:
        candidate_project = _clone_supported_legacy_project(
            candidate.project,
            source_timeline=timeline,
        )
        _preserve_legacy_main_locator(candidate.project, candidate_project)
        cloned_timeline = candidate_project.get_timeline(resolved_timeline_id)
        updated_timeline = Timeline(
            id=cloned_timeline.id,
            name=cloned_timeline.name,
            edit_rate=after_program_settings.edit_rate,
            tracks=cloned_timeline.tracks,
            metadata=cloned_timeline.metadata,
            av_clip_links=cloned_timeline.av_clip_links,
        )
        candidate_project._replace_timeline(updated_timeline)

        updated_sequence = Sequence(
            id=sequence.id,
            name=sequence.name,
            timeline_id=sequence.timeline_id,
            program_settings=after_program_settings,
        )
        updated_model = SequenceProgramModel(
            sequences=(updated_sequence,),
            timeline_graph_ids=candidate.model.timeline_graph_ids,
        )
        _validate_complete_candidate(candidate_project, updated_model)
    except CoreError as error:
        raise _with_structured_reason(error) from error

    return LegacyV02SequenceProgramCandidate(
        project=candidate_project,
        model=updated_model,
        project_id=resolved_project_id,
        sequence_id=resolved_sequence_id,
        timeline_id=resolved_timeline_id,
        program_settings=after_program_settings,
    )


def _resolve_exact_target(
    candidate: LegacyV02SequenceProgramCandidate,
    *,
    project_id: EntityId,
    sequence_id: EntityId,
    timeline_id: EntityId,
    before_program_settings: ProgramSettings,
) -> tuple[Sequence, Timeline]:
    if candidate.project_id != project_id or candidate.project.id != project_id:
        _raise_target_mismatch(
            project_id,
            path="project_id",
            expected=project_id,
            candidate_value=candidate.project_id,
            project_value=candidate.project.id,
        )

    validate_sequence_program_model(candidate.model)
    sequence = candidate.model.sequences[0]
    if candidate.sequence_id != sequence_id or sequence.id != sequence_id:
        _raise_target_mismatch(
            sequence_id,
            path="sequence_id",
            expected=sequence_id,
            candidate_value=candidate.sequence_id,
            model_value=sequence.id,
        )

    if (
        candidate.timeline_id != timeline_id
        or sequence.timeline_id != timeline_id
        or candidate.model.timeline_graph_ids != (timeline_id,)
        or len(candidate.project.timelines) != 1
    ):
        _raise_target_mismatch(
            timeline_id,
            path="timeline_id",
            expected=timeline_id,
            candidate_value=candidate.timeline_id,
            sequence_value=sequence.timeline_id,
            graph_ids=repr(candidate.model.timeline_graph_ids),
            project_timeline_count=len(candidate.project.timelines),
        )
    try:
        timeline = candidate.project.get_timeline(timeline_id)
    except CoreError as error:
        raise _model_error(
            ErrorCode.ENTITY_NOT_FOUND,
            "mutation_target_mismatch",
            "Exact Timeline graph target is not present in the candidate Project",
            entity_id=timeline_id,
            path="timeline_id",
            details={"cause_code": error.code.value},
        ) from error

    if (
        candidate.program_settings != before_program_settings
        or sequence.program_settings != before_program_settings
    ):
        _raise_target_mismatch(
            sequence_id,
            path="before_program_settings",
            expected=repr(before_program_settings),
            candidate_value=repr(candidate.program_settings),
            model_value=repr(sequence.program_settings),
        )
    if timeline.edit_rate != before_program_settings.edit_rate:
        raise _model_error(
            ErrorCode.INVALID_TIME,
            "edit_rate_mismatch",
            "Candidate Timeline edit_rate does not match before ProgramSettings",
            entity_id=timeline_id,
            path="before_program_settings.edit_rate",
            details={
                "program_edit_rate": repr(before_program_settings.edit_rate),
                "timeline_edit_rate": repr(timeline.edit_rate),
            },
        )
    return sequence, timeline


def _raise_target_mismatch(
    entity_id: EntityId,
    *,
    path: str,
    **details: JSONValue,
) -> None:
    raise _model_error(
        ErrorCode.ENTITY_NOT_FOUND,
        "mutation_target_mismatch",
        "Exact settings mutation target or before state does not match",
        entity_id=entity_id,
        path=path,
        details=dict(details),
    )


def _preserve_legacy_main_locator(source: Project, target: Project) -> None:
    main_timeline_id = object.__getattribute__(source, "_main_timeline_id")
    object.__setattr__(target, "_main_timeline_id", main_timeline_id)


def _validate_complete_candidate(
    project: Project,
    model: SequenceProgramModel,
) -> None:
    validate_sequence_program_model(model)
    project.validate()

    sequence = model.sequences[0]
    timeline = project.get_timeline(sequence.timeline_id)
    if timeline.edit_rate != sequence.program_settings.edit_rate:
        raise _model_error(
            ErrorCode.INVALID_TIME,
            "edit_rate_mismatch",
            "ProgramSettings edit_rate must equal the Timeline compatibility projection",
            entity_id=timeline.id,
            path="program_settings.edit_rate",
            details={
                "program_edit_rate": repr(sequence.program_settings.edit_rate),
                "timeline_edit_rate": repr(timeline.edit_rate),
            },
        )

    editor = TimelineEditor(project, timeline.id)
    for track in timeline.tracks:
        for item in track.items:
            if isinstance(item, MediaClip):
                editor._validate_existing_media_clip(track, item)
            elif isinstance(item, TextClip):
                editor._validate_existing_text_clip(track, item)


def _with_structured_reason(error: CoreError) -> CoreError:
    details = dict(error.details)
    details.setdefault("reason", error.code.value)
    return CoreError(
        error.code,
        error.message,
        entity_id=error.entity_id,
        path=error.path,
        details=details,
    )
