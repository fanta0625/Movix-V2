from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Callable

try:
    from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the viewer."
        ) from error
    raise

from shiboken6 import isValid

from movix.app import (
    AVPreviewCoordinator,
    AVPreviewState,
    AudioDeviceRunState,
    CommandId,
    DecodeSourceKind,
    DecodeStreamFacts,
    MonotonicPlaybackClock,
    PlaybackClockKind,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackPortFailure,
    PlaybackStatus,
    PreviewCommandObservation,
    PreviewProgramPreflightResult,
    PreviewQualityChoice,
    ProjectSession,
    ProxyWorkState,
    RuntimeDecodeSourceResolver,
    RecordRange,
    RecordRangeSession,
    VisualStatus,
    evaluate_preview_program_preflight,
)
from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackTargetKind,
)
from movix.app.proxy_feedback import ProxyPlaybackSample
from movix.app.proxy_policy import (
    ProxyPolicyOwner,
    ProxySourceContext,
    proxy_context_from_stream_facts,
)
from movix.app.runtime_decode_source import decode_stream_facts
from movix.media.proxy_policy import ProxyMode
from movix.app.media_observation_planning import (
    _build_media_observation_batch_plan_with_result,
)
from movix.core import (
    EntityId,
    FrameRate,
    MediaValidationState,
    Project,
    Time,
    create_cover_content_digest,
)
from movix.media import (
    AssetObservedMedia,
    BackgroundDecodePause,
    CadenceProbeMode,
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationOwner,
    background_decode_pause,
)
from .audio_playback import PyAVAudioDecoderAdapter, QtAudioDeviceAdapter
from .av_preview_controller import QtAVPreviewController
from .preview_panel import ReferencePreviewPanel
from .real_media import PyAVVideoDecoderAdapter


_PREVIEW_ADMISSION_CATEGORY = "preview_admission_failure"
_PREVIEW_ADMISSION_ORIGIN = "workspace_preview_runtime"
# The transient placeholder published while an admission is still in flight.
# It shares the blocked/ERROR shape with a real failure but is not one: a seek
# during the pending window keeps its target and is applied after admission.
_PREVIEW_PENDING_CODE = "media_observation_pending"
_PREVIEW_ADMISSION_FALLBACK = "preview_admission_unavailable"
_PREVIEW_ADMISSION_FALLBACK_MESSAGE = "Preview admission is unavailable."
# One bounded coalescing window for a continuous scrub. A not-yet-executed
# scrub target is merged into the single latest target and submitted at most
# once per window (and only when no scrub seek is in flight). The window is
# long enough that pointer samples merge instead of each producing a
# generation, and short enough that the newest target is never visibly late.
# It also lets the just-accepted frame be painted before the next seek clears
# the panel, without changing any generation/media invalidation rule.
_SCRUB_COALESCE_FLUSH_MS = 50
# Bounded idle window before the stage badge returns from the "background
# verification paused" notice to the plain "Verifying media" notice. It is one
# deferred projection, not a scheduler: no decode demand is re-submitted and no
# media state changes.
_VERIFICATION_PAUSE_NOTICE_IDLE_MS = 250
_PREVIEW_PLAN_CODES = frozenset(
    {
        "invalid_project_type",
        "core_graph_invalid",
        "project_snapshot_mismatch",
        "project_id_mismatch",
        "sequence_id_mismatch",
        "graph_id_mismatch",
        "negative_time",
        "range_empty",
        "range_reversed",
        "range_starts_at_or_after_eos",
        "range_crosses_eos",
        "audio_only_program",
        "independent_audio_clip",
        "unrecognized_core_object",
        "unrecognized_core_enum",
        "required_semantic_fact_missing",
    }
)
_PREVIEW_DELIVERY_CODES = frozenset(
    {
        "unsupported_locator",
        "target_not_addressable_on_host",
        "invalid_location",
        "media_file_missing",
        "media_access_denied",
        "media_not_file",
        "media_open_failed",
        "media_probe_failed",
        "media_dependency_missing",
        "observation_changed",
        "cadence_evidence_incomplete",
        "worker_failed",
    }
)
_PREVIEW_PREFLIGHT_CODES = frozenset(
    {
        "media_missing",
        "media_offline",
        "media_changed",
        "media_observation_unknown",
        "media_observation_failed",
        "media_validation_pending",
        "media_validation_failed",
        "media_decode_failed",
        "media_decode_unknown",
        "binding_missing",
        "binding_index_mismatch",
        "binding_kind_mismatch",
        "binding_format_id_mismatch",
        "source_presentation_timing_missing",
        "source_declaration_fact_missing",
        "source_declaration_mismatch",
        "video_coded_raster_missing",
        "video_pixel_aspect_ratio_missing",
        "capability_unsupported",
        "capability_unknown",
        "consumer_kind_mismatch",
        "correlation_component_mismatch",
        "foreign_origin_component",
        "component_revision_mismatch",
        "missing_asset_evidence",
        "duplicate_asset_evidence",
        "unexpected_asset_evidence",
        "contradictory_asset_evidence",
        "missing_stream_evidence",
        "duplicate_stream_evidence",
        "unexpected_stream_evidence",
        "contradictory_stream_evidence",
        "missing_capability_evidence",
        "duplicate_capability_evidence",
        "unexpected_capability_evidence",
        "contradictory_capability_evidence",
        "color_confirmation_required",
        "color_conflict",
        "color_unsupported",
        "color_unknown",
        "color_stale",
        "color_binding_mismatch",
        "lut_missing",
        "lut_size_mismatch",
    }
)
_PREVIEW_ADMISSION_MESSAGES = {
    **{
        code: "Preview project admission is invalid."
        for code in _PREVIEW_PLAN_CODES
    },
    **{
        code: "Preview media observation failed."
        for code in _PREVIEW_DELIVERY_CODES
    },
    **{
        code: "Preview media preflight is blocked."
        for code in _PREVIEW_PREFLIGHT_CODES
    },
    "media_validation_pending": (
        "Preview blocked: media verification is still running for this Asset."
    ),
    "media_validation_failed": (
        "Preview blocked: media verification failed for this Asset; retry or "
        "relink it."
    ),
    "color_confirmation_required": (
        "Preview blocked: confirm the input color for this video source."
    ),
    "color_conflict": (
        "Preview blocked: the source reports conflicting color metadata."
    ),
    "color_unsupported": (
        "Preview blocked: the source is outside the supported SDR BT.709 "
        "limited envelope."
    ),
    "color_unknown": (
        "Preview blocked: the source color cannot be classified from fresh "
        "evidence."
    ),
    "color_stale": (
        "Preview blocked: the saved input color decision is stale for the "
        "changed media."
    ),
    "color_binding_mismatch": (
        "Preview blocked: the source color evidence no longer matches the "
        "bound stream."
    ),
    "lut_missing": (
        "Preview blocked: the applied creative LUT is not available in the "
        "LUT library. Re-import it or remove the LUT from the Clip."
    ),
    "lut_size_mismatch": (
        "Preview blocked: the applied creative LUT content does not match the "
        "recorded grid size."
    ),
}
_PREVIEW_PLAYBACK_CAUGHT_CODES = {
    "coordinator": "preview_playback_coordinator_exception",
    "audio_worker": "preview_playback_audio_worker_exception",
    "video_worker": "preview_playback_video_worker_exception",
    "port": "preview_playback_port_exception",
}
_PREVIEW_PLAYBACK_CAUGHT_KINDS = {
    "coordinator": "playback",
    "audio_worker": "media",
    "video_worker": "media",
    "port": "playback",
}
_PREVIEW_PLAYBACK_PORT_TYPED_CODES = {
    (PlaybackErrorKind.AUDIO_DEVICE, "audio_output_device_missing"),
    (PlaybackErrorKind.AUDIO_DEVICE, "audio_output_fatal"),
    (PlaybackErrorKind.AUDIO_DEVICE, "audio_output_format_unsupported"),
    (PlaybackErrorKind.AUDIO_DEVICE, "audio_output_io_failed"),
    (PlaybackErrorKind.AUDIO_DEVICE, "audio_output_open_failed"),
    (PlaybackErrorKind.MEDIA, "media_target_not_addressable"),
    (PlaybackErrorKind.MEDIA, "unsupported_media_target"),
    (PlaybackErrorKind.PLAYBACK, "playback_buffer_discontinuity"),
    (PlaybackErrorKind.PLAYBACK, "playback_buffer_payload_invalid"),
    (PlaybackErrorKind.PLAYBACK, "playback_clock_invalid"),
    (PlaybackErrorKind.PLAYBACK, "playback_device_epoch_mismatch"),
}


