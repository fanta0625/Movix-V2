"""Qt dialogs for Media Bin organization and low-risk Asset metadata.

These are presentation-only: a name dialog returns a validated string, the
deletion dialog renders the app-issued complete-Project impact and returns an
immutable confirmation, and the Asset info dialog returns an
``AssetUserMetadata`` value (or ``None`` for "clear every override"). None of
them mutates a Project or owns organization truth; the unique Workspace command
Router re-evaluates every payload before the single Project transaction runs.
"""

from __future__ import annotations

from uuid import uuid4

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QDialog,
        QFormLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPlainTextEdit,
        QPushButton,
        QSizePolicy,
        QVBoxLayout,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to edit media bins and metadata."
        ) from error
    raise

from movix.app import MediaBinDeletionCheck, MediaDeleteBinCommandPayload
from movix.core import (
    Asset,
    AssetUserMetadata,
    MEDIA_BIN_NAME_MAX_LENGTH,
    normalize_asset_tags,
)

from ._ui_foundation import _UiDialog, _UiField


def _wrapped(label: QLabel) -> QLabel:
    label.setWordWrap(True)
    label.setAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
    )
    label.setSizePolicy(
        QSizePolicy.Policy.Expanding,
        QSizePolicy.Policy.Maximum,
    )
    return label


class MediaBinNameDialog(_UiDialog):
    """Create or rename one media bin inside the current scope."""

    def __init__(
        self,
        *,
        title: str,
        initial_name: str = "",
        parent=None,
    ) -> None:
        super().__init__(
            parent,
            title=title,
            object_name="movix-media-bin-name-dialog",
            width=420,
            scroll=False,
        )
        self._name: str | None = None
        self._name_edit = QLineEdit(initial_name, self.surface)
        self._name_edit.setObjectName("movix-media-bin-name")
        self._name_edit.setAccessibleName(self.tr("Bin name"))
        self._name_edit.setMaxLength(MEDIA_BIN_NAME_MAX_LENGTH)
        self._name_edit.selectAll()
        self.add(_UiField(self._name_edit, label=self.tr("Name")))
        self._error = QLabel("", self.surface)
        self._error.setObjectName("movix-media-bin-name-error")
        _wrapped(self._error)
        self._error.setVisible(False)
        self.add(self._error)
        self.add_stretch()

        box = self.finish(
            self.tr("Save"),
            secondary_text=self.tr("Cancel"),
            primary_object_name="movix-media-bin-name-accept",
            secondary_object_name="movix-media-bin-name-cancel",
            auto_accept=False,
        )
        self._accept_button = self.primary_button
        self._cancel = self.secondary_button
        assert self._accept_button is not None and self._cancel is not None
        self._accept_button.setDefault(True)
        self._accept_button.clicked.connect(self._accept_name)
        box.rejected.connect(self.reject)

    @property
    def name(self) -> str | None:
        return self._name

    def show_error(self, text: str) -> None:
        """Show one explicit refusal reason without closing the dialog."""

        self._error.setText(text)
        self._error.setVisible(bool(text))

    def _accept_name(self) -> None:
        value = self._name_edit.text().strip()
        if not value:
            self.show_error(self.tr("Enter a name for the media bin."))
            return
        self._name = value
        self.accept()


