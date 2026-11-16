"""Private Workspace assistant presentation: entry, window and sidebar host.

The assistant owns one session-local draft, one set of local writing
suggestions, one read scope over the tab's already-imported Assets and one AI
conversation per tab. Suggestions only fill that draft; Send is enabled only
while a provider is configured and no request is running, and a chat message is
never treated as an editing command in this build. The read scope attaches only
metadata of Assets the user authorized for that one request: it never uploads
media, never infers an authorization from Timeline clips or the playhead, and
never writes to the Project.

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

from enum import Enum
from typing import Callable

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPainter, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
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
    AiConversationMessage,
    AiMessageState,
)
from movix.app._ai_provider import (
    AiFailure,
    AiFailureCode,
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
    analysis_error_text,
)
from ._workspace_assistant_ai import (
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
    AiCandidatePlan,
    AiCandidateSnapshot,
    AiCandidateStatus,
    AiCandidateTarget,
    build_candidate_request_context,
    parse_candidate_response,
    resolve_candidate_target,
    review_candidate,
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
    scene_probe_plan_for_analysis,
    validate_sampling_against,
)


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
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-assistant-panel")
        self.setMinimumWidth(0)
        self._presentation = _AssistantPresentation.SIDEBAR
        # One conversation session per tab. It is closed when this tab's
        # assistant is shut down, so a late provider event owns nothing.
        self.ai_session = _AssistantAiSession(ai_gateway, self)
        self.ai_session.event_posted.connect(self._on_ai_event)
        self.ai_session.probe_finished.connect(self._on_probe_finished)
        self.ai_session.samples_posted.connect(self._on_samples_posted)
        self.ai_session.scene_probes_posted.connect(self._on_scene_posted)
        self._ai_shutdown = False
        self._provider_status: AiProviderStatus | None = None
        self._message_rows: list[_AssistantMessageRow] = []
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
        # The frozen request context of the running (or last failed) rough-cut
        # generation. Retry resends exactly this; Regenerate builds a new one.
        self._candidate_context: AiCandidateContext | None = None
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
        self.collapse_button.setText("✕")
        self.collapse_button.setAutoRaise(True)
        self.collapse_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.collapse_button.setFixedSize(26, 26)
        self.collapse_button.clicked.connect(
            self.collapse_requested.emit
        )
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
        content_layout.setContentsMargins(14, 14, 14, 12)
        content_layout.setSpacing(10)
        self.welcome = QLabel(self.tr("Plan the edit in words."), content)
        self.welcome.setObjectName("movix-assistant-welcome")
        self.welcome.setWordWrap(True)
        self.intro = QLabel(
            self.tr(
                "Ask about this cut. Replies come from the provider you "
                "configure in AI settings, and nothing is written to your "
                "Project."
            ),
            content,
        )
        self.intro.setObjectName("movix-assistant-intro")
        self.intro.setWordWrap(True)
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
        content_layout.addWidget(self.intro)
        content_layout.addWidget(self.transcript)
        content_layout.addWidget(self._build_analysis_view(content))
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
        footer_layout.setContentsMargins(12, 10, 12, 10)
        footer_layout.setSpacing(6)
        self.draft = QPlainTextEdit(self.footer)
        self.draft.setObjectName("movix-assistant-draft")
        self.draft.setPlaceholderText(
            self.tr("Describe the edit you want…")
        )
        self.draft.setAccessibleName(self.tr("Assistant draft"))
        self.draft.setFixedHeight(72)
        self.draft.setTabChangesFocus(True)
        # The Asset read scope is the one authorization control of this panel.
        # Choosing a scope and pressing Send authorizes that one request; no
        # per-message confirmation dialog is added, and the choice is
        # session-only state of this tab.
        #
        # The scope row, the current-scope explanation and the retry
        # explanation can exceed a small floating window. They live in one
        # bounded scroll area so the complete authorization text stays
        # reachable while the draft and the action row never move out of reach
        # and the reply body keeps a usable share of the panel.
        self.asset_context_view = QScrollArea(self.footer)
        self.asset_context_view.setObjectName(
            "movix-assistant-asset-context"
        )
        self.asset_context_view.setWidgetResizable(True)
        self.asset_context_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.asset_context_view.setFrameShape(QFrame.Shape.NoFrame)
        self.asset_context_view.setMinimumHeight(132)
        self.asset_context_view.setMaximumHeight(220)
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
        scope_layout = QVBoxLayout(self.asset_scope_row)
        scope_layout.setContentsMargins(0, 0, 0, 0)
        scope_layout.setSpacing(2)
        self.asset_scope_label = QLabel(
            self.tr("Assets to include"), self.asset_scope_row
        )
        self.asset_scope_label.setObjectName(
            "movix-assistant-asset-scope-label"
        )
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
        context_layout.addWidget(self.asset_scope_row)
        context_layout.addWidget(self.asset_summary)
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
        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(6)
        action_row.addWidget(self.status, 1)
        action_row.addWidget(self.cancel_button)
        action_row.addWidget(self.retry_button)
        action_row.addWidget(self.send_button)
        # The explicit rough-cut entry sits on its own row so it never competes
        # with Send for the panel's minimum width.
        # Each explicit entry keeps its own row so neither drives the panel's
        # minimum width next to the Media/Program/Dock minimums.
        analyze_row = QHBoxLayout()
        analyze_row.setContentsMargins(0, 0, 0, 0)
        analyze_row.setSpacing(6)
        analyze_row.addWidget(self.analyze_button)
        analyze_row.addStretch(1)
        generate_row = QHBoxLayout()
        generate_row.setContentsMargins(0, 0, 0, 0)
        generate_row.setSpacing(6)
        generate_row.addWidget(self.generate_button)
        generate_row.addStretch(1)
        footer_layout.addWidget(self.draft)
        footer_layout.addWidget(self.asset_context_view)
        footer_layout.addLayout(analyze_row)
        footer_layout.addLayout(generate_row)
        footer_layout.addLayout(action_row)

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

    def set_presentation(self, presentation: _AssistantPresentation) -> None:
        """Label the mode switch for the presentation the panel is shown in."""

        if presentation is self._presentation:
            return
        self._presentation = presentation
        self._apply_presentation_copy()
        self._apply_frame_rounding()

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

    def shutdown_ai(self) -> None:
        """End this tab's conversation so a late event changes nothing."""

        if self._ai_shutdown:
            return
        self._ai_shutdown = True
        self._analysis_scene_probing = False
        self._analysis_sampling = False
        self._analysis_sampling_is_local = False
        self._analysis_request_is_local = False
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
            self._render_analysis()
            self._sync_conversation()
            return
        try:
            context = build_visual_context(result)
        except AiVisualError as error:
            self._analysis_failure = error
            self._analysis_provider_failure = None
            self._analysis_retryable = True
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
            self.status.setText(conversation_error_text(error))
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
                self._analysis_failure = error
                self._analysis_retryable = True
                self._analysis_provider_failure = None
                self._render_analysis()
                return
            except Exception:  # noqa: BLE001 - never crash the panel
                self._analysis_failure = AiVisualError(
                    AiVisualErrorCode.RESPONSE_UNREADABLE
                )
                self._analysis_retryable = True
                self._render_analysis()
                return
            self._analysis_failure = None
            self._analysis_provider_failure = None
            self._analysis_retryable = False
            self._analysis_plan = None
            self._review_active = False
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
            return
        if event.kind is AiStreamEventKind.REQUEST_FAILED:
            # The provider failed, not the frames: the frozen request (with its
            # encoded frames) is what Retry resends, and the surface must say
            # that instead of reporting a local decoding failure.
            self._analysis_failure = AiVisualError(
                AiVisualErrorCode.PROVIDER_FAILED
            )
            self._analysis_provider_failure = event.failure
            self._analysis_retryable = True
            self._render_analysis()
            return
        # Cancelled: the answer has no acceptance right, so no analysis and no
        # retry surface is created from it.
        self._analysis_failure = None
        self._analysis_provider_failure = None
        self._analysis_retryable = False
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

    def _render_analysis(self) -> None:
        if self._ai_shutdown:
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
            buttons.addWidget(widget)
        buttons.addStretch(1)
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
    ) -> None:
        """Bind this tab's candidate target resolver.

        The resolver is the only authority on tab/Project/Sequence/revision
        identity and on whether a rough cut is allowed at all; the panel never
        mints or guesses any of those facts.
        """

        if not callable(snapshot):
            raise TypeError("snapshot must be a callable")
        self._candidate_source = snapshot
        self._sync_conversation()

    def candidate_status(self) -> AiCandidateStatus:
        return self.ai_session.candidate_status

    def invalidate_candidate(self, code: object) -> None:
        """Mark the current candidate inapplicable and re-render the review."""

        if not isinstance(code, AiCandidateErrorCode):
            raise TypeError("code must be an AiCandidateErrorCode")
        self.ai_session.invalidate_candidate(code)
        self._render_candidate()

    def begin_candidate_apply(self, candidate_id: str) -> object | None:
        """Reserve the one Apply of a candidate, or return the refusal code."""

        return self.ai_session.begin_apply_candidate(candidate_id)

    def mark_candidate_applied(self, candidate_id: str) -> None:
        self._candidate_previewing = False
        self.ai_session.mark_candidate_applied(candidate_id)
        self._render_candidate()

    def mark_candidate_apply_failed(self, code: object) -> None:
        if not isinstance(code, AiCandidateErrorCode):
            raise TypeError("code must be an AiCandidateErrorCode")
        self.ai_session.mark_candidate_apply_failed(code)
        self._render_candidate()

    def refresh_candidate(self, project: object | None = None) -> None:
        """Re-check candidate freshness after a Project change."""

        if self._ai_shutdown:
            return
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
        self.ai_session.refresh_candidate(snapshot)
        self._render_candidate()

    def _generate_candidate(self) -> None:
        """Start one rough-cut generation from the authorized assets."""

        if self._ai_shutdown or not self.ai_session.can_send:
            return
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
        """Parse the finished answer into a candidate or a typed failure."""

        context = self._candidate_context
        if context is None:
            return
        text = getattr(message, "text", "")
        try:
            project = self._candidate_project_for_parse()
            plan = parse_candidate_response(
                text,
                context=context,
                project=project,
                request_id=request_id,
            )
        except AiCandidateError as error:
            self._candidate_failure = error
            self._candidate_retryable = True
            self._render_candidate()
            return
        except Exception:  # noqa: BLE001 - never crash the panel
            self._candidate_failure = AiCandidateError(
                AiCandidateErrorCode.RESPONSE_UNREADABLE
            )
            self._candidate_retryable = True
            self._render_candidate()
            return
        self._candidate_failure = None
        self._candidate_retryable = False
        self.ai_session.present_candidate(plan)
        self.refresh_candidate()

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
        self._render_candidate()

    def _regenerate_candidate(self) -> None:
        """Start a new request from the current Project and authorization."""

        self._emit_preview(None)
        text = self.draft.toPlainText().strip()
        if not text:
            text = self._candidate_request_text
        if not text:
            self.status.setText(
                self.tr("Describe the rough cut you want first.")
            )
            return
        self.draft.setPlainText(text)
        self._generate_candidate()

    def _retry_candidate_generation(self) -> None:
        """Resend the frozen request; never reads the current Project."""

        context = self._candidate_context
        if context is None or not self._candidate_retryable:
            return
        if not self.ai_session.can_send:
            return
        target, _refusal = self._resolve_candidate_target()
        if target is None or target.binding != context.binding:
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

    def set_candidate_preview_state(self, active: bool) -> None:
        self._candidate_previewing = active
        self.candidate_preview_button.setText(
            self.tr("Exit preview") if active else self.tr("Preview")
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
                self.tr("Rough cut not generated")
            )
            self.candidate_summary.setText("")
            self.candidate_state.setText(
                candidate_error_text(
                    failure
                    or AiCandidateError(AiCandidateErrorCode.STALE)
                )
            )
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
        self.candidate_title.setText(
            self.tr("Candidate rough cut (applied)")
            if status.applied
            else self.tr("Candidate rough cut (not applied)")
        )
        self.candidate_summary.setText(self._candidate_summary_text(plan))
        self.candidate_state.setText(self._candidate_state_text(status))
        self.candidate_retry_button.setVisible(False)
        self.candidate_regenerate_button.setVisible(True)
        self.candidate_regenerate_button.setEnabled(self.ai_session.can_send)
        reviewable = not status.applied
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
        self.asset_context_view.setVisible(True)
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
            self._render_asset_context(scope, None, None)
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
            self._render_asset_context(scope, None, error)
            return
        self._render_asset_context(scope, snapshot, None)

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
    ) -> None:
        self.asset_summary.setText(
            self._asset_context_summary(scope, snapshot, error)
        )
        self.asset_summary.setVisible(True)

    def _asset_context_summary(
        self,
        scope: AiAssetContextScope,
        snapshot: AiAssetContextSnapshot | None,
        error: AiAssetContextError | None,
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
                    "No assets are attached. Only your message is sent."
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
        if current_has_assets or retry_context is not None:
            lines.append(
                self.tr(
                    "No media files, thumbnails, audio or video are uploaded."
                )
            )
            lines.append(
                self.tr(
                    "That applies to Send. Analyzing frames is a separate, "
                    "explicitly confirmed request that uploads "
                    "low-resolution stills."
                )
            )
        return "\n".join(lines)

    def _retry_context_summary(
        self,
        retry_context: (
            AiAssetContextSnapshot
            | AiCandidateContext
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
        try:
            self.ai_session.send(text, asset_context=asset_context)
        except AiConversationError as error:
            self.status.setText(conversation_error_text(error))
            return
        self.draft.clear()
        self._last_event = None
        # A new Send consumes any pending retry state: its explanation must not
        # describe the request that is now running.
        self.refresh_asset_context(project)
        self._sync_conversation()

    def _cancel_request(self) -> None:
        if not self._ai_shutdown:
            self.ai_session.cancel()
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
        self.cancel_button.setVisible(self.ai_session.can_cancel)
        self.retry_button.setVisible(self._chat_retry_available())
        status = self._provider_status
        ready = False if status is None else status.ready
        self.send_button.setEnabled(ready and self.ai_session.can_send)
        self.generate_button.setEnabled(
            ready
            and self.ai_session.can_send
            and self._candidate_source is not None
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
        )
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
            row = _AssistantMessageRow(message, self.transcript)
            layout.addWidget(row)
            self._message_rows.append(row)

    def _chat_retry_available(self) -> bool:
        """Whether the footer Retry belongs to a chat/metadata/plan request.

        A failed frame-analysis request also leaves a retryable conversation
        state, but its images may only be re-sent from the analysis surface,
        where the frozen frames and the upload disclosure are visible.
        """

        if self._ai_shutdown or not self.ai_session.can_retry:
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
            self.status.setText(
                self.tr("Ready to talk about this cut.")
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
    ) -> None:
        super().__init__(page)
        self.setObjectName("movix-assistant-sidebar")
        self.setMinimumWidth(0)
        self._panel_in_sidebar = True
        self._presented = _AssistantPresentation.HIDDEN
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.panel = _WorkspaceAssistantPanel(ai_gateway, self)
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
