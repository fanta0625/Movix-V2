from __future__ import annotations

from array import array
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from fractions import Fraction
from os import (
    O_CREAT,
    O_EXCL,
    O_WRONLY,
    close as close_fd,
    fsync,
    name as os_name,
    open as open_fd,
)
from pathlib import Path
from sys import byteorder
from time import monotonic, time_ns
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

from movix.core import (
    ColorInterpretationOrigin,
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    StreamKind,
    Time,
    TimeRange,
    VideoFrameRateMode,
)
from movix.media import (
    AudioDecodeCancelled,
    AudioMixContribution,
    AudioMixRequest,
    AudioOutputSpec,
    AudioSampleFormat,
    CanvasCompositorLayer,
    MediaError,
    bytes_per_output_frame,
    compose_program_canvas_layers,
    create_audio_mix_session,
    decode_and_mix_audio,
    media_file_identity,
    select_bound_pyav_stream,
)

from .backend import (
    ExportBackendRequest,
    ExportReceipt,
    OutputValidationReport,
    _validate_export_target,
)
from ._publication import (
    build_failure_report,
    publish_target,
)
from .errors import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    _UnexpectedBackendFailure,
    _export_backend_error,
)
from .models import (
    AudioRenderSource,
    ExportChromaSubsampling,
    ExportPlan,
    ExportVideoFrameKind,
    ObservedSourceStream,
    RenderSegment,
    SourceMediaRevision,
    SourceRevisionRequest,
    VideoRenderSource,
)
from .planning import resolve_export_video_frame
from .profiles import ProviderId, RateControlMode, SceneCutPolicy
from .resolving import CapabilityIssue, CapabilityReport, ResolvedEncodingSpec
from .revision import SourceRevisionComparison, compare_source_revisions
from .validation import (
    AudioBlockDescriptor,
    SourceColorAssumption,
    SourceColorDecision,
    SourceColorFieldState,
    SourceColorObservation,
    VideoFrameDescriptor,
    _AudioBlockPartitionValidator,
    validate_source_color,
)


_FFMPEG_BT709 = 1
_FFMPEG_COLOR_UNSPECIFIED = 2
_FFMPEG_RANGE_UNSPECIFIED = 0
_FFMPEG_LIMITED = 1
_FFMPEG_FULL = 2
_REQUIRED_FILTERS = frozenset({"buffer", "buffersink", "format", "colorspace"})
# Consumption-checkpoint spacing for one source's whole-file stream
# observation: a cheap identity/size/mtime fact is re-proved at every render
# step, and the container-level observation runs at the first render step that
# finds this many seconds elapsed since that source's last container-level
# observation. It is a checkpoint interval, not a wall-clock deadline: a render
# step that is itself long (a 4K decode, a muxer flush) is never interrupted, so
# two observations can legitimately be further apart than this value.
_SOURCE_REVALIDATION_INTERVAL_SECONDS = 2.0
_AUDIO_OUTPUT_SPEC = AudioOutputSpec(
    sample_rate=48_000,
    channel_count=2,
    sample_format=AudioSampleFormat.INT16,
)


class _ExportCancelled(Exception):
    def __init__(self, phase: ExportPhase) -> None:
        self.phase = phase
        super().__init__(phase.value)


@dataclass(slots=True)
class _BufferedFrame:
    descriptor: VideoFrameDescriptor
    payload: Any


@dataclass(slots=True)
class _BufferedAudio:
    descriptor: AudioBlockDescriptor
    payload: bytes


@dataclass(frozen=True, slots=True)
class _WriteOutputResult:
    peak_buffer_bytes: int
    color_assumptions: tuple[SourceColorAssumption, ...]


class PyAVSourceRevisionObserver:
    """Local-file revision observer used by one explicit export job."""

    def __init__(self, job_id: str) -> None:
        if not isinstance(job_id, str) or not job_id:
            raise ValueError("job_id must be non-empty")
        self._job_id = job_id

    def observe_file_facts(
        self,
        request: SourceRevisionRequest,
    ) -> tuple[str, str | None, int, int]:
        """Return the cheap local-file revision facts of one source.

        This is exactly the identity/size/mtime fact the full observation
        already records, read without opening the container. A render step
        re-proves it at every consumption checkpoint (every output video frame
        that consumes the source and every audio block); the container-level
        stream observation stays the separate, interval-spaced check.
        """

        path = _local_media_path(request.media_target)
        try:
            canonical = path.resolve(strict=True)
            stat_result = canonical.stat()
        except FileNotFoundError as error:
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "Source media is offline",
                ExportPhase.RENDER,
                path=str(path),
            ) from error
        except PermissionError as error:
            raise _export_backend_error(
                ExportBackendErrorCode.PERMISSION_DENIED,
                "Permission denied while observing source media",
                ExportPhase.RENDER,
                path=str(path),
            ) from error
        except OSError as error:
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_REVISION_UNVERIFIABLE,
                "Source media revision cannot be observed",
                ExportPhase.RENDER,
                path=str(path),
                diagnostics=(str(error),),
            ) from error
        if not canonical.is_file():
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "Source media path is not a regular file",
                ExportPhase.RENDER,
                path=str(canonical),
            )
        return (
            str(canonical),
            media_file_identity(stat_result),
            stat_result.st_size,
            stat_result.st_mtime_ns,
        )

    def observe(
        self,
        request: SourceRevisionRequest,
    ) -> SourceMediaRevision:
        path = _local_media_path(request.media_target)
        try:
            canonical = path.resolve(strict=True)
            before = canonical.stat()
        except FileNotFoundError as error:
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "Source media is offline",
                ExportPhase.PREFLIGHT,
                path=str(path),
            ) from error
        except PermissionError as error:
            raise _export_backend_error(
                ExportBackendErrorCode.PERMISSION_DENIED,
                "Permission denied while observing source media",
                ExportPhase.PREFLIGHT,
                path=str(path),
            ) from error
        except OSError as error:
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_REVISION_UNVERIFIABLE,
                "Source media revision cannot be observed",
                ExportPhase.PREFLIGHT,
                path=str(path),
                diagnostics=(str(error),),
            ) from error
        if not canonical.is_file():
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "Source media path is not a regular file",
                ExportPhase.PREFLIGHT,
                path=str(canonical),
            )

        av = _load_pyav()
        try:
            container = av.open(str(canonical), mode="r")
        except (OSError, av.error.FFmpegError) as error:
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "Source media cannot be opened",
                ExportPhase.PREFLIGHT,
                path=str(canonical),
                diagnostics=(str(error),),
            ) from error
        try:
            streams = tuple(
                _observe_stream(av, canonical, container, requirement)
                for requirement in request.streams
            )
        finally:
            container.close()
        try:
            after = canonical.stat()
        except OSError as error:
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_CHANGED,
                "Source media changed while it was being observed",
                ExportPhase.PREFLIGHT,
                path=str(canonical),
                diagnostics=(str(error),),
            ) from error
        if (
            before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or media_file_identity(before) != media_file_identity(after)
        ):
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_CHANGED,
                "Source media changed while it was being observed",
                ExportPhase.PREFLIGHT,
                path=str(canonical),
            )
        return SourceMediaRevision(
            job_id=self._job_id,
            media_target=request.media_target,
            canonical_path=str(canonical),
            file_identity=media_file_identity(after),
            size_bytes=after.st_size,
            modified_time_ns=after.st_mtime_ns,
            observed_at_ns=time_ns(),
            streams=streams,
        )


def inspect_pyav_capability(spec: ResolvedEncodingSpec) -> CapabilityReport:
    if not isinstance(spec, ResolvedEncodingSpec):
        raise TypeError("spec must be a ResolvedEncodingSpec")
    issues: list[CapabilityIssue] = []
    diagnostics: list[str] = []
    try:
        av = _load_pyav()
    except ExportBackendError as error:
        issues.append(CapabilityIssue("pyav", error.code.value, error.message))
        return CapabilityReport(spec=spec, supported=False, issues=tuple(issues))

    _inspect_codec(
        av,
        spec.video_encoder_name,
        "video",
        spec.encoder_input_pixel_format,
        issues,
        diagnostics,
    )
    _inspect_codec(
        av,
        spec.audio_encoder_name,
        "audio",
        spec.encoder_input_sample_format,
        issues,
        diagnostics,
    )
    try:
        av.format.ContainerFormat(spec.muxer_name, "w")
    except Exception as error:
        diagnostics.append(str(error))
        issues.append(
            CapabilityIssue(
                "muxer",
                "muxer_unavailable",
                "The required MP4 muxer is unavailable",
            )
        )
    available_filters = set(getattr(av.filter, "filters_available", ()))
    for name in sorted(_REQUIRED_FILTERS - available_filters):
        issues.append(CapabilityIssue("filter", "filter_unavailable", name))

    if not issues:
        try:
            _minimal_roundtrip_probe(av, spec)
        except Exception as error:
            diagnostics.append(str(error))
            issues.append(
                CapabilityIssue(
                    "prepared_session",
                    "context_open_failed",
                    "The resolved spec failed its minimal encoder/muxer round-trip",
                )
            )
    return CapabilityReport(
        spec=spec,
        supported=not issues,
        issues=tuple(issues),
        provider_identity=f"pyav:{av.__version__}/{spec.video_encoder_name}",
        ffmpeg_version=str(av.ffmpeg_version_info),
        diagnostics=tuple(diagnostics),
    )