@dataclass(frozen=True, slots=True)
class _PreviewCorrelationSnapshot:
    """Immutable identity captured for one Preview admission request."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    request_id: str
    request_revision: int
    batch: str = "-"
    batch_revision: int | None = None
    subscription: str = "-"


@dataclass(frozen=True, slots=True)
class _PreviewAdmission:
    """Private owner snapshot retained while one admission is in flight."""

    project: Project
    plan: object | None
    correlation: _PreviewCorrelationSnapshot


class _ObservationSignals(QObject):
    completed = Signal(object)


@dataclass(frozen=True, slots=True)
class CoverFrameCapture:
    """One accepted Program picture eligible as this Sequence's cover.

    Produced only from the accepted canvas frame the formal Workspace is
    currently presenting: no monitor draft, no loading/error placeholder and no
    source-monitor picture can become a cover.

    The candidate carries the identity it was captured with -- tab session,
    runtime, Project revision, program-content digest and accepted frame
    generation -- so confirmation can prove the picture still describes this
    Project. Nothing here is derived again later: a candidate whose revision or
    digest no longer matches is a stale candidate, not a fresh poster.
    """

    frame_time: Time
    png: bytes
    width: int
    height: int
    project_revision: int
    content_digest: str
    session_id: str
    runtime_id: str
    frame_generation: int


def _cover_png(image: object) -> bytes | None:
    """Encode one accepted QImage as PNG, or ``None`` when unencodable."""

    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    if image is None or image.isNull():
        return None
    payload = QByteArray()
    device = QBuffer(payload)
    if not device.open(QIODevice.OpenModeFlag.WriteOnly):
        return None
    try:
        if not image.save(device, "PNG"):
            return None
    finally:
        device.close()
    data = bytes(payload)
    return data or None


class _WorkspacePreviewRuntime(QObject):
    """Exact per-tab Preview composition; AVPreviewCoordinator owns all state."""

    _teardown_requested = Signal()
    # Runtime-only projection of this tab's interaction pause. The Media Panel
    # and the stage badge re-read the derived status when it flips; it is never
    # a Project fact and never changes media evidence.
    background_decode_paused_changed = Signal(bool)
    # One proxy generation status change that can change this tab's physical
    # decode source, delivered from the generation worker to this owner's
    # thread before the Preview re-resolves its current demand. The published
    # proxy revision travels with it so a *different* verified artefact is a
    # real decode-source change while a repeated notification of the same one
    # is not.
    _proxy_work_ready = Signal(str, object)

    def __init__(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        project: Project,
        project_revision: int,
        session: ProjectSession,
        project_path: Path,
        panel: ReferencePreviewPanel,
        parent: QObject,
        transport_callback: Callable[[CommandId], None],
        seek_callback: Callable[[Time], None],
        observation_callback: Callable[[PreviewCommandObservation], None],
        observation_owner: MediaObservationOwner,
        transport_position_callback: (
            Callable[[PreviewCommandObservation], None] | None
        ) = None,
        scrub_callback: Callable[[bool], None] | None = None,
        diagnostics_observer: object | None = None,
        playback_arbiter: PlaybackExclusionArbiter | None = None,
        decode_source_resolver: RuntimeDecodeSourceResolver | None = None,
        proxy_policy: ProxyPolicyOwner | None = None,
    ) -> None:
        super().__init__(parent)
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._session = session
        self._owner = parent
        self._observation_owner = observation_owner
        self._decode_source_resolver = decode_source_resolver
        self._proxy_policy = proxy_policy
        self._proxy_policy_listener = None
        if proxy_policy is not None:
            self._proxy_policy_listener = self._proxy_policy_changed
            proxy_policy.add_listener(self._proxy_policy_listener)
        self._proxy_scheduler_listener = None
        if proxy_policy is not None:
            # The scheduler owns generation; this runtime only notices when one
            # of *its* Asset's proxies becomes usable, because that changes the
            # physical decode source of a value-identical demand. The listener
            # runs on the generation worker, so the reaction travels through
            # this object's queued signal.
            try:
                scheduler = proxy_policy.scheduler
            except (TypeError, RuntimeError):
                scheduler = None
            if scheduler is not None:
                self._proxy_scheduler_listener = self._proxy_work_changed
                scheduler.add_status_listener(self._proxy_scheduler_listener)
        # One bounded READY guard of the *current* demand: at most one entry per
        # contributing Asset (its last published proxy revision), and the whole
        # record is dropped when the demand changes or the label ends.
        self._proxy_refresh_demand: object | None = None
        self._proxy_refresh_issued: dict[str, str | None] = {}
        self._decode_source_facts: dict[
            tuple[str, int], DecodeStreamFacts
        ] = {}
        self._playback_arbiter = playback_arbiter
        self._project = project
        self._project_id = project.id
        self._project_revision = project_revision
        self._project_path = project_path
        self._panel = panel
        self._transport_callback = transport_callback
        self._seek_callback = seek_callback
        self._observation_callback = observation_callback
        self._transport_position_callback = transport_position_callback
        self._scrub_callback = scrub_callback
        self._diagnostics_observer = diagnostics_observer
        self._closed = False
        self._teardown_error: BaseException | None = None
        self._coordinator: AVPreviewCoordinator | None = None
        self._controller: QtAVPreviewController | None = None
        self._video_decoder: PyAVVideoDecoderAdapter | None = None
        self._audio_decoder: PyAVAudioDecoderAdapter | None = None
        self._blocked_state: AVPreviewState | None = None
        self._batch_subscription: MediaObservationBatchSubscription | None = None
        self._batch_plan = None
        self._pending_admission_poll = QTimer(self)
        self._pending_admission_poll.setInterval(100)
        self._pending_admission_poll.timeout.connect(
            self._poll_pending_admission
        )
        self._request_revision = 0
        self._request_id = "-"
        self._active_admission: _PreviewAdmission | None = None
        self._scrub_was_playing = False
        self._scrub_coalescing_active = False
        self._scrub_target: Time | None = None
        self._scrub_pending_target: Time | None = None
        self._scrub_submitted_target: Time | None = None
        self._scrub_seek_in_flight = False
        self._scrub_in_flight_generation: int | None = None
        self._scrub_flush_scheduled = False
        # Interaction-owned background-decode pauses. Preview is the path the
        # user is watching, so a live scrub or playback parks physical
        # FULL_SCAN verification, Timeline prefetch and representative
        # thumbnails. Both tokens are runtime-only and never touch Project,
        # history, dirty or revision state.
        self._scrub_pause: BackgroundDecodePause | None = None
        self._playback_pause: BackgroundDecodePause | None = None
        self._background_pauses_ended = False
        self._background_decode_paused = False
        # Mirror of the accepted admission's evidence level: True while the
        # Program is shown from quick evidence and still awaits FULL_SCAN.
        self._provisional_media_verification = False
        # The stage badge keeps the non-blocking pause notice for one bounded
        # idle window after the interaction ends, so a short scrub does not
        # flash between two badges.
        self._stage_pause_notice = False
        self._stage_pause_notice_generation = 0
        self._is_foreground = True
        self._last_forwarded_observation: PreviewCommandObservation | None = None
        self._observation_forward_scheduled = False
        self._transport_position_scheduled = False
        self._last_transport_position: Time | None = None
        self._edit_rate: FrameRate | None = None
        self._duration: Time = Time.zero()
        # Session-only preview raster quality of this tab.  It is remembered
        # across Preview stack refreshes (an edit recompiles the coordinator) and
        # is never persisted, never Project data and never Export state.
        self._preview_quality_choice = PreviewQualityChoice.AUTO
        self._preview_raster_scale = Fraction(1)
        self._monitor_display_pixels: tuple[int, int] | None = None
        self._record_range_session = RecordRangeSession()
        # Session-only candidate review. While a candidate preview is active the
        # Program Monitor shows the isolated candidate Project and the real
        # Program position/playhead/cover capture/record range stay untouched.
        self._candidate_preview_active = False
        self._candidate_preview_observation: (
            PreviewCommandObservation | None
        ) = None
        # One forced re-admission after a review: the restored Project may have
        # the same revision and path as before, and the Monitor must still
        # rebuild the real Program instead of reusing the candidate's.
        self._force_refresh_once = False
        self._panel.step_next_requested.connect(self.step_next)
        self._panel.step_prev_requested.connect(self.step_previous)
        self._panel.scrub_started.connect(self.start_scrub)
        self._panel.scrub_updated.connect(self.update_scrub)
        self._panel.scrub_released.connect(self.release_scrub)
        if self._playback_arbiter is not None:
            self._playback_arbiter.register_program(self._on_arbiter_pause)
        self._retired_admission: tuple[str, _PreviewAdmission] | None = None
        self._playback_correlation: _PreviewCorrelationSnapshot | None = None
        self._signals = _ObservationSignals(self)
        self._signals.completed.connect(
            self._observed_batch,
            Qt.ConnectionType.QueuedConnection,
        )
        self._teardown_requested.connect(
            self._teardown_on_owner_thread,
            Qt.ConnectionType.BlockingQueuedConnection,
        )
        self._proxy_work_ready.connect(
            self._refresh_decode_source_after_proxy_ready,
            Qt.ConnectionType.QueuedConnection,
        )
        panel.play_requested.connect(self._toggle_requested)
        panel.pause_requested.connect(self._toggle_requested)
        panel.retry_requested.connect(self._retry_requested)
        panel.seek_requested.connect(self._seek_requested)
        panel.record_in_requested.connect(self.mark_record_in)
        panel.record_out_requested.connect(self.mark_record_out)
        panel.clear_record_range_requested.connect(self.clear_record_range)
        panel.preview_quality_changed.connect(self._preview_quality_requested)
        panel.monitor_display_pixels_changed.connect(
            self._monitor_display_pixels_changed
        )
        panel.preview_display_cost_measured.connect(
            self._preview_display_cost_measured
        )
        self._subscribe_batch(project, project_revision)

    @property
    def coordinator(self) -> AVPreviewCoordinator | None:
        return self._coordinator

    @property
    def controller(self) -> QtAVPreviewController | None:
        return self._controller

    @property
    def panel(self) -> ReferencePreviewPanel:
        return self._panel

    @property
    def is_closed(self) -> bool:
        return self._closed

    def cover_frame_capture(self) -> CoverFrameCapture | None:
        """Return the accepted Program picture, or ``None`` when ineligible.

        Eligibility is the product rule of EDL-UC-001, not "whatever is on
        screen": the runtime must be open and admitted, no monitor parameter
        draft may be live, the accepted frame must be the Program canvas frame
        of the current accepted state, and the encoded picture must exist. A
        loading, error, stale or source-monitor picture therefore never becomes
        a cover candidate.
        """

        if self._closed or self._blocked_state is not None:
            return None
        if self._candidate_preview_active:
            # A candidate's picture is never this Project's poster frame.
            return None
        coordinator = self._coordinator
        if coordinator is None:
            return None
        if coordinator.monitor_draft is not None:
            return None
        state = coordinator.state
        if (
            state.error is not None
            or state.visual_status is not VisualStatus.FRAME
            or state.frame is None
            or state.video_request is None
        ):
            return None
        # The panel only presents this one Program canvas frame, so the accepted
        # identity of the state is the only picture that may be captured: a
        # retained frame across an invalidated contribution is refused here.
        frame = self._panel.qt_av_frame
        if frame is None or frame.frame != state.frame:
            return None
        if frame.frame.generation != state.generation:
            return None
        if frame.request.timeline_time != state.video_time:
            return None
        if not self._panel.has_preview_image:
            return None
        png = _cover_png(frame.image)
        if png is None:
            return None
        observation = self._session.observe()
        return CoverFrameCapture(
            frame_time=frame.request.timeline_time,
            png=png,
            width=frame.image.width(),
            height=frame.image.height(),
            project_revision=observation.state.project_revision,
            content_digest=create_cover_content_digest(observation.project),
            session_id=self._session_id,
            runtime_id=self._runtime_id,
            frame_generation=frame.frame.generation,
        )

    @property
    def project_path(self) -> Path:
        return self._project_path

    @property
    def is_blocked(self) -> bool:
        """Return whether admission failed and the runtime holds no Program."""

        return self._blocked_state is not None

    @property
    def is_pending_admission(self) -> bool:
        """Return whether the blocked state is the transient pending window."""

        state = self._blocked_state
        if state is None or state.error is None:
            return False
        return state.error.code == _PREVIEW_PENDING_CODE

    def observe_preview(self) -> PreviewCommandObservation:
        if self._candidate_preview_active:
            # A candidate preview never publishes its own position as this
            # tab's Program position: the real playhead, selection and command
            # state stay exactly where they were before the review started.
            snapshot = self._candidate_preview_observation
            if snapshot is not None:
                return snapshot
        state = self._state
        return PreviewCommandObservation(
            self._tab_id,
            self._session_id,
            self._runtime_id,
            self._runtime_generation,
            state.playback_status,
            state.requested_playing,
            state.video_time,
        )

    def _on_controller_state_observed(self, state: object) -> None:
        """Route a changed accepted Program position onward to the Timeline.

        The controller emits this after each ``display_state`` call. Any
        position change is delivered to the transport chain, not only a
        ``PLAYING`` advance, so a pause or EOS reached while a Timeline gesture
        owns input is still recorded (and later caught up). A re-published,
        unchanged position is only forwarded through the general observation
        callback, so a Timeline-side playhead change cannot be clobbered.
        """

        if self._closed:
            return
        self._maybe_resolve_scrub(state)
        self._sync_background_pauses()
        self._clear_proxy_refresh_issue(state)
        video_time = getattr(state, "video_time", None)
        if video_time is not None:
            if self._last_transport_position is None:
                # The first observed position is the baseline, not an advance;
                # only a later change may move the Timeline playhead.
                self._last_transport_position = video_time
            elif video_time != self._last_transport_position:
                self._last_transport_position = video_time
                self._deliver_transport_position()
        self._forward_observation()

    def _clear_proxy_refresh_issue(self, state: object) -> None:
        """Drop the proxy refresh guard entries that are no longer current.

        The guard only suppresses a repeated READY of the same artefact while
        the refresh it caused is still the current, unanswered demand. It is
        recorded per *contributing Asset* of that demand (never one shared
        slot, which interleaved READYs of two layers would bypass), so a new
        demand or a terminal transport state drops the whole record, and a
        picture that now decodes one Asset from its proxy drops only that
        Asset's entry. A later generation (or a retried one) is therefore never
        blocked by an earlier notification.
        """

        demand = self._proxy_refresh_demand
        if demand is None:
            return
        request = getattr(state, "video_request", None)
        status = getattr(state, "playback_status", None)
        if (
            request != demand
            or status in (PlaybackStatus.ERROR, PlaybackStatus.CLOSED)
        ):
            self._proxy_refresh_demand = None
            self._proxy_refresh_issued.clear()
            return
        for asset_id in tuple(self._proxy_refresh_issued):
            if self._presented_from_proxy(state, asset_id):
                self._proxy_refresh_issued.pop(asset_id, None)

    def _deliver_transport_position(self) -> None:
        """Schedule one coalesced route of the accepted Program position.

        Deferring keeps the shell's router/Timeline work outside the Preview
        owner's seek/refresh transaction and off the pointer gesture stack; the
        delivered value is always the owner's latest accepted position.
        """

        if self._closed or self._transport_position_scheduled:
            return
        if self._candidate_preview_active:
            return
        self._transport_position_scheduled = True
        QTimer.singleShot(0, self._flush_transport_position)

    def _flush_transport_position(self) -> None:
        self._transport_position_scheduled = False
        if self._closed or not isValid(self):
            return
        try:
            observation = self.observe_preview()
        except RuntimeError:
            return
        if self._transport_position_callback is None:
            return
        self._transport_position_callback(observation)

    def _forward_observation(self) -> None:
        """Schedule one coalesced forward of the accepted Preview observation.

        Only the latest owner state is delivered, and a repeated observation is
        dropped. Deferring keeps the shell's router/Timeline work outside the
        Preview owner's own refresh transaction and off the pointer gesture
        call stack.
        """

        if self._closed or self._observation_forward_scheduled:
            return
        if self._candidate_preview_active:
            return
        self._observation_forward_scheduled = True
        QTimer.singleShot(0, self._deliver_observation_forward)

    def _deliver_observation_forward(self) -> None:
        self._observation_forward_scheduled = False
        if self._closed or not isValid(self):
            return
        try:
            observation = self.observe_preview()
        except RuntimeError:
            return
        if observation == self._last_forwarded_observation:
            return
        self._last_forwarded_observation = observation
        self._observation_callback(observation)

    def invoke_preview(
        self, command_id: CommandId
    ) -> tuple[PreviewCommandObservation, PlaybackError | None]:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        if self._coordinator is None:
            return self.observe_preview(), self._state.error
        self._reset_scrub_coalescing()
        if command_id is CommandId.PLAYBACK_TOGGLE:
            if self._coordinator.state.requested_playing:
                state = self._coordinator.pause()
                if self._playback_arbiter is not None:
                    self._playback_arbiter.notify_paused(
                        PlaybackTargetKind.PROGRAM
                    )
            else:
                state = self._coordinator.play()
                if self._playback_arbiter is not None:
                    self._playback_arbiter.notify_playing(
                        PlaybackTargetKind.PROGRAM
                    )
        elif command_id is CommandId.PLAYBACK_BEGIN:
            state = self._coordinator.seek(Time.zero())
        elif command_id is CommandId.PLAYBACK_RETRY:
            if (
                self._coordinator.state.requested_playing
                and self._playback_arbiter is not None
            ):
                self._playback_arbiter.notify_playing(
                    PlaybackTargetKind.PROGRAM
                )
            state = self._coordinator.retry()
            if (
                state.requested_playing
                and self._playback_arbiter is not None
                and self._playback_arbiter.active_target is not PlaybackTargetKind.PROGRAM
            ):
                self._playback_arbiter.notify_playing(
                    PlaybackTargetKind.PROGRAM
                )
        else:
            raise ValueError("command_id is not a Preview command")
        self._sync_background_pauses()
        if self._controller is not None:
            self._controller.display_state(state)
        error = state.error if state.playback_status is PlaybackStatus.ERROR else None
        return self.observe_preview(), error

    def set_monitor_effect_bypass(
        self, bypass: frozenset[tuple[str, str]]
    ) -> AVPreviewState | None:
        """Apply session-only monitor bypass without writing Project state.

        The preview runtime owns the forwarding so Qt product code never holds
        or reaches through a coordinator object directly. A closed runtime or a
        closing coordinator returns None and publishes nothing.
        """

        if self._closed:
            return None
        coordinator = self._coordinator
        if coordinator is None:
            return None
        try:
            state = coordinator.set_monitor_effect_bypass(frozenset(bypass))
        except RuntimeError:
            return None
        if self._controller is not None:
            self._controller.display_state(state)
        return state

    def set_monitor_color_bypass(
        self, bypass: frozenset[str]
    ) -> AVPreviewState | None:
        """Apply session-only basic-grading bypass without writing Project state."""

        if self._closed:
            return None
        coordinator = self._coordinator
        if coordinator is None:
            return None
        try:
            state = coordinator.set_monitor_color_bypass(frozenset(bypass))
        except RuntimeError:
            return None
        if self._controller is not None:
            self._controller.display_state(state)
        return state

    def set_monitor_draft(self, draft: object | None) -> AVPreviewState | None:
        """Apply one session-only monitor draft without writing Project state.

        The runtime forwards the one draft value to the coordinator, which owns
        the only live monitor draft of this tab session. A closed runtime or a
        closing coordinator returns None and publishes nothing.
        """

        if self._closed:
            return None
        coordinator = self._coordinator
        if coordinator is None:
            return None
        try:
            state = coordinator.set_monitor_draft(draft)
        except RuntimeError:
            return None
        if self._controller is not None:
            self._controller.display_state(state)
        return state

    @property
    def candidate_preview_active(self) -> bool:
        """Whether this Monitor is currently showing a candidate review."""

        return self._candidate_preview_active

    def enter_candidate_preview(
        self,
        project: Project,
        *,
        label: str = "",
    ) -> PreviewCommandObservation:
        """Show one isolated candidate Project in this tab's Program Monitor.

        The value is a candidate-only copy of this tab's Project (it is built
        by the same candidate primitive the commit uses), so no second Project
        owner exists and the preview admission path is reused unchanged: media
        observation, preflight, Program compile, decode and compositing are the
        same production stack the real Program uses. While the review is active
        the runtime publishes no Program position and no cover frame for the real
        Project, never derives its record range from the candidate, and routes
        review transport intents to the candidate alone. The next committed
        Project change or an explicit ``exit_candidate_preview`` restores the
        real Program.
        """

        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if project.id != self._project_id:
            raise ValueError(
                "a candidate preview must describe this tab's Project identity"
            )
        if not self._candidate_preview_active:
            self._candidate_preview_observation = self.observe_preview()
        self._candidate_preview_active = True
        self._panel.set_candidate_preview(True, label)
        self._invalidate_batch(stale=True)
        self._project = project
        self._subscribe_batch(project, self._project_revision)
        return self.observe_preview()

    def exit_candidate_preview(self) -> PreviewCommandObservation | None:
        """Leave the review and force the next refresh to re-admit the Project.

        The caller refreshes the real Project right after this call, so the
        Monitor returns to the committed Program with the same position,
        transport intent and media admission the real Project has.
        """

        if not self._candidate_preview_active:
            return None
        self._candidate_preview_active = False
        self._panel.set_candidate_preview(False, "")
        # Force the following refresh (same revision and path) to take the full
        # re-admission path instead of the equal-revision shortcut.
        self._force_refresh_once = True
        observation = self._candidate_preview_observation
        self._candidate_preview_observation = None
        return observation if observation is not None else self.observe_preview()

    def refresh_project(
        self,
        project: Project,
        project_path: Path,
        project_revision: int | None = None,
    ) -> PreviewCommandObservation:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        if not isinstance(project_path, Path) or not project_path.is_absolute():
            raise ValueError("project_path must be an absolute Path")
        if self._candidate_preview_active:
            # A committed Project change always ends the review: the candidate
            # it showed no longer describes this tab.
            self.exit_candidate_preview()
        self._reset_scrub_coalescing()
        if project.id != self._project_id:
            raise ValueError("preview Project identity cannot change")
        if not hasattr(project, "get_timeline"):
            project.timeline
        else:
            project.get_timeline(project.sequence.timeline_id)
        if project_revision is None:
            project_revision = self._session.observe().state.project_revision

        # Workspace projection can replay the same tab state when another
        # consumer (for example the Timeline renderer) has not accepted its
        # envelope yet.  Refreshing the same Project revision would invalidate
        # an otherwise healthy decoder and expose a needless Loading state.
        # Project revision and path are the runtime identity for this refresh;
        # a changed value still takes the full stale/cancel/re-admit path below.
        if (
            project_revision == self._project_revision
            and project_path == self._project_path
            and not self._force_refresh_once
        ):
            return self.observe_preview()
        self._force_refresh_once = False

        if self._coordinator is not None:
            state = self._coordinator._begin_refresh()
            if self._controller is not None:
                self._controller.display_state(state)

        self._invalidate_batch(stale=True)
        self._project = project
        self._project_revision = project_revision
        self._project_path = project_path
        self._subscribe_batch(project, project_revision)
        return self.observe_preview()

    def _seek(self, at: Time) -> PreviewCommandObservation:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        self._reset_scrub_coalescing()
        edit_rate = self._coordinator.edit_rate if self._coordinator is not None else self._edit_rate
        if edit_rate is None:
            edit_rate = FrameRate(30, 1)
        aligned = Time.frames(self._frame_index(at, edit_rate), edit_rate)

        if self._blocked_state is not None:
            duration = self._duration
            if duration > Time.zero() and aligned >= duration:
                aligned = duration
            self._blocked_state = replace(
                self._blocked_state,
                position=aligned,
                video_time=aligned,
            )
            self._panel.set_av_preview_state(
                self._with_session_preview_quality(self._blocked_state)
            )
            observation = self.observe_preview()
            self._forward_observation()
            self._deliver_transport_position()
            return observation

        if self._coordinator is not None and self._controller is not None:
            self._controller.display_state(self._coordinator.seek(at))
        observation = self.observe_preview()
        self._forward_observation()
        self._deliver_transport_position()
        return observation

    def step_next(self) -> PreviewCommandObservation:
        """Step to next discrete program frame using Sequence edit rate.

        Enforces PM-REQ-034 - PM-REQ-038:
        - Advances on the sequence edit rate grid.
        - Steps through gaps without synthesizing fake video frames.
        - Steps into explicit EOS and stops at the duration EOS boundary.
        - In error state, moves playhead while strictly preserving error status/placeholder.
        """
        if self._closed:
            return self.observe_preview()
        if (
            self._coordinator is not None
            and self._coordinator.state.playback_status is not PlaybackStatus.ERROR
            and self._coordinator.state.requested_playing
        ):
            self.invoke_preview(CommandId.PLAYBACK_TOGGLE)

        edit_rate = (
            self._coordinator.edit_rate
            if self._coordinator is not None
            else self._edit_rate
        )
        if edit_rate is None:
            edit_rate = FrameRate(30, 1)

        pos = self._current_position()
        duration = (
            self._coordinator.duration
            if self._coordinator is not None
            else self._duration
        )

        if duration <= Time.zero() or pos >= duration:
            # Reached legal EOS bound: strictly stops at duration
            return self._seek(duration)

        current_frame = self._frame_index(pos, edit_rate)
        next_frame = current_frame + 1
        target = Time.frames(next_frame, edit_rate)
        if target >= duration:
            target = duration

        return self._seek(target)

    def step_previous(self) -> PreviewCommandObservation:
        """Step to previous discrete program frame using Sequence edit rate.

        Enforces PM-REQ-034 - PM-REQ-038:
        - Steps backward on the sequence edit rate grid.
        - From EOS, returns to the last actual content frame.
        - In error state, moves playhead while strictly preserving error status/placeholder.
        """
        if self._closed:
            return self.observe_preview()
        if (
            self._coordinator is not None
            and self._coordinator.state.playback_status is not PlaybackStatus.ERROR
            and self._coordinator.state.requested_playing
        ):
            self.invoke_preview(CommandId.PLAYBACK_TOGGLE)

        edit_rate = (
            self._coordinator.edit_rate
            if self._coordinator is not None
            else self._edit_rate
        )
        if edit_rate is None:
            edit_rate = FrameRate(30, 1)

        pos = self._current_position()
        duration = (
            self._coordinator.duration
            if self._coordinator is not None
            else self._duration
        )
        one_frame = Time.frames(1, edit_rate)
        current_frame = self._frame_index(pos, edit_rate)

        if pos >= duration:
            target = max(Time.zero(), duration - one_frame)
        else:
            prev_frame = max(0, current_frame - 1)
            target = Time.frames(prev_frame, edit_rate)

        return self._seek(target)

    def _current_position(self) -> Time:
        if self._blocked_state is not None:
            return self._blocked_state.position
        if self._coordinator is not None:
            return self._coordinator.state.position
        return Time.zero()

    def start_scrub(self) -> None:
        """Enter continuous silent scrub mode; pauses playback sound."""
        if self._closed or self._coordinator is None:
            return
        self._scrub_was_playing = self._coordinator.state.requested_playing
        self._scrub_coalescing_active = True
        self._scrub_target = None
        self._scrub_pending_target = None
        self._scrub_submitted_target = None
        self._scrub_seek_in_flight = False
        self._scrub_in_flight_generation = None
        # A new gesture starts its own bounded window; a timer left over from
        # the previous gesture must not make its first sample look coalesced.
        self._scrub_flush_scheduled = False
        if self._scrub_callback is not None:
            self._scrub_callback(True)
        if self._scrub_was_playing:
            self._coordinator.pause()
            if self._controller is not None:
                self._controller.display_state(self._coordinator.state)
            if self._playback_arbiter is not None:
                self._playback_arbiter.notify_paused(PlaybackTargetKind.PROGRAM)
        self._sync_background_pauses()

    def update_scrub(self, target: Time) -> None:
        """Coalesce a continuous scrub target into bounded Preview work.

        The latest unconsumed target is kept while one scrub seek is in flight;
        intermediate targets are never replayed and no new seek is issued for
        them. The pending target is submitted at most once per bounded window
        after the in-flight demand resolves, so the decoder is not cancelled on
        every pointer sample while generation/media invalidation is unchanged.
        """
        if self._closed or self._coordinator is None:
            return
        if not self._is_foreground:
            # Only the current tab owns user-visible transport. A tab that lost
            # focus keeps its own Preview session untouched, matching the
            # discrete seek and scrub-release paths (PM-REQ-008, PM-REQ-021).
            return
        # Scrub remains paused/silent while updating target
        if self._coordinator.state.requested_playing:
            self._coordinator.pause()
        self._scrub_coalescing_active = True
        self._scrub_target = target
        if self._scrub_seek_in_flight or self._scrub_flush_scheduled:
            # One in-flight demand, or one bounded window already elapsed since
            # the last submit: the newest target waits for that window instead
            # of turning every pointer sample into a fresh generation.
            self._scrub_pending_target = target
            self._sync_background_pauses()
            return
        self._scrub_pending_target = None
        self._submit_scrub_seek(target)

    def release_scrub(self) -> None:
        """Release scrub; restores playing intent if was playing per PM-REQ-026.

        Release always requests the exact final target (a fresh seek if the
        latest target was only pending), then restores playback intent.
        """
        if self._closed or self._coordinator is None:
            return
        was_playing = getattr(self, "_scrub_was_playing", False)
        is_fg = getattr(self, "_is_foreground", True)
        self._scrub_was_playing = False
        final_target = self._scrub_target
        self._scrub_coalescing_active = False
        self._scrub_target = None
        self._scrub_pending_target = None
        if final_target is not None:
            # Release always asks for the exact final frame, even when the
            # target equals the one already submitted: that demand may have been
            # answered by a temporary near picture, which must be replaced
            # before playback intent is restored.
            self._submit_scrub_seek(final_target, exact=True)
        if self._scrub_callback is not None:
            self._scrub_callback(False)
        self._sync_background_pauses()
        if was_playing and is_fg:
            self.invoke_preview(CommandId.PLAYBACK_TOGGLE)

    def _submit_scrub_seek(self, target: Time, *, exact: bool = False) -> None:
        """Issue one authoritative seek for the current scrub target.

        An ERROR state is terminal until an explicit Retry or a discrete
        recovery seek. A coalesced scrub target must never be applied on top of
        it: ``AVPreviewCoordinator.seek`` would otherwise replace the failed
        target with a target that was never attempted, losing the preserved
        stable position (``PM-REQ-030``, AV Preview Contract §23.4).
        """
        assert self._coordinator is not None
        state = self._coordinator.state
        if state.playback_status is PlaybackStatus.ERROR:
            self._scrub_seek_in_flight = False
            self._scrub_in_flight_generation = None
            return
        if self._scrub_target_is_displayed_frame(state, target):
            # The coalesced target resolves to the edit frame already on
            # screen. Re-seeking would bump the generation and clear that
            # frame only to decode the identical one again, which is the
            # repeated clear the scrub path must avoid (``PM-REQ-028`` allows
            # skipping scrub requests). The displayed frame already is this
            # target's frame, so it is never replaced by a stale one.
            self._scrub_submitted_target = target
            self._scrub_seek_in_flight = False
            self._scrub_in_flight_generation = None
            return
        state = self._coordinator.seek(
            target,
            scrub=True,
            approximate=not exact,
        )
        self._scrub_submitted_target = target
        self._scrub_seek_in_flight = True
        self._scrub_in_flight_generation = state.generation
        if self._scrub_coalescing_active:
            # Rate-limit the drag to one scrub demand per bounded window, even
            # when an approximate picture arrives inside this very call.
            self._schedule_scrub_flush()
        if self._controller is not None:
            self._controller.display_state(state)
        self._forward_observation()
        self._deliver_transport_position()

    def _scrub_target_is_displayed_frame(
        self,
        state: object,
        target: Time,
    ) -> bool:
        """Return whether ``target`` resolves to the frame already on screen.

        The coordinator resolves a scrub target to the nearest edit frame
        (AV Preview Contract §7.3), and the displayed frame is that resolution
        for the current accepted position. A target inside the same
        nearest-frame cell would produce the identical frame, so re-seeking
        only clears and re-decodes it. A retained stable frame from an older
        position is not this target's frame and is never treated as one.
        """

        frame = getattr(state, "frame", None)
        if frame is None:
            return False
        if getattr(state, "visual_status", None) is not VisualStatus.FRAME:
            return False
        if not getattr(frame, "exact", True):
            # A temporary scrub picture is never the target's exact frame.
            return False
        if getattr(state, "position", None) != frame.presentation_time:
            return False
        edit_rate = (
            self._coordinator.edit_rate
            if self._coordinator is not None
            else self._edit_rate
        )
        if edit_rate is None:
            return False
        half_frame = edit_rate.frame_duration.to_fraction() / 2
        delta = target.to_fraction() - frame.presentation_time.to_fraction()
        return -half_frame <= delta < half_frame

    def _maybe_resolve_scrub(self, state: object) -> None:
        """Release the in-flight scrub seek once its target has a visual result."""
        if not self._scrub_seek_in_flight:
            return
        if getattr(state, "generation", None) != self._scrub_in_flight_generation:
            return
        if getattr(state, "visual_status", None) is VisualStatus.LOADING:
            return
        self._scrub_seek_in_flight = False
        self._scrub_in_flight_generation = None
        self._sync_background_pauses()
        if getattr(state, "playback_status", None) is PlaybackStatus.ERROR:
            # The failed seek is the last attempted target and is the position
            # the ERROR state must preserve. The coalesced pending target was
            # never attempted, so drop it instead of promoting it to the
            # failure position.
            self._scrub_pending_target = None
            return
        if self._scrub_coalescing_active and self._scrub_pending_target is not None:
            self._schedule_scrub_flush()

    def _schedule_scrub_flush(self) -> None:
        if self._closed or self._scrub_flush_scheduled:
            return
        self._scrub_flush_scheduled = True
        QTimer.singleShot(_SCRUB_COALESCE_FLUSH_MS, self._flush_scrub_pending)

    def _flush_scrub_pending(self) -> None:
        self._scrub_flush_scheduled = False
        if self._closed or not isValid(self):
            return
        if self._scrub_seek_in_flight:
            return
        pending = self._scrub_pending_target
        if pending is None:
            return
        self._scrub_pending_target = None
        if pending == self._scrub_submitted_target:
            return
        self._submit_scrub_seek(pending)

    def _reset_scrub_coalescing(self) -> None:
        """Drop any coalesced scrub work before a non-scrub boundary."""
        self._scrub_coalescing_active = False
        self._scrub_target = None
        self._scrub_pending_target = None
        self._scrub_submitted_target = None
        self._scrub_seek_in_flight = False
        self._scrub_in_flight_generation = None
        self._scrub_flush_scheduled = False
        self._sync_background_pauses()

    def _sync_background_pauses(self) -> None:
        """Hold one background-decode pause per live Preview interaction.

        A scrub gesture (including its in-flight seek) and requested playback
        each own exactly one token; the process-wide gate is reference counted,
        so several interacting tabs keep background verification, Timeline
        prefetch and representative thumbnails parked until the last of them
        stops. Releasing a token never closes or rewinds a decoder: parked work
        simply continues from where it was.
        """

        if self._closed or self._background_pauses_ended:
            self._release_background_pauses()
            if self._background_decode_paused:
                self._background_decode_paused = False
                self._stage_pause_notice = False
                if not self._closed:
                    self.background_decode_paused_changed.emit(False)
            return
        self._scrub_pause = self._background_pause_token(
            self._scrub_pause,
            self._scrub_coalescing_active or self._scrub_seek_in_flight,
            "preview_scrub",
        )
        coordinator = self._coordinator
        self._playback_pause = self._background_pause_token(
            self._playback_pause,
            coordinator is not None and coordinator.state.requested_playing,
            "preview_playback",
        )
        self._publish_background_decode_state()

    @property
    def background_decode_paused(self) -> bool:
        """True while this tab holds at least one background pause token."""

        return self._background_decode_paused

    def _publish_background_decode_state(self) -> None:
        """Project this tab's pause tokens to the Media Panel and the stage.

        The signal carries only the derived runtime state; subscribers re-read
        the owners they already trust. The stage notice is kept for the bounded
        idle window after the pause is released.
        """

        paused = (
            self._scrub_pause is not None
            or self._playback_pause is not None
        )
        if paused != self._background_decode_paused:
            self._background_decode_paused = paused
            if not self._closed:
                self.background_decode_paused_changed.emit(paused)
        if paused:
            self._stage_pause_notice_generation += 1
            self._set_stage_pause_notice(True)
        elif self._stage_pause_notice:
            self._schedule_stage_pause_notice_idle_clear()

    def _set_stage_pause_notice(self, active: bool) -> None:
        self._stage_pause_notice = active
        self._panel.set_provisional_verification_paused(
            active and self._provisional_media_verification
        )

    def _schedule_stage_pause_notice_idle_clear(self) -> None:
        self._stage_pause_notice_generation += 1
        generation = self._stage_pause_notice_generation
        QTimer.singleShot(
            _VERIFICATION_PAUSE_NOTICE_IDLE_MS,
            lambda: self._clear_stage_pause_notice(generation),
        )

    def _clear_stage_pause_notice(self, generation: int) -> None:
        if self._closed or not isValid(self):
            return
        if generation != self._stage_pause_notice_generation:
            return
        self._set_stage_pause_notice(False)

    @staticmethod
    def _background_pause_token(
        token: BackgroundDecodePause | None,
        active: bool,
        reason: str,
    ) -> BackgroundDecodePause | None:
        if active:
            return token if token is not None else background_decode_pause(reason)
        if token is not None:
            token.release()
        return None

    def _release_background_pauses(self) -> None:
        """Release every pause this runtime holds (stop, close, teardown).

        Closing a tab must always end its pause: a token left behind would park
        every background scan in the whole application.
        """

        for attribute in ("_scrub_pause", "_playback_pause"):
            token = getattr(self, attribute, None)
            if token is not None:
                token.release()
                setattr(self, attribute, None)
        self._background_pauses_ended = True

    @staticmethod
    def _frame_index(position: Time, edit_rate: FrameRate) -> int:
        frac = position.to_fraction() * Fraction(
            edit_rate.numerator,
            edit_rate.denominator,
        )
        return max(0, frac.numerator // frac.denominator)

    def _on_arbiter_pause(self) -> None:
        self._scrub_was_playing = False
        if not self._closed and self._controller is not None:
            self.pause_for_foreground_loss()

    def pause_for_foreground_loss(self) -> PreviewCommandObservation:
        self._is_foreground = False
        self._scrub_was_playing = False
        self._reset_scrub_coalescing()
        if not self._closed and self._controller is not None:
            self._controller.pause()
            if self._playback_arbiter is not None:
                self._playback_arbiter.notify_paused(PlaybackTargetKind.PROGRAM)
        self._sync_background_pauses()
        return self.observe_preview()

    def resume_for_foreground_gain(self) -> None:
        self._is_foreground = True
        self._scrub_was_playing = False

    def close(self) -> PreviewCommandObservation:
        self._scrub_was_playing = False
        self._release_background_pauses()
        self._reset_scrub_coalescing()
        if self._playback_arbiter is not None:
            self._playback_arbiter.unregister_program()
        try:
            self._invalidate_batch(stale=False)
            self._retired_admission = None
            self.teardown_preview()
            return self.observe_preview()
        finally:
            self._retired_admission = None

    def teardown_preview(self) -> None:
        self._scrub_was_playing = False
        if self._closed:
            return
        self._teardown_error = None
        if self.thread().isCurrentThread():
            self._teardown_on_owner_thread()
        else:
            self._teardown_requested.emit()
        error = self._teardown_error
        self._teardown_error = None
        if error is not None:
            raise error

    @Slot()
    def _teardown_on_owner_thread(self) -> None:
        if self._closed:
            return
        restored_controller_seek = False
        self._release_background_pauses()
        try:
            self._set_provisional_verification(False)
            if self._controller is not None and not self._controller.is_closed:
                self._panel.seek_requested.connect(self._controller.seek)
                restored_controller_seek = True
            if self._controller is not None:
                self._controller.close()
            if (
                self._coordinator is not None
                and self._coordinator.state.playback_status is not PlaybackStatus.CLOSED
            ):
                self._panel.set_av_preview_state(self._coordinator.close())
            elif self._blocked_state is not None:
                self._blocked_state = _closed_preview_state(self._blocked_state)
                self._panel.set_av_preview_state(
                    self._with_session_preview_quality(self._blocked_state)
                )
        except BaseException as error:
            self._teardown_error = error
        else:
            self._closed = True
            self._retired_admission = None
            self._proxy_refresh_demand = None
            self._proxy_refresh_issued.clear()
            self._detach_proxy_policy_listener()
        finally:
            if (
                restored_controller_seek
                and self._controller is not None
                and not self._controller.is_closed
            ):
                try:
                    self._panel.seek_requested.disconnect(self._controller.seek)
                except (RuntimeError, TypeError):
                    pass

    def _detach_proxy_policy_listener(self) -> None:
        policy = self._proxy_policy
        listener = self._proxy_policy_listener
        self._proxy_policy_listener = None
        scheduler_listener = self._proxy_scheduler_listener
        self._proxy_scheduler_listener = None
        if policy is not None:
            scheduler = None
            try:
                scheduler = policy.scheduler
            except (TypeError, RuntimeError):
                scheduler = None
            if scheduler is not None and scheduler_listener is not None:
                try:
                    scheduler.remove_status_listener(scheduler_listener)
                except (RuntimeError, TypeError):
                    pass
        if policy is not None and listener is not None:
            try:
                policy.remove_listener(listener)
            except (RuntimeError, TypeError):
                return

    def _subscribe_batch(self, project: Project, project_revision: int) -> None:
        self._project_id = project.id
        self._project = project
        self._request_revision += 1
        request_revision = self._request_revision
        request_id = f"preview-{self._runtime_id}-{request_revision}"
        self._request_id = request_id
        context = self._session._observe_source_context()
        initial_correlation = _PreviewCorrelationSnapshot(
            tab_id=self._tab_id,
            session_id=self._session_id,
            runtime_id=self._runtime_id,
            runtime_generation=self._runtime_generation,
            project_id=project.id,
            project_revision=project_revision,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
            request_id=request_id,
            request_revision=request_revision,
        )
        admission = _PreviewAdmission(
            project=project,
            plan=None,
            correlation=initial_correlation,
        )
        self._active_admission = admission
        self._batch_plan = None
        self._batch_subscription = None
        try:
            planning = _build_media_observation_batch_plan_with_result(
                project,
                session_id=self._session_id,
                project_revision=project_revision,
                tab_id=self._tab_id,
                runtime_id=self._runtime_id,
                runtime_generation=self._runtime_generation,
                source_context_id=context.source_context_id,
                source_context_revision=context.source_context_revision,
                provisional_cadence_mode=CadenceProbeMode.NONE,
                # Preview is the ``ON_DEMAND_PTS`` consumer: it decodes the
                # confirmed binding and resolves every frame from its real
                # presentation time, so a verified Asset is re-proved from the
                # container index. Requesting ``FULL_SCAN`` here would decode a
                # verified file end to end again before the first frame is
                # admitted, which is not evidence this consumer uses.
                ready_cadence_mode=CadenceProbeMode.NONE,
            )
            plan = planning.plan
            correlation = _preview_correlation_from_scope(
                plan.scope,
                request_id=request_id,
                request_revision=request_revision,
            )
            if not self._is_current_admission(admission):
                return
            admission = _PreviewAdmission(
                project=project,
                plan=plan,
                correlation=correlation,
            )
            self._active_admission = admission
        except Exception as error:
            late_discarded = not self._is_current_admission(admission)
            self._observe_preview_admission(
                code="preview_plan_exception",
                phase="plan",
                exception=error,
                correlation=admission.correlation,
                late_discarded=late_discarded,
            )
            if self._is_current_admission(admission):
                self._batch_plan = None
                self._batch_subscription = None
                self._set_blocked(
                    _PREVIEW_ADMISSION_FALLBACK,
                    _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
                )
                self._finish_admission(admission)
            return

        if not self._is_current_admission(admission):
            return
        self._batch_plan = plan
        if planning.issue_code is not None:
            safe_error = _safe_preview_admission_error(
                planning.issue_code,
                "plan",
            )
            if safe_error[2]:
                self._observe_preview_admission(
                    code=safe_error[0],
                    phase="plan",
                    correlation=admission.correlation,
                )
            if not self._is_current_admission(admission):
                return
            self._batch_plan = None
            self._set_blocked(safe_error[0], safe_error[1])
            self._finish_admission(admission)
            return

        if not self._is_current_admission(admission):
            return
        self._blocked_state = _blocked_preview_state(
            (_PREVIEW_PENDING_CODE, "Waiting for media observation"),
            position=self._current_position(),
        )
        self._panel.set_av_preview_state(
            self._with_session_preview_quality(self._blocked_state)
        )
        if not self._is_current_admission(admission):
            return
        try:
            subscription = self._observation_owner.subscribe_batch(
                plan.request,
                self._signals.completed.emit,
            )
        except Exception as error:
            late_discarded = not self._is_current_admission(admission)
            self._observe_preview_admission(
                code="preview_subscribe_exception",
                phase="subscribe",
                exception=error,
                correlation=admission.correlation,
                late_discarded=late_discarded,
            )
            if self._is_current_admission(admission):
                self._batch_plan = None
                self._batch_subscription = None
                self._set_blocked(
                    _PREVIEW_ADMISSION_FALLBACK,
                    _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
                )
                self._finish_admission(admission)
            return
        if not self._is_current_admission(admission):
            self._observation_owner.cancel_batch(subscription)
            return
        self._batch_subscription = subscription
        self._pending_admission_poll.start()

    def _poll_pending_admission(self) -> None:
        """Reconcile a terminal delivery if its queued callback was missed.

        Observation delivery is normally pushed through ``_signals.completed``.
        Project refreshes around AI Apply can retire that callback while the
        owner has already published a terminal batch. Reading the immutable
        owner snapshot here is a recovery path for that handoff only; normal
        delivery and all admission validation remain unchanged.
        """

        admission = self._active_admission
        subscription = self._batch_subscription
        if (
            self._closed
            or admission is None
            or admission.plan is None
            or subscription is None
        ):
            self._pending_admission_poll.stop()
            return
        try:
            delivery = self._observation_owner.observe_batch(subscription)
        except (RuntimeError, ValueError):
            return
        if delivery.lifecycle in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            self._pending_admission_poll.stop()
            self._observed_batch(delivery)

    def _observe_preview_admission(
        self,
        *,
        code: str,
        phase: str,
        correlation: _PreviewCorrelationSnapshot,
        exception: BaseException | None = None,
        late_discarded: bool = False,
    ) -> None:
        observer = self._diagnostics_observer
        if exception is None:
            if late_discarded:
                return
            observe = getattr(observer, "_observe_preview_admission_failure", None)
            lifecycle = "failed" if phase == "delivery" else "blocked"
        else:
            observe = getattr(observer, "_observe_preview_caught_exception", None)
            lifecycle = "terminal" if late_discarded else "failed"
        if not callable(observe):
            return
        fields = {
            "source": "preview",
            "category": _PREVIEW_ADMISSION_CATEGORY,
            "code": code,
            "phase": phase,
            "lifecycle": lifecycle,
            "late_discarded": late_discarded,
            "origin": _PREVIEW_ADMISSION_ORIGIN,
            "tab_id": correlation.tab_id,
            "session_id": correlation.session_id,
            "runtime_id": correlation.runtime_id,
            "runtime_generation": correlation.runtime_generation,
            "project_id": correlation.project_id,
            "project_revision": correlation.project_revision,
            "source_context_id": correlation.source_context_id,
            "source_context_revision": correlation.source_context_revision,
            "request_id": correlation.request_id,
            "request_revision": correlation.request_revision,
            "batch": None if correlation.batch == "-" else correlation.batch,
            "batch_revision": correlation.batch_revision,
            "subscription": (
                None if correlation.subscription == "-" else correlation.subscription
            ),
        }
        if exception is None:
            observe(**fields)
        else:
            fields["exception"] = exception
            observe(**fields)

    def _observed_batch(self, delivery: object) -> None:
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        try:
            delivery_subscription_id = delivery.subscription_id
            delivery_batch = delivery.evidence_set_id
            delivery_revision = delivery.revision
        except Exception:
            return
        active_admission = self._active_admission
        subscription = self._batch_subscription
        admission: _PreviewAdmission | None = None
        late_discarded = True
        if (
            active_admission is not None
            and subscription is not None
            and active_admission.plan is not None
            and delivery_subscription_id == subscription.subscription_id
        ):
            admission = active_admission
            late_discarded = not self._is_current_admission(admission)
        else:
            retired_admission = self._retired_admission
            if (
                retired_admission is not None
                and retired_admission[0] == delivery_subscription_id
            ):
                admission = retired_admission[1]
        if admission is None or admission.plan is None:
            return
        plan = admission.plan
        try:
            if delivery.request != plan.request:
                return
        except Exception:
            return
        delivery_correlation = _preview_correlation_with_delivery(
            admission.correlation,
            batch=delivery_batch,
            batch_revision=delivery_revision,
            subscription=delivery_subscription_id,
        )
        if delivery_correlation is None:
            return
        try:
            delivery_lifecycle = delivery.lifecycle
        except Exception as error:
            late_discarded = not self._is_current_admission(admission)
            if late_discarded:
                self._consume_retired_admission(
                    delivery_subscription_id,
                    admission,
                )
            self._observe_preview_admission(
                code="preview_delivery_exception",
                phase="delivery",
                exception=error,
                correlation=delivery_correlation,
                late_discarded=late_discarded,
            )
            if not late_discarded:
                self._set_blocked(
                    _PREVIEW_ADMISSION_FALLBACK,
                    _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
                )
                self._finish_admission(admission)
            return
        if delivery_lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return
        late_discarded = not self._is_current_admission(admission)
        try:
            delivery_members = delivery.members
            failed_member = None
            for member in delivery_members:
                if (
                    member.lifecycle is MediaObservationLifecycle.FAILED
                    and member.failure is not None
                ):
                    failed_member = member
                    break
            if late_discarded and failed_member is not None:
                _failure_reason_code(failed_member.failure)
                failed_member.result
        except Exception as error:
            late_discarded = not self._is_current_admission(admission)
            if late_discarded:
                self._consume_retired_admission(
                    delivery_subscription_id,
                    admission,
                )
            self._observe_preview_admission(
                code="preview_delivery_exception",
                phase="delivery",
                exception=error,
                correlation=delivery_correlation,
                late_discarded=late_discarded,
            )
            if self._is_current_admission(admission):
                self._set_blocked(
                    _PREVIEW_ADMISSION_FALLBACK,
                    _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
                )
                self._finish_admission(admission)
            return
        late_discarded = not self._is_current_admission(admission)
        if late_discarded:
            return
        self._retired_admission = (delivery_subscription_id, admission)
        self._batch_subscription = None
        self._batch_plan = None
        if failed_member is not None:
            try:
                failure_code = _failure_reason_code(failed_member.failure)
                failed_result = failed_member.result
            except Exception as error:
                late_discarded = not self._is_current_admission(admission)
                if late_discarded:
                    self._consume_retired_admission(
                        delivery_subscription_id,
                        admission,
                    )
                self._observe_preview_admission(
                    code="preview_delivery_exception",
                    phase="delivery",
                    exception=error,
                    correlation=delivery_correlation,
                    late_discarded=late_discarded,
                )
                if self._is_current_admission(admission):
                    self._set_blocked(
                        _PREVIEW_ADMISSION_FALLBACK,
                        _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
                    )
                    self._finish_admission(admission)
                return
            if not self._is_current_admission(admission):
                return
            safe_error = _safe_preview_admission_error(failure_code, "delivery")
            if safe_error[2]:
                self._observe_preview_admission(
                    code=safe_error[0],
                    phase="delivery",
                    correlation=delivery_correlation,
                )
                if not self._is_current_admission(admission):
                    return
            if (
                failed_result is None
                or failure_code == MediaObservationFailureReason.WORKER_FAILED.value
            ):
                self._set_blocked(safe_error[0], safe_error[1])
                self._finish_admission(admission)
                return
        elif delivery_lifecycle is MediaObservationLifecycle.FAILED:
            self._set_blocked(
                _PREVIEW_ADMISSION_FALLBACK,
                _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
            )
            self._finish_admission(admission)
            return
        if not self._is_current_admission(admission):
            return
        try:
            preflight = evaluate_preview_program_preflight(
                admission.project,
                session_id=delivery_correlation.session_id,
                project_revision=delivery_correlation.project_revision,
                tab_id=delivery_correlation.tab_id,
                runtime_id=delivery_correlation.runtime_id,
                runtime_generation=delivery_correlation.runtime_generation,
                source_context_id=delivery_correlation.source_context_id,
                source_context_revision=delivery_correlation.source_context_revision,
                request_id=delivery_correlation.request_id,
                batch=delivery,
                request_revision=delivery_correlation.request_revision,
            )
            if not isinstance(preflight, PreviewProgramPreflightResult):
                raise TypeError("Preview adapter returned an unsupported result")
        except Exception as error:
            self._observe_preview_admission(
                code="preview_preflight_exception",
                phase="preflight",
                exception=error,
                correlation=delivery_correlation,
                late_discarded=not self._is_current_admission(admission),
            )
            if self._is_current_admission(admission):
                self._set_blocked(
                    _PREVIEW_ADMISSION_FALLBACK,
                    _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
                )
                self._finish_admission(admission)
            return
        if not self._is_current_admission(admission):
            return
        if preflight.program is None:
            if _result_status(preflight.result) == "stale":
                self._finish_admission(admission)
                return
            safe_error = _safe_preview_admission_error(
                _result_issue_code(preflight.result),
                "preflight",
            )
            if safe_error[2]:
                self._observe_preview_admission(
                    code=safe_error[0],
                    phase="preflight",
                    correlation=delivery_correlation,
                )
                if not self._is_current_admission(admission):
                    return
            self._set_blocked(safe_error[0], safe_error[1])
            self._finish_admission(admission)
            return
        self._playback_correlation = delivery_correlation
        self._set_provisional_verification(
            _delivery_is_provisional(self._project, delivery_members)
        )
        source_revisions = {
            member.request.asset_id: member.revision
            for member in delivery_members
        }
        source_pixel_aspect_ratios = _source_pixel_aspect_ratios(
            delivery_members
        )
        self._decode_source_facts = _decode_stream_facts_for(
            delivery_members,
            proxy_modes=self._proxy_modes(),
        )
        if self._video_decoder is not None:
            self._video_decoder.set_decode_source_facts(
                self._decode_source_facts
            )
        if self._coordinator is not None and self._controller is not None:
            self._refresh_stack(
                preflight.program,
                source_revisions,
                source_pixel_aspect_ratios,
            )
        else:
            self._start_stack(
                preflight.program,
                source_revisions,
                source_pixel_aspect_ratios,
            )
        self._finish_admission(admission)

    def _proxy_modes(self) -> dict[str, object]:
        """Session proxy mode of every Asset this tab currently observes."""

        policy = self._proxy_policy
        if policy is None:
            return {}
        modes: dict[str, object] = {}
        for asset_id in {
            asset.id for asset in self._project.assets
        }:
            modes[asset_id] = policy.mode_for(self._tab_id, asset_id)
        return modes

    def _proxy_policy_changed(self, change: object) -> None:
        """Re-issue this tab's demand after its own proxy policy changed.

        A mode switch changes the *physical decode source* of a value-identical
        demand (for example ``off`` must stop decoding a cached proxy), so the
        tab re-reads its facts and asks the coordinator to re-resolve. The
        notification is a one-shot queued callback, never a polling timer.
        """

        scope = getattr(change, "scope", None)
        if self._closed or scope != self._tab_id:
            return
        QTimer.singleShot(0, self._apply_proxy_policy_change)

    def _apply_proxy_policy_change(self) -> None:
        if self._closed:
            return
        modes = self._proxy_modes()
        self._decode_source_facts = {
            key: (
                replace(stream, proxy_mode=modes[stream.asset_id])
                if isinstance(modes.get(stream.asset_id), ProxyMode)
                else stream
            )
            for key, stream in self._decode_source_facts.items()
        }
        if self._video_decoder is not None:
            self._video_decoder.set_decode_source_facts(
                self._decode_source_facts
            )
        coordinator = self._coordinator
        if coordinator is None:
            return
        controller = self._controller
        state = coordinator.refresh_decode_source()
        if controller is not None:
            controller.display_state(state)

    def _proxy_work_changed(self, status: object) -> None:
        """Note one proxy generation status change (generation worker thread).

        A proxy that just became usable changes the physical decode source of a
        value-identical demand. Only that transition matters here: the resolver
        still verifies the artefact before it is used, and this owner never
        starts, steers or judges a generation.
        """

        if self._closed:
            return
        if getattr(status, "state", None) is not ProxyWorkState.READY:
            return
        asset_id = getattr(status, "asset_id", None)
        if not isinstance(asset_id, str) or not asset_id:
            return
        self._proxy_work_ready.emit(
            asset_id,
            getattr(status, "proxy_revision", None),
        )

    @Slot(str, object)
    def _refresh_decode_source_after_proxy_ready(
        self,
        asset_id: str,
        proxy_revision: object,
    ) -> None:
        """Re-resolve this tab's demand after one of *its* proxies became usable.

        The same Program demand is re-submitted against the current answer of
        the single resolver, so a paused Program stops waiting for an
        original-media long-GOP decode that the finished proxy has already made
        unnecessary. Nothing here decides *which* file is decoded: a proxy that
        fails checksum, facts or revision verification still resolves to the
        original media.

        Only a contribution of the *current* demand may trigger this. The
        observed-source map spans the whole Program, so a proxy that finished
        for a Clip the playhead is not on is no decode-source change here: nor
        is it allowed to re-submit (and thereby restart) the decode of the frame
        the user is watching.
        """

        if self._closed:
            return
        if self._proxy_modes().get(asset_id) is ProxyMode.OFF:
            return
        coordinator = self._coordinator
        if coordinator is None:
            return
        state = coordinator.state
        request = state.video_request
        if request is None or not any(
            layer.asset_id == asset_id for layer in request.layers
        ):
            return
        if state.frame is not None and self._presented_from_proxy(
            state, asset_id
        ):
            # The picture on screen already came from this Asset's proxy, so
            # this notification is not a decode-source change for this tab.
            return
        revision = proxy_revision if isinstance(proxy_revision, str) else None
        if self._proxy_refresh_demand != request:
            # A demand owns its own record: the guard never spans demands, so a
            # value-identical re-submission shares it and a real new demand
            # starts empty. This also bounds the record to one entry per
            # contributing Asset of that demand.
            self._proxy_refresh_demand = request
            self._proxy_refresh_issued.clear()
        if (
            asset_id in self._proxy_refresh_issued
            and self._proxy_refresh_issued[asset_id] == revision
        ):
            # A repeated READY of the *same* verified artefact for this
            # contribution is a status projection, not a new file. The refresh
            # it already caused is still in flight, so re-submitting would
            # cancel and restart the very decode that answers the current
            # frame; interleaved READYs of two layers can no longer displace
            # each other's record.
            return
        try:
            state = coordinator.refresh_decode_source()
        except (RuntimeError, TypeError, ValueError):
            return
        self._proxy_refresh_issued[asset_id] = revision
        controller = self._controller
        if controller is not None:
            controller.display_state(state)

    @staticmethod
    def _presented_from_proxy(state: object, asset_id: str) -> bool:
        """Whether this Asset's layer of the shown frame is the proxy."""

        frame = getattr(state, "frame", None)
        if frame is None:
            return False
        sources = [
            source
            for source in frame.decode_sources
            if source.asset_id == asset_id
        ]
        return bool(sources) and all(
            source.kind is DecodeSourceKind.PROXY for source in sources
        )

    def _observe_proxy_delivery(self, sample: object) -> None:
        """Feed one measured original-path delivery to the session policy."""

        policy = self._proxy_policy
        if policy is None or not isinstance(sample, ProxyPlaybackSample):
            return
        context = self._proxy_context_for(sample.asset_id)
        if context is None:
            return
        policy.note_playback_sample(sample, context)

    def _proxy_context_for(self, asset_id: str) -> ProxySourceContext | None:
        """The proxy policy context of one observed Asset, if it is ready."""

        policy = self._proxy_policy
        if policy is None:
            return None
        asset = next(
            (item for item in self._project.assets if item.id == asset_id),
            None,
        )
        if asset is None:
            return None
        facts = next(
            (
                stream
                for (member_id, _index), stream in self._decode_source_facts.items()
                if member_id == asset_id
            ),
            None,
        )
        if facts is None:
            return None
        return proxy_context_from_stream_facts(
            scope=self._tab_id,
            target=asset.semantic_media_target.normalized_absolute_path,
            stream=facts,
        )

    def _is_current_admission(self, admission: _PreviewAdmission) -> bool:
        return not self._closed and self._active_admission is admission

    def _finish_admission(self, admission: _PreviewAdmission) -> None:
        self._pending_admission_poll.stop()
        if self._active_admission is admission:
            self._active_admission = None
            self._batch_plan = None

    def _consume_retired_admission(
        self,
        subscription_id: str,
        admission: _PreviewAdmission,
    ) -> None:
        retired_admission = self._retired_admission
        if (
            retired_admission is not None
            and retired_admission[0] == subscription_id
            and retired_admission[1] is admission
        ):
            self._retired_admission = None

    def _retire_active_admission(self) -> None:
        admission = self._active_admission
        subscription = self._batch_subscription
        if admission is not None and subscription is not None:
            self._retired_admission = (subscription.subscription_id, admission)
        self._active_admission = None

    def _set_provisional_verification(self, active: bool) -> None:
        """Publish the provisional-media badge and its pause projection.

        The stage notice is only shown for a provisional Program, because a
        verified Program has no pending background verification to park.
        """

        self._panel.set_provisional_media_verification(active)
        self._provisional_media_verification = active
        self._panel.set_provisional_verification_paused(
            active and self._stage_pause_notice
        )

    def _set_blocked(self, code: str, message: str) -> None:
        current_pos = self._current_position()
        self._set_provisional_verification(False)
        self._release_stack()
        self._blocked_state = _blocked_preview_state(
            (code, message),
            position=current_pos,
        )
        self._panel.set_av_preview_state(
            self._with_session_preview_quality(self._blocked_state)
        )
        self._forward_observation()

    def _invalidate_batch(self, *, stale: bool) -> None:
        self._pending_admission_poll.stop()
        subscription = self._batch_subscription
        self._retire_active_admission()
        self._batch_subscription = None
        self._batch_plan = None
        if subscription is None:
            return
        if stale:
            self._observation_owner.mark_batch_stale(subscription)
        else:
            self._observation_owner.cancel_batch(subscription)

    def _release_stack(self) -> None:
        if self._controller is not None:
            self._controller.close()
        if (
            self._coordinator is not None
            and self._coordinator.state.playback_status is not PlaybackStatus.CLOSED
        ):
            self._coordinator.close()
        self._controller = None
        self._coordinator = None
        self._video_decoder = None
        self._audio_decoder = None
        self._playback_correlation = None

    def _refresh_stack(
        self,
        program: object,
        source_revisions: Mapping[str, int],
        source_pixel_aspect_ratios: Mapping[tuple[str, int], Fraction],
    ) -> None:
        if self._coordinator is None or self._controller is None:
            self._start_stack(
                program,
                source_revisions,
                source_pixel_aspect_ratios,
            )
            return

        target_position = (
            self._blocked_state.position
            if self._blocked_state is not None
            else self._coordinator.state.position
        )
        self._blocked_state = None
        has_audio = self._configure_program(program)
        # A Program can gain its first audio contribution after this stack was
        # composed from an audio-free Program (for example the first A/V clip
        # placed on an empty Timeline). Complete the audio chain on the same
        # coordinator/controller before the refreshed Program is accepted, so
        # Play uses the real device instead of reporting a missing one. A
        # repeated refresh finds the ports already bound and creates nothing.
        startup_audio_error = self._attach_audio_ports_for_program(
            has_audio=has_audio,
        )
        state = self._coordinator._complete_refresh(
            program,
            position=target_position,
            requested_playing=(
                False if not self._is_foreground else None
            ),
            source_revisions=source_revisions,
            source_pixel_aspect_ratios=source_pixel_aspect_ratios,
        )
        if startup_audio_error is not None:
            reported = self._report_startup_audio_error(startup_audio_error)
            if reported is not None:
                state = reported
        self._controller.display_state(state)

        if self._playback_arbiter is not None:
            if self._coordinator.state.requested_playing:
                if (
                    self._playback_arbiter.active_target
                    is not PlaybackTargetKind.PROGRAM
                ):
                    self._playback_arbiter.notify_playing(
                        PlaybackTargetKind.PROGRAM
                    )
            else:
                if (
                    self._playback_arbiter.active_target
                    is PlaybackTargetKind.PROGRAM
                ):
                    self._playback_arbiter.notify_paused(
                        PlaybackTargetKind.PROGRAM
                    )
        self._forward_observation()

    def _configure_program(self, program: object) -> bool:
        edit_rate, duration, has_audio = AVPreviewCoordinator.describe_program(
            program
        )
        self._edit_rate = edit_rate
        self._duration = duration
        self._record_range_session.set_edit_rate(edit_rate)
        if (
            self._project is not None
            and hasattr(self._project.sequence.program_settings, "canvas")
        ):
            self._panel.configure_canvas(
                self._project.sequence.program_settings.canvas
            )
        self._panel.configure_timeline(
            edit_rate=edit_rate,
            duration=duration,
        )
        self._publish_record_range()
        return has_audio

    def record_range(self) -> RecordRange:
        """Exact session-only record In/Out marks for Insert/Overwrite dispatch."""
        return self._record_range_session.range()

    def mark_record_in(self) -> None:
        """Set record In at the current Program playhead, rejecting invalid values."""
        if self._closed or self._candidate_preview_active:
            return
        position = self._current_position()
        try:
            self._record_range_session.mark_in(position)
        except (ValueError, RuntimeError):
            # Rejection preserves the existing range; no Project side effects.
            return
        self._publish_record_range()

    def mark_record_out(self) -> None:
        """Set record Out at the current Program playhead, rejecting invalid values.

        A candidate review owns this Monitor's picture and playhead, so its
        position never becomes this tab's record mark. The guard lives at the
        execution edge, not only on the buttons: a stale or programmatic
        request during the review is still a no-op.
        """
        if self._closed or self._candidate_preview_active:
            return
        position = self._current_position()
        try:
            self._record_range_session.mark_out(position)
        except (ValueError, RuntimeError):
            return
        self._publish_record_range()

    def clear_record_range(self) -> None:
        """Clear both record marks without moving the Program playhead."""
        if self._closed or self._candidate_preview_active:
            return
        self._record_range_session.clear()
        self._publish_record_range()

    def _publish_record_range(self) -> None:
        marks = self._record_range_session.range()
        self._panel.set_record_range_projection(
            in_time=marks.in_time,
            out_time=marks.out_time,
        )

    def _create_audio_ports(
        self,
    ) -> tuple[
        PyAVAudioDecoderAdapter,
        QtAudioDeviceAdapter | None,
        PlaybackPortFailure | None,
    ]:
        """Create the one audio decoder/device pair an audio Program needs.

        A genuinely unavailable output device keeps the adapter's own typed
        ``PlaybackPortFailure`` and a ``None`` device port; it is never replaced
        by a silent or monotonic-only playback path.
        """

        audio_decoder = PyAVAudioDecoderAdapter(self._owner)
        try:
            audio_device = QtAudioDeviceAdapter(self._owner)
        except PlaybackPortFailure as error:
            return audio_decoder, None, error
        # A device port that accepts worker PCM is supplied by the decode
        # worker from its own thread, so no PCM byte travels through the GUI
        # event loop.  A deterministic port that does not says so, and keeps
        # the coordinator as its single writer.
        if getattr(audio_device, "accepts_worker_pcm", False):
            audio_decoder.bind_device(audio_device)
        return audio_decoder, audio_device, None

    def _attach_audio_ports_for_program(
        self,
        *,
        has_audio: bool,
    ) -> PlaybackPortFailure | None:
        """Complete the audio chain when an open Program gains its first audio.

        The stack is composed from the admitted Program at open time, so a
        video-only Program has no audio ports. A refreshed Program that now
        has audio (first A/V clip placed on an empty Timeline) must use the
        same output device an audio Program would have opened with, without a
        save/reopen. Only the missing ports are attached once to the existing
        coordinator/controller, so position, transport intent, generation,
        device epoch, stale delivery and playback mutual exclusion keep their
        single owner and the controller keeps its one timer and panel wiring.
        """

        coordinator = self._coordinator
        controller = self._controller
        if coordinator is None or controller is None:
            return None
        if self._audio_decoder is not None:
            return None
        if not has_audio:
            return None
        audio_decoder, audio_device, startup_audio_error = (
            self._create_audio_ports()
        )
        coordinator._attach_audio_ports(
            audio_device=audio_device,
            audio_decoder=audio_decoder,
        )
        controller._attach_audio_ports(
            audio_decoder=audio_decoder,
            audio_device=audio_device,
        )
        self._audio_decoder = audio_decoder
        return startup_audio_error

    def _report_startup_audio_error(
        self,
        startup_audio_error: PlaybackPortFailure,
    ) -> AVPreviewState | None:
        """Publish the port's own typed failure for an unusable audio chain."""

        coordinator = self._coordinator
        if coordinator is None:
            return None
        return coordinator._accept_error_from_source(
            PlaybackError(
                generation=coordinator.state.generation,
                device_epoch=coordinator.state.device_epoch,
                kind=startup_audio_error.kind,
                code=startup_audio_error.code,
                message=startup_audio_error.message,
            ),
            "port",
            _caught_exception=(
                startup_audio_error
                if (
                    startup_audio_error.kind,
                    startup_audio_error.code,
                )
                not in _PREVIEW_PLAYBACK_PORT_TYPED_CODES
                else None
            ),
        )

    def _start_stack(
        self,
        program: object,
        source_revisions: Mapping[str, int],
        source_pixel_aspect_ratios: Mapping[tuple[str, int], Fraction],
    ) -> None:
        video_decoder = PyAVVideoDecoderAdapter(
            self._owner,
            decode_source_resolver=self._decode_source_resolver,
        )
        video_decoder.set_decode_source_facts(self._decode_source_facts)
        audio_decoder = None
        audio_device = None
        startup_audio_error: PlaybackPortFailure | None = None
        if AVPreviewCoordinator.describe_program(program)[2]:
            audio_decoder, audio_device, startup_audio_error = (
                self._create_audio_ports()
            )
        target_position = (
            self._blocked_state.position
            if self._blocked_state is not None
            else Time.zero()
        )
        coordinator = AVPreviewCoordinator(
            program=program,
            clock=MonotonicPlaybackClock(),
            audio_device=audio_device,
            audio_decoder=audio_decoder,
            video_decoder=video_decoder,
            initial_position=target_position,
            source_revisions=source_revisions,
            source_pixel_aspect_ratios=source_pixel_aspect_ratios,
        )
        coordinator._set_playback_failure_observer(
            self._observe_preview_playback_failure
        )
        coordinator._set_preview_decode_observer(self._observe_proxy_delivery)
        controller = QtAVPreviewController(
            coordinator=coordinator,
            panel=self._panel,
            audio_decoder=audio_decoder,
            video_decoder=video_decoder,
            audio_device=audio_device,
            parent=self._owner,
        )
        controller._disconnect_panel_transport()
        controller._error_observed.connect(self._forward_observation)
        controller.state_observed.connect(self._on_controller_state_observed)
        try:
            self._panel.seek_requested.disconnect(controller.seek)
        except (RuntimeError, TypeError):
            pass
        self._coordinator = coordinator
        self._controller = controller
        self._blocked_state = None
        self._video_decoder = video_decoder
        self._audio_decoder = audio_decoder
        self._configure_program(program)
        # The monitor-derived automatic ceiling needs the pixels the real widget
        # draws, and an explicit tier must survive this refresh. Both are
        # session-only tab state, never Project data.
        pixels = self._panel.monitor_display_pixels()
        if pixels is not None:
            self._monitor_display_pixels = pixels
        self._apply_session_preview_quality(coordinator)
        controller.display_state(coordinator.state)
        if startup_audio_error is not None:
            reported = self._report_startup_audio_error(startup_audio_error)
            if reported is not None:
                controller.display_state(reported)
        self._forward_observation()

    def _observe_preview_playback_failure(
        self,
        *,
        phase: str,
        error: PlaybackError | None,
        exception: BaseException | None,
        generation: int,
        device_epoch: int,
        request_identity: str,
        terminal_late: bool,
    ) -> None:
        correlation = self._playback_correlation
        observer = self._diagnostics_observer
        if (
            (self._closed and not terminal_late)
            or correlation is None
            or not callable(observer)
        ):
            return
        if exception is None:
            if error is None or terminal_late:
                return
            observe = getattr(observer, "_observe_preview_playback_failure", None)
            if not callable(observe):
                return
            fields = {
                "source": "preview",
                "category": "preview_playback_failure",
                "kind": error.kind.value,
                "code": error.code,
                "phase": phase,
                "lifecycle": "failed",
                "late_discarded": False,
                "origin": "workspace_preview_runtime",
                "tab_id": correlation.tab_id,
                "session_id": correlation.session_id,
                "runtime_id": correlation.runtime_id,
                "runtime_generation": correlation.runtime_generation,
                "project_id": correlation.project_id,
                "project_revision": correlation.project_revision,
                "source_context_id": correlation.source_context_id,
                "source_context_revision": correlation.source_context_revision,
                "request_id": correlation.request_id,
                "request_revision": correlation.request_revision,
                "generation": generation,
                "device_epoch": device_epoch,
                "request_identity": request_identity,
            }
            observe(**fields)
            return
        observe = getattr(
            observer,
            "_observe_preview_playback_caught_exception",
            None,
        )
        code = _PREVIEW_PLAYBACK_CAUGHT_CODES.get(phase)
        kind = _PREVIEW_PLAYBACK_CAUGHT_KINDS.get(phase)
        if not callable(observe) or code is None or kind is None:
            return
        fields = {
            "source": "preview",
            "category": "preview_playback_failure",
            "kind": kind,
            "code": code,
            "phase": phase,
            "lifecycle": "terminal" if terminal_late else "failed",
            "late_discarded": terminal_late,
            "origin": "workspace_preview_runtime",
            "tab_id": correlation.tab_id,
            "session_id": correlation.session_id,
            "runtime_id": correlation.runtime_id,
            "runtime_generation": correlation.runtime_generation,
            "project_id": correlation.project_id,
            "project_revision": correlation.project_revision,
            "source_context_id": correlation.source_context_id,
            "source_context_revision": correlation.source_context_revision,
            "request_id": correlation.request_id,
            "request_revision": correlation.request_revision,
            "generation": generation,
            "device_epoch": device_epoch,
            "request_identity": request_identity,
            "exception": exception,
        }
        observe(**fields)

    def _preview_quality_requested(self, choice: object) -> None:
        """Apply one monitor raster-quality choice on this tab session."""

        if self._closed or not isinstance(choice, PreviewQualityChoice):
            return
        self._preview_quality_choice = choice
        coordinator = self._coordinator
        if coordinator is None or self._coordinator_is_closed(coordinator):
            return
        self._publish_state(coordinator.set_preview_quality(choice))

    def _monitor_display_pixels_changed(self, width: int, height: int) -> None:
        """Report the monitor's physical pixels to the automatic ceiling."""

        self._monitor_display_pixels = (int(width), int(height))
        coordinator = self._coordinator
        if self._closed or coordinator is None:
            return
        if self._coordinator_is_closed(coordinator):
            return
        self._publish_state(
            coordinator.set_monitor_display_pixels(int(width), int(height))
        )

    def _preview_display_cost_measured(self, cost: object) -> None:
        """Forward one measured monitor cost to the automatic policy.

        The coordinator alone decides whether the report belongs to the frame it
        currently accepts; nothing is published back, because the measurement
        changes no state by itself and a per-frame state projection would cost
        exactly what the measurement exists to observe.
        """

        coordinator = self._coordinator
        if self._closed or coordinator is None:
            return
        if self._coordinator_is_closed(coordinator):
            return
        coordinator.observe_preview_display_cost(cost)

    @staticmethod
    def _coordinator_is_closed(coordinator: AVPreviewCoordinator) -> bool:
        return bool(getattr(coordinator, "_closing", False)) or bool(
            getattr(coordinator, "_closed", False)
        )

    def _apply_session_preview_quality(self, coordinator: AVPreviewCoordinator) -> None:
        """Apply this tab's remembered quality to a freshly built coordinator."""

        if self._monitor_display_pixels is not None:
            coordinator.set_monitor_display_pixels(*self._monitor_display_pixels)
        if self._preview_quality_choice is not PreviewQualityChoice.AUTO:
            coordinator.set_preview_quality(self._preview_quality_choice)

    def _with_session_preview_quality(self, state: AVPreviewState) -> AVPreviewState:
        """Project this tab's remembered quality onto a coordinator-less state."""

        if self._coordinator is not None:
            return state
        return replace(
            state,
            preview_quality=self._preview_quality_choice,
            preview_raster_scale=self._preview_raster_scale,
        )

    def _publish_state(self, state: AVPreviewState) -> None:
        """Show one owner state that a session-only quality change produced."""

        self._preview_raster_scale = state.preview_raster_scale
        controller = self._controller
        if controller is None:
            self._panel.set_av_preview_state(state)
            return
        controller.display_state(state)

    def _toggle_requested(self) -> None:
        if self._closed:
            return
        if self._candidate_preview_active:
            # The review owns its own transport: playing or pausing it advances
            # the candidate picture and never toggles the committed Program.
            self.invoke_preview(CommandId.PLAYBACK_TOGGLE)
            return
        self._transport_callback(CommandId.PLAYBACK_TOGGLE)

    def _retry_requested(self) -> None:
        if not self._closed:
            self._transport_callback(CommandId.PLAYBACK_RETRY)

    def _seek_requested(self, at: Time) -> None:
        if self._closed:
            return
        if self._candidate_preview_active:
            # Scrubbing a candidate review moves only the review; the real
            # Program playhead is never routed from here.
            self._seek(at)
            return
        self._seek_callback(at)

    @property
    def _state(self) -> AVPreviewState:
        if self._blocked_state is not None:
            return self._blocked_state
        if self._coordinator is not None:
            return self._coordinator.state
        raise RuntimeError("Preview runtime has no state")


