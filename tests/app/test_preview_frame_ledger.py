"""Contract of the bounded Preview frame-ownership ledger.

The ledger is a diagnostic owner, so these tests pin exactly what it may do: be
completely inert while disabled, stay bounded while enabled, count copies per
stage instead of guessing, join one delivered frame across the decode worker
and the GUI thread without using ``id`` or a memory address, and drain per
window.
"""

from __future__ import annotations

from fractions import Fraction
from threading import Thread

import pytest

from movix.app import (
    PreviewFrameCopyRecord,
    PreviewFrameEvent,
    PreviewFrameIdentity,
    PreviewFrameLedger,
    PreviewFrameLifecycleRecord,
    PreviewFrameStage,
    enable_preview_frame_ledger,
    preview_frame_ledger,
)


def _identity(
    *,
    generation: int = 3,
    clip_id: str = "clip-a",
    seconds: Fraction = Fraction(1, 25),
    scale: Fraction = Fraction(1),
    raster: tuple[int, int] = (1920, 1080),
    serial: int = 0,
    decode_source_kind: str = "",
) -> PreviewFrameIdentity:
    return PreviewFrameIdentity(
        generation=generation,
        clip_id=clip_id,
        presentation_seconds=seconds,
        raster_scale=scale,
        raster_width=raster[0],
        raster_height=raster[1],
        serial=serial,
        decode_source_kind=decode_source_kind,
    )


def test_the_ledger_is_disabled_by_default_and_records_nothing() -> None:
    ledger = PreviewFrameLedger()

    assert ledger.enabled is False
    assert ledger.start() is None
    assert ledger.elapsed(None) == 0
    assert (
        ledger.record_copy(
            stage=PreviewFrameStage.NATIVE_DELIVERY,
            identity=_identity(),
            byte_count=6_220_800,
            nanos=700_000,
        )
        == 0
    )
    ledger.record_frame(
        event=PreviewFrameEvent.ACCEPTED,
        identity=_identity(),
        retained_bytes=6_220_800,
    )
    ledger.record_retention("panel_source_pixmap", 6_220_800)

    snapshot = ledger.snapshot()
    assert snapshot.enabled is False
    assert snapshot.stages == ()
    assert snapshot.events == ()
    assert snapshot.retained == ()
    assert snapshot.records == ()
    assert snapshot.peak_retained_bytes == 0
    assert ledger.frame_bytes(_identity()) == 0


def test_enabling_starts_a_window_and_disabling_drops_every_record() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable(now=10.0)
    ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=_identity(),
        byte_count=100,
        nanos=7,
    )

    snapshot = ledger.snapshot(now=10.5)
    assert snapshot.enabled is True
    assert snapshot.window_seconds == 0.5
    assert snapshot.records and len(snapshot.records) == 1

    ledger.disable()
    assert ledger.enabled is False
    assert ledger.snapshot(reset=False).records == ()
    assert ledger.snapshot(reset=False).stages == ()


def test_a_snapshot_drains_the_window_so_runs_do_not_accumulate() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    for _ in range(3):
        ledger.record_copy(
            stage=PreviewFrameStage.QPIXMAP_CONVERSION,
            identity=_identity(),
            byte_count=8_294_400,
        )

    first = ledger.snapshot()
    second = ledger.snapshot()

    assert len(first.records) == 3
    assert first.stages[0].copies == 3
    assert second.records == ()
    assert second.stages == ()
    assert ledger.enabled is True


def test_stage_totals_count_copies_bytes_and_nanos_per_stage() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=_identity(),
        byte_count=6_220_800,
        nanos=700_000,
    )
    ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=_identity(generation=4),
        byte_count=1_555_200,
        nanos=90_000,
    )
    ledger.record_copy(
        stage=PreviewFrameStage.QIMAGE_WRAP,
        identity=_identity(generation=4),
        byte_count=0,
    )

    totals = {
        total.stage: total for total in ledger.snapshot().stages
    }

    delivery = totals[PreviewFrameStage.NATIVE_DELIVERY]
    assert delivery.copies == 2
    assert delivery.byte_count == 7_776_000
    assert delivery.nanos == 790_000
    wrap = totals[PreviewFrameStage.QIMAGE_WRAP]
    assert wrap.copies == 1
    assert wrap.byte_count == 0


def test_a_zero_byte_stage_is_how_a_shared_buffer_becomes_visible() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    token = ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=_identity(),
        byte_count=6_220_800,
    )
    wrapped = ledger.record_copy(
        stage=PreviewFrameStage.QIMAGE_WRAP,
        identity=_identity(),
        byte_count=0,
        buffer_token=token,
        storage_key=42,
    )

    assert token > 0
    assert wrapped == token
    records = ledger.snapshot(reset=False).records
    delivery_record = records[0]
    wrap_record = records[1]
    assert isinstance(delivery_record, PreviewFrameCopyRecord)
    assert isinstance(wrap_record, PreviewFrameCopyRecord)
    assert delivery_record.buffer_token == wrap_record.buffer_token
    assert wrap_record.byte_count == 0
    assert wrap_record.storage_key == 42


