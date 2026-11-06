"""Memory-owner ledger for the opt-in Preview memory investigation.

Every number here answers a different question, and they must not be summed
into one total:

* ``preview_decode`` reports the production video decode bridge counters
  (sessions opened, retained speculative frames, retained request identities).
* ``accepted_frames`` counts the live ``QtAVPreviewFrame`` objects and the RGB
  raster bytes they keep alive.  The accepted frame wraps one mutable transfer
  buffer, so more than a couple of live frames means deliveries are queuing.
* ``pyav_frames`` counts live PyAV ``VideoFrame`` objects and their pixel
  payload.  This is the fingerprint of the ``FULL_SCAN`` retention: PyAV caches
  a ``SideDataContainer`` on a frame that is read, which forms a reference cycle
  only the cyclic garbage collector can free, and one 4K frame is ~12 MiB.
* ``qimages`` counts live ``QImage`` objects and their bytes.
* ``filmstrip`` reports the Timeline filmstrip owner's bounded pixel cache and
  warm decoder count.
* ``diagnostics`` reports the shared interactive/background decode priority
  counters.

Nothing here is imported by ``src/``; it only reads public owner state and, for
the two Qt/PyAV object populations, the interpreter's object graph.
"""

from __future__ import annotations

import gc
from typing import Any


def _mb(value: int) -> float:
    return round(value / 1e6, 1)


def pyav_frames() -> dict[str, Any]:
    """Live PyAV decoded frames and the pixels they keep alive."""

    try:
        import av
    except ImportError:  # pragma: no cover - media extra not installed
        return {"available": False, "reason": "PyAV is not installed"}
    frames = 0
    payload_bytes = 0
    largest = 0
    for obj in gc.get_objects():
        if not isinstance(obj, av.VideoFrame):
            continue
        frames += 1
        try:
            size = obj.width * obj.height * 3 // 2
        except Exception:
            size = 0
        payload_bytes += size
        largest = max(largest, size)
    return {
        "available": True,
        "frames": frames,
        "payload_mb": _mb(payload_bytes),
        "largest_frame_mb": _mb(largest),
        "note": (
            "YUV420 payload estimate from coded dimensions; decoder padding, "
            "reference and thread-frame pools are not included"
        ),
    }


def accepted_frames() -> dict[str, Any]:
    """Live accepted Preview frames and their raster buffers."""

    try:
        from movix.ui.qt.real_media import QtAVPreviewFrame
    except Exception:  # pragma: no cover - Qt or native module missing
        return {"available": False, "reason": "Qt media boundary unavailable"}
    frames = 0
    raster_bytes = 0
    for obj in gc.get_objects():
        if not isinstance(obj, QtAVPreviewFrame):
            continue
        frames += 1
        raster = obj.raster
        if raster is None:
            continue
        try:
            raster_bytes += len(raster)
        except TypeError:
            pass
    return {
        "available": True,
        "frames": frames,
        "raster_mb": _mb(raster_bytes),
    }


def qimages() -> dict[str, Any]:
    """Live ``QImage`` objects and their storage."""

    try:
        from PySide6.QtGui import QImage
    except ImportError:  # pragma: no cover - PySide6 missing
        return {"available": False, "reason": "PySide6 is not installed"}
    images = 0
    total = 0
    for obj in gc.get_objects():
        if not isinstance(obj, QImage):
            continue
        images += 1
        try:
            total += obj.sizeInBytes()
        except Exception:
            continue
    return {"available": True, "images": images, "bytes_mb": _mb(total)}


def preview_decode(runtime: Any) -> dict[str, Any]:
    """Production decode-bridge counters for one tab runtime."""

    decoder = getattr(_preview_runtime(runtime), "_video_decoder", None)
    if decoder is None:
        return {"available": False, "reason": "no video decoder port"}
    record: dict[str, Any] = {"available": True}
    for attribute in (
        "sessions_opened",
        "retained_prefetch_frames",
        "promoted_frames",
        "promoted_prewarms",
        "yielded_speculatives",
    ):
        value = getattr(decoder, attribute, None)
        if value is not None:
            record[attribute] = int(value)
    retained_tasks = getattr(decoder, "retained_tasks", None)
    if retained_tasks is not None:
        record["retained_tasks"] = int(retained_tasks)
    return record


def coordinator(runtime: Any) -> dict[str, Any]:
    """App-owner state that can explain retained frames."""

    coordinator = _preview_runtime(runtime).coordinator
    state = coordinator.state
    buffered = len(getattr(coordinator, "_video_frames", ()))
    return {
        "buffered_video_frames": buffered,
        "dropped_video_frames": int(state.dropped_video_frames),
        "playback_status": state.playback_status.value,
        "visual_status": state.visual_status.value,
        "diagnostics": list(state.diagnostics)[-6:],
    }


def _preview_runtime(runtime: Any) -> Any:
    """Resolve the per-tab Preview runtime from whatever runtime is passed."""

    candidate = getattr(runtime, "preview_runtime", None)
    return runtime if candidate is None else candidate


def filmstrip(owner: Any) -> dict[str, Any]:
    """Timeline filmstrip owner caches; every value is a bounded budget."""

    if owner is None:
        return {"available": False, "reason": "no filmstrip owner"}
    record: dict[str, Any] = {"available": True}
    cache_bytes = getattr(owner, "_cache_bytes", None)
    if cache_bytes is not None:
        record["cache_bytes_mb"] = _mb(int(cache_bytes))
    cache = getattr(owner, "_cache", None)
    if cache is not None:
        record["cache_entries"] = len(cache)
    idle = getattr(owner, "_idle_decoders", None)
    if idle is not None:
        record["idle_decoders"] = len(idle)
        record["idle_decoder_limit"] = int(
            getattr(owner, "_max_idle_decoders", 0)
        )
    pending = getattr(owner, "_waiting", None)
    if pending is not None:
        record["queued_works"] = sum(len(queue) for queue in pending.values())
    record["decoder_open_count"] = int(
        getattr(owner, "_decoder_open_count", 0)
    )
    return record


def decode_priority() -> dict[str, Any]:
    """Shared interactive/background decode priority counters."""

    try:
        from movix.media import decode_priority_snapshot
    except Exception:  # pragma: no cover - media boundary missing
        return {"available": False}
    return {"available": True, **decode_priority_snapshot()}


def ledger(window: Any, runtime: Any) -> dict[str, Any]:
    """One phase-boundary snapshot of every memory owner this tool can see."""

    record: dict[str, Any] = {
        "pyav_frames": pyav_frames(),
        "accepted_frames": accepted_frames(),
        "qimages": qimages(),
        "decode_priority": decode_priority(),
    }
    if runtime is not None:
        record["preview_decode"] = preview_decode(runtime)
        try:
            record["coordinator"] = coordinator(runtime)
        except Exception as error:  # pragma: no cover - defensive boundary
            record["coordinator"] = {
                "available": False,
                "reason": type(error).__name__,
            }
    owner = None
    workspace = getattr(window, "workspace", None)
    if workspace is not None:
        owner = getattr(workspace, "timeline_filmstrip_owner", None)
    record["filmstrip"] = filmstrip(owner)
    return record


__all__ = [
    "accepted_frames",
    "coordinator",
    "decode_priority",
    "filmstrip",
    "ledger",
    "preview_decode",
    "pyav_frames",
    "qimages",
]
