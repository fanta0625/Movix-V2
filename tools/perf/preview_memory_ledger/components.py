"""Per-layer cost measurement for the opt-in Preview memory ledger.

Each component runs in its own short-lived process so its allocations cannot
pollute the phase measurements of the main run.  Every mode reports the delta
of the same three process metrics the main run uses:

* ``preview_session``  - one production native video decode session (the Rust
  executor's physical decoder for Program Preview) at this source and canvas;
* ``full_scan``        - one background PyAV verification decode of the whole
  file, the second physical decoder the product opens for the same material;
* ``filmstrip_decoder`` - one warm Timeline filmstrip sample decoder plus two
  decoded samples.

The numbers are process deltas, so they include allocator and decoder-internal
pools (FFmpeg thread-frame and reference frames) that no Python-level object
accounting can see.  They are published one layer at a time and never summed
with unrelated layers such as Qt raster backing stores.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

try:
    import psutil
except ImportError:  # pragma: no cover - reported as a gap
    psutil = None


def _mb(value: int | float | None) -> float | None:
    if value is None:
        return None
    return round(float(value) / 1e6, 1)


def _snapshot() -> dict[str, float] | None:
    if psutil is None:
        return None
    process = psutil.Process()
    info = process.memory_info()
    full = process.memory_full_info()
    return {
        "ws": _mb(info.rss),
        "pws": _mb(getattr(full, "uss", info.rss)),
        "priv": _mb(info.private),
    }


class _PeakSampler:
    """Record the peak of the three process metrics during one component run."""

    def __init__(self, interval_s: float = 0.1) -> None:
        self._interval_s = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.peak: dict[str, float] | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(self._interval_s):
            snapshot = _snapshot()
            if snapshot is None:
                return
            if self.peak is None:
                self.peak = dict(snapshot)
                continue
            for key, value in snapshot.items():
                self.peak[key] = max(self.peak[key], value)

    def stop(self) -> dict[str, float] | None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        self._thread = None
        return self.peak


def _delta(before: dict[str, float] | None, after: dict[str, float] | None) -> Any:
    if before is None or after is None:
        return None
    return {
        key: round(after[key] - before[key], 1)
        for key in ("ws", "pws", "priv")
    }


def _import_paths() -> None:
    root = Path(__file__).resolve().parents[3]
    for candidate in (root / "src", root):
        text = str(candidate)
        if text not in sys.path:
            sys.path.insert(0, text)


def _preview_session(media: Path, frames: int) -> dict[str, Any]:
    _import_paths()
    from movix.core import ContainerStreamBinding, StreamKind, Time
    from movix.media import PreviewVideoSource, open_preview_video_session

    baseline = _snapshot()
    source = PreviewVideoSource(
        media_path=media,
        binding=ContainerStreamBinding(
            container_stream_index=0,
            kind=StreamKind.VIDEO,
            format_stream_id=1,
        ),
    )
    sampler = _PeakSampler()
    sampler.start()
    session = open_preview_video_session(source)
    opened = _snapshot()
    for index in range(frames):
        session.decode_at(Time(index, 30), generation=1)
    steady = _snapshot()
    peak = sampler.stop()
    decoded = session.decoded_frame_count
    retained = session.retained_raw_frame_count
    session.close()
    return {
        "baseline": baseline,
        "open_delta": _delta(baseline, opened),
        "decode_steady_delta": _delta(baseline, steady),
        "decode_peak_delta": _delta(baseline, peak),
        "decoded_frames": decoded,
        "retained_raw_frames": retained,
    }


def _full_scan(media: Path) -> dict[str, Any]:
    _import_paths()
    from movix.media import CadenceProbeMode, probe_local_media

    baseline = _snapshot()
    sampler = _PeakSampler(interval_s=0.05)
    sampler.start()
    probe = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    peak = sampler.stop()
    video = probe.streams[0]
    return {
        "baseline": baseline,
        "peak_delta": _delta(baseline, peak),
        "frame_rate": str(getattr(video, "frame_rate", None)),
        "frame_rate_mode": str(getattr(video, "frame_rate_mode", None)),
        "note": (
            "the scan decodes the whole file and keeps no per-frame pixels; the "
            "reported peak is the decoder working set it needs while running"
        ),
    }


def _filmstrip_decoder(media: Path, samples: int) -> dict[str, Any]:
    _import_paths()
    from movix.core import (
        ContainerStreamBinding,
        MediaPathFlavor,
        StreamKind,
        Time,
    )
    from threading import Event

    from movix.media import (
        CadenceProbeMode,
        adapt_probe_to_expected_media_baseline,
        local_media_target,
        probe_local_media,
    )
    from movix.media._frame_sampling import _file_identity
    from movix.media.timeline_filmstrip import (
        VideoSampleDecoder,
        VideoSampleSource,
    )

    probe = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.NONE)
    stat = media.stat()
    baseline_signature = adapt_probe_to_expected_media_baseline(
        probe,
        file_identity=_file_identity(stat),
        size_bytes=stat.st_size,
        modified_time_ns=stat.st_mtime_ns,
    )
    target = local_media_target(media)
    binding = ContainerStreamBinding(
        container_stream_index=0,
        kind=StreamKind.VIDEO,
        format_stream_id=1,
    )
    source = VideoSampleSource(
        target=target,
        binding=binding,
        revision_signature=baseline_signature,
        presentation_offset=Time.zero(),
        display_transform=probe.streams[0].display_transform,
    )
    baseline = _snapshot()
    sampler = _PeakSampler(interval_s=0.05)
    sampler.start()
    decoder = VideoSampleDecoder(source, Event())
    opened = _snapshot()
    for index in range(samples):
        decoder.decode_at(Time(index * 2, 1))
    steady = _snapshot()
    peak = sampler.stop()
    decoder.close()
    closed = _snapshot()
    return {
        "baseline": baseline,
        "open_delta": _delta(baseline, opened),
        "decode_delta": _delta(baseline, steady),
        "decode_peak_delta": _delta(baseline, peak),
        "close_delta": _delta(baseline, closed),
        "samples": samples,
        "flavor": MediaPathFlavor.WINDOWS.value,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        choices=("preview_session", "full_scan", "filmstrip_decoder"),
    )
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--samples", type=int, default=2)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    if not args.media.is_file():
        raise SystemExit(f"media file does not exist: {args.media}")
    if args.mode == "preview_session":
        record = _preview_session(args.media, args.frames)
    elif args.mode == "full_scan":
        record = _full_scan(args.media)
    else:
        record = _filmstrip_decoder(args.media, args.samples)
    record["mode"] = args.mode
    record["media"] = str(args.media)
    record["pid"] = os.getpid()
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(record, indent=2, ensure_ascii=False), "utf-8"
        )
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
