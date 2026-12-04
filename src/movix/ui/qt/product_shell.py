from __future__ import annotations

import os
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Callable
from uuid import uuid4
from weakref import ref

from shiboken6 import isValid

try:
    from PySide6.QtCore import (
        QCoreApplication,
        QStandardPaths,
        QElapsedTimer,
        QEvent,
        QEventLoop,
        QPointF,
        QT_TRANSLATE_NOOP,
        QTimer,
        Qt,
        QUrl,
        Signal,
    )
    from PySide6.QtGui import (
        QAction,
        QActionGroup,
        QCloseEvent,
        QCursor,
        QDesktopServices,
        QKeySequence,
    )
    from PySide6.QtWidgets import (
        QApplication,
        QDialog,
        QFileDialog,
        QInputDialog,
        QLabel,
        QLineEdit,
        QMainWindow,
        QMenu,
        QPushButton,
        QSizePolicy,
        QStackedWidget,
        QStatusBar,
        QTabWidget,
        QToolButton,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app._ai_provider import AiProviderGateway

from movix.app._ai_candidate_plan import (
    AiCandidateError,
    AiCandidateErrorCode,
    AiCandidatePlan,
    AiCandidateSnapshot,
    build_candidate_edit_request,
    candidate_preview_project,
    refresh_candidate_plan,
    resolve_candidate_snapshot,
    validate_candidate_against,
)
from movix.app._ai_chat_edit import AiChatEditLocalContext, AiChatEditPlan
from movix.app._ai_incremental_candidate import AiIncrementalPlan
from movix.app._transition_admission import (
    TransitionMediaAdmissionDelivery,
    TransitionMediaAdmissionLifecycle,
    TransitionMediaAdmissionRunner,
    begin_transition_media_admission,
    prepare_transition_media_admission,
)
from movix.editing import AddTimelineTransitionEdit
from movix.app import (
    ApplyAiCandidateCommandPayload,
    ApplyAiIncrementalCandidatePayload,
    AddCaptionCueCommandPayload,
    apply_media_validation_update,
    media_validation_candidate_is_admissible,
    media_validation_failure_update,
    AudioAnalysisOwner,
    AudioAnalysisRejection as _AudioAnalysisRejection,
    analysis_cancellation,
    plan_element_loudness_job,
    ApplyClipAnimationPresetCommandPayload,
    ClipAnimationPreset,
    ClipCopyCapture,
    ClipPasteAdmissionDelivery,
    ClipPasteAdmissionLifecycle,
    ClipPasteAdmissionRunner,
    ClipPasteKind,
    MediaAuditionRejection,
    MediaFavoritesOwner,
    PasteClipsCommandPayload,
    begin_clip_paste_admission,
    capture_clip_copy,
    clip_paste_observation_scope,
    prepare_clip_paste_admission,
    MoveGraphicsObjectCommandPayload,
    TrimGraphicsObjectCommandPayload,
    AddCaptionTrackCommandPayload,
    AddMarkerCommandPayload,
    AddTimelineTransitionCommandPayload,
    AddTrackCommandPayload,
    CaptionImportCommandPayload,
    CaptionImportOwner,
    CaptionImportRequest,
    CaptionSidecarCommandPayload,
    CommandDialogCancelledPayload,
    CommandId,
    CommandResultStatus,
    CommandShellEffect,
    CommandShellEffectKind,
    CloseDirtyDecision,
    CloseProjectTabRequest,
    CloseTaskAction,
    CloseTaskDecision,
    ContinueWorkspaceLifecycleRequest,
    DeleteMarkerCommandPayload,
    DeleteTimelineTransitionCommandPayload,
    ExitAggregateDecision,
    ExitTabDecision,
    ExitWorkspaceRequest,
    ExportSlotStatus,
    ExportStartCommandPayload,
    FocusScope,
    MediaCreateBinCommandPayload,
    MediaDeleteBinCommandPayload,
    MediaDragIdentity,
    MediaDropEvaluation,
    MediaDropNewTrack,
    MediaImportConfirmation,
    MediaMoveAssetsCommandPayload,
    MediaRelinkConfirmation,
    MediaRemoveAssetConfirmation,
    MediaRenameBinCommandPayload,
    MediaReplaceConfirmation,
    MediaSetAssetMetadataCommandPayload,
    MediaStreamReselectConfirmation,
    MergeCaptionCuesCommandPayload,
    MonitorGraphicsDraft,
    evaluate_media_bin_deletion,
    PlaceCommandPayload,
    MoveMarkerCommandPayload,
    NewWorkspaceProjectRequest,
    OpenWorkspaceProjectRequest,
    ProjectTabStatus,
    ProjectTabState,
    ProjectSessionErrorCode,
    PlaybackStatus,
    ProjectRecoveryOwner,
    RecoveryIssueCode,
    RecoveryProtectionState,
    RecoverySource,
    RestoreRecoveredProjectRequest,
    RecordRange,
    RecolorMarkerCommandPayload,
    RemoveCaptionCuesCommandPayload,
    RemoveCaptionTrackCommandPayload,
    RemoveTrackCommandPayload,
    RenameMarkerCommandPayload,
    RenameTrackCommandPayload,
    ReorderTrackCommandPayload,
    ReplaceCaptionFontCommandPayload,
    SelectionSummary,
    SetCaptionCueCommandPayload,
    SetAudioMixCommandPayload,
    SetCaptionLanguageCommandPayload,
    SetCaptionStyleCommandPayload,
    SetClipMuteCommandPayload,
    CoverFrameError,
    CoverFrameImage,
    CoverFrameState,
    CoverFrameStore,
    default_cover_frame_store,
    evaluate_cover_frame,
    publish_cover_frame_image,
    read_cover_frame_image,
    SetMainCaptionTrackCommandPayload,
    SplitCaptionCueCommandPayload,
    BatchClipKeyframeCommand,
    BatchClipTransformCommand,
    SetClipBlendModeCommandPayload,
    SetClipMirrorCommandPayload,
    SetClipSpeedCommandPayload,
    CreateFreezeFrameCommandPayload,
    SetClipColorCommandPayload,
    SetClipLutCommandPayload,
    SetSequenceCoverFrameCommandPayload,
    ClearSequenceCoverFrameCommandPayload,
    SetClipOpacityCommandPayload,
    SetClipsTransformCommandPayload,
    SetClipTransformCommandPayload,
    SetVideoColorInterpretationCommandPayload,
    AddClipKeyframeCommandPayload,
    UpdateClipKeyframeCommandPayload,
    MoveClipKeyframeCommandPayload,
    SetClipKeyframeInterpolationCommandPayload,
    RemoveClipKeyframeCommandPayload,
    ResetClipCompositingCommandPayload,
    AddClipEffectCommandPayload,
    MoveClipEffectCommandPayload,
    RemoveClipEffectCommandPayload,
    RemoveVideoColorInterpretationCommandPayload,
    RemoveClipEffectMaskCommandPayload,
    ResetClipEffectCommandPayload,
    ResetClipEffectMaskCommandPayload,
    SetClipEffectEnabledCommandPayload,
    SetClipEffectMaskCommandPayload,
    SetClipEffectParamsCommandPayload,
    SetClipEffectRangeCommandPayload,
    DetachClipCommandPayload,
    SetMainMediaTrackCommandPayload,
    SetTrackLockCommandPayload,
    SetTrackMuteCommandPayload,
    SetTrackSoloCommandPayload,
    SetTrackSyncLockCommandPayload,
    UpdateTimelineTransitionCommandPayload,
    TargetPatchBlocker,
    TargetPatchBlockerCode,
    SaveWorkspaceProjectAsRequest,
    SaveWorkspaceProjectRequest,
    SwitchCurrentTabRequest,
    Workspace,
    WorkspaceCommandInvocation,
    WorkspaceCommandContinuation,
    WorkspaceCommandOrigin,
    WorkspaceCommandResult,
    WorkspaceCommandRouter,
    WorkspaceCommandStateSnapshot,
    WorkspaceCommandTarget,
    WorkspaceLifecycleResult,
    WorkspaceLifecycleResultStatus,
    WorkspaceState,
    WorkspaceStatus,
    WorkspaceLifecycleContinuation,
    WorkspaceLifecyclePendingKind,
    WorkspaceOperationError,
    WorkspaceOperationErrorCode,
    WorkspaceOperationPhase,
)
from movix.app.voiceover import (
    VoiceoverCommitRequest,
    VoiceoverOwner,
    VoiceoverRecorder,
    VoiceoverRecordingError,
    admit_voiceover_audio,
    plan_voiceover_placement,
)
from movix.app.workspace_commands import CommandState
from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackTargetKind,
)
from movix.app.media_removal import evaluate_media_asset_removal
from movix.app.magnetic import (
    magnetic_boundary,
    media_drop_time,
    plan_magnetic_insert,
)
from movix.core import (
    AnimatableParameter,
    AudioElementMix,
    create_cover_content_digest,
    ClipBlendMode,
    ClipEffectKind,
    AudioStream,
    CoreError,
    ElementKind,
    FrameRate,
    ClipColorAdjustments,
    ClipCreativeLut,
    ColorInterpretationOrigin,
    KeyframeInterpolation,
    MarkerColor,
    MediaValidationFailure,
    PositionValue,
    Time,
    TimeRange,
    TransitionAlignment,
    TransitionKind,
    TrackKind,
    VideoColorInterpretation,
    VideoStream,
)
from movix.export import ExportTargetObservationError, observe_local_file
from movix.media import (
    ColorReadinessState,
    MediaObservationScope,
    VideoColorState,
    default_proxy_cache_root,
    derive_color_interpretation,
    observe_video_color,
    resolve_color_readiness,
)
from movix.ui import SplitClipIntent
from movix.app.batch_transform import (
    BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME,
    BATCH_TRANSFORM_DEGENERATE_GESTURE,
    BATCH_TRANSFORM_MEMBER_NOT_VISIBLE,
    BATCH_TRANSFORM_NO_TARGET,
    BATCH_TRANSFORM_POSITION_OUT_OF_RANGE,
    BATCH_TRANSFORM_SCALE_OUT_OF_RANGE,
    BATCH_TRANSFORM_TRACK_LOCKED,
    BatchFitGesture,
    BatchTransformPlan,
    ClipFitMode,
    plan_batch_transform,
)
from movix.app.canvas_selection import build_canvas_selection_projection
from movix.app.clip_compositing import (
    build_clip_compositing_projection,
    clip_local_time,
)
from movix.app.clip_color import ClipColorTarget, build_clip_color_target
from movix.app.clip_lut import build_clip_lut_target
from movix.app.clip_keyframes import build_clip_keyframe_projection_for_clip
from movix.ui._compositing_editor import (
    CLIP_ALIGNMENT_NOT_VISIBLE,
    CLIP_ALIGNMENT_POSITION_OUT_OF_RANGE,
    ClipAlignment,
    alignment_transform,
)
from movix.ui._keyframe_editor import ANIMATABLE_PARAMETERS

_RETRY_OVERWRITE_DECLINED = object()

#: The automatic Apply of an Assistant edit task lost its authorization
#: before its one editing transaction. Nothing was written and nothing has to be
#: reported: the panel already shows the phase the user chose, and the candidate
#: itself stays available for an explicit Apply.
_AI_APPLY_WITHDRAWN = object()


def _chat_edit_transitions(plan: object) -> tuple[object, ...]:
    """The Timeline transitions one Direct edit adds, in batch order."""

    edits = getattr(plan, "edits", ())
    return tuple(
        edit.transition
        for edit in edits
        if isinstance(edit, AddTimelineTransitionEdit)
    )

#: Bounded coalescing window for the session-only monitor draft echo. A change
#: opens the window; later changes only replace the pending value, and the newest
#: value is consumed no later than one window after it opened.
_MONITOR_DRAFT_WINDOW_MS = 120
# Bounded poll for the voiceover admission worker (probe + Asset build).
_VOICEOVER_ADMISSION_POLL_MS = 40

_MARKER_COLOR_ACTIONS: dict[str, MarkerColor] = {
    "color_default": MarkerColor.DEFAULT,
    "color_red": MarkerColor.RED,
    "color_amber": MarkerColor.AMBER,
    "color_green": MarkerColor.GREEN,
    "color_blue": MarkerColor.BLUE,
    "color_violet": MarkerColor.VIOLET,
    "color_magenta": MarkerColor.MAGENTA,
}
from movix.ui.viewmodel.timeline import _effect_overlay_identity
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderProjectionOwner,
    _TimelineViewportProposal,
)
from ._timeline_quick_adapter import (
    TIMELINE_FOCUS_SHORTCUTS,
    _AudioLevelEditRequest,
    _BladeSplitRequest,
    _CaptionCueEditRequest,
    _TimelineQuickAdapter,
    _TrackHeaderAction,
    _TrackHeaderIntent,
    _TransitionDropCandidate,
)
from ._shortcut_reference import _ShortcutRow, _open_shortcut_reference
from .export_panel import ExportPanel
from .preview_panel import ReferencePreviewPanel
from .source_monitor_panel import SourceMonitorPanel
from ._workspace_source import (
    DropAdmissionToken,
    InsertAdmissionToken,
    OverwriteAdmissionToken,
    _WorkspaceSourceRuntime,
)
from ._workspace_export import _WorkspaceExportRuntime, _stable_export_message
from movix.export import (
    DeliveryPresetLibrary,
    DeliveryTargetKind,
    DeliveryTaskState,
    delivery_target_layout_for,
    DeliveryPresetStore,
    DeliverySummaryStore,
    DeliveryTargetLayout,
    DeliveryTargetKind,
    DeliveryTaskOwner,
    observe_local_file,
)
from ._media_bin_dialogs import (
    MediaAssetInfoDialog,
    MediaBinDeletionDialog,
    MediaBinNameDialog,
)
from ._media_drag_preview import _MediaDragPreview
from ._media_panel_grid import _MediaCardContent
from ._workspace_media_import import MediaImportReviewDialog
from ._workspace_media_panel import (
    MEDIA_BIN_SCOPE_UNCLASSIFIED,
    _WorkspaceMediaPanelRuntime,
)
from ._workspace_media_validation import _WorkspaceMediaValidationRuntime
from ._workspace_media_relink import MediaRelinkReviewDialog
from ._workspace_media_removal import MediaAssetRemovalDialog
from ._workspace_media_replace import MediaReplaceReviewDialog
from ._workspace_media_reselect import MediaStreamReselectReviewDialog
from .media_audition import QtMediaAuditionRuntime
from ._workspace_preview import _WorkspacePreviewRuntime
from ._workspace_timeline_resource import _WorkspaceTimelineResourceRuntime
from ._workspace_command_effect_executor import _WorkspaceCommandEffectExecutor
from ._workspace_command_interaction import _WorkspaceCommandInteraction
from ._workspace_shortcuts import (
    BLADE_TOOL,
    FOCUS_ASSISTANT,
    FOCUS_INSPECTOR,
    FOCUS_MEDIA,
    FOCUS_TIMELINE,
    GO_END,
    GO_START,
    MARK_IN,
    MARK_OUT,
    MUTE_CLIP,
    NEXT_FRAME,
    PREVIOUS_FRAME,
    RECORD_IN,
    RECORD_OUT,
    RESET_MONITOR_ZOOM,
    SELECT_TOOL,
    TOGGLE,
    WORKSPACE_SHORTCUTS,
    _WorkspaceKeyRouter,
    scope_note_for,
)
from ._audio_mix_panel import _AudioMixPanel
from .audio_analysis import QtAudioAnalysisPort
from ._cover_frame_panel import CoverFramePanel
from ._voiceover_panel import _VoiceoverPanel
from .recording_capture import QtVoiceoverAudition, QtVoiceoverCapturePort
from ._caption_import_dialog import _CaptionImportDialog
from ._animation_sticker_panel import AnimationStickerPanel
from ._graphics_panel import _GraphicsPanel
from ._caption_panel import _CaptionPanel
from ._transition_inspection_panel import (
    _TransitionCommitRequest,
    _TransitionInspectionPanel,
)
from movix.app._transition_inspection import _inspect_transition
from ._workspace_program_settings import _ProgramSettingsPanel
from ._workspace_new_project import _NewProjectDialog
from ._recent_thumbnails import _RecentThumbnailSource
from ._recent_projects import (
    _RecentProjectEntryState,
    _entry_state,
    _recent_projects_for_current_application,
)
from ._workspace_history import _HistoryDialog
from ._workspace_layout import _WorkspaceLayout
from movix.app.workspace_commands import (
    CommandReasonCode,
    InsertCommandPayload,
    place_payload_from_drop_plan,
    _TabProjection,
    _WorkspaceDiagnosticCorrelation,
    _clip_mute_audio_targets,
    _workspace_caught_error_text,
    _workspace_owner_error_text,
    _workspace_user_error_text,
)
from ._workspace_exit_driver import _ExitJob, _ExitJobKind, _WorkspaceExitDriver
from ._workspace_exit_dialog import _WorkspaceExitDialog
from ._message_dialog import _DialogAction, _MessageDialog
from ._diagnostics_dialog import _DiagnosticsDialog
from ._project_recovery_binding import _project_recovery_root
from ._recovery_dialog import _RecoveryDialog, _recovery_group_labels
from ._welcome_page import _WelcomePage, _WelcomeRecoveryEntry
from ._window_chrome import _WindowChrome
from ._workspace_lifecycle_driver import (
    _LifecycleJob,
    _LifecycleJobKind,
    _WorkspaceLifecycleDriver,
)
from .semantic_theme import _QtSemanticThemeOwner
from movix.app.workspace_timeline_drag import (
    _WorkspaceTimelineDragBinding,
    _WorkspaceTimelineDragOwner,
)


def _project_main_track_id(project: object) -> str | None:
    """Return the persistent main Media Track identity."""

    sequence = getattr(project, "sequence", None)
    return getattr(sequence, "main_media_track_id", None)


def _timeline_clip(project: object, clip_id: str) -> object | None:
    """Look up a Clip on either Project model without a v0.4-only API."""

    if project is None:
        return None
    timeline = getattr(project, "timeline", None)
    getter = getattr(timeline, "get_clip", None) or getattr(
        timeline, "get_item", None
    )
    if getter is None:
        return None
    try:
        return getter(clip_id)
    except Exception:
        return None


_DETACH_ELEMENT_KIND_TEXT: dict[str, str] = {
    "video": QT_TRANSLATE_NOOP("WorkspaceWindow", "Video"),
    "audio": QT_TRANSLATE_NOOP("WorkspaceWindow", "Audio"),
    "subtitle": QT_TRANSLATE_NOOP("WorkspaceWindow", "Subtitle"),
}


def _detach_element_label(window: object, element: object) -> str:
    """Stable, translatable Detach submenu label for one Clip element."""

    kind = getattr(getattr(element, "kind", None), "value", "element")
    if kind == "subtitle":
        text = getattr(element, "text", "")
        if isinstance(text, str) and text.strip():
            return window.tr("Detach subtitle: {text}").format(text=text)
    source = _DETACH_ELEMENT_KIND_TEXT.get(kind)
    label = window.tr("Element") if source is None else window.tr(source)
    return window.tr("Detach {kind}").format(kind=label)


def _timeline_clip_muted(project: object, clip_id: str) -> bool:
    if project is None:
        return False
    try:
        item = project.timeline.get_item(clip_id)
    except AttributeError:
        try:
            clip = project.timeline.get_clip(clip_id)
        except CoreError:
            return False
        return any(
            bool(getattr(element, "muted", False))
            for element in clip.elements
        )
    except CoreError:
        return False
    return bool(getattr(item, "muted", False))


def _product_owner_error_text(error: object) -> str:
    if getattr(error, "owner", None) == "export":
        code = getattr(error, "code", None)
        code_value = code if isinstance(code, str) else getattr(code, "value", None)
        phase = getattr(error, "phase", "")
        if isinstance(code_value, str):
            return _stable_export_message(
                code_value,
                phase if isinstance(phase, str) else "",
            )
    return _workspace_owner_error_text(error)


def _media_drop_dispatch_failure_reason(result: WorkspaceCommandResult) -> str:
    """Return one bounded stable code for a non-executed Media drop dispatch.

    A drop that passed fresh admission can still be refused by the command gate,
    by the editing/Core owner or by an otherwise-unexpected result. Those
    classes stay distinguishable because their codes come from disjoint owners.
    Only stable identifiers leave this helper; the Diagnostics family keeps a
    mirrored closed set, and a caller that still cannot record the row falls
    back to ``dispatch_failed`` instead of losing it.
    """

    rejection = result.command_rejection
    if rejection is not None:
        return rejection.code.value
    owner_error = result.owner_error
    if owner_error is not None:
        for key, value in owner_error.details:
            if key == "cause_code" and isinstance(value, str) and value:
                return value
        if isinstance(owner_error.code, str) and owner_error.code:
            return owner_error.code
    edit = result.project_edit_result
    if edit is not None and edit.error is not None:
        cause = edit.error.cause_code or edit.error.details.get("core_code")
        if isinstance(cause, str) and cause:
            return cause
        code = edit.error.code
        value = getattr(code, "value", None)
        return value if isinstance(value, str) and value else str(code)
    return "dispatch_failed"


_CLIP_COMMAND_IDS = frozenset(
    {
        CommandId.EDIT_COPY,
        CommandId.EDIT_PASTE,
        CommandId.EDIT_DUPLICATE,
    }
)

# Source placement commands report Core/editing rejections through the same
# status surface, but their causes are the placement ones (the frozen source
# window and the target program position), not the Clip-copy vocabulary above.
_PLACEMENT_COMMAND_IDS = frozenset(
    {
        CommandId.EDIT_APPEND,
        CommandId.EDIT_INSERT,
        CommandId.EDIT_OVERWRITE,
        CommandId.EDIT_PLACE,
    }
)

# Closed vocabulary: only the typed cause codes below get placement-specific
# user text. Anything else keeps the owner-provided message instead of a guess.
_PLACEMENT_CAUSE_TEXT: dict[str, str] = {
    "frame_misaligned": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The source range does not align to the sequence edit rate. Clear the "
        "Source In/Out marks to use the whole clip, or mark a whole number of "
        "edit frames.",
    ),
}

_CLIP_COMMAND_REASON_TEXT: dict[str, str] = {
    "clipboard_empty": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Copy a Timeline clip first.",
    ),
    "clipboard_source_mismatch": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied clips belong to another tab or project.",
    ),
    "paste_track_missing": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track no longer exists.",
    ),
    "paste_before_zero": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The paste would start before the beginning of the Timeline.",
    ),
    "paste_time_misaligned": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The paste does not land on an edit frame.",
    ),
    "selection_stale": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Select at least one Timeline clip first.",
    ),
    "track_locked": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track is locked.",
    ),
    "track_type_mismatch": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track cannot hold this clip.",
    ),
    "clip_overlap": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The clips would overlap existing Timeline clips.",
    ),
    "transition_conflict": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition cannot bind its clips.",
    ),
    "target_project_closed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Open the project again first.",
    ),
    "paste_target_missing": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Set one target Media track first.",
    ),
    "paste_target_ambiguous": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Select exactly one target Media track.",
    ),
    "paste_target_track_missing": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track cannot hold this paste group.",
    ),
    "paste_target_locked": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track is locked.",
    ),
    "paste_target_incompatible": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track cannot hold this clip.",
    ),
    "paste_target_changed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track changed. Paste again.",
    ),
    "transition_admission_required": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Verify the copied transition media first.",
    ),
    "transition_admission_stale": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The transition verification is stale. Paste again.",
    ),
    "command_state_stale": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The project changed. Paste again.",
    ),
    "media_revision_changed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The source media changed during verification.",
    ),
    "transition_decode_failed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The transition handle frames could not be decoded.",
    ),
    "transition_handle_out_of_range": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition exceeds the available handles.",
    ),
    "insufficient_handles": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition exceeds the available handles.",
    ),
    "paste_admission_observation_failed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition media could not be verified.",
    ),
    "paste_admission_handle_failed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition handles could not be verified.",
    ),
    "paste_admission_worker_unavailable": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Transition verification is unavailable. Retry the paste.",
    ),
    "cancelled": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Transition verification was cancelled.",
    ),
    "stale": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Transition verification was cancelled.",
    ),
    "closed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Transition verification was cancelled.",
    ),
    "media_file_missing": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition source is missing.",
    ),
    "media_offline": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition source is offline.",
    ),
    "stream_facts_changed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The source stream changed during verification.",
    ),
    "observation_failed": QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The copied transition media could not be verified.",
    ),
}


def _clip_command_reason(details: object) -> str | None:
    """Return the typed reason detail of one Clip command rejection."""

    try:
        pairs = tuple(details)  # type: ignore[arg-type]
    except TypeError:
        return None
    for name, value in pairs:
        # The router command-state gate reports "reason_code" while the Clip
        # planner reports "reason"; both use the same closed vocabulary.
        if name in ("reason", "reason_code") and isinstance(value, str) and value:
            return value
    return None


def _clip_admission_failure_text(delivery: object) -> str:
    """Localized user text for one failed or cancelled paste admission."""

    failure = getattr(delivery, "failure", None)
    detail = getattr(delivery, "failure_detail", None)
    candidates = []
    if isinstance(detail, str) and detail:
        candidates.append(detail)
    value = getattr(failure, "value", None)
    if isinstance(value, str) and value:
        candidates.append(value)
    for candidate in candidates:
        text = _CLIP_COMMAND_REASON_TEXT.get(candidate)
        if text is not None:
            return QCoreApplication.translate("WorkspaceWindow", text)
    return QCoreApplication.translate(
        "WorkspaceWindow",
        "The copied transition media could not be verified.",
    )


def _clip_command_reason_text(reason: str) -> str:
    """Localized user text for one typed Clip command reason code."""

    text = _CLIP_COMMAND_REASON_TEXT.get(reason)
    if text is None:
        return reason
    return QCoreApplication.translate("WorkspaceWindow", text)


def _placement_cause_text(
    command_id: CommandId,
    cause_code: str | None,
) -> str | None:
    """Localized user text for one placement command rejection cause.

    ``None`` means the caller keeps the owner-provided message.
    """

    if command_id not in _PLACEMENT_COMMAND_IDS:
        return None
    if not isinstance(cause_code, str):
        return None
    text = _PLACEMENT_CAUSE_TEXT.get(cause_code)
    if text is None:
        return None
    return QCoreApplication.translate("WorkspaceWindow", text)


def _timeline_command_rejection_code(result: WorkspaceCommandResult) -> str | None:
    """Return the existing typed command code for Timeline card feedback."""

    if result.command_rejection is not None:
        return result.command_rejection.code.value
    if result.continuation_rejection is not None:
        return result.continuation_rejection.code.value
    if result.owner_error is not None:
        return result.owner_error.code
    edit = result.project_edit_result
    if edit is not None and edit.error is not None:
        return edit.error.cause_code or edit.error.code.value
    return None


def _clip_copy_span_text(
    capture: ClipCopyCapture,
    edit_rate: object,
) -> str:
    """Observer-facing time span of one copy cache, in Sequence edit frames."""

    starts = [entry.clip.timeline_range.start for entry in capture.entries]
    ends = [entry.clip.timeline_range.end for entry in capture.entries]
    start = min(starts)
    end = max(ends)
    if edit_rate is None:
        return f"{start.to_fraction()} - {end.to_fraction()}"
    return (
        f"{_edit_frame_count(start, edit_rate)}f - "
        f"{_edit_frame_count(end, edit_rate)}f"
    )


def _edit_frame_count(value: object, edit_rate: object) -> int:
    position = value.to_fraction() * Fraction(  # type: ignore[attr-defined]
        edit_rate.numerator,  # type: ignore[attr-defined]
        edit_rate.denominator,  # type: ignore[attr-defined]
    )
    frames = position.numerator // position.denominator
    return max(0, frames)


def _caption_cue_rejection_code(result: WorkspaceCommandResult) -> str | None:
    """Return the exact Core cause of one rejected caption cue edit.

    A rejected caption edit carries the Core reason as the owner-error
    ``cause_code`` detail (or as the edit result's own cause), so the Timeline
    can show the precise reason (``caption_overlap``, ``frame_misaligned``,
    ``track_locked``) instead of only the generic transaction code. Recovery
    actions never parse message text, so the code is preferred.
    """

    owner_error = result.owner_error
    for name, value in getattr(owner_error, "details", ()) or ():
        if name == "cause_code" and isinstance(value, str) and value:
            return value
    edit = result.project_edit_result
    error = None if edit is None else edit.error
    if error is not None:
        cause = getattr(error, "cause_code", None)
        if isinstance(cause, str) and cause:
            return cause
        details = getattr(error, "details", None)
        if details is None:
            details = getattr(error, "_details", None)
        try:
            core_code = (
                None if details is None else details.get("core_code")
            )
        except (AttributeError, TypeError):
            core_code = None
        if isinstance(core_code, str) and core_code:
            return core_code
    return _timeline_command_rejection_code(result)


def _import_target_bin_id(runtime: object) -> str | None:
    """The bin an import started from this tab must file new Assets into.

    The Media Panel's browse scope is per-tab session state, so the composition
    root reads it exactly once when the review starts. Imported Assets carry
    that identity, and the single Project transaction rejects the whole batch if
    the bin was deleted in the meantime.
    """

    panel_runtime = getattr(runtime, "media_panel_runtime", None)
    if panel_runtime is None:
        return None
    return panel_runtime.selected_bin_id


def _same_import_target_revision(
    first: WorkspaceCommandTarget,
    second: WorkspaceCommandTarget,
) -> bool:
    """Allow modal state to refresh command revision, but reject edit drift."""

    return (
        first.tab_id == second.tab_id
        and first.session_id == second.session_id
        and first.runtime_id == second.runtime_id
        and first.runtime_generation == second.runtime_generation
        and first.expected_tab_revision == second.expected_tab_revision
        and first.expected_session_revision == second.expected_session_revision
        and first.expected_project_revision == second.expected_project_revision
        and first.expected_runtime_revision == second.expected_runtime_revision
    )


_COMMAND_REASON_USER_TEXT: dict[CommandReasonCode, str] = {
    CommandReasonCode.WORKSPACE_EXIT_PREPARING: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for Exit preparation to finish.",
    ),
    CommandReasonCode.WORKSPACE_EXITING: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for Exit to finish.",
    ),
    CommandReasonCode.WORKSPACE_CLOSED: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Open a project tab first.",
    ),
    CommandReasonCode.CURRENT_TAB_REQUIRED: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Open a project tab first.",
    ),
    CommandReasonCode.TARGET_NOT_READY: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for the project to finish loading.",
    ),
    CommandReasonCode.TARGET_SAVING: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for the current save to finish.",
    ),
    CommandReasonCode.TARGET_CLOSE_PREPARING: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Finish or cancel closing the tab first.",
    ),
    CommandReasonCode.TARGET_CLOSING: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for the tab to finish closing.",
    ),
    CommandReasonCode.TARGET_CLEAN: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Make a project change first.",
    ),
    CommandReasonCode.MODAL_ACTIVE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Close the active dialog first.",
    ),
    CommandReasonCode.TEXT_INPUT_ACTIVE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Finish text editing first.",
    ),
    CommandReasonCode.IME_COMPOSING: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Finish text composition first.",
    ),
    CommandReasonCode.TIMELINE_DRAG_ACTIVE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Finish the Timeline drag first.",
    ),
    CommandReasonCode.FOCUS_OUTSIDE_SCOPE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Focus the Timeline first.",
    ),
    CommandReasonCode.NO_SELECTION: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Select at least one Timeline clip first.",
    ),
    CommandReasonCode.CLIPBOARD_EMPTY: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Copy a Timeline clip first.",
    ),
    CommandReasonCode.PASTE_TARGET_MISSING: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Set one target Media track first.",
    ),
    CommandReasonCode.PASTE_TARGET_AMBIGUOUS: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Select exactly one target Media track.",
    ),
    CommandReasonCode.PASTE_TARGET_LOCKED: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track is locked.",
    ),
    CommandReasonCode.PASTE_TARGET_INCOMPATIBLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "The target track cannot hold this clip.",
    ),
    CommandReasonCode.NOT_LINKED: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Select a linked audio/video clip first.",
    ),
    CommandReasonCode.NOT_DETACHABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Select a multi-element clip first.",
    ),
    CommandReasonCode.NOTHING_TO_UNDO: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Make a project change first.",
    ),
    CommandReasonCode.NOTHING_TO_REDO: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Undo a project change first.",
    ),
    CommandReasonCode.PREVIEW_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Make the Preview available first.",
    ),
    CommandReasonCode.PREVIEW_CLOSED: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Open the Preview first.",
    ),
    CommandReasonCode.PREVIEW_ERROR: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Resolve the Preview error first.",
    ),
    CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for a Preview error first.",
    ),
    CommandReasonCode.TIMELINE_EMPTY: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Add at least one Timeline clip first.",
    ),
    CommandReasonCode.EXPORT_SLOT_BUSY: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for the active Export to finish.",
    ),
    CommandReasonCode.EXPORT_JOB_ACTIVE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait for the active Export to finish.",
    ),
    CommandReasonCode.EXPORT_JOB_INACTIVE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Start an Export first.",
    ),
    CommandReasonCode.EXPORT_CANCEL_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Wait until Export cancellation is available.",
    ),
    CommandReasonCode.EXPORT_RETRY_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Complete a failed Export first.",
    ),
    CommandReasonCode.EXPORT_OUTPUT_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Complete an Export first.",
    ),
    CommandReasonCode.RECENT_PROJECT_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Open a recent project first.",
    ),
    CommandReasonCode.FEATURE_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "This feature is unavailable in this build.",
    ),
    CommandReasonCode.COMMAND_STATE_STALE: QT_TRANSLATE_NOOP(
        "WorkspaceWindow",
        "Refresh the current command state first.",
    ),
}

if set(_COMMAND_REASON_USER_TEXT) != set(CommandReasonCode):
    raise RuntimeError("CommandReasonCode requires a Qt user-text mapping")


def _action_display_text(action: QAction) -> str:
    """Return one action's user-visible name without mnemonic or ellipsis."""

    return action.text().replace("&", "").replace("…", "").strip()


def _command_reason_text(reason_code: CommandReasonCode) -> str:
    """Localized user text for one typed command-gate reason."""

    return QCoreApplication.translate(
        "WorkspaceWindow",
        _COMMAND_REASON_USER_TEXT[reason_code],
    )


def _command_feedback_text(
    action: QAction,
    reason_code: CommandReasonCode | None,
) -> str:
    label = action.text().replace("&", "").replace("…", "")
    if reason_code is None:
        return label
    reason = _command_reason_text(reason_code)
    return f"{label} - {reason}"


# Explicit Timeline toolbar entries own their command context: activating one
# moves focus into the Timeline, so the reasons that merely report "input is
# owned elsewhere" must not disable the button (the activation transfers that
# ownership). Every other reason still disables it, and the shared QAction keeps
# its own strict focus-local state for the shortcut and the Product menu.
_TIMELINE_EDIT_TOOL_COMMANDS: tuple[tuple[str, CommandId], ...] = (
    ("split", CommandId.EDIT_SPLIT),
    ("delete", CommandId.EDIT_DELETE),
    ("copy", CommandId.EDIT_COPY),
    ("paste", CommandId.EDIT_PASTE),
    ("duplicate", CommandId.EDIT_DUPLICATE),
)
# The Program canvas context menu offers only the actions that act on the
# current explicit selection. Track-order commands (front/back) are deliberately
# absent: the Movix Track order is not an element ``trackIndex``.
_CANVAS_CONTEXT_ACTION_KEYS: tuple[tuple[str, str], ...] = (
    ("copy", "movix-canvas-context-copy"),
    ("duplicate", "movix-canvas-context-duplicate"),
    ("delete", "movix-canvas-context-delete"),
)
_TIMELINE_EDIT_TOOL_OWNERSHIP_REASONS: frozenset[CommandReasonCode] = frozenset({
    CommandReasonCode.FOCUS_OUTSIDE_SCOPE,
    CommandReasonCode.TEXT_INPUT_ACTIVE,
})


def _timeline_tool_projection(
    action: QAction,
    state: CommandState,
) -> tuple[bool, str]:
    """Return the entry's own enabled/feedback projection for one button."""

    enabled = state.enabled
    reason_code = state.reason_code
    if reason_code in _TIMELINE_EDIT_TOOL_OWNERSHIP_REASONS:
        enabled = True
        reason_code = None
    return enabled and state.visible, _command_feedback_text(
        action, reason_code
    )


class _ProjectPathStatusLabel(QLabel):
    """Show the exact project path, elided from the left when space is short.

    The full path stays in the tooltip and in the selectable path text, so a
    narrow window never hides which file the current tab belongs to.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("", parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        self.setMinimumWidth(0)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._path_text = ""

    @property
    def path_text(self) -> str:
        return self._path_text

    def set_path(self, path: str) -> None:
        self._path_text = path
        self.setToolTip(path)
        self._apply_elided_text()

    def resizeEvent(self, event: QEvent) -> None:
        super().resizeEvent(event)
        self._apply_elided_text()

    def _apply_elided_text(self) -> None:
        if not self._path_text:
            self.setText("")
            return
        metrics = self.fontMetrics()
        available = max(0, self.width() - 8)
        elided = metrics.elidedText(
            self._path_text,
            Qt.TextElideMode.ElideLeft,
            available,
        )
        file_name = self._path_text.replace("\\", "/").rsplit("/", 1)[-1]
        if file_name and not elided.endswith(file_name):
            # Keep the file name readable: the directory prefix is what the
            # user can drop first.
            elided = metrics.elidedText(
                file_name,
                Qt.TextElideMode.ElideRight,
                available,
            )
        self.setText(elided)


# Closed reasons a functional-library drop can be refused. They are the only
# vocabulary the library's rejection line uses, so a refused drop always names
# something concrete instead of leaving the gesture silently empty.
_DROP_REASON_LOCKED_TRACK = "locked_track"
_DROP_REASON_NO_ADJACENT_CLIP = "no_adjacent_clip"
_DROP_REASON_NOT_ON_CUT = "not_on_cut"
_DROP_REASON_NOT_ON_CLIP = "not_on_clip"


@dataclass(frozen=True, slots=True)
class _LibraryDropTarget:
    """One resolved functional-library drop target.

    ``clip_ids`` is the exact receiving selection (one Clip for an effect or a
    one-sided Fade, the bound left/right pair for a Cross Dissolve).
    ``rejected_clip_id`` is set when the pointer is over a real Clip the drop
    must refuse, so the Timeline can show that refusal instead of nothing.
    ``reason`` is the closed refusal token the library reports on release.
    """

    clip_ids: tuple[str, ...] = ()
    rejected_clip_id: str | None = None
    edge: str = ""
    reason: str = ""


@dataclass(slots=True)
class _TabRuntime:
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_revision: int
    page: QWidget
    timeline: _TimelineQuickAdapter
    render_owner: _TimelineRenderProjectionOwner
    preview_panel: ReferencePreviewPanel
    export_panel: ExportPanel
    program_settings_panel: _ProgramSettingsPanel
    workspace_layout: _WorkspaceLayout
    media_panel_runtime: _WorkspaceMediaPanelRuntime | None = None
    timeline_resource_runtime: _WorkspaceTimelineResourceRuntime | None = None
    preview_runtime: _WorkspacePreviewRuntime | None = None
    media_validation_runtime: "_WorkspaceMediaValidationRuntime | None" = None
    export_runtime: _WorkspaceExportRuntime | None = None
    source_panel: SourceMonitorPanel | None = None
    source_runtime: _WorkspaceSourceRuntime | None = None
    playback_arbiter: PlaybackExclusionArbiter | None = None
    drag_binding: _WorkspaceTimelineDragBinding | None = None
    viewport_acceptance_open: bool = False
    # Latest accepted Program position dropped by a live gate (pending header
    # intent, modal/IME owner, Timeline gesture or action menu). It is routed
    # once the gate clears so a pause or EOS during the gate is not lost.
    pending_program_playhead: Time | None = None
    # Latest failed Save/Save As for this tab. Session-only attention state:
    # it is derived from a real lifecycle result, never Project truth, and it
    # clears on the next successful save or when the tab closes.
    save_failure_message: str | None = None
    # ``TE-REQ-113`` per-tab session-only sequential-append context: the id of
    # the main video Track an empty-Timeline Media Panel drop created. While it
    # still matches the Sequence main video Track, Media Panel drops append at
    # the main Track content EOS. It is never persisted and never a Project,
    # history, dirty or revision change.
    sequential_append_main_track_id: str | None = None
    last_content_end: Time | None = None
    # Session-only: the Program Monitor was playing when control was handed to
    # the Source Monitor. Leaving Source restores exactly that transport state
    # (the Program position itself is never changed by Source playback).
    program_play_intent_suspended: bool = False
    audio_mix_panel: _AudioMixPanel | None = None
    # Per-tab loudness analysis: the session-only owner holds identity,
    # staleness and the explicit normalization offer; the port owns the worker
    # thread and never Project state.
    audio_analysis_owner: AudioAnalysisOwner | None = None
    audio_analysis_port: QtAudioAnalysisPort | None = None
    audio_analysis_job: object | None = None
    cover_frame_panel: CoverFramePanel | None = None
    # One session-only cover capture candidate: never Project content until the
    # explicit Confirm commits it as one history transaction.
    cover_candidate: tuple | None = None
    transition_inspection_panel: _TransitionInspectionPanel | None = None
    caption_panel: _CaptionPanel | None = None
    graphics_panel: _GraphicsPanel | None = None
    animation_sticker_panel: AnimationStickerPanel | None = None
    voiceover_panel: _VoiceoverPanel | None = None
    media_audition_runtime: QtMediaAuditionRuntime | None = None
    # Session-only "which graphics object is selected": the Inspector list owns
    # it and the Timeline highlight reads it. It never enters Project/history/
    # dirty/revision.
    graphics_selected_object_id: str = ""
    selected_overlay_id: str = ""
    effect_overlay_targets: dict[str, tuple[str, str]] = field(default_factory=dict)
    # Per-tab session-only caption import correlation: the exact request id of
    # the SRT candidate the Inspector is waiting for. A late result whose id no
    # longer matches is discarded and can never reach the Project.
    caption_import_request_id: str | None = None
    caption_import_owner: CaptionImportOwner | None = None
    caption_selected_cue_id: str | None = None
    # One pending Media-card quick add: it only lets a refusal be reported back
    # on the Media Panel instead of staying silent. Session-only.
    media_card_append_pending: bool = False
    # The canvas context menu currently open for this tab, if any. It is a
    # presentation surface for the existing QActions and owns no Project state.
    canvas_context_menu: object | None = None


@dataclass(slots=True)
class _MediaDropGestureState:
    """Bounded, per-tab correlation for one Media Panel drag gesture."""

    gesture_id: str
    asset_id: str
    bin_asset_ids: tuple[str, ...] = ()
    bin_target: object | None = None
    armed: bool = False
    valid_emitted: bool = False
    blocked_emitted: bool = False
    track_id: str | None = None
    at: Time | None = None
    ended: bool = False


@dataclass(slots=True)
class _VoiceoverAdmissionToken:
    """One in-flight voiceover admission; session-only, never Project state."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_revision: int
    editing_version: object
    candidate_path: Path
    request: VoiceoverCommitRequest
    future: Future


@dataclass(slots=True)
class _LifecycleFlow:
    flow_id: str
    invocation: WorkspaceCommandInvocation
    busy_key: tuple[str, str | None]
    outer: WorkspaceCommandContinuation | None = None
    payload: object | None = None


def _default_proxy_cache_directory() -> Path | None:
    """Per-user runtime proxy directory, or ``None`` when unavailable.

    The directory only ever holds deletable derived media; an unavailable
    location costs a re-generation and never blocks editing, Preview or Export.
    """

    try:
        return default_proxy_cache_root()
    except Exception:  # pragma: no cover - defensive
        return None


class WorkspaceWindow(QMainWindow):
    """Real Qt product window backed only by Workspace/ProjectSession owners."""

    # One queued delivery channel for paste admissions: the app admission owner
    # delivers on a worker thread, the window consumes on the GUI thread.
    _clip_paste_admission_delivery = Signal(object)
    # Same channel shape for a Direct edit that adds Timeline transitions: the
    # one app admission owner delivers, the window consumes on the GUI thread.
    _chat_edit_admission_delivery = Signal(object)

    def __init__(
        self,
        workspace: Workspace | None = None,
        *,
        _diagnostics_runtime: object | None = None,
        _media_favorites: MediaFavoritesOwner | None = None,
        _voiceover_recorder: VoiceoverRecorder | None = None,
        _voiceover_audition_factory: Callable[[QWidget], object] | None = None,
        _cover_frame_store: CoverFrameStore | None = None,
        _media_audition_device_factory: Callable[[QObject], object] | None = None,
        _media_audition_decoder: Callable[[object], object] | None = None,
        _source_audio_device_factory: Callable[[], object] | None = None,
        _source_audio_decoder: Callable[[object], object] | None = None,
        _delivery_owner: DeliveryTaskOwner | None = None,
        _delivery_preset_store: DeliveryPresetStore | None = None,
        _timeline_filmstrip_cache_directory: Path | None = None,
        _media_observation_cache_directory: Path | None = None,
        _assistant_ai_gateway: AiProviderGateway | None = None,
        _assistant_ai_speech_backend: object = None,
    ) -> None:
        super().__init__()
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self._project_recovery = self._create_project_recovery_owner(workspace)
        if workspace is None:
            self._workspace = Workspace(
                _project_recovery=self._project_recovery,
                _timeline_filmstrip_cache_directory=(
                    _timeline_filmstrip_cache_directory
                ),
                _media_observation_cache_directory=(
                    _media_observation_cache_directory
                ),
                _proxy_cache_directory=_default_proxy_cache_directory(),
            )
        else:
            self._workspace = workspace
        # Runtime proxy media is application-global: one owner, one decode-source
        # resolver and one bounded generation scheduler are shared by every tab,
        # so the cache byte quota is enforced once and no tab keeps a second
        # original/proxy decision.  None of these values enter the Project.
        self._decode_source_resolver = self._workspace.decode_source_resolver
        self._proxy_generation_scheduler = (
            self._workspace.proxy_generation_scheduler
        )
        self._proxy_policy = self._workspace.proxy_policy
        self._diagnostics_runtime = _diagnostics_runtime
        self._media_favorites = (
            self._create_media_favorites_owner()
            if _media_favorites is None
            else _media_favorites
        )
        # Sequence cover frames (EDL-UC-001): the content-addressed image store
        # is an application resource, and every persistent reference points at
        # an already published payload.
        self._cover_frame_store = (
            default_cover_frame_store()
            if _cover_frame_store is None
            else _cover_frame_store
        )
        if not isinstance(self._cover_frame_store, CoverFrameStore):
            raise TypeError("_cover_frame_store must be a CoverFrameStore")
        # Delivery tasks (FC-08): one application-session queue owner and a
        # bounded recent terminal summary store. Pending or running tasks are
        # never persisted; only terminal summaries and user presets are.
        self._delivery_preset_store = (
            DeliveryPresetStore(
                self._delivery_user_path("delivery_presets.json")
            )
            if _delivery_preset_store is None
            else _delivery_preset_store
        )
        if not isinstance(self._delivery_preset_store, DeliveryPresetStore):
            raise TypeError(
                "_delivery_preset_store must be a DeliveryPresetStore"
            )
        self._delivery_preset_library = DeliveryPresetLibrary(
            self._delivery_preset_store.load()
        )
        self._delivery_owner = (
            DeliveryTaskOwner(
                summary_store=DeliverySummaryStore(
                    self._delivery_user_path("delivery_summaries.json")
                )
            )
            if _delivery_owner is None
            else _delivery_owner
        )
        if not isinstance(self._delivery_owner, DeliveryTaskOwner):
            raise TypeError("_delivery_owner must be a DeliveryTaskOwner")
        self._delivery_queue_timer = QTimer(self)
        self._delivery_queue_timer.setInterval(300)
        self._delivery_queue_timer.timeout.connect(self._drive_delivery_queue)
        self._delivery_dispatching = False
        # Voiceover recording (AUD-UC-002): the app owner holds the capture
        # lifecycle and its candidate files; the Qt port is the only device
        # adapter, and admission runs off the GUI thread with one bounded poll.
        self._voiceover_capture_port: QtVoiceoverCapturePort | None = None
        if _voiceover_recorder is None:
            self._voiceover_capture_port = QtVoiceoverCapturePort(self)
            self._voiceover_capture_port.pcm_available.connect(
                self._voiceover_capture_port_pcm
            )
            self._voiceover_capture_port.capture_failed.connect(
                self._voiceover_capture_port_failure
            )
            self._voiceover_recorder = self._create_voiceover_recorder(
                self._voiceover_capture_port
            )
        else:
            self._voiceover_recorder = _voiceover_recorder
        self._voiceover_audition_factory = _voiceover_audition_factory or (
            lambda parent: QtVoiceoverAudition(parent)
        )
        self._media_audition_device_factory = _media_audition_device_factory
        self._media_audition_decoder = _media_audition_decoder
        # The Assistant AI gateway is application-level: one non-secret
        # provider configuration document and one secure credential store are
        # shared by every tab, while each tab owns its own conversation.
        self._assistant_ai_speech_backend = _assistant_ai_speech_backend
        self._assistant_ai_gateway = (
            AiProviderGateway.default()
            if _assistant_ai_gateway is None
            else _assistant_ai_gateway
        )
        self._source_audio_device_factory = _source_audio_device_factory
        self._source_audio_decoder = _source_audio_decoder
        self._voiceover_admissions: dict[str, _VoiceoverAdmissionToken] = {}
        self._voiceover_executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="movix-voiceover",
        )
        self._voiceover_admission_timer = QTimer(self)
        self._voiceover_admission_timer.setObjectName(
            "movix-voiceover-admission-timer"
        )
        self._voiceover_admission_timer.setInterval(
            _VOICEOVER_ADMISSION_POLL_MS
        )
        self._voiceover_admission_timer.timeout.connect(
            self._poll_voiceover_admissions
        )
        self._command_router = WorkspaceCommandRouter(self._workspace)
        self._diagnostics_observer = None
        if self._diagnostics_runtime is not None:
            self._diagnostics_observer = self._diagnostics_runtime._workspace_observer()
            self._command_router._bind_local_diagnostics_observer(
                self._diagnostics_observer
            )
        self._timeline_drag_owner = _WorkspaceTimelineDragOwner(
            self._workspace,
            self._command_router,
        )
        self._tabs_by_id: dict[str, _TabRuntime] = {}
        # Last tab this window actually synchronized, independent of the
        # QTabWidget's own current-widget change order. Used to revoke a
        # session-only audition when the user switches tabs.
        self._last_synced_tab_id: str | None = None
        # In-flight paste admission per tab (session-only; never Project state).
        self._pending_paste_admissions: dict[str, ClipPasteAdmissionRunner] = {}
        # In-flight Direct-edit transition admission per tab, with the frozen
        # plan and request it belongs to (session-only; never Project state).
        self._pending_chat_edit_admissions: dict[
            str,
            tuple[
                TransitionMediaAdmissionRunner,
                AiChatEditPlan,
                object,
            ],
        ] = {}
        # Queued on purpose: the app admission owner can deliver a terminal
        # result synchronously from inside begin_clip_paste_admission (a failed
        # native cancel token does), which is still before the runner is
        # registered here. Queueing keeps the single delivery on the GUI event
        # loop, so registration always finished first and the outcome is never
        # discarded as unknown/late. Same rule as the transition inspector.
        self._clip_paste_admission_delivery.connect(
            self._on_clip_paste_admission_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._chat_edit_admission_delivery.connect(
            self._on_chat_edit_admission_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        # Session-only monitor comparison state: at most one (clip, effect)
        # bypass per tab. It never enters Project/history/dirty or Export.
        self._monitor_bypass_by_tab: dict[str, tuple[str, str]] = {}
        self._monitor_color_bypass_by_tab: dict[str, str] = {}
        self._color_check_by_tab: dict[str, tuple[str, int, object]] = {}
        # Session-only keyframe editor state per tab: which animatable
        # parameter the Inspector shows, and which lane point is selected.
        # Never persistent, never in history/dirty/revision.
        self._keyframe_parameter_by_tab: dict[str, AnimatableParameter] = {}
        self._keyframe_selection_by_tab: dict[str, tuple[str, str]] = {}
        self._keyframe_navigation_pending: dict[str, str] = {}
        # True while a Track-header dispatch may hold a modal rename dialog; a
        # pending frozen intent must not be staled by playback progress.
        self._timeline_header_intent_pending = False
        # True while one explicit library Add is being dispatched, so a duplicate
        # or late delivery of the same intent cannot add a second object.
        self._library_add_in_flight = False
        self._library_drag: tuple[_TabRuntime, object, str, str] | None = None
        # Last (playback_status, requested_playing) published per tab so a
        # position-only playback observation does not rebuild every command
        # state on each scheduler tick.
        self._preview_status_keys: dict[str, tuple[object, object]] = {}
        self._media_drop_states: dict[str, _MediaDropGestureState] = {}
        self._media_drop_gestures: dict[str, str] = {}
        self._media_drop_serial = 0
        # One input-transparent follow-pointer preview for the whole
        # Workspace: only one Media drag can be armed at a time, and it must
        # stay above the embedded Qt Quick native window instead of being a
        # child overlay.
        self._media_drag_preview = _MediaDragPreview(self)
        self._semantic_theme_owner: _QtSemanticThemeOwner | None = None
        self._syncing_tabs = False
        self._exit_transaction_active = False
        self._exit_modal_active = False
        self._exit_outer: WorkspaceCommandContinuation | None = None
        self._exit_decision: ExitAggregateDecision | None = None
        self._exit_focus_widget: QWidget | None = None
        self._exit_last_result: WorkspaceCommandResult | None = None
        self._exit_effect_requested = False
        self._terminal_close_requested = False
        self._terminal_close_effect_consumed = False
        self._exit_dialog_factory = _WorkspaceExitDialog
        self._exit_dialog: QDialog | None = None
        self._exit_dialog_inner_id: str | None = None
        self._exit_dialog_invalidated = False
        self._exit_suppressed_return_id: str | None = None
        self._exit_observed_revision: int | None = None
        self._diagnostics_dialog_factory = _DiagnosticsDialog
        self._diagnostics_dialog: QDialog | None = None
        self._diagnostics_focus_widget: QWidget | None = None
        self._diagnostics_modal_active = False
        self._recovery_dialog_factory = _RecoveryDialog
        self._recovery_dialog: QDialog | None = None
        self._recovery_focus_widget: QWidget | None = None
        self._recovery_modal_active = False
        self._recovery_projection_key: tuple[object, ...] | None = None
        # Discard-to-close choices that must be applied after the tab is gone.
        self._close_discard_recovery: dict[
            str, tuple[RecoverySource, str]
        ] = {}
        self._exit_driver = _WorkspaceExitDriver(
            self,
            state_callback=self._poll_exit_public_state,
            result_callback=self._accept_exit_worker_result,
            error_callback=self._accept_exit_worker_error,
            idle_callback=self._exit_workers_idle,
        )
        self._lifecycle_flows: dict[str, _LifecycleFlow] = {}
        self._lifecycle_busy: set[tuple[str, str | None]] = set()
        self._lifecycle_modal_busy: set[tuple[str, str | None]] = set()
        self._lifecycle_waiters: dict[str, QEventLoop] = {}
        self._lifecycle_outcomes: dict[
            str, WorkspaceCommandResult | BaseException
        ] = {}
        self._teardown_retry_attempted: set[str] = set()
        self._teardown_origins: dict[str, WorkspaceCommandOrigin] = {}
        self._teardown_correlations: dict[
            str, _WorkspaceDiagnosticCorrelation
        ] = {}
        self._exit_correlations: dict[str, _WorkspaceDiagnosticCorrelation] = {}
        self._exit_target_correlations: dict[
            tuple[str, str], _WorkspaceDiagnosticCorrelation
        ] = {}
        self._last_lifecycle_result: WorkspaceCommandResult | None = None
        self._lifecycle_driver = _WorkspaceLifecycleDriver(
            self,
            result_callback=self._accept_lifecycle_worker_result,
            error_callback=self._accept_lifecycle_worker_error,
            idle_callback=self._lifecycle_workers_idle,
        )
        self._new_project_dialog_factory = _NewProjectDialog
        self._track_rename_dialog_factory = QInputDialog
        self._export_runtime_factory = _WorkspaceExportRuntime
        self.setWindowTitle("Movix")
        self.setMinimumSize(1_200, 720)
        self.resize(1_200, 820)

        self._tabs = QTabWidget(self)
        self._tabs.setObjectName("movix-project-tabs")
        self._tabs.tabBar().setObjectName("movix-project-tab-bar")
        self._tabs.setTabsClosable(True)
        self._tabs.setMovable(True)
        self._tabs.currentChanged.connect(self._current_index_changed)
        self._tabs.tabCloseRequested.connect(self._close_index)
        self._tabs.tabBar().tabMoved.connect(self._tabs_reordered)

        self._actions: dict[str, QAction] = {}
        self._action_commands: dict[str, CommandId] = {}
        self._pending_append_tokens: dict[str, object] = {}
        self._pending_insert_tokens: dict[str, object] = {}
        self._pending_overwrite_tokens: dict[str, object] = {}
        self._pending_drop_tokens: dict[str, object] = {}
        self._build_actions()
        self._welcome_page = _WelcomePage(
            self._actions["new"],
            self._actions["open"],
            self,
        )
        self._page_host = QStackedWidget(self)
        self._page_host.setObjectName("movix-project-page-host")
        self._page_host.addWidget(self._welcome_page)
        self._page_host.addWidget(self._tabs)
        self.setCentralWidget(self._page_host)
        status_bar = QStatusBar(self)
        status_bar.setObjectName("movix-status-bar")
        self._project_path_label = _ProjectPathStatusLabel(status_bar)
        self._project_path_label.setObjectName("movix-project-path-status")
        self._project_path_label.setAccessibleName(
            self.tr("Current project file")
        )
        self._project_path_label.setVisible(False)
        status_bar.addWidget(self._project_path_label, 1)
        self._recovery_status_label = QLabel("", status_bar)
        self._recovery_status_label.setObjectName("movix-recovery-protection-status")
        self._recovery_status_label.setAccessibleName(
            self.tr("Recovery protection status")
        )
        self._recovery_retry_button = QToolButton(status_bar)
        self._recovery_retry_button.setObjectName("movix-recovery-protection-retry")
        self._recovery_retry_button.setText(self.tr("Retry recovery protection"))
        self._recovery_retry_button.setAutoRaise(True)
        self._recovery_retry_button.setVisible(False)
        self._recovery_retry_button.clicked.connect(self._retry_project_recovery)
        status_bar.addPermanentWidget(self._recovery_status_label)
        status_bar.addPermanentWidget(self._recovery_retry_button)
        self.setStatusBar(status_bar)
        # A failed Save keeps durable per-tab attention, and the status bar only
        # mirrors the current tab. When an unrelated timed message expires, the
        # current tab's still-unsaved failure must reappear instead of being
        # silently dropped with the notice.
        status_bar.messageChanged.connect(
            self._restore_current_save_attention
        )
        self._recovery_timer = QTimer(self)
        self._recovery_timer.setObjectName("movix-recovery-protection-timer")
        self._recovery_timer.setInterval(1_000)
        self._recovery_timer.timeout.connect(self._advance_project_recovery)
        self._window_chrome = _WindowChrome(
            self,
            self._actions,
            self,
            shortcut_reference=self._shortcut_reference_action,
            history_action=self._history_action,
            task_layout_actions=self._task_layout_actions,
            restore_layout_action=self._restore_layout_action,
        )
        self.setMenuWidget(self._window_chrome)
        # One coalescing timer for the session-only monitor draft echo. Only the
        # current tab can produce a draft and the coordinator holds exactly one
        # draft, so a single pending slot is enough. The window is bounded: while
        # the user keeps moving the control the newest candidate is consumed at
        # least once per window instead of postponing every refresh, so a
        # continuous drag can never starve the Program monitor.
        self._pending_monitor_draft: tuple[_TabRuntime, object] | None = None
        self._monitor_draft_flushing = False
        self._monitor_draft_window = QElapsedTimer()
        self._monitor_draft_timer = QTimer(self)
        self._monitor_draft_timer.setObjectName("movix-monitor-draft-timer")
        self._monitor_draft_timer.setSingleShot(True)
        self._monitor_draft_timer.setInterval(_MONITOR_DRAFT_WINDOW_MS)
        self._monitor_draft_timer.timeout.connect(
            self._flush_monitor_draft_preview
        )
        window_ref = ref(self)

        def publish_interaction() -> None:
            window = window_ref()
            if window is None or not isValid(window):
                return
            window._publish_qt_interaction()

        self._interaction_observer = _WorkspaceCommandInteraction(
            self, publish_interaction
        )
        # The keyboard channel of the Program transport. One table owns both
        # the handled keys and the F1 rows.
        self._workspace_keys = _WorkspaceKeyRouter(
            self,
            {
                TOGGLE: self._toggle_playback_current,
                PREVIOUS_FRAME: self._step_previous_frame_current,
                NEXT_FRAME: self._step_next_frame_current,
                GO_START: self._seek_sequence_start_current,
                GO_END: self._seek_sequence_end_current,
                MUTE_CLIP: self._trigger_clip_mute_action_current,
                MARK_IN: lambda: self._mark_source_range_current(True),
                MARK_OUT: lambda: self._mark_source_range_current(False),
                RECORD_IN: lambda: self._mark_record_range_current(True),
                RECORD_OUT: lambda: self._mark_record_range_current(False),
                BLADE_TOOL: lambda: self._set_timeline_tool_current(True),
                SELECT_TOOL: lambda: self._set_timeline_tool_current(False),
                FOCUS_MEDIA: lambda: self._focus_panel_current("media"),
                FOCUS_TIMELINE: lambda: self._focus_panel_current("timeline"),
                FOCUS_INSPECTOR: lambda: self._focus_panel_current("inspector"),
                FOCUS_ASSISTANT: lambda: self._focus_panel_current("assistant"),
                RESET_MONITOR_ZOOM: self._reset_monitor_zoom_current,
            },
        )
        self._effect_executor = _WorkspaceCommandEffectExecutor(
            self,
            self._command_router,
            refresh_callback=self._accept_effect_refresh,
            panel_callback=self._execute_panel_effect,
            theme_callback=self._execute_theme_effect,
            close_callback=self._consume_terminal_close_effect,
            viewport_callback=self._execute_timeline_viewport_effect,
        )
        self._recent_projects = _recent_projects_for_current_application()
        self._recent_thumbnails = _RecentThumbnailSource(self._cover_frame_store)
        self._recent_projection_key: tuple[tuple[str, str, str], ...] | None = None
        self._welcome_page.recent_remove_requested.connect(
            self._remove_recent_project_paths
        )
        self._welcome_page.recent_reveal_requested.connect(
            self._reveal_recent_project_path
        )
        self._welcome_page.recovery_recover_requested.connect(
            self._recover_candidate
        )
        self._welcome_page.recovery_manage_requested.connect(
            self._show_recovery_command
        )
        self._welcome_page.recent_open_requested.connect(
            self._open_recent_project_path
        )
        self._sync_from_workspace()
        self.start_project_recovery()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        event_type = event.type()
        if event_type in {
            QEvent.Type.WindowStateChange,
            QEvent.Type.ActivationChange,
        }:
            self._window_chrome.sync_window_state()
        if (
            event_type is QEvent.Type.ActivationChange
            and self.isActiveWindow()
            and hasattr(self, "_recent_projects")
        ):
            # A file may have moved while Movix was inactive; the list is
            # re-resolved on the user's real return to the window.
            self._recent_projection_key = None
            self._refresh_recent_projection()
        if (
            event_type is QEvent.Type.ActivationChange
            and not self.isActiveWindow()
            and hasattr(self, "_project_recovery")
        ):
            # Best effort only: an inactive application may still form one
            # extra candidate when the last success is old enough.
            self._project_recovery.note_application_inactive()

    def showEvent(self, event: QEvent) -> None:
        if hasattr(self, "_interaction_observer"):
            self._interaction_observer._resume_delivery()
        super().showEvent(event)

    def hideEvent(self, event: QEvent) -> None:
        if hasattr(self, "_interaction_observer"):
            self._interaction_observer._suspend_delivery()
        super().hideEvent(event)

    @property
    def workspace(self) -> Workspace:
        return self._workspace

    def _install_semantic_theme_owner(
        self,
        owner: _QtSemanticThemeOwner,
    ) -> None:
        if not isinstance(owner, _QtSemanticThemeOwner):
            raise TypeError("owner must be _QtSemanticThemeOwner")
        if self._semantic_theme_owner is not None:
            raise RuntimeError("WorkspaceWindow already has a theme owner")
        self._semantic_theme_owner = owner

    @property
    def tab_widget(self) -> QTabWidget:
        return self._tabs

    def new_project(
        self,
        path: Path | None = None,
    ) -> WorkspaceLifecycleResult | None:
        self._welcome_page.clear_feedback()
        if self._dialog_flow_busy((CommandId.DOCUMENT_NEW.value, None)):
            return None
        initial = self._begin_target_dialog(CommandId.DOCUMENT_NEW, None)
        if initial is None:
            return None
        dialog = self._new_project_dialog_factory(self, initial_path=path)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self._cancel_target_dialog(initial)
                return None
            try:
                target = dialog.project_path()
                program_settings = dialog.program_settings()
            except (ValueError, TypeError):
                self._cancel_target_dialog(initial)
                raise
        finally:
            dialog.deleteLater()
        target = target.resolve()
        project_name = target.stem
        if not project_name or project_name != project_name.strip():
            self._cancel_target_dialog(initial)
            raise ValueError("New Project target stem must be non-empty and trimmed")
        replace_existing = target.exists()
        if replace_existing and not self._confirm_exact_overwrite(target):
            self._cancel_target_dialog(initial)
            return None
        request = NewWorkspaceProjectRequest(
            project_name,
            "Program",
            "Timeline",
            target,
            replace_existing,
            program_settings,
            initial.origin.captured_workspace_revision,
        )
        result = self._run_target_dialog_resume(initial, request)
        if (
            result is not None
            and result.lifecycle_result is not None
            and result.lifecycle_result.status
            is WorkspaceLifecycleResultStatus.COMMITTED
        ):
            self._remember_recent_project(target)
        return None if result is None else result.lifecycle_result

    def open_project(
        self, path: Path | None = None
    ) -> WorkspaceLifecycleResult | None:
        self._welcome_page.clear_feedback()
        if self._dialog_flow_busy((CommandId.DOCUMENT_OPEN.value, None)):
            return None
        initial = self._begin_target_dialog(CommandId.DOCUMENT_OPEN, None)
        if initial is None:
            return None
        source = path
        if source is None:
            source = self._choose_lifecycle_path(
                (CommandId.DOCUMENT_OPEN.value, None),
                self._choose_open_path,
            )
        if source is None:
            self._cancel_target_dialog(initial)
            return None
        request = OpenWorkspaceProjectRequest(
            source.resolve(), initial.origin.captured_workspace_revision
        )
        result = self._run_target_dialog_resume(initial, request)
        if (
            result is not None
            and result.lifecycle_result is not None
            and result.lifecycle_result.status
            is WorkspaceLifecycleResultStatus.COMMITTED
        ):
            self._remember_recent_project(source.resolve())
        return None if result is None else result.lifecycle_result

    def _open_source_monitor(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> bool:
        """Open one Media Panel Asset in the tab's Source Monitor.

        Returns whether the Asset became the Source. A refused open always
        reports its reason where the activation started, so no caller has to
        guess why the panel stayed empty.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return False
        session_owner = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        session = session_owner.observe()
        project = session.project
        if project is None or runtime.source_runtime is None:
            return False
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            self._report_source_open_failure(
                runtime,
                self.tr("That media no longer exists in this project."),
            )
            return False
        confirmed = [s for s in asset.streams if s.id in asset.confirmed_stream_ids]
        videos = [s for s in confirmed if isinstance(s, VideoStream)]
        audios = [s for s in confirmed if isinstance(s, AudioStream)]
        chosen = videos[0] if videos else (audios[0] if audios else None)
        if chosen is None:
            # An image, an unsupported container or an Asset whose Streams are
            # not confirmed has nothing the Source Monitor can observe; say so
            # instead of leaving the panel silently empty.
            self._report_source_open_failure(
                runtime,
                self.tr(
                    "This media has no confirmed video or audio Stream, so the "
                    "Source Monitor cannot open it. Confirm or reselect its "
                    "Streams first."
                ),
            )
            return False
        observation = self._remember_program_transport_for_source(runtime)
        runtime.source_runtime.set_record_time(
            None if observation is None else observation.video_time
        )
        runtime.source_runtime.load_asset_stream(asset, chosen)
        runtime.workspace_layout.show_source_monitor()
        return True

    def _report_source_open_failure(
        self,
        runtime: _TabRuntime,
        message: str,
    ) -> None:
        """Report one refused Source open where the user started it."""

        self.statusBar().showMessage(message)
        panel = (
            None
            if runtime.media_panel_runtime is None
            else runtime.media_panel_runtime.panel
        )
        if panel is not None:
            panel.show_feedback(message)

    def _remember_program_transport_for_source(
        self, runtime: _TabRuntime
    ) -> object | None:
        """Remember whether Program was playing when Source took over.

        Source playback pauses Program through the playback arbiter, so the
        original intent must survive any number of Source asset switches until
        the user returns to Program. It is per-tab, session-only, and never
        changes the Program position or the Project.

        The one accepted Program observation that answers this also carries the
        record time the Source transfer summary presents (``PM-REQ-050``), so no
        second Program read is needed; the caller returns it unchanged.
        """

        preview = runtime.preview_runtime
        if preview is None or preview.is_closed:
            runtime.program_play_intent_suspended = False
            return None
        try:
            observation = preview.observe_preview()
        except RuntimeError:
            runtime.program_play_intent_suspended = False
            return None
        if not runtime.program_play_intent_suspended:
            runtime.program_play_intent_suspended = bool(
                observation.requested_playing
            )
        return observation

    def _on_monitor_segment_changed(
        self, runtime: _TabRuntime, segment: str
    ) -> None:
        """Release Source work when the user returns to the Program Monitor."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if segment != "program":
            return
        self._leave_source_monitor(runtime, restore_program_transport=True)

    def _leave_source_monitor(
        self,
        runtime: _TabRuntime,
        *,
        restore_program_transport: bool,
    ) -> None:
        """Close the Source Monitor view and hand the program back.

        Leaving the view is not a transport action (``PM-REQ-007``): it only
        cancels the admissions and decode work started from the hidden panel, so
        an explicitly playing Source keeps playing until the user or the
        arbiter stops it. The Program Monitor keeps its own accepted Timeline
        frame; only its own previous play intent is restored, and only when the
        user closed Source by hand. A successful placement returns to the
        Timeline for inspection instead of starting playback again.
        """

        source_runtime = runtime.source_runtime
        if source_runtime is not None:
            source_runtime.handle_source_monitor_hidden()
        resume = runtime.program_play_intent_suspended
        runtime.program_play_intent_suspended = False
        if not restore_program_transport or not resume:
            return
        preview = runtime.preview_runtime
        if preview is None or preview.is_closed:
            return
        try:
            if preview.observe_preview().requested_playing:
                return
        except RuntimeError:
            return
        if preview.is_blocked or preview.is_pending_admission:
            return
        # The Preview runtime's own transport entry is the same one the Render
        # Router uses, so the restored play intent stays with the Program
        # owner; re-publishing its observation keeps command state coherent
        # without routing a synthetic user command through the focus gate.
        try:
            observation, error = preview.invoke_preview(CommandId.PLAYBACK_TOGGLE)
        except RuntimeError:
            return
        if error is not None:
            return
        self._accept_preview_runtime_observation(observation)
        self._refresh_playhead_follow_after_transport(
            runtime, CommandId.PLAYBACK_TOGGLE
        )

    def _return_to_program_after_placement(self, runtime: _TabRuntime) -> None:
        """Show the Timeline result in the Program Monitor after one placement."""

        runtime.program_play_intent_suspended = False
        if runtime.workspace_layout.active_monitor_segment() == "program":
            return
        runtime.workspace_layout.show_program_monitor()

    def _append_media_asset(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> None:
        """Quick-add one Media card through the existing Append command.

        The card never becomes a second placement path: this activation loads
        exactly the Stream the card browse path loads into the Source Monitor and
        then runs the same Source -> Timeline Append command with its patch
        target track, source range, ordered audio selection and blockers. No
        Track is guessed or created here, and a refused placement reports the
        owner's structured reason back on the Media Panel.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if runtime is not self._current_runtime():
            return
        source_runtime = runtime.source_runtime
        panel = (
            None if runtime.media_panel_runtime is None
            else runtime.media_panel_runtime.panel
        )
        if source_runtime is None or panel is None:
            return
        panel.clear_feedback()
        if not self._open_source_monitor(runtime, asset_id):
            # The refused open already reported its own reason.
            return
        asset = source_runtime.current_asset
        if asset is None or asset.id != asset_id:
            panel.show_feedback(
                self.tr(
                    "This media has no confirmed Stream to add. Confirm or "
                    "reselect its Streams first."
                )
            )
            return
        # The Append admission runs its own fresh observation probe and then
        # re-evaluates the patch target, so no readiness guess happens here.
        runtime.media_card_append_pending = True
        self._dispatch_append(runtime)

    def _append_blocker_text(
        self,
        runtime: _TabRuntime,
        evaluation: object,
    ) -> str:
        """Return one translated sentence for a refused quick add."""

        blockers = getattr(evaluation, "blockers", ())
        if blockers and runtime.source_panel is not None:
            return runtime.source_panel.blocker_message(blockers[0])
        return self.tr(
            "No legal target Track for this media. Choose a Media Track "
            "target in the Source Monitor first."
        )

    def _report_media_card_append(
        self,
        runtime: _TabRuntime,
        evaluation: object = None,
    ) -> None:
        """Mirror one Append refusal onto the Media Panel that started it."""

        if not runtime.media_card_append_pending:
            return
        runtime.media_card_append_pending = False
        panel = (
            None if runtime.media_panel_runtime is None
            else runtime.media_panel_runtime.panel
        )
        if panel is None:
            return
        message = self.statusBar().currentMessage()
        if not message and evaluation is not None:
            message = self._append_blocker_text(runtime, evaluation)
        if message:
            panel.show_feedback(message)

    def _preview_monitor_draft(
        self,
        runtime: _TabRuntime,
        draft: object | None,
    ) -> None:
        """Forward one session-only monitor parameter draft to this tab.

        The draft is owned by the Inspector panel that produced it; this only
        forwards the one value to the tab's preview runtime so Program Preview
        can show the uncommitted value before the field's own single commit. It
        never writes Project, history, dirty, revision, recovery or Export, and
        ``None`` reclaims it so the accepted value comes back.

        Changes are coalesced inside a bounded window: the first change opens the
        window, later changes only replace the pending candidate, and the newest
        candidate is consumed no later than one window after the window opened.
        A continuous drag therefore still refreshes at the window cadence instead
        of postponing the refresh for as long as the pointer keeps moving, while
        the per-event work stays bounded.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None or preview_runtime.is_closed:
            return
        self._pending_monitor_draft = (runtime, draft)
        if draft is None:
            self._flush_monitor_draft_preview()
            return
        if not self._monitor_draft_window.isValid():
            self._monitor_draft_window.start()
        elapsed = self._monitor_draft_window.elapsed()
        if elapsed >= _MONITOR_DRAFT_WINDOW_MS:
            # The window already expired: consume the newest candidate now
            # instead of restarting the wait for as long as input continues.
            self._flush_monitor_draft_preview()
            return
        self._monitor_draft_timer.start(_MONITOR_DRAFT_WINDOW_MS - elapsed)

    def _flush_monitor_draft_preview(self) -> None:
        """Apply the newest pending monitor draft echo, if any."""

        self._monitor_draft_timer.stop()
        self._monitor_draft_window.invalidate()
        pending = self._pending_monitor_draft
        if pending is None:
            return
        if self._monitor_draft_flushing:
            # A flush is already running on this call stack; consume the newest
            # candidate as soon as it returns instead of dropping it.
            self._monitor_draft_timer.start(0)
            return
        self._pending_monitor_draft = None
        runtime, draft = pending
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None or preview_runtime.is_closed:
            return
        self._monitor_draft_flushing = True
        try:
            preview_runtime.set_monitor_draft(draft)
        finally:
            self._monitor_draft_flushing = False

    def _clear_monitor_draft(self, runtime: _TabRuntime) -> None:
        """Drop any monitor draft for one tab (switch, close, commit, reject)."""

        self._pending_monitor_draft = None
        self._monitor_draft_timer.stop()
        self._monitor_draft_window.invalidate()
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None or preview_runtime.is_closed:
            return
        preview_runtime.set_monitor_draft(None)

    def _import_media(self) -> WorkspaceCommandResult | None:
        """Run the modal media review and submit one exact Project mutation."""

        self._publish_qt_interaction()
        initial = self._command_router.snapshot()
        target = initial.current_target
        if target is None:
            self.statusBar().showMessage(
                self.tr("Open a project tab first."),
                5_000,
            )
            return None
        if not initial.state_for(CommandId.MEDIA_IMPORT).enabled:
            self.statusBar().showMessage(
                self.tr("Media Import is currently unavailable."),
                5_000,
            )
            return None
        try:
            project = self._workspace.get_project_session(
                tab_id=target.tab_id,
                session_id=target.session_id,
            ).observe().project
        except (RuntimeError, ValueError, WorkspaceOperationError):
            self.statusBar().showMessage(
                self.tr("The Media Import origin is stale."),
                5_000,
            )
            return None
        if project is None:
            self.statusBar().showMessage(
                self.tr("The project is not ready for Media Import."),
                5_000,
            )
            return None

        runtime_for_import = self._tabs_by_id.get(target.tab_id)
        selected_paths: list[str] = []
        confirmation: MediaImportConfirmation | None = None
        reused_asset_ids: tuple[str, ...] = ()
        result_summary = ""
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            selected_paths, _ = QFileDialog.getOpenFileNames(
                self,
                self.tr("Import Media"),
                "",
                self.tr(
                    "Media Files (*.mp4 *.mov *.mkv *.avi *.wav *.mp3 *.flac);;"
                    "All Files (*)"
                ),
            )
            if selected_paths:
                dialog = MediaImportReviewDialog(
                    tuple(Path(value).resolve() for value in selected_paths),
                    project,
                    self,
                    diagnostics_observer=self._diagnostics_observer,
                    media_bin_id=_import_target_bin_id(runtime_for_import),
                )
                try:
                    if dialog.exec() == QDialog.DialogCode.Accepted:
                        confirmation = dialog.confirmation
                        result_summary = getattr(dialog, "result_summary", "")
                        details = getattr(dialog, "result_details", "")
                        if details:
                            result_summary += "\n" + details
                        reused_asset_ids = tuple(
                            getattr(dialog, "reused_asset_ids", ())
                        )
                finally:
                    dialog.deleteLater()
        finally:
            self._command_router.update_application_interaction(modal_active=False)
            self._project_actions(self._command_router.snapshot())
            self._publish_qt_interaction()

        if confirmation is None and not reused_asset_ids:
            return None

        current = self._command_router.snapshot()
        current_target = current.current_target
        if (
            current.workspace_revision != initial.workspace_revision
            or current_target is None
            or not _same_import_target_revision(target, current_target)
        ):
            if confirmation is not None:
                self._observe_media_import_outcome(
                    confirmation,
                    code="media_import_discarded",
                )
            self.statusBar().showMessage(
                self.tr("The Media Import review is stale and was discarded."),
                5_000,
            )
            return None
        if confirmation is None:
            if reused_asset_ids:
                if runtime_for_import.media_panel_runtime is not None:
                    runtime_for_import.media_panel_runtime.record_import_result(
                        result_summary, reused_asset_ids
                    )
                self.statusBar().showMessage(
                    self.tr(
                        "Reused {count} existing Asset(s); no new media files were imported."
                    ).format(count=len(reused_asset_ids)),
                    8_000,
                )
            return None

        invocation = WorkspaceCommandInvocation(
            f"media-import-invocation-{uuid4().hex}",
            CommandId.MEDIA_IMPORT,
            initial.workspace_revision,
            target=current_target,
            payload=confirmation,
        )
        result = self._command_router.dispatch(invocation)
        accepted = self._accept_command_result(result)
        edit_result = result.project_edit_result
        if (
            accepted
            and edit_result is not None
            and getattr(edit_result.status, "value", None) == "committed"
        ):
            imported_count = len(confirmation.assets)
            self._observe_media_import_outcome(
                confirmation,
                code="media_import_committed",
            )
            if reused_asset_ids:
                message = self.tr(
                    "Imported {imported} media file(s); reused {reused} "
                    "existing Asset(s)."
                ).format(
                    imported=imported_count,
                    reused=len(reused_asset_ids),
                )
            else:
                message = self.tr(
                    "Imported {imported} media file(s) into the project."
                ).format(imported=imported_count)
            self.statusBar().showMessage(message, 8_000)
            if runtime_for_import.media_panel_runtime is not None:
                runtime_for_import.media_panel_runtime.record_import_result(
                    result_summary or message,
                    tuple(asset.id for asset in confirmation.assets)
                    + reused_asset_ids,
                )
        return result

    def _commit_media_validation_for_tab(self, tab_id: str, update) -> None:
        runtime = self._tabs_by_id.get(tab_id)
        if runtime is None:
            return
        self._commit_media_validation(runtime, update)

    def _commit_media_validation(self, runtime, update) -> None:
        """Publish one verified media evidence update through its session."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
        except (RuntimeError, ValueError):
            return
        result = None
        try:
            result = apply_media_validation_update(session, update)
        except Exception:  # Core or history rejected the candidate project
            result = None
        status = None if result is None else getattr(result.status, "value", None)
        if status == "committed":
            self._sync_from_workspace()
            return
        if status == "no_op":
            # The evidence is already exactly what this delivery describes.
            return
        self._recover_rejected_media_validation(session, update)

    def _recover_rejected_media_validation(self, session, update) -> None:
        """Never leave a rejected verification silently pending.

        The background decision validates the exact candidate it publishes, so a
        rejection here means the Project changed between that decision and this
        commit. When the current edits no longer admit the proven facts, the
        Asset moves to the typed ``validation_incompatible_with_edits`` failure;
        any other race is reported instead of mutating evidence.
        """

        try:
            project = session.observe().project
        except (RuntimeError, ValueError):
            return
        if project is None:
            return
        if update.streams is not None:
            try:
                admissible = media_validation_candidate_is_admissible(
                    project, update
                )
            except (TypeError, ValueError):
                admissible = True
            if not admissible:
                failure = media_validation_failure_update(
                    project,
                    update.asset_id,
                    MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS,
                )
                if failure is not None:
                    try:
                        result = apply_media_validation_update(session, failure)
                    except Exception:
                        result = None
                    if result is not None and (
                        getattr(result.status, "value", None) == "committed"
                    ):
                        self._sync_from_workspace()
                        return
        self.statusBar().showMessage(
            self.tr(
                "Media verification could not be published; retry it from the "
                "Media Panel."
            ),
            8_000,
        )

    def _retry_media_validation(self, runtime, asset_id: str) -> None:
        """Explicit Retry re-runs the full verification for one Asset."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if runtime.media_validation_runtime is None:
            return
        try:
            project = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            ).observe().project
        except (RuntimeError, ValueError):
            return
        if project is None:
            return
        runtime.media_validation_runtime.retry(project, asset_id)

    def _observe_media_import_outcome(
        self,
        confirmation: MediaImportConfirmation,
        *,
        code: str,
    ) -> None:
        """Report the commit/discard outcome the review dialog cannot observe.

        The dialog reports that the user confirmed the review; only the
        Workspace knows whether the Router transaction actually committed or
        the confirmation was discarded as stale. This is a pure observation:
        it never changes the Project, history or the command result.
        """

        observe = getattr(
            self._diagnostics_observer,
            "_observe_media_import_review",
            None,
        )
        if not callable(observe):
            return
        for asset in confirmation.assets:
            observe(
                source="media_import",
                category="media_import_review",
                origin="workspace_media_import",
                review_id=confirmation.transaction_id,
                item_id=asset.id,
                asset_id=asset.id,
                code=code,
                late_discarded=False,
            )

    def _relink_media(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> WorkspaceCommandResult | None:
        """Run the formal Media Relink review for the exact current tab."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        initial = self._command_router.snapshot()
        target = initial.current_target
        if target is None or not self._runtime_matches_target(runtime, target):
            self.statusBar().showMessage(
                self.tr("The Media Relink target is no longer current."),
                5_000,
            )
            return None
        target_snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if target_snapshot is None:
            return None
        relink_state = target_snapshot.state_for(CommandId.MEDIA_RELINK)
        if not relink_state.enabled:
            self.statusBar().showMessage(
                self.tr("The Project is not ready for Media Relink."),
                5_000,
            )
            return None
        session_owner = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        session = session_owner.observe()
        project = session.project
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            self.statusBar().showMessage(
                self.tr("The selected media Asset is no longer available."),
                5_000,
            )
            return None
        context = session_owner._observe_source_context()
        scope = MediaObservationScope(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            project_id=project.id,
            project_revision=session.state.project_revision,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )

        confirmation: MediaRelinkConfirmation | None = None
        replace_requested = False
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            dialog = MediaRelinkReviewDialog(
                project=project,
                asset=asset,
                session=session_owner,
                scope=scope,
                observation_owner=self._workspace.media_observation_owner,
                parent=self,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    confirmation = dialog.confirmation
                replace_requested = getattr(dialog, "replace_requested", False)
            finally:
                dialog.deleteLater()
        finally:
            self._command_router.update_application_interaction(modal_active=False)
            self._project_actions(self._command_router.snapshot())
            self._publish_qt_interaction()

        if confirmation is None:
            if replace_requested:
                return self._replace_media(runtime, asset_id)
            return None
        current = self._command_router.snapshot()
        current_target = current.current_target
        if (
            current.workspace_revision != initial.workspace_revision
            or current_target is None
            or not _same_import_target_revision(target, current_target)
        ):
            self.statusBar().showMessage(
                self.tr("The Media Relink review is stale and was discarded."),
                5_000,
            )
            return None
        previous_media_key = asset.semantic_media_target.normalized_absolute_path
        invocation = WorkspaceCommandInvocation(
            f"media-relink-invocation-{uuid4().hex}",
            CommandId.MEDIA_RELINK,
            initial.workspace_revision,
            target=current_target,
            payload=confirmation,
        )
        result = self._command_router.dispatch(invocation)
        accepted = self._accept_command_result(result)
        edit_result = result.project_edit_result
        if accepted and edit_result is not None:
            if getattr(edit_result.status, "value", None) == "committed":
                self._remap_relinked_favorite(asset_id, previous_media_key)
                if runtime.source_runtime is not None:
                    runtime.source_runtime.on_media_relinked(
                        asset_id,
                        compatible=True,
                        baseline_changed=False,
                    )
                self.statusBar().showMessage(
                    self.tr("Media Relink completed; the Media Panel was refreshed."),
                    8_000,
                )
            elif getattr(edit_result.status, "value", None) == "no_op":
                self.statusBar().showMessage(
                    self.tr("The Asset already used this media location."),
                    8_000,
                )
        return result

    def _create_media_favorites_owner(self) -> MediaFavoritesOwner:
        """Create the per-user favorite store in the application data area.

        The Qt composition root owns the platform path; the app owner only
        receives it. An unavailable location disables persistence instead of
        writing somewhere unexpected.
        """

        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppDataLocation
        )
        path = (
            Path(location) / "media_favorites.json" if location else None
        )
        return MediaFavoritesOwner(path)

    def _create_voiceover_recorder(
        self, port: QtVoiceoverCapturePort,
    ) -> VoiceoverRecorder:
        """Create the app recording owner in the per-user application data area.

        The Qt composition root owns the platform path; the app owner only
        receives it. An unavailable location disables recording instead of
        writing candidate files somewhere unexpected.
        """

        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppDataLocation
        )
        directory = Path(location) / "recordings" if location else None
        return VoiceoverRecorder(directory, port)

    def _voiceover_capture_port_pcm(
        self, capture_id: int, chunk: bytes,
    ) -> None:
        """Adapter delivery: only the chunk's own take accepts it."""

        self._voiceover_recorder.append_pcm(capture_id, chunk)

    def _voiceover_capture_port_failure(
        self, capture_id: int, code: str, message: str,
    ) -> None:
        """Adapter failure: only the running capture can be terminated by it."""

        self._voiceover_recorder.report_failure(capture_id, code, message)

    def _voiceover_tab(self, token_or_runtime: object):
        """Return the exact live tab for a runtime/token, or ``None``."""

        tab_id = getattr(token_or_runtime, "tab_id", None)
        runtime = self._tabs_by_id.get(tab_id)
        if runtime is None:
            return None
        tabs = self._workspace.observe().tabs
        return next(
            (
                tab
                for tab in tabs
                if tab.tab_id == runtime.tab_id
                and tab.session_id == runtime.session_id
                and tab.runtime_id == runtime.runtime_id
                and tab.runtime_generation == runtime.runtime_generation
            ),
            None,
        )

    def _dispatch_voiceover_commit(
        self, runtime: _TabRuntime, request: object,
    ) -> None:
        """Start one admission; the Project is written only on success."""

        panel = runtime.voiceover_panel
        if panel is None:
            return
        if not isinstance(request, VoiceoverCommitRequest):
            raise TypeError("request must be a VoiceoverCommitRequest")
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        state = self._workspace.observe()
        tab = self._voiceover_tab(runtime)
        if (
            tab is None
            or state.current_tab_id != runtime.tab_id
            or tab.status is not ProjectTabStatus.READY
        ):
            panel.show_commit_failure("voiceover_project_changed")
            return
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        ).observe()
        project = session.project
        if project is None or tab.project_revision != request.project_revision:
            panel.show_commit_failure("voiceover_project_changed")
            return
        self._cancel_voiceover_admission(runtime.tab_id)
        panel.show_commit_pending()
        future = self._voiceover_executor.submit(
            admit_voiceover_audio,
            candidate=request.candidate,
            project=project,
            name=request.asset_name,
        )
        self._voiceover_admissions[runtime.tab_id] = _VoiceoverAdmissionToken(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            project_revision=tab.project_revision,
            editing_version=session.editing.version,
            candidate_path=request.candidate.path,
            request=request,
            future=future,
        )
        if not self._voiceover_admission_timer.isActive():
            self._voiceover_admission_timer.start()

    def _cancel_voiceover_admission(self, tab_id: str) -> None:
        token = self._voiceover_admissions.pop(tab_id, None)
        if token is not None:
            token.future.cancel()
            runtime = self._tabs_by_id.get(tab_id)
            if runtime is not None and runtime.voiceover_panel is not None:
                runtime.voiceover_panel.refresh()
        if not self._voiceover_admissions:
            self._voiceover_admission_timer.stop()

    def _poll_voiceover_admissions(self) -> None:
        for tab_id in tuple(self._voiceover_admissions):
            token = self._voiceover_admissions.get(tab_id)
            if token is None or not token.future.done():
                continue
            self._voiceover_admissions.pop(tab_id, None)
            self._complete_voiceover_admission(token)
        if not self._voiceover_admissions:
            self._voiceover_admission_timer.stop()

    def _complete_voiceover_admission(
        self, token: _VoiceoverAdmissionToken,
    ) -> None:
        """Consume one admission; a stale result has zero side effects."""

        runtime = self._tabs_by_id.get(token.tab_id)
        panel = None if runtime is None else runtime.voiceover_panel
        if (
            runtime is None
            or panel is None
            or runtime.session_id != token.session_id
            or runtime.runtime_id != token.runtime_id
            or runtime.runtime_generation != token.runtime_generation
        ):
            return
        error = token.future.exception()
        if error is not None:
            code = (
                error.code
                if isinstance(error, VoiceoverRecordingError)
                else "voiceover_probe_failed"
            )
            panel.show_commit_failure(code)
            return
        admission = token.future.result()
        state = self._workspace.observe()
        tab = self._voiceover_tab(runtime)
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        ).observe()
        if (
            tab is None
            or state.current_tab_id != runtime.tab_id
            or session.project is None
            or tab.project_revision != token.project_revision
            or session.editing.version != token.editing_version
            or admission.candidate.path != token.candidate_path
        ):
            panel.show_commit_failure("voiceover_project_changed")
            return
        new_track_id = (
            f"track-{uuid4().hex}" if token.request.creates_track else None
        )
        try:
            placement = plan_voiceover_placement(
                project=session.project,
                asset=admission.asset,
                at=token.request.at,
                track_id=(
                    token.request.track_id
                    if new_track_id is None
                    else new_track_id
                ),
                name=token.request.clip_name,
            )
        except VoiceoverRecordingError as placement_error:
            panel.show_commit_failure(placement_error.code)
            return
        except (CoreError, ValueError):
            panel.show_commit_failure("voiceover_placement_rejected")
            return
        new_tracks: tuple[MediaDropNewTrack, ...] = ()
        if new_track_id is not None:
            new_tracks = (
                MediaDropNewTrack(
                    track_id=new_track_id,
                    kind=TrackKind.MEDIA,
                    name="",
                ),
            )
        payload = PlaceCommandPayload(
            at=placement.at,
            request=placement.request,
            new_tracks=new_tracks,
            magnetic=False,
            assets=(admission.asset,),
            name="Add voiceover",
        )
        self._publish_qt_interaction()
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"voiceover-command-{uuid4().hex}",
                CommandId.EDIT_PLACE,
                snapshot.workspace_revision,
                target=self._target_for_tab(tab),
                payload=payload,
            )
        )
        self._accept_command_result(result)
        if result.status is CommandResultStatus.EXECUTED:
            panel.discard_candidate_after_commit()
            panel.show_commit_success()
            self.statusBar().showMessage(
                self.tr("The recording was added to the timeline."), 5_000,
            )
            return
        panel.show_commit_failure("voiceover_placement_rejected")

    def _refresh_media_favorites(self) -> None:
        """Project one favorite snapshot onto every open Media Panel."""

        keys = self._media_favorites.favorites()
        for runtime in tuple(self._tabs_by_id.values()):
            panel_runtime = runtime.media_panel_runtime
            if panel_runtime is not None:
                panel_runtime.set_favorites(keys)

    def _toggle_media_favorite(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> None:
        """Toggle one Asset favorite without touching Project or history."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        panel_runtime = runtime.media_panel_runtime
        if panel_runtime is None:
            return
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        ).observe()
        project = session.project
        if project is None:
            return
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            return
        key = asset.semantic_media_target.normalized_absolute_path
        favorite = self._media_favorites.toggle(key)
        self._refresh_media_favorites()
        if self._media_favorites.status.error_code:
            panel_runtime.panel.show_feedback(
                self.tr(
                    "Favorites could not be saved; this change only lasts "
                    "for this session."
                )
            )
            return
        panel_runtime.panel.show_feedback(
            self.tr("Added to favorites.")
            if favorite
            else self.tr("Removed from favorites.")
        )

    def _remap_relinked_favorite(
        self, asset_id: str, previous_key: str
    ) -> None:
        """Follow one explicit Strict Relink so the favorite keeps its media.

        Only the accepted relink path calls this; nothing matches a missing
        favorite to another file by name. When the old key was not a favorite,
        nothing changes.
        """

        runtime = self._current_runtime()
        if runtime is None:
            return
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        ).observe()
        project = session.project
        if project is None:
            return
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            return
        new_key = asset.semantic_media_target.normalized_absolute_path
        if new_key == previous_key:
            return
        if self._media_favorites.relocate(previous_key, new_key):
            self._refresh_media_favorites()

    def _replace_media(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> WorkspaceCommandResult | None:
        """Run the formal Media Replace review for the exact current tab."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        initial = self._command_router.snapshot()
        target = initial.current_target
        if target is None or not self._runtime_matches_target(runtime, target):
            self.statusBar().showMessage(
                self.tr("The Media Replace target is no longer current."),
                5_000,
            )
            return None
        target_snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if target_snapshot is None:
            return None
        replace_state = target_snapshot.state_for(CommandId.MEDIA_REPLACE)
        if not replace_state.enabled:
            self.statusBar().showMessage(
                self.tr("The Project is not ready for Media Replace."),
                5_000,
            )
            return None
        session_owner = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        session = session_owner.observe()
        project = session.project
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            self.statusBar().showMessage(
                self.tr("The selected media Asset is no longer available."),
                5_000,
            )
            return None
        context = session_owner._observe_source_context()
        scope = MediaObservationScope(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            project_id=project.id,
            project_revision=session.state.project_revision,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )

        confirmation: MediaReplaceConfirmation | None = None
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            dialog = MediaReplaceReviewDialog(
                project=project,
                asset=asset,
                session=session_owner,
                scope=scope,
                observation_owner=self._workspace.media_observation_owner,
                parent=self,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    confirmation = dialog.confirmation
            finally:
                dialog.deleteLater()
        finally:
            self._command_router.update_application_interaction(modal_active=False)
            self._project_actions(self._command_router.snapshot())
            self._publish_qt_interaction()

        if confirmation is None:
            return None
        current = self._command_router.snapshot()
        current_target = current.current_target
        if (
            current.workspace_revision != initial.workspace_revision
            or current_target is None
            or not _same_import_target_revision(target, current_target)
        ):
            self.statusBar().showMessage(
                self.tr("The Media Replace review is stale and was discarded."),
                5_000,
            )
            return None
        invocation = WorkspaceCommandInvocation(
            f"media-replace-invocation-{uuid4().hex}",
            CommandId.MEDIA_REPLACE,
            initial.workspace_revision,
            target=current_target,
            payload=confirmation,
        )
        result = self._command_router.dispatch(invocation)
        accepted = self._accept_command_result(result)
        edit_result = result.project_edit_result
        if accepted and edit_result is not None:
            if getattr(edit_result.status, "value", None) == "committed":
                if runtime.source_runtime is not None:
                    runtime.source_runtime.on_media_replaced(asset_id)
                self.statusBar().showMessage(
                    self.tr(
                        "Media Replace completed; the Media Panel, Preview, "
                        "and Export were refreshed."
                    ),
                    8_000,
                )
            elif getattr(edit_result.status, "value", None) == "no_op":
                self.statusBar().showMessage(
                    self.tr("The candidate content is already in use."),
                    8_000,
                )
        return result

    def _reselect_media_streams(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> WorkspaceCommandResult | None:
        """Run strict Stream Reselect for one exact current tab and Asset."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        initial = self._command_router.snapshot()
        target = initial.current_target
        if target is None or not self._runtime_matches_target(runtime, target):
            self.statusBar().showMessage(
                self.tr("The Stream Reselect target is no longer current."),
                5_000,
            )
            return None
        target_snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if target_snapshot is None:
            return None
        reselect_state = target_snapshot.state_for(
            CommandId.MEDIA_RESELECT_STREAMS
        )
        if not reselect_state.enabled:
            self.statusBar().showMessage(
                self.tr("The Project is not ready for Stream Reselect."),
                5_000,
            )
            return None
        session_owner = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        session = session_owner.observe()
        project = session.project
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            self.statusBar().showMessage(
                self.tr("The selected media Asset is no longer available."),
                5_000,
            )
            return None
        context = session_owner._observe_source_context()
        scope = MediaObservationScope(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            project_id=project.id,
            project_revision=session.state.project_revision,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )

        confirmation: MediaStreamReselectConfirmation | None = None
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            dialog = MediaStreamReselectReviewDialog(
                project=project,
                asset=asset,
                session=session_owner,
                scope=scope,
                observation_owner=self._workspace.media_observation_owner,
                parent=self,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    confirmation = dialog.confirmation
            finally:
                dialog.deleteLater()
        finally:
            self._command_router.update_application_interaction(modal_active=False)
            self._project_actions(self._command_router.snapshot())
            self._publish_qt_interaction()

        if confirmation is None:
            return None
        current = self._command_router.snapshot()
        current_target = current.current_target
        if (
            current.workspace_revision != initial.workspace_revision
            or current_target is None
            or not _same_import_target_revision(target, current_target)
        ):
            self.statusBar().showMessage(
                self.tr("The Stream Reselect review is stale and was discarded."),
                5_000,
            )
            return None
        invocation = WorkspaceCommandInvocation(
            f"media-reselect-streams-invocation-{uuid4().hex}",
            CommandId.MEDIA_RESELECT_STREAMS,
            initial.workspace_revision,
            target=current_target,
            payload=confirmation,
        )
        result = self._command_router.dispatch(invocation)
        accepted = self._accept_command_result(result)
        edit_result = result.project_edit_result
        if accepted and edit_result is not None:
            if getattr(edit_result.status, "value", None) == "committed":
                if runtime.source_runtime is not None:
                    runtime.source_runtime.on_media_reselected(asset_id)
                self.statusBar().showMessage(
                    self.tr(
                        "Stream Reselect completed; the Media Panel, Preview, "
                        "and Export were refreshed."
                    ),
                    8_000,
                )
            elif getattr(edit_result.status, "value", None) == "no_op":
                self.statusBar().showMessage(
                    self.tr("The selected Stream bindings are already in use."),
                    8_000,
                )
        return result

    def _remove_media_asset(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> WorkspaceCommandResult | None:
        """Run the formal Media Asset removal review for the exact current tab.

        The review only removes an unreferenced Asset from the Project; it
        never touches the media file on disk. A referenced Asset is rejected
        with the exact referencing Clips and can be located in the Timeline.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        initial = self._command_router.snapshot()
        target = initial.current_target
        if target is None or not self._runtime_matches_target(runtime, target):
            self.statusBar().showMessage(
                self.tr("The Media Asset removal target is no longer current."),
                5_000,
            )
            return None
        target_snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if target_snapshot is None:
            return None
        removal_state = target_snapshot.state_for(CommandId.MEDIA_REMOVE_ASSET)
        if not removal_state.enabled:
            self.statusBar().showMessage(
                self.tr("The Project is not ready for Media Asset removal."),
                5_000,
            )
            return None
        session_owner = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        session = session_owner.observe()
        project = session.project
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            self.statusBar().showMessage(
                self.tr("The selected media Asset is no longer available."),
                5_000,
            )
            return None
        # The impact shown before confirmation always comes from the complete
        # current Project, never from the visible Timeline or a cached row.
        check = evaluate_media_asset_removal(project, asset_id=asset_id)

        confirmation: MediaRemoveAssetConfirmation | None = None
        locate_clip_ids: tuple[str, ...] = ()
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            dialog = MediaAssetRemovalDialog(
                check=check,
                asset=asset,
                parent=self,
            )
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    confirmation = dialog.confirmation
                elif dialog.locate_requested:
                    locate_clip_ids = dialog.locate_clip_ids
            finally:
                dialog.deleteLater()
        finally:
            self._command_router.update_application_interaction(modal_active=False)
            self._project_actions(self._command_router.snapshot())
            self._publish_qt_interaction()

        if locate_clip_ids:
            self._locate_timeline_clips(runtime, locate_clip_ids)
            return None
        if confirmation is None:
            return None
        current = self._command_router.snapshot()
        current_target = current.current_target
        if (
            current.workspace_revision != initial.workspace_revision
            or current_target is None
            or not _same_import_target_revision(target, current_target)
        ):
            self.statusBar().showMessage(
                self.tr(
                    "The Media Asset removal review is stale and was discarded."
                ),
                5_000,
            )
            return None
        invocation = WorkspaceCommandInvocation(
            f"media-remove-asset-invocation-{uuid4().hex}",
            CommandId.MEDIA_REMOVE_ASSET,
            initial.workspace_revision,
            target=current_target,
            payload=confirmation,
        )
        result = self._command_router.dispatch(invocation)
        accepted = self._accept_command_result(result)
        edit_result = result.project_edit_result
        if accepted and edit_result is not None:
            if getattr(edit_result.status, "value", None) == "committed":
                self.statusBar().showMessage(
                    self.tr(
                        "Removed the Asset from the Project. The media file on "
                        "disk was not changed."
                    ),
                    8_000,
                )
            elif getattr(edit_result.status, "value", None) == "rejected":
                self.statusBar().showMessage(
                    self.tr(
                        "The Asset is still referenced and was not removed."
                    ),
                    8_000,
                )
        return result

    # -- Media Bin organization and Asset metadata -------------------------

    def _organization_target(
        self,
        runtime: _TabRuntime,
    ) -> WorkspaceCommandTarget | None:
        """Return the exact Router target for one live tab runtime."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        target = self._command_router.snapshot().current_target
        if target is None or not self._runtime_matches_target(runtime, target):
            return None
        return target

    def _current_organization_project(self, runtime: _TabRuntime):
        try:
            observation = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            ).observe()
        except (RuntimeError, ValueError, WorkspaceOperationError):
            return None
        return observation.project

    def _organization_form_baseline(
        self,
        runtime: _TabRuntime,
    ) -> tuple[WorkspaceCommandStateSnapshot, WorkspaceCommandTarget] | None:
        """Capture the exact form baseline **before** a modal form opens.

        A form (bin name, deletion review, Asset info) is only ever applied to
        the Project state it was shown for. The captured pair binds the exact
        workspace revision and tab/session/runtime/project revision; the
        accepted form is re-checked against it instead of being wrapped onto a
        newer Project version.
        """

        initial = self._command_router.snapshot()
        target = self._organization_target(runtime)
        if target is None:
            return None
        return initial, target

    def _organization_form_still_current(
        self,
        initial: WorkspaceCommandStateSnapshot,
        target: WorkspaceCommandTarget,
    ) -> bool:
        """Whether an accepted form still describes the exact same Project."""

        current = self._command_router.snapshot()
        current_target = current.current_target
        return (
            current.workspace_revision == initial.workspace_revision
            and current_target is not None
            and _same_import_target_revision(target, current_target)
        )

    def _discard_stale_organization_form(self, text: str) -> None:
        """Report one discarded form without dispatching any command."""

        self.statusBar().showMessage(text, 5_000)

    def _dispatch_organization(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
        payload: object,
        *,
        stale_text: str,
        success_text: str,
        no_op_text: str,
    ) -> WorkspaceCommandResult | None:
        """Dispatch one Media organization command through the unique Router."""

        initial = self._command_router.snapshot()
        target = initial.current_target
        if target is None or not self._runtime_matches_target(runtime, target):
            self.statusBar().showMessage(stale_text, 5_000)
            return None
        target_snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if target_snapshot is None:
            return None
        if not target_snapshot.state_for(command_id).enabled:
            self.statusBar().showMessage(
                self.tr("The Project is not ready for this media change."),
                5_000,
            )
            return None
        invocation = WorkspaceCommandInvocation(
            f"media-organization-invocation-{uuid4().hex}",
            command_id,
            initial.workspace_revision,
            target=target,
            payload=payload,
        )
        result = self._command_router.dispatch(invocation)
        accepted = self._accept_command_result(result)
        edit_result = result.project_edit_result
        if accepted and edit_result is not None:
            status = getattr(edit_result.status, "value", None)
            if status == "committed":
                self.statusBar().showMessage(success_text, 8_000)
            elif status == "no_op":
                self.statusBar().showMessage(no_op_text, 8_000)
            elif status == "rejected":
                self.statusBar().showMessage(
                    self.tr(
                        "The media change was refused; nothing was modified."
                    ),
                    8_000,
                )
        return result

    def _create_media_bin(
        self,
        runtime: _TabRuntime,
        parent_id: str,
    ) -> WorkspaceCommandResult | None:
        """Create one media bin under the current (or explicitly chosen) bin."""

        baseline = self._organization_form_baseline(runtime)
        if baseline is None:
            self.statusBar().showMessage(
                self.tr("The Media Panel target is no longer current."),
                5_000,
            )
            return None
        initial, target = baseline
        project = self._current_organization_project(runtime)
        if project is None:
            return None
        parent = None if not parent_id else parent_id
        parent_bin = (
            None if parent is None else project.find_media_bin(parent)
        )
        if parent is not None and parent_bin is None:
            self.statusBar().showMessage(
                self.tr("The selected media bin no longer exists."),
                5_000,
            )
            return None
        dialog = MediaBinNameDialog(
            title=self.tr("New Media Bin"),
            parent=self,
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            name = dialog.name
        finally:
            dialog.deleteLater()
        if not name:
            return None
        if not self._organization_form_still_current(initial, target):
            self._discard_stale_organization_form(
                self.tr(
                    "The media bin creation form is stale and was discarded."
                )
            )
            return None
        payload = MediaCreateBinCommandPayload(
            bin_id=f"bin-{uuid4().hex}",
            name=name,
            parent_id=parent,
        )
        result = self._dispatch_organization(
            runtime,
            CommandId.MEDIA_CREATE_BIN,
            payload,
            stale_text=self.tr(
                "The media bin change target is no longer current."
            ),
            success_text=self.tr("Created the media bin \"{name}\".").format(
                name=name
            ),
            no_op_text=self.tr("The media bin already exists."),
        )
        if result is not None and result.status is CommandResultStatus.OWNER_ERROR:
            self.statusBar().showMessage(
                self.tr(
                    "The media bin was refused. Bin names must be unique among "
                    "siblings."
                ),
                8_000,
            )
        elif result is not None and (
            result.status is CommandResultStatus.EXECUTED
        ):
            runtime.media_panel_runtime.set_bin_scope(payload.bin_id)
        return result

    def _rename_media_bin(
        self,
        runtime: _TabRuntime,
        bin_id: str,
    ) -> WorkspaceCommandResult | None:
        baseline = self._organization_form_baseline(runtime)
        if baseline is None:
            return None
        initial, target = baseline
        project = self._current_organization_project(runtime)
        if project is None:
            return None
        current = project.find_media_bin(bin_id)
        if current is None:
            self.statusBar().showMessage(
                self.tr("The selected media bin no longer exists."),
                5_000,
            )
            return None
        dialog = MediaBinNameDialog(
            title=self.tr("Rename Media Bin"),
            initial_name=current.name,
            parent=self,
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            name = dialog.name
        finally:
            dialog.deleteLater()
        if not name:
            return None
        if not self._organization_form_still_current(initial, target):
            self._discard_stale_organization_form(
                self.tr(
                    "The media bin rename form is stale and was discarded."
                )
            )
            return None
        if name == current.name:
            return None
        return self._dispatch_organization(
            runtime,
            CommandId.MEDIA_RENAME_BIN,
            MediaRenameBinCommandPayload(bin_id=bin_id, name=name),
            stale_text=self.tr(
                "The media bin change target is no longer current."
            ),
            success_text=self.tr("Renamed the media bin to \"{name}\".").format(
                name=name
            ),
            no_op_text=self.tr("The media bin keeps its name."),
        )

    def _delete_media_bin(
        self,
        runtime: _TabRuntime,
        bin_id: str,
    ) -> WorkspaceCommandResult | None:
        """Confirm the exact promotion impact, then delete one media bin."""

        baseline = self._organization_form_baseline(runtime)
        if baseline is None:
            self.statusBar().showMessage(
                self.tr("The Media Panel target is no longer current."),
                5_000,
            )
            return None
        initial, target = baseline
        project = self._current_organization_project(runtime)
        if project is None:
            return None
        check = evaluate_media_bin_deletion(project, bin_id=bin_id)
        destination_scope = (
            "all"
            if check.impact is None or check.impact.parent_id is None
            else check.impact.parent_id
        )
        confirmation: MediaDeleteBinCommandPayload | None = None
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            dialog = MediaBinDeletionDialog(check=check, parent=self)
            try:
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    confirmation = dialog.confirmation
            finally:
                dialog.deleteLater()
        finally:
            self._command_router.update_application_interaction(
                modal_active=False
            )
            self._project_actions(self._command_router.snapshot())
            self._publish_qt_interaction()
        if confirmation is None:
            return None
        if not self._organization_form_still_current(initial, target):
            self._discard_stale_organization_form(
                self.tr(
                    "The media bin deletion review is stale and was discarded."
                )
            )
            return None
        result = self._dispatch_organization(
            runtime,
            CommandId.MEDIA_DELETE_BIN,
            confirmation,
            stale_text=self.tr(
                "The media bin deletion target is no longer current."
            ),
            success_text=self.tr(
                "Deleted the media bin. Its contents moved up one level and no "
                "media file was changed."
            ),
            no_op_text=self.tr("The media bin was already deleted."),
        )
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            # Browse the destination instead of an identity that no longer
            # exists; the panel would otherwise fall back to all assets.
            runtime.media_panel_runtime.set_bin_scope(destination_scope)
        return result

    def _move_media_assets(
        self,
        runtime: _TabRuntime,
        asset_ids: object,
        bin_id: str | None,
    ) -> WorkspaceCommandResult | None:
        """Move the current visible selection into one bin atomically."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        values = tuple(dict.fromkeys(tuple(asset_ids or ())))
        if not values:
            return None
        payload = MediaMoveAssetsCommandPayload(
            asset_ids=values,
            bin_id=bin_id,
        )
        return self._dispatch_organization(
            runtime,
            CommandId.MEDIA_MOVE_ASSETS,
            payload,
            stale_text=self.tr(
                "The media organization target is no longer current."
            ),
            success_text=self.tr("Moved {count} asset(s).").format(
                count=len(values)
            ),
            no_op_text=self.tr("Those assets are already in that bin."),
        )

    def _edit_asset_metadata(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> WorkspaceCommandResult | None:
        """Edit the display name, notes and tags of one Asset."""

        baseline = self._organization_form_baseline(runtime)
        if baseline is None:
            self.statusBar().showMessage(
                self.tr("The Media Panel target is no longer current."),
                5_000,
            )
            return None
        initial, target = baseline
        project = self._current_organization_project(runtime)
        if project is None:
            return None
        asset = next(
            (value for value in project.assets if value.id == asset_id),
            None,
        )
        if asset is None:
            self.statusBar().showMessage(
                self.tr("The selected media Asset is no longer available."),
                5_000,
            )
            return None
        dialog = MediaAssetInfoDialog(asset=asset, parent=self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            metadata = dialog.user_metadata
        finally:
            dialog.deleteLater()
        if not self._organization_form_still_current(initial, target):
            self._discard_stale_organization_form(
                self.tr("The asset info form is stale and was discarded.")
            )
            return None
        return self._dispatch_organization(
            runtime,
            CommandId.MEDIA_SET_ASSET_METADATA,
            MediaSetAssetMetadataCommandPayload(
                asset_id=asset_id,
                user_metadata=metadata,
            ),
            stale_text=self.tr(
                "The media metadata target is no longer current."
            ),
            success_text=(
                self.tr("Cleared the asset overrides.")
                if metadata is None
                else self.tr("Updated the asset info.")
            ),
            no_op_text=self.tr("The asset info is unchanged."),
        )

    def _locate_timeline_clips(
        self,
        runtime: _TabRuntime,
        clip_ids: tuple[str, ...],
    ) -> None:
        """Select referencing Clips and fit them through the Timeline owner."""

        if not clip_ids:
            return
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or tab.session_id != runtime.session_id:
            return
        runtime.timeline._focus_input()
        self._publish_timeline_selection(runtime, tuple(clip_ids))
        self._dispatch_timeline_viewport_command(
            CommandId.VIEW_TIMELINE_FIT_SELECTION
        )

    def save_current(self) -> WorkspaceLifecycleResult | None:
        tab = self._current_tab()
        if tab is None:
            return None
        target = self._target_for_tab(tab)
        request = SaveWorkspaceProjectRequest(
                tab.tab_id,
                tab.session_id,
                target.expected_tab_revision,
                target.expected_session_revision,
                target.expected_project_revision,
            )
        result = self._run_lifecycle_invocation(
            WorkspaceCommandInvocation(
                f"save-invocation-{uuid4().hex}",
                CommandId.DOCUMENT_SAVE,
                self._workspace.observe().workspace_revision,
                target=target,
                payload=request,
            )
        )
        if result is None:
            return None
        lifecycle = result.lifecycle_result
        if (
            result.status is CommandResultStatus.OWNER_ERROR
            and lifecycle is not None
            and lifecycle.project_session_result is not None
            and lifecycle.project_session_result.error is not None
            and lifecycle.project_session_result.error.code
            is ProjectSessionErrorCode.SAVE_AS_REQUIRED
            and result.origin.target is not None
        ):
            origin_tab = _tab_for_target(
                lifecycle.workspace_state, result.origin.target
            )
            if origin_tab is None:
                return result.lifecycle_result
            saved_as = self._save_target_as(origin_tab)
            return None if saved_as is None else saved_as.lifecycle_result
        return result.lifecycle_result

    def save_current_as(
        self, path: Path | None = None
    ) -> WorkspaceLifecycleResult | None:
        tab = self._current_tab()
        if tab is None:
            return None
        result = self._save_target_as(tab, path)
        return None if result is None else result.lifecycle_result

    def _save_target_as(
        self,
        origin_tab: ProjectTabState,
        path: Path | None = None,
    ) -> WorkspaceCommandResult | None:
        origin = self._target_for_tab(origin_tab)
        if self._dialog_flow_busy(("save", origin.tab_id)):
            return None
        initial = self._begin_target_dialog(CommandId.DOCUMENT_SAVE_AS, origin)
        if initial is None:
            return None
        target = path
        if target is None:
            target = self._choose_lifecycle_path(
                ("save", origin.tab_id),
                lambda: self._choose_save_path(
                    f'Save "{origin_tab.display_name}" As'
                ),
            )
        if target is None:
            self._cancel_target_dialog(initial)
            return None
        request = SaveWorkspaceProjectAsRequest(
                origin.tab_id,
                origin.session_id,
                target.resolve(),
                target.exists(),
                origin.expected_tab_revision,
                origin.expected_session_revision,
                origin.expected_project_revision,
            )
        result = self._run_target_dialog_resume(initial, request)
        if (
            result is not None
            and result.lifecycle_result is not None
            and result.lifecycle_result.status
            is WorkspaceLifecycleResultStatus.COMMITTED
        ):
            self._remember_recent_project(target.resolve())
        return result

    def undo_current(self) -> WorkspaceCommandResult:
        return self._dispatch_edit_invocation(
            self._create_current_edit_invocation(CommandId.EDIT_UNDO)
        )

    def redo_current(self) -> WorkspaceCommandResult:
        return self._dispatch_edit_invocation(
            self._create_current_edit_invocation(CommandId.EDIT_REDO)
        )

    def close_current(self) -> bool:
        index = self._tabs.currentIndex()
        if index < 0:
            return True
        return self._close_index(index)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stop_workspace_layout_motion()
        if (
            self._workspace.observe().status is WorkspaceStatus.CLOSED
            and not self._exit_driver.active
            and not self._lifecycle_driver.active
        ):
            self._exit_driver.end_transaction_if_idle()
            self._lifecycle_driver.shutdown_if_idle()
            self._close_project_recovery()
            event.accept()
            return
        event.ignore()
        self.request_exit()

    def _close_voiceover_recorder(self) -> None:
        """Exit path: stop capture and delete still-unconfirmed candidates."""

        timer = getattr(self, "_voiceover_admission_timer", None)
        if timer is not None:
            timer.stop()
        for token in tuple(
            getattr(self, "_voiceover_admissions", {}).values()
        ):
            token.future.cancel()
        admissions = getattr(self, "_voiceover_admissions", None)
        if admissions is not None:
            admissions.clear()
        executor = getattr(self, "_voiceover_executor", None)
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=True)
        recorder = getattr(self, "_voiceover_recorder", None)
        if recorder is not None:
            recorder.close()

    def _close_project_recovery(self, *, timeout: float = 2.0) -> None:
        """Flush the bounded recovery writer and release its owner."""
        timer = getattr(self, "_recovery_timer", None)
        if timer is not None:
            timer.stop()
        owner = getattr(self, "_project_recovery", None)
        if owner is not None:
            owner.close(timeout)
        self._close_voiceover_recorder()

    def request_exit(self) -> WorkspaceCommandResult | None:
        self._stop_workspace_layout_motion()
        state = self._workspace.observe()
        if state.status is WorkspaceStatus.CLOSED:
            return self._exit_last_result
        if self._exit_modal_active:
            self._focus_exit_dialog()
            return self._exit_last_result
        if self._exit_transaction_active:
            self._drive_exit_state(state, force_prompt=True)
            return self._exit_last_result

        self._exit_transaction_active = True
        self._exit_effect_requested = False
        self._exit_observed_revision = state.workspace_revision
        self._capture_exit_focus()
        invocation = WorkspaceCommandInvocation(
            f"exit-invocation-{uuid4().hex}",
            CommandId.APPLICATION_EXIT,
            state.workspace_revision,
            payload=ExitWorkspaceRequest(state.workspace_revision),
        )
        try:
            result = self._command_router.dispatch(invocation)
        except RuntimeError as error:
            self._handle_exit_runtime_failure(
                error,
                message="workspace_exit_worker_failed",
            )
            return None
        self._accept_exit_command_result(result)
        return result

    def _stop_workspace_layout_motion(
        self,
        runtime: _TabRuntime | None = None,
    ) -> None:
        runtimes = (
            (runtime,)
            if runtime is not None
            else tuple(self._tabs_by_id.values())
        )
        for owned_runtime in runtimes:
            owned_runtime.workspace_layout._stop_and_reset_handle_motion()

    def _build_actions(self) -> None:
        definitions = (
            (
                "new",
                CommandId.DOCUMENT_NEW,
                self.tr("&New"),
                QKeySequence.StandardKey.New,
                self.new_project,
            ),
            (
                "open",
                CommandId.DOCUMENT_OPEN,
                self.tr("&Open…"),
                QKeySequence.StandardKey.Open,
                self.open_project,
            ),
            (
                "import_media",
                CommandId.MEDIA_IMPORT,
                self.tr("&Import Media…"),
                QKeySequence(),
                self._import_media,
            ),
            (
                "save",
                CommandId.DOCUMENT_SAVE,
                self.tr("&Save"),
                QKeySequence.StandardKey.Save,
                self.save_current,
            ),
            (
                "save_as",
                CommandId.DOCUMENT_SAVE_AS,
                self.tr("Save &As…"),
                QKeySequence.StandardKey.SaveAs,
                self.save_current_as,
            ),
            (
                "close",
                CommandId.DOCUMENT_CLOSE,
                self.tr("&Close Tab"),
                QKeySequence.StandardKey.Close,
                self.close_current,
            ),
            (
                "undo",
                CommandId.EDIT_UNDO,
                self.tr("&Undo"),
                QKeySequence.StandardKey.Undo,
                self.undo_current,
            ),
            (
                "redo",
                CommandId.EDIT_REDO,
                self.tr("&Redo"),
                QKeySequence.StandardKey.Redo,
                self.redo_current,
            ),
            (
                "split",
                CommandId.EDIT_SPLIT,
                self.tr("Split at &Playhead"),
                QKeySequence("Ctrl+B"),
                self._split_current_at_playhead,
            ),
            (
                "copy",
                CommandId.EDIT_COPY,
                self.tr("&Copy Clips"),
                QKeySequence.StandardKey.Copy,
                self._copy_current,
            ),
            (
                "paste",
                CommandId.EDIT_PASTE,
                self.tr("&Paste Clips"),
                QKeySequence.StandardKey.Paste,
                self._paste_current,
            ),
            (
                "duplicate",
                CommandId.EDIT_DUPLICATE,
                self.tr("D&uplicate Clips"),
                QKeySequence("Ctrl+D"),
                self._duplicate_current,
            ),
            (
                "detach",
                CommandId.EDIT_DETACH,
                self.tr("Detach &All Elements"),
                QKeySequence(),
                self._detach_current,
            ),
            (
                "mute_audio",
                CommandId.EDIT_SET_CLIP_MUTE,
                self.tr("&Mute/Unmute Audio Clip"),
                QKeySequence(),
                self._toggle_clip_mute_current,
            ),
            (
                "delete",
                CommandId.EDIT_DELETE,
                self.tr("&Delete Clips"),
                QKeySequence(),
                self._delete_current,
            ),
            (
                "add_video_track",
                CommandId.EDIT_ADD_TRACK,
                self.tr("Add &Video Track"),
                QKeySequence(),
                self._add_video_track_current,
            ),
            (
                "add_audio_track",
                CommandId.EDIT_ADD_TRACK,
                self.tr("Add Audio &Track"),
                QKeySequence(),
                self._add_audio_track_current,
            ),
            (
                "export",
                CommandId.EXPORT_OPEN_PANEL,
                self.tr("&Export…"),
                QKeySequence(),
                self._open_export_panel,
            ),
            (
                "exit",
                CommandId.APPLICATION_EXIT,
                self.tr("E&xit"),
                QKeySequence.StandardKey.Quit,
                self.request_exit,
            ),
            (
                "recovery",
                CommandId.APPLICATION_SHOW_RECOVERY,
                self.tr("Recover Unsaved Work…"),
                QKeySequence(),
                self._show_recovery_command,
            ),
            (
                "diagnostics",
                CommandId.APPLICATION_SHOW_DIAGNOSTICS,
                self.tr("Diagnostics…"),
                QKeySequence(),
                self._show_diagnostics_command,
            ),
            (
                "timeline_zoom_out",
                CommandId.VIEW_TIMELINE_ZOOM_OUT,
                self.tr("Zoom Out"),
                QKeySequence("-"),
                lambda: self._dispatch_timeline_viewport_command(
                    CommandId.VIEW_TIMELINE_ZOOM_OUT
                ),
            ),
            (
                "timeline_zoom_in",
                CommandId.VIEW_TIMELINE_ZOOM_IN,
                self.tr("Zoom In"),
                QKeySequence("+"),
                lambda: self._dispatch_timeline_viewport_command(
                    CommandId.VIEW_TIMELINE_ZOOM_IN
                ),
            ),
            (
                "timeline_fit_sequence",
                CommandId.VIEW_TIMELINE_FIT_SEQUENCE,
                self.tr("Fit Sequence"),
                QKeySequence(),
                lambda: self._dispatch_timeline_viewport_command(
                    CommandId.VIEW_TIMELINE_FIT_SEQUENCE
                ),
            ),
            (
                "timeline_fit_selection",
                CommandId.VIEW_TIMELINE_FIT_SELECTION,
                self.tr("Fit Selection"),
                QKeySequence(),
                lambda: self._dispatch_timeline_viewport_command(
                    CommandId.VIEW_TIMELINE_FIT_SELECTION
                ),
            ),
        )
        for key, command_id, label, shortcut, callback in definitions:
            action = QAction(label, self)
            action.setShortcut(shortcut)
            aliases = {
                "redo": ("Ctrl+Shift+Z",),
                "timeline_zoom_out": ("Ctrl+-",),
                "timeline_zoom_in": ("Ctrl++", "Ctrl+="),
            }.get(key, ())
            if aliases:
                action.setShortcuts([
                    shortcut, *(QKeySequence(value) for value in aliases),
                ])
            action.setToolTip(label.replace("&", "").replace("…", ""))
            action.setStatusTip(label.replace("&", "").replace("…", ""))
            if command_id in {
                CommandId.EDIT_DELETE,
                CommandId.EDIT_SPLIT,
                CommandId.EDIT_DETACH,
                CommandId.EDIT_SET_CLIP_MUTE,
                CommandId.EDIT_COPY,
                CommandId.EDIT_PASTE,
                CommandId.EDIT_DUPLICATE,
            }:
                action.setAutoRepeat(False)
            action.setObjectName(f"movix-action-{key}")
            action.setProperty("movixCommandId", command_id.value)
            action.triggered.connect(lambda _checked=False, fn=callback: fn())
            self._actions[key] = action
            self._action_commands[key] = command_id
        # The keyboard reference is presentation only: it owns no CommandId and
        # no Project effect, so it stays outside the command-projected action
        # table while reading that table for its content.
        self._shortcut_reference_action = QAction(
            self.tr("Keyboard Shortcuts…"), self
        )
        self._shortcut_reference_action.setObjectName(
            "movix-shortcut-reference-action"
        )
        self._shortcut_reference_action.setShortcut(QKeySequence("F1"))
        self._shortcut_reference_action.setToolTip(
            self.tr("Show every implemented shortcut")
        )
        self._shortcut_reference_action.setStatusTip(
            self.tr("Show every implemented shortcut")
        )
        self._shortcut_reference_action.triggered.connect(
            self._show_shortcut_reference
        )
        self.addAction(self._shortcut_reference_action)
        # The History surface is read-only presentation of the observed
        # history, so it owns no CommandId and no command projection.
        self._history_action = QAction(self.tr("History…"), self)
        self._history_action.setObjectName("movix-history-action")
        self._history_action.setShortcut(QKeySequence("Ctrl+Shift+H"))
        self._history_action.setToolTip(
            self.tr("Show every committed step of this tab")
        )
        self._history_action.setStatusTip(
            self.tr("Show every committed step of this tab")
        )
        self._history_action.triggered.connect(self._show_history)
        self.addAction(self._history_action)
        self._build_task_layout_actions()

    def _build_task_layout_actions(self) -> None:
        """Create the built-in task layout entries owned by this window.

        These are view commands only: they reorganize the existing panes and
        persist an application-level layout choice. They own no Project,
        history, dirty or task state, and they add no Project field.
        """

        self._task_layout_actions: dict[str, QAction] = {}
        self._task_layout_group = QActionGroup(self)
        self._task_layout_group.setExclusive(True)
        for key, label in (
            ("edit", self.tr("Editing")),
            ("color", self.tr("Color")),
            ("audio", self.tr("Audio")),
            ("delivery", self.tr("Delivery")),
        ):
            action = QAction(label, self)
            action.setObjectName(f"movix-task-layout-{key}")
            action.setCheckable(True)
            hint = self.tr(
                "Reorganize the existing panels for {task}."
            ).format(task=label)
            action.setToolTip(hint)
            action.setStatusTip(hint)
            action.triggered.connect(
                lambda _checked=False, layout=key: self._apply_task_layout(
                    layout
                )
            )
            self._task_layout_group.addAction(action)
            self._task_layout_actions[key] = action
        self._restore_layout_action = QAction(
            self.tr("Restore Default Layout"), self
        )
        self._restore_layout_action.setObjectName(
            "movix-task-layout-restore"
        )
        restore_hint = self.tr(
            "Return every panel to the default Editing proportions."
        )
        self._restore_layout_action.setToolTip(restore_hint)
        self._restore_layout_action.setStatusTip(restore_hint)
        self._restore_layout_action.triggered.connect(
            lambda _checked=False: self._apply_task_layout("edit")
        )
        self._task_layout_id = "edit"
        self._sync_task_layout_actions()

    def _apply_task_layout(self, layout_id: str) -> None:
        """Apply one built-in layout to every tab without changing any truth."""

        applied = False
        for runtime in self._tabs_by_id.values():
            if runtime.workspace_layout.apply_task_layout(layout_id):
                applied = True
        if not applied:
            return
        self._task_layout_id = layout_id
        self._sync_task_layout_actions()
        label = self._task_layout_actions[layout_id].text()
        self.statusBar().showMessage(
            self.tr("Workspace layout: {layout}").format(layout=label),
            5_000,
        )

    def _sync_task_layout_actions(self) -> None:
        current = self._task_layout_id
        action = self._task_layout_actions.get(current)
        if action is not None and not action.isChecked():
            action.setChecked(True)

    def shortcut_reference_rows(self) -> tuple[object, ...]:
        """Build the reference from the real action bindings plus Timeline keys.

        Window rows come from the registered ``QAction`` objects, so the
        displayed key sequences (including aliases) cannot drift from what the
        command bus actually triggers. Timeline-focus rows come from the leaf
        module that consumes those keys itself.
        """

        rows: list[object] = []
        for key, action in self._actions.items():
            command_id = self._action_commands.get(key)
            keys = tuple(
                sequence.toString()
                for sequence in action.shortcuts()
                if not sequence.isEmpty()
            )
            if not keys or command_id is None:
                continue
            rows.append(
                _ShortcutRow(
                    group=command_id.value.split(".", 1)[0],
                    name=_action_display_text(action),
                    keys=keys,
                )
            )
        for command_value, keys in TIMELINE_FOCUS_SHORTCUTS:
            name = next(
                (
                    _action_display_text(action)
                    for key, action in self._actions.items()
                    if self._action_commands.get(key) is not None
                    and self._action_commands[key].value == command_value
                ),
                None,
            )
            if name is None:
                name = {
                    "timeline.cancel": self.tr("Cancel the current gesture"),
                    "timeline.suspend_snap": self.tr("Suspend snapping"),
                }.get(command_value)
            if name is None:
                continue
            rows.append(
                _ShortcutRow(
                    group="timeline",
                    name=name,
                    keys=keys,
                    scope=self.tr("Timeline focus"),
                )
            )
        workspace_labels = {
            TOGGLE: self.tr("Play/Pause"),
            PREVIOUS_FRAME: self.tr("Previous Frame"),
            NEXT_FRAME: self.tr("Next Frame"),
            GO_START: self.tr("Go to Sequence Start"),
            GO_END: self.tr("Go to Sequence End"),
            MARK_IN: self.tr("Mark Source In"),
            MARK_OUT: self.tr("Mark Source Out"),
            RECORD_IN: self.tr("Set Record In"),
            RECORD_OUT: self.tr("Set Record Out"),
            MUTE_CLIP: self.tr("Mute/Unmute Audio Clip"),
            BLADE_TOOL: self.tr("Blade Tool"),
            SELECT_TOOL: self.tr("Selection Tool"),
            FOCUS_MEDIA: self.tr("Focus Media Panel"),
            FOCUS_TIMELINE: self.tr("Focus Timeline"),
            FOCUS_INSPECTOR: self.tr("Focus Inspector"),
            FOCUS_ASSISTANT: self.tr("Focus Assistant"),
            RESET_MONITOR_ZOOM: self.tr("Reset Monitor Zoom"),
        }
        rows.append(
            _ShortcutRow(
                group="edit",
                name=_action_display_text(self._history_action),
                keys=tuple(
                    sequence.toString()
                    for sequence in self._history_action.shortcuts()
                    if not sequence.isEmpty()
                ),
                scope=self.tr("Anywhere"),
            )
        )
        scope_texts = {
            "any": self.tr("Anywhere"),
            "any_without_text": self.tr("Anywhere except a text field"),
            "timeline": self.tr("Timeline or Program monitor focus"),
        }
        for token, group, keys, _source in WORKSPACE_SHORTCUTS:
            rows.append(
                _ShortcutRow(
                    group=group,
                    name=workspace_labels[token],
                    keys=keys,
                    scope=scope_texts[scope_note_for(token)],
                )
            )
        return tuple(rows)

    def _show_history(self) -> None:
        """Open the read-only History surface for the current tab."""

        runtime = self._current_runtime()
        if runtime is None:
            self.statusBar().showMessage(
                self.tr("Open a project to see its history."),
                5_000,
            )
            return
        tab = self._current_tab()
        if tab is None:
            return
        session = self._workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        history = session.observe().editing.history
        dialog = _HistoryDialog(history, self)
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def _show_shortcut_reference(self) -> None:
        """Open the keyboard reference and return focus to the caller."""

        previous = QApplication.focusWidget()
        _open_shortcut_reference(
            self,
            self.shortcut_reference_rows(),
            restore_focus=previous if isValid(previous) else None,
        )

    def _sync_from_workspace(self) -> None:
        state = self._workspace.observe()
        previous_page = self._tabs.currentWidget()
        previous_runtime = next(
            (
                runtime
                for runtime in self._tabs_by_id.values()
                if runtime.page is previous_page
            ),
            None,
        )
        for runtime in self._tabs_by_id.values():
            runtime.viewport_acceptance_open = False
        self._syncing_tabs = True
        try:
            live_tabs = {tab.tab_id: tab for tab in state.tabs}
            for tab_id in tuple(self._tabs_by_id):
                runtime = self._tabs_by_id[tab_id]
                tab = live_tabs.get(tab_id)
                identity_changed = tab is not None and (
                    tab.session_id != runtime.session_id
                    or tab.runtime_id != runtime.runtime_id
                    or tab.runtime_generation != runtime.runtime_generation
                ) and (
                    state.status is WorkspaceStatus.ACTIVE
                    and tab.status is ProjectTabStatus.READY
                )
                if tab is None or identity_changed:
                    runtime.viewport_acceptance_open = False
                    runtime.workspace_layout._stop_and_reset_handle_motion()
                    self._cancel_runtime_drag(runtime)
                    runtime.timeline._revoke_acceptance(clear_projection=True)
                    runtime.render_owner.revoke()
                    if runtime.media_panel_runtime is not None:
                        runtime.media_panel_runtime.close()
                    if runtime.timeline_resource_runtime is not None:
                        runtime.timeline_resource_runtime.close()
                    runtime.timeline._close_renderer()
                    if self._semantic_theme_owner is not None:
                        self._semantic_theme_owner.unregister_sink(
                            runtime.timeline
                        )
                        self._semantic_theme_owner.unregister_sink(
                            runtime.preview_panel
                        )
                    if runtime.source_runtime is not None:
                        runtime.source_runtime.close()
                    if runtime.export_runtime is not None:
                        runtime.export_runtime.close()
                        self._command_router._unbind_export_runtime(
                            runtime.export_runtime
                        )
                    if runtime.media_validation_runtime is not None:
                        runtime.media_validation_runtime.close()
                    if runtime.preview_runtime is not None:
                        runtime.preview_runtime.close()
                        self._command_router._unbind_preview_runtime(
                            runtime.preview_runtime
                        )
                    if runtime.media_audition_runtime is not None:
                        runtime.media_audition_runtime.close()
                    voiceover_panel = runtime.voiceover_panel
                    if voiceover_panel is not None:
                        voiceover_panel.stop_audition()
                    self._cancel_voiceover_admission(tab_id)
                    self._voiceover_recorder.discard(
                        VoiceoverOwner(runtime.tab_id, runtime.session_id)
                    )
                    if runtime.caption_import_owner is not None:
                        # A closed tab can never accept a late SRT candidate.
                        runtime.caption_import_owner.close()
                        runtime.caption_import_owner = None
                    runtime.caption_import_request_id = None
                    runtime.caption_selected_cue_id = None
                    closing_attention = runtime.save_failure_message
                    self._tabs_by_id.pop(tab_id, None)
                    if (
                        closing_attention is not None
                        and self.statusBar().currentMessage()
                        == closing_attention
                    ):
                        # Closing the tab clears its durable attention, and the
                        # status bar must not keep explaining a closed tab.
                        self.statusBar().clearMessage()
                    self._monitor_bypass_by_tab.pop(tab_id, None)
                    self._monitor_color_bypass_by_tab.pop(tab_id, None)
                    self._color_check_by_tab.pop(tab_id, None)
                    runtime.preview_panel.scopes_panel().shutdown()
                    self._keyframe_parameter_by_tab.pop(tab_id, None)
                    self._keyframe_selection_by_tab.pop(tab_id, None)
                    self._keyframe_navigation_pending.pop(tab_id, None)
                    self._cancel_clip_paste_admission(tab_id)
                    self._cancel_chat_edit_transition_admission(tab_id)
                    # A closed tab can never accept a late AI answer.
                    runtime.workspace_layout.shutdown_assistant()
                    self._pending_append_tokens.pop(tab_id, None)
                    self._pending_insert_tokens.pop(tab_id, None)
                    self._pending_overwrite_tokens.pop(tab_id, None)
                    self._clear_pending_drop(tab_id)
                    if runtime.timeline.media_drag_active:
                        runtime.timeline.cancel_media_drag("tab_close")
                        self._set_timeline_escape_shortcut_enabled(True)
                    self._timeline_drag_owner.retire(
                        tab_id=runtime.tab_id,
                        session_id=runtime.session_id,
                        runtime_id=runtime.runtime_id,
                        runtime_generation=runtime.runtime_generation,
                    )
                    index = self._tabs.indexOf(runtime.page)
                    if index >= 0:
                        self._tabs.removeTab(index)
                    runtime.page.deleteLater()
            for desired_index, tab in enumerate(state.tabs):
                runtime = self._tabs_by_id.get(tab.tab_id)
                if runtime is None:
                    runtime = self._create_tab_runtime(tab)
                    self._tabs_by_id[tab.tab_id] = runtime
                    self._tabs.insertTab(desired_index, runtime.page, "")
                    # The canvas object view is published once the runtime is
                    # registered, because it resolves the tab's accepted
                    # interaction projection.
                    self._refresh_canvas_selection_editor(runtime, tab)
                    self._project_cover_frame_panel(runtime, tab)
                elif tab.project_revision != runtime.project_revision:
                    if runtime.media_audition_runtime is not None:
                        runtime.media_audition_runtime.stop()
                    runtime.workspace_layout._stop_and_reset_handle_motion()
                    self._cancel_runtime_drag(runtime)
                    if runtime.timeline_resource_runtime is not None:
                        # Re-establish acceptance for the edited Project without
                        # dropping still-valid pixels first: ``refresh_project``
                        # below reconciles identity and re-publishes retained
                        # samples synchronously, so a Project edit never blanks
                        # every Clip before the next event-loop tick.
                        runtime.timeline_resource_runtime.revoke(
                            stale=True,
                            keep_images=True,
                        )
                    self._project_program_settings(runtime, tab)
                    view_model = self._timeline_drag_owner.build_view_model(
                        tab_id=tab.tab_id,
                        session_id=tab.session_id,
                        runtime_id=tab.runtime_id,
                        runtime_generation=tab.runtime_generation,
                    )
                    project = self._project_for_tab(tab)
                    old_end = runtime.last_content_end
                    new_end = project.timeline.duration
                    runtime.last_content_end = new_end
                    if runtime.media_panel_runtime is not None:
                        runtime.media_panel_runtime.refresh_project(
                            project,
                            tab.project_revision,
                        )
                    runtime.workspace_layout.refresh_assistant_asset_context(
                        project
                    )
                    runtime.workspace_layout.refresh_assistant_candidate(
                        project
                    )
                    runtime.workspace_layout.refresh_assistant_analysis(
                        project
                    )
                    if runtime.source_runtime is not None:
                        runtime.source_runtime.refresh_project(project)
                    if runtime.preview_runtime is not None:
                        observation = runtime.preview_runtime.refresh_project(
                            project,
                            tab.path,
                            tab.project_revision,
                        )
                        self._command_router.publish_preview_observation(observation)
                    if runtime.export_runtime is not None:
                        runtime.export_runtime.refresh_project(
                            project,
                            tab.path,
                            tab.project_revision,
                        )
                    if runtime.media_validation_runtime is not None:
                        try:
                            context = (
                                self._workspace.get_project_session(
                                    tab_id=tab.tab_id,
                                    session_id=tab.session_id,
                                )._observe_source_context()
                            )
                        except (RuntimeError, ValueError):
                            context = None
                        runtime.media_validation_runtime.refresh_project(
                            project,
                            tab.project_revision,
                            source_context_id=(
                                None if context is None else context.source_context_id
                            ),
                            source_context_revision=(
                                None
                                if context is None
                                else context.source_context_revision
                            ),
                        )
                    self._refresh_clip_compositing_editor(runtime, tab)
                    # An accepted edit can remove the Clip the Inspector was
                    # describing (Delete, Overwrite, Undo/Redo, ...). The Router
                    # already pruned the interaction, so the Inspector has to
                    # follow that accepted membership in the same refresh instead
                    # of keeping a stale object context until the next click.
                    self._refresh_inspector_after_edit(runtime, tab)
                    self._note_stale_cover_candidate(runtime, tab)
                    self._project_cover_frame_panel(runtime, tab)
                    playhead_clamped = False
                    if old_end is not None and new_end < old_end:
                        target = self._target_for_tab(tab)
                        tab_proj = self._command_router._projection.tab_projection(target)
                        current_playhead = (
                            Time.zero()
                            if tab_proj is None
                            else tab_proj.playhead
                        )
                        if current_playhead > new_end:
                            playhead_clamped = True
                            if runtime.preview_runtime is not None:
                                observation = runtime.preview_runtime._seek(new_end)
                                self._command_router.update_interaction(
                                    target=target,
                                    playhead=observation.video_time,
                                )
                                self._command_router.publish_preview_observation(observation)
                        runtime.timeline.reset_navigation_tail_high_water()
                    if self._publish_timeline_render(
                        runtime,
                        tab,
                        view_model=view_model,
                    ):
                        runtime.project_revision = tab.project_revision
                        if playhead_clamped:
                            edit_rate = project.sequence.program_settings.edit_rate
                            one_frame = Time.frames(1, edit_rate)
                            runtime.timeline.ensure_time_range_visible(
                                TimeRange(new_end, one_frame)
                            )
                        if runtime.timeline_resource_runtime is not None:
                            runtime.timeline_resource_runtime.refresh_project(
                                project,
                                tab.project_revision,
                            )
                else:
                    project = None
                    path_changed = (
                        runtime.preview_runtime is not None
                        and runtime.preview_runtime.project_path != tab.path
                    )
                    if path_changed:
                        project = self._project_for_tab(tab)
                    if (
                        path_changed
                    ):
                        observation = runtime.preview_runtime.refresh_project(
                            project,
                            tab.path,
                            tab.project_revision,
                        )
                        self._command_router.publish_preview_observation(observation)
                    if (
                        runtime.export_runtime is not None
                        and runtime.export_runtime.project_path != tab.path
                    ):
                        runtime.export_runtime.refresh_project(
                            project or self._project_for_tab(tab),
                            tab.path,
                            tab.project_revision,
                        )
                    if path_changed and runtime.timeline_resource_runtime is not None:
                        runtime.timeline_resource_runtime.refresh_project(
                            project or self._project_for_tab(tab),
                            tab.project_revision,
                        )
                    if path_changed and runtime.media_panel_runtime is not None:
                        runtime.media_panel_runtime.refresh_project(
                            project or self._project_for_tab(tab),
                            tab.project_revision,
                        )
                    if path_changed and runtime.source_runtime is not None:
                        runtime.source_runtime.refresh_project(
                            project or self._project_for_tab(tab)
                        )
                if tab.status.value != "ready":
                    runtime.viewport_acceptance_open = False
                    runtime.workspace_layout._stop_and_reset_handle_motion()
                    self._cancel_runtime_drag(runtime)
                    if runtime.timeline_resource_runtime is not None:
                        runtime.timeline_resource_runtime.revoke(stale=True)
                    if runtime.media_panel_runtime is not None:
                        runtime.media_panel_runtime.revoke(stale=True)
                elif runtime.media_panel_runtime is not None:
                    runtime.media_panel_runtime.resume()
                current_index = self._tabs.indexOf(runtime.page)
                if current_index != desired_index:
                    self._tabs.tabBar().moveTab(current_index, desired_index)
                self._apply_tab_label(tab, runtime, desired_index)
            current_runtime = (
                None
                if state.current_tab_id is None
                else self._tabs_by_id.get(state.current_tab_id)
            )
            if (
                self._last_synced_tab_id is not None
                and self._last_synced_tab_id != state.current_tab_id
            ):
                leaving = self._tabs_by_id.get(self._last_synced_tab_id)
                leaving_attention = (
                    None if leaving is None
                    else leaving.save_failure_message
                )
                current_attention = (
                    None if current_runtime is None
                    else current_runtime.save_failure_message
                )
                if current_attention:
                    self.statusBar().showMessage(current_attention)
                elif (
                    leaving_attention is not None
                    and self.statusBar().currentMessage()
                    == leaving_attention
                ):
                    # The failure belongs to the tab that just left; the new
                    # current tab must not inherit it. Unrelated transient
                    # notifications are left untouched.
                    self.statusBar().clearMessage()
                if (
                    leaving is not None
                    and leaving.media_audition_runtime is not None
                ):
                    leaving.media_audition_runtime.stop()
            self._last_synced_tab_id = state.current_tab_id
            if current_runtime is not None:
                self._task_layout_id = (
                    current_runtime.workspace_layout.current_task_layout()
                )
                self._sync_task_layout_actions()
            if (
                previous_runtime is not None
                and previous_runtime is not current_runtime
            ):
                previous_runtime.workspace_layout._stop_and_reset_handle_motion()
                self._monitor_bypass_by_tab.pop(previous_runtime.tab_id, None)
                self._monitor_color_bypass_by_tab.pop(
                    previous_runtime.tab_id, None
                )
                self._color_check_by_tab.pop(previous_runtime.tab_id, None)
                previous_runtime.preview_panel.scopes_panel().invalidate()
                previous_runtime.preview_panel.set_color_bypass(False)
                previous_preview = previous_runtime.preview_runtime
                if (
                    previous_preview is not None
                    and not previous_preview.is_closed
                ):
                    previous_preview.set_monitor_effect_bypass(frozenset())
                    previous_preview.set_monitor_color_bypass(frozenset())
                    # A monitor draft echo belongs to the tab that produced it.
                    previous_preview.set_monitor_draft(None)
                self._cancel_runtime_drag(previous_runtime)
                if previous_runtime.source_runtime is not None:
                    previous_runtime.source_runtime.handle_tab_switch_away()
                if previous_runtime.preview_runtime is not None:
                    previous_runtime.preview_runtime.pause_for_foreground_loss()
                if previous_runtime.media_audition_runtime is not None:
                    # A card audition is accepted only by the current tab.
                    previous_runtime.media_audition_runtime.stop()
                if previous_runtime.voiceover_panel is not None:
                    # Leaving a tab stops a running capture but keeps that
                    # tab's candidate so the user can return and confirm it.
                    previous_runtime.voiceover_panel.stop_for_tab_switch()
                previous_runtime.timeline.disarm_playhead_follow()
                previous_runtime.timeline._suspend_renderer()
            if current_runtime is not None:
                if current_runtime.source_runtime is not None:
                    current_runtime.source_runtime.handle_tab_switch_back()
                if current_runtime.voiceover_panel is not None:
                    current_runtime.voiceover_panel.refresh()
                if current_runtime.preview_runtime is not None:
                    current_runtime.preview_runtime.resume_for_foreground_gain()
                if current_runtime.media_panel_runtime is not None:
                    # Background decode is process-wide, so a returning tab
                    # must re-read the current pause instead of keeping the
                    # row copy it projected while another tab was playing.
                    current_runtime.media_panel_runtime.refresh_media_status()
                self._tabs.setCurrentWidget(current_runtime.page)
            self._sync_timeline_resource_runtimes(state, live_tabs)
        finally:
            self._syncing_tabs = False
        self._project_actions(self._command_router.snapshot())
        current_tab = next(
            (
                tab
                for tab in state.tabs
                if tab.tab_id == state.current_tab_id
            ),
            None,
        )
        if (
            current_tab is not None
            and current_tab.status is ProjectTabStatus.READY
        ):
            current_runtime = self._tabs_by_id.get(current_tab.tab_id)
            if current_runtime is not None:
                current_runtime.viewport_acceptance_open = True
                current_runtime.timeline._reapply_render_envelope()
                if current_runtime.render_owner.viewport_revision == 0:
                    current_runtime.timeline._request_viewport_proposal()
        title = "Movix"
        dirty = False
        if current_tab is not None:
            dirty = current_tab.is_dirty
            title = f"Movix - {current_tab.display_name}"
            if dirty:
                title += " *"
        self.setWindowTitle(title)
        project_path = "" if current_tab is None else str(current_tab.path)
        self._project_path_label.set_path(project_path)
        self._project_path_label.setVisible(bool(project_path))
        self._window_chrome.set_project_projection(
            title,
            dirty=dirty,
            has_project=current_tab is not None,
            attention=(
                current_runtime is not None
                and current_runtime.save_failure_message is not None
                and current_tab is not None
                and current_tab.tab_id == state.current_tab_id
            ),
        )
        self._window_chrome.sync_window_state()
        if state.status is WorkspaceStatus.ACTIVE:
            if not state.tabs:
                self._welcome_page.clear_feedback()
            page = self._welcome_page if not state.tabs else self._tabs
            if self._page_host.currentWidget() is not page:
                self._page_host.setCurrentWidget(page)
                if page is self._welcome_page:
                    self._welcome_page.focus_primary_action()
        if hasattr(self, "_recovery_timer"):
            self._refresh_recovery_projection()
        if hasattr(self, "_recent_projects"):
            self._refresh_recent_projection()

    def _sync_timeline_resource_runtimes(
        self,
        state: WorkspaceState,
        live_tabs: dict[str, ProjectTabState],
    ) -> None:
        current_tab = live_tabs.get(state.current_tab_id)
        current_is_ready = (
            current_tab is not None
            and current_tab.status is ProjectTabStatus.READY
        )
        for runtime in self._tabs_by_id.values():
            resource_runtime = runtime.timeline_resource_runtime
            tab = live_tabs.get(runtime.tab_id)
            owns_current_resource = (
                current_is_ready
                and tab is current_tab
                and runtime.project_revision == current_tab.project_revision
            )
            if not owns_current_resource:
                runtime.workspace_layout._stop_and_reset_handle_motion()
                if (
                    resource_runtime is not None
                    and resource_runtime.is_active
                ):
                    resource_runtime.revoke(stale=True)
                continue
            if resource_runtime is not None and not resource_runtime.is_active:
                resource_runtime.activate(
                    self._project_for_tab(current_tab),
                    current_tab.project_revision,
                )

    def _create_tab_runtime(self, tab: ProjectTabState) -> _TabRuntime:
        page = QWidget(self._tabs)
        render_owner = _TimelineRenderProjectionOwner(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
        )
        view_model = self._timeline_drag_owner.build_view_model(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
        )
        timeline = _TimelineQuickAdapter(
            render_owner,
            parent=page,
            diagnostics_observer=self._diagnostics_observer,
        )
        preview_panel = ReferencePreviewPanel(page)
        session_owner = self._workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        session = session_owner.observe()
        project = session.project
        if project is None:
            raise RuntimeError("A live Project tab must expose its Project")
        runtime: _TabRuntime
        panel = _ProgramSettingsPanel(
            project.sequence.program_settings,
            tab.project_revision,
            apply_callback=lambda owned_panel: self._apply_program_settings(
                runtime, owned_panel
            ),
            reset_callback=lambda owned_panel: self._reset_program_settings(
                runtime, owned_panel
            ),
            parent=page,
        )
        audio_panel = _AudioMixPanel(panel._scroll_content)
        audio_panel.project(project, session.editing.version)
        # Session-only loudness analysis surface: the app owner holds identity,
        # staleness and the normalization offer, the Qt port owns the worker
        # thread, and both are released with the tab.
        analysis_owner = AudioAnalysisOwner(
            tab_id=tab.tab_id, session_id=tab.session_id,
        )
        analysis_port = QtAudioAnalysisPort(audio_panel)
        transition_panel = _TransitionInspectionPanel(
            panel._scroll_content,
            observation_owner=self._workspace.media_observation_owner,
            handle_owner=self._workspace.transition_handle_owner,
            session=session_owner,
            identity=(tab.tab_id, tab.session_id, tab.runtime_id,
                      tab.runtime_generation),
        )
        transition_panel.project(project, tab.project_revision, ())
        caption_panel = _CaptionPanel(panel._scroll_content)
        caption_panel.project(project, tab.project_revision)
        graphics_panel = _GraphicsPanel(
            panel._scroll_content,
            playhead=lambda: render_owner.projection._playhead
            if render_owner.projection is not None else Time.zero(),
        )
        graphics_panel.project(project, tab.project_revision)
        animation_sticker_panel = AnimationStickerPanel(
            panel._scroll_content,
            playhead=lambda: (
                render_owner.projection._playhead
                if render_owner.projection is not None
                else Time.zero()
            ),
        )
        animation_sticker_panel.project(project, tab.project_revision)
        voiceover_audition = self._voiceover_audition_factory(page)
        voiceover_panel = _VoiceoverPanel(
            self._voiceover_recorder,
            VoiceoverOwner(tab.tab_id, tab.session_id),
            playhead=lambda owner=render_owner: (
                Time.zero()
                if owner.projection is None
                else owner.projection._playhead
            ),
            audition=voiceover_audition,
            parent=panel._scroll_content,
        )
        voiceover_audition.finished.connect(voiceover_panel.on_audition_finished)
        voiceover_audition.failed.connect(voiceover_panel.on_audition_failed)
        voiceover_panel.project(project, tab.project_revision, Time.zero())
        panel.install_inspector({
            "video": (preview_panel.compositing_panel(),),
            "keyframes": (preview_panel.keyframe_panel(),),
            "effects": (preview_panel.effects_panel(),),
            "color": (preview_panel.color_panel(), preview_panel.lut_panel()),
            "audio": (audio_panel,),
            "transitions": (transition_panel,),
            "captions": (caption_panel,),
            "text": (graphics_panel, animation_sticker_panel),
            "scopes": (
                preview_panel.scopes_toggle(), preview_panel.scopes_panel(),
            ),
            "record": (voiceover_panel,),
        })
        export_panel = ExportPanel(page)
        export_panel.hide()
        cover_frame_panel = CoverFramePanel(export_panel)
        export_panel.attach_cover_panel(cover_frame_panel)
        media_panel_runtime = _WorkspaceMediaPanelRuntime(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            project=project,
            project_revision=tab.project_revision,
            session=session_owner,
            observation_owner=self._workspace.media_observation_owner,
            thumbnail_owner=self._workspace.media_thumbnail_owner,
            import_action=self._actions["import_media"],
            parent=page,
            proxy_generation_scheduler=self._proxy_generation_scheduler,
            decode_source_resolver=self._decode_source_resolver,
            proxy_policy=self._proxy_policy,
        )
        source_context = session_owner._observe_source_context()
        media_validation_runtime = _WorkspaceMediaValidationRuntime(
            observation_owner=self._workspace.media_observation_owner,
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            source_context_id=source_context.source_context_id,
            source_context_revision=source_context.source_context_revision,
            project_provider=lambda owner=session_owner: (
                owner.observe().project
            ),
            commit=lambda update, tab_id=tab.tab_id: (
                self._commit_media_validation_for_tab(tab_id, update)
            ),
            parent=page,
        )
        playback_arbiter = PlaybackExclusionArbiter()
        media_audition_runtime = QtMediaAuditionRuntime(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            notifications=playback_arbiter,
            device_factory=self._media_audition_device_factory,
            decoder=self._media_audition_decoder,
            parent=page,
        )
        playback_arbiter.register_audition(media_audition_runtime.pause)
        media_audition_runtime.status_observed.connect(
            lambda _projection, owned=media_audition_runtime: (
                self._project_media_audition(owned)
            )
        )
        media_panel_runtime.panel.audition_toggled.connect(
            lambda playing, owned=media_audition_runtime: (
                self._toggle_media_audition(owned, playing)
            )
        )
        media_panel_runtime.panel.audition_seeked.connect(
            lambda fraction, owned=media_audition_runtime: (
                self._seek_media_audition(owned, fraction)
            )
        )
        media_panel_runtime.panel.selection_intended.connect(
            lambda asset_id, owned=media_audition_runtime: (
                self._on_media_audition_selection_changed(owned, asset_id)
            )
        )
        media_panel_runtime.set_favorites(self._media_favorites.favorites())
        media_panel_runtime.panel.favorites_only_changed.connect(
            media_panel_runtime.set_favorites_only
        )
        source_panel = SourceMonitorPanel(page)
        source_runtime = _WorkspaceSourceRuntime(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            project=project,
            project_path=tab.path,
            panel=source_panel,
            playback_arbiter=playback_arbiter,
            observation_owner=self._workspace.media_observation_owner,
            session=session_owner,
            audio_device_factory=self._source_audio_device_factory,
            audio_decoder=self._source_audio_decoder,
            parent=page,
        )
        # The Media Track target is commanded session state: republish the
        # command interaction after the adapter applied the toggle so the Paste
        # enable state and its target always describe the current owner value.
        source_panel.track_target_toggled.connect(
            lambda *_args: self._publish_qt_interaction()
        )
        workspace_layout = _WorkspaceLayout(
            page,
            media_panel=media_panel_runtime,
            program=preview_panel,
            source=source_panel,
            timeline=timeline,
            program_settings=panel,
            export=export_panel,
            export_action=self._actions["export"],
            timeline_undo_action=self._actions["undo"],
            timeline_redo_action=self._actions["redo"],
            timeline_split_action=self._actions["split"],
            timeline_delete_action=self._actions["delete"],
            timeline_clipboard_actions={
                key: self._actions[key]
                for key in ("copy", "paste", "duplicate")
            },
            timeline_zoom_out_action=self._actions["timeline_zoom_out"],
            timeline_zoom_in_action=self._actions["timeline_zoom_in"],
            timeline_fit_sequence_action=self._actions["timeline_fit_sequence"],
            timeline_fit_selection_action=self._actions[
                "timeline_fit_selection"
            ],
            assistant_ai_gateway=self._assistant_ai_gateway,
            assistant_speech_backend=self._assistant_ai_speech_backend,
        )
        # The Assistant can attach a read-only, user-authorized Asset context.
        # The sources are this tab's own Project and the Media Panel selection
        # owner; Timeline clips, the playhead and the viewport are deliberately
        # not authorization inputs.
        workspace_layout.bind_assistant_asset_context(
            project=lambda owner=session_owner: owner.observe().project,
            selected_asset_ids=lambda panel_runtime=media_panel_runtime: (
                panel_runtime.selected_asset_ids
            ),
        )
        media_panel_runtime.panel.asset_view.selection_set_changed.connect(
            lambda _asset_ids, layout=workspace_layout: (
                layout.refresh_assistant_asset_context()
            )
        )
        runtime = _TabRuntime(
            tab.tab_id,
            tab.session_id,
            tab.runtime_id,
            tab.runtime_generation,
            tab.project_revision,
            page,
            timeline,
            render_owner,
            preview_panel,
            export_panel,
            panel,
            workspace_layout,
            media_panel_runtime,
            source_panel=source_panel,
            source_runtime=source_runtime,
            playback_arbiter=playback_arbiter,
            last_content_end=project.timeline.duration,
            audio_mix_panel=audio_panel,
            audio_analysis_owner=analysis_owner,
            audio_analysis_port=analysis_port,
            cover_frame_panel=cover_frame_panel,
            transition_inspection_panel=transition_panel,
            caption_panel=caption_panel,
            graphics_panel=graphics_panel,
            animation_sticker_panel=animation_sticker_panel,
            voiceover_panel=voiceover_panel,
            media_audition_runtime=media_audition_runtime,
            media_validation_runtime=media_validation_runtime,
        )
        media_validation_runtime.refresh_project(
            project,
            tab.project_revision,
        )
        if media_panel_runtime is not None:
            media_panel_runtime.panel.recheck_requested.connect(
                lambda asset_id, owned=runtime: self._retry_media_validation(
                    owned, asset_id
                )
            )
        # One explicit rough-cut candidate channel of this tab: the panel asks
        # for a coherent identity snapshot, and Apply/Preview come back here,
        # where the one editing transaction and the one Program Monitor live.
        workspace_layout.bind_assistant_candidate(
            snapshot=lambda owned=runtime: self._assistant_candidate_snapshot(
                owned
            ),
            # The accepted selection/playhead of this tab, read by the panel so
            # one Chat edit message can name "the selected clip" or "the
            # playhead" without the provider guessing what those mean.
            edit_context=lambda owned=runtime: self._assistant_edit_context(
                owned
            ),
            undo_available=lambda owned=runtime: self._assistant_can_undo(
                owned
            ),
        )
        # The one media representative-frame owner of this application decodes
        # the authorized analysis frames; the assistant never decodes media.
        workspace_layout.bind_assistant_frame_observer(
            self._workspace.media_thumbnail_owner
        )
        workspace_layout.assistant_candidate_apply_requested.connect(
            lambda plan, owned=runtime: self._apply_ai_candidate(owned, plan)
        )
        workspace_layout.assistant_candidate_preview_requested.connect(
            lambda plan, owned=runtime: self._preview_ai_candidate(
                owned, plan
            )
        )
        voiceover_panel.commit_requested.connect(
            lambda request, owned=runtime: self._dispatch_voiceover_commit(
                owned, request
            )
        )
        cover_frame_panel.capture_requested.connect(
            lambda owned=runtime: self._capture_cover_frame(owned)
        )
        cover_frame_panel.confirm_requested.connect(
            lambda owned=runtime: self._confirm_cover_frame(owned)
        )
        cover_frame_panel.cancel_requested.connect(
            lambda owned=runtime: self._cancel_cover_frame(owned)
        )
        cover_frame_panel.clear_requested.connect(
            lambda owned=runtime: self._clear_cover_frame(owned)
        )
        cover_frame_panel.seek_requested.connect(
            lambda owned=runtime: self._seek_to_cover_frame(owned)
        )
        audio_panel.apply_requested.connect(
            lambda payload: self._dispatch_clip_compositing(
                runtime, CommandId.EDIT_SET_AUDIO_MIX, payload,
            )
        )
        audio_panel.level_draft_previewed.connect(
            lambda draft, owned=runtime: self._preview_monitor_draft(
                owned, draft
            )
        )
        audio_panel.fade_requested.connect(
            lambda payload: self._dispatch_clip_compositing(
                runtime, CommandId.EDIT_SET_CLIP_AUDIO_FADE, payload,
            )
        )
        audio_panel.fade_draft_previewed.connect(
            lambda draft, owned=runtime: self._preview_monitor_draft(
                owned, draft
            )
        )
        audio_panel.gesture_active.connect(
            lambda active: self._set_timeline_escape_shortcut_enabled(
                not active
            )
        )
        # The loudness workflow's delivery bridge. It only forwards the port's
        # result to the tab's owner, which decides staleness.
        runtime_holder: dict[str, object] = {}
        runtime_holder["runtime"] = runtime

        def _deliver_measurement(request_id: int, measurement: object) -> None:
            owned = runtime_holder.get("runtime")
            if owned is None or self._tabs_by_id.get(owned.tab_id) is not owned:
                return
            owner = owned.audio_analysis_owner
            if owner is None:
                return
            owner.deliver(request_id, measurement)
            if owned.audio_mix_panel is not None:
                owned.audio_mix_panel.observe_analysis(owner.state)

        def _deliver_failure(
            request_id: int, code: str, message: str
        ) -> None:
            owned = runtime_holder.get("runtime")
            if owned is None or self._tabs_by_id.get(owned.tab_id) is not owned:
                return
            owner = owned.audio_analysis_owner
            if owner is None:
                return
            owner.fail(request_id, code=code, message=message)
            if owned.audio_mix_panel is not None:
                owned.audio_mix_panel.observe_analysis(owner.state)

        analysis_port.measured.connect(_deliver_measurement)
        analysis_port.failed.connect(_deliver_failure)
        audio_panel.effects_requested.connect(
            lambda payload: self._dispatch_clip_compositing(
                runtime, CommandId.EDIT_SET_AUDIO_EFFECTS, payload,
            )
        )
        audio_panel.limiter_requested.connect(
            lambda payload: self._dispatch_clip_compositing(
                runtime, CommandId.EDIT_SET_PROGRAM_AUDIO_LIMITER, payload,
            )
        )
        audio_panel.analysis_requested.connect(
            lambda: self._analyze_audio_loudness(runtime)
        )
        audio_panel.analysis_cancelled.connect(
            lambda: self._cancel_audio_loudness_analysis(runtime)
        )
        audio_panel.normalization_requested.connect(
            lambda target: self._propose_audio_normalization(runtime, target)
        )
        audio_panel.normalization_accepted.connect(
            lambda proposal: self._accept_audio_normalization(runtime, proposal)
        )
        audio_panel.normalization_cancelled.connect(
            lambda: self._refresh_audio_analysis(runtime)
        )
        caption_panel.track_requested.connect(
            lambda payload, owned=runtime: self._dispatch_caption_track(
                owned, payload
            )
        )
        caption_panel.cue_requested.connect(
            lambda payload, owned=runtime: self._dispatch_caption_cue(
                owned, payload
            )
        )
        caption_panel.rename_requested.connect(
            lambda track_id, name, owned=runtime: (
                self._dispatch_caption_track_rename(owned, track_id, name)
            )
        )
        caption_panel.cue_selected.connect(
            lambda cue_id, owned=runtime: self._on_caption_cue_selected(
                owned, cue_id
            )
        )
        caption_panel.import_requested.connect(
            lambda owned=runtime: self._open_caption_import(owned)
        )
        caption_panel.sidecar_requested.connect(
            lambda owned=runtime: self._open_caption_sidecar(owned)
        )
        caption_panel.font_observed.connect(
            lambda payload, owned=runtime: self._observe_caption_font(
                owned, payload
            )
        )
        self._refresh_caption_font_families(caption_panel)
        graphics_panel.track_requested.connect(
            lambda payload, owned=runtime: self._dispatch_graphics(
                owned, payload
            )
        )
        graphics_panel.object_requested.connect(
            lambda payload, owned=runtime: self._dispatch_graphics(
                owned, payload
            )
        )
        graphics_panel.edit_requested.connect(
            lambda payload, owned=runtime: self._dispatch_graphics(
                owned, payload
            )
        )
        graphics_panel.fade_requested.connect(
            lambda payload, owned=runtime: self._dispatch_graphics(
                owned, payload
            )
        )
        graphics_panel.animation_requested.connect(
            lambda payload, owned=runtime: self._dispatch_graphics(
                owned, payload
            )
        )
        graphics_panel.delete_requested.connect(
            lambda payload, owned=runtime: self._dispatch_graphics(
                owned, payload
            )
        )
        graphics_panel.object_selected.connect(
            lambda object_id, owned=runtime: setattr(
                owned, "graphics_selected_object_id", object_id
            )
        )
        animation_sticker_panel.object_requested.connect(
            lambda payload, owned=runtime: self._dispatch_graphics(
                owned, payload
            )
        )
        animation_sticker_panel.resource_imported.connect(
            lambda payload, owned=runtime: self._dispatch_animation(
                owned, payload
            )
        )
        animation_sticker_panel.resource_removed.connect(
            lambda payload, owned=runtime: self._dispatch_animation(
                owned, payload
            )
        )
        graphics_panel.draft_previewed.connect(
            lambda draft, owned=runtime: self._preview_monitor_draft(
                owned,
                None
                if draft is None
                else MonitorGraphicsDraft(draft.id, draft),
            )
        )
        preview_panel.parameter_draft_previewed.connect(
            lambda draft, owned=runtime: self._preview_monitor_draft(
                owned, draft
            )
        )
        preview_panel.canvas_object_clicked.connect(
            lambda clip_id, additive, owned=runtime: (
                self._on_canvas_object_clicked(owned, clip_id, additive)
            )
        )
        preview_panel.canvas_marquee_selected.connect(
            lambda clip_ids, additive, owned=runtime: (
                self._on_canvas_marquee_selected(owned, clip_ids, additive)
            )
        )
        preview_panel.batch_transform_committed.connect(
            lambda plan, owned=runtime: self._dispatch_batch_transform(
                owned, plan
            )
        )
        preview_panel.batch_transform_refused.connect(
            lambda reason, owned=runtime: self._on_batch_transform_refused(
                owned, reason
            )
        )
        workspace_layout.audio_mix_requested.connect(
            lambda: self._show_audio_mix(runtime)
        )
        workspace_layout.transition_inspection_requested.connect(
            lambda: self._show_transition_inspection(runtime)
        )
        workspace_layout.captions_requested.connect(
            lambda: self._show_captions(runtime)
        )
        workspace_layout.library.section_changed.connect(
            lambda section, owned=runtime: self._show_inspector_section(
                owned, section
            )
        )
        workspace_layout.library_tool_requested.connect(
            lambda section, tool, owned=runtime: self._show_library_tool(
                owned, section, tool
            )
        )
        workspace_layout.library.add_requested.connect(
            lambda section, tool, owned=runtime: self._add_library_tool(
                owned, section, tool
            )
        )
        workspace_layout.library.drag_started.connect(
            lambda section, tool, owned=runtime:
                self._begin_library_drag(owned, section, tool)
        )
        workspace_layout.library.drag_moved.connect(
            lambda position, owned=runtime:
                self._update_library_drag(owned, position)
        )
        workspace_layout.library.drag_released.connect(
            lambda position, owned=runtime:
                self._release_library_drag(owned, position)
        )
        workspace_layout.library.drag_cancelled.connect(
            lambda owned=runtime: self._cancel_library_drag(owned)
        )
        timeline.library_drag_pointer_moved.connect(
            lambda position, owned=runtime:
                self._update_library_drag(owned, position)
        )
        workspace_layout.timeline_edit_tool_requested.connect(
            lambda key, owned=runtime: self._activate_timeline_edit_tool(
                owned, key
            )
        )
        workspace_layout.timeline_tool_pressed.connect(
            lambda key, owned=runtime: self._prepare_timeline_tool(owned, key)
        )
        workspace_layout.monitor_segment_changed.connect(
            lambda segment, owned=runtime: self._on_monitor_segment_changed(
                owned, segment
            )
        )
        transition_panel.commit_requested.connect(
            lambda request, owned=runtime: self._dispatch_transition_request(
                owned, request
            )
        )
        media_panel_runtime.panel.asset_activated.connect(
            lambda asset_id, owned_runtime=runtime: self._open_source_monitor(
                owned_runtime,
                asset_id,
            )
        )
        media_panel_runtime.panel.favorite_toggled.connect(
            lambda asset_id, owned=runtime: self._toggle_media_favorite(
                owned, asset_id
            )
        )
        media_panel_runtime.panel.relink_requested.connect(
            lambda asset_id, owned_runtime=runtime: self._relink_media(
                owned_runtime,
                asset_id,
            )
        )
        media_panel_runtime.panel.replace_requested.connect(
            lambda asset_id, owned_runtime=runtime: self._replace_media(
                owned_runtime,
                asset_id,
            )
        )
        media_panel_runtime.panel.reselect_streams_requested.connect(
            lambda asset_id, owned_runtime=runtime: self._reselect_media_streams(
                owned_runtime,
                asset_id,
            )
        )
        media_panel_runtime.panel.remove_requested.connect(
            lambda asset_id, owned_runtime=runtime: self._remove_media_asset(
                owned_runtime,
                asset_id,
            )
        )
        media_panel_runtime.panel.bin_create_requested.connect(
            lambda parent_id, owned_runtime=runtime: (
                self._create_media_bin(owned_runtime, parent_id)
            )
        )
        media_panel_runtime.panel.bin_rename_requested.connect(
            lambda bin_id, owned_runtime=runtime: (
                self._rename_media_bin(owned_runtime, bin_id)
            )
        )
        media_panel_runtime.panel.bin_delete_requested.connect(
            lambda bin_id, owned_runtime=runtime: (
                self._delete_media_bin(owned_runtime, bin_id)
            )
        )
        media_panel_runtime.panel.assets_move_requested.connect(
            lambda asset_ids, bin_id, owned_runtime=runtime: (
                self._move_media_assets(owned_runtime, asset_ids, bin_id)
            )
        )
        media_panel_runtime.panel.asset_metadata_requested.connect(
            lambda asset_id, owned_runtime=runtime: (
                self._edit_asset_metadata(owned_runtime, asset_id)
            )
        )
        media_panel_runtime.panel.add_to_timeline_requested.connect(
            lambda asset_id, owned_runtime=runtime: (
                self._append_media_asset(owned_runtime, asset_id)
            )
        )
        media_view = media_panel_runtime.panel.asset_view
        media_view.card_pressed.connect(
            lambda asset_id, owned_runtime=runtime: self._on_media_card_pressed(
                owned_runtime,
                asset_id,
            )
        )
        media_view.drag_started.connect(
            lambda asset_id, owned_runtime=runtime: self._begin_media_drag(
                owned_runtime,
                asset_id,
            )
        )
        media_view.drag_moved.connect(
            lambda position, owned_runtime=runtime: self._update_media_drag(
                owned_runtime,
                position,
            )
        )
        media_view.drag_released.connect(
            lambda position, owned_runtime=runtime: self._release_media_drag(
                owned_runtime,
                position,
            )
        )
        media_view.drag_cancelled.connect(
            lambda reason, owned_runtime=runtime: self._cancel_media_drag(
                owned_runtime,
                reason,
            )
        )
        timeline.media_drag_cancelled.connect(
            lambda reason, owned_runtime=runtime: (
                self._on_timeline_media_drag_cancelled(
                    owned_runtime,
                    reason,
                )
            )
        )
        timeline.media_drop_release_resolved.connect(
            lambda placement, owned_runtime=runtime: (
                self._on_media_drop_release(
                    owned_runtime,
                    placement,
                )
            )
        )
        timeline.media_drag_finished.connect(
            lambda owned_runtime=runtime: self._finish_media_drag(
                owned_runtime
            )
        )
        timeline.media_drag_pointer_moved.connect(
            lambda position, owned_runtime=runtime: (
                self._move_media_drag_preview(
                    owned_runtime,
                    position,
                )
            )
        )
        timeline.media_drop_rejected.connect(
            lambda blocker, owned_runtime=runtime: self._show_media_drop_rejection(
                owned_runtime,
                blocker,
            )
        )
        timeline.media_drop_requested.connect(
            lambda asset_id, track_id, at, band_top, owned_runtime=runtime: (
                self._dispatch_media_drop(
                    owned_runtime,
                    asset_id,
                    track_id,
                    at,
                    band_top,
                )
            )
        )
        source_runtime.drop_admission.connect(
            lambda token, evaluation, owned_runtime=runtime: self._resume_media_drop(
                owned_runtime,
                token,
                evaluation,
            )
        )
        source_panel.append_requested.connect(
            lambda owned_runtime=runtime: self._dispatch_append(
                owned_runtime,
            )
        )
        source_runtime.append_admission.connect(
            lambda token, evaluation, owned_runtime=runtime: self._resume_append(
                owned_runtime,
                token,
                evaluation,
            )
        )
        source_panel.insert_requested.connect(
            lambda owned_runtime=runtime: self._dispatch_insert(
                owned_runtime,
            )
        )
        source_runtime.insert_admission.connect(
            lambda token, evaluation, owned_runtime=runtime: self._resume_insert(
                owned_runtime,
                token,
                evaluation,
            )
        )
        source_panel.overwrite_requested.connect(
            lambda owned_runtime=runtime: self._dispatch_overwrite(
                owned_runtime,
            )
        )
        source_runtime.overwrite_admission.connect(
            lambda token, evaluation, owned_runtime=runtime: self._resume_overwrite(
                owned_runtime,
                token,
                evaluation,
            )
        )
        self._command_router._remember_diagnostic_target(self._target_for_tab(tab))
        if self._semantic_theme_owner is not None:
            self._semantic_theme_owner.register_sink(timeline)
            self._semantic_theme_owner.register_sink(preview_panel)
        preview_runtime = _WorkspacePreviewRuntime(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            project=project,
            project_revision=tab.project_revision,
            session=session_owner,
            project_path=tab.path,
            panel=preview_panel,
            parent=page,
            transport_callback=lambda command_id: self._dispatch_preview_command(
                runtime, command_id
            ),
            seek_callback=lambda at: self._dispatch_preview_seek(runtime, at),
            observation_callback=self._accept_preview_runtime_observation,
            transport_position_callback=self._accept_preview_transport_position,
            scrub_callback=lambda active, owned=runtime: (
                self._on_preview_scrub_active(owned, active)
            ),
            observation_owner=self._workspace.media_observation_owner,
            diagnostics_observer=self._diagnostics_observer,
            playback_arbiter=playback_arbiter,
            decode_source_resolver=self._decode_source_resolver,
            proxy_policy=self._proxy_policy,
        )
        runtime.preview_runtime = preview_runtime
        if media_panel_runtime is not None:
            # A pause/release is a runtime interaction fact: the Media Panel
            # row copy must re-read it without restarting any observation.
            preview_runtime.background_decode_paused_changed.connect(
                lambda _paused, panel=media_panel_runtime: (
                    panel.refresh_media_status()
                )
            )
        preview_panel.clip_transform_committed.connect(
            lambda clip_id, transform, owned=runtime: (
                self._dispatch_clip_transform(owned, clip_id, transform)
            )
        )
        preview_panel.clip_opacity_committed.connect(
            lambda clip_id, opacity, owned=runtime: (
                self._dispatch_clip_opacity(owned, clip_id, opacity)
            )
        )
        preview_panel.clip_mirror_committed.connect(
            lambda clip_id, mirror, owned=runtime: (
                self._dispatch_clip_mirror(owned, clip_id, mirror)
            )
        )
        preview_panel.clip_speed_committed.connect(
            lambda clip_id, speed, owned=runtime: (
                self._dispatch_clip_speed(owned, clip_id, speed)
            )
        )
        preview_panel.clip_freeze_requested.connect(
            lambda clip_id, duration, owned=runtime: (
                self._dispatch_freeze_frame(owned, clip_id, duration)
            )
        )
        preview_panel.clip_blend_mode_committed.connect(
            lambda clip_id, mode, owned=runtime: (
                self._dispatch_clip_blend_mode(owned, clip_id, mode)
            )
        )
        preview_panel.keyframe_parameter_selected.connect(
            lambda parameter, owned=runtime: (
                self._on_keyframe_parameter_selected(owned, parameter)
            )
        )
        preview_panel.keyframe_add_requested.connect(
            lambda clip_id, parameter, value, owned=runtime: (
                self._dispatch_keyframe_command(
                    owned,
                    CommandId.EDIT_ADD_CLIP_KEYFRAME,
                    AddClipKeyframeCommandPayload(
                        str(clip_id),
                        parameter,
                        self._keyframe_program_time(owned),
                        value,
                    ),
                )
            )
        )
        preview_panel.keyframe_delete_requested.connect(
            lambda clip_id, parameter, keyframe_id, owned=runtime: (
                self._dispatch_keyframe_command(
                    owned,
                    CommandId.EDIT_REMOVE_CLIP_KEYFRAME,
                    RemoveClipKeyframeCommandPayload(
                        str(clip_id), parameter, str(keyframe_id)
                    ),
                )
            )
        )
        preview_panel.keyframe_value_committed.connect(
            lambda clip_id, parameter, value, owned=runtime: (
                self._dispatch_keyframe_value(
                    owned, clip_id, parameter, value
                )
            )
        )
        preview_panel.keyframe_interpolation_committed.connect(
            lambda clip_id, parameter, keyframe_id, interpolation, owned=runtime: (
                self._dispatch_keyframe_command(
                    owned,
                    CommandId.EDIT_SET_CLIP_KEYFRAME_INTERPOLATION,
                    SetClipKeyframeInterpolationCommandPayload(
                        str(clip_id),
                        parameter,
                        str(keyframe_id),
                        interpolation,
                    ),
                )
            )
        )
        preview_panel.keyframe_navigate_requested.connect(
            lambda clip_id, parameter, forward, owned=runtime: (
                self._on_keyframe_navigate(
                    owned, clip_id, parameter, forward
                )
            )
        )
        preview_panel.keyframe_reset_requested.connect(
            lambda clip_id, parameter, owned=runtime: (
                self._confirm_keyframe_reset(owned, clip_id, parameter)
            )
        )
        preview_panel.keyframe_toggle_requested.connect(
            lambda parameter, keyframe_id, owned=runtime: (
                self._on_inline_keyframe_toggle(
                    owned, parameter, keyframe_id
                )
            )
        )
        preview_panel.keyframe_navigate_from_dot_requested.connect(
            lambda parameter, forward, owned=runtime: (
                self._on_inline_keyframe_navigate(owned, parameter, forward)
            )
        )
        preview_panel.keyframe_reset_from_dot_requested.connect(
            lambda parameter, owned=runtime: (
                self._on_inline_keyframe_reset(owned, parameter)
            )
        )
        preview_panel.alignment_requested.connect(
            lambda alignment, owned=runtime: (
                self._on_canvas_alignment_requested(owned, alignment)
            )
        )
        preview_panel.frame_size_requested.connect(
            lambda mode, owned=runtime: (
                self._on_frame_size_requested(owned, mode)
            )
        )
        preview_panel.animation_preset_requested.connect(
            lambda clip_id, preset, frames, owned=runtime: (
                self._on_animation_preset_requested(
                    owned, clip_id, preset, frames
                )
            )
        )
        preview_panel.canvas_context_menu_requested.connect(
            lambda position, owned=runtime: (
                self._show_canvas_context_menu(owned, position)
            )
        )
        workspace_layout.timeline_keyframe_lane.point_selected.connect(
            lambda keyframe_id, owned=runtime: (
                self._on_lane_point_selected(owned, keyframe_id)
            )
        )
        workspace_layout.timeline_keyframe_lane.move_committed.connect(
            lambda clip_id, keyframe_id, at, owned=runtime: (
                self._on_lane_move_committed(
                    owned, clip_id, keyframe_id, at
                )
            )
        )
        preview_panel.effect_selection_changed.connect(
            lambda clip_id, effect_id, owned=runtime: (
                self._on_effect_inspector_selection(owned, clip_id, effect_id)
            )
        )
        preview_panel.effect_add_requested.connect(
            lambda kind, owned=runtime: self._dispatch_effect_add(
                owned, kind
            )
        )
        preview_panel.effect_remove_requested.connect(
            lambda clip_id, effect_id, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_REMOVE_CLIP_EFFECT,
                    RemoveClipEffectCommandPayload(str(clip_id), str(effect_id)),
                )
            )
        )
        preview_panel.effect_enabled_requested.connect(
            lambda clip_id, effect_id, enabled, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_SET_CLIP_EFFECT_ENABLED,
                    SetClipEffectEnabledCommandPayload(
                        str(clip_id), str(effect_id), bool(enabled)
                    ),
                )
            )
        )
        preview_panel.effect_move_requested.connect(
            lambda clip_id, effect_id, to_index, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_MOVE_CLIP_EFFECT,
                    MoveClipEffectCommandPayload(
                        str(clip_id), str(effect_id), int(to_index)
                    ),
                )
            )
        )
        preview_panel.effect_reset_requested.connect(
            lambda clip_id, effect_id, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_RESET_CLIP_EFFECT,
                    ResetClipEffectCommandPayload(str(clip_id), str(effect_id)),
                )
            )
        )
        preview_panel.effect_params_committed.connect(
            lambda clip_id, effect_id, params, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_SET_CLIP_EFFECT_PARAMS,
                    SetClipEffectParamsCommandPayload(
                        str(clip_id), str(effect_id), params
                    ),
                )
            )
        )
        preview_panel.effect_mask_committed.connect(
            lambda clip_id, effect_id, mask, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_SET_CLIP_EFFECT_MASK,
                    SetClipEffectMaskCommandPayload(
                        str(clip_id), str(effect_id), mask
                    ),
                )
            )
        )
        preview_panel.effect_mask_reset_requested.connect(
            lambda clip_id, effect_id, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_RESET_CLIP_EFFECT_MASK,
                    ResetClipEffectMaskCommandPayload(
                        str(clip_id), str(effect_id)
                    ),
                )
            )
        )
        preview_panel.effect_mask_remove_requested.connect(
            lambda clip_id, effect_id, owned=runtime: (
                self._dispatch_effect_command(
                    owned,
                    CommandId.EDIT_REMOVE_CLIP_EFFECT_MASK,
                    RemoveClipEffectMaskCommandPayload(
                        str(clip_id), str(effect_id)
                    ),
                )
            )
        )
        preview_panel.effect_bypass_toggled.connect(
            lambda clip_id, effect_id, bypassed, owned=runtime: (
                self._toggle_effect_bypass(
                    owned, clip_id, effect_id, bypassed
                )
            )
        )
        preview_panel.color_committed.connect(
            lambda clip_id, color, owned=runtime: self._dispatch_clip_color(
                owned, clip_id, color
            )
        )
        preview_panel.lut_panel().lut_applied.connect(
            lambda lut, owned=runtime: self._dispatch_clip_lut(owned, lut)
        )
        preview_panel.lut_panel().lut_removed.connect(
            lambda _clip_id, owned=runtime: self._dispatch_clip_lut(
                owned, None
            )
        )
        preview_panel.lut_panel().candidate_previewed.connect(
            lambda draft, owned=runtime: self._preview_monitor_draft(
                owned, draft
            )
        )
        preview_panel.color_reset_requested.connect(
            lambda clip_id, owned=runtime: self._dispatch_clip_color(
                owned, clip_id, ClipColorAdjustments()
            )
        )
        preview_panel.color_bypass_toggled.connect(
            lambda bypassed, owned=runtime: self._toggle_color_bypass(
                owned, bypassed
            )
        )
        preview_panel.color_check_input_requested.connect(
            lambda owned=runtime: self._check_clip_input_color(owned)
        )
        preview_panel.color_confirm_input_requested.connect(
            lambda owned=runtime: self._confirm_clip_input_color(owned)
        )
        preview_panel.color_remove_interpretation_requested.connect(
            lambda owned=runtime: self._remove_clip_input_color(owned)
        )
        preview_panel.parameter_gesture_changed.connect(
            lambda active: self._set_timeline_escape_shortcut_enabled(not active)
        )
        self._command_router._bind_preview_runtime(preview_runtime)
        self._workspace._bind_preview_teardown(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            port=preview_runtime,
        )
        export_runtime = self._export_runtime_factory(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            project=project,
            project_revision=tab.project_revision,
            session=session_owner,
            project_path=tab.path,
            panel=export_panel,
            parent=page,
            command_callback=lambda command_id: self._dispatch_export_command(
                runtime, command_id
            ),
            observation_callback=self._accept_export_runtime_observation,
            observation_owner=self._workspace.media_observation_owner,
            diagnostics_observer=self._diagnostics_observer,
            delivery_owner=self._delivery_owner,
            preset_library=self._delivery_preset_library,
            preset_store=self._delivery_preset_store,
            delivery_actions=self,
        )
        runtime.export_runtime = export_runtime
        self._command_router._bind_export_runtime(export_runtime)
        self._workspace._bind_active_task(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            port=export_runtime,
        )
        timeline.move_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.trim_start_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.trim_end_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.ripple_trim_start_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.ripple_trim_end_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.roll_trim_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.slip_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.slide_intent_created.connect(
            lambda intent, owned=runtime: self._apply_intent(owned, intent)
        )
        timeline.split_intent_created.connect(
            lambda intent, owned=runtime: self._dispatch_blade_split(owned, intent)
        )
        timeline.playhead_seek_requested.connect(
            lambda at, owned=runtime: self._on_timeline_playhead_seek(owned, at)
        )
        timeline.playhead_scrub_started.connect(
            lambda owned=runtime: self._on_timeline_playhead_scrub_started(owned)
        )
        timeline.playhead_scrub_updated.connect(
            lambda at, owned=runtime: self._on_timeline_playhead_scrub_updated(
                owned, at
            )
        )
        timeline.playhead_scrub_released.connect(
            lambda owned=runtime: self._on_timeline_playhead_scrub_released(owned)
        )
        timeline.move_marker_intent_created.connect(
            lambda intent, owned=runtime: self._apply_marker_intent(owned, intent)
        )
        timeline.marker_action_requested.connect(
            lambda marker_id, action, content_x, owned=runtime: (
                self._dispatch_marker_action(
                    owned,
                    marker_id,
                    action,
                    content_x,
                )
            )
        )
        timeline.command_requested.connect(
            lambda command_id, at, owned=runtime: self._dispatch_timeline_command(
                owned, command_id, at
            )
        )
        timeline.track_header_intent_created.connect(
            lambda intent, owned=runtime: self._dispatch_track_header_intent(
                owned,
                intent,
            )
        )
        timeline.clip_context_menu_requested.connect(
            lambda clip_id, anchor, owned=runtime: (
                self._open_clip_context_menu(owned, clip_id, anchor)
            )
        )
        timeline.clip_activation_requested.connect(
            lambda clip_id, owned=runtime: (
                self._reveal_clip_properties(owned, clip_id)
            )
        )
        timeline.set_magnetic_snap(
            lambda raw, target_track_id=None, owned=runtime: (
                self._magnetic_boundary_time(
                    owned, target_track_id, raw
                )
            )
        )
        # Keep the command interaction context's per-Track magnetic set in sync
        # with the adapter's session-only state, whether the toggle came from
        # the real track-header button or an adapter-level caller.
        timeline.magnetic_track_changed.connect(
            lambda _track_id, _enabled: self._publish_qt_interaction()
        )
        timeline.set_media_drop_time(
            lambda raw, target_track_id, new_track, owned=runtime: (
                self._media_drop_time(owned, target_track_id, raw, new_track)
            )
        )
        timeline.set_media_drop_insert_moves(
            lambda track_id, at, duration, owned=runtime: (
                plan_magnetic_insert(
                    timeline=self._session_project(owned).timeline,
                    track_id=track_id, at=at, duration=duration,
                )
                if self._session_project(owned) is not None else ()
            )
        )
        timeline.set_media_drop_insert_conflict(
            lambda target_track_id, at, owned=runtime: (
                self._media_drop_insert_conflict(owned, target_track_id, at)
            )
        )
        timeline.set_move_candidate(
            lambda target_track_id, new_start, owned=runtime: (
                self._move_candidate(owned, target_track_id, new_start)
            )
        )
        timeline.selection_changed.connect(
            lambda clip_id, owned=runtime: self._publish_timeline_selection(
                owned, clip_id
            )
        )
        timeline.clip_overlay_selected.connect(
            lambda kind, identity, owned=runtime: self._on_clip_overlay_selected(
                owned, kind, identity
            )
        )
        timeline.graphics_object_selected.connect(
            lambda object_id, owned=runtime: self._on_graphics_object_selected(
                owned, object_id
            )
        )
        timeline.caption_cue_selected.connect(
            lambda cue_id, owned=runtime: self._on_caption_cue_selected(
                owned, str(cue_id)
            )
        )
        timeline.caption_cue_edit_requested.connect(
            lambda request, owned=runtime: self._dispatch_caption_cue_edit(
                owned, request
            )
        )
        timeline.audio_level_draft_previewed.connect(
            lambda draft, owned=runtime: self._preview_monitor_draft(
                owned, draft
            )
        )
        timeline.audio_level_preview_cleared.connect(
            lambda owned=runtime: self._clear_monitor_draft(owned)
        )
        timeline.audio_level_commit_requested.connect(
            lambda request, owned=runtime: self._commit_audio_level(
                owned, request
            )
        )
        timeline.audio_level_gesture_changed.connect(
            lambda active: self._set_timeline_escape_shortcut_enabled(
                not active
            )
        )
        timeline.overlay_duration_requested.connect(
            lambda kind, identity, owned=runtime: (
                self._focus_transition_duration(owned, kind, identity)
            )
        )
        timeline.drag_active_changed.connect(
            lambda active, owned=runtime: self._publish_timeline_drag(owned, active)
        )
        timeline.selection_gesture_changed.connect(
            lambda active, owned=runtime: (
                self._publish_selection_gesture(owned, active)
            )
        )
        timeline.viewport_proposal.connect(
            lambda proposal, owned=runtime: self._accept_timeline_viewport(
                owned, proposal
            )
        )
        timeline.viewport_feedback.connect(
            lambda message: self.statusBar().showMessage(message, 5_000)
        )
        if not self._publish_timeline_render(runtime, tab, view_model=view_model):
            raise RuntimeError("Timeline render envelope publication failed")
        runtime.timeline_resource_runtime = _WorkspaceTimelineResourceRuntime(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            project=project,
            project_revision=tab.project_revision,
            session=session_owner,
            render_owner=render_owner,
            render_view=timeline,
            observation_owner=self._workspace.media_observation_owner,
            filmstrip_owner=self._workspace.timeline_filmstrip_owner,
            waveform_owner=self._workspace.timeline_waveform_owner,
            proxy_policy=self._proxy_policy,
            parent=page,
        )
        return runtime

    def _show_inspector_section(
        self, runtime: _TabRuntime, section: str,
    ) -> None:
        """Library navigation changes only the per-tab property context."""
        if runtime is not self._current_runtime():
            return
        key = "program" if section == "media" else section
        runtime.program_settings_panel.inspector.show_page(key)

    def _show_library_tool(
        self, runtime: _TabRuntime, section: str, tool: str,
    ) -> None:
        """Route discovery to existing editors, never directly mutate Project."""
        if runtime is not self._current_runtime():
            return
        if section == "audio":
            if tool == "import":
                self._actions["import_media"].trigger()
            elif tool == "record":
                self._show_voiceover(runtime)
            else:
                self._show_audio_mix(runtime)
            return
        if section == "transitions":
            self._show_transition_inspection(runtime)
            editor = runtime.transition_inspection_panel
            index = editor.kind.findData(tool)
            if index >= 0:
                editor.kind.setCurrentIndex(index)
            return
        if section == "captions":
            self._show_captions(runtime)
            if tool == "srt" and runtime.caption_panel is not None:
                def focus_srt_import() -> None:
                    if runtime is self._current_runtime():
                        runtime.caption_panel.import_srt.setFocus(
                            Qt.FocusReason.OtherFocusReason
                        )

                QTimer.singleShot(0, focus_srt_import)
            return
        layout = runtime.workspace_layout
        if layout.panel_stack.currentWidget() is runtime.export_panel:
            self._actions["export"].trigger()
            if layout.panel_stack.currentWidget() is runtime.export_panel:
                return
        layout.expand_dock()
        preview = runtime.preview_panel
        if (
            section in ("effects", "color") and tool != "scopes"
            and preview.clip_compositing_projection() is None
        ):
            layout.library.show_clip_required()
            return
        target: QWidget | None = None
        focus: QWidget | None = None
        if section == "effects":
            target = preview.effects_panel()
            focus = target.findChild(
                QPushButton, f"movix-effect-add-{tool}"
            )
        elif section == "text":
            target = runtime.graphics_panel
            name = {
                "title": "title", "lower_third": "lower-third",
                "graphic": "graphic",
            }.get(tool)
            if target is not None and name is not None:
                focus = target.findChild(
                    QPushButton, f"movix-graphics-add-{name}"
                )
        elif section == "color":
            target = preview.color_panel()
            if tool == "scopes":
                preview.show_scopes()
                target = preview.scopes_panel()
            elif tool == "lut":
                target = preview.lut_panel()
        if target is None:
            return

        def reveal_editor() -> None:
            if runtime is not self._current_runtime():
                return
            runtime.program_settings_panel.inspector.reveal(target)
            if focus is not None and focus.isEnabled():
                focus.setFocus(Qt.FocusReason.OtherFocusReason)

        QTimer.singleShot(0, reveal_editor)

    def _add_library_tool(
        self,
        runtime: _TabRuntime,
        section: str,
        tool: str,
    ) -> WorkspaceCommandResult | None:
        """Run one explicit library Add through the owning editor's control.

        Browsing a card stays a pure reveal. This is the only library entry that
        writes Project, and it does so by activating the existing add control of
        the owning editor, so one activation is exactly one already-defined
        transaction. A duplicate signal, a repeated refresh or a late callback
        for the same gesture cannot add a second object: the intent stays
        consumed for the rest of the event-loop turn it was delivered in.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        if runtime is not self._current_runtime():
            return None
        if self._library_add_in_flight:
            return None
        self._library_add_in_flight = True
        try:
            button = self._library_add_control(runtime, section, tool)
            if button is None:
                return None
            button.click()
        finally:
            # The intent stays consumed for the rest of this event-loop turn so a
            # double signal, a re-delivered intent or a queued late callback for
            # the same gesture cannot add a second object. The next user
            # activation runs in a later turn and is accepted normally.
            QTimer.singleShot(0, self._release_library_add_intent)
        # Reveal the owner's editor only after the add, so its own rejection
        # feedback is already projected when the page becomes visible.
        self._show_library_tool(runtime, section, tool)
        return None

    def _release_library_add_intent(self) -> None:
        self._library_add_in_flight = False

    def _library_add_control(
        self,
        runtime: _TabRuntime,
        section: str,
        tool: str,
    ) -> QPushButton | None:
        """Resolve the existing add control that owns one library card."""

        layout = runtime.workspace_layout
        if section == "effects":
            if tool not in {"crop", "blur", "sharpen", "chroma_key"}:
                return None
            preview = runtime.preview_panel
            if preview.clip_compositing_projection() is None:
                layout.library.show_clip_required()
                return None
            panel = preview.effects_panel()
            button = panel.findChild(QPushButton, f"movix-effect-add-{tool}")
        elif section == "text":
            name = {
                "title": "title",
                "lower_third": "lower-third",
                "graphic": "graphic",
            }.get(tool)
            panel = runtime.graphics_panel
            if name is None or panel is None:
                return None
            button = panel.findChild(QPushButton, f"movix-graphics-add-{name}")
        else:
            return None
        if button is None or not button.isEnabled():
            return None
        return button

    def _show_audio_mix(self, runtime: _TabRuntime) -> None:
        """Reveal the existing controls without changing project state."""
        panel = runtime.audio_mix_panel
        if runtime is not self._current_runtime() or panel is None:
            return
        layout = runtime.workspace_layout
        if layout.panel_stack.currentWidget() is runtime.export_panel:
            self._actions["export"].trigger()
            if layout.panel_stack.currentWidget() is runtime.export_panel:
                return
        layout.expand_dock()
        layout._set_active_rail_section("audio")

        def focus_audio_controls() -> None:
            if runtime is not self._current_runtime():
                return
            runtime.program_settings_panel.inspector.reveal(panel.track)
            panel.track.setFocus(Qt.FocusReason.OtherFocusReason)

        QTimer.singleShot(0, focus_audio_controls)

    def _show_voiceover(self, runtime: _TabRuntime) -> None:
        """Reveal the recording panel without changing Project state."""

        panel = runtime.voiceover_panel
        if runtime is not self._current_runtime() or panel is None:
            return
        layout = runtime.workspace_layout
        if layout.panel_stack.currentWidget() is runtime.export_panel:
            self._actions["export"].trigger()
            if layout.panel_stack.currentWidget() is runtime.export_panel:
                return
        layout.expand_dock()
        layout._set_active_rail_section("audio")
        panel.refresh()

        def focus_recording() -> None:
            if runtime is not self._current_runtime():
                return
            runtime.program_settings_panel.inspector.reveal(panel.device)
            panel.device.setFocus(Qt.FocusReason.OtherFocusReason)

        QTimer.singleShot(0, focus_recording)

    def _show_captions(self, runtime: _TabRuntime) -> None:
        """Reveal the caption editor without changing project state."""
        panel = runtime.caption_panel
        if runtime is not self._current_runtime() or panel is None:
            return
        layout = runtime.workspace_layout
        if layout.panel_stack.currentWidget() is runtime.export_panel:
            self._actions["export"].trigger()
            if layout.panel_stack.currentWidget() is runtime.export_panel:
                return
        layout.expand_dock()
        layout._set_active_rail_section("captions")

        def focus_caption_controls() -> None:
            if runtime is not self._current_runtime():
                return
            runtime.program_settings_panel.inspector.reveal(panel.track)
            panel.track.setFocus(Qt.FocusReason.OtherFocusReason)

        QTimer.singleShot(0, focus_caption_controls)

    def _show_transition_inspection(self, runtime: _TabRuntime) -> None:
        """Reveal read-only cut estimates through the Workspace rail."""
        panel = runtime.transition_inspection_panel
        if runtime is not self._current_runtime() or panel is None:
            return
        layout = runtime.workspace_layout
        if layout.panel_stack.currentWidget() is runtime.export_panel:
            self._actions["export"].trigger()
            if layout.panel_stack.currentWidget() is runtime.export_panel:
                return
        layout.expand_dock()
        layout._set_active_rail_section("transitions")

        def focus_inspection() -> None:
            if runtime is not self._current_runtime():
                return
            runtime.program_settings_panel.inspector.reveal(panel.alignment)
            panel.alignment.setFocus(Qt.FocusReason.OtherFocusReason)

        QTimer.singleShot(0, focus_inspection)

    def _apply_program_settings(
        self,
        runtime: _TabRuntime,
        panel: _ProgramSettingsPanel,
    ) -> WorkspaceCommandResult | None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        input_method = QApplication.inputMethod()
        if input_method is not None:
            input_method.commit()
        QApplication.processEvents()
        self._publish_qt_interaction()
        _focus, modal_active, ime_composing = self._interaction_observer.observe()
        if modal_active:
            panel.show_feedback(
                _command_reason_text(CommandReasonCode.MODAL_ACTIVE)
            )
            return None
        if ime_composing:
            panel.show_feedback(
                _command_reason_text(CommandReasonCode.IME_COMPOSING)
            )
            return None
        try:
            settings = panel.parse()
        except (TypeError, ValueError) as error:
            panel.show_validation_error(error)
            return None
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            panel.show_feedback(
                self.tr("Program settings are no longer current for this tab.")
            )
            return None
        if tab.project_revision != panel.base_project_revision:
            self._project_program_settings(runtime, tab)
            panel.show_feedback(
                self.tr(
                    "The Project changed; the settings draft was reset from "
                    "the current Project."
                )
            )
            return None
        target = self._target_for_tab(tab)
        snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if snapshot is None:
            panel.show_feedback(
                self.tr("Program settings can no longer be applied to this tab.")
            )
            return None
        command_state = snapshot.state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS)
        reason_text = (
            ""
            if command_state.reason_code is None
            else _command_reason_text(command_state.reason_code)
        )
        panel.update_command_state(command_state, reason_text)
        if not command_state.enabled:
            panel.show_feedback(
                self.tr("Program settings cannot be applied right now.")
                if not reason_text
                else reason_text
            )
            return None
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"program-settings-invocation-{uuid4().hex}",
                CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
                state.workspace_revision,
                target=target,
                payload=settings,
            )
        )
        self._accept_program_settings_result(runtime, panel, result)
        return result

    def _accept_program_settings_result(
        self,
        runtime: _TabRuntime,
        panel: _ProgramSettingsPanel,
        result: WorkspaceCommandResult,
    ) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        target = result.origin.target
        if target is None or not self._runtime_matches_target(runtime, target):
            return
        edit_result = result.project_edit_result
        if result.status is CommandResultStatus.EXECUTED and edit_result is not None:
            if edit_result.status.value in {"committed", "no_op"}:
                self._sync_from_workspace()
                tab = next(
                    (
                        item
                        for item in self._workspace.observe().tabs
                        if item.tab_id == runtime.tab_id
                        and item.session_id == runtime.session_id
                    ),
                    None,
                )
                if tab is not None:
                    self._project_program_settings(runtime, tab)
                    panel.show_feedback(
                        self.tr("Program settings applied.")
                        if edit_result.status.value == "committed"
                        else self.tr("Program settings are unchanged.")
                    )
                return
            if edit_result.error is not None:
                panel.show_feedback(_product_owner_error_text(edit_result.error))
            else:
                panel.show_feedback(
                    self.tr("The program settings change was refused.")
                )
            self._project_actions(self._command_router.snapshot())
            return
        self._sync_from_workspace()
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
            ),
            None,
        )
        if tab is not None and tab.project_revision != panel.base_project_revision:
            self._project_program_settings(runtime, tab)
        else:
            panel.show_feedback(
                self.tr("The program settings change was refused.")
            )

    def _reset_program_settings(
        self,
        runtime: _TabRuntime,
        panel: _ProgramSettingsPanel,
    ) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
            ),
            None,
        )
        if tab is not None:
            self._project_program_settings(runtime, tab)

    def _project_program_settings(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
    ) -> None:
        observation = self._workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        ).observe()
        project = observation.project
        if project is None:
            return
        runtime.program_settings_panel.project(
            project.sequence.program_settings,
            tab.project_revision,
        )

    def _project_for_tab(self, tab: ProjectTabState):
        observation = self._workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        ).observe()
        project = observation.project
        if project is None:
            raise RuntimeError("A live Project tab must expose its Project")
        return project

    def _refresh_clip_compositing_editor(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
    ) -> None:
        """Project the selected single video Clip into the monitor editor.

        Zero or multiple selected Clips (or a non-video Clip) clear the editor;
        a numeric draft never persists across a selection/revision change. This
        is a read-only projection and never writes Project state.
        """

        try:
            target = self._target_for_tab(tab)
            tab_projection = self._command_router._projection.tab_projection(
                target
            )
        except (RuntimeError, ValueError):
            runtime.preview_panel.set_clip_compositing_projection(None)
            runtime.preview_panel.set_clip_keyframe_projection(None)
            self._clear_clip_color_editor(runtime)
            self._clear_clip_lut_editor(runtime)
            return
        selection = (
            None if tab_projection is None else tab_projection.interaction.selection
        )
        selected = () if selection is None else selection.selected_clip_ids
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            runtime.preview_panel.set_clip_compositing_projection(None)
            runtime.preview_panel.set_clip_keyframe_projection(None)
            self._clear_clip_color_editor(runtime)
            self._clear_clip_lut_editor(runtime)
            return
        if selected:
            # A selection id the accepted Project no longer contains is no
            # selection: projecting it into any of the editors below would
            # raise a Core lookup error out of a refresh path (an Overwrite may
            # have replaced the selected Clip before the interaction caught up).
            live_ids = {
                item.id
                for track in project.timeline.tracks
                for item in track.items
            }
            selected = tuple(
                clip_id for clip_id in selected if clip_id in live_ids
            )
        if runtime.transition_inspection_panel is not None:
            runtime.transition_inspection_panel.project(
                project, tab.project_revision, selected,
            )
        if runtime.audio_mix_panel is not None:
            session = self._workspace.get_project_session(
                tab_id=tab.tab_id, session_id=tab.session_id,
            ).observe()
            if session.project is not None:
                # Every projection first withdraws an observation of another
                # Project revision: a level, insert chain, Clip fade, trim, speed,
                # Track level or Undo/Redo change makes an older measurement and
                # its offer unusable, and a pending late delivery is withdrawn.
                analysis_owner = runtime.audio_analysis_owner
                if analysis_owner is not None and not analysis_owner.is_closed:
                    if analysis_owner.revision != tab.project_revision:
                        analysis_owner.apply_revision(tab.project_revision)
                        if runtime.audio_analysis_port is not None:
                            runtime.audio_analysis_port.cancel()
                        runtime.audio_analysis_job = None
                    runtime.audio_mix_panel.observe_analysis(
                        analysis_owner.state
                    )
                runtime.audio_mix_panel.project(
                    session.project, session.editing.version, selected,
                )
        if runtime.voiceover_panel is not None:
            runtime.voiceover_panel.project(
                project,
                tab.project_revision,
                Time.zero()
                if runtime.render_owner.projection is None
                else runtime.render_owner.projection._playhead,
            )
        self._refresh_caption_panel(runtime, tab)
        self._refresh_graphics_panel(runtime, tab)
        if len(selected) != 1:
            runtime.preview_panel.set_clip_compositing_projection(None)
            runtime.preview_panel.set_clip_keyframe_projection(None)
            self._clear_clip_color_editor(runtime)
            self._clear_clip_lut_editor(runtime)
            return
        projection = build_clip_compositing_projection(
            project,
            selected[0],
            tab.project_revision,
            program_time=self._playhead_for_tab(tab),
        )
        bypass = self._monitor_bypass_by_tab.get(runtime.tab_id)
        bypassed_id = None
        if bypass is not None:
            if bypass[0] != selected[0] or projection is None:
                self._monitor_bypass_by_tab.pop(runtime.tab_id, None)
            elif projection.effect(bypass[1]) is None:
                self._monitor_bypass_by_tab.pop(runtime.tab_id, None)
            else:
                bypassed_id = bypass[1]
        if projection is not None and bypassed_id is not None:
            projection = replace(
                projection, bypassed_effect_id=bypassed_id
            )
        runtime.preview_panel.set_clip_compositing_projection(projection)
        self._refresh_clip_keyframe_editor(runtime, tab, selected[0])
        self._project_clip_color_editor(runtime, tab, project, selected[0])
        self._project_clip_lut_editor(runtime, tab, project, selected[0])

    def _refresh_canvas_selection_editor(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        *,
        tab_projection: _TabProjection | None = None,
    ) -> None:
        """Project the canvas's hittable video objects and the selection.

        The projection carries the evaluated Transform of every video Clip the
        current Program frame draws plus the accepted selection membership, so
        the Program canvas can hit-test, sweep and batch-transform without ever
        owning a second selection. A new projection also ends an in-flight
        gesture, which is how a playhead move or a Project revision change
        reclaims the session-only draft.

        A caller that already derived this exact tab projection (the Timeline
        envelope publish that follows a Program position) passes it in, and its
        own accepted session observation supplies the Project: re-reading the
        session would observe the same published state again and could describe
        a different revision than the projection being projected. The tab state
        is only needed by the caller that has no projection yet.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if tab_projection is None:
            try:
                target = self._target_for_tab(tab)
                tab_projection = self._command_router._projection.tab_projection(
                    target
                )
            except (RuntimeError, ValueError):
                runtime.preview_panel.set_canvas_selection_projection(None)
                return
        if tab_projection is None:
            runtime.preview_panel.set_canvas_selection_projection(None)
            return
        project = tab_projection.session.project
        if project is None:
            runtime.preview_panel.set_canvas_selection_projection(None)
            return
        selection = tab_projection.interaction.selection
        runtime.preview_panel.set_canvas_selection_projection(
            build_canvas_selection_projection(
                project,
                selected_clip_ids=(
                    () if selection is None else selection.selected_clip_ids
                ),
                primary_clip_id=(
                    None if selection is None else selection.primary_clip_id
                ),
                program_time=tab_projection.playhead,
                project_revision=tab_projection.snapshot.project_revision,
            )
        )

    def _on_canvas_object_clicked(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        additive: object,
    ) -> None:
        """Publish one canvas click as the accepted selection intent.

        Clicking replaces the selection; Shift toggles one member. Nothing is
        written to the Project: this is the same ``SelectionSummary`` the
        Timeline already owns, so the Timeline envelope and the Inspector follow
        the canvas instead of a second selection state.
        """

        if not isinstance(clip_id, str) or not clip_id:
            return
        if not isinstance(additive, bool):
            return
        current = self._current_selection(runtime)
        if current is None:
            return
        selected = list(current.selected_clip_ids)
        if additive and clip_id in selected:
            selected.remove(clip_id)
            primary = selected[-1] if selected else None
        else:
            if additive and clip_id not in selected:
                selected.append(clip_id)
            elif not additive:
                selected = [clip_id]
            primary = clip_id
        self._publish_timeline_selection(
            runtime, tuple(selected), primary_clip_id=primary
        )

    def _on_canvas_marquee_selected(
        self,
        runtime: _TabRuntime,
        clip_ids: object,
        additive: object,
    ) -> None:
        """Publish one blank sweep as the accepted selection intent.

        The sweep replaces the selection, or unions with it while Shift is held.
        A sweep that matches nothing clears the selection, exactly like a click
        on empty canvas; neither writes Project state.
        """

        if not isinstance(clip_ids, tuple):
            return
        if not isinstance(additive, bool):
            return
        current = self._current_selection(runtime)
        selected = (
            list(current.selected_clip_ids) if additive and current else []
        )
        for clip_id in clip_ids:
            if not isinstance(clip_id, str) or not clip_id:
                continue
            if clip_id not in selected:
                selected.append(clip_id)
        primary: str | None = None
        if selected:
            previous = None if current is None else current.primary_clip_id
            primary = previous if previous in selected else selected[-1]
        self._publish_timeline_selection(
            runtime, tuple(selected), primary_clip_id=primary
        )

    def _current_selection(
        self, runtime: _TabRuntime
    ) -> SelectionSummary | None:
        """Return this tab's accepted selection summary, if any."""

        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime or tab is None:
            return None
        try:
            target = self._target_for_tab(tab)
            projection = self._command_router._projection.tab_projection(
                target
            )
        except (RuntimeError, ValueError):
            return None
        if projection is None:
            return None
        return projection.interaction.selection

    def _dispatch_batch_transform(
        self,
        runtime: _TabRuntime,
        plan: object,
    ) -> WorkspaceCommandResult | None:
        """Submit one canvas batch gesture as one atomic transaction.

        The plan already carries every member's static Transform and the exact
        existing keyframe values the gesture rewrites, so this only translates
        it into the command payload. One request means one history entry, one
        Undo and one revision advance; a rejected or stale request has no side
        effect and the monitor draft is reclaimed.
        """

        if not isinstance(plan, BatchTransformPlan):
            return None
        members = tuple(
            BatchClipTransformCommand(
                member.clip_id,
                member.static,
                tuple(
                    BatchClipKeyframeCommand(
                        keyframe.parameter,
                        keyframe.keyframe_id,
                        keyframe.value,
                    )
                    for keyframe in member.keyframes
                ),
            )
            for member in plan.members
            if member.static is not None or member.keyframes
        )
        if not members:
            return None
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIPS_TRANSFORM,
            SetClipsTransformCommandPayload(members),
        )
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            self.statusBar().showMessage(
                self.tr("Transformed {count} clips").format(
                    count=len(members)
                ),
                5_000,
            )
        return result

    def _on_batch_transform_refused(
        self, runtime: _TabRuntime, reason: object
    ) -> None:
        """Tell the user why a canvas batch gesture was refused."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if not isinstance(reason, str):
            return
        self.statusBar().showMessage(
            self._batch_transform_reason_text(reason), 5_000
        )

    def _batch_transform_reason_text(self, reason: str) -> str:
        """Translate one stable batch-transform refusal token."""

        messages = {
            BATCH_TRANSFORM_NO_TARGET: self.tr(
                "Select at least one video Clip on the canvas first."
            ),
            BATCH_TRANSFORM_MEMBER_NOT_VISIBLE: self.tr(
                "A selected Clip is not visible on this frame, so the whole "
                "selection cannot be transformed together."
            ),
            BATCH_TRANSFORM_TRACK_LOCKED: self.tr(
                "A selected Clip is on a locked track. Unlock it before "
                "transforming the selection."
            ),
            BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME: self.tr(
                "A selected Clip is animated but this frame has no keyframe. "
                "Add a keyframe there first; no keyframe is created "
                "automatically."
            ),
            BATCH_TRANSFORM_POSITION_OUT_OF_RANGE: self.tr(
                "The transformed position would leave the supported range. "
                "Reduce the movement or the scale first."
            ),
            BATCH_TRANSFORM_SCALE_OUT_OF_RANGE: self.tr(
                "The transformed scale would leave the supported range. "
                "Choose a smaller scale change."
            ),
            BATCH_TRANSFORM_DEGENERATE_GESTURE: self.tr(
                "That gesture expresses no transform. Drag further from the "
                "boundary center."
            ),
        }
        return messages.get(reason, self.tr("The transform was refused."))

    def _clear_clip_lut_editor(self, runtime: _TabRuntime) -> None:
        runtime.preview_panel.set_clip_lut_projection(None)
        runtime.preview_panel.lut_panel().set_feedback("")

    def _project_clip_lut_editor(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        project: object,
        clip_id: str,
    ) -> None:
        """Bind the selected Clip's creative LUT reference and availability."""

        target = build_clip_lut_target(
            project, clip_id, tab.project_revision
        )
        panel = runtime.preview_panel.lut_panel()
        if target is None:
            self._clear_clip_lut_editor(runtime)
            return
        panel.set_projection(target.projection)

    def _clear_clip_color_editor(self, runtime: _TabRuntime) -> None:
        runtime.preview_panel.set_clip_color_projection(None)
        runtime.preview_panel.set_color_input_status(
            self.tr("Input color: no single video Clip selected."),
            can_confirm=False,
            has_interpretation=False,
        )
        runtime.preview_panel.set_color_feedback("")
        self._color_check_by_tab.pop(runtime.tab_id, None)
        if self._monitor_color_bypass_by_tab.pop(runtime.tab_id, None) is not None:
            preview_runtime = runtime.preview_runtime
            if preview_runtime is not None and not preview_runtime.is_closed:
                preview_runtime.set_monitor_color_bypass(frozenset())
            runtime.preview_panel.set_color_bypass(False)

    def _project_clip_color_editor(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        project: object,
        clip_id: str,
    ) -> None:
        """Bind the selected Clip's grading and input-color decision."""

        target = build_clip_color_target(
            project, clip_id, tab.project_revision
        )
        if target is None:
            self._clear_clip_color_editor(runtime)
            self._clear_clip_lut_editor(runtime)
            return
        bypass_clip = self._monitor_color_bypass_by_tab.get(runtime.tab_id)
        if bypass_clip is not None and bypass_clip != target.clip_id:
            self._monitor_color_bypass_by_tab.pop(runtime.tab_id, None)
            preview_runtime = runtime.preview_runtime
            if preview_runtime is not None and not preview_runtime.is_closed:
                preview_runtime.set_monitor_color_bypass(frozenset())
            bypass_clip = None
        runtime.preview_panel.set_clip_color_projection(target.projection)
        runtime.preview_panel.set_color_bypass(bypass_clip == target.clip_id)
        text, can_confirm, has_interpretation = self._color_input_status(
            runtime, project, target
        )
        runtime.preview_panel.set_color_input_status(
            text,
            can_confirm=can_confirm,
            has_interpretation=has_interpretation,
            grading_ready=self._color_grading_ready(
                runtime, project, target
            ),
        )

    def _color_grading_ready(
        self,
        runtime: _TabRuntime,
        project: object,
        target: ClipColorTarget,
    ) -> bool:
        """Whether the fresh color evidence admits grading this Clip.

        Grading is a Program color operation, so it uses the same readiness as
        Preview/Export. A persisted interpretation alone is never enough: the
        fresh facts must be revision-bound and any missing field must be
        explicitly confirmed by that interpretation.
        """

        checked = self._color_check_by_tab.get(runtime.tab_id)
        if checked is None or (
            checked[0] != target.clip_id
            or checked[1] != runtime.project_revision
        ):
            return False
        readiness = resolve_color_readiness(
            checked[2],
            project.get_color_interpretation(
                target.asset_id, target.stream_id
            ),
        )
        return readiness.state is ColorReadinessState.READY

    def _sync_color_check_revision(self, runtime: _TabRuntime) -> None:
        """Rebind a valid check to the new revision after a color-only edit."""

        checked = self._color_check_by_tab.get(runtime.tab_id)
        if checked is not None:
            self._color_check_by_tab[runtime.tab_id] = (
                checked[0],
                runtime.project_revision,
                checked[2],
            )

    def _clip_color_target(
        self, runtime: _TabRuntime
    ) -> tuple[object, ClipColorTarget] | None:
        """Resolve the selected Clip and its app-owned Color target."""

        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime:
            return None
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            return None
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return None
        target = build_clip_color_target(
            project, clip_id, tab.project_revision
        )
        if target is None:
            return None
        return project, target

    def _color_input_status(
        self,
        runtime: _TabRuntime,
        project: object,
        target: ClipColorTarget,
    ) -> tuple[str, bool, bool]:
        """Describe the current input color decision and its fix entry."""

        interpretation = project.get_color_interpretation(
            target.asset_id, target.stream_id
        )
        checked = self._color_check_by_tab.get(runtime.tab_id)
        facts = None
        if checked is not None and (
            checked[0] == target.clip_id
            and checked[1] == runtime.project_revision
        ):
            facts = checked[2]
        if facts is not None:
            readiness = resolve_color_readiness(facts, interpretation)
            state = readiness.state
            if state is ColorReadinessState.STALE:
                return (
                    self.tr(
                        "Input color: the saved interpretation is stale for "
                        "the current media. Check Input Color again."
                    ),
                    False,
                    interpretation is not None,
                )
            if state is ColorReadinessState.CONFLICT_BLOCKED:
                fields = ", ".join(
                    field.value for field in facts.conflicting_fields
                )
                return (
                    self.tr(
                        "Input color: conflicting metadata ({fields}). "
                        "Re-import, relink or replace the media."
                    ).format(fields=fields),
                    False,
                    interpretation is not None,
                )
            if state is ColorReadinessState.UNSUPPORTED_BLOCKED:
                details = ", ".join(facts.unsupported_fields)
                return (
                    self.tr(
                        "Input color: unsupported signal ({details}) outside "
                        "SDR BT.709."
                    ).format(details=details),
                    False,
                    interpretation is not None,
                )
            if state is ColorReadinessState.UNKNOWN_BLOCKED:
                return (
                    self.tr("Input color: the metadata cannot be classified."),
                    False,
                    interpretation is not None,
                )
            if state is ColorReadinessState.CONFIRMATION_REQUIRED:
                fields = ", ".join(
                    field.value for field in facts.missing_fields
                )
                return (
                    self.tr(
                        "Input color: metadata missing ({fields}). Confirm "
                        "BT.709 (limited) to continue."
                    ).format(fields=fields),
                    True,
                    interpretation is not None,
                )
            origin = (
                self.tr("confirmed")
                if interpretation is not None
                and interpretation.origin
                is ColorInterpretationOrigin.CONFIRMED
                else self.tr("derived")
            )
            if readiness.uses_default_assumption:
                # The default interpretation is a named decision, not a silent
                # fallback: the user always sees which fields the media did not
                # report and that Preview/Export use BT.709 limited for them.
                assumed = ", ".join(
                    field.value for field in readiness.assumed_fields
                )
                return (
                    self.tr(
                        "Input color: BT.709 (limited) - default "
                        "interpretation for metadata the media did not "
                        "report ({fields})."
                    ).format(fields=assumed),
                    False,
                    interpretation is not None,
                )
            if interpretation is None:
                return (
                    self.tr("Input color: BT.709 (limited) - supported."),
                    False,
                    False,
                )
            return (
                self.tr("Input color: BT.709 (limited) - {origin}.").format(
                    origin=origin
                ),
                False,
                True,
            )
        return (
            self.tr("Input color: not checked"),
            False,
            interpretation is not None,
        )

    def _check_clip_input_color(self, runtime: _TabRuntime) -> None:
        """Observe fresh color facts without mutating the Project."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        resolved = self._clip_color_target(runtime)
        if resolved is None:
            return
        project, target = resolved
        if target.container_stream_index is None:
            runtime.preview_panel.set_color_feedback(
                self.tr("Input color: the Stream is not bound to the media.")
            )
            return
        try:
            facts = observe_video_color(
                Path(target.media_path), target.container_stream_index
            )
        except Exception:
            runtime.preview_panel.set_color_feedback(
                self.tr("Input color: the media could not be observed.")
            )
            return
        self._color_check_by_tab[runtime.tab_id] = (
            target.clip_id,
            runtime.project_revision,
            facts,
        )
        if facts.state is VideoColorState.COMPLETE_SUPPORTED:
            interpretation = derive_color_interpretation(
                target.asset_id, target.stream_id, facts
            )
            if interpretation is not None:
                self._dispatch_color_interpretation(
                    runtime,
                    interpretation,
                    "Derive video color interpretation",
                )
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not None:
            self._refresh_clip_compositing_editor(runtime, tab)

    def _confirm_clip_input_color(self, runtime: _TabRuntime) -> None:
        """Persist the explicit confirmation for missing metadata only."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        resolved = self._clip_color_target(runtime)
        if resolved is None:
            return
        _project, target = resolved
        checked = self._color_check_by_tab.get(runtime.tab_id)
        if checked is None:
            return
        checked_clip, checked_revision, facts = checked
        if (
            checked_clip != target.clip_id
            or checked_revision != runtime.project_revision
            or facts.state is not VideoColorState.MISSING
        ):
            return
        try:
            interpretation = VideoColorInterpretation(
                asset_id=target.asset_id,
                stream_id=target.stream_id,
                origin=ColorInterpretationOrigin.CONFIRMED,
                confirmed_fields=facts.missing_fields,
                source_size_bytes=facts.media_size_bytes,
                source_modified_time_ns=facts.media_modified_time_ns,
            )
        except (TypeError, ValueError):
            runtime.preview_panel.set_color_feedback(
                self.tr("Input color: the confirmation could not be built.")
            )
            return
        self._dispatch_color_interpretation(
            runtime,
            interpretation,
            "Confirm video color interpretation",
        )

    def _remove_clip_input_color(self, runtime: _TabRuntime) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        resolved = self._clip_color_target(runtime)
        if resolved is None:
            return
        _project, target = resolved
        self._color_check_by_tab.pop(runtime.tab_id, None)
        self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_REMOVE_VIDEO_COLOR_INTERPRETATION,
            RemoveVideoColorInterpretationCommandPayload(
                target.asset_id, target.stream_id
            ),
        )
        tabs = self._workspace.observe().tabs
        tab = next(
            (item for item in tabs if item.tab_id == runtime.tab_id), None
        )
        if tab is not None:
            self._refresh_clip_compositing_editor(runtime, tab)

    def _dispatch_color_interpretation(
        self,
        runtime: _TabRuntime,
        interpretation: VideoColorInterpretation,
        label: str,
    ) -> None:
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_VIDEO_COLOR_INTERPRETATION,
            SetVideoColorInterpretationCommandPayload(interpretation),
        )
        if (
            result is not None
            and result.status is CommandResultStatus.EXECUTED
        ):
            self._sync_color_check_revision(runtime)
        tabs = self._workspace.observe().tabs
        tab = next(
            (item for item in tabs if item.tab_id == runtime.tab_id), None
        )
        if tab is not None:
            self._refresh_clip_compositing_editor(runtime, tab)

    def _dispatch_clip_color(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        color: object,
    ) -> WorkspaceCommandResult | None:
        if color != ClipColorAdjustments():
            resolved = self._clip_color_target(runtime)
            if resolved is None:
                return None
            project, target = resolved
            if target.clip_id != str(clip_id) or not self._color_grading_ready(
                runtime, project, target
            ):
                runtime.preview_panel.set_color_feedback(
                    self.tr(
                        "Check and confirm the input color before grading."
                    )
                )
                return None
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_COLOR,
            SetClipColorCommandPayload(str(clip_id), color),
        )
        if (
            result is not None
            and result.status is CommandResultStatus.EXECUTED
        ):
            self._sync_color_check_revision(runtime)
        return result

    def _dispatch_clip_lut(
        self,
        runtime: _TabRuntime,
        lut: object,
    ) -> WorkspaceCommandResult | None:
        """Apply, retune or remove one Clip's creative LUT as one transaction.

        The target Clip comes from the accepted projection, never from a UI
        selection, and the payload carries the exact persistent reference. A
        rejection reverts the panel's fields and reclaims the session-only
        monitor draft through the shared command-result path.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        projection = runtime.preview_panel.clip_lut_projection()
        if projection is None:
            return None
        if lut is not None and not isinstance(lut, ClipCreativeLut):
            return None
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_LUT,
            SetClipLutCommandPayload(projection.clip_id, lut),
        )
        if (
            result is not None
            and result.status is not CommandResultStatus.EXECUTED
        ):
            runtime.preview_panel.lut_panel().discard_drafts()
            runtime.preview_panel.lut_panel().set_feedback(
                self.tr(
                    "The creative LUT could not be applied. Check the Track "
                    "lock, the Clip target and the project revision."
                )
            )
        return result

    def _capture_cover_frame(self, runtime: _TabRuntime) -> None:
        """Capture the accepted Program frame as the cover candidate.

        The runtime refuses a loading/error/stale/source-monitor picture and a
        live monitor draft. A successful capture publishes the encoded image to
        the content-addressed cover store *before* it can be confirmed, so a
        publish failure leaves no candidate and no reference.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        panel = runtime.cover_frame_panel
        if panel is None or runtime.cover_frame_panel is None:
            return
        if runtime.cover_candidate is not None:
            return
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None or preview_runtime.is_closed:
            panel.show_feedback(
                self.tr("The Program preview is not available for a cover.")
            )
            return
        capture = preview_runtime.cover_frame_capture()
        if capture is None:
            panel.show_feedback(
                self.tr(
                    "No accepted Program frame is available. Wait for the "
                    "picture to settle, cancel any monitor preview and try "
                    "again."
                )
            )
            return
        try:
            image = publish_cover_frame_image(
                self._cover_frame_store, capture.png
            )
        except CoverFrameError as error:
            panel.show_feedback(
                self.tr("The cover image could not be stored: {reason}").format(
                    reason=error.code.value
                )
            )
            return
        runtime.cover_candidate = (capture, image, capture.png)
        panel.set_pending(frame=capture.frame_time, image=capture.png)

    def _confirm_cover_frame(self, runtime: _TabRuntime) -> None:
        """Commit the pending candidate as one history transaction.

        The candidate is accepted only with the identity it was captured with:
        the same tab/session/runtime, the same accepted Project revision and the
        same program-content digest. A Project edit between capture and confirm
        therefore drops the candidate with a zero-transaction outcome and asks
        for a fresh capture; it never re-labels the older picture as the current
        Program content.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        panel = runtime.cover_frame_panel
        candidate = runtime.cover_candidate
        if panel is None or candidate is None:
            return
        capture, image, _png = candidate
        if not self._cover_candidate_is_current(runtime, capture):
            self._drop_cover_candidate(runtime, refused=True)
            return
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_SEQUENCE_COVER,
            SetSequenceCoverFrameCommandPayload(
                capture.frame_time,
                image.sha256,
                image.width,
                image.height,
                capture.content_digest,
                capture.project_revision,
            ),
        )
        if result is None or result.status is not CommandResultStatus.EXECUTED:
            # The candidate identity is spent: retrying the same payload could
            # only fail again, so the candidate is dropped instead of pretending
            # it can be confirmed later.
            self._drop_cover_candidate(runtime, refused=True)
            return
        runtime.cover_candidate = None
        panel.discard_pending()
        self._project_cover_frame_panel(runtime)

    def _cover_candidate_is_current(
        self, runtime: _TabRuntime, capture: object
    ) -> bool:
        """Whether one candidate still describes this tab's accepted Project."""

        if capture.session_id != runtime.session_id:
            return False
        if capture.runtime_id != runtime.runtime_id:
            return False
        tab = self._current_tab_for_runtime(runtime)
        if tab is None or tab.project_revision != capture.project_revision:
            return False
        project = self._project_for_tab(tab)
        if project is None:
            return False
        return create_cover_content_digest(project) == capture.content_digest

    def _note_stale_cover_candidate(
        self, runtime: _TabRuntime, tab: ProjectTabState | None = None
    ) -> None:
        """Warn that a pending candidate no longer matches the Project.

        The candidate itself is kept so the explicit Confirm still reports the
        structured refusal, but the user is told immediately that confirming it
        cannot succeed and that the frame must be captured again.
        """

        candidate = runtime.cover_candidate
        panel = runtime.cover_frame_panel
        if candidate is None or panel is None:
            return
        capture = candidate[0]
        if tab is None:
            tab = self._current_tab_for_runtime(runtime)
        if tab is None or tab.project_revision == capture.project_revision:
            return
        panel.show_feedback(
            self.tr(
                "The Project changed after this capture. Confirming will be "
                "refused; capture the current Program frame again."
            )
        )

    def _drop_cover_candidate(
        self, runtime: _TabRuntime, *, refused: bool
    ) -> None:
        """Drop one candidate and project the recapture prompt."""

        runtime.cover_candidate = None
        panel = runtime.cover_frame_panel
        if panel is None:
            return
        panel.discard_pending()
        self._project_cover_frame_panel(runtime)
        if refused:
            panel.show_feedback(
                self.tr(
                    "The Project changed after this capture, so the cover was "
                    "not applied. Capture the current Program frame again."
                )
            )

    def _cancel_cover_frame(self, runtime: _TabRuntime) -> None:
        """Drop the pending candidate with zero side effects."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        runtime.cover_candidate = None
        panel = runtime.cover_frame_panel
        if panel is not None:
            panel.discard_pending()
            self._project_cover_frame_panel(runtime)

    def _clear_cover_frame(self, runtime: _TabRuntime) -> None:
        """Clear the persisted cover selection (the Timeline is untouched)."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_CLEAR_SEQUENCE_COVER,
            ClearSequenceCoverFrameCommandPayload(),
        )
        panel = runtime.cover_frame_panel
        if panel is not None and (
            result is None or result.status is not CommandResultStatus.EXECUTED
        ):
            panel.show_feedback(
                self.tr("The cover could not be cleared. Retry the command.")
            )

    def _seek_to_cover_frame(self, runtime: _TabRuntime) -> None:
        """Move the Program playhead to the stored cover frame."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None or preview_runtime.is_closed:
            return
        tab = self._current_tab_for_runtime(runtime)
        if tab is None:
            return
        project = self._project_for_tab(tab)
        if project is None or project.sequence.cover_frame is None:
            return
        observation = preview_runtime._seek(project.sequence.cover_frame.frame)
        self._command_router.publish_preview_observation(observation)

    def _project_cover_frame_panel(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState | None = None,
    ) -> None:
        """Project the persisted cover selection and its resource state."""

        panel = runtime.cover_frame_panel
        if panel is None:
            return
        if tab is None:
            tab = self._current_tab_for_runtime(runtime)
        if tab is None:
            return
        project = self._project_for_tab(tab)
        if project is None:
            return
        if runtime.cover_candidate is not None:
            return
        try:
            view = evaluate_cover_frame(project, self._cover_frame_store)
        except CoverFrameError as error:  # pragma: no cover - defensive
            panel.set_projection(
                frame=None,
                image=None,
                state_text=error.code.value,
                is_current=False,
            )
            return
        if view is None:
            panel.set_projection(
                frame=None,
                image=None,
                state_text=self.tr(
                    "No cover yet. Use the accepted Program frame to choose "
                    "one."
                ),
                is_current=False,
            )
            return
        image_bytes: bytes | None = None
        if view.state is not CoverFrameState.UNAVAILABLE:
            try:
                image_bytes = read_cover_frame_image(
                    self._cover_frame_store, view.cover
                )
            except CoverFrameError:
                image_bytes = None
        state_text = {
            CoverFrameState.CURRENT: self.tr(
                "The cover matches the current Program content."
            ),
            CoverFrameState.STALE: self.tr(
                "The Project changed after this cover was captured. Choose a "
                "cover again to refresh it."
            ),
            CoverFrameState.UNAVAILABLE: self.tr(
                "The stored cover image is unavailable. Choose a cover again."
            ),
        }[view.state]
        panel.set_projection(
            frame=view.cover.frame,
            image=image_bytes,
            state_text=state_text,
            is_current=view.state is CoverFrameState.CURRENT,
        )

    def _current_tab_for_runtime(self, runtime: _TabRuntime):
        for tab in self._workspace.observe().tabs:
            if (
                tab.tab_id == runtime.tab_id
                and tab.session_id == runtime.session_id
                and tab.runtime_id == runtime.runtime_id
                and tab.runtime_generation == runtime.runtime_generation
            ):
                return tab
        return None

    def _toggle_color_bypass(
        self, runtime: _TabRuntime, bypassed: object
    ) -> None:
        """Toggle the session-only basic-grading monitor bypass."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        resolved = self._clip_color_target(runtime)
        if resolved is None:
            return
        _project, target = resolved
        bypassed = bool(bypassed)
        if bypassed:
            self._monitor_color_bypass_by_tab[runtime.tab_id] = target.clip_id
        else:
            self._monitor_color_bypass_by_tab.pop(runtime.tab_id, None)
        preview_runtime = runtime.preview_runtime
        if preview_runtime is not None and not preview_runtime.is_closed:
            preview_runtime.set_monitor_color_bypass(
                frozenset({target.clip_id}) if bypassed else frozenset()
            )
        runtime.preview_panel.set_color_bypass(bypassed)
        tabs = self._workspace.observe().tabs
        tab = next(
            (item for item in tabs if item.tab_id == runtime.tab_id), None
        )
        if tab is not None:
            self._refresh_clip_compositing_editor(runtime, tab)

    def _refresh_clip_keyframe_editor(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        clip_id: str,
    ) -> None:
        """Project the selected video Clip's keyframe state into the Inspector.

        Session-only parameter/point selection lives in this Workspace, keyed by
        tab; it never enters the Project, history, dirty or revision. A stale
        selection (other Clip, other tab, deleted point) is dropped rather than
        silently applied to a different target.
        """

        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            runtime.preview_panel.set_clip_keyframe_projection(None)
            return
        selected_parameter = self._keyframe_parameter_by_tab.get(
            runtime.tab_id
        )
        if selected_parameter is None:
            selected_parameter = (
                runtime.preview_panel.keyframe_panel().selected_parameter()
            )
            if selected_parameter is None:
                selected_parameter = ANIMATABLE_PARAMETERS[0]
            self._keyframe_parameter_by_tab[runtime.tab_id] = (
                selected_parameter
            )
        stored = self._keyframe_selection_by_tab.get(runtime.tab_id)
        selected_keyframe_id = None
        if stored is not None and stored[0] == clip_id:
            selected_keyframe_id = stored[1]
        projection = build_clip_keyframe_projection_for_clip(
            project,
            clip_id,
            project_revision=tab.project_revision,
            program_time=self._playhead_for_tab(tab),
            selected_parameter=selected_parameter,
            selected_keyframe_id=selected_keyframe_id,
        )
        if projection is not None and selected_keyframe_id is not None:
            lane = projection.lane
            if lane is None or not any(
                point.keyframe_id == selected_keyframe_id
                for point in lane.points
            ):
                self._keyframe_selection_by_tab.pop(runtime.tab_id, None)
                projection = build_clip_keyframe_projection_for_clip(
                    project,
                    clip_id,
                    project_revision=tab.project_revision,
                    program_time=self._playhead_for_tab(tab),
                    selected_parameter=selected_parameter,
                )
        try:
            edit_rate = project.sequence.program_settings.edit_rate
        except AttributeError:  # pragma: no cover - defensive
            edit_rate = None
        runtime.preview_panel.set_clip_keyframe_projection(
            projection, edit_rate=edit_rate
        )
        self._refresh_timeline_keyframe_lane(runtime, projection)

    def _refresh_timeline_keyframe_lane(
        self,
        runtime: _TabRuntime,
        projection: object,
    ) -> None:
        """Project the keyframe lane over the Timeline at the current viewport.

        The lane consumes the same Clip-owned projection as the Inspector and
        the Timeline's exact pixels-per-second / content offset, so a drop is
        mapped to the same frame the Project will store. When no single video
        Clip is selected or the parameter has no visible points the lane is
        hidden instead of showing a fake entry.
        """

        lane = getattr(runtime.workspace_layout, "timeline_keyframe_lane", None)
        if lane is None:
            return
        if projection is None or projection.lane is None:
            lane.set_projection(None)
            return
        envelope = getattr(
            runtime.timeline, "_accepted_render_envelope", None
        )
        render_projection = getattr(
            runtime.timeline, "_render_owner", None
        )
        pixels_per_second = 100
        if render_projection is not None and render_projection.projection is not None:
            pixels_per_second = render_projection.projection._pixels_per_second
        content_offset_x = Fraction(0)
        if envelope is not None:
            content_offset_x = envelope.viewport.offset[0]
        lane.set_viewport(
            pixels_per_second=int(pixels_per_second),
            content_offset_x=content_offset_x,
        )
        lane.set_projection(projection)

    def _playhead_for_tab(self, tab: ProjectTabState) -> Time:
        """Return the tab's current exact Program position."""

        try:
            target = self._target_for_tab(tab)
            projection = self._command_router._projection.tab_projection(
                target
            )
        except (RuntimeError, ValueError):
            return Time.zero()
        if projection is None:
            return Time.zero()
        return projection.playhead

    def _dispatch_clip_transform(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        transform: object,
    ) -> WorkspaceCommandResult | None:
        return self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_TRANSFORM,
            SetClipTransformCommandPayload(str(clip_id), transform),
        )

    def _dispatch_clip_opacity(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        opacity: object,
    ) -> WorkspaceCommandResult | None:
        return self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_OPACITY,
            SetClipOpacityCommandPayload(str(clip_id), opacity),
        )

    def _dispatch_clip_mirror(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        mirror_horizontal: object,
    ) -> WorkspaceCommandResult | None:
        """Submit one horizontal mirror toggle as exactly one transaction."""

        if not isinstance(mirror_horizontal, bool):
            return None
        return self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_MIRROR,
            SetClipMirrorCommandPayload(str(clip_id), mirror_horizontal),
        )

    def _dispatch_clip_speed(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        speed: object,
    ) -> WorkspaceCommandResult | None:
        """Submit one exact Clip speed as exactly one transaction."""

        if not isinstance(speed, Fraction):
            return None
        return self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_SPEED,
            SetClipSpeedCommandPayload(str(clip_id), speed),
        )

    def _dispatch_freeze_frame(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        duration: object,
    ) -> WorkspaceCommandResult | None:
        """Insert one freeze frame at the tab's accepted Program position."""

        if not isinstance(duration, Time):
            return None
        return self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_CREATE_FREEZE_FRAME,
            CreateFreezeFrameCommandPayload(
                str(clip_id),
                self._keyframe_program_time(runtime),
                duration,
            ),
        )

    def _dispatch_clip_blend_mode(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        mode: object,
    ) -> WorkspaceCommandResult | None:
        if not isinstance(mode, ClipBlendMode):
            return None
        return self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_BLEND_MODE,
            SetClipBlendModeCommandPayload(str(clip_id), mode),
        )

    def _keyframe_program_time(self, runtime: _TabRuntime) -> Time:
        """Return the tab's current exact Program position for a keyframe."""

        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime:
            return Time.zero()
        return self._playhead_for_tab(tab)

    def _on_keyframe_parameter_selected(
        self,
        runtime: _TabRuntime,
        parameter: object,
    ) -> None:
        """Remember the Inspector's parameter choice as session-only state."""

        if not isinstance(parameter, AnimatableParameter):
            return
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        self._keyframe_parameter_by_tab[runtime.tab_id] = parameter
        self._keyframe_selection_by_tab.pop(runtime.tab_id, None)
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is None:
            return
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            return
        self._refresh_clip_keyframe_editor(runtime, tab, clip_id)

    def _on_keyframe_navigate(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        parameter: object,
        forward: object,
    ) -> None:
        """Seek to the previous/next visible point of the current parameter.

        Navigation is presentation-only: it moves the playhead and never writes
        Project state. At a boundary the position is kept unchanged instead of
        jumping to another parameter or Clip.
        """

        if not isinstance(parameter, AnimatableParameter):
            return
        if not isinstance(forward, bool):
            return
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime or tab is None:
            return
        clip_id_text = str(clip_id)
        self._keyframe_parameter_by_tab[runtime.tab_id] = parameter
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return
        current = self._playhead_for_tab(tab)
        projection = build_clip_keyframe_projection_for_clip(
            project,
            clip_id_text,
            project_revision=tab.project_revision,
            program_time=current,
            selected_parameter=parameter,
        )
        if projection is None:
            return
        state = projection.parameter(parameter)
        candidates = (
            [point for point in state.points if point.program_time > current]
            if forward
            else [
                point
                for point in state.points
                if point.program_time < current
            ]
        )
        if not candidates:
            return
        target = (
            min(candidates, key=lambda point: point.program_time)
            if forward
            else max(candidates, key=lambda point: point.program_time)
        )
        self._keyframe_selection_by_tab[runtime.tab_id] = (
            clip_id_text,
            target.keyframe_id,
        )
        self._accept_keyframe_navigation(runtime, tab, target.program_time)
        self._refresh_clip_keyframe_editor(runtime, tab, clip_id_text)

    def _accept_keyframe_navigation(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        at: Time,
    ) -> None:
        """Move the accepted Program position to a keyframe navigation target.

        This is the same accepted interaction position the transport publishes;
        it does not write Project, history, dirty or revision. The transport is
        still asked to seek when a preview runtime exists so audible/video
        playback follows the navigation.
        """

        try:
            target = self._target_for_tab(tab)
        except (RuntimeError, ValueError):
            return
        self._command_router.update_interaction(target=target, playhead=at)
        self._dispatch_preview_seek(runtime, at)

    def _on_lane_point_selected(
        self,
        runtime: _TabRuntime,
        keyframe_id: object,
    ) -> None:
        """Remember the lane's selected point and mirror it in the Inspector."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is None:
            return
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            return
        text = str(keyframe_id)
        if not text:
            self._keyframe_selection_by_tab.pop(runtime.tab_id, None)
        else:
            self._keyframe_selection_by_tab[runtime.tab_id] = (clip_id, text)
        self._refresh_clip_keyframe_editor(runtime, tab, clip_id)

    def _on_lane_move_committed(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        keyframe_id: object,
        at: object,
    ) -> None:
        """Submit a lane drop as one move command against the edit frame grid."""

        if not isinstance(at, Time):
            return
        parameter = self._keyframe_parameter_by_tab.get(runtime.tab_id)
        if parameter is None:
            return
        self._dispatch_keyframe_command(
            runtime,
            CommandId.EDIT_MOVE_CLIP_KEYFRAME,
            MoveClipKeyframeCommandPayload(
                str(clip_id), parameter, str(keyframe_id), at
            ),
        )

    def _show_canvas_context_menu(
        self,
        runtime: _TabRuntime,
        global_position: object,
    ) -> None:
        """Show the selected object's applicable actions on the Program canvas.

        The menu reuses the window's own ``QAction`` objects (their text and
        their trigger path) and the same command-state projection the Timeline
        toolbar uses, so an explicit activation establishes the Timeline command
        context exactly once. It never changes the selection, never turns the
        click position into a new selection and never lists Track-order
        commands. Dismissing the menu returns the keyboard to the canvas; an
        activation transfers command ownership to the Timeline, which is the
        documented rule for every explicit Toolbar-style entry.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if runtime is not self._current_runtime():
            return
        canvas = runtime.preview_panel.preview_canvas_label()
        snapshot = self._command_router.snapshot()
        menu = QMenu(canvas)
        menu.setObjectName("movix-canvas-context-menu")
        entries: dict[object, str] = {}
        for key, object_name in _CANVAS_CONTEXT_ACTION_KEYS:
            action = self._actions[key]
            state = snapshot.state_for(self._action_commands[key])
            enabled, feedback = _timeline_tool_projection(action, state)
            entry = menu.addAction(action.text())
            entry.setObjectName(object_name)
            entry.setEnabled(enabled and state.visible)
            entry.setToolTip(feedback)
            entry.setStatusTip(feedback)
            entries[entry] = key
        activated: list[str] = []

        def _on_triggered(entry: object) -> None:
            key = entries.get(entry)
            if key is None:
                return
            activated.append(key)
            # Close the popup before running the command: the activation itself
            # happens once the popup released its grab and focus.
            menu.close()

        def _on_closed() -> None:
            if runtime.canvas_context_menu is menu:
                runtime.canvas_context_menu = None
            # Exactly one canvas menu is ever alive: a closed popup is dropped
            # so it can neither be found nor re-activated after the fact.
            menu.deleteLater()
            if activated:
                # The popup still owns the focus and the active grab while it is
                # closing, so the Timeline command context is established once
                # the popup is really gone.
                key = activated[0]
                QTimer.singleShot(
                    0,
                    lambda: self._activate_canvas_context_action(runtime, key),
                )
                return
            try:
                canvas.setFocus(Qt.FocusReason.PopupFocusReason)
            except RuntimeError:  # pragma: no cover - control already deleted
                return
        menu.triggered.connect(_on_triggered)
        menu.aboutToHide.connect(_on_closed)
        runtime.canvas_context_menu = menu
        # The canvas owns this interaction, so it must be the widget the popup
        # returns the keyboard to when it closes. Qt restores focus to whoever
        # owned it when the popup was shown; without this the dismissal could
        # hand the keyboard back to the Timeline after an earlier explicit
        # command activation.
        canvas.setFocus(Qt.FocusReason.PopupFocusReason)
        menu.popup(global_position)

    def _activate_canvas_context_action(
        self,
        runtime: _TabRuntime,
        key: str,
    ) -> None:
        """Run one canvas context action after the popup released its grab.

        The activation establishes the Timeline command context exactly like a
        Timeline tool button (finish the focused field's commit boundary, move
        the keyboard into the Timeline, re-project the command state), then
        fires the shared ``QAction``. When the strict focus-local projection is
        off only because the input ownership moved, the explicit click still
        runs the action, which is the same rule the Timeline toolbar uses; every
        other reason (lock, modal, drag, save, structure) keeps it inert and
        reports the command's own reason instead.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if key not in self._action_commands:
            return
        if not self._prepare_timeline_tool(runtime, key):
            return
        snapshot = self._command_router.snapshot()
        self._project_actions(snapshot)
        action = self._actions[key]
        state = snapshot.state_for(self._action_commands[key])
        if action.isEnabled():
            action.trigger()
            return
        if state.visible and state.reason_code in (
            _TIMELINE_EDIT_TOOL_OWNERSHIP_REASONS
        ):
            action.triggered.emit()
            return
        self.statusBar().showMessage(
            action.statusTip() or action.text().replace("&", ""),
            5_000,
        )

    def _on_inline_keyframe_toggle(
        self,
        runtime: _TabRuntime,
        parameter: object,
        keyframe_id: object,
    ) -> WorkspaceCommandResult | None:
        """Add or delete one point from the parameter's inline entry.

        The entry is a view of the existing keyframe state: the parameter
        becomes the Inspector's current parameter, a present point identity
        deletes that point, and otherwise a point is added at the current
        accepted Program time holding the parameter's evaluated value. Both
        branches go through the existing keyframe commands, so there is no
        automatic keyframe on any value edit and no second keyframe owner.
        """

        if not isinstance(parameter, AnimatableParameter):
            return None
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime or tab is None:
            return None
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            return None
        self._keyframe_parameter_by_tab[runtime.tab_id] = parameter
        self._keyframe_selection_by_tab.pop(runtime.tab_id, None)
        if isinstance(keyframe_id, str) and keyframe_id:
            return self._dispatch_keyframe_command(
                runtime,
                CommandId.EDIT_REMOVE_CLIP_KEYFRAME,
                RemoveClipKeyframeCommandPayload(
                    clip_id, parameter, keyframe_id
                ),
            )
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return None
        projection = build_clip_keyframe_projection_for_clip(
            project,
            clip_id,
            project_revision=tab.project_revision,
            program_time=self._playhead_for_tab(tab),
            selected_parameter=parameter,
        )
        if projection is None:
            return None
        value = projection.parameter(parameter).evaluated_value
        return self._dispatch_keyframe_command(
            runtime,
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            AddClipKeyframeCommandPayload(
                clip_id,
                parameter,
                self._keyframe_program_time(runtime),
                value,
            ),
        )

    def _on_inline_keyframe_navigate(
        self,
        runtime: _TabRuntime,
        parameter: object,
        forward: object,
    ) -> None:
        """Seek to the neighbouring point of one parameter, presentation only."""

        if not isinstance(parameter, AnimatableParameter):
            return
        if not isinstance(forward, bool):
            return
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            return
        self._on_keyframe_navigate(runtime, clip_id, parameter, forward)

    def _on_inline_keyframe_reset(
        self,
        runtime: _TabRuntime,
        parameter: object,
    ) -> None:
        """Confirm and reset one parameter's animation from the inline entry."""

        if not isinstance(parameter, AnimatableParameter):
            return
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            return
        self._confirm_keyframe_reset(runtime, clip_id, parameter)

    def _on_canvas_alignment_requested(
        self,
        runtime: _TabRuntime,
        alignment: object,
    ) -> WorkspaceCommandResult | None:
        """Align one selected object's visible box on the Program canvas.

        The offset comes from the shared composition geometry (the same
        projection the monitor overlay draws), so the UI never duplicates the
        composition math. The submission reuses the existing Transform path and
        therefore the existing explicit keyframe policy: an animated position
        updates the point on this frame or is refused without an automatic
        keyframe, and an already aligned object produces no history entry.
        """

        if not isinstance(alignment, ClipAlignment):
            return None
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime or tab is None:
            return None
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            self.statusBar().showMessage(
                self.tr("Select one video Clip to align it on the canvas."),
                5_000,
            )
            return None
        projection = runtime.preview_panel.clip_compositing_projection()
        if projection is None or projection.clip_id != clip_id:
            return None
        # The Clip-local instant comes from the same projection the keyframe
        # Inspector already derives for this Clip, so the Crop entries that
        # participate here are exactly the ones the Program picture uses.
        keyframes = runtime.preview_panel.clip_keyframe_projection()
        if keyframes is None or keyframes.clip_id != clip_id:
            return None
        target = alignment_transform(
            projection, alignment, local_time=keyframes.local_time
        )
        if isinstance(target, str):
            self.statusBar().showMessage(
                self._clip_alignment_reason_text(target), 5_000
            )
            return None
        if target == projection.transform:
            # Already aligned: no command and no history entry.
            return None
        return self._dispatch_keyframe_value(
            runtime,
            clip_id,
            AnimatableParameter.POSITION,
            PositionValue(target.position_x, target.position_y),
        )

    def _on_frame_size_requested(
        self,
        runtime: _TabRuntime,
        mode: object,
    ) -> WorkspaceCommandResult | None:
        """Fit or fill the selected video Clip's picture to the canvas.

        This is an explicit absolute frame-size operation on the Clip its own
        Inspector owns, so it reuses the existing batch Transform command and
        its policy instead of inventing a second command: one atomic
        submission, one history entry, one Undo. The basis is the object's
        visible box on the current Program frame (the same Crop-aware,
        rotation-aware geometry the canvas draws); rotation, Crop, effects,
        opacity, mirror and existing keyframes are preserved, and an animated
        parameter is only rewritten through a keyframe that already sits on
        this frame.
        """

        if not isinstance(mode, ClipFitMode):
            return None
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        clip_id = self._current_single_clip_id(runtime)
        if clip_id is None:
            self.statusBar().showMessage(
                self.tr("Select one video Clip to fit it to the frame."),
                5_000,
            )
            return None
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is None:
            return None
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return None
        selection = build_canvas_selection_projection(
            project,
            selected_clip_ids=(clip_id,),
            primary_clip_id=clip_id,
            program_time=self._playhead_for_tab(tab),
            project_revision=tab.project_revision,
        )
        plan = plan_batch_transform(selection, BatchFitGesture(mode))
        if isinstance(plan, str):
            self.statusBar().showMessage(
                self._batch_transform_reason_text(plan), 5_000
            )
            return None
        result = self._dispatch_batch_transform(runtime, plan)
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            self.statusBar().showMessage(
                self.tr("Fitted the clip to the frame.")
                if mode is ClipFitMode.FIT
                else self.tr("Filled the frame with the clip."),
                5_000,
            )
        return result

    def _clip_alignment_reason_text(self, reason: str) -> str:
        """Translate one alignment refusal reason into explicit user text."""

        messages = {
            CLIP_ALIGNMENT_NOT_VISIBLE: self.tr(
                "This object is not visible on the canvas, so it cannot be "
                "aligned."
            ),
            CLIP_ALIGNMENT_POSITION_OUT_OF_RANGE: self.tr(
                "The aligned position would be outside the supported transform "
                "range. Reduce the scale or move the object first."
            ),
        }
        text = messages.get(reason)
        if text is None:
            return self.tr("The alignment was refused.")
        return text

    def _on_animation_preset_requested(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        preset: object,
        duration_frames: object,
    ) -> WorkspaceCommandResult | None:
        """Submit one animation preset as a single atomic keyframe batch."""

        if not isinstance(preset, ClipAnimationPreset):
            return None
        if isinstance(duration_frames, bool) or not isinstance(
            duration_frames, int
        ):
            return None
        if duration_frames <= 0:
            return None
        clip_id_text = str(clip_id)
        if self._current_single_clip_id(runtime) != clip_id_text:
            return None
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_APPLY_CLIP_ANIMATION_PRESET,
            ApplyClipAnimationPresetCommandPayload(
                clip_id_text, preset, duration_frames
            ),
        )
        if result is None:
            return None
        if result.status is CommandResultStatus.EXECUTED:
            runtime.preview_panel.show_animation_preset_feedback("")
            return result
        runtime.preview_panel.show_animation_preset_feedback(
            self._animation_preset_reason(result)
        )
        return result

    def _animation_preset_reason(self, result: WorkspaceCommandResult) -> str:
        """Return the stable planner reason behind one refused preset."""

        rejection = result.command_rejection
        if rejection is not None:
            for key, value in rejection.details:
                if key == "reason" and isinstance(value, str):
                    return value
        error = result.owner_error
        if error is not None:
            for key, value in error.details:
                if key == "cause_code" and isinstance(value, str):
                    return value
            if error.code:
                return error.code
        return "clip_animation_preset_refused"

    def _dispatch_keyframe_value(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        parameter: object,
        value: object,
    ) -> WorkspaceCommandResult | None:
        """Submit one Inspector value against the existing animation policy.

        When the current frame carries a keyframe the value updates that point;
        when the parameter is animated but the frame has no point there is no
        auto-key, so the submission is refused with an explicit reason instead
        of silently creating a point or rewriting the hidden static value.
        """

        if not isinstance(parameter, AnimatableParameter):
            return None
        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime or tab is None:
            return None
        clip_id_text = str(clip_id)
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return None
        projection = build_clip_keyframe_projection_for_clip(
            project,
            clip_id_text,
            project_revision=tab.project_revision,
            program_time=self._playhead_for_tab(tab),
            selected_parameter=parameter,
        )
        if projection is None:
            return None
        state = projection.parameter(parameter)
        if state.current_keyframe_id is not None:
            return self._dispatch_keyframe_command(
                runtime,
                CommandId.EDIT_UPDATE_CLIP_KEYFRAME,
                UpdateClipKeyframeCommandPayload(
                    clip_id_text,
                    parameter,
                    state.current_keyframe_id,
                    value,
                ),
            )
        if state.is_animated:
            self._show_keyframe_blocked_message(
                runtime, "clip_keyframe_no_auto_key"
            )
            self._refresh_clip_keyframe_editor(runtime, tab, clip_id_text)
            return None
        return self._dispatch_static_compositing_value(
            runtime, clip_id_text, parameter, value
        )

    def _dispatch_static_compositing_value(
        self,
        runtime: _TabRuntime,
        clip_id: str,
        parameter: AnimatableParameter,
        value: object,
    ) -> WorkspaceCommandResult | None:
        """Write a non-animated parameter through the existing static command."""

        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is None:
            return None
        try:
            project = self._project_for_tab(tab)
            clip = project.timeline.get_clip(clip_id)
        except (RuntimeError, CoreError):
            return None
        compositing = clip.compositing
        if compositing is None:
            return None
        transform = compositing.transform
        if parameter is AnimatableParameter.POSITION:
            assert isinstance(value, PositionValue)
            transform = replace(
                transform, position_x=value.x, position_y=value.y
            )
            return self._dispatch_clip_transform(runtime, clip_id, transform)
        if parameter is AnimatableParameter.SCALE:
            assert isinstance(value, Fraction)
            return self._dispatch_clip_transform(
                runtime, clip_id, replace(transform, scale=value)
            )
        if parameter is AnimatableParameter.ROTATION:
            assert isinstance(value, Fraction)
            return self._dispatch_clip_transform(
                runtime,
                clip_id,
                replace(transform, rotation_degrees_cw=value),
            )
        assert isinstance(value, Fraction)
        return self._dispatch_clip_opacity(runtime, clip_id, value)

    def _dispatch_keyframe_command(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        result = self._dispatch_clip_compositing(runtime, command_id, payload)
        if (
            result is not None
            and result.status is CommandResultStatus.OWNER_ERROR
        ):
            self._show_keyframe_blocked_message(
                runtime,
                self._keyframe_error_reason(result),
            )
        return result

    def _keyframe_error_reason(self, result: WorkspaceCommandResult) -> str:
        error = result.owner_error
        if error is None:
            return "clip_keyframe_rejected"
        for key, value in error.details:
            if key == "cause_code" and isinstance(value, str):
                return value
        return error.code or "clip_keyframe_rejected"

    def _show_keyframe_blocked_message(
        self,
        runtime: _TabRuntime,
        reason: str,
    ) -> None:
        """Report why a keyframe submission was refused, without writing state."""

        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is None:
            return
        runtime.preview_panel.show_keyframe_feedback(reason)

    def _confirm_keyframe_reset(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        parameter: object,
    ) -> WorkspaceCommandResult | None:
        """Confirm the destructive scope, then reset the parameter atomically.

        The confirmation names the exact parameter and states that every
        keyframe of it will be deleted and the default restored, so the user
        never loses animation without an explicit acknowledgement.
        """

        if not isinstance(parameter, AnimatableParameter):
            return None
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        label = self._keyframe_parameter_label(parameter)
        choice = _MessageDialog.choose(
            self,
            title=self.tr("Reset animation"),
            message=self.tr(
                "Reset {parameter}? Every keyframe of this parameter will be "
                "deleted and its default value restored."
            ).format(parameter=label),
            actions=(
                _DialogAction("cancel", self.tr("Cancel")),
                _DialogAction("reset", self.tr("Reset"), primary=True),
            ),
            default="cancel",
        )
        if choice != "reset":
            return None
        return self._dispatch_keyframe_command(
            runtime,
            CommandId.EDIT_RESET_CLIP_COMPOSITING,
            ResetClipCompositingCommandPayload(
                str(clip_id), (parameter,)
            ),
        )

    def _keyframe_parameter_label(
        self, parameter: AnimatableParameter
    ) -> str:
        return self.tr(
            {
                AnimatableParameter.POSITION: "Position",
                AnimatableParameter.SCALE: "Scale",
                AnimatableParameter.ROTATION: "Rotation",
                AnimatableParameter.OPACITY: "Clip opacity",
            }[parameter]
        )

    def _begin_library_drag(
        self, runtime: _TabRuntime, section: str, tool: str,
    ) -> None:
        if runtime is not self._current_runtime():
            return
        if section not in ("effects", "transitions", "text"):
            return
        self._library_drag = (runtime, runtime.project_revision, section, tool)
        self._set_timeline_escape_shortcut_enabled(False)

    def _library_drop_target(
        self, runtime: _TabRuntime, position: QPointF,
    ) -> _LibraryDropTarget:
        """Resolve the exact Clip/Clip-pair a library drag would receive.

        A hovered but illegal target (locked Track, missing cut partner) is
        reported as rejected instead of silently absent, so the Timeline can
        refuse the position explicitly rather than pretend nothing is there.
        """

        gesture = self._library_drag
        if gesture is None or gesture[0] is not runtime:
            return _LibraryDropTarget()
        if (runtime is not self._current_runtime()
                or runtime.project_revision != gesture[1]):
            return _LibraryDropTarget()
        project = self._current_project_for(runtime)
        if project is None:
            return _LibraryDropTarget()
        _, _, section, tool = gesture
        hits = runtime.timeline.library_drop_hits(position)
        best: tuple[tuple[float, int], _LibraryDropTarget] | None = None
        for clip_id, start_distance, end_distance in hits:
            try:
                track = project.timeline.find_track_for_clip(clip_id)
            except CoreError:
                continue
            clip = next(
                (item for item in track.items if item.id == clip_id), None,
            )
            if clip is None:
                continue
            if section == "effects":
                if start_distance < 0 or end_distance > 0:
                    continue
                if track.locked:
                    return _LibraryDropTarget(
                        rejected_clip_id=clip_id,
                        reason=_DROP_REASON_LOCKED_TRACK,
                    )
                return _LibraryDropTarget(clip_ids=(clip_id,))
            if section != "transitions":
                continue
            if tool == "fade_from_color":
                edge = "start"
            elif tool == "fade_to_color":
                edge = "end"
            else:
                edge = (
                    "start"
                    if abs(start_distance) < abs(end_distance)
                    else "end"
                )
            # Adjacent Clips share the aimed-at cut, so several cards can match
            # the same pointer. A one-sided Fade has one fixed edge, so it ranks
            # by the distance to *that* edge only (start for Fade In, end for
            # Fade Out): on a shared cut the neighbouring Clip's other edge must
            # never win the tie and flip the Fade to the wrong Clip. A Cross
            # Dissolve keeps the cut resolution: nearest edge, and an exact tie
            # means the outgoing side wins.
            if tool == "fade_from_color":
                reach = (abs(start_distance), 0)
            elif tool == "fade_to_color":
                reach = (abs(end_distance), 0)
            else:
                reach = (
                    min(abs(start_distance), abs(end_distance)),
                    0 if edge == "end" else 1,
                )
            if best is not None and reach >= best[0]:
                continue
            if tool == "cross_dissolve":
                if edge == "start":
                    right = clip
                    left = next(
                        (item for item in track.items
                         if item.timeline_range.end
                         == clip.timeline_range.start),
                        None,
                    )
                else:
                    left = clip
                    right = next(
                        (item for item in track.items
                         if item.timeline_range.start
                         == clip.timeline_range.end),
                        None,
                    )
                if left is None or right is None:
                    best = (reach, _LibraryDropTarget(
                        rejected_clip_id=clip_id, edge=edge,
                        reason=_DROP_REASON_NO_ADJACENT_CLIP,
                    ))
                    continue
                clip_ids = (left.id, right.id)
            else:
                clip_ids = (clip.id,)
            if track.locked:
                best = (reach, _LibraryDropTarget(
                    rejected_clip_id=clip_id, edge=edge,
                    reason=_DROP_REASON_LOCKED_TRACK,
                ))
                continue
            best = (reach, _LibraryDropTarget(clip_ids=clip_ids, edge=edge))
        if best is None:
            gesture_section = gesture[2]
            return _LibraryDropTarget(
                reason=(
                    _DROP_REASON_NOT_ON_CUT
                    if gesture_section == "transitions"
                    else _DROP_REASON_NOT_ON_CLIP
                ),
            )
        return best[1]

    def _transition_drop_candidate(
        self,
        runtime: _TabRuntime,
        tool: str,
        target: _LibraryDropTarget,
    ) -> object | None:
        """Resolve the exact transition a drop would commit, as a preview.

        The preview reuses the same declared-position estimate the transition
        inspector shows and the same default duration the drop will use, so the
        highlighted coverage, the cut marker and the committed transition are
        one result. Fresh media admission can still refuse the drop later; the
        Timeline never claims that verification here.
        """

        project = self._current_project_for(runtime)
        panel = runtime.transition_inspection_panel
        if project is None or panel is None:
            return None
        try:
            kind = TransitionKind(tool)
        except ValueError:
            return None
        tried = target.clip_ids or (
            (target.rejected_clip_id,)
            if target.rejected_clip_id is not None else ()
        )
        if not tried:
            return None
        rate = project.sequence.program_settings.edit_rate
        frames, alignment = panel.drop_draft(project, kind, tried)
        estimate = _inspect_transition(
            project, tried, frames, alignment, kind
        )
        anchor = project.timeline.get_clip(tried[0])
        duration = Time.frames(frames, rate)
        accepted = (
            target.rejected_clip_id is None
            and estimate.reason is None
            and estimate.requested_range is not None
        )
        if accepted:
            candidate_start = estimate.requested_range.start
            candidate_duration = estimate.requested_range.duration
        else:
            # Show where the refused drop would land instead of hiding it: a
            # drop that exceeds the handles or the cut must read as refused.
            if kind is TransitionKind.FADE_FROM_COLOR:
                candidate_start = anchor.timeline_range.start
            elif kind is TransitionKind.CROSS_DISSOLVE and len(tried) == 2:
                cut = project.timeline.get_clip(tried[0]).timeline_range.end
                candidate_start = max(
                    Time.zero(), cut - Time.frames(frames // 2, rate)
                )
            else:
                candidate_start = max(
                    Time.zero(), anchor.timeline_range.end - duration
                )
            candidate_duration = duration
        label = runtime.workspace_layout.library.drag_label(tool)
        cut = (
            project.timeline.get_clip(tried[0]).timeline_range.end
            if kind is TransitionKind.CROSS_DISSOLVE and len(tried) == 2
            else None
        )
        return _TransitionDropCandidate(
            candidate_start,
            candidate_duration,
            accepted,
            f"{label}  {frames}f",
            target.edge or (
                "start" if kind is TransitionKind.FADE_FROM_COLOR else "end"
            ),
            anchor.id,
            cut,
        )

    def _update_library_drag(
        self, runtime: _TabRuntime, position: QPointF,
    ) -> None:
        gesture = self._library_drag
        if (gesture is None or gesture[0] is not runtime
                or runtime is not self._current_runtime()
                or runtime.project_revision != gesture[1]):
            self._cancel_library_drag(runtime)
            return
        runtime.timeline.update_library_drag_pointer(position)
        if self._media_drag_preview.name_text == "":
            label = runtime.workspace_layout.library.drag_label(gesture[3])
            self._media_drag_preview.begin_library(label, position)
        else:
            self._media_drag_preview.show_at(position)
        if gesture[2] == "text":
            placement = self._graphics_drop_placement(runtime, position)
            runtime.workspace_layout.library.set_drop_allowed(
                placement is not None
            )
            if placement is None:
                runtime.timeline.show_library_drop_target(None)
            else:
                runtime.timeline.show_graphics_drop_target(*placement)
                self._media_drag_preview.hide_preview()
            return
        target = self._library_drop_target(runtime, position)
        runtime.workspace_layout.library.set_drop_allowed(bool(target.clip_ids))
        if gesture[2] == "transitions":
            candidate = self._transition_drop_candidate(
                runtime, gesture[3], target
            )
            runtime.timeline.show_transition_drop_candidate(candidate)
            runtime.timeline.show_library_drop_target(None)
            if candidate is not None and bool(target.clip_ids):
                self._media_drag_preview.hide_preview()
            return
        runtime.timeline.show_transition_drop_candidate(None)
        runtime.timeline.show_library_drop_target(
            target.clip_ids[0] if target.clip_ids
            else target.rejected_clip_id,
            rejected=bool(target.rejected_clip_id),
        )
        if target.clip_ids:
            self._media_drag_preview.hide_preview()

    def _cancel_library_drag(self, runtime: _TabRuntime) -> None:
        if self._library_drag is not None and self._library_drag[0] is runtime:
            self._library_drag = None
            self._set_timeline_escape_shortcut_enabled(True)
            self._media_drag_preview.release()
        runtime.timeline.update_library_drag_pointer(None)
        runtime.timeline.show_library_drop_target(None)
        runtime.timeline.show_transition_drop_candidate(None)
        # A finished, refused or cancelled gesture always returns the library's
        # pointer and hint to their resting state instead of leaving the last
        # in-flight target state behind.
        runtime.workspace_layout.library.clear_drop_feedback()

    def _graphics_drop_placement(
        self, runtime: _TabRuntime, position: QPointF,
    ) -> tuple[str | None, Time, Time] | None:
        placement = runtime.timeline.graphics_drop_position(position)
        project = self._current_project_for(runtime)
        panel = runtime.graphics_panel
        if placement is None or project is None or panel is None:
            return None
        track_id, at = placement
        duration = panel.creation_duration()
        if track_id is not None:
            track = next((item for item in project.timeline.graphics_tracks
                          if item.id == track_id), None)
            if track is None or track.locked:
                return None
            if any(item.timeline_range.start < at + duration
                   and item.timeline_range.end > at
                   for item in track.graphics.objects):
                return None
        return track_id, at, duration

    def _release_library_drag(
        self, runtime: _TabRuntime, position: QPointF,
    ) -> None:
        gesture = self._library_drag
        if gesture is not None and gesture[2] == "text":
            self._release_graphics_drop(runtime, position, gesture)
            self._cancel_library_drag(runtime)
            return
        target = self._library_drop_target(runtime, position)
        selected = target.clip_ids
        reason = target.reason
        self._cancel_library_drag(runtime)
        if gesture is None:
            return
        if not selected:
            # A refused drop always names what was wrong: a legal-looking hover
            # must never end in "nothing happened".
            runtime.workspace_layout.library.show_drop_rejected(reason)
            return
        _, _, section, tool = gesture
        self._publish_timeline_selection(runtime, selected)
        if section == "effects":
            self._dispatch_effect_command(
                runtime, CommandId.EDIT_ADD_CLIP_EFFECT,
                AddClipEffectCommandPayload(selected[0], ClipEffectKind(tool)),
            )
            self._show_library_tool(runtime, section, tool)
        else:
            self._show_library_tool(runtime, section, tool)
            panel = runtime.transition_inspection_panel
            # Reveal synchronously before starting admission: a later page
            # switch must not cancel the newly armed media subscription.
            runtime.program_settings_panel.inspector.reveal(panel.alignment)
            panel.apply_drop()

    def _release_graphics_drop(
        self, runtime: _TabRuntime, position: QPointF,
        gesture: tuple[_TabRuntime, object, str, str],
    ) -> None:
        if (gesture[0] is not runtime or runtime is not self._current_runtime()
                or runtime.project_revision != gesture[1]):
            return
        placement = self._graphics_drop_placement(runtime, position)
        project = self._current_project_for(runtime)
        if placement is None or project is None:
            return
        track_id, at, _ = placement
        name = None
        if track_id is None:
            track_id = f"graphics-{uuid4().hex}"
            name = f"Graphics {len(project.timeline.graphics_tracks) + 1}"
        else:
            track = next((track for track in project.timeline.graphics_tracks
                          if track.id == track_id), None)
            if track is None or track.locked:
                return
        panel = runtime.graphics_panel
        if panel is not None:
            self._show_library_tool(runtime, "text", gesture[3])
            panel.create_at(gesture[3], track_id, at, new_track_name=name)

    def _dispatch_effect_add(
        self,
        runtime: _TabRuntime,
        kind: object,
    ) -> WorkspaceCommandResult | None:
        if not isinstance(kind, ClipEffectKind):
            return None
        target = self._current_single_clip_id(runtime)
        if target is None:
            return None
        return self._dispatch_effect_command(
            runtime,
            CommandId.EDIT_ADD_CLIP_EFFECT,
            AddClipEffectCommandPayload(target, kind),
        )

    def _dispatch_effect_command(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        return self._dispatch_clip_compositing(runtime, command_id, payload)

    def _current_single_clip_id(self, runtime: _TabRuntime) -> str | None:
        """Resolve the current single selected Clip for a new effect entry."""

        tab = self._tabs_by_id.get(runtime.tab_id)
        if tab is not runtime:
            return None
        try:
            target = self._target_for_tab(
                next(
                    item
                    for item in self._workspace.observe().tabs
                    if item.tab_id == runtime.tab_id
                )
            )
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError, StopIteration):
            return None
        selection = None if projection is None else projection.interaction.selection
        if selection is None or len(selection.selected_clip_ids) != 1:
            return None
        return selection.selected_clip_ids[0]

    def _toggle_effect_bypass(
        self,
        runtime: _TabRuntime,
        clip_id: object,
        effect_id: object,
        bypassed: object,
    ) -> None:
        """Toggle the session-only monitor comparison bypass for one entry.

        This never dispatches a command: Project, history, dirty, revision,
        selection and the frozen Export plan are untouched. The preview runtime
        re-prepares the current Program frame with the entry skipped, and the
        editor projection shows the explicit bypass scope. Deleting the entry,
        switching Clip or closing the tab clears the stale bypass.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if not isinstance(clip_id, str) or not isinstance(effect_id, str):
            return
        if bypassed:
            self._monitor_bypass_by_tab[runtime.tab_id] = (clip_id, effect_id)
        else:
            self._monitor_bypass_by_tab.pop(runtime.tab_id, None)
        preview_runtime = runtime.preview_runtime
        if preview_runtime is not None and not preview_runtime.is_closed:
            preview_runtime.set_monitor_effect_bypass(
                frozenset({(clip_id, effect_id)})
                if bypassed
                else frozenset()
            )
        tabs = self._workspace.observe().tabs
        tab = next(
            (item for item in tabs if item.tab_id == runtime.tab_id), None
        )
        if tab is not None:
            self._refresh_clip_compositing_editor(runtime, tab)

    def _dispatch_clip_compositing(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        expected_project_revision = runtime.project_revision
        input_method = QApplication.inputMethod()
        if input_method is not None:
            input_method.commit()
        QApplication.processEvents()
        self._publish_qt_interaction()
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            return None
        if tab.project_revision != expected_project_revision:
            # The editor's bound revision is stale; refresh and drop the draft.
            self._refresh_clip_compositing_editor(runtime, tab)
            if command_id is CommandId.EDIT_SET_CLIP_BLEND_MODE:
                runtime.preview_panel.show_blend_mode_feedback(
                    self.tr(
                        "The Project changed before the blend mode could be "
                        "applied. Review the current mode."
                    )
                )
            return None
        target = self._target_for_tab(tab)
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"clip-compositing-invocation-{uuid4().hex}",
                command_id,
                state.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        if result.status is CommandResultStatus.EXECUTED:
            self._sync_from_workspace()
        elif result.status is CommandResultStatus.COMMAND_STATE_STALE:
            self._sync_from_workspace()
        if command_id is CommandId.EDIT_SET_CLIP_BLEND_MODE:
            if result.status is CommandResultStatus.EXECUTED:
                runtime.preview_panel.show_blend_mode_feedback("")
            elif result.status is CommandResultStatus.COMMAND_STATE_STALE:
                runtime.preview_panel.show_blend_mode_feedback(
                    self.tr(
                        "The Project changed before the blend mode could be "
                        "applied. Review the current mode."
                    )
                )
            else:
                runtime.preview_panel.show_blend_mode_feedback(
                    self.tr(
                        "Blend mode could not be applied. Check the track "
                        "lock and project revision."
                    )
                )
        if command_id in {
            CommandId.EDIT_SET_CLIP_SPEED,
            CommandId.EDIT_CREATE_FREEZE_FRAME,
        }:
            if result.status is CommandResultStatus.EXECUTED:
                runtime.preview_panel.show_time_map_feedback("")
            else:
                self._refresh_clip_compositing_editor(runtime, tab)
                runtime.preview_panel.show_time_map_feedback(
                    self.tr(
                        "The speed or freeze could not be applied. Check the "
                        "track lock, the source handles and the project "
                        "revision."
                    )
                )
        if command_id is CommandId.EDIT_SET_CLIP_MIRROR:
            if result.status is CommandResultStatus.EXECUTED:
                runtime.preview_panel.show_mirror_feedback("")
            elif result.status is CommandResultStatus.COMMAND_STATE_STALE:
                runtime.preview_panel.show_mirror_feedback(
                    self.tr(
                        "The Project changed before the mirror could be "
                        "applied. Review the current mirror."
                    )
                )
            else:
                # Re-project the accepted value so the checkbox never keeps a
                # state the Project rejected.
                self._refresh_clip_compositing_editor(runtime, tab)
                runtime.preview_panel.show_mirror_feedback(
                    self.tr(
                        "The mirror could not be applied. Check the track "
                        "lock and the project revision."
                    )
                )
        if (command_id is CommandId.EDIT_SET_CLIP_AUDIO_FADE
                and runtime.audio_mix_panel is not None
                and result.status is not CommandResultStatus.EXECUTED):
            runtime.audio_mix_panel.discard_drafts()
            runtime.audio_mix_panel.fade_feedback.setText(
                runtime.audio_mix_panel.tr(
                    "The audio fade could not be applied. Check the track "
                    "lock, the Clip length and the project revision."
                )
            )
        if (command_id is CommandId.EDIT_SET_AUDIO_MIX
                and runtime.audio_mix_panel is not None
                and result.status is not CommandResultStatus.EXECUTED):
            # A rejected submission must not leave a field that looks applied.
            runtime.audio_mix_panel.discard_drafts()
            runtime.audio_mix_panel.feedback.setText(
                runtime.audio_mix_panel.tr(
                    "Audio mix could not be applied. Check the track lock, "
                    "source channels and project revision."
                )
            )
        if (command_id in {
            CommandId.EDIT_SET_CLIP_TRANSFORM,
            CommandId.EDIT_SET_CLIP_OPACITY,
        } and result.status is not CommandResultStatus.EXECUTED):
            # Same rule for the numeric text fields: a rejected value reverts to
            # the accepted projection instead of staying visible as if applied.
            # Preview owns the editor, so the call goes through its own API.
            runtime.preview_panel.discard_clip_numeric_drafts()
        if result.status is not CommandResultStatus.EXECUTED:
            # No accepted value arrived, so the rejected candidate must not stay
            # on the monitor. The owning panel has already reverted its field;
            # this reclaims the session-only draft the gesture had published.
            self._clear_monitor_draft(runtime)
        return result

    def _dispatch_transition_request(
        self,
        runtime: _TabRuntime,
        request: object,
    ) -> WorkspaceCommandResult | None:
        """Dispatch one admitted transition action through the unique router."""

        if not isinstance(request, _TransitionCommitRequest):
            return None
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            return None
        if request.action == "add":
            if request.transition is None:
                return None
            command_id = CommandId.EDIT_ADD_TRANSITION
            payload: object = AddTimelineTransitionCommandPayload(
                request.transition, request.expected, request.admission
            )
        elif request.action == "update":
            if request.transition is None:
                return None
            command_id = CommandId.EDIT_UPDATE_TRANSITION
            payload = UpdateTimelineTransitionCommandPayload(
                request.transition, request.expected, request.admission
            )
        elif request.action == "delete":
            if request.transition_id is None:
                return None
            command_id = CommandId.EDIT_DELETE_TRANSITION
            payload = DeleteTimelineTransitionCommandPayload(
                request.transition_id, request.expected
            )
        else:
            return None
        target = self._target_for_tab(tab)
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"transition-command-{uuid4().hex}",
                command_id,
                snapshot.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        self._accept_command_result(result)
        panel = runtime.transition_inspection_panel
        if panel is not None and result.status is not CommandResultStatus.EXECUTED:
            panel.media_status.setText(
                panel.tr(
                    "Transition was not saved. Check the Track lock, media "
                    "state and project revision."
                )
            )
        return result

    # -- Captions ------------------------------------------------------

    def _caption_command_id(self, payload: object) -> object | None:
        mapping = {
            AddCaptionTrackCommandPayload: CommandId.EDIT_ADD_CAPTION_TRACK,
            RemoveCaptionTrackCommandPayload: (
                CommandId.EDIT_REMOVE_CAPTION_TRACK
            ),
            SetMainCaptionTrackCommandPayload: (
                CommandId.EDIT_SET_MAIN_CAPTION_TRACK
            ),
            SetCaptionLanguageCommandPayload: (
                CommandId.EDIT_SET_CAPTION_LANGUAGE
            ),
            SetCaptionStyleCommandPayload: CommandId.EDIT_SET_CAPTION_STYLE,
            ReplaceCaptionFontCommandPayload: (
                CommandId.EDIT_REPLACE_CAPTION_FONT
            ),
            AddCaptionCueCommandPayload: CommandId.EDIT_ADD_CAPTION_CUE,
            SetCaptionCueCommandPayload: CommandId.EDIT_SET_CAPTION_CUE,
            RemoveCaptionCuesCommandPayload: (
                CommandId.EDIT_REMOVE_CAPTION_CUES
            ),
            SplitCaptionCueCommandPayload: CommandId.EDIT_SPLIT_CAPTION_CUE,
            MergeCaptionCuesCommandPayload: CommandId.EDIT_MERGE_CAPTION_CUES,
            CaptionImportCommandPayload: CommandId.CAPTION_IMPORT_COMMIT,
            CaptionSidecarCommandPayload: CommandId.EXPORT_CAPTION_SIDECAR,
        }
        return mapping.get(type(payload))

    def _toggle_media_audition(
        self,
        runtime: QtMediaAuditionRuntime,
        playing: bool,
    ) -> None:
        """Explicit Media-card audition start/stop through the one owner."""

        panel = self._audition_panel(runtime)
        if not playing:
            projection = runtime.stop()
            if panel is not None:
                panel.set_audition_projection(
                    playing=False,
                    position_fraction=0.0,
                    enabled=panel.audition_enabled(),
                )
            return
        source = self._audition_source(runtime)
        if source is None:
            if panel is not None:
                panel.set_audition_projection(
                    playing=False,
                    position_fraction=0.0,
                    enabled=False,
                    rejected=self.tr(
                        "The selected asset has no playable audio stream."
                    ),
                )
            return
        target = source.target
        runtime.toggle(
            asset_id=target.asset_id,
            stream=source.stream,
            media_target=target.media_target,
            media_revision=target.media_revision,
            duration=target.duration,
        )
        self._project_media_audition(runtime)

    def _seek_media_audition(
        self,
        runtime: QtMediaAuditionRuntime,
        fraction: float,
    ) -> None:
        """Seek within the active audition; idle audition ignores the intent."""

        if runtime.owner.status.state.value != "playing":
            return
        source = self._audition_source(runtime)
        if source is None:
            return
        target = source.target
        position = Time.seconds(
            Fraction(fraction) * target.duration.to_fraction()
        )
        runtime.seek(
            asset_id=target.asset_id,
            stream=source.stream,
            media_target=target.media_target,
            media_revision=target.media_revision,
            duration=target.duration,
            position=position,
        )
        self._project_media_audition(runtime)

    def _on_media_audition_selection_changed(
        self,
        runtime: QtMediaAuditionRuntime,
        asset_id: str,
    ) -> None:
        """A different card target revokes the current audition acceptance."""

        target = runtime.owner.status.target
        if target is not None and target.asset_id != asset_id:
            runtime.stop()

    def _audition_panel(self, runtime: QtMediaAuditionRuntime):
        tab_runtime = next(
            (
                value
                for value in self._tabs_by_id.values()
                if value.media_audition_runtime is runtime
            ),
            None,
        )
        if tab_runtime is None or tab_runtime.media_panel_runtime is None:
            return None
        return tab_runtime.media_panel_runtime.panel

    def _audition_source(self, runtime: QtMediaAuditionRuntime):
        tab_runtime = next(
            (
                value
                for value in self._tabs_by_id.values()
                if value.media_audition_runtime is runtime
            ),
            None,
        )
        if tab_runtime is None or tab_runtime.media_panel_runtime is None:
            return None
        asset_id = tab_runtime.media_panel_runtime.selected_asset_id
        project = self._current_project_for(tab_runtime)
        tab = self._tab_for_runtime(tab_runtime)
        if not asset_id or project is None or tab is None:
            return None
        from movix.app import plan_media_audition

        planned = plan_media_audition(
            project,
            tab_id=tab_runtime.tab_id,
            session_id=tab_runtime.session_id,
            asset_id=asset_id,
            media_revision=tab.project_revision,
        )
        if isinstance(planned, MediaAuditionRejection):
            return None
        return planned

    def _project_media_audition(
        self, runtime: QtMediaAuditionRuntime
    ) -> None:
        panel = self._audition_panel(runtime)
        if panel is None:
            return
        projection = runtime.projection()
        panel.set_audition_projection(
            playing=projection.state == "playing",
            position_fraction=projection.position_fraction,
            enabled=panel.audition_enabled(),
            rejected=(
                self.tr("Audition is unavailable: {0}").format(projection.code)
                if projection.code
                else ""
            ),
        )

    _ANIMATION_COMMAND_IDS = {
        "ImportAnimationResourceCommandPayload": (
            "EDIT_IMPORT_ANIMATION_RESOURCE"
        ),
        "RemoveAnimationResourceCommandPayload": (
            "EDIT_REMOVE_ANIMATION_RESOURCE"
        ),
    }

    def _dispatch_animation(
        self,
        runtime: _TabRuntime,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        """Dispatch one animation-resource payload through the Router."""

        command_name = self._ANIMATION_COMMAND_IDS.get(
            type(payload).__name__
        )
        if command_name is None:
            return None
        command_id = getattr(CommandId, command_name)
        result = self._dispatch_clip_compositing(runtime, command_id, payload)
        panel = runtime.animation_sticker_panel
        if panel is not None and result is not None:
            if result.status is CommandResultStatus.EXECUTED:
                panel.report_failure("")
            else:
                panel.report_failure(
                    self.tr(
                        "The animation change was not saved. Check the "
                        "document, its supported features and the project "
                        "revision."
                    )
                )
        return result

    _GRAPHICS_COMMAND_IDS = {
        "AddGraphicsTrackCommandPayload": "EDIT_ADD_GRAPHICS_TRACK",
        "AddGraphicsObjectCommandPayload": "EDIT_ADD_GRAPHICS_OBJECT",
        "SetGraphicsObjectCommandPayload": "EDIT_SET_GRAPHICS_OBJECT",
        "SetGraphicsFadeCommandPayload": "EDIT_SET_GRAPHICS_FADE",
        "SetGraphicsTextAnimationCommandPayload": (
            "EDIT_SET_GRAPHICS_TEXT_ANIMATION"
        ),
        "MoveGraphicsObjectCommandPayload": "EDIT_MOVE_GRAPHICS_OBJECT",
        "TrimGraphicsObjectCommandPayload": "EDIT_TRIM_GRAPHICS_OBJECT",
        "SplitGraphicsObjectCommandPayload": "EDIT_SPLIT_GRAPHICS_OBJECT",
        "DuplicateGraphicsObjectCommandPayload": (
            "EDIT_DUPLICATE_GRAPHICS_OBJECT"
        ),
        "RemoveGraphicsObjectsCommandPayload": "EDIT_REMOVE_GRAPHICS_OBJECTS",
    }

    def _dispatch_graphics(
        self,
        runtime: _TabRuntime,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        """Dispatch one Title/Graphics payload through the single command router.

        The payload type selects the command id, so one helper serves creation,
        editing, Fade, selection-driven structure edits and deletion without a
        second dispatch route. A rejected command keeps the Project untouched and
        reports the structured reason to the panel.
        """

        command_name = self._GRAPHICS_COMMAND_IDS.get(type(payload).__name__)
        if command_name is None:
            return None
        command_id = getattr(CommandId, command_name)
        panel = runtime.graphics_panel
        result = self._dispatch_clip_compositing(runtime, command_id, payload)
        if panel is not None and result is not None:
            if result.status is CommandResultStatus.EXECUTED:
                panel.set_feedback("")
                # A created object becomes the Inspector's selected object.
                # Otherwise the panel keeps projecting the previously selected
                # object and the next Apply would silently edit that one
                # instead of the object the user just created. The existing
                # selection owner also republishes the Timeline envelope, so the
                # new object is selected on both surfaces at once.
                if command_id is CommandId.EDIT_ADD_GRAPHICS_OBJECT:
                    created_id = getattr(
                        getattr(payload, "object", None), "id", None
                    )
                    if isinstance(created_id, str) and created_id:
                        self._on_graphics_object_selected(runtime, created_id)
            else:
                panel.set_feedback(
                    panel.tr(
                        "The graphics change was not saved. Check the Track "
                        "lock, the object overlap, the Fade length and the "
                        "project revision."
                    )
                )
                sticker_panel = runtime.animation_sticker_panel
                if sticker_panel is not None and type(payload).__name__ in (
                    "AddGraphicsObjectCommandPayload",
                    "SetGraphicsObjectCommandPayload",
                    "RemoveGraphicsObjectsCommandPayload",
                ):
                    sticker_panel.report_failure(
                        self.tr(
                            "The sticker change was not saved. Check the Track "
                            "lock, the object overlap, the Fade length and the "
                            "project revision."
                        )
                    )
        return result

    def _dispatch_caption_payload(
        self,
        runtime: _TabRuntime,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        command_id = self._caption_command_id(payload)
        if command_id is None:
            return None
        panel = runtime.caption_panel
        if command_id is CommandId.EXPORT_CAPTION_SIDECAR:
            return self._dispatch_caption_sidecar(runtime, payload)
        result = self._dispatch_clip_compositing(
            runtime, command_id, payload,
        )
        if panel is not None and result is not None and (
            result.status is not CommandResultStatus.EXECUTED
        ):
            panel.set_feedback(
                panel.tr(
                    "The caption change was not saved. Check the Track lock, "
                    "cue overlap and project revision."
                )
            )
        elif panel is not None:
            panel.set_feedback("")
        return result

    def _dispatch_caption_track(
        self,
        runtime: _TabRuntime,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        return self._dispatch_caption_payload(runtime, payload)

    def _dispatch_caption_cue(
        self,
        runtime: _TabRuntime,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        return self._dispatch_caption_payload(runtime, payload)

    def _dispatch_caption_track_rename(
        self,
        runtime: _TabRuntime,
        track_id: str,
        name: str,
    ) -> WorkspaceCommandResult | None:
        return self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_RENAME_TRACK,
            RenameTrackCommandPayload(track_id, name),
        )

    def _dispatch_caption_sidecar(
        self,
        runtime: _TabRuntime,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        if not isinstance(payload, CaptionSidecarCommandPayload):
            return None
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            return None
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"caption-sidecar-{uuid4().hex}",
                CommandId.EXPORT_CAPTION_SIDECAR,
                state.workspace_revision,
                target=self._target_for_tab(tab),
                payload=payload,
            )
        )
        self._accept_command_result(result)
        panel = runtime.caption_panel
        if panel is not None:
            if result.status is CommandResultStatus.EXECUTED:
                panel.set_feedback(
                    panel.tr("SRT sidecar published to {path}").format(
                        path=payload.target_path
                    )
                )
            else:
                panel.set_feedback(
                    panel.tr(
                        "The SRT sidecar was not published. Check the main "
                        "caption track, the target and the project revision."
                    )
                )
        return result

    def _on_caption_cue_selected(
        self,
        runtime: _TabRuntime,
        cue_id: str,
    ) -> None:
        """Session-only cue selection shared by the Inspector list and Timeline.

        ``_TabRuntime.caption_selected_cue_id`` is the single owner of "which
        cue is selected": the Inspector list and the Timeline cue rectangle both
        read it, it never enters Project/history/dirty/revision, and the only
        Program interaction is the existing discrete seek to the cue start.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        runtime.selected_overlay_id = None
        runtime.caption_selected_cue_id = cue_id
        runtime.program_settings_panel.inspector.show_page("captions")
        project = self._current_project_for(runtime)
        if project is None:
            return
        try:
            track = project.timeline.find_track_for_caption_cue(cue_id)
        except Exception:
            return
        panel = runtime.caption_panel
        if panel is not None:
            # A Timeline cue may belong to another Caption Track than the one
            # the Inspector currently projects; show the owning track first so
            # the same cue is highlighted in the list.
            panel.select_track(track.id)
        self._publish_timeline_caption_selection(runtime)
        tab = self._tab_for_runtime(runtime)
        if tab is not None:
            self._refresh_caption_panel(runtime, tab)
        self._refresh_graphics_panel(runtime, tab)
        if track.caption is None:
            return
        for cue in track.caption.cues:
            if cue.id == cue_id:
                self._dispatch_preview_seek(runtime, cue.start)
                return

    def _publish_timeline_caption_selection(self, runtime: _TabRuntime) -> bool:
        """Republish the accepted envelope so the selected cue repaints."""

        tab = self._tab_for_runtime(runtime)
        if tab is None:
            return False
        return self._publish_timeline_render(runtime, tab)

    def _dispatch_caption_cue_edit(
        self,
        runtime: _TabRuntime,
        request: object,
    ) -> WorkspaceCommandResult | None:
        """Commit one Timeline caption cue move/trim through the Router.

        The frozen press correlation is re-validated against the current
        runtime, tab and router revisions *before* the dispatch, so a late
        release, a tab switch or a Project edit made elsewhere can never be
        re-targeted at the latest state. The cue text is read from the current
        Project here, so Qt never owns caption text.
        """

        if not isinstance(request, _CaptionCueEditRequest):
            return None
        correlation = request.correlation
        state = self._workspace.observe()
        if state.status is not WorkspaceStatus.ACTIVE:
            return None
        if state.current_tab_id != correlation.tab_id:
            return None
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == correlation.tab_id
                and item.session_id == correlation.session_id
            ),
            None,
        )
        if tab is None or tab.status is not ProjectTabStatus.READY:
            return None
        if (
            runtime.tab_id != correlation.tab_id
            or runtime.session_id != correlation.session_id
            or runtime.runtime_id != correlation.runtime_id
            or runtime.runtime_generation != correlation.runtime_generation
            or tab.runtime_id != correlation.runtime_id
            or tab.runtime_generation != correlation.runtime_generation
        ):
            return None
        try:
            target = self._target_for_tab(tab)
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError):
            return None
        if projection is None or projection.interaction.timeline_drag_active:
            return None
        snapshot = projection.snapshot
        if (
            snapshot.tab_revision != correlation.tab_revision
            or snapshot.session_revision != correlation.session_revision
            or snapshot.project_revision != correlation.project_revision
        ):
            return None
        project = self._current_project_for(runtime)
        if project is None:
            return None
        if request.kind in ("clip_effect", "transition"):
            return self._dispatch_clip_overlay_edit(runtime, request)
        if getattr(request, "kind", "caption_cue") == "graphics_object":
            return self._dispatch_graphics_object_edit(runtime, request)
        try:
            track = project.timeline.get_track(request.track_id)
            cue = track.get_caption_cue(request.cue_id)
        except Exception:
            return None
        if track.caption is None:
            return None
        result = self._dispatch_caption_payload(
            runtime,
            SetCaptionCueCommandPayload(
                request.track_id,
                request.cue_id,
                cue.text,
                request.start,
                request.duration,
            ),
        )
        if result is not None and result.status is not CommandResultStatus.EXECUTED:
            # Rejected (locked Track, cue overlap, stale revision or frame
            # misalignment): the accepted envelope still holds the pre-drag
            # geometry and the Project/history/dirty/revision are unchanged.
            runtime.timeline._set_caption_cue_rejection_feedback(
                request.visual_key,
                _caption_cue_rejection_code(result) or "caption_cue_rejected",
            )
        return result

    def _commit_audio_level(
        self, runtime: _TabRuntime, request: object,
    ) -> WorkspaceCommandResult | None:
        """Commit one Clip volume-line release as its own transaction.

        Only the dragged Audio Element's level changes; the persisted source
        channel mapping and the Track level travel with it unchanged, exactly
        like a committed Element level in the audio panel.
        """

        if not isinstance(request, _AudioLevelEditRequest):
            return None
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        project = self._current_project_for(runtime)
        if project is None:
            self._clear_monitor_draft(runtime)
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id, session_id=runtime.session_id,
            )
            clip = project.timeline.get_clip(request.clip_id)
            element = clip.element(request.element_id)
            track = project.timeline.get_track(request.track_id)
            version = session.observe().editing.version
        except Exception:
            self._clear_monitor_draft(runtime)
            return None
        if request.level_db == element.mix.level_db:
            # A same-value release is not an edit: no transaction, no history.
            self._clear_monitor_draft(runtime)
            return None
        result = self._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_AUDIO_MIX,
            SetAudioMixCommandPayload(
                version,
                track.id,
                track.audio_level_db,
                clip.id,
                element.id,
                AudioElementMix(request.level_db, element.mix.channels),
            ),
        )
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            # The accepted level replaced the candidate, so the session-only
            # draft is reclaimed instead of stacking a second adjustment on the
            # next Program admission.
            self._clear_monitor_draft(runtime)
        panel = runtime.audio_mix_panel
        if (panel is not None
                and result is not None
                and result.status is not CommandResultStatus.EXECUTED):
            panel.feedback.setText(panel.tr(
                "The Clip volume could not be applied. Check the track lock "
                "and the project revision."
            ))
        return result

    # --------------------------------------------------------- audio loudness
    def _audio_analysis_for(
        self, runtime: _TabRuntime
    ) -> AudioAnalysisOwner | None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        owner = runtime.audio_analysis_owner
        if owner is None or owner.is_closed:
            return None
        return owner

    def _refresh_audio_analysis(self, runtime: _TabRuntime) -> None:
        owner = self._audio_analysis_for(runtime)
        if owner is None or runtime.audio_mix_panel is None:
            return
        runtime.audio_mix_panel.observe_analysis(owner.state)

    def _analyze_audio_loudness(self, runtime: _TabRuntime) -> None:
        """Analyse the selected Audio Element's own Program window."""

        owner = self._audio_analysis_for(runtime)
        if owner is None or runtime.audio_analysis_port is None:
            return
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None:
            return
        panel = runtime.audio_mix_panel
        target_data = None if panel is None else panel.element.currentData()
        if target_data is None:
            owner.reject(
                _AudioAnalysisRejection(
                    "audio_analysis_target_missing",
                    self.tr("Select an Audio Element before analyzing."),
                )
            )
            self._refresh_audio_analysis(runtime)
            return
        coordinator = getattr(runtime.preview_runtime, "coordinator", None)
        window = None
        if coordinator is not None:
            try:
                window = coordinator.audio_analysis_window()
            except (RuntimeError, ValueError):
                window = None
        job = None
        if window is not None:
            try:
                project = self._project_for_tab(tab)
            except RuntimeError:
                project = None
            if project is not None:
                job = plan_element_loudness_job(
                    project,
                    window,
                    clip_id=target_data[0],
                    element_id=target_data[1],
                )
        if job is None:
            owner.reject(
                _AudioAnalysisRejection(
                    "audio_analysis_unavailable",
                    self.tr(
                        "Loudness analysis needs a ready Program preview for "
                        "this tab."
                    ),
                )
            )
            self._refresh_audio_analysis(runtime)
            return
        if isinstance(job, _AudioAnalysisRejection):
            owner.reject(job)
            self._refresh_audio_analysis(runtime)
            return
        request_id = owner.begin(job, revision=tab.project_revision)
        runtime.audio_analysis_job = job
        self._refresh_audio_analysis(runtime)
        runtime.audio_analysis_port.submit(request_id, job)

    def _cancel_audio_loudness_analysis(self, runtime: _TabRuntime) -> None:
        owner = self._audio_analysis_for(runtime)
        if owner is None:
            return
        owner.cancel()
        if runtime.audio_analysis_port is not None:
            runtime.audio_analysis_port.cancel()
        runtime.audio_analysis_job = None
        self._refresh_audio_analysis(runtime)

    def _propose_audio_normalization(
        self, runtime: _TabRuntime, target_lufs: object
    ) -> None:
        owner = self._audio_analysis_for(runtime)
        if owner is None:
            return
        if not owner.is_current(runtime.project_revision):
            self._refresh_audio_analysis(runtime)
            if runtime.audio_mix_panel is not None:
                runtime.audio_mix_panel.normalization_feedback.setText(
                    self.tr(
                        "The measurement belongs to an older Project state. "
                        "Analyze the Element again before normalizing."
                    )
                )
            return
        try:
            owner.propose(target_lufs)
        except (ValueError, TypeError) as error:
            if runtime.audio_mix_panel is not None:
                runtime.audio_mix_panel.normalization_feedback.setText(
                    str(error)
                )
            return
        self._refresh_audio_analysis(runtime)

    def _accept_audio_normalization(
        self, runtime: _TabRuntime, proposal: object
    ) -> None:
        """Commit one explicit normalization as one Element-level transaction."""

        owner = self._audio_analysis_for(runtime)
        if owner is None:
            return
        state = owner.state
        target = state.target
        if (
            target is None
            or not getattr(proposal, "can_accept", False)
            or not owner.is_current(runtime.project_revision)
        ):
            # A stale measurement (another revision, or a withdrawn request) is
            # never applied: the user has to analyse the current Project again.
            # The projection runs first so the explanation is not then cleared
            # by the (empty) analysis state.
            self._refresh_audio_analysis(runtime)
            if runtime.audio_mix_panel is not None:
                runtime.audio_mix_panel.normalization_feedback.setText(
                    self.tr(
                        "The measurement belongs to an older Project state. "
                        "Analyze the Element again before normalizing."
                    )
                )
            return
        try:
            project = self._project_for_tab(
                next(
                    item
                    for item in self._workspace.observe().tabs
                    if item.tab_id == runtime.tab_id
                    and item.session_id == runtime.session_id
                )
            )
            clip = project.timeline.get_clip(target.clip_id)
            element = clip.element(target.element_id)
        except (RuntimeError, StopIteration, AttributeError, KeyError):
            self._refresh_audio_analysis(runtime)
            return
        track = project.timeline.get_track(
            project.timeline.find_track_for_clip(clip.id).id
        )
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        ).observe()
        if session.editing is None:  # pragma: no cover - defensive
            return
        payload = SetAudioMixCommandPayload(
            session.editing.version,
            track.id,
            track.audio_level_db,
            clip.id,
            element.id,
            AudioElementMix(
                proposal.resulting_level_db,
                element.mix.channels,
                element.mix.effects,
            ),
        )
        result = self._dispatch_clip_compositing(
            runtime, CommandId.EDIT_SET_AUDIO_MIX, payload,
        )
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            # The accepted level is now the Project truth: the measurement it was
            # derived from no longer describes the Element, so the measurement,
            # its offer and any in-flight request are withdrawn together.
            current = self._workspace.observe()
            tab_state = next(
                (
                    item
                    for item in current.tabs
                    if item.tab_id == runtime.tab_id
                    and item.session_id == runtime.session_id
                ),
                None,
            )
            owner.apply_revision(
                tab_state.project_revision
                if tab_state is not None
                else runtime.project_revision + 1
            )
        self._refresh_audio_analysis(runtime)

    def _focus_transition_duration(
        self, runtime: _TabRuntime, kind: str, identity: str,
    ) -> None:
        """Reveal the one duration editor for a double-clicked transition."""

        if kind != "transition":
            return
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        self._on_clip_overlay_selected(runtime, kind, identity)
        panel = runtime.transition_inspection_panel
        if panel is None:
            return
        panel.duration.setFocus(Qt.FocusReason.OtherFocusReason)
        panel.duration.selectAll()

    def _on_effect_inspector_selection(
        self, runtime: _TabRuntime, clip_id: object, effect_id: object,
    ) -> None:
        """Project the Inspector's selected effect onto its timeline bar."""
        if runtime is not self._current_runtime():
            return
        if not isinstance(clip_id, str) or not isinstance(effect_id, str):
            return
        identity = _effect_overlay_identity(clip_id, effect_id)
        if identity not in runtime.effect_overlay_targets:
            return
        runtime.selected_overlay_id = identity
        self._publish_timeline_caption_selection(runtime)

    def _on_clip_overlay_selected(
        self, runtime: _TabRuntime, kind: str, identity: str,
    ) -> None:
        project = self._current_project_for(runtime)
        if project is None:
            return
        if kind == "clip_effect":
            target = runtime.effect_overlay_targets.get(identity)
            if target is None:
                return
            clip = project.timeline.get_clip(target[0])
            effect_id = target[1]
            self._publish_timeline_selection(runtime, (clip.id,))
            runtime.program_settings_panel.inspector.show_page("effects")
            runtime.preview_panel.effects_panel().select_effect(effect_id)
        else:
            transition = next((item for item in project.timeline.transitions
                               if item.id == identity), None)
            if transition is None:
                return
            selected = (transition.left_clip_id,)
            if transition.right_clip_id is not None:
                selected += (transition.right_clip_id,)
            self._publish_timeline_selection(runtime, selected)
            runtime.program_settings_panel.inspector.show_page("transitions")
            panel = runtime.transition_inspection_panel
            index = panel.kind.findData(transition.kind.value)
            if index >= 0:
                panel.kind.setCurrentIndex(index)
        runtime.selected_overlay_id = identity
        self._publish_timeline_caption_selection(runtime)

    def _dispatch_clip_overlay_edit(
        self, runtime: _TabRuntime, request: _CaptionCueEditRequest,
    ) -> WorkspaceCommandResult | None:
        project = self._current_project_for(runtime)
        if project is None:
            return None
        if request.kind == "clip_effect":
            target = runtime.effect_overlay_targets.get(request.cue_id)
            if target is None:
                return None
            clip = project.timeline.get_clip(target[0])
            return self._dispatch_effect_command(
                runtime, CommandId.EDIT_SET_CLIP_EFFECT_RANGE,
                SetClipEffectRangeCommandPayload(
                    clip.id, target[1],
                    TimeRange(request.start - clip.timeline_range.start, request.duration),
                ),
            )
        transition = next((item for item in project.timeline.transitions
                           if item.id == request.cue_id), None)
        if transition is None:
            return None
        rate = project.sequence.program_settings.edit_rate
        frames = request.duration.to_fraction() / rate.frame_duration.to_fraction()
        if frames.denominator != 1:
            return None
        frames = int(frames)
        offset = 0
        if transition.is_two_clip:
            cut = project.timeline.get_clip(transition.left_clip_id).timeline_range.end
            pre = int((cut - request.start).to_fraction() / rate.frame_duration.to_fraction())
            base_pre = (frames if transition.alignment is TransitionAlignment.BEFORE_CUT
                        else 0 if transition.alignment is TransitionAlignment.AFTER_CUT
                        else frames // 2)
            offset = base_pre - pre
        candidate = replace(transition, duration_frames=frames, offset_frames=offset)
        panel = runtime.transition_inspection_panel
        runtime.program_settings_panel.inspector.reveal(panel.alignment)
        panel.submit_timeline_transition(candidate)
        return None

    def _dispatch_graphics_object_edit(
        self,
        runtime: _TabRuntime,
        request: object,
    ) -> WorkspaceCommandResult | None:
        """Commit one Timeline graphics object move/trim through the Router.

        The Timeline gesture and the Inspector share the same graphics editing
        commands, so a drag produces exactly one transaction, one history entry
        and the same structured rejection (locked Track, object overlap, Fade
        capacity, stale revision) as the Inspector path. The correlation was
        already re-validated by the caller before this branch.
        """

        project = self._current_project_for(runtime)
        if project is None:
            return None
        try:
            item = project.timeline.get_graphics_object(request.cue_id)
        except Exception:
            return None
        if request.mode == "move":
            if item.timeline_range.start == request.start:
                return None
            payload: object = MoveGraphicsObjectCommandPayload(
                request.track_id,
                request.cue_id,
                request.start,
            )
        elif request.mode == "trim_start":
            if item.timeline_range.start == request.start:
                return None
            payload = TrimGraphicsObjectCommandPayload(
                request.track_id,
                request.cue_id,
                request.start,
                True,
            )
        else:
            new_end = request.start + request.duration
            if item.timeline_range.end == new_end:
                return None
            payload = TrimGraphicsObjectCommandPayload(
                request.track_id,
                request.cue_id,
                new_end,
                False,
            )
        result = self._dispatch_graphics(runtime, payload)
        if result is not None and result.status is not CommandResultStatus.EXECUTED:
            runtime.timeline._set_caption_cue_rejection_feedback(
                request.visual_key,
                "graphics_object_rejected",
            )
        return result

    def _on_graphics_object_selected(
        self,
        runtime: _TabRuntime,
        object_id: str,
    ) -> None:
        """Session-only graphics object selection published by the Timeline."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        runtime.selected_overlay_id = ""
        runtime.graphics_selected_object_id = object_id
        runtime.program_settings_panel.inspector.show_page("text")
        panel = runtime.graphics_panel
        if panel is not None:
            panel.select_object(object_id)
        sticker_panel = runtime.animation_sticker_panel
        if sticker_panel is not None:
            sticker_panel.select_object("", object_id)
        tab = self._tab_for_runtime(runtime)
        if tab is not None:
            self._refresh_graphics_panel(runtime, tab)
        # Republish the accepted envelope so the selected object rectangle
        # repaints, exactly like the Caption cue selection channel.
        self._publish_timeline_caption_selection(runtime)

    def _current_project_for(self, runtime: _TabRuntime) -> object | None:
        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            ).observe()
        except Exception:
            return None
        return session.project

    def _refresh_caption_font_families(self, panel: _CaptionPanel) -> None:
        """Load installed font families once per panel; degrade honestly."""

        try:
            from movix.media import caption_font_families

            families = caption_font_families()
        except Exception:
            panel.set_font_families(())
            panel.set_feedback(
                panel.tr(
                    "Caption font discovery is unavailable. Caption editing "
                    "needs the native media build."
                )
            )
            return
        panel.set_font_families(tuple(families))

    def _observe_caption_font(
        self,
        runtime: _TabRuntime,
        payload: object,
    ) -> None:
        panel = runtime.caption_panel
        project = self._current_project_for(runtime)
        if panel is None or project is None or not isinstance(payload, tuple):
            return
        track_id, font = payload
        text = self._caption_font_status(project, track_id, font)
        panel.set_font_status(str(track_id), text)

    def _caption_font_status(
        self,
        project: object,
        track_id: object,
        font: object,
    ) -> str:
        """Return one human-readable, non-mutating font reliability summary."""

        try:
            from movix.media import caption_missing_glyphs, observe_caption_font

            observation = observe_caption_font(font)
        except Exception:
            return self.tr(
                "Font reliability is unavailable in this build. Burn-in Export "
                "stays blocked."
            )
        if not observation.available:
            return self.tr(
                "Font missing: {family}. Preview may only use a temporary "
                "fallback and burn-in Export stays blocked until the font is "
                "replaced."
            ).format(family=font.family)
        try:
            track = project.timeline.get_track(track_id)
            cues = () if track.caption is None else track.caption.cues
            missing = caption_missing_glyphs(
                font, [cue.text for cue in cues]
            )
        except Exception:
            return self.tr(
                "Glyph coverage could not be observed. Burn-in Export stays "
                "blocked."
            )
        if missing:
            return self.tr(
                "Missing glyphs in {family}: {codepoints}. Burn-in Export stays "
                "blocked until the font or the text is fixed."
            ).format(
                family=font.family,
                codepoints=", ".join(f"U+{code:04X}" for code in missing[:8]),
            )
        return self.tr(
            "Font available: {family} {weight}. Glyph coverage is complete for "
            "this track."
        ).format(
            family=observation.resolved_family or font.family,
            weight=observation.matched_weight,
        )

    def _refresh_caption_panel(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
    ) -> None:
        panel = runtime.caption_panel
        if panel is None:
            return
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return
        panel.project(
            project,
            tab.project_revision,
            selected_cue_id=runtime.caption_selected_cue_id,
            keep_drafts=True,
        )
        track_id = panel.current_track_id()
        if track_id is None:
            return
        track = project.timeline.get_track(track_id)
        if track.caption is None:
            return
        panel.set_font_status(
            track_id,
            self._caption_font_status(
                project, track_id, track.caption.style.font
            ),
        )

    def _refresh_graphics_panel(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
    ) -> None:
        panel = runtime.graphics_panel
        if panel is None:
            return
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return
        panel.project(project, tab.project_revision)
        if runtime.graphics_selected_object_id:
            panel.select_object(runtime.graphics_selected_object_id)
        sticker_panel = runtime.animation_sticker_panel
        if sticker_panel is not None:
            sticker_panel.project(project, tab.project_revision)
            selected = runtime.graphics_selected_object_id
            if selected:
                sticker_panel.select_object("", selected)
        try:
            from movix.media import caption_font_families

            panel.set_font_families(caption_font_families())
        except MediaError:
            pass

    # -- AI rough-cut candidate ------------------------------------------

    def _assistant_candidate_snapshot(
        self, runtime: _TabRuntime
    ) -> AiCandidateSnapshot:
        """One coherent identity snapshot of this tab's candidate target."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            raise AiCandidateError(AiCandidateErrorCode.STALE)
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        ).observe()
        project = session.project
        if project is None:
            raise AiCandidateError(AiCandidateErrorCode.STALE)
        return resolve_candidate_snapshot(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            project=project,
            edit_version=session.editing.version,
        )

    def _assistant_edit_context(
        self, runtime: _TabRuntime
    ) -> AiChatEditLocalContext | None:
        """The accepted selection and playhead one Chat edit message freezes.

        Both come from the tab's own command projection, so "the selected clip"
        and "the playhead" mean exactly what the user sees. An unreadable
        projection is reported as no context instead of being guessed.
        """

        tab = self._tab_for_runtime(runtime)
        if tab is None:
            return None
        try:
            target = self._target_for_tab(tab)
            projection = self._command_router._projection.tab_projection(
                target
            )
        except (RuntimeError, ValueError):
            return None
        if projection is None:
            return None
        selection = projection.interaction.selection
        return AiChatEditLocalContext(
            selection_clip_ids=(
                () if selection is None else tuple(selection.selected_clip_ids)
            ),
            primary_clip_id=(
                None if selection is None else selection.primary_clip_id
            ),
            playhead=projection.playhead,
        )

    def _assistant_can_undo(self, runtime: _TabRuntime) -> bool:
        """Whether one Undo could revert the last committed history entry."""

        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            ).observe()
        except (RuntimeError, ValueError):
            return False
        return session.editing.history.can_undo

    def _end_assistant_candidate_preview(
        self,
        runtime: _TabRuntime,
    ) -> None:
        """Leave a candidate review and restore the committed Program."""

        preview = runtime.preview_runtime
        runtime.workspace_layout.set_assistant_candidate_preview(False)
        if preview is None or not preview.candidate_preview_active:
            return
        preview.exit_candidate_preview()
        project = self._current_project_for(runtime)
        tab = self._tab_for_runtime(runtime)
        if project is None or tab is None:
            return
        observation = preview.refresh_project(
            project,
            tab.path,
            tab.project_revision,
        )
        self._command_router.publish_preview_observation(observation)

    def _preview_ai_candidate(
        self,
        runtime: _TabRuntime,
        plan: object,
    ) -> None:
        """Show or leave the isolated candidate preview of this tab.

        A rough cut and an incremental edit share this one path: both are
        candidates of the same owner, both preview through
        ``candidate_preview_project`` and both commit through the same Router
        command, so there is exactly one preview engine and one writer.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if plan is None:
            self._end_assistant_candidate_preview(runtime)
            return
        if not isinstance(
            plan, (AiCandidatePlan, AiIncrementalPlan, AiChatEditPlan)
        ):
            return
        preview = runtime.preview_runtime
        if preview is None:
            return
        try:
            snapshot = self._assistant_candidate_snapshot(runtime)
        except AiCandidateError as error:
            runtime.workspace_layout.invalidate_assistant_candidate(
                error.code
            )
            return
        code = validate_candidate_against(plan, snapshot=snapshot)
        if code is not None:
            runtime.workspace_layout.invalidate_assistant_candidate(code)
            return
        try:
            project = candidate_preview_project(plan, project=snapshot.project)
        except Exception:  # noqa: BLE001 - a preview never crashes the tab
            runtime.workspace_layout.invalidate_assistant_candidate(
                AiCandidateErrorCode.STALE
            )
            return
        preview.enter_candidate_preview(project)
        runtime.workspace_layout.set_assistant_candidate_preview(True)

    def _apply_ai_candidate(
        self,
        runtime: _TabRuntime,
        plan: object,
    ) -> None:
        """Commit one reviewed candidate as exactly one editing transaction."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if not isinstance(
            plan, (AiCandidatePlan, AiIncrementalPlan, AiChatEditPlan)
        ):
            return
        # A new or repeated Apply supersedes whatever proof the previous one
        # started; its delivery can never write after this point.
        self._cancel_chat_edit_transition_admission(runtime.tab_id)
        refusal = runtime.workspace_layout.begin_assistant_candidate_apply(
            plan.candidate_id
        )
        if refusal is not None:
            runtime.workspace_layout.invalidate_assistant_candidate(refusal)
            return
        try:
            snapshot = self._assistant_candidate_snapshot(runtime)
        except AiCandidateError as error:
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                error.code
            )
            return
        # Re-check the candidate against the current Project and advance only
        # its baseline bookkeeping: the facts Apply reads are unchanged, so the
        # one request below is built against the current revision while the
        # reviewed segments, Clips and ranges stay the frozen values.
        plan, code = refresh_candidate_plan(plan, snapshot=snapshot)
        if code is not None:
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                code
            )
            return
        self._end_assistant_candidate_preview(runtime)
        try:
            request = build_candidate_edit_request(
                plan, expected=snapshot.identity.edit_version
            )
        except Exception:  # noqa: BLE001 - never crash on a built request
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                AiCandidateErrorCode.STALE
            )
            return
        transitions = _chat_edit_transitions(plan)
        if transitions:
            # A Direct edit that adds a Timeline transition must prove
            # the exact candidate cut against current media and its extreme
            # handle frames before anything is written. The one app
            # admission owner does that proof asynchronously, so the write is
            # deferred to its one terminal delivery and re-proved at the
            # commit boundary.
            self._begin_chat_edit_transition_admission(runtime, plan, request)
            return
        result = self._dispatch_ai_candidate_apply(runtime, request, plan)
        if result is _AI_APPLY_WITHDRAWN:
            return
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            runtime.workspace_layout.mark_assistant_candidate_applied(
                plan.candidate_id
            )
            return
        runtime.workspace_layout.mark_assistant_candidate_apply_failed(
            AiCandidateErrorCode.STALE
        )

    def _dispatch_ai_candidate_apply(
        self,
        runtime: _TabRuntime,
        request: object,
        plan: AiCandidatePlan | AiIncrementalPlan | AiChatEditPlan,
        transitions: tuple[object, ...] = (),
    ) -> WorkspaceCommandResult | None | object:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        input_method = QApplication.inputMethod()
        if input_method is not None:
            input_method.commit()
        # The last re-entrancy window of this Apply: everything the user does
        # here (Stop, a close, another tab, a new destination, an edit) is
        # delivered before the checks below read the current state.
        QApplication.processEvents()
        self._publish_qt_interaction()
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            return None
        target = self._target_for_tab(tab)
        snapshot = self._command_router.snapshot()
        # The final commit boundary of this write. No event processing may
        # follow the proof below and precede the one editing transaction, so an
        # automatic Apply whose task was cancelled, closed, replaced,
        # retargeted or made stale inside the window above is refused here with
        # zero side effects. A manual Apply that no task drives is proven by
        # that click.
        if not runtime.workspace_layout.authorize_assistant_candidate_apply(
            plan
        ):
            return _AI_APPLY_WITHDRAWN
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"ai-candidate-{uuid4().hex}",
                CommandId.EDIT_APPLY_AI_CANDIDATE,
                snapshot.workspace_revision,
                target=target,
                payload=(
                    ApplyAiIncrementalCandidatePayload(
                        request, plan, plan.candidate_id, transitions
                    )
                    if isinstance(plan, (AiIncrementalPlan, AiChatEditPlan))
                    else ApplyAiCandidateCommandPayload(
                        request, plan.candidate_id
                    )
                ),
            )
        )
        self._accept_command_result(result)
        return result

    def _begin_chat_edit_transition_admission(
        self,
        runtime: _TabRuntime,
        plan: AiChatEditPlan,
        request: object,
    ) -> None:
        """Start the media + handle proof of a Direct edit's transitions.

        The window only sequences the two existing app owners and presents the
        outcome; the frozen candidate, the observation scope and every
        admission identity stay app values, and the Router rechecks them
        immediately before the single transaction.
        """

        self._cancel_chat_edit_transition_admission(runtime.tab_id)
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                AiCandidateErrorCode.STALE
            )
            return
        try:
            session = self._workspace.get_project_session(
                tab_id=tab.tab_id,
                session_id=tab.session_id,
            )
            observation = session.observe()
        except Exception:  # noqa: BLE001 - a closed tab never writes
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                AiCandidateErrorCode.STALE
            )
            return
        project = observation.project
        version = observation.editing.version
        scope = clip_paste_observation_scope(
            session,
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
        )
        if (
            project is None
            or scope is None
            or getattr(request, "expected", None) != version
        ):
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                AiCandidateErrorCode.STALE
            )
            return
        try:
            candidate = candidate_preview_project(plan, project=project)
            proof = prepare_transition_media_admission(
                candidate,
                _chat_edit_transitions(plan),
                scope=scope,
                expected=version,
            )
            runner = begin_transition_media_admission(
                observation_owner=self._workspace.media_observation_owner,
                handle_owner=self._workspace.transition_handle_owner,
                request=proof,
                continuation=self._chat_edit_admission_delivery.emit,
            )
        except (CoreError, RuntimeError, TypeError, ValueError):
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                AiCandidateErrorCode.TRANSITION_UNVERIFIED
            )
            return
        self._pending_chat_edit_admissions[tab.tab_id] = (
            runner,
            plan,
            request,
        )
        self.statusBar().showMessage(
            self.tr("Verifying transition media and exact handle frames…"),
            5_000,
        )

    def _cancel_chat_edit_transition_admission(self, tab_id: str) -> None:
        pending = self._pending_chat_edit_admissions.pop(tab_id, None)
        if pending is None:
            return
        try:
            pending[0].cancel()
        except (RuntimeError, ValueError):
            pass

    def _on_chat_edit_admission_delivery(self, delivery: object) -> None:
        """Consume one Direct-edit transition admission on the GUI thread."""

        if not isinstance(delivery, TransitionMediaAdmissionDelivery):
            return
        tab_id = delivery.request.scope.tab_id
        pending = self._pending_chat_edit_admissions.get(tab_id)
        if (
            pending is None
            or pending[0].subscription_id != delivery.subscription_id
        ):
            # Cancelled, superseded or late: the outcome is discarded.
            return
        _runner, plan, request = self._pending_chat_edit_admissions.pop(
            tab_id, pending
        )
        runtime = self._tabs_by_id.get(tab_id)
        if runtime is None:
            return
        if delivery.lifecycle is not TransitionMediaAdmissionLifecycle.READY:
            # A cancelled or stale proof keeps the "nothing was written" state;
            # only a real decode/media failure is reported as unverified.
            code = (
                AiCandidateErrorCode.TRANSITION_UNVERIFIED
                if delivery.lifecycle
                is TransitionMediaAdmissionLifecycle.FAILED
                else AiCandidateErrorCode.STALE
            )
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                code
            )
            return
        admission = delivery.admission
        if admission is None:  # pragma: no cover - DTO invariant
            return
        self._commit_admitted_chat_edit(
            runtime,
            plan,
            request,
            admission.transitions,
        )

    def _commit_admitted_chat_edit(
        self,
        runtime: _TabRuntime,
        plan: AiChatEditPlan,
        request: object,
        transitions: tuple[object, ...],
    ) -> None:
        """Write one admitted Direct edit after its media proof.

        The proof ran against a frozen Project revision. The current revision
        is re-read here and must still be that one, the panel re-proves its
        own apply authorization inside the dispatch, and the Router rechecks
        every admission identity against the candidate graph before its single
        transaction. A changed revision, tab, candidate or media state
        therefore leaves the Project, history and dirty flag untouched.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        try:
            snapshot = self._assistant_candidate_snapshot(runtime)
        except AiCandidateError as error:
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                error.code
            )
            return
        if snapshot.identity.edit_version != getattr(
            request, "expected", None
        ):
            runtime.workspace_layout.mark_assistant_candidate_apply_failed(
                AiCandidateErrorCode.STALE
            )
            return
        runtime.workspace_layout.begin_assistant_chat_apply(
            plan.candidate_id
        )
        try:
            result = self._dispatch_ai_candidate_apply(
                runtime, request, plan, transitions
            )
        finally:
            runtime.workspace_layout.end_assistant_chat_apply()
        if result is _AI_APPLY_WITHDRAWN:
            return
        if (
            result is not None
            and result.status is CommandResultStatus.EXECUTED
        ):
            runtime.workspace_layout.mark_assistant_candidate_applied(
                plan.candidate_id
            )
            return
        runtime.workspace_layout.mark_assistant_candidate_apply_failed(
            AiCandidateErrorCode.STALE
        )

    def _open_caption_import(self, runtime: _TabRuntime) -> None:
        panel = runtime.caption_panel
        project = self._current_project_for(runtime)
        if panel is None or project is None:
            return
        path = self._choose_caption_import_path()
        if path is None:
            return
        tab = self._tab_for_runtime(runtime)
        if tab is None:
            return
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        ).observe()
        target = panel.import_target(
            new_track_id=f"caption-{uuid4().hex}",
            name=path.stem,
        )
        if isinstance(target, str):
            messages = {
                "caption_import_language_required": panel.tr(
                    "Set the caption language before importing SRT captions."
                ),
                "caption_import_language_invalid": panel.tr(
                    "The language tag is not a valid BCP-47 tag"
                ),
                "caption_import_font_unavailable": panel.tr(
                    "Caption font discovery is unavailable. SRT import needs "
                    "the native media build."
                ),
            }
            panel.set_feedback(
                messages.get(
                    target,
                    panel.tr("The SRT import target is not available"),
                )
            )
            return
        existing: tuple[object, ...] = ()
        if target.track_id is not None:
            track = project.timeline.get_track(target.track_id)
            existing = () if track.caption is None else track.caption.cues
        owner = runtime.caption_import_owner
        if owner is None:
            owner = CaptionImportOwner()
            runtime.caption_import_owner = owner
        request = CaptionImportRequest(
            request_id=f"caption-import-{uuid4().hex}",
            tab_id=runtime.tab_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            version=session.editing.version,
            edit_rate=project.sequence.program_settings.edit_rate,
            target=target,
            source_path=str(path),
            existing_cues=existing,
        )
        runtime.caption_import_request_id = request.request_id
        panel.set_feedback(panel.tr("Reading the SRT candidate\u2026"))
        owner.submit(path, request)
        self._poll_caption_import(runtime, owner, request)

    def _poll_caption_import(
        self,
        runtime: _TabRuntime,
        owner: CaptionImportOwner,
        request: CaptionImportRequest,
    ) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            owner.cancel()
            return
        if runtime.caption_import_request_id != request.request_id:
            return
        candidate = owner.take_completed()
        if candidate is None:
            QTimer.singleShot(
                50, lambda: self._poll_caption_import(runtime, owner, request)
            )
            return
        self._present_caption_import(runtime, candidate)

    def _present_caption_import(
        self,
        runtime: _TabRuntime,
        candidate: object,
    ) -> None:
        from movix.app import CaptionImportCandidate

        panel = runtime.caption_panel
        if panel is None or not isinstance(candidate, CaptionImportCandidate):
            return
        if runtime.caption_import_request_id != candidate.request.request_id:
            return
        dialog = _CaptionImportDialog(self)
        dialog.set_candidate(candidate)
        dialog.commit_requested.connect(
            lambda value, owned=runtime: self._commit_caption_import(
                owned, value, dialog
            )
        )
        dialog.rejected.connect(lambda: panel.set_feedback(""))
        dialog.exec()

    def _commit_caption_import(
        self,
        runtime: _TabRuntime,
        candidate: object,
        dialog: _CaptionImportDialog,
    ) -> None:
        from movix.app import CaptionImportCandidate
        from movix.app.caption_commands import validate_caption_import_binding

        panel = runtime.caption_panel
        project = self._current_project_for(runtime)
        if panel is None or project is None:
            return
        if not isinstance(candidate, CaptionImportCandidate):
            return
        if runtime.caption_import_request_id != candidate.request.request_id:
            dialog.reject()
            panel.set_feedback(
                panel.tr("The SRT candidate is no longer current")
            )
            return
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        ).observe()
        reason = validate_caption_import_binding(
            candidate,
            project,
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
            runtime_id=runtime.runtime_id,
            runtime_generation=runtime.runtime_generation,
            current=session.editing.version,
        )
        if reason is not None:
            dialog.reject()
            panel.set_feedback(
                panel.tr(
                    "The SRT candidate is stale. Reopen the import to review "
                    "the current Project."
                )
            )
            return
        # The review dialog is modal and every command is blocked while it is
        # open, so acceptance closes it before the one atomic commit.
        dialog.accept()
        QApplication.processEvents()
        result = self._dispatch_caption_payload(
            runtime, CaptionImportCommandPayload(candidate)
        )
        runtime.caption_import_request_id = None
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            panel.set_feedback(
                panel.tr("Imported {count} caption cue(s)").format(
                    count=len(candidate.cues)
                )
            )
        else:
            panel.set_feedback(
                panel.tr(
                    "The SRT import was not applied. The Project is unchanged."
                )
            )

    def _open_caption_sidecar(self, runtime: _TabRuntime) -> None:
        panel = runtime.caption_panel
        project = self._current_project_for(runtime)
        if panel is None or project is None:
            return
        path = self._choose_caption_sidecar_path(project)
        if path is None:
            return
        try:
            observation = observe_local_file(path)
        except ExportTargetObservationError:
            panel.set_feedback(
                panel.tr("The SRT target could not be observed")
            )
            return
        if observation.existed and not self._confirm_caption_sidecar_overwrite(
            path
        ):
            panel.set_feedback("")
            return
        self._dispatch_caption_payload(
            runtime, CaptionSidecarCommandPayload(str(path), observation)
        )

    def _tab_for_runtime(
        self, runtime: _TabRuntime
    ) -> ProjectTabState | None:
        state = self._workspace.observe()
        for tab in state.tabs:
            if tab.tab_id == runtime.tab_id and (
                tab.session_id == runtime.session_id
            ):
                return tab
        return None

    def _choose_caption_import_path(self) -> Path | None:
        value, _ = QFileDialog.getOpenFileName(
            self,
            self.tr("Import SRT captions"),
            "",
            self.tr("SubRip Subtitle (*.srt)"),
        )
        return Path(value) if value else None

    def _choose_caption_sidecar_path(self, project: object) -> Path | None:
        default_name = ""
        main_id = getattr(project.sequence, "main_caption_track_id", None)
        if main_id is not None:
            default_name = f"{main_id}.srt"
        value, _ = QFileDialog.getSaveFileName(
            self,
            self.tr("Export SRT sidecar"),
            default_name,
            self.tr("SubRip Subtitle (*.srt)"),
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not value:
            return None
        path = Path(value)
        if path.suffix.lower() != ".srt":
            path = path.with_suffix(".srt")
        return Path(os.path.normpath(str(path)))

    def _confirm_caption_sidecar_overwrite(self, path: Path) -> bool:
        answer = _MessageDialog.choose(
            self,
            title=self.tr("Replace Existing SRT"),
            message=self.tr(
                "Replace this exact SRT file?\n%1\n\nThe video Export is a "
                "separate file; no cross-file atomic guarantee is offered."
            ).replace("%1", str(path)),
            actions=(
                _DialogAction("cancel", self.tr("Cancel"), accept=False),
                _DialogAction("replace", self.tr("Replace"), primary=True),
            ),
            default="cancel",
        )
        return answer == "replace"

    def _toggle_playback_current(self) -> None:
        """Space: the same Program toggle the transport button dispatches."""

        runtime = self._current_runtime()
        if runtime is None:
            return
        self._dispatch_preview_command(runtime, CommandId.PLAYBACK_TOGGLE)

    def _tracked_preview_runtime(self) -> object | None:
        runtime = self._current_runtime()
        return None if runtime is None else runtime.preview_runtime

    def _focus_panel_current(self, panel: str) -> None:
        """Shift+1..4: move keyboard focus to a panel the user sees.

        The assistant entry also presents the panel when it is hidden, so the
        key always lands somewhere instead of silently doing nothing.
        """

        runtime = self._current_runtime()
        if runtime is None:
            return
        layout = runtime.workspace_layout
        if panel == "media":
            target = layout.media_body
        elif panel == "timeline":
            target = runtime.timeline
        elif panel == "inspector":
            target = runtime.program_settings_panel
        elif panel == "assistant":
            assistant = layout.assistant
            if layout.assistant_presented() == "hidden":
                assistant.present_window()
                assistant.floating_window.raise_()
            # The composer is where a keyboard user wants to land. A panel that
            # was just presented can only take focus once its window is shown,
            # so the request is queued behind the current event.
            draft = assistant.panel.draft
            QTimer.singleShot(
                0,
                lambda field=draft: field.setFocus(
                    Qt.FocusReason.ShortcutFocusReason
                ),
            )
            return
        else:  # pragma: no cover - closed token set above
            return
        # A floating assistant window can own the active focus; moving to a
        # main-window panel must bring the main window forward first.
        self.activateWindow()
        target.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _mark_source_range_current(self, mark_in: bool) -> None:
        """I / O: the Source Monitor's own In and Out marks."""

        runtime = self._current_runtime()
        if runtime is None or runtime.source_runtime is None:
            return
        if mark_in:
            runtime.source_runtime.mark_current_source_in()
        else:
            runtime.source_runtime.mark_current_source_out()

    def _mark_record_range_current(self, mark_in: bool) -> None:
        """Shift+I / Shift+O: the Program record In and Out marks."""

        runtime = self._current_runtime()
        if runtime is None:
            return
        panel = runtime.preview_panel
        if mark_in:
            panel.record_in_requested.emit()
        else:
            panel.record_out_requested.emit()

    def _reset_monitor_zoom_current(self) -> None:
        """Ctrl+0: one-to-one monitor zoom, through the Inspector's field."""

        runtime = self._current_runtime()
        if runtime is not None:
            runtime.preview_panel.reset_monitor_zoom()

    def _trigger_clip_mute_action_current(self) -> None:
        """M: go through the window action so its gate and text still apply."""

        action = self._actions.get("mute_audio")
        if action is not None and action.isEnabled():
            action.trigger()

    def _set_timeline_tool_current(self, blade: bool) -> None:
        """C / V: the same mode switch the Timeline tool buttons own."""

        runtime = self._current_runtime()
        if runtime is not None:
            runtime.timeline.set_blade_enabled(bool(blade))

    def _step_previous_frame_current(self) -> None:
        runtime = self._current_runtime()
        if runtime is not None:
            runtime.preview_panel.step_prev_requested.emit()

    def _step_next_frame_current(self) -> None:
        runtime = self._current_runtime()
        if runtime is not None:
            runtime.preview_panel.step_next_requested.emit()

    def _seek_sequence_start_current(self) -> None:
        runtime = self._current_runtime()
        if runtime is not None:
            runtime.preview_panel.seek_to_start()

    def _seek_sequence_end_current(self) -> None:
        runtime = self._current_runtime()
        if runtime is not None:
            runtime.preview_panel.seek_to_end()

    def _dispatch_preview_command(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
    ) -> WorkspaceCommandResult | None:
        if command_id not in {
            CommandId.PLAYBACK_TOGGLE,
            CommandId.PLAYBACK_BEGIN,
            CommandId.PLAYBACK_RETRY,
        }:
            raise ValueError("command_id is not a Preview command")
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        QApplication.processEvents()
        self._publish_qt_interaction()
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            return None
        target = self._target_for_tab(tab)
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"preview-invocation-{uuid4().hex}",
                command_id,
                state.workspace_revision,
                target=target,
            )
        )
        self._accept_command_result(result)
        if (
            result.status is CommandResultStatus.EXECUTED
            and runtime.preview_runtime is not None
        ):
            self._refresh_playhead_follow_after_transport(runtime, command_id)
        return result

    def _refresh_playhead_follow_after_transport(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
    ) -> None:
        """Arm or disarm ``TE-REQ-039A`` follow on an accepted transport action.

        An explicit Program Play/Resume/Replay (and Go to Start) restores
        follow-ready; an accepted Pause immediately leaves it, without moving
        the viewport back toward the playhead.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None:
            return
        if command_id is CommandId.PLAYBACK_TOGGLE:
            if preview_runtime.observe_preview().requested_playing:
                runtime.timeline.arm_playhead_follow()
            else:
                runtime.timeline.disarm_playhead_follow()
            self._route_preview_playhead(
                runtime,
                preview_runtime.observe_preview(),
                follow=False,
            )
        elif command_id in (
            CommandId.PLAYBACK_BEGIN,
            CommandId.PLAYBACK_RETRY,
        ):
            runtime.timeline.arm_playhead_follow()
            self._route_preview_playhead(
                runtime,
                preview_runtime.observe_preview(),
                follow=False,
            )
        self._flush_pending_program_playhead(runtime)

    def _dispatch_preview_seek(self, runtime: _TabRuntime, at: Time) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if (
            tab is None
            or state.current_tab_id != runtime.tab_id
            or runtime.preview_runtime is None
        ):
            return
        # A discrete seek consumes the current position without pausing an
        # active Program playback intent. Disarm first so the seek result cannot
        # pan follow, then arm the fresh follow-ready state on acceptance. A
        # genuine seek failure must not change session state, so the prior
        # follow-ready state is restored instead.
        follow_was_armed = runtime.timeline.playhead_follow_armed
        runtime.timeline.disarm_playhead_follow()

        def _restore_follow_ready() -> None:
            if follow_was_armed:
                runtime.timeline.arm_playhead_follow()

        observation = runtime.preview_runtime._seek(at)
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            # The tab changed mid-seek; the switch/close path owns follow state
            # and must not be undone by re-arming a stale runtime.
            return
        # Only an accepted (non-failed) seek arms follow-ready; a genuine
        # admission/decode failure leaves the viewport, the last stable
        # position and the prior follow-ready state alone. The transient
        # pending window is not a failure.
        if (
            observation.playback_status is PlaybackStatus.ERROR
            and not runtime.preview_runtime.is_pending_admission
        ):
            _restore_follow_ready()
            return
        if (
            runtime.preview_runtime.is_blocked
            and not runtime.preview_runtime.is_pending_admission
        ):
            _restore_follow_ready()
            return
        runtime.timeline.arm_playhead_follow()

    def _dispatch_export_command(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
    ) -> WorkspaceCommandResult | None:
        if command_id not in {
            CommandId.EXPORT_START,
            CommandId.EXPORT_CANCEL,
            CommandId.EXPORT_RETRY,
            CommandId.EXPORT_OPEN_OUTPUT,
        }:
            raise ValueError("command_id is not an Export command")
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        if command_id is CommandId.EXPORT_CANCEL:
            runtime.workspace_layout._stop_and_reset_handle_motion()
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None or state.current_tab_id != runtime.tab_id:
            return None
        target = self._target_for_tab(tab)
        retry_payload: ExportStartCommandPayload | None = None
        if command_id is CommandId.EXPORT_RETRY:
            retry_payload = self._confirm_export_retry_overwrite(runtime)
            if retry_payload is _RETRY_OVERWRITE_DECLINED:
                return None
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"export-invocation-{uuid4().hex}",
                command_id,
                state.workspace_revision,
                target=target,
                payload=retry_payload,
            )
        )
        if (
            command_id is CommandId.EXPORT_START
            and result.status is CommandResultStatus.DIALOG_REQUIRED
        ):
            request = result.dialog_request
            continuation = result.continuation
            if request is None or continuation is None:
                raise RuntimeError("Export target dialog lost its exact correlation")
            path = self._choose_export_path()
            if path is None:
                result = self._command_router.continue_pending(
                    continuation=continuation,
                    payload=CommandDialogCancelledPayload(
                        request.dialog_id,
                        request.dialog_kind,
                    ),
                )
            else:
                try:
                    observation = observe_local_file(path)
                except ExportTargetObservationError:
                    result = self._command_router.continue_pending(
                        continuation=continuation,
                        payload=ExportStartCommandPayload(
                            unobservable_path=path
                        ),
                    )
                else:
                    payload = self._export_start_payload(
                        runtime,
                        path,
                        observation,
                    )
                    if payload is None:
                        result = self._command_router.continue_pending(
                            continuation=continuation,
                            payload=CommandDialogCancelledPayload(
                                request.dialog_id,
                                request.dialog_kind,
                            ),
                        )
                    else:
                        result = self._command_router.continue_pending(
                            continuation=continuation,
                            payload=payload,
                        )
        self._accept_command_result(result)
        return result

    def _accept_export_runtime_observation(
        self,
        runtime: _WorkspaceExportRuntime,
        observation,
        lease_id,
        terminal_job_id,
    ) -> bool:
        owned = self._tabs_by_id.get(observation.tab_id)
        if owned is None or owned.export_runtime is not runtime:
            return False
        self._stop_workspace_layout_motion(owned)
        released = self._command_router._accept_export_runtime_observation(
            runtime,
            observation,
            lease_id=lease_id,
            terminal_job_id=terminal_job_id,
        )
        if lease_id is not None and terminal_job_id is not None:
            self._drive_delivery_queue()
            try:
                self._workspace._accept_active_task_terminal(runtime)
            except BaseException as error:
                state = self._workspace.observe()
                operation_id = (
                    None
                    if state.exit_delivery is None
                    else state.exit_delivery.operation_id
                )
                base = self._exit_target_correlations.get(
                    (operation_id, observation.tab_id)
                ) if operation_id is not None else None
                if base is None:
                    base = self._exit_correlations.get(operation_id)
                if base is None and self._exit_outer is not None:
                    base = self._command_router._workspace_diagnostic_correlation(
                        self._exit_outer.origin,
                        operation_id=operation_id,
                        continuation_id=self._exit_outer.token,
                    )
                if base is not None:
                    target = base.target
                else:
                    target = _workspace_window_target(
                        self._command_router,
                        observation.tab_id,
                        session_id=observation.session_id,
                        runtime_id=observation.runtime_id,
                        runtime_generation=observation.runtime_generation,
                    )
                correlation = None
                if base is not None and target is not None:
                    correlation = self._command_router._workspace_diagnostic_correlation(
                        base.origin,
                        operation_id=base.operation_id or operation_id,
                        continuation_id=None,
                        target=target,
                    )
                late = correlation is None or self._exit_outer is None or (
                    correlation is not None
                    and _workspace_correlation_is_late(
                        state,
                        correlation,
                        boundary_active=self._exit_outer is not None,
                    )
                )
                if correlation is not None:
                    self._command_router._observe_workspace_caught_exception(
                        origin=correlation.origin,
                        code="workspace_active_task_terminal_failed",
                        phase="active_task_terminal",
                        lifecycle="terminal" if late else "retryable",
                        late_discarded=late,
                        exception=error,
                        correlation=correlation,
                    )
                if late:
                    return released
                self.statusBar().showMessage(
                    _workspace_caught_error_text(
                        "workspace_active_task_terminal_failed"
                    ),
                    8_000,
                )
                self._schedule_teardown_retry()
        self._sync_from_workspace()
        return released

    def _accept_preview_runtime_observation(self, observation) -> None:
        """Publish one accepted Preview observation and settle command state.

        This is the general Preview observation path: validate
        tab/session/runtime/generation, publish the observation, and refresh
        command enablement on a transport status change. It deliberately never
        moves the Timeline playhead; only the transport-position path does, so a
        refresh re-publication cannot clobber a Timeline-side playhead change.
        It never changes Project, history, dirty, revision or selection.
        """

        runtime = self._validated_preview_runtime(observation)
        if runtime is None or not isValid(self):
            return
        self._command_router.publish_preview_observation(observation)
        self._refresh_audio_meters(runtime)
        status_key = (
            observation.playback_status,
            observation.requested_playing,
        )
        if self._preview_status_keys.get(observation.tab_id) != status_key:
            self._preview_status_keys[observation.tab_id] = status_key
            self._project_actions(self._command_router.snapshot())

    def _accept_preview_transport_position(self, observation) -> None:
        """Feed one advancing/seeked Program position into the Timeline.

        Only the current, exact tab/runtime/generation may update the Timeline
        playhead or trigger ``TE-REQ-039A`` follow. A refresh or settle state is
        delivered through the general observation callback instead, so it can
        never clobber a Timeline-side playhead change with an unchanged
        re-published Program position.
        """

        runtime = self._validated_preview_runtime(observation)
        if runtime is None or not isValid(self):
            return
        self._command_router.publish_preview_observation(observation)
        self._route_preview_playhead(runtime, observation, follow=True)
        self._refresh_audio_meters(runtime)
        if observation.playback_status is not PlaybackStatus.PLAYING:
            # A discrete seek/scrub settle refreshes command enablement once;
            # an advancing playback frame must not rebuild every command state.
            self._project_actions(self._command_router.snapshot())

    def _refresh_audio_meters(self, runtime: _TabRuntime) -> None:
        if (runtime.audio_mix_panel is not None
                and runtime.preview_runtime is not None):
            runtime.audio_mix_panel.observe(runtime.preview_runtime._state)

    def _validated_preview_runtime(self, observation) -> _TabRuntime | None:
        """Return the live runtime matching one observation, or ``None``."""

        runtime = self._tabs_by_id.get(observation.tab_id)
        if runtime is None or runtime.preview_runtime is None:
            return None
        if (
            runtime.session_id != observation.session_id
            or runtime.runtime_id != observation.runtime_id
            or runtime.runtime_generation != observation.runtime_generation
        ):
            return None
        return runtime

    def _route_preview_playhead(
        self,
        runtime: _TabRuntime,
        observation,
        *,
        follow: bool,
    ) -> bool:
        """Feed one accepted Program position into the current Timeline.

        Only the current, exact tab/runtime/generation may update the Timeline
        playhead or trigger follow. A stale, background or non-ready observation
        returns ``False`` with zero side effects. A live gate (pending header
        intent, modal/IME owner, Timeline gesture or action menu) records the
        latest accepted position as pending instead of dropping it, so a pause
        or EOS during the gate is caught up once the gate clears.

        One accepted position is one command-state instant. A gated position is
        only recorded, so the gates run before the projection read: a blocked
        frame must not evaluate the command matrix (or publish a projection)
        just to discard the result. The ungated path then advances the playhead
        and reads the projection once, and that one projection carries the
        position, the selection and the Project into every consumer of this
        turn (Timeline envelope, canvas selection, Clip overlay).
        """

        def _block() -> bool:
            runtime.pending_program_playhead = observation.video_time
            return False

        state = self._workspace.observe()
        if (
            state.status is not WorkspaceStatus.ACTIVE
            or state.current_tab_id != runtime.tab_id
        ):
            runtime.pending_program_playhead = None
            return False
        tab = next(
            (item for item in state.tabs if item.tab_id == runtime.tab_id),
            None,
        )
        if (
            tab is None
            or tab.status is not ProjectTabStatus.READY
            or tab.session_id != runtime.session_id
            or tab.runtime_id != runtime.runtime_id
            or tab.runtime_generation != runtime.runtime_generation
        ):
            runtime.pending_program_playhead = None
            return False
        if observation.playback_status is PlaybackStatus.ERROR:
            if not runtime.preview_runtime.is_pending_admission:
                # A genuine failed/blocked seek keeps the last stable Program
                # position; it must never move the Timeline playhead or trigger
                # follow. The transient pending-admission window is not a
                # failure and may still navigate.
                runtime.pending_program_playhead = None
                return False
        if self._timeline_header_intent_pending:
            return _block()
        # A modal/IME owner means no user gesture can be in flight; the
        # accepted Program position is still owned by the Preview runtime but
        # must not advance the Command Router interaction revision and stale a
        # frozen correlation (a pending Track-header intent or a drag binding).
        _focus, modal_active, ime_composing = self._interaction_observer.observe()
        if modal_active or ime_composing:
            return _block()
        timeline = runtime.timeline
        if (
            timeline.has_active_drag
            or timeline.has_active_marker_drag
            or timeline.has_active_blade
        ):
            # A live pointer gesture owns the interaction; the latest accepted
            # Program position is caught up when the gesture ends. A continuous
            # playhead scrub is intentionally not gated so it follows live.
            return _block()
        if (
            observation.playback_status is PlaybackStatus.PLAYING
            and timeline._qml_action_menu_open()
        ):
            # An open action menu freezes the interaction for its pending
            # intent; a settled seek/pause is still allowed through.
            return _block()
        # The gates above own the interaction, so the one coherent read of this
        # accepted position happens here, after them: it advances the playhead
        # (exactly once per changed position) and publishes the projection that
        # names that position. The envelope, the canvas selection and the Clip
        # overlay of this turn all consume this same projection, so the Project
        # of this instant is observed once instead of once per consumer.
        try:
            advanced = self._advance_playhead_and_projection_for_tab(
                tab, observation.video_time
            )
        except (RuntimeError, ValueError):
            # A rejected advance (retired tab, incoherent read) publishes
            # nothing and keeps the last pending position, exactly like a
            # rejected interaction update.
            return False
        if advanced is None:
            runtime.pending_program_playhead = None
            return False
        target, projection, playhead_advanced = advanced
        if playhead_advanced:
            # The Source transfer summary reads the same accepted position that
            # just advanced the Timeline playhead (``PM-REQ-050``); a Source
            # panel that does not exist for this tab costs nothing.
            source_runtime = runtime.source_runtime
            if source_runtime is not None:
                source_runtime.set_record_time(observation.video_time)
            # The canvas object view is instant scoped (Clip activity, Crop and
            # animated Transform), so publishing the envelope for the new
            # Program position also republishes it and reclaims any gesture that
            # belonged to the previous instant.
            if not self._publish_timeline_render(
                runtime,
                tab,
                target=target,
                projection=projection,
            ):
                return False
        runtime.pending_program_playhead = None
        if (
            follow
            and observation.requested_playing
            and observation.playback_status is PlaybackStatus.PLAYING
        ):
            runtime.timeline.apply_playhead_follow()
        return True

    def _flush_pending_program_playhead(self, runtime: _TabRuntime) -> None:
        """Route the latest accepted Program position after a gate clears."""

        if runtime.pending_program_playhead is None:
            return
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None:
            runtime.pending_program_playhead = None
            return
        observation = preview_runtime.observe_preview()
        self._route_preview_playhead(runtime, observation, follow=True)

    def _on_preview_scrub_active(
        self,
        runtime: _TabRuntime,
        active: bool,
    ) -> None:
        """Leave follow-ready while a continuous Program scrub is underway."""

        if not isinstance(active, bool):
            return
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        runtime.preview_panel.set_scrub_active(active)
        if active:
            runtime.timeline.disarm_playhead_follow()
        else:
            self._flush_pending_program_playhead(runtime)

    def _on_timeline_playhead_seek(
        self,
        runtime: _TabRuntime,
        at: object,
    ) -> None:
        if not isinstance(at, Time):
            return
        self._dispatch_preview_seek(runtime, at)

    def _on_timeline_playhead_scrub_started(self, runtime: _TabRuntime) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if runtime.preview_runtime is None:
            return
        runtime.timeline.disarm_playhead_follow()
        runtime.preview_runtime.start_scrub()

    def _on_timeline_playhead_scrub_updated(
        self,
        runtime: _TabRuntime,
        at: object,
    ) -> None:
        if not isinstance(at, Time):
            return
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if runtime.preview_runtime is None:
            return
        runtime.preview_runtime.update_scrub(at)

    def _on_timeline_playhead_scrub_released(self, runtime: _TabRuntime) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if runtime.preview_runtime is None:
            return
        runtime.preview_runtime.release_scrub()
        self._flush_pending_program_playhead(runtime)

    def _dispatch_marker_action(
        self,
        runtime: _TabRuntime,
        marker_id: str,
        action: str,
        content_x: object,
    ) -> None:
        if not isinstance(action, str):
            return
        if self._live_command_tab(runtime) is None:
            return
        projection_owner = runtime.render_owner.projection
        if projection_owner is None:
            return

        def dispatch(command_id: CommandId, payload: object) -> None:
            # Rename opens a modal prompt. Its nested event loop can publish
            # interactions and rebuild the tab runtime, so the command target is
            # re-derived here, right before dispatch - the same rule the
            # Track-header dispatch follows after its own modal prompt. The
            # authored identity stays frozen: the tab runtime the menu belongs
            # to and the marker id. A tab that closed, switched away or was
            # rebuilt is rejected with zero side effects instead of writing the
            # rename into another context.
            tab = self._live_command_tab(runtime)
            if tab is None:
                return
            target = self._target_for_tab(tab)
            snapshot = self._command_router.snapshot()
            result = self._command_router.dispatch(
                WorkspaceCommandInvocation(
                    f"marker-command-{uuid4().hex}",
                    command_id,
                    snapshot.workspace_revision,
                    target=target,
                    payload=payload,
                )
            )
            self._accept_command_result(result)

        if action == "add_here":
            if not isinstance(content_x, Fraction):
                return
            add_time = projection_owner._time_for_content_x(content_x)
            marker_count = len(
                self._current_marker_ids(runtime)
            )
            dispatch(
                CommandId.EDIT_ADD_MARKER,
                AddMarkerCommandPayload(
                    add_time,
                    self.tr("Marker {0}").format(marker_count + 1),
                ),
            )
            return

        if action == "rename":
            if not isinstance(marker_id, str) or not marker_id:
                return
            current_name = self._current_marker_name(runtime, marker_id)
            if current_name is None:
                return
            renamed = self._prompt_marker_name(current_name)
            # The prompt's nested loop publishes the modal interaction state.
            # Republish it now so the router's command gate reflects the closed
            # dialog before the rename is dispatched (the Track-header rename
            # prompt does the same).
            self._publish_qt_interaction()
            if renamed is None:
                return
            if not renamed.strip():
                self.statusBar().showMessage(
                    self.tr("Marker name cannot be empty"),
                    5_000,
                )
                return
            dispatch(
                CommandId.EDIT_RENAME_MARKER,
                RenameMarkerCommandPayload(marker_id, renamed),
            )
            return

        if action == "delete":
            if not isinstance(marker_id, str) or not marker_id:
                return
            dispatch(
                CommandId.EDIT_DELETE_MARKER,
                DeleteMarkerCommandPayload(marker_id),
            )
            return

        color_action = _MARKER_COLOR_ACTIONS.get(action)
        if color_action is not None:
            if not isinstance(marker_id, str) or not marker_id:
                return
            dispatch(
                CommandId.EDIT_RECOLOR_MARKER,
                RecolorMarkerCommandPayload(marker_id, color_action),
            )

    def _current_marker_name(
        self,
        runtime: _TabRuntime,
        marker_id: str,
    ) -> str | None:
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        for marker in session.observe().project.sequence.markers:
            if marker.id == marker_id:
                return marker.name
        return None

    def _current_marker_ids(self, runtime: _TabRuntime) -> tuple[str, ...]:
        session = self._workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        return tuple(
            marker.id for marker in session.observe().project.sequence.markers
        )

    def _prompt_marker_name(self, current_name: str) -> str | None:
        dialog = self._track_rename_dialog_factory(self)
        dialog.setInputMode(QInputDialog.InputMode.TextInput)
        dialog.setTextEchoMode(QLineEdit.EchoMode.Normal)
        dialog.setWindowTitle(self.tr("Rename Marker"))
        dialog.setLabelText(self.tr("Marker name:"))
        dialog.setTextValue(current_name)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            return dialog.textValue()
        finally:
            dialog.deleteLater()

    def _apply_marker_intent(self, runtime: _TabRuntime, intent: object) -> None:
        marker_id = getattr(intent, "marker_id", None)
        new_time = getattr(intent, "new_time", None)
        if not isinstance(marker_id, str) or not isinstance(new_time, Time):
            return
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None:
            return
        target = self._target_for_tab(tab)
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"marker-move-{uuid4().hex}",
                CommandId.EDIT_MOVE_MARKER,
                snapshot.workspace_revision,
                target=target,
                payload=MoveMarkerCommandPayload(marker_id, new_time),
            )
        )
        self._accept_command_result(result)
        if result.status is CommandResultStatus.OWNER_ERROR:
            self.statusBar().showMessage(
                self.tr("Sequence marker is no longer available"),
                5_000,
            )

    def _transition_conflict_message(
        self,
        runtime: _TabRuntime,
        intent: object,
        transitions: tuple[object, ...],
    ) -> str:
        lines: list[str] = []
        project = None
        try:
            state = self._workspace.observe()
            tab = next(
                (item for item in state.tabs if item.tab_id == runtime.tab_id),
                None,
            )
            if tab is not None:
                project = self._project_for_tab(tab)
        except (RuntimeError, ValueError):
            project = None
        for transition in transitions:
            kind = getattr(transition, "kind", None)
            kind_text = (
                self.tr("Cross Dissolve")
                if getattr(kind, "value", "") == "cross_dissolve"
                else self.tr("Fade From Color")
                if getattr(kind, "value", "") == "fade_from_color"
                else self.tr("Fade To Color")
            )
            left_id = getattr(transition, "left_clip_id", "")
            right_id = getattr(transition, "right_clip_id", None)
            left_name = left_id
            right_name = right_id
            if project is not None:
                try:
                    left_name = project.timeline.get_clip(left_id).name
                except Exception:
                    pass
                if right_id is not None:
                    try:
                        right_name = project.timeline.get_clip(right_id).name
                    except Exception:
                        pass
            frames = getattr(transition, "duration_frames", 0)
            if right_id is None:
                lines.append(
                    self.tr("%1 (%2 frames): %3")
                    .replace("%1", kind_text)
                    .replace("%2", str(frames))
                    .replace("%3", left_name)
                )
            else:
                lines.append(
                    self.tr("%1 (%2 frames): %3 → %4")
                    .replace("%1", kind_text)
                    .replace("%2", str(frames))
                    .replace("%3", left_name)
                    .replace("%4", right_name)
                )
        if not lines:
            lines.append(self.tr("The affected transition is no longer available."))
        summary = self._drag_intent_summary(intent)
        return self.tr(
            "This edit would break the following transition(s):\n%1\n\n"
            "Structural edit: %2\n"
            "Deleting the transition(s) and applying the edit happen as one "
            "undoable transaction."
        ).replace("%1", "\n".join(lines)).replace("%2", summary)

    def _drag_intent_summary(self, intent: object) -> str:
        labels = {
            "MoveClipIntent": self.tr("Move Clip"),
            "TrimClipStartIntent": self.tr("Trim Clip Start"),
            "TrimClipEndIntent": self.tr("Trim Clip End"),
            "RippleTrimClipStartIntent": self.tr("Ripple Trim Clip Start"),
            "RippleTrimClipEndIntent": self.tr("Ripple Trim Clip End"),
            "RollTrimIntent": self.tr("Roll Trim"),
            "SlipClipIntent": self.tr("Slip Clip"),
            "SlideClipIntent": self.tr("Slide Clip"),
        }
        return labels.get(
            type(intent).__name__, self.tr("Structural Timeline edit")
        )

    def _apply_intent(self, runtime: _TabRuntime, intent: object) -> None:
        binding = runtime.drag_binding
        if binding is None:
            self.statusBar().showMessage(
                self.tr("Timeline drag origin is stale"),
                5_000,
            )
            runtime.timeline._set_timeline_rejection_feedback(
                getattr(intent, "clip_id", runtime.timeline.selected_clip_id),
                "timeline_drag_origin_stale",
            )
            return
        runtime.drag_binding = None
        result = binding.commit(intent)
        if result.transition_ids and not result.committed:
            choice = _MessageDialog.choose(
                self,
                title=self.tr("Delete transition and continue?"),
                message=self._transition_conflict_message(
                    runtime, intent, result.transitions
                ),
                actions=(
                    _DialogAction(
                        "cancel", self.tr("Cancel"), accept=False
                    ),
                    _DialogAction(
                        "delete",
                        self.tr("Delete transition and continue"),
                        primary=True,
                    ),
                ),
                default="cancel",
                object_name="movix-transition-conflict-dialog",
            )
            if choice == "delete":
                result = binding.resolve_broken_transitions(
                    intent, result.transition_ids
                )
        self._publish_drag_inactive(runtime)
        if result.committed:
            self._sync_from_workspace()
        elif result.view_model is not None:
            tab = next(
                (
                    item
                    for item in self._workspace.observe().tabs
                    if item.tab_id == runtime.tab_id
                ),
                None,
            )
            if tab is not None:
                self._publish_timeline_render(
                    runtime,
                    tab,
                    view_model=result.view_model,
                )
            self._refresh_tab_labels()
        else:
            self._refresh_tab_labels()
        self._project_actions(self._command_router.snapshot())
        feedback_clip_id = getattr(
            intent,
            "clip_id",
            runtime.timeline.selected_clip_id,
        )
        runtime.timeline.finish_media_drop_reveal()
        if result.committed or result.view_model is not None:
            runtime.timeline._clear_timeline_rejection_feedback()
        elif result.rejection_code is not None:
            runtime.timeline._set_timeline_rejection_feedback(
                feedback_clip_id,
                result.rejection_code,
            )
        if result.message is not None:
            self.statusBar().showMessage(result.message, 5_000)

    def _create_current_edit_invocation(
        self, command_id: CommandId
    ) -> WorkspaceCommandInvocation:
        if command_id not in (CommandId.EDIT_UNDO, CommandId.EDIT_REDO):
            raise ValueError("command_id must be EDIT_UNDO or EDIT_REDO")
        snapshot = self._command_router.snapshot()
        return WorkspaceCommandInvocation(
            f"command-invocation-{uuid4().hex}",
            command_id,
            snapshot.workspace_revision,
            target=snapshot.current_target,
        )

    def _dispatch_edit_invocation(
        self, invocation: WorkspaceCommandInvocation
    ) -> WorkspaceCommandResult:
        if invocation.command_id not in (CommandId.EDIT_UNDO, CommandId.EDIT_REDO):
            raise ValueError("invocation must be EDIT_UNDO or EDIT_REDO")
        result = self._command_router.dispatch(invocation)
        self._accept_command_result(result)
        return result

    def _accept_command_result(self, result: WorkspaceCommandResult) -> bool:
        if not (
            result.shell_effect is not None
            and result.shell_effect.kind
            is CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
        ):
            self._stop_workspace_layout_motion()
        if result.status is CommandResultStatus.EFFECT_REQUIRED:
            outcome = self._effect_executor.consume(result)
            if not outcome.succeeded and outcome.detail is not None:
                self.statusBar().showMessage(outcome.detail, 5_000)
            return outcome.succeeded
        if (
            result.status is CommandResultStatus.EXECUTED
            and result.origin.command_id
            in {CommandId.DOCUMENT_SAVE, CommandId.DOCUMENT_SAVE_AS}
        ):
            target = result.origin.target
            runtime = (
                None if target is None else self._tabs_by_id.get(target.tab_id)
            )
            if runtime is not None:
                self._clear_save_attention(runtime)
        self._sync_from_workspace()
        self._project_welcome_feedback(result)
        if result.status is CommandResultStatus.EXECUTED:
            target = result.origin.target
            runtime = None if target is None else self._tabs_by_id.get(target.tab_id)
            if runtime is not None:
                runtime.timeline._clear_timeline_rejection_feedback()
            return True
        target = result.origin.target
        runtime = None if target is None else self._tabs_by_id.get(target.tab_id)
        if runtime is not None:
            code = (
                None
                if result.origin.command_id
                in {
                    CommandId.EDIT_RENAME_TRACK,
                    CommandId.EDIT_REORDER_TRACK,
                    CommandId.EDIT_ADD_TRACK,
                    CommandId.EDIT_REMOVE_TRACK,
                    CommandId.EDIT_SET_TRACK_LOCK,
                    CommandId.EDIT_SET_TRACK_SYNC_LOCK,
                    CommandId.EDIT_SET_TRACK_MUTE,
                    CommandId.EDIT_SET_TRACK_SOLO,
                }
                else _timeline_command_rejection_code(result)
            )
            if code is None:
                runtime.timeline._clear_timeline_rejection_feedback()
            else:
                runtime.timeline._set_timeline_rejection_feedback(
                    runtime.timeline.selected_clip_id,
                    code,
                )
        cause_code = None
        if (
            result.project_edit_result is not None
            and result.project_edit_result.error is not None
        ):
            cause_code = (
                result.project_edit_result.error.cause_code
                or result.project_edit_result.error.details.get("core_code")
            )
        elif result.owner_error is not None:
            for k, v in result.owner_error.details:
                if k == "cause_code":
                    cause_code = v
                    break

        message = result.status.value
        clip_rejection = (
            None
            if result.command_rejection is None
            else result.command_rejection.details
        )
        clip_reason = _clip_command_reason(clip_rejection)
        if (
            result.origin.command_id is CommandId.EDIT_REMOVE_TRACK
            and cause_code == "entity_in_use"
        ):
            message = self.tr("Non-empty track cannot be deleted")
        elif cause_code == "track_locked":
            message = self.tr("The track is locked")
        elif (
            result.origin.command_id in _CLIP_COMMAND_IDS
            and clip_reason is not None
        ):
            message = _clip_command_reason_text(clip_reason)
        elif (
            result.origin.command_id in _CLIP_COMMAND_IDS
            and isinstance(cause_code, str)
            and cause_code in _CLIP_COMMAND_REASON_TEXT
        ):
            message = _clip_command_reason_text(cause_code)
        elif (
            placement_text := _placement_cause_text(
                result.origin.command_id, cause_code
            )
        ) is not None:
            message = placement_text
        elif result.command_rejection is not None:
            message = result.command_rejection.code.value
        elif (
            result.project_edit_result is not None
            and result.project_edit_result.error is not None
        ):
            message = _product_owner_error_text(result.project_edit_result.error)
        elif result.owner_error is not None:
            message = _product_owner_error_text(result.owner_error)
        self.statusBar().showMessage(message, 5_000)
        return False

    def _project_actions(self, snapshot: WorkspaceCommandStateSnapshot) -> None:
        for key, command_id in self._action_commands.items():
            state = snapshot.state_for(command_id)
            action = self._actions[key]
            action.setVisible(state.visible)
            action.setEnabled(state.enabled)
            if state.checked is not None:
                action.setCheckable(True)
                action.setChecked(state.checked)
            feedback = _command_feedback_text(action, state.reason_code)
            action.setStatusTip(feedback)
            action.setToolTip(feedback)
            if key.startswith("timeline_"):
                for runtime in self._tabs_by_id.values():
                    buttons = runtime.workspace_layout.timeline_tool_buttons
                    for button in buttons:
                        if button.defaultAction() is not action:
                            continue
                        # The press transfers command ownership to the Timeline,
                        # so "input is owned elsewhere" must not leave this entry
                        # dead; every other reason still disables it.
                        tool_enabled, tool_feedback = _timeline_tool_projection(
                            action, state
                        )
                        button.setEnabled(tool_enabled)
                        button.setStatusTip(tool_feedback)
                        button.setToolTip(tool_feedback)
        for key, command_id in _TIMELINE_EDIT_TOOL_COMMANDS:
            action = self._actions[key]
            enabled, tool_feedback = _timeline_tool_projection(
                action,
                snapshot.state_for(command_id),
            )
            for runtime in self._tabs_by_id.values():
                button = runtime.workspace_layout.timeline_edit_tool_buttons[key]
                button.setEnabled(enabled)
                button.setStatusTip(tool_feedback)
                button.setToolTip(tool_feedback)
        for runtime in self._tabs_by_id.values():
            local = self._command_router.snapshot_for(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
                runtime_id=runtime.runtime_id,
                runtime_generation=runtime.runtime_generation,
            )
            if local is not None:
                program_state = local.state_for(
                    CommandId.EDIT_APPLY_PROGRAM_SETTINGS
                )
                runtime.program_settings_panel.update_command_state(
                    program_state,
                    ""
                    if program_state.reason_code is None
                    else _command_reason_text(program_state.reason_code),
                )
                if runtime.export_runtime is not None:
                    runtime.export_runtime.project_command_snapshot(local)
                runtime.workspace_layout.export_return_button.setToolTip(
                    self.tr("Back to Properties")
                )
                runtime.workspace_layout.export_return_button.setStatusTip(
                    self.tr("Back to Properties")
                )

    def _target_for_tab(self, tab: ProjectTabState) -> WorkspaceCommandTarget:
        snapshot = self._command_router.snapshot_for(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
        )
        if snapshot is None:
            raise RuntimeError("Project command target is no longer live")
        return WorkspaceCommandTarget(
            snapshot.tab_id,
            snapshot.session_id,
            snapshot.runtime_id,
            snapshot.runtime_generation,
            snapshot.tab_revision,
            snapshot.session_revision,
            snapshot.project_revision,
            snapshot.runtime_revision,
            snapshot.command_revision,
            snapshot.focus_scope,
            snapshot.focus_epoch,
            snapshot.selection_correlation,
        )

    def _advance_playhead_and_projection_for_tab(
        self,
        tab: ProjectTabState,
        playhead: Time,
    ) -> tuple[WorkspaceCommandTarget, _TabProjection, bool] | None:
        """Advance this tab's playhead and read the projection that names it.

        The command target is a field of the projected snapshot, and a changed
        Program position makes a new instant of both. Deriving the projection to
        compare the playhead, updating the interaction and deriving it again
        read (and republished) the whole coherent command workspace twice for
        the same instant. The command owner now advances the position from its
        own interaction record and reads once, so this path reads the Project of
        one accepted position once and hands that same projection to the
        Timeline envelope, the canvas selection and the Clip overlay.

        Returns ``None`` when this tab is no longer live with this identity.
        """

        return self._command_router._projection.advance_playhead_and_projection(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
            playhead=playhead,
        )

    def _publish_qt_interaction(self) -> None:
        if not hasattr(self, "_interaction_observer"):
            return
        try:
            if not self._actions or not hasattr(self, "_window_chrome"):
                return
        except RuntimeError:
            return
        focus_scope, modal_active, ime_composing = self._interaction_observer.observe()
        if modal_active or ime_composing or focus_scope is not FocusScope.TIMELINE:
            self._cancel_all_runtime_drags()
        self._command_router.update_application_interaction(
            modal_active=modal_active
        )
        snapshot = self._command_router.snapshot()
        target = snapshot.current_target
        if target is not None:
            runtime = self._tabs_by_id.get(target.tab_id)
            try:
                self._command_router.update_interaction(
                    target=target,
                    focus_scope=focus_scope,
                    modal_active=modal_active,
                    ime_composing=ime_composing,
                    magnetic_enabled=(
                        None
                        if runtime is None
                        else runtime.timeline.magnetic_enabled
                    ),
                    magnetic_track_ids=(
                        None
                        if runtime is None
                        else runtime.timeline.magnetic_enabled_track_ids()
                    ),
                    target_media_track_ids=(
                        None
                        if runtime is None
                        else self._target_media_track_ids(runtime)
                    ),
                )
            except ValueError:
                pass
        self._project_actions(self._command_router.snapshot())
        if target is not None:
            runtime = self._tabs_by_id.get(target.tab_id)
            if runtime is not None:
                # A modal/menu close is observed here; catch up any Program
                # position that advanced while input was owned elsewhere.
                self._flush_pending_program_playhead(runtime)

    def _publish_placement_selection(
        self,
        tab: ProjectTabState,
        clip_ids: tuple[str, ...],
    ) -> None:
        """Select the Clips one placement command just created.

        The command already advanced the live interaction (and may have pruned a
        selection it replaced), so the post-command selection is published
        against the *current* target rather than the pre-dispatch one. A tab
        that is no longer live has no selection left to publish.
        """

        try:
            target = self._target_for_tab(tab)
        except RuntimeError:
            return
        self._command_router.update_interaction(
            target=target,
            selected_clip_ids=clip_ids,
            primary_clip_id=clip_ids[0],
            focus_scope=FocusScope.TIMELINE,
        )

    def _publish_timeline_render(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        *,
        view_model: object | None = None,
        expected_renderer_epoch: int | None = None,
        expected_render_generation: int | None = None,
        target: object | None = None,
        projection: object | None = None,
    ) -> bool:
        """Publish one accepted Timeline envelope for this tab.

        A caller that already holds the exact target and projection of this
        instant - the Program playhead path, which must re-read them after the
        interaction update that advances its runtime revision - passes them in
        rather than making the publisher derive the same coherent command state
        again.
        """

        if (
            tab.tab_id != runtime.tab_id
            or tab.session_id != runtime.session_id
            or tab.runtime_id != runtime.runtime_id
            or tab.runtime_generation != runtime.runtime_generation
        ):
            return False
        if projection is None:
            try:
                if target is None:
                    target = self._target_for_tab(tab)
                projection = self._command_router._projection.tab_projection(
                    target
                )
            except (RuntimeError, ValueError):
                return False
        if projection is None:
            return False

        command_snapshot = projection.snapshot
        project = projection.session.project
        bounds = {}
        effect_targets = {}
        for clip in project.timeline.clips:
            for effect in clip.effects:
                identity = _effect_overlay_identity(clip.id, effect.id)
                effect_targets[identity] = (clip.id, effect.id)
                bounds[identity] = (
                    clip.timeline_range.start, clip.timeline_range.end, None, True,
                )
        for transition in project.timeline.transitions:
            left = project.timeline.get_clip(transition.left_clip_id)
            right = (project.timeline.get_clip(transition.right_clip_id)
                     if transition.right_clip_id is not None else left)
            bounds[transition.id] = (
                left.timeline_range.start, right.timeline_range.end,
                left.timeline_range.end if transition.is_two_clip else None,
                transition.is_two_clip,
            )
        runtime.timeline._overlay_bounds = bounds
        runtime.effect_overlay_targets = effect_targets
        selection = projection.interaction.selection
        owner = runtime.render_owner
        if expected_renderer_epoch is None:
            expected_renderer_epoch = owner.renderer_epoch
        if expected_render_generation is None:
            expected_render_generation = owner.render_generation
        owner_kwargs = dict(
            tab_id=command_snapshot.tab_id,
            session_id=command_snapshot.session_id,
            runtime_id=command_snapshot.runtime_id,
            runtime_generation=command_snapshot.runtime_generation,
            tab_revision=command_snapshot.tab_revision,
            session_revision=command_snapshot.session_revision,
            project_revision=command_snapshot.project_revision,
            runtime_revision=command_snapshot.runtime_revision,
            selection_correlation=selection.selection_correlation,
            selected_clip_ids=selection.selected_clip_ids,
            primary_clip_id=selection.primary_clip_id,
            playhead=projection.playhead,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
            caption_cue_id=(
                runtime.selected_overlay_id
                or runtime.caption_selected_cue_id
                or runtime.graphics_selected_object_id
            ),
        )
        if view_model is None:
            envelope = owner.publish_selection(**owner_kwargs)
        else:
            envelope = owner.publish_view_model(
                view_model,
                markers=tuple(projection.session.project.sequence.markers),
                **owner_kwargs,
            )
        if envelope is None:
            return False
        accepted = runtime.timeline._set_render_envelope(envelope)
        if not accepted and not (
            runtime.timeline._renderer_state == "loading"
            and runtime.timeline._quick_view is None
        ):
            return False
        # The canvas object view is scoped to the accepted interaction instant,
        # so it is republished with the same envelope: selection, Project
        # revision and Program position changes all reach the canvas together,
        # and a gesture that belonged to the previous instant is reclaimed.
        self._refresh_canvas_selection_editor(
            runtime, tab, tab_projection=projection
        )
        # The single-Clip Transform overlay resolves its Crop-aware geometry at
        # one Clip-local instant, so the accepted Program position reaches it
        # with the same envelope. Only the instant is republished: the numeric,
        # effect and keyframe panels keep their state and typed drafts.
        self._sync_clip_compositing_instant(
            runtime,
            project=project,
            playhead=projection.playhead,
        )
        return True

    def _sync_clip_compositing_instant(
        self,
        runtime: _TabRuntime,
        *,
        project: object,
        playhead: Time,
    ) -> None:
        """Publish the accepted Program instant to the bound Clip overlay.

        The overlay is bound by selection/revision, not by time; a seek only
        changes which Clip-local instant its geometry is resolved at. A missing
        binding, another tab, or a Clip that no longer resolves is left alone
        instead of guessing a time, and an unaccepted Program position never
        reaches here because this path only runs for an accepted envelope.

        The envelope's own accepted Project and Program position are passed in
        rather than read again: they describe exactly the instant being
        published, and re-reading them costs another session observation per
        accepted frame.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        projection = runtime.preview_panel.clip_compositing_projection()
        if projection is None:
            return
        try:
            clip = project.timeline.get_clip(projection.clip_id)
        except (CoreError, AttributeError):
            return
        runtime.preview_panel.set_clip_compositing_local_time(
            clip_local_time(clip.timeline_range, playhead)
        )

    def _accept_timeline_viewport(
        self,
        runtime: _TabRuntime,
        proposal: object,
    ) -> bool:
        if not isinstance(proposal, _TimelineViewportProposal):
            return False
        if (
            not runtime.viewport_acceptance_open
            or self._tabs_by_id.get(runtime.tab_id) is not runtime
        ):
            return False
        requires_focus = getattr(
            runtime.timeline,
            "_viewport_proposal_requires_focus",
            True,
        )
        if not isinstance(requires_focus, bool):
            return False
        binding = runtime.drag_binding
        pointer = runtime.timeline._pointer_state
        envelope = runtime.render_owner.envelope
        projection: _TabProjection | None = None
        if binding is not None and pointer is not None:
            # Only vertical Move scrolling can reveal the new-Track band.
            # The frozen binding owns the same focus/selection/revision gate
            # as release; viewport changes never weaken that correlation.
            if (
                pointer.mode.value != "move"
                or envelope is None
                or proposal.payload.horizontal_scale
                != envelope.viewport.horizontal_scale
                or proposal.payload.offset_x != envelope.viewport.offset_x
            ):
                return False
            target = binding.vertical_scroll_target()
        else:
            accepted = self._command_router._accept_timeline_viewport_proposal(
                proposal,
                require_focus=requires_focus,
            )
            if accepted is None:
                return False
            target, projection = accepted
        return self._apply_timeline_viewport_proposal(
            runtime,
            proposal,
            target=target,
            projection=projection,
        )

    def _publish_timeline_selection(
        self,
        runtime: _TabRuntime,
        selection: object,
        *,
        primary_clip_id: object = None,
    ) -> None:
        runtime.selected_overlay_id = ""
        if runtime.drag_binding is not None:
            self._cancel_runtime_drag(runtime)
        tab = next(
            (item for item in self._workspace.observe().tabs if item.tab_id == runtime.tab_id),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return
        expected_renderer_epoch = runtime.render_owner.renderer_epoch
        expected_render_generation = runtime.render_owner.render_generation
        target = self._target_for_tab(tab)
        if selection is None:
            selected = ()
        elif isinstance(selection, tuple):
            selected = tuple(str(clip_id) for clip_id in selection)
        else:
            selected = (str(selection),)
        if selected:
            projection = runtime.render_owner.projection
            if projection is not None:
                try:
                    for clip_id in selected:
                        projection._resolve_visual_key(clip_id)
                except (KeyError, TypeError):
                    return
        resolved_primary = None
        if selected:
            resolved_primary = selected[0]
            if isinstance(primary_clip_id, str) and primary_clip_id in selected:
                resolved_primary = primary_clip_id
        try:
            self._command_router.update_interaction(
                target=target,
                selected_clip_ids=selected,
                primary_clip_id=resolved_primary,
            )
        except (RuntimeError, ValueError):
            return
        self._publish_timeline_render(
            runtime,
            tab,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )
        self._refresh_clip_compositing_editor(runtime, tab)
        self._project_inspector_selection(
            runtime, tab, selected, guide_page=True
        )
        self._project_actions(self._command_router.snapshot())

    def _project_inspector_selection(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        selected: tuple[str, ...],
        *,
        guide_page: bool,
    ) -> None:
        """Project the accepted selection onto the Inspector's object context.

        ``selected`` must always be the accepted interaction membership, never
        a render or command-target copy, so the Inspector cannot keep a category
        set that names a Clip the accepted Project no longer contains. A
        user-initiated selection (``guide_page``) moves to the page that
        selection owns; an accepted Project edit only narrows availability, so
        ``set_context`` falls back when the current page stopped applying while
        a still-valid page (program, scopes, captions, ...) is left untouched.
        """

        inspector = runtime.program_settings_panel.inspector
        if self._selection_owns_video_editors(runtime, tab, selected):
            inspector.set_context("video", len(selected))
            if guide_page and inspector.current_page() not in (
                "video",
                "keyframes",
                "effects",
                "color",
            ):
                inspector.show_page("video")
            return
        if len(selected) == 1:
            inspector.set_context("audio", 1)
            if guide_page:
                inspector.show_page("audio")
            return
        inspector.set_context(
            "multi" if selected else "empty", len(selected)
        )
        if guide_page:
            inspector.show_page("program")

    def _live_selection_ids(
        self, runtime: _TabRuntime, tab: ProjectTabState
    ) -> tuple[str, ...]:
        """Return the accepted selection ids the accepted Project still has."""

        selection = self._current_selection(runtime)
        if selection is None:
            return ()
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return ()
        live_ids = {
            item.id for track in project.timeline.tracks for item in track.items
        }
        return tuple(
            clip_id
            for clip_id in selection.selected_clip_ids
            if clip_id in live_ids
        )

    def _refresh_inspector_after_edit(
        self, runtime: _TabRuntime, tab: ProjectTabState
    ) -> None:
        """Clear an Inspector context whose Clip the accepted Project lost.

        Only a context that was derived from a selected Clip is re-projected: a
        context the user opened without any selection (program, scopes,
        captions, audio mixing on an unselected Clip) never becomes narrower
        just because an unrelated edit committed a new Project revision.
        """

        inspector = runtime.program_settings_panel.inspector
        if inspector.object_context() == "empty":
            return
        self._project_inspector_selection(
            runtime,
            tab,
            self._live_selection_ids(runtime, tab),
            guide_page=False,
        )

    def _selection_owns_video_editors(
        self,
        runtime: _TabRuntime,
        tab: ProjectTabState,
        selected: tuple[str, ...],
    ) -> bool:
        """True when the selection is exactly one Clip with a video Element.

        The property families follow the object the user selected, not the
        monitor projection that happens to be bound at this moment: a video Clip
        keeps its Transform/keyframe/effect/color pages even while a refresh is
        still publishing the compositing editor.
        """

        if len(selected) != 1:
            return False
        if runtime.preview_panel.clip_compositing_projection() is not None:
            return True
        try:
            project = self._project_for_tab(tab)
        except RuntimeError:
            return False
        clip = _timeline_clip(project, selected[0])
        if clip is None:
            return False
        return any(
            getattr(getattr(element, "kind", None), "value", None) == "video"
            for element in getattr(clip, "elements", ())
        )

    def _publish_selection_gesture(
        self, runtime: _TabRuntime, active: bool,
    ) -> None:
        """Gate commands during a selection gesture without an edit binding."""
        self._set_timeline_escape_shortcut_enabled(not active)
        target = self._command_router.snapshot().current_target
        if target is None or target.tab_id != runtime.tab_id:
            return
        self._command_router.update_interaction(
            target=target, timeline_drag_active=active,
        )
        self._project_actions(self._command_router.snapshot())
        if not active:
            self._flush_pending_program_playhead(runtime)

    def _publish_timeline_drag(self, runtime: _TabRuntime, active: bool) -> None:
        # The titlebar owns a window Escape shortcut for fullscreen. During a
        # Timeline drag, let the private Quick adapter receive Escape so it can cancel the
        # visual gesture before that shortcut is restored on release.
        self._set_timeline_escape_shortcut_enabled(not active)
        resource_runtime = runtime.timeline_resource_runtime
        if resource_runtime is not None:
            # Rebuildable filmstrip work yields to the foreground gesture.
            if active:
                resource_runtime.suspend_filmstrip()
            else:
                resource_runtime.resume_filmstrip()
        tab = next(
            (item for item in self._workspace.observe().tabs if item.tab_id == runtime.tab_id),
            None,
        )
        if tab is None:
            return
        if runtime.timeline.has_active_blade or runtime.timeline.has_active_playhead_scrub:
            # A razor press or a ruler/playhead scrub owns no Timeline edit
            # binding or drag state; only the Escape arbitration above is needed
            # so it stays cancellable.
            return
        if runtime.timeline.has_active_caption_cue_drag:
            # A caption cue gesture is session-only and dispatches through the
            # Caption command path, so it owns no Clip drag binding. Only the
            # Escape arbitration above belongs to this lifecycle call.
            return
        if not active:
            self._flush_pending_program_playhead(runtime)
            binding = runtime.drag_binding
            if binding is not None:
                QTimer.singleShot(
                    0,
                    lambda owned=runtime, captured=binding: self._finish_drag_release(
                        owned,
                        captured,
                    ),
                )
            return
        target = self._target_for_tab(tab)
        focus_scope, modal_active, ime_composing = (
            self._interaction_observer.observe()
        )
        self._command_router.update_interaction(
            target=target,
            focus_scope=focus_scope,
            modal_active=modal_active,
            ime_composing=ime_composing,
            timeline_drag_active=active,
        )
        if runtime.timeline.has_active_marker_drag:
            # A Sequence marker drag owns no Timeline clip binding; only the
            # Escape arbitration above is needed so it stays cancellable.
            return
        target = self._target_for_tab(tab)
        runtime.drag_binding = self._timeline_drag_owner.begin(
            target=target,
            drag_id=f"timeline-drag-{uuid4().hex}",
        )
        binding = runtime.drag_binding
        if binding is None:
            runtime.timeline.cancel_active_drag()
            self._publish_drag_inactive(runtime)
        else:
            adapter = runtime.timeline
            # App-only lifecycle callers own a valid binding but have no pointer
            # gesture to receive transient move/trim bounds.
            if adapter.has_active_drag:
                drag_state = adapter._pointer_state
                if drag_state is None:
                    accepted = False
                elif drag_state.mode.value == "move":
                    plan = binding.move_plan
                    accepted = adapter._set_active_move_bounds(
                        clip_id=plan.primary_clip_id,
                        primary_track_id=plan.primary_track_id,
                        target_track_ids=tuple(
                            target.track_id for target in plan.targets
                        ),
                        new_track_id=(
                            None if plan.new_track is None else plan.new_track.id
                        ),
                        new_track_kind=(
                            None
                            if plan.new_track is None
                            else plan.new_track.kind.value
                        ),
                    )
                elif drag_state.mode.value in (
                    "ripple_trim_start",
                    "ripple_trim_end",
                ):
                    ripple = binding.ripple_trim_bounds
                    if ripple is None:
                        accepted = False
                    else:
                        accepted = adapter._set_active_ripple_trim_bounds(
                            clip_id=ripple.clip_id,
                            start_min=ripple.start_min,
                            start_max=ripple.start_max,
                            end_min=ripple.end_min,
                            end_max=ripple.end_max,
                        )
                elif drag_state.mode.value == "roll_trim":
                    roll = binding.roll_trim_bounds
                    if roll is None:
                        accepted = False
                    else:
                        accepted = adapter._set_active_roll_trim_bounds(
                            clip_id=roll.clip_id,
                            right_clip_id=roll.right_clip_id,
                            delta_min=roll.delta_min,
                            delta_max=roll.delta_max,
                        )
                elif drag_state.mode.value == "slip":
                    slip = binding.slip_bounds
                    if slip is None:
                        accepted = False
                    else:
                        accepted = adapter._set_active_slip_bounds(
                            clip_id=slip.clip_id,
                            delta_min=slip.delta_min,
                            delta_max=slip.delta_max,
                        )
                elif drag_state.mode.value == "slide":
                    slide = binding.slide_bounds
                    if slide is None:
                        accepted = False
                    else:
                        accepted = adapter._set_active_slide_bounds(
                            clip_id=slide.clip_id,
                            delta_min=slide.delta_min,
                            delta_max=slide.delta_max,
                            left_clip_ids=slide.left_clip_ids,
                            right_clip_ids=slide.right_clip_ids,
                        )
                else:
                    bounds = binding.trim_bounds
                    if bounds is None:
                        accepted = False
                    else:
                        accepted = adapter._set_active_trim_bounds(
                            clip_id=bounds.clip_id,
                            start_min=bounds.start_min,
                            start_max=bounds.start_max,
                            end_min=bounds.end_min,
                            end_max=bounds.end_max,
                        )
                if not accepted:
                    self._cancel_runtime_drag(runtime)
        self._project_actions(self._command_router.snapshot())

    def _finish_drag_release(
        self,
        runtime: _TabRuntime,
        binding: _WorkspaceTimelineDragBinding,
    ) -> None:
        if runtime.drag_binding is not binding:
            return
        self._cancel_runtime_drag(runtime)

    def _cancel_runtime_drag(self, runtime: _TabRuntime) -> None:
        self._set_timeline_escape_shortcut_enabled(True)
        binding = runtime.drag_binding
        runtime.drag_binding = None
        if binding is not None:
            binding.cancel()
        runtime.timeline.cancel_active_drag()
        self._publish_drag_inactive(runtime)

    def _set_timeline_escape_shortcut_enabled(self, enabled: bool) -> None:
        try:
            self._window_chrome.titlebar._fullscreen_escape.setEnabled(enabled)
        except RuntimeError:
            return

    def _cancel_all_runtime_drags(self) -> None:
        for runtime in tuple(self._tabs_by_id.values()):
            if (
                runtime.drag_binding is not None
                or runtime.timeline.has_active_drag
                or runtime.timeline.has_active_marker_drag
                or runtime.timeline.has_active_playhead_scrub
                or runtime.timeline.has_active_blade
                or runtime.timeline.has_active_caption_cue_drag
            ):
                self._cancel_runtime_drag(runtime)

    def _publish_drag_inactive(self, runtime: _TabRuntime) -> None:
        tab = next(
            (item for item in self._workspace.observe().tabs if item.tab_id == runtime.tab_id),
            None,
        )
        if (
            tab is None
            or tab.session_id != runtime.session_id
            or tab.runtime_id != runtime.runtime_id
            or tab.runtime_generation != runtime.runtime_generation
        ):
            return
        try:
            target = self._target_for_tab(tab)
            focus_scope, modal_active, ime_composing = (
                self._interaction_observer.observe()
            )
            self._command_router.update_interaction(
                target=target,
                focus_scope=focus_scope,
                modal_active=modal_active,
                ime_composing=ime_composing,
                timeline_drag_active=False,
            )
        except (RuntimeError, ValueError):
            return
        self._project_actions(self._command_router.snapshot())
        # The interaction no longer reports an active drag; catch up any
        # Program position that advanced while the gesture owned input.
        self._flush_pending_program_playhead(runtime)

    def _apply_tab_label(self, tab: object, runtime: _TabRuntime, index: int) -> None:
        """Project one tab's identity, dirty marker and durable attention."""

        if index < 0:
            return
        attention = runtime.save_failure_message
        marker = " *" if tab.is_dirty else ""
        self._tabs.setTabText(
            index,
            f"{tab.display_name}{marker}{' !' if attention else ''}",
        )
        tooltip = "\n".join((tab.display_name, str(tab.path)))
        if attention:
            tooltip = "\n".join((tooltip, attention))
        self._tabs.setTabToolTip(index, tooltip)

    def _refresh_tab_labels(self) -> None:
        state = self._workspace.observe()
        for tab in state.tabs:
            runtime = self._tabs_by_id.get(tab.tab_id)
            if runtime is None:
                continue
            self._apply_tab_label(tab, runtime, self._tabs.indexOf(runtime.page))

    @staticmethod
    def _runtime_matches_target(
        runtime: _TabRuntime | None,
        target: WorkspaceCommandTarget,
    ) -> bool:
        return (
            runtime is not None
            and runtime.tab_id == target.tab_id
            and runtime.session_id == target.session_id
            and runtime.runtime_id == target.runtime_id
            and runtime.runtime_generation == target.runtime_generation
        )

    def _dispatch_timeline_viewport_command(
        self,
        command_id: CommandId,
    ) -> WorkspaceCommandResult:
        if command_id not in {
            CommandId.VIEW_TIMELINE_ZOOM_IN,
            CommandId.VIEW_TIMELINE_ZOOM_OUT,
            CommandId.VIEW_TIMELINE_FIT_SEQUENCE,
            CommandId.VIEW_TIMELINE_FIT_SELECTION,
        }:
            raise ValueError("command_id must be a Timeline viewport command")
        self._publish_qt_interaction()
        snapshot = self._command_router.snapshot()
        target = snapshot.current_target
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-viewport-command-{uuid4().hex}",
                command_id,
                snapshot.workspace_revision,
                target=target,
            )
        )
        self._accept_command_result(result)
        return result

    def _dispatch_blade_split(
        self,
        runtime: _TabRuntime,
        request: object,
    ) -> WorkspaceCommandResult | None:
        """Commit one card-face razor hit through the unique Split owner.

        The razor result is only valid for the exact render-envelope identity
        that armed it. The press-time correlation is re-validated against the
        current runtime, tab and router revisions *before* any selection or
        playhead mutation, so a stale result can never be re-targeted at the
        latest tab or Project state.
        """

        if not isinstance(request, _BladeSplitRequest):
            return None
        correlation = request.correlation
        intent = request.intent
        if not isinstance(intent, SplitClipIntent):
            return None
        state = self._workspace.observe()
        if state.status is not WorkspaceStatus.ACTIVE:
            return None
        if state.current_tab_id != correlation.tab_id:
            return None
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == correlation.tab_id
            ),
            None,
        )
        if tab is None or tab.status is not ProjectTabStatus.READY:
            return None
        if (
            runtime.tab_id != correlation.tab_id
            or runtime.session_id != correlation.session_id
            or runtime.runtime_id != correlation.runtime_id
            or runtime.runtime_generation != correlation.runtime_generation
            or tab.session_id != correlation.session_id
            or tab.runtime_id != correlation.runtime_id
            or tab.runtime_generation != correlation.runtime_generation
        ):
            return None
        self._publish_qt_interaction()
        target = self._target_for_tab(tab)
        try:
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError):
            return None
        if projection is None or projection.interaction.timeline_drag_active:
            return None
        snapshot = projection.snapshot
        if (
            snapshot.tab_revision != correlation.tab_revision
            or snapshot.session_revision != correlation.session_revision
            or snapshot.project_revision != correlation.project_revision
            or snapshot.runtime_revision != correlation.runtime_revision
        ):
            return None
        # The frozen hit owns the target Clip and frame; publish them together
        # so the command resolves the hit card rather than an unrelated
        # selection. The committed transaction republishes the documented
        # left/right selection in ``_publish_split_selection``.
        try:
            self._command_router.update_interaction(
                target=target,
                playhead=intent.at,
                selected_clip_ids=(intent.clip_id,),
                primary_clip_id=intent.clip_id,
            )
        except (RuntimeError, ValueError):
            return None
        target = self._target_for_tab(tab)
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-blade-command-{uuid4().hex}",
                CommandId.EDIT_SPLIT,
                snapshot.workspace_revision,
                target=target,
            )
        )
        self._accept_command_result(result)
        return result

    def _prepare_timeline_tool(
        self,
        runtime: _TabRuntime,
        key: str,
    ) -> bool:
        """Establish the Timeline command context for one toolbar entry.

        One rule covers every Timeline toolbar entry (history, viewport, edit and
        mode): the press finishes the focused field's own commit boundary, commits
        any open IME composition, moves the keyboard into the Timeline and
        re-projects the command state from fresh tab facts. The playhead and the
        Timeline selection are never touched, and no QAction is force-enabled:
        each command keeps its own owner, enable state, lock, modal, drag and
        target checks.

        Returns True when the context was established for the current tab.
        """

        if not isinstance(key, str) or not key:
            raise ValueError("Timeline tool key must be a non-empty string")
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return False
        if runtime is not self._current_runtime():
            return False
        # Commit any open IME composition, then let the field that loses focus
        # apply its own documented boundary before the command reads state.
        input_method = QApplication.inputMethod()
        if input_method is not None:
            input_method.commit()
        runtime.timeline._focus_input()
        QApplication.processEvents()
        self._publish_qt_interaction()
        return True

    def _activate_timeline_edit_tool(
        self,
        runtime: _TabRuntime,
        key: str,
    ) -> WorkspaceCommandResult | None:
        """Run an explicit edit tool through the unique Timeline owner.

        A pointer activation of a Timeline edit entry carries its own context:
        the same click that activates the button moves keyboard focus into the
        Timeline, exactly like clicking the editing canvas. That finishes any
        field's own commit boundary first (so a draft is written by its owner,
        not replayed against a stale target) and then re-projects the command
        state from fresh tab facts before the shared QAction fires. The playhead
        and the Timeline selection are never touched by this step.
        """

        if key not in dict(_TIMELINE_EDIT_TOOL_COMMANDS):
            raise ValueError("Unknown Timeline edit tool")
        # The press already prepared the context; this keeps programmatic
        # activation (a bare ``click()``) equivalent to a pointer activation.
        if not self._prepare_timeline_tool(runtime, key):
            return None
        action = self._actions[key]
        if not action.isEnabled():
            message = action.statusTip() or action.text().replace("&", "")
            self.statusBar().showMessage(message, 5_000)
            return None
        action.trigger()
        return None

    def _dispatch_timeline_command(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
        at: object,
    ) -> WorkspaceCommandResult | None:
        if command_id not in {
            CommandId.EDIT_DELETE,
            CommandId.EDIT_SPLIT,
        }:
            raise ValueError("Timeline local command is not Delete or Split")
        tab = next(
            (item for item in self._workspace.observe().tabs if item.tab_id == runtime.tab_id),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None
        if command_id is CommandId.EDIT_SPLIT and not isinstance(at, Time):
            raise TypeError("Split command requires a Core Time")
        self._publish_qt_interaction()
        target = self._target_for_tab(tab)
        focus_scope, modal_active, ime_composing = (
            self._interaction_observer.observe()
        )
        if (
            command_id is CommandId.EDIT_SPLIT
            and focus_scope is FocusScope.TIMELINE
            and not modal_active
            and not ime_composing
        ):
            projection = self._command_router._projection.tab_projection(target)
            if (
                projection is not None
                and not projection.interaction.timeline_drag_active
                and projection.interaction.selection is not None
                and projection.interaction.selection.selected_clip_ids
            ):
                self._command_router.update_interaction(
                    target=target,
                    playhead=at,
                )
                target = self._target_for_tab(tab)
        if (command_id is CommandId.EDIT_DELETE and runtime.selected_overlay_id
                and focus_scope is FocusScope.TIMELINE
                and not modal_active and not ime_composing):
            project = self._current_project_for(runtime)
            identity = runtime.selected_overlay_id
            if project is not None:
                effect_target = runtime.effect_overlay_targets.get(identity)
                if effect_target is not None:
                    return self._dispatch_effect_command(
                        runtime, CommandId.EDIT_REMOVE_CLIP_EFFECT,
                        RemoveClipEffectCommandPayload(*effect_target),
                    )
                transition = next((item for item in project.timeline.transitions
                                   if item.id == identity), None)
                if transition is not None:
                    panel = runtime.transition_inspection_panel
                    expected = panel._expected_version()
                    if expected is not None:
                        return self._dispatch_transition_request(
                            runtime, _TransitionCommitRequest(
                                action="delete", expected=expected,
                                transition_id=identity,
                            ),
                        )
            return None
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-command-{uuid4().hex}",
                command_id,
                snapshot.workspace_revision,
                target=target,
            )
        )
        self._accept_command_result(result)
        return result

    def _dispatch_append(
        self,
        runtime: _TabRuntime,
    ) -> WorkspaceCommandResult | None:
        """Start one async fresh-admission Append continuation for this tab."""
        source_runtime = runtime.source_runtime
        if source_runtime is None or source_runtime.current_asset is None:
            return None

        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None

        # A new request supersedes any earlier in-flight admission.
        source_runtime.cancel_append_admission()
        self._pending_append_tokens.pop(runtime.tab_id, None)

        token = source_runtime.begin_append_admission()
        if token is None:
            return None
        self._pending_append_tokens[runtime.tab_id] = token
        return None

    def _resume_append(
        self,
        runtime: _TabRuntime,
        token: object,
        evaluation: object,
    ) -> WorkspaceCommandResult | None:
        """Resume one Append attempt after owner-issued fresh evidence returns."""
        expected = self._pending_append_tokens.get(runtime.tab_id)
        if expected is None or expected != token:
            return None
        self._pending_append_tokens.pop(runtime.tab_id, None)

        source_runtime = runtime.source_runtime
        if source_runtime is None or self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None

        # Re-validate tab/session/runtime/project/source-context correlation.
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if (
            tab is None
            or tab.session_id != token.session_id
            or tab.runtime_id != token.runtime_id
            or tab.runtime_generation != token.runtime_generation
            or tab.project_revision != token.project_revision
        ):
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
            context = session._observe_source_context()
        except (RuntimeError, ValueError):
            return None
        if (
            context.source_context_id != token.source_context_id
            or context.source_context_revision != token.source_context_revision
        ):
            return None
        if source_runtime.current_asset is None or (
            source_runtime.current_asset.id != token.asset_id
        ):
            return None

        if evaluation is None or not evaluation.is_ready:
            blocker = None
            if evaluation is not None and evaluation.blockers:
                blocker = evaluation.blockers[0]
            else:
                blocker = TargetPatchBlocker.build(
                    TargetPatchBlockerCode.SOURCE_NOT_READY
                )
            source_runtime.show_blocker_hint(blocker)
            self._report_media_card_append(runtime, evaluation)
            return None

        payload = source_runtime.build_append_payload(evaluation)
        if payload is None:
            self._report_media_card_append(runtime, evaluation)
            return None

        self._publish_qt_interaction()
        target = self._target_for_tab(tab)

        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"append-command-{uuid4().hex}",
                CommandId.EDIT_APPEND,
                snapshot.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        self._accept_command_result(result)
        if (
            result.status is CommandResultStatus.EXECUTED
            and result.project_edit_result is not None
        ):
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
            edit_res = result.project_edit_result
            next_undo = edit_res.observation.history.next_undo
            new_clip_ids = (
                next_undo.impact_summary if next_undo is not None else ()
            )
            if new_clip_ids:
                primary_clip_id = new_clip_ids[0]
                runtime.timeline._set_selected_clip_id(primary_clip_id)
                self._publish_placement_selection(tab, new_clip_ids)
                self._publish_timeline_render(runtime, tab)
                proj = session.observe().project
                primary_clip = _timeline_clip(proj, primary_clip_id)
                if primary_clip is not None:
                    runtime.timeline.ensure_time_range_visible(
                        primary_clip.timeline_range
                    )

            runtime.timeline._focus_input()
            source_runtime.refresh_project(session.observe().project)
            self._return_to_program_after_placement(runtime)
        else:
            self._report_media_card_append(runtime)
        return result

    def _record_range_for(self, runtime: _TabRuntime) -> RecordRange:
        """Read the session-only Program/Timeline record In/Out for one tab."""
        preview_runtime = runtime.preview_runtime
        if preview_runtime is None or preview_runtime.is_closed:
            return RecordRange.unset()
        return preview_runtime.record_range()

    def _dispatch_insert(
        self,
        runtime: _TabRuntime,
    ) -> WorkspaceCommandResult | None:
        """Start one async fresh-admission Insert continuation for this tab."""
        source_runtime = runtime.source_runtime
        if source_runtime is None or source_runtime.current_asset is None:
            return None

        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None

        # A new request supersedes any earlier in-flight admission.
        source_runtime.cancel_insert_admission()
        self._pending_insert_tokens.pop(runtime.tab_id, None)

        projection = runtime.render_owner.projection
        record_time = Time.zero() if projection is None else projection._playhead

        token = source_runtime.begin_insert_admission(
            record_time=record_time,
            record_range=self._record_range_for(runtime),
        )
        if token is None:
            return None
        self._pending_insert_tokens[runtime.tab_id] = token
        return None

    def _resume_insert(
        self,
        runtime: _TabRuntime,
        token: object,
        evaluation: object,
    ) -> WorkspaceCommandResult | None:
        """Resume one Insert attempt after owner-issued fresh evidence returns."""
        if not isinstance(token, InsertAdmissionToken):
            return None
        if not isinstance(token.record_time, Time) or token.record_time < Time.zero():
            return None
        expected = self._pending_insert_tokens.get(runtime.tab_id)
        if expected is None or expected != token:
            return None
        self._pending_insert_tokens.pop(runtime.tab_id, None)

        source_runtime = runtime.source_runtime
        if source_runtime is None or self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None

        # Re-validate tab/session/runtime/project/source-context correlation.
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if (
            tab is None
            or tab.session_id != token.session_id
            or tab.runtime_id != token.runtime_id
            or tab.runtime_generation != token.runtime_generation
            or tab.project_revision != token.project_revision
        ):
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
            context = session._observe_source_context()
        except (RuntimeError, ValueError):
            return None
        if (
            context.source_context_id != token.source_context_id
            or context.source_context_revision != token.source_context_revision
        ):
            return None
        if source_runtime.current_asset is None or (
            source_runtime.current_asset.id != token.asset_id
        ):
            return None

        if evaluation is None or not evaluation.is_ready:
            blocker = None
            if evaluation is not None and evaluation.blockers:
                blocker = evaluation.blockers[0]
            else:
                blocker = TargetPatchBlocker.build(
                    TargetPatchBlockerCode.SOURCE_NOT_READY
                )
            source_runtime.show_blocker_hint(blocker)
            return None

        record_time = token.record_time
        if evaluation.effective_range is None:
            source_runtime.show_blocker_hint(
                TargetPatchBlocker.build(
                    TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
                )
            )
            return None
        plan = source_runtime.resolve_record_plan(
            evaluation,
            record_range=token.record_range,
            playhead=record_time,
            edit_rate=(
                session.observe().project.sequence.program_settings.edit_rate
            ),
        )
        if not plan.is_ready:
            source_runtime.show_blocker_hint(plan.blocker)
            return None
        resolved_record_time = plan.record_time
        assert resolved_record_time is not None
        payload = source_runtime.build_insert_payload(
            evaluation, record_time=resolved_record_time
        )
        if payload is None:
            return None

        self._publish_qt_interaction()
        target = self._target_for_tab(tab)

        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"insert-command-{uuid4().hex}",
                CommandId.EDIT_INSERT,
                snapshot.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        self._accept_command_result(result)
        if (
            result.status is CommandResultStatus.EXECUTED
            and result.project_edit_result is not None
        ):
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
            edit_res = result.project_edit_result
            next_undo = edit_res.observation.history.next_undo
            new_clip_ids = (
                next_undo.impact_summary if next_undo is not None else ()
            )
            if new_clip_ids:
                primary_clip_id = new_clip_ids[0]
                runtime.timeline._set_selected_clip_id(primary_clip_id)
                self._publish_placement_selection(tab, new_clip_ids)
                self._publish_timeline_render(runtime, tab)
                proj = session.observe().project
                primary_clip = _timeline_clip(proj, primary_clip_id)
                if primary_clip is not None:
                    runtime.timeline.ensure_time_range_visible(
                        primary_clip.timeline_range
                    )

            runtime.timeline._focus_input()
            source_runtime.refresh_project(session.observe().project)
            self._return_to_program_after_placement(runtime)
        return result

    def _dispatch_overwrite(
        self,
        runtime: _TabRuntime,
    ) -> WorkspaceCommandResult | None:
        """Start one async fresh-admission Overwrite continuation for this tab."""
        source_runtime = runtime.source_runtime
        if source_runtime is None or source_runtime.current_asset is None:
            return None

        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None

        # A new request supersedes any earlier in-flight admission.
        source_runtime.cancel_overwrite_admission()
        self._pending_overwrite_tokens.pop(runtime.tab_id, None)

        projection = runtime.render_owner.projection
        record_time = Time.zero() if projection is None else projection._playhead

        token = source_runtime.begin_overwrite_admission(
            record_time=record_time,
            record_range=self._record_range_for(runtime),
        )
        if token is None:
            return None
        self._pending_overwrite_tokens[runtime.tab_id] = token
        return None

    def _resume_overwrite(
        self,
        runtime: _TabRuntime,
        token: object,
        evaluation: object,
    ) -> WorkspaceCommandResult | None:
        """Resume one Overwrite attempt after owner-issued fresh evidence returns."""
        if not isinstance(token, OverwriteAdmissionToken):
            return None
        if not isinstance(token.record_time, Time) or token.record_time < Time.zero():
            return None
        expected = self._pending_overwrite_tokens.get(runtime.tab_id)
        if expected is None or expected != token:
            return None
        self._pending_overwrite_tokens.pop(runtime.tab_id, None)

        source_runtime = runtime.source_runtime
        if source_runtime is None or self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None

        # Re-validate tab/session/runtime/project/source-context correlation.
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if (
            tab is None
            or tab.session_id != token.session_id
            or tab.runtime_id != token.runtime_id
            or tab.runtime_generation != token.runtime_generation
            or tab.project_revision != token.project_revision
        ):
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
            context = session._observe_source_context()
        except (RuntimeError, ValueError):
            return None
        if (
            context.source_context_id != token.source_context_id
            or context.source_context_revision != token.source_context_revision
        ):
            return None
        if source_runtime.current_asset is None or (
            source_runtime.current_asset.id != token.asset_id
        ):
            return None

        if evaluation is None or not evaluation.is_ready:
            blocker = None
            if evaluation is not None and evaluation.blockers:
                blocker = evaluation.blockers[0]
            else:
                blocker = TargetPatchBlocker.build(
                    TargetPatchBlockerCode.SOURCE_NOT_READY
                )
            source_runtime.show_blocker_hint(blocker)
            return None

        record_time = token.record_time
        if evaluation.effective_range is None:
            source_runtime.show_blocker_hint(
                TargetPatchBlocker.build(
                    TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
                )
            )
            return None
        plan = source_runtime.resolve_record_plan(
            evaluation,
            record_range=token.record_range,
            playhead=record_time,
            edit_rate=(
                session.observe().project.sequence.program_settings.edit_rate
            ),
        )
        if not plan.is_ready:
            source_runtime.show_blocker_hint(plan.blocker)
            return None
        resolved_record_time = plan.record_time
        assert resolved_record_time is not None
        payload = source_runtime.build_overwrite_payload(
            evaluation, record_time=resolved_record_time
        )
        if payload is None:
            return None

        self._publish_qt_interaction()
        target = self._target_for_tab(tab)

        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"overwrite-command-{uuid4().hex}",
                CommandId.EDIT_OVERWRITE,
                snapshot.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        self._accept_command_result(result)
        if (
            result.status is CommandResultStatus.EXECUTED
            and result.project_edit_result is not None
        ):
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
            edit_res = result.project_edit_result
            next_undo = edit_res.observation.history.next_undo
            new_clip_ids = (
                next_undo.impact_summary if next_undo is not None else ()
            )
            if new_clip_ids:
                primary_clip_id = new_clip_ids[0]
                runtime.timeline._set_selected_clip_id(primary_clip_id)
                self._publish_placement_selection(tab, new_clip_ids)
                self._publish_timeline_render(runtime, tab)
                proj = session.observe().project
                primary_clip = _timeline_clip(proj, primary_clip_id)
                if primary_clip is not None:
                    runtime.timeline.ensure_time_range_visible(
                        primary_clip.timeline_range
                    )

            runtime.timeline._focus_input()
            source_runtime.refresh_project(session.observe().project)
            self._return_to_program_after_placement(runtime)
        return result

    def _media_drop_window_facts(self) -> tuple[int | None, int | None, int | None]:
        """Best-effort logical window size and device-pixel-ratio percent."""

        try:
            window = self.window()
            size = window.size()
            ratio = window.devicePixelRatioF()
        except RuntimeError:
            return None, None, None
        return (
            int(size.width()),
            int(size.height()),
            int(round(ratio * 100)),
        )

    def _mint_media_drop_gesture(self, runtime: _TabRuntime, asset_id: str) -> str:
        self._media_drop_serial += 1
        gesture_id = f"drop-{self._media_drop_serial:06d}"
        self._media_drop_states[runtime.tab_id] = _MediaDropGestureState(
            gesture_id=gesture_id,
            asset_id=asset_id,
        )
        return gesture_id

    def _end_media_drop_gesture(self, runtime: _TabRuntime) -> None:
        state = self._media_drop_states.get(runtime.tab_id)
        if state is not None:
            state.ended = True
        # ``TE-REQ-119``: release the presentation-only new-Track reveal once
        # the drop gesture is terminal. A committed envelope now carries the
        # new Track, so the adapter clamps against the new content height and
        # reveals it; any other outcome safely clamps back to the real content.
        runtime.timeline.finish_media_drop_reveal()

    def _media_drop_observe(
        self,
        runtime: _TabRuntime,
        code: str,
        *,
        reason: str = "-",
        asset_id: str | None = None,
        track_id: str | None = None,
        at: Time | None = None,
        late_discarded: bool = False,
    ) -> bool:
        """Forward one bounded drop stage to the single Diagnostics observer.

        This is a pure read-only projection: without a Diagnostics runtime it
        returns ``False``, and any observer failure is swallowed so a
        diagnostic can never change the drag, the Project or history. The
        return value reports whether the closed family actually recorded the
        row, so a caller carrying a newly introduced stable code can fall back
        to ``dispatch_failed`` instead of losing the row entirely.
        """

        observer = self._diagnostics_observer
        if observer is None:
            return False
        state = self._media_drop_states.get(runtime.tab_id)
        if state is None:
            if asset_id is None:
                return False
            self._mint_media_drop_gesture(runtime, asset_id)
            state = self._media_drop_states.get(runtime.tab_id)
        if state is None:
            return False
        if asset_id is None:
            asset_id = state.asset_id
        observe = getattr(observer, "_observe_media_drop_lifecycle", None)
        if not callable(observe):
            return False
        width, height, scale = self._media_drop_window_facts()
        try:
            return bool(
                observe(
                    source="media_drop",
                    category="media_drop_lifecycle",
                    origin="timeline_media_drop",
                    gesture_id=state.gesture_id,
                    asset_id=asset_id,
                    code=code,
                    reason=reason,
                    late_discarded=late_discarded,
                    track_id=track_id,
                    at_value=None if at is None else int(at.value),
                    at_timescale=None if at is None else int(at.timescale),
                    window_width=width,
                    window_height=height,
                    scale_percent=scale,
                )
            )
        except BaseException:
            return False

    def _media_panel_drag_context(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> MediaDragIdentity | None:
        """Build the app-owned, session-only drag identity for one Asset."""

        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or tab.session_id != runtime.session_id:
            return None
        source_runtime = runtime.source_runtime
        if source_runtime is None:
            return None
        return source_runtime.build_media_drag_identity(asset_id, runtime.tab_id)

    def _on_media_card_pressed(self, runtime: _TabRuntime, asset_id: str) -> None:
        """Start one drop-gesture correlation at the real card press."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        self._clear_pending_drop(runtime.tab_id)
        self._media_drop_states.pop(runtime.tab_id, None)
        self._mint_media_drop_gesture(runtime, asset_id)
        self._media_drop_observe(runtime, "media_drop_pressed", asset_id=asset_id)

    def _on_timeline_media_drag_cancelled(self, runtime: _TabRuntime, reason: str) -> None:
        """Record one Timeline-side cancel with its structured reason."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        state = self._media_drop_states.get(runtime.tab_id)
        if state is None or state.ended:
            return
        self._media_drop_observe(
            runtime,
            "media_drop_cancelled",
            reason=reason,
            track_id=state.track_id,
            at=state.at,
        )
        self._end_media_drop_gesture(runtime)

    def _begin_media_drag(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> None:
        """Arm one Media Panel drag on this tab's live Timeline only."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        state = self._media_drop_states.get(runtime.tab_id)
        if state is None or state.asset_id != asset_id:
            # A drag can start without an observed press only if a caller
            # bypassed the card; still keep one correlation per gesture.
            self._media_drop_states.pop(runtime.tab_id, None)
            self._mint_media_drop_gesture(runtime, asset_id)
            self._media_drop_observe(runtime, "media_drop_pressed", asset_id=asset_id)
        state = self._media_drop_states.get(runtime.tab_id)
        panel_runtime = runtime.media_panel_runtime
        if state is not None and panel_runtime is not None:
            state.bin_asset_ids = (
                panel_runtime.panel.asset_view.selected_asset_ids
            )
            state.bin_target = self._command_router.snapshot().current_target
        context = self._media_panel_drag_context(runtime, asset_id)
        if context is None:
            self._media_drop_observe(
                runtime,
                "media_drop_arm_rejected",
                reason="identity_unavailable",
                asset_id=asset_id,
            )
            return
        if runtime.timeline.begin_media_drag(context):
            armed_state = self._media_drop_states.get(runtime.tab_id)
            if armed_state is not None:
                armed_state.armed = True
            self._media_drop_observe(
                runtime,
                "media_drop_threshold_crossed",
                asset_id=asset_id,
            )
            runtime.source_runtime.cancel_drop_admission()
            self._clear_pending_drop(runtime.tab_id)
            # Show the follow-pointer card only after the drag is armed past the
            # existing start distance, and freeze the Asset identity now so a
            # late thumbnail, layout change or scroll cannot swap the material.
            self._show_media_drag_preview(runtime, asset_id)
            # The titlebar owns a window Escape shortcut; during the external
            # Media drag the Timeline/list must receive Escape to cancel.
            self._set_timeline_escape_shortcut_enabled(False)
            return
        reason = (
            "no_render_envelope"
            if runtime.timeline._accepted_render_envelope is None
            else "tab_mismatch"
        )
        self._media_drop_observe(
            runtime,
            "media_drop_arm_rejected",
            reason=reason,
            asset_id=asset_id,
        )

    def _restore_media_drag_escape_shortcut(self, runtime: _TabRuntime) -> None:
        if (
            runtime.timeline.has_active_drag
            or runtime.timeline.has_active_marker_drag
            or runtime.timeline.has_active_blade
        ):
            return
        self._set_timeline_escape_shortcut_enabled(True)

    def _finish_media_drag(self, runtime: _TabRuntime) -> None:
        """Release the preview on every terminal media-drag transition."""

        if runtime.media_panel_runtime is not None:
            runtime.media_panel_runtime.panel.show_bin_drop_target(None)
        self._hide_media_drag_preview()
        self._restore_media_drag_escape_shortcut(runtime)

    def _show_media_drag_preview(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> None:
        """Freeze the Asset card content and show the floating card."""

        content = self._media_drag_preview_content(runtime, asset_id)
        if content is None:
            self._hide_media_drag_preview()
            return
        self._media_drag_preview.begin(content, QCursor.pos())

    def _move_media_drag_preview(
        self,
        runtime: _TabRuntime,
        position: object,
    ) -> None:
        """Follow the pointer reported by the embedded Timeline window."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        self._sync_media_drag_preview(runtime, position)

    def _sync_media_drag_preview(
        self,
        runtime: _TabRuntime,
        position: object,
    ) -> None:
        """Mutually exclude the pointer card and the Timeline placement ghost.

        Outside the Timeline editing canvas the frozen Media card follows the
        pointer. Once the adapter resolves a placement (a real lane, or the
        empty-Timeline canvas) the Clip-shaped placement ghost owns the
        feedback, so the floating card is hidden without dropping its snapshot.
        The decision reads only the existing app/adapter placement projection.
        """

        if self._media_drag_preview.asset_id is None:
            return
        if runtime.timeline.media_drop_placement() is None:
            self._media_drag_preview.show_at(position)
        else:
            self._media_drag_preview.hide_preview()

    def _hide_media_drag_preview(self) -> None:
        self._media_drag_preview.release()

    def _media_drag_preview_content(
        self,
        runtime: _TabRuntime,
        asset_id: str,
    ) -> _MediaCardContent | None:
        """Read the existing frozen Media card content for one Asset.

        The thumbnail artifact stays owned by the single media owner and the
        panel projection; the preview only holds that same object until the
        drag ends. There is no probe, decode or per-move scaling here.
        """

        panel_runtime = runtime.media_panel_runtime
        if panel_runtime is None:
            return None
        card = panel_runtime.panel.asset_view.card(asset_id)
        if card is None:
            return None
        return card.content

    def _update_media_drag(self, runtime: _TabRuntime, position: object) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        point = position if isinstance(position, QPointF) else QPointF(position)
        if runtime.media_panel_runtime is not None:
            runtime.media_panel_runtime.panel.show_bin_drop_target(point)
        runtime.timeline.update_media_drag_global(point)
        self._sync_media_drag_preview(runtime, point)
        state = self._media_drop_states.get(runtime.tab_id)
        if state is None or not state.armed or state.ended:
            return
        placement = runtime.timeline.media_drop_placement()
        if placement is None:
            return
        state.track_id = placement.track_id
        state.at = placement.at
        # Record only the first valid and the first blocked placement of one
        # gesture; pointer moves never become their own observation.
        if placement.valid:
            if state.valid_emitted:
                return
            state.valid_emitted = True
            self._media_drop_observe(
                runtime,
                "media_drop_placement_valid",
                reason="new_tracks" if placement.new_track else "-",
                track_id=placement.track_id,
                at=placement.at,
            )
            return
        if state.blocked_emitted or placement.blocker_code is None:
            return
        state.blocked_emitted = True
        self._media_drop_observe(
            runtime,
            "media_drop_placement_blocked",
            reason=placement.blocker_code.value,
            track_id=placement.track_id,
            at=placement.at,
        )

    def _release_media_drag(self, runtime: _TabRuntime, position: object) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        point = position if isinstance(position, QPointF) else QPointF(position)
        panel_runtime = runtime.media_panel_runtime
        scope = (panel_runtime.panel.bin_drop_scope(point)
                 if panel_runtime is not None else None)
        state = self._media_drop_states.get(runtime.tab_id)
        if (scope is not None and state is not None
                and state.bin_target is not None):
            ids, target = state.bin_asset_ids, state.bin_target
            self._cancel_media_drag(runtime, "bin_drop")
            self._finish_media_drag(runtime)
            self._end_media_drop_gesture(runtime)
            current = self._command_router.snapshot().current_target
            if (runtime is self._current_runtime() and target is not None
                    and current is not None
                    and _same_import_target_revision(target, current)):
                self._move_media_assets(
                    runtime, ids,
                    None if scope == MEDIA_BIN_SCOPE_UNCLASSIFIED else scope,
                )
            else:
                panel_runtime.panel.show_feedback(self.tr(
                    "The media organization target is no longer current."
                ))
            return
        # The adapter resolves the exact release placement and signals it from
        # both pointer paths before the synchronous admission request.
        if panel_runtime is not None:
            panel_runtime.panel.show_bin_drop_target(None)
        runtime.timeline.release_media_drag_global(point)
        state = self._media_drop_states.get(runtime.tab_id)
        if state is not None and not state.ended and not state.armed:
            # A Media drag that never armed a Timeline placement (for example
            # an Asset without a Timeline media identity) has no adapter
            # terminal signal, so its own correlation ends here.
            self._end_media_drop_gesture(runtime)
        self._restore_media_drag_escape_shortcut(runtime)

    def _on_media_drop_release(self, runtime: _TabRuntime, placement: object) -> None:
        """Record the exact release fact resolved by the Timeline owner."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        state = self._media_drop_states.get(runtime.tab_id)
        if state is None or not state.armed or state.ended:
            return
        if placement is not None and placement.valid:
            state.track_id = placement.track_id
            state.at = placement.at
            self._media_drop_observe(
                runtime,
                "media_drop_released",
                reason="new_tracks" if placement.new_track else "-",
                track_id=placement.track_id,
                at=placement.at,
            )
            return
        if placement is not None and placement.blocker_code is not None:
            state.track_id = placement.track_id
            state.at = placement.at
            self._media_drop_observe(
                runtime,
                "media_drop_release_blocked",
                reason=placement.blocker_code.value,
                track_id=placement.track_id,
                at=placement.at,
            )
            self._end_media_drop_gesture(runtime)
            return
        self._media_drop_observe(
            runtime,
            "media_drop_cancelled",
            reason="release_outside",
            track_id=state.track_id,
            at=state.at,
        )
        self._end_media_drop_gesture(runtime)

    def _cancel_media_drag(
        self,
        runtime: _TabRuntime,
        reason: str = "superseded",
    ) -> None:
        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        state = self._media_drop_states.get(runtime.tab_id)
        if state is not None:
            state.bin_target = None
        if runtime.media_panel_runtime is not None:
            runtime.media_panel_runtime.panel.show_bin_drop_target(None)
        runtime.timeline.cancel_media_drag(reason)
        runtime.source_runtime.cancel_drop_admission()
        self._pending_drop_tokens.pop(runtime.tab_id, None)
        self._restore_media_drag_escape_shortcut(runtime)

    def _clear_pending_drop(self, tab_id: str) -> None:
        self._pending_drop_tokens.pop(tab_id, None)
        self._media_drop_gestures.pop(tab_id, None)

    def _on_media_drop_admission_late(self, runtime: _TabRuntime) -> None:
        """Record one admission result that arrived after its gesture ended."""

        state = self._media_drop_states.get(runtime.tab_id)
        gesture_id = self._media_drop_gestures.pop(runtime.tab_id, None)
        if state is None or gesture_id is None or state.gesture_id != gesture_id:
            return
        self._media_drop_observe(
            runtime,
            "media_drop_admission_late",
            reason="-",
            late_discarded=True,
            track_id=state.track_id,
            at=state.at,
        )
        self._end_media_drop_gesture(runtime)

    def _show_media_drop_rejection(
        self,
        runtime: _TabRuntime,
        blocker: object,
    ) -> None:
        """Show the structured reason and recovery for a rejected drop release.

        ``TE-REQ-051``/``TE-SC-022`` and Workspace Lifecycle §28.10 require a
        rejected direct-manipulation Add to explain the blocking object and its
        recovery. The blocker vocabulary and its text stay in the single
        ``movix.app.target_patch`` owner; this only forwards it to the existing
        Source Monitor patch hint and status bar, exactly like the app-resolved
        drop blockers.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if not isinstance(blocker, TargetPatchBlocker):
            return
        source_runtime = runtime.source_runtime
        if source_runtime is None:
            return
        source_runtime.show_blocker_hint(blocker)
        self.statusBar().showMessage(
            runtime.source_panel.blocker_message(blocker),
            8_000,
        )

    def _session_project(
        self,
        runtime: _TabRuntime,
    ) -> object | None:
        """Return the current tab's committed Project, or ``None`` when stale."""

        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
        except (RuntimeError, ValueError):
            return None
        return session.observe().project

    def _magnetic_boundary_time(
        self,
        runtime: _TabRuntime,
        target_track_id: str | None,
        raw: Time,
    ) -> Time:
        """Resolve the app-owned magnetic insertion boundary for one Track.

        ``target_track_id=None`` means the caller already resolved that the
        lane is the main Media Track. Otherwise the raw time only magnetizes
        when the target Track is magnetic in this tab. This is the
        ``TE-REQ-102`` nearest-boundary rule used by magnetic Move gestures;
        Media Panel drops use ``_media_drop_time``.
        """

        if not isinstance(raw, Time):
            return raw
        project = self._session_project(runtime)
        if project is None:
            return raw
        track_id = target_track_id
        if track_id is None:
            track_id = _project_main_track_id(project)
        if track_id is None:
            return raw
        if not runtime.timeline.magnetic_track_enabled(track_id):
            return raw
        try:
            track = project.timeline.get_track(track_id)
        except (ValueError, TypeError):
            return raw
        if not track.items:
            # An empty magnetic lane has nothing to insert between, so it keeps
            # the exact pointer time (the same rule the planner applies).
            return raw
        try:
            return magnetic_boundary(
                timeline=project.timeline,
                main_track_id=track_id,
                at=raw,
            )
        except (ValueError, TypeError):
            return raw

    def _move_candidate(
        self,
        runtime: _TabRuntime,
        target_track_id: str | None,
        new_start: object,
    ) -> object | None:
        """Evaluate one exact Move release candidate through the drag owner.

        ``TE-REQ-056``: the adapter asks the app for the final-state result on
        the hovered Track at the exact frame time, so the drag feedback and the
        release share one candidate. The app-owned drag binding reads the frozen
        plan and the current revision only; it never writes Project or history.
        """

        binding = runtime.drag_binding
        if binding is None:
            return None
        return binding.move_candidate(target_track_id, new_start)

    def _media_drop_time(
        self,
        runtime: _TabRuntime,
        target_track_id: str | None,
        raw: Time,
        new_track: bool = False,
    ) -> Time:
        """Resolve the single app-owned Media Panel direct-Add time.

        ``TE-REQ-113``/``TE-REQ-117``: an empty Timeline starts at exact
        ``0``; a drop that creates a new Track on a non-empty Timeline keeps
        the exact pointer time; once the empty-Timeline drop has auto-created
        and designated the main video Track, the next drops in that tab's
        sequential-append context snap to the main Track content EOS instead of
        the pointer's horizontal position. Any other lane, an existing main
        Track designated by the user, or magnetic off keeps the existing
        ``TE-REQ-102`` rule. The computation lives in
        :func:`movix.app.magnetic.media_drop_time`, and the placement ghost and
        the committed drop both call this method.
        """

        if not isinstance(raw, Time):
            return raw
        project = self._session_project(runtime)
        if project is None:
            return raw
        main_track_id = _project_main_track_id(project)
        sequential_append = (
            main_track_id is not None
            and runtime.sequential_append_main_track_id == main_track_id
        )
        try:
            return media_drop_time(
                timeline=project.timeline,
                main_track_id=main_track_id,
                target_track_id=target_track_id,
                at=raw,
                magnetic=(
                    target_track_id is not None
                    and runtime.timeline.magnetic_track_enabled(target_track_id)
                ),
                sequential_append=sequential_append,
                new_track=new_track,
            )
        except (ValueError, TypeError):
            return raw

    def _media_drop_insert_conflict(
        self,
        runtime: _TabRuntime,
        target_track_id: str | None,
        at: object,
    ) -> TargetPatchBlockerCode | None:
        """Project target locking for lane-local magnetic drag insertion.

        Unrelated sync-locked Tracks participate only in explicit Source
        Insert, not in Media Drop. The editing owner validates the final edit.
        """

        if not isinstance(target_track_id, str) or not isinstance(at, Time):
            return None
        project = self._session_project(runtime)
        if project is None:
            return None
        # Drag insertion is lane-local, just like magnetic Clip Move. Explicit
        # Insert commands retain their independent sync-locked ripple policy.
        track = project.timeline.get_track(target_track_id)
        if track.locked:
            return TargetPatchBlockerCode.TARGET_LOCKED
        return None

    def _dispatch_media_drop(
        self,
        runtime: _TabRuntime,
        asset_id: object,
        target_track_id: object,
        at: object,
        video_band_top: object = False,
    ) -> WorkspaceCommandResult | None:
        """Start one async fresh-admission placement for a released drop."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return None
        if not isinstance(asset_id, str):
            return None
        if not isinstance(video_band_top, bool):
            return None
        if target_track_id is not None and not isinstance(target_track_id, str):
            return None
        if not isinstance(at, Time) or at < Time.zero():
            return None
        # ``target_track_id is None`` means the released placement creates the
        # Tracks itself (``TE-REQ-115``), which also selects the exact-pointer
        # time rule instead of the existing main-Track magnetic rules.
        at = self._media_drop_time(
            runtime,
            target_track_id,
            at,
            target_track_id is None,
        )
        source_runtime = runtime.source_runtime
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None
        # A new request supersedes any earlier in-flight drop admission.
        source_runtime.cancel_drop_admission()
        self._pending_drop_tokens.pop(runtime.tab_id, None)
        token = source_runtime.begin_drop_admission(
            asset_id,
            target_track_id,
            at,
            video_band_top=video_band_top,
        )
        if token is None:
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason="admission_failed",
                asset_id=asset_id,
                track_id=target_track_id,
                at=at,
            )
            self._end_media_drop_gesture(runtime)
            return None
        self._pending_drop_tokens[runtime.tab_id] = token
        state = self._media_drop_states.get(runtime.tab_id)
        if state is not None:
            self._media_drop_gestures[runtime.tab_id] = state.gesture_id
        self._media_drop_observe(
            runtime,
            "media_drop_admission_pending",
            asset_id=asset_id,
            track_id=target_track_id,
            at=at,
        )
        return None

    def _resume_media_drop(
        self,
        runtime: _TabRuntime,
        token: object,
        evaluation: object,
    ) -> WorkspaceCommandResult | None:
        """Resume one Media Panel drop after owner-issued fresh evidence returns."""

        if not isinstance(token, DropAdmissionToken):
            return None
        expected = self._pending_drop_tokens.get(runtime.tab_id)
        if expected is None or expected != token:
            self._on_media_drop_admission_late(runtime)
            return None
        self._clear_pending_drop(runtime.tab_id)

        source_runtime = runtime.source_runtime
        if source_runtime is None or self._tabs_by_id.get(runtime.tab_id) is not runtime:
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason="admission_failed",
                asset_id=token.asset_id,
            )
            self._end_media_drop_gesture(runtime)
            return None

        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if (
            tab is None
            or tab.session_id != token.session_id
            or tab.runtime_id != token.runtime_id
            or tab.runtime_generation != token.runtime_generation
            or tab.project_revision != token.project_revision
        ):
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason="stale_revision",
                asset_id=token.asset_id,
            )
            self._end_media_drop_gesture(runtime)
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=runtime.tab_id,
                session_id=runtime.session_id,
            )
            context = session._observe_source_context()
        except (RuntimeError, ValueError):
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason="stale_revision",
                asset_id=token.asset_id,
            )
            self._end_media_drop_gesture(runtime)
            return None
        if (
            context.source_context_id != token.source_context_id
            or context.source_context_revision != token.source_context_revision
        ):
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason="stale_revision",
                asset_id=token.asset_id,
            )
            self._end_media_drop_gesture(runtime)
            return None
        if not isinstance(evaluation, MediaDropEvaluation):
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason="admission_failed",
                asset_id=token.asset_id,
            )
            self._end_media_drop_gesture(runtime)
            return None

        plan = evaluation.plan
        if plan is None or plan.asset_id != token.asset_id:
            blocker = (
                evaluation.blockers[0]
                if evaluation.blockers
                else TargetPatchBlocker.build(
                    TargetPatchBlockerCode.SOURCE_NOT_READY
                )
            )
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason=blocker.code.value,
                asset_id=token.asset_id,
                track_id=blocker.track_id,
                at=token.at,
            )
            self._end_media_drop_gesture(runtime)
            source_runtime.show_blocker_hint(blocker)
            self.statusBar().showMessage(
                runtime.source_panel.blocker_message(blocker),
                8_000,
            )
            return None
        if plan.at != token.at:
            self._media_drop_observe(
                runtime,
                "media_drop_admission_failed",
                reason="stale_revision",
                asset_id=token.asset_id,
            )
            self._end_media_drop_gesture(runtime)
            return None

        drop_command_id = CommandId.EDIT_PLACE
        payload = place_payload_from_drop_plan(
            plan,
            magnetic=(
                token.target_track_id is not None
                and runtime.timeline.magnetic_track_enabled(plan.track_id)
            ),
        )

        primary_track_id = plan.track_id
        self._media_drop_observe(
            runtime,
            "media_drop_admission_accepted",
            asset_id=token.asset_id,
            track_id=primary_track_id,
            at=plan.at,
        )

        self._publish_qt_interaction()
        target = self._target_for_tab(tab)

        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"place-command-{uuid4().hex}",
                drop_command_id,
                snapshot.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        self._accept_command_result(result)
        if result.status is CommandResultStatus.EXECUTED:
            self._media_drop_observe(
                runtime,
                "media_drop_committed",
                asset_id=token.asset_id,
                track_id=primary_track_id,
                at=plan.at,
            )
        else:
            failure_reason = _media_drop_dispatch_failure_reason(result)
            if not self._media_drop_observe(
                runtime,
                "media_drop_dispatch_failed",
                reason=failure_reason,
                asset_id=token.asset_id,
                track_id=primary_track_id,
                at=plan.at,
            ):
                self._media_drop_observe(
                    runtime,
                    "media_drop_dispatch_failed",
                    reason="dispatch_failed",
                    asset_id=token.asset_id,
                    track_id=primary_track_id,
                    at=plan.at,
                )
        self._end_media_drop_gesture(runtime)
        if (
            result.status is CommandResultStatus.EXECUTED
            and result.project_edit_result is not None
        ):
            if plan.new_tracks and any(
                track.kind is TrackKind.MEDIA
                and track.track_id == plan.track_id
                for track in plan.new_tracks
            ):
                # ``TE-REQ-113``: the zero-Track first drop just auto-created
                # and designated the main Track, so this tab now has the
                # sequential-append context for that main Track. A new
                # secondary Track never becomes main (``TE-REQ-117``), so
                # this context must not change for the new-Track canvas of an
                # existing Timeline.
                main_track_id = _project_main_track_id(
                    session.observe().project
                )
                if main_track_id == plan.track_id:
                    runtime.sequential_append_main_track_id = plan.track_id
            edit_res = result.project_edit_result
            next_undo = edit_res.observation.history.next_undo
            new_clip_ids = (
                next_undo.impact_summary if next_undo is not None else ()
            )
            if new_clip_ids:
                primary_clip_id = new_clip_ids[0]
                runtime.timeline._set_selected_clip_id(primary_clip_id)
                self._publish_placement_selection(tab, new_clip_ids)
                self._publish_timeline_render(runtime, tab)
                proj = session.observe().project
                primary_clip = _timeline_clip(proj, primary_clip_id)
                if primary_clip is not None:
                    runtime.timeline.ensure_time_range_visible(
                        primary_clip.timeline_range
                    )

            runtime.timeline._focus_input()
            source_runtime.refresh_project(session.observe().project)
        return result

    def _dispatch_track_header_intent(
        self,
        runtime: _TabRuntime,
        intent: object,
    ) -> WorkspaceCommandResult | None:
        # A Track-header action can open a modal rename dialog whose nested
        # event loop pumps playback. Freeze the router interaction for the
        # whole dispatch so an advancing accepted Program position cannot
        # stale the frozen intent before it is re-validated after the dialog.
        self._timeline_header_intent_pending = True
        try:
            return self._dispatch_track_header_intent_inner(runtime, intent)
        finally:
            self._timeline_header_intent_pending = False

    def _dispatch_track_header_intent_inner(
        self,
        runtime: _TabRuntime,
        intent: object,
    ) -> WorkspaceCommandResult | None:
        if (
            not isinstance(intent, _TrackHeaderIntent)
            or self._tabs_by_id.get(runtime.tab_id) is not runtime
            or not runtime.timeline._track_header_intent_is_current(intent)
        ):
            return None
        if intent.action is _TrackHeaderAction.RENAME:
            command_id = CommandId.EDIT_RENAME_TRACK
        elif intent.action in (
            _TrackHeaderAction.MOVE_UP,
            _TrackHeaderAction.MOVE_DOWN,
        ):
            command_id = CommandId.EDIT_REORDER_TRACK
        elif intent.action in (
            _TrackHeaderAction.SET_MAIN_TRACK,
            _TrackHeaderAction.CLEAR_MAIN_TRACK,
        ):
            command_id = CommandId.EDIT_SET_MAIN_TRACK
        elif intent.action is _TrackHeaderAction.TOGGLE_MAGNETIC:
            # Session-only per-Track magnetic toggle; never a Project edit.
            runtime.timeline.set_magnetic_track_enabled(
                intent.track_id,
                not runtime.timeline.magnetic_track_enabled(intent.track_id),
            )
            self._publish_qt_interaction()
            return None
        elif intent.action in (
            _TrackHeaderAction.ADD_VIDEO_TRACK,
            _TrackHeaderAction.ADD_AUDIO_TRACK,
        ):
            command_id = CommandId.EDIT_ADD_TRACK
        elif intent.action is _TrackHeaderAction.DELETE_TRACK:
            command_id = CommandId.EDIT_REMOVE_TRACK
        elif intent.action is _TrackHeaderAction.TOGGLE_LOCK:
            command_id = CommandId.EDIT_SET_TRACK_LOCK
        elif intent.action is _TrackHeaderAction.TOGGLE_SYNC_LOCK:
            command_id = CommandId.EDIT_SET_TRACK_SYNC_LOCK
        elif intent.action is _TrackHeaderAction.TOGGLE_MUTE:
            command_id = CommandId.EDIT_SET_TRACK_MUTE
        elif intent.action is _TrackHeaderAction.TOGGLE_SOLO:
            command_id = CommandId.EDIT_SET_TRACK_SOLO
        else:
            return None
        self._publish_qt_interaction()
        tab = self._live_command_tab(runtime)
        if tab is None:
            return None
        target = self._target_for_tab(tab)
        target_snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if target_snapshot is None:
            return None
        state = target_snapshot.state_for(command_id)
        if not state.enabled:
            if state.reason_code is not None:
                self.statusBar().showMessage(
                    QCoreApplication.translate(
                        "WorkspaceWindow",
                        _COMMAND_REASON_USER_TEXT[state.reason_code],
                    ),
                    5_000,
                )
            return None

        if intent.action is _TrackHeaderAction.RENAME:
            renamed = self._prompt_track_name(intent.current_name)
            self._publish_qt_interaction()
            if renamed is None:
                return None
            if not renamed.strip():
                self.statusBar().showMessage(
                    self.tr("Track name cannot be empty"),
                    5_000,
                )
                return None
            if not runtime.timeline._track_header_intent_is_current(intent):
                self.statusBar().showMessage(
                    self.tr("Timeline track target is stale"),
                    5_000,
                )
                return None
            payload: object = RenameTrackCommandPayload(
                intent.track_id,
                renamed,
            )
        elif intent.action in (
            _TrackHeaderAction.MOVE_UP,
            _TrackHeaderAction.MOVE_DOWN,
        ):
            if intent.target_ordinal is None:
                return None
            payload = ReorderTrackCommandPayload(
                intent.track_id,
                intent.target_ordinal,
            )
        elif intent.action is _TrackHeaderAction.ADD_VIDEO_TRACK:
            # ADR-0008: a Media Track carries the whole composite Clip, so the
            # two Track-Add entries both create a Media Track.
            payload = AddTrackCommandPayload(kind=TrackKind.MEDIA)
        elif intent.action is _TrackHeaderAction.ADD_AUDIO_TRACK:
            payload = AddTrackCommandPayload(kind=TrackKind.MEDIA)
        elif intent.action is _TrackHeaderAction.DELETE_TRACK:
            payload = RemoveTrackCommandPayload(track_id=intent.track_id)
        elif intent.action is _TrackHeaderAction.SET_MAIN_TRACK:
            choice = _MessageDialog.choose(
                self,
                title=self.tr("Set Main Track"),
                message=self.tr(
                    "This track will become the main track. All clips on this "
                    "track will be arranged consecutively from the start, "
                    "without gaps. Continue?"
                ),
                actions=(
                    _DialogAction("cancel", self.tr("Cancel"), accept=False),
                    _DialogAction("confirm", self.tr("Confirm"), primary=True),
                ),
                default="cancel",
                object_name="movix-set-main-track-confirmation",
            )
            confirmed = choice == "confirm"
            self._publish_qt_interaction()
            if not confirmed:
                return None
            if not runtime.timeline._track_header_intent_is_current(intent):
                self.statusBar().showMessage(
                    self.tr("Timeline track target is stale"), 5_000
                )
                return None
            payload = SetMainMediaTrackCommandPayload(intent.track_id)
        elif intent.action is _TrackHeaderAction.CLEAR_MAIN_TRACK:
            payload = SetMainMediaTrackCommandPayload(None)
        elif intent.action is _TrackHeaderAction.TOGGLE_LOCK:
            payload = SetTrackLockCommandPayload(
                intent.track_id,
                not intent.locked,
            )
        elif intent.action is _TrackHeaderAction.TOGGLE_SYNC_LOCK:
            payload = SetTrackSyncLockCommandPayload(
                intent.track_id,
                not intent.sync_locked,
            )
        elif intent.action is _TrackHeaderAction.TOGGLE_MUTE:
            payload = SetTrackMuteCommandPayload(
                intent.track_id,
                not intent.muted,
            )
        elif intent.action is _TrackHeaderAction.TOGGLE_SOLO:
            payload = SetTrackSoloCommandPayload(
                intent.track_id,
                not intent.soloed,
            )
        else:
            return None

        tab = self._live_command_tab(runtime)
        if tab is None:
            return None
        target = self._target_for_tab(tab)
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-track-command-{uuid4().hex}",
                command_id,
                snapshot.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        self._accept_command_result(result)
        if (
            intent.action is _TrackHeaderAction.TOGGLE_LOCK
            and result.status is CommandResultStatus.EXECUTED
        ):
            self.statusBar().showMessage(
                self.tr("Track locked")
                if not intent.locked
                else self.tr("Track unlocked"),
                5_000,
            )
        elif (
            intent.action is _TrackHeaderAction.TOGGLE_SYNC_LOCK
            and result.status is CommandResultStatus.EXECUTED
        ):
            self.statusBar().showMessage(
                self.tr("Track sync lock enabled")
                if not intent.sync_locked
                else self.tr("Track sync lock disabled"),
                5_000,
            )
        elif (
            intent.action is _TrackHeaderAction.TOGGLE_MUTE
            and result.status is CommandResultStatus.EXECUTED
        ):
            self.statusBar().showMessage(
                self.tr("Track muted")
                if not intent.muted
                else self.tr("Track unmuted"),
                5_000,
            )
        elif (
            intent.action is _TrackHeaderAction.TOGGLE_SOLO
            and result.status is CommandResultStatus.EXECUTED
        ):
            self.statusBar().showMessage(
                self.tr("Track soloed")
                if not intent.soloed
                else self.tr("Track solo cleared"),
                5_000,
            )
        if (
            intent.action is _TrackHeaderAction.DELETE_TRACK
            and result.status is not CommandResultStatus.EXECUTED
        ):
            cause_code = None
            if (
                result.project_edit_result is not None
                and result.project_edit_result.error is not None
            ):
                cause_code = (
                    result.project_edit_result.error.cause_code
                    or result.project_edit_result.error.details.get("core_code")
                )
            elif result.owner_error is not None:
                for k, v in result.owner_error.details:
                    if k == "cause_code":
                        cause_code = v
                        break
            if cause_code == "entity_in_use":
                try:
                    session = self._workspace.get_project_session(
                        tab_id=target.tab_id,
                        session_id=target.session_id,
                    )
                    track = session.observe().project.timeline.get_track(intent.track_id)
                    if track.items:
                        first_clip_id = track.items[0].id
                        runtime.timeline._publish_selection(
                            (first_clip_id,),
                            primary_clip_id=first_clip_id,
                        )
                except (CoreError, KeyError, IndexError):
                    pass
        return result

    # -- formal Timeline Track Add entries ---------------------------------
    #
    # ``TE-REQ-016``: the user can create Video/Audio lanes at any time. The
    # Track-header menu only exists once a Track does, so an empty Timeline has
    # no entry at all; these two Product > Edit commands are the always
    # available path to the first Track. ``ADR-0008`` leaves ``MEDIA`` as the
    # only Track kind that hosts Video and Audio Elements, so both entries
    # request it: the labels name the lane intent (a lane for Audio Elements),
    # not a second persistent kind, default naming rule, target, owner or
    # history route. Adding is never blocked by a locked Track because it
    # creates a new one; a locked or colliding *placement* target stays the
    # existing structured rejection of ``EDIT_PLACE``.

    def _add_video_track_current(self) -> WorkspaceCommandResult | None:
        """Create one Media Track for Video content (``TE-REQ-016``)."""

        return self._dispatch_track_add()

    def _add_audio_track_current(self) -> WorkspaceCommandResult | None:
        """Create one Media Track to host Audio Elements (``TE-REQ-016``)."""

        return self._dispatch_track_add()

    def _dispatch_track_add(self) -> WorkspaceCommandResult | None:
        """Commit one Track Add through the unique Router.

        Both Product > Edit entries reuse the one ``EDIT_ADD_TRACK`` command
        owner: the Router re-validates the live tab, project lifecycle and
        interaction gates, the coordinator allocates the default name and one
        ``ProjectSession`` transaction produces one history entry, one dirty
        transition and one revision advance. A rejected command leaves the
        Project, history, dirty state and revision untouched and reports the
        structured reason in the status bar.
        """

        self._publish_qt_interaction()
        runtime = self._current_runtime()
        if runtime is None:
            return None
        tab = self._live_command_tab(runtime)
        if tab is None:
            return None
        snapshot = self._command_router.snapshot()
        target = self._target_for_tab(tab)
        target_snapshot = self._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        if target_snapshot is None:
            return None
        state = target_snapshot.state_for(CommandId.EDIT_ADD_TRACK)
        if not state.enabled:
            if state.reason_code is not None:
                self.statusBar().showMessage(
                    QCoreApplication.translate(
                        "WorkspaceWindow",
                        _COMMAND_REASON_USER_TEXT[state.reason_code],
                    ),
                    5_000,
                )
            return None
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-track-add-{uuid4().hex}",
                CommandId.EDIT_ADD_TRACK,
                snapshot.workspace_revision,
                target=target,
                payload=AddTrackCommandPayload(kind=TrackKind.MEDIA),
            )
        )
        self._accept_command_result(result)
        return result

    def _live_command_tab(
        self,
        runtime: _TabRuntime,
    ) -> ProjectTabState | None:
        """The tab this runtime still owns, or ``None`` when it is gone.

        A command that can return from a modal prompt re-checks this twice: when
        the intent arrives and again right before dispatch, so a closed,
        switched-away or rebuilt tab can never receive the edit.
        """

        state = self._workspace.observe()
        if state.current_tab_id != runtime.tab_id:
            return None
        return next(
            (
                tab
                for tab in state.tabs
                if tab.tab_id == runtime.tab_id
                and tab.session_id == runtime.session_id
                and tab.runtime_id == runtime.runtime_id
                and tab.runtime_generation == runtime.runtime_generation
            ),
            None,
        )

    def _prompt_track_name(self, current_name: str) -> str | None:
        dialog = self._track_rename_dialog_factory(self)
        dialog.setInputMode(QInputDialog.InputMode.TextInput)
        dialog.setTextEchoMode(QLineEdit.EchoMode.Normal)
        dialog.setWindowTitle(self.tr("Rename Track"))
        dialog.setLabelText(self.tr("Track name:"))
        dialog.setTextValue(current_name)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None
            return dialog.textValue()
        finally:
            dialog.deleteLater()

    def _delete_current(self) -> WorkspaceCommandResult | None:
        runtime = self._current_runtime()
        return None if runtime is None else self._dispatch_timeline_command(
            runtime, CommandId.EDIT_DELETE, None
        )

    def _detach_current(self) -> WorkspaceCommandResult | None:
        """Detach every Element of the current primary composite Clip.

        Partial detach is expressed through the same ``EDIT_DETACH`` command
        with an explicit ``element_ids`` payload; any future element submenu
        reuses this path instead of a second commit owner.
        """

        runtime = self._current_runtime()
        if runtime is None:
            return None
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None
        self._publish_qt_interaction()
        target = self._target_for_tab(tab)
        try:
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError):
            return None
        if projection is None or projection.interaction.timeline_drag_active:
            return None
        selection = projection.interaction.selection
        if selection is None or selection.primary_clip_id is None:
            return None
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-detach-command-{uuid4().hex}",
                CommandId.EDIT_DETACH,
                snapshot.workspace_revision,
                target=target,
                payload=DetachClipCommandPayload(
                    selection.primary_clip_id,
                    None,
                ),
            )
        )
        self._accept_command_result(result)
        if result.status is CommandResultStatus.EXECUTED:
            self.statusBar().showMessage(
                self.tr("Clip elements detached"),
                5_000,
            )
        return result

    def _reveal_clip_properties(
        self, runtime: _TabRuntime, clip_id: str
    ) -> None:
        """Double-clicking a Clip opens its properties, like a source opens."""

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        if runtime is not self._current_runtime():
            return
        # The press that preceded the double-click already selected the Clip.
        if clip_id not in runtime.timeline._selected_clip_ids:
            return
        self._focus_panel_current("inspector")

    def _open_clip_context_menu(
        self,
        runtime: _TabRuntime,
        clip_id: str,
        anchor: object,
    ) -> None:
        """Show every applicable Clip entry on the clicked card.

        The selection-based entries reuse the window's own ``QAction`` objects,
        so their text, enabled state and trigger path stay the single command
        route the toolbar and Product menu use. Detach keeps its real
        per-Element list (``TE-REQ-146``) in its own submenu, and every item
        there dispatches the same ``EDIT_DETACH`` command.
        """

        if self._tabs_by_id.get(runtime.tab_id) is not runtime:
            return
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
            ),
            None,
        )
        if tab is None:
            return
        session = self._workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        project = session.observe().project
        if project is None:
            return
        try:
            clip = project.timeline.get_clip(clip_id)
        except (AttributeError, CoreError):
            return
        elements = tuple(getattr(clip, "elements", ()))
        target = self._target_for_tab(tab)
        menu = QMenu(getattr(runtime, "page", self))
        menu.setObjectName("timelineClipContextMenu")
        for key in ("split", "copy", "paste", "duplicate"):
            menu.addAction(self._actions[key])
        if len(elements) >= 2:
            menu.addSeparator()
            actions: dict[object, tuple[str, ...] | None] = {}
            for element in elements:
                action = menu.addAction(
                    _detach_element_label(self, element)
                )
                action.setObjectName(f"timelineDetachElement-{element.id}")
                actions[action] = (element.id,)
            detach_all = menu.addAction(self.tr("Detach All Elements"))
            detach_all.setObjectName("timelineDetachAll")
            actions[detach_all] = None

            def _triggered(action: object) -> None:
                element_ids = actions.get(action)
                self._dispatch_detach_command(target, clip_id, element_ids)

            menu.triggered.connect(_triggered)
        has_audio = any(
            getattr(element, "kind", None) is ElementKind.AUDIO
            for element in elements
        )
        menu.addSeparator()
        if has_audio:
            menu.addAction(self._actions["mute_audio"])
        menu.addAction(self._actions["delete"])
        self._clip_detach_menu = menu
        menu.popup(anchor)

    def _dispatch_detach_command(
        self,
        origin: object,
        clip_id: str,
        element_ids: tuple[str, ...] | None,
    ) -> WorkspaceCommandResult | None:
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-clip-detach-{uuid4().hex}",
                CommandId.EDIT_DETACH,
                self._workspace.observe().workspace_revision,
                target=origin,
                payload=DetachClipCommandPayload(clip_id, element_ids),
            )
        )
        self._accept_command_result(result)
        if result.status is CommandResultStatus.EXECUTED:
            self.statusBar().showMessage(
                self.tr("Clip elements detached"),
                5_000,
            )
        return result

    def _toggle_clip_mute_current(self) -> WorkspaceCommandResult | None:
        """Unified Clip mute toggle for the current Audio Clip scope."""
        runtime = self._current_runtime()
        if runtime is None:
            return None
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None
        self._publish_qt_interaction()
        target = self._target_for_tab(tab)
        try:
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError):
            return None
        if projection is None or projection.interaction.timeline_drag_active:
            return None
        project = projection.session.project
        targets = _clip_mute_audio_targets(project, projection.interaction.selection)
        if not targets:
            return None
        muted = not all(_timeline_clip_muted(project, clip_id) for clip_id in targets)
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-clip-mute-command-{uuid4().hex}",
                CommandId.EDIT_SET_CLIP_MUTE,
                snapshot.workspace_revision,
                target=target,
                payload=SetClipMuteCommandPayload(muted),
            )
        )
        self._accept_command_result(result)
        if result.status is CommandResultStatus.EXECUTED:
            self.statusBar().showMessage(
                self.tr("Audio clip muted")
                if muted
                else self.tr("Audio clip unmuted"),
                5_000,
            )
        return result

    def _split_current_at_playhead(self) -> WorkspaceCommandResult | None:
        runtime = self._current_runtime()
        if runtime is None:
            return None
        projection = runtime.render_owner.projection
        at = Time.zero() if projection is None else projection._playhead
        return self._dispatch_timeline_command(runtime, CommandId.EDIT_SPLIT, at)

    def _dispatch_clip_clipboard_command(
        self,
        runtime: _TabRuntime,
        command_id: CommandId,
        *,
        payload: object = None,
    ) -> WorkspaceCommandResult | None:
        """Dispatch Copy / Paste / Duplicate against the fresh tab target.

        All three are FOCUS_LOCAL Timeline commands: the Router's own command
        state decides whether the Timeline is the live target, so a text field
        keeps its native copy/paste and a stale tab target is rejected by the
        owner instead of being retargeted here.
        """

        if command_id not in {
            CommandId.EDIT_COPY,
            CommandId.EDIT_PASTE,
            CommandId.EDIT_DUPLICATE,
        }:
            raise ValueError(
                "Clip command is not Copy, Paste or Duplicate"
            )
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None
        self._publish_qt_interaction()
        target = self._target_for_tab(tab)
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"timeline-clipboard-{uuid4().hex}",
                command_id,
                snapshot.workspace_revision,
                target=target,
                payload=payload,
            )
        )
        self._accept_command_result(result)
        return result

    def _copy_current(self) -> WorkspaceCommandResult | None:
        runtime = self._current_runtime()
        if runtime is None:
            return None
        result = self._dispatch_clip_clipboard_command(
            runtime, CommandId.EDIT_COPY
        )
        if result is None or result.status is not CommandResultStatus.EXECUTED:
            return result
        capture = self._command_router.clip_copy(tab_id=runtime.tab_id)
        if capture is None:
            return result
        self.statusBar().showMessage(
            self.tr("Copied {count} clips ({span})").format(
                count=capture.clip_count,
                span=_clip_copy_span_text(capture, self._tab_edit_rate(runtime)),
            ),
            5_000,
        )
        return result

    def _paste_current(self) -> WorkspaceCommandResult | None:
        runtime = self._current_runtime()
        if runtime is None:
            return None
        capture = self._command_router.clip_copy(tab_id=runtime.tab_id)
        if capture is not None and capture.transitions:
            self._begin_clip_paste_admission(
                runtime, ClipPasteKind.PASTE, capture
            )
            return None
        count = 0 if capture is None else capture.clip_count
        result = self._dispatch_clip_clipboard_command(
            runtime, CommandId.EDIT_PASTE
        )
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            self.statusBar().showMessage(
                self.tr("Pasted {count} clips").format(count=count),
                5_000,
            )
        return result

    def _duplicate_current(self) -> WorkspaceCommandResult | None:
        runtime = self._current_runtime()
        if runtime is None:
            return None
        count = self._selected_clip_count(runtime)
        capture = self._selected_clip_copy(runtime)
        if capture is not None and capture.transitions:
            self._begin_clip_paste_admission(
                runtime, ClipPasteKind.DUPLICATE, capture
            )
            return None
        result = self._dispatch_clip_clipboard_command(
            runtime, CommandId.EDIT_DUPLICATE
        )
        if result is not None and result.status is CommandResultStatus.EXECUTED:
            self.statusBar().showMessage(
                self.tr("Duplicated {count} clips").format(count=count),
                5_000,
            )
        return result

    def _selected_clip_copy(self, runtime: _TabRuntime):
        """Capture the current selection to learn whether it copies transitions."""

        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=tab.tab_id,
                session_id=tab.session_id,
            )
            observation = session.observe()
        except Exception:
            return None
        project = observation.project
        if project is None:
            return None
        target = self._target_for_tab(tab)
        try:
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError):
            return None
        if projection is None or projection.interaction.selection is None:
            return None
        selection = projection.interaction.selection
        captured = capture_clip_copy(
            project=project,
            session_id=observation.editing.version.session_id,
            selected_clip_ids=selection.selected_clip_ids,
            primary_clip_id=selection.primary_clip_id,
        )
        return None if isinstance(captured, str) else captured

    def _begin_clip_paste_admission(
        self,
        runtime: _TabRuntime,
        kind: ClipPasteKind,
        capture: ClipCopyCapture,
    ) -> None:
        """Start the fresh-media + handle admission for one transition paste.

        The window only sequences the app owners and presents the outcome; the
        frozen plan, the candidate graph and every admission identity stay in
        the app layer, and the Router rechecks them before the single
        transaction.
        """

        self._cancel_clip_paste_admission(runtime.tab_id)
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return
        try:
            session = self._workspace.get_project_session(
                tab_id=tab.tab_id,
                session_id=tab.session_id,
            )
            observation = session.observe()
        except Exception:
            return
        project = observation.project
        if project is None:
            return
        version = observation.editing.version
        scope = clip_paste_observation_scope(
            session,
            tab_id=tab.tab_id,
            session_id=tab.session_id,
            runtime_id=tab.runtime_id,
            runtime_generation=tab.runtime_generation,
        )
        if scope is None:
            self.statusBar().showMessage(
                self.tr("The project changed. Paste again."),
                5_000,
            )
            return
        self._publish_qt_interaction()
        target = self._target_for_tab(tab)
        try:
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError):
            projection = None
        playhead = None if projection is None else projection.playhead
        published = (
            ()
            if projection is None
            else projection.interaction.target_media_track_ids
        )
        target_track_id = published[0] if len(published) == 1 else None
        request = prepare_clip_paste_admission(
            project=project,
            capture=capture,
            session_id=version.session_id,
            kind=kind,
            at=playhead,
            target_track_id=target_track_id,
            expected=version,
            scope=scope,
        )
        if isinstance(request, str):
            self.statusBar().showMessage(
                _clip_command_reason_text(request),
                5_000,
            )
            return
        try:
            runner = begin_clip_paste_admission(
                observation_owner=self._workspace.media_observation_owner,
                handle_owner=self._workspace.transition_handle_owner,
                request=request,
                continuation=self._clip_paste_admission_delivery.emit,
            )
        except (RuntimeError, TypeError, ValueError):
            self.statusBar().showMessage(
                self.tr("Transition verification is unavailable. Retry the paste."),
                5_000,
            )
            return
        self._pending_paste_admissions[runtime.tab_id] = runner
        self.statusBar().showMessage(
            self.tr("Verifying copied transition media and handles…"),
            5_000,
        )

    def _cancel_clip_paste_admission(self, tab_id: str) -> None:
        runner = self._pending_paste_admissions.pop(tab_id, None)
        if runner is None:
            return
        try:
            runner.cancel()
        except (RuntimeError, ValueError):
            pass

    def _on_clip_paste_admission_delivery(self, delivery: object) -> None:
        """Consume one admission delivery on the GUI thread."""

        if not isinstance(delivery, ClipPasteAdmissionDelivery):
            return
        tab_id = delivery.request.scope.tab_id
        runner = self._pending_paste_admissions.get(tab_id)
        if runner is None or runner.subscription_id != delivery.subscription_id:
            # Cancelled, superseded or late: the outcome is discarded.
            return
        self._pending_paste_admissions.pop(tab_id, None)
        if delivery.lifecycle is not ClipPasteAdmissionLifecycle.READY:
            self.statusBar().showMessage(
                _clip_admission_failure_text(delivery),
                5_000,
            )
            return
        admission = delivery.admission
        if admission is None:  # pragma: no cover - DTO invariant
            return
        runtime = self._tabs_by_id.get(tab_id)
        if runtime is None:
            return
        command_id = (
            CommandId.EDIT_PASTE
            if admission.kind is ClipPasteKind.PASTE
            else CommandId.EDIT_DUPLICATE
        )
        result = self._dispatch_clip_clipboard_command(
            runtime,
            command_id,
            payload=PasteClipsCommandPayload(admission),
        )
        if result is None:
            return
        if result.status is CommandResultStatus.EXECUTED:
            count = len(admission.plan.clip_ids)
            text = (
                self.tr("Pasted {count} clips")
                if command_id is CommandId.EDIT_PASTE
                else self.tr("Duplicated {count} clips")
            )
            self.statusBar().showMessage(text.format(count=count), 5_000)

    def _target_media_track_ids(self, runtime: _TabRuntime) -> tuple[str, ...]:
        """Read the tab's Media Track target from its existing owner."""

        source_runtime = runtime.source_runtime
        if source_runtime is None:
            return ()
        try:
            return tuple(
                source_runtime.target_patch.targets.media_track_ids
            )
        except (RuntimeError, ValueError):
            return ()

    def _tab_edit_rate(self, runtime: _TabRuntime) -> object:
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None:
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=tab.tab_id,
                session_id=tab.session_id,
            )
        except Exception:
            return None
        project = session.observe().project
        if project is None:
            return None
        return project.sequence.program_settings.edit_rate

    def _selected_clip_count(self, runtime: _TabRuntime) -> int:
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
            ),
            None,
        )
        if tab is None or runtime.session_id != tab.session_id:
            return 0
        try:
            target = self._target_for_tab(tab)
            projection = self._command_router._projection.tab_projection(target)
        except (RuntimeError, ValueError):
            return 0
        if projection is None:
            return 0
        selection = projection.interaction.selection
        return 0 if selection is None else len(selection.selected_clip_ids)

    def _execute_panel_effect(self, effect: CommandShellEffect) -> bool:
        if effect.kind is not CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE:
            return False
        target = effect.origin.target
        runtime = None if target is None else self._tabs_by_id.get(target.tab_id)
        if not self._runtime_matches_target(runtime, target):
            return False
        if effect.target_visible is None:
            raise RuntimeError("Panel effect lost its visibility target")
        runtime.workspace_layout.set_export_visible(effect.target_visible)
        tab = next(
            (
                item
                for item in self._workspace.observe().tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
            ),
            None,
        )
        if tab is None:
            return False
        values = {"target": self._target_for_tab(tab)}
        values["export_panel_visible"] = effect.target_visible
        self._command_router.update_interaction(**values)
        return True

    def _apply_timeline_viewport_proposal(
        self,
        runtime: _TabRuntime,
        proposal: object,
        *,
        target: WorkspaceCommandTarget,
        projection: _TabProjection | None = None,
    ) -> bool:
        """Publish one accepted viewport proposal, or nothing if it went stale.

        ``projection`` is the exact projection an acceptance read in this event
        handler; it is re-confirmed against the live command state below, so an
        edit, tab/session/runtime change, interaction or selection change or a
        newer publication between the acceptance and this publish drops the
        proposal with zero side effects instead of applying a stale offset. It
        costs one plain ``Workspace.observe()`` instead of a second coherent
        read of the whole command matrix.
        """

        if not isinstance(proposal, _TimelineViewportProposal):
            return False
        if not self._runtime_matches_target(runtime, target):
            return False
        if not runtime.viewport_acceptance_open:
            return False
        if projection is None:
            state = self._workspace.observe()
            if state.status is not WorkspaceStatus.ACTIVE:
                return False
            if state.current_tab_id != target.tab_id:
                return False
            tab = next(
                (item for item in state.tabs if item.tab_id == target.tab_id),
                None,
            )
            if tab is None or tab.status is not ProjectTabStatus.READY:
                return False
            try:
                if self._target_for_tab(tab) != target:
                    return False
            except (RuntimeError, ValueError):
                return False
        else:
            router = self._command_router
            confirmed = router._confirm_timeline_viewport_projection(
                target=target,
                projection=projection,
            )
            if confirmed is None:
                return False
            state = confirmed
        if (
            proposal.tab_id,
            proposal.session_id,
            proposal.runtime_id,
            proposal.runtime_generation,
        ) != (
            target.tab_id,
            target.session_id,
            target.runtime_id,
            target.runtime_generation,
        ):
            return False
        envelope = runtime.render_owner.publish_viewport(
            proposal.payload,
            tab_id=proposal.tab_id,
            session_id=proposal.session_id,
            runtime_id=proposal.runtime_id,
            runtime_generation=proposal.runtime_generation,
            current_tab_id=state.current_tab_id,
            base_viewport_revision=proposal.base_viewport_revision,
            expected_renderer_epoch=proposal.renderer_epoch,
            expected_render_generation=proposal.render_generation,
        )
        if envelope is None:
            return False
        applied = runtime.timeline._set_render_envelope(envelope)
        if applied and runtime.timeline_resource_runtime is not None:
            runtime.timeline_resource_runtime.on_viewport_changed_coalesced()
        if applied:
            self._refresh_timeline_keyframe_lane(
                runtime,
                runtime.preview_panel.clip_keyframe_projection(),
            )
        return applied

    def _execute_timeline_viewport_effect(
        self,
        effect: CommandShellEffect,
    ) -> bool:
        if effect.kind is not CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT:
            return False
        target = effect.origin.target
        if target is None:
            return False
        runtime = self._tabs_by_id.get(target.tab_id)
        if not self._runtime_matches_target(runtime, target):
            return False
        proposal = runtime.timeline._viewport_proposal_for_command(
            effect.origin.command_id
        )
        if proposal is None:
            return False
        return self._apply_timeline_viewport_proposal(
            runtime,
            proposal,
            target=target,
        )

    def _show_diagnostics_command(self) -> WorkspaceCommandResult:
        snapshot = self._command_router.snapshot()
        self._diagnostics_focus_widget = (
            self._window_chrome.titlebar.diagnostics_focus_target()
        )
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"diagnostics-invocation-{uuid4().hex}",
                CommandId.APPLICATION_SHOW_DIAGNOSTICS,
                snapshot.workspace_revision,
            )
        )
        self._accept_command_result(result)
        return result

    def _show_diagnostics_dialog(self) -> bool:
        if self._diagnostics_dialog is not None:
            raise RuntimeError("Diagnostics dialog is already open")
        if self._diagnostics_runtime is None:
            raise RuntimeError("Diagnostics runtime is not installed")

        dialog: QDialog | None = None
        self._diagnostics_modal_active = True
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            dialog = self._diagnostics_dialog_factory(
                self._diagnostics_runtime,
                self,
            )
            self._diagnostics_dialog = dialog
            dialog.finished.connect(
                lambda _result, owned=dialog: self._finish_diagnostics_dialog(owned)
            )
            dialog.open()
        except Exception:
            self._abort_diagnostics_dialog(dialog)
            raise RuntimeError("Diagnostics dialog unavailable") from None
        except BaseException:
            self._abort_diagnostics_dialog(dialog)
            raise
        return True

    def _abort_diagnostics_dialog(self, dialog: QDialog | None) -> None:
        if dialog is not None:
            try:
                dialog.close()
            except RuntimeError:
                pass
        self._finish_diagnostics_dialog(dialog)

    def _finish_diagnostics_dialog(self, dialog: QDialog | None) -> None:
        if dialog is not None and self._diagnostics_dialog is not dialog:
            return
        if dialog is None and self._diagnostics_dialog is not None:
            return
        if dialog is not None:
            self._diagnostics_dialog = None
        if not self._diagnostics_modal_active:
            return
        self._diagnostics_modal_active = False
        self._command_router.update_application_interaction(modal_active=False)
        self._project_actions(self._command_router.snapshot())
        self._publish_qt_interaction()
        self._restore_diagnostics_focus()
        if dialog is not None:
            try:
                dialog.deleteLater()
            except RuntimeError:
                pass

    def _restore_diagnostics_focus(self) -> None:
        focus = self._diagnostics_focus_widget
        self._diagnostics_focus_widget = None
        candidates = (
            focus,
            getattr(self._welcome_page, "new_button", None),
            self._tabs.currentWidget(),
            self._tabs,
        )
        for widget in candidates:
            if widget is None:
                continue
            try:
                if widget.window() is self and widget.isVisible() and widget.isEnabled():
                    widget.setFocus(Qt.FocusReason.OtherFocusReason)
                    return
            except RuntimeError:
                continue

    def _create_project_recovery_owner(
        self,
        workspace: Workspace | None,
    ) -> ProjectRecoveryOwner:
        """Return the application-global recovery owner for this window."""
        existing = (
            None
            if workspace is None
            else workspace.project_recovery_owner
        )
        if existing is not None:
            return existing
        application = QApplication.instance()
        owner = ProjectRecoveryOwner(
            root=_project_recovery_root(application),
        )
        if workspace is not None:
            workspace._attach_project_recovery(owner)
        return owner

    def start_project_recovery(self) -> None:
        """Start the protection ticker for the product window."""
        if not self._recovery_timer.isActive():
            self._recovery_timer.start()
            self._advance_project_recovery()

    def stop_project_recovery(self) -> None:
        self._recovery_timer.stop()

    def _advance_project_recovery(self) -> None:
        owner = self._project_recovery
        try:
            owner.tick()
        except BaseException:
            self.stop_project_recovery()
            raise
        self._refresh_recovery_projection()

    def _refresh_recovery_projection(self) -> None:
        owner = self._project_recovery
        state = owner.observe()
        labels = _recovery_group_labels(state.groups, self.tr)
        entries = tuple(
            _WelcomeRecoveryEntry(
                group.newest.candidate_id,
                label,
                self._recovery_entry_detail(group.newest),
            )
            for group, label in zip(state.groups, labels)
            if group.newest.is_usable
        )
        usable = sum(1 for candidate in state.candidates if candidate.is_usable)
        summary = (
            self.tr("Recovery candidates ({count} recoverable):").format(count=usable)
            if entries
            else ""
        )
        key = (entries, summary)
        if key != self._recovery_projection_key:
            self._recovery_projection_key = key
            self._welcome_page.project_recovery(entries, summary=summary)
        self._project_recovery_status(state)

    def _refresh_recent_projection(self) -> None:
        """Project the application-private list; it owns no Project truth.

        A tile shows the Sequence's own published cover frame when it has one;
        the picture is a read-only lookup with its own cache and never opens a
        session, a decode or a Project edit.
        """

        rows: list[tuple[object, ...]] = []
        for entry in self._recent_projects.entries():
            state = _entry_state(entry)
            parent = str(entry.local_path.parent)
            missing = state is not _RecentProjectEntryState.AVAILABLE
            if state == _RecentProjectEntryState.AVAILABLE:
                detail = parent
                tooltip = entry.path
            elif state == _RecentProjectEntryState.MISSING:
                detail = self.tr("%1 (missing)").replace("%1", parent)
                tooltip = self.tr("%1 was moved, renamed or deleted.").replace(
                    "%1", entry.path
                )
            else:
                detail = self.tr("%1 (unreadable)").replace("%1", parent)
                tooltip = self.tr("%1 cannot be inspected.").replace(
                    "%1", entry.path
                )
            picture = None
            if not missing:
                try:
                    picture = self._recent_thumbnails.thumbnail(
                        entry.local_path, width=320
                    )
                except Exception:  # noqa: BLE001 - a tile may simply lack one
                    picture = None
            rows.append(
                (entry.path, entry.name, detail, tooltip, missing, picture)
            )
        key = tuple(rows)
        if key == self._recent_projection_key:
            return
        self._recent_projection_key = key
        summary = (
            self.tr("Recent projects (%1):").replace("%1", str(len(rows)))
            if rows
            else ""
        )

        self._welcome_page.project_recent(tuple(rows), summary=summary)

    def _remember_recent_project(self, path: Path) -> None:
        try:
            self._recent_projects.record(path)
        except Exception:
            pass
        self._refresh_recent_projection()

    def _remove_recent_project_paths(self, paths: object) -> None:
        """Remove the selected remembered paths in one projection refresh."""

        if isinstance(paths, str):
            paths = (paths,)
        if not isinstance(paths, (tuple, list)):
            raise TypeError("paths must be a path or a sequence of paths")
        self._welcome_page.clear_feedback()
        for path in paths:
            try:
                self._recent_projects.remove(Path(str(path)))
            except Exception:
                pass
        self._refresh_recent_projection()

    def _reveal_recent_project_path(self, path: str) -> None:
        """Show the remembered project file in the platform file browser."""

        target = Path(str(path))
        directory = target if target.is_dir() else target.parent
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(directory)))
        except Exception:
            self._welcome_page.show_feedback(
                self.tr("That folder could not be opened.")
            )

    def _open_recent_project_path(self, path: str) -> None:
        """Open one remembered path through the single Open lifecycle.

        The remembered path is the exact target, so the Open flow does not ask
        for it again; the command, admission and tab publication stay the ones
        owned by ``DOCUMENT_OPEN``.
        """

        self.open_project(Path(path))
        self._refresh_recent_projection()

    def _recovery_entry_detail(self, candidate: object) -> str:
        snapshot_time = getattr(candidate, "snapshot_time", None)
        if snapshot_time is None:
            return ""
        return snapshot_time.astimezone().strftime("%Y-%m-%d %H:%M")

    def _project_recovery_status(self, state: object) -> None:
        label = self._recovery_status_label
        protection = None
        current = self._workspace.observe().current_tab_id
        for item in getattr(state, "protections", ()):
            if current is not None and item.tab_id == current:
                protection = item
                break
        if protection is None:
            label.setText("")
            label.setToolTip("")
            self._recovery_retry_button.setVisible(False)
            return
        last = (
            "—"
            if protection.last_success_time is None
            else protection.last_success_time.astimezone().strftime("%H:%M:%S")
        )
        if protection.state is RecoveryProtectionState.NOT_UPDATED:
            text = self.tr("Recovery protection not updated (last success {time})").format(time=last)
        elif protection.state is RecoveryProtectionState.BLOCKED:
            reason = (
                protection.issue.value
                if protection.issue is not None
                else "unavailable"
            )
            text = self.tr("Recovery protection stopped: {reason}").format(reason=reason)
        elif protection.state is RecoveryProtectionState.PROTECTED:
            text = self.tr("Recovery protection: saved copy ({time})").format(time=last)
        elif protection.state is RecoveryProtectionState.PENDING:
            text = self.tr("Recovery protection: waiting for the first copy")
        else:
            label.setText("")
            label.setToolTip("")
            self._recovery_retry_button.setVisible(False)
            return
        label.setText(text)
        label.setToolTip(
            self.tr(
                "Unsaved changes are copied into the local recovery folder; a failed copy "
                "never changes the project, its history or a normal save."
            )
        )
        self._recovery_retry_button.setVisible(
            protection.state
            in (
                RecoveryProtectionState.NOT_UPDATED,
                RecoveryProtectionState.BLOCKED,
            )
        )

    def _retry_project_recovery(self) -> None:
        current = self._workspace.observe().current_tab_id
        if current is not None:
            self._project_recovery.retry_protection(tab_id=current)
        self._advance_project_recovery()

    def _show_recovery_command(self) -> WorkspaceCommandResult:
        snapshot = self._command_router.snapshot()
        self._recovery_focus_widget = (
            self._window_chrome.titlebar.diagnostics_focus_target()
        )
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"recovery-invocation-{uuid4().hex}",
                CommandId.APPLICATION_SHOW_RECOVERY,
                snapshot.workspace_revision,
            )
        )
        self._accept_command_result(result)
        return result

    def _show_recovery_dialog(self) -> bool:
        if self._recovery_dialog is not None:
            raise RuntimeError("Recovery dialog is already open")
        dialog: QDialog | None = None
        self._recovery_modal_active = True
        self._command_router.update_application_interaction(modal_active=True)
        self._project_actions(self._command_router.snapshot())
        try:
            dialog = self._recovery_dialog_factory(
                self._project_recovery,
                self,
                recover_callback=self._recover_candidate,
            )
            self._recovery_dialog = dialog
            dialog.finished.connect(
                lambda _result, owned=dialog: self._finish_recovery_dialog(owned)
            )
            dialog.open()
        except Exception:
            self._abort_recovery_dialog(dialog)
            raise RuntimeError("Recovery dialog unavailable") from None
        except BaseException:
            self._abort_recovery_dialog(dialog)
            raise
        return True

    def _abort_recovery_dialog(self, dialog: QDialog | None) -> None:
        if dialog is not None:
            try:
                dialog.close()
            except RuntimeError:
                pass
        self._finish_recovery_dialog(dialog)

    def _finish_recovery_dialog(self, dialog: QDialog | None) -> None:
        if dialog is not None and self._recovery_dialog is not dialog:
            return
        if dialog is None and self._recovery_dialog is not None:
            return
        if dialog is not None:
            self._recovery_dialog = None
        if not self._recovery_modal_active:
            return
        self._recovery_modal_active = False
        self._command_router.update_application_interaction(modal_active=False)
        self._project_actions(self._command_router.snapshot())
        self._publish_qt_interaction()
        self._restore_recovery_focus()
        if dialog is not None:
            try:
                dialog.deleteLater()
            except RuntimeError:
                pass

    def _restore_recovery_focus(self) -> None:
        focus = self._recovery_focus_widget
        self._recovery_focus_widget = None
        candidates = (
            focus,
            getattr(self._welcome_page, "new_button", None),
            self._tabs.currentWidget(),
            self._tabs,
        )
        for widget in candidates:
            if widget is None:
                continue
            try:
                if widget.window() is self and widget.isVisible() and widget.isEnabled():
                    widget.setFocus(Qt.FocusReason.OtherFocusReason)
                    return
            except RuntimeError:
                continue

    def _recover_candidate(self, candidate_id: str) -> None:
        owner = self._project_recovery
        try:
            content = owner.load_candidate(candidate_id)
        except BaseException as error:
            self._report_recovery_failure(
                self.tr("Cannot recover the selected candidate: {reason}").format(
                    reason=_product_owner_error_text(error)
                )
            )
            return
        state = self._workspace.observe()
        request = RestoreRecoveredProjectRequest(
            candidate_id=candidate_id,
            project=content.project,
            source_path=content.candidate.source_path,
            source_schema=content.candidate.source_schema,
            display_name=content.candidate.display_name,
            snapshot_time=content.candidate.snapshot_time,
            expected_workspace_revision=state.workspace_revision,
        )
        invocation = WorkspaceCommandInvocation(
            f"recover-invocation-{uuid4().hex}",
            CommandId.APPLICATION_RECOVER_CANDIDATE,
            state.workspace_revision,
            payload=request,
        )
        dialog = self._recovery_dialog
        if dialog is not None:
            # Close the review surface first: the Router rejects product
            # commands while an application modal is still active.
            dialog.reject()
        result = self._run_lifecycle_invocation(invocation)
        if result is None:
            return
        lifecycle = result.lifecycle_result
        if (
            lifecycle is None
            or lifecycle.status is not WorkspaceLifecycleResultStatus.COMMITTED
        ):
            self._report_recovery_failure(
                self.tr(
                "Recovery failed; the original project and its files are unchanged."
            )
            )
            return
        owner.mark_recovered(candidate_id)
        self.statusBar().showMessage(
            self.tr(
                "Recovered into a new tab; the original project file was not modified."
            ),
            8_000,
        )
        self._advance_project_recovery()

    def _report_recovery_failure(self, message: str) -> None:
        self.statusBar().showMessage(message, 10_000)
        dialog = self._recovery_dialog
        if dialog is not None:
            dialog.refresh()

    def _open_export_panel(self) -> WorkspaceCommandResult | None:
        runtime = self._current_runtime()
        if runtime is None:
            return None
        state = self._workspace.observe()
        tab = next(
            (item for item in state.tabs if item.tab_id == runtime.tab_id),
            None,
        )
        if tab is None:
            return None
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"export-panel-invocation-{uuid4().hex}",
                CommandId.EXPORT_OPEN_PANEL,
                state.workspace_revision,
                target=self._target_for_tab(tab),
            )
        )
        self._accept_command_result(result)
        return result

    def _execute_theme_effect(self, effect: CommandShellEffect) -> bool:
        del effect
        return False

    def _accept_effect_refresh(
        self, workspace_snapshot, _target_snapshot, _origin
    ) -> None:
        self._project_actions(workspace_snapshot)

    def _submit_lifecycle_invocation(
        self,
        invocation: WorkspaceCommandInvocation,
    ) -> str | None:
        target_id = None if invocation.target is None else invocation.target.tab_id
        family = (
            "save"
            if invocation.command_id
            in (CommandId.DOCUMENT_SAVE, CommandId.DOCUMENT_SAVE_AS)
            else invocation.command_id.value
        )
        busy_key = (family, target_id)
        if busy_key in self._lifecycle_busy or busy_key in self._lifecycle_modal_busy:
            self.statusBar().showMessage(
                "That document operation is already in progress",
                5_000,
            )
            return None
        flow_id = invocation.invocation_id
        flow = _LifecycleFlow(flow_id, invocation, busy_key)
        self._lifecycle_flows[flow_id] = flow
        self._lifecycle_busy.add(busy_key)
        try:
            origin = self._command_router._capture_workspace_origin(invocation)
            self._lifecycle_driver.submit_dispatch(
                flow_id,
                self._command_router,
                invocation,
                self._command_router._workspace_diagnostic_correlation(origin),
            )
        except BaseException:
            self._finish_lifecycle_flow(flow_id)
            raise
        return flow_id

    def _begin_target_dialog(
        self,
        command_id: CommandId,
        target: WorkspaceCommandTarget | None,
    ) -> WorkspaceCommandResult | None:
        snapshot = self._command_router.snapshot()
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"dialog-invocation-{uuid4().hex}",
                command_id,
                snapshot.workspace_revision,
                target=target,
            )
        )
        if result.status is not CommandResultStatus.DIALOG_REQUIRED:
            self._accept_command_result(result)
            return None
        return result

    def _cancel_target_dialog(self, initial: WorkspaceCommandResult) -> None:
        self._stop_workspace_layout_motion()
        request = initial.dialog_request
        continuation = initial.continuation
        if request is None or continuation is None:
            raise RuntimeError("target dialog result lost correlation")
        result = self._command_router.continue_pending(
            continuation=continuation,
            payload=CommandDialogCancelledPayload(
                request.dialog_id,
                request.dialog_kind,
            ),
        )
        self._last_lifecycle_result = result
        self._accept_command_result(result)

    def _run_target_dialog_resume(
        self,
        initial: WorkspaceCommandResult,
        payload: object,
    ) -> WorkspaceCommandResult | None:
        continuation = initial.continuation
        if continuation is None:
            raise RuntimeError("target dialog result lost continuation")
        target_id = (
            None if initial.origin.target is None else initial.origin.target.tab_id
        )
        family = (
            "save"
            if initial.command_id is CommandId.DOCUMENT_SAVE_AS
            else initial.command_id.value
        )
        busy_key = (family, target_id)
        if busy_key in self._lifecycle_busy:
            self.statusBar().showMessage(
                "That document operation is already in progress", 5_000
            )
            return None
        invocation = WorkspaceCommandInvocation(
            initial.origin.invocation_id,
            initial.command_id,
            initial.origin.captured_workspace_revision,
            target=initial.origin.target,
        )
        flow = _LifecycleFlow(
            invocation.invocation_id,
            invocation,
            busy_key,
            continuation,
            payload,
        )
        self._lifecycle_flows[flow.flow_id] = flow
        self._lifecycle_busy.add(busy_key)
        try:
            correlation = self._command_router._workspace_diagnostic_correlation(
                continuation.origin,
                continuation_id=continuation.token,
            )
            self._lifecycle_driver.submit_continue(
                flow.flow_id,
                self._command_router,
                continuation,
                payload,
                correlation,
            )
        except BaseException:
            self._finish_lifecycle_flow(flow.flow_id)
            raise
        return self._wait_lifecycle_flow(flow.flow_id)

    def _choose_lifecycle_path(
        self,
        busy_key: tuple[str, str | None],
        chooser: Callable[[], Path | None],
    ) -> Path | None:
        if busy_key in self._lifecycle_busy or busy_key in self._lifecycle_modal_busy:
            self.statusBar().showMessage(
                "That document operation is already awaiting input",
                5_000,
            )
            return None
        self._lifecycle_modal_busy.add(busy_key)
        try:
            return chooser()
        finally:
            self._lifecycle_modal_busy.discard(busy_key)

    def _dialog_flow_busy(self, busy_key: tuple[str, str | None]) -> bool:
        if busy_key not in self._lifecycle_busy and busy_key not in self._lifecycle_modal_busy:
            return False
        self.statusBar().showMessage(
            "That document operation is already awaiting input",
            5_000,
        )
        return True

    def _run_lifecycle_invocation(
        self,
        invocation: WorkspaceCommandInvocation,
    ) -> WorkspaceCommandResult | None:
        self._stop_workspace_layout_motion()
        flow_id = self._submit_lifecycle_invocation(invocation)
        if flow_id is None:
            return None
        return self._wait_lifecycle_flow(flow_id)

    def _wait_lifecycle_flow(
        self, flow_id: str
    ) -> WorkspaceCommandResult:
        if flow_id in self._lifecycle_flows:
            waiter = QEventLoop(self)
            self._lifecycle_waiters[flow_id] = waiter
            waiter.exec()
            self._lifecycle_waiters.pop(flow_id, None)
        outcome = self._lifecycle_outcomes.pop(flow_id)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def _continue_lifecycle_flow(
        self,
        flow: _LifecycleFlow,
        request: ContinueWorkspaceLifecycleRequest,
    ) -> None:
        self._stop_workspace_layout_motion()
        outer = flow.outer
        if outer is None:
            raise RuntimeError("Lifecycle continuation has no Router correlation")
        self._lifecycle_driver.submit_continue(
            flow.flow_id,
            self._command_router,
            outer,
            request,
            self._command_router._workspace_diagnostic_correlation(
                outer.origin,
                operation_id=request.continuation.operation_id,
                continuation_id=outer.token,
            ),
        )

    def _accept_lifecycle_worker_result(
        self,
        job: _LifecycleJob,
        result: WorkspaceCommandResult,
    ) -> None:
        flow = self._lifecycle_flows.get(job.flow_id)
        if flow is None:
            return
        self._last_lifecycle_result = result
        if (
            result.lifecycle_result is not None
            and result.lifecycle_result.operation_id is not None
        ):
            operation_id = result.lifecycle_result.operation_id
            target = self._command_router._workspace_diagnostic_target_for_result(
                result.origin,
                result,
            ) or job.correlation.target
            correlation = self._command_router._workspace_diagnostic_correlation(
                result.origin,
                operation_id=operation_id,
                continuation_id=job.correlation.continuation_id,
                target=target,
            )
            self._teardown_origins[operation_id] = correlation.origin
            self._teardown_correlations[operation_id] = correlation
        if result.continuation is not None:
            flow.outer = result.continuation
        self._accept_lifecycle_command_projection(
            result,
            flow.invocation,
            payload=flow.payload,
        )
        if result.status is CommandResultStatus.PENDING:
            if result.continuation is None or result.lifecycle_result is None:
                self._finish_lifecycle_flow(flow.flow_id, result)
                return
            if flow.invocation.command_id is CommandId.DOCUMENT_CLOSE:
                self._prompt_close_decision(flow, result)
                return
            self._finish_lifecycle_flow(flow.flow_id, result)
            return
        self._finish_lifecycle_flow(flow.flow_id, result)

    def _accept_lifecycle_worker_error(
        self,
        job: _LifecycleJob,
        error: BaseException,
    ) -> None:
        flow = self._lifecycle_flows.get(job.flow_id)
        code = (
            "workspace_lifecycle_dispatch_failed"
            if job.kind is _LifecycleJobKind.DISPATCH
            else "workspace_lifecycle_continue_failed"
        )
        state = self._workspace.observe()
        late = flow is None or _workspace_correlation_is_late(
            state,
            job.correlation,
            boundary_active=flow is not None,
        )
        phase = (
            "lifecycle_dispatch"
            if job.kind is _LifecycleJobKind.DISPATCH
            else "lifecycle_continue"
        )
        if late:
            self._command_router._observe_workspace_caught_exception(
                origin=job.correlation.origin,
                code=code,
                phase=phase,
                lifecycle="terminal",
                late_discarded=True,
                exception=error,
                correlation=job.correlation,
            )
            if flow is not None:
                self._finish_lifecycle_flow(job.flow_id, error)
            return
        self._command_router._observe_workspace_caught_exception(
            origin=job.correlation.origin,
            code=code,
            phase=phase,
            lifecycle="failed",
            exception=error,
            correlation=job.correlation,
        )
        message = _workspace_caught_error_text(code)
        self.statusBar().showMessage(message, 8_000)
        self._sync_from_workspace()
        if flow is not None:
            self._project_welcome_feedback(
                None,
                flow.invocation,
                operation_payload=flow.payload,
                error_message=message,
            )
        self._schedule_teardown_retry()
        self._finish_lifecycle_flow(job.flow_id, error)

    def _accept_lifecycle_command_projection(
        self,
        result: WorkspaceCommandResult,
        invocation: WorkspaceCommandInvocation | None = None,
        *,
        payload: object | None = None,
    ) -> None:
        target = result.origin.target
        workspace_state = (
            self._workspace.observe()
            if result.lifecycle_result is None
            else result.lifecycle_result.workspace_state
        )
        live_workspace_state = self._workspace.observe()
        target_is_live = target is not None and any(
            tab.tab_id == target.tab_id
            and tab.session_id == target.session_id
            and tab.runtime_id == target.runtime_id
            and tab.runtime_generation == target.runtime_generation
            and tab.status is ProjectTabStatus.READY
            for tab in live_workspace_state.tabs
        )
        if target_is_live:
            runtime = self._tabs_by_id.get(target.tab_id)
            if self._runtime_matches_target(runtime, target):
                tab = next(
                    (
                        item
                        for item in live_workspace_state.tabs
                        if item.tab_id == target.tab_id
                    ),
                    None,
                )
                if tab is not None:
                    self._publish_timeline_render(
                        runtime,
                        tab,
                        view_model=self._timeline_drag_owner.build_view_model(
                            tab_id=target.tab_id,
                            session_id=target.session_id,
                            runtime_id=target.runtime_id,
                            runtime_generation=target.runtime_generation,
                        ),
                    )
        if (
            result.lifecycle_result is not None
            and result.lifecycle_result.status
            is WorkspaceLifecycleResultStatus.COMMITTED
            and result.origin.command_id
            in {CommandId.DOCUMENT_SAVE, CommandId.DOCUMENT_SAVE_AS}
        ):
            saved_target = result.origin.target
            saved_runtime = (
                None
                if saved_target is None
                else self._tabs_by_id.get(saved_target.tab_id)
            )
            if saved_runtime is not None:
                self._clear_save_attention(saved_runtime)
        self._sync_from_workspace()
        message = self._command_result_error_message(
            result,
            invocation,
            payload=payload,
        )
        if message is not None:
            timeout = (
                0
                if self._note_save_attention(result, message)
                else 8_000
            )
            self.statusBar().showMessage(message, timeout)
        self._project_welcome_feedback(
            result,
            invocation,
            operation_payload=payload,
        )
        if (
            self._exit_transaction_active
            or live_workspace_state.exit_delivery is not None
            or live_workspace_state.status is WorkspaceStatus.CLOSED
        ):
            self._exit_observed_revision = live_workspace_state.workspace_revision
            self._drive_exit_state(live_workspace_state, automatic=True)

    def _prompt_close_decision(
        self,
        flow: _LifecycleFlow,
        result: WorkspaceCommandResult,
    ) -> None:
        self._stop_workspace_layout_motion()
        lifecycle = result.lifecycle_result
        decision = lifecycle.decision
        inner = lifecycle.continuation
        if inner is None:
            self._finish_lifecycle_flow(flow.flow_id, result)
            return
        if isinstance(decision, CloseDirtyDecision):
            origin_tab = _tab_for_close_decision(lifecycle.workspace_state, decision)
            if origin_tab is None:
                self._continue_lifecycle_flow(
                    flow,
                    ContinueWorkspaceLifecycleRequest(inner, cancel=True),
                )
                return
            choice = _MessageDialog.choose(
                self,
                title=self.tr('Close "%1"').replace(
                    "%1", origin_tab.display_name
                ),
                message=self.tr(
                    "Project: {project}\nPath: {path}\n\n"
                    "Save - save this project, then close it.\n"
                    "Discard - discard its unsaved changes, then close it.\n"
                    "Cancel - keep this project open."
                ).format(
                    project=origin_tab.display_name, path=str(decision.path)
                ),
                actions=(
                    _DialogAction("save", self.tr("Save"), primary=True),
                    _DialogAction("discard", self.tr("Discard")),
                    _DialogAction("cancel", self.tr("Cancel"), accept=False),
                ),
                default="save",
            )
            if choice not in ("save", "discard"):
                request = ContinueWorkspaceLifecycleRequest(inner, cancel=True)
            else:
                if choice == "discard":
                    self._record_close_discard_recovery_choice(origin_tab.tab_id)
                request = ContinueWorkspaceLifecycleRequest(
                    inner,
                    dirty_decision=(
                        ExitTabDecision.SAVE if choice == "save"
                        else ExitTabDecision.DISCARD
                    ),
                )
            self._continue_lifecycle_flow(flow, request)
            return
        if isinstance(decision, CloseTaskDecision):
            origin_tab = _tab_for_close_decision(lifecycle.workspace_state, decision)
            if origin_tab is None:
                action = CloseTaskAction.RETURN_TO_EDITING
            else:
                action = self._choose_close_task_action(decision, origin_tab)
            request = ContinueWorkspaceLifecycleRequest(inner, task_action=action)
            self._continue_lifecycle_flow(flow, request)
            return
        self._finish_lifecycle_flow(flow.flow_id, result)

    def _record_close_discard_recovery_choice(self, tab_id: str) -> None:
        """Ask the product's explicit Discard recovery question.

        Closing with Discard never deletes the recovery copies silently: the
        user chooses between deleting this tab's candidates and keeping the
        newest one for the seven-day life-cycle window, and the safe retention
        option is the pre-selected one.
        """
        owner = self._project_recovery
        state = owner.observe()
        protection = next(
            (item for item in state.protections if item.tab_id == tab_id),
            None,
        )
        if protection is None:
            return
        candidates = tuple(
            candidate
            for candidate in state.candidates
            if candidate.source == protection.source
        )
        if not candidates:
            return
        newest = candidates[0]
        choice = _MessageDialog.choose(
            self,
            title=self.tr("Recovery copies when closing"),
            message=self.tr(
                "This tab has {count} recovery copies. Keeping them lists them for up to "
                "seven days after the next start; deleting removes them permanently. "
                "The original project and media are not affected."
            ).format(count=len(candidates)),
            actions=(
                _DialogAction(
                    "retain", self.tr("Keep the newest copy for 7 days"), primary=True
                ),
                _DialogAction("delete", self.tr("Delete these copies")),
            ),
            default="retain",
        )
        if choice not in ("retain", "delete"):
            choice = "retain"
        del newest
        self._close_discard_recovery[protection.session_id] = (
            protection.source,
            choice,
        )

    def _choose_close_task_action(
        self,
        decision: CloseTaskDecision,
        origin_tab: ProjectTabState,
    ) -> CloseTaskAction:
        self._stop_workspace_layout_motion()
        labels = {
            CloseTaskAction.WAIT: self.tr("Wait"),
            CloseTaskAction.CANCEL: self.tr("Cancel Task"),
            CloseTaskAction.RETURN_TO_EDITING: self.tr("Return to Editing"),
        }
        effects = {
            CloseTaskAction.WAIT: self.tr(
                "Wait - wait for the active task to finish; close this project "
                "only after the task reaches a terminal state."
            ),
            CloseTaskAction.CANCEL: self.tr(
                "Cancel Task - request task cancellation; close this project "
                "only after the task reaches a terminal state."
            ),
            CloseTaskAction.RETURN_TO_EDITING: self.tr(
                "Return to Editing - keep this project open and leave the task "
                "under its current owner."
            ),
        }
        safe_default = next(
            (action for action in (
                CloseTaskAction.WAIT, CloseTaskAction.RETURN_TO_EDITING
            ) if action in decision.allowed),
            None,
        )
        # Never default to cancelling a running task.
        if safe_default is None:
            return CloseTaskAction.RETURN_TO_EDITING
        actions = tuple(
            _DialogAction(
                action.value, labels[action],
                primary=action is safe_default,
                accept=action is not CloseTaskAction.RETURN_TO_EDITING,
            )
            for action in decision.allowed
        )
        choice = _MessageDialog.choose(
            self,
            title=self.tr('Task Active - "%1"').replace(
                "%1", origin_tab.display_name
            ),
            message=self.tr(
                "Project: {project}\nPath: {path}\n"
                "This project has an active task. Closing it has these "
                "available effects:\n\n{effects}"
            ).format(
                project=origin_tab.display_name, path=str(origin_tab.path),
                effects="\n".join(
                    effects[action] for action in decision.allowed
                ),
            ),
            actions=actions,
            default=safe_default.value,
        )
        return next(
            (action for action in decision.allowed if action.value == choice),
            CloseTaskAction.RETURN_TO_EDITING,
        )

    def _finish_lifecycle_flow(
        self,
        flow_id: str,
        outcome: WorkspaceCommandResult | BaseException | None = None,
    ) -> None:
        flow = self._lifecycle_flows.pop(flow_id, None)
        if flow is not None:
            self._lifecycle_busy.discard(flow.busy_key)
            self._apply_close_discard_recovery_choice(flow, outcome)
        if outcome is not None:
            self._lifecycle_outcomes[flow_id] = outcome
        waiter = self._lifecycle_waiters.get(flow_id)
        if waiter is not None:
            waiter.quit()

    def _apply_close_discard_recovery_choice(
        self,
        flow: _LifecycleFlow,
        outcome: WorkspaceCommandResult | BaseException | None,
    ) -> None:
        """Apply an explicit Discard-to-close recovery choice exactly once."""
        if not self._close_discard_recovery:
            return
        if isinstance(outcome, BaseException) or outcome is None:
            return
        if flow.invocation.command_id is not CommandId.DOCUMENT_CLOSE:
            return
        if outcome.status is not CommandResultStatus.EXECUTED:
            return
        lifecycle = outcome.lifecycle_result
        if (
            lifecycle is None
            or lifecycle.status is not WorkspaceLifecycleResultStatus.COMMITTED
        ):
            return
        live_sessions = {
            tab.session_id for tab in self._workspace.observe().tabs
        }
        applied = False
        for session_id in tuple(self._close_discard_recovery):
            if session_id in live_sessions:
                # The tab still exists (the close was cancelled or is still
                # pending); keep the choice for the real terminal commit.
                continue
            source, choice = self._close_discard_recovery.pop(session_id)
            if choice != "delete":
                continue
            report = self._project_recovery.cleanup_source(source)
            applied = True
            self.statusBar().showMessage(
                self.tr(
                    "Deleted {count} recovery copies for that project."
                ).format(count=report.deleted_count),
                8_000,
            )
        if applied:
            self._refresh_recovery_projection()

    def _lifecycle_workers_idle(self) -> None:
        self._lifecycle_driver.release_if_idle()

    def _accept_exit_command_result(
        self,
        result: WorkspaceCommandResult,
        *,
        automatic: bool = False,
    ) -> None:
        self._exit_last_result = result
        if (
            result.lifecycle_result is not None
            and result.lifecycle_result.operation_id is not None
        ):
            operation_id = result.lifecycle_result.operation_id
            target = self._command_router._workspace_diagnostic_target_for_result(
                result.origin,
                result,
            )
            self._exit_correlations[operation_id] = (
                self._command_router._workspace_diagnostic_correlation(
                    result.origin,
                    operation_id=operation_id,
                    continuation_id=(
                        None
                        if result.continuation is None
                        else result.continuation.token
                    ),
                    target=target,
                )
            )
            decision = result.lifecycle_result.decision
            if isinstance(decision, ExitAggregateDecision):
                for decision_tab in decision.tabs:
                    state_tab = next(
                        (
                            item
                            for item in result.lifecycle_result.workspace_state.tabs
                            if item.tab_id == decision_tab.tab_id
                            and item.session_id == decision_tab.session_id
                            and item.runtime_id == decision_tab.runtime_id
                            and item.runtime_generation
                            == decision_tab.expected_runtime_generation
                        ),
                        None,
                    )
                    if state_tab is None:
                        continue
                    target = WorkspaceCommandTarget(
                        decision_tab.tab_id,
                        decision_tab.session_id,
                        decision_tab.runtime_id,
                        decision_tab.expected_runtime_generation,
                        decision_tab.expected_tab_revision,
                        decision_tab.expected_session_revision,
                        state_tab.project_revision,
                        decision_tab.expected_runtime_revision,
                        result.workspace_snapshot.command_revision,
                    )
                    self._exit_target_correlations[
                        (operation_id, decision_tab.tab_id)
                    ] = self._command_router._workspace_diagnostic_correlation(
                        result.origin,
                        operation_id=operation_id,
                        continuation_id=(
                            None
                            if result.continuation is None
                            else result.continuation.token
                        ),
                        target=target,
                    )
        if result.status is CommandResultStatus.EFFECT_REQUIRED:
            self._effect_executor.consume(result)
            return
        if result.continuation is not None:
            if self._exit_outer is None:
                self._exit_outer = result.continuation
            elif self._exit_outer.origin != result.continuation.origin:
                self.statusBar().showMessage(
                    "Exit continuation correlation changed unexpectedly",
                    8_000,
                )
                return
            else:
                self._exit_outer = result.continuation
        message = self._command_result_error_message(result)
        if message is not None:
            timeout = (
                0
                if self._note_save_attention(result, message)
                else 8_000
            )
            self.statusBar().showMessage(message, timeout)
        if result.continuation_rejection is not None:
            self._drive_exit_state(
                self._workspace.observe(),
                error_message=message,
                automatic=True,
            )
            return
        state = self._workspace.observe()
        delivery = state.exit_delivery
        if (
            automatic
            and delivery is not None
            and delivery.pending_kind
            is WorkspaceLifecyclePendingKind.CHILD_TERMINAL
            and delivery.continuation is not None
            and delivery.decision is None
        ):
            self._exit_suppressed_return_id = (
                delivery.continuation.continuation_id
            )
        self._drive_exit_state(
            state,
            error_message=message,
            automatic=automatic,
        )

    def _drive_exit_state(
        self,
        state: WorkspaceState,
        *,
        error_message: str | None = None,
        automatic: bool = False,
        force_prompt: bool = False,
    ) -> None:
        self._invalidate_exit_dialog_if_stale(state)
        self._sync_from_workspace()
        if state.status is WorkspaceStatus.CLOSED:
            self._exit_transaction_active = False
            self._exit_outer = None
            self._exit_decision = None
            self._exit_suppressed_return_id = None
            self._finalize_exit_effect()
            return
        delivery = state.exit_delivery
        if state.status is WorkspaceStatus.ACTIVE and delivery is None:
            self._exit_transaction_active = False
            self._exit_outer = None
            self._exit_decision = None
            self._exit_suppressed_return_id = None
            self._exit_driver.end_transaction_if_idle()
            self._restore_exit_focus()
            return
        self._exit_transaction_active = True
        self._exit_driver.begin_monitoring()
        if delivery is None:
            self.statusBar().showMessage(
                error_message or "Exit is unavailable; the window remains open",
                8_000,
            )
            self._restore_exit_focus()
            return
        if delivery.decision is not None:
            self._exit_decision = delivery.decision
        if (
            state.status is WorkspaceStatus.EXITING
            or delivery.continuation_claimed
            or delivery.continuation is None
        ):
            self.statusBar().showMessage(
                "Exit is finishing; the window will remain open until Workspace closes",
                8_000,
            )
            self._restore_exit_focus()
            return
        if self._exit_outer is None:
            self.statusBar().showMessage(
                "An Exit is already in progress without this window's Router correlation",
                8_000,
            )
            self._restore_exit_focus()
            return
        if delivery.decision is not None:
            if self._exit_driver.primary_active:
                return
            self._run_exit_dialog(
                delivery.decision,
                delivery.continuation,
                error_message=error_message,
                return_only=False,
            )
            return
        if self._exit_decision is not None:
            continuation_id = delivery.continuation.continuation_id
            if self._exit_driver.return_active:
                return
            if (
                automatic
                and not force_prompt
                and continuation_id == self._exit_suppressed_return_id
            ):
                return
            if force_prompt:
                self._exit_suppressed_return_id = None
            self._run_exit_dialog(
                self._exit_decision,
                delivery.continuation,
                error_message=error_message,
                return_only=True,
            )
            return
        self.statusBar().showMessage(
            "Exit is waiting for its original operation; Return remains available",
            8_000,
        )
        self._restore_exit_focus()

    def _run_exit_dialog(
        self,
        decision: ExitAggregateDecision,
        inner_continuation: WorkspaceLifecycleContinuation,
        *,
        error_message: str | None,
        return_only: bool,
    ) -> None:
        if self._exit_modal_active or self._exit_outer is None:
            return
        self._stop_workspace_layout_motion()
        outer = self._exit_outer
        self._exit_modal_active = True
        self._exit_dialog_invalidated = False
        dialog = self._exit_dialog_factory(
            decision,
            self,
            error_message=error_message,
            return_only=return_only,
        )
        queued = [
            task
            for task in self._delivery_owner.tasks()
            if task.state is DeliveryTaskState.QUEUED
        ]
        if queued:
            summary = getattr(dialog, "set_queue_summary", None)
            if callable(summary):
                summary(
                    self.tr(
                        "%1 queued delivery task(s) will be discarded when "
                        "Movix exits; no output is created."
                    ).replace("%1", str(len(queued)))
                )
        self._exit_dialog = dialog
        self._exit_dialog_inner_id = inner_continuation.continuation_id
        request: ContinueWorkspaceLifecycleRequest | None = None
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            if self._exit_dialog_invalidated:
                return
            if accepted and return_only:
                self._exit_suppressed_return_id = inner_continuation.continuation_id
                self.statusBar().showMessage(
                    "Exit is still waiting; use Exit again to return to editing",
                    8_000,
                )
                return
            if accepted:
                try:
                    plan = dialog.build_plan()
                except ValueError:
                    self.statusBar().showMessage(
                        "workspace_exit_plan_invalid",
                        8_000,
                    )
                    return
                request = ContinueWorkspaceLifecycleRequest(
                    inner_continuation,
                    exit_plan=plan,
                )
            else:
                request = ContinueWorkspaceLifecycleRequest(
                    inner_continuation,
                    cancel=True,
                )
        finally:
            self._exit_modal_active = False
            self._exit_dialog = None
            self._exit_dialog_inner_id = None
            self._exit_dialog_invalidated = False
            dialog.deleteLater()
            self._restore_exit_focus()
        if request is None:
            return
        kind = _ExitJobKind.RETURN if return_only else _ExitJobKind.PRIMARY
        try:
            self._exit_driver.submit(
                kind,
                self._command_router,
                outer,
                request,
                self._command_router._workspace_diagnostic_correlation(
                    outer.origin,
                    operation_id=inner_continuation.operation_id,
                    continuation_id=outer.token,
                ),
            )
        except RuntimeError as error:
            self._handle_exit_runtime_failure(error)

    def _poll_exit_public_state(self) -> None:
        if not self._exit_transaction_active:
            return
        state = self._workspace.observe()
        if state.workspace_revision == self._exit_observed_revision:
            return
        self._exit_observed_revision = state.workspace_revision
        self._drive_exit_state(state, automatic=True)

    def _accept_exit_worker_result(
        self,
        _job: _ExitJob,
        result: WorkspaceCommandResult,
    ) -> None:
        if self._exit_outer is None:
            return
        self._accept_exit_command_result(result, automatic=True)

    def _accept_exit_worker_error(
        self,
        job: _ExitJob,
        error: BaseException,
    ) -> None:
        kind = job.kind
        code = (
            "workspace_exit_primary_continue_failed"
            if kind is _ExitJobKind.PRIMARY
            else "workspace_exit_return_continue_failed"
        )
        state = self._workspace.observe()
        late = self._exit_outer is None or _workspace_correlation_is_late(
            state,
            job.correlation,
            boundary_active=self._exit_outer is not None,
        )
        phase = (
            "exit_primary_continue"
            if kind is _ExitJobKind.PRIMARY
            else "exit_return_continue"
        )
        if late:
            self._command_router._observe_workspace_caught_exception(
                origin=job.correlation.origin,
                code=code,
                phase=phase,
                lifecycle="terminal",
                late_discarded=True,
                exception=error,
                correlation=job.correlation,
            )
            return
        self._command_router._observe_workspace_caught_exception(
            origin=job.correlation.origin,
            code=code,
            phase=phase,
            lifecycle="failed",
            exception=error,
            correlation=job.correlation,
        )
        self._handle_exit_runtime_failure(
            error,
            message=_workspace_caught_error_text(code),
        )

    def _exit_workers_idle(self) -> None:
        state = self._workspace.observe()
        if state.status is WorkspaceStatus.CLOSED:
            self._exit_driver.end_transaction_if_idle()
            self._drive_exit_state(state, automatic=True)
        elif state.status is WorkspaceStatus.ACTIVE and state.exit_delivery is None:
            self._exit_driver.end_transaction_if_idle()
            self._drive_exit_state(state, automatic=True)

    def _invalidate_exit_dialog_if_stale(self, state: WorkspaceState) -> None:
        dialog = self._exit_dialog
        inner_id = self._exit_dialog_inner_id
        if dialog is None or inner_id is None:
            return
        delivery = state.exit_delivery
        remains_exact = (
            state.status is not WorkspaceStatus.CLOSED
            and delivery is not None
            and not delivery.continuation_claimed
            and delivery.continuation is not None
            and delivery.continuation.continuation_id == inner_id
        )
        if remains_exact:
            return
        self._exit_dialog_invalidated = True
        dialog.reject()

    def _focus_exit_dialog(self) -> None:
        dialog = self._exit_dialog
        if dialog is None:
            return
        try:
            dialog.raise_()
            dialog.activateWindow()
        except RuntimeError:
            pass

    def _command_result_error_message(
        self,
        result: WorkspaceCommandResult,
        invocation: WorkspaceCommandInvocation | None = None,
        *,
        payload: object | None = None,
    ) -> str | None:
        message: str | None = None
        display_error: object | None = None
        if result.operation_error is not None:
            display_error = result.operation_error
            message = _product_owner_error_text(display_error)
        elif result.owner_error is not None:
            display_error = result.owner_error
            message = _product_owner_error_text(display_error)
        elif (
            result.lifecycle_result is not None
            and result.lifecycle_result.error is not None
        ):
            display_error = result.lifecycle_result.error
            message = _product_owner_error_text(display_error)
        elif result.continuation_rejection is not None:
            message = result.continuation_rejection.code.value
        elif result.command_rejection is not None:
            message = result.command_rejection.code.value
        if message is None:
            return None

        if result.command_id in (
            CommandId.DOCUMENT_SAVE,
            CommandId.DOCUMENT_SAVE_AS,
            CommandId.DOCUMENT_CLOSE,
        ):
            state = (
                self._workspace.observe()
                if result.lifecycle_result is None
                else result.lifecycle_result.workspace_state
            )
            origin_tab = _tab_for_target(state, result.origin.target)
            if origin_tab is None:
                return message
            dirty_state = (
                self.tr("still dirty")
                if origin_tab.is_dirty
                else self.tr("clean")
            )
            return self.tr(
                '"{name}" ({path}): {message} The project remains open and '
                "is {state}."
            ).format(
                name=origin_tab.display_name,
                path=origin_tab.path,
                message=message,
                state=dirty_state,
            )

        if payload is None:
            payload = None if invocation is None else invocation.payload
        affected_path = getattr(payload, "path", None)
        if affected_path is None:
            affected_path = getattr(payload, "source", None)
        if affected_path is None:
            affected_path = getattr(payload, "target", None)
        if (
            isinstance(affected_path, Path)
            and getattr(display_error, "owner", None) != "project_format"
        ):
            return f"{affected_path}: {message}"
        return message

    def _clear_save_attention(self, runtime: _TabRuntime) -> None:
        """Forget one tab's durable save failure and its status-bar mirror."""

        cleared = runtime.save_failure_message
        runtime.save_failure_message = None
        if (
            cleared is not None
            and self._current_runtime() is runtime
            and self.statusBar().currentMessage() == cleared
        ):
            self.statusBar().clearMessage()

    def _restore_current_save_attention(self, message: str) -> None:
        """Re-project the current tab's durable save failure after a notice.

        ``QStatusBar`` clears a timed message by emitting an empty message.
        That must not erase the only explanation of a failed save on the tab
        the user is looking at, so the current tab's own attention is shown
        again. The tab runtime remains the single owner of that state.
        """

        if message:
            return
        runtime = self._current_runtime()
        attention = None if runtime is None else runtime.save_failure_message
        if attention:
            self.statusBar().showMessage(attention)

    def _note_save_attention(
        self,
        result: WorkspaceCommandResult,
        message: str,
    ) -> bool:
        """Keep a failed Save/Save As visible on its own tab.

        Returns True when the message now belongs to that tab's session-only
        attention state, so the caller keeps it in the status bar instead of
        letting a timeout erase the only explanation of what happened.
        """

        if result.origin.command_id not in {
            CommandId.DOCUMENT_SAVE,
            CommandId.DOCUMENT_SAVE_AS,
        }:
            return False
        target = result.origin.target
        runtime = None if target is None else self._tabs_by_id.get(target.tab_id)
        if runtime is None:
            return False
        runtime.save_failure_message = message
        self._refresh_tab_labels()
        # Re-project the current tab so the titlebar save status reports the
        # failure immediately instead of only after the next synced change.
        self._sync_from_workspace()
        return True

    def _project_welcome_feedback(
        self,
        result: WorkspaceCommandResult | None,
        invocation: WorkspaceCommandInvocation | None = None,
        *,
        operation_payload: object | None = None,
        error_message: str | None = None,
    ) -> None:
        """Project New/Open outcomes without making Welcome a lifecycle owner."""

        state = self._workspace.observe()
        if state.status is not WorkspaceStatus.ACTIVE or state.tabs:
            return
        origin = result.origin if result is not None else None
        if origin is not None:
            command_id = origin.command_id
        elif invocation is not None:
            command_id = invocation.command_id
        else:
            return
        if command_id not in {CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_OPEN}:
            return
        label = (
            "New Project"
            if command_id is CommandId.DOCUMENT_NEW
            else "Open Project"
        )
        message = error_message
        if message is None and result is not None:
            message = self._command_result_error_message(
                result,
                invocation,
                payload=operation_payload,
            )
            if message is None:
                if result.status is CommandResultStatus.DIALOG_CANCELLED:
                    message = f"{label} cancelled"
                elif result.status is CommandResultStatus.PENDING:
                    message = f"{label} is pending"
                elif result.status is not CommandResultStatus.EXECUTED:
                    message = result.status.value
        if message:
            self._welcome_page.set_feedback(message)
            if result is None or result.status is not CommandResultStatus.PENDING:
                if command_id is CommandId.DOCUMENT_OPEN:
                    self._welcome_page.focus_open_action()
                else:
                    self._welcome_page.focus_primary_action()

    def _handle_exit_runtime_failure(
        self,
        error: BaseException,
        *,
        message: str = "workspace_exit_worker_failed",
    ) -> None:
        self.statusBar().showMessage(message, 8_000)
        state = self._workspace.observe()
        if state.status is WorkspaceStatus.CLOSED:
            self._drive_exit_state(state, error_message=message)
            return
        self._exit_transaction_active = state.exit_delivery is not None
        if not self._exit_transaction_active:
            self._exit_outer = None
            self._exit_decision = None
        self._sync_from_workspace()
        self._schedule_teardown_retry()
        self._restore_exit_focus()

    def _schedule_teardown_retry(self) -> None:
        state = self._workspace.observe()
        error = state.operation_error
        if (
            error is None
            or error.code is not WorkspaceOperationErrorCode.CLOSE_BLOCKED
            or error.phase is not WorkspaceOperationPhase.TEARING_DOWN
            or error.operation_id is None
            or error.operation_id in self._teardown_retry_attempted
        ):
            return
        operation_id = error.operation_id
        if (
            state.status is WorkspaceStatus.EXITING
            and state.exit_delivery is not None
            and state.exit_delivery.operation_id == operation_id
        ):
            base = self._exit_correlations.get(operation_id)
            target = None
            if error.tab_id is not None:
                target_correlation = self._exit_target_correlations.get(
                    (operation_id, error.tab_id)
                )
                if target_correlation is not None:
                    target = target_correlation.target
                    base = target_correlation
            if target is None:
                target = _workspace_window_target(
                    self._command_router,
                    error.tab_id,
                    session_id=error.session_id,
                    runtime_id=error.runtime_id,
                    operation_id=operation_id,
                )
            if base is not None:
                self._teardown_correlations[operation_id] = (
                    self._command_router._workspace_diagnostic_correlation(
                        base.origin,
                        operation_id=operation_id,
                        continuation_id=None,
                        target=target or base.target,
                    )
                )
            retry = lambda: self._retry_exit_teardown(operation_id)
        else:
            tab = next(
                (
                    item
                    for item in state.tabs
                    if item.tab_id == error.tab_id
                    and item.status is ProjectTabStatus.CLOSING
                    and item.operation_id == operation_id
                ),
                None,
            )
            if tab is None:
                return
            target = _workspace_window_target(
                self._command_router,
                tab.tab_id,
                session_id=tab.session_id,
                runtime_id=tab.runtime_id,
                runtime_generation=tab.runtime_generation,
                operation_id=operation_id,
            )
            origin = self._teardown_origins.get(operation_id)
            if target is not None and origin is not None:
                self._teardown_correlations[operation_id] = (
                    self._command_router._workspace_diagnostic_correlation(
                        origin,
                        operation_id=operation_id,
                        target=target,
                    )
                )
            retry = lambda: self._retry_close_teardown(operation_id, tab)
        self._teardown_retry_attempted.add(operation_id)
        QTimer.singleShot(0, retry)

    def _retry_close_teardown(self, operation_id: str, tab: ProjectTabState) -> None:
        try:
            self._workspace._retry_close_teardown(
                operation_id=operation_id,
                tab_id=tab.tab_id,
                session_id=tab.session_id,
                runtime_id=tab.runtime_id,
                runtime_generation=tab.runtime_generation,
            )
        except BaseException as error:
            correlation = self._teardown_correlations.get(operation_id)
            state = self._workspace.observe()
            late = correlation is None or _workspace_correlation_is_late(
                state,
                correlation,
                boundary_active=True,
            )
            if correlation is not None:
                self._command_router._observe_workspace_caught_exception(
                    origin=correlation.origin,
                    code="workspace_close_teardown_retry_failed",
                    phase="close_teardown_retry",
                    lifecycle="terminal" if late else "retryable",
                    late_discarded=late,
                    exception=error,
                    operation_id=operation_id,
                    correlation=correlation,
                )
            if late:
                return
            self.statusBar().showMessage(
                _workspace_caught_error_text("workspace_close_teardown_retry_failed"),
                8_000,
            )
        self._sync_from_workspace()

    def _retry_exit_teardown(self, operation_id: str) -> None:
        try:
            self._workspace._retry_exit_teardown(operation_id=operation_id)
        except BaseException as error:
            state = self._workspace.observe()
            correlation = self._teardown_correlations.get(operation_id)
            if correlation is None:
                base = self._exit_correlations.get(operation_id)
                if base is not None:
                    correlation = self._command_router._workspace_diagnostic_correlation(
                        base.origin,
                        operation_id=operation_id,
                        target=base.target,
                    )
            late = correlation is None or self._exit_outer is None or (
                correlation is not None
                and _workspace_correlation_is_late(
                    state,
                    correlation,
                    boundary_active=self._exit_outer is not None,
                )
            )
            if correlation is not None:
                self._command_router._observe_workspace_caught_exception(
                    origin=correlation.origin,
                    code="workspace_exit_teardown_retry_failed",
                    phase="exit_teardown_retry",
                    lifecycle="terminal" if late else "retryable",
                    late_discarded=late,
                    exception=error,
                    operation_id=operation_id,
                    correlation=correlation,
                )
            if late:
                return
            self.statusBar().showMessage(
                _workspace_caught_error_text("workspace_exit_teardown_retry_failed"),
                8_000,
            )
        state = self._workspace.observe()
        self._sync_from_workspace()
        self._drive_exit_state(state, automatic=True)

    def _capture_exit_focus(self) -> None:
        focus = QApplication.focusWidget()
        try:
            self._exit_focus_widget = (
                focus if focus is not None and focus.window() is self else None
            )
        except RuntimeError:
            self._exit_focus_widget = None

    def _restore_exit_focus(self) -> None:
        candidates = (
            self._exit_focus_widget,
            self._tabs.currentWidget(),
            self._tabs,
        )
        for widget in candidates:
            if widget is None:
                continue
            try:
                if widget.window() is self and widget.isVisible():
                    widget.setFocus(Qt.FocusReason.OtherFocusReason)
                    return
            except RuntimeError:
                continue

    def _request_terminal_close_once(self) -> None:
        if self._terminal_close_requested:
            return
        if self._exit_driver.active or self._lifecycle_driver.active:
            return
        self._exit_driver.end_transaction_if_idle()
        self._lifecycle_driver.shutdown_if_idle()
        self._terminal_close_requested = True
        # The close effect can be consumed from closeEvent; let that stack unwind
        # before requesting the accepting closeEvent.
        QTimer.singleShot(0, self.close)

    def _consume_terminal_close_effect(self) -> None:
        if self._terminal_close_effect_consumed:
            return
        self._terminal_close_effect_consumed = True
        self._complete_terminal_close_effect()

    def _complete_terminal_close_effect(self) -> None:
        if self._terminal_close_requested:
            return
        if self._exit_driver.active or self._lifecycle_driver.active:
            QTimer.singleShot(0, self._complete_terminal_close_effect)
            return
        self._request_terminal_close_once()

    def _finalize_exit_effect(self) -> None:
        last = self._exit_last_result
        if (
            self._terminal_close_requested
            or self._exit_effect_requested
            or last is None
            or last.origin.command_id is not CommandId.APPLICATION_EXIT
            or last.status is CommandResultStatus.EFFECT_REQUIRED
        ):
            return
        self._exit_effect_requested = True
        origin = last.origin
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                origin.invocation_id,
                CommandId.APPLICATION_EXIT,
                origin.captured_workspace_revision,
                payload=ExitWorkspaceRequest(origin.captured_workspace_revision),
            )
        )
        self._accept_exit_command_result(result)

    def _current_index_changed(self, index: int) -> None:
        if self._syncing_tabs or index < 0:
            return
        page = self._tabs.widget(index)
        runtime = next(
            (item for item in self._tabs_by_id.values() if item.page is page), None
        )
        if runtime is None:
            return
        self._interaction_observer._begin_tab_transition()
        QTimer.singleShot(0, self._interaction_observer._end_tab_transition)
        state = self._workspace.observe()
        runtime.viewport_acceptance_open = False
        current_runtime = self._tabs_by_id.get(state.current_tab_id)
        if current_runtime is not None:
            current_runtime.viewport_acceptance_open = False
        self._cancel_all_runtime_drags()
        for pending_tab_id in tuple(self._pending_paste_admissions):
            self._cancel_clip_paste_admission(pending_tab_id)
        for pending_tab_id in tuple(self._pending_chat_edit_admissions):
            self._cancel_chat_edit_transition_admission(pending_tab_id)
        for drag_runtime in tuple(self._tabs_by_id.values()):
            if drag_runtime.timeline.media_drag_active:
                # ``TE-REQ-052A``: switching tabs cancels an armed Media drag
                # with zero side effects. The follow-pointer preview ends
                # with the same lifecycle; leaving the Timeline alone does not.
                drag_runtime.timeline.cancel_media_drag("tab_switch")
        if current_runtime is not None and current_runtime is not runtime:
            current_runtime.timeline._suspend_renderer()
        if state.current_tab_id == runtime.tab_id:
            return
        if current_runtime is not None and current_runtime.preview_runtime is not None:
            observation = current_runtime.preview_runtime.pause_for_foreground_loss()
            self._command_router.publish_preview_observation(observation)
            current_runtime.timeline.disarm_playhead_follow()
        result = self._workspace.switch_current_tab(
            SwitchCurrentTabRequest(runtime.tab_id, state.workspace_revision)
        )
        self._accept_lifecycle(result)

    def _tabs_reordered(self, _from: int, _to: int) -> None:
        if self._syncing_tabs:
            return
        from movix.app import ReorderProjectTabsRequest

        tab_ids = tuple(
            next(
                runtime.tab_id
                for runtime in self._tabs_by_id.values()
                if runtime.page is self._tabs.widget(index)
            )
            for index in range(self._tabs.count())
        )
        state = self._workspace.observe()
        self._accept_lifecycle(
            self._workspace.reorder_tabs(
                ReorderProjectTabsRequest(tab_ids, state.workspace_revision)
            )
        )

    def _close_index(self, index: int) -> bool:
        page = self._tabs.widget(index)
        runtime = next(
            (item for item in self._tabs_by_id.values() if item.page is page), None
        )
        if runtime is None:
            return True
        self._stop_workspace_layout_motion(runtime)
        runtime.viewport_acceptance_open = False
        self._cancel_runtime_drag(runtime)
        state = self._workspace.observe()
        tab = next((item for item in state.tabs if item.tab_id == runtime.tab_id), None)
        if tab is None:
            return True
        target = self._target_for_tab(tab)
        request = CloseProjectTabRequest(
                tab.tab_id,
                tab.session_id,
                state.workspace_revision,
                target.expected_tab_revision,
                target.expected_session_revision,
                target.runtime_id,
                target.expected_runtime_revision,
                target.runtime_generation,
            )
        result = self._run_lifecycle_invocation(
            WorkspaceCommandInvocation(
                f"close-invocation-{uuid4().hex}",
                CommandId.DOCUMENT_CLOSE,
                state.workspace_revision,
                target=target,
                payload=request,
            )
        )
        return (
            result is not None
            and result.status is CommandResultStatus.EXECUTED
        )

    def _current_tab(self) -> ProjectTabState | None:
        state = self._workspace.observe()
        return next((tab for tab in state.tabs if tab.is_current), None)

    def _current_runtime(self) -> _TabRuntime | None:
        tab = self._current_tab()
        return None if tab is None else self._tabs_by_id.get(tab.tab_id)

    def _accept_lifecycle(self, result: WorkspaceLifecycleResult) -> None:
        self._sync_from_workspace()
        if result.status is WorkspaceLifecycleResultStatus.REJECTED:
            self._show_lifecycle_error(result)

    def _show_lifecycle_error(self, result: WorkspaceLifecycleResult) -> None:
        message = "Workspace operation was rejected"
        if result.error is not None:
            message = _product_owner_error_text(result.error)
        self.statusBar().showMessage(message, 8_000)

    def _choose_open_path(self) -> Path | None:
        value, _ = QFileDialog.getOpenFileName(
            self,
            "Open Movix Project",
            "",
            "Movix Project (*.movix *.movix.json)",
        )
        return Path(value) if value else None

    def _choose_save_path(self, title: str) -> Path | None:
        value, _ = QFileDialog.getSaveFileName(
            self, title, "", "Movix Project (*.movix)"
        )
        if not value:
            return None
        path = Path(value)
        return path if path.suffix == ".movix" else path.with_suffix(".movix")

    def _confirm_exact_overwrite(self, path: Path) -> bool:
        answer = _MessageDialog.choose(
            self,
            title=self.tr("Replace Existing Project"),
            message=self.tr("Replace this exact file?\n%1").replace(
                "%1", str(path)
            ),
            actions=(
                _DialogAction("cancel", self.tr("Cancel"), accept=False),
                _DialogAction("replace", self.tr("Replace"), primary=True),
            ),
            default="cancel",
        )
        return answer == "replace"

    def _choose_export_path(self) -> Path | None:
        value, _ = QFileDialog.getSaveFileName(
            self,
            "Export Program",
            "",
            "MPEG-4 Video (*.mp4)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not value:
            return None
        path = Path(value)
        if path.suffix.lower() != ".mp4":
            path = path.with_suffix(".mp4")
        # The picker owns only the user's requested path and its suffix. It
        # must not resolve/stat the target: reading the local file belongs to
        # the Export-owned observation boundary, which maps capture failures
        # to the stable ``export_target_unobservable`` error instead of
        # letting a raw OSError escape. Lexical normalization only.
        return Path(os.path.normpath(str(path)))

    @staticmethod
    def _delivery_user_path(name: str) -> Path:
        local = os.environ.get("LOCALAPPDATA")
        root = (
            Path(local)
            if local
            else Path.home() / "AppData" / "Local"
        )
        return root / "Movix" / "delivery" / name

    def _export_start_payload(
        self,
        runtime: "_TabRuntime",
        path: Path,
        observation,
    ) -> ExportStartCommandPayload | None:
        """Confirm every file a delivery draft would write, then freeze them."""

        if observation.existed and not self._confirm_exact_export_overwrite(
            path
        ):
            return None
        export_runtime = runtime.export_runtime
        sidecar_path = (
            None
            if export_runtime is None
            else export_runtime.expected_sidecar_path(str(path))
        )
        sidecar_observation = None
        if sidecar_path is not None:
            try:
                sidecar_observation = observe_local_file(sidecar_path)
            except ExportTargetObservationError:
                return ExportStartCommandPayload(unobservable_path=path)
            if (
                sidecar_observation.existed
                and not self._confirm_exact_export_overwrite(
                    Path(sidecar_path)
                )
            ):
                return None
        return ExportStartCommandPayload(
            observation,
            sidecar_observation=sidecar_observation,
        )

    def delivery_queue_changed(self) -> None:
        """Composition sink for a queue mutation; never a task-truth writer."""

        self._project_delivery_queue_all()
        if self._delivery_owner.tasks():
            if not self._delivery_queue_timer.isActive():
                self._delivery_queue_timer.start()
            self._drive_delivery_queue()
        else:
            self._delivery_queue_timer.stop()

    def _project_delivery_queue_all(self) -> None:
        for runtime in tuple(self._tabs_by_id.values()):
            export_runtime = runtime.export_runtime
            if export_runtime is None or export_runtime.is_closed:
                continue
            try:
                export_runtime.pump_delivery()
            except RuntimeError:
                continue

    def _delivery_runtime_for(self, task_id: str):
        for runtime in tuple(self._tabs_by_id.values()):
            export_runtime = runtime.export_runtime
            if export_runtime is None:
                continue
            if export_runtime.delivery_owner.task(task_id) is not None:
                return export_runtime
        return None

    def _drive_delivery_queue(self) -> None:
        """Start the next queued delivery on its origin runtime."""

        if self._delivery_dispatching:
            return
        owner = self._delivery_owner
        if owner.active_task() is not None:
            return
        if not owner.tasks():
            self._delivery_queue_timer.stop()
            return
        state = self._workspace.observe()
        if (
            state.status is not WorkspaceStatus.ACTIVE
            or state.exit_delivery is not None
            or getattr(self, "_exit_transaction_active", False)
        ):
            return
        if state.export_slot.status is ExportSlotStatus.OCCUPIED:
            return
        task = owner.next_queued()
        if task is None:
            return
        origin = self._tabs_by_id.get(task.request.tab_id)
        runtime = None if origin is None else origin.export_runtime
        if runtime is None or runtime.is_closed:
            owner.mark_stale(task.task_id, "origin_tab_closed")
            self.delivery_queue_changed()
            return
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == task.request.tab_id
                and item.session_id == task.request.session_id
                and item.runtime_id == task.request.runtime_id
                and item.runtime_generation
                == task.request.runtime_generation
            ),
            None,
        )
        if tab is None:
            owner.mark_stale(task.task_id, "origin_tab_closed")
            self.delivery_queue_changed()
            return
        try:
            target = self._target_for_tab(tab)
        except RuntimeError:
            owner.mark_stale(task.task_id, "origin_runtime_closed")
            self.delivery_queue_changed()
            return
        self._delivery_dispatching = True
        try:
            try:
                lease_id = self._workspace._acquire_export_slot(
                    tab_id=target.tab_id,
                    session_id=target.session_id,
                    runtime_id=target.runtime_id,
                    runtime_generation=target.runtime_generation,
                    expected_tab_revision=target.expected_tab_revision,
                    expected_session_revision=target.expected_session_revision,
                    expected_project_revision=target.expected_project_revision,
                )
            except WorkspaceOperationError as error:
                if error.code is WorkspaceOperationErrorCode.OPERATION_STALE:
                    owner.mark_stale(task.task_id, "origin_tab_closed")
                    self.delivery_queue_changed()
                return
            try:
                observation, job_id, error = runtime.start_frozen_task(
                    task.task_id
                )
            except BaseException:
                if runtime.observe_export().active_job_id is None:
                    self._workspace._release_unbound_export_slot(
                        lease_id=lease_id,
                        tab_id=target.tab_id,
                        session_id=target.session_id,
                        runtime_id=target.runtime_id,
                        runtime_generation=target.runtime_generation,
                    )
                raise
            if job_id is None:
                self._workspace._release_unbound_export_slot(
                    lease_id=lease_id,
                    tab_id=target.tab_id,
                    session_id=target.session_id,
                    runtime_id=target.runtime_id,
                    runtime_generation=target.runtime_generation,
                )
                self.delivery_queue_changed()
                return
            self._workspace._bind_export_slot_job(
                lease_id=lease_id,
                tab_id=target.tab_id,
                session_id=target.session_id,
                runtime_id=target.runtime_id,
                runtime_generation=target.runtime_generation,
                job_id=job_id,
            )
            runtime.commit_export_launch(lease_id, job_id)
            self._command_router._accept_export_runtime_observation(
                runtime,
                observation,
            )
        finally:
            self._delivery_dispatching = False
            self._project_delivery_queue_all()

    def save_delivery_report(self, task_id: str) -> None:
        runtime = self._delivery_runtime_for(task_id)
        if runtime is None:
            return
        task = runtime.delivery_owner.task(task_id)
        if task is None:
            return
        default = Path(
            self._delivery_user_path(
                f"{task.request.project_name}-{task_id}.json"
            )
        )
        path, _filter = QFileDialog.getSaveFileName(
            self,
            self.tr("Save delivery report"),
            str(default),
            self.tr("JSON report (*.json)"),
        )
        if not path:
            return
        error = runtime.save_delivery_report(task_id, Path(path))
        if error is not None:
            _MessageDialog.choose(
                self,
                title=self.tr("Delivery report"),
                message=error,
                actions=(
                    _DialogAction("ok", self.tr("OK"), primary=True),
                ),
                default="ok",
            )

    def choose_delivery_reexport_target(self, task_id: str) -> None:
        runtime = self._delivery_runtime_for(task_id)
        if runtime is None:
            return
        task = runtime.delivery_owner.task(task_id)
        if task is None:
            return
        path, _filter = QFileDialog.getSaveFileName(
            self,
            self.tr("Deliver this frozen version to a new target"),
            task.request.video_target_path,
            self.tr("MP4 video (*.mp4)"),
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() != ".mp4":
            _MessageDialog.choose(
                self,
                title=self.tr("Deliver this frozen version"),
                message=self.tr("The video target must use the .mp4 suffix."),
                actions=(
                    _DialogAction("ok", self.tr("OK"), primary=True),
                ),
                default="ok",
            )
            return
        try:
            observation = observe_local_file(target)
        except ExportTargetObservationError:
            observation = None
        if observation is None or (
            observation.existed
            and not self._confirm_exact_export_overwrite(target)
        ):
            return
        layout = DeliveryTargetLayout(
            str(target.parent),
            target.stem,
        )
        sidecar_observation = None
        if task.request.settings.delivers_sidecar:
            sidecar_path = layout.sidecar_path
            try:
                sidecar_observation = observe_local_file(sidecar_path)
            except ExportTargetObservationError:
                return
            if (
                sidecar_observation.existed
                and not self._confirm_exact_export_overwrite(
                    Path(sidecar_path)
                )
            ):
                return
        error = runtime.reexport_to_new_target(
            task_id,
            layout=layout,
            video_target_observation=observation,
            sidecar_target_observation=sidecar_observation,
        )
        if error is not None:
            _MessageDialog.choose(
                self,
                title=self.tr("Deliver this frozen version"),
                message=error.message,
                actions=(
                    _DialogAction("ok", self.tr("OK"), primary=True),
                ),
                default="ok",
            )
        self.delivery_queue_changed()

    def enqueue_delivery(self) -> None:
        """Freeze the visible draft into the current session queue."""

        runtime = self._current_tab_runtime()
        if runtime is None or runtime.export_runtime is None:
            return
        export_runtime = runtime.export_runtime
        path_text = export_runtime.panel.video_target_path
        if not path_text:
            self._show_delivery_message(
                "Choose a delivery target file before adding it to the "
                "queue."
            )
            return
        path = Path(path_text)
        try:
            observation = observe_local_file(path)
        except ExportTargetObservationError:
            self._show_delivery_message(
                "The delivery target could not be observed."
            )
            return
        payload = self._export_start_payload(runtime, path, observation)
        if payload is None:
            return
        _observation, _task_id, error = export_runtime.enqueue_export(payload)
        if error is not None:
            self._show_delivery_message(error.message)
            return
        self.delivery_queue_changed()

    def quick_export_delivery(self) -> None:
        """Freeze and start the current draft with the stable default target.

        Quick Export reuses the same freeze, preflight, coordinator and
        publication path as Start; it only skips the target chooser by using a
        deterministic file name next to the project. An existing file is never
        overwritten without confirmation.
        """

        runtime = self._current_tab_runtime()
        if runtime is None or runtime.export_runtime is None:
            return
        export_runtime = runtime.export_runtime
        state = self._workspace.observe()
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == runtime.tab_id
                and item.session_id == runtime.session_id
                and item.runtime_id == runtime.runtime_id
                and item.runtime_generation == runtime.runtime_generation
            ),
            None,
        )
        if tab is None:
            return
        project_path = tab.path
        stem = project_path.stem or "delivery"
        target = project_path.with_name(f"{stem}-delivery.mp4")
        try:
            observation = observe_local_file(target)
        except ExportTargetObservationError:
            self._show_delivery_message(
                "The Quick Export target could not be observed."
            )
            return
        payload = self._export_start_payload(runtime, target, observation)
        if payload is None:
            return
        target_snapshot = self._target_for_tab(tab)
        result = self._command_router.dispatch(
            WorkspaceCommandInvocation(
                f"export-invocation-{uuid4().hex}",
                CommandId.EXPORT_START,
                state.workspace_revision,
                target=target_snapshot,
            )
        )
        if result.status is CommandResultStatus.DIALOG_REQUIRED:
            continuation = result.continuation
            if continuation is None:
                raise RuntimeError(
                    "Quick Export lost its exact target continuation"
                )
            result = self._command_router.continue_pending(
                continuation=continuation,
                payload=payload,
            )
        self._accept_command_result(result)
        self.delivery_queue_changed()

    def _current_tab_runtime(self):
        index = self._tabs.currentIndex()
        if index < 0:
            return None
        widget = self._tabs.widget(index)
        for runtime in self._tabs_by_id.values():
            if runtime.page is widget:
                return runtime
        return None

    def _show_delivery_message(self, message: str) -> None:
        _MessageDialog.choose(
            self,
            title=self.tr("Delivery"),
            message=message,
            actions=(_DialogAction("ok", self.tr("OK"), primary=True),),
            default="ok",
        )

    def choose_delivery_redelivery_targets(self, task_id: str) -> None:
        """Recover only the failed outputs of one partial frozen version.

        The already-published outputs are not part of the new request, so this
        action can never silently overwrite them. Every recovered file needs its
        own exact target confirmation before the new task is frozen.
        """

        runtime = self._delivery_runtime_for(task_id)
        if runtime is None:
            return
        task = runtime.delivery_owner.task(task_id)
        if task is None or not task.can_redeliver_failed:
            return
        kinds = task.recoverable_failed_kinds
        layout = delivery_target_layout_for(task.request)
        video_observation = None
        sidecar_observation = None
        for kind in kinds:
            target_text = (
                task.request.video_target_path
                if kind is DeliveryTargetKind.VIDEO
                else task.request.sidecar_target_path
            )
            if target_text is None:
                return
            target = Path(target_text)
            try:
                observation = observe_local_file(target)
            except ExportTargetObservationError:
                self._show_delivery_message(
                    "The failed output target could not be observed."
                )
                return
            if observation.existed and not (
                self._confirm_exact_export_overwrite(target)
            ):
                return
            if kind is DeliveryTargetKind.VIDEO:
                video_observation = observation
            else:
                sidecar_observation = observation
        error = runtime.redeliver_failed_targets(
            task_id,
            layout=layout,
            video_target_observation=video_observation,
            sidecar_target_observation=sidecar_observation,
        )
        if error is not None:
            self._show_delivery_message(error.message)
            return
        self.delivery_queue_changed()

    def _record_export_open_failure(self, origin) -> None:
        target = origin.target
        if target is None:
            return
        runtime = self._tabs_by_id.get(target.tab_id)
        export_runtime = None if runtime is None else runtime.export_runtime
        if export_runtime is None:
            return
        task = export_runtime.current_delivery_task()
        if task is None or not task.state.is_terminal:
            return
        export_runtime.delivery_owner.record_open_result(
            task.task_id,
            DeliveryTargetKind.VIDEO,
            "open_output_failed",
        )
        self._project_delivery_queue_all()

    def _confirm_export_retry_overwrite(
        self,
        runtime: "_TabRuntime",
    ) -> ExportStartCommandPayload | None | object:
        export_runtime = runtime.export_runtime
        if export_runtime is None:
            return None
        target = export_runtime.retry_target()
        if target is None:
            return None
        try:
            observation = observe_local_file(target)
        except ExportTargetObservationError:
            return ExportStartCommandPayload(unobservable_path=target)
        if observation.existed and not self._confirm_exact_export_overwrite(
            target,
            changed=True,
        ):
            return _RETRY_OVERWRITE_DECLINED
        sidecar_observation = None
        sidecar_path = export_runtime.expected_sidecar_path(str(target))
        if sidecar_path is not None:
            try:
                sidecar_observation = observe_local_file(sidecar_path)
            except ExportTargetObservationError:
                return ExportStartCommandPayload(unobservable_path=target)
            if (
                sidecar_observation.existed
                and not self._confirm_exact_export_overwrite(
                    Path(sidecar_path),
                    changed=True,
                )
            ):
                return _RETRY_OVERWRITE_DECLINED
        return ExportStartCommandPayload(
            observation,
            sidecar_observation=sidecar_observation,
        )

    def _confirm_exact_export_overwrite(
        self,
        path: Path,
        *,
        changed: bool = False,
    ) -> bool:
        title = self.tr("Replace Existing Export")
        if changed:
            source = self.tr(
                "The target changed since the previous confirmation.\n"
                "Replace this exact file?\n%1"
            )
        else:
            source = self.tr("Replace this exact file?\n%1")
        source += "\n\n" + self.tr(
            "The file is checked again before replacement. A change made "
            "by another app just as replacement occurs may be overwritten."
        )
        answer = _MessageDialog.choose(
            self,
            title=title,
            message=source.replace("%1", str(path)),
            actions=(
                _DialogAction("cancel", self.tr("Cancel"), accept=False),
                _DialogAction("replace", self.tr("Replace"), primary=True),
            ),
            default="cancel",
        )
        return answer == "replace"


def _tab_for_target(
    state: WorkspaceState,
    target: WorkspaceCommandTarget | None,
) -> ProjectTabState | None:
    if target is None:
        return None
    return next(
        (
            tab
            for tab in state.tabs
            if tab.tab_id == target.tab_id
            and tab.session_id == target.session_id
            and tab.runtime_id == target.runtime_id
        ),
        None,
    )


def _tab_for_close_decision(
    state: WorkspaceState,
    decision: CloseDirtyDecision | CloseTaskDecision,
) -> ProjectTabState | None:
    return next(
        (
            tab
            for tab in state.tabs
            if tab.tab_id == decision.tab_id
            and tab.session_id == decision.session_id
            and tab.runtime_id == decision.runtime_id
        ),
        None,
    )


def _workspace_window_target(
    router: WorkspaceCommandRouter,
    tab_id: str | None,
    *,
    session_id: str | None = None,
    runtime_id: str | None = None,
    runtime_generation: int | None = None,
    operation_id: str | None = None,
) -> WorkspaceCommandTarget | None:
    if tab_id is None:
        return None
    state = router._workspace.observe()
    tab = next(
        (
            item
            for item in state.tabs
            if item.tab_id == tab_id
            and (session_id is None or item.session_id == session_id)
            and (runtime_id is None or item.runtime_id == runtime_id)
            and (
                runtime_generation is None
                or item.runtime_generation == runtime_generation
            )
            and (operation_id is None or item.operation_id == operation_id)
        ),
        None,
    )
    if tab is None:
        return None
    target = WorkspaceCommandTarget(
        tab.tab_id,
        tab.session_id,
        tab.runtime_id,
        tab.runtime_generation,
        tab.tab_revision,
        tab.session_revision,
        tab.project_revision,
        tab.runtime_revision,
        router.snapshot().command_revision,
    )
    router._remember_diagnostic_target(target)
    return target


def _workspace_correlation_is_late(
    state: WorkspaceState,
    correlation: _WorkspaceDiagnosticCorrelation,
    *,
    boundary_active: bool,
) -> bool:
    if not boundary_active or state.status is WorkspaceStatus.CLOSED:
        return True
    target = correlation.target
    if target is not None and not any(
        tab.tab_id == target.tab_id
        and tab.session_id == target.session_id
        and tab.runtime_id == target.runtime_id
        and tab.runtime_generation == target.runtime_generation
        for tab in state.tabs
    ):
        return True
    if correlation.operation_id is not None and not any(
        operation.operation_id == correlation.operation_id
        for operation in state.operations
    ):
        return True
    return False


__all__ = ["WorkspaceWindow"]