def export_with_pyav(
    request: ExportBackendRequest,
    *,
    cancelled: Callable[[], bool] | None = None,
    phase_changed: Callable[[ExportPhase], None] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> ExportReceipt:
    if not isinstance(request, ExportBackendRequest):
        raise TypeError("request must be an ExportBackendRequest")
    is_cancelled = cancelled or _never_cancelled
    target = Path(request.target_path)
    temp: Path | None = None
    report_phase = phase_changed or _ignore_phase
    report_progress = progress or _ignore_progress
    try:
        report_phase(ExportPhase.RESOLVE)
        _check_cancelled(is_cancelled, ExportPhase.RESOLVE)
        _validate_request_spec(request)

        report_phase(ExportPhase.PREFLIGHT)
        capability = inspect_pyav_capability(request.spec)
        if not capability.supported:
            issue = capability.issues[0]
            code = (
                ExportBackendErrorCode.FILTER_UNAVAILABLE
                if issue.field == "filter"
                else ExportBackendErrorCode.PROVIDER_UNAVAILABLE
            )
            raise _export_backend_error(
                code,
                "The explicit encoding provider cannot prepare this resolved spec",
                ExportPhase.PREFLIGHT,
                details={"field": issue.field, "reason": issue.code},
                diagnostics=capability.diagnostics,
            )

        observer = PyAVSourceRevisionObserver(request.job_id)
        baselines: dict[LocalSemanticMediaTarget, SourceMediaRevision] = {}
        for source_request in request.plan.source_revision_requests:
            baselines[source_request.media_target] = observer.observe(
                source_request,
            )
        _validate_audio_observations(request.plan, baselines)
        _check_cancelled(is_cancelled, ExportPhase.PREFLIGHT)
        target = _validate_target(request)
        temp = (
            target.parent
            / f".{target.name}.movix-{request.job_id}-{uuid4().hex}.tmp.mp4"
        )
        _exclusive_reserve(temp)
        started = monotonic()
        write_result = _write_output(
            request,
            temp,
            observer,
            baselines,
            is_cancelled,
            report_phase,
            report_progress,
        )
        report_phase(ExportPhase.VERIFY)
        _check_cancelled(is_cancelled, ExportPhase.VERIFY)
        validation = _validate_output(
            temp,
            request.plan,
            request.spec,
            is_cancelled,
        )
        report_phase(ExportPhase.PUBLISH)
        _check_cancelled(is_cancelled, ExportPhase.PUBLISH)
        _revalidate_all(request, observer, baselines, phase=ExportPhase.PUBLISH)
        _check_cancelled(is_cancelled, ExportPhase.PUBLISH)
        _sync_file(temp)
        output_size_bytes = _output_size(temp)
        receipt = ExportReceipt(
            job_id=request.job_id,
            target_path=str(target),
            spec=request.spec,
            source_revisions=tuple(
                baselines[item.media_target]
                for item in request.plan.source_revision_requests
            ),
            validation=validation,
            output_size_bytes=output_size_bytes,
            elapsed_seconds=monotonic() - started,
            peak_buffer_bytes=write_result.peak_buffer_bytes,
            color_assumptions=write_result.color_assumptions,
        )
        _check_cancelled(is_cancelled, ExportPhase.PUBLISH)
        publication = publish_target(
            temp,
            target,
            observation=request.target_observation,
        )
        return replace(receipt, publication=publication)
    except _ExportCancelled as error:
        failure = build_failure_report(target, temp)
        raise _export_backend_error(
            ExportBackendErrorCode.CANCELLED,
            "Export was cancelled",
            error.phase,
            path=str(target),
            publication=failure,
        ) from error
    except ExportBackendError as error:
        if error.publication is not None:
            raise
        raise replace(
            error,
            publication=build_failure_report(target, temp),
        ) from error
    except (KeyboardInterrupt, SystemExit):
        if temp is not None:
            build_failure_report(target, temp)
        raise
    except Exception as error:
        failure = build_failure_report(target, temp)
        raise _UnexpectedBackendFailure(failure, error) from error


def _write_output(
    request: ExportBackendRequest,
    temp: Path,
    observer: PyAVSourceRevisionObserver,
    baselines: dict[str, SourceMediaRevision],
    cancelled: Callable[[], bool],
    phase_changed: Callable[[ExportPhase], None],
    progress: Callable[[int, int], None],
) -> _WriteOutputResult:
    av = _load_pyav()
    options = {"movflags": "+faststart"} if request.spec.faststart else {}
    try:
        container = av.open(str(temp), mode="w", format=request.spec.muxer_name, options=options)
    except (OSError, av.error.FFmpegError) as error:
        raise _map_output_open_error(temp, error) from error
    video_stream = None
    audio_stream = None
    try:
        video_stream, audio_stream = _configure_output_streams(
            container,
            request.spec,
            has_audio=request.plan.has_audio_stream,
        )
        phase_changed(ExportPhase.RENDER)
        progress(0, 0)
        color_assumptions: dict[
            tuple[str, str, LocalSemanticMediaTarget], SourceColorAssumption
        ] = {}
        revalidation = _SourceRevalidation(request, observer, baselines)
        video_iter = _iter_video_frames(
            request,
            revalidation,
            cancelled,
            lambda assumption: color_assumptions.setdefault(
                (
                    assumption.asset_id,
                    assumption.core_stream_id,
                    assumption.media_target,
                ),
                assumption,
            ),
        )
        audio_iter = (
            _iter_audio_blocks(request, revalidation, cancelled)
            if request.plan.has_audio_stream
            else iter(())
        )
        next_video = _next_or_none(video_iter)
        next_audio = _next_or_none(audio_iter)
        peak_buffer_bytes = 0
        completed_video_frames = 0
        completed_audio_frames = 0
        while next_video is not None or next_audio is not None:
            _check_cancelled(cancelled, ExportPhase.RENDER)
            render_audio = next_video is None or (
                next_audio is not None
                and Fraction(next_audio.descriptor.start_sample, 48_000)
                < Fraction(
                    next_video.descriptor.frame_index,
                    1,
                )
                * request.spec.video_time_base
            )
            if render_audio:
                assert next_audio is not None and audio_stream is not None
                peak_buffer_bytes = max(peak_buffer_bytes, len(next_audio.payload))
                frame = _audio_frame_from_s16(av, next_audio)
                _encode_and_mux(container, audio_stream, frame, ExportPhase.RENDER)
                completed_audio_frames = next_audio.descriptor.end_sample
                progress(completed_video_frames, completed_audio_frames)
                next_audio = _next_or_none(audio_iter)
            else:
                assert next_video is not None
                peak_buffer_bytes = max(
                    peak_buffer_bytes,
                    request.spec.width * request.spec.height * 3 // 2,
                )
                _encode_and_mux(
                    container,
                    video_stream,
                    next_video.payload,
                    ExportPhase.RENDER,
                )
                completed_video_frames = next_video.descriptor.frame_index + 1
                progress(completed_video_frames, completed_audio_frames)
                next_video = _next_or_none(video_iter)

        phase_changed(ExportPhase.FLUSH)
        _check_cancelled(cancelled, ExportPhase.FLUSH)
        for stream in (video_stream, audio_stream):
            if stream is None:
                continue
            _encode_and_mux(container, stream, None, ExportPhase.FLUSH)
    except ExportBackendError:
        _close_after_failure(container)
        raise
    except _ExportCancelled:
        _close_after_failure(container)
        raise
    except (OSError, av.error.FFmpegError) as error:
        _close_after_failure(container)
        raise _export_backend_error(
            ExportBackendErrorCode.MUXER_WRITE_FAILED,
            "PyAV/FFmpeg failed while rendering or muxing",
            ExportPhase.RENDER,
            path=str(temp),
            diagnostics=(str(error),),
        ) from error
    try:
        container.close()
    except (OSError, av.error.FFmpegError) as error:
        raise _export_backend_error(
            ExportBackendErrorCode.MUXER_WRITE_FAILED,
            "FFmpeg failed while closing the MP4 container",
            ExportPhase.FLUSH,
            path=str(temp),
            diagnostics=(str(error),),
        ) from error
    return _WriteOutputResult(
        peak_buffer_bytes=peak_buffer_bytes,
        color_assumptions=tuple(color_assumptions.values()),
    )


def _close_after_failure(container: Any) -> None:
    try:
        container.close()
    except Exception:
        pass


def _caption_paint(layer: object) -> object | None:
    """Build the shared caption paint DTO for one frozen frame target."""

    if layer is None:
        return None
    from movix.media.caption_rendering import CaptionPaint

    return CaptionPaint(
        text=layer.text,
        style=layer.style,
        allow_fallback=False,
    )


def _paint_caption(
    canvas_rgb24: bytes,
    canvas: ProgramCanvas,
    paint: object,
    layer: object,
) -> bytes:
    """Paint the frozen cue with the single shared renderer.

    A reliable burn-in never accepts fallback glyphs: a missing font or glyph at
    render time fails the job instead of silently painting a different face or
    dropping characters.
    """

    from movix.media.caption_rendering import paint_caption_on_canvas

    painted, report = paint_caption_on_canvas(canvas_rgb24, canvas, paint)
    if report.used_fallback or report.missing_glyphs:
        raise _export_backend_error(
            ExportBackendErrorCode.CAPTION_FONT_UNAVAILABLE,
            "Reliable burn-in requires an available font and glyph coverage",
            ExportPhase.RENDER,
            entity_id=getattr(layer, "cue_id", None),
            details={
                "reason": "caption_font_unavailable",
                "cue_id": getattr(layer, "cue_id", ""),
                "missing_glyphs": ",".join(
                    str(value) for value in report.missing_glyphs
                ),
            },
        )
    return painted


def _graphics_paint(
    target: object,
    plan: ExportPlan,
    canvas: ProgramCanvas,
) -> object | None:
    """Build the shared graphics paint DTO for one frozen frame target.

    Every visible object keeps the Fade alpha resolved by the one Core policy for
    this exact output frame, so Export and Preview paint the same per-frame
    result. Animation stickers are rasterized from the plan's frozen resolution,
    so a job never reads different sticker bytes than the plan admitted.
    Burn-in never allows a fallback face.
    """

    layers = getattr(target, "graphics_layers", ())
    if not layers:
        return None
    from movix.core import AnimationStickerObject
    from movix.media import render_animation_sticker
    from movix.media.graphics_rendering import GraphicsObjectPaint, GraphicsPaint

    timeline_time = target.timeline_time
    resolutions = {
        resolution.resource.id: resolution
        for resolution in plan.animation_resolutions
    }
    objects = []
    for layer in layers:
        sticker = None
        if isinstance(layer.graphics, AnimationStickerObject):
            resolution = resolutions.get(layer.graphics.resource_id)
            if resolution is None or not resolution.is_resolved:
                raise _export_backend_error(
                    ExportBackendErrorCode.ANIMATION_RESOURCE_UNAVAILABLE,
                    "Animation sticker document is not available for this plan",
                    ExportPhase.RENDER,
                    entity_id=layer.object_id,
                    details={
                        "reason": "animation_resource_unavailable",
                        "resource_id": layer.graphics.resource_id,
                    },
                )
            sticker = render_animation_sticker(
                resolution,
                sticker=layer.graphics,
                at=timeline_time,
                canvas=canvas,
            )
        alpha = layer.alpha_at(timeline_time)
        if isinstance(layer.graphics, AnimationStickerObject):
            alpha = alpha * layer.graphics.opacity
        objects.append(
            GraphicsObjectPaint(
                graphic=layer.graphics,
                opacity=alpha,
                reveal_elapsed=layer.reveal_elapsed_at(timeline_time),
                sticker=sticker,
            )
        )
    return GraphicsPaint(objects=tuple(objects), allow_fallback=False)


def _paint_graphics(
    canvas_rgb24: bytes,
    canvas: ProgramCanvas,
    paint: object,
    target: object,
) -> bytes:
    """Paint the frozen Title/Graphics objects with the single shared stage.

    A reliable burn-in requires every font family to be installed and every
    character to be covered by the selected face; anything else fails the job
    instead of silently painting a substituted face.
    """

    from movix.media.graphics_rendering import (
        graphics_font_reliability,
        paint_graphics_on_canvas,
    )

    for resolution in graphics_font_reliability(paint):
        if resolution.available and not resolution.missing_glyphs:
            continue
        raise _export_backend_error(
            ExportBackendErrorCode.GRAPHICS_FONT_UNAVAILABLE,
            "Reliable burn-in requires an available font and glyph coverage",
            ExportPhase.RENDER,
            entity_id=resolution.object_id,
            details={
                "reason": "graphics_font_unavailable",
                "object_id": resolution.object_id,
                "font_family": resolution.requested.family,
                "available": resolution.available,
                "missing_glyphs": ",".join(
                    str(value) for value in resolution.missing_glyphs
                ),
            },
        )
    painted, report = paint_graphics_on_canvas(canvas_rgb24, canvas, paint)
    if report.used_fallback or report.missing_glyphs:
        raise _export_backend_error(
            ExportBackendErrorCode.GRAPHICS_FONT_UNAVAILABLE,
            "Reliable burn-in requires an available font and glyph coverage",
            ExportPhase.RENDER,
            details={
                "reason": "graphics_font_unavailable",
                "missing_glyphs": ",".join(
                    str(value) for value in report.missing_glyphs
                ),
            },
        )
    return painted


def _iter_video_frames(
    request: ExportBackendRequest,
    revalidation: _SourceRevalidation,
    cancelled: Callable[[], bool],
    color_assumption: Callable[[SourceColorAssumption], None],
) -> Iterator[_BufferedFrame]:
    av = _load_pyav()
    canvas = ProgramCanvas(request.spec.width, request.spec.height, Fraction(1, 1))
    encoder = _CanvasEncoderConverter(
        av,
        request.spec.width,
        request.spec.height,
        request.spec,
    )
    sessions: dict[tuple[object, ...], _VideoSegmentSession] = {}
    try:
        for frame_index in range(request.plan.video_frame_count):
            _check_cancelled(cancelled, ExportPhase.RENDER)
            target = resolve_export_video_frame(request.plan, frame_index)
            descriptor = VideoFrameDescriptor(frame_index, frame_index, 1)
            caption = _caption_paint(target.caption_layer)
            graphics = _graphics_paint(target, request.plan, canvas)
            if target.kind is ExportVideoFrameKind.BLACK:
                if caption is None and graphics is None:
                    payload = _black_video_frame(av, request.spec, descriptor)
                else:
                    canvas_rgb24 = compose_program_canvas_layers(canvas, ())
                    if graphics is not None:
                        canvas_rgb24 = _paint_graphics(
                            canvas_rgb24,
                            canvas,
                            graphics,
                            target,
                        )
                    if caption is not None:
                        canvas_rgb24 = _paint_caption(
                            canvas_rgb24,
                            canvas,
                            caption,
                            target.caption_layer,
                        )
                    payload = encoder.convert(
                        canvas_rgb24, descriptor, request.spec
                    )
            else:
                layers: list[CanvasCompositorLayer] = []
                # Every output frame that consumes at least one physical source
                # is one consumption checkpoint: one lightweight revision check
                # per source per frame, independent of whether this frame
                # reuses an existing decode session. A long video-only render
                # must therefore still run the bounded container-level
                # revalidation, not only its first session creation.
                checked: set[LocalSemanticMediaTarget] = set()
                for layer_target in target.layer_targets:
                    source = layer_target.source
                    if source.media_target not in checked:
                        revalidation.check(
                            source.media_target,
                            phase=ExportPhase.RENDER,
                        )
                        checked.add(source.media_target)
                    # One decode cursor per physical source **and exact
                    # source/program offset**. Transition layers on the same
                    # physical source have different offsets and must not share
                    # a cursor: alternating forward samples would otherwise ask
                    # the same cursor to move backwards silently. Keying by the
                    # offset still reuses the cursor across transition frames of
                    # the same side.
                    segment = request.plan.segments[target.segment_index]
                    offset = (
                        source.source_range.start.to_fraction()
                        - segment.timeline_range.start.to_fraction()
                        * source.speed
                        if not source.hold
                        else source.source_range.start.to_fraction()
                    )
                    key = (
                        source.media_target,
                        source.asset_id,
                        source.stream_id,
                        source.binding,
                        offset,
                    )
                    session = sessions.get(key)
                    if session is None:
                        session = _VideoSegmentSession(
                            source,
                            request.spec,
                            color_assumption,
                        )
                        sessions[key] = session
                    decoded = session.render(layer_target.sample_time)
                    layers.append(
                        CanvasCompositorLayer(
                            decoded.payload,
                            decoded.width,
                            decoded.height,
                            source.display_transform,
                            decoded.source_pixel_aspect_ratio,
                            source.transform,
                            source.opacity,
                            source.blend_mode,
                            transition_group=source.transition_group,
                            effects=source.effects,
                            color=source.color,
                            lut=source.lut,
                            mix_weight=source.mix_weight,
                            fade_color=(
                                None
                                if source.fade_color is None
                                else (
                                    source.fade_color.red,
                                    source.fade_color.green,
                                    source.fade_color.blue,
                                )
                            ),
                        )
                    )
                canvas_rgb24 = compose_program_canvas_layers(canvas, layers)
                if graphics is not None:
                    canvas_rgb24 = _paint_graphics(
                        canvas_rgb24,
                        canvas,
                        graphics,
                        target,
                    )
                if caption is not None:
                    canvas_rgb24 = _paint_caption(
                        canvas_rgb24,
                        canvas,
                        caption,
                        target.caption_layer,
                    )
                payload = encoder.convert(canvas_rgb24, descriptor, request.spec)
            yield _BufferedFrame(descriptor, payload)
    finally:
        for session in sessions.values():
            session.close()


def _iter_audio_blocks(
    request: ExportBackendRequest,
    revalidation: _SourceRevalidation,
    cancelled: Callable[[], bool],
) -> Iterator[_BufferedAudio]:
    partition = _AudioBlockPartitionValidator(request.plan.audio_frame_count)
    block_size = request.execution_policy.audio_block_frames
    # One mixer session for the whole job: the stateful insert chain and the
    # Program limiter of Export continue across audio blocks exactly like one
    # continuous Preview playback, so both consumers execute one DSP stream.
    mixer = create_audio_mix_session()
    try:
        for segment in request.plan.segments:
            start = segment.audio_output_window.start_frame
            end = segment.audio_output_window.end_frame
            while start < end:
                _check_cancelled(cancelled, ExportPhase.RENDER)
                block_end = min(start + block_size, end)
                descriptor = AudioBlockDescriptor(start, block_end - start)
                partition.accept(descriptor)
                payload = _mix_audio_chunk(
                    request,
                    segment,
                    descriptor,
                    revalidation,
                    cancelled,
                    mixer,
                )
                yield _BufferedAudio(descriptor, payload)
                start = block_end
    finally:
        close = getattr(mixer, "close", None)
        if callable(close):
            close()
    padding = request.plan.audio_padding_window
    if padding is not None:
        start = padding.start_frame
        while start < padding.end_frame:
            _check_cancelled(cancelled, ExportPhase.RENDER)
            block_end = min(start + block_size, padding.end_frame)
            descriptor = AudioBlockDescriptor(start, block_end - start)
            partition.accept(descriptor)
            yield _BufferedAudio(descriptor, bytes(descriptor.sample_count * 4))
            start = block_end
    partition.finish()


def _validate_audio_observations(
    plan: ExportPlan,
    baselines: dict[LocalSemanticMediaTarget, SourceMediaRevision],
) -> None:
    for segment in plan.segments:
        for source in segment.audio_contributions:
            if source.binding is None or source.binding.kind is not StreamKind.AUDIO:
                raise _export_backend_error(
                    ExportBackendErrorCode.MEDIA_BINDING_MISSING,
                    "Audio contribution has no approved exact binding",
                    ExportPhase.PREFLIGHT,
                    path=source.media_target.normalized_absolute_path,
                )
            _approved_audio_observation(source, baselines)


def _approved_audio_observation(
    source: AudioRenderSource,
    baselines: dict[LocalSemanticMediaTarget, SourceMediaRevision],
) -> ObservedSourceStream:
    revision = baselines[source.media_target]
    for observation in revision.streams:
        if (
            observation.asset_id == source.asset_id
            and observation.core_stream_id == source.stream_id
        ):
            if observation.sample_rate is None:
                raise _export_backend_error(
                    ExportBackendErrorCode.RESAMPLE_FAILED,
                    "Approved audio observation has no sample rate",
                    ExportPhase.PREFLIGHT,
                    path=revision.canonical_path,
                )
            return observation
    raise _export_backend_error(
        ExportBackendErrorCode.MEDIA_REVISION_UNVERIFIABLE,
        "Approved audio observation is missing the exact stream",
        ExportPhase.PREFLIGHT,
        path=revision.canonical_path,
    )


class _VideoSegmentSession:
    def __init__(
        self,
        source: VideoRenderSource,
        spec: ResolvedEncodingSpec,
        color_assumption: Callable[[SourceColorAssumption], None],
    ) -> None:
        binding = _require_binding(source.binding, StreamKind.VIDEO)
        path = _local_media_path(source.media_target)
        av = _load_pyav()
        try:
            self._container = av.open(str(path), mode="r")
            self._stream = select_bound_pyav_stream(self._container, binding)
        except MediaError as error:
            raise _map_media_error(error, ExportPhase.RENDER, str(path)) from error
        except (OSError, av.error.FFmpegError) as error:
            raise _export_backend_error(
                ExportBackendErrorCode.DECODER_FAILED,
                "Bound video source cannot be opened",
                ExportPhase.RENDER,
                path=str(path),
                diagnostics=(str(error),),
            ) from error
        self._source = source
        self._spec = spec
        self._path = path
        self._color_assumption = color_assumption
        self._time_base = _positive_fraction(self._stream.time_base, "video time base")
        self._physical_first = _first_presentation_time(
            av,
            path,
            self._stream,
            binding,
        )
        # The declared stream duration is an approved header fact; it bounds
        # how far the final decoded frame may legitimately stand in for later
        # program times. It is never used to decide which frame owns a PTS.
        self._physical_end = (
            None
            if source.stream_duration is None
            else self._physical_first.to_fraction()
            + source.stream_duration.to_fraction()
        )
        self._frames: Iterator[Any] | None = None
        self._previous: Any | None = None
        self._previous_time: Fraction | None = None
        self._previous_duration: Fraction | None = None
        self._next: Any | None = None
        self._next_time: Fraction | None = None
        self._attributes: tuple[object, ...] | None = None
        self._converter: _Rgb24LayerConverter | None = None

    def render(self, sample_time: Time) -> _DecodedLayer:
        physical_target = self._physical_first.to_fraction() + sample_time.to_fraction()
        if self._frames is None:
            timestamp = _floor_fraction(physical_target / self._time_base)
            try:
                self._container.seek(
                    timestamp,
                    backward=True,
                    any_frame=False,
                    stream=self._stream,
                )
                self._frames = iter(self._container.decode(self._stream))
            except Exception as error:
                raise _export_backend_error(
                    ExportBackendErrorCode.DECODER_FAILED,
                    "Unable to seek bound video stream",
                    ExportPhase.RENDER,
                    diagnostics=(str(error),),
                ) from error
        selected = self._select_at(physical_target)
        attributes = _frame_attribute_signature(selected)
        if self._attributes is None:
            self._attributes = attributes
        elif attributes != self._attributes:
            raise _export_backend_error(
                ExportBackendErrorCode.SOURCE_ATTRIBUTE_CHANGED,
                "Consumed source frames change an unsupported stream attribute",
                ExportPhase.RENDER,
                path=str(self._path),
            )
        if self._converter is None:
            observation = _source_color_observation(selected, self._stream)
            confirmed = _confirmed_source_color_fields(
                self._source, self._path
            )
            decision = validate_source_color(
                observation,
                self._spec,
                confirmed_missing_fields=confirmed,
            )
            if decision.assumed_bt709_limited:
                self._color_assumption(
                    _source_color_assumption(self._source, observation, decision)
                )
            self._converter = _Rgb24LayerConverter(_load_pyav(), selected)
        output = self._converter.convert(selected)
        return _DecodedLayer(
            width=output.width,
            height=output.height,
            payload=_tight_rgb24_plane(output),
            source_pixel_aspect_ratio=_stream_pixel_aspect_ratio(self._stream),
        )

    def _select_at(self, target: Fraction) -> Any:
        """Return the decoded frame whose presentation time owns ``target``.

        Selection is a pure real-PTS zero-order hold: the latest decoded frame
        at or before the target owns it, so legal variable frame intervals are
        never treated as missing frames. Reaching the end of the bound stream is
        different: if the target is not backed by any decoded frame interval or
        the approved declared duration, the source cannot supply the consumed
        range and the job fails typed instead of repeating the final frame
        indefinitely.
        """

        assert self._frames is not None
        while self._next_time is None or self._next_time <= target:
            if self._next is not None:
                self._previous = self._next
                self._previous_time = self._next_time
                self._previous_duration = _frame_duration(self._next)
            try:
                candidate = next(self._frames)
            except StopIteration:
                self._next = None
                self._next_time = None
                break
            candidate_time = _frame_presentation_time(candidate)
            if self._previous_time is not None and candidate_time <= self._previous_time:
                raise _export_backend_error(
                    ExportBackendErrorCode.TIMESTAMP_VIOLATION,
                    "Decoded video PTS is not strictly increasing",
                    ExportPhase.RENDER,
                )
            self._next = candidate
            self._next_time = candidate_time
            if candidate_time > target:
                break
        if self._next_time == target and self._next is not None:
            return self._next
        if self._previous is not None and self._previous_time is not None:
            if self._next is None:
                self._require_target_is_backed(target)
            return self._previous
        if self._next is not None and self._next_time == target:
            return self._next
        raise _export_backend_error(
            ExportBackendErrorCode.DECODER_FAILED,
            "No decoded video frame owns the requested physical PTS",
            ExportPhase.RENDER,
            details={"target": target},
        )

    def _require_target_is_backed(self, target: Fraction) -> None:
        """Reject a consumed range that the ended source cannot supply."""

        bounds: list[Fraction] = []
        if (
            self._previous_time is not None
            and self._previous_duration is not None
        ):
            bounds.append(self._previous_time + self._previous_duration)
        if self._physical_end is not None:
            bounds.append(self._physical_end)
        if bounds:
            backed_until = min(bounds)
        elif self._previous_time is not None:
            # No declared duration and no frame duration: only the frame's own
            # presentation time is provable, so any hold beyond it is unproven.
            backed_until = self._previous_time
        else:
            return
        if target > backed_until + self._time_base:
            raise _export_backend_error(
                ExportBackendErrorCode.SOURCE_EOF_EARLY,
                "Bound video source ended before the consumed range",
                ExportPhase.RENDER,
                path=str(self._path),
                details={
                    "target": str(target),
                    "backed_until": str(backed_until),
                },
            )

    def close(self) -> None:
        _close_after_failure(self._container)


def _stream_pixel_aspect_ratio(stream: Any) -> Fraction:
    """Read the bound stream's exact square/non-square pixel aspect ratio.

    An absent or unreadable sample aspect ratio is the explicit square-pixel
    normalization already used by media observation; an explicit non-1:1 value
    is preserved.  The value describes the physical source only and never
    overrides the Program canvas.
    """

    value = getattr(stream, "sample_aspect_ratio", None)
    if value is None:
        value = getattr(getattr(stream, "codec_context", None), "sample_aspect_ratio", None)
    try:
        ratio = Fraction(value) if value is not None else None
    except (TypeError, ValueError, ZeroDivisionError):
        ratio = None
    if ratio is None or ratio <= 0:
        return Fraction(1, 1)
    return ratio


@dataclass(frozen=True, slots=True)
class _DecodedLayer:
    """One decoded layer normalized to the shared compositor's RGB24 input."""

    width: int
    height: int
    payload: bytes
    source_pixel_aspect_ratio: Fraction


def _tight_rgb24_plane(frame: Any) -> bytes:
    plane = frame.planes[0]
    row_bytes = int(frame.width) * 3
    line_size = int(plane.line_size)
    data = bytes(plane)
    if line_size == row_bytes:
        return data[: row_bytes * int(frame.height)]
    return b"".join(
        data[y * line_size : y * line_size + row_bytes]
        for y in range(int(frame.height))
    )


class _Rgb24LayerConverter:
    """Normalize one decoded source frame into the shared compositor input.

    This keeps only the source color normalization (BT.709) and the
    RGB24 conversion; the Core display transform, source PAR, Clip Transform
    and composition are owned by the single shared `movix.media` compositor.
    """

    def __init__(self, av: Any, template: Any) -> None:
        graph = av.filter.Graph()
        first = graph.add_buffer(template=template)
        source_range = (
            "pc"
            if _source_is_full_range(template.color_range, template.format.name)
            else "tv"
        )
        nodes = [
            first,
            graph.add(
                "colorspace",
                f"iall=bt709:irange={source_range}:all=bt709:range={source_range}",
            ),
            graph.add("format", "pix_fmts=rgb24"),
        ]
        sink = graph.add("buffersink")
        nodes.append(sink)
        graph.link_nodes(*nodes)
        graph.configure()
        self._graph = graph
        self._source = first
        self._sink = sink

    def convert(self, frame: Any) -> Any:
        try:
            self._source.push(frame)
            return self._sink.pull()
        except Exception as error:
            raise _export_backend_error(
                ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED,
                "FFmpeg could not normalize the decoded source to RGB24",
                ExportPhase.RENDER,
                diagnostics=(str(error),),
            ) from error


class _CanvasEncoderConverter:
    """Normalize the composited Canvas RGB24 to the encoder pixel format.

    Export keeps only the `colorspace` + `format` conversion (RGB24 ->
    yuv420p/BT.709 limited); the removed `overlay`/`scale`/`pad`/`hflip`/
    `transpose` filtergraph composition no longer exists.
    """

    def __init__(
        self,
        av: Any,
        width: int,
        height: int,
        spec: ResolvedEncodingSpec,
    ) -> None:
        template = av.VideoFrame(width, height, "rgb24")
        template.time_base = Fraction(1, 1)
        graph = av.filter.Graph()
        first = graph.add_buffer(template=template)
        nodes = [
            first,
            graph.add("colorspace", "iall=bt709:irange=tv:all=bt709:range=tv"),
            graph.add("format", f"pix_fmts={spec.encoder_input_pixel_format}"),
        ]
        sink = graph.add("buffersink")
        nodes.append(sink)
        graph.link_nodes(*nodes)
        graph.configure()
        self._av = av
        self._graph = graph
        self._source = first
        self._sink = sink
        self._width = width
        self._height = height

    def convert(
        self,
        payload: bytes,
        descriptor: VideoFrameDescriptor,
        spec: ResolvedEncodingSpec,
    ) -> Any:
        frame = self._av.VideoFrame(self._width, self._height, "rgb24")
        plane = frame.planes[0]
        row_bytes = self._width * 3
        line_size = int(plane.line_size)
        if line_size == row_bytes:
            plane.update(payload)
        else:
            buffer = bytearray(line_size * self._height)
            for y in range(self._height):
                start = y * row_bytes
                target = y * line_size
                buffer[target : target + row_bytes] = payload[start : start + row_bytes]
            plane.update(bytes(buffer))
        try:
            self._source.push(frame)
            output = self._sink.pull()
        except Exception as error:
            raise _export_backend_error(
                ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED,
                "FFmpeg could not encode the composited Canvas",
                ExportPhase.RENDER,
                diagnostics=(str(error),),
            ) from error
        output.color_primaries = _FFMPEG_BT709
        output.color_trc = _FFMPEG_BT709
        output.colorspace = _FFMPEG_BT709
        output.color_range = _FFMPEG_LIMITED
        _set_video_descriptor(output, descriptor, spec)
        return output


def _mix_audio_chunk(
    request: ExportBackendRequest,
    segment: RenderSegment,
    descriptor: AudioBlockDescriptor,
    revalidation: _SourceRevalidation,
    cancelled: Callable[[], bool],
    mixer: object,
) -> bytes:
    frame_bytes = bytes_per_output_frame(_AUDIO_OUTPUT_SPEC)
    start = Time(descriptor.start_sample, _AUDIO_OUTPUT_SPEC.sample_rate)
    end = Time(descriptor.end_sample, _AUDIO_OUTPUT_SPEC.sample_rate)
    timeline_range = TimeRange.from_start_end(start, end)
    contributions: list[AudioMixContribution] = []
    checked: set[LocalSemanticMediaTarget] = set()
    for source in segment.audio_contributions:
        # One revalidation per physical source per block: two Elements of the
        # same file must not each pay for the same check.
        if source.media_target not in checked:
            revalidation.check(source.media_target, phase=ExportPhase.RENDER)
            checked.add(source.media_target)
        observation = _approved_audio_observation(
            source,
            {source.media_target: revalidation.baseline(source.media_target)},
        )
        source_start = source.source_range.start + Time.seconds(
            (start - segment.timeline_range.start).to_fraction()
            * source.speed
        )
        contributions.append(
            AudioMixContribution(
                track_id=source.track_id,
                level_db=source.level_db,
                channels=source.channels,
                fade=source.fade,
                speed=source.speed,
                clip_id=source.clip_id,
                effects=source.effects,
                media_path=_local_media_path(source.media_target),
                source_range=TimeRange(
                    source_start,
                    Time.seconds(
                        timeline_range.duration.to_fraction() * source.speed
                    ),
                ),
                binding=source.binding,
                physical_first_presentation_time=(
                    observation.first_presentation_time
                ),
                source_sample_rate=observation.sample_rate,
            )
        )
    mix_request = AudioMixRequest(
        timeline_range=timeline_range,
        output_spec=_AUDIO_OUTPUT_SPEC,
        contributions=tuple(contributions),
        block_target=timeline_range.duration,
        limiter=request.plan.audio_limiter,
    )
    try:
        mixed = decode_and_mix_audio(
            mix_request,
            cancelled=cancelled,
            mixer=mixer,
        )
    except AudioDecodeCancelled as error:
        raise _ExportCancelled(ExportPhase.RENDER) from error
    except MediaError as error:
        raise _map_media_error(
            error,
            ExportPhase.RENDER,
            str(contributions[0].media_path) if contributions else "",
        ) from error
    payload = mixed.payload
    expected = descriptor.sample_count * frame_bytes
    if len(payload) != expected:
        raise _export_backend_error(
            ExportBackendErrorCode.FRAME_COUNT_MISMATCH,
            "Mixed PCM payload does not match its absolute sample window",
            ExportPhase.RENDER,
            details={"expected_bytes": expected, "actual_bytes": len(payload)},
        )
    return payload


def _configure_output_streams(
    container: Any,
    spec: ResolvedEncodingSpec,
    *,
    has_audio: bool,
) -> tuple[Any, Any | None]:
    try:
        video = container.add_stream(spec.video_encoder_name, rate=_frame_rate_fraction(spec))
        video.width = spec.width
        video.height = spec.height
        video.pix_fmt = spec.encoder_input_pixel_format
        video.time_base = spec.video_time_base
        video.codec_context.time_base = spec.video_time_base
        video.codec_context.gop_size = spec.gop_size
        video.codec_context.max_b_frames = spec.max_b_frames
        video.codec_context.profile = spec.h264_profile
        video.codec_context.color_primaries = _FFMPEG_BT709
        video.codec_context.color_trc = _FFMPEG_BT709
        video.codec_context.colorspace = _FFMPEG_BT709
        video.codec_context.color_range = _FFMPEG_LIMITED
        video.codec_context.options = _video_codec_options(spec)
        video.metadata.clear()
        audio = None
        if has_audio:
            audio = container.add_stream(spec.audio_encoder_name, rate=spec.audio_sample_rate)
            audio.layout = spec.audio_channel_layout
            audio.bit_rate = spec.audio_bitrate
            audio.codec_context.profile = "LC"
            audio.time_base = Fraction(1, spec.audio_sample_rate)
            audio.codec_context.time_base = Fraction(1, spec.audio_sample_rate)
            audio.metadata.clear()
        container.metadata.clear()
        container.metadata["encoder"] = (
            f"Movix/{spec.profile_family.value}/{spec.profile_revision}/"
            f"{spec.provider_id}/{spec.provider_revision}"
        )
        return video, audio
    except Exception as error:
        raise _export_backend_error(
            ExportBackendErrorCode.ENCODER_OPEN_FAILED,
            "FFmpeg rejected the resolved encoding spec",
            ExportPhase.PREFLIGHT,
            diagnostics=(str(error),),
        ) from error


def _video_codec_options(spec: ResolvedEncodingSpec) -> dict[str, str]:
    options: dict[str, str] = {}
    if spec.provider_id == ProviderId.LIBX264.value:
        if spec.rate_control_mode is not RateControlMode.CRF:
            raise ValueError("libx264 v1 requires CRF")
        options.update(
            {
                "crf": str(spec.quality_value),
                "preset": str(spec.encoder_preset),
                "level": str(spec.h264_level),
            }
        )
        if spec.scene_cut_policy is SceneCutPolicy.DISABLED:
            options["sc_threshold"] = "0"
    elif spec.provider_id == ProviderId.H264_MF.value:
        options.update(
            {
                "hw_encoding": "0",
                "rate_control": "quality",
                "quality": str(spec.quality_value),
            }
        )
    else:
        raise ValueError(f"Unsupported provider: {spec.provider_id}")
    return options


def _minimal_roundtrip_probe(av: Any, spec: ResolvedEncodingSpec) -> None:
    with TemporaryDirectory(prefix="movix-capability-") as directory:
        path = Path(directory) / "roundtrip.mp4"
        options = {"movflags": "+faststart"} if spec.faststart else {}
        with av.open(
            str(path), mode="w", format=spec.muxer_name, options=options
        ) as container:
            video, audio = _configure_output_streams(container, spec, has_audio=True)
            descriptor = VideoFrameDescriptor(0, 0, 1)
            for packet in video.encode(_black_video_frame(av, spec, descriptor)):
                container.mux(packet)
            audio_frame = av.AudioFrame(format="fltp", layout="stereo", samples=1_024)
            for plane in audio_frame.planes:
                plane.update(bytes(plane.buffer_size))
            audio_frame.sample_rate = spec.audio_sample_rate
            audio_frame.pts = 0
            audio_frame.time_base = Fraction(1, spec.audio_sample_rate)
            assert audio is not None
            for packet in audio.encode(audio_frame):
                container.mux(packet)
            for stream in (video, audio):
                for packet in stream.encode():
                    container.mux(packet)
        if not path.exists() or path.stat().st_size == 0:
            raise RuntimeError("encoder/muxer probe produced no bytes")
        with av.open(str(path), mode="r") as reopened:
            if len(reopened.streams.video) != 1 or len(reopened.streams.audio) != 1:
                raise RuntimeError("encoder/muxer probe stream table is invalid")


def _black_video_frame(
    av: Any,
    spec: ResolvedEncodingSpec,
    descriptor: VideoFrameDescriptor,
) -> Any:
    frame = av.VideoFrame(spec.width, spec.height, spec.encoder_input_pixel_format)
    for index, plane in enumerate(frame.planes):
        value = 16 if index == 0 else 128
        plane.update(bytes([value]) * plane.buffer_size)
    frame.color_primaries = _FFMPEG_BT709
    frame.color_trc = _FFMPEG_BT709
    frame.colorspace = _FFMPEG_BT709
    frame.color_range = _FFMPEG_LIMITED
    _set_video_descriptor(frame, descriptor, spec)
    return frame


def _set_video_descriptor(
    frame: Any,
    descriptor: VideoFrameDescriptor,
    spec: ResolvedEncodingSpec,
) -> None:
    frame.pts = descriptor.pts
    frame.time_base = spec.video_time_base
    frame.duration = descriptor.duration


def _audio_frame_from_s16(av: Any, block: _BufferedAudio) -> Any:
    values = array("h")
    values.frombytes(block.payload)
    if byteorder != "little":
        values.byteswap()
    if len(values) != block.descriptor.sample_count * 2:
        raise _export_backend_error(
            ExportBackendErrorCode.FRAME_COUNT_MISMATCH,
            "PCM block does not contain stereo Int16 samples",
            ExportPhase.RENDER,
        )
    frame = av.AudioFrame(
        format="fltp",
        layout="stereo",
        samples=block.descriptor.sample_count,
    )
    left = array("f", (values[index] / 32768.0 for index in range(0, len(values), 2)))
    right = array("f", (values[index] / 32768.0 for index in range(1, len(values), 2)))
    frame.planes[0].update(left.tobytes())
    frame.planes[1].update(right.tobytes())
    frame.sample_rate = 48_000
    frame.pts = block.descriptor.start_sample
    frame.time_base = Fraction(1, 48_000)
    return frame


def _encode_and_mux(container: Any, stream: Any, frame: Any, phase: ExportPhase) -> None:
    try:
        for packet in stream.encode(frame):
            container.mux(packet)
    except Exception as error:
        code = (
            ExportBackendErrorCode.ENCODE_FAILED
            if phase is ExportPhase.RENDER
            else ExportBackendErrorCode.MUXER_WRITE_FAILED
        )
        raise _export_backend_error(
            code,
            "Encoder or muxer rejected canonical input",
            phase,
            diagnostics=(str(error),),
        ) from error


def _validate_output(
    path: Path,
    plan: ExportPlan,
    spec: ResolvedEncodingSpec,
    cancelled: Callable[[], bool],
) -> OutputValidationReport:
    av = _load_pyav()
    try:
        container = av.open(str(path), mode="r")
    except Exception as error:
        raise _export_backend_error(
            ExportBackendErrorCode.OUTPUT_VALIDATION_FAILED,
            "Temporary MP4 cannot be reopened",
            ExportPhase.VERIFY,
            path=str(path),
            diagnostics=(str(error),),
        ) from error
    try:
        if "mp4" not in container.format.name.split(","):
            raise ValueError("output container is not MP4")
        videos = tuple(container.streams.video)
        audios = tuple(container.streams.audio)
        if len(videos) != 1 or len(audios) != (1 if plan.has_audio_stream else 0):
            raise ValueError("unexpected output stream table")
        video = videos[0]
        if video.codec_context.name != "h264":
            raise ValueError("output video codec is not H.264")
        if (
            video.codec_context.width != spec.width
            or video.codec_context.height != spec.height
        ):
            raise ValueError("output canvas does not match the resolved spec")
        decoded_video_frame_count = 0
        first_video_pts: int | None = None
        previous_video_pts: int | None = None
        output_pixel_format: str | None = None
        for frame in container.decode(video):
            _check_cancelled(cancelled, ExportPhase.VERIFY)
            if frame.pts is None or frame.time_base is None:
                raise ValueError("decoded video frame has no PTS")
            frame_pts = int(frame.pts)
            frame_time = Fraction(frame_pts) * Fraction(frame.time_base)
            expected_time = Fraction(decoded_video_frame_count) * spec.video_time_base
            if frame_time != expected_time:
                raise ValueError("decoded video PTS do not match the absolute CFR grid")
            if previous_video_pts is not None and frame_pts <= previous_video_pts:
                raise ValueError("decoded video PTS are not strictly increasing")
            if decoded_video_frame_count == 0:
                first_video_pts = frame_pts
                output_pixel_format = frame.format.name
                if (
                    output_pixel_format not in {"yuv420p", "nv12"}
                    or frame.color_primaries != _FFMPEG_BT709
                    or frame.color_trc != _FFMPEG_BT709
                    or frame.colorspace != _FFMPEG_BT709
                    or frame.color_range != _FFMPEG_LIMITED
                ):
                    raise ValueError(
                        "decoded output does not preserve the color contract"
                    )
            previous_video_pts = frame_pts
            decoded_video_frame_count += 1
        frame = None
        if decoded_video_frame_count != plan.video_frame_count:
            raise ValueError(
                f"video frame count {decoded_video_frame_count} "
                f"!= {plan.video_frame_count}"
            )
        if first_video_pts is None or output_pixel_format is None:
            raise ValueError("output contains no decoded video frame")
        sar = video.sample_aspect_ratio
        if sar is not None and Fraction(sar) != 1:
            raise ValueError("output sample aspect ratio is not square")

        decoded_audio_samples = 0
        if audios:
            audio_codec = audios[0].codec_context
            if audio_codec.name != "aac" or audio_codec.profile != "LC":
                raise ValueError("output audio codec is not AAC-LC")
            if audio_codec.sample_rate != 48_000 or audio_codec.layout.name != "stereo":
                raise ValueError("output audio is not 48 kHz stereo")
            container.seek(0, backward=True, any_frame=False)
            cursor = 0
            has_decoded_audio = False
            for frame in container.decode(audios[0]):
                _check_cancelled(cancelled, ExportPhase.VERIFY)
                if frame.pts is None or frame.time_base is None:
                    raise ValueError("decoded AAC frame has no PTS")
                if not has_decoded_audio:
                    first_audio_time = Fraction(frame.pts) * Fraction(frame.time_base)
                    if first_audio_time != 0:
                        raise ValueError(
                            "decoded AAC presentation does not start at logical zero"
                        )
                    has_decoded_audio = True
                start = _round_exact_sample_time(frame.pts, frame.time_base)
                if start != cursor:
                    raise ValueError("decoded AAC sample grid is not contiguous")
                cursor += frame.samples
            frame = None
            if not has_decoded_audio:
                raise ValueError("planned AAC stream decodes no audio")
            decoded_audio_samples = cursor
            tail_error = decoded_audio_samples - plan.audio_frame_count
            if tail_error < 0 or tail_error > 1_024:
                raise ValueError("AAC priming/end padding exceeds the v0.11.2 tolerance")
        else:
            tail_error = 0
        atoms = _top_level_mp4_atoms(path)
        faststart = (
            "moov" in atoms
            and "mdat" in atoms
            and atoms.index("moov") < atoms.index("mdat")
        )
        fragmented = "moof" in atoms
        if spec.faststart and not faststart:
            raise ValueError("MP4 faststart atom order was not produced")
        if fragmented:
            raise ValueError("fragmented MP4 output is outside the v0.11 envelope")
        return OutputValidationReport(
            container="mp4",
            video_codec=video.codec_context.name,
            audio_codec=audios[0].codec_context.name if audios else None,
            width=video.codec_context.width,
            height=video.codec_context.height,
            decoded_video_frame_count=decoded_video_frame_count,
            expected_video_frame_count=plan.video_frame_count,
            decoded_audio_sample_count=decoded_audio_samples,
            expected_audio_sample_count=plan.audio_frame_count if audios else 0,
            audio_tail_error_samples=tail_error,
            first_video_pts=first_video_pts,
            video_pts_strictly_increasing=True,
            output_pixel_format=output_pixel_format,
            color_primaries="bt709",
            color_transfer="bt709",
            color_matrix="bt709",
            color_range="limited",
            sample_aspect_ratio="1:1",
            faststart=faststart,
            fragmented=fragmented,
        )
    except (ExportBackendError, _ExportCancelled):
        raise
    except Exception as error:
        raise _export_backend_error(
            ExportBackendErrorCode.OUTPUT_VALIDATION_FAILED,
            "Temporary MP4 does not satisfy the resolved output contract",
            ExportPhase.VERIFY,
            path=str(path),
            diagnostics=(str(error),),
        ) from error
    finally:
        _close_after_failure(container)


def _confirmed_source_color_fields(
    source: VideoRenderSource,
    path: Path,
) -> tuple[str, ...]:
    """Return the explicitly confirmed missing fields for one frozen source."""

    interpretation = source.color_interpretation
    if interpretation is None:
        return ()
    if interpretation.origin is not ColorInterpretationOrigin.CONFIRMED:
        return ()
    if (
        interpretation.asset_id != source.asset_id
        or interpretation.stream_id != source.stream_id
    ):
        raise _export_backend_error(
            ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED,
            "Source color interpretation no longer binds this render source",
            ExportPhase.RENDER,
            path=str(path),
        )
    try:
        stat = path.stat()
    except OSError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.MEDIA_OFFLINE,
            "Source media became unavailable before color validation",
            ExportPhase.RENDER,
            path=str(path),
            diagnostics=(str(error),),
        ) from error
    if (
        interpretation.source_size_bytes != int(stat.st_size)
        or interpretation.source_modified_time_ns != int(stat.st_mtime_ns)
    ):
        raise _export_backend_error(
            ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED,
            "Source color interpretation is stale for the current media revision",
            ExportPhase.RENDER,
            path=str(path),
        )
    return tuple(
        field.value for field in interpretation.confirmed_fields
    )


