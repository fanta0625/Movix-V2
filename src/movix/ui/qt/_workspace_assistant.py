"""Private Workspace assistant presentation: entry, window and sidebar host.

The assistant owns one session-local draft, one set of local writing
suggestions, one read scope over the tab's already-imported Assets, one AI
conversation and one Edit-mode task per tab. Suggestions only fill that draft.
The visible Chat/Edit mode decides what Send does: in Chat it sends a read-only
message, in Edit it opens one reviewed task instead of sending anything, and
that review is the only place an edit request becomes a provider request and a
Timeline write. One confirmation therefore covers the generation *and* the
write: the panel applies the validated candidate through the one editing
transaction instead of asking for a second click. A chat message is still never
treated as an editing command, and the text of a message never switches the
routing. The read scope attaches only metadata of
Assets the user authorized for that one request: it never uploads media, never
infers an authorization from Timeline clips or the playhead, and never writes to
the Project.

Conversation state belongs to this tab's panel: switching tabs never mixes
messages or streaming text, closing a tab shuts the conversation down so a late
provider event cannot revive a message, and nothing here touches Project,
history, dirty, revision, selection, playhead, media state, recovery or Export.
Neither the presentation nor the conversation is persisted.

One panel instance is reused for both presentations. Moving between the
floating window and the left sidebar therefore keeps the draft, the messages,
the scroll position and every control state. The same module owns the one
floating entry of a tab, its non-modal window and the sidebar host that moves
the panel between them.
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Callable

from PySide6.QtCore import (
    QT_TRANSLATE_NOOP,
    QCoreApplication,
    QEvent,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QResizeEvent,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QStyle,
    QStyleOption,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from movix.app._ai_asset_context import (
    AiAssetContextError,
    AiAssetContextErrorCode,
    AiAssetContextScope,
    AiAssetContextSnapshot,
    build_asset_context_snapshot,
)
from movix.app._ai_conversation import (
    AiConversationError,
    AiConversationErrorCode,
    AiConversationMessage,
    AiMessageState,
)
from movix.app._ai_provider import (
    AI_PROVIDER_PRESETS,
    AiFailure,
    AiFailureCode,
    AiProviderConfigError,
    AiProviderSettingsFailureCode,
    AiProviderConfigError,
    AiProviderConfigErrorCode,
    AiProviderFailure,
    AiProviderGateway,
    AiProviderSettingsFailure,
    AiProviderStatus,
    AiStreamEvent,
    AiStreamEventKind,
)

from ._workspace_assistant_analysis import (
    _AssistantAnalysisView,
    _plan_text,
    analysis_error_text,
)
from ._workspace_assistant_edit import _AssistantEditTaskView
from ._workspace_assistant_ai import (
    AssistantSpeechBackend,
    _AssistantAiSession,
    _AssistantMessageRow,
    _AssistantSettingsView,
    asset_context_error_text,
    candidate_error_text,
    conversation_error_text,
    failure_text,
    message_state_text,
    provider_problem_text,
    stream_status_text,
)
from ._workspace_icons import _WorkspaceIcon, workspace_icon
from movix.app._ai_candidate_plan import (
    AiCandidateAudioPolicy,
    AiCandidateContext,
    AiCandidateError,
    AiCandidateErrorCode,
    AiCandidateKind,
    AiCandidatePlan,
    AiCandidateSnapshot,
    AiCandidateStatus,
    AiCandidateTarget,
    build_candidate_request_context,
    binding_matches_target,
    parse_candidate_response,
    resolve_candidate_target,
    review_candidate,
    same_candidate_authorization,
    validate_candidate_binding_against,
)
from movix.app._ai_chat_edit import (
    AiChatEditContext,
    AiChatEditLocalContext,
    AiChatEditOperationKind,
    AiChatEditOperationSummary,
    AiChatEditPlan,
    build_chat_edit_context,
    parse_chat_edit_response,
    resolve_chat_edit_target,
    review_chat_edit_candidate,
)
from movix.app._ai_edit_task import (
    AiAssistantMode,
    AiEditAudioPolicy,
    AiEditFailure,
    AiEditFailureStage,
    AiEditServiceTarget,
    AiEditTask,
    AiEditTaskError,
    AiEditTaskErrorCode,
    AiEditTaskPhase,
    AiEditTaskRequirements,
    AiEditTaskStep,
    compose_edit_request_text,
    plan_matches_authorization,
    service_target_from_config,
)
from pathlib import Path

from movix.core import CoreError, Time
from movix.app._ai_incremental_candidate import (
    AiIncrementalContext,
    AiIncrementalPlan,
    AiIncrementalTarget,
    build_incremental_request_context,
    parse_incremental_response,
    resolve_incremental_target,
    review_incremental_candidate,
)
from movix.app._ai_local_asr import (
    AiLocalAsrProjection,
    AiSpeechModelFailure,
    AiSpeechModelReady,
    AiSpeechTranscriptionStage,
    is_install_failure,
    local_asr_projection,
)
from movix.app._ai_voiceover import (
    AiSpeechEvidence,
    AiSpeechEvidenceFailure,
    AiTranscriptSelection,
    AiTranscriptSource,
    AiVoiceoverAsset,
    AiVoiceoverError,
    AiVoiceoverErrorCode,
    local_asr_selection,
    pause_detail_payload,
    resolve_voiceover_asset,
    srt_transcript_selection,
    transcript_window_payload,
)
from movix.media._speech_models import (
    DEFAULT_SPEECH_MODEL_ID,
    SpeechModelDownloadProgress,
)
from movix.app._ai_evidence_followup import (
    AiEvidenceCategory,
    AiEvidenceDelivery,
    AiEvidenceFollowupError,
    AiEvidenceFollowupErrorCode,
    AiEvidenceFollowupOwner,
    AiEvidenceIncompleteCode,
    AiEvidenceRequest,
    AiEvidenceRequestKind,
    AiEvidenceRound,
    AiEvidenceService,
    AiRevisionReason,
    evidence_binding,
    evidence_supplement,
    parse_followup_answer,
    revision_supplement,
)
from movix.app._ai_longform import (
    AiLongformBatch,
    AiLongformBatchKind,
    AiLongformError,
    AiLongformPlan,
    AiLongformRun,
    build_longform_context,
    build_longform_plan,
    parse_longform_response,
    validate_candidate_against_inspection,
)
from movix.app._ai_visual_analysis import (
    AiVisualAnalysis,
    AiVisualContext,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualRangeChoice,
    AiVisualSamplingPlan,
    AiVisualSamples,
    AiVisualStatus,
    build_local_visual_sampling_plan,
    build_supplement,
    build_visual_context,
    build_visual_sampling_plan,
    local_range_choices,
    parse_visual_analysis,
    refine_sampling_plan_with_scene_hints,
    scene_analysis_from,
    format_exact_seconds,
    scene_probe_plan_for_analysis,
    validate_sampling_against,
)


def _tr(source: str) -> str:
    """Translate one catalogue source in this module's panel context."""

    return QCoreApplication.translate("_WorkspaceAssistantPanel", source)


def _format_download_size(size_bytes: int) -> str:
    """One download size a review can state, never a rounded zero."""

    if size_bytes >= 1_000_000:
        return f"{round(size_bytes / 1_000_000, 1):g} MB"
    if size_bytes >= 1_000:
        return f"{round(size_bytes / 1_000, 1):g} kB"
    return f"{size_bytes} bytes"


#: Readable reasons of the closed local evidence failures. The token is the
#: stable code the runtime reports; the sentence is what the user reads.
_SPEECH_FAILURE_TEXT: tuple[tuple[str, str], ...] = (
    (
        "speech_transcription_dependency_missing",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The optional on-device speech dependency is not installed in this "
        "build.",
        ),
    ),
    (
        "speech_transcription_model_missing",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The speech model is not installed on this machine.",
        ),
    ),
    (
        "speech_transcription_model_unreadable",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The installed speech model could not be loaded; install it again.",
        ),
    ),
    (
        "speech_transcription_no_speech",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "No usable speech was recognized in this take.",
        ),
    ),
    (
        "speech_transcription_source_too_long",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "This take is longer than the bounded local transcription range.",
        ),
    ),
    (
        "speech_transcription_too_many_cues",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The recognized transcript has more lines than the cut can carry.",
        ),
    ),
    (
        "speech_transcription_failed",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The recognizer failed on this take.",
        ),
    ),
    (
        "speech_model_download_failed",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The model download did not complete.",
        ),
    ),
    (
        "speech_model_verify_failed",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The downloaded model did not match its pinned checksum.",
        ),
    ),
    (
        "speech_model_store_unavailable",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "No local application data directory is available for models.",
        ),
    ),
    (
        "speech_model_write_failed",
        QT_TRANSLATE_NOOP(
            "_WorkspaceAssistantPanel",
            "The model could not be written to this device.",
        ),
    ),
)


def speech_failure_text(code: str) -> str:
    """One readable sentence per closed local evidence failure code."""

    for token, source in _SPEECH_FAILURE_TEXT:
        if token == code:
            return _tr(source)
    return code


def speech_stage_text(stage: str) -> str:
    """One readable line per stage of a running local transcription."""

    return _tr(_SPEECH_STAGE_TEXT.get(stage, ""))


#: The three stages of a running transcription, as the user reads them.
_SPEECH_STAGE_TEXT: dict[str, str] = {
    "decoding_audio": QT_TRANSLATE_NOOP(
        "_WorkspaceAssistantPanel",
        "Decoding the take's own audio on this machine…",
    ),
    "loading_model": QT_TRANSLATE_NOOP(
        "_WorkspaceAssistantPanel",
        "Loading the installed speech model…",
    ),
    "recognizing_speech": QT_TRANSLATE_NOOP(
        "_WorkspaceAssistantPanel",
        "Recognizing the speech on this machine…",
    ),
}


class _AssistantPresentation(Enum):
    """Where the one assistant panel is currently projected."""

    HIDDEN = "hidden"
    WINDOW = "window"
    SIDEBAR = "sidebar"


#: Style-sheet property that marks the presentation touching the window frame.
_FLOATING_FRAME_PROPERTY = "assistantFloating"


