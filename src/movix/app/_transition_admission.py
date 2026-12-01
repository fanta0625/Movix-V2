"""Cancellable background proof for one transition media admission.

The owner freezes the exact Project, transition, source scope and fresh media
observation revisions that a transition admission was verified against. It
decodes the extreme handle samples on a worker thread, checks the observed file
revision before and after each decode, and delivers one terminal result. Late,
cancelled or stale work never mutates Project state.

Persistent graph validation stays in Core; fresh media facts stay in
``MediaObservationOwner``; the single Project transaction stays in
``movix.editing``. This module owns the decode-proof owner and the one
sequencer that proves a set of transitions before a write: the fresh
observation of each participating source, the source-fact check and the
extreme handle decode. Every producer (Clip paste, Direct edit) uses that same
sequencer instead of its own admission implementation.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
from pathlib import Path
from threading import Event, RLock
from typing import Callable
from uuid import uuid4

from movix.core import (
    CoreError,
    EntityId,
    ExpectedMediaBaseline,
    Project,
    Time,
    Transition,
    TransitionKind,
    absolute_element_range,
    transition_program_range,
)
from movix.editing import ProjectEditVersion
from movix.media import (
    AssetObservedMedia,
    MediaError,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationBatchSubscription,
    MediaObservationLifecycle,
    MediaObservationScope,
    PreviewFrameCache,
    PreviewVideoCancelToken,
    PreviewVideoDecodeCancelled,
    PreviewVideoSource,
    open_preview_video_session,
)

from ._transition_inspection import _cut_alignment
from ._transition_media_inspection import (
    _inspect_transition_media,
    _transition_media_request,
)

__all__ = (
    "TransitionAdmissionIdentity",
    "TransitionHandleDelivery",
    "TransitionHandleFailure",
    "TransitionHandleLifecycle",
    "TransitionHandleOwner",
    "TransitionHandleRequest",
    "TransitionHandleSubscription",
    "TransitionMediaAdmission",
    "TransitionMediaAdmissionDelivery",
    "TransitionMediaAdmissionFailure",
    "TransitionMediaAdmissionLifecycle",
    "TransitionMediaAdmissionRequest",
    "TransitionMediaAdmissionRunner",
    "TransitionMediaRevision",
    "begin_transition_media_admission",
    "prepare_transition_media_admission",
    "transition_admission_is_current",
    "transition_handle_samples",
    "transition_media_revisions",
)


class TransitionHandleLifecycle(str, Enum):
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


class TransitionHandleFailure(str, Enum):
    BINDING_MISSING = "transition_binding_missing"
    MEDIA_MISSING = "media_file_missing"
    MEDIA_OFFLINE = "media_offline"
    MEDIA_REVISION_CHANGED = "media_revision_changed"
    HANDLE_OUT_OF_RANGE = "transition_handle_out_of_range"
    DECODE_UNAVAILABLE = "transition_decode_unavailable"
    DECODE_FAILED = "transition_decode_failed"
    WORKER_FAILED = "transition_worker_failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class TransitionMediaRevision:
    """One fresh observation identity carried into handle verification."""

    asset_id: str
    observation_revision: int
    evidence_id: str | None
    evidence_set_id: str
    baseline: ExpectedMediaBaseline

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if (
            isinstance(self.observation_revision, bool)
            or not isinstance(self.observation_revision, int)
            or self.observation_revision < 0
        ):
            raise ValueError("observation_revision must be non-negative")
        if self.evidence_id is not None and (
            not isinstance(self.evidence_id, str) or not self.evidence_id
        ):
            raise ValueError("evidence_id must be a non-empty string or None")
        if not isinstance(self.evidence_set_id, str) or not self.evidence_set_id:
            raise ValueError("evidence_set_id must be a non-empty string")
        if not isinstance(self.baseline, ExpectedMediaBaseline):
            raise TypeError("baseline must be an ExpectedMediaBaseline")

    @property
    def signature(self) -> tuple[str, int, str | None, str]:
        return (
            self.asset_id,
            self.observation_revision,
            self.evidence_id,
            self.evidence_set_id,
        )


@dataclass(frozen=True, slots=True)
class TransitionAdmissionIdentity:
    """The exact request identity rechecked immediately before commit."""

    project_id: str
    project_revision: int
    scope: MediaObservationScope
    transition: Transition
    media: tuple[TransitionMediaRevision, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.project_id, str) or not self.project_id:
            raise ValueError("project_id must be a non-empty string")
        if self.project_revision < 0:
            raise ValueError("project_revision must be non-negative")
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        if not isinstance(self.transition, Transition):
            raise TypeError("transition must be a Transition")
        if not isinstance(self.media, tuple) or not all(
            isinstance(value, TransitionMediaRevision) for value in self.media
        ):
            raise TypeError("media must contain TransitionMediaRevision values")

    @property
    def digest(self) -> str:
        payload = repr(
            (
                self.project_id,
                self.project_revision,
                self.scope,
                self.transition,
                tuple(value.signature for value in self.media),
            )
        ).encode("utf-8")
        return sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class TransitionHandleRequest:
    scope: MediaObservationScope
    expected: ProjectEditVersion
    transition: Transition
    project: Project
    media: tuple[TransitionMediaRevision, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        if not isinstance(self.transition, Transition):
            raise TypeError("transition must be a Transition")
        if not isinstance(self.project, Project):
            raise TypeError("project must be a Project")
        if not isinstance(self.media, tuple) or not self.media:
            raise TypeError("media must be a non-empty tuple")
        asset_ids = tuple(value.asset_id for value in self.media)
        if len(asset_ids) != len(set(asset_ids)):
            raise ValueError("media revisions must be unique per Asset")
        if self.expected.project_revision != self.scope.project_revision:
            raise ValueError("scope and expected Project revisions must match")

    @property
    def identity(self) -> TransitionAdmissionIdentity:
        return TransitionAdmissionIdentity(
            project_id=self.project.id,
            project_revision=self.expected.project_revision,
            scope=self.scope,
            transition=self.transition,
            media=tuple(sorted(self.media, key=lambda value: value.asset_id)),
        )


@dataclass(frozen=True, slots=True)
class TransitionHandleSubscription:
    subscription_id: str
    request: TransitionHandleRequest

    def __post_init__(self) -> None:
        if not isinstance(self.subscription_id, str) or not self.subscription_id:
            raise ValueError("subscription_id must be non-empty")
        if not isinstance(self.request, TransitionHandleRequest):
            raise TypeError("request must be a TransitionHandleRequest")


@dataclass(frozen=True, slots=True)
class TransitionHandleSample:
    asset_id: str
    stream_id: str
    clip_id: str
    side: str
    source_time: Time


@dataclass(frozen=True, slots=True)
class TransitionHandleDelivery:
    subscription_id: str
    request: TransitionHandleRequest
    lifecycle: TransitionHandleLifecycle
    samples: tuple[TransitionHandleSample, ...] = ()
    failure: TransitionHandleFailure | None = None
    failure_message: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.subscription_id, str) or not self.subscription_id:
            raise ValueError("subscription_id must be non-empty")
        if not isinstance(self.request, TransitionHandleRequest):
            raise TypeError("request must be a TransitionHandleRequest")
        if not isinstance(self.lifecycle, TransitionHandleLifecycle):
            raise TypeError("lifecycle must be a TransitionHandleLifecycle")
        if not isinstance(self.samples, tuple) or not all(
            isinstance(value, TransitionHandleSample) for value in self.samples
        ):
            raise TypeError("samples must contain TransitionHandleSample values")
        if self.lifecycle is TransitionHandleLifecycle.READY:
            if self.failure is not None or not self.samples:
                raise ValueError("ready delivery requires samples and no failure")
        elif self.lifecycle is TransitionHandleLifecycle.FAILED:
            if self.failure is None:
                raise ValueError("failed delivery requires a failure")
        elif self.failure is not None and self.failure not in (
            TransitionHandleFailure.CANCELLED,
            TransitionHandleFailure.STALE,
            TransitionHandleFailure.CLOSED,
        ):
            raise ValueError(
                "cancelled/stale/closed delivery may carry only its terminal failure"
            )

    @property
    def identity(self) -> TransitionAdmissionIdentity:
        return self.request.identity


def _frame_duration(project: Project) -> Time:
    return project.sequence.program_settings.edit_rate.frame_duration


def transition_handle_samples(
    project: Project,
    transition: Transition,
) -> tuple[TransitionHandleSample, ...]:
    """Return the exact extreme handle samples a transition must decode."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(transition, Transition):
        raise TypeError("transition must be a Transition")
    rate = project.sequence.program_settings.edit_rate
    frame = rate.frame_duration
    timeline = project.timeline
    samples: list[TransitionHandleSample] = []
    if transition.kind is TransitionKind.CROSS_DISSOLVE:
        assert transition.right_clip_id is not None
        left = timeline.get_clip(transition.left_clip_id)
        right = timeline.get_clip(transition.right_clip_id)
        left_video = left.video_elements[0]
        right_video = right.video_elements[0]
        left_absolute = absolute_element_range(left, left_video)
        right_absolute = absolute_element_range(right, right_video)
        transition_range = transition_program_range(project, transition)
        left_time = left_video.source_range.start + left.source_offset_at(
            transition_range.end - frame - left_absolute.start
        )
        right_time = right_video.source_range.start + right.source_offset_at(
            transition_range.start - right_absolute.start
        )
        samples.extend((
            TransitionHandleSample(
                left_video.asset_id,
                left_video.stream_id,
                left.id,
                "left",
                left_time,
            ),
            TransitionHandleSample(
                right_video.asset_id,
                right_video.stream_id,
                right.id,
                "right",
                right_time,
            ),
        ))
        return tuple(samples)
    clip = timeline.get_clip(transition.left_clip_id)
    video = clip.video_elements[0]
    absolute = absolute_element_range(clip, video)
    transition_range = transition_program_range(project, transition)
    if transition.kind is TransitionKind.FADE_FROM_COLOR:
        source_time = video.source_range.start + clip.source_offset_at(
            transition_range.start - absolute.start
        )
    else:
        source_time = video.source_range.start + clip.source_offset_at(
            transition_range.end - frame - absolute.start
        )
    return (
        TransitionHandleSample(
            video.asset_id,
            video.stream_id,
            clip.id,
            "fade",
            source_time,
        ),
    )


