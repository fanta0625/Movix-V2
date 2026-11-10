"""Frame ownership and memory copying of the real Program Preview path.

These tests drive the formal Workspace composition with the real Qt bridge, the
real Rust executor and a real media fixture, and then ask the frame-ownership
ledger what really happened: which stage copied pixels, where a buffer was only
wrapped, how many bytes the product still retains after acceptance, and what a
close or a window change releases.

The zero-copy claim is never assumed. A delivered ``QImage`` is proved to read
the native delivery buffer in place by mutating that buffer and observing the
image pixels change; a reintroduced copy (``QImage.copy()``, a ``bytes()``
intermediate or a second pixmap) makes these tests fail.
"""

from __future__ import annotations

import gc
import importlib
import inspect
import pkgutil
from pathlib import Path
import shutil

import pytest

from movix.app import (
    PreviewFrameCopyRecord,
    PreviewFrameEvent,
    PreviewFrameLifecycleRecord,
    PreviewFrameStage,
    enable_preview_frame_ledger,
    preview_frame_ledger,
)

from tests.ui.support.semantic import WorkspaceDriver


_PYSIDE6 = importlib.util.find_spec("PySide6") is not None
_NATIVE = importlib.util.find_spec("movix._native") is not None
pytestmark = pytest.mark.skipif(
    not (_PYSIDE6 and _NATIVE),
    reason="PySide6 and the native Preview executor are required",
)

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@pytest.fixture
def ledger():
    enabled = enable_preview_frame_ledger()
    enabled.reset()
    try:
        yield enabled
    finally:
        preview_frame_ledger().disable()


@pytest.fixture
def preview(qt_application, tmp_path):
    from movix.ui.qt import WorkspaceWindow

    for name in ("preview_25fps.mp4", "preview_project.movix.json"):
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    project_file = tmp_path / "preview_project.movix.json"
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    driver.process_events()
    window.open_project(project_file)
    driver.process_events()
    monitor = driver.preview()
    driver.wait_for(
        lambda: monitor.root.play_enabled and monitor.has_preview_image(),
        description="initial accepted Program frame",
        timeout_ms=15_000,
    )
    try:
        yield window, driver, monitor
    finally:
        from tests.ui.support import close_workspace_preview_runtimes

        close_workspace_preview_runtimes(window)
        window.close()
        driver.process_events()


def _copies(ledger, stage: PreviewFrameStage) -> list[PreviewFrameCopyRecord]:
    return [
        record
        for record in ledger.snapshot(reset=False).records
        if isinstance(record, PreviewFrameCopyRecord) and record.stage is stage
    ]


def _lifecycle(ledger, event: PreviewFrameEvent) -> list[object]:
    return [
        record
        for record in ledger.snapshot(reset=False).records
        if isinstance(record, PreviewFrameLifecycleRecord)
        and record.event is event
    ]


def _retained(ledger) -> dict[str, int]:
    return dict(ledger.snapshot(reset=False).retained)


def _rgb(image, x: int, y: int) -> tuple[int, int, int]:
    color = image.pixelColor(x, y)
    return (color.red(), color.green(), color.blue())


def test_the_real_preview_path_records_nothing_while_the_ledger_is_off(
    preview,
) -> None:
    _window, driver, monitor = preview
    ledger = preview_frame_ledger()

    driver.process_events()
    monitor.root._render_preview_image()
    monitor.root.repaint()
    driver.process_events()

    assert ledger.enabled is False
    assert monitor.root.qt_av_frame is not None
    assert ledger.snapshot(reset=False).records == ()


