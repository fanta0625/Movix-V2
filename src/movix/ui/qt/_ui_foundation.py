"""One private structural foundation shared by every Movix Qt surface.

Panels, inspector pages and dialogs are all built from the same four parts:
a :class:`_UiSurface` frame, optional :class:`_UiSection` groups,
:class:`_UiField` rows and one :class:`_UiActionRow` footer. The structure is
expected to carry the meaning: ordering, grouping, alignment and emphasis
explain what a surface does, so components here never add their own editorial
sentence, helper paragraph or repeated heading.

This module owns geometry and presentation only. It never reads or writes a
Project, a session, a command or any domain state.
"""

from __future__ import annotations

from dataclasses import dataclass

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import (
        QDialog,
        QDialogButtonBox,
        QFormLayout,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:  # pragma: no cover - environment guard
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise


@dataclass(frozen=True, slots=True)
class _UiMetrics:
    """The single spacing, radius and control-height scale of the product."""

    gutter_xs: int = 4
    gutter_s: int = 8
    gutter_m: int = 12
    gutter_l: int = 16
    gutter_xl: int = 24
    radius_s: int = 4
    radius_m: int = 8
    radius_l: int = 12
    control_height: int = 28
    action_height: int = 32
    header_height: int = 32
    label_width: int = 92
    dialog_width: int = 560
    dialog_min_height: int = 320


UI_METRICS = _UiMetrics()

_SURFACE_ROLES = frozenset({"panel", "dock", "inspector", "dialog", "page"})


def _require_role(role: str) -> str:
    if role not in _SURFACE_ROLES:
        raise ValueError(f"unknown UI surface role: {role!r}")
    return role


class _UiDivider(QFrame):
    """A one pixel separator between otherwise aligned groups."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-divider")
        self.setFrameShape(QFrame.Shape.HLine)
        self.setFrameShadow(QFrame.Shadow.Plain)
        self.setFixedHeight(1)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )


class _UiHeader(QWidget):
    """A surface header: an optional title and its direct actions."""

    def __init__(
        self,
        parent: QWidget,
        *,
        title: str | None,
        icon: QIcon | None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-header")
        self.setFixedHeight(UI_METRICS.header_height)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(UI_METRICS.gutter_s)
        self.icon_label: QLabel | None = None
        if icon is not None and not icon.isNull():
            self.icon_label = QLabel(self)
            self.icon_label.setObjectName("movix-ui-header-icon")
            self.icon_label.setPixmap(icon.pixmap(16, 16))
            row.addWidget(self.icon_label)
        self.title_label: QLabel | None = None
        if title:
            self.title_label = QLabel(title, self)
            self.title_label.setObjectName("movix-ui-header-title")
            self.title_label.setTextFormat(Qt.TextFormat.PlainText)
            row.addWidget(self.title_label)
        row.addStretch(1)
        self.action_row = QHBoxLayout()
        self.action_row.setContentsMargins(0, 0, 0, 0)
        self.action_row.setSpacing(UI_METRICS.gutter_xs)
        row.addLayout(self.action_row)

    def set_title(self, title: str) -> None:
        if self.title_label is None:
            raise RuntimeError("this header has no title label")
        self.title_label.setText(title)

    def add_action(self, widget: QWidget) -> QWidget:
        self.action_row.addWidget(widget)
        return widget


class _UiSection(QWidget):
    """One aligned group inside a surface.

    ``title`` is a structure marker, not an explanation: when the controls
    already show what the group is, callers pass ``None`` and the group is
    expressed by spacing and alignment alone.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str | None = None,
        spacing: int = UI_METRICS.gutter_s,
        card: bool = False,
        margins: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-section")
        self.setProperty("movixSection", True)
        if card:
            self.setProperty("movixCard", True)
            self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root = QVBoxLayout(self)
        root.setContentsMargins(*margins)
        root.setSpacing(UI_METRICS.gutter_xs)
        self.title_label: QLabel | None = None
        if title:
            self.title_label = QLabel(title, self)
            self.title_label.setObjectName("movix-ui-section-title")
            self.title_label.setTextFormat(Qt.TextFormat.PlainText)
            root.addWidget(self.title_label)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(spacing)
        root.addLayout(self.body)

    def add(self, widget: QWidget, *, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout: object, *, stretch: int = 0) -> object:
        self.body.addLayout(layout, stretch)
        return layout

    def add_row(
        self, *widgets: QWidget, spacing: int = UI_METRICS.gutter_s
    ) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(spacing)
        for widget in widgets:
            row.addWidget(widget)
        self.body.addLayout(row)
        return row


class _UiField(QWidget):
    """One control with its structural label.

    A visible label is an alignment element: it lines the control up with its
    neighbours. When the control already names itself (an icon button, a
    segmented choice, a labelled combo), pass ``label_visible=False`` and the
    label only becomes the accessible name, so nothing is said twice.
    """

    def __init__(
        self,
        control: QWidget,
        *,
        label: str | None = None,
        label_visible: bool = True,
        label_width: int | None = UI_METRICS.label_width,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-field")
        self.control = control
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(UI_METRICS.gutter_s)
        self.label: QLabel | None = None
        if label:
            if label_visible:
                self.label = QLabel(label, self)
                self.label.setObjectName("movix-ui-field-label")
                self.label.setTextFormat(Qt.TextFormat.PlainText)
                if label_width is not None:
                    self.label.setFixedWidth(label_width)
                self.label.setAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
                row.addWidget(self.label)
            else:
                control.setToolTip(label)
            if not control.accessibleName():
                control.setAccessibleName(label)
            if control.parent() is None:
                control.setParent(self)
        row.addWidget(control, 1)


class _UiEmptyState(QWidget):
    """What a surface shows when it has nothing to show.

    One short noun phrase plus, at most, the one action that resolves it. No
    paragraph, no instruction block.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str = "",
        action: QPushButton | None = None,
        minimum_height: int = 120,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-empty-state")
        self.setMinimumHeight(minimum_height)
        column = QVBoxLayout(self)
        column.setContentsMargins(
            UI_METRICS.gutter_l,
            UI_METRICS.gutter_l,
            UI_METRICS.gutter_l,
            UI_METRICS.gutter_l,
        )
        column.setSpacing(UI_METRICS.gutter_m)
        column.addStretch(1)
        self.title = QLabel(title, self)
        self.title.setObjectName("movix-ui-empty-title")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        column.addWidget(self.title)
        self.action = action
        if action is not None:
            if action.parent() is None:
                action.setParent(self)
            column.addWidget(action, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addStretch(1)

    def set_title(self, title: str) -> None:
        self.title.setText(title)


class _UiActionRow(QWidget):
    """The one footer: secondary actions first, the primary action last."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        spacing: int = UI_METRICS.gutter_s,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-action-row")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(spacing)
        row.addStretch(1)
        self.row = row

    def add(
        self, button: QWidget, *, primary: bool = False
    ) -> QWidget:
        if primary:
            button.setProperty("movixAction", "primary")
        elif not button.property("movixAction"):
            button.setProperty("movixAction", "secondary")
        self.row.addWidget(button)
        return button


class _UiSurface(QWidget):
    """The father component of every Movix Qt surface.

    ``role`` selects the QSS grammar (``panel``, ``dock``, ``inspector``,
    ``dialog``, ``page``). A surface owns three regions in a fixed vertical
    order: header, body, footer. Callers add structure, never prose.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        role: str = "panel",
        title: str | None = None,
        icon: QIcon | None = None,
        spacing: int = UI_METRICS.gutter_s,
        margins: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-surface")
        self.setProperty("movixSurface", _require_role(role))
        root = QVBoxLayout(self)
        root.setContentsMargins(*margins)
        root.setSpacing(spacing)
        self.header: _UiHeader | None = None
        if title or (icon is not None and not icon.isNull()):
            self.header = _UiHeader(self, title=title, icon=icon)
            root.addWidget(self.header)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(spacing)
        root.addLayout(self.body, 1)
        self.footer: _UiActionRow | None = None
        self._root = root

    # -- structure ---------------------------------------------------------
    def add(self, widget: QWidget, *, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout: object, *, stretch: int = 0) -> object:
        self.body.addLayout(layout, stretch)
        return layout

    def add_stretch(self, stretch: int = 1) -> None:
        self.body.addStretch(stretch)

    def add_section(
        self,
        title: str | None = None,
        *,
        spacing: int = UI_METRICS.gutter_s,
    ) -> _UiSection:
        section = _UiSection(self, title=title, spacing=spacing)
        self.body.addWidget(section)
        return section

    def add_divider(self) -> _UiDivider:
        divider = _UiDivider(self)
        self.body.addWidget(divider)
        return divider

    def header_action(self, widget: QWidget) -> QWidget:
        if self.header is None:
            raise RuntimeError("this surface has no header")
        return self.header.add_action(widget)

    def footer_row(self) -> _UiActionRow:
        if self.footer is None:
            self.footer = _UiActionRow(self)
            self._root.addWidget(self.footer)
        return self.footer


class _UiScrollBody(QScrollArea):
    """Scroll only when the body genuinely exceeds the available height."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        margins: tuple[int, int, int, int] = (
            UI_METRICS.gutter_xl,
            UI_METRICS.gutter_l,
            UI_METRICS.gutter_xl,
            UI_METRICS.gutter_l,
        ),
        spacing: int = UI_METRICS.gutter_m,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-ui-scroll-body")
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.content = QWidget(self)
        self.content.setObjectName("movix-ui-scroll-content")
        self._layout = QVBoxLayout(self.content)
        self._layout.setContentsMargins(*margins)
        self._layout.setSpacing(spacing)
        self.setWidget(self.content)

    @property
    def body(self) -> QVBoxLayout:
        return self._layout

    def add(self, widget: QWidget, *, stretch: int = 0) -> QWidget:
        self._layout.addWidget(widget, stretch)
        return widget