class _WorkspaceAssistantPanel(QWidget):
    """The single assistant surface, shared by both presentations.

    The panel never decides where it lives; the host moves it and tells it how
    to label the presentation switch.
    """

    sidebar_requested = Signal()
    window_requested = Signal()
    collapse_requested = Signal()
    # One explicit rough-cut intent pair. Generating, previewing and applying
    # are separate user actions: an ordinary Send never becomes an edit, and a
    # generated candidate never touches the Project by itself.
    candidate_apply_requested = Signal(object)
    candidate_preview_requested = Signal(object)

    def __init__(
        self,
        ai_gateway: AiProviderGateway,
        parent: QWidget | None = None,
        *,
        speech_backend: AssistantSpeechBackend | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-assistant-panel")
        self.setMinimumWidth(0)
        self._presentation = _AssistantPresentation.SIDEBAR
        # One conversation session per tab. It is closed when this tab's
        # assistant is shut down, so a late provider event owns nothing.
        self.ai_session = _AssistantAiSession(
            ai_gateway, self, speech_backend=speech_backend
        )
        self.ai_session.event_posted.connect(self._on_ai_event)
        self.ai_session.probe_finished.connect(self._on_probe_finished)
        self.ai_session.samples_posted.connect(self._on_samples_posted)
        self.ai_session.scene_probes_posted.connect(self._on_scene_posted)
        self.ai_session.speech_posted.connect(self._on_speech_posted)
        self.ai_session.speech_model_posted.connect(
            self._on_speech_model_posted
        )
        self._ai_shutdown = False
        self._provider_status: AiProviderStatus | None = None
        self._message_rows: list[_AssistantMessageRow] = []
        #: One request footprint per request id, in arrival order. Session-only
        #: presentation memory of what this panel told the provider.
        self._request_footprints: dict[str, tuple[str, ...]] = {}
        self._request_footprint_order: list[str] = []
        self._last_event: AiStreamEvent | None = None
        self._feedback_text = ""
        # The composition root binds the two read-only sources this tab owns:
        # its Project and its Media Panel selection. The panel never infers an
        # authorization from Timeline clips, the playhead or the viewport.
        self._asset_context_project: Callable[[], object] | None = None
        self._asset_context_selection: (
            Callable[[], tuple[str, ...]] | None
        ) = None
        # The composition root binds this tab's candidate target resolver: the
        # panel never mints tab, Project, Sequence or revision identity itself.
        self._candidate_source: (
            Callable[[], AiCandidateSnapshot] | None
        ) = None
        # The composition root binds this tab's accepted interaction state so a
        # Chat edit message can name "the selected Clip" or "the playhead". The
        # panel never reads the Timeline itself.
        self._edit_context_source: (
            Callable[[], AiChatEditLocalContext | None] | None
        ) = None
        self._undo_available_source: Callable[[], bool] | None = None
        # The frozen request context of the running (or last failed) Chat edit
        # message, and the one Apply it may still produce.
        self._chat_edit_context: AiChatEditContext | None = None
        self._chat_apply_pending: str | None = None
        self._automatic_apply_chat_id: str | None = None
        # The frozen request context of the running (or last failed) rough-cut
        # generation. Retry resends exactly this; Regenerate builds a new one.
        # The incremental entry keeps its own frozen context so Retry can never
        # mix the two closed candidate formats.
        self._candidate_context: AiCandidateContext | None = None
        self._incremental_context: AiIncrementalContext | None = None
        self._candidate_kind: AiCandidateKind | None = None
        self._candidate_request_id: str | None = None
        self._candidate_failure: AiCandidateError | None = None
        self._candidate_retryable = False
        self._candidate_previewing = False
        # The authorized representative-frame analysis of this tab. The review
        # is a separate, explicit step: choosing it and confirming is what
        # authorizes encoding and sending frames, and nothing is sent before it.
        self._analysis_plan: AiVisualSamplingPlan | None = None
        self._analysis_context: AiVisualContext | None = None
        self._analysis_request_id: str | None = None
        self._analysis_request_is_local = False
        self._analysis_failure: AiVisualError | None = None
        # The provider's own failure of the analysis request, when that is what
        # ended it. It is shown as an explanation instead of being reported as
        # a local decoding problem.
        self._analysis_provider_failure: AiFailure | None = None
        self._analysis_retryable = False
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        # The local scene pre-probe of the current review. It only decodes tiny
        # stills and uploads nothing.
        self._analysis_scene_probing = False
        # ``_review_active`` is true only between a frozen review (whole-Asset
        # analysis or one local range) and the user's confirmation: the pre-send
        # review then owns the surface. After confirmation the frozen plan stays
        # only for a sampling retry.
        self._review_active = False
        # One Edit-mode task of this tab. It owns the mode routing, the frozen
        # inputs and the visible phase; the analysis and candidate steps stay
        # with their existing owners, and the panel is the only thing that
        # drives the sequence.
        self._task_plan: AiVisualSamplingPlan | None = None
        self._task_longform_plan: AiLongformPlan | None = None
        # The user's chosen timed transcript and the one take it describes. The
        # file path is local session state; the resolved take is re-derived from
        # the current Project every time the review is (re)built.
        self._task_transcript: AiTranscriptSelection | None = None
        self._task_voiceover: AiVoiceoverAsset | None = None
        self._task_speech_note = ""
        # On-device transcription state of this tab: which pinned model the
        # review would run, what its install state is, the stage a running
        # transcription reached, and the last typed install/read failure. All of
        # it is session state; the model files on disk are derived data.
        self._task_transcript_source = AiTranscriptSource.SRT_FILE
        self._transcript_model_id = (
            self.ai_session.speech_default_model_id
        )
        self._transcript_model_failure = ""
        self._task_speech_stage = ""
        self._task_plan_error = ""
        # One confirmed long-form run: successful batches are kept here and
        # Retry repeats only the failing batch with the frozen plan and budget.
        self._longform_run: AiLongformRun | None = None
        self._longform_batch: AiLongformBatch | None = None
        self._active_longform_batch: AiLongformBatch | None = None
        self._longform_context: AiVisualContext | None = None
        self._longform_request_id: str | None = None
        self._task_reuses_analysis = False
        self._task_owns_analysis = False
        self._task_generation = False
        self._task_detail = ""
        self._task_refusal: AiCandidateError | None = None
        self._task_updating = False
        # The task whose validated candidate is waiting for its one automatic
        # Apply in the next event-loop turn. Cancel, close, Stop or a stale
        # baseline drop it, so a late candidate can never commit.
        self._task_apply_pending: str | None = None
        # One Apply of this task's candidate is reserved: the commit itself
        # moves the Project revision, so the freshness re-check of that same
        # commit must not turn the task stale before it reports "applied". A
        # real later change is re-checked after the apply settles.
        self._task_applying = False
        # The task identity an automatic Apply is currently emitting for. The
        # Apply channel of this panel is a direct connection, so this value is
        # present exactly while that one call runs: the commit boundary can
        # tell an automatic write apart from a user's own Apply and prove that
        # the same task still holds the right to write.
        self._automatic_apply_task_id: str | None = None
        # The bounded, enumerated read-only evidence follow-up of this tab's
        # one confirmed task. It holds the round/request/frame/text budget and
        # the ledger; it never reads, sends or writes anything by itself.
        self._followup = AiEvidenceFollowupOwner()
        self._followup_round: AiEvidenceRound | None = None
        self._followup_frame_request: AiEvidenceRequest | None = None
        #: The frames requests of the open round that were not read yet. A round
        #: may legitimately carry two of them, so they are read one at a time and
        #: each one gets its own delivery or typed refusal.
        self._followup_frame_queue: list[AiEvidenceRequest] = []
        self._followup_round_note = ""
        self._followup_disclosure = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.header = QFrame(self)
        self.header.setObjectName("movix-assistant-header")
        self.header.setFixedHeight(36)
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(10, 0, 6, 0)
        header_layout.setSpacing(6)
        self.title = QLabel(self.tr("Movix Assistant"), self.header)
        self.title.setObjectName("movix-assistant-title")
        # The title bar is the drag surface; the label must not swallow the
        # pointer press that starts moving the floating window.
        self.title.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True,
        )
        # The header must not force a wide sidebar: the title yields first, so
        # the mode and collapse entries stay reachable at the minimum width.
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        # Only the floating presentation touches the rounded outer frame, so
        # the header rounds its own top corners there and stays square while
        # the same panel is a flush sidebar column.
        self.header.setProperty(_FLOATING_FRAME_PROPERTY, False)
        self.settings_button = QToolButton(self.header)
        self.settings_button.setObjectName(
            "movix-assistant-ai-settings-toggle"
        )
        self.settings_button.setAutoRaise(True)
        self.settings_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.settings_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        self.settings_button.setIcon(
            workspace_icon(_WorkspaceIcon.SETTINGS, self.palette())
        )
        self.settings_button.setIconSize(QSize(18, 18))
        self.settings_button.setFixedSize(26, 26)
        settings_label = self.tr("AI settings")
        self.settings_button.setToolTip(settings_label)
        self.settings_button.setStatusTip(settings_label)
        self.settings_button.setAccessibleName(settings_label)
        self.settings_button.clicked.connect(self.toggle_ai_settings)
        self.mode_button = QToolButton(self.header)
        self.mode_button.setObjectName("movix-assistant-mode-toggle")
        self.mode_button.setAutoRaise(True)
        self.mode_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.mode_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )
        self.mode_button.clicked.connect(self._request_mode_change)
        self.collapse_button = QToolButton(self.header)
        self.collapse_button.setObjectName("movix-assistant-collapse")
        # The same linear stroke as the rest of the header: a text glyph drew a
        # heavier mark than the settings entry next to it.
        self.collapse_button.setIcon(
            workspace_icon(_WorkspaceIcon.WINDOW_CLOSE, self.palette())
        )
        self.collapse_button.setIconSize(QSize(16, 16))
        self.collapse_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        self.collapse_button.setAutoRaise(True)
        self.collapse_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.collapse_button.setFixedSize(26, 26)
        self.collapse_button.clicked.connect(
            self.collapse_requested.emit
        )
        # The mode is the one routing control of this panel. All three choices
        # stay on screen as one segmented row, so the reader can see what the
        # panel can do without opening a closed combo; the composer below then
        # shows the consequence of the current choice.
        self.mode_select = QWidget(self.header)
        self.mode_select.setObjectName("movix-assistant-mode")
        self.mode_select.setAccessibleName(self.tr("Assistant mode"))
        self.mode_select.setProperty("assistantSegment", True)
        mode_layout = QHBoxLayout(self.mode_select)
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_layout.setSpacing(2)
        self._mode_value = AiAssistantMode.CHAT.value
        self._mode_buttons: dict[str, QToolButton] = {}
        for value, label in (
            (AiAssistantMode.CHAT.value, self.tr("Chat")),
            (AiAssistantMode.EDIT.value, self.tr("Edit")),
            (AiAssistantMode.COMMAND.value, self.tr("Direct")),
        ):
            button = QToolButton(self.mode_select)
            button.setObjectName(f"movix-assistant-mode-{value}")
            button.setProperty("assistantMode", True)
            button.setText(label)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setFixedHeight(22)
            button.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )
            button.clicked.connect(
                lambda _checked=False, target=value: self._select_mode(target)
            )
            mode_layout.addWidget(button, 1)
            self._mode_buttons[value] = button
        self._mode_buttons[AiAssistantMode.CHAT.value].setChecked(True)
        header_layout.addWidget(self.title, 1)
        header_layout.addWidget(self.settings_button)
        header_layout.addWidget(self.mode_button)
        header_layout.addWidget(self.collapse_button)

        self.body = QScrollArea(self)
        self.body.setObjectName("movix-assistant-body")
        self.body.setWidgetResizable(True)
        self.body.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        # The body is inside the panel frame: its own rectangle must never add
        # a second outline around the assistant.
        self.body.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget(self.body)
        content.setObjectName("movix-assistant-content")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 20, 16, 16)
        content_layout.setSpacing(12)
        self.welcome = QLabel(self.tr("Plan your next cut"), content)
        self.welcome.setObjectName("movix-assistant-welcome")
        self.welcome.setWordWrap(True)
        # The transcript lives inside the one scrolling body, below the intro
        # and above the writing ideas, so a long conversation scrolls with the
        # panel instead of adding a second scroll owner.
        self.transcript = QWidget(content)
        self.transcript.setObjectName("movix-assistant-transcript")
        self.transcript_layout = QVBoxLayout(self.transcript)
        self.transcript_layout.setContentsMargins(0, 0, 0, 0)
        self.transcript_layout.setSpacing(10)
        self.transcript.setVisible(False)
        self.suggestions_title = QLabel(
            self.tr("Writing ideas"),
            content,
        )
        self.suggestions_title.setObjectName(
            "movix-assistant-suggestions-title"
        )
        content_layout.addWidget(self.welcome)
        content_layout.addWidget(self.transcript)
        content_layout.addWidget(self._build_analysis_view(content))
        content_layout.addWidget(self._build_edit_task_view(content))
        content_layout.addWidget(self._build_candidate_view(content))
        content_layout.addWidget(self.suggestions_title)
        # Suggestion copy is a UI writing aid only. Activating one writes the
        # draft and never dispatches a task, command or AI request.
        suggestions = (
            (
                self.tr("Highlight reel"),
                self.tr("Turn these clips into a short highlight reel."),
            ),
            (
                self.tr("Opening hook"),
                self.tr("Suggest a tighter three-second opening hook."),
            ),
            (
                self.tr("Subtitle pass"),
                self.tr("Describe the subtitles this sequence needs."),
            ),
        )
        self.suggestion_buttons: list[QToolButton] = []
        for index, (label, suggestion) in enumerate(suggestions):
            button = QToolButton(content)
            button.setObjectName(f"movix-assistant-suggestion-{index}")
            button.setProperty("assistantSuggestion", True)
            button.setText(label)
            button.setToolTip(suggestion)
            button.setAccessibleName(label)
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextOnly
            )
            button.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed,
            )
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(
                lambda _checked=False, text=suggestion: self._apply_suggestion(
                    text
                )
            )
            self.suggestion_buttons.append(button)
            content_layout.addWidget(button)
        content_layout.addStretch(1)
        self.body.setWidget(content)

        self.footer = QWidget(self)
        self.footer.setObjectName("movix-assistant-footer")
        footer_layout = QVBoxLayout(self.footer)
        footer_layout.setContentsMargins(12, 4, 12, 4)
        footer_layout.setSpacing(2)
        self.draft = QPlainTextEdit(self.footer)
        self.draft.setObjectName("movix-assistant-draft")
        self.draft.setPlaceholderText(
            self.tr("Describe the edit you want…")
        )
        self.draft.setAccessibleName(self.tr("Assistant draft"))
        self.draft.setFixedHeight(52)
        self.draft.setTabChangesFocus(True)
        # The Asset read scope is the one authorization control of this panel.
        # Choosing a scope and pressing Send authorizes that one request; no
        # per-message confirmation dialog is added, and the choice is
        # session-only state of this tab.
        #
        # Full current-scope and Retry disclosures expand in the reading
        # area. Scope selection and a short disclosure stay beside the draft;
        # long explanations never push the input controls out of reach.
        self.asset_context_view = QScrollArea(content)
        self.asset_context_view.setObjectName(
            "movix-assistant-asset-context"
        )
        self.asset_context_view.setWidgetResizable(True)
        self.asset_context_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.asset_context_view.setFrameShape(QFrame.Shape.NoFrame)
        self.asset_context_view.setMinimumHeight(132)
        self.asset_context_view.setMaximumHeight(180)
        self.asset_context_view.setVisible(False)
        self.asset_context_view.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        self.asset_context_content = QWidget()
        self.asset_context_content.setObjectName(
            "movix-assistant-asset-context-content"
        )
        self.asset_context_content.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground, True
        )
        self.asset_context_view.setWidget(self.asset_context_content)
        context_layout = QVBoxLayout(self.asset_context_content)
        context_layout.setSizeConstraint(
            QVBoxLayout.SizeConstraint.SetMinimumSize
        )
        context_layout.setContentsMargins(0, 0, 0, 0)
        context_layout.setSpacing(2)
        self.asset_scope_row = QWidget(self.asset_context_content)
        self.asset_scope_row.setObjectName("movix-assistant-asset-scope-row")
        self.asset_scope_row.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground, True
        )
        scope_layout = QHBoxLayout(self.asset_scope_row)
        scope_layout.setContentsMargins(0, 0, 0, 0)
        scope_layout.setSpacing(8)
        self.asset_scope_label = QLabel(
            self.tr("Assets to include"), self.asset_scope_row
        )
        self.asset_scope_label.setObjectName(
            "movix-assistant-asset-scope-label"
        )
        self.asset_scope_label.setVisible(False)
        self.asset_scope = QComboBox(self.asset_scope_row)
        self.asset_scope.setObjectName("movix-assistant-asset-scope")
        self.asset_scope.setAccessibleName(self.tr("Assets to include"))
        self.asset_scope.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.asset_scope.setMinimumContentsLength(12)
        self.asset_scope.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.asset_scope.addItem(
            self.tr("No assets"), AiAssetContextScope.NONE.value
        )
        self.asset_scope.addItem(
            self.tr("Selected assets"),
            AiAssetContextScope.SELECTION.value,
        )
        self.asset_scope.addItem(
            self.tr("All project assets"),
            AiAssetContextScope.PROJECT.value,
        )
        self.asset_scope.currentIndexChanged.connect(
            self._on_asset_scope_changed
        )
        self.asset_summary = QLabel(self.asset_context_content)
        self.asset_summary.setObjectName("movix-assistant-asset-summary")
        self.asset_summary.setWordWrap(True)
        self.asset_summary.setVisible(False)
        scope_layout.addWidget(self.asset_scope_label)
        scope_layout.addWidget(self.asset_scope)
        context_layout.addWidget(self.asset_summary)
        # Full disclosure belongs to the scrolling reading surface. A concise,
        # always-visible summary stays beside the input; expanding the details
        # must never squeeze the draft or the conversation out of the window.
        content_layout.insertWidget(2, self.asset_context_view)
        self.context_brief = QLabel(self.footer)
        self.context_brief.setObjectName("movix-assistant-context-brief")
        self.context_brief.setWordWrap(True)
        self.context_toggle = QToolButton(self.footer)
        self.context_toggle.setObjectName("movix-assistant-context-toggle")
        self.context_toggle.setText(self.tr("Data & permissions"))
        self.context_toggle.setAccessibleName(self.tr("Data & permissions"))
        self.context_toggle.setCheckable(True)
        self.context_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.context_toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self.context_toggle.toggled.connect(self._show_context_details)
        self.status = QLabel(self.footer)
        self.status.setObjectName("movix-assistant-status")
        self.status.setWordWrap(True)
        self.send_button = QPushButton(self.tr("Send"), self.footer)
        self.send_button.setObjectName("movix-assistant-send")
        self.send_button.setEnabled(False)
        self.send_button.setAccessibleName(self.tr("Send"))
        self.send_button.clicked.connect(self._send_message)
        # Cancel and Retry are real request lifecycle entries: Cancel withdraws
        # the acceptance of the running request, Retry re-sends the failed one.
        self.cancel_button = QPushButton(self.tr("Stop"), self.footer)
        self.cancel_button.setObjectName("movix-assistant-cancel")
        self.cancel_button.setAccessibleName(self.tr("Stop the response"))
        self.cancel_button.setToolTip(self.tr("Stop the response"))
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self._cancel_request)
        self.retry_button = QPushButton(self.tr("Retry"), self.footer)
        self.retry_button.setObjectName("movix-assistant-retry")
        self.retry_button.setAccessibleName(self.tr("Retry the request"))
        self.retry_button.setToolTip(self.tr("Retry the last failed request"))
        self.retry_button.setVisible(False)
        self.retry_button.clicked.connect(self._retry_request)
        # One explicit "generate rough cut" entry. It is the only way a model
        # answer can become a candidate; Send stays read-only chat.
        self.generate_button = QPushButton(
            self.tr("Rough cut"), self.footer
        )
        self.generate_button.setObjectName("movix-assistant-generate")
        self.generate_button.setAccessibleName(
            self.tr("Generate a rough-cut candidate")
        )
        self.generate_button.setToolTip(
            self.tr(
                "Generate a reviewable rough-cut candidate from the "
                "authorized assets. Nothing is written to the Project."
            )
        )
        self.generate_button.setEnabled(False)
        # The generate entry may not drive the panel's minimum width: the
        # assistant must still embed at its documented 240 logical pixels next
        # to the Media/Program/Dock minimums. It keeps a compact label, an
        # explicit small minimum and the full intent in its tooltip and
        # accessible name.
        self.generate_button.setSizePolicy(
            QSizePolicy.Policy.Minimum,
            QSizePolicy.Policy.Fixed,
        )
        self.generate_button.setMinimumWidth(0)
        self.generate_button.clicked.connect(self._generate_candidate)
        # One explicit incremental-edit entry. It proposes operations on the
        # existing Timeline; plain Send stays read-only chat.
        self.edit_button = QPushButton(self.tr("Suggest edits"), self.footer)
        self.edit_button.setObjectName("movix-assistant-incremental")
        self.edit_button.setAccessibleName(self.tr("Suggest timeline edits"))
        self.edit_button.setToolTip(
            self.tr(
                "Propose operations on the current Timeline as a reviewable "
                "candidate. Nothing is written to the Project until you apply "
                "it."
            )
        )
        self.edit_button.setSizePolicy(
            QSizePolicy.Policy.Minimum,
            QSizePolicy.Policy.Fixed,
        )
        self.edit_button.setMinimumWidth(0)
        self.edit_button.setEnabled(False)
        self.edit_button.clicked.connect(self._generate_incremental_candidate)
        # The explicit image-analysis entry. It opens a pre-send review; it
        # never encodes, decodes or uploads a frame by itself, and selecting
        # assets is not an authorization to send pictures.
        self.analyze_button = QPushButton(
            self.tr("Analyze frames"), self.footer
        )
        self.analyze_button.setObjectName("movix-assistant-analyze-frames")
        self.analyze_button.setAccessibleName(
            self.tr("Analyze representative frames")
        )
        self.analyze_button.setToolTip(
            self.tr(
                "Review which low-resolution representative frames would be "
                "sent, then analyze them. Nothing is written to the Project."
            )
        )
        self.analyze_button.setSizePolicy(
            QSizePolicy.Policy.Minimum,
            QSizePolicy.Policy.Fixed,
        )
        self.analyze_button.setMinimumWidth(0)
        self.analyze_button.setEnabled(False)
        self.analyze_button.clicked.connect(self._open_analysis_review)
        self.action_layout = QGridLayout()
        self.action_layout.setContentsMargins(0, 0, 0, 0)
        self.action_layout.setSpacing(6)
        self.task_bar = QWidget(self.footer)
        self.task_bar.setObjectName("movix-assistant-task-bar")
        self.task_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.task_layout = QGridLayout(self.task_bar)
        self.task_layout.setContentsMargins(0, 0, 0, 0)
        self.task_layout.setSpacing(4)
        self._task_columns = 0
        for button in (
            self.analyze_button, self.generate_button, self.edit_button
        ):
            button.setProperty("assistantTask", True)
            button.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
            )
            button.setFixedHeight(24)
        self._layout_task_actions()
        footer_layout.addWidget(self.mode_select)
        footer_layout.addWidget(self.asset_scope_row)
        footer_layout.addWidget(self.draft)
        footer_layout.addLayout(self.action_layout)
        footer_layout.addWidget(self.task_bar)
        footer_layout.addWidget(self.context_brief)
        footer_layout.addWidget(self.status)

        # The settings page reuses this panel; there is no second settings
        # window and no second configuration owner.
        self.settings_view = _AssistantSettingsView(self)
        self.settings_view.setVisible(False)
        self.settings_view.back_requested.connect(self.close_ai_settings)
        self.settings_view.save_requested.connect(self._save_ai_settings)
        self.settings_view.delete_key_requested.connect(self._delete_api_key)
        self.settings_view.test_requested.connect(self._test_connection)

        # One restrained inline notice band. It is the visible answer when an
        # explicit presentation request cannot be honoured, and it never covers
        # the draft or the header controls.
        self.notice = QLabel(self)
        self.notice.setObjectName("movix-assistant-notice")
        self.notice.setWordWrap(True)
        self.notice.setVisible(False)

        root.addWidget(self.header)
        root.addWidget(self.notice)
        root.addWidget(self.settings_view, 1)
        root.addWidget(self.body, 1)
        root.addWidget(self.footer)
        self._apply_presentation_copy()
        self._refresh_provider_state()
        self._sync_mode_copy()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Keep the task entries legible in a narrow embedded sidebar."""

        super().resizeEvent(event)
        if hasattr(self, "task_layout"):
            self._layout_task_actions()

    def _layout_task_actions(self) -> None:
        columns = 2 if self.width() < 340 else 3
        if columns == self._task_columns:
            return
        self._task_columns = columns
        while self.task_layout.count():
            self.task_layout.takeAt(0)
        for column in range(3):
            self.task_layout.setColumnStretch(column, int(column < columns))
        for index, button in enumerate((
            self.analyze_button, self.generate_button, self.edit_button
        )):
            self.task_layout.addWidget(button, index // columns, index % columns)
        while self.action_layout.count():
            self.action_layout.takeAt(0)
        for column in range(5):
            self.action_layout.setColumnStretch(column, 0)
        if columns == 2:
            self.action_layout.addWidget(self.context_toggle, 0, 0, 1, 4)
            self.action_layout.setColumnStretch(0, 1)
            row, first_column = 1, 1
        else:
            self.action_layout.addWidget(self.context_toggle, 0, 0)
            self.action_layout.setColumnStretch(1, 1)
            row, first_column = 0, 2
        for offset, button in enumerate((
            self.cancel_button, self.retry_button, self.send_button
        )):
            self.action_layout.addWidget(button, row, first_column + offset)

    def _show_context_details(self, expanded: bool) -> None:
        self.asset_context_view.setVisible(expanded)
        self.context_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        if expanded:
            self.body.ensureWidgetVisible(self.asset_context_view)

    def set_presentation(self, presentation: _AssistantPresentation) -> None:
        """Label the mode switch for the presentation the panel is shown in."""

        if presentation is self._presentation:
            return
        self._presentation = presentation
        self._apply_presentation_copy()
        self._apply_frame_rounding()
        # The authorization explanation is the panel's pre-send boundary: bring
        # the current Project's timeline facts up to date whenever the user can
        # actually read it (opening, embedding, un-hiding).
        if presentation is not _AssistantPresentation.HIDDEN:
            self.refresh_asset_context()

    def show_notice(self, text: str) -> None:
        """Show one translated explanation above the assistant body."""

        self.notice.setText(text)
        self.notice.setVisible(True)

    def clear_notice(self) -> None:
        self.notice.clear()
        self.notice.setVisible(False)

    # -- AI settings ---------------------------------------------------------

    def settings_visible(self) -> bool:
        """Return whether the settings page currently owns the panel.

        ``isHidden`` is the explicit page state: the panel itself may be
        collapsed, so a plain visibility query would describe the host.
        """

        return not self.settings_view.isHidden()

    def open_ai_settings(self) -> None:
        """Show the provider settings page inside this one panel."""

        self._refresh_settings_view()
        self.settings_view.clear_feedback()
        self.body.setVisible(False)
        self.footer.setVisible(False)
        self.settings_view.setVisible(True)
        self.settings_view.focus_input()

    def close_ai_settings(self) -> None:
        """Return from settings to the conversation without losing it."""

        self.settings_view.setVisible(False)
        self.settings_view.set_busy(False)
        self.body.setVisible(True)
        self.footer.setVisible(True)
        self._refresh_provider_state()
        self.draft.setFocus()

    def toggle_ai_settings(self) -> None:
        if not self.settings_view.isHidden():
            self.close_ai_settings()
        else:
            self.open_ai_settings()

    def revoke_task_on_close(self) -> None:
        """The user closed this assistant: no live task keeps going.

        Only the user closing the one assistant surface does this. A tab that is
        merely hidden, and the panel moving between the floating window and the
        sidebar, keep the task exactly as it was; both are presentation changes,
        not a withdrawal.
        """

        if self._ai_shutdown:
            return
        owner = self.ai_session.edit_task
        if owner.phase not in {
            AiEditTaskPhase.REVIEW,
            AiEditTaskPhase.ANALYZING,
            AiEditTaskPhase.GENERATING,
            AiEditTaskPhase.APPLYING,
        }:
            return
        if self.ai_session.can_cancel:
            self.ai_session.cancel()
        self._cancel_edit_task()

    def shutdown_ai(self) -> None:
        """End this tab's conversation so a late event changes nothing."""

        if self._ai_shutdown:
            return
        self._ai_shutdown = True
        self._task_apply_pending = None
        self._chat_apply_pending = None
        self._automatic_apply_chat_id = None
        self._analysis_scene_probing = False
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        self._analysis_request_is_local = False
        self._task_owns_analysis = False
        self._task_generation = False
        self._task_refusal = None
        self._followup.close()
        self._followup_round = None
        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        self.ai_session.shutdown()

    # -- Asset read scope ----------------------------------------------------

    # -- Candidate rough cut -------------------------------------------------

    # -- Authorized representative-frame analysis ----------------------------

    def _build_analysis_view(self, parent: QWidget) -> QWidget:
        """The one pre-send review and result surface of frame analysis."""

        view = _AssistantAnalysisView(parent)
        view.confirm_requested.connect(self._confirm_analysis)
        view.cancel_requested.connect(self._cancel_analysis)
        view.again_requested.connect(self._open_analysis_review)
        view.retry_requested.connect(self._retry_analysis)
        view.scene_check_requested.connect(self._run_scene_check)
        view.local_requested.connect(self._open_local_analysis_review)
        self.analysis_view = view
        return view

    def bind_frame_observer(self, observer: object) -> None:
        """Bind this tab's media representative-frame port to the assistant."""

        self.ai_session.bind_frame_observer(observer)
        self._sync_conversation()

    def analysis_status(self) -> AiVisualStatus:
        return self.ai_session.analysis_status

    def refresh_analysis(self, project: object | None = None) -> None:
        """Re-check whether the analyzed media is still the current media."""

        if self._ai_shutdown or self._analysis_sampling:
            return
        status = self.ai_session.analysis_status
        if status.analysis is None:
            self._render_analysis()
            return
        source = self._candidate_source
        if source is None:
            self.ai_session.invalidate_analysis(AiVisualErrorCode.STALE)
            self._render_analysis()
            return
        try:
            snapshot = source()
        except Exception:  # noqa: BLE001 - freshness never crashes a tab
            self.ai_session.invalidate_analysis(AiVisualErrorCode.STALE)
            self._render_analysis()
            return
        self.ai_session.refresh_analysis(snapshot)
        self._render_analysis()

    def invalidate_analysis(self, code: object) -> None:
        if not isinstance(code, AiVisualErrorCode):
            raise TypeError("code must be an AiVisualErrorCode")
        if self._analysis_sampling:
            self._cancel_analysis()
        self.ai_session.invalidate_analysis(code)
        self._render_analysis()

    def _current_analysis(self) -> AiVisualAnalysis | None:
        """The analysis a rough cut may use right now, if any."""

        status = self.ai_session.analysis_status
        if status.analysis is None or not status.applicable:
            return None
        return status.analysis

    def _open_analysis_review(self) -> None:
        """Freeze the authorization and show the pre-send review.

        This is the only way an analysis request starts. It decodes nothing and
        sends nothing: the frames exist only after the user confirms the review.
        """

        if self._ai_shutdown or self._analysis_sampling:
            return
        if not self.ai_session.can_send:
            return
        self._reset_scene_review()
        status = self._provider_status
        if status is None or not status.ready:
            self._analysis_plan = None
            self._review_active = False
            self._analysis_failure = AiVisualError(
                AiVisualErrorCode.VISION_MODEL_REQUIRED
            )
            self._analysis_retryable = False
            self._render_analysis()
            return
        source = self._candidate_source
        if source is None:
            self._review_active = False
            self._analysis_failure = AiVisualError(AiVisualErrorCode.STALE)
            self._analysis_retryable = False
            self._render_analysis()
            return
        try:
            snapshot = source()
            plan = build_visual_sampling_plan(
                snapshot,
                scope=self._candidate_scope(),
                selected_asset_ids=self._candidate_selection(),
                vision_model=status.config.vision_model,
                endpoint=status.config.endpoint,
            )
        except Exception as error:  # noqa: BLE001 - never crash the panel
            self._analysis_plan = None
            self._review_active = False
            self._analysis_failure = (
                error
                if isinstance(error, AiVisualError)
                else AiVisualError(AiVisualErrorCode.STALE)
            )
            self._analysis_retryable = False
            self._render_analysis()
            return
        self._analysis_plan = plan
        self._review_active = True
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._render_analysis()

    def _open_local_analysis_review(self, choice: object) -> None:
        """Freeze one local re-analysis of an already analyzed interval.

        The parent plan is the authorization boundary: only one Stream it
        already authorized, inside its own interval, with its frozen model and
        endpoint. Nothing is sampled or sent before the user confirms.
        """

        if not isinstance(choice, AiVisualRangeChoice):
            return
        if self._ai_shutdown or self._analysis_sampling:
            return
        if not self.ai_session.can_send:
            return
        status = self.ai_session.analysis_status
        analysis = status.analysis
        if analysis is None or not status.applicable:
            self._analysis_failure = AiVisualError(AiVisualErrorCode.STALE)
            self._analysis_retryable = False
            self._render_analysis()
            return
        source = self._candidate_source
        if source is None:
            self._analysis_failure = AiVisualError(AiVisualErrorCode.STALE)
            self._analysis_retryable = False
            self._render_analysis()
            return
        already_sent = tuple(
            evidence.source_time
            for asset in analysis.assets
            if (asset.asset_id, asset.stream_id)
            == (choice.asset_id, choice.stream_id)
            for evidence in asset.evidence
        )
        try:
            snapshot = source()
            plan = build_local_visual_sampling_plan(
                parent=analysis.binding,
                snapshot=snapshot,
                choice=choice,
                already_sent=already_sent,
            )
        except AiVisualError as error:
            self._analysis_failure = error
            self._analysis_retryable = False
            self._analysis_provider_failure = None
            self._render_analysis()
            return
        except Exception:  # noqa: BLE001 - typed refusals only
            self._analysis_failure = AiVisualError(AiVisualErrorCode.STALE)
            self._analysis_retryable = False
            self._render_analysis()
            return
        self._analysis_plan = plan
        self._review_active = True
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._render_analysis()

    def _run_scene_check(self) -> None:
        """Run the local pixel pre-probe of the frozen review.

        It decodes a few tiny stills through the existing media owner and turns
        them into local hints. Nothing is encoded for the provider, nothing is
        uploaded, and the review only grows by the bounded change frames.
        """

        if self._ai_shutdown or self._analysis_sampling:
            return
        plan = self._analysis_plan
        if plan is None or plan.is_local or self._analysis_scene_probing:
            return
        if not self.ai_session.can_send:
            return
        source = self._candidate_source
        try:
            if source is None:
                raise AiVisualError(AiVisualErrorCode.STALE)
            snapshot = source()
            stale = validate_sampling_against(plan, snapshot=snapshot)
            if stale is not None:
                raise AiVisualError(stale)
            probe_plan = scene_probe_plan_for_analysis(plan)
        except AiVisualError as error:
            self._analysis_failure = error
            self._analysis_retryable = False
            self._render_analysis()
            return
        except Exception:  # noqa: BLE001 - typed refusals only
            self._analysis_failure = AiVisualError(
                AiVisualErrorCode.SCENE_PROBE_FAILED
            )
            self._analysis_retryable = False
            self._render_analysis()
            return
        if not self.ai_session.start_scene_probe(probe_plan):
            self._analysis_failure = AiVisualError(
                AiVisualErrorCode.SCENE_PROBE_FAILED
            )
            self._analysis_retryable = True
            self._render_analysis()
            return
        self._analysis_scene_probing = True
        self._analysis_failure = None
        self._render_analysis()

    def _on_scene_posted(self, result: object) -> None:
        """Turn one local pre-probe into hints, or keep the review unchanged."""

        if self._ai_shutdown:
            return
        self._analysis_scene_probing = False
        plan = self._analysis_plan
        if not self._review_active or plan is None or plan.is_local:
            self._render_analysis()
            return
        try:
            hints = scene_analysis_from(result)
        except AiVisualError as error:
            self._analysis_failure = error
            self._analysis_retryable = True
            self._render_analysis()
            return
        try:
            self._analysis_plan = refine_sampling_plan_with_scene_hints(
                plan, hints
            )
        except AiVisualError as error:
            # The whole batch would leave the budget: refuse it and keep the
            # review the user already had, instead of trimming frames silently.
            self._analysis_failure = error
            self._analysis_retryable = False
            self._analysis_provider_failure = None
            self._render_analysis()
            return
        self._analysis_failure = None
        self._analysis_retryable = False
        self._render_analysis()

    def _confirm_analysis(self) -> None:
        """Authorize the frozen plan: encode its frames and send them."""

        plan = self._analysis_plan
        if plan is None or self._analysis_sampling:
            return
        if not self.ai_session.can_send:
            return
        if not self.ai_session.start_sampling(plan):
            self._analysis_failure = AiVisualError(
                AiVisualErrorCode.MEDIA_NOT_READY
            )
            self._render_analysis()
            return
        self._analysis_context = None
        self._analysis_request_id = None
        self._analysis_request_is_local = False
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._analysis_sampling = True
        self._analysis_sampling_is_local = plan.is_local
        self._review_active = False
        self._render_analysis()

    def _cancel_analysis(self) -> None:
        """Withdraw the authorization; no frame keeps any acceptance right."""

        if self._analysis_sampling:
            self.ai_session.cancel_sampling()
        if self._analysis_scene_probing:
            self.ai_session.cancel_scene_probe()
        self._analysis_scene_probing = False
        self._analysis_sampling = False
        self._review_active = False
        self._analysis_plan = None
        self._analysis_context = None
        self._analysis_request_id = None
        self._analysis_request_is_local = False
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._render_analysis()
        self._sync_conversation()

    def _retry_analysis(self) -> None:
        """Resend the frozen request, or resample the frozen plan.

        A retry never reads the current selection or Project: it reuses the
        authorization the user confirmed. Only a new analysis re-reads them.
        """

        if self._ai_shutdown or self._analysis_sampling:
            return
        if not self._analysis_retryable or not self.ai_session.can_send:
            return
        context = self._analysis_context
        if context is None:
            if self._analysis_plan is not None:
                self._confirm_analysis()
            return
        try:
            request_id = self.ai_session.send(
                context.user_text, asset_context=context
            )
        except AiConversationError as error:
            self.status.setText(conversation_error_text(error))
            return
        self._analysis_request_id = request_id
        self._analysis_request_is_local = context.plan.is_local
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._last_event = None
        self._render_analysis()
        self._sync_conversation()

    def _on_samples_posted(self, result: object) -> None:
        """Turn one sampler result into a sent request or a typed refusal."""

        if self._ai_shutdown:
            return
        if self._task_owns_analysis:
            task = self.ai_session.edit_task.task
            if task is None:
                self._analysis_sampling = False
                self._analysis_sampling_is_local = False
                self._longform_batch = None
                return
            if not self._ensure_task_service(task):
                # The frames were only decoded locally; nothing leaves the
                # machine for the destination the user did not confirm.
                if self._followup_frame_request is not None:
                    self._followup_frame_queue.clear()
                    self._followup_frame_request = None
                    self._stop_task_target_changed()
                return
            if self._longform_batch is not None:
                self._on_longform_samples(task, result)
                return
        if self._followup_frame_request is not None:
            # A follow-up round asked for this bounded range: a failed decode is
            # a typed refusal of that one request; the rest of the round is
            # still read.
            if not isinstance(result, AiVisualSamples):
                task = self._edit_task_or_none()
                request = self._followup_frame_request
                self._analysis_sampling = False
                self._analysis_sampling_is_local = False
                if task is not None and request is not None:
                    self._refuse_followup_frame(
                        task,
                        request,
                        str(
                            getattr(getattr(result, "code", None), "value", "")
                            or "ai_visual_sampling_failed"
                        ),
                    )
                return
        is_local = self._analysis_sampling_is_local
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        if not isinstance(result, AiVisualSamples):
            self._analysis_failure = (
                result
                if isinstance(result, AiVisualError)
                else AiVisualError(AiVisualErrorCode.SAMPLING_FAILED)
            )
            self._analysis_provider_failure = None
            self._analysis_retryable = True
            self._report_task_frames_failure(
                self._analysis_failure.code.value, retryable=True
            )
            self._render_analysis()
            self._sync_conversation()
            return
        try:
            context = build_visual_context(result)
        except AiVisualError as error:
            self._analysis_failure = error
            self._analysis_provider_failure = None
            self._analysis_retryable = True
            self._report_task_frames_failure(error.code.value, retryable=True)
            self._render_analysis()
            self._sync_conversation()
            return
        self._analysis_context = context
        try:
            request_id = self.ai_session.send(
                context.user_text, asset_context=context
            )
        except AiConversationError as error:
            self._analysis_context = None
            self._task_detail = conversation_error_text(error)
            self.status.setText(conversation_error_text(error))
            # An edit task cannot stay in its frames step when that step could
            # not even start; it ends as a typed failure with its own Retry.
            self._report_task_frames_failure(
                error.code.value, retryable=True
            )
            self._render_analysis()
            return
        self._analysis_request_id = request_id
        self._analysis_request_is_local = is_local
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._last_event = None
        self._render_analysis()
        self._sync_conversation()

    def _finish_analysis_request(self, event: AiStreamEvent) -> None:
        """Close the analysis request this terminal event belongs to.

        Only the request this panel started as an analysis is parsed; a chat
        reply, another tab's answer or a late event of a replaced request never
        becomes an analysis. A local re-analysis only supplements the existing
        result once it is fully validated, so a failure keeps what the user had.
        """

        request_id = self._analysis_request_id
        if request_id is None or event.request_id != request_id:
            return
        is_local = self._analysis_request_is_local
        self._analysis_request_id = None
        self._analysis_request_is_local = False
        if event.kind is AiStreamEventKind.REQUEST_FINISHED:
            message = self._last_assistant_message()
            context = self._analysis_context
            if message is None or context is None:
                if self._followup_frame_analysis_running():
                    self._refuse_followup_analysis(
                        AiVisualErrorCode.RESPONSE_MISSING.value
                    )
                    return
                self._analysis_failure = AiVisualError(
                    AiVisualErrorCode.RESPONSE_MISSING
                )
                self._analysis_retryable = True
                self._render_analysis()
                return
            try:
                analysis = parse_visual_analysis(
                    getattr(message, "text", ""),
                    context=context,
                    project=self._candidate_project_for_parse(),
                    request_id=request_id,
                )
            except AiVisualError as error:
                if self._followup_frame_analysis_running():
                    self._refuse_followup_analysis(error.code.value)
                    return
                self._analysis_failure = error
                self._analysis_retryable = True
                self._analysis_provider_failure = None
                self._report_task_frames_failure(
                    error.code.value, retryable=True
                )
                self._render_analysis()
                return
            except Exception:  # noqa: BLE001 - never crash the panel
                if self._followup_frame_analysis_running():
                    self._refuse_followup_analysis(
                        AiVisualErrorCode.RESPONSE_UNREADABLE.value
                    )
                    return
                self._analysis_failure = AiVisualError(
                    AiVisualErrorCode.RESPONSE_UNREADABLE
                )
                self._analysis_retryable = True
                self._report_task_frames_failure(
                    AiVisualErrorCode.RESPONSE_UNREADABLE.value,
                    retryable=True,
                )
                self._render_analysis()
                return
            self._analysis_failure = None
            self._analysis_provider_failure = None
            self._analysis_retryable = False
            self._analysis_plan = None
            self._review_active = False
            if self._followup_frame_request is not None:
                self._record_followup_frames(analysis)
                return
            if is_local:
                try:
                    supplement = build_supplement(analysis)
                    self.ai_session.add_analysis_supplement(supplement)
                except AiVisualError as error:
                    self._analysis_failure = error
                    self._analysis_retryable = False
                    self._analysis_context = None
                    self._render_analysis()
                    return
                self._analysis_context = None
                self.refresh_analysis()
                return
            self.ai_session.present_analysis(analysis)
            self.refresh_analysis()
            # One confirmed task continues into its candidate generation; the
            # analysis stays with its owner, so a later generation failure
            # keeps it.
            if self._advance_after_task_analysis():
                return
            return
        if event.kind is AiStreamEventKind.REQUEST_FAILED:
            if self._followup_frame_analysis_running():
                self._refuse_followup_analysis("ai_visual_provider_failed")
                return
            # The provider failed, not the frames: the frozen request (with its
            # encoded frames) is what Retry resends, and the surface must say
            # that instead of reporting a local decoding failure.
            self._analysis_failure = AiVisualError(
                AiVisualErrorCode.PROVIDER_FAILED
            )
            self._analysis_provider_failure = event.failure
            self._analysis_retryable = True
            self._report_task_frames_failure(
                AiVisualErrorCode.PROVIDER_FAILED.value, retryable=True
            )
            self._render_analysis()
            return
        if self._followup_frame_analysis_running():
            # The cancelled answer has no acceptance right; its request keeps a
            # typed refusal and the rest of the round stays as it is.
            self._refuse_followup_analysis(AiVisualErrorCode.STALE.value)
            return
        # Cancelled: the answer has no acceptance right, so no analysis and no
        # retry surface is created from it.
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._report_task_frames_failure(
            AiVisualErrorCode.STALE.value, retryable=False
        )
        self._render_analysis()

    def _analysis_progress_text(self) -> str:
        """One honest line while an analysis request is still in flight."""

        if self._analysis_request_id is None:
            return ""
        if self._analysis_request_is_local:
            return self.tr(
                "Waiting for the local re-analysis result. The earlier analysis "
                "stays available until a new one arrives."
            )
        return self.tr("Waiting for the analysis result…")

    def _reset_scene_review(self) -> None:
        """Withdraw one review's local pre-probe before a new review is frozen."""

        if self._analysis_scene_probing:
            self.ai_session.cancel_scene_probe()
        self._analysis_scene_probing = False

    # -- voice-over (talking-head) fine cut --------------------------------

    def _voiceover_available(self, task: AiEditTask) -> bool:
        """Whether this review may offer a timed transcript at all.

        A fine cut reads exactly one spoken take, so the control appears only
        when the authorized scope resolves one A/V Asset that really has a
        confirmed audio Stream. Everything else keeps the metadata-only review
        it already had.
        """

        if task.kind is not AiCandidateKind.ROUGH_CUT:
            return False
        if task.longform_plan is not None:
            return False
        source = self._candidate_source
        if source is None:
            return False
        try:
            snapshot = source()
        except Exception:  # noqa: BLE001 - an unreadable Project is not fatal
            return False
        return self._resolve_task_voiceover(snapshot) is not None

    def _resolve_task_voiceover(
        self,
        snapshot: AiCandidateSnapshot,
    ) -> AiVoiceoverAsset | None:
        """The one take a fine cut may read, or ``None`` when it is ambiguous."""

        selection = self._candidate_selection()
        project = snapshot.project
        if self._candidate_scope() is AiAssetContextScope.PROJECT:
            authorized = tuple(asset.id for asset in project.assets)
        else:
            authorized = tuple(
                asset_id
                for asset_id in selection
                if any(
                    asset.id == asset_id for asset in project.assets
                )
            )
        if len(authorized) != 1:
            return None
        try:
            return resolve_voiceover_asset(project, authorized[0])
        except (AiVoiceoverError, ValueError, TypeError):
            return None

    def _transcript_note(self, task: AiEditTask) -> str:
        """What the review says about the transcript, before anything runs."""

        selection = task.requirements.transcript
        if self._task_speech_note:
            return self._task_speech_note
        if self._task_speech_stage:
            stage = speech_stage_text(self._task_speech_stage)
            if stage:
                return stage
        if selection is None:
            return self.tr(
                "No transcript: this request is generated from metadata "
                "only. Reading a timed transcript here makes it a fine cut "
                "that keeps the conclusion and cuts only in measured pauses. "
                "The file itself is never uploaded."
            )
        if selection.source is AiTranscriptSource.LOCAL_ASR:
            projection = self._transcript_model_projection()
            return self.tr(
                "Transcribe on this machine with {name}: after you confirm, "
                "Movix decodes the take's own audio, recognizes the speech "
                "locally, measures the pauses locally, and sends only the "
                "recognized text, its source time ranges and the pause list "
                "to the text model. No audio, no media file, no file name "
                "and no path leaves this device. A recognized word can be "
                "wrong even when its time range is right."
            ).format(name=projection.model.display_name)
        return self.tr(
            "Timed transcript {name}: read locally after you confirm. Movix "
            "measures the take's pauses locally, sends only the transcript "
            "text and the pause list to the text model, and uploads no audio "
            "and no media file. Every cut point must land inside a measured "
            "pause."
        ).format(name=selection.name)

    def _on_transcript_text_edited(self) -> None:
        """Keep the panel's selection in step with what the review shows."""

        self._task_transcript_source = AiTranscriptSource(
            self.edit_view.transcript_source()
        )
        self._task_speech_note = ""
        self._task_speech_stage = ""
        if self._task_transcript_source is AiTranscriptSource.LOCAL_ASR:
            # On-device transcription reads no file at all: the selection names
            # the pinned model and nothing else.
            self._task_transcript = local_asr_selection(self._transcript_model_id)
            self._refresh_transcript_review()
            return
        text = self.edit_view.transcript_text()
        if not text:
            self._task_transcript = None
            self._task_voiceover = None
            self._refresh_transcript_review()
            return
        self._task_transcript = srt_transcript_selection(text)
        self._refresh_transcript_review()

    def _refresh_transcript_review(self) -> None:
        """Re-freeze an open review, or simply redraw a settled surface."""

        owner = self.ai_session.edit_task
        if owner.review_open or (
            owner.task is not None
            and owner.phase is AiEditTaskPhase.FAILED
        ):
            # Changing the transcript source of a failed evidence step returns
            # the task to its review: nothing was read, sent or written.
            self._on_task_requirements_changed()
            return
        self._render_edit_task()

    def _transcript_model_projection(self) -> AiLocalAsrProjection:
        """The install state the review may state, never assumed from disk."""

        try:
            return self.ai_session.speech_model_for(self._transcript_model_id)
        except (ValueError, TypeError, OSError):
            return self.ai_session.speech_model_for(
                self.ai_session.speech_default_model_id
            )

    def _transcript_model_review(
        self,
    ) -> tuple[str, str, str, bool]:
        """What the review says about the model, and the one action it offers."""

        projection = self._transcript_model_projection()
        model = projection.model
        size_text = _format_download_size(model.download_size_bytes)
        if not projection.dependency_available:
            text = self.tr(
                "{name} is not available in this build: the optional speech "
                "dependency is not installed, so Movix cannot transcribe on "
                "this machine. Import a timed SRT file instead."
            ).format(name=model.display_name)
            return text, "", "", False
        identity = self.tr("{name} · {size} · {licence}").format(
            name=model.display_name,
            size=size_text,
            licence=model.licence,
        )
        if self.ai_session.speech_model_downloading:
            text = self.tr(
                "{identity} — downloading and verifying; it is published to "
                "this device only when every file matches its pinned checksum."
            ).format(identity=identity)
            return text, self.tr("Downloading…"), "", False
        if projection.ready:
            text = self.tr(
                "{identity} — installed on this device. Transcription runs "
                "locally and works offline; no audio or file name leaves it."
            ).format(identity=identity)
            return text, self.tr("Installed"), "", False
        text = self.tr(
            "{identity} — not installed yet. Downloading is your action: the "
            "files are written to this application's data directory and kept "
            "out of the Project."
        ).format(identity=identity)
        action = (
            self.tr("Re-download model")
            if projection.state.value == "incomplete"
            else self.tr("Download model")
        )
        if self._transcript_model_failure:
            text = chr(10).join((text, self._transcript_model_failure))
        return text, action, model.model_id, True

    def _on_transcript_model_requested(self, model_id: str) -> None:
        """Install one pinned model because the user explicitly asked."""

        if not model_id:
            return
        self._transcript_model_id = model_id
        self._transcript_model_failure = ""
        if self._task_transcript_source is AiTranscriptSource.LOCAL_ASR:
            self._task_transcript = local_asr_selection(model_id)
        if not self.ai_session.start_speech_model_download(model_id):
            projection = self._transcript_model_projection()
            if not projection.dependency_available:
                self._transcript_model_failure = self.tr(
                    "The optional speech dependency is not installed, so no "
                    "model can be used."
                )
            self._refresh_transcript_review()
            return
        self._refresh_transcript_review()

    def _on_speech_model_posted(self, result: object) -> None:
        """Continue after one install report; a late report owns nothing."""

        if self._ai_shutdown:
            return
        if isinstance(result, SpeechModelDownloadProgress):
            self._render_edit_task()
            return
        if isinstance(result, AiSpeechModelReady):
            self._transcript_model_failure = ""
        elif isinstance(result, AiSpeechModelFailure):
            self._transcript_model_failure = self.tr(
                "The model could not be installed: {code}"
            ).format(code=result.code)
        self._render_edit_task()

    def _choose_transcript(self) -> None:
        """Ask for the one local transcript file, never guessing a path."""

        start = ""
        if self._task_transcript is not None:
            start = str(Path(self._task_transcript.path).parent)
        path, _selected = QFileDialog.getOpenFileName(
            self,
            self.tr("Choose a timed transcript"),
            start,
            self.tr("SubRip subtitles (*.srt);;All files (*)"),
        )
        if not path:
            return
        self.edit_view.transcript_edit.setText(path)
        self._on_transcript_text_edited()

    def _begin_task_speech(self, task: AiEditTask) -> None:
        """Start the local evidence step of the confirmed task."""

        owner = self.ai_session.edit_task
        voiceover = task.voiceover
        selection = task.requirements.transcript
        if voiceover is None or selection is None:  # pragma: no cover - guarded
            owner.speech_failed(
                task.task_id,
                AiVoiceoverErrorCode.NO_AUDIO_STREAM.value,
                retryable=False,
            )
            return
        if not self._ensure_task_service(task):
            return
        self._task_speech_note = ""
        if not self.ai_session.start_speech(
            voiceover,
            selection,
            task.target.project.sequence.program_settings.edit_rate,
        ):
            owner.speech_failed(
                task.task_id,
                AiVoiceoverErrorCode.MEDIA_UNREADABLE.value,
                retryable=True,
            )
            return

    def _on_speech_posted(self, result: object) -> None:
        """Continue the confirmed task from its local evidence, or fail it.

        The same channel carries the stages of an on-device transcription. A
        stage is shown, never acted on; the terminal value of the step is what
        advances or fails the task, and a late one after Stop, close or a tab
        change is dropped by the phase check below.
        """

        if self._ai_shutdown:
            return
        owner = self.ai_session.edit_task
        task = owner.task
        if task is None or owner.phase is not AiEditTaskPhase.TRANSCRIBING:
            return
        if isinstance(result, AiSpeechTranscriptionStage):
            self._task_speech_stage = result.stage.value
            self._render_edit_task()
            return
        if isinstance(result, AiSpeechEvidence):
            step = owner.speech_succeeded(task.task_id, result)
            self._task_speech_note = ""
            self._task_speech_stage = ""
            if step is AiEditTaskStep.GENERATE:
                # The owner replaced the frozen task with the evidence it just
                # accepted; generation must read that value, never the one that
                # was captured before the step.
                current = owner.task
                if current is not None:
                    # The follow-up authorization depends on the evidence
                    # strategy, and the measured speech is what makes this task
                    # a transcript task; freeze it now that it exists.
                    self._begin_followup_session(current)
                    self._send_task_generation(current)
            self._render_edit_task()
            self._sync_conversation()
            return
        failure = result if isinstance(result, AiSpeechEvidenceFailure) else None
        code = (
            AiVoiceoverErrorCode.MEDIA_UNREADABLE.value
            if failure is None
            else failure.code
        )
        self._task_speech_stage = ""
        self._task_speech_note = self.tr(
            "The transcript step did not complete: {code}"
        ).format(code=self._speech_failure_text(code))
        retryable = True if failure is None else failure.retryable
        if not retryable and is_install_failure(code):
            # A missing dependency or an uninstalled/unverified model is not a
            # defect of this take: the review says what must happen instead,
            # and the user's own SRT file stays available.
            self._task_speech_note = chr(10).join(
                (
                    self._task_speech_note,
                    self.tr(
                        "Install the model (or import a timed SRT file) and "
                        "confirm the task again; nothing was sent and the "
                        "Project is unchanged."
                    ),
                )
            )
        if owner.speech_failed(task.task_id, code, retryable=retryable):
            self._render_edit_task()
            self._sync_conversation()

    def _speech_failure_text(self, code: str) -> str:
        """One readable reason for the closed local evidence failures."""

        return speech_failure_text(code)

    def _render_analysis(self) -> None:
        if self._ai_shutdown:
            return
        if self._task_owns_analysis:
            # The running edit task owns this permission: its phase, its typed
            # failure and its Retry are the one place the user acts, and its
            # review already carries the full frame disclosure.
            self.analysis_view.hide_surface()
            return
        status = self.ai_session.analysis_status
        analysis = status.analysis
        plan = self._analysis_plan
        failure = self._analysis_failure
        # A new, reviewed plan takes precedence over the previous result: the
        # user must always see what the next confirmation would send.
        if plan is not None and self._review_active:
            self.analysis_view.show_review(
                plan,
                sampling=self._analysis_sampling,
                can_confirm=self.ai_session.can_send,
                scene_probing=self._analysis_scene_probing,
                can_check_scene=(
                    not plan.is_local
                    and self.ai_session.can_send
                    and not self._analysis_sampling
                ),
                note="" if failure is None else analysis_error_text(failure),
            )
            return
        if failure is not None:
            self.analysis_view.show_failure(
                failure,
                retry_available=self._analysis_retryable,
                can_retry=self.ai_session.can_send,
                detail_text=(
                    failure_text(self._analysis_provider_failure)
                    if (
                        failure.code is AiVisualErrorCode.PROVIDER_FAILED
                        and self._analysis_provider_failure is not None
                    )
                    else ""
                ),
                retained=analysis is not None,
            )
            return
        if analysis is not None:
            self.analysis_view.show_result(
                analysis,
                status,
                can_use=self.ai_session.can_send,
                choices=local_range_choices(analysis),
                can_use_local=(
                    self.ai_session.can_send
                    and not self._analysis_sampling
                ),
                progress=self._analysis_progress_text(),
            )
            return
        self.analysis_view.hide_surface()

    # -- edit mode -----------------------------------------------------------

    def _build_edit_task_view(self, parent: QWidget) -> QWidget:
        """The one review, phase and recovery surface of an edit task."""

        view = _AssistantEditTaskView(parent)
        view.start_requested.connect(self._confirm_edit_task)
        view.cancel_requested.connect(self._cancel_edit_task)
        view.retry_requested.connect(self._retry_edit_task)
        view.regenerate_requested.connect(self._regenerate_edit_task)
        view.suggest_requested.connect(self._suggest_incremental_edit)
        view.requirements_changed.connect(self._on_task_requirements_changed)
        view.transcript_choose_requested.connect(self._choose_transcript)
        view.transcript_model_requested.connect(
            self._on_transcript_model_requested
        )
        view.evidence_allow_requested.connect(self._allow_followup_category)
        view.evidence_refuse_requested.connect(self._refuse_followup_category)
        view.revision_requested.connect(self._revise_candidate)
        self.edit_view = view
        return view

    def _mode(self) -> AiAssistantMode:
        try:
            return AiAssistantMode(self._mode_value)
        except (TypeError, ValueError):  # pragma: no cover - closed enum above
            return AiAssistantMode.CHAT

    def _select_mode(self, value: str) -> None:
        """Take one explicit mode choice from the visible segmented row."""

        button = self._mode_buttons.get(value)
        if button is not None:
            button.setChecked(True)
        self._mode_value = value
        self._on_mode_changed()

    def _on_mode_changed(self) -> None:
        """Switch the routing of Send; a running task keeps its surface."""

        if self._task_updating or self._ai_shutdown:
            return
        owner = self.ai_session.edit_task
        if owner.in_flight:
            self._task_updating = True
            try:
                self._mode_value = AiAssistantMode.EDIT.value
                self._mode_buttons[
                    AiAssistantMode.EDIT.value
                ].setChecked(True)
            finally:
                self._task_updating = False
            return
        owner.set_mode(self._mode())
        self._sync_mode_copy()
        self._render_edit_task()
        self._sync_conversation()

    def _sync_mode_copy(self) -> None:
        """Project the mode into the input copy, never into hidden behaviour."""

        mode = self._mode()
        edit = mode is AiAssistantMode.EDIT
        command = mode is AiAssistantMode.COMMAND
        # Every explicit entry stays on screen in every mode: a hidden control
        # is a hidden capability. Entries this state cannot use stay visible
        # and disabled with their own reason.
        self.task_bar.setVisible(True)
        self.send_button.setText(
            self.tr("Start edit")
            if edit
            else self.tr("Run edit")
            if command
            else self.tr("Send")
        )
        action = (
            self.tr("Review and start one edit task")
            if edit
            else self.tr(
                "Send one edit instruction and write the validated result"
            )
            if command
            else self.tr("Send the message")
        )
        self.send_button.setAccessibleName(action)
        status = self._provider_status
        if status is not None and status.ready:
            self.send_button.setToolTip(action)
        self.draft.setPlaceholderText(
            self.tr("Describe the cut to build…")
            if edit
            else self.tr("One edit command…")
            if command
            else self.tr("Ask about the cut…")
        )
        self.mode_select.setEnabled(
            not self.ai_session.edit_task.in_flight
        )
        # The pre-send brief names what this mode does, so it is re-rendered
        # whenever the mode changes.
        self.refresh_asset_context()

    def _review_correctable(self, task: AiEditTask) -> bool:
        """Whether a failed local evidence step may still be corrected here.

        Only a failure of the *local* transcript step qualifies: nothing was
        read, sent or written, so choosing another transcript source returns to
        the same review. Every other failure keeps its own Retry surface.
        """

        owner = self.ai_session.edit_task
        failure = owner.failure
        return (
            failure is not None
            and failure.stage is AiEditFailureStage.SPEECH
            and task.requirements.transcript is not None
        )

    def _on_task_requirements_changed(self) -> None:
        """Re-freeze the open review when the user changes its requirements."""

        if self._task_updating or self._ai_shutdown:
            return
        owner = self.ai_session.edit_task
        task = owner.task
        if task is None:
            return
        if not owner.review_open and not self._review_correctable(task):
            return
        if not self._ensure_task_service(task):
            return
        requirements = self._task_requirements()
        if requirements is None:
            return
        source = self._candidate_source
        try:
            snapshot = None if source is None else source()
        except Exception:  # noqa: BLE001 - an unreadable baseline is stale
            snapshot = None
        if snapshot is not None:
            self._task_voiceover = self._resolve_task_voiceover(snapshot)
        if self._task_longform_plan is not None:
            if snapshot is not None:
                self._task_longform_plan = self._build_longform_review_plan(
                    snapshot,
                    task.target,
                    task.service,
                    requirements,
                    task.request_text,
                )
        longform = (
            self.edit_view.longform_check.isVisible()
            and self.edit_view.longform_checked()
            and self._task_longform_plan is not None
        )
        plan = (
            None
            if longform or requirements.transcript is not None
            else self._task_plan
            if self.edit_view.analysis_checked()
            else None
        )
        try:
            owner.update_review(
                requirements=requirements,
                visual_plan=plan,
                longform_plan=self._task_longform_plan if longform else None,
                voiceover=(
                    self._task_voiceover
                    if requirements.transcript is not None
                    else None
                ),
            )
        except (AiEditTaskError, ValueError):  # pragma: no cover - invariant
            return
        self._render_edit_task()

    def _task_requirements(self) -> AiEditTaskRequirements | None:
        """Read the review's requirements, refusing an unusable length."""

        text = self.edit_view.duration_text()
        seconds: Time | None = None
        if text:
            try:
                seconds = Time.seconds(text)
            except (CoreError, ValueError, ZeroDivisionError):
                self.status.setText(
                    self.tr(
                        "Enter the target length as an exact number of "
                        "seconds, or leave it empty to let the assistant "
                        "choose."
                    )
                )
                return None
            if seconds <= Time.zero():
                self.status.setText(
                    self.tr("The target length must be longer than 0 s.")
                )
                return None
        self._task_transcript_source = AiTranscriptSource(
            self.edit_view.transcript_source()
        )
        transcript_text = self.edit_view.transcript_text()
        if self._task_transcript_source is AiTranscriptSource.LOCAL_ASR:
            self._task_transcript = local_asr_selection(self._transcript_model_id)
        else:
            self._task_transcript = (
                None
                if not transcript_text
                else srt_transcript_selection(transcript_text)
            )
        try:
            return AiEditTaskRequirements(
                target_seconds=seconds,
                audio=self.edit_view.audio_policy(),
                transcript=self._task_transcript,
            )
        except (AiEditTaskError, TypeError):
            return None

    def _resolve_edit_task_target(
        self,
        snapshot: AiCandidateSnapshot,
    ) -> tuple[
        AiCandidateKind,
        AiCandidateTarget | AiIncrementalTarget | None,
        AiCandidateError | None,
    ]:
        """Decide the closed candidate format of one Edit-mode task.

        The two existing local authorities stay the only ones that decide what
        a request may contain: an empty target Sequence resolves the sequential
        rough cut, and a Sequence that already carries content resolves the
        incremental edit. The routing is therefore the existing typed refusal
        of the rough cut (``TARGET_SEQUENCE_NOT_EMPTY``) rather than a second
        rule that could disagree with it. Nothing is cleared, overwritten or
        re-ordered: a request that neither format can serve is refused with its
        own reason.
        """

        try:
            return (
                AiCandidateKind.ROUGH_CUT,
                resolve_candidate_target(
                    snapshot,
                    scope=self._candidate_scope(),
                    selected_asset_ids=self._candidate_selection(),
                ),
                None,
            )
        except AiCandidateError as error:
            if error.code is not AiCandidateErrorCode.TARGET_SEQUENCE_NOT_EMPTY:
                return AiCandidateKind.ROUGH_CUT, None, error
        try:
            return (
                AiCandidateKind.TIMELINE_EDIT,
                resolve_incremental_target(
                    snapshot,
                    scope=self._candidate_scope(),
                    selected_asset_ids=self._candidate_selection(),
                ),
                None,
            )
        except AiCandidateError as error:
            return AiCandidateKind.TIMELINE_EDIT, None, error

    def _task_visual_plan(
        self,
        snapshot: AiCandidateSnapshot,
        target: AiCandidateTarget | AiIncrementalTarget,
        service: AiEditServiceTarget,
    ) -> tuple[AiVisualSamplingPlan | None, str]:
        """Freeze the frame analysis of exactly these authorized assets.

        Returns the plan and, when no plan can exist, the reason the review
        must show. Nothing is decoded or sent here. The endpoint and image model
        come from the same frozen service target the review discloses, so the
        plan can never describe a different destination than the confirmation.
        """

        if not service.vision_model:
            return None, self.tr(
                "No image model is configured, so no frames can be analyzed."
            )
        try:
            plan = build_visual_sampling_plan(
                snapshot,
                scope=self._candidate_scope(),
                selected_asset_ids=self._candidate_selection(),
                vision_model=service.vision_model,
                endpoint=service.endpoint,
            )
        except AiVisualError as error:
            return None, analysis_error_text(error)
        except Exception:  # noqa: BLE001 - typed refusals only
            return None, self.tr(
                "The authorized assets cannot be analyzed right now."
            )
        if not plan_matches_authorization(target, plan):
            return None, self.tr(
                "Some authorized assets have no single confirmed video stream "
                "or no known media baseline, so an analysis of exactly these "
                "assets cannot be produced."
            )
        return plan, ""

    def _build_longform_review_plan(
        self,
        snapshot: AiCandidateSnapshot,
        target: AiCandidateTarget | AiIncrementalTarget,
        service: AiEditServiceTarget,
        requirements: AiEditTaskRequirements,
        request_text: str,
    ) -> AiLongformPlan | None:
        """Freeze the chunk grid together with the exact goal of this review."""

        if not isinstance(target, AiCandidateTarget):
            return None
        goal = compose_edit_request_text(request_text, requirements)
        try:
            return build_longform_plan(
                snapshot,
                scope=self._candidate_scope(),
                selected_asset_ids=self._candidate_selection(),
                vision_model=service.vision_model,
                endpoint=service.endpoint,
                request_text=goal,
            )
        except (AiLongformError, AiVisualError, ValueError):
            return None

    def _reusable_task_analysis(
        self,
        task: AiEditTask,
    ) -> AiVisualAnalysis | None:
        """An existing analysis usable only when it matches this task exactly."""

        analysis = self._current_analysis()
        if analysis is None:
            return None
        if task.visual_plan is None or analysis.binding != task.visual_plan:
            return None
        if tuple(analysis.binding.authorized_asset_ids) != (
            task.authorized_asset_ids
        ):
            return None
        return analysis

    def _task_service_target(self) -> AiEditServiceTarget | None:
        """The destination the settings currently describe, or None.

        It is the non-secret half only (provider kind, endpoint, text model and
        image model); the API key stays with the credential owner and is never
        read, copied or compared here.
        """

        try:
            return service_target_from_config(
                self.ai_session.provider_config()
            )
        except AiProviderConfigError:
            return None

    def _task_service_label(self, service: AiEditServiceTarget) -> str:
        """A readable name for the destination the review is really using."""

        for preset in AI_PROVIDER_PRESETS:
            if preset.endpoint.rstrip("/") == service.endpoint:
                return preset.name
        return self.tr("a custom service")

    def _ensure_task_service(self, task: AiEditTask) -> bool:
        """Re-check the frozen destination at a boundary that really sends.

        A settings change is a change of destination, so the confirmed text,
        assets, frames and analysis are not resent to it: the task ends as
        ``TARGET_CHANGED`` and the user has to review a new one.
        """

        owner = self.ai_session.edit_task
        service = self._task_service_target()
        if service is None:
            owner.abandon_target_changed(task.task_id)
            self._stop_task_target_changed()
            return False
        try:
            owner.require_service(task.task_id, service)
        except AiEditTaskError:
            self._stop_task_target_changed()
            return False
        return True

    def _stop_task_target_changed(self) -> None:
        """End the task without sending any of its frozen data anywhere new."""

        owner = self.ai_session.edit_task
        task = owner.task
        if task is not None:
            owner.abandon_target_changed(task.task_id)
        if self._task_generation:
            self._task_generation = False
            self._candidate_request_id = None
        if self._task_owns_analysis:
            self._analysis_request_id = None
            self._analysis_context = None
            self._analysis_sampling = False
            self._analysis_sampling_is_local = False
            self._longform_run = None
            self._longform_batch = None
            self._active_longform_batch = None
            self._longform_context = None
            self._longform_request_id = None
            self.ai_session.cancel_sampling()
        self._followup.close()
        self._followup_round = None
        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        self._task_detail = ""
        self._render_edit_task()
        self._render_analysis()
        self._sync_conversation()

    def _task_assets_text(self, task: AiEditTask) -> str:
        by_id = {asset.id: asset for asset in task.target.project.assets}
        names = [
            by_id[asset_id].user_metadata.display_name_for(
                by_id[asset_id].name
            )
            for asset_id in task.authorized_asset_ids
            if asset_id in by_id
        ]
        return ", ".join(names)

    def _task_track_text(self, task: AiEditTask) -> str:
        """Which track the written Clips land on, read from the frozen value."""

        project = task.target.project
        if task.kind is AiCandidateKind.TIMELINE_EDIT:
            names = [
                self.tr("existing track {name}").format(name=track.name)
                for track in project.timeline.tracks
                if track.id in task.target.binding.authorized_track_ids
            ]
            return ", ".join(names) or self.tr("no editable Media track")
        track_id = project.sequence.main_media_track_id
        if track_id is None:
            return self.tr("a new Media track")
        try:
            return project.timeline.get_track(track_id).name
        except Exception:  # noqa: BLE001 - a missing track is not fatal
            return self.tr("a new Media track")

    def _task_summary(
        self,
        task: AiEditTask,
        *,
        reuses_analysis: bool,
    ) -> str:
        """The reviewed facts of one task; no time conversion happens in Qt."""

        project = task.target.project
        duration = task.requirements.target_seconds
        if duration is None:
            length_text = self.tr(
                "not set - the assistant decides from the material "
                "(default)"
            )
        else:
            length_text = self.tr("{seconds} s").format(
                seconds=format_exact_seconds(duration)
            )
        if task.requirements.audio is AiEditAudioPolicy.ORIGINAL:
            audio_text = self.tr("keep the original audio")
        elif task.requirements.audio is AiEditAudioPolicy.SILENT:
            audio_text = self.tr("silent")
        else:
            audio_text = self.tr("the assistant chooses per segment")
        if task.longform_plan is not None:
            basis_text = self.tr(
                "bounded long-form scan of the authorized source time, then "
                "automatic closer looks at the selected windows"
            )
        elif task.visual_plan is None:
            basis_text = self.tr(
                "metadata only - no pictures and no visual evidence"
            )
            if self._task_plan_error:
                basis_text = self.tr(
                    "metadata only - {reason}"
                ).format(reason=self._task_plan_error)
        elif reuses_analysis:
            basis_text = self.tr(
                "{frames} authorized representative frames that were already "
                "analyzed for exactly these assets (reused, not re-sent)"
            ).format(frames=task.visual_plan.frame_count)
        else:
            basis_text = self.tr(
                "{frames} authorized representative frames of {assets} "
                "asset(s), analyzed by {model}"
            ).format(
                frames=task.visual_plan.frame_count,
                assets=task.visual_plan.asset_count,
                model=task.visual_plan.vision_model,
            )
        lines = [
            self.tr("Target Sequence: {name}").format(
                name=project.sequence.name
            ),
            self.tr("Target track: {track}").format(
                track=self._task_track_text(task)
            ),
            self.tr("Authorized assets ({count}): {names}").format(
                count=len(task.authorized_asset_ids),
                names=self._task_assets_text(task),
            ),
            self.tr("Target length: {value}").format(value=length_text),
            self.tr("Audio: {value}").format(value=audio_text),
            self.tr("Generation basis: {value}").format(value=basis_text),
            self.tr("Candidate format: {value}").format(
                value=(
                    self.tr(
                        "sequential rough cut - new Clips on one Media track "
                        "starting at 0 s"
                    )
                    if task.kind is AiCandidateKind.ROUGH_CUT
                    else self.tr(
                        "incremental timeline edit - structural changes to the "
                        "existing Clips only, nothing is cleared, overwritten "
                        "or re-ordered wholesale"
                    )
                )
            ),
            self.tr(
                "Text request to {provider} at {endpoint}, model {model}."
            ).format(
                provider=self._task_service_label(task.service),
                endpoint=task.service.endpoint,
                model=task.service.model,
            ),
        ]
        selection = task.requirements.transcript
        if selection is not None:
            lines.append(
                self.tr(
                    "Transcription basis: the timed transcript {name} is read "
                    "locally, and Movix measures the take's pauses from its "
                    "own audio on this machine. No audio, media file or path "
                    "is uploaded; only the transcript text and the pause list "
                    "go to the text model."
                ).format(name=selection.name)
            )
            lines.append(
                self.tr(
                    "Cut rule: every in/out point must land inside a measured "
                    "pause, so a sentence is never cut in half."
                )
            )
        if task.visual_plan is not None or task.longform_plan is not None:
            lines.append(
                self.tr(
                    "Image request to {provider} at {endpoint}, image model "
                    "{model}."
                ).format(
                    provider=self._task_service_label(task.service),
                    endpoint=task.service.endpoint,
                    model=task.service.vision_model,
                )
            )
        if task.longform_plan is not None:
            lines.extend(["", task.longform_plan.review_text()])
        lines.extend(
            [
                "",
                self.tr(
                    "Confirming this task authorizes reading the transcript, "
                    "measuring the take's pauses, generating the cut and "
                    "presenting it in an isolated preview. Nothing is written "
                    "until you press Apply on that preview; the write is one "
                    "editing transaction and one Undo removes the whole batch."
                )
                if task.preview_before_apply
                else self.tr(
                    "Confirming this task authorizes generating and writing "
                    "the resulting Clips into this Project in one editing "
                    "transaction. If any step fails, the Project, its history "
                    "and its revision are left unchanged. One Undo removes the "
                    "whole written batch."
                ),
                "",
                self.tr("Request text sent to the provider:"),
                task.message,
            ]
        )
        if task.visual_plan is not None and not reuses_analysis:
            lines.append("")
            lines.append(_plan_text(task.visual_plan))
        return "\n".join(lines)

    def _show_task_refusal(self, error: AiCandidateError) -> None:
        """Refuse before Send: the Edit mode never touches a used Sequence."""

        owner = self.ai_session.edit_task
        if owner.task is not None and not owner.in_flight:
            # A settled task of the previous attempt must not hide the refusal
            # of this one: the refusal describes the request the user just made.
            self._clear_task_state()
        self._task_refusal = error
        self._render_edit_task()
        self._sync_conversation()

    def _start_edit_task(self) -> None:
        """Open the one review of an Edit-mode Send; nothing is sent yet."""

        if self._ai_shutdown or not self.ai_session.can_send:
            return
        owner = self.ai_session.edit_task
        if owner.in_flight:
            return
        text = self.draft.toPlainText().strip()
        if not text:
            self.status.setText(
                self.tr(
                    "Describe the edit you want first, for example a 60 "
                    "second highlight reel with the original audio."
                )
            )
            return
        source = self._candidate_source
        if source is None:
            self._show_task_refusal(
                AiCandidateError(AiCandidateErrorCode.STALE)
            )
            return
        try:
            snapshot = source()
            kind, target, refusal = self._resolve_edit_task_target(snapshot)
        except Exception:  # noqa: BLE001 - never crash the panel
            self._show_task_refusal(
                AiCandidateError(AiCandidateErrorCode.STALE)
            )
            return
        if target is None:
            self._show_task_refusal(
                refusal or AiCandidateError(AiCandidateErrorCode.STALE)
            )
            return
        service = self._task_service_target()
        if service is None:
            # Without a validated destination there is nothing to review: the
            # draft stays and the settings entry explains what to fix.
            self.status.setText(
                provider_problem_text(AiFailureCode.NOT_CONFIGURED)
            )
            return
        requirements = self._task_requirements()
        if requirements is None:
            return
        self._task_voiceover = self._resolve_task_voiceover(snapshot)
        plan, problem = self._task_visual_plan(snapshot, target, service)
        self._task_plan = plan
        self._task_plan_error = problem
        self._task_longform_plan = self._build_longform_review_plan(
            snapshot, target, service, requirements, text
        )
        self._task_updating = True
        try:
            self.edit_view.longform_check.setVisible(
                self._task_longform_plan is not None
            )
            self.edit_view.longform_check.setChecked(False)
            self.edit_view.analysis_check.setChecked(plan is not None)
        finally:
            self._task_updating = False
        try:
            task = owner.begin(
                kind=kind,
                target=target,
                scope=self._candidate_scope(),
                selected_asset_ids=self._candidate_selection(),
                request_text=text,
                requirements=requirements,
                service=service,
                visual_plan=(
                    None if requirements.transcript is not None else plan
                ),
                longform_plan=None,
                voiceover=(
                    self._task_voiceover
                    if requirements.transcript is not None
                    else None
                ),
            )
        except (AiEditTaskError, ValueError) as error:
            self.status.setText(
                self.tr("The edit task could not be prepared: {reason}").format(
                    reason=_task_error_text(error)
                )
            )
            return
        self._task_refusal = None
        self._task_detail = ""
        self._task_owns_analysis = False
        self._task_generation = False
        self._task_apply_pending = None
        self._task_reuses_analysis = (
            self._reusable_task_analysis(task) is not None
        )
        self.draft.clear()
        self._render_edit_task()
        self._sync_conversation()

    def _confirm_edit_task(self) -> None:
        """The one confirmation: authorize the steps and run the first one."""

        if self._ai_shutdown or not self.ai_session.can_send:
            return
        owner = self.ai_session.edit_task
        task = owner.task
        if task is None or not owner.review_open:
            return
        requirements = self._task_requirements()
        if requirements is None:
            return
        if (
            requirements != task.requirements
            and self._task_longform_plan is not None
        ):
            source = self._candidate_source
            try:
                snapshot = None if source is None else source()
            except Exception:  # noqa: BLE001 - an unreadable baseline is stale
                snapshot = None
            if snapshot is not None:
                self._task_longform_plan = self._build_longform_review_plan(
                    snapshot,
                    task.target,
                    task.service,
                    requirements,
                    task.request_text,
                )
        longform = (
            self.edit_view.longform_check.isVisible()
            and self.edit_view.longform_checked()
            and self._task_longform_plan is not None
        )
        visual = (
            None
            if longform
            else (
                self._task_plan
                if self.edit_view.analysis_checked()
                else None
            )
        )
        if requirements != task.requirements or longform != (
            task.longform_plan is not None
        ) or visual != task.visual_plan:
            try:
                task = owner.update_review(
                    requirements=requirements,
                    visual_plan=visual,
                    longform_plan=self._task_longform_plan if longform else None,
                    voiceover=(
                        self._task_voiceover
                        if requirements.transcript is not None
                        else None
                    ),
                )
            except (AiEditTaskError, ValueError):  # pragma: no cover
                return
        try:
            step = owner.confirm(task.task_id)
        except AiEditTaskError:
            return
        self._begin_followup_session(task)
        self._task_detail = ""
        if step is AiEditTaskStep.TRANSCRIBE:
            self._begin_task_speech(task)
            self._render_edit_task()
            self._sync_conversation()
            return
        if step is AiEditTaskStep.SCAN:
            self._begin_longform_scan(task)
            self._render_edit_task()
            self._sync_conversation()
            return
        if step is AiEditTaskStep.ANALYZE:
            reused = self._reusable_task_analysis(task)
            self._task_reuses_analysis = reused is not None
            if reused is not None:
                step = owner.frames_succeeded(task.task_id)
            else:
                self._begin_task_frames(task)
                step = AiEditTaskStep.NONE
        if step is AiEditTaskStep.GENERATE:
            self._send_task_generation(task)
        self._render_edit_task()
        self._render_analysis()
        self._sync_conversation()

    def _begin_task_frames(self, task: AiEditTask) -> None:
        """Start decoding exactly the frames the review showed."""

        owner = self.ai_session.edit_task
        plan = task.visual_plan
        if plan is None:  # pragma: no cover - step implies a plan
            return
        if not self._ensure_task_service(task):
            return
        self._task_owns_analysis = True
        self._analysis_plan = plan
        self._review_active = False
        self._analysis_context = None
        self._analysis_request_id = None
        self._analysis_request_is_local = False
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._analysis_sampling = True
        self._analysis_sampling_is_local = False
        if not self.ai_session.start_sampling(plan):
            self._analysis_sampling = False
            owner.frames_failed(
                task.task_id,
                AiVisualErrorCode.MEDIA_NOT_READY.value,
                retryable=True,
            )

    def _begin_longform_scan(self, task: AiEditTask) -> None:
        """Start the confirmed bounded scan; nothing is decoded before this."""

        plan = task.longform_plan
        if plan is None:  # pragma: no cover - step implies the plan
            return
        if not self._ensure_task_service(task):
            return
        self._longform_run = AiLongformRun(plan)
        self._task_owns_analysis = True
        self._analysis_plan = None
        self._analysis_context = None
        self._analysis_request_id = None
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._review_active = False
        self._send_longform_batch(task)

    def _send_longform_batch(self, task: AiEditTask) -> None:
        """Dispatch exactly one bounded batch, or close the evidence step."""

        run = self._longform_run
        if run is None:
            return
        if not self._ensure_task_service(task):
            return
        batch = run.next_batch()
        if batch is None:
            if run.has_pending_work():
                owner = self.ai_session.edit_task
                owner.budget_exhausted(
                    task.task_id,
                    AiLongformErrorCode.BUDGET_EXCEEDED.value,
                )
                self._render_edit_task()
                return
            self._complete_longform(task)
            return
        if not run.can_send(batch):
            owner = self.ai_session.edit_task
            owner.budget_exhausted(
                task.task_id,
                AiLongformErrorCode.BUDGET_EXCEEDED.value,
            )
            self._longform_batch = None
            self._render_edit_task()
            return
        self._longform_batch = batch
        self._active_longform_batch = batch
        self._longform_context = None
        self._longform_request_id = None
        self._analysis_sampling = True
        self._analysis_sampling_is_local = False
        if not self.ai_session.start_sampling(batch.plan):
            self._analysis_sampling = False
            self._longform_batch = None
            self._fail_longform_batch(
                task,
                "ai_visual_media_not_ready",
                retryable=True,
            )

    def _fail_longform_batch(
        self,
        task: AiEditTask,
        code: str,
        *,
        retryable: bool,
    ) -> None:
        """Fail the current batch only; successful batches stay reusable."""

        owner = self.ai_session.edit_task
        batch = self._longform_batch or self._active_longform_batch
        self._longform_batch = None
        self._active_longform_batch = None
        self._analysis_sampling = False
        self._longform_request_id = None
        self._longform_context = None
        run = self._longform_run
        if run is not None and batch is not None:
            try:
                run.fail(batch, AiLongformErrorCode.STALE)
            except AiLongformError:  # pragma: no cover - closed state
                pass
        if owner.phase is AiEditTaskPhase.SCANNING:
            owner.scan_failed(task.task_id, code, retryable=retryable)
        elif owner.phase is AiEditTaskPhase.INSPECTING:
            owner.inspection_failed(task.task_id, code, retryable=retryable)
        self._task_detail = code
        self._render_edit_task()

    def _complete_longform(self, task: AiEditTask) -> None:
        """Reduce accepted batches and continue the confirmed task."""

        owner = self.ai_session.edit_task
        run = self._longform_run
        if run is None:
            return
        try:
            analysis = run.summary()
            self.ai_session.present_analysis(analysis)
        except AiLongformError as error:
            self._fail_longform_batch(task, error.code.value, retryable=True)
            return
        self.refresh_analysis()
        if owner.phase is AiEditTaskPhase.SCANNING:
            step = owner.scan_succeeded(
                task.task_id, needs_inspection=False
            )
        else:
            step = owner.inspection_succeeded(task.task_id)
        if step is AiEditTaskStep.GENERATE:
            self._send_task_generation(task)
        self._render_edit_task()

    def _on_longform_samples(self, task: AiEditTask, result: object) -> None:
        """Encode one batch's frozen samples and send only that batch."""

        batch = self._longform_batch
        if batch is None:  # pragma: no cover - guarded by the caller
            return
        self._longform_batch = None
        self._analysis_sampling = False
        owner = self.ai_session.edit_task
        if owner.task is None or owner.task.task_id != task.task_id:
            return
        if owner.phase not in {
            AiEditTaskPhase.SCANNING,
            AiEditTaskPhase.INSPECTING,
        }:
            return
        if not isinstance(result, AiVisualSamples):
            code = (
                result.code.value
                if isinstance(result, AiVisualError)
                else AiVisualErrorCode.SAMPLING_FAILED.value
            )
            self._fail_longform_batch(task, code, retryable=True)
            return
        try:
            context = build_longform_context(result, batch=batch)
        except AiLongformError as error:
            self._fail_longform_batch(task, error.code.value, retryable=True)
            return
        run = self._longform_run
        if run is None:  # pragma: no cover - step implies a run
            return
        image_bytes = sum(len(frame.png_bytes) for frame in result.frames)
        if not run.can_send_with_bytes(batch, image_bytes):
            self._fail_longform_batch(
                task,
                AiLongformErrorCode.BUDGET_EXCEEDED.value,
                retryable=False,
            )
            return
        try:
            request_id = self.ai_session.send(
                context.user_text, asset_context=context
            )
        except AiConversationError as error:
            # The request never started: decoding happened locally but no
            # picture was uploaded, so no usage is charged.
            self._task_detail = conversation_error_text(error)
            self._fail_longform_batch(
                task, error.code.value, retryable=True
            )
            return
        run.reserve(batch, image_bytes)
        self._longform_request_id = request_id
        self._longform_context = context
        self._last_event = None
        self._render_edit_task()

    def _finish_longform_request(self, event: AiStreamEvent) -> None:
        """Accept one whole long-form answer or fail only its batch."""

        request_id = self._longform_request_id
        if request_id is None or event.request_id != request_id:
            return
        self._longform_request_id = None
        context = self._longform_context
        self._longform_context = None
        batch = getattr(context, "plan", None)
        owner = self.ai_session.edit_task
        task = owner.task
        run = self._longform_run
        if task is None or run is None or context is None:
            return
        if owner.phase not in {
            AiEditTaskPhase.SCANNING,
            AiEditTaskPhase.INSPECTING,
        }:
            return
        # The plan identity is what proves this is the batch the panel sent.
        current = self._active_longform_batch
        if current is None or current.plan is not batch:
            return
        if event.kind is not AiStreamEventKind.REQUEST_FINISHED:
            code = (
                AiVisualErrorCode.PROVIDER_FAILED.value
                if event.kind is AiStreamEventKind.REQUEST_FAILED
                else AiVisualErrorCode.STALE.value
            )
            self._task_detail = (
                failure_text(event.failure)
                if event.kind is AiStreamEventKind.REQUEST_FAILED
                else ""
            )
            self._fail_longform_batch(
                task,
                code,
                retryable=event.kind is AiStreamEventKind.REQUEST_FAILED,
            )
            return
        message = self._last_assistant_message()
        if message is None:
            self._fail_longform_batch(
                task,
                AiLongformErrorCode.RESPONSE_MISSING.value,
                retryable=True,
            )
            return
        try:
            result = parse_longform_response(
                getattr(message, "text", ""),
                batch=current,
                context=context,
                project=self._candidate_project_for_parse(),
                request_id=request_id,
                image_bytes=context.image_bytes,
            )
            run.accept(result)
        except (AiLongformError, AiVisualError, ValueError) as error:
            code = getattr(error, "code", None)
            self._fail_longform_batch(
                task,
                code.value if code is not None else "ai_longform_response_unreadable",
                retryable=True,
            )
            return
        self._active_longform_batch = None
        if owner.phase is AiEditTaskPhase.SCANNING:
            step = owner.scan_succeeded(
                task.task_id,
                needs_inspection=bool(run.candidate_windows),
            )
            if step is AiEditTaskStep.INSPECT:
                self._send_longform_batch(task)
                return
            self._complete_longform(task)
            return
        self._send_longform_batch(task)

    def _send_task_generation(self, task: AiEditTask) -> None:
        """Send the frozen generation request of this task."""

        if not self._ensure_task_service(task):
            return
        analysis = (
            self._current_analysis() if task.analyze_frames else None
        )
        if task.analyze_frames and analysis is None:
            self._fail_task_generation(
                task, AiCandidateErrorCode.STALE
            )
            return
        try:
            context: AiCandidateContext | AiIncrementalContext
            if task.kind is AiCandidateKind.TIMELINE_EDIT:
                context = build_incremental_request_context(
                    target=task.target,
                    scope=task.scope,
                    selected_asset_ids=task.selected_asset_ids,
                    analysis=analysis,
                )
            else:
                context = build_candidate_request_context(
                    target=task.target,
                    scope=task.scope,
                    selected_asset_ids=task.selected_asset_ids,
                    analysis=analysis,
                    speech=task.speech,
                    evidence=self._task_evidence_supplement(task),
                )
        except AiCandidateError as error:
            self._fail_task_generation(task, error.code)
            return
        except Exception:  # noqa: BLE001 - typed refusals only
            self._fail_task_generation(task, AiCandidateErrorCode.STALE)
            return
        # The frozen format of this task is the one the answer is parsed as, so
        # a task can never present a candidate of another closed format.
        if task.kind is AiCandidateKind.TIMELINE_EDIT:
            self._incremental_context = context  # type: ignore[assignment]
            self._candidate_context = None
        else:
            self._candidate_context = context  # type: ignore[assignment]
            self._incremental_context = None
        self._candidate_kind = task.kind
        self._candidate_request_text = task.message
        self._candidate_failure = None
        self._candidate_retryable = False
        self._candidate_previewing = False
        self._task_generation = True
        try:
            request_id = self.ai_session.send(
                task.message, asset_context=context
            )
        except AiConversationError as error:
            # The request never started: this is a typed failed step with its own
            # Retry, not a running task and never an unhandled exception.
            self._task_generation = False
            self._task_detail = conversation_error_text(error)
            self.ai_session.edit_task.generation_failed(
                task.task_id,
                error.code.value,
                retryable=True,
            )
            self._render_edit_task()
            self._sync_conversation()
            return
        self._candidate_request_id = request_id
        self._last_event = None
        self.refresh_asset_context(task.target.project)

    def _edit_task_or_none(self) -> AiEditTask | None:
        return self.ai_session.edit_task.task

    # -- bounded read-only evidence follow-up --------------------------------

    def _begin_followup_session(self, task: AiEditTask) -> None:
        """Freeze the follow-up authorization of the task just confirmed.

        The budget, the readable intervals and the media revision tokens come
        from the task the review already froze. A task whose authorized Assets
        cannot be read at all simply has no follow-up: the metadata-only task
        keeps working exactly as before.
        """

        self._followup.clear()
        self._followup_round = None
        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        self._followup_round_note = ""
        self._followup_disclosure = ""
        service = self._evidence_service_target(task)
        if service is None:
            return
        categories: set[AiEvidenceCategory] = set()
        grantable: set[AiEvidenceCategory] = set()
        if task.speech is not None:
            # A transcript task is the voice-over evidence strategy: its
            # authorized follow-up reads the transcript window and the measured
            # pauses. Pictures are a *separate* category that needs a new user
            # authorization, so this task never sends one silently.
            categories.update(
                {AiEvidenceCategory.TRANSCRIPT, AiEvidenceCategory.PAUSE}
            )
            grantable.add(AiEvidenceCategory.IMAGE)
        elif task.visual_plan is not None:
            categories.add(AiEvidenceCategory.IMAGE)
        else:
            return
        try:
            project = task.target.project
            binding = evidence_binding(
                task_id=task.task_id,
                identity=task.identity,
                project=project,
                asset_ids=task.authorized_asset_ids,
                edit_rate=project.sequence.program_settings.edit_rate,
                service=service,
                categories=frozenset(categories),
                grantable=frozenset(grantable),
            )
            self._followup.begin(binding, service=service)
        except AiEvidenceFollowupError:
            # No readable interval means no follow-up; the confirmed task keeps
            # its normal steps instead of failing on an optional capability.
            self._followup.clear()

    def _evidence_service_target(self, task: AiEditTask) -> AiEvidenceService | None:
        try:
            return AiEvidenceService(
                provider=task.service.provider,
                endpoint=task.service.endpoint,
                model=task.service.model,
                vision_model=task.service.vision_model,
            )
        except (TypeError, ValueError):  # pragma: no cover - closed config
            return None

    def _task_evidence_supplement(self, task: AiEditTask) -> object:
        """The frozen evidence block the next generation request carries.

        The first request of an eligible task carries the empty follow-up ledger
        plus its fixed rules, so the model knows the only two legal answer
        shapes and their small limits. Later requests carry the accumulated,
        already-validated evidence; a revision carries the revision block.
        """

        if task.revision is not None:
            return revision_supplement(
                task_id=task.task_id, revision=task.revision
            )
        if task.evidence is not None:
            return task.evidence
        if (
            self._followup.binding is not None
            and self._followup.task_id == task.task_id
        ):
            try:
                return evidence_supplement(self._followup)
            except AiEvidenceFollowupError:
                return None
        return None

    def _followup_binding_current(self, task: AiEditTask) -> bool:
        """Re-prove the frozen media revision the round is allowed to read."""

        binding = self._followup.binding
        source = self._candidate_source
        if binding is None or binding.task_id != task.task_id or source is None:
            return False
        try:
            project = source().project
            current = {
                item.asset_id: item.media_token
                for item in evidence_binding(
                    task_id=binding.task_id,
                    identity=binding.identity,
                    project=project,
                    asset_ids=tuple(
                        item.asset_id for item in binding.streams
                    ),
                    edit_rate=binding.edit_rate,
                    service=binding.service,
                    categories=binding.categories,
                    grantable=binding.grantable,
                    limits=binding.limits,
                ).streams
            }
        except Exception:  # noqa: BLE001 - an unreadable baseline is stale
            return False
        return self._followup.watch_media(current, task_id=task.task_id) is False

    def _handle_followup_answer(self, text: str, task: AiEditTask) -> bool:
        """Consume one answer as a bounded evidence request, or hand it on.

        Returns ``True`` when this answer was an evidence request (or a broken
        one): the candidate parser must not see it. ``False`` means the answer
        is the final candidate and keeps the existing, single parsing path.
        """

        try:
            answer = parse_followup_answer(text)
        except AiEvidenceFollowupError as error:
            self._task_generation = False
            self.ai_session.edit_task.evidence_failed(
                task.task_id, error.code.value, retryable=True
            )
            self._task_detail = error.details
            self._render_edit_task()
            self._sync_conversation()
            return True
        if not answer.is_followup:
            return False
        self._task_generation = False
        owner = self.ai_session.edit_task
        if owner.evidence_requested(task.task_id) is AiEditTaskStep.NONE:
            # A cancelled, stale, replaced or already settled task may not read
            # anything; the late answer changes nothing.
            self._render_edit_task()
            self._sync_conversation()
            return True
        if not self._followup_binding_current(task):
            self._fail_task_evidence(task, "ai_evidence_stale")
            return True
        try:
            round_value = self._followup.submit(answer)
        except AiEvidenceFollowupError as error:
            if error.code is AiEvidenceFollowupErrorCode.ROUND_LIMIT:
                # Asking again after the confirmed rounds are used is a typed
                # incomplete result, not a transport failure to retry.
                self._followup_incomplete(
                    task,
                    AiEvidenceIncompleteCode.BUDGET_EXHAUSTED,
                    self.tr(
                        "The assistant kept asking for more evidence after the "
                        "confirmed {rounds} round(s). The task ended with the "
                        "evidence it has; nothing was written."
                    ).format(rounds=self._followup.limits.rounds),
                )
                return True
            retryable = error.code not in {
                AiEvidenceFollowupErrorCode.SERVICE_TARGET_CHANGED,
                AiEvidenceFollowupErrorCode.CLOSED,
                AiEvidenceFollowupErrorCode.STALE,
                AiEvidenceFollowupErrorCode.ROUND_LIMIT,
            }
            self._fail_task_evidence(
                task, error.code.value, retryable=retryable
            )
            return True
        if round_value is None:  # pragma: no cover - parsed above
            return False
        self._followup_round = round_value
        self._followup_disclosure = self._followup_disclosure_text(round_value)
        if round_value.requires_authorization:
            # A new data category needs its own user action: nothing is read
            # and nothing is sent until the user allows it.
            self._followup_round_note = self.tr(
                "The assistant asked for one more kind of local evidence. "
                "Allowing it is a new authorization; declining it keeps the "
                "current evidence and never sends a silent guess."
            )
            self._render_edit_task()
            self._sync_conversation()
            return True
        self._run_followup_round(task, round_value)
        return True

    def _fail_task_evidence(
        self,
        task: AiEditTask,
        code: str,
        *,
        retryable: bool = False,
    ) -> None:
        self._followup_round = None
        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        self.ai_session.edit_task.evidence_failed(
            task.task_id, code, retryable=retryable
        )
        self._render_edit_task()
        self._sync_conversation()

    def _followup_kind_text(self, request: AiEvidenceRequest) -> str:
        if request.kind is AiEvidenceRequestKind.FRAMES:
            return self.tr("Low-resolution representative frames")
        if request.kind is AiEvidenceRequestKind.TRANSCRIPT_WINDOW:
            return self.tr("A short transcript window")
        return self.tr("The measured pause detail")

    def _followup_disclosure_text(self, round_value: AiEvidenceRound) -> str:
        """Exactly what this round would read, send and why."""

        parts: list[str] = []
        for request in round_value.requests:
            parts.append(
                self.tr("{kind} of {asset}: {start}s-{end}s - {reason}").format(
                    kind=self._followup_kind_text(request),
                    asset=self._followup_asset_name_for(request.asset_id),
                    start=format_exact_seconds(request.source_range.start),
                    end=format_exact_seconds(
                        request.source_range.start
                        + request.source_range.duration
                    ),
                    reason=request.reason,
                )
            )
        service = round_value.service
        # A frame request is bounded by the visual sampler, so the disclosed
        # number is bounded by what the task's own budget can still read.
        remaining_frames = max(
            0,
            self._followup.limits.frames - self._followup.usage.frames,
        )
        parts.append(
            self.tr(
                "Round {round} of {rounds}: {requests} request(s), up to "
                "{frames} picture(s) within the remaining budget. Destination: "
                "{provider} {endpoint} ({model})."
            ).format(
                round=round_value.round_index,
                rounds=self._followup.limits.rounds,
                requests=len(round_value.requests),
                frames=min(round_value.frame_count, remaining_frames),
                provider=service.provider,
                endpoint=service.endpoint,
                model=service.model,
            )
        )
        if round_value.pending_categories:
            parts.append(
                self.tr("New data category: {categories}.").format(
                    categories=", ".join(
                        item.value for item in round_value.pending_categories
                    )
                )
            )
        return chr(10).join(parts)

    def _followup_asset_name_for(self, asset_id: str) -> str:
        task = self._edit_task_or_none()
        if task is not None:
            for asset in task.target.project.assets:
                if asset.id == asset_id:
                    return asset.user_metadata.display_name_for(asset.name)
        return asset_id

    def _run_followup_round(
        self, task: AiEditTask, round_value: AiEvidenceRound
    ) -> None:
        """Read exactly the authorized requests, then generate again.

        The screenshot of this round (category, range, reason, frame count and
        destination) is rendered before the first read, so an already-authorized
        round is still disclosed instead of happening silently.
        """

        if self._task_baseline_moved():
            # The Project facts this task was frozen against moved before the
            # round could read anything: nothing is read, sent or written.
            self._followup.close()
            self._followup_round = None
            self._followup_round_note = ""
            self.ai_session.edit_task.mark_stale(task.task_id)
            self._render_edit_task()
            self._sync_conversation()
            return
        self._followup_round_note = self._followup_disclosure
        for request in round_value.requests:
            if request.kind is AiEvidenceRequestKind.FRAMES:
                continue
            self._deliver_speech_evidence(task, request)
        self._followup_frame_request = None
        self._followup_frame_queue = [
            request
            for request in round_value.requests
            if request.kind is AiEvidenceRequestKind.FRAMES
        ]
        if not self._followup_frame_queue:
            self._finish_followup_round(task)
            return
        self._render_edit_task()
        self._start_next_followup_frame(task)

    def _start_next_followup_frame(self, task: AiEditTask | None) -> None:
        """Read the next frames request of this round, or close the round.

        Every request of the round is read through the same authorization,
        service-target, stale and sampling boundary; a request that cannot be
        read keeps its own typed refusal instead of being dropped or failing the
        requests that already succeeded.
        """

        if task is None or self._ai_shutdown:
            self._followup_frame_queue.clear()
            return
        if not self._followup.accepts(task.task_id):
            # Closed, cancelled or stale: nothing else is read.
            self._followup_frame_queue.clear()
            return
        if self._task_baseline_moved():
            self._abandon_followup_frames(task, "ai_evidence_stale")
            return
        if not self._followup_frame_queue:
            self._followup_frame_request = None
            self._analysis_sampling = False
            self._analysis_sampling_is_local = False
            self._finish_followup_round(task)
            return
        request = self._followup_frame_queue.pop(0)
        self._begin_followup_frames(task, request)

    def _refuse_followup_frame(
        self,
        task: AiEditTask,
        request: AiEvidenceRequest,
        code: str,
    ) -> None:
        """One unreadable frames request keeps its typed refusal; keep going."""

        self._followup_frame_request = None
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        self._followup.refuse_request(request.request_id, code=code)
        self._start_next_followup_frame(task)

    def _abandon_followup_frames(self, task: AiEditTask, code: str) -> None:
        """No further frames may be read: refuse the rest, keep what is read."""

        request = self._followup_frame_request
        self._followup_frame_request = None
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        if request is not None:
            self._followup.refuse_request(request.request_id, code=code)
        queued = list(self._followup_frame_queue)
        self._followup_frame_queue.clear()
        for pending in queued:
            self._followup.refuse_request(pending.request_id, code=code)
        self._finish_followup_round(task)

    def _deliver_speech_evidence(
        self, task: AiEditTask, request: AiEvidenceRequest
    ) -> None:
        evidence = task.speech
        if evidence is None:  # pragma: no cover - guarded by the binding
            self._followup.refuse_request(
                request.request_id, code="ai_evidence_unavailable"
            )
            return
        try:
            if request.kind is AiEvidenceRequestKind.TRANSCRIPT_WINDOW:
                payload = transcript_window_payload(
                    evidence, request.source_range
                )
                delivery = AiEvidenceDelivery(
                    request_id=request.request_id,
                    kind=request.kind,
                    covered_range=request.source_range,
                    summary=self.tr(
                        "Transcript lines of the requested window"
                    ),
                    payload_json=json.dumps(payload, ensure_ascii=False),
                    cues=int(payload.get("cue_count") or 0),
                    pauses=0,
                    coverage_limits=tuple(
                        str(item) for item in payload["coverage_limits"]
                    ),
                )
            else:
                payload = pause_detail_payload(
                    evidence, request.source_range
                )
                delivery = AiEvidenceDelivery(
                    request_id=request.request_id,
                    kind=request.kind,
                    covered_range=request.source_range,
                    summary=self.tr(
                        "Measured pauses of the requested window"
                    ),
                    payload_json=json.dumps(payload, ensure_ascii=False),
                    pauses=len(payload["pauses_seconds"]),
                    coverage_limits=tuple(
                        str(item) for item in payload["coverage_limits"]
                    ),
                )
        except (AiVoiceoverError, AiEvidenceFollowupError) as error:
            self._followup.refuse_request(
                request.request_id,
                code=str(
                    getattr(getattr(error, "code", None), "value", "")
                    or "ai_evidence_unavailable"
                ),
            )
            return
        try:
            self._followup.record_delivery(delivery)
        except AiEvidenceFollowupError as error:
            self._followup.refuse_request(
                request.request_id, code=error.code.value
            )

    def _begin_followup_frames(
        self, task: AiEditTask, request: AiEvidenceRequest
    ) -> None:
        """Decode only the requested local range through the media owner.

        Frames are a *separate* category: they may only be read after the user
        authorized pictures for this task, and the request is bounded to one
        already-authorized source interval.
        """

        self._followup_frame_request = request
        if not self._followup.allows(AiEvidenceRequestKind.FRAMES):
            # Defense in depth: a request that was not authorized reads nothing.
            self._refuse_followup_frame(
                task, request, "ai_evidence_category_not_authorized"
            )
            return
        if not self._ensure_task_service(task):
            self._followup_frame_queue.clear()
            self._followup_frame_request = None
            self._stop_task_target_changed()
            return
        source = self._candidate_source
        if source is None:
            self._abandon_followup_frames(task, "ai_evidence_stale")
            return
        try:
            snapshot = source()
            parent, _problem = self._task_visual_plan(
                snapshot, task.target, task.service
            )
            if parent is None:
                self._refuse_followup_frame(
                    task, request, "ai_visual_media_not_ready"
                )
                return
            plan = build_local_visual_sampling_plan(
                parent=parent,
                snapshot=snapshot,
                choice=AiVisualRangeChoice(
                    asset_id=request.asset_id,
                    asset_name=self._followup_asset_name_for(request.asset_id),
                    stream_id=request.stream_id,
                    source_range=request.source_range,
                    reason=request.reason,
                ),
            )
        except (AiVisualError, AiEditTaskError, AiEvidenceFollowupError) as error:
            self._refuse_followup_frame(
                task,
                request,
                str(
                    getattr(getattr(error, "code", None), "value", "")
                    or "ai_visual_media_not_ready"
                ),
            )
            return
        except Exception:  # noqa: BLE001 - typed refusals only
            self._refuse_followup_frame(
                task, request, "ai_visual_media_not_ready"
            )
            return
        self._task_owns_analysis = True
        self._analysis_plan = plan
        self._analysis_context = None
        self._analysis_request_id = None
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
        self._analysis_sampling = True
        self._analysis_sampling_is_local = True
        self._followup_round_note = chr(10).join(
            (
                self._followup_disclosure,
                self.tr(
                    "Decoding only the requested source range for this round..."
                ),
            )
        )
        self._render_edit_task()
        if not self.ai_session.start_sampling(plan):
            self._refuse_followup_frame(
                task, request, "ai_visual_media_not_ready"
            )

    def _finish_followup_round(self, task: AiEditTask) -> None:
        """Freeze the round's evidence and ask for the candidate again."""

        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        # The bounded frame reads of this round are over; no analysis context of
        # it may leak into the next generation or a later user analysis.
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        self._analysis_request_id = None
        self._analysis_request_is_local = False
        self._analysis_context = None
        self._analysis_plan = None
        if self._task_baseline_moved():
            # The Project facts this task was frozen against moved while the
            # evidence was read: the answer is not generated against the new
            # baseline and nothing is written.
            self._followup.close()
            self._followup_round = None
            self.ai_session.edit_task.mark_stale(task.task_id)
            self._render_edit_task()
            self._sync_conversation()
            return
        open_round = self._followup.open_round
        if not self._followup.round_complete and open_round is not None:
            # A request that produced nothing is a typed refusal of that
            # request, not a silent empty result.
            for request in open_round.requests:
                self._followup.refuse_request(
                    request.request_id, code="ai_evidence_unavailable"
                )
        try:
            self._followup.advance()
        except AiEvidenceFollowupError:
            self._followup_incomplete(
                task,
                AiEvidenceIncompleteCode.BUDGET_EXHAUSTED,
                self.tr(
                    "The confirmed follow-up budget ended before the assistant "
                    "could produce a candidate. No Project content was "
                    "written."
                ),
            )
            return
        try:
            supplement = evidence_supplement(self._followup)
        except AiEvidenceFollowupError as error:
            self._followup_incomplete(
                task,
                AiEvidenceIncompleteCode.EVIDENCE_UNAVAILABLE,
                error.code.value,
            )
            return
        self._followup_round = None
        step = self.ai_session.edit_task.evidence_succeeded(
            task.task_id, supplement
        )
        self._followup_disclosure = ""
        if step is not AiEditTaskStep.GENERATE:
            self._render_edit_task()
            self._sync_conversation()
            return
        current = self._edit_task_or_none()
        if current is not None:
            self._send_task_generation(current)
        self._render_edit_task()
        self._sync_conversation()

    def _followup_frame_analysis_running(self) -> bool:
        return self._followup_frame_request is not None

    def _refuse_followup_analysis(self, code: str) -> None:
        """One frames request produced no usable analysis; keep the rest."""

        request = self._followup_frame_request
        task = self._edit_task_or_none()
        self._followup_frame_request = None
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        if task is not None and request is not None:
            self._refuse_followup_frame(task, request, code)

    def _record_followup_frames(self, analysis: AiVisualAnalysis) -> None:
        """Keep one bounded frame result, then read the next request."""

        request = self._followup_frame_request
        task = self._edit_task_or_none()
        self._followup_frame_request = None
        if request is None or task is None:
            return
        asset = next(
            (item for item in analysis.assets if item.asset_id == request.asset_id),
            None,
        )
        if asset is None:
            self._refuse_followup_frame(
                task, request, "ai_visual_no_new_frames"
            )
            return
        payload = {
            "schema": "movix.ai.frame-detail.v1",
            "read_only": True,
            "asset_id": asset.asset_id,
            "stream_id": asset.stream_id,
            "window_seconds": {
                "start": format_exact_seconds(request.source_range.start),
                "end": format_exact_seconds(
                    request.source_range.start + request.source_range.duration
                ),
            },
            "frame_count": len(asset.evidence),
            "frames": [
                {
                    "frame_id": frame.frame_id,
                    "source_seconds": format_exact_seconds(frame.source_time),
                    "role": frame.role,
                    "visible": frame.visible,
                    "tags": list(frame.tags),
                }
                for frame in asset.evidence
            ],
            "description": asset.description,
            "coverage_limits": list(asset.limits),
        }
        try:
            self._followup.record_delivery(
                AiEvidenceDelivery(
                    request_id=request.request_id,
                    kind=request.kind,
                    covered_range=request.source_range,
                    summary=self.tr("Representative frames of the requested range"),
                    payload_json=json.dumps(payload, ensure_ascii=False),
                    frames=len(asset.evidence),
                    coverage_limits=tuple(asset.limits),
                )
            )
        except AiEvidenceFollowupError as error:
            # The budget is a real limit: the request keeps the typed refusal
            # and the frames it would have added are not claimed.
            self._followup.refuse_request(
                request.request_id, code=error.code.value
            )
        self._start_next_followup_frame(task)

    def _followup_incomplete(
        self,
        task: AiEditTask,
        code: AiEvidenceIncompleteCode,
        detail: str,
    ) -> None:
        incomplete = self._followup.mark_incomplete(code, detail=detail)
        # The concrete gap is what the user can act on, so it is shown instead
        # of a generic "budget" sentence.
        self._task_detail = chr(10).join(
            (incomplete.detail,) + incomplete.missing
        )
        self.ai_session.edit_task.evidence_incomplete(
            task.task_id, code.value
        )
        self._followup_round = None
        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        self._render_edit_task()
        self._sync_conversation()

    def _allow_followup_category(self) -> None:
        """The user authorized the new category this round asked for."""

        round_value = self._followup_round
        task = self._edit_task_or_none()
        if round_value is None or task is None or self._ai_shutdown:
            return
        if not any(
            self._followup.grant(category)
            for category in round_value.pending_categories
        ):
            return
        self._run_followup_round(task, round_value)
        self._render_edit_task()
        self._sync_conversation()

    def _refuse_followup_category(self) -> None:
        """The user declined the new category: nothing new is read or sent."""

        round_value = self._followup_round
        task = self._edit_task_or_none()
        if round_value is None or task is None or self._ai_shutdown:
            return
        self._followup.decline_round(
            code=AiEvidenceFollowupErrorCode.CATEGORY_NOT_AUTHORIZED.value,
            detail="the user declined the new data category",
        )
        self._followup_round_note = self.tr(
            "The new data category was declined. Movix will not read or send "
            "it; the assistant continues with the evidence it already has."
        )
        self._finish_followup_round(task)

    def _revise_candidate(self) -> None:
        """Start one capped revision of the candidate the user is previewing."""

        if self._ai_shutdown or not self.ai_session.can_send:
            return
        owner = self.ai_session.edit_task
        task = owner.task
        status = self.ai_session.candidate_status
        if task is None or status.plan is None or not status.presented:
            return
        if owner.phase is not AiEditTaskPhase.PREVIEW:
            return
        reasons = self.edit_view.revision_reasons()
        if not reasons:
            return
        segments = tuple(
            (
                segment.asset_id,
                format_exact_seconds(segment.source_range.start),
                format_exact_seconds(
                    segment.source_range.start
                    + segment.source_range.duration
                ),
            )
            for segment in status.plan.segments
        )
        try:
            revision = self._followup.begin_revision(
                candidate_id=status.plan.candidate_id,
                segments=segments,
                reasons=reasons,
                note=self.edit_view.revision_note_text(),
            )
        except AiEvidenceFollowupError as error:
            self.ai_session.edit_task.revision_refused(
                task.task_id, error.code.value
            )
            self._task_detail = self.tr(
                "The candidate can no longer be revised; the current "
                "candidate is still available to Apply."
            )
            self._render_edit_task()
            self._sync_conversation()
            return
        except ValueError:
            return
        try:
            step = owner.revision_requested(task.task_id, revision)
        except AiEditTaskError:
            return
        if step is not AiEditTaskStep.GENERATE:
            return
        current = owner.task
        if current is not None:
            self._task_generation = False
            self._send_task_generation(current)
        self._render_edit_task()
        self._sync_conversation()

    def _task_baseline_moved(self) -> bool:
        """Whether the facts this task depends on moved under it.

        The judgement is the candidate's own: the frozen authorization and the
        dependency facts of this tab, never the Project revision. A background
        media verification completing during a task therefore leaves the task
        usable, while any fact Apply reads still ends it.
        """

        task = self._edit_task_or_none()
        if task is None:
            return True
        return not self._task_target_current(task, report=False)

    def _finish_task_generation(self) -> None:
        """Settle the generation step and start the confirmed Apply.

        The confirmation the user already gave covers the write, so a validated
        candidate continues into the one editing transaction instead of resting
        on a review that would need a second click. A candidate the local check
        blocked never gets there: the task goes stale and nothing is written.
        """

        owner = self.ai_session.edit_task
        task = owner.task
        self._task_generation = False
        if task is None:
            return
        if self.ai_session.candidate_status.blocked is not None:
            owner.mark_stale(task.task_id)
            self._render_edit_task()
            self._sync_conversation()
            return
        try:
            step = owner.generation_succeeded(task.task_id)
        except AiEditTaskError:  # pragma: no cover - task already settled
            self._render_edit_task()
            self._sync_conversation()
            return
        self._render_edit_task()
        self._render_candidate()
        self._sync_conversation()
        if step is AiEditTaskStep.APPLY:
            self._schedule_task_apply(task)

    def _schedule_task_apply(self, task: AiEditTask) -> None:
        """Queue the one Apply after the current event has been delivered.

        Committing inside the stream-finished handler would run the editing
        transaction (and its own event pumping) re-entrantly. The next turn is
        not a new authorization: :meth:`_apply_task_candidate` re-checks the
        same task, its phase and the candidate's current applicability.
        """

        self._task_apply_pending = task.task_id
        QTimer.singleShot(0, self._apply_task_candidate)

    def _apply_task_candidate(self) -> None:
        """Commit the validated candidate of the confirmed task, once."""

        task_id = self._task_apply_pending
        self._task_apply_pending = None
        if task_id is None or self._ai_shutdown:
            return
        owner = self.ai_session.edit_task
        task = owner.task
        if (
            task is None
            or task.task_id != task_id
            or owner.phase is not AiEditTaskPhase.APPLYING
        ):
            # A cancelled, closed, replaced or stale task keeps its right to
            # withdraw: a queued Apply of it never writes anything.
            return
        if not self._ensure_task_service(task):
            return
        status = self.ai_session.candidate_status
        plan = status.plan
        if plan is None or not status.can_apply:
            owner.apply_failed(
                task.task_id,
                (
                    status.blocked
                    or AiCandidateErrorCode.STALE
                ).value,
            )
            self._render_edit_task()
            self._sync_conversation()
            return
        # The one Apply channel of this tab: the composition root re-checks the
        # candidate against the current Project and commits the same operation
        # batch through the single editing transaction. The emitting call is the
        # only window in which this Apply is the automatic one, so the task
        # identity is recorded for exactly that window.
        self._automatic_apply_task_id = task.task_id
        try:
            self.candidate_apply_requested.emit(plan)
        finally:
            self._automatic_apply_task_id = None

    def authorize_task_apply(self, plan: object) -> bool:
        """Prove, at the commit boundary, that this Apply still owns its task.

        :meth:`_apply_task_candidate` checks the same facts before it emits,
        but the composition root still commits the input method and delivers
        pending events before it dispatches. A Stop, a close, a replaced task,
        a changed destination or a refreshed candidate lands in that window, so
        the automatic write re-proves here - after the last event-processing
        window and before the one editing transaction - that the confirmed task
        still holds its apply right for exactly this candidate.

        A refusal writes nothing and settles what the panel can honestly show:
        a withdrawn task keeps its withdrawal, and an inapplicable candidate
        keeps its typed reason. A manual Apply that no task is driving never
        reaches this proof, so the explicit Apply of an existing candidate stays
        available.
        """

        if self._automatic_apply_chat_id is not None:
            return self._chat_apply_authorized(plan)
        task_id = self._automatic_apply_task_id
        if task_id is None:
            return True
        if self._task_apply_authorized(task_id, plan):
            return True
        self._task_applying = False
        return False

    def _task_apply_authorized(self, task_id: str, plan: object) -> bool:
        """Whether the task named by one automatic Apply may still write."""

        if self._ai_shutdown:
            return False
        owner = self.ai_session.edit_task
        task = owner.task
        if task is None or task.task_id != task_id:
            # A replaced or cleared task owns nothing: its right to withdraw
            # wins and there is nothing left to report.
            return False
        if owner.phase is not AiEditTaskPhase.APPLYING:
            # Cancelled, closed, stale, retargeted or already settled: the
            # panel already shows the phase the user chose.
            return False
        status = self.ai_session.candidate_status
        if (
            status.plan is None
            or status.plan.candidate_id
            != getattr(plan, "candidate_id", None)
            or not status.can_apply
        ):
            if status.blocked is not None:
                self.mark_candidate_apply_failed(status.blocked)
            return False
        plan_binding = getattr(plan, "binding", None)
        if plan_binding is None or not same_candidate_authorization(
            plan_binding, task.target.binding
        ):
            owner.mark_stale(task.task_id)
            self._render_edit_task()
            self._render_candidate()
            return False
        if not self._task_target_current(task):
            return False
        if not self._ensure_task_service(task):
            self._render_edit_task()
            return False
        return True

    def _task_target_current(
        self, task: AiEditTask, *, report: bool = True
    ) -> bool:
        """Whether a fresh read still describes what the task froze.

        ``report`` marks the task stale and re-renders when the answer is no;
        the silent form is for callers that decide the user-visible outcome
        themselves.
        """

        source = self._candidate_source
        try:
            snapshot = None if source is None else source()
        except Exception:  # noqa: BLE001 - an unreadable target is stale
            snapshot = None
        if snapshot is not None and (
            validate_candidate_binding_against(
                task.target.binding, snapshot=snapshot
            )
            is None
        ):
            return True
        if report:
            self.ai_session.edit_task.mark_stale(task.task_id)
            self._render_edit_task()
            self._render_candidate()
        return False

    def _fail_task_generation(
        self,
        task: AiEditTask | None,
        code: AiCandidateErrorCode,
    ) -> None:
        self._task_generation = False
        if task is None:
            self._render_edit_task()
            return
        self.ai_session.edit_task.generation_failed(
            task.task_id,
            code.value,
            retryable=code
            not in {
                AiCandidateErrorCode.STALE,
                AiCandidateErrorCode.AUTHORIZATION_MISMATCH,
                AiCandidateErrorCode.CLOSED,
            },
        )
        self._render_edit_task()
        self._sync_conversation()

    def _report_task_frames_failure(
        self,
        code: str,
        *,
        retryable: bool,
    ) -> None:
        """A failed or cancelled frame step never continues into generation."""

        owner = self.ai_session.edit_task
        task = owner.task
        if task is None or not self._task_owns_analysis:
            return
        if owner.frames_failed(task.task_id, code, retryable=retryable):
            self._render_edit_task()

    def _advance_after_task_analysis(self) -> bool:
        """Continue one task from its validated analysis into generation."""

        owner = self.ai_session.edit_task
        task = owner.task
        if task is None or not self._task_owns_analysis:
            return False
        try:
            step = owner.frames_succeeded(task.task_id)
        except AiEditTaskError:
            return False
        if step is not AiEditTaskStep.GENERATE:
            return False
        self._send_task_generation(task)
        return True

    def _retry_edit_task(self) -> None:
        """Repeat the failed step with its frozen input, never a new one."""

        owner = self.ai_session.edit_task
        task = owner.task
        if (
            self._ai_shutdown
            or task is None
            or not owner.retry_available
            or not self.ai_session.can_send
        ):
            return
        if not self._ensure_task_service(task):
            return
        failure = owner.failure
        if failure is not None and failure.stage is not AiEditFailureStage.FRAMES:
            if not self._task_target_current(task):
                return
        try:
            step = owner.retry(task.task_id)
        except AiEditTaskError:
            return
        self._task_detail = ""
        if step is AiEditTaskStep.TRANSCRIBE:
            self._begin_task_speech(task)
        elif step is AiEditTaskStep.ANALYZE:
            self._begin_task_frames(task)
        elif step is AiEditTaskStep.SCAN:
            # Retry repeats the failed batch of the same frozen run; successful
            # batches are never re-uploaded or discarded.
            run = self._longform_run
            if run is None or run.plan is not task.longform_plan:
                self._begin_longform_scan(task)
            else:
                self._send_longform_batch(task)
        elif step is AiEditTaskStep.INSPECT:
            self._send_longform_batch(task)
        else:
            self._send_task_generation(task)
        self._render_edit_task()
        self._render_analysis()
        self._sync_conversation()

    def _regenerate_edit_task(self) -> None:
        """Freeze a new task from the current Project and authorization."""

        owner = self.ai_session.edit_task
        task = owner.task
        text = "" if task is None else task.request_text
        self._emit_preview(None)
        self._clear_task_state()
        if text:
            self.draft.setPlainText(text)
        self._start_edit_task()

    def _suggest_incremental_edit(self) -> None:
        """The explicit alternative for a Sequence that already has content."""

        owner = self.ai_session.edit_task
        task = owner.task
        text = "" if task is None else task.request_text
        if not text:
            text = self.draft.toPlainText().strip()
        self._clear_task_state()
        if text:
            self.draft.setPlainText(text)
        self._generate_incremental_candidate()

    def _cancel_edit_task(self) -> None:
        """Withdraw this task: no step may continue and no late result revives."""

        owner = self.ai_session.edit_task
        task = owner.task
        if task is None:
            return
        self._emit_preview(None)
        if self.ai_session.sampling or self.ai_session.scene_probing:
            self.ai_session.cancel_sampling()
            self.ai_session.cancel_scene_probe()
        if self._task_owns_analysis:
            self._analysis_plan = None
            self._analysis_sampling = False
            self._analysis_sampling_is_local = False
            self._analysis_scene_probing = False
            self._analysis_context = None
            self._analysis_request_id = None
            self._analysis_request_is_local = False
            self._analysis_failure = None
            self._analysis_provider_failure = None
            self._analysis_retryable = False
            self._review_active = False
        if self._task_generation:
            self._candidate_request_id = None
        self._longform_run.close() if self._longform_run is not None else None
        self._longform_run = None
        self._longform_batch = None
        self._active_longform_batch = None
        self._longform_context = None
        self._longform_request_id = None
        self._task_generation = False
        self._task_apply_pending = None
        self._followup.close()
        self._followup_round = None
        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        owner.cancel(task.task_id)
        self._render_edit_task()
        self._render_analysis()
        self._render_candidate()
        self._sync_conversation()

    def _clear_task_state(self) -> None:
        """Drop this task's task-level state, keeping no late acceptance right."""

        owner = self.ai_session.edit_task
        owned_analysis = self._task_owns_analysis
        self.ai_session.cancel_speech()
        self._task_speech_note = ""
        owner.clear()
        self._task_applying = False
        self._task_apply_pending = None
        self._task_plan = None
        self._task_longform_plan = None
        self._longform_run = None
        self._longform_batch = None
        self._active_longform_batch = None
        self._longform_context = None
        self._longform_request_id = None
        self._task_plan_error = ""
        self._task_reuses_analysis = False
        self._task_owns_analysis = False
        self._task_generation = False
        self._followup.clear()
        self._followup_round = None
        self._followup_frame_request = None
        self._followup_frame_queue.clear()
        self._followup_round_note = ""
        self._followup_disclosure = ""
        self._task_detail = ""
        self._task_refusal = None
        if owned_analysis:
            self._analysis_plan = None
            self._analysis_sampling = False
            self._analysis_sampling_is_local = False
            self._analysis_request_id = None
            self._analysis_context = None
            self._analysis_failure = None
            self._analysis_provider_failure = None
            self._analysis_retryable = False
        self._render_edit_task()
        self._render_analysis()

    def _task_failure_code_text(self, failure: object) -> str:
        if not isinstance(failure, AiEditFailure):  # pragma: no cover
            return ""
        if failure.stage in {
            AiEditFailureStage.COARSE,
            AiEditFailureStage.DETAIL,
        }:
            return failure.code
        if failure.stage is AiEditFailureStage.FRAMES:
            try:
                return analysis_error_text(
                    AiVisualError(AiVisualErrorCode(failure.code))
                )
            except ValueError:  # pragma: no cover - closed enum
                return failure.code
        try:
            return candidate_error_text(
                AiCandidateError(AiCandidateErrorCode(failure.code))
            )
        except ValueError:
            pass
        try:
            return conversation_error_text(
                AiConversationError(
                    AiConversationErrorCode(failure.code)
                )
            )
        except ValueError:  # pragma: no cover - closed rest
            return failure.code

    def _task_applied_summary(self) -> str:
        """What the one transaction really wrote, in the review's own terms.

        Every number comes from the presented plan and the applied Project: no
        second preview engine, no re-parsing of the answer and no guess about
        what the Timeline now contains.
        """

        status = self.ai_session.candidate_status
        plan = status.plan if status.applied else None
        if plan is None:  # pragma: no cover - applied implies a plan
            return ""
        lines: list[str] = []
        if isinstance(plan, AiCandidatePlan):
            review = review_candidate(plan)
            lines.append(
                self.tr("Generated Clips: {count}").format(
                    count=len(plan.clips)
                )
            )
            lines.append(
                self.tr("Target track: {track}").format(
                    track=plan.target_track_name
                )
            )
            lines.append(
                self.tr("Total duration: {duration} s").format(
                    duration=review.total_seconds
                )
            )
            if review.audio_policy is AiCandidateAudioPolicy.ORIGINAL:
                lines.append(
                    self.tr("Audio: each clip keeps its own audio streams.")
                )
            elif review.audio_policy is AiCandidateAudioPolicy.SILENT:
                lines.append(self.tr("Audio: no audio was added."))
            else:
                lines.append(
                    self.tr(
                        "Audio: mixed - some clips keep their own audio, some "
                        "are silent."
                    )
                )
        else:
            review = review_incremental_candidate(plan)
            changed = {
                change.clip_id
                for operation in review.operations
                for change in operation.changes
            }
            lines.append(
                self.tr("Changed Clips: {count}").format(count=len(changed))
            )
            lines.append(
                self.tr("Target track: {track}").format(
                    track=", ".join(review.track_names) or "-"
                )
            )
            duration = self._applied_timeline_duration()
            if duration:
                lines.append(
                    self.tr("Total duration: {duration} s").format(
                        duration=duration
                    )
                )
            lines.append(
                self.tr(
                    "Audio: unchanged - the existing Clips keep their own "
                    "audio."
                )
            )
        lines.append(
            self.tr(
                "Written to the Timeline in one transaction. One Undo removes "
                "the whole batch and one Redo restores it."
            )
        )
        return "\n".join(lines)

    def _applied_timeline_duration(self) -> str:
        """The committed Timeline duration of this tab, as exact seconds."""

        source = self._candidate_source
        if source is None:
            return ""
        try:
            project = source().project
            return format_exact_seconds(project.timeline.duration)
        except Exception:  # noqa: BLE001 - display only, never fatal
            return ""

    def _render_edit_task(self) -> None:
        """Project the real phase; never a percentage the model did not give."""

        if self._ai_shutdown:
            return
        owner = self.ai_session.edit_task
        task = owner.task
        phase = owner.phase
        refusal = self._task_refusal
        visible = (
            self._mode() is AiAssistantMode.EDIT
            or task is not None
            or refusal is not None
        )
        if not visible:
            self.edit_view.hide_surface()
            return
        if task is None:
            if refusal is None:
                self.edit_view.hide_surface()
                return
            self.edit_view.show_refusal(
                state=candidate_error_text(refusal),
                can_suggest=(
                    refusal.code
                    is AiCandidateErrorCode.TARGET_SEQUENCE_NOT_EMPTY
                ),
            )
            return
        summary = self._task_summary(
            task, reuses_analysis=self._task_reuses_analysis
        )
        if self._followup.rounds_used and self._followup.binding is not None:
            summary = chr(10).join(
                (
                    summary,
                    self.tr(
                        "Evidence follow-up rounds used: {used} of {total}."
                    ).format(
                        used=self._followup.rounds_used,
                        total=self._followup.limits.rounds,
                    ),
                )
            )
        can_send = self.ai_session.can_send and not self._ai_shutdown
        if phase is AiEditTaskPhase.REVIEW:
            transcript_available = self._voiceover_available(task)
            if self._followup.binding is not None:
                summary = chr(10).join(
                    (
                        summary,
                        self.tr(
                            "If one specific gap blocks a legal answer, the "
                            "assistant may ask for a little more of this "
                            "task's own evidence: at most {rounds} rounds of "
                            "{requests} request(s), {frames} picture(s) in "
                            "total and {span}s per request. A new data "
                            "category always needs your explicit approval; "
                            "declining it never sends a silent guess."
                        ).format(
                            rounds=self._followup.limits.rounds,
                            requests=self._followup.limits.requests_per_round,
                            frames=self._followup.limits.frames,
                            span=format_exact_seconds(
                                self._followup.limits.span
                            ),
                        ),
                    )
                )
            source_is_local = (
                task.requirements.transcript is not None
                and task.requirements.transcript.source
                is AiTranscriptSource.LOCAL_ASR
            )
            model_text = ""
            model_action = ""
            model_id = ""
            model_enabled = False
            if source_is_local or (
                transcript_available
                and self._task_transcript_source is AiTranscriptSource.LOCAL_ASR
            ):
                (
                    model_text,
                    model_action,
                    model_id,
                    model_enabled,
                ) = self._transcript_model_review()
            transcript_ready = (
                not source_is_local
                or self._transcript_model_projection().ready
            )
            self.edit_view.show_review(
                task,
                summary=summary,
                can_start=can_send and transcript_ready,
                analysis_available=(
                    self._task_plan is not None
                    and task.requirements.transcript is None
                ),
                note=self._task_plan_error
                if task.visual_plan is None and self._task_plan_error
                else "",
                longform_available=self._task_longform_plan is not None,
                longform_selected=task.longform_plan is not None,
                transcript_available=transcript_available,
                transcript_note=self._transcript_note(task),
                transcript_model_text=model_text,
                transcript_model_action=model_action,
                transcript_model_id=model_id,
                transcript_model_enabled=model_enabled,
            )
            if source_is_local and not transcript_ready:
                self.edit_view.start_button.setToolTip(
                    self.tr(
                        "Install the pinned model first: downloading is your "
                        "action, and without it no speech can be recognized "
                        "on this machine."
                    )
                )
            else:
                # The blocked reason must not outlive the state that produced
                # it: a start that can run carries no stale tooltip.
                self.edit_view.start_button.setToolTip("")
            return
        if phase is AiEditTaskPhase.EVIDENCE:
            round_value = self._followup_round
            if round_value is not None and round_value.requires_authorization:
                self.edit_view.show_evidence(
                    summary=summary,
                    disclosure=self._followup_disclosure,
                    note=self._followup_round_note,
                    can_act=can_send,
                )
                return
            self.edit_view.show_progress(
                phase,
                summary=summary,
                note=self._followup_round_note,
            )
            return
        if phase in {
            AiEditTaskPhase.TRANSCRIBING,
            AiEditTaskPhase.ANALYZING,
            AiEditTaskPhase.SCANNING,
            AiEditTaskPhase.INSPECTING,
            AiEditTaskPhase.GENERATING,
            AiEditTaskPhase.PREVIEW,
            AiEditTaskPhase.APPLYING,
        }:
            note = ""
            if phase is AiEditTaskPhase.PREVIEW:
                note = self.tr(
                    "The cut is ready above. Preview it on this tab's Program "
                    "Monitor, then press Apply to write it into the Timeline "
                    "in one undoable step; nothing has been written yet."
                )
                if (
                    self._followup.binding is not None
                    and task.kind is AiCandidateKind.ROUGH_CUT
                ):
                    # A revision is only offered where the candidate can be
                    # revised from the same frozen evidence, and only while the
                    # app owner still has revision budget.
                    self.edit_view.show_revision_actions(
                        summary=summary,
                        note=note,
                        can_revise=(
                            can_send
                            and self.ai_session.candidate_status.can_apply
                        ),
                    )
                    return
            if phase in {
                AiEditTaskPhase.SCANNING,
                AiEditTaskPhase.INSPECTING,
            } and self._longform_batch is not None and self._longform_run is not None:
                (
                    stage,
                    done,
                    total,
                    images,
                    image_budget,
                    requests,
                    request_budget,
                ) = self._longform_run.progress(self._longform_batch)
                if stage == "coarse":
                    note = self.tr(
                        "Coarse scan batch {done}/{total}. Uploaded "
                        "{images}/{image_budget} picture(s), "
                        "{requests}/{request_budget} request(s)."
                    ).format(
                        done=done,
                        total=total,
                        images=images,
                        image_budget=image_budget,
                        requests=requests,
                        request_budget=request_budget,
                    )
                else:
                    note = self.tr(
                        "Closer look batch {done} (of at most {total}). "
                        "Uploaded {images}/{image_budget} picture(s), "
                        "{requests}/{request_budget} request(s)."
                    ).format(
                        done=done,
                        total=total,
                        images=images,
                        image_budget=image_budget,
                        requests=requests,
                        request_budget=request_budget,
                    )
            self.edit_view.show_progress(phase, summary=summary, note=note)
            return
        if phase is AiEditTaskPhase.FAILED:
            speech_failed = (
                owner.failure is not None
                and owner.failure.stage is AiEditFailureStage.SPEECH
            )
            model_text = ""
            model_action = ""
            model_id = ""
            model_enabled = False
            if speech_failed and (
                self._task_transcript_source is AiTranscriptSource.LOCAL_ASR
            ):
                (
                    model_text,
                    model_action,
                    model_id,
                    model_enabled,
                ) = self._transcript_model_review()
            self.edit_view.show_failure(
                phase,
                owner.failure,
                summary=summary,
                code_text=self._task_failure_code_text(owner.failure),
                detail=self._task_detail,
                retry_available=owner.retry_available,
                can_retry=can_send,
                transcript_available=speech_failed,
                transcript_note=(
                    self.tr(
                        "The transcript step failed. Correcting it or choosing "
                        "the other transcript source here returns to the "
                        "review; nothing has been sent and the Project is "
                        "unchanged."
                    )
                    if speech_failed
                    else ""
                ),
                transcript_model_text=model_text,
                transcript_model_action=model_action,
                transcript_model_id=model_id,
                transcript_model_enabled=model_enabled,
            )
            return
        self.edit_view.show_result(
            phase,
            summary=summary,
            note="",
            can_regenerate=can_send,
            can_suggest=False,
            applied_summary=(
                self._task_applied_summary()
                if phase is AiEditTaskPhase.APPLIED
                else ""
            ),
        )

    # -- analysis ------------------------------------------------------------

    def _build_candidate_view(self, parent: QWidget) -> QWidget:
        """The one candidate review surface of this panel.

        It shows a generated plan's order, exact source/record ranges, total
        duration, audio handling, assumptions, unsupported items and the
        Project/Sequence baseline it was generated against. Review, preview,
        reject, regenerate and apply are explicit actions on this surface.
        """

        view = QWidget(parent)
        view.setObjectName("movix-assistant-candidate")
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.candidate_title = QLabel(
            self.tr("Candidate rough cut (not applied)"), view
        )
        self.candidate_title.setObjectName("movix-assistant-candidate-title")
        self.candidate_title.setWordWrap(True)
        self.candidate_summary = QLabel("", view)
        self.candidate_summary.setObjectName(
            "movix-assistant-candidate-summary"
        )
        self.candidate_summary.setWordWrap(True)
        self.candidate_summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.candidate_state = QLabel("", view)
        self.candidate_state.setObjectName(
            "movix-assistant-candidate-status"
        )
        self.candidate_state.setWordWrap(True)
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(6)
        self.candidate_preview_button = QPushButton(self.tr("Preview"), view)
        self.candidate_preview_button.setObjectName(
            "movix-assistant-candidate-preview"
        )
        self.candidate_preview_button.clicked.connect(
            self._toggle_candidate_preview
        )
        self.candidate_apply_button = QPushButton(
            self.tr("Apply to timeline"), view
        )
        self.candidate_apply_button.setObjectName(
            "movix-assistant-candidate-apply"
        )
        self.candidate_apply_button.setProperty("movixAction", "primary")
        self.candidate_apply_button.clicked.connect(self._apply_candidate)
        self.candidate_reject_button = QPushButton(self.tr("Reject"), view)
        self.candidate_reject_button.setObjectName(
            "movix-assistant-candidate-reject"
        )
        self.candidate_reject_button.clicked.connect(self._reject_candidate)
        self.candidate_regenerate_button = QPushButton(
            self.tr("Regenerate"), view
        )
        self.candidate_regenerate_button.setObjectName(
            "movix-assistant-candidate-regenerate"
        )
        self.candidate_regenerate_button.clicked.connect(
            self._regenerate_candidate
        )
        self.candidate_retry_button = QPushButton(
            self.tr("Retry generation"), view
        )
        self.candidate_retry_button.setObjectName(
            "movix-assistant-candidate-retry"
        )
        self.candidate_retry_button.clicked.connect(
            self._retry_candidate_generation
        )
        for widget in (
            self.candidate_preview_button,
            self.candidate_apply_button,
            self.candidate_reject_button,
            self.candidate_regenerate_button,
            self.candidate_retry_button,
        ):
            widget.setMinimumHeight(26)
        # Reviewing the cut is the main pair; the utilities that replace it
        # stay on the right, so the row reads left to right.
        buttons.addWidget(self.candidate_preview_button)
        buttons.addWidget(self.candidate_apply_button)
        buttons.addStretch(1)
        buttons.addWidget(self.candidate_reject_button)
        buttons.addWidget(self.candidate_regenerate_button)
        buttons.addWidget(self.candidate_retry_button)
        layout.addWidget(self.candidate_title)
        layout.addWidget(self.candidate_summary)
        layout.addWidget(self.candidate_state)
        layout.addLayout(buttons)
        view.setVisible(False)
        self.candidate_view = view
        self._candidate_request_text = ""
        return view

    def bind_candidate_source(
        self,
        *,
        snapshot: Callable[[], AiCandidateSnapshot],
        edit_context: Callable[[], AiChatEditLocalContext | None] | None = None,
        undo_available: Callable[[], bool] | None = None,
    ) -> None:
        """Bind this tab's candidate target resolver.

        The resolver is the only authority on tab/Project/Sequence/revision
        identity and on whether a rough cut is allowed at all; the panel never
        mints or guesses any of those facts.
        """

        self._edit_context_source = (
            edit_context if callable(edit_context) else None
        )
        self._undo_available_source = (
            undo_available if callable(undo_available) else None
        )
        if not callable(snapshot):
            raise TypeError("snapshot must be a callable")
        self._candidate_source = snapshot
        # The pre-send explanation names what the explicit entries send, so it
        # is re-rendered as soon as this tab's resolver exists instead of
        # waiting for the next scope or project change.
        self.refresh_asset_context()
        self._sync_conversation()

    def candidate_status(self) -> AiCandidateStatus:
        return self.ai_session.candidate_status

    def invalidate_candidate(self, code: object) -> None:
        """Mark the current candidate inapplicable and re-render the review."""

        if not isinstance(code, AiCandidateErrorCode):
            raise TypeError("code must be an AiCandidateErrorCode")
        self.ai_session.invalidate_candidate(code)
        if (
            code
            in {
                AiCandidateErrorCode.STALE,
                AiCandidateErrorCode.AUTHORIZATION_MISMATCH,
            }
            and self.ai_session.edit_task.phase
            in {AiEditTaskPhase.APPLYING, AiEditTaskPhase.PREVIEW}
        ):
            self._task_apply_pending = None
            self.ai_session.edit_task.mark_stale()
            self._render_edit_task()
        self._render_candidate()

    def begin_candidate_apply(self, candidate_id: str) -> object | None:
        """Reserve the one Apply of a candidate, or return the refusal code."""

        refusal = self.ai_session.begin_apply_candidate(candidate_id)
        self._task_applying = (
            refusal is None and self.ai_session.edit_task.task is not None
        )
        return refusal

    def mark_candidate_applied(self, candidate_id: str) -> None:
        self._candidate_previewing = False
        self._task_applying = False
        self._task_apply_pending = None
        self._chat_apply_pending = None
        self.ai_session.mark_candidate_applied(candidate_id)
        plan = self.ai_session.candidate_status.plan
        task = self.ai_session.edit_task.task
        if task is not None and plan is not None:
            if same_candidate_authorization(plan.binding, task.target.binding):
                self._task_generation = False
                if self.ai_session.edit_task.applied(task.task_id):
                    self._render_edit_task()
        self._render_candidate()

    def mark_candidate_apply_failed(self, code: object) -> None:
        if not isinstance(code, AiCandidateErrorCode):
            raise TypeError("code must be an AiCandidateErrorCode")
        self._task_applying = False
        self._task_apply_pending = None
        self._chat_apply_pending = None
        self.ai_session.mark_candidate_apply_failed(code)
        task = self.ai_session.edit_task.task
        if task is not None:
            if code in {
                AiCandidateErrorCode.STALE,
                AiCandidateErrorCode.AUTHORIZATION_MISMATCH,
            }:
                self.ai_session.edit_task.mark_stale(task.task_id)
            else:
                self.ai_session.edit_task.apply_failed(
                    task.task_id, code.value
                )
            self._render_edit_task()
        self._render_candidate()

    def refresh_candidate(self, project: object | None = None) -> None:
        """Re-check candidate freshness after a Project change."""

        if self._ai_shutdown:
            return
        self._refresh_task_review(project)
        status = self.ai_session.candidate_status
        if status.plan is None:
            self._render_candidate()
            return
        source = self._candidate_source
        if source is None:
            self.ai_session.invalidate_candidate(AiCandidateErrorCode.STALE)
            self._render_candidate()
            return
        try:
            snapshot = source()
        except AiCandidateError as error:
            self.ai_session.invalidate_candidate(error.code)
            self._render_candidate()
            return
        status = self.ai_session.refresh_candidate(snapshot)
        if (
            status.blocked is not None
            and not self._task_applying
            and self.ai_session.edit_task.phase
            in {AiEditTaskPhase.APPLYING, AiEditTaskPhase.PREVIEW}
        ):
            self._task_apply_pending = None
            self.ai_session.edit_task.mark_stale()
            self._render_edit_task()
        self._render_candidate()

    def _refresh_task_review(self, project: object | None) -> None:
        """Withdraw an open review whose frozen facts no longer match."""

        owner = self.ai_session.edit_task
        task = owner.task
        if task is None or owner.phase is not AiEditTaskPhase.REVIEW:
            return
        self._task_target_current(task)

    def _drop_settled_task(self) -> None:
        """A bare legacy entry replaces a task that already reached a result."""

        owner = self.ai_session.edit_task
        task = owner.task
        if task is None or owner.in_flight or owner.review_open:
            return
        self._clear_task_state()

    def _generate_candidate(self) -> None:
        """Start one rough-cut generation from the authorized assets."""

        if self._ai_shutdown or not self.ai_session.can_send:
            return
        self._drop_settled_task()
        text = self.draft.toPlainText().strip()
        if not text:
            self.status.setText(
                self.tr("Describe the rough cut you want first.")
            )
            return
        target, refusal = self._resolve_candidate_target()
        if target is None:
            self.status.setText(
                candidate_error_text(
                    refusal
                    or AiCandidateError(
                        AiCandidateErrorCode.TARGET_TRACK_UNAVAILABLE
                    )
                )
            )
            return
        if self.ai_session.candidate_status.plan is not None:
            # Replacing a candidate must also end its review picture.
            self._emit_preview(None)
        # A current analysis is a second, explicit authorization: the user
        # clicked Rough cut after reviewing it. Without one, generation stays
        # metadata-only and says so.
        analysis = self._current_analysis()
        if analysis is not None and tuple(
            analysis.binding.authorized_asset_ids
        ) != tuple(target.binding.authorized_asset_ids):
            # The authorized set changed since the analysis: using it would
            # describe other Assets than the ones this request authorizes.
            analysis = None
        try:
            context = build_candidate_request_context(
                target=target,
                scope=self._candidate_scope(),
                selected_asset_ids=self._authorized_selection(target.project),
                analysis=analysis,
            )
        except AiCandidateError as error:
            self.status.setText(candidate_error_text(error))
            return
        except Exception:  # noqa: BLE001 - typed refusals only
            self.status.setText(
                self.tr(
                    "The rough cut cannot be generated from the current "
                    "assets and target Sequence."
                )
            )
            return
        self._candidate_context = context
        self._incremental_context = None
        self._candidate_kind = AiCandidateKind.ROUGH_CUT
        self._candidate_request_text = text
        self._candidate_failure = None
        self._candidate_retryable = False
        self._candidate_previewing = False
        try:
            request_id = self.ai_session.send(text, asset_context=context)
        except AiConversationError as error:
            self._candidate_context = None
            self.status.setText(conversation_error_text(error))
            return
        self._candidate_request_id = request_id
        self.draft.clear()
        self._last_event = None
        self.refresh_asset_context(target.project)
        self._render_candidate()
        self._sync_conversation()

    def _generate_incremental_candidate(self) -> None:
        """Start one incremental-edit request for the current Timeline.

        This is the only way a model answer can become an edit of an existing
        Timeline: Send above stays read-only, and nothing is written until the
        user applies the reviewed candidate.
        """

        if self._ai_shutdown or not self.ai_session.can_send:
            return
        self._drop_settled_task()
        text = self.draft.toPlainText().strip()
        if not text:
            self.status.setText(
                self.tr(
                    "Describe the timeline edit you want first, for example "
                    "which clips to remove or trim."
                )
            )
            return
        target, refusal = self._resolve_incremental_target()
        if target is None:
            self.status.setText(
                candidate_error_text(
                    refusal
                    or AiCandidateError(AiCandidateErrorCode.STALE)
                )
            )
            return
        if self.ai_session.candidate_status.plan is not None:
            # Replacing a candidate must also end its review picture.
            self._emit_preview(None)
        analysis = self._current_analysis()
        if analysis is not None and not set(
            analysis.binding.authorized_asset_ids
        ) <= set(target.binding.authorized_asset_ids):
            # The analysis describes other Assets than this request authorizes.
            analysis = None
        try:
            context = build_incremental_request_context(
                target=target,
                scope=self._candidate_scope(),
                selected_asset_ids=self._authorized_selection(target.project),
                analysis=analysis,
            )
        except AiCandidateError as error:
            self.status.setText(candidate_error_text(error))
            return
        except Exception:  # noqa: BLE001 - typed refusals only
            self.status.setText(
                self.tr(
                    "The timeline edit cannot be proposed from the current "
                    "Timeline and authorization."
                )
            )
            return
        self._incremental_context = context
        self._candidate_context = None
        self._candidate_kind = AiCandidateKind.TIMELINE_EDIT
        self._candidate_request_text = text
        self._candidate_failure = None
        self._candidate_retryable = False
        self._candidate_previewing = False
        try:
            request_id = self.ai_session.send(text, asset_context=context)
        except AiConversationError as error:
            self._incremental_context = None
            self.status.setText(conversation_error_text(error))
            return
        self._candidate_request_id = request_id
        self.draft.clear()
        self._last_event = None
        self.refresh_asset_context(target.project)
        self._render_candidate()
        self._sync_conversation()

    def _resolve_incremental_target(
        self,
    ) -> tuple[AiIncrementalTarget | None, AiCandidateError | None]:
        """Resolve this tab's one authorized incremental-edit target."""

        source = self._candidate_source
        if source is None:
            return None, AiCandidateError(AiCandidateErrorCode.STALE)
        try:
            snapshot = source()
        except AiCandidateError as error:
            return None, error
        except Exception:  # noqa: BLE001 - never crash the panel
            return None, AiCandidateError(AiCandidateErrorCode.STALE)
        try:
            return (
                resolve_incremental_target(
                    snapshot,
                    scope=self._candidate_scope(),
                    selected_asset_ids=self._candidate_selection(),
                ),
                None,
            )
        except AiCandidateError as error:
            return None, error

    def _resolve_candidate_target(
        self,
    ) -> tuple[AiCandidateTarget | None, AiCandidateError | None]:
        source = self._candidate_source
        if source is None:
            return None, AiCandidateError(
                AiCandidateErrorCode.TARGET_TRACK_UNAVAILABLE
            )
        if (
            AiAssetContextScope(self.asset_context_scope())
            is AiAssetContextScope.NONE
        ):
            return None, AiCandidateError(
                AiCandidateErrorCode.UNSUPPORTED_MEDIA
            )
        try:
            snapshot = source()
        except AiCandidateError as error:
            return None, error
        except Exception:  # noqa: BLE001 - never crash the panel
            return None, AiCandidateError(AiCandidateErrorCode.STALE)
        try:
            return (
                resolve_candidate_target(
                    snapshot,
                    scope=self._candidate_scope(),
                    selected_asset_ids=self._candidate_selection(),
                ),
                None,
            )
        except AiCandidateError as error:
            return None, error

    def _candidate_selection(self) -> tuple[str, ...]:
        if self._asset_context_selection is None:
            return ()
        return tuple(self._asset_context_selection())

    def _candidate_scope(self) -> AiAssetContextScope:
        return AiAssetContextScope(self.asset_context_scope())

    def _emit_preview(self, plan: AiCandidatePlan | None) -> None:
        self.candidate_preview_requested.emit(plan)

    def _finish_candidate_generation(
        self, message: object, request_id: str
    ) -> None:
        """Parse the finished answer into a candidate or a typed failure.

        The closed format is decided by which explicit entry started the
        request: a rough cut and an incremental edit are separate request types,
        so one can never be parsed as the other and ordinary chat is never
        parsed at all.
        """

        text = getattr(message, "text", "")
        if self._task_generation and self._task_baseline_moved():
            # A baseline that moved while the request ran ends the confirmed
            # task as stale. The answer is not parsed or written against the
            # new Project, and it is not retried onto it either.
            self._task_generation = False
            task = self._edit_task_or_none()
            if task is not None:
                self.ai_session.edit_task.mark_stale(task.task_id)
            self._render_edit_task()
            self._sync_conversation()
            return
        task = self._edit_task_or_none()
        if (
            self._task_generation
            and task is not None
            and task.kind is AiCandidateKind.ROUGH_CUT
            and self._handle_followup_answer(text, task)
        ):
            return
        kind = self._candidate_kind
        try:
            project = self._candidate_project_for_parse()
            if kind is AiCandidateKind.CHAT_EDIT:
                chat_context = self._chat_edit_context
                if chat_context is None:
                    return
                plan = parse_chat_edit_response(
                    text,
                    context=chat_context,
                    project=project,
                    request_id=request_id,
                )
            elif kind is AiCandidateKind.TIMELINE_EDIT:
                context = self._incremental_context
                if context is None:
                    return
                plan = parse_incremental_response(
                    text,
                    context=context,
                    project=project,
                    request_id=request_id,
                )
            else:
                context = self._candidate_context
                if context is None:
                    return
                plan = parse_candidate_response(
                    text,
                    context=context,
                    project=project,
                    request_id=request_id,
                )
        except AiCandidateError as error:
            if self._task_generation:
                self._fail_task_generation(self._edit_task_or_none(), error.code)
                return
            self._candidate_failure = error
            # A stale frozen baseline or a forged authorization is not a
            # transport problem: the only useful next action is Regenerate.
            self._candidate_retryable = error.code not in {
                AiCandidateErrorCode.STALE,
                AiCandidateErrorCode.AUTHORIZATION_MISMATCH,
                AiCandidateErrorCode.CLOSED,
            }
            self._render_candidate()
            return
        except Exception:  # noqa: BLE001 - never crash the panel
            if self._task_generation:
                self._fail_task_generation(
                    self._edit_task_or_none(),
                    AiCandidateErrorCode.RESPONSE_UNREADABLE,
                )
                return
            self._candidate_failure = AiCandidateError(
                AiCandidateErrorCode.RESPONSE_UNREADABLE
            )
            self._candidate_retryable = True
            self._render_candidate()
            return
        task = self._edit_task_or_none()
        if (
            task is not None
            and task.longform_plan is not None
            and isinstance(plan, AiCandidatePlan)
        ):
            try:
                validate_candidate_against_inspection(
                    plan,
                    run=self._longform_run or AiLongformRun(
                        task.longform_plan
                    ),
                )
            except (AiLongformError, AiVisualError) as error:
                code = getattr(error, "code", None)
                self._candidate_failure = AiCandidateError(
                    AiCandidateErrorCode.RANGE_OUT_OF_BOUNDS,
                    details=(
                        "a segment lies outside the inspected windows: "
                        + (getattr(code, "value", "") or str(error))
                    ),
                )
                self._candidate_retryable = True
                self.ai_session.invalidate_candidate(
                    AiCandidateErrorCode.RANGE_OUT_OF_BOUNDS
                )
                self._task_detail = self._candidate_failure.details
                self._fail_task_generation(
                    task, AiCandidateErrorCode.RANGE_OUT_OF_BOUNDS
                )
                return
        self._candidate_failure = None
        self._candidate_retryable = False
        self.ai_session.present_candidate(plan)
        self.refresh_candidate()
        if self._task_generation:
            self._finish_task_generation()
        elif isinstance(plan, AiChatEditPlan):
            # A Chat edit message carries its own authorization to write: the
            # panel validates the answer locally and then commits it through the
            # one editing transaction in the next event-loop turn.
            self._schedule_chat_edit_apply(plan)

    def _candidate_project_for_parse(self) -> object:
        source = self._candidate_source
        if source is None:
            raise AiCandidateError(AiCandidateErrorCode.STALE)
        return source().project

    def _toggle_candidate_preview(self) -> None:
        status = self.ai_session.candidate_status
        if status.plan is None or not status.presented:
            return
        if self._candidate_previewing:
            self._emit_preview(None)
            return
        if status.blocked is not None:
            return
        self._emit_preview(status.plan)

    def _apply_candidate(self) -> None:
        status = self.ai_session.candidate_status
        if status.plan is None or not status.can_apply:
            return
        self.candidate_apply_requested.emit(status.plan)

    def _reject_candidate(self) -> None:
        self._emit_preview(None)
        self.ai_session.reject_candidate()
        if self.ai_session.edit_task.task is not None:
            self._clear_task_state()
        self._render_candidate()

    def _regenerate_candidate(self) -> None:
        """Start a new request from the current Project and authorization."""

        if self.ai_session.edit_task.task is not None:
            # The task owns this candidate: regenerating re-freezes the task
            # from the current Project instead of starting a bare rough cut.
            self._regenerate_edit_task()
            return
        self._emit_preview(None)
        kind = self._candidate_kind
        if kind is AiCandidateKind.CHAT_EDIT:
            text = self._candidate_request_text
            if not text and self._chat_edit_context is not None:
                text = self._chat_edit_context.command
            if text:
                self.draft.setPlainText(text)
                self._start_chat_edit()
            return
        if kind is None:
            presented = self.ai_session.candidate_status.plan
            kind = (
                AiCandidateKind.ROUGH_CUT
                if presented is None
                else presented.kind
            )
        text = self.draft.toPlainText().strip()
        if not text:
            text = self._candidate_request_text
        if not text:
            self.status.setText(
                self.tr("Describe the rough cut you want first.")
                if kind is not AiCandidateKind.TIMELINE_EDIT
                else self.tr(
                    "Describe the timeline edit you want first."
                )
            )
            return
        self.draft.setPlainText(text)
        if kind is AiCandidateKind.TIMELINE_EDIT:
            self._generate_incremental_candidate()
        else:
            self._generate_candidate()

    def _retry_candidate_generation(self) -> None:
        """Resend the frozen request; never reads the current Project."""

        if not self._candidate_retryable:
            return
        if not self.ai_session.can_send:
            return
        kind = self._candidate_kind
        if kind is AiCandidateKind.CHAT_EDIT:
            context = self._chat_edit_context
            if context is None:
                return
            self._candidate_failure = None
            self._candidate_retryable = False
            try:
                request_id = self.ai_session.send(
                    context.command, asset_context=context
                )
            except AiConversationError as error:
                self.status.setText(conversation_error_text(error))
                return
            self._candidate_request_id = request_id
            self._last_event = None
            self._render_candidate()
            self._sync_conversation()
            return
        if kind is AiCandidateKind.TIMELINE_EDIT:
            context = self._incremental_context
            if context is None:
                return
            target, _refusal = self._resolve_incremental_target()
            if target is None or not binding_matches_target(
                context.binding, target
            ):
                self.candidate_state.setText(
                    candidate_error_text(
                        AiCandidateError(AiCandidateErrorCode.STALE)
                    )
                )
                return
        else:
            context = self._candidate_context
            if context is None:
                return
            target, _refusal = self._resolve_candidate_target()
            if target is None or not binding_matches_target(
                context.binding, target
            ):
                self.candidate_state.setText(
                    candidate_error_text(
                        AiCandidateError(AiCandidateErrorCode.STALE)
                    )
                )
                return
        self._candidate_failure = None
        self._candidate_retryable = False
        try:
            request_id = self.ai_session.send(
                self._candidate_request_text, asset_context=context
            )
        except AiConversationError as error:
            self.status.setText(conversation_error_text(error))
            return
        self._candidate_request_id = request_id
        self._last_event = None
        self._render_candidate()
        self._sync_conversation()

    def _candidate_headline(
        self, *, incremental: bool, status: AiCandidateStatus
    ) -> str:
        """Name the candidate's real state, including preview and blocked."""

        if status.applied:
            state = self.tr("applied")
        elif status.blocked is not None:
            state = self.tr("blocked")
        elif self._candidate_previewing:
            state = self.tr("previewing")
        else:
            state = self.tr("not applied")
        return (
            self.tr("Candidate timeline edit ({state})").format(state=state)
            if incremental
            else self.tr("Candidate rough cut ({state})").format(state=state)
        )

    def set_candidate_preview_state(self, active: bool) -> None:
        self._candidate_previewing = active
        self.candidate_preview_button.setText(
            self.tr("Exit preview") if active else self.tr("Preview")
        )
        # The headline names the state, so previewing stays readable without
        # looking at the button label. Only the headline is rewritten here: a
        # preview toggle is presentation, never a re-render of the candidate.
        status = self.ai_session.candidate_status
        plan = status.plan
        if plan is not None and not isinstance(plan, AiChatEditPlan):
            self.candidate_title.setText(
                self._candidate_headline(
                    incremental=isinstance(plan, AiIncrementalPlan),
                    status=status,
                )
            )

    def _render_candidate(self) -> None:
        status = self.ai_session.candidate_status
        plan = status.plan
        failure = self._candidate_failure
        visible = plan is not None or failure is not None
        self.candidate_view.setVisible(visible)
        if not visible:
            return
        if failure is not None or plan is None:
            self.candidate_title.setText(
                self.tr("Chat edit not executed")
                if self._candidate_kind is AiCandidateKind.CHAT_EDIT
                else self.tr("Rough cut not generated")
            )
            self.candidate_summary.setText("")
            refusal = failure or AiCandidateError(
                AiCandidateErrorCode.STALE
            )
            lines = [candidate_error_text(refusal)]
            if (
                refusal.details
                and self._candidate_kind is AiCandidateKind.CHAT_EDIT
            ):
                # A Direct edit answer that asked for something Movix cannot do
                # is refused as a whole; naming the refused items is what makes
                # the next message recoverable instead of a guess.
                lines.append(
                    self.tr("This answer asked for: {items}").format(
                        items=refusal.details
                    )
                )
            self.candidate_state.setText("\n".join(lines))
            self.candidate_preview_button.setVisible(False)
            self.candidate_apply_button.setVisible(False)
            self.candidate_reject_button.setVisible(False)
            self.candidate_regenerate_button.setVisible(True)
            self.candidate_retry_button.setVisible(self._candidate_retryable)
            self.candidate_retry_button.setEnabled(
                self.ai_session.can_send and self._candidate_retryable
            )
            self.candidate_regenerate_button.setEnabled(
                self.ai_session.can_send
            )
            return
        if isinstance(plan, AiChatEditPlan):
            self.candidate_title.setText(
                self.tr("Chat edit (written)")
                if status.applied
                else self.tr("Chat edit (not written)")
            )
            self.candidate_summary.setText(self._chat_edit_summary_text(plan))
            if status.applied:
                self.candidate_state.setText(
                    self.tr(
                        "The Timeline and Program Monitor show this Project. "
                        "A Chat edit message has no second Apply."
                    )
                )
            elif status.blocked is not None:
                self.candidate_state.setText(
                    candidate_error_text(AiCandidateError(status.blocked))
                )
            else:
                self.candidate_state.setText(
                    self.tr("Nothing has been written yet.")
                )
            self.candidate_preview_button.setVisible(False)
            self.candidate_apply_button.setVisible(False)
            self.candidate_reject_button.setVisible(False)
            self.candidate_retry_button.setVisible(False)
            self.candidate_regenerate_button.setVisible(True)
            self.candidate_regenerate_button.setEnabled(
                self.ai_session.can_send
            )
            return
        incremental = isinstance(plan, AiIncrementalPlan)
        self.candidate_title.setText(
            self._candidate_headline(incremental=incremental, status=status)
        )
        self.candidate_summary.setText(
            self._incremental_summary_text(plan)
            if isinstance(plan, AiIncrementalPlan)
            else self._candidate_summary_text(plan)
        )
        self.candidate_state.setText(self._candidate_state_text(status))
        self.candidate_retry_button.setVisible(False)
        self.candidate_regenerate_button.setVisible(True)
        self.candidate_regenerate_button.setEnabled(self.ai_session.can_send)
        # A candidate that belongs to a confirmed Edit-mode task is written by
        # that task's own step: this surface is its detail view, so it never
        # asks for a second Apply. The standalone entries keep their explicit
        # review/preview/apply actions.
        edit_task = self.ai_session.edit_task
        task_owned = edit_task.task is not None
        # A voice-over task rests on PREVIEW: its candidate is presented for the
        # user's own preview and explicit Apply, which is the write the
        # confirmation authorized (Product §12.14).
        preview_before_apply = (
            task_owned and edit_task.phase is AiEditTaskPhase.PREVIEW
        )
        reviewable = not status.applied and (
            not task_owned or preview_before_apply
        )
        self.candidate_preview_button.setVisible(reviewable)
        self.candidate_reject_button.setVisible(reviewable)
        self.candidate_preview_button.setEnabled(
            reviewable and status.blocked is None and status.presented
        )
        self.set_candidate_preview_state(self._candidate_previewing)
        self.candidate_apply_button.setVisible(reviewable)
        self.candidate_apply_button.setEnabled(status.can_apply)

    def _candidate_summary_text(self, plan: AiCandidatePlan) -> str:
        review = review_candidate(plan)
        lines: list[str] = [
            self.tr("Order: {order}").format(
                order=" → ".join(review.order)
            ),
            self.tr("Total duration: {duration} s").format(
                duration=review.total_seconds
            ),
        ]
        for segment in review.segments:
            lines.append(
                self.tr(
                    "{index}. {name}  source {source_in} - {source_out} s  "
                    "timeline {record_in} - {record_out} s"
                ).format(
                    index=segment.index,
                    name=segment.name,
                    source_in=segment.source_in_seconds,
                    source_out=segment.source_out_seconds,
                    record_in=segment.record_in_seconds,
                    record_out=segment.record_out_seconds,
                )
            )
            if segment.note:
                lines.append("    " + segment.note)
            if segment.kept_transcript:
                lines.append(
                    self.tr("    Transcript in this range: {lines}").format(
                        lines=" / ".join(segment.kept_transcript)
                    )
                )
            for adjustment in segment.cut_adjustments:
                lines.append(
                    self.tr("    Adjusted: {detail}").format(detail=adjustment)
                )
        if review.audio_policy is AiCandidateAudioPolicy.ORIGINAL:
            lines.append(
                self.tr("Audio: each clip keeps its own audio streams.")
            )
        elif review.audio_policy is AiCandidateAudioPolicy.SILENT:
            lines.append(self.tr("Audio: no audio is added."))
        else:
            lines.append(
                self.tr(
                    "Audio: mixed - some clips keep their own audio, some are "
                    "silent."
                )
            )
        if review.media_verification_pending:
            lines.append(
                self.tr(
                    "Warnings: some clips use media that is still being "
                    "verified."
                )
            )
        if review.analysis_assets:
            lines.append(
                self.tr(
                    "Basis: {frames} authorized representative frames of "
                    "{assets} asset(s)."
                ).format(
                    frames=review.analysis_frame_count,
                    assets=len(review.analysis_assets),
                )
            )
            for asset in review.analysis_assets:
                lines.append(
                    self.tr("    {name}: {description}").format(
                        name=asset.name,
                        description=asset.description,
                    )
                )
                if asset.limits:
                    lines.extend(
                        "        " + note for note in asset.limits
                    )
            for segment in review.segments:
                inside = [
                    item for item in segment.basis if item.inside_range
                ]
                if inside:
                    lines.append(
                        self.tr(
                            "{index}. Evidence in range: {frames}"
                        ).format(
                            index=segment.index,
                            frames=", ".join(
                                self.tr("{frame} at {seconds} s").format(
                                    frame=item.frame_id,
                                    seconds=item.source_seconds,
                                )
                                for item in inside
                            ),
                        )
                    )
                elif segment.basis:
                    lines.append(
                        self.tr(
                            "{index}. No sampled frame falls inside this "
                            "range; the cut point is not visually supported."
                        ).format(index=segment.index)
                    )
            if review.analysis_unsupported:
                lines.append(self.tr("Not covered by the analysis:"))
                lines.extend(
                    "    " + note for note in review.analysis_unsupported
                )
        if review.speech_transcript_name is not None:
            lines.append(
                self.tr(
                    "Voice-over evidence: transcript {name}, {cues} cue(s), "
                    "{pauses} measured pause(s). Cue boundaries moved into a "
                    "measured pause: {adjusted}. Transcript timing covers "
                    "{covered} s of the {analyzed} s take."
                ).format(
                    name=review.speech_transcript_name,
                    cues=review.speech_cue_count,
                    pauses=review.speech_pause_count,
                    adjusted=review.speech_adjusted_cue_count,
                    covered=review.speech_coverage_seconds,
                    analyzed=review.speech_analyzed_seconds,
                )
            )
        if review.assumptions:
            lines.append(self.tr("Assumptions:"))
            lines.extend("    " + note for note in review.assumptions)
        if review.unsupported:
            lines.append(self.tr("Not supported in this candidate:"))
            lines.extend("    " + note for note in review.unsupported)
        lines.append(
            self.tr(
                "Generated for project {project}, sequence {sequence}, "
                "revision {revision}, edit rate {rate}, target track {track}."
            ).format(
                project=review.project_id,
                sequence=review.sequence_id,
                revision=review.project_revision,
                rate=review.edit_rate,
                track=review.target_track_name,
            )
        )
        lines.append(
            self.tr(
                "Based on the authorized representative frames and metadata: "
                "the clips were not watched, no audio was heard and these are "
                "technical cut points."
            )
            if review.analysis_assets
            else self.tr(
                "Based on metadata only: the media was not watched and these "
                "are technical cut points."
            )
        )
        return "\n".join(lines)

    def _incremental_summary_text(self, plan: AiIncrementalPlan) -> str:
        """Review text of one incremental edit: exactly what would change."""

        review = review_incremental_candidate(plan)
        lines: list[str] = [
            self.tr(
                "{count} operation(s) on the current timeline. Nothing is "
                "applied until you press Apply."
            ).format(count=len(review.operations))
        ]
        for operation in review.operations:
            lines.append(
                self.tr(
                    "{index}. {kind} on track {track}  |  timeline {before} s "
                    "-> {after} s"
                ).format(
                    index=operation.index,
                    kind=operation.kind,
                    track=operation.track_name,
                    before=operation.span_before,
                    after=operation.span_after,
                )
            )
            if operation.depends_on:
                lines.append(
                    self.tr("    Depends on: {ids}").format(
                        ids=", ".join(operation.depends_on)
                    )
                )
            for change in operation.changes:
                lines.append(
                    self.tr(
                        "    {name}: record {record_before} s -> "
                        "{record_after} s; source {source_before} s -> "
                        "{source_after} s"
                    ).format(
                        name=change.name or change.clip_id,
                        record_before=change.record_before or "-",
                        record_after=change.record_after or "-",
                        source_before=change.source_before or "-",
                        source_after=change.source_after or "-",
                    )
                )
                lines.append("        " + change.binding)
            if operation.creates_gap:
                lines.append(
                    self.tr(
                        "    Gaps on this track: {before} s -> {after} s"
                    ).format(
                        before=operation.gap_before,
                        after=operation.gap_after,
                    )
                )
            elif operation.closes_gap:
                lines.append(
                    self.tr(
                        "    Closes gaps on this track: {before} s -> "
                        "{after} s"
                    ).format(
                        before=operation.gap_before,
                        after=operation.gap_after,
                    )
                )
            if operation.unshifted_tracks:
                lines.append(
                    self.tr(
                        "    Other tracks are not shifted (no sync lock or "
                        "magnetism is applied): {tracks}"
                    ).format(tracks=", ".join(operation.unshifted_tracks))
                )
            if operation.note:
                lines.append("    " + operation.note)
        if review.warnings:
            lines.append(self.tr("Warnings:"))
            lines.extend("    " + note for note in review.warnings)
        if review.unsupported:
            lines.append(self.tr("Not supported in this candidate:"))
            lines.extend("    " + note for note in review.unsupported)
        if review.assumptions:
            lines.append(self.tr("Assumptions:"))
            lines.extend("    " + note for note in review.assumptions)
        lines.append(
            self.tr(
                "Authorized: {tracks} track(s), {clips} clip(s), "
                "{assets} asset(s)."
            ).format(
                tracks=len(review.track_names),
                clips=review.clip_count,
                assets=review.asset_count,
            )
        )
        lines.append(
            self.tr(
                "Generated for project {project}, sequence {sequence}, "
                "timeline {timeline}, revision {revision}, edit rate {rate}."
            ).format(
                project=review.project_id,
                sequence=review.sequence_id,
                timeline=review.timeline_id,
                revision=review.project_revision,
                rate=review.edit_rate,
            )
        )
        if review.analysis_assets:
            lines.append(
                self.tr(
                    "Basis: {frames} authorized representative frames of "
                    "{assets} asset(s)."
                ).format(
                    frames=review.analysis_frame_count,
                    assets=len(review.analysis_assets),
                )
            )
            for asset in review.analysis_assets:
                lines.append(
                    self.tr("    {name}: {description}").format(
                        name=asset.name,
                        description=asset.description,
                    )
                )
        lines.append(
            self.tr(
                "No media was watched for this candidate: the operations are "
                "structural and their times come from the Project."
            )
        )
        return "\n".join(lines)

    def _candidate_state_text(self, status: AiCandidateStatus) -> str:
        if status.applied:
            return self.tr(
                "Applied in one undoable step. The timeline and Program "
                "Monitor show this Project."
            )
        if status.rejected:
            return self.tr(
                "This candidate was rejected. Nothing was applied."
            )
        if status.blocked is not None:
            return candidate_error_text(AiCandidateError(status.blocked))
        if self.ai_session.edit_task.phase is AiEditTaskPhase.PREVIEW:
            return self.tr(
                "Preview this cut, then apply it to write it into the "
                "Timeline in one undoable step. Rejecting or closing leaves "
                "the Project unchanged."
            )
        if self.ai_session.edit_task.task is not None:
            return self.tr(
                "This candidate belongs to the confirmed edit task and is "
                "written by it; there is no second Apply here."
            )
        return self.tr(
            "Review this candidate, preview it, then apply it or reject it."
        )

    def bind_asset_context_source(
        self,
        *,
        project: Callable[[], object],
        selected_asset_ids: Callable[[], tuple[str, ...]],
    ) -> None:
        """Bind this tab's Project and Media Panel selection sources.

        The panel asks them only when it renders the summary or when the user
        sends; it never caches them, so the snapshot a request uses is the state
        the user authorized at that moment.
        """

        if not callable(project) or not callable(selected_asset_ids):
            raise TypeError("asset context sources must be callables")
        self._asset_context_project = project
        self._asset_context_selection = selected_asset_ids
        self.refresh_asset_context()

    def asset_context_scope(self) -> str:
        """Return the selected read scope token of this tab."""

        value = self.asset_scope.currentData()
        return AiAssetContextScope.NONE.value if value is None else str(value)

    def refresh_asset_context(self, project: object | None = None) -> None:
        """Re-render the scope counts and the pre-send data summary."""

        if self._ai_shutdown:
            return
        if self._asset_context_project is None:
            self.asset_context_view.setVisible(False)
            return
        self.asset_context_view.setVisible(self.context_toggle.isChecked())
        current = (
            self._asset_context_project()
            if project is None
            else project
        )
        selection = self._authorized_selection(current)
        assets = (
            ()
            if not hasattr(current, "assets")
            else tuple(getattr(current, "assets"))
        )
        self.asset_scope.setItemText(
            1,
            self.tr("Selected assets ({count})").format(
                count=len(selection)
            ),
        )
        self.asset_scope.setItemText(
            2,
            self.tr("All project assets ({count})").format(
                count=len(assets)
            ),
        )
        scope = AiAssetContextScope(self.asset_context_scope())
        if scope is AiAssetContextScope.NONE:
            self._render_asset_context(scope, None, None, current)
            return
        try:
            if not hasattr(current, "assets"):
                raise AiAssetContextError(
                    AiAssetContextErrorCode.PROJECT_EMPTY
                )
            snapshot = build_asset_context_snapshot(
                scope,
                project=current,
                selected_asset_ids=selection,
            )
        except AiAssetContextError as error:
            self._render_asset_context(scope, None, error, current)
            return
        self._render_asset_context(scope, snapshot, None, current)

    def _capability_blocker_text(self) -> str:
        """Name why a visible entry cannot run right now, or return "".

        A disabled button without a stated reason is a dead end, so the one
        blocking fact that is not already in the status line is spelled out
        here. The line only exists while something is actually blocked, so it
        never costs height in a healthy state.
        """

        if self.ai_session.edit_task.in_flight:
            return self.tr("An edit task is running")
        status = self._provider_status
        if status is None or not status.ready:
            return ""
        if not self.ai_session.sampling_available:
            return self.tr("Frame analysis needs the native media build")
        return ""

    def _on_asset_scope_changed(self, _index: int) -> None:
        self.refresh_asset_context()
        # A scope change replaces any scope-refusal line in the status with the
        # current request/provider state; it never hides a running request.
        self._update_status_text()

    def _authorized_selection(self, project: object | None) -> tuple[str, ...]:
        if self._asset_context_selection is None:
            return ()
        selected = tuple(self._asset_context_selection())
        if not hasattr(project, "assets"):
            return ()
        present = {asset.id for asset in getattr(project, "assets")}
        return tuple(
            asset_id for asset_id in dict.fromkeys(selected)
            if asset_id in present
        )

    def _render_asset_context(
        self,
        scope: AiAssetContextScope,
        snapshot: AiAssetContextSnapshot | None,
        error: AiAssetContextError | None,
        project: object | None = None,
    ) -> None:
        self.asset_summary.setText(
            self._asset_context_summary(scope, snapshot, error, project)
        )
        self.asset_summary.setVisible(True)
        status = self._provider_status
        endpoint = "" if status is None else status.config.endpoint
        destination = endpoint.partition("://")[2].partition("/")[0]
        count = 0 if snapshot is None else snapshot.asset_count
        scope_text = (
            self.tr("message only")
            if scope is AiAssetContextScope.NONE
            else self.tr("{count} assets").format(count=count)
        )
        brief_lines = [
            self.tr("Send: {scope} · {provider}").format(
                scope=scope_text,
                provider=destination or self.tr("your provider"),
            ),
            (
                self.tr("Edit builds the cut and writes it once")
                if self._mode() is AiAssistantMode.EDIT
                else self.tr("One message runs one validated edit")
                if self._mode() is AiAssistantMode.COMMAND
                else self.tr("Chat never changes the Project")
            ),
        ]
        blocker = self._capability_blocker_text()
        if blocker:
            brief_lines.append(blocker)
        self.context_brief.setText(chr(10).join(brief_lines))
        self.context_toggle.setToolTip(
            self.tr("Review data sent to {provider}").format(
                provider=destination or self.tr("your provider")
            )
        )
        self.context_brief.setToolTip(endpoint)

    def _asset_context_summary(
        self,
        scope: AiAssetContextScope,
        snapshot: AiAssetContextSnapshot | None,
        error: AiAssetContextError | None,
        project: object | None = None,
    ) -> str:
        # A failed request owns a frozen context that Retry will resend. The
        # summary must explain both that frozen request and the *current* scope
        # of a new message, so a changed or withdrawn scope can never be read as
        # the explanation of what Retry sends.
        retry_available = self._chat_retry_available()
        retry_context = (
            self.ai_session.retry_context if retry_available else None
        )
        lines: list[str] = []
        if retry_available:
            lines.extend(self._retry_context_summary(retry_context))
            lines.append(
                self.tr(
                    "The current scope applies to new messages only."
                )
            )
        if scope is AiAssetContextScope.NONE:
            lines.append(
                self.tr(
                    "No assets are attached: Send sends only your message."
                )
            )
        elif error is not None:
            lines.append(asset_context_error_text(error))
        else:
            count = 0 if snapshot is None else snapshot.asset_count
            if scope is AiAssetContextScope.SELECTION:
                lines.append(
                    self.tr(
                        "Assets attached: {count} (Media Panel selection)."
                    ).format(count=count)
                )
                lines.append(
                    self.tr(
                        "Selected assets are the cards selected in the "
                        "Media Panel, not Timeline clips."
                    )
                )
            else:
                lines.append(
                    self.tr(
                        "Assets attached: {count} (all project assets)."
                    ).format(count=count)
                )
            lines.append(
                self.tr(
                    "Fields sent: asset identifier, display name, duration, "
                    "media type, stream details, tags and notes."
                )
            )
            lines.append(
                self.tr("Unknown technical values stay unknown.")
            )
        status = self._provider_status
        endpoint = "" if status is None else status.config.endpoint
        if endpoint:
            lines.append(
                self.tr("Sent to {endpoint}.").format(endpoint=endpoint)
            )
        current_has_assets = (
            scope is not AiAssetContextScope.NONE and error is None
        )
        lines.extend(self._timeline_authorization_summary(project))
        lines.append(
            self.tr(
                "No media files, thumbnails, audio or video are uploaded "
                "by Send, Rough cut or Suggest edits."
            )
        )
        if current_has_assets or retry_context is not None:
            lines.append(
                self.tr(
                    "That applies to Send, Rough cut and Suggest edits. "
                    "Analyzing frames is a separate, explicitly confirmed "
                    "request that uploads low-resolution stills."
                )
            )
        return "\n".join(lines)

    def _timeline_authorization_summary(
        self, project: object | None
    ) -> list[str]:
        """What Suggest edits sends, reusing the candidate owner's counts.

        The counts come from the same resolver the request uses, so the
        pre-send explanation can never promise a different scope than the one
        that would be frozen. Nothing is minted, requested or written here.
        """

        generic = [
            self.tr(
                "Suggest edits sends the authorized timeline structure (tracks "
                "and clips with their exact record and source ranges), even "
                "without attached assets."
            )
        ]
        source = self._candidate_source
        if source is None or project is None:
            # The composition root has not bound this tab's resolver yet (or no
            # project is open): say what the entry sends without inventing
            # counts, so "no assets" can never read as "nothing but text".
            return generic
        try:
            snapshot = source()
        except Exception:  # noqa: BLE001 - a summary never crashes the panel
            return generic
        try:
            target = resolve_incremental_target(
                snapshot,
                scope=self._candidate_scope(),
                selected_asset_ids=self._authorized_selection(project),
            )
        except AiCandidateError as error:
            if error.code is AiCandidateErrorCode.TARGET_SEQUENCE_EMPTY:
                return [
                    self.tr(
                        "Suggest edits needs a timeline with content; an empty "
                        "sequence uses Rough cut."
                    )
                ]
            if error.code is AiCandidateErrorCode.TARGET_TRACK_LOCKED:
                return [
                    self.tr(
                        "Suggest edits is unavailable while the timeline track "
                        "is locked."
                    )
                ]
            return [
                self.tr(
                    "Suggest edits is unavailable for the current timeline."
                )
            ]
        except Exception:  # noqa: BLE001 - a summary never crashes the panel
            return generic
        clips = target.binding.authorized_clip_ids
        tracks = target.binding.authorized_track_ids
        return [
            self.tr(
                "Suggest edits sends the current timeline structure, even "
                "without attached assets: {tracks} editable track(s), "
                "{clips} clip(s)."
            ).format(tracks=len(tracks), clips=len(clips)),
            self.tr(
                "Timeline fields sent: track and clip identifiers, names, "
                "kinds, lock and sync-lock state, and exact record and source "
                "ranges."
            ),
            self.tr(
                "Rough cut and Suggest edits write nothing until you review "
                "the candidate and apply it."
            ),
        ]


    def _retry_context_summary(
        self,
        retry_context: (
            AiAssetContextSnapshot
            | AiCandidateContext
            | AiIncrementalContext
            | AiChatEditContext
            | AiVisualContext
            | None
        ),
    ) -> list[str]:
        """Explain what Retry resends instead of the current scope."""

        if isinstance(retry_context, AiVisualContext):
            # A frame-analysis retry is explained (and offered) on the analysis
            # surface itself: it resends pictures, which this metadata summary
            # must never describe as a metadata-only request.
            return []
        if isinstance(retry_context, AiChatEditContext):
            # A Direct edit retry resends the frozen timeline snapshot and the
            # same command text; it carries no assets at all, so the metadata
            # summary must not claim any and must not read the current scope.
            chat_lines = [
                self.tr(
                    "Retry resends the previous direct-edit request: the frozen "
                    "timeline snapshot and the same command, with no media."
                )
            ]
            chat_status = self._provider_status
            chat_endpoint = (
                "" if chat_status is None else chat_status.config.endpoint
            )
            if chat_endpoint:
                chat_lines.append(
                    self.tr("Retry sends to {endpoint}.").format(
                        endpoint=chat_endpoint
                    )
                )
            chat_lines.append(
                self.tr(
                    "Retry reuses that request's authorization; it does not use "
                    "the current timeline selection or asset scope."
                )
            )
            return chat_lines
        lines: list[str] = []
        if isinstance(retry_context, AiCandidateContext):
            lines.append(
                self.tr(
                    "Retry resends the previous rough-cut request; attached "
                    "assets: {count} ({scope})."
                ).format(
                    count=retry_context.asset_count,
                    scope=self._scope_label(retry_context.scope),
                )
            )
        elif retry_context is None:
            lines.append(
                self.tr(
                    "Retry resends the previous request with no attached "
                    "assets."
                )
            )
        else:
            lines.append(
                self.tr(
                    "Retry resends the previous request; attached assets: "
                    "{count} ({scope})."
                ).format(
                    count=retry_context.asset_count,
                    scope=self._scope_label(retry_context.scope),
                )
            )
        status = self._provider_status
        endpoint = "" if status is None else status.config.endpoint
        if endpoint:
            lines.append(
                self.tr("Retry sends to {endpoint}.").format(
                    endpoint=endpoint
                )
            )
        if retry_context is not None:
            lines.append(
                self.tr(
                    "Retry fields: asset identifier, display name, duration, "
                    "media type, stream details, tags and notes."
                )
            )
        lines.append(
            self.tr(
                "Retry reuses that request's authorization; it does not use "
                "the current asset scope."
            )
        )
        return lines

    def _scope_label(self, scope: AiAssetContextScope) -> str:
        if scope is AiAssetContextScope.SELECTION:
            return self.tr("Media Panel selection")
        if scope is AiAssetContextScope.PROJECT:
            return self.tr("all project assets")
        return self.tr("no assets")

    def _refresh_settings_view(self) -> None:
        status = self.ai_session.status()
        self.settings_view.load_config(
            status.config,
            has_api_key=status.has_api_key,
            key_problem=status.problem,
        )

    def _refresh_provider_state(self) -> None:
        if self._ai_shutdown:
            return
        # The configuration document and the credential presence are read once
        # per configuration change and per request end, not per streamed delta.
        status = self.ai_session.status()
        self._provider_status = status
        self.send_button.setEnabled(status.ready and self.ai_session.can_send)
        self.send_button.setToolTip(
            self.tr("Send this message")
            if status.ready
            else self.tr("Open AI settings to configure a provider.")
        )
        self._sync_mode_copy()
        self._sync_conversation()
        self.refresh_asset_context()

    def _save_ai_settings(self) -> None:
        if self._ai_shutdown:
            return
        view = self.settings_view
        try:
            config = view.config_from_form().validated()
        except AiProviderConfigError as error:
            view.show_feedback(self._config_error_text(error), error=True)
            return
        api_key = view.api_key_text()
        try:
            # One fail-closed write: a rejected key leaves the previous
            # configuration/credential pair untouched instead of pairing the
            # new endpoint with an older key.
            status = self.ai_session.save_settings(
                config,
                api_key=api_key or None,
            )
        except AiProviderSettingsFailure as error:
            view.show_feedback(self._settings_failure_text(error), error=True)
            return
        except AiProviderFailure as error:
            view.show_feedback(self._failure_feedback(error), error=True)
            return
        view.clear_api_key()
        view.load_config(
            status.config,
            has_api_key=status.has_api_key,
            key_problem=status.problem,
        )
        view.show_feedback(self.tr("AI settings saved."))
        self._refresh_provider_state()

    def _delete_api_key(self) -> None:
        if self._ai_shutdown:
            return
        view = self.settings_view
        try:
            status = self.ai_session.delete_api_key()
        except AiProviderFailure as error:
            view.show_feedback(self._failure_feedback(error), error=True)
            return
        view.set_key_present(
            status.has_api_key,
            problem=status.problem,
        )
        view.show_feedback(self.tr("The saved API key was deleted."))
        self._refresh_provider_state()

    def _test_connection(self) -> None:
        if self._ai_shutdown:
            return
        view = self.settings_view
        try:
            config = view.config_from_form().validated()
        except AiProviderConfigError as error:
            view.show_feedback(self._config_error_text(error), error=True)
            return
        stored = self.ai_session.status().config
        if config != stored or view.api_key_text():
            view.show_feedback(
                self.tr(
                    "Save the settings before testing the connection."
                ),
                error=True,
            )
            return
        if not self.ai_session.start_probe():
            return
        view.set_busy(True)
        view.show_feedback(self.tr("Testing the connection…"))

    def _on_probe_finished(self, failure: object) -> None:
        if self._ai_shutdown:
            return
        view = self.settings_view
        view.set_busy(False)
        if failure is None:
            view.show_feedback(self.tr("Connection succeeded."))
            return
        view.show_feedback(failure_text(failure), error=True)

    def _config_error_text(self, error: AiProviderConfigError) -> str:
        if error.code is AiProviderConfigErrorCode.INVALID_MODEL:
            return self.tr("Enter a model name.")
        if error.code is AiProviderConfigErrorCode.INVALID_ENDPOINT:
            return self.tr("Enter an http or https endpoint.")
        if error.code is AiProviderConfigErrorCode.INVALID_VISION_MODEL:
            return self.tr("Enter one image model name without spaces.")
        return self.tr(
            "Enter an http or https endpoint and a model name."
        )

    def _settings_failure_text(
        self,
        error: AiProviderSettingsFailure,
    ) -> str:
        if error.code is AiProviderSettingsFailureCode.UNAVAILABLE:
            return self.tr("No AI settings directory is available.")
        return self.tr("The AI settings could not be saved.")

    def _failure_feedback(self, error: AiProviderFailure) -> str:
        return failure_text(error.failure)

    # -- conversation --------------------------------------------------------

    def _send_message(self) -> None:
        if self._ai_shutdown:
            return
        mode = self._mode()
        if mode is AiAssistantMode.EDIT:
            # Edit mode turns one Send into one reviewed task. Ordinary chat
            # prompts are never parsed into an edit, and an edit never happens
            # without the review: the routing is the visible mode, not a
            # keyword in the text.
            self._start_edit_task()
            return
        if mode is AiAssistantMode.COMMAND:
            # Direct edit turns one Send into one strict edit command that is
            # validated locally and written through the one editing
            # transaction. The text is never interpreted as chat, and chat is
            # never upgraded by a keyword.
            self._start_chat_edit()
            return
        text = self.draft.toPlainText()
        asset_context: AiAssetContextSnapshot | None = None
        project: object | None = None
        if text.strip() and self._asset_context_project is not None:
            project = self._asset_context_project()
        if text.strip():
            scope = AiAssetContextScope(self.asset_context_scope())
            if self._asset_context_project is None:
                scope = AiAssetContextScope.NONE
            if (
                scope is not AiAssetContextScope.NONE
                and not hasattr(project, "assets")
            ):
                self.status.setText(
                    asset_context_error_text(
                        AiAssetContextError(
                            AiAssetContextErrorCode.PROJECT_EMPTY
                        )
                    )
                )
                return
            try:
                asset_context = build_asset_context_snapshot(
                    scope,
                    project=project,
                    selected_asset_ids=self._authorized_selection(project),
                )
            except AiAssetContextError as error:
                # The refusal is the authority: nothing was sent and the draft
                # stays exactly as the user wrote it.
                self.refresh_asset_context(project)
                self.status.setText(asset_context_error_text(error))
                return
            # Re-render from the very Project the snapshot was built from, so
            # the visible summary cannot describe a different authorization.
            self.refresh_asset_context(project)
        footprint = self._request_footprint_lines(asset_context)
        try:
            self.ai_session.send(text, asset_context=asset_context)
        except AiConversationError as error:
            self.status.setText(conversation_error_text(error))
            return
        messages = self.ai_session.messages
        request_id = messages[-1].request_id if messages else None
        if request_id is not None:
            self._remember_footprint(request_id, footprint)
        self.draft.clear()
        self._last_event = None
        # A new Send consumes any pending retry state: its explanation must not
        # describe the request that is now running.
        self.refresh_asset_context(project)
        self._sync_conversation()

    # -- Direct edit: one Chat message, one transaction ---------------------

    def _edit_local_context(self) -> AiChatEditLocalContext:
        """Read this tab's accepted selection and playhead, or nothing."""

        source = self._edit_context_source
        if source is None:
            return AiChatEditLocalContext(
                selection_clip_ids=(),
                primary_clip_id=None,
                playhead=Time.zero(),
            )
        try:
            context = source()
        except Exception:  # noqa: BLE001 - an unreadable state has no selection
            context = None
        if context is None:
            return AiChatEditLocalContext(
                selection_clip_ids=(),
                primary_clip_id=None,
                playhead=Time.zero(),
            )
        return context

    def chat_edit_disclosure_text(self) -> str:
        """What one Direct edit message reads and may write, before it is sent.

        It is derived from the same sources the request freezes, so the visible
        disclosure cannot describe a wider read than the one that happens.
        """

        source = self._candidate_source
        if source is None:
            return ""
        try:
            project = source().project
        except Exception:  # noqa: BLE001 - no readable Project, no disclosure
            return ""
        track_count = len(project.timeline.tracks)
        clip_count = sum(
            len(track.items) for track in project.timeline.tracks
        )
        context = self._edit_local_context()
        selection = (
            ", ".join(context.selection_clip_ids)
            if context.selection_clip_ids
            else self.tr("none")
        )
        service = self._task_service_target()
        service_text = (
            self._task_service_label(service)
            if service is not None
            else self.tr("no validated AI service")
        )
        return self.tr(
            "Direct edit reads this tab only: {tracks} tracks, {clips} clips, "
            "the selection ({selection}) and the playhead "
            "{playhead} s. No media, thumbnail, audio or other tab is sent. "
            "Service: {service}. Movix validates one closed command answer "
            "locally and may write one undoable editing step; a refused, "
            "cancelled or failed answer writes nothing."
        ).format(
            tracks=track_count,
            clips=clip_count,
            selection=selection,
            playhead=format_exact_seconds(context.playhead),
            service=service_text,
        )

    def _start_chat_edit(self) -> None:
        """Freeze one Chat edit message and send it; nothing is written yet."""

        if self._ai_shutdown or not self.ai_session.can_send:
            return
        if self.ai_session.edit_task.in_flight:
            return
        text = self.draft.toPlainText().strip()
        if not text:
            self.status.setText(
                self.tr(
                    "Describe one edit first, for example: delete the first 3 "
                    "seconds of the selected clip."
                )
            )
            return
        source = self._candidate_source
        if source is None:
            self.status.setText(
                candidate_error_text(AiCandidateError(AiCandidateErrorCode.STALE))
            )
            return
        try:
            snapshot = source()
            target = resolve_chat_edit_target(
                snapshot, local_context=self._edit_local_context()
            )
            context = build_chat_edit_context(target=target, command=text)
        except AiCandidateError as error:
            self._candidate_kind = AiCandidateKind.CHAT_EDIT
            self._candidate_failure = error
            self._candidate_retryable = False
            self.refresh_candidate()
            return
        except Exception:  # noqa: BLE001 - never crash the panel
            self._candidate_kind = AiCandidateKind.CHAT_EDIT
            self._candidate_failure = AiCandidateError(
                AiCandidateErrorCode.STALE
            )
            self._candidate_retryable = False
            self.refresh_candidate()
            return
        # One message owns one frozen context: a later selection or Project
        # change cannot widen it, and a retry resends exactly this.
        self._drop_settled_task()
        self._chat_edit_context = context
        self._candidate_context = None
        self._incremental_context = None
        self._candidate_kind = AiCandidateKind.CHAT_EDIT
        self._candidate_failure = None
        self._candidate_retryable = False
        self._candidate_previewing = False
        try:
            request_id = self.ai_session.send(text, asset_context=context)
        except AiConversationError as error:
            self.status.setText(conversation_error_text(error))
            return
        self._candidate_request_id = request_id
        self.draft.clear()
        self._last_event = None
        self.refresh_asset_context(target.project)
        self.status.setText(self.chat_edit_disclosure_text())
        self._sync_conversation()

    def _schedule_chat_edit_apply(self, plan: AiChatEditPlan) -> None:
        """Queue the one Apply of a validated Chat edit for the next turn.

        Committing inside the stream handler would run the editing transaction
        re-entrantly. The next turn is not a new authorization: the queued step
        re-checks the same candidate before it emits, and the composition root
        proves the same facts again at the commit boundary.
        """

        self._chat_apply_pending = plan.candidate_id
        QTimer.singleShot(0, self._apply_chat_edit_candidate)

    def _apply_chat_edit_candidate(self) -> None:
        """Commit the validated Chat edit of this message, once."""

        candidate_id = self._chat_apply_pending
        self._chat_apply_pending = None
        if candidate_id is None or self._ai_shutdown:
            return
        status = self.ai_session.candidate_status
        plan = status.plan
        if (
            plan is None
            or plan.candidate_id != candidate_id
            or not status.can_apply
        ):
            # A cancelled, closed, replaced or stale message keeps its right to
            # withdraw: a queued Apply of it never writes anything.
            self._render_candidate()
            return
        self._automatic_apply_chat_id = candidate_id
        try:
            self.candidate_apply_requested.emit(plan)
        finally:
            self._automatic_apply_chat_id = None

    def _chat_apply_authorized(self, plan: object) -> bool:
        """Whether the queued Chat edit Apply may still write.

        The composition root calls this after the Apply's last event-processing
        window and before the one editing transaction, so a Stop, a close, a
        switched tab or a stale candidate delivered in that window cannot be
        followed by a write.
        """

        candidate_id = self._automatic_apply_chat_id
        if self._ai_shutdown or candidate_id is None:
            return False
        status = self.ai_session.candidate_status
        if (
            status.plan is None
            or status.plan.candidate_id != candidate_id
            or getattr(plan, "candidate_id", None) != candidate_id
            or not status.can_apply
        ):
            if status.blocked is not None:
                self.mark_candidate_apply_failed(status.blocked)
            return False
        return True

    def begin_chat_apply_window(self, candidate_id: str) -> None:
        """Re-enter the automatic Apply window of one admitted Chat edit.

        A Direct edit that adds Timeline transitions finishes its media proof
        before it writes, so its automatic Apply arrives later than the emit
        that started it. The composition root re-enters the same window around
        that one dispatch, and :meth:`_chat_apply_authorized` still proves the
        same candidate there, so a Stop, a close, a switched tab or a stale
        candidate inside the proof cannot be followed by a write.
        """

        self._automatic_apply_chat_id = candidate_id

    def end_chat_apply_window(self) -> None:
        """Leave the re-entered automatic Apply window of one Chat edit."""

        self._automatic_apply_chat_id = None

    def _chat_edit_summary_text(self, plan: AiChatEditPlan) -> str:
        """The operation summary, history name and undo state of one message."""

        review = review_chat_edit_candidate(plan)
        status = self.ai_session.candidate_status
        lines: list[str] = [
            self.tr("Instruction: {command}").format(command=plan.command),
            self.tr("One editing step: {name}").format(
                name=review.history_name
            ),
        ]
        lines.extend(
            _chat_edit_operation_text(item) for item in review.operations
        )
        lines.append(
            self.tr("Tracks this message may change: {tracks}").format(
                tracks=", ".join(review.tracks) or self.tr("none")
            )
        )
        if review.assumptions:
            lines.append(
                self.tr("Assumptions: {items}").format(
                    items="; ".join(review.assumptions)
                )
            )
        if review.unsupported:
            lines.append(
                self.tr("Not supported: {items}").format(
                    items="; ".join(review.unsupported)
                )
            )
        if review.warnings:
            lines.append(
                self.tr("Warnings: {items}").format(
                    items="; ".join(review.warnings)
                )
            )
        if status.applied:
            undo = self.tr("available")
            if self._undo_available_source is not None:
                try:
                    undo = (
                        self.tr("available")
                        if self._undo_available_source()
                        else self.tr("not available")
                    )
                except Exception:  # noqa: BLE001 - unknown is not "available"
                    undo = self.tr("unknown")
            lines.append(
                self.tr(
                    "Written to this Project as one history entry \"{name}\". "
                    "Undo is {undo}; one Redo restores the same result."
                ).format(name=review.history_name, undo=undo)
            )
        elif status.rejected:
            lines.append(
                self.tr(
                    "This message was rejected. Nothing was written and the "
                    "Project is unchanged."
                )
            )
        elif status.blocked is not None:
            lines.append(
                candidate_error_text(AiCandidateError(status.blocked))
            )
        else:
            lines.append(
                self.tr(
                    "Validated locally; the one editing step is being written."
                )
            )
        return "\n".join(lines)

    def _cancel_request(self) -> None:
        if not self._ai_shutdown:
            self._chat_apply_pending = None
            self.ai_session.cancel()
            if self.ai_session.edit_task.in_flight:
                self._cancel_edit_task()
        self.refresh_asset_context()
        self._sync_conversation()

    def _retry_request(self) -> None:
        if self._ai_shutdown or not self._chat_retry_available():
            return
        try:
            self.ai_session.retry()
        except AiConversationError as error:
            self.status.setText(conversation_error_text(error))
            return
        self._last_event = None
        self._sync_conversation()

    def _on_ai_event(self, event: object) -> None:
        """Apply one marshalled provider event on the GUI thread."""

        if self._ai_shutdown or not isinstance(event, AiStreamEvent):
            return
        self._last_event = None if event.is_terminal else event
        if event.is_terminal:
            self._finish_longform_request(event)
            self._finish_analysis_request(event)
            self._finish_candidate_request(event)
            self._refresh_provider_state()
            self._render_analysis()
            return
        self._sync_conversation()

    def _finish_candidate_request(self, event: AiStreamEvent) -> None:
        """Close the rough-cut request this terminal event belongs to.

        Only the request this panel started as a rough cut is parsed; a normal
        chat reply, another tab's answer or a late event of a replaced request
        never becomes a plan.
        """

        request_id = self._candidate_request_id
        if request_id is None or event.request_id != request_id:
            return
        if event.kind is AiStreamEventKind.REQUEST_FINISHED:
            message = self._last_assistant_message()
            self._candidate_request_id = None
            if message is None:
                return
            self._finish_candidate_generation(message, request_id)
            return
        self._candidate_request_id = None
        if event.kind is AiStreamEventKind.REQUEST_FAILED:
            self._task_detail = failure_text(event.failure)
            if self._task_generation:
                self._fail_task_generation(
                    self._edit_task_or_none(),
                    AiCandidateErrorCode.RESPONSE_MISSING,
                )
                return
            self._candidate_failure = AiCandidateError(
                AiCandidateErrorCode.RESPONSE_MISSING
            )
            self._candidate_retryable = True
            self._render_candidate()
            return
        # Cancelled: the answer has no acceptance right, so no candidate and no
        # retry surface is created from it.
        self._candidate_failure = None
        self._candidate_retryable = False
        if self._task_generation:
            # Stop already withdrew the task's acceptance right; a late answer
            # never becomes a candidate.
            self._task_generation = False
            self._render_edit_task()
            return
        self._render_candidate()

    def _last_assistant_message(self) -> object | None:
        for message in reversed(self.ai_session.messages):
            if message.is_assistant:
                return message
        return None

    def _sync_conversation(self) -> None:
        if self._ai_shutdown:
            return
        messages = self.ai_session.messages
        if len(messages) != len(self._message_rows):
            self._rebuild_transcript(messages)
        for row, message in zip(self._message_rows, messages):
            row.update_message(
                message,
                state_text=message_state_text(message),
            )
        self.transcript.setVisible(bool(messages))
        self.welcome.setVisible(not messages)
        self.suggestions_title.setVisible(not messages)
        for button in self.suggestion_buttons:
            button.setVisible(not messages)
        self.cancel_button.setVisible(self.ai_session.can_cancel)
        self.retry_button.setVisible(self._chat_retry_available())
        status = self._provider_status
        ready = False if status is None else status.ready
        self.send_button.setEnabled(ready and self.ai_session.can_send)
        legacy_entries = self._legacy_entries_available()
        self.generate_button.setEnabled(
            ready
            and self.ai_session.can_send
            and self._candidate_source is not None
            and legacy_entries
        )
        self.edit_button.setEnabled(
            ready
            and self.ai_session.can_send
            and self._candidate_source is not None
            and legacy_entries
        )
        # The analysis entry is reachable whenever a provider is configured:
        # pressing it with no image model explains that choice instead of
        # silently doing nothing.
        self.analyze_button.setEnabled(
            ready
            and self.ai_session.can_send
            and self.ai_session.sampling_available
            and self._candidate_source is not None
            and not self._analysis_sampling
            and not self._analysis_scene_probing
            and legacy_entries
        )
        self.mode_select.setEnabled(not self.ai_session.edit_task.in_flight)
        self._render_edit_task()
        self._update_status_text()
        bar = self.body.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _rebuild_transcript(
        self,
        messages: tuple[AiConversationMessage, ...],
    ) -> None:
        layout = self.transcript_layout
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._message_rows = []
        for message in messages:
            row = _AssistantMessageRow(
                message,
                self.transcript,
                footprint=self._footprints_for(message),
            )
            layout.addWidget(row)
            self._message_rows.append(row)

    def _footprints_for(
        self, message: AiConversationMessage
    ) -> tuple[str, ...]:
        if not message.is_assistant or message.request_id is None:
            return ()
        return self._request_footprints.get(message.request_id, ())

    def _remember_footprint(
        self, request_id: str, lines: tuple[str, ...]
    ) -> None:
        self._request_footprints[request_id] = lines
        self._request_footprint_order.append(request_id)
        while len(self._request_footprint_order) > 24:
            stale = self._request_footprint_order.pop(0)
            self._request_footprints.pop(stale, None)

    def _request_footprint_lines(
        self,
        asset_context: AiAssetContextSnapshot | None,
    ) -> tuple[str, ...]:
        """The facts one request read, frozen when it was sent."""

        status = self._provider_status
        config = None if status is None else status.config
        scope = AiAssetContextScope(self.asset_context_scope())
        count = 0 if asset_context is None else asset_context.asset_count
        read = (
            self.tr("Read: message only")
            if scope is AiAssetContextScope.NONE or count == 0
            else self.tr("Read: {count} assets").format(count=count)
        )
        lines = [read]
        if config is not None and config.model:
            lines.append(self.tr("Model: {model}").format(model=config.model))
        if config is not None and config.endpoint:
            host = config.endpoint.partition("://")[2].partition("/")[0]
            if host:
                lines.append(self.tr("Sent to: {host}").format(host=host))
        lines.append(self.tr("No media file or thumbnail is uploaded"))
        return tuple(lines)

    def _legacy_entries_available(self) -> bool:
        """Whether the pre-mode explicit entries may start a bare request.

        While one Edit task owns this tab's candidate, the task surface is the
        only place that may replace it, so the analysis / Rough cut / Suggest
        edits entries stay off instead of silently competing with it.
        """

        owner = self.ai_session.edit_task
        task = owner.task
        if task is None:
            return True
        return owner.phase in {
            AiEditTaskPhase.APPLIED,
            AiEditTaskPhase.CANCELLED,
            AiEditTaskPhase.STALE,
            AiEditTaskPhase.TARGET_CHANGED,
        }

    def _chat_retry_available(self) -> bool:
        """Whether the footer Retry belongs to a chat/metadata/plan request.

        A failed frame-analysis request also leaves a retryable conversation
        state, but its images may only be re-sent from the analysis surface,
        where the frozen frames and the upload disclosure are visible.
        """

        if self._ai_shutdown or not self.ai_session.can_retry:
            return False
        # An edit task retries its own frozen step from its own surface; the
        # footer Retry must never re-send that request without the task.
        if self.ai_session.edit_task.task is not None:
            return False
        return not isinstance(
            self.ai_session.retry_context, AiVisualContext
        )

    def _update_status_text(self) -> None:
        if self.ai_session.can_cancel:
            event = self._last_event
            self.status.setText(
                self.tr("Waiting for the provider…")
                if event is None
                else stream_status_text(event)
            )
            return
        if self._chat_retry_available():
            self.status.setText(failure_text(self._failed_failure()))
            return
        messages = self.ai_session.messages
        if messages and messages[-1].state is AiMessageState.CANCELLED:
            self.status.setText(self.tr("The response was cancelled."))
            return
        status = self._provider_status
        if status is not None and status.ready:
            if self._mode() is AiAssistantMode.COMMAND:
                # The pre-send disclosure of a Direct edit message stays
                # visible whenever nothing else is running, so what one Send
                # reads and may write is readable before it happens.
                disclosure = self.chat_edit_disclosure_text()
                if disclosure:
                    self.status.setText(disclosure)
                    return
            self.status.setText(
                self.tr("Ready to plan this cut.")
                if self._mode() is AiAssistantMode.EDIT
                else self.tr("Ready to run one edit.")
                if self._mode() is AiAssistantMode.COMMAND
                else self.tr("Ready to talk about this cut.")
            )
            return
        problem = (
            AiFailureCode.NOT_CONFIGURED
            if status is None or status.problem is None
            else status.problem
        )
        self.status.setText(provider_problem_text(problem))

    def _failed_failure(self) -> AiFailure | None:
        for message in reversed(self.ai_session.messages):
            if message.is_assistant:
                return message.failure
        return None

    def _apply_frame_rounding(self) -> None:
        floating = self._presentation is _AssistantPresentation.WINDOW
        if bool(self.header.property(_FLOATING_FRAME_PROPERTY)) is floating:
            return
        self.header.setProperty(_FLOATING_FRAME_PROPERTY, floating)
        style = self.header.style()
        style.unpolish(self.header)
        style.polish(self.header)
        self.header.update()

    def _apply_suggestion(self, suggestion: str) -> None:
        """Fill the draft with one suggestion; never start a task."""

        existing = self.draft.toPlainText().strip()
        text = self.tr(suggestion)
        self.draft.setPlainText(text if not existing else f"{existing}\n{text}")
        self.draft.moveCursor(QTextCursor.MoveOperation.End)

    def _request_mode_change(self) -> None:
        if self._presentation is _AssistantPresentation.WINDOW:
            self.sidebar_requested.emit()
        else:
            self.window_requested.emit()

    def _apply_presentation_copy(self) -> None:
        floating = self._presentation is _AssistantPresentation.WINDOW
        text = self.tr("Sidebar") if floating else self.tr("Window")
        action = (
            self.tr("Open in Sidebar")
            if floating
            else self.tr("Open in Window")
        )
        self.mode_button.setText(text)
        self.mode_button.setToolTip(action)
        self.mode_button.setStatusTip(action)
        self.mode_button.setAccessibleName(action)
        collapse = self.tr("Collapse assistant")
        self.collapse_button.setToolTip(collapse)
        self.collapse_button.setStatusTip(collapse)
        self.collapse_button.setAccessibleName(collapse)


