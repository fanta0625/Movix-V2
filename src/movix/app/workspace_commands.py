from __future__ import annotations

import os
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
from pathlib import Path
from threading import RLock
from types import MappingProxyType
from typing import Callable, Protocol, TypeAlias
from uuid import uuid4

from movix.app.cover_frame import (
    CoverFrameError,
    build_sequence_cover_frame,
)
from movix.core import (
    AnimatableParameter,
    Asset,
    AssetUserMetadata,
    AudioElementEffects,
    AudioElementMix,
    AudioLimiter,
    BlurEffectParams,
    ChromaKeyEffectParams,
    ClipAudioFade,
    ClipBlendMode,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CoreError,
    CropEffectParams,
    EffectMask,
    EntityId,
    Keyframe,
    KeyframeInterpolation,
    ClipColorAdjustments,
    ClipCreativeLut,
    LocalFileObservation,
    MarkerColor,
    MediaBin,
    PositionKeyframe,
    PositionValue,
    ProgramSettings,
    ProjectFormatError,
    ScalarKeyframe,
    SequenceCoverFrame,
    SharpenEffectParams,
    Time,
    TimeRange,
    TrackKind,
    Transition,
    VideoColorInterpretation,
    default_effect_params,
)
from movix.core._clip import AudioElement
from movix.core._project import Project
from movix.editing import (
    AddClipEffectEdit,
    AddClipKeyframeEdit,
    AddClipKeyframesEdit,
    AddTimelineTransitionEdit,
    CreateMediaBinEdit,
    DeleteClipEdit,
    DeleteMediaBinEdit,
    MoveClipEffectEdit,
    MoveClipKeyframeEdit,
    MoveMediaAssetsToBinEdit,
    RemoveClipEffectEdit,
    RemoveClipEffectMaskEdit,
    RemoveClipKeyframeEdit,
    ResetClipCompositingEdit,
    SetClipEffectEnabledEdit,
    SetClipEffectMaskEdit,
    SetClipEffectParamsEdit,
    SetClipEffectRangeEdit,
    SetClipKeyframeInterpolationEdit,
    ImportMediaAssetsEdit,
    ProjectEditRequest,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectEditVersion,
    ProjectMutationOrigin,
    RelinkMediaAssetEdit,
    RemoveMediaAssetEdit,
    RemoveTimelineTransitionEdit,
    RenameMediaBinEdit,
    ReplaceMediaAssetEdit,
    ReselectMediaStreamsEdit,
    ReplaceProgramSettingsEdit,
    SetAssetUserMetadataEdit,
    SetAudioElementEffectsEdit,
    SetAudioElementMixEdit,
    SetProgramAudioLimiterEdit,
    SetClipAudioFadeEdit,
    SetClipBlendModeEdit,
    SetClipMirrorEdit,
    SetClipColorEdit,
    SetClipLutEdit,
    SetSequenceCoverFrameEdit,
    SetClipSpeedEdit,
    CreateFreezeFrameEdit,
    SetTrackAudioLevelEdit,
    SetClipOpacityEdit,
    SetClipTransformEdit,
    SetVideoColorInterpretationEdit,
    RemoveVideoColorInterpretationEdit,
    SplitClipEdit,
    UpdateClipKeyframeEdit,
    UpdateTimelineTransitionEdit,
    build_edit_candidate,
)
from movix.editing._edits import (
    DeleteClipEdit,
    DetachClipEdit,
    MoveClipEdit,
    PasteClipPlacement,
    PasteClipsEdit,
    ReplaceProgramSettingsEdit,
    SetElementMuteEdit,
    SplitClipEdit,
    build_paste_candidate,
)
from movix.media import MediaObservationScope

from ._ai_candidate_plan import (
    AiCandidateError,
    AiCandidateIdentity,
    AiCandidateSnapshot,
    validate_candidate_against,
)
from ._ai_chat_edit import AiChatEditPlan
from ._ai_incremental_candidate import AiIncrementalPlan
from ._transition_admission import (
    TransitionAdmissionIdentity,
    transition_admission_is_current,
)
from .playback import PlaybackError, PlaybackStatus
from .media_relink import (
    MediaRelinkCheck,
    evaluate_media_relink_candidate,
)
from .media_bins import evaluate_media_bin_deletion
from .media_removal import (
    MediaAssetRemovalCheck,
    evaluate_media_asset_removal,
)
from .media_replace import (
    MediaReplaceCheck,
    evaluate_media_replace_candidate,
)
from .media_reselect import (
    MediaStreamReselectCheck,
    evaluate_media_stream_reselect_candidate,
)
from .project_session import (
    ProjectSessionError,
    ProjectSessionObservation,
    ProjectSessionStatus,
)
from .project_storage import ProjectStorageError
from .magnetic import MagneticPlanRejection, plan_magnetic_delete
from .clip_animation_presets import (
    ClipAnimationPreset,
    plan_clip_animation_preset,
)
from .clip_copy import (
    ClipCopyCapture,
    ClipPasteKind,
    ClipPastePlan,
    capture_clip_copy,
    paste_edit_for_plan,
    plan_clip_duplicate,
    plan_clip_paste,
)
from .clip_copy_admission import (
    ClipPasteAdmission,
    clip_paste_observation_scope,
)
from .placement import PlacementRequest
from .target_patch import MediaDropNewTrack, MediaDropPlan
from .caption_commands import (
    AddCaptionCueCommandPayload,
    AddCaptionTrackCommandPayload,
    CaptionImportCommandPayload,
    CaptionSidecarCommandPayload,
    MergeCaptionCuesCommandPayload,
    RemoveCaptionCuesCommandPayload,
    RemoveCaptionTrackCommandPayload,
    ReplaceCaptionFontCommandPayload,
    SetCaptionCueCommandPayload,
    SetCaptionLanguageCommandPayload,
    SetCaptionStyleCommandPayload,
    SetMainCaptionTrackCommandPayload,
    SplitCaptionCueCommandPayload,
    build_caption_cue_request,
    build_caption_import_edit_request,
    build_caption_track_request,
    validate_caption_import_binding,
)
from .animation_commands import (
    ImportAnimationResourceCommandPayload,
    RemoveAnimationResourceCommandPayload,
    build_animation_request,
)
from .graphics_commands import (
    AddGraphicsObjectCommandPayload,
    AddGraphicsTrackCommandPayload,
    DuplicateGraphicsObjectCommandPayload,
    MoveGraphicsObjectCommandPayload,
    RemoveGraphicsObjectsCommandPayload,
    SetGraphicsFadeCommandPayload,
    SetGraphicsObjectCommandPayload,
    SetGraphicsTextAnimationCommandPayload,
    SplitGraphicsObjectCommandPayload,
    TrimGraphicsObjectCommandPayload,
    build_graphics_object_request,
    build_graphics_track_request,
)
from .timeline_editing import TimelineEditCoordinator, _main_track_id
from .workspace import (
    CloseProjectTabRequest,
    ContinueWorkspaceLifecycleRequest,
    ExitWorkspaceRequest,
    ExportSlotStatus,
    NewWorkspaceProjectRequest,
    OpenRecentProjectRequest,
    OpenWorkspaceProjectRequest,
    ProjectTabState,
    ProjectTabStatus,
    RestoreRecoveredProjectRequest,
    SaveWorkspaceProjectAsRequest,
    SaveWorkspaceProjectRequest,
    Workspace,
    WorkspaceLifecycleContinuation as LifecycleContinuation,
    WorkspaceLifecycleContinuationKind,
    WorkspaceLifecyclePendingKind,
    WorkspaceLifecycleResult,
    WorkspaceLifecycleResultStatus,
    WorkspaceOperationError,
    WorkspaceOperationErrorCode,
    WorkspaceState,
    WorkspaceStatus,
)


_WORKSPACE_UNKNOWN_ERROR_TEXT = (
    "Workspace operation failed. Investigate this issue in Diagnostics."
)
_WORKSPACE_USER_ERROR_TEXT = MappingProxyType(
    {
        ("workspace", "workspace_path_invalid"): "The project path is invalid.",
        ("workspace", "workspace_path_identity_unavailable"): "The project path could not be verified.",
        ("workspace", "workspace_path_identity_changed"): "The project path changed before the operation completed.",
        ("workspace", "workspace_path_owned_by_other_tab"): "That project path is already open in another tab.",
        ("workspace", "workspace_path_reserved"): "That project path is reserved by another operation.",
        ("workspace", "workspace_close_blocked"): "The project cannot close until its active work reaches a terminal state.",
        ("workspace", "workspace_exit_plan_invalid"): "The Exit plan is no longer valid.",
        ("project_storage", "document_invalid_path"): "The project path is invalid.",
        ("project_storage", "document_target_exists"): "The target project already exists.",
        ("project_storage", "document_source_not_file"): "The project source is not a file.",
        ("project_storage", "document_access_denied"): "The project cannot be accessed.",
        ("project_storage", "document_invalid_json"): "The project file is invalid.",
        ("project_storage", "document_schema_unsupported"): "The project file uses an unsupported schema.",
        ("project_storage", "document_project_invalid"): "The project file is invalid.",
        ("project_storage", "document_temp_create_failed"): "A temporary project file could not be created.",
        ("project_storage", "document_write_failed"): "The project could not be saved.",
        ("project_storage", "document_verify_failed"): "The saved project could not be verified.",
        ("project_storage", "document_disk_full"): "The project could not be saved.",
        ("project_storage", "document_permission_denied"): "The project could not be saved.",
        ("project_storage", "document_sharing_violation"): "The project could not be saved.",
        ("project_storage", "document_replace_failed"): "The project could not be saved.",
        ("project_storage", "document_atomic_publish_unsupported"): "The project could not be saved.",
        ("project_format", "project_format_invalid_json"): "The project file is invalid.",
        ("project_format", "project_format_unsupported_schema"): "The project file uses an unsupported schema.",
        ("project_format", "project_format_missing_field"): "The project file format is invalid.",
        ("project_format", "project_format_unknown_field"): "The project file format is invalid.",
        ("project_format", "project_format_invalid_field"): "The project file format is invalid.",
        ("project_format", "project_format_reference_error"): "The project file references unavailable data.",
        ("project_format", "project_format_model_invalid"): "The project file contains invalid project data.",
        ("project_session", "project_session_publication_plan_mismatch"): "The project publication plan is no longer valid.",
        ("project_session", "project_session_save_as_required"): "The project must be saved to a new path.",
        ("project_session", "project_session_not_ready"): "The project is not ready for this operation.",
        ("project_session", "project_session_operation_active"): "The project already has an operation in progress.",
        ("project_session", "project_session_operation_stale"): "The project operation is no longer current.",
        ("project_session", "project_session_project_stale"): "The project changed before the operation completed.",
    }
)
_WORKSPACE_CAUGHT_ERROR_TEXT = MappingProxyType(
    {
        "workspace_continuation_dispatch_failed": "The workspace continuation failed. Investigate this issue in Diagnostics.",
        "workspace_lifecycle_dispatch_failed": "The workspace lifecycle dispatch failed. Investigate this issue in Diagnostics.",
        "workspace_lifecycle_continue_failed": "The workspace lifecycle continuation failed. Investigate this issue in Diagnostics.",
        "workspace_exit_primary_continue_failed": "The primary Exit continuation failed. Investigate this issue in Diagnostics.",
        "workspace_exit_return_continue_failed": "The Exit return continuation failed. Investigate this issue in Diagnostics.",
        "workspace_active_task_terminal_failed": "The active task could not reach its terminal state. Investigate this issue in Diagnostics.",
        "workspace_close_teardown_retry_failed": "The project close retry failed. Investigate this issue in Diagnostics.",
        "workspace_exit_teardown_retry_failed": "The Exit teardown retry failed. Investigate this issue in Diagnostics.",
        "workspace_shell_effect_failed": "A workspace shell effect failed. Investigate this issue in Diagnostics.",
    }
)


def _workspace_user_error_text(owner: str | None, code: str | None) -> str:
    return _WORKSPACE_USER_ERROR_TEXT.get((owner, code), _WORKSPACE_UNKNOWN_ERROR_TEXT)


def _workspace_caught_error_text(code: str | None) -> str:
    return _WORKSPACE_CAUGHT_ERROR_TEXT.get(code, _WORKSPACE_UNKNOWN_ERROR_TEXT)


def _workspace_owner_error_text(error: object) -> str:
    key = _workspace_error_key(error)
    if key is not None:
        return _workspace_user_error_text(*key)
    owner = getattr(error, "owner", None)
    code = getattr(error, "code", None)
    code_value = code if isinstance(code, str) else getattr(code, "value", None)
    return _workspace_user_error_text(owner, code_value)


def _workspace_error_key(error: object) -> tuple[str, str] | None:
    if isinstance(error, WorkspaceOperationError):
        return "workspace", error.code.value
    if isinstance(error, ProjectStorageError):
        return "project_storage", error.code.value
    if isinstance(error, ProjectFormatError):
        return "project_format", error.code.value
    if isinstance(error, ProjectSessionError):
        return "project_session", error.code.value
    return None

class CommandId(str, Enum):
    DOCUMENT_NEW = "document.new"
    DOCUMENT_OPEN = "document.open"
    DOCUMENT_OPEN_RECENT = "document.open_recent"
    DOCUMENT_CLOSE = "document.close"
    DOCUMENT_SAVE = "document.save"
    DOCUMENT_SAVE_AS = "document.save_as"
    MEDIA_IMPORT = "media.import"
    MEDIA_RELINK = "media.relink"
    MEDIA_REPLACE = "media.replace"
    MEDIA_RESELECT_STREAMS = "media.reselect_streams"
    MEDIA_REMOVE_ASSET = "media.remove_asset"
    MEDIA_CREATE_BIN = "media.create_bin"
    MEDIA_RENAME_BIN = "media.rename_bin"
    MEDIA_DELETE_BIN = "media.delete_bin"
    MEDIA_MOVE_ASSETS = "media.move_assets"
    MEDIA_SET_ASSET_METADATA = "media.set_asset_metadata"
    APPLICATION_EXIT = "application.exit"
    EDIT_UNDO = "edit.undo"
    EDIT_REDO = "edit.redo"
    EDIT_SPLIT = "edit.split"
    EDIT_DELETE = "edit.delete"
    EDIT_DETACH = "edit.detach"
    EDIT_RENAME_TRACK = "edit.rename_track"
    EDIT_REORDER_TRACK = "edit.reorder_track"
    EDIT_ADD_TRACK = "edit.add_track"
    EDIT_REMOVE_TRACK = "edit.remove_track"
    EDIT_SET_TRACK_LOCK = "edit.set_track_lock"
    EDIT_SET_TRACK_SYNC_LOCK = "edit.set_track_sync_lock"
    EDIT_SET_TRACK_MUTE = "edit.set_track_mute"
    EDIT_SET_TRACK_SOLO = "edit.set_track_solo"
    EDIT_SET_CLIP_MUTE = "edit.set_clip_mute"
    EDIT_SET_AUDIO_MIX = "edit.set_audio_mix"
    EDIT_SET_AUDIO_EFFECTS = "edit.set_audio_effects"
    EDIT_SET_PROGRAM_AUDIO_LIMITER = "edit.set_program_audio_limiter"
    EDIT_SET_CLIP_TRANSFORM = "edit.set_clip_transform"
    EDIT_SET_CLIPS_TRANSFORM = "edit.set_clips_transform"
    EDIT_SET_CLIP_OPACITY = "edit.set_clip_opacity"
    EDIT_SET_CLIP_MIRROR = "edit.set_clip_mirror"
    EDIT_SET_CLIP_BLEND_MODE = "edit.set_clip_blend_mode"
    EDIT_SET_CLIP_COLOR = "edit.set_clip_color"
    EDIT_SET_CLIP_LUT = "edit.set_clip_lut"
    EDIT_SET_VIDEO_COLOR_INTERPRETATION = "edit.set_video_color_interpretation"
    EDIT_REMOVE_VIDEO_COLOR_INTERPRETATION = (
        "edit.remove_video_color_interpretation"
    )
    EDIT_ADD_CLIP_KEYFRAME = "edit.add_clip_keyframe"
    EDIT_UPDATE_CLIP_KEYFRAME = "edit.update_clip_keyframe"
    EDIT_MOVE_CLIP_KEYFRAME = "edit.move_clip_keyframe"
    EDIT_SET_CLIP_KEYFRAME_INTERPOLATION = "edit.set_clip_keyframe_interpolation"
    EDIT_REMOVE_CLIP_KEYFRAME = "edit.remove_clip_keyframe"
    EDIT_RESET_CLIP_COMPOSITING = "edit.reset_clip_compositing"
    EDIT_ADD_CLIP_EFFECT = "edit.add_clip_effect"
    EDIT_SET_CLIP_EFFECT_PARAMS = "edit.set_clip_effect_params"
    EDIT_SET_CLIP_EFFECT_RANGE = "edit.set_clip_effect_range"
    EDIT_SET_CLIP_EFFECT_ENABLED = "edit.set_clip_effect_enabled"
    EDIT_MOVE_CLIP_EFFECT = "edit.move_clip_effect"
    EDIT_SET_CLIP_EFFECT_MASK = "edit.set_clip_effect_mask"
    EDIT_REMOVE_CLIP_EFFECT_MASK = "edit.remove_clip_effect_mask"
    EDIT_RESET_CLIP_EFFECT_MASK = "edit.reset_clip_effect_mask"
    EDIT_RESET_CLIP_EFFECT = "edit.reset_clip_effect"
    EDIT_REMOVE_CLIP_EFFECT = "edit.remove_clip_effect"
    EDIT_ADD_TRANSITION = "edit.add_transition"
    EDIT_UPDATE_TRANSITION = "edit.update_transition"
    EDIT_DELETE_TRANSITION = "edit.delete_transition"
    EDIT_SET_MAIN_TRACK = "edit.set_main_track"
    EDIT_ADD_MARKER = "edit.add_marker"
    EDIT_MOVE_MARKER = "edit.move_marker"
    EDIT_RENAME_MARKER = "edit.rename_marker"
    EDIT_RECOLOR_MARKER = "edit.recolor_marker"
    EDIT_DELETE_MARKER = "edit.delete_marker"
    EDIT_APPLY_PROGRAM_SETTINGS = "edit.apply_program_settings"
    EDIT_APPEND = "edit.append"
    EDIT_INSERT = "edit.insert"
    EDIT_OVERWRITE = "edit.overwrite"
    EDIT_PLACE = "edit.place"
    VIEW_TIMELINE_ZOOM_IN = "view.timeline_zoom_in"
    VIEW_TIMELINE_ZOOM_OUT = "view.timeline_zoom_out"
    VIEW_TIMELINE_ZOOM_RESET = "view.timeline_zoom_reset"
    VIEW_TIMELINE_FIT_SEQUENCE = "view.timeline_fit_sequence"
    VIEW_TIMELINE_FIT_SELECTION = "view.timeline_fit_selection"
    VIEW_THEME_LIGHT = "view.theme_light"
    VIEW_THEME_DARK = "view.theme_dark"
    PLAYBACK_TOGGLE = "playback.toggle"
    PLAYBACK_BEGIN = "playback.begin"
    PLAYBACK_PREVIOUS_FRAME = "playback.previous_frame"
    PLAYBACK_NEXT_FRAME = "playback.next_frame"
    PLAYBACK_RETRY = "playback.retry"
    EXPORT_OPEN_PANEL = "export.open_panel"
    EXPORT_START = "export.start"
    EXPORT_CANCEL = "export.cancel"
    EXPORT_RETRY = "export.retry"
    EXPORT_OPEN_OUTPUT = "export.open_output"
    HELP_ABOUT = "help.about"
    APPLICATION_SHOW_DIAGNOSTICS = "application.show_diagnostics"
    APPLICATION_SHOW_RECOVERY = "application.show_recovery"
    APPLICATION_RECOVER_CANDIDATE = "application.recover_candidate"
    EDIT_ADD_CAPTION_TRACK = "edit.add_caption_track"
    EDIT_REMOVE_CAPTION_TRACK = "edit.remove_caption_track"
    EDIT_SET_MAIN_CAPTION_TRACK = "edit.set_main_caption_track"
    EDIT_SET_CAPTION_LANGUAGE = "edit.set_caption_language"
    EDIT_SET_CAPTION_STYLE = "edit.set_caption_style"
    EDIT_REPLACE_CAPTION_FONT = "edit.replace_caption_font"
    EDIT_ADD_CAPTION_CUE = "edit.add_caption_cue"
    EDIT_SET_CAPTION_CUE = "edit.set_caption_cue"
    EDIT_REMOVE_CAPTION_CUES = "edit.remove_caption_cues"
    EDIT_SPLIT_CAPTION_CUE = "edit.split_caption_cue"
    EDIT_MERGE_CAPTION_CUES = "edit.merge_caption_cues"
    EDIT_IMPORT_ANIMATION_RESOURCE = "edit.import_animation_resource"
    EDIT_REMOVE_ANIMATION_RESOURCE = "edit.remove_animation_resource"
    EDIT_ADD_GRAPHICS_TRACK = "edit.add_graphics_track"
    EDIT_ADD_GRAPHICS_OBJECT = "edit.add_graphics_object"
    EDIT_SET_GRAPHICS_OBJECT = "edit.set_graphics_object"
    EDIT_SET_GRAPHICS_FADE = "edit.set_graphics_fade"
    EDIT_SET_GRAPHICS_TEXT_ANIMATION = "edit.set_graphics_text_animation"
    EDIT_MOVE_GRAPHICS_OBJECT = "edit.move_graphics_object"
    EDIT_TRIM_GRAPHICS_OBJECT = "edit.trim_graphics_object"
    EDIT_SPLIT_GRAPHICS_OBJECT = "edit.split_graphics_object"
    EDIT_DUPLICATE_GRAPHICS_OBJECT = "edit.duplicate_graphics_object"
    EDIT_REMOVE_GRAPHICS_OBJECTS = "edit.remove_graphics_objects"
    CAPTION_IMPORT_COMMIT = "caption.import_commit"
    EXPORT_CAPTION_SIDECAR = "export.caption_sidecar"
    EDIT_COPY = "edit.copy"
    EDIT_PASTE = "edit.paste"
    EDIT_DUPLICATE = "edit.duplicate"
    EDIT_APPLY_CLIP_ANIMATION_PRESET = "edit.apply_clip_animation_preset"
    EDIT_SET_CLIP_AUDIO_FADE = "edit.set_clip_audio_fade"
    EDIT_SET_CLIP_SPEED = "edit.set_clip_speed"
    EDIT_CREATE_FREEZE_FRAME = "edit.create_freeze_frame"
    EDIT_SET_SEQUENCE_COVER = "edit.set_sequence_cover"
    EDIT_CLEAR_SEQUENCE_COVER = "edit.clear_sequence_cover"
    EDIT_APPLY_AI_CANDIDATE = "edit.apply_ai_candidate"



class CommandReasonCode(str, Enum):
    WORKSPACE_EXIT_PREPARING = "workspace_exit_preparing"
    WORKSPACE_EXITING = "workspace_exiting"
    WORKSPACE_CLOSED = "workspace_closed"
    CURRENT_TAB_REQUIRED = "current_tab_required"
    TARGET_NOT_READY = "target_not_ready"
    TARGET_SAVING = "target_saving"
    TARGET_CLOSE_PREPARING = "target_close_preparing"
    TARGET_CLOSING = "target_closing"
    TARGET_CLEAN = "target_clean"
    MODAL_ACTIVE = "modal_active"
    TEXT_INPUT_ACTIVE = "text_input_active"
    IME_COMPOSING = "ime_composing"
    TIMELINE_DRAG_ACTIVE = "timeline_drag_active"
    FOCUS_OUTSIDE_SCOPE = "focus_outside_scope"
    NO_SELECTION = "no_selection"
    CLIPBOARD_EMPTY = "clipboard_empty"
    PASTE_TARGET_MISSING = "paste_target_missing"
    PASTE_TARGET_AMBIGUOUS = "paste_target_ambiguous"
    PASTE_TARGET_LOCKED = "paste_target_locked"
    PASTE_TARGET_INCOMPATIBLE = "paste_target_incompatible"
    NOT_LINKED = "not_linked"
    NOT_DETACHABLE = "not_detachable"
    NOTHING_TO_UNDO = "nothing_to_undo"
    NOTHING_TO_REDO = "nothing_to_redo"
    PREVIEW_UNAVAILABLE = "preview_unavailable"
    PREVIEW_CLOSED = "preview_closed"
    PREVIEW_ERROR = "preview_error"
    PREVIEW_RETRY_UNAVAILABLE = "preview_retry_unavailable"
    TIMELINE_EMPTY = "timeline_empty"
    EXPORT_SLOT_BUSY = "export_slot_busy"
    EXPORT_JOB_ACTIVE = "export_job_active"
    EXPORT_JOB_INACTIVE = "export_job_inactive"
    EXPORT_CANCEL_UNAVAILABLE = "export_cancel_unavailable"
    EXPORT_RETRY_UNAVAILABLE = "export_retry_unavailable"
    EXPORT_OUTPUT_UNAVAILABLE = "export_output_unavailable"
    RECENT_PROJECT_UNAVAILABLE = "recent_project_unavailable"
    FEATURE_UNAVAILABLE = "feature_unavailable"
    COMMAND_STATE_STALE = "command_state_stale"


class FocusScope(str, Enum):
    GLOBAL = "global"
    TIMELINE = "timeline"
    PREVIEW = "preview"
    TEXT_INPUT = "text_input"


class CommandResultStatus(str, Enum):
    EXECUTED = "executed"
    REJECTED = "rejected"
    COMMAND_STATE_STALE = "command_state_stale"
    DIALOG_REQUIRED = "dialog_required"
    EFFECT_REQUIRED = "effect_required"
    DIALOG_CANCELLED = "dialog_cancelled"
    PENDING = "pending"
    OWNER_ERROR = "owner_error"


class CommandDialogKind(str, Enum):
    NEW_PROJECT_TARGET = "new_project_target"
    OPEN_PROJECT_PATH = "open_project_path"
    SAVE_AS_TARGET = "save_as_target"
    EXPORT_TARGET = "export_target"
    WORKSPACE_LIFECYCLE = "workspace_lifecycle"


class CommandShellEffectKind(str, Enum):
    SET_EXPORT_PANEL_VISIBLE = "set_export_panel_visible"
    ACTIVATE_LIGHT_THEME = "activate_light_theme"
    ACTIVATE_DARK_THEME = "activate_dark_theme"
    SHOW_ABOUT = "show_about"
    OPEN_OUTPUT = "open_output"
    CLOSE_APPLICATION = "close_application"
    SHOW_DIAGNOSTICS = "show_diagnostics"
    SHOW_RECOVERY = "show_recovery"
    APPLY_TIMELINE_VIEWPORT = "apply_timeline_viewport"


class WorkspaceCommandPendingKind(str, Enum):
    LIFECYCLE_DECISION = "lifecycle_decision"
    LIFECYCLE_CHILD_TERMINAL = "lifecycle_child_terminal"
    EXPORT_JOB = "export_job"


class WorkspaceCommandScope(str, Enum):
    APPLICATION_GLOBAL = "application_global"
    CURRENT_TAB = "current_tab"
    FOCUS_LOCAL = "focus_local"


@dataclass(frozen=True, slots=True)
class SelectionSummary:
    selection_correlation: EntityId
    selected_clip_ids: tuple[EntityId, ...]
    primary_clip_id: EntityId | None

    def __post_init__(self) -> None:
        _identity(self.selection_correlation, "selection_correlation")
        if not isinstance(self.selected_clip_ids, tuple):
            raise TypeError("selected_clip_ids must be a tuple")
        for clip_id in self.selected_clip_ids:
            _identity(clip_id, "selected_clip_ids item")
        if len(set(self.selected_clip_ids)) != len(self.selected_clip_ids):
            raise ValueError("selected_clip_ids must not contain duplicates")
        if not self.selected_clip_ids:
            if self.primary_clip_id is not None:
                raise ValueError("empty selection cannot have a primary clip")
        elif self.primary_clip_id is None or self.primary_clip_id not in self.selected_clip_ids:
            raise ValueError("non-empty selection requires a primary member")


@dataclass(frozen=True, slots=True)
class CommandInteractionContext:
    workspace_id: EntityId
    tab_id: EntityId | None
    session_id: EntityId | None
    runtime_id: EntityId | None
    runtime_generation: int | None
    runtime_revision: int | None
    focus_scope: FocusScope
    focus_epoch: int | None
    modal_active: bool
    ime_composing: bool
    timeline_drag_active: bool
    selection: SelectionSummary | None
    export_panel_visible: bool
    theme_light_active: bool
    magnetic_enabled: bool = True
    magnetic_track_ids: frozenset[str] = frozenset()
    target_media_track_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _identity(self.workspace_id, "workspace_id")
        if not isinstance(self.focus_scope, FocusScope):
            raise TypeError("focus_scope must be a FocusScope")
        _strict_bools(
            self,
            "modal_active",
            "ime_composing",
            "timeline_drag_active",
            "export_panel_visible",
            "theme_light_active",
            "magnetic_enabled",
        )
        if not isinstance(self.magnetic_track_ids, frozenset) or any(
            not isinstance(track_id, str) or not track_id
            for track_id in self.magnetic_track_ids
        ):
            raise TypeError(
                "magnetic_track_ids must be a frozenset of non-empty strings"
            )
        if not isinstance(self.target_media_track_ids, tuple) or any(
            not isinstance(track_id, str) or not track_id
            for track_id in self.target_media_track_ids
        ):
            raise TypeError(
                "target_media_track_ids must be a tuple of non-empty strings"
            )
        if len(set(self.target_media_track_ids)) != len(
            self.target_media_track_ids
        ):
            raise ValueError("target_media_track_ids must not repeat a Track")
        target_values = (
            self.tab_id,
            self.session_id,
            self.runtime_id,
            self.runtime_generation,
            self.runtime_revision,
            self.focus_epoch,
            self.selection,
        )
        if all(value is None for value in target_values):
            if self.focus_scope is not FocusScope.GLOBAL:
                raise ValueError("no-tab interaction must use GLOBAL focus")
            if self.timeline_drag_active or self.export_panel_visible:
                raise ValueError("no-tab interaction cannot expose tab-local state")
        elif any(value is None for value in target_values):
            raise ValueError("tab interaction correlation fields must coexist")
        else:
            for name in ("tab_id", "session_id", "runtime_id"):
                _identity(getattr(self, name), name)
            for name in ("runtime_generation", "runtime_revision", "focus_epoch"):
                _revision(getattr(self, name), name)
            if not isinstance(self.selection, SelectionSummary):
                raise TypeError("selection must be a SelectionSummary")
        if self.ime_composing and self.focus_scope is not FocusScope.TEXT_INPUT:
            raise ValueError("IME composition requires TEXT_INPUT focus")


@dataclass(frozen=True, slots=True)
class PreviewCommandObservation:
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    playback_status: PlaybackStatus
    requested_playing: bool
    video_time: Time

    def __post_init__(self) -> None:
        for name in ("tab_id", "session_id", "runtime_id"):
            _identity(getattr(self, name), name)
        _revision(self.runtime_generation, "runtime_generation")
        if not isinstance(self.playback_status, PlaybackStatus):
            raise TypeError("playback_status must be a PlaybackStatus")
        _strict_bool(self.requested_playing, "requested_playing")
        if not isinstance(self.video_time, Time):
            raise TypeError("video_time must be a Time")


class _PreviewCommandRuntime(Protocol):
    def observe_preview(self) -> PreviewCommandObservation: ...

    def invoke_preview(
        self, command_id: CommandId
    ) -> tuple[PreviewCommandObservation, PlaybackError | None]: ...


class _ExportCommandRuntime(Protocol):
    def observe_export(self) -> ExportCommandObservation: ...

    def start_export(
        self, payload: ExportStartCommandPayload
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]: ...

    def enqueue_export(
        self, payload: ExportStartCommandPayload
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]: ...

    def cancel_export(
        self,
    ) -> tuple[ExportCommandObservation, EntityId, CommandOwnerError | None]: ...

    def retry_export(
        self,
        payload: ExportStartCommandPayload | None,
    ) -> tuple[ExportCommandObservation, EntityId | None, CommandOwnerError | None]: ...

    def commit_export_launch(self, lease_id: EntityId, job_id: EntityId) -> None: ...

    def export_caption_sidecar(
        self, payload: CaptionSidecarCommandPayload
    ) -> CommandOwnerError | None: ...


@dataclass(frozen=True, slots=True)
class ExportCommandObservation:
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    active_job_id: EntityId | None
    cancel_available: bool
    retry_job_id: EntityId | None
    output_path: str | None

    def __post_init__(self) -> None:
        for name in ("tab_id", "session_id", "runtime_id"):
            _identity(getattr(self, name), name)
        _revision(self.runtime_generation, "runtime_generation")
        _strict_bool(self.cancel_available, "cancel_available")
        for name in ("active_job_id", "retry_job_id"):
            value = getattr(self, name)
            if value is not None:
                _identity(value, name)
        populated = sum(
            value is not None
            for value in (self.active_job_id, self.retry_job_id, self.output_path)
        )
        if populated > 1:
            raise ValueError("active, retry and output observations are mutually exclusive")
        if self.cancel_available and self.active_job_id is None:
            raise ValueError("cancel_available requires an active job")
        if self.output_path is not None:
            _normalized_absolute_string_path(self.output_path, "output_path")


@dataclass(frozen=True, slots=True)
class WorkspaceCommandTarget:
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    expected_tab_revision: int
    expected_session_revision: int
    expected_project_revision: int
    expected_runtime_revision: int
    expected_command_revision: int
    focus_scope: FocusScope | None = None
    focus_epoch: int | None = None
    selection_correlation: EntityId | None = None

    def __post_init__(self) -> None:
        for name in ("tab_id", "session_id", "runtime_id"):
            _identity(getattr(self, name), name)
        for name in (
            "runtime_generation",
            "expected_tab_revision",
            "expected_session_revision",
            "expected_project_revision",
            "expected_runtime_revision",
            "expected_command_revision",
        ):
            _revision(getattr(self, name), name)
        if (self.focus_scope is None) != (self.focus_epoch is None):
            raise ValueError("focus_scope and focus_epoch must coexist")
        if self.focus_scope is not None:
            if not isinstance(self.focus_scope, FocusScope):
                raise TypeError("focus_scope must be a FocusScope or None")
            _revision(self.focus_epoch, "focus_epoch")
        if self.selection_correlation is not None:
            _identity(self.selection_correlation, "selection_correlation")


@dataclass(frozen=True, slots=True)
class CommandState:
    command_id: CommandId
    scope: WorkspaceCommandScope
    enabled: bool
    reason_code: CommandReasonCode | None
    user_text: str | None
    visible: bool
    checked: bool | None
    allows_auto_repeat: bool

    def __post_init__(self) -> None:
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if not isinstance(self.scope, WorkspaceCommandScope):
            raise TypeError("scope must be a WorkspaceCommandScope")
        _strict_bools(self, "enabled", "visible", "allows_auto_repeat")
        if self.reason_code is not None and not isinstance(
            self.reason_code, CommandReasonCode
        ):
            raise TypeError("reason_code must be a CommandReasonCode or None")
        if self.enabled is not (self.reason_code is None):
            raise ValueError("enabled must be equivalent to reason_code is None")
        if self.enabled and self.user_text is not None:
            raise ValueError("enabled state cannot carry disabled user_text")
        if self.user_text is not None and not isinstance(self.user_text, str):
            raise TypeError("user_text must be a string or None")
        checkable = {
            CommandId.VIEW_THEME_LIGHT,
            CommandId.VIEW_THEME_DARK,
            CommandId.PLAYBACK_TOGGLE,
            CommandId.EXPORT_OPEN_PANEL,
        }
        if self.command_id in checkable:
            if self.visible and not isinstance(self.checked, bool):
                raise TypeError("visible checkable command requires bool checked")
        elif self.checked is not None:
            raise ValueError("non-checkable command cannot carry checked")
        if not self.visible:
            if (
                self.enabled
                or self.reason_code is not CommandReasonCode.FEATURE_UNAVAILABLE
                or self.user_text is not None
                or self.checked is not None
                or self.allows_auto_repeat
            ):
                raise ValueError("hidden command must use the FEATURE_UNAVAILABLE shape")


@dataclass(frozen=True, slots=True)
class CommandStateSnapshot:
    workspace_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    tab_revision: int
    session_revision: int
    project_revision: int
    runtime_revision: int
    focus_scope: FocusScope
    focus_epoch: int
    selection_correlation: EntityId
    command_revision: int
    states: tuple[CommandState, ...]

    def __post_init__(self) -> None:
        for name in ("workspace_id", "tab_id", "session_id", "runtime_id"):
            _identity(getattr(self, name), name)
        for name in (
            "runtime_generation",
            "tab_revision",
            "session_revision",
            "project_revision",
            "runtime_revision",
            "focus_epoch",
            "command_revision",
        ):
            _revision(getattr(self, name), name)
        if not isinstance(self.focus_scope, FocusScope):
            raise TypeError("focus_scope must be a FocusScope")
        _identity(self.selection_correlation, "selection_correlation")
        expected = tuple(
            command_id
            for command_id in CommandId
            if _COMMAND_REGISTRY[command_id].scope
            is not WorkspaceCommandScope.APPLICATION_GLOBAL
        )
        _validate_state_tuple(self.states, expected)

    def state_for(self, command_id: CommandId) -> CommandState:
        if _COMMAND_REGISTRY[command_id].scope is WorkspaceCommandScope.APPLICATION_GLOBAL:
            raise ValueError("per-tab snapshot does not contain application-global commands")
        return self.states[tuple(state.command_id for state in self.states).index(command_id)]


@dataclass(frozen=True, slots=True)
class WorkspaceCommandStateSnapshot:
    workspace_id: EntityId
    workspace_revision: int
    command_revision: int
    current_target: WorkspaceCommandTarget | None
    states: tuple[CommandState, ...]

    def __post_init__(self) -> None:
        _identity(self.workspace_id, "workspace_id")
        _revision(self.workspace_revision, "workspace_revision")
        _revision(self.command_revision, "command_revision")
        if self.current_target is not None and not isinstance(
            self.current_target, WorkspaceCommandTarget
        ):
            raise TypeError("current_target must be a WorkspaceCommandTarget or None")
        _validate_state_tuple(self.states, tuple(CommandId))

    def state_for(self, command_id: CommandId) -> CommandState:
        if not isinstance(command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        return self.states[tuple(state.command_id for state in self.states).index(command_id)]


@dataclass(frozen=True, slots=True)
class ExportStartCommandPayload:
    """Confirmation-time target decision for one Export Start/Retry.

    A successful capture carries the exact frozen ``LocalFileObservation``.
    When the export factory could not observe the target at all, the payload
    carries only the exact ``unobservable_path`` so the owner can surface a
    stable ``export_target_unobservable`` error on the same command path. The
    two states are mutually exclusive; existence is always derived from the
    observation and never duplicated as a separate ``replace_existing`` field.
    """

    observation: LocalFileObservation | None = None
    unobservable_path: Path | None = None
    sidecar_observation: LocalFileObservation | None = None

    def __post_init__(self) -> None:
        if (self.observation is None) == (self.unobservable_path is None):
            raise ValueError(
                "Export Start payload must carry exactly one target decision"
            )
        if self.observation is not None:
            if not isinstance(self.observation, LocalFileObservation):
                raise TypeError(
                    "observation must be a LocalFileObservation or None"
                )
            target = Path(self.observation.canonical_path)
            _normalized_absolute_path(target, "target")
        else:
            if not isinstance(self.unobservable_path, Path):
                raise TypeError("unobservable_path must be a Path or None")
            target = self.unobservable_path
            # The observation already failed because this exact path could
            # not be resolved; keep the user-requested absolute path and
            # validate only its shape, without another filesystem call.
            _absolute_path_shape(target, "unobservable_path")
        if target.suffix.lower() != ".mp4":
            raise ValueError("Export target must use the .mp4 suffix")
        if self.sidecar_observation is not None:
            if not isinstance(self.sidecar_observation, LocalFileObservation):
                raise TypeError(
                    "sidecar_observation must be a LocalFileObservation or None"
                )
            sidecar = Path(self.sidecar_observation.canonical_path)
            _normalized_absolute_path(sidecar, "sidecar_target")
            if sidecar.suffix.lower() != ".srt":
                raise ValueError(
                    "Export sidecar target must use the .srt suffix"
                )
            if sidecar == target:
                raise ValueError(
                    "Export video and sidecar targets must be distinct"
                )

    @property
    def target(self) -> Path:
        if self.observation is not None:
            return Path(self.observation.canonical_path)
        assert self.unobservable_path is not None
        return self.unobservable_path

    @property
    def replace_existing(self) -> bool:
        return self.observation is not None and self.observation.existed


@dataclass(frozen=True, slots=True)
class RenameTrackCommandPayload:
    track_id: EntityId
    new_name: str

    def __post_init__(self) -> None:
        _identity(self.track_id, "track_id")
        if not isinstance(self.new_name, str):
            raise TypeError("new_name must be a string")


@dataclass(frozen=True, slots=True)
class ReorderTrackCommandPayload:
    track_id: EntityId
    target_ordinal: int

    def __post_init__(self) -> None:
        _identity(self.track_id, "track_id")
        _revision(self.target_ordinal, "target_ordinal")


@dataclass(frozen=True, slots=True)
class AddTrackCommandPayload:
    kind: TrackKind
    name: str | None = None
    track_id: EntityId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if self.name is not None and not isinstance(self.name, str):
            raise TypeError("name must be a string or None")
        if self.name is not None and not self.name.strip():
            raise ValueError("name must be non-empty or None")
        if self.track_id is not None:
            _identity(self.track_id, "track_id")


@dataclass(frozen=True, slots=True)
class RemoveTrackCommandPayload:
    track_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.track_id, "track_id")


@dataclass(frozen=True, slots=True)
class SetTrackLockCommandPayload:
    track_id: EntityId
    locked: bool

    def __post_init__(self) -> None:
        _identity(self.track_id, "track_id")
        _strict_bool(self.locked, "locked")


@dataclass(frozen=True, slots=True)
class SetMainMediaTrackCommandPayload:
    """Set, change or clear the Sequence-owned main video Track identity."""

    track_id: EntityId | None

    def __post_init__(self) -> None:
        if self.track_id is not None:
            _identity(self.track_id, "track_id")


@dataclass(frozen=True, slots=True)
class SetTrackSyncLockCommandPayload:
    track_id: EntityId
    sync_locked: bool

    def __post_init__(self) -> None:
        _identity(self.track_id, "track_id")
        _strict_bool(self.sync_locked, "sync_locked")


@dataclass(frozen=True, slots=True)
class SetClipMuteCommandPayload:
    """Unified Clip mute value applied to the resolved Audio Clip scope."""

    muted: bool

    def __post_init__(self) -> None:
        _strict_bool(self.muted, "muted")


@dataclass(frozen=True, slots=True)
class SetAudioMixCommandPayload:
    """One revision-bound, atomic Element/Track audio control submission."""

    expected: ProjectEditVersion
    track_id: EntityId
    track_level_db: Fraction
    clip_id: EntityId | None = None
    element_id: EntityId | None = None
    mix: AudioElementMix | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        _identity(self.track_id, "track_id")
        SetTrackAudioLevelEdit(self.track_id, self.track_level_db)
        if self.clip_id is None:
            if self.element_id is not None or self.mix is not None:
                raise ValueError("element identity and mix require a Clip")
        else:
            SetAudioElementMixEdit(self.clip_id, self.element_id, self.mix)


@dataclass(frozen=True, slots=True)
class SetAudioElementEffectsCommandPayload:
    """Replace one Audio Element's fixed insert chain in one transaction."""

    expected: ProjectEditVersion
    clip_id: EntityId
    element_id: EntityId
    effects: AudioElementEffects | None

    def __post_init__(self) -> None:
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        _identity(self.clip_id, "clip_id")
        _identity(self.element_id, "element_id")
        SetAudioElementEffectsEdit(self.clip_id, self.element_id, self.effects)


@dataclass(frozen=True, slots=True)
class SetProgramAudioLimiterCommandPayload:
    """Replace the Sequence-owned Program peak limiter in one transaction."""

    expected: ProjectEditVersion
    limiter: AudioLimiter

    def __post_init__(self) -> None:
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        SetProgramAudioLimiterEdit(self.limiter)


@dataclass(frozen=True, slots=True)
class SetClipAudioFadeCommandPayload:
    """Replace one Clip's head/tail audio fade (Audio Contract).

    The target Clip is explicit; a UI selection is never used in its place. The
    Clip-owned fade envelops every Audio Element of that Clip, and the editing
    engine refuses an over-long or overlapping value instead of clamping it.
    """

    expected: ProjectEditVersion
    clip_id: EntityId
    audio_fade: ClipAudioFade | None

    def __post_init__(self) -> None:
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        _identity(self.clip_id, "clip_id")
        if self.audio_fade is not None and not isinstance(
            self.audio_fade, ClipAudioFade
        ):
            raise TypeError("audio_fade must be a ClipAudioFade or None")


@dataclass(frozen=True, slots=True)
class SetClipTransformCommandPayload:
    """Replace one video Clip's whole persistent :class:`ClipTransform`.

    The target Clip is explicit; a UI selection is never used in its place
    (Contract §5/§9). The Core value object already rejects non-exact or
    out-of-range fields, so an illegal draft never reaches the command.
    """

    clip_id: EntityId
    transform: ClipTransform

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")


@dataclass(frozen=True, slots=True)
class BatchClipKeyframeCommand:
    """One existing keyframe value a canvas batch gesture rewrites."""

    parameter: AnimatableParameter
    keyframe_id: EntityId
    value: PositionValue | Fraction

    def __post_init__(self) -> None:
        if self.parameter not in (
            AnimatableParameter.POSITION,
            AnimatableParameter.SCALE,
            AnimatableParameter.ROTATION,
        ):
            raise ValueError(
                "a batch gesture only rewrites position/scale/rotation"
            )
        _identity(self.keyframe_id, "keyframe_id")
        _keyframe_value(self.parameter, self.value)


@dataclass(frozen=True, slots=True)
class BatchClipTransformCommand:
    """One member of a canvas batch Transform submission."""

    clip_id: EntityId
    transform: ClipTransform | None = None
    keyframes: tuple[BatchClipKeyframeCommand, ...] = ()

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if self.transform is not None and not isinstance(
            self.transform, ClipTransform
        ):
            raise TypeError("transform must be a ClipTransform or None")
        values = tuple(self.keyframes)
        if any(
            not isinstance(item, BatchClipKeyframeCommand) for item in values
        ):
            raise TypeError(
                "keyframes must contain BatchClipKeyframeCommand values"
            )
        if len({item.parameter for item in values}) != len(values):
            raise ValueError("keyframes must not repeat one parameter")
        object.__setattr__(self, "keyframes", values)
        if self.transform is None and not values:
            raise ValueError(
                "a batch member needs a static transform or a keyframe value"
            )


@dataclass(frozen=True, slots=True)
class SetClipsTransformCommandPayload:
    """Replace several video Clips' Transforms in one atomic submission.

    One canvas batch gesture (translate/scale/rotate around the shared visible
    boundary) becomes one payload and one ``ProjectEditRequest``, so it is one
    history entry and one Undo. Every member names its own Clip explicitly; the
    UI selection is never used in its place. An animated member rewrites the
    keyframe that already sits on this frame instead of creating one, and a
    member that needs neither a static write nor a keyframe write is not a
    legal payload.
    """

    members: tuple[BatchClipTransformCommand, ...]

    def __post_init__(self) -> None:
        values = tuple(self.members)
        if not values:
            raise ValueError("a batch transform needs at least one member")
        if any(
            not isinstance(item, BatchClipTransformCommand) for item in values
        ):
            raise TypeError(
                "members must contain BatchClipTransformCommand values"
            )
        if len({item.clip_id for item in values}) != len(values):
            raise ValueError("members must not repeat one Clip identity")
        object.__setattr__(self, "members", values)


@dataclass(frozen=True, slots=True)
class SetClipOpacityCommandPayload:
    """Replace one video Clip's Clip Opacity.

    Blend mode is submitted through :class:`SetClipBlendModeCommandPayload` so
    an opacity change can never silently reset a non-Normal mode. The Core value
    rules reject float, bool or out-of-range opacity before dispatch.
    """

    clip_id: EntityId
    opacity: Fraction

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if isinstance(self.opacity, bool) or not isinstance(
            self.opacity, Fraction
        ):
            raise TypeError("opacity must be an exact Fraction")
        if self.opacity < 0 or self.opacity > 1:
            raise ValueError("opacity must be within [0, 1]")


@dataclass(frozen=True, slots=True)
class SetClipBlendModeCommandPayload:
    """Replace one video Clip's closed blend-mode token (Contract §5/§9).

    The target Clip is explicit; a UI selection is never used in its place.
    Only the four Core tokens are accepted, so an unknown or future token is
    rejected before dispatch instead of being coerced to Normal.
    """

    clip_id: EntityId
    blend_mode: ClipBlendMode

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.blend_mode, ClipBlendMode):
            raise TypeError("blend_mode must be a ClipBlendMode")


@dataclass(frozen=True, slots=True)
class SetClipMirrorCommandPayload:
    """Replace one video Clip's horizontal mirror flag (Contract §3.1/§5).

    The target Clip is explicit; a UI selection is never used in its place. The
    flag is a closed geometry switch, not a negative scale, so position, scale,
    rotation, animation, opacity and blend mode are preserved exactly by its own
    editing operation.
    """

    clip_id: EntityId
    mirror_horizontal: bool

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.mirror_horizontal, bool):
            raise TypeError("mirror_horizontal must be a bool")


@dataclass(frozen=True, slots=True)
class SetClipSpeedCommandPayload:
    """Set one Clip's positive constant speed (Timeline ``TE-UC-001``).

    The target Clip is explicit; a UI selection is never used in its place.
    ``speed`` is an exact ``Fraction`` and the Core value object owns the
    supported range, so an illegal draft is refused before dispatch instead of
    being clamped.
    """

    clip_id: EntityId
    speed: Fraction

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.speed, Fraction) or isinstance(self.speed, bool):
            raise TypeError("speed must be an exact Fraction")
        if self.speed <= 0:
            raise ValueError("speed must be greater than zero")


@dataclass(frozen=True, slots=True)
class CreateFreezeFrameCommandPayload:
    """Insert one freeze-frame Clip at an exact program instant (``TE-UC-002``).

    The target Clip is explicit and ``at`` is the caller's exact Program
    instant; ``duration`` is the user-specified freeze length and must be a
    whole number of Sequence edit frames. The app owner mints every new
    identity in :func:`_clip_freeze_edit_request`, so the UI never invents
    Project identity and a retry or history replay uses the same values.
    """

    clip_id: EntityId
    at: Time
    duration: Time

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time")
        if self.duration <= Time.zero():
            raise ValueError("duration must be positive")


@dataclass(frozen=True, slots=True)
class SetClipColorCommandPayload:
    """Replace one video Clip's five static basic grading parameters.

    The target Clip is explicit; a UI selection is never used in its place. The
    Core value object rejects non-exact or out-of-range parameters before
    dispatch, so Preview/Export never clamp a durable value.
    """

    clip_id: EntityId
    color: ClipColorAdjustments

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError("color must be a ClipColorAdjustments")


@dataclass(frozen=True, slots=True)
class SetClipLutCommandPayload:
    """Apply, retune, reset or remove one video Clip's creative LUT.

    The target Clip is explicit; a UI selection is never used in its place.
    ``lut`` is the exact persistent reference the user applied - content
    identity, display name, grid size and intensity - or ``None`` to remove it.
    The Core value object rejects a malformed identity, size or intensity before
    dispatch, so Preview/Export never consume an unvalidated claim.
    """

    clip_id: EntityId
    lut: ClipCreativeLut | None

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if self.lut is not None and not isinstance(self.lut, ClipCreativeLut):
            raise TypeError("lut must be a ClipCreativeLut or None")


@dataclass(frozen=True, slots=True)
class ApplyAiCandidateCommandPayload:
    """Commit one reviewed, still-fresh AI rough-cut candidate.

    The payload carries the **already built** ``ProjectEditRequest``: one
    ordered operation batch (optional Track creation, one ``PlaceClipsEdit`` per
    candidate Clip, the main-track identity) with the exact edit version the
    candidate was reviewed against. The Router re-checks that version before
    submitting, so a candidate whose baseline moved is rejected with a zero
    transaction, and the batch itself is one history entry and one Undo.

    The candidate's own identity travels alongside so the owning tab can refuse
    a repeat Apply of the same candidate after it was committed.
    """

    request: ProjectEditRequest
    candidate_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.request, ProjectEditRequest):
            raise TypeError("request must be a ProjectEditRequest")
        if not isinstance(self.candidate_id, str) or not self.candidate_id:
            raise TypeError("candidate_id must be a non-empty string")


@dataclass(frozen=True, slots=True)
class ApplyAiIncrementalCandidatePayload:
    """Commit one reviewed, still-fresh AI Timeline candidate.

    The payload carries the **frozen plan** of either closed edit format (the
    incremental Timeline candidate or a Chat edit message), its one expanded
    batch and the candidate identity together, and the Router requires all three to describe
    the same candidate before it executes anything: the plan is re-expanded
    against the current Project, its replay must equal the request's operations,
    and ``request.expected`` must be the plan's own baseline. A stale plan or a
    request that belongs to a different candidate is refused with zero
    transaction, so ``ProjectSession.editing`` never sees an unverified batch.
    A successful Apply is still one editing transaction, one history entry and
    one Undo.
    """

    request: ProjectEditRequest
    plan: AiIncrementalPlan | AiChatEditPlan
    candidate_id: str
    transitions: tuple[TransitionAdmissionIdentity, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.request, ProjectEditRequest):
            raise TypeError("request must be a ProjectEditRequest")
        if not isinstance(self.plan, (AiIncrementalPlan, AiChatEditPlan)):
            raise TypeError(
                "plan must be an AiIncrementalPlan or an AiChatEditPlan"
            )
        if not isinstance(self.candidate_id, str) or not self.candidate_id:
            raise TypeError("candidate_id must be a non-empty string")
        transitions = tuple(self.transitions)
        if any(
            not isinstance(item, TransitionAdmissionIdentity)
            for item in transitions
        ):
            raise TypeError(
                "transitions must contain TransitionAdmissionIdentity values"
            )
        if len({item.transition.id for item in transitions}) != len(transitions):
            raise ValueError("transitions must be unique by identity")
        object.__setattr__(self, "transitions", transitions)


@dataclass(frozen=True, slots=True)
class SetSequenceCoverFrameCommandPayload:
    """Publish one already published cover image as the Sequence poster.

    The payload carries the exact accepted Program time plus the content
    identity and raster size of an image the caller has already published to the
    cover store. The resource is therefore committed only after it really
    exists, so a published failure can never leave an unresolvable reference.

    It also carries the **capture-time** identity of the candidate: the Project
    revision and the program-content digest observed together with the picture.
    Confirmation therefore verifies that the candidate still describes this
    Project instead of re-minting the current digest for an older picture; a
    mismatch is a stale-candidate rejection with a zero-transaction outcome.
    """

    frame: Time
    image_sha256: str
    image_width: int
    image_height: int
    content_digest: str
    expected_project_revision: int

    def __post_init__(self) -> None:
        if not isinstance(self.frame, Time):
            raise TypeError("frame must be a Time")
        if self.frame < Time.zero():
            raise ValueError("frame must not be negative")
        for field_name in ("image_sha256", "content_digest"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or len(value) != 64:
                raise ValueError(
                    f"{field_name} must be a 64-character hex digest"
                )
            int(value, 16)
        for field_name in ("image_width", "image_height"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{field_name} must be a positive integer")
        revision = self.expected_project_revision
        if (
            isinstance(revision, bool)
            or not isinstance(revision, int)
            or revision < 0
        ):
            raise ValueError(
                "expected_project_revision must be a non-bool non-negative "
                "integer"
            )


@dataclass(frozen=True, slots=True)
class ClearSequenceCoverFrameCommandPayload:
    """Clear the Sequence cover-frame selection (never the Timeline)."""


@dataclass(frozen=True, slots=True)
class SetVideoColorInterpretationCommandPayload:
    """Persist one input color interpretation bound to a media revision."""

    interpretation: VideoColorInterpretation

    def __post_init__(self) -> None:
        if not isinstance(self.interpretation, VideoColorInterpretation):
            raise TypeError(
                "interpretation must be a VideoColorInterpretation"
            )


@dataclass(frozen=True, slots=True)
class RemoveVideoColorInterpretationCommandPayload:
    """Forget one persistent input color interpretation."""

    asset_id: EntityId
    stream_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.asset_id, "asset_id")
        _identity(self.stream_id, "stream_id")


@dataclass(frozen=True, slots=True)
class AddClipKeyframeCommandPayload:
    """Add one keyframe at the current Program time to one explicit Clip.

    ``at`` is the Program instant the user acted on; the request builder snaps
    it onto the current Sequence edit frame and derives the Clip-local
    keyframe time, so the payload itself carries no persistent time. ``value``
    is the parameter value to record at that point and must match the
    parameter's Core type and range.
    """

    clip_id: EntityId
    parameter: AnimatableParameter
    at: Time
    value: PositionValue | Fraction

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.parameter, AnimatableParameter):
            raise TypeError("parameter must be an AnimatableParameter")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        _keyframe_value(self.parameter, self.value)


@dataclass(frozen=True, slots=True)
class UpdateClipKeyframeCommandPayload:
    """Replace the value of one existing keyframe by stable identity."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId
    value: PositionValue | Fraction

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.keyframe_id, "keyframe_id")
        if not isinstance(self.parameter, AnimatableParameter):
            raise TypeError("parameter must be an AnimatableParameter")
        _keyframe_value(self.parameter, self.value)


@dataclass(frozen=True, slots=True)
class MoveClipKeyframeCommandPayload:
    """Move one keyframe to the Program instant the user dropped it on."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.keyframe_id, "keyframe_id")
        if not isinstance(self.parameter, AnimatableParameter):
            raise TypeError("parameter must be an AnimatableParameter")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class SetClipKeyframeInterpolationCommandPayload:
    """Set the outgoing interpolation of one existing keyframe."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId
    interpolation: KeyframeInterpolation

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.keyframe_id, "keyframe_id")
        if not isinstance(self.parameter, AnimatableParameter):
            raise TypeError("parameter must be an AnimatableParameter")
        if not isinstance(self.interpolation, KeyframeInterpolation):
            raise TypeError(
                "interpolation must be a closed KeyframeInterpolation"
            )


@dataclass(frozen=True, slots=True)
class ApplyClipAnimationPresetCommandPayload:
    """Expand one entrance/exit animation preset into real Clip keyframes.

    ``duration_frames`` is a whole number of Sequence edit frames: the request
    builder resolves it onto exact ``Time`` with the current Sequence edit rate,
    so no float and no wall-clock duration ever enters the Project. The payload
    carries no keyframe identity or value; the app planner owns the expansion.
    """

    clip_id: EntityId
    preset: ClipAnimationPreset
    duration_frames: int

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.preset, ClipAnimationPreset):
            raise TypeError("preset must be a ClipAnimationPreset")
        if (
            isinstance(self.duration_frames, bool)
            or not isinstance(self.duration_frames, int)
            or self.duration_frames <= 0
        ):
            raise ValueError(
                "duration_frames must be a positive non-bool integer"
            )


@dataclass(frozen=True, slots=True)
class RemoveClipKeyframeCommandPayload:
    """Delete one keyframe; deleting the last one keeps its value static."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.keyframe_id, "keyframe_id")
        if not isinstance(self.parameter, AnimatableParameter):
            raise TypeError("parameter must be an AnimatableParameter")


@dataclass(frozen=True, slots=True)
class ResetClipCompositingCommandPayload:
    """Reset explicit parameters to defaults and drop their keyframe tracks.

    The UI is responsible for confirming the destructive scope before
    submitting; this payload only carries the exact parameter set.
    """

    clip_id: EntityId
    parameters: tuple[AnimatableParameter, ...]

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        try:
            values = tuple(self.parameters)
        except TypeError as error:
            raise TypeError("parameters must be a sequence") from error
        if not values:
            raise ValueError("parameters must not be empty")
        if len(set(values)) != len(values):
            raise ValueError("parameters must not repeat")
        for parameter in values:
            if not isinstance(parameter, AnimatableParameter):
                raise TypeError("parameters must be AnimatableParameter values")
        object.__setattr__(self, "parameters", values)


def _keyframe_value(
    parameter: AnimatableParameter,
    value: object,
) -> None:
    """Reject a keyframe draft whose Core type does not match the parameter."""

    if parameter is AnimatableParameter.POSITION:
        if not isinstance(value, PositionValue):
            raise TypeError("position keyframe value must be a PositionValue")
        return
    if isinstance(value, bool) or not isinstance(value, Fraction):
        raise TypeError("scalar keyframe value must be an exact Fraction")


@dataclass(frozen=True, slots=True)
class AddClipEffectCommandPayload:
    """Add one default crop/blur/sharpen entry to one explicit video Clip."""

    clip_id: EntityId
    kind: ClipEffectKind

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if not isinstance(self.kind, ClipEffectKind):
            raise TypeError("kind must be a ClipEffectKind")


@dataclass(frozen=True, slots=True)
class SetClipEffectParamsCommandPayload:
    """Replace one effect entry parameters (Reset submits its defaults)."""

    clip_id: EntityId
    effect_id: EntityId
    params: EffectParams

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")
        if not isinstance(
            self.params,
            (
                CropEffectParams,
                BlurEffectParams,
                SharpenEffectParams,
                ChromaKeyEffectParams,
            ),
        ):
            raise TypeError("params must be an effect parameter value")


@dataclass(frozen=True, slots=True)
class SetClipEffectRangeCommandPayload:
    """Set the half-open Clip-local interval of one effect overlay."""

    clip_id: EntityId
    effect_id: EntityId
    active_range: TimeRange

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")
        if not isinstance(self.active_range, TimeRange):
            raise TypeError("active_range must be a TimeRange")


@dataclass(frozen=True, slots=True)
class SetClipEffectEnabledCommandPayload:
    """Persistently enable/disable one effect entry (mask preserved)."""

    clip_id: EntityId
    effect_id: EntityId
    enabled: bool

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a bool")


@dataclass(frozen=True, slots=True)
class MoveClipEffectCommandPayload:
    """Move one effect entry to a new zero-based stack index."""

    clip_id: EntityId
    effect_id: EntityId
    to_index: int

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")
        if isinstance(self.to_index, bool) or not isinstance(self.to_index, int):
            raise TypeError("to_index must be an integer")
        if self.to_index < 0:
            raise ValueError("to_index must not be negative")


@dataclass(frozen=True, slots=True)
class SetClipEffectMaskCommandPayload:
    """Add or replace the single static mask of one blur/sharpen entry."""

    clip_id: EntityId
    effect_id: EntityId
    mask: EffectMask

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")
        if not isinstance(self.mask, EffectMask):
            raise TypeError("mask must be an EffectMask")


@dataclass(frozen=True, slots=True)
class RemoveClipEffectMaskCommandPayload:
    """Remove only the static mask of one blur/sharpen entry."""

    clip_id: EntityId
    effect_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")


@dataclass(frozen=True, slots=True)
class ResetClipEffectMaskCommandPayload:
    """Reset the current mask parameters, keeping its shape and identity."""

    clip_id: EntityId
    effect_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")


@dataclass(frozen=True, slots=True)
class ResetClipEffectCommandPayload:
    """Reset one effect entry parameters; its associated mask is preserved."""

    clip_id: EntityId
    effect_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")


@dataclass(frozen=True, slots=True)
class RemoveClipEffectCommandPayload:
    """Delete one effect entry and its associated mask in one transaction."""

    clip_id: EntityId
    effect_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        _identity(self.effect_id, "effect_id")


@dataclass(frozen=True, slots=True)
class AddTimelineTransitionCommandPayload:
    """Add one fully admitted transition at one exact Project revision."""

    transition: Transition
    expected: ProjectEditVersion
    admission: TransitionAdmissionIdentity

    def __post_init__(self) -> None:
        if not isinstance(self.transition, Transition):
            raise TypeError("transition must be a Transition")
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        if not isinstance(self.admission, TransitionAdmissionIdentity):
            raise TypeError("admission must be a TransitionAdmissionIdentity")
        if self.admission.transition != self.transition:
            raise ValueError("admission must describe the submitted transition")
        if (
            self.admission.project_id != self.expected.project_id
            or self.admission.project_revision
            != self.expected.project_revision
            or self.admission.scope.project_id != self.expected.project_id
            or self.admission.scope.session_id != self.expected.session_id
            or self.admission.scope.project_revision
            != self.expected.project_revision
        ):
            raise ValueError(
                "admission must match the expected session/revision/scope"
            )


@dataclass(frozen=True, slots=True)
class UpdateTimelineTransitionCommandPayload:
    """Replace one admitted transition by stable identity."""

    transition: Transition
    expected: ProjectEditVersion
    admission: TransitionAdmissionIdentity

    def __post_init__(self) -> None:
        if not isinstance(self.transition, Transition):
            raise TypeError("transition must be a Transition")
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        if not isinstance(self.admission, TransitionAdmissionIdentity):
            raise TypeError("admission must be a TransitionAdmissionIdentity")
        if self.admission.transition != self.transition:
            raise ValueError("admission must describe the submitted transition")
        if (
            self.admission.project_id != self.expected.project_id
            or self.admission.project_revision
            != self.expected.project_revision
            or self.admission.scope.project_id != self.expected.project_id
            or self.admission.scope.session_id != self.expected.session_id
            or self.admission.scope.project_revision
            != self.expected.project_revision
        ):
            raise ValueError(
                "admission must match the expected session/revision/scope"
            )


@dataclass(frozen=True, slots=True)
class DeleteTimelineTransitionCommandPayload:
    """Delete one explicit transition by stable identity."""

    transition_id: EntityId
    expected: ProjectEditVersion

    def __post_init__(self) -> None:
        _identity(self.transition_id, "transition_id")
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")


@dataclass(frozen=True, slots=True)
class DetachClipCommandPayload:
    """Exact composite Clip element set to detach (``None`` = all elements).

    ``element_ids`` carries real Element identity so a stale menu or a renamed
    element can never detach a different element by position. Empty, repeated or
    unknown ids are rejected before any Project mutation; the Router resolves
    the placement and identity plan for the current revision.
    """

    clip_id: EntityId
    element_ids: tuple[EntityId, ...] | None = None

    def __post_init__(self) -> None:
        _identity(self.clip_id, "clip_id")
        if self.element_ids is None:
            return
        resolved = tuple(self.element_ids)
        if not resolved:
            raise ValueError(
                "element_ids must be non-empty; pass None to detach all"
            )
        for element_id in resolved:
            _identity(element_id, "element_ids[]")
        if len(set(resolved)) != len(resolved):
            raise ValueError("element_ids must not repeat an Element ID")
        object.__setattr__(self, "element_ids", resolved)


@dataclass(frozen=True, slots=True)
class PasteClipsCommandPayload:
    """Admitted evidence for one Paste or Duplicate commit.

    The payload carries the immutable admission produced by the app admission
    owner (frozen plan, fresh media identity and one TransitionAdmissionIdentity
    per copied transition). The Router rechecks it against the fresh Project
    immediately before the single transaction, so a stale admission can never
    publish copies or transitions.
    """

    admission: ClipPasteAdmission

    def __post_init__(self) -> None:
        if not isinstance(self.admission, ClipPasteAdmission):
            raise TypeError("admission must be a ClipPasteAdmission")


@dataclass(frozen=True, slots=True)
class SetTrackMuteCommandPayload:
    track_id: EntityId
    muted: bool

    def __post_init__(self) -> None:
        _identity(self.track_id, "track_id")
        _strict_bool(self.muted, "muted")


@dataclass(frozen=True, slots=True)
class SetTrackSoloCommandPayload:
    track_id: EntityId
    soloed: bool

    def __post_init__(self) -> None:
        _identity(self.track_id, "track_id")
        _strict_bool(self.soloed, "soloed")


@dataclass(frozen=True, slots=True)
class AddMarkerCommandPayload:
    time: Time
    name: str
    color: MarkerColor = MarkerColor.DEFAULT

    def __post_init__(self) -> None:
        if not isinstance(self.time, Time):
            raise TypeError("time must be a Time")
        if self.time < Time.zero():
            raise ValueError("time must be non-negative")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a visible non-empty string")
        if not isinstance(self.color, MarkerColor):
            raise TypeError("color must be a MarkerColor")


@dataclass(frozen=True, slots=True)
class MoveMarkerCommandPayload:
    marker_id: EntityId
    new_time: Time

    def __post_init__(self) -> None:
        _identity(self.marker_id, "marker_id")
        if not isinstance(self.new_time, Time):
            raise TypeError("new_time must be a Time")
        if self.new_time < Time.zero():
            raise ValueError("new_time must be non-negative")


@dataclass(frozen=True, slots=True)
class RenameMarkerCommandPayload:
    marker_id: EntityId
    new_name: str

    def __post_init__(self) -> None:
        _identity(self.marker_id, "marker_id")
        if not isinstance(self.new_name, str) or not self.new_name.strip():
            raise ValueError("new_name must be a visible non-empty string")


@dataclass(frozen=True, slots=True)
class RecolorMarkerCommandPayload:
    marker_id: EntityId
    new_color: MarkerColor

    def __post_init__(self) -> None:
        _identity(self.marker_id, "marker_id")
        if not isinstance(self.new_color, MarkerColor):
            raise TypeError("new_color must be a MarkerColor")


@dataclass(frozen=True, slots=True)
class DeleteMarkerCommandPayload:
    marker_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.marker_id, "marker_id")


@dataclass(frozen=True, slots=True)
class AppendCommandPayload:
    request: PlacementRequest

    def __post_init__(self) -> None:
        if not isinstance(self.request, PlacementRequest):
            raise TypeError("request must be a PlacementRequest")


@dataclass(frozen=True, slots=True)
class InsertCommandPayload:
    record_time: Time
    request: PlacementRequest
    new_tracks: tuple[MediaDropNewTrack, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.record_time, Time):
            raise TypeError("record_time must be a Time")
        if self.record_time < Time.zero():
            raise ValueError("record_time must be non-negative")
        if not isinstance(self.request, PlacementRequest):
            raise TypeError("request must be a PlacementRequest")
        if not isinstance(self.new_tracks, tuple):
            raise TypeError("new_tracks must be a tuple")
        for track in self.new_tracks:
            if not isinstance(track, MediaDropNewTrack):
                raise TypeError(
                    "new_tracks must contain MediaDropNewTrack values"
                )
            if track.track_id != self.request.track_id:
                raise ValueError(
                    "a created Track must be the insertion target Track"
                )


@dataclass(frozen=True, slots=True)
class OverwriteCommandPayload:
    record_time: Time
    request: PlacementRequest

    def __post_init__(self) -> None:
        if not isinstance(self.record_time, Time):
            raise TypeError("record_time must be a Time")
        if self.record_time < Time.zero():
            raise ValueError("record_time must be non-negative")
        if not isinstance(self.request, PlacementRequest):
            raise TypeError("request must be a PlacementRequest")


@dataclass(frozen=True, slots=True)
class PlaceCommandPayload:
    """Add one confirmed Asset range at an explicit Timeline time.

    The position and target Track come from one direct-manipulation drop; the
    magnetic flag packs the target tail using the shared drag insertion plan.
    Exact placement rejects overlaps; both modes reject locked targets in one
    atomic edit. The frozen request owns the placed Clip's components.
    """

    at: Time
    request: PlacementRequest
    new_tracks: tuple[MediaDropNewTrack, ...] = ()
    magnetic: bool = False
    #: Assets admitted by this same transaction before the Clip is placed.
    #: ``AUD-UC-002`` recorded media uses this so one content transaction owns
    #: the Asset, the Track it needs and the Clip, and a rejection leaves none
    #: of them behind. Direct-manipulation drops never carry Assets here.
    assets: tuple[Asset, ...] = ()
    #: Optional history entry name; recorded media reports its own intent.
    name: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.magnetic, bool):
            raise TypeError("magnetic must be a bool")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if self.at < Time.zero():
            raise ValueError("at must be non-negative")
        if not isinstance(self.request, PlacementRequest):
            raise TypeError("request must be a PlacementRequest")
        if not isinstance(self.new_tracks, tuple):
            raise TypeError("new_tracks must be a tuple")
        for track in self.new_tracks:
            if not isinstance(track, MediaDropNewTrack):
                raise TypeError(
                    "new_tracks must contain MediaDropNewTrack values"
                )
            if track.track_id != self.request.track_id:
                raise ValueError(
                    "a created Track must be the placement target Track"
                )
        if not isinstance(self.assets, tuple):
            raise TypeError("assets must be a tuple")
        if any(type(asset) is not Asset for asset in self.assets):
            raise TypeError("assets must contain exact Asset values")
        asset_ids = tuple(asset.id for asset in self.assets)
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("assets must contain unique Asset IDs")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")


def place_payload_from_drop_plan(
    plan: MediaDropPlan, *, magnetic: bool = False,
) -> PlaceCommandPayload:
    """Translate one resolved Media Panel drop plan into the Router payload."""

    if not isinstance(plan, MediaDropPlan):
        raise TypeError("plan must be a MediaDropPlan")
    return PlaceCommandPayload(
        at=plan.at,
        request=plan.request,
        new_tracks=plan.new_tracks,
        magnetic=magnetic,
    )


@dataclass(frozen=True, slots=True)
class MediaImportConfirmation:
    """Immutable, Qt-free review result accepted by the Project Router."""

    assets: tuple[Asset, ...]
    transaction_id: EntityId

    def __post_init__(self) -> None:
        if not isinstance(self.assets, tuple) or not self.assets:
            raise TypeError("assets must be a non-empty tuple")
        if any(type(asset) is not Asset for asset in self.assets):
            raise TypeError("assets must contain exact Asset values")
        asset_ids = tuple(asset.id for asset in self.assets)
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("assets must contain unique Asset IDs")
        _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class MediaRelinkConfirmation:
    """Immutable owner evidence accepted for one strict Relink attempt."""

    check: MediaRelinkCheck
    transaction_id: EntityId

    def __post_init__(self) -> None:
        if not isinstance(self.check, MediaRelinkCheck):
            raise TypeError("check must be a MediaRelinkCheck")
        if not self.check.accepted:
            raise ValueError("check must be accepted before confirmation")
        _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class MediaReplaceConfirmation:
    """Immutable owner evidence accepted for one strict Replace attempt."""

    check: MediaReplaceCheck
    transaction_id: EntityId

    def __post_init__(self) -> None:
        if not isinstance(self.check, MediaReplaceCheck):
            raise TypeError("check must be a MediaReplaceCheck")
        if not self.check.accepted:
            raise ValueError("check must be accepted before confirmation")
        _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class MediaStreamReselectConfirmation:
    """Immutable owner evidence accepted for one Stream Reselect attempt."""

    check: MediaStreamReselectCheck
    transaction_id: EntityId

    def __post_init__(self) -> None:
        if not isinstance(self.check, MediaStreamReselectCheck):
            raise TypeError("check must be a MediaStreamReselectCheck")
        if not self.check.accepted:
            raise ValueError("check must be accepted before confirmation")
        _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class MediaRemoveAssetConfirmation:
    """Immutable confirmation that a user confirmed one Asset removal.

    The reference projection shown to the user is re-evaluated against the
    current Project when the command is dispatched, so the confirmation only
    carries the exact Asset identity and one single-use transaction identity.
    """

    asset_id: EntityId
    transaction_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.asset_id, "asset_id")
        _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class MediaCreateBinCommandPayload:
    """One explicit Media Bin creation under an optional parent bin."""

    bin_id: EntityId
    name: str
    parent_id: EntityId | None = None

    def __post_init__(self) -> None:
        _identity(self.bin_id, "bin_id")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if self.parent_id is not None:
            _identity(self.parent_id, "parent_id")


@dataclass(frozen=True, slots=True)
class MediaRenameBinCommandPayload:
    """One explicit Media Bin rename."""

    bin_id: EntityId
    name: str

    def __post_init__(self) -> None:
        _identity(self.bin_id, "bin_id")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")


@dataclass(frozen=True, slots=True)
class MediaDeleteBinCommandPayload:
    """Confirmation that the user accepted one bin deletion with its impact.

    The impact shown to the user is re-evaluated against the complete current
    Project at dispatch, so the payload only carries the exact bin identity and
    one single-use transaction identity.
    """

    bin_id: EntityId
    transaction_id: EntityId

    def __post_init__(self) -> None:
        _identity(self.bin_id, "bin_id")
        _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class MediaMoveAssetsCommandPayload:
    """One atomic batch move of selected Assets into a bin (``None`` = none)."""

    asset_ids: tuple[EntityId, ...]
    bin_id: EntityId | None = None
    transaction_id: EntityId | None = None

    def __post_init__(self) -> None:
        asset_ids = tuple(self.asset_ids)
        if not asset_ids:
            raise ValueError("asset_ids must be a non-empty tuple")
        for value in asset_ids:
            _identity(value, "asset_ids")
        if len(set(asset_ids)) != len(asset_ids):
            raise ValueError("asset_ids must be unique")
        object.__setattr__(self, "asset_ids", asset_ids)
        if self.bin_id is not None:
            _identity(self.bin_id, "bin_id")
        if self.transaction_id is not None:
            _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class MediaSetAssetMetadataCommandPayload:
    """Replace one Asset's low-risk user overrides (``None`` clears them)."""

    asset_id: EntityId
    user_metadata: AssetUserMetadata | None = None
    transaction_id: EntityId | None = None

    def __post_init__(self) -> None:
        _identity(self.asset_id, "asset_id")
        if self.user_metadata is not None and not isinstance(
            self.user_metadata, AssetUserMetadata
        ):
            raise TypeError(
                "user_metadata must be an AssetUserMetadata or None"
            )
        if self.transaction_id is not None:
            _identity(self.transaction_id, "transaction_id")


@dataclass(frozen=True, slots=True)
class CommandDialogCancelledPayload:
    dialog_id: EntityId
    dialog_kind: CommandDialogKind

    def __post_init__(self) -> None:
        _identity(self.dialog_id, "dialog_id")
        if not isinstance(self.dialog_kind, CommandDialogKind):
            raise TypeError("dialog_kind must be a CommandDialogKind")


@dataclass(frozen=True, slots=True)
class WorkspaceCommandInvocation:
    invocation_id: EntityId
    command_id: CommandId
    expected_workspace_revision: int
    target: WorkspaceCommandTarget | None = None
    payload: object = None

    def __post_init__(self) -> None:
        _identity(self.invocation_id, "invocation_id")
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        _revision(self.expected_workspace_revision, "expected_workspace_revision")
        if self.target is not None and not isinstance(
            self.target, WorkspaceCommandTarget
        ):
            raise TypeError("target must be a WorkspaceCommandTarget or None")
        allowed = _COMMAND_REGISTRY[self.command_id].initial_payload_types
        if (
            self.command_id is not CommandId.EDIT_APPLY_PROGRAM_SETTINGS
            and not _matches_payload(self.payload, allowed)
        ):
            raise TypeError("payload does not match the command initial payload family")


@dataclass(frozen=True, slots=True)
class WorkspaceCommandOrigin:
    invocation_id: EntityId
    workspace_id: EntityId
    command_id: CommandId
    scope: WorkspaceCommandScope
    captured_workspace_revision: int
    target: WorkspaceCommandTarget | None
    purpose: str

    def __post_init__(self) -> None:
        _identity(self.invocation_id, "invocation_id")
        _identity(self.workspace_id, "workspace_id")
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if not isinstance(self.scope, WorkspaceCommandScope):
            raise TypeError("scope must be a WorkspaceCommandScope")
        _revision(self.captured_workspace_revision, "captured_workspace_revision")
        if self.target is not None and not isinstance(
            self.target, WorkspaceCommandTarget
        ):
            raise TypeError("target must be a WorkspaceCommandTarget or None")
        _identity(self.purpose, "purpose")
        if self.scope is WorkspaceCommandScope.APPLICATION_GLOBAL and self.target is not None:
            raise ValueError("application-global origin cannot carry a target")
        # A target-scoped invocation that is rejected because no current tab exists
        # still needs an immutable, typed origin.  Successful target dispatches are
        # required to carry a target by the Router's preflight gate.


@dataclass(frozen=True, slots=True)
class _WorkspaceDiagnosticCorrelation:
    origin: WorkspaceCommandOrigin
    workspace_revision: int
    command_revision: int
    target: WorkspaceCommandTarget | None
    project_id: str | None
    operation_id: str | None = None
    continuation_id: str | None = None
    effect_id: str | None = None
    effect_kind: str | None = None


class _WorkspaceDiagnosticsObserver(Protocol):
    def _observe_workspace_projection_degraded(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        origin: str,
        operation_id: str,
        workspace_id: str,
        workspace_revision: int,
        command: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        command_revision: int,
        exception: BaseException,
    ) -> bool: ...

    def _observe_workspace_operation_failure(
        self,
        *,
        source: str,
        category: str,
        owner: str,
        code: str,
        reason: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        invocation_id: str,
        operation_id: str | None,
        workspace_id: str,
        workspace_revision: int,
        command: str,
        continuation_id: str | None,
        tab_id: str | None,
        tab_revision: int | None,
        session_id: str | None,
        session_revision: int | None,
        runtime_id: str | None,
        runtime_revision: int | None,
        runtime_generation: int | None,
        project_id: str | None,
        project_revision: int | None,
        command_revision: int,
    ) -> bool: ...

    def _observe_workspace_caught_exception(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        invocation_id: str,
        operation_id: str | None,
        workspace_id: str,
        workspace_revision: int,
        command: str,
        continuation_id: str | None,
        effect_id: str | None,
        effect_kind: str | None,
        tab_id: str | None,
        tab_revision: int | None,
        session_id: str | None,
        session_revision: int | None,
        runtime_id: str | None,
        runtime_revision: int | None,
        runtime_generation: int | None,
        project_id: str | None,
        project_revision: int | None,
        command_revision: int,
        exception: BaseException,
    ) -> bool: ...


@dataclass(frozen=True, slots=True)
class WorkspaceCommandContinuation:
    token: EntityId
    kind: str
    origin: WorkspaceCommandOrigin
    payload_family: str
    dialog_id: EntityId | None = None
    dialog_kind: CommandDialogKind | None = None

    def __post_init__(self) -> None:
        _identity(self.token, "token")
        _identity(self.kind, "kind")
        if not isinstance(self.origin, WorkspaceCommandOrigin):
            raise TypeError("origin must be a WorkspaceCommandOrigin")
        _identity(self.payload_family, "payload_family")
        if (self.dialog_id is None) != (self.dialog_kind is None):
            raise ValueError("dialog_id and dialog_kind must coexist")
        if self.dialog_id is not None:
            _identity(self.dialog_id, "dialog_id")
            if not isinstance(self.dialog_kind, CommandDialogKind):
                raise TypeError("dialog_kind must be a CommandDialogKind")


@dataclass(frozen=True, slots=True)
class CommandOwnerError:
    owner: str
    code: str
    message: str
    phase: str | None = None
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if self.owner not in {
            "workspace",
            "project_session",
            "project_format",
            "project_storage",
            "editing",
            "preview",
            "export",
            "shell_effect",
        }:
            raise ValueError("owner is outside the command owner closed set")
        _identity(self.code, "code")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be non-empty")
        if self.phase is not None:
            _identity(self.phase, "phase")
        _details(self.details)


@dataclass(frozen=True, slots=True)
class CommandDialogRequest:
    dialog_id: EntityId
    dialog_kind: CommandDialogKind
    origin: WorkspaceCommandOrigin
    suggested_path: Path | None = None
    lifecycle_result: WorkspaceLifecycleResult | None = None

    def __post_init__(self) -> None:
        _identity(self.dialog_id, "dialog_id")
        if not isinstance(self.dialog_kind, CommandDialogKind):
            raise TypeError("dialog_kind must be a CommandDialogKind")
        if not isinstance(self.origin, WorkspaceCommandOrigin):
            raise TypeError("origin must be a WorkspaceCommandOrigin")
        if self.suggested_path is not None:
            _normalized_absolute_path(self.suggested_path, "suggested_path")
        if self.dialog_kind is CommandDialogKind.WORKSPACE_LIFECYCLE:
            if (
                self.lifecycle_result is None
                or self.lifecycle_result.status is not WorkspaceLifecycleResultStatus.PENDING
                or self.suggested_path is not None
            ):
                raise ValueError("Workspace lifecycle dialog requires its pending result")
        elif self.lifecycle_result is not None:
            raise ValueError("target dialog cannot carry a lifecycle result")
        if self.dialog_kind is not CommandDialogKind.WORKSPACE_LIFECYCLE and (
            _TARGET_DIALOG_KINDS.get(self.origin.command_id) is not self.dialog_kind
        ):
            raise ValueError("dialog kind does not match origin command")


@dataclass(frozen=True, slots=True)
class CommandShellEffect:
    effect_id: EntityId
    kind: CommandShellEffectKind
    origin: WorkspaceCommandOrigin
    target_visible: bool | None = None
    output_path: Path | None = None

    def __post_init__(self) -> None:
        _identity(self.effect_id, "effect_id")
        if not isinstance(self.kind, CommandShellEffectKind):
            raise TypeError("kind must be a CommandShellEffectKind")
        if not isinstance(self.origin, WorkspaceCommandOrigin):
            raise TypeError("origin must be a WorkspaceCommandOrigin")
        panel = self.kind is CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE
        if panel:
            _strict_bool(self.target_visible, "target_visible")
            if (
                self.origin.target is None
                or self.output_path is not None
            ):
                raise ValueError("panel effect requires only an exact target visibility")
        elif self.kind is CommandShellEffectKind.OPEN_OUTPUT:
            if (
                self.origin.target is None
                or self.target_visible is not None
            ):
                raise ValueError("Open Output requires an exact target and path")
            _normalized_absolute_path(self.output_path, "output_path")
        elif self.kind is CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT:
            if self.origin.target is None:
                raise ValueError(
                    "Timeline viewport effect requires an exact target"
                )
            if self.target_visible is not None or self.output_path is not None:
                raise ValueError(
                    "Timeline viewport effect cannot carry other target fields"
                )
        elif (
            self.target_visible is not None
            or self.output_path is not None
        ):
            raise ValueError("global shell effect cannot carry target fields")
        if _EFFECT_KINDS.get(self.origin.command_id) is not self.kind:
            raise ValueError("effect kind does not match origin command")


@dataclass(frozen=True, slots=True)
class WorkspaceCommandPending:
    kind: WorkspaceCommandPendingKind
    operation_id: EntityId | None = None
    job_id: EntityId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, WorkspaceCommandPendingKind):
            raise TypeError("kind must be a WorkspaceCommandPendingKind")
        if self.kind is WorkspaceCommandPendingKind.EXPORT_JOB:
            if self.operation_id is not None or self.job_id is None:
                raise ValueError("EXPORT_JOB requires only job_id")
            _identity(self.job_id, "job_id")
        else:
            if self.operation_id is None or self.job_id is not None:
                raise ValueError("lifecycle pending requires only operation_id")
            _identity(self.operation_id, "operation_id")


class WorkspaceCommandRejectionCode(str, Enum):
    CURRENT_TAB_REQUIRED = "workspace_current_tab_required"
    TARGET_NOT_ACCEPTING = "workspace_command_target_not_accepting"
    TARGET_STALE = "workspace_command_target_stale"
    TARGET_FORBIDDEN = "workspace_command_target_forbidden"
    POLICY_BLOCKED = "workspace_command_policy_blocked"


class WorkspaceContinuationRejectionCode(str, Enum):
    UNKNOWN = "workspace_continuation_unknown"
    CONSUMED = "workspace_continuation_consumed"
    CROSS_TAB = "workspace_continuation_cross_tab"
    CROSS_PURPOSE = "workspace_continuation_cross_purpose"
    CROSS_COMMAND = "workspace_continuation_cross_command"
    PAYLOAD_INVALID = "workspace_continuation_payload_invalid"
    ORIGIN_STALE = "workspace_continuation_origin_stale"
    ORIGIN_CLOSED = "workspace_continuation_origin_closed"
    MISMATCH = "workspace_continuation_mismatch"


@dataclass(frozen=True, slots=True)
class WorkspaceCommandRejection:
    code: WorkspaceCommandRejectionCode
    command_id: CommandId
    origin: WorkspaceCommandOrigin
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, WorkspaceCommandRejectionCode):
            raise TypeError("code must be a WorkspaceCommandRejectionCode")
        _rejection(self.command_id, self.origin, self.details)


@dataclass(frozen=True, slots=True)
class WorkspaceContinuationRejection:
    code: WorkspaceContinuationRejectionCode
    command_id: CommandId
    origin: WorkspaceCommandOrigin
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, WorkspaceContinuationRejectionCode):
            raise TypeError("code must be a WorkspaceContinuationRejectionCode")
        _rejection(self.command_id, self.origin, self.details)


@dataclass(frozen=True, slots=True)
class WorkspaceCommandResult:
    status: CommandResultStatus
    command_id: CommandId
    origin: WorkspaceCommandOrigin
    workspace_snapshot: WorkspaceCommandStateSnapshot
    target_snapshot: CommandStateSnapshot | None = None
    lifecycle_result: WorkspaceLifecycleResult | None = None
    project_edit_result: ProjectEditResult | None = None
    pending: WorkspaceCommandPending | None = None
    dialog_request: CommandDialogRequest | None = None
    shell_effect: CommandShellEffect | None = None
    continuation: WorkspaceCommandContinuation | None = None
    operation_error: WorkspaceOperationError | None = None
    command_rejection: WorkspaceCommandRejection | None = None
    continuation_rejection: WorkspaceContinuationRejection | None = None
    owner_error: CommandOwnerError | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, CommandResultStatus):
            raise TypeError("status must be a CommandResultStatus")
        if self.command_id is not self.origin.command_id:
            raise ValueError("command_id must match immutable origin")
        if not isinstance(self.workspace_snapshot, WorkspaceCommandStateSnapshot):
            raise TypeError("workspace_snapshot must be a WorkspaceCommandStateSnapshot")
        if self.target_snapshot is not None:
            target = self.origin.target
            if target is None or not _snapshot_matches_target(self.target_snapshot, target):
                raise ValueError("target_snapshot must match the exact origin")
        _validate_command_result(self)


InitialPayload: TypeAlias = object
ResumePayload: TypeAlias = (
    NewWorkspaceProjectRequest
    | OpenWorkspaceProjectRequest
    | SaveWorkspaceProjectAsRequest
    | ExportStartCommandPayload
    | CommandDialogCancelledPayload
    | ContinueWorkspaceLifecycleRequest
)


class _ExplicitTargetPolicy(str, Enum):
    FORBIDDEN = "forbidden"
    CAPTURE_CURRENT_OR_EXACT = "capture_current_or_exact"
    EXACT_LOCAL = "exact_local"


class _Availability(str, Enum):
    PRODUCT = "product"
    FEATURE_UNAVAILABLE = "feature_unavailable"


class _RepeatPolicy(str, Enum):
    IGNORE_AUTOREPEAT = "ignore_autorepeat"
    BOUNDED_LATEST_WINS = "bounded_latest_wins"


class _LongTaskGate(str, Enum):
    WORKSPACE_MUTATION_OPEN = "workspace_mutation_open"
    TARGET_COMMAND_ACCEPTING = "target_command_accepting"
    TARGET_PERSISTENT_MUTATION_OPEN = "target_persistent_mutation_open"
    GLOBAL_EXPORT_SLOT_FREE = "global_export_slot_free"


@dataclass(frozen=True, slots=True)
class _WorkspaceCommandDefinition:
    command_id: CommandId
    scope: WorkspaceCommandScope
    focus_requirement: FocusScope | None
    explicit_target_policy: _ExplicitTargetPolicy
    initial_payload_family: str
    resume_payload_family: str
    initial_payload_types: tuple[type, ...]
    resume_payload_types: tuple[type, ...]
    handler_family: str
    required_gates: frozenset[_LongTaskGate]
    availability: _Availability
    state_fact_family: str
    lifecycle_policy_family: str
    repeat_policy: _RepeatPolicy
    result_family: str


def _matches_payload(payload: object, types: tuple[type, ...]) -> bool:
    return any(type(payload) is payload_type for payload_type in types)


def _payload_family(types: tuple[type, ...]) -> str:
    return " | ".join(payload_type.__name__ for payload_type in types) or "never"


def _definition(
    command_id: CommandId,
    scope: WorkspaceCommandScope,
    focus: FocusScope | None,
    target_policy: _ExplicitTargetPolicy,
    initial: tuple[type, ...],
    resume: tuple[type, ...],
    handler: str,
    gates: tuple[_LongTaskGate, ...],
    availability: _Availability,
    facts: str,
    lifecycle: str,
    result: str,
    *,
    repeat: _RepeatPolicy = _RepeatPolicy.IGNORE_AUTOREPEAT,
) -> _WorkspaceCommandDefinition:
    return _WorkspaceCommandDefinition(
        command_id,
        scope,
        focus,
        target_policy,
        _payload_family(initial),
        _payload_family(resume),
        initial,
        resume,
        handler,
        frozenset(gates),
        availability,
        facts,
        lifecycle,
        repeat,
        result,
    )


_G = WorkspaceCommandScope.APPLICATION_GLOBAL
_C = WorkspaceCommandScope.CURRENT_TAB
_F = WorkspaceCommandScope.FOCUS_LOCAL
_FORBIDDEN = _ExplicitTargetPolicy.FORBIDDEN
_CAPTURE = _ExplicitTargetPolicy.CAPTURE_CURRENT_OR_EXACT
_LOCAL = _ExplicitTargetPolicy.EXACT_LOCAL
_PRODUCT = _Availability.PRODUCT
_HIDDEN = _Availability.FEATURE_UNAVAILABLE
_W = _LongTaskGate.WORKSPACE_MUTATION_OPEN
_T = _LongTaskGate.TARGET_COMMAND_ACCEPTING
_P = _LongTaskGate.TARGET_PERSISTENT_MUTATION_OPEN
_SLOT = _LongTaskGate.GLOBAL_EXPORT_SLOT_FREE
_NONE = (type(None),)
_NO_RESUME: tuple[type, ...] = ()


_COMMAND_DEFINITIONS = (
    _definition(CommandId.DOCUMENT_NEW, _G, None, _FORBIDDEN, _NONE, (NewWorkspaceProjectRequest, CommandDialogCancelledPayload), "workspace.new_project", (_W,), _PRODUCT, "workspace", "new_open_recent", "dialog_lifecycle"),
    _definition(CommandId.DOCUMENT_OPEN, _G, None, _FORBIDDEN, _NONE, (OpenWorkspaceProjectRequest, CommandDialogCancelledPayload, ContinueWorkspaceLifecycleRequest), "workspace.open_project", (_W,), _PRODUCT, "workspace", "new_open_recent", "dialog_lifecycle"),
    _definition(CommandId.DOCUMENT_OPEN_RECENT, _G, None, _FORBIDDEN, (OpenRecentProjectRequest,), (ContinueWorkspaceLifecycleRequest,), "workspace.open_recent", (_W,), _HIDDEN, "recent", "new_open_recent", "lifecycle"),
    _definition(CommandId.DOCUMENT_CLOSE, _C, None, _CAPTURE, (CloseProjectTabRequest,), (ContinueWorkspaceLifecycleRequest,), "workspace.close_tab", (_T,), _PRODUCT, "target_lifecycle", "close", "lifecycle"),
    _definition(CommandId.DOCUMENT_SAVE, _C, None, _CAPTURE, (SaveWorkspaceProjectRequest,), _NO_RESUME, "workspace.save_project", (_T, _P), _PRODUCT, "dirty", "save", "lifecycle"),
    _definition(CommandId.DOCUMENT_SAVE_AS, _C, None, _CAPTURE, _NONE, (SaveWorkspaceProjectAsRequest, CommandDialogCancelledPayload), "workspace.save_project_as", (_T, _P), _PRODUCT, "target", "save", "dialog_lifecycle"),
    _definition(CommandId.MEDIA_IMPORT, _C, None, _CAPTURE, (MediaImportConfirmation,), _NO_RESUME, "editing.import_media", (_T, _P), _PRODUCT, "media_import", "edit", "project_edit"),
    _definition(
        CommandId.MEDIA_RELINK,
        _C,
        None,
        _CAPTURE,
        (MediaRelinkConfirmation,),
        _NO_RESUME,
        "editing.relink_media",
        (_T, _P),
        _PRODUCT,
        "media_relink",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_REPLACE,
        _C,
        None,
        _LOCAL,
        (MediaReplaceConfirmation,),
        _NO_RESUME,
        "editing.replace_media",
        (_T, _P),
        _PRODUCT,
        "media_replace",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_RESELECT_STREAMS,
        _C,
        None,
        _CAPTURE,
        (MediaStreamReselectConfirmation,),
        _NO_RESUME,
        "editing.reselect_streams",
        (_T, _P),
        _PRODUCT,
        "media_reselect",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_REMOVE_ASSET,
        _C,
        None,
        _CAPTURE,
        (MediaRemoveAssetConfirmation,),
        _NO_RESUME,
        "editing.remove_media_asset",
        (_T, _P),
        _PRODUCT,
        "media_remove_asset",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_CREATE_BIN,
        _C,
        None,
        _CAPTURE,
        (MediaCreateBinCommandPayload,),
        _NO_RESUME,
        "editing.create_media_bin",
        (_T, _P),
        _PRODUCT,
        "media_bins",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_RENAME_BIN,
        _C,
        None,
        _CAPTURE,
        (MediaRenameBinCommandPayload,),
        _NO_RESUME,
        "editing.rename_media_bin",
        (_T, _P),
        _PRODUCT,
        "media_bins",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_DELETE_BIN,
        _C,
        None,
        _CAPTURE,
        (MediaDeleteBinCommandPayload,),
        _NO_RESUME,
        "editing.delete_media_bin",
        (_T, _P),
        _PRODUCT,
        "media_bins",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_MOVE_ASSETS,
        _C,
        None,
        _CAPTURE,
        (MediaMoveAssetsCommandPayload,),
        _NO_RESUME,
        "editing.move_media_assets",
        (_T, _P),
        _PRODUCT,
        "media_bins",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.MEDIA_SET_ASSET_METADATA,
        _C,
        None,
        _CAPTURE,
        (MediaSetAssetMetadataCommandPayload,),
        _NO_RESUME,
        "editing.set_asset_metadata",
        (_T, _P),
        _PRODUCT,
        "media_metadata",
        "edit",
        "project_edit",
    ),
    _definition(CommandId.APPLICATION_EXIT, _G, None, _FORBIDDEN, (ExitWorkspaceRequest,), (ContinueWorkspaceLifecycleRequest,), "workspace.exit_workspace", (_W,), _PRODUCT, "workspace", "exit", "lifecycle_effect"),
    _definition(CommandId.EDIT_UNDO, _C, None, _CAPTURE, _NONE, _NO_RESUME, "editing.undo", (_T, _P), _PRODUCT, "history_undo", "edit", "project_edit"),
    _definition(CommandId.EDIT_REDO, _C, None, _CAPTURE, _NONE, _NO_RESUME, "editing.redo", (_T, _P), _PRODUCT, "history_redo", "edit", "project_edit"),
    _definition(CommandId.EDIT_SPLIT, _F, FocusScope.TIMELINE, _LOCAL, _NONE, _NO_RESUME, "editing.split", (_T, _P), _PRODUCT, "timeline_split", "edit", "project_edit"),
    _definition(CommandId.EDIT_DELETE, _F, FocusScope.TIMELINE, _LOCAL, _NONE, _NO_RESUME, "editing.delete", (_T, _P), _PRODUCT, "timeline_delete", "edit", "project_edit"),
    _definition(CommandId.EDIT_DETACH, _F, FocusScope.TIMELINE, _LOCAL, (DetachClipCommandPayload,), _NO_RESUME, "editing.detach", (_T, _P), _PRODUCT, "timeline_detach", "edit", "project_edit"),
    _definition(
        CommandId.EDIT_RENAME_TRACK,
        _C,
        None,
        _LOCAL,
        (RenameTrackCommandPayload,),
        _NO_RESUME,
        "editing.rename_track",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REORDER_TRACK,
        _C,
        None,
        _LOCAL,
        (ReorderTrackCommandPayload,),
        _NO_RESUME,
        "editing.reorder_track",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_ADD_TRACK,
        _C,
        None,
        _LOCAL,
        (AddTrackCommandPayload,),
        _NO_RESUME,
        "editing.add_track",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REMOVE_TRACK,
        _C,
        None,
        _LOCAL,
        (RemoveTrackCommandPayload,),
        _NO_RESUME,
        "editing.remove_track",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_TRACK_LOCK,
        _C,
        None,
        _LOCAL,
        (SetTrackLockCommandPayload,),
        _NO_RESUME,
        "editing.set_track_locked",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_TRACK_SYNC_LOCK,
        _C,
        None,
        _LOCAL,
        (SetTrackSyncLockCommandPayload,),
        _NO_RESUME,
        "editing.set_track_sync_locked",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_TRACK_MUTE,
        _C,
        None,
        _LOCAL,
        (SetTrackMuteCommandPayload,),
        _NO_RESUME,
        "editing.set_track_mute",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_TRACK_SOLO,
        _C,
        None,
        _LOCAL,
        (SetTrackSoloCommandPayload,),
        _NO_RESUME,
        "editing.set_track_solo",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_MUTE,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        (SetClipMuteCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_mute",
        (_T, _P),
        _PRODUCT,
        "timeline_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_AUDIO_MIX, _C, None, _LOCAL,
        (SetAudioMixCommandPayload,), _NO_RESUME, "editing.set_audio_mix",
        (_T, _P), _PRODUCT, "audio_mix", "edit", "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_AUDIO_EFFECTS, _C, None, _LOCAL,
        (SetAudioElementEffectsCommandPayload,), _NO_RESUME,
        "editing.set_audio_effects",
        (_T, _P), _PRODUCT, "audio_mix", "edit", "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_PROGRAM_AUDIO_LIMITER, _C, None, _LOCAL,
        (SetProgramAudioLimiterCommandPayload,), _NO_RESUME,
        "editing.set_program_audio_limiter",
        (_T, _P), _PRODUCT, "audio_mix", "edit", "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_TRANSFORM,
        _C,
        None,
        _LOCAL,
        (SetClipTransformCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_transform",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIPS_TRANSFORM,
        _C,
        None,
        _LOCAL,
        (SetClipsTransformCommandPayload,),
        _NO_RESUME,
        "editing.set_clips_transform",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_OPACITY,
        _C,
        None,
        _LOCAL,
        (SetClipOpacityCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_opacity",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_MIRROR,
        _C,
        None,
        _LOCAL,
        (SetClipMirrorCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_mirror",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_BLEND_MODE,
        _C,
        None,
        _LOCAL,
        (SetClipBlendModeCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_blend_mode",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_COLOR,
        _C,
        None,
        _LOCAL,
        (SetClipColorCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_color",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_LUT,
        _C,
        None,
        _LOCAL,
        (SetClipLutCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_lut",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_VIDEO_COLOR_INTERPRETATION,
        _C,
        None,
        _LOCAL,
        (SetVideoColorInterpretationCommandPayload,),
        _NO_RESUME,
        "editing.set_video_color_interpretation",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REMOVE_VIDEO_COLOR_INTERPRETATION,
        _C,
        None,
        _LOCAL,
        (RemoveVideoColorInterpretationCommandPayload,),
        _NO_RESUME,
        "editing.remove_video_color_interpretation",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_ADD_CLIP_KEYFRAME,
        _C,
        None,
        _LOCAL,
        (AddClipKeyframeCommandPayload,),
        _NO_RESUME,
        "editing.add_clip_keyframe",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_UPDATE_CLIP_KEYFRAME,
        _C,
        None,
        _LOCAL,
        (UpdateClipKeyframeCommandPayload,),
        _NO_RESUME,
        "editing.update_clip_keyframe",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_MOVE_CLIP_KEYFRAME,
        _C,
        None,
        _LOCAL,
        (MoveClipKeyframeCommandPayload,),
        _NO_RESUME,
        "editing.move_clip_keyframe",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_KEYFRAME_INTERPOLATION,
        _C,
        None,
        _LOCAL,
        (SetClipKeyframeInterpolationCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_keyframe_interpolation",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REMOVE_CLIP_KEYFRAME,
        _C,
        None,
        _LOCAL,
        (RemoveClipKeyframeCommandPayload,),
        _NO_RESUME,
        "editing.remove_clip_keyframe",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_RESET_CLIP_COMPOSITING,
        _C,
        None,
        _LOCAL,
        (ResetClipCompositingCommandPayload,),
        _NO_RESUME,
        "editing.reset_clip_compositing",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_ADD_CLIP_EFFECT,
        _C,
        None,
        _LOCAL,
        (AddClipEffectCommandPayload,),
        _NO_RESUME,
        "editing.add_clip_effect",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_EFFECT_PARAMS,
        _C,
        None,
        _LOCAL,
        (SetClipEffectParamsCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_effect_params",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_EFFECT_RANGE,
        _C,
        None,
        _LOCAL,
        (SetClipEffectRangeCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_effect_range",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_EFFECT_ENABLED,
        _C,
        None,
        _LOCAL,
        (SetClipEffectEnabledCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_effect_enabled",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_MOVE_CLIP_EFFECT,
        _C,
        None,
        _LOCAL,
        (MoveClipEffectCommandPayload,),
        _NO_RESUME,
        "editing.move_clip_effect",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_EFFECT_MASK,
        _C,
        None,
        _LOCAL,
        (SetClipEffectMaskCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_effect_mask",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REMOVE_CLIP_EFFECT_MASK,
        _C,
        None,
        _LOCAL,
        (RemoveClipEffectMaskCommandPayload,),
        _NO_RESUME,
        "editing.remove_clip_effect_mask",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_RESET_CLIP_EFFECT_MASK,
        _C,
        None,
        _LOCAL,
        (ResetClipEffectMaskCommandPayload,),
        _NO_RESUME,
        "editing.reset_clip_effect_mask",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_RESET_CLIP_EFFECT,
        _C,
        None,
        _LOCAL,
        (ResetClipEffectCommandPayload,),
        _NO_RESUME,
        "editing.reset_clip_effect",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REMOVE_CLIP_EFFECT,
        _C,
        None,
        _LOCAL,
        (RemoveClipEffectCommandPayload,),
        _NO_RESUME,
        "editing.remove_clip_effect",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_ADD_TRANSITION,
        _C,
        None,
        _LOCAL,
        (AddTimelineTransitionCommandPayload,),
        _NO_RESUME,
        "editing.add_transition",
        (_T, _P),
        _PRODUCT,
        "transition",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_UPDATE_TRANSITION,
        _C,
        None,
        _LOCAL,
        (UpdateTimelineTransitionCommandPayload,),
        _NO_RESUME,
        "editing.update_transition",
        (_T, _P),
        _PRODUCT,
        "transition",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_DELETE_TRANSITION,
        _C,
        None,
        _LOCAL,
        (DeleteTimelineTransitionCommandPayload,),
        _NO_RESUME,
        "editing.delete_transition",
        (_T, _P),
        _PRODUCT,
        "transition",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_MAIN_TRACK,
        _C,
        None,
        _LOCAL,
        (SetMainMediaTrackCommandPayload,),
        _NO_RESUME,
        "editing.set_main_track",
        (_T, _P),
        _PRODUCT,
        "timeline_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_ADD_MARKER,
        _C,
        None,
        _LOCAL,
        (AddMarkerCommandPayload,),
        _NO_RESUME,
        "editing.add_marker",
        (_T, _P),
        _PRODUCT,
        "sequence_marker",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_MOVE_MARKER,
        _C,
        None,
        _LOCAL,
        (MoveMarkerCommandPayload,),
        _NO_RESUME,
        "editing.move_marker",
        (_T, _P),
        _PRODUCT,
        "sequence_marker",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_RENAME_MARKER,
        _C,
        None,
        _LOCAL,
        (RenameMarkerCommandPayload,),
        _NO_RESUME,
        "editing.rename_marker",
        (_T, _P),
        _PRODUCT,
        "sequence_marker",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_RECOLOR_MARKER,
        _C,
        None,
        _LOCAL,
        (RecolorMarkerCommandPayload,),
        _NO_RESUME,
        "editing.recolor_marker",
        (_T, _P),
        _PRODUCT,
        "sequence_marker",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_DELETE_MARKER,
        _C,
        None,
        _LOCAL,
        (DeleteMarkerCommandPayload,),
        _NO_RESUME,
        "editing.delete_marker",
        (_T, _P),
        _PRODUCT,
        "sequence_marker",
        "edit",
        "project_edit",
    ),
    _definition(CommandId.EDIT_APPLY_PROGRAM_SETTINGS, _C, None, _LOCAL, (ProgramSettings,), _NO_RESUME, "editing.replace_program_settings", (_T, _P), _PRODUCT, "program_settings_apply", "edit", "project_edit"),
    _definition(
        CommandId.EDIT_APPEND,
        _C,
        None,
        _LOCAL,
        (AppendCommandPayload,),
        _NO_RESUME,
        "editing.append",
        (_T, _P),
        _PRODUCT,
        "timeline_append",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_INSERT,
        _C,
        None,
        _LOCAL,
        (InsertCommandPayload,),
        _NO_RESUME,
        "editing.insert",
        (_T, _P),
        _PRODUCT,
        "timeline_insert",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_OVERWRITE,
        _C,
        None,
        _LOCAL,
        (OverwriteCommandPayload,),
        _NO_RESUME,
        "editing.overwrite",
        (_T, _P),
        _PRODUCT,
        "timeline_overwrite",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_PLACE,
        _C,
        None,
        _LOCAL,
        (PlaceCommandPayload,),
        _NO_RESUME,
        "editing.place",
        (_T, _P),
        _PRODUCT,
        "timeline_place",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        _NONE,
        _NO_RESUME,
        "shell.timeline_viewport",
        (_T,),
        _PRODUCT,
        "viewport",
        "view",
        "effect",
    ),
    _definition(
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        _NONE,
        _NO_RESUME,
        "shell.timeline_viewport",
        (_T,),
        _PRODUCT,
        "viewport",
        "view",
        "effect",
    ),
    _definition(CommandId.VIEW_TIMELINE_ZOOM_RESET, _F, FocusScope.TIMELINE, _LOCAL, _NONE, _NO_RESUME, "shell.timeline_zoom", (_T,), _HIDDEN, "zoom", "view", "effect"),
    _definition(
        CommandId.VIEW_TIMELINE_FIT_SEQUENCE,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        _NONE,
        _NO_RESUME,
        "shell.timeline_viewport",
        (_T,),
        _PRODUCT,
        "viewport",
        "view",
        "effect",
    ),
    _definition(
        CommandId.VIEW_TIMELINE_FIT_SELECTION,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        _NONE,
        _NO_RESUME,
        "shell.timeline_viewport",
        (_T,),
        _PRODUCT,
        "viewport",
        "view",
        "effect",
    ),
    _definition(CommandId.VIEW_THEME_LIGHT, _G, None, _FORBIDDEN, _NONE, _NO_RESUME, "shell.theme_light", (), _PRODUCT, "theme_light", "theme_about", "effect"),
    _definition(CommandId.VIEW_THEME_DARK, _G, None, _FORBIDDEN, _NONE, _NO_RESUME, "shell.theme_dark", (), _PRODUCT, "theme_dark", "theme_about", "effect"),
    _definition(CommandId.PLAYBACK_TOGGLE, _F, FocusScope.PREVIEW, _LOCAL, _NONE, _NO_RESUME, "preview.toggle", (_T,), _PRODUCT, "preview_toggle", "view", "preview"),
    _definition(CommandId.PLAYBACK_BEGIN, _F, FocusScope.PREVIEW, _LOCAL, _NONE, _NO_RESUME, "preview.begin", (_T,), _PRODUCT, "preview", "view", "preview"),
    _definition(CommandId.PLAYBACK_PREVIOUS_FRAME, _F, FocusScope.PREVIEW, _LOCAL, _NONE, _NO_RESUME, "preview.previous_frame", (_T,), _HIDDEN, "preview", "view", "preview", repeat=_RepeatPolicy.BOUNDED_LATEST_WINS),
    _definition(CommandId.PLAYBACK_NEXT_FRAME, _F, FocusScope.PREVIEW, _LOCAL, _NONE, _NO_RESUME, "preview.next_frame", (_T,), _HIDDEN, "preview", "view", "preview", repeat=_RepeatPolicy.BOUNDED_LATEST_WINS),
    _definition(CommandId.PLAYBACK_RETRY, _F, FocusScope.PREVIEW, _LOCAL, _NONE, _NO_RESUME, "preview.retry", (_T,), _PRODUCT, "preview_retry", "view", "preview"),
    _definition(CommandId.EXPORT_OPEN_PANEL, _C, None, _CAPTURE, _NONE, _NO_RESUME, "shell.export_panel", (_T,), _PRODUCT, "export_panel", "view", "effect"),
    _definition(CommandId.EXPORT_START, _C, None, _LOCAL, _NONE, (ExportStartCommandPayload, CommandDialogCancelledPayload), "export.start", (_T, _SLOT), _PRODUCT, "export_start", "export_start_retry", "dialog_export"),
    _definition(CommandId.EXPORT_CANCEL, _C, None, _LOCAL, _NONE, _NO_RESUME, "export.cancel", (_T,), _PRODUCT, "export_cancel", "export_cancel", "export"),
    _definition(CommandId.EXPORT_RETRY, _C, None, _LOCAL, (type(None), ExportStartCommandPayload), _NO_RESUME, "export.retry", (_T, _SLOT), _PRODUCT, "export_retry", "export_start_retry", "export"),
    _definition(CommandId.EXPORT_OPEN_OUTPUT, _C, None, _LOCAL, _NONE, _NO_RESUME, "shell.open_output", (_T,), _PRODUCT, "export_output", "view", "effect"),
    _definition(CommandId.HELP_ABOUT, _G, None, _FORBIDDEN, _NONE, _NO_RESUME, "shell.about", (), _PRODUCT, "workspace", "theme_about", "effect"),
    _definition(CommandId.APPLICATION_SHOW_DIAGNOSTICS, _G, None, _FORBIDDEN, _NONE, _NO_RESUME, "shell.diagnostics", (), _PRODUCT, "workspace", "theme_about", "effect"),
    _definition(CommandId.APPLICATION_SHOW_RECOVERY, _G, None, _FORBIDDEN, _NONE, _NO_RESUME, "shell.recovery", (), _PRODUCT, "workspace", "theme_about", "effect"),
    _definition(CommandId.APPLICATION_RECOVER_CANDIDATE, _G, None, _FORBIDDEN, (RestoreRecoveredProjectRequest,), _NO_RESUME, "workspace.restore_recovered_project", (_W,), _PRODUCT, "workspace", "new_open_recent", "lifecycle"),
    _definition(CommandId.EDIT_ADD_CAPTION_TRACK, _C, None, _LOCAL, (AddCaptionTrackCommandPayload,), _NO_RESUME, "editing.add_caption_track", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_REMOVE_CAPTION_TRACK, _C, None, _LOCAL, (RemoveCaptionTrackCommandPayload,), _NO_RESUME, "editing.remove_caption_track", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_SET_MAIN_CAPTION_TRACK, _C, None, _LOCAL, (SetMainCaptionTrackCommandPayload,), _NO_RESUME, "editing.set_main_caption_track", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_SET_CAPTION_LANGUAGE, _C, None, _LOCAL, (SetCaptionLanguageCommandPayload,), _NO_RESUME, "editing.set_caption_language", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_SET_CAPTION_STYLE, _C, None, _LOCAL, (SetCaptionStyleCommandPayload,), _NO_RESUME, "editing.set_caption_style", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_REPLACE_CAPTION_FONT, _C, None, _LOCAL, (ReplaceCaptionFontCommandPayload,), _NO_RESUME, "editing.replace_caption_font", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_ADD_CAPTION_CUE, _C, None, _LOCAL, (AddCaptionCueCommandPayload,), _NO_RESUME, "editing.add_caption_cue", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_SET_CAPTION_CUE, _C, None, _LOCAL, (SetCaptionCueCommandPayload,), _NO_RESUME, "editing.set_caption_cue", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_REMOVE_CAPTION_CUES, _C, None, _LOCAL, (RemoveCaptionCuesCommandPayload,), _NO_RESUME, "editing.remove_caption_cues", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_SPLIT_CAPTION_CUE, _C, None, _LOCAL, (SplitCaptionCueCommandPayload,), _NO_RESUME, "editing.split_caption_cue", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(CommandId.EDIT_MERGE_CAPTION_CUES, _C, None, _LOCAL, (MergeCaptionCuesCommandPayload,), _NO_RESUME, "editing.merge_caption_cues", (_T, _P), _PRODUCT, "caption", "edit", "project_edit"),
    _definition(
        CommandId.EDIT_IMPORT_ANIMATION_RESOURCE,
        _C,
        None,
        _LOCAL,
        (ImportAnimationResourceCommandPayload,),
        _NO_RESUME,
        "editing.import_animation_resource",
        (_T, _P),
        _PRODUCT,
        "animation_resource",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REMOVE_ANIMATION_RESOURCE,
        _C,
        None,
        _LOCAL,
        (RemoveAnimationResourceCommandPayload,),
        _NO_RESUME,
        "editing.remove_animation_resource",
        (_T, _P),
        _PRODUCT,
        "animation_resource",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_ADD_GRAPHICS_TRACK,
        _C,
        None,
        _LOCAL,
        (AddGraphicsTrackCommandPayload,),
        _NO_RESUME,
        "editing.add_graphics_track",
        (_T, _P),
        _PRODUCT,
        "graphics_track",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_ADD_GRAPHICS_OBJECT,
        _C,
        None,
        _LOCAL,
        (AddGraphicsObjectCommandPayload,),
        _NO_RESUME,
        "editing.add_graphics_object",
        (_T, _P),
        _PRODUCT,
        "graphics_object",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_GRAPHICS_OBJECT,
        _C,
        None,
        _LOCAL,
        (SetGraphicsObjectCommandPayload,),
        _NO_RESUME,
        "editing.set_graphics_object",
        (_T, _P),
        _PRODUCT,
        "graphics_object",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_GRAPHICS_FADE,
        _C,
        None,
        _LOCAL,
        (SetGraphicsFadeCommandPayload,),
        _NO_RESUME,
        "editing.set_graphics_fade",
        (_T, _P),
        _PRODUCT,
        "graphics_fade",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_GRAPHICS_TEXT_ANIMATION,
        _C,
        None,
        _LOCAL,
        (SetGraphicsTextAnimationCommandPayload,),
        _NO_RESUME,
        "editing.set_graphics_text_animation",
        (_T, _P),
        _PRODUCT,
        "graphics_text_animation",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_MOVE_GRAPHICS_OBJECT,
        _C,
        None,
        _LOCAL,
        (MoveGraphicsObjectCommandPayload,),
        _NO_RESUME,
        "editing.move_graphics_object",
        (_T, _P),
        _PRODUCT,
        "graphics_object",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_TRIM_GRAPHICS_OBJECT,
        _C,
        None,
        _LOCAL,
        (TrimGraphicsObjectCommandPayload,),
        _NO_RESUME,
        "editing.trim_graphics_object",
        (_T, _P),
        _PRODUCT,
        "graphics_object",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SPLIT_GRAPHICS_OBJECT,
        _C,
        None,
        _LOCAL,
        (SplitGraphicsObjectCommandPayload,),
        _NO_RESUME,
        "editing.split_graphics_object",
        (_T, _P),
        _PRODUCT,
        "graphics_object",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_DUPLICATE_GRAPHICS_OBJECT,
        _C,
        None,
        _LOCAL,
        (DuplicateGraphicsObjectCommandPayload,),
        _NO_RESUME,
        "editing.duplicate_graphics_object",
        (_T, _P),
        _PRODUCT,
        "graphics_object",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_REMOVE_GRAPHICS_OBJECTS,
        _C,
        None,
        _LOCAL,
        (RemoveGraphicsObjectsCommandPayload,),
        _NO_RESUME,
        "editing.remove_graphics_objects",
        (_T, _P),
        _PRODUCT,
        "graphics_object",
        "edit",
        "project_edit",
    ),
    _definition(CommandId.CAPTION_IMPORT_COMMIT, _C, None, _LOCAL, (CaptionImportCommandPayload,), _NO_RESUME, "editing.import_caption", (_T, _P), _PRODUCT, "caption_import", "edit", "project_edit"),
    _definition(CommandId.EXPORT_CAPTION_SIDECAR, _C, None, _LOCAL, (CaptionSidecarCommandPayload,), _NO_RESUME, "export.caption_sidecar", (_T,), _PRODUCT, "caption_sidecar", "view", "effect"),
    _definition(
        CommandId.EDIT_COPY,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        _NONE,
        _NO_RESUME,
        "editing.copy_clips",
        (_T,),
        _PRODUCT,
        "timeline_copy",
        "edit",
        "clipboard",
    ),
    _definition(
        CommandId.EDIT_PASTE,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        (type(None), PasteClipsCommandPayload),
        _NO_RESUME,
        "editing.paste_clips",
        (_T, _P),
        _PRODUCT,
        "timeline_paste",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_DUPLICATE,
        _F,
        FocusScope.TIMELINE,
        _LOCAL,
        (type(None), PasteClipsCommandPayload),
        _NO_RESUME,
        "editing.duplicate_clips",
        (_T, _P),
        _PRODUCT,
        "timeline_duplicate",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_APPLY_CLIP_ANIMATION_PRESET,
        _C,
        None,
        _LOCAL,
        (ApplyClipAnimationPresetCommandPayload,),
        _NO_RESUME,
        "editing.add_clip_keyframes",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_AUDIO_FADE,
        _C,
        None,
        _LOCAL,
        (SetClipAudioFadeCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_audio_fade",
        (_T, _P),
        _PRODUCT,
        "audio_mix",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_CLIP_SPEED,
        _C,
        None,
        _LOCAL,
        (SetClipSpeedCommandPayload,),
        _NO_RESUME,
        "editing.set_clip_speed",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_CREATE_FREEZE_FRAME,
        _C,
        None,
        _LOCAL,
        (CreateFreezeFrameCommandPayload,),
        _NO_RESUME,
        "editing.create_freeze_frame",
        (_T, _P),
        _PRODUCT,
        "preview_clip",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_SET_SEQUENCE_COVER,
        _C,
        None,
        _LOCAL,
        (SetSequenceCoverFrameCommandPayload,),
        _NO_RESUME,
        "editing.set_sequence_cover",
        (_T, _P),
        _PRODUCT,
        "sequence_cover",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_CLEAR_SEQUENCE_COVER,
        _C,
        None,
        _LOCAL,
        (ClearSequenceCoverFrameCommandPayload,),
        _NO_RESUME,
        "editing.clear_sequence_cover",
        (_T, _P),
        _PRODUCT,
        "sequence_cover",
        "edit",
        "project_edit",
    ),
    _definition(
        CommandId.EDIT_APPLY_AI_CANDIDATE,
        _C,
        None,
        _LOCAL,
        (ApplyAiCandidateCommandPayload, ApplyAiIncrementalCandidatePayload),
        _NO_RESUME,
        "editing.apply_ai_candidate",
        (_T, _P),
        _PRODUCT,
        "ai_candidate",
        "edit",
        "project_edit",
    ),
)

_COMMAND_REGISTRY = MappingProxyType(
    {item.command_id: item for item in _COMMAND_DEFINITIONS}
)
if (
    tuple(_COMMAND_REGISTRY) != tuple(CommandId)
    or len(_COMMAND_REGISTRY) != len(CommandId)
    or any(key is not value.command_id for key, value in _COMMAND_REGISTRY.items())
):
    raise RuntimeError("Workspace command registry is incomplete or unordered")

_CAPTION_TRACK_COMMANDS = frozenset(
    {
        CommandId.EDIT_ADD_CAPTION_TRACK,
        CommandId.EDIT_REMOVE_CAPTION_TRACK,
        CommandId.EDIT_SET_MAIN_CAPTION_TRACK,
        CommandId.EDIT_SET_CAPTION_LANGUAGE,
        CommandId.EDIT_SET_CAPTION_STYLE,
        CommandId.EDIT_REPLACE_CAPTION_FONT,
    }
)
_ANIMATION_COMMANDS = frozenset(
    {
        CommandId.EDIT_IMPORT_ANIMATION_RESOURCE,
        CommandId.EDIT_REMOVE_ANIMATION_RESOURCE,
    }
)
_GRAPHICS_TRACK_COMMANDS = frozenset(
    {
        CommandId.EDIT_ADD_GRAPHICS_TRACK,
    }
)
_GRAPHICS_OBJECT_COMMANDS = frozenset(
    {
        CommandId.EDIT_ADD_GRAPHICS_OBJECT,
        CommandId.EDIT_SET_GRAPHICS_OBJECT,
        CommandId.EDIT_SET_GRAPHICS_FADE,
        CommandId.EDIT_SET_GRAPHICS_TEXT_ANIMATION,
        CommandId.EDIT_MOVE_GRAPHICS_OBJECT,
        CommandId.EDIT_TRIM_GRAPHICS_OBJECT,
        CommandId.EDIT_SPLIT_GRAPHICS_OBJECT,
        CommandId.EDIT_DUPLICATE_GRAPHICS_OBJECT,
        CommandId.EDIT_REMOVE_GRAPHICS_OBJECTS,
    }
)
_CAPTION_CUE_COMMANDS = frozenset(
    {
        CommandId.EDIT_ADD_CAPTION_CUE,
        CommandId.EDIT_SET_CAPTION_CUE,
        CommandId.EDIT_REMOVE_CAPTION_CUES,
        CommandId.EDIT_SPLIT_CAPTION_CUE,
        CommandId.EDIT_MERGE_CAPTION_CUES,
    }
)


@dataclass(frozen=True, slots=True)
class _TabProjection:
    snapshot: CommandStateSnapshot
    session: ProjectSessionObservation
    interaction: CommandInteractionContext
    preview: PreviewCommandObservation | None
    export: ExportCommandObservation | None
    playhead: Time


@dataclass(frozen=True, slots=True)
class _TimelineDragCorrelation:
    drag_id: EntityId
    target: WorkspaceCommandTarget
    editing_version: ProjectEditVersion
    primary_clip_id: EntityId
    selected_clip_ids: tuple[EntityId, ...]
    magnetic_enabled: bool = False
    main_media_track_id: EntityId | None = None
    magnetic_track_ids: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class _PublishedTabProjection:
    semantic_key: tuple[object, ...]
    command_revision: int
    projection: _TabProjection
    # The exact inputs the published projection was derived from. A later
    # publication re-reads these, so comparing them rejects a projection whose
    # command states could no longer be reproduced without rebuilding the
    # matrix (see ``confirm_timeline_viewport_projection``).
    interaction: _InteractionRecord
    preview: PreviewCommandObservation | None
    export: ExportCommandObservation | None
    modal_active: bool


@dataclass(frozen=True, slots=True)
class _InteractionRecord:
    context: CommandInteractionContext
    playhead: Time


class _ContinuationState(str, Enum):
    AVAILABLE = "available"
    IN_FLIGHT = "in_flight"
    CONSUMED = "consumed"
    RETIRED = "retired"
    QUARANTINED = "quarantined"


@dataclass(slots=True)
class _PendingContinuation:
    wrapper: WorkspaceCommandContinuation
    state: _ContinuationState
    positive_types: tuple[type, ...]
    inner: LifecycleContinuation | None = None
    operation_id: EntityId | None = None
    side_return_in_flight: bool = False
    side_return_attempted: bool = False


@dataclass(frozen=True, slots=True)
class _EffectIssuance:
    origin: WorkspaceCommandOrigin
    effect: CommandShellEffect
    workspace_snapshot: WorkspaceCommandStateSnapshot
    target_snapshot: CommandStateSnapshot | None


class _WorkspaceCommandProjectionOwner:
    """Application-lifetime owner of per-tab and Workspace command projection."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace
        self._lock = RLock()
        self._interactions: dict[EntityId, _InteractionRecord] = {}
        self._clip_copies: dict[EntityId, ClipCopyCapture] = {}
        self._previews: dict[EntityId, PreviewCommandObservation] = {}
        self._exports: dict[EntityId, ExportCommandObservation] = {}
        self._published_tabs: dict[EntityId, _PublishedTabProjection] = {}
        self._workspace_key: tuple[object, ...] | None = None
        self._workspace_command_revision = 0
        self._workspace_published = False
        self._modal_active = False
        self._theme_light_active = True

    def snapshot(self) -> WorkspaceCommandStateSnapshot:
        with self._lock:
            state, projections = self._coherent_workspace()
            current = next((tab for tab in state.tabs if tab.is_current), None)
            current_projection = (
                None if current is None else projections.get(current.tab_id)
            )
            target = (
                None
                if current_projection is None
                else _target_from_snapshot(current_projection.snapshot)
            )
            states: list[CommandState] = []
            for command_id in CommandId:
                definition = _COMMAND_REGISTRY[command_id]
                if definition.scope is WorkspaceCommandScope.APPLICATION_GLOBAL:
                    states.append(self._global_state(command_id, state))
                elif current_projection is None:
                    reason = _workspace_reason(state.status)
                    if reason is None:
                        reason = (
                            CommandReasonCode.MODAL_ACTIVE
                            if self._modal_active
                            else CommandReasonCode.CURRENT_TAB_REQUIRED
                        )
                    states.append(
                        _disabled_state(
                            command_id,
                            definition.scope,
                            reason,
                            checked=_default_checked(command_id),
                        )
                    )
                else:
                    states.append(current_projection.snapshot.state_for(command_id))
            key = (
                state.workspace_id,
                state.status,
                state.current_tab_id,
                state.export_slot,
                self._modal_active,
                self._theme_light_active,
                None
                if current_projection is None
                else (
                    current_projection.snapshot.tab_id,
                    current_projection.snapshot.command_revision,
                    current_projection.snapshot.runtime_generation,
                ),
                tuple(states),
            )
            if self._workspace_published and key != self._workspace_key:
                self._workspace_command_revision += 1
            elif not self._workspace_published:
                self._workspace_published = True
            self._workspace_key = key
            return WorkspaceCommandStateSnapshot(
                state.workspace_id,
                state.workspace_revision,
                self._workspace_command_revision,
                target,
                tuple(states),
            )

    def snapshot_for(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> CommandStateSnapshot | None:
        with self._lock:
            state, projections = self._coherent_workspace()
            tab = next((item for item in state.tabs if item.tab_id == tab_id), None)
            if (
                tab is None
                or tab.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
            ):
                return None
            projection = projections.get(tab_id)
            return None if projection is None else projection.snapshot

    def live_selection(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> SelectionSummary | None:
        """Return one live tab's selection without rebuilding command states.

        A committed Project edit only needs the exact ``SelectionSummary`` that
        is still published for the tab; recomputing the whole command matrix for
        that read would evaluate every command twice per edit. Identity checks
        stay the same as :meth:`snapshot_for`, so a retired or replaced tab never
        answers with another tab's selection.
        """

        with self._lock:
            state = self._workspace.observe()
            self._drop_retired({tab.tab_id for tab in state.tabs})
            tab = next((item for item in state.tabs if item.tab_id == tab_id), None)
            if (
                tab is None
                or tab.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
            ):
                return None
            record = self._interactions.get(tab_id)
            return None if record is None else record.context.selection

    def tab_projection(self, target: WorkspaceCommandTarget) -> _TabProjection | None:
        with self._lock:
            state, projections = self._coherent_workspace()
            tab = next((item for item in state.tabs if item.tab_id == target.tab_id), None)
            if tab is None:
                return None
            projection = projections.get(tab.tab_id)
            if projection is None or not _snapshot_matches_expected_target(
                projection.snapshot, target
            ):
                return None
            return projection

    def accept_timeline_viewport_proposal(
        self,
        proposal: object,
        *,
        require_focus: bool,
    ) -> tuple[WorkspaceCommandTarget, _TabProjection] | None:
        """Accept one private viewport proposal from one coherent read.

        A Timeline viewport proposal (a ``TE-REQ-039A`` follow pan step, a
        manual scroll or a zoom) only moves the presentation offset: it
        changes no Project, selection, playhead or interaction state. Validating
        it nevertheless needed the current command target, the projection that
        carries the gates and a re-derived target for the caller, and each of
        those three consumers used to perform its own coherent read of an
        unchanged command state - so one pan step evaluated the whole command
        matrix three times (and a follow pan does that eight times).

        This entry point derives the target and the projection of the same
        instant from the one read every other projection consumer performs, and
        evaluates the exact same current-tab, session, focus, modal, IME and
        drag gates against it. Nothing is cached or reused across calls: the
        next proposal performs its own read and sees whatever changed since, so
        a stale, retired or blocked proposal still returns ``None`` with zero
        side effects.
        """

        _validate_timeline_viewport_proposal(proposal)
        with self._lock:
            state, projections = self._coherent_workspace()
            current_id = state.current_tab_id
            projection = (
                None if current_id is None else projections.get(current_id)
            )
            if projection is None:
                return None
            target = _target_from_snapshot(projection.snapshot)
            if not _viewport_proposal_matches_target(proposal, target):
                return None
            tab = next(
                (item for item in state.tabs if item.tab_id == target.tab_id),
                None,
            )
            if (
                state.status is not WorkspaceStatus.ACTIVE
                or tab is None
                or tab.status is not ProjectTabStatus.READY
                or (
                    projection.session.state.status
                    is not ProjectSessionStatus.READY
                )
            ):
                return None
            interaction = projection.interaction
            if (
                interaction.modal_active
                or interaction.ime_composing
                or interaction.timeline_drag_active
                or interaction.focus_scope is FocusScope.TEXT_INPUT
                or (
                    require_focus
                    and interaction.focus_scope is not FocusScope.TIMELINE
                )
            ):
                return None
            return target, projection

    def confirm_timeline_viewport_projection(
        self,
        target: WorkspaceCommandTarget,
        projection: _TabProjection,
    ) -> WorkspaceState | None:
        """Re-check one accepted viewport proposal right before publishing.

        The acceptance derives the target and the projection from one coherent
        read, and the caller then publishes the viewport from that projection.
        The two steps must not depend on "nothing can happen in the same
        synchronous call" to avoid stale work: if an edit, a tab switch or
        close, a session or runtime replacement, an interaction, focus or
        selection change, an application-level modal, a Preview/Export
        observation or any other publication of the same tab happens between
        them, the accepted projection no longer describes the current command
        state and the proposal must publish nothing at all.

        This proves freshness without a second command matrix: the published
        projection records the inputs it was derived from, so comparing those
        inputs and the live tab revisions under the owner lock is enough, and
        the only Project read is one plain ``Workspace.observe()`` - no
        ``ProjectSession.observe``, no ``_publish_tab``. A rejected call has no
        side effect; the next proposal performs its own coherent read again.

        Returns the workspace state the projection was confirmed against, so
        the caller publishes against the same instant it validated. Returns
        ``None`` for anything stale, replaced or no longer current.
        """

        with self._lock:
            tab_id = target.tab_id
            published = self._published_tabs.get(tab_id)
            if (
                published is None
                or published.projection is not projection
                or (
                    published.command_revision
                    != target.expected_command_revision
                )
                or published.interaction is not self._interactions.get(tab_id)
                or published.preview is not self._previews.get(tab_id)
                or published.export is not self._exports.get(tab_id)
                or published.modal_active != self._modal_active
            ):
                return None
            state = self._workspace.observe()
            tab = next(
                (item for item in state.tabs if item.tab_id == tab_id),
                None,
            )
            if (
                state.status is not WorkspaceStatus.ACTIVE
                or state.current_tab_id != tab_id
                or tab is None
                or tab.status is not ProjectTabStatus.READY
                or tab.session_id != target.session_id
                or tab.runtime_id != target.runtime_id
                or tab.runtime_generation != target.runtime_generation
                or tab.tab_revision != target.expected_tab_revision
                or tab.session_revision != target.expected_session_revision
                or tab.project_revision != target.expected_project_revision
                or tab.runtime_revision != target.expected_runtime_revision
            ):
                return None
            return state

    def tab_target_and_projection(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> tuple[WorkspaceCommandTarget, _TabProjection] | None:
        """Return one live tab's exact command target and projection.

        The target is a field of the projected snapshot, so a caller that
        needs both must otherwise read the coherent workspace twice: once to
        build the target and once to fetch the projection it names. A display
        rate path (the Program playhead) pays that twice per frame and throws
        the first read away. This entry point derives both from a single
        coherent read, so an advancing playhead publishes one projection
        state per accepted frame instead of three identical ones.

        Returns ``None`` for a tab that is no longer live or that does not
        match the requested identity; no partial target is ever returned.
        """

        with self._lock:
            state, projections = self._coherent_workspace()
            tab = next(
                (item for item in state.tabs if item.tab_id == tab_id), None
            )
            if (
                tab is None
                or tab.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
            ):
                return None
            projection = projections.get(tab_id)
            if projection is None:
                return None
            return _target_from_snapshot(projection.snapshot), projection

    def advance_playhead_and_projection(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        playhead: Time,
    ) -> tuple[WorkspaceCommandTarget, _TabProjection, bool] | None:
        """Advance one live tab's playhead and return the projection it names.

        One accepted Program position is one command-state instant: the
        playhead advance, the command target, the Timeline envelope, the
        canvas selection and the Clip overlay all describe that instant, so
        they must all come from one coherent read. Reading a projection first
        to learn the current playhead and reading another one after the
        advance evaluated the whole command matrix twice per accepted frame,
        threw the first result away, and observed every tab's Project twice
        more than any consumer needed.

        Whether the position advanced comes from this owner's interaction
        record, which is already the single playhead authority of the command
        projection; deciding that needs no Project observation. The one
        coherent read below is the same read every other projection consumer
        performs, so the returned projection is the published state of exactly
        the requested position instead of a second, separately derived one.

        Returns ``None`` for a tab that is not live with the requested
        identity, in which case no playhead is advanced. The third element
        reports whether this call advanced the playhead: a caller that only
        publishes a changed instant must not publish when it did not.
        """

        if not isinstance(playhead, Time):
            raise TypeError("playhead must be a Time")
        with self._lock:
            advanced = self._advance_playhead_record(
                tab_id=tab_id,
                session_id=session_id,
                runtime_id=runtime_id,
                runtime_generation=runtime_generation,
                playhead=playhead,
            )
            if advanced is None:
                return None
            state, projections = self._coherent_workspace()
            tab = next(
                (item for item in state.tabs if item.tab_id == tab_id), None
            )
            if (
                tab is None
                or tab.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
            ):
                return None
            projection = projections.get(tab_id)
            if projection is None:
                return None
            return _target_from_snapshot(projection.snapshot), projection, advanced

    def _advance_playhead_record(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        playhead: Time,
    ) -> bool | None:
        """Advance one live tab's interaction playhead without a Project read.

        This is the same live-tab gate and the same playhead-only update a
        ``update_interaction(playhead=...)`` call performs, with one
        difference that keeps a display-rate path from reading twice: it is
        given the position the caller already accepted, so it can apply the
        advance directly instead of re-reading the projection to compare. The
        interaction revision still advances exactly once per changed position
        and never for a repeated one, so every existing freshness rule
        (gestures, frozen correlations, command availability) is unchanged.

        Returns ``None`` when the tab is not live with the requested identity,
        ``False`` when the playhead already named this position, and ``True``
        when this call advanced it.
        """

        state = self._workspace.observe()
        self._drop_retired({tab.tab_id for tab in state.tabs})
        tab = next((item for item in state.tabs if item.tab_id == tab_id), None)
        if (
            tab is None
            or tab.session_id != session_id
            or tab.runtime_id != runtime_id
            or tab.runtime_generation != runtime_generation
        ):
            return None
        record = self._ensure_interaction(state, tab)
        if record.playhead == playhead:
            return False
        runtime_revision = self._workspace._advance_runtime_revision(
            tab_id=record.context.tab_id,
            session_id=record.context.session_id,
            runtime_id=record.context.runtime_id,
            runtime_generation=record.context.runtime_generation,
            expected_runtime_revision=record.context.runtime_revision,
        )
        self._interactions[tab_id] = _InteractionRecord(
            replace(
                record.context,
                runtime_revision=runtime_revision,
                theme_light_active=self._theme_light_active,
            ),
            playhead,
        )
        return True

    def capture_timeline_drag(
        self,
        *,
        target: WorkspaceCommandTarget,
        drag_id: EntityId,
    ) -> _TimelineDragCorrelation | None:
        with self._lock:
            state, projections = self._coherent_workspace()
            tab = next((item for item in state.tabs if item.tab_id == target.tab_id), None)
            projection = projections.get(target.tab_id)
            if (
                state.status is not WorkspaceStatus.ACTIVE
                or state.current_tab_id != target.tab_id
                or tab is None
                or tab.status is not ProjectTabStatus.READY
                or projection is None
                or not _snapshot_matches_expected_target(projection.snapshot, target)
                or projection.session.state.status is not ProjectSessionStatus.READY
                or projection.interaction.focus_scope is not FocusScope.TIMELINE
                or projection.interaction.modal_active
                or projection.interaction.ime_composing
                or not projection.interaction.timeline_drag_active
                or projection.interaction.selection.primary_clip_id is None
            ):
                return None
            return _TimelineDragCorrelation(
                drag_id,
                target,
                projection.session.editing.version,
                projection.interaction.selection.primary_clip_id,
                projection.interaction.selection.selected_clip_ids,
                projection.interaction.magnetic_enabled,
                (
                    None
                    if projection.session.project is None
                    else _main_track_id(projection.session.project)
                ),
                projection.interaction.magnetic_track_ids,
            )

    def execute_timeline_drag(
        self,
        *,
        correlation: _TimelineDragCorrelation,
        clip_id: EntityId,
        callback: Callable[[], object],
    ) -> tuple[bool, object | None]:
        """Apply the final focus/selection/Project and Workspace gate atomically."""

        with self._lock:
            state, projections = self._coherent_workspace()
            target = correlation.target
            tab = next((item for item in state.tabs if item.tab_id == target.tab_id), None)
            projection = projections.get(target.tab_id)
            if (
                state.status is not WorkspaceStatus.ACTIVE
                or state.current_tab_id != target.tab_id
                or tab is None
                or tab.status is not ProjectTabStatus.READY
                or projection is None
                or projection.session.state.status is not ProjectSessionStatus.READY
                or projection.snapshot.runtime_generation != target.runtime_generation
                or projection.session.editing.version != correlation.editing_version
                or projection.interaction.focus_scope is not FocusScope.TIMELINE
                or projection.interaction.focus_epoch != target.focus_epoch
                or projection.interaction.selection.selection_correlation
                != target.selection_correlation
                or projection.interaction.selection.primary_clip_id
                != correlation.primary_clip_id
                or clip_id != correlation.primary_clip_id
                or projection.interaction.modal_active
                or projection.interaction.ime_composing
                or not projection.interaction.timeline_drag_active
            ):
                return False, None
            return self._workspace._execute_current_ready_tab(
                tab_id=target.tab_id,
                session_id=target.session_id,
                runtime_id=target.runtime_id,
                runtime_generation=target.runtime_generation,
                callback=callback,
            )

    def store_clip_copy(
        self,
        *,
        target: WorkspaceCommandTarget,
        capture: ClipCopyCapture,
    ) -> None:
        """Publish one tab's frozen copy cache (session state, no mutation)."""

        if not isinstance(target, WorkspaceCommandTarget):
            raise TypeError("target must be a WorkspaceCommandTarget")
        if not isinstance(capture, ClipCopyCapture):
            raise TypeError("capture must be a ClipCopyCapture")
        if capture.session_id != target.session_id:
            raise ValueError("copy capture must come from the exact target session")
        with self._lock:
            self._coherent_workspace()
            record = self._interactions.get(target.tab_id)
            if record is None or not _context_matches_target(record.context, target):
                raise ValueError("copy target is stale")
            self._clip_copies[target.tab_id] = capture

    def clip_copy(self, tab_id: EntityId) -> ClipCopyCapture | None:
        """Read one tab's copy cache; it is never shared across tabs."""

        with self._lock:
            return self._clip_copies.get(tab_id)

    def update_interaction(
        self,
        *,
        target: WorkspaceCommandTarget,
        focus_scope: FocusScope | None = None,
        modal_active: bool | None = None,
        ime_composing: bool | None = None,
        timeline_drag_active: bool | None = None,
        selected_clip_ids: tuple[EntityId, ...] | None = None,
        primary_clip_id: EntityId | None = None,
        playhead: Time | None = None,
        export_panel_visible: bool | None = None,
        magnetic_enabled: bool | None = None,
        magnetic_track_ids: frozenset[str] | None = None,
        target_media_track_ids: tuple[str, ...] | None = None,
    ) -> CommandInteractionContext:
        if not isinstance(target, WorkspaceCommandTarget):
            raise TypeError("target must be a WorkspaceCommandTarget")
        with self._lock:
            record = self._refresh_tab_interaction(target)
            if record is None or not _context_matches_target(record.context, target):
                raise ValueError("interaction target is stale")
            old = record.context
            next_focus = old.focus_scope if focus_scope is None else focus_scope
            if not isinstance(next_focus, FocusScope):
                raise TypeError("focus_scope must be a FocusScope")
            next_modal = old.modal_active if modal_active is None else modal_active
            next_ime = old.ime_composing if ime_composing is None else ime_composing
            next_drag = (
                old.timeline_drag_active
                if timeline_drag_active is None
                else timeline_drag_active
            )
            for value, name in (
                (next_modal, "modal_active"),
                (next_ime, "ime_composing"),
                (next_drag, "timeline_drag_active"),
            ):
                _strict_bool(value, name)
            if next_ime and next_focus is not FocusScope.TEXT_INPUT:
                raise ValueError("IME composition requires TEXT_INPUT focus")
            focus_changed = (
                next_focus,
                next_modal,
                next_ime,
                next_drag,
            ) != (
                old.focus_scope,
                old.modal_active,
                old.ime_composing,
                old.timeline_drag_active,
            )
            selection = old.selection
            selection_changed = False
            if selected_clip_ids is not None:
                if not isinstance(selected_clip_ids, tuple):
                    raise TypeError("selected_clip_ids must be a tuple")
                semantic = (selected_clip_ids, primary_clip_id)
                current_semantic = (
                    selection.selected_clip_ids,
                    selection.primary_clip_id,
                )
                selection_changed = semantic != current_semantic
                if selection_changed:
                    selection = SelectionSummary(
                        _new_id("selection"),
                        selected_clip_ids,
                        primary_clip_id,
                    )
            next_playhead = record.playhead if playhead is None else playhead
            if not isinstance(next_playhead, Time):
                raise TypeError("playhead must be a Time")
            next_export = (
                old.export_panel_visible
                if export_panel_visible is None
                else export_panel_visible
            )
            _strict_bool(next_export, "export_panel_visible")
            next_magnetic = (
                old.magnetic_enabled
                if magnetic_enabled is None
                else magnetic_enabled
            )
            _strict_bool(next_magnetic, "magnetic_enabled")
            next_magnetic_track_ids = (
                old.magnetic_track_ids
                if magnetic_track_ids is None
                else magnetic_track_ids
            )
            if not isinstance(next_magnetic_track_ids, frozenset) or any(
                not isinstance(track_id, str) or not track_id
                for track_id in next_magnetic_track_ids
            ):
                raise TypeError(
                    "magnetic_track_ids must be a frozenset of non-empty strings"
                )
            next_target_tracks = (
                old.target_media_track_ids
                if target_media_track_ids is None
                else target_media_track_ids
            )
            if not isinstance(next_target_tracks, tuple) or any(
                not isinstance(track_id, str) or not track_id
                for track_id in next_target_tracks
            ):
                raise TypeError(
                    "target_media_track_ids must be a tuple of non-empty strings"
                )
            if len(set(next_target_tracks)) != len(next_target_tracks):
                raise ValueError(
                    "target_media_track_ids must not repeat a Track"
                )
            runtime_changed = (
                selection_changed
                or next_playhead != record.playhead
                or next_export != old.export_panel_visible
                or next_target_tracks != old.target_media_track_ids
            )
            runtime_revision = old.runtime_revision
            if runtime_changed:
                runtime_revision = self._workspace._advance_runtime_revision(
                    tab_id=old.tab_id,
                    session_id=old.session_id,
                    runtime_id=old.runtime_id,
                    runtime_generation=old.runtime_generation,
                    expected_runtime_revision=old.runtime_revision,
                )
            context = CommandInteractionContext(
                old.workspace_id,
                old.tab_id,
                old.session_id,
                old.runtime_id,
                old.runtime_generation,
                runtime_revision,
                next_focus,
                old.focus_epoch + (1 if focus_changed else 0),
                next_modal,
                next_ime,
                next_drag,
                selection,
                next_export,
                self._theme_light_active,
                next_magnetic,
                next_magnetic_track_ids,
                next_target_tracks,
            )
            self._interactions[target.tab_id] = _InteractionRecord(
                context,
                next_playhead,
            )
            return context

    def update_application_interaction(
        self,
        *,
        modal_active: bool | None = None,
        theme_light_active: bool | None = None,
    ) -> None:
        with self._lock:
            if modal_active is not None:
                _strict_bool(modal_active, "modal_active")
                self._modal_active = modal_active
            if theme_light_active is not None:
                _strict_bool(theme_light_active, "theme_light_active")
                self._theme_light_active = theme_light_active

    def publish_preview(self, observation: PreviewCommandObservation | None) -> None:
        with self._lock:
            if observation is None:
                self._previews.clear()
                return
            self._previews[observation.tab_id] = observation

    def retire_preview(self, observation: PreviewCommandObservation) -> None:
        with self._lock:
            current = self._previews.get(observation.tab_id)
            if current is not None and (
                current.session_id == observation.session_id
                and current.runtime_id == observation.runtime_id
                and current.runtime_generation == observation.runtime_generation
            ):
                del self._previews[observation.tab_id]

    def publish_export(self, observation: ExportCommandObservation | None) -> None:
        with self._lock:
            if observation is None:
                self._exports.clear()
                return
            self._exports[observation.tab_id] = observation

    def retire_export(self, observation: ExportCommandObservation) -> None:
        with self._lock:
            current = self._exports.get(observation.tab_id)
            if current is not None and (
                current.session_id == observation.session_id
                and current.runtime_id == observation.runtime_id
                and current.runtime_generation == observation.runtime_generation
            ):
                del self._exports[observation.tab_id]

    def _coherent_workspace(
        self,
    ) -> tuple[WorkspaceState, dict[EntityId, _TabProjection]]:
        for _attempt in range(5):
            first = self._workspace.observe()
            live_ids = {tab.tab_id for tab in first.tabs}
            self._drop_retired(live_ids)
            candidates: list[
                tuple[
                    ProjectTabState,
                    ProjectSessionObservation,
                    _InteractionRecord,
                    PreviewCommandObservation | None,
                    ExportCommandObservation | None,
                ]
            ] = []
            coherent = True
            for tab in first.tabs:
                try:
                    session = self._workspace.get_project_session(
                        tab_id=tab.tab_id,
                        session_id=tab.session_id,
                    ).observe()
                except WorkspaceOperationError:
                    coherent = False
                    break
                if not _session_matches_tab(session, tab):
                    coherent = False
                    break
                interaction = self._ensure_interaction(first, tab)
                preview = self._previews.get(tab.tab_id)
                export = self._exports.get(tab.tab_id)
                if preview is not None and not _observation_matches_context(
                    preview, interaction.context
                ):
                    if (
                        first.status is not WorkspaceStatus.ACTIVE
                        or tab.status is not ProjectTabStatus.READY
                    ):
                        self._previews.pop(tab.tab_id, None)
                        preview = None
                    else:
                        raise RuntimeError(
                            "Preview command observation correlation mismatch"
                        )
                if export is not None and not _observation_matches_context(
                    export, interaction.context
                ):
                    if (
                        first.status is not WorkspaceStatus.ACTIVE
                        or tab.status is not ProjectTabStatus.READY
                    ):
                        self._exports.pop(tab.tab_id, None)
                        export = None
                    else:
                        raise RuntimeError(
                            "Export command observation correlation mismatch"
                        )
                candidates.append((tab, session, interaction, preview, export))
            second = self._workspace.observe()
            if coherent and _workspace_observation_key(first) == _workspace_observation_key(second):
                projections = {
                    tab.tab_id: self._publish_tab(
                        second, tab, session, interaction, preview, export
                    )
                    for tab, session, interaction, preview, export in candidates
                }
                return second, projections
        raise RuntimeError("Workspace command projection could not obtain a coherent read")

    def _ensure_interaction(
        self,
        state: WorkspaceState,
        tab: ProjectTabState,
    ) -> _InteractionRecord:
        record = self._interactions.get(tab.tab_id)
        if (
            record is not None
            and record.context.session_id == tab.session_id
            and record.context.runtime_id == tab.runtime_id
            and record.context.runtime_generation == tab.runtime_generation
            and record.context.runtime_revision == tab.runtime_revision
        ):
            return record
        # A new session identity in the same tab (New/Open) invalidates the
        # session-only copy cache together with the interaction record.
        self._clip_copies.pop(tab.tab_id, None)
        selection = SelectionSummary(_new_id("selection"), (), None)
        context = CommandInteractionContext(
            state.workspace_id,
            tab.tab_id,
            tab.session_id,
            tab.runtime_id,
            tab.runtime_generation,
            tab.runtime_revision,
            FocusScope.GLOBAL,
            0,
            False,
            False,
            False,
            selection,
            False,
            self._theme_light_active,
            True,
            frozenset(),
            (),
        )
        record = _InteractionRecord(context, Time.zero())
        self._interactions[tab.tab_id] = record
        return record

    def _publish_tab(
        self,
        workspace: WorkspaceState,
        tab: ProjectTabState,
        session: ProjectSessionObservation,
        interaction: _InteractionRecord,
        preview: PreviewCommandObservation | None,
        export: ExportCommandObservation | None,
    ) -> _TabProjection:
        states = tuple(
            self._target_state(
                command_id,
                workspace,
                tab,
                session,
                interaction.context,
                interaction.playhead,
                preview,
                export,
            )
            for command_id in CommandId
            if _COMMAND_REGISTRY[command_id].scope
            is not WorkspaceCommandScope.APPLICATION_GLOBAL
        )
        key = (
            tab.tab_id,
            tab.session_id,
            tab.runtime_id,
            tab.runtime_generation,
            tab.tab_revision,
            tab.session_revision,
            tab.project_revision,
            tab.runtime_revision,
            interaction.context.focus_scope,
            interaction.context.focus_epoch,
            interaction.context.selection.selection_correlation,
            states,
        )
        published = self._published_tabs.get(tab.tab_id)
        revision = 0 if published is None else published.command_revision
        if published is not None and published.semantic_key != key:
            revision += 1
        snapshot = CommandStateSnapshot(
            workspace.workspace_id,
            tab.tab_id,
            tab.session_id,
            tab.runtime_id,
            tab.runtime_generation,
            tab.tab_revision,
            tab.session_revision,
            tab.project_revision,
            tab.runtime_revision,
            interaction.context.focus_scope,
            interaction.context.focus_epoch,
            interaction.context.selection.selection_correlation,
            revision,
            states,
        )
        projection = _TabProjection(
            snapshot,
            session,
            interaction.context,
            preview,
            export,
            interaction.playhead,
        )
        self._published_tabs[tab.tab_id] = _PublishedTabProjection(
            key,
            revision,
            projection,
            interaction,
            preview,
            export,
            self._modal_active,
        )
        return projection

    def _refresh_tab_interaction(
        self,
        target: WorkspaceCommandTarget,
    ) -> _InteractionRecord | None:
        """Refresh the live-tab bookkeeping one interaction update depends on.

        An interaction update needs the exact interaction record of one tab, a
        dropped record for a retired tab and no stale session identity. It
        does not need every tab's command states, which is what a full
        coherent read publishes. Recomputing those for a playhead-only
        update would evaluate the whole command matrix once per pointer or
        frame step and throw the result away. This keeps the same live-tab
        invariants for the one tab being updated; a projection read still
        publishes and validates the full coherent state on its own path.
        """

        state = self._workspace.observe()
        self._drop_retired({tab.tab_id for tab in state.tabs})
        tab = next(
            (item for item in state.tabs if item.tab_id == target.tab_id), None
        )
        if (
            tab is None
            or tab.session_id != target.session_id
            or tab.runtime_id != target.runtime_id
            or tab.runtime_generation != target.runtime_generation
        ):
            return None
        try:
            session = self._workspace.get_project_session(
                tab_id=tab.tab_id,
                session_id=tab.session_id,
            ).observe()
        except WorkspaceOperationError:
            return None
        if not _session_matches_tab(session, tab):
            return None
        return self._ensure_interaction(state, tab)

    def _drop_retired(self, live_ids: set[EntityId]) -> None:
        for mapping in (
            self._interactions,
            self._previews,
            self._exports,
            self._clip_copies,
            self._published_tabs,
        ):
            for tab_id in tuple(mapping):
                if tab_id not in live_ids:
                    mapping.pop(tab_id, None)

    def _global_state(
        self,
        command_id: CommandId,
        workspace: WorkspaceState,
    ) -> CommandState:
        definition = _COMMAND_REGISTRY[command_id]
        if definition.availability is _HIDDEN:
            return _hidden_state(command_id, definition.scope)
        reason = _workspace_reason(workspace.status)
        if reason is None and self._modal_active:
            reason = CommandReasonCode.MODAL_ACTIVE
        checked = None
        if command_id is CommandId.VIEW_THEME_LIGHT:
            checked = self._theme_light_active
        elif command_id is CommandId.VIEW_THEME_DARK:
            checked = not self._theme_light_active
        return _state(command_id, definition.scope, reason, checked=checked)

    def _target_state(
        self,
        command_id: CommandId,
        workspace: WorkspaceState,
        tab: ProjectTabState,
        session: ProjectSessionObservation,
        interaction: CommandInteractionContext,
        playhead: Time,
        preview: PreviewCommandObservation | None,
        export: ExportCommandObservation | None,
    ) -> CommandState:
        definition = _COMMAND_REGISTRY[command_id]
        if definition.availability is _HIDDEN:
            return _hidden_state(command_id, definition.scope)
        checked = _checked_value(command_id, interaction, preview)
        reason = _workspace_reason(workspace.status)
        if reason is None and (self._modal_active or interaction.modal_active):
            reason = CommandReasonCode.MODAL_ACTIVE
        if reason is None:
            reason = _target_accepting_reason(tab.status)
        if reason is None and tab.status is ProjectTabStatus.SAVING:
            if definition.lifecycle_policy_family in {
                "save",
                "close",
                "edit",
                "export_start_retry",
            }:
                reason = CommandReasonCode.TARGET_SAVING
        if reason is None and definition.scope is WorkspaceCommandScope.FOCUS_LOCAL:
            if interaction.ime_composing:
                reason = CommandReasonCode.IME_COMPOSING
            elif interaction.focus_scope is FocusScope.TEXT_INPUT:
                reason = CommandReasonCode.TEXT_INPUT_ACTIVE
            elif interaction.timeline_drag_active:
                reason = CommandReasonCode.TIMELINE_DRAG_ACTIVE
            elif interaction.focus_scope is not definition.focus_requirement:
                reason = CommandReasonCode.FOCUS_OUTSIDE_SCOPE
        if (
            reason is None
            and command_id is CommandId.EDIT_APPLY_PROGRAM_SETTINGS
            and interaction.ime_composing
        ):
            reason = CommandReasonCode.IME_COMPOSING
        if reason is None and command_id in {
            CommandId.EDIT_RENAME_TRACK,
            CommandId.EDIT_REORDER_TRACK,
            CommandId.EDIT_ADD_TRACK,
            CommandId.EDIT_REMOVE_TRACK,
        }:
            if interaction.ime_composing:
                reason = CommandReasonCode.IME_COMPOSING
            elif interaction.timeline_drag_active:
                reason = CommandReasonCode.TIMELINE_DRAG_ACTIVE
        if reason is None:
            history = session.editing.history
            selection = interaction.selection
            if command_id is CommandId.DOCUMENT_SAVE and not tab.is_dirty:
                reason = CommandReasonCode.TARGET_CLEAN
            elif command_id is CommandId.EDIT_UNDO and not history.can_undo:
                reason = CommandReasonCode.NOTHING_TO_UNDO
            elif command_id is CommandId.EDIT_REDO and not history.can_redo:
                reason = CommandReasonCode.NOTHING_TO_REDO
            elif command_id in {CommandId.EDIT_DELETE, CommandId.EDIT_SPLIT} and (
                selection is None or not selection.selected_clip_ids
            ):
                reason = CommandReasonCode.NO_SELECTION
            elif command_id is CommandId.EDIT_SPLIT and selection.primary_clip_id is None:
                reason = CommandReasonCode.NO_SELECTION
            elif command_id is CommandId.EDIT_SPLIT and isinstance(
                _split_target(session.project, selection, playhead),
                str,
            ):
                reason = CommandReasonCode.NO_SELECTION
            elif command_id is CommandId.EDIT_DETACH and (
                selection is None or not selection.selected_clip_ids
            ):
                reason = CommandReasonCode.NO_SELECTION
            elif command_id is CommandId.EDIT_DETACH and (
                _detach_target(session.project, selection) is None
            ):
                # The primary must resolve to a multi-element, unlocked
                # composite Clip; a single-element Clip has nothing to detach.
                reason = CommandReasonCode.NOT_DETACHABLE
            elif command_id in {
                CommandId.EDIT_COPY,
                CommandId.EDIT_DUPLICATE,
            } and (selection is None or not selection.selected_clip_ids):
                reason = CommandReasonCode.NO_SELECTION
            elif command_id is CommandId.EDIT_PASTE:
                # Paste stays disabled while this tab holds no usable copy
                # cache or has no single explicit Media Track target. The
                # cache is per-tab session state, so a capture from another tab
                # can never enable it here (OPEN-025).
                available = self._clip_copies.get(tab.tab_id)
                if (
                    available is None
                    or available.session_id != tab.session_id
                    or (
                        session.project is not None
                        and available.project_id != session.project.id
                    )
                ):
                    reason = CommandReasonCode.CLIPBOARD_EMPTY
                elif not interaction.target_media_track_ids:
                    reason = CommandReasonCode.PASTE_TARGET_MISSING
                elif len(interaction.target_media_track_ids) > 1:
                    reason = CommandReasonCode.PASTE_TARGET_AMBIGUOUS
                elif session.project is not None:
                    target_track = _clip_paste_target_track(
                        session.project,
                        interaction.target_media_track_ids[0],
                    )
                    if target_track is not None:
                        reason = target_track
            elif command_id is CommandId.EDIT_SET_CLIP_MUTE and (
                selection is None or not selection.selected_clip_ids
            ):
                reason = CommandReasonCode.NO_SELECTION
            elif command_id is CommandId.EDIT_SET_CLIP_MUTE and (
                _clip_mute_audio_targets(session.project, selection) is None
            ):
                # No selected object resolves to an Audio Clip, so the entry
                # stays disabled instead of producing an empty history entry.
                reason = CommandReasonCode.NO_SELECTION
            elif command_id is CommandId.VIEW_TIMELINE_FIT_SELECTION and (
                selection is None or not selection.selected_clip_ids
            ):
                reason = CommandReasonCode.NO_SELECTION
            elif command_id in {
                CommandId.PLAYBACK_TOGGLE,
                CommandId.PLAYBACK_BEGIN,
                CommandId.PLAYBACK_RETRY,
            }:
                reason = _preview_reason(command_id, preview)
            elif command_id is CommandId.EXPORT_START:
                project = session.project
                if project is None or not any(track.items for track in project.timeline.tracks):
                    reason = CommandReasonCode.TIMELINE_EMPTY
                elif export is not None and export.active_job_id is not None:
                    # A delivery start while this tab already renders freezes
                    # and queues a new task instead of replacing the active one.
                    reason = None
            elif command_id is CommandId.EXPORT_CANCEL:
                if export is None or export.active_job_id is None:
                    reason = CommandReasonCode.EXPORT_JOB_INACTIVE
                elif not export.cancel_available:
                    reason = CommandReasonCode.EXPORT_CANCEL_UNAVAILABLE
            elif command_id is CommandId.EXPORT_RETRY:
                if export is None or export.retry_job_id is None:
                    reason = CommandReasonCode.EXPORT_RETRY_UNAVAILABLE
                elif workspace.export_slot.status is ExportSlotStatus.OCCUPIED:
                    reason = CommandReasonCode.EXPORT_SLOT_BUSY
            elif command_id is CommandId.EXPORT_OPEN_OUTPUT and (
                export is None or export.output_path is None
            ):
                reason = CommandReasonCode.EXPORT_OUTPUT_UNAVAILABLE
        return _state(command_id, definition.scope, reason, checked=checked)


class WorkspaceCommandRouter:
    """The single application command Router and public command-state reader."""

    def __init__(self, workspace: Workspace) -> None:
        if not isinstance(workspace, Workspace):
            raise TypeError("workspace must be a Workspace")
        self._workspace = workspace
        self._preview_runtimes: dict[EntityId, _PreviewCommandRuntime] = {}
        self._export_runtimes: dict[EntityId, _ExportCommandRuntime] = {}
        self._projection = _WorkspaceCommandProjectionOwner(workspace)
        self._lock = RLock()
        self._continuations: dict[EntityId, _PendingContinuation] = {}
        self._effects: dict[EntityId, _EffectIssuance] = {}
        self._exit_origins: dict[EntityId, WorkspaceCommandOrigin] = {}
        self._diagnostic_project_ids: dict[tuple[object, ...], str] = {}
        self._local_diagnostics_observer: _WorkspaceDiagnosticsObserver | None = None
        self._local_diagnostics_observer_bound = False

    def _bind_local_diagnostics_observer(
        self,
        observer: _WorkspaceDiagnosticsObserver,
    ) -> None:
        if self._local_diagnostics_observer_bound:
            raise RuntimeError("Workspace diagnostics observer is already bound")
        if any(
            not callable(getattr(observer, name, None))
            for name in (
                "_observe_workspace_projection_degraded",
                "_observe_workspace_operation_failure",
                "_observe_workspace_caught_exception",
            )
        ):
            raise TypeError("observer must provide the private Workspace intake")
        self._local_diagnostics_observer = observer
        self._local_diagnostics_observer_bound = True

    def _capture_workspace_origin(
        self,
        invocation: WorkspaceCommandInvocation,
    ) -> WorkspaceCommandOrigin:
        definition = _COMMAND_REGISTRY[invocation.command_id]
        snapshot = self.snapshot()
        target = invocation.target
        if target is None and definition.scope is not WorkspaceCommandScope.APPLICATION_GLOBAL:
            target = snapshot.current_target
        origin = _origin(
            invocation,
            snapshot,
            definition.scope,
            target,
            allow_missing=True,
        )
        self._remember_diagnostic_target(target)
        return origin

    def _remember_diagnostic_target(
        self,
        target: WorkspaceCommandTarget | None,
    ) -> None:
        if target is None:
            return
        try:
            project_id = self._workspace.get_project_session(
                tab_id=target.tab_id,
                session_id=target.session_id,
            ).observe().state.project_id
        except BaseException:
            return
        self._diagnostic_project_ids[_diagnostic_target_key(target)] = project_id

    def _workspace_diagnostic_correlation(
        self,
        origin: WorkspaceCommandOrigin,
        *,
        operation_id: str | None = None,
        continuation_id: str | None = None,
        target: WorkspaceCommandTarget | None = None,
        effect_id: str | None = None,
        effect_kind: str | None = None,
    ) -> _WorkspaceDiagnosticCorrelation:
        selected_target = origin.target if target is None else target
        self._remember_diagnostic_target(selected_target)
        project_id = (
            None
            if selected_target is None
            else self._diagnostic_project_ids.get(
                _diagnostic_target_key(selected_target)
            )
        )
        command_revision = (
            self.snapshot().command_revision
            if selected_target is None
            else selected_target.expected_command_revision
        )
        return _WorkspaceDiagnosticCorrelation(
            origin=origin,
            workspace_revision=origin.captured_workspace_revision,
            command_revision=command_revision,
            target=selected_target,
            project_id=project_id,
            operation_id=operation_id,
            continuation_id=continuation_id,
            effect_id=effect_id,
            effect_kind=effect_kind,
        )

    def _workspace_diagnostic_target_for_result(
        self,
        origin: WorkspaceCommandOrigin,
        result: WorkspaceCommandResult,
    ) -> WorkspaceCommandTarget | None:
        target = origin.target
        if target is not None:
            return target
        lifecycle = result.lifecycle_result
        if lifecycle is None:
            return None
        if lifecycle.error is not None:
            return _workspace_diagnostic_target(
                self,
                origin,
                lifecycle,
                lifecycle.error,
            )
        operation_id = lifecycle.operation_id
        if operation_id is None:
            return None
        operation = next(
            (
                item
                for item in lifecycle.workspace_state.operations
                if item.operation_id == operation_id
            ),
            None,
        )
        if operation is None or operation.target_tab_id is None:
            return None
        tab = next(
            (
                item
                for item in lifecycle.workspace_state.tabs
                if item.tab_id == operation.target_tab_id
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
            self.snapshot().command_revision,
        )
        self._remember_diagnostic_target(target)
        return target

    def _observe_workspace_operation_failure(
        self,
        origin: WorkspaceCommandOrigin,
        lifecycle: WorkspaceLifecycleResult,
        *,
        continuation_id: str | None = None,
    ) -> None:
        observer = self._local_diagnostics_observer
        error = lifecycle.error
        if observer is None or error is None or lifecycle.status not in {
            WorkspaceLifecycleResultStatus.PENDING,
            WorkspaceLifecycleResultStatus.REJECTED,
        }:
            return
        error_key = _workspace_error_key(error)
        if error_key is None:
            return
        owner, code = error_key
        if isinstance(error, WorkspaceOperationError):
            phase = error.phase.value
            operation_id = error.operation_id or lifecycle.operation_id
            reason = (
                error.cause_code or "identity_inspection_failed"
                if error.code is WorkspaceOperationErrorCode.PATH_IDENTITY_UNAVAILABLE
                else "-"
            )
        elif isinstance(error, ProjectStorageError):
            phase = error.phase.value
            operation_id = error.operation_id or lifecycle.operation_id
            reason = "-"
        elif isinstance(error, ProjectFormatError):
            phase = "loading"
            operation_id = lifecycle.operation_id
            reason = "-"
        else:
            phase = error.phase
            operation_id = error.operation_id or lifecycle.operation_id
            reason = "-"
        if origin.command_id.value not in {
            "document.new",
            "document.open",
            "document.save",
            "document.save_as",
            "document.close",
            "application.exit",
        }:
            return
        target = _workspace_diagnostic_target(self, origin, lifecycle, error)
        correlation = self._workspace_diagnostic_correlation(
            origin,
            operation_id=operation_id,
            continuation_id=continuation_id,
            target=target,
        )
        self._emit_workspace_diagnostic(
            observer,
            category="workspace_operation_failure",
            owner=owner,
            code=code,
            reason=reason,
            phase=phase,
            lifecycle=lifecycle.status.value,
            late_discarded=False,
            origin="workspace_command_router",
            invocation_id=origin.invocation_id,
            operation_id=operation_id,
            command=origin.command_id.value,
            continuation_id=continuation_id,
            target=target,
            effect_id=None,
            effect_kind=None,
            exception=None,
            correlation=correlation,
        )

    def _observe_workspace_caught_exception(
        self,
        *,
        origin: WorkspaceCommandOrigin,
        code: str,
        phase: str,
        lifecycle: str,
        exception: BaseException,
        late_discarded: bool = False,
        continuation_id: str | None = None,
        operation_id: str | None = None,
        target: WorkspaceCommandTarget | None = None,
        effect_id: str | None = None,
        effect_kind: str | None = None,
        correlation: _WorkspaceDiagnosticCorrelation | None = None,
    ) -> None:
        observer = self._local_diagnostics_observer
        if observer is None:
            return
        if correlation is None:
            correlation = self._workspace_diagnostic_correlation(
                origin,
                operation_id=operation_id,
                continuation_id=continuation_id,
                target=target,
                effect_id=effect_id,
                effect_kind=effect_kind,
            )
        self._emit_workspace_diagnostic(
            observer,
            category="workspace_caught_exception",
            owner=None,
            code=code,
            reason=None,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin={
                "workspace_continuation_dispatch_failed": "workspace_command_router",
                "workspace_lifecycle_dispatch_failed": "workspace_lifecycle_driver",
                "workspace_lifecycle_continue_failed": "workspace_lifecycle_driver",
                "workspace_exit_primary_continue_failed": "workspace_exit_driver",
                "workspace_exit_return_continue_failed": "workspace_exit_driver",
                "workspace_active_task_terminal_failed": "workspace_window",
                "workspace_close_teardown_retry_failed": "workspace_window",
                "workspace_exit_teardown_retry_failed": "workspace_window",
                "workspace_shell_effect_failed": "workspace_shell_effect_executor",
            }.get(code, "workspace_command_router"),
            invocation_id=origin.invocation_id,
            operation_id=operation_id,
            command=origin.command_id.value,
            continuation_id=continuation_id,
            target=target or origin.target,
            effect_id=effect_id,
            effect_kind=effect_kind,
            exception=exception,
            correlation=correlation,
        )

    def _emit_workspace_diagnostic(
        self,
        observer: _WorkspaceDiagnosticsObserver,
        *,
        category: str,
        owner: str | None,
        code: str,
        reason: str | None,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        invocation_id: str,
        operation_id: str | None,
        command: str,
        continuation_id: str | None,
        target: WorkspaceCommandTarget | None,
        effect_id: str | None,
        effect_kind: str | None,
        exception: BaseException | None,
        correlation: _WorkspaceDiagnosticCorrelation | None = None,
    ) -> None:
        if correlation is not None:
            target = correlation.target
            invocation_id = correlation.origin.invocation_id
            operation_id = correlation.operation_id
            continuation_id = correlation.continuation_id
            effect_id = correlation.effect_id
            effect_kind = correlation.effect_kind
            workspace_id = correlation.origin.workspace_id
            workspace_revision = correlation.workspace_revision
            command_revision = correlation.command_revision
            project_id = correlation.project_id
        else:
            workspace_snapshot = self.snapshot()
            workspace_id = workspace_snapshot.workspace_id
            workspace_revision = workspace_snapshot.workspace_revision
            command_revision = (
                workspace_snapshot.command_revision
                if target is None
                else target.expected_command_revision
            )
            project_id = None
        if project_id is None and target is not None:
            project_id = self._diagnostic_project_ids.get(_diagnostic_target_key(target))
        if project_id is None and correlation is None and target is not None:
            try:
                project_id = self._workspace.get_project_session(
                    tab_id=target.tab_id,
                    session_id=target.session_id,
                ).observe().state.project_id
            except BaseException:
                project_id = None
        kwargs = dict(
            source="workspace",
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            invocation_id=invocation_id,
            operation_id=operation_id,
            workspace_id=workspace_id,
            workspace_revision=workspace_revision,
            command=command,
            continuation_id=continuation_id,
            tab_id=None if target is None else target.tab_id,
            tab_revision=None if target is None else target.expected_tab_revision,
            session_id=None if target is None else target.session_id,
            session_revision=None if target is None else target.expected_session_revision,
            runtime_id=None if target is None else target.runtime_id,
            runtime_revision=None if target is None else target.expected_runtime_revision,
            runtime_generation=None if target is None else target.runtime_generation,
            project_id=project_id,
            project_revision=None if target is None else target.expected_project_revision,
            command_revision=command_revision,
        )
        try:
            if category == "workspace_operation_failure":
                if owner is None:
                    return
                observer._observe_workspace_operation_failure(
                    owner=owner,
                    reason=reason or "-",
                    **kwargs,
                )
            else:
                observer._observe_workspace_caught_exception(
                    effect_id=effect_id,
                    effect_kind=effect_kind,
                    exception=exception,
                    **kwargs,
                )
        except BaseException:
            return

    def snapshot(self) -> WorkspaceCommandStateSnapshot:
        return self._projection.snapshot()

    def snapshot_for(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> CommandStateSnapshot | None:
        for name, value in (
            ("tab_id", tab_id),
            ("session_id", session_id),
            ("runtime_id", runtime_id),
        ):
            _identity(value, name)
        _revision(runtime_generation, "runtime_generation")
        return self._projection.snapshot_for(
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
        )

    def _capture_timeline_drag(
        self,
        *,
        target: WorkspaceCommandTarget,
        drag_id: EntityId,
    ) -> _TimelineDragCorrelation | None:
        _identity(drag_id, "drag_id")
        return self._projection.capture_timeline_drag(
            target=target,
            drag_id=drag_id,
        )

    def _execute_timeline_drag(
        self,
        *,
        correlation: _TimelineDragCorrelation,
        clip_id: EntityId,
        callback: Callable[[], object],
    ) -> tuple[bool, object | None]:
        return self._projection.execute_timeline_drag(
            correlation=correlation,
            clip_id=clip_id,
            callback=callback,
        )

    def update_interaction(
        self,
        *,
        target: WorkspaceCommandTarget,
        focus_scope: FocusScope | None = None,
        modal_active: bool | None = None,
        ime_composing: bool | None = None,
        timeline_drag_active: bool | None = None,
        selected_clip_ids: tuple[EntityId, ...] | None = None,
        primary_clip_id: EntityId | None = None,
        playhead: Time | None = None,
        export_panel_visible: bool | None = None,
        magnetic_enabled: bool | None = None,
        magnetic_track_ids: frozenset[str] | None = None,
        target_media_track_ids: tuple[str, ...] | None = None,
    ) -> CommandInteractionContext:
        return self._projection.update_interaction(
            target=target,
            focus_scope=focus_scope,
            modal_active=modal_active,
            ime_composing=ime_composing,
            timeline_drag_active=timeline_drag_active,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=primary_clip_id,
            playhead=playhead,
            export_panel_visible=export_panel_visible,
            magnetic_enabled=magnetic_enabled,
            magnetic_track_ids=magnetic_track_ids,
            target_media_track_ids=target_media_track_ids,
        )

    def clip_copy(self, *, tab_id: EntityId) -> ClipCopyCapture | None:
        """Read one tab's copy cache for UI feedback (read-only)."""

        return self._projection.clip_copy(tab_id)

    def update_application_interaction(
        self,
        *,
        modal_active: bool | None = None,
        theme_light_active: bool | None = None,
    ) -> None:
        self._projection.update_application_interaction(
            modal_active=modal_active,
            theme_light_active=theme_light_active,
        )

    def publish_preview_observation(
        self, observation: PreviewCommandObservation | None
    ) -> None:
        self._projection.publish_preview(observation)

    def _bind_preview_runtime(self, runtime: _PreviewCommandRuntime) -> None:
        observation = runtime.observe_preview()
        state = self._workspace.observe()
        tab = next(
            (item for item in state.tabs if item.tab_id == observation.tab_id),
            None,
        )
        if tab is None or not _preview_observation_matches_tab(observation, tab):
            raise ValueError("Preview runtime must match one exact live tab")
        current = self._preview_runtimes.get(observation.tab_id)
        if current is not None and current is not runtime:
            raise RuntimeError("Project tab already has a Preview runtime")
        self._preview_runtimes[observation.tab_id] = runtime
        self._projection.publish_preview(observation)

    def _unbind_preview_runtime(self, runtime: _PreviewCommandRuntime) -> None:
        observation = runtime.observe_preview()
        if self._preview_runtimes.get(observation.tab_id) is not runtime:
            return
        del self._preview_runtimes[observation.tab_id]
        self._projection.retire_preview(observation)

    def _bind_export_runtime(self, runtime: _ExportCommandRuntime) -> None:
        observation = runtime.observe_export()
        state = self._workspace.observe()
        tab = next(
            (item for item in state.tabs if item.tab_id == observation.tab_id),
            None,
        )
        if tab is None or not _export_observation_matches_tab(observation, tab):
            raise ValueError("Export runtime must match one exact live tab")
        current = self._export_runtimes.get(observation.tab_id)
        if current is not None and current is not runtime:
            raise RuntimeError("Project tab already has an Export command owner")
        self._export_runtimes[observation.tab_id] = runtime
        self._projection.publish_export(observation)

    def _unbind_export_runtime(self, runtime: _ExportCommandRuntime) -> None:
        observation = runtime.observe_export()
        if self._export_runtimes.get(observation.tab_id) is not runtime:
            return
        del self._export_runtimes[observation.tab_id]
        self._projection.retire_export(observation)

    def _accept_export_runtime_observation(
        self,
        runtime: _ExportCommandRuntime,
        observation: ExportCommandObservation,
        *,
        lease_id: EntityId | None = None,
        terminal_job_id: EntityId | None = None,
    ) -> bool:
        if self._export_runtimes.get(observation.tab_id) is not runtime:
            return False
        if not _export_runtime_observation_matches(runtime, observation):
            raise RuntimeError("Export runtime returned cross-runtime state")
        released = False
        if (lease_id is None) != (terminal_job_id is None):
            raise ValueError("terminal lease and job correlation must coexist")
        if lease_id is not None and terminal_job_id is not None:
            released = self._workspace._release_export_slot_terminal(
                lease_id=lease_id,
                tab_id=observation.tab_id,
                session_id=observation.session_id,
                runtime_id=observation.runtime_id,
                runtime_generation=observation.runtime_generation,
                job_id=terminal_job_id,
            )
        self._projection.publish_export(observation)
        return released

    def publish_export_observation(
        self, observation: ExportCommandObservation | None
    ) -> None:
        self._projection.publish_export(observation)

    def _accept_timeline_viewport_proposal(
        self,
        proposal: object,
        *,
        require_focus: bool = True,
    ) -> tuple[WorkspaceCommandTarget, _TabProjection] | None:
        """Accept a private viewport proposal without creating a shell effect.

        Returns the exact target and the projection it was derived from, so a
        caller that must also name the accepted proposal does not read the same
        unchanged command state a second and third time in one event handler.
        """

        if not isinstance(require_focus, bool):
            raise TypeError("require_focus must be a bool")
        return self._projection.accept_timeline_viewport_proposal(
            proposal,
            require_focus=require_focus,
        )

    def _confirm_timeline_viewport_projection(
        self,
        target: WorkspaceCommandTarget,
        projection: _TabProjection,
    ) -> WorkspaceState | None:
        """Confirm an accepted viewport projection is still current.

        The caller publishes the viewport from ``projection`` after the
        acceptance returned, so this re-checks that the command state the
        projection was read from has not changed since. Returns the workspace
        state that was confirmed, so the publish happens against the same
        instant, or ``None`` when the proposal went stale and must publish
        nothing. It costs one plain ``Workspace.observe()`` and never rebuilds
        the command matrix.
        """

        if not isinstance(target, WorkspaceCommandTarget):
            raise TypeError("target must be a WorkspaceCommandTarget")
        if not isinstance(projection, _TabProjection):
            raise TypeError("projection must be a _TabProjection")
        return self._projection.confirm_timeline_viewport_projection(
            target,
            projection,
        )

    def dispatch(self, invocation: WorkspaceCommandInvocation) -> WorkspaceCommandResult:
        if not isinstance(invocation, WorkspaceCommandInvocation):
            raise TypeError("invocation must be a WorkspaceCommandInvocation")
        definition = _COMMAND_REGISTRY[invocation.command_id]
        a = self.snapshot()
        target = invocation.target
        captured_current = False
        if definition.explicit_target_policy is _FORBIDDEN:
            if target is not None:
                origin = _origin(invocation, a, definition.scope, None)
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.TARGET_FORBIDDEN,
                    workspace_snapshot=a,
                )
        elif target is None and definition.explicit_target_policy is _LOCAL:
            origin = _origin(invocation, a, definition.scope, None, allow_missing=True)
            return self._command_rejected(
                origin,
                WorkspaceCommandRejectionCode.TARGET_FORBIDDEN,
                workspace_snapshot=a,
                details=(("reason", "exact_target_required"),),
            )
        elif target is None:
            target = a.current_target
            captured_current = True
            if target is None:
                origin = _origin(invocation, a, definition.scope, None, allow_missing=True)
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.CURRENT_TAB_REQUIRED,
                    workspace_snapshot=a,
                )
        origin = _origin(invocation, a, definition.scope, target)
        self._remember_diagnostic_target(origin.target)
        if invocation.command_id is CommandId.APPLICATION_EXIT:
            known_exit = self._exit_origins.get(invocation.invocation_id)
            if known_exit is not None and known_exit != origin:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.TARGET_FORBIDDEN,
                    workspace_snapshot=a,
                    details=(("reason", "exit_invocation_reused"),),
                )
            if (
                known_exit is not None
                and self._workspace.observe().status is WorkspaceStatus.CLOSED
            ):
                return self._effect_required(origin, a, None, None)
        if (
            definition.scope is WorkspaceCommandScope.APPLICATION_GLOBAL
            or captured_current
        ) and invocation.expected_workspace_revision != a.workspace_revision:
            return self._command_rejected(
                origin,
                WorkspaceCommandRejectionCode.TARGET_STALE,
                workspace_snapshot=a,
            )
        if definition.explicit_target_policy is _LOCAL and (
            target is None
            or a.current_target is None
            or not _same_target_identity(target, a.current_target)
        ):
            return self._command_rejected(
                origin,
                WorkspaceCommandRejectionCode.TARGET_STALE,
                workspace_snapshot=a,
            )
        if not _matches_payload(invocation.payload, definition.initial_payload_types):
            return self._command_rejected(
                origin,
                WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                workspace_snapshot=a,
                details=(("reason", "payload_invalid"),),
            )
        if definition.availability is _HIDDEN:
            return self._command_rejected(
                origin,
                WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                workspace_snapshot=a,
                details=(("reason_code", CommandReasonCode.FEATURE_UNAVAILABLE.value),),
            )
        b_projection = None
        b = None
        if target is not None:
            b_projection = self._projection.tab_projection(target)
            if b_projection is None:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.TARGET_STALE,
                    workspace_snapshot=a,
                )
            b = b_projection.snapshot
            state = b.state_for(invocation.command_id)
        else:
            state = a.state_for(invocation.command_id)
        if not state.enabled:
            return self._command_rejected(
                origin,
                WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                workspace_snapshot=a,
                target_snapshot=b,
                details=(("reason_code", state.reason_code.value),),
            )
        if invocation.command_id in _TARGET_DIALOGS:
            return self._dialog_required(origin, a, b)
        if invocation.command_id in _DIRECT_LIFECYCLE:
            if not _initial_lifecycle_matches(origin, invocation.payload, self._workspace.observe()):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.TARGET_STALE,
                    workspace_snapshot=a,
                    target_snapshot=b,
                )
            if invocation.command_id is CommandId.APPLICATION_EXIT:
                self._exit_origins[invocation.invocation_id] = origin
            lifecycle = _dispatch_lifecycle(
                self._workspace,
                invocation.command_id,
                invocation.payload,
            )
            return self._lifecycle_result(origin, lifecycle)
        if invocation.command_id in {CommandId.EDIT_UNDO, CommandId.EDIT_REDO}:
            if b_projection is None:
                raise AssertionError("editing command requires a target projection")
            editing = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing
            expected = b_projection.session.editing.version
            edit_result = (
                editing.undo(expected=expected)
                if invocation.command_id is CommandId.EDIT_UNDO
                else editing.redo(expected=expected)
            )
            return self._project_edit_result(origin, edit_result)
        if invocation.command_id is CommandId.MEDIA_IMPORT:
            if b_projection is None or origin.target is None:
                raise AssertionError("Media Import requires an exact target projection")
            payload = invocation.payload
            if not isinstance(payload, MediaImportConfirmation):
                raise AssertionError(
                    "Media Import payload gate accepted an invalid value"
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(
                ProjectEditRequest(
                    expected=b_projection.session.editing.version,
                    operations=(ImportMediaAssetsEdit(payload.assets),),
                    name="Import Media",
                    impact_summary=tuple(asset.id for asset in payload.assets),
                    origin=ProjectMutationOrigin.MEDIA,
                    transaction_id=payload.transaction_id,
                )
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.MEDIA_RELINK:
            if b_projection is None or origin.target is None:
                raise AssertionError("Media Relink requires an exact target projection")
            payload = invocation.payload
            if not isinstance(payload, MediaRelinkConfirmation):
                raise AssertionError(
                    "Media Relink payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            context = session._observe_source_context()
            expected_scope = MediaObservationScope(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
                runtime_id=origin.target.runtime_id,
                runtime_generation=origin.target.runtime_generation,
                project_id=b_projection.session.state.project_id,
                project_revision=b_projection.session.state.project_revision,
                source_context_id=context.source_context_id,
                source_context_revision=context.source_context_revision,
            )
            check = evaluate_media_relink_candidate(
                b_projection.session.project,
                asset_id=payload.check.asset_id,
                candidate_target=payload.check.candidate_target,
                delivery=payload.check.delivery,
                expected_scope=expected_scope,
            )
            if not check.accepted:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=tuple(
                        ("reason_code", code.value)
                        for code in check.reason_codes
                    ),
                )
            result = session.editing.execute(
                ProjectEditRequest(
                    expected=b_projection.session.editing.version,
                    operations=(
                        RelinkMediaAssetEdit(
                            check.asset_id,
                            check.candidate_target,
                        ),
                    ),
                    name="Relink Media",
                    impact_summary=(
                        check.asset_id,
                        *check.affected_clip_ids,
                    ),
                    origin=ProjectMutationOrigin.MEDIA,
                    transaction_id=payload.transaction_id,
                )
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.MEDIA_REPLACE:
            if b_projection is None or origin.target is None:
                raise AssertionError("Media Replace requires an exact target projection")
            payload = invocation.payload
            if not isinstance(payload, MediaReplaceConfirmation):
                raise AssertionError(
                    "Media Replace payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            context = session._observe_source_context()
            expected_scope = MediaObservationScope(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
                runtime_id=origin.target.runtime_id,
                runtime_generation=origin.target.runtime_generation,
                project_id=b_projection.session.state.project_id,
                project_revision=b_projection.session.state.project_revision,
                source_context_id=context.source_context_id,
                source_context_revision=context.source_context_revision,
            )
            check = evaluate_media_replace_candidate(
                b_projection.session.project,
                asset_id=payload.check.asset_id,
                candidate_target=payload.check.candidate_target,
                delivery=payload.check.delivery,
                expected_scope=expected_scope,
            )
            if not check.accepted:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=tuple(
                        ("reason_code", code.value)
                        for code in check.reason_codes
                    ),
                )
            if check.replacement_baseline is None:
                raise AssertionError(
                    "accepted Media Replace check must carry a baseline"
                )
            result = session.editing.execute(
                ProjectEditRequest(
                    expected=b_projection.session.editing.version,
                    operations=(
                        ReplaceMediaAssetEdit(
                            check.asset_id,
                            check.candidate_target,
                            check.replacement_streams,
                            check.replacement_baseline,
                        ),
                    ),
                    name="Replace Media",
                    impact_summary=check.impact_summary,
                    origin=ProjectMutationOrigin.MEDIA,
                    transaction_id=payload.transaction_id,
                )
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.MEDIA_RESELECT_STREAMS:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Media Stream Reselect requires an exact target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, MediaStreamReselectConfirmation):
                raise AssertionError(
                    "Media Stream Reselect payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            context = session._observe_source_context()
            expected_scope = MediaObservationScope(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
                runtime_id=origin.target.runtime_id,
                runtime_generation=origin.target.runtime_generation,
                project_id=b_projection.session.state.project_id,
                project_revision=b_projection.session.state.project_revision,
                source_context_id=context.source_context_id,
                source_context_revision=context.source_context_revision,
            )
            check = evaluate_media_stream_reselect_candidate(
                b_projection.session.project,
                asset_id=payload.check.asset_id,
                stream_selections=payload.check.stream_selections,
                confirmed_stream_ids=payload.check.confirmed_stream_ids,
                delivery=payload.check.delivery,
                expected_scope=expected_scope,
            )
            if not check.accepted:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=tuple(
                        ("reason_code", code.value)
                        for code in check.reason_codes
                    ),
                )
            result = session.editing.execute(
                ProjectEditRequest(
                    expected=b_projection.session.editing.version,
                    operations=(
                        ReselectMediaStreamsEdit(
                            check.asset_id,
                            check.reselected_streams,
                            check.confirmed_stream_ids,
                            check.updated_expected_media_baseline,
                        ),
                    ),
                    name="Reselect Media Streams",
                    impact_summary=check.impact_summary,
                    origin=ProjectMutationOrigin.MEDIA,
                    transaction_id=payload.transaction_id,
                )
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.MEDIA_REMOVE_ASSET:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Media Asset removal requires an exact target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, MediaRemoveAssetConfirmation):
                raise AssertionError(
                    "Media Asset removal payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            # The reference check shown before confirmation is never trusted:
            # the complete current Project is re-evaluated at dispatch, and the
            # Core owner re-validates the same invariant inside the transaction.
            check = evaluate_media_asset_removal(
                b_projection.session.project,
                asset_id=payload.asset_id,
            )
            if not check.accepted:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=_media_removal_rejection_details(check),
                )
            result = session.editing.execute(
                ProjectEditRequest(
                    expected=b_projection.session.editing.version,
                    operations=(RemoveMediaAssetEdit(check.asset_id),),
                    name="Remove Media Asset",
                    impact_summary=(check.asset_id,),
                    origin=ProjectMutationOrigin.MEDIA,
                    transaction_id=payload.transaction_id,
                )
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id in {
            CommandId.MEDIA_CREATE_BIN,
            CommandId.MEDIA_RENAME_BIN,
            CommandId.MEDIA_DELETE_BIN,
            CommandId.MEDIA_MOVE_ASSETS,
            CommandId.MEDIA_SET_ASSET_METADATA,
        }:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Media organization command requires an exact target "
                    "projection"
                )
            payload = invocation.payload
            if invocation.command_id is CommandId.MEDIA_DELETE_BIN:
                if not isinstance(payload, MediaDeleteBinCommandPayload):
                    raise AssertionError(
                        "Media Bin deletion payload gate accepted an invalid "
                        "value"
                    )
                # The impact shown before confirmation is never trusted: the
                # complete current Project is re-evaluated at dispatch.
                check = evaluate_media_bin_deletion(
                    b_projection.session.project,
                    bin_id=payload.bin_id,
                )
                if not check.accepted:
                    return self._command_rejected(
                        origin,
                        WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                        workspace_snapshot=a,
                        target_snapshot=b,
                        details=tuple(
                            ("reason_code", code.value)
                            for code in check.reason_codes
                        ),
                    )
            operations, name, summary, transaction_id = (
                _media_organization_operation(
                    payload,
                    command_id=invocation.command_id,
                )
            )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            result = session.editing.execute(
                ProjectEditRequest(
                    expected=b_projection.session.editing.version,
                    operations=operations,
                    name=name,
                    impact_summary=summary,
                    origin=ProjectMutationOrigin.MEDIA,
                    transaction_id=transaction_id,
                )
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id in _CAPTION_TRACK_COMMANDS:
            if b_projection is None:
                raise AssertionError("Caption command requires a target projection")
            request_or_reason = build_caption_track_request(
                b_projection.session.editing.version,
                invocation.payload,
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id in _CAPTION_CUE_COMMANDS:
            if b_projection is None:
                raise AssertionError("Caption command requires a target projection")
            request_or_reason = build_caption_cue_request(
                b_projection.session.editing.version,
                invocation.payload,
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id in _ANIMATION_COMMANDS:
            if b_projection is None:
                raise AssertionError(
                    "Animation command requires a target projection"
                )
            request_or_reason = build_animation_request(
                b_projection.session.editing.version,
                invocation.payload,
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id in _GRAPHICS_TRACK_COMMANDS:
            if b_projection is None:
                raise AssertionError(
                    "Graphics command requires a target projection"
                )
            request_or_reason = build_graphics_track_request(
                b_projection.session.editing.version,
                invocation.payload,
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id in _GRAPHICS_OBJECT_COMMANDS:
            if b_projection is None:
                raise AssertionError(
                    "Graphics command requires a target projection"
                )
            request_or_reason = build_graphics_object_request(
                b_projection.session.editing.version,
                invocation.payload,
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.CAPTION_IMPORT_COMMIT:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Caption import command requires a target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, CaptionImportCommandPayload):
                raise AssertionError(
                    "Caption import payload gate accepted an invalid value"
                )
            project = b_projection.session.project
            if project is None:
                return self._owner_error(
                    origin,
                    CommandOwnerError(
                        "project_session",
                        "caption_import_target_closed",
                        "The target Project is not open.",
                        phase="dispatch",
                    ),
                )
            reason = validate_caption_import_binding(
                payload.candidate,
                project,
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
                runtime_id=origin.target.runtime_id,
                runtime_generation=origin.target.runtime_generation,
                current=b_projection.session.editing.version,
            )
            if reason is not None:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", reason),),
                )
            request_or_reason = build_caption_import_edit_request(
                payload.candidate
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EXPORT_CAPTION_SIDECAR:
            if origin.target is None:
                raise AssertionError("Caption sidecar requires an exact target")
            payload = invocation.payload
            if not isinstance(payload, CaptionSidecarCommandPayload):
                raise AssertionError(
                    "Caption sidecar payload gate accepted an invalid value"
                )
            runtime = self._export_runtimes.get(origin.target.tab_id)
            if runtime is None:
                return self._owner_error(
                    origin,
                    CommandOwnerError(
                        "export",
                        "caption_sidecar_runtime_unavailable",
                        "The caption sidecar owner is not available.",
                        phase="publish",
                    ),
                )
            error = runtime.export_caption_sidecar(payload)
            if error is not None:
                return self._owner_error(origin, error)
            return WorkspaceCommandResult(
                CommandResultStatus.EXECUTED,
                origin.command_id,
                origin,
                self.snapshot(),
                target_snapshot=_snapshot_for_origin(self, origin),
            )
        if invocation.command_id in {
            CommandId.EDIT_DELETE,
            CommandId.EDIT_SPLIT,
        }:
            if b_projection is None:
                raise AssertionError("Timeline command requires a target projection")
            request_or_reason = _timeline_edit_request(
                invocation.command_id,
                b_projection,
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            if (
                invocation.command_id is CommandId.EDIT_SPLIT
                and result.status is ProjectEditStatus.COMMITTED
            ):
                self._publish_split_selection(origin, request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_DETACH:
            if b_projection is None:
                raise AssertionError("Detach requires a target projection")
            payload = invocation.payload
            if not isinstance(payload, DetachClipCommandPayload):
                raise AssertionError(
                    "Detach payload gate accepted an invalid value"
                )
            request_or_reason = _detach_edit_request(b_projection, payload)
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_COPY:
            if b_projection is None:
                raise AssertionError("Copy requires a target projection")
            capture_or_reason = _clip_copy_capture(b_projection)
            if isinstance(capture_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", capture_or_reason),),
                )
            self._projection.store_clip_copy(
                target=origin.target,
                capture=capture_or_reason,
            )
            # Copy is a session-only snapshot: no Project, history, dirty or
            # revision change, and no ProjectEditResult to publish.
            return WorkspaceCommandResult(
                CommandResultStatus.EXECUTED,
                origin.command_id,
                origin,
                self.snapshot(),
                target_snapshot=_snapshot_for_origin(self, origin),
            )
        if invocation.command_id in {
            CommandId.EDIT_PASTE,
            CommandId.EDIT_DUPLICATE,
        }:
            if b_projection is None:
                raise AssertionError(
                    "Paste/Duplicate requires a target projection"
                )
            payload = invocation.payload
            if payload is not None and not isinstance(
                payload, PasteClipsCommandPayload
            ):
                raise AssertionError(
                    "Paste/Duplicate payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            commit_or_reason = _clip_paste_commit(
                invocation.command_id,
                b_projection,
                session,
                origin.target,
                self._projection.clip_copy(origin.target.tab_id),
                payload,
            )
            if isinstance(commit_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", commit_or_reason),),
                )
            result = session.editing.execute(commit_or_reason.request)
            if result.status is ProjectEditStatus.COMMITTED:
                self._publish_clip_paste_selection(origin, commit_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_SET_CLIP_MUTE:
            if b_projection is None:
                raise AssertionError(
                    "Clip mute command requires a target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, SetClipMuteCommandPayload):
                raise AssertionError(
                    "Set Clip Mute payload gate accepted an invalid value"
                )
            request_or_reason = _clip_mute_edit_request(b_projection, payload.muted)
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_SET_AUDIO_MIX:
            payload = invocation.payload
            if not isinstance(payload, SetAudioMixCommandPayload):
                raise AssertionError(
                    "Audio mix payload gate accepted invalid data"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            operations = [SetTrackAudioLevelEdit(
                payload.track_id, payload.track_level_db,
            )]
            if payload.clip_id is not None:
                operations.append(SetAudioElementMixEdit(
                    payload.clip_id, payload.element_id, payload.mix,
                ))
            return self._project_edit_result(origin, session.editing.execute(
                ProjectEditRequest(
                    payload.expected, tuple(operations), "Set audio mix",
                ),
            ))
        if invocation.command_id is CommandId.EDIT_SET_AUDIO_EFFECTS:
            payload = invocation.payload
            if not isinstance(payload, SetAudioElementEffectsCommandPayload):
                raise AssertionError(
                    "Audio effects payload gate accepted invalid data"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            return self._project_edit_result(origin, session.editing.execute(
                ProjectEditRequest(
                    payload.expected,
                    (
                        SetAudioElementEffectsEdit(
                            payload.clip_id,
                            payload.element_id,
                            payload.effects,
                        ),
                    ),
                    "Set audio effects",
                ),
            ))
        if invocation.command_id is CommandId.EDIT_SET_PROGRAM_AUDIO_LIMITER:
            payload = invocation.payload
            if not isinstance(payload, SetProgramAudioLimiterCommandPayload):
                raise AssertionError(
                    "Program limiter payload gate accepted invalid data"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            return self._project_edit_result(origin, session.editing.execute(
                ProjectEditRequest(
                    payload.expected,
                    (SetProgramAudioLimiterEdit(payload.limiter),),
                    "Set program audio limiter",
                ),
            ))
        if invocation.command_id in {
            CommandId.EDIT_SET_CLIP_SPEED,
            CommandId.EDIT_CREATE_FREEZE_FRAME,
        }:
            if b_projection is None:
                raise AssertionError(
                    "Clip time-map command requires a target projection"
                )
            payload = invocation.payload
            if isinstance(payload, CreateFreezeFrameCommandPayload):
                request_or_reason = _clip_freeze_edit_request(
                    b_projection, payload
                )
                if isinstance(request_or_reason, str):
                    return self._command_rejected(
                        origin,
                        WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                        workspace_snapshot=a,
                        target_snapshot=b,
                        details=(("reason", request_or_reason),),
                    )
                return self._project_edit_result(
                    origin,
                    self._workspace.get_project_session(
                        tab_id=origin.target.tab_id,
                        session_id=origin.target.session_id,
                    ).editing.execute(request_or_reason),
                )
            if isinstance(payload, SetClipSpeedCommandPayload):
                operation = SetClipSpeedEdit(payload.clip_id, payload.speed)
                name = "Set clip speed"
            else:
                raise AssertionError(
                    "Clip time-map command requires a time-map payload"
                )
            return self._project_edit_result(
                origin,
                self._workspace.get_project_session(
                    tab_id=origin.target.tab_id,
                    session_id=origin.target.session_id,
                ).editing.execute(
                    ProjectEditRequest(
                        b_projection.session.editing.version,
                        (operation,),
                        name,
                    )
                ),
            )
        if invocation.command_id in {
            CommandId.EDIT_SET_CLIP_TRANSFORM,
            CommandId.EDIT_SET_CLIP_OPACITY,
            CommandId.EDIT_SET_CLIP_MIRROR,
            CommandId.EDIT_SET_CLIP_BLEND_MODE,
        }:
            if b_projection is None:
                raise AssertionError(
                    "Clip compositing command requires a target projection"
                )
            request_or_reason = _clip_compositing_edit_request(
                b_projection, invocation.payload
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_SET_CLIPS_TRANSFORM:
            if b_projection is None:
                raise AssertionError(
                    "Batch Clip transform requires a target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, SetClipsTransformCommandPayload):
                raise AssertionError(
                    "Batch Clip transform payload gate accepted invalid data"
                )
            request_or_reason = _clip_batch_transform_edit_request(
                b_projection, payload
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_SET_CLIP_AUDIO_FADE:
            if b_projection is None:
                raise AssertionError(
                    "Clip audio fade command requires a target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, SetClipAudioFadeCommandPayload):
                raise AssertionError(
                    "Clip audio fade payload gate accepted invalid data"
                )
            request_or_reason = _clip_audio_fade_edit_request(
                b_projection, payload
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_SET_CLIP_COLOR:
            if b_projection is None:
                raise AssertionError(
                    "Clip color command requires a target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, SetClipColorCommandPayload):
                raise AssertionError("Clip color payload gate accepted invalid data")
            request_or_reason = _clip_color_edit_request(b_projection, payload)
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_SET_CLIP_LUT:
            if b_projection is None:
                raise AssertionError(
                    "Clip creative LUT command requires a target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, SetClipLutCommandPayload):
                raise AssertionError(
                    "Clip creative LUT payload gate accepted invalid data"
                )
            request_or_reason = _clip_lut_edit_request(b_projection, payload)
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id in {
            CommandId.EDIT_SET_SEQUENCE_COVER,
            CommandId.EDIT_CLEAR_SEQUENCE_COVER,
        }:
            if b_projection is None:
                raise AssertionError(
                    "Sequence cover command requires a target projection"
                )
            payload = invocation.payload
            if invocation.command_id is CommandId.EDIT_SET_SEQUENCE_COVER:
                if not isinstance(
                    payload, SetSequenceCoverFrameCommandPayload
                ):
                    raise AssertionError(
                        "Set Sequence cover payload gate accepted invalid data"
                    )
            elif not isinstance(
                payload, ClearSequenceCoverFrameCommandPayload
            ):
                raise AssertionError(
                    "Clear Sequence cover payload gate accepted invalid data"
                )
            request_or_reason = _sequence_cover_edit_request(
                b_projection, payload
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_APPLY_AI_CANDIDATE:
            if b_projection is None:
                raise AssertionError(
                    "AI candidate command requires a target projection"
                )
            payload = invocation.payload
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            current = b_projection.session.editing.version
            if isinstance(payload, ApplyAiIncrementalCandidatePayload):
                refusal = _incremental_candidate_refusal(
                    payload,
                    workspace_snapshot=b_projection,
                    target=origin.target,
                )
                if refusal is not None:
                    return self._command_rejected(
                        origin,
                        WorkspaceCommandRejectionCode.TARGET_STALE,
                        workspace_snapshot=a,
                        target_snapshot=b,
                        details=(
                            ("reason", "ai_candidate_stale"),
                            ("code", refusal),
                        ),
                    )
            elif not isinstance(payload, ApplyAiCandidateCommandPayload):
                raise AssertionError(
                    "AI candidate payload gate accepted invalid data"
                )
            if payload.request.expected != current:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.TARGET_STALE,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", "ai_candidate_stale"),),
                )
            result = session.editing.execute(payload.request)
            return self._project_edit_result(origin, result)
        if invocation.command_id in {
            CommandId.EDIT_SET_VIDEO_COLOR_INTERPRETATION,
            CommandId.EDIT_REMOVE_VIDEO_COLOR_INTERPRETATION,
        }:
            payload = invocation.payload
            if invocation.command_id is (
                CommandId.EDIT_SET_VIDEO_COLOR_INTERPRETATION
            ):
                if not isinstance(
                    payload, SetVideoColorInterpretationCommandPayload
                ):
                    raise AssertionError(
                        "Video color interpretation payload gate accepted "
                        "invalid data"
                    )
                operation: (
                    SetVideoColorInterpretationEdit
                    | RemoveVideoColorInterpretationEdit
                ) = SetVideoColorInterpretationEdit(payload.interpretation)
                name = "Set video color interpretation"
            else:
                if not isinstance(
                    payload, RemoveVideoColorInterpretationCommandPayload
                ):
                    raise AssertionError(
                        "Video color interpretation payload gate accepted "
                        "invalid data"
                    )
                operation = RemoveVideoColorInterpretationEdit(
                    payload.asset_id, payload.stream_id
                )
                name = "Remove video color interpretation"
            if b_projection is None:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", "target_project_closed"),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(
                ProjectEditRequest(
                    b_projection.session.editing.version,
                    (operation,),
                    name,
                )
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id in {
            CommandId.EDIT_ADD_CLIP_KEYFRAME,
            CommandId.EDIT_UPDATE_CLIP_KEYFRAME,
            CommandId.EDIT_MOVE_CLIP_KEYFRAME,
            CommandId.EDIT_SET_CLIP_KEYFRAME_INTERPOLATION,
            CommandId.EDIT_REMOVE_CLIP_KEYFRAME,
            CommandId.EDIT_RESET_CLIP_COMPOSITING,
            CommandId.EDIT_APPLY_CLIP_ANIMATION_PRESET,
        }:
            if b_projection is None:
                raise AssertionError(
                    "Clip keyframe command requires a target projection"
                )
            keyframe_request = _clip_keyframe_edit_request(
                b_projection, invocation.payload
            )
            if isinstance(keyframe_request, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", keyframe_request),),
                )
            keyframe_result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(keyframe_request)
            return self._project_edit_result(origin, keyframe_result)
        if invocation.command_id in {
            CommandId.EDIT_ADD_CLIP_EFFECT,
            CommandId.EDIT_SET_CLIP_EFFECT_PARAMS,
            CommandId.EDIT_SET_CLIP_EFFECT_RANGE,
            CommandId.EDIT_SET_CLIP_EFFECT_ENABLED,
            CommandId.EDIT_MOVE_CLIP_EFFECT,
            CommandId.EDIT_SET_CLIP_EFFECT_MASK,
            CommandId.EDIT_REMOVE_CLIP_EFFECT_MASK,
            CommandId.EDIT_RESET_CLIP_EFFECT_MASK,
            CommandId.EDIT_RESET_CLIP_EFFECT,
            CommandId.EDIT_REMOVE_CLIP_EFFECT,
        }:
            if b_projection is None:
                raise AssertionError(
                    "Clip effect command requires a target projection"
                )
            request_or_reason = _clip_effect_edit_request(
                b_projection, invocation.payload
            )
            if isinstance(request_or_reason, str):
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                    workspace_snapshot=a,
                    target_snapshot=b,
                    details=(("reason", request_or_reason),),
                )
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(request_or_reason)
            return self._project_edit_result(origin, result)
        if invocation.command_id in {
            CommandId.EDIT_ADD_TRANSITION,
            CommandId.EDIT_UPDATE_TRANSITION,
            CommandId.EDIT_DELETE_TRANSITION,
        }:
            payload = invocation.payload
            if isinstance(payload, AddTimelineTransitionCommandPayload):
                operations = (AddTimelineTransitionEdit(payload.transition),)
                name = "Add transition"
                transition_id = payload.transition.id
                expected = payload.expected
            elif isinstance(payload, UpdateTimelineTransitionCommandPayload):
                operations = (UpdateTimelineTransitionEdit(payload.transition),)
                name = "Update transition"
                transition_id = payload.transition.id
                expected = payload.expected
            elif isinstance(payload, DeleteTimelineTransitionCommandPayload):
                operations = (
                    RemoveTimelineTransitionEdit(payload.transition_id),
                )
                name = "Remove transition"
                transition_id = payload.transition_id
                expected = payload.expected
            else:
                raise AssertionError(
                    "Transition command payload gate accepted invalid data"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            if isinstance(
                payload,
                (
                    AddTimelineTransitionCommandPayload,
                    UpdateTimelineTransitionCommandPayload,
                ),
            ):
                observation = session.observe()
                version = observation.editing.version
                admission = payload.admission
                if (
                    observation.project is None
                    or payload.expected != version
                    or admission.project_id != version.project_id
                    or admission.project_revision != version.project_revision
                    or admission.scope.project_id != version.project_id
                    or admission.scope.session_id != version.session_id
                    or admission.scope.project_revision
                    != version.project_revision
                    or not transition_admission_is_current(
                        observation.project, admission
                    )
                ):
                    return self._owner_error(
                        origin,
                        CommandOwnerError(
                            "editing",
                            "transition_admission_stale",
                            "The transition admission is stale. Retry with "
                            "current media.",
                            details=(
                                ("reason", "transition_admission_stale"),
                                (
                                    "admission",
                                    payload.admission.digest,
                                ),
                            ),
                        ),
                    )
            return self._project_edit_result(
                origin,
                session.editing.execute(
                    ProjectEditRequest(
                        expected,
                        operations,
                        name,
                        impact_summary=(transition_id,),
                    )
                ),
            )
        if invocation.command_id in {
            CommandId.EDIT_RENAME_TRACK,
            CommandId.EDIT_REORDER_TRACK,
            CommandId.EDIT_ADD_TRACK,
            CommandId.EDIT_REMOVE_TRACK,
            CommandId.EDIT_SET_TRACK_LOCK,
            CommandId.EDIT_SET_TRACK_SYNC_LOCK,
            CommandId.EDIT_SET_MAIN_TRACK,
            CommandId.EDIT_SET_TRACK_MUTE,
            CommandId.EDIT_SET_TRACK_SOLO,
        }:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Track command requires an exact target projection"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            coordinator = TimelineEditCoordinator(project_session=session)
            expected = b_projection.session.editing.version
            if invocation.command_id is CommandId.EDIT_RENAME_TRACK:
                payload = invocation.payload
                if not isinstance(payload, RenameTrackCommandPayload):
                    raise AssertionError(
                        "Rename Track payload gate accepted an invalid value"
                    )
                result = coordinator.rename_track(
                    payload.track_id,
                    payload.new_name,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_REORDER_TRACK:
                payload = invocation.payload
                if not isinstance(payload, ReorderTrackCommandPayload):
                    raise AssertionError(
                        "Reorder Track payload gate accepted an invalid value"
                    )
                result = coordinator.reorder_track(
                    payload.track_id,
                    payload.target_ordinal,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_ADD_TRACK:
                payload = invocation.payload
                if not isinstance(payload, AddTrackCommandPayload):
                    raise AssertionError(
                        "Add Track payload gate accepted an invalid value"
                    )
                result = coordinator.add_track(
                    kind=payload.kind,
                    name=payload.name,
                    track_id=payload.track_id,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_REMOVE_TRACK:
                payload = invocation.payload
                if not isinstance(payload, RemoveTrackCommandPayload):
                    raise AssertionError(
                        "Remove Track payload gate accepted an invalid value"
                    )
                result = coordinator.remove_track(
                    payload.track_id,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_SET_TRACK_LOCK:
                payload = invocation.payload
                if not isinstance(payload, SetTrackLockCommandPayload):
                    raise AssertionError(
                        "Set Track Lock payload gate accepted an invalid value"
                    )
                result = coordinator.set_track_locked(
                    payload.track_id,
                    payload.locked,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_SET_MAIN_TRACK:
                payload = invocation.payload
                if not isinstance(payload, SetMainMediaTrackCommandPayload):
                    raise AssertionError(
                        "Set Main Track payload gate accepted an invalid value"
                    )
                result = coordinator.set_main_media_track(
                    payload.track_id,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_SET_TRACK_MUTE:
                payload = invocation.payload
                if not isinstance(payload, SetTrackMuteCommandPayload):
                    raise AssertionError(
                        "Set Track Mute payload gate accepted an invalid value"
                    )
                result = coordinator.set_track_mute(
                    payload.track_id,
                    payload.muted,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_SET_TRACK_SOLO:
                payload = invocation.payload
                if not isinstance(payload, SetTrackSoloCommandPayload):
                    raise AssertionError(
                        "Set Track Solo payload gate accepted an invalid value"
                    )
                result = coordinator.set_track_solo(
                    payload.track_id,
                    payload.soloed,
                    expected=expected,
                )
            else:
                payload = invocation.payload
                if not isinstance(
                    payload, SetTrackSyncLockCommandPayload
                ):
                    raise AssertionError(
                        "Set Track Sync Lock payload gate accepted an invalid value"
                    )
                result = coordinator.set_track_sync_locked(
                    payload.track_id,
                    payload.sync_locked,
                    expected=expected,
                )
            return self._project_edit_result(origin, result)
        if invocation.command_id in {
            CommandId.EDIT_ADD_MARKER,
            CommandId.EDIT_MOVE_MARKER,
            CommandId.EDIT_RENAME_MARKER,
            CommandId.EDIT_RECOLOR_MARKER,
            CommandId.EDIT_DELETE_MARKER,
        }:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Marker command requires an exact target projection"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            coordinator = TimelineEditCoordinator(project_session=session)
            expected = b_projection.session.editing.version
            payload = invocation.payload
            if invocation.command_id is CommandId.EDIT_ADD_MARKER:
                if not isinstance(payload, AddMarkerCommandPayload):
                    raise AssertionError(
                        "Add marker payload gate accepted an invalid value"
                    )
                result = coordinator.add_sequence_marker(
                    time=payload.time,
                    name=payload.name,
                    color=payload.color,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_MOVE_MARKER:
                if not isinstance(payload, MoveMarkerCommandPayload):
                    raise AssertionError(
                        "Move marker payload gate accepted an invalid value"
                    )
                result = coordinator.move_sequence_marker(
                    payload.marker_id,
                    payload.new_time,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_RENAME_MARKER:
                if not isinstance(payload, RenameMarkerCommandPayload):
                    raise AssertionError(
                        "Rename marker payload gate accepted an invalid value"
                    )
                result = coordinator.rename_sequence_marker(
                    payload.marker_id,
                    payload.new_name,
                    expected=expected,
                )
            elif invocation.command_id is CommandId.EDIT_RECOLOR_MARKER:
                if not isinstance(payload, RecolorMarkerCommandPayload):
                    raise AssertionError(
                        "Recolor marker payload gate accepted an invalid value"
                    )
                result = coordinator.recolor_sequence_marker(
                    payload.marker_id,
                    payload.new_color,
                    expected=expected,
                )
            else:
                if not isinstance(payload, DeleteMarkerCommandPayload):
                    raise AssertionError(
                        "Delete marker payload gate accepted an invalid value"
                    )
                result = coordinator.delete_sequence_marker(
                    payload.marker_id,
                    expected=expected,
                )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_APPLY_PROGRAM_SETTINGS:
            if b_projection is None or b is None:
                raise AssertionError("Program Settings command requires a target projection")
            payload = invocation.payload
            if not isinstance(payload, ProgramSettings):
                raise AssertionError("Program Settings payload gate accepted an invalid value")
            result = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            ).editing.execute(
                ProjectEditRequest(
                    expected=b_projection.session.editing.version,
                    operations=(
                        _program_settings_operation(
                            b_projection.session.project, payload
                        ),
                    ),
                    name="Change Program Settings",
                    impact_summary=("program_settings",),
                    origin=ProjectMutationOrigin.MANUAL,
                    transaction_id=None,
                )
            )
            return self._program_settings_edit_result(origin, result, a, b)
        if invocation.command_id is CommandId.EDIT_APPEND:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Append command requires an exact target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, AppendCommandPayload):
                raise AssertionError(
                    "Append command payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            coordinator = TimelineEditCoordinator(project_session=session)
            expected = b_projection.session.editing.version
            result = coordinator.append(
                request=payload.request,
                expected=expected,
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_INSERT:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Insert command requires an exact target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, InsertCommandPayload):
                raise AssertionError(
                    "Insert command payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            coordinator = TimelineEditCoordinator(project_session=session)
            expected = b_projection.session.editing.version
            result = coordinator.insert(
                request=payload.request,
                record_time=payload.record_time,
                new_tracks=payload.new_tracks,
                expected=expected,
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_OVERWRITE:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Overwrite command requires an exact target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, OverwriteCommandPayload):
                raise AssertionError(
                    "Overwrite command payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            coordinator = TimelineEditCoordinator(project_session=session)
            expected = b_projection.session.editing.version
            result = coordinator.overwrite(
                request=payload.request,
                record_time=payload.record_time,
                expected=expected,
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id is CommandId.EDIT_PLACE:
            if b_projection is None or origin.target is None:
                raise AssertionError(
                    "Place command requires an exact target projection"
                )
            payload = invocation.payload
            if not isinstance(payload, PlaceCommandPayload):
                raise AssertionError(
                    "Place command payload gate accepted an invalid value"
                )
            session = self._workspace.get_project_session(
                tab_id=origin.target.tab_id,
                session_id=origin.target.session_id,
            )
            coordinator = TimelineEditCoordinator(project_session=session)
            expected = b_projection.session.editing.version
            result = coordinator.place(
                request=payload.request,
                at=payload.at,
                new_tracks=payload.new_tracks,
                expected=expected,
                magnetic=payload.magnetic,
                import_assets=payload.assets,
                name=payload.name or "Add clip at position",
            )
            return self._project_edit_result(origin, result)
        if invocation.command_id in {
            CommandId.PLAYBACK_TOGGLE,
            CommandId.PLAYBACK_BEGIN,
            CommandId.PLAYBACK_RETRY,
        }:
            if origin.target is None:
                raise AssertionError("Preview command requires an exact target")
            runtime = self._preview_runtimes.get(origin.target.tab_id)
            if runtime is None:
                raise RuntimeError("Enabled Preview command has no bound runtime")
            before = runtime.observe_preview()
            if not _preview_observation_matches_target(before, origin.target):
                raise RuntimeError("Preview runtime correlation is stale")
            observation, error = runtime.invoke_preview(invocation.command_id)
            if not _preview_observation_matches_target(observation, origin.target):
                raise RuntimeError("Preview owner returned cross-runtime state")
            self._projection.publish_preview(observation)
            if error is not None:
                return self._owner_error(
                    origin,
                    CommandOwnerError(
                        "preview",
                        error.code,
                        error.message,
                        phase=error.kind.value,
                    ),
                )
            return WorkspaceCommandResult(
                CommandResultStatus.EXECUTED,
                origin.command_id,
                origin,
                self.snapshot(),
                target_snapshot=_snapshot_for_origin(self, origin),
            )
        if invocation.command_id in {
            CommandId.EXPORT_CANCEL,
            CommandId.EXPORT_RETRY,
        }:
            if origin.target is None:
                raise AssertionError("Export command requires an exact target")
            runtime = self._export_runtimes.get(origin.target.tab_id)
            if runtime is None:
                raise RuntimeError("Enabled Export command has no bound runtime")
            before = runtime.observe_export()
            if not _export_observation_matches_target(before, origin.target):
                raise RuntimeError("Export runtime correlation is stale")
            if invocation.command_id is CommandId.EXPORT_CANCEL:
                observation, job_id, error = runtime.cancel_export()
                self._projection.publish_export(observation)
                if error is not None:
                    return self._owner_error(origin, error)
                return self._export_pending_result(origin, job_id)
            return self._launch_export_retry(origin, runtime, invocation.payload)
        if invocation.command_id in _EFFECT_COMMANDS:
            return self._effect_required(origin, a, b, b_projection)
        raise AssertionError(
            "Enabled command definition has no product dispatch implementation"
        )

    def continue_pending(
        self,
        *,
        continuation: WorkspaceCommandContinuation,
        payload: ResumePayload,
    ) -> WorkspaceCommandResult:
        if not isinstance(continuation, WorkspaceCommandContinuation):
            raise TypeError("continuation must be a WorkspaceCommandContinuation")
        with self._lock:
            pending = self._continuations.get(continuation.token)
            rejection = self._continuation_gate(continuation, payload, pending)
            if rejection is not None:
                return rejection
            if pending is None:
                raise AssertionError("continuation gate accepted a missing record")
            if isinstance(payload, CommandDialogCancelledPayload):
                pending.state = _ContinuationState.CONSUMED
                return WorkspaceCommandResult(
                    CommandResultStatus.DIALOG_CANCELLED,
                    continuation.origin.command_id,
                    continuation.origin,
                    self.snapshot(),
                    target_snapshot=_snapshot_for_origin(self, continuation.origin),
                )
            side_return = self._claim_side_return(pending, payload)
            if not side_return:
                pending.state = _ContinuationState.IN_FLIGHT
        try:
            if isinstance(payload, ContinueWorkspaceLifecycleRequest):
                lifecycle = self._workspace.continue_lifecycle(payload)
            elif isinstance(payload, ExportStartCommandPayload):
                origin = pending.wrapper.origin
                if origin.target is None:
                    raise AssertionError("Export Start continuation lost its target")
                runtime = self._export_runtimes.get(origin.target.tab_id)
                if runtime is None:
                    raise RuntimeError("Enabled Export Start has no bound runtime")
                result = self._launch_export_start(origin, runtime, payload)
                with self._lock:
                    pending.state = _ContinuationState.CONSUMED
                return result
            else:
                lifecycle = self._resume_target_dialog(pending.wrapper.origin, payload)
        except BaseException as error:
            with self._lock:
                if side_return:
                    pending.side_return_in_flight = False
                else:
                    pending.state = _ContinuationState.QUARANTINED
            origin = pending.wrapper.origin
            if not isinstance(payload, ExportStartCommandPayload):
                self._observe_workspace_caught_exception(
                    origin=origin,
                    code="workspace_continuation_dispatch_failed",
                    phase="continuation_dispatch",
                    lifecycle="available" if side_return else "quarantined",
                    exception=error,
                    continuation_id=continuation.token,
                    operation_id=pending.operation_id,
                )
            return self._owner_error(
                origin,
                CommandOwnerError(
                    "workspace",
                    "workspace_continuation_dispatch_failed",
                    "Workspace continuation dispatch failed",
                    phase="continuation_dispatch",
                ),
            )
        with self._lock:
            if side_return:
                pending.side_return_in_flight = False
            if (
                not side_return
                and lifecycle.status is WorkspaceLifecycleResultStatus.REJECTED
                and pending.inner is None
                and pending.wrapper.dialog_id is not None
                and not isinstance(lifecycle.error, ProjectFormatError)
            ):
                pending.state = _ContinuationState.AVAILABLE
                self._observe_workspace_operation_failure(
                    pending.wrapper.origin,
                    lifecycle,
                    continuation_id=continuation.token,
                )
                return self._dialog_retry_result(pending, lifecycle)
            continuation_out = self._finish_continuation(pending, lifecycle, side_return)
        return self._lifecycle_result(
            pending.wrapper.origin,
            lifecycle,
            continuation=continuation_out,
            diagnostic_continuation_id=continuation.token,
            register_continuation=False,
        )

    def _dialog_required(
        self,
        origin: WorkspaceCommandOrigin,
        workspace_snapshot: WorkspaceCommandStateSnapshot,
        target_snapshot: CommandStateSnapshot | None,
    ) -> WorkspaceCommandResult:
        definition = _COMMAND_REGISTRY[origin.command_id]
        dialog_kind = _TARGET_DIALOG_KINDS[origin.command_id]
        dialog_id = uuid4().hex
        wrapper = WorkspaceCommandContinuation(
            token=uuid4().hex,
            kind="target_dialog",
            origin=origin,
            payload_family=definition.resume_payload_family,
            dialog_id=dialog_id,
            dialog_kind=dialog_kind,
        )
        positive_types = tuple(
            payload_type
            for payload_type in definition.resume_payload_types
            if payload_type
            not in (CommandDialogCancelledPayload, ContinueWorkspaceLifecycleRequest)
        )
        self._continuations[wrapper.token] = _PendingContinuation(
            wrapper,
            _ContinuationState.AVAILABLE,
            positive_types,
        )
        request = CommandDialogRequest(dialog_id, dialog_kind, origin)
        return WorkspaceCommandResult(
            CommandResultStatus.DIALOG_REQUIRED,
            origin.command_id,
            origin,
            workspace_snapshot,
            target_snapshot=target_snapshot,
            dialog_request=request,
            continuation=wrapper,
        )

    def _dialog_retry_result(
        self,
        pending: _PendingContinuation,
        lifecycle: WorkspaceLifecycleResult,
    ) -> WorkspaceCommandResult:
        wrapper = pending.wrapper
        request = CommandDialogRequest(
            wrapper.dialog_id or "",
            wrapper.dialog_kind or CommandDialogKind.WORKSPACE_LIFECYCLE,
            wrapper.origin,
        )
        return WorkspaceCommandResult(
            CommandResultStatus.DIALOG_REQUIRED,
            wrapper.origin.command_id,
            wrapper.origin,
            self.snapshot(),
            target_snapshot=_snapshot_for_origin(self, wrapper.origin),
            dialog_request=request,
            continuation=wrapper,
            operation_error=_workspace_operation_error(lifecycle.error),
            owner_error=_owner_error_from_lifecycle(lifecycle.error),
        )

    def _effect_required(
        self,
        origin: WorkspaceCommandOrigin,
        workspace_snapshot: WorkspaceCommandStateSnapshot,
        target_snapshot: CommandStateSnapshot | None,
        projection: _TabProjection | None,
    ) -> WorkspaceCommandResult:
        previous = self._effects.get(origin.invocation_id)
        if previous is not None:
            if previous.origin != origin:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.TARGET_FORBIDDEN,
                    details=(("reason", "invocation_id_reused"),),
                )
            issuance = previous
        else:
            kind = _EFFECT_KINDS[origin.command_id]
            target_visible: bool | None = None
            output_path: Path | None = None
            if kind is CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE:
                if projection is None:
                    raise AssertionError("export panel effect requires target projection")
                target_visible = not projection.interaction.export_panel_visible
            elif kind is CommandShellEffectKind.OPEN_OUTPUT:
                if projection is None or projection.export is None:
                    raise AssertionError("Open Output requires fresh Export observation")
                output_path = Path(projection.export.output_path or "")
            effect = CommandShellEffect(
                uuid4().hex,
                kind,
                origin,
                target_visible=target_visible,
                output_path=output_path,
            )
            issuance = _EffectIssuance(
                origin,
                effect,
                workspace_snapshot,
                target_snapshot,
            )
            self._effects[origin.invocation_id] = issuance
        return WorkspaceCommandResult(
            CommandResultStatus.EFFECT_REQUIRED,
            origin.command_id,
            origin,
            issuance.workspace_snapshot,
            target_snapshot=issuance.target_snapshot,
            shell_effect=issuance.effect,
        )

    def _lifecycle_result(
        self,
        origin: WorkspaceCommandOrigin,
        lifecycle: WorkspaceLifecycleResult,
        *,
        continuation: WorkspaceCommandContinuation | None = None,
        diagnostic_continuation_id: str | None = None,
        register_continuation: bool = True,
    ) -> WorkspaceCommandResult:
        workspace_snapshot = self.snapshot()
        target_snapshot = _snapshot_for_origin(self, origin)
        self._observe_workspace_operation_failure(
            origin,
            lifecycle,
            continuation_id=diagnostic_continuation_id,
        )
        if (
            origin.command_id is CommandId.APPLICATION_EXIT
            and lifecycle.workspace_state.status is WorkspaceStatus.CLOSED
        ):
            return self._effect_required(
                origin,
                workspace_snapshot,
                target_snapshot,
                None,
            )
        if lifecycle.status is WorkspaceLifecycleResultStatus.PENDING:
            kind = _command_pending_kind(lifecycle)
            pending = WorkspaceCommandPending(kind, operation_id=lifecycle.operation_id)
            if register_continuation:
                continuation = self._register_lifecycle_continuation(origin, lifecycle)
            dialog_request = None
            if kind is WorkspaceCommandPendingKind.LIFECYCLE_DECISION:
                if continuation is None:
                    raise AssertionError("decision pending requires Router continuation")
                dialog_request = CommandDialogRequest(
                    continuation.dialog_id or "",
                    CommandDialogKind.WORKSPACE_LIFECYCLE,
                    origin,
                    lifecycle_result=lifecycle,
                )
            elif continuation is not None and origin.command_id is not CommandId.APPLICATION_EXIT:
                raise AssertionError("only Exit child-terminal pending may expose Return")
            return WorkspaceCommandResult(
                CommandResultStatus.PENDING,
                origin.command_id,
                origin,
                workspace_snapshot,
                target_snapshot=target_snapshot,
                lifecycle_result=lifecycle,
                pending=pending,
                dialog_request=dialog_request,
                continuation=continuation,
                operation_error=_workspace_operation_error(lifecycle.error),
                owner_error=_owner_error_from_lifecycle(lifecycle.error),
            )
        if lifecycle.status is WorkspaceLifecycleResultStatus.REJECTED:
            error = lifecycle.error
            return WorkspaceCommandResult(
                CommandResultStatus.OWNER_ERROR,
                origin.command_id,
                origin,
                workspace_snapshot,
                target_snapshot=target_snapshot,
                operation_error=_workspace_operation_error(error),
                owner_error=_owner_error_from_lifecycle(error),
            )
        if lifecycle.status is WorkspaceLifecycleResultStatus.CANCELLED:
            return WorkspaceCommandResult(
                CommandResultStatus.DIALOG_CANCELLED,
                origin.command_id,
                origin,
                workspace_snapshot,
                target_snapshot=target_snapshot,
            )
        return WorkspaceCommandResult(
            CommandResultStatus.EXECUTED,
            origin.command_id,
            origin,
            workspace_snapshot,
            target_snapshot=target_snapshot,
            lifecycle_result=lifecycle,
        )

    def _publish_split_selection(
        self,
        origin: WorkspaceCommandOrigin,
        request: ProjectEditRequest,
    ) -> None:
        """Publish the documented post-Split selection to the owner.

        TE-REQ-051: the left side keeps the original identity as primary and the
        new right-side result is jointly highlighted. The right identity is
        generated by Core during the committed transaction, so it is resolved
        from the fresh Project rather than pre-allocated by the caller.
        """
        operation = request.operations[0]
        if not isinstance(operation, (SplitClipEdit, SplitClipEdit)):
            return
        session = self._workspace.get_project_session(
            tab_id=origin.target.tab_id,
            session_id=origin.target.session_id,
        )
        selection = _split_result_selection(
            session.observe().project,
            operation,
        )
        if selection is None:
            return
        selected_clip_ids, primary_clip_id = selection
        self._projection.update_interaction(
            target=origin.target,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=primary_clip_id,
        )

    def _publish_clip_paste_selection(
        self,
        origin: WorkspaceCommandOrigin,
        commit: _ClipPasteCommit,
    ) -> None:
        """Select the new copies after a successful Paste/Duplicate.

        TE-REQ-051: the committed result is selected so the user can edit the
        copy immediately; the copied primary stays primary. Playhead and
        viewport are untouched because the paste time already came from the
        reached playhead.
        """

        self._projection.update_interaction(
            target=origin.target,
            selected_clip_ids=commit.clip_ids,
            primary_clip_id=commit.primary_clip_id,
        )

    def _normalize_interaction_selection_for(
        self,
        origin: WorkspaceCommandOrigin,
    ) -> None:
        """Normalize the live selection against the accepted Project once.

        Only the tabs' published selection is read, so a committed edit does not
        rebuild the command matrix just to drop a stale Clip identity.
        """

        target = origin.target
        if target is None:
            return
        try:
            selection = self._projection.live_selection(
                tab_id=target.tab_id,
                session_id=target.session_id,
                runtime_id=target.runtime_id,
                runtime_generation=target.runtime_generation,
            )
        except RuntimeError:
            return
        if selection is None:
            return
        self._normalize_interaction_selection(origin, selection)

    def _normalize_interaction_selection(
        self,
        origin: WorkspaceCommandOrigin,
        current: SelectionSummary | None,
    ) -> None:
        """Drop selection ids the accepted Project no longer contains.

        TE-REQ-026 / `TE-REQ-051`: the selection must always name Clips of the
        accepted Project, so an edit that removes or replaces identity (Delete,
        Overwrite, Detach, Paste, Split, Undo/Redo) is followed by a prune in the
        Router owner. Still-valid multi-select members and their primary are
        kept; the render layer never keeps a second copy of this rule.
        """
        if current is None:
            return
        session = self._workspace.get_project_session(
            tab_id=origin.target.tab_id,
            session_id=origin.target.session_id,
        )
        normalized = _normalize_selection_for_links(
            session.observe().project,
            current,
        )
        if normalized is None:
            return
        selected_clip_ids, primary_clip_id = normalized
        if (
            selected_clip_ids == current.selected_clip_ids
            and primary_clip_id == current.primary_clip_id
        ):
            return
        try:
            self._projection.update_interaction(
                target=origin.target,
                selected_clip_ids=selected_clip_ids,
                primary_clip_id=primary_clip_id,
            )
        except (RuntimeError, ValueError):
            # A tab that went stale between the commit and this prune keeps its
            # published selection; the next interaction publication rebuilds it.
            return

    def _project_edit_result(
        self,
        origin: WorkspaceCommandOrigin,
        result: ProjectEditResult,
    ) -> WorkspaceCommandResult:
        if result.status is ProjectEditStatus.COMMITTED:
            # Any accepted Project edit can change the Clip set the interaction
            # still names (Delete, Overwrite, Detach, Paste/Duplicate, Split,
            # Undo/Redo). The Router owns that normalization so no command
            # target, Timeline projection, overlay or render refresh keeps
            # naming a Clip the accepted Project no longer contains; the render
            # layer never prunes its own copy of the selection.
            self._normalize_interaction_selection_for(origin)
        status = (
            CommandResultStatus.OWNER_ERROR
            if result.status is ProjectEditStatus.REJECTED
            else CommandResultStatus.EXECUTED
        )
        owner_error = None
        if result.error is not None:
            details: list[tuple[str, str]] = []
            cause = result.error.cause_code or result.error.details.get("core_code")
            if isinstance(cause, str):
                details.append(("cause_code", cause))
            owner_error = CommandOwnerError(
                "editing",
                result.error.code.value,
                result.error.message,
                phase="execute",
                details=tuple(details),
            )
        return WorkspaceCommandResult(
            status,
            origin.command_id,
            origin,
            self.snapshot(),
            target_snapshot=_snapshot_for_origin(self, origin),
            project_edit_result=(None if owner_error is not None else result),
            owner_error=owner_error,
        )

    def _program_settings_edit_result(
        self,
        origin: WorkspaceCommandOrigin,
        result: ProjectEditResult,
        fallback_workspace_snapshot: WorkspaceCommandStateSnapshot,
        fallback_target_snapshot: CommandStateSnapshot,
    ) -> WorkspaceCommandResult:
        if not isinstance(result, ProjectEditResult):
            raise TypeError("ProjectEditSession.execute returned an invalid result")
        if result.status not in {
            ProjectEditStatus.COMMITTED,
            ProjectEditStatus.NO_OP,
            ProjectEditStatus.REJECTED,
        }:
            raise RuntimeError(
                "Program Settings owner returned a forbidden ProjectEditStatus"
            )
        try:
            workspace_snapshot = self.snapshot()
            target_snapshot = _snapshot_for_origin(self, origin)
        except Exception as error:
            if result.status is not ProjectEditStatus.COMMITTED:
                raise
            workspace_snapshot = fallback_workspace_snapshot
            target_snapshot = fallback_target_snapshot
            observer = self._local_diagnostics_observer
            if observer is not None:
                version = result.observation.version
                target = origin.target
                if target is None:
                    raise AssertionError(
                        "Program Settings diagnostics requires an exact command origin"
                    )
                observer._observe_workspace_projection_degraded(
                    source="workspace",
                    category="workspace_projection_degraded",
                    code="program_settings_projection_refresh_failed",
                    phase="program_settings_projection_refresh",
                    lifecycle="committed",
                    origin="workspace_command_router",
                    operation_id=origin.invocation_id,
                    workspace_id=origin.workspace_id,
                    workspace_revision=fallback_workspace_snapshot.workspace_revision,
                    command=origin.command_id.value,
                    tab_id=target.tab_id,
                    session_id=target.session_id,
                    runtime_id=target.runtime_id,
                    runtime_generation=target.runtime_generation,
                    project_id=version.project_id,
                    project_revision=version.project_revision,
                    command_revision=fallback_target_snapshot.command_revision,
                    exception=error,
                )
        return WorkspaceCommandResult(
            CommandResultStatus.EXECUTED,
            origin.command_id,
            origin,
            workspace_snapshot,
            target_snapshot=target_snapshot,
            project_edit_result=result,
        )

    def _owner_error(
        self,
        origin: WorkspaceCommandOrigin,
        error: CommandOwnerError,
    ) -> WorkspaceCommandResult:
        return WorkspaceCommandResult(
            CommandResultStatus.OWNER_ERROR,
            origin.command_id,
            origin,
            self.snapshot(),
            target_snapshot=_snapshot_for_origin(self, origin),
            owner_error=error,
        )

    def _launch_export_start(
        self,
        origin: WorkspaceCommandOrigin,
        runtime: _ExportCommandRuntime,
        payload: ExportStartCommandPayload,
    ) -> WorkspaceCommandResult:
        return self._launch_export(origin, runtime, payload=payload)

    def _launch_export_retry(
        self,
        origin: WorkspaceCommandOrigin,
        runtime: _ExportCommandRuntime,
        payload: ExportStartCommandPayload | None,
    ) -> WorkspaceCommandResult:
        return self._launch_export(origin, runtime, payload=payload, is_retry=True)

    def _launch_export(
        self,
        origin: WorkspaceCommandOrigin,
        runtime: _ExportCommandRuntime,
        *,
        payload: ExportStartCommandPayload | None,
        is_retry: bool = False,
    ) -> WorkspaceCommandResult:
        target = origin.target
        if target is None:
            raise AssertionError("Export launch requires an exact target")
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
            if error.code is WorkspaceOperationErrorCode.EXPORT_SLOT_OCCUPIED:
                if is_retry:
                    return self._command_rejected(
                        origin,
                        WorkspaceCommandRejectionCode.POLICY_BLOCKED,
                        details=(
                            (
                                "reason_code",
                                CommandReasonCode.EXPORT_SLOT_BUSY.value,
                            ),
                        ),
                    )
                # A delivery start while another tab holds the single global
                # export slot freezes and queues instead of being rejected.
                assert payload is not None
                queued_observation, task_id, owner_error = (
                    runtime.enqueue_export(payload)
                )
                self._projection.publish_export(queued_observation)
                if owner_error is not None:
                    return self._owner_error(origin, owner_error)
                if task_id is None:
                    raise RuntimeError(
                        "Queued delivery launch returned no task identity"
                    )
                return WorkspaceCommandResult(
                    CommandResultStatus.EXECUTED,
                    origin.command_id,
                    origin,
                    self.snapshot(),
                    target_snapshot=_snapshot_for_origin(self, origin),
                )
            if error.code is WorkspaceOperationErrorCode.OPERATION_STALE:
                return self._command_rejected(
                    origin,
                    WorkspaceCommandRejectionCode.TARGET_STALE,
                )
            raise
        try:
            observation, job_id, error = (
                runtime.retry_export(payload)
                if is_retry
                else runtime.start_export(payload)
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
        if not _export_observation_matches_target(observation, target):
            raise RuntimeError("Export owner returned cross-runtime state")
        self._projection.publish_export(observation)
        if job_id is None:
            self._workspace._release_unbound_export_slot(
                lease_id=lease_id,
                tab_id=target.tab_id,
                session_id=target.session_id,
                runtime_id=target.runtime_id,
                runtime_generation=target.runtime_generation,
            )
            if error is None:
                raise RuntimeError("Export launch failed without a typed owner error")
            return self._owner_error(origin, error)
        self._workspace._bind_export_slot_job(
            lease_id=lease_id,
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
            job_id=job_id,
        )
        runtime.commit_export_launch(lease_id, job_id)
        if error is not None:
            raise RuntimeError("A launched Export job cannot return a synchronous error")
        return self._export_pending_result(origin, job_id)

    def _export_pending_result(
        self,
        origin: WorkspaceCommandOrigin,
        job_id: EntityId,
    ) -> WorkspaceCommandResult:
        return WorkspaceCommandResult(
            CommandResultStatus.PENDING,
            origin.command_id,
            origin,
            self.snapshot(),
            target_snapshot=_snapshot_for_origin(self, origin),
            pending=WorkspaceCommandPending(
                WorkspaceCommandPendingKind.EXPORT_JOB,
                job_id=job_id,
            ),
        )

    def _command_rejected(
        self,
        origin: WorkspaceCommandOrigin,
        code: WorkspaceCommandRejectionCode,
        *,
        workspace_snapshot: WorkspaceCommandStateSnapshot | None = None,
        target_snapshot: CommandStateSnapshot | None = None,
        details: tuple[tuple[str, str], ...] = (),
    ) -> WorkspaceCommandResult:
        return WorkspaceCommandResult(
            (
                CommandResultStatus.COMMAND_STATE_STALE
                if code is WorkspaceCommandRejectionCode.TARGET_STALE
                else CommandResultStatus.REJECTED
            ),
            origin.command_id,
            origin,
            workspace_snapshot or self.snapshot(),
            target_snapshot=target_snapshot,
            command_rejection=WorkspaceCommandRejection(
                code,
                origin.command_id,
                origin,
                details,
            ),
        )

    def _continuation_rejected(
        self,
        continuation: WorkspaceCommandContinuation,
        code: WorkspaceContinuationRejectionCode,
        *,
        details: tuple[tuple[str, str], ...] = (),
    ) -> WorkspaceCommandResult:
        return WorkspaceCommandResult(
            CommandResultStatus.REJECTED,
            continuation.origin.command_id,
            continuation.origin,
            self.snapshot(),
            target_snapshot=_snapshot_for_origin(self, continuation.origin),
            continuation_rejection=WorkspaceContinuationRejection(
                code,
                continuation.origin.command_id,
                continuation.origin,
                details,
            ),
        )

    def _continuation_gate(
        self,
        supplied: WorkspaceCommandContinuation,
        payload: ResumePayload,
        pending: _PendingContinuation | None,
    ) -> WorkspaceCommandResult | None:
        if pending is None:
            return self._continuation_rejected(
                supplied, WorkspaceContinuationRejectionCode.UNKNOWN
            )
        canonical = pending.wrapper
        if supplied.origin.command_id is not canonical.origin.command_id:
            code = WorkspaceContinuationRejectionCode.CROSS_COMMAND
        elif supplied.origin.purpose != canonical.origin.purpose:
            code = WorkspaceContinuationRejectionCode.CROSS_PURPOSE
        elif supplied.origin.target != canonical.origin.target:
            code = WorkspaceContinuationRejectionCode.CROSS_TAB
        elif supplied != canonical:
            code = WorkspaceContinuationRejectionCode.MISMATCH
        elif pending.state in {
            _ContinuationState.CONSUMED,
            _ContinuationState.RETIRED,
            _ContinuationState.QUARANTINED,
        }:
            code = WorkspaceContinuationRejectionCode.CONSUMED
        elif pending.state is _ContinuationState.IN_FLIGHT and not _is_exit_side_return(
            self, pending, payload
        ):
            code = WorkspaceContinuationRejectionCode.CONSUMED
        elif (
            isinstance(payload, ContinueWorkspaceLifecycleRequest)
            and pending.inner is not None
            and payload.continuation != pending.inner
            and not _current_exit_return_matches(self, pending, payload)
        ):
            code = WorkspaceContinuationRejectionCode.MISMATCH
        elif not _valid_resume_payload(self, pending, payload):
            code = WorkspaceContinuationRejectionCode.PAYLOAD_INVALID
        elif canonical.dialog_id is not None and isinstance(
            payload, CommandDialogCancelledPayload
        ) and (
            payload.dialog_id != canonical.dialog_id
            or payload.dialog_kind is not canonical.dialog_kind
        ):
            code = WorkspaceContinuationRejectionCode.MISMATCH
        elif not _continuation_origin_is_live(self, pending):
            code = (
                WorkspaceContinuationRejectionCode.ORIGIN_CLOSED
                if canonical.origin.target is not None
                and self._projection.snapshot_for(
                    tab_id=canonical.origin.target.tab_id,
                    session_id=canonical.origin.target.session_id,
                    runtime_id=canonical.origin.target.runtime_id,
                    runtime_generation=canonical.origin.target.runtime_generation,
                )
                is None
                else WorkspaceContinuationRejectionCode.ORIGIN_STALE
            )
        else:
            return None
        return self._continuation_rejected(supplied, code)

    def _claim_side_return(
        self,
        pending: _PendingContinuation,
        payload: ResumePayload,
    ) -> bool:
        if not _is_exit_side_return(self, pending, payload):
            return False
        if pending.side_return_in_flight or pending.side_return_attempted:
            return False
        pending.side_return_in_flight = True
        pending.side_return_attempted = True
        return True

    def _finish_continuation(
        self,
        pending: _PendingContinuation,
        lifecycle: WorkspaceLifecycleResult,
        side_return: bool,
    ) -> WorkspaceCommandContinuation | None:
        if side_return:
            return None
        if (
            pending.wrapper.origin.command_id is CommandId.APPLICATION_EXIT
            and lifecycle.status is WorkspaceLifecycleResultStatus.REJECTED
            and _lifecycle_continuation(lifecycle) == pending.inner
        ):
            pending.state = _ContinuationState.AVAILABLE
            return None
        if (
            pending.wrapper.origin.command_id is CommandId.APPLICATION_EXIT
            and lifecycle.status is WorkspaceLifecycleResultStatus.PENDING
        ):
            inner = _lifecycle_continuation(lifecycle)
            if inner is not None:
                if (
                    lifecycle.pending_kind
                    is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
                ):
                    pending.state = _ContinuationState.CONSUMED
                    return self._register_lifecycle_continuation(
                        pending.wrapper.origin,
                        lifecycle,
                    )
                wrapper = WorkspaceCommandContinuation(
                    pending.wrapper.token,
                    inner.kind.value,
                    pending.wrapper.origin,
                    "ContinueWorkspaceLifecycleRequest",
                )
                pending.wrapper = wrapper
                pending.inner = inner
                pending.operation_id = lifecycle.operation_id
                pending.state = _ContinuationState.AVAILABLE
                return wrapper
        pending.state = _ContinuationState.CONSUMED
        if lifecycle.status is not WorkspaceLifecycleResultStatus.PENDING:
            return None
        return self._register_lifecycle_continuation(pending.wrapper.origin, lifecycle)

    def _register_lifecycle_continuation(
        self,
        origin: WorkspaceCommandOrigin,
        lifecycle: WorkspaceLifecycleResult,
    ) -> WorkspaceCommandContinuation | None:
        inner = _lifecycle_continuation(lifecycle)
        if inner is None:
            return None
        dialog_id = None
        dialog_kind = None
        if lifecycle.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED:
            dialog_id = uuid4().hex
            dialog_kind = CommandDialogKind.WORKSPACE_LIFECYCLE
        wrapper = WorkspaceCommandContinuation(
            uuid4().hex,
            inner.kind.value,
            origin,
            "ContinueWorkspaceLifecycleRequest",
            dialog_id=dialog_id,
            dialog_kind=dialog_kind,
        )
        self._continuations[wrapper.token] = _PendingContinuation(
            wrapper,
            _ContinuationState.AVAILABLE,
            (ContinueWorkspaceLifecycleRequest,),
            inner=inner,
            operation_id=lifecycle.operation_id,
        )
        return wrapper

    def _resume_target_dialog(
        self,
        origin: WorkspaceCommandOrigin,
        payload: ResumePayload,
    ) -> WorkspaceLifecycleResult:
        if origin.command_id is CommandId.DOCUMENT_NEW and isinstance(
            payload, NewWorkspaceProjectRequest
        ):
            return self._workspace.new_project(payload)
        if origin.command_id is CommandId.DOCUMENT_OPEN and isinstance(
            payload, OpenWorkspaceProjectRequest
        ):
            return self._workspace.open_project(payload)
        if origin.command_id is CommandId.DOCUMENT_SAVE_AS and isinstance(
            payload, SaveWorkspaceProjectAsRequest
        ):
            return self._workspace.save_project_as(payload)
        raise TypeError("resume payload does not match target dialog purpose")


_TARGET_DIALOGS = {
    CommandId.DOCUMENT_NEW,
    CommandId.DOCUMENT_OPEN,
    CommandId.DOCUMENT_SAVE_AS,
    CommandId.EXPORT_START,
}
_TARGET_DIALOG_KINDS = {
    CommandId.DOCUMENT_NEW: CommandDialogKind.NEW_PROJECT_TARGET,
    CommandId.DOCUMENT_OPEN: CommandDialogKind.OPEN_PROJECT_PATH,
    CommandId.DOCUMENT_SAVE_AS: CommandDialogKind.SAVE_AS_TARGET,
    CommandId.EXPORT_START: CommandDialogKind.EXPORT_TARGET,
}
_TIMELINE_VIEWPORT_COMMANDS = {
    CommandId.VIEW_TIMELINE_ZOOM_IN,
    CommandId.VIEW_TIMELINE_ZOOM_OUT,
    CommandId.VIEW_TIMELINE_FIT_SEQUENCE,
    CommandId.VIEW_TIMELINE_FIT_SELECTION,
}
_DIRECT_LIFECYCLE = {
    CommandId.DOCUMENT_CLOSE,
    CommandId.DOCUMENT_SAVE,
    CommandId.APPLICATION_EXIT,
    CommandId.APPLICATION_RECOVER_CANDIDATE,
}
_EFFECT_COMMANDS = {
    CommandId.VIEW_THEME_LIGHT,
    CommandId.VIEW_THEME_DARK,
    CommandId.EXPORT_OPEN_PANEL,
    CommandId.EXPORT_OPEN_OUTPUT,
    CommandId.HELP_ABOUT,
    CommandId.APPLICATION_SHOW_DIAGNOSTICS,
    CommandId.APPLICATION_SHOW_RECOVERY,
    *_TIMELINE_VIEWPORT_COMMANDS,
}
_EFFECT_KINDS = {
    CommandId.VIEW_THEME_LIGHT: CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
    CommandId.VIEW_THEME_DARK: CommandShellEffectKind.ACTIVATE_DARK_THEME,
    CommandId.EXPORT_OPEN_PANEL: CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
    CommandId.EXPORT_OPEN_OUTPUT: CommandShellEffectKind.OPEN_OUTPUT,
    CommandId.HELP_ABOUT: CommandShellEffectKind.SHOW_ABOUT,
    CommandId.APPLICATION_EXIT: CommandShellEffectKind.CLOSE_APPLICATION,
    CommandId.APPLICATION_SHOW_DIAGNOSTICS: CommandShellEffectKind.SHOW_DIAGNOSTICS,
    CommandId.APPLICATION_SHOW_RECOVERY: CommandShellEffectKind.SHOW_RECOVERY,
    CommandId.VIEW_TIMELINE_ZOOM_IN: (
        CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
    ),
    CommandId.VIEW_TIMELINE_ZOOM_OUT: (
        CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
    ),
    CommandId.VIEW_TIMELINE_FIT_SEQUENCE: (
        CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
    ),
    CommandId.VIEW_TIMELINE_FIT_SELECTION: (
        CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
    ),
}
_ORIGIN_PURPOSES = {
    CommandId.DOCUMENT_NEW: "document.new.target",
    CommandId.DOCUMENT_OPEN: "document.open.path",
    CommandId.DOCUMENT_SAVE_AS: "document.save_as.target",
    CommandId.EXPORT_START: "export.start.target",
}


def _identity(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty identity")


def _revision(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-bool non-negative integer")


def _strict_bool(value: object, name: str) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be a bool")


def _strict_bools(value: object, *names: str) -> None:
    for name in names:
        _strict_bool(getattr(value, name), name)


def _details(value: tuple[tuple[str, str], ...]) -> None:
    if not isinstance(value, tuple):
        raise TypeError("details must be a tuple")
    if any(
        not isinstance(item, tuple)
        or len(item) != 2
        or any(not isinstance(part, str) for part in item)
        for item in value
    ):
        raise TypeError("details must contain string pairs")
    if len({name for name, _ in value}) != len(value):
        raise ValueError("details keys must be unique")


def _normalized_absolute_path(value: object, name: str) -> None:
    if not isinstance(value, Path) or not value.is_absolute() or value != value.resolve():
        raise ValueError(f"{name} must be a normalized absolute Path")


def _absolute_path_shape(value: object, name: str) -> None:
    """Validate an absolute path shape without touching the filesystem.

    Used only for an Export target that could not be observed: the payload
    must preserve the exact user-requested absolute path, so it must not call
    ``Path.resolve()`` (and repeat the original failure) after resolution
    already failed. This is deliberately separate from
    ``_normalized_absolute_path`` and does not relax any other command's
    canonical path validation.
    """
    if not isinstance(value, Path) or not value.is_absolute():
        raise ValueError(f"{name} must be an absolute Path")
    if str(value) != os.path.normpath(str(value)):
        raise ValueError(f"{name} must be a normalized absolute Path")


def _normalized_absolute_string_path(value: str, name: str) -> None:
    path = Path(value)
    if not path.is_absolute() or str(path.resolve()) != value:
        raise ValueError(f"{name} must be a normalized absolute path string")


def _new_id(prefix: str) -> EntityId:
    return f"{prefix}-{uuid4().hex}"


def _validate_state_tuple(
    states: tuple[CommandState, ...], expected: tuple[CommandId, ...]
) -> None:
    if not isinstance(states, tuple) or any(
        not isinstance(state, CommandState) for state in states
    ):
        raise TypeError("states must be a tuple of CommandState")
    if tuple(state.command_id for state in states) != expected:
        raise ValueError("states must match the registry order exactly")


def _rejection(
    command_id: CommandId,
    origin: WorkspaceCommandOrigin,
    details: tuple[tuple[str, str], ...],
) -> None:
    if not isinstance(command_id, CommandId):
        raise TypeError("command_id must be a CommandId")
    if not isinstance(origin, WorkspaceCommandOrigin):
        raise TypeError("origin must be a WorkspaceCommandOrigin")
    if command_id is not origin.command_id:
        raise ValueError("rejection command_id must match origin")
    _details(details)


def _validate_command_result(result: WorkspaceCommandResult) -> None:
    fields = {
        "lifecycle": result.lifecycle_result,
        "project": result.project_edit_result,
        "pending": result.pending,
        "dialog": result.dialog_request,
        "effect": result.shell_effect,
        "continuation": result.continuation,
        "operation_error": result.operation_error,
        "command_rejection": result.command_rejection,
        "continuation_rejection": result.continuation_rejection,
        "owner_error": result.owner_error,
    }
    for name, value, expected in (
        ("lifecycle_result", result.lifecycle_result, WorkspaceLifecycleResult),
        ("project_edit_result", result.project_edit_result, ProjectEditResult),
        ("pending", result.pending, WorkspaceCommandPending),
        ("dialog_request", result.dialog_request, CommandDialogRequest),
        ("shell_effect", result.shell_effect, CommandShellEffect),
        ("continuation", result.continuation, WorkspaceCommandContinuation),
        ("operation_error", result.operation_error, WorkspaceOperationError),
        ("command_rejection", result.command_rejection, WorkspaceCommandRejection),
        (
            "continuation_rejection",
            result.continuation_rejection,
            WorkspaceContinuationRejection,
        ),
        ("owner_error", result.owner_error, CommandOwnerError),
    ):
        if value is not None and not isinstance(value, expected):
            raise TypeError(f"{name} has the wrong type")
    if result.workspace_snapshot.workspace_id != result.origin.workspace_id:
        raise ValueError("workspace_snapshot must match immutable origin")
    for name in ("dialog", "effect", "continuation"):
        value = fields[name]
        if value is not None and value.origin != result.origin:
            raise ValueError(f"{name} must match immutable origin")
    if result.status is CommandResultStatus.REJECTED:
        if (fields["command_rejection"] is None) is (
            fields["continuation_rejection"] is None
        ) or any(
            fields[name] is not None
            for name in fields
            if name not in {"command_rejection", "continuation_rejection"}
        ):
            raise ValueError("REJECTED requires exactly one typed rejection")
    elif result.status is CommandResultStatus.COMMAND_STATE_STALE:
        if fields["command_rejection"] is None or any(
            fields[name] is not None for name in fields if name != "command_rejection"
        ):
            raise ValueError("COMMAND_STATE_STALE requires only command rejection")
    elif result.status is CommandResultStatus.DIALOG_REQUIRED:
        typed_errors = sum(
            fields[name] is not None for name in ("operation_error", "owner_error")
        )
        if (
            fields["dialog"] is None
            or fields["continuation"] is None
            or typed_errors > 1
            or any(
            fields[name] is not None
                for name in (
                    "lifecycle",
                    "project",
                    "pending",
                    "effect",
                    "command_rejection",
                    "continuation_rejection",
                )
            )
        ):
            raise ValueError("DIALOG_REQUIRED requires dialog and continuation")
        dialog = result.dialog_request
        continuation = result.continuation
        if (
            dialog.dialog_id != continuation.dialog_id
            or dialog.dialog_kind is not continuation.dialog_kind
        ):
            raise ValueError("dialog result correlation must match continuation")
    elif result.status is CommandResultStatus.EFFECT_REQUIRED:
        if fields["effect"] is None or any(
            fields[name] is not None for name in fields if name != "effect"
        ):
            raise ValueError("EFFECT_REQUIRED requires only shell_effect")
    elif result.status is CommandResultStatus.PENDING:
        if fields["pending"] is None or any(
            fields[name] is not None
            for name in ("project", "effect", "command_rejection", "continuation_rejection")
        ):
            raise ValueError("PENDING requires one closed pending branch")
        if sum(
            fields[name] is not None for name in ("operation_error", "owner_error")
        ) > 1:
            raise ValueError("PENDING cannot carry multiple typed errors")
        pending = result.pending
        if pending.kind is WorkspaceCommandPendingKind.EXPORT_JOB:
            if result.command_id not in {
                CommandId.EXPORT_START,
                CommandId.EXPORT_CANCEL,
                CommandId.EXPORT_RETRY,
            } or result.origin.target is None:
                raise ValueError("EXPORT_JOB pending requires an exact Export origin")
            if any(
                fields[name] is not None
                for name in (
                    "lifecycle",
                    "dialog",
                    "continuation",
                    "operation_error",
                    "owner_error",
                )
            ):
                raise ValueError("EXPORT_JOB pending is domain-owned and has no Router continuation")
        else:
            lifecycle = result.lifecycle_result
            if (
                lifecycle is None
                or lifecycle.status is not WorkspaceLifecycleResultStatus.PENDING
                or lifecycle.operation_id != pending.operation_id
            ):
                raise ValueError("lifecycle PENDING must correlate its exact operation")
            if (
                lifecycle.pending_kind
                is WorkspaceLifecyclePendingKind.EXIT_EXECUTION
            ):
                raise ValueError("EXIT_EXECUTION is observable only in Workspace delivery")
            expected_kind = (
                WorkspaceCommandPendingKind.LIFECYCLE_DECISION
                if lifecycle.pending_kind
                is WorkspaceLifecyclePendingKind.DECISION_REQUIRED
                else WorkspaceCommandPendingKind.LIFECYCLE_CHILD_TERMINAL
            )
            if pending.kind is not expected_kind:
                raise ValueError("command and lifecycle pending kinds disagree")
            decision = pending.kind is WorkspaceCommandPendingKind.LIFECYCLE_DECISION
            if decision:
                dialog = result.dialog_request
                continuation = result.continuation
                if (
                    dialog is None
                    or continuation is None
                    or dialog.dialog_kind is not CommandDialogKind.WORKSPACE_LIFECYCLE
                    or dialog.lifecycle_result != lifecycle
                    or dialog.dialog_id != continuation.dialog_id
                    or dialog.dialog_kind is not continuation.dialog_kind
                ):
                    raise ValueError("lifecycle decision requires exact dialog continuation")
            elif fields["dialog"] is not None:
                raise ValueError("child terminal cannot expose dialog request")
            elif (
                fields["continuation"] is not None
                and result.command_id is not CommandId.APPLICATION_EXIT
            ):
                raise ValueError("only Exit child terminal may expose Return continuation")
    elif result.status is CommandResultStatus.DIALOG_CANCELLED:
        if any(value is not None for value in fields.values()):
            raise ValueError("DIALOG_CANCELLED cannot carry owner branches")
    elif result.status is CommandResultStatus.OWNER_ERROR:
        if (
            sum(
                fields[name] is not None
                for name in ("operation_error", "owner_error")
            )
            != 1
            or any(
                fields[name] is not None
                for name in (
                    "lifecycle",
                    "project",
                    "pending",
                    "dialog",
                    "effect",
                    "continuation",
                    "command_rejection",
                    "continuation_rejection",
                )
            )
        ):
            raise ValueError("OWNER_ERROR requires exactly one typed owner error")
    elif result.status is CommandResultStatus.EXECUTED:
        if (
            fields["lifecycle"] is not None
            and fields["project"] is not None
        ) or any(
            fields[name] is not None
            for name in ("pending", "dialog", "effect", "continuation", "operation_error", "command_rejection", "continuation_rejection", "owner_error")
        ):
            raise ValueError("EXECUTED cannot carry pending, rejection, or error")


def _snapshot_matches_target(
    snapshot: CommandStateSnapshot, target: WorkspaceCommandTarget
) -> bool:
    return (
        snapshot.tab_id == target.tab_id
        and snapshot.session_id == target.session_id
        and snapshot.runtime_id == target.runtime_id
        and snapshot.runtime_generation == target.runtime_generation
    )


def _preview_observation_matches_tab(
    observation: PreviewCommandObservation, tab: ProjectTabState
) -> bool:
    return (
        observation.tab_id == tab.tab_id
        and observation.session_id == tab.session_id
        and observation.runtime_id == tab.runtime_id
        and observation.runtime_generation == tab.runtime_generation
    )


def _preview_observation_matches_target(
    observation: PreviewCommandObservation, target: WorkspaceCommandTarget
) -> bool:
    return (
        observation.tab_id == target.tab_id
        and observation.session_id == target.session_id
        and observation.runtime_id == target.runtime_id
        and observation.runtime_generation == target.runtime_generation
    )


def _export_observation_matches_target(
    observation: ExportCommandObservation, target: WorkspaceCommandTarget
) -> bool:
    return (
        observation.tab_id == target.tab_id
        and observation.session_id == target.session_id
        and observation.runtime_id == target.runtime_id
        and observation.runtime_generation == target.runtime_generation
    )


def _export_observation_matches_tab(
    observation: ExportCommandObservation, tab: ProjectTabState
) -> bool:
    return (
        observation.tab_id == tab.tab_id
        and observation.session_id == tab.session_id
        and observation.runtime_id == tab.runtime_id
        and observation.runtime_generation == tab.runtime_generation
    )


def _export_runtime_observation_matches(
    runtime: _ExportCommandRuntime,
    observation: ExportCommandObservation,
) -> bool:
    current = runtime.observe_export()
    return (
        current.tab_id == observation.tab_id
        and current.session_id == observation.session_id
        and current.runtime_id == observation.runtime_id
        and current.runtime_generation == observation.runtime_generation
    )


def _same_target_identity(
    first: WorkspaceCommandTarget,
    second: WorkspaceCommandTarget,
) -> bool:
    return (
        first.tab_id == second.tab_id
        and first.session_id == second.session_id
        and first.runtime_id == second.runtime_id
        and first.runtime_generation == second.runtime_generation
    )


def _validate_timeline_viewport_proposal(proposal: object) -> None:
    if proposal is None:
        raise TypeError("Timeline viewport proposal must not be None")
    try:
        payload = proposal.payload
        tab_id = proposal.tab_id
        session_id = proposal.session_id
        runtime_id = proposal.runtime_id
        runtime_generation = proposal.runtime_generation
        base_viewport_revision = proposal.base_viewport_revision
        renderer_epoch = proposal.renderer_epoch
        render_generation = proposal.render_generation
    except AttributeError as error:
        raise TypeError("Timeline viewport proposal is incomplete") from error
    if payload is None:
        raise TypeError("Timeline viewport proposal must carry a payload")
    for value, name in (
        (tab_id, "tab_id"),
        (session_id, "session_id"),
        (runtime_id, "runtime_id"),
    ):
        _identity(value, f"viewport proposal {name}")
    for value, name in (
        (runtime_generation, "runtime_generation"),
        (base_viewport_revision, "base_viewport_revision"),
        (renderer_epoch, "renderer_epoch"),
        (render_generation, "render_generation"),
    ):
        _revision(value, f"viewport proposal {name}")


def _viewport_proposal_matches_target(
    proposal: object,
    target: WorkspaceCommandTarget,
) -> bool:
    return (
        proposal.tab_id == target.tab_id
        and proposal.session_id == target.session_id
        and proposal.runtime_id == target.runtime_id
        and proposal.runtime_generation == target.runtime_generation
    )


def _snapshot_matches_expected_target(
    snapshot: CommandStateSnapshot, target: WorkspaceCommandTarget
) -> bool:
    return _snapshot_matches_target(snapshot, target) and (
        snapshot.tab_revision == target.expected_tab_revision
        and snapshot.session_revision == target.expected_session_revision
        and snapshot.project_revision == target.expected_project_revision
        and snapshot.runtime_revision == target.expected_runtime_revision
        and snapshot.command_revision == target.expected_command_revision
        and (
            target.focus_scope is None
            or (
                snapshot.focus_scope is target.focus_scope
                and snapshot.focus_epoch == target.focus_epoch
            )
        )
        and (
            target.selection_correlation is None
            or snapshot.selection_correlation == target.selection_correlation
        )
    )


def _context_matches_target(
    context: CommandInteractionContext, target: WorkspaceCommandTarget
) -> bool:
    return (
        context.tab_id == target.tab_id
        and context.session_id == target.session_id
        and context.runtime_id == target.runtime_id
        and context.runtime_generation == target.runtime_generation
        and context.runtime_revision == target.expected_runtime_revision
        and (
            target.focus_scope is None
            or (
                context.focus_scope is target.focus_scope
                and context.focus_epoch == target.focus_epoch
            )
        )
        and (
            target.selection_correlation is None
            or context.selection is not None
            and context.selection.selection_correlation == target.selection_correlation
        )
    )


def _target_from_snapshot(snapshot: CommandStateSnapshot) -> WorkspaceCommandTarget:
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


def _snapshot_for_origin(
    router: WorkspaceCommandRouter, origin: WorkspaceCommandOrigin
) -> CommandStateSnapshot | None:
    target = origin.target
    if target is None:
        return None
    return router.snapshot_for(
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )


def _workspace_diagnostic_target(
    router: WorkspaceCommandRouter,
    origin: WorkspaceCommandOrigin,
    lifecycle: WorkspaceLifecycleResult,
    error: object,
) -> WorkspaceCommandTarget | None:
    if origin.target is not None:
        return origin.target
    if origin.command_id is not CommandId.APPLICATION_EXIT:
        return None
    tab_id = getattr(error, "tab_id", None)
    session_id = getattr(error, "session_id", None)
    runtime_id = getattr(error, "runtime_id", None)
    state = lifecycle.workspace_state
    tab = None
    if tab_id is not None and session_id is not None and runtime_id is not None:
        tab = next(
            (
                item
                for item in state.tabs
                if item.tab_id == tab_id
                and item.session_id == session_id
                and item.runtime_id == runtime_id
            ),
            None,
        )
    if tab is None:
        operation_id = getattr(error, "operation_id", None) or lifecycle.operation_id
        operation = next(
            (
                item
                for item in state.operations
                if item.operation_id == operation_id
                and item.target_tab_id is not None
            ),
            None,
        )
        if operation is not None:
            tab = next(
                (
                    item
                    for item in state.tabs
                    if item.tab_id == operation.target_tab_id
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


def _diagnostic_target_key(target: WorkspaceCommandTarget) -> tuple[object, ...]:
    return (
        target.tab_id,
        target.session_id,
        target.runtime_id,
        target.runtime_generation,
        target.expected_tab_revision,
        target.expected_session_revision,
        target.expected_project_revision,
        target.expected_runtime_revision,
        target.expected_command_revision,
    )


def _origin(
    invocation: WorkspaceCommandInvocation,
    snapshot: WorkspaceCommandStateSnapshot,
    scope: WorkspaceCommandScope,
    target: WorkspaceCommandTarget | None,
    *,
    allow_missing: bool = False,
) -> WorkspaceCommandOrigin:
    if target is None and scope is not WorkspaceCommandScope.APPLICATION_GLOBAL and not allow_missing:
        raise ValueError("target-scoped command requires exact target")
    return WorkspaceCommandOrigin(
        invocation.invocation_id,
        snapshot.workspace_id,
        invocation.command_id,
        scope,
        invocation.expected_workspace_revision,
        target,
        _ORIGIN_PURPOSES.get(
            invocation.command_id,
            _COMMAND_REGISTRY[invocation.command_id].handler_family,
        ),
    )


def _workspace_reason(status: WorkspaceStatus) -> CommandReasonCode | None:
    return {
        WorkspaceStatus.ACTIVE: None,
        WorkspaceStatus.EXIT_PREPARING: CommandReasonCode.WORKSPACE_EXIT_PREPARING,
        WorkspaceStatus.EXITING: CommandReasonCode.WORKSPACE_EXITING,
        WorkspaceStatus.CLOSED: CommandReasonCode.WORKSPACE_CLOSED,
    }[status]


def _target_accepting_reason(status: ProjectTabStatus) -> CommandReasonCode | None:
    return {
        ProjectTabStatus.READY: None,
        ProjectTabStatus.SAVING: None,
        ProjectTabStatus.CLOSE_PREPARING: CommandReasonCode.TARGET_CLOSE_PREPARING,
        ProjectTabStatus.CLOSING: CommandReasonCode.TARGET_CLOSING,
    }[status]


def _preview_reason(
    command_id: CommandId, preview: PreviewCommandObservation | None
) -> CommandReasonCode | None:
    if preview is None:
        return CommandReasonCode.PREVIEW_UNAVAILABLE
    if preview.playback_status is PlaybackStatus.CLOSED:
        return CommandReasonCode.PREVIEW_CLOSED
    if command_id is CommandId.PLAYBACK_RETRY:
        return (
            None
            if preview.playback_status is PlaybackStatus.ERROR
            else CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE
        )
    if preview.playback_status is PlaybackStatus.ERROR:
        return CommandReasonCode.PREVIEW_ERROR
    return None


def _checked_value(
    command_id: CommandId,
    interaction: CommandInteractionContext,
    preview: PreviewCommandObservation | None,
) -> bool | None:
    if command_id is CommandId.EXPORT_OPEN_PANEL:
        return interaction.export_panel_visible
    if command_id is CommandId.PLAYBACK_TOGGLE:
        return False if preview is None else preview.requested_playing
    return None


def _default_checked(command_id: CommandId) -> bool | None:
    return False if command_id in {
        CommandId.EXPORT_OPEN_PANEL,
        CommandId.PLAYBACK_TOGGLE,
    } else None


def _state(
    command_id: CommandId,
    scope: WorkspaceCommandScope,
    reason: CommandReasonCode | None,
    *,
    checked: bool | None = None,
) -> CommandState:
    return CommandState(
        command_id,
        scope,
        reason is None,
        reason,
        None if reason is None else _REASON_TEXT[reason],
        True,
        checked,
        _COMMAND_REGISTRY[command_id].repeat_policy
        is _RepeatPolicy.BOUNDED_LATEST_WINS,
    )


def _disabled_state(
    command_id: CommandId,
    scope: WorkspaceCommandScope,
    reason: CommandReasonCode,
    *,
    checked: bool | None = None,
) -> CommandState:
    return _state(command_id, scope, reason, checked=checked)


def _hidden_state(
    command_id: CommandId, scope: WorkspaceCommandScope
) -> CommandState:
    return CommandState(
        command_id,
        scope,
        False,
        CommandReasonCode.FEATURE_UNAVAILABLE,
        None,
        False,
        None,
        False,
    )


_REASON_TEXT = {reason: reason.value.replace("_", " ") for reason in CommandReasonCode}


def _session_matches_tab(
    observation: ProjectSessionObservation, tab: ProjectTabState
) -> bool:
    state = observation.state
    return (
        state.session_id == tab.session_id
        and state.session_revision == tab.session_revision
        and state.project_revision == tab.project_revision
        and state.is_dirty is tab.is_dirty
    )


def _observation_matches_context(
    observation: PreviewCommandObservation | ExportCommandObservation,
    context: CommandInteractionContext,
) -> bool:
    return (
        observation.tab_id == context.tab_id
        and observation.session_id == context.session_id
        and observation.runtime_id == context.runtime_id
        and observation.runtime_generation == context.runtime_generation
    )


def _workspace_observation_key(state: WorkspaceState) -> tuple[object, ...]:
    return (
        state.workspace_id,
        state.status,
        state.workspace_revision,
        state.tabs,
        state.current_tab_id,
        state.operations,
        state.export_slot,
        state.operation_error,
        state.exit_delivery,
    )


def _initial_lifecycle_matches(
    origin: WorkspaceCommandOrigin,
    payload: object,
    workspace: WorkspaceState,
) -> bool:
    target = origin.target
    if origin.command_id is CommandId.APPLICATION_EXIT:
        return isinstance(payload, ExitWorkspaceRequest) and (
            payload.expected_workspace_revision == origin.captured_workspace_revision
        )
    if origin.command_id is CommandId.APPLICATION_RECOVER_CANDIDATE:
        return isinstance(payload, RestoreRecoveredProjectRequest) and (
            payload.expected_workspace_revision == origin.captured_workspace_revision
        )
    if target is None:
        return False
    tab = next((item for item in workspace.tabs if item.tab_id == target.tab_id), None)
    if tab is None:
        return False
    common = (
        getattr(payload, "tab_id", None) == target.tab_id
        and getattr(payload, "session_id", None) == target.session_id
        and getattr(payload, "expected_tab_revision", None)
        == target.expected_tab_revision
        and getattr(payload, "expected_session_revision", None)
        == target.expected_session_revision
    )
    if isinstance(payload, CloseProjectTabRequest):
        return common and payload.expected_workspace_revision == origin.captured_workspace_revision and payload.expected_runtime_id == target.runtime_id and (
            payload.expected_runtime_revision == target.expected_runtime_revision
            and payload.expected_runtime_generation == target.runtime_generation
        )
    return common and getattr(payload, "expected_project_revision", None) == target.expected_project_revision


def _dispatch_lifecycle(
    workspace: Workspace, command_id: CommandId, payload: object
) -> WorkspaceLifecycleResult:
    if command_id is CommandId.DOCUMENT_CLOSE and isinstance(
        payload, CloseProjectTabRequest
    ):
        return workspace.close_tab(payload)
    if command_id is CommandId.DOCUMENT_SAVE and isinstance(
        payload, SaveWorkspaceProjectRequest
    ):
        return workspace.save_project(payload)
    if command_id is CommandId.APPLICATION_EXIT and isinstance(
        payload, ExitWorkspaceRequest
    ):
        return workspace.exit_workspace(payload)
    if command_id is CommandId.APPLICATION_RECOVER_CANDIDATE and isinstance(
        payload, RestoreRecoveredProjectRequest
    ):
        return workspace.restore_recovered_project(payload)
    raise TypeError("lifecycle command payload mismatch")


def _command_pending_kind(
    result: WorkspaceLifecycleResult,
) -> WorkspaceCommandPendingKind:
    if result.pending_kind is WorkspaceLifecyclePendingKind.DECISION_REQUIRED:
        return WorkspaceCommandPendingKind.LIFECYCLE_DECISION
    if result.pending_kind in {
        WorkspaceLifecyclePendingKind.CHILD_TERMINAL,
        WorkspaceLifecyclePendingKind.EXIT_EXECUTION,
    }:
        return WorkspaceCommandPendingKind.LIFECYCLE_CHILD_TERMINAL
    raise ValueError("unknown lifecycle pending kind")


def _lifecycle_continuation(
    result: WorkspaceLifecycleResult,
) -> LifecycleContinuation | None:
    if result.continuation is not None:
        return result.continuation
    delivery = result.workspace_state.exit_delivery
    if (
        delivery is not None
        and delivery.operation_id == result.operation_id
        and delivery.continuation is not None
    ):
        return delivery.continuation
    return None


def _workspace_operation_error(error: object) -> WorkspaceOperationError | None:
    return error if isinstance(error, WorkspaceOperationError) else None


def _owner_error_from_lifecycle(error: object) -> CommandOwnerError | None:
    if error is None or isinstance(error, WorkspaceOperationError):
        return None
    if isinstance(error, ProjectStorageError):
        owner = "project_storage"
    elif isinstance(error, ProjectFormatError):
        owner = "project_format"
    else:
        owner = "project_session"
    return CommandOwnerError(
        owner,
        getattr(getattr(error, "code", None), "value", type(error).__name__),
        getattr(error, "message", None) or "Workspace lifecycle owner rejected the operation",
        phase="lifecycle",
    )


def _valid_resume_payload(
    router: WorkspaceCommandRouter,
    pending: _PendingContinuation,
    payload: ResumePayload,
) -> bool:
    if isinstance(payload, CommandDialogCancelledPayload):
        return pending.wrapper.dialog_id is not None
    if isinstance(payload, ContinueWorkspaceLifecycleRequest):
        return pending.inner is not None and (
            payload.continuation == pending.inner
            or _current_exit_return_matches(router, pending, payload)
        )
    return _matches_payload(payload, pending.positive_types)


def _origin_is_live(
    router: WorkspaceCommandRouter, origin: WorkspaceCommandOrigin
) -> bool:
    if origin.target is None:
        state = router._workspace.observe()
        return state.workspace_id == origin.workspace_id and state.status is not WorkspaceStatus.CLOSED
    snapshot = _snapshot_for_origin(router, origin)
    target = origin.target
    return snapshot is not None and target is not None and (
        snapshot.tab_revision == target.expected_tab_revision
        and snapshot.session_revision == target.expected_session_revision
        and snapshot.project_revision == target.expected_project_revision
        and snapshot.runtime_revision == target.expected_runtime_revision
    )


def _continuation_origin_is_live(
    router: WorkspaceCommandRouter, pending: _PendingContinuation
) -> bool:
    origin = pending.wrapper.origin
    if pending.inner is None:
        return _origin_is_live(router, origin)
    state = router._workspace.observe()
    if origin.command_id is CommandId.APPLICATION_EXIT:
        delivery = state.exit_delivery
        return (
            delivery is not None
            and delivery.operation_id == pending.operation_id
            and state.status is not WorkspaceStatus.CLOSED
        )
    target = origin.target
    if target is None:
        return (
            state.status is WorkspaceStatus.ACTIVE
            and any(
                operation.operation_id == pending.operation_id
                for operation in state.operations
            )
        )
    return any(
        tab.tab_id == target.tab_id
        and tab.session_id == target.session_id
        and tab.runtime_id == target.runtime_id
        and tab.runtime_generation == target.runtime_generation
        for tab in state.tabs
    )


def _is_exit_side_return(
    router: WorkspaceCommandRouter,
    pending: _PendingContinuation,
    payload: ResumePayload,
) -> bool:
    return (
        pending.state is _ContinuationState.IN_FLIGHT
        and pending.wrapper.origin.command_id is CommandId.APPLICATION_EXIT
        and isinstance(payload, ContinueWorkspaceLifecycleRequest)
        and _current_exit_return_matches(router, pending, payload)
    )


def _current_exit_return_matches(
    router: WorkspaceCommandRouter,
    pending: _PendingContinuation,
    payload: ContinueWorkspaceLifecycleRequest,
) -> bool:
    if pending.wrapper.origin.command_id is not CommandId.APPLICATION_EXIT:
        return False
    delivery = router._workspace.observe().exit_delivery
    return (
        delivery is not None
        and delivery.operation_id == pending.operation_id
        and not delivery.continuation_claimed
        and delivery.continuation == payload.continuation
    )


def _program_settings_operation(project, program_settings):
    return ReplaceProgramSettingsEdit(program_settings)


def _timeline_edit_request(
    command_id: CommandId, projection: _TabProjection
) -> ProjectEditRequest | str:
    project = projection.session.project
    if project is None:
        return "target_project_closed"
    selection = projection.interaction.selection
    if selection is None or not selection.selected_clip_ids:
        return "selection_stale"
    return _composite_timeline_edit_request(command_id, projection, project)


def _composite_split_plan(
    project: Project,
    selection: SelectionSummary,
    playhead: Time,
) -> tuple[EntityId, Time, tuple[EntityId, ...]] | str:
    """Resolve one composite Split: clip, frame-aligned instant, new Element IDs."""

    if selection.primary_clip_id is None:
        return "selection_stale"
    timeline = project.timeline
    primary = selection.primary_clip_id
    try:
        clip = timeline.get_clip(primary)
    except CoreError:
        return "selection_stale"
    edit_rate = project.sequence.program_settings.edit_rate
    at = Time.frames(
        _nearest_frame_count(
            playhead.to_fraction()
            * Fraction(edit_rate.numerator, edit_rate.denominator)
        ),
        edit_rate,
    )
    if not (clip.timeline_range.start < at < clip.timeline_range.end):
        return "split_time_not_internal"
    crossing = tuple(
        element.id
        for element in clip.elements
        if clip.timeline_range.start + element.clip_range.start
        < at
        < clip.timeline_range.start + element.clip_range.end
    )
    if not crossing:
        return "split_time_not_internal"
    return primary, at, tuple(str(uuid4()) for _ in crossing)


def _clip_mute_operations(
    project: Project,
    selection: SelectionSummary | None,
    muted: bool,
) -> tuple[SetElementMuteEdit, ...] | None:
    if selection is None or not selection.selected_clip_ids:
        return None
    timeline = project.timeline
    operations: list[SetElementMuteEdit] = []
    seen: set[EntityId] = set()
    for selected_id in selection.selected_clip_ids:
        try:
            clip = timeline.get_clip(selected_id)
        except CoreError:
            return None
        audio_elements = tuple(
            element
            for element in clip.elements
            if isinstance(element, AudioElement)
        )
        if not audio_elements:
            return None
        for element in audio_elements:
            if element.id in seen:
                continue
            seen.add(element.id)
            operations.append(
                SetElementMuteEdit(
                    clip_id=clip.id,
                    element_id=element.id,
                    muted=muted,
                )
            )
    if not operations:
        return None
    return tuple(operations)


def _composite_split_result_selection(
    project: Project,
    operation: SplitClipEdit,
) -> tuple[tuple[EntityId, ...], EntityId] | None:
    timeline = project.timeline
    try:
        timeline.get_clip(operation.clip_id)
        track = timeline.find_track_for_clip(operation.clip_id)
        right = next(
            (
                item
                for item in track.items
                if item.id != operation.clip_id
                and item.timeline_range.start == operation.at
            ),
            None,
        )
    except CoreError:
        return None
    if right is None:
        return None
    return (right.id,), right.id


def _composite_timeline_edit_request(
    command_id: CommandId,
    projection: _TabProjection,
    project: Project,
):
    selection = projection.interaction.selection
    timeline = project.timeline
    if command_id is CommandId.EDIT_DELETE:
        ordered: list[EntityId] = []
        seen: set[EntityId] = set()
        for selected_id in selection.selected_clip_ids:
            try:
                timeline.get_clip(selected_id)
            except CoreError:
                return "selection_stale"
            if selected_id in seen:
                continue
            seen.add(selected_id)
            ordered.append(selected_id)
        magnetic_main_track_id = (
            _main_track_id(project)
            if projection.interaction.magnetic_enabled
            else None
        )
        if magnetic_main_track_id is not None:
            main_members = 0
            for selected_id in ordered:
                for track in timeline.tracks:
                    if any(item.id == selected_id for item in track.items):
                        if track.id == magnetic_main_track_id:
                            main_members += 1
                        break
            if main_members == len(ordered):
                plan = plan_magnetic_delete(
                    timeline=timeline,
                    main_track_id=magnetic_main_track_id,
                    selected_clip_ids=selection.selected_clip_ids,
                )
                if isinstance(plan, MagneticPlanRejection):
                    return plan.code.value
                return ProjectEditRequest(
                    projection.session.editing.version,
                    plan,
                    "Magnetic delete main track selection",
                    impact_summary=selection.selected_clip_ids,
                )
            if main_members > 0:
                return "magnetic_selection_mixed"
        operations = tuple(DeleteClipEdit(selected_id) for selected_id in ordered)
        return ProjectEditRequest(
            projection.session.editing.version,
            operations,
            "Delete selected clips",
            impact_summary=selection.selected_clip_ids,
        )
    plan = _composite_split_plan(project, selection, projection.playhead)
    if isinstance(plan, str):
        return plan
    primary, at, new_element_ids = plan
    return ProjectEditRequest(
        projection.session.editing.version,
        (
            SplitClipEdit(
                primary,
                at,
                str(uuid4()),
                new_element_ids,
            ),
        ),
        "Split selected clip",
        impact_summary=(selection.primary_clip_id,),
    )


def _clip_mute_audio_targets(
    project,
    selection: SelectionSummary | None,
) -> tuple[EntityId, ...] | None:
    """Resolve the exact Audio Element / Clip scope for a Clip mute command.

    Every selected composite Clip must own at least one Audio Element; a
    Video-only or Subtitle-only selection rejects the whole scope instead of
    silently muting a subset.
    """

    if project is None or selection is None or not selection.selected_clip_ids:
        return None
    operations = _clip_mute_operations(project, selection, True)
    if operations is None:
        return None
    return tuple(
        dict.fromkeys(operation.clip_id for operation in operations)
    )


def _clip_mute_edit_request(
    projection: _TabProjection, muted: bool
) -> ProjectEditRequest | str:
    project = projection.session.project
    if project is None:
        return "target_project_closed"
    targets = _clip_mute_audio_targets(
        project, projection.interaction.selection
    )
    if targets is None:
        return "clip_mute_scope_invalid"
    operations = _clip_mute_operations(
        project, projection.interaction.selection, muted
    )
    if operations is None:
        return "clip_mute_scope_invalid"
    return ProjectEditRequest(
        projection.session.editing.version,
        operations,
        "Mute audio clips" if muted else "Unmute audio clips",
        impact_summary=targets,
    )


def _clip_freeze_edit_request(
    projection: _TabProjection,
    payload: CreateFreezeFrameCommandPayload,
) -> ProjectEditRequest | str:
    """Resolve one freeze-frame insertion with app-minted identity.

    The target is the payload's explicit Clip. A missing Clip, a freeze Clip, a
    Clip without video or an unreadable source frame is rejected with a stable
    reason and zero side effects. Every Element that crosses the insertion
    point gets a fresh ID on the right residue, exactly like Split; Elements
    that stay on one side keep their identity.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    try:
        clip = project.timeline.get_clip(payload.clip_id)
    except CoreError:
        return "clip_not_found"
    if clip.is_freeze:
        return "clip_is_freeze"
    if not clip.video_elements:
        return "clip_has_no_video_element"
    right_element_ids: tuple[EntityId, ...] = ()
    if payload.at > clip.timeline_range.start:
        local = payload.at - clip.timeline_range.start
        right_element_ids = tuple(
            str(uuid4())
            for element in clip.elements
            if element.clip_range.start < local < element.clip_range.end
        )
    operation = CreateFreezeFrameEdit(
        clip_id=clip.id,
        at=payload.at,
        duration=payload.duration,
        new_clip_id=str(uuid4()),
        new_element_id=str(uuid4()),
        right_clip_id=str(uuid4()),
        new_right_element_ids=right_element_ids,
    )
    return ProjectEditRequest(
        projection.session.editing.version,
        (operation,),
        "Insert freeze frame",
        impact_summary=(clip.id,),
    )


def _clip_compositing_edit_request(
    projection: _TabProjection,
    payload: (
        SetClipTransformCommandPayload
        | SetClipOpacityCommandPayload
        | SetClipAudioFadeCommandPayload
        | SetClipMirrorCommandPayload
        | SetClipBlendModeCommandPayload
    ),
) -> ProjectEditRequest | str:
    """Resolve an explicit Clip Transform/Opacity submission (Contract §5).

    The target is the payload's explicit ``clip_id``; a UI selection is never
    used in its place. A missing Clip, a locked Track or a Clip without a
    video element is rejected with a stable code and zero side effects. The
    rebuilding operation is a no-op when the submitted value equals the
    current value; the editing engine reports ``NO_OP`` with no entry and no
    revision advance.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    try:
        clip = project.timeline.get_clip(payload.clip_id)
    except CoreError:
        return "clip_target_invalid"
    if clip.compositing is None:
        return "clip_compositing_target_invalid"
    if isinstance(payload, SetClipTransformCommandPayload):
        operation: (
            SetClipTransformEdit
            | SetClipMirrorEdit
            | SetClipOpacityEdit
            | SetClipBlendModeEdit
        ) = SetClipTransformEdit(
            clip_id=payload.clip_id,
            transform=payload.transform,
        )
        name = "Set clip transform"
    elif isinstance(payload, SetClipMirrorCommandPayload):
        operation = SetClipMirrorEdit(
            clip_id=payload.clip_id,
            mirror_horizontal=payload.mirror_horizontal,
        )
        name = "Set clip mirror"
    elif isinstance(payload, SetClipBlendModeCommandPayload):
        operation = SetClipBlendModeEdit(
            clip_id=payload.clip_id,
            blend_mode=payload.blend_mode,
        )
        name = "Set clip blend mode"
    else:
        operation = SetClipOpacityEdit(
            clip_id=payload.clip_id,
            opacity=payload.opacity,
        )
        name = "Set clip opacity"
    return ProjectEditRequest(
        projection.session.editing.version,
        (operation,),
        name,
        impact_summary=(payload.clip_id,),
    )


BATCH_TRANSFORM_EMPTY = "batch_transform_empty"


def _clip_batch_transform_edit_request(
    projection: _TabProjection,
    payload: SetClipsTransformCommandPayload,
) -> ProjectEditRequest | str:
    """Resolve one canvas batch Transform submission into one transaction.

    Every member is explicit; the UI selection is never used in its place. A
    missing Clip, a Clip without a video Element or a locked Track is rejected
    with a stable code and zero side effects, and the whole group is refused
    when any member is illegal (the shared history engine never publishes a
    partial candidate). A member that is animated rewrites the keyframe its own
    payload names, so no automatic keyframe is ever created here.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    operations: list[SetClipTransformEdit | UpdateClipKeyframeEdit] = []
    for member in payload.members:
        try:
            clip = project.timeline.get_clip(member.clip_id)
        except CoreError:
            return "clip_target_invalid"
        if clip.compositing is None:
            return "clip_compositing_target_invalid"
        if member.transform is not None:
            operations.append(
                SetClipTransformEdit(
                    clip_id=member.clip_id,
                    transform=member.transform,
                )
            )
        for keyframe in member.keyframes:
            operations.append(
                UpdateClipKeyframeEdit(
                    clip_id=member.clip_id,
                    parameter=keyframe.parameter,
                    keyframe_id=keyframe.keyframe_id,
                    value=keyframe.value,
                )
            )
    if not operations:
        return BATCH_TRANSFORM_EMPTY
    return ProjectEditRequest(
        projection.session.editing.version,
        tuple(operations),
        "Transform clips",
        impact_summary=tuple(
            member.clip_id for member in payload.members
        ),
    )


def _clip_audio_fade_edit_request(
    projection: _TabProjection,
    payload: SetClipAudioFadeCommandPayload,
) -> ProjectEditRequest | str:
    """Resolve one explicit Clip audio-fade submission (Audio Contract).

    The target is the payload's explicit ``clip_id``. A missing Clip, or one
    without an Audio Element, is rejected with a stable code and zero side
    effects; the Clip-owned visible-duration budget is enforced by the editing
    operation itself, which refuses an over-long value instead of clamping it.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    try:
        clip = project.timeline.get_clip(payload.clip_id)
    except CoreError:
        return "clip_target_invalid"
    if not clip.audio_elements:
        return "clip_audio_target_invalid"
    return ProjectEditRequest(
        payload.expected,
        (SetClipAudioFadeEdit(payload.clip_id, payload.audio_fade),),
        "Set clip audio fade",
        impact_summary=(payload.clip_id,),
    )


def _clip_color_edit_request(
    projection: _TabProjection,
    payload: SetClipColorCommandPayload,
) -> ProjectEditRequest | str:
    """Resolve one explicit Clip basic-grading submission.

    The target is the payload's explicit clip_id; a UI selection is never used
    in its place. A missing Clip, a locked Track or a Clip without a video
    element is rejected with a stable code and zero side effects. A value equal
    to the current value is a no-op in the shared history engine.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    try:
        clip = project.timeline.get_clip(payload.clip_id)
    except CoreError:
        return "clip_target_invalid"
    if clip.compositing is None or clip.color is None:
        return "clip_color_target_invalid"
    return ProjectEditRequest(
        projection.session.editing.version,
        (SetClipColorEdit(clip_id=payload.clip_id, color=payload.color),),
        "Set clip color",
        impact_summary=(payload.clip_id,),
    )


def _clip_lut_edit_request(
    projection: _TabProjection,
    payload: SetClipLutCommandPayload,
) -> ProjectEditRequest | str:
    """Resolve one explicit Clip creative LUT submission.

    The target is the payload's explicit clip_id; a UI selection is never used
    in its place. A missing Clip, a locked Track or a Clip without a video
    element is rejected with a stable code and zero side effects. A value equal
    to the current value is a no-op in the shared history engine.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    try:
        clip = project.timeline.get_clip(payload.clip_id)
    except CoreError:
        return "clip_target_invalid"
    if clip.compositing is None or clip.color is None:
        return "clip_lut_target_invalid"
    return ProjectEditRequest(
        projection.session.editing.version,
        (SetClipLutEdit(clip_id=payload.clip_id, lut=payload.lut),),
        "Set clip creative LUT",
        impact_summary=(payload.clip_id,),
    )


def _incremental_candidate_refusal(
    payload: ApplyAiIncrementalCandidatePayload,
    *,
    workspace_snapshot: _TabProjection,
    target: WorkspaceCommandTarget,
) -> str | None:
    """Re-check one AI incremental candidate against the committed state.

    This is the Router's own gate, not a caller courtesy. It first proves the
    payload is internally one candidate — the identity it was reserved under,
    the batch it claims and the baseline it was reviewed against — and then
    re-expands the frozen plan against the projection's Project. A plan whose
    Clips, Tracks, locks, dependencies or resulting layout changed, or a request
    that is not exactly that plan's batch, is refused here with zero
    transaction before ``ProjectSession.editing`` sees anything.
    """

    plan = payload.plan
    if payload.candidate_id != plan.candidate_id:
        return "ai_candidate_payload_mismatch"
    if payload.request.expected != plan.binding.edit_version:
        return "ai_candidate_stale"
    if payload.request.operations != plan.edits:
        return "ai_candidate_payload_mismatch"
    project = workspace_snapshot.session.project
    if project is None:
        return "target_project_closed"
    snapshot = AiCandidateSnapshot(
        identity=AiCandidateIdentity(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
            edit_version=workspace_snapshot.session.editing.version,
        ),
        project=project,
    )
    try:
        code = validate_candidate_against(plan, snapshot=snapshot)
    except TypeError:
        return "ai_candidate_stale"
    except Exception:  # noqa: BLE001 - a refusal is never a crash
        return "ai_candidate_stale"
    if code is not None:
        return code.value
    return _chat_transition_admission_refusal(
        payload,
        plan=plan,
        project=project,
        version=workspace_snapshot.session.editing.version,
        target=target,
    )


def _chat_transition_admission_refusal(
    payload: ApplyAiIncrementalCandidatePayload,
    *,
    plan: AiIncrementalPlan | AiChatEditPlan,
    project: Project,
    version: ProjectEditVersion,
    target: WorkspaceCommandTarget,
) -> str | None:
    """Require the fresh-media + handle proof of every added transition.

    A Chat edit that adds a Timeline transition is only complete once the
    production admission owners have proved the exact candidate cut against
    current media and decoded its extreme handle frames. The identities are
    therefore re-bound here to the very candidate this Apply will publish:
    a plan that adds a transition without that evidence, one identity that no
    longer describes this candidate, or any media/revision drift refuses the
    whole batch with zero transaction. A plan that adds no transition must not
    carry unused identities.
    """

    added = tuple(
        edit.transition
        for edit in plan.edits
        if isinstance(edit, AddTimelineTransitionEdit)
    )
    identities = payload.transitions
    if not added:
        return (
            None
            if not identities
            else "ai_candidate_payload_mismatch"
        )
    if not identities:
        return "transition_admission_required"
    if tuple(item.transition.id for item in identities) != tuple(
        item.id for item in added
    ):
        return "transition_admission_required"
    try:
        candidate = build_edit_candidate(project, plan.edits)
    except CoreError as error:
        return error.code.value
    for identity in identities:
        if (
            identity.project_id != project.id
            or identity.project_revision != version.project_revision
            or identity.scope.project_id != project.id
            or identity.scope.session_id != version.session_id
            or identity.scope.project_revision != version.project_revision
            or identity.scope.tab_id != target.tab_id
            or identity.scope.runtime_id != target.runtime_id
            or identity.scope.runtime_generation != target.runtime_generation
        ):
            return "transition_admission_stale"
        if not transition_admission_is_current(candidate, identity):
            return "transition_admission_stale"
    return None


def _sequence_cover_edit_request(
    projection: _TabProjection,
    payload: object,
) -> ProjectEditRequest | str:
    """Resolve one Sequence cover-frame submission (EDL-UC-001).

    The cover is Sequence-owned, so the request targets the active Sequence and
    never a Clip: it adds no Clip, does not extend the program and never touches
    the Timeline. A misaligned or out-of-range frame is rejected by Core with
    zero side effects.

    A captured picture is committed only with the identity it was captured with:
    the payload's Project revision must still be the revision being edited and
    its program-content digest must still describe this Project. Otherwise the
    command is rejected as ``cover_candidate_stale`` with no transaction, so an
    older picture can never be re-labelled as the current Program content.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    if isinstance(payload, ClearSequenceCoverFrameCommandPayload):
        return ProjectEditRequest(
            projection.session.editing.version,
            (SetSequenceCoverFrameEdit(None),),
            "Clear sequence cover frame",
            impact_summary=(project.sequence.id,),
        )
    if not isinstance(payload, SetSequenceCoverFrameCommandPayload):
        return "sequence_cover_payload_invalid"
    revision = projection.session.editing.version.project_revision
    if payload.expected_project_revision != revision:
        return "cover_candidate_stale"
    try:
        cover = build_sequence_cover_frame(
            project,
            frame=payload.frame,
            image_sha256=payload.image_sha256,
            image_width=payload.image_width,
            image_height=payload.image_height,
            content_digest=payload.content_digest,
        )
    except CoverFrameError as error:
        return error.code.value
    return ProjectEditRequest(
        projection.session.editing.version,
        (SetSequenceCoverFrameEdit(cover),),
        "Set sequence cover frame",
        impact_summary=(project.sequence.id,),
    )


def _clip_keyframe_edit_request(
    projection: _TabProjection,
    payload: object,
) -> ProjectEditRequest | str:
    """Resolve one explicit Clip keyframe submission (Contract section 3.7).

    The target Clip is the payload identity; a UI selection is never
    substituted. The Program instant carried by an Add/Move payload is snapped
    onto the current Sequence edit frame and converted into the Clip-local
    keyframe time, so a persistent point can never be frame-misaligned or
    outside the Clip's own local domain. There is no auto-key: adding a point
    is an explicit command and an occupied local time is rejected rather than
    silently overwritten.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    clip_id = getattr(payload, "clip_id", None)
    if not isinstance(clip_id, str) or not clip_id:
        return "clip_target_invalid"
    try:
        clip = project.timeline.get_clip(clip_id)
    except CoreError:
        return "clip_target_invalid"
    if clip.compositing is None:
        return "clip_compositing_target_invalid"
    edit_rate = project.sequence.program_settings.edit_rate
    revision = projection.session.editing.version
    parameter = getattr(payload, "parameter", None)
    if isinstance(payload, ResetClipCompositingCommandPayload):
        return ProjectEditRequest(
            revision,
            (ResetClipCompositingEdit(clip.id, payload.parameters),),
            "Reset clip compositing",
            impact_summary=(clip.id,),
        )
    if isinstance(payload, ApplyClipAnimationPresetCommandPayload):
        return _clip_animation_preset_edit_request(
            projection, clip, edit_rate, payload
        )
    if not isinstance(parameter, AnimatableParameter):
        return "clip_keyframe_target_invalid"
    if isinstance(payload, AddClipKeyframeCommandPayload):
        at = _frame_aligned_instant(payload.at, edit_rate)
        local_time = at - clip.timeline_range.start
        if not clip.timeline_range.contains(at):
            return "clip_keyframe_time_outside_clip"
        operation: object = AddClipKeyframeEdit(
            clip.id,
            parameter,
            _keyframe_at(
                parameter,
                f"keyframe-{uuid4().hex}",
                local_time,
                payload.value,
            ),
        )
        name = "Add keyframe"
    else:
        keyframe_id = getattr(payload, "keyframe_id", None)
        if not isinstance(keyframe_id, str) or not keyframe_id:
            return "clip_keyframe_target_invalid"
        track = clip.compositing.track(parameter)
        if track is None or not any(
            keyframe.id == keyframe_id for keyframe in track.keyframes
        ):
            return "clip_keyframe_target_invalid"
        if isinstance(payload, UpdateClipKeyframeCommandPayload):
            operation = UpdateClipKeyframeEdit(
                clip.id, parameter, keyframe_id, payload.value
            )
            name = "Update keyframe"
        elif isinstance(payload, MoveClipKeyframeCommandPayload):
            at = _frame_aligned_instant(payload.at, edit_rate)
            if not clip.timeline_range.contains(at):
                return "clip_keyframe_time_outside_clip"
            operation = MoveClipKeyframeEdit(
                clip.id,
                parameter,
                keyframe_id,
                at - clip.timeline_range.start,
            )
            name = "Move keyframe"
        elif isinstance(
            payload, SetClipKeyframeInterpolationCommandPayload
        ):
            operation = SetClipKeyframeInterpolationEdit(
                clip.id, parameter, keyframe_id, payload.interpolation
            )
            name = "Set keyframe interpolation"
        else:
            operation = RemoveClipKeyframeEdit(
                clip.id, parameter, keyframe_id
            )
            name = "Delete keyframe"
    return ProjectEditRequest(
        revision,
        (operation,),  # type: ignore[arg-type]
        name,
        impact_summary=(clip.id,),
    )


def _clip_animation_preset_edit_request(
    projection: _TabProjection,
    clip: object,
    edit_rate: object,
    payload: ApplyClipAnimationPresetCommandPayload,
) -> ProjectEditRequest | str:
    """Expand one animation preset into one atomic keyframe transaction.

    The preset planner owns the expansion (which parameter, which exact
    Clip-local times and values); this boundary only resolves the requested
    whole edit frames into an exact ``Time`` and refuses anything the planner
    rejects with its stable reason token. Because the whole expansion is one
    ``AddClipKeyframesEdit``, a partial animation can never be committed and one
    Undo restores the state before the preset.
    """

    duration = Time.frames(payload.duration_frames, edit_rate)
    plan = plan_clip_animation_preset(
        clip,  # type: ignore[arg-type]
        payload.preset,
        duration,
        canvas=projection.session.project.sequence.program_settings.canvas,
        edit_rate=edit_rate,  # type: ignore[arg-type]
    )
    if isinstance(plan, str):
        return plan
    return ProjectEditRequest(
        projection.session.editing.version,
        (AddClipKeyframesEdit(plan.clip_id, plan.parameter, plan.keyframes),),
        "Apply clip animation preset",
        impact_summary=(plan.clip_id,),
    )


def _frame_aligned_instant(at: Time, edit_rate: object) -> Time:
    """Snap an arbitrary Program instant onto the Sequence edit-frame grid.

    The nearest frame wins, which is what a UI playhead or a drag release can
    legitimately mean. The result is still an exact ``Time``; no float ever
    enters the persistent value.
    """

    frames = _nearest_frame_count(
        at.to_fraction()
        * Fraction(edit_rate.numerator, edit_rate.denominator)
    )
    return Time.frames(frames, edit_rate)


def _keyframe_at(
    parameter: AnimatableParameter,
    keyframe_id: EntityId,
    local_time: Time,
    value: PositionValue | Fraction,
) -> Keyframe:
    """Build the Core keyframe value matching the parameter type."""

    if parameter is AnimatableParameter.POSITION:
        assert isinstance(value, PositionValue)
        return PositionKeyframe(keyframe_id, local_time, value)
    assert isinstance(value, Fraction)
    return ScalarKeyframe(keyframe_id, local_time, value)


def _clip_effect_edit_request(
    projection: _TabProjection,
    payload: object,
) -> ProjectEditRequest | str:
    """Resolve one explicit Clip effect-stack submission (Contract section 5).

    The target Clip is the payload identity; selection is never substituted.
    The stack entry is addressed by its stable effect_id (never its list
    position), and a missing Clip, a locked Track, a Clip without a video
    element or an unknown effect is rejected with a stable reason and zero side
    effects. Reset submits the documented defaults, so an already-default effect
    is an engine NO_OP: no history entry, no revision advance, no dirty.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    clip_id = getattr(payload, "clip_id", None)
    if not isinstance(clip_id, str) or not clip_id:
        return "clip_target_invalid"
    try:
        clip = project.timeline.get_clip(clip_id)
    except CoreError:
        return "clip_target_invalid"
    if clip.compositing is None:
        return "clip_compositing_target_invalid"
    revision = projection.session.editing.version
    if isinstance(payload, AddClipEffectCommandPayload):
        effect = ClipEffect.default(
            f"effect-{uuid4().hex}",
            payload.kind,
        )
        return ProjectEditRequest(
            revision,
            (AddClipEffectEdit(clip.id, effect),),
            f"Add {payload.kind.value} effect",
            impact_summary=(clip.id,),
        )
    effect_id = getattr(payload, "effect_id", None)
    if not isinstance(effect_id, str) or not effect_id:
        return "clip_effect_target_invalid"
    if not clip.has_effect(effect_id):
        return "clip_effect_target_invalid"
    effect = clip.effect(effect_id)
    if isinstance(payload, SetClipEffectRangeCommandPayload):
        operation = SetClipEffectRangeEdit(clip.id, effect_id, payload.active_range)
        name = "Set effect range"
    elif isinstance(payload, SetClipEffectParamsCommandPayload):
        operation = SetClipEffectParamsEdit(clip.id, effect_id, payload.params)
        name = "Set effect params"
    elif isinstance(payload, SetClipEffectEnabledCommandPayload):
        operation = SetClipEffectEnabledEdit(
            clip.id, effect_id, payload.enabled
        )
        name = "Enable effect" if payload.enabled else "Disable effect"
    elif isinstance(payload, MoveClipEffectCommandPayload):
        operation = MoveClipEffectEdit(clip.id, effect_id, payload.to_index)
        name = "Move effect"
    elif isinstance(payload, SetClipEffectMaskCommandPayload):
        if not effect.supports_mask:
            return "clip_effect_mask_unsupported"
        operation = SetClipEffectMaskEdit(clip.id, effect_id, payload.mask)
        name = "Set effect mask"
    elif isinstance(payload, RemoveClipEffectMaskCommandPayload):
        operation = RemoveClipEffectMaskEdit(clip.id, effect_id)
        name = "Remove effect mask"
    elif isinstance(payload, ResetClipEffectMaskCommandPayload):
        mask = effect.mask
        if mask is None:
            return "clip_effect_mask_missing"
        operation = SetClipEffectMaskEdit(
            clip.id,
            effect_id,
            EffectMask(shape=mask.shape),
        )
        name = "Reset effect mask"
    elif isinstance(payload, ResetClipEffectCommandPayload):
        operation = SetClipEffectParamsEdit(
            clip.id,
            effect_id,
            default_effect_params(effect.kind),
        )
        name = "Reset effect"
    elif isinstance(payload, RemoveClipEffectCommandPayload):
        operation = RemoveClipEffectEdit(clip.id, effect_id)
        name = "Remove effect"
    else:
        return "clip_effect_target_invalid"
    return ProjectEditRequest(
        revision,
        (operation,),
        name,
        impact_summary=(clip.id,),
    )


def _clip_copy_capture(projection: _TabProjection) -> ClipCopyCapture | str:
    """Capture the current Timeline selection for the per-tab copy cache.

    Copy is pure session state: it never touches the Project, history, dirty or
    the revision, so this helper returns the frozen capture or a typed reason.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    selection = projection.interaction.selection
    if selection is None or not selection.selected_clip_ids:
        return "selection_stale"
    return capture_clip_copy(
        project=project,
        session_id=projection.session.editing.version.session_id,
        selected_clip_ids=selection.selected_clip_ids,
        primary_clip_id=selection.primary_clip_id,
    )


@dataclass(frozen=True, slots=True)
class _ClipPasteCommit:
    """One accepted paste edit: its request and the copies to select."""

    request: ProjectEditRequest
    clip_ids: tuple[EntityId, ...]
    primary_clip_id: EntityId


@dataclass(frozen=True, slots=True)
class _ClipPasteTarget:
    """The accepted Paste target Track, or the typed reason it is unusable."""

    track_id: EntityId | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if (self.track_id is None) is (self.reason is None):
            raise ValueError("exactly one of track_id or reason is required")


def _clip_paste_target_track(
    project: Project,
    track_id: EntityId,
) -> CommandReasonCode | None:
    """Reject a target Track that Paste cannot legally use (state + dispatch)."""

    try:
        track = project.timeline.get_track(track_id)
    except CoreError:
        return CommandReasonCode.PASTE_TARGET_MISSING
    if track.kind is not TrackKind.MEDIA:
        return CommandReasonCode.PASTE_TARGET_INCOMPATIBLE
    if track.locked:
        return CommandReasonCode.PASTE_TARGET_LOCKED
    return None


def _clip_paste_target(projection: _TabProjection) -> _ClipPasteTarget:
    """Resolve the explicit Paste target Track published for this tab.

    The current tab owns the Media Track target through the existing
    TargetPatchSession; the interaction projection publishes it. Paste never
    resolves a target itself and never falls back to a source Track.
    """

    project = projection.session.project
    if project is None:
        return _ClipPasteTarget(reason="target_project_closed")
    targets = projection.interaction.target_media_track_ids
    if not targets:
        return _ClipPasteTarget(reason="paste_target_missing")
    if len(targets) > 1:
        return _ClipPasteTarget(reason="paste_target_ambiguous")
    target = targets[0]
    rejection = _clip_paste_target_track(project, target)
    if rejection is not None:
        return _ClipPasteTarget(reason=rejection.value)
    return _ClipPasteTarget(track_id=target)


def _clip_paste_plan(
    command_id: CommandId,
    projection: _TabProjection,
    capture: ClipCopyCapture | None,
) -> ClipPastePlan | str:
    """Resolve the placement plan for one direct Paste or Duplicate intent."""

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    session_id = projection.session.editing.version.session_id
    if command_id is CommandId.EDIT_DUPLICATE:
        selection = projection.interaction.selection
        if selection is None or not selection.selected_clip_ids:
            return "selection_stale"
        duplicate_source = capture_clip_copy(
            project=project,
            session_id=session_id,
            selected_clip_ids=selection.selected_clip_ids,
            primary_clip_id=selection.primary_clip_id,
        )
        if isinstance(duplicate_source, str):
            return duplicate_source
        return plan_clip_duplicate(
            project=project,
            capture=duplicate_source,
            session_id=session_id,
        )
    if capture is None:
        return "clipboard_empty"
    resolved = _clip_paste_target(projection)
    if resolved.track_id is None:
        return resolved.reason or "paste_target_missing"
    return plan_clip_paste(
        project=project,
        capture=capture,
        session_id=session_id,
        at=projection.playhead,
        target_track_id=resolved.track_id,
    )


def _clip_paste_request(
    command_id: CommandId,
    projection: _TabProjection,
    plan: ClipPastePlan,
) -> _ClipPasteCommit:
    """Build the one atomic edit request for an accepted paste plan.

    The copies and every copied Timeline transition travel inside one
    PasteClipsEdit, so one transaction and one history entry publish both.
    """

    operation = paste_edit_for_plan(plan)
    request = ProjectEditRequest(
        projection.session.editing.version,
        (operation,),
        (
            "Paste Clips"
            if command_id is CommandId.EDIT_PASTE
            else "Duplicate Clips"
        ),
        impact_summary=plan.clip_ids,
    )
    return _ClipPasteCommit(
        request,
        plan.clip_ids,
        plan.primary_clip_id,
    )


def _clip_admission_scope(
    target: WorkspaceCommandTarget,
    session: object,
) -> MediaObservationScope | None:
    """Fresh observation scope of the current tab (same owner as Relink)."""

    return clip_paste_observation_scope(
        session,
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
    )


def _admitted_clip_paste_commit(
    command_id: CommandId,
    projection: _TabProjection,
    session: object,
    target: WorkspaceCommandTarget,
    payload: PasteClipsCommandPayload,
) -> _ClipPasteCommit | str:
    """Validate one admitted Paste/Duplicate before its single transaction.

    The frozen plan, its source identity, the observation scope, the media
    baselines and every TransitionAdmissionIdentity are rechecked against the
    fresh Project. Any drift rejects the whole paste with no transaction.
    """

    project = projection.session.project
    if project is None:
        return "target_project_closed"
    version = projection.session.editing.version
    admission = payload.admission
    plan = admission.plan
    expected_kind = (
        ClipPasteKind.PASTE
        if command_id is CommandId.EDIT_PASTE
        else ClipPasteKind.DUPLICATE
    )
    if admission.kind is not expected_kind or plan.kind is not expected_kind:
        return "selection_stale"
    if (
        admission.expected != version
        or admission.session_id != version.session_id
    ):
        return "command_state_stale"
    if (
        plan.session_id != version.session_id
        or plan.project_id != version.project_id
        or plan.sequence_id != version.sequence_id
        or plan.timeline_id != version.graph_id
    ):
        return "clipboard_source_mismatch"
    if plan.kind is ClipPasteKind.PASTE:
        resolved = _clip_paste_target(projection)
        if resolved.track_id is None:
            return resolved.reason or "paste_target_missing"
        if plan.target_track_id != resolved.track_id:
            return "paste_target_changed"
    scope = _clip_admission_scope(target, session)
    if scope is None or admission.scope != scope:
        return "transition_admission_stale"
    try:
        candidate = build_paste_candidate(
            project,
            paste_edit_for_plan(plan),
        )
    except CoreError as error:
        return error.code.value
    for identity in admission.transitions:
        if identity.scope != admission.scope:
            return "transition_admission_stale"
        if identity.project_revision != version.project_revision:
            return "transition_admission_stale"
        if not transition_admission_is_current(candidate, identity):
            return "transition_admission_stale"
    return _clip_paste_request(command_id, projection, plan)


def _clip_paste_commit(
    command_id: CommandId,
    projection: _TabProjection,
    session: object,
    target: WorkspaceCommandTarget,
    capture: ClipCopyCapture | None,
    payload: PasteClipsCommandPayload | None,
) -> _ClipPasteCommit | str:
    """Resolve the single commit for one Paste or Duplicate intent.

    Without an admitted payload the command keeps the direct synchronous path
    and only accepts a plan that copies no transition. A plan that copies a
    Timeline transition requires the fresh-media + handle admission evidence
    produced by the app admission owner, and is rechecked here.
    """

    if payload is not None:
        return _admitted_clip_paste_commit(
            command_id, projection, session, target, payload
        )
    plan_or_reason = _clip_paste_plan(command_id, projection, capture)
    if isinstance(plan_or_reason, str):
        return plan_or_reason
    if plan_or_reason.transitions:
        return "transition_admission_required"
    return _clip_paste_request(command_id, projection, plan_or_reason)


def _detach_target(project, selection: SelectionSummary | None):
    """Resolve the exact composite Clip a Detach command may act on.

    Returns ``None`` unless the primary selection resolves to an existing,
    unlocked composite Clip with at least two elements (a single-element Clip
    has no Detach entry).
    """

    if (
        project is None
        or selection is None
        or selection.primary_clip_id is None
        or not isinstance(project, Project)
    ):
        return None
    try:
        clip = project.timeline.get_clip(selection.primary_clip_id)
        track = project.timeline.find_track_for_clip(clip.id)
    except CoreError:
        return None
    if len(clip.elements) < 2 or track.locked:
        return None
    return clip


def _detach_plan(
    project: Project,
    clip_id: EntityId,
    element_ids: tuple[EntityId, ...] | None,
) -> tuple[tuple[EntityId, ...], tuple[EntityId, ...]] | str:
    """Allocate the identity plan for one Detach intent.

    This is the app identity/placement planning owner: Core owns the element
    algebra and returns the exact ``DetachPlacement`` mapping, but it
    requires the new Clip/Track identities up front. The plan is derived from
    stable domain facts only (the remaining elements' Track kind), never from
    Track order or stream identity.
    """

    timeline = project.timeline
    try:
        clip = timeline.get_clip(clip_id)
        source_track = timeline.find_track_for_clip(clip_id)
    except CoreError:
        return "selection_stale"
    if source_track.locked:
        return "track_locked"
    elements = clip.elements
    if len(elements) < 2:
        return "detach_single_element"
    if element_ids is None:
        selected = tuple(element.id for element in elements)
    else:
        selected = tuple(element_ids)
        if not selected:
            return "detach_elements_empty"
        if len(set(selected)) != len(selected):
            return "detach_elements_duplicate"
        for element_id in selected:
            if not clip.has_element(element_id):
                return "detach_elements_unknown"
    selected_set = set(selected)
    remaining = [
        element for element in elements if element.id not in selected_set
    ]
    detached = [
        element for element in elements if element.id in selected_set
    ]
    if not remaining:
        inheritor = next(
            (
                element
                for element in detached
                if element.id == clip.primary_element_id
            ),
            None,
        )
        if inheritor is None:  # pragma: no cover - defensive invariant
            return "selection_stale"
        inheritor_kind = TrackKind.MEDIA
        result_count = len(detached) - 1
    else:
        inheritor_kind = TrackKind.MEDIA
        result_count = len(detached)
    track_count = (
        0 if inheritor_kind is source_track.kind else 1
    ) + result_count
    new_clip_ids = tuple(str(uuid4()) for _ in range(result_count))
    new_track_ids = tuple(str(uuid4()) for _ in range(track_count))
    return new_clip_ids, new_track_ids


def _detach_edit_request(
    projection: _TabProjection,
    payload: DetachClipCommandPayload,
) -> ProjectEditRequest | str:
    project = projection.session.project
    if project is None or not isinstance(project, Project):
        return "target_project_closed"
    plan = _detach_plan(
        project,
        payload.clip_id,
        payload.element_ids,
    )
    if isinstance(plan, str):
        return plan
    new_clip_ids, new_track_ids = plan
    return ProjectEditRequest(
        projection.session.editing.version,
        (
            DetachClipEdit(
                clip_id=payload.clip_id,
                element_ids=payload.element_ids,
                new_clip_ids=new_clip_ids,
                new_track_ids=new_track_ids,
            ),
        ),
        "Detach Clip Elements",
        impact_summary=(payload.clip_id,),
    )


def _normalize_selection_for_links(
    project,
    selection: SelectionSummary,
) -> tuple[tuple[EntityId, ...], EntityId | None] | None:
    """Drop Clips the fresh Project no longer contains, preserving order."""

    if project is None:
        return None
    present = {clip.id for clip in project.timeline.clips}
    normalized = [
        clip_id
        for clip_id in selection.selected_clip_ids
        if clip_id in present
    ]
    if not normalized:
        return (), None
    primary = selection.primary_clip_id
    if primary not in normalized:
        primary = normalized[0]
    return tuple(dict.fromkeys(normalized)), primary


def _split_target(project, selection: SelectionSummary, playhead: Time):
    if project is None or selection.primary_clip_id is None:
        return "selection_stale"
    plan = _composite_split_plan(project, selection, playhead)
    if isinstance(plan, str):
        return plan
    primary, at, _ = plan
    return primary, at


def _split_result_selection(
    project,
    operation: SplitClipEdit,
) -> tuple[tuple[EntityId, ...], EntityId] | None:
    """Select the right-hand result for the next editing action."""
    if project is None:
        return None
    if not isinstance(operation, SplitClipEdit):
        return None
    return _composite_split_result_selection(project, operation)


def _nearest_frame_count(frame_position: Fraction) -> int:
    quotient, remainder = divmod(frame_position.numerator, frame_position.denominator)
    return quotient + (1 if remainder * 2 >= frame_position.denominator else 0)


def _media_organization_operation(
    payload: object,
    *,
    command_id: CommandId,
) -> tuple[tuple[object, ...], str, tuple[str, ...], EntityId | None]:
    """Map one Media organization payload onto its single Project operation."""

    if command_id is CommandId.MEDIA_CREATE_BIN:
        if not isinstance(payload, MediaCreateBinCommandPayload):
            raise AssertionError(
                "Media Bin creation payload gate accepted an invalid value"
            )
        media_bin = MediaBin(payload.bin_id, payload.name, payload.parent_id)
        return (
            (CreateMediaBinEdit(media_bin),),
            "Create Media Bin",
            (media_bin.id,),
            None,
        )
    if command_id is CommandId.MEDIA_RENAME_BIN:
        if not isinstance(payload, MediaRenameBinCommandPayload):
            raise AssertionError(
                "Media Bin rename payload gate accepted an invalid value"
            )
        return (
            (RenameMediaBinEdit(payload.bin_id, payload.name),),
            "Rename Media Bin",
            (payload.bin_id,),
            None,
        )
    if command_id is CommandId.MEDIA_DELETE_BIN:
        if not isinstance(payload, MediaDeleteBinCommandPayload):
            raise AssertionError(
                "Media Bin deletion payload gate accepted an invalid value"
            )
        return (
            (DeleteMediaBinEdit(payload.bin_id),),
            "Delete Media Bin",
            (payload.bin_id,),
            payload.transaction_id,
        )
    if command_id is CommandId.MEDIA_MOVE_ASSETS:
        if not isinstance(payload, MediaMoveAssetsCommandPayload):
            raise AssertionError(
                "Media Asset organization payload gate accepted an invalid "
                "value"
            )
        return (
            (MoveMediaAssetsToBinEdit(payload.asset_ids, payload.bin_id),),
            "Organize Media Assets",
            payload.asset_ids,
            payload.transaction_id,
        )
    if command_id is CommandId.MEDIA_SET_ASSET_METADATA:
        if not isinstance(payload, MediaSetAssetMetadataCommandPayload):
            raise AssertionError(
                "Media Asset metadata payload gate accepted an invalid value"
            )
        return (
            (
                SetAssetUserMetadataEdit(
                    payload.asset_id, payload.user_metadata
                ),
            ),
            "Edit Asset Metadata",
            (payload.asset_id,),
            payload.transaction_id,
        )
    raise AssertionError("Unsupported Media organization command")


def _media_removal_rejection_details(
    check: MediaAssetRemovalCheck,
) -> tuple[tuple[str, str], ...]:
    """Carry stable reference reasons plus the exact referencing Clips."""

    details: list[tuple[str, str]] = [
        ("reason_code", code.value) for code in check.reason_codes
    ]
    if check.references:
        details.append(
            (
                "referencing_clip_ids",
                ",".join(
                    reference.clip_id for reference in check.references
                ),
            )
        )
    return tuple(details)


__all__ = [
    "CommandId",
    "CommandReasonCode",
    "FocusScope",
    "SelectionSummary",
    "CommandInteractionContext",
    "PreviewCommandObservation",
    "ExportCommandObservation",
    "CommandState",
    "CommandStateSnapshot",
    "WorkspaceCommandStateSnapshot",
    "CommandResultStatus",
    "CommandDialogKind",
    "CommandShellEffectKind",
    "ExportStartCommandPayload",
    "MediaImportConfirmation",
    "MediaRelinkConfirmation",
    "MediaRemoveAssetConfirmation",
    "MediaCreateBinCommandPayload",
    "MediaDeleteBinCommandPayload",
    "MediaMoveAssetsCommandPayload",
    "MediaRenameBinCommandPayload",
    "MediaSetAssetMetadataCommandPayload",
    "MediaReplaceConfirmation",
    "MediaStreamReselectConfirmation",
    "AddTimelineTransitionCommandPayload",
    "DeleteTimelineTransitionCommandPayload",
    "UpdateTimelineTransitionCommandPayload",
    "AddTrackCommandPayload",
    "AppendCommandPayload",
    "InsertCommandPayload",
    "OverwriteCommandPayload",
    "PlaceCommandPayload",
    "place_payload_from_drop_plan",
    "RemoveTrackCommandPayload",
    "RenameTrackCommandPayload",
    "ReorderTrackCommandPayload",
    "DetachClipCommandPayload",
    "PasteClipsCommandPayload",
    "SetClipMuteCommandPayload",
    "AddClipEffectCommandPayload",
    "SetClipEffectParamsCommandPayload",
    "SetClipEffectRangeCommandPayload",
    "SetClipEffectEnabledCommandPayload",
    "MoveClipEffectCommandPayload",
    "SetClipEffectMaskCommandPayload",
    "RemoveClipEffectMaskCommandPayload",
    "ResetClipEffectMaskCommandPayload",
    "ResetClipEffectCommandPayload",
    "RemoveClipEffectCommandPayload",
    "SetClipAudioFadeCommandPayload",
    "SetClipBlendModeCommandPayload",
    "SetClipMirrorCommandPayload",
    "SetClipSpeedCommandPayload",
    "CreateFreezeFrameCommandPayload",
    "SetClipOpacityCommandPayload",
    "SetClipsTransformCommandPayload",
    "SetAudioElementEffectsCommandPayload",
    "SetAudioMixCommandPayload",
    "SetProgramAudioLimiterCommandPayload",
    "SetClipTransformCommandPayload",
    "SetMainMediaTrackCommandPayload",
    "SetTrackLockCommandPayload",
    "SetTrackMuteCommandPayload",
    "SetTrackSoloCommandPayload",
    "SetTrackSyncLockCommandPayload",
    "CommandDialogCancelledPayload",
    "CommandOwnerError",
    "CommandDialogRequest",
    "CommandShellEffect",
    "WorkspaceCommandPendingKind",
    "WorkspaceCommandPending",
    "WorkspaceCommandScope",
    "WorkspaceCommandTarget",
    "WorkspaceCommandInvocation",
    "WorkspaceCommandOrigin",
    "WorkspaceCommandContinuation",
    "WorkspaceCommandResult",
    "WorkspaceCommandRejectionCode",
    "WorkspaceCommandRejection",
    "WorkspaceContinuationRejectionCode",
    "WorkspaceContinuationRejection",
    "WorkspaceCommandRouter",
]