__all__: list[str] = []


def _delivery_is_provisional(
    project: object,
    delivery_members: object,
) -> bool:
    """Report whether any admitted Asset is still shown from quick evidence.

    The notice follows the persisted evidence level of the accepted Assets, not
    the cadence mode this consumer asked for: Preview never asks for whole-file
    cadence, so a request mode can no longer distinguish provisional media. An
    Asset whose durable record is ``FULL_SCAN_READY`` is proven media, and the
    notice clears automatically as soon as that record reaches the tab.
    """

    get_asset = getattr(project, "get_asset", None)
    for member in delivery_members:
        asset = get_asset(member.request.asset_id) if callable(get_asset) else None
        if asset is None or (
            asset.validation.state is not MediaValidationState.FULL_SCAN_READY
        ):
            return True
    return False


def _preview_correlation_from_scope(
    scope: object,
    *,
    request_id: str,
    request_revision: int,
) -> _PreviewCorrelationSnapshot:
    return _PreviewCorrelationSnapshot(
        tab_id=scope.tab_id,
        session_id=scope.session_id,
        runtime_id=scope.runtime_id,
        runtime_generation=scope.runtime_generation,
        project_id=scope.project_id,
        project_revision=scope.project_revision,
        source_context_id=scope.source_context_id,
        source_context_revision=scope.source_context_revision,
        request_id=request_id,
        request_revision=request_revision,
    )