class MediaBinDeletionDialog(_UiDialog):
    """Show where a deleted bin's contents go before confirming."""

    def __init__(
        self,
        *,
        check: MediaBinDeletionCheck,
        parent=None,
    ) -> None:
        super().__init__(
            parent,
            title=self.tr("Delete Media Bin"),
            object_name="movix-media-bin-deletion",
            width=520,
            scroll=False,
        )
        if not isinstance(check, MediaBinDeletionCheck):
            raise TypeError("check must be a MediaBinDeletionCheck")
        self._check = check
        self._confirmation: MediaDeleteBinCommandPayload | None = None
        form = self.add_form()
        form.addRow(
            self.tr("Bin"), _wrapped(QLabel(self._bin_name(), self.surface))
        )
        form.addRow(
            self.tr("Contents"),
            _wrapped(QLabel(self._contents_text(), self.surface)),
        )
        form.addRow(
            self.tr("Destination"),
            _wrapped(QLabel(self._destination_text(), self.surface)),
        )
        form.addRow(
            self.tr("Media files"),
            _wrapped(QLabel(self.tr("Unchanged"), self.surface)),
        )
        form.addRow(
            self.tr("Timeline clips"),
            _wrapped(QLabel(self.tr("Unchanged"), self.surface)),
        )
        self.add_stretch()

        box = self.finish(
            self._confirm_label(),
            secondary_text=self.tr("Cancel"),
            primary_object_name="movix-media-bin-deletion-confirm",
            secondary_object_name="movix-media-bin-deletion-cancel",
            auto_accept=False,
        )
        self._confirm = self.primary_button
        self._cancel = self.secondary_button
        assert self._confirm is not None and self._cancel is not None
        self._confirm.setDefault(True)
        self._confirm.setEnabled(
            self._check.accepted and self._check.impact is not None
        )
        self._confirm.clicked.connect(self._confirm_deletion)
        box.rejected.connect(self.reject)

    @property
    def confirmation(self) -> MediaDeleteBinCommandPayload | None:
        return self._confirmation

    def _bin_name(self) -> str:
        impact = self._check.impact
        return "" if impact is None else impact.bin_name

    def _contents_text(self) -> str:
        impact = self._check.impact
        if impact is None:
            return self.tr("This media bin is no longer part of the Project.")
        return self.tr("{bins} child bin(s) and {assets} asset(s).").format(
            bins=len(impact.child_bin_ids),
            assets=len(impact.member_asset_ids),
        )

    def _destination_text(self) -> str:
        impact = self._check.impact
        if impact is None:
            return ""
        if impact.parent_name is None:
            return self.tr("Unclassified (the bin's contents move to the root)")
        if not impact.child_bin_ids and not impact.member_asset_ids:
            return impact.parent_name
        return self.tr(
            "\"{parent}\" (child bins keep their assets; this bin's own assets "
            "are listed there instead)"
        ).format(parent=impact.parent_name)

    def _confirm_label(self) -> str:
        impact = self._check.impact
        if impact is not None and impact.is_empty:
            return self.tr("Delete Empty Bin")
        return self.tr("Move Contents Up and Delete")

    def _confirm_deletion(self) -> None:
        if not self._check.accepted:
            return
        self._confirmation = MediaDeleteBinCommandPayload(
            bin_id=self._check.bin_id,
            transaction_id=f"media-bin-delete-{uuid4().hex}",
        )
        self.accept()


