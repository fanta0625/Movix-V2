"""Private Assistant AI bridge, settings page and transcript rows.

Owner: ``movix.ui.qt``. This module is the only Qt code that talks to the
private AI runtime: it marshals provider events from the worker thread onto the
GUI thread, projects the conversation into plain labels, and carries the
settings intents. It owns no AI state of its own and never stores a secret: the
secret lives in the credential store, and this module only ever hands the
widget text to the gateway.

Threading rule: the app runtime emits from one worker thread. ``Signal``
delivery is therefore queued, so every widget is touched on the GUI thread. A
late event that arrives after this tab's assistant was shut down is dropped
before it can change a label.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import (
    QT_TRANSLATE_NOOP,
    QCoreApplication,
    QObject,
    Qt,
    Signal,
)
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QFrame,
    QScrollArea,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from movix.app._ai_asset_context import (
    AiAssetContextError,
    AiAssetContextErrorCode,
    AiAssetContextSnapshot,
)
from movix.app._ai_conversation import (
    AiConnectionTestOwner,
    AiConversationError,
    AiConversationErrorCode,
    AiConversationMessage,
    AiConversationOwner,
    AiMessageRole,
    AiMessageState,
)
from movix.app._ai_candidate_plan import (
    AiCandidateErrorCode,
    AiCandidateOwner,
    AiCandidatePlan,
    AiCandidateSnapshot,
    AiCandidateStatus,
)
from movix.app._ai_incremental_candidate import AiIncrementalPlan
from movix.app._ai_edit_task import AiEditTaskOwner
from movix.app._ai_visual_analysis import (
    AiVisualAnalysis,
    AiVisualAnalysisOwner,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualFrameSampler,
    AiVisualSamplingPlan,
    AiVisualSamples,
    AiVisualStatus,
    AiVisualSupplement,
    AiSceneProbeSampler,
)
from movix.app._ai_scene_probe import AiSceneProbePlan
from movix.app._ai_local_asr import (
    AiLocalAsrProjection,
    AiSpeechModelDownloadJob,
    AiSpeechTranscriptionJob,
    local_asr_projection,
)
from movix.app._ai_voiceover import (
    AiSpeechEvidenceJob,
    AiTranscriptSelection,
    AiTranscriptSource,
    AiVoiceoverAsset,
)
from movix.media._speech_models import (
    DEFAULT_SPEECH_MODEL_ID,
    SPEECH_MODELS,
    SpeechModel,
    SpeechModelDownloadProgress,
    default_speech_model_root,
)
from movix.app._ai_provider import (
    AiAuthMode,
    AI_PROVIDER_PRESETS,
    AiFailure,
    AiFailureCode,
    AiProviderConfig,
    AiProviderGateway,
    AiProviderKind,
    AiProviderStatus,
    AiStreamEvent,
    AiStreamEventKind,
)


_PASSWORD_ECHO = QLineEdit.EchoMode.Password


@dataclass(frozen=True, slots=True)
class AssistantSpeechBackend:
    """Composition seam of on-device transcription for one application.

    Production leaves every field empty and the real backend is resolved from
    the environment (the installed model directory under the application data
    directory, and the optional ``faster-whisper`` package). A test binds a
    deterministic recogniser and a temporary model directory here, so the
    product code path - selection, stages, evidence assembly, preview and Apply
    - is the same one a user runs.
    """

    recognizer: object = None
    model_root: Callable[[], Path | None] | None = None
    dependency_available: Callable[[], bool] | None = None
    catalogue: tuple[SpeechModel, ...] | None = None
    default_model_id: str | None = None


class _AssistantAiSession(QObject):
    """One tab's bridge between the GUI and the private AI runtime."""

    event_posted = Signal(object)
    probe_finished = Signal(object)
    # One terminal result of the frame sampler: ``AiVisualSamples`` when every
    # frozen frame was decoded, ``AiVisualError`` when the batch is refused.
    samples_posted = Signal(object)
    # One terminal result of the local scene pre-probe: ``AiSceneProbeSamples``
    # or the typed refusal. Nothing here ever reaches the provider.
    scene_probes_posted = Signal(object)
    # One terminal result of the local voice-over evidence step:
    # ``AiSpeechEvidence`` or ``AiSpeechEvidenceFailure``. The transcript file
    # and the decoded audio never leave the device. The same channel carries the
    # intermediate ``AiSpeechTranscriptionStage`` of an on-device transcription,
    # so the panel can show which stage is running without a second workflow.
    speech_posted = Signal(object)
    # One result of the on-device model install: ``SpeechModelDownloadProgress``
    # while it runs, then ``AiSpeechModelReady`` or ``AiSpeechModelFailure``.
    speech_model_posted = Signal(object)

    def __init__(
        self,
        gateway: AiProviderGateway,
        parent: QObject | None = None,
        *,
        speech_backend: AssistantSpeechBackend | None = None,
    ) -> None:
        super().__init__(parent)
        self.gateway = gateway
        self._closed = False
        self._conversation = AiConversationOwner(
            provider_factory=gateway.create_provider,
            emit=self._post_event,
        )
        # One candidate session per tab. It owns at most one reviewed plan and
        # its applicability; it never writes the Project.
        self.candidates = AiCandidateOwner()
        # One edit-task session per tab: the Edit mode, the frozen inputs of the
        # running task and the phase a user sees. It drives the same analysis
        # and candidate owners; it is not a second request runner or writer.
        self.edits = AiEditTaskOwner()
        # One analysis session per tab: at most one validated representative-
        # frame analysis, its applicability and nothing else.
        self.analyses = AiVisualAnalysisOwner()
        self._sampler: AiVisualFrameSampler | None = None
        self._scene_sampler: AiSceneProbeSampler | None = None
        # One local voice-over evidence job per tab per transcript source: the
        # SRT job reads the file the user chose, the transcription job runs the
        # installed model on the take's own audio. Both measure the same pauses
        # and report through one channel; neither is a request runner and
        # neither holds a Project reference.
        backend = speech_backend or AssistantSpeechBackend()
        root = backend.model_root
        self._speech_job = AiSpeechEvidenceJob(emit=self._post_speech)
        self._transcription_job = AiSpeechTranscriptionJob(
            emit=self._post_speech,
            root=root,
            recognizer=backend.recognizer,
            dependency_available=backend.dependency_available,
            catalogue=(
                SPEECH_MODELS
                if backend.catalogue is None
                else backend.catalogue
            ),
            default_model_id=(
                DEFAULT_SPEECH_MODEL_ID
                if backend.default_model_id is None
                else backend.default_model_id
            ),
        )
        self._speech_catalogue = (
            SPEECH_MODELS if backend.catalogue is None else backend.catalogue
        )
        self._speech_default_model_id = (
            DEFAULT_SPEECH_MODEL_ID
            if backend.default_model_id is None
            else backend.default_model_id
        )
        # One install job per tab: it only starts because the user pressed the
        # install action the review showed, with the size and licence in front.
        self._model_job = AiSpeechModelDownloadJob(
            emit=self._post_speech_model,
            root=root,
        )
        self._speech_model_id = self._speech_default_model_id
        self._speech_model_projection: AiLocalAsrProjection | None = None
        self._speech_model_fraction = 0.0
        self._speech_model_failure: str | None = None
        self._speech_model_root = root
        self._speech_dependency_available = backend.dependency_available
        self._probe = AiConnectionTestOwner(
            tester=gateway.test_connection,
            emit=self._post_probe_result,
        )
        self.destroyed.connect(self._on_destroyed)

    # -- projection ---------------------------------------------------------

    @property
    def closed(self) -> bool:
        return self._closed

    def status(self) -> AiProviderStatus:
        return self.gateway.status()

    def provider_config(self) -> AiProviderConfig:
        """The non-secret configuration currently stored for this application.

        It is the only value an edit task freezes about its destination: the API
        key stays in the credential store and is never read, copied or compared
        here. A damaged settings document reads as "not configured".
        """

        if self._closed:
            return AiProviderConfig()
        return self.gateway.config()

    @property
    def messages(self) -> tuple[AiConversationMessage, ...]:
        return self._conversation.messages

    @property
    def can_send(self) -> bool:
        return not self._closed and self._conversation.can_send

    @property
    def can_cancel(self) -> bool:
        return not self._closed and self._conversation.can_cancel

    @property
    def can_retry(self) -> bool:
        return not self._closed and self._conversation.can_retry

    @property
    def retry_context(self) -> AiAssetContextSnapshot | None:
        """The frozen context a retry would resend (see ``can_retry``)."""

        if self._closed:
            return None
        return self._conversation.retry_context

    @property
    def candidate_status(self) -> AiCandidateStatus:
        return self.candidates.status

    @property
    def edit_task(self) -> AiEditTaskOwner:
        """The one Edit-mode task session of this tab."""

        return self.edits

    @property
    def analysis_status(self) -> AiVisualStatus:
        return self.analyses.status

    @property
    def sampling_available(self) -> bool:
        """Whether this tab can decode authorized frames at all."""

        return not self._closed and self._sampler is not None

    @property
    def sampling(self) -> bool:
        return not self._closed and (
            self._sampler is not None and self._sampler.running
        )

    @property
    def probing(self) -> bool:
        return not self._closed and self._probe.running

    # -- intents ------------------------------------------------------------

    def send(
        self,
        text: str,
        *,
        asset_context: object | None = None,
    ) -> str:
        return self._conversation.send(text, asset_context=asset_context)

    def cancel(self) -> bool:
        return self._conversation.cancel()

    def retry(self) -> str:
        return self._conversation.retry()

    def present_candidate(
        self, plan: AiCandidatePlan | AiIncrementalPlan
    ) -> AiCandidateStatus:
        return self.candidates.present(plan)

    def refresh_candidate(
        self, snapshot: AiCandidateSnapshot
    ) -> AiCandidateStatus:
        return self.candidates.refresh(snapshot=snapshot)

    def invalidate_candidate(
        self, code: AiCandidateErrorCode
    ) -> AiCandidateStatus:
        return self.candidates.invalidate(code)

    def reject_candidate(self) -> AiCandidateStatus:
        return self.candidates.reject()

    def begin_apply_candidate(self, candidate_id: str) -> AiCandidateErrorCode | None:
        return self.candidates.begin_apply(candidate_id)

    def mark_candidate_applied(self, candidate_id: str) -> AiCandidateStatus:
        return self.candidates.mark_applied(candidate_id)

    def mark_candidate_apply_failed(
        self, code: AiCandidateErrorCode
    ) -> AiCandidateStatus:
        return self.candidates.mark_apply_failed(code)

    def bind_frame_observer(self, observer: object) -> None:
        """Bind the media representative-frame port of this tab.

        The media owner stays the only decoder: this session only subscribes to
        exact frozen frames and marshals one terminal result to the GUI thread.
        """

        if self._sampler is not None:
            raise RuntimeError("the frame observer is already bound")
        self._sampler = AiVisualFrameSampler(
            observer=observer,
            emit=self._post_samples,
        )
        self._scene_sampler = AiSceneProbeSampler(
            observer=observer,
            emit=self._post_scene_probes,
        )

    def start_sampling(self, plan: AiVisualSamplingPlan) -> bool:
        if self._closed or self._sampler is None:
            return False
        return self._sampler.start(plan)

    def cancel_sampling(self) -> None:
        if self._sampler is not None:
            self._sampler.cancel()

    def start_scene_probe(self, plan: AiSceneProbePlan) -> bool:
        """Decode the tiny probe stills of one local scene pre-analysis."""

        if self._closed or self._scene_sampler is None:
            return False
        return self._scene_sampler.start(plan)

    def cancel_scene_probe(self) -> None:
        if self._scene_sampler is not None:
            self._scene_sampler.cancel()

    @property
    def scene_probing(self) -> bool:
        return not self._closed and (
            self._scene_sampler is not None and self._scene_sampler.running
        )

    @property
    def speech_running(self) -> bool:
        return not self._closed and (
            self._speech_job.running or self._transcription_job.running
        )

    @property
    def speech_model_downloading(self) -> bool:
        return not self._closed and self._model_job.running

    def _model_root(self) -> Path | None:
        """The model directory this tab reads, resolved now (never assumed)."""

        if self._speech_model_root is None:
            return default_speech_model_root()
        return self._speech_model_root()

    @property
    def speech_model_id(self) -> str:
        return self._speech_model_id

    @property
    def speech_default_model_id(self) -> str:
        return self._speech_default_model_id

    @property
    def speech_catalogue(self) -> tuple[SpeechModel, ...]:
        return self._speech_catalogue

    def select_speech_model(self, model_id: str) -> AiLocalAsrProjection:
        """Choose which pinned model the next transcription would run."""

        self._speech_model_id = model_id
        self._speech_model_failure = None
        return self.speech_model()

    def speech_model(self) -> AiLocalAsrProjection:
        """The current install state of the selected model, for the review."""

        projection = self.speech_model_for(self._speech_model_id)
        self._speech_model_projection = projection
        return projection

    def speech_model_for(self, model_id: str) -> AiLocalAsrProjection:
        """One model's install state in *this* tab's model directory.

        The review must never ask the environment a second time: the directory,
        the catalogue and the dependency answer are the ones this session runs
        with, so a review can only promise what a confirmed task could do.
        """

        projection = local_asr_projection(
            model_id,
            root=self._model_root(),
            dependency_available=self._speech_dependency_available,
            catalogue=self._speech_catalogue,
        )
        return projection

    def start_speech_model_download(self, model_id: str) -> bool:
        """Install one model because the user explicitly asked for it."""

        projection = self.select_speech_model(model_id)
        if not projection.dependency_available:
            self._speech_model_failure = "dependency"
            return False
        if projection.ready:
            return False
        self._speech_model_fraction = 0.0
        self._speech_model_failure = None
        return self._model_job.start(projection.model)

    def cancel_speech_model_download(self) -> None:
        self._model_job.cancel()

    def start_speech(
        self,
        asset: AiVoiceoverAsset,
        selection: AiTranscriptSelection,
        edit_rate: object,
    ) -> bool:
        """Start the local evidence step of one confirmed voice-over task.

        The transcript source decides the job: a user's SRT file is read by the
        evidence job, a local transcription runs the installed model first. The
        result type and the pause measurement are the same either way.
        """

        if self._closed:
            return False
        if selection.source is AiTranscriptSource.LOCAL_ASR:
            return self._transcription_job.start(
                asset=asset,
                selection=selection,
                edit_rate=edit_rate,
            )
        return self._speech_job.start(
            asset=asset,
            selection=selection,
            edit_rate=edit_rate,
        )

    def cancel_speech(self) -> None:
        self._speech_job.cancel()
        self._transcription_job.cancel()

    def _post_speech_model(self, result: object) -> None:
        """Marshal one install report; a retired tab publishes nothing."""

        if self._closed:
            return
        if isinstance(result, SpeechModelDownloadProgress):
            self._speech_model_fraction = result.fraction
        try:
            self.speech_model_posted.emit(result)
        except RuntimeError:
            self._closed = True
            self._model_job.close()

    def _post_speech(self, result: object) -> None:
        """Marshal one local evidence result; a retired tab publishes nothing."""

        if self._closed:
            return
        try:
            self.speech_posted.emit(result)
        except RuntimeError:
            self._closed = True
            self._speech_job.close()

    def present_analysis(self, analysis: AiVisualAnalysis) -> AiVisualStatus:
        return self.analyses.present(analysis)

    def add_analysis_supplement(
        self, supplement: AiVisualSupplement
    ) -> AiVisualStatus:
        return self.analyses.add_supplement(supplement)

    def refresh_analysis(
        self, snapshot: AiCandidateSnapshot
    ) -> AiVisualStatus:
        return self.analyses.refresh(snapshot=snapshot)

    def invalidate_analysis(self, code: AiVisualErrorCode) -> AiVisualStatus:
        return self.analyses.invalidate(code)

    def clear_analysis(self) -> AiVisualStatus:
        return self.analyses.clear()

    def start_probe(self) -> bool:
        return self._probe.start()

    def save_settings(
        self,
        config: AiProviderConfig,
        *,
        api_key: str | None = None,
    ) -> AiProviderStatus:
        """Persist configuration and a new key as one fail-closed change."""

        return self.gateway.save_settings(config, api_key=api_key)

    def delete_api_key(self) -> AiProviderStatus:
        return self.gateway.delete_api_key()

    def shutdown(self) -> None:
        """Close the conversation so no late event can reach this tab."""

        if self._closed:
            return
        self._closed = True
        self._conversation.close()
        self._probe.close()
        self.candidates.close()
        self.edits.close()
        self.analyses.close()
        if self._sampler is not None:
            self._sampler.close()
        if self._scene_sampler is not None:
            self._scene_sampler.close()
        self._speech_job.close()
        self._transcription_job.close()
        self._model_job.close()

    def _on_destroyed(self) -> None:
        # A destroyed tab also ends its conversation: the worker must not raise
        # into a deleted Qt signal source.
        self.shutdown()

    def _post_event(self, event: object) -> None:
        """Marshal one provider event; a retired tab publishes nothing."""

        if self._closed:
            return
        try:
            self.event_posted.emit(event)
        except RuntimeError:
            self._closed = True
            self._conversation.close()

    def _post_samples(self, result: object) -> None:
        """Marshal one sampler result; a retired tab publishes nothing."""

        if self._closed:
            return
        try:
            self.samples_posted.emit(result)
        except RuntimeError:
            self._closed = True
            self.analyses.close()
            if self._sampler is not None:
                self._sampler.close()
            if self._scene_sampler is not None:
                self._scene_sampler.close()

    def _post_scene_probes(self, result: object) -> None:
        """Marshal one local pre-probe result; nothing leaves the device."""

        if self._closed:
            return
        try:
            self.scene_probes_posted.emit(result)
        except RuntimeError:
            self._closed = True
            if self._scene_sampler is not None:
                self._scene_sampler.close()

    def _post_probe_result(self, failure: object) -> None:
        if self._closed:
            return
        try:
            self.probe_finished.emit(failure)
        except RuntimeError:
            self._closed = True
            self._probe.close()


