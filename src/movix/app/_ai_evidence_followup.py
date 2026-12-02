"""Restricted read-only evidence follow-up of one confirmed Assistant task.

Owner: ``movix.app``. One confirmed edit task may need a little more evidence
than the initial context carried: a short transcript window, the measured pause
detail around a candidate cut, or a few representative frames of one authorized
source interval. This module owns that **closed, enumerated** protocol and
nothing else:

- the three local read-only actions a model may ask for
  (:class:`AiEvidenceRequestKind`), the strict envelope it must use to ask for
  them, and the deterministic checks that decide whether a request may run;
- the round/request/frame/text/range budget of one task and the ledger of what
  was asked, why, what came back and what the evidence cannot show;
- the typed refusal, typed incomplete result and typed stale/closed ends.

It deliberately has none of the things a general agent would have: no tool
registry, no arbitrary function names, no Python or shell text, no Project or
Timeline API, no file paths, no Qt/PyAV objects, no network client and no
second edit path. A model can only ever return *an evidence request* or *a
candidate*; both are parsed by closed local parsers, and only the existing
``build_edit_candidate`` / ``WorkspaceCommandRouter`` /
``ProjectSession`` editing transaction can write.

Two boundaries are shared with the voice-over evidence owner
(:mod:`movix.app._ai_voiceover`) and the visual analysis owner
(:mod:`movix.app._ai_visual_analysis`): this module never decodes, reads a
transcript file or samples a frame itself. The panel asks those owners for the
evidence a round authorizes and reports the bounded result back here.

The send target is frozen with the task. Every round re-proves it, so a changed
provider, endpoint or model ends the follow-up instead of sending previously
authorized evidence to a new destination.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
import uuid

from hashlib import sha256

from movix.core import (
    Asset,
    AudioStream,
    CoreError,
    FrameRate,
    Project,
    Time,
    TimeRange,
    VideoStream,
)

from ._ai_candidate_plan import AiCandidateIdentity, AiEvidenceSupplement

__all__ = ()

#: Closed schema of the one answer a model may use to ask for more evidence.
EVIDENCE_FOLLOWUP_SCHEMA = "movix.ai.evidence-followup.v1"

#: Local policy identity of this protocol; quoted in the request payload.
EVIDENCE_FOLLOWUP_POLICY = "movix.ai.evidence-followup-policy.v1"

#: Identity of the revision request the model receives for a revised candidate.
CANDIDATE_REVISION_SCHEMA = "movix.ai.candidate-revision.v1"

#: Hard defaults of one confirmed task. They are deliberately small: a follow-up
#: exists to close a specific gap, not to scroll through material.
MAX_EVIDENCE_ROUNDS = 3
MAX_EVIDENCE_REQUESTS_PER_ROUND = 2
MAX_EVIDENCE_FRAMES = 6
MAX_EVIDENCE_TEXT_CHARACTERS = 12_000
MAX_EVIDENCE_SPAN = Time.seconds("30")

#: One frame request is answered with at most this many representative frames
#: (the visual owner's local-range sampler is the actual authority).
FRAMES_PER_FRAME_REQUEST = 4

#: A reason string is user/model-facing text, so it is bounded like every other
#: free-text value in this feature.
MAX_REASON_CHARACTERS = 400

#: How many times one candidate may be revised before the task reports the
#: remaining evidence gap instead of looping.
MAX_CANDIDATE_REVISIONS = 2

_JSON_FENCE_PATTERN = re.compile(r"```json\s*\n(.*?)```", re.DOTALL)

_REQUEST_FIELDS = frozenset(
    {"kind", "asset_id", "stream_id", "start_seconds", "end_seconds", "reason"}
)
_ROUND_FIELDS = frozenset({"schema", "requests"})
_ANSWER_REQUIRED = frozenset({"schema", "requests"})


class AiEvidenceRequestKind(str, Enum):
    """The only three actions a model may ask the application to perform."""

    FRAMES = "frames"
    TRANSCRIPT_WINDOW = "transcript_window"
    PAUSE_DETAIL = "pause_detail"

    @property
    def category(self) -> "AiEvidenceCategory":
        return _KIND_CATEGORIES[self]


class AiEvidenceCategory(str, Enum):
    """Data categories a follow-up can read, each authorized separately."""

    IMAGE = "image"
    TRANSCRIPT = "transcript"
    PAUSE = "pause"


_KIND_CATEGORIES = {
    AiEvidenceRequestKind.FRAMES: AiEvidenceCategory.IMAGE,
    AiEvidenceRequestKind.TRANSCRIPT_WINDOW: AiEvidenceCategory.TRANSCRIPT,
    AiEvidenceRequestKind.PAUSE_DETAIL: AiEvidenceCategory.PAUSE,
}


class AiEvidenceFollowupErrorCode(str, Enum):
    """Closed refusal vocabulary; the panel renders it, it never digs."""

    UNKNOWN_FIELD = "ai_evidence_unknown_field"
    FIELD_TYPE = "ai_evidence_field_type"
    UNKNOWN_KIND = "ai_evidence_unknown_kind"
    EMPTY_ROUND = "ai_evidence_empty_round"
    ASSET_NOT_AUTHORIZED = "ai_evidence_asset_not_authorized"
    STREAM_NOT_AUTHORIZED = "ai_evidence_stream_not_authorized"
    RANGE_OUT_OF_BOUNDS = "ai_evidence_range_out_of_bounds"
    RANGE_NOT_ALIGNED = "ai_evidence_range_not_aligned"
    CATEGORY_NOT_AUTHORIZED = "ai_evidence_category_not_authorized"
    DUPLICATE_REQUEST = "ai_evidence_duplicate_request"
    ROUND_LIMIT = "ai_evidence_round_limit"
    REQUEST_LIMIT = "ai_evidence_request_limit"
    FRAME_LIMIT = "ai_evidence_frame_limit"
    TEXT_LIMIT = "ai_evidence_text_limit"
    RANGE_LIMIT = "ai_evidence_range_limit"
    SERVICE_TARGET_CHANGED = "ai_evidence_service_target_changed"
    ROUND_OPEN = "ai_evidence_round_open"
    ROUND_NOT_COMPLETE = "ai_evidence_round_not_complete"
    REVISION_LIMIT = "ai_candidate_revision_limit"
    NO_ROUND = "ai_evidence_no_round"
    CLOSED = "ai_evidence_closed"
    STALE = "ai_evidence_stale"


class AiEvidenceFollowupError(Exception):
    """One typed refusal of the follow-up owner."""

    def __init__(
        self,
        code: AiEvidenceFollowupErrorCode,
        *,
        details: str = "",
    ) -> None:
        if not isinstance(code, AiEvidenceFollowupErrorCode):
            raise TypeError("code must be an AiEvidenceFollowupErrorCode")
        self.code = code
        self.details = details
        super().__init__(code.value if not details else f"{code.value}: {details}")


class AiEvidenceIncompleteCode(str, Enum):
    """Why a task ended without a candidate; each is a typed outcome."""

    BUDGET_EXHAUSTED = "ai_evidence_budget_exhausted"
    EVIDENCE_UNAVAILABLE = "ai_evidence_unavailable"
    CATEGORY_REFUSED = "ai_evidence_category_refused"
    REVISION_LIMIT = "ai_candidate_revision_limit"
    ROUND_LIMIT = "ai_evidence_round_limit"


class AiRevisionReason(str, Enum):
    """The closed reasons a limited candidate revision may be started for."""

    CUT_MID_SENTENCE = "cut_mid_sentence"
    PAUSE_TOO_SHORT = "pause_too_short"
    MISSING_CONTEXT = "missing_sentence_context"
    DURATION_OFF_TARGET = "duration_off_target"
    USER_KEEP_OR_REMOVE = "user_keep_or_remove"


@dataclass(frozen=True, slots=True)
class AiEvidenceLimits:
    """The budget of one follow-up session; each value is a hard limit."""

    rounds: int = MAX_EVIDENCE_ROUNDS
    requests_per_round: int = MAX_EVIDENCE_REQUESTS_PER_ROUND
    frames: int = MAX_EVIDENCE_FRAMES
    text_characters: int = MAX_EVIDENCE_TEXT_CHARACTERS
    span: Time = MAX_EVIDENCE_SPAN

    def __post_init__(self) -> None:
        for name in ("rounds", "requests_per_round", "frames", "text_characters"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not isinstance(self.span, Time) or self.span <= Time.zero():
            raise TypeError("span must be a positive Time")


@dataclass(frozen=True, slots=True)
class AiEvidenceService:
    """The non-secret send destination a follow-up round must still match."""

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

    @property
    def identity(self) -> tuple[str, str, str, str]:
        return (self.provider, self.endpoint, self.model, self.vision_model)


@dataclass(frozen=True, slots=True)
class AiEvidenceStream:
    """One authorized Asset of the task, with its exact readable interval.

    ``media_token`` is the opaque identity of the media revision the task froze
    (persistent baseline + binding digest). A different token on a later round
    means the evidence would describe other media, so the follow-up is stale.
    """

    asset_id: str
    video_stream_id: str
    audio_stream_id: str
    source_range: TimeRange
    media_token: str
    transcript_available: bool = False

    def __post_init__(self) -> None:
        for name in ("asset_id", "video_stream_id", "media_token"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.audio_stream_id, str):
            raise TypeError("audio_stream_id must be a string")
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if self.source_range.duration <= Time.zero():
            raise ValueError("source_range must not be empty")

    @property
    def stream_ids(self) -> tuple[str, ...]:
        if not self.audio_stream_id:
            return (self.video_stream_id,)
        return (self.video_stream_id, self.audio_stream_id)


@dataclass(frozen=True, slots=True)
class AiEvidenceBinding:
    """Everything one follow-up session is frozen against.

    ``categories`` are what the user has already authorized; ``grantable`` are
    the categories this task's evidence strategy could still ask for, each of
    which needs its own explicit user action before anything is read or sent.
    """

    task_id: str
    identity: AiCandidateIdentity
    project_id: str
    sequence_id: str
    timeline_id: str
    edit_rate: FrameRate
    streams: tuple[AiEvidenceStream, ...]
    categories: frozenset[AiEvidenceCategory]
    grantable: frozenset[AiEvidenceCategory]
    service: AiEvidenceService
    limits: AiEvidenceLimits = AiEvidenceLimits()

    def __post_init__(self) -> None:
        for name in ("task_id", "project_id", "sequence_id", "timeline_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.identity, AiCandidateIdentity):
            raise TypeError("identity must be an AiCandidateIdentity")
        if not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not self.streams:
            raise ValueError("a follow-up always authorizes at least one Asset")
        if any(not isinstance(item, AiEvidenceStream) for item in self.streams):
            raise TypeError("streams must be AiEvidenceStream values")
        if len({item.asset_id for item in self.streams}) != len(self.streams):
            raise ValueError("an Asset appears twice in the authorization")
        for name in ("categories", "grantable"):
            value = getattr(self, name)
            if not isinstance(value, frozenset):
                raise TypeError(f"{name} must be a frozenset")
            if any(not isinstance(item, AiEvidenceCategory) for item in value):
                raise TypeError(f"{name} must hold AiEvidenceCategory values")
        if self.categories & self.grantable:
            raise ValueError("a category is both authorized and grantable")
        if not isinstance(self.service, AiEvidenceService):
            raise TypeError("service must be an AiEvidenceService")
        if not isinstance(self.limits, AiEvidenceLimits):
            raise TypeError("limits must be an AiEvidenceLimits")
        if (
            AiEvidenceCategory.TRANSCRIPT in self.grantable
            and not any(item.transcript_available for item in self.streams)
        ):
            raise ValueError(
                "a transcript category is not grantable without a transcript"
            )

    @property
    def task_asset_ids(self) -> tuple[str, ...]:
        return tuple(item.asset_id for item in self.streams)

    def stream_for(
        self, asset_id: str, stream_id: str
    ) -> AiEvidenceStream | None:
        for item in self.streams:
            if item.asset_id == asset_id and stream_id in item.stream_ids:
                return item
        return None

    def media_tokens(self) -> dict[str, str]:
        return {item.asset_id: item.media_token for item in self.streams}


@dataclass(frozen=True, slots=True)
class AiEvidenceRequest:
    """One validated, locally minted evidence request of one round."""

    request_id: str
    kind: AiEvidenceRequestKind
    asset_id: str
    stream_id: str
    source_range: TimeRange
    reason: str

    def __post_init__(self) -> None:
        for name in ("request_id", "asset_id", "stream_id", "reason"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.kind, AiEvidenceRequestKind):
            raise TypeError("kind must be an AiEvidenceRequestKind")
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")

    @property
    def category(self) -> AiEvidenceCategory:
        return self.kind.category

    @property
    def frame_count(self) -> int:
        if self.kind is AiEvidenceRequestKind.FRAMES:
            return FRAMES_PER_FRAME_REQUEST
        return 0


@dataclass(frozen=True, slots=True)
class AiEvidenceRound:
    """The validated requests of one round plus what the user must be shown."""

    round_index: int
    requests: tuple[AiEvidenceRequest, ...]
    pending_categories: tuple[AiEvidenceCategory, ...]
    service: AiEvidenceService
    budget_used: "AiEvidenceUsage"

    def __post_init__(self) -> None:
        if isinstance(self.round_index, bool) or not isinstance(
            self.round_index, int
        ):
            raise TypeError("round_index must be an int")
        if not self.requests:
            raise ValueError("an evidence round always carries a request")
        if any(not isinstance(item, AiEvidenceRequest) for item in self.requests):
            raise TypeError("requests must be AiEvidenceRequest values")
        if not isinstance(self.budget_used, AiEvidenceUsage):
            raise TypeError("budget_used must be an AiEvidenceUsage")

    @property
    def asset_ids(self) -> tuple[str, ...]:
        return tuple(sorted({item.asset_id for item in self.requests}))

    @property
    def categories(self) -> tuple[AiEvidenceCategory, ...]:
        return tuple(sorted({item.category for item in self.requests}))

    @property
    def frame_count(self) -> int:
        return sum(item.frame_count for item in self.requests)

    @property
    def requires_authorization(self) -> bool:
        return bool(self.pending_categories)

    @property
    def request_ids(self) -> tuple[str, ...]:
        return tuple(item.request_id for item in self.requests)


@dataclass(frozen=True, slots=True)
class AiEvidenceUsage:
    """What this follow-up session has spent so far, always exact."""

    rounds: int = 0
    requests: int = 0
    frames: int = 0
    text_characters: int = 0

    def plus(
        self,
        *,
        rounds: int = 0,
        requests: int = 0,
        frames: int = 0,
        text_characters: int = 0,
    ) -> "AiEvidenceUsage":
        return AiEvidenceUsage(
            rounds=self.rounds + rounds,
            requests=self.requests + requests,
            frames=self.frames + frames,
            text_characters=self.text_characters + text_characters,
        )


@dataclass(frozen=True, slots=True)
class AiEvidenceDelivery:
    """One bounded local result of an answered evidence request.

    ``payload_json`` is the read-only evidence the *next* generation request
    carries. It is measured against the text budget, so a round can never grow
    the request silently. ``coverage_limits`` travels with it so the reviewer and
    the model both see what the evidence does not show.
    """

    request_id: str
    kind: AiEvidenceRequestKind
    covered_range: TimeRange
    summary: str
    payload_json: str
    frames: int = 0
    cues: int = 0
    pauses: int = 0
    coverage_limits: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("request_id", "summary", "payload_json"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.kind, AiEvidenceRequestKind):
            raise TypeError("kind must be an AiEvidenceRequestKind")
        if not isinstance(self.covered_range, TimeRange):
            raise TypeError("covered_range must be a TimeRange")
        for name in ("frames", "cues", "pauses"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if not isinstance(self.coverage_limits, tuple):
            raise TypeError("coverage_limits must be a tuple")
        try:
            json.loads(self.payload_json)
        except (ValueError, TypeError) as error:  # pragma: no cover - local bug
            raise ValueError("payload_json must be JSON text") from error


@dataclass(frozen=True, slots=True)
class AiEvidenceRefusalRecord:
    """One explicitly refused request or category, kept in the ledger."""

    request_id: str
    category: AiEvidenceCategory
    code: str
    detail: str = ""

    def __post_init__(self) -> None:
        for name in ("request_id", "code", "detail"):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise TypeError(f"{name} must be a string")
        if not self.request_id or not self.code:
            raise TypeError("a refusal records its request and its code")
        if not isinstance(self.category, AiEvidenceCategory):
            raise TypeError("category must be an AiEvidenceCategory")


@dataclass(frozen=True, slots=True)
class AiEvidenceLedgerEntry:
    """Category, range, reason, result and coverage limit of one request."""

    round_index: int
    request: AiEvidenceRequest
    delivery: AiEvidenceDelivery | None = None
    refusal: AiEvidenceRefusalRecord | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, AiEvidenceRequest):
            raise TypeError("request must be an AiEvidenceRequest")
        if (self.delivery is None) == (self.refusal is None):
            raise ValueError(
                "an entry carries exactly one result or one refusal"
            )

    @property
    def resolved(self) -> bool:
        return self.delivery is not None or self.refusal is not None


@dataclass(frozen=True, slots=True)
class AiEvidenceRoundRefusal:
    """A round the user declined to authorize before anything was read."""

    round_index: int
    pending_categories: tuple[AiEvidenceCategory, ...]
    code: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class AiEvidenceIncomplete:
    """The typed end of a task that has no candidate: what is missing and why."""

    code: str
    detail: str
    covered: tuple[str, ...]
    missing: tuple[str, ...]
    usage: AiEvidenceUsage

    def __post_init__(self) -> None:
        for name in ("code", "detail"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        for name in ("covered", "missing"):
            value = getattr(self, name)
            if not isinstance(value, tuple) or any(
                not isinstance(item, str) for item in value
            ):
                raise TypeError(f"{name} must be a tuple of strings")
        if not isinstance(self.usage, AiEvidenceUsage):
            raise TypeError("usage must be an AiEvidenceUsage")


@dataclass(frozen=True, slots=True)
class AiFollowupAnswer:
    """One parsed assistant answer: more evidence, or the final candidate."""

    requests: tuple[dict[str, object], ...] | None

    @property
    def is_followup(self) -> bool:
        return self.requests is not None


@dataclass(frozen=True, slots=True)
class AiCandidateRevision:
    """One authorized, bounded revision request over the presented candidate."""

    revision_index: int
    reasons: tuple[AiRevisionReason, ...]
    note: str
    candidate_id: str
    segments: tuple[tuple[str, TimeRange], ...]

    def __post_init__(self) -> None:
        if isinstance(self.revision_index, bool) or not isinstance(
            self.revision_index, int
        ):
            raise TypeError("revision_index must be an int")
        if not self.reasons:
            raise ValueError("a revision always names at least one reason")
        if any(not isinstance(item, AiRevisionReason) for item in self.reasons):
            raise TypeError("reasons must be AiRevisionReason values")
        if len(set(self.reasons)) != len(self.reasons):
            raise ValueError("a reason is named twice")
        if not isinstance(self.note, str):
            raise TypeError("note must be a string")
        if len(self.note) > MAX_REASON_CHARACTERS:
            raise ValueError("note is longer than the reason budget")
        if not isinstance(self.candidate_id, str) or not self.candidate_id:
            raise TypeError("candidate_id must be a non-empty string")
        for item in self.segments:
            if not isinstance(item, tuple) or len(item) != 2:
                raise TypeError("segments must be (asset_id, TimeRange) pairs")
            if not isinstance(item[0], str) or not item[0]:
                raise TypeError("a segment names an Asset")
            if not isinstance(item[1], TimeRange):
                raise TypeError("a segment carries a TimeRange")


def parse_followup_answer(text: str) -> AiFollowupAnswer:
    """Read one reply as a follow-up envelope or as the final candidate.

    Only an answer whose ``schema`` is exactly :data:`EVIDENCE_FOLLOWUP_SCHEMA`
    is parsed here; every other fenced document is left entirely to the existing
    candidate parser, so this protocol can never reinterpret a candidate. An
    envelope with the right schema is validated closed: unknown fields, unknown
    kinds, extra keys and wrong types are refusals, never repaired.
    """

    blocks = _JSON_FENCE_PATTERN.findall(text)
    if len(blocks) != 1:
        # No block, or several: this is not a follow-up envelope and the
        # existing candidate parser owns the refusal.
        return AiFollowupAnswer(requests=None)
    try:
        document = json.loads(blocks[0].strip())
    except (ValueError, TypeError):
        return AiFollowupAnswer(requests=None)
    if not isinstance(document, dict):
        return AiFollowupAnswer(requests=None)
    if document.get("schema") != EVIDENCE_FOLLOWUP_SCHEMA:
        return AiFollowupAnswer(requests=None)
    unknown = set(document) - _ROUND_FIELDS
    if unknown:
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.UNKNOWN_FIELD,
            details=", ".join(sorted(unknown)),
        )
    missing = _ANSWER_REQUIRED - set(document)
    if missing:
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.FIELD_TYPE,
            details=", ".join(sorted(missing)),
        )
    raw = document["requests"]
    if not isinstance(raw, list):
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.FIELD_TYPE,
            details="requests must be a list",
        )
    requests: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.FIELD_TYPE,
                details="a request must be an object",
            )
        unknown = set(item) - _REQUEST_FIELDS
        if unknown:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.UNKNOWN_FIELD,
                details=", ".join(sorted(unknown)),
            )
        if set(item) != _REQUEST_FIELDS:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.FIELD_TYPE,
                details="a request needs exactly "
                + ", ".join(sorted(_REQUEST_FIELDS)),
            )
        requests.append(item)
    return AiFollowupAnswer(requests=tuple(requests))


class AiEvidenceFollowupOwner:
    """One session-only follow-up of one confirmed task.

    The owner is a small state machine: ``begin`` freezes the authorization,
    ``submit`` validates one parsed answer and either opens a round or reports
    the answer as the final candidate, ``record_delivery`` keeps the bounded
    result, and ``advance`` moves to the next round. Every method is total: a
    late, closed or stale call changes nothing and is answered with a typed
    refusal or ``False``.
    """

    def __init__(self, *, limits: AiEvidenceLimits | None = None) -> None:
        if limits is not None and not isinstance(limits, AiEvidenceLimits):
            raise TypeError("limits must be an AiEvidenceLimits or None")
        self._limits = limits or AiEvidenceLimits()
        self._binding: AiEvidenceBinding | None = None
        self._rounds_used = 0
        self._round: AiEvidenceRound | None = None
        self._ledger: list[AiEvidenceLedgerEntry] = []
        self._round_refusals: list[AiEvidenceRoundRefusal] = []
        self._granted: set[AiEvidenceCategory] = set()
        self._usage = AiEvidenceUsage()
        self._incomplete: AiEvidenceIncomplete | None = None
        self._closed = False
        self._stale_code: str | None = None
        self._service: AiEvidenceService | None = None
        self._revisions = 0

    # -- identity and bookkeeping -------------------------------------

    @property
    def limits(self) -> AiEvidenceLimits:
        return self._limits

    @property
    def binding(self) -> AiEvidenceBinding | None:
        return self._binding

    @property
    def task_id(self) -> str | None:
        return None if self._binding is None else self._binding.task_id

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def stale_code(self) -> str | None:
        return self._stale_code

    @property
    def incomplete(self) -> AiEvidenceIncomplete | None:
        return self._incomplete

    @property
    def ledger(self) -> tuple[AiEvidenceLedgerEntry, ...]:
        return tuple(self._ledger)

    @property
    def round_refusals(self) -> tuple[AiEvidenceRoundRefusal, ...]:
        return tuple(self._round_refusals)

    @property
    def rounds_used(self) -> int:
        return self._rounds_used

    @property
    def usage(self) -> AiEvidenceUsage:
        return self._usage

    @property
    def open_round(self) -> AiEvidenceRound | None:
        return self._round

    @property
    def round_complete(self) -> bool:
        if self._round is None:
            return False
        resolved = {
            entry.request.request_id
            for entry in self._ledger
            if entry.round_index == self._round.round_index and entry.resolved
        }
        return resolved >= set(self._round.request_ids)

    @property
    def revisions(self) -> int:
        return self._revisions

    def begin(
        self,
        binding: AiEvidenceBinding,
        *,
        service: AiEvidenceService,
    ) -> None:
        """Freeze one follow-up session; no previous session survives."""

        if not isinstance(binding, AiEvidenceBinding):
            raise TypeError("binding must be an AiEvidenceBinding")
        if not isinstance(service, AiEvidenceService):
            raise TypeError("service must be an AiEvidenceService")
        if service.identity != binding.service.identity:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.SERVICE_TARGET_CHANGED
            )
        self._binding = binding
        self._service = service
        self._limits = binding.limits
        self._rounds_used = 0
        self._round = None
        self._ledger = []
        self._round_refusals = []
        self._granted = set()
        self._usage = AiEvidenceUsage()
        self._incomplete = None
        self._closed = False
        self._stale_code = None
        self._revisions = 0

    def accepts(self, task_id: str | None) -> bool:
        """Whether a result for this task may still be accepted."""

        if not isinstance(task_id, str) or not task_id:
            return False
        if self._closed or self._stale_code is not None:
            return False
        return self._binding is not None and self._binding.task_id == task_id

    def allowed_categories(self) -> frozenset[AiEvidenceCategory]:
        if self._binding is None:
            return frozenset()
        return frozenset(self._binding.categories | frozenset(self._granted))

    def grantable_categories(self) -> frozenset[AiEvidenceCategory]:
        if self._binding is None:
            return frozenset()
        return frozenset(self._binding.grantable - frozenset(self._granted))

    def allows(self, kind: AiEvidenceRequestKind) -> bool:
        if not isinstance(kind, AiEvidenceRequestKind):
            raise TypeError("kind must be an AiEvidenceRequestKind")
        return kind.category in self.allowed_categories()

    def grant(self, category: AiEvidenceCategory) -> bool:
        """Record one explicit user authorization of a new category.

        Only a category this task could ever ask for may be granted, and only
        while the session is live; anything else changes nothing.
        """

        if not isinstance(category, AiEvidenceCategory):
            raise TypeError("category must be an AiEvidenceCategory")
        if self._binding is None or self._closed or self._stale_code:
            return False
        if category not in self._binding.grantable:
            return False
        if category in self.allowed_categories():
            return False
        self._granted.add(category)
        return True

    def require_service(self, service: AiEvidenceService) -> None:
        """Refuse a round whose send target is not the confirmed one."""

        if not isinstance(service, AiEvidenceService):
            raise TypeError("service must be an AiEvidenceService")
        if self._binding is None:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CLOSED
            )
        if service.identity != self._binding.service.identity:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.SERVICE_TARGET_CHANGED
            )

    def watch_media(
        self, tokens: Mapping[str, str], *, task_id: str | None
    ) -> bool:
        """Mark the session stale when a frozen media revision moved.

        Returns ``True`` when the session is (now) stale, so a caller can stop
        without reading a second authority. Background evidence upgrades use the
        same media token, so they do not end a task by themselves.
        """

        if self._binding is None:
            return True
        if task_id != self._binding.task_id:
            return True
        if self._stale_code is not None:
            return True
        for item in self._binding.streams:
            if tokens.get(item.asset_id) != item.media_token:
                self._stale_code = (
                    AiEvidenceFollowupErrorCode.STALE.value
                )
                self._round = None
                return True
        return False

    # -- one round -----------------------------------------------------

    def submit(self, answer: AiFollowupAnswer) -> AiEvidenceRound | None:
        """Validate one parsed answer and open its round, or return ``None``.

        ``None`` means the answer was not a follow-up envelope: the caller keeps
        its existing candidate parser as the only final-answer authority.
        """

        if not isinstance(answer, AiFollowupAnswer):
            raise TypeError("answer must be an AiFollowupAnswer")
        if self._binding is None or self._closed or self._stale_code:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CLOSED
            )
        if answer.requests is None:
            return None
        if self._round is not None and not self.round_complete:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.ROUND_OPEN
            )
        raw = answer.requests
        if not raw:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.EMPTY_ROUND
            )
        if len(raw) > self._limits.requests_per_round:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.REQUEST_LIMIT,
                details=f"{len(raw)} requests",
            )
        if self._rounds_used >= self._limits.rounds:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.ROUND_LIMIT,
                details=f"{self._rounds_used} rounds used",
            )
        if not self._binding.grantable and not self._binding.categories:
            # A metadata-only task has no read-only action at all.
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CATEGORY_NOT_AUTHORIZED,
                details="this task authorized no follow-up evidence",
            )
        requests: list[AiEvidenceRequest] = []
        pending: set[AiEvidenceCategory] = set()
        frames = 0
        frame_requests = 0
        seen: set[tuple[str, str, int, int, str]] = set()
        for item in raw:
            request = self._validate_request(item)
            key = (
                request.kind.value,
                request.asset_id,
                str(request.source_range.start.to_fraction()),
                str(request.source_range.duration.to_fraction()),
                request.stream_id,
            )
            if key in seen:
                raise AiEvidenceFollowupError(
                    AiEvidenceFollowupErrorCode.DUPLICATE_REQUEST,
                    details=request.request_id,
                )
            seen.add(key)
            if request.category not in self.allowed_categories():
                pending.add(request.category)
            frames += request.frame_count
            if request.kind is AiEvidenceRequestKind.FRAMES:
                # A frame request always reads at least one frame; the exact
                # six-frame cap is enforced per delivery, because only the real
                # local sampling plan knows how many frames it needs.
                frame_requests += 1
            requests.append(request)
        if self._usage.frames + frame_requests > self._limits.frames:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.FRAME_LIMIT,
                details=(
                    f"{self._usage.frames} frame(s) already sent and "
                    f"{frame_requests} more frame request(s)"
                ),
            )
        usage = self._usage.plus(
            rounds=1,
            requests=len(requests),
        )
        round_value = AiEvidenceRound(
            round_index=self._rounds_used + 1,
            requests=tuple(requests),
            pending_categories=tuple(
                category for category in AiEvidenceCategory if category in pending
            ),
            service=self._binding.service,
            budget_used=usage,
        )
        self._rounds_used += 1
        self._round = round_value
        self._usage = usage
        return round_value

    def _validate_request(
        self, item: Mapping[str, object]
    ) -> AiEvidenceRequest:
        assert self._binding is not None
        kind_text = item["kind"]
        if not isinstance(kind_text, str):
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.FIELD_TYPE,
                details="kind must be a string",
            )
        try:
            kind = AiEvidenceRequestKind(kind_text)
        except ValueError as error:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.UNKNOWN_KIND,
                details=kind_text,
            ) from error
        asset_id = item["asset_id"]
        stream_id = item["stream_id"]
        reason = item["reason"]
        for name, value in (
            ("asset_id", asset_id),
            ("stream_id", stream_id),
            ("reason", reason),
        ):
            if not isinstance(value, str) or not value.strip():
                raise AiEvidenceFollowupError(
                    AiEvidenceFollowupErrorCode.FIELD_TYPE,
                    details=f"{name} must be non-empty text",
                )
        if len(str(reason)) > MAX_REASON_CHARACTERS:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.FIELD_TYPE,
                details="reason is longer than the reason budget",
            )
        start = _exact_seconds(item["start_seconds"])
        end = _exact_seconds(item["end_seconds"])
        if end <= start:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.RANGE_OUT_OF_BOUNDS,
                details="the requested range is empty",
            )
        source_range = TimeRange(start, end - start)
        stream = self._binding.stream_for(str(asset_id), str(stream_id))
        if stream is None:
            if str(asset_id) not in self._binding.task_asset_ids:
                raise AiEvidenceFollowupError(
                    AiEvidenceFollowupErrorCode.ASSET_NOT_AUTHORIZED,
                    details=str(asset_id),
                )
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.STREAM_NOT_AUTHORIZED,
                details=str(stream_id),
            )
        authorized = stream.source_range
        if (
            source_range.start < authorized.start
            or source_range.end > authorized.end
        ):
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.RANGE_OUT_OF_BOUNDS,
                details=str(asset_id),
            )
        if source_range.duration > self._limits.span:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.RANGE_LIMIT,
                details=f"{source_range.duration} exceeds the span budget",
            )
        if kind is AiEvidenceRequestKind.FRAMES and not (
            self._binding.edit_rate.is_aligned(source_range.start)
            and self._binding.edit_rate.is_aligned(source_range.end)
        ):
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.RANGE_NOT_ALIGNED,
                details=str(asset_id),
            )
        if kind in (
            AiEvidenceRequestKind.TRANSCRIPT_WINDOW,
            AiEvidenceRequestKind.PAUSE_DETAIL,
        ) and not stream.transcript_available:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CATEGORY_NOT_AUTHORIZED,
                details="this Asset has no timed transcript",
            )
        category = kind.category
        if (
            category not in self._binding.categories
            and category not in self._binding.grantable
        ):
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CATEGORY_NOT_AUTHORIZED,
                details=category.value,
            )
        return AiEvidenceRequest(
            request_id=f"ai-evidence-{uuid.uuid4().hex}",
            kind=kind,
            asset_id=str(asset_id),
            stream_id=str(stream_id),
            source_range=source_range,
            reason=str(reason).strip(),
        )

    # -- results -------------------------------------------------------

    def record_delivery(self, delivery: AiEvidenceDelivery) -> bool:
        """Keep one bounded result of a request this session opened."""

        if not isinstance(delivery, AiEvidenceDelivery):
            raise TypeError("delivery must be an AiEvidenceDelivery")
        if self._binding is None or self._closed or self._stale_code:
            return False
        request = self._pending_request(delivery.request_id)
        if request is None:
            return False
        if request.kind is not delivery.kind:
            return False
        text = len(delivery.payload_json) + len(delivery.summary)
        if text > self._limits.text_characters:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.TEXT_LIMIT,
                details=f"{text} characters",
            )
        if self._usage.text_characters + text > self._limits.text_characters:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.TEXT_LIMIT,
                details=f"{self._usage.text_characters + text} characters",
            )
        if self._usage.frames + delivery.frames > self._limits.frames:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.FRAME_LIMIT,
                details=f"{self._usage.frames + delivery.frames} frames",
            )
        self._usage = self._usage.plus(
            text_characters=text, frames=delivery.frames
        )
        self._ledger.append(
            AiEvidenceLedgerEntry(
                round_index=self._round.round_index if self._round else 0,
                request=request,
                delivery=delivery,
            )
        )
        return True

    def refuse_request(
        self,
        request_id: str,
        *,
        code: str,
        detail: str = "",
    ) -> bool:
        """Record that one authorized request produced no usable evidence."""

        if not isinstance(request_id, str) or not isinstance(code, str):
            raise TypeError("request_id and code must be strings")
        if not code:
            raise TypeError("code must be a non-empty string")
        if self._binding is None or self._closed or self._stale_code:
            return False
        request = self._pending_request(request_id)
        if request is None:
            return False
        self._ledger.append(
            AiEvidenceLedgerEntry(
                round_index=self._round.round_index if self._round else 0,
                request=request,
                refusal=AiEvidenceRefusalRecord(
                    request_id=request_id,
                    category=request.category,
                    code=code,
                    detail=detail,
                ),
            )
        )
        return True

    def decline_round(self, *, code: str, detail: str = "") -> bool:
        """The user declined the new category this open round needed.

        Nothing is read and nothing is sent for the declined requests; the
        ledger keeps the typed refusal so the next request can tell the model the
        evidence was refused instead of pretending it exists.
        """

        if not isinstance(code, str) or not code:
            raise TypeError("code must be a non-empty string")
        round_value = self._round
        if round_value is None or self._closed or self._stale_code:
            return False
        if not round_value.pending_categories:
            return False
        self._round_refusals.append(
            AiEvidenceRoundRefusal(
                round_index=round_value.round_index,
                pending_categories=round_value.pending_categories,
                code=code,
                detail=detail,
            )
        )
        for request in round_value.requests:
            if request.category in round_value.pending_categories:
                self._ledger.append(
                    AiEvidenceLedgerEntry(
                        round_index=round_value.round_index,
                        request=request,
                        refusal=AiEvidenceRefusalRecord(
                            request_id=request.request_id,
                            category=request.category,
                            code=code,
                            detail=detail,
                        ),
                    )
                )
        self._round = round_value
        return True

    def _pending_request(self, request_id: str) -> AiEvidenceRequest | None:
        if self._round is None:
            return None
        for request in self._round.requests:
            if request.request_id != request_id:
                continue
            for entry in self._ledger:
                if entry.request.request_id == request_id:
                    return None
            return request
        return None

    def advance(self) -> int:
        """Close the completed round and name the next one.

        A round may only be closed once every request it opened is resolved, and
        never beyond the round budget; both are typed refusals.
        """

        if self._binding is None or self._closed or self._stale_code:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CLOSED
            )
        if self._round is None:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.NO_ROUND
            )
        if not self.round_complete:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.ROUND_NOT_COMPLETE
            )
        if self._rounds_used >= self._limits.rounds:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.ROUND_LIMIT,
                details=f"{self._rounds_used} rounds used",
            )
        self._round = None
        return self._rounds_used + 1

    def mark_incomplete(
        self,
        code: AiEvidenceIncompleteCode,
        *,
        detail: str,
    ) -> AiEvidenceIncomplete:
        """Settle the session as a typed incomplete result (no candidate)."""

        if not isinstance(code, AiEvidenceIncompleteCode):
            raise TypeError("code must be an AiEvidenceIncompleteCode")
        if not isinstance(detail, str) or not detail:
            raise TypeError("detail must be non-empty text")
        covered: list[str] = []
        missing: list[str] = []
        for entry in self._ledger:
            label = (
                f"{entry.request.kind.value} "
                f"{_span_text(entry.request.source_range)} "
                f"({entry.request.asset_id})"
            )
            if entry.delivery is not None:
                covered.append(label)
            else:
                missing.append(
                    f"{label}: {entry.refusal.code if entry.refusal else 'no result'}"
                )
        for refusal in self._round_refusals:
            missing.append(
                "refused categories: "
                + ", ".join(item.value for item in refusal.pending_categories)
            )
        for entry in self._ledger:
            for limit in (
                () if entry.delivery is None else entry.delivery.coverage_limits
            ):
                missing.append(limit)
        missing.append(_GLOBAL_COVERAGE_LIMIT)
        value = AiEvidenceIncomplete(
            code=code.value,
            detail=detail,
            covered=tuple(covered),
            missing=_unique(missing),
            usage=self._usage,
        )
        self._incomplete = value
        self._round = None
        return value

    def invalidate(self, *, code: str) -> bool:
        """End the session; late results of it can no longer be accepted."""

        if not isinstance(code, str) or not code:
            raise TypeError("code must be a non-empty string")
        if self._closed or self._stale_code is not None:
            return False
        self._stale_code = code
        self._round = None
        return True

    def close(self) -> bool:
        if self._closed:
            return False
        self._closed = True
        self._round = None
        return True

    def clear(self) -> None:
        """Forget the session (used when the panel drops the task)."""

        self._binding = None
        self._service = None
        self._rounds_used = 0
        self._round = None
        self._ledger = []
        self._round_refusals = []
        self._granted = set()
        self._usage = AiEvidenceUsage()
        self._incomplete = None
        self._closed = False
        self._stale_code = None
        self._revisions = 0

    # -- revisions -----------------------------------------------------

    def begin_revision(
        self,
        *,
        candidate_id: str,
        segments: Sequence[tuple[str, str, str]],
        reasons: Sequence[AiRevisionReason],
        note: str,
    ) -> AiCandidateRevision:
        """Freeze one bounded revision request over the presented candidate.

        ``segments`` are ``(asset_id, start_seconds, end_seconds)`` of the
        candidate the user is looking at, so the model revises exactly that
        proposal. The number of revisions is capped; the cap is a typed
        refusal that keeps the candidate previewable.
        """

        if self._binding is None or self._closed or self._stale_code:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CLOSED
            )
        if not isinstance(candidate_id, str) or not candidate_id:
            raise TypeError("candidate_id must be a non-empty string")
        if self._revisions >= MAX_CANDIDATE_REVISIONS:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.REVISION_LIMIT,
                details=(
                    "the candidate already used "
                    f"{MAX_CANDIDATE_REVISIONS} revision(s); the remaining "
                    "evidence gap has to be reported instead of retried"
                ),
            )
        frozen: list[tuple[str, TimeRange]] = []
        for asset_id, start_text, end_text in segments:
            start = _exact_seconds(start_text)
            end = _exact_seconds(end_text)
            if end <= start:
                raise ValueError("a revised segment range is empty")
            frozen.append((str(asset_id), TimeRange(start, end - start)))
        if not frozen:
            raise ValueError("a revision names at least one segment")
        self._revisions += 1
        return AiCandidateRevision(
            revision_index=self._revisions,
            reasons=tuple(reasons),
            note=str(note),
            candidate_id=candidate_id,
            segments=tuple(frozen),
        )

    # -- provider payload ---------------------------------------------

    def instructions_text(self) -> str:
        """The fixed follow-up rules appended to the generation instructions."""

        if self._binding is None:
            return ""
        allowed = sorted(
            item.value for item in self.allowed_categories()
        )
        grantable = sorted(item.value for item in self.grantable_categories())
        return _FOLLOWUP_RULES.format(
            schema=EVIDENCE_FOLLOWUP_SCHEMA,
            rounds=self._limits.rounds,
            per_round=self._limits.requests_per_round,
            frames=self._limits.frames,
            span=_exact_seconds_text(self._limits.span),
            allowed=", ".join(allowed) or "none",
            grantable=", ".join(grantable) or "none",
            used=self._rounds_used,
        )

    def evidence_payload(self) -> dict[str, object]:
        """The bounded read-only evidence block the next request carries."""

        if self._binding is None:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.CLOSED
            )
        rounds: list[dict[str, object]] = []
        for entry in self._ledger:
            round_entry = next(
                (
                    item
                    for item in rounds
                    if item["round"] == entry.round_index
                ),
                None,
            )
            if round_entry is None:
                round_entry = {
                    "round": entry.round_index,
                    "requests": [],
                }
                rounds.append(round_entry)
            item: dict[str, object] = {
                "kind": entry.request.kind.value,
                "asset_id": entry.request.asset_id,
                "stream_id": entry.request.stream_id,
                "range_seconds": _range_payload(entry.request.source_range),
                "reason": entry.request.reason,
            }
            if entry.delivery is not None:
                item["result"] = json.loads(entry.delivery.payload_json)
                item["coverage_limits"] = list(entry.delivery.coverage_limits)
            else:
                refusal = entry.refusal
                item["refused"] = refusal.code if refusal else "no_result"
            cast = round_entry["requests"]
            assert isinstance(cast, list)
            cast.append(item)
        payload: dict[str, object] = {
            "schema": EVIDENCE_FOLLOWUP_SCHEMA,
            "policy": EVIDENCE_FOLLOWUP_POLICY,
            "read_only": True,
            "rounds_used": self._rounds_used,
            "max_rounds": self._limits.rounds,
            "max_requests_per_round": self._limits.requests_per_round,
            "allowed_request_kinds": sorted(
                item.value for item in AiEvidenceRequestKind
            ),
            "authorized_categories": sorted(
                item.value for item in self.allowed_categories()
            ),
            "grantable_categories": sorted(
                item.value for item in self.grantable_categories()
            ),
            "frames_sent": self._usage.frames,
            "rounds": rounds,
            "coverage_limits": _unique(
                [limit for entry in self._ledger for limit in (
                    () if entry.delivery is None
                    else entry.delivery.coverage_limits
                )]
                + [_GLOBAL_COVERAGE_LIMIT]
            ),
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        if len(text) > self._limits.text_characters:
            raise AiEvidenceFollowupError(
                AiEvidenceFollowupErrorCode.TEXT_LIMIT,
                details=f"{len(text)} characters",
            )
        return payload


_GLOBAL_COVERAGE_LIMIT = (
    "Follow-up evidence is a bounded sample of the authorized intervals: it "
    "never proves content outside the requested ranges and it is not a summary "
    "of the whole take."
)


_FOLLOWUP_RULES = (
    "\nREAD-ONLY EVIDENCE FOLLOW-UP (bounded):\n"
    "If, and only if, one specific gap in the provided evidence prevents a "
    "legal answer, you may ask Movix for a little more local evidence instead "
    "of guessing. The only allowed answer shapes for this request are:\n"
    "(a) exactly one ```json block with schema \"{schema}\" and exactly the "
    "keys schema and requests, where requests is a list of at most {per_round} "
    "objects with exactly kind, asset_id, stream_id, start_seconds, "
    "end_seconds, reason; kind is one of \"frames\", \"transcript_window\", "
    "\"pause_detail\"; start_seconds/end_seconds are exact-seconds STRINGS "
    "inside the authorized interval of that asset/stream; or\n"
    "(b) the final candidate in its own closed schema described above.\n"
    "No other tool, function, path, script, project operation or free-form "
    "instruction exists: Movix ignores nothing and refuses anything else. "
    "You have at most {rounds} rounds and {used} used; a round reads at "
    "most {per_round} requests, at most {frames} representative frames in "
    "total, and each request covers at most {span} seconds. Currently "
    "authorized categories: {allowed}. Categories that would need a NEW user "
    "authorization first: {grantable}. A refused category is not silently "
    "replaced: if the evidence you need was refused or is unavailable, say so "
    "in \"assumptions\" and return the best legal candidate, or explain the "
    "gap in \"unsupported\".\n"
)


def _unique(values: Sequence[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.append(value)
    return tuple(seen)


def _exact_seconds(value: object) -> Time:
    if not isinstance(value, str) or not value.strip():
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.FIELD_TYPE,
            details="a range boundary must be exact seconds text",
        )
    try:
        parsed = Time.seconds(value.strip())
    except CoreError as error:
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.FIELD_TYPE,
            details="unreadable exact seconds",
        ) from error
    if parsed < Time.zero():
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.RANGE_OUT_OF_BOUNDS,
            details="a range boundary is negative",
        )
    return parsed


def _span_text(source_range: TimeRange) -> str:
    return (
        f"{_exact_seconds_text(source_range.start)}.."
        f"{_exact_seconds_text(source_range.start + source_range.duration)}"
    )


def _range_payload(source_range: TimeRange) -> dict[str, str]:
    return {
        "start": _exact_seconds_text(source_range.start),
        "end": _exact_seconds_text(
            source_range.start + source_range.duration
        ),
    }


def _exact_seconds_text(value: Time) -> str:
    from ._ai_visual_analysis import format_exact_seconds

    return format_exact_seconds(value)


def revision_payload(
    revision: AiCandidateRevision,
) -> dict[str, object]:
    """The read-only revision request one generation message carries."""

    if not isinstance(revision, AiCandidateRevision):
        raise TypeError("revision must be an AiCandidateRevision")
    return {
        "schema": CANDIDATE_REVISION_SCHEMA,
        "revision_index": revision.revision_index,
        "max_revisions": MAX_CANDIDATE_REVISIONS,
        "candidate_id": revision.candidate_id,
        "reasons": [item.value for item in revision.reasons],
        "note": revision.note,
        "segments": [
            {
                "asset_id": asset_id,
                "source_in_seconds": _exact_seconds_text(
                    source_range.start
                ),
                "source_out_seconds": _exact_seconds_text(
                    source_range.start + source_range.duration
                ),
            }
            for asset_id, source_range in revision.segments
        ],
        "instructions": (
            "Revise ONLY the candidate above. Return the whole candidate again "
            "in the same closed schema, using only the authorized material and "
            "the same evidence rules. Fix the named problems: every cut must "
            "stay on a measured pause or the take edge and inside the "
            "authorized material; do not repeat source ranges and do not add "
            "categories, tools or notes that were not requested."
        ),
    }


def revision_payload_text(revision: AiCandidateRevision) -> str:
    """The revision block as bounded JSON text."""

    text = json.dumps(
        revision_payload(revision),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    if len(text) > MAX_EVIDENCE_TEXT_CHARACTERS:
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.TEXT_LIMIT,
            details=f"{len(text)} characters",
        )
    return text


def _stream_digest(asset: Asset, stream_ids: Sequence[str]) -> str:
    """The opaque media revision token of one authorized Asset.

    Only the persistent expected baseline and the confirmed Stream identities
    feed it, so a background ``FULL_SCAN`` that only raises the evidence level
    keeps the token and the task alive, while a replaced or relinked file, a
    changed binding or a different Stream ends it.
    """

    baseline = asset.expected_media_baseline
    parts = [
        asset.id,
        ",".join(stream_ids),
        "" if baseline is None else baseline.file_identity or "",
        "" if baseline is None else str(baseline.size_bytes),
        "" if baseline is None else str(baseline.modified_time_ns),
    ]
    return sha256("|".join(parts).encode("utf-8")).hexdigest()


def authorized_streams(
    project: Project,
    asset_ids: Sequence[str],
) -> tuple[AiEvidenceStream, ...]:
    """Resolve the readable interval of every authorized Asset of one task.

    Only an Asset with a known, confirmed video Stream and a known duration can
    be read. Anything else is left out of the authorization instead of being
    sampled with a guessed interval.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    assets = {asset.id: asset for asset in project.assets}
    resolved: list[AiEvidenceStream] = []
    for asset_id in asset_ids:
        asset = assets.get(asset_id)
        if asset is None:
            continue
        confirmed = set(asset.confirmed_stream_ids)
        video = next(
            (
                stream
                for stream in asset.streams
                if isinstance(stream, VideoStream)
                and stream.id in confirmed
                and stream.duration is not None
            ),
            None,
        )
        if video is None or video.duration is None:
            continue
        audio = next(
            (
                stream
                for stream in asset.streams
                if isinstance(stream, AudioStream)
                and stream.id in confirmed
                and stream.duration is not None
                and stream.binding is not None
                and stream.sample_rate is not None
            ),
            None,
        )
        duration = video.duration
        if audio is not None and audio.duration is not None:
            duration = min(duration, audio.duration)
        resolved.append(
            AiEvidenceStream(
                asset_id=asset.id,
                video_stream_id=video.id,
                audio_stream_id="" if audio is None else audio.id,
                source_range=TimeRange(video.presentation_offset, duration),
                media_token=_stream_digest(asset, (video.id,)
                                           + (() if audio is None else (audio.id,))),
                transcript_available=audio is not None,
            )
        )
    return tuple(resolved)


