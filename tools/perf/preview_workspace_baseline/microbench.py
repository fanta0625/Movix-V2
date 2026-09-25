"""Isolated CPU microbenchmark of the RGB24 -> QImage -> pixmap path.

The Workspace boundary measures the *whole* ``_build_qt_frame`` call and the
panel's source-pixmap/scale steps. This microbenchmark replays only the pixel
copies on a synthetic 1920x1080 RGB24 buffer so the report can separate the
pure conversion cost from decode, scheduling and widget traffic. It performs
no playback and touches no product code.
"""

from __future__ import annotations

import os
from time import perf_counter_ns
from typing import Any

from sampling import summarize_durations_ns


def _ensure_application(*, offscreen: bool) -> Any:
    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    if app is not None:
        return app
    if offscreen:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication([])


def run_conversion_microbench(
    *,
    offscreen: bool = True,
    iterations: int = 60,
    width: int = 1920,
    height: int = 1080,
    target_width: int = 960,
    target_height: int = 540,
    device_pixel_ratio: float = 2.0,
) -> dict[str, Any]:
    """Time the RGB24 copies and Qt pixmap conversion on one synthetic frame."""

    if iterations <= 0:
        raise ValueError("iterations must be positive")
    _ensure_application(offscreen=offscreen)

    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QImage, QPixmap

    stride = width * 3
    payload = bytes(stride * height)
    physical_size = QSize(
        max(1, round(target_width * device_pixel_ratio)),
        max(1, round(target_height * device_pixel_ratio)),
    )

    stages: dict[str, list[int]] = {
        "bytes_copy": [],
        "qimage_wrap_copy": [],
        "qpixmap_from_image": [],
        "pixmap_smooth_scale": [],
    }
    held: list[Any] = []
    for _ in range(iterations):
        started = perf_counter_ns()
        raw = bytes(payload)
        stages["bytes_copy"].append(perf_counter_ns() - started)

        started = perf_counter_ns()
        image = QImage(
            raw,
            width,
            height,
            stride,
            QImage.Format.Format_RGB888,
        ).copy()
        stages["qimage_wrap_copy"].append(perf_counter_ns() - started)

        started = perf_counter_ns()
        pixmap = QPixmap.fromImage(image)
        stages["qpixmap_from_image"].append(perf_counter_ns() - started)

        started = perf_counter_ns()
        scaled = pixmap.scaled(
            physical_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        stages["pixmap_smooth_scale"].append(perf_counter_ns() - started)
        held.append(scaled)
    del held

    return {
        "iterations": iterations,
        "width": width,
        "height": height,
        "bytes_per_frame": stride * height,
        "target_physical_px": [
            physical_size.width(),
            physical_size.height(),
        ],
        "device_pixel_ratio": device_pixel_ratio,
        "offscreen": offscreen,
        "stages": {
            name: summarize_durations_ns(values)
            for name, values in sorted(stages.items())
        },
    }


__all__ = ["run_conversion_microbench"]
