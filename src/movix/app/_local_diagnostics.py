"""Private application-local Diagnostics runtime and sink projections.

The runtime owns the canonical observation, classification, filtering, and
local sink projections for one application run.  It has no Project,
Workspace, Qt, or network dependency.
"""

from __future__ import annotations

import ctypes
import errno
import hashlib
import hmac
import logging
import os
import platform
import re
import secrets
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path
from threading import RLock
from traceback import StackSummary, walk_tb
from types import TracebackType
from uuid import uuid4

_ACTIVE_LOG_NAME = "movix.log"
_HISTORY_LOG_PREFIX = "movix-history-"
_MAX_ACTIVE_LOG_BYTES = 10 * 1024 * 1024
_MAX_TOTAL_LOG_BYTES = 200 * 1024 * 1024
_MAX_HISTORY_LOGS = 20
_MAX_HISTORY_AGE = timedelta(days=30)
_MAX_EXCEPTION_CHAIN_NODES = 12
_MAX_FATAL_STACK_FRAMES = 12
_MAX_FATAL_VALUE_CHARACTERS = 240
_MAX_PROFILE_BYTES = 8192
_MEDIA_LOGGER_NAME = "movix.media.observation_owner"
_MEDIA_LOG_MESSAGE = "media observation diagnostics"
_MEDIA_CATEGORY_PHASES = {
    "media_worker_execution_failure": "worker_execution",
    "media_delivery_construction_failure": "delivery_construction",
    "media_continuation_dispatch_failure": "continuation_dispatch",
    "media_batch_continuation_dispatch_failure": "batch_continuation_dispatch",
}
_MEDIA_LIFECYCLES = frozenset(
    {"pending", "ready", "failed", "cancelled", "stale", "closed"}
)
_MEDIA_LOG_EXTRA_FIELDS = frozenset(
    {
        "media_category",
        "media_phase",
        "media_lifecycle",
        "media_late_discarded",
        "media_work_correlation",
        "media_subscription_correlation",
        "media_batch_correlation",
        "media_origin",
        "media_revision",
        "media_evidence_id",
        "media_tab_id",
        "media_session_id",
        "media_runtime_id",
        "media_runtime_generation",
        "media_project_id",
        "media_project_revision",
        "media_source_context_id",
        "media_source_context_revision",
    }
)
_MEDIA_IMPORT_SOURCE = "media_import"
_MEDIA_IMPORT_CATEGORY = "media_import_review"
_MEDIA_IMPORT_ORIGIN = "media_import_review_dialog"
# Review events come from the dialog; the commit/discard outcome is only known
# after the Workspace Router has run, so that origin is the Workspace Import
# path itself rather than the dialog that cannot observe the transaction.
_MEDIA_IMPORT_ORIGINS = frozenset(
    {_MEDIA_IMPORT_ORIGIN, "workspace_media_import"}
)
_MEDIA_IMPORT_PHASES = frozenset(
    {"stat", "probe", "baseline", "classify", "commit"}
)
_MEDIA_IMPORT_LIFECYCLES = frozenset(
    {"failed", "ready", "cancelled", "stale", "committed"}
)
# The one closed code matrix for the Media Import Review family.  Every
# admitted code fixes its phase, safe reason and lifecycle together so a
# source can never cross those rows.
_MEDIA_IMPORT_ROWS: dict[str, tuple[str, str, str]] = {
    "selected_path_is_not_file": ("stat", "file_not_regular", "failed"),
    "media_file_missing": ("stat", "file_missing", "failed"),
    "media_not_file": ("stat", "file_not_regular", "failed"),
    "media_access_denied": ("stat", "access_denied", "failed"),
    "media_file_unavailable": ("stat", "file_unavailable", "failed"),
    "media_dependency_missing": ("probe", "dependency_missing", "failed"),
    "media_open_failed": ("probe", "container_open_failed", "failed"),
    "media_has_no_supported_streams": (
        "probe",
        "no_supported_streams",
        "failed",
    ),
    "media_timing_unavailable": ("probe", "timing_unavailable", "failed"),
    "unsupported_display_transform": (
        "probe",
        "display_transform_unsupported",
        "failed",
    ),
    "media_decode_failed": ("probe", "decode_failed", "failed"),
    "media_probe_failed": ("probe", "probe_failed", "failed"),
    "media_probe_succeeded": ("probe", "probe_succeeded", "ready"),
    "media_probe_cancelled": ("probe", "probe_cancelled", "cancelled"),
    "media_baseline_failed": ("baseline", "baseline_failed", "failed"),
    "file_changed_while_checking": (
        "baseline",
        "source_changed_during_probe",
        "stale",
    ),
    "file_changed_since_review": (
        "classify",
        "source_changed_after_review",
        "stale",
    ),
    "media_duplicate_match": ("classify", "duplicate_match", "ready"),
    "media_duplicate_unverified": (
        "classify",
        "duplicate_unverified",
        "failed",
    ),
    "media_duplicate_changed": ("classify", "duplicate_changed", "failed"),
    "media_duplicate_ambiguous": (
        "classify",
        "duplicate_ambiguous",
        "failed",
    ),
    "media_import_candidate_failed": ("commit", "candidate_invalid", "failed"),
    # The review dialog can only report that the user confirmed the review and
    # asked for the import; it never observes the Project transaction. Claiming
    # ``committed`` here made a discarded or failed import look successful.
    "media_import_review_confirmed": ("commit", "import_confirmed", "ready"),
    "media_import_committed": ("commit", "import_committed", "committed"),
    "media_import_discarded": ("commit", "import_discarded", "stale"),
}
_MEDIA_DROP_SOURCE = "media_drop"
_MEDIA_DROP_CATEGORY = "media_drop_lifecycle"
_MEDIA_DROP_ORIGIN = "timeline_media_drop"
# One bounded stage transition per admitted Media Panel -> Timeline drop fact.
# Every code fixes its phase and lifecycle; request and pointer rates never
# enter the family, so one gesture produces a fixed, small number of rows.
_MEDIA_DROP_ROWS: dict[str, tuple[str, str]] = {
    "media_drop_pressed": ("press", "started"),
    "media_drop_threshold_crossed": ("threshold", "armed"),
    "media_drop_arm_rejected": ("threshold", "rejected"),
    "media_drop_placement_valid": ("placement", "ready"),
    "media_drop_placement_blocked": ("placement", "blocked"),
    "media_drop_released": ("release", "released"),
    "media_drop_release_blocked": ("release", "blocked"),
    "media_drop_admission_pending": ("admission", "pending"),
    "media_drop_admission_accepted": ("admission", "accepted"),
    "media_drop_admission_failed": ("admission", "failed"),
    "media_drop_admission_late": ("admission", "discarded"),
    "media_drop_committed": ("dispatch", "committed"),
    "media_drop_dispatch_failed": ("dispatch", "failed"),
    "media_drop_cancelled": ("cancel", "cancelled"),
}
# The structured blocker vocabulary is owned by movix.app.target_patch; the
# family mirrors it so a drop failure is never a generic free-text reason.
_MEDIA_DROP_BLOCKER_REASONS = frozenset(
    {
        "stale_revision",
        "source_not_ready",
        "component_unavailable",
        "stream_ambiguous",
        "source_range_unavailable",
        "patch_disabled",
        "patch_target_missing",
        "no_compatible_target",
        "target_not_found",
        "target_locked",
        "target_collision",
        "drop_target_incompatible",
    }
)
# A drop that passes admission can still be refused by the editing owner (a
# Core placement rule) or by the command gate. Those stable error identities
# are owned by their modules; this runtime mirrors the values so a dispatch
# failure keeps a locatable code instead of collapsing to free text or a single
# ``dispatch_failed`` placeholder. Every value is a frozen sink-safe identifier.
_MEDIA_DROP_DISPATCH_CODES = frozenset(
    {
        # movix.core.ErrorCode (place/append/insert/overwrite candidate rules)
        "duplicate_id",
        "invalid_id",
        "entity_not_found",
        "invalid_time",
        "invalid_time_range",
        "invalid_project",
        "invalid_asset",
        "invalid_timeline",
        "invalid_track",
        "invalid_clip",
        "source_out_of_bounds",
        "track_type_mismatch",
        "clip_overlap",
        "frame_misaligned",
        "conform_required",
        "unsupported_conform",
        "entity_in_use",
        "invalid_metadata",
        "invalid_operation",
        "unsupported_operation",
        "invalid_track_order",
        "invalid_stream_binding",
        "invalid_av_link",
        "linked_edit_required",
        "track_locked",
        # movix.editing.ProjectEditingErrorCode (session/history/transaction)
        "nothing_to_undo",
        "nothing_to_redo",
        "session_stale",
        "session_not_editable",
        "project_stale",
        "target_stale",
        "mutation_conflict",
        "history_conflict",
        "invalid_request",
        "transaction_failed",
        # movix.app WorkspaceCommandRejectionCode (router gate)
        "workspace_current_tab_required",
        "workspace_command_target_not_accepting",
        "workspace_command_target_stale",
        "workspace_command_target_forbidden",
        "workspace_command_policy_blocked",
    }
)
_MEDIA_DROP_ARM_REASONS = frozenset(
    {"no_render_envelope", "tab_mismatch", "identity_unavailable"}
)
_MEDIA_DROP_CANCEL_REASONS = frozenset(
    {
        "escape",
        "window_deactivate",
        "tab_switch",
        "tab_close",
        "asset_removed",
        "superseded",
        "renderer_revoked",
        "release_outside",
        "project_changed",
    }
)
_MEDIA_DROP_REASONS_BY_CODE: dict[str, frozenset[str]] = {
    "media_drop_pressed": frozenset({"-"}),
    "media_drop_threshold_crossed": frozenset({"-"}),
    "media_drop_arm_rejected": _MEDIA_DROP_ARM_REASONS,
    "media_drop_placement_valid": frozenset({"-", "new_tracks"}),
    "media_drop_placement_blocked": _MEDIA_DROP_BLOCKER_REASONS,
    "media_drop_released": frozenset({"-", "new_tracks"}),
    "media_drop_release_blocked": _MEDIA_DROP_BLOCKER_REASONS
    | frozenset({"release_outside"}),
    "media_drop_admission_pending": frozenset({"-"}),
    "media_drop_admission_accepted": frozenset({"-"}),
    "media_drop_admission_failed": _MEDIA_DROP_BLOCKER_REASONS
    | frozenset({"admission_failed"}),
    "media_drop_admission_late": frozenset({"-"}),
    "media_drop_committed": frozenset({"-"}),
    "media_drop_dispatch_failed": _MEDIA_DROP_BLOCKER_REASONS
    | _MEDIA_DROP_DISPATCH_CODES
    | frozenset({"dispatch_failed"}),
    "media_drop_cancelled": _MEDIA_DROP_CANCEL_REASONS,
}
_WORKSPACE_SOURCE = "workspace"
_WORKSPACE_CATEGORY = "workspace_projection_degraded"
_WORKSPACE_CODE = "program_settings_projection_refresh_failed"
_WORKSPACE_PHASE = "program_settings_projection_refresh"
_WORKSPACE_LIFECYCLE = "committed"
_WORKSPACE_ORIGIN = "workspace_command_router"
_WORKSPACE_COMMAND = "edit.apply_program_settings"
_WORKSPACE_OPERATION_CATEGORY = "workspace_operation_failure"
_WORKSPACE_CAUGHT_CATEGORY = "workspace_caught_exception"
_WORKSPACE_OPERATION_COMMANDS = frozenset(
    {
        "document.new",
        "document.open",
        "document.save",
        "document.save_as",
        "document.close",
        "application.exit",
    }
)
_WORKSPACE_PATH_IDENTITY_REASONS = frozenset(
    {
        "identity_inspection_failed",
        "path_normalization_failed",
        "path_resolution_failed",
        "parent_resolution_failed",
        "parent_identity_failed",
        "directory_case_rule_unavailable",
        "directory_case_rule_invalid",
        "target_identity_failed",
    }
)
_WORKSPACE_EFFECT_COMMANDS = {
    "set_export_panel_visible": "export.open_panel",
    "activate_light_theme": "view.theme_light",
    "activate_dark_theme": "view.theme_dark",
    "show_about": "help.about",
    "open_output": "export.open_output",
    "close_application": "application.exit",
    "show_diagnostics": "application.show_diagnostics",
}
_WORKSPACE_CAUGHT_COMMANDS = frozenset(
    {*_WORKSPACE_OPERATION_COMMANDS, *_WORKSPACE_EFFECT_COMMANDS.values()}
)
_WORKSPACE_CAUGHT_CODES = frozenset(
    {
        "workspace_continuation_dispatch_failed",
        "workspace_lifecycle_dispatch_failed",
        "workspace_lifecycle_continue_failed",
        "workspace_exit_primary_continue_failed",
        "workspace_exit_return_continue_failed",
        "workspace_active_task_terminal_failed",
        "workspace_close_teardown_retry_failed",
        "workspace_exit_teardown_retry_failed",
        "workspace_shell_effect_failed",
    }
)
_WORKSPACE_EFFECT_KINDS = frozenset(
    {
        "set_export_panel_visible",
        "activate_light_theme",
        "activate_dark_theme",
        "show_about",
        "open_output",
        "close_application",
        "show_diagnostics",
    }
)
_PREVIEW_SOURCE = "preview"
_PREVIEW_CATEGORY = "preview_admission_failure"
_PREVIEW_ORIGIN = "workspace_preview_runtime"
_PREVIEW_PLAN_CODES = frozenset(
    {
        "invalid_project_type",
        "core_graph_invalid",
        "project_snapshot_mismatch",
        "project_id_mismatch",
        "sequence_id_mismatch",
        "graph_id_mismatch",
        "negative_time",
        "range_empty",
        "range_reversed",
        "range_starts_at_or_after_eos",
        "range_crosses_eos",
        "audio_only_program",
        "independent_audio_clip",
        "unrecognized_core_object",
        "unrecognized_core_enum",
        "required_semantic_fact_missing",
    }
)
_PREVIEW_DELIVERY_CODES = frozenset(
    {
        "unsupported_locator",
        "target_not_addressable_on_host",
        "invalid_location",
        "media_file_missing",
        "media_access_denied",
        "media_not_file",
        "media_open_failed",
        "media_probe_failed",
        "media_dependency_missing",
        "observation_changed",
        "cadence_evidence_incomplete",
        "worker_failed",
    }
)
_PREVIEW_PREFLIGHT_CODES = frozenset(
    {
        "media_missing",
        "media_offline",
        "media_changed",
        "media_validation_pending",
        "media_validation_failed",
        "media_observation_unknown",
        "media_observation_failed",
        "media_decode_failed",
        "media_decode_unknown",
        "binding_missing",
        "binding_index_mismatch",
        "binding_kind_mismatch",
        "binding_format_id_mismatch",
        "source_presentation_timing_missing",
        "source_declaration_fact_missing",
        "source_declaration_mismatch",
        "video_coded_raster_missing",
        "video_pixel_aspect_ratio_missing",
        "media_audio_layout_unsupported",
        "media_audio_layout_unknown",
        "capability_unsupported",
        "capability_unknown",
        "consumer_kind_mismatch",
        "correlation_component_mismatch",
        "foreign_origin_component",
        "component_revision_mismatch",
        "missing_asset_evidence",
        "duplicate_asset_evidence",
        "unexpected_asset_evidence",
        "contradictory_asset_evidence",
        "missing_stream_evidence",
        "duplicate_stream_evidence",
        "unexpected_stream_evidence",
        "contradictory_stream_evidence",
        "missing_capability_evidence",
        "duplicate_capability_evidence",
        "unexpected_capability_evidence",
        "contradictory_capability_evidence",
    }
)
_PREVIEW_CAUGHT_ROWS = {
    "preview_plan_exception": ("plan", "failed"),
    "preview_subscribe_exception": ("subscribe", "failed"),
    "preview_delivery_exception": ("delivery", "failed"),
    "preview_preflight_exception": ("preflight", "failed"),
}
_PREVIEW_PHASE_CODES = {
    "plan": _PREVIEW_PLAN_CODES,
    "subscribe": frozenset(),
    "delivery": _PREVIEW_DELIVERY_CODES,
    "preflight": _PREVIEW_PREFLIGHT_CODES,
}

_EXPORT_SOURCE = "export"
_EXPORT_CATEGORY = "export_preflight_or_plan_failure"
_EXPORT_ORIGIN = "workspace_export_runtime"
_EXPORT_PLAN_CODES = frozenset(
    {
        *_PREVIEW_PLAN_CODES,
        "export_invalid_project",
        "export_no_video_program",
        "export_unsupported_item",
        "export_frame_rate_unsupported",
        "export_preset_unsupported",
        "export_frame_index_out_of_range",
        "export_segment_index_out_of_range",
        "export_audio_frame_out_of_range",
    }
)
_EXPORT_DELIVERY_CODES = _PREVIEW_DELIVERY_CODES
_EXPORT_PREFLIGHT_CODES = _PREVIEW_PREFLIGHT_CODES
_EXPORT_CAUGHT_ROWS = {
    "export_plan_exception": ("plan", "failed"),
    "export_subscribe_exception": ("subscribe", "failed"),
    "export_delivery_exception": ("delivery", "failed"),
    "export_preflight_exception": ("preflight", "failed"),
}
_EXPORT_PHASE_CODES = {
    "plan": _EXPORT_PLAN_CODES,
    "subscribe": frozenset(),
    "delivery": _EXPORT_DELIVERY_CODES,
    "preflight": _EXPORT_PREFLIGHT_CODES,
}
_EXPORT_BACKEND_CATEGORY = "export_backend_failure"
_EXPORT_BACKEND_ORIGIN = "workspace_export_runtime"
_EXPORT_BACKEND_PHASES = frozenset(
    {"resolve", "preflight", "render", "flush", "verify", "publish"}
)
_EXPORT_BACKEND_CAUGHT_CODE = "export_backend_exception"
_EXPORT_BACKEND_TYPED_CODES = frozenset(
    {
        "export_profile_not_found",
        "export_provider_unavailable",
        "export_provider_unsupported_plan",
        "export_invalid_color_contract",
        "export_source_color_unsupported",
        "media_binding_missing",
        "media_binding_index_missing",
        "media_binding_kind_mismatch",
        "media_binding_id_mismatch",
        "media_offline",
        "relative_media_uri_without_project",
        "media_revision_unverifiable",
        "media_changed_during_export",
        "export_decoder_failed",
        "export_resample_failed",
        "export_encoder_unavailable",
        "export_muxer_unavailable",
        "export_filter_unavailable",
        "export_encoder_open_failed",
        "export_option_rejected",
        "export_timestamp_violation",
        "export_source_eof_early",
        "export_source_attribute_changed",
        "export_frame_count_mismatch",
        "export_encode_failed",
        "export_muxer_write_failed",
        "export_output_validation_failed",
        "export_target_exists",
        "export_target_invalid",
        "export_disk_full",
        "export_permission_denied",
        "export_atomic_publish_unsupported",
        "export_backend_unexpected",
    }
)
_QT_THEME_SOURCE = "qt"
_QT_THEME_CATEGORY = "qt_theme_projection_failure"
_QT_THEME_ORIGIN = "semantic_theme"
_QT_THEME_PHASES = frozenset({"capture", "apply", "restore"})
_QT_THEME_SINKS = frozenset(
    {
        "application",
        "timeline_quick_adapter",
        "reference_preview_panel",
        "private_sink",
    }
)
_QT_THEME_ROWS = {
    "qt_theme_application_capture_failed": ("application", "capture"),
    "qt_theme_application_apply_failed": ("application", "apply"),
    "qt_theme_application_restore_failed": ("application", "restore"),
    "qt_theme_sink_capture_failed": ("sink", "capture"),
    "qt_theme_sink_apply_failed": ("sink", "apply"),
    "qt_theme_sink_restore_failed": ("sink", "restore"),
}

_TIMELINE_RENDERER_SOURCE = "qt"
_TIMELINE_RENDERER_CATEGORY = "timeline_renderer_runtime_observation"
_TIMELINE_RENDERER_ORIGIN = "timeline_quick_adapter"
_TIMELINE_RENDERER_EMBEDDING = "qquickview_window_container"
_TIMELINE_RENDERER_BACKENDS = frozenset(
    {
        "opengl",
        "openvg",
        "direct3d11",
        "direct3d12",
        "vulkan",
        "metal",
        "software",
        "null",
        "unavailable",
    }
)
_TIMELINE_RENDERER_DEVICE_STATES = frozenset(
    {"present", "null", "unavailable"}
)
_TIMELINE_RENDERER_LIFECYCLES = frozenset(
    {
        "initialization",
        "scenegraph",
        "after_synchronizing",
        "after_frame_end",
        "typed_failure",
        "release",
    }
)
_TIMELINE_RENDERER_FAILURE_CODES = frozenset(
    {"qml_load", "rhi", "scenegraph", "frame_lifecycle", "projection_apply"}
)
_MAX_TIMELINE_RENDERER_OBSERVATIONS = 192

_PREVIEW_PLAYBACK_SOURCE = "preview"
_PREVIEW_PLAYBACK_CATEGORY = "preview_playback_failure"
_PREVIEW_PLAYBACK_ORIGIN = "workspace_preview_runtime"
_PREVIEW_PLAYBACK_PHASE_CODES = {
    ("coordinator", "core"): frozenset(
        {
            "invalid_project",
            "invalid_time",
            "frame_misaligned",
            "unsupported_conform",
            "unsupported_operation",
        }
    ),
    ("coordinator", "media"): frozenset({"media_binding_missing"}),
    ("coordinator", "audio_device"): frozenset(
        {"audio_output_device_missing", "audio_output_fatal"}
    ),
    ("coordinator", "playback"): frozenset(
        {
            "playback_audio_decoder_missing",
            "playback_audio_result_mismatch",
            "playback_buffer_discontinuity",
            "playback_buffer_identity_mismatch",
            "playback_buffer_payload_invalid",
            "playback_clock_invalid",
            "playback_plan_invalid",
            "playback_plan_no_progress",
        }
    ),
    ("audio_worker", "media"): frozenset(
        {
            "media_access_denied",
            "media_audio_layout_unsupported",
            "media_audio_pts_discontinuity",
            "media_audio_sample_mapping_invalid",
            "media_audio_sample_rate_mismatch",
            "media_audio_sample_unavailable",
            "media_audio_timing_unavailable",
            "media_binding_id_mismatch",
            "media_binding_index_missing",
            "media_binding_kind_mismatch",
            "media_binding_missing",
            "media_decode_failed",
            "media_dependency_missing",
            "media_file_missing",
            "media_not_file",
            "media_open_failed",
            "media_presentation_offset_mismatch",
            "media_resample_failed",
            "media_resample_output_short",
            "media_resample_phase_unrepresentable",
            "media_seek_failed",
        }
    ),
    ("video_worker", "media"): frozenset(
        {
            "media_access_denied",
            "media_binding_id_mismatch",
            "media_binding_index_missing",
            "media_binding_kind_mismatch",
            "media_binding_missing",
            "media_decode_failed",
            "media_dependency_missing",
            "media_file_missing",
            "media_frame_unavailable",
            "media_image_conversion_failed",
            "media_not_file",
            "media_open_failed",
            "media_seek_failed",
            "media_target_not_addressable",
            "media_time_out_of_range",
            "media_timing_unavailable",
            "unsupported_media_target",
        }
    ),
    ("port", "audio_device"): frozenset(
        {
            "audio_output_device_missing",
            "audio_output_fatal",
            "audio_output_format_unsupported",
            "audio_output_io_failed",
            "audio_output_open_failed",
        }
    ),
    ("port", "media"): frozenset(
        {"media_target_not_addressable", "unsupported_media_target"}
    ),
    ("port", "playback"): frozenset(
        {
            "playback_buffer_discontinuity",
            "playback_buffer_payload_invalid",
            "playback_clock_invalid",
            "playback_device_epoch_mismatch",
        }
    ),
}
_PREVIEW_PLAYBACK_PHASES = frozenset(
    phase for phase, _kind in _PREVIEW_PLAYBACK_PHASE_CODES
)
_PREVIEW_PLAYBACK_KINDS = frozenset(
    kind for _phase, kind in _PREVIEW_PLAYBACK_PHASE_CODES
)
_PREVIEW_PLAYBACK_CAUGHT_ROWS = {
    "preview_playback_coordinator_exception": "coordinator",
    "preview_playback_audio_worker_exception": "audio_worker",
    "preview_playback_video_worker_exception": "video_worker",
    "preview_playback_port_exception": "port",
}
_PREVIEW_PLAYBACK_CAUGHT_KIND = {
    "coordinator": "playback",
    "audio_worker": "media",
    "video_worker": "media",
    "port": "playback",
}
_STANDARD_LOG_RECORD_FIELDS = frozenset(
    logging.LogRecord(
        _MEDIA_LOGGER_NAME,
        logging.ERROR,
        __file__,
        0,
        "",
        (),
        None,
    ).__dict__
)

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?P<name>api[_-]?key|access[_-]?token|refresh[_-]?token|token|"
    r"secret|password|passwd|credential|authorization|cookie)\b\s*"
    r"(?:=|:)\s*(?:bearer\s+)?(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/-]+=*")
_SENSITIVE_WORD = re.compile(
    r"(?i)\b[a-z0-9_-]*(?:secret|token|password|credential)[a-z0-9_-]*\b"
)
_WINDOWS_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]|\\\\)[^\s,;\]\[(){}<>\"']+")
_POSIX_HOME_PATH = re.compile(r"/(?:users|home)/[^\s,;\]\[(){}<>\"']+")


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_ulong),
        ("data2", ctypes.c_ushort),
        ("data3", ctypes.c_ushort),
        ("data4", ctypes.c_ubyte * 8),
    ]


_FOLDERID_LOCAL_APP_DATA = _Guid(
    0xF1B32785,
    0x6FBA,
    0x4FCF,
    (ctypes.c_ubyte * 8)(0x9D, 0x55, 0x7B, 0x8E, 0x7F, 0x15, 0x70, 0x91),
)

_PWSTR = ctypes.POINTER(ctypes.c_wchar)
_APPMODEL_ERROR_NO_PACKAGE = 15700
_ERROR_INSUFFICIENT_BUFFER = 122
_KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET = 0x00040000


class _LocalDataProviderError(OSError):
    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


class _LifecycleEvent(Enum):
    RUNTIME_STARTED = "runtime_started"
    RUNTIME_STOPPED = "runtime_stopped"


@dataclass(frozen=True, slots=True)
class _FatalExceptionInput:
    """Private, structured input accepted only from the Qt fatal bridge."""

    exception_type: type[BaseException]
    traceback: TracebackType | None
    exception: BaseException | None = None


@dataclass(frozen=True, slots=True)
class _MediaDiagnosticContext:
    """Owner-issued Media correlation and scope fields from one source record."""

    category: str
    phase: str
    lifecycle: str
    late_discarded: bool
    work_correlation: str | None
    subscription_correlation: str | None
    batch_correlation: str | None
    origin: str
    revision: int | None
    evidence_id: str | None
    tab_id: str | None
    session_id: str | None
    runtime_id: str | None
    runtime_generation: int | None
    project_id: str | None
    project_revision: int | None
    source_context_id: str | None
    source_context_revision: int | None


@dataclass(frozen=True, slots=True)
class _MediaLogRecordInput:
    """Validated, still-structured input extracted before any formatting."""

    context: _MediaDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _MediaImportDiagnosticContext:
    """Validated Media Import Review correlation with matrix-fixed rows."""

    category: str
    phase: str
    lifecycle: str
    reason: str
    late_discarded: bool
    origin: str
    review_id: str
    item_id: str
    asset_id: str | None
    code: str
    media_path: str | None = None
    container_stream_index: int | None = None


@dataclass(frozen=True, slots=True)
class _MediaImportReviewInput:
    """Validated Media Import Review input before canonical projection."""

    context: _MediaImportDiagnosticContext
    exception: BaseException | None = None


@dataclass(frozen=True, slots=True)
class _MediaDropDiagnosticContext:
    """Validated Media Panel -> Timeline drop stage correlation.

    The family is a bounded lifecycle trace: it carries one opaque gesture
    correlation, the frozen Asset identity, the target track, the exact edit
    frame time and the window/scale the pointer was resolved in.  It never
    carries the pointer rate, a Project object, a media path or free text.
    """

    category: str
    phase: str
    lifecycle: str
    reason: str
    late_discarded: bool
    origin: str
    gesture_id: str
    asset_id: str | None
    code: str
    track_id: str | None
    at_value: int | None
    at_timescale: int | None
    window_width: int | None
    window_height: int | None
    scale_percent: int | None


@dataclass(frozen=True, slots=True)
class _MediaDropObservationInput:
    """Validated drop lifecycle input before canonical projection."""

    context: _MediaDropDiagnosticContext


@dataclass(frozen=True, slots=True)
class _WorkspaceDiagnosticContext:
    """Validated Workspace correlation for the one admitted event."""

    category: str
    code: str
    phase: str
    lifecycle: str
    origin: str
    operation_id: str
    workspace_id: str
    workspace_revision: int
    command: str
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    command_revision: int


