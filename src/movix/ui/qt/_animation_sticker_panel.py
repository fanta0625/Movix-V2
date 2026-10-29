"""Animation sticker inspector: controlled resources and sticker objects.

Owner: ``movix.ui.qt``. Presentation plus user intent only. The resource list is
the Project's own ``animation_resources`` (resolved by the single
``movix.media.animation`` entry), the card preview is real rasterized frames (no
static thumbnail), and every persistent change is emitted as an existing
Router payload that performs exactly one history transaction.

The panel never writes Project state, never creates a second resource catalogue
and never keeps an animation clock: hover preview frames are chosen from the
resource's declared frame rate for presentation only and stop as soon as the
pointer leaves the card.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from movix.app import (
    AddGraphicsObjectCommandPayload,
    ImportAnimationResourceCommandPayload,
    RemoveAnimationResourceCommandPayload,
)
from movix.core import (
    AnimationPlayback,
    AnimationStickerObject,
    GraphicsFade,
    Time,
    TimeRange,
)
from movix.media import (
    animation_resource_resolution,
    local_media_target,
    probe_animation_target,
    render_animation_frame,
)
from movix.ui._numeric_text import _fraction_text, _parse_fraction

__all__ = ["AnimationStickerPanel"]

_PREVIEW_WIDTH = 220
_PREVIEW_HEIGHT = 140
_PREVIEW_INTERVAL_MS = 80


class _AnimationResourceList(QListWidget):
    """Resource list that reports the card under the pointer and its exit."""

    hovered = Signal(str)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.itemEntered.connect(self._on_entered)

    def _on_entered(self, item: QListWidgetItem | None) -> None:
        self.hovered.emit("" if item is None else str(item.data(Qt.ItemDataRole.UserRole)))

    def leaveEvent(self, event: object) -> None:
        self.hovered.emit("")
        super().leaveEvent(event)


class AnimationStickerPanel(QWidget):
    """Import animation resources, preview them and edit one sticker object."""

    resource_imported = Signal(object)
    resource_removed = Signal(object)
    object_requested = Signal(object)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        playhead: object | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-animation-sticker-panel")
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._playhead = playhead or (lambda: Time.zero())
        self._project = None
        self._resources: dict[str, object] = {}
        self._resolutions: dict[str, object] = {}
        self._selected_resource_id = ""
        self._sticker_track_id = ""
        self._sticker_object_id = ""
        self._preview_frame = 0
        self._loading = False
        self._elapsed = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(_PREVIEW_INTERVAL_MS)
        self._timer.timeout.connect(self._advance_preview)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        title = QLabel(self.tr("Dynamic stickers"), self)
        title.setObjectName("movix-animation-sticker-title")
        title.setMinimumWidth(0)
        title.setWordWrap(True)
        layout.addWidget(title)

        import_row = QHBoxLayout()
        import_row.setContentsMargins(0, 0, 0, 0)
        import_row.setSpacing(4)
        self._import_button = QPushButton(self.tr("Import…"), self)
        self._import_button.setObjectName("movix-animation-import")
        self._import_button.setToolTip(self.tr("Import animation…"))
        self._import_button.setMinimumWidth(0)
        self._import_button.clicked.connect(self._import_resource)
        import_row.addWidget(self._import_button)
        self._remove_button = QPushButton(self.tr("Remove"), self)
        self._remove_button.setObjectName("movix-animation-remove-resource")
        self._remove_button.setToolTip(self.tr("Remove resource"))
        self._remove_button.setMinimumWidth(0)
        self._remove_button.clicked.connect(self._remove_resource)
        import_row.addWidget(self._remove_button)
        layout.addLayout(import_row)

        self._list = _AnimationResourceList(self)
        self._list.setObjectName("movix-animation-resources")
        self._list.setMaximumHeight(110)
        self._list.setMinimumWidth(0)
        self._list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._list.setSizeAdjustPolicy(
            QListWidget.SizeAdjustPolicy.AdjustIgnored
        )
        self._list.hovered.connect(self._on_hover)
        self._list.currentItemChanged.connect(
            lambda current, _previous: self._on_resource_selected(current)
        )
        layout.addWidget(self._list)

        self._preview = QLabel(self.tr("Hover a sticker to preview it"), self)
        self._preview.setObjectName("movix-animation-preview")
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setMinimumWidth(0)
        self._preview.setMinimumHeight(90)
        self._preview.setMaximumHeight(_PREVIEW_HEIGHT)
        self._preview.setScaledContents(False)
        layout.addWidget(self._preview)

        self._feedback = QLabel("", self)
        self._feedback.setObjectName("movix-animation-feedback")
        self._feedback.setWordWrap(True)
        self._feedback.setMinimumWidth(0)
        layout.addWidget(self._feedback)

        self._add_button = QPushButton(self.tr("Add sticker at playhead"), self)
        self._add_button.setObjectName("movix-animation-add")
        self._add_button.clicked.connect(self._add_sticker)
        layout.addWidget(self._add_button)

        self._editor = QWidget(self)
        editor_layout = QVBoxLayout(self._editor)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(3)
        self._object_label = QLabel(self.tr("No sticker selected"), self._editor)
        self._object_label.setObjectName("movix-animation-object")
        self._object_label.setMinimumWidth(0)
        self._object_label.setWordWrap(True)
        editor_layout.addWidget(self._object_label)

        self._duration_edit = self._labelled_edit(
            editor_layout, "movix-animation-duration", self.tr("Duration (s)")
        )
        self._speed_edit = self._labelled_edit(
            editor_layout, "movix-animation-speed", self.tr("Speed (x)")
        )
        self._start_frame_edit = self._labelled_edit(
            editor_layout, "movix-animation-start-frame", self.tr("Source frame")
        )
        self._loop_check = QCheckBox(self.tr("Loop"), self._editor)
        self._loop_check.setObjectName("movix-animation-loop")
        editor_layout.addWidget(self._loop_check)
        self._x_edit = self._labelled_edit(
            editor_layout, "movix-animation-x", self.tr("X (%)")
        )
        self._y_edit = self._labelled_edit(
            editor_layout, "movix-animation-y", self.tr("Y (%)")
        )
        self._width_edit = self._labelled_edit(
            editor_layout, "movix-animation-width", self.tr("Width (%)")
        )
        self._opacity_edit = self._labelled_edit(
            editor_layout, "movix-animation-opacity", self.tr("Opacity (%)")
        )
        self._fade_in_edit = self._labelled_edit(
            editor_layout, "movix-animation-fade-in", self.tr("Fade in (s)")
        )
        self._fade_out_edit = self._labelled_edit(
            editor_layout, "movix-animation-fade-out", self.tr("Fade out (s)")
        )

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(4)
        self._apply_button = QPushButton(self.tr("Apply"), self._editor)
        self._apply_button.setObjectName("movix-animation-apply")
        self._apply_button.clicked.connect(self._apply_object)
        buttons.addWidget(self._apply_button)
        self._reset_button = QPushButton(self.tr("Reset"), self._editor)
        self._reset_button.setObjectName("movix-animation-reset")
        self._reset_button.clicked.connect(self._load_object)
        buttons.addWidget(self._reset_button)
        self._delete_button = QPushButton(self.tr("Delete"), self._editor)
        self._delete_button.setObjectName("movix-animation-delete")
        self._delete_button.clicked.connect(self._delete_object)
        buttons.addWidget(self._delete_button)
        editor_layout.addLayout(buttons)
        self._editor.setVisible(False)
        layout.addWidget(self._editor)

    # -- projection -----------------------------------------------------

    def project(self, project: object, revision: int) -> None:
        """Reproject resources and the selected sticker from the Project."""

        del revision
        self._project = project
        resources = tuple(getattr(project, "animation_resources", ()))
        self._resources = {resource.id: resource for resource in resources}
        self._resolutions = {}
        self._list.blockSignals(True)
        current = self._selected_resource_id
        self._list.clear()
        for resource in resources:
            item = QListWidgetItem(
                self.tr("{0} · {1} frames · {2} fps").format(
                    resource.name,
                    resource.frame_count,
                    _fraction_text(
                        Fraction(
                            resource.frame_rate.numerator,
                            resource.frame_rate.denominator,
                        )
                    ),
                )
            )
            item.setData(Qt.ItemDataRole.UserRole, resource.id)
            self._list.addItem(item)
            if resource.id == current:
                self._list.setCurrentItem(item)
        self._list.blockSignals(False)
        self._on_resource_selected(self._list.currentItem())
        self._sync_sticker()

    def select_object(self, track_id: str, object_id: str) -> None:
        """Select the sticker object the Workspace just selected."""

        self._sticker_track_id = track_id
        self._sticker_object_id = object_id
        self._sync_sticker()

    # -- resources ------------------------------------------------------

    def _selected_resource(self) -> object | None:
        item = self._list.currentItem()
        if item is None:
            return None
        return self._resources.get(str(item.data(Qt.ItemDataRole.UserRole)))

    def _on_resource_selected(self, item: QListWidgetItem | None) -> None:
        self._selected_resource_id = (
            "" if item is None else str(item.data(Qt.ItemDataRole.UserRole))
        )
        self._remove_button.setEnabled(bool(self._selected_resource_id))
        self._add_button.setEnabled(bool(self._selected_resource_id))
        self._show_static_preview()

    def _import_resource(self) -> None:
        path_text, _filter = QFileDialog.getOpenFileName(
            self,
            self.tr("Import animation"),
            "",
            self.tr("Lottie JSON (*.json)"),
        )
        if not path_text:
            return
        path = Path(path_text)
        try:
            target = local_media_target(path.resolve())
            probe = probe_animation_target(target)
            from movix.app import create_animation_resource

            resource = create_animation_resource(
                probe=probe,
                semantic_media_target=target,
                name=path.stem,
            )
        except Exception as error:  # typed media/core failure
            self._feedback.setText(str(getattr(error, "code", "") or error))
            return
        self._feedback.setText("")
        self._selected_resource_id = resource.id
        self.resource_imported.emit(
            ImportAnimationResourceCommandPayload(resource)
        )

    def _remove_resource(self) -> None:
        resource = self._selected_resource()
        if resource is None:
            return
        self.resource_removed.emit(
            RemoveAnimationResourceCommandPayload(resource.id)
        )

    def report_failure(self, reason: str) -> None:
        """Show one Router rejection without touching the Project."""

        self._feedback.setText(reason)

    # -- preview --------------------------------------------------------

    def _on_hover(self, resource_id: str) -> None:
        self._timer.stop()
        if not resource_id:
            self._show_static_preview()
            return
        resource = self._resources.get(resource_id)
        if resource is None:
            return
        self._preview_frame = 0
        self._elapsed.restart()
        self._render_preview_frame()
        self._timer.start()

    def _advance_preview(self) -> None:
        resource = self._hovered_resource()
        if resource is None:
            self._timer.stop()
            return
        rate = Fraction(
            resource.frame_rate.numerator, resource.frame_rate.denominator
        )
        elapsed_ms = self._elapsed.elapsed()
        self._preview_frame = int(
            (Fraction(elapsed_ms, 1000) * rate).__floor__()
        ) % resource.frame_count
        self._render_preview_frame()

    def _hovered_resource(self) -> object | None:
        item = self._list.itemAt(self._list.mapFromGlobal(self.cursor().pos()))
        if item is None:
            return None
        return self._resources.get(str(item.data(Qt.ItemDataRole.UserRole)))

    def _show_static_preview(self) -> None:
        resource = self._selected_resource()
        if resource is None:
            self._preview.setText(self.tr("Hover a sticker to preview it"))
            self._preview.setPixmap(QPixmap())
            return
        self._preview_frame = 0
        self._render_preview_frame()

    def _resolution(self, resource: object):
        cached = self._resolutions.get(resource.id)
        if cached is None:
            cached = animation_resource_resolution(resource)
            self._resolutions[resource.id] = cached
        return cached

    def _render_preview_frame(self) -> None:
        resource = self._selected_or_hovered_resource()
        if resource is None:
            return
        resolution = self._resolution(resource)
        if not resolution.is_resolved:
            self._preview.setText(
                self.tr("Animation unavailable: {0}").format(resolution.code)
            )
            self._preview.setPixmap(QPixmap())
            self._timer.stop()
            return
        width = min(_PREVIEW_WIDTH, resource.width)
        height = max(
            1,
            round(width * resource.height / resource.width),
        )
        height = min(height, _PREVIEW_HEIGHT)
        try:
            raster = render_animation_frame(
                resolution,
                frame=self._preview_frame,
                width=width,
                height=height,
            )
        except Exception as error:
            self._preview.setText(str(getattr(error, "code", "") or error))
            self._preview.setPixmap(QPixmap())
            self._timer.stop()
            return
        image = QImage(
            raster.rgba,
            raster.width,
            raster.height,
            4 * raster.width,
            QImage.Format.Format_RGBA8888,
        ).copy()
        self._preview.setPixmap(QPixmap.fromImage(image))

    def _selected_or_hovered_resource(self) -> object | None:
        hovered = self._hovered_resource()
        return hovered if hovered is not None else self._selected_resource()

    # -- sticker object -------------------------------------------------

    def _current_sticker(self) -> AnimationStickerObject | None:
        if self._project is None or not self._sticker_object_id:
            return None
        try:
            item = self._project.timeline.get_graphics_object(
                self._sticker_object_id
            )
        except Exception:
            return None
        return item if isinstance(item, AnimationStickerObject) else None

    def _sync_sticker(self) -> None:
        sticker = self._current_sticker()
        if sticker is None:
            self._editor.setVisible(False)
            return
        self._sticker_track_id = self._find_track_id(sticker.id)
        self._editor.setVisible(True)
        self._object_label.setText(
            self.tr("Sticker on {0}").format(
                self._resources.get(
                    sticker.resource_id, sticker.resource_id
                ).name
                if hasattr(
                    self._resources.get(sticker.resource_id), "name"
                )
                else sticker.resource_id
            )
        )
        self._load_object()

    def _find_track_id(self, object_id: str) -> str:
        if self._project is None:
            return self._sticker_track_id
        for track in self._project.timeline.graphics_tracks:
            for item in track.graphics_objects:
                if item.id == object_id:
                    return track.id
        return self._sticker_track_id

    def _load_object(self) -> None:
        sticker = self._current_sticker()
        if sticker is None:
            return
        self._loading = True
        self._duration_edit.setText(
            _fraction_text(sticker.timeline_range.duration.to_fraction())
        )
        self._speed_edit.setText(_fraction_text(sticker.playback.speed))
        self._start_frame_edit.setText(str(sticker.playback.source_start_frame))
        self._loop_check.setChecked(sticker.playback.loop)
        self._x_edit.setText(_fraction_text(sticker.x_fraction * 100))
        self._y_edit.setText(_fraction_text(sticker.y_fraction * 100))
        self._width_edit.setText(_fraction_text(sticker.width_fraction * 100))
        self._opacity_edit.setText(_fraction_text(sticker.opacity * 100))
        self._fade_in_edit.setText(
            _fraction_text(sticker.fade.fade_in.to_fraction())
        )
        self._fade_out_edit.setText(
            _fraction_text(sticker.fade.fade_out.to_fraction())
        )
        self._loading = False

    def _add_sticker(self) -> None:
        from movix.app import animation_default_sticker

        resource = self._selected_resource()
        if resource is None or self._project is None:
            return
        playhead = self._playhead()
        sticker = animation_default_sticker(resource, start=playhead)
        tracks = self._project.timeline.graphics_tracks
        track_id = tracks[-1].id if tracks else "graphics-animation"
        payload = AddGraphicsObjectCommandPayload(
            track_id=track_id,
            object=sticker,
            start=playhead,
            duration=sticker.timeline_range.duration,
            new_track_name=None if tracks else self.tr("Dynamic stickers"),
        )
        self._sticker_track_id = track_id
        self._sticker_object_id = sticker.id
        self.object_requested.emit(payload)

    def _apply_object(self) -> None:
        sticker = self._current_sticker()
        if sticker is None:
            return
        try:
            duration = _parse_fraction(self._duration_edit.text())
            speed = _parse_fraction(self._speed_edit.text())
            start_frame = int(self._start_frame_edit.text().strip())
            x_fraction = _parse_fraction(self._x_edit.text()) / 100
            y_fraction = _parse_fraction(self._y_edit.text()) / 100
            width_fraction = _parse_fraction(self._width_edit.text()) / 100
            opacity = _parse_fraction(self._opacity_edit.text()) / 100
            fade_in = _parse_fraction(self._fade_in_edit.text())
            fade_out = _parse_fraction(self._fade_out_edit.text())
            updated = AnimationStickerObject(
                sticker.id,
                TimeRange(sticker.timeline_range.start, Time.seconds(duration)),
                GraphicsFade(Time.seconds(fade_in), Time.seconds(fade_out)),
                sticker.resource_id,
                AnimationPlayback(speed, self._loop_check.isChecked(), start_frame),
                x_fraction,
                y_fraction,
                width_fraction,
                opacity,
            )
        except Exception:
            self._feedback.setText(
                self.tr("Check the sticker values (speed 1/8–8, 0–100%).")
            )
            self._load_object()
            return
        from movix.app import SetGraphicsObjectCommandPayload

        self._feedback.setText("")
        self.object_requested.emit(
            SetGraphicsObjectCommandPayload(
                self._find_track_id(sticker.id), sticker.id, updated
            )
        )

    def _delete_object(self) -> None:
        sticker = self._current_sticker()
        if sticker is None:
            return
        from movix.app import RemoveGraphicsObjectsCommandPayload

        self.object_requested.emit(
            RemoveGraphicsObjectsCommandPayload(
                self._find_track_id(sticker.id), (sticker.id,)
            )
        )

    def _labelled_edit(
        self,
        layout: QVBoxLayout,
        object_name: str,
        caption: str,
    ) -> QLineEdit:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        label = QLabel(caption, self._editor)
        label.setMinimumWidth(0)
        row.addWidget(label)
        edit = QLineEdit(self._editor)
        edit.setObjectName(object_name)
        edit.setAccessibleName(caption)
        edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        edit.setMinimumWidth(64)
        row.addWidget(edit)
        layout.addLayout(row)
        return edit
