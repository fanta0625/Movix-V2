"""The typed headless operations shared by the CLI and the MCP server.

Each function takes one immutable request, performs the work through the
production owners (Workspace lifecycle, ProjectSession editing transaction,
Program/Media/Export boundaries) and returns one immutable result. Failures are
``OperationFailure`` values with stable codes, so a caller never parses text.
"""

from __future__ import annotations

from pathlib import Path
from threading import Event
from time import monotonic
from typing import Callable, Sequence
from uuid import uuid4

from movix.app import (
    SaveWorkspaceProjectAsRequest,
    WorkspaceLifecycleResultStatus,
    build_media_observation_batch_plan,
)
from movix.app._transition_admission import (
    TransitionMediaAdmissionDelivery,
    TransitionMediaAdmissionLifecycle,
    begin_transition_media_admission,
    prepare_transition_media_admission,
    transition_admission_is_current,
)
from movix.app.project_storage import (
    _ProjectPathInspectionPurpose,
    _StandardLibraryProjectPathIdentityPort,
)
from movix.core import (
    BlurEffectParams,
    ClipEffect,
    ClipEffectKind,
    CoreError,
    FrameRate,
    Project,
    Time,
    TimeRange,
    Transition,
    TransitionAlignment,
    TransitionKind,
    create_project_semantic_snapshot,
)
from movix.editing import (
    AddClipEffectEdit,
    AddTimelineTransitionEdit,
    MoveClipEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
    build_edit_candidate,
)
from movix.export import (
    BUILTIN_DELIVERY_PRESETS,
    HIGH_QUALITY_MASTER_PRESET_ID,
    LIBX264_REFERENCE_V1,
    STANDARD_H264_SDR_V2,
    DeliveryRange,
    DeliveryRangeScope,
    DeliveryTargetLayout,
    ExportCoordinator,
    ExportStatus,
    PyAVExportBackend,
    freeze_delivery_request,
    observe_local_file,
)
from movix.program import (
    ProgramEvaluationResult,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    ProgramRangeRequest,
    evaluate_full_program,
    evaluate_program_range,
)

from ._project import OpenProject, build_inspect_result, frames_of, open_project, time_of
from ._render import render_program_frame, write_preview_png
from .errors import OperationFailure
from .models import (
    AddClipEffectOperation,
    AddCrossDissolveOperation,
    EditOperation,
    EditRequest,
    EditResult,
    ExportRequest,
    ExportResult,
    InspectRequest,
    InspectResult,
    MoveClipOperation,
    PreviewFrameRequest,
    PreviewFrameResult,
    SplitClipOperation,
    TrimClipOperation,
    ValidateRequest,
    ValidateResult,
    ValidationIssue,
)

EDIT_HISTORY_NAME = "Headless edit"
_EDIT_IDS = "{kind}-{token}"


# --------------------------------------------------------------------------
# discovery
# --------------------------------------------------------------------------


def operation_catalog() -> tuple[dict[str, object], ...]:
    """Return the stable description of every supported edit operation."""

    return (
        {
            "kind": "split_clip",
            "summary": "Split one Clip at an internal Timeline frame.",
            "parameters": {
                "clip_id": "string (required)",
                "timeline_frame": "integer Timeline frame (required, > 0)",
            },
            "time_base": "timeline",
        },
        {
            "kind": "trim_clip",
            "summary": "Trim one Clip edge to an absolute Timeline frame.",
            "parameters": {
                "clip_id": "string (required)",
                "timeline_start_frame": "integer Timeline frame or null",
                "timeline_end_frame": "integer Timeline frame or null",
            },
            "time_base": "timeline",
        },
        {
            "kind": "move_clip",
            "summary": "Move one Clip to a Timeline frame on a target Track.",
            "parameters": {
                "clip_id": "string (required)",
                "track_id": "string (required)",
                "timeline_frame": "integer Timeline frame (required)",
            },
            "time_base": "timeline",
        },
        {
            "kind": "add_cross_dissolve",
            "summary": (
                "Add one Cross Dissolve between two adjacent Clips of one "
                "Media Track. Handles are proven against fresh media."
            ),
            "parameters": {
                "left_clip_id": "string (required)",
                "right_clip_id": "string (required)",
                "duration_frames": "integer Timeline frames (required, > 0)",
                "alignment": "center | before_cut | after_cut",
                "offset_frames": "integer (default 0)",
            },
            "time_base": "timeline",
        },
        {
            "kind": "add_clip_effect",
            "summary": (
                "Append one blur entry (source display pixel radius) to a Clip "
                "effect stack with an optional Clip-local active range."
            ),
            "parameters": {
                "clip_id": "string (required)",
                "radius": "exact fraction {numerator, denominator} (required)",
                "active_start_frame": "Clip-local frame or null",
                "active_end_frame": "Clip-local frame or null",
            },
            "time_base": "clip",
        },
    )


