from dataclasses import FrozenInstanceError

import pytest

import movix.media as media
from movix.core import FrameRate, Time, VideoFrameRateMode
from movix.media import (
    CadenceProbeMode,
    MediaDiagnostic,
    MediaError,
    MediaProbe,
    ProbedVideoStream,
)

from .support import make_probe


def test_media_public_api_exports_probe_import_binding_and_audio_time() -> None:
    expected = {
        "AudioOutputSpec",
        "AudioDecodeCancelled",
        "AudioMixContribution",
        "AudioMixRequest",
        "AudioSampleFormat",
        "AudioSampleWindow",
        "CadenceProbeMode",
        "DecodedAudioSegment",
        "DecodedPCMBlock",
        "IgnoredStream",
        "MediaDiagnostic",
        "MediaError",
        "MediaErrorDetails",
        "MediaProbe",
        "MixedAudioChunk",
        "ObservedVideoStreamColor",
        "ObservedVideoStreamDecodeFacts",
        "ProbedAudioStream",
        "ProbedStream",
        "ProbedVideoStream",
        "PyAVAudioDecodeRequest",
        "SUPPORTED_AUDIO_CHANNEL_COUNTS",
        "audio_sample_index_at_or_after",
        "bytes_per_output_frame",
        "decode_and_mix_audio",
        "decode_audio_with_pyav",
        "DecodedVideoFrame",
        "PreviewVideoCancelToken",
        "PreviewVideoDecodeCancelled",
        "PreviewVideoSession",
        "PreviewVideoSource",
        "open_preview_video_session",
        "import_probed_asset",
        "local_media_target",
        "InteractiveDecodeLease",
        "decode_priority_snapshot",
        "interactive_decode_priority",
        "wait_for_background_decode_turn",
        "FinalizedAssetMedia",
        "binding_mismatch_failure",
        "finalize_asset_media",
        "import_media_validation",
        "media_validation_failure_for",
        "probe_declared_frame_rate",
        "quick_evidence_is_consistent",
        "mix_pcm_payloads",
        "adapt_probe_to_expected_media_baseline",
        "map_audio_physical_time_to_timeline",
        "probe_local_media",
        "resolve_audio_sample_window",
        "select_bound_stream",
        "select_bound_pyav_stream",
        "MediaUriKind",
        "ExpectedMediaLocation",
        "MediaLocationObservation",
        "ExpectedAssetMediaBaselineView",
        "MediaObservationOutcome",
        "MediaObservationReason",
        "AssetObservedMedia",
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
        "REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION",
        "RepresentativeThumbnailArtifact",
        "RepresentativeThumbnailDelivery",
        "RepresentativeThumbnailOwner",
        "RepresentativeThumbnailRequest",
        "RepresentativeThumbnailResult",
        "RepresentativeThumbnailSubscription",
        "MediaSampleLifecycle",
        "MediaSampleState",
        "TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION",
        "TimelineFilmstripOwner",
        "TimelineFilmstripSampleArtifact",
        "TimelineFilmstripSampleDelivery",
        "TimelineFilmstripSampleIdentity",
        "TimelineFilmstripSamplePriority",
        "TimelineFilmstripSampleQuality",
        "TimelineFilmstripSampleRequest",
        "TimelineFilmstripSampleResult",
        "TimelineFilmstripSampleSubscription",
        "default_timeline_filmstrip_cache_root",
        "TIMELINE_WAVEFORM_IMPLEMENTATION_REVISION",
        "WAVEFORM_BASE_BUCKET_SAMPLES",
        "WAVEFORM_CHUNK_BUCKETS",
        "WAVEFORM_CHUNK_SAMPLES",
        "AudioWaveformSource",
        "TimelineWaveformChunkArtifact",
        "TimelineWaveformChunkDelivery",
        "TimelineWaveformChunkIdentity",
        "TimelineWaveformChunkRequest",
        "TimelineWaveformChunkResult",
        "TimelineWaveformChunkSubscription",
        "TimelineWaveformOwner",
        "CanvasCompositorLayer",
        "compose_program_canvas_layers",
        "encode_native_effect",
        "CaptionFontObservation",
        "CaptionFontResolution",
        "CaptionPaint",
        "CaptionPaintReport",
        "caption_display_raster_size",
        "caption_font_families",
        "caption_missing_glyphs",
        "observe_caption_font",
        "paint_caption_on_canvas",
        "resolve_caption_font_for_preview",
        "GraphicsFontResolution",
        "GraphicsObjectPaint",
        "GraphicsPaint",
        "GraphicsPaintReport",
        "GraphicsPreviewPaint",
        "graphics_display_raster_size",
        "graphics_font_reliability",
        "graphics_text_length_ok",
        "paint_graphics_on_canvas",
        "paint_graphics_preview_on_canvas",
        "resolve_graphics_fonts_for_preview",
        "ColorFieldState",
        "ColorReadiness",
        "ColorReadinessState",
        "VideoColorFacts",
        "VideoColorState",
        "derive_color_interpretation",
        "encode_native_color_grade",
        "observe_video_color",
        "resolve_color_readiness",
        "PROGRAM_SCOPE_GRID_SIZE",
        "PROGRAM_SCOPE_PARADE_WIDTH",
        "ProgramScopeKind",
        "ProgramScopeMeasurement",
        "measure_program_scopes",
        "CUBE_LUT_MAX_FILE_BYTES",
        "CubeLutDocument",
        "LutGrid",
        "LutLibrary",
        "LutLibraryEntry",
        "LutResolution",
        "LutResolutionState",
        "LutResourceError",
        "ResolvedCreativeLut",
        "builtin_lut_root",
        "default_lut_library",
        "encode_native_lut",
        "lut_content_id",
        "parse_cube_lut",
        "resolve_creative_lut",
        "ANIMATION_RESOURCE_CORRUPT",
        "ANIMATION_RESOURCE_MISSING",
        "ANIMATION_RESOURCE_UNREADABLE",
        "ANIMATION_STICKER_MAX_RASTER_WIDTH",
        "AnimationDocumentProbe",
        "AnimationRaster",
        "AnimationResourceResolution",
        "AnimationResourceResolver",
        "AnimationResourceState",
        "AnimationStickerRaster",
        "animation_resource_resolution",
        "probe_animation_document",
        "probe_animation_target",
        "render_animation_frame",
        "render_animation_sticker",
        "LOUDNESS_BLOCK_TARGET",
        "LOUDNESS_OUTPUT_SPEC",
        "AudioLoudnessCancelled",
        "AudioLoudnessJob",
        "AudioLoudnessMeasurement",
        "create_audio_mix_session",
        "decode_audio_effects",
        "decode_audio_limiter",
        "encode_audio_effects",
        "encode_audio_limiter",
        "measure_audio_loudness",
        "local_media_path",
        "default_sdr_assumed_fields",
        "qualifies_for_default_sdr_interpretation",
        "BackgroundDecodePause",
        "DEFAULT_PREVIEW_FRAMES_PER_SOURCE",
        "DEFAULT_PREVIEW_FRAME_CACHE_BYTES",
        "DEFAULT_PROXY_QUOTA_BYTES",
        "MIN_HARDWARE_SPEEDUP",
        "PREVIEW_DECODER_IMPLEMENTATION_VERSION",
        "PROXY_GENERATOR_VERSION",
        "PROXY_MAX_GOP_FRAMES",
        "PROXY_RASTER_ALIGNMENT",
        "DEFAULT_PROXY_OUTPUT_BOUNDS",
        "ProxyOutputBounds",
        "ProxyOutputRaster",
        "ProxySpecPlan",
        "ProxyMode",
        "ProxySourceFacts",
        "ProxyTriggerDecision",
        "ProxyTriggerPolicy",
        "ProxyTriggerReason",
        "PROXY_TRIGGER_POLICY_VERSION",
        "PreviewDecodeBackend",
        "PreviewDecodeCapability",
        "PreviewDecodeMeasurement",
        "PreviewFrameCache",
        "PreviewFrameCacheKey",
        "PreviewFrameCacheStats",
        "PreviewHardwareSupport",
        "PreviewSourceDecodeFacts",
        "ProxyBinding",
        "ProxyGenerationPlan",
        "ProxyMediaOwner",
        "ProxyQuotaSnapshot",
        "ProxyRecord",
        "ProxySpec",
        "ProxyState",
        "available_hardware_decode_devices",
        "background_decode_is_paused",
        "background_decode_pause",
        "background_decode_pause_depth",
        "default_proxy_cache_root",
        "generate_proxy_media",
        "preview_decode_diagnostics",
        "probe_preview_decode_capability",
        "plan_proxy_spec",
        "proxy_spec_plan_for_facts",
        "evaluate_proxy_trigger",
        "DEFAULT_PROXY_TRIGGER_POLICY",
        "publish_proxy_metadata",
        "select_preview_decode_backend",
    }

    # Runtime proxy facts and their verified metadata are public because the
    # decode-source resolver and the Media Panel consume them; none of them is
    # Project state or an observation owner.
    expected |= {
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
    }
    # The Timeline filmstrip consumes the one runtime decode-source resolver
    # through a media-owned port, so the resolved provenance vocabulary, its
    # cache key and the verified derived-file descriptor are public values.
    expected |= {
        "FILMSTRIP_DECODE_SOURCE_ORIGINAL",
        "FILMSTRIP_DECODE_SOURCE_PROXY",
        "FILMSTRIP_PROXY_DECODE_FAILED_REASON",
        "SampleDecodeFile",
        "TimelineFilmstripCacheKey",
        "TimelineFilmstripDecodeBinding",
        "TimelineFilmstripDecodeSourceKind",
        "TimelineFilmstripDecodeSourcePort",
        "TimelineFilmstripStreamFacts",
        # The derived verified-observation cache location is public for the
        # same reason the filmstrip cache location is.
        "default_media_observation_cache_root",
        # The one physical file identity/stat-revision rule and the one canvas
        # display-raster derivation are shared by every media/app/export
        # consumer, so they are public media facts.
        "media_file_identity",
        "media_file_revision_changed",
        "canvas_raster_size",
    }
    assert set(media.__all__) == expected
    assert len(media.__all__) == 271
    assert len(set(media.__all__)) == 271
    for name in expected:
        assert getattr(media, name) is not None


