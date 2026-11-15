"""Delivery purpose, preset, range, target and frozen-request owner.

Owner: ``movix.export``. This module freezes the user-visible delivery
decision: which purpose/preset is being delivered, which exact Program range,
which caption policy, and which local target files. It never writes Project,
history, dirty or a delivery task; it produces one immutable
:class:`DeliveryFrozenRequest` that the coordinator, the task owner and the
report consume without re-reading the current Project.

The module is pure Python: it imports no Qt, no PyAV and no ``movix.app``. A
preset freezes only verifiable delivery settings, never a Project, Sequence,
target path or main Caption Track identity.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from uuid import uuid4

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    ClipColorAdjustments,
    EntityId,
    FrameRate,
    LocalFileObservation,
    LocalSemanticMediaTarget,
    ProgramCanvas,
    Project,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import LutLibrary
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramFullSemantics,
    ProgramRangeSemantics,
)

from .caption_delivery import (
    CaptionBurnInBlockReason,
    evaluate_caption_burn_in,
)
from .models import ExportPlan, ExportPresetId
from .planning import build_export_plan
from .report import ExportPublicationReport
from .target_observation import local_file_publication_issue


DELIVERY_CONTRACT_VERSION = "movix.delivery.v0.1"
DELIVERY_PRESET_CODEC_VERSION = "movix.delivery_presets.v0.1"
DELIVERY_REPORT_VERSION = "movix.delivery_report.v0.1"
DELIVERY_SUMMARY_VERSION = "movix.delivery_summary.v0.1"

_USER_PRESET_ID_PREFIX = "user.delivery."


class DeliveryPurpose(str, Enum):
    """Why the user is delivering, not which codec is selected."""

    LOCAL_REVIEW_SHARE = "local_review_share"
    HIGH_QUALITY_MASTER = "high_quality_master"
    CAPTION_DELIVERY = "caption_delivery"


class DeliveryContainer(str, Enum):
    MP4 = "mp4"


class DeliveryVideoCodec(str, Enum):
    H264 = "h264"


class DeliveryAudioCodec(str, Enum):
    AAC_LC = "aac_lc"


class DeliveryVideoQuality(str, Enum):
    """The single controlled quality level the current provider supports."""

    STANDARD = "standard"


class DeliveryColorTarget(str, Enum):
    SDR_BT709 = "sdr_bt709"


class DeliveryCaptionPolicy(str, Enum):
    NONE = "none"
    BURN_IN = "burn_in"
    SIDECAR = "sidecar"
    BURN_IN_AND_SIDECAR = "burn_in_and_sidecar"

    @property
    def burns_in(self) -> bool:
        return self in (
            DeliveryCaptionPolicy.BURN_IN,
            DeliveryCaptionPolicy.BURN_IN_AND_SIDECAR,
        )

    @property
    def delivers_sidecar(self) -> bool:
        return self in (
            DeliveryCaptionPolicy.SIDECAR,
            DeliveryCaptionPolicy.BURN_IN_AND_SIDECAR,
        )


class DeliveryRangeScope(str, Enum):
    FULL = "full"
    EXPLICIT = "explicit"


class DeliveryTargetKind(str, Enum):
    """One independently preflighted and published delivery file."""

    VIDEO = "video"
    CAPTION_SIDECAR = "caption_sidecar"


_TARGET_KIND_ORDER = (
    DeliveryTargetKind.VIDEO,
    DeliveryTargetKind.CAPTION_SIDECAR,
)


class DeliveryIssueCode(str, Enum):
    """Stable Delivery validation issues; UI maps them, never parses text."""

    SETTINGS_UNSUPPORTED = "delivery_settings_unsupported"
    PRESET_UNKNOWN = "delivery_preset_unknown"
    PRESET_BUILTIN_READONLY = "delivery_preset_builtin_readonly"
    PRESET_NAME_CONFLICT = "delivery_preset_name_conflict"
    PRESET_UNSUPPORTED_SETTINGS = "delivery_preset_unsupported_settings"
    PRESET_DOCUMENT_UNREADABLE = "delivery_preset_document_unreadable"
    RANGE_REQUIRED = "delivery_range_required"
    RANGE_EMPTY = "delivery_range_empty"
    RANGE_REVERSED = "delivery_range_reversed"
    RANGE_OUT_OF_BOUNDS = "delivery_range_out_of_bounds"
    RANGE_PROGRAM_MISMATCH = "delivery_range_program_mismatch"
    CAPTION_TRACK_REQUIRED = "delivery_caption_track_required"
    CAPTION_TRACK_EMPTY = "delivery_caption_track_empty"
    CAPTION_FONT_UNAVAILABLE = "delivery_caption_font_unavailable"
    CAPTION_RANGE_EMPTY = "delivery_caption_range_empty"
    TARGET_INVALID = "delivery_target_invalid"
    TARGET_UNOBSERVED = "delivery_target_unobserved"
    TARGET_STALE = "delivery_target_stale"
    TARGET_CONFLICT = "delivery_target_conflict"
    PROGRAM_MISMATCH = "delivery_program_mismatch"
    TASK_UNAVAILABLE = "delivery_task_unavailable"
    TASK_STATE_INVALID = "delivery_task_state_invalid"


@dataclass(frozen=True, slots=True)
class DeliveryValidationError(Exception):
    """One typed Delivery validation failure with stable, actionable codes."""

    code: DeliveryIssueCode
    message: str
    details: tuple[tuple[str, str], ...] = ()
    path: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, DeliveryIssueCode):
            raise TypeError(
                "DeliveryValidationError code must be a DeliveryIssueCode"
            )
        if not isinstance(self.message, str) or not self.message:
            raise ValueError(
                "DeliveryValidationError message must be a non-empty string"
            )
        if self.path is not None and (
            not isinstance(self.path, str) or not self.path
        ):
            raise ValueError(
                "DeliveryValidationError path must be a non-empty string "
                "or None"
            )
        pairs = tuple(tuple(pair) for pair in self.details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in pairs
        ):
            raise TypeError(
                "DeliveryValidationError details must contain string pairs"
            )
        object.__setattr__(self, "details", tuple(sorted(pairs)))
        Exception.__init__(self, self.message)

    def __str__(self) -> str:
        return self.message


def _delivery_error(
    code: DeliveryIssueCode,
    message: str,
    *,
    path: str | None = None,
    details: dict[str, object] | None = None,
) -> DeliveryValidationError:
    return DeliveryValidationError(
        code=code,
        message=message,
        path=path,
        details=tuple(
            (key, str(value))
            for key, value in sorted((details or {}).items())
        ),
    )


@dataclass(frozen=True, slots=True)
class DeliverySettings:
    """One verifiable local delivery setting set.

    Every value is a closed, currently supported choice. There is no provider,
    codec or size fallback: an unsupported combination must be rejected before
    a task starts instead of being silently substituted.
    """

    container: DeliveryContainer = DeliveryContainer.MP4
    video_codec: DeliveryVideoCodec = DeliveryVideoCodec.H264
    audio_codec: DeliveryAudioCodec = DeliveryAudioCodec.AAC_LC
    video_quality: DeliveryVideoQuality = DeliveryVideoQuality.STANDARD
    color_target: DeliveryColorTarget = DeliveryColorTarget.SDR_BT709
    captions: DeliveryCaptionPolicy = DeliveryCaptionPolicy.NONE

    def __post_init__(self) -> None:
        for field_name, value, expected in (
            ("container", self.container, DeliveryContainer),
            ("video_codec", self.video_codec, DeliveryVideoCodec),
            ("audio_codec", self.audio_codec, DeliveryAudioCodec),
            ("video_quality", self.video_quality, DeliveryVideoQuality),
            ("color_target", self.color_target, DeliveryColorTarget),
            ("captions", self.captions, DeliveryCaptionPolicy),
        ):
            if not isinstance(value, expected):
                raise TypeError(
                    f"DeliverySettings {field_name} must be a "
                    f"{expected.__name__}"
                )

    @property
    def delivers_sidecar(self) -> bool:
        return self.captions.delivers_sidecar

    @property
    def burns_in_captions(self) -> bool:
        return self.captions.burns_in


@dataclass(frozen=True, slots=True)
class DeliveryPreset:
    """One reusable delivery setting set with a stable, user-facing identity."""

    preset_id: str
    name: str
    purpose: DeliveryPurpose
    settings: DeliverySettings
    builtin: bool = False
    summary: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.preset_id, str) or not self.preset_id.strip():
            raise ValueError("DeliveryPreset preset_id must be non-empty")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("DeliveryPreset name must be non-empty")
        if not isinstance(self.purpose, DeliveryPurpose):
            raise TypeError("DeliveryPreset purpose must be a DeliveryPurpose")
        if not isinstance(self.settings, DeliverySettings):
            raise TypeError("DeliveryPreset settings must be DeliverySettings")
        if not isinstance(self.builtin, bool):
            raise TypeError("DeliveryPreset builtin must be bool")
        if not isinstance(self.summary, str):
            raise TypeError("DeliveryPreset summary must be a string")
        if self.builtin and not self.preset_id.startswith("movix.delivery."):
            raise ValueError(
                "a built-in DeliveryPreset must use the reserved id prefix"
            )
        if not self.builtin and self.preset_id.startswith("movix.delivery."):
            raise ValueError(
                "a user DeliveryPreset cannot use the built-in id prefix"
            )


REVIEW_SHARE_PRESET_ID = "movix.delivery.review_share.v0_1"
HIGH_QUALITY_MASTER_PRESET_ID = "movix.delivery.high_quality_master.v0_1"
CAPTION_DELIVERY_PRESET_ID = "movix.delivery.caption_delivery.v0_1"

BUILTIN_DELIVERY_PRESETS: tuple[DeliveryPreset, ...] = (
    DeliveryPreset(
        preset_id=REVIEW_SHARE_PRESET_ID,
        name="Local review / share",
        purpose=DeliveryPurpose.LOCAL_REVIEW_SHARE,
        summary=(
            "One H.264/AAC MP4 at the Sequence canvas for quick local "
            "review and sharing."
        ),
        settings=DeliverySettings(),
        builtin=True,
    ),
    DeliveryPreset(
        preset_id=HIGH_QUALITY_MASTER_PRESET_ID,
        name="High quality local master",
        purpose=DeliveryPurpose.HIGH_QUALITY_MASTER,
        summary=(
            "One H.264/AAC MP4 at the Sequence canvas kept as the local "
            "master copy, without derived scaling or frame-rate conversion."
        ),
        settings=DeliverySettings(),
        builtin=True,
    ),
    DeliveryPreset(
        preset_id=CAPTION_DELIVERY_PRESET_ID,
        name="Caption delivery",
        purpose=DeliveryPurpose.CAPTION_DELIVERY,
        summary=(
            "One H.264/AAC MP4 plus an SRT sidecar carrying the main "
            "Caption Track text and exact program time."
        ),
        settings=DeliverySettings(
            captions=DeliveryCaptionPolicy.SIDECAR,
        ),
        builtin=True,
    ),
)

_BUILTIN_BY_ID = {
    preset.preset_id: preset for preset in BUILTIN_DELIVERY_PRESETS
}


def _unique_copy_name(
    source_name: str,
    taken: set[str],
) -> str:
    candidate = f"{source_name} copy"
    index = 2
    while candidate.casefold() in taken:
        candidate = f"{source_name} copy {index}"
        index += 1
    return candidate


class DeliveryPresetLibrary:
    """Built-in and user Delivery presets with an explicit lifecycle.

    Built-in presets are read-only and are never rewritten in place: users copy
    one, modify the copy and save it as their own preset. Restoring defaults
    only returns the untouched built-in preset, so no user preset is deleted or
    overwritten.
    """

    def __init__(
        self,
        user_presets: tuple[DeliveryPreset, ...] = (),
    ) -> None:
        if not isinstance(user_presets, tuple):
            raise TypeError("user_presets must be a tuple")
        validated: list[DeliveryPreset] = []
        for preset in user_presets:
            if not isinstance(preset, DeliveryPreset):
                raise TypeError(
                    "user_presets must contain DeliveryPreset values"
                )
            if preset.builtin:
                raise ValueError(
                    "user_presets cannot contain built-in DeliveryPresets"
                )
            validated.append(preset)
        identifiers = [preset.preset_id for preset in validated]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("user DeliveryPreset ids must be unique")
        self._user_presets = tuple(validated)
        self._assert_names_unique()

    @property
    def builtins(self) -> tuple[DeliveryPreset, ...]:
        return BUILTIN_DELIVERY_PRESETS

    @property
    def user_presets(self) -> tuple[DeliveryPreset, ...]:
        return self._user_presets

    @property
    def presets(self) -> tuple[DeliveryPreset, ...]:
        return BUILTIN_DELIVERY_PRESETS + self._user_presets

    def default_preset(self, purpose: DeliveryPurpose) -> DeliveryPreset:
        if not isinstance(purpose, DeliveryPurpose):
            raise TypeError("purpose must be a DeliveryPurpose")
        for preset in BUILTIN_DELIVERY_PRESETS:
            if preset.purpose is purpose:
                return preset
        raise _delivery_error(
            DeliveryIssueCode.PRESET_UNKNOWN,
            "No built-in Delivery preset serves this purpose",
            details={"purpose": purpose.value},
        )

    def get(self, preset_id: str) -> DeliveryPreset:
        for preset in self.presets:
            if preset.preset_id == preset_id:
                return preset
        raise _delivery_error(
            DeliveryIssueCode.PRESET_UNKNOWN,
            "The selected Delivery preset is not available",
            details={"preset_id": preset_id},
        )

    def copy_builtin(self, preset_id: str) -> DeliveryPreset:
        """Return one unsaved user copy of a built-in preset."""

        source = self.get(preset_id)
        if not source.builtin:
            raise _delivery_error(
                DeliveryIssueCode.PRESET_BUILTIN_READONLY,
                "Only a built-in Delivery preset can be copied implicitly",
                details={"preset_id": preset_id},
            )
        taken = {preset.name.casefold() for preset in self.presets}
        return replace(
            source,
            preset_id=f"{_USER_PRESET_ID_PREFIX}{uuid4().hex}",
            name=_unique_copy_name(source.name, taken),
            builtin=False,
        )

    def save_user(self, preset: DeliveryPreset) -> DeliveryPreset:
        """Insert or update one user preset after full validation."""

        if not isinstance(preset, DeliveryPreset):
            raise TypeError("preset must be a DeliveryPreset")
        if preset.builtin:
            raise _delivery_error(
                DeliveryIssueCode.PRESET_BUILTIN_READONLY,
                "A built-in Delivery preset cannot be modified in place",
                details={"preset_id": preset.preset_id},
            )
        if preset.preset_id in _BUILTIN_BY_ID:
            raise _delivery_error(
                DeliveryIssueCode.PRESET_BUILTIN_READONLY,
                "A user Delivery preset cannot reuse a built-in id",
                details={"preset_id": preset.preset_id},
            )
        assert_supported_settings(preset.settings)
        for existing in self.presets:
            if (
                existing.preset_id != preset.preset_id
                and existing.name.strip().casefold()
                == preset.name.strip().casefold()
            ):
                raise _delivery_error(
                    DeliveryIssueCode.PRESET_NAME_CONFLICT,
                    "Another Delivery preset already uses this name",
                    details={
                        "preset_id": preset.preset_id,
                        "conflicting_preset_id": existing.preset_id,
                    },
                )
        updated = [item for item in self._user_presets
                   if item.preset_id != preset.preset_id]
        updated.append(preset)
        self._user_presets = tuple(updated)
        return preset

    def delete_user(self, preset_id: str) -> DeliveryPreset:
        if preset_id in _BUILTIN_BY_ID:
            raise _delivery_error(
                DeliveryIssueCode.PRESET_BUILTIN_READONLY,
                "A built-in Delivery preset cannot be deleted",
                details={"preset_id": preset_id},
            )
        for preset in self._user_presets:
            if preset.preset_id == preset_id:
                self._user_presets = tuple(
                    item for item in self._user_presets
                    if item.preset_id != preset_id
                )
                return preset
        raise _delivery_error(
            DeliveryIssueCode.PRESET_UNKNOWN,
            "The user Delivery preset is not available",
            details={"preset_id": preset_id},
        )

    def _assert_names_unique(self) -> None:
        names = [preset.name.strip().casefold() for preset in self.presets]
        if len(set(names)) != len(names):
            raise ValueError("DeliveryPreset names must be unique")


def assert_supported_settings(settings: DeliverySettings) -> None:
    """Reject any combination today's delivery provider cannot execute."""

    if not isinstance(settings, DeliverySettings):
        raise TypeError("settings must be DeliverySettings")
    if (
        settings.container is not DeliveryContainer.MP4
        or settings.video_codec is not DeliveryVideoCodec.H264
        or settings.audio_codec is not DeliveryAudioCodec.AAC_LC
        or settings.video_quality is not DeliveryVideoQuality.STANDARD
        or settings.color_target is not DeliveryColorTarget.SDR_BT709
    ):
        raise _delivery_error(
            DeliveryIssueCode.SETTINGS_UNSUPPORTED,
            "The selected Delivery setting combination is not supported",
            details={
                "container": str(getattr(settings.container, "value", "")),
                "video_codec": str(
                    getattr(settings.video_codec, "value", "")
                ),
                "audio_codec": str(
                    getattr(settings.audio_codec, "value", "")
                ),
                "video_quality": str(
                    getattr(settings.video_quality, "value", "")
                ),
                "color_target": str(
                    getattr(settings.color_target, "value", "")
                ),
            },
        )


