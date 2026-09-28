"""Measure the current Windows Preview single-frame decode boundary.

Production video decode now runs inside the Rust ``NativeVideoExecutor``, so
the Python ``av.open``/``seek``/``decode`` wrappers this tool installs no longer
intercept the live path. Those stages are reported as **not captured** on this
boundary (``coverage.not_captured`` and per-stage ``captured: false``) with null
percentiles; a zero call count is never reported as a zero-duration
measurement. The Python boundary, total and conversion stages still fire and
remain measured.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
from time import perf_counter_ns
from typing import Any, Iterator

import av


ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[2]
DEFAULT_MEDIA = (
    REPO_ROOT
    / "tests"
    / ".tmp"
    / "preview-decode-baseline"
    / "fixture"
    / "preview_1080p25_long_gop.mp4"
)
DEFAULT_OUTPUT = (
    REPO_ROOT
    / "tests"
    / ".tmp"
    / "preview-decode-baseline"
    / "artifacts"
    / "latest.json"
)
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from movix.core import (  # noqa: E402
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
)
import movix.media.preview_video as preview_video_module  # noqa: E402
from movix.media import (  # noqa: E402
    PreviewVideoSource,
    open_preview_video_session,
)
from movix.ui.qt import real_media  # noqa: E402


_STAGES = ("open", "seek", "decode", "convert", "close")


@dataclass(slots=True)
class _StageObservation:
    durations_ns: dict[str, int] = field(
        default_factory=lambda: defaultdict(int)
    )
    calls: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def record(self, stage: str, elapsed_ns: int) -> None:
        self.durations_ns[stage] += elapsed_ns
        self.calls[stage] += 1


class _MeasuredIterator:
    def __init__(self, iterator: Iterator[Any], observed: _StageObservation):
        self._iterator = iterator
        self._observed = observed

    def __iter__(self) -> _MeasuredIterator:
        return self

    def __next__(self) -> Any:
        started = perf_counter_ns()
        try:
            return next(self._iterator)
        finally:
            self._observed.record("decode", perf_counter_ns() - started)


class _MeasuredContainer:
    def __init__(self, container: Any, observed: _StageObservation):
        self._container = container
        self._observed = observed

    def __getattr__(self, name: str) -> Any:
        return getattr(self._container, name)

    def seek(self, *args: Any, **kwargs: Any) -> Any:
        started = perf_counter_ns()
        try:
            return self._container.seek(*args, **kwargs)
        finally:
            self._observed.record("seek", perf_counter_ns() - started)

    def decode(self, *args: Any, **kwargs: Any) -> _MeasuredIterator:
        return _MeasuredIterator(
            iter(self._container.decode(*args, **kwargs)),
            self._observed,
        )

    def close(self) -> None:
        started = perf_counter_ns()
        try:
            self._container.close()
        finally:
            self._observed.record("close", perf_counter_ns() - started)


@contextmanager
def _observe_decode_stages(
    observed: _StageObservation,
) -> Iterator[None]:
    original_open = av.open
    original_convert = real_media._video_frame_to_qimage
    original_decode_convert = getattr(preview_video_module, "_to_decoded_frame", None)

    def measured_open(*args: Any, **kwargs: Any) -> _MeasuredContainer:
        started = perf_counter_ns()
        try:
            container = original_open(*args, **kwargs)
        finally:
            observed.record("open", perf_counter_ns() - started)
        return _MeasuredContainer(container, observed)

    def measured_session_convert(frame: object, time: object) -> Any:
        started = perf_counter_ns()
        try:
            return original_decode_convert(frame, time)
        finally:
            observed.record("convert", perf_counter_ns() - started)

    def measured_convert(frame: object) -> Any:
        started = perf_counter_ns()
        try:
            return original_convert(frame)
        finally:
            observed.record("convert", perf_counter_ns() - started)

    av.open = measured_open
    if original_decode_convert is not None:
        preview_video_module._to_decoded_frame = measured_session_convert
    real_media._video_frame_to_qimage = measured_convert
    try:
        yield
    finally:
        av.open = original_open
        if original_decode_convert is not None:
            preview_video_module._to_decoded_frame = original_decode_convert
        real_media._video_frame_to_qimage = original_convert


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def _summary(values: list[float]) -> dict[str, float | int | None]:
    return {
        "samples": len(values),
        "p50_ms": _percentile(values, 0.50),
        "p95_ms": _percentile(values, 0.95),
        "max_ms": max(values) if values else None,
    }


def _safe_output(path: Path) -> Path:
    resolved = path.resolve()
    allowed_roots = (
        (REPO_ROOT / "tests" / ".tmp").resolve(),
        (ROOT / "artifacts").resolve(),
    )
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise ValueError(
            "Report output must stay under tests/.tmp or the tool artifacts "
            "directory"
        )
    return resolved


def _media_label(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return f"<external>/{path.name}"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _fraction_text(value: Fraction | None) -> str | None:
    if value is None:
        return None
    return f"{value.numerator}/{value.denominator}"


def _inspect_media(path: Path, stream_index: int) -> dict[str, Any]:
    container = av.open(str(path), mode="r")
    try:
        stream = next(
            (
                candidate
                for candidate in container.streams.video
                if candidate.index == stream_index
            ),
            None,
        )
        if stream is None:
            raise ValueError(
                f"Video stream index {stream_index} does not exist"
            )
        duration = None
        if stream.duration is not None and stream.time_base is not None:
            duration = Fraction(stream.duration) * Fraction(stream.time_base)
        elif container.duration is not None:
            duration = Fraction(container.duration, av.time_base)
        rate = (
            None
            if stream.average_rate is None
            else Fraction(stream.average_rate)
        )
        return {
            "duration": duration,
            "rate": rate,
            "width": stream.codec_context.width,
            "height": stream.codec_context.height,
            "codec": stream.codec_context.name,
            "time_base": (
                None
                if stream.time_base is None
                else Fraction(stream.time_base)
            ),
        }
    finally:
        container.close()


def _sample_positions(
    *,
    pattern: str,
    count: int,
    duration: Fraction,
    rate: Fraction,
) -> tuple[Fraction, ...]:
    frame_duration = Fraction(1, 1) / rate
    latest = max(Fraction(0), duration - frame_duration)
    if pattern == "sequential":
        return tuple(
            min(index * frame_duration, latest) for index in range(count)
        )
    anchors = (
        Fraction(0),
        Fraction(7, 10),
        Fraction(1, 10),
        Fraction(9, 10),
        Fraction(3, 10),
        Fraction(1, 2),
        Fraction(1, 50),
        Fraction(4, 5),
    )
    return tuple(
        min(latest, latest * anchors[index % len(anchors)])
        for index in range(count)
    )


def _snapshot(observed: _StageObservation) -> tuple[dict[str, int], dict[str, int]]:
    return (
        {stage: observed.durations_ns.get(stage, 0) for stage in _STAGES},
        {stage: observed.calls.get(stage, 0) for stage in _STAGES},
    )


def _delta(
    before: tuple[dict[str, int], dict[str, int]],
    after: tuple[dict[str, int], dict[str, int]],
) -> tuple[dict[str, float], dict[str, int]]:
    stage_ms = {
        stage: (after[0][stage] - before[0][stage]) / 1_000_000
        for stage in _STAGES
    }
    calls = {
        stage: after[1][stage] - before[1][stage] for stage in _STAGES
    }
    return stage_ms, calls


def _run_sample(
    observed: _StageObservation,
    session: Any,
    *,
    sample_time: Time,
    generation: int,
    pattern: str,
    sample_index: int,
) -> dict[str, Any]:
    before = _snapshot(observed)
    started = perf_counter_ns()
    try:
        decoded = session.decode_at(
            sample_time,
            generation=generation,
        )
        # The Core video display transform now belongs to the Rust executor,
        # not this Python physical-session microbenchmark.
        image = real_media._video_frame_to_qimage(decoded)
    except Exception as error:  # The report must retain failed samples.
        total_ns = perf_counter_ns() - started
        stage_ms, _ = _delta(before, _snapshot(observed))
        return {
            "pattern": pattern,
            "sample_index": sample_index,
            "position": _fraction_text(sample_time.to_fraction()),
            "status": "error",
            "error_type": type(error).__name__,
            "error": str(error).replace(str(REPO_ROOT), "<repo>"),
            "total_ms": total_ns / 1_000_000,
            "stage_ms": stage_ms,
        }
    total_ns = perf_counter_ns() - started
    stage_ms, stage_calls = _delta(before, _snapshot(observed))
    measured_ns = sum(stage_ms.values()) * 1_000_000
    return {
        "pattern": pattern,
        "sample_index": sample_index,
        "position": _fraction_text(sample_time.to_fraction()),
        "status": "ok",
        "total_ms": total_ns / 1_000_000,
        "stage_ms": stage_ms,
        "stage_calls": stage_calls,
        "python_boundary_ms": max(0, total_ns - measured_ns) / 1_000_000,
        "decoded_presentation_time": _fraction_text(
            decoded.presentation_time.to_fraction()
        ),
        "image": {
            "width": image.width(),
            "height": image.height(),
            "bytes_per_line": image.bytesPerLine(),
        },
        "session": {
            "seek_count": session.seek_count,
            "decoded_frame_count": session.decoded_frame_count,
        },
    }


_NOT_CAPTURED_REASON = (
    "no call observed at this boundary; the production video decode owner is "
    "the Rust NativeVideoExecutor, so the Python av.open/seek/decode wrappers "
    "no longer intercept the live open/seek/decode path"
)


def _captured_stages(
    samples: list[dict[str, Any]],
    session_totals: dict[str, Any],
) -> dict[str, bool]:
    """Report which stages actually produced at least one call.

    A stage with zero observed calls is *not captured* on this boundary; its
    zero is an absence of instrumentation, never a zero-duration measurement.
    """

    calls = {stage: 0 for stage in _STAGES}
    for sample in samples:
        if sample["status"] != "ok":
            continue
        for stage, count in sample.get("stage_calls", {}).items():
            calls[stage] = calls.get(stage, 0) + count
    for totals in session_totals.values():
        calls["open"] += totals.get("open_calls", 0)
        calls["close"] += totals.get("close_calls", 0)
    return {stage: calls[stage] > 0 for stage in _STAGES}


def _summaries(
    samples: list[dict[str, Any]],
    captured: dict[str, bool],
) -> dict[str, Any]:
    successful = [sample for sample in samples if sample["status"] == "ok"]
    result: dict[str, Any] = {
        "requested_samples": len(samples),
        "successful_samples": len(successful),
        "failed_samples": len(samples) - len(successful),
        "total": _summary([sample["total_ms"] for sample in successful]),
        "python_boundary": _summary(
            [sample["python_boundary_ms"] for sample in successful]
        ),
        "stages": {},
    }
    for stage in _STAGES:
        summary = _summary(
            [sample["stage_ms"][stage] for sample in successful]
            if captured[stage]
            else []
        )
        summary["captured"] = captured[stage]
        result["stages"][stage] = summary
    return result


def _runtime_environment() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python": platform.python_version(),
        "pyav": av.__version__,
        "ffmpeg_libraries": {
            key: ".".join(str(part) for part in value)
            for key, value in av.library_versions.items()
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--media", type=Path, default=DEFAULT_MEDIA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--stream-index", type=int, default=0)
    parser.add_argument("--samples", type=int, default=32)
    parser.add_argument(
        "--pattern",
        choices=("sequential", "seek", "both"),
        default="both",
    )
    args = parser.parse_args()

    if os.name != "nt":
        parser.error("This baseline currently validates Windows only")
    if args.samples < 4:
        parser.error("--samples must be at least 4")
    media_path = args.media.resolve()
    if not media_path.is_file():
        parser.error(
            "Media fixture is missing; run generate_fixture.py first or pass "
            "--media"
        )
    output = _safe_output(args.output)
    media = _inspect_media(media_path, args.stream_index)
    duration = media["duration"]
    rate = media["rate"]
    if duration is None or duration <= 0:
        parser.error("The selected video stream has no positive duration")
    if rate is None or rate <= 0:
        parser.error("The selected video stream has no positive average rate")

    patterns = (
        ("sequential", "seek") if args.pattern == "both" else (args.pattern,)
    )
    samples: list[dict[str, Any]] = []
    session_totals: dict[str, Any] = {}
    generation = 0
    for pattern in patterns:
        positions = _sample_positions(
            pattern=pattern,
            count=args.samples,
            duration=duration,
            rate=rate,
        )
        source = PreviewVideoSource(
            media_path,
            ContainerStreamBinding(args.stream_index, StreamKind.VIDEO),
        )
        observed = _StageObservation()
        try:
            with _observe_decode_stages(observed):
                open_before = _snapshot(observed)
                session = open_preview_video_session(source)
                open_ms, open_calls = _delta(
                    open_before, _snapshot(observed)
                )
                for sample_index, position in enumerate(positions):
                    # Continuous playback keeps one generation; scrub/seek
                    # jumps are discontinuities that bump it.
                    if pattern == "sequential":
                        sample_generation = 1
                    else:
                        generation += 1
                        sample_generation = generation
                    samples.append(
                        _run_sample(
                            observed,
                            session,
                            sample_time=Time.seconds(position),
                            generation=sample_generation,
                            pattern=pattern,
                            sample_index=sample_index,
                        )
                    )
                close_before = _snapshot(observed)
                session.close()
                close_ms, close_calls = _delta(
                    close_before, _snapshot(observed)
                )
        except Exception as error:
            session_totals[pattern] = {
                "status": "error",
                "error_type": type(error).__name__,
                "error": str(error).replace(str(REPO_ROOT), "<repo>"),
            }
            continue
        session_totals[pattern] = {
            "status": "ok",
            "sessions_opened": 1,
            "open_ms": open_ms["open"],
            "close_ms": close_ms["close"],
            "open_calls": open_calls["open"],
            "close_calls": close_calls["close"],
            "open_captured": open_calls["open"] > 0,
            "close_captured": close_calls["close"] > 0,
            "seek_count": session.seek_count,
            "decoded_frame_count": session.decoded_frame_count,
        }

    captured = _captured_stages(samples, session_totals)
    by_pattern = {
        pattern: _summaries(
            [sample for sample in samples if sample["pattern"] == pattern],
            captured,
        )
        for pattern in patterns
    }
    report = {
        "status": "OBSERVATION",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "scope": (
            "current Windows persistent-session Preview video decode boundary"
        ),
        "not_product_acceptance": True,
        "environment": _runtime_environment(),
        "media": {
            "path": _media_label(media_path),
            "sha256": _sha256(media_path),
            "bytes": media_path.stat().st_size,
            "stream_index": args.stream_index,
            "codec": media["codec"],
            "width": media["width"],
            "height": media["height"],
            "duration": _fraction_text(duration),
            "average_rate": _fraction_text(rate),
            "time_base": _fraction_text(media["time_base"]),
        },
        "configuration": {
            "patterns": patterns,
            "samples_per_pattern": args.samples,
            "metadata_inspection_precedes_samples": True,
            "first_sample_is_only_first_measured_decode": True,
            "os_cache_cold_not_claimed": True,
            "persistent_decode_session": True,
        },
        "sessions": session_totals,
        "coverage": {
            "measured": [stage for stage in _STAGES if captured[stage]]
            + ["total", "python_boundary"],
            "not_captured": {
                stage: _NOT_CAPTURED_REASON
                for stage in _STAGES
                if not captured[stage]
            },
            "open_close_measured_once_per_session": captured["open"],
            "not_measured": [
                "queue_depth",
                "video_drop",
                "hard_rebuffer",
                "audio_underrun",
                "qt_present_interval",
                "gpu_upload",
                "physical_window_frame_pacing",
            ],
        },
        "summaries": by_pattern,
        "samples": samples,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=True, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"report={output.relative_to(REPO_ROOT).as_posix()}")
    for pattern, summary in by_pattern.items():
        total = summary["total"]
        print(
            f"{pattern}: ok={summary['successful_samples']}/"
            f"{summary['requested_samples']} total_p50_ms={total['p50_ms']} "
            f"total_p95_ms={total['p95_ms']}"
        )
    return 0 if all(sample["status"] == "ok" for sample in samples) else 1


if __name__ == "__main__":
    raise SystemExit(main())