def test_probe_values_are_deeply_immutable_and_normalize_collections() -> None:
    diagnostic = MediaDiagnostic(
        code="test",
        message="test",
        details=[["b", "2"], ["a", "1"]],  # type: ignore[arg-type]
    )
    original = make_probe()
    probe = MediaProbe(
        cadence_probe_mode=CadenceProbeMode.NONE,
        streams=list(original.streams),  # type: ignore[arg-type]
        ignored_streams=list(original.ignored_streams),  # type: ignore[arg-type]
        diagnostics=[diagnostic],  # type: ignore[arg-type]
    )

    assert isinstance(probe.streams, tuple)
    assert diagnostic.details == (("a", "1"), ("b", "2"))
    with pytest.raises(FrozenInstanceError):
        probe.streams = ()  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        diagnostic.code = "changed"  # type: ignore[misc]


def test_media_error_is_structured_and_immutable() -> None:
    error = MediaError(
        code="media_binding_missing",
        message="missing",
        container_stream_index=3,
        details=[["stream_id", "video-main"]],  # type: ignore[arg-type]
    )

    assert str(error) == "missing"
    assert error.args == ("missing",)
    assert error.code == "media_binding_missing"
    assert error.container_stream_index == 3
    assert error.details == (("stream_id", "video-main"),)
    with pytest.raises(FrozenInstanceError):
        error.code = "changed"  # type: ignore[misc]


