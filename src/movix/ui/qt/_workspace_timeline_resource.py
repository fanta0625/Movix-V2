from __future__ import annotations

from dataclasses import dataclass
import hashlib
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
from movix.core import (
    CoreError,
    VideoStream,
    Project,
    Time,
    resolve_clip_video_sample,
)
from movix.media import (
    AssetObservedMedia,
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaSampleLifecycle,
    TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION,
    TimelineFilmstripOwner,
    TimelineFilmstripSampleArtifact,
    TimelineFilmstripSampleDelivery,
    TimelineFilmstripSampleIdentity,
    TimelineFilmstripSampleRequest,
    TimelineFilmstripSampleSubscription,
)
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineFilmstripCell,
    _TimelineFilmstripPlan,
    _TimelineFilmstripSample,
    _TimelineFilmstripVisual,
    _TimelineRenderEnvelope,
    _TimelineResourceVisual,
    _make_timeline_resource_visual,
)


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


# Bounded recovery for Timeline filmstrip capacity backpressure.
_FILMSTRIP_RETRY_DELAY_MS = 250
_FILMSTRIP_MAX_RETRY_ATTEMPTS = 8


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
        parent: object,
    ) -> None:
        super().__init__(parent)
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if not isinstance(observation_owner, MediaObservationOwner):
            raise TypeError("observation_owner must be a MediaObservationOwner")
        if not isinstance(filmstrip_owner, TimelineFilmstripOwner):
            raise TypeError("filmstrip_owner must be a TimelineFilmstripOwner")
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
        self._closed = False
        self._active = False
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
        self._filmstrip_publish_pending = False
        self._filmstrip_suspended = False
        self._filmstrip_retry_scheduled = False
        self._filmstrip_retry_attempts = 0
        self._filmstrip_desired_signature: tuple[str, ...] | None = None
        self._capacity_listener_token: str | None = None
        self._start(project, self._project_revision)
        # Registered after the initial subscription so a failing start cannot
        # leave a dangling listener on the shared owner.
        self._capacity_listener_token = (
            self._filmstrip_owner.add_capacity_listener(
                self._signals.filmstrip_capacity.emit
            )
        )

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

    def on_viewport_changed(self) -> None:
        """Re-plan visible filmstrip samples for one accepted viewport."""

        if self._closed or not self._active:
            return
        self._plan_filmstrip()

    def suspend_filmstrip(self) -> None:
        """Pause derived filmstrip work while a pointer gesture owns the tab.

        Foreground Timeline interaction takes priority over rebuildable
        samples, so an active move/trim/blade cancels in-flight work without
        dropping already accepted pixels; resume re-plans the visible cells.
        """

        if self._closed or self._filmstrip_suspended:
            return
        self._filmstrip_suspended = True
        self._filmstrip_retry_scheduled = False
        subscriptions = tuple(self._filmstrip_subscriptions.values())
        self._filmstrip_subscriptions.clear()
        for subscription in subscriptions:
            self._filmstrip_owner.mark_stale(subscription)

    def resume_filmstrip(self) -> None:
        if self._closed or not self._filmstrip_suspended:
            return
        self._filmstrip_suspended = False
        self._filmstrip_retry_attempts = 0
        if self._active:
            self._plan_filmstrip()

    def refresh_project(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Timeline resource runtime is closed")
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        # A Project edit re-establishes acceptance (subscription revoked and
        # re-started) but must not unconditionally drop images whose full
        # sample identity is still valid. Retained pixels are re-published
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

    def activate(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Timeline resource runtime is closed")
        if not isinstance(project, Project):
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

    def revoke(self, *, stale: bool = True, keep_images: bool = False) -> None:
        if self._closed and not self._active:
            return
        self._generation += 1
        self._active = False
        subscription = self._subscription
        self._subscription = None
        self._gate = None
        self._accepted_evidence = None
        self._cancel_filmstrip(stale=stale, keep_images=keep_images)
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
        if self._capacity_listener_token is not None:
            self._filmstrip_owner.remove_capacity_listener(
                self._capacity_listener_token
            )
            self._capacity_listener_token = None
        self._closed = True
        self._plan = None

    def _cancel_filmstrip(self, *, stale: bool, keep_images: bool) -> None:
        self._filmstrip_generation += 1
        self._filmstrip_publish_pending = False
        self._filmstrip_suspended = False
        self._filmstrip_retry_scheduled = False
        self._filmstrip_retry_attempts = 0
        self._filmstrip_desired_signature = None
        subscriptions = tuple(self._filmstrip_subscriptions.values())
        self._filmstrip_subscriptions.clear()
        self._filmstrip_requests.clear()
        if not keep_images:
            self._accepted_media.clear()
            self._filmstrip_images.clear()
            self._filmstrip_states.clear()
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
            clear_images({} if not keep_images else self._filmstrip_images)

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
        self._subscription = None
        self._gate = None
        owner_envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(owner_envelope, _TimelineRenderEnvelope):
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
        self._accepted_evidence = evidence
        self._accepted_media = accepted_media
        self._plan_filmstrip()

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
            if not isinstance(current_project, Project):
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
            )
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
                )
            except (CoreError, KeyError, TypeError, ValueError):
                classification = None
            if classification is not None and classification.token in {
                "match",
                "unverified",
            }:
                continue
            del self._accepted_media[asset_id]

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

        desired, visuals = self._filmstrip_plan_state()
        signature = tuple(sorted(desired))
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
        for token in tuple(self._filmstrip_subscriptions):
            if token in keep:
                continue
            subscription = self._filmstrip_subscriptions.pop(token)
            self._filmstrip_requests.pop(token, None)
            self._filmstrip_owner.mark_stale(subscription)
        self._filmstrip_requests = dict(desired)
        new_tokens = [
            token
            for token in desired
            if token not in self._filmstrip_subscriptions
            and token not in self._filmstrip_images
            and self._filmstrip_states.get(token) != "failed"
        ]
        if new_tokens:
            new_requests = tuple(
                self._filmstrip_requests[token] for token in new_tokens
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
                if token not in self._filmstrip_requests:
                    continue
                self._filmstrip_subscriptions[token] = subscription
        return desired, visuals, self._has_unresolved(desired)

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
            and token not in self._filmstrip_images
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
    ]:
        projection = getattr(self._render_owner, "projection", None)
        if projection is None:
            return {}, ()
        plans: dict[str, _TimelineFilmstripPlan] = projection._filmstrip_plans
        scope = None if self._plan is None else self._plan.scope
        desired: dict[str, TimelineFilmstripSampleRequest] = {}
        visuals: list[_TimelineFilmstripVisual] = []
        for card_visual_key in sorted(plans):
            plan = plans[card_visual_key]
            samples: list[_TimelineFilmstripSample] = []
            for cell in plan.cells:
                identity = self._filmstrip_identity(plan, cell.timeline_time)
                if identity is None or scope is None:
                    samples.append(_filmstrip_sample("pending", cell))
                    continue
                token = _filmstrip_token(identity)
                existing = self._filmstrip_requests.get(token)
                if existing is None:
                    existing = TimelineFilmstripSampleRequest(
                        scope=scope,
                        generation=self._filmstrip_generation,
                        identity=identity,
                    )
                desired[token] = existing
                if token in self._filmstrip_images:
                    samples.append(_filmstrip_sample("ready", cell, token))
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
        return desired, tuple(visuals)

    def _filmstrip_identity(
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
            layer = resolve_clip_video_sample(
                self._project,
                plan.primary_clip_id,
                timeline_time,
            )
            if (
                layer.asset_id != plan.asset_id
                or layer.stream_id != plan.stream_id
            ):
                return None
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
                    stream.presentation_offset + layer.sample_time
                ),
                presentation_offset=stream.presentation_offset,
                display_transform=stream.display_transform,
                display_width_pixels=plan.sample_width_pixels,
                display_height_pixels=plan.sample_height_pixels,
                implementation_revision=(
                    TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION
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
        if request is None or request != delivery.request:
            return
        if delivery.lifecycle is MediaSampleLifecycle.READY:
            artifact = delivery.result.artifact
            if artifact is None:
                return
            self._filmstrip_images[token] = _qimage_from_artifact(artifact)
            self._filmstrip_states[token] = "ready"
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
        else:
            return
        self._filmstrip_subscriptions.pop(token, None)
        # Real progress earns a fresh retry budget so capacity freed by this
        # completion can recover the remaining queued samples by itself.
        self._filmstrip_retry_attempts = 0
        if self._has_unresolved(self._filmstrip_requests):
            self._schedule_filmstrip_retry()
        self._schedule_filmstrip_publish()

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
        _, visuals = self._filmstrip_plan_state()
        self._publish_filmstrip_visuals(visuals)

    def _publish_filmstrip_visuals(
        self,
        visuals: tuple[_TimelineFilmstripVisual, ...],
    ) -> None:
        live = {
            sample.token
            for visual in visuals
            for sample in visual.samples
            if sample.state == "ready"
        }
        images = {
            token: self._filmstrip_images[token]
            for token in live
            if token in self._filmstrip_images
        }
        set_images = getattr(self._render_view, "_set_filmstrip_images", None)
        if callable(set_images):
            set_images(images)
        accepted = self._render_owner.publish_filmstrip(
            visuals,
            expected_renderer_epoch=self._render_owner.renderer_epoch,
            expected_render_generation=self._render_owner.render_generation,
        )
        if accepted is not None:
            self._render_view._set_render_envelope(accepted)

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


def _signature_revision(signature: object) -> int:
    """Stable non-negative revision derived from the file revision signature.

    Observation deliveries carry a monotonic batch counter, but that counter is
    re-minted on every re-observation of an unchanged file. Sample identity
    must follow the *file* revision so valid images survive a Project edit that
    merely re-establishes acceptance.
    """

    digest = hashlib.sha1(repr(signature).encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


def _filmstrip_sample(
    state: str,
    cell: _TimelineFilmstripCell,
    token: str = "",
) -> _TimelineFilmstripSample:
    return _TimelineFilmstripSample(
        token=token if state == "ready" else "",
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


__all__: list[str] = []