class _AssistantSettingsView(QWidget):
    """Provider, authentication, model, endpoint and API-key settings page.

    The page collects intent only: saving, deleting and probing are performed
    by the panel through the gateway, so this widget never holds a secret.
    """

    back_requested = Signal()
    save_requested = Signal()
    delete_key_requested = Signal()
    test_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-assistant-ai-settings")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("movix-assistant-ai-settings-scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("movix-assistant-ai-settings-content")
        self.content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll)
        layout = QVBoxLayout(self.content)
        layout.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        self.back_button = QToolButton(self)
        self.back_button.setObjectName("movix-assistant-ai-settings-back")
        self.back_button.setText(self.tr("Back to conversation"))
        self.back_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        self.back_button.setAutoRaise(True)
        self.back_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.back_button.clicked.connect(self.back_requested.emit)
        self.heading = QLabel(self.tr("AI settings"), self)
        self.heading.setObjectName("movix-assistant-ai-heading")
        heading_row = QHBoxLayout()
        heading_row.setContentsMargins(0, 0, 0, 0)
        heading_row.setSpacing(6)
        heading_row.addWidget(self.back_button)
        heading_row.addStretch(1)
        layout.addLayout(heading_row)
        layout.addWidget(self.heading)

        self.provider_label = QLabel(self.tr("Provider"), self)
        self.provider = QComboBox(self)
        self.provider.setObjectName("movix-assistant-ai-provider")
        self.provider.addItem(self.tr("Custom (OpenAI-compatible)"), "custom")
        for preset in AI_PROVIDER_PRESETS:
            self.provider.addItem(preset.name, preset.identity)
        self.provider.setAccessibleName(self.tr("Provider"))

        self.auth_label = QLabel(self.tr("Authentication"), self)
        self.auth_mode = QComboBox(self)
        self.auth_mode.setObjectName("movix-assistant-ai-auth-mode")
        self.auth_mode.addItem(
            self.tr("API key"),
            AiAuthMode.API_KEY.value,
        )
        self.auth_mode.setAccessibleName(self.tr("Authentication"))
        # There is only one authentication method. Keep it out of the form
        # instead of presenting it as a second provider choice.
        self.auth_label.hide()
        self.auth_mode.hide()

        self.provider_hint = QLabel(self)
        self.provider_hint.setObjectName("movix-assistant-ai-provider-hint")
        self.provider_hint.setWordWrap(True)
        self.advanced_button = QToolButton(self)
        self.advanced_button.setObjectName("movix-assistant-ai-advanced")
        self.advanced_button.setText(self.tr("Advanced settings"))
        self.advanced_button.setCheckable(True)
        self.advanced_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.advanced = QWidget(self)
        self.advanced.setObjectName("movix-assistant-ai-advanced-fields")
        self.advanced.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground, True,
        )
        self.advanced.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum,
        )
        advanced_layout = QVBoxLayout(self.advanced)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(6)
        self.advanced_button.toggled.connect(self._show_advanced)

        self.model_label = QLabel(self.tr("Default model"), self)
        self.model = QComboBox(self)
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setObjectName("movix-assistant-ai-model")
        self.model.lineEdit().setPlaceholderText(
            self.tr("Search or enter a model")
        )
        self.model.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.model.completer().setCaseSensitivity(
            Qt.CaseSensitivity.CaseInsensitive
        )
        self.model.completer().setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion
        )
        self.model.setAccessibleName(self.tr("Default model"))

        # The image model is a separate, explicit choice in the same settings
        # owner. Movix never infers image support from a model name and never
        # swaps the chat model for an image request.
        self.vision_model_label = QLabel(self.tr("Image model"), self)
        self.vision_model = QComboBox(self)
        self.vision_model.setEditable(True)
        self.vision_model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.vision_model.setObjectName("movix-assistant-ai-vision-model")
        self.vision_model.lineEdit().setPlaceholderText(
            self.tr("Model that accepts image input")
        )
        self.vision_model.completer().setFilterMode(
            Qt.MatchFlag.MatchContains
        )
        self.vision_model.completer().setCaseSensitivity(
            Qt.CaseSensitivity.CaseInsensitive
        )
        self.vision_model.setAccessibleName(self.tr("Image model"))
        self.vision_model_hint = QLabel(
            self.tr("Leave empty to disable frame analysis."),
            self,
        )
        self.vision_model_hint.setObjectName(
            "movix-assistant-ai-vision-model-hint"
        )
        self.vision_model_hint.setWordWrap(True)

        self.endpoint_label = QLabel(self.tr("Endpoint"), self)
        self.endpoint = QLineEdit(self)
        self.endpoint.setObjectName("movix-assistant-ai-endpoint")
        self.endpoint.setPlaceholderText(
            self.tr("https://api.openai.com/v1")
        )
        self.endpoint.setAccessibleName(self.tr("Endpoint"))

        self.api_key_label = QLabel(self.tr("API key"), self)
        self.api_key = QLineEdit(self)
        self.api_key.setObjectName("movix-assistant-ai-api-key")
        self.api_key.setEchoMode(_PASSWORD_ECHO)
        self.api_key.setPlaceholderText(self.tr("Paste a key to save it"))
        self.api_key.setAccessibleName(self.tr("API key"))
        self.key_visibility = QToolButton(self)
        self.key_visibility.setObjectName(
            "movix-assistant-ai-api-key-visibility"
        )
        self.key_visibility.setAutoRaise(True)
        self.key_visibility.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.key_visibility.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        self.key_visibility.clicked.connect(self.toggle_key_visibility)
        key_row = QHBoxLayout()
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(6)
        key_row.addWidget(self.api_key, 1)
        key_row.addWidget(self.key_visibility)

        self.key_status = QLabel(self)
        self.key_status.setObjectName("movix-assistant-ai-key-status")
        self.key_status.setWordWrap(True)

        self.feedback = QLabel(self)
        self.feedback.setObjectName("movix-assistant-ai-feedback")
        self.feedback.setWordWrap(True)

        self.save_button = QPushButton(self.tr("Save"), self)
        self.save_button.setObjectName("movix-assistant-ai-save")
        self.save_button.setProperty("movixAction", "primary")
        self.save_button.clicked.connect(self.save_requested.emit)
        self.delete_button = QPushButton(self.tr("Delete key"), self)
        self.delete_button.setObjectName("movix-assistant-ai-delete-key")
        self.delete_button.clicked.connect(self.delete_key_requested.emit)
        self.test_button = QPushButton(self.tr("Test connection"), self)
        self.test_button.setObjectName("movix-assistant-ai-test")
        self.test_button.clicked.connect(self.test_requested.emit)

        for widget in (
            self.provider_label,
            self.provider,
            self.provider_hint,
        ):
            widget.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed,
            )
            layout.addWidget(widget)
        layout.addWidget(self.model_label)
        layout.addWidget(self.model)
        layout.addWidget(self.vision_model_label)
        layout.addWidget(self.vision_model)
        layout.addWidget(self.vision_model_hint)
        layout.addWidget(self.advanced_button)
        for widget in (self.endpoint_label, self.endpoint):
            advanced_layout.addWidget(widget)
        layout.addWidget(self.advanced)
        layout.addWidget(self.api_key_label)
        layout.addLayout(key_row)
        layout.addWidget(self.key_status)
        layout.addWidget(self.feedback)
        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(6)
        button_row.addWidget(self.save_button)
        button_row.addWidget(self.delete_button)
        layout.addLayout(button_row)
        layout.addWidget(self.test_button)
        layout.addStretch(1)

        self._key_present = False
        self._busy = False
        self.set_key_present(False)
        self.set_key_visible(False)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        self._provider_changed()

    # -- projection ---------------------------------------------------------

    def load_config(
        self,
        config: AiProviderConfig,
        *,
        has_api_key: bool,
        key_problem: AiFailureCode | None = None,
    ) -> None:
        preset_id = "custom"
        for preset in AI_PROVIDER_PRESETS:
            if config.endpoint.rstrip("/") == preset.endpoint:
                preset_id = preset.identity
                break
        index = self.provider.findData(preset_id)
        if index >= 0:
            self.provider.setCurrentIndex(index)
        index = self.auth_mode.findData(config.auth_mode.value)
        if index >= 0:
            self.auth_mode.setCurrentIndex(index)
        self.model.setCurrentText(config.model)
        self.vision_model.setCurrentText(config.vision_model)
        self.endpoint.setText(config.endpoint)
        self.set_key_present(has_api_key, problem=key_problem)

    def _show_advanced(self, expanded: bool) -> None:
        self.advanced.setVisible(expanded)
        self.advanced_button.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )

    def _provider_changed(self) -> None:
        identity = self.provider.currentData()
        preset = next(
            (item for item in AI_PROVIDER_PRESETS
             if item.identity == identity), None,
        )
        self.model.clear()
        self.vision_model.clear()
        if preset is not None:
            self.model.addItems(preset.models)
            self.vision_model.addItems(preset.models)
        self.clear_api_key()
        self.set_key_visible(False)
        self.clear_feedback()
        # A different service has not acquired the saved key merely because
        # its preset was selected. The gateway validates binding on Save/Send.
        self.set_key_present(False)
        if preset is None:
            self.model.clear()
            self.vision_model.clear()
            self.endpoint.clear()
            self.provider_hint.setText(
                self.tr("Enter the model and endpoint for your service.")
            )
        else:
            self.model.setCurrentText(preset.models[0])
            self.endpoint.setText(preset.endpoint)
            self.provider_hint.setText(
                self.tr("Paste your API key to use the default model.")
                if identity != "opencode_go" else self.tr(
                    "OpenCode Go is intended for coding agents. Access from "
                    "this assistant depends on the service's client policy."
                )
            )
        self.advanced_button.setChecked(preset is None)
        self._show_advanced(preset is None)

    def focus_input(self) -> None:
        if self.advanced.isHidden():
            self.api_key.setFocus()
        else:
            self.model.setFocus()

    def config_from_form(self) -> AiProviderConfig:
        return AiProviderConfig(
            provider=AiProviderKind.API_KEY,
            auth_mode=AiAuthMode(self.auth_mode.currentData()),
            model=self.model.currentText().strip(),
            endpoint=self.endpoint.text().strip(),
            vision_model=self.vision_model.currentText().strip(),
        )

    def api_key_text(self) -> str:
        return self.api_key.text().strip()

    def clear_api_key(self) -> None:
        self.api_key.clear()

    def set_key_present(
        self,
        present: bool,
        *,
        problem: AiFailureCode | None = None,
    ) -> None:
        self._key_present = bool(present)
        if self._key_present and problem is AiFailureCode.CREDENTIAL_BINDING:
            # A stored record that belongs to another endpoint is still
            # deletable, but it is never described as usable here.
            text = self.tr(
                "The saved API key belongs to a different endpoint."
            )
        elif self._key_present:
            text = self.tr("An API key is saved for this provider.")
        else:
            text = self.tr("No API key is saved yet.")
        self.key_status.setText(text)
        self.delete_button.setEnabled(self._key_present and not self._busy)

    # -- API key visibility -------------------------------------------------

    def key_visible(self) -> bool:
        return self.api_key.echoMode() is QLineEdit.EchoMode.Normal

    def set_key_visible(self, visible: bool) -> None:
        self.api_key.setEchoMode(
            QLineEdit.EchoMode.Normal if visible else _PASSWORD_ECHO
        )
        text = self.tr("Hide") if visible else self.tr("Show")
        action = (
            self.tr("Hide the API key")
            if visible
            else self.tr("Show the API key")
        )
        self.key_visibility.setText(text)
        self.key_visibility.setToolTip(action)
        self.key_visibility.setAccessibleName(action)

    def toggle_key_visibility(self) -> None:
        self.set_key_visible(not self.key_visible())

    # -- feedback -----------------------------------------------------------

    def show_feedback(self, text: str, *, error: bool = False) -> None:
        self.feedback.setText(text)
        self.feedback.setProperty("assistantError", bool(error))
        style = self.feedback.style()
        style.unpolish(self.feedback)
        style.polish(self.feedback)

    def clear_feedback(self) -> None:
        self.show_feedback("")

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        self.save_button.setEnabled(not busy)
        self.test_button.setEnabled(not busy)
        self.delete_button.setEnabled(not busy and self._key_present)


