from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import time
try:
    from PySide6.QtCore import QObject, QTimer, Qt, Signal, Slot
    from PySide6.QtGui import QImage
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Timeline viewer."
        ) from error
    raise

from movix.app.media_observation_planning import (
    _TimelineMediaObservationPlan,
    _build_timeline_media_observation_plan,
    _classify_timeline_media_against_asset,
)
from movix.app.proxy_policy import ProxyPolicyOwner
from movix.app.runtime_decode_source import decode_stream_facts
from movix.media.proxy_policy import ProxyMode
from movix.core import (
    AudioStream,
    CoreError,
    VideoStream,
    Project,
    Time,
)
from movix.core._sampling import resolve_element_video_sample
from movix.media import (
    AssetObservedMedia,
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaSampleLifecycle,
    TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION,
    TIMELINE_WAVEFORM_IMPLEMENTATION_REVISION,
    TimelineFilmstripOwner,
    TimelineFilmstripSampleArtifact,
    TimelineFilmstripSampleDelivery,
    TimelineFilmstripSampleIdentity,
    TimelineFilmstripSampleQuality,
    TimelineFilmstripSamplePriority,
    TimelineFilmstripSampleRequest,
    TimelineFilmstripSampleSubscription,
    TimelineFilmstripStreamFacts,
    TimelineWaveformChunkArtifact,
    TimelineWaveformChunkDelivery,
    TimelineWaveformChunkIdentity,
    TimelineWaveformChunkRequest,
    TimelineWaveformChunkSubscription,
    TimelineWaveformOwner,
    WAVEFORM_BASE_BUCKET_SAMPLES,
    WAVEFORM_CHUNK_BUCKETS,
    WAVEFORM_CHUNK_SAMPLES,
)
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineFilmstripCell,
    _TimelineFilmstripPlan,
    _TimelineFilmstripSample,
    _TimelineFilmstripVisual,
    _TimelineRenderEnvelope,
    _TimelineResourceVisual,
    _TimelineWaveformCell,
    _TimelineWaveformLane,
    _TimelineWaveformPlan,
    _TimelineWaveformSample,
    _TimelineWaveformVisual,
    _make_timeline_resource_visual,
)


def _is_timeline_project(value: object) -> bool:
    """Whether the Timeline resource runtime can consume this Project model.

    Both models expose ``id``/``sequence``/``timeline``/``get_asset``; the
    composite Project supplies per-element sampling through
    :func:`resolve_element_video_sample`.
    """

    return isinstance(value, Project)


@dataclass(frozen=True, slots=True)
class _TimelineResourceAcceptanceGate:
    """Private identity gate for one exact Timeline batch subscription."""

    generation: int
    plan: _TimelineMediaObservationPlan
    subscription_id: str


@dataclass(frozen=True, slots=True)
class _TimelineAcceptedEvidence:
    """Private owner evidence retained only for the accepted visual envelope."""

    evidence_set_id: str
    revision: int
    members: tuple[tuple[str, str, str | None, int], ...]


class _TimelineResourceSignals(QObject):
    delivery = Signal(object)
    filmstrip_delivery = Signal(object)
    filmstrip_capacity = Signal()
    waveform_delivery = Signal(object)
    waveform_capacity = Signal()


# Bounded ""recently shown"" filmstrip image memory. It keeps frames that the
# user has just seen (or scrolled past) available for the neighbouring-cell
# temporary fill, including across a zoom that re-derives the whole grid, without
# growing with the timeline. Bytes are Qt image pixels only; the provider/texture
# copy is bounded by the visible plan and never outlives it.
_FILMSTRIP_RECENT_MAX_ENTRIES = 96
_FILMSTRIP_RECENT_MAX_BYTES = 24 * 1024 * 1024

# Bounded recovery for Timeline filmstrip capacity backpressure.
_FILMSTRIP_RETRY_DELAY_MS = 250
_FILMSTRIP_MAX_RETRY_ATTEMPTS = 8

# Rapid viewport changes (the smooth follow pan, wheel scroll) are coalesced so
# the expensive visible-sample re-plan runs once on the settled viewport
# instead of on every intermediate offset.  The interval spans several follow
# steps (16 ms each) while staying imperceptible after a manual scroll stops.
_VIEWPORT_PLAN_COALESCE_MS = 48


