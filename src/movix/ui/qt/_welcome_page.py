"""Private Welcome projection for the Qt product shell."""

from __future__ import annotations

import math
from typing import NamedTuple, Sequence

from PySide6.QtCore import (
    QEvent,
    QEasingCurve,
    QPointF,
    QRectF,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QGradient,
    QLinearGradient,
    QPainterPath,
    QRegion,
)
from PySide6.QtWidgets import (
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class _WelcomeActionVisual(QWidget):
    """Presentation layer for one real Welcome QPushButton."""

    _ANIMATION_MS = 210
    _CORNER_RADIUS = 6.0
    _MAX_FRONT_SLANT = 12.0
    _SOFT_EDGE_WIDTH = 32.0
    _MINIMUM_HEIGHT = 48

    def __init__(self, label: str, object_name: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-welcome-action-visual")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumHeight(self._MINIMUM_HEIGHT)

        self.button = QPushButton(label, self)
        self.button.setObjectName(object_name)
        self.button.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.button.setMinimumHeight(self._MINIMUM_HEIGHT)
        self.button.installEventFilter(self)

        self._hover_overlay = QWidget(self)
        self._hover_overlay.setObjectName("movix-welcome-hover-overlay")
        self._hover_overlay.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._hover_overlay.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._hover_overlay.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )
        self._hover_opacity_effect = QGraphicsOpacityEffect(self._hover_overlay)
        self._hover_opacity_effect.setOpacity(1.0)
        self._hover_overlay.setGraphicsEffect(self._hover_opacity_effect)
        self._opaque_mask_color = QColor(0, 0, 0, 255)
        self._transparent_mask_color = QColor(0, 0, 0, 0)
        self._no_opacity_mask = QBrush(Qt.BrushStyle.NoBrush)

        self._pressed_overlay = QWidget(self)
        self._pressed_overlay.setObjectName("movix-welcome-pressed-overlay")
        self._pressed_overlay.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground,
            True,
        )
        self._pressed_overlay.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pressed_overlay.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )

        self._hover_progress = 0.0
        self._hovered = False
        self._hover_animation = QVariantAnimation(self)
        self._hover_animation.setDuration(self._ANIMATION_MS)
        self._hover_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_animation.valueChanged.connect(self._set_hover_progress)
        self.button.pressed.connect(self._show_pressed)
        self.button.released.connect(self._hide_pressed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.button)
        self.button.raise_()
        self._reset_visual_state()

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if watched is self.button:
            event_type = event.type()
            if event_type in (QEvent.Type.Enter, QEvent.Type.HoverEnter):
                self._hovered = True
                self._start_hover_animation(True)
            elif event_type in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
                self._hovered = False
                self._start_hover_animation(False)
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_overlay_geometry()

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if (
            event.type() is QEvent.Type.DevicePixelRatioChange
            and hasattr(self, "_hover_opacity_effect")
        ):
            self._update_hover_opacity_mask()
        return handled

    def _start_hover_animation(self, forward: bool) -> None:
        if not self.button.isEnabled():
            self._reset_visual_state()
            return
        target = 1.0 if forward else 0.0
        if self._hover_progress == target:
            self._set_hover_progress(target)
            return
        self._hover_animation.stop()
        self._hover_animation.setStartValue(self._hover_progress)
        self._hover_animation.setEndValue(target)
        self._hover_animation.start()

    def _set_hover_progress(self, value: object) -> None:
        self._hover_progress = max(0.0, min(1.0, float(value)))
        self._update_hover_opacity_mask()

    def _show_pressed(self) -> None:
        if not self.button.isEnabled():
            self._reset_visual_state()
            return
        self._hover_animation.stop()
        self._hover_opacity_effect.setOpacityMask(self._no_opacity_mask)
        self._hover_overlay.hide()
        self._pressed_overlay.setGeometry(self.rect())
        self._pressed_overlay.setMask(self._rounded_region())
        self._pressed_overlay.show()
        self.button.raise_()

    def _hide_pressed(self) -> None:
        self._pressed_overlay.hide()
        self._pressed_overlay.clearMask()
        if self.button.isEnabled() and self._hovered:
            self._start_hover_animation(True)
        else:
            self._reset_visual_state()

    def project_action_state(self, *, enabled: bool, visible: bool) -> None:
        if enabled:
            self.setEnabled(True)
            self.button.setEnabled(True)
        else:
            self._reset_visual_state()
            self.button.setEnabled(False)
            self.setEnabled(False)
        self.setVisible(visible)

    def _reset_visual_state(self) -> None:
        self._hover_animation.stop()
        self._hover_progress = 0.0
        self._hover_overlay.hide()
        self._hover_opacity_effect.setOpacityMask(self._no_opacity_mask)
        self._pressed_overlay.hide()
        self._pressed_overlay.clearMask()
        self._update_overlay_geometry()

    def _rounded_region(self) -> QRegion:
        if self.width() <= 0 or self.height() <= 0:
            return QRegion()
        path = QPainterPath()
        # Over-cover the QSS antialias fringe; each overlay still paints its
        # own matching 6px radius, so no rectangular corner can escape.
        path.addRoundedRect(
            QRectF(-1.0, -1.0, float(self.width() + 2), float(self.height() + 2)),
            self._CORNER_RADIUS,
            self._CORNER_RADIUS,
        )
        return QRegion(path.toFillPolygon().toPolygon())

    def _hover_front_positions(self) -> tuple[float, float]:
        advance = self._hover_progress * self.width()
        slant = min(self._MAX_FRONT_SLANT, self.height() / 3.0)
        top = advance + slant / 2.0
        bottom = advance - slant / 2.0
        return top, bottom

    def _hover_mask_gradient(self) -> QLinearGradient | None:
        if (
            self._hover_progress <= 0.0
            or self._hover_progress >= 1.0
            or self.width() <= 0
            or self.height() <= 0
        ):
            return None

        slant = min(self._MAX_FRONT_SLANT, self.height() / 3.0)
        normal_length = math.hypot(float(self.height()), slant)
        normal_x = self.height() / normal_length
        normal_y = slant / normal_length
        center = QPointF(
            self._hover_progress * self.width(),
            self.height() / 2.0,
        )
        half_edge = self._SOFT_EDGE_WIDTH / 2.0
        offset = QPointF(normal_x * half_edge, normal_y * half_edge)
        gradient = QLinearGradient(center - offset, center + offset)
        gradient.setCoordinateMode(QGradient.CoordinateMode.LogicalMode)
        gradient.setColorAt(0.0, self._opaque_mask_color)
        gradient.setColorAt(1.0, self._transparent_mask_color)
        return gradient

    def _update_hover_opacity_mask(self) -> None:
        if (
            not self.isEnabled()
            or self._hover_progress <= 0.0
            or self._pressed_overlay.isVisible()
        ):
            self._hover_opacity_effect.setOpacityMask(self._no_opacity_mask)
            self._hover_overlay.hide()
            return
        gradient = self._hover_mask_gradient()
        if gradient is None:
            self._hover_opacity_effect.setOpacityMask(self._no_opacity_mask)
        else:
            self._hover_opacity_effect.setOpacityMask(QBrush(gradient))
        self._hover_overlay.show()

    def _update_overlay_geometry(self) -> None:
        self._hover_overlay.setGeometry(self.rect())
        self._update_hover_opacity_mask()
        if self._pressed_overlay.isVisible():
            self._pressed_overlay.setGeometry(self.rect())
            self._pressed_overlay.setMask(self._rounded_region())
        self._hover_overlay.raise_()
        if self._pressed_overlay.isVisible():
            self._pressed_overlay.raise_()
        self.button.raise_()


