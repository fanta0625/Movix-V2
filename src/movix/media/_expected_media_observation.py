"""Private owner implementation for expected-media observation and comparison.

The package root explicitly exports the selected observation and comparison
values.  Core owns the persisted baseline and physical stream signature; this
module only freezes media observations, adapts existing probe values, and
compares them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from enum import Enum
from fractions import Fraction
from pathlib import Path
from stat import S_ISREG
from threading import Event
from typing import TypeAlias

from movix.core import (
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    PhysicalStreamSignature,
    StreamKind,
    VideoFrameRateMode,
)

from .color import VideoColorFacts
from .errors import MediaError, _media_error
from .probe import (
    CadenceProbeMode,
    MediaProbe,
    ProbedAudioStream,
    ProbedVideoStream,
    _MediaProbeCancelled,
    _UNSPECIFIED_PIXEL_ASPECT_RATIO,
    probe_local_media,
)


class MediaUriKind(str, Enum):
    PROJECT_RELATIVE = "project_relative"
    ABSOLUTE_LOCAL = "absolute_local"


@dataclass(frozen=True, slots=True)
class ExpectedMediaLocation:
    uri: str
    uri_kind: MediaUriKind
    resolved_location_key: str

    def __post_init__(self) -> None:
        _require_non_empty_string(self.uri, "uri")
        _require_uri_kind(self.uri_kind)
        _require_non_empty_string(
            self.resolved_location_key,
            "resolved_location_key",
        )


@dataclass(frozen=True, slots=True)
class MediaLocationObservation:
    requested_uri: str
    uri_kind: MediaUriKind
    resolved_location_key: str

    def __post_init__(self) -> None:
        _require_non_empty_string(self.requested_uri, "requested_uri")
        _require_uri_kind(self.uri_kind)
        _require_non_empty_string(
            self.resolved_location_key,
            "resolved_location_key",
        )


@dataclass(frozen=True, slots=True)
class ExpectedAssetMediaBaselineView:
    asset_id: str
    expected_location: ExpectedMediaLocation
    revision_signature: ExpectedMediaBaseline

    def __post_init__(self) -> None:
        _require_asset_id(self.asset_id)
        if not isinstance(self.expected_location, ExpectedMediaLocation):
            raise TypeError("expected_location must be an ExpectedMediaLocation")
        if not isinstance(self.revision_signature, ExpectedMediaBaseline):
            raise TypeError(
                "revision_signature must be an ExpectedMediaBaseline"
            )


class MediaObservationOutcome(str, Enum):
    OBSERVED = "observed"
    MISSING = "missing"
    OFFLINE = "offline"
    UNKNOWN = "unknown"
    FAILED = "failed"


class MediaObservationReason(str, Enum):
    UNSUPPORTED_LOCATOR = "unsupported_locator"
    TARGET_NOT_ADDRESSABLE_ON_HOST = "target_not_addressable_on_host"
    INVALID_LOCATION = "invalid_location"
    MEDIA_FILE_MISSING = "media_file_missing"
    MEDIA_ACCESS_DENIED = "media_access_denied"
    MEDIA_NOT_FILE = "media_not_file"
    MEDIA_OPEN_FAILED = "media_open_failed"
    MEDIA_PROBE_FAILED = "media_probe_failed"
    MEDIA_DEPENDENCY_MISSING = "media_dependency_missing"
    OBSERVATION_CHANGED = "observation_changed"
    CADENCE_EVIDENCE_INCOMPLETE = "cadence_evidence_incomplete"


_OBSERVATION_REASONS_BY_OUTCOME = {
    MediaObservationOutcome.MISSING: frozenset(
        {MediaObservationReason.MEDIA_FILE_MISSING}
    ),
    MediaObservationOutcome.OFFLINE: frozenset(
        {
            MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST,
            MediaObservationReason.MEDIA_ACCESS_DENIED,
            MediaObservationReason.MEDIA_NOT_FILE,
        }
    ),
    MediaObservationOutcome.UNKNOWN: frozenset(
        {
            MediaObservationReason.UNSUPPORTED_LOCATOR,
            MediaObservationReason.INVALID_LOCATION,
            MediaObservationReason.MEDIA_DEPENDENCY_MISSING,
        }
    ),
    MediaObservationOutcome.FAILED: frozenset(
        {
            MediaObservationReason.MEDIA_OPEN_FAILED,
            MediaObservationReason.MEDIA_PROBE_FAILED,
            MediaObservationReason.OBSERVATION_CHANGED,
            MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE,
        }
    ),
}


@dataclass(frozen=True, slots=True)
class ObservedVideoStreamColor:
    """Fresh physical color facts for one observed video Stream.

    Empty color evidence is represented by an absent item, never by assumed
    BT.709 facts. Consumers that require reliable Program color admission treat
    an absent item as blocked.
    """

    container_stream_index: int
    format_stream_id: int | None
    facts: VideoColorFacts

    def __post_init__(self) -> None:
        if (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise ValueError("container_stream_index must be a non-negative int")
        if self.format_stream_id is not None and (
            isinstance(self.format_stream_id, bool)
            or not isinstance(self.format_stream_id, int)
        ):
            raise TypeError("format_stream_id must be an int or None")
        if not isinstance(self.facts, VideoColorFacts):
            raise TypeError("facts must be VideoColorFacts")


@dataclass(frozen=True, slots=True)
class ObservedVideoStreamDecodeFacts:
    """Header-only decode complexity facts of one observed video stream.

    Runtime observation values only: they explain the import-time proxy
    prediction and the Preview decode backend decision. They are never stored in
    the Project, history or the persistent media baseline, and every field may
    be unknown when the container does not describe it.
    """

    container_stream_index: int
    format_stream_id: int | None
    codec: str | None = None
    bit_depth: int | None = None
    chroma_subsampling: str | None = None
    declared_frame_rate: Fraction | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise ValueError("container_stream_index must be a non-negative int")
        if self.format_stream_id is not None and (
            isinstance(self.format_stream_id, bool)
            or not isinstance(self.format_stream_id, int)
        ):
            raise TypeError("format_stream_id must be an int or None")
        for name in ("codec", "chroma_subsampling"):
            value = getattr(self, name)
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be a non-empty string or None")
        if self.bit_depth is not None and (
            isinstance(self.bit_depth, bool)
            or not isinstance(self.bit_depth, int)
            or self.bit_depth <= 0
        ):
            raise ValueError("bit_depth must be a positive int or None")
        if self.declared_frame_rate is not None and (
            not isinstance(self.declared_frame_rate, Fraction)
            or isinstance(self.declared_frame_rate, bool)
            or self.declared_frame_rate <= 0
        ):
            raise ValueError(
                "declared_frame_rate must be a positive Fraction or None"
            )


@dataclass(frozen=True, slots=True)
class AssetObservedMedia:
    asset_id: str
    location: MediaLocationObservation
    revision_signature: ExpectedMediaBaseline
    video_color: tuple[ObservedVideoStreamColor, ...] = ()
    video_decode_facts: tuple[ObservedVideoStreamDecodeFacts, ...] = ()
    outcome: MediaObservationOutcome = field(
        init=False,
        default=MediaObservationOutcome.OBSERVED,
    )

    def __post_init__(self) -> None:
        _require_asset_id(self.asset_id)
        if not isinstance(self.location, MediaLocationObservation):
            raise TypeError("location must be a MediaLocationObservation")
        if not isinstance(self.revision_signature, ExpectedMediaBaseline):
            raise TypeError(
                "revision_signature must be an ExpectedMediaBaseline"
            )
        if not isinstance(self.video_color, tuple) or any(
            not isinstance(item, ObservedVideoStreamColor)
            for item in self.video_color
        ):
            raise TypeError(
                "video_color must be a tuple of ObservedVideoStreamColor"
            )
        indexes = tuple(item.container_stream_index for item in self.video_color)
        if indexes != tuple(sorted(indexes)) or len(indexes) != len(set(indexes)):
            raise ValueError(
                "video_color stream indexes must be unique and ascending"
            )
        if not isinstance(self.video_decode_facts, tuple) or any(
            not isinstance(item, ObservedVideoStreamDecodeFacts)
            for item in self.video_decode_facts
        ):
            raise TypeError(
                "video_decode_facts must be a tuple of "
                "ObservedVideoStreamDecodeFacts"
            )
        decode_indexes = tuple(
            item.container_stream_index for item in self.video_decode_facts
        )
        if decode_indexes != tuple(sorted(decode_indexes)) or len(
            decode_indexes
        ) != len(set(decode_indexes)):
            raise ValueError(
                "video_decode_facts stream indexes must be unique and ascending"
            )


@dataclass(frozen=True, slots=True)
class AssetUnavailableMedia:
    asset_id: str
    location: MediaLocationObservation | None
    outcome: MediaObservationOutcome
    reason: MediaObservationReason

    def __post_init__(self) -> None:
        _require_asset_id(self.asset_id)
        if self.location is not None and not isinstance(
            self.location,
            MediaLocationObservation,
        ):
            raise TypeError("location must be a MediaLocationObservation or None")
        if not isinstance(self.outcome, MediaObservationOutcome):
            raise TypeError("outcome must be a MediaObservationOutcome")
        if self.outcome not in (
            MediaObservationOutcome.MISSING,
            MediaObservationOutcome.OFFLINE,
        ):
            raise ValueError("unavailable media must be missing or offline")
        _require_reason_for_outcome(self.outcome, self.reason)


@dataclass(frozen=True, slots=True)
class AssetUnresolvedMedia:
    asset_id: str
    location: MediaLocationObservation | None
    outcome: MediaObservationOutcome
    reason: MediaObservationReason

    def __post_init__(self) -> None:
        _require_asset_id(self.asset_id)
        if self.location is not None and not isinstance(
            self.location,
            MediaLocationObservation,
        ):
            raise TypeError("location must be a MediaLocationObservation or None")
        if not isinstance(self.outcome, MediaObservationOutcome):
            raise TypeError("outcome must be a MediaObservationOutcome")
        if self.outcome not in (
            MediaObservationOutcome.UNKNOWN,
            MediaObservationOutcome.FAILED,
        ):
            raise ValueError("unresolved media must be unknown or failed")
        _require_reason_for_outcome(self.outcome, self.reason)


AssetMediaObservation: TypeAlias = (
    AssetObservedMedia | AssetUnavailableMedia | AssetUnresolvedMedia
)


class MediaComparisonPurpose(str, Enum):
    CONSUMPTION = "consumption"
    RELINK_CANDIDATE = "relink_candidate"


class MediaBaselineMismatchCode(str, Enum):
    CONTENT_IDENTITY_CHANGED = "content_identity_changed"
    FILE_REVISION_CHANGED = "file_revision_changed"
    STREAM_SET_CHANGED = "stream_set_changed"
    STREAM_FACT_CHANGED = "stream_fact_changed"
    LOCATION_EXPECTATION_CHANGED = "location_expectation_changed"


_MISMATCH_ORDER = tuple(MediaBaselineMismatchCode)


@dataclass(frozen=True, slots=True)
class MediaBaselineUnverified:
    asset_id: str
    purpose: MediaComparisonPurpose
    mismatches: tuple[()] = ()

    def __post_init__(self) -> None:
        _require_asset_id(self.asset_id)
        _require_purpose(self.purpose)
        if self.mismatches != ():
            raise ValueError("unverified comparison cannot contain mismatches")


@dataclass(frozen=True, slots=True)
class MediaBaselineMatch:
    asset_id: str
    purpose: MediaComparisonPurpose
    mismatches: tuple[()] = ()

    def __post_init__(self) -> None:
        _require_asset_id(self.asset_id)
        _require_purpose(self.purpose)
        if self.mismatches != ():
            raise ValueError("matching comparison cannot contain mismatches")


@dataclass(frozen=True, slots=True)
class MediaBaselineChanged:
    asset_id: str
    purpose: MediaComparisonPurpose
    mismatches: tuple[MediaBaselineMismatchCode, ...]

    def __post_init__(self) -> None:
        _require_asset_id(self.asset_id)
        _require_purpose(self.purpose)
        mismatches = tuple(self.mismatches)
        if not mismatches or any(
            not isinstance(value, MediaBaselineMismatchCode)
            for value in mismatches
        ):
            raise ValueError(
                "changed comparison must contain unique mismatch codes"
            )
        if len(mismatches) != len(set(mismatches)):
            raise ValueError("changed comparison mismatch codes must be unique")
        if mismatches != tuple(
            value for value in _MISMATCH_ORDER if value in mismatches
        ):
            raise ValueError("changed comparison mismatch codes are not canonical")
        object.__setattr__(self, "mismatches", mismatches)


MediaBaselineComparison: TypeAlias = (
    MediaBaselineUnverified | MediaBaselineMatch | MediaBaselineChanged
)


def adapt_probe_to_expected_media_baseline(
    probe: MediaProbe,
    *,
    file_identity: str | None,
    size_bytes: int,
    modified_time_ns: int,
) -> ExpectedMediaBaseline:
    """Adapt the existing normalized probe to the Core baseline value."""
    if not isinstance(probe, MediaProbe):
        raise TypeError("probe must be a MediaProbe")
    if file_identity is not None and (
        not isinstance(file_identity, str) or not file_identity
    ):
        raise TypeError("file_identity must be None or a non-empty string")
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int):
        raise TypeError("size_bytes must be an integer")
    if size_bytes < 0:
        raise _baseline_probe_error("size_bytes must be non-negative")
    if isinstance(modified_time_ns, bool) or not isinstance(modified_time_ns, int):
        raise TypeError("modified_time_ns must be an integer")

    streams = tuple(probe.streams)
    indexes = tuple(stream.container_stream_index for stream in streams)
    if indexes != tuple(sorted(indexes)) or len(indexes) != len(set(indexes)):
        raise _baseline_probe_error(
            "physical stream indexes must be unique and strictly ascending"
        )

    physical_streams = tuple(_adapt_stream(stream) for stream in streams)
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity=file_identity,
        size_bytes=size_bytes,
        modified_time_ns=modified_time_ns,
        physical_streams=physical_streams,
    )


def observe_media_target(
    asset_id: str,
    target: LocalSemanticMediaTarget,
    *,
    location: MediaLocationObservation | None,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.NONE,
    cancel_event: Event | None = None,
) -> AssetMediaObservation:
    """Observe one exact semantic target without mutating Core state."""
    _require_asset_id(asset_id)
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("target must be a LocalSemanticMediaTarget")
    if location is not None and not isinstance(
        location,
        MediaLocationObservation,
    ):
        raise TypeError("location must be a MediaLocationObservation or None")
    if cancel_event is not None and not isinstance(cancel_event, Event):
        raise TypeError("cancel_event must be an Event or None")
    if cancel_event is not None and cancel_event.is_set():
        raise _MediaProbeCancelled()

    if (
        location is None
        or location.resolved_location_key != target.resolved_location_key
    ):
        return AssetUnresolvedMedia(
            asset_id,
            location,
            MediaObservationOutcome.UNKNOWN,
            MediaObservationReason.INVALID_LOCATION,
        )
    if target.path_flavor is not _current_host_path_flavor():
        return AssetUnavailableMedia(
            asset_id,
            location,
            MediaObservationOutcome.OFFLINE,
            MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST,
        )
    path = Path(target.normalized_absolute_path)
    if cancel_event is not None and cancel_event.is_set():
        raise _MediaProbeCancelled()
    try:
        before = path.stat()
    except OSError as error:
        return _observation_error_result(asset_id, location, error)
    if not S_ISREG(before.st_mode):
        return AssetUnavailableMedia(
            asset_id,
            location,
            MediaObservationOutcome.OFFLINE,
            MediaObservationReason.MEDIA_NOT_FILE,
        )

    try:
        probe = probe_local_media(
            path,
            cadence_probe_mode=cadence_probe_mode,
            cancel_event=cancel_event,
        )
    except MediaError as error:
        after = _try_stat(path)
        if after is not None and media_file_revision_changed(before, after):
            return _observation_changed_result(asset_id, location)
        return _media_error_result(asset_id, location, error)

    if cancel_event is not None and cancel_event.is_set():
        raise _MediaProbeCancelled()

    if cadence_probe_mode is CadenceProbeMode.FULL_SCAN and any(
        isinstance(stream, ProbedVideoStream)
        and stream.frame_rate_mode is VideoFrameRateMode.UNKNOWN
        for stream in probe.streams
    ):
        return AssetUnresolvedMedia(
            asset_id,
            location,
            MediaObservationOutcome.FAILED,
            MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE,
        )

    if cancel_event is not None and cancel_event.is_set():
        raise _MediaProbeCancelled()

    try:
        after = path.stat()
    except OSError:
        return _observation_changed_result(asset_id, location)
    if media_file_revision_changed(before, after):
        return _observation_changed_result(asset_id, location)

    try:
        baseline = adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(after),
            size_bytes=after.st_size,
            modified_time_ns=after.st_mtime_ns,
        )
    except MediaError as error:
        return _media_error_result(asset_id, location, error)
    except (TypeError, ValueError) as error:
        raise _baseline_probe_error(str(error)) from error
    video_color = tuple(
        ObservedVideoStreamColor(
            stream.container_stream_index,
            stream.format_stream_id,
            stream.color,
        )
        for stream in probe.streams
        if isinstance(stream, ProbedVideoStream)
    )
    video_decode_facts = tuple(
        ObservedVideoStreamDecodeFacts(
            stream.container_stream_index,
            stream.format_stream_id,
            codec=stream.codec,
            bit_depth=stream.bit_depth,
            chroma_subsampling=stream.chroma_subsampling,
            declared_frame_rate=stream.declared_frame_rate,
        )
        for stream in probe.streams
        if isinstance(stream, ProbedVideoStream)
    )
    for entry in video_color:
        if (
            entry.facts.media_size_bytes,
            entry.facts.media_modified_time_ns,
        ) != (after.st_size, after.st_mtime_ns):
            return _observation_changed_result(asset_id, location)
    return AssetObservedMedia(
        asset_id,
        location,
        baseline,
        video_color,
        video_decode_facts,
    )


def compare_media_revision_signatures(
    expected: ExpectedAssetMediaBaselineView | None,
    observation: AssetMediaObservation,
    *,
    purpose: MediaComparisonPurpose,
) -> MediaBaselineComparison | None:
    """Compare frozen location and Core baseline values without performing I/O."""
    _require_purpose(purpose)
    if not isinstance(
        observation,
        (AssetObservedMedia, AssetUnavailableMedia, AssetUnresolvedMedia),
    ):
        raise TypeError("observation must be a closed AssetMediaObservation")
    if expected is not None and not isinstance(
        expected,
        ExpectedAssetMediaBaselineView,
    ):
        raise TypeError(
            "expected must be an ExpectedAssetMediaBaselineView or None"
        )
    if expected is not None and expected.asset_id != observation.asset_id:
        raise ValueError("expected and observation asset_id must match")
    if not isinstance(observation, AssetObservedMedia):
        return None
    if expected is None:
        return MediaBaselineUnverified(observation.asset_id, purpose)

    expected_signature = expected.revision_signature
    observed_signature = observation.revision_signature
    mismatches: list[MediaBaselineMismatchCode] = []
    if expected_signature.file_identity != observed_signature.file_identity:
        mismatches.append(MediaBaselineMismatchCode.CONTENT_IDENTITY_CHANGED)
    if (
        expected_signature.size_bytes != observed_signature.size_bytes
        or expected_signature.modified_time_ns
        != observed_signature.modified_time_ns
    ):
        mismatches.append(MediaBaselineMismatchCode.FILE_REVISION_CHANGED)

    expected_by_index = {
        stream.container_stream_index: stream
        for stream in expected_signature.physical_streams
    }
    observed_by_index = {
        stream.container_stream_index: stream
        for stream in observed_signature.physical_streams
    }
    if set(expected_by_index) != set(observed_by_index):
        mismatches.append(MediaBaselineMismatchCode.STREAM_SET_CHANGED)
    common_indexes = set(expected_by_index).intersection(observed_by_index)
    if any(
        not _physical_stream_signatures_match(
            expected_by_index[index],
            observed_by_index[index],
        )
        for index in common_indexes
    ):
        mismatches.append(MediaBaselineMismatchCode.STREAM_FACT_CHANGED)
    if not _locations_equal(expected.expected_location, observation.location):
        mismatches.append(
            MediaBaselineMismatchCode.LOCATION_EXPECTATION_CHANGED
        )

    if not mismatches:
        return MediaBaselineMatch(observation.asset_id, purpose)
    return MediaBaselineChanged(
        observation.asset_id,
        purpose,
        tuple(value for value in _MISMATCH_ORDER if value in mismatches),
    )


def _physical_stream_signatures_match(
    expected: PhysicalStreamSignature,
    observed: PhysicalStreamSignature,
) -> bool:
    """Compare one persisted stream signature with a fresh observation.

    A quick index proves no cadence at all: its video ``frame_rate_mode`` is
    ``unknown`` and ``frame_rate`` is ``None``. Unproven cadence can never
    contradict a proven one, so the cadence fields are excluded from that
    comparison; every other physical fact (identity, timing, display, raster,
    pixel aspect, sample rate, channel count) must still be identical. A
    proven cadence on both sides, or on the persisted side only, is always
    compared exactly.
    """

    if expected == observed:
        return True
    if (
        observed.frame_rate_mode is VideoFrameRateMode.UNKNOWN
        and observed.frame_rate is None
    ):
        return replace(
            observed,
            frame_rate_mode=expected.frame_rate_mode,
            frame_rate=expected.frame_rate,
        ) == expected
    return False


def _adapt_stream(stream: object) -> PhysicalStreamSignature:
    if isinstance(stream, ProbedVideoStream):
        if stream.time_base is None:
            raise _baseline_probe_error(
                "video stream time_base is unavailable",
                stream.container_stream_index,
            )
        for field_name, value in (
            ("coded_width_pixels", stream.coded_width_pixels),
            ("coded_height_pixels", stream.coded_height_pixels),
        ):
            if value is None:
                raise _baseline_probe_error(
                    f"video stream {field_name} is unavailable",
                    stream.container_stream_index,
                )
        # An unspecified container sample aspect ratio is normalized to
        # explicit square pixels; only a truly unreadable coded raster blocks.
        pixel_aspect_ratio = stream.pixel_aspect_ratio
        if pixel_aspect_ratio is None:
            pixel_aspect_ratio = _UNSPECIFIED_PIXEL_ASPECT_RATIO
        return PhysicalStreamSignature(
            container_stream_index=stream.container_stream_index,
            format_stream_id=stream.format_stream_id,
            kind=StreamKind.VIDEO,
            time_base=stream.time_base,
            first_presentation_time=stream.first_presentation_time,
            presentation_offset=stream.presentation_offset,
            duration=stream.duration,
            frame_rate_mode=stream.frame_rate_mode,
            frame_rate=stream.frame_rate,
            display_transform=stream.display_transform,
            coded_width_pixels=stream.coded_width_pixels,
            coded_height_pixels=stream.coded_height_pixels,
            pixel_aspect_ratio=pixel_aspect_ratio,
            sample_rate=None,
        )
    if isinstance(stream, ProbedAudioStream):
        if stream.time_base is None:
            raise _baseline_probe_error(
                "audio stream time_base is unavailable",
                stream.container_stream_index,
            )
        if stream.sample_rate is None:
            raise _baseline_probe_error(
                "audio stream sample_rate is unavailable",
                stream.container_stream_index,
            )
        return PhysicalStreamSignature(
            container_stream_index=stream.container_stream_index,
            format_stream_id=stream.format_stream_id,
            kind=StreamKind.AUDIO,
            time_base=stream.time_base,
            first_presentation_time=stream.first_presentation_time,
            presentation_offset=stream.presentation_offset,
            duration=stream.duration,
            frame_rate_mode=None,
            frame_rate=None,
            display_transform=None,
            coded_width_pixels=None,
            coded_height_pixels=None,
            pixel_aspect_ratio=None,
            sample_rate=stream.sample_rate,
            channel_count=stream.channel_count,
        )
    raise _baseline_probe_error("probe contains an unsupported stream value")


def _locations_equal(
    expected: ExpectedMediaLocation,
    observed: MediaLocationObservation,
) -> bool:
    return (
        expected.uri == observed.requested_uri
        and expected.uri_kind is observed.uri_kind
        and expected.resolved_location_key == observed.resolved_location_key
    )


def _observation_error_result(
    asset_id: str,
    location: MediaLocationObservation,
    error: OSError,
) -> AssetMediaObservation:
    if isinstance(error, FileNotFoundError):
        return AssetUnavailableMedia(
            asset_id,
            location,
            MediaObservationOutcome.MISSING,
            MediaObservationReason.MEDIA_FILE_MISSING,
        )
    if isinstance(error, PermissionError):
        return AssetUnavailableMedia(
            asset_id,
            location,
            MediaObservationOutcome.OFFLINE,
            MediaObservationReason.MEDIA_ACCESS_DENIED,
        )
    return AssetUnresolvedMedia(
        asset_id,
        location,
        MediaObservationOutcome.FAILED,
        MediaObservationReason.MEDIA_OPEN_FAILED,
    )


def _media_error_result(
    asset_id: str,
    location: MediaLocationObservation,
    error: MediaError,
) -> AssetMediaObservation:
    if error.code == "media_file_missing":
        return AssetUnavailableMedia(
            asset_id,
            location,
            MediaObservationOutcome.MISSING,
            MediaObservationReason.MEDIA_FILE_MISSING,
        )
    if error.code in ("media_access_denied", "media_not_file"):
        reason = (
            MediaObservationReason.MEDIA_ACCESS_DENIED
            if error.code == "media_access_denied"
            else MediaObservationReason.MEDIA_NOT_FILE
        )
        return AssetUnavailableMedia(
            asset_id,
            location,
            MediaObservationOutcome.OFFLINE,
            reason,
        )
    if error.code == "media_dependency_missing":
        return AssetUnresolvedMedia(
            asset_id,
            location,
            MediaObservationOutcome.UNKNOWN,
            MediaObservationReason.MEDIA_DEPENDENCY_MISSING,
        )
    if error.code == "cadence_evidence_incomplete":
        return AssetUnresolvedMedia(
            asset_id,
            location,
            MediaObservationOutcome.FAILED,
            MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE,
        )
    reason = (
        MediaObservationReason.MEDIA_OPEN_FAILED
        if error.code == "media_open_failed"
        else MediaObservationReason.MEDIA_PROBE_FAILED
    )
    return AssetUnresolvedMedia(
        asset_id,
        location,
        MediaObservationOutcome.FAILED,
        reason,
    )


def _observation_changed_result(
    asset_id: str,
    location: MediaLocationObservation,
) -> AssetUnresolvedMedia:
    return AssetUnresolvedMedia(
        asset_id,
        location,
        MediaObservationOutcome.FAILED,
        MediaObservationReason.OBSERVATION_CHANGED,
    )


def _try_stat(path: Path):
    try:
        return path.stat()
    except OSError:
        return None


def media_file_identity(stat_result: object) -> str | None:
    """Return the opaque physical file identity of one ``stat`` result.

    This is the one translation from a platform ``stat`` result to the
    ``file_identity`` string of an expected-media baseline: the observed device
    and inode numbers, or ``None`` when the platform does not provide them as
    integers.  A missing identity stays a fact of its own (two missing
    identities are equal, a missing and a present one are not), so no consumer
    may substitute a path, a name or a timestamp for it.  Every observer,
    sampling, decode-source, export-revision and import-review check reads the
    identity through here, so none of them can drift into a second format.
    """

    device = getattr(stat_result, "st_dev", None)
    inode = getattr(stat_result, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"


def media_file_revision_changed(before: object, after: object) -> bool:
    """Report whether a physical file changed between two ``stat`` results.

    A result that is no longer a regular file, or one whose size, modification
    time or physical identity differs, is a revision change.  Callers keep
    their own reaction to that fact (a discarded cache entry, a typed media
    failure, a blocked publication or a lower-frequency re-observation).
    """

    return (
        not S_ISREG(getattr(after, "st_mode"))
        or getattr(before, "st_size") != getattr(after, "st_size")
        or getattr(before, "st_mtime_ns") != getattr(after, "st_mtime_ns")
        or media_file_identity(before) != media_file_identity(after)
    )


def _current_host_path_flavor():
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _baseline_probe_error(
    message: str,
    stream_index: int | None = None,
) -> MediaError:
    return _media_error(
        "media_probe_failed",
        message,
        container_stream_index=stream_index,
    )


def _require_asset_id(value: object) -> None:
    _require_non_empty_string(value, "asset_id")


def _require_non_empty_string(value: object, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def _require_uri_kind(value: object) -> None:
    if not isinstance(value, MediaUriKind):
        raise TypeError("uri kind must be a MediaUriKind")


def _require_purpose(value: object) -> None:
    if not isinstance(value, MediaComparisonPurpose):
        raise TypeError("purpose must be a MediaComparisonPurpose")


def _require_reason_for_outcome(
    outcome: MediaObservationOutcome,
    reason: object,
) -> None:
    if not isinstance(reason, MediaObservationReason):
        raise TypeError("reason must be a MediaObservationReason")
    if reason not in _OBSERVATION_REASONS_BY_OUTCOME[outcome]:
        raise ValueError(
            f"reason {reason.value!r} is invalid for outcome {outcome.value!r}"
        )