def _preview_correlation_with_delivery(
    correlation: _PreviewCorrelationSnapshot,
    *,
    batch: object,
    batch_revision: object,
    subscription: object,
) -> _PreviewCorrelationSnapshot | None:
    if (
        type(batch) is not str
        or not batch
        or batch == "-"
        or type(batch_revision) is not int
        or isinstance(batch_revision, bool)
        or batch_revision < 0
        or type(subscription) is not str
        or not subscription
        or subscription == "-"
    ):
        return None
    return replace(
        correlation,
        batch=batch,
        batch_revision=batch_revision,
        subscription=subscription,
    )


def _result_issue_code(result: object) -> str | None:
    issues = getattr(result, "issues", ())
    if not issues:
        return None
    code = getattr(issues[0], "code", None)
    value = getattr(code, "value", None)
    return value if type(value) is str else None


def _result_status(result: object) -> str | None:
    status = getattr(result, "status", None)
    value = getattr(status, "value", None)
    return value if type(value) is str else None


def _failure_reason_code(failure: object) -> str | None:
    reason = getattr(failure, "reason", None)
    value = getattr(reason, "value", None)
    return value if type(value) is str else None


def _decode_stream_facts_for(
    delivery_members: object,
    *,
    proxy_modes: Mapping[str, object] | None = None,
) -> dict[tuple[str, int], DecodeStreamFacts]:
    """Collect the fresh video facts proxies are verified against.

    This is a pure runtime projection of the same observation delivery that
    supplies the source revisions and pixel aspect ratios; nothing here enters
    the Project, history or Export.  A member without an observed media value
    contributes nothing, so the resolver keeps its original decode source. The
    session-only proxy mode of this tab travels with the facts, because the
    application-global resolver must know whether this consumer allows a proxy.
    """

    facts: dict[tuple[str, int], DecodeStreamFacts] = {}
    for member in delivery_members:
        result = getattr(member, "result", None)
        if not isinstance(result, AssetObservedMedia):
            continue
        try:
            streams = decode_stream_facts(result)
        except (TypeError, ValueError):
            continue
        for stream in streams:
            mode = None if proxy_modes is None else proxy_modes.get(
                stream.asset_id
            )
            if isinstance(mode, ProxyMode):
                stream = replace(stream, proxy_mode=mode)
            facts[(stream.asset_id, stream.container_stream_index)] = stream
    return facts


