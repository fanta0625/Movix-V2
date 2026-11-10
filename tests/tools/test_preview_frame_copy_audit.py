"""Evidence reduction of the Preview frame-copy audit.

These tests exercise the tool's pure arithmetic over a drained
``PreviewFrameLedgerSnapshot``. They never open a window and never touch
production behaviour: the point is that an unrecorded stage can never be
reported as free, that the copy totals are the sum of the real copy stages, and
that a single sample is never presented as a distribution.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path
import sys

import pytest

_TOOL_ROOT = (
    Path(__file__).resolve().parents[2]
    / "tests"
    / "tools"
    / "preview_frame_copy_audit"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


evidence = _load_module(
    "_preview_frame_copy_audit_evidence",
    _TOOL_ROOT / "evidence.py",
)

from movix.app import (  # noqa: E402
    PreviewFrameCopyRecord,
    PreviewFrameEvent,
    PreviewFrameIdentity,
    PreviewFrameLedger,
    PreviewFrameLifecycleRecord,
    PreviewFrameStage,
)


def _identity(generation: int = 1) -> PreviewFrameIdentity:
    return PreviewFrameIdentity(
        generation=generation,
        clip_id="clip-a",
        presentation_seconds=Fraction(1, 30),
        raster_scale=Fraction(1),
        raster_width=1_920,
        raster_height=1_080,
        serial=1,
        decode_source_kind="original",
    )


def _ledger_with_one_frame(
    *,
    delivery_bytes: int = 6_220_800,
    conversion_bytes: int = 6_220_800,
    scale_bytes: int = 3_686_400,
) -> PreviewFrameLedger:
    ledger = PreviewFrameLedger()
    ledger.enable()
    ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=_identity(),
        byte_count=delivery_bytes,
        nanos=700_000,
    )
    ledger.record_copy(
        stage=PreviewFrameStage.QIMAGE_WRAP,
        identity=_identity(),
        byte_count=0,
        buffer_token=1,
    )
    ledger.record_copy(
        stage=PreviewFrameStage.QPIXMAP_CONVERSION,
        identity=_identity(),
        byte_count=conversion_bytes,
        nanos=600_000,
    )
    ledger.record_copy(
        stage=PreviewFrameStage.DISPLAY_SCALE,
        identity=_identity(),
        byte_count=scale_bytes,
        nanos=300_000,
    )
    ledger.record_copy(
        stage=PreviewFrameStage.CANVAS_PAINT,
        identity=_identity(),
        byte_count=0,
        nanos=200_000,
    )
    ledger.record_frame(
        event=PreviewFrameEvent.ACCEPTED,
        identity=_identity(),
        retained_frames=1,
        retained_bytes=delivery_bytes,
    )
    ledger.record_retention("panel_source_pixmap", conversion_bytes)
    return ledger


def test_a_measured_frame_reports_three_copying_stages() -> None:
    snapshot = _ledger_with_one_frame().snapshot()
    report = evidence.reduce_phase(
        "one frame",
        snapshot,
        window_seconds=0.5,
        frames=1,
    )

    rows = {row["stage"]: row for row in report.stages}
    assert rows["native_payload_to_python"]["bytes"] == 6_220_800
    assert rows["qimage_wrap"]["bytes"] == 0
    assert rows["qimage_wrap"]["measured"] is True
    assert rows["display_scale"]["ms_per_frame"] == 0.3

    assert report.copies_per_frame == 3
    assert report.copy_bytes_per_frame == 6_220_800 + 6_220_800 + 3_686_400
    assert report.copy_bytes_per_second == pytest.approx(
        (6_220_800 + 6_220_800 + 3_686_400) / 0.5
    )
    assert report.allocations_per_second == pytest.approx(6.0)
    assert report.copied_ms_per_frame == pytest.approx(1.6)
    assert report.retained == {"panel_source_pixmap": 6_220_800}
    assert report.peak_retained_bytes == 6_220_800
    assert report.events == {"accepted": 1}


def test_an_unrecorded_stage_is_unknown_and_never_free_evidence() -> None:
    snapshot = _ledger_with_one_frame().snapshot()
    report = evidence.reduce_phase(
        "one frame",
        snapshot,
        window_seconds=1.0,
        frames=1,
    )

    rows = {row["stage"]: row for row in report.stages}
    overlay = rows["overlay_raster"]
    assert overlay["measured"] is False
    assert overlay["ms_per_frame"] is None
    assert overlay["copies"] == 0


def test_zero_byte_stages_never_count_as_copies() -> None:
    snapshot = _ledger_with_one_frame().snapshot()
    report = evidence.reduce_phase(
        "one frame",
        snapshot,
        window_seconds=1.0,
        frames=1,
    )

    shares = evidence.fractions_of_copy_budget(report)
    assert set(shares) == {
        "native_payload_to_python",
        "qpixmap_conversion",
        "display_scale",
    }
    assert sum(shares.values()) == pytest.approx(1.0)


def test_a_window_without_frames_reports_zero_instead_of_dividing() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    snapshot = ledger.snapshot()

    report = evidence.reduce_phase(
        "idle",
        snapshot,
        window_seconds=0.0,
        frames=0,
    )

    assert report.copies_per_frame == 0
    assert report.copy_bytes_per_second == 0
    assert report.allocations_per_second == 0
    assert report.copied_ms_per_frame == 0
    assert evidence.fractions_of_copy_budget(report) == {}


def test_distinct_buffers_counts_deliveries_not_records() -> None:
    ledger = _ledger_with_one_frame()
    ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=_identity(generation=2),
        byte_count=6_220_800,
    )

    tokens = evidence.buffer_tokens(ledger.snapshot(reset=False))

    assert len(tokens) == 2
    assert len(set(tokens)) == 2


def test_one_sample_is_not_reported_as_a_distribution() -> None:
    assert evidence.intervals_ms([]) is None
    assert evidence.intervals_ms([1.0]) is None

    summary = evidence.intervals_ms([1.0, 1.02, 1.06, 1.12])

    assert summary is not None
    assert summary["count"] == 3
    assert summary["p50_ms"] == pytest.approx(40.0, abs=0.6)
    assert summary["max_ms"] == pytest.approx(60.0, abs=0.6)


def test_copy_records_and_lifecycle_records_keep_their_own_kind() -> None:
    snapshot = _ledger_with_one_frame().snapshot()
    copies = evidence.copied_frames(snapshot)

    assert copies
    assert all(isinstance(record, PreviewFrameCopyRecord) for record in copies)
    assert not any(
        isinstance(record, PreviewFrameLifecycleRecord) for record in copies
    )