def _source_color_observation(frame: Any, stream: Any) -> SourceColorObservation:
    components = tuple(frame.format.components)
    bit_depth = max((component.bits for component in components), default=None)
    sar_value = getattr(stream, "sample_aspect_ratio", None)
    try:
        sar = Fraction(sar_value) if sar_value is not None else None
    except (TypeError, ValueError, ZeroDivisionError):
        sar = None
    raw_primaries = _raw_color_value(frame.color_primaries)
    raw_transfer = _raw_color_value(frame.color_trc)
    raw_matrix = _raw_color_value(frame.colorspace)
    raw_range = _raw_color_value(frame.color_range)
    chroma_subsampling = _chroma_subsampling(frame)
    return SourceColorObservation(
        dynamic_range=_color_field_state(
            raw_transfer,
            target=_FFMPEG_BT709,
            unspecified=_FFMPEG_COLOR_UNSPECIFIED,
        ),
        primaries=_color_field_state(
            raw_primaries,
            target=_FFMPEG_BT709,
            unspecified=_FFMPEG_COLOR_UNSPECIFIED,
        ),
        transfer=_color_field_state(
            raw_transfer,
            target=_FFMPEG_BT709,
            unspecified=_FFMPEG_COLOR_UNSPECIFIED,
        ),
        matrix=_color_field_state(
            raw_matrix,
            target=_FFMPEG_BT709,
            unspecified=_FFMPEG_COLOR_UNSPECIFIED,
        ),
        range=_source_range_state(raw_range, frame.format.name),
        sample_aspect_ratio_numerator=sar.numerator if sar is not None else None,
        sample_aspect_ratio_denominator=sar.denominator if sar is not None else None,
        width=frame.width,
        height=frame.height,
        bit_depth=bit_depth,
        chroma_subsampling=chroma_subsampling,
        pixel_format=frame.format.name,
        raw_primaries=raw_primaries,
        raw_transfer=raw_transfer,
        raw_matrix=raw_matrix,
        raw_range=raw_range,
    )