def _source_pixel_aspect_ratios(
    delivery_members: object,
) -> dict[tuple[str, int], Fraction]:
    """Collect admitted video pixel aspect ratios keyed by bound stream.

    The value is a pure preview-runtime mapping: the native executor structurally
    rejects a video demand whose bound stream has no admitted geometry instead of
    guessing square pixels.  The mapping never enters the Project or history.
    """

    ratios: dict[tuple[str, int], Fraction] = {}
    for member in delivery_members:
        result = getattr(member, "result", None)
        if not isinstance(result, AssetObservedMedia):
            continue
        asset_id = result.asset_id
        for stream in result.revision_signature.physical_streams:
            ratio = stream.pixel_aspect_ratio
            if ratio is None:
                continue
            ratios[(asset_id, stream.container_stream_index)] = Fraction(ratio)
    return ratios


def _safe_preview_admission_error(
    code: str | None,
    phase: str,
) -> tuple[str, str, bool]:
    phase_codes = {
        "plan": _PREVIEW_PLAN_CODES,
        "delivery": _PREVIEW_DELIVERY_CODES,
        "preflight": _PREVIEW_PREFLIGHT_CODES,
    }.get(phase, frozenset())
    if code in phase_codes:
        return code, _PREVIEW_ADMISSION_MESSAGES[code], True
    return (
        _PREVIEW_ADMISSION_FALLBACK,
        _PREVIEW_ADMISSION_FALLBACK_MESSAGE,
        False,
    )