class _AssistantMessageRow(QFrame):
    """One projected conversation turn.

    An assistant turn can also show what the request behind it actually read.
    The footnote is collapsed by default, so it never competes with the answer,
    and it exists only when the panel recorded that request's footprint.
    """

    def __init__(
        self,
        message: AiConversationMessage,
        parent: QWidget | None = None,
        *,
        footprint: tuple[str, ...] = (),
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-assistant-message-row")
        self.setFrameShape(QFrame.Shape.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.bubble = QLabel(self)
        self.bubble.setObjectName("movix-assistant-message")
        self.bubble.setWordWrap(True)
        self.bubble.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.bubble.setProperty(
            "assistantRole",
            "user" if message.role is AiMessageRole.USER else "assistant",
        )
        self.state = QLabel(self)
        self.state.setObjectName("movix-assistant-message-state")
        self.state.setWordWrap(True)
        layout.addWidget(self.bubble)
        layout.addWidget(self.state)
        self.footprint_toggle: QToolButton | None = None
        self.footprint_label: QLabel | None = None
        if footprint and message.is_assistant:
            self.footprint_toggle = QToolButton(self)
            self.footprint_toggle.setObjectName(
                "movix-assistant-message-footprint-toggle"
            )
            self.footprint_toggle.setText(self.tr("What this request read"))
            self.footprint_toggle.setAccessibleName(
                self.tr("What this request read")
            )
            self.footprint_toggle.setCheckable(True)
            self.footprint_toggle.setArrowType(Qt.ArrowType.RightArrow)
            self.footprint_toggle.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            )
            self.footprint_label = QLabel(chr(10).join(footprint), self)
            self.footprint_label.setObjectName(
                "movix-assistant-message-footprint"
            )
            self.footprint_label.setWordWrap(True)
            self.footprint_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            self.footprint_label.setVisible(False)
            self.footprint_toggle.toggled.connect(self._show_footprint)
            layout.addWidget(self.footprint_toggle)
            layout.addWidget(self.footprint_label)
        self.update_message(message, state_text="")

    def _show_footprint(self, expanded: bool) -> None:
        if self.footprint_label is None or self.footprint_toggle is None:
            return
        self.footprint_label.setVisible(expanded)
        self.footprint_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )

    def update_message(
        self,
        message: AiConversationMessage,
        *,
        state_text: str,
    ) -> None:
        if self.bubble.text() != message.text:
            self.bubble.setText(message.text)
        self.state.setText(state_text)
        self.state.setVisible(bool(state_text))
        self.state.setProperty(
            "assistantError",
            message.state is AiMessageState.FAILED,
        )
        style = self.state.style()
        style.unpolish(self.state)
        style.polish(self.state)


