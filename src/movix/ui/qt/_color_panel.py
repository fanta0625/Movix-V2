"""Program Monitor Color inspector and the three Program scopes.

Owner: movix.ui.qt. This module is presentation plus user intent only. The
Clip-owned grading values come from the Project projection, the input color
decision is a Core persistent interpretation, and every scope number is produced
by the shared native media boundary from the exact fresh Program frame. Nothing
here writes Project state directly or becomes a second measurement route.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from movix.core import ClipColorAdjustments
from movix.media import (
    PROGRAM_SCOPE_GRID_SIZE,
    PROGRAM_SCOPE_PARADE_WIDTH,
    ProgramScopeKind,
    ProgramScopeMeasurement,
    measure_program_scopes,
)
from movix.ui._color_editor import ClipColorProjection
from movix.ui._numeric_text import _fraction_text, _parse_fraction

__all__ = [
    "ClipColorProjection",
    "ProgramScopesPanel",
    "ClipColorPanel",
]


_COLOR_FIELDS = (
    ("exposure_stops", "Exposure", "movix-color-exposure", "stops"),
    ("contrast", "Contrast", "movix-color-contrast", ""),
    ("temperature_kelvin", "Temperature", "movix-color-temperature", "K"),
    ("tint", "Tint", "movix-color-tint", ""),
    ("saturation", "Saturation", "movix-color-saturation", ""),
)


class ClipColorPanel(QWidget):
    """Five static grading parameters, Reset and a monitor-only Bypass.

    The panel emits intent only. Illegal input never reaches a command: the
    exact Fraction is validated by the Core value object first, a failure
    reverts the field to the current Project value and shows localized feedback.
    A locked Track disables every persistent control and states the reason.
    """

    color_committed = Signal(object, object)
    reset_requested = Signal(object)
    bypass_toggled = Signal(bool)
    check_input_requested = Signal()
    confirm_input_requested = Signal()
    remove_interpretation_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-preview-color")
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._projection: ClipColorProjection | None = None
        self._fields: dict[str, QLineEdit] = {}
        self._bypass = False
        self._grading_admitted = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QHBoxLayout()
        title = QLabel(self.tr("Color"), self)
        title.setObjectName("movix-color-title")
        header.addWidget(title)
        self._input_status = QLabel(self.tr("Input color: not checked"), self)
        self._input_status.setObjectName("movix-color-input-status")
        self._input_status.setWordWrap(True)
        self._input_status.setMinimumWidth(0)
        header.addWidget(self._input_status, 1)
        layout.addLayout(header)

        target = QLabel(self.tr("Program color target: BT.709 SDR (limited)"), self)
        target.setObjectName("movix-color-program-target")
        target.setWordWrap(True)
        target.setMinimumWidth(0)
        layout.addWidget(target)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        grid.setSizeConstraint(QGridLayout.SizeConstraint.SetMinimumSize)
        for index, (name, label, object_name, suffix) in enumerate(_COLOR_FIELDS):
            caption = QLabel(
                f"{self.tr(label)}{(' (' + suffix + ')') if suffix else ''}",
                self,
            )
            caption.setMinimumWidth(0)
            grid.addWidget(caption, index, 0)
            editor = QLineEdit(self)
            editor.setObjectName(object_name)
            editor.setAccessibleName(self.tr(label))
            editor.setAlignment(Qt.AlignmentFlag.AlignRight)
            editor.setMinimumWidth(96)
            editor.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            editor.editingFinished.connect(
                lambda field=name: self._commit_field(field)
            )
            grid.addWidget(editor, index, 1)
            self._fields[name] = editor
        layout.addLayout(grid)

        actions = QVBoxLayout()
        self._reset_button = QPushButton(self.tr("Reset Color"), self)
        self._reset_button.setObjectName("movix-color-reset")
        self._reset_button.clicked.connect(self._reset)
        actions.addWidget(self._reset_button, 1)
        self._bypass_check = QCheckBox(self.tr("Bypass (monitor only)"), self)
        self._bypass_check.setObjectName("movix-color-bypass")
        self._bypass_check.toggled.connect(self._on_bypass_toggled)
        actions.addWidget(
            self._bypass_check, 0, Qt.AlignmentFlag.AlignLeft
        )
        layout.addLayout(actions)

        interpretation_actions = QVBoxLayout()
        self._check_button = QPushButton(self.tr("Check Input Color"), self)
        self._check_button.setObjectName("movix-color-check-input")
        self._check_button.clicked.connect(self.check_input_requested.emit)
        interpretation_actions.addWidget(self._check_button, 1)
        self._confirm_button = QPushButton(
            self.tr("Confirm BT.709 (limited)"), self
        )
        self._confirm_button.setObjectName("movix-color-confirm-input")
        self._confirm_button.clicked.connect(self.confirm_input_requested.emit)
        self._confirm_button.setEnabled(False)
        interpretation_actions.addWidget(self._confirm_button, 1)
        self._remove_button = QPushButton(
            self.tr("Remove Interpretation"), self
        )
        self._remove_button.setObjectName("movix-color-remove-interpretation")
        self._remove_button.clicked.connect(
            self.remove_interpretation_requested.emit
        )
        self._remove_button.setEnabled(False)
        interpretation_actions.addWidget(self._remove_button, 1)
        layout.addLayout(interpretation_actions)

        self._feedback = QLabel("", self)
        self._feedback.setObjectName("movix-color-feedback")
        self._feedback.setWordWrap(True)
        self._feedback.setMinimumWidth(0)
        self._feedback.setVisible(False)
        layout.addWidget(self._feedback)

        self._set_fields_enabled(False)
        self.setVisible(False)

    def projection(self) -> ClipColorProjection | None:
        return self._projection

    def set_projection(self, projection: ClipColorProjection | None) -> None:
        if projection is not None and not isinstance(
            projection, ClipColorProjection
        ):
            raise TypeError("projection must be a ClipColorProjection or None")
        self._projection = projection
        self._grading_admitted = False
        if projection is None:
            self._set_fields_enabled(False)
            for field in self._fields.values():
                field.clear()
            self._remove_button.setEnabled(False)
            self.setVisible(False)
            return
        self.setVisible(True)
        self._set_fields_enabled(False)
        values = {
            "exposure_stops": projection.color.exposure_stops,
            "contrast": projection.color.contrast,
            "temperature_kelvin": projection.color.temperature_kelvin,
            "tint": projection.color.tint,
            "saturation": projection.color.saturation,
        }
        for name, editor in self._fields.items():
            editor.setText(_fraction_text(values[name]))
        self._remove_button.setEnabled(projection.has_interpretation)
        if projection.track_locked:
            self._show_feedback(
                self.tr("The Clip Track is locked; unlock it to grade.")
            )
        elif not projection.has_interpretation:
            self._show_feedback(
                self.tr("Check or confirm the input color before grading.")
            )
        else:
            self._show_feedback("")

    def confirm_enabled(self) -> bool:
        return self._confirm_button.isEnabled()

    def field_enabled(self, object_name: str) -> bool:
        keys = {
            "movix-color-exposure": "exposure_stops",
            "movix-color-contrast": "contrast",
            "movix-color-temperature": "temperature_kelvin",
            "movix-color-tint": "tint",
            "movix-color-saturation": "saturation",
        }
        editor = self._fields.get(keys.get(object_name, ""))
        return editor is not None and editor.isEnabled()

    def input_status_text(self) -> str:
        return self._input_status.text()

    def set_input_status(
        self,
        text: str,
        *,
        can_confirm: bool,
        has_interpretation: bool,
        grading_ready: bool = False,
    ) -> None:
        self._input_status.setText(text)
        self._confirm_button.setEnabled(bool(can_confirm))
        self._remove_button.setEnabled(
            bool(has_interpretation) and self._projection is not None
        )
        projection = self._projection
        admitted = bool(
            grading_ready
            and projection is not None
            and not projection.track_locked
        )
        self._grading_admitted = admitted
        self._set_fields_enabled(admitted)

    def set_feedback(self, text: str) -> None:
        self._show_feedback(text)

    def set_bypass(self, bypass: bool) -> None:
        bypass = bool(bypass)
        if self._bypass == bypass:
            return
        self._bypass = bypass
        self._bypass_check.blockSignals(True)
        self._bypass_check.setChecked(bypass)
        self._bypass_check.blockSignals(False)

    def is_bypass(self) -> bool:
        return self._bypass

    def _show_feedback(self, text: str) -> None:
        self._feedback.setText(text)
        self._feedback.setVisible(bool(text))

    def _set_fields_enabled(self, enabled: bool) -> None:
        for editor in self._fields.values():
            editor.setEnabled(enabled)
        self._reset_button.setEnabled(enabled)
        # Checking the input color is allowed whenever a single unlocked video
        # Clip is bound, even before grading is admitted.
        self._check_button.setEnabled(
            self._projection is not None
            and not self._projection.track_locked
        )

    def _commit_field(self, field_name: str) -> None:
        projection = self._projection
        if (
            projection is None
            or projection.track_locked
            or not self._grading_admitted
        ):
            return
        editor = self._fields[field_name]
        current = {
            "exposure_stops": projection.color.exposure_stops,
            "contrast": projection.color.contrast,
            "temperature_kelvin": projection.color.temperature_kelvin,
            "tint": projection.color.tint,
            "saturation": projection.color.saturation,
        }[field_name]
        value = _parse_fraction(editor.text())
        if value is None:
            editor.setText(_fraction_text(current))
            self._show_feedback(self.tr("Enter an exact number."))
            return
        try:
            updated = ClipColorAdjustments(
                exposure_stops=(
                    value
                    if field_name == "exposure_stops"
                    else projection.color.exposure_stops
                ),
                contrast=(
                    value
                    if field_name == "contrast"
                    else projection.color.contrast
                ),
                temperature_kelvin=(
                    value
                    if field_name == "temperature_kelvin"
                    else projection.color.temperature_kelvin
                ),
                tint=(
                    value if field_name == "tint" else projection.color.tint
                ),
                saturation=(
                    value
                    if field_name == "saturation"
                    else projection.color.saturation
                ),
            )
        except Exception:
            editor.setText(_fraction_text(current))
            self._show_feedback(
                self.tr("Value is outside the supported range.")
            )
            return
        if updated == projection.color:
            # Leaving a field without an edit must never rewrite the value.
            self._show_feedback("")
            return
        self._show_feedback("")
        self.color_committed.emit(projection.clip_id, updated)

    def _reset(self) -> None:
        if self._projection is not None:
            self.reset_requested.emit(self._projection.clip_id)

    def _on_bypass_toggled(self, checked: bool) -> None:
        self._bypass = bool(checked)
        self.bypass_toggled.emit(self._bypass)


class _ScopeView(QWidget):
    """Paint one measured scope grid with a fixed, mathematically placed grid."""

    def __init__(self, kind: ProgramScopeKind, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind
        self._measurement: ProgramScopeMeasurement | None = None
        self._status = ""
        self.setMinimumHeight(150)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

    def kind(self) -> ProgramScopeKind:
        return self._kind

    def set_kind(self, kind: ProgramScopeKind) -> None:
        if not isinstance(kind, ProgramScopeKind):
            raise TypeError("kind must be a ProgramScopeKind")
        if self._kind is not kind:
            self._kind = kind
            self.update()

    def measurement(self) -> ProgramScopeMeasurement | None:
        return self._measurement

    def set_measurement(
        self,
        measurement: ProgramScopeMeasurement | None,
        status: str = "",
    ) -> None:
        self._measurement = measurement
        self._status = status
        self.update()

    def paintEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        rect = self.contentsRect()
        painter.fillRect(rect, QColor(12, 14, 16))
        if rect.width() <= 4 or rect.height() <= 4:
            painter.end()
            return
        if self._measurement is None:
            painter.setPen(QColor(170, 176, 184))
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self._status or self.tr("No fresh Program frame."),
            )
            painter.end()
            return
        if self._kind is ProgramScopeKind.RGB_PARADE:
            self._paint_parade(painter, rect)
        else:
            self._paint_grid(painter, rect)
        painter.end()

    def _paint_grid(self, painter: QPainter, rect: object) -> None:
        measurement = self._measurement
        assert measurement is not None
        side = min(rect.width(), rect.height())
        origin_x = rect.x() + (rect.width() - side) // 2
        origin_y = rect.y() + (rect.height() - side) // 2
        target = rect.adjusted(origin_x - rect.x(), origin_y - rect.y(), 0, 0)
        target.setWidth(side)
        target.setHeight(side)
        if self._kind is ProgramScopeKind.LUMA_WAVEFORM:
            data = measurement.waveform
            width = PROGRAM_SCOPE_GRID_SIZE
            height = PROGRAM_SCOPE_GRID_SIZE
            tint = QColor(150, 230, 160)
        else:
            data = measurement.vectorscope
            width = PROGRAM_SCOPE_GRID_SIZE
            height = PROGRAM_SCOPE_GRID_SIZE
            tint = QColor(130, 210, 255)
        self._draw_tinted(painter, target, data, width, height, 0, tint)
        self._paint_graticule(painter, target)
        painter.setPen(QColor(200, 205, 212))
        painter.drawText(
            target.adjusted(4, 2, -4, -2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            self.tr("100 IRE") if self._kind is ProgramScopeKind.LUMA_WAVEFORM else "Cb",
        )
        painter.drawText(
            target.adjusted(4, 2, -4, -2),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
            self.tr("0 IRE") if self._kind is ProgramScopeKind.LUMA_WAVEFORM else "Cr",
        )

    def _paint_parade(self, painter: QPainter, rect: object) -> None:
        measurement = self._measurement
        assert measurement is not None
        panel_width = max(1, rect.width() // 3)
        for index, tint in enumerate(
            (QColor(255, 120, 120), QColor(120, 255, 140), QColor(120, 160, 255))
        ):
            target_x = rect.x() + index * panel_width
            target = rect.adjusted(0, 0, 0, 0)
            target.setX(target_x)
            target.setWidth(panel_width)
            self._draw_tinted(
                painter,
                target,
                measurement.parade,
                PROGRAM_SCOPE_PARADE_WIDTH,
                PROGRAM_SCOPE_GRID_SIZE,
                index * PROGRAM_SCOPE_GRID_SIZE,
                tint,
            )
            pen = QPen(QColor(60, 64, 70))
            painter.setPen(pen)
            painter.drawRect(target.adjusted(0, 0, -1, -1))
            painter.setPen(QColor(220, 224, 230))
            painter.drawText(
                target.adjusted(4, 2, -4, -2),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                ("R", "G", "B")[index],
            )
        for fraction in (0, 25, 50, 75, 100):
            y = rect.bottom() - round(rect.height() * fraction / 100)
            painter.setPen(QPen(QColor(52, 56, 62)))
            painter.drawLine(rect.left(), y, rect.right(), y)

    def _draw_tinted(
        self,
        painter: QPainter,
        target: object,
        data: bytes,
        width: int,
        height: int,
        x_offset: int,
        tint: QColor,
    ) -> None:
        gray = QImage(
            data,
            width,
            height,
            width,
            QImage.Format.Format_Grayscale8,
        )
        tinted = QImage(
            width, height, QImage.Format.Format_ARGB32_Premultiplied
        )
        tinted.fill(QColor(0, 0, 0))
        image_painter = QPainter(tinted)
        image_painter.drawImage(0, 0, gray)
        image_painter.setCompositionMode(
            QPainter.CompositionMode.CompositionMode_Multiply
        )
        image_painter.fillRect(tinted.rect(), tint)
        image_painter.end()
        if x_offset:
            source = QImage(
                data,
                width,
                height,
                width,
                QImage.Format.Format_Grayscale8,
            ).copy(
                x_offset,
                0,
                min(width - x_offset, target.width()),
                height,
            )
            tinted = QImage(
                source.width(),
                source.height(),
                QImage.Format.Format_ARGB32_Premultiplied,
            )
            tinted.fill(QColor(0, 0, 0))
            image_painter = QPainter(tinted)
            image_painter.drawImage(0, 0, source)
            image_painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_Multiply
            )
            image_painter.fillRect(tinted.rect(), tint)
            image_painter.end()
        painter.drawImage(target, tinted)

    def _paint_graticule(self, painter: QPainter, target: object) -> None:
        painter.setPen(QPen(QColor(52, 56, 62)))
        for fraction in (0, 25, 50, 75, 100):
            y = target.bottom() - round(target.height() * fraction / 100)
            painter.drawLine(target.left(), y, target.right(), y)
            x = target.left() + round(target.width() * fraction / 100)
            painter.drawLine(x, target.top(), x, target.bottom())
        if self._kind is ProgramScopeKind.VECTORSCOPE:
            center = target.center()
            radius = round(min(target.width(), target.height()) * 0.375)
            painter.setPen(QPen(QColor(70, 76, 84)))
            painter.drawEllipse(center, radius, radius)
            painter.drawLine(
                target.left(), center.y(), target.right(), center.y()
            )
            painter.drawLine(
                center.x(), target.top(), center.x(), target.bottom()
            )


class _ScopeTaskSignals(QObject):
    ready = Signal(int, object)
    failed = Signal(int, str)


class _ScopeTask(QRunnable):
    def __init__(self, generation: int, payload: bytes, width: int, height: int) -> None:
        super().__init__()
        self.signals = _ScopeTaskSignals()
        self._generation = generation
        self._payload = payload
        self._width = width
        self._height = height

    def run(self) -> None:  # noqa: D401 - QRunnable entry point
        try:
            measurement = measure_program_scopes(
                self._payload, self._width, self._height
            )
        except Exception as error:  # noqa: BLE001 - reported as a scope failure
            self.signals.failed.emit(self._generation, str(error))
        else:
            self.signals.ready.emit(self._generation, measurement)


class ProgramScopesPanel(QWidget):
    """The three delivered Program scopes over the fresh Program frame.

    Measurement is native and runs off the GUI thread. Every request carries a
    generation; a result whose generation is no longer current is discarded, so
    seek, play, tab switch, bypass and close can never resurrect an older
    reading. Hiding the panel stops scheduling and clears the display.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-preview-scopes")
        self.setMinimumWidth(0)
        self._bypass = False
        self._visible_requested = False
        self._generation = 0
        self._pending: tuple[bytes, int, int, str] | None = None
        self._cached_frame: tuple[QImage, str, int] | None = None
        self._running = False
        self._last_started = 0.0
        self._program_time_text = ""
        self._pool = QThreadPool.globalInstance()
        self._coalesce = QTimer(self)
        self._coalesce.setSingleShot(True)
        self._coalesce.setInterval(120)
        self._coalesce.timeout.connect(self._start_pending)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        # The Inspector rail already names this page, so the strip carries the
        # live status and the one selector instead of a repeated title.
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)
        self._status = QLabel(self.tr("Idle"), self)
        self._status.setObjectName("movix-scopes-status")
        self._status.setWordWrap(True)
        self._status.setMinimumWidth(0)
        header.addWidget(self._status, 1)
        self._kind_combo = QComboBox(self)
        self._kind_combo.setObjectName("movix-scopes-kind")
        self._kind_combo.setAccessibleName(self.tr("Scope kind"))
        self._kind_combo.addItem(
            self.tr("Luma Waveform"), ProgramScopeKind.LUMA_WAVEFORM.value
        )
        self._kind_combo.addItem(
            self.tr("RGB Parade"), ProgramScopeKind.RGB_PARADE.value
        )
        self._kind_combo.addItem(
            self.tr("Vectorscope"), ProgramScopeKind.VECTORSCOPE.value
        )
        self._kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        header.addWidget(self._kind_combo, 0)
        layout.addLayout(header)
        self._view = _ScopeView(ProgramScopeKind.LUMA_WAVEFORM, self)
        layout.addWidget(self._view, 1)
        self.setMinimumHeight(160)
        self.setMaximumHeight(240)
        self.setVisible(True)

    def set_bypass(self, bypass: bool) -> None:
        if self._bypass != bool(bypass):
            self._bypass = bool(bypass)
            self._update_status(self.tr("Ready"))

    def set_active(self, active: bool) -> None:
        self._visible_requested = bool(active)
        if not active:
            self.invalidate(self.tr("Idle"))

    def active(self) -> bool:
        return self._visible_requested and self.isVisible()

    def measurement(self) -> ProgramScopeMeasurement | None:
        return self._view.measurement()

    def measurement_grid(self, kind: ProgramScopeKind) -> bytes | None:
        measurement = self._view.measurement()
        return None if measurement is None else measurement.grid(kind)

    def status_text(self) -> str:
        return self._status.text()

    def current_kind(self) -> ProgramScopeKind:
        return ProgramScopeKind(self._kind_combo.currentData())

    def select_kind(self, index: int) -> None:
        """Select one scope kind through the visible selector."""

        self._kind_combo.setCurrentIndex(index)

    def invalidate(self, status: str = "") -> None:
        self._generation += 1
        self._pending = None
        self._coalesce.stop()
        self._view.set_measurement(None, status)
        self._update_status(status or self.tr("No fresh Program frame."))

    def shutdown(self) -> None:
        self._generation += 1
        self._pending = None
        self._coalesce.stop()
        self._running = False
        self._view.set_measurement(None, "")

    def consider_frame(
        self,
        image: QImage,
        program_time_text: str,
        *,
        generation: int,
    ) -> None:
        if image is None or image.isNull():
            return
        self._cached_frame = (image, program_time_text, generation)
        if not self.active():
            return
        now = time.monotonic()
        if self._running and now - self._last_started < 0.04:
            return
        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        width = rgb.width()
        height = rgb.height()
        if width <= 0 or height <= 0:
            return
        stride = rgb.bytesPerLine()
        raw = bytes(rgb.constBits())
        row_bytes = width * 3
        if stride != row_bytes:
            raw = b"".join(
                raw[row * stride : row * stride + row_bytes]
                for row in range(height)
            )
        self._generation = max(self._generation + 1, generation)
        self._program_time_text = program_time_text
        self._pending = (raw, width, height, program_time_text)
        self._view.set_measurement(None, self.tr("Updating"))
        self._update_status(self.tr("Updating"))
        if not self._coalesce.isActive():
            self._coalesce.start()

    def _start_pending(self) -> None:
        if not self.active() or self._pending is None or self._running:
            return
        now = time.monotonic()
        if now - self._last_started < 0.24:
            self._coalesce.start()
            return
        payload, width, height, time_text = self._pending
        self._pending = None
        self._running = True
        self._last_started = now
        task = _ScopeTask(self._generation, payload, width, height)
        task.signals.ready.connect(self._on_ready)
        task.signals.failed.connect(self._on_failed)
        self._pool.start(task)

    def _on_ready(
        self, generation: int, measurement: ProgramScopeMeasurement
    ) -> None:
        self._running = False
        if generation != self._generation or not self.active():
            if self.active() and self._pending is not None:
                self._coalesce.start()
            return
        label = self._program_time_text
        self._view.set_measurement(measurement, self.tr("Ready"))
        self._update_status(
            self.tr("Ready at {time}{bypass}").format(
                time=label,
                bypass=self.tr(" (Bypass view)") if self._bypass else "",
            )
        )

    def _on_failed(self, generation: int, message: str) -> None:
        self._running = False
        if generation != self._generation or not self.active():
            if self.active() and self._pending is not None:
                self._coalesce.start()
            return
        self._view.set_measurement(None, self.tr("Scope measurement failed."))
        self._update_status(self.tr("Scope measurement failed."))

    def _on_kind_changed(self, index: int) -> None:
        self._view.set_kind(self.current_kind())
        self._update_status(self._status.text())

    def _update_status(self, text: str) -> None:
        self._status.setText(text)

    def showEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        self._visible_requested = True
        self._update_status(self.tr("Waiting for a fresh Program frame."))
        super().showEvent(event)
        if self._cached_frame is not None:
            cached_image, cached_text, cached_generation = self._cached_frame
            self.consider_frame(
                cached_image, cached_text, generation=cached_generation
            )

    def hideEvent(self, event: object) -> None:  # noqa: N802 - Qt override
        self._visible_requested = False
        self.invalidate(self.tr("Hidden"))
        super().hideEvent(event)