def transition_admission_is_current(
    project: Project,
    identity: TransitionAdmissionIdentity,
) -> bool:
    """Recheck a frozen admission identity against the current Project/media.

    This is the cheap commit-boundary check: the exact transition source
    mapping is resolved again and every carried observation baseline must
    still match the file. It never mutates Project or history.
    """

    if not isinstance(project, Project):
        return False
    if not isinstance(identity, TransitionAdmissionIdentity):
        return False
    if project.id != identity.project_id:
        return False
    if identity.scope.project_id != project.id:
        return False
    try:
        samples = transition_handle_samples(project, identity.transition)
        for sample in samples:
            _verify_media_revision(project, identity.media, sample)
    except (CoreError, OSError, KeyError, ValueError):
        return False
    return True


def _verify_media_revision(
    project: Project,
    media: tuple[TransitionMediaRevision, ...],
    sample: TransitionHandleSample,
) -> None:
    revisions = {value.asset_id: value for value in media}
    revision = revisions.get(sample.asset_id)
    if revision is None:
        raise ValueError("missing media revision")
    asset = project.get_asset(sample.asset_id)
    path = Path(asset.semantic_media_target.normalized_absolute_path)
    stat = path.stat()
    baseline = revision.baseline
    if (
        stat.st_size != baseline.size_bytes
        or stat.st_mtime_ns != baseline.modified_time_ns
    ):
        raise ValueError("media revision changed")


