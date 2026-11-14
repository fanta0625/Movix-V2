from __future__ import annotations

import importlib

from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from fractions import Fraction
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

import movix.media as public_media
import movix.media.observation_owner as observation_owner
from movix.core import (
    ExpectedMediaBaseline,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    PhysicalStreamSignature,
    StreamKind,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
)
from movix.media import CadenceProbeMode, MediaError
from movix.media import _expected_media_observation as observation
from movix.media._pyav import _stream_header
from movix.media import color as color_module
from movix.media.probe import MediaProbe, ProbedAudioStream, ProbedVideoStream
from tests.media.support import color_facts


def _video(index: int = 0) -> ProbedVideoStream:
    return ProbedVideoStream(
        container_stream_index=index,
        format_stream_id=11 + index,
        duration=Time.seconds(10),
        first_presentation_time=Time.seconds(-1),
        presentation_offset=Time.zero(),
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(30),
        display_transform=VideoDisplayTransform(90, True),
        color=color_facts(),
        time_base=Fraction(1, 90_000),
        coded_width_pixels=1_920,
        coded_height_pixels=1_080,
        pixel_aspect_ratio=Fraction(1, 1),
    )


def _audio(index: int = 1) -> ProbedAudioStream:
    return ProbedAudioStream(
        container_stream_index=index,
        format_stream_id=21 + index,
        duration=Time.seconds(11),
        first_presentation_time=Time(-28_999, 30_000),
        presentation_offset=Time(1_001, 30_000),
        sample_rate=48_000,
        time_base=Fraction(1, 48_000),
    )


def _probe(*streams: object) -> MediaProbe:
    return MediaProbe(
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
        streams=streams,  # type: ignore[arg-type]
    )


def _baseline(
    *,
    streams: tuple[ProbedVideoStream | ProbedAudioStream, ...] = (_video(), _audio()),
    file_identity: str | None = "device:inode",
    size_bytes: int = 123,
    modified_time_ns: int = 456,
) -> ExpectedMediaBaseline:
    return observation.adapt_probe_to_expected_media_baseline(
        _probe(*streams),
        file_identity=file_identity,
        size_bytes=size_bytes,
        modified_time_ns=modified_time_ns,
    )


def _location(
    *,
    uri: str = "media/source.mp4",
    kind: observation.MediaUriKind = observation.MediaUriKind.PROJECT_RELATIVE,
    key: str = "local-path.v0.1|windows|C:/project/media/source.mp4",
) -> observation.MediaLocationObservation:
    return observation.MediaLocationObservation(uri, kind, key)


def _expected(
    baseline: ExpectedMediaBaseline,
    *,
    location: observation.ExpectedMediaLocation | None = None,
) -> observation.ExpectedAssetMediaBaselineView:
    expected_location = location or observation.ExpectedMediaLocation(
        "media/source.mp4",
        observation.MediaUriKind.PROJECT_RELATIVE,
        "local-path.v0.1|windows|C:/project/media/source.mp4",
    )
    return observation.ExpectedAssetMediaBaselineView(
        "asset-1",
        expected_location,
        baseline,
    )


def _observed(
    baseline: ExpectedMediaBaseline,
    *,
    location: observation.MediaLocationObservation | None = None,
) -> observation.AssetObservedMedia:
    return observation.AssetObservedMedia("asset-1", location or _location(), baseline)


def _current_target(path: Path) -> LocalSemanticMediaTarget:
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    return LocalSemanticMediaTarget(flavor, path.as_posix())


def _foreign_target(path: Path) -> LocalSemanticMediaTarget:
    flavor = MediaPathFlavor.POSIX if os.name == "nt" else MediaPathFlavor.WINDOWS
    foreign_path = (
        "/foreign/source.mp4"
        if flavor is MediaPathFlavor.POSIX
        else "C:/foreign/source.mp4"
    )
    del path
    return LocalSemanticMediaTarget(flavor, foreign_path)


def _target_location(
    target: LocalSemanticMediaTarget,
) -> observation.MediaLocationObservation:
    return _location(key=target.resolved_location_key)