_ASSISTANT_CONTEXT = "_AssistantAiSession"

# One table owns the wording of every provider outcome, so a failure token can
# never reach the user as an internal identifier.
_PROVIDER_PROBLEM_MESSAGES: dict[AiFailureCode, str] = {
    AiFailureCode.NOT_CONFIGURED: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Choose a provider, model, endpoint and API key in AI settings first.",
    ),
    AiFailureCode.INVALID_CONFIG: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The provider settings are incomplete.",
    ),
    AiFailureCode.MISSING_API_KEY: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "No API key is saved for this provider yet.",
    ),
    AiFailureCode.CREDENTIAL_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The saved API key cannot be used on this system.",
    ),
    AiFailureCode.CREDENTIAL_WRITE: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The API key could not be saved on this system.",
    ),
    AiFailureCode.CREDENTIAL_BINDING: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The saved API key belongs to a different endpoint.",
    ),
    AiFailureCode.CREDENTIAL_DELETE: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The saved API key could not be removed.",
    ),
    AiFailureCode.AUTHENTICATION: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The provider rejected the API key.",
    ),
    AiFailureCode.NETWORK: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The provider could not be reached.",
    ),
    AiFailureCode.TIMEOUT: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The provider did not answer in time.",
    ),
    AiFailureCode.CANCELLED: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The request was cancelled.",
    ),
    AiFailureCode.INVALID_RESPONSE: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The provider sent a response this build cannot read.",
    ),
    AiFailureCode.PROVIDER: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The provider reported an error.",
    ),
    AiFailureCode.UNSUPPORTED: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "This provider is not available in this build.",
    ),
}