class MediaAssetInfoDialog(QDialog):
    """Edit the low-risk user overrides of exactly one Asset.

    The dialog shows the imported facts as read-only context and never offers to
    override them: frame rate, timecode, color, channels, path, Stream and
    binding remain media truth owned by the observation/Color/audio owners.
    """

    def __init__(
        self,
        *,
        asset: Asset,
        parent=None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(asset, Asset):
            raise TypeError("asset must be an Asset")
        self._asset = asset
        self._metadata: AssetUserMetadata | None = None
        self.setObjectName("movix-media-asset-info")
        self.setModal(True)
        self.setWindowTitle(self.tr("Asset Info"))
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.addWidget(
            _wrapped(
                QLabel(
                    self.tr(
                        "Only the display name, notes and tags below are user "
                        "overrides. Imported media facts stay unchanged."
                    ),
                    self,
                )
            )
        )
        form = QFormLayout()
        form.addRow(
            self.tr("Original name"),
            _wrapped(QLabel(asset.name, self)),
        )
        self._display_name = QLineEdit(
            asset.user_metadata.display_name or "", self
        )
        self._display_name.setObjectName("movix-media-asset-info-display-name")
        self._display_name.setAccessibleName(self.tr("Display name"))
        self._display_name.setPlaceholderText(asset.name)
        form.addRow(self.tr("Display name"), self._display_name)
        self._notes = QPlainTextEdit(
            asset.user_metadata.notes or "", self
        )
        self._notes.setObjectName("movix-media-asset-info-notes")
        self._notes.setAccessibleName(self.tr("Notes"))
        self._notes.setFixedHeight(96)
        form.addRow(self.tr("Notes"), self._notes)
        self._tags = QLineEdit(
            ", ".join(asset.user_metadata.tags), self
        )
        self._tags.setObjectName("movix-media-asset-info-tags")
        self._tags.setAccessibleName(self.tr("Tags"))
        self._tags.setPlaceholderText(self.tr("Comma separated, e.g. drone, b-roll"))
        form.addRow(self.tr("Tags"), self._tags)
        layout.addLayout(form)
        self._feedback = QLabel("", self)
        self._feedback.setObjectName("movix-media-asset-info-feedback")
        self._feedback.setVisible(False)
        layout.addWidget(_wrapped(self._feedback))
        buttons = QHBoxLayout()
        self._clear_button = QPushButton(
            self.tr("Clear Overrides"), self
        )
        self._clear_button.setObjectName("movix-media-asset-info-clear")
        self._clear_button.setEnabled(
            not asset.user_metadata.is_empty
        )
        self._clear_button.clicked.connect(self._clear_overrides)
        buttons.addWidget(self._clear_button)
        buttons.addStretch(1)
        self._cancel = QPushButton(self.tr("Cancel"), self)
        self._cancel.setObjectName("movix-media-asset-info-cancel")
        self._cancel.clicked.connect(self.reject)
        buttons.addWidget(self._cancel)
        self._save = QPushButton(self.tr("Save"), self)
        self._save.setObjectName("movix-media-asset-info-save")
        self._save.setDefault(True)
        self._save.clicked.connect(self._save_metadata)
        buttons.addWidget(self._save)
        layout.addLayout(buttons)

    @property
    def user_metadata(self) -> AssetUserMetadata | None:
        """The edited override, or ``None`` when every override is cleared."""

        return self._metadata

    def show_feedback(self, text: str) -> None:
        self._feedback.setText(text)
        self._feedback.setVisible(bool(text))

    def _clear_overrides(self) -> None:
        self._display_name.clear()
        self._notes.clear()
        self._tags.clear()
        self._metadata = None
        self.accept()

    def _save_metadata(self) -> None:
        display_name = self._display_name.text().strip() or None
        notes = self._notes.toPlainText()
        raw_tags = tuple(
            value.strip()
            for value in self._tags.text().split(",")
            if value.strip()
        )
        try:
            metadata = AssetUserMetadata(
                display_name=display_name,
                notes=notes,
                tags=normalize_asset_tags(raw_tags),
            )
        except Exception as error:
            self.show_feedback(self._refusal_text(error))
            return
        self._metadata = metadata
        self.accept()

    def _refusal_text(self, error: Exception) -> str:
        details = getattr(error, "details", None) or {}
        reason = details.get("reason", "") if isinstance(details, dict) else ""
        messages = {
            "display_name_empty": self.tr(
                "The display name must not be empty."
            ),
            "display_name_too_long": self.tr(
                "The display name is too long."
            ),
            "display_name_control_character": self.tr(
                "The display name must not contain control characters."
            ),
            "asset_notes_too_long": self.tr("The notes are too long."),
            "asset_notes_control_character": self.tr(
                "The notes must not contain control characters."
            ),
            "asset_tag_empty": self.tr("A tag must not be empty."),
            "asset_tag_separator": self.tr(
                "Separate tags with commas instead of including a comma."
            ),
            "asset_tag_too_long": self.tr("A tag is too long."),
            "asset_tags_too_many": self.tr("Too many tags."),
        }
        return messages.get(reason, self.tr("These values were refused."))


__all__: list[str] = []
