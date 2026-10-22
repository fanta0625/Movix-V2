"""Workspace audio intents and read-only, consumed-PCM meter presentation."""

from fractions import Fraction
from math import log10

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from movix.app import AVPreviewState, PlaybackStatus, SetAudioMixCommandPayload
from movix.core import (
    AUDIO_LEVEL_MAX_DB, AUDIO_LEVEL_MIN_DB, AudioElement, AudioElementMix,
    Project, TrackKind,
)


class _AudioMixPanel(QGroupBox):
    apply_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTitle(self.tr("Audio mix"))
        self.setObjectName("audioMixPanel")
        self._project = None
        self._version = None
        self._selection = None
        self._meter_generation = None
        self._last_state = None
        self._overloads: set[str] = set()
        self._meter_labels: dict[str, QLabel] = {}
        self._meter_bars: dict[str, tuple[QProgressBar, ...]] = {}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.track = QComboBox(self)
        self.track.setObjectName("audioMixTrack")
        self.element = QComboBox(self)
        self.element.setObjectName("audioMixElement")
        self.track_level = self._level("audioMixTrackLevel")
        self.element_level = self._level("audioMixElementLevel")
        self.channels = QComboBox(self)
        self.channels.setObjectName("audioMixChannels")
        for label, value in (
            (self.tr("Automatic mono / stereo"), None),
            (self.tr("Stereo: left / right"), (0, 1)),
            (self.tr("Left channel to both"), (0, 0)),
            (self.tr("Right channel to both"), (1, 1)),
            (self.tr("Swap left / right"), (1, 0)),
        ):
            self.channels.addItem(label, value)
        self.channels.addItem(self.tr("Custom source channels"), "custom")
        self.left_channel = QSpinBox(self)
        self.right_channel = QSpinBox(self)
        for editor, name in ((self.left_channel, "audioMixLeftChannel"),
                             (self.right_channel, "audioMixRightChannel")):
            editor.setObjectName(name)
            editor.setRange(1, 64)
        self.left_channel.setValue(1)
        self.right_channel.setValue(2)
        form.addRow(self.tr("Track"), self.track)
        form.addRow(self.tr("Track level"), self.track_level)
        form.addRow(self.tr("Audio element"), self.element)
        form.addRow(self.tr("Element level"), self.element_level)
        form.addRow(self.tr("Source channels"), self.channels)
        form.addRow(self.tr("Left source channel"), self.left_channel)
        form.addRow(self.tr("Right source channel"), self.right_channel)
        layout.addLayout(form)
        self.apply = QPushButton(self.tr("Apply audio mix"), self)
        self.apply.setObjectName("audioMixApply")
        layout.addWidget(self.apply)
        self.feedback = QLabel(self)
        self.feedback.setWordWrap(True)
        self.feedback.setObjectName("audioMixFeedback")
        layout.addWidget(self.feedback)
        self.meter_status = QLabel(self.tr("Meter unavailable"), self)
        self.meter_status.setObjectName("audioMeterStatus")
        layout.addWidget(self.meter_status)
        self.meters = QFormLayout()
        self.meters.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.addLayout(self.meters)
        clear = QPushButton(self.tr("Clear overload indicators"), self)
        clear.setObjectName("audioMeterClear")
        layout.addWidget(clear)
        clear.clicked.connect(self._clear_overloads)
        self.track.currentIndexChanged.connect(self._load_track)
        self.element.currentIndexChanged.connect(self._load_element)
        self.channels.currentIndexChanged.connect(self._channel_mode_changed)
        self.apply.clicked.connect(self._submit)

    def _level(self, name: str) -> QDoubleSpinBox:
        editor = QDoubleSpinBox(self)
        editor.setObjectName(name)
        editor.setRange(float(AUDIO_LEVEL_MIN_DB), float(AUDIO_LEVEL_MAX_DB))
        editor.setDecimals(2)
        editor.setSuffix(" dB")
        return editor

    def project(
        self, project: Project, version: object,
        selected: tuple[str, ...] = (),
    ) -> None:
        """Discard drafts only when their bound project/selection changes."""
        if self._version == version and self._selection == selected:
            return
        track_id = self.track.currentData()
        self.feedback.clear()
        self._project = project
        self._version = version
        self._selection = selected
        if len(selected) == 1:
            track_id = project.timeline.find_track_for_clip(selected[0]).id
        self.track.blockSignals(True)
        self.track.clear()
        for track in project.timeline.tracks:
            if track.kind is TrackKind.MEDIA:
                self.track.addItem(track.name, track.id)
        index = self.track.findData(track_id)
        self.track.setCurrentIndex(max(0, index))
        self.track.blockSignals(False)
        self._load_track()
        while self.meters.rowCount():
            self.meters.removeRow(0)
        self._meter_labels = {}
        self._meter_bars = {}
        for identity, name in (
            [(track.id, track.name) for track in project.timeline.tracks
             if track.kind is TrackKind.MEDIA] + [("", self.tr("Master"))]
        ):
            label = QLabel(self.tr("No signal"), self)
            label.setObjectName("audioMeter_" + identity)
            label.setWordWrap(True)
            row = QWidget(self)
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(label)
            bars = QHBoxLayout()
            channel_bars = []
            for channel in range(2):
                bar = QProgressBar(row)
                bar.setObjectName(f"audioMeterBar_{identity}_{channel}")
                bar.setAccessibleName(
                    self.tr("Left channel meter") if channel == 0
                    else self.tr("Right channel meter")
                )
                bar.setRange(0, 600)
                bar.setValue(0)
                bar.setTextVisible(False)
                bar.setFixedHeight(20)
                bars.addWidget(bar)
                channel_bars.append(bar)
            row_layout.addLayout(bars)
            self.meters.addRow(name, row)
            self._meter_labels[identity] = label
            self._meter_bars[identity] = tuple(channel_bars)

    def _load_track(self) -> None:
        if self._project is None or self.track.currentData() is None:
            self.apply.setEnabled(False)
            return
        track = self._project.timeline.get_track(self.track.currentData())
        self.track_level.setValue(float(track.audio_level_db))
        self._track_display_level = self.track_level.value()
        self.apply.setEnabled(not track.locked)
        previous = self.element.currentData()
        self.element.blockSignals(True)
        self.element.clear()
        for clip in track.items:
            for element in clip.elements:
                if isinstance(element, AudioElement):
                    self.element.addItem(
                        self.tr("{clip} / {element}").format(
                            clip=clip.name, element=element.id,
                        ), (clip.id, element.id),
                    )
        retained = next((
            index for index in range(self.element.count())
            if self.element.itemData(index) == previous
            and (not self._selection or previous[0] in self._selection)
        ), None)
        if retained is not None:
            self.element.setCurrentIndex(retained)
        elif self._selection:
            for index in range(self.element.count()):
                if self.element.itemData(index)[0] in self._selection:
                    self.element.setCurrentIndex(index)
                    break
        self.element.blockSignals(False)
        self._load_element()

    def _load_element(self) -> None:
        target = self.element.currentData()
        self.element_level.setEnabled(target is not None)
        self.channels.setEnabled(target is not None)
        if target is None:
            return
        clip_id, element_id = target
        mix = self._project.timeline.get_clip(clip_id).element(element_id).mix
        self.element_level.setValue(float(mix.level_db))
        self._element_display_level = self.element_level.value()
        index = next((i for i in range(self.channels.count())
                      if self._channel_data(i) == mix.channels), -1)
        if index < 0:
            index = self.channels.findData("custom")
            self.left_channel.setValue(mix.channels[0] + 1)
            self.right_channel.setValue(mix.channels[1] + 1)
        self.channels.setCurrentIndex(index)
        self._channel_mode_changed()

    def _channel_data(self, index: int) -> tuple[int, int] | str | None:
        value = self.channels.itemData(index)
        return tuple(value) if isinstance(value, list) else value

    def _channel_mode_changed(self) -> None:
        custom = self.channels.currentData() == "custom"
        self.left_channel.setEnabled(custom)
        self.right_channel.setEnabled(custom)

    def _submit(self) -> None:
        if self._version is None or self.track.currentData() is None:
            return
        track = self._project.timeline.get_track(self.track.currentData())
        track_level = (
            track.audio_level_db
            if self.track_level.value() == self._track_display_level
            else Fraction(str(self.track_level.value()))
        )
        mix = None
        target = self.element.currentData()
        if target is not None:
            clip = self._project.timeline.get_clip(target[0])
            original = clip.element(target[1])
            element_level = (
                original.mix.level_db
                if self.element_level.value() == self._element_display_level
                else Fraction(str(self.element_level.value()))
            )
            channels = self._channel_data(self.channels.currentIndex())
            if channels == "custom":
                channels = (
                    self.left_channel.value() - 1,
                    self.right_channel.value() - 1,
                )
            mix = AudioElementMix(element_level, channels)
        self.apply_requested.emit(SetAudioMixCommandPayload(
            self._version, track.id, track_level,
            target[0] if target is not None else None,
            target[1] if target is not None else None, mix,
        ))

    def _clear_overloads(self) -> None:
        self._overloads.clear()
        if self._last_state is not None:
            self.observe(self._last_state)

    def observe(self, state: AVPreviewState) -> None:
        """Show only coordinator-selected, consumed-position meter samples."""
        self._last_state = state
        identity = (state.generation, state.device_epoch)
        if identity != self._meter_generation:
            self._meter_generation = identity
            self._overloads.clear()
        active = state.playback_status is PlaybackStatus.PLAYING
        self.meter_status.setText(
            self.tr("Playing") if active else
            self.tr("Paused") if state.playback_status is PlaybackStatus.PAUSED
            else self.tr("Meter unavailable")
        )
        peaks = dict(state.audio_meter_peaks) if active else {}
        solo = self._project is not None and any(
            track.soloed for track in self._project.timeline.tracks
        )
        for track_id, label in self._meter_labels.items():
            values = peaks.get(track_id)
            for channel, bar in enumerate(self._meter_bars[track_id]):
                peak = (
                    values[channel] if values and channel < len(values) else 0
                )
                bar.setVisible(not values or channel < len(values))
                bar.setValue(
                    0 if peak <= 0 else max(0, min(
                        600, round((20 * log10(peak) + 60) * 10),
                    ))
                )
            if values and any(value > 1 for value in values):
                self._overloads.add(track_id)
            text = self.tr("No signal")
            if track_id and self._project is not None:
                track = self._project.timeline.get_track(track_id)
                if track.muted:
                    text = self.tr("Muted")
                elif solo and not track.soloed:
                    text = self.tr("Excluded by solo")
            if values:
                text = " / ".join(
                    "−∞" if value == 0 else f"{20 * log10(value):.1f}"
                    for value in values
                ) + " dBFS"
            if track_id in self._overloads:
                text += " · " + self.tr("Overload")
            label.setText(text)


__all__: list[str] = []