@dataclass(slots=True)
class _Entry:
    subscription: TransitionHandleSubscription
    cancellation: Event
    continuation: Callable[[TransitionHandleDelivery], None]
    cancel_token: PreviewVideoCancelToken | None = None
    future: Future[None] | None = None
    terminal: bool = False


class TransitionHandleOwner:
    """The Workspace's one cancellable handle-decode worker."""

    def __init__(
        self,
        *,
        max_workers: int = 2,
        frame_cache: PreviewFrameCache | None = None,
    ) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int):
            raise TypeError("max_workers must be an integer")
        if not 1 <= max_workers <= 4:
            raise ValueError("max_workers must be between 1 and 4")
        if frame_cache is not None and not isinstance(
            frame_cache, PreviewFrameCache
        ):
            raise TypeError(
                "frame_cache must be a PreviewFrameCache or None"
            )
        # Handle verification re-decodes the same exact source frames whenever
        # a transition is re-confirmed. The cache is revision-bound runtime
        # state: it is never written to the Project and never read by Export.
        self._owns_frame_cache = frame_cache is None
        self._frame_cache = frame_cache or PreviewFrameCache()
        self._lock = RLock()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="movix-transition-handles",
        )
        self._entries: dict[str, _Entry] = {}
        self._running = 0
        self._idle = Event()
        self._idle.set()
        self._closed = False

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._entries)

    @property
    def running_count(self) -> int:
        """Worker callbacks still inside the decode boundary."""

        with self._lock:
            return self._running

    def wait_until_idle(self, timeout_seconds: float = 5.0) -> bool:
        """Wait for every accepted worker to leave the decode boundary."""

        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or timeout_seconds < 0
        ):
            raise ValueError("timeout_seconds must be non-negative")
        return self._idle.wait(timeout_seconds)

    def submit(
        self,
        request: TransitionHandleRequest,
        continuation: Callable[[TransitionHandleDelivery], None],
    ) -> TransitionHandleSubscription:
        if not isinstance(request, TransitionHandleRequest):
            raise TypeError("request must be a TransitionHandleRequest")
        if not callable(continuation):
            raise TypeError("continuation must be callable")
        subscription = TransitionHandleSubscription(
            f"transition-handle-{uuid4().hex}", request,
        )
        token_error: Exception | None = None
        with self._lock:
            if self._closed:
                raise RuntimeError("TransitionHandleOwner is closed")
            try:
                cancel_token = PreviewVideoCancelToken()
            except Exception as error:
                cancel_token = None
                token_error = error
            if token_error is None:
                entry = _Entry(
                    subscription, Event(), continuation, cancel_token,
                )
                self._entries[subscription.subscription_id] = entry
                self._running += 1
                self._idle.clear()
                try:
                    entry.future = self._executor.submit(
                        self._run_and_finish, entry
                    )
                except BaseException:
                    self._release_running_locked()
                    self._entries.pop(subscription.subscription_id, None)
                    raise
        if token_error is not None:
            delivery = TransitionHandleDelivery(
                subscription.subscription_id,
                request,
                TransitionHandleLifecycle.FAILED,
                failure=TransitionHandleFailure.WORKER_FAILED,
                failure_message=(
                    "The native cancel token is unavailable; handle "
                    "verification did not start."
                ),
            )
            try:
                continuation(delivery)
            except BaseException:
                pass
        return subscription

    def cancel(self, subscription: TransitionHandleSubscription) -> bool:
        return self._terminate(
            subscription, TransitionHandleLifecycle.CANCELLED
        )

    def mark_stale(self, subscription: TransitionHandleSubscription) -> bool:
        return self._terminate(subscription, TransitionHandleLifecycle.STALE)

    def _terminate(
        self,
        subscription: TransitionHandleSubscription,
        lifecycle: TransitionHandleLifecycle,
    ) -> bool:
        if not isinstance(subscription, TransitionHandleSubscription):
            raise TypeError("subscription must be a TransitionHandleSubscription")
        continuation: Callable[[TransitionHandleDelivery], None] | None = None
        delivery: TransitionHandleDelivery | None = None
        with self._lock:
            entry = self._entries.get(subscription.subscription_id)
            if (
                entry is None
                or entry.subscription != subscription
                or entry.terminal
            ):
                return False
            entry.terminal = True
            entry.cancellation.set()
            if entry.cancel_token is not None:
                entry.cancel_token.cancel()
            if entry.future is not None and entry.future.cancel():
                self._release_running_locked()
            del self._entries[subscription.subscription_id]
            continuation = entry.continuation
            failure = (
                TransitionHandleFailure.CANCELLED
                if lifecycle is TransitionHandleLifecycle.CANCELLED
                else TransitionHandleFailure.STALE
                if lifecycle is TransitionHandleLifecycle.STALE
                else TransitionHandleFailure.CLOSED
            )
            delivery = TransitionHandleDelivery(
                subscription.subscription_id,
                subscription.request,
                lifecycle,
                failure=failure,
                failure_message=lifecycle.value,
            )
        if continuation is not None and delivery is not None:
            continuation(delivery)
        return True

    def _run_and_finish(self, entry: _Entry) -> None:
        request = entry.subscription.request
        samples: tuple[TransitionHandleSample, ...] = ()
        delivery: TransitionHandleDelivery
        try:
            samples = transition_handle_samples(
                request.project, request.transition
            )
            for sample in samples:
                if entry.cancellation.is_set():
                    raise PreviewVideoDecodeCancelled()
                self._require_revision(request, sample)
                asset = request.project.get_asset(sample.asset_id)
                stream = asset.get_stream(sample.stream_id)
                binding = stream.binding
                if binding is None:
                    raise _TransitionHandleError(
                        TransitionHandleFailure.BINDING_MISSING,
                        "The transition source has no confirmed binding",
                    )
                media_revision = next(
                    (
                        revision
                        for revision in request.media
                        if revision.asset_id == sample.asset_id
                    ),
                    None,
                )
                try:
                    session = open_preview_video_session(
                        PreviewVideoSource(
                            Path(asset.semantic_media_target.normalized_absolute_path),
                            binding,
                        ),
                        cancel_token=entry.cancel_token,
                        frame_cache=self._frame_cache,
                        media_revision=(
                            None
                            if media_revision is None
                            else _handle_cache_revision(media_revision)
                        ),
                    )
                except MediaError as error:
                    raise _TransitionHandleError(
                        _failure_from_media_code(error.code),
                        error.message,
                    ) from error
                try:
                    if sample.source_time < Time.zero():
                        raise _TransitionHandleError(
                            TransitionHandleFailure.HANDLE_OUT_OF_RANGE,
                            "The required handle precedes the source start",
                        )
                    if (
                        stream.duration is not None
                        and sample.source_time >= stream.duration
                    ):
                        raise _TransitionHandleError(
                            TransitionHandleFailure.HANDLE_OUT_OF_RANGE,
                            "The required handle exceeds the source duration",
                        )
                    session.decode_at(
                        sample.source_time,
                        generation=0,
                        cancelled=lambda: (
                            entry.cancellation.is_set()
                            or (
                                entry.cancel_token is not None
                                and entry.cancel_token.cancelled
                            )
                        ),
                    )
                except PreviewVideoDecodeCancelled:
                    raise
                except MediaError as error:
                    raise _TransitionHandleError(
                        _failure_from_media_code(error.code),
                        error.message,
                    ) from error
                finally:
                    session.close()
                self._require_revision(request, sample)
            if entry.cancellation.is_set():
                raise PreviewVideoDecodeCancelled()
            delivery = TransitionHandleDelivery(
                entry.subscription.subscription_id,
                request,
                TransitionHandleLifecycle.READY,
                samples=samples,
            )
        except PreviewVideoDecodeCancelled:
            delivery = TransitionHandleDelivery(
                entry.subscription.subscription_id,
                request,
                TransitionHandleLifecycle.CANCELLED,
                failure=TransitionHandleFailure.CANCELLED,
                failure_message="cancelled",
            )
        except _TransitionHandleError as error:
            delivery = TransitionHandleDelivery(
                entry.subscription.subscription_id,
                request,
                TransitionHandleLifecycle.FAILED,
                samples=samples,
                failure=error.failure,
                failure_message=error.message,
            )
        except BaseException as error:  # noqa: BLE001 - boundary normalization
            delivery = TransitionHandleDelivery(
                entry.subscription.subscription_id,
                request,
                TransitionHandleLifecycle.FAILED,
                samples=samples,
                failure=TransitionHandleFailure.WORKER_FAILED,
                failure_message=str(error) or "transition handle worker failed",
            )
        try:
            self._finish(entry, delivery)
        finally:
            with self._lock:
                self._release_running_locked()

    def _finish(
        self,
        entry: _Entry,
        delivery: TransitionHandleDelivery,
    ) -> None:
        continuation: Callable[[TransitionHandleDelivery], None] | None = None
        with self._lock:
            current = self._entries.get(entry.subscription.subscription_id)
            if current is not entry or entry.terminal:
                return
            entry.terminal = True
            del self._entries[entry.subscription.subscription_id]
            continuation = entry.continuation
        if continuation is not None:
            try:
                continuation(delivery)
            except BaseException:
                return

    def _require_revision(
        self,
        request: TransitionHandleRequest,
        sample: TransitionHandleSample,
    ) -> None:
        try:
            _verify_media_revision(request.project, request.media, sample)
        except OSError as error:
            raise _TransitionHandleError(
                TransitionHandleFailure.MEDIA_MISSING,
                "The handle source disappeared during verification",
            ) from error
        except (CoreError, KeyError, ValueError) as error:
            raise _TransitionHandleError(
                TransitionHandleFailure.MEDIA_REVISION_CHANGED,
                "The handle source changed after the fresh observation",
            ) from error

    def _release_running_locked(self) -> None:
        self._running = max(0, self._running - 1)
        if self._running == 0:
            self._idle.set()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            entries = tuple(self._entries.values())
            self._entries.clear()
            for entry in entries:
                entry.terminal = True
                entry.cancellation.set()
                if entry.cancel_token is not None:
                    entry.cancel_token.cancel()
                if entry.future is not None and entry.future.cancel():
                    self._release_running_locked()
        self._executor.shutdown(wait=False, cancel_futures=True)
        if self._owns_frame_cache:
            self._frame_cache.close()