class _UiDialog(QDialog):
    """The one dialog frame: body content on top, one action row below.

    The window title carries the dialog name, so no body heading repeats it.
    ``finish`` builds the shared ``QDialogButtonBox`` footer; callers keep their
    own attribute names on the returned buttons.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str,
        object_name: str,
        width: int = UI_METRICS.dialog_width,
        minimum_size: tuple[int, int] | None = None,
        scroll: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setAccessibleName(title)
        self.setMinimumWidth(width)
        if minimum_size is not None:
            self.setMinimumSize(*minimum_size)
        else:
            self.setMinimumSize(
                width, UI_METRICS.dialog_min_height if scroll else 0
            )

        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.surface = _UiSurface(self, role="dialog")
        shell.addWidget(self.surface, 1)
        self.scroll: _UiScrollBody | None = None
        if scroll:
            self.scroll = _UiScrollBody(self.surface)
            self.surface.add(self.scroll, stretch=1)
            self.body = self.scroll.body
        else:
            self.surface.layout().setContentsMargins(
                UI_METRICS.gutter_xl,
                UI_METRICS.gutter_l,
                UI_METRICS.gutter_xl,
                UI_METRICS.gutter_l,
            )
            self.body = self.surface.body

        self.buttons: QDialogButtonBox | None = None
        self.primary_button: QPushButton | None = None
        self.secondary_button: QPushButton | None = None

    # -- body --------------------------------------------------------------
    def add(self, widget: QWidget, *, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_section(self, title: str | None = None) -> _UiSection:
        section = _UiSection(self.surface, title=title)
        self.body.addWidget(section)
        return section

    def add_stretch(self, stretch: int = 1) -> None:
        self.body.addStretch(stretch)

    def add_form(self) -> QFormLayout:
        """Return one aligned label/value form owned by the dialog body."""

        holder = QWidget(self.surface)
        form = QFormLayout(holder)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(UI_METRICS.gutter_m)
        form.setVerticalSpacing(UI_METRICS.gutter_s)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        self.body.addWidget(holder)
        return form

    # -- footer ------------------------------------------------------------
    def finish(
        self,
        primary_text: str,
        *,
        secondary_text: str | None = None,
        primary_object_name: str | None = None,
        secondary_object_name: str | None = None,
        auto_accept: bool = True,
    ) -> QDialogButtonBox:
        frame = QFrame(self.surface)
        frame.setObjectName("movix-ui-dialog-footer")
        root = QVBoxLayout(frame)
        root.setContentsMargins(
            UI_METRICS.gutter_xl,
            0,
            UI_METRICS.gutter_xl,
            UI_METRICS.gutter_l,
        )
        root.setSpacing(0)
        root.addWidget(_UiDivider(frame))
        box = QDialogButtonBox(frame)
        box.setObjectName("movix-ui-dialog-buttons")
        box.setContentsMargins(0, UI_METRICS.gutter_m, 0, 0)
        primary = box.addButton(
            primary_text, QDialogButtonBox.ButtonRole.AcceptRole
        )
        primary.setProperty("movixAction", "primary")
        primary.setObjectName(primary_object_name or "movix-ui-primary")
        primary.setMinimumHeight(UI_METRICS.action_height)
        if secondary_text is not None:
            secondary = box.addButton(
                secondary_text, QDialogButtonBox.ButtonRole.RejectRole
            )
            secondary.setProperty("movixAction", "secondary")
            secondary.setObjectName(
                secondary_object_name or "movix-ui-secondary"
            )
            secondary.setMinimumHeight(UI_METRICS.action_height)
            secondary.setAutoDefault(False)
            self.secondary_button = secondary
        if auto_accept:
            box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        root.addWidget(box)
        self.surface._root.addWidget(frame)
        self.buttons = box
        self.primary_button = primary
        return box


__all__: list[str] = []