_CONVERSATION_ERROR_MESSAGES: dict[AiConversationErrorCode, str] = {
    AiConversationErrorCode.EMPTY_MESSAGE: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Type a message before sending.",
    ),
    AiConversationErrorCode.BUSY: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "A request is already running.",
    ),
    AiConversationErrorCode.CLOSED: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "This assistant session is closed.",
    ),
    AiConversationErrorCode.NOTHING_TO_RETRY: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "There is no failed request to retry.",
    ),
    AiConversationErrorCode.PROVIDER_UNAVAILABLE: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "The provider settings are incomplete.",
    ),
}

_CONTEXT_ERROR_MESSAGES: dict[AiAssetContextErrorCode, str] = {
    AiAssetContextErrorCode.SELECTION_EMPTY: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Select at least one asset in the Media Panel, or choose No assets.",
    ),
    AiAssetContextErrorCode.PROJECT_EMPTY: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "This project has no assets to include.",
    ),
    AiAssetContextErrorCode.BUDGET_EXCEEDED: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Narrow the asset scope before sending.",
    ),
}

_CONTEXT_BUDGET_COUNT = QT_TRANSLATE_NOOP(
    "_AssistantAiSession",
    "This request would include {count} assets; one request carries at most "
    "{limit}. Narrow the scope.",
)