_LEGAL_REASONS_BY_OUTCOME = {
    observation.MediaObservationOutcome.MISSING: frozenset(
        {observation.MediaObservationReason.MEDIA_FILE_MISSING}
    ),
    observation.MediaObservationOutcome.OFFLINE: frozenset(
        {
            observation.MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST,
            observation.MediaObservationReason.MEDIA_ACCESS_DENIED,
            observation.MediaObservationReason.MEDIA_NOT_FILE,
        }
    ),
    observation.MediaObservationOutcome.UNKNOWN: frozenset(
        {
            observation.MediaObservationReason.UNSUPPORTED_LOCATOR,
            observation.MediaObservationReason.INVALID_LOCATION,
            observation.MediaObservationReason.MEDIA_DEPENDENCY_MISSING,
        }
    ),
    observation.MediaObservationOutcome.FAILED: frozenset(
        {
            observation.MediaObservationReason.MEDIA_OPEN_FAILED,
            observation.MediaObservationReason.MEDIA_PROBE_FAILED,
            observation.MediaObservationReason.OBSERVATION_CHANGED,
            observation.MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE,
        }
    ),
}
_LEGAL_OBSERVATION_PAIRS = tuple(
    (outcome, reason)
    for outcome, reasons in _LEGAL_REASONS_BY_OUTCOME.items()
    for reason in reasons
)
_CROSS_GROUP_OBSERVATION_PAIRS = tuple(
    (outcome, reason)
    for outcome in _LEGAL_REASONS_BY_OUTCOME
    for reason in observation.MediaObservationReason
    if reason not in _LEGAL_REASONS_BY_OUTCOME[outcome]
)


