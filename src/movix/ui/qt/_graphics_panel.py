"""The Title / Lower Third / Graphic Inspector panel.

Owner: movix.ui.qt. The panel is a pure view of the Core Project plus a source of
typed command payloads: it never edits the Project, never keeps a second graphics
model and never owns pixels. Every committed change is emitted as the payload of
one ``movix.app`` command, so the Workspace Command Router stays the only writer
and each user action is exactly one history transaction.

Drafts are session-only: text/parameter edits stay in the widgets until Apply,
Cancel restores the current Project values, and a Project revision change,
selection change, tab switch or rejection discards them without touching the
Project.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from movix.core import (
    GRAPHICS_MAX_WIDTH_FRACTION_MAX,
    GRAPHICS_MAX_WIDTH_FRACTION_MIN,
    GRAPHICS_OUTLINE_WIDTH_FRACTION_MAX,
    GRAPHICS_SHADOW_OFFSET_FRACTION_MAX,
    GRAPHICS_SIZE_FRACTION_MAX,
    GRAPHICS_SIZE_FRACTION_MIN,
    GRAPHICS_WEIGHTS,
    FrameRate,
    GraphicObject,
    GraphicsAlignment,
    GraphicsColor,
    GraphicsFade,
    GraphicsFont,
    GraphicsItem,
    GraphicsOutline,
    GraphicsShadow,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextAnimation,
    GraphicsTextAnimationEasing,
    GraphicsTextAnimationPreset,
    GraphicsTextBlock,
    GraphicsTextStyle,
    LowerThirdObject,
    Project,
    Time,
    TimeRange,
    TitleObject,
)
from movix.app import (
    GRAPHICS_STYLE_PRESETS,
    AddGraphicsObjectCommandPayload,
    AddGraphicsTrackCommandPayload,
    GraphicsStylePreset,
    RemoveGraphicsObjectsCommandPayload,
    SetGraphicsFadeCommandPayload,
    SetGraphicsObjectCommandPayload,
    SetGraphicsTextAnimationCommandPayload,
    apply_graphics_style_preset,
)

__all__ = ("_GraphicsPanel",)

_FRACTION_SCALE = 1000
"""Widget step resolution: every edited fraction is an exact multiple of 1/1000."""

_PRESET_PREVIEW_WIDTH = 480
_PRESET_PREVIEW_HEIGHT = 144
_PRESET_CARD_WIDTH = 160
_PRESET_CARD_HEIGHT = 48
_PRESET_CARD_BACKGROUND = (96, 96, 96)
_PRESET_PREVIEW_SIZE_SCALE = Fraction(2)
"""Cards show the preset style at a card-legible scale, not at object size."""

_DEFAULT_ANIMATION_FRAMES = 12
"""Spin-box default after choosing a reveal preset; never auto-committed."""


def _to_fraction(value: float) -> Fraction:
    return Fraction(round(value * _FRACTION_SCALE), _FRACTION_SCALE)


def _from_fraction(value: Fraction) -> float:
    return float(value)


def _color_text(color: GraphicsColor) -> str:
    return f"{color.red:02X}{color.green:02X}{color.blue:02X}{color.alpha:02X}"


def _parse_color(text: str, fallback: GraphicsColor) -> GraphicsColor:
    cleaned = text.strip().lstrip("#")
    if len(cleaned) not in (6, 8):
        return fallback
    try:
        red = int(cleaned[0:2], 16)
        green = int(cleaned[2:4], 16)
        blue = int(cleaned[4:6], 16)
        alpha = int(cleaned[6:8], 16) if len(cleaned) == 8 else 255
    except ValueError:
        return fallback
    return GraphicsColor(red, green, blue, alpha)


@dataclass(frozen=True, slots=True)
class _ObjectRow:
    track_id: str
    object_id: str
    label: str
    kind: str


class _GraphicsPanel(QGroupBox):
    """Title / Lower Third / Graphic creation, editing and Fade."""

    track_requested = Signal(object)
    object_requested = Signal(object)
    edit_requested = Signal(object)
    fade_requested = Signal(object)
    animation_requested = Signal(object)
    delete_requested = Signal(object)
    object_selected = Signal(str)
    # Monitor-only echo of the current uncommitted object; None clears it.
    draft_previewed = Signal(object)

    def __init__(
        self, parent: QWidget | None = None, *,
        playhead: Callable[[], Time] | None = None,
    ) -> None:
        super().__init__(parent)
        self._playhead_provider = playhead
        self.setObjectName("movix-graphics-panel")
        self._project: Project | None = None
        self._revision: int = -1
        self._rows: tuple[_ObjectRow, ...] = ()
        self._selected_object_id: str = ""
        # The exact persisted object whose values are currently in the editor.
        # A repeated projection of an unchanged object must not overwrite an
        # in-progress draft; a changed object (this commit, Undo, another
        # surface, a different selection) always reloads and drops the draft.
        self._loaded_object: GraphicsItem | None = None
        self._draft_dirty = False
        self._loading_draft = False
        # True while the current draft is echoed into Program Preview.
        self._preview_draft_emitted = False
        self._edit_rate: FrameRate = FrameRate(25)
        self._feedback = QLabel("", self)
        self._feedback.setObjectName("movix-graphics-feedback")
        self._feedback.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        actions = QGridLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(4)
        self._add_track = QPushButton(self.tr("Add graphics track"), self)
        self._add_track.setObjectName("movix-graphics-add-track")
        self._add_title = QPushButton(self.tr("Add title"), self)
        self._add_title.setObjectName("movix-graphics-add-title")
        self._add_lower_third = QPushButton(
            self.tr("Add lower third"), self
        )
        self._add_lower_third.setObjectName("movix-graphics-add-lower-third")
        self._add_graphic = QPushButton(self.tr("Add graphic"), self)
        self._add_graphic.setObjectName("movix-graphics-add-graphic")
        for index, button in enumerate(
            (
                self._add_track,
                self._add_title,
                self._add_lower_third,
                self._add_graphic,
            )
        ):
            actions.addWidget(button, index // 2, index % 2)
        layout.addLayout(actions)

        self._objects = QListWidget(self)
        self._objects.setObjectName("movix-graphics-objects")
        self._objects.setMaximumHeight(96)
        layout.addWidget(self._objects)

        self._presets = QGroupBox(self.tr("Style presets"), self)
        self._presets.setObjectName("movix-graphics-presets")
        preset_layout = QGridLayout(self._presets)
        preset_layout.setContentsMargins(6, 6, 6, 6)
        preset_layout.setSpacing(4)
        self._preset_buttons: list[QToolButton] = []
        for index, preset in enumerate(GRAPHICS_STYLE_PRESETS):
            button = QToolButton(self._presets)
            button.setObjectName(f"movix-graphics-preset-{preset.preset_id}")
            button.setText(self.tr(preset.label))
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextUnderIcon
            )
            button.setIconSize(QSize(160, 48))
            button.setMinimumWidth(0)
            button.clicked.connect(
                lambda _checked=False, value=preset: self._on_apply_preset(
                    value
                )
            )
            preset_layout.addWidget(button, index, 0)
            self._preset_buttons.append(button)
        layout.addWidget(self._presets)

        self._editor = QGroupBox(self.tr("Object"), self)
        self._editor.setObjectName("movix-graphics-editor")
        editor_layout = QVBoxLayout(self._editor)
        editor_layout.setContentsMargins(6, 6, 6, 6)
        editor_layout.setSpacing(6)

        self._kind_label = QLabel(self.tr("No object selected"), self)
        self._kind_label.setObjectName("movix-graphics-kind")
        editor_layout.addWidget(self._kind_label)

        self._title_text = QPlainTextEdit(self)
        self._title_text.setObjectName("movix-graphics-title-text")
        self._title_text.setFixedHeight(56)
        editor_layout.addWidget(self._title_text)

        self._primary_text = QLineEdit(self)
        self._primary_text.setObjectName("movix-graphics-primary-text")
        self._primary_text.setPlaceholderText(self.tr("Primary line"))
        editor_layout.addWidget(self._primary_text)

        self._secondary_text = QLineEdit(self)
        self._secondary_text.setObjectName("movix-graphics-secondary-text")
        self._secondary_text.setPlaceholderText(
            self.tr("Secondary line (optional)")
        )
        editor_layout.addWidget(self._secondary_text)

        style_form = QFormLayout()
        style_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        style_form.setContentsMargins(0, 0, 0, 0)
        self._font_family = QComboBox(self)
        self._font_family.setObjectName("movix-graphics-font-family")
        self._font_family.setEditable(True)
        self._font_weight = QComboBox(self)
        self._font_weight.setObjectName("movix-graphics-font-weight")
        for weight in GRAPHICS_WEIGHTS:
            self._font_weight.addItem(str(weight), weight)
        self._size = self._fraction_spin(
            "movix-graphics-size",
            GRAPHICS_SIZE_FRACTION_MIN,
            GRAPHICS_SIZE_FRACTION_MAX,
            4,
        )
        self._alignment = QComboBox(self)
        self._alignment.setObjectName("movix-graphics-alignment")
        for alignment in GraphicsAlignment:
            self._alignment.addItem(alignment.value, alignment)
        self._line_spacing = self._fraction_spin(
            "movix-graphics-line-spacing", Fraction(1, 2), Fraction(3), 3
        )
        self._letter_spacing = self._fraction_spin(
            "movix-graphics-letter-spacing",
            Fraction(-1, 4),
            Fraction(1, 2),
            3,
        )
        self._color = QLineEdit(self)
        self._color.setObjectName("movix-graphics-color")
        self._color.setPlaceholderText("FFFFFFFF")
        self._position_x = self._fraction_spin(
            "movix-graphics-position-x", Fraction(0), Fraction(1), 3
        )
        self._position_y = self._fraction_spin(
            "movix-graphics-position-y", Fraction(0), Fraction(1), 3
        )
        self._max_width = self._fraction_spin(
            "movix-graphics-max-width",
            GRAPHICS_MAX_WIDTH_FRACTION_MIN,
            GRAPHICS_MAX_WIDTH_FRACTION_MAX,
            3,
        )
        style_form.addRow(self.tr("Font"), self._font_family)
        style_form.addRow(self.tr("Weight"), self._font_weight)
        style_form.addRow(self.tr("Size"), self._size)
        style_form.addRow(self.tr("Alignment"), self._alignment)
        style_form.addRow(self.tr("Line spacing"), self._line_spacing)
        style_form.addRow(self.tr("Letter spacing"), self._letter_spacing)
        style_form.addRow(self.tr("Text color"), self._color)
        style_form.addRow(self.tr("Position X"), self._position_x)
        style_form.addRow(self.tr("Position Y"), self._position_y)
        style_form.addRow(self.tr("Wrap width"), self._max_width)
        editor_layout.addLayout(style_form)

        effects = QFormLayout()
        effects.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._outline_enabled = QCheckBox(self.tr("Outline"), self)
        self._outline_enabled.setObjectName("movix-graphics-outline-enabled")
        self._outline_width = self._fraction_spin(
            "movix-graphics-outline-width",
            Fraction(0),
            GRAPHICS_OUTLINE_WIDTH_FRACTION_MAX,
            4,
        )
        self._outline_color = QLineEdit(self)
        self._outline_color.setObjectName("movix-graphics-outline-color")
        self._shadow_enabled = QCheckBox(self.tr("Shadow"), self)
        self._shadow_enabled.setObjectName("movix-graphics-shadow-enabled")
        self._shadow_x = self._fraction_spin(
            "movix-graphics-shadow-x",
            -GRAPHICS_SHADOW_OFFSET_FRACTION_MAX,
            GRAPHICS_SHADOW_OFFSET_FRACTION_MAX,
            3,
        )
        self._shadow_y = self._fraction_spin(
            "movix-graphics-shadow-y",
            -GRAPHICS_SHADOW_OFFSET_FRACTION_MAX,
            GRAPHICS_SHADOW_OFFSET_FRACTION_MAX,
            3,
        )
        self._shadow_color = QLineEdit(self)
        self._shadow_color.setObjectName("movix-graphics-shadow-color")
        effects.addRow(self._outline_enabled)
        effects.setAlignment(self._outline_enabled, Qt.AlignmentFlag.AlignLeft)
        effects.addRow(self.tr("Width"), self._outline_width)
        effects.addRow(self.tr("Color"), self._outline_color)
        effects.addRow(self._shadow_enabled)
        effects.setAlignment(self._shadow_enabled, Qt.AlignmentFlag.AlignLeft)
        effects.addRow(self.tr("X"), self._shadow_x)
        effects.addRow(self.tr("Y"), self._shadow_y)
        effects.addRow(self.tr("Color"), self._shadow_color)
        editor_layout.addLayout(effects)

        background_form = QFormLayout()
        background_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        background_form.setContentsMargins(0, 0, 0, 0)
        self._background_shape = QComboBox(self)
        self._background_shape.setObjectName("movix-graphics-background-shape")
        for shape in GraphicsShape:
            self._background_shape.addItem(shape.value, shape)
        self._background_color = QLineEdit(self)
        self._background_color.setObjectName("movix-graphics-background-color")
        self._background_opacity = self._fraction_spin(
            "movix-graphics-background-opacity", Fraction(0), Fraction(1), 3
        )
        self._background_x = self._fraction_spin(
            "movix-graphics-background-x", Fraction(0), Fraction(1), 3
        )
        self._background_y = self._fraction_spin(
            "movix-graphics-background-y", Fraction(0), Fraction(1), 3
        )
        self._background_width = self._fraction_spin(
            "movix-graphics-background-width",
            Fraction(1, 1000),
            Fraction(1),
            3,
        )
        self._background_height = self._fraction_spin(
            "movix-graphics-background-height",
            Fraction(1, 1000),
            Fraction(1),
            3,
        )
        background_form.addRow(self.tr("Shape"), self._background_shape)
        background_form.addRow(self.tr("Color"), self._background_color)
        background_form.addRow(self.tr("Opacity"), self._background_opacity)
        background_form.addRow(self.tr("X"), self._background_x)
        background_form.addRow(self.tr("Y"), self._background_y)
        background_form.addRow(self.tr("Width"), self._background_width)
        background_form.addRow(self.tr("Height"), self._background_height)
        editor_layout.addLayout(background_form)

        fade_form = QFormLayout()
        fade_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        fade_form.setContentsMargins(0, 0, 0, 0)
        self._fade_in = QSpinBox(self)
        self._fade_in.setObjectName("movix-graphics-fade-in")
        self._fade_in.setRange(0, 100000)
        self._fade_in.setSuffix(self.tr(" frames"))
        self._fade_out = QSpinBox(self)
        self._fade_out.setObjectName("movix-graphics-fade-out")
        self._fade_out.setRange(0, 100000)
        self._fade_out.setSuffix(self.tr(" frames"))
        fade_form.addRow(self.tr("Fade in"), self._fade_in)
        fade_form.addRow(self.tr("Fade out"), self._fade_out)
        editor_layout.addLayout(fade_form)

        buttons = QVBoxLayout()
        self._pending = QLabel("", self)
        self._pending.setObjectName("movix-graphics-pending")
        self._pending.setWordWrap(True)
        buttons.addWidget(self._pending)
        self._apply = QPushButton(self.tr("Apply"), self)
        self._apply.setProperty("movixAction", "primary")
        self._apply.setObjectName("movix-graphics-apply")
        self._apply.setToolTip(self.tr(
            "Apply writes the text, style and background of the selected "
            "object. Enter in the title field starts a new line."
        ))
        self._cancel = QPushButton(self.tr("Cancel"), self)
        self._cancel.setObjectName("movix-graphics-cancel")
        self._cancel.setToolTip(self.tr(
            "Discard the unapplied text, style and background edits."
        ))
        self._reset = QPushButton(self.tr("Reset"), self)
        self._reset.setObjectName("movix-graphics-reset")
        self._delete = QPushButton(self.tr("Delete"), self)
        self._delete.setObjectName("movix-graphics-delete")
        for button in (self._apply, self._cancel, self._reset, self._delete):
            buttons.addWidget(button)
        editor_layout.addLayout(buttons)
        layout.addWidget(self._editor)
        layout.addWidget(self._feedback)

        self._apply_fade = QPushButton(self.tr("Apply fade"), self)
        self._apply_fade.setObjectName("movix-graphics-apply-fade")
        layout.addWidget(self._apply_fade)

        self._animation = QGroupBox(self.tr("Text animation"), self)
        self._animation.setObjectName("movix-graphics-animation")
        animation_layout = QVBoxLayout(self._animation)
        animation_layout.setContentsMargins(6, 6, 6, 6)
        animation_form = QFormLayout()
        animation_form.setRowWrapPolicy(
            QFormLayout.RowWrapPolicy.WrapLongRows
        )
        animation_form.setContentsMargins(0, 0, 0, 0)
        self._animation_preset = QComboBox(self._animation)
        self._animation_preset.setObjectName(
            "movix-graphics-text-animation-preset"
        )
        self._animation_preset.addItem(self.tr("None"), "")
        self._animation_preset.addItem(
            self.tr("Per character appear"),
            GraphicsTextAnimationPreset.APPEAR.value,
        )
        self._animation_preset.addItem(
            self.tr("Per character fade"),
            GraphicsTextAnimationPreset.FADE.value,
        )
        self._animation_duration = QSpinBox(self._animation)
        self._animation_duration.setObjectName(
            "movix-graphics-text-animation-duration"
        )
        self._animation_duration.setRange(0, 100000)
        self._animation_duration.setSuffix(self.tr(" frames"))
        self._animation_easing = QComboBox(self._animation)
        self._animation_easing.setObjectName(
            "movix-graphics-text-animation-easing"
        )
        for label, easing in (
            ("Linear", GraphicsTextAnimationEasing.LINEAR),
            ("Ease in", GraphicsTextAnimationEasing.EASE_IN),
            ("Ease out", GraphicsTextAnimationEasing.EASE_OUT),
            ("Ease in and out", GraphicsTextAnimationEasing.EASE_IN_OUT),
        ):
            self._animation_easing.addItem(self.tr(label), easing.value)
        animation_form.addRow(
            self.tr("Reveal"), self._animation_preset
        )
        animation_form.addRow(
            self.tr("Duration"), self._animation_duration
        )
        animation_form.addRow(self.tr("Easing"), self._animation_easing)
        animation_layout.addLayout(animation_form)
        self._apply_animation = QPushButton(
            self.tr("Apply animation"), self._animation
        )
        self._apply_animation.setObjectName(
            "movix-graphics-apply-text-animation"
        )
        self._apply_animation.setToolTip(
            self.tr(
                "Reveals the text one grapheme cluster at a time. The object "
                "Fade stays independent and multiplies with the reveal."
            )
        )
        animation_layout.addWidget(self._apply_animation)
        layout.addWidget(self._animation)

        self._add_track.clicked.connect(self._on_add_track)
        self._add_title.clicked.connect(
            lambda: self._on_create("title")
        )
        self._add_lower_third.clicked.connect(
            lambda: self._on_create("lower_third")
        )
        self._add_graphic.clicked.connect(lambda: self._on_create("graphic"))
        self._objects.currentRowChanged.connect(self._on_row_changed)
        self._apply.clicked.connect(self._on_apply)
        self._cancel.clicked.connect(self._on_cancel)
        self._reset.clicked.connect(self._on_cancel)
        self._delete.clicked.connect(self._on_delete)
        self._apply_fade.clicked.connect(self._on_apply_fade)
        self._apply_animation.clicked.connect(self._on_apply_animation)
        self._animation_preset.currentIndexChanged.connect(
            self._update_animation_state
        )
        self._connect_draft_signals()
        self._refresh_preset_icons()
        self._set_editor_enabled(False)
        self._update_animation_state()
        self._update_draft_state()

    def _connect_draft_signals(self) -> None:
        """Track one visible "unapplied edits" state for the explicit Apply.

        Text, style and background edits are a composite draft: they stay local
        until Apply (or are dropped by Cancel), so the user must be able to see
        that the visible values are not saved yet.
        """

        for widget in self._editor.findChildren(QWidget):
            if isinstance(widget, QLineEdit):
                widget.textChanged.connect(self._mark_draft_dirty)
            elif isinstance(widget, QPlainTextEdit):
                widget.textChanged.connect(self._mark_draft_dirty)
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                widget.valueChanged.connect(self._mark_draft_dirty)
            elif isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._mark_draft_dirty)
            elif isinstance(widget, QCheckBox):
                widget.toggled.connect(self._mark_draft_dirty)

    def _mark_draft_dirty(self, *_args: object) -> None:
        if self._loading_draft:
            return
        self._draft_dirty = True
        self._update_draft_state()
        self._publish_draft_preview()

    def _publish_draft_preview(self) -> None:
        """Emit the current uncommitted object so Program Preview can echo it.

        The draft itself stays in this panel: the emitted value is a read-only
        echo for the monitor, and an incomplete draft (empty text) emits ``None``
        so the accepted object stays on screen. It never enters Project,
        history, dirty or Export.
        """

        item = self._selected_item()
        if item is None or not self._draft_dirty:
            self.clear_draft_preview()
            return
        edited = self._edited_object(item)
        if edited is None:
            self.clear_draft_preview()
            return
        self._preview_draft_emitted = True
        self.draft_previewed.emit(edited)

    def clear_draft_preview(self) -> None:
        """Drop the monitor echo (Apply, Cancel, Reset and target changes).

        A clear is only published when an echo is actually on screen, so an
        ordinary projection never asks the monitor to refresh for nothing.
        """

        if not self._preview_draft_emitted:
            return
        self._preview_draft_emitted = False
        self.draft_previewed.emit(None)

    def _update_draft_state(self) -> None:
        pending = self._draft_dirty and bool(self._selected_object_id)
        self._pending.setText(self.tr("Unapplied edits") if pending else "")
        self._pending.setVisible(pending)

    # -- style presets --------------------------------------------------

    def _preset_icon(self, preset: GraphicsStylePreset) -> QIcon | None:
        """Render one style card preview through the shared graphics stage.

        The card is a real restricted-preview paint of the preset's declared
        style, not a hand-drawn thumbnail: a machine whose installed fonts
        cover the sample text shows the same pixels the Program stage produces.
        A missing shared stage (no native module, no installed font) simply
        leaves the card without an icon; the card label and the explicit apply
        stay available.
        """

        try:
            from movix.core import ProgramCanvas, TitleObject
            from movix.media import (
                GraphicsObjectPaint,
                GraphicsPaint,
                graphics_display_raster_size,
                paint_graphics_preview_on_canvas,
                resolve_graphics_fonts_for_preview,
            )

            canvas = ProgramCanvas(
                _PRESET_PREVIEW_WIDTH, _PRESET_PREVIEW_HEIGHT, Fraction(1)
            )
            style = preset.style_for(
                GraphicsTextStyle.default(
                    font_family=self._font_family.currentText() or "Segoe UI",
                    y_fraction=Fraction(1, 2),
                    alignment=preset.alignment,
                ),
                size_scale=_PRESET_PREVIEW_SIZE_SCALE,
            )
            sample = TitleObject(
                "preset-preview",
                TimeRange(Time.zero(), Time.seconds(1)),
                GraphicsFade(),
                GraphicsTextBlock(self.tr("Title sample"), style),
            )
            paint = GraphicsPaint(
                (GraphicsObjectPaint(sample, Fraction(1)),),
                allow_fallback=True,
            )
            preview = resolve_graphics_fonts_for_preview(paint)
            width, height = graphics_display_raster_size(canvas)
            # A neutral mid-grey card keeps both light and dark preset text
            # legible; the card is an observation surface, not program pixels.
            base = bytes(_PRESET_CARD_BACKGROUND) * (width * height)
            payload, _report = paint_graphics_preview_on_canvas(
                base, canvas, preview
            )
        except Exception:
            return None
        image = QImage(
            payload,
            width,
            height,
            width * 3,
            QImage.Format.Format_RGB888,
        ).copy()
        pixmap = QPixmap.fromImage(image).scaled(
            _PRESET_CARD_WIDTH,
            _PRESET_CARD_HEIGHT,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        return QIcon(pixmap)

    def _refresh_preset_icons(self) -> None:
        """Render one preview icon per style card once the widgets exist."""

        for button, preset in zip(
            self._preset_buttons, GRAPHICS_STYLE_PRESETS
        ):
            icon = self._preset_icon(preset)
            if icon is not None:
                button.setIcon(icon)

    def _update_preset_state(self, item: GraphicsItem | None) -> None:
        text_object = item is not None and not isinstance(item, GraphicObject)
        self._presets.setVisible(text_object)
        self._presets.setEnabled(text_object)
        for button in self._preset_buttons:
            button.setEnabled(text_object)

    def _on_apply_preset(self, preset: GraphicsStylePreset) -> None:
        """Commit one preset's declared style fields as one transaction.

        Browsing a card changes nothing. Application targets the accepted object
        value, so it never smuggles an uncommitted text or style draft into the
        commit; when a draft exists the user is asked to Apply or Cancel it
        first. Text, identity, range, Fade, background and the existing text
        animation are preserved.
        """

        item = self._selected_item()
        if item is None:
            return
        if isinstance(item, GraphicObject):
            self.set_feedback(
                self.tr("Style presets apply to Title and Lower Third objects.")
            )
            return
        if self._draft_dirty:
            self.set_feedback(
                self.tr(
                    "Apply or cancel the unapplied edits before applying a "
                    "style preset."
                )
            )
            return
        row = self._row_for(item.id)
        if row is None:
            return
        try:
            edited = apply_graphics_style_preset(item, preset)
        except ValueError:
            self.set_feedback(
                self.tr("This object cannot take a text style preset.")
            )
            return
        self.set_feedback("")
        self.edit_requested.emit(
            SetGraphicsObjectCommandPayload(
                track_id=row.track_id,
                origin_id=item.id,
                object=edited,
            )
        )

    # -- text animation -------------------------------------------------

    def _update_animation_state(self, *_args: object) -> None:
        has_preset = bool(self._animation_preset.currentData())
        self._animation_duration.setEnabled(has_preset)
        self._animation_easing.setEnabled(has_preset)
        if has_preset and self._animation_duration.value() <= 0:
            self._animation_duration.setValue(
                min(
                    _DEFAULT_ANIMATION_FRAMES,
                    self._animation_duration.maximum(),
                )
            )

    def _on_apply_animation(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        row = self._row_for(item.id)
        if row is None:
            return
        preset_value = self._animation_preset.currentData()
        if not preset_value:
            animation: GraphicsTextAnimation | None = None
        else:
            frames = self._animation_duration.value()
            if frames <= 0:
                self.set_feedback(
                    self.tr("A text animation needs a positive duration.")
                )
                return
            animation = GraphicsTextAnimation(
                GraphicsTextAnimationPreset(preset_value),
                self._fade_time(frames),
                GraphicsTextAnimationEasing(
                    self._animation_easing.currentData()
                ),
            )
        self.set_feedback("")
        self.animation_requested.emit(
            SetGraphicsTextAnimationCommandPayload(
                row.track_id,
                item.id,
                animation,
            )
        )

    # -- construction helpers -------------------------------------------

    def _fraction_spin(
        self,
        object_name: str,
        minimum: Fraction,
        maximum: Fraction,
        decimals: int,
    ) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(self)
        spin.setObjectName(object_name)
        spin.setDecimals(decimals)
        spin.setRange(float(minimum), float(maximum))
        spin.setSingleStep(float(Fraction(1, 100)))
        return spin

    def _set_editor_enabled(self, enabled: bool) -> None:
        for widget in self._editor.findChildren(QWidget):
            widget.setEnabled(enabled)
        self._delete.setEnabled(enabled)
        self._apply_fade.setEnabled(enabled)
        self._animation.setEnabled(enabled)
        self._apply_animation.setEnabled(enabled)
        if not enabled:
            self._presets.setVisible(False)
            self._presets.setEnabled(False)
            for button in self._preset_buttons:
                button.setEnabled(False)

    # -- projection -----------------------------------------------------

    def project(self, project: Project, revision: int) -> None:
        """Publish one fresh Project projection of the graphics Tracks."""

        self._project = project
        self._revision = revision
        self._edit_rate = project.sequence.program_settings.edit_rate
        rows: list[_ObjectRow] = []
        from movix.core import AnimationStickerObject

        for track in project.timeline.graphics_tracks:
            for item in track.graphics_objects:
                if isinstance(item, AnimationStickerObject):
                    # Animation stickers have their own Inspector owner; this
                    # panel only lists text/shape objects it can edit.
                    continue
                rows.append(
                    _ObjectRow(
                        track_id=track.id,
                        object_id=item.id,
                        label=self._row_label(track.name, item),
                        kind=item.kind.value,
                    )
                )
        self._rows = tuple(rows)
        current = self._selected_object_id
        self._objects.blockSignals(True)
        self._objects.clear()
        for row in self._rows:
            item = QListWidgetItem(row.label, self._objects)
            item.setData(Qt.ItemDataRole.UserRole, row.object_id)
        self._objects.blockSignals(False)
        index = self._index_of(current)
        if index is None:
            self._loaded_object = None
            if self._rows:
                self._objects.setCurrentRow(0)
                self._on_row_changed(0)
            else:
                self._selected_object_id = ""
                self._kind_label.setText(
                    self.tr("No graphics object selected")
                )
                self._set_editor_enabled(False)
        else:
            self._objects.blockSignals(True)
            try:
                self._objects.setCurrentRow(index)
            finally:
                self._objects.blockSignals(False)
            # Adopt the fresh values only when the selected object really
            # changed; an unchanged object keeps whatever the user is editing.
            if self._loaded_object != self._selected_item_for(current):
                self._on_row_changed(index)
            else:
                self._update_draft_state()

    def select_object(self, object_id: str) -> None:
        """Session-only selection published by the Timeline or the list."""

        index = self._index_of(object_id)
        if index is None:
            return
        self._objects.setCurrentRow(index)
        self._on_row_changed(index)

    def selected_object_id(self) -> str:
        return self._selected_object_id

    def set_feedback(self, message: str) -> None:
        self._feedback.setText(message)

    def set_font_families(self, families: tuple[str, ...]) -> None:
        current = self._font_family.currentText()
        was_loading = self._loading_draft
        self._loading_draft = True
        try:
            self._font_family.clear()
            self._font_family.addItems(list(families))
            if current:
                self._font_family.setCurrentText(current)
        finally:
            self._loading_draft = was_loading

    # -- internals ------------------------------------------------------

    def _row_label(self, track_name: str, item: GraphicsItem) -> str:
        kind = self.tr(
            {
                "title": "Title",
                "lower_third": "Lower Third",
                "graphic": "Graphic",
            }[item.kind.value]
        )
        start = item.timeline_range.start
        duration = item.timeline_range.duration
        text = ""
        blocks = item.text_blocks
        if blocks:
            text = blocks[0][1].text.splitlines()[0][:24]
        return f"{track_name} · {kind} · {self._timecode(start)}+{self._timecode(duration)} {text}"

    def _timecode(self, value: Time) -> str:
        rate = self._edit_rate
        position = value.to_fraction() * Fraction(
            rate.numerator, rate.denominator
        )
        frames = position.numerator // position.denominator
        return f"{frames}f"

    def _index_of(self, object_id: str) -> int | None:
        for index, row in enumerate(self._rows):
            if row.object_id == object_id:
                return index
        return None

    def _row_for(self, object_id: str) -> _ObjectRow | None:
        for row in self._rows:
            if row.object_id == object_id:
                return row
        return None

    def _selected_item(self) -> GraphicsItem | None:
        if self._project is None or not self._selected_object_id:
            return None
        try:
            return self._project.timeline.get_graphics_object(
                self._selected_object_id
            )
        except Exception:
            return None

    def _playhead(self) -> Time:
        return (
            self._playhead_provider()
            if self._playhead_provider is not None else Time.zero()
        )

    # -- object creation ------------------------------------------------

    def _on_add_track(self) -> None:
        count = (
            0
            if self._project is None
            else len(self._project.timeline.graphics_tracks)
        )
        self.track_requested.emit(
            AddGraphicsTrackCommandPayload(f"Graphics {count + 1}")
        )

    def _on_create(self, kind: str) -> None:
        if self._project is None:
            return
        tracks = self._project.timeline.graphics_tracks
        if not tracks:
            self.set_feedback(
                self.tr("Add a graphics track before creating an object.")
            )
            return
        self.create_at(kind, tracks[-1].id, self._playhead())

    def create_at(
        self, kind: str, track_id: str, start: Time,
        *, new_track_name: str | None = None,
    ) -> None:
        """Submit a library placement through the existing object command."""
        from movix.app import (
            graphics_default_graphic,
            graphics_default_lower_third,
            graphics_default_title,
        )

        if self._project is None:
            return
        family = self._font_family.currentText() or "Segoe UI"
        if kind == "title":
            item = graphics_default_title(font_family=family)
        elif kind == "lower_third":
            item = graphics_default_lower_third(font_family=family)
        else:
            item = graphics_default_graphic()
        self.object_requested.emit(
            AddGraphicsObjectCommandPayload(
                track_id=track_id,
                object=item,
                start=start,
                duration=item.timeline_range.duration,
                new_track_name=new_track_name,
            )
        )

    def creation_duration(self) -> Time:
        """Use the application default for the library's timed footprint."""
        from movix.app import graphics_default_title

        return graphics_default_title(
            font_family=self._font_family.currentText() or "Segoe UI",
        ).timeline_range.duration

    # -- editing --------------------------------------------------------

    def _on_row_changed(self, index: int) -> None:
        if index < 0 or index >= len(self._rows):
            self._selected_object_id = ""
            self._set_editor_enabled(False)
            self.clear_draft_preview()
            return
        row = self._rows[index]
        item = self._selected_item_for(row.object_id)
        if item is None:
            return
        self._selected_object_id = row.object_id
        self._load_object(item)
        self._set_editor_enabled(True)
        self.object_selected.emit(row.object_id)

    def _selected_item_for(self, object_id: str) -> GraphicsItem | None:
        if self._project is None:
            return None
        try:
            return self._project.timeline.get_graphics_object(object_id)
        except Exception:
            return None

    def _load_object(self, item: GraphicsItem) -> None:
        self._loading_draft = True
        try:
            self._load_object_fields(item)
        finally:
            self._loading_draft = False
        self._loaded_object = item
        self._draft_dirty = False
        self._update_draft_state()
        self.clear_draft_preview()

    def _load_object_fields(self, item: GraphicsItem) -> None:
        kind_name = self.tr(
            {
                "title": "Title",
                "lower_third": "Lower Third",
                "graphic": "Graphic",
            }[item.kind.value]
        )
        self._kind_label.setText(
            self.tr("{kind} · {start} + {duration}").format(
                kind=kind_name,
                start=self._timecode(item.timeline_range.start),
                duration=self._timecode(item.timeline_range.duration),
            )
        )
        blocks = item.text_blocks
        title_block = blocks[0][1] if item.kind.value == "title" else None
        primary = blocks[0][1] if item.kind.value == "lower_third" else None
        secondary = (
            blocks[1][1]
            if item.kind.value == "lower_third" and len(blocks) > 1
            else None
        )
        self._title_text.setPlainText("" if title_block is None else title_block.text)
        self._title_text.setVisible(title_block is not None)
        self._primary_text.setText("" if primary is None else primary.text)
        self._primary_text.setVisible(primary is not None)
        self._secondary_text.setText(
            "" if secondary is None else secondary.text
        )
        self._secondary_text.setVisible(primary is not None)
        style = (
            title_block.style
            if title_block is not None
            else primary.style
            if primary is not None
            else None
        )
        if style is not None:
            self._font_family.setCurrentText(style.font.family)
            index = self._font_weight.findData(style.font.weight)
            if index >= 0:
                self._font_weight.setCurrentIndex(index)
            self._size.setValue(_from_fraction(style.size_fraction))
            self._alignment.setCurrentIndex(
                self._alignment.findData(style.alignment)
            )
            self._line_spacing.setValue(_from_fraction(style.line_spacing))
            self._letter_spacing.setValue(_from_fraction(style.letter_spacing))
            self._color.setText(_color_text(style.color))
            self._position_x.setValue(_from_fraction(style.x_fraction))
            self._position_y.setValue(_from_fraction(style.y_fraction))
            self._max_width.setValue(_from_fraction(style.max_width_fraction))
            self._outline_enabled.setChecked(style.outline.enabled)
            self._outline_width.setValue(
                _from_fraction(style.outline.width_fraction)
            )
            self._outline_color.setText(_color_text(style.outline.color))
            self._shadow_enabled.setChecked(style.shadow.enabled)
            self._shadow_x.setValue(
                _from_fraction(style.shadow.offset_x_fraction)
            )
            self._shadow_y.setValue(
                _from_fraction(style.shadow.offset_y_fraction)
            )
            self._shadow_color.setText(_color_text(style.shadow.color))
        background = self._background_of(item)
        shape = (
            background.shape
            if background is not None
            else GraphicsShape.RECTANGLE
        )
        self._background_shape.setCurrentIndex(
            self._background_shape.findData(shape)
        )
        self._background_color.setText(
            _color_text(
                GraphicsColor(0, 0, 0, 180)
                if background is None
                else background.color
            )
        )
        self._background_opacity.setValue(
            _from_fraction(
                Fraction(1) if background is None else background.opacity
            )
        )
        self._background_x.setValue(
            _from_fraction(
                Fraction(1, 10) if background is None else background.x_fraction
            )
        )
        self._background_y.setValue(
            _from_fraction(
                Fraction(1, 10) if background is None else background.y_fraction
            )
        )
        self._background_width.setValue(
            _from_fraction(
                Fraction(1, 2)
                if background is None
                else background.width_fraction
            )
        )
        self._background_height.setValue(
            _from_fraction(
                Fraction(1, 5)
                if background is None
                else background.height_fraction
            )
        )
        self._fade_in.setValue(self._frames(item.fade.fade_in))
        self._fade_out.setValue(self._frames(item.fade.fade_out))
        self._fade_in.setMaximum(max(0, self._frames(item.timeline_range.duration)))
        self._fade_out.setMaximum(
            max(0, self._frames(item.timeline_range.duration))
        )
        self._load_text_animation(item)

    def _load_text_animation(self, item: GraphicsItem) -> None:
        """Project the accepted text animation into its own explicit Apply."""

        animation = getattr(item, "text_animation", None)
        self._animation.setVisible(not isinstance(item, GraphicObject))
        self._animation.setEnabled(not isinstance(item, GraphicObject))
        index = self._animation_preset.findData(
            "" if animation is None else animation.preset.value
        )
        self._animation_preset.setCurrentIndex(max(0, index))
        duration = (
            0 if animation is None else self._frames(animation.duration)
        )
        self._animation_duration.setMaximum(
            max(0, self._frames(item.timeline_range.duration))
        )
        self._animation_duration.setValue(duration)
        easing = (
            GraphicsTextAnimationEasing.LINEAR
            if animation is None
            else animation.easing
        )
        easing_index = self._animation_easing.findData(easing.value)
        self._animation_easing.setCurrentIndex(max(0, easing_index))
        self._update_animation_state()
        self._update_preset_state(item)

    def _frames(self, value: Time) -> int:
        rate = self._edit_rate
        position = value.to_fraction() * Fraction(
            rate.numerator, rate.denominator
        )
        return int(position.numerator // position.denominator)

    def _fade_time(self, frames: int) -> Time:
        return Time.frames(frames, self._edit_rate)

    @staticmethod
    def _background_of(item: GraphicsItem) -> GraphicsShapeStyle | None:
        if isinstance(item, GraphicObject):
            return item.shape
        return item.background

    def _build_style(self, origin: GraphicsTextStyle) -> GraphicsTextStyle:
        return replace(
            origin,
            font=GraphicsFont(
                self._font_family.currentText(),
                int(self._font_weight.currentData()),
            ),
            size_fraction=_to_fraction(self._size.value()),
            color=_parse_color(self._color.text(), origin.color),
            alignment=GraphicsAlignment(self._alignment.currentData()),
            line_spacing=_to_fraction(self._line_spacing.value()),
            letter_spacing=_to_fraction(self._letter_spacing.value()),
            outline=GraphicsOutline(
                enabled=self._outline_enabled.isChecked(),
                width_fraction=_to_fraction(self._outline_width.value()),
                color=_parse_color(
                    self._outline_color.text(), origin.outline.color
                ),
            ),
            shadow=GraphicsShadow(
                enabled=self._shadow_enabled.isChecked(),
                offset_x_fraction=_to_fraction(self._shadow_x.value()),
                offset_y_fraction=_to_fraction(self._shadow_y.value()),
                color=_parse_color(
                    self._shadow_color.text(), origin.shadow.color
                ),
            ),
            x_fraction=_to_fraction(self._position_x.value()),
            y_fraction=_to_fraction(self._position_y.value()),
            max_width_fraction=_to_fraction(self._max_width.value()),
        )

    def _build_background(
        self,
        origin: GraphicsShapeStyle | None,
    ) -> GraphicsShapeStyle | None:
        if origin is None:
            return None
        shape = GraphicsShape(self._background_shape.currentData())
        fallback = origin.color
        color = _parse_color(self._background_color.text(), fallback)
        if shape is GraphicsShape.SOLID:
            return GraphicsShapeStyle.solid(
                color,
                _to_fraction(self._background_opacity.value()),
            )
        return replace(
            origin,
            shape=shape,
            x_fraction=_to_fraction(self._background_x.value()),
            y_fraction=_to_fraction(self._background_y.value()),
            width_fraction=_to_fraction(self._background_width.value()),
            height_fraction=_to_fraction(self._background_height.value()),
            color=color,
            opacity=_to_fraction(self._background_opacity.value()),
        )

    def _edited_object(self, item: GraphicsItem) -> GraphicsItem | None:
        """Return the full edited object value, or None for an invalid draft."""

        if isinstance(item, TitleObject):
            text = self._title_text.toPlainText()
            if not text.strip():
                self.set_feedback(
                    self.tr("A title needs non-empty text, or delete it.")
                )
                return None
            return replace(
                item,
                text=GraphicsTextBlock(
                    text, self._build_style(item.text.style)
                ),
                background=self._build_background(item.background),
            )
        if isinstance(item, LowerThirdObject):
            primary = self._primary_text.text()
            if not primary.strip():
                self.set_feedback(
                    self.tr("A lower third needs a non-empty primary line.")
                )
                return None
            secondary_text = self._secondary_text.text()
            secondary = (
                None
                if not secondary_text.strip()
                else GraphicsTextBlock(
                    secondary_text,
                    self._build_style(
                        item.secondary.style
                        if item.secondary is not None
                        else item.primary.style
                    ),
                )
            )
            return replace(
                item,
                primary=GraphicsTextBlock(
                    primary, self._build_style(item.primary.style)
                ),
                secondary=secondary,
                background=self._build_background(item.background),
            )
        if isinstance(item, GraphicObject):
            background = self._build_background(item.shape)
            if background is None:  # pragma: no cover - always present
                return None
            return replace(item, shape=background)
        return None

    def _on_apply(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        row = self._row_for(item.id)
        if row is None:
            return
        edited = self._edited_object(item)
        if edited is None:
            return
        self.edit_requested.emit(
            SetGraphicsObjectCommandPayload(
                track_id=row.track_id,
                origin_id=item.id,
                object=edited,
            )
        )

    def _on_cancel(self) -> None:
        item = self._selected_item()
        self.set_feedback("")
        if item is not None:
            self._load_object(item)

    def _on_delete(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        row = self._row_for(item.id)
        if row is None:
            return
        self.delete_requested.emit(
            RemoveGraphicsObjectsCommandPayload(row.track_id, (item.id,))
        )

    def _on_apply_fade(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        row = self._row_for(item.id)
        if row is None:
            return
        self.fade_requested.emit(
            SetGraphicsFadeCommandPayload(
                row.track_id,
                item.id,
                GraphicsFade(
                    self._fade_time(self._fade_in.value()),
                    self._fade_time(self._fade_out.value()),
                ),
            )
        )