def _raw_color_value(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _color_field_state(
    raw_value: int | None,
    *,
    target: int,
    unspecified: int,
) -> SourceColorFieldState:
    if raw_value == target:
        return SourceColorFieldState.TARGET
    if raw_value == unspecified:
        return SourceColorFieldState.UNSPECIFIED
    return SourceColorFieldState.CONFLICTING


def _source_range_state(
    raw_value: int | None,
    pixel_format: str,
) -> SourceColorFieldState:
    if _source_is_full_range(raw_value, pixel_format):
        return SourceColorFieldState.TARGET
    return _color_field_state(
        raw_value,
        target=_FFMPEG_LIMITED,
        unspecified=_FFMPEG_RANGE_UNSPECIFIED,
    )


def _source_is_full_range(raw_value: int | None, pixel_format: str) -> bool:
    return raw_value == _FFMPEG_FULL or pixel_format.startswith("yuvj")


def _chroma_subsampling(frame: Any) -> ExportChromaSubsampling | None:
    pixel_format = frame.format
    if pixel_format.is_rgb:
        return None
    if (
        pixel_format.chroma_width(frame.width) == (frame.width + 1) // 2
        and pixel_format.chroma_height(frame.height) == (frame.height + 1) // 2
    ):
        return ExportChromaSubsampling.YUV420
    return None


def _source_color_assumption(
    source: VideoRenderSource,
    observation: SourceColorObservation,
    decision: SourceColorDecision,
) -> SourceColorAssumption:
    return SourceColorAssumption(
        code="assumed_bt709_limited",
        asset_id=source.asset_id,
        core_stream_id=source.stream_id,
        media_target=source.media_target,
        assumed_fields=decision.assumed_fields,
        width=observation.width,
        height=observation.height,
    )
def _observe_stream(
    av: Any,
    path: Path,
    container: Any,
    requirement: Any,
) -> ObservedSourceStream:
    binding = _require_binding(requirement.binding, requirement.kind)
    try:
        stream = select_bound_pyav_stream(container, binding)
    except MediaError as error:
        raise _map_media_error(error, ExportPhase.PREFLIGHT, str(path)) from error
    time_base = _positive_fraction(stream.time_base, "stream time base")
    first = _first_presentation_time(av, path, stream, binding)
    duration = (
        Time.seconds(Fraction(stream.duration) * time_base)
        if stream.duration is not None
        else None
    )
    codec = stream.codec_context
    return ObservedSourceStream(
        asset_id=requirement.asset_id,
        core_stream_id=requirement.core_stream_id,
        binding=binding,
        time_base=time_base,
        first_presentation_time=first,
        duration=duration,
        width=codec.width if requirement.kind is StreamKind.VIDEO else None,
        height=codec.height if requirement.kind is StreamKind.VIDEO else None,
        frame_rate_mode=(
            VideoFrameRateMode.UNKNOWN
            if requirement.kind is StreamKind.VIDEO
            else None
        ),
        frame_rate=None,
        sample_rate=(
            codec.sample_rate if requirement.kind is StreamKind.AUDIO else None
        ),
    )


def _first_presentation_time(
    av: Any,
    path: Path,
    stream: Any,
    binding: ContainerStreamBinding,
) -> Time:
    time_base = _positive_fraction(stream.time_base, "stream time base")
    if stream.start_time is not None:
        return Time.seconds(Fraction(stream.start_time) * time_base)
    probe = av.open(str(path), mode="r")
    try:
        selected = select_bound_pyav_stream(probe, binding)
        for frame in probe.decode(selected):
            return Time.seconds(_frame_presentation_time(frame))
    finally:
        probe.close()
    raise _export_backend_error(
        ExportBackendErrorCode.TIMESTAMP_VIOLATION,
        "Bound stream has no first presentation PTS",
        ExportPhase.PREFLIGHT,
        path=str(path),
    )


def _local_media_path(target: LocalSemanticMediaTarget) -> Path:
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("target must be a LocalSemanticMediaTarget")
    host_flavor = (
        MediaPathFlavor.WINDOWS if os_name == "nt" else MediaPathFlavor.POSIX
    )
    if target.path_flavor is not host_flavor:
        raise _export_backend_error(
            ExportBackendErrorCode.MEDIA_OFFLINE,
            "Source media target is not addressable on this host",
            ExportPhase.PREFLIGHT,
            path=target.normalized_absolute_path,
        )
    return Path(target.normalized_absolute_path)


def _revalidate_all(
    request: ExportBackendRequest,
    observer: PyAVSourceRevisionObserver,
    baselines: dict[str, SourceMediaRevision],
    *,
    phase: ExportPhase,
) -> None:
    for item in request.plan.source_revision_requests:
        _revalidate_target(
            item.media_target,
            request,
            observer,
            baselines,
            phase=phase,
        )


class _SourceRevalidation:
    """Bounded per-render revalidation of the plan's source revisions.

    One render step must never keep consuming a source that changed on disk
    without noticing, but re-opening every source container at every step costs
    far more than the render itself on a large source. The two facts are
    therefore split by cost, and each render step (every output video frame and
    every audio block, whether or not the frame happens to reuse an existing
    decode session) is one *consumption checkpoint*:

    * at every checkpoint the exact identity/size/mtime fact is re-proved with
      one stat call, so a replaced, truncated, appended or touched file fails
      typed at the next checkpoint;
    * the container-level stream observation runs at the first checkpoint that
      finds ``_SOURCE_REVALIDATION_INTERVAL_SECONDS`` elapsed for that source,
      and unconditionally again at PUBLISH.

    Detection boundary: this is the pre-existing revision model, not a content
    hash. A rewrite that keeps size, mtime, file identity and the selected
    container stream facts identical is not detected — neither here nor by the
    earlier per-block observation. What the split changes is *when* a
    detectable change is noticed: stat facts at the next checkpoint, container
    stream facts at the next container-level checkpoint (and always before the
    output can be published).

    The interval is a checkpoint spacing, not a deadline: a single long render
    step is never interrupted to honour it, so two container-level observations
    can be further apart than the interval when the steps themselves are slow.
    """

    def __init__(
        self,
        request: ExportBackendRequest,
        observer: PyAVSourceRevisionObserver,
        baselines: dict[LocalSemanticMediaTarget, SourceMediaRevision],
        *,
        now: Callable[[], float] = monotonic,
    ) -> None:
        self._request = request
        self._observer = observer
        self._baselines = baselines
        self._now = now
        self._requests = {
            item.media_target: item
            for item in request.plan.source_revision_requests
        }
        self._last_observation: dict[LocalSemanticMediaTarget, float] = {}

    def baseline(
        self, media_target: LocalSemanticMediaTarget
    ) -> SourceMediaRevision:
        """Return the job's frozen revision baseline for one source."""

        return self._baselines[media_target]

    def check(
        self,
        media_target: LocalSemanticMediaTarget,
        *,
        phase: ExportPhase,
    ) -> None:
        revision_request = self._requests.get(media_target)
        if revision_request is None:
            return
        baseline = self._baselines[media_target]
        canonical, identity, size, modified = self._observer.observe_file_facts(
            revision_request
        )
        if (
            canonical != baseline.canonical_path
            or identity != baseline.file_identity
            or size != baseline.size_bytes
            or modified != baseline.modified_time_ns
        ):
            raise _export_backend_error(
                ExportBackendErrorCode.MEDIA_CHANGED,
                "Source media changed during export",
                phase,
                path=canonical,
            )
        now = self._now()
        last = self._last_observation.get(media_target)
        if (
            last is not None
            and now - last < _SOURCE_REVALIDATION_INTERVAL_SECONDS
        ):
            return
        self._last_observation[media_target] = now
        _revalidate_target(
            media_target,
            self._request,
            self._observer,
            self._baselines,
            phase=phase,
        )


def _revalidate_target(
    media_target: LocalSemanticMediaTarget,
    request: ExportBackendRequest,
    observer: PyAVSourceRevisionObserver,
    baselines: dict[LocalSemanticMediaTarget, SourceMediaRevision],
    *,
    phase: ExportPhase,
) -> None:
    revision_request = next(
        item
        for item in request.plan.source_revision_requests
        if item.media_target == media_target
    )
    current = observer.observe(revision_request)
    if (
        compare_source_revisions(
            baselines[media_target],
            current,
            request=revision_request,
        )
        is SourceRevisionComparison.CHANGED
    ):
        raise _export_backend_error(
            ExportBackendErrorCode.MEDIA_CHANGED,
            "Source media changed during export",
            phase,
            path=current.canonical_path,
        )


def _validate_request_spec(request: ExportBackendRequest) -> None:
    plan = request.plan
    spec = request.spec
    mismatches = {
        "width": (plan.preset.video.width, spec.width),
        "height": (plan.preset.video.height, spec.height),
        "frame_rate": (plan.preset.video.frame_rate, spec.frame_rate),
        "color": (plan.preset.video.output_color_contract, spec.output_color_contract),
        "audio_rate": (plan.preset.audio.sample_rate, spec.audio_sample_rate),
    }
    bad = {key: value for key, value in mismatches.items() if value[0] != value[1]}
    if bad:
        raise _export_backend_error(
            ExportBackendErrorCode.PROVIDER_UNSUPPORTED_PLAN,
            "Resolved encoding spec does not match its ExportPlan",
            ExportPhase.RESOLVE,
            details=bad,
        )
    policy = request.execution_policy
    if (
        policy.worker_count != 1
        or policy.queue_depth != 2
        or policy.temporary_directory is not None
    ):
        raise _export_backend_error(
            ExportBackendErrorCode.PROVIDER_UNSUPPORTED_PLAN,
            "v0.11.2 uses one synchronous bounded pipeline and sibling temp files",
            ExportPhase.RESOLVE,
            details={
                "worker_count": policy.worker_count,
                "queue_depth": policy.queue_depth,
                "temporary_directory": policy.temporary_directory,
            },
        )


def _validate_target(request: ExportBackendRequest) -> Path:
    return _validate_export_target(
        request.target_path,
        observation=request.target_observation,
        plan=request.plan,
    )


def _exclusive_reserve(path: Path) -> None:
    try:
        fd = open_fd(path, O_WRONLY | O_CREAT | O_EXCL, 0o600)
    except PermissionError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Cannot create sibling export temporary file",
            ExportPhase.PREFLIGHT,
            path=str(path),
        ) from error
    except OSError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_INVALID,
            "Cannot reserve sibling export temporary file",
            ExportPhase.PREFLIGHT,
            path=str(path),
            diagnostics=(str(error),),
        ) from error
    close_fd(fd)


