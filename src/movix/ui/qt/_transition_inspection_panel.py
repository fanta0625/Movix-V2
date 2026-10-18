"""Read-only transition geometry inspector in the Workspace settings dock."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGroupBox, QLabel, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

from movix.app import ProjectSession
from movix.app._transition_inspection import (
    _CutAlignment, _inspect_cross_dissolve,
)
from movix.app._transition_media_inspection import (
    _inspect_transition_media, _transition_media_request,
)
from movix.core import Project
from movix.media import (
    MediaObservationBatchDelivery, MediaObservationBatchSubscription,
    MediaObservationLifecycle,
    MediaObservationOwner, MediaObservationScope,
)


class _TransitionInspectionPanel(QGroupBox):
    """Project-bound estimates; never owns or commits Project content."""

    _media_delivery = Signal(object)

    def __init__(
        self, parent: QWidget | None = None, *,
        observation_owner: MediaObservationOwner | None = None,
        session: ProjectSession | None = None,
        identity: tuple[str, str, str, int] | None = None,
    ) -> None:
        super().__init__(parent)
        self._observation_owner = observation_owner
        self._session = session
        self._identity = identity
        self._subscription: MediaObservationBatchSubscription | None = None
        self._can_check_media = False
        self._media_delivery.connect(
            self._accept_media_delivery, Qt.ConnectionType.QueuedConnection,
        )
        self.setObjectName("transitionInspectionPanel")
        self.setTitle(self.tr("Transition handles"))
        self._project: Project | None = None
        self._signature: tuple[object, ...] | None = None
        self._selected: tuple[str, ...] = ()
        layout = QVBoxLayout(self)
        note = QLabel(self.tr(
            "Cross Dissolve estimate only. Uses declared source ranges, "
            "not verified media. No transition is added."
        ), self)
        note.setObjectName("transitionInspectionNotice")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.target = QLabel(self)
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.target.setWordWrap(True)
        self.target.setObjectName("transitionInspectionTarget")
        layout.addWidget(self.target)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.alignment = QComboBox(self)
        self.alignment.setObjectName("transitionInspectionAlignment")
        self.alignment.setAccessibleName(self.tr("Alignment"))
        for title, value in (
            (self.tr("Center at cut"), _CutAlignment.CENTER),
            (self.tr("Before cut"), _CutAlignment.BEFORE),
            (self.tr("After cut"), _CutAlignment.AFTER),
        ):
            self.alignment.addItem(title, value.value)
        self.duration = QSpinBox(self)
        self.duration.setObjectName("transitionInspectionDuration")
        self.duration.setAccessibleName(self.tr("Duration (frames)"))
        self.duration.setRange(1, 2_147_483_647)
        self.duration.setValue(25)
        self.duration.setKeyboardTracking(False)
        form.addRow(self.tr("Alignment"), self.alignment)
        form.addRow(self.tr("Duration (frames)"), self.duration)
        layout.addLayout(form)
        self.details = QLabel(self)
        self.details.setObjectName("transitionInspectionDetails")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        self.status = QLabel(self)
        self.status.setObjectName("transitionInspectionStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.check_media = QPushButton(self.tr("Check actual media"), self)
        self.check_media.setObjectName("transitionInspectionCheckMedia")
        self.check_media.clicked.connect(self._check_media)
        layout.addWidget(self.check_media)
        self.cancel_check = QPushButton(self.tr("Cancel check"), self)
        self.cancel_check.setObjectName("transitionInspectionCancelCheck")
        self.cancel_check.clicked.connect(self._cancel_media_check)
        layout.addWidget(self.cancel_check)
        self.media_status = QLabel(self)
        self.media_status.setObjectName("transitionInspectionMediaStatus")
        self.media_status.setWordWrap(True)
        layout.addWidget(self.media_status)
        self.alignment.currentIndexChanged.connect(self._refresh)
        self.duration.valueChanged.connect(self._refresh)
        self._refresh()

    def project(
        self, project: Project, revision: int, selected: tuple[str, ...],
    ) -> None:
        scope = self._current_scope()
        signature = (project.id, project.sequence.id, revision, selected, scope)
        if self._signature == signature:
            return
        self._signature = signature
        self._project = project
        self._selected = selected
        # A new target/revision invalidates the previous unsent numeric draft.
        self.duration.lineEdit().setText(str(self.duration.value()))
        self._refresh()

    def _refresh(self) -> None:
        self._can_check_media = False
        self._cancel_media_check()
        self.check_media.setEnabled(False)
        self.target.clear()
        self.details.clear()
        if self._project is None:
            self.status.setText(self.tr(
                "Select a video clip or two adjacent clips."
            ))
            return
        result = _inspect_cross_dissolve(
            self._project, self._selected, self.duration.value(),
            _CutAlignment(self.alignment.currentData()),
        )
        self._can_check_media = (
            self._observation_owner is not None and result.reason in (
                None, "insufficient_handles", "source_duration_unknown",
            )
        )
        self.check_media.setEnabled(self._can_check_media)
        if result.left_clip_id is not None:
            self.target.setText(f"{result.left_name} → {result.right_name}")
        if result.maximum_frames is not None:
            self.details.setText(self.tr(
                "Declared handles (frames): left %1, right %2\n"
                "Required handles (frames): left %3, right %4\n"
                "Declared duration limit: %5 frames"
            ).replace("%1", str(result.left_handle_frames))
                .replace("%2", str(result.right_handle_frames))
                .replace("%3", str(result.left_required_frames))
                .replace("%4", str(result.right_required_frames))
                .replace("%5", str(result.maximum_frames)))
        messages = {
            None: self.tr(
                "Fits declared bounds; media verification is still required."
            ),
            "select_adjacent_clips": self.tr(
                "Select a clip with a touching next clip, or two adjacent "
                "clips on the same track."
            ),
            "video_boundary_required": self.tr(
                "Both clips must contain video at the cut."
            ),
            "frame_alignment_required": self.tr(
                "The cut and video boundaries must align to Sequence frames."
            ),
            "stream_confirmation_required": self.tr(
                "Confirm both source streams before estimating handles."
            ),
            "source_duration_unknown": self.tr(
                "Source duration is unknown; a duration limit cannot be proved."
            ),
            "source_bounds_invalid": self.tr(
                "A declared source range exceeds the stream duration."
            ),
            "insufficient_handles": self.tr(
                "Exceeds declared handles or visible video. Shorten the "
                "duration or trim the clips; no frames will be repeated."
            ),
        }
        self.status.setText(messages[result.reason])

    def _current_scope(self) -> MediaObservationScope | None:
        if self._session is None or self._identity is None:
            return None
        try:
            state = self._session.observe().state
            context = self._session._observe_source_context()
            return MediaObservationScope(
                *self._identity, state.project_id, state.project_revision,
                context.source_context_id, context.source_context_revision,
            )
        except (RuntimeError, TypeError, ValueError):
            return None

    def _cancel_media_check(self) -> None:
        subscription = self._subscription
        self._subscription = None
        if subscription is not None:
            self._observation_owner.mark_batch_stale(subscription)
        self.cancel_check.setEnabled(False)
        self.media_status.clear()
        self.check_media.setEnabled(self._can_check_media)

    def hideEvent(self, event: QHideEvent) -> None:
        self._cancel_media_check()
        super().hideEvent(event)

    def _check_media(self) -> None:
        self._cancel_media_check()
        scope = self._current_scope()
        if (
            scope is None or self._project is None
            or self._signature is None or self._signature[-1] != scope
        ):
            self.media_status.setText(self.tr(
                "The target changed. Select the cut again and retry."
            ))
            return
        try:
            request = _transition_media_request(
                self._project, self._selected, scope,
            )
            self._subscription = self._observation_owner.subscribe_batch(
                request, self._media_delivery.emit,
            )
        except (RuntimeError, TypeError, ValueError):
            self.media_status.setText(self.tr(
                "Media check could not start. Retry the check."
            ))
            return
        self.check_media.setEnabled(False)
        self.cancel_check.setEnabled(True)
        self.media_status.setText(self.tr("Checking actual media…"))

    def _accept_media_delivery(self, delivery: object) -> None:
        subscription = self._subscription
        if (
            subscription is None
            or not isinstance(delivery, MediaObservationBatchDelivery)
            or delivery.subscription_id != subscription.subscription_id
            or delivery.request != subscription.request
            or delivery.lifecycle not in (
                MediaObservationLifecycle.READY,
                MediaObservationLifecycle.FAILED,
            )
        ):
            return
        scope = self._current_scope()
        if scope != subscription.request.scope:
            self._cancel_media_check()
            self.media_status.setText(self.tr(
                "The target changed. Select the cut again and retry."
            ))
            return
        self._subscription = None
        self.cancel_check.setEnabled(False)
        self.check_media.setEnabled(True)
        result = _inspect_transition_media(
            self._project, self._selected, self.duration.value(),
            _CutAlignment(self.alignment.currentData()),
            scope=scope, delivery=delivery,
        )
        messages = {
            None: self.tr(
                "Current source facts fit. Transition rendering and exact "
                "handle samples are not yet verified."
            ),
            "insufficient_handles": self.tr(
                "Current source bounds are insufficient. Shorten the duration "
                "or trim the clips."
            ),
            "changed": self.tr("Media changed. Relink or replace it first."),
            "stream_facts_changed": self.tr(
                "Source stream facts changed. Reselect the stream first."
            ),
            "missing": self.tr("Media is missing. Relink it first."),
            "offline": self.tr("Media is offline. Restore access and retry."),
            "unsupported": self.tr("This media source is unsupported."),
            "unbound": self.tr("Reselect both source streams first."),
            "binding_mismatch": self.tr(
                "The source stream binding mismatches."
            ),
            "source_duration_unknown": self.tr(
                "Actual source duration is unknown; bounds cannot be proved."
            ),
            "source_bounds_invalid": self.tr(
                "The clip range exceeds the actual source duration."
            ),
        }
        text = messages.get(result.reason, self.tr(
            "Media verification failed. Retry with current media."
        ))
        if result.unverified:
            text += "\n" + self.tr(
                "Unverified: this asset has no saved media baseline."
            )
        if (
            result.inspection is not None
            and result.inspection.maximum_frames is not None
        ):
            text += "\n" + self.tr(
                "Current handles (frames): left %1, right %2; limit %3."
            ).replace("%1", str(result.inspection.left_handle_frames)).replace(
                "%2", str(result.inspection.right_handle_frames),
            ).replace("%3", str(result.inspection.maximum_frames))
        self.media_status.setText(text)
