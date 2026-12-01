"""One-frame headless Program rendering for ``movix preview``.

The renderer decodes each Program video layer through the production native
preview session (``movix.media.PreviewVideoSession``) and composes the final
canvas through the single shared compositor
(``movix.media.compose_program_canvas_layers``). Caption and Title/Graphics
layers use the same shared paint DTOs Preview and Export consume, so the headless
frame is the same Program frame, not a second rendering path.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from movix.core import (
    AnimationStickerObject,
    Asset,
    ProgramCanvas,
    Project,
    Time,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.media import (
    CanvasCompositorLayer,
    LutLibrary,
    PreviewVideoSource,
    compose_program_canvas_layers,
    local_media_path,
    open_preview_video_session,
    resolve_creative_lut,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    observe_local_file,
)
from movix.export._publication import publish_target
from movix.media.caption_rendering import CaptionPaint
from movix.media.graphics_rendering import GraphicsObjectPaint, GraphicsPaint
from movix.program import (
    ProgramEvaluationResult,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    ProgramInstantVideo,
    evaluate_program_at,
)

from .errors import OperationFailure
from .models import PreviewFrameResult


@dataclass(frozen=True, slots=True)
class RenderedCanvas:
    width: int
    height: int
    rgb24: bytes
    video_layer_count: int
    has_caption: bool
    has_graphics: bool


@dataclass(slots=True)
class _DecodeSessions:
    """One bounded decode session per physical bound video stream."""

    sessions: dict[tuple[str, str], object] = field(default_factory=dict)

    def frame_at(self, asset: Asset, stream: VideoStream, at: Time) -> object:
        key = (asset.id, stream.id)
        session = self.sessions.get(key)
        if session is None:
            if stream.binding is None:
                raise OperationFailure(
                    "media_binding_missing",
                    "The Video Stream has no confirmed container binding",
                    details=(
                        ("asset_id", asset.id),
                        ("stream_id", stream.id),
                    ),
                )
            session = open_preview_video_session(
                PreviewVideoSource(
                    Path(local_media_path(asset.semantic_media_target)),
                    stream.binding,
                )
            )
            self.sessions[key] = session
        return session.decode_at(at, generation=0)  # type: ignore[attr-defined]

    def close(self) -> None:
        for session in self.sessions.values():
            try:
                session.close()  # type: ignore[attr-defined]
            except Exception:
                pass
        self.sessions.clear()


def render_program_frame(
    project: Project,
    *,
    at: Time,
    session_id: str,
    project_revision: int,
    lut_library: LutLibrary | None = None,
) -> RenderedCanvas:
    """Render the exact Program frame at one Timeline instant."""

    program = evaluate_program_at(
        project,
        correlation=ProgramInputCorrelation(
            session_id,
            project.id,
            project.sequence.id,
            project.timeline.id,
            project_revision,
            create_project_semantic_snapshot(project),
        ),
        at=at,
    )
    if not isinstance(program, ProgramEvaluationSuccess):
        raise _program_failure(program)
    instant = program.semantics
    if instant.caption_layer is None and not instant.video_layers:
        if not instant.graphics_layers:
            raise OperationFailure(
                "preview_frame_empty",
                "The requested Program frame has no video, caption or graphics "
                "content",
                details=(("timeline_frame", str(instant.at.to_fraction())),),
            )
    canvas = instant.header.canvas_intent.canvas
    decode = _DecodeSessions()
    try:
        layers = _video_layers(
            project,
            instant.video_layers,
            decode,
            lut_library,
        )
    finally:
        decode.close()
    caption = _caption_paint(instant.caption_layer)
    graphics = _graphics_paint(instant.graphics_layers, at, canvas)
    rgb24 = compose_program_canvas_layers(
        canvas,
        layers,
        caption=caption,
        graphics=graphics,
    )
    return RenderedCanvas(
        width=canvas.width_pixels,
        height=canvas.height_pixels,
        rgb24=rgb24,
        video_layer_count=len(layers),
        has_caption=caption is not None,
        has_graphics=graphics is not None,
    )


def write_preview_png(
    rendered: RenderedCanvas,
    output: Path,
    *,
    timeline_frame: int,
    replace_existing: bool,
) -> PreviewFrameResult:
    """Write one rendered canvas to a PNG through the frozen publication boundary.

    The target is observed before anything is written, exactly like an Export
    target: a confirmed existing regular file may be replaced only when the
    caller asked for it, a missing target is published with the no-clobber
    primitive, and an object that appears after that observation is rejected
    instead of overwritten. Every write/publication failure is a stable
    operation error and this invocation's temporary file is removed.
    """

    target = Path(output).expanduser()
    if target.suffix.lower() != ".png":
        raise OperationFailure(
            "preview_output_invalid",
            "A preview frame target must be a .png file",
            details=(("output_path", str(target)),),
        )
    resolved = target.resolve()
    if not resolved.parent.is_dir():
        raise OperationFailure(
            "preview_output_invalid",
            "The preview frame target directory does not exist",
            details=(("output_path", str(resolved)),),
        )
    try:
        observation = observe_local_file(resolved)
    except ExportBackendError as error:
        raise OperationFailure(
            "preview_output_invalid",
            "The preview frame target could not be observed",
            details=(
                ("output_path", str(resolved)),
                ("reason", error.code.value),
            ),
        ) from None
    replaced = observation.existed
    if replaced and not observation.is_regular_file:
        raise OperationFailure(
            "preview_output_invalid",
            "The preview frame target exists but is not a regular file",
            details=(("output_path", str(resolved)),),
        )
    if replaced and not replace_existing:
        raise OperationFailure(
            "preview_output_exists",
            "The preview frame target already exists",
            details=(("output_path", str(resolved)),),
        )
    payload = _encode_png(rendered.width, rendered.height, rendered.rgb24)
    temporary = resolved.with_name(f".{resolved.name}.{_token()}.tmp")
    try:
        _write_payload(temporary, payload)
    except OSError as error:
        _remove_temporary(temporary)
        raise OperationFailure(
            "preview_write_failed",
            "The preview frame temporary file could not be written",
            details=(
                ("output_path", str(resolved)),
                ("reason", type(error).__name__),
            ),
        ) from None
    try:
        publish_target(temporary, resolved, observation=observation)
    except ExportBackendError as error:
        cleaned = _remove_temporary(temporary)
        raise OperationFailure(
            _PUBLISH_FAILURE_CODES.get(
                error.code.value, "preview_publish_failed"
            ),
            error.message,
            details=(
                ("output_path", str(resolved)),
                ("reason", error.code.value),
                ("temporary_cleaned", "true" if cleaned else "false"),
            ),
        ) from None
    except OSError as error:
        cleaned = _remove_temporary(temporary)
        raise OperationFailure(
            "preview_publish_failed",
            "The preview frame could not be published",
            details=(
                ("output_path", str(resolved)),
                ("reason", type(error).__name__),
                ("temporary_cleaned", "true" if cleaned else "false"),
            ),
        ) from None
    _remove_temporary(temporary)
    return PreviewFrameResult(
        output_path=str(resolved),
        timeline_frame=timeline_frame,
        width=rendered.width,
        height=rendered.height,
        video_layer_count=rendered.video_layer_count,
        has_caption=rendered.has_caption,
        has_graphics=rendered.has_graphics,
        replaced_existing=replaced,
    )


# One frozen-target publication boundary already owns these outcomes; the
# headless preview publishes the same facts under its own stable codes.
_PUBLISH_FAILURE_CODES = {
    ExportBackendErrorCode.TARGET_EXISTS.value: "preview_output_exists",
    ExportBackendErrorCode.TARGET_STALE.value: "preview_output_conflict",
    ExportBackendErrorCode.TARGET_INVALID.value: "preview_output_invalid",
}


def _write_payload(temporary: Path, payload: bytes) -> None:
    """Write this invocation's temporary artifact (one seam for failure tests)."""

    temporary.write_bytes(payload)


