"""Timeline transition editor in the Workspace settings dock.

The panel owns only per-tab draft widgets and an asynchronous fresh-admission
subscription. It never writes Project state: an admitted commit is emitted as a
pure request and dispatched through the Workspace command router and the unique
ProjectSession transaction/history owner.
"""

from dataclasses import dataclass
from uuid import uuid4

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from movix.app import ProjectSession
from movix.app._transition_admission import (
    TransitionHandleDelivery,
    TransitionHandleLifecycle,
    TransitionHandleOwner,
    TransitionHandleRequest,
    TransitionHandleSubscription,
    TransitionMediaRevision,
)
from movix.app._transition_inspection import (
    _inspect_transition,
    _selected_cut,
    _selected_fade_clip,
)
from movix.app._transition_media_inspection import (
    _inspect_transition_media, _transition_media_request,
)
from movix.app.clip_copy_admission import transition_media_revisions
from movix.core import (
    Project, Time, Transition, TransitionAlignment, TransitionColor,
    TransitionKind, transition_required_handles,
)
from movix.ui.viewmodel.timeline import _format_decimal_seconds_label
from movix.media import (
    AssetObservedMedia,
    MediaObservationBatchDelivery, MediaObservationBatchSubscription,
    MediaObservationLifecycle,
    MediaObservationOwner, MediaObservationScope,
)


@dataclass(frozen=True, slots=True)
class _TransitionCommitRequest:
    """One admitted UI action for the Workspace command owner."""

    action: str
    expected: object
    transition: Transition | None = None
    transition_id: str | None = None
    admission: object | None = None


@dataclass(frozen=True, slots=True)
class _PendingAdmission:
    action: str
    transition: Transition
    expected: object


#: Duration a library drop applies when the target cut has no transition yet.
#: The Timeline drop preview reads this same value, so a previewed candidate and
#: the committed transition always agree on their span.
DROP_DEFAULT_DURATION_FRAMES: int = 25