@dataclass(frozen=True, slots=True)
class _WorkspaceOperationDiagnosticContext:
    """Validated G2B Workspace correlation, with ``-`` as the only sentinel."""

    category: str
    owner: str
    code: str
    reason: str
    phase: str
    lifecycle: str
    late_discarded: bool
    origin: str
    invocation_id: str
    operation_id: str
    workspace_id: str
    workspace_revision: int
    command: str
    continuation_id: str
    tab_id: str
    tab_revision: int | None
    session_id: str
    session_revision: int | None
    runtime_id: str
    runtime_revision: int | None
    runtime_generation: int | None
    project_id: str
    project_revision: int | None
    command_revision: int
    effect_id: str
    effect_kind: str


@dataclass(frozen=True, slots=True)
class _WorkspaceProjectionDegradedInput:
    """Validated, still-structured input before exception filtering."""

    context: _WorkspaceDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _WorkspaceOperationFailureInput:
    context: _WorkspaceOperationDiagnosticContext


@dataclass(frozen=True, slots=True)
class _WorkspaceCaughtExceptionInput:
    context: _WorkspaceOperationDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _PreviewAdmissionDiagnosticContext:
    """Validated Preview admission correlation with the contract sentinels."""

    category: str
    code: str
    phase: str
    lifecycle: str
    late_discarded: bool
    origin: str
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    request_id: str
    request_revision: int
    batch: str
    batch_revision: int | None
    subscription: str


@dataclass(frozen=True, slots=True)
class _PreviewAdmissionFailureInput:
    context: _PreviewAdmissionDiagnosticContext


@dataclass(frozen=True, slots=True)
class _PreviewCaughtExceptionInput:
    context: _PreviewAdmissionDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _ExportAdmissionDiagnosticContext:
    """Validated Export admission correlation with closed lifecycle fields."""

    category: str
    code: str
    phase: str
    lifecycle: str
    late_discarded: bool
    origin: str
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    request_id: str
    request_revision: int
    batch: str
    batch_revision: int | None
    subscription: str
    job: str


@dataclass(frozen=True, slots=True)
class _ExportAdmissionFailureInput:
    context: _ExportAdmissionDiagnosticContext


@dataclass(frozen=True, slots=True)
class _ExportCaughtExceptionInput:
    context: _ExportAdmissionDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _ExportBackendDiagnosticContext:
    """Validated Export backend correlation with a bound job lease."""

    category: str
    code: str
    phase: str
    lifecycle: str
    late_discarded: bool
    origin: str
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    request_id: str
    request_revision: int
    job: str
    lease: str


@dataclass(frozen=True, slots=True)
class _ExportBackendFailureInput:
    context: _ExportBackendDiagnosticContext


@dataclass(frozen=True, slots=True)
class _ExportBackendCaughtExceptionInput:
    context: _ExportBackendDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _QtThemeDiagnosticContext:
    """Validated Qt Theme owner identity and failure matrix."""

    category: str
    code: str
    phase: str
    lifecycle: str
    late_discarded: bool
    origin: str
    sink: str


@dataclass(frozen=True, slots=True)
class _QtThemeFailureInput:
    context: _QtThemeDiagnosticContext


@dataclass(frozen=True, slots=True)
class _QtThemeCaughtExceptionInput:
    context: _QtThemeDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _TimelineRendererDiagnosticContext:
    """Validated scalar lifecycle and capability facts from the Qt leaf."""

    category: str
    origin: str
    embedding: str
    backend: str
    device_state: str
    generation: int
    lifecycle: str
    failure_code: str


@dataclass(frozen=True, slots=True)
class _TimelineRendererObservationInput:
    """Validated timeline renderer input before canonical projection."""

    context: _TimelineRendererDiagnosticContext


@dataclass(frozen=True, slots=True)
class _PreviewPlaybackDiagnosticContext:
    """Validated playback correlation shared by all Diagnostics profiles."""

    category: str
    kind: str
    code: str
    phase: str
    lifecycle: str
    late_discarded: bool
    origin: str
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    request_id: str
    request_revision: int
    generation: int
    device_epoch: int
    request_identity: str


@dataclass(frozen=True, slots=True)
class _PreviewPlaybackFailureInput:
    context: _PreviewPlaybackDiagnosticContext


@dataclass(frozen=True, slots=True)
class _PreviewPlaybackCaughtExceptionInput:
    context: _PreviewPlaybackDiagnosticContext
    exception_type: type[BaseException]
    exception: BaseException
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _CanonicalExceptionNode:
    """Already-filtered technical identity for one exception-chain node."""

    relation: str
    exception_type: str
    message: str | None = None


@dataclass(frozen=True, slots=True)
class _CanonicalTracebackFrame:
    """Already-filtered traceback metadata, never source text or locals."""

    filename: str
    function: str
    line: int


@dataclass(frozen=True, slots=True)
class _CanonicalObservation:
    """The application-private source for every Diagnostics sink profile."""

    run_id: str
    ordinal: int
    timestamp: str
    source: str
    event: str | None
    category: str | None
    exception_type: str | None
    exception_chain: tuple[_CanonicalExceptionNode, ...]
    traceback_frames: tuple[_CanonicalTracebackFrame, ...]
    truncations: tuple[str, ...]
    media_context: _MediaDiagnosticContext | None = None
    workspace_context: (
        _WorkspaceDiagnosticContext | _WorkspaceOperationDiagnosticContext | None
    ) = None
    preview_context: _PreviewAdmissionDiagnosticContext | None = None
    export_context: _ExportAdmissionDiagnosticContext | None = None
    export_backend_context: _ExportBackendDiagnosticContext | None = None
    theme_context: _QtThemeDiagnosticContext | None = None
    timeline_context: _TimelineRendererDiagnosticContext | None = None
    playback_context: _PreviewPlaybackDiagnosticContext | None = None
    media_import_context: _MediaImportDiagnosticContext | None = None
    media_drop_context: _MediaDropDiagnosticContext | None = None


@dataclass(frozen=True, slots=True)
class _DiagnosticsMediaViewProjection:
    """Current bounded Media summary for the existing Diagnostics View."""

    summary: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsWorkspaceViewProjection:
    """Bounded Workspace summary for the existing Diagnostics View."""

    summary: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsPreviewViewProjection:
    """Bounded Preview admission summary for the existing Diagnostics View."""

    summary: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsExportViewProjection:
    """Bounded Export admission summary for the existing Diagnostics View."""

    summary: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsQtThemeViewProjection:
    """Bounded Qt Theme summary for the existing Diagnostics View."""

    summary: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsProfiles:
    """Independent sink projections produced from one filtered observation."""

    file: bytes
    view: (
        _DiagnosticsMediaViewProjection
        | _DiagnosticsWorkspaceViewProjection
        | _DiagnosticsPreviewViewProjection
        | _DiagnosticsExportViewProjection
        | _DiagnosticsQtThemeViewProjection
        | None
    )
    copy: _DiagnosticsCopyPayload | None
    debug: bytes


@dataclass(frozen=True, slots=True)
class _DiagnosticsProductSnapshot:
    """Product-safe values consumed by the private Qt Diagnostics view."""

    observed_at: str
    application_version: str
    build: str
    platform: str
    capabilities: tuple[tuple[str, str], ...]
    errors: tuple[str, ...]
    tasks: tuple[str, ...]
    recovery_status: str
    log_status: str
    disk_status: str
    path_status: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsCopyPayload:
    """One independently generated, already-redacted Copy Summary payload."""

    text: str
    categories: tuple[str, ...]
    owner: str
    path_depth: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsDetailsProjection:
    """Details-only values; these never participate in Copy Summary generation."""

    items: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class _DiagnosticsDirectoryObservation:
    """Private directory fact used by the view without exposing raw errors."""

    path: Path | None
    exists: bool
    has_logs: bool
    failure_category: str | None