def _handle_cache_revision(revision: TransitionMediaRevision) -> str:
    """Exact media revision token one handle frame is bound to."""

    return f"{revision.signature!r}|{revision.baseline!r}"


class _TransitionHandleError(Exception):
    def __init__(
        self,
        failure: TransitionHandleFailure,
        message: str,
    ) -> None:
        super().__init__(message)
        self.failure = failure
        self.message = message


def _failure_from_media_code(code: str) -> TransitionHandleFailure:
    if code == "media_file_missing":
        return TransitionHandleFailure.MEDIA_MISSING
    if code in {
        "media_access_denied",
        "media_not_file",
        "media_target_not_addressable",
    }:
        return TransitionHandleFailure.MEDIA_OFFLINE
    if code in {"media_binding_kind_mismatch", "media_binding_missing"}:
        return TransitionHandleFailure.BINDING_MISSING
    return TransitionHandleFailure.DECODE_UNAVAILABLE


# ---------------------------------------------------------------------------
# Fresh observation + handle proof, sequenced once for every producer
# ---------------------------------------------------------------------------


class TransitionMediaAdmissionLifecycle(str, Enum):
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


class TransitionMediaAdmissionFailure(str, Enum):
    """Typed reasons one transition media admission stops before any commit."""

    OBSERVATION_FAILED = "transition_admission_observation_failed"
    HANDLE_FAILED = "transition_admission_handle_failed"
    WORKER_UNAVAILABLE = "transition_admission_worker_unavailable"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class TransitionMediaAdmissionRequest:
    """One frozen candidate graph and the proof every transition needs.

    ``candidate`` is the exact Project value the pending write would publish,
    and each observation request covers the sources of one transition in
    ``transitions``. Resolving the source mapping from that candidate is what
    makes the proven handle frames the same frames the commit will play.
    """

    scope: MediaObservationScope
    expected: ProjectEditVersion
    candidate: Project
    transitions: tuple[Transition, ...]
    observations: tuple[MediaObservationBatchRequest, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        if not isinstance(self.candidate, Project):
            raise TypeError("candidate must be a Project")
        transitions = tuple(self.transitions)
        if any(not isinstance(item, Transition) for item in transitions):
            raise TypeError("transitions must contain Transition values")
        ids = [item.id for item in transitions]
        if len(ids) != len(set(ids)):
            raise ValueError("transitions must be unique by identity")
        observations = tuple(self.observations)
        if any(
            not isinstance(item, MediaObservationBatchRequest)
            for item in observations
        ):
            raise TypeError("observations must be batch requests")
        if len(observations) != len(transitions):
            raise ValueError("observations must cover every transition")
        if self.candidate.id != self.expected.project_id:
            raise ValueError("candidate must belong to the expected Project")
        if (
            self.scope.project_id != self.expected.project_id
            or self.scope.project_revision != self.expected.project_revision
            or self.scope.session_id != self.expected.session_id
        ):
            raise ValueError(
                "scope and expected version must describe one tab"
            )
        object.__setattr__(self, "observations", observations)

    @property
    def digest(self) -> str:
        payload = repr(
            (
                self.expected,
                self.scope,
                self.candidate.id,
                tuple(item.id for item in self.transitions),
            )
        ).encode("utf-8")
        return sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class TransitionMediaAdmission:
    """Delivered evidence that a frozen candidate may commit its transitions.

    ``media`` carries the fresh observation identity each handle proof used and
    ``transitions`` one ``TransitionAdmissionIdentity`` per transition, in the
    request's order. An identity is resolvable only against the exact candidate
    graph the commit will publish.
    """

    media: tuple[TransitionMediaRevision, ...]
    transitions: tuple[TransitionAdmissionIdentity, ...]

    def __post_init__(self) -> None:
        media = tuple(self.media)
        if any(
            not isinstance(item, TransitionMediaRevision) for item in media
        ):
            raise TypeError(
                "media must contain TransitionMediaRevision values"
            )
        transitions = tuple(self.transitions)
        if any(
            not isinstance(item, TransitionAdmissionIdentity)
            for item in transitions
        ):
            raise TypeError("transitions must contain admission identities")
        object.__setattr__(self, "media", media)
        object.__setattr__(self, "transitions", transitions)


@dataclass(frozen=True, slots=True)
class TransitionMediaAdmissionDelivery:
    """One immutable admission result for one frozen request."""

    subscription_id: str
    request: TransitionMediaAdmissionRequest
    lifecycle: TransitionMediaAdmissionLifecycle
    admission: TransitionMediaAdmission | None = None
    failure: TransitionMediaAdmissionFailure | None = None
    failure_detail: str | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.subscription_id, str)
            or not self.subscription_id
        ):
            raise ValueError("subscription_id must be a non-empty string")
        if not isinstance(self.request, TransitionMediaAdmissionRequest):
            raise TypeError(
                "request must be a TransitionMediaAdmissionRequest"
            )
        if not isinstance(self.lifecycle, TransitionMediaAdmissionLifecycle):
            raise TypeError(
                "lifecycle must be a TransitionMediaAdmissionLifecycle"
            )
        if self.lifecycle is TransitionMediaAdmissionLifecycle.READY:
            if self.admission is None or self.failure is not None:
                raise ValueError("ready delivery requires an admission")
            return
        if self.admission is not None or self.failure is None:
            raise ValueError("non-ready delivery requires a typed failure")


