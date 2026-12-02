"""Private Assistant edit-mode task: step order, frozen inputs and phases.

Owner: ``movix.app``. This module owns exactly one thing: the ordering of the
steps of one explicit edit request started from the Assistant's Edit mode, the
inputs that request frozen, and the phase a user can see. It is deliberately
narrow:

- it never sends a provider request (that is ``AiConversationOwner``),
- it never decodes, encodes or uploads a frame (that is
  ``AiVisualAnalysisOwner`` plus the media owner),
- it never mints a candidate, evaluates a Project or writes history (that is
  ``AiCandidateOwner`` and the one editing transaction),
- it holds no widget, no thread and no timer.

The panel drives the steps: it asks :meth:`AiEditTaskOwner.confirm` what to do
first and reports each terminal result back with the task identity it started.
A result that belongs to a replaced, cancelled or closed task changes nothing,
so a late answer can never advance a newer task.

One confirmation authorizes the whole loop the review disclosed, including the
write: after the validated candidate is presented the panel applies it through
the one editing transaction (``APPLYING``) instead of asking the user to press
Apply again. This module still performs no write; it only owns which step may
run next, so a candidate can never be committed without the confirmed task
that produced it. A task whose target Sequence already carries content uses
the incremental closed format; an empty one uses the sequential rough cut.

Two authorizations are kept apart here exactly as the Product requires them:

- choosing assets and entering Edit mode authorizes a text/metadata request
  only, and
- attaching ``visual_plan`` is the *separate* image authorization the user
  confirmed in the review. When it is absent the task is metadata-only and the
  review must say so; this module never downgrades one into the other, and
  there is no third "try the analysis quietly" step.

The *sending target* is frozen too: ``AiEditTask.service`` is the validated
non-secret service selection (provider kind, endpoint, text model and image
model) the user confirmed. Changing it is changing the destination of the
authorized data, so the panel re-checks it at the confirmation, before each
step that really sends and before a retry; a mismatch ends the task as
``TARGET_CHANGED`` instead of sending the confirmed data somewhere new. This
module never stores, copies or compares an API key: the secret stays with the
credential owner.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
import threading

from movix.core import Time

from ._ai_asset_context import AiAssetContextScope
from ._ai_candidate_plan import (
    AiCandidateIdentity,
    AiCandidateKind,
    AiCandidateTarget,
    AiEvidenceSupplement,
    binding_matches_target,
)
from ._ai_evidence_followup import AiCandidateRevision
from ._ai_incremental_candidate import AiIncrementalTarget
from ._ai_longform import AiLongformPlan
from ._ai_provider import AiProviderConfig
from ._ai_visual_analysis import AiVisualSamplingPlan, format_exact_seconds
from ._ai_voiceover import (
    AiSpeechEvidence,
    AiTranscriptSelection,
    AiVoiceoverAsset,
)

__all__ = ()

#: Prefix of every minted task identity. Identities are minted here so the
#: provider never influences which task a later result belongs to.
_TASK_ID_PREFIX = "ai-edit-task"


class AiAssistantMode(str, Enum):
    """Which routing the Assistant's input currently uses.

    ``CHAT`` is read-only, ``EDIT`` starts one reviewed edit task and
    ``COMMAND`` turns one message into one strict, locally validated Chat edit
    command that is written through the one editing transaction. The mode is the
    only routing: no keyword in the text upgrades or downgrades it, and switching
    modes never widens an authorization by itself.
    """

    CHAT = "chat"
    EDIT = "edit"
    COMMAND = "command"


class AiEditAudioPolicy(str, Enum):
    """The audio requirement the user confirmed for the whole task."""

    ORIGINAL = "original"
    SILENT = "silent"
    ASSISTANT = "assistant"


class AiEditTaskPhase(str, Enum):
    """The one phase a user can see, always backed by a real step."""

    IDLE = "idle"
    REVIEW = "review"
    TRANSCRIBING = "transcribing"
    ANALYZING = "analyzing"
    SCANNING = "scanning"
    INSPECTING = "inspecting"
    #: A bounded read-only evidence follow-up round the confirmed task asked
    #: for: its category/range/necessity are shown before anything is read.
    EVIDENCE = "evidence"
    GENERATING = "generating"
    #: A voice-over candidate is presented in the isolated preview and waits for
    #: the user's explicit Apply. It is still this task's candidate, so it is a
    #: phase of the task, not a second review surface.
    PREVIEW = "preview"
    APPLYING = "applying"
    APPLIED = "applied"
    BUDGET_EXHAUSTED = "budget_exhausted"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    TARGET_CHANGED = "target_changed"


class AiEditFailureStage(str, Enum):
    """Which step of the task failed, so Retry can repeat only that step."""

    SPEECH = "speech"
    FRAMES = "frames"
    COARSE = "coarse"
    DETAIL = "detail"
    EVIDENCE = "evidence"
    GENERATION = "generation"
    APPLY = "apply"


class AiEditTaskStep(str, Enum):
    """The one step the panel must drive next."""

    NONE = "none"
    TRANSCRIBE = "transcribe"
    ANALYZE = "analyze"
    SCAN = "scan"
    INSPECT = "inspect"
    EVIDENCE = "evidence"
    GENERATE = "generate"
    APPLY = "apply"


class AiEditTaskErrorCode(str, Enum):
    """Typed refusals of this owner; the panel renders them, it never digs."""

    CLOSED = "ai_edit_task_closed"
    BUSY = "ai_edit_task_busy"
    PHASE = "ai_edit_task_phase"
    EMPTY_REQUEST = "ai_edit_task_empty_request"
    ILLEGAL_DURATION = "ai_edit_task_illegal_duration"
    AUTHORIZATION_MISMATCH = "ai_edit_task_authorization_mismatch"
    SERVICE_TARGET_CHANGED = "ai_edit_task_service_target_changed"
    REVISION_LIMIT = "ai_candidate_revision_limit"


class AiEditTaskError(Exception):
    """One typed refusal of the edit-task owner."""

    def __init__(
        self,
        code: AiEditTaskErrorCode,
        *,
        details: str = "",
    ) -> None:
        if not isinstance(code, AiEditTaskErrorCode):
            raise TypeError("code must be an AiEditTaskErrorCode")
        self.code = code
        self.details = details
        super().__init__(code.value if not details else f"{code.value}: {details}")


@dataclass(frozen=True, slots=True)
class AiEditServiceTarget:
    """The non-secret service destination one confirmed task may send to.

    It freezes exactly the values that decide *where* the authorized text and
    pictures go: the provider kind, the validated endpoint, the text model and
    the image model. It never holds an API key or any other secret, so it can be
    compared and displayed without touching the credential owner.
    """

    provider: str
    endpoint: str
    model: str
    vision_model: str

    def __post_init__(self) -> None:
        for name in ("provider", "endpoint", "model"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.vision_model, str):
            raise TypeError("vision_model must be a string")


def service_target_from_config(
    config: AiProviderConfig,
) -> AiEditServiceTarget:
    """Freeze the validated service target of one provider configuration.

    The configuration is normalized exactly like the saved one (trimmed model
    names, endpoint without a trailing slash), so a merely cosmetic difference
    is not reported as a change of destination. A configuration that no longer
    validates raises ``AiProviderConfigError``: the caller treats that as a
    changed target, never as "keep using the old one".
    """

    if not isinstance(config, AiProviderConfig):
        raise TypeError("config must be an AiProviderConfig")
    validated = config.validated()
    return AiEditServiceTarget(
        provider=validated.provider.value,
        endpoint=validated.endpoint,
        model=validated.model,
        vision_model=validated.vision_model,
    )


@dataclass(frozen=True, slots=True)
class AiEditTaskRequirements:
    """What the user confirmed about duration and audio.

    Both values are reviewable before the task starts and are sent as explicit
    requirements in the request text, so the model never has to guess a user
    decision. ``target_seconds = None`` means "let the assistant decide from
    the authorized material", which the review states in words rather than
    silently defaulting to a number.
    """

    target_seconds: Time | None = None
    audio: AiEditAudioPolicy = AiEditAudioPolicy.ORIGINAL
    transcript: AiTranscriptSelection | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.audio, AiEditAudioPolicy):
            raise TypeError("audio must be an AiEditAudioPolicy")
        if self.transcript is not None and not isinstance(
            self.transcript, AiTranscriptSelection
        ):
            raise TypeError(
                "transcript must be an AiTranscriptSelection or None"
            )
        if self.target_seconds is None:
            return
        if not isinstance(self.target_seconds, Time):
            raise TypeError("target_seconds must be a Time or None")
        if self.target_seconds <= Time.zero():
            raise AiEditTaskError(AiEditTaskErrorCode.ILLEGAL_DURATION)


@dataclass(frozen=True, slots=True)
class AiEditFailure:
    """The typed end of the failed step, and whether Retry may repeat it."""

    stage: AiEditFailureStage
    code: str
    retryable: bool

    def __post_init__(self) -> None:
        if not isinstance(self.stage, AiEditFailureStage):
            raise TypeError("stage must be an AiEditFailureStage")
        if not isinstance(self.code, str) or not self.code:
            raise TypeError("code must be a non-empty string")
        if not isinstance(self.retryable, bool):
            raise TypeError("retryable must be a bool")


@dataclass(frozen=True, slots=True)
class AiEditTask:
    """One frozen edit request: identity, authorization and exact inputs.

    ``target`` holds the tab identity, the authorized Asset set and the Project
    value the request was frozen against, so the generation step never rereads
    the current selection. Changing the selection mid-task therefore cannot
    widen or narrow what the provider is asked about.

    ``kind`` is the closed candidate format this task is authorized to produce
    and, in the same confirmed step, to apply. It is decided locally from the
    target Sequence: an empty Sequence gets the sequential rough cut, a
    Sequence that already carries content gets the incremental edit. A task
    never switches format after it was reviewed, so the review, the sent
    request, the parsed candidate and the committed batch always describe the
    same closed format.
    """

    task_id: str
    kind: AiCandidateKind
    target: AiCandidateTarget | AiIncrementalTarget
    scope: AiAssetContextScope
    selected_asset_ids: tuple[str, ...]
    request_text: str
    message: str
    requirements: AiEditTaskRequirements
    service: AiEditServiceTarget
    visual_plan: AiVisualSamplingPlan | None
    longform_plan: AiLongformPlan | None = None
    voiceover: AiVoiceoverAsset | None = None
    speech: AiSpeechEvidence | None = None
    #: A voice-over cut stops at a previewed candidate and waits for the user's
    #: explicit Apply (Product §12.14). Every other task keeps the confirmed
    #: generate-and-apply loop of ``AIE-REQ-237``/``238``.
    preview_before_apply: bool = False
    #: The frozen bounded follow-up evidence of the *next* generation request. It
    #: is minted by ``AiEvidenceFollowupOwner`` from already-validated text, so
    #: this task never holds a provider-owned value, path or tool.
    evidence: AiEvidenceSupplement | None = None
    #: The frozen revision request when the running generation is a revision of
    #: the candidate the user was looking at.
    revision: AiCandidateRevision | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.task_id, str) or not self.task_id:
            raise TypeError("task_id must be a non-empty string")
        if not isinstance(self.kind, AiCandidateKind):
            raise TypeError("kind must be an AiCandidateKind")
        expected = (
            AiCandidateTarget
            if self.kind is AiCandidateKind.ROUGH_CUT
            else AiIncrementalTarget
        )
        if not isinstance(self.target, expected):
            raise TypeError("target must match the frozen candidate kind")
        if not isinstance(self.scope, AiAssetContextScope):
            raise TypeError("scope must be an AiAssetContextScope")
        if self.scope is AiAssetContextScope.NONE:
            raise ValueError("an edit task always authorizes a scope")
        if not isinstance(self.selected_asset_ids, tuple):
            raise TypeError("selected_asset_ids must be a tuple")
        if not isinstance(self.request_text, str) or not self.request_text.strip():
            raise TypeError("request_text must be non-empty")
        if not isinstance(self.message, str) or not self.message.strip():
            raise TypeError("message must be non-empty")
        if not isinstance(self.requirements, AiEditTaskRequirements):
            raise TypeError("requirements must be an AiEditTaskRequirements")
        if not isinstance(self.service, AiEditServiceTarget):
            raise TypeError("service must be an AiEditServiceTarget")
        if self.longform_plan is not None:
            if not isinstance(self.longform_plan, AiLongformPlan):
                raise TypeError("longform_plan must be an AiLongformPlan")
            if self.visual_plan is not None:
                raise ValueError("a task has one authorized frame strategy")
            if self.longform_plan.identity != self.identity:
                raise ValueError("the long-form plan belongs to another revision")
            if self.longform_plan.request_text != self.message:
                raise ValueError("the long-form plan carries another user goal")
            if self.longform_plan.vision_model != self.service.vision_model:
                raise ValueError("the plan must use the frozen service target")
            if self.longform_plan.endpoint != self.service.endpoint:
                raise ValueError("the plan must use the frozen service target")
            if self.longform_plan.authorized_asset_ids != (
                self.authorized_asset_ids
            ):
                raise ValueError("the plan must cover exactly the authorized assets")
        if self.requirements.transcript is not None and self.voiceover is None:
            raise ValueError(
                "a voice-over task always resolves the take it will read"
            )
        if self.voiceover is not None:
            if not isinstance(self.voiceover, AiVoiceoverAsset):
                raise TypeError("voiceover must be an AiVoiceoverAsset")
            if self.kind is not AiCandidateKind.ROUGH_CUT:
                raise ValueError(
                    "a voice-over fine cut always builds a sequential candidate"
                )
            if self.voiceover.asset_id not in self.authorized_asset_ids:
                raise ValueError("the take is not an authorized Asset")
            if self.visual_plan is not None or self.longform_plan is not None:
                raise ValueError("a task has one evidence strategy")
        if not isinstance(self.preview_before_apply, bool):
            raise TypeError("preview_before_apply must be a bool")
        if self.evidence is not None and not isinstance(
            self.evidence, AiEvidenceSupplement
        ):
            raise TypeError("evidence must be an AiEvidenceSupplement or None")
        if self.revision is not None and not isinstance(
            self.revision, AiCandidateRevision
        ):
            raise TypeError("revision must be an AiCandidateRevision or None")
        if self.evidence is not None and self.revision is not None:
            raise ValueError("one request carries follow-up evidence or a revision")
        if self.revision is not None and not self.preview_before_apply:
            raise ValueError("only a previewed candidate may be revised")
        if self.preview_before_apply and self.voiceover is None:
            raise ValueError(
                "only a voice-over task previews its candidate before writing"
            )
        if self.speech is not None:
            if not isinstance(self.speech, AiSpeechEvidence):
                raise TypeError("speech must be an AiSpeechEvidence")
            if self.voiceover is None:
                raise ValueError("speech evidence belongs to a voice-over task")
            if (
                self.speech.asset.asset_id != self.voiceover.asset_id
                or self.speech.asset.audio_stream_id
                != self.voiceover.audio_stream_id
                or self.speech.asset.video_stream_id
                != self.voiceover.video_stream_id
            ):
                raise ValueError(
                    "the speech evidence describes another take than the one "
                    "this task resolved"
                )
        if self.visual_plan is not None:
            if not isinstance(self.visual_plan, AiVisualSamplingPlan):
                raise TypeError("visual_plan must be an AiVisualSamplingPlan")
            if self.visual_plan.identity != self.identity:
                raise ValueError("the plan belongs to another tab or revision")
            if self.visual_plan.is_local:
                raise ValueError("an edit task authorizes a whole-asset plan")
            if self.visual_plan.authorized_asset_ids != (
                self.authorized_asset_ids
            ):
                raise ValueError(
                    "the plan must describe exactly the authorized assets"
                )
            if (
                self.visual_plan.endpoint != self.service.endpoint
                or self.visual_plan.vision_model != self.service.vision_model
            ):
                raise ValueError(
                    "the analysis plan must use the frozen service target"
                )

    @property
    def identity(self) -> AiCandidateIdentity:
        return self.target.binding.identity

    @property
    def authorized_asset_ids(self) -> tuple[str, ...]:
        return self.target.binding.authorized_asset_ids

    @property
    def analyze_frames(self) -> bool:
        return self.visual_plan is not None or self.longform_plan is not None

    @property
    def vision_model(self) -> str:
        if self.longform_plan is not None:
            return self.longform_plan.vision_model
        return "" if self.visual_plan is None else self.visual_plan.vision_model

    @property
    def endpoint(self) -> str:
        if self.longform_plan is not None:
            return self.longform_plan.endpoint
        return "" if self.visual_plan is None else self.visual_plan.endpoint


def plan_matches_authorization(
    target: AiCandidateTarget | AiIncrementalTarget,
    plan: AiVisualSamplingPlan | None,
) -> bool:
    """Whether this analysis plan may be attached to this edit task target.

    A plan only samples Assets with exactly one confirmed, bound video Stream
    and a persisted media baseline; any other authorized Asset is listed in
    ``excluded``. A generation request must carry an analysis of *all* the
    Assets it authorizes, so a plan that covers fewer Assets cannot be attached
    and the review has to say that plainly instead of dropping it silently.
    """

    if plan is None:
        return False
    if not isinstance(target, (AiCandidateTarget, AiIncrementalTarget)):
        raise TypeError("target must be an edit-task target")
    if not isinstance(plan, AiVisualSamplingPlan):
        raise TypeError("plan must be an AiVisualSamplingPlan or None")
    return (
        plan.identity == target.binding.identity
        and not plan.is_local
        and plan.authorized_asset_ids == target.binding.authorized_asset_ids
        and tuple(plan.excluded) == ()
    )


def compose_edit_request_text(
    text: str,
    requirements: AiEditTaskRequirements,
) -> str:
    """The exact user turn of the generation request.

    The user's own words come first and are never rewritten. The confirmed
    requirements follow as explicit constraint lines, so a review that says
    "keep the original audio" and a request that asks for it are the same
    fact; the model is never asked to infer either one.
    """

    if not isinstance(requirements, AiEditTaskRequirements):
        raise TypeError("requirements must be an AiEditTaskRequirements")
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    body = text.strip()
    if not body:
        raise AiEditTaskError(AiEditTaskErrorCode.EMPTY_REQUEST)
    lines = [
        body,
        "",
        "Requirements confirmed by the user in Movix:",
    ]
    if requirements.target_seconds is not None:
        lines.append(
            "- Target total duration: about "
            f"{format_exact_seconds(requirements.target_seconds)} s. If the "
            "authorized material cannot reach it, say so in assumptions "
            "instead of padding, repeating source ranges or inventing media."
        )
    if requirements.audio is AiEditAudioPolicy.ORIGINAL:
        lines.append(
            "- Audio: keep each clip's own original audio streams."
        )
    elif requirements.audio is AiEditAudioPolicy.SILENT:
        lines.append(
            "- Audio: make every segment silent and add no audio at all."
        )
    else:
        lines.append(
            "- Audio: choose the audio handling per segment and state that "
            "choice in each note."
        )
    if requirements.transcript is not None:
        lines.append(
            "- This is a fine cut of one spoken take. The request carries a "
            "timed transcript and the speech/pause spans Movix measured "
            "locally. Keep the conclusion and the arguments it needs in "
            "spoken order, drop whole sentences instead of trimming words, "
            "and put every in/out point inside a listed pause."
        )
    return "\n".join(lines)


class AiEditTaskOwner:
    """The one edit-task session of a Workspace tab (session-only)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._mode = AiAssistantMode.CHAT
        self._phase = AiEditTaskPhase.IDLE
        self._task: AiEditTask | None = None
        self._failure: AiEditFailure | None = None
        self._closed = False
        self._counter = 0

    # -- projection ---------------------------------------------------------

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def mode(self) -> AiAssistantMode:
        with self._lock:
            return self._mode

    @property
    def phase(self) -> AiEditTaskPhase:
        with self._lock:
            return self._phase

    @property
    def task(self) -> AiEditTask | None:
        with self._lock:
            return self._task

    @property
    def failure(self) -> AiEditFailure | None:
        with self._lock:
            return self._failure

    @property
    def in_flight(self) -> bool:
        """Whether this task still occupies the panel and its acceptance right.

        That is a running step (the transcript, frames, scan, an evidence
        follow-up round, generation or the one Apply) or a presented voice-over
        candidate waiting for the user's explicit Apply. While it holds, no new
        request and no mode change may replace it, and a late result of it still
        belongs to it.
        """

        with self._lock:
            return self._phase in {
                AiEditTaskPhase.TRANSCRIBING,
                AiEditTaskPhase.ANALYZING,
                AiEditTaskPhase.SCANNING,
                AiEditTaskPhase.INSPECTING,
                AiEditTaskPhase.EVIDENCE,
                AiEditTaskPhase.GENERATING,
                AiEditTaskPhase.PREVIEW,
                AiEditTaskPhase.APPLYING,
            }

    @property
    def review_open(self) -> bool:
        with self._lock:
            return self._phase is AiEditTaskPhase.REVIEW

    @property
    def retry_available(self) -> bool:
        with self._lock:
            return (
                self._phase is AiEditTaskPhase.FAILED
                and self._failure is not None
                and self._failure.retryable
            )

    # -- intents ------------------------------------------------------------

    def set_mode(self, mode: AiAssistantMode) -> AiAssistantMode:
        """Switch the input routing; a running task keeps its step.

        The mode is presentation/routing only: it never starts, stops, widens
        or authorizes anything by itself. A mode change while a step is in
        flight is ignored so a running task cannot lose its visible surface.
        """

        if not isinstance(mode, AiAssistantMode):
            raise TypeError("mode must be an AiAssistantMode")
        with self._lock:
            if self._closed:
                raise AiEditTaskError(AiEditTaskErrorCode.CLOSED)
            if self._in_flight_locked():
                return self._mode
            self._mode = mode
            return self._mode

    def begin(
        self,
        *,
        kind: AiCandidateKind,
        target: AiCandidateTarget | AiIncrementalTarget,
        scope: AiAssetContextScope,
        selected_asset_ids: tuple[str, ...],
        request_text: str,
        requirements: AiEditTaskRequirements,
        service: AiEditServiceTarget,
        visual_plan: AiVisualSamplingPlan | None,
        longform_plan: AiLongformPlan | None = None,
        voiceover: AiVoiceoverAsset | None = None,
    ) -> AiEditTask:
        """Freeze one reviewed task; nothing is requested here.

        The analysis plan is the second authorization: passing it declares
        that the user confirmed the image review, and leaving it out declares
        a metadata-only task. The two are never inferred from each other.
        ``service`` is the destination the same review showed; it is frozen here
        so a later settings change cannot redirect the confirmed data.
        ``kind`` is the closed format the review named, so the request, the
        candidate and the committed batch stay the same format.
        """

        if not isinstance(kind, AiCandidateKind):
            raise TypeError("kind must be an AiCandidateKind")
        if not isinstance(target, (AiCandidateTarget, AiIncrementalTarget)):
            raise TypeError("target must be an edit-task target")
        if not isinstance(requirements, AiEditTaskRequirements):
            raise TypeError("requirements must be an AiEditTaskRequirements")
        if not isinstance(service, AiEditServiceTarget):
            raise TypeError("service must be an AiEditServiceTarget")
        if voiceover is not None and not isinstance(
            voiceover, AiVoiceoverAsset
        ):
            raise TypeError("voiceover must be an AiVoiceoverAsset or None")
        with self._lock:
            if self._closed:
                raise AiEditTaskError(AiEditTaskErrorCode.CLOSED)
            if self._in_flight_locked():
                raise AiEditTaskError(AiEditTaskErrorCode.BUSY)
            self._counter += 1
            task = AiEditTask(
                task_id=f"{_TASK_ID_PREFIX}-{self._counter}",
                kind=kind,
                target=target,
                scope=scope,
                selected_asset_ids=tuple(selected_asset_ids),
                request_text=request_text.strip(),
                message=compose_edit_request_text(request_text, requirements),
                requirements=requirements,
                service=service,
                visual_plan=visual_plan,
                longform_plan=longform_plan,
                voiceover=voiceover,
                preview_before_apply=voiceover is not None,
            )
            self._task = task
            self._failure = None
            self._phase = AiEditTaskPhase.REVIEW
            return task

    def update_review(
        self,
        *,
        requirements: AiEditTaskRequirements,
        visual_plan: AiVisualSamplingPlan | None,
        longform_plan: AiLongformPlan | None = None,
        voiceover: AiVoiceoverAsset | None = None,
    ) -> AiEditTask:
        """Replace the review's own values before the user confirms them."""

        if not isinstance(requirements, AiEditTaskRequirements):
            raise TypeError("requirements must be an AiEditTaskRequirements")
        if voiceover is not None and not isinstance(
            voiceover, AiVoiceoverAsset
        ):
            raise TypeError("voiceover must be an AiVoiceoverAsset or None")
        with self._lock:
            if self._closed:
                raise AiEditTaskError(AiEditTaskErrorCode.CLOSED)
            self._require_review_or_failed_speech()
            task = self._task
            assert task is not None
            if visual_plan is not None and (
                visual_plan.endpoint != task.service.endpoint
                or visual_plan.vision_model != task.service.vision_model
            ):
                # A review may only attach the analysis of the service it was
                # frozen for; the destination is not decided here.
                raise AiEditTaskError(
                    AiEditTaskErrorCode.SERVICE_TARGET_CHANGED
                )
            self._task = replace(
                task,
                message=compose_edit_request_text(
                    task.request_text, requirements
                ),
                requirements=requirements,
                visual_plan=visual_plan,
                longform_plan=longform_plan,
                voiceover=voiceover,
                speech=None,
                # Choosing (or clearing) the transcript in the review decides
                # the evidence strategy of this task, and with it whether the
                # cut waits for the user's own Apply.
                preview_before_apply=voiceover is not None,
            )
            # A failed local evidence step is the one failure a review may
            # correct: nothing was read or sent, so choosing another transcript
            # source (or fixing the file) returns to the same review instead of
            # forcing a new task. Every other failure keeps its own recovery.
            self._phase = AiEditTaskPhase.REVIEW
            self._failure = None
            return self._task

    def _require_review_or_failed_speech(self) -> None:
        """Allow editing the review, or correcting a failed evidence step."""

        if self._phase is AiEditTaskPhase.REVIEW:
            return
        failure = self._failure
        if (
            self._phase is AiEditTaskPhase.FAILED
            and failure is not None
            and failure.stage is AiEditFailureStage.SPEECH
        ):
            return
        raise AiEditTaskError(AiEditTaskErrorCode.PHASE)

    def confirm(self, task_id: str) -> AiEditTaskStep:
        """Close the review and name the first step to run."""

        with self._lock:
            task = self._require_task(task_id)
            self._require_phase(AiEditTaskPhase.REVIEW)
            if task.voiceover is not None:
                # Local evidence first: it is measured from the take's own audio
                # and reads one user-chosen file, so no step before it can send
                # anything the review did not describe.
                self._phase = AiEditTaskPhase.TRANSCRIBING
                return AiEditTaskStep.TRANSCRIBE
            if task.longform_plan is not None:
                self._phase = AiEditTaskPhase.SCANNING
                return AiEditTaskStep.SCAN
            if task.visual_plan is None:
                self._phase = AiEditTaskPhase.GENERATING
                return AiEditTaskStep.GENERATE
            self._phase = AiEditTaskPhase.ANALYZING
            return AiEditTaskStep.ANALYZE

    def speech_succeeded(
        self,
        task_id: str,
        evidence: AiSpeechEvidence,
    ) -> AiEditTaskStep:
        """The local voice-over evidence is ready: continue with the candidate.

        The evidence is frozen into the task here, so the generation request,
        the answered candidate and the review all describe the same measured
        take. Evidence of another take changes nothing.
        """

        if not isinstance(evidence, AiSpeechEvidence):
            raise TypeError("evidence must be an AiSpeechEvidence")
        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.TRANSCRIBING:
                return AiEditTaskStep.NONE
            if task.voiceover is None:
                return AiEditTaskStep.NONE
            if (
                evidence.asset.asset_id != task.voiceover.asset_id
                or evidence.asset.video_stream_id
                != task.voiceover.video_stream_id
                or evidence.asset.audio_stream_id
                != task.voiceover.audio_stream_id
            ):
                return AiEditTaskStep.NONE
            self._task = replace(task, speech=evidence)
            self._phase = AiEditTaskPhase.GENERATING
            return AiEditTaskStep.GENERATE

    def speech_failed(
        self,
        task_id: str,
        code: str,
        *,
        retryable: bool = True,
    ) -> bool:
        """End the evidence step: no candidate may be generated after this."""

        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.TRANSCRIBING:
                return False
            if task.voiceover is None:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.SPEECH,
                code=code,
                retryable=retryable,
            )
            return True

    def frames_succeeded(self, task_id: str) -> AiEditTaskStep:
        """The authorized frames were analyzed: continue with the candidate.

        The analysis itself stays with ``AiVisualAnalysisOwner``; this owner
        only advances the step, so a generation that fails later never
        discards the analysis the user already paid for.
        """

        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.ANALYZING:
                return AiEditTaskStep.NONE
            if task.visual_plan is None:  # pragma: no cover - guarded above
                return AiEditTaskStep.NONE
            self._phase = AiEditTaskPhase.GENERATING
            return AiEditTaskStep.GENERATE

    def frames_failed(
        self,
        task_id: str,
        code: str,
        *,
        retryable: bool,
    ) -> bool:
        """End the frames step: no candidate may be generated after this."""

        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.ANALYZING:
                return False
            if task.visual_plan is None:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.FRAMES,
                code=code,
                retryable=retryable,
            )
            return True

    def scan_succeeded(self, task_id: str, *, needs_inspection: bool) -> AiEditTaskStep:
        """One coarse batch succeeded: continue to closer looks or generation."""

        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.SCANNING:
                return AiEditTaskStep.NONE
            if task.longform_plan is None:
                return AiEditTaskStep.NONE
            if needs_inspection:
                self._phase = AiEditTaskPhase.INSPECTING
                return AiEditTaskStep.INSPECT
            self._phase = AiEditTaskPhase.GENERATING
            return AiEditTaskStep.GENERATE

    def inspection_succeeded(self, task_id: str) -> AiEditTaskStep:
        """A bounded closer look succeeded: continue to generation."""

        with self._lock:
            self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.INSPECTING:
                return AiEditTaskStep.NONE
            self._phase = AiEditTaskPhase.GENERATING
            return AiEditTaskStep.GENERATE

    def scan_failed(
        self,
        task_id: str,
        code: str,
        *,
        retryable: bool,
    ) -> bool:
        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.SCANNING:
                return False
            if task.longform_plan is None:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.COARSE,
                code=code,
                retryable=retryable,
            )
            return True

    def inspection_failed(
        self,
        task_id: str,
        code: str,
        *,
        retryable: bool,
    ) -> bool:
        with self._lock:
            self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.INSPECTING:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.DETAIL,
                code=code,
                retryable=retryable,
            )
            return True

    def budget_exhausted(self, task_id: str, code: str) -> bool:
        """The confirmed, measurable budget ended this task honestly."""

        with self._lock:
            self._require_task(task_id)
            if self._phase not in {
                AiEditTaskPhase.SCANNING,
                AiEditTaskPhase.INSPECTING,
            }:
                return False
            stage = (
                AiEditFailureStage.COARSE
                if self._phase is AiEditTaskPhase.SCANNING
                else AiEditFailureStage.DETAIL
            )
            self._phase = AiEditTaskPhase.BUDGET_EXHAUSTED
            self._failure = AiEditFailure(
                stage=stage,
                code=code,
                retryable=False,
            )
            return True

    def generation_succeeded(self, task_id: str) -> AiEditTaskStep:
        """A validated candidate is presented: continue with the confirmed loop.

        The confirmation the user gave already authorized writing the reviewed
        candidate, so this returns ``APPLY`` instead of stopping at a review
        that would need a second click. The commit itself stays with the one
        editing transaction; this owner only names the step.

        A voice-over candidate is the one exception (Product §12.14): the user
        must see the real cut in the isolated preview before it is written, so
        the task rests on ``PREVIEW`` and names no automatic step.
        """

        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.GENERATING:
                return AiEditTaskStep.NONE
            self._failure = None
            # A candidate ends the evidence loop of this task; its frozen
            # revision/supplement belonged to the request that produced it.
            self._task = replace(task, evidence=None, revision=None)
            if task.preview_before_apply:
                self._phase = AiEditTaskPhase.PREVIEW
                return AiEditTaskStep.NONE
            self._phase = AiEditTaskPhase.APPLYING
            return AiEditTaskStep.APPLY

    # -- bounded read-only evidence follow-up -------------------------

    def evidence_requested(self, task_id: str) -> AiEditTaskStep:
        """The answer asked for more local evidence: open one bounded round.

        Only a running generation may open a round; a cancelled, stale or
        replaced task has no right to read anything and is refused here.
        """

        with self._lock:
            self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.GENERATING:
                return AiEditTaskStep.NONE
            self._phase = AiEditTaskPhase.EVIDENCE
            self._failure = None
            return AiEditTaskStep.EVIDENCE

    def evidence_succeeded(
        self, task_id: str, supplement: AiEvidenceSupplement
    ) -> AiEditTaskStep:
        """The round's bounded evidence is frozen: generate again."""

        if not isinstance(supplement, AiEvidenceSupplement):
            raise TypeError(
                "supplement must be an AiEvidenceSupplement"
            )
        with self._lock:
            task = self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.EVIDENCE:
                return AiEditTaskStep.NONE
            self._task = replace(task, evidence=supplement, revision=None)
            self._phase = AiEditTaskPhase.GENERATING
            return AiEditTaskStep.GENERATE

    def evidence_failed(
        self,
        task_id: str,
        code: str,
        *,
        retryable: bool = True,
    ) -> bool:
        """The follow-up could not be read safely: nothing is generated."""

        with self._lock:
            self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.EVIDENCE:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.EVIDENCE,
                code=code,
                retryable=retryable,
            )
            return True

    def evidence_incomplete(self, task_id: str, code: str) -> bool:
        """The confirmed budget ended the evidence loop with no candidate."""

        with self._lock:
            self._require_task(task_id)
            if self._phase not in {
                AiEditTaskPhase.EVIDENCE,
                AiEditTaskPhase.GENERATING,
            }:
                return False
            self._phase = AiEditTaskPhase.BUDGET_EXHAUSTED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.EVIDENCE,
                code=code,
                retryable=False,
            )
            return True

    def revision_requested(
        self, task_id: str, revision: AiCandidateRevision
    ) -> AiEditTaskStep:
        """Start one bounded revision of the candidate the user is previewing.

        Only a presented candidate may be revised, and only a strictly capped
        number of times; the limit is a typed refusal that leaves the preview
        intact instead of starting an open-ended loop.
        """

        if not isinstance(revision, AiCandidateRevision):
            raise TypeError("revision must be an AiCandidateRevision")
        with self._lock:
            self._require_task(task_id)
            self._require_phase(AiEditTaskPhase.PREVIEW)
            self._task = replace(
                self._task,
                revision=revision,
                evidence=None,
            )
            self._phase = AiEditTaskPhase.GENERATING
            self._failure = None
            return AiEditTaskStep.GENERATE

    def revision_refused(self, task_id: str, code: str) -> bool:
        """A revision could not be started or produced no legal candidate."""

        with self._lock:
            self._require_task(task_id)
            if self._phase not in {
                AiEditTaskPhase.PREVIEW,
                AiEditTaskPhase.GENERATING,
            }:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.GENERATION,
                code=code,
                retryable=False,
            )
            return True

    def generation_failed(
        self,
        task_id: str,
        code: str,
        *,
        retryable: bool,
    ) -> bool:
        with self._lock:
            self._require_task(task_id)
            if self._phase is not AiEditTaskPhase.GENERATING:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.GENERATION,
                code=code,
                retryable=retryable,
            )
            return True

    def retry(self, task_id: str) -> AiEditTaskStep:
        """Repeat the failed step with its frozen input, nothing newer."""

        with self._lock:
            task = self._require_task(task_id)
            self._require_phase(AiEditTaskPhase.FAILED)
            failure = self._failure
            if failure is None or not failure.retryable:
                raise AiEditTaskError(AiEditTaskErrorCode.PHASE)
            if failure.stage is AiEditFailureStage.SPEECH:
                if task.voiceover is None:
                    raise AiEditTaskError(AiEditTaskErrorCode.PHASE)
                self._phase = AiEditTaskPhase.TRANSCRIBING
                self._failure = None
                return AiEditTaskStep.TRANSCRIBE
            if failure.stage is AiEditFailureStage.FRAMES:
                if task.visual_plan is None:
                    raise AiEditTaskError(AiEditTaskErrorCode.PHASE)
                self._phase = AiEditTaskPhase.ANALYZING
                self._failure = None
                return AiEditTaskStep.ANALYZE
            if failure.stage is AiEditFailureStage.COARSE:
                if task.longform_plan is None:
                    raise AiEditTaskError(AiEditTaskErrorCode.PHASE)
                self._phase = AiEditTaskPhase.SCANNING
                self._failure = None
                return AiEditTaskStep.SCAN
            if failure.stage is AiEditFailureStage.DETAIL:
                if task.longform_plan is None:
                    raise AiEditTaskError(AiEditTaskErrorCode.PHASE)
                self._phase = AiEditTaskPhase.INSPECTING
                self._failure = None
                return AiEditTaskStep.INSPECT
            if failure.stage is AiEditFailureStage.EVIDENCE:
                # Retry repeats the generation request whose answer asked for
                # evidence; nothing new is read and no category is widened.
                self._phase = AiEditTaskPhase.GENERATING
                self._failure = None
                return AiEditTaskStep.GENERATE
            self._phase = AiEditTaskPhase.GENERATING
            self._failure = None
            return AiEditTaskStep.GENERATE

    def applied(self, task_id: str) -> bool:
        """The presented candidate was committed by the one editing transaction.

        ``PREVIEW`` is accepted because for a voice-over task the explicit Apply
        of the previewed candidate *is* the write that confirmation authorized.
        """

        with self._lock:
            self._require_task(task_id)
            if self._phase not in {
                AiEditTaskPhase.APPLYING,
                AiEditTaskPhase.PREVIEW,
            }:
                return False
            self._phase = AiEditTaskPhase.APPLIED
            self._failure = None
            return True

    def apply_failed(self, task_id: str, code: str) -> bool:
        with self._lock:
            self._require_task(task_id)
            if self._phase not in {
                AiEditTaskPhase.APPLYING,
                AiEditTaskPhase.PREVIEW,
            }:
                return False
            self._phase = AiEditTaskPhase.FAILED
            self._failure = AiEditFailure(
                stage=AiEditFailureStage.APPLY,
                code=code,
                retryable=False,
            )
            return True

    def mark_stale(self, task_id: str | None = None) -> bool:
        """The frozen baseline no longer describes this tab's Project."""

        with self._lock:
            task = self._task
            if task is None:
                return False
            if task_id is not None and task_id != task.task_id:
                return False
            if self._phase in {
                AiEditTaskPhase.IDLE,
                AiEditTaskPhase.APPLIED,
                AiEditTaskPhase.CANCELLED,
                AiEditTaskPhase.STALE,
                AiEditTaskPhase.TARGET_CHANGED,
            }:
                return False
            self._phase = AiEditTaskPhase.STALE
            self._failure = None
            return True

    def cancel(self, task_id: str | None = None) -> bool:
        """Withdraw this task's acceptance right; nothing can revive it."""

        with self._lock:
            task = self._task
            if task is None:
                return False
            if task_id is not None and task_id != task.task_id:
                return False
            if self._phase in {
                AiEditTaskPhase.IDLE,
                AiEditTaskPhase.APPLIED,
                AiEditTaskPhase.CANCELLED,
                AiEditTaskPhase.TARGET_CHANGED,
            }:
                return False
            self._phase = AiEditTaskPhase.CANCELLED
            self._failure = None
            return True

    def clear(self) -> None:
        """End the task and return to an idle, unbound state."""

        with self._lock:
            self._task = None
            self._failure = None
            self._phase = AiEditTaskPhase.IDLE

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._task = None
            self._failure = None
            self._phase = AiEditTaskPhase.IDLE

    def abandon_target_changed(self, task_id: str) -> bool:
        """End a live task because its confirmed destination is gone.

        Used when the stored configuration no longer validates at all (nothing
        can be compared) and when a failed step could only be retried to the old
        destination. A settled, cancelled or applied task is never rewritten.
        """

        with self._lock:
            self._require_task(task_id)
            if self._phase not in {
                AiEditTaskPhase.REVIEW,
                AiEditTaskPhase.TRANSCRIBING,
                AiEditTaskPhase.ANALYZING,
                AiEditTaskPhase.SCANNING,
                AiEditTaskPhase.INSPECTING,
                AiEditTaskPhase.GENERATING,
                AiEditTaskPhase.PREVIEW,
                AiEditTaskPhase.APPLYING,
                AiEditTaskPhase.FAILED,
            }:
                return False
            self._phase = AiEditTaskPhase.TARGET_CHANGED
            self._failure = None
            return True

    def require_service(
        self,
        task_id: str,
        service: AiEditServiceTarget,
    ) -> None:
        """Refuse to send when the confirmed destination is no longer current.

        Called at every boundary that really sends (confirmation, step
        advancement, retry). A mismatch ends the task as ``TARGET_CHANGED``:
        the confirmed text, assets, frames and analysis belong to the target
        the user reviewed and are never redirected to a different one.
        """

        if not isinstance(service, AiEditServiceTarget):
            raise TypeError("service must be an AiEditServiceTarget")
        with self._lock:
            task = self._require_task(task_id)
            if task.service == service:
                return
            self.abandon_target_changed(task_id)
            raise AiEditTaskError(
                AiEditTaskErrorCode.SERVICE_TARGET_CHANGED
            )

    # -- frozen-input checks ------------------------------------------------

    def accepts_target(
        self,
        target: AiCandidateTarget | AiIncrementalTarget,
    ) -> bool:
        """Whether a freshly read target still describes the frozen request.

        The same judgement the candidate uses: the same authorization and the
        same dependency facts. A background media verification moves the
        Project revision and the evidence level only, so it never makes a
        confirmed task refuse its own target.
        """

        if not isinstance(target, (AiCandidateTarget, AiIncrementalTarget)):
            raise TypeError("target must be an edit-task target")
        with self._lock:
            task = self._task
            return task is not None and binding_matches_target(
                task.target.binding, target
            )

    def accepts_task(self, task_id: str) -> bool:
        with self._lock:
            task = self._task
            return task is not None and task.task_id == task_id

    # -- internals ----------------------------------------------------------

    def _in_flight_locked(self) -> bool:
        return self._phase in {
            AiEditTaskPhase.TRANSCRIBING,
            AiEditTaskPhase.ANALYZING,
            AiEditTaskPhase.SCANNING,
            AiEditTaskPhase.INSPECTING,
            AiEditTaskPhase.GENERATING,
            AiEditTaskPhase.PREVIEW,
            AiEditTaskPhase.APPLYING,
        }

    def _require_task(self, task_id: str) -> AiEditTask:
        if self._closed:
            raise AiEditTaskError(AiEditTaskErrorCode.CLOSED)
        task = self._task
        if task is None:
            raise AiEditTaskError(AiEditTaskErrorCode.PHASE)
        if not isinstance(task_id, str) or task.task_id != task_id:
            # A result of a replaced task owns nothing: it is not an error the
            # user sees, so it is reported as a refusal the caller drops.
            raise AiEditTaskError(
                AiEditTaskErrorCode.PHASE,
                details="result of another task",
            )
        return task

    def _require_phase(
        self,
        phase: AiEditTaskPhase,
    ) -> AiEditTask:
        if self._phase is not phase:
            raise AiEditTaskError(
                AiEditTaskErrorCode.PHASE,
                details=self._phase.value,
            )
        current = self._task
        if current is None:  # pragma: no cover - phase implies a task
            raise AiEditTaskError(AiEditTaskErrorCode.PHASE)
        return current
