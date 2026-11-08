from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from importlib import import_module
from pathlib import Path
from struct import unpack
from threading import Event
from types import ModuleType
from typing import Any, TypeAlias

from movix.core import FrameRate, Time, VideoDisplayTransform, VideoFrameRateMode

from ._decode_budget import (
    apply_background_decode_budget,
    background_decode_is_paused,
    wait_for_background_decode_turn,
)
from .color import VideoColorFacts
from .errors import MediaError, _media_error
from .probe import (
    CadenceProbeMode,
    IgnoredStream,
    MediaDiagnostic,
    MediaProbe,
    ProbedAudioStream,
    ProbedVideoStream,
    _MediaProbeCancelled,
    _UNSPECIFIED_PIXEL_ASPECT_RATIO,
    _check_cancelled,
)


@dataclass(frozen=True, slots=True)
class _StreamHeader:
    container_stream_index: int
    stream_type: str
    format_stream_id: int | None
    time_base: Fraction | None
    start_time: int | None
    duration: int | None
    sample_rate: int | None
    coded_width_pixels: int | None
    coded_height_pixels: int | None
    pixel_aspect_ratio: Fraction | None
    average_rate: Fraction | None
    base_rate: Fraction | None
    guessed_rate: Fraction | None
    metadata: tuple[tuple[str, str], ...]
    attached_picture: bool
    language: str | None = None
    channel_count: int | None = None
    channel_layout: str | None = None
    codec: str | None = None
    bit_depth: int | None = None
    chroma_subsampling: str | None = None


@dataclass(frozen=True, slots=True)
class _RawVideoProbe:
    header: _StreamHeader
    duration: Time | None
    first_presentation_time: Time
    frame_rate_mode: VideoFrameRateMode
    frame_rate: FrameRate | None
    display_transform: VideoDisplayTransform
    color: VideoColorFacts


@dataclass(frozen=True, slots=True)
class _RawAudioProbe:
    header: _StreamHeader
    duration: Time | None
    first_presentation_time: Time


_RawStreamProbe: TypeAlias = _RawVideoProbe | _RawAudioProbe


def probe_with_pyav(
    path: Path,
    mode: CadenceProbeMode,
    *,
    cancel_event: Event | None = None,
) -> MediaProbe:
    _check_cancelled(cancel_event)
    av = _load_pyav()
    headers = _read_headers(av, path, cancel_event=cancel_event)

    ignored_streams: list[IgnoredStream] = []
    supported_headers: list[_StreamHeader] = []
    for header in headers:
        if header.stream_type == "video" and header.attached_picture:
            ignored_streams.append(
                IgnoredStream(
                    container_stream_index=header.container_stream_index,
                    stream_type=header.stream_type,
                    format_stream_id=header.format_stream_id,
                    reason="attached_picture",
                )
            )
        elif header.stream_type in ("video", "audio"):
            supported_headers.append(header)
        else:
            ignored_streams.append(
                IgnoredStream(
                    container_stream_index=header.container_stream_index,
                    stream_type=header.stream_type,
                    format_stream_id=header.format_stream_id,
                    reason="unsupported_stream_type",
                )
            )

    if not supported_headers:
        raise _media_error(
            "media_has_no_supported_streams",
            f"Media file has no supported audio or video streams: {path}",
        )

    raw_streams: list[_RawStreamProbe] = []
    diagnostics: list[MediaDiagnostic] = []
    for header in supported_headers:
        _check_cancelled(cancel_event)
        rate_diagnostic = _header_rate_diagnostic(header)
        if rate_diagnostic is not None:
            diagnostics.append(rate_diagnostic)
        if header.stream_type == "video":
            raw, stream_diagnostics = _probe_video(
                av,
                path,
                header,
                mode,
                cancel_event=cancel_event,
            )
        else:
            raw, stream_diagnostics = _probe_audio(
                av,
                path,
                header,
                cancel_event=cancel_event,
            )
        raw_streams.append(raw)
        diagnostics.extend(stream_diagnostics)

    raw_streams.sort(key=lambda stream: stream.header.container_stream_index)
    asset_origin = min(
        stream.first_presentation_time.to_fraction() for stream in raw_streams
    )
    streams = []
    for raw in raw_streams:
        offset = Time.seconds(
            raw.first_presentation_time.to_fraction() - asset_origin
        )
        if isinstance(raw, _RawVideoProbe):
            streams.append(
                ProbedVideoStream(
                    container_stream_index=raw.header.container_stream_index,
                    format_stream_id=raw.header.format_stream_id,
                    duration=raw.duration,
                    first_presentation_time=raw.first_presentation_time,
                    presentation_offset=offset,
                    frame_rate_mode=raw.frame_rate_mode,
                    frame_rate=raw.frame_rate,
                    display_transform=raw.display_transform,
                    color=raw.color,
                    time_base=raw.header.time_base,
                    coded_width_pixels=raw.header.coded_width_pixels,
                    coded_height_pixels=raw.header.coded_height_pixels,
                    pixel_aspect_ratio=raw.header.pixel_aspect_ratio,
                    codec=raw.header.codec,
                    bit_depth=raw.header.bit_depth,
                    chroma_subsampling=raw.header.chroma_subsampling,
                    declared_frame_rate=raw.header.average_rate,
                )
            )
        else:
            streams.append(
                ProbedAudioStream(
                    container_stream_index=raw.header.container_stream_index,
                    format_stream_id=raw.header.format_stream_id,
                    duration=raw.duration,
                    first_presentation_time=raw.first_presentation_time,
                    presentation_offset=offset,
                    sample_rate=raw.header.sample_rate,
                    time_base=raw.header.time_base,
                    language=raw.header.language,
                    channel_count=raw.header.channel_count,
                    channel_layout=raw.header.channel_layout,
                )
            )

    return MediaProbe(
        cadence_probe_mode=mode,
        streams=tuple(streams),
        ignored_streams=tuple(
            sorted(
                ignored_streams,
                key=lambda stream: stream.container_stream_index,
            )
        ),
        diagnostics=tuple(diagnostics),
    )