def _sync_file(path: Path) -> None:
    try:
        with path.open("rb+") as handle:
            fsync(handle.fileno())
    except PermissionError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Cannot synchronize completed export temporary file",
            ExportPhase.PUBLISH,
            path=str(path),
        ) from error
    except OSError as error:
        code = (
            ExportBackendErrorCode.DISK_FULL
            if getattr(error, "winerror", None) == 112
            else ExportBackendErrorCode.MUXER_WRITE_FAILED
        )
        raise _export_backend_error(
            code,
            "Cannot synchronize completed export temporary file",
            ExportPhase.PUBLISH,
            path=str(path),
            diagnostics=(str(error),),
        ) from error


def _output_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except PermissionError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Cannot read completed export size before publication",
            ExportPhase.PUBLISH,
            path=str(path),
        ) from error
    except OSError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.MUXER_WRITE_FAILED,
            "Cannot read completed export size before publication",
            ExportPhase.PUBLISH,
            path=str(path),
            diagnostics=(str(error),),
        ) from error


def _top_level_mp4_atoms(path: Path) -> tuple[str, ...]:
    atoms: list[str] = []
    size_bytes = path.stat().st_size
    with path.open("rb") as handle:
        offset = 0
        while offset + 8 <= size_bytes:
            handle.seek(offset)
            header = handle.read(8)
            atom_size = int.from_bytes(header[:4], "big")
            atom_type = header[4:8].decode("ascii", errors="replace")
            header_size = 8
            if atom_size == 1:
                extended = handle.read(8)
                if len(extended) != 8:
                    raise ValueError("truncated extended MP4 atom")
                atom_size = int.from_bytes(extended, "big")
                header_size = 16
            elif atom_size == 0:
                atom_size = size_bytes - offset
            if atom_size < header_size or offset + atom_size > size_bytes:
                raise ValueError("invalid top-level MP4 atom size")
            atoms.append(atom_type)
            offset += atom_size
        if offset != size_bytes:
            raise ValueError("trailing bytes after top-level MP4 atoms")
    return tuple(atoms)


