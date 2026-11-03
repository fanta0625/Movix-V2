"""Workspace audio intents and read-only, consumed-PCM meter presentation."""

from fractions import Fraction
from math import log10

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from movix.app import (
    AVPreviewState,
    MonitorAudioFadeDraft,
    MonitorAudioLevelDraft,
    PlaybackStatus,
    SetAudioElementEffectsCommandPayload,
    SetAudioMixCommandPayload,
    SetClipAudioFadeCommandPayload,
    SetProgramAudioLimiterCommandPayload,
)
from movix.core import (
    AUDIO_COMPRESSOR_MAX_ATTACK_MS,
    AUDIO_COMPRESSOR_MAX_KNEE_DB,
    AUDIO_COMPRESSOR_MAX_MAKEUP_DB,
    AUDIO_COMPRESSOR_MAX_RATIO,
    AUDIO_COMPRESSOR_MAX_RELEASE_MS,
    AUDIO_COMPRESSOR_MAX_THRESHOLD_DB,
    AUDIO_COMPRESSOR_MIN_ATTACK_MS,
    AUDIO_COMPRESSOR_MIN_KNEE_DB,
    AUDIO_COMPRESSOR_MIN_MAKEUP_DB,
    AUDIO_COMPRESSOR_MIN_RATIO,
    AUDIO_COMPRESSOR_MIN_RELEASE_MS,
    AUDIO_COMPRESSOR_MIN_THRESHOLD_DB,
    AUDIO_EQ_MAX_GAIN_DB,
    AUDIO_EQ_MAX_HZ,
    AUDIO_EQ_MAX_Q,
    AUDIO_EQ_MIN_GAIN_DB,
    AUDIO_EQ_MIN_HZ,
    AUDIO_EQ_MIN_Q,
    AUDIO_LEVEL_MAX_DB,
    AUDIO_LEVEL_MIN_DB,
    AUDIO_LIMITER_MAX_CEILING_DB,
    AUDIO_LIMITER_MAX_RELEASE_MS,
    AUDIO_LIMITER_MIN_CEILING_DB,
    AUDIO_LIMITER_MIN_RELEASE_MS,
    AudioCompressor,
    AudioElement,
    AudioElementEffects,
    AudioElementMix,
    AudioEqBand,
    AudioEqualizer,
    AudioLimiter,
    ClipAudioFade,
    CoreError,
    Project,
    Time,
    TrackKind,
)
from movix.ui._numeric_text import _fraction_text, _parse_fraction

from ._inspector_slider import _InspectorSliderField

# Sentinel for fade field text that cannot express a legal ClipAudioFade.
_INVALID_FADE = object()


