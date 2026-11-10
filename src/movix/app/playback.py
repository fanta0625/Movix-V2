from __future__ import annotations

from fractions import Fraction
from dataclasses import dataclass
from enum import Enum
from time import monotonic_ns
from typing import Protocol

from movix.core import (
    AudioElementEffects,
    AudioLimiter,
    ContainerStreamBinding,
    EntityId,
    LocalSemanticMediaTarget,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import AudioOutputSpec
from movix.core import AudioFadeEnvelope
from movix.program import ProgramExecutionWindowVideoSample
from movix.ui import PreviewRequest

from .preview_audio import PreviewAudioResolution
from .preview_quality import PreviewQualityChoice
from .runtime_decode_source import (
    DecodeFallbackReason,
    DecodeSourceDecision,
    DecodeSourceKind,
)


class PlaybackStatus(str, Enum):
    PAUSED = "paused"
    SEEKING = "seeking"
    BUFFERING = "buffering"
    PLAYING = "playing"
    ENDED = "ended"
    ERROR = "error"
    CLOSED = "closed"


class VisualStatus(str, Enum):
    LOADING = "loading"
    FRAME = "frame"
    GAP = "gap"
    OUTSIDE = "outside"
    ERROR = "error"


class PlaybackClockKind(str, Enum):
    AUDIO_DEVICE = "audio_device"
    MONOTONIC = "monotonic"


class PlaybackErrorKind(str, Enum):
    CORE = "core"
    MEDIA = "media"
    AUDIO_DEVICE = "audio_device"
    PLAYBACK = "playback"


class AudioDeviceRunState(str, Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    IDLE = "idle"
    STOPPED = "stopped"
    ERROR = "error"


class PlaybackWorkerKind(str, Enum):
    AUDIO = "audio"
    VIDEO = "video"


@dataclass(frozen=True, slots=True)
class AVPlaybackTuning:
    """Transient v0.10 engineering defaults, never Project data."""

    pcm_block_target: Time = Time(1, 50)
    minimum_preroll: Time = Time(1, 10)
    low_watermark: Time = Time(3, 50)
    high_watermark: Time = Time(1, 4)
    hard_queue_cap: Time = Time(1, 2)
    soft_sync_floor: Time = Time(1, 25)
    hard_sync_floor: Time = Time(1, 10)
    hard_sync_hold: Time = Time(1, 10)
    # How long the video stream may keep producing accepted pictures while it
    # is behind the master clock before that deficit counts as "no progress".
    # Measured 4K/30 fps playback with its audio track had frame intervals of
    # p95 105-146 ms and p99 128-183 ms, and a cold first frame of 216-224 ms,
    # so a quarter second of silence from the pipeline is jitter, not a stall.
    video_progress_window: Time = Time(1, 4)
    # How long a stream that stopped making progress keeps the clock running
    # before the coordinator takes the heavier recovery boundary. Four progress
    # windows cover a cold long-GOP seek (measured p50 225-243 ms, worst about
    # 600 ms) with margin instead of rebuilding the audio clock on jitter.
    video_stall_recovery: Time = Time(1, 1)
    # Bounded future-frame window of same-source lookahead demands. Eight
    # frames is a quarter second at thirty and about a third of the measured
    # frame interval tail (p99 128-183 ms) of one 4K proxy frame; the span and
    # the native byte/task caps, not this count, are what keep a slow source
    # from queueing seconds of stale work.
    video_lookahead_frames: int = 6
    video_lookahead_span: Time = Time(1, 4)

    def __post_init__(self) -> None:
        values = (
            self.pcm_block_target,
            self.minimum_preroll,
            self.low_watermark,
            self.high_watermark,
            self.hard_queue_cap,
            self.soft_sync_floor,
            self.hard_sync_floor,
            self.hard_sync_hold,
            self.video_progress_window,
            self.video_stall_recovery,
        )
        if any(not isinstance(value, Time) or value <= Time.zero() for value in values):
            raise ValueError("AV playback tuning values must be positive Time values")
        if not (
            self.low_watermark
            <= self.minimum_preroll
            <= self.high_watermark
            <= self.hard_queue_cap
        ):
            raise ValueError(
                "AV playback watermarks must satisfy low <= preroll <= high <= cap"
            )
        if (
            isinstance(self.video_lookahead_frames, bool)
            or not isinstance(self.video_lookahead_frames, int)
            or not 0 <= self.video_lookahead_frames <= 8
        ):
            raise ValueError(
                "video_lookahead_frames must be an integer inside [0, 8]"
            )


@dataclass(frozen=True, slots=True)
class PlaybackError:
    generation: int
    device_epoch: int
    kind: PlaybackErrorKind
    code: str
    message: str
    details: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        _validate_counter(self.generation, field="generation")
        _validate_counter(self.device_epoch, field="device_epoch")
        if not isinstance(self.kind, PlaybackErrorKind):
            raise TypeError("PlaybackError kind must be a PlaybackErrorKind")
        if not isinstance(self.code, str) or not self.code:
            raise ValueError("PlaybackError code must be a non-empty string")
        if not isinstance(self.message, str):
            raise TypeError("PlaybackError message must be a string")
        details = tuple(tuple(pair) for pair in self.details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in details
        ):
            raise TypeError("PlaybackError details must contain string pairs")
        object.__setattr__(self, "details", tuple(sorted(details)))


class PlaybackPortFailure(Exception):
    """Structured synchronous failure raised by a playback port."""

    def __init__(
        self,
        kind: PlaybackErrorKind,
        code: str,
        message: str,
    ) -> None:
        if not isinstance(kind, PlaybackErrorKind):
            raise TypeError("kind must be a PlaybackErrorKind")
        if not isinstance(code, str) or not code:
            raise ValueError("code must be a non-empty string")
        if not isinstance(message, str):
            raise TypeError("message must be a string")
        self.kind = kind
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class AudioDecodeContribution:
    """One exact Audio Stream contribution within an app decode request."""

    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    source_range: TimeRange
    physical_first_presentation_time: Time
    source_sample_rate: int
    binding: ContainerStreamBinding
    track_id: EntityId = ""
    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    fade: AudioFadeEnvelope | None = None
    speed: Fraction = Fraction(1)
    element_id: EntityId = ""
    effects: AudioElementEffects | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source_range, TimeRange):
            raise TypeError("source_range must be a TimeRange")
        if not isinstance(self.speed, Fraction) or isinstance(self.speed, bool):
            raise TypeError("speed must be an exact Fraction")
        if self.speed <= 0:
            raise ValueError("speed must be greater than zero")
        if not isinstance(self.physical_first_presentation_time, Time):
            raise TypeError("physical_first_presentation_time must be a Time")
        if (
            isinstance(self.source_sample_rate, bool)
            or not isinstance(self.source_sample_rate, int)
            or self.source_sample_rate <= 0
        ):
            raise ValueError("source_sample_rate must be a positive integer")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.AUDIO:
            raise ValueError("binding must identify an exact AUDIO stream")
        if not isinstance(self.media_target, LocalSemanticMediaTarget):
            raise TypeError("media_target must be a LocalSemanticMediaTarget")
        if self.fade is not None and not isinstance(self.fade, AudioFadeEnvelope):
            raise TypeError("fade must be a AudioFadeEnvelope or None")


@dataclass(frozen=True, slots=True)
class AudioDecodeRequest:
    generation: int
    device_epoch: int
    request_id: int
    timeline_id: EntityId
    timeline_range: TimeRange
    output_spec: AudioOutputSpec
    contributions: tuple[AudioDecodeContribution, ...]
    limiter: AudioLimiter = AudioLimiter()

    def __post_init__(self) -> None:
        _validate_counter(self.generation, field="generation")
        _validate_counter(self.device_epoch, field="device_epoch")
        _validate_counter(self.request_id, field="request_id")
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        if not isinstance(self.output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        if not isinstance(self.limiter, AudioLimiter):
            raise TypeError("limiter must be an AudioLimiter")
        contributions = tuple(self.contributions)
        if any(
            not isinstance(value, AudioDecodeContribution)
            for value in contributions
        ):
            raise TypeError(
                "contributions must contain AudioDecodeContribution values"
            )
        if any(
            Time.seconds(
                self.timeline_range.duration.to_fraction() * value.speed
            )
            != value.source_range.duration
            for value in contributions
        ):
            raise ValueError(
                "Audio decode contribution durations must match the request "
                "range at the contribution speed"
            )
        object.__setattr__(self, "contributions", contributions)


@dataclass(frozen=True, slots=True)
class PCMBlock:
    generation: int
    device_epoch: int
    output_start_frame: int
    output_end_frame: int
    payload: bytes
    meter_peaks: tuple[tuple[str, tuple[float, ...]], ...] = ()

    def __post_init__(self) -> None:
        _validate_counter(self.generation, field="generation")
        _validate_counter(self.device_epoch, field="device_epoch")
        _validate_counter(self.output_start_frame, field="output_start_frame")
        _validate_counter(self.output_end_frame, field="output_end_frame")
        if self.output_end_frame <= self.output_start_frame:
            raise ValueError("PCMBlock output range must be non-empty")
        if not isinstance(self.payload, bytes):
            raise TypeError("PCMBlock payload must be bytes")

    @property
    def output_frame_count(self) -> int:
        return self.output_end_frame - self.output_start_frame


@dataclass(frozen=True, slots=True)
class PCMBuffered:
    generation: int
    device_epoch: int
    request_id: int
    timeline_range: TimeRange
    blocks: tuple[PCMBlock, ...]

    def __post_init__(self) -> None:
        _validate_counter(self.generation, field="generation")
        _validate_counter(self.device_epoch, field="device_epoch")
        _validate_counter(self.request_id, field="request_id")
        if not isinstance(self.timeline_range, TimeRange):
            raise TypeError("timeline_range must be a TimeRange")
        blocks = tuple(self.blocks)
        if any(not isinstance(block, PCMBlock) for block in blocks):
            raise TypeError("PCMBuffered blocks must contain PCMBlock values")
        object.__setattr__(self, "blocks", blocks)


@dataclass(frozen=True, slots=True)
class AudioDeviceObservation:
    device_epoch: int
    processed_duration: Time
    state: AudioDeviceRunState
    discontinuity: bool = False

    def __post_init__(self) -> None:
        _validate_counter(self.device_epoch, field="device_epoch")
        if not isinstance(self.processed_duration, Time):
            raise TypeError("processed_duration must be a Time")
        if not isinstance(self.state, AudioDeviceRunState):
            raise TypeError("state must be an AudioDeviceRunState")
        if not isinstance(self.discontinuity, bool):
            raise TypeError("discontinuity must be a bool")


@dataclass(frozen=True, slots=True)
class PreviewDecodeSource:
    """Which physical file one resolved layer of an accepted demand decoded.

    Runtime diagnostic provenance only: it never enters the Project and never
    changes pixels. The proxy policy uses it to attribute a measured delivery to
    the original media instead of guessing, and to refuse to treat a proxy
    delivery as evidence for creating another proxy.

    ``decision`` and ``fallback_reason`` are the resolver's typed answer for
    *this* demand, so a delivery can be attributed ("decoded from the original
    because the proxy was still generating") without re-resolving it or writing
    a per-frame log. ``decode_source_identity`` is the physical binding that
    answered (original asset revision or proxy binding plus proxy revision).
    """

    asset_id: str
    kind: DecodeSourceKind
    media_revision: str
    decision: DecodeSourceDecision | None = None
    fallback_reason: DecodeFallbackReason | None = None
    decode_source_identity: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.kind, DecodeSourceKind):
            raise TypeError("kind must be a DecodeSourceKind")
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        if self.decision is not None and not isinstance(
            self.decision, DecodeSourceDecision
        ):
            raise TypeError("decision must be a DecodeSourceDecision or None")
        if self.fallback_reason is not None and not isinstance(
            self.fallback_reason, DecodeFallbackReason
        ):
            raise TypeError(
                "fallback_reason must be a DecodeFallbackReason or None"
            )
        if self.kind is DecodeSourceKind.PROXY and self.fallback_reason is not None:
            raise ValueError("a proxy decode source carries no fallback reason")
        if (
            self.decision is DecodeSourceDecision.ORIGINAL_FALLBACK
            and self.fallback_reason is None
        ):
            raise ValueError("an original fallback carries a typed reason")
        if not isinstance(self.decode_source_identity, str):
            raise TypeError("decode_source_identity must be a string")


@dataclass(frozen=True, slots=True)
class AVPreviewFrame:
    generation: int
    clip_id: EntityId
    presentation_time: Time
    label: str
    # The preview raster tier this picture was composed at. It is part of the
    # delivery identity so a frame of another tier can never be accepted as the
    # answer to the current demand; it never changes the picture's Program time.
    raster_scale: Fraction = Fraction(1)
    # Physical decode provenance of the demand this frame answers (empty for a
    # composited canvas frame without a media layer). It is a runtime fact of the
    # delivery, never Project data.
    decode_sources: tuple[PreviewDecodeSource, ...] = ()
    # Whether every video layer of this composite is the exact Program sample of
    # its own demand. A continuous scrub may show a nearby decoded source frame
    # as a temporary picture: it keeps its real Program time and its real source
    # PTS, and it is never labelled exact, so the final picture after release is
    # always the exact one.
    exact: bool = True

    def __post_init__(self) -> None:
        _validate_counter(self.generation, field="generation")
        if not isinstance(self.presentation_time, Time):
            raise TypeError("presentation_time must be a Time")
        if not isinstance(self.label, str):
            raise TypeError("label must be a string")
        if not isinstance(self.exact, bool):
            raise TypeError("exact must be a bool")
        if any(
            not isinstance(item, PreviewDecodeSource)
            for item in self.decode_sources
        ):
            raise TypeError(
                "decode_sources must be PreviewDecodeSource values"
            )
        if not isinstance(self.raster_scale, Fraction) or isinstance(
            self.raster_scale, bool
        ):
            raise TypeError("raster_scale must be an exact Fraction")
        if not Fraction(0) < self.raster_scale <= Fraction(1):
            raise ValueError("raster_scale must stay inside (0, 1]")


@dataclass(frozen=True, slots=True)
class PlaybackWorkerFinished:
    generation: int
    device_epoch: int
    kind: PlaybackWorkerKind

    def __post_init__(self) -> None:
        _validate_counter(self.generation, field="generation")
        _validate_counter(self.device_epoch, field="device_epoch")
        if not isinstance(self.kind, PlaybackWorkerKind):
            raise TypeError("kind must be a PlaybackWorkerKind")


@dataclass(frozen=True, slots=True)
class AVPreviewState:
    generation: int
    device_epoch: int
    position: Time
    video_time: Time
    requested_playing: bool
    playback_status: PlaybackStatus
    visual_status: VisualStatus
    clock_kind: PlaybackClockKind
    buffered_until: Time | None
    submitted_until: Time | None
    segment: PreviewAudioResolution | None
    video_request: PreviewRequest | None
    audio_request: AudioDecodeRequest | None
    frame: AVPreviewFrame | None
    error: PlaybackError | None
    device_state: AudioDeviceRunState
    pending_audio_work: bool
    all_output_submitted: bool
    dropped_video_frames: int = 0
    # Pictures whose real Program time is inside the hard sync budget but
    # older than the soft tolerance: they are still shown so time and sound
    # keep running, and they are never called the exact frame of the current
    # instant.
    late_video_frames: int = 0
    # Program video demands superseded before they produced a picture. This is
    # the decimation counter: a demand that a newer one replaced was skipped,
    # not decoded and thrown away.
    skipped_video_demands: int = 0
    diagnostics: tuple[str, ...] = ()
    audio_meter_peaks: tuple[tuple[str, tuple[float, ...]], ...] = ()
    # The session-only preview raster quality of this Preview: the user's
    # choice and the tier it currently resolves to. It is never Project data.
    preview_quality: PreviewQualityChoice = PreviewQualityChoice.AUTO
    preview_raster_scale: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        _validate_counter(self.generation, field="generation")
        _validate_counter(self.device_epoch, field="device_epoch")
        _validate_counter(self.dropped_video_frames, field="dropped_video_frames")
        _validate_counter(self.late_video_frames, field="late_video_frames")
        _validate_counter(
            self.skipped_video_demands, field="skipped_video_demands"
        )
        if not isinstance(self.position, Time) or not isinstance(self.video_time, Time):
            raise TypeError("AV preview positions must be Time values")
        if not isinstance(self.requested_playing, bool):
            raise TypeError("requested_playing must be a bool")
        if not isinstance(self.playback_status, PlaybackStatus):
            raise TypeError("playback_status must be a PlaybackStatus")
        if not isinstance(self.visual_status, VisualStatus):
            raise TypeError("visual_status must be a VisualStatus")
        if not isinstance(self.clock_kind, PlaybackClockKind):
            raise TypeError("clock_kind must be a PlaybackClockKind")
        if not isinstance(self.device_state, AudioDeviceRunState):
            raise TypeError("device_state must be an AudioDeviceRunState")
        if not isinstance(self.pending_audio_work, bool):
            raise TypeError("pending_audio_work must be a bool")
        if not isinstance(self.all_output_submitted, bool):
            raise TypeError("all_output_submitted must be a bool")
        diagnostics = tuple(self.diagnostics)
        if any(not isinstance(value, str) for value in diagnostics):
            raise TypeError("diagnostics must contain strings")
        object.__setattr__(self, "diagnostics", diagnostics)
        if not isinstance(self.preview_quality, PreviewQualityChoice):
            raise TypeError("preview_quality must be a PreviewQualityChoice")
        if not isinstance(self.preview_raster_scale, Fraction) or isinstance(
            self.preview_raster_scale, bool
        ):
            raise TypeError("preview_raster_scale must be an exact Fraction")
        if not Fraction(0) < self.preview_raster_scale <= Fraction(1):
            raise ValueError("preview_raster_scale must stay inside (0, 1]")

    @property
    def is_playing(self) -> bool:
        return self.playback_status is PlaybackStatus.PLAYING


class PlaybackClockPort(Protocol):
    @property
    def now(self) -> Time: ...


class MonotonicPlaybackClock:
    """Process-local monotonic playback clock using exact nanosecond Time values."""

    def __init__(self) -> None:
        self._origin_ns = monotonic_ns()

    @property
    def now(self) -> Time:
        return Time(monotonic_ns() - self._origin_ns, 1_000_000_000)


class AudioDevicePort(Protocol):
    @property
    def output_spec(self) -> AudioOutputSpec: ...

    @property
    def accepts_worker_pcm(self) -> bool:
        """Whether the decode worker appends PCM itself.

        A real device port whose queue is thread-safe answers ``True``: the
        decode worker supplies it from its own thread, so the coordinator's
        accounting path must validate but not write again.  ``False`` keeps
        the coordinator as the single writer (deterministic fakes).
        """
        ...

    def supplied_frames(self, *, device_epoch: int) -> int | None:
        """Absolute frame the device queue has accepted for this epoch.

        This is the authoritative "submitted" cursor when the decode worker
        feeds the queue from its own thread: the device may already have
        consumed bytes the GUI has not accounted for yet, so clamping the
        master clock against a GUI-signal cursor would report a false clock
        discontinuity.  ``None`` means the port keeps no such cursor and the
        caller's own accounting applies.
        """
        ...

    def reset(self, *, device_epoch: int, output_start_frame: int) -> None: ...

    def write(self, block: PCMBlock) -> None: ...

    def start(self, *, device_epoch: int) -> None: ...

    def suspend(self, *, device_epoch: int) -> None: ...

    def resume(self, *, device_epoch: int) -> None: ...

    def stop(self, *, device_epoch: int) -> None: ...

    def observation(self, *, device_epoch: int) -> AudioDeviceObservation: ...

    def close(self) -> None: ...


class AudioDecoderPort(Protocol):
    def request(self, request: AudioDecodeRequest) -> None: ...

    def cancel(self, *, generation: int) -> None: ...

    def close(self) -> None: ...


class VideoDecoderPort(Protocol):
    def request(self, request: PreviewRequest) -> None: ...

    def request_refreshed(self, request: PreviewRequest) -> None:
        """Re-submit one Program demand under the current decode source.

        Called when the *physical* decode source of a value-identical demand
        changed without the demand value changing (a verified proxy became
        usable, or this consumer switched its proxy policy). An implementation
        must resolve and submit this demand again instead of treating it as a
        value-identical duplicate, and must supersede the serial it replaces so
        an outcome of the previous source can never answer it.
        """
        ...

    def prefetch(self, requests: tuple[PreviewRequest, ...]) -> None:
        """Set (or clear with an empty tuple) the bounded lookahead window.

        Every entry is a complete Program demand for a future edit frame of the
        same physical source as the current one, ordered nearest first. The
        decoder owns completion, bounds and invalidation; it never invents a
        neighbour of its own.
        """
        ...

    def prewarm(self, request: PreviewRequest | None) -> None:
        """Set (or clear with ``None``) the cross-source cut prewarm target."""
        ...

    def cancel(self, *, generation: int) -> None: ...

    def close(self) -> None: ...


def _validate_counter(value: object, *, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")


__all__ = [
    "AVPlaybackTuning",
    "AVPreviewFrame",
    "AVPreviewState",
    "AudioDecodeContribution",
    "AudioDecodeRequest",
    "AudioDecoderPort",
    "AudioDeviceObservation",
    "AudioDevicePort",
    "AudioDeviceRunState",
    "PCMBlock",
    "PCMBuffered",
    "PreviewDecodeSource",
    "MonotonicPlaybackClock",
    "PlaybackClockKind",
    "PlaybackClockPort",
    "PlaybackError",
    "PlaybackErrorKind",
    "PlaybackPortFailure",
    "PlaybackStatus",
    "PlaybackWorkerFinished",
    "PlaybackWorkerKind",
    "VideoDecoderPort",
    "VisualStatus",
]
