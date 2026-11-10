"""Pure evidence reduction for the Preview frame-copy audit.

``tests/tools/preview_frame_copy_audit/main.py`` drives the real Workspace and
hands one drained :class:`movix.app.PreviewFrameLedgerSnapshot` per phase to
this module. Everything here is pure arithmetic over that snapshot plus the
wall time of the phase, so the reduction is unit-testable without Qt, a decoder
or a window.

What this module deliberately does **not** do: it never turns a stage into
"zero cost" because it was not recorded, it never derives a copy from a frame
size, and it never reports a single sample as a distribution.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Iterable

from movix.app import (
    PreviewFrameCopyRecord,
    PreviewFrameLedgerSnapshot,
    PreviewFrameStage,
)

STAGE_ORDER = (
    PreviewFrameStage.NATIVE_DELIVERY,
    PreviewFrameStage.OVERLAY_RASTER,
    PreviewFrameStage.QIMAGE_WRAP,
    PreviewFrameStage.QPIXMAP_CONVERSION,
    PreviewFrameStage.DISPLAY_SCALE,
    PreviewFrameStage.CANVAS_PAINT,
)

STAGE_LABELS = {
    PreviewFrameStage.NATIVE_DELIVERY: "native_payload_to_python",
    PreviewFrameStage.OVERLAY_RASTER: "overlay_raster",
    PreviewFrameStage.QIMAGE_WRAP: "qimage_wrap",
    PreviewFrameStage.QPIXMAP_CONVERSION: "qpixmap_conversion",
    PreviewFrameStage.DISPLAY_SCALE: "display_scale",
    PreviewFrameStage.CANVAS_PAINT: "canvas_paint",
}


@dataclass(frozen=True, slots=True)
class PhaseReport:
    """One measured phase of the real Preview path."""

    name: str
    window_seconds: float
    frames: int
    stages: tuple[dict[str, object], ...]
    copies_per_frame: float
    copy_bytes_per_frame: float
    copy_bytes_per_second: float
    allocations_per_second: float
    copied_ms_per_frame: float
    retained: dict[str, int]
    peak_retained_bytes: int
    events: dict[str, int]


def _stage_rows(
    snapshot: PreviewFrameLedgerSnapshot,
    *,
    frames: int,
    window_seconds: float,
) -> tuple[dict[str, object], ...]:
    totals = {total.stage: total for total in snapshot.stages}
    rows: list[dict[str, object]] = []
    for stage in STAGE_ORDER:
        total = totals.get(stage)
        if total is None:
            # An unrecorded stage is unknown, not free.
            rows.append(
                {
                    "stage": STAGE_LABELS[stage],
                    "copies": 0,
                    "bytes": 0,
                    "total_ms": 0.0,
                    "ms_per_frame": None,
                    "bytes_per_second": 0.0,
                    "measured": False,
                }
            )
            continue
        rows.append(
            {
                "stage": STAGE_LABELS[stage],
                "copies": total.copies,
                "bytes": total.byte_count,
                "total_ms": round(total.nanos / 1_000_000.0, 3),
                "ms_per_frame": (
                    round(total.nanos / 1_000_000.0 / frames, 3)
                    if frames
                    else None
                ),
                "bytes_per_second": (
                    round(total.byte_count / window_seconds, 1)
                    if window_seconds > 0
                    else 0.0
                ),
                "measured": True,
            }
        )
    return tuple(rows)


def reduce_phase(
    name: str,
    snapshot: PreviewFrameLedgerSnapshot,
    *,
    window_seconds: float,
    frames: int,
) -> PhaseReport:
    """Reduce one drained ledger window into the audit's per-phase evidence."""

    if not isinstance(snapshot, PreviewFrameLedgerSnapshot):
        raise TypeError("snapshot must be a PreviewFrameLedgerSnapshot")
    if frames < 0:
        raise ValueError("frames must not be negative")
    if window_seconds < 0:
        raise ValueError("window_seconds must not be negative")
    rows = _stage_rows(
        snapshot,
        frames=frames,
        window_seconds=window_seconds,
    )
    # Only stages that really move pixels count as copies: a QImage wrap and a
    # paint are recorded stages, but neither allocates a frame buffer, so their
    # zero bytes stay visible without inflating the copy count.
    copying = [row for row in rows if row["bytes"]]
    total_copies = sum(int(row["copies"]) for row in copying)
    total_bytes = sum(int(row["bytes"]) for row in copying)
    total_nanos = sum(
        int(round(float(row["total_ms"]) * 1_000_000.0)) for row in copying
    )
    effective_frames = frames if frames else 1
    return PhaseReport(
        name=name,
        window_seconds=round(window_seconds, 3),
        frames=frames,
        stages=rows,
        copies_per_frame=round(total_copies / effective_frames, 3),
        copy_bytes_per_frame=round(total_bytes / effective_frames, 1),
        copy_bytes_per_second=(
            round(total_bytes / window_seconds, 1)
            if window_seconds > 0
            else 0.0
        ),
        allocations_per_second=(
            round(total_copies / window_seconds, 1)
            if window_seconds > 0
            else 0.0
        ),
        copied_ms_per_frame=round(
            total_nanos / 1_000_000.0 / effective_frames, 3
        ),
        retained=dict(snapshot.retained),
        peak_retained_bytes=snapshot.peak_retained_bytes,
        events=dict(snapshot.events),
    )


def copied_frames(
    snapshot: PreviewFrameLedgerSnapshot,
) -> tuple[PreviewFrameCopyRecord, ...]:
    """The recorded copies of one window, in record order."""

    return tuple(
        record
        for record in snapshot.records
        if isinstance(record, PreviewFrameCopyRecord)
    )


def buffer_tokens(
    snapshot: PreviewFrameLedgerSnapshot,
) -> tuple[int, ...]:
    """Distinct pixel buffers the window delivered, in first-seen order."""

    seen: list[int] = []
    for record in copied_frames(snapshot):
        if record.stage is not PreviewFrameStage.NATIVE_DELIVERY:
            continue
        if record.buffer_token not in seen:
            seen.append(record.buffer_token)
    return tuple(seen)


def intervals_ms(times: Iterable[float]) -> dict[str, float] | None:
    """Accepted-frame intervals from monotonic accept timestamps."""

    ordered = sorted(times)
    if len(ordered) < 2:
        return None
    gaps = [
        (later - earlier) * 1_000.0
        for earlier, later in zip(ordered, ordered[1:])
    ]
    gaps.sort()
    return {
        "count": float(len(gaps)),
        "p50_ms": round(median(gaps), 3),
        "p95_ms": round(gaps[max(0, int(len(gaps) * 0.95) - 1)], 3),
        "max_ms": round(gaps[-1], 3),
    }


def fractions_of_copy_budget(report: PhaseReport) -> dict[str, float]:
    """Share of each stage in the phase's *copied* time, never of the frame."""

    total = sum(
        float(row["total_ms"]) for row in report.stages if row["bytes"]
    )
    if total <= 0:
        return {}
    return {
        str(row["stage"]): round(float(row["total_ms"]) / total, 4)
        for row in report.stages
        if row["bytes"]
    }