_TASK_ERROR_TEXT: dict[AiEditTaskErrorCode, str] = {
    AiEditTaskErrorCode.CLOSED: (
        "This assistant session is closed."
    ),
    AiEditTaskErrorCode.BUSY: (
        "This tab already has an edit task running."
    ),
    AiEditTaskErrorCode.PHASE: (
        "The task is not in a state that allows that action."
    ),
    AiEditTaskErrorCode.EMPTY_REQUEST: (
        "Describe the edit you want first."
    ),
    AiEditTaskErrorCode.ILLEGAL_DURATION: (
        "The target length must be longer than 0 s."
    ),
    AiEditTaskErrorCode.AUTHORIZATION_MISMATCH: (
        "The frame analysis does not cover exactly the authorized assets."
    ),
    AiEditTaskErrorCode.SERVICE_TARGET_CHANGED: (
        "The AI service this task was confirmed for changed."
    ),
}


def _task_error_text(error: object) -> str:
    """One translated explanation of a typed edit-task refusal."""

    code = getattr(error, "code", None)
    source = _TASK_ERROR_TEXT.get(code)
    if source is None:  # pragma: no cover - closed enum above
        return str(getattr(error, "code", error))
    return QCoreApplication.translate("_WorkspaceAssistantPanel", source)


def _chat_edit_operation_text(item: AiChatEditOperationSummary) -> str:
    """Render one reviewed operation through the one Qt translator.

    The app layer projects facts only, so every user-visible phrase of a
    Direct-edit summary is produced here with the same catalogue the rest of
    the Assistant uses. Technical tokens (the operation kind, object IDs),
    exact values and user- or model-provided names stay verbatim.
    """

    parts = [f"{item.index}. {item.kind.value}"]
    if item.clip_ids:
        parts.append(
            QCoreApplication.translate(
                "_WorkspaceAssistantPanel", "Clip {clips}"
            ).format(clips=", ".join(item.clip_ids))
        )
    if (
        item.kind is AiChatEditOperationKind.MOVE_CLIP
        and item.source_track_id != item.target_track_id
        and item.source_track_name is not None
        and item.target_track_name is not None
    ):
        parts.append(
            QCoreApplication.translate(
                "_WorkspaceAssistantPanel",
                "from Track \"{source}\" to Track \"{target}\"",
            ).format(
                source=item.source_track_name,
                target=item.target_track_name,
            )
        )
    elif item.track_name is not None:
        parts.append(
            QCoreApplication.translate(
                "_WorkspaceAssistantPanel", "on Track \"{track}\""
            ).format(track=item.track_name)
        )
    detail = _chat_edit_operation_detail(item)
    if detail:
        parts.append(detail)
    if item.depends_on:
        parts.append(
            QCoreApplication.translate(
                "_WorkspaceAssistantPanel", "after {operations}"
            ).format(operations=", ".join(item.depends_on))
        )
    if item.note:
        parts.append(item.note)
    return " - ".join(part for part in parts if part)


