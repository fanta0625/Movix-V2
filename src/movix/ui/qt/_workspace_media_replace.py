"""Qt review dialog for the strict Media Replace command."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

try:
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import (
        QDialog,
        QFileDialog,
        QFormLayout,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QSizePolicy,
        QVBoxLayout,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use Media Replace."
        ) from error
    raise

from movix.app import (
    MediaReplaceCheck,
    MediaReplaceConfirmation,
    MediaReplaceReasonCode,
    ProjectSession,
    evaluate_media_replace_candidate,
)
from movix.core import (
    Asset,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Project,
)
from movix.core._project import Project
from movix.media import (
    MediaBaselineUnverified,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationBatchSubscription,
    MediaObservationOwner,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
)


class _ReplaceSignals(QObject):
    delivery = Signal(object)


class MediaReplaceReviewDialog(QDialog):
    """Choose, inspect, and explicitly confirm one strict Replace candidate."""

    def __init__(
        self,
        *,
        project: Project,
        asset: Asset,
        session: ProjectSession,
        scope: MediaObservationScope,
        observation_owner: MediaObservationOwner,
        parent=None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if not isinstance(asset, Asset):
            raise TypeError("asset must be an Asset")
        if not isinstance(session, ProjectSession):
            raise TypeError("session must be a ProjectSession")
        if not isinstance(scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        if not isinstance(observation_owner, MediaObservationOwner):
            raise TypeError(
                "observation_owner must be a MediaObservationOwner"
            )
        if project.id != scope.project_id or asset.id not in {
            value.id for value in project.assets
        }:
            raise ValueError("Replace dialog scope does not match the Project")

        self._project = project
        self._asset = asset
        self._session = session
        self._scope = scope
        self._observation_owner = observation_owner
        self._signals = _ReplaceSignals(self)
        self._signals.delivery.connect(
            self._accept_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._subscription: MediaObservationBatchSubscription | None = None
        self._candidate_target: LocalSemanticMediaTarget | None = None
        self._check: MediaReplaceCheck | None = None
        self._confirmation: MediaReplaceConfirmation | None = None
        self._confirm_after_check = False

        self.setObjectName("movix-media-replace-review")
        self.setModal(True)
        self.setWindowTitle(self.tr("Replace Media"))
        self.setMinimumSize(600, 380)
        self.resize(760, 500)
        self._build_ui()

    @property
    def confirmation(self) -> MediaReplaceConfirmation | None:
        return self._confirmation

    @property
    def candidate_target(self) -> LocalSemanticMediaTarget | None:
        return self._candidate_target

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self._heading = QLabel(
            self.tr(
                "This is a content replacement for the selected Asset. "
                "The Project is unchanged until the second confirmation."
            ),
            self,
        )
        self._configure_wrapped_label(self._heading)
        layout.addWidget(self._heading)

        form = QFormLayout()
        self._old_location = QLabel(
            self._asset.semantic_media_target.normalized_absolute_path,
            self,
        )
        self._configure_wrapped_label(self._old_location)
        self._old_location.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow(self.tr("Original content"), self._old_location)
        self._candidate_location = QLabel(
            self.tr("No candidate selected"),
            self,
        )
        self._configure_wrapped_label(self._candidate_location)
        self._candidate_location.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow(self.tr("Replacement candidate"), self._candidate_location)
        self._compatibility = QLabel(
            self.tr("Select a candidate to begin the strict check."),
            self,
        )
        self._configure_wrapped_label(self._compatibility)
        form.addRow(self.tr("Compatibility"), self._compatibility)
        self._impact = QLabel(self.tr("No candidate evidence yet."), self)
        self._configure_wrapped_label(self._impact)
        form.addRow(self.tr("Replacement impact"), self._impact)
        layout.addLayout(form)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        self._choose = QPushButton(self.tr("Choose Candidate…"), self)
        self._choose.setObjectName("movix-media-replace-choose")
        self._choose.clicked.connect(self._choose_candidate)
        buttons.addWidget(self._choose)
        buttons.addStretch(1)
        self._cancel = QPushButton(self.tr("Cancel"), self)
        self._cancel.setObjectName("movix-media-replace-cancel")
        self._cancel.clicked.connect(self.reject)
        buttons.addWidget(self._cancel)
        self._confirm = QPushButton(self.tr("Confirm Replace"), self)
        self._confirm.setObjectName("movix-media-replace-confirm")
        self._confirm.setDefault(True)
        self._confirm.setEnabled(False)
        self._confirm.clicked.connect(self._confirm_candidate)
        buttons.addWidget(self._confirm)
        layout.addLayout(buttons)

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

    def _choose_candidate(self) -> None:
        value, _ = QFileDialog.getOpenFileName(
            self,
            self.tr("Choose Replacement Candidate"),
            "",
            self.tr(
                "Media Files (*.mp4 *.mov *.mkv *.avi *.wav *.mp3 *.flac);;"
                "All Files (*)"
            ),
        )
        if not value:
            return
        path = Path(value).resolve()
        self._candidate_target = _local_target(path)
        self._candidate_location.setText(
            self._candidate_target.normalized_absolute_path
        )
        self._begin_check(confirm_after_check=False)

    def _confirm_candidate(self) -> None:
        if self._check is None or not self._check.accepted:
            return
        self._begin_check(confirm_after_check=True)

    def _begin_check(self, *, confirm_after_check: bool) -> None:
        target = self._candidate_target
        if target is None:
            return
        self._cancel_active_check()
        self._confirm_after_check = confirm_after_check
        self._check = None
        self._confirmation = None
        self._confirm.setEnabled(False)
        self._choose.setEnabled(True)
        self._compatibility.setText(self.tr("Checking candidate…"))
        self._impact.setText(self.tr("Waiting for complete media evidence…"))
        request = MediaObservationRequest(
            asset_id=self._asset.id,
            target=target,
            location=MediaLocationObservation(
                target.normalized_absolute_path,
                MediaUriKind.ABSOLUTE_LOCAL,
                target.resolved_location_key,
            ),
            scope=self._scope,
        )
        try:
            self._subscription = self._observation_owner.subscribe_batch(
                MediaObservationBatchRequest((request,)),
                self._signals.delivery.emit,
            )
        except (RuntimeError, TypeError, ValueError):
            self._choose.setEnabled(True)
            self._compatibility.setText(
                self.tr("The candidate check could not be started.")
            )
            self._impact.setText(
                self.tr("Choose another candidate or return safely.")
            )

    def _accept_delivery(self, delivery: object) -> None:
        subscription = self._subscription
        if subscription is None or not isinstance(
            delivery,
            MediaObservationBatchDelivery,
        ):
            return
        if delivery.subscription_id != subscription.subscription_id:
            return
        self._subscription = None
        self._choose.setEnabled(True)
        target = self._candidate_target
        if target is None:
            return
        try:
            current = self._session.observe()
            context = self._session._observe_source_context()
        except (RuntimeError, ValueError):
            self._show_stale()
            return
        if (
            current.state.session_id != self._scope.session_id
            or current.state.project_id != self._scope.project_id
            or current.state.project_revision != self._scope.project_revision
            or context.source_context_id != self._scope.source_context_id
            or context.source_context_revision != self._scope.source_context_revision
        ):
            self._show_stale()
            return
        try:
            check = evaluate_media_replace_candidate(
                current.project,
                asset_id=self._asset.id,
                candidate_target=target,
                delivery=delivery,
                expected_scope=self._scope,
            )
        except (TypeError, ValueError):
            self._check = None
            self._compatibility.setText(
                self.tr("The candidate evidence was invalid and was discarded.")
            )
            self._impact.setText(
                self.tr("Choose another candidate or return safely.")
            )
            return
        self._check = check
        if check.accepted:
            self._compatibility.setText(self._accepted_text(check))
            self._impact.setText(self._impact_text(check))
            if self._confirm_after_check:
                self._confirmation = MediaReplaceConfirmation(
                    check=check,
                    transaction_id=f"media-replace-{uuid4().hex}",
                )
                self.accept()
                return
            self._confirm.setEnabled(True)
            return
        self._compatibility.setText(self._rejected_text(check))
        self._impact.setText(
            self.tr(
                "No Project change was made. Choose another candidate or "
                "return safely."
            )
        )

    def _cancel_active_check(self) -> None:
        subscription = self._subscription
        self._subscription = None
        if subscription is not None:
            try:
                self._observation_owner.mark_batch_stale(subscription)
            except (RuntimeError, ValueError):
                return

    def _show_stale(self) -> None:
        self._cancel_active_check()
        self._check = None
        self._confirm_after_check = False
        self._choose.setEnabled(True)
        self._confirm.setEnabled(False)
        self._compatibility.setText(
            self.tr("The Project changed while this candidate was checked.")
        )
        self._impact.setText(
            self.tr("The review was discarded safely; choose the candidate again.")
        )

    def reject(self) -> None:
        self._cancel_active_check()
        super().reject()

    def closeEvent(self, event) -> None:
        self._cancel_active_check()
        super().closeEvent(event)

    def _accepted_text(self, check: MediaReplaceCheck) -> str:
        if check.no_op:
            return self.tr(
                "The candidate is identical to the current content. "
                "Confirmation will make no Project change."
            )
        if isinstance(check.comparison, MediaBaselineUnverified):
            return self.tr(
                "Compatible replacement. Fresh evidence will establish the "
                "Asset baseline."
            )
        return self.tr(
            "Compatible content replacement. Review the affected references "
            "before confirming."
        )

    def _impact_text(self, check: MediaReplaceCheck) -> str:
        streams = ", ".join(check.affected_stream_ids)
        clips = ", ".join(check.affected_clip_ids)
        if not clips:
            clips = self.tr("none")
        return self.tr(
            "Streams: {streams}; Clips: {clips}; Preview and Export will be "
            "refreshed after commit."
        ).format(streams=streams, clips=clips)

    def _rejected_text(self, check: MediaReplaceCheck) -> str:
        labels = tuple(
            _reason_text(self, reason) for reason in check.reason_codes
        )
        return self.tr("Candidate rejected: {reasons}").format(
            reasons="; ".join(labels)
        )


def _local_target(path: Path) -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS if path.drive else MediaPathFlavor.POSIX,
        str(path).replace("\\", "/"),
    )


def _reason_text(dialog: QDialog, reason: MediaReplaceReasonCode) -> str:
    labels = {
        MediaReplaceReasonCode.EVIDENCE_NOT_READY: dialog.tr(
            "complete evidence was not ready"
        ),
        MediaReplaceReasonCode.EVIDENCE_SCOPE_STALE: dialog.tr(
            "the review belongs to an older tab or Project revision"
        ),
        MediaReplaceReasonCode.CANDIDATE_TARGET_MISMATCH: dialog.tr(
            "the candidate location did not match its evidence"
        ),
        MediaReplaceReasonCode.CANDIDATE_OBSERVATION_FAILED: dialog.tr(
            "the candidate could not be fully observed"
        ),
        MediaReplaceReasonCode.ASSET_NOT_FOUND: dialog.tr(
            "the selected Asset is no longer available"
        ),
        MediaReplaceReasonCode.STREAM_BINDING_MISSING: dialog.tr(
            "a required stream binding is missing"
        ),
        MediaReplaceReasonCode.STREAM_SET_MISMATCH: dialog.tr(
            "the candidate physical stream set does not match"
        ),
        MediaReplaceReasonCode.STREAM_INDEX_MISMATCH: dialog.tr(
            "global stream indexes do not match"
        ),
        MediaReplaceReasonCode.STREAM_KIND_MISMATCH: dialog.tr(
            "stream kinds do not match"
        ),
        MediaReplaceReasonCode.STREAM_FORMAT_ID_MISMATCH: dialog.tr(
            "a required format stream ID does not match"
        ),
        MediaReplaceReasonCode.CLIP_RANGE_MISMATCH: dialog.tr(
            "an existing Clip source range is not legal for the candidate"
        ),
        MediaReplaceReasonCode.AV_LINK_MISMATCH: dialog.tr(
            "an existing A/V link no longer maps to one presentation range"
        ),
    }
    return labels[reason]