def _remove_temporary(temporary: Path) -> bool:
    """Remove this invocation's temporary artifact; report whether it is gone."""

    try:
        temporary.unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


def _video_layers(
    project: Project,
    videos: tuple[ProgramInstantVideo, ...],
    decode: _DecodeSessions,
    lut_library: LutLibrary | None,
) -> tuple[CanvasCompositorLayer, ...]:
    groups: dict[str, int] = {}
    layers: list[CanvasCompositorLayer] = []
    for video in videos:
        asset = project.get_asset(video.source.asset_id)
        stream = asset.get_stream(video.source.stream_id)
        if not isinstance(stream, VideoStream):
            raise OperationFailure(
                "preview_source_is_not_video",
                "The Program video layer does not bind a Video Stream",
                details=(("stream_id", stream.id),),
            )
        ratio = _source_pixel_aspect_ratio(asset, stream)
        decoded = decode.frame_at(asset, stream, video.sample_time)
        raster, width, height = _tight_rgb24(decoded)
        transition_group = None
        if video.transition_id is not None:
            transition_group = groups.setdefault(
                video.transition_id, len(groups)
            )
        layers.append(
            CanvasCompositorLayer(
                raster=raster,
                width=width,
                height=height,
                display_transform=stream.display_transform,
                source_pixel_aspect_ratio=ratio,
                transform=video.transform,
                opacity=video.opacity,
                blend_mode=video.blend_mode,
                transition_group=transition_group,
                mix_weight=video.mix_weight,
                fade_color=(
                    None
                    if video.fade_color is None
                    else (
                        video.fade_color.red,
                        video.fade_color.green,
                        video.fade_color.blue,
                    )
                ),
                effects=tuple(
                    effect for effect in video.effects if effect.enabled
                ),
                color=video.color,
                lut=(
                    None
                    if video.lut is None
                    else _resolved_lut(video.lut, lut_library)
                ),
            )
        )
    return tuple(layers)


def _resolved_lut(reference: object, library: LutLibrary | None) -> object:
    try:
        return resolve_creative_lut(reference, library)  # type: ignore[arg-type]
    except Exception as error:
        raise OperationFailure(
            str(getattr(error, "code", "lut_missing")),
            str(getattr(error, "message", None) or "Creative LUT is unavailable"),
        ) from error