class LocalDiagnosticsRuntime:
    """Own the private, redacted application-local file sink for one run."""

    def __init__(
        self,
        *,
        _terminal_capability: object | None = None,
        _application_version: str | None = None,
    ) -> None:
        self._lock = RLock()
        self._active_log_path: Path | None = None
        self._closed = False
        self._degraded_reason: str | None = None
        self._event_ordinal = 0
        self._log_directory: Path | None = None
        self._media_log_handler: _MediaDiagnosticsLogHandler | None = None
        self._diagnostics_alias_key = secrets.token_bytes(32)
        self._current_diagnostics_source: str | None = None
        self._current_diagnostics_summary: str | None = None
        self._media_copy_context: _MediaDiagnosticContext | None = None
        self._workspace_copy_context: (
            _WorkspaceDiagnosticContext | _WorkspaceOperationDiagnosticContext | None
        ) = None
        self._preview_copy_context: _PreviewAdmissionDiagnosticContext | None = None
        self._export_copy_context: (
            _ExportAdmissionDiagnosticContext
            | _ExportBackendDiagnosticContext
            | None
        ) = None
        self._theme_copy_context: _QtThemeDiagnosticContext | None = None
        self._playback_copy_context: _PreviewPlaybackDiagnosticContext | None = None
        self._timeline_observation_count = 0
        self._current_preview_category: str | None = None
        self._current_export_category: str | None = None
        self._current_theme_category: str | None = None
        self._run_id = uuid4().hex
        self._terminal_capability = _terminal_capability
        self._application_version = _application_version
        self._workspace_observer_instance = _WorkspaceDiagnosticsObserver(self)

    @classmethod
    def start(
        cls,
        *,
        _terminal_capability: object | None = None,
        _application_version: str | None = None,
    ) -> LocalDiagnosticsRuntime:
        runtime = cls(
            _terminal_capability=_terminal_capability,
            _application_version=_application_version,
        )
        try:
            runtime._install_media_log_handler()
            if runtime._terminal_capability is not None:
                runtime._terminal_capability._bind_runtime()
            runtime._start_file_sink()
            runtime._record_lifecycle(_LifecycleEvent.RUNTIME_STARTED)
        except BaseException:
            runtime._remove_media_log_handler()
            raise
        return runtime

    @property
    def active_log_path(self) -> Path | None:
        return self._active_log_path

    @property
    def degraded_reason(self) -> str | None:
        return self._degraded_reason

    @property
    def log_directory(self) -> Path | None:
        return self._log_directory

    @property
    def logging_degraded(self) -> bool:
        return self._degraded_reason is not None

    def _workspace_observer(self) -> _WorkspaceDiagnosticsObserver:
        """Return the one private observer owned by this runtime."""

        return self._workspace_observer_instance

    def _product_snapshot(self) -> _DiagnosticsProductSnapshot:
        """Return the current default-view projection without reading log files."""

        with self._lock:
            diagnostics_summary = self._current_diagnostics_summary
        try:
            directory = self._log_directory_observation()
        except OSError as error:
            directory = _DiagnosticsDirectoryObservation(
                self._log_directory,
                False,
                False,
                _directory_failure_category(error),
            )
        log_status = _directory_status_text(directory)
        path_status = "Available" if directory.exists and directory.failure_category is None else "Unavailable"
        return _DiagnosticsProductSnapshot(
            observed_at=_utc_now().isoformat(timespec="seconds"),
            application_version=_safe_product_value(self._application_version),
            build=_safe_product_value(self._application_version),
            platform=_platform_description(),
            capabilities=(
                ("Local diagnostics runtime", "Available"),
                ("Redaction", "Available"),
                ("Local log file", log_status),
                ("Network upload", "Not provided"),
            ),
            errors=(
                (diagnostics_summary,)
                if diagnostics_summary is not None
                else ("No current error recorded.",)
            ),
            tasks=("No active or recent task summary.",),
            recovery_status="No recovery status available.",
            log_status=log_status,
            disk_status="Not collected.",
            path_status=path_status,
        )

    def _copy_summary_payload(self) -> _DiagnosticsCopyPayload:
        """Build a fresh product-redacted text payload for one explicit Copy."""

        with self._lock:
            current_source = self._current_diagnostics_source
            media_copy_context = (
                self._media_copy_context if current_source == "media" else None
            )
            workspace_copy_context = (
                self._workspace_copy_context
                if current_source == _WORKSPACE_SOURCE
                else None
            )
            preview_copy_context = (
                self._preview_copy_context
                if current_source == _PREVIEW_SOURCE
                and self._current_preview_category == _PREVIEW_CATEGORY
                else None
            )
            export_copy_context = (
                self._export_copy_context
                if current_source == _EXPORT_SOURCE
                and self._current_export_category
                in {_EXPORT_CATEGORY, _EXPORT_BACKEND_CATEGORY}
                else None
            )
            theme_copy_context = (
                self._theme_copy_context
                if current_source == _QT_THEME_SOURCE
                and self._current_theme_category == _QT_THEME_CATEGORY
                else None
            )
            playback_copy_context = (
                self._playback_copy_context
                if current_source == _PREVIEW_SOURCE
                and self._current_preview_category == _PREVIEW_PLAYBACK_CATEGORY
                else None
            )
            media_copy_lines = (
                None
                if media_copy_context is None
                else _media_copy_summary_lines(media_copy_context, self._diagnostics_alias)
            )
            workspace_copy_lines = (
                None
                if workspace_copy_context is None
                else (
                    _workspace_g2b_copy_summary_lines(
                        workspace_copy_context,
                        self._diagnostics_alias,
                    )
                    if isinstance(
                        workspace_copy_context,
                        _WorkspaceOperationDiagnosticContext,
                    )
                    else _workspace_copy_summary_lines(
                        workspace_copy_context,
                        self._diagnostics_alias,
                    )
                )
            )
            preview_copy_lines = (
                None
                if preview_copy_context is None
                else _preview_copy_summary_lines(
                    preview_copy_context,
                    self._diagnostics_alias,
                )
            )
            export_copy_lines = (
                None
                if export_copy_context is None
                else (
                    _export_backend_copy_summary_lines(
                        export_copy_context,
                        self._diagnostics_alias,
                    )
                    if isinstance(
                        export_copy_context,
                        _ExportBackendDiagnosticContext,
                    )
                    else _export_copy_summary_lines(
                        export_copy_context,
                        self._diagnostics_alias,
                    )
                )
            )
            theme_copy_lines = (
                None
                if theme_copy_context is None
                else _qt_theme_copy_summary_lines(
                    theme_copy_context,
                    self._diagnostics_alias,
                )
            )
            playback_copy_lines = (
                None
                if playback_copy_context is None
                else _preview_playback_copy_summary_lines(
                    playback_copy_context,
                    self._diagnostics_alias,
                )
            )
        snapshot = self._product_snapshot()
        lines = [
            "Movix Diagnostics Summary",
            f"Application version: {_safe_product_value(snapshot.application_version)}",
            f"Build: {_safe_product_value(snapshot.build)}",
            f"Platform: {_safe_product_value(snapshot.platform)}",
            f"Observed: {_safe_product_value(snapshot.observed_at)}",
            "Capabilities:",
        ]
        lines.extend(
            f"- {_safe_product_value(name)}: {_safe_product_value(value)}"
            for name, value in snapshot.capabilities
        )
        if workspace_copy_context is not None:
            error_lines = (
                "Current Workspace Diagnostics:",
                *workspace_copy_lines,
            )
        elif preview_copy_context is not None:
            error_lines = (
                "Current Preview Admission Diagnostics:",
                *preview_copy_lines,
            )
        elif export_copy_context is not None:
            error_lines = (
                (
                    "Current Export Backend Diagnostics:"
                    if isinstance(
                        export_copy_context,
                        _ExportBackendDiagnosticContext,
                    )
                    else "Current Export Admission Diagnostics:"
                ),
                *export_copy_lines,
            )
        elif theme_copy_context is not None:
            error_lines = (
                "Current Qt Theme Diagnostics:",
                *theme_copy_lines,
            )
        elif playback_copy_context is not None:
            error_lines = (
                "Current Preview Playback Diagnostics:",
                *playback_copy_lines,
            )
        elif media_copy_context is not None:
            error_lines = (
                "Current Media Diagnostics:",
                *media_copy_lines,
            )
        else:
            error_lines = tuple(snapshot.errors)
        lines.extend(
            (
                "Errors:",
                *(f"- {_safe_product_value(value)}" for value in error_lines),
                "Tasks:",
                *(
                    f"- {_safe_product_value(value)}"
                    for value in snapshot.tasks
                ),
                f"Recovery: {_safe_product_value(snapshot.recovery_status)}",
                f"Log: {_safe_product_value(snapshot.log_status)}",
                f"Disk: {_safe_product_value(snapshot.disk_status)}",
                f"Path: {_safe_product_value(snapshot.path_status)}",
                "Data categories: version/platform, capabilities, stable errors, task/disk state, time.",
                "Owner: application-global.",
                "Path depth: none; file names, AI intent, service errors and Project fragments: none.",
            )
        )
        text = "\n".join(_safe_product_value(line) for line in lines)
        return _DiagnosticsCopyPayload(
            text=text,
            categories=(
                "version/platform",
                "capabilities",
                "stable errors",
                "task/disk state",
                "time",
            ),
            owner="application-global",
            path_depth="none",
        )

    def _details_projection(self) -> _DiagnosticsDetailsProjection:
        """Return the separately authorized, current-session Details projection."""

        with self._lock:
            workspace_context = (
                self._workspace_copy_context
                if self._current_diagnostics_source == _WORKSPACE_SOURCE
                else None
            )
            workspace_items = (
                ()
                if workspace_context is None
                else (
                    _workspace_g2b_details_items(
                        workspace_context,
                        self._diagnostics_alias,
                    )
                    if isinstance(
                        workspace_context,
                        _WorkspaceOperationDiagnosticContext,
                    )
                    else _workspace_details_items(
                        workspace_context,
                        self._diagnostics_alias,
                    )
                )
            )
            preview_context = (
                self._preview_copy_context
                if self._current_diagnostics_source == _PREVIEW_SOURCE
                and self._current_preview_category == _PREVIEW_CATEGORY
                else None
            )
            preview_items = (
                ()
                if preview_context is None
                else _preview_details_items(
                    preview_context,
                    self._diagnostics_alias,
                )
            )
            export_context = (
                self._export_copy_context
                if self._current_diagnostics_source == _EXPORT_SOURCE
                and self._current_export_category
                in {_EXPORT_CATEGORY, _EXPORT_BACKEND_CATEGORY}
                else None
            )
            export_items = (
                ()
                if export_context is None
                else (
                    _export_backend_details_items(
                        export_context,
                        self._diagnostics_alias,
                    )
                    if isinstance(export_context, _ExportBackendDiagnosticContext)
                    else _export_details_items(
                        export_context,
                        self._diagnostics_alias,
                    )
                )
            )
            theme_context = (
                self._theme_copy_context
                if self._current_diagnostics_source == _QT_THEME_SOURCE
                and self._current_theme_category == _QT_THEME_CATEGORY
                else None
            )
            theme_items = (
                ()
                if theme_context is None
                else _qt_theme_details_items(
                    theme_context,
                    self._diagnostics_alias,
                )
            )
            playback_context = (
                self._playback_copy_context
                if self._current_diagnostics_source == _PREVIEW_SOURCE
                and self._current_preview_category == _PREVIEW_PLAYBACK_CATEGORY
                else None
            )
            playback_items = (
                ()
                if playback_context is None
                else _preview_playback_details_items(
                    playback_context,
                    self._diagnostics_alias,
                )
            )
        directory = self._log_directory
        if directory is None:
            path = "Unavailable"
        else:
            path = _redact_event(str(directory), redact_paths=False)
        try:
            observation = self._log_directory_observation()
        except OSError as error:
            observation = _DiagnosticsDirectoryObservation(
                directory,
                False,
                False,
                _directory_failure_category(error),
            )
        logging_state = _directory_status_text(observation)
        degraded_reason = (
            "None"
            if observation.failure_category is None
            and self._degraded_reason is None
            else _safe_category(
                observation.failure_category
                or self._degraded_reason
                or "directory_unavailable"
            )
        )
        return _DiagnosticsDetailsProjection(
            items=(
                ("Log directory", path),
                ("Logging state", logging_state),
                ("Degraded reason", degraded_reason),
                *workspace_items,
                *(
                    playback_items
                    if playback_context is not None
                    else export_items
                    if export_context is not None
                    else preview_items
                    if preview_context is not None
                    else theme_items
                ),
            )
        )

    def _log_directory_for_open(self) -> Path:
        """Return the verified path owned by this runtime, without fallback."""

        observation = self._log_directory_observation(
            repair_missing=True,
            verify_writable=True,
        )
        if observation.failure_category is not None or observation.path is None:
            raise _directory_failure_error(
                observation.failure_category or "directory_unavailable"
            )
        return observation.path

    def _log_directory_observation_for_open(self) -> _DiagnosticsDirectoryObservation:
        """Return the verified path and log presence for one Open action."""

        return self._log_directory_observation(
            repair_missing=True,
            verify_writable=True,
        )

    def _log_directory_observation(
        self,
        *,
        repair_missing: bool = False,
        verify_writable: bool = False,
    ) -> _DiagnosticsDirectoryObservation:
        directory = self._log_directory
        if directory is None:
            return _DiagnosticsDirectoryObservation(
                None,
                False,
                False,
                _stable_directory_failure(self._degraded_reason),
            )

        exists = False
        try:
            if not directory.is_absolute():
                raise OSError(errno.EINVAL, "directory is not absolute")
            if directory.is_symlink():
                raise OSError(errno.ELOOP, "directory was replaced")
            exists = directory.exists()
            recreated = False
            if not exists:
                if not repair_missing:
                    return _DiagnosticsDirectoryObservation(
                        directory,
                        False,
                        False,
                        "directory_missing",
                    )
                directory.mkdir(parents=True, exist_ok=True)
                recreated = True
                exists = True
            if directory.is_symlink():
                raise OSError(errno.ELOOP, "directory was replaced")
            if not directory.is_dir():
                raise OSError(errno.ENOTDIR, "directory is unavailable")
            if verify_writable or recreated:
                _probe_log_directory(directory)
            return _DiagnosticsDirectoryObservation(
                directory,
                True,
                _contains_movix_logs(directory),
                None,
            )
        except OSError as error:
            return _DiagnosticsDirectoryObservation(
                directory,
                exists,
                False,
                _directory_failure_category(error),
            )

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                self._record_lifecycle(_LifecycleEvent.RUNTIME_STOPPED)
            finally:
                self._closed = True
                self._remove_media_log_handler()

    def _install_media_log_handler(self) -> None:
        with self._lock:
            if self._media_log_handler is not None:
                raise RuntimeError("Media diagnostics handler is already installed")
            logger = logging.getLogger(_MEDIA_LOGGER_NAME)
            logger.propagate = False
            if any(
                isinstance(handler, _MediaDiagnosticsLogHandler)
                for handler in logger.handlers
            ):
                raise RuntimeError("Media diagnostics handler is already owned")
            handler = _MediaDiagnosticsLogHandler(self)
            logger.addHandler(handler)
            self._media_log_handler = handler

    def _remove_media_log_handler(self) -> None:
        handler = self._media_log_handler
        if handler is None:
            return
        logging.getLogger(_MEDIA_LOGGER_NAME).removeHandler(handler)
        self._media_log_handler = None

    def _record_lifecycle(self, event: _LifecycleEvent) -> None:
        """Project one whitelisted lifecycle observation through all profiles."""

        with self._lock:
            if type(event) is not _LifecycleEvent:
                raise TypeError("event must be a local diagnostics lifecycle event")

            if self._closed:
                return

            self._event_ordinal += 1
            observation = _canonical_lifecycle_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                event=event,
            )
            self._dispatch_canonical_observation(observation)

    def _record_fatal_exception(self, fatal_input: _FatalExceptionInput) -> None:
        """Deliver one redacted, bounded fatal projection to each live sink."""

        with self._lock:
            if type(fatal_input) is not _FatalExceptionInput:
                raise TypeError("fatal input must be a private fatal exception input")
            if self._closed:
                return

            self._event_ordinal += 1
            observation = _canonical_fatal_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                fatal_input=fatal_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_media_log_record(self, record_input: _MediaLogRecordInput) -> None:
        """Consume one validated source record without exposing logging objects."""

        with self._lock:
            if type(record_input) is not _MediaLogRecordInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_media_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_workspace_projection_degraded(
        self,
        record_input: _WorkspaceProjectionDegradedInput,
    ) -> None:
        """Consume the one validated Workspace event without changing its result."""

        with self._lock:
            if type(record_input) is not _WorkspaceProjectionDegradedInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_workspace_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_workspace_operation_failure(
        self,
        record_input: _WorkspaceOperationFailureInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _WorkspaceOperationFailureInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_workspace_operation_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_workspace_caught_exception(
        self,
        record_input: _WorkspaceCaughtExceptionInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _WorkspaceCaughtExceptionInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_workspace_operation_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_preview_admission_failure(
        self,
        record_input: _PreviewAdmissionFailureInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _PreviewAdmissionFailureInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_preview_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_preview_caught_exception(
        self,
        record_input: _PreviewCaughtExceptionInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _PreviewCaughtExceptionInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_preview_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_export_admission_failure(
        self,
        record_input: _ExportAdmissionFailureInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _ExportAdmissionFailureInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_export_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_export_caught_exception(
        self,
        record_input: _ExportCaughtExceptionInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _ExportCaughtExceptionInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_export_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_export_backend_failure(
        self,
        record_input: _ExportBackendFailureInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _ExportBackendFailureInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_export_backend_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_export_backend_caught_exception(
        self,
        record_input: _ExportBackendCaughtExceptionInput,
    ) -> None:
        with self._lock:
            if (
                type(record_input) is not _ExportBackendCaughtExceptionInput
                or self._closed
            ):
                return
            self._event_ordinal += 1
            observation = _canonical_export_backend_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_qt_theme_failure(
        self,
        record_input: _QtThemeFailureInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _QtThemeFailureInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_qt_theme_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_qt_theme_caught_exception(
        self,
        record_input: _QtThemeCaughtExceptionInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _QtThemeCaughtExceptionInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_qt_theme_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_preview_playback_failure(
        self,
        record_input: _PreviewPlaybackFailureInput,
    ) -> None:
        with self._lock:
            if type(record_input) is not _PreviewPlaybackFailureInput or self._closed:
                return
            self._event_ordinal += 1
            observation = _canonical_preview_playback_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_preview_playback_caught_exception(
        self,
        record_input: _PreviewPlaybackCaughtExceptionInput,
    ) -> None:
        with self._lock:
            if (
                type(record_input) is not _PreviewPlaybackCaughtExceptionInput
                or self._closed
            ):
                return
            self._event_ordinal += 1
            observation = _canonical_preview_playback_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)

    def _record_timeline_renderer_observation(
        self,
        record_input: _TimelineRendererObservationInput,
    ) -> bool:
        """Consume one bounded Timeline renderer observation."""

        with self._lock:
            if (
                type(record_input) is not _TimelineRendererObservationInput
                or self._closed
                or self._timeline_observation_count
                >= _MAX_TIMELINE_RENDERER_OBSERVATIONS
            ):
                return False
            self._timeline_observation_count += 1
            self._event_ordinal += 1
            observation = _canonical_timeline_renderer_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)
            return True

    def _record_media_import_review(
        self,
        record_input: _MediaImportReviewInput,
    ) -> bool:
        """Consume one validated Media Import Review observation."""

        with self._lock:
            if (
                type(record_input) is not _MediaImportReviewInput
                or self._closed
            ):
                return False
            self._event_ordinal += 1
            observation = _canonical_media_import_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)
            return True

    def _record_media_drop_lifecycle(
        self,
        record_input: _MediaDropObservationInput,
    ) -> bool:
        """Consume one validated Media Panel -> Timeline drop stage row."""

        with self._lock:
            if (
                type(record_input) is not _MediaDropObservationInput
                or self._closed
            ):
                return False
            self._event_ordinal += 1
            observation = _canonical_media_drop_observation(
                run_id=self._run_id,
                ordinal=self._event_ordinal,
                timestamp=_utc_now().isoformat(timespec="milliseconds"),
                record_input=record_input,
            )
            self._dispatch_canonical_observation(observation)
            return True

    def _dispatch_canonical_observation(self, observation: _CanonicalObservation) -> None:
        """Validate once, then independently project the active runtime sinks."""

        _validate_canonical_observation(observation)
        profiles = _project_canonical_observation(
            observation,
            alias=self._diagnostics_alias,
        )
        if profiles.view is not None:
            self._current_diagnostics_source = observation.source
            self._current_diagnostics_summary = profiles.view.summary
            if observation.source == _PREVIEW_SOURCE:
                self._current_preview_category = observation.category
            elif observation.source == _EXPORT_SOURCE:
                self._current_export_category = observation.category
            elif observation.source == _QT_THEME_SOURCE:
                self._current_theme_category = observation.category
        if observation.media_context is not None:
            self._media_copy_context = observation.media_context
        if (
            observation.preview_context is not None
            and not observation.preview_context.late_discarded
        ):
            self._preview_copy_context = observation.preview_context
        if (
            observation.export_context is not None
            and not observation.export_context.late_discarded
        ):
            self._export_copy_context = observation.export_context
        if (
            observation.export_backend_context is not None
            and not observation.export_backend_context.late_discarded
        ):
            self._export_copy_context = observation.export_backend_context
        if (
            observation.theme_context is not None
            and not observation.theme_context.late_discarded
        ):
            self._theme_copy_context = observation.theme_context
        if (
            observation.playback_context is not None
            and not observation.playback_context.late_discarded
        ):
            self._playback_copy_context = observation.playback_context
        if (
            observation.workspace_context is not None
            and not isinstance(
                observation.workspace_context,
                _WorkspaceOperationDiagnosticContext,
            )
            or (
                isinstance(
                    observation.workspace_context,
                    _WorkspaceOperationDiagnosticContext,
                )
                and not observation.workspace_context.late_discarded
            )
        ):
            self._workspace_copy_context = observation.workspace_context

        # A8 terminal loss exits the process itself and therefore wins over file I/O.
        if self._terminal_capability is not None:
            self._terminal_capability._write_debug_projection(profiles.debug)

        if self.logging_degraded:
            return

        if not profiles.file:
            return
        try:
            self._write_file_projection(profiles.file)
        except OSError as error:
            self._mark_degraded(_reason_from_error(error))

    def _write_file_projection(self, projection: bytes) -> None:
        """Write one already-filtered file profile through the sole file writer."""

        active_log_path = self._require_active_log_path()
        if not active_log_path.exists():
            self._create_active_log()
        if (
            active_log_path.stat().st_size
            and active_log_path.stat().st_size + len(projection) > _MAX_ACTIVE_LOG_BYTES
        ):
            self._rotate_active_log()
        with active_log_path.open("ab") as log_file:
            log_file.write(projection)
            log_file.flush()
            os.fsync(log_file.fileno())
        self._enforce_retention()

    def _diagnostics_alias(self, kind: str, value: str | None) -> str:
        if value is None:
            return "-"
        digest = hmac.new(
            self._diagnostics_alias_key,
            f"{kind}\x00{value}".encode("utf-8", "surrogatepass"),
            hashlib.sha256,
        ).hexdigest()
        alias_kind = "".join(
            character
            if character in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_"
            else "_"
            for character in kind
        ).strip("_") or "identity"
        return f"{alias_kind.title()}-{digest}"

    def _start_file_sink(self) -> None:
        try:
            directory = _resolve_log_directory()
            self._log_directory = directory
            self._active_log_path = directory / _ACTIVE_LOG_NAME
            if self._active_log_path.exists():
                self._archive_previous_active_log()
            else:
                self._create_active_log()
            self._enforce_retention()
        except (OSError, ValueError, TypeError) as error:
            self._mark_degraded(_reason_from_error(error))

    def _rotate_active_log(self) -> None:
        active_log_path = self._require_active_log_path()
        if active_log_path.exists():
            if not active_log_path.is_file():
                raise OSError(errno.EISDIR, "active log path is not a file")
            active_log_path.replace(self._next_history_log_path("rotated"))
        self._create_active_log()
        self._enforce_retention()

    def _archive_previous_active_log(self) -> None:
        active_log_path = self._require_active_log_path()
        if not active_log_path.is_file():
            raise OSError(errno.EISDIR, "active log path is not a file")
        status = "complete" if self._has_clean_shutdown(active_log_path) else "partial"
        active_log_path.replace(self._next_history_log_path(status))
        self._create_active_log()
        self._enforce_retention()

    def _create_active_log(self) -> None:
        active_log_path = self._require_active_log_path()
        with active_log_path.open("ab") as log_file:
            log_file.flush()
            os.fsync(log_file.fileno())

    def _enforce_retention(self) -> None:
        directory = self._require_log_directory()
        now = _utc_now()
        for history_path in self._history_log_paths():
            modified_at = datetime.fromtimestamp(history_path.stat().st_mtime, tz=UTC)
            if now - modified_at > _MAX_HISTORY_AGE:
                history_path.unlink()

        histories = self._history_log_paths()
        while len(histories) > _MAX_HISTORY_LOGS:
            histories.pop(0).unlink()

        active_log_path = self._require_active_log_path()
        total_size = active_log_path.stat().st_size + sum(
            history_path.stat().st_size for history_path in histories
        )
        while total_size > _MAX_TOTAL_LOG_BYTES and histories:
            oldest = histories.pop(0)
            total_size -= oldest.stat().st_size
            oldest.unlink()

        if not directory.is_dir():
            raise OSError(errno.ENOENT, "log directory is unavailable")

    def _history_log_paths(self) -> list[Path]:
        directory = self._require_log_directory()
        histories = [
            path
            for path in directory.iterdir()
            if path.is_file()
            and path.name.startswith(_HISTORY_LOG_PREFIX)
            and path.suffix == ".log"
        ]
        return sorted(histories, key=lambda path: (path.stat().st_mtime, path.name))

    def _next_history_log_path(self, status: str) -> Path:
        directory = self._require_log_directory()
        timestamp = _utc_now().strftime("%Y%m%dT%H%M%S%fZ")
        return directory / f"{_HISTORY_LOG_PREFIX}{status}-{timestamp}-{uuid4().hex}.log"

    @staticmethod
    def _has_clean_shutdown(active_log_path: Path) -> bool:
        with active_log_path.open("rb") as log_file:
            log_file.seek(max(0, active_log_path.stat().st_size - 1024))
            tail = log_file.read()
        return tail.rstrip().endswith(b"event=runtime_stopped")

    def _require_active_log_path(self) -> Path:
        if self._active_log_path is None:
            raise OSError(errno.ENOENT, "active log path is unavailable")
        return self._active_log_path

    def _require_log_directory(self) -> Path:
        if self._log_directory is None:
            raise OSError(errno.ENOENT, "log directory is unavailable")
        return self._log_directory

    def _mark_degraded(self, reason: str) -> None:
        if self._degraded_reason is None:
            self._degraded_reason = reason


def create_local_diagnostics_runtime(
    *,
    _terminal_capability: object | None = None,
    _application_version: str | None = None,
) -> LocalDiagnosticsRuntime:
    """Create the private runtime consumed by the sole Qt composition root."""

    return LocalDiagnosticsRuntime.start(
        _terminal_capability=_terminal_capability,
        _application_version=_application_version,
    )


class _WorkspaceDiagnosticsObserver:
    """Application-private typed intake for the one admitted Workspace event."""

    def __init__(self, runtime: LocalDiagnosticsRuntime) -> None:
        self._runtime = runtime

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
    ) -> bool:
        record_input = _validate_workspace_projection_degraded_input(
            source=source,
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            origin=origin,
            operation_id=operation_id,
            workspace_id=workspace_id,
            workspace_revision=workspace_revision,
            command=command,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            command_revision=command_revision,
            exception=exception,
        )
        if record_input is None:
            return False
        self._runtime._record_workspace_projection_degraded(record_input)
        return True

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
    ) -> bool:
        record_input = _validate_workspace_operation_input(
            source=source,
            category=category,
            owner=owner,
            code=code,
            reason=reason,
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
            tab_id=tab_id,
            tab_revision=tab_revision,
            session_id=session_id,
            session_revision=session_revision,
            runtime_id=runtime_id,
            runtime_revision=runtime_revision,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            command_revision=command_revision,
            effect_id=None,
            effect_kind=None,
            exception=None,
        )
        if not isinstance(record_input, _WorkspaceOperationFailureInput):
            return False
        self._runtime._record_workspace_operation_failure(record_input)
        return True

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
    ) -> bool:
        record_input = _validate_workspace_operation_input(
            source=source,
            category=category,
            owner=None,
            code=code,
            reason=None,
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
            tab_id=tab_id,
            tab_revision=tab_revision,
            session_id=session_id,
            session_revision=session_revision,
            runtime_id=runtime_id,
            runtime_revision=runtime_revision,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            command_revision=command_revision,
            effect_id=effect_id,
            effect_kind=effect_kind,
            exception=exception,
        )
        if not isinstance(record_input, _WorkspaceCaughtExceptionInput):
            return False
        self._runtime._record_workspace_caught_exception(record_input)
        return True

    def _observe_preview_admission_failure(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        batch: str | None,
        batch_revision: int | None,
        subscription: str | None,
    ) -> bool:
        record_input = _validate_preview_admission_input(
            source=source,
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            batch=batch,
            batch_revision=batch_revision,
            subscription=subscription,
            exception=None,
        )
        if not isinstance(record_input, _PreviewAdmissionFailureInput):
            return False
        self._runtime._record_preview_admission_failure(record_input)
        return True

    def _observe_preview_caught_exception(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        batch: str | None,
        batch_revision: int | None,
        subscription: str | None,
        exception: BaseException,
    ) -> bool:
        record_input = _validate_preview_admission_input(
            source=source,
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            batch=batch,
            batch_revision=batch_revision,
            subscription=subscription,
            exception=exception,
        )
        if not isinstance(record_input, _PreviewCaughtExceptionInput):
            return False
        self._runtime._record_preview_caught_exception(record_input)
        return True

    def _observe_export_preflight_or_plan_failure(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        batch: str | None,
        batch_revision: int | None,
        subscription: str | None,
        job: str | None,
    ) -> bool:
        record_input = _validate_export_admission_input(
            source=source,
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            batch=batch,
            batch_revision=batch_revision,
            subscription=subscription,
            job=job,
            exception=None,
        )
        if not isinstance(record_input, _ExportAdmissionFailureInput):
            return False
        self._runtime._record_export_admission_failure(record_input)
        return True

    def _observe_export_caught_exception(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        batch: str | None,
        batch_revision: int | None,
        subscription: str | None,
        job: str | None,
        exception: BaseException,
    ) -> bool:
        record_input = _validate_export_admission_input(
            source=source,
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            batch=batch,
            batch_revision=batch_revision,
            subscription=subscription,
            job=job,
            exception=exception,
        )
        if not isinstance(record_input, _ExportCaughtExceptionInput):
            return False
        self._runtime._record_export_caught_exception(record_input)
        return True

    def _observe_export_backend_failure(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        job: str,
        lease: str,
    ) -> bool:
        record_input = _validate_export_backend_input(
            source=source,
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            job=job,
            lease=lease,
            exception=None,
        )
        if not isinstance(record_input, _ExportBackendFailureInput):
            return False
        self._runtime._record_export_backend_failure(record_input)
        return True

    def _observe_export_backend_caught_exception(
        self,
        *,
        source: str,
        category: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        job: str,
        lease: str,
        exception: BaseException,
    ) -> bool:
        record_input = _validate_export_backend_input(
            source=source,
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            job=job,
            lease=lease,
            exception=exception,
        )
        if not isinstance(record_input, _ExportBackendCaughtExceptionInput):
            return False
        self._runtime._record_export_backend_caught_exception(record_input)
        return True

    def _observe_qt_theme_projection_failure(
        self,
        *,
        source: str,
        category: str,
        origin: str,
        sink: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        exception: BaseException | None,
    ) -> bool:
        record_input = _validate_qt_theme_input(
            source=source,
            category=category,
            origin=origin,
            sink=sink,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            exception=exception,
        )
        if isinstance(record_input, _QtThemeCaughtExceptionInput):
            self._runtime._record_qt_theme_caught_exception(record_input)
            return True
        if isinstance(record_input, _QtThemeFailureInput):
            self._runtime._record_qt_theme_failure(record_input)
            return True
        return False

    def _observe_timeline_renderer_runtime_observation(
        self,
        *,
        source: str,
        category: str,
        origin: str,
        embedding: str,
        backend: str,
        device_state: str,
        generation: int,
        lifecycle: str,
        failure_code: str = "-",
    ) -> bool:
        record_input = _validate_timeline_renderer_input(
            source=source,
            category=category,
            origin=origin,
            embedding=embedding,
            backend=backend,
            device_state=device_state,
            generation=generation,
            lifecycle=lifecycle,
            failure_code=failure_code,
        )
        if record_input is None:
            return False
        return self._runtime._record_timeline_renderer_observation(record_input)

    def _observe_media_import_review(
        self,
        *,
        source: str,
        category: str,
        origin: str,
        review_id: str,
        item_id: str,
        asset_id: str | None,
        code: str,
        late_discarded: bool = False,
        media_path: str | None = None,
        container_stream_index: int | None = None,
        exception: BaseException | None = None,
    ) -> bool:
        """Validate and admit one Media Import Review outcome."""

        record_input = _validate_media_import_input(
            source=source,
            category=category,
            origin=origin,
            review_id=review_id,
            item_id=item_id,
            asset_id=asset_id,
            code=code,
            late_discarded=late_discarded,
            media_path=media_path,
            container_stream_index=container_stream_index,
            exception=exception,
        )
        if record_input is None:
            return False
        return self._runtime._record_media_import_review(record_input)

    def _observe_media_drop_lifecycle(
        self,
        *,
        source: str,
        category: str,
        origin: str,
        gesture_id: str,
        asset_id: str | None,
        code: str,
        reason: str = "-",
        late_discarded: bool = False,
        track_id: str | None = None,
        at_value: int | None = None,
        at_timescale: int | None = None,
        window_width: int | None = None,
        window_height: int | None = None,
        scale_percent: int | None = None,
    ) -> bool:
        """Validate and admit one bounded Media drop stage transition."""

        record_input = _validate_media_drop_input(
            source=source,
            category=category,
            origin=origin,
            gesture_id=gesture_id,
            asset_id=asset_id,
            code=code,
            reason=reason,
            late_discarded=late_discarded,
            track_id=track_id,
            at_value=at_value,
            at_timescale=at_timescale,
            window_width=window_width,
            window_height=window_height,
            scale_percent=scale_percent,
        )
        if record_input is None:
            return False
        return self._runtime._record_media_drop_lifecycle(record_input)

    def _observe_preview_playback_failure(
        self,
        *,
        source: str,
        category: str,
        kind: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        generation: int,
        device_epoch: int,
        request_identity: str,
    ) -> bool:
        record_input = _validate_preview_playback_input(
            source=source,
            category=category,
            kind=kind,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            generation=generation,
            device_epoch=device_epoch,
            request_identity=request_identity,
            exception=None,
        )
        if not isinstance(record_input, _PreviewPlaybackFailureInput):
            return False
        self._runtime._record_preview_playback_failure(record_input)
        return True

    def _observe_preview_playback_caught_exception(
        self,
        *,
        source: str,
        category: str,
        kind: str,
        code: str,
        phase: str,
        lifecycle: str,
        late_discarded: bool,
        origin: str,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project_id: str,
        project_revision: int,
        source_context_id: str,
        source_context_revision: int,
        request_id: str,
        request_revision: int,
        generation: int,
        device_epoch: int,
        request_identity: str,
        exception: BaseException,
    ) -> bool:
        record_input = _validate_preview_playback_input(
            source=source,
            category=category,
            kind=kind,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            late_discarded=late_discarded,
            origin=origin,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            source_context_id=source_context_id,
            source_context_revision=source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
            generation=generation,
            device_epoch=device_epoch,
            request_identity=request_identity,
            exception=exception,
        )
        if not isinstance(record_input, _PreviewPlaybackCaughtExceptionInput):
            return False
        self._runtime._record_preview_playback_caught_exception(record_input)
        return True


class _MediaDiagnosticsLogHandler(logging.Handler):
    """Consume only the closed Media source record shape for one runtime."""

    def __init__(self, runtime: LocalDiagnosticsRuntime) -> None:
        super().__init__(level=logging.NOTSET)
        self._runtime = runtime

    def emit(self, record: logging.LogRecord) -> None:
        # A logging handler must not become a new failure path for Media work.
        try:
            record_input = _validate_media_log_record(record)
            if record_input is None:
                return
            self._runtime._record_media_log_record(record_input)
        except BaseException:
            return


def _resolve_log_directory() -> Path:
    root = _resolve_local_app_data_root()
    application_directory = root / "Movix"
    directory = application_directory / "Logs"
    if not directory.is_absolute():
        raise OSError(errno.EINVAL, "local app-data directory is not absolute")
    if root.is_symlink() or application_directory.is_symlink() or directory.is_symlink():
        raise OSError(errno.ELOOP, "local app-data directory was replaced")
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink() or not directory.is_dir():
        raise OSError(errno.ENOTDIR, "local app-data path is not a directory")
    _probe_log_directory(directory)
    return directory


def _resolve_local_app_data_root() -> Path:
    if sys.platform != "win32":
        raise OSError(errno.ENOSYS, "FOLDERID_LocalAppData is only available on Windows")

    windll = getattr(ctypes, "windll", None)
    kernel32 = getattr(windll, "kernel32", None)
    get_current_package_family_name = getattr(
        kernel32,
        "GetCurrentPackageFamilyName",
        None,
    )
    if get_current_package_family_name is None:
        raise _LocalDataProviderError("package_identity_unavailable")
    try:
        get_current_package_family_name.argtypes = [
            ctypes.POINTER(ctypes.c_uint32),
            _PWSTR,
        ]
        get_current_package_family_name.restype = ctypes.c_long
    except (AttributeError, TypeError) as error:
        raise _LocalDataProviderError("package_identity_unavailable") from error

    package_name_length = ctypes.c_uint32(0)
    try:
        identity_result = int(
            get_current_package_family_name(
                ctypes.byref(package_name_length),
                None,
            )
        )
    except OSError as error:
        raise _LocalDataProviderError("package_identity_unavailable") from error

    if identity_result == _APPMODEL_ERROR_NO_PACKAGE:
        known_folder_flags = 0
        known_folder_failure = "known_folder_unavailable"
    elif identity_result == _ERROR_INSUFFICIENT_BUFFER:
        known_folder_flags = _KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET
        known_folder_failure = "package_redirection_target_unavailable"
    else:
        raise _LocalDataProviderError("package_identity_unavailable")

    shell32 = getattr(windll, "shell32", None)
    ole32 = getattr(windll, "ole32", None)
    get_known_folder_path = getattr(shell32, "SHGetKnownFolderPath", None)
    co_task_mem_free = getattr(ole32, "CoTaskMemFree", None)
    if get_known_folder_path is None or co_task_mem_free is None:
        raise _LocalDataProviderError(known_folder_failure)
    try:
        get_known_folder_path.argtypes = [
            ctypes.POINTER(_Guid),
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.POINTER(_PWSTR),
        ]
        get_known_folder_path.restype = ctypes.c_long
        co_task_mem_free.argtypes = [ctypes.c_void_p]
        co_task_mem_free.restype = None
    except (AttributeError, TypeError) as error:
        raise _LocalDataProviderError(known_folder_failure) from error

    path_pointer = _PWSTR()
    try:
        try:
            result = int(
                get_known_folder_path(
                    ctypes.byref(_FOLDERID_LOCAL_APP_DATA),
                    known_folder_flags,
                    None,
                    ctypes.byref(path_pointer),
                )
            )
        except OSError as error:
            raise _LocalDataProviderError(known_folder_failure) from error
        if result != 0 or not bool(path_pointer):
            raise _LocalDataProviderError(known_folder_failure)
        try:
            root = ctypes.wstring_at(path_pointer)
        except (OSError, ValueError) as error:
            raise _LocalDataProviderError(known_folder_failure) from error
        if not root:
            raise _LocalDataProviderError(known_folder_failure)
        return Path(root)
    finally:
        if bool(path_pointer):
            try:
                co_task_mem_free(ctypes.cast(path_pointer, ctypes.c_void_p))
            except OSError as error:
                raise _LocalDataProviderError(known_folder_failure) from error


def _probe_log_directory(directory: Path) -> None:
    probe_path = directory / f".movix-log-probe-{uuid4().hex}"
    try:
        with probe_path.open("xb") as probe_file:
            probe_file.write(_redact_event("movix directory write probe").encode("utf-8"))
            probe_file.flush()
            os.fsync(probe_file.fileno())
    finally:
        if probe_path.exists():
            probe_path.unlink()


def _redact_event(value: str, *, redact_paths: bool = True) -> str:
    """Return the sole sink-safe projection for every local file write."""

    redacted = _SECRET_ASSIGNMENT.sub(
        lambda match: f"{match.group('name')}=[REDACTED]",
        value,
    )
    redacted = _BEARER_TOKEN.sub("Bearer [REDACTED]", redacted)
    if redact_paths:
        redacted = _WINDOWS_PATH.sub("[PATH]", redacted)
        redacted = _POSIX_HOME_PATH.sub("[PATH]", redacted)
    return _SENSITIVE_WORD.sub("[REDACTED]", redacted)


def _validate_workspace_projection_degraded_input(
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
) -> _WorkspaceProjectionDegradedInput | None:
    """Reject malformed correlation before reading exception-owned attributes."""

    if (
        type(source) is not str
        or source != _WORKSPACE_SOURCE
        or type(category) is not str
        or category != _WORKSPACE_CATEGORY
        or type(code) is not str
        or code != _WORKSPACE_CODE
        or type(phase) is not str
        or phase != _WORKSPACE_PHASE
        or type(lifecycle) is not str
        or lifecycle != _WORKSPACE_LIFECYCLE
        or type(origin) is not str
        or origin != _WORKSPACE_ORIGIN
        or type(command) is not str
        or command != _WORKSPACE_COMMAND
    ):
        return None

    identities = (
        operation_id,
        workspace_id,
        tab_id,
        session_id,
        runtime_id,
        project_id,
    )
    if any(not _is_workspace_identity(value) for value in identities):
        return None
    revisions = (
        workspace_revision,
        runtime_generation,
        project_revision,
        command_revision,
    )
    if any(type(value) is not int or value < 0 for value in revisions):
        return None
    if not isinstance(exception, BaseException):
        return None

    traceback = exception.__traceback__
    if traceback is not None and not isinstance(traceback, TracebackType):
        return None
    return _WorkspaceProjectionDegradedInput(
        context=_WorkspaceDiagnosticContext(
            category=category,
            code=code,
            phase=phase,
            lifecycle=lifecycle,
            origin=origin,
            operation_id=operation_id,
            workspace_id=workspace_id,
            workspace_revision=workspace_revision,
            command=command,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=project_id,
            project_revision=project_revision,
            command_revision=command_revision,
        ),
        exception_type=type(exception),
        exception=exception,
        traceback=traceback,
    )


def _validate_preview_admission_input(
    *,
    source: str,
    category: str,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool,
    origin: str,
    tab_id: str,
    session_id: str,
    runtime_id: str,
    runtime_generation: int,
    project_id: str,
    project_revision: int,
    source_context_id: str,
    source_context_revision: int,
    request_id: str,
    request_revision: int,
    batch: str | None,
    batch_revision: int | None,
    subscription: str | None,
    exception: BaseException | None,
) -> _PreviewAdmissionFailureInput | _PreviewCaughtExceptionInput | None:
    """Validate Preview admission correlation before inspecting caught exceptions."""

    if (
        type(source) is not str
        or source != _PREVIEW_SOURCE
        or type(category) is not str
        or category != _PREVIEW_CATEGORY
        or type(code) is not str
        or type(phase) is not str
        or phase not in _PREVIEW_PHASE_CODES
        or type(lifecycle) is not str
        or type(late_discarded) is not bool
        or type(origin) is not str
        or origin != _PREVIEW_ORIGIN
    ):
        return None

    if exception is None:
        expected_lifecycle = "failed" if phase == "delivery" else "blocked"
        if (
            code not in _PREVIEW_PHASE_CODES[phase]
            or late_discarded
            or lifecycle != expected_lifecycle
        ):
            return None
    else:
        row = _PREVIEW_CAUGHT_ROWS.get(code)
        if row is None or row[0] != phase:
            return None
        if late_discarded:
            if lifecycle != "terminal":
                return None
        elif lifecycle != row[1]:
            return None

    required_identities = (
        tab_id,
        session_id,
        runtime_id,
        project_id,
        source_context_id,
        request_id,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        return None
    for value in (batch, subscription):
        if value is not None and value != "-" and not _is_workspace_identity(value):
            return None
    normalized_batch_revision = (
        None if batch_revision is None or batch_revision == "-" else batch_revision
    )
    revisions = (
        runtime_generation,
        project_revision,
        source_context_revision,
        request_revision,
        normalized_batch_revision,
    )
    if any(
        value is not None
        and (type(value) is not int or value < 0)
        for value in revisions
    ):
        return None

    normalized_batch = "-" if batch is None else batch
    normalized_subscription = "-" if subscription is None else subscription
    if phase in {"plan", "subscribe"}:
        if (
            normalized_batch != "-"
            or normalized_subscription != "-"
            or normalized_batch_revision is not None
        ):
            return None
    elif (
        normalized_batch == "-"
        or normalized_subscription == "-"
        or normalized_batch_revision is None
    ):
        return None

    context = _PreviewAdmissionDiagnosticContext(
        category=category,
        code=code,
        phase=phase,
        lifecycle=lifecycle,
        late_discarded=late_discarded,
        origin=origin,
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project_id,
        project_revision=project_revision,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
        request_id=request_id,
        request_revision=request_revision,
        batch=normalized_batch,
        batch_revision=normalized_batch_revision,
        subscription=normalized_subscription,
    )
    if exception is None:
        return _PreviewAdmissionFailureInput(context)
    if not isinstance(exception, BaseException):
        return None
    traceback = exception.__traceback__
    if traceback is not None and not isinstance(traceback, TracebackType):
        return None
    return _PreviewCaughtExceptionInput(
        context=context,
        exception_type=type(exception),
        exception=exception,
        traceback=traceback,
    )


def _validate_export_admission_input(
    *,
    source: str,
    category: str,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool,
    origin: str,
    tab_id: str,
    session_id: str,
    runtime_id: str,
    runtime_generation: int,
    project_id: str,
    project_revision: int,
    source_context_id: str,
    source_context_revision: int,
    request_id: str,
    request_revision: int,
    batch: str | None,
    batch_revision: int | None,
    subscription: str | None,
    job: str | None,
    exception: BaseException | None,
) -> _ExportAdmissionFailureInput | _ExportCaughtExceptionInput | None:
    """Validate the Export family before inspecting any caught exception."""

    if (
        type(source) is not str
        or source != _EXPORT_SOURCE
        or type(category) is not str
        or category != _EXPORT_CATEGORY
        or type(code) is not str
        or type(phase) is not str
        or phase not in _EXPORT_PHASE_CODES
        or type(lifecycle) is not str
        or type(late_discarded) is not bool
        or type(origin) is not str
        or origin != _EXPORT_ORIGIN
    ):
        return None

    if exception is None:
        expected_lifecycle = "failed" if phase == "delivery" else "blocked"
        if (
            code not in _EXPORT_PHASE_CODES[phase]
            or late_discarded
            or lifecycle != expected_lifecycle
        ):
            return None
    else:
        row = _EXPORT_CAUGHT_ROWS.get(code)
        if row is None or row[0] != phase:
            return None
        if late_discarded:
            if lifecycle != "terminal":
                return None
        elif lifecycle != row[1]:
            return None

    required_identities = (
        tab_id,
        session_id,
        runtime_id,
        project_id,
        source_context_id,
        request_id,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        return None

    normalized_batch = "-" if batch is None else batch
    normalized_subscription = "-" if subscription is None else subscription
    normalized_job = "-" if job is None else job
    for value in (normalized_batch, normalized_subscription, normalized_job):
        if value != "-" and not _is_workspace_identity(value):
            return None
    normalized_batch_revision = (
        None if batch_revision is None or batch_revision == "-" else batch_revision
    )
    revisions = (
        runtime_generation,
        project_revision,
        source_context_revision,
        request_revision,
        normalized_batch_revision,
    )
    if any(
        value is not None and (type(value) is not int or value < 0)
        for value in revisions
    ):
        return None

    batch_empty = (
        normalized_batch == "-"
        and normalized_subscription == "-"
        and normalized_batch_revision is None
    )
    batch_complete = (
        normalized_batch != "-"
        and normalized_subscription != "-"
        and normalized_batch_revision is not None
    )
    if phase == "subscribe" and not batch_empty:
        return None
    if phase == "plan" and not (batch_empty or batch_complete):
        return None
    if phase in {"delivery", "preflight"} and not batch_complete:
        return None

    for value in (
        source,
        category,
        code,
        phase,
        lifecycle,
        origin,
        *required_identities,
        normalized_batch,
        normalized_subscription,
        normalized_job,
    ):
        try:
            _require_sink_safe_value(value)
        except (TypeError, ValueError):
            return None

    context = _ExportAdmissionDiagnosticContext(
        category=category,
        code=code,
        phase=phase,
        lifecycle=lifecycle,
        late_discarded=late_discarded,
        origin=origin,
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project_id,
        project_revision=project_revision,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
        request_id=request_id,
        request_revision=request_revision,
        batch=normalized_batch,
        batch_revision=normalized_batch_revision,
        subscription=normalized_subscription,
        job=normalized_job,
    )
    if exception is None:
        return _ExportAdmissionFailureInput(context)
    if not isinstance(exception, BaseException):
        return None
    traceback = exception.__traceback__
    if traceback is not None and not isinstance(traceback, TracebackType):
        return None
    return _ExportCaughtExceptionInput(
        context=context,
        exception_type=type(exception),
        exception=exception,
        traceback=traceback,
    )


def _validate_export_backend_input(
    *,
    source: str,
    category: str,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool,
    origin: str,
    tab_id: str,
    session_id: str,
    runtime_id: str,
    runtime_generation: int,
    project_id: str,
    project_revision: int,
    source_context_id: str,
    source_context_revision: int,
    request_id: str,
    request_revision: int,
    job: str,
    lease: str,
    exception: BaseException | None,
) -> _ExportBackendFailureInput | _ExportBackendCaughtExceptionInput | None:
    """Validate the independent Export backend family before exception access."""

    if (
        type(source) is not str
        or source != _EXPORT_SOURCE
        or type(category) is not str
        or category != _EXPORT_BACKEND_CATEGORY
        or type(code) is not str
        or type(phase) is not str
        or phase not in _EXPORT_BACKEND_PHASES
        or type(lifecycle) is not str
        or type(late_discarded) is not bool
        or type(origin) is not str
        or origin != _EXPORT_BACKEND_ORIGIN
    ):
        return None

    if exception is None:
        if (
            code not in _EXPORT_BACKEND_TYPED_CODES
            or late_discarded
            or lifecycle != "failed"
        ):
            return None
    else:
        if code != _EXPORT_BACKEND_CAUGHT_CODE:
            return None
        if late_discarded:
            if lifecycle != "terminal":
                return None
        elif lifecycle != "failed":
            return None

    required_identities = (
        tab_id,
        session_id,
        runtime_id,
        project_id,
        source_context_id,
        request_id,
        job,
        lease,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        return None
    revisions = (
        runtime_generation,
        project_revision,
        source_context_revision,
        request_revision,
    )
    if any(type(value) is not int or value < 0 for value in revisions):
        return None
    for value in (
        source,
        category,
        code,
        phase,
        lifecycle,
        origin,
        *required_identities,
    ):
        try:
            _require_sink_safe_value(value)
        except (TypeError, ValueError):
            return None

    context = _ExportBackendDiagnosticContext(
        category=category,
        code=code,
        phase=phase,
        lifecycle=lifecycle,
        late_discarded=late_discarded,
        origin=origin,
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project_id,
        project_revision=project_revision,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
        request_id=request_id,
        request_revision=request_revision,
        job=job,
        lease=lease,
    )
    if exception is None:
        return _ExportBackendFailureInput(context)
    if not isinstance(exception, BaseException):
        return None
    traceback = exception.__traceback__
    if traceback is not None and not isinstance(traceback, TracebackType):
        return None
    return _ExportBackendCaughtExceptionInput(
        context=context,
        exception_type=type(exception),
        exception=exception,
        traceback=traceback,
    )


def _validate_qt_theme_input(
    *,
    source: str,
    category: str,
    origin: str,
    sink: str,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool,
    exception: BaseException | None,
) -> _QtThemeFailureInput | _QtThemeCaughtExceptionInput | None:
    """Validate the independent Theme family before inspecting an exception."""

    if (
        type(source) is not str
        or source != _QT_THEME_SOURCE
        or type(category) is not str
        or category != _QT_THEME_CATEGORY
        or type(origin) is not str
        or origin != _QT_THEME_ORIGIN
        or type(sink) is not str
        or sink not in _QT_THEME_SINKS
        or type(code) is not str
        or type(phase) is not str
        or phase not in _QT_THEME_PHASES
        or type(lifecycle) is not str
        or type(late_discarded) is not bool
    ):
        return None

    row = _QT_THEME_ROWS.get(code)
    if row is None or row[1] != phase:
        return None
    if row[0] == "application" and sink != "application":
        return None
    if row[0] == "sink" and sink == "application":
        return None
    if exception is None:
        if late_discarded or lifecycle != "failed":
            return None
    elif late_discarded:
        if lifecycle != "terminal":
            return None
    elif lifecycle != "failed":
        return None

    for value in (source, category, origin, sink, code, phase, lifecycle):
        try:
            _require_sink_safe_value(value)
        except (TypeError, ValueError):
            return None
    context = _QtThemeDiagnosticContext(
        category=category,
        code=code,
        phase=phase,
        lifecycle=lifecycle,
        late_discarded=late_discarded,
        origin=origin,
        sink=sink,
    )
    if exception is None:
        return _QtThemeFailureInput(context)
    if not isinstance(exception, BaseException):
        return None
    traceback = exception.__traceback__
    if traceback is not None and not isinstance(traceback, TracebackType):
        return None
    return _QtThemeCaughtExceptionInput(
        context=context,
        exception_type=type(exception),
        exception=exception,
        traceback=traceback,
    )


def _validate_timeline_renderer_input(
    *,
    source: str,
    category: str,
    origin: str,
    embedding: str,
    backend: str,
    device_state: str,
    generation: int,
    lifecycle: str,
    failure_code: str,
) -> _TimelineRendererObservationInput | None:
    """Validate only the closed scalar Timeline renderer input shape."""

    if (
        type(source) is not str
        or source != _TIMELINE_RENDERER_SOURCE
        or type(category) is not str
        or category != _TIMELINE_RENDERER_CATEGORY
        or type(origin) is not str
        or origin != _TIMELINE_RENDERER_ORIGIN
        or type(embedding) is not str
        or embedding != _TIMELINE_RENDERER_EMBEDDING
        or type(backend) is not str
        or backend not in _TIMELINE_RENDERER_BACKENDS
        or type(device_state) is not str
        or device_state not in _TIMELINE_RENDERER_DEVICE_STATES
        or type(generation) is not int
        or generation < 0
        or type(lifecycle) is not str
        or lifecycle not in _TIMELINE_RENDERER_LIFECYCLES
        or type(failure_code) is not str
    ):
        return None
    if lifecycle == "typed_failure":
        if failure_code not in _TIMELINE_RENDERER_FAILURE_CODES:
            return None
    elif failure_code != "-":
        return None

    for value in (
        source,
        category,
        origin,
        embedding,
        backend,
        device_state,
        lifecycle,
        failure_code,
    ):
        try:
            _require_sink_safe_value(value)
        except (TypeError, ValueError):
            return None
    return _TimelineRendererObservationInput(
        _TimelineRendererDiagnosticContext(
            category=category,
            origin=origin,
            embedding=embedding,
            backend=backend,
            device_state=device_state,
            generation=generation,
            lifecycle=lifecycle,
            failure_code=failure_code,
        )
    )


def _validate_media_import_input(
    *,
    source: str,
    category: str,
    origin: str,
    review_id: str,
    item_id: str,
    asset_id: str | None,
    code: str,
    late_discarded: bool,
    media_path: str | None = None,
    container_stream_index: int | None = None,
    exception: BaseException | None = None,
) -> _MediaImportReviewInput | None:
    """Validate one closed Media Import Review row before any projection."""

    if (
        type(source) is not str
        or source != _MEDIA_IMPORT_SOURCE
        or type(category) is not str
        or category != _MEDIA_IMPORT_CATEGORY
        or type(origin) is not str
        or origin not in _MEDIA_IMPORT_ORIGINS
        or type(code) is not str
        or type(late_discarded) is not bool
    ):
        return None
    row = _MEDIA_IMPORT_ROWS.get(code)
    if row is None:
        return None
    if not _is_workspace_identity(review_id) or review_id == "-":
        return None
    if not _is_workspace_identity(item_id) or item_id == "-":
        return None
    if asset_id is not None and (
        not _is_workspace_identity(asset_id) or asset_id == "-"
    ):
        return None
    if media_path is not None and (
        not isinstance(media_path, str) or not media_path
    ):
        return None
    if container_stream_index is not None and (
        isinstance(container_stream_index, bool)
        or not isinstance(container_stream_index, int)
        or container_stream_index < 0
    ):
        return None
    if exception is not None and not isinstance(exception, BaseException):
        return None
    phase, reason, lifecycle = row
    if (
        phase not in _MEDIA_IMPORT_PHASES
        or lifecycle not in _MEDIA_IMPORT_LIFECYCLES
    ):
        return None
    for value in (
        source,
        category,
        origin,
        review_id,
        item_id,
        code,
        phase,
        reason,
    ):
        try:
            _require_sink_safe_value(value)
        except (TypeError, ValueError):
            return None
    if asset_id is not None:
        try:
            _require_sink_safe_value(asset_id)
        except (TypeError, ValueError):
            return None
    return _MediaImportReviewInput(
        context=_MediaImportDiagnosticContext(
            category=category,
            phase=phase,
            lifecycle=lifecycle,
            reason=reason,
            late_discarded=late_discarded,
            origin=origin,
            review_id=review_id,
            item_id=item_id,
            asset_id=asset_id,
            code=code,
            media_path=media_path,
            container_stream_index=container_stream_index,
        ),
        exception=exception,
    )


def _validate_media_drop_input(
    *,
    source: str,
    category: str,
    origin: str,
    gesture_id: str,
    asset_id: str | None,
    code: str,
    reason: str,
    late_discarded: bool,
    track_id: str | None,
    at_value: int | None,
    at_timescale: int | None,
    window_width: int | None,
    window_height: int | None,
    scale_percent: int | None,
) -> _MediaDropObservationInput | None:
    """Validate one closed Media drop stage row before any projection."""

    if (
        type(source) is not str
        or source != _MEDIA_DROP_SOURCE
        or type(category) is not str
        or category != _MEDIA_DROP_CATEGORY
        or type(origin) is not str
        or origin != _MEDIA_DROP_ORIGIN
        or type(code) is not str
        or type(reason) is not str
        or type(late_discarded) is not bool
    ):
        return None
    row = _MEDIA_DROP_ROWS.get(code)
    if row is None:
        return None
    if reason not in _MEDIA_DROP_REASONS_BY_CODE.get(code, frozenset()):
        return None
    if not _is_workspace_identity(gesture_id) or gesture_id == "-":
        return None
    if asset_id is not None and (
        not _is_workspace_identity(asset_id) or asset_id == "-"
    ):
        return None
    if track_id is not None and (
        not _is_workspace_identity(track_id) or track_id == "-"
    ):
        return None
    if (at_value is None) != (at_timescale is None):
        return None
    if at_value is not None and (
        isinstance(at_value, bool)
        or not isinstance(at_value, int)
        or isinstance(at_timescale, bool)
        or not isinstance(at_timescale, int)
        or at_value < 0
        or at_timescale <= 0
    ):
        return None
    if (window_width is None) != (window_height is None):
        return None
    if window_width is not None and (
        isinstance(window_width, bool)
        or isinstance(window_height, bool)
        or not isinstance(window_width, int)
        or not isinstance(window_height, int)
        or window_width < 0
        or window_height < 0
    ):
        return None
    if scale_percent is not None and (
        isinstance(scale_percent, bool)
        or not isinstance(scale_percent, int)
        or scale_percent <= 0
    ):
        return None
    phase, lifecycle = row
    for value in (source, category, origin, gesture_id, code, reason, phase, lifecycle):
        try:
            _require_sink_safe_value(value)
        except (TypeError, ValueError):
            return None
    for optional in (asset_id, track_id):
        if optional is None:
            continue
        try:
            _require_sink_safe_value(optional)
        except (TypeError, ValueError):
            return None
    if late_discarded and code != "media_drop_admission_late":
        return None
    if code == "media_drop_admission_late" and not late_discarded:
        return None
    return _MediaDropObservationInput(
        context=_MediaDropDiagnosticContext(
            category=category,
            phase=phase,
            lifecycle=lifecycle,
            reason=reason,
            late_discarded=late_discarded,
            origin=origin,
            gesture_id=gesture_id,
            asset_id=asset_id,
            code=code,
            track_id=track_id,
            at_value=at_value,
            at_timescale=at_timescale,
            window_width=window_width,
            window_height=window_height,
            scale_percent=scale_percent,
        )
    )


def _validate_preview_playback_input(
    *,
    source: str,
    category: str,
    kind: str,
    code: str,
    phase: str,
    lifecycle: str,
    late_discarded: bool,
    origin: str,
    tab_id: str,
    session_id: str,
    runtime_id: str,
    runtime_generation: int,
    project_id: str,
    project_revision: int,
    source_context_id: str,
    source_context_revision: int,
    request_id: str,
    request_revision: int,
    generation: int,
    device_epoch: int,
    request_identity: str,
    exception: BaseException | None,
) -> _PreviewPlaybackFailureInput | _PreviewPlaybackCaughtExceptionInput | None:
    """Validate the playback family before inspecting a caught exception."""

    if (
        type(source) is not str
        or source != _PREVIEW_PLAYBACK_SOURCE
        or type(category) is not str
        or category != _PREVIEW_PLAYBACK_CATEGORY
        or type(kind) is not str
        or kind not in _PREVIEW_PLAYBACK_KINDS
        or type(code) is not str
        or type(phase) is not str
        or phase not in _PREVIEW_PLAYBACK_PHASES
        or type(lifecycle) is not str
        or type(late_discarded) is not bool
        or type(origin) is not str
        or origin != _PREVIEW_PLAYBACK_ORIGIN
    ):
        return None

    caught_phase = _PREVIEW_PLAYBACK_CAUGHT_ROWS.get(code)
    if exception is None:
        if (
            code not in _PREVIEW_PLAYBACK_PHASE_CODES.get((phase, kind), ())
            or lifecycle != "failed"
            or late_discarded
        ):
            return None
    else:
        if (
            caught_phase != phase
            or _PREVIEW_PLAYBACK_CAUGHT_KIND.get(phase) != kind
        ):
            return None
        if late_discarded:
            if lifecycle != "terminal":
                return None
        elif lifecycle != "failed":
            return None

    required_identities = (
        tab_id,
        session_id,
        runtime_id,
        project_id,
        source_context_id,
        request_id,
        request_identity,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        return None
    revisions = (
        runtime_generation,
        project_revision,
        source_context_revision,
        request_revision,
        generation,
        device_epoch,
    )
    if any(type(value) is not int or value < 0 for value in revisions):
        return None
    for value in (
        source,
        category,
        kind,
        code,
        phase,
        lifecycle,
        origin,
        *required_identities,
    ):
        try:
            _require_sink_safe_value(value)
        except (TypeError, ValueError):
            return None

    context = _PreviewPlaybackDiagnosticContext(
        category=category,
        kind=kind,
        code=code,
        phase=phase,
        lifecycle=lifecycle,
        late_discarded=late_discarded,
        origin=origin,
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project_id,
        project_revision=project_revision,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
        request_id=request_id,
        request_revision=request_revision,
        generation=generation,
        device_epoch=device_epoch,
        request_identity=request_identity,
    )
    if exception is None:
        return _PreviewPlaybackFailureInput(context)
    if not isinstance(exception, BaseException):
        return None
    traceback = exception.__traceback__
    if traceback is not None and not isinstance(traceback, TracebackType):
        return None
    return _PreviewPlaybackCaughtExceptionInput(
        context=context,
        exception_type=type(exception),
        exception=exception,
        traceback=traceback,
    )


def _validate_workspace_operation_input(
    *,
    source: str,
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
    effect_id: str | None,
    effect_kind: str | None,
    exception: BaseException | None,
) -> _WorkspaceOperationFailureInput | _WorkspaceCaughtExceptionInput | None:
    """Validate both G2B intake shapes before inspecting any exception data."""

    if (
        type(source) is not str
        or source != _WORKSPACE_SOURCE
        or type(category) is not str
        or category not in {_WORKSPACE_OPERATION_CATEGORY, _WORKSPACE_CAUGHT_CATEGORY}
        or type(code) is not str
        or type(phase) is not str
        or type(lifecycle) is not str
        or type(late_discarded) is not bool
        or type(origin) is not str
        or type(command) is not str
    ):
        return None
    if category == _WORKSPACE_OPERATION_CATEGORY:
        if (
            late_discarded
            or origin != _WORKSPACE_ORIGIN
            or type(owner) is not str
            or owner not in {"workspace", "project_storage", "project_format", "project_session"}
            or type(reason) is not str
        ):
            return None
        if code == "workspace_path_identity_unavailable":
            if reason not in _WORKSPACE_PATH_IDENTITY_REASONS:
                return None
        elif reason != "-":
            return None
    elif owner is not None or reason is not None:
        return None

    normalized_invocation = _workspace_required_identity(invocation_id)
    normalized_workspace = _workspace_required_identity(workspace_id)
    normalized_operation = _workspace_optional_identity(operation_id)
    normalized_continuation = _workspace_optional_identity(continuation_id)
    normalized_tab = _workspace_optional_identity(tab_id)
    normalized_session = _workspace_optional_identity(session_id)
    normalized_runtime = _workspace_optional_identity(runtime_id)
    normalized_project = _workspace_optional_identity(project_id)
    normalized_effect = _workspace_optional_identity(effect_id)
    normalized_effect_kind = _workspace_optional_identity(effect_kind)
    if None in {
        normalized_invocation,
        normalized_workspace,
        normalized_operation,
        normalized_continuation,
        normalized_tab,
        normalized_session,
        normalized_runtime,
        normalized_project,
        normalized_effect,
        normalized_effect_kind,
    }:
        return None
    if (
        type(workspace_revision) is not int
        or workspace_revision < 0
        or type(command_revision) is not int
        or command_revision < 0
    ):
        return None
    optional_revisions = (
        tab_revision,
        session_revision,
        runtime_revision,
        runtime_generation,
        project_revision,
    )
    normalized_revisions: list[int | None] = []
    for value in optional_revisions:
        if value is None or value == "-":
            normalized_revisions.append(None)
        elif type(value) is int and value >= 0:
            normalized_revisions.append(value)
        else:
            return None
    (
        normalized_tab_revision,
        normalized_session_revision,
        normalized_runtime_revision,
        normalized_runtime_generation,
        normalized_project_revision,
    ) = normalized_revisions

    target_values = (
        normalized_tab,
        normalized_tab_revision,
        normalized_session,
        normalized_session_revision,
        normalized_runtime,
        normalized_runtime_revision,
        normalized_runtime_generation,
        normalized_project,
        normalized_project_revision,
    )
    target_empty = all(value in {None, "-"} for value in target_values)
    target_complete = all(value not in {None, "-"} for value in target_values)
    if not target_empty and not target_complete:
        return None

    if category == _WORKSPACE_OPERATION_CATEGORY:
        if effect_id not in (None, "-") or effect_kind not in (None, "-"):
            return None
        if not _workspace_operation_row(owner, code, phase, lifecycle, command):
            return None
        if normalized_operation == "-" and not (
            owner == "workspace"
            and code == "workspace_path_identity_unavailable"
            and command == "document.save_as"
        ):
            return None
        if owner == "workspace" and code in {
            "workspace_path_invalid",
            "workspace_exit_plan_invalid",
        } and not target_empty:
            return None
        if owner == "workspace" and code in {
            "workspace_path_identity_unavailable",
            "workspace_path_identity_changed",
            "workspace_path_owned_by_other_tab",
            "workspace_path_reserved",
        } and command in {"document.save", "document.save_as", "document.close"} and not target_complete:
            return None
        if owner in {"project_storage", "project_session"} and command in {
            "document.save",
            "document.save_as",
            "document.close",
            "application.exit",
        } and not target_complete:
            return None
        if command in {"document.new", "document.open"} and not target_empty:
            return None
        if command in {"document.save", "document.save_as", "document.close"} and not target_complete:
            return None
        if command == "application.exit" and owner in {"project_storage", "project_session"} and not target_complete:
            return None
        if owner == "workspace" and code in {
            "workspace_path_invalid",
            "workspace_exit_plan_invalid",
        } and not target_empty:
            return None
    else:
        if code not in _WORKSPACE_CAUGHT_CODES:
            return None
        caught_row = _workspace_caught_row(code)
        if caught_row is None or (not late_discarded and lifecycle not in caught_row[2]):
            return None
        if late_discarded and lifecycle != "terminal":
            return None
        if phase != caught_row[0] or origin != caught_row[1]:
            return None
        if command not in _WORKSPACE_CAUGHT_COMMANDS:
            return None
        if code == "workspace_continuation_dispatch_failed":
            if normalized_continuation == "-":
                return None
            if lifecycle == "available" and command != "application.exit":
                return None
        elif code == "workspace_lifecycle_dispatch_failed":
            if normalized_invocation == "-" or normalized_continuation != "-":
                return None
        elif code == "workspace_lifecycle_continue_failed":
            if normalized_invocation == "-" or normalized_continuation == "-":
                return None
        elif code in {
            "workspace_exit_primary_continue_failed",
            "workspace_exit_return_continue_failed",
        }:
            if (
                normalized_invocation == "-"
                or normalized_continuation == "-"
                or command != "application.exit"
            ):
                return None
        elif code == "workspace_active_task_terminal_failed":
            if command != "application.exit" or normalized_operation == "-" or not target_complete:
                return None
        elif code == "workspace_close_teardown_retry_failed":
            if command != "document.close" or normalized_operation == "-" or not target_complete:
                return None
        elif code == "workspace_exit_teardown_retry_failed":
            if command != "application.exit" or normalized_operation == "-":
                return None
        if code == "workspace_shell_effect_failed":
            if normalized_effect == "-" or normalized_effect_kind not in _WORKSPACE_EFFECT_KINDS:
                return None
            if normalized_operation != "-" or normalized_continuation != "-":
                return None
            if _WORKSPACE_EFFECT_COMMANDS.get(normalized_effect_kind) != command:
                return None
        elif normalized_effect != "-" or normalized_effect_kind != "-":
            return None

    context = _WorkspaceOperationDiagnosticContext(
        category=category,
        owner=owner or "-",
        code=code,
        reason=reason or "-",
        phase=phase,
        lifecycle=lifecycle,
        late_discarded=late_discarded,
        origin=origin,
        invocation_id=normalized_invocation,
        operation_id=normalized_operation,
        workspace_id=normalized_workspace,
        workspace_revision=workspace_revision,
        command=command,
        continuation_id=normalized_continuation,
        tab_id=normalized_tab,
        tab_revision=normalized_tab_revision,
        session_id=normalized_session,
        session_revision=normalized_session_revision,
        runtime_id=normalized_runtime,
        runtime_revision=normalized_runtime_revision,
        runtime_generation=normalized_runtime_generation,
        project_id=normalized_project,
        project_revision=normalized_project_revision,
        command_revision=command_revision,
        effect_id=normalized_effect,
        effect_kind=normalized_effect_kind,
    )
    if category == _WORKSPACE_OPERATION_CATEGORY:
        return _WorkspaceOperationFailureInput(context)
    if not isinstance(exception, BaseException):
        return None
    traceback = exception.__traceback__
    if traceback is not None and not isinstance(traceback, TracebackType):
        return None
    return _WorkspaceCaughtExceptionInput(
        context=context,
        exception_type=type(exception),
        exception=exception,
        traceback=traceback,
    )


def _workspace_operation_row(
    owner: str | None,
    code: str,
    phase: str,
    lifecycle: str,
    command: str,
) -> bool:
    if owner == "workspace":
        rows = {
            ("workspace_path_invalid", "loading", "rejected", "document.open"),
            ("workspace_path_identity_changed", "committing", "rejected", "document.open"),
            ("workspace_exit_plan_invalid", "waiting_for_decision", "rejected", "application.exit"),
        }
        rows.update(
            (
                "workspace_path_identity_unavailable",
                "preparing",
                "rejected",
                value,
            )
            for value in {
                "document.new",
                "document.open",
                "document.save",
                "document.save_as",
            }
        )
        rows.update(
            ("workspace_path_identity_changed", "preparing", "rejected", value)
            for value in {"document.save", "document.save_as"}
        )
        rows.update(
            (code_value, "preparing", "rejected", command_value)
            for code_value in {"workspace_path_owned_by_other_tab", "workspace_path_reserved"}
            for command_value in {"document.new", "document.open", "document.save_as"}
        )
        rows.update(
            ("workspace_close_blocked", "tearing_down", "pending", value)
            for value in {"document.close", "application.exit"}
        )
        return (code, phase, lifecycle, command) in rows
    if owner == "project_storage":
        return (
            code in {
                "document_invalid_path",
                "document_target_exists",
                "document_source_not_file",
                "document_access_denied",
                "document_invalid_json",
                "document_schema_unsupported",
                "document_project_invalid",
                "document_temp_create_failed",
                "document_write_failed",
                "document_verify_failed",
                "document_disk_full",
                "document_permission_denied",
                "document_sharing_violation",
                "document_replace_failed",
                "document_atomic_publish_unsupported",
            }
            and phase in {
                "load",
                "round_trip",
                "temp_create",
                "write",
                "flush",
                "verify",
                "publish",
                "cleanup",
            }
            and lifecycle in {"rejected", "pending"}
            and command in _WORKSPACE_OPERATION_COMMANDS
            and (
                phase == "load" and command == "document.open"
                or phase != "load"
                and command in {
                    "document.save",
                    "document.save_as",
                    "document.close",
                    "application.exit",
                }
            )
        )
    if owner == "project_format":
        return (
            code in {
                "project_format_invalid_json",
                "project_format_unsupported_schema",
                "project_format_missing_field",
                "project_format_unknown_field",
                "project_format_invalid_field",
                "project_format_reference_error",
                "project_format_model_invalid",
            }
            and phase == "loading"
            and lifecycle == "rejected"
            and command == "document.open"
        )
    if owner == "project_session":
        return (
            code == "project_session_publication_plan_mismatch"
            and lifecycle == "pending"
            and (
                phase == "close_save_prepublication" and command == "document.close"
                or phase == "exit_save_prepublication" and command == "application.exit"
            )
        )
    return False


def _workspace_caught_row(code: str):
    return {
        "workspace_continuation_dispatch_failed": (
            "continuation_dispatch",
            "workspace_command_router",
            {"available", "quarantined"},
        ),
        "workspace_lifecycle_dispatch_failed": (
            "lifecycle_dispatch",
            "workspace_lifecycle_driver",
            {"failed"},
        ),
        "workspace_lifecycle_continue_failed": (
            "lifecycle_continue",
            "workspace_lifecycle_driver",
            {"failed"},
        ),
        "workspace_exit_primary_continue_failed": (
            "exit_primary_continue",
            "workspace_exit_driver",
            {"failed"},
        ),
        "workspace_exit_return_continue_failed": (
            "exit_return_continue",
            "workspace_exit_driver",
            {"failed"},
        ),
        "workspace_active_task_terminal_failed": (
            "active_task_terminal",
            "workspace_window",
            {"retryable"},
        ),
        "workspace_close_teardown_retry_failed": (
            "close_teardown_retry",
            "workspace_window",
            {"retryable"},
        ),
        "workspace_exit_teardown_retry_failed": (
            "exit_teardown_retry",
            "workspace_window",
            {"retryable"},
        ),
        "workspace_shell_effect_failed": (
            "shell_effect",
            "workspace_shell_effect_executor",
            {"terminal"},
        ),
    }.get(code)


def _workspace_required_identity(value: object) -> str | None:
    if not _is_workspace_identity(value) or value == "-":
        return None
    return value


def _workspace_optional_identity(value: object) -> str | None:
    if value is None or value == "-":
        return "-"
    if not _is_workspace_identity(value):
        return None
    return value


def _is_workspace_identity(value: object) -> bool:
    return (
        type(value) is str
        and bool(value)
        and value.isascii()
        and all(33 <= ord(character) <= 126 for character in value)
    )


def _validate_media_log_record(
    record: logging.LogRecord,
) -> _MediaLogRecordInput | None:
    """Validate the closed LogRecord shape before touching message or traceback text."""

    if not isinstance(record, logging.LogRecord):
        return None
    if record.name != _MEDIA_LOGGER_NAME:
        return None
    if record.levelno != logging.ERROR:
        return None
    if type(record.msg) is not str or record.msg != _MEDIA_LOG_MESSAGE:
        return None
    if type(record.args) is not tuple or record.args:
        return None
    if record.stack_info is not None or record.exc_text is not None:
        return None

    record_fields = set(record.__dict__)
    if record_fields - _STANDARD_LOG_RECORD_FIELDS != _MEDIA_LOG_EXTRA_FIELDS:
        return None

    exc_info = record.exc_info
    if type(exc_info) is not tuple or len(exc_info) != 3:
        return None
    exception_type, exception, traceback = exc_info
    if (
        not isinstance(exception_type, type)
        or not issubclass(exception_type, BaseException)
        or not isinstance(exception, BaseException)
        or type(exception) is not exception_type
        or (traceback is not None and not isinstance(traceback, TracebackType))
    ):
        return None

    def optional_identifier(value: object) -> str | None:
        if value is None:
            return None
        if type(value) is not str or not value.strip():
            return None
        if any(
            character.isspace()
            or ord(character) < 32
            or 127 <= ord(character) <= 159
            for character in value
        ):
            return None
        return value

    string_values = {
        field_name: optional_identifier(getattr(record, field_name))
        for field_name in (
            "media_work_correlation",
            "media_subscription_correlation",
            "media_batch_correlation",
            "media_evidence_id",
            "media_tab_id",
            "media_session_id",
            "media_runtime_id",
            "media_project_id",
            "media_source_context_id",
        )
    }
    if any(
        getattr(record, field_name) is not None and value is None
        for field_name, value in string_values.items()
    ):
        return None

    scope_values = tuple(
        string_values[field_name]
        for field_name in (
            "media_tab_id",
            "media_session_id",
            "media_runtime_id",
            "media_project_id",
            "media_source_context_id",
        )
    )
    if any(value is None for value in scope_values) and any(
        value is not None for value in scope_values
    ):
        return None

    media_category = getattr(record, "media_category")
    media_phase = getattr(record, "media_phase")
    if (
        type(media_category) is not str
        or _MEDIA_CATEGORY_PHASES.get(media_category) != media_phase
        or type(media_phase) is not str
    ):
        return None
    if (
        type(getattr(record, "media_lifecycle")) is not str
        or record.media_lifecycle not in _MEDIA_LIFECYCLES
        or type(getattr(record, "media_late_discarded")) is not bool
    ):
        return None
    if record.media_origin != "media_observation_owner":
        return None

    def optional_revision(value: object) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        return value

    revisions = {
        field_name: optional_revision(getattr(record, field_name))
        for field_name in (
            "media_revision",
            "media_runtime_generation",
            "media_project_revision",
            "media_source_context_revision",
        )
    }
    if any(
        getattr(record, field_name) is not None and value is None
        for field_name, value in revisions.items()
    ):
        return None

    return _MediaLogRecordInput(
        context=_MediaDiagnosticContext(
            category=media_category,
            phase=media_phase,
            lifecycle=record.media_lifecycle,
            late_discarded=record.media_late_discarded,
            work_correlation=string_values["media_work_correlation"],
            subscription_correlation=string_values["media_subscription_correlation"],
            batch_correlation=string_values["media_batch_correlation"],
            origin=record.media_origin,
            revision=revisions["media_revision"],
            evidence_id=string_values["media_evidence_id"],
            tab_id=string_values["media_tab_id"],
            session_id=string_values["media_session_id"],
            runtime_id=string_values["media_runtime_id"],
            runtime_generation=revisions["media_runtime_generation"],
            project_id=string_values["media_project_id"],
            project_revision=revisions["media_project_revision"],
            source_context_id=string_values["media_source_context_id"],
            source_context_revision=revisions["media_source_context_revision"],
        ),
        exception_type=exception_type,
        exception=exception,
        traceback=traceback,
    )


def _canonical_media_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _MediaLogRecordInput,
) -> _CanonicalObservation:
    if type(record_input) is not _MediaLogRecordInput:
        raise TypeError("media record input must be private and validated")

    truncations: list[str] = []

    def filtered_optional(value: str | None, field_name: str) -> str | None:
        if value is None:
            return None
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    context = record_input.context
    filtered_context = _MediaDiagnosticContext(
        category=context.category,
        phase=context.phase,
        lifecycle=context.lifecycle,
        late_discarded=context.late_discarded,
        work_correlation=filtered_optional(
            context.work_correlation,
            "work_correlation",
        ),
        subscription_correlation=filtered_optional(
            context.subscription_correlation,
            "subscription_correlation",
        ),
        batch_correlation=filtered_optional(
            context.batch_correlation,
            "batch_correlation",
        ),
        origin=context.origin,
        revision=context.revision,
        evidence_id=filtered_optional(context.evidence_id, "evidence_id"),
        tab_id=filtered_optional(context.tab_id, "tab_id"),
        session_id=filtered_optional(context.session_id, "session_id"),
        runtime_id=filtered_optional(context.runtime_id, "runtime_id"),
        runtime_generation=context.runtime_generation,
        project_id=filtered_optional(context.project_id, "project_id"),
        project_revision=context.project_revision,
        source_context_id=filtered_optional(
            context.source_context_id,
            "source_context_id",
        ),
        source_context_revision=context.source_context_revision,
    )
    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source="media",
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        media_context=filtered_context,
    )


def _canonical_workspace_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _WorkspaceProjectionDegradedInput,
) -> _CanonicalObservation:
    if type(record_input) in {
        _WorkspaceOperationFailureInput,
        _WorkspaceCaughtExceptionInput,
    }:
        return _canonical_workspace_operation_observation(
            run_id=run_id,
            ordinal=ordinal,
            timestamp=timestamp,
            record_input=record_input,
        )
    if type(record_input) is not _WorkspaceProjectionDegradedInput:
        raise TypeError("Workspace input must be private and validated")

    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    context = record_input.context
    filtered_context = _WorkspaceDiagnosticContext(
        category=context.category,
        code=context.code,
        phase=context.phase,
        lifecycle=context.lifecycle,
        origin=context.origin,
        operation_id=filtered_identity(context.operation_id, "operation_id"),
        workspace_id=filtered_identity(context.workspace_id, "workspace_id"),
        workspace_revision=context.workspace_revision,
        command=context.command,
        tab_id=filtered_identity(context.tab_id, "tab_id"),
        session_id=filtered_identity(context.session_id, "session_id"),
        runtime_id=filtered_identity(context.runtime_id, "runtime_id"),
        runtime_generation=context.runtime_generation,
        project_id=filtered_identity(context.project_id, "project_id"),
        project_revision=context.project_revision,
        command_revision=context.command_revision,
    )
    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_WORKSPACE_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        workspace_context=filtered_context,
    )


def _canonical_workspace_operation_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _WorkspaceOperationFailureInput | _WorkspaceCaughtExceptionInput,
) -> _CanonicalObservation:
    if type(record_input) not in {
        _WorkspaceOperationFailureInput,
        _WorkspaceCaughtExceptionInput,
    }:
        raise TypeError("Workspace G2B input must be private and validated")
    source_context = record_input.context
    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        if value == "-":
            return value
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    context = _WorkspaceOperationDiagnosticContext(
        category=source_context.category,
        owner=source_context.owner,
        code=source_context.code,
        reason=source_context.reason,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        invocation_id=filtered_identity(source_context.invocation_id, "invocation_id"),
        operation_id=filtered_identity(source_context.operation_id, "operation_id"),
        workspace_id=filtered_identity(source_context.workspace_id, "workspace_id"),
        workspace_revision=source_context.workspace_revision,
        command=source_context.command,
        continuation_id=filtered_identity(source_context.continuation_id, "continuation_id"),
        tab_id=filtered_identity(source_context.tab_id, "tab_id"),
        tab_revision=source_context.tab_revision,
        session_id=filtered_identity(source_context.session_id, "session_id"),
        session_revision=source_context.session_revision,
        runtime_id=filtered_identity(source_context.runtime_id, "runtime_id"),
        runtime_revision=source_context.runtime_revision,
        runtime_generation=source_context.runtime_generation,
        project_id=filtered_identity(source_context.project_id, "project_id"),
        project_revision=source_context.project_revision,
        command_revision=source_context.command_revision,
        effect_id=filtered_identity(source_context.effect_id, "effect_id"),
        effect_kind=source_context.effect_kind,
    )
    if isinstance(record_input, _WorkspaceOperationFailureInput):
        return _CanonicalObservation(
            run_id=_filtered_value(run_id),
            ordinal=ordinal,
            timestamp=_filtered_value(timestamp),
            source=_WORKSPACE_SOURCE,
            event=None,
            category=context.category,
            exception_type=None,
            exception_chain=(),
            traceback_frames=(),
            truncations=tuple(dict.fromkeys(truncations)),
            workspace_context=context,
        )

    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_WORKSPACE_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        workspace_context=context,
    )


def _canonical_preview_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _PreviewAdmissionFailureInput | _PreviewCaughtExceptionInput,
) -> _CanonicalObservation:
    if type(record_input) not in {
        _PreviewAdmissionFailureInput,
        _PreviewCaughtExceptionInput,
    }:
        raise TypeError("Preview admission input must be private and validated")

    source_context = record_input.context
    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        if value == "-":
            return value
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    context = _PreviewAdmissionDiagnosticContext(
        category=source_context.category,
        code=source_context.code,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        tab_id=filtered_identity(source_context.tab_id, "tab_id"),
        session_id=filtered_identity(source_context.session_id, "session_id"),
        runtime_id=filtered_identity(source_context.runtime_id, "runtime_id"),
        runtime_generation=source_context.runtime_generation,
        project_id=filtered_identity(source_context.project_id, "project_id"),
        project_revision=source_context.project_revision,
        source_context_id=filtered_identity(
            source_context.source_context_id,
            "source_context_id",
        ),
        source_context_revision=source_context.source_context_revision,
        request_id=filtered_identity(source_context.request_id, "request_id"),
        request_revision=source_context.request_revision,
        batch=filtered_identity(source_context.batch, "batch_id"),
        batch_revision=source_context.batch_revision,
        subscription=filtered_identity(
            source_context.subscription,
            "subscription_id",
        ),
    )
    if isinstance(record_input, _PreviewAdmissionFailureInput):
        return _CanonicalObservation(
            run_id=_filtered_value(run_id),
            ordinal=ordinal,
            timestamp=_filtered_value(timestamp),
            source=_PREVIEW_SOURCE,
            event=None,
            category=context.category,
            exception_type=None,
            exception_chain=(),
            traceback_frames=(),
            truncations=tuple(dict.fromkeys(truncations)),
            preview_context=context,
        )

    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_PREVIEW_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        preview_context=context,
    )