def test_expected_media_public_api_is_exact_and_owner_backed() -> None:
    location = _location()
    expected_names = {
        "MediaUriKind",
        "ExpectedMediaLocation",
        "MediaLocationObservation",
        "ExpectedAssetMediaBaselineView",
        "MediaObservationOutcome",
        "MediaObservationReason",
        "AssetObservedMedia",
        "ObservedVideoStreamDecodeFacts",
        "AssetUnavailableMedia",
        "AssetUnresolvedMedia",
        "AssetMediaObservation",
        "MediaComparisonPurpose",
        "MediaBaselineMismatchCode",
        "MediaBaselineUnverified",
        "MediaBaselineMatch",
        "MediaBaselineChanged",
        "MediaBaselineComparison",
        "observe_media_target",
        "compare_media_revision_signatures",
        # The one physical file identity and stat-revision comparison: every
        # observer, sampling, decode-source, export-revision and import-review
        # check reads the same identity through this owner.
        "media_file_identity",
        "media_file_revision_changed",
        "MediaObservationBatchDelivery",
        "MediaObservationBatchRequest",
        "MediaObservationBatchSubscription",
        "MediaObservationDelivery",
        "MediaObservationFailure",
        "MediaObservationFailureReason",
        "MediaObservationLifecycle",
        "MediaObservationOwner",
        "MediaObservationRequest",
        "MediaObservationScope",
        "MediaObservationWorkKey",
    }
    color_names = {
        "default_sdr_assumed_fields",
        "qualifies_for_default_sdr_interpretation",
    }
    # The interaction-priority coordination is the global admission rule for
    # background media decode; it is public because every background owner and
    # the Qt Preview bridge share it.
    coordination_names = {
        "InteractiveDecodeLease",
        "BackgroundDecodePause",
        "background_decode_is_paused",
        "background_decode_pause",
        "background_decode_pause_depth",
        "decode_priority_snapshot",
        "interactive_decode_priority",
        "wait_for_background_decode_turn",
    }
    assert coordination_names <= set(public_media.__all__)
    # Runtime-only derived media owners: the revision-bound Preview GOP frame
    # cache, the proxy owner and the Preview decode backend capability are
    # public because consumers and Diagnostics read them, but none of them is
    # Project state or an observation owner.
    derived_media_names = {
        "PREVIEW_DECODER_IMPLEMENTATION_VERSION",
        "DEFAULT_PREVIEW_FRAME_CACHE_BYTES",
        "DEFAULT_PREVIEW_FRAMES_PER_SOURCE",
        "PreviewFrameCache",
        "PreviewFrameCacheKey",
        "PreviewFrameCacheStats",
        "PROXY_GENERATOR_VERSION",
        "PROXY_MAX_GOP_FRAMES",
        "PROXY_RASTER_ALIGNMENT",
        "PROXY_TRIGGER_POLICY_VERSION",
        "DEFAULT_PROXY_OUTPUT_BOUNDS",
        "ProxyOutputBounds",
        "ProxyOutputRaster",
        "ProxySpecPlan",
        "ProxyMode",
        "ProxySourceFacts",
        "ProxyTriggerDecision",
        "ProxyTriggerPolicy",
        "ProxyTriggerReason",
        "PROXY_FRAME_COUNT_TOLERANCE",
        "PROXY_GENERATION_CANCELLED",
        "PROXY_GENERATION_ENCODE_FAILED",
        "PROXY_GENERATION_NOT_EQUIVALENT",
        "PROXY_GENERATION_PROBE_FAILED",
        "PROXY_METADATA_VERSION",
        "ProxyEquivalence",
        "ProxyGenerationError",
        "ProxyMediaFacts",
        "ProxyMetadata",
        "build_proxy_metadata",
        "compare_proxy_facts",
        "proxy_facts_from_probe",
        "read_proxy_metadata",
        "sha256_file",
        "DEFAULT_PROXY_QUOTA_BYTES",
        "ProxySpec",
        "ProxyBinding",
        "ProxyRecord",
        "ProxyState",
        "ProxyGenerationPlan",
        "ProxyQuotaSnapshot",
        "ProxyMediaOwner",
        "plan_proxy_spec",
        "proxy_spec_plan_for_facts",
        "evaluate_proxy_trigger",
        "DEFAULT_PROXY_TRIGGER_POLICY",
        "publish_proxy_metadata",
        "generate_proxy_media",
        "default_proxy_cache_root",
        "MIN_HARDWARE_SPEEDUP",
        "PreviewDecodeBackend",
        "PreviewHardwareSupport",
        "PreviewSourceDecodeFacts",
        "PreviewDecodeMeasurement",
        "PreviewDecodeCapability",
        "select_preview_decode_backend",
        "probe_preview_decode_capability",
        "available_hardware_decode_devices",
        "preview_decode_diagnostics",
    }
    assert derived_media_names <= set(public_media.__all__)
    # The derived Timeline filmstrip sample quality grade and the derived
    # on-disk cache location are public: consumers must be able to distinguish a
    # temporary borrowed image from exact evidence and to manage the cache.
    from movix.media import timeline_filmstrip as filmstrip_module

    filmstrip_cache_names = {
        "FILMSTRIP_DECODE_SOURCE_ORIGINAL",
        "FILMSTRIP_DECODE_SOURCE_PROXY",
        "FILMSTRIP_PROXY_DECODE_FAILED_REASON",
        "SampleDecodeFile",
        "TimelineFilmstripCacheKey",
        "TimelineFilmstripDecodeBinding",
        "TimelineFilmstripDecodeSourceKind",
        "TimelineFilmstripDecodeSourcePort",
        "TimelineFilmstripSampleQuality",
        "TimelineFilmstripStreamFacts",
        "default_timeline_filmstrip_cache_root",
    }
    assert filmstrip_cache_names <= set(public_media.__all__)
    for name in filmstrip_cache_names:
        assert getattr(public_media, name) is getattr(
            filmstrip_module, name, getattr(public_media, name)
        )
    # The derived verified-observation cache location is public for the same
    # reason the filmstrip cache location is: the product entry injects it and
    # every consumer may clear it.
    observation_cache_module = importlib.import_module(
        "movix.media._observation_disk_cache"
    )
    assert "default_media_observation_cache_root" in public_media.__all__
    assert getattr(
        public_media, "default_media_observation_cache_root"
    ) is observation_cache_module.default_media_observation_cache_root
    # The canvas display-raster derivation is public for the same reason: the
    # shared compositor, the shared overlay stages, the animation sticker raster
    # and the Preview tiers all hand a consumer one exact extent through it.
    canvas_raster_module = importlib.import_module("movix.media.canvas_raster")
    assert "canvas_raster_size" in public_media.__all__
    assert (
        getattr(public_media, "canvas_raster_size")
        is canvas_raster_module.canvas_raster_size
    )
    assert len(public_media.__all__) == 271
    assert len(set(public_media.__all__)) == 271
    assert expected_names <= set(public_media.__all__)
    for name in expected_names:
        owner_value = getattr(observation_owner, name, None)
        source = observation_owner if owner_value is not None else observation
        assert getattr(public_media, name) is getattr(source, name)
    for name in color_names:
        assert getattr(public_media, name) is getattr(color_module, name)
    assert not hasattr(public_media, "ExpectedMediaBaseline")
    assert not hasattr(public_media, "PhysicalStreamSignature")
    assert not hasattr(observation, "MediaRevisionSignature")
    assert not hasattr(observation, "build_expected_media_baseline")
    assert not hasattr(observation, "compare_media_observation")
    assert hasattr(location, "__slots__")
    with pytest.raises(FrozenInstanceError):
        location.requested_uri = "other.mp4"  # type: ignore[misc]

    changed = observation.MediaBaselineChanged(
        "asset-1",
        observation.MediaComparisonPurpose.CONSUMPTION,
        [observation.MediaBaselineMismatchCode.FILE_REVISION_CHANGED],  # type: ignore[arg-type]
    )
    assert isinstance(changed.mismatches, tuple)
    with pytest.raises(FrozenInstanceError):
        changed.mismatches = ()  # type: ignore[misc]