def _preflight_error(result: object) -> tuple[str, str]:
    code, message, _recognized = _safe_preview_admission_error(
        _result_issue_code(result),
        "preflight",
    )
    return code, message


def _blocked_preview_state(
    error: tuple[str, str],
    *,
    position: Time | None = None,
) -> AVPreviewState:
    code, message = error
    pos = Time.zero() if position is None else position
    return AVPreviewState(
        generation=0,
        device_epoch=0,
        position=pos,
        video_time=pos,
        requested_playing=False,
        playback_status=PlaybackStatus.ERROR,
        visual_status=VisualStatus.ERROR,
        clock_kind=PlaybackClockKind.MONOTONIC,
        buffered_until=None,
        submitted_until=None,
        segment=None,
        video_request=None,
        audio_request=None,
        frame=None,
        error=PlaybackError(
            generation=0,
            device_epoch=0,
            kind=PlaybackErrorKind.MEDIA,
            code=code,
            message=message,
        ),
        device_state=AudioDeviceRunState.ERROR,
        pending_audio_work=False,
        all_output_submitted=False,
    )


def _closed_preview_state(state: AVPreviewState) -> AVPreviewState:
    return replace(
        state,
        requested_playing=False,
        playback_status=PlaybackStatus.CLOSED,
        pending_audio_work=False,
    )