def _canonical_export_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _ExportAdmissionFailureInput | _ExportCaughtExceptionInput,
) -> _CanonicalObservation:
    if type(record_input) not in {
        _ExportAdmissionFailureInput,
        _ExportCaughtExceptionInput,
    }:
        raise TypeError("Export admission input must be private and validated")

    source_context = record_input.context
    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        if value == "-":
            return value
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    context = _ExportAdmissionDiagnosticContext(
        category=source_context.category,
        code=source_context.code,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        tab_id=filtered_identity(source_context.tab_id, "tab_id"),
        session_id=filtered_identity(source_context.session_id, "session_id"),
        runtime_id=filtered_identity(source_context.runtime_id, "runtime_id"),
        runtime_generation=source_context.runtime_generation,
        project_id=filtered_identity(source_context.project_id, "project_id"),
        project_revision=source_context.project_revision,
        source_context_id=filtered_identity(
            source_context.source_context_id,
            "source_context_id",
        ),
        source_context_revision=source_context.source_context_revision,
        request_id=filtered_identity(source_context.request_id, "request_id"),
        request_revision=source_context.request_revision,
        batch=filtered_identity(source_context.batch, "batch_id"),
        batch_revision=source_context.batch_revision,
        subscription=filtered_identity(
            source_context.subscription,
            "subscription_id",
        ),
        job=filtered_identity(source_context.job, "job_id"),
    )
    if isinstance(record_input, _ExportAdmissionFailureInput):
        return _CanonicalObservation(
            run_id=_filtered_value(run_id),
            ordinal=ordinal,
            timestamp=_filtered_value(timestamp),
            source=_EXPORT_SOURCE,
            event=None,
            category=context.category,
            exception_type=None,
            exception_chain=(),
            traceback_frames=(),
            truncations=tuple(dict.fromkeys(truncations)),
            export_context=context,
        )

    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_EXPORT_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        export_context=context,
    )