# --------------------------------------------------------------------------
# inspect / validate
# --------------------------------------------------------------------------


def inspect_project(request: InspectRequest) -> InspectResult:
    return build_inspect_result(open_project(request.project))


def validate_project(request: ValidateRequest) -> ValidateResult:
    opened = open_project(request.project)
    project = opened.session.observe().project
    if project is None:
        raise OperationFailure("project_not_open", "The Project session is not open")
    structural = _structural_issues(project)
    media: tuple[ValidationIssue, ...] = ()
    if request.check_media:
        media = _media_issues(project)
    export_target: tuple[ValidationIssue, ...] = ()
    if request.export_target is not None:
        export_target = _export_target_issues(request.export_target)
    return ValidateResult(
        project_id=project.id,
        structural=structural,
        media=media,
        export_target=export_target,
    )


def _structural_issues(project: Project) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    try:
        project.validate()
    except CoreError as error:
        issues.append(
            ValidationIssue(
                error.code.value,
                error.message,
                subject=error.path,
            )
        )
    except Exception as error:  # an untyped Project failure is still structural
        issues.append(
            ValidationIssue(
                "project_structure_invalid",
                str(error) or "The Project structure is invalid",
            )
        )
    try:
        program = evaluate_full_program(
            project,
            correlation=ProgramInputCorrelation(
                "headless-validate",
                project.id,
                project.sequence.id,
                project.timeline.id,
                0,
                create_project_semantic_snapshot(project),
            ),
        )
    except Exception as error:
        issues.append(
            ValidationIssue(
                "program_evaluation_failed",
                str(error) or "The Program could not be evaluated",
            )
        )
    else:
        if not isinstance(program, ProgramEvaluationSuccess):
            issues.append(_program_issue(program))
    return tuple(issues)


def _media_issues(project: Project) -> tuple[ValidationIssue, ...]:
    """Availability/identity preflight of every referenced source file.

    This is a stat-level preflight: it proves the files the Project refers to are
    still the files it expects. It never decodes media and never substitutes a
    different evidence level for the one the Project persisted.
    """

    issues: list[ValidationIssue] = []
    for asset in project.assets:
        path = Path(asset.semantic_media_target.normalized_absolute_path)
        baseline = asset.expected_media_baseline
        if baseline is None:
            issues.append(
                ValidationIssue(
                    "media_baseline_missing",
                    "The Asset has no expected media baseline",
                    subject=asset.id,
                )
            )
            continue
        try:
            stat = path.stat()
        except FileNotFoundError:
            issues.append(
                ValidationIssue(
                    "media_file_missing",
                    "The source media file does not exist",
                    subject=asset.id,
                )
            )
            continue
        except OSError:
            issues.append(
                ValidationIssue(
                    "media_file_unreadable",
                    "The source media file cannot be observed",
                    subject=asset.id,
                )
            )
            continue
        if not path.is_file():
            issues.append(
                ValidationIssue(
                    "media_not_file",
                    "The source media path is not a regular file",
                    subject=asset.id,
                )
            )
            continue
        if stat.st_size != baseline.size_bytes:
            issues.append(
                ValidationIssue(
                    "media_changed_size",
                    "The source media size no longer matches the Project",
                    subject=asset.id,
                )
            )
            continue
        if stat.st_mtime_ns != baseline.modified_time_ns:
            issues.append(
                ValidationIssue(
                    "media_changed_time",
                    "The source media modification time no longer matches the "
                    "Project",
                    subject=asset.id,
                )
            )
            continue
        if any(stream.binding is None for stream in asset.streams):
            issues.append(
                ValidationIssue(
                    "media_binding_missing",
                    "An Asset Stream has no confirmed container binding",
                    subject=asset.id,
                )
            )
    return tuple(issues)