def test_the_accepted_qimage_wraps_the_delivered_buffer_in_place(
    ledger,
    preview,
) -> None:
    _window, _driver, monitor = preview
    frame = monitor.root.qt_av_frame
    assert frame is not None and frame.raster is not None

    deliveries = _copies(ledger, PreviewFrameStage.NATIVE_DELIVERY)
    wraps = _copies(ledger, PreviewFrameStage.QIMAGE_WRAP)
    assert deliveries and wraps
    delivery = deliveries[-1]
    wrap = wraps[-1]
    # The native payload was copied once into the Python delivery buffer ...
    assert delivery.byte_count == len(frame.raster)
    assert delivery.identity.decode_source_kind in {"original", "proxy"}
    assert delivery.identity.raster_width == frame.image.width()
    assert delivery.identity.raster_height == frame.image.height()
    # ... and the QImage reads that same buffer: a zero-byte stage that names
    # the very buffer and Qt storage the accepted frame holds.
    assert wrap.byte_count == 0
    assert wrap.buffer_token == delivery.buffer_token
    assert wrap.storage_key == int(frame.image.cacheKey())

    # Proof rather than assumption: writing into the delivery buffer changes
    # the pixels the accepted image reads.
    before = _rgb(frame.image, 0, 0)
    frame.raster[0:3] = bytes((before[0] ^ 0xFF, before[1], before[2]))
    after = _rgb(frame.image, 0, 0)
    assert after[0] == before[0] ^ 0xFF
    frame.raster[0:3] = bytes(before)
    assert _rgb(frame.image, 0, 0) == before


def test_the_accepted_pixels_stay_valid_after_the_panel_drops_the_frame(
    ledger,
    preview,
) -> None:
    _window, _driver, monitor = preview
    frame = monitor.root.qt_av_frame
    assert frame is not None
    image = frame.image
    raster = frame.raster
    pixel = _rgb(image, 1, 1)

    del frame
    monitor.root._qt_av_frame = None
    gc.collect()

    # The image keeps the buffer that owns its pixels alive; the accepted
    # picture the scopes owner may still show therefore never reads freed or
    # recycled memory.
    assert _rgb(image, 1, 1) == pixel
    raster[0:3] = bytes((pixel[0] ^ 0x7F, pixel[1], pixel[2]))
    assert _rgb(image, 0, 0)[0] == pixel[0] ^ 0x7F


def test_the_product_never_writes_into_the_delivered_buffer(
    ledger,
    preview,
) -> None:
    _window, driver, monitor = preview
    frame = monitor.root.qt_av_frame
    assert frame is not None
    before = bytes(frame.raster)

    driver.process_events()
    monitor.root._render_preview_image()
    driver.process_events()

    assert bytes(frame.raster) == before


def test_every_monitor_stage_of_one_frame_is_measured(
    ledger,
    preview,
) -> None:
    _window, driver, monitor = preview
    driver.process_events()
    monitor.root._render_preview_image()
    monitor.root.repaint()
    driver.process_events()
    frame = monitor.root.qt_av_frame
    assert frame is not None

    conversions = _copies(ledger, PreviewFrameStage.QPIXMAP_CONVERSION)
    scales = _copies(ledger, PreviewFrameStage.DISPLAY_SCALE)
    paints = _copies(ledger, PreviewFrameStage.CANVAS_PAINT)
    assert conversions and scales and paints
    # The QPixmap conversion allocates a platform pixmap of the whole delivered
    # raster; that is a real full-frame conversion, not a wrap.
    assert conversions[-1].byte_count == frame.image.sizeInBytes()
    assert conversions[-1].byte_count > 0
    # The monitor scale allocates the canvas physical raster it then blits.
    assert scales[-1].byte_count > 0
    assert scales[-1].storage_key != conversions[-1].storage_key
    # The paint itself allocates nothing the ledger can name; only its time is
    # evidence.
    assert paints[-1].byte_count == 0
    assert paints[-1].nanos >= 0

    retained = _retained(ledger)
    assert retained["panel_source_pixmap"] > 0
    assert retained["panel_scaled_pixmap"] == scales[-1].byte_count


def test_two_deliveries_of_the_same_program_time_never_share_a_buffer(
    ledger,
    preview,
) -> None:
    _window, driver, monitor = preview
    first = monitor.root.qt_av_frame
    assert first is not None
    position = first.request.timeline_time

    monitor.select_preview_quality("half")
    driver.wait_for(
        lambda: monitor.displayed_frame_size() == (960, 540),
        description="half-tier accepted frame",
        timeout_ms=15_000,
    )
    second = monitor.root.qt_av_frame
    assert second is not None

    deliveries = {
        record.buffer_token: record
        for record in _copies(ledger, PreviewFrameStage.NATIVE_DELIVERY)
    }
    assert len(deliveries) >= 2
    first_pixels = _rgb(second.image, 0, 0)
    assert first.raster is not second.raster
    assert first.image.cacheKey() != second.image.cacheKey()
    assert second.request.timeline_time == position
    # Writing into the older delivery buffer cannot reach the newer picture.
    first.raster[0:3] = bytes((0x11, 0x22, 0x33))
    assert _rgb(second.image, 0, 0) == first_pixels


