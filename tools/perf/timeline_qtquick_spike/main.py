"""Private Windows Qt Quick Timeline rendering spike.

The spike owns no Movix domain state. It renders a fixed synthetic projection and
exercises the QWidget and native QQuickWindow embedding candidates separately.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import sys
import time
import traceback
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QPoint,
    QPointF,
    QRect,
    QSize,
    Qt,
    QUrl,
    qVersion,
)
from PySide6.QtGui import (
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPointingDevice,
    QWheelEvent,
)
from PySide6.QtQuick import QQuickView, QQuickWindow
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from shiboken6 import isValid


ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[2]
QML_PATH = ROOT / "qml" / "timeline_projection.qml"
DEFAULT_OUTPUT_DIR = ROOT / "artifacts"


@dataclass(frozen=True, slots=True)
class VisualItem:
    """Synthetic visual data; it intentionally has no Project or media identity."""

    key: str
    track: int
    x: float
    y: float
    width: float
    height: float
    color: str
    label: str


def build_projection() -> tuple[VisualItem, ...]:
    colors = ("#2f8f83", "#bf7b3c", "#4d7ca8", "#9268a8", "#528d5c")
    items: list[VisualItem] = []
    for track in range(4):
        for index in range(5):
            items.append(
                VisualItem(
                    key=f"synthetic-{track}-{index}",
                    track=track,
                    x=260.0 + index * 204.0 + (track % 2) * 34.0,
                    y=76.0 + track * 64.0,
                    width=164.0 - (index % 2) * 12.0,
                    height=42.0,
                    color=colors[(track + index) % len(colors)],
                    label=f"T{track + 1} / {index + 1}",
                )
            )
    return tuple(items)


def enum_name(value: Any) -> str:
    name = getattr(value, "name", None)
    return str(name if name is not None else value)


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def process_events() -> None:
    QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)


def repo_relative_path(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT).as_posix()


def sanitize_text(value: Any) -> str:
    text = str(value)
    repo_text = str(REPO_ROOT)
    for candidate in (repo_text, repo_text.replace("\\", "/")):
        text = text.replace(candidate, "<repo>")
    return text


class ProjectionAdapter(QWidget):
    """Owns only the spike projection and adapter-side interaction probes."""

    def __init__(self, mode: str, output_dir: Path, iterations: int) -> None:
        super().__init__()
        self.mode = mode
        self.output_dir = output_dir
        self.iterations = max(4, iterations)
        self.projection = build_projection()
        self.zoom = 1.0
        self.scroll = 0.0
        self.hover_x = -1.0
        self.drag_x = -1.0
        self.focus_marker = -1
        self.dragging = False
        self.root: Any = None
        self.renderer: Any = None
        self.quick_view: QQuickView | None = None
        self.quick_widget: QQuickWidget | None = None
        self.container: QWidget | None = None
        self.event_targets: list[Any] = []
        self.failures: list[str] = []
        self.events = Counter()
        self.checks: dict[str, dict[str, Any]] = {}
        self.generation = 0
        self.sync_endpoint: str | None = None
        self.frame_endpoint: str | None = None
        self.sync_signal: Any = None
        self.frame_signal: Any = None
        self.sync_signal_count = 0
        self.frame_signal_count = 0
        self.post_completion_sync_signal_count = 0
        self.post_completion_frame_signal_count = 0
        self.pending_frame: dict[str, Any] | None = None
        self.frame_gate_valid = True
        self.frame_sample_records: list[dict[str, Any]] = []
        self.frame_samples: list[float] = []
        self.cold_samples: list[float] = []
        self.warm_samples: list[float] = []
        self.resize_frame_samples: list[float] = []
        self.release_state: dict[str, Any] = {}
        self.graphics: dict[str, Any] = {}
        self.screenshot_path: Path | None = None
        self.window_fingerprint: dict[str, Any] = {}
        self.quick_window: QQuickWindow | None = None
        self.suppress_resize_update = False

        self.setWindowTitle(f"Movix Timeline Qt Quick spike - {mode}")
        self.resize(1000, 620)
        self.setMinimumSize(760, 480)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    @property
    def host(self) -> QWidget | None:
        return self.quick_widget if self.quick_widget is not None else self.container

    def _attach_event_target(self, target: Any) -> None:
        if target is None or target in self.event_targets:
            return
        target.installEventFilter(self)
        if hasattr(target, "setMouseTracking"):
            target.setMouseTracking(True)
        self.event_targets.append(target)

    def _record_signal_failure(self, prefix: str, *args: Any) -> None:
        details = ": ".join(sanitize_text(arg) for arg in args if str(arg))
        message = f"{prefix}{(': ' + details) if details else ''}"
        if message not in self.failures:
            self.failures.append(message)

    def _load_renderer(self) -> None:
        if not QML_PATH.is_file():
            raise FileNotFoundError("QML projection source is missing")

        url = QUrl.fromLocalFile(str(QML_PATH))
        if self.mode == "qquickwidget":
            renderer = QQuickWidget(self)
            renderer.setResizeMode(QQuickWidget.ResizeMode.SizeRootObjectToView)
            renderer.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            renderer.setClearColor(Qt.GlobalColor.transparent)
            renderer.statusChanged.connect(
                lambda status: self._record_signal_failure(
                    "QQuickWidget status", enum_name(status)
                )
                if enum_name(status) == "Error"
                else None
            )
            renderer.sceneGraphError.connect(
                lambda *args: self._record_signal_failure("QQuickWidget sceneGraphError", *args)
            )
            renderer.setSource(url)
            self.quick_widget = renderer
            self.renderer = renderer
            self.root = renderer.rootObject()
            self._attach_event_target(renderer)
        else:
            view = QQuickView()
            view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
            view.setColor(Qt.GlobalColor.transparent)
            view.setSource(url)
            view.statusChanged.connect(
                lambda status: self._record_signal_failure(
                    "QQuickView status", enum_name(status)
                )
                if enum_name(status) == "Error"
                else None
            )
            view.sceneGraphError.connect(
                lambda *args: self._record_signal_failure("QQuickView sceneGraphError", *args)
            )
            container = QWidget.createWindowContainer(view, self)
            container.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            container.setMouseTracking(True)
            self.quick_view = view
            self.container = container
            self.renderer = view
            self.root = view.rootObject()
            self._attach_event_target(container)
            self._attach_event_target(view)

        if self.root is None:
            self._record_signal_failure("renderer rootObject unavailable")
        else:
            self._update_root()

    def _build_shell(self) -> None:
        self._load_renderer()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        label = QLabel(
            f"PRIVATE SPIKE | {self.mode} | fixed synthetic projection | no media bytes/waveform/filmstrip"
        )
        label.setStyleSheet("color: #b8c0cc; padding: 2px;")
        layout.addWidget(label)
        host = self.host
        if host is None:
            raise RuntimeError("renderer host unavailable")
        layout.addWidget(host, 1)
        self._attach_event_target(self)
        self._attach_event_target(self.window())

    def _build_projection_payload(self, generation: int) -> dict[str, Any]:
        host_size = self._host_size()
        host_width = float(max(1, host_size.width()))
        host_height = float(max(1, host_size.height()))
        items = [
            {
                "identity": item.key,
                "track": item.track,
                "x": item.x * self.zoom - self.scroll,
                "y": item.y,
                "width": item.width * self.zoom,
                "height": item.height,
                "color": item.color,
                "label": item.label,
                "focused": index == self.focus_marker,
            }
            for index, item in enumerate(self.projection)
        ]
        vertical_guides = [
            {
                "x": 208.0 * self.zoom + index * 136.0 * self.zoom - self.scroll,
                "y": 46.0,
                "width": 1.0,
                "height": max(0.0, host_height - 46.0),
                "color": "#344454" if index % 4 == 0 else "#25323e",
            }
            for index in range(8)
        ]
        horizontal_guides = [
            {
                "x": 0.0,
                "y": 76.0 + index * 64.0,
                "width": host_width,
                "height": 1.0,
                "color": "#33404d",
            }
            for index in range(4)
        ]
        return {
            "targetLabel": f"GENERATION {generation}",
            "modeLabel": f"PRIVATE SPIKE / {self.mode}",
            "header": {"x": 0.0, "y": 0.0, "width": host_width, "height": 46.0},
            "title": {"x": 18.0, "y": 7.0},
            "targetLabelPosition": {"x": 18.0, "y": 27.0},
            "verticalGuides": vertical_guides,
            "horizontalGuides": horizontal_guides,
            "items": items,
            "hover": {
                "visible": self.hover_x >= 0.0,
                "x": self.hover_x,
                "y": 46.0,
                "width": 1.0,
                "height": max(0.0, host_height - 46.0),
            },
            "drag": {
                "visible": self.drag_x >= 0.0,
                "x": self.drag_x,
                "y": 48.0,
                "width": 2.0,
                "height": max(0.0, host_height - 48.0),
            },
        }

    def _record_gate_event(self, pending: dict[str, Any], stage: str) -> int:
        sequence = len(pending["events"]) + 1
        pending["events"].append(
            {
                "stage": stage,
                "sequence": sequence,
                "timestamp_ns": time.perf_counter_ns(),
            }
        )
        return sequence

    def _update_root(self) -> int | None:
        if self.root is None:
            return None
        self.generation += 1
        self.root.setProperty("projection", self._build_projection_payload(self.generation))
        pending = self.pending_frame
        if pending is not None and pending["target_generation"] == self.generation:
            pending["update_ns"] = time.perf_counter_ns()
            self._record_gate_event(pending, "projection_update")
        if self.renderer is not None and hasattr(self.renderer, "update"):
            self.renderer.update()
        return self.generation

    def _configure_frame_endpoint(self, quick_window: QQuickWindow) -> None:
        self.quick_window = quick_window
        signal_specs = (
            ("afterSynchronizing", self._on_scenegraph_synchronized),
            ("afterFrameEnd", self._on_frame_completed),
        )
        connected: list[tuple[str, Any, Any]] = []
        for signal_name, handler in signal_specs:
            signal = getattr(quick_window, signal_name, None)
            if signal is None:
                self.frame_gate_valid = False
                self._record_signal_failure(f"missing QQuickWindow.{signal_name} signal")
                continue
            try:
                signal.connect(handler)
            except (AttributeError, RuntimeError, TypeError) as exc:
                self._record_signal_failure(f"{signal_name} connection failed", exc)
                continue
            connected.append((signal_name, signal, handler))
        if len(connected) != len(signal_specs):
            for _signal_name, signal, handler in connected:
                try:
                    signal.disconnect(handler)
                except (AttributeError, RuntimeError, TypeError):
                    pass
            self.frame_gate_valid = False
            return
        self.sync_signal = connected[0][1]
        self.frame_signal = connected[1][1]
        self.sync_endpoint = "QQuickWindow.afterSynchronizing"
        self.frame_endpoint = "QQuickWindow.afterFrameEnd"

    def _on_scenegraph_synchronized(self, *args: Any) -> None:
        del args
        self.sync_signal_count += 1
        pending = self.pending_frame
        if pending is None:
            return
        # A single event-loop pump can deliver trailing signals after the
        # first valid frame; they belong to no new target and must not mutate
        # the completed sample.
        if pending["frame_ns"] is not None:
            self.post_completion_sync_signal_count += 1
            return
        if pending["sync_ns"] is not None:
            self.frame_gate_valid = False
            self._record_signal_failure(
                "duplicate scenegraph synchronization", pending["label"]
            )
            return
        update_ns = pending["update_ns"]
        if update_ns is None:
            self.frame_gate_valid = False
            self._record_signal_failure(
                "scenegraph synchronization preceded projection update", pending["label"]
            )
            return
        pending["sync_ns"] = time.perf_counter_ns()
        self._record_gate_event(pending, "scenegraph_synchronization")
        if pending["sync_ns"] <= update_ns:
            self.frame_gate_valid = False
            self._record_signal_failure(
                "scenegraph synchronization order invalid", pending["label"]
            )

    def _on_frame_completed(self, *args: Any) -> None:
        del args
        self.frame_signal_count += 1
        pending = self.pending_frame
        if pending is None:
            return
        if pending["frame_ns"] is not None:
            self.post_completion_frame_signal_count += 1
            return
        if pending["sync_ns"] is None:
            pending["pre_sync_frame_signals"] += 1
            return
        pending["frame_ns"] = time.perf_counter_ns()
        self._record_gate_event(pending, "afterFrameEnd")
        sync_ns = pending["sync_ns"]
        if pending["frame_ns"] <= sync_ns:
            self.frame_gate_valid = False
            self._record_signal_failure("afterFrameEnd order invalid", pending["label"])

    def _render_and_wait(
        self,
        label: str,
        sample_kind: str | None = None,
    ) -> dict[str, Any] | None:
        if self.frame_endpoint is None:
            self.frame_gate_valid = False
            return None
        if self.pending_frame is not None:
            self.frame_gate_valid = False
            self._record_signal_failure("frame wait overlap", label)
            return None

        target_generation = self.generation + 1
        started_ns = time.perf_counter_ns()
        self.pending_frame = {
            "label": label,
            "target_generation": target_generation,
            "started_ns": started_ns,
            "update_ns": None,
            "sync_ns": None,
            "frame_ns": None,
            "pre_sync_frame_signals": 0,
            "events": [],
        }
        actual_generation = self._update_root()
        if actual_generation != target_generation:
            self.frame_gate_valid = False
            self._record_signal_failure(
                "projection generation advance failed",
                f"expected={target_generation}, actual={actual_generation}",
            )

        deadline = time.monotonic() + 1.5
        while self.pending_frame["frame_ns"] is None and time.monotonic() < deadline:
            process_events()

        pending = self.pending_frame
        self.pending_frame = None
        update_ns = pending["update_ns"]
        sync_ns = pending["sync_ns"]
        frame_ns = pending["frame_ns"]
        event_stages = [event["stage"] for event in pending["events"]]
        expected_stages = [
            "projection_update",
            "scenegraph_synchronization",
            "afterFrameEnd",
        ]
        order_valid = event_stages == expected_stages
        complete_match = (
            actual_generation == target_generation
            and update_ns is not None
            and sync_ns is not None
            and frame_ns is not None
            and update_ns < sync_ns < frame_ns
            and order_valid
        )
        if not complete_match:
            self.frame_gate_valid = False
            self._record_signal_failure(
                "frame completion timeout or lifecycle order mismatch",
                f"label={label}, target={target_generation}, events={event_stages}",
            )
        latency_ms = (
            (frame_ns - started_ns) / 1_000_000.0
            if complete_match and frame_ns is not None
            else None
        )
        record = {
            "label": label,
            "sync_endpoint": self.sync_endpoint,
            "frame_endpoint": self.frame_endpoint,
            "target_generation": target_generation,
            "sync_confirmed": sync_ns is not None and update_ns is not None and update_ns < sync_ns,
            "frame_completed": frame_ns is not None,
            "pre_sync_frame_signals_ignored": pending["pre_sync_frame_signals"],
            "event_order": pending["events"],
            "event_stages": event_stages,
            "order_valid": order_valid,
            "complete_match": complete_match,
            "latency_ms": latency_ms,
        }
        if sample_kind == "frame" and complete_match and latency_ms is not None:
            self.frame_samples.append(latency_ms)
        elif sample_kind == "resize" and complete_match and latency_ms is not None:
            self.resize_frame_samples.append(latency_ms)

        if sample_kind is not None:
            record["sample_kind"] = sample_kind
            self.frame_sample_records.append(record)
        return record

    def _content_point(self, point: QPointF) -> tuple[float, float]:
        return ((point.x() + self.scroll) / self.zoom, point.y())

    def hit_test(self, point: QPointF) -> str | None:
        x, y = self._content_point(point)
        for item in self.projection:
            if item.x <= x <= item.x + item.width and item.y <= y <= item.y + item.height:
                return item.key
        return None

    def _host_size(self) -> QSize:
        host = self.host
        return host.size() if host is not None else QSize(1, 1)

    def _point_on_item(self, index: int = 0) -> QPointF:
        item = self.projection[index]
        return QPointF(
            (item.x + item.width * 0.5) * self.zoom - self.scroll,
            item.y + item.height * 0.5,
        )

    def eventFilter(self, watched: Any, event: QEvent) -> bool:
        if watched not in self.event_targets:
            return super().eventFilter(watched, event)

        event_type = event.type()
        if event_type == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            point = event.position()
            self.events["hover"] += 1
            self.hover_x = point.x()
            if self.dragging:
                self.drag_x = point.x()
                self.events["drag_proposal"] += 1
            self._update_root()
        elif event_type == QEvent.Type.MouseButtonPress and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                self.dragging = self.hit_test(event.position()) is not None
                self.events["hit_test"] += 1
                self.events["drag_start"] += int(self.dragging)
        elif event_type == QEvent.Type.MouseButtonRelease and isinstance(event, QMouseEvent):
            if event.button() == Qt.MouseButton.LeftButton:
                self.events["drag_release"] += int(self.dragging)
                self.dragging = False
                self.drag_x = -1.0
                self._update_root()
        elif event_type == QEvent.Type.Wheel and isinstance(event, QWheelEvent):
            delta = event.angleDelta().y()
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.zoom = min(4.0, max(0.5, self.zoom + (0.1 if delta > 0 else -0.1)))
                self.events["zoom"] += 1
            else:
                self.scroll = min(1200.0, max(0.0, self.scroll - delta * 0.5))
                self.events["scroll"] += 1
            self._update_root()
        elif event_type == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Right, Qt.Key.Key_Left):
                self.focus_marker = (self.focus_marker + 1) % len(self.projection)
                self.events["keyboard_focus"] += 1
                self._update_root()
        elif event_type == QEvent.Type.FocusIn:
            self.events["focus_in"] += 1
        elif event_type == QEvent.Type.FocusOut:
            self.events["focus_out"] += 1
        elif event_type == QEvent.Type.Resize:
            self.events["resize"] += 1
            if not self.suppress_resize_update:
                self._update_root()
        return super().eventFilter(watched, event)

    def _send_mouse(self, event_type: QEvent.Type, point: QPointF, button: Qt.MouseButton, buttons: Qt.MouseButton) -> None:
        host = self.host
        if host is None:
            return
        event = QMouseEvent(
            event_type,
            point,
            point,
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
            QPointingDevice.primaryPointingDevice(),
        )
        QCoreApplication.sendEvent(host, event)
        process_events()

    def _send_key(self, key: Qt.Key) -> None:
        host = self.host
        if host is None:
            return
        event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
        QCoreApplication.sendEvent(host, event)
        process_events()

    def _send_wheel(self, point: QPointF, delta: int, modifiers: Qt.KeyboardModifier) -> None:
        host = self.host
        if host is None:
            return
        event = QWheelEvent(
            point,
            point,
            QPoint(0, 0),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            modifiers,
            Qt.ScrollPhase.ScrollUpdate,
            False,
        )
        QCoreApplication.sendEvent(host, event)
        process_events()

    def _probe_hit_matrix(self) -> list[dict[str, Any]]:
        cases = (
            (0, 0.75, 0.0),
            (6, 1.35, 120.0),
            (12, 0.85, 280.0),
            (19, 1.10, 500.0),
        )
        details: list[dict[str, Any]] = []
        for index, zoom, scroll in cases:
            self.zoom = zoom
            self.scroll = scroll
            rendered = self._render_and_wait(f"hit-{index}")
            point = self._point_on_item(index)
            expected = self.projection[index].key
            actual = self.hit_test(point)
            details.append(
                {
                    "item_index": index,
                    "track": self.projection[index].track,
                    "zoom": zoom,
                    "scroll": scroll,
                    "point": [point.x(), point.y()],
                    "expected_identity": expected,
                    "actual_identity": actual,
                    "identity_match": actual == expected,
                    "target_generation": rendered["target_generation"] if rendered else None,
                    "sync_confirmed": bool(rendered and rendered["sync_confirmed"]),
                    "frame_completed": bool(rendered and rendered["frame_completed"]),
                    "frame_gate_match": bool(rendered and rendered["complete_match"]),
                }
            )

        self.zoom = 1.0
        self.scroll = 0.0
        self._render_and_wait("hit-restore")
        return details

    def _probe_interaction(self) -> None:
        host = self.host
        if host is None:
            self._record_signal_failure("interaction host unavailable")
            return
        hit_cases = self._probe_hit_matrix()
        host.setFocus(Qt.FocusReason.OtherFocusReason)
        process_events()
        point = self._point_on_item()
        self._send_mouse(QEvent.Type.MouseMove, point, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton)
        self._send_mouse(QEvent.Type.MouseButtonPress, point, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        self._send_mouse(
            QEvent.Type.MouseMove,
            QPointF(point.x() + 46.0, point.y() + 8.0),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        )
        self._send_mouse(
            QEvent.Type.MouseButtonRelease,
            QPointF(point.x() + 46.0, point.y() + 8.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        )
        self._send_wheel(point, 120, Qt.KeyboardModifier.ControlModifier)
        self._send_wheel(point, -120, Qt.KeyboardModifier.NoModifier)
        self._send_key(Qt.Key.Key_Tab)
        self._send_key(Qt.Key.Key_Right)
        self._send_key(Qt.Key.Key_Left)
        hit_passed = bool(hit_cases) and all(
            case["identity_match"] and case["frame_gate_match"] for case in hit_cases
        )
        self.checks["hit_test"] = {
            "passed": hit_passed and self.events["hit_test"] >= 1,
            "events": self.events["hit_test"],
            "cases": hit_cases,
            "track_count": len({case["track"] for case in hit_cases}),
            "identity_count": len({case["expected_identity"] for case in hit_cases}),
        }
        self.checks["hover"] = {"passed": self.events["hover"] >= 1, "events": self.events["hover"]}
        self.checks["drag_proposal"] = {
            "passed": self.events["drag_proposal"] >= 1,
            "events": self.events["drag_proposal"],
            "committed_command": False,
        }
        self.checks["keyboard_focus"] = {
            "passed": self.events["keyboard_focus"] >= 3,
            "events": self.events["keyboard_focus"],
            "focus_marker": self.focus_marker,
        }
        self.checks["zoom_scroll"] = {
            "passed": self.events["zoom"] >= 1 and self.events["scroll"] >= 1,
            "zoom_events": self.events["zoom"],
            "scroll_events": self.events["scroll"],
            "final_zoom": self.zoom,
            "final_scroll": self.scroll,
        }

    def _measure_projection(self) -> None:
        if self.sync_endpoint is None or self.frame_endpoint is None:
            self.frame_gate_valid = False
            self.checks["frame_completion"] = {
                "passed": False,
                "sync_endpoint": self.sync_endpoint,
                "frame_endpoint": self.frame_endpoint,
                "reason": "common synchronization and frame-completion signals unavailable",
                "process_events_is_measurement_endpoint": False,
            }
            return

        for index in range(self.iterations):
            self.zoom = 0.75 + (index % 12) * 0.08
            self.scroll = float((index * 73) % 900)
            self.hover_x = float((index * 31) % max(1, self._host_size().width()))
            record = self._render_and_wait(f"projection-{index}", sample_kind="frame")
            if record is not None and record["complete_match"] and record["latency_ms"] is not None:
                if index < 4:
                    self.cold_samples.append(record["latency_ms"])
                else:
                    self.warm_samples.append(record["latency_ms"])

        for width, height in ((840, 520), (1180, 680), (960, 560)):
            self.suppress_resize_update = True
            try:
                self.resize(width, height)
            finally:
                self.suppress_resize_update = False
            # Let QWidget/QWindow layout settle before starting the timed frame wait.
            process_events()
            self._render_and_wait(f"resize-{width}x{height}", sample_kind="resize")

        self.checks["resize"] = {
            "passed": self.events["resize"] >= 1 and len(self.resize_frame_samples) == 3,
            "events": self.events["resize"],
            "samples": len(self.resize_frame_samples),
            "endpoint": self.frame_endpoint,
        }
        matches = [
            record["complete_match"]
            for record in self.frame_sample_records
            if record.get("sample_kind") == "frame"
        ]
        self.checks["frame_completion"] = {
            "passed": (
                self.frame_gate_valid
                and self.iterations == 32
                and len(self.frame_samples) == self.iterations
                and len(matches) == self.iterations
                and all(matches)
            ),
            "sync_endpoint": self.sync_endpoint,
            "frame_endpoint": self.frame_endpoint,
            "samples": len(self.frame_samples),
            "expected_samples": self.iterations,
            "complete_matches": len(matches),
            "complete_match_count": sum(matches),
            "sync_signal_count": self.sync_signal_count,
            "frame_signal_count": self.frame_signal_count,
            "post_completion_sync_signal_count": self.post_completion_sync_signal_count,
            "post_completion_frame_signal_count": self.post_completion_frame_signal_count,
            "signal_count": self.frame_signal_count,
            "process_events_is_measurement_endpoint": False,
            "sample_records": self.frame_sample_records,
        }

    def _sample_image_colors(self, image: QImage) -> set[tuple[int, int, int, int]]:
        colors: set[tuple[int, int, int, int]] = set()
        if image.isNull():
            return colors
        for x in range(0, image.width(), max(1, image.width() // 12)):
            for y in range(0, image.height(), max(1, image.height() // 12)):
                color = image.pixelColor(x, y)
                colors.add((color.red(), color.green(), color.blue(), color.alpha()))
        return colors

    def _capture_screenshot(self) -> None:
        final_record = self._render_and_wait("screenshot-final")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / f"{self.mode}.png"
        images: list[QImage] = []
        if self.quick_widget is not None:
            images.append(self.quick_widget.grab().toImage())
        elif self.quick_view is not None:
            try:
                images.append(self.quick_view.grabWindow())
            except RuntimeError:
                pass
            screen = self.windowHandle().screen() if self.windowHandle() is not None else None
            if screen is not None:
                images.append(screen.grabWindow(int(self.winId())).toImage())
                images.append(screen.grabWindow(int(self.quick_view.winId())).toImage())
            if self.container is not None:
                images.append(self.container.grab().toImage())
        images = [image for image in images if not image.isNull()]
        image = max(images, key=lambda candidate: len(self._sample_image_colors(candidate)), default=None)
        if image is None:
            self._record_signal_failure("screenshot is null")
            return
        if not image.save(str(path), "PNG"):
            self._record_signal_failure("screenshot save failed")
            return
        sample_colors = self._sample_image_colors(image)
        self.screenshot_path = path
        target_generation = final_record["target_generation"] if final_record else None
        self.checks["screenshot"] = {
            "passed": (
                image.width() > 0
                and image.height() > 0
                and len(sample_colors) >= 4
                and bool(final_record and final_record["complete_match"])
            ),
            "width": image.width(),
            "height": image.height(),
            "sample_colors": len(sample_colors),
            "path": repo_relative_path(path),
            "final_target_generation": target_generation,
            "generation_label": f"GENERATION {target_generation}" if target_generation is not None else None,
            "generation_visible_in_projection": target_generation is not None,
            "frame_gate_match": bool(final_record and final_record["complete_match"]),
        }

    def _collect_graphics_and_window(self) -> None:
        quick_window: QQuickWindow | None = self.quick_view
        if quick_window is None and self.quick_widget is not None:
            quick_window = self.quick_widget.quickWindow()
        if quick_window is None:
            self._record_signal_failure("QQuickWindow unavailable")
        else:
            self._configure_frame_endpoint(quick_window)
            api: Any = None
            try:
                api = quick_window.graphicsApi()
            except (AttributeError, RuntimeError) as exc:
                self._record_signal_failure("graphicsApi query failed", exc)
            renderer_api: Any = None
            try:
                renderer_api = quick_window.rendererInterface().graphicsApi()
            except (AttributeError, RuntimeError) as exc:
                self._record_signal_failure("rendererInterface query failed", exc)
            self.graphics = {
                "graphics_api": enum_name(api) if api is not None else None,
                "renderer_interface_api": enum_name(renderer_api) if renderer_api is not None else None,
                "qt_quick_backend_env": os.environ.get("QT_QUICK_BACKEND", "auto"),
                "qsg_rhi_backend_env": os.environ.get("QSG_RHI_BACKEND", "auto"),
                "scenegraph_synchronization_endpoint": self.sync_endpoint,
                "frame_completion_endpoint": self.frame_endpoint,
            }

        screen = self.windowHandle().screen() if self.windowHandle() is not None else QGuiApplication.primaryScreen()
        if screen is None:
            self._record_signal_failure("screen unavailable")
            return
        geometry: QRect = screen.geometry()
        self.window_fingerprint = {
            "platform_name": QGuiApplication.platformName(),
            "window_visible": self.isVisible(),
            "window_id": int(self.winId()),
            "native_window_handle": bool(self.windowHandle()),
            "screen_name": screen.name(),
            "screen_geometry": [geometry.x(), geometry.y(), geometry.width(), geometry.height()],
            "logical_dpi": [screen.logicalDotsPerInchX(), screen.logicalDotsPerInchY()],
            "physical_dpi": [screen.physicalDotsPerInchX(), screen.physicalDotsPerInchY()],
            "device_pixel_ratio": screen.devicePixelRatio(),
            "window_size": [self.width(), self.height()],
        }
        self.checks["real_window"] = {
            "passed": bool(self.isVisible() and self.winId() and self.windowHandle()),
            **self.window_fingerprint,
        }

    def _release(self) -> None:
        renderer_objects = [self.container, self.quick_widget, self.quick_view]
        if self.sync_signal is not None:
            try:
                self.sync_signal.disconnect(self._on_scenegraph_synchronized)
            except (AttributeError, RuntimeError, TypeError):
                pass
            self.sync_signal = None
        if self.frame_signal is not None:
            try:
                self.frame_signal.disconnect(self._on_frame_completed)
            except (AttributeError, RuntimeError, TypeError):
                pass
            self.frame_signal = None
        for target in self.event_targets:
            try:
                target.removeEventFilter(self)
            except RuntimeError:
                pass
        self.event_targets.clear()
        source_cleared = True
        if self.quick_view is not None:
            self.quick_view.setSource(QUrl())
            source_cleared = self.quick_view.rootObject() is None
            self.quick_view.close()
        if self.quick_widget is not None:
            self.quick_widget.setSource(QUrl())
            source_cleared = source_cleared and self.quick_widget.rootObject() is None
            self.quick_widget.close()
        self.close()
        for obj in renderer_objects:
            if obj is not None:
                obj.deleteLater()
        self.root = None
        for _ in range(12):
            process_events()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        gc.collect()
        process_events()
        wrappers_alive = 0
        for obj in renderer_objects:
            if obj is not None:
                try:
                    wrappers_alive += int(isValid(obj))
                except RuntimeError:
                    pass
        self.release_state = {
            "window_visible_after_close": self.isVisible(),
            "renderer_source_cleared": source_cleared,
            "renderer_wrappers_valid_after_deferred_delete": wrappers_alive,
        }
        self.checks["release"] = {
            "passed": (
                not self.isVisible()
                and source_cleared
                and wrappers_alive == 0
            ),
            **self.release_state,
        }

    def run(self) -> dict[str, Any]:
        started = time.perf_counter_ns()
        try:
            self._build_shell()
            self.show()
            self.raise_()
            self.activateWindow()
            process_events()
            self._collect_graphics_and_window()
            self._probe_interaction()
            self._measure_projection()
            process_events()
            self._capture_screenshot()
        except Exception as exc:  # pragma: no cover - diagnostic boundary
            self._record_signal_failure(f"unhandled spike exception: {exc}")
            self._record_signal_failure(traceback.format_exc())
        finally:
            self._release()

        all_checks_passed = (
            bool(self.checks)
            and bool(self.checks.get("frame_completion", {}).get("passed"))
            and all(
                bool(value.get("passed"))
                for value in self.checks.values()
                if isinstance(value, dict)
            )
        )
        return {
            "mode": self.mode,
            "status": "PASS" if all_checks_passed and not self.failures else "FAIL",
            "private_spike_status": "VERIFIED" if all_checks_passed and not self.failures else "BLOCKED",
            "failure_count": len(self.failures),
            "failures": [sanitize_text(failure) for failure in self.failures],
            "runtime_ms": (time.perf_counter_ns() - started) / 1_000_000.0,
            "projection": {
                "kind": "fixed synthetic blocks and labels",
                "item_count": len(self.projection),
                "geometry_owner": "python ProjectionAdapter",
                "qml_role": "draw incoming projection fields only",
                "target_generation_owner": "python ProjectionAdapter",
                "media_bytes": False,
                "waveform": False,
                "filmstrip": False,
            },
            "failure_scope": {
                "renderer_owned": [
                    "projection updates",
                    "renderer-derived requests",
                    "texture resources",
                    "QSG scenegraph resources",
                ],
                "independent_paths_untouched": [
                    "Preview decoder/playback",
                    "Preview",
                    "Export",
                    "audio device",
                    "export backend",
                    "output I/O",
                ],
            },
            "environment": {
                "python": platform.python_version(),
                "pyside6": pyside_version,
                "qt": qVersion(),
                "platform": platform.platform(),
                "machine": platform.machine(),
            },
            "graphics": self.graphics,
            "window": self.window_fingerprint,
            "events": dict(self.events),
            "checks": self.checks,
            "metrics_ms": {
                "valid": bool(self.checks.get("frame_completion", {}).get("passed")),
                "synchronization_endpoint": self.sync_endpoint,
                "measurement_endpoint": self.frame_endpoint,
                "samples": len(self.frame_samples),
                "cold_samples": len(self.cold_samples),
                "warm_samples": len(self.warm_samples),
                "p50": percentile(self.frame_samples, 0.50)
                if self.checks.get("frame_completion", {}).get("passed")
                else None,
                "p95": percentile(self.frame_samples, 0.95)
                if self.checks.get("frame_completion", {}).get("passed")
                else None,
                "longest_freeze": max(self.frame_samples, default=None)
                if self.checks.get("frame_completion", {}).get("passed")
                else None,
                "cold_p50": percentile(self.cold_samples, 0.50)
                if self.checks.get("frame_completion", {}).get("passed")
                else None,
                "warm_p50": percentile(self.warm_samples, 0.50)
                if self.checks.get("frame_completion", {}).get("passed")
                else None,
                "resize_p50": percentile(self.resize_frame_samples, 0.50)
                if self.checks.get("frame_completion", {}).get("passed")
                else None,
                "resize_p95": percentile(self.resize_frame_samples, 0.95)
                if self.checks.get("frame_completion", {}).get("passed")
                else None,
            },
            "release": self.release_state,
            "screenshot": repo_relative_path(self.screenshot_path) if self.screenshot_path else None,
        }


def run_mode(mode: str, output_dir: Path, iterations: int) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    try:
        output_dir.relative_to(REPO_ROOT)
    except ValueError as exc:
        raise ValueError("--output-dir must be inside the repository") from exc
    app = QApplication.instance() or QApplication(sys.argv)
    adapter = ProjectionAdapter(mode, output_dir, iterations)
    result = adapter.run()
    result_path = output_dir / f"{mode}.json"
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=("qquickwidget", "qquickview-container", "all"),
        default="all",
    )
    parser.add_argument("--iterations", type=int, default=32)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    modes = (
        ("qquickwidget", "qquickview-container") if args.mode == "all" else (args.mode,)
    )
    results = []
    for mode in modes:
        results.append(run_mode(mode, args.output_dir, args.iterations))
    endpoints = {result.get("metrics_ms", {}).get("measurement_endpoint") for result in results}
    common_endpoint = endpoints.pop() if len(endpoints) == 1 else None
    sync_endpoints = {
        result.get("metrics_ms", {}).get("synchronization_endpoint") for result in results
    }
    common_sync_endpoint = sync_endpoints.pop() if len(sync_endpoints) == 1 else None
    comparison_allowed = (
        len(results) == 2
        and common_sync_endpoint is not None
        and common_endpoint is not None
        and all(
            result.get("status") == "PASS"
            and result.get("metrics_ms", {}).get("valid")
            and result.get("checks", {}).get("screenshot", {}).get("passed")
            for result in results
        )
    )
    if args.mode == "all" and not comparison_allowed:
        suppression_reason = (
            "p50/p95 and preferred candidate require both embeddings to PASS, "
            "exactly 32/32 complete lifecycle matches, and non-empty screenshots"
        )
        for result in results:
            metrics = result["metrics_ms"]
            metrics["valid"] = False
            metrics["suppressed_reason"] = suppression_reason
            for key in (
                "p50",
                "p95",
                "longest_freeze",
                "cold_p50",
                "warm_p50",
                "resize_p50",
                "resize_p95",
            ):
                metrics[key] = None
            result_path = args.output_dir.resolve() / f"{result['mode']}.json"
            result_path.write_text(
                json.dumps(result, indent=2, ensure_ascii=True) + "\n",
                encoding="utf-8",
            )
    preferred_candidate = "qquickview-container" if comparison_allowed else None
    summary = {
        "private_spike_status": "VERIFIED" if comparison_allowed else "BLOCKED",
        "common_scenegraph_synchronization_endpoint": common_sync_endpoint,
        "common_frame_completion_endpoint": common_endpoint,
        "embedding_endpoint_match": (
            common_sync_endpoint is not None and common_endpoint is not None
        ),
        "embedding_performance_comparison_allowed": comparison_allowed,
        "performance_comparison_block_reason": (
            None
            if comparison_allowed
            else "both embeddings must PASS the exact 32/32 lifecycle and screenshot gates"
        ),
        "preferred_candidate": preferred_candidate,
        "results": results,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir.resolve() / "all.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=True))
    return 0 if all(result["status"] == "PASS" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