@pytest.mark.parametrize(
    "values",
    [
        {"container_stream_index": True},
        {"container_stream_index": -1},
        {"format_stream_id": True},
        {"duration": Time.zero()},
        {"first_presentation_time": 0},
        {"presentation_offset": Time.seconds(-1)},
        {"frame_rate_mode": "unknown"},
    ],
)
def test_probed_video_rejects_invalid_domain_values(values: dict[str, object]) -> None:
    source = make_probe().streams[0]
    assert isinstance(source, ProbedVideoStream)
    arguments: dict[str, object] = {
        "container_stream_index": source.container_stream_index,
        "format_stream_id": source.format_stream_id,
        "duration": source.duration,
        "first_presentation_time": source.first_presentation_time,
        "presentation_offset": source.presentation_offset,
        "frame_rate_mode": source.frame_rate_mode,
        "frame_rate": source.frame_rate,
        "display_transform": source.display_transform,
        "color": source.color,
    }
    arguments.update(values)

    with pytest.raises(MediaError) as raised:
        ProbedVideoStream(**arguments)  # type: ignore[arg-type]

    assert raised.value.code == "media_probe_failed"


def test_media_probe_requires_sorted_unique_supported_streams() -> None:
    source = make_probe()

    with pytest.raises(MediaError) as raised:
        MediaProbe(
            cadence_probe_mode=CadenceProbeMode.NONE,
            streams=tuple(reversed(source.streams)),
        )

    assert raised.value.code == "media_probe_failed"