def _round_exact_sample_time(pts: int, time_base: Any) -> int:
    value = Fraction(pts) * Fraction(time_base) * 48_000
    if value.denominator != 1:
        raise ValueError("decoded audio PTS is not on the 48 kHz sample grid")
    return value.numerator


def _frame_presentation_time(frame: Any) -> Fraction:
    if frame.pts is None or frame.time_base is None:
        raise _export_backend_error(
            ExportBackendErrorCode.TIMESTAMP_VIOLATION,
            "Decoded video frame has no usable PTS/time base",
            ExportPhase.RENDER,
        )
    return Fraction(frame.pts) * Fraction(frame.time_base)


def _frame_duration(frame: Any) -> Fraction | None:
    """The frame's own presentation interval, when the stream states one.

    PyAV initializes ``VideoFrame.duration`` to ``0`` when the decoder provides
    no per-frame duration, so a non-positive value means "unknown", never a
    zero-length interval: it must not tighten the provable source end.
    """

    duration = getattr(frame, "duration", None)
    time_base = getattr(frame, "time_base", None)
    if duration is None or time_base is None:
        return None
    try:
        value = Fraction(duration)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return value * Fraction(time_base)


def _frame_attribute_signature(frame: Any) -> tuple[object, ...]:
    """The per-frame facts one output job cannot silently renegotiate.

    Geometry, pixel layout and color signaling describe the decoded source
    raster the single backend converted on the first consumed frame. A change
    inside the consumed range is a typed failure instead of a silently mixed
    output.
    """

    return (
        frame.width,
        frame.height,
        getattr(frame.format, "name", str(frame.format)),
        getattr(frame, "color_primaries", None),
        getattr(frame, "color_trc", None),
        getattr(frame, "colorspace", None),
        getattr(frame, "color_range", None),
    )