def test_a_frame_joins_across_sites_with_another_raster_and_serial() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    bridge_identity = _identity(
        raster=(1920, 1080),
        serial=17,
        decode_source_kind="proxy",
    )
    app_identity = _identity(raster=(1, 1))

    ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=bridge_identity,
        byte_count=6_220_800,
    )

    assert ledger.frame_bytes(app_identity) == 6_220_800
    assert ledger.retained_bytes((app_identity,)) == 6_220_800


def test_frames_of_another_generation_time_or_tier_never_join() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    ledger.record_copy(
        stage=PreviewFrameStage.NATIVE_DELIVERY,
        identity=_identity(),
        byte_count=6_220_800,
    )

    for other in (
        _identity(generation=4),
        _identity(seconds=Fraction(2, 25)),
        _identity(scale=Fraction(1, 2)),
        _identity(clip_id="clip-b"),
    ):
        assert ledger.frame_bytes(other) == 0


def test_retention_reports_the_current_bytes_per_owner_and_its_peak() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    ledger.record_frame(
        event=PreviewFrameEvent.ACCEPTED,
        identity=_identity(),
        retained_frames=2,
        retained_bytes=12_441_600,
    )
    ledger.record_retention("panel_source_pixmap", 8_294_400)
    ledger.record_retention("panel_scaled_pixmap", 3_686_400)
    ledger.record_retention("panel_source_pixmap", 0)

    snapshot = ledger.snapshot(reset=False)

    assert dict(snapshot.retained) == {
        "panel_scaled_pixmap": 3_686_400,
        "panel_source_pixmap": 0,
    }
    assert snapshot.peak_retained_bytes == 12_441_600
    assert dict(snapshot.events) == {"accepted": 1}


def test_recent_records_and_frame_sizes_stay_bounded() -> None:
    ledger = PreviewFrameLedger(max_records=4, max_frame_bytes=3)
    ledger.enable()
    for generation in range(10):
        identity = _identity(generation=generation)
        ledger.record_copy(
            stage=PreviewFrameStage.NATIVE_DELIVERY,
            identity=identity,
            byte_count=1_000 + generation,
        )

    # Only the three most recent frame sizes are still joinable.
    assert ledger.frame_bytes(_identity(generation=9)) == 1_009
    assert ledger.frame_bytes(_identity(generation=6)) == 0
    snapshot = ledger.snapshot()

    assert len(snapshot.records) == 4
    assert snapshot.stages[0].copies == 10


def test_two_threads_recording_the_same_frame_count_every_copy_once() -> None:
    ledger = PreviewFrameLedger(max_records=2_000)
    ledger.enable()

    def record(batch: int) -> None:
        for index in range(200):
            ledger.record_copy(
                stage=PreviewFrameStage.NATIVE_DELIVERY,
                identity=_identity(
                    generation=batch,
                    seconds=Fraction(index, 25),
                ),
                byte_count=10,
                nanos=1,
            )

    threads = [Thread(target=record, args=(batch,)) for batch in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    total = ledger.snapshot().stages[0]
    assert total.copies == 400
    assert total.byte_count == 4_000
    assert total.nanos == 400


def test_recording_rejects_values_it_could_not_report_honestly() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()

    with pytest.raises(TypeError):
        ledger.record_copy(
            stage="native_delivery",  # type: ignore[arg-type]
            identity=_identity(),
            byte_count=1,
        )
    with pytest.raises(TypeError):
        ledger.record_frame(
            event="accepted",  # type: ignore[arg-type]
            identity=_identity(),
        )
    with pytest.raises(ValueError):
        ledger.record_retention("", 1)
    with pytest.raises(ValueError):
        ledger.record_retention("owner", -1)
    with pytest.raises(ValueError):
        PreviewFrameLedger(max_records=0)
    with pytest.raises(ValueError):
        _identity(raster=(0, 1080))


def test_the_application_ledger_is_the_one_product_sites_record_into() -> None:
    ledger = enable_preview_frame_ledger()

    assert ledger is preview_frame_ledger()
    try:
        ledger.record_copy(
            stage=PreviewFrameStage.CANVAS_PAINT,
            identity=_identity(),
            byte_count=0,
            nanos=500_000,
        )
        assert ledger.snapshot().stages[0].nanos == 500_000
    finally:
        ledger.disable()
    assert preview_frame_ledger().enabled is False


def test_a_lifecycle_record_carries_the_frame_and_the_retained_bytes() -> None:
    ledger = PreviewFrameLedger()
    ledger.enable()
    ledger.record_frame(
        event=PreviewFrameEvent.DROPPED,
        identity=_identity(),
        reason="generation",
        retained_frames=1,
        retained_bytes=6_220_800,
        nanos=4_000_000,
    )

    (record,) = ledger.snapshot().records

    assert isinstance(record, PreviewFrameLifecycleRecord)
    assert record.event is PreviewFrameEvent.DROPPED
    assert record.reason == "generation"
    assert record.retained_frames == 1
    assert record.retained_bytes == 6_220_800
    assert record.nanos == 4_000_000