def _export_target_issues(target: Path) -> tuple[ValidationIssue, ...]:
    issues: list[ValidationIssue] = []
    resolved = Path(target).expanduser()
    if resolved.suffix.lower() != ".mp4":
        issues.append(
            ValidationIssue(
                "export_target_invalid",
                "An export target must be an .mp4 file",
                subject=str(resolved),
            )
        )
    if not resolved.parent.is_dir():
        issues.append(
            ValidationIssue(
                "export_target_invalid",
                "The export target directory does not exist",
                subject=str(resolved),
            )
        )
    if resolved.exists():
        issues.append(
            ValidationIssue(
                "export_target_exists",
                "The export target already exists and would be replaced",
                subject=str(resolved),
            )
        )
    try:
        import av  # noqa: F401
    except Exception:
        issues.append(
            ValidationIssue(
                "export_backend_unavailable",
                "PyAV is not installed, so no video export can run",
            )
        )
    return tuple(issues)


def _program_issue(result: ProgramEvaluationResult) -> ValidationIssue:
    issue = getattr(result, "issue", None)
    code = getattr(issue, "code", None)
    normalized = code if isinstance(code, str) else str(
        getattr(code, "value", code) or "program_evaluation_blocked"
    )
    return ValidationIssue(
        normalized,
        getattr(issue, "message", None) or "The Program could not be evaluated",
        subject=getattr(issue, "path", None),
    )


# --------------------------------------------------------------------------
# edit
# --------------------------------------------------------------------------