def test_default_cadence_mode_is_explicit_and_probe_does_not_accept_strings() -> None:
    probe = make_probe()

    assert probe.cadence_probe_mode is CadenceProbeMode.NONE
    assert probe.streams[0].frame_rate_mode is VideoFrameRateMode.UNKNOWN
    with pytest.raises(MediaError):
        MediaProbe(
            cadence_probe_mode="none",  # type: ignore[arg-type]
            streams=probe.streams,
        )


def test_none_probe_rejects_manually_claimed_constant_cadence() -> None:
    source = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    with pytest.raises(MediaError) as raised:
        MediaProbe(
            cadence_probe_mode=CadenceProbeMode.NONE,
            streams=source.streams,
        )

    assert raised.value.code == "media_probe_failed"
    video = source.streams[0]
    assert video.frame_rate == FrameRate(30_000, 1_001)  # type: ignore[union-attr]


def test_probe_rejects_offset_not_normalized_to_earliest_stream_start() -> None:
    source = make_probe()
    video, audio = source.streams
    invalid_audio = type(audio)(
        container_stream_index=audio.container_stream_index,
        format_stream_id=audio.format_stream_id,
        duration=audio.duration,
        first_presentation_time=audio.first_presentation_time,
        presentation_offset=Time.zero(),
        sample_rate=audio.sample_rate,
    )

    with pytest.raises(MediaError) as raised:
        MediaProbe(
            cadence_probe_mode=CadenceProbeMode.NONE,
            streams=(video, invalid_audio),
        )

    assert raised.value.code == "media_probe_failed"


def test_media_error_stays_typed_when_raised_inside_a_context_manager() -> None:
    """The exception protocol must not replace the typed media failure.

    ``contextlib`` re-raises a value leaving a ``with`` block and assigns
    ``__traceback__``; a frozen dataclass exception that refuses that field
    turns every media failure raised inside a context manager into a
    ``FrozenInstanceError``.
    """

    from contextlib import contextmanager

    @contextmanager
    def guard():
        yield

    with pytest.raises(MediaError) as raised:
        with guard():
            raise MediaError(code="media_decode_failed", message="decode broke")

    assert raised.value.code == "media_decode_failed"
    assert raised.value.message == "decode broke"
    assert raised.value.__traceback__ is not None