def test_public_media_dtos_are_frozen_slotted_and_alias_safe() -> None:
    baseline = _baseline()
    values = (
        observation.ExpectedMediaLocation(
            "media/source.mp4",
            observation.MediaUriKind.PROJECT_RELATIVE,
            "key",
        ),
        _location(),
        observation.ExpectedAssetMediaBaselineView(
            "asset-1",
            observation.ExpectedMediaLocation(
                "media/source.mp4",
                observation.MediaUriKind.PROJECT_RELATIVE,
                "key",
            ),
            baseline,
        ),
        observation.AssetObservedMedia("asset-1", _location(), baseline),
        observation.AssetUnavailableMedia(
            "asset-1",
            None,
            observation.MediaObservationOutcome.MISSING,
            observation.MediaObservationReason.MEDIA_FILE_MISSING,
        ),
        observation.AssetUnresolvedMedia(
            "asset-1",
            None,
            observation.MediaObservationOutcome.UNKNOWN,
            observation.MediaObservationReason.UNSUPPORTED_LOCATOR,
        ),
        observation.MediaBaselineUnverified(
            "asset-1", observation.MediaComparisonPurpose.CONSUMPTION
        ),
        observation.MediaBaselineMatch(
            "asset-1", observation.MediaComparisonPurpose.CONSUMPTION
        ),
    )

    for value in values:
        value_type = type(value)
        assert is_dataclass(value_type)
        assert hasattr(value_type, "__slots__")
        field_name = fields(value_type)[0].name
        with pytest.raises(FrozenInstanceError):
            setattr(value, field_name, getattr(value, field_name))

    mismatch_codes = [observation.MediaBaselineMismatchCode.FILE_REVISION_CHANGED]
    changed = observation.MediaBaselineChanged(
        "asset-1",
        observation.MediaComparisonPurpose.CONSUMPTION,
        mismatch_codes,
    )
    mismatch_codes.append(observation.MediaBaselineMismatchCode.STREAM_FACT_CHANGED)
    assert changed.mismatches == (
        observation.MediaBaselineMismatchCode.FILE_REVISION_CHANGED,
    )


@pytest.mark.parametrize(
    ("value_type", "outcome", "reason"),
    [
        (
            observation.AssetUnavailableMedia,
            observation.MediaObservationOutcome.UNKNOWN,
            observation.MediaObservationReason.UNSUPPORTED_LOCATOR,
        ),
        (
            observation.AssetUnavailableMedia,
            observation.MediaObservationOutcome.FAILED,
            observation.MediaObservationReason.MEDIA_OPEN_FAILED,
        ),
        (
            observation.AssetUnresolvedMedia,
            observation.MediaObservationOutcome.MISSING,
            observation.MediaObservationReason.MEDIA_FILE_MISSING,
        ),
        (
            observation.AssetUnresolvedMedia,
            observation.MediaObservationOutcome.OFFLINE,
            observation.MediaObservationReason.MEDIA_NOT_FILE,
        ),
    ],
)
def test_observation_union_members_reject_wrong_outcome_groups(
    value_type: type[object],
    outcome: observation.MediaObservationOutcome,
    reason: observation.MediaObservationReason,
) -> None:
    with pytest.raises(ValueError):
        value_type("asset-1", None, outcome, reason)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("outcome", "reason"),
    _LEGAL_OBSERVATION_PAIRS,
)
def test_every_closed_observation_outcome_reason_pair_is_constructible(
    outcome: observation.MediaObservationOutcome,
    reason: observation.MediaObservationReason,
) -> None:
    value_type = (
        observation.AssetUnavailableMedia
        if outcome
        in (
            observation.MediaObservationOutcome.MISSING,
            observation.MediaObservationOutcome.OFFLINE,
        )
        else observation.AssetUnresolvedMedia
    )
    value = value_type("asset-1", None, outcome, reason)
    assert value.outcome is outcome
    assert value.reason is reason


@pytest.mark.parametrize(
    ("outcome", "reason"),
    _CROSS_GROUP_OBSERVATION_PAIRS,
)
def test_cross_group_observation_outcome_reason_pairs_are_rejected(
    outcome: observation.MediaObservationOutcome,
    reason: observation.MediaObservationReason,
) -> None:
    value_type = (
        observation.AssetUnavailableMedia
        if outcome
        in (
            observation.MediaObservationOutcome.MISSING,
            observation.MediaObservationOutcome.OFFLINE,
        )
        else observation.AssetUnresolvedMedia
    )
    with pytest.raises(ValueError):
        value_type("asset-1", None, outcome, reason)


@pytest.mark.parametrize(
    "value_type",
    [observation.AssetUnavailableMedia, observation.AssetUnresolvedMedia],
)
def test_observation_reason_none_is_rejected(value_type: type[object]) -> None:
    outcome = (
        observation.MediaObservationOutcome.MISSING
        if value_type is observation.AssetUnavailableMedia
        else observation.MediaObservationOutcome.UNKNOWN
    )
    with pytest.raises(TypeError):
        value_type("asset-1", None, outcome, None)  # type: ignore[arg-type]