def _canonical_export_backend_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _ExportBackendFailureInput | _ExportBackendCaughtExceptionInput,
) -> _CanonicalObservation:
    if type(record_input) not in {
        _ExportBackendFailureInput,
        _ExportBackendCaughtExceptionInput,
    }:
        raise TypeError("Export backend input must be private and validated")
    source_context = record_input.context
    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    context = _ExportBackendDiagnosticContext(
        category=source_context.category,
        code=source_context.code,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        tab_id=filtered_identity(source_context.tab_id, "tab_id"),
        session_id=filtered_identity(source_context.session_id, "session_id"),
        runtime_id=filtered_identity(source_context.runtime_id, "runtime_id"),
        runtime_generation=source_context.runtime_generation,
        project_id=filtered_identity(source_context.project_id, "project_id"),
        project_revision=source_context.project_revision,
        source_context_id=filtered_identity(
            source_context.source_context_id,
            "source_context_id",
        ),
        source_context_revision=source_context.source_context_revision,
        request_id=filtered_identity(source_context.request_id, "request_id"),
        request_revision=source_context.request_revision,
        job=filtered_identity(source_context.job, "job_id"),
        lease=filtered_identity(source_context.lease, "lease_id"),
    )
    if isinstance(record_input, _ExportBackendFailureInput):
        return _CanonicalObservation(
            run_id=_filtered_value(run_id),
            ordinal=ordinal,
            timestamp=_filtered_value(timestamp),
            source=_EXPORT_SOURCE,
            event=None,
            category=context.category,
            exception_type=None,
            exception_chain=(),
            traceback_frames=(),
            truncations=tuple(dict.fromkeys(truncations)),
            export_backend_context=context,
        )

    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_EXPORT_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        export_backend_context=context,
    )


def _canonical_qt_theme_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _QtThemeFailureInput | _QtThemeCaughtExceptionInput,
) -> _CanonicalObservation:
    if type(record_input) not in {
        _QtThemeFailureInput,
        _QtThemeCaughtExceptionInput,
    }:
        raise TypeError("Qt Theme input must be private and validated")
    source_context = record_input.context
    sink, sink_truncated = _filtered_value_with_status(
        source_context.sink,
        redact_paths=False,
    )
    truncations: list[str] = []
    if sink_truncated:
        truncations.append("sink_id")
    context = _QtThemeDiagnosticContext(
        category=source_context.category,
        code=source_context.code,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        sink=sink,
    )
    if isinstance(record_input, _QtThemeFailureInput):
        return _CanonicalObservation(
            run_id=_filtered_value(run_id),
            ordinal=ordinal,
            timestamp=_filtered_value(timestamp),
            source=_QT_THEME_SOURCE,
            event=None,
            category=context.category,
            exception_type=None,
            exception_chain=(),
            traceback_frames=(),
            truncations=tuple(dict.fromkeys(truncations)),
            theme_context=context,
        )

    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_QT_THEME_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        theme_context=context,
    )


def _canonical_timeline_renderer_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _TimelineRendererObservationInput,
) -> _CanonicalObservation:
    if type(record_input) is not _TimelineRendererObservationInput:
        raise TypeError("Timeline renderer input must be private and validated")
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_TIMELINE_RENDERER_SOURCE,
        event=None,
        category=record_input.context.category,
        exception_type=None,
        exception_chain=(),
        traceback_frames=(),
        truncations=(),
        timeline_context=record_input.context,
    )


def _canonical_media_import_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _MediaImportReviewInput,
) -> _CanonicalObservation:
    if type(record_input) is not _MediaImportReviewInput:
        raise TypeError(
            "Media Import Review input must be private and validated"
        )

    source_context = record_input.context
    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    asset_id: str | None = None
    if source_context.asset_id is not None:
        asset_id = filtered_identity(source_context.asset_id, "asset_id")
    media_path: str | None = None
    if source_context.media_path is not None:
        media_path, path_truncated = _filtered_value_with_status(
            source_context.media_path,
            redact_paths=False,
        )
        if path_truncated:
            truncations.append("media_path")
    context = _MediaImportDiagnosticContext(
        category=source_context.category,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        reason=source_context.reason,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        review_id=filtered_identity(source_context.review_id, "review_id"),
        item_id=filtered_identity(source_context.item_id, "source_context_id"),
        asset_id=asset_id,
        code=source_context.code,
        media_path=media_path,
        container_stream_index=source_context.container_stream_index,
    )
    exception = record_input.exception
    exception_type: str | None = None
    exception_chain: tuple[_CanonicalExceptionNode, ...] = ()
    traceback_frames: tuple[_CanonicalTracebackFrame, ...] = ()
    if exception is not None:
        exception_type, was_truncated = _filtered_value_with_status(
            type(exception).__name__
        )
        if was_truncated:
            truncations.append("exception_type")
        fatal_input = _FatalExceptionInput(
            exception_type=type(exception),
            traceback=exception.__traceback__,
            exception=exception,
        )
        exception_chain = _canonical_exception_chain(
            fatal_input,
            truncations,
            include_message=True,
        )
        traceback_frames = _canonical_traceback_frames(
            exception.__traceback__,
            truncations,
        )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_MEDIA_IMPORT_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=exception_chain,
        traceback_frames=traceback_frames,
        truncations=tuple(dict.fromkeys(truncations)),
        media_import_context=context,
    )


def _canonical_media_drop_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _MediaDropObservationInput,
) -> _CanonicalObservation:
    if type(record_input) is not _MediaDropObservationInput:
        raise TypeError("Media drop input must be private and validated")

    source_context = record_input.context
    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    asset_id: str | None = None
    if source_context.asset_id is not None:
        asset_id = filtered_identity(source_context.asset_id, "asset_id")
    track_id: str | None = None
    if source_context.track_id is not None:
        track_id = filtered_identity(source_context.track_id, "track_id")
    context = _MediaDropDiagnosticContext(
        category=source_context.category,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        reason=source_context.reason,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        gesture_id=filtered_identity(source_context.gesture_id, "gesture_id"),
        asset_id=asset_id,
        code=source_context.code,
        track_id=track_id,
        at_value=source_context.at_value,
        at_timescale=source_context.at_timescale,
        window_width=source_context.window_width,
        window_height=source_context.window_height,
        scale_percent=source_context.scale_percent,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_MEDIA_DROP_SOURCE,
        event=None,
        category=context.category,
        exception_type=None,
        exception_chain=(),
        traceback_frames=(),
        truncations=tuple(dict.fromkeys(truncations)),
        media_drop_context=context,
    )


def _canonical_preview_playback_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    record_input: _PreviewPlaybackFailureInput | _PreviewPlaybackCaughtExceptionInput,
) -> _CanonicalObservation:
    if type(record_input) not in {
        _PreviewPlaybackFailureInput,
        _PreviewPlaybackCaughtExceptionInput,
    }:
        raise TypeError("Preview playback input must be private and validated")

    source_context = record_input.context
    truncations: list[str] = []

    def filtered_identity(value: str, field_name: str) -> str:
        filtered, was_truncated = _filtered_value_with_status(value)
        if was_truncated:
            truncations.append(field_name)
        return filtered

    context = _PreviewPlaybackDiagnosticContext(
        category=source_context.category,
        kind=source_context.kind,
        code=source_context.code,
        phase=source_context.phase,
        lifecycle=source_context.lifecycle,
        late_discarded=source_context.late_discarded,
        origin=source_context.origin,
        tab_id=filtered_identity(source_context.tab_id, "tab_id"),
        session_id=filtered_identity(source_context.session_id, "session_id"),
        runtime_id=filtered_identity(source_context.runtime_id, "runtime_id"),
        runtime_generation=source_context.runtime_generation,
        project_id=filtered_identity(source_context.project_id, "project_id"),
        project_revision=source_context.project_revision,
        source_context_id=filtered_identity(
            source_context.source_context_id,
            "source_context_id",
        ),
        source_context_revision=source_context.source_context_revision,
        request_id=filtered_identity(source_context.request_id, "request_id"),
        request_revision=source_context.request_revision,
        generation=source_context.generation,
        device_epoch=source_context.device_epoch,
        request_identity=filtered_identity(
            source_context.request_identity,
            "request_identity",
        ),
    )
    if isinstance(record_input, _PreviewPlaybackFailureInput):
        return _CanonicalObservation(
            run_id=_filtered_value(run_id),
            ordinal=ordinal,
            timestamp=_filtered_value(timestamp),
            source=_PREVIEW_PLAYBACK_SOURCE,
            event=None,
            category=context.category,
            exception_type=None,
            exception_chain=(),
            traceback_frames=(),
            truncations=tuple(dict.fromkeys(truncations)),
            playback_context=context,
        )

    exception_type, exception_type_truncated = _filtered_value_with_status(
        record_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    fatal_input = _FatalExceptionInput(
        exception_type=record_input.exception_type,
        traceback=record_input.traceback,
        exception=record_input.exception,
    )
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source=_PREVIEW_PLAYBACK_SOURCE,
        event=None,
        category=context.category,
        exception_type=exception_type,
        exception_chain=_canonical_exception_chain(fatal_input, truncations),
        traceback_frames=_canonical_traceback_frames(
            record_input.traceback,
            truncations,
        ),
        truncations=tuple(dict.fromkeys(truncations)),
        playback_context=context,
    )


def _canonical_lifecycle_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    event: _LifecycleEvent,
) -> _CanonicalObservation:
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source="application",
        event=event.value,
        category=None,
        exception_type=None,
        exception_chain=(),
        traceback_frames=(),
        truncations=(),
    )


def _canonical_fatal_observation(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    fatal_input: _FatalExceptionInput,
) -> _CanonicalObservation:
    if (
        not isinstance(fatal_input.exception_type, type)
        or not issubclass(fatal_input.exception_type, BaseException)
    ):
        raise TypeError("fatal exception type must be a BaseException type")
    if fatal_input.traceback is not None and not isinstance(fatal_input.traceback, TracebackType):
        raise TypeError("fatal traceback must be a traceback or None")
    if fatal_input.exception is not None and type(fatal_input.exception) is not fatal_input.exception_type:
        raise TypeError("fatal exception instance must match its private exception type")

    truncations: list[str] = []
    exception_type, exception_type_truncated = _filtered_value_with_status(
        fatal_input.exception_type.__name__
    )
    if exception_type_truncated:
        truncations.append("exception_type")
    chain = _canonical_exception_chain(fatal_input, truncations)
    frames = _canonical_traceback_frames(fatal_input.traceback, truncations)
    return _CanonicalObservation(
        run_id=_filtered_value(run_id),
        ordinal=ordinal,
        timestamp=_filtered_value(timestamp),
        source="qt",
        event=None,
        category="unknown",
        exception_type=exception_type,
        exception_chain=chain,
        traceback_frames=frames,
        truncations=tuple(dict.fromkeys(truncations)),
    )


def _canonical_exception_chain(
    fatal_input: _FatalExceptionInput,
    truncations: list[str],
    *,
    include_message: bool = False,
) -> tuple[_CanonicalExceptionNode, ...]:
    exception = fatal_input.exception
    if exception is None:
        return (_CanonicalExceptionNode("root", _filtered_value(fatal_input.exception_type.__name__)),)

    nodes: list[_CanonicalExceptionNode] = []
    seen: set[int] = set()
    relation = "root"
    current: BaseException | None = exception
    while current is not None and id(current) not in seen:
        if len(nodes) == _MAX_EXCEPTION_CHAIN_NODES:
            truncations.append("exception_chain")
            break
        seen.add(id(current))
        exception_type, was_truncated = _filtered_value_with_status(type(current).__name__)
        if was_truncated:
            truncations.append("exception_type")
        message: str | None = None
        if include_message:
            message, message_truncated = _filtered_value_with_status(
                _exception_message(current),
                redact_paths=False,
            )
            if message_truncated:
                truncations.append("exception_message")
        nodes.append(_CanonicalExceptionNode(relation, exception_type, message))
        if current.__cause__ is not None:
            current = current.__cause__
            relation = "cause"
        elif current.__context__ is not None and not current.__suppress_context__:
            current = current.__context__
            relation = "context"
        else:
            current = None
    if current is not None and id(current) in seen:
        truncations.append("exception_chain_cycle")
    return tuple(nodes)


def _exception_message(exception: BaseException) -> str:
    """Return one exception's message text without touching repr/args/notes."""

    try:
        message = str(exception)
    except Exception:
        return type(exception).__name__
    return message if message else type(exception).__name__


def _canonical_traceback_frames(
    traceback: TracebackType | None,
    truncations: list[str],
) -> tuple[_CanonicalTracebackFrame, ...]:
    extracted = _traceback_metadata_frames(traceback)
    if len(extracted) > _MAX_FATAL_STACK_FRAMES:
        truncations.append("traceback_frames")
        extracted = extracted[-_MAX_FATAL_STACK_FRAMES:]

    frames: list[_CanonicalTracebackFrame] = []
    for frame in extracted:
        filename, filename_truncated = _filtered_value_with_status(
            _safe_stack_filename(frame.filename),
            redact_paths=False,
        )
        function, function_truncated = _filtered_value_with_status(frame.name)
        if filename_truncated:
            truncations.append("traceback_filename")
        if function_truncated:
            truncations.append("traceback_function")
        line = frame.lineno if type(frame.lineno) is int and frame.lineno >= 0 else 0
        frames.append(_CanonicalTracebackFrame(filename, function, line))
    return tuple(frames)


def _traceback_metadata_frames(traceback: TracebackType | None) -> StackSummary:
    """Capture frame metadata without loading source lines or frame locals."""

    if traceback is None:
        return StackSummary()
    return StackSummary.extract(walk_tb(traceback), lookup_lines=False)


