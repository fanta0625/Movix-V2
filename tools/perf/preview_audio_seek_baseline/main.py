"""Measure the production native audio window decode of one real media file.

See ``README.md``. The tool consumes the production adapter
(``movix.media.decode_audio_with_pyav`` over ``movix._native.NativeAudioMixer``)
and never implements its own demux/decode. It records, per position, the wall
time of one window plus the native demux counters and the PCM digest.

``cold`` is a fresh mixer decoding the first window at that position (container
open included); ``warm`` is the following window of the same mixer, which is the
continuous-playback refill case.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from hashlib import sha256
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from movix.core import (  # noqa: E402
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import (  # noqa: E402
    AudioOutputSpec,
    AudioSampleFormat,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
)
from movix.media._native import load_native_module

DEFAULT_MEDIA = "C:/Users/xin/Videos/屏幕录制 2026-11-01 135759.mp4"
DEFAULT_POSITIONS = (0, 30, 120, 220)


def _request(
    *,
    media: Path,
    stream_index: int,
    format_stream_id: int,
    source_sample_rate: int,
    start: Time,
    window: Time,
) -> PyAVAudioDecodeRequest:
    return PyAVAudioDecodeRequest(
        media_path=media,
        timeline_range=TimeRange(start, window),
        source_range=TimeRange(start, window),
        binding=ContainerStreamBinding(
            stream_index,
            StreamKind.AUDIO,
            format_stream_id,
        ),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=source_sample_rate,
        output_spec=AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16),
    )


def _measure(
    mixer: object,
    *,
    arguments: argparse.Namespace,
    start: Time,
) -> dict[str, object]:
    mixer.reset_demux_stats()
    began = time.perf_counter()
    decoded = decode_audio_with_pyav(
        _request(
            media=arguments.media,
            stream_index=arguments.audio_stream_index,
            format_stream_id=arguments.audio_format_stream_id,
            source_sample_rate=arguments.source_sample_rate,
            start=start,
            window=arguments.window,
        ),
        mixer=mixer,
    )
    elapsed_ms = (time.perf_counter() - began) * 1000.0
    consumed_packets, consumed_bytes, foreign_packets, foreign_bytes = (
        mixer.demux_stats
    )
    payload = b"".join(block.payload for block in decoded.blocks)
    return {
        "position_seconds": float(start.to_fraction()),
        "wall_ms": round(elapsed_ms, 3),
        "consumed_packets": consumed_packets,
        "consumed_payload_bytes": consumed_bytes,
        "foreign_packets": foreign_packets,
        "foreign_payload_bytes": foreign_bytes,
        "output_frames": decoded.window.output_frame_count,
        "pcm_sha256": sha256(payload).hexdigest(),
    }


def _summary(rows: list[dict[str, object]]) -> dict[str, object]:
    return {
        "samples": rows,
        "median_wall_ms": round(
            statistics.median(float(row["wall_ms"]) for row in rows),
            3,
        ),
        "median_consumed_packets": statistics.median(
            int(row["consumed_packets"]) for row in rows
        ),
        "median_consumed_payload_bytes": statistics.median(
            int(row["consumed_payload_bytes"]) for row in rows
        ),
        "max_foreign_packets": max(int(row["foreign_packets"]) for row in rows),
        "max_foreign_payload_bytes": max(
            int(row["foreign_payload_bytes"]) for row in rows
        ),
        "pcm_sha256": rows[0]["pcm_sha256"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, default=Path(DEFAULT_MEDIA))
    parser.add_argument("--audio-stream-index", type=int, default=1)
    parser.add_argument("--audio-format-stream-id", type=int, default=2)
    parser.add_argument("--source-sample-rate", type=int, default=48_000)
    parser.add_argument("--window-ms", type=int, default=250)
    parser.add_argument(
        "--positions",
        type=float,
        nargs="+",
        default=list(DEFAULT_POSITIONS),
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--label", default="run")
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args(argv)
    if not arguments.media.is_file():
        print(f"media is missing: {arguments.media}", file=sys.stderr)
        return 2
    arguments.window = Time(arguments.window_ms, 1_000)
    module = load_native_module()
    report: dict[str, object] = {
        "label": arguments.label,
        "media": str(arguments.media),
        "native_module": module.__file__,
        "window_ms": arguments.window_ms,
        "repeats": arguments.repeats,
        "counters": (
            "demux packets and AVPacket.size payload bytes; not disk I/O"
        ),
        "positions": {},
    }
    for position_seconds in arguments.positions:
        position = Time(int(round(position_seconds * 1_000)), 1_000)
        cold: list[dict[str, object]] = []
        warm: list[dict[str, object]] = []
        for _ in range(arguments.repeats):
            mixer = module.NativeAudioMixer()
            try:
                cold.append(
                    _measure(mixer, arguments=arguments, start=position)
                )
                warm.append(
                    _measure(
                        mixer,
                        arguments=arguments,
                        start=position + arguments.window,
                    )
                )
            finally:
                mixer.close()
        report["positions"][str(position_seconds)] = {
            "cold": _summary(cold),
            "warm": _summary(warm),
        }
        summary = report["positions"][str(position_seconds)]
        print(
            f"{arguments.label} {position_seconds:>7.1f}s "
            f"cold={summary['cold']['median_wall_ms']:8.2f}ms "
            f"warm={summary['warm']['median_wall_ms']:8.2f}ms "
            f"foreign_packets={summary['cold']['max_foreign_packets']} "
            f"consumed_packets={summary['warm']['median_consumed_packets']}",
            flush=True,
        )
    if arguments.output is not None:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