_CONTEXT_BUDGET_SIZE = QT_TRANSLATE_NOOP(
    "_AssistantAiSession",
    "The authorized metadata is too large for one request ({size} characters; "
    "limit {limit}). Narrow the scope or shorten notes.",
)

_STREAM_STATUS_MESSAGES = {
    "connecting": QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Waiting for the provider…",
    ),
    "streaming": QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Streaming the response…",
    ),
}

_MESSAGE_STATE_MESSAGES = {
    AiMessageState.WAITING: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Waiting for the provider…",
    ),
    AiMessageState.CANCELLED: QT_TRANSLATE_NOOP(
        "_AssistantAiSession",
        "Cancelled.",
    ),
}


def _translate(source: str) -> str:
    return QCoreApplication.translate(_ASSISTANT_CONTEXT, source)


def provider_problem_text(code: AiFailureCode) -> str:
    """Return the translated explanation of one provider failure token."""

    source = _PROVIDER_PROBLEM_MESSAGES.get(code)
    if source is None:
        source = _PROVIDER_PROBLEM_MESSAGES[AiFailureCode.PROVIDER]
    return _translate(source)


def failure_text(failure: AiFailure | None) -> str:
    """Return one translated sentence for a failed request."""

    if failure is None:
        return provider_problem_text(AiFailureCode.PROVIDER)
    return provider_problem_text(failure.code)