def _load_pyav() -> ModuleType:
    try:
        return import_module("av")
    except ModuleNotFoundError as error:
        raise _media_error(
            "media_dependency_missing",
            "PyAV is not installed. Install the media extra with "
            'python -m pip install -e ".[media]".',
        ) from error


def _read_headers(
    av: ModuleType,
    path: Path,
    *,
    cancel_event: Event | None = None,
) -> tuple[_StreamHeader, ...]:
    _check_cancelled(cancel_event)
    container = _open_input(av, path, error_code="media_open_failed")
    try:
        _check_cancelled(cancel_event)
        headers = tuple(_stream_header(stream) for stream in container.streams)
    except MediaError:
        raise
    except Exception as error:
        raise _media_error(
            "media_probe_failed",
            f"Unable to inspect media stream headers in {path}: {error}",
        ) from error
    finally:
        container.close()

    indexes = [header.container_stream_index for header in headers]
    if len(indexes) != len(set(indexes)):
        raise _media_error(
            "media_probe_failed",
            "Container exposes duplicate global stream indexes",
        )
    return tuple(sorted(headers, key=lambda header: header.container_stream_index))


def _stream_header(stream: Any) -> _StreamHeader:
    index = getattr(stream, "index", None)
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise _media_error(
            "media_probe_failed",
            "PyAV stream has an invalid global container index",
        )
    stream_type = getattr(stream, "type", None)
    if not isinstance(stream_type, str) or not stream_type:
        stream_type = "unknown"
    format_stream_id = _optional_int(getattr(stream, "id", None))
    time_base = _optional_positive_fraction(getattr(stream, "time_base", None))
    start_time = _optional_int(getattr(stream, "start_time", None))
    duration = _optional_int(getattr(stream, "duration", None))
    codec_context = getattr(stream, "codec_context", None)
    sample_rate = _optional_positive_int(
        getattr(codec_context, "sample_rate", None)
    )
    channel_count = _optional_positive_int(
        getattr(codec_context, "channels", None)
    )
    layout = getattr(codec_context, "layout", None)
    channel_layout = getattr(layout, "name", None)
    if not isinstance(channel_layout, str) or not channel_layout.strip():
        channel_layout = None
    coded_width_pixels = _optional_positive_int(
        getattr(codec_context, "width", None)
    )
    coded_height_pixels = _optional_positive_int(
        getattr(codec_context, "height", None)
    )
    pixel_aspect_ratio = _optional_positive_fraction(
        getattr(stream, "sample_aspect_ratio", None)
    )
    if pixel_aspect_ratio is None:
        pixel_aspect_ratio = _optional_positive_fraction(
            getattr(codec_context, "sample_aspect_ratio", None)
        )
    if pixel_aspect_ratio is None and stream_type == "video":
        pixel_aspect_ratio = _UNSPECIFIED_PIXEL_ASPECT_RATIO
    metadata_value = getattr(stream, "metadata", {})
    try:
        metadata = tuple(
            sorted((str(key), str(value)) for key, value in metadata_value.items())
        )
    except Exception:
        metadata = ()
    language = next(
        (
            value
            for key, value in metadata
            if key.lower() == "language" and value.strip()
        ),
        None,
    )
    codec, bit_depth, chroma_subsampling = (
        _video_decode_format_facts(codec_context, stream_type)
    )
    return _StreamHeader(
        container_stream_index=index,
        stream_type=stream_type,
        format_stream_id=format_stream_id,
        time_base=time_base,
        start_time=start_time,
        duration=duration,
        sample_rate=sample_rate,
        language=language,
        channel_count=channel_count,
        channel_layout=channel_layout,
        coded_width_pixels=coded_width_pixels,
        coded_height_pixels=coded_height_pixels,
        pixel_aspect_ratio=pixel_aspect_ratio,
        average_rate=_optional_positive_fraction(
            getattr(stream, "average_rate", None)
        ),
        base_rate=_optional_positive_fraction(getattr(stream, "base_rate", None)),
        guessed_rate=_optional_positive_fraction(
            getattr(stream, "guessed_rate", None)
        ),
        metadata=metadata,
        attached_picture=_is_attached_picture(stream),
        codec=codec,
        bit_depth=bit_depth,
        chroma_subsampling=chroma_subsampling,
    )