def _positive_fraction(value: Any, field: str) -> Fraction:
    try:
        result = Fraction(value)
    except (TypeError, ValueError, ZeroDivisionError) as error:
        raise _export_backend_error(
            ExportBackendErrorCode.TIMESTAMP_VIOLATION,
            f"Physical {field} is unavailable",
            ExportPhase.PREFLIGHT,
        ) from error
    if result <= 0:
        raise _export_backend_error(
            ExportBackendErrorCode.TIMESTAMP_VIOLATION,
            f"Physical {field} must be positive",
            ExportPhase.PREFLIGHT,
        )
    return result


def _require_binding(
    binding: ContainerStreamBinding | None,
    kind: StreamKind,
) -> ContainerStreamBinding:
    if binding is None:
        raise _export_backend_error(
            ExportBackendErrorCode.MEDIA_BINDING_MISSING,
            f"Core {kind.value} stream has no physical binding",
            ExportPhase.PREFLIGHT,
        )
    if binding.kind is not kind:
        raise _export_backend_error(
            ExportBackendErrorCode.MEDIA_BINDING_KIND_MISMATCH,
            f"Saved binding is not a {kind.value} binding",
            ExportPhase.PREFLIGHT,
        )
    return binding


def _map_media_error(error: MediaError, phase: ExportPhase, path: str) -> ExportBackendError:
    mapping = {
        "media_binding_missing": ExportBackendErrorCode.MEDIA_BINDING_MISSING,
        "media_binding_index_missing": ExportBackendErrorCode.MEDIA_BINDING_INDEX_MISSING,
        "media_binding_kind_mismatch": ExportBackendErrorCode.MEDIA_BINDING_KIND_MISMATCH,
        "media_binding_id_mismatch": ExportBackendErrorCode.MEDIA_BINDING_ID_MISMATCH,
        "media_file_missing": ExportBackendErrorCode.MEDIA_OFFLINE,
        "media_access_denied": ExportBackendErrorCode.PERMISSION_DENIED,
        "media_audio_timing_unavailable": ExportBackendErrorCode.RESAMPLE_FAILED,
        "media_audio_sample_rate_mismatch": ExportBackendErrorCode.RESAMPLE_FAILED,
        "media_resample_phase_unrepresentable": ExportBackendErrorCode.RESAMPLE_FAILED,
        "media_audio_pts_discontinuity": ExportBackendErrorCode.TIMESTAMP_VIOLATION,
        "media_audio_sample_unavailable": ExportBackendErrorCode.RESAMPLE_FAILED,
    }
    return _export_backend_error(
        mapping.get(error.code, ExportBackendErrorCode.DECODER_FAILED),
        error.message,
        phase,
        path=path,
        details={"media_error_code": error.code},
        diagnostics=(str(error),),
    )


