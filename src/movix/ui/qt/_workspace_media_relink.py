"""Qt review dialog for the strict Media Relink command."""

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
            "movix.ui.qt requires PySide6 to use Media Relink."
        ) from error
    raise

from movix.app import (
    MediaRelinkCheck,
    MediaRelinkConfirmation,
    MediaRelinkReasonCode,
    ProjectSession,
    evaluate_media_relink_candidate,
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


class _RelinkSignals(QObject):
    delivery = Signal(object)


class MediaRelinkReviewDialog(QDialog):
    """Choose, inspect, and explicitly confirm one strict Relink candidate."""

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
            raise ValueError("Relink dialog scope does not match the Project")

        self._project = project
        self._asset = asset
        self._session = session
        self._scope = scope
        self._observation_owner = observation_owner
        self._signals = _RelinkSignals(self)
        self._signals.delivery.connect(
            self._accept_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._subscription: MediaObservationBatchSubscription | None = None
        self._candidate_target: LocalSemanticMediaTarget | None = None
        self._check: MediaRelinkCheck | None = None
        self._confirmation: MediaRelinkConfirmation | None = None
        self._confirm_after_check = False
        self._replace_requested = False

        self.setObjectName("movix-media-relink-review")
        self.setModal(True)
        self.setWindowTitle(self.tr("Relink Media"))
        self.setMinimumSize(560, 340)
        self.resize(720, 420)
        self._build_ui()

    @property
    def confirmation(self) -> MediaRelinkConfirmation | None:
        return self._confirmation

    @property
    def replace_requested(self) -> bool:
        return self._replace_requested

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self._heading = QLabel(
            self.tr(
                "Choose a local file to verify against the selected Asset. "
                "The Project is unchanged until confirmation."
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
        form.addRow(self.tr("Original location"), self._old_location)
        self._candidate_location = QLabel(self.tr("No candidate selected"), self)
        self._configure_wrapped_label(self._candidate_location)
        self._candidate_location.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow(self.tr("New location"), self._candidate_location)
        self._compatibility = QLabel(
            self.tr("Select a candidate to begin the strict check."),
            self,
        )
        self._configure_wrapped_label(self._compatibility)
        form.addRow(self.tr("Compatibility"), self._compatibility)
        self._references = QLabel(self.tr("No candidate evidence yet."), self)
        self._configure_wrapped_label(self._references)
        form.addRow(self.tr("Affected references"), self._references)
        layout.addLayout(form)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        self._choose = QPushButton(self.tr("Choose Candidate…"), self)
        self._choose.setObjectName("movix-media-relink-choose")
        self._choose.clicked.connect(self._choose_candidate)
        buttons.addWidget(self._choose)
        self._replace = QPushButton(self.tr("Replace Media…"), self)
        self._replace.setObjectName("movix-media-relink-replace")
        self._replace.setToolTip(
            self.tr("Open the explicit content replacement review")
        )
        self._replace.setVisible(False)
        self._replace.clicked.connect(self._request_replace)
        buttons.addWidget(self._replace)
        buttons.addStretch(1)
        self._cancel = QPushButton(self.tr("Cancel"), self)
        self._cancel.setObjectName("movix-media-relink-cancel")
        self._cancel.clicked.connect(self.reject)
        buttons.addWidget(self._cancel)
        self._confirm = QPushButton(self.tr("Confirm Relink"), self)
        self._confirm.setObjectName("movix-media-relink-confirm")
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
            self.tr("Choose Relink Candidate"),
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
        self._replace.setVisible(False)
        self._confirm.setEnabled(False)
        self._choose.setEnabled(True)
        self._compatibility.setText(self.tr("Checking candidate…"))
        self._references.setText(self.tr("Waiting for complete media evidence…"))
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
            self._references.setText(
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
            check = evaluate_media_relink_candidate(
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
            self._references.setText(
                self.tr("Choose another candidate or return safely.")
            )
            return
        self._check = check
        if check.accepted:
            self._replace.setVisible(False)
            self._compatibility.setText(self._accepted_text(check))
            self._references.setText(
                self.tr(
                    "{count} timeline reference(s) remain bound to this Asset."
                ).format(count=len(check.affected_clip_ids))
            )
            if self._confirm_after_check:
                self._confirmation = MediaRelinkConfirmation(
                    check=check,
                    transaction_id=f"media-relink-{uuid4().hex}",
                )
                self.accept()
                return
            self._confirm.setEnabled(True)
            return
        self._compatibility.setText(self._rejected_text(check))
        self._replace.setVisible(_can_offer_replace(check))
        self._references.setText(
            self.tr(
                "No Project change was made. Restore the original file, "
                "choose another candidate, use Replace Media, or return safely."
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
        self._replace.setVisible(False)
        self._confirm.setEnabled(False)
        self._compatibility.setText(
            self.tr("The Project changed while this candidate was checked.")
        )
        self._references.setText(
            self.tr("The review was discarded safely; choose the candidate again.")
        )

    def reject(self) -> None:
        self._cancel_active_check()
        super().reject()

    def closeEvent(self, event) -> None:
        self._cancel_active_check()
        super().closeEvent(event)

    def _accepted_text(self, check: MediaRelinkCheck) -> str:
        if check.no_op:
            return self.tr(
                "Compatible. The Asset already points to this location; "
                "confirmation will make no Project change."
            )
        if isinstance(check.comparison, MediaBaselineUnverified):
            return self.tr(
                "Compatible structure and references. The Asset remains unverified."
            )
        return self.tr("Compatible with the existing media baseline.")

    def _rejected_text(self, check: MediaRelinkCheck) -> str:
        labels = tuple(
            _reason_text(self, reason) for reason in check.reason_codes
        )
        return self.tr("Candidate rejected: {reasons}").format(
            reasons="; ".join(labels)
        )

    def _request_replace(self) -> None:
        self._cancel_active_check()
        self._replace_requested = True
        self.reject()


def _local_target(path: Path) -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS if path.drive else MediaPathFlavor.POSIX,
        str(path).replace("\\", "/"),
    )


def _reason_text(dialog: QDialog, reason: MediaRelinkReasonCode) -> str:
    labels = {
        MediaRelinkReasonCode.EVIDENCE_NOT_READY: dialog.tr(
            "complete evidence was not ready"
        ),
        MediaRelinkReasonCode.EVIDENCE_SCOPE_STALE: dialog.tr(
            "the review belongs to an older tab or Project revision"
        ),
        MediaRelinkReasonCode.CANDIDATE_TARGET_MISMATCH: dialog.tr(
            "the candidate location did not match its evidence"
        ),
        MediaRelinkReasonCode.CANDIDATE_OBSERVATION_FAILED: dialog.tr(
            "the candidate could not be fully observed"
        ),
        MediaRelinkReasonCode.ASSET_NOT_FOUND: dialog.tr(
            "the selected Asset is no longer available"
        ),
        MediaRelinkReasonCode.STREAM_BINDING_MISSING: dialog.tr(
            "a required stream binding is missing"
        ),
        MediaRelinkReasonCode.STREAM_INDEX_MISMATCH: dialog.tr(
            "global stream indexes do not match"
        ),
        MediaRelinkReasonCode.STREAM_KIND_MISMATCH: dialog.tr(
            "stream kinds do not match"
        ),
        MediaRelinkReasonCode.STREAM_FORMAT_ID_MISMATCH: dialog.tr(
            "a required format stream ID does not match"
        ),
        MediaRelinkReasonCode.STREAM_FACT_MISMATCH: dialog.tr(
            "timing, cadence, sample rate, or transform does not match"
        ),
        MediaRelinkReasonCode.CLIP_RANGE_MISMATCH: dialog.tr(
            "a referenced Clip range is not supported"
        ),
        MediaRelinkReasonCode.BASELINE_CONTENT_IDENTITY_CHANGED: dialog.tr(
            "content identity changed"
        ),
        MediaRelinkReasonCode.BASELINE_FILE_REVISION_CHANGED: dialog.tr(
            "file revision changed"
        ),
        MediaRelinkReasonCode.BASELINE_STREAM_SET_CHANGED: dialog.tr(
            "the physical stream set changed"
        ),
        MediaRelinkReasonCode.BASELINE_STREAM_FACT_CHANGED: dialog.tr(
            "physical stream facts changed"
        ),
        MediaRelinkReasonCode.LOCATION_DIFFERENCE_REQUIRED: dialog.tr(
            "the candidate did not provide a valid location change"
        ),
    }
    return labels.get(reason, dialog.tr("the candidate was not accepted"))


def _can_offer_replace(check: MediaRelinkCheck) -> bool:
    return any(
        reason
        in {
            MediaRelinkReasonCode.BASELINE_CONTENT_IDENTITY_CHANGED,
            MediaRelinkReasonCode.BASELINE_FILE_REVISION_CHANGED,
        }
        for reason in check.reason_codes
    )


__all__ = ["MediaRelinkReviewDialog"]