def _chat_edit_operation_detail(item: AiChatEditOperationSummary) -> str:
    """The translated one-line description of one reviewed operation."""

    kind = item.kind
    if kind is AiChatEditOperationKind.CLOSE_GAP:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "close gaps from record time 0"
        )
    if kind is AiChatEditOperationKind.RENAME_TRACK:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "rename to \"{name}\""
        ).format(name=item.new_track_name or "")
    if kind is AiChatEditOperationKind.SET_TRACK_LOCK:
        source = "lock the Track" if item.locked else "unlock the Track"
        return QCoreApplication.translate("_WorkspaceAssistantPanel", source)
    if kind is AiChatEditOperationKind.SET_TRACK_MUTE:
        source = "mute the Track" if item.muted else "unmute the Track"
        return QCoreApplication.translate("_WorkspaceAssistantPanel", source)
    if kind is AiChatEditOperationKind.SET_TRACK_SOLO:
        source = "solo the Track" if item.soloed else "clear solo"
        return QCoreApplication.translate("_WorkspaceAssistantPanel", source)
    if kind is AiChatEditOperationKind.ADD_TRACK:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel",
            "add a {kind} Track named \"{name}\"",
        ).format(
            kind="" if item.track_kind is None else item.track_kind.value,
            name=item.new_track_name or "",
        )
    if kind is AiChatEditOperationKind.REMOVE_TRACK:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "remove the empty Track"
        )
    if kind is AiChatEditOperationKind.REORDER_TRACK:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "move to order {index}"
        ).format(index=item.to_index)
    if kind is AiChatEditOperationKind.ADD_CAPTION_CUE:
        source_range = item.range
        assert source_range is not None
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel",
            "caption \"{text}\" from {start} to {end} s",
        ).format(
            text=item.text or "",
            start=format_exact_seconds(source_range.start),
            end=format_exact_seconds(source_range.end),
        )
    if kind is AiChatEditOperationKind.ADD_TRANSITION:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel",
            "cross dissolve of {frames} frames between {left} and {right}",
        ).format(
            frames=item.duration_frames,
            left=item.clip_ids[0] if item.clip_ids else "",
            right=item.right_clip_id or "",
        )
    if kind is AiChatEditOperationKind.DELETE_CLIP:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "delete the Clip"
        )
    if kind is AiChatEditOperationKind.DELETE_RANGE:
        source_range = item.range
        assert source_range is not None
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "delete {start}..{end} s"
        ).format(
            start=format_exact_seconds(source_range.start),
            end=format_exact_seconds(source_range.end),
        )
    if kind is AiChatEditOperationKind.TRIM_START:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "new record start {time} s"
        ).format(time=_chat_edit_time_text(item.target_time))
    if kind is AiChatEditOperationKind.TRIM_END:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "new record end {time} s"
        ).format(time=_chat_edit_time_text(item.target_time))
    if kind is AiChatEditOperationKind.SPLIT_CLIP:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "split at {time} s"
        ).format(time=_chat_edit_time_text(item.target_time))
    if kind is AiChatEditOperationKind.DUPLICATE_CLIP:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "duplicate immediately after the Clip"
        )
    if kind is AiChatEditOperationKind.MOVE_CLIP:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "start at {time} s"
        ).format(time=_chat_edit_time_text(item.target_time))
    if kind is AiChatEditOperationKind.SET_AUDIO_LEVEL:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "level {level} dB"
        ).format(level=item.level_db)
    if kind is AiChatEditOperationKind.SET_AUDIO_MUTE:
        source = "mute" if item.muted else "unmute"
        return QCoreApplication.translate("_WorkspaceAssistantPanel", source)
    if kind is AiChatEditOperationKind.SET_AUDIO_FADE:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel",
            "fade in {start} s, fade out {end} s",
        ).format(
            start=_chat_edit_time_text(item.fade_in),
            end=_chat_edit_time_text(item.fade_out),
        )
    if kind is AiChatEditOperationKind.SET_OPACITY:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "opacity {value}"
        ).format(value=item.opacity)
    if kind is AiChatEditOperationKind.SET_BLEND_MODE:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "blend mode {value}"
        ).format(value=item.blend_mode)
    if kind is AiChatEditOperationKind.SET_TRANSFORM:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel",
            "position ({x}, {y}), scale {scale}, rotation {rotation} deg",
        ).format(
            x=item.position_x,
            y=item.position_y,
            scale=item.scale,
            rotation=item.rotation_degrees_cw,
        )
    if kind is AiChatEditOperationKind.SET_SPEED:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "speed {value}x"
        ).format(value=item.speed)
    if kind is AiChatEditOperationKind.ADD_EFFECT:
        if item.effect_kind is None:
            return QCoreApplication.translate(
                "_WorkspaceAssistantPanel", "add an effect"
            )
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "add the default {kind} effect"
        ).format(kind=item.effect_kind)
    if kind is AiChatEditOperationKind.ADD_KEYFRAMES:
        if item.parameter is None:
            return QCoreApplication.translate(
                "_WorkspaceAssistantPanel", "add keyframes"
            )
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel",
            "add {count} {parameter} keyframes",
        ).format(count=item.keyframe_count, parameter=item.parameter)
    if kind is AiChatEditOperationKind.SET_COLOR:
        return QCoreApplication.translate(
            "_WorkspaceAssistantPanel", "grading {values}"
        ).format(
            values=", ".join(
                f"{name}={value}" for name, value in item.color_overrides
            )
        )
    assert kind is AiChatEditOperationKind.SET_LUT
    return QCoreApplication.translate(
        "_WorkspaceAssistantPanel",
        "apply the library LUT \"{name}\" at intensity {value}",
    ).format(name=item.lut_name or "", value=item.lut_intensity)