def _validate_canonical_observation(observation: _CanonicalObservation) -> None:
    """Reject malformed internal inputs before any sink formatting occurs."""

    if type(observation) is not _CanonicalObservation:
        raise TypeError("diagnostics observation must be a private canonical observation")
    if not observation.run_id or type(observation.ordinal) is not int or observation.ordinal < 1:
        raise ValueError("diagnostics observation identity is invalid")
    if not observation.timestamp or observation.source not in {
        "application",
        "qt",
        "media",
        _MEDIA_IMPORT_SOURCE,
        _MEDIA_DROP_SOURCE,
        _WORKSPACE_SOURCE,
        _PREVIEW_SOURCE,
        _EXPORT_SOURCE,
    }:
        raise ValueError("diagnostics observation metadata is invalid")
    if (
        observation.source != _MEDIA_IMPORT_SOURCE
        and observation.media_import_context is not None
    ):
        raise ValueError(
            "media import diagnostics fields require the media_import source"
        )
    if (
        observation.source != _MEDIA_DROP_SOURCE
        and observation.media_drop_context is not None
    ):
        raise ValueError(
            "media drop diagnostics fields require the media_drop source"
        )
    if observation.source == "application":
        if observation.event not in {event.value for event in _LifecycleEvent}:
            raise ValueError("lifecycle diagnostics observation is invalid")
        if observation.category is not None or observation.exception_type is not None:
            raise ValueError("lifecycle diagnostics observation has fatal fields")
        if observation.media_context is not None:
            raise ValueError("lifecycle diagnostics observation has media fields")
        if observation.workspace_context is not None:
            raise ValueError("lifecycle diagnostics observation has Workspace fields")
        if (
            observation.preview_context is not None
            or observation.export_context is not None
            or observation.export_backend_context is not None
            or observation.theme_context is not None
            or observation.timeline_context is not None
            or observation.playback_context is not None
        ):
            raise ValueError("lifecycle diagnostics observation has Preview fields")
    elif observation.source == "qt":
        if observation.timeline_context is not None:
            if (
                observation.event is not None
                or observation.category != _TIMELINE_RENDERER_CATEGORY
                or observation.media_context is not None
                or observation.workspace_context is not None
                or observation.preview_context is not None
                or observation.export_context is not None
                or observation.export_backend_context is not None
                or observation.theme_context is not None
                or observation.playback_context is not None
                or observation.category != observation.timeline_context.category
                or observation.exception_type is not None
                or observation.exception_chain
                or observation.traceback_frames
                or observation.truncations
            ):
                raise ValueError(
                    "Timeline renderer diagnostics observation is invalid"
                )
            _validate_timeline_renderer_context(observation.timeline_context)
        elif observation.theme_context is not None:
            if (
                observation.event is not None
                or observation.category != _QT_THEME_CATEGORY
                or observation.media_context is not None
                or observation.workspace_context is not None
                or observation.preview_context is not None
                or observation.export_context is not None
                or observation.export_backend_context is not None
                or observation.timeline_context is not None
                or observation.playback_context is not None
                or observation.category != observation.theme_context.category
            ):
                raise ValueError("Qt Theme diagnostics observation is invalid")
            _validate_qt_theme_context(observation.theme_context)
            if observation.exception_type is None:
                if observation.exception_chain or observation.traceback_frames:
                    raise ValueError("Qt Theme typed observation has exception fields")
            elif not observation.exception_chain:
                raise ValueError(
                    "Qt Theme caught observation is missing exception fields"
                )
        else:
            if (
                observation.event is not None
                or observation.category != "unknown"
                or not observation.exception_type
                or not observation.exception_chain
            ):
                raise ValueError("fatal diagnostics observation is invalid")
            if observation.media_context is not None:
                raise ValueError("fatal diagnostics observation has media fields")
            if observation.workspace_context is not None:
                raise ValueError("fatal diagnostics observation has Workspace fields")
            if (
                observation.preview_context is not None
                or observation.export_context is not None
                or observation.export_backend_context is not None
                or observation.timeline_context is not None
                or observation.playback_context is not None
            ):
                raise ValueError("fatal diagnostics observation has Preview fields")
    elif observation.source == "media":
        if (
            observation.event is not None
            or not observation.exception_type
            or not observation.exception_chain
            or observation.media_context is None
            or observation.workspace_context is not None
            or observation.preview_context is not None
            or observation.export_context is not None
            or observation.export_backend_context is not None
            or observation.theme_context is not None
            or observation.timeline_context is not None
            or observation.playback_context is not None
            or observation.category != observation.media_context.category
        ):
            raise ValueError("media diagnostics observation is invalid")
        _validate_media_context(observation.media_context)
    elif observation.source == _MEDIA_IMPORT_SOURCE:
        context = observation.media_import_context
        if (
            observation.event is not None
            or context is None
            or observation.category != _MEDIA_IMPORT_CATEGORY
            or observation.category != context.category
            or observation.media_context is not None
            or observation.workspace_context is not None
            or observation.preview_context is not None
            or observation.export_context is not None
            or observation.export_backend_context is not None
            or observation.theme_context is not None
            or observation.timeline_context is not None
            or observation.playback_context is not None
        ):
            raise ValueError("media import diagnostics observation is invalid")
        _validate_media_import_context(context)
        if observation.exception_type is None:
            if observation.exception_chain or observation.traceback_frames:
                raise ValueError(
                    "media import typed observation has exception fields"
                )
        elif not observation.exception_chain:
            raise ValueError(
                "media import caught observation is missing exception fields"
            )
    elif observation.source == _MEDIA_DROP_SOURCE:
        context = observation.media_drop_context
        if (
            observation.event is not None
            or context is None
            or observation.category != _MEDIA_DROP_CATEGORY
            or observation.category != context.category
            or observation.media_context is not None
            or observation.workspace_context is not None
            or observation.preview_context is not None
            or observation.export_context is not None
            or observation.export_backend_context is not None
            or observation.theme_context is not None
            or observation.timeline_context is not None
            or observation.playback_context is not None
            or observation.media_import_context is not None
            or observation.exception_type is not None
            or observation.exception_chain
            or observation.traceback_frames
        ):
            raise ValueError("media drop diagnostics observation is invalid")
        _validate_media_drop_context(context)
    elif observation.source == _PREVIEW_SOURCE:
        context = observation.preview_context
        playback_context = observation.playback_context
        if (
            observation.event is not None
            or observation.media_context is not None
            or observation.workspace_context is not None
            or observation.export_context is not None
            or observation.export_backend_context is not None
            or observation.theme_context is not None
            or observation.timeline_context is not None
            or (context is None) == (playback_context is None)
            or observation.category
            != (
                context.category
                if context is not None
                else playback_context.category
            )
        ):
            raise ValueError("Preview diagnostics observation is invalid")
        if playback_context is not None:
            _validate_preview_playback_context(playback_context)
            if playback_context.code in _PREVIEW_PLAYBACK_CAUGHT_ROWS:
                if not observation.exception_type or not observation.exception_chain:
                    raise ValueError(
                        "Preview playback caught observation is missing exception fields"
                    )
            elif (
                observation.exception_type is not None
                or observation.exception_chain
                or observation.traceback_frames
            ):
                raise ValueError(
                    "Preview playback typed observation has exception fields"
                )
        else:
            _validate_preview_context(context)
            if context.code in _PREVIEW_PHASE_CODES[context.phase]:
                if (
                    observation.exception_type is not None
                    or observation.exception_chain
                    or observation.traceback_frames
                ):
                    raise ValueError("Preview typed observation has exception fields")
            elif not observation.exception_type or not observation.exception_chain:
                raise ValueError("Preview caught observation is missing exception fields")
    elif observation.source == _EXPORT_SOURCE:
        context = observation.export_context
        backend_context = observation.export_backend_context
        if (
            observation.event is not None
            or observation.media_context is not None
            or observation.workspace_context is not None
            or observation.preview_context is not None
            or observation.theme_context is not None
            or observation.timeline_context is not None
            or observation.playback_context is not None
            or (context is None) == (backend_context is None)
            or observation.category
            != (context.category if context is not None else backend_context.category)
        ):
            raise ValueError("Export diagnostics observation is invalid")
        if context is not None:
            _validate_export_context(context)
            if context.code in _EXPORT_PHASE_CODES[context.phase]:
                if (
                    observation.exception_type is not None
                    or observation.exception_chain
                    or observation.traceback_frames
                ):
                    raise ValueError("Export typed observation has exception fields")
            elif not observation.exception_type or not observation.exception_chain:
                raise ValueError("Export caught observation is missing exception fields")
        else:
            assert backend_context is not None
            _validate_export_backend_context(backend_context)
            if backend_context.code in _EXPORT_BACKEND_TYPED_CODES:
                if (
                    observation.exception_type is not None
                    or observation.exception_chain
                    or observation.traceback_frames
                ):
                    raise ValueError(
                        "Export backend typed observation has exception fields"
                    )
            elif not observation.exception_type or not observation.exception_chain:
                raise ValueError(
                    "Export backend caught observation is missing exception fields"
                )
    else:
        if (
            observation.event is not None
            or observation.media_context is not None
            or observation.workspace_context is None
            or observation.preview_context is not None
            or observation.export_context is not None
            or observation.export_backend_context is not None
            or observation.theme_context is not None
            or observation.timeline_context is not None
            or observation.playback_context is not None
            or observation.category != observation.workspace_context.category
        ):
            raise ValueError("Workspace diagnostics observation is invalid")
        _validate_workspace_context(observation.workspace_context)
        if isinstance(
            observation.workspace_context,
            _WorkspaceOperationDiagnosticContext,
        ):
            if observation.workspace_context.category == _WORKSPACE_OPERATION_CATEGORY:
                if (
                    observation.exception_type is not None
                    or observation.exception_chain
                    or observation.traceback_frames
                ):
                    raise ValueError("Workspace operation observation has exception fields")
            elif (
                not observation.exception_type
                or not observation.exception_chain
            ):
                raise ValueError("Workspace caught observation is missing exception fields")
        elif not observation.exception_type or not observation.exception_chain:
            raise ValueError("Workspace diagnostics observation is missing exception fields")

    for value in (observation.run_id, observation.timestamp, observation.source):
        _require_sink_safe_value(value)
    if observation.exception_type is not None:
        _require_sink_safe_value(observation.exception_type)
    for node in observation.exception_chain:
        if type(node) is not _CanonicalExceptionNode or node.relation not in {"root", "cause", "context"}:
            raise ValueError("exception chain node is invalid")
        _require_sink_safe_value(node.exception_type)
        if node.message is not None:
            _require_sink_safe_value(node.message)
    for frame in observation.traceback_frames:
        if type(frame) is not _CanonicalTracebackFrame or type(frame.line) is not int or frame.line < 0:
            raise ValueError("traceback frame is invalid")
        _require_sink_safe_value(frame.filename)
        _require_sink_safe_value(frame.function)
    allowed_truncations = {
        "exception_type",
        "exception_chain",
        "exception_chain_cycle",
        "exception_message",
        "traceback_frames",
        "traceback_filename",
        "traceback_function",
        "work_correlation",
        "subscription_correlation",
        "batch_correlation",
        "batch_id",
        "evidence_id",
        "tab_id",
        "session_id",
        "runtime_id",
        "project_id",
        "source_context_id",
        "review_id",
        "asset_id",
        "media_path",
        "request_id",
        "job_id",
        "lease_id",
        "generation",
        "device_epoch",
        "request_identity",
        "subscription_id",
        "operation_id",
        "workspace_id",
        "invocation_id",
        "continuation_id",
        "effect_id",
        "sink_id",
        "profile_bytes",
    }
    for truncation in observation.truncations:
        if truncation not in allowed_truncations:
            raise ValueError("diagnostics truncation marker is invalid")


def _project_canonical_observation(
    observation: _CanonicalObservation,
    *,
    alias=None,
) -> _DiagnosticsProfiles:
    """Produce all four profiles from the one validated, filtered input."""

    if observation.source == "application":
        return _project_lifecycle_observation(observation)
    if observation.source == "media":
        return _project_media_observation(observation, alias or _default_media_alias)
    if observation.source == _MEDIA_IMPORT_SOURCE:
        return _project_media_import_observation(
            observation,
            alias or _default_media_alias,
        )
    if observation.source == _MEDIA_DROP_SOURCE:
        return _project_media_drop_observation(
            observation,
            alias or _default_media_alias,
        )
    if observation.source == _PREVIEW_SOURCE:
        if observation.playback_context is not None:
            return _project_preview_playback_observation(
                observation,
                alias or _default_workspace_alias,
            )
        return _project_preview_observation(
            observation,
            alias or _default_workspace_alias,
        )
    if observation.source == _EXPORT_SOURCE:
        if observation.export_backend_context is not None:
            return _project_export_backend_observation(
                observation,
                alias or _default_workspace_alias,
            )
        return _project_export_observation(
            observation,
            alias or _default_workspace_alias,
        )
    if (
        observation.source == _TIMELINE_RENDERER_SOURCE
        and observation.timeline_context is not None
    ):
        return _project_timeline_renderer_observation(observation)
    if observation.source == _QT_THEME_SOURCE and observation.theme_context is not None:
        return _project_qt_theme_observation(
            observation,
            alias or _default_workspace_alias,
        )
    if observation.source == _WORKSPACE_SOURCE:
        return _project_workspace_observation(
            observation,
            alias or _default_workspace_alias,
        )
    return _project_fatal_observation(observation)


def _project_lifecycle_observation(observation: _CanonicalObservation) -> _DiagnosticsProfiles:
    return _DiagnosticsProfiles(
        file=_format_lifecycle_file_projection(observation),
        # FDL-04 adds no lifecycle View, Details, or Copy delivery.
        view=None,
        copy=None,
        debug=_format_lifecycle_debug_projection(observation),
    )


def _format_lifecycle_file_projection(observation: _CanonicalObservation) -> bytes:
    file_lines = [
        f"run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source=application event={observation.event}"
    ]
    return _encode_profile(file_lines)


def _format_lifecycle_debug_projection(observation: _CanonicalObservation) -> bytes:
    debug_lines = [
        f"run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source=application event={observation.event}"
    ]
    return _encode_profile(debug_lines)


def _project_fatal_observation(observation: _CanonicalObservation) -> _DiagnosticsProfiles:
    return _DiagnosticsProfiles(
        file=_format_fatal_file_projection(observation),
        # FDL-04 preserves the existing fatal View, Details, and Copy behavior.
        view=None,
        copy=None,
        debug=_format_fatal_debug_projection(observation),
    )


def _validate_media_context(context: _MediaDiagnosticContext) -> None:
    if type(context) is not _MediaDiagnosticContext:
        raise ValueError("media diagnostics context is invalid")
    if (
        context.category not in _MEDIA_CATEGORY_PHASES
        or context.phase != _MEDIA_CATEGORY_PHASES[context.category]
        or context.lifecycle not in _MEDIA_LIFECYCLES
        or type(context.late_discarded) is not bool
        or context.origin != "media_observation_owner"
    ):
        raise ValueError("media diagnostics context metadata is invalid")
    for value in (
        context.work_correlation,
        context.subscription_correlation,
        context.batch_correlation,
        context.evidence_id,
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
        context.source_context_id,
    ):
        if value is not None:
            _require_sink_safe_value(value)
    for value in (
        context.revision,
        context.runtime_generation,
        context.project_revision,
        context.source_context_revision,
    ):
        if value is not None and (
            isinstance(value, bool) or type(value) is not int or value < 0
        ):
            raise ValueError("media diagnostics revision is invalid")
    scope_values = (
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
        context.source_context_id,
        context.runtime_generation,
        context.project_revision,
        context.source_context_revision,
    )
    if any(value is None for value in scope_values) and any(
        value is not None for value in scope_values
    ):
        raise ValueError("media diagnostics scope is incomplete")


def _validate_media_drop_context(
    context: _MediaDropDiagnosticContext,
) -> None:
    if type(context) is not _MediaDropDiagnosticContext:
        raise ValueError("media drop diagnostics context is invalid")
    if (
        context.category != _MEDIA_DROP_CATEGORY
        or context.origin != _MEDIA_DROP_ORIGIN
        or type(context.late_discarded) is not bool
    ):
        raise ValueError("media drop diagnostics metadata is invalid")
    row = _MEDIA_DROP_ROWS.get(context.code)
    if row is None or row != (context.phase, context.lifecycle):
        raise ValueError("media drop diagnostics matrix is invalid")
    if context.reason not in _MEDIA_DROP_REASONS_BY_CODE.get(
        context.code,
        frozenset(),
    ):
        raise ValueError("media drop diagnostics reason is invalid")
    for value in (
        context.category,
        context.phase,
        context.lifecycle,
        context.reason,
        context.origin,
        context.code,
    ):
        _require_sink_safe_value(value)
    if not _is_workspace_identity(context.gesture_id) or context.gesture_id == "-":
        raise ValueError("media drop diagnostics gesture is invalid")
    for optional in (context.asset_id, context.track_id):
        if optional is not None and (
            not _is_workspace_identity(optional) or optional == "-"
        ):
            raise ValueError("media drop diagnostics identity is invalid")
    if (context.at_value is None) != (context.at_timescale is None):
        raise ValueError("media drop diagnostics time is invalid")
    if context.at_value is not None and (
        context.at_value < 0 or context.at_timescale <= 0
    ):
        raise ValueError("media drop diagnostics time is invalid")
    if (context.window_width is None) != (context.window_height is None):
        raise ValueError("media drop diagnostics window is invalid")
    if context.window_width is not None and (
        context.window_width < 0 or context.window_height < 0
    ):
        raise ValueError("media drop diagnostics window is invalid")
    if context.scale_percent is not None and context.scale_percent <= 0:
        raise ValueError("media drop diagnostics scale is invalid")
    if context.late_discarded and context.code != "media_drop_admission_late":
        raise ValueError("media drop diagnostics discarded row is invalid")
    if context.code == "media_drop_admission_late" and not context.late_discarded:
        raise ValueError("media drop diagnostics discarded row is invalid")


def _validate_media_import_context(
    context: _MediaImportDiagnosticContext,
) -> None:
    if type(context) is not _MediaImportDiagnosticContext:
        raise ValueError("media import diagnostics context is invalid")
    if (
        context.category != _MEDIA_IMPORT_CATEGORY
        or context.origin not in _MEDIA_IMPORT_ORIGINS
        or type(context.late_discarded) is not bool
    ):
        raise ValueError("media import diagnostics metadata is invalid")
    row = _MEDIA_IMPORT_ROWS.get(context.code)
    if row is None or row != (context.phase, context.reason, context.lifecycle):
        raise ValueError("media import diagnostics matrix is invalid")
    if context.phase not in _MEDIA_IMPORT_PHASES:
        raise ValueError("media import diagnostics phase is invalid")
    if context.lifecycle not in _MEDIA_IMPORT_LIFECYCLES:
        raise ValueError("media import diagnostics lifecycle is invalid")
    for value in (
        context.category,
        context.phase,
        context.reason,
        context.origin,
    ):
        _require_sink_safe_value(value)
    if (
        not _is_workspace_identity(context.review_id)
        or context.review_id == "-"
        or not _is_workspace_identity(context.item_id)
        or context.item_id == "-"
    ):
        raise ValueError("media import diagnostics identity is invalid")
    if context.asset_id is not None and (
        not _is_workspace_identity(context.asset_id) or context.asset_id == "-"
    ):
        raise ValueError("media import diagnostics asset identity is invalid")
    if not _is_workspace_identity(context.code):
        raise ValueError("media import diagnostics code is invalid")
    if context.media_path is not None:
        if type(context.media_path) is not str or not context.media_path:
            raise ValueError("media import diagnostics path is invalid")
        _require_sink_safe_value(context.media_path)
    if context.container_stream_index is not None and (
        isinstance(context.container_stream_index, bool)
        or type(context.container_stream_index) is not int
        or context.container_stream_index < 0
    ):
        raise ValueError("media import diagnostics stream index is invalid")