def _video_decode_format_facts(
    codec_context: Any,
    stream_type: str,
) -> tuple[str | None, int | None, str | None]:
    """Header-only codec/bit-depth/chroma facts of one video stream.

    These come straight from the container's codec parameters, so they are
    available from the quick import observation without decoding any frame and
    without a full-file scan. Anything the backend cannot name stays unknown.
    """

    if stream_type != "video":
        return None, None, None
    name = getattr(codec_context, "name", None)
    codec = name.strip().lower() if isinstance(name, str) and name.strip() else None
    pixel_format = getattr(codec_context, "format", None)
    format_name = getattr(pixel_format, "name", None)
    if not isinstance(format_name, str) or not format_name.strip():
        return codec, None, None
    depth, chroma = _pixel_format_facts(format_name.strip().lower())
    return codec, depth, chroma


def _pixel_format_facts(format_name: str) -> tuple[int | None, str | None]:
    """Map a pixel-format name to (bit depth, chroma subsampling)."""

    import re

    depth: int | None = 8
    match = re.search(r"p(9|10|12|14|16)(le|be)?$", format_name)
    if match is not None:
        depth = int(match.group(1))
    elif format_name.startswith(("gray", "monow", "monob")) and "p" not in format_name:
        depth = 8
    if format_name.startswith(("nv12", "nv21")):
        return depth, "4:2:0"
    if format_name.startswith(("nv16", "nv20le", "yuv422")):
        return depth, "4:2:2"
    if format_name.startswith(("yuv444", "yuvj444")):
        return depth, "4:4:4"
    if format_name.startswith(("yuv420", "yuvj420", "yuv419")):
        return depth, "4:2:0"
    if format_name.startswith(("gray", "monow", "monob")):
        return depth, "4:0:0"
    if format_name.startswith(("rgb", "bgr", "gbr", "argb", "rgba", "0rgb",
                               "0bgr", "ya8")):
        return depth, "4:4:4"
    return None, None


_BACKGROUND_GATE_FRAME_INTERVAL = 15
"""Frames between background decode turns (about half a second at 30 fps)."""