@dataclass(frozen=True, slots=True)
class TransitionMediaAdmissionRunner:
    """Handle of one in-flight admission (identity + cancel token)."""

    subscription_id: str
    request: TransitionMediaAdmissionRequest
    _cancel: Callable[[], bool] = field(repr=False, compare=False)

    def cancel(self) -> bool:
        """Cancel this admission; a cancelled admission never commits."""

        return self._cancel()


def transition_media_revisions(
    delivery: MediaObservationBatchDelivery,
) -> tuple[TransitionMediaRevision, ...] | None:
    """Exact fresh media identity of one READY observation batch.

    Returns None when any member carries no observed media, so an incomplete
    delivery can never be used as admission evidence.
    """

    revisions: list[TransitionMediaRevision] = []
    for member in delivery.members:
        result = member.result
        if not isinstance(result, AssetObservedMedia):
            return None
        revisions.append(
            TransitionMediaRevision(
                member.request.asset_id,
                member.revision,
                member.evidence_id,
                member.evidence_set_id,
                result.revision_signature,
            )
        )
    return tuple(sorted(revisions, key=lambda value: value.asset_id))


def _transition_clip_ids(transition: Transition) -> tuple[EntityId, ...]:
    """Clip identities the transition binds, in inspector check order."""

    if transition.kind is TransitionKind.CROSS_DISSOLVE:
        assert transition.right_clip_id is not None
        return (transition.left_clip_id, transition.right_clip_id)
    return (transition.left_clip_id,)


