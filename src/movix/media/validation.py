"""Provisional and finalized media evidence adaptation.

Owner: ``movix.media``. Import commits *quick* facts (container index, stream
table, timing, display and the declared header rate) and the owner persists
them as ``FULL_SCAN_PENDING``; the background full verification later replaces
those facts with the proven full-scan cadence and baseline in one Project
transaction. Nothing in this module performs I/O or mutates a Project.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from movix.core import (
    Asset,
    AssetStream,
    AudioStream,
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    MediaValidationFailure,
    MediaValidationRecord,
    PhysicalStreamSignature,
    StreamKind,
    VideoFrameRateMode,
    VideoStream,
)

from ._expected_media_observation import (
    AssetMediaObservation,
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    MediaObservationReason,
)
from .errors import _media_error
from .probe import CadenceProbeMode, MediaProbe, ProbedVideoStream


_DECLARED_RATE_DIAGNOSTIC = "header_frame_rate_candidates"
_DECLARED_RATE_PREFERENCE = ("average_rate", "base_rate", "guessed_rate")


@dataclass(frozen=True, slots=True)
class FinalizedAssetMedia:
    """The exact full-scan Stream facts and baseline one finalize publishes."""

    streams: tuple[AssetStream, ...]
    expected_media_baseline: ExpectedMediaBaseline

    def __post_init__(self) -> None:
        if not isinstance(self.streams, tuple) or not self.streams:
            raise TypeError("streams must be a non-empty tuple")
        if any(
            not isinstance(stream, (VideoStream, AudioStream))
            for stream in self.streams
        ):
            raise TypeError("streams must contain AssetStream values")
        if not isinstance(self.expected_media_baseline, ExpectedMediaBaseline):
            raise TypeError(
                "expected_media_baseline must be an ExpectedMediaBaseline"
            )


def probe_declared_frame_rate(probe: MediaProbe) -> FrameRate | None:
    """The container-declared video rate from the quick index, never a proof.

    The value is only a header/Stream declaration used to decide the
    source/Timeline conform of a provisional placement. It is never persisted
    as a Stream cadence: a provisional Asset's Streams stay
    ``VideoFrameRateMode.UNKNOWN``.

    When several video Streams declare different candidates there is no single
    Asset-level declaration, so the result is ``None`` instead of picking one.
    """

    if not isinstance(probe, MediaProbe):
        raise TypeError("probe must be a MediaProbe")
    declared: list[FrameRate] = []
    for stream in probe.streams:
        if not isinstance(stream, ProbedVideoStream):
            continue
        candidate = _declared_rate_for_stream(probe, stream)
        if candidate is not None:
            declared.append(candidate)
    if not declared:
        return None
    first = declared[0]
    if any(value != first for value in declared[1:]):
        return None
    return first


def import_media_validation(probe: MediaProbe) -> MediaValidationRecord:
    """Derive the persisted evidence level of a freshly imported probe."""

    if not isinstance(probe, MediaProbe):
        raise TypeError("probe must be a MediaProbe")
    if probe.cadence_probe_mode is CadenceProbeMode.FULL_SCAN:
        if all(
            not isinstance(stream, ProbedVideoStream)
            or stream.frame_rate_mode is not VideoFrameRateMode.UNKNOWN
            for stream in probe.streams
        ):
            return MediaValidationRecord()
    return MediaValidationRecord.pending(
        probe_declared_frame_rate(probe)
    )


def finalize_asset_media(
    asset: Asset,
    observation: AssetMediaObservation,
) -> FinalizedAssetMedia:
    """Adapt one fresh full observation to the exact finalized Asset facts.

    Every persisted Stream must be found by its saved physical binding; a
    missing or contradictory binding fails the whole verification instead of
    falling back to another same-kind Stream. Video cadence must be *observed*
    (``constant`` or ``variable``), never inferred from a header candidate.
    """

    if not isinstance(asset, Asset):
        raise TypeError("asset must be an Asset")
    if not isinstance(observation, AssetObservedMedia):
        raise _media_error(
            "media_probe_failed",
            "A finalized Asset requires a complete observed media result",
        )
    baseline = observation.revision_signature
    by_index = {
        signature.container_stream_index: signature
        for signature in baseline.physical_streams
    }
    streams: list[AssetStream] = []
    for stream in asset.streams:
        binding = stream.binding
        if binding is None:
            raise _media_error(
                "media_binding_missing",
                "A verified Asset Stream requires a physical binding",
            )
        signature = by_index.get(binding.container_stream_index)
        if signature is None:
            raise _media_error(
                "media_binding_index_missing",
                "Fresh observation has no Stream for the saved binding index",
                container_stream_index=binding.container_stream_index,
            )
        _validate_binding(binding, signature)
        if isinstance(stream, VideoStream):
            if signature.frame_rate_mode is VideoFrameRateMode.UNKNOWN:
                raise _media_error(
                    "cadence_evidence_incomplete",
                    "Full scan did not observe video cadence",
                    container_stream_index=binding.container_stream_index,
                )
            streams.append(
                VideoStream(
                    id=stream.id,
                    duration=signature.duration,
                    presentation_offset=signature.presentation_offset,
                    frame_rate=signature.frame_rate,
                    frame_rate_mode=signature.frame_rate_mode,
                    display_transform=(
                        signature.display_transform
                        if signature.display_transform is not None
                        else stream.display_transform
                    ),
                    binding=stream.binding,
                    metadata=stream.metadata,
                )
            )
        else:
            streams.append(
                AudioStream(
                    id=stream.id,
                    duration=signature.duration,
                    presentation_offset=signature.presentation_offset,
                    sample_rate=(
                        signature.sample_rate
                        if signature.sample_rate is not None
                        else stream.sample_rate
                    ),
                    binding=stream.binding,
                    metadata=stream.metadata,
                )
            )
    return FinalizedAssetMedia(tuple(streams), baseline)


def quick_evidence_is_consistent(
    quick: ExpectedMediaBaseline | None,
    full: ExpectedMediaBaseline,
) -> bool:
    """Whether a full baseline still describes the quick-indexed file.

    The quick index has no proven cadence, so the cadence fields are the only
    ones a full scan may legitimately differ in. Identity, size, modification
    time and every other Stream fact must be identical; otherwise the file or
    its Stream set changed while verifying and the observation is stale.
    """

    if quick is None:
        return True
    if not isinstance(quick, ExpectedMediaBaseline):
        raise TypeError("quick must be an ExpectedMediaBaseline or None")
    if not isinstance(full, ExpectedMediaBaseline):
        raise TypeError("full must be an ExpectedMediaBaseline")
    if (
        quick.file_identity != full.file_identity
        or quick.size_bytes != full.size_bytes
        or quick.modified_time_ns != full.modified_time_ns
    ):
        return False
    quick_by_index = {
        signature.container_stream_index: signature
        for signature in quick.physical_streams
    }
    full_by_index = {
        signature.container_stream_index: signature
        for signature in full.physical_streams
    }
    if set(quick_by_index) != set(full_by_index):
        return False
    return all(
        _without_cadence(quick_by_index[index])
        == _without_cadence(full_by_index[index])
        for index in quick_by_index
    )


def media_validation_failure_for(
    observation: AssetMediaObservation | None,
) -> MediaValidationFailure:
    """Map one closed observation result to the durable failure token."""

    if isinstance(observation, AssetUnavailableMedia):
        return {
            MediaObservationReason.MEDIA_FILE_MISSING: (
                MediaValidationFailure.MEDIA_FILE_MISSING
            ),
            MediaObservationReason.MEDIA_ACCESS_DENIED: (
                MediaValidationFailure.MEDIA_ACCESS_DENIED
            ),
            MediaObservationReason.MEDIA_NOT_FILE: (
                MediaValidationFailure.MEDIA_NOT_FILE
            ),
            MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST: (
                MediaValidationFailure.LOCATION_UNSUPPORTED
            ),
        }[observation.reason]
    if isinstance(observation, AssetUnresolvedMedia):
        return {
            MediaObservationReason.UNSUPPORTED_LOCATOR: (
                MediaValidationFailure.LOCATION_UNSUPPORTED
            ),
            MediaObservationReason.INVALID_LOCATION: (
                MediaValidationFailure.LOCATION_UNSUPPORTED
            ),
            MediaObservationReason.MEDIA_OPEN_FAILED: (
                MediaValidationFailure.MEDIA_OPEN_FAILED
            ),
            MediaObservationReason.MEDIA_PROBE_FAILED: (
                MediaValidationFailure.MEDIA_PROBE_FAILED
            ),
            MediaObservationReason.MEDIA_DEPENDENCY_MISSING: (
                MediaValidationFailure.MEDIA_DEPENDENCY_MISSING
            ),
            MediaObservationReason.OBSERVATION_CHANGED: (
                MediaValidationFailure.OBSERVATION_CHANGED
            ),
            MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE: (
                MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE
            ),
        }[observation.reason]
    return MediaValidationFailure.MEDIA_PROBE_FAILED


def binding_mismatch_failure() -> MediaValidationFailure:
    """The durable token for a Stream set that no longer matches the binding."""

    return MediaValidationFailure.BINDING_MISMATCH


def _declared_rate_for_stream(
    probe: MediaProbe,
    stream: ProbedVideoStream,
) -> FrameRate | None:
    for diagnostic in probe.diagnostics:
        if diagnostic.code != _DECLARED_RATE_DIAGNOSTIC:
            continue
        if diagnostic.container_stream_index != stream.container_stream_index:
            continue
        details = dict(diagnostic.details)
        for key in _DECLARED_RATE_PREFERENCE:
            candidate = _parse_rate_text(details.get(key))
            if candidate is not None:
                return candidate
    return None


def _parse_rate_text(value: object) -> FrameRate | None:
    if not isinstance(value, str) or not value or value == "None":
        return None
    text = value.strip()
    try:
        if "/" in text:
            numerator, denominator = text.split("/", 1)
            fraction = Fraction(int(numerator), int(denominator))
        else:
            fraction = Fraction(text)
    except (ValueError, ZeroDivisionError):
        return None
    if fraction <= 0:
        return None
    return FrameRate(fraction.numerator, fraction.denominator)


def _validate_binding(
    binding: ContainerStreamBinding,
    signature: PhysicalStreamSignature,
) -> None:
    if signature.kind is not binding.kind:
        raise _media_error(
            "media_binding_kind_mismatch",
            "Observed Stream kind differs from the saved binding",
            container_stream_index=binding.container_stream_index,
        )
    if (
        binding.format_stream_id is not None
        and signature.format_stream_id != binding.format_stream_id
    ):
        raise _media_error(
            "media_binding_id_mismatch",
            "Observed format Stream ID differs from the saved binding",
            container_stream_index=binding.container_stream_index,
        )


def _without_cadence(
    signature: PhysicalStreamSignature,
) -> PhysicalStreamSignature:
    if signature.kind is not StreamKind.VIDEO:
        return signature
    return replace(
        signature,
        frame_rate_mode=VideoFrameRateMode.UNKNOWN,
        frame_rate=None,
    )


__all__ = [
    "FinalizedAssetMedia",
    "binding_mismatch_failure",
    "finalize_asset_media",
    "import_media_validation",
    "media_validation_failure_for",
    "probe_declared_frame_rate",
    "quick_evidence_is_consistent",
]