def encode_user_presets(presets: tuple[DeliveryPreset, ...]) -> str:
    """Serialize user presets as strict, versioned JSON."""

    if not isinstance(presets, tuple) or any(
        not isinstance(preset, DeliveryPreset) for preset in presets
    ):
        raise TypeError("presets must be a tuple of DeliveryPreset values")
    if any(preset.builtin for preset in presets):
        raise ValueError("user preset documents cannot contain built-ins")
    payload = {
        "version": DELIVERY_PRESET_CODEC_VERSION,
        "presets": [
            {
                "preset_id": preset.preset_id,
                "name": preset.name,
                "purpose": preset.purpose.value,
                "settings": _encode_settings(preset.settings),
            }
            for preset in presets
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


def decode_user_presets(text: str) -> tuple[DeliveryPreset, ...]:
    """Decode one strict user preset document; rejects unknown fields."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError("Delivery preset document is not valid JSON") from error
    if not isinstance(payload, dict) or set(payload) != {"version", "presets"}:
        raise ValueError("Delivery preset document has unexpected fields")
    if payload["version"] != DELIVERY_PRESET_CODEC_VERSION:
        raise ValueError("Delivery preset document version is not supported")
    entries = payload["presets"]
    if not isinstance(entries, list):
        raise ValueError("Delivery preset document presets must be a list")
    presets: list[DeliveryPreset] = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {
            "preset_id",
            "name",
            "purpose",
            "settings",
        }:
            raise ValueError("Delivery preset entry has unexpected fields")
        try:
            purpose = DeliveryPurpose(entry["purpose"])
        except (TypeError, ValueError) as error:
            raise ValueError("Delivery preset purpose is not supported") from error
        presets.append(
            DeliveryPreset(
                preset_id=entry["preset_id"],
                name=entry["name"],
                purpose=purpose,
                settings=_decode_settings(entry["settings"]),
                builtin=False,
            )
        )
    return tuple(presets)


def _encode_settings(settings: DeliverySettings) -> dict[str, str]:
    return {
        "container": settings.container.value,
        "video_codec": settings.video_codec.value,
        "audio_codec": settings.audio_codec.value,
        "video_quality": settings.video_quality.value,
        "color_target": settings.color_target.value,
        "captions": settings.captions.value,
    }


def _decode_settings(value: object) -> DeliverySettings:
    if not isinstance(value, dict) or set(value) != {
        "container",
        "video_codec",
        "audio_codec",
        "video_quality",
        "color_target",
        "captions",
    }:
        raise ValueError("Delivery preset settings have unexpected fields")
    try:
        settings = DeliverySettings(
            container=DeliveryContainer(value["container"]),
            video_codec=DeliveryVideoCodec(value["video_codec"]),
            audio_codec=DeliveryAudioCodec(value["audio_codec"]),
            video_quality=DeliveryVideoQuality(value["video_quality"]),
            color_target=DeliveryColorTarget(value["color_target"]),
            captions=DeliveryCaptionPolicy(value["captions"]),
        )
    except (TypeError, ValueError) as error:
        raise ValueError(
            "Delivery preset settings are not supported"
        ) from error
    assert_supported_settings(settings)
    return settings


@dataclass(frozen=True, slots=True)
class DeliveryPresetStore:
    """Persist only user presets; ``None`` keeps the library session-only.

    A document that cannot be read or validated is rejected without blocking
    the application: the library then starts from the read-only built-in
    presets and :attr:`unreadable_reason` carries the stable token. The rejected
    file is never rewritten by a load, so the user's bytes stay recoverable and
    the next explicit save replaces it atomically.
    """

    path: Path | None = None
    unreadable_reason: str | None = field(
        default=None,
        init=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        if self.path is not None and not isinstance(self.path, Path):
            raise TypeError("preset store path must be a Path or None")

    def load(self) -> tuple[DeliveryPreset, ...]:
        if self.path is None or not self.path.exists():
            object.__setattr__(self, "unreadable_reason", None)
            return ()
        try:
            presets = decode_user_presets(
                self.path.read_text(encoding="utf-8")
            )
        except (
            OSError,
            UnicodeDecodeError,
            ValueError,
            TypeError,
            DeliveryValidationError,
        ):
            object.__setattr__(
                self,
                "unreadable_reason",
                DeliveryIssueCode.PRESET_DOCUMENT_UNREADABLE.value,
            )
            return ()
        object.__setattr__(self, "unreadable_reason", None)
        return presets

    def save(self, presets: tuple[DeliveryPreset, ...]) -> None:
        if self.path is None:
            return
        text = encode_user_presets(presets)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(
            f".{self.path.name}.{uuid4().hex}.tmp"
        )
        try:
            with open(temporary, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except OSError:
            try:
                temporary.unlink()
            except OSError:
                pass
            raise
        object.__setattr__(self, "unreadable_reason", None)


@dataclass(frozen=True, slots=True)
class DeliveryRange:
    """One explicit full-Sequence or Sequence In/Out delivery range."""

    scope: DeliveryRangeScope = DeliveryRangeScope.FULL
    start_frame: int | None = None
    end_frame: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.scope, DeliveryRangeScope):
            raise TypeError("DeliveryRange scope must be a DeliveryRangeScope")
        if self.scope is DeliveryRangeScope.FULL:
            if self.start_frame is not None or self.end_frame is not None:
                raise ValueError(
                    "a full Sequence DeliveryRange cannot carry In/Out frames"
                )
            return
        for field_name, value in (
            ("start_frame", self.start_frame),
            ("end_frame", self.end_frame),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(
                    f"an explicit DeliveryRange {field_name} must be an int"
                )

    @property
    def is_full(self) -> bool:
        return self.scope is DeliveryRangeScope.FULL

    def resolve(self, edit_rate: FrameRate, program_end: Time) -> TimeRange:
        """Resolve to exact program time, rejecting empty or illegal ranges."""

        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not isinstance(program_end, Time):
            raise TypeError("program_end must be a Time")
        if program_end <= Time.zero():
            raise _delivery_error(
                DeliveryIssueCode.RANGE_EMPTY,
                "The Sequence has no program content to deliver",
            )
        if self.is_full:
            return TimeRange.from_start_end(Time.zero(), program_end)
        assert self.start_frame is not None and self.end_frame is not None
        if self.start_frame < 0 or self.end_frame < 0:
            raise _delivery_error(
                DeliveryIssueCode.RANGE_OUT_OF_BOUNDS,
                "A Sequence In/Out must not start or end before time zero",
                details={
                    "start_frame": self.start_frame,
                    "end_frame": self.end_frame,
                },
            )
        if self.end_frame <= self.start_frame:
            raise _delivery_error(
                DeliveryIssueCode.RANGE_EMPTY
                if self.end_frame == self.start_frame
                else DeliveryIssueCode.RANGE_REVERSED,
                "The Sequence In/Out must end after it starts",
                details={
                    "start_frame": self.start_frame,
                    "end_frame": self.end_frame,
                },
            )
        start = Time.frames(self.start_frame, edit_rate)
        end = Time.frames(self.end_frame, edit_rate)
        if end > program_end or start >= program_end:
            raise _delivery_error(
                DeliveryIssueCode.RANGE_OUT_OF_BOUNDS,
                "The Sequence In/Out crosses the program content end",
                details={
                    "start_frame": self.start_frame,
                    "end_frame": self.end_frame,
                    "program_end": str(program_end),
                },
            )
        return TimeRange.from_start_end(start, end)


@dataclass(frozen=True, slots=True)
class DeliveryTargetLayout:
    """One delivery root directory plus a stable, previewable base name."""

    directory: str
    base_name: str

    def __post_init__(self) -> None:
        if not isinstance(self.directory, str) or not self.directory.strip():
            raise _delivery_error(
                DeliveryIssueCode.TARGET_INVALID,
                "A delivery target directory is required",
            )
        if not Path(self.directory).is_absolute():
            raise _delivery_error(
                DeliveryIssueCode.TARGET_INVALID,
                "A delivery target directory must be absolute",
                path=self.directory,
            )
        if not isinstance(self.base_name, str):
            raise TypeError("DeliveryTargetLayout base_name must be a string")
        name = self.base_name
        if not name.strip() or name in {".", ".."}:
            raise _delivery_error(
                DeliveryIssueCode.TARGET_INVALID,
                "A delivery file name is required",
            )
        if any(separator in name for separator in ("/", "\\")):
            raise _delivery_error(
                DeliveryIssueCode.TARGET_INVALID,
                "A delivery file name must not contain a path separator",
                details={"base_name": name},
            )
        if any(character in name for character in '<>:"|?*'):
            raise _delivery_error(
                DeliveryIssueCode.TARGET_INVALID,
                "A delivery file name contains an illegal character",
                details={"base_name": name},
            )
        if name != name.rstrip(" ."):
            raise _delivery_error(
                DeliveryIssueCode.TARGET_INVALID,
                "A delivery file name must not end with a dot or space",
                details={"base_name": name},
            )
        object.__setattr__(self, "base_name", name)

    @property
    def video_path(self) -> str:
        return str(Path(os.path.normpath(self.directory)) / f"{self.base_name}.mp4")

    @property
    def sidecar_path(self) -> str:
        return str(Path(os.path.normpath(self.directory)) / f"{self.base_name}.srt")

    def target_paths(self, settings: DeliverySettings) -> tuple[str, ...]:
        if not isinstance(settings, DeliverySettings):
            raise TypeError("settings must be DeliverySettings")
        if settings.delivers_sidecar:
            return (self.video_path, self.sidecar_path)
        return (self.video_path,)

    def canonical_directory(self) -> str:
        return str(Path(os.path.normpath(self.directory)))


@dataclass(frozen=True, slots=True)
class DeliveryProgramSummary:
    """Frozen program facts a receipt must be able to explain later."""

    canvas: ProgramCanvas
    edit_rate: FrameRate
    program_end: Time
    video_layer_count: int
    audio_contribution_count: int
    effect_count: int
    color_grade_count: int
    lut_count: int
    transition_group_count: int
    graphics_layer_count: int
    caption_layer_count: int

    def __post_init__(self) -> None:
        if not isinstance(self.canvas, ProgramCanvas):
            raise TypeError("summary canvas must be a ProgramCanvas")
        if not isinstance(self.edit_rate, FrameRate):
            raise TypeError("summary edit_rate must be a FrameRate")
        if not isinstance(self.program_end, Time):
            raise TypeError("summary program_end must be a Time")
        for field_name in (
            "video_layer_count",
            "audio_contribution_count",
            "effect_count",
            "color_grade_count",
            "lut_count",
            "transition_group_count",
            "graphics_layer_count",
            "caption_layer_count",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"summary {field_name} must be non-negative")

    @property
    def has_audio(self) -> bool:
        return self.audio_contribution_count > 0


def summarize_program(program: ProgramEvaluationSuccess) -> DeliveryProgramSummary:
    """Derive the frozen, user-explainable program facts of one result."""

    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    semantics = program.semantics
    if not isinstance(
        semantics,
        (ProgramFullSemantics, ProgramRangeSemantics),
    ):
        raise _delivery_error(
            DeliveryIssueCode.PROGRAM_MISMATCH,
            "Delivery requires FULL or RANGE Program semantics",
        )
    video_layer_count = 0
    audio_contribution_count = 0
    effect_count = 0
    color_grade_count = 0
    lut_count = 0
    transition_groups: set[int] = set()
    for segment in semantics.segments:
        for layer in segment.video_layers:
            video_layer_count += 1
            effect_count += len(layer.effects)
            color_grade_count += _changed_color_fields(layer.color)
            if layer.transform.mirror_horizontal:
                color_grade_count += 1
            if layer.lut is not None:
                lut_count += 1
            if layer.transition_id is not None:
                transition_groups.add(id(layer.transition_id))
        audio_contribution_count += len(segment.audio_contributions)
    return DeliveryProgramSummary(
        canvas=semantics.header.canvas_intent.canvas,
        edit_rate=semantics.header.edit_rate,
        program_end=semantics.header.eos,
        video_layer_count=video_layer_count,
        audio_contribution_count=audio_contribution_count,
        effect_count=effect_count,
        color_grade_count=color_grade_count,
        lut_count=lut_count,
        transition_group_count=len(transition_groups),
        graphics_layer_count=len(semantics.graphics_layers),
        caption_layer_count=len(semantics.caption_layers),
    )


def _changed_color_fields(color: ClipColorAdjustments) -> int:
    """Count changed grade fields without inventing a second color truth."""

    fields = (
        "exposure_stops",
        "contrast",
        "saturation",
        "temperature_kelvin",
        "tint",
    )
    return sum(
        1
        for name in fields
        if hasattr(color, name)
        and getattr(color, name) != getattr(ClipColorAdjustments(), name)
    )


@dataclass(frozen=True, slots=True)
class DeliveryMediaRequirement:
    asset_id: EntityId
    stream_id: EntityId
    kind: StreamKind
    path: str

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("media requirement asset_id must be non-empty")
        if not isinstance(self.stream_id, str) or not self.stream_id:
            raise ValueError("media requirement stream_id must be non-empty")
        if not isinstance(self.kind, StreamKind):
            raise TypeError("media requirement kind must be a StreamKind")
        if not isinstance(self.path, str) or not self.path:
            raise ValueError("media requirement path must be non-empty")


@dataclass(frozen=True, slots=True)
class DeliveryFrozenRequest:
    """One fully frozen delivery the user confirmed or enqueued.

    It owns the exact Program result, plan, settings, range, caption decision,
    target paths and target observations. Later editing, Save, preset changes or
    target browsing never change it; a new request is always a new task.
    """

    request_id: EntityId
    tab_id: EntityId
    session_id: EntityId
    runtime_id: EntityId
    runtime_generation: int
    project_id: EntityId
    sequence_id: EntityId
    timeline_id: EntityId
    project_revision: int
    project_name: str
    project_dirty: bool
    project_path: str | None
    project: Project
    source_context_id: str
    source_context_revision: int
    preset_id: str
    preset_name: str
    purpose: DeliveryPurpose
    settings: DeliverySettings
    requested_range: TimeRange
    summary: DeliveryProgramSummary
    program: ProgramEvaluationSuccess
    plan: ExportPlan
    media_requirements: tuple[DeliveryMediaRequirement, ...]
    caption_track_id: EntityId | None
    caption_language: CaptionLanguage | None
    caption_cues: tuple[CaptionCue, ...]
    target_kinds: tuple[DeliveryTargetKind, ...]
    video_target_path: str | None
    video_target_observation: LocalFileObservation | None
    sidecar_target_path: str | None
    sidecar_target_observation: LocalFileObservation | None

    def __post_init__(self) -> None:
        for field_name in (
            "request_id",
            "tab_id",
            "session_id",
            "runtime_id",
            "project_id",
            "sequence_id",
            "timeline_id",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty EntityId")
        for field_name in ("runtime_generation", "project_revision"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative int")
        if not isinstance(self.project_name, str) or not self.project_name:
            raise ValueError("project_name must be a non-empty string")
        if not isinstance(self.project_dirty, bool):
            raise TypeError("project_dirty must be bool")
        if self.project_path is not None and (
            not isinstance(self.project_path, str) or not self.project_path
        ):
            raise ValueError("project_path must be a non-empty string or None")
        if not isinstance(self.project, Project):
            raise TypeError("project must be the frozen Project value")
        if (
            self.project.id != self.project_id
            or self.project.sequence.id != self.sequence_id
            or self.project.timeline.id != self.timeline_id
        ):
            raise ValueError(
                "the frozen Project must own the frozen identities"
            )
        if not isinstance(self.source_context_id, str) or not self.source_context_id:
            raise ValueError("source_context_id must be a non-empty string")
        if (
            isinstance(self.source_context_revision, bool)
            or not isinstance(self.source_context_revision, int)
            or self.source_context_revision < 0
        ):
            raise ValueError(
                "source_context_revision must be a non-negative int"
            )
        if not isinstance(self.preset_id, str) or not self.preset_id:
            raise ValueError("preset_id must be a non-empty string")
        if not isinstance(self.preset_name, str) or not self.preset_name:
            raise ValueError("preset_name must be a non-empty string")
        if not isinstance(self.purpose, DeliveryPurpose):
            raise TypeError("purpose must be a DeliveryPurpose")
        if not isinstance(self.settings, DeliverySettings):
            raise TypeError("settings must be DeliverySettings")
        if not isinstance(self.requested_range, TimeRange):
            raise TypeError("requested_range must be a TimeRange")
        if not isinstance(self.summary, DeliveryProgramSummary):
            raise TypeError("summary must be a DeliveryProgramSummary")
        if type(self.program) is not ProgramEvaluationSuccess:
            raise TypeError("program must be an exact ProgramEvaluationSuccess")
        if not isinstance(self.plan, ExportPlan):
            raise TypeError("plan must be an ExportPlan")
        if self.plan.timeline_duration != self.requested_range.duration:
            raise ValueError(
                "plan duration must match the frozen delivery range"
            )
        if self.plan.program_start != self.requested_range.start:
            raise ValueError(
                "plan program_start must match the frozen delivery range"
            )
        media = tuple(self.media_requirements)
        if any(not isinstance(item, DeliveryMediaRequirement) for item in media):
            raise TypeError(
                "media_requirements must contain DeliveryMediaRequirement values"
            )
        cues = tuple(self.caption_cues)
        if any(not isinstance(cue, CaptionCue) for cue in cues):
            raise TypeError("caption_cues must contain CaptionCue values")
        object.__setattr__(self, "media_requirements", media)
        object.__setattr__(self, "caption_cues", cues)
        kinds = tuple(self.target_kinds)
        if (
            not kinds
            or any(not isinstance(kind, DeliveryTargetKind) for kind in kinds)
        ):
            raise TypeError(
                "target_kinds must contain at least one DeliveryTargetKind"
            )
        if len(set(kinds)) != len(kinds):
            raise ValueError("target_kinds must be unique")
        canonical = tuple(
            kind for kind in _TARGET_KIND_ORDER if kind in kinds
        )
        if kinds != canonical:
            raise ValueError(
                "target_kinds must use the canonical delivery order"
            )
        object.__setattr__(self, "target_kinds", kinds)
        has_video = DeliveryTargetKind.VIDEO in kinds
        has_sidecar = DeliveryTargetKind.CAPTION_SIDECAR in kinds
        if has_video:
            if not isinstance(self.video_target_path, str) or (
                not self.video_target_path
            ):
                raise ValueError(
                    "a video target requires a video target path"
                )
            if not isinstance(
                self.video_target_observation,
                LocalFileObservation,
            ):
                raise TypeError(
                    "video_target_observation must be a "
                    "LocalFileObservation"
                )
        elif (
            self.video_target_path is not None
            or self.video_target_observation is not None
        ):
            raise ValueError(
                "a request without a video target cannot carry video facts"
            )
        if has_sidecar:
            if not self.settings.delivers_sidecar:
                raise ValueError(
                    "a sidecar target requires a sidecar caption policy"
                )
            if self.sidecar_target_path is None:
                raise ValueError(
                    "a sidecar delivery requires a sidecar target path"
                )
            if not isinstance(
                self.sidecar_target_observation,
                LocalFileObservation,
            ):
                raise TypeError(
                    "a sidecar delivery requires a sidecar target "
                    "observation"
                )
            if not cues:
                raise ValueError(
                    "a sidecar delivery requires frozen caption cues"
                )
            if self.sidecar_target_path == self.video_target_path:
                raise ValueError(
                    "video and sidecar targets must be distinct files"
                )
        elif (
            self.sidecar_target_path is not None
            or self.sidecar_target_observation is not None
        ):
            raise ValueError(
                "a request without a sidecar cannot carry a sidecar target"
            )

    @property
    def is_range_delivery(self) -> bool:
        return self.requested_range.start > Time.zero() or (
            self.requested_range.end != self.summary.program_end
        )

    @property
    def expected_target_paths(self) -> tuple[str, ...]:
        paths: list[str] = []
        if self.video_target_path is not None:
            paths.append(self.video_target_path)
        if self.sidecar_target_path is not None:
            paths.append(self.sidecar_target_path)
        return tuple(paths)

    @property
    def requests_video(self) -> bool:
        return DeliveryTargetKind.VIDEO in self.target_kinds

    @property
    def requests_sidecar(self) -> bool:
        return DeliveryTargetKind.CAPTION_SIDECAR in self.target_kinds


@dataclass(frozen=True, slots=True)
class _CaptionFreeze:
    track_id: EntityId | None
    language: CaptionLanguage | None
    cues: tuple[CaptionCue, ...]


def _freeze_captions(
    project: Project,
    settings: DeliverySettings,
    requested_range: TimeRange,
) -> _CaptionFreeze:
    if not settings.burns_in_captions and not settings.delivers_sidecar:
        return _CaptionFreeze(None, None, ())
    track_id = project.sequence.main_caption_track_id
    track = None if track_id is None else project.timeline.get_track(track_id)
    caption = None if track is None else track.caption
    if caption is None:
        raise _delivery_error(
            DeliveryIssueCode.CAPTION_TRACK_REQUIRED,
            "Caption delivery requires an explicitly selected main "
            "Caption Track",
        )
    if not caption.cues:
        raise _delivery_error(
            DeliveryIssueCode.CAPTION_TRACK_EMPTY,
            "The main Caption Track has no cues to deliver",
            details={"track_id": track.id},
        )
    cues: list[CaptionCue] = []
    for cue in caption.cues:
        if not cue.timeline_range.overlaps(requested_range):
            continue
        start = max(cue.start, requested_range.start) - requested_range.start
        end = min(cue.end, requested_range.end) - requested_range.start
        if end <= start:
            continue
        cues.append(
            CaptionCue(
                cue.id,
                cue.text,
                TimeRange.from_start_end(start, end),
            )
        )
    if not cues and settings.delivers_sidecar:
        raise _delivery_error(
            DeliveryIssueCode.CAPTION_RANGE_EMPTY,
            "The frozen range covers no caption cue",
            details={"range_start": str(requested_range.start)},
        )
    return _CaptionFreeze(
        track.id,
        caption.language,
        tuple(cues),
    )


def evaluate_burn_in_blocker(
    project: Project,
    settings: DeliverySettings,
) -> str | None:
    """Observe whether the burn-in video target can run right now.

    A missing or unreliable caption font only blocks the picture path that
    would burn the main Caption Track in, and the same request can still deliver
    a textually valid SRT sidecar. This is therefore a **live environment
    observation**: it is evaluated for every start/redelivery of a requested
    video target and is never frozen into the delivery request, so a font that
    became available again can be used without changing the frozen Project,
    caption style, text, range, Program or target identity.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(settings, DeliverySettings):
        raise TypeError("settings must be a DeliverySettings")

    if not settings.burns_in_captions:
        return None
    readiness = evaluate_caption_burn_in(project)
    if readiness.ready:
        return None
    reason = readiness.reason
    if reason in (
        CaptionBurnInBlockReason.FONT_MISSING,
        CaptionBurnInBlockReason.GLYPH_MISSING,
        CaptionBurnInBlockReason.FONT_OBSERVER_UNAVAILABLE,
    ):
        return "export_caption_font_unavailable"
    if reason is CaptionBurnInBlockReason.EMPTY_TRACK:
        return "export_caption_no_cues"
    return "export_caption_no_main_track"


def _require_target_observation(
    path: str,
    observation: LocalFileObservation | None,
    *,
    kind: str,
) -> LocalFileObservation:
    if observation is None:
        raise _delivery_error(
            DeliveryIssueCode.TARGET_UNOBSERVED,
            "A delivery target must be observed before it can be frozen",
            path=path,
            details={"target_kind": kind},
        )
    if not isinstance(observation, LocalFileObservation):
        raise TypeError(
            "target observations must be LocalFileObservation values"
        )
    if Path(observation.canonical_path) != Path(path):
        raise _delivery_error(
            DeliveryIssueCode.TARGET_STALE,
            "The delivery target observation describes another path",
            path=path,
            details={"target_kind": kind},
        )
    issue = local_file_publication_issue(observation)
    if issue is not None:
        raise _delivery_error(
            DeliveryIssueCode.TARGET_STALE,
            "The delivery target changed after its confirmation",
            path=path,
            details={
                "target_kind": kind,
                "reason": issue.value,
            },
        )
    if observation.existed and not observation.is_regular_file:
        raise _delivery_error(
            DeliveryIssueCode.TARGET_INVALID,
            "An existing delivery target must be a regular file",
            path=path,
            details={"target_kind": kind},
        )
    return observation


@dataclass(frozen=True, slots=True)
class DeliveryPreview:
    """One fully validated delivery decision without any target observation."""

    requested_range: TimeRange
    summary: DeliveryProgramSummary
    plan: ExportPlan
    caption_track_id: EntityId | None
    caption_language: CaptionLanguage | None
    caption_cues: tuple[CaptionCue, ...]
    video_target_path: str
    sidecar_target_path: str | None
    burn_in_blocked_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.requested_range, TimeRange):
            raise TypeError("requested_range must be a TimeRange")
        if not isinstance(self.summary, DeliveryProgramSummary):
            raise TypeError("summary must be a DeliveryProgramSummary")
        if not isinstance(self.plan, ExportPlan):
            raise TypeError("plan must be an ExportPlan")
        cues = tuple(self.caption_cues)
        if any(not isinstance(cue, CaptionCue) for cue in cues):
            raise TypeError("caption_cues must contain CaptionCue values")
        object.__setattr__(self, "caption_cues", cues)
        if (
            not isinstance(self.video_target_path, str)
            or not self.video_target_path
        ):
            raise ValueError("video_target_path must be non-empty")


def preview_delivery_request(
    *,
    project: Project,
    program: ProgramEvaluationSuccess,
    settings: DeliverySettings,
    preset: DeliveryPreset,
    requested_range: DeliveryRange,
    layout: DeliveryTargetLayout,
    lut_library: LutLibrary | None = None,
) -> DeliveryPreview:
    """Validate one delivery and freeze its plan without touching targets."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    if not isinstance(settings, DeliverySettings):
        raise TypeError("settings must be DeliverySettings")
    if not isinstance(preset, DeliveryPreset):
        raise TypeError("preset must be a DeliveryPreset")
    if not isinstance(requested_range, DeliveryRange):
        raise TypeError("requested_range must be a DeliveryRange")
    if not isinstance(layout, DeliveryTargetLayout):
        raise TypeError("layout must be a DeliveryTargetLayout")
    assert_supported_settings(settings)
    if preset.settings != settings:
        raise _delivery_error(
            DeliveryIssueCode.PRESET_UNSUPPORTED_SETTINGS,
            "The delivery settings are not the preset's verified settings",
            details={"preset_id": preset.preset_id},
        )
    header = program.semantics.header
    if (
        program.correlation.project_id != project.id
        or program.correlation.sequence_id != project.sequence.id
        or program.correlation.graph_id != project.timeline.id
    ):
        raise _delivery_error(
            DeliveryIssueCode.PROGRAM_MISMATCH,
            "The frozen Program does not belong to the current Project",
        )
    summary = summarize_program(program)
    resolved = requested_range.resolve(header.edit_rate, header.eos)
    if isinstance(program.semantics, ProgramRangeSemantics):
        if program.semantics.requested_range != resolved:
            raise _delivery_error(
                DeliveryIssueCode.RANGE_PROGRAM_MISMATCH,
                "The frozen Program range does not match the requested range",
            )
    elif requested_range.scope is DeliveryRangeScope.EXPLICIT:
        raise _delivery_error(
            DeliveryIssueCode.RANGE_PROGRAM_MISMATCH,
            "An explicit range requires a range Program evaluation",
        )
    captions = _freeze_captions(project, settings, resolved)
    burn_in_blocked = evaluate_burn_in_blocker(project, settings)
    if burn_in_blocked is not None and not settings.delivers_sidecar:
        raise _delivery_error(
            DeliveryIssueCode.CAPTION_FONT_UNAVAILABLE,
            "Caption burn-in requires an available font with full "
            "glyph coverage",
            details={"reason": burn_in_blocked},
        )
    plan_preset_id = (
        ExportPresetId.PORTRAIT_1080P_V0_1
        if header.canvas_intent.canvas.height_pixels
        > header.canvas_intent.canvas.width_pixels
        else ExportPresetId.LANDSCAPE_1080P_V0_1
    )
    plan = build_export_plan(
        program,
        plan_preset_id,
        lut_library=lut_library,
        timeline_range=(
            None
            if requested_range.scope is DeliveryRangeScope.FULL
            else resolved
        ),
    )
    video_path = layout.video_path
    sidecar_path = layout.sidecar_path if settings.delivers_sidecar else None
    _reject_source_overlap(plan, video_path, "video")
    if sidecar_path is not None:
        _reject_source_overlap(plan, sidecar_path, "sidecar")
    if sidecar_path is not None and sidecar_path == video_path:
        raise _delivery_error(
            DeliveryIssueCode.TARGET_CONFLICT,
            "The delivery outputs must use distinct paths",
            path=video_path,
        )
    return DeliveryPreview(
        requested_range=resolved,
        summary=summary,
        plan=plan,
        caption_track_id=captions.track_id,
        caption_language=captions.language,
        caption_cues=captions.cues,
        video_target_path=video_path,
        sidecar_target_path=sidecar_path,
        burn_in_blocked_code=burn_in_blocked,
    )


def _resolve_target_kinds(
    settings: DeliverySettings,
    target_kinds: tuple[DeliveryTargetKind, ...] | None,
) -> tuple[DeliveryTargetKind, ...]:
    if target_kinds is None:
        requested = (DeliveryTargetKind.VIDEO,)
        if settings.delivers_sidecar:
            requested = requested + (DeliveryTargetKind.CAPTION_SIDECAR,)
        return requested
    if not isinstance(target_kinds, tuple) or not target_kinds:
        raise TypeError("target_kinds must be a non-empty tuple")
    for kind in target_kinds:
        if not isinstance(kind, DeliveryTargetKind):
            raise TypeError("target_kinds must contain DeliveryTargetKind")
    if len(set(target_kinds)) != len(target_kinds):
        raise ValueError("target_kinds must be unique")
    if (
        DeliveryTargetKind.CAPTION_SIDECAR in target_kinds
        and not settings.delivers_sidecar
    ):
        raise ValueError(
            "a sidecar target requires a sidecar caption policy"
        )
    return tuple(kind for kind in _TARGET_KIND_ORDER if kind in target_kinds)


def freeze_delivery_request(
    *,
    project: Project,
    program: ProgramEvaluationSuccess,
    settings: DeliverySettings,
    preset: DeliveryPreset,
    requested_range: DeliveryRange,
    layout: DeliveryTargetLayout,
    video_target_observation: LocalFileObservation | None = None,
    sidecar_target_observation: LocalFileObservation | None = None,
    tab_id: EntityId,
    session_id: EntityId,
    runtime_id: EntityId,
    runtime_generation: int,
    project_revision: int,
    project_name: str,
    project_dirty: bool,
    project_path: str | None,
    source_context_id: str | None = None,
    source_context_revision: int = 0,
    request_id: EntityId | None = None,
    lut_library: LutLibrary | None = None,
    target_kinds: tuple[DeliveryTargetKind, ...] | None = None,
) -> DeliveryFrozenRequest:
    """Freeze one delivery decision without touching Project or history."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    if not isinstance(settings, DeliverySettings):
        raise TypeError("settings must be DeliverySettings")
    if not isinstance(preset, DeliveryPreset):
        raise TypeError("preset must be a DeliveryPreset")
    if not isinstance(requested_range, DeliveryRange):
        raise TypeError("requested_range must be a DeliveryRange")
    if not isinstance(layout, DeliveryTargetLayout):
        raise TypeError("layout must be a DeliveryTargetLayout")
    preview = preview_delivery_request(
        project=project,
        program=program,
        settings=settings,
        preset=preset,
        requested_range=requested_range,
        layout=layout,
        lut_library=lut_library,
    )
    kinds = _resolve_target_kinds(settings, target_kinds)
    video_path = (
        preview.video_target_path
        if DeliveryTargetKind.VIDEO in kinds
        else None
    )
    video_observation = (
        None
        if video_path is None
        else _require_target_observation(
            video_path,
            video_target_observation,
            kind="video",
        )
    )
    sidecar_path = (
        preview.sidecar_target_path
        if DeliveryTargetKind.CAPTION_SIDECAR in kinds
        else None
    )
    sidecar_observation = (
        None
        if sidecar_path is None
        else _require_target_observation(
            sidecar_path,
            sidecar_target_observation,
            kind="sidecar",
        )
    )
    return DeliveryFrozenRequest(
        request_id=(
            f"delivery-{uuid4().hex}" if request_id is None else request_id
        ),
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project.id,
        sequence_id=project.sequence.id,
        timeline_id=project.timeline.id,
        project_revision=project_revision,
        project_name=project_name,
        project_dirty=project_dirty,
        project_path=project_path,
        project=project,
        source_context_id=(
            project.id if source_context_id is None else source_context_id
        ),
        source_context_revision=source_context_revision,
        preset_id=preset.preset_id,
        preset_name=preset.name,
        purpose=preset.purpose,
        settings=settings,
        requested_range=preview.requested_range,
        summary=preview.summary,
        program=program,
        plan=preview.plan,
        media_requirements=_media_requirements(preview.plan),
        caption_track_id=preview.caption_track_id,
        caption_language=preview.caption_language,
        caption_cues=preview.caption_cues,
        target_kinds=kinds,
        video_target_path=video_path,
        video_target_observation=video_observation,
        sidecar_target_path=sidecar_path,
        sidecar_target_observation=sidecar_observation,
    )


def _media_requirements(
    plan: ExportPlan,
) -> tuple[DeliveryMediaRequirement, ...]:
    requirements: list[DeliveryMediaRequirement] = []
    for request in plan.source_revision_requests:
        target: LocalSemanticMediaTarget = request.media_target
        for stream in request.streams:
            requirements.append(
                DeliveryMediaRequirement(
                    asset_id=stream.asset_id,
                    stream_id=stream.core_stream_id,
                    kind=stream.kind,
                    path=target.normalized_absolute_path,
                )
            )
    return tuple(requirements)


def _reject_source_overlap(
    plan: ExportPlan,
    target_path: str,
    kind: str,
) -> None:
    target = Path(target_path)
    for request in plan.source_revision_requests:
        source = Path(request.media_target.normalized_absolute_path)
        if os.path.normcase(str(source)) == os.path.normcase(str(target)):
            raise _delivery_error(
                DeliveryIssueCode.TARGET_CONFLICT,
                "A delivery target must not replace its source media",
                path=target_path,
                details={"target_kind": kind},
            )


def replace_delivery_targets(
    request: DeliveryFrozenRequest,
    *,
    layout: DeliveryTargetLayout,
    video_target_observation: LocalFileObservation | None,
    sidecar_target_observation: LocalFileObservation | None = None,
) -> DeliveryFrozenRequest:
    """Re-target one still-valid frozen request as a new task input.

    This never re-reads the current Project: it reuses the frozen Program,
    plan, settings, range and caption cues, and only replaces the target files
    and their fresh observations.
    """

    if not isinstance(request, DeliveryFrozenRequest):
        raise TypeError("request must be a DeliveryFrozenRequest")
    if not isinstance(layout, DeliveryTargetLayout):
        raise TypeError("layout must be a DeliveryTargetLayout")
    kinds = request.target_kinds
    video_path = (
        layout.video_path
        if DeliveryTargetKind.VIDEO in kinds
        else None
    )
    video_observation = (
        None
        if video_path is None
        else _require_target_observation(
            video_path,
            video_target_observation,
            kind="video",
        )
    )
    sidecar_path = (
        layout.sidecar_path
        if DeliveryTargetKind.CAPTION_SIDECAR in kinds
        else None
    )
    sidecar_observation = (
        None
        if sidecar_path is None
        else _require_target_observation(
            sidecar_path,
            sidecar_target_observation,
            kind="sidecar",
        )
    )
    if video_path is not None:
        _reject_source_overlap(request.plan, video_path, "video")
    if sidecar_path is not None:
        _reject_source_overlap(request.plan, sidecar_path, "sidecar")
    return replace(
        request,
        request_id=f"delivery-{uuid4().hex}",
        video_target_path=video_path,
        video_target_observation=video_observation,
        sidecar_target_path=sidecar_path,
        sidecar_target_observation=sidecar_observation,
    )


def refreeze_failed_targets(
    request: DeliveryFrozenRequest,
    *,
    kinds: tuple[DeliveryTargetKind, ...],
    layout: DeliveryTargetLayout,
    video_target_observation: LocalFileObservation | None = None,
    sidecar_target_observation: LocalFileObservation | None = None,
) -> DeliveryFrozenRequest:
    """Recover only the failed outputs of one frozen delivery version.

    The new request keeps the exact frozen Program, plan, range, settings and
    caption cues, and asks for a subset of the original target files. Targets
    that already published are not part of the new request, so no later run can
    silently overwrite them. Every selected target needs a fresh confirmation
    observation.
    """

    if not isinstance(request, DeliveryFrozenRequest):
        raise TypeError("request must be a DeliveryFrozenRequest")
    if not isinstance(layout, DeliveryTargetLayout):
        raise TypeError("layout must be a DeliveryTargetLayout")
    if not isinstance(kinds, tuple) or not kinds:
        raise TypeError("kinds must be a non-empty tuple")
    if any(not isinstance(kind, DeliveryTargetKind) for kind in kinds):
        raise TypeError("kinds must contain DeliveryTargetKind values")
    if len(set(kinds)) != len(kinds):
        raise ValueError("kinds must be unique")
    requested = tuple(kind for kind in _TARGET_KIND_ORDER if kind in kinds)
    if any(kind not in request.target_kinds for kind in requested):
        raise ValueError(
            "every recovered target must belong to the frozen request"
        )
    video_path = (
        layout.video_path
        if DeliveryTargetKind.VIDEO in requested
        else None
    )
    video_observation = (
        None
        if video_path is None
        else _require_target_observation(
            video_path,
            video_target_observation,
            kind="video",
        )
    )
    sidecar_path = (
        layout.sidecar_path
        if DeliveryTargetKind.CAPTION_SIDECAR in requested
        else None
    )
    sidecar_observation = (
        None
        if sidecar_path is None
        else _require_target_observation(
            sidecar_path,
            sidecar_target_observation,
            kind="sidecar",
        )
    )
    if video_path is not None:
        _reject_source_overlap(request.plan, video_path, "video")
    if sidecar_path is not None:
        _reject_source_overlap(request.plan, sidecar_path, "sidecar")
    return replace(
        request,
        request_id=f"delivery-{uuid4().hex}",
        target_kinds=requested,
        video_target_path=video_path,
        video_target_observation=video_observation,
        sidecar_target_path=sidecar_path,
        sidecar_target_observation=sidecar_observation,
    )


def delivery_target_layout_for(
    request: DeliveryFrozenRequest,
) -> DeliveryTargetLayout:
    """Return the target layout a frozen request already points at."""

    if not isinstance(request, DeliveryFrozenRequest):
        raise TypeError("request must be a DeliveryFrozenRequest")
    path = request.video_target_path or request.sidecar_target_path
    if path is None:
        raise ValueError("the frozen request has no target path")
    target = Path(path)
    return DeliveryTargetLayout(str(target.parent), target.stem)


__all__ = [
    "BUILTIN_DELIVERY_PRESETS",
    "CAPTION_DELIVERY_PRESET_ID",
    "DELIVERY_CONTRACT_VERSION",
    "DELIVERY_PRESET_CODEC_VERSION",
    "DELIVERY_REPORT_VERSION",
    "DELIVERY_SUMMARY_VERSION",
    "DeliveryAudioCodec",
    "DeliveryCaptionPolicy",
    "DeliveryColorTarget",
    "DeliveryContainer",
    "DeliveryFrozenRequest",
    "DeliveryIssueCode",
    "DeliveryMediaRequirement",
    "DeliveryPreset",
    "DeliveryPreview",
    "DeliveryPresetLibrary",
    "DeliveryPresetStore",
    "DeliveryProgramSummary",
    "DeliveryPurpose",
    "DeliveryRange",
    "DeliveryRangeScope",
    "DeliverySettings",
    "DeliveryTargetKind",
    "DeliveryTargetLayout",
    "DeliveryValidationError",
    "DeliveryVideoCodec",
    "DeliveryVideoQuality",
    "HIGH_QUALITY_MASTER_PRESET_ID",
    "REVIEW_SHARE_PRESET_ID",
    "assert_supported_settings",
    "decode_user_presets",
    "delivery_target_layout_for",
    "encode_user_presets",
    "evaluate_burn_in_blocker",
    "freeze_delivery_request",
    "preview_delivery_request",
    "refreeze_failed_targets",
    "replace_delivery_targets",
    "summarize_program",
]
