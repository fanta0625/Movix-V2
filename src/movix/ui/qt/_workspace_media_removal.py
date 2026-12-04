"""Qt confirmation dialog for the formal Media Asset removal command."""

from __future__ import annotations

from uuid import uuid4

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QDialogButtonBox,
        QLabel,
        QPushButton,
        QSizePolicy,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use Media Asset removal."
        ) from error
    raise

from movix.app import (
    MediaAssetRemovalCheck,
    MediaAssetRemovalReasonCode,
    MediaRemoveAssetConfirmation,
)
from movix.core import Asset

from ._time_text import format_milliseconds_time
from ._ui_foundation import _UiDialog


class MediaAssetRemovalDialog(_UiDialog):
    """Show the reference impact and confirm one Asset removal.

    The dialog performs no Project mutation and owns no reference truth: it
    renders the app-issued ``MediaAssetRemovalCheck`` and returns an immutable
    confirmation. The unique Router re-evaluates the same check against the
    current Project before the single Project transaction runs.
    """

    def __init__(
        self,
        *,
        check: MediaAssetRemovalCheck,
        asset: Asset,
        parent=None,
    ) -> None:
        super().__init__(
            parent,
            title=self.tr("Remove from Project"),
            object_name="movix-media-removal-review",
            width=520,
            minimum_size=(520, 300),
            scroll=False,
        )
        if not isinstance(check, MediaAssetRemovalCheck):
            raise TypeError("check must be a MediaAssetRemovalCheck")
        if not isinstance(asset, Asset):
            raise TypeError("asset must be an Asset")
        if asset.id != check.asset_id:
            raise ValueError("removal check does not belong to the Asset")

        self._check = check
        self._asset = asset
        self._confirmation: MediaRemoveAssetConfirmation | None = None
        self._locate_requested = False

        self.setMinimumSize(520, 300)
        self.resize(680, 380)
        self._build_ui()

    @property
    def confirmation(self) -> MediaRemoveAssetConfirmation | None:
        return self._confirmation

    @property
    def locate_requested(self) -> bool:
        """True when the user asked to locate the referencing content."""

        return self._locate_requested

    @property
    def locate_clip_ids(self) -> tuple[str, ...]:
        return tuple(reference.clip_id for reference in self._check.references)

    def _build_ui(self) -> None:
        form = self.add_form()
        name = QLabel(self._check.asset_name, self.surface)
        self._configure_wrapped_label(name)
        form.addRow(self.tr("Asset"), name)
        path = QLabel(self._asset_path(), self.surface)
        self._configure_wrapped_label(path)
        path.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow(self.tr("File location"), path)
        form.addRow(self.tr("References"), self._build_reference_label())
        file_on_disk = QLabel(self.tr("Unchanged"), self.surface)
        file_on_disk.setObjectName("movix-media-removal-notice")
        self._configure_wrapped_label(file_on_disk)
        form.addRow(self.tr("File on disk"), file_on_disk)
        self.add_stretch()

        box = self.finish(
            self.tr("Remove from Project"),
            secondary_text=self.tr("Cancel"),
            primary_object_name="movix-media-removal-confirm",
            secondary_object_name="movix-media-removal-cancel",
            auto_accept=False,
        )
        self._locate = QPushButton(self.tr("Show in Timeline"), self.surface)
        self._locate.setObjectName("movix-media-removal-locate")
        self._locate.setEnabled(self._can_locate())
        self._locate.clicked.connect(self._locate_references)
        box.addButton(self._locate, QDialogButtonBox.ButtonRole.ActionRole)
        self._cancel = self.secondary_button
        self._confirm = self.primary_button
        assert self._confirm is not None and self._cancel is not None
        self._confirm.setDefault(True)
        self._confirm.setEnabled(self._check.accepted)
        self._confirm.clicked.connect(self._confirm_removal)
        box.rejected.connect(self.reject)

    @staticmethod
    def _configure_wrapped_label(label: QLabel) -> None:
        label.setWordWrap(True)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Maximum,
        )

    def _asset_path(self) -> str:
        target = self._asset.semantic_media_target
        return getattr(target, "normalized_absolute_path", str(target))

    def _build_reference_label(self) -> QLabel:
        label = QLabel(self._reference_text(), self)
        label.setObjectName("movix-media-removal-references")
        self._configure_wrapped_label(label)
        return label

    def _reference_text(self) -> str:
        if self._check.reason_codes == (
            MediaAssetRemovalReasonCode.ASSET_NOT_FOUND,
        ):
            return self.tr("This Asset is no longer part of the Project.")
        if self._check.accepted:
            return self.tr(
                "Not referenced by any Clip, Track, link, or Sequence."
            )
        lines = [
            self.tr(
                "Removal was refused: {count} Clip(s) still reference this "
                "Asset. Remove those Clips from the Timeline first."
            ).format(count=len(self._check.references))
        ]
        lines.extend(
            self.tr("{track} (clip {clip}) at {time}").format(
                track=reference.track_name or reference.track_id,
                clip=reference.clip_id,
                time=format_milliseconds_time(reference.timeline_start),
            )
            for reference in self._check.references
        )
        return "\n".join(lines)

    def _can_locate(self) -> bool:
        return bool(self._check.references)

    def _locate_references(self) -> None:
        if not self._can_locate():
            return
        self._locate_requested = True
        self.reject()

    def _confirm_removal(self) -> None:
        if not self._check.accepted:
            return
        self._confirmation = MediaRemoveAssetConfirmation(
            asset_id=self._check.asset_id,
            transaction_id=f"media-remove-{uuid4().hex}",
        )
        self.accept()


__all__: list[str] = []