def evidence_binding(
    *,
    task_id: str,
    identity: AiCandidateIdentity,
    project: Project,
    asset_ids: Sequence[str],
    edit_rate: FrameRate,
    service: AiEvidenceService,
    categories: frozenset[AiEvidenceCategory],
    grantable: frozenset[AiEvidenceCategory],
    limits: AiEvidenceLimits | None = None,
) -> AiEvidenceBinding:
    """Freeze the follow-up authorization of one confirmed task."""

    if not isinstance(identity, AiCandidateIdentity):
        raise TypeError("identity must be an AiCandidateIdentity")
    streams = authorized_streams(project, asset_ids)
    if not streams:
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.CATEGORY_NOT_AUTHORIZED,
            details="no authorized Asset has a readable, confirmed stream",
        )
    if AiEvidenceCategory.TRANSCRIPT in grantable and not any(
        item.transcript_available for item in streams
    ):
        grantable = grantable - {AiEvidenceCategory.TRANSCRIPT}
    return AiEvidenceBinding(
        task_id=task_id,
        identity=identity,
        project_id=project.id,
        sequence_id=project.sequence.id,
        timeline_id=project.sequence.timeline_id,
        edit_rate=edit_rate,
        streams=streams,
        categories=categories,
        grantable=grantable,
        service=service,
        limits=limits or AiEvidenceLimits(),
    )