def _probe_video(
    av: ModuleType,
    path: Path,
    header: _StreamHeader,
    mode: CadenceProbeMode,
    *,
    cancel_event: Event | None = None,
) -> tuple[_RawVideoProbe, tuple[MediaDiagnostic, ...]]:
    _check_cancelled(cancel_event)
    container = _open_input(av, path, error_code="media_probe_failed")
    try:
        stream = _select_container_stream(container, header)
    except Exception:
        container.close()
        raise
    # The physical full verification is the longest background decode; bound it
    # so it cannot starve Program Preview on the same machine.
    apply_background_decode_budget(stream)
    context = getattr(stream, "codec_context", None)
    codec_color_values = {
        "primaries": getattr(context, "color_primaries", None),
        "transfer": getattr(context, "color_trc", None),
        "matrix": getattr(context, "colorspace", None),
        "range": getattr(context, "color_range", None),
    }
    first_frame_color_values: dict[str, int | None] | None = None
    header_start = _header_presentation_time(header)
    first_frame_time: Fraction | None = None
    matrix: bytes | None = None
    presentation_times: list[Fraction] = []
    decoded_frame_count = 0
    complete_evidence = True
    decode_error: Exception | None = None

    try:
        try:
            for frame in container.decode(stream):
                _check_cancelled(cancel_event)
                # The full scan is the longest background decode on the same
                # file the user is scrubbing: defer one step whenever an
                # interactive decode is in flight instead of competing with it
                # for codec threads. A live Preview interaction pauses it
                # outright, and the wait always watches this work's cancel
                # event so a cancelled scan never blocks on the gate.
                if (
                    decoded_frame_count % _BACKGROUND_GATE_FRAME_INTERVAL == 0
                    or background_decode_is_paused()
                ):
                    wait_for_background_decode_turn(
                        cancel_event=cancel_event
                    )
                    _check_cancelled(cancel_event)
                decoded_frame_count += 1
                if first_frame_color_values is None:
                    first_frame_color_values = {
                        "primaries": getattr(frame, "color_primaries", None),
                        "transfer": getattr(frame, "color_trc", None),
                        "matrix": getattr(frame, "colorspace", None),
                        "range": getattr(frame, "color_range", None),
                    }
                frame_matrix = _frame_display_matrix(
                    frame, header.container_stream_index
                )
                if frame_matrix is not None:
                    if matrix is not None and matrix != frame_matrix:
                        raise _media_error(
                            "unsupported_display_transform",
                            "Video stream exposes conflicting display matrices",
                            container_stream_index=(
                                header.container_stream_index
                            ),
                        )
                    matrix = frame_matrix

                presentation_time = _frame_presentation_time(frame)
                if first_frame_time is None and presentation_time is not None:
                    first_frame_time = presentation_time
                if mode is CadenceProbeMode.FULL_SCAN:
                    if presentation_time is None:
                        complete_evidence = False
                    else:
                        presentation_times.append(presentation_time)
                elif header_start is not None or first_frame_time is not None:
                    break
        except _MediaProbeCancelled:
            raise
        except MediaError:
            raise
        except (OSError, av.error.FFmpegError) as error:
            decode_error = error
            complete_evidence = False
        except Exception as error:
            decode_error = error
            complete_evidence = False
    finally:
        container.close()

    if decoded_frame_count == 0:
        message = f"Video stream has no decodable frames: {path}"
        if decode_error is not None:
            message = f"Unable to decode video stream in {path}: {decode_error}"
        raise _media_error(
            "media_probe_failed",
            message,
            container_stream_index=header.container_stream_index,
        )

    first_time = header_start if header_start is not None else first_frame_time
    if first_time is None:
        raise _media_error(
            "media_timing_unavailable",
            "Video stream has no usable start PTS and time base",
            container_stream_index=header.container_stream_index,
        )

    diagnostics: list[MediaDiagnostic] = []
    display_transform, display_diagnostics = _display_transform(
        matrix,
        header.metadata,
        header.container_stream_index,
    )
    diagnostics.extend(display_diagnostics)

    if mode is CadenceProbeMode.FULL_SCAN:
        frame_rate_mode, frame_rate = _classify_cadence(
            presentation_times,
            complete=(
                complete_evidence
                and decode_error is None
                and len(presentation_times) == decoded_frame_count
            ),
        )
        diagnostics.append(
            MediaDiagnostic(
                code="cadence_scan_result",
                message="Full cadence scan classified decoded presentation PTS evidence",
                container_stream_index=header.container_stream_index,
                details=_details(
                    complete=str(decode_error is None and complete_evidence).lower(),
                    decoded_frame_count=str(decoded_frame_count),
                    effective_delta_count=str(max(0, len(presentation_times) - 1)),
                    frame_rate_mode=frame_rate_mode.value,
                ),
            )
        )
        if decode_error is not None:
            diagnostics.append(
                MediaDiagnostic(
                    code="cadence_scan_incomplete",
                    message="Cadence decode did not reach a clean stream end",
                    container_stream_index=header.container_stream_index,
                    details=_details(error=str(decode_error)),
                )
            )
    else:
        frame_rate_mode = VideoFrameRateMode.UNKNOWN
        frame_rate = None

    size_bytes, modified_time_ns = _file_revision(path)
    return (
        _RawVideoProbe(
            header=header,
            duration=_stream_duration(header),
            first_presentation_time=Time.seconds(first_time),
            frame_rate_mode=frame_rate_mode,
            frame_rate=frame_rate,
            display_transform=display_transform,
            color=_build_video_color_facts(
                codec_values=codec_color_values,
                frame_values=first_frame_color_values or {
                    "primaries": None,
                    "transfer": None,
                    "matrix": None,
                    "range": None,
                },
                pixel_format=(
                    None
                    if context is None
                    else (
                        getattr(context, "pix_fmt", None)
                        if isinstance(getattr(context, "pix_fmt", None), str)
                        else None
                    )
                ),
                size_bytes=size_bytes,
                modified_time_ns=modified_time_ns,
                coded_width_pixels=header.coded_width_pixels,
                coded_height_pixels=header.coded_height_pixels,
            ),
        ),
        tuple(diagnostics),
    )