class _TransitionInspectionPanel(QGroupBox):
    """Project-bound transition editor; never owns or commits Project content."""

    _media_delivery = Signal(object)
    _handle_delivery = Signal(object)
    commit_requested = Signal(object)

    def __init__(
        self, parent: QWidget | None = None, *,
        observation_owner: MediaObservationOwner | None = None,
        handle_owner: TransitionHandleOwner | None = None,
        session: ProjectSession | None = None,
        identity: tuple[str, str, str, int] | None = None,
    ) -> None:
        super().__init__(parent)
        self._observation_owner = observation_owner
        self._handle_owner = handle_owner
        self._session = session
        self._identity = identity
        self._subscription: MediaObservationBatchSubscription | None = None
        self._handle_subscription: TransitionHandleSubscription | None = None
        self._pending: _PendingAdmission | None = None
        self._pending_handle: (
            tuple[_PendingAdmission, TransitionHandleRequest] | None
        ) = None
        self._can_check_media = False
        self._commit_allowed = False
        self._delete_allowed = False
        self._media_delivery.connect(
            self._accept_media_delivery, Qt.ConnectionType.QueuedConnection,
        )
        self._handle_delivery.connect(
            self._accept_handle_delivery, Qt.ConnectionType.QueuedConnection,
        )
        self.setObjectName("transitionInspectionPanel")
        self._project: Project | None = None
        self._signature: tuple[object, ...] | None = None
        self._loaded_signature: tuple[object, ...] | None = None
        self._selected: tuple[str, ...] = ()
        self._existing: Transition | None = None
        self._loading = False
        self._refresh_token: tuple[object, ...] | None = None
        layout = QVBoxLayout(self)
        self.target = QLabel(self)
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.target.setWordWrap(True)
        self.target.setObjectName("transitionInspectionTarget")
        layout.addWidget(self.target)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.kind = QComboBox(self)
        self.kind.setObjectName("transitionInspectionKind")
        self.kind.setAccessibleName(self.tr("Transition type"))
        for title, value in (
            (self.tr("Cross Dissolve"), TransitionKind.CROSS_DISSOLVE.value),
            (self.tr("Fade From Color"), TransitionKind.FADE_FROM_COLOR.value),
            (self.tr("Fade To Color"), TransitionKind.FADE_TO_COLOR.value),
        ):
            self.kind.addItem(title, value)
        self.alignment = QComboBox(self)
        self.alignment.setObjectName("transitionInspectionAlignment")
        self.alignment.setAccessibleName(self.tr("Alignment"))
        for title, value in (
            (self.tr("Center at cut"), TransitionAlignment.CENTER.value),
            (self.tr("Before cut"), TransitionAlignment.BEFORE_CUT.value),
            (self.tr("After cut"), TransitionAlignment.AFTER_CUT.value),
        ):
            self.alignment.addItem(title, value)
        self.duration = QSpinBox(self)
        self.duration.setObjectName("transitionInspectionDuration")
        self.duration.setAccessibleName(self.tr("Duration (frames)"))
        self.duration.setRange(1, 2_147_483_647)
        self.duration.setValue(25)
        self.duration.setKeyboardTracking(False)
        # The coarse slider owns the row's width; the exact frame box stays the
        # narrowest box that still shows a real frame count.
        self.duration.setMaximumWidth(88)
        # The slider is the coarse entry for the same exact frame value the spin
        # box commits: it is bounded by the duration the accepted handles can
        # really cover, so dragging can never propose an impossible seam. The
        # exact frame editor keeps its own range and its own rejection text.
        self.duration_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.duration_slider.setObjectName("transitionInspectionDurationSlider")
        self.duration_slider.setAccessibleName(self.tr("Length"))
        self.duration_slider.setRange(1, 1)
        self.duration_slider.setSingleStep(1)
        self.duration_slider.setPageStep(1)
        self.duration_seconds = QLabel(self)
        self.duration_seconds.setObjectName("transitionInspectionDurationSeconds")
        self.duration_seconds.setMinimumWidth(72)
        duration_row = QWidget(self)
        duration_layout = QHBoxLayout(duration_row)
        duration_layout.setContentsMargins(0, 0, 0, 0)
        duration_layout.setSpacing(6)
        # One value, one row: the coarse slider, the exact frame box and the
        # seconds readout all show the same duration.
        duration_layout.addWidget(self.duration_slider, 1)
        duration_layout.addWidget(self.duration)
        duration_layout.addWidget(self.duration_seconds)
        self._legal_maximum_frames: int | None = None
        color_row = QWidget(self)
        color_layout = QHBoxLayout(color_row)
        color_layout.setContentsMargins(0, 0, 0, 0)
        color_layout.setSpacing(4)
        self.color = QLineEdit("#000000", color_row)
        self.color.setObjectName("transitionInspectionColor")
        self.color.setAccessibleName(self.tr("Fade color (hex RGB)"))
        self.color.setMaxLength(7)
        self.swatch = QLabel(color_row)
        self.swatch.setObjectName("transitionInspectionColorSwatch")
        self.swatch.setFixedSize(24, 18)
        color_layout.addWidget(self.color, 1)
        color_layout.addWidget(self.swatch)
        form.addRow(self.tr("Type"), self.kind)
        form.addRow(self.tr("Alignment"), self.alignment)
        form.addRow(self.tr("Length"), duration_row)
        form.addRow(self.tr("Fade color"), color_row)
        layout.addLayout(form)
        self.details = QLabel(self)
        self.details.setObjectName("transitionInspectionDetails")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        self.status = QLabel(self)
        self.status.setObjectName("transitionInspectionStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QGridLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(4)
        self._button_grid = buttons
        self._button_columns = 0
        self.apply_button = QPushButton(self.tr("Add transition"), self)
        self.apply_button.setProperty("movixAction", "primary")
        self.apply_button.setObjectName("transitionInspectionApply")
        self.delete_button = QPushButton(self.tr("Delete transition"), self)
        self.delete_button.setObjectName("transitionInspectionDelete")
        # Media verification is an action on the same target, so it shares the
        # action area instead of adding two full-width rows; the grid stacks
        # them when the dock is narrow.
        self.check_media = QPushButton(self.tr("Check actual media"), self)
        self.check_media.setObjectName("transitionInspectionCheckMedia")
        self.cancel_check = QPushButton(self.tr("Cancel check"), self)
        self.cancel_check.setObjectName("transitionInspectionCancelCheck")
        self._action_buttons = (
            self.apply_button,
            self.delete_button,
            self.check_media,
            self.cancel_check,
        )
        # The dock can be as narrow as 360 logical pixels and still has to
        # show every entry, so the actions keep one full-width column: a shared
        # row would clip the labels at the narrowest width.
        self._layout_action_buttons(1)
        layout.addLayout(buttons)
        self.media_status = QLabel(self)
        self.media_status.setObjectName("transitionInspectionMediaStatus")
        self.media_status.setWordWrap(True)
        layout.addWidget(self.media_status)

        self.kind.currentIndexChanged.connect(self._target_changed)
        self.alignment.currentIndexChanged.connect(self._refresh)
        self.duration.valueChanged.connect(self._refresh)
        self.duration.valueChanged.connect(self._sync_duration_slider)
        self.duration_slider.valueChanged.connect(self._slider_changed)
        self.color.textChanged.connect(self._color_changed)
        self.apply_button.clicked.connect(self._apply)
        self.delete_button.clicked.connect(self._delete)
        self.check_media.clicked.connect(self._check_media)
        self.cancel_check.clicked.connect(self._cancel_media_check)
        self._color_changed(self.color.text())
        self._refresh()

    # -- per-tab projection -------------------------------------------------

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
        self.media_status.clear()
        if self._loaded_signature != (
            project.id, revision, selected, self.kind.currentData()
        ):
            self._loaded_signature = (
                project.id, revision, selected, self.kind.currentData()
            )
            self._load_existing()
            # A new target/revision invalidates the previous unsent draft.
            self.duration.lineEdit().setText(str(self.duration.value()))
        self._refresh()

    def _kind(self) -> TransitionKind:
        return TransitionKind(self.kind.currentData())

    def _draft_offset(self) -> int:
        existing = self._existing
        if (existing is None or not existing.is_two_clip
                or existing.alignment is not self._alignment()):
            return 0
        _, pre = transition_required_handles(existing)
        frames = self.duration.value()
        base = (frames if self._alignment() is TransitionAlignment.BEFORE_CUT
                else 0 if self._alignment() is TransitionAlignment.AFTER_CUT
                else frames // 2)
        return base - min(pre, frames)

    def _alignment(self) -> TransitionAlignment:
        return TransitionAlignment(self.alignment.currentData())

    def _load_existing(self) -> None:
        self._existing = None
        if self._project is None:
            return
        transition = self._existing_transition()
        if transition is None:
            return
        self._existing = transition
        self._loading = True
        try:
            self.duration.setValue(transition.duration_frames)
            if transition.is_two_clip:
                for index in range(self.alignment.count()):
                    if self.alignment.itemData(index) == transition.alignment.value:
                        self.alignment.setCurrentIndex(index)
                        break
            if transition.color is not None:
                self.color.setText(
                    f"#{transition.color.red:02x}"
                    f"{transition.color.green:02x}"
                    f"{transition.color.blue:02x}"
                )
        finally:
            self._loading = False

    def _existing_transition(self) -> Transition | None:
        return self._existing_for(
            self._project, self._kind(), self._selected
        )

    def _existing_for(
        self,
        project: Project | None,
        kind: TransitionKind,
        selected: tuple[str, ...],
    ) -> Transition | None:
        """Return the transition already bound to one exact target."""

        if project is None:
            return None
        try:
            if kind is TransitionKind.CROSS_DISSOLVE:
                pair = _selected_cut(project, selected)
                if pair is None:
                    return None
                track = project.timeline.find_track_for_clip(pair[0].id)
                return project.timeline.find_transition_for_cut(
                    track_id=track.id,
                    left_clip_id=pair[0].id,
                    right_clip_id=pair[1].id,
                )
            clip = _selected_fade_clip(project, selected)
            if clip is None:
                return None
            return project.timeline.find_transition_for_fade(
                clip_id=clip.id,
                fade_from_start=(kind is TransitionKind.FADE_FROM_COLOR),
            )
        except Exception:
            return None

    def drop_draft(
        self,
        project: Project,
        kind: TransitionKind,
        selected: tuple[str, ...],
    ) -> tuple[int, TransitionAlignment]:
        """Return the exact duration/alignment a library drop would commit.

        A target that already carries a transition of the same kind keeps its
        persisted duration and alignment (the drop becomes an update); a fresh
        target uses the documented drop default. The Timeline candidate preview
        and ``apply_drop`` both read this, so they cannot disagree.
        """

        existing = self._existing_for(project, kind, selected)
        if existing is not None:
            return existing.duration_frames, existing.alignment
        return DROP_DEFAULT_DURATION_FRAMES, TransitionAlignment.CENTER

    def _layout_action_buttons(self, columns: int) -> None:
        """Lay the action entries out in ``columns`` even columns."""

        if columns == self._button_columns:
            return
        self._button_columns = columns
        while self._button_grid.count():
            self._button_grid.takeAt(0)
        for column in range(4):
            self._button_grid.setColumnStretch(column, int(column < columns))
        for index, button in enumerate(self._action_buttons):
            self._button_grid.addWidget(
                button, index // columns, index % columns
            )

    def _target_changed(self) -> None:
        self._loaded_signature = None
        self.media_status.clear()
        if self._project is not None:
            self._loaded_signature = (
                self._project.id,
                self._signature[2] if self._signature is not None else 0,
                self._selected,
                self.kind.currentData(),
            )
            self._load_existing()
        self._refresh()

    def _color_changed(self, text: str) -> None:
        color = _parse_color(text)
        self.swatch.setStyleSheet(
            "background: #000000;" if color is None
            else f"background: rgb({color.red},{color.green},{color.blue});"
        )
        self._refresh()

    # -- duration entry ----------------------------------------------------

    def _slider_changed(self, value: int) -> None:
        """Publish one coarse duration candidate through the exact editor."""

        if self._loading or value == self.duration.value():
            return
        self.duration.setValue(value)

    def _sync_duration_slider(self, value: int) -> None:
        """Keep the coarse entry on the exact value the spin box holds."""

        maximum = self._legal_maximum_frames
        self.duration_slider.blockSignals(True)
        try:
            if maximum is not None and maximum >= 1:
                self.duration_slider.setRange(1, maximum)
                self.duration_slider.setValue(min(value, maximum))
            else:
                self.duration_slider.setRange(1, max(1, value))
                self.duration_slider.setValue(max(1, value))
        finally:
            self.duration_slider.blockSignals(False)
        self._refresh_duration_text()

    def _apply_duration_scope(self, maximum: int | None) -> None:
        """Adopt the duration the accepted handles can really cover."""

        self._legal_maximum_frames = maximum
        self.duration_slider.setEnabled(maximum is not None and maximum >= 1)
        self._sync_duration_slider(self.duration.value())

    def _refresh_duration_text(self) -> None:
        """Show the same exact seconds text the Timeline seam block shows."""

        if self._project is None:
            self.duration_seconds.clear()
            return
        rate = self._project.sequence.program_settings.edit_rate
        text = _format_decimal_seconds_label(
            Time.frames(self.duration.value(), rate)
        )
        maximum = self._legal_maximum_frames
        if maximum is None:
            self.duration_seconds.setText(text)
            self.duration_seconds.setToolTip("")
            return
        limit = _format_decimal_seconds_label(Time.frames(maximum, rate))
        self.duration_seconds.setText(text)
        self.duration_seconds.setToolTip(
            self.tr("Longest possible: %1").replace("%1", limit)
        )

    # -- projection / estimate ---------------------------------------------

    def _refresh(self) -> None:
        if self._loading:
            return
        token = (
            None if self._project is None else self._project.id,
            self._selected,
            self.duration.value(),
            self.kind.currentData(),
            self.alignment.currentData(),
            None if self._signature is None else self._signature[2],
        )
        if token != self._refresh_token:
            self._refresh_token = token
            self.media_status.clear()
        self._can_check_media = False
        self._cancel_media_check(clear_message=False)
        self.check_media.setEnabled(False)
        self.apply_button.setEnabled(False)
        self.delete_button.setEnabled(False)
        self.target.clear()
        self.details.clear()
        if self._project is None:
            self.status.setText(self.tr(
                "Select a video clip or two adjacent clips."
            ))
            self._apply_duration_scope(None)
            return
        kind = self._kind()
        fade = kind is not TransitionKind.CROSS_DISSOLVE
        self.alignment.setEnabled(not fade)
        self.color.setEnabled(fade)
        self.swatch.setEnabled(fade)
        result = _inspect_transition(
            self._project, self._selected, self.duration.value(),
            self._alignment(), kind, offset_frames=self._draft_offset(),
        )
        existing = self._existing_transition()
        self._existing = existing
        # The candidate range and the coarse slider are the same number the
        # frame estimate just proved, so the visible value, the legal range and
        # the committed duration can never disagree.
        self._apply_duration_scope(result.maximum_frames)
        if result.left_clip_id is not None:
            if result.right_name:
                self.target.setText(
                    f"{result.left_name} \u2192 {result.right_name}"
                )
            else:
                self.target.setText(result.left_name)
        if result.maximum_frames is not None:
            if fade:
                self.details.setText(self.tr(
                    "Visible frames: %1\nTransition frames: %2\n"
                    "Declared duration limit: %3 frames"
                ).replace("%1", str(result.maximum_frames))
                    .replace("%2", str(self.duration.value()))
                    .replace("%3", str(result.maximum_frames)))
            else:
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
            "select_video_clip": self.tr("Select one video clip."),
            "video_boundary_required": self.tr(
                "Both clips must contain video at the bound edge."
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
            "transition_exceeds_clip": self.tr(
                "The fade must stay inside the Clip."
            ),
        }
        self.status.setText(messages[result.reason])
        valid = result.reason is None and self._project is not None
        target_locked = self._target_track_locked()
        if target_locked:
            valid = False
            self.status.setText(self.tr("The target Track is locked."))
        self._can_check_media = (
            self._observation_owner is not None
            and result.reason in (
                None, "insufficient_handles", "source_duration_unknown",
                "transition_exceeds_clip",
            )
        )
        self.check_media.setEnabled(self._can_check_media)
        can_commit = (
            valid and self._session is not None
            and self._observation_owner is not None
            and self._handle_owner is not None
        )
        self._commit_allowed = can_commit
        self._delete_allowed = (
            existing is not None and self._session is not None
            and not target_locked
        )
        self.apply_button.setEnabled(can_commit)
        self.apply_button.setText(
            self.tr("Update transition") if existing is not None
            else self.tr("Add transition")
        )
        self.delete_button.setEnabled(self._delete_allowed)

    def _target_track_locked(self) -> bool:
        project = self._project
        if project is None:
            return False
        try:
            if self._kind() is TransitionKind.CROSS_DISSOLVE:
                pair = _selected_cut(project, self._selected)
                if pair is None:
                    return False
                return project.timeline.find_track_for_clip(pair[0].id).locked
            clip = _selected_fade_clip(project, self._selected)
            if clip is None:
                return False
            return project.timeline.find_track_for_clip(clip.id).locked
        except Exception:
            return False

    # -- admission / commit -------------------------------------------------

    def _build_transition(self) -> Transition | str:
        project = self._project
        if project is None:
            return "target_project_closed"
        kind = self._kind()
        transition_id = (
            self._existing.id if self._existing is not None
            else f"transition-{uuid4().hex}"
        )
        if kind is TransitionKind.CROSS_DISSOLVE:
            pair = _selected_cut(project, self._selected)
            if pair is None:
                return "select_adjacent_clips"
            try:
                track = project.timeline.find_track_for_clip(pair[0].id)
            except Exception:
                return "select_adjacent_clips"
            return Transition(
                transition_id,
                kind,
                track.id,
                pair[0].id,
                self.duration.value(),
                self._alignment(),
                right_clip_id=pair[1].id,
                offset_frames=self._draft_offset(),
            )
        clip = _selected_fade_clip(project, self._selected)
        if clip is None:
            return "select_video_clip"
        try:
            track = project.timeline.find_track_for_clip(clip.id)
        except Exception:
            return "select_video_clip"
        color = _parse_color(self.color.text())
        if color is None:
            return "invalid_fade_color"
        return Transition(
            transition_id,
            kind,
            track.id,
            clip.id,
            self.duration.value(),
            TransitionAlignment.CENTER,
            color=color,
        )

    def _expected_version(self) -> object | None:
        if self._session is None:
            return None
        try:
            return self._session.observe().editing.version
        except (RuntimeError, ValueError):
            return None

    def submit_timeline_transition(self, transition: Transition) -> None:
        """Admit one accepted-target overlay gesture through fresh media facts."""
        expected = self._expected_version()
        if (expected is None or self._existing is None
                or transition.id != self._existing.id):
            return
        if transition == self._existing:
            return
        self._begin_admission("update", transition, expected)

    def apply_drop(self) -> None:
        """Commit the dropped-on cut through the same fresh admission path."""
        if self._existing is None:
            # A new placement must not inherit another cut's unsent draft.
            self.duration.setValue(DROP_DEFAULT_DURATION_FRAMES)
            self.alignment.setCurrentIndex(
                self.alignment.findData(TransitionAlignment.CENTER.value)
            )
            self.color.setText("#000000")
        self._apply()

    def _apply(self) -> None:
        candidate = self._build_transition()
        if isinstance(candidate, str):
            self.media_status.setText(self._message(candidate))
            return
        expected = self._expected_version()
        if expected is None:
            self.media_status.setText(self.tr(
                "The project changed. Retry the transition."
            ))
            return
        action = "update" if self._existing is not None else "add"
        self._begin_admission(action, candidate, expected)

    def _delete(self) -> None:
        transition = self._existing
        expected = self._expected_version()
        if transition is None or expected is None:
            return
        self.commit_requested.emit(
            _TransitionCommitRequest(
                action="delete",
                expected=expected,
                transition_id=transition.id,
            )
        )

    def _begin_admission(
        self,
        action: str,
        transition: Transition,
        expected: object,
    ) -> None:
        self._cancel_media_check()
        self.media_status.clear()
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
                kind=transition.kind,
            )
            self._pending = _PendingAdmission(action, transition, expected)
            self._subscription = self._observation_owner.subscribe_batch(
                request, self._media_delivery.emit,
            )
        except (RuntimeError, TypeError, ValueError):
            self._pending = None
            self.media_status.setText(self.tr(
                "Media check could not start. Retry the check."
            ))
            return
        self.apply_button.setEnabled(False)
        self.check_media.setEnabled(False)
        self.cancel_check.setEnabled(True)
        self.media_status.setText(
            self.tr("Checking actual media…")
            if action == "diagnostic"
            else self.tr(
                "Verifying current media and exact handle frames…"
            )
        )

    def _check_media(self) -> None:
        transition = self._transition_or_none()
        expected = self._expected_version()
        if transition is None or expected is None:
            self.media_status.setText(self.tr(
                "The target changed. Select the cut again and retry."
            ))
            return
        self._begin_admission("diagnostic", transition, expected)

    def _transition_or_none(self) -> Transition | None:
        candidate = self._build_transition()
        return None if isinstance(candidate, str) else candidate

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

    def _cancel_media_check(self, *, clear_message: bool = True) -> None:
        subscription = self._subscription
        handle_subscription = self._handle_subscription
        self._subscription = None
        self._handle_subscription = None
        self._pending = None
        self._pending_handle = None
        if subscription is not None:
            self._observation_owner.mark_batch_stale(subscription)
        if handle_subscription is not None:
            self._handle_owner.mark_stale(handle_subscription)
        if clear_message:
            self.media_status.clear()
        self.cancel_check.setEnabled(False)
        self.check_media.setEnabled(self._can_check_media)
        self.apply_button.setEnabled(self._commit_allowed)
        self.delete_button.setEnabled(self._delete_allowed)

    def hideEvent(self, event: QHideEvent) -> None:
        self._cancel_media_check()
        super().hideEvent(event)

    def _accept_media_delivery(self, delivery: object) -> None:
        subscription = self._subscription
        pending = self._pending
        if (
            subscription is None
            or pending is None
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
        self._pending = None
        self.cancel_check.setEnabled(False)
        result = _inspect_transition_media(
            self._project, self._selected, pending.transition.duration_frames,
            _alignment_for(pending.transition),
            scope=scope, delivery=delivery, kind=pending.transition.kind,
            offset_frames=pending.transition.offset_frames,
        )
        if result.reason is not None:
            self.media_status.setText(self._message(result.reason))
            self._refresh()
            return
        if pending.action == "diagnostic":
            text = self.tr(
                "Current source facts fit. Transition rendering and exact "
                "handle samples are not yet verified."
            )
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
                ).replace(
                    "%1", str(result.inspection.left_handle_frames)
                ).replace(
                    "%2", str(result.inspection.right_handle_frames)
                ).replace(
                    "%3", str(result.inspection.maximum_frames)
                )
            self.media_status.setText(text)
            self._refresh()
            return
        if self._handle_owner is None or self._project is None:
            self.media_status.setText(self.tr(
                "Handle verification is unavailable. Retry the check."
            ))
            self._refresh()
            return
        media = transition_media_revisions(delivery)
        if media is None:
            self.media_status.setText(self.tr(
                "Current media evidence is incomplete. Retry the check."
            ))
            self._refresh()
            return
        try:
            request = TransitionHandleRequest(
                scope,
                pending.expected,
                pending.transition,
                self._project,
                media,
            )
            self._pending_handle = (pending, request)
            self._handle_subscription = self._handle_owner.submit(
                request, self._handle_delivery.emit,
            )
        except (RuntimeError, TypeError, ValueError):
            self._pending_handle = None
            self._handle_subscription = None
            self.media_status.setText(self.tr(
                "Handle verification could not start. Retry the check."
            ))
            self._refresh()
            return
        self.apply_button.setEnabled(False)
        self.cancel_check.setEnabled(True)
        self.media_status.setText(self.tr(
            "Verifying exact handle frames…"
        ))

    def _accept_handle_delivery(self, delivery: object) -> None:
        subscription = self._handle_subscription
        pending = self._pending_handle
        if (
            subscription is None
            or pending is None
            or not isinstance(delivery, TransitionHandleDelivery)
            or delivery.subscription_id != subscription.subscription_id
            or delivery.request != subscription.request
        ):
            return
        admission, request = pending
        self._handle_subscription = None
        self._pending_handle = None
        self.cancel_check.setEnabled(False)
        if delivery.lifecycle is not TransitionHandleLifecycle.READY:
            self.media_status.setText(
                self._message(delivery.failure.value)
                if delivery.failure is not None
                else self.tr("Handle verification was cancelled.")
            )
            self._refresh()
            return
        if not self._request_still_current(request, admission):
            self.media_status.setText(self.tr(
                "The target changed. Select the cut again and retry."
            ))
            self._refresh()
            return
        text = self.tr(
            "Current media and exact handle frames verified. Committing one "
            "history transaction."
        )
        self.media_status.setText(text)
        self.commit_requested.emit(
            _TransitionCommitRequest(
                action=admission.action,
                expected=request.expected,
                transition=request.transition,
                admission=request.identity,
            )
        )
        self._refresh()

    def _request_still_current(
        self,
        request: TransitionHandleRequest,
        admission: _PendingAdmission,
    ) -> bool:
        if self._project is None:
            return False
        if self._current_scope() != request.scope:
            return False
        if self._expected_version() != request.expected:
            return False
        project = self._project
        try:
            current = project.timeline.get_transition(
                request.transition.id
            )
        except Exception:
            current = None
        if current is not None:
            if admission.action != "update":
                return False
            return (
                current.id == request.transition.id
                and current.kind is request.transition.kind
                and current.track_id == request.transition.track_id
                and current.left_clip_id == request.transition.left_clip_id
                and current.right_clip_id == request.transition.right_clip_id
            )
        if admission.action != "add":
            return False
        transition = request.transition
        if transition.is_two_clip:
            pair = _selected_cut(project, self._selected)
            if pair is None:
                return False
            try:
                track = project.timeline.find_track_for_clip(pair[0].id)
            except Exception:
                return False
            existing = project.timeline.find_transition_for_cut(
                track_id=track.id,
                left_clip_id=pair[0].id,
                right_clip_id=pair[1].id,
            )
            return (
                existing is None
                and pair[0].id == transition.left_clip_id
                and pair[1].id == transition.right_clip_id
                and track.id == transition.track_id
            )
        clip = _selected_fade_clip(project, self._selected)
        if clip is None or clip.id != transition.left_clip_id:
            return False
        try:
            track = project.timeline.find_track_for_clip(clip.id)
        except Exception:
            return False
        existing = project.timeline.find_transition_for_fade(
            clip_id=clip.id,
            fade_from_start=(
                transition.kind is TransitionKind.FADE_FROM_COLOR
            ),
        )
        return existing is None and track.id == transition.track_id

    def _message(self, reason: str | None) -> str:
        messages = {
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
            "media_validation_pending": self.tr(
                "Media verification is still running; retry when it finishes."
            ),
            "media_validation_failed": self.tr(
                "Media verification failed; retry or relink it first."
            ),
            "source_bounds_invalid": self.tr(
                "The clip range exceeds the actual source duration."
            ),
            "insufficient_handles": self.tr(
                "Current source bounds are insufficient. Shorten the duration "
                "or trim the clips."
            ),
            "transition_exceeds_clip": self.tr(
                "The fade must stay inside the Clip."
            ),
            "invalid_fade_color": self.tr(
                "Enter an opaque fade color as #RRGGBB."
            ),
            "select_adjacent_clips": self.tr(
                "Select two adjacent clips on the same track."
            ),
            "select_video_clip": self.tr("Select one video clip."),
            "transition_decode_failed": self.tr(
                "The required handle frame could not be decoded."
            ),
            "transition_decode_unavailable": self.tr(
                "The source could not be opened for handle verification."
            ),
            "transition_handle_out_of_range": self.tr(
                "The required handle is outside the source duration."
            ),
            "transition_binding_missing": self.tr(
                "The source stream has no confirmed binding."
            ),
            "media_file_missing": self.tr(
                "The media file is missing. Relink or replace it first."
            ),
            "media_offline": self.tr(
                "Media is offline. Restore access and retry."
            ),
            "media_revision_changed": self.tr(
                "The media changed during handle verification. Retry with "
                "current media."
            ),
            "transition_worker_failed": self.tr(
                "Handle verification failed. Retry with current media."
            ),
            "cancelled": self.tr("Handle verification was cancelled."),
            "stale": self.tr("Handle verification was cancelled."),
            "closed": self.tr("Handle verification was cancelled."),
        }
        return messages.get(reason, self.tr(
            "Transition verification failed. Retry with current media."
        ))



def _alignment_for(transition: Transition) -> object:
    from movix.app._transition_inspection import _CutAlignment

    if transition.alignment is TransitionAlignment.BEFORE_CUT:
        return _CutAlignment.BEFORE
    if transition.alignment is TransitionAlignment.AFTER_CUT:
        return _CutAlignment.AFTER
    return _CutAlignment.CENTER


def _parse_color(text: str) -> TransitionColor | None:
    raw = text.strip().lower().removeprefix("#")
    if len(raw) != 6 or any(
        character not in "0123456789abcdef" for character in raw
    ):
        return None
    try:
        red = int(raw[0:2], 16)
        green = int(raw[2:4], 16)
        blue = int(raw[4:6], 16)
    except ValueError:
        return None
    return TransitionColor(red, green, blue)