class _WelcomeRecoveryEntry(NamedTuple):
    """One projection row of a recoverable Project source chain."""

    candidate_id: str
    title: str
    detail: str


class _WelcomeRecoverySection(QWidget):
    """Visible-only recovery entry, separated from New and Open."""

    recover_requested = Signal(str)
    manage_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-welcome-recovery-section")
        heading = QLabel(self.tr("Recover unsaved work"), self)
        heading.setObjectName("movix-welcome-recovery-heading")
        self.summary = QLabel("", self)
        self.summary.setObjectName("movix-welcome-recovery-summary")
        self.summary.setWordWrap(True)
        self.list = QListWidget(self)
        self.list.setObjectName("movix-welcome-recovery-list")
        self.list.setAccessibleName(self.tr("Recovery candidates"))
        self.list.setMaximumHeight(132)
        self.list.itemActivated.connect(self._activate_item)
        self.list.itemDoubleClicked.connect(self._activate_item)
        self.manage_button = QPushButton(self.tr("Review recovery candidates…"), self)
        self.manage_button.setObjectName("movix-welcome-recovery-manage")
        self.manage_button.setAutoDefault(False)
        self.manage_button.clicked.connect(self.manage_requested.emit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(heading)
        layout.addWidget(self.summary)
        layout.addWidget(self.list)
        layout.addWidget(self.manage_button)
        self.setVisible(False)

    def project(self, entries: Sequence[_WelcomeRecoveryEntry], *, summary: str) -> None:
        self.list.clear()
        for entry in entries:
            item = QListWidgetItem(f"{entry.title} · {entry.detail}")
            item.setData(Qt.ItemDataRole.UserRole, entry.candidate_id)
            item.setToolTip(entry.detail)
            self.list.addItem(item)
        self.summary.setText(summary)
        self.setVisible(bool(entries))

    def _activate_item(self, item: QListWidgetItem) -> None:
        value = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(value, str) and value:
            self.recover_requested.emit(value)


class _WelcomeRecentSection(QWidget):
    """Recent projects, kept separate from the recovery candidates."""

    open_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-welcome-recent-section")
        heading = QLabel(self.tr("Recent projects"), self)
        heading.setObjectName("movix-welcome-recent-heading")
        self.summary = QLabel("", self)
        self.summary.setObjectName("movix-welcome-recent-summary")
        self.summary.setWordWrap(True)
        self.list = QListWidget(self)
        self.list.setObjectName("movix-welcome-recent-list")
        self.list.setAccessibleName(self.tr("Recent projects"))
        self.list.setMaximumHeight(168)
        self.list.itemActivated.connect(self._activate_item)
        self.list.itemDoubleClicked.connect(self._activate_item)
        self.list.currentItemChanged.connect(self._sync_remove_state)
        self.remove_button = QPushButton(self.tr("Remove from list"), self)
        self.remove_button.setObjectName("movix-welcome-recent-remove")
        self.remove_button.setAutoDefault(False)
        self.remove_button.setEnabled(False)
        self.remove_button.clicked.connect(self._remove_current)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(heading)
        layout.addWidget(self.summary)
        layout.addWidget(self.list)
        layout.addWidget(self.remove_button)
        self.setVisible(False)

    def project(self, rows: Sequence[tuple[str, str, str]], *, summary: str) -> None:
        """Project ``(path, label, tooltip)`` rows without owning them."""

        current = self.list.currentItem()
        selected = (
            None
            if current is None
            else current.data(Qt.ItemDataRole.UserRole)
        )
        self.list.clear()
        for path, label, tooltip in rows:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(tooltip)
            self.list.addItem(item)
            if selected is not None and path == selected:
                self.list.setCurrentItem(item)
        self.summary.setText(summary)
        self.setVisible(bool(rows))
        self._sync_remove_state()

    def _sync_remove_state(self, *_args: object) -> None:
        self.remove_button.setEnabled(self.list.currentItem() is not None)

    def _activate_item(self, item: QListWidgetItem) -> None:
        value = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(value, str) and value:
            self.open_requested.emit(value)

    def _remove_current(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        value = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(value, str) and value:
            self.remove_requested.emit(value)


class _WelcomePage(QWidget):
    """A presentation-only page backed by the shell's existing actions."""

    recovery_recover_requested = Signal(str)
    recovery_manage_requested = Signal()
    recent_open_requested = Signal(str)
    recent_remove_requested = Signal(str)

    def __init__(self, new_action: QAction, open_action: QAction, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-welcome-page")
        self.setAccessibleName(self.tr("Movix Welcome"))

        self._new_action = new_action
        self._open_action = open_action

        title = QLabel("Movix", self)
        title.setObjectName("movix-welcome-title")
        description = QLabel(
            self.tr("Create a new project or open an existing one"), self
        )
        description.setWordWrap(True)

        self._new_visual = _WelcomeActionVisual(
            self.tr("New Project"), "movix-welcome-new", self
        )
        self.new_button = self._new_visual.button
        self.new_button.setAccessibleName(self.tr("New Project"))
        self.new_button.clicked.connect(self._new_action.trigger)

        self._open_visual = _WelcomeActionVisual(
            self.tr("Open Project"),
            "movix-welcome-open",
            self,
        )
        self.open_button = self._open_visual.button
        self.open_button.setAccessibleName(self.tr("Open Project"))
        self.open_button.clicked.connect(self._open_action.trigger)

        self.recent_section = _WelcomeRecentSection(self)
        self.recent_section.open_requested.connect(self.recent_open_requested.emit)
        self.recent_section.remove_requested.connect(
            self.recent_remove_requested.emit
        )

        self.recovery_section = _WelcomeRecoverySection(self)
        self.recovery_section.recover_requested.connect(
            self.recovery_recover_requested.emit
        )
        self.recovery_section.manage_requested.connect(
            self.recovery_manage_requested.emit
        )

        self.feedback = QLabel("", self)
        self.feedback.setObjectName("movix-welcome-feedback")
        self.feedback.setAccessibleName(self.tr("Welcome feedback"))
        self.feedback.setWordWrap(True)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)

        buttons = QHBoxLayout()
        buttons.addWidget(self._new_visual)
        buttons.addWidget(self._open_visual)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addLayout(buttons)
        layout.addWidget(self.recent_section)
        layout.addWidget(self.recovery_section)
        layout.addWidget(self.feedback)
        layout.addStretch(1)

        self.setTabOrder(self.new_button, self.open_button)
        self.setTabOrder(self.open_button, self.recent_section.list)
        self.setTabOrder(self.recent_section.list, self.recent_section.remove_button)
        self.setTabOrder(
            self.recent_section.remove_button,
            self.recovery_section.list,
        )
        self.setTabOrder(
            self.recovery_section.list,
            self.recovery_section.manage_button,
        )
        new_action.changed.connect(self._sync_action_state)
        open_action.changed.connect(self._sync_action_state)
        self._sync_action_state()

    def project_recovery(
        self,
        entries: Sequence[_WelcomeRecoveryEntry],
        *,
        summary: str,
    ) -> None:
        """Publish the recovery projection owned by the recovery owner."""
        self.recovery_section.project(entries, summary=summary)

    def project_recent(
        self,
        rows: Sequence[tuple[str, str, str]],
        *,
        summary: str,
    ) -> None:
        """Publish the recent-list projection owned by UI preferences."""
        self.recent_section.project(rows, summary=summary)

    def _sync_action_state(self) -> None:
        for visual, action in (
            (self._new_visual, self._new_action),
            (self._open_visual, self._open_action),
        ):
            visual.project_action_state(
                enabled=action.isEnabled(),
                visible=action.isVisible(),
            )
            button = visual.button
            button.setToolTip(action.toolTip())
            button.setStatusTip(action.statusTip())

    def focus_primary_action(self) -> None:
        self.new_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def focus_open_action(self) -> None:
        self.open_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def set_feedback(self, text: str) -> None:
        self.feedback.setText(text)

    def clear_feedback(self) -> None:
        self.feedback.clear()