def _probe_audio(
    av: ModuleType,
    path: Path,
    header: _StreamHeader,
    *,
    cancel_event: Event | None = None,
) -> tuple[_RawAudioProbe, tuple[MediaDiagnostic, ...]]:
    _check_cancelled(cancel_event)
    container = _open_input(av, path, error_code="media_probe_failed")
    try:
        stream = _select_container_stream(container, header)
    except Exception:
        container.close()
        raise
    header_start = _header_presentation_time(header)
    first_frame_time: Fraction | None = None
    decoded_frame_count = 0
    decode_error: Exception | None = None
    try:
        try:
            for frame in container.decode(stream):
                _check_cancelled(cancel_event)
                decoded_frame_count += 1
                first_frame_time = _frame_presentation_time(frame)
                if header_start is not None or first_frame_time is not None:
                    break
        except _MediaProbeCancelled:
            raise
        except (OSError, av.error.FFmpegError) as error:
            decode_error = error
        except Exception as error:
            decode_error = error
    finally:
        container.close()

    if decoded_frame_count == 0:
        message = f"Audio stream has no decodable frames: {path}"
        if decode_error is not None:
            message = f"Unable to decode audio stream in {path}: {decode_error}"
        raise _media_error(
            "media_probe_failed",
            message,
            container_stream_index=header.container_stream_index,
        )
    first_time = header_start if header_start is not None else first_frame_time
    if first_time is None:
        raise _media_error(
            "media_timing_unavailable",
            "Audio stream has no usable start PTS and time base",
            container_stream_index=header.container_stream_index,
        )
    return (
        _RawAudioProbe(
            header=header,
            duration=_stream_duration(header),
            first_presentation_time=Time.seconds(first_time),
        ),
        (),
    )


def _open_input(av: ModuleType, path: Path, *, error_code: str) -> Any:
    try:
        return av.open(str(path), mode="r")
    except PermissionError as error:
        raise _media_error(
            "media_access_denied",
            f"Permission denied while opening media: {path}",
        ) from error
    except (OSError, av.error.FFmpegError) as error:
        raise _media_error(
            error_code,
            f"Unable to open media file {path}: {error}",
        ) from error
    except Exception as error:
        raise _media_error(
            error_code,
            f"Unable to open media file {path}: {error}",
        ) from error


def _select_container_stream(container: Any, header: _StreamHeader) -> Any:
    matches = tuple(
        stream
        for stream in container.streams
        if getattr(stream, "index", None) == header.container_stream_index
    )
    if len(matches) != 1:
        raise _media_error(
            "media_probe_failed",
            "Container stream table changed while probing",
            container_stream_index=header.container_stream_index,
        )
    stream = matches[0]
    if getattr(stream, "type", None) != header.stream_type:
        raise _media_error(
            "media_probe_failed",
            "Container stream kind changed while probing",
            container_stream_index=header.container_stream_index,
        )
    return stream


def _header_presentation_time(header: _StreamHeader) -> Fraction | None:
    if header.start_time is None or header.time_base is None:
        return None
    return Fraction(header.start_time) * header.time_base


def _frame_presentation_time(frame: Any) -> Fraction | None:
    pts = getattr(frame, "pts", None)
    time_base = _optional_positive_fraction(getattr(frame, "time_base", None))
    if isinstance(pts, bool) or not isinstance(pts, int) or time_base is None:
        return None
    return Fraction(pts) * time_base


def _stream_duration(header: _StreamHeader) -> Time | None:
    if (
        header.duration is None
        or header.duration <= 0
        or header.time_base is None
    ):
        return None
    duration = Fraction(header.duration) * header.time_base
    if duration <= 0:
        return None
    return Time.seconds(duration)


def _classify_cadence(
    presentation_times: list[Fraction],
    *,
    complete: bool,
) -> tuple[VideoFrameRateMode, FrameRate | None]:
    if not complete or len(presentation_times) < 3:
        return VideoFrameRateMode.UNKNOWN, None
    deltas = [
        current - previous
        for previous, current in zip(presentation_times, presentation_times[1:])
    ]
    if len(deltas) < 2 or any(delta <= 0 for delta in deltas):
        return VideoFrameRateMode.UNKNOWN, None
    distinct_deltas = set(deltas)
    if len(distinct_deltas) == 1:
        delta = deltas[0]
        return (
            VideoFrameRateMode.CONSTANT,
            FrameRate(delta.denominator, delta.numerator),
        )
    return VideoFrameRateMode.VARIABLE, None


def _frame_display_matrix(frame: Any, stream_index: int) -> bytes | None:
    """Read one decoded frame's display matrix with bounded memory.

    ``Frame.side_data`` caches a ``SideDataContainer`` on the frame, and that
    container holds the frame again, so every frame read through the property
    becomes part of a reference cycle only the cyclic garbage collector can
    free.  For 4K material one such frame is about 12 MiB, so reading side data
    on a whole verification scan (this module's ``FULL_SCAN``) retained several
    gigabytes of decoded frames until a generation-2 collection happened to run.

    The same view is therefore constructed directly, once per frame, and dropped
    with the loop iteration: ``_fresh_side_data_view`` returns a view PyAV never
    stores on the frame, so the frame and its buffers are released by reference
    counting as soon as the scan moves on.  The evidence read here is still the
    raw per-frame FFmpeg side data, so per-frame matrix conflicts and
    unsupported transforms are detected exactly as before.
    """

    matrices: list[bytes] = []
    for side_data in _frame_side_data(frame):
        side_type = getattr(side_data, "type", None)
        if getattr(side_type, "name", None) != "DISPLAYMATRIX":
            continue
        try:
            matrices.append(bytes(side_data))
        except Exception as error:
            raise _media_error(
                "unsupported_display_transform",
                "PyAV display matrix could not be read",
                container_stream_index=stream_index,
            ) from error
    if not matrices:
        return None
    if any(matrix != matrices[0] for matrix in matrices[1:]):
        raise _media_error(
            "unsupported_display_transform",
            "Video frame exposes conflicting display matrices",
            container_stream_index=stream_index,
        )
    return matrices[0]