def test_a_tier_and_a_window_change_keep_the_picture_and_the_geometry(
    ledger,
    preview,
) -> None:
    window, driver, monitor = preview
    canvas_before = monitor.root._preview_label.canvas_rect()

    for choice, expected in (
        ("half", (960, 540)),
        ("quarter", (480, 270)),
    ):
        monitor.select_preview_quality(choice)
        driver.wait_for(
            lambda expected=expected: (
                monitor.displayed_frame_size() == expected
            ),
            description=f"{choice} accepted frame",
            timeout_ms=15_000,
        )
        assert monitor.root._preview_label.canvas_rect() == canvas_before

    # A window change only changes the sampling target: the accepted picture,
    # its pixels and its raster tier stay the same frame.
    frame = monitor.root.qt_av_frame
    assert frame is not None
    pixels = bytes(frame.raster)

    window.resize(2_400, 1_350)
    driver.process_events()
    driver.wait_for(
        lambda: monitor.root._preview_label.canvas_rect() != canvas_before,
        description="grown canvas geometry",
        timeout_ms=5_000,
    )
    grown_rect = monitor.root._preview_label.canvas_rect()
    assert grown_rect.width() > canvas_before.width()
    assert monitor.root.qt_av_frame is frame
    assert bytes(frame.raster) == pixels

    window.showMaximized()
    driver.process_events()
    driver.wait_for(
        lambda: not monitor.root._preview_label.canvas_rect().isEmpty(),
        description="maximized canvas geometry",
        timeout_ms=5_000,
    )
    assert monitor.root.qt_av_frame is frame
    assert bytes(frame.raster) == pixels

    window.showNormal()
    window.resize(1_920, 1_080)
    driver.process_events()
    driver.wait_for(
        lambda: monitor.root._preview_label.canvas_rect() == canvas_before,
        description="restored canvas geometry",
        timeout_ms=5_000,
    )
    assert monitor.root.qt_av_frame is frame
    assert bytes(frame.raster) == pixels

    scales = [
        record
        for record in _copies(ledger, PreviewFrameStage.DISPLAY_SCALE)
        if record.identity.raster_scale == frame.frame.raster_scale
    ]
    # Every resize re-sampled the same accepted picture: one frame identity,
    # several monitor storages, and no new native payload for the same frame.
    assert {record.identity.key for record in scales} == {
        (
            frame.frame.generation,
            frame.frame.clip_id,
            frame.frame.presentation_time.to_fraction(),
            frame.frame.raster_scale,
        )
    }
    assert len({record.storage_key for record in scales}) >= 2


def test_closing_the_tab_releases_every_retained_buffer(
    ledger,
    preview,
) -> None:
    window, driver, monitor = preview
    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    coordinator = runtime.preview_runtime.coordinator
    assert coordinator._video_frames

    runtime.preview_runtime.close()
    driver.process_events()

    assert coordinator._video_frames == []
    released = _lifecycle(ledger, PreviewFrameEvent.RELEASED)
    assert any(record.reason == "close" for record in released)
    retained = _retained(ledger)
    assert retained.get("panel_source_pixmap", 0) == 0
    assert retained.get("panel_scaled_pixmap", 0) == 0
    assert monitor.root.qt_av_frame is None


def test_export_never_reads_the_preview_frame_ledger() -> None:
    import movix.export as export_package

    offenders = []
    for module_info in pkgutil.walk_packages(
        export_package.__path__,
        prefix="movix.export.",
    ):
        module = importlib.import_module(module_info.name)
        source = inspect.getsource(module)
        if "preview_frame_ledger" in source or "QtAVPreviewFrame" in source:
            offenders.append(module_info.name)
    assert offenders == []