def edit_project(
    request: EditRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> EditResult:
    """Commit one ordered batch as a single transaction, then save the result.

    The source Project file is never written. On any failure nothing is
    published, so the output path cannot contain partial editing results.
    """

    opened = open_project(request.project)
    _reject_source_output(opened, request.output)
    observation = opened.session.observe()
    project = observation.project
    if project is None:
        raise OperationFailure("project_not_open", "The Project session is not open")
    rate = project.sequence.program_settings.edit_rate
    editing_operations, transitions, new_clip_ids = _resolve_operations(
        project,
        request.operations,
        rate,
    )
    if editing_operations:
        _prove_transition_media(opened, project, transitions)
        result = opened.session.editing.execute(
            ProjectEditRequest(
                observation.editing.version,
                tuple(editing_operations),
                EDIT_HISTORY_NAME,
                impact_summary=tuple(
                    operation.kind for operation in request.operations
                ),
            )
        )
        if result.status is not ProjectEditStatus.COMMITTED:
            error = result.error
            code = (
                "project_edit_not_committed"
                if error is None
                else error.code.value
            )
            raise OperationFailure(
                code,
                (
                    "The edit transaction was not committed"
                    if error is None
                    else error.message
                ),
                details=tuple(
                    sorted(
                        (str(key), str(value))
                        for key, value in (error.details.items() if error else ())
                    )
                ),
            )
    committed = opened.session.observe()
    output = _save_as(opened, request.output, request.replace_existing)
    revision = committed.editing.version.project_revision
    return EditResult(
        output_path=output,
        replaced_existing=request.replace_existing,
        applied_operations=tuple(
            operation.kind for operation in request.operations
        ),
        project_id=(committed.project.id if committed.project else project.id),
        project_revision=revision,
        history_entry=EDIT_HISTORY_NAME if editing_operations else "",
        clip_ids=tuple(new_clip_ids),
        transition_ids=tuple(transition.id for transition in transitions),
    )


def _resolve_operations(
    project: Project,
    operations: Sequence[EditOperation],
    rate: FrameRate,
) -> tuple[list[object], tuple[Transition, ...], list[str]]:
    """Resolve the batch into editing operations with per-step attribution."""

    editing: list[object] = []
    transitions: list[Transition] = []
    new_clip_ids: list[str] = []
    candidate = project
    for index, operation in enumerate(operations):
        try:
            resolved = _resolve_operation(candidate, operation, rate)
            candidate = build_edit_candidate(candidate, resolved)
        except OperationFailure as failure:
            raise OperationFailure.at_step(
                index,
                operation.kind,
                failure.code,
                failure.message,
                details=failure.details,
            ) from None
        except CoreError as error:
            code, details = _core_failure(error)
            raise OperationFailure.at_step(
                index,
                operation.kind,
                code,
                error.message,
                details=details,
            ) from None
        except (TypeError, ValueError) as error:
            raise OperationFailure.at_step(
                index,
                operation.kind,
                "invalid_operation",
                str(error) or "The operation parameters are invalid",
            ) from None
        editing.extend(resolved)
        for item in resolved:
            if isinstance(item, AddTimelineTransitionEdit):
                transitions.append(item.transition)
            if isinstance(item, SplitClipEdit):
                new_clip_ids.append(item.new_clip_id)
    return editing, tuple(transitions), new_clip_ids


def _resolve_operation(
    candidate: Project,
    operation: EditOperation,
    rate: FrameRate,
) -> tuple[object, ...]:
    if isinstance(operation, SplitClipOperation):
        clip = candidate.timeline.get_clip(operation.clip_id)
        return (
            SplitClipEdit(
                clip_id=clip.id,
                at=time_of(operation.timeline_frame, rate),
                new_clip_id=_new_id("clip"),
                new_element_ids=tuple(
                    _new_id("element") for _ in clip.elements
                ),
            ),
        )
    if isinstance(operation, TrimClipOperation):
        edits: list[object] = []
        if operation.timeline_start_frame is not None:
            edits.append(
                TrimClipStartEdit(
                    operation.clip_id,
                    time_of(operation.timeline_start_frame, rate),
                )
            )
        if operation.timeline_end_frame is not None:
            edits.append(
                TrimClipEndEdit(
                    operation.clip_id,
                    time_of(operation.timeline_end_frame, rate),
                )
            )
        return tuple(edits)
    if isinstance(operation, MoveClipOperation):
        return (
            MoveClipEdit(
                operation.clip_id,
                operation.track_id,
                time_of(operation.timeline_frame, rate),
            ),
        )
    if isinstance(operation, AddCrossDissolveOperation):
        track = _track_of_clip(candidate, operation.left_clip_id)
        return (
            AddTimelineTransitionEdit(
                Transition(
                    id=_new_id("transition"),
                    kind=TransitionKind.CROSS_DISSOLVE,
                    track_id=track.id,
                    left_clip_id=operation.left_clip_id,
                    right_clip_id=operation.right_clip_id,
                    duration_frames=operation.duration_frames,
                    alignment=_alignment(operation.alignment),
                    offset_frames=operation.offset_frames,
                )
            ),
        )
    if isinstance(operation, AddClipEffectOperation):
        active_range = None
        if operation.active_start_frame is not None:
            assert operation.active_end_frame is not None
            active_range = TimeRange(
                time_of(operation.active_start_frame, rate),
                time_of(
                    operation.active_end_frame - operation.active_start_frame,
                    rate,
                ),
            )
        return (
            AddClipEffectEdit(
                operation.clip_id,
                ClipEffect(
                    id=_new_id("effect"),
                    kind=ClipEffectKind.BLUR,
                    params=BlurEffectParams(radius=operation.radius),
                    active_range=active_range,
                ),
            ),
        )
    raise OperationFailure(
        "unsupported_operation",
        "The operation kind is not supported",
        operation=getattr(operation, "kind", None),
    )


def _core_failure(error: CoreError) -> tuple[str, tuple[tuple[str, str], ...]]:
    """Return the stable code and details of one Core rejection.

    A transition rejection is reported by Core as one ``invalid_operation`` with
    a structured ``issues`` list. The headless surface keeps that report but
    publishes the specific issue reason (for example ``insufficient_handles``)
    as the stable code so a caller never has to parse the list.
    """

    details = dict(error.details or {})
    issues = details.get("issues")
    if isinstance(issues, list) and issues and isinstance(issues[0], dict):
        issue = issues[0]
        reason = issue.get("reason")
        if isinstance(reason, str) and reason:
            flattened: list[tuple[str, str]] = []
            for key, value in sorted((issue.get("details") or {}).items()):
                flattened.append((str(key), str(value)))
            return reason, tuple(flattened)
    reason = details.get("reason")
    if isinstance(reason, str) and reason and reason != "transition_conflict":
        return reason, ()
    return error.code.value, ()


def _track_of_clip(project: Project, clip_id: str):
    for track in project.timeline.tracks:
        for item in track.items:
            if item.id == clip_id:
                return track
    raise OperationFailure(
        "clip_not_found",
        "The target Clip does not exist in this Project",
        details=(("clip_id", clip_id),),
    )


def _alignment(value: str) -> TransitionAlignment:
    if value == "before_cut":
        return TransitionAlignment.BEFORE_CUT
    if value == "after_cut":
        return TransitionAlignment.AFTER_CUT
    return TransitionAlignment.CENTER


def _prove_transition_media(
    opened: OpenProject,
    candidate: Project,
    transitions: tuple[Transition, ...],
) -> None:
    """Prove a new transition against fresh media and both handle frames.

    A Cross Dissolve is only valid when the exact cut still resolves in the
    candidate graph and both handle frames decode from the files the Project
    expects. This reuses the production admission owners the desktop Router
    requires; the headless surface never invents its own handle policy.
    """

    if not transitions:
        return
    observation = opened.session.observe()
    state = opened.workspace.observe()
    tab = next(
        item for item in state.tabs if item.tab_id == opened.tab.tab_id
    )
    plan = build_media_observation_batch_plan(
        candidate,
        session_id=tab.session_id,
        project_revision=tab.project_revision,
        tab_id=tab.tab_id,
        runtime_id=tab.runtime_id,
        runtime_generation=tab.runtime_generation,
        source_context_id="headless-transition-admission",
        source_context_revision=0,
    )
    admission_request = prepare_transition_media_admission(
        candidate,
        transitions,
        scope=plan.scope,
        expected=observation.editing.version,
    )
    deliveries: list[TransitionMediaAdmissionDelivery] = []
    finished = Event()

    def _continuation(delivery: TransitionMediaAdmissionDelivery) -> None:
        deliveries.append(delivery)
        finished.set()

    begin_transition_media_admission(
        observation_owner=opened.workspace.media_observation_owner,
        handle_owner=opened.workspace.transition_handle_owner,
        request=admission_request,
        continuation=_continuation,
    )
    if not finished.wait(_ADMISSION_TIMEOUT_SECONDS):
        raise OperationFailure(
            "transition_admission_timeout",
            "Transition media admission did not finish in time",
            details=(("timeout_seconds", str(_ADMISSION_TIMEOUT_SECONDS)),),
        )
    delivery = deliveries[0]
    if delivery.lifecycle is not TransitionMediaAdmissionLifecycle.READY:
        raise OperationFailure(
            "transition_media_rejected",
            delivery.failure_detail
            or "The transition media proof was rejected",
            details=tuple(
                sorted(
                    (
                        ("failure", str(delivery.failure.value)),
                        ("lifecycle", delivery.lifecycle.value),
                    )
                )
            ),
        )
    admission = delivery.admission
    assert admission is not None
    for identity in admission.transitions:
        if not transition_admission_is_current(candidate, identity):
            raise OperationFailure(
                "transition_admission_stale",
                "The transition media proof no longer matches the candidate",
            )


def _reject_source_output(opened: OpenProject, output: Path) -> None:
    """Refuse an output that the existing identity rule resolves to the source.

    The headless surface must never rewrite the Project it opened, and
    ``--replace`` only applies to *other* targets. The check reuses the one
    document-identity rule the Workspace already uses for path ownership: the
    same case-folded location or the same physical object (symlink/hardlink
    alias) is the same document, so it is rejected here before any work runs.
    """

    source = opened.tab.path
    target = Path(output).expanduser().resolve()
    port = _StandardLibraryProjectPathIdentityPort()
    try:
        source_identity = port.inspect(
            source,
            _ProjectPathInspectionPurpose.PREPARE,
        )
        target_identity = port.inspect(
            target,
            _ProjectPathInspectionPurpose.PREPARE,
        )
    except Exception as error:
        raise OperationFailure(
            "output_identity_unavailable",
            "The output identity could not be established",
            details=(
                ("output_path", str(target)),
                (
                    "reason",
                    str(
                        getattr(error, "reason_code", None)
                        or "identity_inspection_failed"
                    ),
                ),
            ),
        ) from None
    if _identities_overlap(target_identity, source_identity):
        raise OperationFailure(
            "output_matches_source",
            (
                "The output document is the Project this invocation opened; "
                "headless edit never rewrites its source"
            ),
            details=(
                ("output_path", str(target_identity.publication_path)),
                ("source_path", str(source_identity.publication_path)),
            ),
        )


def _identities_overlap(left: object, right: object) -> bool:
    left_object = getattr(left, "object_key", None)
    right_object = getattr(right, "object_key", None)
    return getattr(left, "location_key", None) == getattr(
        right, "location_key", None
    ) or (
        left_object is not None
        and right_object is not None
        and left_object == right_object
    )


def _save_as(
    opened: OpenProject,
    output: Path,
    replace_existing: bool,
) -> str:
    state = opened.workspace.observe()
    tab = next(
        (item for item in state.tabs if item.tab_id == opened.tab.tab_id),
        None,
    )
    if tab is None:
        raise OperationFailure(
            "project_tab_missing",
            "The opened Project tab no longer exists",
        )
    target = Path(output).expanduser().resolve()
    result = opened.workspace.save_project_as(
        SaveWorkspaceProjectAsRequest(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            target=target,
            replace_existing=replace_existing,
            expected_tab_revision=tab.tab_revision,
            expected_session_revision=tab.session_revision,
            expected_project_revision=tab.project_revision,
        )
    )
    if result.status is not WorkspaceLifecycleResultStatus.COMMITTED:
        error = result.error
        code = "project_save_failed"
        message = "The Project could not be saved"
        if error is not None:
            error_code = getattr(error, "code", None)
            if isinstance(error_code, str):
                code = error_code
            elif error_code is not None:
                code = str(getattr(error_code, "value", error_code))
            message = getattr(error, "message", None) or message
        raise OperationFailure(
            code,
            message,
            details=(("output_path", str(target)),),
        )
    if not target.is_file():
        raise OperationFailure(
            "project_save_failed",
            "The saved Project file is missing after publication",
            details=(("output_path", str(target)),),
        )
    return str(target)


# --------------------------------------------------------------------------
# preview / export
# --------------------------------------------------------------------------


def preview_frame(request: PreviewFrameRequest) -> PreviewFrameResult:
    opened = open_project(request.project)
    observation = opened.session.observe()
    project = observation.project
    if project is None:
        raise OperationFailure("project_not_open", "The Project session is not open")
    rate = project.sequence.program_settings.edit_rate
    at = time_of(request.timeline_frame, rate)
    rendered = render_program_frame(
        project,
        at=at,
        session_id=opened.tab.session_id,
        project_revision=observation.editing.version.project_revision,
    )
    return write_preview_png(
        rendered,
        request.output,
        timeline_frame=request.timeline_frame,
        replace_existing=request.replace_existing,
    )


def export_video(
    request: ExportRequest,
    *,
    cancel: Event | None = None,
) -> ExportResult:
    opened = open_project(request.project)
    observation = opened.session.observe()
    project = observation.project
    if project is None:
        raise OperationFailure("project_not_open", "The Project session is not open")
    rate = project.sequence.program_settings.edit_rate
    correlation = ProgramInputCorrelation(
        opened.tab.session_id,
        project.id,
        project.sequence.id,
        project.timeline.id,
        observation.editing.version.project_revision,
        create_project_semantic_snapshot(project),
    )
    if request.start_frame is None and request.end_frame is None:
        program = evaluate_full_program(project, correlation=correlation)
        delivery_range = DeliveryRange(DeliveryRangeScope.FULL)
    else:
        start = request.start_frame or 0
        end = request.end_frame
        if end is None:
            end = frames_of(project.timeline.duration, rate)
        if end <= start:
            raise OperationFailure(
                "export_range_invalid",
                "The export range end must be after its start",
                details=(("start_frame", str(start)), ("end_frame", str(end))),
            )
        program = evaluate_program_range(
            project,
            correlation=correlation,
            request=ProgramRangeRequest(
                time_of(start, rate),
                time_of(end - start, rate),
            ),
        )
        delivery_range = DeliveryRange(DeliveryRangeScope.EXPLICIT, start, end)
    if not isinstance(program, ProgramEvaluationSuccess):
        raise OperationFailure(
            _program_issue(program).code,
            _program_issue(program).message,
        )
    preset = _preset()
    layout = _delivery_layout(request.output)
    replaced = Path(layout.video_path).exists()
    if replaced and not request.replace_existing:
        raise OperationFailure(
            "export_target_exists",
            "The export target already exists",
            details=(("output_path", layout.video_path),),
        )
    frozen = freeze_delivery_request(
        project=project,
        program=program,
        settings=preset.settings,
        preset=preset,
        requested_range=delivery_range,
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
        sidecar_target_observation=observe_local_file(layout.sidecar_path),
        tab_id=opened.tab.tab_id,
        session_id=opened.tab.session_id,
        runtime_id=opened.tab.runtime_id,
        runtime_generation=opened.tab.runtime_generation,
        project_revision=observation.editing.version.project_revision,
        project_name=project.name,
        project_dirty=observation.state.is_dirty,
        project_path=str(opened.tab.path),
    )
    job_id = f"headless-export-{uuid4().hex}"
    coordinator = ExportCoordinator(
        backend=PyAVExportBackend(),
        profile_family=STANDARD_H264_SDR_V2,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    try:
        coordinator.start(
            program=frozen.program,
            target_path=frozen.video_target_path,
            target_observation=frozen.video_target_observation,
            plan=frozen.plan,
            job_id=job_id,
        )
        terminal = _await_export(coordinator, request.timeout_seconds, cancel)
        receipt = coordinator.receipt
    finally:
        coordinator.close()
    if terminal.status is ExportStatus.CANCELLED:
        raise OperationFailure(
            "export_cancelled",
            "The export was cancelled",
            details=(("job_id", job_id),),
        )
    if terminal.status is not ExportStatus.COMPLETED:
        error = terminal.error
        code = getattr(getattr(error, "code", None), "value", None) or (
            "export_failed"
        )
        message = getattr(error, "message", None) or (
            "The export did not complete"
        )
        raise OperationFailure(str(code), str(message), details=(("job_id", job_id),))
    if receipt is None or not Path(receipt.target_path).is_file():
        raise OperationFailure(
            "export_artifact_missing",
            "The export reported success without a published file",
            details=(("job_id", job_id),),
        )
    return ExportResult(
        output_path=str(Path(receipt.target_path).resolve()),
        video_frame_count=frozen.plan.video_frame_count,
        replaced_existing=replaced,
    )


def _await_export(
    coordinator: ExportCoordinator,
    timeout_seconds: float,
    cancel: Event | None,
):
    deadline = monotonic() + timeout_seconds
    cancelled = False
    while True:
        state = coordinator.state
        if state.status in {
            ExportStatus.COMPLETED,
            ExportStatus.CANCELLED,
            ExportStatus.ERROR,
            ExportStatus.CLOSED,
        }:
            return state
        if cancel is not None and cancel.is_set() and not cancelled:
            cancelled = True
            coordinator.cancel()
        if monotonic() >= deadline:
            coordinator.cancel()
            raise OperationFailure(
                "export_timeout",
                "The export did not reach a terminal state in time",
                details=(("timeout_seconds", str(timeout_seconds)),),
            )
        Event().wait(0.02)


def _preset():
    for preset in BUILTIN_DELIVERY_PRESETS:
        if preset.preset_id == HIGH_QUALITY_MASTER_PRESET_ID:
            return preset
    raise OperationFailure(
        "export_preset_missing",
        "The built-in high quality master preset is unavailable",
    )


def _delivery_layout(output: Path) -> DeliveryTargetLayout:
    target = Path(output).expanduser()
    if target.suffix.lower() != ".mp4":
        raise OperationFailure(
            "export_target_invalid",
            "An export target must be an .mp4 file",
            details=(("output_path", str(target)),),
        )
    resolved = target.resolve()
    if not resolved.parent.is_dir():
        raise OperationFailure(
            "export_target_invalid",
            "The export target directory does not exist",
            details=(("output_path", str(resolved)),),
        )
    return DeliveryTargetLayout(str(resolved.parent), resolved.stem)


_ADMISSION_TIMEOUT_SECONDS = 300.0


def _new_id(kind: str) -> str:
    return _EDIT_IDS.format(kind=kind, token=uuid4().hex[:16])


__all__ = (
    "EDIT_HISTORY_NAME",
    "edit_project",
    "export_video",
    "inspect_project",
    "operation_catalog",
    "preview_frame",
    "validate_project",
)