def test_pyav_preserves_explicit_par_and_normalizes_unspecified_par() -> None:
    def fake_video_stream(
        pixel_aspect_ratio: object,
        *,
        codec_pixel_aspect_ratio: object = None,
    ) -> SimpleNamespace:
        return SimpleNamespace(
            index=0,
            type="video",
            id=11,
            time_base=Fraction(1, 90_000),
            start_time=0,
            duration=900_000,
            sample_aspect_ratio=pixel_aspect_ratio,
            average_rate=None,
            base_rate=None,
            guessed_rate=None,
            metadata={},
            disposition=None,
            codec_context=SimpleNamespace(
                sample_rate=None,
                width=1_920,
                height=1_080,
                sample_aspect_ratio=codec_pixel_aspect_ratio,
            ),
        )

    explicit = _stream_header(fake_video_stream(Fraction(4, 3)))
    codec_only = _stream_header(
        fake_video_stream(None, codec_pixel_aspect_ratio=Fraction(16, 15))
    )
    unspecified = _stream_header(fake_video_stream(None))
    assert explicit.pixel_aspect_ratio == Fraction(4, 3)
    assert codec_only.pixel_aspect_ratio == Fraction(16, 15)
    assert unspecified.pixel_aspect_ratio == Fraction(1, 1)


def test_adapter_normalizes_unspecified_par_and_keeps_explicit() -> None:
    normalized = observation.adapt_probe_to_expected_media_baseline(
        _probe(replace(_video(), pixel_aspect_ratio=None), _audio()),
        file_identity=None,
        size_bytes=1,
        modified_time_ns=1,
    )
    explicit = observation.adapt_probe_to_expected_media_baseline(
        _probe(replace(_video(), pixel_aspect_ratio=Fraction(4, 3)), _audio()),
        file_identity=None,
        size_bytes=1,
        modified_time_ns=1,
    )
    assert normalized.physical_streams[0].pixel_aspect_ratio == Fraction(1, 1)
    assert explicit.physical_streams[0].pixel_aspect_ratio == Fraction(4, 3)


def test_adapter_still_rejects_missing_video_coded_raster() -> None:
    with pytest.raises(MediaError, match="coded_height_pixels"):
        observation.adapt_probe_to_expected_media_baseline(
            _probe(replace(_video(), coded_height_pixels=None), _audio()),
            file_identity=None,
            size_bytes=1,
            modified_time_ns=1,
        )


def test_adapter_reuses_core_values_and_covers_complete_av_signature() -> None:
    baseline = _baseline()
    assert isinstance(baseline, ExpectedMediaBaseline)
    assert isinstance(baseline.physical_streams[0], PhysicalStreamSignature)
    assert [stream.container_stream_index for stream in baseline.physical_streams] == [0, 1]
    video, audio = baseline.physical_streams
    assert video.time_base == Fraction(1, 90_000)
    assert video.first_presentation_time == Time.seconds(-1)
    assert video.presentation_offset == Time.zero()
    assert video.frame_rate_mode is VideoFrameRateMode.CONSTANT
    assert video.frame_rate == FrameRate(30)
    assert video.display_transform == VideoDisplayTransform(90, True)
    assert (video.coded_width_pixels, video.coded_height_pixels) == (1_920, 1_080)
    assert video.pixel_aspect_ratio == Fraction(1, 1)
    assert video.sample_rate is None
    assert audio.time_base == Fraction(1, 48_000)
    assert audio.sample_rate == 48_000
    assert (audio.frame_rate_mode, audio.display_transform) == (None, None)


def test_adapter_rejects_reordered_or_duplicate_streams_before_normalization() -> None:
    with pytest.raises(MediaError, match="ascending"):
        observation.adapt_probe_to_expected_media_baseline(
            _probe(_audio(), _video()),
            file_identity=None,
            size_bytes=1,
            modified_time_ns=1,
        )
    with pytest.raises(MediaError, match="unique"):
        observation.adapt_probe_to_expected_media_baseline(
            _probe(_video(), _video()),
            file_identity=None,
            size_bytes=1,
            modified_time_ns=1,
        )


def test_missing_optional_adapter_facts_are_failed_not_fabricated() -> None:
    incomplete = replace(_video(), time_base=None, coded_width_pixels=None)
    with pytest.raises(MediaError, match="time_base"):
        observation.adapt_probe_to_expected_media_baseline(
            _probe(incomplete),
            file_identity=None,
            size_bytes=1,
            modified_time_ns=1,
        )


def test_no_baseline_is_unverified_even_when_observation_is_perfect() -> None:
    result = observation.compare_media_revision_signatures(
        None,
        _observed(_baseline()),
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert isinstance(result, observation.MediaBaselineUnverified)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("file_identity", "device:other"),
        ("size_bytes", 124),
        ("modified_time_ns", 457),
    ],
)
def test_file_identity_and_revision_changes_are_separate_codes(
    field: str,
    value: object,
) -> None:
    expected = _baseline(file_identity=None)
    current = replace(expected, **{field: value})
    result = observation.compare_media_revision_signatures(
        _expected(expected),
        _observed(current),
        purpose=observation.MediaComparisonPurpose.RELINK_CANDIDATE,
    )
    assert isinstance(result, observation.MediaBaselineChanged)
    expected_code = (
        observation.MediaBaselineMismatchCode.CONTENT_IDENTITY_CHANGED
        if field == "file_identity"
        else observation.MediaBaselineMismatchCode.FILE_REVISION_CHANGED
    )
    assert result.mismatches == (expected_code,)