def conversation_error_text(error: AiConversationError) -> str:
    """Return translated copy for one rejected Assistant intent."""

    source = _CONVERSATION_ERROR_MESSAGES.get(error.code)
    if source is None:
        source = _CONVERSATION_ERROR_MESSAGES[
            AiConversationErrorCode.PROVIDER_UNAVAILABLE
        ]
    return _translate(source)


def asset_context_error_text(error: AiAssetContextError) -> str:
    """Return translated copy for one refused Asset read scope."""

    source = _CONTEXT_ERROR_MESSAGES.get(error.code)
    if source is None:
        source = _CONTEXT_ERROR_MESSAGES[
            AiAssetContextErrorCode.SELECTION_EMPTY
        ]
    text = _translate(source)
    if error.code is AiAssetContextErrorCode.BUDGET_EXCEEDED:
        if error.size:
            return _translate(_CONTEXT_BUDGET_SIZE).format(
                size=error.size,
                limit=error.limit,
            )
        return _translate(_CONTEXT_BUDGET_COUNT).format(
            count=error.asset_count,
            limit=error.limit,
        )
    return text


def candidate_error_text(error: AiCandidateError) -> str:
    """Localized explanation of one typed candidate refusal."""

    code = error.code
    if code is AiCandidateErrorCode.TARGET_SEQUENCE_NOT_EMPTY:
        return _translate(
            "The target Sequence already has content. Choose or create an "
            "empty Sequence; this rough cut never clears or overwrites it."
        )
    if code is AiCandidateErrorCode.TARGET_TRACK_UNAVAILABLE:
        return _translate(
            "A rough cut needs an empty video track or an empty Sequence. "
            "Select an empty Sequence and try again."
        )
    if code is AiCandidateErrorCode.UNAUTHORIZED_ASSET:
        return _translate(
            "The plan uses assets that were not authorized for this request. "
            "Generate a new plan from the authorized assets."
        )
    if code is AiCandidateErrorCode.UNKNOWN_ASSET:
        return _translate(
            "The plan refers to an asset that is not in this Project."
        )
    if code is AiCandidateErrorCode.UNKNOWN_STREAM:
        return _translate(
            "The plan refers to a stream that is not a confirmed stream of "
            "that asset."
        )
    if code is AiCandidateErrorCode.UNSUPPORTED_MEDIA:
        return _translate(
            "The authorized assets do not include a usable video stream for "
            "this rough cut."
        )
    if code is AiCandidateErrorCode.CUT_NOT_ON_PAUSE:
        return _translate(
            "The plan cuts in the middle of a spoken line. A voice-over cut "
            "may only start and end inside a measured pause; generate a new "
            "plan and keep whole sentences."
        )
    if code is AiCandidateErrorCode.VOICEOVER_EVIDENCE_INVALID:
        return _translate(
            "The plan does not describe the take whose transcript and pauses "
            "were measured. Generate a new plan from the authorized take."
        )
    if code in (
        AiCandidateErrorCode.RANGE_NOT_ALIGNED,
        AiCandidateErrorCode.ILLEGAL_RANGE,
        AiCandidateErrorCode.RANGE_OUT_OF_BOUNDS,
    ):
        return _translate(
            "The plan contains an illegal source range: ranges must be "
            "positive, frame aligned and inside the media."
        )
    if code is AiCandidateErrorCode.MEDIA_DISPLAY_UNKNOWN:
        return _translate(
            "The source picture size of one asset cannot be confirmed, so the "
            "clip composition cannot be resolved."
        )
    if code in (
        AiCandidateErrorCode.RESPONSE_MISSING,
        AiCandidateErrorCode.RESPONSE_AMBIGUOUS,
        AiCandidateErrorCode.RESPONSE_UNREADABLE,
        AiCandidateErrorCode.SCHEMA_MISMATCH,
        AiCandidateErrorCode.UNKNOWN_FIELD,
        AiCandidateErrorCode.MISSING_FIELD,
        AiCandidateErrorCode.FIELD_TYPE,
        AiCandidateErrorCode.SEGMENT_LIMIT,
        AiCandidateErrorCode.SEGMENT_EMPTY,
        AiCandidateErrorCode.NOTE_TOO_LONG,
    ):
        return _translate(
            "The provider did not return a valid rough-cut plan. Nothing was "
            "applied. Retry the same request or regenerate from the current "
            "Project."
        )
    if code is AiCandidateErrorCode.STALE:
        return _translate(
            "This candidate no longer matches the current Project. Generate a "
            "new one from the current Project."
        )
    if code is AiCandidateErrorCode.APPLIED:
        return _translate("This candidate was already applied.")
    if code is AiCandidateErrorCode.REJECTED:
        return _translate("This candidate was rejected.")
    if code is AiCandidateErrorCode.CLOSED:
        return _translate("This assistant session is closed.")
    if code is AiCandidateErrorCode.TARGET_SEQUENCE_EMPTY:
        return _translate(
            "This timeline is empty. Use Rough cut to build a first pass from "
            "authorized assets."
        )
    if code is AiCandidateErrorCode.TARGET_TRACK_LOCKED:
        return _translate(
            "The timeline track is locked. Unlock it and try again; nothing "
            "was generated or applied."
        )
    if code in (
        AiCandidateErrorCode.UNKNOWN_CLIP,
        AiCandidateErrorCode.CLIP_RANGE_MISMATCH,
    ):
        return _translate(
            "The plan refers to a clip state that no longer matches this "
            "timeline. Generate a new plan from the current timeline."
        )
    if code is AiCandidateErrorCode.UNAUTHORIZED_CLIP:
        return _translate(
            "The plan changes a clip that was not authorized for this request."
        )
    if code is AiCandidateErrorCode.TRACK_MISMATCH:
        return _translate(
            "The plan names a track that does not own that clip or was not "
            "authorized."
        )
    if code in (
        AiCandidateErrorCode.UNKNOWN_OPERATION,
        AiCandidateErrorCode.OPERATION_EMPTY,
        AiCandidateErrorCode.OPERATION_LIMIT,
        AiCandidateErrorCode.DUPLICATE_OPERATION,
        AiCandidateErrorCode.OPERATION_CONFLICT,
        AiCandidateErrorCode.UNKNOWN_DEPENDENCY,
        AiCandidateErrorCode.DEPENDENCY_ORDER,
        AiCandidateErrorCode.ILLEGAL_OPERATION,
        AiCandidateErrorCode.ILLEGAL_LAYOUT,
        AiCandidateErrorCode.UNSUPPORTED_OPERATION,
    ):
        return _translate(
            "The plan is not a legal set of timeline operations (conflicting, "
            "unsupported, out of order or overlapping). Nothing was applied."
        )
    if code is AiCandidateErrorCode.TRANSITION_UNVERIFIED:
        return _translate(
            "This edit adds a transition that current media cannot prove. "
            "Nothing was written. Check that both Clips still see their "
            "media, or shorten the transition and send the message again."
        )
    if code is AiCandidateErrorCode.AUTHORIZATION_MISMATCH:
        return _translate(
            "The answer does not belong to the authorized timeline snapshot. "
            "Generate a new plan from the current timeline."
        )
    if code is AiCandidateErrorCode.TIMELINE_CONTEXT_LIMIT:
        return _translate(
            "This timeline is too large to authorize in one request. Select "
            "fewer assets or edit it manually."
        )
    return _translate("The rough cut could not be generated or applied.")


def stream_status_text(event: AiStreamEvent) -> str:
    """Return translated copy for a non-terminal provider status token."""

    if event.kind is AiStreamEventKind.REQUEST_STARTED:
        source = _STREAM_STATUS_MESSAGES["connecting"]
    else:
        source = _STREAM_STATUS_MESSAGES["streaming"]
    return _translate(source)


def message_state_text(message: AiConversationMessage) -> str:
    """Return the translated state line of one assistant message."""

    if message.role is AiMessageRole.USER:
        return ""
    if message.state is AiMessageState.FAILED:
        return failure_text(message.failure)
    source = _MESSAGE_STATE_MESSAGES.get(message.state)
    return "" if source is None else _translate(source)


__all__ = ()