_SIDE_DATA_CONTAINER: Any = None
_SIDE_DATA_CONTAINER_RESOLVED = False


def _fresh_side_data_view(frame: Any) -> Any:
    """Return PyAV's side-data view for ``frame`` without caching it there.

    PyAV exposes the view class publicly (``av.sidedata.sidedata.
    SideDataContainer``) and its constructor takes the owning frame, which is
    exactly what the caching property builds internally.  Constructing it here
    keeps the view out of the frame's own attribute cache, so no reference cycle
    is created and consumed frames die by reference counting.

    A frame that is not a PyAV frame (a duck-typed test double) is reported as
    ``None``; the caller then reads the plain ``side_data`` attribute.
    """

    global _SIDE_DATA_CONTAINER, _SIDE_DATA_CONTAINER_RESOLVED
    if not _SIDE_DATA_CONTAINER_RESOLVED:
        _SIDE_DATA_CONTAINER_RESOLVED = True
        try:
            module = import_module("av.sidedata.sidedata")
        except ModuleNotFoundError:
            module = None
        if module is not None:
            _SIDE_DATA_CONTAINER = getattr(module, "SideDataContainer", None)
    if _SIDE_DATA_CONTAINER is None:
        return None
    try:
        return _SIDE_DATA_CONTAINER(frame)
    except TypeError:
        return None


def _frame_side_data(frame: Any) -> Any:
    """Iterate one frame's side data with bounded memory (see above)."""

    view = _fresh_side_data_view(frame)
    if view is not None:
        return view
    return getattr(frame, "side_data", ())


def _display_transform(
    matrix: bytes | None,
    metadata: tuple[tuple[str, str], ...],
    stream_index: int,
) -> tuple[VideoDisplayTransform, tuple[MediaDiagnostic, ...]]:
    rotate_tag = next(
        (value for key, value in metadata if key.lower() == "rotate"),
        None,
    )
    tag_transform: VideoDisplayTransform | None = None
    tag_error: MediaError | None = None
    if rotate_tag is not None:
        try:
            tag_transform = _normalize_rotate_tag(rotate_tag, stream_index)
        except MediaError as error:
            tag_error = error

    if matrix is None:
        if tag_error is not None:
            raise tag_error
        return tag_transform or VideoDisplayTransform(), ()

    matrix_transform = _normalize_display_matrix(matrix, stream_index)
    diagnostics: list[MediaDiagnostic] = []
    if tag_error is not None:
        diagnostics.append(
            MediaDiagnostic(
                code="display_transform_tag_ignored",
                message="Invalid rotate tag was ignored because display matrix is authoritative",
                container_stream_index=stream_index,
                details=_details(rotate_tag=rotate_tag or ""),
            )
        )
    elif tag_transform is not None and tag_transform != matrix_transform:
        diagnostics.append(
            MediaDiagnostic(
                code="display_transform_conflict",
                message="Display matrix overrides a conflicting rotate tag",
                container_stream_index=stream_index,
                details=_details(
                    matrix_transform=_transform_text(matrix_transform),
                    rotate_tag=rotate_tag or "",
                    tag_transform=_transform_text(tag_transform),
                ),
            )
        )
    return matrix_transform, tuple(diagnostics)