def _validate_preview_context(context: _PreviewAdmissionDiagnosticContext) -> None:
    if type(context) is not _PreviewAdmissionDiagnosticContext:
        raise ValueError("Preview diagnostics context is invalid")
    if (
        context.category != _PREVIEW_CATEGORY
        or context.origin != _PREVIEW_ORIGIN
        or context.phase not in _PREVIEW_PHASE_CODES
        or type(context.late_discarded) is not bool
    ):
        raise ValueError("Preview diagnostics metadata is invalid")
    if context.code in _PREVIEW_PHASE_CODES[context.phase]:
        expected_lifecycle = "failed" if context.phase == "delivery" else "blocked"
        if context.late_discarded or context.lifecycle != expected_lifecycle:
            raise ValueError("Preview typed diagnostics matrix is invalid")
    else:
        row = _PREVIEW_CAUGHT_ROWS.get(context.code)
        if row is None or row[0] != context.phase:
            raise ValueError("Preview caught diagnostics matrix is invalid")
        if context.late_discarded:
            if context.lifecycle != "terminal":
                raise ValueError("Preview late diagnostics lifecycle is invalid")
        elif context.lifecycle != row[1]:
            raise ValueError("Preview caught diagnostics lifecycle is invalid")

    required_identities = (
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
        context.source_context_id,
        context.request_id,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        raise ValueError("Preview diagnostics required identity is invalid")
    optional_identities = (context.batch, context.subscription)
    if any(
        value != "-" and not _is_workspace_identity(value)
        for value in optional_identities
    ):
        raise ValueError("Preview diagnostics identity is invalid")
    for value in (
        context.category,
        context.code,
        context.phase,
        context.lifecycle,
        context.origin,
        *required_identities,
        *optional_identities,
    ):
        _require_sink_safe_value(value)
    revisions = (
        context.runtime_generation,
        context.project_revision,
        context.source_context_revision,
        context.request_revision,
        context.batch_revision,
    )
    if any(
        value is not None and (type(value) is not int or value < 0)
        for value in revisions
    ):
        raise ValueError("Preview diagnostics revision is invalid")
    if context.phase in {"plan", "subscribe"}:
        if (
            context.batch != "-"
            or context.subscription != "-"
            or context.batch_revision is not None
        ):
            raise ValueError("Preview plan correlation sentinel is invalid")
    elif (
        context.batch == "-"
        or context.subscription == "-"
        or context.batch_revision is None
    ):
        raise ValueError("Preview delivery correlation is incomplete")


def _validate_export_context(context: _ExportAdmissionDiagnosticContext) -> None:
    if type(context) is not _ExportAdmissionDiagnosticContext:
        raise ValueError("Export diagnostics context is invalid")
    if (
        context.category != _EXPORT_CATEGORY
        or context.origin != _EXPORT_ORIGIN
        or context.phase not in _EXPORT_PHASE_CODES
        or type(context.late_discarded) is not bool
    ):
        raise ValueError("Export diagnostics metadata is invalid")
    if context.code in _EXPORT_PHASE_CODES[context.phase]:
        expected_lifecycle = "failed" if context.phase == "delivery" else "blocked"
        if context.late_discarded or context.lifecycle != expected_lifecycle:
            raise ValueError("Export typed diagnostics matrix is invalid")
    else:
        row = _EXPORT_CAUGHT_ROWS.get(context.code)
        if row is None or row[0] != context.phase:
            raise ValueError("Export caught diagnostics matrix is invalid")
        if context.late_discarded:
            if context.lifecycle != "terminal":
                raise ValueError("Export late diagnostics lifecycle is invalid")
        elif context.lifecycle != row[1]:
            raise ValueError("Export caught diagnostics lifecycle is invalid")

    required_identities = (
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
        context.source_context_id,
        context.request_id,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        raise ValueError("Export diagnostics required identity is invalid")
    for value in (context.batch, context.subscription, context.job):
        if value != "-" and not _is_workspace_identity(value):
            raise ValueError("Export diagnostics identity is invalid")
    for value in (
        context.category,
        context.code,
        context.phase,
        context.lifecycle,
        context.origin,
        *required_identities,
        context.batch,
        context.subscription,
        context.job,
    ):
        _require_sink_safe_value(value)
    revisions = (
        context.runtime_generation,
        context.project_revision,
        context.source_context_revision,
        context.request_revision,
        context.batch_revision,
    )
    if any(
        value is not None and (type(value) is not int or value < 0)
        for value in revisions
    ):
        raise ValueError("Export diagnostics revision is invalid")

    batch_empty = (
        context.batch == "-"
        and context.subscription == "-"
        and context.batch_revision is None
    )
    batch_complete = (
        context.batch != "-"
        and context.subscription != "-"
        and context.batch_revision is not None
    )
    if context.phase == "subscribe" and not batch_empty:
        raise ValueError("Export subscribe correlation sentinel is invalid")
    if context.phase == "plan" and not (batch_empty or batch_complete):
        raise ValueError("Export plan correlation is incomplete")
    if context.phase in {"delivery", "preflight"} and not batch_complete:
        raise ValueError("Export delivery correlation is incomplete")


def _validate_export_backend_context(
    context: _ExportBackendDiagnosticContext,
) -> None:
    if type(context) is not _ExportBackendDiagnosticContext:
        raise ValueError("Export backend diagnostics context is invalid")
    if (
        context.category != _EXPORT_BACKEND_CATEGORY
        or context.origin != _EXPORT_BACKEND_ORIGIN
        or context.phase not in _EXPORT_BACKEND_PHASES
        or type(context.late_discarded) is not bool
    ):
        raise ValueError("Export backend diagnostics metadata is invalid")
    if context.code in _EXPORT_BACKEND_TYPED_CODES:
        if context.late_discarded or context.lifecycle != "failed":
            raise ValueError("Export backend typed diagnostics matrix is invalid")
    elif context.code == _EXPORT_BACKEND_CAUGHT_CODE:
        if context.late_discarded:
            if context.lifecycle != "terminal":
                raise ValueError("Export backend late diagnostics lifecycle is invalid")
        elif context.lifecycle != "failed":
            raise ValueError("Export backend caught diagnostics lifecycle is invalid")
    else:
        raise ValueError("Export backend diagnostics code is invalid")

    required_identities = (
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
        context.source_context_id,
        context.request_id,
        context.job,
        context.lease,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        raise ValueError("Export backend diagnostics required identity is invalid")
    for value in (
        context.category,
        context.code,
        context.phase,
        context.lifecycle,
        context.origin,
        *required_identities,
    ):
        _require_sink_safe_value(value)
    revisions = (
        context.runtime_generation,
        context.project_revision,
        context.source_context_revision,
        context.request_revision,
    )
    if any(type(value) is not int or value < 0 for value in revisions):
        raise ValueError("Export backend diagnostics revision is invalid")


def _validate_preview_playback_context(
    context: _PreviewPlaybackDiagnosticContext,
) -> None:
    if type(context) is not _PreviewPlaybackDiagnosticContext:
        raise ValueError("Preview playback diagnostics context is invalid")
    if (
        context.category != _PREVIEW_PLAYBACK_CATEGORY
        or context.origin != _PREVIEW_PLAYBACK_ORIGIN
        or context.phase not in _PREVIEW_PLAYBACK_PHASES
        or context.kind not in _PREVIEW_PLAYBACK_KINDS
        or type(context.late_discarded) is not bool
    ):
        raise ValueError("Preview playback diagnostics metadata is invalid")
    if context.code in _PREVIEW_PLAYBACK_CAUGHT_ROWS:
        if (
            _PREVIEW_PLAYBACK_CAUGHT_ROWS[context.code] != context.phase
            or _PREVIEW_PLAYBACK_CAUGHT_KIND.get(context.phase) != context.kind
        ):
            raise ValueError("Preview playback caught diagnostics phase is invalid")
        if context.late_discarded:
            if context.lifecycle != "terminal":
                raise ValueError("Preview playback late diagnostics lifecycle is invalid")
        elif context.lifecycle != "failed":
            raise ValueError("Preview playback caught diagnostics lifecycle is invalid")
    else:
        if (
            context.code not in _PREVIEW_PLAYBACK_PHASE_CODES.get(
                (context.phase, context.kind),
                (),
            )
            or context.lifecycle != "failed"
            or context.late_discarded
        ):
            raise ValueError("Preview playback typed diagnostics matrix is invalid")

    required_identities = (
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
        context.source_context_id,
        context.request_id,
        context.request_identity,
    )
    if any(
        not _is_workspace_identity(value) or value == "-"
        for value in required_identities
    ):
        raise ValueError("Preview playback diagnostics identity is invalid")
    for value in (
        context.category,
        context.kind,
        context.code,
        context.phase,
        context.lifecycle,
        context.origin,
        *required_identities,
    ):
        _require_sink_safe_value(value)
    revisions = (
        context.runtime_generation,
        context.project_revision,
        context.source_context_revision,
        context.request_revision,
        context.generation,
        context.device_epoch,
    )
    if any(type(value) is not int or value < 0 for value in revisions):
        raise ValueError("Preview playback diagnostics revision is invalid")


def _validate_workspace_context(
    context: _WorkspaceDiagnosticContext | _WorkspaceOperationDiagnosticContext,
) -> None:
    if type(context) is _WorkspaceOperationDiagnosticContext:
        _validate_workspace_operation_context(context)
        return
    if type(context) is not _WorkspaceDiagnosticContext:
        raise ValueError("Workspace diagnostics context is invalid")
    if (
        context.category != _WORKSPACE_CATEGORY
        or context.code != _WORKSPACE_CODE
        or context.phase != _WORKSPACE_PHASE
        or context.lifecycle != _WORKSPACE_LIFECYCLE
        or context.origin != _WORKSPACE_ORIGIN
        or context.command != _WORKSPACE_COMMAND
    ):
        raise ValueError("Workspace diagnostics metadata is invalid")
    for value in (
        context.operation_id,
        context.workspace_id,
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
    ):
        if not _is_workspace_identity(value):
            raise ValueError("Workspace diagnostics identity is invalid")
        _require_sink_safe_value(value)
    for value in (
        context.workspace_revision,
        context.runtime_generation,
        context.project_revision,
        context.command_revision,
    ):
        if type(value) is not int or value < 0:
            raise ValueError("Workspace diagnostics revision is invalid")


def _validate_workspace_operation_context(
    context: _WorkspaceOperationDiagnosticContext,
) -> None:
    if type(context) is not _WorkspaceOperationDiagnosticContext:
        raise ValueError("Workspace G2B diagnostics context is invalid")
    if context.category not in {
        _WORKSPACE_OPERATION_CATEGORY,
        _WORKSPACE_CAUGHT_CATEGORY,
    }:
        raise ValueError("Workspace G2B diagnostics category is invalid")
    if type(context.late_discarded) is not bool:
        raise ValueError("Workspace G2B diagnostics late flag is invalid")
    if context.category == _WORKSPACE_OPERATION_CATEGORY:
        if context.owner not in {
            "workspace",
            "project_storage",
            "project_format",
            "project_session",
        } or context.late_discarded:
            raise ValueError("Workspace operation diagnostics metadata is invalid")
        if not _workspace_operation_row(
            context.owner,
            context.code,
            context.phase,
            context.lifecycle,
            context.command,
        ):
            raise ValueError("Workspace operation diagnostics matrix is invalid")
        if context.code == "workspace_path_identity_unavailable":
            if context.reason not in _WORKSPACE_PATH_IDENTITY_REASONS:
                raise ValueError("Workspace operation diagnostics reason is invalid")
        elif context.reason != "-":
            raise ValueError("Workspace operation diagnostics reason is invalid")
    else:
        if context.owner != "-" or context.reason != "-":
            raise ValueError("Workspace caught diagnostics owner is invalid")
        row = _workspace_caught_row(context.code)
        if (
            row is None
            or context.phase != row[0]
            or context.origin != row[1]
            or (
                not context.late_discarded
                and context.lifecycle not in row[2]
            )
            or (context.late_discarded and context.lifecycle != "terminal")
        ):
            raise ValueError("Workspace caught diagnostics matrix is invalid")
    if not context.origin or not context.command:
        raise ValueError("Workspace G2B diagnostics metadata is invalid")
    if context.category == _WORKSPACE_OPERATION_CATEGORY and context.origin != _WORKSPACE_ORIGIN:
        raise ValueError("Workspace operation diagnostics origin is invalid")
    allowed_commands = (
        _WORKSPACE_OPERATION_COMMANDS
        if context.category == _WORKSPACE_OPERATION_CATEGORY
        else _WORKSPACE_CAUGHT_COMMANDS
    )
    if context.command not in allowed_commands:
        raise ValueError("Workspace G2B diagnostics command is invalid")
    if context.category == _WORKSPACE_OPERATION_CATEGORY:
        if context.effect_id != "-" or context.effect_kind != "-":
            raise ValueError("Workspace operation diagnostics effect is invalid")
    elif context.code == "workspace_shell_effect_failed":
        if context.effect_id == "-" or context.effect_kind not in _WORKSPACE_EFFECT_KINDS:
            raise ValueError("Workspace shell effect diagnostics effect is invalid")
        if context.operation_id != "-" or context.continuation_id != "-":
            raise ValueError("Workspace shell effect diagnostics correlation is invalid")
        if _WORKSPACE_EFFECT_COMMANDS.get(context.effect_kind) != context.command:
            raise ValueError("Workspace shell effect diagnostics command is invalid")
    elif context.effect_id != "-" or context.effect_kind != "-":
        raise ValueError("Workspace caught diagnostics effect is invalid")
    if context.category == _WORKSPACE_CAUGHT_CATEGORY:
        if context.code == "workspace_continuation_dispatch_failed":
            if not context.late_discarded and context.lifecycle == "available" and context.command != "application.exit":
                raise ValueError("Workspace continuation diagnostics command is invalid")
            if context.continuation_id == "-":
                raise ValueError("Workspace continuation diagnostics identity is invalid")
        elif context.code == "workspace_lifecycle_dispatch_failed":
            if context.continuation_id != "-":
                raise ValueError("Workspace lifecycle dispatch continuation is invalid")
        elif context.code == "workspace_lifecycle_continue_failed":
            if context.continuation_id == "-":
                raise ValueError("Workspace lifecycle continuation identity is invalid")
        elif context.code in {
            "workspace_exit_primary_continue_failed",
            "workspace_exit_return_continue_failed",
        }:
            if context.command != "application.exit" or context.continuation_id == "-":
                raise ValueError("Workspace exit continuation identity is invalid")
    required_identities = (
        context.invocation_id,
        context.workspace_id,
    )
    if any(not _is_workspace_identity(value) or value == "-" for value in required_identities):
        raise ValueError("Workspace G2B diagnostics required identity is invalid")
    optional_identities = (
        context.operation_id,
        context.continuation_id,
        context.tab_id,
        context.session_id,
        context.runtime_id,
        context.project_id,
        context.effect_id,
    )
    if any(value != "-" and not _is_workspace_identity(value) for value in optional_identities):
        raise ValueError("Workspace G2B diagnostics identity is invalid")
    for value in (
        context.category,
        context.owner,
        context.code,
        context.reason,
        context.phase,
        context.lifecycle,
        context.origin,
        context.command,
        context.effect_kind,
        *required_identities,
        *optional_identities,
    ):
        _require_sink_safe_value(value)
    optional_revisions = (
        context.tab_revision,
        context.session_revision,
        context.runtime_revision,
        context.runtime_generation,
        context.project_revision,
    )
    if any(
        value is not None and (type(value) is not int or value < 0)
        for value in optional_revisions
    ):
        raise ValueError("Workspace G2B diagnostics revision is invalid")
    if type(context.workspace_revision) is not int or context.workspace_revision < 0:
        raise ValueError("Workspace G2B workspace revision is invalid")
    if type(context.command_revision) is not int or context.command_revision < 0:
        raise ValueError("Workspace G2B command revision is invalid")
    target_values = (
        context.tab_id,
        context.tab_revision,
        context.session_id,
        context.session_revision,
        context.runtime_id,
        context.runtime_revision,
        context.runtime_generation,
        context.project_id,
        context.project_revision,
    )
    target_empty = all(value in {None, "-"} for value in target_values)
    target_complete = all(value not in {None, "-"} for value in target_values)
    if not target_empty and not target_complete:
        raise ValueError("Workspace G2B diagnostics target is partial")
    if context.category == _WORKSPACE_OPERATION_CATEGORY:
        if context.command in {"document.new", "document.open"} and not target_empty:
            raise ValueError("Workspace operation diagnostics target is invalid")
        if context.command in {"document.save", "document.save_as", "document.close"} and not target_complete:
            raise ValueError("Workspace operation diagnostics target is invalid")
        if (
            context.command == "application.exit"
            and context.owner in {"project_storage", "project_session"}
            and not target_complete
        ):
            raise ValueError("Workspace operation diagnostics target is invalid")
        if (
            context.owner == "workspace"
            and context.code in {"workspace_path_invalid", "workspace_exit_plan_invalid"}
            and not target_empty
        ):
            raise ValueError("Workspace operation diagnostics target is invalid")
    elif context.code == "workspace_active_task_terminal_failed":
        if context.command != "application.exit" or context.operation_id == "-" or not target_complete:
            raise ValueError("Workspace active-task diagnostics target is invalid")
    elif context.code == "workspace_close_teardown_retry_failed":
        if context.command != "document.close" or context.operation_id == "-" or not target_complete:
            raise ValueError("Workspace close-retry diagnostics target is invalid")
    elif context.code == "workspace_exit_teardown_retry_failed":
        if context.command != "application.exit" or context.operation_id == "-":
            raise ValueError("Workspace exit-retry diagnostics target is invalid")


def _validate_qt_theme_context(context: _QtThemeDiagnosticContext) -> None:
    if type(context) is not _QtThemeDiagnosticContext:
        raise ValueError("Qt Theme diagnostics context is invalid")
    if (
        context.category != _QT_THEME_CATEGORY
        or context.origin != _QT_THEME_ORIGIN
        or context.phase not in _QT_THEME_PHASES
        or context.sink not in _QT_THEME_SINKS
        or type(context.late_discarded) is not bool
    ):
        raise ValueError("Qt Theme diagnostics metadata is invalid")
    row = _QT_THEME_ROWS.get(context.code)
    if row is None or row[1] != context.phase:
        raise ValueError("Qt Theme diagnostics matrix is invalid")
    if row[0] == "application" and context.sink != "application":
        raise ValueError("Qt Theme application sink is invalid")
    if row[0] == "sink" and context.sink == "application":
        raise ValueError("Qt Theme private sink is invalid")
    if context.late_discarded:
        if context.lifecycle != "terminal":
            raise ValueError("Qt Theme late diagnostics lifecycle is invalid")
    elif context.lifecycle != "failed":
        raise ValueError("Qt Theme diagnostics lifecycle is invalid")
    for value in (
        context.category,
        context.code,
        context.phase,
        context.lifecycle,
        context.origin,
        context.sink,
    ):
        _require_sink_safe_value(value)


def _validate_timeline_renderer_context(
    context: _TimelineRendererDiagnosticContext,
) -> None:
    if type(context) is not _TimelineRendererDiagnosticContext:
        raise ValueError("Timeline renderer diagnostics context is invalid")
    if (
        type(context.category) is not str
        or type(context.origin) is not str
        or type(context.embedding) is not str
        or type(context.backend) is not str
        or type(context.device_state) is not str
        or type(context.lifecycle) is not str
        or context.category != _TIMELINE_RENDERER_CATEGORY
        or context.origin != _TIMELINE_RENDERER_ORIGIN
        or context.embedding != _TIMELINE_RENDERER_EMBEDDING
        or context.backend not in _TIMELINE_RENDERER_BACKENDS
        or context.device_state not in _TIMELINE_RENDERER_DEVICE_STATES
        or type(context.generation) is not int
        or context.generation < 0
        or context.lifecycle not in _TIMELINE_RENDERER_LIFECYCLES
        or type(context.failure_code) is not str
    ):
        raise ValueError("Timeline renderer diagnostics metadata is invalid")
    if context.lifecycle == "typed_failure":
        if context.failure_code not in _TIMELINE_RENDERER_FAILURE_CODES:
            raise ValueError("Timeline renderer failure code is invalid")
    elif context.failure_code != "-":
        raise ValueError("Timeline renderer non-failure code is invalid")
    for value in (
        context.category,
        context.origin,
        context.embedding,
        context.backend,
        context.device_state,
        context.lifecycle,
        context.failure_code,
    ):
        _require_sink_safe_value(value)


def _project_preview_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.preview_context
    if context is None:
        raise ValueError("Preview diagnostics observation has no context")
    if context.late_discarded:
        return _DiagnosticsProfiles(
            file=b"",
            view=None,
            copy=None,
            debug=_format_preview_debug_projection(observation),
        )
    return _DiagnosticsProfiles(
        file=_format_preview_file_projection(observation, alias),
        view=_format_preview_view_projection(observation, alias),
        copy=_format_preview_copy_projection(observation, alias),
        debug=_format_preview_debug_projection(observation),
    )


def _project_preview_playback_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.playback_context
    if context is None:
        raise ValueError("Preview playback diagnostics observation has no context")
    if context.late_discarded:
        return _DiagnosticsProfiles(
            file=b"",
            view=None,
            copy=None,
            debug=_format_preview_playback_debug_projection(observation),
        )
    return _DiagnosticsProfiles(
        file=_format_preview_playback_file_projection(observation, alias),
        view=_format_preview_playback_view_projection(observation, alias),
        copy=_format_preview_playback_copy_projection(observation, alias),
        debug=_format_preview_playback_debug_projection(observation),
    )


def _preview_alias(alias, kind: str, value: str) -> str:
    return "-" if value == "-" else alias(kind, value)


def _format_preview_header(
    observation: _CanonicalObservation,
    alias,
    *,
    include_debug_fields: bool,
) -> str:
    context = observation.preview_context
    if context is None:
        raise ValueError("Preview diagnostics observation has no context")

    def field(kind: str, value: str) -> str:
        return value if include_debug_fields else _preview_alias(alias, kind, value)

    def revision(value: int | None) -> str:
        return "-" if value is None else str(value)

    header = (
        f"preview run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_PREVIEW_SOURCE} "
        f"category={context.category} origin={context.origin} "
        f"code={context.code} phase={context.phase} lifecycle={context.lifecycle} "
        f"late_discarded={'true' if context.late_discarded else 'false'} "
        f"tab={field('tab', context.tab_id)} session={field('session', context.session_id)} "
        f"runtime={field('runtime', context.runtime_id)} "
    )
    if not include_debug_fields:
        return (
            f"{header}request={field('request', context.request_id)} "
            f"batch={field('batch', context.batch)} "
            f"subscription={field('subscription', context.subscription)}"
        )
    header += (
        f"runtime_generation={context.runtime_generation} "
        f"project={field('project', context.project_id)} "
        f"project_revision={context.project_revision} "
        f"source_context={field('source_context', context.source_context_id)} "
        f"source_context_revision={context.source_context_revision} "
        f"request={field('request', context.request_id)} "
        f"request_revision={context.request_revision} "
        f"batch={field('batch', context.batch)} "
        f"batch_revision={revision(context.batch_revision)} "
        f"subscription={field('subscription', context.subscription)}"
    )
    if observation.exception_type is not None:
        header += f" exception={observation.exception_type}"
    return header


def _format_preview_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    lines = [
        _format_preview_header(
            observation,
            alias,
            include_debug_fields=False,
        )
    ]
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _format_preview_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsPreviewViewProjection:
    context = observation.preview_context
    if context is None:
        raise ValueError("Preview diagnostics observation has no context")
    summary = (
        f"Preview admission diagnostics: code={context.code}; "
        f"phase={context.phase}; lifecycle={context.lifecycle}; "
        f"request={_preview_alias(alias, 'request', context.request_id)}; "
        f"tab={_preview_alias(alias, 'tab', context.tab_id)}"
    )
    return _DiagnosticsPreviewViewProjection(summary=_safe_product_value(summary))


def _format_preview_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.preview_context
    if context is None:
        raise ValueError("Preview diagnostics observation has no context")
    lines = [
        "Movix Preview Admission Diagnostics Summary",
        *_preview_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    return _DiagnosticsCopyPayload(
        text=_encode_profile(lines).decode("ascii").rstrip("\n"),
        categories=("preview admission", "stable error", "lifecycle"),
        owner="workspace-preview-runtime",
        path_depth="none",
    )


def _preview_copy_summary_lines(
    context: _PreviewAdmissionDiagnosticContext,
    alias,
) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Code: {_safe_product_value(context.code)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Request: {_safe_product_value(_preview_alias(alias, 'request', context.request_id))}",
        f"Tab: {_safe_product_value(_preview_alias(alias, 'tab', context.tab_id))}",
        f"Runtime: {_safe_product_value(_preview_alias(alias, 'runtime', context.runtime_id))}",
    )


def _preview_details_items(
    context: _PreviewAdmissionDiagnosticContext,
    alias,
) -> tuple[tuple[str, str], ...]:
    return (
        ("Diagnostics source", "Preview"),
        ("Code", _safe_product_value(context.code)),
        ("Phase", _safe_product_value(context.phase)),
        ("Lifecycle", _safe_product_value(context.lifecycle)),
        (
            "Request",
            _safe_product_value(_preview_alias(alias, "request", context.request_id)),
        ),
        ("Tab", _safe_product_value(_preview_alias(alias, "tab", context.tab_id))),
    )


def _format_preview_debug_projection(observation: _CanonicalObservation) -> bytes:
    lines = [
        _format_preview_header(
            observation,
            _full_media_value,
            include_debug_fields=True,
        )
    ]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"preview-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"preview-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _project_export_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.export_context
    if context is None:
        raise ValueError("Export diagnostics observation has no context")
    if context.late_discarded:
        return _DiagnosticsProfiles(
            file=b"",
            view=None,
            copy=None,
            debug=_format_export_debug_projection(observation),
        )
    return _DiagnosticsProfiles(
        file=_format_export_file_projection(observation, alias),
        view=_format_export_view_projection(observation, alias),
        copy=_format_export_copy_projection(observation, alias),
        debug=_format_export_debug_projection(observation),
    )


def _project_export_backend_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.export_backend_context
    if context is None:
        raise ValueError("Export backend diagnostics observation has no context")
    if context.late_discarded:
        return _DiagnosticsProfiles(
            file=b"",
            view=None,
            copy=None,
            debug=_format_export_backend_debug_projection(observation),
        )
    return _DiagnosticsProfiles(
        file=_format_export_backend_file_projection(observation, alias),
        view=_format_export_backend_view_projection(observation, alias),
        copy=_format_export_backend_copy_projection(observation, alias),
        debug=_format_export_backend_debug_projection(observation),
    )


def _project_timeline_renderer_observation(
    observation: _CanonicalObservation,
) -> _DiagnosticsProfiles:
    if observation.timeline_context is None:
        raise ValueError(
            "Timeline renderer diagnostics observation has no context"
        )
    projection = _format_timeline_renderer_projection(observation)
    return _DiagnosticsProfiles(
        file=projection,
        view=None,
        copy=None,
        debug=projection,
    )


def _format_timeline_renderer_projection(
    observation: _CanonicalObservation,
) -> bytes:
    context = observation.timeline_context
    if context is None:
        raise ValueError(
            "Timeline renderer diagnostics observation has no context"
        )
    header = (
        f"timeline-renderer run={observation.run_id} "
        f"ordinal={observation.ordinal} time={observation.timestamp} "
        f"source={_TIMELINE_RENDERER_SOURCE} "
        f"category={context.category} origin={context.origin} "
        f"embedding={context.embedding} backend={context.backend} "
        f"device_state={context.device_state} generation={context.generation} "
        f"lifecycle={context.lifecycle} failure_code={context.failure_code}"
    )
    return _encode_profile([header])


def _project_qt_theme_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.theme_context
    if context is None:
        raise ValueError("Qt Theme diagnostics observation has no context")
    if context.late_discarded:
        return _DiagnosticsProfiles(
            file=b"",
            view=None,
            copy=None,
            debug=_format_qt_theme_debug_projection(observation),
        )
    return _DiagnosticsProfiles(
        file=_format_qt_theme_file_projection(observation, alias),
        view=_format_qt_theme_view_projection(observation, alias),
        copy=_format_qt_theme_copy_projection(observation, alias),
        debug=_format_qt_theme_debug_projection(observation),
    )


def _qt_theme_alias(alias, value: str) -> str:
    return alias("sink", value)


def _format_qt_theme_header(
    observation: _CanonicalObservation,
    alias,
    *,
    include_debug_fields: bool,
) -> str:
    context = observation.theme_context
    if context is None:
        raise ValueError("Qt Theme diagnostics observation has no context")
    sink = context.sink if include_debug_fields else _qt_theme_alias(alias, context.sink)
    header = (
        f"qt-theme run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_QT_THEME_SOURCE} "
        f"category={context.category} origin={context.origin} sink={sink} "
        f"code={context.code} phase={context.phase} lifecycle={context.lifecycle} "
        f"late_discarded={'true' if context.late_discarded else 'false'}"
    )
    if include_debug_fields and observation.exception_type is not None:
        header += f" exception={observation.exception_type}"
    return header


def _format_qt_theme_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    lines = [_format_qt_theme_header(observation, alias, include_debug_fields=False)]
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _format_qt_theme_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsQtThemeViewProjection:
    context = observation.theme_context
    if context is None:
        raise ValueError("Qt Theme diagnostics observation has no context")
    summary = (
        f"Qt theme diagnostics: code={context.code}; phase={context.phase}; "
        f"lifecycle={context.lifecycle}; sink={_qt_theme_alias(alias, context.sink)}"
    )
    return _DiagnosticsQtThemeViewProjection(summary=_safe_product_value(summary))


def _qt_theme_copy_summary_lines(
    context: _QtThemeDiagnosticContext,
    alias,
) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Code: {_safe_product_value(context.code)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Sink: {_safe_product_value(_qt_theme_alias(alias, context.sink))}",
    )


def _format_qt_theme_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.theme_context
    if context is None:
        raise ValueError("Qt Theme diagnostics observation has no context")
    lines = [
        "Movix Qt Theme Diagnostics Summary",
        *_qt_theme_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    return _DiagnosticsCopyPayload(
        text=_encode_profile(lines).decode("ascii").rstrip("\n"),
        categories=("qt theme", "stable error", "lifecycle"),
        owner="qt-semantic-theme",
        path_depth="none",
    )


def _qt_theme_details_items(
    context: _QtThemeDiagnosticContext,
    alias,
) -> tuple[tuple[str, str], ...]:
    return (
        ("Diagnostics source", "Qt Theme"),
        ("Code", _safe_product_value(context.code)),
        ("Phase", _safe_product_value(context.phase)),
        ("Lifecycle", _safe_product_value(context.lifecycle)),
        ("Sink", _safe_product_value(_qt_theme_alias(alias, context.sink))),
    )


def _format_qt_theme_debug_projection(observation: _CanonicalObservation) -> bytes:
    lines = [_format_qt_theme_header(observation, _full_media_value, include_debug_fields=True)]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"qt-theme-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"qt-theme-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _export_alias(alias, kind: str, value: str) -> str:
    return "-" if value == "-" else alias(kind, value)


def _format_export_header(
    observation: _CanonicalObservation,
    alias,
    *,
    include_debug_fields: bool,
) -> str:
    context = observation.export_context
    if context is None:
        raise ValueError("Export diagnostics observation has no context")

    def field(kind: str, value: str) -> str:
        return value if include_debug_fields else _export_alias(alias, kind, value)

    def revision(value: int | None) -> str:
        return "-" if value is None else str(value)

    header = (
        f"export run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_EXPORT_SOURCE} "
        f"category={context.category} origin={context.origin} "
        f"code={context.code} phase={context.phase} lifecycle={context.lifecycle} "
        f"late_discarded={'true' if context.late_discarded else 'false'} "
        f"tab={field('tab', context.tab_id)} session={field('session', context.session_id)} "
        f"runtime={field('runtime', context.runtime_id)} "
    )
    if not include_debug_fields:
        return (
            f"{header}request={field('request', context.request_id)} "
            f"batch={field('batch', context.batch)} "
            f"subscription={field('subscription', context.subscription)} "
            f"job={field('job', context.job)}"
        )
    header += (
        f"runtime_generation={context.runtime_generation} "
        f"project={field('project', context.project_id)} "
        f"project_revision={context.project_revision} "
        f"source_context={field('source_context', context.source_context_id)} "
        f"source_context_revision={context.source_context_revision} "
        f"request={field('request', context.request_id)} "
        f"request_revision={context.request_revision} "
        f"batch={field('batch', context.batch)} "
        f"batch_revision={revision(context.batch_revision)} "
        f"subscription={field('subscription', context.subscription)} "
        f"job={field('job', context.job)}"
    )
    if include_debug_fields and observation.exception_type is not None:
        header += f" exception={observation.exception_type}"
    return header


def _format_export_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    lines = [
        _format_export_header(
            observation,
            alias,
            include_debug_fields=False,
        )
    ]
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _format_export_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsExportViewProjection:
    context = observation.export_context
    if context is None:
        raise ValueError("Export diagnostics observation has no context")
    summary = (
        f"Export admission diagnostics: code={context.code}; "
        f"phase={context.phase}; lifecycle={context.lifecycle}; "
        f"request={_export_alias(alias, 'request', context.request_id)}; "
        f"tab={_export_alias(alias, 'tab', context.tab_id)}"
    )
    return _DiagnosticsExportViewProjection(summary=_safe_product_value(summary))


def _format_export_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.export_context
    if context is None:
        raise ValueError("Export diagnostics observation has no context")
    lines = [
        "Movix Export Admission Diagnostics Summary",
        *_export_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    return _DiagnosticsCopyPayload(
        text=_encode_profile(lines).decode("ascii").rstrip("\n"),
        categories=("export admission", "stable error", "lifecycle"),
        owner="workspace-export-runtime",
        path_depth="none",
    )


def _export_copy_summary_lines(
    context: _ExportAdmissionDiagnosticContext,
    alias,
) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Code: {_safe_product_value(context.code)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Request: {_safe_product_value(_export_alias(alias, 'request', context.request_id))}",
        f"Tab: {_safe_product_value(_export_alias(alias, 'tab', context.tab_id))}",
        f"Runtime: {_safe_product_value(_export_alias(alias, 'runtime', context.runtime_id))}",
    )


def _export_details_items(
    context: _ExportAdmissionDiagnosticContext,
    alias,
) -> tuple[tuple[str, str], ...]:
    return (
        ("Diagnostics source", "Export"),
        ("Code", _safe_product_value(context.code)),
        ("Phase", _safe_product_value(context.phase)),
        ("Lifecycle", _safe_product_value(context.lifecycle)),
        (
            "Request",
            _safe_product_value(_export_alias(alias, "request", context.request_id)),
        ),
        ("Tab", _safe_product_value(_export_alias(alias, "tab", context.tab_id))),
    )


def _format_export_debug_projection(observation: _CanonicalObservation) -> bytes:
    lines = [
        _format_export_header(
            observation,
            _full_media_value,
            include_debug_fields=True,
        )
    ]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"export-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"export-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _format_export_backend_header(
    observation: _CanonicalObservation,
    alias,
    *,
    include_debug_fields: bool,
) -> str:
    context = observation.export_backend_context
    if context is None:
        raise ValueError("Export backend diagnostics observation has no context")

    def field(kind: str, value: str) -> str:
        return value if include_debug_fields else _export_alias(alias, kind, value)

    header = (
        f"export-backend run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_EXPORT_SOURCE} "
        f"category={context.category} origin={context.origin} "
        f"code={context.code} phase={context.phase} lifecycle={context.lifecycle} "
        f"late_discarded={'true' if context.late_discarded else 'false'} "
        f"tab={field('tab', context.tab_id)} session={field('session', context.session_id)} "
        f"runtime={field('runtime', context.runtime_id)} "
    )
    if not include_debug_fields:
        return (
            f"{header}request={field('request', context.request_id)} "
            f"job={field('job', context.job)} lease={field('lease', context.lease)}"
        )
    header += (
        f"runtime_generation={context.runtime_generation} "
        f"project={field('project', context.project_id)} "
        f"project_revision={context.project_revision} "
        f"source_context={field('source_context', context.source_context_id)} "
        f"source_context_revision={context.source_context_revision} "
        f"request={field('request', context.request_id)} "
        f"request_revision={context.request_revision} "
        f"job={field('job', context.job)} lease={field('lease', context.lease)}"
    )
    if observation.exception_type is not None:
        header += f" exception={observation.exception_type}"
    return header


def _format_export_backend_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    lines = [
        _format_export_backend_header(
            observation,
            alias,
            include_debug_fields=False,
        )
    ]
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _format_export_backend_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsExportViewProjection:
    context = observation.export_backend_context
    if context is None:
        raise ValueError("Export backend diagnostics observation has no context")
    summary = (
        f"Export backend diagnostics: code={context.code}; "
        f"phase={context.phase}; lifecycle={context.lifecycle}; "
        f"request={_export_alias(alias, 'request', context.request_id)}; "
        f"job={_export_alias(alias, 'job', context.job)}; "
        f"lease={_export_alias(alias, 'lease', context.lease)}"
    )
    return _DiagnosticsExportViewProjection(summary=_safe_product_value(summary))


def _format_export_backend_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.export_backend_context
    if context is None:
        raise ValueError("Export backend diagnostics observation has no context")
    lines = [
        "Movix Export Backend Diagnostics Summary",
        *_export_backend_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    return _DiagnosticsCopyPayload(
        text=_encode_profile(lines).decode("ascii").rstrip("\n"),
        categories=("export backend", "stable error", "lifecycle"),
        owner="workspace-export-runtime",
        path_depth="none",
    )


def _export_backend_copy_summary_lines(
    context: _ExportBackendDiagnosticContext,
    alias,
) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Code: {_safe_product_value(context.code)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Request: {_safe_product_value(_export_alias(alias, 'request', context.request_id))}",
        f"Job: {_safe_product_value(_export_alias(alias, 'job', context.job))}",
        f"Lease: {_safe_product_value(_export_alias(alias, 'lease', context.lease))}",
        f"Tab: {_safe_product_value(_export_alias(alias, 'tab', context.tab_id))}",
        f"Runtime: {_safe_product_value(_export_alias(alias, 'runtime', context.runtime_id))}",
    )


def _export_backend_details_items(
    context: _ExportBackendDiagnosticContext,
    alias,
) -> tuple[tuple[str, str], ...]:
    return (
        ("Diagnostics source", "Export backend"),
        ("Code", _safe_product_value(context.code)),
        ("Phase", _safe_product_value(context.phase)),
        ("Lifecycle", _safe_product_value(context.lifecycle)),
        (
            "Request",
            _safe_product_value(_export_alias(alias, "request", context.request_id)),
        ),
        ("Job", _safe_product_value(_export_alias(alias, "job", context.job))),
        ("Lease", _safe_product_value(_export_alias(alias, "lease", context.lease))),
    )


def _format_export_backend_debug_projection(
    observation: _CanonicalObservation,
) -> bytes:
    lines = [
        _format_export_backend_header(
            observation,
            _full_media_value,
            include_debug_fields=True,
        )
    ]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"export-backend-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"export-backend-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _preview_playback_alias(alias, kind: str, value: str) -> str:
    return "-" if value == "-" else alias(kind, value)


def _format_preview_playback_header(
    observation: _CanonicalObservation,
    alias,
    *,
    include_debug_fields: bool,
) -> str:
    context = observation.playback_context
    if context is None:
        raise ValueError("Preview playback diagnostics observation has no context")

    def field(kind: str, value: str) -> str:
        return value if include_debug_fields else _preview_playback_alias(alias, kind, value)

    header = (
        f"preview run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_PREVIEW_PLAYBACK_SOURCE} "
        f"category={context.category} origin={context.origin} "
        f"kind={context.kind} code={context.code} phase={context.phase} "
        f"lifecycle={context.lifecycle} "
        f"late_discarded={'true' if context.late_discarded else 'false'} "
        f"tab={field('tab', context.tab_id)} "
        f"session={field('session', context.session_id)} "
        f"runtime={field('runtime', context.runtime_id)} "
        f"runtime_generation={context.runtime_generation} "
        f"project={field('project', context.project_id)} "
        f"project_revision={context.project_revision} "
        f"source_context={field('source_context', context.source_context_id)} "
        f"source_context_revision={context.source_context_revision} "
        f"request={field('request', context.request_id)} "
        f"request_revision={context.request_revision} "
        f"generation={context.generation} device_epoch={context.device_epoch} "
        f"request_identity={field('request_identity', context.request_identity)}"
    )
    if not include_debug_fields:
        header = (
            f"preview run={observation.run_id} ordinal={observation.ordinal} "
            f"time={observation.timestamp} source={_PREVIEW_PLAYBACK_SOURCE} "
            f"category={context.category} origin={context.origin} "
            f"code={context.code} phase={context.phase} "
            f"lifecycle={context.lifecycle} "
            f"late_discarded={'true' if context.late_discarded else 'false'} "
            f"tab={field('tab', context.tab_id)} "
            f"session={field('session', context.session_id)} "
            f"runtime={field('runtime', context.runtime_id)} "
            f"project={field('project', context.project_id)} "
            f"source_context={field('source_context', context.source_context_id)} "
            f"request={field('request', context.request_id)} "
            f"request_identity={field('request_identity', context.request_identity)}"
        )
    if include_debug_fields and observation.exception_type is not None:
        header += f" exception={observation.exception_type}"
    return header


def _format_preview_playback_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    lines = [
        _format_preview_playback_header(
            observation,
            alias,
            include_debug_fields=False,
        )
    ]
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _format_preview_playback_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsPreviewViewProjection:
    context = observation.playback_context
    if context is None:
        raise ValueError("Preview playback diagnostics observation has no context")
    summary = (
        f"Preview playback diagnostics: code={context.code}; "
        f"phase={context.phase}; lifecycle={context.lifecycle}; "
        f"request={_preview_playback_alias(alias, 'request', context.request_id)}; "
        f"tab={_preview_playback_alias(alias, 'tab', context.tab_id)}"
    )
    return _DiagnosticsPreviewViewProjection(summary=_safe_product_value(summary))


def _preview_playback_copy_summary_lines(
    context: _PreviewPlaybackDiagnosticContext,
    alias,
) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Code: {_safe_product_value(context.code)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Request: {_safe_product_value(_preview_playback_alias(alias, 'request', context.request_id))}",
        f"Tab: {_safe_product_value(_preview_playback_alias(alias, 'tab', context.tab_id))}",
        f"Runtime: {_safe_product_value(_preview_playback_alias(alias, 'runtime', context.runtime_id))}",
    )


def _format_preview_playback_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.playback_context
    if context is None:
        raise ValueError("Preview playback diagnostics observation has no context")
    lines = [
        "Movix Preview Playback Diagnostics Summary",
        *_preview_playback_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    return _DiagnosticsCopyPayload(
        text=_encode_profile(lines).decode("ascii").rstrip("\n"),
        categories=("preview playback", "stable error", "lifecycle"),
        owner="workspace-preview-runtime",
        path_depth="none",
    )


def _preview_playback_details_items(
    context: _PreviewPlaybackDiagnosticContext,
    alias,
) -> tuple[tuple[str, str], ...]:
    return (
        ("Diagnostics source", "Preview playback"),
        ("Code", _safe_product_value(context.code)),
        ("Phase", _safe_product_value(context.phase)),
        ("Lifecycle", _safe_product_value(context.lifecycle)),
        (
            "Request",
            _safe_product_value(_preview_playback_alias(alias, "request", context.request_id)),
        ),
        ("Tab", _safe_product_value(_preview_playback_alias(alias, "tab", context.tab_id))),
    )


def _format_preview_playback_debug_projection(
    observation: _CanonicalObservation,
) -> bytes:
    lines = [
        _format_preview_playback_header(
            observation,
            _full_media_value,
            include_debug_fields=True,
        )
    ]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"playback-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"playback-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _project_workspace_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.workspace_context
    if context is None:
        raise ValueError("Workspace diagnostics observation has no context")
    if isinstance(context, _WorkspaceOperationDiagnosticContext):
        if context.late_discarded:
            return _DiagnosticsProfiles(
                file=b"",
                view=None,
                copy=None,
                debug=_format_workspace_g2b_debug_projection(observation),
            )
        return _DiagnosticsProfiles(
            file=_format_workspace_g2b_file_projection(observation, alias),
            view=_format_workspace_g2b_view_projection(observation, alias),
            copy=_format_workspace_g2b_copy_projection(observation, alias),
            debug=_format_workspace_g2b_debug_projection(observation),
        )
    return _DiagnosticsProfiles(
        file=_format_workspace_file_projection(observation, alias),
        view=_format_workspace_view_projection(observation, alias),
        copy=_format_workspace_copy_projection(observation, alias),
        debug=_format_workspace_debug_projection(observation),
    )


def _g2b_workspace_alias(alias, kind: str, value: str) -> str:
    return "-" if value == "-" else alias(kind, value)


def _format_workspace_g2b_header(
    observation: _CanonicalObservation,
    alias,
    *,
    include_debug_fields: bool,
) -> str:
    context = observation.workspace_context
    if not isinstance(context, _WorkspaceOperationDiagnosticContext):
        raise ValueError("Workspace G2B diagnostics observation has no context")

    def field(kind: str, value: str) -> str:
        return value if include_debug_fields else _g2b_workspace_alias(alias, kind, value)

    def revision(value: int | None) -> str:
        return "-" if value is None else str(value)

    values = (
        f"workspace run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_WORKSPACE_SOURCE} "
        f"category={context.category} "
    )
    if context.category == _WORKSPACE_OPERATION_CATEGORY:
        values += f"owner={context.owner} "
    values += (
        f"code={context.code} phase={context.phase} lifecycle={context.lifecycle} "
        f"late_discarded={'true' if context.late_discarded else 'false'} "
        f"origin={context.origin} invocation={field('invocation', context.invocation_id)} "
        f"operation={field('operation', context.operation_id)} workspace={field('workspace', context.workspace_id)} "
    )
    if not include_debug_fields:
        values += (
            f"command={context.command} continuation={field('continuation', context.continuation_id)} "
            f"tab={field('tab', context.tab_id)} session={field('session', context.session_id)} "
            f"runtime={field('runtime', context.runtime_id)} project={field('project', context.project_id)}"
        )
        return values
    values += (
        f"workspace_revision={context.workspace_revision} command={context.command} "
        f"continuation={field('continuation', context.continuation_id)} "
    )
    if context.category == _WORKSPACE_OPERATION_CATEGORY:
        values += f"reason={context.reason} "
    if context.category == _WORKSPACE_CAUGHT_CATEGORY:
        values += (
            f"effect={field('effect', context.effect_id)} effect_kind={field('effect_kind', context.effect_kind)} "
        )
    values += (
        f"tab={field('tab', context.tab_id)} tab_revision={revision(context.tab_revision)} "
        f"session={field('session', context.session_id)} session_revision={revision(context.session_revision)} "
        f"runtime={field('runtime', context.runtime_id)} runtime_revision={revision(context.runtime_revision)} "
        f"runtime_generation={revision(context.runtime_generation)} "
        f"project={field('project', context.project_id)} project_revision={revision(context.project_revision)} "
        f"command_revision={context.command_revision}"
    )
    if context.category == _WORKSPACE_CAUGHT_CATEGORY:
        values += f" exception={observation.exception_type}"
    return values


def _format_workspace_g2b_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    context = observation.workspace_context
    if not isinstance(context, _WorkspaceOperationDiagnosticContext):
        raise ValueError("Workspace G2B diagnostics observation has no context")
    lines = [
        _format_workspace_g2b_header(
            observation,
            lambda kind, value: _g2b_workspace_alias(alias, kind, value),
            include_debug_fields=False,
        )
    ]
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _format_workspace_g2b_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsWorkspaceViewProjection:
    context = observation.workspace_context
    if not isinstance(context, _WorkspaceOperationDiagnosticContext):
        raise ValueError("Workspace G2B diagnostics observation has no context")
    summary = (
        f"Workspace diagnostics: code={context.code}; phase={context.phase}; "
        f"lifecycle={context.lifecycle}; "
        f"operation={_g2b_workspace_alias(alias, 'operation', context.operation_id)}; "
        f"tab={_g2b_workspace_alias(alias, 'tab', context.tab_id)}"
    )
    return _DiagnosticsWorkspaceViewProjection(summary=_safe_product_value(summary))


def _format_workspace_g2b_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.workspace_context
    if not isinstance(context, _WorkspaceOperationDiagnosticContext):
        raise ValueError("Workspace G2B diagnostics observation has no context")
    lines = [
        "Movix Workspace Diagnostics Summary",
        *_workspace_g2b_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    return _DiagnosticsCopyPayload(
        text=_encode_profile(lines).decode("ascii").rstrip("\n"),
        categories=("workspace diagnostics", "stable error", "lifecycle"),
        owner="workspace-command-router",
        path_depth="none",
    )


def _workspace_g2b_copy_summary_lines(
    context: _WorkspaceOperationDiagnosticContext,
    alias,
) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Code: {_safe_product_value(context.code)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Operation: {_safe_product_value(_g2b_workspace_alias(alias, 'operation', context.operation_id))}",
        f"Workspace: {_safe_product_value(_g2b_workspace_alias(alias, 'workspace', context.workspace_id))}",
        f"Tab: {_safe_product_value(_g2b_workspace_alias(alias, 'tab', context.tab_id))}",
    )


def _workspace_g2b_details_items(
    context: _WorkspaceOperationDiagnosticContext,
    alias,
) -> tuple[tuple[str, str], ...]:
    return (
        ("Diagnostics source", "Workspace"),
        ("Code", _safe_product_value(context.code)),
        ("Phase", _safe_product_value(context.phase)),
        ("Lifecycle", _safe_product_value(context.lifecycle)),
        (
            "Operation",
            _safe_product_value(_g2b_workspace_alias(alias, "operation", context.operation_id)),
        ),
        (
            "Tab",
            _safe_product_value(_g2b_workspace_alias(alias, "tab", context.tab_id)),
        ),
    )


def _format_workspace_g2b_debug_projection(observation: _CanonicalObservation) -> bytes:
    lines = [
        _format_workspace_g2b_header(
            observation,
            _full_media_value,
            include_debug_fields=True,
        )
    ]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"workspace-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"workspace-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    lines.extend(f"truncated={truncation}" for truncation in observation.truncations)
    return _encode_profile(lines)


def _default_workspace_alias(kind: str, _value: str | None) -> str:
    return f"{kind.title()}-01"


def _format_workspace_header(
    observation: _CanonicalObservation,
    alias,
    *,
    include_debug_fields: bool,
) -> str:
    context = observation.workspace_context
    if context is None:
        raise ValueError("Workspace diagnostics observation has no context")
    header = (
        f"workspace run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_WORKSPACE_SOURCE} "
        f"category={context.category} code={context.code} phase={context.phase} "
        f"lifecycle={context.lifecycle} origin={context.origin} "
        f"operation={alias('operation', context.operation_id)} "
        f"workspace={alias('workspace', context.workspace_id)} "
    )
    if not include_debug_fields:
        return (
            f"{header}command={context.command} "
            f"tab={alias('tab', context.tab_id)} "
            f"session={alias('session', context.session_id)} "
            f"runtime={alias('runtime', context.runtime_id)} "
            f"project={alias('project', context.project_id)}"
        )
    return (
        f"{header}workspace_revision={context.workspace_revision} "
        f"command={context.command} tab={context.tab_id} "
        f"session={context.session_id} runtime={context.runtime_id} "
        f"runtime_generation={context.runtime_generation} "
        f"project={context.project_id} project_revision={context.project_revision} "
        f"command_revision={context.command_revision} "
        f"exception={observation.exception_type}"
    )


def _format_workspace_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    lines = [
        _format_workspace_header(
            observation,
            alias,
            include_debug_fields=False,
        )
    ]
    for truncation in observation.truncations:
        lines.append(f"truncated={truncation}")
    return _encode_profile(lines)


def _format_workspace_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsWorkspaceViewProjection:
    context = observation.workspace_context
    if context is None:
        raise ValueError("Workspace diagnostics observation has no context")
    summary = (
        f"Workspace diagnostics: code={context.code}; phase={context.phase}; "
        f"lifecycle={context.lifecycle}; "
        f"operation={alias('operation', context.operation_id)}; "
        f"tab={alias('tab', context.tab_id)}"
    )
    return _DiagnosticsWorkspaceViewProjection(summary=_safe_product_value(summary))


def _format_workspace_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.workspace_context
    if context is None:
        raise ValueError("Workspace diagnostics observation has no context")
    lines = [
        "Movix Workspace Diagnostics Summary",
        *_workspace_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    text = _encode_profile(lines).decode("ascii").rstrip("\n")
    return _DiagnosticsCopyPayload(
        text=text,
        categories=("workspace diagnostics", "stable error", "lifecycle"),
        owner="workspace-command-router",
        path_depth="none",
    )


def _workspace_copy_summary_lines(
    context: _WorkspaceDiagnosticContext,
    alias,
) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Code: {_safe_product_value(context.code)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Operation: {_safe_product_value(alias('operation', context.operation_id))}",
        f"Workspace: {_safe_product_value(alias('workspace', context.workspace_id))}",
        f"Tab: {_safe_product_value(alias('tab', context.tab_id))}",
        f"Session: {_safe_product_value(alias('session', context.session_id))}",
        f"Runtime: {_safe_product_value(alias('runtime', context.runtime_id))}",
        f"Project: {_safe_product_value(alias('project', context.project_id))}",
    )


def _workspace_details_items(
    context: _WorkspaceDiagnosticContext,
    alias,
) -> tuple[tuple[str, str], ...]:
    return (
        ("Diagnostics source", "Workspace"),
        ("Code", _safe_product_value(context.code)),
        ("Phase", _safe_product_value(context.phase)),
        ("Lifecycle", _safe_product_value(context.lifecycle)),
        ("Operation", _safe_product_value(alias("operation", context.operation_id))),
        ("Tab", _safe_product_value(alias("tab", context.tab_id))),
    )


def _format_workspace_debug_projection(observation: _CanonicalObservation) -> bytes:
    lines = [
        _format_workspace_header(
            observation,
            _full_media_value,
            include_debug_fields=True,
        )
    ]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"workspace-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"workspace-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    for truncation in observation.truncations:
        lines.append(f"truncated={truncation}")
    return _encode_profile(lines)


def _project_media_import_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.media_import_context
    if context is None:
        raise ValueError("media import diagnostics observation has no context")
    if context.late_discarded:
        return _DiagnosticsProfiles(
            file=b"",
            view=None,
            copy=None,
            debug=_format_media_import_debug_projection(observation),
        )
    file_lines = [_format_media_import_header(observation, alias)]
    file_lines.extend(
        f"truncated={truncation}" for truncation in observation.truncations
    )
    summary = (
        f"Media import diagnostics: code={context.code}; "
        f"phase={context.phase}; "
        f"lifecycle={context.lifecycle}; reason={context.reason}; "
        f"late_discarded={str(context.late_discarded).lower()}; "
        f"review={alias('review', context.review_id)}"
    )
    return _DiagnosticsProfiles(
        file=_encode_profile(file_lines),
        view=_DiagnosticsMediaViewProjection(
            summary=_safe_product_value(summary)
        ),
        copy=None,
        debug=_format_media_import_debug_projection(observation),
    )


def _format_media_import_header(
    observation: _CanonicalObservation,
    alias,
) -> str:
    context = observation.media_import_context
    if context is None:
        raise ValueError("media import diagnostics observation has no context")
    asset = (
        "-"
        if context.asset_id is None
        else alias("asset", context.asset_id)
    )
    stream = (
        "-"
        if context.container_stream_index is None
        else str(context.container_stream_index)
    )
    return (
        f"media-import run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_MEDIA_IMPORT_SOURCE} "
        f"category={context.category} phase={context.phase} "
        f"lifecycle={context.lifecycle} "
        f"late_discarded={str(context.late_discarded).lower()} "
        f"origin={context.origin} review={alias('review', context.review_id)} "
        f"item={alias('item', context.item_id)} asset={asset} "
        f"code={context.code} reason={context.reason} stream={stream}"
    )


def _format_media_import_debug_projection(
    observation: _CanonicalObservation,
) -> bytes:
    context = observation.media_import_context
    if context is None:
        raise ValueError("media import diagnostics observation has no context")
    lines = [
        _format_media_import_header(observation, _full_media_value)
    ]
    if context.media_path is not None:
        lines.append(f"media-import-source file={context.media_path}")
    for index, node in enumerate(observation.exception_chain, start=1):
        message = "-" if node.message is None else node.message
        lines.append(
            f"media-import-chain index={index} relation={node.relation} "
            f"exception={node.exception_type} message={message}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"media-import-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    lines.extend(
        f"truncated={truncation}" for truncation in observation.truncations
    )
    return _encode_profile(lines)


def _project_media_drop_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.media_drop_context
    if context is None:
        raise ValueError("media drop diagnostics observation has no context")
    if context.late_discarded:
        return _DiagnosticsProfiles(
            file=b"",
            view=None,
            copy=None,
            debug=_format_media_drop_debug_projection(observation),
        )
    file_lines = [_format_media_drop_header(observation, alias)]
    file_lines.extend(
        f"truncated={truncation}" for truncation in observation.truncations
    )
    summary = (
        f"Media drop diagnostics: code={context.code}; "
        f"phase={context.phase}; lifecycle={context.lifecycle}; "
        f"reason={context.reason}; "
        f"late_discarded={str(context.late_discarded).lower()}; "
        f"gesture={alias('gesture', context.gesture_id)}"
    )
    return _DiagnosticsProfiles(
        file=_encode_profile(file_lines),
        view=_DiagnosticsMediaViewProjection(summary=_safe_product_value(summary)),
        copy=None,
        debug=_format_media_drop_debug_projection(observation),
    )


def _media_drop_at_text(context: _MediaDropDiagnosticContext) -> str:
    if context.at_value is None:
        return "-"
    return f"{context.at_value}/{context.at_timescale}"


def _media_drop_window_text(context: _MediaDropDiagnosticContext) -> str:
    if context.window_width is None:
        return "-"
    return f"{context.window_width}x{context.window_height}"


def _media_drop_scale_text(context: _MediaDropDiagnosticContext) -> str:
    if context.scale_percent is None:
        return "-"
    return str(context.scale_percent)


def _format_media_drop_header(
    observation: _CanonicalObservation,
    alias,
) -> str:
    context = observation.media_drop_context
    if context is None:
        raise ValueError("media drop diagnostics observation has no context")
    asset = "-" if context.asset_id is None else alias("asset", context.asset_id)
    track = "-" if context.track_id is None else alias("track", context.track_id)
    return (
        f"media-drop run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source={_MEDIA_DROP_SOURCE} "
        f"category={context.category} phase={context.phase} "
        f"lifecycle={context.lifecycle} "
        f"late_discarded={str(context.late_discarded).lower()} "
        f"origin={context.origin} gesture={alias('gesture', context.gesture_id)} "
        f"asset={asset} code={context.code} reason={context.reason} "
        f"track={track} at={_media_drop_at_text(context)} "
        f"window={_media_drop_window_text(context)} "
        f"scale={_media_drop_scale_text(context)}"
    )


def _format_media_drop_debug_projection(
    observation: _CanonicalObservation,
) -> bytes:
    lines = [_format_media_drop_header(observation, _full_media_value)]
    lines.extend(
        f"truncated={truncation}" for truncation in observation.truncations
    )
    return _encode_profile(lines)


def _project_media_observation(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsProfiles:
    context = observation.media_context
    if context is None:
        raise ValueError("media diagnostics observation has no context")
    return _DiagnosticsProfiles(
        file=_format_media_file_projection(observation, alias),
        view=_format_media_view_projection(observation, alias),
        copy=_format_media_copy_projection(observation, alias),
        debug=_format_media_debug_projection(observation),
    )


def _default_media_alias(kind: str, value: str | None) -> str:
    if value is None:
        return "-"
    return f"{kind.title()}-01"


def _format_media_header(
    observation: _CanonicalObservation,
    alias,
) -> str:
    context = observation.media_context
    if context is None:
        raise ValueError("media diagnostics observation has no context")

    def value_or_dash(value: object) -> str:
        return "-" if value is None else str(value)

    return (
        f"media run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source=media "
        f"category={context.category} phase={context.phase} "
        f"lifecycle={context.lifecycle} late_discarded={str(context.late_discarded).lower()} "
        f"origin={context.origin} "
        f"work={alias('work', context.work_correlation)} "
        f"subscription={alias('subscription', context.subscription_correlation)} "
        f"batch={alias('batch', context.batch_correlation)} "
        f"revision={value_or_dash(context.revision)} "
        f"evidence={alias('evidence', context.evidence_id)} "
        f"tab={alias('tab', context.tab_id)} session={alias('session', context.session_id)} "
        f"runtime={alias('runtime', context.runtime_id)} "
        f"runtime_generation={value_or_dash(context.runtime_generation)} "
        f"project={alias('project', context.project_id)} "
        f"project_revision={value_or_dash(context.project_revision)} "
        f"source_context={alias('source', context.source_context_id)} "
        f"source_context_revision={value_or_dash(context.source_context_revision)} "
        f"exception={observation.exception_type}"
    )


def _format_media_file_projection(
    observation: _CanonicalObservation,
    alias,
) -> bytes:
    lines = [_format_media_header(observation, alias)]
    for truncation in observation.truncations:
        lines.append(f"truncated={truncation}")
    return _encode_profile(lines)


def _format_media_view_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsMediaViewProjection:
    context = observation.media_context
    if context is None:
        raise ValueError("media diagnostics observation has no context")
    summary = (
        f"Media diagnostics: category={context.category}; phase={context.phase}; "
        f"lifecycle={context.lifecycle}; "
        f"late_discarded={str(context.late_discarded).lower()}; "
        f"work={alias('work', context.work_correlation)}; "
        f"subscription={alias('subscription', context.subscription_correlation)}; "
        f"batch={alias('batch', context.batch_correlation)}"
    )
    return _DiagnosticsMediaViewProjection(summary=_safe_product_value(summary))


def _format_media_copy_projection(
    observation: _CanonicalObservation,
    alias,
) -> _DiagnosticsCopyPayload:
    context = observation.media_context
    if context is None:
        raise ValueError("media diagnostics observation has no context")
    lines = [
        "Movix Media Diagnostics Summary",
        *_media_copy_summary_lines(context, alias),
        "Path depth: none; exception messages, traceback, args and notes: none.",
    ]
    text = _encode_profile(lines).decode("ascii").rstrip("\n")
    return _DiagnosticsCopyPayload(
        text=text,
        categories=("media diagnostics", "stable error", "lifecycle"),
        owner="media-observation-owner",
        path_depth="none",
    )


def _media_copy_summary_lines(context: _MediaDiagnosticContext, alias) -> tuple[str, ...]:
    return (
        f"Category: {_safe_product_value(context.category)}",
        f"Phase: {_safe_product_value(context.phase)}",
        f"Lifecycle: {_safe_product_value(context.lifecycle)}",
        f"Late discarded: {_safe_product_value(str(context.late_discarded).lower())}",
        f"Work: {_safe_product_value(alias('work', context.work_correlation))}",
        f"Subscription: {_safe_product_value(alias('subscription', context.subscription_correlation))}",
        f"Batch: {_safe_product_value(alias('batch', context.batch_correlation))}",
    )


def _format_media_debug_projection(observation: _CanonicalObservation) -> bytes:
    lines = [_format_media_header(observation, _full_media_value)]
    for index, node in enumerate(observation.exception_chain, start=1):
        lines.append(
            f"media-chain index={index} relation={node.relation} "
            f"exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        lines.append(
            f"media-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    for truncation in observation.truncations:
        lines.append(f"truncated={truncation}")
    return _encode_profile(lines)


def _full_media_value(_kind: str, value: str | None) -> str:
    return "-" if value is None else value


def _format_fatal_file_projection(observation: _CanonicalObservation) -> bytes:
    file_lines = [
        f"fatal run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source=qt category=unknown "
        f"exception={observation.exception_type}"
    ]
    for index, frame in enumerate(observation.traceback_frames, start=1):
        file_lines.append(
            f"fatal-frame index={index} file={_file_name_only(frame.filename)} "
            f"function={frame.function} line={frame.line}"
        )
    for truncation in observation.truncations:
        file_lines.append(f"truncated={truncation}")
    return _encode_profile(file_lines)


def _format_fatal_debug_projection(observation: _CanonicalObservation) -> bytes:
    debug_lines = [
        f"fatal run={observation.run_id} ordinal={observation.ordinal} "
        f"time={observation.timestamp} source=qt category=unknown "
        f"exception={observation.exception_type}"
    ]
    for index, node in enumerate(observation.exception_chain, start=1):
        debug_lines.append(
            f"fatal-chain index={index} relation={node.relation} exception={node.exception_type}"
        )
    for index, frame in enumerate(observation.traceback_frames, start=1):
        debug_lines.append(
            f"fatal-frame index={index} file={frame.filename} "
            f"function={frame.function} line={frame.line}"
        )
    for truncation in observation.truncations:
        debug_lines.append(f"truncated={truncation}")
    return _encode_profile(debug_lines)


def _encode_profile(lines: list[str]) -> bytes:
    """Encode bounded ASCII output and make every total-size truncation explicit."""

    safe_lines = []
    for line in lines:
        _require_sink_safe_value(line)
        safe_lines.append(line)
    projection = ("\n".join(safe_lines) + "\n").encode("ascii", "strict")
    if len(projection) <= _MAX_PROFILE_BYTES:
        return projection

    marker = b"truncated=profile_bytes\n"
    selected: list[bytes] = []
    size = len(marker)
    for line in safe_lines:
        encoded = (line + "\n").encode("ascii", "strict")
        if size + len(encoded) > _MAX_PROFILE_BYTES:
            break
        selected.append(encoded)
        size += len(encoded)
    if not selected and len(marker) > _MAX_PROFILE_BYTES:
        return marker
    return b"".join(selected) + marker


def _file_name_only(filename: str) -> str:
    return filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]


def _safe_stack_filename(filename: str) -> str:
    if filename.startswith("<") and filename.endswith(">"):
        return filename
    normalized = filename.replace("\\", "/")
    if normalized.lower().endswith((".py", ".pyw")):
        return filename
    return "[SOURCE]"


def _filtered_value(value: str, *, redact_paths: bool = True) -> str:
    filtered, _ = _filtered_value_with_status(value, redact_paths=redact_paths)
    return filtered


def _filtered_value_with_status(
    value: str,
    *,
    redact_paths: bool = True,
) -> tuple[str, bool]:
    """Apply the single sensitive-data filter and mark every field truncation."""

    redacted = _redact_event(value, redact_paths=redact_paths)
    control_filtered = "".join(
        "_" if ord(character) < 32 or 127 <= ord(character) <= 159 else character
        for character in redacted
    )
    ascii_value = control_filtered.encode("ascii", "backslashreplace").decode("ascii")
    if len(ascii_value) <= _MAX_FATAL_VALUE_CHARACTERS:
        return ascii_value, False
    marker = "[truncated=field_length]"
    return ascii_value[: _MAX_FATAL_VALUE_CHARACTERS - len(marker)] + marker, True


def _require_sink_safe_value(value: str) -> None:
    if type(value) is not str or not value or not value.isascii():
        raise ValueError("diagnostics projection value is invalid")
    if any(ord(character) < 32 or ord(character) > 126 for character in value):
        raise ValueError("diagnostics projection value contains control data")


def _bounded_fatal_value(value: str, *, redact_paths: bool = True) -> str:
    """Compatibility helper retained for existing private product projections."""

    return _filtered_value(value, redact_paths=redact_paths)


def _reason_from_error(error: BaseException) -> str:
    if isinstance(error, _LocalDataProviderError):
        return error.category
    if isinstance(error, PermissionError):
        return "permission_denied"
    if isinstance(error, OSError) and error.errno in (errno.EACCES, errno.EPERM):
        return "permission_denied"
    if isinstance(error, FileNotFoundError):
        return "directory_missing"
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return "disk_full"
    if isinstance(error, OSError) and error.errno == errno.ELOOP:
        return "directory_replaced"
    if isinstance(error, OSError) and error.errno == errno.ENOTDIR:
        return "directory_unavailable"
    if isinstance(error, OSError) and error.errno == errno.EISDIR:
        return "active_log_unavailable"
    return "directory_unavailable"


def _directory_failure_category(error: OSError) -> str:
    category = _reason_from_error(error)
    if category in {
        "directory_missing",
        "permission_denied",
        "disk_full",
        "directory_replaced",
        "directory_unavailable",
        "package_identity_unavailable",
        "known_folder_unavailable",
        "package_redirection_target_unavailable",
    }:
        return category
    return "directory_unavailable"


def _stable_directory_failure(value: object | None) -> str:
    if value in {
        "directory_missing",
        "permission_denied",
        "disk_full",
        "directory_replaced",
        "directory_unavailable",
        "package_identity_unavailable",
        "known_folder_unavailable",
        "package_redirection_target_unavailable",
    }:
        return str(value)
    return "directory_unavailable"


def _directory_failure_error(category: str) -> OSError:
    error_numbers = {
        "directory_missing": errno.ENOENT,
        "permission_denied": errno.EACCES,
        "disk_full": errno.ENOSPC,
        "directory_replaced": errno.ELOOP,
        "directory_unavailable": errno.ENOTDIR,
        "package_identity_unavailable": errno.ENOSYS,
        "known_folder_unavailable": errno.ENOENT,
        "package_redirection_target_unavailable": errno.ENOENT,
    }
    stable_category = _stable_directory_failure(category)
    return OSError(error_numbers[stable_category], stable_category)


def _directory_status_text(observation: _DiagnosticsDirectoryObservation) -> str:
    if observation.failure_category is not None:
        if observation.failure_category == "directory_missing":
            return "No log directory yet."
        return f"Unavailable: {_safe_category(observation.failure_category)}"
    if not observation.exists:
        return "No log directory yet."
    if observation.has_logs:
        return "Available; logs present."
    return "Available; no logs yet."


def _contains_movix_logs(directory: Path) -> bool:
    return any(
        path.is_file()
        and (
            path.name == _ACTIVE_LOG_NAME
            or (
                path.name.startswith(_HISTORY_LOG_PREFIX)
                and path.suffix == ".log"
            )
        )
        for path in directory.iterdir()
    )


def _safe_category(value: object) -> str:
    return _safe_product_value(str(value).replace(" ", "_"))


def _safe_product_value(value: object) -> str:
    redacted = _redact_event(str(value))
    return "".join(
        "_" if ord(character) < 32 or 127 <= ord(character) <= 159 else character
        for character in redacted
    )


def _platform_description() -> str:
    values = [platform.system(), platform.release(), platform.machine()]
    return _safe_product_value(" ".join(value for value in values if value) or sys.platform)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)
