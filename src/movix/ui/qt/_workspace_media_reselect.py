"""Qt review dialog for strict existing-Asset Stream Reselect."""

from __future__ import annotations

from uuid import uuid4

try:
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import (
        QCheckBox,
        QDialog,
        QFormLayout,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QSizePolicy,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QComboBox,
        QHeaderView,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use Stream Reselect."
        ) from error
    raise

from movix.app import (
    MediaStreamReselectCheck,
    MediaStreamReselectConfirmation,
    MediaStreamReselectReasonCode,
    MediaStreamSelection,
    ProjectSession,
    evaluate_media_stream_reselect_candidate,
)
from movix.core import (
    Asset,
    ContainerStreamBinding,
    PhysicalStreamSignature,
    Project,
    StreamKind,
)
from movix.core._project import Project
from movix.media import (
    AssetObservedMedia,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationBatchSubscription,
    MediaObservationOwner,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
)


class _ReselectSignals(QObject):
    delivery = Signal(object)


class MediaStreamReselectReviewDialog(QDialog):
    """Show fresh evidence and require explicit mapping plus confirmation."""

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
            raise ValueError("Stream Reselect dialog scope does not match Project")

        self._project = project
        self._asset = asset
        self._session = session
        self._scope = scope
        self._observation_owner = observation_owner
        self._signals = _ReselectSignals(self)
        self._signals.delivery.connect(
            self._accept_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._subscription: MediaObservationBatchSubscription | None = None
        self._delivery: MediaObservationBatchDelivery | None = None
        self._check: MediaStreamReselectCheck | None = None
        self._confirmation: MediaStreamReselectConfirmation | None = None
        self._pending_selections: tuple[MediaStreamSelection, ...] = ()
        self._pending_confirmed_ids: tuple[str, ...] = ()
        self._combos: dict[str, QComboBox] = {}
        self._confirmed_boxes: dict[str, QCheckBox] = {}
        self._shown_signatures: tuple[PhysicalStreamSignature, ...] = ()
        self._candidates_populated = False

        self.setObjectName("movix-media-stream-reselect-review")
        self.setModal(True)
        self.setWindowTitle(self.tr("Reselect Streams"))
        self.setMinimumSize(760, 500)
        self.resize(960, 660)
        self._build_ui()
        self._begin_check(confirm_after_check=False)

    @property
    def confirmation(self) -> MediaStreamReselectConfirmation | None:
        return self._confirmation

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        heading = QLabel(
            self.tr(
                "Choose the physical Stream for every Core Stream. "
                "The Project is unchanged until the second confirmation."
            ),
            self,
        )
        self._configure_wrapped_label(heading)
        layout.addWidget(heading)

        form = QFormLayout()
        current_location = QLabel(
            self._asset.semantic_media_target.normalized_absolute_path,
            self,
        )
        self._configure_wrapped_label(current_location)
        current_location.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow(self.tr("Asset location"), current_location)
        self._evidence_status = QLabel(
            self.tr("Checking current media for complete evidence…"),
            self,
        )
        self._configure_wrapped_label(self._evidence_status)
        form.addRow(self.tr("Evidence"), self._evidence_status)
        self._candidate_summary = QLabel(
            self.tr("No physical Stream evidence yet."),
            self,
        )
        self._configure_wrapped_label(self._candidate_summary)
        form.addRow(self.tr("Physical candidates"), self._candidate_summary)
        layout.addLayout(form)

        self._table = QTableWidget(len(self._asset.streams), 4, self)
        self._table.setObjectName("movix-media-stream-reselect-table")
        self._table.setHorizontalHeaderLabels(
            (
                self.tr("Core Stream"),
                self.tr("Current binding / confirmed"),
                self.tr("Physical Stream"),
                self.tr("Confirm use"),
            )
        )
        self._table.setSelectionMode(
            QTableWidget.SelectionMode.NoSelection
        )
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        header = self._table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        for row, stream in enumerate(self._asset.streams):
            self._table.setItem(
                row,
                0,
                QTableWidgetItem(_core_stream_text(self, stream)),
            )
            current = QTableWidgetItem(_current_binding_text(self, stream))
            current.setToolTip(current.text())
            self._table.setItem(row, 1, current)
            combo = QComboBox(self._table)
            combo.setObjectName(f"movix-media-stream-choice-{stream.id}")
            combo.setToolTip(
                self.tr(
                    "Current bindings are shown only when fresh evidence matches."
                )
            )
            combo.setAccessibleName(
                self.tr("Physical Stream for {stream}").format(stream=stream.id)
            )
            combo.addItem(self.tr("Choose a physical Stream…"), None)
            combo.currentIndexChanged.connect(self._selection_changed)
            self._combos[stream.id] = combo
            self._table.setCellWidget(row, 2, combo)
            confirmed = QCheckBox(self.tr("Use"), self._table)
            confirmed.setObjectName(
                f"movix-media-stream-confirm-{stream.id}"
            )
            confirmed.setChecked(stream.id in self._asset.confirmed_stream_ids)
            confirmed.setAccessibleName(
                self.tr("Confirm use of Core Stream {stream}").format(
                    stream=stream.id
                )
            )
            confirmed.stateChanged.connect(self._selection_changed)
            self._confirmed_boxes[stream.id] = confirmed
            self._table.setCellWidget(row, 3, confirmed)
        layout.addWidget(self._table, 1)

        self._compatibility = QLabel(
            self.tr(
                "Choose one physical Stream for each Core Stream and confirm "
                "the intended set."
            ),
            self,
        )
        self._configure_wrapped_label(self._compatibility)
        layout.addWidget(self._compatibility)
        self._impact = QLabel(self.tr("No Project change was made."), self)
        self._configure_wrapped_label(self._impact)
        layout.addWidget(self._impact)

        buttons = QHBoxLayout()
        self._review = QPushButton(self.tr("Review Selection"), self)
        self._review.setObjectName("movix-media-stream-reselect-review")
        self._review.setEnabled(False)
        self._review.clicked.connect(self._review_selection)
        buttons.addWidget(self._review)
        buttons.addStretch(1)
        cancel = QPushButton(self.tr("Cancel"), self)
        cancel.setObjectName("movix-media-stream-reselect-cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self._confirm = QPushButton(
            self.tr("Confirm Stream Reselect"),
            self,
        )
        self._confirm.setObjectName("movix-media-stream-reselect-confirm")
        self._confirm.setDefault(True)
        self._confirm.setEnabled(False)
        self._confirm.clicked.connect(self._confirm_selection)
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

    def _begin_check(self, *, confirm_after_check: bool) -> None:
        self._cancel_active_check()
        self._check = None
        self._confirmation = None
        self._delivery = None
        self._review.setEnabled(False)
        self._confirm.setEnabled(False)
        self._evidence_status.setText(
            self.tr("Checking current media for complete evidence…")
        )
        self._compatibility.setText(
            self.tr(
                "Choose one physical Stream for each Core Stream and confirm "
                "the intended set."
            )
        )
        self._impact.setText(self.tr("No Project change was made."))
        request = MediaObservationRequest(
            asset_id=self._asset.id,
            target=self._asset.semantic_media_target,
            location=MediaLocationObservation(
                self._asset.semantic_media_target.normalized_absolute_path,
                MediaUriKind.ABSOLUTE_LOCAL,
                self._asset.semantic_media_target.resolved_location_key,
            ),
            scope=self._scope,
        )
        self._confirm_after_check = confirm_after_check
        try:
            self._subscription = self._observation_owner.subscribe_batch(
                MediaObservationBatchRequest((request,)),
                self._signals.delivery.emit,
            )
        except (RuntimeError, TypeError, ValueError):
            self._evidence_status.setText(
                self.tr("The complete media check could not be started.")
            )
            self._compatibility.setText(
                self.tr("No Project change was made. Return safely or retry.")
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
        if not self._current_scope_matches():
            self._show_stale()
            return
        self._delivery = delivery
        observation = delivery.members[0].result if delivery.members else None
        if isinstance(observation, AssetObservedMedia):
            self._populate_candidates(observation.revision_signature)
            self._evidence_status.setText(
                self.tr(
                    "Fresh complete evidence is ready for explicit review "
                    "({count} physical Stream candidate(s))."
                ).format(
                    count=len(observation.revision_signature.physical_streams)
                )
            )
            self._review.setEnabled(True)
        else:
            self._evidence_status.setText(
                self.tr("The current media could not provide complete evidence.")
            )
            self._candidate_summary.setText(
                self.tr("No physical Stream candidates are available.")
            )
            self._review.setEnabled(True)
        self._review_selection()
        if self._confirm_after_check and self._check is not None:
            if self._check.accepted:
                self._confirmation = MediaStreamReselectConfirmation(
                    check=self._check,
                    transaction_id=f"media-stream-reselect-{uuid4().hex}",
                )
                self.accept()

    def _populate_candidates(self, baseline) -> None:
        signatures = baseline.physical_streams
        summary = "; ".join(
            _physical_stream_text(self, signature) for signature in signatures
        )
        self._candidate_summary.setText(summary)
        for stream in self._asset.streams:
            combo = self._combos[stream.id]
            previous = combo.currentData()
            if self._candidates_populated:
                previous_signature = next(
                    (
                        signature for signature in self._shown_signatures
                        if signature.container_stream_index == previous
                    ),
                    None,
                )
                selected_index = previous
                identity = (
                    (previous_signature.kind, previous_signature.format_stream_id)
                    if previous_signature is not None
                    else None
                )
            else:
                binding = stream.binding
                selected_index = (
                    binding.container_stream_index
                    if isinstance(binding, ContainerStreamBinding) else None
                )
                identity = (
                    (binding.kind, binding.format_stream_id)
                    if isinstance(binding, ContainerStreamBinding) else None
                )
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(self.tr("Choose a physical Stream…"), None)
            for signature in signatures:
                combo.addItem(
                    _physical_stream_text(self, signature),
                    signature.container_stream_index,
                )
            matching = next(
                (
                    signature for signature in signatures
                    if signature.container_stream_index == selected_index
                    and (signature.kind, signature.format_stream_id) == identity
                ),
                None,
            )
            combo.setCurrentIndex(
                combo.findData(matching.container_stream_index)
                if matching is not None else 0
            )
            combo.blockSignals(False)
        self._shown_signatures = signatures
        self._candidates_populated = True

    def _selection_changed(self, *_args) -> None:
        """Invalidate the first review whenever explicit intent changes."""

        self._check = None
        self._confirm.setEnabled(False)

    def _review_selection(self) -> None:
        delivery = self._delivery
        if delivery is None:
            return
        selections = []
        confirmed = []
        for stream in self._asset.streams:
            index = self._combos[stream.id].currentData()
            if isinstance(index, int) and not isinstance(index, bool):
                selections.append(MediaStreamSelection(stream.id, index))
            if self._confirmed_boxes[stream.id].isChecked():
                confirmed.append(stream.id)
        self._pending_selections = tuple(selections)
        self._pending_confirmed_ids = tuple(confirmed)
        try:
            current = self._session.observe()
            context = self._session._observe_source_context()
        except (RuntimeError, ValueError):
            self._show_stale()
            return
        if not self._current_scope_values_match(current, context):
            self._show_stale()
            return
        try:
            check = evaluate_media_stream_reselect_candidate(
                current.project,
                asset_id=self._asset.id,
                stream_selections=self._pending_selections,
                confirmed_stream_ids=self._pending_confirmed_ids,
                delivery=delivery,
                expected_scope=self._scope,
            )
        except (TypeError, ValueError):
            self._check = None
            self._compatibility.setText(
                self.tr("The selection could not be checked and was discarded.")
            )
            self._impact.setText(self.tr("No Project change was made."))
            self._confirm.setEnabled(False)
            return
        self._check = check
        if check.accepted:
            self._compatibility.setText(self._accepted_text(check))
            self._impact.setText(self._impact_text(check))
            self._confirm.setEnabled(not self._confirm_after_check)
            return
        self._compatibility.setText(self._rejected_text(check))
        self._impact.setText(
            self.tr("No Project change was made. Correct the selection or cancel.")
        )
        self._confirm.setEnabled(False)

    def _confirm_selection(self) -> None:
        if self._check is None or not self._check.accepted:
            return
        self._begin_check(confirm_after_check=True)

    def _current_scope_matches(self) -> bool:
        try:
            current = self._session.observe()
            context = self._session._observe_source_context()
        except (RuntimeError, ValueError):
            return False
        return self._current_scope_values_match(current, context)

    def _current_scope_values_match(self, current, context) -> bool:
        return (
            current.state.session_id == self._scope.session_id
            and current.state.project_id == self._scope.project_id
            and current.state.project_revision == self._scope.project_revision
            and context.session_id == self._scope.session_id
            and context.source_context_id == self._scope.source_context_id
            and context.source_context_revision
            == self._scope.source_context_revision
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
        self._delivery = None
        self._check = None
        self._confirm_after_check = False
        self._review.setEnabled(False)
        self._confirm.setEnabled(False)
        self._evidence_status.setText(
            self.tr("The Project changed while the Streams were checked.")
        )
        self._compatibility.setText(
            self.tr("The review was discarded safely; close and retry.")
        )
        self._impact.setText(self.tr("No Project change was made."))

    def reject(self) -> None:
        self._cancel_active_check()
        super().reject()

    def closeEvent(self, event) -> None:
        self._cancel_active_check()
        super().closeEvent(event)

    def _accepted_text(self, check: MediaStreamReselectCheck) -> str:
        if check.no_op:
            return self.tr(
                "The explicit selection matches the current Project. "
                "The second confirmation will make no Project change."
            )
        return self.tr(
            "The explicit Stream selection is legal for all current references. "
            "Review the impact before confirming again."
        )

    def _impact_text(self, check: MediaStreamReselectCheck) -> str:
        streams = ", ".join(check.affected_stream_ids)
        clips = ", ".join(check.affected_clip_ids) or self.tr("none")
        mapping = ", ".join(
            f"{selection.core_stream_id}->#{selection.container_stream_index}"
            for selection in check.stream_selections
        )
        return self.tr(
            "New bindings: {mapping}; Streams: {streams}; Clips: {clips}; "
            "Preview and Export will be refreshed after commit."
        ).format(mapping=mapping, streams=streams, clips=clips)

    def _rejected_text(self, check: MediaStreamReselectCheck) -> str:
        labels = tuple(
            _reason_text(self, reason) for reason in check.reason_codes
        )
        return self.tr("Selection rejected: {reasons}").format(
            reasons="; ".join(labels)
        )


def _core_stream_text(dialog: QDialog, stream) -> str:
    kind = (
        dialog.tr("Video")
        if stream.kind is StreamKind.VIDEO
        else dialog.tr("Audio")
    )
    return f"{stream.id} ({kind})"


def _current_binding_text(dialog: QDialog, stream) -> str:
    binding = stream.binding
    confirmed = (
        dialog.tr("confirmed")
        if stream.id in dialog._asset.confirmed_stream_ids
        else dialog.tr("not confirmed")
    )
    if not isinstance(binding, ContainerStreamBinding):
        return dialog.tr("unbound; {confirmed}").format(confirmed=confirmed)
    format_id = (
        dialog.tr("none")
        if binding.format_stream_id is None
        else str(binding.format_stream_id)
    )
    return dialog.tr(
        "global #{index}; format ID {format_id}; {confirmed}"
    ).format(
        index=binding.container_stream_index,
        format_id=format_id,
        confirmed=confirmed,
    )


def _physical_stream_text(dialog: QDialog, signature) -> str:
    kind = (
        dialog.tr("Video")
        if signature.kind is StreamKind.VIDEO
        else dialog.tr("Audio")
    )
    format_id = (
        dialog.tr("none")
        if signature.format_stream_id is None
        else str(signature.format_stream_id)
    )
    return dialog.tr(
        "global #{index} | {kind} | format ID {format_id}"
    ).format(
        index=signature.container_stream_index,
        kind=kind,
        format_id=format_id,
    )


def _reason_text(
    dialog: QDialog,
    reason: MediaStreamReselectReasonCode,
) -> str:
    labels = {
        MediaStreamReselectReasonCode.EVIDENCE_NOT_READY: dialog.tr(
            "complete evidence was not ready"
        ),
        MediaStreamReselectReasonCode.EVIDENCE_SCOPE_STALE: dialog.tr(
            "the review belongs to an older tab or Project revision"
        ),
        MediaStreamReselectReasonCode.CANDIDATE_TARGET_MISMATCH: dialog.tr(
            "the Asset location did not match its evidence"
        ),
        MediaStreamReselectReasonCode.CANDIDATE_OBSERVATION_FAILED: dialog.tr(
            "the current media could not be fully observed"
        ),
        MediaStreamReselectReasonCode.ASSET_NOT_FOUND: dialog.tr(
            "the selected Asset is no longer available"
        ),
        MediaStreamReselectReasonCode.STREAM_SELECTION_REQUIRED: dialog.tr(
            "choose every Core Stream and confirm at least one Stream"
        ),
        MediaStreamReselectReasonCode.STREAM_SELECTION_UNKNOWN: dialog.tr(
            "the selection did not cover the current Core Stream set"
        ),
        MediaStreamReselectReasonCode.STREAM_SELECTION_DUPLICATE: dialog.tr(
            "one physical Stream was selected more than once"
        ),
        MediaStreamReselectReasonCode.STREAM_SET_MISMATCH: dialog.tr(
            "the physical Stream set cannot preserve all Core Stream identities"
        ),
        MediaStreamReselectReasonCode.STREAM_KIND_MISMATCH: dialog.tr(
            "a selected physical Stream has the wrong kind"
        ),
        MediaStreamReselectReasonCode.BASELINE_CHANGED: dialog.tr(
            "the current media changed; use Replace Media"
        ),
        MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH: dialog.tr(
            "an existing Clip source range is not legal"
        ),
        MediaStreamReselectReasonCode.CONFIRMED_STREAM_REFERENCED: dialog.tr(
            "a referenced Stream cannot be removed from the confirmed set"
        ),
        MediaStreamReselectReasonCode.AV_LINK_MISMATCH: dialog.tr(
            "an existing A/V link no longer maps to one presentation range"
        ),
    }
    return labels[reason]


__all__ = ["MediaStreamReselectReviewDialog"]