def _chat_edit_time_text(value: object) -> str:
    """Exact seconds of one reviewed record time, or an empty string."""

    return "" if value is None else format_exact_seconds(value)


class _WorkspaceAssistantWindow(QWidget):
    """The non-modal floating assistant window for the current Workspace.

    The window is frameless so the shared panel header stays the only title
    row. It can be dragged by that header, resized with its size grip and never
    shrinks below the accepted minimum. Closing it collapses the assistant.

    The outer frame is painted by this top-level widget itself: it is
    translucent, so the theme's rounded background and its single 1px border
    are the only outline the user sees. The panel, header, resize row and body
    inside it stay 1px inside that border, and the two regions that actually
    reach the rounded corners round themselves, so no square corner can show
    through.
    """

    collapse_requested = Signal()

    _MINIMUM_SIZE = QSize(360, 420)
    _DEFAULT_SIZE = QSize(420, 620)
    _PLACEMENT_GAP = 10

    def __init__(self, page: QWidget) -> None:
        super().__init__(page, Qt.WindowType.Window)
        self.setObjectName("movix-assistant-window")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        # Without a translucent top level the platform still fills the whole
        # window rectangle, so a border-radius on the panel alone would never
        # produce rounded window corners.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(self.tr("Movix Assistant"))
        self.setMinimumSize(self._MINIMUM_SIZE)
        self.resize(self._DEFAULT_SIZE)
        self.panel: _WorkspaceAssistantPanel | None = None
        self._drag_offset: QPoint | None = None
        self._placed = False
        layout = QVBoxLayout(self)
        # One logical pixel for the single 1px border the theme draws.
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        # The size grip lives in its own bottom row instead of floating over
        # the panel, so no control can ever be covered by it.
        self.resize_row = QWidget(self)
        self.resize_row.setObjectName("movix-assistant-resize-row")
        self.resize_row.setFixedHeight(18)
        resize_layout = QHBoxLayout(self.resize_row)
        resize_layout.setContentsMargins(0, 1, 3, 0)
        resize_layout.setSpacing(0)
        resize_layout.addStretch(1)
        self.size_grip = QSizeGrip(self.resize_row)
        self.size_grip.setObjectName("movix-assistant-size-grip")
        resize_layout.addWidget(self.size_grip)
        layout.addWidget(self.resize_row)

    def paintEvent(self, event: object) -> None:
        """Paint the theme's rounded frame as the one and only outline.

        A ``QWidget`` subclass does not draw a style-sheet box by itself, so
        the documented ``PE_Widget`` projection is what makes the accepted
        ``background``/``border``/``border-radius`` real. The translucent top
        level keeps everything outside that rounded shape see-through.
        """

        option = QStyleOption()
        option.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_Widget,
            option,
            painter,
            self,
        )

    def place_near(self, anchor: QWidget) -> None:
        """Place the first floating presentation next to its entry.

        The window opens over the editing area next to the entry the user just
        used instead of at an arbitrary screen corner, and it stays inside the
        Workspace window so the user never has to hunt for it.
        """

        if self._placed:
            return
        host = anchor.window()
        area = QRect(host.mapToGlobal(QPoint(0, 0)), host.size())
        origin = anchor.mapToGlobal(QPoint(0, 0))
        x = origin.x()
        y = origin.y() - self.height() - self._PLACEMENT_GAP
        x = max(area.left(), min(x, area.right() + 1 - self.width()))
        y = max(area.top(), min(y, area.bottom() + 1 - self.height()))
        self.move(x, y)
        self._placed = True

    def set_panel(self, panel: _WorkspaceAssistantPanel) -> None:
        if self.panel is panel:
            return
        self.panel = panel
        layout = self.layout()
        assert layout is not None
        layout.insertWidget(0, panel)
        panel.set_presentation(_AssistantPresentation.WINDOW)
        panel.header.installEventFilter(self)
        layout.setStretch(0, 1)
        layout.setStretch(1, 0)

    def detach_panel(self) -> _WorkspaceAssistantPanel | None:
        panel = self.panel
        if panel is None:
            return None
        panel.header.removeEventFilter(self)
        layout = self.layout()
        assert layout is not None
        layout.removeWidget(panel)
        panel.setParent(None)
        self.panel = None
        return panel

    def closeEvent(self, event: object) -> None:
        # Closing the assistant only collapses it: the Workspace, the Project
        # and the current draft all stay exactly as they were. A window that is
        # already hidden is being torn down with its page, so it reports
        # nothing back to the layout.
        event.accept()
        was_visible = self.isVisible()
        self.hide()
        if was_visible:
            self.collapse_requested.emit()

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        panel = self.panel
        if panel is None or watched is not panel.header or not self.isVisible():
            return False
        if event.type() is QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag_offset = (
                    event.globalPosition().toPoint()
                    - self.frameGeometry().topLeft()
                )
                return True
        elif event.type() is QEvent.Type.MouseMove:
            if self._drag_offset is not None:
                self.move(
                    event.globalPosition().toPoint() - self._drag_offset
                )
                return True
        elif event.type() is QEvent.Type.MouseButtonRelease:
            if self._drag_offset is not None:
                self._drag_offset = None
                return True
        return False