def _normalize_display_matrix(
    raw: bytes,
    stream_index: int,
) -> VideoDisplayTransform:
    if len(raw) != 36:
        raise _media_error(
            "unsupported_display_transform",
            "Display matrix must contain exactly nine 32-bit values",
            container_stream_index=stream_index,
            details={"byte_length": len(raw)},
        )
    # FFmpeg layout: (a, b, u, c, d, v, x, y, w). The affine
    # coefficients and translation use 16.16; u/v/w use 2.30.
    a, b, u, c, d, v, x, y, w = unpack("=9i", raw)
    if u != 0 or v != 0 or w != 1 << 30:
        raise _media_error(
            "unsupported_display_transform",
            "Perspective display matrices are not supported",
            container_stream_index=stream_index,
            details={"u": u, "v": v, "w": w},
        )
    if x != 0 or y != 0:
        raise _media_error(
            "unsupported_display_transform",
            "Display matrix translation is not supported",
            container_stream_index=stream_index,
            details={"x": x, "y": y},
        )
    scale = 1 << 16
    coefficients = (a, b, c, d)
    if any(value not in (-scale, 0, scale) for value in coefficients):
        raise _media_error(
            "unsupported_display_transform",
            "Display matrix is not an exact orthogonal transform",
            container_stream_index=stream_index,
            details={"coefficients": coefficients},
        )
    normalized = tuple(value // scale for value in coefficients)
    mapping = {
        (1, 0, 0, 1): VideoDisplayTransform(0, False),
        (0, 1, -1, 0): VideoDisplayTransform(90, False),
        (-1, 0, 0, -1): VideoDisplayTransform(180, False),
        (0, -1, 1, 0): VideoDisplayTransform(270, False),
        (-1, 0, 0, 1): VideoDisplayTransform(0, True),
        (0, 1, 1, 0): VideoDisplayTransform(90, True),
        (1, 0, 0, -1): VideoDisplayTransform(180, True),
        (0, -1, -1, 0): VideoDisplayTransform(270, True),
    }
    transform = mapping.get(normalized)
    if transform is None:
        raise _media_error(
            "unsupported_display_transform",
            "Display matrix is not one of the eight supported orientations",
            container_stream_index=stream_index,
            details={"coefficients": normalized},
        )
    return transform


def _normalize_rotate_tag(value: str, stream_index: int) -> VideoDisplayTransform:
    try:
        degrees = Fraction(value.strip())
    except (ValueError, ZeroDivisionError) as error:
        raise _media_error(
            "unsupported_display_transform",
            "Rotate tag is not an exact numeric angle",
            container_stream_index=stream_index,
            details={"rotate_tag": value},
        ) from error
    normalized = degrees % 360
    if normalized.denominator != 1 or normalized.numerator not in (0, 90, 180, 270):
        raise _media_error(
            "unsupported_display_transform",
            "Rotate tag is not an orthogonal angle",
            container_stream_index=stream_index,
            details={"rotate_tag": value},
        )
    return VideoDisplayTransform(normalized.numerator, False)


def _header_rate_diagnostic(header: _StreamHeader) -> MediaDiagnostic | None:
    if header.stream_type != "video" or all(
        value is None
        for value in (header.average_rate, header.base_rate, header.guessed_rate)
    ):
        return None
    return MediaDiagnostic(
        code="header_frame_rate_candidates",
        message="Container frame-rate candidates are diagnostic only",
        container_stream_index=header.container_stream_index,
        details=_details(
            average_rate=_fraction_text(header.average_rate),
            base_rate=_fraction_text(header.base_rate),
            guessed_rate=_fraction_text(header.guessed_rate),
        ),
    )


def _is_attached_picture(stream: Any) -> bool:
    disposition = getattr(stream, "disposition", None)
    if disposition is None:
        return False
    attached_picture = getattr(type(disposition), "attached_pic", None)
    if attached_picture is None:
        return False
    try:
        return bool(disposition & attached_picture)
    except TypeError:
        return False


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _optional_positive_int(value: object) -> int | None:
    result = _optional_int(value)
    if result is None or result <= 0:
        return None
    return result


def _optional_positive_fraction(value: object) -> Fraction | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Fraction(value)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    if result <= 0:
        return None
    return result


def _details(**values: str) -> tuple[tuple[str, str], ...]:
    return tuple(sorted(values.items()))



# --- Fresh input color observation (Color owner consumer) -----------------

_COLOR_PRIMARIES = {1: "bt709"}
_COLOR_TRANSFER = {1: "bt709"}
_COLOR_MATRIX = {1: "bt709"}
_COLOR_RANGE = {1: "limited", 2: "full"}


def observe_video_color_with_pyav(
    path: Path,
    container_stream_index: int,
    *,
    cancel_event: Event | None = None,
):
    """Read one fresh physical color observation for a bound video Stream.

    Only the requested container Stream index is observed; the function never
    selects another Stream. Container/codec values and the first decoded frame
    are compared field by field: a disagreement is CONFLICTING, an absent field
    is UNSPECIFIED, and a recognized non-BT.709 or >8-bit signal is
    UNSUPPORTED. The media size / modified time bind the observation to the
    physical revision.
    """

    from movix.core import ColorRange
    from movix.media.color import ColorFieldState, VideoColorFacts

    _check_cancelled(cancel_event)
    av = _load_pyav()
    container = _open_input(av, path, error_code="media_open_failed")
    try:
        stream = None
        for candidate in container.streams:
            if candidate.index == container_stream_index:
                stream = candidate
                break
        if stream is None or stream.type != "video":
            raise _media_error(
                "media_probe_failed",
                "Requested container stream is not a video stream",
                container_stream_index=container_stream_index,
            )
        context = getattr(stream, "codec_context", None)
        codec = {
            "primaries": getattr(context, "color_primaries", None),
            "transfer": getattr(context, "color_trc", None),
            "matrix": getattr(context, "colorspace", None),
            "range": getattr(context, "color_range", None),
        }
        frame = None
        try:
            for candidate in container.decode(stream):
                _check_cancelled(cancel_event)
                frame = candidate
                break
        except (OSError, av.error.FFmpegError) as error:
            raise _media_error(
                "media_probe_failed",
                f"Unable to decode a video frame for color observation: {error}",
                container_stream_index=container_stream_index,
            ) from error
        frame_values = {
            "primaries": getattr(frame, "color_primaries", None),
            "transfer": getattr(frame, "color_trc", None),
            "matrix": getattr(frame, "colorspace", None),
            "range": getattr(frame, "color_range", None),
        }
    finally:
        container.close()

    pixel_format_value = (
        None if context is None else getattr(context, "pix_fmt", None)
    )
    try:
        stat = path.stat()
        size_bytes = int(stat.st_size)
        modified_time_ns = int(stat.st_mtime_ns)
    except OSError:
        size_bytes = 0
        modified_time_ns = 0
    return _build_video_color_facts(
        codec_values=codec,
        frame_values=frame_values,
        pixel_format=(
            pixel_format_value
            if isinstance(pixel_format_value, str)
            else None
        ),
        size_bytes=size_bytes,
        modified_time_ns=modified_time_ns,
        coded_width_pixels=_optional_positive_int(
            getattr(context, "width", None)
            or getattr(frame, "width", None)
        ),
        coded_height_pixels=_optional_positive_int(
            getattr(context, "height", None)
            or getattr(frame, "height", None)
        ),
    )


def _file_revision(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
    except OSError:
        return 0, 0
    return int(stat.st_size), int(stat.st_mtime_ns)


def _build_video_color_facts(
    *,
    codec_values: dict[str, int | None],
    frame_values: dict[str, int | None],
    pixel_format: str | None,
    size_bytes: int,
    modified_time_ns: int,
    coded_width_pixels: int | None = None,
    coded_height_pixels: int | None = None,
) -> VideoColorFacts:
    """Classify container/first-frame values into one exact color fact set."""

    from movix.core import ColorRange
    from movix.media.color import ColorFieldState, VideoColorFacts

    def classify(table, unspecified, values):
        values = [
            value
            for value in values
            if isinstance(value, int) and not isinstance(value, bool)
        ]
        specified = [value for value in values if value not in unspecified]
        if not specified:
            return None, ColorFieldState.UNSPECIFIED, None
        if len(set(specified)) > 1:
            return None, ColorFieldState.CONFLICTING, None
        raw = specified[0]
        token = table.get(raw)
        if token is None:
            token = f"code_{raw}"
        return raw, ColorFieldState.TARGET, token

    raw_primaries, primaries_state, primaries = classify(
        _COLOR_PRIMARIES,
        (0, 2),
        (codec_values["primaries"], frame_values["primaries"]),
    )
    raw_transfer, transfer_state, transfer = classify(
        _COLOR_TRANSFER,
        (0, 2),
        (codec_values["transfer"], frame_values["transfer"]),
    )
    raw_matrix, matrix_state, matrix = classify(
        _COLOR_MATRIX,
        (0, 2),
        (codec_values["matrix"], frame_values["matrix"]),
    )
    raw_range, range_state, range_token = classify(
        _COLOR_RANGE,
        (0,),
        (codec_values["range"], frame_values["range"]),
    )
    color_range = None
    if range_token == "limited":
        color_range = ColorRange.LIMITED
    elif range_token == "full":
        color_range = ColorRange.FULL
    bit_depth = _pixel_format_bit_depth(pixel_format)
    return VideoColorFacts(
        primaries=primaries,
        transfer=transfer,
        matrix=matrix,
        range=color_range,
        primaries_state=primaries_state,
        transfer_state=transfer_state,
        matrix_state=matrix_state,
        range_state=range_state,
        bit_depth=bit_depth,
        pixel_format=pixel_format,
        coded_width_pixels=coded_width_pixels,
        coded_height_pixels=coded_height_pixels,
        raw_primaries=raw_primaries,
        raw_transfer=raw_transfer,
        raw_matrix=raw_matrix,
        raw_range=raw_range,
        media_size_bytes=size_bytes,
        media_modified_time_ns=modified_time_ns,
    )


def _pixel_format_bit_depth(pixel_format: str | None) -> int | None:
    if not pixel_format:
        return None
    for marker, depth in (
        ("16le", 16),
        ("12le", 12),
        ("10le", 10),
        ("10be", 10),
    ):
        if pixel_format.endswith(marker):
            return depth
    return 8


def _fraction_text(value: Fraction | None) -> str:
    if value is None:
        return "null"
    return f"{value.numerator}/{value.denominator}"


def _transform_text(value: VideoDisplayTransform) -> str:
    return (
        f"rotation_cw={value.rotation_degrees_cw},"
        f"mirror_horizontal={str(value.mirrored_horizontally).lower()}"
    )