def prepare_transition_media_admission(
    candidate: Project,
    transitions: tuple[Transition, ...],
    *,
    scope: MediaObservationScope,
    expected: ProjectEditVersion,
) -> TransitionMediaAdmissionRequest:
    """Freeze the proof work for every transition of one candidate graph.

    Raises ``ValueError`` when a transition no longer resolves a participating
    video cut in ``candidate``; the caller refuses the whole write then.
    """

    if not isinstance(candidate, Project):
        raise TypeError("candidate must be a Project")
    if not isinstance(scope, MediaObservationScope):
        raise TypeError("scope must be a MediaObservationScope")
    if not isinstance(expected, ProjectEditVersion):
        raise TypeError("expected must be a ProjectEditVersion")
    observations = tuple(
        _transition_media_request(
            candidate,
            _transition_clip_ids(transition),
            scope,
            kind=transition.kind,
        )
        for transition in transitions
    )
    return TransitionMediaAdmissionRequest(
        scope, expected, candidate, tuple(transitions), observations
    )

_OBSERVATION_DELIVERY = "observation"
_HANDLE_DELIVERY = "handle"


class _TransitionMediaAdmissionSequencer:
    """Sequences the existing observation and handle owners for one request."""

    def __init__(
        self,
        *,
        observation_owner: object,
        handle_owner: TransitionHandleOwner,
        request: TransitionMediaAdmissionRequest,
        continuation: Callable[[TransitionMediaAdmissionDelivery], None],
    ) -> None:
        self._observation_owner = observation_owner
        self._handle_owner = handle_owner
        self._continuation = continuation
        self._lock = RLock()
        self._terminal = False
        self._index = 0
        # One owner call at a time may be in flight. The owners can deliver a
        # terminal result synchronously from inside submit()/subscribe_batch
        # (a failed native cancel token is the concrete case), which would run
        # the next step before its subscription is registered and drop the
        # result. Such deliveries are queued and replayed as soon as the call
        # returned and the subscription is stored.
        self._calling = 0
        self._deferred: list[tuple[str, object]] = []
        self._media: list[TransitionMediaRevision] = []
        self._identities: list[TransitionAdmissionIdentity] = []
        self._observation_subscription: (
            MediaObservationBatchSubscription | None
        ) = None
        self._handle_subscription: TransitionHandleSubscription | None = None
        self.runner = TransitionMediaAdmissionRunner(
            f"transition-media-admission-{uuid4().hex}",
            request,
            _cancel=self.cancel,
        )

    @property
    def request(self) -> TransitionMediaAdmissionRequest:
        return self.runner.request

    def start(self) -> None:
        self._start_next()

    def cancel(self) -> bool:
        return self._terminate(TransitionMediaAdmissionLifecycle.STALE)

    def close(self) -> bool:
        return self._terminate(TransitionMediaAdmissionLifecycle.CLOSED)

    def _terminate(self, lifecycle: TransitionMediaAdmissionLifecycle) -> bool:
        with self._lock:
            if self._terminal:
                return False
            self._terminal = True
            observation_subscription = self._observation_subscription
            handle_subscription = self._handle_subscription
            self._observation_subscription = None
            self._handle_subscription = None
            failure = (
                TransitionMediaAdmissionFailure.CANCELLED
                if lifecycle is TransitionMediaAdmissionLifecycle.CANCELLED
                else TransitionMediaAdmissionFailure.CLOSED
                if lifecycle is TransitionMediaAdmissionLifecycle.CLOSED
                else TransitionMediaAdmissionFailure.STALE
            )
            delivery = TransitionMediaAdmissionDelivery(
                self.runner.subscription_id,
                self.runner.request,
                lifecycle,
                failure=failure,
                failure_detail=lifecycle.value,
            )
        self._retire(observation_subscription, handle_subscription)
        self._deliver(delivery)
        return True

    def _deliver(self, delivery: TransitionMediaAdmissionDelivery) -> None:
        try:
            self._continuation(delivery)
        except BaseException:
            return

    def _retire(
        self,
        observation_subscription: MediaObservationBatchSubscription | None,
        handle_subscription: TransitionHandleSubscription | None,
    ) -> None:
        if observation_subscription is not None:
            self._retire_batch(observation_subscription)
        if handle_subscription is not None:
            self._retire_handle(handle_subscription)

    def _retire_batch(
        self,
        subscription: MediaObservationBatchSubscription,
    ) -> None:
        try:
            self._observation_owner.mark_batch_stale(subscription)
        except Exception:
            pass

    def _retire_handle(
        self,
        subscription: TransitionHandleSubscription,
    ) -> None:
        try:
            self._handle_owner.mark_stale(subscription)
        except Exception:
            pass

    def _fail(
        self,
        failure: TransitionMediaAdmissionFailure,
        detail: str | None = None,
    ) -> None:
        with self._lock:
            if self._terminal:
                return
            self._terminal = True
            observation_subscription = self._observation_subscription
            handle_subscription = self._handle_subscription
            self._observation_subscription = None
            self._handle_subscription = None
            delivery = TransitionMediaAdmissionDelivery(
                self.runner.subscription_id,
                self.runner.request,
                TransitionMediaAdmissionLifecycle.FAILED,
                failure=failure,
                failure_detail=detail,
            )
        self._retire(observation_subscription, handle_subscription)
        self._deliver(delivery)

    def _start_next(self) -> None:
        """Advance to the next transition, or publish the READY result."""

        with self._lock:
            if self._terminal:
                return
            request = self.runner.request
            index = self._index
            transitions = request.transitions
            ready: TransitionMediaAdmissionDelivery | None = None
            observation_request = None
            if index >= len(transitions):
                self._terminal = True
                media = tuple(
                    sorted(
                        {
                            value.signature: value
                            for value in self._media
                        }.values(),
                        key=lambda value: value.asset_id,
                    )
                )
                ready = TransitionMediaAdmissionDelivery(
                    self.runner.subscription_id,
                    request,
                    TransitionMediaAdmissionLifecycle.READY,
                    admission=TransitionMediaAdmission(
                        media,
                        tuple(self._identities),
                    ),
                )
            else:
                observation_request = request.observations[index]
        if ready is not None:
            self._deliver(ready)
            return
        self._subscribe_observation(observation_request)

    def _subscribe_observation(
        self,
        observation_request: MediaObservationBatchRequest,
    ) -> None:
        """Subscribe one fresh observation batch and register its handle."""

        with self._lock:
            if self._terminal:
                return
            self._calling += 1
        try:
            subscription = self._observation_owner.subscribe_batch(
                observation_request,
                self._on_observation,
            )
        except Exception:
            with self._lock:
                self._calling -= 1
            self._fail(
                TransitionMediaAdmissionFailure.WORKER_UNAVAILABLE,
                "observation",
            )
            self._drain_deferred()
            return
        with self._lock:
            self._calling -= 1
            retire: MediaObservationBatchSubscription | None = None
            if self._terminal:
                retire = subscription
            else:
                self._observation_subscription = subscription
        if retire is not None:
            self._retire_batch(retire)
        self._drain_deferred()

    def _submit_handle(self, handle_request: TransitionHandleRequest) -> None:
        """Submit one handle proof and register its subscription."""

        with self._lock:
            if self._terminal:
                return
            self._calling += 1
        try:
            subscription = self._handle_owner.submit(
                handle_request,
                self._on_handle,
            )
        except Exception:
            with self._lock:
                self._calling -= 1
            self._fail(
                TransitionMediaAdmissionFailure.WORKER_UNAVAILABLE, "handle"
            )
            self._drain_deferred()
            return
        with self._lock:
            self._calling -= 1
            retire: TransitionHandleSubscription | None = None
            if self._terminal:
                retire = subscription
            else:
                self._handle_subscription = subscription
        if retire is not None:
            self._retire_handle(retire)
        self._drain_deferred()

    def _accept_delivery(self, kind: str, delivery: object) -> bool:
        """True when a callback may run now, False when it was deferred."""

        with self._lock:
            if self._calling == 0:
                return True
            if self._terminal:
                return False
            self._deferred.append((kind, delivery))
        return False

    def _drain_deferred(self) -> None:
        """Replay deliveries that arrived while an owner call was running."""

        while True:
            with self._lock:
                if self._calling or self._terminal or not self._deferred:
                    return
                kind, delivery = self._deferred.pop(0)
            if kind == _OBSERVATION_DELIVERY:
                self._on_observation(delivery)
            else:
                self._on_handle(delivery)

    def _on_observation(self, delivery: object) -> None:
        if not self._accept_delivery(_OBSERVATION_DELIVERY, delivery):
            return
        with self._lock:
            if self._terminal:
                return
            subscription = self._observation_subscription
            if (
                subscription is None
                or not isinstance(delivery, MediaObservationBatchDelivery)
                or delivery.subscription_id != subscription.subscription_id
                or delivery.request != subscription.request
            ):
                return
            self._observation_subscription = None
            request = self.runner.request
            transition = request.transitions[self._index]
        if delivery.lifecycle is not MediaObservationLifecycle.READY:
            self._fail(
                TransitionMediaAdmissionFailure.OBSERVATION_FAILED,
                delivery.lifecycle.value,
            )
            return
        inspection = _inspect_transition_media(
            request.candidate,
            _transition_clip_ids(transition),
            transition.duration_frames,
            _cut_alignment(transition.alignment),
            scope=request.scope,
            delivery=delivery,
            kind=transition.kind,
        )
        if inspection.reason is not None:
            self._fail(
                TransitionMediaAdmissionFailure.OBSERVATION_FAILED,
                inspection.reason,
            )
            return
        media = transition_media_revisions(delivery)
        if media is None:
            self._fail(
                TransitionMediaAdmissionFailure.OBSERVATION_FAILED,
                "evidence_incomplete",
            )
            return
        with self._lock:
            if self._terminal:
                return
            self._media.extend(media)
        try:
            handle_request = TransitionHandleRequest(
                request.scope,
                request.expected,
                transition,
                request.candidate,
                media,
            )
        except Exception:
            self._fail(
                TransitionMediaAdmissionFailure.WORKER_UNAVAILABLE, "handle"
            )
            return
        self._submit_handle(handle_request)

    def _on_handle(self, delivery: object) -> None:
        if not self._accept_delivery(_HANDLE_DELIVERY, delivery):
            return
        with self._lock:
            if self._terminal:
                return
            subscription = self._handle_subscription
            if (
                subscription is None
                or not isinstance(delivery, TransitionHandleDelivery)
                or delivery.subscription_id != subscription.subscription_id
                or delivery.request != subscription.request
            ):
                return
            self._handle_subscription = None
        if delivery.lifecycle is TransitionHandleLifecycle.READY:
            with self._lock:
                if self._terminal:
                    return
                self._identities.append(delivery.identity)
                self._index += 1
            self._start_next()
            return
        if delivery.lifecycle is TransitionHandleLifecycle.CANCELLED:
            self._terminate(TransitionMediaAdmissionLifecycle.CANCELLED)
            return
        if delivery.lifecycle is TransitionHandleLifecycle.STALE:
            self._terminate(TransitionMediaAdmissionLifecycle.STALE)
            return
        if delivery.lifecycle is TransitionHandleLifecycle.CLOSED:
            self._terminate(TransitionMediaAdmissionLifecycle.CLOSED)
            return
        failure = delivery.failure
        self._fail(
            TransitionMediaAdmissionFailure.HANDLE_FAILED,
            (
                TransitionHandleFailure.WORKER_FAILED.value
                if failure is None
                else failure.value
            ),
        )


def begin_transition_media_admission(
    *,
    observation_owner: object,
    handle_owner: TransitionHandleOwner,
    request: TransitionMediaAdmissionRequest,
    continuation: Callable[[TransitionMediaAdmissionDelivery], None],
) -> TransitionMediaAdmissionRunner:
    """Start the fresh-media and handle-decode admission for one candidate.

    The continuation receives exactly one terminal delivery, including when an
    existing owner reports its failure synchronously from inside ``submit`` or
    ``subscribe_batch``; such a delivery is replayed once the subscription is
    registered, never dropped and never retried.
    """

    if not isinstance(request, TransitionMediaAdmissionRequest):
        raise TypeError("request must be a TransitionMediaAdmissionRequest")
    if not isinstance(handle_owner, TransitionHandleOwner):
        raise TypeError("handle_owner must be a TransitionHandleOwner")
    if not callable(continuation):
        raise TypeError("continuation must be callable")
    sequencer = _TransitionMediaAdmissionSequencer(
        observation_owner=observation_owner,
        handle_owner=handle_owner,
        request=request,
        continuation=continuation,
    )
    sequencer.start()
    return sequencer.runner