def _source_pixel_aspect_ratio(asset: Asset, stream: VideoStream) -> Fraction:
    baseline = asset.expected_media_baseline
    binding = stream.binding
    if baseline is None or binding is None:
        raise OperationFailure(
            "media_geometry_unverified",
            "The source pixel aspect ratio cannot be proven for this Stream",
            details=(("asset_id", asset.id), ("stream_id", stream.id)),
        )
    for physical in baseline.physical_streams:
        if physical.container_stream_index != binding.container_stream_index:
            continue
        if physical.kind.value != "video":
            continue
        if physical.pixel_aspect_ratio is None:
            break
        return Fraction(physical.pixel_aspect_ratio)
    raise OperationFailure(
        "media_geometry_unverified",
        "The source pixel aspect ratio cannot be proven for this Stream",
        details=(("asset_id", asset.id), ("stream_id", stream.id)),
    )


def _tight_rgb24(decoded: object) -> tuple[bytes, int, int]:
    width = int(getattr(decoded, "width"))
    height = int(getattr(decoded, "height"))
    line_size = int(getattr(decoded, "line_size"))
    payload = getattr(decoded, "payload")
    if not isinstance(payload, bytes):
        raise OperationFailure(
            "preview_decode_failed",
            "The decoded frame did not carry RGB24 bytes",
        )
    row_bytes = width * 3
    if line_size == row_bytes:
        return payload[: height * row_bytes], width, height
    packed = b"".join(
        payload[row * line_size : row * line_size + row_bytes]
        for row in range(height)
    )
    return packed, width, height


def _caption_paint(layer: object) -> CaptionPaint | None:
    if layer is None:
        return None
    return CaptionPaint(text=layer.text, style=layer.style, allow_fallback=False)


def _graphics_paint(
    layers: tuple[object, ...],
    at: Time,
    canvas: ProgramCanvas,
) -> GraphicsPaint | None:
    if not layers:
        return None
    objects: list[GraphicsObjectPaint] = []
    for layer in layers:
        graphic = layer.graphics
        alpha = layer.alpha_at(at)
        sticker = None
        if isinstance(graphic, AnimationStickerObject):
            alpha = alpha * graphic.opacity
            sticker = _sticker_raster(layer, graphic, at, canvas)
        objects.append(
            GraphicsObjectPaint(
                graphic=graphic,
                opacity=alpha,
                reveal_elapsed=layer.reveal_elapsed_at(at),
                sticker=sticker,
            )
        )
    return GraphicsPaint(objects=tuple(objects), allow_fallback=False)


def _sticker_raster(
    layer: object,
    graphic: AnimationStickerObject,
    at: Time,
    canvas: ProgramCanvas,
) -> object:
    from movix.media import animation_resource_resolution, render_animation_sticker

    resource = getattr(layer, "animation_resource", None)
    if resource is None:
        raise OperationFailure(
            "animation_resource_unavailable",
            "The animation sticker resource is missing from the Project",
            details=(("object_id", graphic.object_id),),
        )
    resolution = animation_resource_resolution(resource)
    if not resolution.is_resolved:
        raise OperationFailure(
            str(getattr(resolution, "code", ANIMATION_FALLBACK_CODE)),
            str(
                getattr(resolution, "message", None)
                or "The animation document is unavailable"
            ),
            details=(("resource_id", resource.id),),
        )
    raster = render_animation_sticker(
        resolution,
        sticker=graphic,
        at=at,
        canvas=canvas,
    )
    if raster is None:
        raise OperationFailure(
            "animation_sticker_inactive",
            "The animation sticker is not active at the requested frame",
            details=(("object_id", graphic.object_id),),
        )
    return raster


ANIMATION_FALLBACK_CODE = "animation_resource_unavailable"


def _program_failure(result: ProgramEvaluationResult) -> OperationFailure:
    issue = getattr(result, "issue", None)
    code = getattr(issue, "code", None)
    message = getattr(issue, "message", None)
    normalized = code
    if normalized is not None and not isinstance(normalized, str):
        normalized = str(getattr(normalized, "value", normalized))
    details: list[tuple[str, str]] = []
    path = getattr(issue, "path", None)
    if isinstance(path, str) and path:
        details.append(("path", path))
    return OperationFailure(
        normalized or "program_evaluation_blocked",
        message or "The Program could not be evaluated",
        details=tuple(details),
    )


def _encode_png(width: int, height: int, rgb24: bytes) -> bytes:
    if len(rgb24) != width * height * 3:
        raise OperationFailure(
            "preview_encode_failed",
            "The composed canvas does not cover its declared raster",
        )
    stride = width * 3
    raw = bytearray()
    for row in range(height):
        raw.append(0)
        raw.extend(rgb24[row * stride : row * stride + stride])

    def chunk(kind: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + kind
            + body
            + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )


def _token() -> str:
    from uuid import uuid4

    return uuid4().hex


__all__ = (
    "RenderedCanvas",
    "render_program_frame",
    "write_preview_png",
)