@pytest.mark.parametrize(
    ("stream_kind", "field", "value"),
    [
        ("video", "format_stream_id", 99),
        ("video", "time_base", Fraction(1, 1_000)),
        ("video", "first_presentation_time", Time.seconds(2)),
        ("video", "presentation_offset", Time.seconds(2)),
        ("video", "duration", Time.seconds(12)),
        ("video", "frame_rate_mode", VideoFrameRateMode.VARIABLE),
        ("video", "frame_rate", FrameRate(24)),
        ("video", "display_transform", VideoDisplayTransform(180, False)),
        ("video", "coded_width_pixels", 1_280),
        ("video", "coded_height_pixels", 720),
        ("video", "pixel_aspect_ratio", Fraction(4, 3)),
        ("audio", "format_stream_id", 99),
        ("audio", "time_base", Fraction(1, 44_100)),
        ("audio", "first_presentation_time", Time.seconds(2)),
        ("audio", "presentation_offset", Time.seconds(2)),
        ("audio", "duration", Time.seconds(12)),
        ("audio", "sample_rate", 44_100),
    ],
)
def test_each_physical_stream_fact_change_is_typed(
    stream_kind: str,
    field: str,
    value: object,
) -> None:
    expected = _baseline()
    index = 0 if stream_kind == "video" else 1
    if field == "frame_rate_mode":
        stream = replace(
            expected.physical_streams[index],
            frame_rate_mode=value,
            frame_rate=None,
        )
    else:
        stream = replace(expected.physical_streams[index], **{field: value})
    streams = list(expected.physical_streams)
    streams[index] = stream
    current = replace(expected, physical_streams=tuple(streams))
    result = observation.compare_media_revision_signatures(
        _expected(expected),
        _observed(current),
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert isinstance(result, observation.MediaBaselineChanged)
    assert result.mismatches == (
        observation.MediaBaselineMismatchCode.STREAM_FACT_CHANGED,
    )


def test_quick_index_cadence_absence_is_not_a_stream_fact_change() -> None:
    """An index-only observation proves no cadence and contradicts none."""

    persisted = _baseline()
    video = persisted.physical_streams[0]
    quick = _baseline(
        streams=(
            replace(
                _video(),
                frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                frame_rate=None,
            ),
            _audio(),
        )
    )
    result = observation.compare_media_revision_signatures(
        _expected(persisted),
        _observed(quick),
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert isinstance(result, observation.MediaBaselineMatch)

    # Every other physical fact is still compared exactly.
    changed = _baseline(
        streams=(
            replace(
                _video(),
                frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                frame_rate=None,
                coded_width_pixels=1_280,
            ),
            _audio(),
        )
    )
    mismatch = observation.compare_media_revision_signatures(
        _expected(persisted),
        _observed(changed),
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert isinstance(mismatch, observation.MediaBaselineChanged)
    assert mismatch.mismatches == (
        observation.MediaBaselineMismatchCode.STREAM_FACT_CHANGED,
    )
    assert video.frame_rate_mode is VideoFrameRateMode.CONSTANT


@pytest.mark.parametrize("indexes", [(0,), (0, 1, 2)])
def test_stream_add_remove_is_stream_set_change(indexes: tuple[int, ...]) -> None:
    expected = _baseline()
    streams = (expected.physical_streams[0],) if indexes == (0,) else (
        expected.physical_streams[0],
        expected.physical_streams[1],
        replace(expected.physical_streams[1], container_stream_index=2),
    )
    current = replace(expected, physical_streams=streams)
    result = observation.compare_media_revision_signatures(
        _expected(expected),
        _observed(current),
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert isinstance(result, observation.MediaBaselineChanged)
    assert result.mismatches == (
        observation.MediaBaselineMismatchCode.STREAM_SET_CHANGED,
    )


@pytest.mark.parametrize(
    ("expected_location", "observed_location"),
    [
        (
            observation.ExpectedMediaLocation(
                "media/source.mp4",
                observation.MediaUriKind.PROJECT_RELATIVE,
                "key-a",
            ),
            _location(key="key-b"),
        ),
        (
            observation.ExpectedMediaLocation(
                "file:///source.mp4",
                observation.MediaUriKind.ABSOLUTE_LOCAL,
                "key-a",
            ),
            _location(uri="media/source.mp4", kind=observation.MediaUriKind.PROJECT_RELATIVE, key="key-a"),
        ),
        (
            observation.ExpectedMediaLocation(
                "media/other.mp4",
                observation.MediaUriKind.PROJECT_RELATIVE,
                "key-a",
            ),
            _location(key="key-a"),
        ),
    ],
)
def test_each_location_projection_field_is_a_location_mismatch(
    expected_location: observation.ExpectedMediaLocation,
    observed_location: observation.MediaLocationObservation,
) -> None:
    baseline = _baseline()
    result = observation.compare_media_revision_signatures(
        _expected(baseline, location=expected_location),
        _observed(baseline, location=observed_location),
        purpose=observation.MediaComparisonPurpose.RELINK_CANDIDATE,
    )
    assert isinstance(result, observation.MediaBaselineChanged)
    assert result.mismatches == (
        observation.MediaBaselineMismatchCode.LOCATION_EXPECTATION_CHANGED,
    )


def test_multiple_mismatches_are_ordered_and_deduplicated() -> None:
    expected = _baseline(file_identity=None)
    changed_video = replace(expected.physical_streams[0], coded_width_pixels=1_280)
    current = replace(
        expected,
        size_bytes=999,
        physical_streams=(changed_video, expected.physical_streams[1]),
    )
    result = observation.compare_media_revision_signatures(
        _expected(
            expected,
            location=observation.ExpectedMediaLocation(
                "media/old.mp4",
                observation.MediaUriKind.PROJECT_RELATIVE,
                "old-key",
            ),
        ),
        _observed(current, location=_location(uri="media/new.mp4", key="new-key")),
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert isinstance(result, observation.MediaBaselineChanged)
    assert result.mismatches == (
        observation.MediaBaselineMismatchCode.FILE_REVISION_CHANGED,
        observation.MediaBaselineMismatchCode.STREAM_FACT_CHANGED,
        observation.MediaBaselineMismatchCode.LOCATION_EXPECTATION_CHANGED,
    )


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        (
            observation.MediaObservationOutcome.MISSING,
            observation.MediaObservationReason.MEDIA_FILE_MISSING,
        ),
        (
            observation.MediaObservationOutcome.OFFLINE,
            observation.MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST,
        ),
        (
            observation.MediaObservationOutcome.UNKNOWN,
            observation.MediaObservationReason.UNSUPPORTED_LOCATOR,
        ),
    ],
)
def test_unavailable_and_unresolved_observations_never_compare(
    outcome: observation.MediaObservationOutcome,
    reason: observation.MediaObservationReason,
) -> None:
    result = observation.compare_media_revision_signatures(
        _expected(_baseline()),
        (
            observation.AssetUnavailableMedia("asset-1", None, outcome, reason)
            if outcome in (observation.MediaObservationOutcome.MISSING, observation.MediaObservationOutcome.OFFLINE)
            else observation.AssetUnresolvedMedia("asset-1", None, outcome, reason)
        ),
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert result is None


def test_foreign_target_does_not_call_backend(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    stat_calls = 0

    def backend(*args: object, **kwargs: object) -> MediaProbe:
        nonlocal calls
        calls += 1
        raise AssertionError("backend must not be called")

    def forbidden_stat(*args: object, **kwargs: object):
        nonlocal stat_calls
        stat_calls += 1
        raise AssertionError("stat must not be called")

    monkeypatch.setattr(observation, "probe_local_media", backend)
    monkeypatch.setattr(observation.Path, "stat", forbidden_stat)
    foreign_target = _foreign_target(tmp_path / "ignored.mp4")
    foreign = observation.observe_media_target(
        "asset-1",
        foreign_target,
        location=_target_location(foreign_target),
    )
    assert isinstance(foreign, observation.AssetUnavailableMedia)
    assert foreign.reason is observation.MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST
    assert calls == 0
    assert stat_calls == 0


@pytest.mark.parametrize("location", [None, _location(key="wrong-key")])
def test_local_location_inconsistency_returns_invalid_location_before_io(
    tmp_path: Path,
    location: observation.MediaLocationObservation | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stat_calls = 0
    probe_calls = 0

    def forbidden_stat(*args: object, **kwargs: object):
        nonlocal stat_calls
        stat_calls += 1
        raise AssertionError("stat must not be called")

    def forbidden_probe(*args: object, **kwargs: object) -> MediaProbe:
        nonlocal probe_calls
        probe_calls += 1
        raise AssertionError("probe must not be called")

    monkeypatch.setattr(observation.Path, "stat", forbidden_stat)
    monkeypatch.setattr(observation, "probe_local_media", forbidden_probe)
    target = _current_target(tmp_path / "never-observed.mp4")
    result = observation.observe_media_target(
        "asset-1", target, location=location
    )
    assert isinstance(result, observation.AssetUnresolvedMedia)
    assert result.outcome is observation.MediaObservationOutcome.UNKNOWN
    assert result.reason is observation.MediaObservationReason.INVALID_LOCATION
    assert stat_calls == 0
    assert probe_calls == 0


def test_foreign_target_with_inconsistent_location_prefers_invalid_location(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stat_calls = 0
    probe_calls = 0

    def forbidden_stat(*args: object, **kwargs: object):
        nonlocal stat_calls
        stat_calls += 1
        raise AssertionError("stat must not be called")

    def forbidden_probe(*args: object, **kwargs: object) -> MediaProbe:
        nonlocal probe_calls
        probe_calls += 1
        raise AssertionError("probe must not be called")

    monkeypatch.setattr(observation.Path, "stat", forbidden_stat)
    monkeypatch.setattr(observation, "probe_local_media", forbidden_probe)
    target = _foreign_target(tmp_path / "foreign.mp4")
    result = observation.observe_media_target(
        "asset-1", target, location=_location(key="wrong-key")
    )
    assert isinstance(result, observation.AssetUnresolvedMedia)
    assert result.outcome is observation.MediaObservationOutcome.UNKNOWN
    assert result.reason is observation.MediaObservationReason.INVALID_LOCATION
    assert stat_calls == 0
    assert probe_calls == 0


def test_local_observation_maps_missing_nonfile_and_probe_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = _current_target(tmp_path / "missing.mp4")
    missing_result = observation.observe_media_target(
        "asset-1", missing, location=_target_location(missing)
    )
    assert isinstance(missing_result, observation.AssetUnavailableMedia)
    assert missing_result.outcome is observation.MediaObservationOutcome.MISSING

    directory = tmp_path / "directory"
    directory.mkdir()
    directory_target = _current_target(directory)
    directory_result = observation.observe_media_target(
        "asset-1", directory_target, location=_target_location(directory_target)
    )
    assert isinstance(directory_result, observation.AssetUnavailableMedia)
    assert directory_result.reason is observation.MediaObservationReason.MEDIA_NOT_FILE

    media_path = tmp_path / "broken.mp4"
    media_path.write_bytes(b"not media")
    monkeypatch.setattr(
        observation,
        "probe_local_media",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            MediaError("media_open_failed", "open failed")
        ),
    )
    media_target = _current_target(media_path)
    failed = observation.observe_media_target(
        "asset-1", media_target, location=_target_location(media_target)
    )
    assert isinstance(failed, observation.AssetUnresolvedMedia)
    assert failed.outcome is observation.MediaObservationOutcome.FAILED
    assert failed.reason is observation.MediaObservationReason.MEDIA_OPEN_FAILED

    monkeypatch.setattr(
        observation,
        "probe_local_media",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            MediaError("media_probe_failed", "probe failed")
        ),
    )
    probe_failed = observation.observe_media_target(
        "asset-1", media_target, location=_target_location(media_target)
    )
    assert isinstance(probe_failed, observation.AssetUnresolvedMedia)
    assert probe_failed.outcome is observation.MediaObservationOutcome.FAILED
    assert probe_failed.reason is observation.MediaObservationReason.MEDIA_PROBE_FAILED

    permission_path = tmp_path / "permission.mp4"
    permission_path.write_bytes(b"media")
    real_stat = observation.Path.stat

    def deny_permission(path: Path, *args: object, **kwargs: object):
        if path == permission_path:
            raise PermissionError("denied")
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(observation.Path, "stat", deny_permission)
    permission_target = _current_target(permission_path)
    denied = observation.observe_media_target(
        "asset-1",
        permission_target,
        location=_target_location(permission_target),
    )
    assert isinstance(denied, observation.AssetUnavailableMedia)
    assert denied.reason is observation.MediaObservationReason.MEDIA_ACCESS_DENIED


def test_file_change_during_observation_does_not_publish_signature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media_path = tmp_path / "changed.mp4"
    media_path.write_bytes(b"before")

    def mutate_then_probe(*args: object, **kwargs: object) -> MediaProbe:
        media_path.write_bytes(b"after with a different size")
        return _probe(_video())

    monkeypatch.setattr(observation, "probe_local_media", mutate_then_probe)
    target = _current_target(media_path)
    result = observation.observe_media_target(
        "asset-1", target, location=_target_location(target)
    )
    assert isinstance(result, observation.AssetUnresolvedMedia)
    assert result.reason is observation.MediaObservationReason.OBSERVATION_CHANGED
    assert observation.compare_media_revision_signatures(
        _expected(_baseline()),
        result,
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    ) is None


def test_comparator_performs_zero_io(monkeypatch: pytest.MonkeyPatch) -> None:
    expected = _baseline()
    observed = _observed(expected)

    def forbidden_stat(*args: object, **kwargs: object):
        raise AssertionError("comparator must not stat")

    monkeypatch.setattr(Path, "stat", forbidden_stat)
    result = observation.compare_media_revision_signatures(
        _expected(expected),
        observed,
        purpose=observation.MediaComparisonPurpose.CONSUMPTION,
    )
    assert isinstance(result, observation.MediaBaselineMatch)
