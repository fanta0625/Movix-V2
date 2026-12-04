"""Private per-tab Media Panel projection and observation runtime."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
from html import escape
from pathlib import Path

try:
    from PySide6.QtCore import (
        QCoreApplication,
        QEvent,
        QObject,
        QPoint,
        QRect,
        QSize,
        Qt,
        Signal,
        Slot,
    )
    from PySide6.QtGui import QAction, QBrush
    from PySide6.QtWidgets import (
        QApplication,
        QBoxLayout,
        QComboBox,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMenu,
        QSizePolicy,
        QSlider,
        QToolButton,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Media Panel."
        ) from error
    raise

from movix.app.proxy_generation import (
    ProxyGenerationScheduler,
    ProxyWorkState,
    ProxyWorkStatus,
)
from movix.app.proxy_policy import (
    ProxyPolicyOwner,
    ProxySourceContext,
    proxy_context_from_stream_facts,
)
from movix.app.runtime_decode_source import (
    DecodeStreamFacts,
    RuntimeDecodeSourceResolver,
    decode_stream_facts,
)
from movix.media.proxy_policy import ProxyMode, ProxyTriggerReason
from movix.core import (
    Asset,
    AudioElement,
    AudioStream,
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaBin,
    MediaValidationState,
    PhysicalStreamSignature,
    Project,
    VideoFrameRateMode,
    VideoStream,
    VideoElement,
    media_bin_path,
    media_bin_path_label,
    media_bin_subtree_ids,
)
from movix.core._project import Project
from movix.media import (
    AssetMediaObservation,
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    CadenceProbeMode,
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
    MediaSampleLifecycle,
    MediaSampleState,
    REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION,
    RepresentativeThumbnailArtifact,
    RepresentativeThumbnailDelivery,
    RepresentativeThumbnailOwner,
    RepresentativeThumbnailRequest,
    compare_media_revision_signatures,
)

from .media_validation_status import (
    MediaValidationStatus,
    media_validation_status,
)
from ._media_panel_grid import (
    _ElidedTextLabel,
    _MediaCardContent,
    _MediaGridView,
)
from ._workspace_icons import _WorkspaceIcon, workspace_icon
from ._ui_foundation import _UiEmptyState


_TOOLBAR_TEXT_MIN_WIDTH = 300
_TOOLBAR_ACTION_MINIMUM_WIDTH = 24
_SORT_FIELD_MINIMUM_WIDTH = 96
_SORT_DIRECTION_MINIMUM_WIDTH = 88
# The bin tree is a navigation column beside the Asset view. Below this panel
# width the column would leave too little room for the Asset toolbar and cards,
# so the same tree is stacked above the view instead of squeezing it.
_BIN_TREE_COLUMN_MINIMUM_PANEL_WIDTH = 320
_BIN_TREE_MAXIMUM_WIDTH = 140
_BIN_TREE_STACKED_MAXIMUM_HEIGHT = 96
_MEDIA_TOOL_ICON_SIZE = QSize(18, 18)
_THUMBNAIL_REQUEST_MAX_PIXELS = 256
MEDIA_BIN_SCOPE_ALL = "all"
MEDIA_BIN_SCOPE_UNCLASSIFIED = "unclassified"
_BIN_SCOPE_INDENT = "\u2003"


@dataclass(frozen=True, slots=True)
class _MediaPanelBinScope:
    """One browse scope: all assets, unclassified, or one persistent bin."""

    key: str
    label: str
    bin_id: str | None
    depth: int = 0
    path: str = ""
    name: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not self.key:
            raise ValueError("key must be a non-empty string")
        if not isinstance(self.label, str) or not self.label:
            raise ValueError("label must be a non-empty string")
        if self.bin_id is not None and not isinstance(self.bin_id, str):
            raise TypeError("bin_id must be a string or None")
        if not isinstance(self.depth, int) or self.depth < 0:
            raise ValueError("depth must be a non-negative integer")


def _bin_scope_items(
    bins: Sequence[MediaBin],
    *,
    unclassified_label: str,
    all_label: str,
) -> tuple[_MediaPanelBinScope, ...]:
    """Order the persistent bins as a root-first, depth-indented browse list."""

    by_parent: dict[str | None, list[MediaBin]] = {}
    for value in bins:
        by_parent.setdefault(value.parent_id, []).append(value)
    ordered: list[_MediaPanelBinScope] = [
        _MediaPanelBinScope(MEDIA_BIN_SCOPE_ALL, all_label, None),
        _MediaPanelBinScope(
            MEDIA_BIN_SCOPE_UNCLASSIFIED, unclassified_label, None
        ),
    ]

    def _walk(parent_id: str | None, depth: int) -> None:
        for value in by_parent.get(parent_id, ()):
            label = " / ".join(
                entry.name for entry in media_bin_path(bins, value.id)
            )
            ordered.append(
                _MediaPanelBinScope(
                    value.id,
                    f"{_BIN_SCOPE_INDENT * depth}{label}",
                    value.id,
                    depth,
                    label,
                    value.name,
                )
            )
            _walk(value.id, depth + 1)

    _walk(None, 0)
    return tuple(ordered)


class _MediaPanelSortField(str, Enum):
    """Closed set of stable, presentation-only Asset sort fields."""

    IMPORT_ORDER = "import_order"
    NAME = "name"
    DURATION = "duration"


class _MediaPanelSortDirection(str, Enum):
    """Ascending or descending presentation order."""

    ASCENDING = "ascending"
    DESCENDING = "descending"


def _card_content(
    projection: _MediaPanelAssetProjection,
    *,
    open_hint: str = "",
) -> _MediaCardContent:
    """Map one frozen projection onto grid card presentation input."""

    return _MediaCardContent(
        asset_id=projection.asset_id,
        name=projection.name,
        secondary_text=_row_secondary_text(projection),
        status_token=projection.status_token,
        status_text=_row_status_text(projection),
        placeholder_token=projection.placeholder_token,
        thumbnail_artifact=projection.thumbnail_artifact,
        display_aspect_ratio=projection.display_aspect_ratio,
        accessible_text=_accessible_row_text(projection),
        tooltip=_card_tooltip(projection, open_hint),
        is_favorite=projection.is_favorite,
    )


def _card_tooltip(
    projection: _MediaPanelAssetProjection,
    open_hint: str = "",
) -> str:
    """Hover detail for one Asset card.

    The Media Panel has no persistent detail area; this is the only place the
    complete Asset detail is presented. The value goes through the existing Qt
    ``QWidget`` tooltip path as rich text so a long path wraps instead of
    running off screen, while every user-provided value (name, path) is HTML
    escaped first and can never be interpreted as markup.
    """

    rows = [f"<b>{escape(projection.name)}</b>"]
    for value in (
        projection.bin_path,
        projection.full_path,
        projection.stream_summary,
        projection.stream_identity_summary,
        projection.duration_summary,
        projection.status_text,
        projection.recovery_text,
        projection.thumbnail_text,
    ):
        escaped = escape(value)
        if escaped and escaped not in rows:
            rows.append(escaped)
    if open_hint:
        hint = escape(open_hint)
        if hint not in rows:
            rows.append(hint)
    return "<p>" + "<br>".join(rows) + "</p>"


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
    display_aspect_ratio: Fraction | None
    is_favorite: bool = False
    bin_path: str = ""
    show_bin_path: bool = False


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
    proxy_status = Signal(object)


def _row_text_minimum(buttons: tuple[QToolButton, ...], spacing: int) -> int:
    """Width one icon+label row needs to show every label uncut."""

    if not buttons:
        return 0
    return sum(
        button.sizeHint().width() for button in buttons
    ) + spacing * (len(buttons) - 1)


class _WorkspaceMediaPanel(QWidget):
    """Widget-only view of immutable Media projection rows and emitted intents."""

    selection_intended = Signal(str)
    asset_activated = Signal(str)
    favorite_toggled = Signal(str)
    favorites_only_changed = Signal(bool)
    recheck_requested = Signal(str)
    relink_requested = Signal(str)
    replace_requested = Signal(str)
    reselect_streams_requested = Signal(str)
    remove_requested = Signal(str)
    # One explicit Media-card Add. The Workspace loads the same source the card
    # browse path loads and then runs the existing Source -> Timeline Append
    # command; browsing alone never writes Project state.
    add_to_timeline_requested = Signal(str)
    audition_toggled = Signal(bool)
    audition_seeked = Signal(float)
    search_changed = Signal(str)
    sort_changed = Signal(str, str)
    filters_changed = Signal(str, str, str)
    bin_scope_changed = Signal(str)
    bin_create_requested = Signal(str)
    bin_rename_requested = Signal(str)
    bin_delete_requested = Signal(str)
    assets_move_requested = Signal(object, object)
    locate_import_requested = Signal()
    asset_metadata_requested = Signal(str)
    # One explicit proxy policy intent for the current selection. The mode is a
    # session-only per-label, per-Asset preference; nothing here writes Project
    # state and Export never reads it.
    proxy_mode_requested = Signal(object, str)
    # Explicit retry of *failed* generation for the current selection. It only
    # re-asks the one policy owner; the scheduler, the resolver and the proxy
    # artefact keep their existing owners and the original media stays usable.
    proxy_retry_requested = Signal(object)

    def __init__(self, import_action: QAction, parent: QWidget) -> None:
        super().__init__(parent)
        if not isinstance(import_action, QAction):
            raise TypeError("import_action must be a QAction")
        self.setObjectName("movix-media-panel")
        self._projections: tuple[_MediaPanelAssetProjection, ...] = ()
        # Set while the browser column is built below; toolbar density runs
        # earlier and must not depend on it.
        self._browser_layout: QBoxLayout | None = None
        self._bin_tree_stacked: bool | None = None
        # Measured once from the real buttons, so a longer translated label
        # moves the icon-only threshold with it.
        self._actions_text_minimum_width = 0

        self._toolbar = QWidget(self)
        self._toolbar.setObjectName("movix-media-panel-toolbar")
        import_button = QToolButton(self._toolbar)
        import_button.setObjectName("movix-media-panel-import")
        import_button.setDefaultAction(import_action)
        import_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        import_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        import_button.setAccessibleName(_action_label(import_action))
        import_button.setIcon(workspace_icon(_WorkspaceIcon.IMPORT, self.palette()))
        import_button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
        self._search_edit = QLineEdit(self._toolbar)
        self._search_edit.setObjectName("movix-media-panel-search")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.setPlaceholderText(self.tr("Search assets"))
        self._search_edit.setAccessibleName(self.tr("Search assets"))
        self._search_edit.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._search_edit.setMinimumWidth(80)
        self._sort_field_combo = QComboBox(self._toolbar)
        self._sort_field_combo.setObjectName("movix-media-panel-sort-field")
        self._sort_field_combo.setAccessibleName(self.tr("Sort assets by"))
        self._sort_field_combo.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._sort_field_combo.setMinimumWidth(_SORT_FIELD_MINIMUM_WIDTH)
        for label, value in (
            (self.tr("Import order"), _MediaPanelSortField.IMPORT_ORDER.value),
            (self.tr("Name"), _MediaPanelSortField.NAME.value),
            (self.tr("Duration"), _MediaPanelSortField.DURATION.value),
        ):
            self._sort_field_combo.addItem(label, value)
        self._sort_field_combo.setCurrentIndex(0)
        self._sort_direction_combo = QComboBox(self._toolbar)
        self._sort_direction_combo.setObjectName(
            "movix-media-panel-sort-direction"
        )
        self._sort_direction_combo.setAccessibleName(self.tr("Sort direction"))
        self._sort_direction_combo.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._sort_direction_combo.setMinimumWidth(
            _SORT_DIRECTION_MINIMUM_WIDTH
        )
        for label, value in (
            (self.tr("Ascending"), _MediaPanelSortDirection.ASCENDING.value),
            (self.tr("Descending"), _MediaPanelSortDirection.DESCENDING.value),
        ):
            self._sort_direction_combo.addItem(label, value)
        self._sort_direction_combo.setCurrentIndex(0)
        self._search_edit.textChanged.connect(self._emit_search_changed)
        self._sort_field_combo.currentIndexChanged.connect(
            self._emit_sort_changed
        )
        self._sort_direction_combo.currentIndexChanged.connect(
            self._emit_sort_changed
        )
        self._summary = _ElidedTextLabel(self._toolbar)
        self._summary.setObjectName("movix-media-panel-summary")
        self._summary.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Preferred,
        )
        self._summary.setFullText(self.tr("No media assets yet."))
        self._summary.setText(self.tr("No media assets yet."))
        self._scope_summary = _ElidedTextLabel(self._toolbar)
        self._scope_summary.setObjectName("movix-media-panel-scope-summary")
        self._scope_summary.setFullText("")
        self._scope_summary.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Preferred,
        )
        self._recheck_button = QToolButton(self._toolbar)
        self._recheck_button.setObjectName("movix-media-panel-recheck")
        self._recheck_button.setIcon(
            workspace_icon(_WorkspaceIcon.RETRY, self.palette())
        )
        self._recheck_button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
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
            workspace_icon(_WorkspaceIcon.RELINK, self.palette())
        )
        self._relink_button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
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
            workspace_icon(_WorkspaceIcon.REPLACE, self.palette())
        )
        self._replace_button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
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
            workspace_icon(_WorkspaceIcon.RESELECT, self.palette())
        )
        self._reselect_button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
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
        self._remove_button = QToolButton(self._toolbar)
        self._remove_button.setObjectName("movix-media-panel-remove")
        self._remove_button.setIcon(
            workspace_icon(_WorkspaceIcon.REMOVE, self.palette())
        )
        self._remove_button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
        self._remove_button.setText(self.tr("Remove from Project…"))
        self._remove_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._remove_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._remove_button.setToolTip(
            self.tr("Remove the selected Asset from the Project")
        )
        self._remove_button.setStatusTip(
            self.tr("Remove the selected Asset from the Project")
        )
        self._remove_button.setAccessibleName(
            self.tr("Remove the selected Asset from the Project")
        )
        self._remove_button.setEnabled(False)
        self._remove_button.clicked.connect(self._emit_remove)
        # The one explicit Media-card Add entry. It carries the same source the
        # card browse path loads into the Source Monitor and then runs the
        # existing Source -> Timeline Append command, so the target-track rule,
        # the source range, the ordered stream selection and every blocker stay
        # with their current owners.
        self._add_button = QToolButton(self._toolbar)
        self._add_button.setObjectName("movix-media-panel-add")
        self._add_button.setIcon(
            workspace_icon(_WorkspaceIcon.IMPORT, self.palette())
        )
        self._add_button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
        self._add_button.setText(self.tr("Append to Timeline"))
        self._add_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._add_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        add_hint = self.tr(
            "Append the selected media to the timeline. The Source patch "
            "target track and its stream selection decide where it lands."
        )
        self._add_button.setToolTip(add_hint)
        self._add_button.setStatusTip(add_hint)
        self._add_button.setAccessibleName(self.tr("Append to Timeline"))
        self._add_button.setEnabled(False)
        self._add_button.clicked.connect(self._emit_add)
        self._asset_action_buttons = (
            self._add_button,
            self._relink_button,
            self._replace_button,
            self._reselect_button,
            self._remove_button,
            self._recheck_button,
        )
        for button in self._asset_action_buttons:
            # Keep the toolbar's minimum small enough for the documented narrow
            # Media Panel; the density switch below then removes the text before
            # any label could be truncated.
            button.setMinimumWidth(_TOOLBAR_ACTION_MINIMUM_WIDTH)
        primary_row = QHBoxLayout()
        primary_row.setContentsMargins(0, 0, 0, 0)
        primary_row.setSpacing(4)
        primary_row.addWidget(import_button)
        primary_row.addStretch(1)
        primary_row.addWidget(self._scope_summary)
        primary_row.addWidget(self._summary)
        self._filter_layout = QGridLayout()
        self._filter_layout.setContentsMargins(0, 0, 0, 0)
        self._filter_layout.setSpacing(4)
        self._filter_layout_mode: int | None = None
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(4)
        for button in self._asset_action_buttons:
            action_row.addWidget(button)
        action_row.addStretch(1)
        toolbar_layout = QVBoxLayout(self._toolbar)
        toolbar_layout.setContentsMargins(8, 6, 8, 4)
        toolbar_layout.setSpacing(4)
        toolbar_layout.addLayout(primary_row)
        toolbar_layout.addLayout(self._filter_layout)
        toolbar_layout.addWidget(self._build_bin_bar())
        self._filter_combos: list[QComboBox] = []
        filter_row = QHBoxLayout()
        for suffix, title, options in (
            ("type", self.tr("Media type"), (
                (self.tr("All types"), "all"),
                (self.tr("Video"), "video"),
                (self.tr("Audio only"), "audio"),
            )),
            ("availability", self.tr("Media availability"), (
                (self.tr("All states"), "all"),
                (self.tr("Online"), "online"),
                (self.tr("Offline or missing"), "offline"),
                (self.tr("Changed"), "changed"),
                (self.tr("Needs attention"), "attention"),
            )),
            ("usage", self.tr("Media usage"), (
                (self.tr("All assets"), "all"),
                (self.tr("Used in Timeline"), "used"),
                (self.tr("Unused assets"), "unused"),
            )),
        ):
            combo = QComboBox(self._toolbar)
            combo.setObjectName(f"movix-media-panel-filter-{suffix}")
            combo.setAccessibleName(title)
            combo.setToolTip(title)
            combo.setMinimumContentsLength(1)
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            for label, value in options:
                combo.addItem(label, value)
            combo.currentIndexChanged.connect(self._emit_filters_changed)
            self._filter_combos.append(combo)
            filter_row.addWidget(combo)
        toolbar_layout.addLayout(filter_row)
        favorites_row = QHBoxLayout()
        favorites_row.setContentsMargins(0, 0, 0, 0)
        favorites_row.setSpacing(4)
        self._favorites_only = QToolButton(self._toolbar)
        self._favorites_only.setObjectName(
            "movix-media-panel-favorites-only"
        )
        self._favorites_only.setCheckable(True)
        self._favorites_only.setText(self.tr("★ Favorites"))
        self._favorites_only.setToolTip(self.tr("Show favorite assets only"))
        self._favorites_only.setAccessibleName(
            self.tr("Show favorite assets only")
        )
        self._favorites_only.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._favorites_only.toggled.connect(self.favorites_only_changed.emit)
        favorites_row.addWidget(self._favorites_only)
        favorites_row.addStretch(1)
        toolbar_layout.addLayout(favorites_row)
        audition_row = QHBoxLayout()
        audition_row.setContentsMargins(0, 0, 0, 0)
        audition_row.setSpacing(4)
        self._audition_button = QToolButton(self._toolbar)
        self._audition_button.setObjectName("movix-media-panel-audition")
        self._audition_button.setCheckable(True)
        self._audition_button.setText(self.tr("Audition"))
        self._audition_button.setToolTip(
            self.tr("Audition the selected audio asset")
        )
        self._audition_button.setAccessibleName(
            self.tr("Audition the selected audio asset")
        )
        self._audition_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._audition_button.setEnabled(False)
        self._audition_button.toggled.connect(self.audition_toggled.emit)
        audition_row.addWidget(self._audition_button)
        self._audition_position = QSlider(
            Qt.Orientation.Horizontal, self._toolbar
        )
        self._audition_position.setObjectName(
            "movix-media-panel-audition-position"
        )
        self._audition_position.setAccessibleName(
            self.tr("Audition position")
        )
        self._audition_position.setRange(0, 1000)
        self._audition_position.setEnabled(False)
        self._audition_position.sliderReleased.connect(self._emit_audition_seek)
        audition_row.addWidget(self._audition_position, 1)
        toolbar_layout.addLayout(audition_row)
        toolbar_layout.addLayout(action_row)
        self._feedback = _ElidedTextLabel(self._toolbar)
        self._feedback.setObjectName("movix-media-panel-feedback")
        self._feedback.setWordWrap(False)
        self._feedback.setVisible(False)
        toolbar_layout.addWidget(self._feedback)
        self._actions_text_minimum_width = self._measure_actions_text_width()
        self._apply_toolbar_density()

        self._empty_page = QWidget(self)
        self._empty_page.setObjectName("movix-media-panel-empty")
        empty_title = QLabel(self.tr("No media assets yet."), self._empty_page)
        empty_title.setObjectName("movix-media-panel-empty-title")
        empty_title.setWordWrap(True)
        self._empty_title = empty_title
        empty_action = QToolButton(self._empty_page)
        empty_action.setObjectName("movix-media-panel-empty-import")
        empty_action.setDefaultAction(import_action)
        empty_action.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        empty_action.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        empty_action.setIconSize(_MEDIA_TOOL_ICON_SIZE)
        empty_action.setIcon(
            workspace_icon(_WorkspaceIcon.IMPORT, self.palette())
        )
        empty_layout = QVBoxLayout(self._empty_page)
        empty_layout.setContentsMargins(12, 16, 12, 16)
        empty_layout.setSpacing(8)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_action, 0, Qt.AlignmentFlag.AlignLeft)
        empty_layout.addStretch(1)

        self._no_results_page = _UiEmptyState(
            self, title=self.tr("No matching assets.")
        )
        self._no_results_page.setObjectName("movix-media-panel-no-results")
        self._no_results_title = self._no_results_page.title

        self._asset_view = _MediaGridView(self)
        self._asset_view.selection_intended.connect(self._selection_changed)
        self._asset_view.selection_set_changed.connect(
            self._selection_set_changed
        )
        self._asset_view.asset_activated.connect(self.asset_activated.emit)
        self._asset_view.card_context_menu_requested.connect(
            self._open_card_context_menu
        )
        self._asset_view.favorite_toggled.connect(self.favorite_toggled.emit)
        self._asset_view.remove_requested.connect(self.remove_requested.emit)
        self._list_page = QWidget(self)
        self._list_page.setObjectName("movix-media-panel-list")
        self._list_page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        list_layout = QVBoxLayout(self._list_page)
        list_layout.setContentsMargins(0, 0, 0, 6)
        list_layout.setSpacing(6)
        list_layout.addWidget(self._asset_view, 1)

        self._content = QWidget(self)
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        content_layout.addWidget(self._toolbar)
        content_layout.addWidget(self._empty_page, 1)
        content_layout.addWidget(self._no_results_page, 1)
        content_layout.addWidget(self._list_page, 1)
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        browser = QWidget(self)
        browser_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, browser)
        browser_layout.setContentsMargins(0, 0, 0, 0)
        browser_layout.setSpacing(4)
        browser_layout.addWidget(self._bin_tree)
        browser_layout.addWidget(self._content, 1)
        self._browser_layout = browser_layout
        self._toolbar.installEventFilter(self)
        root_layout.addWidget(browser)
        self._import_result = _ElidedTextLabel(self._content)
        self._import_result.setObjectName("movix-media-panel-import-result")
        self._locate_import = QToolButton(self._content)
        self._locate_import.setObjectName("movix-media-panel-locate-import")
        self._locate_import.setText(self.tr("Locate imported assets"))
        self._locate_import.setAccessibleName(self.tr("Locate imported assets"))
        self._locate_import.clicked.connect(self.locate_import_requested.emit)
        self._import_result.hide()
        self._locate_import.hide()
        content_layout.insertWidget(1, self._import_result)
        content_layout.insertWidget(2, self._locate_import)
        self._show_empty()

    def _build_bin_bar(self) -> QWidget:
        """Build the controlled Media Bin navigation and organization row.

        The row is the single discoverable entry for browsing a bin scope and
        for creating, renaming and deleting bins plus moving the current
        selection. It only emits intent: Project truth stays in Core and every
        mutation still goes through the Workspace command Router.
        """

        bar = QWidget(self._toolbar)
        bar.setObjectName("movix-media-panel-bin-bar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        # Six compact actions share one narrow row; a tight gap keeps the last
        # one inside the bar at the minimum supported panel width.
        layout.setSpacing(2)
        self._bin_tree = QTreeWidget(self)
        self._bin_tree.setObjectName("movix-media-panel-bin-scope")
        self._bin_tree.setAccessibleName(self.tr("Media bin scope"))
        self._bin_tree.setHeaderHidden(True)
        self._bin_tree.setMinimumWidth(100)
        self._bin_tree.setMaximumWidth(_BIN_TREE_MAXIMUM_WIDTH)
        self._bin_tree.setIndentation(14)
        self._bin_tree.currentItemChanged.connect(
            lambda _current, _previous: self._emit_bin_scope_changed(0)
        )
        self._bin_tree_items: dict[str, QTreeWidgetItem] = {}
        self._bin_drop_hover: str | None = None
        self._list_mode_button = self._bin_tool_button(
            bar, "movix-media-panel-list-mode", self.tr("List view"),
            self.tr("Switch between cards and compact rows"),
            _WorkspaceIcon.VIEW_LIST,
        )
        self._list_mode_button.setCheckable(True)
        self._list_mode_button.toggled.connect(
            lambda compact: self._asset_view.set_compact(compact)
        )
        layout.addWidget(self._list_mode_button)
        self._bin_create_button = self._bin_tool_button(
            bar,
            "movix-media-panel-bin-create",
            self.tr("New Bin…"),
            self.tr("Create a media bin inside the current scope"),
            _WorkspaceIcon.BIN_ADD,
        )
        self._bin_create_button.clicked.connect(self._emit_bin_create)
        self._bin_rename_button = self._bin_tool_button(
            bar,
            "movix-media-panel-bin-rename",
            self.tr("Rename Bin…"),
            self.tr("Rename the media bin you are browsing"),
            _WorkspaceIcon.RENAME,
        )
        self._bin_rename_button.clicked.connect(self._emit_bin_rename)
        self._bin_delete_button = self._bin_tool_button(
            bar,
            "movix-media-panel-bin-delete",
            self.tr("Delete Bin…"),
            self.tr(
                "Delete the media bin you are browsing; its contents move up "
                "one level"
            ),
            _WorkspaceIcon.REMOVE,
        )
        self._bin_delete_button.clicked.connect(self._emit_bin_delete)
        self._move_button = self._bin_tool_button(
            bar,
            "movix-media-panel-move-to-bin",
            self.tr("Move to Bin"),
            self.tr("Move the selected assets into a media bin"),
            _WorkspaceIcon.BIN_MOVE,
        )
        self._move_menu = QMenu(self._move_button)
        self._move_button.setMenu(self._move_menu)
        self._move_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self._edit_metadata_button = self._bin_tool_button(
            bar,
            "movix-media-panel-edit-metadata",
            self.tr("Asset Info…"),
            self.tr(
                "Edit the display name, notes and tags of the selected asset"
            ),
            _WorkspaceIcon.INFO,
        )
        self._edit_metadata_button.clicked.connect(
            self._emit_asset_metadata
        )
        # Session-only proxy policy of the selected assets. It is separate from
        # the Program Monitor raster quality choice: "proxy" decides which file
        # is decoded, the quality tier decides how large the preview raster is.
        self._proxy_mode_button = self._bin_tool_button(
            bar,
            "movix-media-panel-proxy-mode",
            self.tr("Proxy: Auto"),
            self.tr(
                "Choose whether Preview and Timeline may decode a proxy for "
                "the selected media; Export always reads the original media"
            ),
            _WorkspaceIcon.PROXY,
        )
        self._proxy_mode_menu = QMenu(self._proxy_mode_button)
        self._proxy_mode_actions = {}
        for mode, label, hint in (
            (
                "auto",
                self.tr("Auto"),
                self.tr(
                    "Decide from the imported source facts and real playback "
                    "performance"
                ),
            ),
            (
                "force",
                self.tr("Generate proxy"),
                self.tr(
                    "Always generate and prefer a proxy for this media, "
                    "whatever its size"
                ),
            ),
            (
                "off",
                self.tr("Off"),
                self.tr(
                    "Never generate or decode a proxy for this media; existing "
                    "proxy files are kept for other labels"
                ),
            ),
        ):
            action = self._proxy_mode_menu.addAction(label)
            action.setObjectName(
                f"movix-media-panel-proxy-mode-{mode}"
            )
            action.setCheckable(True)
            action.setToolTip(hint)
            action.setStatusTip(hint)
            action.triggered.connect(
                lambda _checked=False, value=mode: (
                    self._emit_proxy_mode(value)
                )
            )
            self._proxy_mode_actions[mode] = action
        self._proxy_mode_button.setMenu(self._proxy_mode_menu)
        self._proxy_mode_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        self._proxy_mode_button.setEnabled(False)
        self._proxy_modes: dict[str, str] = {}
        # One explicit retry entry inside the same menu. It is only reachable
        # while the selection really has a failed generation this label may
        # ask for again; a queued, generating or verified proxy has no retry.
        self._proxy_retry_action = QAction(
            self.tr("Retry proxy generation"),
            self._proxy_mode_menu,
        )
        self._proxy_retry_action.setObjectName(
            "movix-media-panel-proxy-retry"
        )
        retry_hint = self.tr(
            "Generate the proxy again for the selected media after a failed "
            "attempt"
        )
        self._proxy_retry_action.setToolTip(retry_hint)
        self._proxy_retry_action.setStatusTip(retry_hint)
        self._proxy_retry_action.triggered.connect(self._emit_proxy_retry)
        self._proxy_retry_action.setEnabled(False)
        self._proxy_mode_menu.addSeparator()
        self._proxy_mode_menu.addAction(self._proxy_retry_action)
        self._proxy_retry_available = False
        for widget in (
            self._bin_create_button,
            self._bin_rename_button,
            self._bin_delete_button,
            self._move_button,
            self._edit_metadata_button,
            self._proxy_mode_button,
        ):
            layout.addWidget(widget)
        self._bin_scope_rows: tuple[_MediaPanelBinScope, ...] = ()
        self._scope_asset_count = 0
        self._bin_rename_button.setEnabled(False)
        self._bin_delete_button.setEnabled(False)
        self._move_button.setEnabled(False)
        self._edit_metadata_button.setEnabled(False)
        return bar

    def _bin_tool_button(
        self,
        parent: QWidget,
        object_name: str,
        text: str,
        hint: str,
        icon: _WorkspaceIcon | None = None,
    ) -> QToolButton:
        """One bin-bar entry: an icon with its label, never bare text.

        The same button drops to icon-only on a narrow bar, so the row always
        shows a mark instead of an ellipsis.
        """

        button = QToolButton(parent)
        button.setObjectName(object_name)
        button.setText(text)
        button.setToolTip(hint)
        button.setStatusTip(hint)
        button.setAccessibleName(text)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        if icon is not None:
            button.setIcon(workspace_icon(icon, self.palette()))
            button.setIconSize(_MEDIA_TOOL_ICON_SIZE)
        # The bin bar is a secondary utility row: it keeps one compact icon per
        # entry in every panel width, with the label in the tooltip and the
        # accessible name. A row of elided words is not a readable row.
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setMinimumWidth(_TOOLBAR_ACTION_MINIMUM_WIDTH)
        return button

    def bin_scopes(self) -> tuple[_MediaPanelBinScope, ...]:
        return self._bin_scope_rows

    def current_bin_scope(self) -> str:
        item = self._bin_tree.currentItem()
        data = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        return data if isinstance(data, str) else MEDIA_BIN_SCOPE_ALL

    def set_bin_scopes(
        self,
        scopes: tuple[_MediaPanelBinScope, ...],
        *,
        current: str,
    ) -> None:
        """Publish the persistent bin hierarchy as browse scopes.

        The current scope is a per-tab session value; this only rebuilds the
        presented selector and keeps the current choice when the bin still
        exists (otherwise the runtime already fell back to all assets).
        """

        hierarchy_changed = scopes != self._bin_scope_rows
        self._bin_scope_rows = scopes
        known = {scope.key for scope in scopes}
        if current not in known:
            current = MEDIA_BIN_SCOPE_ALL
        expanded = {
            key for key, item in self._bin_tree_items.items()
            if item.isExpanded()
        }
        previous_keys = set(self._bin_tree_items)
        self._bin_tree.blockSignals(True)
        try:
            if hierarchy_changed:
                self._bin_tree.clear()
                self._bin_tree_items = {}
                parents: dict[int, QTreeWidgetItem] = {}
                for scope in scopes:
                    parent = parents.get(scope.depth - 1)
                    item = QTreeWidgetItem([scope.name or scope.label])
                    item.setData(0, Qt.ItemDataRole.UserRole, scope.key)
                    item.setToolTip(0, scope.path or scope.label)
                    if scope.bin_id and parent is not None:
                        parent.addChild(item)
                    else:
                        self._bin_tree.addTopLevelItem(item)
                    if scope.bin_id:
                        parents[scope.depth] = item
                    item.setExpanded(scope.key in expanded
                                     or scope.key not in previous_keys)
                    self._bin_tree_items[scope.key] = item
            self._bin_tree.setCurrentItem(self._bin_tree_items.get(current))
        finally:
            self._bin_tree.blockSignals(False)
        self._bin_tree.setAccessibleDescription(
            self._bin_tree.currentItem().toolTip(0)
            if self._bin_tree.currentItem() else ""
        )
        is_bin = current not in {
            MEDIA_BIN_SCOPE_ALL,
            MEDIA_BIN_SCOPE_UNCLASSIFIED,
        }
        self._bin_rename_button.setEnabled(is_bin)
        self._bin_delete_button.setEnabled(is_bin)
        self._rebuild_move_menu()
        self._update_selection_actions()

    def _rebuild_move_menu(self) -> None:
        self._move_menu.clear()
        for scope in self._bin_scope_rows:
            if scope.key == MEDIA_BIN_SCOPE_ALL:
                continue
            action = self._move_menu.addAction(scope.path or scope.label)
            action.setObjectName(f"movix-media-panel-move-to-{scope.key}")
            action.triggered.connect(
                lambda _checked=False, key=scope.key: (
                    self._emit_assets_move(key)
                )
            )

    def bin_drop_scope(self, position: object) -> str | None:
        """Resolve a bin under the global pointer without changing selection."""

        point = position.toPoint() if hasattr(position, "toPoint") else position
        local = self._bin_tree.viewport().mapFromGlobal(point)
        item = self._bin_tree.itemAt(local)
        if item is None or not self._bin_tree.isVisible():
            return None
        key = item.data(0, Qt.ItemDataRole.UserRole)
        return key if key != MEDIA_BIN_SCOPE_ALL else None

    def show_bin_drop_target(self, position: object | None) -> None:
        """Highlight the destination with the existing palette."""

        key = self.bin_drop_scope(position) if position is not None else None
        if key == self._bin_drop_hover:
            return
        previous = self._bin_tree_items.get(self._bin_drop_hover)
        if previous is not None:
            previous.setBackground(0, QBrush())
            previous.setForeground(0, QBrush())
        self._bin_drop_hover = key
        item = self._bin_tree_items.get(key)
        if item is not None:
            palette = self._bin_tree.palette()
            item.setBackground(0, palette.highlight())
            item.setForeground(0, palette.highlightedText())

    def show_import_result(self, text: str, *, can_locate: bool) -> None:
        """Show the last committed batch as one line plus its full detail.

        The label paints one elided line so a batch never pushes the Asset view
        down; the complete per-file breakdown stays available in its tooltip.
        """

        lines = text.splitlines()
        summary = lines[0] if lines else ""
        self._import_result.setFullText(summary)
        if len(lines) > 1:
            self._import_result.setToolTip(text)
        self._import_result.show()
        self._locate_import.setVisible(can_locate)

    def _emit_bin_scope_changed(self, _index: int) -> None:
        self.bin_scope_changed.emit(self.current_bin_scope())

    def _emit_bin_create(self) -> None:
        current = self.current_bin_scope()
        parent = (
            ""
            if current in {MEDIA_BIN_SCOPE_ALL, MEDIA_BIN_SCOPE_UNCLASSIFIED}
            else current
        )
        self.bin_create_requested.emit(parent)

    def _emit_bin_rename(self) -> None:
        current = self.current_bin_scope()
        if current in {MEDIA_BIN_SCOPE_ALL, MEDIA_BIN_SCOPE_UNCLASSIFIED}:
            return
        self.bin_rename_requested.emit(current)

    def _emit_bin_delete(self) -> None:
        current = self.current_bin_scope()
        if current in {MEDIA_BIN_SCOPE_ALL, MEDIA_BIN_SCOPE_UNCLASSIFIED}:
            return
        self.bin_delete_requested.emit(current)

    def _emit_assets_move(self, scope_key: str) -> None:
        asset_ids = self._asset_view.selected_asset_ids
        if not asset_ids:
            return
        target = (
            None if scope_key == MEDIA_BIN_SCOPE_UNCLASSIFIED else scope_key
        )
        self.assets_move_requested.emit(tuple(asset_ids), target)

    def _emit_asset_metadata(self) -> None:
        asset_id = self._selected_asset_id_for_actions()
        if not asset_id:
            return
        self.asset_metadata_requested.emit(asset_id)

    def _selection_set_changed(self, _asset_ids: object) -> None:
        self._update_selection_actions()

    def _update_selection_actions(self) -> None:
        selected = self._asset_view.selected_asset_ids
        self._move_button.setEnabled(bool(selected))
        self._edit_metadata_button.setEnabled(len(selected) == 1)
        self._proxy_mode_button.setEnabled(bool(selected))
        self._refresh_proxy_mode_projection()

    def _emit_proxy_mode(self, mode: str) -> None:
        asset_ids = tuple(self._asset_view.selected_asset_ids)
        if not asset_ids:
            return
        self.proxy_mode_requested.emit(asset_ids, mode)

    def _emit_proxy_retry(self) -> None:
        asset_ids = tuple(self._asset_view.selected_asset_ids)
        if not asset_ids:
            return
        self.proxy_retry_requested.emit(asset_ids)

    def set_proxy_retry_available(self, available: bool) -> None:
        """Project whether the selection offers an explicit retry.

        The runtime decides it from the typed scheduler status and this label's
        session mode; the widget never inspects media facts itself. An
        unchanged projection is a no-op because the Media Panel re-publishes
        its rows on every refresh.
        """

        if not isinstance(available, bool):
            raise TypeError("available must be a bool")
        if available == self._proxy_retry_available:
            return
        self._proxy_retry_available = available
        self._refresh_proxy_mode_projection()

    def proxy_retry_enabled(self) -> bool:
        """Whether the retry entry of the proxy menu is reachable."""

        return self._proxy_retry_action.isEnabled()

    def set_proxy_modes(self, modes: object) -> None:
        """Project the session proxy mode of the current selection.

        ``modes`` maps Asset id to ``auto``/``force``/``off``. A mixed selection
        shows no checked action and a neutral label, so the menu never implies a
        single mode the assets do not share. The media panel re-publishes its
        rows often, so an unchanged projection is a no-op instead of new work on
        every refresh.
        """

        if not isinstance(modes, dict):
            modes = {}
        resolved = {str(key): str(value) for key, value in modes.items()}
        if resolved == self._proxy_modes:
            return
        self._proxy_modes = resolved
        self._refresh_proxy_mode_projection()

    def proxy_mode_projection(self) -> tuple[str, str]:
        """Return (mode token or "", label) the proxy control currently shows."""

        selected = tuple(self._asset_view.selected_asset_ids)
        values = {
            self._proxy_modes.get(asset_id) for asset_id in selected
        }
        if not selected or len(values) != 1:
            return "", self.tr("Proxy: Mixed")
        mode = values.pop()
        labels = {
            "auto": self.tr("Proxy: Auto"),
            "force": self.tr("Proxy: Generate"),
            "off": self.tr("Proxy: Off"),
        }
        return (mode or "", labels.get(mode, self.tr("Proxy: Mixed")))

    def _refresh_proxy_mode_projection(self) -> None:
        mode, label = self.proxy_mode_projection()
        self._proxy_mode_button.setText(label)
        for value, action in self._proxy_mode_actions.items():
            action.blockSignals(True)
            action.setChecked(value == mode)
            action.blockSignals(False)
        self._proxy_retry_action.setEnabled(
            self._proxy_retry_available
            and bool(self._asset_view.selected_asset_ids)
        )

    @property
    def projections(self) -> tuple[_MediaPanelAssetProjection, ...]:
        return self._projections

    @property
    def asset_view(self) -> _MediaGridView:
        """The Asset grid view; selection and drag intent live in its owner."""

        return self._asset_view

    def set_projections(
        self,
        projections: tuple[_MediaPanelAssetProjection, ...],
        *,
        selected_asset_id: str | None,
        total_asset_count: int,
        selected_asset_ids: tuple[str, ...] = (),
        scope_label: str = "",
        scope_asset_count: int = 0,
    ) -> None:
        self._projections = projections
        self._scope_asset_count = scope_asset_count
        open_hint = self.tr(
            "Double-click or press Enter to open in the Source Monitor"
        )
        self._asset_view.set_contents(
            tuple(
                _card_content(projection, open_hint=open_hint)
                for projection in projections
            ),
            selected_asset_id=selected_asset_id,
            selected_asset_ids=selected_asset_ids,
        )
        if scope_label:
            self._scope_summary.setFullText(
                _scope_summary_text(
                    scope_label,
                    visible=len(projections),
                    in_scope=scope_asset_count,
                )
            )
        if projections:
            self._list_page.show()
            self._empty_page.hide()
            self._no_results_page.hide()
            self._summary.setFullText(_panel_summary_text(projections))
            self._update_action_states()
            return
        if scope_asset_count:
            # The scope owns assets that the current search/filter hides.
            self._show_no_results()
        else:
            # The scope itself is empty, which is an empty state, not a miss.
            self._show_empty()

    def _show_empty(self) -> None:
        self._empty_page.show()
        self._no_results_page.hide()
        self._list_page.hide()
        self._asset_view.set_contents((), selected_asset_id=None)
        scope = self.current_bin_scope()
        message = (
            self.tr("No media assets yet.")
            if scope == MEDIA_BIN_SCOPE_ALL
            else self.tr("This media bin has no assets yet.")
        )
        self._summary.setFullText(message)
        self._empty_title.setText(message)
        self._disable_asset_actions()

    def _show_no_results(self) -> None:
        self._empty_page.hide()
        self._no_results_page.show()
        self._list_page.hide()
        self._asset_view.set_contents((), selected_asset_id=None)
        message = self.tr("No matching assets.")
        if (
            self.current_bin_scope() != MEDIA_BIN_SCOPE_ALL
            and not self._scope_asset_count
        ):
            message = self.tr("This media bin has no assets yet.")
        self._summary.setFullText(message)
        self._no_results_title.setText(message)
        self._disable_asset_actions()

    def _disable_asset_actions(self) -> None:
        self._add_button.setEnabled(False)
        self._relink_button.setEnabled(False)
        self._replace_button.setEnabled(False)
        self._reselect_button.setEnabled(False)
        self._remove_button.setEnabled(False)
        self._recheck_button.setEnabled(False)
        self._audition_button.setEnabled(False)
        self._audition_position.setEnabled(False)

    def audition_enabled(self) -> bool:
        """Whether the current selection can own an audition."""

        return bool(self._selected_asset_id_for_actions())

    def _selected_asset_id_for_actions(self) -> str:
        projection = self._selected_projection()
        return "" if projection is None else projection.asset_id

    def set_audition_projection(
        self,
        *,
        playing: bool,
        position_fraction: float,
        enabled: bool,
        rejected: str = "",
    ) -> None:
        """Project the session-only audition state onto the toolbar."""

        self._audition_button.setEnabled(enabled)
        self._audition_button.blockSignals(True)
        self._audition_button.setChecked(playing)
        self._audition_button.blockSignals(False)
        self._audition_position.setEnabled(enabled)
        if not self._audition_position.isSliderDown():
            self._audition_position.setValue(
                int(round(min(1.0, max(0.0, position_fraction)) * 1000))
            )
        if rejected:
            self.show_feedback(rejected)

    def _emit_audition_seek(self) -> None:
        self.audition_seeked.emit(
            self._audition_position.value() / 1000.0
        )

    def show_feedback(self, text: str) -> None:
        """Show one explicit, translated reason for a refused Add entry."""

        self._feedback.setFullText(text)
        self._feedback.setText(text)
        self._feedback.setVisible(bool(text))

    def clear_feedback(self) -> None:
        self.show_feedback("")

    def feedback_text(self) -> str:
        return self._feedback.text() if self._feedback.isVisible() else ""

    def _selection_changed(self, asset_id: str) -> None:
        # A refusal belongs to the Asset it was reported for.
        self.clear_feedback()
        self._update_action_states()
        self._audition_button.setEnabled(bool(asset_id))
        self._audition_position.setEnabled(bool(asset_id))
        self.selection_intended.emit(asset_id)

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        self._apply_toolbar_density()

    def eventFilter(self, watched: object, event: object) -> bool:
        # The Asset toolbar is the only widget whose width constrains the
        # filter row; the panel can be resized without the toolbar geometry
        # being final yet, so re-apply once the real width is known.
        if (
            watched is self._toolbar
            and event.type() == QEvent.Type.Resize
        ):
            self._apply_toolbar_density()
        return super().eventFilter(watched, event)

    def _apply_toolbar_density(self) -> None:
        """Keep every Asset action reachable when the panel is narrow.

        A label that only fits by ellipsis is worse than no label: the row drops
        to icon-only (with tooltips) as soon as the real labels would not fit
        together. The requirement is measured once from the buttons themselves,
        so a translation that makes a label longer moves the threshold with it.
        """

        self._layout_bin_tree()
        self._layout_filter_controls()
        width = self._toolbar.width() or self.width()
        if self._actions_text_minimum_width <= 0:
            return
        # The two rows share one decision: at 356 logical pixels the bin bar
        # alone would need every label elided, so both drop to icon-only.
        style = (
            Qt.ToolButtonStyle.ToolButtonIconOnly
            if width < self._actions_text_minimum_width
            else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        for buttons, required in self._density_rows():
            style = (
                Qt.ToolButtonStyle.ToolButtonIconOnly
                if width < required
                else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            )
            if buttons[0].toolButtonStyle() == style:
                continue
            for button in buttons:
                button.setToolButtonStyle(style)

    def _density_rows(self) -> tuple[tuple[tuple[QToolButton, ...], int], ...]:
        """Each icon+label row with the width its labels really need."""

        return (
            (self._asset_action_buttons, self._actions_text_minimum_width),
        )

    def _bin_bar_buttons(self) -> tuple[QToolButton, ...]:
        return (
            self._list_mode_button,
            self._bin_create_button,
            self._bin_rename_button,
            self._bin_delete_button,
            self._move_button,
            self._edit_metadata_button,
            self._proxy_mode_button,
        )

    def _density_buttons(self) -> tuple[QToolButton, ...]:
        """Every toolbar entry that pairs an icon with a label."""

        return self._asset_action_buttons + self._bin_bar_buttons()

    def _measure_actions_text_width(self) -> int:
        """Width the action row needs to show every label uncut."""

        return _row_text_minimum(
            self._asset_action_buttons, self._action_row_spacing()
        )

    def _action_row_spacing(self) -> int:
        return 4

    def _layout_bin_tree(self) -> None:
        """Keep the bin tree usable without shrinking the Asset view.

        Wide panels get the familiar navigation column; narrow panels stack
        the same tree above the Asset view so the toolbar and the cards keep
        the full panel width. Only presentation changes: the tree keeps its
        items, expansion, current scope and drag-target owner.
        """

        stacked = self.width() < _BIN_TREE_COLUMN_MINIMUM_PANEL_WIDTH
        if stacked == self._bin_tree_stacked or self._browser_layout is None:
            return
        self._bin_tree_stacked = stacked
        self._browser_layout.setDirection(
            QBoxLayout.Direction.TopToBottom
            if stacked
            else QBoxLayout.Direction.LeftToRight
        )
        self._bin_tree.setMinimumWidth(0 if stacked else 100)
        self._bin_tree.setMaximumWidth(
            16_777_215 if stacked else _BIN_TREE_MAXIMUM_WIDTH
        )
        self._bin_tree.setMaximumHeight(
            _BIN_TREE_STACKED_MAXIMUM_HEIGHT if stacked else 16_777_215
        )

    def _layout_filter_controls(self) -> None:
        controls = (
            self._search_edit,
            self._sort_field_combo,
            self._sort_direction_combo,
        )
        widths = tuple(
            max(widget.minimumWidth(), widget.minimumSizeHint().width())
            for widget in controls
        )
        margins = self._toolbar.layout().contentsMargins()
        available = (
            self._toolbar.width() or self.width()
        ) - margins.left() - margins.right()
        gap = self._filter_layout.spacing()
        mode = (
            1 if available >= sum(widths) + 2 * gap
            else 2 if available >= sum(widths[1:]) + gap
            else 3
        )
        if mode == self._filter_layout_mode:
            return
        self._filter_layout_mode = mode
        for widget in controls:
            self._filter_layout.removeWidget(widget)
        for column in range(3):
            self._filter_layout.setColumnStretch(column, 0)
        if mode == 1:
            for column, widget in enumerate(controls):
                self._filter_layout.addWidget(widget, 0, column)
            self._filter_layout.setColumnStretch(0, 1)
        elif mode == 2:
            self._filter_layout.addWidget(controls[0], 0, 0, 1, 2)
            self._filter_layout.addWidget(controls[1], 1, 0)
            self._filter_layout.addWidget(controls[2], 1, 1)
        else:
            for row, widget in enumerate(controls):
                self._filter_layout.addWidget(widget, row, 0)
            self._filter_layout.setColumnStretch(0, 1)

    def _selected_projection(self) -> _MediaPanelAssetProjection | None:
        asset_id = self._asset_view.selected_asset_id
        if asset_id is None:
            return None
        return next(
            (
                projection
                for projection in self._projections
                if projection.asset_id == asset_id
            ),
            None,
        )

    def _update_action_states(self) -> None:
        """Enable exactly the Asset actions the current selection allows.

        The Asset detail itself lives on the card hover tooltip now, so this
        only mirrors the selection into the toolbar entries.
        """

        self._update_selection_actions()
        projection = self._selected_projection()
        if projection is None:
            self._disable_asset_actions()
            return
        # Adding stays reachable for every selected Asset: whether the Source
        # patch target really accepts it is the placement owner's decision and
        # its structured blocker is reported back to this panel.
        self._add_button.setEnabled(projection.status_token != "checking")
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
        # Removal depends on the persistent reference set, not on any media
        # observation, so it stays reachable while a check is running.
        self._remove_button.setEnabled(True)
        # Audition follows the selected Asset like the other card actions. A
        # tab return or a re-projected selection must not leave it disabled.
        self._audition_button.setEnabled(True)
        self._audition_position.setEnabled(True)

    def _open_card_context_menu(
        self, asset_id: str, global_position: object
    ) -> None:
        """Offer this card's applicable entries where the user right-clicked.

        The entries are the panel's own toolbar buttons, so their label, icon,
        enabled state and effect stay one projection. Selecting the card first
        is the gesture users read as "act on this".
        """

        self._selection_changed(asset_id)
        entries = (
            (self._add_button, self.tr("Add to Timeline")),
            (self._relink_button, self.tr("Relink Media…")),
            (self._replace_button, self.tr("Replace Media…")),
            (self._reselect_button, self.tr("Reselect Streams…")),
            (self._recheck_button, self.tr("Recheck selected media")),
            (self._remove_button, self.tr("Remove from Project…")),
        )
        menu = QMenu(self)
        menu.setObjectName("movix-media-card-context-menu")
        for button, label in entries:
            action = menu.addAction(button.icon(), label)
            action.setObjectName(f"{button.objectName()}-menu-entry")
            action.setEnabled(button.isEnabled())
            action.triggered.connect(button.click)
        self._card_context_menu = menu
        menu.popup(global_position)

    def _emit_recheck(self) -> None:
        projection = self._selected_projection()
        if projection is not None:
            self.recheck_requested.emit(projection.asset_id)

    def _emit_relink(self) -> None:
        projection = self._selected_projection()
        if projection is not None:
            self.relink_requested.emit(projection.asset_id)

    def _emit_replace(self) -> None:
        projection = self._selected_projection()
        if projection is not None and projection.status_token == "changed":
            self.replace_requested.emit(projection.asset_id)

    def _emit_reselect_streams(self) -> None:
        projection = self._selected_projection()
        if projection is not None and projection.status_token != "checking":
            self.reselect_streams_requested.emit(projection.asset_id)

    def _emit_remove(self) -> None:
        projection = self._selected_projection()
        if projection is not None:
            self.remove_requested.emit(projection.asset_id)

    def _emit_add(self) -> None:
        projection = self._selected_projection()
        if projection is None or projection.status_token == "checking":
            return
        self.add_to_timeline_requested.emit(projection.asset_id)

    def _emit_search_changed(self, text: str) -> None:
        self.search_changed.emit(text)

    def _emit_filters_changed(self, _index: int) -> None:
        self.filters_changed.emit(
            *(combo.currentData() for combo in self._filter_combos)
        )

    def _emit_sort_changed(self, _index: int) -> None:
        field = self._sort_field_combo.currentData()
        direction = self._sort_direction_combo.currentData()
        if isinstance(field, str) and isinstance(direction, str):
            self.sort_changed.emit(field, direction)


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
        proxy_generation_scheduler: ProxyGenerationScheduler | None = None,
        decode_source_resolver: RuntimeDecodeSourceResolver | None = None,
        proxy_policy: ProxyPolicyOwner | None = None,
    ) -> None:
        super().__init__(parent)
        if not _is_media_panel_project(project):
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
        if proxy_generation_scheduler is not None and not isinstance(
            proxy_generation_scheduler, ProxyGenerationScheduler
        ):
            raise TypeError(
                "proxy_generation_scheduler must be a "
                "ProxyGenerationScheduler"
            )
        if decode_source_resolver is not None and not isinstance(
            decode_source_resolver, RuntimeDecodeSourceResolver
        ):
            raise TypeError(
                "decode_source_resolver must be a RuntimeDecodeSourceResolver"
            )
        if proxy_policy is not None and not isinstance(
            proxy_policy, ProxyPolicyOwner
        ):
            raise TypeError("proxy_policy must be a ProxyPolicyOwner")
        self._proxy_policy = proxy_policy
        self._proxy_scheduler = proxy_generation_scheduler
        self._decode_source_resolver = decode_source_resolver
        self._proxy_status: dict[str, ProxyWorkStatus] = {}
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
        self._signals.proxy_status.connect(
            self._accept_proxy_status,
            Qt.ConnectionType.QueuedConnection,
        )
        if self._proxy_scheduler is not None:
            # The scheduler owns generation; this runtime only projects its
            # typed status. The listener may be called from the generation
            # worker, so delivery goes through a queued Qt signal.
            self._proxy_status_listener = self._signals.proxy_status.emit
            self._proxy_scheduler.add_status_listener(
                self._proxy_status_listener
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
        self._thumbnail_states: dict[str, MediaSampleState] = {}
        self._thumbnail_artifacts: dict[
            str, RepresentativeThumbnailArtifact
        ] = {}
        self._checking_asset_ids: set[str] = set()
        self._observed_results: dict[str, _MediaPanelObservedResult] = {}
        self._cancelled_asset_ids: set[str] = set()
        self._selected_asset_id: str | None = None
        self._selected_asset_ids: tuple[str, ...] = ()
        self._bin_scope: str = MEDIA_BIN_SCOPE_ALL
        self._rows: dict[str, _MediaPanelAssetProjection] = {}
        self._search_text = ""
        self._type_filter = "all"
        self._availability_filter = "all"
        self._usage_filter = "all"
        self._favorites_only = False
        self._favorite_keys: frozenset[str] = frozenset()
        self._sort_field = _MediaPanelSortField.IMPORT_ORDER
        self._sort_direction = _MediaPanelSortDirection.ASCENDING
        self._last_import_ids: tuple[str, ...] = ()
        self.panel.locate_import_requested.connect(self.locate_imported_assets)
        self.panel.selection_intended.connect(self.select_asset)
        self.panel.recheck_requested.connect(self.recheck_selected)
        self.panel.search_changed.connect(self.set_search_text)
        self.panel.sort_changed.connect(self.set_sort)
        self.panel.filters_changed.connect(self.set_filters)
        self.panel.favorites_only_changed.connect(self.set_favorites_only)
        self.panel.bin_scope_changed.connect(self.set_bin_scope)
        self.panel.proxy_mode_requested.connect(self._proxy_mode_requested)
        self.panel.proxy_retry_requested.connect(
            self._proxy_retry_requested
        )
        self.panel.asset_view.selection_set_changed.connect(
            self.set_selected_assets
        )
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
    def selected_asset_ids(self) -> tuple[str, ...]:
        """The ordered tab selection, including the primary identity."""

        return self._selected_asset_ids

    @property
    def selected_bin_id(self) -> str | None:
        """The bin a new import started now should file new Assets into.

        ``None`` means "unclassified": the panel is browsing all assets or the
        unclassified scope, so a new import is not silently filed somewhere the
        user cannot see.
        """

        if self._bin_scope in {
            MEDIA_BIN_SCOPE_ALL,
            MEDIA_BIN_SCOPE_UNCLASSIFIED,
        }:
            return None
        return self._bin_scope

    @property
    def bin_scope(self) -> str:
        return self._bin_scope

    @property
    def is_suspended(self) -> bool:
        return self._suspended

    def refresh_project(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Media Panel runtime is closed")
        if not _is_media_panel_project(project):
            raise TypeError("project must be a Project")
        if project.id != self._project.id:
            raise ValueError("Media Panel Project identity cannot change")
        previous = self._project
        previous_assets = {asset.id: asset for asset in previous.assets}
        self._project = project
        self._project_revision = _revision(project_revision, "project_revision")
        previous_facts = {
            asset.id: _media_facts(asset) for asset in previous.assets
        }
        current_ids = {asset.id for asset in project.assets}
        removed = {asset.id for asset in previous.assets} - current_ids
        changed = {
            asset.id
            for asset in project.assets
            if previous_facts.get(asset.id) != _media_facts(asset)
            or previous_assets[asset.id].validation != asset.validation
        }
        # A *newly added* Asset is the ordinary import path: it must be allowed
        # to reuse an unchanged file's retained observation (importing the same
        # file twice is the documented reuse win). Completing background
        # verification upgrades evidence for the same target; it must reuse
        # that completed observation rather than start another full scan.
        relinked = {
            asset.id
            for asset in project.assets
            if asset.id in changed and asset.id in previous_assets
            and previous_facts[asset.id] != _media_facts(asset)
            and not (
                not previous_assets[asset.id].validation.is_full_scan_ready
                and asset.validation.is_full_scan_ready
                and previous_assets[asset.id].semantic_media_target
                == asset.semantic_media_target
                and previous_assets[asset.id].confirmed_stream_ids
                == asset.confirmed_stream_ids
            )
        }
        # A Project edit that does not change any Asset media fact (for example
        # a Timeline move) must keep every already accepted observation,
        # thumbnail artifact and in-flight request. Only media-fact changes,
        # removals and new Assets re-observe or reset a thumbnail.
        if removed:
            self._stop_active_batches(
                stale=True,
                record_cancellation=True,
                asset_ids=removed,
            )
            self._stop_active_thumbnails(stale=True, asset_ids=removed)
            self._cancelled_asset_ids.difference_update(removed)
        for asset_id in removed | changed:
            self._observed_results.pop(asset_id, None)
            self._thumbnail_states.pop(asset_id, None)
            self._thumbnail_artifacts.pop(asset_id, None)
        keep_asset_ids = {
            asset.id
            for asset in project.assets
            if asset.id not in changed
            and asset.id in self._observed_results
            # An Asset with retained evidence may still be mid-Re-check: only
            # evidence whose check has actually *finished* is keepable.
            and asset.id not in self._checking_asset_ids
        }
        self._start(
            project,
            self._project_revision,
            keep_asset_ids=keep_asset_ids,
            # An explicit Recheck still in flight stays a fresh physical
            # observation across Project edits; it must never degrade into a
            # retained reuse while the user is waiting for that check.
            # Relink/Replace/Stream Reselect change the Asset media facts, so
            # their re-observation is forced too instead of trusting a cached
            # result for the previous target/baseline.
            force_refresh_ids=self._forced_asset_ids() | frozenset(relinked),
        )

    def _forced_asset_ids(self) -> frozenset[str]:
        """Assets whose in-flight check was an explicit, forced Recheck."""

        return frozenset(
            request.asset_id
            for gate in self._gates.values()
            for request in gate.plan.request.requests
            if request.force_refresh
        )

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
        if not _is_media_panel_project(project):
            return
        if (
            project.id != self._project.id
            or state.session_id != self._session_id
            or state.project_revision != self._project_revision
        ):
            return
        self._start(project, self._project_revision)

    def record_import_result(self, text: str, asset_ids: tuple[str, ...]) -> None:
        if self._closed:
            return
        self._last_import_ids = asset_ids
        self.panel.show_import_result(text, can_locate=bool(asset_ids))

    @Slot()
    def locate_imported_assets(self) -> None:
        """Reveal the last successful batch without mutating the Project."""

        if self._closed:
            return
        ids = tuple(value for value in self._last_import_ids
                    if any(asset.id == value for asset in self._project.assets))
        self.panel._search_edit.clear()
        for combo in self.panel._filter_combos:
            combo.setCurrentIndex(0)
        self.panel._favorites_only.setChecked(False)
        self._selected_asset_ids = ids
        self._selected_asset_id = ids[0] if ids else None
        self.set_bin_scope(MEDIA_BIN_SCOPE_ALL)
        self._publish_rows()
        self.panel.asset_view._ensure_selected_visible()
        self.panel.asset_view.setFocus()

    @Slot(str)
    def select_asset(self, asset_id: str) -> None:
        if self._closed or asset_id not in self._rows:
            return
        self._selected_asset_id = asset_id
        self._selected_asset_ids = (asset_id,)

    @Slot(object)
    def set_selected_assets(self, asset_ids: object) -> None:
        """Store one ordered multi-selection and keep the primary identity."""

        if self._closed:
            return
        values = tuple(
            asset_id
            for asset_id in dict.fromkeys(tuple(asset_ids or ()))
            if asset_id in self._rows
        )
        if values == self._selected_asset_ids:
            return
        self._selected_asset_ids = values
        if values:
            if self._selected_asset_id not in values:
                self._selected_asset_id = values[-1]
        else:
            self._selected_asset_id = None
        self._publish_proxy_modes()

    @Slot(str)
    def set_bin_scope(self, scope: str) -> None:
        """Change the session-only browse scope and re-project the list.

        Unknown or deleted bin identities fall back to all assets: a stale
        scope must never hide every card or point an import at a missing bin.
        """

        if self._closed:
            return
        resolved = scope
        if resolved not in {
            MEDIA_BIN_SCOPE_ALL,
            MEDIA_BIN_SCOPE_UNCLASSIFIED,
        } and self._project.find_media_bin(resolved) is None:
            resolved = MEDIA_BIN_SCOPE_ALL
        if resolved == self._bin_scope:
            self._publish_bin_scopes()
            return
        self._bin_scope = resolved
        self._publish_bin_scopes()
        self._publish_rows()

    @Slot(str)
    def set_search_text(self, text: str) -> None:
        """Store the session-only filter and re-project the Asset list."""

        if self._closed or text == self._search_text:
            return
        self._search_text = text
        self._publish_rows()

    @Slot(str, str)
    def set_sort(self, field: str, direction: str) -> None:
        """Store the session-only sort and re-project the Asset list."""

        if self._closed:
            return
        try:
            resolved_field = _MediaPanelSortField(field)
            resolved_direction = _MediaPanelSortDirection(direction)
        except ValueError:
            return
        if (
            resolved_field is self._sort_field
            and resolved_direction is self._sort_direction
        ):
            return
        self._sort_field = resolved_field
        self._sort_direction = resolved_direction
        self._publish_rows()

    @Slot(str, str, str)
    def set_filters(
        self, media_type: str, availability: str, usage: str
    ) -> None:
        """Apply per-tab filters without changing media or Project state."""
        if self._closed:
            return
        if (
            media_type not in {"all", "video", "audio"}
            or availability not in {
                "all", "online", "offline", "changed", "attention"
            }
            or usage not in {"all", "used", "unused"}
        ):
            return
        self._type_filter = media_type
        self._availability_filter = availability
        self._usage_filter = usage
        self._publish_rows()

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
        if not _is_media_panel_project(project):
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
            # An explicit Recheck is a fresh physical observation: it must
            # never be answered from retained evidence or an earlier scan.
            force_refresh_ids=frozenset({asset_id}),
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
            asset.id: MediaSampleState.STALE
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
        self._proxy_status.clear()
        if self._proxy_scheduler is not None:
            self._proxy_scheduler.remove_status_listener(
                self._proxy_status_listener
            )
            # Proxies are derived runtime media, so closing the tab cancels its
            # queued/in-flight generation. The shared owner keeps anything
            # already published, because other tabs may be decoding it.
            if self._proxy_policy is not None:
                self._proxy_policy.release_scope(self._tab_id)
            else:
                self._proxy_scheduler.cancel_scope(self._tab_id)
        if self._owns_thumbnail_owner:
            self._thumbnail_owner.close()

    def _start(
        self,
        project: Project,
        project_revision: int,
        *,
        asset_ids: tuple[str, ...] | None = None,
        replace_all: bool = True,
        keep_asset_ids: set[str] | None = None,
        force_refresh_ids: frozenset[str] = frozenset(),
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
        keep = set() if keep_asset_ids is None else set(keep_asset_ids)
        if keep:
            # Kept Assets keep their in-flight thumbnail subscription, so its
            # gate must follow the new acceptance generation instead of being
            # silently invalidated by the refresh.
            for subscription_id, gate in tuple(
                self._thumbnail_gates.items()
            ):
                if gate.request.asset_id in keep:
                    self._thumbnail_gates[subscription_id] = replace(
                        gate,
                        generation=generation,
                    )
        # Assets whose media facts and accepted evidence are unchanged keep
        # their observation result, thumbnail artifact and in-flight request.
        observe_asset_ids = tuple(
            asset_id
            for asset_id in requested_asset_ids
            if asset_id not in keep
        )
        self._stop_active_batches(
            stale=True,
            record_cancellation=False,
            asset_ids=(
                None if replace_all and not keep else set(observe_asset_ids)
            ),
        )
        self._stop_active_thumbnails(
            stale=True,
            asset_ids=(
                None if replace_all and not keep else set(observe_asset_ids)
            ),
        )
        for asset_id in observe_asset_ids:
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
                force_refresh_ids=force_refresh_ids,
            )
            for asset_id in requested_asset_ids
        )
        self._last_plan = plans[0] if plans else None
        if replace_all:
            self._checking_asset_ids = set(observe_asset_ids)
        else:
            self._checking_asset_ids.update(observe_asset_ids)
        self._cancelled_asset_ids.difference_update(observe_asset_ids)
        self._refresh_rows_for_project(
            project,
        )
        for plan in plans:
            asset_id = plan.asset_ids[0]
            if asset_id in keep:
                continue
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
                self._request_proxy_for_member(
                    _asset_by_id(self._project, asset_id)
                )
        except (KeyError, TypeError, ValueError):
            return
        self._subscriptions.pop(delivery.subscription_id, None)
        self._gates.pop(delivery.subscription_id, None)
        self._refresh_rows_for_project(self._project)

    def _validation_status_for(self, asset: Asset) -> MediaValidationStatus:
        """Combine one Asset's evidence level with its runtime decode facts.

        The persistent state comes from the Asset record; the pause, the
        Preview availability and the proxy state are runtime observations. The
        combination is read-only and never becomes a Project fact.
        """

        result = self._observed_results.get(asset.id)
        observation = None if result is None else result.observation
        proxy_status = self._proxy_status_for(asset)
        policy = self._proxy_policy
        return media_validation_status(
            asset.validation,
            preview_available=isinstance(observation, AssetObservedMedia),
            proxy_state=(
                None if proxy_status is None else proxy_status.state
            ),
            proxy_mode=(
                ProxyMode.AUTO
                if policy is None
                else policy.mode_for(self._tab_id, asset.id)
            ),
            proxy_trigger=(
                None if proxy_status is None else proxy_status.trigger
            ),
        )

    def refresh_media_status(self) -> None:
        """Re-project runtime-only media status without starting observation.

        A paused background verification, a released pause and a proxy status
        change are runtime facts, so the rows must be recomputed on the UI
        thread. This never restarts a scan, edits the Project or changes the
        persistent evidence level.
        """

        if self._closed:
            return
        self._refresh_rows_for_project(self._project)

    @Slot(object)
    def _accept_proxy_status(self, status: object) -> None:
        """Apply one queued scheduler status to the rows of this tab."""

        if self._closed or not isinstance(status, ProxyWorkStatus):
            return
        if status.asset_id not in {asset.id for asset in self._project.assets}:
            return
        if self._proxy_status.get(status.asset_id) == status:
            return
        self._proxy_status[status.asset_id] = status
        self._refresh_rows_for_project(self._project)

    def _publish_proxy_modes(self) -> None:
        """Project the session proxy mode and retry entry of the selection."""

        policy = self._proxy_policy
        if policy is None:
            return
        modes = {
            asset_id: policy.mode_for(self._tab_id, asset_id).value
            for asset_id in self._selected_asset_ids
        }
        self.panel.set_proxy_modes(modes)
        self.panel.set_proxy_retry_available(self._proxy_retry_available())

    def _proxy_status_for(self, asset: Asset) -> ProxyWorkStatus | None:
        if self._proxy_scheduler is None:
            return None
        return self._proxy_status.get(asset.id) or self._proxy_scheduler.status(
            asset.id
        )

    def _proxy_retry_available(self) -> bool:
        """Whether the selection holds a failed generation this label wants.

        Only a typed ``failed`` status of this label's own selection qualifies:
        a queued, generating or verified proxy has nothing to retry, and an
        ``off`` mode never asks again (the user chose the original media). The
        original media stays the decode source while the retry runs.
        """

        policy = self._proxy_policy
        if policy is None or self._proxy_scheduler is None:
            return False
        assets = {asset.id: asset for asset in self._project.assets}
        for asset_id in self._selected_asset_ids:
            asset = assets.get(asset_id)
            if asset is None:
                continue
            if policy.mode_for(self._tab_id, asset.id) is ProxyMode.OFF:
                continue
            status = self._proxy_status_for(asset)
            if status is not None and status.state is ProxyWorkState.FAILED:
                return True
        return False

    def _proxy_retry_requested(self, asset_ids: object) -> None:
        """Re-ask the one policy owner for a failed generation (explicit retry).

        This is the user action behind the Media Panel menu entry. It re-issues
        the same source through the existing policy/scheduler path with a
        distinct typed reason, so the request is neither a second owner nor a
        policy-mode change; a rejected or unencodable source simply keeps its
        failed state and the original media remains the decode source.
        """

        policy = self._proxy_policy
        if policy is None or self._closed:
            return
        assets = {asset.id: asset for asset in self._project.assets}
        retried = False
        for asset_id in tuple(asset_ids or ()):
            asset = assets.get(asset_id)
            if asset is None:
                continue
            status = self._proxy_status_for(asset)
            if status is None or status.state is not ProxyWorkState.FAILED:
                continue
            context = self._proxy_context_for(asset)
            if context is None:
                continue
            policy.request_for(
                context,
                reason=ProxyTriggerReason.USER_RETRY,
            )
            retried = True
        if retried:
            self._publish_proxy_modes()
            self._refresh_rows_for_project(self._project)

    def _request_proxy_for_member(self, asset: Asset) -> None:
        """Predict one observed source and queue a proxy when policy wants one.

        The prediction is header-level (never a full scan or benchmark), and the
        request is runtime-only: the session policy owns the mode and the
        reasons, the scheduler owns the queue/status/cancellation, and the
        original media stays the decode source until a verified proxy exists.
        """

        context = self._proxy_context_for(asset)
        if context is None or self._proxy_policy is None:
            return
        self._proxy_policy.note_source(context)
        status = self._proxy_scheduler_status_for(asset)
        if status is not None:
            self._proxy_status[asset.id] = status
        self._publish_proxy_modes()

    def _proxy_context_for(self, asset: Asset) -> ProxySourceContext | None:
        """The session proxy context of one observed Asset, when it is ready."""

        policy = self._proxy_policy
        if policy is None:
            return None
        result = self._observed_results.get(asset.id)
        observation = None if result is None else result.observation
        if not isinstance(observation, AssetObservedMedia):
            return None
        streams = _single_confirmed_video_stream(asset)
        binding = None if streams is None else streams.binding
        if streams is None or binding is None:
            return None
        facts = _proxy_stream_facts(asset, observation, binding)
        if facts is None:
            return None
        return proxy_context_from_stream_facts(
            scope=self._tab_id,
            target=asset.semantic_media_target.normalized_absolute_path,
            stream=facts,
        )

    def _proxy_scheduler_status_for(self, asset: Asset) -> ProxyWorkStatus | None:
        scheduler = self._proxy_scheduler
        if scheduler is None:
            return None
        return scheduler.status(asset.id)

    @Slot(object, str)
    def _proxy_mode_requested(self, asset_ids: object, mode_token: str) -> None:
        """Apply one session-only proxy mode to the current selection.

        Nothing here writes the Project, history, dirty, revision, recovery or
        Export state: the mode is a per-label, per-Asset runtime preference.
        """

        policy = self._proxy_policy
        if policy is None or self._closed:
            return
        try:
            mode = ProxyMode(mode_token)
        except ValueError:
            return
        for asset_id in tuple(asset_ids or ()):
            asset = next(
                (item for item in self._project.assets if item.id == asset_id),
                None,
            )
            if asset is None:
                continue
            policy.set_mode(
                self._tab_id,
                asset.id,
                mode,
                context=self._proxy_context_for(asset),
            )
            status = self._proxy_scheduler_status_for(asset)
            if status is not None:
                self._proxy_status[asset.id] = status
        self._publish_proxy_modes()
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
        self._thumbnail_states[asset_id] = MediaSampleState.LOADING
        try:
            subscription = self._thumbnail_owner.subscribe(
                request,
                self._signals.thumbnail_delivery.emit,
            )
        except (RuntimeError, ValueError):
            self._thumbnail_states[asset_id] = (
                MediaSampleState.UNSUPPORTED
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
                MediaSampleLifecycle.READY,
                MediaSampleLifecycle.FAILED,
            )
            or gate.generation != self._generation
        ):
            return
        if not self._current_thumbnail_scope_matches(gate):
            self._thumbnail_subscriptions.pop(delivery.subscription_id, None)
            self._thumbnail_gates.pop(delivery.subscription_id, None)
            self._thumbnail_states[gate.request.asset_id] = (
                MediaSampleState.STALE
            )
            self._thumbnail_owner.mark_stale(subscription)
            self._refresh_rows_for_project(self._project)
            return
        result = delivery.result
        if result.state is MediaSampleState.READY:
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
        if not _is_media_panel_project(project):
            return False
        if (
            state.session_id != scope.session_id
            or state.project_id != scope.project_id
            or project.id != scope.project_id
            or context.session_id != scope.session_id
            or context.source_context_id != scope.source_context_id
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
        if not _is_media_panel_project(project):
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
            # A forced Recheck is part of the plan identity: re-validation must
            # rebuild the same forced request, not the retained-reuse one.
            force_refresh_ids=frozenset(
                request.asset_id
                for request in gate.plan.request.requests
                if request.force_refresh
            ),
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
                    MediaSampleState.STALE
                    if stale
                    else MediaSampleState.CANCELLED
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
        self._publish_bin_scopes()
        self._selected_asset_ids = tuple(
            value for value in self._selected_asset_ids if value in asset_ids
        )
        if self._selected_asset_id not in asset_ids:
            self._selected_asset_id = next(
                (asset.id for asset in project.assets),
                None,
            )
        if (
            self._selected_asset_id is not None
            and self._selected_asset_id not in self._selected_asset_ids
        ):
            # Invariant: the primary identity is always part of the ordered
            # selection, so a batch operand can never silently drop the Asset
            # the user is currently acting on.
            self._selected_asset_ids = (self._selected_asset_id,)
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
                validation_status=self._validation_status_for(asset),
                is_favorite=self._is_favorite_asset(asset),
                bin_path=(
                    media_bin_path_label(
                        project.media_bins, asset.media_bin_id
                    )
                    if asset.media_bin_id is not None
                    else ""
                ),
            )
            for asset in project.assets
        }
        self._publish_rows()

    def _publish_rows(self) -> None:
        used_asset_ids = {
            element.asset_id
            for track in self._project.timeline.tracks
            for clip in track.items
            for element in clip.elements
            if isinstance(element, (VideoElement, AudioElement))
        }
        scope_assets = self._scope_assets()
        visible = _visible_ordered_assets(
            scope_assets,
            search_text=self._search_text,
            sort_field=self._sort_field,
            sort_direction=self._sort_direction,
        )
        scoped_bin = self.selected_bin_id
        rows = tuple(
            replace(
                self._rows[asset.id],
                show_bin_path=(
                    scoped_bin is not None
                    and asset.media_bin_id != scoped_bin
                ),
            )
            for asset in visible
            if asset.id in self._rows
            and self._matches_filters(asset, used_asset_ids)
            and (
                not self._favorites_only
                or self._rows[asset.id].is_favorite
            )
        )
        visible_ids = {projection.asset_id for projection in rows}
        # The primary selection is retained even when a search hides it, so
        # Recheck/Audition keep their identity. A batch organization operand,
        # however, may only ever contain Assets the user can still see: a
        # hidden row must never be moved by a later "move selection" action.
        visible_selection = tuple(
            value for value in self._selected_asset_ids if value in visible_ids
        )
        self.panel.set_projections(
            rows,
            selected_asset_id=self._selected_asset_id,
            total_asset_count=len(self._project.assets),
            selected_asset_ids=visible_selection,
            scope_label=self._scope_label(),
            scope_asset_count=len(scope_assets),
        )
        self._publish_proxy_modes()

    def _scope_assets(self) -> tuple[Asset, ...]:
        """Assets of the current browse scope, including descendant bins."""

        if self._bin_scope == MEDIA_BIN_SCOPE_ALL:
            return self._project.assets
        if self._bin_scope == MEDIA_BIN_SCOPE_UNCLASSIFIED:
            return tuple(
                asset
                for asset in self._project.assets
                if asset.media_bin_id is None
            )
        subtree = media_bin_subtree_ids(
            self._project.media_bins, self._bin_scope
        )
        return tuple(
            asset
            for asset in self._project.assets
            if asset.media_bin_id in subtree
        )

    def _scope_label(self) -> str:
        if self._bin_scope == MEDIA_BIN_SCOPE_ALL:
            return _tr("All assets")
        if self._bin_scope == MEDIA_BIN_SCOPE_UNCLASSIFIED:
            return _tr("Unclassified")
        return media_bin_path_label(self._project.media_bins, self._bin_scope)

    def _publish_bin_scopes(self) -> None:
        """Publish the persistent hierarchy plus the session-only scope."""

        scopes = _bin_scope_items(
            self._project.media_bins,
            all_label=_tr("All assets"),
            unclassified_label=_tr("Unclassified"),
        )
        if self._bin_scope not in {scope.key for scope in scopes}:
            self._bin_scope = MEDIA_BIN_SCOPE_ALL
        self.panel.set_bin_scopes(scopes, current=self._bin_scope)

    def set_favorites(self, resource_keys: frozenset[str]) -> None:
        """Apply one immutable favorite-key snapshot from the app owner.

        Favorites are user organization state owned by
        ``movix.app.media_favorites``; this runtime only projects them, so the
        Media Panel never becomes a second persistent owner.
        """

        if self._closed:
            return
        keys = frozenset(resource_keys)
        if keys == self._favorite_keys:
            return
        self._favorite_keys = keys
        self._refresh_rows()

    def set_favorites_only(self, favorites_only: bool) -> None:
        """Filter to favorite assets without changing media or Project state."""

        if self._closed:
            return
        value = bool(favorites_only)
        if value == self._favorites_only:
            return
        self._favorites_only = value
        self._publish_rows()

    def _is_favorite_asset(self, asset: Asset) -> bool:
        key = asset.semantic_media_target.normalized_absolute_path
        return key in self._favorite_keys

    def _refresh_rows(self) -> None:
        if self._closed:
            return
        for asset in self._project.assets:
            row = self._rows.get(asset.id)
            if row is None:
                continue
            favorite = self._is_favorite_asset(asset)
            if row.is_favorite == favorite:
                continue
            self._rows[asset.id] = replace(row, is_favorite=favorite)
        self._publish_rows()

    def _matches_filters(
        self, asset: Asset, used_asset_ids: set[str]
    ) -> bool:
        has_video = any(isinstance(s, VideoStream) for s in asset.streams)
        has_audio = any(isinstance(s, AudioStream) for s in asset.streams)
        if self._type_filter == "video" and not has_video:
            return False
        if self._type_filter == "audio" and (has_video or not has_audio):
            return False
        used = asset.id in used_asset_ids
        if self._usage_filter == "used" and not used:
            return False
        if self._usage_filter == "unused" and used:
            return False
        status = self._rows[asset.id].status_token
        # Online means a complete fresh observation. Changed, unbound and
        # pending media never become online just because the path exists.
        groups = {
            "online": {"match", "unverified"},
            "offline": {"missing", "offline"},
            "changed": {"changed"},
        }
        if self._availability_filter == "all":
            return True
        if self._availability_filter == "attention":
            return status not in {"match", "unverified", "checking"}
        return status in groups[self._availability_filter]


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
    force_refresh_ids: frozenset[str] = frozenset(),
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
        _request_for_asset(
            _asset_by_id(project, asset_id),
            scope,
            force_refresh=asset_id in force_refresh_ids,
        )
        for asset_id in requested_ids
    )
    return _MediaPanelObservationPlan(
        scope=scope,
        request=MediaObservationBatchRequest(requests),
        asset_ids=requested_ids,
    )


def _is_media_panel_project(value: object) -> bool:
    """Accept either Project model for the read-only Media Panel runtime.

    The Media Panel only reads the Asset set and Asset facts (both models share
    ``id``/``assets``/``get_asset``), so it is model-independent; the composite
    Project must be accepted for the formal Workspace to open a v0.5 document.
    """

    return isinstance(value, Project)


def _asset_by_id(project: Project, asset_id: str) -> Asset:
    for asset in project.assets:
        if asset.id == asset_id:
            return asset
    raise KeyError(asset_id)


def _media_facts(asset: Asset) -> tuple[object, ...]:
    """Media-identity facts that make accepted evidence still reusable.

    A Project edit that leaves these unchanged (a Timeline move, selection or
    any other non-media change) must not re-observe the Asset, cancel its
    thumbnail request or rebuild its representative image. Target, expected
    baseline, confirmed set and Stream/binding facts cover the contract's
    revocation triggers (Relink, Replace, Reselect, binding and confirmed-set
    changes).
    """

    return (
        asset.semantic_media_target,
        asset.expected_media_baseline,
        asset.confirmed_stream_ids,
        asset.streams,
    )


def _asset_duration(asset: Asset) -> Fraction | None:
    """Exact common duration for one Asset, or None when unknown/differing."""

    durations = {
        stream.duration for stream in asset.streams if stream.duration
    }
    if len(durations) != 1:
        return None
    return next(iter(durations)).to_fraction()


def _asset_display_name(asset: Asset) -> str:
    """The name presented for one Asset: the user override or the original."""

    value = getattr(asset, "display_name", None)
    if isinstance(value, str) and value.strip():
        return value
    return asset.name


def _asset_search_haystack(asset: Asset) -> str:
    """Case-insensitive haystack for the name search.

    The imported name, the user display-name override and the user tags are
    matched, so a renamed Asset stays findable by either name and a tag is a
    usable lookup key without building a second tag index.
    """

    parts = [asset.name, _asset_display_name(asset)]
    metadata = getattr(asset, "user_metadata", None)
    tags = getattr(metadata, "tags", ())
    parts.extend(str(tag) for tag in tags)
    return "\n".join(parts).casefold()


def _visible_ordered_assets(
    assets: Sequence[Asset],
    *,
    search_text: str,
    sort_field: _MediaPanelSortField,
    sort_direction: _MediaPanelSortDirection,
) -> tuple[Asset, ...]:
    """Filter by case-insensitive Asset name, then order for display.

    The input order is the Project Asset (import) order, which is also the
    stable tie-breaker for every other sort field. Unknown durations keep the
    import-order tie-breaker and always group after known durations.
    """

    query = search_text.strip().casefold()
    candidates = [
        (asset, _asset_duration(asset))
        for asset in assets
        if not query or query in _asset_search_haystack(asset)
    ]
    descending = sort_direction is _MediaPanelSortDirection.DESCENDING
    if sort_field is _MediaPanelSortField.IMPORT_ORDER:
        ordered = candidates[::-1] if descending else candidates
    elif sort_field is _MediaPanelSortField.NAME:
        ordered = sorted(
            candidates,
            key=lambda item: _asset_display_name(item[0]).casefold(),
            reverse=descending,
        )
    else:
        known = [item for item in candidates if item[1] is not None]
        unknown = [item for item in candidates if item[1] is None]
        known.sort(key=lambda item: item[1], reverse=descending)
        ordered = known + unknown
    return tuple(item[0] for item in ordered)


def _request_for_asset(
    asset: Asset,
    scope: MediaObservationScope,
    *,
    force_refresh: bool = False,
) -> MediaObservationRequest:
    """Request the card evidence level this interactive panel consumes.

    A card projects the container facts, the binding match and the representative
    frame; whole-file cadence is owned by the persisted ``MediaValidationRecord``
    that the background verification publishes. A verified Asset is therefore
    re-proved from the index instead of being decoded end to end again on every
    refresh or reopen. ``force_refresh`` is the explicit user Recheck and keeps
    requesting the complete scan.
    """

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
        cadence_probe_mode=(
            CadenceProbeMode.FULL_SCAN
            if force_refresh
            else CadenceProbeMode.NONE
        ),
        force_refresh=force_refresh,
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
    thumbnail_state: MediaSampleState | None = None,
    thumbnail_artifact: RepresentativeThumbnailArtifact | None = None,
    validation_status: MediaValidationStatus | None = None,
    is_favorite: bool = False,
    bin_path: str = "",
) -> _MediaPanelAssetProjection:
    """Build one frozen row projection from media and runtime facts."""

    target = asset.semantic_media_target
    path = target.normalized_absolute_path
    path_object = Path(path)
    if validation_status is None:
        validation_status = media_validation_status(
            asset.validation,
            preview_available=isinstance(observation, AssetObservedMedia),
        )
    status_token, status_text, recovery_text = _status_for_asset(
        asset,
        observation=observation,
        failure=failure,
        cancelled=cancelled,
        checking=checking,
        validation_status=validation_status,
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
        name=_asset_display_name(asset),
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
        display_aspect_ratio=_display_aspect_ratio(asset, observation),
        is_favorite=is_favorite,
        bin_path=bin_path,
    )


def _display_aspect_ratio(
    asset: Asset,
    observation: AssetMediaObservation | None,
) -> Fraction | None:
    """True display aspect ratio from the fresh observation, never the artifact.

    The thumbnail artifact is a fitted downscale, so its pixel size says nothing
    about the source aspect. The ratio comes from the exact physical stream
    signature that the representative thumbnail request is built from, with the
    Core display transform applied the same way the media owner applies it.
    """

    stream = _single_confirmed_video_stream(asset)
    if stream is None or not isinstance(observation, AssetObservedMedia):
        return None
    if not _thumbnail_stream_matches_observation(stream, observation):
        return None
    signature = _physical_stream_signature(stream, observation)
    if signature is None:
        return None
    width = signature.coded_width_pixels
    height = signature.coded_height_pixels
    pixel_aspect_ratio = signature.pixel_aspect_ratio
    if (
        not width
        or not height
        or pixel_aspect_ratio is None
        or pixel_aspect_ratio <= 0
    ):
        return None
    if stream.display_transform.rotation_degrees_cw in (90, 270):
        return Fraction(height, width) / pixel_aspect_ratio
    return Fraction(width, height) * pixel_aspect_ratio


def _physical_stream_signature(
    stream: VideoStream,
    observation: AssetObservedMedia,
) -> PhysicalStreamSignature | None:
    binding = stream.binding
    if binding is None:
        return None
    return next(
        (
            value
            for value in observation.revision_signature.physical_streams
            if value.container_stream_index == binding.container_stream_index
            and value.kind is binding.kind
            and (
                binding.format_stream_id is None
                or value.format_stream_id == binding.format_stream_id
            )
        ),
        None,
    )


def _status_for_asset(
    asset: Asset,
    *,
    observation: AssetMediaObservation | None,
    failure: MediaObservationFailure | None,
    cancelled: bool,
    checking: bool,
    validation_status: MediaValidationStatus | None = None,
) -> tuple[str, str, str]:
    """Project one Asset's Media Panel status.

    ``validation_status`` is the read-only combination of the persistent record
    with the runtime pause, Preview availability and proxy state. It never
    writes the Project, history, dirty or revision, and every media-fact gate
    below stays authoritative.
    """

    if validation_status is None:
        validation_status = media_validation_status(
            asset.validation,
            preview_available=isinstance(observation, AssetObservedMedia),
        )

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
    if (
        asset.validation.state is MediaValidationState.FULL_SCAN_FAILED
        and not asset.validation.is_full_scan_ready
    ):
        return (
            "media_validation_failed",
            _tr("Media verification failed"),
            _tr("Retry the verification or relink the media"),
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
            if not asset.validation.is_full_scan_ready:
                if validation_status.verification_paused:
                    return (
                        "verifying_paused",
                        _tr(
                            "Preview available \u00b7 background verification "
                            "paused"
                        ),
                        _tr(
                            "Full verification continues after playback or "
                            "scrubbing stops"
                        ),
                    )
                return (
                    "verifying",
                    _tr("Verifying media"),
                    _tr("Full media verification is still running"),
                )
            proxy_state = _proxy_state_label(
                validation_status.proxy_state,
                mode=validation_status.proxy_mode,
                trigger=validation_status.proxy_trigger,
            )
            if proxy_state is not None:
                return proxy_state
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


_PROXY_TRIGGER_HINTS = {
    "spatial_load": "High spatial load",
    "pixel_throughput": "High pixel throughput",
    "decode_format_risk": "Decode format risk",
    "unknown_frame_rate": "Frame rate not verified yet",
    "unknown_decode_facts": "Decode complexity not known yet",
    "hardware_decode_measured_benefit": "Measured hardware decode benefit",
    "user_force": "Proxy mode set to Generate",
    "user_off": "Proxy mode set to Off",
    "sustained_over_budget": "Original decode is sustained over the frame budget",
    "slow_seek": "Seeking the original media is sustained slow",
    "user_retry": "Proxy generation was retried by the user",
}


def _proxy_reason_hint(trigger: str | None) -> str:
    """Translate one stable policy reason token into a row tooltip."""

    if not trigger:
        return ""
    return _tr(_PROXY_TRIGGER_HINTS.get(trigger, ""))


def _proxy_state_label(
    proxy_state: ProxyWorkState | None,
    *,
    mode: ProxyMode = ProxyMode.AUTO,
    trigger: str | None = None,
) -> tuple[str, str, str] | None:
    """Project one runtime proxy status as an informational row state.

    A policy reason is shown as the *reason*, never as a claim about decoding:
    "ready" only means the verified artefact exists, and the resolver still
    decides per demand. Only the four user-visible proxy states are projected; a
    proxy that is not needed, cancelled or stale keeps the media status, because
    the original media is still the decode source in those cases.
    """

    if mode is ProxyMode.OFF:
        return (
            "proxy_off",
            _tr("Proxy off, using original media"),
            _tr("Preview, Timeline and Export decode the original media"),
        )
    if proxy_state is None:
        return None
    reason = _proxy_reason_hint(trigger)
    if proxy_state is ProxyWorkState.GENERATING:
        return (
            "proxy_generating",
            _tr("Generating proxy media"),
            _tr("Preview and Timeline keep using the original media meanwhile"),
        )
    if proxy_state is ProxyWorkState.QUEUED:
        return (
            "proxy_queued",
            _tr("Proxy media queued"),
            " ".join(
                item
                for item in (
                    _tr(
                        "Preview and Timeline keep using the original media "
                        "meanwhile"
                    ),
                    reason,
                )
                if item
            ),
        )
    if proxy_state is ProxyWorkState.READY:
        # READY only means the proxy artefact is verified and available. The
        # resolver still decides per demand and may fall back to the original,
        # so the row must not claim the current Preview is using the proxy.
        return (
            "proxy_ready",
            _tr("Proxy media ready"),
            " ".join(
                item
                for item in (
                    _tr(
                        "The proxy is available for Preview; Export always "
                        "reads the original media."
                    ),
                    reason,
                )
                if item
            ),
        )
    if proxy_state is ProxyWorkState.FAILED:
        return (
            "proxy_failed",
            _tr("Proxy generation failed, using original media"),
            " ".join(
                item
                for item in (
                    _tr("Editing, Preview and Export are unaffected"),
                    _tr("Retry from the proxy menu to generate it again"),
                    reason,
                )
                if item
            ),
        )
    return None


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
    thumbnail_state: MediaSampleState | None = None,
) -> str:
    thumbnail_placeholders = {
        MediaSampleState.LOADING: "checking",
        MediaSampleState.AUDIO_ONLY: "audio",
        MediaSampleState.NO_REPRESENTATIVE_STREAM: (
            "no_representative_stream"
        ),
        MediaSampleState.OFFLINE: "offline",
        MediaSampleState.CHANGED: "changed",
        MediaSampleState.UNBOUND: "unbound",
        MediaSampleState.BINDING_MISMATCH: "binding_mismatch",
        MediaSampleState.UNSUPPORTED: "unsupported",
        MediaSampleState.DECODE_FAILURE: "decode_failure",
        MediaSampleState.CANCELLED: "check_cancelled",
        MediaSampleState.STALE: "check_cancelled",
        MediaSampleState.CLOSED: "check_cancelled",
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


def _row_secondary_text(projection: _MediaPanelAssetProjection) -> str:
    if projection.show_bin_path and projection.bin_path:
        return f"{projection.bin_path} · {_row_stream_text(projection)}"
    return _row_stream_text(projection)


def _row_stream_text(projection: _MediaPanelAssetProjection) -> str:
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


def _thumbnail_text(
    state: MediaSampleState | None,
) -> str:
    if state is None or state is MediaSampleState.READY:
        return ""
    text_by_state = {
        MediaSampleState.LOADING: _tr(
            "Loading representative thumbnail"
        ),
        MediaSampleState.AUDIO_ONLY: _tr(
            "Audio only; no thumbnail"
        ),
        MediaSampleState.NO_REPRESENTATIVE_STREAM: _tr(
            "Confirm one representative video stream"
        ),
        MediaSampleState.OFFLINE: _tr(
            "Thumbnail unavailable offline"
        ),
        MediaSampleState.CHANGED: _tr(
            "Thumbnail invalidated by media change"
        ),
        MediaSampleState.UNBOUND: _tr(
            "Thumbnail unavailable; stream unbound"
        ),
        MediaSampleState.BINDING_MISMATCH: _tr(
            "Thumbnail invalidated by binding mismatch"
        ),
        MediaSampleState.UNSUPPORTED: _tr("Thumbnail unsupported"),
        MediaSampleState.DECODE_FAILURE: _tr(
            "Thumbnail decode failed"
        ),
        MediaSampleState.CANCELLED: _tr(
            "Thumbnail request cancelled"
        ),
        MediaSampleState.STALE: _tr("Thumbnail request is stale"),
        MediaSampleState.CLOSED: _tr("Thumbnail request closed"),
    }
    return text_by_state.get(state, _tr("Thumbnail unavailable"))


def _thumbnail_state_for_asset(
    asset: Asset,
    status_token: str,
    *,
    observation: AssetMediaObservation | None = None,
) -> MediaSampleState:
    if status_token in {"offline", "missing"}:
        return MediaSampleState.OFFLINE
    if status_token == "changed":
        return MediaSampleState.CHANGED
    if status_token == "unbound":
        return MediaSampleState.UNBOUND
    if status_token == "binding_mismatch":
        return MediaSampleState.BINDING_MISMATCH
    if status_token == "decode_failure":
        return MediaSampleState.DECODE_FAILURE
    if status_token in {"unsupported", "observation_failed"}:
        return MediaSampleState.UNSUPPORTED
    if status_token == "check_cancelled":
        return MediaSampleState.CANCELLED
    video_streams = tuple(
        stream for stream in asset.streams if isinstance(stream, VideoStream)
    )
    confirmed_videos = _confirmed_video_streams(asset)
    if not video_streams:
        return MediaSampleState.AUDIO_ONLY
    if len(confirmed_videos) != 1:
        return MediaSampleState.NO_REPRESENTATIVE_STREAM
    stream = confirmed_videos[0]
    if stream.binding is None:
        return MediaSampleState.UNBOUND
    if (
        isinstance(observation, AssetObservedMedia)
        and not _thumbnail_stream_matches_observation(stream, observation)
    ):
        return MediaSampleState.BINDING_MISMATCH
    return MediaSampleState.LOADING


def _proxy_stream_facts(
    asset: Asset,
    observation: AssetObservedMedia,
    binding: ContainerStreamBinding,
) -> DecodeStreamFacts | None:
    """The fresh video facts of the stream a proxy would be bound to."""

    try:
        streams = decode_stream_facts(
            observation,
            asset_id=asset.id,
        )
    except (TypeError, ValueError):
        return None
    for stream in streams:
        if stream.container_stream_index == binding.container_stream_index:
            return stream
    return None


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
    if status_token not in {
        "unverified",
        "verifying",
        "verifying_paused",
        "match",
    }:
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
        display_width_pixels=_THUMBNAIL_REQUEST_MAX_PIXELS,
        display_height_pixels=_THUMBNAIL_REQUEST_MAX_PIXELS,
        implementation_revision=(
            REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION
        ),
    )


def _thumbnail_stream_matches_observation(
    stream: VideoStream,
    observation: AssetObservedMedia,
) -> bool:
    """Report whether the fresh observation still describes this Stream.

    A quick index proves no cadence, so its ``unknown`` cadence can never
    contradict the cadence a verified Asset already persists; the cadence
    comparison applies only when the observation itself carries one. Every
    other physical fact must still be identical.
    """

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
    if (
        signature.frame_rate_mode is VideoFrameRateMode.UNKNOWN
        and signature.frame_rate is None
    ):
        signature = replace(
            signature,
            frame_rate_mode=stream.frame_rate_mode,
            frame_rate=stream.frame_rate,
        )
    return (
        signature.duration == stream.duration
        and signature.presentation_offset == stream.presentation_offset
        and signature.frame_rate_mode == stream.frame_rate_mode
        and signature.frame_rate == stream.frame_rate
        and signature.display_transform == stream.display_transform
    )


def _scope_summary_text(
    scope_label: str,
    *,
    visible: int,
    in_scope: int,
) -> str:
    """Stable browse-scope summary: where the user is and how many assets."""

    if visible == in_scope:
        return _tr("{scope} · {count} assets").format(
            scope=scope_label, count=visible
        )
    return _tr("{scope} · {visible} of {total} assets").format(
        scope=scope_label, visible=visible, total=in_scope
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
    """Accessible name of one card, including everything the tooltip shows."""

    return "; ".join(
        (
            projection.name,
            projection.bin_path,
            projection.full_path,
            projection.stream_summary,
            projection.stream_identity_summary,
            projection.duration_summary,
            projection.status_text,
            projection.recovery_text,
            projection.thumbnail_text,
        )
    )


def _action_label(action: QAction) -> str:
    return action.text().replace("&", "").replace("...", "").replace("…", "")


def _tr(source_text: str) -> str:
    return QCoreApplication.translate("_WorkspaceMediaPanel", source_text)


def _revision(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


__all__: list[str] = []