class _AudioMixPanel(QGroupBox):
    apply_requested = Signal(object)
    # One level slider gesture reports its candidate as the session-only monitor
    # parameter draft of this Track/Element, so Program Preview already plays the
    # drafted gain. ``None`` reclaims it.
    level_draft_previewed = Signal(object)
    # One finished Clip audio-fade edit: the whole Clip-owned fade value is
    # submitted as one history transaction, ``None`` turning both sides off.
    fade_requested = Signal(object)
    # One fade slider gesture publishes its candidate as the session-only
    # monitor draft so Preview already plays the drafted envelope.
    fade_draft_previewed = Signal(object)
    # One finished Equalizer/compressor edit. The whole fixed chain is submitted
    # as one transaction, so a grouped form never becomes several user steps.
    effects_requested = Signal(object)
    # One finished Program limiter edit.
    limiter_requested = Signal(object)
    # True while one of this panel's level/fade slider operations owns Escape.
    gesture_active = Signal(bool)
    # Loudness analysis intents. The owner, generation and staleness live in
    # ``movix.app``; this panel only reports the user's explicit actions.
    analysis_requested = Signal()
    analysis_cancelled = Signal()
    normalization_requested = Signal(object)
    normalization_accepted = Signal(object)
    normalization_cancelled = Signal()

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
        # The value this panel already submitted inside the *current* gesture,
        # per target. Enter and the following focus-out boundary are one user
        # gesture, so they must not become two transactions; the record is
        # cleared as soon as the accepted projection is republished or the draft
        # is discarded, so an Undo or a rejected retry can submit the same value
        # again.
        self._committed_track_level: tuple[str, Fraction] | None = None
        self._committed_element_level: (
            tuple[str, str, Fraction] | None
        ) = None
        self._channels_pending = False
        self._loading_element = False
        # True while this panel owns the one live monitor level draft. A clear
        # is only published when a draft really exists, so an ordinary
        # projection never flushes another surface's pending candidate.
        self._draft_published = False
        # The Clip-owned audio fade this panel published as a monitor draft and
        # the single-gesture record of the value it already submitted.
        self._fade_draft_published = False
        self._committed_fade: tuple[str, ClipAudioFade | None] | None = None
        self._loading_fade = False
        self._loading_processing = False
        self._pending_proposal: object | None = None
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
        # The narrow Inspector must stay readable at raised font scale and in
        # longer locales: the combo may elide its longest preset instead of
        # forcing the whole panel wider than its page.
        self.channels.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.channels.setMinimumContentsLength(1)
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
        # A slider gesture only writes the level editor and asks it to finish
        # once on release, so the existing scalar commit boundary and its
        # single-history-entry rule stay the only writers.
        self.track_level_slider = _InspectorSliderField(
            self.track_level,
            minimum=float(AUDIO_LEVEL_MIN_DB),
            maximum=float(AUDIO_LEVEL_MAX_DB),
            steps=int(float(AUDIO_LEVEL_MAX_DB) - float(AUDIO_LEVEL_MIN_DB)),
            parent=self,
        )
        self.track_level_slider.slider.setObjectName("audioMixTrackLevelSlider")
        self.track_level_slider.slider.setAccessibleName(
            self.tr("Track level slider")
        )
        form.addRow("", self.track_level_slider)
        form.addRow(self.tr("Audio element"), self.element)
        form.addRow(self.tr("Element level"), self.element_level)
        self.element_level_slider = _InspectorSliderField(
            self.element_level,
            minimum=float(AUDIO_LEVEL_MIN_DB),
            maximum=float(AUDIO_LEVEL_MAX_DB),
            steps=int(float(AUDIO_LEVEL_MAX_DB) - float(AUDIO_LEVEL_MIN_DB)),
            parent=self,
        )
        self.element_level_slider.slider.setObjectName(
            "audioMixElementLevelSlider"
        )
        self.element_level_slider.slider.setAccessibleName(
            self.tr("Element level slider")
        )
        form.addRow("", self.element_level_slider)
        self.fade_clip_label = QLabel(self.tr("No Clip selected"), self)
        self.fade_clip_label.setObjectName("audioFadeClip")
        self.fade_clip_label.setWordWrap(True)
        form.addRow(self.tr("Clip audio fade"), self.fade_clip_label)
        self.fade_in = self._fade_duration(
            "audioFadeIn", self.tr("Fade in seconds")
        )
        self.fade_out = self._fade_duration(
            "audioFadeOut", self.tr("Fade out seconds")
        )
        form.addRow(self.tr("Fade in"), self.fade_in)
        self.fade_in_slider = _InspectorSliderField(
            self.fade_in, minimum=0.0, maximum=1.0, steps=100, parent=self,
        )
        self.fade_in_slider.slider.setObjectName("audioFadeInSlider")
        self.fade_in_slider.slider.setAccessibleName(
            self.tr("Audio fade in slider")
        )
        form.addRow("", self.fade_in_slider)
        form.addRow(self.tr("Fade out"), self.fade_out)
        self.fade_out_slider = _InspectorSliderField(
            self.fade_out, minimum=0.0, maximum=1.0, steps=100, parent=self,
        )
        self.fade_out_slider.slider.setObjectName("audioFadeOutSlider")
        self.fade_out_slider.slider.setAccessibleName(
            self.tr("Audio fade out slider")
        )
        form.addRow("", self.fade_out_slider)
        self.fade_clear = QPushButton(self.tr("Clear audio fade"), self)
        self.fade_clear.setObjectName("audioFadeClear")
        form.addRow(self.fade_clear)
        self.fade_feedback = QLabel(self)
        self.fade_feedback.setObjectName("audioFadeFeedback")
        self.fade_feedback.setWordWrap(True)
        form.addRow(self.fade_feedback)
        form.addRow(self.tr("Source channels"), self.channels)
        form.addRow(self.tr("Left source channel"), self.left_channel)
        form.addRow(self.tr("Right source channel"), self.right_channel)
        layout.addLayout(form)
        layout.addWidget(self._build_processing_section())
        layout.addWidget(self._build_loudness_section())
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
        # The two level editors are independent scalars: finishing one valid
        # edit commits it once. The source channel mapping stays a composite
        # draft that only the explicit Apply entry writes.
        self.track_level.editingFinished.connect(self._commit_track_level)
        self.element_level.editingFinished.connect(self._commit_element_level)
        # A slider step only writes its own level editor; the editor's finish is
        # still the single commit boundary. The same step publishes the
        # candidate level as the session-only monitor draft so the shared mix
        # already plays it.
        self.track_level_slider.slider.valueChanged.connect(
            lambda _position: self._preview_track_level()
        )
        self.element_level_slider.slider.valueChanged.connect(
            lambda _position: self._preview_element_level()
        )
        self.track_level_slider.gesture_cancelled.connect(
            self._clear_level_draft
        )
        self.element_level_slider.gesture_cancelled.connect(
            self._clear_level_draft
        )
        self.track_level_slider.gesture_changed.connect(
            self.gesture_active.emit
        )
        self.element_level_slider.gesture_changed.connect(
            self.gesture_active.emit
        )
        self.fade_in.editingFinished.connect(self._commit_fade_in)
        self.fade_out.editingFinished.connect(self._commit_fade_out)
        self.fade_in_slider.slider.valueChanged.connect(
            lambda _position: self._preview_fade()
        )
        self.fade_out_slider.slider.valueChanged.connect(
            lambda _position: self._preview_fade()
        )
        self.fade_in_slider.gesture_cancelled.connect(self._clear_fade_draft)
        self.fade_out_slider.gesture_cancelled.connect(self._clear_fade_draft)
        self.fade_in_slider.gesture_changed.connect(
            self.gesture_active.emit
        )
        self.fade_out_slider.gesture_changed.connect(
            self.gesture_active.emit
        )
        self.fade_clear.clicked.connect(self._clear_fade)
        self.channels.currentIndexChanged.connect(
            self._channel_draft_changed
        )
        self.left_channel.valueChanged.connect(self._channel_draft_changed)
        self.right_channel.valueChanged.connect(self._channel_draft_changed)
        self.apply.setToolTip(self.tr(
            "Levels commit when you finish editing the field. Apply commits the "
            "source channel mapping together with the current levels."
        ))

    def _fade_duration(self, name: str, accessible: str) -> QLineEdit:
        """Build one exact fade-duration editor.

        The field is a plain line edit so the accepted exact ``Fraction``
        round-trips losslessly: a spin box would round ``1/3`` to ``0.333`` and
        then submit that rounded value on the next focus-out. It also has no
        widget range, so a persisted value longer than the (possibly trimmed)
        Clip stays visible instead of being silently clamped.
        """

        editor = QLineEdit(self)
        editor.setObjectName(name)
        editor.setAccessibleName(accessible)
        editor.setAlignment(Qt.AlignmentFlag.AlignRight)
        editor.setMinimumWidth(48)
        editor.setMaximumWidth(96)
        editor.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        editor.setToolTip(
            self.tr(
                "Fade duration in seconds (fraction or decimal); 0 turns this "
                "side off."
            )
        )
        return editor

    def _exact_field(self, name: str, accessible: str) -> QLineEdit:
        """Build one exact numeric field of the audio processing sections.

        Persistent values are exact ``Fraction`` values, so these fields are
        plain line edits (fraction or decimal) exactly like the Clip fade
        fields: no widget range rounds a legal value and no accepted value is
        rewritten by merely focusing the field.
        """

        editor = QLineEdit(self)
        editor.setObjectName(name)
        editor.setAccessibleName(accessible)
        editor.setAlignment(Qt.AlignmentFlag.AlignRight)
        # The field is deliberately compact, but its minimum is the width that
        # still shows a readable exact value: with a wider system font the
        # layout must wrap the row instead of clipping the number.
        editor.setMinimumWidth(editor.minimumSizeHint().width())
        editor.setMaximumWidth(64)
        editor.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        return editor

    def _check_box(self, name: str, label: str) -> QCheckBox:
        box = QCheckBox(label, self)
        box.setObjectName(name)
        return box

    def _build_processing_section(self) -> QGroupBox:
        """Build the equalizer, compressor and Program limiter sections."""

        section = QGroupBox(self.tr("Audio processing"), self)
        section.setObjectName("audioProcessingSection")
        outer = QVBoxLayout(section)

        eq_box = QGroupBox(self.tr("Equalizer"), section)
        eq_box.setObjectName("audioEqualizerBox")
        eq_form = QFormLayout(eq_box)
        eq_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.eq_enabled = self._check_box(
            "audioEqEnabled", self.tr("Enabled")
        )
        eq_form.addRow(self.eq_enabled)
        self.eq_fields = {}
        for key, label in (
            ("low_shelf", self.tr("Low shelf")),
            ("peaking", self.tr("Peaking")),
            ("high_shelf", self.tr("High shelf")),
        ):
            row = QWidget(eq_box)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(2)
            frequency = self._exact_field(
                f"audioEq{key.title().replace('_', '')}Frequency",
                self.tr("{band} frequency in Hz").format(band=label),
            )
            gain = self._exact_field(
                f"audioEq{key.title().replace('_', '')}Gain",
                self.tr("{band} gain in dB").format(band=label),
            )
            quality = self._exact_field(
                f"audioEq{key.title().replace('_', '')}Q",
                self.tr("{band} Q").format(band=label),
            )
            for editor in (frequency, gain, quality):
                row_layout.addWidget(editor)
            eq_form.addRow(label, row)
            self.eq_fields[key] = (frequency, gain, quality)
        self.eq_apply = QPushButton(self.tr("Apply equalizer"), eq_box)
        self.eq_apply.setObjectName("audioEqApply")
        eq_form.addRow(self.eq_apply)
        self.eq_remove = QPushButton(self.tr("Remove equalizer"), eq_box)
        self.eq_remove.setObjectName("audioEqRemove")
        eq_form.addRow(self.eq_remove)
        outer.addWidget(eq_box)

        comp_box = QGroupBox(self.tr("Compressor"), section)
        comp_box.setObjectName("audioCompressorBox")
        comp_form = QFormLayout(comp_box)
        comp_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.comp_enabled = self._check_box(
            "audioCompressorEnabled", self.tr("Enabled")
        )
        comp_form.addRow(self.comp_enabled)
        self.comp_fields = {}
        for key, label in (
            ("threshold_db", self.tr("Threshold")),
            ("ratio", self.tr("Ratio")),
            ("attack_ms", self.tr("Attack")),
            ("release_ms", self.tr("Release")),
            ("knee_db", self.tr("Knee")),
            ("makeup_db", self.tr("Makeup gain")),
        ):
            field_name = "audioCompressor" + "".join(
                part.title() for part in key.split("_")
            )
            editor = self._exact_field(field_name, label)
            comp_form.addRow(label, editor)
            self.comp_fields[key] = editor
        self.comp_apply = QPushButton(self.tr("Apply compressor"), comp_box)
        self.comp_apply.setObjectName("audioCompressorApply")
        comp_form.addRow(self.comp_apply)
        self.comp_remove = QPushButton(self.tr("Remove compressor"), comp_box)
        self.comp_remove.setObjectName("audioCompressorRemove")
        comp_form.addRow(self.comp_remove)
        outer.addWidget(comp_box)

        limit_box = QGroupBox(self.tr("Program limiter"), section)
        limit_box.setObjectName("audioLimiterBox")
        limit_form = QFormLayout(limit_box)
        limit_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.limiter_enabled = self._check_box(
            "audioLimiterEnabled", self.tr("Enabled")
        )
        limit_form.addRow(self.limiter_enabled)
        self.limiter_ceiling = self._exact_field(
            "audioLimiterCeiling", self.tr("Limiter ceiling in dBFS")
        )
        self.limiter_release = self._exact_field(
            "audioLimiterRelease", self.tr("Limiter release in milliseconds")
        )
        limit_form.addRow(self.tr("Ceiling"), self.limiter_ceiling)
        limit_form.addRow(self.tr("Release"), self.limiter_release)
        self.limiter_apply = QPushButton(
            self.tr("Apply program limiter"), limit_box
        )
        self.limiter_apply.setObjectName("audioLimiterApply")
        limit_form.addRow(self.limiter_apply)
        self.limiter_feedback = QLabel(limit_box)
        self.limiter_feedback.setObjectName("audioLimiterFeedback")
        self.limiter_feedback.setWordWrap(True)
        limit_form.addRow(self.limiter_feedback)
        outer.addWidget(limit_box)

        self.effects_feedback = QLabel(section)
        self.effects_feedback.setObjectName("audioEffectsFeedback")
        self.effects_feedback.setWordWrap(True)
        outer.addWidget(self.effects_feedback)
        self.eq_apply.clicked.connect(
            lambda: self._apply_processing(effects=True)
        )
        self.eq_remove.clicked.connect(
            lambda: self._remove_processing(equalizer=True)
        )
        self.comp_apply.clicked.connect(
            lambda: self._apply_processing(compressor=True)
        )
        self.comp_remove.clicked.connect(
            lambda: self._remove_processing(compressor=True)
        )
        self.limiter_apply.clicked.connect(self._apply_limiter)
        return section

    def _build_loudness_section(self) -> QGroupBox:
        """Build the loudness analysis and explicit normalization section."""

        section = QGroupBox(self.tr("Loudness"), self)
        section.setObjectName("audioLoudnessBox")
        form = QFormLayout(section)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.analysis_target = QLabel(self.tr("No Audio Element selected"), section)
        self.analysis_target.setObjectName("audioLoudnessTarget")
        self.analysis_target.setWordWrap(True)
        form.addRow(self.tr("Analyzed range"), self.analysis_target)
        self.analysis_start = QPushButton(self.tr("Analyze loudness"), section)
        self.analysis_start.setObjectName("audioLoudnessAnalyze")
        self.analysis_stop = QPushButton(self.tr("Cancel analysis"), section)
        self.analysis_stop.setObjectName("audioLoudnessCancel")
        form.addRow(self.analysis_start)
        form.addRow(self.analysis_stop)
        self.analysis_result = QLabel(self.tr("No measurement yet"), section)
        self.analysis_result.setObjectName("audioLoudnessResult")
        self.analysis_result.setWordWrap(True)
        form.addRow(self.tr("Result"), self.analysis_result)
        self.normalization_target = self._exact_field(
            "audioNormalizationTarget", self.tr("Target loudness in LUFS")
        )
        self.normalization_target.setObjectName("audioNormalizationTarget")
        form.addRow(self.tr("Target LUFS"), self.normalization_target)
        self.normalization_propose = QPushButton(
            self.tr("Propose normalization"), section
        )
        self.normalization_propose.setObjectName("audioNormalizationPropose")
        self.normalization_accept = QPushButton(
            self.tr("Accept normalization"), section
        )
        self.normalization_accept.setObjectName("audioNormalizationAccept")
        self.normalization_cancel = QPushButton(self.tr("Cancel"), section)
        self.normalization_cancel.setObjectName("audioNormalizationCancel")
        form.addRow(self.normalization_propose)
        form.addRow(self.normalization_accept)
        form.addRow(self.normalization_cancel)
        self.normalization_feedback = QLabel(section)
        self.normalization_feedback.setObjectName("audioNormalizationFeedback")
        self.normalization_feedback.setWordWrap(True)
        form.addRow(self.normalization_feedback)
        self.analysis_start.clicked.connect(self.analysis_requested.emit)
        self.analysis_stop.clicked.connect(self.analysis_cancelled.emit)
        self.normalization_propose.clicked.connect(self._propose_normalization)
        self.normalization_accept.clicked.connect(self._accept_normalization)
        self.normalization_cancel.clicked.connect(self._cancel_normalization)
        self.normalization_accept.setEnabled(False)
        self.normalization_cancel.setEnabled(False)
        return section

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

    # ---------------------------------------------------------------- effects
    def _processing_target(self) -> tuple[object, object] | None:
        """Return the selected ``(clip, element)`` or ``None``."""

        data = self.element.currentData()
        if self._project is None or data is None:
            return None
        clip_id, element_id = data
        try:
            clip = self._project.timeline.get_clip(clip_id)
            return clip, clip.element(element_id)
        except (AttributeError, KeyError, CoreError):
            return None

    def _load_processing(self) -> None:
        """Project the accepted Element chain and the Program limiter."""

        self._loading_processing = True
        try:
            self.effects_feedback.clear()
            target = self._processing_target()
            element = None if target is None else target[1]
            if not isinstance(element, AudioElement):
                for box in (
                    self.eq_enabled, self.comp_enabled, self.eq_apply,
                    self.eq_remove, self.comp_apply, self.comp_remove,
                ):
                    box.setEnabled(False)
                self.effects_feedback.setText(
                    self.tr("Select an Audio Element to edit its effects.")
                )
                return
            effects = element.mix.effects
            equalizer = None if effects is None else effects.equalizer
            compressor = None if effects is None else effects.compressor
            self.eq_enabled.setChecked(
                True if equalizer is None else equalizer.enabled
            )
            bands = (
                AudioEqualizer().bands if equalizer is None else equalizer.bands
            )
            for key, band in zip(
                ("low_shelf", "peaking", "high_shelf"), bands
            ):
                frequency, gain, quality = self.eq_fields[key]
                frequency.setText(_fraction_text(band.frequency_hz))
                gain.setText(_fraction_text(band.gain_db))
                quality.setText(_fraction_text(band.q))
            accepted = compressor or AudioCompressor()
            self.comp_enabled.setChecked(
                True if compressor is None else compressor.enabled
            )
            for key, editor in self.comp_fields.items():
                editor.setText(_fraction_text(getattr(accepted, key)))
            self.eq_remove.setEnabled(equalizer is not None)
            self.comp_remove.setEnabled(compressor is not None)
            locked = bool(self._project.timeline.find_track_for_clip(
                target[0].id
            ).locked)
            for box in (
                self.eq_enabled, self.comp_enabled, self.eq_apply,
                self.eq_remove, self.comp_apply, self.comp_remove,
            ):
                box.setEnabled(not locked)
            if locked:
                self.effects_feedback.setText(
                    self.tr("The track is locked; audio effects cannot change.")
                )
        finally:
            self._loading_processing = False

    def _load_limiter(self) -> None:
        if self._project is None:
            return
        limiter = self._project.sequence.program_settings.audio_limiter
        self.limiter_enabled.setChecked(limiter.enabled)
        self.limiter_ceiling.setText(_fraction_text(limiter.ceiling_db))
        self.limiter_release.setText(_fraction_text(limiter.release_ms))

    def _equalizer_candidate(self) -> AudioEqualizer | None:
        values: dict[str, AudioEqBand] = {}
        names = {
            "low_shelf": (AUDIO_EQ_MIN_HZ, AUDIO_EQ_MAX_HZ),
            "peaking": (AUDIO_EQ_MIN_HZ, AUDIO_EQ_MAX_HZ),
            "high_shelf": (AUDIO_EQ_MIN_HZ, AUDIO_EQ_MAX_HZ),
        }
        for key, (frequency, gain, quality) in self.eq_fields.items():
            frequency_value = _parse_fraction(frequency.text())
            gain_value = _parse_fraction(gain.text())
            quality_value = _parse_fraction(quality.text())
            if (
                frequency_value is None
                or gain_value is None
                or quality_value is None
            ):
                raise ValueError(
                    self.tr("Equalizer values must be numbers.")
                )
            values[key] = AudioEqBand(
                frequency_hz=frequency_value,
                gain_db=gain_value,
                q=quality_value,
            )
        return AudioEqualizer(
            low_shelf=values["low_shelf"],
            peaking=values["peaking"],
            high_shelf=values["high_shelf"],
            enabled=bool(self.eq_enabled.isChecked()),
        )

    def _compressor_candidate(self) -> AudioCompressor:
        parsed: dict[str, object] = {}
        for key, editor in self.comp_fields.items():
            value = _parse_fraction(editor.text())
            if value is None:
                raise ValueError(
                    self.tr("Compressor values must be numbers.")
                )
            parsed[key] = value
        return AudioCompressor(enabled=bool(self.comp_enabled.isChecked()), **parsed)

    def _effects_candidate(
        self,
        *,
        keep_equalizer: bool | None = None,
        keep_compressor: bool | None = None,
    ) -> AudioElementEffects | None:
        target = self._processing_target()
        if target is None:
            return None
        element = target[1]
        existing = element.mix.effects
        equalizer = (
            None if existing is None else existing.equalizer
        )
        compressor = (
            None if existing is None else existing.compressor
        )
        if keep_equalizer is False:
            equalizer = None
        elif keep_equalizer is None and equalizer is not None:
            equalizer = self._equalizer_candidate()
        if keep_compressor is False:
            compressor = None
        elif keep_compressor is None and compressor is not None:
            compressor = self._compressor_candidate()
        if equalizer is None and compressor is None:
            return None
        return AudioElementEffects(
            equalizer=equalizer, compressor=compressor
        )

    def _apply_processing(
        self, *, effects: bool = False, compressor: bool = False
    ) -> None:
        target = self._processing_target()
        if target is None or self._version is None:
            return
        self.effects_feedback.clear()
        try:
            if compressor:
                candidate_compressor = self._compressor_candidate()
                existing = target[1].mix.effects
                equalizer = None if existing is None else existing.equalizer
                payload_effects = AudioElementEffects(
                    equalizer=equalizer, compressor=candidate_compressor
                )
            else:
                payload_effects = AudioElementEffects(
                    equalizer=self._equalizer_candidate(),
                    compressor=(
                        None
                        if target[1].mix.effects is None
                        else target[1].mix.effects.compressor
                    ),
                )
        except (ValueError, CoreError) as error:
            self.effects_feedback.setText(str(error))
            return
        self.effects_requested.emit(SetAudioElementEffectsCommandPayload(
            self._version, target[0].id, target[1].id, payload_effects,
        ))

    def _remove_processing(
        self, *, equalizer: bool = False, compressor: bool = False
    ) -> None:
        target = self._processing_target()
        if target is None or self._version is None:
            return
        existing = target[1].mix.effects
        if existing is None:
            return
        remaining = AudioElementEffects(
            equalizer=None if equalizer else existing.equalizer,
            compressor=None if compressor else existing.compressor,
        )
        payload = (
            None
            if remaining.equalizer is None and remaining.compressor is None
            else remaining
        )
        self.effects_requested.emit(SetAudioElementEffectsCommandPayload(
            self._version, target[0].id, target[1].id, payload,
        ))

    def _apply_limiter(self) -> None:
        if self._version is None:
            return
        ceiling = _parse_fraction(self.limiter_ceiling.text())
        release = _parse_fraction(self.limiter_release.text())
        if ceiling is None or release is None:
            self.limiter_feedback.setText(
                self.tr("Limiter values must be numbers.")
            )
            return
        try:
            limiter = AudioLimiter(
                ceiling_db=ceiling,
                release_ms=release,
                enabled=bool(self.limiter_enabled.isChecked()),
            )
        except CoreError as error:
            self.limiter_feedback.setText(str(error))
            return
        self.limiter_feedback.clear()
        self.limiter_requested.emit(
            SetProgramAudioLimiterCommandPayload(self._version, limiter)
        )

    # -------------------------------------------------------------- loudness
    def _propose_normalization(self) -> None:
        target = _parse_fraction(self.normalization_target.text())
        if target is None:
            self.normalization_feedback.setText(
                self.tr("The target loudness must be a number.")
            )
            return
        self.normalization_requested.emit(target)

    def _accept_normalization(self) -> None:
        proposal = self._pending_proposal
        if proposal is None:
            return
        self.normalization_accepted.emit(proposal)

    def _cancel_normalization(self) -> None:
        self._pending_proposal = None
        self.normalization_accept.setEnabled(False)
        self.normalization_cancel.setEnabled(False)
        self.normalization_feedback.clear()
        self.normalization_cancelled.emit()

    def observe_analysis(self, state: object) -> None:
        """Project the app-owned analysis state into this panel."""

        status = getattr(state, "status", None)
        target = getattr(state, "target", None)
        measurement = getattr(state, "measurement", None)
        proposal = getattr(state, "proposal", None)
        pending = getattr(status, "value", "") == "pending"
        self.analysis_start.setEnabled(not pending)
        self.analysis_stop.setEnabled(pending)
        if target is None:
            self.analysis_target.setText(
                self.tr("No Audio Element selected")
            )
        else:
            self.analysis_target.setText(
                self.tr("{start} - {end} ({duration} s)").format(
                    start=_fraction_text(target.timeline_range.start.to_fraction()),
                    end=_fraction_text(target.timeline_range.end.to_fraction()),
                    duration=_fraction_text(
                        target.timeline_range.duration.to_fraction()
                    ),
                )
            )
        message = ""
        if measurement is not None:
            loudness = measurement.integrated_lufs
            message = self.tr(
                "Integrated {integrated} LUFS; sample peak {sample_peak} dBFS; "
                "true peak {true_peak} dBTP; {blocks} gating blocks"
            ).format(
                integrated=(
                    self.tr("no gated loudness")
                    if loudness is None
                    else f"{loudness:.1f}"
                ),
                sample_peak=f"{measurement.sample_peak_db:.1f}",
                true_peak=f"{measurement.true_peak_db:.1f}",
                blocks=measurement.gated_block_count,
            )
        elif pending:
            message = self.tr("Analyzing the selected Audio Element...")
        elif getattr(state, "failure_message", None):
            message = str(state.failure_message)
        elif getattr(status, "value", "") == "idle":
            message = self.tr("No measurement yet")
        self.analysis_result.setText(message)
        self._pending_proposal = proposal
        self.normalization_accept.setEnabled(
            proposal is not None and bool(getattr(proposal, "can_accept", False))
        )
        self.normalization_cancel.setEnabled(proposal is not None)
        if proposal is None:
            self.normalization_feedback.clear()
            return
        if not getattr(proposal, "can_accept", False):
            self.normalization_feedback.setText(
                self.tr(
                    "Normalization is refused: the required {gain} dB would set "
                    "the Element level to {level} dB, outside the supported "
                    "range. Nothing was changed and the limiter stays as it is."
                ).format(
                    gain=f"{float(proposal.required_gain_db):+.1f}",
                    level=_fraction_text(proposal.resulting_level_db),
                )
            )
            return
        self.normalization_feedback.setText(
            self.tr(
                "Required gain {gain} dB; Element level becomes {level} dB; "
                "predicted peaks {sample_peak} dBFS / {true_peak} dBTP."
            ).format(
                gain=f"{float(proposal.required_gain_db):+.1f}",
                level=_fraction_text(proposal.resulting_level_db),
                sample_peak=f"{proposal.predicted_sample_peak_db:.1f}",
                true_peak=f"{proposal.predicted_true_peak_db:.1f}",
            )
        )

    def _load_track(self) -> None:
        # A republished accepted projection ends any pending gesture: a later
        # identical edit is a new intent (for example after Undo).
        self._committed_track_level = None
        self._clear_level_draft()
        if self._project is None or self.track.currentData() is None:
            self.apply.setEnabled(False)
            return
        track = self._project.timeline.get_track(self.track.currentData())
        self.track_level.setValue(float(track.audio_level_db))
        self._track_display_level = self.track_level.value()
        self.track_level_slider.sync_from_editor()
        self.apply.setEnabled(not track.locked)
        self._load_limiter()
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
        self.element_level_slider.set_enabled(target is not None)
        self.channels.setEnabled(target is not None)
        self._channels_pending = False
        # Same rule as the Track level: a republished Element projection ends
        # the pending gesture record and the monitor draft that came with it.
        self._committed_element_level = None
        self._clear_level_draft()
        if target is None:
            self.feedback.clear()
            self._load_fade()
            self._load_processing()
            return
        clip_id, element_id = target
        mix = self._project.timeline.get_clip(clip_id).element(element_id).mix
        self._loading_element = True
        try:
            self.element_level.setValue(float(mix.level_db))
            self._element_display_level = self.element_level.value()
            self.element_level_slider.sync_from_editor()
            index = next((i for i in range(self.channels.count())
                          if self._channel_data(i) == mix.channels), -1)
            if index < 0:
                index = self.channels.findData("custom")
                self.left_channel.setValue(mix.channels[0] + 1)
                self.right_channel.setValue(mix.channels[1] + 1)
            self.channels.setCurrentIndex(index)
            self._channel_mode_changed()
        finally:
            self._loading_element = False
        self._load_fade()
        self._load_processing()
        self.feedback.clear()

    def _channel_data(self, index: int) -> tuple[int, int] | str | None:
        value = self.channels.itemData(index)
        return tuple(value) if isinstance(value, list) else value

    def _channel_mode_changed(self) -> None:
        custom = self.channels.currentData() == "custom"
        self.left_channel.setEnabled(custom)
        self.right_channel.setEnabled(custom)

    def _level_candidate(self, editor: QDoubleSpinBox) -> Fraction:
        """Return one level editor's exact candidate value."""

        return Fraction(str(editor.value()))

    def _preview_track_level(self) -> None:
        """Publish the Track level candidate as the monitor level draft.

        The accepted level is read from the bound Project projection; the draft
        carries only the exact difference, so Program keeps owning the composed
        ``element + track`` gain and nothing is written to Project, history,
        dirty state or the Export plan.
        """

        track_id = self.track.currentData()
        if self._project is None or track_id is None:
            return
        track = self._project.timeline.get_track(track_id)
        if track.locked:
            return
        candidate = self._level_candidate(self.track_level)
        adjustment = candidate - track.audio_level_db
        if adjustment == 0:
            self._clear_level_draft()
            return
        self._draft_published = True
        self.level_draft_previewed.emit(
            MonitorAudioLevelDraft(
                track_id, level_adjustment_db=adjustment,
            )
        )

    def _preview_element_level(self) -> None:
        """Publish the Element level candidate as the monitor level draft."""

        target = self.element.currentData()
        track_id = self.track.currentData()
        if self._project is None or target is None or track_id is None:
            return
        track = self._project.timeline.get_track(track_id)
        if track.locked:
            return
        clip_id, element_id = target
        mix = self._project.timeline.get_clip(clip_id).element(element_id).mix
        candidate = self._level_candidate(self.element_level)
        adjustment = candidate - mix.level_db
        if adjustment == 0:
            self._clear_level_draft()
            return
        self._draft_published = True
        self.level_draft_previewed.emit(
            MonitorAudioLevelDraft(
                track_id,
                clip_id=clip_id,
                element_id=element_id,
                element_level_adjustment_db=adjustment,
            )
        )

    def _fade_target(self) -> tuple[object, object] | None:
        """Return the ``(clip, track)`` the fade fields address, if any.

        The fade is Clip-owned, so the selected Audio Element only identifies
        its Clip; one element of that Clip is enough to address the same
        envelope every audio member shares.
        """

        target = self.element.currentData()
        track_id = self.track.currentData()
        if self._project is None or target is None or track_id is None:
            return None
        return (
            self._project.timeline.get_clip(target[0]),
            self._project.timeline.get_track(track_id),
        )

    def _set_fade_controls_enabled(self, enabled: bool) -> None:
        for widget in (self.fade_in, self.fade_out, self.fade_clear):
            widget.setEnabled(enabled)
        self.fade_in_slider.set_enabled(enabled)
        self.fade_out_slider.set_enabled(enabled)

    def _load_fade(self) -> None:
        """Rebind the Clip audio-fade fields from the accepted Project.

        The field text is the accepted exact value, never a rounded decimal, so
        focusing or leaving the field cannot submit a different value. The two
        sliders are rebound to the Clip's visible length and then synchronised
        from the fields, so Undo/Redo, Save/Reopen, a relink or a target switch
        never leave a stale handle behind.
        """

        self._committed_fade = None
        self._clear_fade_draft()
        resolved = None if self._project is None else self._fade_target()
        if resolved is None:
            self._set_fade_controls_enabled(False)
            self.fade_clip_label.setText(self.tr("No Clip selected"))
            self.fade_feedback.clear()
            self._loading_fade = True
            try:
                for editor in (self.fade_in, self.fade_out):
                    editor.setText("0")
            finally:
                self._loading_fade = False
            for slider in (self.fade_in_slider, self.fade_out_slider):
                slider.sync_from_editor()
            return
        clip, track = resolved
        seconds = float(clip.timeline_range.duration.to_fraction())
        self.fade_clip_label.setText(
            self.tr("{clip} · visible length {seconds:.3f} s").format(
                clip=clip.name, seconds=seconds
            )
        )
        steps = max(1, min(600, int(round(seconds * 100))))
        for slider in (self.fade_in_slider, self.fade_out_slider):
            slider.set_range(
                minimum=0.0, maximum=max(0.001, seconds), steps=steps
            )
        accepted = clip.audio_fade
        self._loading_fade = True
        try:
            self.fade_in.setText(
                "0" if accepted is None
                else _fraction_text(accepted.fade_in.to_fraction())
            )
            self.fade_out.setText(
                "0" if accepted is None
                else _fraction_text(accepted.fade_out.to_fraction())
            )
        finally:
            self._loading_fade = False
        for slider in (self.fade_in_slider, self.fade_out_slider):
            slider.sync_from_editor()
        self._set_fade_controls_enabled(not track.locked)
        self._update_fade_feedback()

    def _fade_candidate(self) -> ClipAudioFade | None | object:
        """Return the fade value the two duration fields currently express.

        Both fields are components of one Clip-owned value, so any finish
        boundary submits exactly what they show; both zero means "no fade" and
        is represented as ``None``. Unparseable or negative text returns the
        module sentinel so every caller can refuse the candidate instead of
        guessing a value.
        """

        fade_in = _parse_fraction(self.fade_in.text())
        fade_out = _parse_fraction(self.fade_out.text())
        if fade_in is None or fade_out is None:
            return _INVALID_FADE
        if fade_in < 0 or fade_out < 0:
            return _INVALID_FADE
        if fade_in == 0 and fade_out == 0:
            return None
        try:
            return ClipAudioFade(
                fade_in=Time.seconds(fade_in),
                fade_out=Time.seconds(fade_out),
            )
        except CoreError:
            return _INVALID_FADE

    def _fade_fits_clip(self, fade: ClipAudioFade | None, clip: object) -> bool:
        if fade is None:
            return True
        return fade.fade_in + fade.fade_out <= clip.timeline_range.duration

    def _update_fade_feedback(self) -> None:
        """State the commit-time fade budget before the field is submitted."""

        resolved = None if self._project is None else self._fade_target()
        if resolved is None:
            self.fade_feedback.clear()
            return
        clip, track = resolved
        if track.locked:
            self.fade_feedback.setText(self.tr(
                "The Clip is on a locked track; unlock it to edit its fade."
            ))
            return
        candidate = self._fade_candidate()
        if candidate is _INVALID_FADE:
            self.fade_feedback.setText(self.tr(
                "Enter a non-negative fade duration in seconds, for example "
                "0.5 or 1/3."
            ))
            return
        if not self._fade_fits_clip(candidate, clip):
            seconds = float(clip.timeline_range.duration.to_fraction())
            self.fade_feedback.setText(self.tr(
                "Fade in plus fade out must fit inside the Clip's visible "
                "length ({seconds:.3f} s). Nothing was changed; lower one of "
                "them."
            ).format(seconds=seconds))
            return
        self.fade_feedback.setText(self.tr(
            "Fade in and fade out are measured from the Clip's visible start "
            "and end; 0 s turns that side off."
        ))

    def _preview_fade(self) -> None:
        """Publish the current fade candidate as the monitor fade draft."""

        if self._loading_fade or self._version is None:
            return
        resolved = self._fade_target()
        if resolved is None:
            return
        clip, track = resolved
        if track.locked:
            return
        candidate = self._fade_candidate()
        self._update_fade_feedback()
        if candidate is _INVALID_FADE or not self._fade_fits_clip(
            candidate, clip
        ):
            self._clear_fade_draft()
            return
        self._fade_draft_published = True
        self.fade_draft_previewed.emit(
            MonitorAudioFadeDraft(clip.id, candidate, clip.timeline_range)
        )

    def _clear_fade_draft(self) -> None:
        """Reclaim the monitor fade draft this panel published, if any."""

        if not self._fade_draft_published:
            return
        self._fade_draft_published = False
        self.fade_draft_previewed.emit(None)

    def _commit_fade(self) -> None:
        """Submit the Clip-owned fade as one history transaction."""

        if self._version is None or self._loading_fade:
            return
        resolved = self._fade_target()
        if resolved is None:
            return
        clip, track = resolved
        self._update_fade_feedback()
        if track.locked:
            self._load_fade()
            self._update_fade_feedback()
            return
        candidate = self._fade_candidate()
        if candidate is _INVALID_FADE:
            # Unparseable text never becomes a value: restore the accepted one
            # and explain why nothing was submitted.
            self._load_fade()
            self.fade_feedback.setText(self.tr(
                "Enter a non-negative fade duration in seconds, for example "
                "0.5 or 1/3."
            ))
            return
        if not self._fade_fits_clip(candidate, clip):
            # The value cannot be expressed: keep the accepted value visible
            # and let the feedback explain why nothing was submitted.
            self._load_fade()
            self._update_fade_feedback()
            return
        if candidate == clip.audio_fade:
            self._clear_fade_draft()
            return
        if self._committed_fade == (clip.id, candidate):
            return
        self._committed_fade = (clip.id, candidate)
        self.fade_requested.emit(SetClipAudioFadeCommandPayload(
            self._version, clip.id, candidate,
        ))

    def _commit_fade_in(self) -> None:
        self._commit_fade()

    def _commit_fade_out(self) -> None:
        self._commit_fade()

    def _clear_fade(self) -> None:
        """Turn both fade sides off with one commit boundary."""

        self._loading_fade = True
        try:
            self.fade_in.setText("0")
            self.fade_out.setText("0")
        finally:
            self._loading_fade = False
        self._commit_fade()

    def _clear_level_draft(self) -> None:
        """Reclaim the monitor level draft this panel published, if any."""

        if not self._draft_published:
            return
        self._draft_published = False
        self.level_draft_previewed.emit(None)

    def discard_drafts(self) -> None:
        """Restore every field from the last accepted projection.

        The Workspace calls this for every non-executed audio mix result. It
        restores the accepted numbers (so a control can never show a value the
        Project does not hold) and clears the gesture record, which lets the user
        retry the very same value instead of having it swallowed.
        """

        self._committed_track_level = None
        self._committed_element_level = None
        self._committed_fade = None
        self._clear_level_draft()
        self._clear_fade_draft()
        if self._project is None:
            return
        self._load_track()
        self._load_fade()

    def _channel_draft_changed(self, *_args: object) -> None:
        """Show that the channel mapping is a draft until Apply writes it."""

        if self._loading_element:
            return
        if self.element.currentData() is None:
            return
        self._channels_pending = True
        self.feedback.setText(
            self.tr("Source channels are not applied yet.")
        )

    def _commit_track_level(self) -> None:
        """Commit one finished Track level edit as its own transaction.

        The dedupe below spans a single gesture only (Enter plus the focus-out
        that follows it): it is reset by `_load_track` whenever an accepted
        projection is republished and by `discard_drafts` on rejection, so an
        Undo or a retry can submit the same value again.
        """

        if self._version is None or self._project is None:
            return
        track_id = self.track.currentData()
        if track_id is None:
            return
        track = self._project.timeline.get_track(track_id)
        projected = track.audio_level_db
        value = Fraction(str(self.track_level.value()))
        if track.locked:
            self.track_level.setValue(float(projected))
            self._clear_level_draft()
            return
        if value == projected:
            self._clear_level_draft()
            return
        if self._committed_track_level == (track_id, value):
            # Enter already committed this exact value; the focus-out
            # boundary must not submit a second transaction.
            return
        self._committed_track_level = (track_id, value)
        self.apply_requested.emit(SetAudioMixCommandPayload(
            self._version, track_id, value, None, None, None,
        ))

    def _commit_element_level(self) -> None:
        """Commit one finished Element level edit as its own transaction.

        Only the edited scalar is submitted: the persisted source channels and
        the persisted Track level travel with it unchanged, so an unfinished
        channel draft is never committed as a side effect. The gesture dedupe has
        the same single-gesture lifetime as the Track level one.
        """

        if self._version is None or self._project is None:
            return
        target = self.element.currentData()
        track_id = self.track.currentData()
        if target is None or track_id is None:
            return
        clip_id, element_id = target
        track = self._project.timeline.get_track(track_id)
        mix = self._project.timeline.get_clip(clip_id).element(element_id).mix
        value = Fraction(str(self.element_level.value()))
        if track.locked:
            self.element_level.setValue(float(mix.level_db))
            self._clear_level_draft()
            return
        if value == mix.level_db:
            self._clear_level_draft()
            return
        if self._committed_element_level == (clip_id, element_id, value):
            return
        self._committed_element_level = (clip_id, element_id, value)
        self.apply_requested.emit(SetAudioMixCommandPayload(
            self._version,
            track_id,
            track.audio_level_db,
            clip_id,
            element_id,
            AudioElementMix(value, mix.channels),
        ))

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
