"""Private per-tab Media Panel projection and observation runtime."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

try:
    from PySide6.QtCore import (
        QCoreApplication,
        QObject,
        QPoint,
        QRect,
        QSignalBlocker,
        QSize,
        Qt,
        Signal,
        Slot,
    )
    from PySide6.QtGui import QAction, QFont, QIcon, QImage, QPainter
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QApplication,
        QHBoxLayout,
        QLabel,
        QListWidget,
        QListWidgetItem,
        QSizePolicy,
        QStyle,
        QStyledItemDelegate,
        QStyleOptionViewItem,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Media Panel."
        ) from error
    raise

from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    Project,
    VideoStream,
)
from movix.media import (
    AssetMediaObservation,
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaBaselineChanged,
    MediaBaselineMatch,
    MediaComparisonPurpose,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationBatchSubscription,
    MediaObservationDelivery,
    MediaObservationFailure,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaObservationReason,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
    REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION,
    RepresentativeThumbnailArtifact,
    RepresentativeThumbnailDelivery,
    RepresentativeThumbnailLifecycle,
    RepresentativeThumbnailOwner,
    RepresentativeThumbnailRequest,
    RepresentativeThumbnailState,
    compare_media_revision_signatures,
)


_PROJECTION_ROLE = int(Qt.ItemDataRole.UserRole)
_THUMBNAIL_DISPLAY_WIDTH = 72
_THUMBNAIL_DISPLAY_HEIGHT = 48
_MEDIA_PANEL_ROW_HEIGHT = 84


@dataclass(frozen=True, slots=True)
class _MediaPanelAssetProjection:
    """Frozen presentation-only Asset state for one panel runtime."""

    asset_id: str
    name: str
    path_disambiguator: str
    full_path: str
    stream_summary: str
    stream_identity_summary: str
    duration_summary: str
    status_token: str
    status_text: str
    recovery_text: str
    placeholder_token: str
    thumbnail_state: str
    thumbnail_text: str
    thumbnail_artifact: RepresentativeThumbnailArtifact | None


@dataclass(frozen=True, slots=True)
class _MediaPanelObservationPlan:
    """Exact frozen request set and UI scope for one observation attempt."""

    scope: MediaObservationScope
    request: MediaObservationBatchRequest
    asset_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _MediaPanelAcceptanceGate:
    """Correlation required before a queued owner delivery may update the panel."""

    generation: int
    plan: _MediaPanelObservationPlan
    subscription_id: str


@dataclass(frozen=True, slots=True)
class _MediaPanelThumbnailGate:
    """Correlation required before a thumbnail delivery may update the panel."""

    generation: int
    request: RepresentativeThumbnailRequest
    subscription_id: str


@dataclass(frozen=True, slots=True)
class _MediaPanelObservedResult:
    """One terminal owner result cached by the per-tab runtime only."""

    observation: AssetMediaObservation | None
    failure: MediaObservationFailure | None


class _MediaPanelSignals(QObject):
    """Queued owner delivery carrier owned by one Media Panel runtime."""

    delivery = Signal(object)
    thumbnail_delivery = Signal(object)


class _MediaPanelItemDelegate(QStyledItemDelegate):
    """Draw dense rows with real Unicode-aware Qt elision, including CJK text."""

    _NAME_HEIGHT = 20

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index,
    ) -> None:
        projection = index.data(_PROJECTION_ROLE)
        if not isinstance(projection, _MediaPanelAssetProjection):
            super().paint(painter, option, index)
            return
        option_copy = QStyleOptionViewItem(option)
        option_copy.text = ""
        option.widget.style().drawControl(
            QStyle.ControlElement.CE_ItemViewItem,
            option_copy,
            painter,
            option.widget,
        )
        thumbnail_rect = QRect(
            option.rect.left() + 8,
            option.rect.top() + 18,
            _THUMBNAIL_DISPLAY_WIDTH,
            _THUMBNAIL_DISPLAY_HEIGHT,
        )
        image = _thumbnail_image(projection.thumbnail_artifact)
        if image is None:
            _icon_for_placeholder(
                option.widget,
                projection.placeholder_token,
            ).paint(painter, thumbnail_rect)
        else:
            scaled = image.scaled(
                thumbnail_rect.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            image_rect = QRect(
                thumbnail_rect.left()
                + (thumbnail_rect.width() - scaled.width()) // 2,
                thumbnail_rect.top()
                + (thumbnail_rect.height() - scaled.height()) // 2,
                scaled.width(),
                scaled.height(),
            )
            painter.drawImage(image_rect, scaled)
        status_rect = QRect(
            option.rect.left() + 84,
            option.rect.bottom() - 23,
            16,
            16,
        )
        _icon_for_status(option.widget, projection.status_token).paint(
            painter,
            status_rect,
        )
        text_rect = option.rect.adjusted(108, 10, -8, -6)
        primary_font = QFont(option.font)
        primary_font.setWeight(QFont.Weight.DemiBold)
        metrics = option.fontMetrics
        primary_metrics = option.fontMetrics
        painter.save()
        painter.setFont(primary_font)
        painter.setPen(option.palette.text().color())
        painter.drawText(
            text_rect.left(),
            text_rect.top() + self._NAME_HEIGHT - 4,
            primary_metrics.elidedText(
                projection.name,
                Qt.TextElideMode.ElideRight,
                text_rect.width(),
            ),
        )
        secondary = _row_secondary_text(projection)
        painter.setFont(option.font)
        painter.setPen(option.palette.mid().color())
        painter.drawText(
            text_rect.left(),
            text_rect.top() + self._NAME_HEIGHT + 14,
            metrics.elidedText(
                secondary,
                Qt.TextElideMode.ElideRight,
                text_rect.width(),
            ),
        )
        painter.drawText(
            text_rect.left(),
            text_rect.bottom() - 3,
            metrics.elidedText(
                _row_status_text(projection),
                Qt.TextElideMode.ElideRight,
                text_rect.width(),
            ),
        )
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        del option, index
        return QSize(0, _MEDIA_PANEL_ROW_HEIGHT)


class _MediaAssetListWidget(QListWidget):
    """Asset list that reports one cross-control pointer drag as user intent.

    The list only states which committed Asset the user pressed and where the
    pointer is; placement, track matching, source range, and A/V pairing stay in
    the app/Timeline owners. It never starts a ``QDrag`` and never mutates the
    Project, so the same real press/move/release path is observable in tests.
    """

    drag_started = Signal(str)
    drag_moved = Signal(object)
    drag_released = Signal(object)
    drag_cancelled = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pressed_asset_id: str | None = None
        self._pressed_position: QPoint | None = None
        self._dragging = False

    def dragging(self) -> bool:
        return self._dragging

    def mousePressEvent(self, event: object) -> None:
        super().mousePressEvent(event)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        item = self.itemAt(event.position().toPoint())
        projection = None if item is None else item.data(_PROJECTION_ROLE)
        self._pressed_asset_id = (
            projection.asset_id
            if isinstance(projection, _MediaPanelAssetProjection)
            else None
        )
        self._pressed_position = event.position().toPoint()
        self._dragging = False

    def mouseMoveEvent(self, event: object) -> None:
        super().mouseMoveEvent(event)
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        if self._pressed_asset_id is None or self._pressed_position is None:
            return
        if not self._dragging:
            distance = (event.position().toPoint() - self._pressed_position)
            if distance.manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            self.drag_started.emit(self._pressed_asset_id)
        self.drag_moved.emit(event.globalPosition())

    def mouseReleaseEvent(self, event: object) -> None:
        dragging = self._dragging
        asset_id = self._pressed_asset_id
        super().mouseReleaseEvent(event)
        self._pressed_asset_id = None
        self._pressed_position = None
        self._dragging = False
        if not dragging or asset_id is None:
            return
        if event.button() != Qt.MouseButton.LeftButton:
            self.drag_cancelled.emit()
            return
        self.drag_released.emit(event.globalPosition())

    def keyPressEvent(self, event: object) -> None:
        if (
            self._dragging
            and event.key() == int(Qt.Key.Key_Escape)
        ):
            self._pressed_asset_id = None
            self._pressed_position = None
            self._dragging = False
            self.drag_cancelled.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _WorkspaceMediaPanel(QWidget):
    """Widget-only view of immutable Media projection rows and emitted intents."""

    selection_intended = Signal(str)
    asset_activated = Signal(str)
    recheck_requested = Signal(str)
    relink_requested = Signal(str)
    replace_requested = Signal(str)
    reselect_streams_requested = Signal(str)

    def __init__(self, import_action: QAction, parent: QWidget) -> None:
        super().__init__(parent)
        if not isinstance(import_action, QAction):
            raise TypeError("import_action must be a QAction")
        self.setObjectName("movix-media-panel")
        self._projections: tuple[_MediaPanelAssetProjection, ...] = ()

        self._toolbar = QWidget(self)
        self._toolbar.setObjectName("movix-media-panel-toolbar")
        import_button = QToolButton(self._toolbar)
        import_button.setObjectName("movix-media-panel-import")
        import_button.setDefaultAction(import_action)
        import_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        import_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        import_button.setAccessibleName(_action_label(import_action))
        self._summary = QLabel(self._toolbar)
        self._summary.setObjectName("movix-media-panel-summary")
        self._summary.setText(self.tr("No media assets yet."))
        self._recheck_button = QToolButton(self._toolbar)
        self._recheck_button.setObjectName("movix-media-panel-recheck")
        self._recheck_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
        )
        self._recheck_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        self._recheck_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._recheck_button.setToolTip(self.tr("Recheck selected media"))
        self._recheck_button.setStatusTip(self.tr("Recheck selected media"))
        self._recheck_button.setAccessibleName(self.tr("Recheck selected media"))
        self._recheck_button.setEnabled(False)
        self._recheck_button.clicked.connect(self._emit_recheck)
        self._relink_button = QToolButton(self._toolbar)
        self._relink_button.setObjectName("movix-media-panel-relink")
        self._relink_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogOpenButton)
        )
        self._relink_button.setText(self.tr("Relink…"))
        self._relink_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._relink_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._relink_button.setToolTip(self.tr("Relink selected media"))
        self._relink_button.setStatusTip(self.tr("Relink selected media"))
        self._relink_button.setAccessibleName(self.tr("Relink selected media"))
        self._relink_button.setEnabled(False)
        self._relink_button.clicked.connect(self._emit_relink)
        self._replace_button = QToolButton(self._toolbar)
        self._replace_button.setObjectName("movix-media-panel-replace")
        self._replace_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton)
        )
        self._replace_button.setText(self.tr("Replace Media…"))
        self._replace_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._replace_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._replace_button.setToolTip(self.tr("Replace selected media content"))
        self._replace_button.setStatusTip(
            self.tr("Replace selected media content")
        )
        self._replace_button.setAccessibleName(
            self.tr("Replace selected media content")
        )
        self._replace_button.setEnabled(False)
        self._replace_button.clicked.connect(self._emit_replace)
        self._reselect_button = QToolButton(self._toolbar)
        self._reselect_button.setObjectName("movix-media-panel-reselect-streams")
        self._reselect_button.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload)
        )
        self._reselect_button.setText(self.tr("Reselect Streams…"))
        self._reselect_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._reselect_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._reselect_button.setToolTip(
            self.tr("Choose physical Streams for the selected Asset")
        )
        self._reselect_button.setStatusTip(
            self.tr("Choose physical Streams for the selected Asset")
        )
        self._reselect_button.setAccessibleName(
            self.tr("Choose physical Streams for the selected Asset")
        )
        self._reselect_button.setEnabled(False)
        self._reselect_button.clicked.connect(self._emit_reselect_streams)
        toolbar_layout = QHBoxLayout(self._toolbar)
        toolbar_layout.setContentsMargins(8, 6, 8, 4)
        toolbar_layout.setSpacing(4)
        toolbar_layout.addWidget(import_button)
        toolbar_layout.addStretch(1)
        toolbar_layout.addWidget(self._summary)
        toolbar_layout.addWidget(self._relink_button)
        toolbar_layout.addWidget(self._replace_button)
        toolbar_layout.addWidget(self._reselect_button)
        toolbar_layout.addWidget(self._recheck_button)

        self._empty_page = QWidget(self)
        self._empty_page.setObjectName("movix-media-panel-empty")
        empty_title = QLabel(self.tr("No media assets yet."), self._empty_page)
        empty_title.setObjectName("movix-media-panel-empty-title")
        empty_title.setWordWrap(True)
        empty_action = QToolButton(self._empty_page)
        empty_action.setObjectName("movix-media-panel-empty-import")
        empty_action.setDefaultAction(import_action)
        empty_action.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        empty_action.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        empty_layout = QVBoxLayout(self._empty_page)
        empty_layout.setContentsMargins(12, 16, 12, 16)
        empty_layout.setSpacing(8)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_action, 0, Qt.AlignmentFlag.AlignLeft)
        empty_layout.addStretch(1)

        self._list = _MediaAssetListWidget(self)
        self._list.setObjectName("movix-media-asset-list")
        self._list.setItemDelegate(_MediaPanelItemDelegate(self._list))
        self._list.setUniformItemSizes(True)
        self._list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self._list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._list.currentItemChanged.connect(self._selection_changed)
        self._list.itemActivated.connect(self._on_item_activated)
        self._list.itemDoubleClicked.connect(self._on_item_activated)
        self._details = QLabel(self)
        self._details.setObjectName("movix-media-asset-details")
        self._details.setWordWrap(True)
        self._details.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._details.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Minimum,
        )
        self._list_page = QWidget(self)
        list_layout = QVBoxLayout(self._list_page)
        list_layout.setContentsMargins(0, 0, 0, 6)
        list_layout.setSpacing(6)
        list_layout.addWidget(self._list, 1)
        list_layout.addWidget(self._details)

        self._content = QWidget(self)
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self._toolbar)
        content_layout.addWidget(self._empty_page, 1)
        content_layout.addWidget(self._list_page, 1)
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._content)
        self._show_empty()

    @property
    def projections(self) -> tuple[_MediaPanelAssetProjection, ...]:
        return self._projections

    @property
    def asset_list(self) -> _MediaAssetListWidget:
        return self._list

    def set_projections(
        self,
        projections: tuple[_MediaPanelAssetProjection, ...],
        *,
        selected_asset_id: str | None,
    ) -> None:
        self._projections = projections
        with QSignalBlocker(self._list):
            self._list.clear()
            for projection in projections:
                item = QListWidgetItem(projection.name)
                item.setData(_PROJECTION_ROLE, projection)
                item.setToolTip(projection.full_path)
                item.setData(
                    Qt.ItemDataRole.AccessibleTextRole,
                    _accessible_row_text(projection),
                )
                self._list.addItem(item)
                if projection.asset_id == selected_asset_id:
                    self._list.setCurrentItem(item)
        if not projections:
            self._show_empty()
            return
        self._list_page.show()
        self._empty_page.hide()
        self._summary.setText(_panel_summary_text(projections))
        self._update_details()

    def _show_empty(self) -> None:
        self._empty_page.show()
        self._list_page.hide()
        self._details.clear()
        self._summary.setText(self.tr("No media assets yet."))
        self._relink_button.setEnabled(False)
        self._replace_button.setEnabled(False)
        self._reselect_button.setEnabled(False)
        self._recheck_button.setEnabled(False)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        projection = item.data(_PROJECTION_ROLE)
        if isinstance(projection, _MediaPanelAssetProjection):
            self.asset_activated.emit(projection.asset_id)

    def _selection_changed(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        projection = (
            None if current is None else current.data(_PROJECTION_ROLE)
        )
        self._update_details()
        if isinstance(projection, _MediaPanelAssetProjection):
            self.selection_intended.emit(projection.asset_id)

    def _update_details(self) -> None:
        projection = _selected_projection(self._list)
        if projection is None:
            self._details.clear()
            self._relink_button.setEnabled(False)
            self._replace_button.setEnabled(False)
            self._reselect_button.setEnabled(False)
            self._recheck_button.setEnabled(False)
            return
        detail = "\n".join(
            (
                projection.stream_summary,
                projection.stream_identity_summary,
                projection.duration_summary,
                projection.status_text,
                projection.thumbnail_text,
                projection.recovery_text,
                projection.full_path,
            )
        )
        self._details.setText(detail)
        self._details.setToolTip(projection.full_path)
        self._recheck_button.setEnabled(
            projection.status_token != "checking"
        )
        self._relink_button.setEnabled(
            projection.status_token != "checking"
        )
        self._replace_button.setEnabled(
            projection.status_token == "changed"
        )
        self._reselect_button.setEnabled(
            projection.status_token != "checking"
        )

    def _emit_recheck(self) -> None:
        projection = _selected_projection(self._list)
        if projection is not None:
            self.recheck_requested.emit(projection.asset_id)

    def _emit_relink(self) -> None:
        projection = _selected_projection(self._list)
        if projection is not None:
            self.relink_requested.emit(projection.asset_id)

    def _emit_replace(self) -> None:
        projection = _selected_projection(self._list)
        if projection is not None and projection.status_token == "changed":
            self.replace_requested.emit(projection.asset_id)

    def _emit_reselect_streams(self) -> None:
        projection = _selected_projection(self._list)
        if projection is not None and projection.status_token != "checking":
            self.reselect_streams_requested.emit(projection.asset_id)


class _WorkspaceMediaPanelRuntime(QWidget):
    """Per-tab runtime owning selection and frozen observation projections."""

    def __init__(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project: Project,
        project_revision: int,
        session: object,
        observation_owner: MediaObservationOwner,
        import_action: QAction,
        parent: QWidget,
        thumbnail_owner: RepresentativeThumbnailOwner | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if not isinstance(observation_owner, MediaObservationOwner):
            raise TypeError("observation_owner must be a MediaObservationOwner")
        if thumbnail_owner is None:
            thumbnail_owner = RepresentativeThumbnailOwner()
            owns_thumbnail_owner = True
        else:
            owns_thumbnail_owner = False
        if not isinstance(thumbnail_owner, RepresentativeThumbnailOwner):
            raise TypeError(
                "thumbnail_owner must be a RepresentativeThumbnailOwner"
            )
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = _revision(
            runtime_generation,
            "runtime_generation",
        )
        self._project = project
        self._project_revision = _revision(project_revision, "project_revision")
        self._session = session
        self._observation_owner = observation_owner
        self._thumbnail_owner = thumbnail_owner
        self._owns_thumbnail_owner = owns_thumbnail_owner
        self.panel = _WorkspaceMediaPanel(import_action, self)
        panel_layout = QVBoxLayout(self)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(0)
        panel_layout.addWidget(self.panel)
        self._signals = _MediaPanelSignals(self)
        self._signals.delivery.connect(
            self._accept_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.thumbnail_delivery.connect(
            self._accept_thumbnail_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._closed = False
        self._suspended = False
        self._generation = 0
        self._last_plan: _MediaPanelObservationPlan | None = None
        self._subscriptions: dict[str, MediaObservationBatchSubscription] = {}
        self._gates: dict[str, _MediaPanelAcceptanceGate] = {}
        self._thumbnail_subscriptions: dict[
            str,
        ] = {}
        self._thumbnail_gates: dict[str, _MediaPanelThumbnailGate] = {}
        self._thumbnail_states: dict[str, RepresentativeThumbnailState] = {}
        self._thumbnail_artifacts: dict[
            str, RepresentativeThumbnailArtifact
        ] = {}
        self._checking_asset_ids: set[str] = set()
        self._observed_results: dict[str, _MediaPanelObservedResult] = {}
        self._cancelled_asset_ids: set[str] = set()
        self._selected_asset_id: str | None = None
        self._rows: dict[str, _MediaPanelAssetProjection] = {}
        self.panel.selection_intended.connect(self.select_asset)
        self.panel.recheck_requested.connect(self.recheck_selected)
        self._start(project, self._project_revision)

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def subscription(self) -> MediaObservationBatchSubscription | None:
        return next(iter(self._subscriptions.values()), None)

    @property
    def thumbnail_subscription(self):
        return next(iter(self._thumbnail_subscriptions.values()), None)

    @property
    def plan(self) -> _MediaPanelObservationPlan | None:
        return self._last_plan

    @property
    def selected_asset_id(self) -> str | None:
        return self._selected_asset_id

    @property
    def is_suspended(self) -> bool:
        return self._suspended

    def refresh_project(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Media Panel runtime is closed")
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if project.id != self._project.id:
            raise ValueError("Media Panel Project identity cannot change")
        self._project = project
        self._project_revision = _revision(project_revision, "project_revision")
        self._observed_results.clear()
        self._cancelled_asset_ids.clear()
        self._thumbnail_states.clear()
        self._thumbnail_artifacts.clear()
        self._start(project, self._project_revision)

    def resume(self) -> None:
        """Restart a suspended observation after the exact tab becomes ready."""

        if self._closed or not self._suspended:
            return
        try:
            current = self._session.observe()
        except (RuntimeError, ValueError):
            return
        project = current.project
        state = current.state
        if not isinstance(project, Project):
            return
        if (
            project.id != self._project.id
            or state.session_id != self._session_id
            or state.project_revision != self._project_revision
        ):
            return
        self._start(project, self._project_revision)

    @Slot(str)
    def select_asset(self, asset_id: str) -> None:
        if self._closed or asset_id not in self._rows:
            return
        self._selected_asset_id = asset_id

    @Slot(str)
    def recheck_selected(self, asset_id: str) -> None:
        if self._closed or asset_id != self._selected_asset_id:
            return
        try:
            observation = self._session.observe()
            project = observation.project
            state = observation.state
        except (RuntimeError, ValueError):
            return
        if not isinstance(project, Project):
            return
        if (
            project.id != self._project.id
            or state.session_id != self._session_id
            or state.project_revision != self._project_revision
        ):
            return
        if asset_id not in {asset.id for asset in project.assets}:
            return
        self._project = project
        self._start(
            project,
            self._project_revision,
            asset_ids=(asset_id,),
            replace_all=False,
        )

    def revoke(self, *, stale: bool = True) -> None:
        if self._closed and not self._subscriptions:
            return
        self._generation += 1
        self._suspended = stale
        self._stop_active_batches(stale=stale, record_cancellation=True)
        self._stop_active_thumbnails(stale=stale)
        self._thumbnail_artifacts.clear()
        self._thumbnail_states = {
            asset.id: RepresentativeThumbnailState.STALE
            for asset in self._project.assets
        }
        self._last_plan = None
        self._refresh_rows_for_project(self._project)

    def close(self) -> None:
        if self._closed:
            return
        self.revoke(stale=False)
        self._closed = True
        self._suspended = False
        self._rows.clear()
        if self._owns_thumbnail_owner:
            self._thumbnail_owner.close()

    def _start(
        self,
        project: Project,
        project_revision: int,
        *,
        asset_ids: tuple[str, ...] | None = None,
        replace_all: bool = True,
    ) -> None:
        if replace_all:
            self._generation += 1
        generation = self._generation
        self._project = project
        self._project_revision = project_revision
        self._suspended = False
        requested_asset_ids = (
            tuple(asset.id for asset in project.assets)
            if asset_ids is None
            else tuple(asset_ids)
        )
        self._stop_active_batches(
            stale=True,
            record_cancellation=False,
            asset_ids=None if replace_all else set(requested_asset_ids),
        )
        self._stop_active_thumbnails(
            stale=True,
            asset_ids=None if replace_all else set(requested_asset_ids),
        )
        for asset_id in requested_asset_ids:
            self._thumbnail_artifacts.pop(asset_id, None)
            self._thumbnail_states.pop(asset_id, None)
        plans = tuple(
            _build_media_panel_plan(
                project,
                session=self._session,
                tab_id=self._tab_id,
                session_id=self._session_id,
                runtime_id=self._runtime_id,
                runtime_generation=self._runtime_generation,
                project_revision=project_revision,
                asset_ids=(asset_id,),
            )
            for asset_id in requested_asset_ids
        )
        self._last_plan = plans[0] if plans else None
        if replace_all:
            self._checking_asset_ids = set(requested_asset_ids)
        else:
            self._checking_asset_ids.update(requested_asset_ids)
        self._cancelled_asset_ids.difference_update(requested_asset_ids)
        self._refresh_rows_for_project(
            project,
        )
        for plan in plans:
            asset_id = plan.asset_ids[0]
            try:
                subscription = self._observation_owner.subscribe_batch(
                    plan.request,
                    self._signals.delivery.emit,
                )
            except (RuntimeError, ValueError):
                self._checking_asset_ids.discard(asset_id)
                self._cancelled_asset_ids.add(asset_id)
                continue
            if self._closed or generation != self._generation:
                self._observation_owner.mark_batch_stale(subscription)
                continue
            self._subscriptions[subscription.subscription_id] = subscription
            self._gates[subscription.subscription_id] = (
                _MediaPanelAcceptanceGate(
                    generation=generation,
                    plan=plan,
                    subscription_id=subscription.subscription_id,
                )
            )
        self._refresh_rows_for_project(project)

    @Slot(object)
    def _accept_delivery(self, delivery: object) -> None:
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        gate = self._gates.get(delivery.subscription_id)
        subscription = self._subscriptions.get(delivery.subscription_id)
        if gate is None or subscription is None:
            return
        if (
            delivery.subscription_id != gate.subscription_id
            or delivery.request != gate.plan.request
            or delivery.lifecycle
            not in (
                MediaObservationLifecycle.READY,
                MediaObservationLifecycle.FAILED,
            )
            or delivery.revision is None
            or gate.generation != self._generation
        ):
            return
        if not self._current_scope_matches(gate):
            self.revoke(stale=True)
            return
        try:
            members = _validated_members(delivery, gate.plan)
            for asset_id, member in members.items():
                self._observed_results[asset_id] = _MediaPanelObservedResult(
                    observation=member.result,
                    failure=member.failure,
                )
                self._checking_asset_ids.discard(asset_id)
                self._cancelled_asset_ids.discard(asset_id)
                self._start_thumbnail_for_member(
                    asset_id,
                    member,
                    gate.plan.scope,
                )
        except (KeyError, TypeError, ValueError):
            return
        self._subscriptions.pop(delivery.subscription_id, None)
        self._gates.pop(delivery.subscription_id, None)
        self._refresh_rows_for_project(self._project)

    def _start_thumbnail_for_member(
        self,
        asset_id: str,
        member: MediaObservationDelivery,
        scope: MediaObservationScope,
    ) -> None:
        asset = _asset_by_id(self._project, asset_id)
        request = _representative_thumbnail_request(
            asset,
            member,
            scope,
        )
        self._thumbnail_artifacts.pop(asset_id, None)
        if request is None:
            self._thumbnail_states[asset_id] = _thumbnail_state_for_asset(
                asset,
                _status_for_asset(
                    asset,
                    observation=member.result,
                    failure=member.failure,
                    cancelled=False,
                    checking=False,
                )[0],
                observation=member.result,
            )
            return
        self._thumbnail_states[asset_id] = RepresentativeThumbnailState.LOADING
        try:
            subscription = self._thumbnail_owner.subscribe(
                request,
                self._signals.thumbnail_delivery.emit,
            )
        except (RuntimeError, ValueError):
            self._thumbnail_states[asset_id] = (
                RepresentativeThumbnailState.UNSUPPORTED
            )
            return
        if self._closed:
            self._thumbnail_owner.mark_stale(subscription)
            return
        subscription_id = subscription.subscription_id
        self._thumbnail_subscriptions[subscription_id] = subscription
        self._thumbnail_gates[subscription.subscription_id] = (
            _MediaPanelThumbnailGate(
                generation=self._generation,
                request=request,
                subscription_id=subscription.subscription_id,
            )
        )

    @Slot(object)
    def _accept_thumbnail_delivery(self, delivery: object) -> None:
        if not isinstance(delivery, RepresentativeThumbnailDelivery):
            return
        gate = self._thumbnail_gates.get(delivery.subscription_id)
        subscription = self._thumbnail_subscriptions.get(
            delivery.subscription_id
        )
        if gate is None or subscription is None:
            return
        if (
            delivery.subscription_id != gate.subscription_id
            or delivery.request != gate.request
            or delivery.lifecycle
            not in (
                RepresentativeThumbnailLifecycle.READY,
                RepresentativeThumbnailLifecycle.FAILED,
            )
            or gate.generation != self._generation
        ):
            return
        if not self._current_thumbnail_scope_matches(gate):
            self._thumbnail_subscriptions.pop(delivery.subscription_id, None)
            self._thumbnail_gates.pop(delivery.subscription_id, None)
            self._thumbnail_states[gate.request.asset_id] = (
                RepresentativeThumbnailState.STALE
            )
            self._thumbnail_owner.mark_stale(subscription)
            self._refresh_rows_for_project(self._project)
            return
        result = delivery.result
        if result.state is RepresentativeThumbnailState.READY:
            if result.artifact is None:
                return
            self._thumbnail_artifacts[gate.request.asset_id] = result.artifact
        else:
            self._thumbnail_artifacts.pop(gate.request.asset_id, None)
        self._thumbnail_states[gate.request.asset_id] = result.state
        self._thumbnail_subscriptions.pop(delivery.subscription_id, None)
        self._thumbnail_gates.pop(delivery.subscription_id, None)
        self._refresh_rows_for_project(self._project)

    def _current_thumbnail_scope_matches(
        self,
        gate: _MediaPanelThumbnailGate,
    ) -> bool:
        scope = gate.request.scope
        try:
            context = self._session._observe_source_context()
            current = self._session.observe()
        except (RuntimeError, ValueError):
            return False
        project = current.project
        state = current.state
        if not isinstance(project, Project):
            return False
        if (
            state.session_id != scope.session_id
            or state.project_id != scope.project_id
            or state.project_revision != scope.project_revision
            or project.id != scope.project_id
            or context.session_id != scope.session_id
            or context.source_context_id != scope.source_context_id
            or context.source_context_revision != scope.source_context_revision
        ):
            return False
        try:
            asset = _asset_by_id(project, gate.request.asset_id)
        except KeyError:
            return False
        stream = _single_confirmed_video_stream(asset)
        return (
            stream is not None
            and stream.id == gate.request.stream_id
            and stream.binding == gate.request.binding
            and stream.presentation_offset == gate.request.presentation_offset
            and stream.display_transform == gate.request.display_transform
            and asset.semantic_media_target == gate.request.target
        )

    def _current_scope_matches(self, gate: _MediaPanelAcceptanceGate) -> bool:
        scope = gate.plan.scope
        try:
            context = self._session._observe_source_context()
            current = self._session.observe()
        except (RuntimeError, ValueError):
            return False
        project = current.project
        state = current.state
        if not isinstance(project, Project):
            return False
        if (
            state.session_id != scope.session_id
            or state.project_id != scope.project_id
            or state.project_revision != scope.project_revision
            or project.id != scope.project_id
            or context.session_id != scope.session_id
            or context.source_context_id != scope.source_context_id
            or context.source_context_revision != scope.source_context_revision
        ):
            return False
        current_plan = _build_media_panel_plan(
            project,
            session=self._session,
            tab_id=scope.tab_id,
            session_id=scope.session_id,
            runtime_id=scope.runtime_id,
            runtime_generation=scope.runtime_generation,
            project_revision=scope.project_revision,
            asset_ids=gate.plan.asset_ids,
        )
        return current_plan == gate.plan

    def _stop_active_batches(
        self,
        *,
        stale: bool,
        record_cancellation: bool,
        asset_ids: set[str] | None = None,
    ) -> None:
        target_asset_ids = (
            set(self._checking_asset_ids)
            if asset_ids is None
            else set(asset_ids)
        )
        subscription_ids = tuple(
            subscription_id
            for subscription_id, gate in self._gates.items()
            if gate.plan.asset_ids[0] in target_asset_ids
        )
        subscriptions = tuple(
            self._subscriptions[subscription_id]
            for subscription_id in subscription_ids
            if subscription_id in self._subscriptions
        )
        for subscription_id in subscription_ids:
            self._subscriptions.pop(subscription_id, None)
            self._gates.pop(subscription_id, None)
        active_asset_ids = self._checking_asset_ids.intersection(
            target_asset_ids
        )
        self._checking_asset_ids.difference_update(target_asset_ids)
        if record_cancellation:
            self._cancelled_asset_ids.update(
                asset_id
                for asset_id in active_asset_ids
                if asset_id not in self._observed_results
            )
        for subscription in subscriptions:
            if stale:
                self._observation_owner.mark_batch_stale(subscription)
            else:
                self._observation_owner.cancel_batch(subscription)

    def _stop_active_thumbnails(
        self,
        *,
        stale: bool,
        asset_ids: set[str] | None = None,
    ) -> None:
        target_asset_ids = (
            {
                gate.request.asset_id
                for gate in self._thumbnail_gates.values()
            }
            if asset_ids is None
            else set(asset_ids)
        )
        subscription_ids = tuple(
            subscription_id
            for subscription_id, gate in self._thumbnail_gates.items()
            if gate.request.asset_id in target_asset_ids
        )
        subscriptions = tuple(
            self._thumbnail_subscriptions[subscription_id]
            for subscription_id in subscription_ids
            if subscription_id in self._thumbnail_subscriptions
        )
        for subscription_id in subscription_ids:
            gate = self._thumbnail_gates.pop(subscription_id, None)
            self._thumbnail_subscriptions.pop(subscription_id, None)
            if gate is not None:
                self._thumbnail_artifacts.pop(gate.request.asset_id, None)
                self._thumbnail_states[gate.request.asset_id] = (
                    RepresentativeThumbnailState.STALE
                    if stale
                    else RepresentativeThumbnailState.CANCELLED
                )
        for subscription in subscriptions:
            if stale:
                self._thumbnail_owner.mark_stale(subscription)
            else:
                self._thumbnail_owner.cancel(subscription)

    def _refresh_rows_for_project(self, project: Project) -> None:
        asset_ids = {asset.id for asset in project.assets}
        self._observed_results = {
            asset_id: result
            for asset_id, result in self._observed_results.items()
            if asset_id in asset_ids
        }
        self._cancelled_asset_ids.intersection_update(asset_ids)
        self._checking_asset_ids.intersection_update(asset_ids)
        self._thumbnail_states = {
            asset_id: state
            for asset_id, state in self._thumbnail_states.items()
            if asset_id in asset_ids
        }
        self._thumbnail_artifacts = {
            asset_id: artifact
            for asset_id, artifact in self._thumbnail_artifacts.items()
            if asset_id in asset_ids
        }
        if self._selected_asset_id not in asset_ids:
            self._selected_asset_id = next(
                (asset.id for asset in project.assets),
                None,
            )
        self._rows = {
            asset.id: _projection_for_asset(
                asset,
                observation=(
                    None
                    if asset.id not in self._observed_results
                    else self._observed_results[asset.id].observation
                ),
                failure=(
                    None
                    if asset.id not in self._observed_results
                    else self._observed_results[asset.id].failure
                ),
                cancelled=asset.id in self._cancelled_asset_ids,
                checking=asset.id in self._checking_asset_ids,
                thumbnail_state=self._thumbnail_states.get(asset.id),
                thumbnail_artifact=self._thumbnail_artifacts.get(asset.id),
            )
            for asset in project.assets
        }
        self._publish_rows()

    def _publish_rows(self) -> None:
        rows = tuple(
            self._rows[asset.id]
            for asset in self._project.assets
            if asset.id in self._rows
        )
        self.panel.set_projections(
            rows,
            selected_asset_id=self._selected_asset_id,
        )


def _build_media_panel_plan(
    project: Project,
    *,
    session: object,
    tab_id: str,
    session_id: str,
    runtime_id: str,
    runtime_generation: int,
    project_revision: int,
    asset_ids: tuple[str, ...] | None,
) -> _MediaPanelObservationPlan:
    context = session._observe_source_context()
    scope = MediaObservationScope(
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project.id,
        project_revision=project_revision,
        source_context_id=context.source_context_id,
        source_context_revision=context.source_context_revision,
    )
    requested_ids = (
        tuple(sorted(asset.id for asset in project.assets))
        if asset_ids is None
        else tuple(sorted(asset_ids))
    )
    requests = tuple(
        _request_for_asset(_asset_by_id(project, asset_id), scope)
        for asset_id in requested_ids
    )
    return _MediaPanelObservationPlan(
        scope=scope,
        request=MediaObservationBatchRequest(requests),
        asset_ids=requested_ids,
    )


def _asset_by_id(project: Project, asset_id: str) -> Asset:
    for asset in project.assets:
        if asset.id == asset_id:
            return asset
    raise KeyError(asset_id)


def _request_for_asset(
    asset: Asset,
    scope: MediaObservationScope,
) -> MediaObservationRequest:
    target = asset.semantic_media_target
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("Media Panel observation requires a local media target")
    return MediaObservationRequest(
        asset_id=asset.id,
        target=target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        scope=scope,
    )


def _validated_members(
    delivery: MediaObservationBatchDelivery,
    plan: _MediaPanelObservationPlan,
) -> dict[str, object]:
    members = delivery.members
    if tuple(member.request for member in members) != plan.request.requests:
        raise ValueError("Media Panel batch request does not match its plan")
    if tuple(member.request.asset_id for member in members) != plan.asset_ids:
        raise ValueError("Media Panel batch does not cover exact Asset ids")
    for member in members:
        if member.request.scope != plan.scope:
            raise ValueError("Media Panel batch scope is stale")
        if not member.evidence_set_id or member.revision < 0:
            raise ValueError("Media Panel member evidence is invalid")
    return {member.request.asset_id: member for member in members}


def _projection_for_asset(
    asset: Asset,
    *,
    observation: AssetMediaObservation | None = None,
    failure: MediaObservationFailure | None = None,
    cancelled: bool = False,
    checking: bool,
    thumbnail_state: RepresentativeThumbnailState | None = None,
    thumbnail_artifact: RepresentativeThumbnailArtifact | None = None,
) -> _MediaPanelAssetProjection:
    target = asset.semantic_media_target
    path = target.normalized_absolute_path
    path_object = Path(path)
    status_token, status_text, recovery_text = _status_for_asset(
        asset,
        observation=observation,
        failure=failure,
        cancelled=cancelled,
        checking=checking,
    )
    resolved_thumbnail_state = (
        _thumbnail_state_for_asset(
            asset,
            status_token,
            observation=observation,
        )
        if thumbnail_state is None
        else thumbnail_state
    )
    placeholder_token = _placeholder_for(
        asset,
        status_token,
        thumbnail_state=resolved_thumbnail_state,
    )
    return _MediaPanelAssetProjection(
        asset_id=asset.id,
        name=asset.name,
        path_disambiguator=path_object.parent.name or path,
        full_path=path,
        stream_summary=_stream_summary(asset),
        stream_identity_summary=_stream_identity_summary(asset),
        duration_summary=_duration_summary(asset),
        status_token=status_token,
        status_text=status_text,
        recovery_text=recovery_text,
        placeholder_token=placeholder_token,
        thumbnail_state=resolved_thumbnail_state.value,
        thumbnail_text=_thumbnail_text(resolved_thumbnail_state),
        thumbnail_artifact=thumbnail_artifact,
    )


def _status_for_asset(
    asset: Asset,
    *,
    observation: AssetMediaObservation | None,
    failure: MediaObservationFailure | None,
    cancelled: bool,
    checking: bool,
) -> tuple[str, str, str]:
    if checking:
        return (
            "checking",
            _tr("Checking media"),
            _tr("Checking the current file"),
        )
    if cancelled:
        return (
            "check_cancelled",
            _tr("Check cancelled"),
            _tr("Recheck the media"),
        )
    binding_state = _binding_state(asset, observation)
    if binding_state is not None:
        return binding_state
    if isinstance(observation, AssetObservedMedia):
        if asset.expected_media_baseline is None:
            return (
                "unverified",
                _tr("Unverified"),
                _tr("Recheck after the file changes"),
            )
        expected = ExpectedAssetMediaBaselineView(
            asset.id,
            ExpectedMediaLocation(
                observation.location.requested_uri,
                observation.location.uri_kind,
                observation.location.resolved_location_key,
            ),
            asset.expected_media_baseline,
        )
        comparison = compare_media_revision_signatures(
            expected,
            observation,
            purpose=MediaComparisonPurpose.CONSUMPTION,
        )
        if isinstance(comparison, MediaBaselineMatch):
            return (
                "match",
                _tr("Match"),
                _tr("Current media matches the Project baseline"),
            )
        if isinstance(comparison, MediaBaselineChanged):
            return (
                "changed",
                _tr("Changed"),
                _tr("Restore the expected file or use Replace Media"),
            )
        return (
            "unverified",
            _tr("Unverified"),
            _tr("Recheck after the file changes"),
        )
    if isinstance(observation, AssetUnavailableMedia):
        if observation.outcome.value == "missing":
            return (
                "missing",
                _tr("Missing"),
                _tr("Restore the media file and recheck"),
            )
        return (
            "offline",
            _tr("Offline"),
            _tr("Make the media location available and recheck"),
        )
    reason = _observation_reason(observation, failure)
    if reason is MediaObservationReason.UNSUPPORTED_LOCATOR or (
        failure is not None
        and failure.reason is MediaObservationFailureReason.UNSUPPORTED_LOCATOR
    ):
        return (
            "unsupported",
            _tr("Unsupported"),
            _tr("Use supported local media and recheck"),
        )
    if reason in {
        MediaObservationReason.MEDIA_OPEN_FAILED,
        MediaObservationReason.MEDIA_PROBE_FAILED,
    }:
        return (
            "decode_failure",
            _tr("Decode failure"),
            _tr("Check the file and recheck"),
        )
    return (
        "observation_failed",
        _tr("Check failed"),
        _tr("Try rechecking the media"),
    )


def _binding_state(
    asset: Asset,
    observation: AssetMediaObservation | None,
) -> tuple[str, str, str] | None:
    confirmed = [
        stream for stream in asset.streams if stream.id in asset.confirmed_stream_ids
    ]
    if any(stream.binding is None for stream in confirmed):
        return (
            "unbound",
            _tr("Unbound"),
            _tr("Import or repair stream binding before use"),
        )
    if not isinstance(observation, AssetObservedMedia):
        return None
    signatures = observation.revision_signature.physical_streams
    for stream in confirmed:
        binding = stream.binding
        if not isinstance(binding, ContainerStreamBinding):
            continue
        if not any(
            signature.container_stream_index == binding.container_stream_index
            and signature.kind is binding.kind
            and (
                binding.format_stream_id is None
                or signature.format_stream_id == binding.format_stream_id
            )
            for signature in signatures
        ):
            return (
                "binding_mismatch",
                _tr("Binding mismatch"),
                _tr("Restore the expected stream binding before use"),
            )
    return None


def _observation_reason(
    observation: AssetMediaObservation | None,
    failure: MediaObservationFailure | None,
) -> MediaObservationReason | None:
    if isinstance(observation, AssetUnresolvedMedia):
        return observation.reason
    if failure is None:
        return None
    try:
        return MediaObservationReason(failure.reason.value)
    except ValueError:
        return None


def _stream_summary(asset: Asset) -> str:
    video_count = sum(isinstance(stream, VideoStream) for stream in asset.streams)
    audio_count = sum(isinstance(stream, AudioStream) for stream in asset.streams)
    if video_count and audio_count:
        return _tr("{video} video, {audio} audio stream(s)").format(
            video=video_count,
            audio=audio_count,
        )
    if video_count:
        return _tr("Video only, {count} stream(s)").format(count=video_count)
    return _tr("Audio only, {count} stream(s)").format(count=audio_count)


def _stream_identity_summary(asset: Asset) -> str:
    identities = []
    for stream in asset.streams:
        if stream.id not in asset.confirmed_stream_ids:
            continue
        binding = stream.binding
        if binding is None:
            identities.append(
                _tr("{kind} unbound").format(kind=_stream_kind_name(stream))
            )
            continue
        identities.append(
            _tr("{kind} #{index}").format(
                kind=_stream_kind_name(stream),
                index=binding.container_stream_index,
            )
        )
    return _tr("Confirmed streams: {streams}").format(
        streams=", ".join(identities),
    )


def _stream_kind_name(stream: VideoStream | AudioStream) -> str:
    return _tr("Video") if isinstance(stream, VideoStream) else _tr("Audio")


def _duration_summary(asset: Asset) -> str:
    durations = {stream.duration for stream in asset.streams if stream.duration}
    if not durations:
        return _tr("Duration unknown")
    if len(durations) != 1:
        return _tr("Stream durations differ")
    return _tr("Duration {duration}").format(
        duration=_format_duration(next(iter(durations)).to_fraction())
    )


def _format_duration(value: Fraction) -> str:
    seconds = value.numerator // value.denominator
    hours, remainder = divmod(seconds, 3_600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def _placeholder_for(
    asset: Asset,
    status_token: str,
    *,
    thumbnail_state: RepresentativeThumbnailState | None = None,
) -> str:
    thumbnail_placeholders = {
        RepresentativeThumbnailState.LOADING: "checking",
        RepresentativeThumbnailState.AUDIO_ONLY: "audio",
        RepresentativeThumbnailState.NO_REPRESENTATIVE_STREAM: (
            "no_representative_stream"
        ),
        RepresentativeThumbnailState.OFFLINE: "offline",
        RepresentativeThumbnailState.CHANGED: "changed",
        RepresentativeThumbnailState.UNBOUND: "unbound",
        RepresentativeThumbnailState.BINDING_MISMATCH: "binding_mismatch",
        RepresentativeThumbnailState.UNSUPPORTED: "unsupported",
        RepresentativeThumbnailState.DECODE_FAILURE: "decode_failure",
        RepresentativeThumbnailState.CANCELLED: "check_cancelled",
        RepresentativeThumbnailState.STALE: "check_cancelled",
        RepresentativeThumbnailState.CLOSED: "check_cancelled",
    }
    if thumbnail_state in thumbnail_placeholders:
        return thumbnail_placeholders[thumbnail_state]
    if status_token in {
        "offline",
        "missing",
        "unbound",
        "binding_mismatch",
        "decode_failure",
        "observation_failed",
        "unsupported",
        "check_cancelled",
    }:
        return status_token
    video = any(isinstance(stream, VideoStream) for stream in asset.streams)
    audio = any(isinstance(stream, AudioStream) for stream in asset.streams)
    if video and audio:
        return "mixed"
    if video:
        return "video"
    return "audio"


def _icon_for_placeholder(widget: QWidget | None, placeholder: str) -> QIcon:
    style = widget.style() if widget is not None else None
    if style is None:
        return QIcon()
    standard = {
        "video": QStyle.StandardPixmap.SP_MediaPlay,
        "audio": QStyle.StandardPixmap.SP_MediaVolume,
        "mixed": QStyle.StandardPixmap.SP_MediaPlay,
        "checking": QStyle.StandardPixmap.SP_BrowserReload,
        "offline": QStyle.StandardPixmap.SP_DialogNoButton,
        "missing": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "changed": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "unbound": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "binding_mismatch": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "decode_failure": QStyle.StandardPixmap.SP_MessageBoxCritical,
        "observation_failed": QStyle.StandardPixmap.SP_MessageBoxCritical,
        "unsupported": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "check_cancelled": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "no_representative_stream": QStyle.StandardPixmap.SP_MessageBoxWarning,
    }
    return style.standardIcon(
        standard.get(placeholder, QStyle.StandardPixmap.SP_FileIcon)
    )


def _icon_for_status(widget: QWidget | None, status_token: str) -> QIcon:
    style = widget.style() if widget is not None else None
    if style is None:
        return QIcon()
    standard = {
        "checking": QStyle.StandardPixmap.SP_BrowserReload,
        "match": QStyle.StandardPixmap.SP_DialogApplyButton,
        "unverified": QStyle.StandardPixmap.SP_MessageBoxInformation,
        "changed": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "missing": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "offline": QStyle.StandardPixmap.SP_DialogNoButton,
        "unbound": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "binding_mismatch": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "decode_failure": QStyle.StandardPixmap.SP_MessageBoxCritical,
        "observation_failed": QStyle.StandardPixmap.SP_MessageBoxCritical,
        "unsupported": QStyle.StandardPixmap.SP_MessageBoxWarning,
        "check_cancelled": QStyle.StandardPixmap.SP_MessageBoxWarning,
    }
    return style.standardIcon(
        standard.get(status_token, QStyle.StandardPixmap.SP_MessageBoxInformation)
    )


def _row_secondary_text(projection: _MediaPanelAssetProjection) -> str:
    return " - ".join(
        value
        for value in (
            projection.path_disambiguator,
            projection.stream_summary,
            projection.duration_summary,
        )
        if value
    )


def _row_status_text(projection: _MediaPanelAssetProjection) -> str:
    if projection.thumbnail_text and projection.thumbnail_state != "ready":
        return f"{projection.status_text} - {projection.thumbnail_text}"
    return projection.status_text


def _thumbnail_image(
    artifact: RepresentativeThumbnailArtifact | None,
) -> QImage | None:
    if artifact is None:
        return None
    image = QImage(
        artifact.rgb_bytes,
        artifact.width_pixels,
        artifact.height_pixels,
        artifact.width_pixels * 3,
        QImage.Format.Format_RGB888,
    ).copy()
    return None if image.isNull() else image


def _thumbnail_text(
    state: RepresentativeThumbnailState | None,
) -> str:
    if state is None or state is RepresentativeThumbnailState.READY:
        return ""
    text_by_state = {
        RepresentativeThumbnailState.LOADING: _tr(
            "Loading representative thumbnail"
        ),
        RepresentativeThumbnailState.AUDIO_ONLY: _tr(
            "Audio only; no thumbnail"
        ),
        RepresentativeThumbnailState.NO_REPRESENTATIVE_STREAM: _tr(
            "Confirm one representative video stream"
        ),
        RepresentativeThumbnailState.OFFLINE: _tr(
            "Thumbnail unavailable offline"
        ),
        RepresentativeThumbnailState.CHANGED: _tr(
            "Thumbnail invalidated by media change"
        ),
        RepresentativeThumbnailState.UNBOUND: _tr(
            "Thumbnail unavailable; stream unbound"
        ),
        RepresentativeThumbnailState.BINDING_MISMATCH: _tr(
            "Thumbnail invalidated by binding mismatch"
        ),
        RepresentativeThumbnailState.UNSUPPORTED: _tr("Thumbnail unsupported"),
        RepresentativeThumbnailState.DECODE_FAILURE: _tr(
            "Thumbnail decode failed"
        ),
        RepresentativeThumbnailState.CANCELLED: _tr(
            "Thumbnail request cancelled"
        ),
        RepresentativeThumbnailState.STALE: _tr("Thumbnail request is stale"),
        RepresentativeThumbnailState.CLOSED: _tr("Thumbnail request closed"),
    }
    return text_by_state.get(state, _tr("Thumbnail unavailable"))


def _thumbnail_state_for_asset(
    asset: Asset,
    status_token: str,
    *,
    observation: AssetMediaObservation | None = None,
) -> RepresentativeThumbnailState:
    if status_token in {"offline", "missing"}:
        return RepresentativeThumbnailState.OFFLINE
    if status_token == "changed":
        return RepresentativeThumbnailState.CHANGED
    if status_token == "unbound":
        return RepresentativeThumbnailState.UNBOUND
    if status_token == "binding_mismatch":
        return RepresentativeThumbnailState.BINDING_MISMATCH
    if status_token == "decode_failure":
        return RepresentativeThumbnailState.DECODE_FAILURE
    if status_token in {"unsupported", "observation_failed"}:
        return RepresentativeThumbnailState.UNSUPPORTED
    if status_token == "check_cancelled":
        return RepresentativeThumbnailState.CANCELLED
    video_streams = tuple(
        stream for stream in asset.streams if isinstance(stream, VideoStream)
    )
    confirmed_videos = _confirmed_video_streams(asset)
    if not video_streams:
        return RepresentativeThumbnailState.AUDIO_ONLY
    if len(confirmed_videos) != 1:
        return RepresentativeThumbnailState.NO_REPRESENTATIVE_STREAM
    stream = confirmed_videos[0]
    if stream.binding is None:
        return RepresentativeThumbnailState.UNBOUND
    if (
        isinstance(observation, AssetObservedMedia)
        and not _thumbnail_stream_matches_observation(stream, observation)
    ):
        return RepresentativeThumbnailState.BINDING_MISMATCH
    return RepresentativeThumbnailState.LOADING


def _confirmed_video_streams(asset: Asset) -> tuple[VideoStream, ...]:
    return tuple(
        stream
        for stream in asset.streams
        if isinstance(stream, VideoStream)
        and stream.id in asset.confirmed_stream_ids
    )


def _single_confirmed_video_stream(asset: Asset) -> VideoStream | None:
    streams = _confirmed_video_streams(asset)
    return streams[0] if len(streams) == 1 else None


def _representative_thumbnail_request(
    asset: Asset,
    member: MediaObservationDelivery,
    scope: MediaObservationScope,
) -> RepresentativeThumbnailRequest | None:
    status_token = _status_for_asset(
        asset,
        observation=member.result,
        failure=member.failure,
        cancelled=False,
        checking=False,
    )[0]
    if status_token not in {"unverified", "match"}:
        return None
    stream = _single_confirmed_video_stream(asset)
    observation = member.result
    if stream is None or not isinstance(observation, AssetObservedMedia):
        return None
    binding = stream.binding
    if binding is None:
        return None
    if not _thumbnail_stream_matches_observation(stream, observation):
        return None
    return RepresentativeThumbnailRequest(
        scope=scope,
        asset_id=asset.id,
        stream_id=stream.id,
        target=asset.semantic_media_target,
        binding=binding,
        media_revision=member.revision,
        revision_signature=observation.revision_signature,
        source_time=stream.presentation_offset,
        presentation_offset=stream.presentation_offset,
        display_transform=stream.display_transform,
        display_width_pixels=_THUMBNAIL_DISPLAY_WIDTH,
        display_height_pixels=_THUMBNAIL_DISPLAY_HEIGHT,
        implementation_revision=(
            REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION
        ),
    )


def _thumbnail_stream_matches_observation(
    stream: VideoStream,
    observation: AssetObservedMedia,
) -> bool:
    if stream.binding is None:
        return False
    signature = next(
        (
            value
            for value in observation.revision_signature.physical_streams
            if (
                value.container_stream_index
                == stream.binding.container_stream_index
            )
            and value.kind is stream.binding.kind
            and (
                stream.binding.format_stream_id is None
                or value.format_stream_id == stream.binding.format_stream_id
            )
        ),
        None,
    )
    if signature is None:
        return False
    return (
        signature.duration == stream.duration
        and signature.presentation_offset == stream.presentation_offset
        and signature.frame_rate_mode == stream.frame_rate_mode
        and signature.frame_rate == stream.frame_rate
        and signature.display_transform == stream.display_transform
    )


def _panel_summary_text(
    projections: tuple[_MediaPanelAssetProjection, ...],
) -> str:
    if any(projection.status_token == "checking" for projection in projections):
        return _tr("Checking media")
    attention_tokens = {
        "changed",
        "missing",
        "offline",
        "unbound",
        "binding_mismatch",
        "decode_failure",
        "observation_failed",
        "unsupported",
        "check_cancelled",
    }
    if any(
        projection.status_token in attention_tokens
        for projection in projections
    ):
        return _tr("Media needs attention")
    return _tr("Ready")


def _accessible_row_text(projection: _MediaPanelAssetProjection) -> str:
    return "; ".join(
        (
            projection.name,
            projection.stream_summary,
            projection.stream_identity_summary,
            projection.duration_summary,
            projection.status_text,
            projection.thumbnail_text,
        )
    )


def _selected_projection(
    asset_list: QListWidget,
) -> _MediaPanelAssetProjection | None:
    item = asset_list.currentItem()
    if item is None:
        return None
    projection = item.data(_PROJECTION_ROLE)
    return projection if isinstance(projection, _MediaPanelAssetProjection) else None


def _action_label(action: QAction) -> str:
    return action.text().replace("&", "").replace("...", "").replace("…", "")


def _tr(source_text: str) -> str:
    return QCoreApplication.translate("_WorkspaceMediaPanel", source_text)


def _revision(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


__all__: list[str] = []
