from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping

from .report import ExportPublicationReport


class ExportPlanErrorCode(str, Enum):
    INVALID_PROJECT = "export_invalid_project"
    NO_VIDEO_PROGRAM = "export_no_video_program"
    UNSUPPORTED_ITEM = "export_unsupported_item"
    FRAME_RATE_UNSUPPORTED = "export_frame_rate_unsupported"
    PRESET_UNSUPPORTED = "export_preset_unsupported"
    FRAME_INDEX_OUT_OF_RANGE = "export_frame_index_out_of_range"
    SEGMENT_INDEX_OUT_OF_RANGE = "export_segment_index_out_of_range"
    AUDIO_FRAME_OUT_OF_RANGE = "export_audio_frame_out_of_range"
    LUT_UNAVAILABLE = "export_lut_unavailable"
    ANIMATION_RESOURCE_UNAVAILABLE = "export_animation_resource_unavailable"


class ExportPhase(str, Enum):
    RESOLVE = "resolve"
    PREFLIGHT = "preflight"
    RENDER = "render"
    FLUSH = "flush"
    VERIFY = "verify"
    PUBLISH = "publish"


class ExportBackendErrorCode(str, Enum):
    PROFILE_NOT_FOUND = "export_profile_not_found"
    PROVIDER_UNAVAILABLE = "export_provider_unavailable"
    PROVIDER_UNSUPPORTED_PLAN = "export_provider_unsupported_plan"
    INVALID_COLOR_CONTRACT = "export_invalid_color_contract"
    SOURCE_COLOR_UNSUPPORTED = "export_source_color_unsupported"
    MEDIA_BINDING_MISSING = "media_binding_missing"
    MEDIA_BINDING_INDEX_MISSING = "media_binding_index_missing"
    MEDIA_BINDING_KIND_MISMATCH = "media_binding_kind_mismatch"
    MEDIA_BINDING_ID_MISMATCH = "media_binding_id_mismatch"
    MEDIA_OFFLINE = "media_offline"
    RELATIVE_MEDIA_URI_WITHOUT_PROJECT = "relative_media_uri_without_project"
    MEDIA_REVISION_UNVERIFIABLE = "media_revision_unverifiable"
    MEDIA_CHANGED = "media_changed_during_export"
    DECODER_FAILED = "export_decoder_failed"
    RESAMPLE_FAILED = "export_resample_failed"
    ENCODER_UNAVAILABLE = "export_encoder_unavailable"
    MUXER_UNAVAILABLE = "export_muxer_unavailable"
    FILTER_UNAVAILABLE = "export_filter_unavailable"
    ENCODER_OPEN_FAILED = "export_encoder_open_failed"
    OPTION_REJECTED = "export_option_rejected"
    TIMESTAMP_VIOLATION = "export_timestamp_violation"
    SOURCE_EOF_EARLY = "export_source_eof_early"
    SOURCE_ATTRIBUTE_CHANGED = "export_source_attribute_changed"
    FRAME_COUNT_MISMATCH = "export_frame_count_mismatch"
    ENCODE_FAILED = "export_encode_failed"
    MUXER_WRITE_FAILED = "export_muxer_write_failed"
    OUTPUT_VALIDATION_FAILED = "export_output_validation_failed"
    TARGET_EXISTS = "export_target_exists"
    TARGET_INVALID = "export_target_invalid"
    TARGET_STALE = "export_target_stale"
    DISK_FULL = "export_disk_full"
    PERMISSION_DENIED = "export_permission_denied"
    ATOMIC_PUBLISH_UNSUPPORTED = "export_atomic_publish_unsupported"
    CANCELLED = "export_cancelled"
    CAPTION_FONT_UNAVAILABLE = "export_caption_font_unavailable"
    GRAPHICS_FONT_UNAVAILABLE = "export_graphics_font_unavailable"
    ANIMATION_RESOURCE_UNAVAILABLE = "export_animation_resource_unavailable"
    CAPTION_SIDECAR_UNREPRESENTABLE = "export_caption_sidecar_unrepresentable"
    CAPTION_NO_MAIN_TRACK = "export_caption_no_main_track"
    CAPTION_NO_CUES = "export_caption_no_cues"
    BACKEND_UNEXPECTED = "export_backend_unexpected"


