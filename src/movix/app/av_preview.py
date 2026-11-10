from __future__ import annotations

from collections.abc import Mapping
from collections import deque
from dataclasses import replace
from enum import Enum
from fractions import Fraction

from movix.core import (
    CoreError,
    EntityId,
    ErrorCode,
    FrameRate,
    Time,
    TimeRange,
)
from movix.media import AudioSampleFormat, audio_sample_index_at_or_after
from movix.program import (
    ProgramEvaluationSuccess,
    compile_program_execution_window,
)

from .playback import (
    AVPlaybackTuning,
    AVPreviewFrame,
    AVPreviewState,
    AudioDecodeContribution,
    AudioDecodeRequest,
    AudioDecoderPort,
    AudioDeviceObservation,
    AudioDevicePort,
    AudioDeviceRunState,
    PCMBlock,
    PCMBuffered,
    PlaybackClockKind,
    PlaybackClockPort,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackPortFailure,
    PlaybackStatus,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
    VideoDecoderPort,
    VisualStatus,
)
from ._program_preview import _ProgramPreviewProjection
from .monitor_draft import MonitorDraft, _require_monitor_draft
from .preview import _align_to_edit_rate
from .preview_audio import (
    PreviewAudioResolution,
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioMix,
    ResolvedPreviewAudioSilence,
    ResolvedPreviewOutsideTimeline,
)
from .preview_frame_ledger import (
    PreviewFrameEvent,
    PreviewFrameIdentity,
    preview_frame_ledger,
)
from .proxy_feedback import ProxyPlaybackSample
from .runtime_decode_source import DecodeSourceKind
from .preview_quality import (
    AutoPreviewQualityController,
    AutoPreviewQualityTuning,
    PreviewDisplayCost,
    PreviewQualityChoice,
    auto_base_raster_scale,
    canvas_display_raster_size,
    resolve_preview_raster_scale,
)


class _AVPreviewCloseStep(str, Enum):
    QUIESCE_OUTPUT = "quiesce_output"
    CANCEL_AUDIO_WORKER = "cancel_audio_worker"
    CANCEL_VIDEO_WORKER = "cancel_video_worker"
    CLOSE_AUDIO_DECODER = "close_audio_decoder"
    CLOSE_VIDEO_DECODER = "close_video_decoder"
    CLOSE_AUDIO_DEVICE = "close_audio_device"
    COMPLETE = "complete"


_PREVIEW_WINDOW_HORIZON = Time(1, 1)
"""Bounded forward Program-time horizon for one compiled execution window."""

_PREVIEW_PREWARM_LEAD = Time(1, 1)
"""Forward margin so a near cut is inside the bounded window before it arrives."""