class _WorkspaceTimelineResourceRuntime(QObject):
    """Per-label Timeline consumer of the Workspace media observation owner."""

    def __init__(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project: Project,
        project_revision: int,
        session: object,
        render_owner: object,
        render_view: object,
        observation_owner: MediaObservationOwner,
        filmstrip_owner: TimelineFilmstripOwner,
        waveform_owner: TimelineWaveformOwner | None = None,
        proxy_policy: ProxyPolicyOwner | None = None,
        parent: object,
    ) -> None:
        super().__init__(parent)
        if not _is_timeline_project(project):
            raise TypeError("project must be a Project")
        if not isinstance(observation_owner, MediaObservationOwner):
            raise TypeError("observation_owner must be a MediaObservationOwner")
        if not isinstance(filmstrip_owner, TimelineFilmstripOwner):
            raise TypeError("filmstrip_owner must be a TimelineFilmstripOwner")
        if waveform_owner is not None and not isinstance(
            waveform_owner, TimelineWaveformOwner
        ):
            raise TypeError("waveform_owner must be a TimelineWaveformOwner")
        if proxy_policy is not None and not isinstance(
            proxy_policy, ProxyPolicyOwner
        ):
            raise TypeError("proxy_policy must be a ProxyPolicyOwner")
        self._owned_waveform_owner = (
            None if waveform_owner is not None else TimelineWaveformOwner()
        )
        if waveform_owner is None:
            waveform_owner = self._owned_waveform_owner
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._project = project
        self._sequence_id = project.sequence.id
        self._timeline_id = project.sequence.timeline_id
        self._project_revision = _revision(project_revision, "project_revision")
        self._session = session
        self._render_owner = render_owner
        self._render_view = render_view
        self._observation_owner = observation_owner
        self._filmstrip_owner = filmstrip_owner
        self._proxy_policy = proxy_policy
        self._proxy_policy_listener = None
        if proxy_policy is not None:
            self._proxy_policy_listener = self._proxy_policy_changed
            proxy_policy.add_listener(self._proxy_policy_listener)
        self._waveform_owner = waveform_owner
        self._signals = _TimelineResourceSignals(self)
        self._signals.delivery.connect(
            self._accept_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.filmstrip_delivery.connect(
            self._accept_filmstrip_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.filmstrip_capacity.connect(
            self._on_filmstrip_capacity,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.waveform_delivery.connect(
            self._accept_waveform_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.waveform_capacity.connect(
            self._on_waveform_capacity,
            Qt.ConnectionType.QueuedConnection,
        )
        self._closed = False
        self._active = False
        self._viewport_plan_pending = False
        self._viewport_plan_scheduled = False
        self._filmstrip_last_plan_time = 0.0
        self._generation = 0
        self._plan: _TimelineMediaObservationPlan | None = None
        self._subscription: MediaObservationBatchSubscription | None = None
        self._gate: _TimelineResourceAcceptanceGate | None = None
        self._accepted_evidence: _TimelineAcceptedEvidence | None = None
        self._accepted_media: dict[
            str, tuple[AssetObservedMedia, int]
        ] = {}
        self._filmstrip_generation = 0
        self._filmstrip_requests: dict[
            str, TimelineFilmstripSampleRequest
        ] = {}
        self._filmstrip_subscriptions: dict[
            str, TimelineFilmstripSampleSubscription
        ] = {}
        self._filmstrip_images: dict[str, QImage] = {}
        self._filmstrip_states: dict[str, str] = {}
        # Quality grade of the currently accepted temporary image, so a
        # neighbour reuse and a decoded sync picture are never confused. Exact
        # pixels always classify as "ready" and carry no grade.
        self._filmstrip_qualities: dict[str, str] = {}
        # The accepted image a temporary cell was borrowed from, so a temporary
        # picture is always traceable to the exact sample it actually shows.
        self._filmstrip_origins: dict[str, str] = {}
        # The planned source step each accepted token was sampled at. It bounds
        # how far one temporary image may stand in for another cell: an image
        # planned for a wide cell may cover the adjacent cells of a narrower
        # zoom grid, never more than its own planned cell width.
        self._filmstrip_token_steps: dict[str, Fraction] = {}
        # Bounded "recently shown" images (identity + pixels) used as temporary
        # fill sources across plan changes (scroll and zoom).
        self._filmstrip_recent: OrderedDict[
            str, tuple[TimelineFilmstripSampleIdentity, QImage, int]
        ] = OrderedDict()
        self._filmstrip_recent_bytes = 0
        # Per-plan visible cell metadata (identity and neighbour tolerance),
        # used for the synchronous temporary fill. Keyed by the cell's
        # projection sample key.
        self._filmstrip_plan_meta: dict[
            str, tuple[TimelineFilmstripSampleIdentity, Time | None]
        ] = {}
        self._filmstrip_prefetch_requests: dict[
            str, TimelineFilmstripSampleRequest
        ] = {}
        self._filmstrip_prefetch_lead = 2
        self._filmstrip_prefetch_trail = 2
        self._filmstrip_prefetch_sign = 0
        self._filmstrip_prefetch_state: tuple[
            object, object, float
        ] | None = None
        self._filmstrip_identity_token: tuple[object, ...] | None = None
        self._filmstrip_identities: dict[
            tuple[str, str], TimelineFilmstripSampleIdentity | None
        ] = {}
        self._filmstrip_publish_pending = False
        self._filmstrip_suspended = False
        self._filmstrip_retry_scheduled = False
        self._filmstrip_retry_attempts = 0
        self._observation_delivery_retry_attempts = 0
        self._filmstrip_desired_signature: tuple[str, ...] | None = None
        self._capacity_listener_token: str | None = None
        self._waveform_generation = 0
        self._waveform_requests: dict[
            str, TimelineWaveformChunkRequest
        ] = {}
        self._waveform_subscriptions: dict[
            str, TimelineWaveformChunkSubscription
        ] = {}
        self._waveform_artifacts: dict[
            str, TimelineWaveformChunkArtifact
        ] = {}
        self._waveform_failed: set[str] = set()
        # Per-chunk availability epoch. A cell's aggregate is a pure function of
        # the peak data of the chunks covering it, so a cell result may only be
        # reused while every covering chunk has the same availability state it
        # had when the cell was aggregated. The token already identifies the
        # peak data itself, so one epoch per token is exact and needs no
        # revision-wide invalidation.
        self._waveform_chunk_epochs: dict[str, int] = {}
        self._waveform_chunk_epoch = 0
        self._waveform_plan_signature: tuple[str, ...] | None = None
        self._waveform_ready_inputs: tuple[object, ...] | None = None
        self._waveform_ready_visuals: tuple[_TimelineWaveformVisual, ...] = ()
        self._waveform_ready_unresolved = False
        self._waveform_cell_context: tuple[object, ...] | None = None
        self._waveform_cell_results: dict[
            tuple[object, ...],
            tuple[
                _TimelineWaveformCell, tuple[str, float, float],
                dict[str, TimelineWaveformChunkRequest],
                tuple[int, ...],
            ],
        ] = {}
        self._waveform_publish_pending = False
        self._waveform_suspended = False
        self._waveform_retry_scheduled = False
        self._waveform_retry_attempts = 0
        self._waveform_capacity_listener_token: str | None = None
        self._start(project, self._project_revision)
        # Registered after the initial subscription so a failing start cannot
        # leave a dangling listener on the shared owner.
        self._capacity_listener_token = (
            self._filmstrip_owner.add_capacity_listener(
                self._signals.filmstrip_capacity.emit
            )
        )
        self._waveform_capacity_listener_token = (
            self._waveform_owner.add_capacity_listener(
                self._signals.waveform_capacity.emit
            )
        )
        # The first viewport can be published immediately before this runtime
        # is constructed during direct project launch. Re-plan once after the
        # event loop has settled so that startup does not depend on a later
        # resize or scroll to create visible filmstrip requests.
        QTimer.singleShot(250, self._plan_filmstrip)

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def is_active(self) -> bool:
        return self._active and not self._closed

    @property
    def plan(self) -> _TimelineMediaObservationPlan | None:
        return self._plan

    @property
    def subscription(self) -> MediaObservationBatchSubscription | None:
        return self._subscription

    @property
    def accepted_evidence(self) -> _TimelineAcceptedEvidence | None:
        return self._accepted_evidence

    @property
    def resource_visuals(self) -> tuple[_TimelineResourceVisual, ...]:
        envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(envelope, _TimelineRenderEnvelope):
            return ()
        return envelope.snapshot.resource_visuals

    @property
    def filmstrip_visuals(self) -> tuple[_TimelineFilmstripVisual, ...]:
        envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(envelope, _TimelineRenderEnvelope):
            return ()
        return envelope.snapshot.filmstrip_visuals

    def filmstrip_snapshot(self) -> tuple[tuple[str, str], ...]:
        """Return one (token, state) pair per currently accepted sample."""

        return tuple(
            sorted(
                (token, self._filmstrip_states.get(token, "ready"))
                for token in self._filmstrip_images
            )
        )

    @property
    def waveform_visuals(self) -> tuple[_TimelineWaveformVisual, ...]:
        envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(envelope, _TimelineRenderEnvelope):
            return ()
        return envelope.snapshot.waveform_visuals

    def waveform_snapshot(self) -> tuple[tuple[str, int, int], ...]:
        """Return (card key, ready cell count, total cell count) per card."""

        return tuple(
            sorted(
                (
                    visual.card_visual_key,
                    sum(
                        1
                        for sample in visual.samples
                        if sample.state == "ready"
                    ),
                    len(visual.samples),
                )
                for visual in self.waveform_visuals
            )
        )

    @property
    def waveform_artifact_count(self) -> int:
        return len(self._waveform_artifacts)

    def on_viewport_changed(self) -> None:
        """Re-plan visible derived samples for one accepted viewport now."""

        if self._closed or not self._active:
            return
        self._viewport_plan_pending = False
        self._run_viewport_plan()

    def _proxy_mode_for(self, asset_id: str) -> ProxyMode:
        """Session proxy mode this label selected for one Asset."""

        policy = self._proxy_policy
        if policy is None:
            return ProxyMode.AUTO
        return policy.mode_for(self._tab_id, asset_id)

    def _proxy_modes_for_plan(self) -> dict[str, ProxyMode]:
        """Session proxy modes of the Assets one plan may reference.

        A plan asks per cell/prefetch entry; resolving the small map once keeps
        the planning step as cheap as it was before the policy existed.
        """

        policy = self._proxy_policy
        if policy is None:
            return {}
        return {
            asset.id: policy.mode_for(self._tab_id, asset.id)
            for asset in self._project.assets
        }

    def _plan_proxy_mode(
        self,
        modes: dict[str, ProxyMode],
        asset_id: str,
    ) -> ProxyMode:
        return modes.get(asset_id, ProxyMode.AUTO)

    def _proxy_policy_changed(self, change: object) -> None:
        """Drop cached filmstrip requests of an Asset whose mode changed.

        The proxy mode is part of the physical decode-source decision, so a
        cached request object of the previous mode must never be re-subscribed.
        Accepted pixels stay on screen; the next plan resolves the new mode.
        """

        scope = getattr(change, "scope", None)
        asset_id = getattr(change, "asset_id", None)
        if self._closed or scope != self._tab_id or not asset_id:
            return
        self._forget_filmstrip_requests(asset_id)
        if self._active:
            self.on_viewport_changed_coalesced()

    def _forget_filmstrip_requests(self, asset_id: str) -> None:
        for store in (
            self._filmstrip_requests,
            self._filmstrip_prefetch_requests,
        ):
            for token, request in tuple(store.items()):
                if request.identity.asset_id == asset_id:
                    store.pop(token, None)

    def on_viewport_changed_coalesced(self) -> None:
        """Throttle the visible-sample re-plan to a settled viewport.

        A smooth follow pan or a wheel scroll publishes many intermediate
        offsets; planning each one would re-subscribe and re-decode samples
        that scroll straight back out. This is a *throttle*, not a debounce: the
        first change in a window schedules exactly one plan, and later changes
        only update the pending viewport. A continuous stream therefore always
        plans at least once per interval (a debounce would starve forever when
        events arrive just faster than the interval) while still running at
        most one full re-plan per interval.
        """

        if self._closed or not self._active:
            return
        self._viewport_plan_pending = True
        if self._viewport_plan_scheduled:
            return
        elapsed_ms = (
            time.monotonic() - self._filmstrip_last_plan_time
        ) * 1000.0
        if elapsed_ms >= _VIEWPORT_PLAN_COALESCE_MS:
            # Leading edge: the first change after a pause plans in this turn so
            # the leaf never paints the intermediate all-pending frame that a
            # zoom grid change produces.
            self.flush_viewport_plan()
            return
        self._viewport_plan_scheduled = True
        QTimer.singleShot(
            _VIEWPORT_PLAN_COALESCE_MS,
            self._flush_coalesced_viewport_plan,
        )

    def flush_viewport_plan(self) -> None:
        """Run any pending coalesced viewport plan immediately."""

        if not self._viewport_plan_pending:
            return
        self._viewport_plan_pending = False
        if self._closed or not self._active:
            return
        self._run_viewport_plan()

    @Slot()
    def _flush_coalesced_viewport_plan(self) -> None:
        self._viewport_plan_scheduled = False
        if not self._viewport_plan_pending:
            return
        self._viewport_plan_pending = False
        if self._closed or not self._active:
            return
        self._run_viewport_plan()

    def _run_viewport_plan(self) -> None:
        """Plan visible derived samples for the latest accepted viewport."""

        self._filmstrip_last_plan_time = time.monotonic()
        self._plan_filmstrip()
        self._plan_waveform()

    def suspend_filmstrip(self) -> None:
        """Pause derived filmstrip/waveform work during a pointer gesture.

        Foreground Timeline interaction takes priority over rebuildable
        samples, so an active move/trim/blade cancels in-flight work without
        dropping already accepted pixels/peaks; resume re-plans the visible
        cells.
        """

        if self._closed:
            return
        if not self._filmstrip_suspended:
            self._filmstrip_suspended = True
            self._filmstrip_retry_scheduled = False
            subscriptions = tuple(self._filmstrip_subscriptions.values())
            self._filmstrip_subscriptions.clear()
            for subscription in subscriptions:
                self._filmstrip_owner.mark_stale(subscription)
        if not self._waveform_suspended:
            self._waveform_suspended = True
            self._waveform_retry_scheduled = False
            waveform_subscriptions = tuple(
                self._waveform_subscriptions.values()
            )
            self._waveform_subscriptions.clear()
            for subscription in waveform_subscriptions:
                self._waveform_owner.mark_stale(subscription)

    def resume_filmstrip(self) -> None:
        if self._closed:
            return
        if not self._filmstrip_suspended and not self._waveform_suspended:
            return
        self._filmstrip_suspended = False
        self._filmstrip_retry_attempts = 0
        self._waveform_suspended = False
        self._waveform_retry_attempts = 0
        if self._active:
            self._plan_filmstrip()
            self._plan_waveform()

    def refresh_project(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Timeline resource runtime is closed")
        if not _is_timeline_project(project):
            raise TypeError("project must be a Project")
        # A Project edit re-establishes acceptance (subscription revoked and
        # re-started) but must not unconditionally drop images/peaks whose full
        # sample identity is still valid. Retained derived data is re-published
        # immediately so unchanged Clips never fall back to pending.
        self.revoke(stale=True, keep_images=True)
        if project.id != self._project.id:
            raise ValueError("Timeline resource Project identity cannot change")
        if (
            project.sequence.id != self._sequence_id
            or project.sequence.timeline_id != self._timeline_id
        ):
            raise ValueError("Timeline resource Sequence identity cannot change")
        self._project = project
        self._project_revision = _revision(project_revision, "project_revision")
        self._start(project, self._project_revision)
        self._plan_filmstrip()
        self._plan_waveform()

    def activate(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Timeline resource runtime is closed")
        if not _is_timeline_project(project):
            raise TypeError("project must be a Project")
        if (
            project.id != self._project.id
            or project.sequence.id != self._sequence_id
            or project.sequence.timeline_id != self._timeline_id
        ):
            self.revoke(stale=True)
            raise ValueError("Timeline resource identity cannot change")
        if self._active:
            return
        self._project = project
        self._project_revision = _revision(project_revision, "project_revision")
        self._start(project, self._project_revision)
        # A reactivated tab must never keep the previous activation's ``ready``
        # visuals whose provider images were dropped on revoke. Re-plan the
        # visible cells now so the leaf shows honest pending placeholders until
        # the fresh observation delivery arrives and fills them progressively.
        self._plan_filmstrip()
        self._plan_waveform()

    def revoke(self, *, stale: bool = True, keep_images: bool = False) -> None:
        if self._closed and not self._active:
            return
        self._generation += 1
        self._active = False
        self._viewport_plan_pending = False
        self._viewport_plan_scheduled = False
        subscription = self._subscription
        self._subscription = None
        self._gate = None
        self._accepted_evidence = None
        self._cancel_filmstrip(stale=stale, keep_images=keep_images)
        self._cancel_waveform(stale=stale, keep_data=keep_images)
        if subscription is None:
            return
        if stale:
            self._observation_owner.mark_batch_stale(subscription)
        else:
            self._observation_owner.cancel_batch(subscription)

    def close(self) -> None:
        if self._closed:
            return
        self.revoke(stale=False)
        # The warm filmstrip decoders this tab caused are its own codec working
        # set (codec thread-frame pool plus pending/previous frames), so they
        # must not outlive it in a count-bounded workspace pool.
        self._filmstrip_owner.close_tab(self._tab_id)
        if self._capacity_listener_token is not None:
            self._filmstrip_owner.remove_capacity_listener(
                self._capacity_listener_token
            )
            self._capacity_listener_token = None
        if self._waveform_capacity_listener_token is not None:
            self._waveform_owner.remove_capacity_listener(
                self._waveform_capacity_listener_token
            )
            self._waveform_capacity_listener_token = None
        owned_waveform_owner = self._owned_waveform_owner
        if owned_waveform_owner is not None:
            self._owned_waveform_owner = None
            owned_waveform_owner.close()
        self._closed = True
        self._plan = None

    def _cancel_filmstrip(self, *, stale: bool, keep_images: bool) -> None:
        self._filmstrip_generation += 1
        self._filmstrip_publish_pending = False
        self._filmstrip_suspended = False
        self._filmstrip_retry_scheduled = False
        self._filmstrip_retry_attempts = 0
        self._filmstrip_desired_signature = None
        self._filmstrip_identity_token = None
        self._filmstrip_identities.clear()
        subscriptions = tuple(self._filmstrip_subscriptions.values())
        self._filmstrip_subscriptions.clear()
        self._filmstrip_requests.clear()
        self._filmstrip_prefetch_requests.clear()
        if not keep_images:
            self._accepted_media.clear()
            self._filmstrip_images.clear()
            self._filmstrip_states.clear()
            self._filmstrip_qualities.clear()
            self._filmstrip_origins.clear()
            self._filmstrip_recent.clear()
            self._filmstrip_recent_bytes = 0
        for subscription in subscriptions:
            if stale:
                self._filmstrip_owner.mark_stale(subscription)
            else:
                self._filmstrip_owner.cancel(subscription)
        render_view = self._render_view
        clear_images = getattr(render_view, "_set_filmstrip_images", None)
        if callable(clear_images):
            # Only the retained token set is kept; the provider is told the
            # exact live set below, so a keep_images revoke publishes first.
            clear_images({
                (token + "-preview"
                 if self._filmstrip_states.get(token) == "preview" else token):
                image
                for token, image in self._filmstrip_images.items()
            } if keep_images else {})

    def _cancel_waveform(self, *, stale: bool, keep_data: bool) -> None:
        self._waveform_generation += 1
        self._waveform_publish_pending = False
        self._waveform_suspended = False
        self._waveform_retry_scheduled = False
        self._waveform_retry_attempts = 0
        self._waveform_plan_signature = None
        self._waveform_ready_inputs = None
        self._waveform_ready_visuals = ()
        self._waveform_ready_unresolved = False
        self._waveform_cell_context = None
        self._waveform_cell_results.clear()
        self._waveform_chunk_epochs.clear()
        subscriptions = tuple(self._waveform_subscriptions.values())
        self._waveform_subscriptions.clear()
        self._waveform_requests.clear()
        if not keep_data:
            self._waveform_artifacts.clear()
            self._waveform_failed.clear()
        for subscription in subscriptions:
            if stale:
                self._waveform_owner.mark_stale(subscription)
            else:
                self._waveform_owner.cancel(subscription)

    def _start(
        self,
        project: Project,
        project_revision: int,
    ) -> None:
        self._generation += 1
        generation = self._generation
        context = self._session._observe_source_context()
        plan = _build_timeline_media_observation_plan(
            project,
            session_id=self._session_id,
            project_revision=project_revision,
            tab_id=self._tab_id,
            runtime_id=self._runtime_id,
            runtime_generation=self._runtime_generation,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )
        self._plan = plan
        self._active = True
        self._accepted_evidence = None
        self._reset_pending_visuals()
        try:
            subscription = self._observation_owner.subscribe_batch(
                plan.request,
                self._signals.delivery.emit,
            )
        except BaseException:
            self._active = False
            self._plan = None
            raise
        if (
            self._closed
            or not self._active
            or generation != self._generation
        ):
            self._observation_owner.mark_batch_stale(subscription)
            return
        self._subscription = subscription
        self._gate = _TimelineResourceAcceptanceGate(
            generation=generation,
            plan=plan,
            subscription_id=subscription.subscription_id,
        )
        self._observation_delivery_retry_attempts = 0

    @Slot(object)
    def _accept_delivery(self, delivery: object) -> None:
        gate = self._gate
        subscription = self._subscription
        if gate is None or subscription is None:
            return
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        if delivery.subscription_id != gate.subscription_id:
            return
        if delivery.request != gate.plan.request:
            return
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return
        if delivery.revision is None or gate.generation != self._generation:
            return
        if not self._current_scope_matches(gate):
            self.revoke(stale=True)
            return
        try:
            members = self._validated_members(delivery, gate.plan)
            visuals, accepted_media = self._resource_visuals_for_delivery(
                gate.plan,
                members,
            )
            evidence = _TimelineAcceptedEvidence(
                evidence_set_id=delivery.evidence_set_id,
                revision=delivery.revision,
                members=tuple(
                    (
                        member.request.asset_id,
                        member.evidence_set_id,
                        member.evidence_id,
                        member.revision,
                    )
                    for member in delivery.members
                ),
            )
        except (TypeError, ValueError, KeyError):
            return
        owner_envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(owner_envelope, _TimelineRenderEnvelope):
            # The formal launcher can deliver media observation before the
            # QQuick Timeline has published its first render envelope. Keep
            # the gate alive and retry after renderer startup instead of
            # losing the one-shot delivery and leaving filmstrip pending
            # forever. The delay avoids an event-loop retry storm, while the
            # active/gate checks above make the retry harmless after teardown.
            QTimer.singleShot(
                50,
                lambda value=delivery: self._accept_delivery(value),
            )
            return
        accepted = self._render_owner.publish_resource_visuals(
            visuals,
            expected_renderer_epoch=self._render_owner.renderer_epoch,
            expected_render_generation=self._render_owner.render_generation,
        )
        if accepted is None:
            return
        if not self._render_view._set_render_envelope(accepted):
            return
        self._subscription = None
        self._gate = None
        self._observation_delivery_retry_attempts = 0
        self._accepted_evidence = evidence
        self._accepted_media = accepted_media
        self._plan_filmstrip()
        self._plan_waveform()

    def _current_scope_matches(
        self,
        gate: _TimelineResourceAcceptanceGate,
    ) -> bool:
        scope = gate.plan.scope
        if (
            gate.plan.sequence_id != self._sequence_id
            or gate.plan.timeline_id != self._timeline_id
        ):
            return False
        try:
            context = self._session._observe_source_context()
            if (
                context.session_id != scope.session_id
                or context.source_context_id != scope.source_context_id
                or context.source_context_revision
                != scope.source_context_revision
            ):
                return False
            observe = getattr(self._session, "observe", None)
            if not callable(observe):
                return True
            current = observe()
            state = current.state
            current_project = current.project
            if not _is_timeline_project(current_project):
                return False
            if (
                state.session_id != scope.session_id
                or state.project_id != scope.project_id
                or state.sequence_id != gate.plan.sequence_id
                or state.project_revision != scope.project_revision
                or current_project.id != scope.project_id
                or current_project.sequence.id != gate.plan.sequence_id
                or current_project.sequence.timeline_id != gate.plan.timeline_id
            ):
                return False
            current_plan = _build_timeline_media_observation_plan(
                current_project,
                session_id=scope.session_id,
                project_revision=scope.project_revision,
                tab_id=scope.tab_id,
                runtime_id=scope.runtime_id,
                runtime_generation=scope.runtime_generation,
                source_context_id=scope.source_context_id,
                source_context_revision=scope.source_context_revision,
            )
        except Exception:
            return False
        return (
            current_plan.sequence_id == gate.plan.sequence_id
            and current_plan.timeline_id == gate.plan.timeline_id
            and current_plan.clip_asset_ids == gate.plan.clip_asset_ids
            and current_plan.clip_bindings == gate.plan.clip_bindings
            and current_plan.request == gate.plan.request
        )

    @staticmethod
    def _validated_members(
        delivery: MediaObservationBatchDelivery,
        plan: _TimelineMediaObservationPlan,
    ) -> dict[str, object]:
        expected_asset_ids = plan.asset_ids
        members = delivery.members
        if tuple(member.request.asset_id for member in members) != expected_asset_ids:
            raise ValueError("Timeline batch members do not cover exact Assets")
        if tuple(member.request for member in members) != plan.request.requests:
            raise ValueError("Timeline member request is not the planned request")
        for member in members:
            if member.request.scope != plan.scope:
                raise ValueError("Timeline member scope is stale")
            if not member.evidence_set_id or member.revision < 0:
                raise ValueError("Timeline member evidence is invalid")
        return {member.request.asset_id: member for member in members}

    def _resource_visuals_for_delivery(
        self,
        plan: _TimelineMediaObservationPlan,
        members: dict[str, object],
    ) -> tuple[
        tuple[_TimelineResourceVisual, ...],
        dict[str, tuple[AssetObservedMedia, int]],
    ]:
        projection = getattr(self._render_owner, "projection", None)
        if projection is None:
            raise ValueError("Timeline render projection is unavailable")
        by_visual_key: dict[str, _TimelineResourceVisual] = {}
        accepted_media: dict[str, tuple[AssetObservedMedia, int]] = {}
        for clip_binding in plan.clip_bindings:
            visual_key = projection._resolve_visual_key(clip_binding.clip_id)
            member = members.get(clip_binding.asset_id)
            if member is None:
                raise ValueError("Timeline delivery is missing a planned Asset")
            if member.request.asset_id != clip_binding.asset_id:
                raise ValueError("Timeline delivery Asset identity is stale")
            asset = self._project.get_asset(clip_binding.asset_id)
            classification = _classify_timeline_media_against_asset(
                asset_baseline=asset.expected_media_baseline,
                observation=member.result,
                failure=member.failure,
                expected_asset_id=clip_binding.asset_id,
                expected_binding=clip_binding.binding,
                asset_validation=asset.validation.state,
            )
            existing_visual = by_visual_key.get(visual_key)
            if (
                existing_visual is None
                or existing_visual.token not in {"match", "unverified"}
                or classification.token not in {"match", "unverified"}
            ):
                by_visual_key[visual_key] = _make_timeline_resource_visual(
                    visual_key,
                    token=classification.token,
                    status_text=classification.status_text,
                )
            if classification.token in {"match", "unverified"} and isinstance(
                member.result, AssetObservedMedia
            ):
                accepted_media[clip_binding.asset_id] = (
                    member.result,
                    member.revision,
                )
        return (
            tuple(
                by_visual_key[visual.visual_key]
                for visual in projection.snapshot.resource_visuals
            ),
            accepted_media,
        )

    def _plan_filmstrip(self) -> None:
        """Plan visible samples, reconcile work and publish leaf visuals.

        Publication is synchronous with the accepted viewport/project change
        so the leaf never observes an intermediate all-pending frame: any
        sample that survives the reconcile keeps its token, and only genuinely
        missing cells become pending until their work completes.
        """

        if self._closed or not self._active or self._filmstrip_suspended:
            return
        self._reconcile_accepted_media()
        self._refresh_filmstrip_prefetch_budget()
        desired, visuals, unresolved = self._reconcile_filmstrip()
        self._publish_filmstrip_visuals(visuals)
        if unresolved:
            self._schedule_filmstrip_retry()

    def _reconcile_accepted_media(self) -> None:
        """Re-check retained observation evidence against the current Project.

        Acceptance is re-established on every Project edit, so the evidence a
        retained image was decoded from must still classify as usable for the
        *current* Asset baseline/binding. Media that changed (Replace/Relink/
        Reselect or a changed file) drops its retained images here, so stale
        pixels can never masquerade as a fresh sample.
        """

        plan = self._plan
        if plan is None or not self._accepted_media:
            return
        bindings = {binding.asset_id: binding.binding for binding in plan.clip_bindings}
        for asset_id in tuple(self._accepted_media):
            observation, _revision = self._accepted_media[asset_id]
            try:
                asset = self._project.get_asset(asset_id)
                classification = _classify_timeline_media_against_asset(
                    asset_baseline=asset.expected_media_baseline,
                    observation=observation,
                    failure=None,
                    expected_asset_id=asset_id,
                    expected_binding=bindings.get(asset_id),
                    asset_validation=asset.validation.state,
                )
            except (CoreError, KeyError, TypeError, ValueError):
                classification = None
            if classification is not None and classification.token in {
                "match",
                "unverified",
            }:
                continue
            del self._accepted_media[asset_id]
            self._drop_recent_filmstrip_images(asset_id)

    def _reconcile_filmstrip(
        self,
    ) -> tuple[
        dict[str, TimelineFilmstripSampleRequest],
        tuple[_TimelineFilmstripVisual, ...],
        bool,
    ]:
        """Reconcile the owner index with the current visible plan.

        Returns the authoritative desired request map, the leaf visuals for
        that plan, and whether a desired sample is still unresolved (not
        ready, not permanently failed and not currently subscribed).
        """

        visible, visuals, prefetch = self._filmstrip_plan_state()
        if self._has_unresolved(visible):
            # Prefetch is opportunistic background work: while the accepted
            # viewport still owes a visible cell, it must not hold decoder
            # capacity or subscriptions. The margin is (re)subscribed by the
            # plan that finds the viewport filled.
            prefetch = {}
        desired = dict(visible)
        desired.update(prefetch)
        signature = tuple(sorted(visible))
        if signature != self._filmstrip_desired_signature:
            self._filmstrip_desired_signature = signature
            self._filmstrip_retry_attempts = 0
        keep = set(desired)
        self._filmstrip_images = {
            token: image
            for token, image in self._filmstrip_images.items()
            if token in keep
        }
        self._filmstrip_states = {
            token: state
            for token, state in self._filmstrip_states.items()
            if token in keep
        }
        self._filmstrip_qualities = {
            token: quality
            for token, quality in self._filmstrip_qualities.items()
            if token in keep
        }
        self._filmstrip_origins = {
            token: origin
            for token, origin in self._filmstrip_origins.items()
            if token in keep
        }
        # Synchronous fill: a cell that still has no picture borrows the nearest
        # accepted sample of the same card/source group when it is at most one
        # planned cell away. This is a pure in-memory reference to pixels that
        # are already accepted for this plan, so scrolling and zooming keep the
        # strip continuous with no decode latency; the exact refinement that is
        # already subscribed replaces it in place.
        self._fill_neighbour_placeholders()
        for token in tuple(self._filmstrip_subscriptions):
            if token in keep:
                continue
            subscription = self._filmstrip_subscriptions.pop(token)
            self._filmstrip_requests.pop(token, None)
            self._filmstrip_prefetch_requests.pop(token, None)
            self._filmstrip_owner.mark_stale(subscription)
        # A subscription is only reusable while its exact request still is the
        # desired one. A cell that was prefetched (accurate, background
        # priority) and then becomes visible must be re-subscribed with its
        # visible request; otherwise its deliveries would be rejected forever
        # and the cell would stay blank for the whole time it is on screen.
        stale_requests = [
            token
            for token, subscription in self._filmstrip_subscriptions.items()
            if token in desired
            and subscription.request != desired[token]
        ]
        for token in stale_requests:
            subscription = self._filmstrip_subscriptions.pop(token)
            self._filmstrip_owner.mark_stale(subscription)
        self._filmstrip_requests = dict(visible)
        self._filmstrip_prefetch_requests = dict(prefetch)
        new_tokens = [
            token
            for token in desired
            if token not in self._filmstrip_subscriptions
            and self._filmstrip_states.get(token) != "ready"
            and self._filmstrip_states.get(token) != "failed"
        ]
        if new_tokens:
            new_requests = tuple(
                desired[token] for token in new_tokens
            )
            subscriptions = self._filmstrip_owner.subscribe_batch(
                new_requests,
                self._signals.filmstrip_delivery.emit,
            )
            # Bind by the identity each subscription carries, never by
            # positional zip: cached and queued samples can complete in a
            # different order than the request list.
            for subscription in subscriptions:
                token = _filmstrip_token(subscription.request.identity)
                if token not in desired:
                    continue
                self._filmstrip_subscriptions[token] = subscription
        return visible, visuals, self._has_unresolved(visible)

    @Slot()
    def _on_filmstrip_capacity(self) -> None:
        """Owner signalled that a work or execution slot freed.

        Capacity release is new information, so it grants a fresh retry budget
        and re-plans even after the bounded retry window was exhausted.
        """

        if self._closed or not self._active or self._filmstrip_suspended:
            return
        if not self._has_unresolved(self._filmstrip_requests):
            return
        self._filmstrip_retry_attempts = 0
        self._plan_filmstrip()

    def _has_unresolved(
        self,
        desired: dict[str, TimelineFilmstripSampleRequest],
    ) -> bool:
        return any(
            token not in self._filmstrip_subscriptions
            and self._filmstrip_states.get(token) != "ready"
            and self._filmstrip_states.get(token) != "failed"
            for token in desired
        )

    def _schedule_filmstrip_retry(self) -> None:
        """Bounded, cancellable recovery for capacity backpressure.

        A queue-full or transient failure must not need another user scroll to
        recover, but retries must never busy-loop: attempts are capped per
        plan and reset on new plan identities or on real progress.
        """

        if (
            self._closed
            or not self._active
            or self._filmstrip_suspended
            or self._filmstrip_retry_scheduled
            or self._filmstrip_retry_attempts >= _FILMSTRIP_MAX_RETRY_ATTEMPTS
        ):
            return
        self._filmstrip_retry_scheduled = True
        self._filmstrip_retry_attempts += 1
        QTimer.singleShot(
            _FILMSTRIP_RETRY_DELAY_MS,
            self._retry_filmstrip,
        )

    @Slot()
    def _retry_filmstrip(self) -> None:
        self._filmstrip_retry_scheduled = False
        if self._closed or not self._active or self._filmstrip_suspended:
            return
        self._plan_filmstrip()

    def _filmstrip_plan_state(
        self,
    ) -> tuple[
        dict[str, TimelineFilmstripSampleRequest],
        tuple[_TimelineFilmstripVisual, ...],
        dict[str, TimelineFilmstripSampleRequest],
    ]:
        projection = getattr(self._render_owner, "projection", None)
        if projection is None:
            return {}, (), {}
        plans: dict[str, _TimelineFilmstripPlan] = projection._filmstrip_plans
        scope = None if self._plan is None else self._plan.scope
        proxy_modes = self._proxy_modes_for_plan()
        playhead = getattr(projection, "_playhead", None)
        lead_budget, trail_budget = self._filmstrip_prefetch_budget()
        plan_meta: dict[
            str, tuple[TimelineFilmstripSampleIdentity, Time | None]
        ] = {}
        token_steps: dict[str, Fraction] = {}
        desired: dict[str, TimelineFilmstripSampleRequest] = {}
        prefetch: dict[str, TimelineFilmstripSampleRequest] = {}
        card_cells: list[
            tuple[str, tuple[_TimelineFilmstripCell, ...]]
        ] = []
        for card_visual_key in sorted(plans):
            plan = plans[card_visual_key]
            interactive_key = _interactive_sample_key(plan.cells, playhead)
            tolerance = (
                None
                if plan.source_step_seconds <= 0
                else Time.seconds(plan.source_step_seconds)
            )
            card_cells.append((card_visual_key, plan.cells))
            for cell in plan.cells:
                identity = self._filmstrip_identity(plan, cell.timeline_time)
                if identity is None or scope is None:
                    continue
                token = _filmstrip_token(identity)
                existing = self._filmstrip_requests.get(token)
                if existing is None:
                    existing = TimelineFilmstripSampleRequest(
                        scope=scope,
                        generation=self._filmstrip_generation,
                        identity=identity,
                        progressive=True,
                        priority=(
                            TimelineFilmstripSamplePriority.INTERACTIVE
                            if cell.sample_key == interactive_key
                            else TimelineFilmstripSamplePriority.VISIBLE
                        ),
                        # A temporary image may come from at most the adjacent
                        # planned cell of the exact same source group, so one
                        # picture is never stretched over distant cells.
                        nearby_source_tolerance=tolerance,
                        proxy_mode=self._plan_proxy_mode(
                            proxy_modes, identity.asset_id
                        ),
                    )
                desired[token] = existing
                plan_meta[cell.sample_key] = (identity, tolerance)
                token_steps[token] = plan.source_step_seconds
            if scope is not None:
                visible_indices = [
                    index
                    for index in (
                        _filmstrip_cell_index(cell) for cell in plan.cells
                    )
                    if index is not None
                ]
                for cell in plan.prefetch_cells:
                    index = _filmstrip_cell_index(cell)
                    if (
                        index is None
                        or not _prefetch_cell_is_wanted(
                            index,
                            visible_indices,
                            lead_budget,
                            trail_budget,
                        )
                    ):
                        continue
                    identity = self._filmstrip_identity(
                        plan, cell.timeline_time
                    )
                    if identity is None:
                        continue
                    token = _filmstrip_token(identity)
                    if token in desired or token in self._filmstrip_images:
                        continue
                    existing = self._filmstrip_prefetch_requests.get(token)
                    if existing is None:
                        existing = TimelineFilmstripSampleRequest(
                            scope=scope,
                            generation=self._filmstrip_generation,
                            identity=identity,
                            priority=TimelineFilmstripSamplePriority.PREFETCH,
                            proxy_mode=self._plan_proxy_mode(
                                proxy_modes, identity.asset_id
                            ),
                        )
                    prefetch[token] = existing
        # Fill still-empty visible cells synchronously *before* the leaf visuals
        # are built, so one plan both borrows the nearby accepted image and
        # publishes it: the strip never lags a plan behind the scroll.
        self._filmstrip_plan_meta = plan_meta
        # Steps survive across plans for remembered fill sources (a zoom grid
        # change must still know how wide the old cell was); the map is pruned
        # to the current plan plus the bounded remembered set.
        retained_steps = set(token_steps) | set(self._filmstrip_recent)
        self._filmstrip_token_steps = {
            token: step
            for token, step in self._filmstrip_token_steps.items()
            if token in retained_steps
        }
        self._filmstrip_token_steps.update(token_steps)
        self._fill_neighbour_placeholders()
        visuals: list[_TimelineFilmstripVisual] = []
        for card_visual_key, cells in card_cells:
            samples: list[_TimelineFilmstripSample] = []
            for cell in cells:
                entry = plan_meta.get(cell.sample_key)
                identity = None if entry is None else entry[0]
                if identity is None:
                    samples.append(_filmstrip_sample("pending", cell))
                    continue
                token = _filmstrip_token(identity)
                if token in self._filmstrip_images:
                    state = self._filmstrip_states.get(token, "ready")
                    image_token = (
                        token + "-preview" if state == "preview" else token
                    )
                    samples.append(_filmstrip_sample(state, cell, image_token))
                elif self._filmstrip_states.get(token) == "failed":
                    samples.append(_filmstrip_sample("failed", cell))
                else:
                    samples.append(_filmstrip_sample("pending", cell))
            visuals.append(
                _TimelineFilmstripVisual(
                    card_visual_key=card_visual_key,
                    samples=tuple(samples),
                )
            )
        return desired, tuple(visuals), prefetch

    def _drop_recent_filmstrip_images(self, asset_id: str) -> None:
        """Drop remembered fill sources of an Asset whose evidence went stale."""

        for token in tuple(self._filmstrip_recent):
            identity, _image, byte_size = self._filmstrip_recent[token]
            if identity.asset_id != asset_id:
                continue
            del self._filmstrip_recent[token]
            self._filmstrip_recent_bytes -= byte_size
        if self._filmstrip_recent_bytes < 0:
            self._filmstrip_recent_bytes = 0

    def _remember_filmstrip_image(
        self,
        token: str,
        identity: TimelineFilmstripSampleIdentity,
        image: QImage,
    ) -> None:
        """Keep one recently shown image inside a bounded Qt-image budget."""

        existing = self._filmstrip_recent.pop(token, None)
        if existing is not None:
            self._filmstrip_recent_bytes -= existing[2]
        byte_size = int(image.sizeInBytes())
        self._filmstrip_recent[token] = (identity, image, byte_size)
        self._filmstrip_recent_bytes += byte_size
        while (
            len(self._filmstrip_recent) > _FILMSTRIP_RECENT_MAX_ENTRIES
            or self._filmstrip_recent_bytes > _FILMSTRIP_RECENT_MAX_BYTES
        ):
            _evicted_token, evicted = self._filmstrip_recent.popitem(
                last=False
            )
            self._filmstrip_recent_bytes -= evicted[2]
        if self._filmstrip_recent_bytes < 0:
            self._filmstrip_recent_bytes = 0

    def _fill_neighbour_placeholders(self) -> None:
        """Borrow the nearest accepted in-plan image for still-empty cells."""

        groups: dict[
            tuple[object, ...],
            list[tuple[str, Fraction, Fraction, QImage]],
        ] = {}

        def _add_source(
            token: str,
            identity: TimelineFilmstripSampleIdentity,
            image: QImage,
        ) -> None:
            groups.setdefault(
                _filmstrip_source_group(identity), []
            ).append(
                (
                    token,
                    identity.source_presentation_time.to_fraction(),
                    self._filmstrip_token_steps.get(token, Fraction(0)),
                    image,
                )
            )

        for identity, _tolerance in self._filmstrip_plan_meta.values():
            token = _filmstrip_token(identity)
            image = self._filmstrip_images.get(token)
            if image is not None:
                _add_source(token, identity, image)
        for token, (identity, image, _byte_size) in (
            self._filmstrip_recent.items()
        ):
            _add_source(token, identity, image)
        if not groups:
            return
        for identity, tolerance in self._filmstrip_plan_meta.values():
            token = _filmstrip_token(identity)
            if token in self._filmstrip_images:
                continue
            if self._filmstrip_states.get(token) == "failed":
                continue
            if tolerance is None or tolerance <= Time.zero():
                continue
            candidates = groups.get(_filmstrip_source_group(identity))
            if not candidates:
                continue
            target = identity.source_presentation_time.to_fraction()
            target_step = tolerance.to_fraction()
            best_token: str | None = None
            best_distance: Fraction | None = None
            best_image: QImage | None = None
            for (
                source_token,
                source_time,
                source_step,
                source_image,
            ) in candidates:
                distance = abs(source_time - target)
                # An image may stand in for at most its own planned cell width,
                # and never beyond the current grid's adjacent cell.
                limit = max(target_step, source_step)
                if distance > limit:
                    continue
                if best_distance is None or distance < best_distance:
                    best_token = source_token
                    best_distance = distance
                    best_image = source_image
            if best_token is None or best_image is None:
                continue
            image = best_image
            self._filmstrip_images[token] = image
            self._filmstrip_states[token] = "preview"
            self._filmstrip_qualities[token] = "NEIGHBOUR_PREVIEW"
            self._filmstrip_origins[token] = best_token

    def _filmstrip_prefetch_budget(self) -> tuple[int, int]:
        """Return ``(higher_index_cells, lower_index_cells)`` for prefetch.

        A scroll reserves the bounded decode margin on the side the Timeline is
        moving towards, sized by the observed cell speed, and drops the margin
        behind the pointer. Reversing direction therefore replaces the previous
        margin at the next plan instead of decoding both sides. Zoom changes the
        sample grid, so they reserve nothing: every visible cell is re-derived
        anyway and the worker is left to the visible plan.
        """

        sign = self._filmstrip_prefetch_sign
        lead = self._filmstrip_prefetch_lead
        trail = self._filmstrip_prefetch_trail
        if sign > 0:
            return lead, trail
        if sign < 0:
            return trail, lead
        return lead, lead

    def _refresh_filmstrip_prefetch_budget(self) -> None:
        payload = getattr(self._render_owner, "_viewport_payload", None)
        if payload is None:
            return
        now = time.monotonic()
        previous = self._filmstrip_prefetch_state
        self._filmstrip_prefetch_state = (
            payload.offset_x,
            payload.horizontal_scale,
            now,
        )
        if previous is None:
            self._filmstrip_prefetch_sign = 0
            self._filmstrip_prefetch_lead = 2
            self._filmstrip_prefetch_trail = 2
            return
        previous_offset, previous_scale, previous_time = previous
        if payload.horizontal_scale != previous_scale:
            self._filmstrip_prefetch_sign = 0
            self._filmstrip_prefetch_lead = 0
            self._filmstrip_prefetch_trail = 0
            return
        elapsed = max(now - previous_time, 0.001)
        delta = payload.offset_x - previous_offset
        if delta == 0:
            self._filmstrip_prefetch_sign = 0
            self._filmstrip_prefetch_lead = 2
            self._filmstrip_prefetch_trail = 2
            return
        cells_per_second = (
            float(abs(delta)) * float(payload.horizontal_scale)
            / 80.0
            / elapsed
        )
        lead = 2 + int(cells_per_second * 0.25)
        self._filmstrip_prefetch_sign = 1 if delta > 0 else -1
        self._filmstrip_prefetch_lead = max(2, min(6, lead))
        self._filmstrip_prefetch_trail = 0

    def _filmstrip_identity(
        self,
        plan: _TimelineFilmstripPlan,
        timeline_time: Time,
    ) -> TimelineFilmstripSampleIdentity | None:
        """Resolve one cell's sample identity, memoized per accepted plan.

        The Qt runtime re-plans on every accepted sample delivery, capacity
        notification and viewport settle. Resolution goes through the Core
        Element mapping, so it is memoized per ``(projection, card, time)`` and
        invalidated by any new projection, filmstrip generation or accepted
        media evidence. Re-planning therefore never re-resolves unchanged cells
        on the GUI thread.
        """

        projection = getattr(self._render_owner, "projection", None)
        fingerprint = (
            id(projection),
            self._filmstrip_generation,
            tuple(
                sorted(
                    (asset_id, id(media[0]))
                    for asset_id, media in self._accepted_media.items()
                )
            ),
        )
        if fingerprint != self._filmstrip_identity_token:
            self._filmstrip_identity_token = fingerprint
            self._filmstrip_identities.clear()
        cache_key = (plan.card_visual_key, repr(timeline_time))
        if cache_key in self._filmstrip_identities:
            return self._filmstrip_identities[cache_key]
        identity = self._resolve_filmstrip_identity(plan, timeline_time)
        self._filmstrip_identities[cache_key] = identity
        return identity

    def _resolve_filmstrip_identity(
        self,
        plan: _TimelineFilmstripPlan,
        timeline_time: Time,
    ) -> TimelineFilmstripSampleIdentity | None:
        media = self._accepted_media.get(plan.asset_id)
        if media is None:
            return None
        observation, _revision = media
        try:
            asset = self._project.get_asset(plan.asset_id)
            stream = asset.get_stream(plan.stream_id)
            if not isinstance(stream, VideoStream) or stream.binding is None:
                return None
            if plan.element_id is None:
                return None
            layer = resolve_element_video_sample(
                self._project,
                plan.element_id,
                timeline_time,
            )
            if layer is None:
                return None
            if (
                layer.asset_id != plan.asset_id
                or layer.stream_id != plan.stream_id
            ):
                return None
            sample_time = layer.source_time
            return TimelineFilmstripSampleIdentity(
                asset_id=plan.asset_id,
                stream_id=plan.stream_id,
                target=asset.semantic_media_target,
                binding=stream.binding,
                media_revision=_signature_revision(
                    observation.revision_signature
                ),
                revision_signature=observation.revision_signature,
                source_presentation_time=(
                    stream.presentation_offset + sample_time
                ),
                presentation_offset=stream.presentation_offset,
                display_transform=stream.display_transform,
                display_width_pixels=plan.sample_width_pixels,
                display_height_pixels=plan.sample_height_pixels,
                implementation_revision=(
                    TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION
                ),
                stream_facts=_filmstrip_stream_facts(
                    observation, plan.asset_id, stream.binding
                ),
            )
        except (CoreError, KeyError, TypeError, ValueError):
            return None

    @Slot(object)
    def _accept_filmstrip_delivery(self, delivery: object) -> None:
        if self._closed or not self._active:
            return
        if not isinstance(delivery, TimelineFilmstripSampleDelivery):
            return
        token = _filmstrip_token(delivery.request.identity)
        request = self._filmstrip_requests.get(token)
        prefetch = self._filmstrip_prefetch_requests.get(token)
        if request is None:
            self._accept_filmstrip_prefetch(token, prefetch, delivery)
            return
        if request != delivery.request:
            return
        if delivery.lifecycle in {
            MediaSampleLifecycle.PENDING, MediaSampleLifecycle.READY,
        }:
            artifact = delivery.result.artifact
            if artifact is None:
                return
            if artifact.is_preview and (
                self._filmstrip_states.get(token) == "ready"
            ):
                # A temporary image (keyframe or a nearby cached sample) must
                # never replace exact pixels that are already accepted.
                return
            image = _qimage_from_artifact(artifact)
            self._filmstrip_images[token] = image
            self._filmstrip_states[token] = (
                "preview" if artifact.is_preview else "ready"
            )
            if (
                artifact.quality
                is not TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW
            ):
                # Only frames delivered for their own identity are remembered
                # as fill sources, so a temporary image is never recycled into
                # a chain that obscures where its pixels came from.
                self._remember_filmstrip_image(
                    token, delivery.request.identity, image
                )
            if artifact.is_preview:
                self._filmstrip_qualities[token] = artifact.quality.name
            else:
                # Exact pixels replace the temporary image in place; its
                # borrowed origin no longer describes what is on screen.
                self._filmstrip_qualities.pop(token, None)
                self._filmstrip_origins.pop(token, None)
        elif delivery.lifecycle is MediaSampleLifecycle.FAILED:
            if (
                delivery.result.failure_code
                == "media_filmstrip_queue_full"
            ):
                # Capacity backpressure is retryable, not a media failure.
                self._filmstrip_subscriptions.pop(token, None)
                self._schedule_filmstrip_retry()
                return
            self._filmstrip_states[token] = "failed"
            self._filmstrip_images.pop(token, None)
            self._filmstrip_qualities.pop(token, None)
        else:
            return
        if delivery.lifecycle is not MediaSampleLifecycle.PENDING:
            self._filmstrip_subscriptions.pop(token, None)
        # Real progress earns a fresh retry budget so capacity freed by this
        # completion can recover the remaining queued samples by itself.
        self._filmstrip_retry_attempts = 0
        if self._has_unresolved(self._filmstrip_requests):
            self._schedule_filmstrip_retry()
        self._schedule_filmstrip_publish()

    def _accept_filmstrip_prefetch(
        self,
        token: str,
        request: TimelineFilmstripSampleRequest | None,
        delivery: TimelineFilmstripSampleDelivery,
    ) -> None:
        """Retire a neighbouring-viewport prefetch without projecting pixels.

        Prefetched pixels stay in the owner's bounded cache; the leaf never
        receives them and the runtime keeps no QImage for a cell the user
        cannot see. A scroll into that region then hits the cache.
        """

        if request is None or request != delivery.request:
            return
        if delivery.lifecycle is MediaSampleLifecycle.PENDING:
            return
        self._filmstrip_subscriptions.pop(token, None)
        self._filmstrip_prefetch_requests.pop(token, None)

    def _schedule_filmstrip_publish(self) -> None:
        """Coalesce accepted samples into one envelope per event-loop tick."""

        if self._filmstrip_publish_pending or self._closed:
            return
        self._filmstrip_publish_pending = True
        QTimer.singleShot(0, self._flush_filmstrip_publish)

    @Slot()
    def _flush_filmstrip_publish(self) -> None:
        self._filmstrip_publish_pending = False
        if self._closed or not self._active:
            return
        _, visuals, _prefetch = self._filmstrip_plan_state()
        self._publish_filmstrip_visuals(visuals)

    def _publish_filmstrip_visuals(
        self,
        visuals: tuple[_TimelineFilmstripVisual, ...],
    ) -> None:
        live = {
            sample.token
            for visual in visuals
            for sample in visual.samples
            if sample.state in {"preview", "ready"}
        }
        images = {
            token: self._filmstrip_images[
                token.removesuffix("-preview")
            ]
            for token in live
            if token.removesuffix("-preview") in self._filmstrip_images
        }
        set_images = getattr(self._render_view, "_set_filmstrip_images", None)
        if callable(set_images):
            set_images(images)
        accepted = self._render_owner.publish_filmstrip(
            visuals,
            expected_renderer_epoch=self._render_owner.renderer_epoch,
            expected_render_generation=self._render_owner.render_generation,
        )
        self._apply_owner_envelope(accepted)

    def _plan_waveform(self) -> None:
        """Plan visible peaks, reconcile work and publish leaf visuals.

        Publication is synchronous with the accepted viewport/project change so
        the leaf never observes an intermediate all-pending frame: peaks that
        survive the reconcile keep their accepted state, and only genuinely
        missing cells become pending until their chunk completes.
        """

        if self._closed or not self._active or self._waveform_suspended:
            return
        if not self._current_waveform_plans():
            # No visible audio card (video-only/text layouts or audio tracks
            # scrolled out of view): start no new derived work and keep any
            # already accepted peaks so scrolling back never blanks them.
            return
        self._reconcile_accepted_media()
        visuals, unresolved = self._reconcile_waveform()
        self._publish_waveform_visuals(visuals)
        if unresolved:
            self._schedule_waveform_retry()

    def _current_waveform_plans(self) -> dict[str, _TimelineWaveformPlan]:
        projection = getattr(self._render_owner, "projection", None)
        if projection is None:
            return {}
        return projection._waveform_plans

    def _waveform_stream(
        self, lane: _TimelineWaveformLane
    ) -> AudioStream | None:
        try:
            asset = self._project.get_asset(lane.asset_id)
            stream = asset.get_stream(lane.stream_id)
        except (CoreError, KeyError, TypeError, ValueError):
            return None
        if not isinstance(stream, AudioStream) or stream.binding is None:
            return None
        if not isinstance(stream.sample_rate, int) or stream.sample_rate <= 0:
            return None
        return stream

    def _waveform_chunk_identity(
        self,
        lane: _TimelineWaveformLane,
        chunk_index: int,
        stream: AudioStream,
        media: tuple[AssetObservedMedia, int],
    ) -> TimelineWaveformChunkIdentity | None:
        observation, _revision = media
        try:
            asset = self._project.get_asset(lane.asset_id)
            return TimelineWaveformChunkIdentity(
                asset_id=lane.asset_id,
                stream_id=lane.stream_id,
                target=asset.semantic_media_target,
                binding=stream.binding,
                media_revision=_signature_revision(
                    observation.revision_signature
                ),
                revision_signature=observation.revision_signature,
                presentation_offset=stream.presentation_offset,
                sample_rate=stream.sample_rate,
                first_bucket=chunk_index * WAVEFORM_CHUNK_BUCKETS,
                bucket_count=WAVEFORM_CHUNK_BUCKETS,
                bucket_samples=WAVEFORM_BASE_BUCKET_SAMPLES,
                implementation_revision=(
                    TIMELINE_WAVEFORM_IMPLEMENTATION_REVISION
                ),
            )
        except (CoreError, KeyError, TypeError, ValueError):
            return None

    def _waveform_cell_envelope(
        self,
        lane: _TimelineWaveformLane,
        cell: _TimelineWaveformCell,
        stream: AudioStream,
        media: tuple[AssetObservedMedia, int],
        scope: object,
        cell_requests: dict[str, TimelineWaveformChunkRequest],
        chunk_requests: dict[
            int, tuple[str, TimelineWaveformChunkRequest] | None
        ],
    ) -> tuple[str, float, float]:
        """Aggregate one cell from accepted peak chunks.

        The reduction is a monotone max/min over every covered source sample
        and channel inside the cell's exact clamped source window, so
        re-aggregating for a new zoom can never hide a spike, a Clip boundary
        can never drag in samples from outside its own source range, and
        phase-inverted channels cannot cancel into a false silence.

        ``chunk_requests`` is the lane-level lookup shared by every cell of the
        reconcile; ``cell_requests`` collects the chunks this exact cell
        covers, including ones another cell already resolved, because its
        cached aggregate is only reusable while all of them keep the state it
        observed.
        """

        rate = stream.sample_rate
        offset = stream.presentation_offset
        start_fraction = (offset + cell.source_start).to_fraction() * rate
        end_fraction = (offset + cell.source_end).to_fraction() * rate
        start_sample = _floor_fraction(start_fraction)
        end_sample = _ceil_fraction(end_fraction)
        if end_sample <= start_sample:
            end_sample = start_sample + 1
        minimum = 0.0
        maximum = 0.0
        found = False
        pending_missing = False
        failed_missing = False
        first_chunk = start_sample // WAVEFORM_CHUNK_SAMPLES
        last_chunk = (end_sample - 1) // WAVEFORM_CHUNK_SAMPLES
        for chunk_index in range(first_chunk, last_chunk + 1):
            if chunk_index not in chunk_requests:
                identity = self._waveform_chunk_identity(
                    lane, chunk_index, stream, media
                )
                if identity is None:
                    chunk_requests[chunk_index] = None
                else:
                    token = _waveform_token(identity)
                    request = self._waveform_requests.get(token)
                    if request is None:
                        request = TimelineWaveformChunkRequest(
                            scope=scope,
                            generation=self._waveform_generation,
                            identity=identity,
                        )
                    chunk_requests[chunk_index] = (token, request)
            entry = chunk_requests[chunk_index]
            if entry is None:
                pending_missing = True
                continue
            token, existing = entry
            cell_requests[token] = existing
            chunk_first_sample = chunk_index * WAVEFORM_CHUNK_SAMPLES
            local_start = max(start_sample, chunk_first_sample) - (
                chunk_first_sample
            )
            local_end = min(
                end_sample,
                chunk_first_sample + WAVEFORM_CHUNK_SAMPLES,
            ) - chunk_first_sample
            if local_end <= local_start:
                continue
            artifact = self._waveform_artifacts.get(token)
            if artifact is None:
                if token in self._waveform_failed:
                    failed_missing = True
                else:
                    pending_missing = True
                continue
            envelope = artifact.envelope(local_start, local_end)
            if envelope is None:
                # The chunk is already decoded, so a window that is not fully
                # covered is a real gap/edge rather than a pending decode. It
                # must never be drawn as silence or a flat ready line.
                failed_missing = True
                continue
            low, high = envelope
            if not found:
                minimum, maximum = low, high
                found = True
            else:
                if low < minimum:
                    minimum = low
                if high > maximum:
                    maximum = high
        if failed_missing:
            return "failed", 0.0, 0.0
        if pending_missing or not found:
            return "pending", 0.0, 0.0
        return "ready", minimum, maximum

    def _reconcile_waveform(
        self,
    ) -> tuple[tuple[_TimelineWaveformVisual, ...], bool]:
        """Aggregate the visible cell windows from accepted peak chunks.

        The result is a pure function of the planned cells and the accepted
        chunks, so the input tuple that decides reuse names exactly that: the
        plans, the observation scope, the waveform generation, the accepted
        media identities and the currently accepted/failed chunk tokens. An
        unchanged input therefore re-publishes the previous visuals without
        re-aggregating a single cell - including while one distant cell is
        still pending, which previously invalidated the whole plan cache and
        walked every visible cell again on every derived-resource pass.
        """

        plans = self._current_waveform_plans()
        scope = None if self._plan is None else self._plan.scope
        ready_inputs = (
            plans,
            scope,
            self._waveform_generation,
            dict(self._accepted_media),
            tuple(sorted(self._waveform_artifacts)),
            tuple(sorted(self._waveform_failed)),
        )
        if ready_inputs == self._waveform_ready_inputs:
            return self._waveform_ready_visuals, self._waveform_ready_unresolved
        cell_context = ready_inputs[1:4]
        if cell_context != self._waveform_cell_context:
            self._waveform_cell_results.clear()
        self._waveform_cell_context = cell_context
        next_cell_results = {}
        desired: dict[str, TimelineWaveformChunkRequest] = {}
        visuals: list[_TimelineWaveformVisual] = []
        for card_visual_key in sorted(plans):
            plan = plans[card_visual_key]
            samples: list[_TimelineWaveformSample] = []
            for lane in plan.lanes:
                media = self._accepted_media.get(lane.asset_id)
                stream = self._waveform_stream(lane)
                media_key = (
                    None
                    if media is None
                    else _signature_revision(media[0].revision_signature)
                )
                # All cells in this lane share the same media identity. Resolve
                # each chunk once per reconciliation, including ready chunks.
                chunk_requests: dict[
                    int, tuple[str, TimelineWaveformChunkRequest] | None
                ] = {}
                for cell in lane.cells:
                    if media is None or stream is None or scope is None:
                        samples.append(
                            _waveform_sample("pending", cell, lane=lane, plan=plan)
                        )
                        continue
                    cache_key = _waveform_cell_identity(
                        lane,
                        cell,
                        media_key,
                        stream,
                    )
                    cached = self._waveform_cell_results.get(cache_key)
                    if cached is not None:
                        _, result, cell_requests, epochs = cached
                        if epochs == self._waveform_cell_epochs(cell_requests):
                            desired.update(cell_requests)
                            state, minimum, maximum = result
                            samples.append(
                                _waveform_sample(
                                    state,
                                    cell,
                                    minimum,
                                    maximum,
                                    lane=lane,
                                    plan=plan,
                                )
                            )
                            next_cell_results[cache_key] = cached
                            continue
                    cell_requests = {}
                    result = self._waveform_cell_envelope(
                        lane, cell, stream, media, scope,
                        cell_requests, chunk_requests,
                    )
                    desired.update(cell_requests)
                    state, minimum, maximum = result
                    next_cell_results[cache_key] = (
                        cell,
                        result,
                        cell_requests,
                        self._waveform_cell_epochs(cell_requests),
                    )
                    samples.append(
                        _waveform_sample(
                            state,
                            cell,
                            minimum,
                            maximum,
                            lane=lane,
                            plan=plan,
                        )
                    )
            visuals.append(
                _TimelineWaveformVisual(
                    card_visual_key=card_visual_key,
                    samples=tuple(samples),
                    layout=plan.layout,
                    mode=plan.mode,
                    lane_count=plan.lane_count,
                )
            )
        self._waveform_cell_results = next_cell_results
        live_tokens = set(desired)
        self._waveform_chunk_epochs = {
            token: epoch
            for token, epoch in self._waveform_chunk_epochs.items()
            if token in live_tokens
        }
        signature = tuple(sorted(desired))
        if signature != self._waveform_plan_signature:
            self._waveform_plan_signature = signature
            self._waveform_retry_attempts = 0
        self._waveform_requests = desired
        for token in tuple(self._waveform_subscriptions):
            if token in desired:
                continue
            subscription = self._waveform_subscriptions.pop(token)
            self._waveform_owner.mark_stale(subscription)
        self._waveform_artifacts = {
            token: artifact
            for token, artifact in self._waveform_artifacts.items()
            if token in desired
        }
        self._waveform_failed = {
            token for token in self._waveform_failed if token in desired
        }
        new_tokens = [
            token
            for token in desired
            if token not in self._waveform_subscriptions
            and token not in self._waveform_artifacts
            and token not in self._waveform_failed
        ]
        if new_tokens:
            requests = tuple(desired[token] for token in new_tokens)
            subscriptions = self._waveform_owner.subscribe_batch(
                requests,
                self._signals.waveform_delivery.emit,
            )
            for subscription in subscriptions:
                token = _waveform_token(subscription.request.identity)
                if token not in desired:
                    continue
                self._waveform_subscriptions[token] = subscription
        unresolved = any(
            token not in self._waveform_artifacts
            and token not in self._waveform_failed
            for token in desired
        )
        result = tuple(visuals)
        self._waveform_ready_inputs = ready_inputs
        self._waveform_ready_visuals = result
        self._waveform_ready_unresolved = unresolved
        return result, unresolved

    @Slot()
    def _on_waveform_capacity(self) -> None:
        if self._closed or not self._active or self._waveform_suspended:
            return
        if not any(
            token not in self._waveform_artifacts
            and token not in self._waveform_failed
            for token in self._waveform_requests
        ):
            return
        self._waveform_retry_attempts = 0
        self._plan_waveform()

    def _schedule_waveform_retry(self) -> None:
        if (
            self._closed
            or not self._active
            or self._waveform_suspended
            or self._waveform_retry_scheduled
            or self._waveform_retry_attempts >= _FILMSTRIP_MAX_RETRY_ATTEMPTS
        ):
            return
        self._waveform_retry_scheduled = True
        self._waveform_retry_attempts += 1
        QTimer.singleShot(
            _FILMSTRIP_RETRY_DELAY_MS,
            self._retry_waveform,
        )

    @Slot()
    def _retry_waveform(self) -> None:
        self._waveform_retry_scheduled = False
        if self._closed or not self._active or self._waveform_suspended:
            return
        self._plan_waveform()

    @Slot(object)
    def _accept_waveform_delivery(self, delivery: object) -> None:
        if self._closed or not self._active:
            return
        if not isinstance(delivery, TimelineWaveformChunkDelivery):
            return
        token = _waveform_token(delivery.request.identity)
        request = self._waveform_requests.get(token)
        if request is None or request != delivery.request:
            return
        if delivery.lifecycle is MediaSampleLifecycle.READY:
            artifact = delivery.result.artifact
            if artifact is None:
                return
            self._waveform_artifacts[token] = artifact
            self._waveform_failed.discard(token)
        elif delivery.lifecycle is MediaSampleLifecycle.FAILED:
            if delivery.result.failure_code == "media_waveform_queue_full":
                self._waveform_subscriptions.pop(token, None)
                self._schedule_waveform_retry()
                return
            self._waveform_failed.add(token)
        else:
            return
        self._bump_waveform_chunk_epoch(token)
        self._waveform_subscriptions.pop(token, None)
        self._waveform_retry_attempts = 0
        if any(
            candidate not in self._waveform_artifacts
            and candidate not in self._waveform_failed
            for candidate in self._waveform_requests
        ):
            self._schedule_waveform_retry()
        self._schedule_waveform_publish()

    def _waveform_cell_epochs(
        self,
        cell_requests: dict[str, TimelineWaveformChunkRequest],
    ) -> tuple[int, ...]:
        """Availability epochs of the chunks one cell aggregate depends on.

        ``cell_requests`` names every chunk the cell covers, so the tuple is
        exactly the set of peak sources that produced (or still block) this
        aggregate. A chunk that resolves, fails or leaves the accepted set gets
        a new epoch, which recomputes precisely the cells that contain it.
        """

        epochs = self._waveform_chunk_epochs
        return tuple(epochs.get(token, 0) for token in cell_requests)

    def _bump_waveform_chunk_epoch(self, token: str) -> None:
        """Mark one chunk's availability as changed for cell reuse."""

        self._waveform_chunk_epoch += 1
        self._waveform_chunk_epochs[token] = self._waveform_chunk_epoch

    def _schedule_waveform_publish(self) -> None:
        if self._waveform_publish_pending or self._closed:
            return
        self._waveform_publish_pending = True
        QTimer.singleShot(0, self._flush_waveform_publish)

    @Slot()
    def _flush_waveform_publish(self) -> None:
        self._waveform_publish_pending = False
        if self._closed or not self._active:
            return
        visuals, _unresolved = self._reconcile_waveform()
        self._publish_waveform_visuals(visuals)

    def _publish_waveform_visuals(
        self,
        visuals: tuple[_TimelineWaveformVisual, ...],
    ) -> None:
        accepted = self._render_owner.publish_waveform(
            visuals,
            expected_renderer_epoch=self._render_owner.renderer_epoch,
            expected_render_generation=self._render_owner.render_generation,
        )
        self._apply_owner_envelope(accepted)

    def _apply_owner_envelope(self, envelope: object) -> None:
        """Apply one owner-accepted envelope to the leaf unless it is current.

        A derived-resource publish that changed nothing returns the envelope
        the owner already holds. Re-applying it would re-run the whole leaf
        projection for no visible change, so an already accepted envelope is
        skipped; a genuinely new envelope is applied exactly once.
        """

        if envelope is None:
            return
        applied = getattr(self._render_view, "_accepted_render_envelope", None)
        if envelope is applied:
            return
        self._render_view._set_render_envelope(envelope)

    def _reset_pending_visuals(self) -> None:
        envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(envelope, _TimelineRenderEnvelope):
            return
        pending = tuple(
            _make_timeline_resource_visual(
                visual.visual_key,
                token="pending",
                status_text="Checking media",
            )
            for visual in envelope.snapshot.resource_visuals
        )
        accepted = self._render_owner.publish_resource_visuals(
            pending,
            expected_renderer_epoch=self._render_owner.renderer_epoch,
            expected_render_generation=self._render_owner.render_generation,
        )
        if accepted is not None:
            self._render_view._set_render_envelope(accepted)


def _revision(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _filmstrip_token(identity: TimelineFilmstripSampleIdentity) -> str:
    digest = hashlib.sha1(repr(identity).encode("utf-8")).hexdigest()
    return "fs-" + digest[:24]


def _waveform_token(identity: TimelineWaveformChunkIdentity) -> str:
    digest = hashlib.sha1(repr(identity).encode("utf-8")).hexdigest()
    return "wf-" + digest[:24]


def _waveform_cell_identity(
    lane: _TimelineWaveformLane,
    cell: _TimelineWaveformCell,
    media_revision: int | None,
    stream: AudioStream,
) -> tuple[object, ...]:
    """Reuse key of one aggregated waveform cell.

    The aggregation is a monotone max/min over the exact clamped source sample
    window of one Audio Element, so its value depends only on the source
    identity and revision, the container stream binding, the stream's sample
    grid and that window. It does not depend on the plan object that happens to
    describe the same window, so the key is built from those dependencies
    instead of the cell's identity: a re-plan that keeps a cell's zoom grid and
    source window (a scroll, a playhead-only republish, a move that preserves
    the mapping) reuses the accepted peaks instead of walking every covered
    chunk again.
    """

    return (
        lane.asset_id,
        lane.stream_id,
        media_revision,
        stream.binding,
        stream.sample_rate,
        stream.presentation_offset,
        cell.sample_key,
        cell.source_start,
        cell.source_end,
    )


def _waveform_sample(
    state: str,
    cell: _TimelineWaveformCell,
    minimum: float = 0.0,
    maximum: float = 0.0,
    *,
    lane: _TimelineWaveformLane | None = None,
    plan: _TimelineWaveformPlan | None = None,
) -> _TimelineWaveformSample:
    return _TimelineWaveformSample(
        state=state,
        local_x=cell.local_x,
        local_width=cell.local_width,
        minimum=minimum if state == "ready" else 0.0,
        maximum=maximum if state == "ready" else 0.0,
        sample_key=cell.sample_key,
        lane_index=0 if lane is None else lane.lane_index,
        lane_count=1 if plan is None else plan.lane_count,
    )


def _floor_fraction(value: object) -> int:
    numerator = value.numerator  # type: ignore[attr-defined]
    denominator = value.denominator  # type: ignore[attr-defined]
    return numerator // denominator


def _ceil_fraction(value: object) -> int:
    numerator = value.numerator  # type: ignore[attr-defined]
    denominator = value.denominator  # type: ignore[attr-defined]
    return -(-numerator // denominator)


def _signature_revision(signature: object) -> int:
    """Stable non-negative revision derived from the file revision signature.

    Observation deliveries carry a monotonic batch counter, but that counter is
    re-minted on every re-observation of an unchanged file. Sample identity
    must follow the *file* revision so valid images survive a Project edit that
    merely re-establishes acceptance.
    """

    digest = hashlib.sha1(repr(signature).encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def _filmstrip_stream_facts(
    observation: object,
    asset_id: str,
    binding: object,
) -> TimelineFilmstripStreamFacts | None:
    """Fresh stream facts a proxy is verified against for this sample.

    Filmstrip decoding never invents media facts: they come from the accepted
    observation of the very Asset/revision this sample is bound to. Without
    them no proxy can be proven equivalent, so the sample stays on the original
    media instead of guessing.
    """

    try:
        index = binding.container_stream_index  # type: ignore[attr-defined]
    except AttributeError:
        return None
    if not isinstance(index, int) or isinstance(index, bool):
        return None
    try:
        facts = decode_stream_facts(observation, asset_id=asset_id)
    except (TypeError, ValueError):
        return None
    for stream in facts:
        if stream.container_stream_index != index:
            continue
        try:
            return TimelineFilmstripStreamFacts(
                container_stream_index=stream.container_stream_index,
                format_stream_id=stream.format_stream_id,
                coded_width_pixels=stream.coded_width,
                coded_height_pixels=stream.coded_height,
                pixel_aspect_ratio=stream.pixel_aspect_ratio,
                presentation_start=Time.seconds(stream.presentation_start),
                duration=(
                    None
                    if stream.duration is None
                    else Time.seconds(stream.duration)
                ),
                frame_rate_mode=stream.frame_rate_mode,
                declared_frame_rate=stream.declared_frame_rate,
                display_rotation_degrees_cw=(
                    stream.display_rotation_degrees_cw
                ),
                mirrored_horizontally=stream.mirrored_horizontally,
                color_primaries=stream.color_primaries,
                color_transfer=stream.color_transfer,
                color_matrix=stream.color_matrix,
                color_range=stream.color_range,
            )
        except (TypeError, ValueError):
            return None
    return None


def _filmstrip_sample(
    state: str,
    cell: _TimelineFilmstripCell,
    token: str = "",
) -> _TimelineFilmstripSample:
    return _TimelineFilmstripSample(
        token=token if state in {"preview", "ready"} else "",
        state=state,
        local_x=cell.local_x,
        local_width=cell.local_width,
        sample_key=cell.sample_key,
    )


def _qimage_from_artifact(
    artifact: TimelineFilmstripSampleArtifact,
) -> QImage:
    image = QImage(
        artifact.rgb_bytes,
        artifact.width_pixels,
        artifact.height_pixels,
        artifact.width_pixels * 3,
        QImage.Format.Format_RGB888,
    )
    return image.copy()


def _filmstrip_source_group(
    identity: TimelineFilmstripSampleIdentity,
) -> tuple[object, ...]:
    """Exact source group a temporary image may be borrowed from.

    Another Asset, another media revision, another display/colour
    interpretation or an incompatible derived raster size never qualifies.
    """

    return (
        identity.asset_id,
        identity.stream_id,
        identity.target,
        identity.binding,
        identity.revision_signature,
        identity.media_revision,
        identity.presentation_offset,
        identity.display_transform,
        identity.display_width_pixels,
        identity.display_height_pixels,
        identity.implementation_revision,
    )


def _filmstrip_cell_index(cell: _TimelineFilmstripCell) -> int | None:
    """Return the absolute source-grid index of one planned cell."""

    _head, separator, index = cell.sample_key.rpartition("|")
    if separator != "|":
        return None
    try:
        return int(index)
    except ValueError:
        return None


def _prefetch_cell_is_wanted(
    index: int,
    visible_indices: list[int],
    lead_budget: int,
    trail_budget: int,
) -> bool:
    """Whether one bounded prefetch margin cell fits the current direction.

    ``lead_budget`` is the number of cells reserved beyond the leading visible
    edge (the side the Timeline is scrolling towards) and ``trail_budget`` the
    same behind it. Reverse scrolling therefore replaces the margin instead of
    keeping both sides decoded, and a zoom that changes the grid reserves
    nothing.
    """

    if not visible_indices:
        return False
    first = min(visible_indices)
    last = max(visible_indices)
    if index < first:
        return first - index <= trail_budget
    if index > last:
        return index - last <= lead_budget
    return False


__all__: list[str] = []


def _interactive_sample_key(
    cells: tuple[object, ...],
    playhead: object,
) -> str | None:
    """Return the planned cell the user is looking at right now, if any.

    The cell grid is uniform in requested time, so the cell whose centre is
    closest to the playhead is the one whose span contains it; half a step is
    the tolerance. This is a scheduling hint only: acceptance, identity and
    caching never depend on it, and a card far from the playhead yields None.
    """

    if playhead is None or not cells:
        return None
    target = getattr(playhead, "to_fraction", None)
    if target is None:
        return None
    target_value = target()
    centers = [
        (
            cell.sample_key,
            cell.timeline_time.to_fraction(),
        )
        for cell in cells
    ]
    key, center = min(centers, key=lambda item: abs(item[1] - target_value))
    distances = sorted(
        abs(second[1] - first[1])
        for first, second in zip(centers, centers[1:])
        if second[1] != first[1]
    )
    step = distances[0] if distances else None
    if step is None:
        return key if center == target_value else None
    if abs(center - target_value) > step / 2:
        return None
    return key