def _map_output_open_error(path: Path, error: Exception) -> ExportBackendError:
    if isinstance(error, PermissionError):
        code = ExportBackendErrorCode.PERMISSION_DENIED
    elif getattr(error, "winerror", None) == 112:
        code = ExportBackendErrorCode.DISK_FULL
    else:
        code = ExportBackendErrorCode.ENCODER_OPEN_FAILED
    return _export_backend_error(
        code,
        "Output container or encoder could not be opened",
        ExportPhase.PREFLIGHT,
        path=str(path),
        diagnostics=(str(error),),
    )


def _inspect_codec(
    av: Any,
    name: str,
    kind: str,
    required_format: str,
    issues: list[CapabilityIssue],
    diagnostics: list[str],
) -> None:
    try:
        codec = av.codec.Codec(name, "w")
    except Exception as error:
        diagnostics.append(str(error))
        issues.append(
            CapabilityIssue(
                kind,
                "encoder_unavailable",
                f"The required {kind} encoder is unavailable",
            )
        )
        return
    formats = codec.video_formats if kind == "video" else codec.audio_formats
    names = {value.name for value in formats or ()}
    if required_format not in names:
        issues.append(
            CapabilityIssue(
                f"{kind}_format",
                "format_unsupported",
                f"{name} does not support {required_format}",
            )
        )


def _load_pyav() -> Any:
    try:
        import av
    except ModuleNotFoundError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PROVIDER_UNAVAILABLE,
            "PyAV is not installed",
            ExportPhase.PREFLIGHT,
        ) from error
    return av


def _frame_rate_fraction(spec: ResolvedEncodingSpec) -> Fraction:
    return Fraction(spec.frame_rate.numerator, spec.frame_rate.denominator)


def _floor_fraction(value: Fraction) -> int:
    return value.numerator // value.denominator


def _next_or_none(iterator: Iterator[Any]) -> Any | None:
    try:
        return next(iterator)
    except StopIteration:
        return None


def _check_cancelled(cancelled: Callable[[], bool], phase: ExportPhase) -> None:
    if cancelled():
        raise _ExportCancelled(phase)


def _never_cancelled() -> bool:
    return False


def _ignore_phase(phase: ExportPhase) -> None:
    del phase


def _ignore_progress(completed_video_frames: int, completed_audio_frames: int) -> None:
    del completed_video_frames, completed_audio_frames


__all__ = [
    "PyAVSourceRevisionObserver",
    "export_with_pyav",
    "inspect_pyav_capability",
]
