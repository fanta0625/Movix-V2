"""Voiceover recording panel (``AUD-UC-002``).

Presentation only: this widget projects one tab's
``movix.app.voiceover.VoiceoverRecording`` state onto real controls and turns
user gestures into intents. It never writes Project state, never imports media
itself and never decides the target of an add: the Workspace runs the admission
and dispatches exactly one content transaction when the user confirms.

The device list, capture lifecycle and candidate files belong to the app owner;
the panel just calls it. Audition is injected so the panel does not own an audio
device (``movix.ui.qt.QtVoiceoverAudition`` is the production one).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from movix.app.voiceover import (
    VoiceoverCandidate,
    VoiceoverCommitRequest,
    VoiceoverObservation,
    VoiceoverOwner,
    VoiceoverPhase,
    VoiceoverRecorder,
    VoiceoverRecordingError,
)
from movix.core import Time, TrackKind

_NEW_TRACK_KEY = "__new_media_track__"
_REFRESH_INTERVAL_MS = 100


class _AuditionPort(Protocol):
    def start(self, audio_format: object, reader: object) -> None: ...

    def stop(self) -> None: ...


def _format_time(time: Time) -> str:
    """Format exact recording time as HH:MM:SS.mmm."""

    value = time.to_fraction()
    sign = "-" if value < 0 else ""
    value = abs(value)
    scaled = value * 1000
    milliseconds, remainder = divmod(scaled.numerator, scaled.denominator)
    if remainder * 2 >= scaled.denominator:
        milliseconds += 1
    hours, remainder_ms = divmod(milliseconds, 3_600_000)
    minutes, remainder_ms = divmod(remainder_ms, 60_000)
    seconds, milliseconds = divmod(remainder_ms, 1000)
    hour_prefix = f"{hours:02d}:" if hours else ""
    return f"{sign}{hour_prefix}{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


class _VoiceoverPanel(QGroupBox):
    """Record, audition, discard and confirm one voiceover candidate."""

    commit_requested = Signal(object)

    def __init__(
        self,
        recorder: VoiceoverRecorder,
        owner: VoiceoverOwner,
        *,
        playhead: Callable[[], Time],
        audition: _AuditionPort,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        if not isinstance(recorder, VoiceoverRecorder):
            raise TypeError("recorder must be a VoiceoverRecorder")
        if not isinstance(owner, VoiceoverOwner):
            raise TypeError("owner must be a VoiceoverOwner")
        self.setTitle(self.tr("Voiceover"))
        self.setObjectName("movix-voiceover-panel")
        self._recorder = recorder
        self._owner = owner
        self._playhead = playhead
        self._audition = audition
        self._audition_reader = None
        self._project = None
        self._project_revision = 0
        self._pending_commit = False
        self._last_target_key = _NEW_TRACK_KEY
        self._observation: VoiceoverObservation | None = None

        self.device = QComboBox(self)
        self.device.setObjectName("movix-voiceover-device")
        self.device.setAccessibleName(self.tr("Recording device"))
        self.refresh_devices_button = QPushButton(self.tr("Refresh"), self)
        self.refresh_devices_button.setObjectName("movix-voiceover-refresh")
        self.refresh_devices_button.setAccessibleName(
            self.tr("Refresh recording devices")
        )
        device_row = QWidget(self)
        device_layout = QHBoxLayout(device_row)
        device_layout.setContentsMargins(0, 0, 0, 0)
        device_layout.setSpacing(6)
        device_layout.addWidget(self.device, 1)
        device_layout.addWidget(self.refresh_devices_button)

        self.target = QComboBox(self)
        self.target.setObjectName("movix-voiceover-target")
        self.target.setAccessibleName(self.tr("Timeline audio target"))

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )
        form.addRow(self.tr("Device"), device_row)
        form.addRow(self.tr("Add to"), self.target)

        self.status = QLabel("", self)
        self.status.setObjectName("movix-voiceover-status")
        self.status.setWordWrap(True)
        self.elapsed = QLabel("", self)
        self.elapsed.setObjectName("movix-voiceover-elapsed")
        self.elapsed.setAccessibleName(self.tr("Recording duration"))

        self.start_button = QPushButton(self.tr("Start recording"), self)
        self.start_button.setObjectName("movix-voiceover-start")
        self.stop_button = QPushButton(self.tr("Stop"), self)
        self.stop_button.setObjectName("movix-voiceover-stop")
        transport = QHBoxLayout()
        transport.setContentsMargins(0, 0, 0, 0)
        transport.setSpacing(6)
        transport.addWidget(self.start_button)
        transport.addWidget(self.stop_button)

        self.audition_button = QPushButton(self.tr("Audition"), self)
        self.audition_button.setObjectName("movix-voiceover-audition")
        self.discard_button = QPushButton(self.tr("Discard"), self)
        self.discard_button.setObjectName("movix-voiceover-discard")
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(6)
        actions.addWidget(self.audition_button)
        actions.addWidget(self.discard_button)

        self.add_button = QPushButton(self.tr("Add to timeline"), self)
        self.add_button.setObjectName("movix-voiceover-add")
        self.add_button.setAccessibleName(
            self.tr("Add the recording to the timeline")
        )

        self.feedback = QLabel("", self)
        self.feedback.setObjectName("movix-voiceover-feedback")
        self.feedback.setWordWrap(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)
        root.addLayout(form)
        root.addWidget(self.status)
        root.addWidget(self.elapsed)
        root.addLayout(transport)
        root.addLayout(actions)
        root.addWidget(self.add_button)
        root.addWidget(self.feedback)

        self.start_button.clicked.connect(self._on_start)
        self.stop_button.clicked.connect(self._on_stop)
        self.audition_button.clicked.connect(self._on_audition)
        self.discard_button.clicked.connect(self._on_discard)
        self.add_button.clicked.connect(self._on_add)
        self.refresh_devices_button.clicked.connect(self.refresh_devices)
        self.target.currentIndexChanged.connect(self._on_target_changed)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(_REFRESH_INTERVAL_MS)
        self._refresh_timer.timeout.connect(self.refresh)

        self.refresh_devices()
        self.refresh()

    # -- projection -------------------------------------------------------

    @property
    def owner(self) -> VoiceoverOwner:
        return self._owner

    def observation(self) -> VoiceoverObservation:
        return self._recorder.observe(self._owner)

    def refresh_devices(self) -> None:
        """Repopulate the device list without touching the running capture."""

        current = self.device.currentData(Qt.ItemDataRole.UserRole)
        self.device.blockSignals(True)
        try:
            self.device.clear()
            for device in self._recorder.devices():
                self.device.addItem(device.name, device.key)
            if self.device.count() == 0:
                self.device.addItem(self.tr("No recording device"), None)
            elif current is not None:
                index = self.device.findData(current)
                if index >= 0:
                    self.device.setCurrentIndex(index)
        finally:
            self.device.blockSignals(False)
        self.start_button.setEnabled(
            self.observation().phase is not VoiceoverPhase.RECORDING
            and self.device.currentData(Qt.ItemDataRole.UserRole) is not None
        )

    def project(
        self, project: object, project_revision: int, playhead: Time,
    ) -> None:
        """Project the accepted Project's Media Tracks onto the target list."""

        if project is None:
            return
        self._project = project
        self._project_revision = int(project_revision)
        self._rebuild_targets(playhead)
        self._update_controls()

    def _rebuild_targets(self, playhead: Time) -> None:
        project = self._project
        if project is None:
            return
        previous = self._last_target_key
        self.target.blockSignals(True)
        try:
            self.target.clear()
            media_tracks = tuple(
                track
                for track in project.timeline.tracks
                if track.kind is TrackKind.MEDIA
            )
            for track in media_tracks:
                label = self.tr("{name} (locked)").format(name=track.name) if (
                    track.locked
                ) else track.name
                self.target.addItem(label, track.id)
            self.target.addItem(self.tr("New audio track"), _NEW_TRACK_KEY)
            index = self.target.findData(previous)
            if index < 0:
                index = self.target.findData(
                    self._default_target(media_tracks, playhead)
                )
            if index < 0:
                index = self.target.count() - 1
            self.target.setCurrentIndex(index)
        finally:
            self.target.blockSignals(False)
        self._last_target_key = self.target.currentData(
            Qt.ItemDataRole.UserRole
        )

    def _default_target(
        self, media_tracks: tuple[object, ...], playhead: Time,
    ) -> str:
        """Prefer a Media Track with nothing under the playhead.

        The user always sees and can change this explicit choice; the default
        only avoids proposing a target that the Core would reject as an overlap.
        """

        for track in media_tracks:
            if track.locked:
                continue
            covered = any(
                clip.timeline_range.contains(playhead)
                for clip in track.items
                if hasattr(clip, "timeline_range")
            )
            if not covered:
                return track.id
        return _NEW_TRACK_KEY

    def refresh(self) -> None:
        observation = self.observation()
        self._observation = observation
        self._project_status(observation)
        self._update_controls()

    def _project_status(self, observation: VoiceoverObservation) -> None:
        if observation.phase is VoiceoverPhase.RECORDING:
            self.status.setText(
                self.tr("Recording from {device}").format(
                    device=(
                        observation.device.name
                        if observation.device is not None
                        else ""
                    )
                )
            )
            self.elapsed.setText(
                self.tr("Recorded {duration}").format(
                    duration=_format_time(observation.elapsed)
                )
            )
            if not self._refresh_timer.isActive():
                self._refresh_timer.start()
            return
        if self._refresh_timer.isActive():
            self._refresh_timer.stop()
        candidate = observation.candidate
        if candidate is not None:
            text = self.tr("Ready to add: {duration} of audio").format(
                duration=_format_time(candidate.duration)
            )
            if observation.error_code is not None:
                # A truncated take stays usable, but the failure that ended it
                # must remain visible next to the recording it affected.
                text = f"{text} {self._error_text(observation.error_code)}"
            self.status.setText(text)
            self.elapsed.setText(candidate.file_name)
        elif observation.phase is VoiceoverPhase.FAILED:
            self.status.setText(
                self.tr("Recording failed: {reason}").format(
                    reason=self._error_text(observation.error_code)
                )
            )
            self.elapsed.setText("")
        else:
            self.status.setText(self.tr("No recording yet"))
            self.elapsed.setText("")

    def _update_controls(self) -> None:
        observation = self._observation or self.observation()
        recording = observation.phase is VoiceoverPhase.RECORDING
        has_candidate = observation.candidate is not None
        device_available = (
            self.device.currentData(Qt.ItemDataRole.UserRole) is not None
        )
        self.start_button.setEnabled(not recording and device_available)
        self.start_button.setText(
            self.tr("Record again")
            if has_candidate
            else self.tr("Start recording")
        )
        self.stop_button.setEnabled(recording)
        self.audition_button.setEnabled(
            has_candidate and not recording and not self._audition_playing()
        )
        self.discard_button.setEnabled(has_candidate or recording)
        self.add_button.setEnabled(
            has_candidate and not recording and not self._pending_commit
        )
        self.device.setEnabled(not recording)
        self.refresh_devices_button.setEnabled(not recording)
        self.target.setEnabled(not recording)
        if self._pending_commit:
            self.add_button.setText(self.tr("Adding…"))
        else:
            self.add_button.setText(self.tr("Add to timeline"))
        locked = self._target_is_locked()
        self.add_button.setToolTip(
            self.tr("The selected Track is locked") if locked else ""
        )

    def _target_is_locked(self) -> bool:
        project = self._project
        if project is None:
            return False
        track_id = self.target.currentData(Qt.ItemDataRole.UserRole)
        if track_id == _NEW_TRACK_KEY:
            return False
        track = next(
            (item for item in project.timeline.tracks if item.id == track_id),
            None,
        )
        return track is not None and bool(track.locked)

    # -- gestures ---------------------------------------------------------

    def _on_target_changed(self, _index: int) -> None:
        self._last_target_key = self.target.currentData(
            Qt.ItemDataRole.UserRole
        )
        self._update_controls()

    def _on_start(self) -> None:
        device_key = self.device.currentData(Qt.ItemDataRole.UserRole)
        if device_key is None:
            return
        self.stop_audition()
        self.feedback.setText("")
        try:
            self._recorder.begin(self._owner, str(device_key))
        except VoiceoverRecordingError as error:
            self.feedback.setText(self._error_text(error.code))
        self.refresh()

    def _on_stop(self) -> None:
        self.stop_audition()
        self.feedback.setText("")
        try:
            candidate = self._recorder.stop(self._owner)
        except VoiceoverRecordingError as error:
            self.feedback.setText(self._error_text(error.code))
            candidate = None
        if candidate is None and self.observation().error_code is not None:
            self.feedback.setText(
                self._error_text(self.observation().error_code)
            )
        self.refresh()

    def _on_discard(self) -> None:
        self.stop_audition()
        self._recorder.discard(self._owner)
        self._pending_commit = False
        self.feedback.setText("")
        self.refresh()

    def _on_audition(self) -> None:
        if self._audition_playing():
            self.stop_audition()
            self.refresh()
            return
        candidate = self.observation().candidate
        if candidate is None:
            return
        try:
            reader = self._recorder.open_audio(candidate)
        except VoiceoverRecordingError as error:
            self.feedback.setText(self._error_text(error.code))
            return
        self._audition_reader = reader
        self.feedback.setText("")
        self._audition.start(candidate.format, reader)
        self.audition_button.setText(self.tr("Stop audition"))
        self._update_controls()

    def stop_audition(self) -> None:
        reader = self._audition_reader
        self._audition_reader = None
        self._audition.stop()
        if reader is not None:
            reader.close()
        self.audition_button.setText(self.tr("Audition"))

    def on_audition_finished(self) -> None:
        """Audition reached the end of the candidate."""

        self.stop_audition()
        self._update_controls()

    def on_audition_failed(self, code: str, _message: str) -> None:
        self.stop_audition()
        self.feedback.setText(self._error_text(code))
        self._update_controls()

    def _audition_playing(self) -> bool:
        return bool(getattr(self._audition, "playing", False))

    def _on_add(self) -> None:
        observation = self.observation()
        candidate = observation.candidate
        if candidate is None or self._pending_commit:
            return
        self.stop_audition()
        request = self._commit_request(candidate)
        if request is None:
            return
        self.feedback.setText("")
        self._pending_commit = True
        self._update_controls()
        self.commit_requested.emit(request)

    def _commit_request(
        self, candidate: VoiceoverCandidate,
    ) -> VoiceoverCommitRequest | None:
        if self._project is None:
            self.feedback.setText(
                self.tr("Open a project before adding audio.")
            )
            return None
        playhead = self._playhead()
        target_key = self.target.currentData(Qt.ItemDataRole.UserRole)
        track_id = None if target_key == _NEW_TRACK_KEY else str(target_key)
        name = candidate.path.stem
        return VoiceoverCommitRequest(
            owner=self._owner,
            candidate=candidate,
            at=playhead,
            track_id=track_id,
            asset_name=name,
            clip_name=name,
            project_revision=self._project_revision,
        )

    def show_commit_pending(self) -> None:
        self._pending_commit = True
        self.feedback.setText(self.tr("Adding the recording…"))
        self._update_controls()

    def show_commit_failure(self, code: str, message: str = "") -> None:
        self._pending_commit = False
        text = self._error_text(code)
        if message:
            text = f"{text} {message}"
        self.feedback.setText(text)
        self.refresh()

    def show_commit_success(self) -> None:
        self._pending_commit = False
        self.feedback.setText(
            self.tr("The recording was added to the timeline.")
        )
        self.refresh()

    def discard_candidate_after_commit(self) -> None:
        """Release the confirmed candidate without deleting its media file."""

        self._recorder.consume(self._owner)
        self._pending_commit = False
        self.refresh()

    def stop_for_tab_switch(self) -> None:
        """Leaving the tab stops the capture but keeps the candidate."""

        self.stop_audition()
        if self.observation().phase is VoiceoverPhase.RECORDING:
            try:
                self._recorder.stop(self._owner)
            except VoiceoverRecordingError:
                pass
        self.refresh()

    def closeEvent(
        self, event: object,
    ) -> None:  # pragma: no cover - Qt teardown
        self.stop_audition()
        super().closeEvent(event)

    # -- text -------------------------------------------------------------

    def _error_text(self, code: str | None) -> str:
        return {
            None: "",
            "voiceover_capture_unavailable": self.tr(
                "The recording device could not be opened."
            ),
            "voiceover_device_missing": self.tr(
                "The selected recording device is not available."
            ),
            "voiceover_device_lost": self.tr(
                "The recording device stopped; the captured part was kept."
            ),
            "voiceover_already_recording": self.tr(
                "Another tab is already recording."
            ),
            "voiceover_not_recording": self.tr("No recording is running."),
            "voiceover_empty_recording": self.tr(
                "Nothing was recorded; try again."
            ),
            "voiceover_write_failed": self.tr(
                "The recording file could not be written."
            ),
            "voiceover_recording_too_short": self.tr(
                "The recording is shorter than one frame."
            ),
            "voiceover_candidate_missing": self.tr(
                "The recording file is missing."
            ),
            "voiceover_probe_failed": self.tr(
                "The recording could not be read as media."
            ),
            "voiceover_recording_not_audio_only": self.tr(
                "The recording must contain audio only."
            ),
            "voiceover_recording_stream_invalid": self.tr(
                "The recording has no usable audio stream."
            ),
            "voiceover_duration_unavailable": self.tr(
                "The recording has no usable duration."
            ),
            "voiceover_audio_unavailable": self.tr(
                "The audio output device is not available."
            ),
            "voiceover_format_unsupported": self.tr(
                "The recording device does not accept 16-bit PCM."
            ),
            "voiceover_asset_invalid": self.tr(
                "The recording cannot be added as media."
            ),
            "voiceover_project_changed": self.tr(
                "The Project changed; review the recording and add it again."
            ),
            "voiceover_placement_rejected": self.tr(
                "The timeline rejected this placement. Choose another Track or "
                "playhead position."
            ),
        }.get(code, self.tr("The recording action failed."))


__all__ = ["_VoiceoverPanel"]