ExportPlanErrorDetails = tuple[tuple[str, str], ...]
ExportBackendErrorDetails = tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class ExportPlanError(Exception):
    """A stable failure raised while building or consuming a pure ExportPlan."""

    code: ExportPlanErrorCode
    message: str
    entity_id: str | None = None
    path: str | None = None
    details: ExportPlanErrorDetails = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, ExportPlanErrorCode):
            raise TypeError("ExportPlanError code must be an ExportPlanErrorCode")
        if not isinstance(self.message, str):
            raise TypeError("ExportPlanError message must be a string")
        pairs = tuple(tuple(pair) for pair in self.details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in pairs
        ):
            raise TypeError("ExportPlanError details must contain string pairs")
        object.__setattr__(self, "details", tuple(sorted(pairs)))
        Exception.__init__(self, self.message)

    def __str__(self) -> str:
        return self.message


class _UnexpectedBackendFailure(Exception):
    """Private carrier for an unexpected backend exception and cleanup state.

    The backend wraps an ordinary (non ``ExportBackendError``) exception after
    it has already cleaned up or reported its temporary output, so the
    coordinator can attach the typed publication report to the
    ``export_backend_unexpected`` error without losing the original cause.
    """

    def __init__(
        self,
        publication: ExportPublicationReport,
        original: BaseException,
    ) -> None:
        super().__init__(str(original))
        self.publication = publication
        self.original = original


@dataclass(frozen=True, slots=True)
class ExportBackendError(Exception):
    code: ExportBackendErrorCode
    message: str
    phase: ExportPhase
    path: str | None = None
    entity_id: str | None = None
    details: ExportBackendErrorDetails = ()
    diagnostics: tuple[str, ...] = ()
    publication: ExportPublicationReport | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, ExportBackendErrorCode):
            raise TypeError("ExportBackendError code must be an ExportBackendErrorCode")
        if not isinstance(self.phase, ExportPhase):
            raise TypeError("ExportBackendError phase must be an ExportPhase")
        if not isinstance(self.message, str):
            raise TypeError("ExportBackendError message must be a string")
        if self.publication is not None and not isinstance(
            self.publication,
            ExportPublicationReport,
        ):
            raise TypeError(
                "ExportBackendError publication must be an "
                "ExportPublicationReport or None"
            )
        pairs = tuple(tuple(pair) for pair in self.details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in pairs
        ):
            raise TypeError("ExportBackendError details must contain string pairs")
        diagnostics = tuple(self.diagnostics)
        if any(not isinstance(value, str) for value in diagnostics):
            raise TypeError("ExportBackendError diagnostics must contain strings")
        object.__setattr__(self, "details", tuple(sorted(pairs)))
        object.__setattr__(self, "diagnostics", diagnostics)
        Exception.__init__(self, self.message)

    def __str__(self) -> str:
        return self.message


def _export_plan_error(
    code: ExportPlanErrorCode,
    message: str,
    *,
    entity_id: str | None = None,
    path: str | None = None,
    details: Mapping[str, object] | None = None,
) -> ExportPlanError:
    return ExportPlanError(
        code=code,
        message=message,
        entity_id=entity_id,
        path=path,
        details=tuple(
            sorted(
                (key, value if isinstance(value, str) else repr(value))
                for key, value in (details or {}).items()
            )
        ),
    )


def _export_backend_error(
    code: ExportBackendErrorCode,
    message: str,
    phase: ExportPhase,
    *,
    path: str | None = None,
    entity_id: str | None = None,
    details: Mapping[str, object] | None = None,
    diagnostics: tuple[str, ...] = (),
    publication: ExportPublicationReport | None = None,
) -> ExportBackendError:
    return ExportBackendError(
        code=code,
        message=message,
        phase=phase,
        path=path,
        entity_id=entity_id,
        details=tuple(
            sorted(
                (key, value if isinstance(value, str) else repr(value))
                for key, value in (details or {}).items()
            )
        ),
        diagnostics=diagnostics,
        publication=publication,
    )


__all__ = [
    "ExportBackendError",
    "ExportBackendErrorCode",
    "ExportBackendErrorDetails",
    "ExportPhase",
    "ExportPlanError",
    "ExportPlanErrorCode",
    "ExportPlanErrorDetails",
]