class _WorkspaceAssistantLauncher(QToolButton):
    """The one floating assistant entry inside a tab's editing area.

    The entry floats over the current editing area instead of sitting in an
    asset-panel footer, so it can be put anywhere the user wants inside the
    Workspace, including on top of the Timeline. It is a real, small child
    widget of the tab page: no transparent layer is added over the editor,
    therefore every pointer event outside the button keeps reaching the panels,
    the splitters and every drop target.

    The Timeline renderer is an embedded ``QQuickView`` native child window
    (``QWidget.createWindowContainer``), and a plain Qt child widget always
    paints below a native sibling: the entry would be covered by the Timeline
    surface and would lose the pointer to it. The entry is therefore a native
    child window itself, which is what makes ``raise_()`` meaningful against
    the renderer window and gives the press an OS-level mouse capture that
    keeps the moves and the release coming back to the button.

    Qt's own drag distance threshold separates the two gestures. A press that
    never passes the threshold is a normal click that opens or activates the
    assistant; a drag only moves the button and never opens it. While a press
    is held, this widget is the only application-level event filter: that
    bounded capture forwards a release that the platform delivered to another
    surface back into this gesture and never filters anything outside it.

    The button is clamped to the editing area. While the assistant sidebar owns
    the full-height left column, that column is excluded from the allowed area,
    so the entry can never cover the assistant it belongs to. Positions are
    session-only: nothing is persisted and no second schema is added.
    """

    _MARGIN = 8
    _EDGE = 40

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        # Must be set before the widget is shown: ``raise_()`` can only order
        # native windows against the renderer's native window.
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setObjectName("movix-assistant-entry")
        label = self.tr("Open the Movix assistant")
        self.setToolTip(label)
        self.setStatusTip(label)
        self.setAccessibleName(label)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setIcon(workspace_icon(_WorkspaceIcon.ASSISTANT, self.palette()))
        self.setIconSize(QSize(20, 20))
        self.setFixedSize(self._EDGE, self._EDGE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._excluded: QWidget | None = None
        self._restricted: QWidget | None = None
        self._press_global: QPoint | None = None
        self._press_position = QPoint()
        self._dragging = False
        self._capture_installed = False
        # An entry the user never moved stays anchored to the bottom-left of
        # the editing area, so a window resize cannot strand it off screen.
        self._anchored = True
        self._position = QPoint()
        parent.installEventFilter(self)

    @property
    def dragging(self) -> bool:
        """True while this entry owns the pointer for one move gesture."""

        return self._dragging

    @property
    def capturing(self) -> bool:
        """True while the bounded capture of one gesture is installed."""

        return self._capture_installed

    def set_excluded_widget(self, widget: QWidget | None) -> None:
        """Exclude one full-height column from the allowed placement area."""

        self._excluded = widget
        self.sync_position()

    def set_restricted_widget(self, widget: QWidget | None) -> None:
        """Keep placement out of one forbidden editing-region widget."""

        self._restricted = widget
        self.sync_position()

    def allowed_rect(self) -> QRect:
        """Return the editing area this entry may occupy, in parent pixels."""

        host = self.parentWidget()
        if host is None:
            return QRect()
        rect = host.rect().adjusted(
            self._MARGIN,
            self._MARGIN,
            -self._MARGIN,
            -self._MARGIN,
        )
        restricted = self._restricted
        if restricted is not None and restricted.isVisible():
            origin = restricted.mapTo(host, QPoint(0, 0))
        excluded = self._excluded
        if excluded is None or not excluded.isVisible():
            return rect
        origin = excluded.mapTo(host, QPoint(0, 0))
        size = excluded.size()
        # Only a column spanning the whole editing height is trimmed away; any
        # other presentation leaves the whole area available.
        if size.height() < host.height():
            return rect
        left = origin.x() + size.width() + self._MARGIN
        if left >= rect.right():
            return rect
        return QRect(QPoint(left, rect.top()), rect.bottomRight())

    def sync_position(self) -> None:
        """Re-apply the session position inside the current editing area.

        Also re-raises the entry, so a layout pass, a tab switch or a rebuilt
        Timeline surface can never leave another native sibling above it.
        """

        if self._press_global is not None:
            # A held gesture owns the position; a layout pass must not fight it.
            self.raise_()
            return
        area = self.allowed_rect()
        if area.width() < self.width() or area.height() < self.height():
            # A degenerate area must never strand the entry: fall back to the
            # whole tab page so it stays visible and clickable.
            host = self.parentWidget()
            if host is None:
                return
            area = host.rect()
            if area.width() < self.width() or area.height() < self.height():
                return
        if self._anchored:
            self._position = self._default_position(area)
        self.move(self._clamp(self._position, area))
        self.raise_()

    def raise_above_editing(self) -> None:
        """Keep the entry above every editing surface this tab contains."""

        self.sync_position()

    def _default_position(self, area: QRect) -> QPoint:
        return QPoint(area.left(), area.bottom() + 1 - self.height())

    def _clamp(self, position: QPoint, area: QRect) -> QPoint:
        maximum_x = max(area.left(), area.right() + 1 - self.width())
        maximum_y = max(area.top(), area.bottom() + 1 - self.height())
        clamped = QPoint(
            max(area.left(), min(position.x(), maximum_x)),
            max(area.top(), min(position.y(), maximum_y)),
        )
        restricted = self._restricted
        host = self.parentWidget()
        if restricted is None or host is None or not restricted.isVisible():
            return clamped
        origin = restricted.mapTo(host, QPoint(0, 0))
        forbidden = QRect(origin, restricted.size())
        candidate = QRect(clamped, self.size())
        if not candidate.intersects(forbidden):
            return clamped
        # Keep the button in the same column when possible and place it on the
        # Timeline's upper edge. This leaves the full Media column available,
        # including its lower area, while making Timeline a hard boundary.
        above_y = forbidden.top() - self.height()
        if above_y >= area.top():
            return QPoint(clamped.x(), above_y)
        return QPoint(
            max(area.left(), min(clamped.x(), forbidden.left() - self.width())),
            clamped.y(),
        )

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        kind = event.type()
        if watched is self.parentWidget() and kind in {
            QEvent.Type.Resize,
            QEvent.Type.Show,
        }:
            self.sync_position()
            return False
        if not self._capture_installed:
            return False
        if kind in {
            QEvent.Type.ShortcutOverride,
            QEvent.Type.KeyPress,
        } and event.key() == Qt.Key.Key_Escape:
            # Escape belongs to the held gesture wherever the keyboard focus is,
            # and it must not also trigger an unrelated Workspace shortcut.
            event.accept()
            self.cancel_drag()
            return True
        if watched is self:
            # The button's own window keeps handling its gesture normally; the
            # capture only rescues events the platform delivered elsewhere.
            return False
        # Bounded capture: only the gesture this button started is observed.
        if kind is QEvent.Type.MouseMove:
            if self._press_global is None:
                return False
            if not event.buttons() & Qt.MouseButton.LeftButton:
                if event.spontaneous():
                    # The platform reports no held button, so the release was
                    # lost: never keep following a pointer we no longer own.
                    self.cancel_drag()
                return True
            self._drag_to(event.globalPosition().toPoint())
            return True
        if (
            kind is QEvent.Type.MouseButtonRelease
            and event.button() is Qt.MouseButton.LeftButton
        ):
            if self._dragging:
                self._finish_drag()
            else:
                # A release that never became a drag is still this button's
                # click when the pointer ended on it, so the entry behaves the
                # same on every platform capture implementation.
                inside = self.rect().contains(
                    self.mapFromGlobal(event.globalPosition().toPoint())
                )
                self.cancel_drag()
                if inside:
                    self.click()
            return True
        if kind is QEvent.Type.MouseButtonPress:
            # A foreign press means the platform dropped our release; the stale
            # gesture must never keep the entry pressed.
            self.cancel_drag()
            return False
        if kind is QEvent.Type.ApplicationDeactivate:
            self.cancel_drag()
            return False
        return False

    def hideEvent(self, event: object) -> None:
        # A hidden tab or hidden Workspace owns no pointer anymore.
        self.cancel_drag()
        super().hideEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self._press_global is not None:
            self.cancel_drag()
            event.accept()
            return
        super().keyPressEvent(event)

    def cancel_drag(self) -> None:
        """Drop any held gesture without activating the assistant."""

        self._dragging = False
        self._press_global = None
        self.setDown(False)
        self._end_capture()

    def _begin_capture(self) -> None:
        """Install the one application-level filter for this press only."""

        if self._capture_installed:
            return
        application = QApplication.instance()
        if application is None:
            return
        application.installEventFilter(self)
        self._capture_installed = True

    def _end_capture(self) -> None:
        if not self._capture_installed:
            return
        application = QApplication.instance()
        if application is not None:
            application.removeEventFilter(self)
        self._capture_installed = False

    def _drag_to(self, global_position: QPoint) -> None:
        press = self._press_global
        if press is None:
            return
        offset = global_position - press
        if not self._dragging:
            if offset.manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            self._anchored = False
            # Cancel the pending click of the press that started the drag.
            self.setDown(False)
        self.move(
            self._clamp(self._press_position + offset, self.allowed_rect())
        )

    def _finish_drag(self) -> None:
        """A completed drag only stores the new position."""

        self._dragging = False
        self._press_global = None
        self._position = self.pos()
        self._end_capture()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._press_global = event.globalPosition().toPoint()
        self._press_position = self.pos()
        self._dragging = False
        self._begin_capture()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press_global is None:
            super().mouseMoveEvent(event)
            return
        # ``QAbstractButton`` reports the held press through its own down state,
        # which keeps the gesture honest even when a synthetic move does not
        # carry button flags.
        if not (self._dragging or self.isDown()):
            super().mouseMoveEvent(event)
            return
        self._drag_to(event.globalPosition().toPoint())
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if not self._dragging:
            self._press_global = None
            self._end_capture()
            super().mouseReleaseEvent(event)
            return
        # A completed drag only stores the new position and never opens the
        # assistant, so a move can never be mistaken for an activation.
        event.accept()
        self._finish_drag()


class _WorkspaceAssistantHost(QWidget):
    """The left sidebar column plus the one floating window it can host.

    The host owns the single panel instance and moves it between the embedded
    column and the window. Both presentations keep the same widget, so draft
    text, scroll position and control state survive every switch.
    """

    sidebar_requested = Signal()
    window_requested = Signal()
    collapse_requested = Signal()

    def __init__(
        self,
        page: QWidget,
        ai_gateway: AiProviderGateway,
        *,
        speech_backend: AssistantSpeechBackend | None = None,
    ) -> None:
        super().__init__(page)
        self.setObjectName("movix-assistant-sidebar")
        self.setMinimumWidth(0)
        self._panel_in_sidebar = True
        self._presented = _AssistantPresentation.HIDDEN
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.panel = _WorkspaceAssistantPanel(
            ai_gateway, self, speech_backend=speech_backend
        )
        layout.addWidget(self.panel)
        self.floating_window = _WorkspaceAssistantWindow(page)
        self.panel.sidebar_requested.connect(self.sidebar_requested.emit)
        self.panel.window_requested.connect(self.window_requested.emit)
        self.panel.collapse_requested.connect(self.collapse_requested.emit)
        self.floating_window.collapse_requested.connect(
            self.collapse_requested.emit
        )
        self.hide()

    def is_embedded(self) -> bool:
        """True while the sidebar column is the assistant's presentation."""

        return self._presented is _AssistantPresentation.SIDEBAR

    def presented(self) -> _AssistantPresentation:
        return self._presented

    def present_sidebar(self) -> None:
        self._move_panel(embedded=True)
        self._presented = _AssistantPresentation.SIDEBAR
        self.floating_window.hide()
        self.show()

    def present_window(self, anchor: QWidget | None = None) -> None:
        self._move_panel(embedded=False)
        self._presented = _AssistantPresentation.WINDOW
        self.hide()
        self.floating_window.place_near(
            self if anchor is None else anchor
        )
        self.floating_window.show()
        self.floating_window.raise_()

    def hide_assistant(self) -> None:
        # The user closed the one assistant surface of this tab (the header
        # close entry or the floating window's own close). A task that is still
        # running loses the right to continue or to be accepted later; a tab
        # that is only hidden and a panel that only changes presentation keep it.
        self.panel.revoke_task_on_close()
        self._presented = _AssistantPresentation.HIDDEN
        self.floating_window.hide()
        self.hide()

    def shutdown(self) -> None:
        """Retire this tab's assistant conversation with its tab."""

        self.panel.shutdown_ai()
        self.floating_window.hide()

    def hide_for_page(self) -> None:
        """Keep the presentation but remove the floating window from view."""

        if self._presented is _AssistantPresentation.WINDOW:
            self.floating_window.hide()

    def restore_for_page(self) -> None:
        """Show the floating window again for the page that owns it."""

        if self._presented is _AssistantPresentation.WINDOW:
            self.floating_window.show()
            self.floating_window.raise_()

    def _move_panel(self, *, embedded: bool) -> None:
        if embedded == self._panel_in_sidebar:
            return
        if embedded:
            panel = self.floating_window.detach_panel()
            if panel is None:
                return
            layout = self.layout()
            assert layout is not None
            layout.addWidget(panel)
            panel.set_presentation(_AssistantPresentation.SIDEBAR)
        else:
            layout = self.layout()
            assert layout is not None
            layout.removeWidget(self.panel)
            self.floating_window.set_panel(self.panel)
        self._panel_in_sidebar = embedded


__all__ = []