_PORT_PLAYBACK_TYPED_CODES = {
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


def _preview_audio_contributions(
    resolution: PreviewAudioResolution,
) -> tuple[ResolvedPreviewAudioContent, ...]:
    if isinstance(resolution, ResolvedPreviewAudioContent):
        return (resolution,)
    if isinstance(resolution, ResolvedPreviewAudioMix):
        return resolution.contributions
    if isinstance(
        resolution,
        (ResolvedPreviewAudioSilence, ResolvedPreviewOutsideTimeline),
    ):
        return ()
    raise TypeError("Preview audio resolution has an unsupported value")


def _quality_frame_key(frame) -> tuple[int, str, Time, Fraction]:
    """Return the complete identity of one accepted Program Preview frame.

    These are the same four fields the Preview already uses to answer "is this
    the frame of that demand": generation, clip identity, exact Program time and
    the raster tier it was delivered in.  Two frames of one generation at two
    Program times are different frames, so the automatic quality evidence must
    name the exact frame it was measured for instead of relying on generation
    and tier alone.
    """

    return (
        frame.generation,
        frame.clip_id,
        frame.presentation_time,
        frame.raster_scale,
    )


def _frame_ledger_identity(frame: AVPreviewFrame) -> PreviewFrameIdentity:
    """Name one accepted-side frame for the frame-ownership ledger.

    The coordinator knows the frame's Program identity and raster tier but not
    the delivered raster, the delivery serial or the physical decode source;
    those are recorded by the Qt bridge that resolves them, and the raster
    dimensions stay ``1`` here because :attr:`PreviewFrameIdentity.key` joins
    the two recording sites on generation, contribution, Program time and tier
    only. A copy recorded on the decode worker and the acceptance recorded here
    therefore name the same frame without inventing a raster it did not see.
    """

    return PreviewFrameIdentity(
        generation=frame.generation,
        clip_id=frame.clip_id,
        presentation_seconds=frame.presentation_time.to_fraction(),
        raster_scale=frame.raster_scale,
        raster_width=1,
        raster_height=1,
    )


def _same_layer_stack(left, right) -> bool:
    """True when two frame requests carry the same ordered physical layer stack.

    Only the sample time / frame number may differ; every Program contribution
    identity, physical source identity, binding, revision, display transform,
    pixel aspect and Clip-owned compositing parameter must match exactly.
    """

    left_layers = left.layers
    right_layers = right.layers
    if len(left_layers) != len(right_layers):
        return False
    for a, b in zip(left_layers, right_layers):
        if (
            a.track_id != b.track_id
            or a.clip_id != b.clip_id
            or a.element_id != b.element_id
            or a.asset_id != b.asset_id
            or a.stream_id != b.stream_id
            or a.media_target != b.media_target
            or a.binding != b.binding
            or a.source_revision != b.source_revision
            or a.display_transform != b.display_transform
            or a.transform != b.transform
            or a.opacity != b.opacity
            or a.blend_mode != b.blend_mode
            or a.source_pixel_aspect_ratio != b.source_pixel_aspect_ratio
        ):
            return False
    return True


class AVPreviewCoordinator:
    """Coordinate platform-independent A/V playback state through pure ports."""

    _MAX_BUFFERED_VIDEO_FRAMES = 8
    """Explicit frame bound for the accepted-frame buffer, never unbounded."""

    _MAX_TRACKED_REQUESTS = 8
    """Explicit bound for issued-demand timestamps used by the auto policy."""

    def __init__(
        self,
        *,
        program: ProgramEvaluationSuccess,
        clock: PlaybackClockPort,
        audio_device: AudioDevicePort | None = None,
        audio_decoder: AudioDecoderPort | None = None,
        video_decoder: VideoDecoderPort | None = None,
        tuning: AVPlaybackTuning = AVPlaybackTuning(),
        initial_position: Time = Time.zero(),
        source_revisions: Mapping[str, int] | None = None,
        source_pixel_aspect_ratios: Mapping[tuple[str, int], Fraction]
        | None = None,
        lut_library: object | None = None,
        quality_tuning: AutoPreviewQualityTuning = AutoPreviewQualityTuning(),
    ) -> None:
        if not isinstance(clock.now, Time):
            raise TypeError("clock.now must be a Time")
        if not isinstance(tuning, AVPlaybackTuning):
            raise TypeError("tuning must be an AVPlaybackTuning")
        if not isinstance(initial_position, Time):
            raise TypeError("initial_position must be a Time")
        if initial_position < Time.zero():
            raise ValueError("initial_position must not be negative")
        self._program = program
        self._source_revisions = dict(source_revisions or {})
        self._source_pixel_aspect_ratios = dict(
            source_pixel_aspect_ratios or {}
        )
        self._monitor_bypass: frozenset[tuple[str, str]] = frozenset()
        self._monitor_color_bypass: frozenset[str] = frozenset()
        self._monitor_draft: MonitorDraft | None = None
        self._lut_library = lut_library
        self._duration = program.semantics.header.eos
        self._edit_rate = program.semantics.header.edit_rate
        self._window_position = initial_position
        self._program_projection: _ProgramPreviewProjection | None = None
        self._project_id = program.correlation.project_id
        self._timeline_id = program.correlation.graph_id
        self._clock = clock
        self._audio_device = audio_device
        self._audio_decoder = audio_decoder
        self._video_decoder = video_decoder
        self._tuning = tuning
        self._generation = 0
        self._device_epoch = 0
        self._audio_request_sequence = 0
        self._closed = False
        self._closing = False
        self._close_generation: int | None = None
        self._close_step: _AVPreviewCloseStep | None = None
        self._epoch_prepared = False
        self._epoch_timeline_anchor = Time.zero()
        self._epoch_output_start = 0
        self._submitted_end_frame = 0
        self._last_processed_duration = Time.zero()
        self._buffer_cursor = Time.zero()
        self._pending_audio_request: AudioDecodeRequest | None = None
        self._device_supplied_frame: int = 0
        self._meter_blocks: list[PCMBlock] = []
        self._video_frames: list[AVPreviewFrame] = []
        # Monotonic count of accepted deliveries. Selecting the displayed frame
        # is only required when a delivery arrived, the Program frame advanced
        # or the demand changed; the counter is the arrival half of that key.
        self._video_arrival_serial = 0
        self._video_selection_key: tuple[object, ...] | None = None
        self._video_request_pending = None
        self._video_request_merged = False
        self._video_lookahead_request = ()
        self._video_cut_prewarm_request = None
        self._playback_failure_observer = None
        self._pending_playback_failure = None
        # What the last visual resolution depended on.  A repeated audio-clock
        # observation inside the same Program frame, with the same compiled
        # projection, generation and raster tier, cannot produce a different
        # demand, lookahead or cut prewarm, so it must not resolve the Program
        # again.  Every input that can change the answer changes this key or
        # calls ``_invalidate_visual_resolution`` first (generation bump,
        # recompiled window, monitor draft/bypass, decode-source policy).
        self._visual_resolution_key: tuple[object, ...] | None = None
        self._video_lookahead_key: tuple[object, ...] | None = None
        self._video_cut_prewarm_key: tuple[object, ...] | None = None
        # Runtime feedback of the one proxy policy: this owner only reports what
        # it already measures (issue -> accepted demand), so no second timer,
        # decoding benchmark or attribution model is created here.
        self._preview_decode_observer = None
        # Session-only preview raster quality.  The user choice, the
        # monitor-derived ceiling, the adaptive evidence and the resolved tier
        # are runtime values: they never enter the Project, history, dirty
        # state, recovery or Export.
        if not isinstance(quality_tuning, AutoPreviewQualityTuning):
            raise TypeError("quality_tuning must be an AutoPreviewQualityTuning")
        self._quality_choice = PreviewQualityChoice.AUTO
        self._monitor_display_pixels: tuple[int, int] | None = None
        self._auto_quality = AutoPreviewQualityController(
            budget=self._edit_rate.frame_duration,
            tuning=quality_tuning,
        )
        self._preview_raster_scale = self._auto_quality.scale
        self._issued_requests: deque[tuple[Time, Fraction, Time]] = deque(
            maxlen=self._MAX_TRACKED_REQUESTS
        )
        # The last user intent on this session's exact clock. ``None`` means no
        # interaction has happened yet, so a freshly opened paused Preview does
        # not start an interaction window it never had.
        self._last_interaction_at: Time | None = None
        self._monotonic_anchor = clock.now
        self._monotonic_position_anchor = Time.zero()
        self._visual_lag_anchor: Time | None = None
        # Whether this generation is a continuous scrub whose monitor may show
        # a nearby decoded picture until the exact one is asked for on release.
        self._approximate_scrub = False
        # When the video pipeline last produced an accepted picture, on this
        # session's exact clock. It separates "behind but still producing"
        # (display rate decimation) from "no progress at all" (a real stall),
        # and it is the only evidence the catch-up policy uses.
        self._last_video_progress_at: Time | None = None
        self._video_stall_since: Time | None = None
        self._video_stall_reported = False
        self._ensure_window()
        aligned = _align_to_edit_rate(initial_position, self.edit_rate)
        if aligned >= self.duration:
            aligned = self.duration
        self._state = self._new_generation(
            position=aligned,
            requested_playing=False,
            reset_device=False,
        )

    # ---- Session-only preview raster quality ------------------------------

    @property
    def preview_quality(self) -> PreviewQualityChoice:
        """Return the per-session preview quality choice (never Project data)."""

        return self._quality_choice

    @property
    def preview_raster_scale(self) -> Fraction:
        """Return the exact raster scale the current choice resolves to."""

        return self._preview_raster_scale

    @property
    def quality_tuning(self) -> AutoPreviewQualityTuning:
        """Return the session-only automatic policy thresholds."""

        return self._auto_quality.tuning

    @property
    def quality_settle_pending(self) -> bool:
        """True while an idle automatic Preview still has to restore clarity.

        The scheduler keeps pumping while this is set, so the settle window is
        measured on this owner's own clock instead of a Qt timer.
        """

        if self._quality_choice is not PreviewQualityChoice.AUTO:
            return False
        if self._closing or self._closed:
            return False
        return self._preview_raster_scale != self._auto_quality.base_scale

    @property
    def quality_pump_pending(self) -> bool:
        """True while the automatic policy still needs a scheduler wakeup.

        Two states need one: an idle Preview whose picture is still below the
        monitor ceiling (the settle), and a paused interaction window. Paused
        seeking is an interaction like playback: without a wakeup the policy can
        neither observe sustained over-budget requests nor finish its own settle
        window, because a tier that starts at the ceiling has nothing pending.
        The window is bounded by the documented settle threshold, so this never
        keeps a timer alive on an idle monitor. A manual tier never asks for a
        wakeup at all.
        """

        if self._quality_choice is not PreviewQualityChoice.AUTO:
            return False
        if self._closing or self._closed:
            return False
        if self.quality_settle_pending:
            return True
        if self._state.requested_playing:
            return False
        last = self._last_interaction_at
        return last is not None and (
            self._clock.now - last < self._auto_quality.tuning.settle
        )

    def set_preview_quality(self, choice: PreviewQualityChoice) -> AVPreviewState:
        """Select the preview raster quality of this Preview session.

        The choice is per-tab session state: it is not persisted, never enters
        the Project, history, dirty state or Export, and it never changes the
        Project canvas or the delivered output size of an Export. A manual
        choice is stable: the automatic policy is not consulted at all while a
        manual tier is selected.
        """

        self._ensure_open()
        if not isinstance(choice, PreviewQualityChoice):
            raise TypeError("choice must be a PreviewQualityChoice")
        self._last_interaction_at = self._clock.now
        if choice is not self._quality_choice:
            self._quality_choice = choice
            if choice is PreviewQualityChoice.AUTO:
                # Re-entry into automatic mode starts from the monitor-derived
                # ceiling and fresh evidence, so stale observations of a manual
                # tier can never steer it.
                self._auto_quality.set_base_scale(
                    self._auto_base_scale(),
                    self._clock.now,
                )
                self._settle_quality_if_idle()
        return self._apply_preview_raster_scale()

    def set_monitor_display_pixels(self, width: int, height: int) -> AVPreviewState:
        """Report the physical pixels the monitor actually draws.

        The Program Monitor reports its canvas rectangle multiplied by the
        device pixel ratio. Nothing is persisted: the value only derives the
        automatic ceiling, i.e. the smallest tier that still covers the display.
        """

        self._ensure_open()
        for value in (width, height):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(
                    "monitor display pixels must be non-negative integers"
                )
        pixels = None if width <= 0 or height <= 0 else (width, height)
        if pixels == self._monitor_display_pixels:
            return self._state
        self._monitor_display_pixels = pixels
        self._auto_quality.set_base_scale(
            self._auto_base_scale(),
            self._clock.now,
        )
        self._settle_quality_if_idle()
        return self._apply_preview_raster_scale()

    def observe_preview_display_cost(self, cost: PreviewDisplayCost) -> None:
        """Attribute one monitor measurement to the frame it was measured for.

        The Qt display adapter reports what it cost to turn one accepted frame
        into display pixels.  Only the frame this report was measured for may
        contribute, and only at the monitor geometry that is currently reported.
        The report names that frame with its complete identity (generation,
        clip, exact Program time and raster tier), and the automatic policy adds
        it to the pending delivery of that same identity only.  Generation and
        tier alone are not enough: two consecutive frames of one generation
        share both, so a late report of the older one must never be added to the
        newer one's request sample.  A report whose frame sample was already
        committed is dropped and leaves the still-open delivery untouched.

        Nothing is published: this changes no state, no tier by itself and no
        Project value, so it must not trigger a state projection either.
        """

        if not isinstance(cost, PreviewDisplayCost):
            raise TypeError("cost must be a PreviewDisplayCost")
        if self._closing or self._closed:
            return
        if cost.generation != self._generation:
            # A report of a superseded generation describes work this owner
            # already cancelled, and its pending delivery ended with that
            # generation, so it is not evidence about the current one.
            return
        if cost.canvas_pixels != self._monitor_display_pixels:
            # Without a reported geometry there is nothing to prove the report
            # belongs to the current monitor, so it cannot become evidence.
            return
        self._auto_quality.observe_display_cost(
            cost.cost,
            frame_key=cost.frame_key,
        )

    def _discard_quality_pending_delivery(self) -> None:
        """End the open quality delivery of a generation being superseded.

        The workers of the old generation are cancelled with it, so its
        request cost is no longer evidence: it must not be completed by a late
        monitor report of that generation and must not be committed by the
        next ``tick``. Completed samples are untouched - they describe the
        tier and the machine, not the generation that ended.
        """

        self._auto_quality.discard_pending_delivery()

    def _settle_quality_if_idle(self) -> None:
        """Restore the idle automatic tier without waiting for another wakeup.

        A ceiling change (a resize, a new monitor) or re-entering automatic mode
        is not an interaction: an idle monitor publishes the clear picture of its
        new ceiling immediately instead of showing the old tier until the settle
        window elapses.  A playing Preview keeps the adaptive path.
        """

        if self._quality_choice is not PreviewQualityChoice.AUTO:
            return
        if self._state.requested_playing:
            return
        self._auto_quality.tick(
            self._clock.now,
            interactive=False,
            backlog_frames=0,
        )

    def _auto_base_scale(self) -> Fraction:
        self._ensure_window()
        projection = self._program_projection
        canvas = projection.window.canvas_intent.canvas
        return auto_base_raster_scale(
            canvas_display_raster_size(canvas),
            self._monitor_display_pixels,
        )

    def _apply_preview_raster_scale(self) -> AVPreviewState:
        """Resolve the current tier and re-issue the demand when it changed."""

        scale = resolve_preview_raster_scale(
            self._quality_choice,
            controller=self._auto_quality,
        )
        changed = scale != self._preview_raster_scale
        self._preview_raster_scale = scale
        if not changed:
            self._publish_preview_quality()
            return self._state
        self._publish_preview_quality()
        if self._state.playback_status in (
            PlaybackStatus.ERROR,
            PlaybackStatus.CLOSED,
        ):
            return self._state
        # The tier is part of the demand identity, so the old in-flight demand
        # can no longer satisfy this Preview. Reissuing keeps the accepted
        # picture on screen: no frame is cleared and no stale time is promoted.
        self._sync_visual(force=True)
        return self._state

    def _publish_preview_quality(self) -> None:
        if (
            self._state.preview_quality is self._quality_choice
            and self._state.preview_raster_scale == self._preview_raster_scale
        ):
            return
        self._state = replace(
            self._state,
            preview_quality=self._quality_choice,
            preview_raster_scale=self._preview_raster_scale,
        )

    def _tick_preview_quality(self) -> None:
        """One automatic-policy wakeup on this owner's exact clock."""

        if self._quality_choice is not PreviewQualityChoice.AUTO:
            return
        if self._state.playback_status in (
            PlaybackStatus.ERROR,
            PlaybackStatus.CLOSED,
        ):
            return
        now = self._clock.now
        last = self._last_interaction_at
        interactive = self._state.requested_playing or (
            last is not None
            and now - last < self._auto_quality.tuning.settle
        )
        backlog = 0
        frame = self._state.frame
        if frame is not None:
            frames = (
                self._state.position - frame.presentation_time
            ).to_fraction() / self._edit_rate.frame_duration.to_fraction()
            if frames > 0:
                backlog = int(frames)
        self._auto_quality.tick(
            now,
            interactive=interactive,
            backlog_frames=backlog,
        )
        self._apply_preview_raster_scale()

    @property
    def project_id(self) -> EntityId:
        return self._project_id

    @property
    def program(self) -> ProgramEvaluationSuccess:
        return self._program

    @property
    def timeline_id(self) -> EntityId:
        return self._timeline_id

    @property
    def monitor_draft(self):
        """Return the one live session-only monitor draft, if any.

        Read-only accessor for consumers that must not act on a picture which
        still shows uncommitted values (for example cover-frame capture). It
        never exposes a second draft state and never writes.
        """

        return self._monitor_draft

    @property
    def state(self) -> AVPreviewState:
        return self._state

    def _set_playback_failure_observer(self, observer: object | None) -> None:
        """Bind the runtime-owned private failure handoff without changing state ownership."""

        if observer is not None and not callable(observer):
            raise TypeError("playback failure observer must be callable or None")
        self._playback_failure_observer = observer
        if observer is not None and self._pending_playback_failure is not None:
            pending = self._pending_playback_failure
            self._pending_playback_failure = None
            self._deliver_playback_failure(*pending)

    def _set_preview_decode_observer(self, observer: object | None) -> None:
        """Bind the runtime proxy-feedback sink of measured Preview deliveries.

        The callback receives one :class:`ProxyPlaybackSample` per accepted
        authoritative demand whose layers all decoded from their original media.
        A demand that used a verified proxy is reported publicly by the resolver
        but never re-fed as evidence for another proxy.
        """

        if observer is not None and not callable(observer):
            raise TypeError("preview decode observer must be callable or None")
        self._preview_decode_observer = observer

    def refresh_decode_source(self) -> AVPreviewState:
        """Re-submit the current demand under the current decode source.

        A proxy becoming usable or a consumer switching its proxy policy changes
        the physical decode source of a value-identical demand. The Program
        demand value itself cannot change for that, so the same demand is
        re-submitted explicitly: waiting for a *different* demand would leave a
        paused Program waiting for an original-media decode (a long-GOP scan)
        the finished proxy has already made unnecessary. The adapter submits the
        same Program identity under a new serial and drops a superseded source's
        frame, so no black flash and no Project change is involved.
        """

        self._ensure_open()
        if self._state.playback_status in (
            PlaybackStatus.ERROR,
            PlaybackStatus.CLOSED,
        ):
            return self._state
        self._sync_visual(force=True)
        request = self._state.video_request
        if request is not None:
            self._issue_video_request(request, resubmit=True)
        return self._state

    def _attach_audio_ports(
        self,
        *,
        audio_device: AudioDevicePort | None,
        audio_decoder: AudioDecoderPort,
    ) -> None:
        """Bind the audio ports a Program gained after this owner was opened.

        A composition builds the ports from the first admitted Program, so a
        Program without audio opens without them. A later refresh can still
        introduce the first audio contribution (for example placing the first
        A/V clip on an empty Timeline); Play then needs the same device and
        decoder an audio Program would have opened with. The ports are attached
        to this existing owner exactly once, so generation, device epoch,
        position, transport intent and stale-result acceptance keep their
        single monotonic identity instead of being reset by a replacement
        stack. A genuinely unavailable device stays ``None`` and keeps the
        later typed ``audio_output_device_missing`` failure; no silent or
        monotonic fallback is introduced here.
        """

        if self._closing or self._closed:
            raise RuntimeError("AV preview coordinator is closed")
        if self._audio_device is not None or self._audio_decoder is not None:
            raise RuntimeError("AV preview coordinator already owns audio ports")
        if audio_decoder is None:
            raise ValueError("audio_decoder must be provided")
        self._audio_device = audio_device
        self._audio_decoder = audio_decoder

    @property
    def tuning(self) -> AVPlaybackTuning:
        return self._tuning

    @property
    def edit_rate(self) -> FrameRate:
        return self._edit_rate

    @property
    def duration(self) -> Time:
        return self._duration

    def _ensure_window(self, at: Time | None = None) -> None:
        """Reuse the current execution window or compile the next one.

        The left edge is anchored to the real playhead, so the current
        floor-to-edit-rate video time and its one-frame lookahead are always
        covered.  A forward audio query may extend only the right edge to
        include the query cursor; it never moves the left edge and never adds
        the high-watermark to the cursor.  The prefill target is derived from
        the playhead, so the high-watermark is applied exactly once.  The
        window is reused while it covers both edges and is recompiled only when
        a real demand is not covered, so interleaved video/audio queries cannot
        oscillate.  Recompilation is deterministic and does not change the
        generation: a demand for the same Program time stays identical.
        """

        duration = self._duration
        playhead = self._window_position
        frame = self._edit_rate.frame_duration
        reserve = max(self._tuning.high_watermark, frame)
        left = playhead - frame
        if left < Time.zero():
            left = Time.zero()
        if duration > Time.zero() and left > duration:
            left = duration
        # The audio prefill target comes from the playhead, not the cursor.
        right = playhead + reserve
        if duration > Time.zero() and right > duration:
            right = duration
        if at is not None and at < duration and at >= right:
            # A forward query extends the right edge just enough to be strictly
            # inside the half-open range; the left edge is unchanged.
            right = min(at + frame, duration)
        projection = self._program_projection
        if projection is not None and projection.covers(left, right):
            return
        horizon = max(
            _PREVIEW_WINDOW_HORIZON,
            reserve + frame,
            _PREVIEW_PREWARM_LEAD + frame,
        )
        if duration > Time.zero():
            end = min(left + horizon, duration)
        else:
            end = Time.zero()
        if end < right:
            end = right
        if duration <= Time.zero() or end <= left:
            window = compile_program_execution_window(
                self._program,
                source_revisions=self._source_revisions,
            )
        else:
            window = compile_program_execution_window(
                self._program,
                window_range=TimeRange(left, end - left),
                source_revisions=self._source_revisions,
            )
        self._program_projection = _ProgramPreviewProjection(
            self._program,
            window,
            source_pixel_aspect_ratios=self._source_pixel_aspect_ratios,
            monitor_bypass=self._monitor_bypass,
            monitor_color_bypass=self._monitor_color_bypass,
            monitor_draft=self._monitor_draft,
            lut_library=self._lut_library,
            approximate_scrub=self._approximate_scrub,
        )

    @staticmethod
    def audio_analysis_window(self) -> ProgramExecutionWindow:
        """Compile the whole-Program window an analysis of this tab needs.

        Preview itself evaluates only a bounded window around the playhead. A
        loudness analysis measures one Element's *own* continuous program range,
        so it compiles the full Program window from the same admitted Program and
        the same source revisions instead of borrowing a partial window. The
        returned value is pure and never becomes Preview state.
        """

        return compile_program_execution_window(
            self._program,
            source_revisions=self._source_revisions,
        )

    def describe_program(
        program: ProgramEvaluationSuccess,
    ) -> tuple[FrameRate, Time, bool]:
        window = compile_program_execution_window(
            program,
            source_revisions={},
        )
        return (
            window.edit_rate,
            window.duration,
            window.has_future_audio(Time.zero()),
        )

    def play(self) -> AVPreviewState:
        self._ensure_open()
        status = self._state.playback_status
        if status is PlaybackStatus.ERROR:
            return self._state
        if status is PlaybackStatus.ENDED or self._state.position >= self.duration:
            return self._new_generation(
                position=Time.zero(),
                requested_playing=True,
                reset_device=self._device_epoch > 0,
            )
        if status in (
            PlaybackStatus.PLAYING,
            PlaybackStatus.BUFFERING,
            PlaybackStatus.SEEKING,
        ) and self._state.requested_playing:
            return self._state

        self._last_interaction_at = self._clock.now
        self._state = replace(self._state, requested_playing=True)
        self._sync_video_lookahead()
        self._sync_video_cut_prewarm()
        if self._state.clock_kind is PlaybackClockKind.AUDIO_DEVICE:
            return self._play_with_audio_clock()
        return self._play_with_monotonic_clock()

    def pause(self) -> AVPreviewState:
        self._ensure_open()
        # Pause is an interaction: the idle settle window that restores the
        # clear automatic picture starts here, not at the beginning of the run.
        self._last_interaction_at = self._clock.now
        self._retry_pending = False
        status = self._state.playback_status
        if status in (
            PlaybackStatus.PAUSED,
            PlaybackStatus.ENDED,
            PlaybackStatus.ERROR,
        ):
            if self._state.requested_playing:
                self._state = replace(self._state, requested_playing=False)
            return self._state

        if status in (PlaybackStatus.BUFFERING, PlaybackStatus.SEEKING):
            if self._pending_audio_request is not None and self._audio_decoder is not None:
                self._audio_decoder.cancel(generation=self._generation)
                self._pending_audio_request = None
            self._state = replace(
                self._state,
                requested_playing=False,
                playback_status=PlaybackStatus.PAUSED,
                audio_request=None,
                pending_audio_work=False,
            )
            return self._state

        if self._state.clock_kind is PlaybackClockKind.AUDIO_DEVICE:
            self._capture_audio_position()
            if self._state.playback_status is PlaybackStatus.ERROR:
                if self._state.requested_playing:
                    self._state = replace(self._state, requested_playing=False)
                return self._state
            if self._audio_device is not None and self._device_epoch > 0:
                try:
                    if self._state.device_state is AudioDeviceRunState.ACTIVE:
                        self._audio_device.suspend(device_epoch=self._device_epoch)
                        device_state = AudioDeviceRunState.SUSPENDED
                    else:
                        device_state = self._state.device_state
                except PlaybackPortFailure as error:
                    return self._set_port_error(error)
                except Exception as error:
                    return self._set_caught_error(error, "port")
            else:
                device_state = self._state.device_state
            if self._pending_audio_request is not None and self._audio_decoder is not None:
                self._audio_decoder.cancel(generation=self._generation)
                self._pending_audio_request = None
            self._state = replace(
                self._state,
                requested_playing=False,
                playback_status=PlaybackStatus.PAUSED,
                audio_request=None,
                pending_audio_work=False,
                device_state=device_state,
            )
            return self._state

        self._capture_monotonic_position()
        if self._state.playback_status is PlaybackStatus.ENDED:
            return self._state
        self._state = replace(
            self._state,
            requested_playing=False,
            playback_status=PlaybackStatus.PAUSED,
        )
        return self._state

    def seek(
        self,
        at: Time,
        *,
        scrub: bool = False,
        approximate: bool | None = None,
    ) -> AVPreviewState:
        """Seek to one Program time.

        ``scrub`` keeps the audio device and uses the prepared demand path of a
        continuous drag. ``approximate`` defaults to ``scrub``: while the drag
        is in progress the monitor may show the nearest decoded picture, and the
        release asks for the exact final frame with ``approximate=False`` on the
        same scrub path (no device reset, no second clock).
        """

        self._ensure_open()
        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        if at < Time.zero():
            return self._invalid_seek(at)
        if approximate is None:
            approximate = scrub
        if not isinstance(approximate, bool):
            raise TypeError("approximate must be a bool or None")
        self._capture_current_position()
        self._last_interaction_at = self._clock.now
        requested = self._state.requested_playing
        aligned = _align_to_edit_rate(at, self.edit_rate)
        if aligned >= self.duration:
            aligned = self.duration
            requested = False
        return self._new_generation(
            position=aligned,
            requested_playing=requested,
            reset_device=self._device_epoch > 0 and not scrub,
            prepare_video=scrub,
            approximate_video=approximate,
        )

    def set_monitor_effect_bypass(
        self,
        bypass: frozenset[tuple[str, str]],
    ) -> AVPreviewState:
        """Apply one session-only monitor comparison bypass.

        Only the listed (clip_id, effect_id) entries are skipped in the Program
        Preview demand. Project, history, dirty, revision, selection and the
        Export plan are untouched; clearing the set restores the exact saved
        stack on the next refresh.
        """

        self._ensure_open()
        resolved = frozenset(bypass)
        if resolved == self._monitor_bypass:
            return self._state
        self._monitor_bypass = resolved
        self._program_projection = None
        self._ensure_window()
        return self.refresh()

    def set_monitor_color_bypass(
        self,
        bypass: frozenset[str],
    ) -> AVPreviewState:
        """Apply one session-only basic-grading monitor bypass.

        Only the listed Clip IDs skip their Clip-owned color grade in the
        Program Preview demand. Project, history, dirty, revision, selection and
        Export are untouched; Export never reads this state.
        """

        self._ensure_open()
        resolved = frozenset(bypass)
        if resolved == self._monitor_color_bypass:
            return self._state
        self._monitor_color_bypass = resolved
        self._program_projection = None
        self._ensure_window()
        return self.refresh()

    def set_monitor_draft(
        self,
        draft: object | None,
    ) -> AVPreviewState:
        """Apply one session-only monitor parameter draft to Program Preview.

        The one draft replaces the accepted value of the exact identity it
        names (one graphics object, one video Clip's Transform/Opacity/effect
        parameters, or one Track/Element level) inside the Program demand. It
        never enters the Project, history, dirty state, revision, recovery
        candidates, the Export plan or its frozen inputs, and clearing it
        restores the persisted values on the next refresh. A different draft
        object replaces the previous one, so no consumer can stack two drafts.
        """

        self._ensure_open()
        resolved = _require_monitor_draft(draft)
        if resolved is self._monitor_draft:
            return self._state
        if resolved == self._monitor_draft:
            return self._state
        self._monitor_draft = resolved
        self._program_projection = None
        self._ensure_window()
        return self.refresh()

    def refresh(self) -> AVPreviewState:
        """Invalidate all runtime work and re-plan the exact current position."""
        self._ensure_open()
        self._capture_current_position()
        return self._new_generation(
            position=self._state.position,
            requested_playing=self._state.requested_playing,
            reset_device=self._device_epoch > 0,
        )

    def _begin_refresh(self) -> AVPreviewState:
        """Enter refresh waiting phase: invalidate work, silence audio, bump generation."""
        self._ensure_open()
        self._capture_current_position()
        was_error = self._state.playback_status is PlaybackStatus.ERROR
        retained_error = self._state.error if was_error else None
        was_ended = self._state.playback_status is PlaybackStatus.ENDED
        requested = (
            self._state.requested_playing
            and not was_ended
        )

        old_generation = self._generation
        self._generation += 1
        self._discard_quality_pending_delivery()
        self._cancel_workers(old_generation)

        port_failure: PlaybackPortFailure | None = None
        port_exception: BaseException | None = None

        # Silence audio device and invalidate device epoch
        if self._audio_device is not None and self._device_epoch > 0:
            previous_epoch = self._device_epoch
            self._device_epoch += 1
            try:
                if self._state.device_state is AudioDeviceRunState.ACTIVE:
                    self._audio_device.suspend(device_epoch=previous_epoch)
            except PlaybackPortFailure as error:
                port_failure = error
            except Exception as error:
                port_exception = error
            try:
                self._audio_device.stop(device_epoch=previous_epoch)
            except PlaybackPortFailure as error:
                if port_failure is None and port_exception is None:
                    port_failure = error
            except Exception as error:
                if port_failure is None and port_exception is None:
                    port_exception = error

        self._pending_audio_request = None
        self._device_supplied_frame = self._epoch_output_start
        self._meter_blocks.clear()
        self._release_video_frames("refresh")
        self._video_request_pending = None
        self._video_request_merged = False
        self._video_lookahead_request = ()
        self._video_cut_prewarm_request = None
        self._invalidate_visual_resolution()
        self._epoch_prepared = False
        self._refresh_pending = True
        self._retry_pending = False

        if was_error:
            updated_error = (
                replace(
                    retained_error,
                    generation=self._generation,
                    device_epoch=self._device_epoch,
                )
                if retained_error is not None
                else None
            )
            self._state = replace(
                self._state,
                generation=self._generation,
                device_epoch=self._device_epoch,
                playback_status=PlaybackStatus.ERROR,
                visual_status=VisualStatus.ERROR,
                requested_playing=requested,
                buffered_until=None,
                submitted_until=None,
                video_request=None,
                audio_request=None,
                frame=None,
                error=updated_error,
                device_state=AudioDeviceRunState.STOPPED,
                pending_audio_work=False,
                all_output_submitted=False,
                preview_quality=self._quality_choice,
                preview_raster_scale=self._preview_raster_scale,
            )
        else:
            self._state = replace(
                self._state,
                generation=self._generation,
                device_epoch=self._device_epoch,
                playback_status=(
                    PlaybackStatus.BUFFERING if requested else PlaybackStatus.PAUSED
                ),
                visual_status=VisualStatus.LOADING,
                requested_playing=requested,
                buffered_until=None,
                submitted_until=None,
                video_request=None,
                audio_request=None,
                frame=None,
                error=None,
                device_state=AudioDeviceRunState.STOPPED,
                pending_audio_work=False,
                all_output_submitted=False,
                preview_quality=self._quality_choice,
                preview_raster_scale=self._preview_raster_scale,
            )

        if port_exception is not None:
            return self._set_caught_error(port_exception, "port")
        if port_failure is not None:
            return self._set_port_error(port_failure)
        return self._state

    def _complete_refresh(
        self,
        program: ProgramEvaluationSuccess,
        *,
        position: Time | None = None,
        requested_playing: bool | None = None,
        source_revisions: Mapping[str, int] | None = None,
        source_pixel_aspect_ratios: Mapping[tuple[str, int], Fraction]
        | None = None,
    ) -> AVPreviewState:
        """Bind freshly admitted Program and complete refresh with final generation."""
        self._ensure_open()
        if source_revisions is not None:
            self._source_revisions = dict(source_revisions)
        if source_pixel_aspect_ratios is not None:
            self._source_pixel_aspect_ratios = dict(
                source_pixel_aspect_ratios
            )
        if (
            program.correlation.project_id != self._project_id
            or program.correlation.graph_id != self._timeline_id
        ):
            raise ValueError("Preview Program identity cannot change")
        self._refresh_pending = False
        self._program = program
        self._duration = program.semantics.header.eos
        self._edit_rate = program.semantics.header.edit_rate
        self._program_projection = None

        execute_queued_retry = getattr(self, "_retry_pending", False)
        self._retry_pending = False

        if requested_playing is None:
            # Respect any pause/loss that occurred during refresh pending window
            requested_playing = self._state.requested_playing
        elif not requested_playing:
            # Explicit pause / foreground loss during refresh also revokes queued retry
            execute_queued_retry = False

        target_pos = self._state.position if position is None else position
        return self._new_generation(
            position=target_pos,
            requested_playing=requested_playing,
            reset_device=self._device_epoch > 0,
            clear_error=execute_queued_retry,
            bump_generation=True,
        )

    def _refresh_program(
        self,
        program: ProgramEvaluationSuccess,
        *,
        requested_playing: bool | None = None,
    ) -> AVPreviewState:
        return self._complete_refresh(program, requested_playing=requested_playing)

    def retry(self) -> AVPreviewState:
        self._ensure_open()
        if self._state.playback_status is not PlaybackStatus.ERROR:
            return self._state
        if getattr(self, "_refresh_pending", False):
            # Record queued retry intent without dispatching on old Program.
            # Strictly preserves existing playback/paused intent per PM-REQ-080.
            self._retry_pending = True
            return self._state
        return self._new_generation(
            position=self._state.position,
            requested_playing=self._state.requested_playing,
            reset_device=self._device_epoch > 0,
            clear_error=True,
        )

    def pump(self) -> AVPreviewState:
        """Process one deterministic scheduler wakeup without owning a timer."""
        self._ensure_open()
        if getattr(self, "_refresh_pending", False):
            return self._state
        self._pump_transport()
        # The automatic raster policy runs on this owner's own clock after the
        # transport step, so a paused monitor can settle back to clarity without
        # a second timer and a tier change never issues a demand the same
        # wakeup is about to supersede with the advanced position.
        self._tick_preview_quality()
        return self._state

    def _pump_transport(self) -> AVPreviewState:
        """Advance the transport by exactly one scheduler wakeup."""
        if self._state.playback_status is PlaybackStatus.ERROR:
            return self._state
        if self._state.playback_status is PlaybackStatus.PLAYING:
            if self._state.clock_kind is PlaybackClockKind.AUDIO_DEVICE:
                if self._audio_device is None:
                    return self._set_error(
                        PlaybackErrorKind.AUDIO_DEVICE,
                        "audio_output_device_missing",
                        "Audio-device playback requires an audio device port",
                    )
                try:
                    observation = self._audio_device.observation(
                        device_epoch=self._device_epoch
                    )
                except PlaybackPortFailure as error:
                    return self._set_port_error(error)
                except Exception as error:
                    return self._set_caught_error(error, "port")
                return self.accept_audio_device_observation(observation)
            self._capture_monotonic_position()
            if self._state.playback_status is PlaybackStatus.PLAYING:
                self._sync_visual()
            return self._state

        if self._state.playback_status is PlaybackStatus.BUFFERING:
            if self._state.clock_kind is PlaybackClockKind.AUDIO_DEVICE:
                if self._state.visual_status is VisualStatus.LOADING:
                    self._request_frozen_video_if_idle()
                self._ensure_audio_fill()
                self._maybe_start_audio()
            else:
                if self._state.visual_status is VisualStatus.LOADING:
                    self._request_frozen_video_if_idle()
                self._maybe_start_monotonic()
        return self._state

    def _superseded_at_same_time_and_tier(self, frame: AVPreviewFrame) -> bool:
        """True when this delivery replaces a buffered frame of the same facts."""

        if not preview_frame_ledger().enabled:
            return False
        return any(
            value.presentation_time == frame.presentation_time
            and value.raster_scale == frame.raster_scale
            for value in self._video_frames
        )

    def _retained_video_bytes(self) -> int:
        """Delivered payload bytes the coordinator's frame buffer still holds."""

        ledger = preview_frame_ledger()
        if not ledger.enabled:
            return 0
        return ledger.retained_bytes(
            tuple(
                _frame_ledger_identity(value) for value in self._video_frames
            )
        )

    def _release_video_frames(self, reason: str) -> None:
        """Drop every buffered frame and record the release for the ledger."""

        ledger = preview_frame_ledger()
        if ledger.enabled and self._video_frames:
            ledger.record_frame(
                event=PreviewFrameEvent.RELEASED,
                reason=reason,
                retained_frames=len(self._video_frames),
                retained_bytes=self._retained_video_bytes(),
            )
        self._video_frames.clear()

    def accept_video_frame(self, frame: AVPreviewFrame) -> AVPreviewState:
        if not isinstance(frame, AVPreviewFrame):
            raise TypeError("frame must be an AVPreviewFrame")
        ledger = preview_frame_ledger()
        identity = (
            _frame_ledger_identity(frame) if ledger.enabled else None
        )
        if self._closing or self._closed or frame.generation != self._generation:
            ledger.record_frame(
                event=PreviewFrameEvent.DROPPED,
                identity=identity,
                reason=(
                    "closed"
                    if self._closing or self._closed
                    else "generation"
                ),
                retained_frames=len(self._video_frames),
                retained_bytes=self._retained_video_bytes(),
            )
            return self._state
        if (
            not frame.exact
            and self._state.video_request is not None
            and not self._state.video_request.approximate_scrub
        ):
            # A temporary scrub picture can only ever answer a scrub demand; it
            # must not enter the buffer of an exact demand (release, pause,
            # step, discrete seek or playback).
            ledger.record_frame(
                event=PreviewFrameEvent.DROPPED,
                identity=identity,
                reason="approximate_demand",
                retained_frames=len(self._video_frames),
                retained_bytes=self._retained_video_bytes(),
            )
            return self._state
        if self._superseded_at_same_time_and_tier(frame):
            # A newer delivery of the same Program time and raster tier really
            # replaces the older copy; the superseded one is only kept until
            # the selection drops it.
            ledger.record_frame(
                event=PreviewFrameEvent.REPLACED,
                identity=identity,
                reason="same_time_tier",
                retained_frames=len(self._video_frames),
                retained_bytes=self._retained_video_bytes(),
            )
        if frame not in self._video_frames:
            self._video_frames.append(frame)
            self._video_arrival_serial += 1
        self._record_decode_source_fallbacks(frame)
        self._video_frames.sort(key=lambda value: value.presentation_time.to_fraction())
        self._video_frames = self._video_frames[-self._MAX_BUFFERED_VIDEO_FRAMES:]
        pending = self._video_request_pending
        if (
            pending is not None
            and frame.clip_id == pending.clip_id
            and frame.presentation_time == pending.timeline_time
            and frame.raster_scale == pending.raster_scale
            and (frame.exact or pending.approximate_scrub)
        ):
            self._video_request_pending = None
        issued_at = self._issued_at_for(frame)
        if issued_at is not None:
            latency = self._clock.now - issued_at
            if latency >= Time.zero():
                self._auto_quality.observe_delivery(
                    latency,
                    frame_key=_quality_frame_key(frame),
                )
                self._observe_preview_decode(frame, latency)
        self._select_video_frame()
        self._video_request_merged = False
        ledger.record_frame(
            event=PreviewFrameEvent.ACCEPTED,
            identity=identity,
            retained_frames=len(self._video_frames),
            retained_bytes=self._retained_video_bytes(),
        )
        if self._state.playback_status is PlaybackStatus.BUFFERING:
            if self._state.clock_kind is PlaybackClockKind.AUDIO_DEVICE:
                self._maybe_start_audio()
            else:
                self._maybe_start_monotonic()
        return self._state

    def _record_decode_source_fallbacks(self, frame: AVPreviewFrame) -> None:
        """Attach the bounded "proxy was not usable" fact to the run.

        A fallback is already a typed runtime decision of the decode-source
        resolver; this only surfaces it once in the existing diagnostic code
        vocabulary (deduplicated, never a per-frame log). The exact reason and
        the physical binding of *this* delivery stay on
        ``frame.decode_sources``.
        """

        for source in frame.decode_sources:
            if source.fallback_reason is not None:
                self._append_diagnostic("video_decode_original_fallback")
                return

    def _observe_preview_decode(
        self,
        frame: AVPreviewFrame,
        latency: Time,
    ) -> None:
        """Report one measured delivery that is attributable to source decode.

        Only a single-layer demand whose layer decoded from its *original* media
        is reported: a multi-layer composite, an effect chain or a proxy delivery
        would mix costs this owner cannot separate, and inventing a decoder time
        for them would be dishonest. The measured value stays "issue to accepted
        frame", which includes the shared compositor, and the proxy policy treats
        it as a lower bound of decode pressure.
        """

        observer = self._preview_decode_observer
        if observer is None:
            return
        if len(frame.decode_sources) != 1:
            return
        source = frame.decode_sources[0]
        if source.kind is not DecodeSourceKind.ORIGINAL:
            return
        request = self._state.video_request
        if request is None or len(request.layers) != 1:
            return
        try:
            observer(
                ProxyPlaybackSample(
                    asset_id=source.asset_id,
                    media_revision=source.media_revision,
                    observed_at=self._clock.now,
                    demand_time=frame.presentation_time,
                    latency=latency,
                    budget=self._edit_rate.frame_duration,
                    playing=(
                        self._state.playback_status is PlaybackStatus.PLAYING
                    ),
                )
            )
        except Exception:  # pragma: no cover - defensive boundary
            return

    def accept_pcm_buffered(self, result: PCMBuffered) -> AVPreviewState:
        if not isinstance(result, PCMBuffered):
            raise TypeError("result must be a PCMBuffered")
        pending = self._pending_audio_request
        if (
            self._closing
            or self._closed
            or pending is None
            or result.generation != self._generation
            or result.device_epoch != self._device_epoch
            or result.request_id != pending.request_id
        ):
            return self._state
        if result.timeline_range != pending.timeline_range:
            return self._set_error(
                PlaybackErrorKind.PLAYBACK,
                "playback_audio_result_mismatch",
                "Audio result range does not match the pending request",
            )

        expected_start = audio_sample_index_at_or_after(
            pending.timeline_range.start,
            pending.output_spec.sample_rate,
        )
        expected_end = audio_sample_index_at_or_after(
            pending.timeline_range.end,
            pending.output_spec.sample_rate,
        )
        blocks = result.blocks
        if not blocks or blocks[0].output_start_frame != expected_start:
            return self._set_error(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "Audio result does not start at the requested output index",
            )
        if blocks[-1].output_end_frame != expected_end:
            return self._set_error(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "Completed audio result does not end at the requested output index",
            )
        if not self._write_pcm_blocks(blocks):
            return self._state

        self._meter_blocks.extend(blocks)
        # The PCM queue cap bounds these blocks by frames, not block count.
        # Keep every unconsumed block, including short decoder output blocks;
        # device observations discard consumed meter data.
        self._buffer_cursor = pending.timeline_range.end
        self._pending_audio_request = None
        self._state = replace(
            self._state,
            audio_request=None,
            pending_audio_work=False,
            buffered_until=self._buffer_cursor,
            submitted_until=self._buffer_cursor,
        )
        self._ensure_audio_fill()
        self._maybe_start_audio()
        return self._state

    def accept_audio_device_observation(
        self,
        observation: AudioDeviceObservation,
    ) -> AVPreviewState:
        if not isinstance(observation, AudioDeviceObservation):
            raise TypeError("observation must be an AudioDeviceObservation")
        if (
            self._closing
            or self._closed
            or observation.device_epoch != self._device_epoch
        ):
            return self._state
        if self._state.playback_status in (
            PlaybackStatus.ENDED,
            PlaybackStatus.ERROR,
        ):
            return self._state
        if observation.processed_duration < Time.zero():
            return self._set_error(
                PlaybackErrorKind.PLAYBACK,
                "playback_clock_invalid",
                "Audio processed duration cannot be negative",
            )
        if observation.state is AudioDeviceRunState.ERROR:
            return self._set_error(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_fatal",
                "Audio device reported a fatal state",
            )
        if observation.discontinuity:
            return self._rebuffer_from_current("audio_clock_epoch_discontinuity")
        if self._state.playback_status is PlaybackStatus.PAUSED:
            return self._state

        processed = self._clamp_processed_duration(observation.processed_duration)
        if self._state.playback_status is PlaybackStatus.ERROR:
            return self._state
        position = self._epoch_timeline_anchor + processed
        if position > self.duration:
            position = self.duration
        self._last_processed_duration = processed
        self._window_position = position
        self._state = replace(
            self._state,
            position=position,
            audio_meter_peaks=self._meter_peaks_at(position),
            device_state=observation.state,
        )
        self._sync_segment()
        self._sync_visual()
        if self._state.playback_status is PlaybackStatus.ERROR:
            return self._state

        if self._audio_eos_ready(observation.state):
            return self._finish_eos()
        if (
            observation.state is AudioDeviceRunState.IDLE
            and self._state.requested_playing
        ):
            return self._rebuffer_from_current("audio_output_underrun")

        if self._state.requested_playing:
            self._ensure_audio_fill()
            if self._state.playback_status is PlaybackStatus.BUFFERING:
                self._maybe_start_audio()
            elif self._state.playback_status is PlaybackStatus.PLAYING:
                self._check_hard_video_lag()
        return self._state

    def _meter_peaks_at(
        self, position: Time,
    ) -> tuple[tuple[str, tuple[float, ...]], ...]:
        if self._audio_device is None:
            return ()
        frame = audio_sample_index_at_or_after(
            position, self._audio_device.output_spec.sample_rate,
        )
        self._meter_blocks = [
            block for block in self._meter_blocks
            if block.generation == self._generation
            and block.device_epoch == self._device_epoch
            and block.output_end_frame > frame
        ]
        return next((block.meter_peaks for block in self._meter_blocks
                     if block.output_start_frame <= frame
                     < block.output_end_frame), ())

    def accept_error(self, error: PlaybackError) -> AVPreviewState:
        return self._accept_error_from_source(error, "coordinator")

    def _accept_error_from_source(
        self,
        error: PlaybackError,
        phase: str,
        *,
        _caught_exception: BaseException | None = None,
    ) -> AVPreviewState:
        if not isinstance(error, PlaybackError):
            raise TypeError("error must be a PlaybackError")
        if phase not in {"coordinator", "audio_worker", "video_worker", "port"}:
            raise ValueError("playback failure phase is invalid")
        if (
            self._closing
            or self._closed
            or error.generation != self._generation
            or error.device_epoch not in (0, self._device_epoch)
            or self._state.playback_status
            in (PlaybackStatus.ENDED, PlaybackStatus.ERROR, PlaybackStatus.CLOSED)
        ):
            return self._state
        request_identity = self._playback_request_identity(phase)
        if _caught_exception is not None:
            return self._enter_error(
                PlaybackError(
                    generation=self._generation,
                    device_epoch=self._device_epoch,
                    kind=PlaybackErrorKind.PLAYBACK,
                    code=f"preview_playback_{phase}_exception",
                    message="Preview playback failure",
                ),
                _phase=phase,
                _caught_exception=_caught_exception,
                _request_identity=request_identity,
            )
        return self._enter_error(
            error,
            _phase=phase,
            _caught_exception=_caught_exception,
            _request_identity=request_identity,
        )

    def _accept_caught_exception_from_source(
        self,
        exception: BaseException,
        phase: str,
        *,
        terminal_late: bool = False,
        request_identity: str | None = None,
    ) -> AVPreviewState:
        """Forward one owner-boundary caught exception to the existing runtime handoff."""

        if not isinstance(exception, BaseException):
            raise TypeError("exception must be a BaseException")
        if phase not in {"coordinator", "audio_worker", "video_worker", "port"}:
            raise ValueError("playback failure phase is invalid")
        if not terminal_late and (
            self._closing
            or self._closed
            or self._state.playback_status
            in (PlaybackStatus.ENDED, PlaybackStatus.ERROR, PlaybackStatus.CLOSED)
        ):
            return self._state
        if terminal_late and self._state.playback_status not in (
            PlaybackStatus.ENDED,
            PlaybackStatus.ERROR,
            PlaybackStatus.CLOSED,
        ):
            return self._state
        if request_identity is None:
            request_identity = self._playback_request_identity(phase)
        if not terminal_late:
            return self._enter_error(
                PlaybackError(
                    generation=self._generation,
                    device_epoch=self._device_epoch,
                    kind=PlaybackErrorKind.PLAYBACK,
                    code=f"preview_playback_{phase}_exception",
                    message="Preview playback failure",
                ),
                _phase=phase,
                _caught_exception=exception,
                _request_identity=request_identity,
            )
        self._notify_playback_failure(
            phase=phase,
            error=None,
            exception=exception,
            request_identity=request_identity,
            terminal_late=terminal_late,
        )
        return self._state

    def accept_worker_finished(
        self,
        event: PlaybackWorkerFinished,
    ) -> AVPreviewState:
        if not isinstance(event, PlaybackWorkerFinished):
            raise TypeError("event must be a PlaybackWorkerFinished")
        if (
            self._closing
            or self._closed
            or event.generation != self._generation
            or event.device_epoch not in (0, self._device_epoch)
        ):
            return self._state
        diagnostic = f"{event.kind.value}_worker_finished"
        self._append_diagnostic(diagnostic)
        return self._state

    def close(self) -> AVPreviewState:
        if self._closed:
            return self._state

        self._pending_playback_failure = None
        if not self._closing:
            self._closing = True
            self._close_generation = self._generation
            self._generation += 1
            self._close_step = _AVPreviewCloseStep.QUIESCE_OUTPUT

        while True:
            step = self._close_step
            if step is _AVPreviewCloseStep.QUIESCE_OUTPUT:
                self._quiesce_output_for_close()
                self._close_step = _AVPreviewCloseStep.CANCEL_AUDIO_WORKER
                continue

            if step is _AVPreviewCloseStep.CANCEL_AUDIO_WORKER:
                if (
                    self._close_generation is not None
                    and self._close_generation > 0
                    and self._audio_decoder is not None
                ):
                    self._audio_decoder.cancel(generation=self._close_generation)
                self._close_step = _AVPreviewCloseStep.CANCEL_VIDEO_WORKER
                continue

            if step is _AVPreviewCloseStep.CANCEL_VIDEO_WORKER:
                if (
                    self._close_generation is not None
                    and self._close_generation > 0
                    and self._video_decoder is not None
                ):
                    self._video_decoder.cancel(generation=self._close_generation)
                self._close_step = _AVPreviewCloseStep.CLOSE_AUDIO_DECODER
                continue

            if step is _AVPreviewCloseStep.CLOSE_AUDIO_DECODER:
                if self._audio_decoder is not None:
                    self._audio_decoder.close()
                self._close_step = _AVPreviewCloseStep.CLOSE_VIDEO_DECODER
                continue

            if step is _AVPreviewCloseStep.CLOSE_VIDEO_DECODER:
                if self._video_decoder is not None:
                    self._video_decoder.close()
                self._close_step = _AVPreviewCloseStep.CLOSE_AUDIO_DEVICE
                continue

            if step is _AVPreviewCloseStep.CLOSE_AUDIO_DEVICE:
                if self._audio_device is not None:
                    self._audio_device.close()
                self._close_step = _AVPreviewCloseStep.COMPLETE
                continue

            if step is not _AVPreviewCloseStep.COMPLETE:
                raise RuntimeError("AV preview close progress is invalid")
            return self._complete_close()

    def _quiesce_output_for_close(self) -> None:
        if self._device_epoch > 0 and self._audio_device is not None:
            previous_epoch = self._device_epoch
            self._device_epoch += 1
            try:
                self._audio_device.reset(
                    device_epoch=self._device_epoch,
                    output_start_frame=audio_sample_index_at_or_after(
                        self._state.position,
                        self._audio_device.output_spec.sample_rate,
                    ),
                )
                self._audio_device.stop(device_epoch=self._device_epoch)
            except PlaybackPortFailure:
                try:
                    self._audio_device.stop(device_epoch=previous_epoch)
                except Exception:
                    pass
            except Exception:
                try:
                    self._audio_device.stop(device_epoch=previous_epoch)
                except Exception:
                    pass

    def _complete_close(self) -> AVPreviewState:
        self._pending_audio_request = None
        self._device_supplied_frame = self._epoch_output_start
        self._meter_blocks.clear()
        self._release_video_frames("close")
        self._video_request_pending = None
        self._epoch_prepared = False
        self._state = AVPreviewState(
            generation=self._generation,
            device_epoch=self._device_epoch,
            position=self._state.position,
            video_time=self._state.video_time,
            requested_playing=False,
            playback_status=PlaybackStatus.CLOSED,
            visual_status=VisualStatus.OUTSIDE,
            clock_kind=self._state.clock_kind,
            buffered_until=None,
            submitted_until=None,
            segment=None,
            video_request=None,
            audio_request=None,
            frame=None,
            error=None,
            device_state=AudioDeviceRunState.STOPPED,
            pending_audio_work=False,
            all_output_submitted=False,
            dropped_video_frames=self._state.dropped_video_frames,
            diagnostics=self._state.diagnostics,
        )
        self._closed = True
        self._closing = False
        self._close_generation = None
        self._close_step = None
        return self._state

    def _new_generation(
        self,
        *,
        position: Time,
        requested_playing: bool,
        reset_device: bool,
        clear_error: bool = False,
        bump_generation: bool = True,
        prepare_video: bool = False,
        approximate_video: bool = False,
    ) -> AVPreviewState:
        self._window_position = position
        if not isinstance(approximate_video, bool):
            raise TypeError("approximate_video must be a bool")
        self._approximate_scrub = approximate_video
        # A generation discontinuity (seek/scrub/retry/refresh) never reuses
        # the previous window; it is recompiled from the current Program.
        self._program_projection = None
        was_error = (
            hasattr(self, "_state")
            and self._state is not None
            and self._state.playback_status is PlaybackStatus.ERROR
        )
        retained_error = self._state.error if was_error and not clear_error else None
        old_generation = self._generation
        if old_generation > 0:
            self._cancel_workers(old_generation)
        reset_failure: PlaybackPortFailure | None = None
        reset_exception: BaseException | None = None
        self._epoch_prepared = False
        if reset_device and self._audio_device is not None:
            previous_epoch = self._device_epoch
            self._device_epoch += 1
            output_start = audio_sample_index_at_or_after(
                position,
                self._audio_device.output_spec.sample_rate,
            )
            try:
                self._audio_device.reset(
                    device_epoch=self._device_epoch,
                    output_start_frame=output_start,
                )
                self._epoch_prepared = True
            except PlaybackPortFailure as error:
                reset_failure = error
                try:
                    self._audio_device.stop(device_epoch=previous_epoch)
                except PlaybackPortFailure:
                    pass
            except Exception as error:
                reset_exception = error
                try:
                    self._audio_device.stop(device_epoch=previous_epoch)
                except Exception:
                    pass
        if bump_generation:
            self._generation += 1
            # The quality evidence of the superseded generation ends here.
            self._discard_quality_pending_delivery()
        self._pending_audio_request = None
        self._device_supplied_frame = self._epoch_output_start
        self._meter_blocks.clear()
        self._release_video_frames("cancelled_generation")
        self._video_request_pending = None
        self._video_request_merged = False
        self._video_lookahead_request = ()
        self._video_cut_prewarm_request = None
        self._invalidate_visual_resolution()
        self._issued_requests.clear()
        self._visual_lag_anchor = None
        self._last_video_progress_at = None
        self._video_stall_since = None
        self._video_stall_reported = False
        self._buffer_cursor = position
        self._epoch_timeline_anchor = position
        self._last_processed_duration = Time.zero()
        if self._audio_device is not None:
            self._epoch_output_start = audio_sample_index_at_or_after(
                position,
                self._audio_device.output_spec.sample_rate,
            )
        else:
            self._epoch_output_start = 0
        self._submitted_end_frame = self._epoch_output_start
        self._monotonic_anchor = self._clock.now
        self._monotonic_position_anchor = position

        duration = self.duration
        if retained_error is not None:
            updated_error = replace(
                retained_error,
                generation=self._generation,
                device_epoch=self._device_epoch,
            )
            self._state = AVPreviewState(
                generation=self._generation,
                device_epoch=self._device_epoch,
                position=position,
                video_time=position,
                requested_playing=requested_playing,
                playback_status=PlaybackStatus.ERROR,
                visual_status=VisualStatus.ERROR,
                clock_kind=PlaybackClockKind.MONOTONIC,
                buffered_until=None,
                submitted_until=None,
                segment=None,
                video_request=None,
                audio_request=None,
                frame=None,
                error=updated_error,
                device_state=AudioDeviceRunState.STOPPED,
                pending_audio_work=False,
                all_output_submitted=False,
                preview_quality=self._quality_choice,
                preview_raster_scale=self._preview_raster_scale,
            )
            return self._state

        if position >= duration:
            self._state = AVPreviewState(
                generation=self._generation,
                device_epoch=self._device_epoch,
                position=duration,
                video_time=duration,
                requested_playing=False,
                playback_status=PlaybackStatus.ENDED,
                visual_status=VisualStatus.OUTSIDE,
                clock_kind=PlaybackClockKind.MONOTONIC,
                buffered_until=None,
                submitted_until=None,
                segment=None,
                video_request=None,
                audio_request=None,
                frame=None,
                error=None,
                device_state=AudioDeviceRunState.STOPPED,
                pending_audio_work=False,
                all_output_submitted=True,
                preview_quality=self._quality_choice,
                preview_raster_scale=self._preview_raster_scale,
            )
            return self._state

        try:
            clock_kind = (
                PlaybackClockKind.AUDIO_DEVICE
                if self._has_future_audio(position)
                else PlaybackClockKind.MONOTONIC
            )
            segment = self._resolve_audio_at(position)
            video_time, visual_status, video_request = self._resolve_visual(position)
        except CoreError as error:
            self._state = self._base_error_state(
                position=position,
                requested_playing=requested_playing,
                kind=PlaybackErrorKind.CORE,
                code=error.code.value,
                message=error.message,
            )
            self._notify_playback_failure(
                phase="coordinator",
                error=self._state.error,
                exception=None,
                request_identity=self._playback_request_identity("coordinator"),
                terminal_late=False,
            )
            return self._state

        self._state = AVPreviewState(
            generation=self._generation,
            device_epoch=self._device_epoch,
            position=position,
            video_time=video_time,
            requested_playing=requested_playing,
            playback_status=PlaybackStatus.PAUSED,
            visual_status=visual_status,
            clock_kind=clock_kind,
            buffered_until=position if self._epoch_prepared else None,
            submitted_until=position if self._epoch_prepared else None,
            segment=segment,
            video_request=video_request,
            audio_request=None,
            frame=None,
            error=None,
            device_state=AudioDeviceRunState.STOPPED,
            pending_audio_work=False,
            all_output_submitted=False,
            preview_quality=self._quality_choice,
            preview_raster_scale=self._preview_raster_scale,
        )
        if reset_exception is not None:
            return self._set_caught_error(reset_exception, "port")
        if reset_failure is not None:
            return self._set_port_error(reset_failure)
        self._issue_video_request(video_request, prepare=prepare_video)
        if not prepare_video:
            self._sync_video_lookahead()
            self._sync_video_cut_prewarm()
        if requested_playing:
            if clock_kind is PlaybackClockKind.AUDIO_DEVICE:
                return self._play_with_audio_clock()
            return self._play_with_monotonic_clock()
        return self._state

    def _play_with_audio_clock(self) -> AVPreviewState:
        if self._audio_device is None:
            return self._set_error(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_device_missing",
                "Linked audio playback requires an audio device port",
            )
        if self._audio_decoder is None:
            return self._set_error(
                PlaybackErrorKind.PLAYBACK,
                "playback_audio_decoder_missing",
                "Linked audio playback requires an audio decoder port",
            )
        if not self._epoch_prepared:
            if not self._prepare_audio_epoch():
                return self._state
        self._state = replace(
            self._state,
            requested_playing=True,
            playback_status=PlaybackStatus.BUFFERING,
        )
        self._ensure_audio_fill()
        self._maybe_start_audio()
        return self._state

    def _play_with_monotonic_clock(self) -> AVPreviewState:
        self._state = replace(
            self._state,
            requested_playing=True,
            playback_status=PlaybackStatus.BUFFERING,
        )
        self._maybe_start_monotonic()
        return self._state

    def _prepare_audio_epoch(self) -> bool:
        if self._audio_device is None:
            return False
        self._device_epoch += 1
        self._epoch_timeline_anchor = self._state.position
        self._epoch_output_start = audio_sample_index_at_or_after(
            self._state.position,
            self._audio_device.output_spec.sample_rate,
        )
        self._submitted_end_frame = self._epoch_output_start
        self._device_supplied_frame = self._epoch_output_start
        self._last_processed_duration = Time.zero()
        self._buffer_cursor = self._state.position
        try:
            self._audio_device.reset(
                device_epoch=self._device_epoch,
                output_start_frame=self._epoch_output_start,
            )
        except PlaybackPortFailure as error:
            self._set_port_error(error)
            return False
        except Exception as error:
            self._set_caught_error(error, "port")
            return False
        self._epoch_prepared = True
        self._state = replace(
            self._state,
            device_epoch=self._device_epoch,
            buffered_until=self._state.position,
            submitted_until=self._state.position,
            device_state=AudioDeviceRunState.STOPPED,
            all_output_submitted=False,
        )
        return True

    def _ensure_audio_fill(self) -> None:
        if (
            self._state.playback_status is PlaybackStatus.ERROR
            or not self._epoch_prepared
            or self._pending_audio_request is not None
            or self._audio_device is None
        ):
            return
        duration = self.duration
        if (
            self._state.playback_status is PlaybackStatus.PLAYING
            and self._buffer_cursor - self._state.position
            > self._tuning.low_watermark
        ):
            return
        target = min(self._state.position + self._tuning.high_watermark, duration)
        if self._buffer_cursor >= target:
            self._mark_all_output_if_complete()
            return

        while self._buffer_cursor < target and self._pending_audio_request is None:
            resolution = self._resolve_audio_at(self._buffer_cursor)
            if isinstance(resolution, ResolvedPreviewOutsideTimeline):
                self._buffer_cursor = duration
                break
            if not isinstance(
                resolution,
                (
                    ResolvedPreviewAudioContent,
                    ResolvedPreviewAudioMix,
                    ResolvedPreviewAudioSilence,
                ),
            ):
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_plan_invalid",
                    "Audio preview plan returned an unsupported segment",
                )
                return
            contributions = _preview_audio_contributions(resolution)
            if not contributions and not isinstance(
                resolution,
                ResolvedPreviewAudioSilence,
            ):
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_plan_invalid",
                    "Audio preview content did not produce a contribution",
                )
                return
            if contributions and isinstance(
                resolution,
                ResolvedPreviewAudioSilence,
            ):
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_plan_invalid",
                    "Audio preview silence produced a contribution",
                )
                return
            range_end = min(resolution.timeline_range.end, target)
            if range_end <= self._buffer_cursor:
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_plan_no_progress",
                    "Audio preview segment did not advance the buffer cursor",
                )
                return
            segment_range = TimeRange(
                self._buffer_cursor,
                range_end - self._buffer_cursor,
            )
            output_start = audio_sample_index_at_or_after(
                segment_range.start,
                self._audio_device.output_spec.sample_rate,
            )
            output_end = audio_sample_index_at_or_after(
                segment_range.end,
                self._audio_device.output_spec.sample_rate,
            )
            if output_start != self._submitted_end_frame:
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_discontinuity",
                    "Audio plan does not continue the absolute output grid",
                )
                return
            if output_start == output_end:
                self._buffer_cursor = range_end
                self._state = replace(
                    self._state,
                    buffered_until=self._buffer_cursor,
                    submitted_until=self._buffer_cursor,
                )
                continue

            if isinstance(resolution, ResolvedPreviewAudioSilence):
                blocks = self._make_silence_blocks(output_start, output_end)
                if not self._write_pcm_blocks(blocks):
                    return
                self._buffer_cursor = range_end
                self._state = replace(
                    self._state,
                    buffered_until=self._buffer_cursor,
                    submitted_until=self._buffer_cursor,
                )
                continue

            decode_contributions: list[AudioDecodeContribution] = []
            for content in contributions:
                if content.binding is None:
                    self._set_error(
                        PlaybackErrorKind.MEDIA,
                        "media_binding_missing",
                        "Selected audio stream has no physical binding",
                    )
                    return
                decode_contributions.append(
                    AudioDecodeContribution(
                        track_id=content.track_id,
                        level_db=content.level_db,
                        channels=content.channels,
                        fade=content.fade,
                        speed=content.speed,
                        element_id=content.element_id,
                        effects=content.effects,
                        clip_id=content.clip_id,
                        asset_id=content.asset_id,
                        stream_id=content.stream_id,
                        media_target=content.media_target,
                        source_range=TimeRange(
                            content.source_range.start
                            + Time.seconds(
                                (
                                    segment_range.start
                                    - content.timeline_range.start
                                ).to_fraction()
                                * content.speed
                            ),
                            Time.seconds(
                                segment_range.duration.to_fraction()
                                * content.speed
                            ),
                        ),
                        physical_first_presentation_time=(
                            content.physical_first_presentation_time
                        ),
                        source_sample_rate=content.source_sample_rate,
                        binding=content.binding,
                    )
                )
            self._audio_request_sequence += 1
            request = AudioDecodeRequest(
                generation=self._generation,
                device_epoch=self._device_epoch,
                request_id=self._audio_request_sequence,
                timeline_id=resolution.timeline_id,
                timeline_range=segment_range,
                output_spec=self._audio_device.output_spec,
                contributions=tuple(decode_contributions),
                limiter=resolution.limiter,
            )
            self._pending_audio_request = request
            self._state = replace(
                self._state,
                audio_request=request,
                pending_audio_work=True,
            )
            if self._audio_decoder is None:
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_audio_decoder_missing",
                    "Audio content requires an audio decoder port",
                )
                return
            try:
                self._audio_decoder.request(request)
            except PlaybackPortFailure as error:
                self._set_port_error(error)
            except Exception as error:
                self._set_caught_error(error, "port")
            return

        self._mark_all_output_if_complete()

    def _mark_all_output_if_complete(self) -> None:
        complete = (
            self._buffer_cursor >= self.duration
            and self._pending_audio_request is None
        )
        self._state = replace(
            self._state,
            all_output_submitted=complete,
            pending_audio_work=self._pending_audio_request is not None,
        )

    def _maybe_start_audio(self) -> None:
        if (
            self._state.playback_status is not PlaybackStatus.BUFFERING
            or not self._state.requested_playing
            or self._state.clock_kind is not PlaybackClockKind.AUDIO_DEVICE
            or self._audio_device is None
        ):
            return
        if (
            self._state.all_output_submitted
            and self._submitted_end_frame == self._epoch_output_start
        ):
            self._finish_eos()
            return
        if not self._visual_ready():
            return
        buffered = self._buffer_cursor - self._state.position
        if (
            buffered < self._tuning.minimum_preroll
            and not self._state.all_output_submitted
        ):
            return
        try:
            if self._state.device_state is AudioDeviceRunState.SUSPENDED:
                self._audio_device.resume(device_epoch=self._device_epoch)
            else:
                self._audio_device.start(device_epoch=self._device_epoch)
        except PlaybackPortFailure as error:
            self._set_port_error(error)
            return
        except Exception as error:
            self._set_caught_error(error, "port")
            return
        self._state = replace(
            self._state,
            playback_status=PlaybackStatus.PLAYING,
            device_state=AudioDeviceRunState.ACTIVE,
        )
        self._mark_video_run_started()

    def _maybe_start_monotonic(self) -> None:
        if (
            self._state.playback_status is not PlaybackStatus.BUFFERING
            or not self._state.requested_playing
            or not self._visual_ready()
        ):
            return
        self._monotonic_anchor = self._clock.now
        self._monotonic_position_anchor = self._state.position
        self._state = replace(self._state, playback_status=PlaybackStatus.PLAYING)
        self._mark_video_run_started()

    def _mark_video_run_started(self) -> None:
        """Start the video-progress window at the moment a run starts.

        A run that just started (play, resume, seek recovery) cannot be judged
        as stalled before the progress window has passed, so the baseline is
        the run start time. Everything after that comes from accepted pictures
        only.
        """

        self._last_video_progress_at = self._clock.now
        self._video_stall_since = None
        self._video_stall_reported = False

    def _capture_current_position(self) -> None:
        if self._state.playback_status is not PlaybackStatus.PLAYING:
            return
        if self._state.clock_kind is PlaybackClockKind.AUDIO_DEVICE:
            self._capture_audio_position()
        else:
            self._capture_monotonic_position()

    def _capture_audio_position(self) -> None:
        if self._audio_device is None or self._device_epoch <= 0:
            return
        try:
            observation = self._audio_device.observation(
                device_epoch=self._device_epoch
            )
        except PlaybackPortFailure as error:
            self._set_port_error(error)
            return
        except Exception as error:
            self._set_caught_error(error, "port")
            return
        if observation.device_epoch != self._device_epoch:
            return
        if observation.processed_duration < Time.zero():
            self._set_error(
                PlaybackErrorKind.PLAYBACK,
                "playback_clock_invalid",
                "Audio processed duration cannot be negative",
            )
            return
        if observation.state is AudioDeviceRunState.ERROR:
            self._set_error(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_fatal",
                "Audio device reported a fatal state",
            )
            return
        if observation.discontinuity:
            self._rebuffer_from_current("audio_clock_epoch_discontinuity")
            return
        processed = self._clamp_processed_duration(observation.processed_duration)
        position = min(
            self._epoch_timeline_anchor + processed,
            self.duration,
        )
        self._last_processed_duration = processed
        self._window_position = position
        self._state = replace(
            self._state,
            position=position,
            device_state=observation.state,
        )
        self._sync_segment()
        self._sync_visual()

    def _capture_monotonic_position(self) -> None:
        now = self._clock.now
        if now < self._monotonic_anchor:
            self._set_error(
                PlaybackErrorKind.PLAYBACK,
                "playback_clock_invalid",
                "Monotonic playback clock moved backwards",
            )
            return
        position = self._monotonic_position_anchor + (now - self._monotonic_anchor)
        if position >= self.duration:
            self._finish_eos()
            return
        self._window_position = position
        self._state = replace(self._state, position=position)
        self._sync_segment()
        self._sync_visual()

    def _sync_supplied_frames(self) -> None:
        """Adopt the device queue's own cursor as ``submitted``.

        With the decode worker supplying the device port, PCM reaches the
        queue before the GUI consumes the accounting signal.  Clamping the
        master clock against the older GUI cursor would misreport a clock
        discontinuity and rebuild the epoch for no reason.
        """

        device = self._audio_device
        if device is None or self._device_epoch <= 0:
            return
        reader = getattr(device, "supplied_frames", None)
        if reader is None:
            return
        try:
            supplied = reader(device_epoch=self._device_epoch)
        except PlaybackPortFailure as error:
            self._set_port_error(error)
            return
        except Exception:
            return
        if supplied is None or supplied <= self._device_supplied_frame:
            return
        self._device_supplied_frame = supplied
        rate = device.output_spec.sample_rate
        supplied_time = Time(supplied - self._epoch_output_start, rate)
        buffered = self._state.buffered_until
        self._state = replace(
            self._state,
            submitted_until=supplied_time,
            buffered_until=(
                supplied_time
                if buffered is None or buffered < supplied_time
                else buffered
            ),
        )

    def _clamp_processed_duration(self, raw: Time) -> Time:
        if self._audio_device is None:
            return Time.zero()
        self._sync_supplied_frames()
        submitted = Time(
            max(self._submitted_end_frame, self._device_supplied_frame)
            - self._epoch_output_start,
            self._audio_device.output_spec.sample_rate,
        )
        value = raw
        if value < self._last_processed_duration:
            value = self._last_processed_duration
            self._append_diagnostic("audio_clock_regression_clamped")
        if value > submitted:
            value = submitted
            self._append_diagnostic("audio_clock_ahead_clamped")
        return value

    def _audio_eos_ready(self, state: AudioDeviceRunState) -> bool:
        if self._audio_device is None:
            return False
        submitted = Time(
            max(self._submitted_end_frame, self._device_supplied_frame)
            - self._epoch_output_start,
            self._audio_device.output_spec.sample_rate,
        )
        return (
            self._state.all_output_submitted
            and self._pending_audio_request is None
            and not self._state.pending_audio_work
            and self._last_processed_duration >= submitted
            and state is AudioDeviceRunState.IDLE
        )

    def _finish_eos(self) -> AVPreviewState:
        if self._audio_device is not None and self._device_epoch > 0:
            try:
                self._audio_device.stop(device_epoch=self._device_epoch)
            except PlaybackPortFailure as error:
                return self._set_port_error(error)
            except Exception as error:
                return self._set_caught_error(error, "port")
        self._cancel_workers(self._generation)
        duration = self.duration
        self._window_position = duration
        self._pending_audio_request = None
        self._release_video_frames("end_of_stream")
        self._state = replace(
            self._state,
            position=duration,
            video_time=duration,
            requested_playing=False,
            playback_status=PlaybackStatus.ENDED,
            visual_status=VisualStatus.OUTSIDE,
            buffered_until=duration,
            submitted_until=duration,
            segment=None,
            video_request=None,
            audio_request=None,
            frame=None,
            error=None,
            device_state=AudioDeviceRunState.STOPPED,
            pending_audio_work=False,
            all_output_submitted=True,
        )
        return self._state

    def _rebuffer_from_current(self, diagnostic: str) -> AVPreviewState:
        if self._audio_device is None:
            return self._set_error(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_device_missing",
                "Cannot rebuild an audio epoch without an audio device",
            )
        if self._audio_decoder is not None:
            self._audio_decoder.cancel(generation=self._generation)
        self._pending_audio_request = None
        self._device_supplied_frame = audio_sample_index_at_or_after(
            self._state.position,
            self._audio_device.output_spec.sample_rate,
        )
        previous_epoch = self._device_epoch
        self._device_epoch += 1
        self._epoch_timeline_anchor = self._state.position
        self._epoch_output_start = audio_sample_index_at_or_after(
            self._state.position,
            self._audio_device.output_spec.sample_rate,
        )
        self._submitted_end_frame = self._epoch_output_start
        self._last_processed_duration = Time.zero()
        self._buffer_cursor = self._state.position
        try:
            self._audio_device.reset(
                device_epoch=self._device_epoch,
                output_start_frame=self._epoch_output_start,
            )
        except PlaybackPortFailure as error:
            try:
                self._audio_device.stop(device_epoch=previous_epoch)
            except PlaybackPortFailure:
                pass
            return self._set_port_error(error)
        except Exception as error:
            return self._set_caught_error(error, "port")
        self._epoch_prepared = True
        self._visual_lag_anchor = None
        self._video_stall_since = None
        self._video_stall_reported = False
        self._state = replace(
            self._state,
            device_epoch=self._device_epoch,
            playback_status=(
                PlaybackStatus.BUFFERING
                if self._state.requested_playing
                else PlaybackStatus.PAUSED
            ),
            buffered_until=self._state.position,
            submitted_until=self._state.position,
            audio_request=None,
            device_state=AudioDeviceRunState.STOPPED,
            pending_audio_work=False,
            all_output_submitted=False,
            diagnostics=self._state.diagnostics + (diagnostic,),
        )
        if not self._state.requested_playing:
            return self._state
        if self._state.visual_status is VisualStatus.LOADING:
            self._request_frozen_video_if_idle()
            if self._state.playback_status is PlaybackStatus.ERROR:
                return self._state
        self._ensure_audio_fill()
        self._maybe_start_audio()
        return self._state

    def _sync_segment(self) -> None:
        if self._state.position >= self.duration:
            self._state = replace(self._state, segment=None)
            return
        try:
            segment = self._resolve_audio_at(self._state.position)
        except CoreError as error:
            self._set_error(
                PlaybackErrorKind.CORE,
                error.code.value,
                error.message,
            )
            return
        self._state = replace(self._state, segment=segment)

    def _resolve_visual(self, position: Time):
        if position >= self.duration:
            return position, VisualStatus.OUTSIDE, None
        self._ensure_window(position)
        video_time = _floor_to_edit_rate(position, self.edit_rate)
        request = self._program_projection.resolve_video_request(
            video_time,
            generation=self._generation,
            raster_scale=self._preview_raster_scale,
        )
        return (
            video_time,
            VisualStatus.GAP if request is None else VisualStatus.LOADING,
            request,
        )

    def _sync_visual(self, *, force: bool = False) -> None:
        """Resolve the accepted position into the Program demand it needs.

        ``force`` re-runs the full resolution even though the cached identity
        is unchanged.  It is used where the demand value may be identical but
        the resolution itself is the point: a raster-tier change and a
        decode-source switch (a proxy becoming ready must be re-planned under
        the new policy).  Whether a *new* demand is issued still follows the
        existing demand comparison below, exactly as before.
        """

        if self._state.playback_status in (
            PlaybackStatus.ERROR,
            PlaybackStatus.CLOSED,
        ):
            return
        position = self._state.position
        if not force and self._visual_resolution_is_current(position):
            # The same Program frame under the same projection: the accepted
            # demand, its bounded lookahead and the cut prewarm would be the
            # values already in state.  Only the checks that depend on the
            # accepted position itself still run, so a decoded frame is
            # promoted the moment the position reaches it and a real stall is
            # still detected.
            self._select_video_frame()
            self._check_hard_video_lag()
            return
        try:
            video_time, visual_status, request = self._resolve_visual(
                position
            )
        except CoreError as error:
            self._set_error(
                PlaybackErrorKind.CORE,
                error.code.value,
                error.message,
            )
            return
        self._visual_resolution_key = (
            self._generation,
            self._program_projection,
            video_time,
            self._preview_raster_scale,
        )
        previous_request = self._state.video_request
        self._state = replace(
            self._state,
            video_time=video_time,
            visual_status=visual_status,
            video_request=request,
            frame=None if request is None else self._state.frame,
        )
        # The projection above states the demand's own provisional answer; the
        # displayed frame must be re-derived even when the demand identity is
        # unchanged, otherwise an accepted picture would stay LOADING.
        self._video_selection_key = None
        if request is None:
            self._video_lookahead_request = ()
            self._clear_video_cut_prewarm()
            self._visual_lag_anchor = None
            self._video_stall_since = None
            return
        if (
            previous_request is None
            or previous_request.timeline_time != request.timeline_time
            or previous_request.raster_scale != request.raster_scale
            or not _same_layer_stack(previous_request, request)
        ):
            self._issue_video_request(request)
        self._sync_video_lookahead()
        self._sync_video_cut_prewarm()
        self._select_video_frame()
        self._check_hard_video_lag()

    def _visual_resolution_is_current(self, position: Time) -> bool:
        """Report whether this position resolves to the accepted demand.

        The key is the complete identity of the answer: generation, the exact
        compiled projection object (a recompiled window is a different
        object), the Program frame the position floors to, and the raster
        tier.  ``position >= duration`` is never cached because it resolves to
        ``OUTSIDE``.
        """

        key = self._visual_resolution_key
        if key is None or position >= self.duration:
            return False
        if key[0] != self._generation:
            return False
        if key[1] is not self._program_projection:
            return False
        if key[3] != self._preview_raster_scale:
            return False
        return key[2] == _floor_to_edit_rate(position, self.edit_rate)

    def _invalidate_visual_resolution(self) -> None:
        """Forget the cached resolution so the next sync re-resolves.

        Used by the generation and refresh-waiting boundaries, which rebuild
        the projection and must not inherit an answer from the previous run.
        """

        self._visual_resolution_key = None
        self._video_lookahead_key = None
        self._video_cut_prewarm_key = None
        self._video_selection_key = None

    def _issue_video_request(
        self,
        request,
        *,
        prepare: bool = False,
        resubmit: bool = False,
    ) -> None:
        """Hand one authoritative Program demand to the decoder port.

        ``prepare`` asks for the continuous-scrub prepared lane. ``resubmit``
        re-issues a demand whose Program *value* is unchanged because the
        physical decode source of that same Program instant changed (a verified
        proxy became usable, or the consumer switched its proxy policy). Such a
        demand is neither the pending duplicate nor mergeable into the in-flight
        one: the port must resolve and encode it again against the current
        decode source. It is part of ``VideoDecoderPort``, so falling back to
        ``request`` here (which a port may de-duplicate by value) is not an
        option.
        """

        if request is None or self._video_decoder is None:
            return
        if not request.has_video_layers:
            # A Program canvas frame decodes nothing: the shared compositor
            # supplies the canonical black canvas and the shared caption stage
            # paints the cue. No decoder request, lookahead or prewarm may be
            # issued for it.
            self._video_request_pending = None
            self._video_request_merged = False
            return
        if not resubmit and self._video_request_pending == request:
            return
        pending = self._video_request_pending
        if not resubmit and self._can_reuse_inflight_video_request(
            pending, request
        ):
            # Let the current composite finish within the hard sync budget
            # while playback advances. Larger gaps and changed layer stacks
            # still take the latest-wins path below.
            self._video_request_merged = (
                request.timeline_time > pending.timeline_time
            )
            return
        if (
            pending is not None
            and pending.timeline_time < request.timeline_time
        ):
            # The superseded demand will never produce a picture: the newest
            # Program instant won. This is the decimation counter, not a drop
            # of a decoded frame.
            self._state = replace(
                self._state,
                skipped_video_demands=self._state.skipped_video_demands + 1,
            )
        # A decoder may immediately deliver an exact, already prepared frame.
        # Register before calling the port so acceptance can clear this request
        # without an outer assignment restoring a phantom in-flight task.
        self._video_request_pending = request
        self._video_request_merged = False
        self._record_issued_request(request)
        try:
            if prepare and hasattr(self._video_decoder, "request_prepared"):
                self._video_decoder.request_prepared(request)
            elif resubmit:
                self._video_decoder.request_refreshed(request)
            else:
                self._video_decoder.request(request)
        except PlaybackPortFailure as error:
            self._set_port_error(error)
            return
        except Exception as error:
            self._set_caught_error(error, "port")
            return

    def _record_issued_request(self, request) -> None:
        """Remember when one formal demand was issued (bounded, session-only).

        The timestamp is the evidence the automatic quality policy measures:
        the exact clock time between issuing a Program Preview demand and
        accepting a frame of that same demand.
        """

        self._issued_requests.append(
            (request.timeline_time, request.raster_scale, self._clock.now)
        )

    def _issued_at_for(self, frame: AVPreviewFrame) -> Time | None:
        """Return the issue time of the demand this frame answers, if tracked."""

        for timeline_time, scale, issued_at in reversed(self._issued_requests):
            if (
                timeline_time == frame.presentation_time
                and scale == frame.raster_scale
            ):
                return issued_at
        return None

    def _can_reuse_inflight_video_request(self, pending, request) -> bool:
        """Return whether continuous playback may merge the next video tick."""

        if (
            self._state.playback_status is not PlaybackStatus.PLAYING
            or pending is None
            or pending.generation != request.generation
            or pending.timeline_id != request.timeline_id
            or pending.canvas != request.canvas
            or pending.raster_scale != request.raster_scale
            or not _same_layer_stack(pending, request)
            or pending.top_layer.source_frame is None
            or request.top_layer.source_frame is None
        ):
            return False
        # Bound continuous-playback backpressure by the hard sync budget,
        # using Program time across the complete stack. Source frame numbers
        # from just the top layer cannot describe mixed-rate compositions.
        delta = request.timeline_time - pending.timeline_time
        return Time.zero() <= delta <= self._hard_sync_threshold

    def _sync_video_lookahead(self) -> None:
        """Issue at most one canonical same-source future video demand.

        The window is a list of Program demands, not decoder guesses. It is
        issued only while playing and only for the next edit frames that still
        belong to the same physical source as the current demand; a hard cut, a
        gap and EOS end the window. The count and the time span bound it here,
        and the decoder bounds the bytes and tasks it actually holds.
        """

        request = self._state.video_request
        if request is None or not self._state.requested_playing:
            self._video_lookahead_request = ()
            self._video_lookahead_key = None
            return
        key = (request, self._generation, self._program_projection)
        if key == self._video_lookahead_key:
            # The window, the demand and the tuning are unchanged, so the
            # bounded future demands are unchanged too: resolving them again
            # would only reproduce the value already issued to the decoder.
            return
        lookahead = self._program_projection.resolve_video_lookaheads(
            request,
            generation=self._generation,
            max_frames=self._tuning.video_lookahead_frames,
            max_span=self._tuning.video_lookahead_span,
        )
        if lookahead == self._video_lookahead_request:
            self._video_lookahead_key = key
            return
        self._video_lookahead_request = lookahead
        if self._video_decoder is None:
            self._video_lookahead_key = key
            return
        try:
            self._video_decoder.prefetch(lookahead)
        except PlaybackPortFailure as error:
            self._set_port_error(error)
        except Exception as error:
            self._set_caught_error(error, "port")
            return
        self._video_lookahead_key = key

    def _clear_video_cut_prewarm(self) -> None:
        """Drop the current cross-source cut prewarm without a generation bump."""

        if self._video_cut_prewarm_request is None:
            self._video_cut_prewarm_key = None
            return
        self._video_cut_prewarm_request = None
        self._video_cut_prewarm_key = None
        if self._video_decoder is None:
            return
        try:
            self._video_decoder.prewarm(None)
        except PlaybackPortFailure as error:
            self._set_port_error(error)
        except Exception as error:
            self._set_caught_error(error, "port")

    def _sync_video_cut_prewarm(self) -> None:
        """Issue at most one canonical cross-source cut prewarm demand.

        The target is the exact cut-point sample of the next video contribution
        the bounded window explicitly contains.  There is no guess: a gap, EOS,
        a missing binding/revision or a window that does not yet reach the next
        contribution clears the prewarm.  It is a bounded best-effort future
        decode; it can never become the displayed frame without a matching
        authoritative demand.
        """

        request = self._state.video_request
        if request is None or not self._state.requested_playing:
            self._clear_video_cut_prewarm()
            return
        key = (request, self._generation, self._program_projection)
        if key == self._video_cut_prewarm_key:
            return
        try:
            prewarm = self._program_projection.resolve_video_cut_prewarm(
                request,
                generation=self._generation,
            )
        except CoreError as error:
            self._video_cut_prewarm_request = None
            self._video_cut_prewarm_key = None
            self._set_error(
                PlaybackErrorKind.CORE,
                error.code.value,
                error.message,
            )
            return
        if prewarm == self._video_cut_prewarm_request:
            self._video_cut_prewarm_key = key
            return
        self._video_cut_prewarm_request = prewarm
        if self._video_decoder is None:
            self._video_cut_prewarm_key = key
            return
        try:
            self._video_decoder.prewarm(prewarm)
        except PlaybackPortFailure as error:
            self._set_port_error(error)
        except Exception as error:
            self._set_caught_error(error, "port")
            return
        self._video_cut_prewarm_key = key

    def _select_video_frame(self) -> None:
        request = self._state.video_request
        if request is None:
            return
        video_time = _floor_to_edit_rate(self._state.position, self.edit_rate)
        key = (request, video_time, self._video_arrival_serial)
        if key == self._video_selection_key:
            # Same demand, same Program frame and no delivery since the last
            # selection: the displayed frame and the late/dropped accounting
            # would be reproduced value for value.
            return
        self._video_selection_key = key
        eligible = [
            frame
            for frame in self._video_frames
            if frame.generation == self._generation
            and frame.clip_id == request.clip_id
            and frame.presentation_time <= self._state.position
            # A temporary scrub picture only answers a scrub demand: an exact
            # demand is never satisfied by a nearby decoded frame.
            and (frame.exact or request.approximate_scrub)
        ]
        if not eligible:
            self._state = replace(
                self._state,
                visual_status=VisualStatus.LOADING,
                frame=None,
            )
            if self._visual_lag_anchor is None:
                self._visual_lag_anchor = request.timeline_time
            return
        # At one Program time the frame of the current raster tier wins: an old
        # tier's late delivery may still be the picture that keeps the monitor
        # from flashing black, but it can never replace the accepted clear frame
        # of the same time. The tier never changes which Program time is shown.
        # Among deliveries of that same time and tier the newest one wins, so a
        # demand re-submitted under another physical decode source really
        # replaces the older copy of the same Program frame instead of leaving
        # the superseded source's picture on screen forever.
        current_scale = request.raster_scale
        ordered = list(eligible)
        selected = max(
            range(len(ordered)),
            key=lambda position: (
                ordered[position].presentation_time.to_fraction(),
                ordered[position].raster_scale == current_scale,
                # At one Program time and tier the exact frame always wins.
                ordered[position].exact,
                position,
            ),
        )
        frame = ordered[selected]
        # Frames strictly older than the selected one can never be selected
        # again, so only the current frame and its bounded lookahead remain.
        frame_time = frame.presentation_time.to_fraction()
        dropped_by_trim: list[AVPreviewFrame] = []
        if preview_frame_ledger().enabled:
            dropped_by_trim = [
                value
                for value in self._video_frames
                if value.presentation_time.to_fraction() < frame_time
            ]
        self._video_frames = [
            value
            for value in self._video_frames
            if value.presentation_time.to_fraction() >= frame_time
        ]
        if dropped_by_trim:
            ledger = preview_frame_ledger()
            ledger.record_frame(
                event=PreviewFrameEvent.RELEASED,
                reason="buffer_trim",
                retained_frames=len(dropped_by_trim),
                retained_bytes=ledger.retained_bytes(
                    tuple(
                        _frame_ledger_identity(value)
                        for value in dropped_by_trim
                    )
                ),
            )
        # The frame already being displayed is the stable frame.  Its age
        # crossing the soft tolerance while the successor demand is still in
        # flight is not a late delivery: retaining it is the Product's
        # "stable frame that does not impersonate new content"
        # (PM-REQ-064).  Only a frame that is not yet on screen can be rejected
        # as late, and only once it is outside the hard sync budget: a picture
        # that is merely behind keeps its real Program time, keeps the sound
        # running and lets the next demand catch up instead of blanking the
        # monitor and rebuilding the audio clock (PM-REQ-064A).
        retained = self._state.frame is not None and frame == self._state.frame
        lag = self._state.position - frame.presentation_time
        if lag > self._hard_sync_threshold and not retained:
            self._video_frames.remove(frame)
            ledger = preview_frame_ledger()
            ledger.record_frame(
                event=PreviewFrameEvent.DROPPED,
                identity=_frame_ledger_identity(frame),
                reason="beyond_hard_sync",
                retained_frames=len(self._video_frames),
                retained_bytes=self._retained_video_bytes(),
            )
            self._state = replace(
                self._state,
                visual_status=VisualStatus.LOADING,
                frame=None,
                dropped_video_frames=self._state.dropped_video_frames + 1,
            )
            if self._visual_lag_anchor is None:
                self._visual_lag_anchor = frame.presentation_time
            return
        behind = lag > self._soft_sync_tolerance
        self._state = replace(
            self._state,
            visual_status=VisualStatus.FRAME,
            frame=frame,
            late_video_frames=(
                self._state.late_video_frames if retained or not behind
                else self._state.late_video_frames + 1
            ),
        )
        self._visual_lag_anchor = frame.presentation_time
        if not retained:
            # A fresh accepted frame is the only evidence of video progress:
            # a retained stable frame keeps the old timestamp, so a genuinely
            # stalled stream still reaches the explicit boundary.
            self._last_video_progress_at = self._clock.now
            self._video_stall_since = None
            self._video_stall_reported = False

    def _check_hard_video_lag(self) -> None:
        """Separate a display-rate deficit from a real loss of video progress.

        Being behind the master clock is not by itself a failure: when the
        decoder keeps producing accepted pictures, the picture cadence drops
        below the edit rate while time and sound advance normally, and the
        coordinator must not freeze the run or rebuild the audio epoch for
        that. Only a stream that stopped producing pictures for longer than
        the progress window, and then stays silent for the recovery window,
        reaches the explicit waiting boundary handled by
        ``_enter_hard_video_wait``.
        """

        if (
            self._state.playback_status is not PlaybackStatus.PLAYING
            or not self._state.requested_playing
            or self._state.visual_status is VisualStatus.GAP
            or self._state.video_request is None
        ):
            self._video_stall_since = None
            self._video_stall_reported = False
            return
        now = self._clock.now
        progress_at = self._last_video_progress_at
        silent_for = Time.zero() if progress_at is None else now - progress_at
        if silent_for <= self._tuning.video_progress_window:
            # The pipeline produced an accepted picture inside the progress
            # window. Whatever the current lag is, this is a transient deficit
            # that the next demand catches up with; the audio epoch and the
            # master clock are never rebuilt for it.
            self._video_stall_since = None
            self._video_stall_reported = False
            return
        if self._video_stall_since is None:
            # No accepted picture for longer than the progress window: the
            # stream stopped making progress. Say so once, drop the stale
            # picture and keep time and sound running.
            self._video_stall_since = now
            self._report_video_stall_hint()
            return
        if now - self._video_stall_since < self._tuning.video_stall_recovery:
            return
        # The deficit outlived the recovery window. This is the bounded,
        # explicit boundary: audio-master runs rebuild their device epoch
        # through the existing path, silent runs freeze the explainable
        # position.
        self._enter_hard_video_wait()

    def _report_video_stall_hint(self) -> None:
        """Publish the bounded "no video progress" state without freezing.

        The stale picture is dropped so it is never presented as current
        content, the clock and the audio epoch keep running, and the newest
        demand stays in flight. This is the explicit boundary for a stream that
        stopped producing pictures; the heavier recovery only follows if the
        deficit persists past the recovery window.
        """

        if self._video_stall_reported:
            return
        self._video_stall_reported = True
        self._release_video_frames("stall")
        self._video_selection_key = None
        self._visual_lag_anchor = None
        self._state = replace(
            self._state,
            visual_status=VisualStatus.LOADING,
            frame=None,
            diagnostics=self._state.diagnostics + ("video_stall",),
        )
        self._request_frozen_video_if_idle()

    def _enter_hard_video_wait(self) -> AVPreviewState:
        """Freeze a sustained video stall into an explicit waiting state.

        Audio-master playback rebuilds its device epoch through the existing
        audio rebuffer path, which is the AV Preview §9 hard condition for a
        run whose master clock is the audio device.  A silent/video-only run
        owns a monotonic clock instead: there is no device epoch to rebuild, so
        it freezes the last explainable confirmation position, enters
        BUFFERING and drops the stale frame.  The old pixels are never labelled
        as currently played content (``PM-REQ-018``/``PM-REQ-064``).  This path
        must not reset the audio device, fabricate silence, or start a second
        clock; a new authoritative frame resumes the same monotonic run from
        the frozen position.
        """

        if self._state.clock_kind is PlaybackClockKind.AUDIO_DEVICE:
            self._video_stall_since = None
            self._video_stall_reported = False
            return self._rebuffer_from_current("hard_video_rebuffer")
        self._release_video_frames("hard_wait")
        self._video_selection_key = None
        self._visual_lag_anchor = None
        self._video_stall_since = None
        self._video_stall_reported = False
        self._state = replace(
            self._state,
            playback_status=(
                PlaybackStatus.BUFFERING
                if self._state.requested_playing
                else PlaybackStatus.PAUSED
            ),
            visual_status=VisualStatus.LOADING,
            frame=None,
            diagnostics=self._state.diagnostics + ("hard_video_rebuffer",),
        )
        self._request_frozen_video_if_idle()
        return self._state

    def _request_frozen_video_if_idle(self) -> None:
        if (
            self._state.requested_playing
            and self._video_request_pending is None
            and self._state.video_request is not None
        ):
            self._issue_video_request(self._state.video_request)

    @property
    def _soft_sync_tolerance(self) -> Time:
        return max(self.edit_rate.frame_duration, self._tuning.soft_sync_floor)

    @property
    def _hard_sync_threshold(self) -> Time:
        frame = self.edit_rate.frame_duration
        return max(frame + frame + frame, self._tuning.hard_sync_floor)

    def _visual_ready(self) -> bool:
        return self._state.visual_status in (VisualStatus.FRAME, VisualStatus.GAP)

    def _resolve_audio_at(self, position: Time):
        self._ensure_window(position)
        return self._program_projection.resolve_audio_at(position)

    def _has_future_audio(self, position: Time) -> bool:
        self._ensure_window(position)
        return self._program_projection.has_future_audio(position)

    def _make_silence_blocks(
        self,
        output_start: int,
        output_end: int,
    ) -> tuple[PCMBlock, ...]:
        if self._audio_device is None:
            return ()
        rate = self._audio_device.output_spec.sample_rate
        block_frames = max(
            1,
            audio_sample_index_at_or_after(self._tuning.pcm_block_target, rate),
        )
        bytes_per_frame = _bytes_per_output_frame(self._audio_device.output_spec)
        blocks = []
        start = output_start
        while start < output_end:
            end = min(start + block_frames, output_end)
            blocks.append(
                PCMBlock(
                    generation=self._generation,
                    device_epoch=self._device_epoch,
                    output_start_frame=start,
                    output_end_frame=end,
                    payload=bytes((end - start) * bytes_per_frame),
                )
            )
            start = end
        return tuple(blocks)

    def _write_pcm_blocks(self, blocks: tuple[PCMBlock, ...]) -> bool:
        if self._audio_device is None:
            self._set_error(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_device_missing",
                "PCM cannot be submitted without an audio device",
            )
            return False
        expected = self._submitted_end_frame
        cap_end = audio_sample_index_at_or_after(
            min(
                self._state.position + self._tuning.hard_queue_cap,
                self.duration,
            ),
            self._audio_device.output_spec.sample_rate,
        )
        bytes_per_frame = _bytes_per_output_frame(self._audio_device.output_spec)
        for block in blocks:
            if (
                block.generation != self._generation
                or block.device_epoch != self._device_epoch
            ):
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_identity_mismatch",
                    "PCM block identity does not match its current result",
                )
                return False
            if block.output_start_frame != expected or block.output_end_frame > cap_end:
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_discontinuity",
                    "PCM block is discontinuous or exceeds the bounded queue cap",
                )
                return False
            if len(block.payload) != block.output_frame_count * bytes_per_frame:
                self._set_error(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_payload_invalid",
                    "PCM payload length does not match its output frame range",
                )
                return False
            expected = block.output_end_frame

        if getattr(self._audio_device, "accepts_worker_pcm", False):
            # The decode worker already appended this window from its own
            # thread; this path is accounting only.  Re-writing here would be
            # an idempotent no-op at best and a second producer at worst, so
            # the coordinator never touches the device queue.
            self._submitted_end_frame = expected
            return True
        for block in blocks:
            try:
                self._audio_device.write(block)
            except PlaybackPortFailure as error:
                self._set_port_error(error)
                return False
            except Exception as error:
                self._set_caught_error(error, "port")
                return False
        self._submitted_end_frame = expected
        return True

    def _invalid_seek(self, at: Time) -> AVPreviewState:
        self._capture_current_position()
        current = self._state.position
        state = self._new_generation(
            position=current,
            requested_playing=self._state.requested_playing,
            reset_device=self._device_epoch > 0,
        )
        if state.playback_status is PlaybackStatus.ERROR:
            return state
        return self._set_error(
            PlaybackErrorKind.CORE,
            ErrorCode.INVALID_TIME.value,
            f"Preview seek time must be non-negative: {at!r}",
        )

    def _set_port_error(self, error: PlaybackPortFailure) -> AVPreviewState:
        if (error.kind, error.code) not in _PORT_PLAYBACK_TYPED_CODES:
            return self._set_caught_error(error, "port")
        return self._set_error(
            error.kind,
            error.code,
            error.message,
            _phase="port",
        )

    def _set_caught_error(
        self,
        exception: BaseException,
        phase: str,
    ) -> AVPreviewState:
        if not isinstance(exception, BaseException):
            raise TypeError("exception must be a BaseException")
        if phase not in {"coordinator", "audio_worker", "video_worker", "port"}:
            raise ValueError("playback failure phase is invalid")
        if self._state.playback_status in (
            PlaybackStatus.ENDED,
            PlaybackStatus.ERROR,
            PlaybackStatus.CLOSED,
        ):
            return self._state
        request_identity = self._playback_request_identity(phase)
        return self._enter_error(
            PlaybackError(
                generation=self._generation,
                device_epoch=self._device_epoch,
                kind=PlaybackErrorKind.PLAYBACK,
                code=f"preview_playback_{phase}_exception",
                message="Preview playback failure",
            ),
            _phase=phase,
            _caught_exception=exception,
            _request_identity=request_identity,
        )

    def _set_error(
        self,
        kind: PlaybackErrorKind,
        code: str,
        message: str,
        *,
        _phase: str = "coordinator",
        _caught_exception: BaseException | None = None,
    ) -> AVPreviewState:
        if self._state.playback_status in (
            PlaybackStatus.ENDED,
            PlaybackStatus.ERROR,
            PlaybackStatus.CLOSED,
        ):
            return self._state
        request_identity = self._playback_request_identity(_phase)
        return self._enter_error(
            PlaybackError(
                generation=self._generation,
                device_epoch=self._device_epoch,
                kind=kind,
                code=code,
                message=message,
            ),
            _phase=_phase,
            _caught_exception=_caught_exception,
            _request_identity=request_identity,
        )

    def _enter_error(
        self,
        error: PlaybackError,
        *,
        _phase: str = "coordinator",
        _caught_exception: BaseException | None = None,
        _request_identity: str | None = None,
    ) -> AVPreviewState:
        if _request_identity is None:
            _request_identity = self._playback_request_identity(_phase)
        if self._audio_device is not None and self._device_epoch > 0:
            previous_epoch = self._device_epoch
            self._device_epoch += 1
            output_start = audio_sample_index_at_or_after(
                self._state.position,
                self._audio_device.output_spec.sample_rate,
            )
            try:
                self._audio_device.reset(
                    device_epoch=self._device_epoch,
                    output_start_frame=output_start,
                )
                self._audio_device.stop(device_epoch=self._device_epoch)
            except PlaybackPortFailure:
                try:
                    self._audio_device.stop(device_epoch=previous_epoch)
                except Exception:
                    pass
            except Exception:
                try:
                    self._audio_device.stop(device_epoch=previous_epoch)
                except Exception:
                    pass
            self._epoch_output_start = output_start
            self._submitted_end_frame = output_start
            self._last_processed_duration = Time.zero()
            self._buffer_cursor = self._state.position
            self._epoch_prepared = False
        self._cancel_workers(self._generation)
        self._pending_audio_request = None
        if (
            error.generation != self._generation
            or error.device_epoch != self._device_epoch
        ):
            error = replace(
                error,
                generation=self._generation,
                device_epoch=self._device_epoch,
            )
        self._state = replace(
            self._state,
            device_epoch=self._device_epoch,
            playback_status=PlaybackStatus.ERROR,
            visual_status=VisualStatus.ERROR,
            buffered_until=None,
            submitted_until=None,
            video_request=None,
            audio_request=None,
            frame=None,
            error=error,
            device_state=AudioDeviceRunState.STOPPED,
            pending_audio_work=False,
            all_output_submitted=False,
            preview_quality=self._quality_choice,
            preview_raster_scale=self._preview_raster_scale,
        )
        self._notify_playback_failure(
            phase=_phase,
            error=error,
            exception=_caught_exception,
            request_identity=_request_identity,
            terminal_late=False,
        )
        return self._state

    def _playback_request_identity(self, phase: str) -> str:
        if phase == "audio_worker":
            request = self._pending_audio_request or self._state.audio_request
            if request is not None:
                return (
                    f"audio-{request.generation}-{request.device_epoch}-"
                    f"{request.request_id}"
                )
            return f"audio-{self._generation}-{self._device_epoch}"
        if phase == "video_worker":
            return f"video-{self._generation}"
        if phase == "port":
            return f"port-{self._generation}-{self._device_epoch}"
        return f"coordinator-{self._generation}"

    def _notify_playback_failure(
        self,
        *,
        phase: str,
        error: PlaybackError | None,
        exception: BaseException | None,
        request_identity: str,
        terminal_late: bool,
    ) -> None:
        observer = self._playback_failure_observer
        if observer is None:
            self._pending_playback_failure = (
                phase,
                error,
                exception,
                request_identity,
                terminal_late,
            )
            return
        self._deliver_playback_failure(
            phase,
            error,
            exception,
            request_identity,
            terminal_late,
        )

    def _deliver_playback_failure(
        self,
        phase: str,
        error: PlaybackError | None,
        exception: BaseException | None,
        request_identity: str,
        terminal_late: bool,
    ) -> None:
        observer = self._playback_failure_observer
        if observer is None:
            return
        try:
            observer(
                phase=phase,
                error=error,
                exception=exception,
                generation=self._generation,
                device_epoch=self._device_epoch,
                request_identity=request_identity,
                terminal_late=terminal_late,
            )
        except BaseException:
            # Diagnostics is an optional side effect and cannot become a playback failure.
            return

    def _base_error_state(
        self,
        *,
        position: Time,
        requested_playing: bool,
        kind: PlaybackErrorKind,
        code: str,
        message: str,
    ) -> AVPreviewState:
        error = PlaybackError(
            generation=self._generation,
            device_epoch=self._device_epoch,
            kind=kind,
            code=code,
            message=message,
        )
        return AVPreviewState(
            generation=self._generation,
            device_epoch=self._device_epoch,
            position=position,
            video_time=_floor_to_edit_rate(
                max(Time.zero(), position),
                self.edit_rate,
            ),
            requested_playing=requested_playing,
            playback_status=PlaybackStatus.ERROR,
            visual_status=VisualStatus.ERROR,
            clock_kind=PlaybackClockKind.MONOTONIC,
            buffered_until=None,
            submitted_until=None,
            segment=None,
            video_request=None,
            audio_request=None,
            frame=None,
            error=error,
            device_state=AudioDeviceRunState.STOPPED,
            pending_audio_work=False,
            all_output_submitted=False,
            preview_quality=self._quality_choice,
            preview_raster_scale=self._preview_raster_scale,
        )

    def _cancel_workers(self, generation: int) -> None:
        if generation <= 0:
            return
        if self._audio_decoder is not None:
            self._audio_decoder.cancel(generation=generation)
        if self._video_decoder is not None:
            self._video_decoder.cancel(generation=generation)

    def _append_diagnostic(self, code: str) -> None:
        if code in self._state.diagnostics:
            return
        self._state = replace(
            self._state,
            diagnostics=self._state.diagnostics + (code,),
        )

    def _ensure_open(self) -> None:
        if self._closing or self._closed:
            raise RuntimeError("AV preview coordinator is closing or closed")


def _floor_to_edit_rate(at: Time, edit_rate: FrameRate) -> Time:
    frame_position = at.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_count = frame_position.numerator // frame_position.denominator
    return Time.frames(frame_count, edit_rate)


def _bytes_per_output_frame(output_spec) -> int:
    bytes_per_sample = {
        AudioSampleFormat.UINT8: 1,
        AudioSampleFormat.INT16: 2,
        AudioSampleFormat.INT32: 4,
        AudioSampleFormat.FLOAT32: 4,
    }[output_spec.sample_format]
    return output_spec.channel_count * bytes_per_sample


__all__ = ["AVPreviewCoordinator"]