def revision_supplement(
    *, task_id: str, revision: AiCandidateRevision
) -> AiEvidenceSupplement:
    """The frozen revision evidence one generation request carries."""

    if not isinstance(revision, AiCandidateRevision):
        raise TypeError("revision must be an AiCandidateRevision")
    return AiEvidenceSupplement(
        task_id=task_id,
        round_index=0,
        payload_json=json.dumps(
            {
                "schema": CANDIDATE_REVISION_SCHEMA,
                "read_only": True,
                "revision_index": revision.revision_index,
                "max_revisions": MAX_CANDIDATE_REVISIONS,
                "revision": revision_payload(revision),
            },
            ensure_ascii=False,
            sort_keys=True,
        ),
        instructions=_REVISION_RULES,
        revision_json=revision_payload_text(revision),
    )


def evidence_supplement(
    owner: AiEvidenceFollowupOwner,
) -> AiEvidenceSupplement:
    """The frozen follow-up evidence the next request of one task carries."""

    if not isinstance(owner, AiEvidenceFollowupOwner):
        raise TypeError("owner must be an AiEvidenceFollowupOwner")
    if owner.task_id is None:
        raise AiEvidenceFollowupError(
            AiEvidenceFollowupErrorCode.CLOSED
        )
    return AiEvidenceSupplement(
        task_id=owner.task_id,
        round_index=owner.rounds_used,
        payload_json=json.dumps(
            owner.evidence_payload(), ensure_ascii=False, sort_keys=True
        ),
        instructions=owner.instructions_text(),
    )


_REVISION_RULES = (
    "\nREVISION OF THE PRESENTED CANDIDATE:\n"
    "The JSON block carries one structured revision request with the exact "
    "segments you returned before. Return the whole candidate again in the "
    "same closed schema. Fix only the named problems, keep the candidate "
    "inside the authorized material and the same evidence rules, and do not "
    "add fields, tools, notes or source ranges that were not asked for.\n"
)
