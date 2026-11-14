"""Timeline waveform peak sampling owner.

``movix.media`` owns the real audio decode, per-channel peak artifact and
bounded in-memory cache behind a Timeline waveform. It is Qt-free and
independent of ``app``/``ui``/``program``; the Qt layer owns per-tab
lifecycle, acceptance and the leaf projection.

Peaks are sampled on a fixed *source sample grid* anchored to the Asset
presentation-time origin. A decoded chunk keeps the exact normalized source
samples plus per-base-bucket extrema and a per-sample coverage mask, so any
legal source sample window can be answered exactly (two sample-precise edge
buckets plus full-bucket extrema) without letting a Clip boundary drag in a
sample outside its own source range. Re-aggregating for a new zoom can never
invent or lose a spike, and a chunk can be reused by several Clips or labels
without re-decoding the same file bytes.

Every channel keeps its own true minimum and maximum. Channels are never
summed or averaged, so a phase-inverted stereo pair shows its real energy
instead of cancelling to a false silence. The single-sided (linked card) and
two-sided (independent Audio Clip) presentations consume the same stored
min/max; only the drawing rule differs.

The delivery state/lifecycle vocabulary is the shared ``movix.media`` sample
vocabulary in :mod:`movix.media.sample_state`.
"""

from __future__ import annotations

from array import array
from collections import OrderedDict, deque
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from threading import Event, RLock
from typing import Any, Callable, Iterator
from uuid import uuid4

from movix.core import (
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    StreamKind,
    Time,
)

from ._frame_sampling import (
    SampleDecodeCancelled,
    _ensure_revision,
    _path_from_target,
    _signature_for_binding,
    _stat_regular_file,
)
from ._pyav import _frame_presentation_time, _load_pyav
from .errors import MediaError, _media_error
from .observation_owner import MediaObservationScope
from .playback_audio import select_bound_pyav_stream
from .sample_state import (
    MediaSampleLifecycle,
    MediaSampleState,
    state_for_media_error,
)


TIMELINE_WAVEFORM_IMPLEMENTATION_REVISION = 1

# Fixed source sample grid. One base bucket is a fixed number of source
# samples; one chunk is a fixed number of base buckets. Both are part of the
# sample identity, so a changed grid is a changed artifact rather than a
# silent reinterpretation.
WAVEFORM_BASE_BUCKET_SAMPLES = 256
WAVEFORM_CHUNK_BUCKETS = 256
WAVEFORM_CHUNK_SAMPLES = WAVEFORM_BASE_BUCKET_SAMPLES * WAVEFORM_CHUNK_BUCKETS

_DEFAULT_CACHE_ENTRIES = 1_024
_DEFAULT_CACHE_BYTES = 32 * 1024 * 1024
_DEFAULT_PENDING_WORKS = 128
_QUEUE_FULL_FAILURE_CODE = "media_waveform_queue_full"

_SUPPORTED_CHANNEL_COUNTS = (1, 2)

# Forward sample gap the peak decoder is willing to demux and discard instead
# of re-seeking. A seek in a large interleaved container must re-establish the
# demuxer position (measured two orders of magnitude slower than reading the
# same span forward), so a genuinely ascending run of chunks keeps one cursor.
# A jump larger than this (or any backwards jump) still seeks exactly.
_MAX_FORWARD_SKIP_SAMPLES = 48000 * 4

# Byte width and normalized full-scale of the sample formats the peak decoder
# understands. ``flt``/``dbl`` are already normalized to [-1, 1]; integer
# formats are divided by their two's-complement full scale.
_FORMAT_FULL_SCALE = {
    "u8": 128.0,
    "u8p": 128.0,
    "s16": 32_768.0,
    "s16p": 32_768.0,
    "s32": 2_147_483_648.0,
    "s32p": 2_147_483_648.0,
    "flt": 1.0,
    "fltp": 1.0,
    "dbl": 1.0,
    "dblp": 1.0,
}

_INTEGER_FORMAT_TYPES = {
    "u8": "B",
    "u8p": "B",
    "s16": "h",
    "s16p": "h",
    "s32": "i",
    "s32p": "i",
}
_FLOAT_FORMAT_TYPES = {"flt": "f", "fltp": "f", "dbl": "d", "dblp": "d"}


@dataclass(frozen=True, slots=True)
class AudioWaveformSource:
    """Immutable identity of one bound audio stream to sample peaks from."""

    target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding
    revision_signature: ExpectedMediaBaseline
    presentation_offset: Time


@dataclass(frozen=True, slots=True)
class TimelineWaveformChunkIdentity:
    """Cacheable base-bucket chunk without any consumer scope or generation.

    The chunk covers the absolute source sample range
    ``[first_bucket * bucket_samples, (first_bucket + bucket_count) *
    bucket_samples)`` on the Asset presentation timeline. Two Clips that read
    the same Asset/Stream/revision range share this identity, so their peaks
    are derived once; acceptance is decided separately from the request.
    """

    asset_id: str
    stream_id: str
    target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding
    media_revision: int
    revision_signature: ExpectedMediaBaseline
    presentation_offset: Time
    sample_rate: int
    first_bucket: int
    bucket_count: int
    bucket_samples: int
    implementation_revision: int

    def __post_init__(self) -> None:
        _require_identity(self.asset_id, "asset_id")
        _require_identity(self.stream_id, "stream_id")
        if not isinstance(self.target, LocalSemanticMediaTarget):
            raise TypeError("target must be a LocalSemanticMediaTarget")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.AUDIO:
            raise ValueError("waveform binding must be audio")
        _require_revision(self.media_revision, "media_revision")
        if not isinstance(self.revision_signature, ExpectedMediaBaseline):
            raise TypeError(
                "revision_signature must be an ExpectedMediaBaseline"
            )
        if not isinstance(self.presentation_offset, Time):
            raise TypeError("presentation_offset must be a Time")
        _require_positive_int(self.sample_rate, "sample_rate")
        _require_revision(self.first_bucket, "first_bucket")
        _require_positive_int(self.bucket_count, "bucket_count")
        if self.bucket_samples != WAVEFORM_BASE_BUCKET_SAMPLES:
            raise ValueError(
                "bucket_samples must match the fixed waveform base grid"
            )
        _require_positive_revision(
            self.implementation_revision,
            "implementation_revision",
        )
        signature = _signature_for_binding(
            self.revision_signature,
            self.binding,
        )
        if signature is None:
            raise ValueError(
                "fresh observation does not contain the requested binding"
            )
        if signature.presentation_offset != self.presentation_offset:
            raise ValueError(
                "requested presentation offset differs from fresh observation"
            )
        if signature.sample_rate != self.sample_rate:
            raise ValueError(
                "requested sample rate differs from fresh observation"
            )

    @property
    def source(self) -> AudioWaveformSource:
        return AudioWaveformSource(
            target=self.target,
            binding=self.binding,
            revision_signature=self.revision_signature,
            presentation_offset=self.presentation_offset,
        )

    @property
    def first_sample(self) -> int:
        return self.first_bucket * self.bucket_samples

    @property
    def sample_count(self) -> int:
        return self.bucket_count * self.bucket_samples


@dataclass(frozen=True, slots=True)
class TimelineWaveformChunkRequest:
    """One consumer-scoped request for an exact, cacheable peak chunk."""

    scope: MediaObservationScope
    generation: int
    identity: TimelineWaveformChunkIdentity

    def __post_init__(self) -> None:
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        _require_revision(self.generation, "generation")
        if not isinstance(self.identity, TimelineWaveformChunkIdentity):
            raise TypeError(
                "identity must be a TimelineWaveformChunkIdentity"
            )


@dataclass(frozen=True, slots=True)
class TimelineWaveformChunkArtifact:
    """Exact per-sample normalized peaks plus full coverage for one chunk.

    ``channel_samples[c]`` is one ``bytes`` holding ``sample_count``
    little-endian float32 normalized source samples for channel ``c``. Keeping
    the exact samples (instead of a pre-reduced bucket) is what lets
    ``envelope`` answer an arbitrary legal sample window without leaking
    samples that lie outside it: a Clip trimmed mid-bucket must never draw a
    spike that lives before its own source range.

    ``channel_bucket_min[c]``/``channel_bucket_max[c]`` hold the true extrema
    of each fixed base bucket, so a window that fully contains a bucket is
    reduced over buckets instead of every sample.

    ``coverage`` is a per-sample bit mask (1 = a real decoded sample landed on
    that source index). ``bucket_coverage`` marks base buckets whose every
    sample is present. Together they prove that the whole requested window
    exists; the last present sample must never stand in for the earlier ones,
    and an in-bucket hole, a short file head/tail or a missing PTS frame is a
    real gap rather than silence.
    """

    identity: TimelineWaveformChunkIdentity
    channel_samples: tuple[bytes, ...]
    channel_bucket_min: tuple[bytes, ...]
    channel_bucket_max: tuple[bytes, ...]
    coverage: bytes
    bucket_coverage: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.identity, TimelineWaveformChunkIdentity):
            raise TypeError(
                "identity must be a TimelineWaveformChunkIdentity"
            )
        sample_count = self.identity.sample_count
        bucket_count = self.identity.bucket_count
        for name, channels, expected in (
            ("channel_samples", self.channel_samples, sample_count * 4),
            (
                "channel_bucket_min",
                self.channel_bucket_min,
                bucket_count * 4,
            ),
            (
                "channel_bucket_max",
                self.channel_bucket_max,
                bucket_count * 4,
            ),
        ):
            if not isinstance(channels, tuple):
                raise TypeError(f"{name} must be a tuple")
            if not channels:
                raise ValueError(f"{name} must not be empty")
            for channel in channels:
                if not isinstance(channel, bytes):
                    raise TypeError(f"{name} entries must be bytes")
                if len(channel) != expected:
                    raise ValueError(
                        f"{name} entry length must match its grid"
                    )
        if len(self.channel_bucket_min) != len(self.channel_samples):
            raise ValueError("bucket min channels must match sample channels")
        if len(self.channel_bucket_max) != len(self.channel_samples):
            raise ValueError("bucket max channels must match sample channels")
        for name, mask, expected in (
            ("coverage", self.coverage, (sample_count + 7) // 8),
            (
                "bucket_coverage",
                self.bucket_coverage,
                (bucket_count + 7) // 8,
            ),
        ):
            if not isinstance(mask, bytes):
                raise TypeError(f"{name} must be bytes")
            if len(mask) != expected:
                raise ValueError(f"{name} length must match its grid")

    @property
    def channel_count(self) -> int:
        return len(self.channel_samples)

    @property
    def bucket_count(self) -> int:
        return self.identity.bucket_count

    @property
    def sample_count(self) -> int:
        return self.identity.sample_count

    @property
    def bucket_samples(self) -> int:
        return self.identity.bucket_samples

    @property
    def covered_sample_count(self) -> int:
        return sum(
            1
            for index in range(self.sample_count)
            if self._sample_present(index)
        )

    def _sample_present(self, index: int) -> bool:
        if not 0 <= index < self.sample_count:
            raise ValueError("sample index is out of bounds")
        return bool(self.coverage[index >> 3] & (1 << (index & 7)))

    def _bucket_present(self, index: int) -> bool:
        if not 0 <= index < self.bucket_count:
            raise ValueError("bucket index is out of bounds")
        return bool(
            self.bucket_coverage[index >> 3] & (1 << (index & 7))
        )

    def covers(self, sample_start: int, sample_end: int) -> bool:
        """Return whether every source sample in the window really exists.

        The window is split into at most two partial edge buckets (checked
        sample by sample) and the fully contained buckets (checked with the
        bucket coverage mask), so a hole inside a bucket, a short file head or
        tail, and a missing PTS frame are all proven rather than inferred.
        """

        self._require_sample_window(sample_start, sample_end)
        bucket = self.bucket_samples
        first_full = ((sample_start + bucket - 1) // bucket) * bucket
        last_full = (sample_end // bucket) * bucket
        head_end = min(first_full, sample_end)
        tail_start = max(last_full, sample_start, head_end)
        for index in range(sample_start, head_end):
            if not self._sample_present(index):
                return False
        first_bucket = first_full // bucket
        last_bucket = last_full // bucket
        for index in range(first_bucket, last_bucket):
            if not self._bucket_present(index):
                return False
        for index in range(tail_start, sample_end):
            if not self._sample_present(index):
                return False
        return True

    def envelope(
        self,
        sample_start: int,
        sample_end: int,
    ) -> tuple[float, float] | None:
        """Return the exact min/max over an arbitrary source sample window.

        The reduction is monotone, so aggregating a superset of samples can
        never hide a spike contained in the subset. The window is answered
        exactly: the two partial edge buckets are reduced sample by sample and
        every fully contained bucket reuses its stored extrema, so a Clip
        boundary never drags in a sample that lies outside its source range.
        Any sample missing from the window returns ``None`` instead of
        pretending to be silence.
        """

        self._require_sample_window(sample_start, sample_end)
        if not self.covers(sample_start, sample_end):
            return None
        bucket = self.bucket_samples
        first_full = ((sample_start + bucket - 1) // bucket) * bucket
        last_full = (sample_end // bucket) * bucket
        head_end = min(first_full, sample_end)
        tail_start = max(last_full, sample_start, head_end)
        first_bucket = first_full // bucket
        last_bucket = last_full // bucket
        minimum: float | None = None
        maximum: float | None = None
        for channel in range(self.channel_count):
            if head_end > sample_start:
                low, high = self._sample_extrema(
                    channel, sample_start, head_end
                )
                minimum = low if minimum is None else min(minimum, low)
                maximum = high if maximum is None else max(maximum, high)
            if last_bucket > first_bucket:
                low, high = self._bucket_extrema(
                    channel, first_bucket, last_bucket
                )
                minimum = low if minimum is None else min(minimum, low)
                maximum = high if maximum is None else max(maximum, high)
            if sample_end > tail_start:
                low, high = self._sample_extrema(
                    channel, tail_start, sample_end
                )
                minimum = low if minimum is None else min(minimum, low)
                maximum = high if maximum is None else max(maximum, high)
        if minimum is None or maximum is None:
            return None
        return minimum, maximum

    def _sample_extrema(
        self,
        channel: int,
        start: int,
        end: int,
    ) -> tuple[float, float]:
        values = array("f")
        values.frombytes(self.channel_samples[channel][start * 4 : end * 4])
        return min(values), max(values)

    def _bucket_extrema(
        self,
        channel: int,
        start: int,
        end: int,
    ) -> tuple[float, float]:
        lows = array("f")
        lows.frombytes(
            self.channel_bucket_min[channel][start * 4 : end * 4]
        )
        highs = array("f")
        highs.frombytes(
            self.channel_bucket_max[channel][start * 4 : end * 4]
        )
        return min(lows), max(highs)

    def _require_sample_window(
        self,
        sample_start: int,
        sample_end: int,
    ) -> None:
        if (
            isinstance(sample_start, bool)
            or isinstance(sample_end, bool)
            or not isinstance(sample_start, int)
            or not isinstance(sample_end, int)
        ):
            raise TypeError("sample window bounds must be integers")
        if not 0 <= sample_start < sample_end <= self.sample_count:
            raise ValueError("chunk-local sample window is out of bounds")


@dataclass(frozen=True, slots=True)
class TimelineWaveformChunkResult:
    """Result that never exposes decoder exceptions or PCM in text."""

    request: TimelineWaveformChunkRequest
    state: MediaSampleState
    artifact: TimelineWaveformChunkArtifact | None = None
    failure_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, TimelineWaveformChunkRequest):
            raise TypeError("request must be a waveform chunk request")
        if not isinstance(self.state, MediaSampleState):
            raise TypeError("state must be a MediaSampleState")
        if self.artifact is not None and (
            not isinstance(self.artifact, TimelineWaveformChunkArtifact)
            or self.artifact.identity != self.request.identity
        ):
            raise ValueError("artifact must belong to the exact chunk identity")
        if self.state is MediaSampleState.READY:
            if self.artifact is None or self.failure_code is not None:
                raise ValueError(
                    "ready result requires an artifact and no failure"
                )
        elif self.artifact is not None:
            raise ValueError("non-ready result cannot contain an artifact")
        if self.failure_code is not None:
            _require_identity(self.failure_code, "failure_code")


@dataclass(frozen=True, slots=True)
class TimelineWaveformChunkSubscription:
    """Opaque subscription identity returned by the waveform owner."""

    subscription_id: str
    request: TimelineWaveformChunkRequest

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, TimelineWaveformChunkRequest):
            raise TypeError("request must be a waveform chunk request")


@dataclass(frozen=True, slots=True)
class TimelineWaveformChunkDelivery:
    """Immutable terminal or pending delivery for one exact subscription."""

    subscription_id: str
    request: TimelineWaveformChunkRequest
    lifecycle: MediaSampleLifecycle
    result: TimelineWaveformChunkResult

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, TimelineWaveformChunkRequest):
            raise TypeError("request must be a waveform chunk request")
        if not isinstance(self.lifecycle, MediaSampleLifecycle):
            raise TypeError("lifecycle must be a MediaSampleLifecycle")
        if not isinstance(self.result, TimelineWaveformChunkResult):
            raise TypeError("result must be a waveform chunk result")
        if self.result.request != self.request:
            raise ValueError("delivery result must belong to its request")
        if self.lifecycle is MediaSampleLifecycle.PENDING:
            if self.result.state is not MediaSampleState.LOADING:
                raise ValueError("pending delivery requires loading state")
        elif self.lifecycle is MediaSampleLifecycle.READY:
            if self.result.state is not MediaSampleState.READY:
                raise ValueError("ready delivery requires ready state")
        elif self.lifecycle is MediaSampleLifecycle.FAILED:
            if self.result.state in {
                MediaSampleState.LOADING,
                MediaSampleState.READY,
            }:
                raise ValueError(
                    "failed delivery requires a terminal failure state"
                )
        elif self.result.state not in {
            MediaSampleState.CANCELLED,
            MediaSampleState.STALE,
            MediaSampleState.CLOSED,
        }:
            raise ValueError("terminated delivery requires its matching state")


@dataclass(slots=True)
class _Subscriber:
    subscription: TimelineWaveformChunkSubscription
    continuation: Callable[[TimelineWaveformChunkDelivery], None]
    pending: TimelineWaveformChunkDelivery


@dataclass(slots=True)
class _Work:
    token: str
    source: AudioWaveformSource
    identities: tuple[TimelineWaveformChunkIdentity, ...]
    cancel_event: Event
    subscribers: dict[str, _Subscriber]
    decoded: set[TimelineWaveformChunkIdentity]
    future: Future[None] | None = None


class WaveformPeakDecoder:
    """One bound audio stream that can decode exact base-bucket peaks.

    Stream facts are validated against the accepted observation once, then
    every requested chunk is read by sample position derived from exact PTS;
    the decoder never snaps a chunk onto a nearby packet boundary. Callers own
    the cancel event and must close the decoder.
    """

    def __init__(
        self,
        source: AudioWaveformSource,
        cancel_event: Event,
    ) -> None:
        if not isinstance(source, AudioWaveformSource):
            raise TypeError("source must be an AudioWaveformSource")
        if not isinstance(cancel_event, Event):
            raise TypeError("cancel_event must be an Event")
        self._source = source
        self._cancel_event = cancel_event
        self._closed = False
        _check_cancelled(cancel_event)
        path = _path_from_target(source.target)
        _ensure_revision(source.revision_signature, _stat_regular_file(path))
        self._path = path
        self._av = _load_pyav()
        try:
            container = self._av.open(str(path), mode="r")
        except Exception as error:
            raise _media_error(
                "media_open_failed",
                "Audio waveform file could not be opened",
            ) from error
        self._container = container
        try:
            stream = select_bound_pyav_stream(container, source.binding)
            signature = _signature_for_binding(
                source.revision_signature,
                source.binding,
            )
            if signature is None:
                raise _media_error(
                    "media_binding_mismatch",
                    "Requested audio stream is absent from fresh observation",
                    container_stream_index=(
                        source.binding.container_stream_index
                    ),
                )
            if signature.sample_rate is None:
                raise _media_error(
                    "media_audio_timing_unavailable",
                    "Accepted audio stream has no sample rate",
                    container_stream_index=(
                        source.binding.container_stream_index
                    ),
                )
            self._stream = stream
            self._signature = signature
        except BaseException:
            container.close()
            self._container = None
            raise
        # Forward demux cursor shared by consecutive chunk requests. ``None``
        # means the next request must seek (first request, backwards jump, or a
        # cancelled/garbage position). ``_pending_frame`` is the single decoded
        # frame past the last requested window that must not be dropped: it is
        # handed to the next request instead of the cursor position implying it
        # was consumed.
        self._frames: Iterator[Any] | None = None
        self._pending_frame: Any | None = None
        self._pending_start: int | None = None
        self._cursor_sample: int | None = None

    @property
    def source(self) -> AudioWaveformSource:
        return self._source

    @property
    def sample_rate(self) -> int:
        return int(self._signature.sample_rate)

    @property
    def cancel_event(self) -> Event:
        return self._cancel_event

    def decode_chunk(
        self,
        identity: TimelineWaveformChunkIdentity,
    ) -> TimelineWaveformChunkArtifact:
        """Decode per-channel peaks for one exact base-bucket chunk."""

        if self._closed or self._container is None:
            raise RuntimeError("waveform peak decoder is closed")
        if not isinstance(identity, TimelineWaveformChunkIdentity):
            raise TypeError("identity must be a TimelineWaveformChunkIdentity")
        if identity.sample_rate != self.sample_rate:
            raise _media_error(
                "media_audio_sample_rate_mismatch",
                "Physical and approved audio sample rates differ",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            )
        cancel_event = self._cancel_event
        _check_cancelled(cancel_event)
        first_presentation = (
            self._signature.first_presentation_time.to_fraction()
        )
        rate = identity.sample_rate
        first_sample = identity.first_sample
        end_sample = first_sample + identity.sample_count
        physical_start = (
            first_presentation
            + Fraction(first_sample, rate)
            - self._source.presentation_offset.to_fraction()
        )
        time_base = _stream_time_base(self._stream, self._source.binding)
        stream_start_timestamp = (
            self._stream.start_time
            if isinstance(self._stream.start_time, int)
            and not isinstance(self._stream.start_time, bool)
            else 0
        )
        stream_start_time = Fraction(stream_start_timestamp) * time_base
        reuse_cursor = self._cursor_can_continue(first_sample)
        if not reuse_cursor:
            self._pending_frame = None
            self._pending_start = None
            self._cursor_sample = None
            seek_timestamp = stream_start_timestamp + _floor_fraction(
                (physical_start - stream_start_time) / time_base
            )
            try:
                self._container.seek(
                    seek_timestamp,
                    backward=True,
                    any_frame=False,
                    stream=self._stream,
                )
            except Exception as error:
                self._frames = None
                raise _media_error(
                    "media_seek_failed",
                    "Waveform peak seek failed",
                    container_stream_index=(
                        self._source.binding.container_stream_index
                    ),
                ) from error
            self._frames = iter(self._container.decode(self._stream))

        sample_count = identity.sample_count
        bucket_size = identity.bucket_samples
        bucket_count = identity.bucket_count
        coverage = bytearray((sample_count + 7) // 8)
        channel_values: list[array] | None = None
        try:
            for frame in self._frames_including_pending():
                _check_cancelled(cancel_event)
                physical_time = _frame_presentation_time(frame)
                if physical_time is None:
                    # A missing PTS is a real hole, not a silent sample: skip
                    # the frame and let the coverage mask record the gap.
                    continue
                absolute_position = (
                    physical_time
                    - first_presentation
                    + self._source.presentation_offset.to_fraction()
                ) * rate
                if absolute_position.denominator != 1:
                    raise _media_error(
                        "media_audio_pts_discontinuity",
                        "Decoded audio PTS is not on the source sample grid",
                    )
                samples = getattr(frame, "samples", None)
                if (
                    isinstance(samples, bool)
                    or not isinstance(samples, int)
                    or samples <= 0
                ):
                    raise _media_error(
                        "media_audio_sample_rate_mismatch",
                        "Decoded audio frame sample count is invalid",
                    )
                frame_start = absolute_position.numerator
                self._cursor_sample = frame_start + samples
                self._pending_start = None
                if frame_start + samples <= first_sample:
                    continue
                if frame_start >= end_sample:
                    # This frame belongs to the next request: keep it as the
                    # single pending frame and point the cursor at its start so
                    # an ascending follow-up continues instead of re-seeking
                    # and losing it.
                    self._pending_frame = frame
                    self._pending_start = frame_start
                    self._cursor_sample = frame_start
                    break
                frame_values = _frame_channel_values(frame)
                if channel_values is None:
                    channel_count = len(frame_values)
                    if channel_count not in _SUPPORTED_CHANNEL_COUNTS:
                        raise _media_error(
                            "media_audio_layout_unsupported",
                            "Timeline waveform supports only mono/stereo sources",
                            details={"channel_count": channel_count},
                        )
                    channel_values = [
                        array("f", bytes(sample_count * 4))
                        for _ in range(channel_count)
                    ]
                elif len(frame_values) != len(channel_values):
                    raise _media_error(
                        "media_stream_fact_changed",
                        "Decoded audio channel count changed mid-stream",
                    )
                for channel, samples_float in enumerate(frame_values):
                    destination = channel_values[channel]
                    for offset, value in enumerate(samples_float):
                        absolute = frame_start + offset
                        if absolute < first_sample:
                            continue
                        if absolute >= end_sample:
                            break
                        index = absolute - first_sample
                        # Overlapping/duplicate PTS positions are unioned by
                        # unique source index; the later decoded frame's value
                        # wins deterministically. Coverage must never be
                        # inferred from the number of writes, or a repeated
                        # frame would forge a full bucket.
                        destination[index] = value
                        if channel == 0:
                            coverage[index >> 3] |= 1 << (index & 7)
        except MediaError:
            self._invalidate_cursor()
            raise
        except SampleDecodeCancelled:
            self._invalidate_cursor()
            raise
        except CancelledError:
            self._invalidate_cursor()
            raise
        except Exception as error:
            self._invalidate_cursor()
            raise _media_error(
                "media_decode_failed",
                "Audio waveform decode failed",
            ) from error
        if channel_values is None:
            raise _media_error(
                "media_audio_sample_unavailable",
                "No decoded audio samples cover the requested peak chunk",
                container_stream_index=(
                    self._source.binding.container_stream_index
                ),
            )
        bucket_coverage = bytearray((bucket_count + 7) // 8)
        for index in range(bucket_count):
            start = index * bucket_size
            if _samples_present(coverage, start, start + bucket_size):
                bucket_coverage[index >> 3] |= 1 << (index & 7)
        channel_samples: list[bytes] = []
        channel_bucket_min: list[bytes] = []
        channel_bucket_max: list[bytes] = []
        for values in channel_values:
            channel_samples.append(values.tobytes())
            lows = array("f")
            highs = array("f")
            for index in range(bucket_count):
                window = values[
                    index * bucket_size : (index + 1) * bucket_size
                ]
                lows.append(min(window))
                highs.append(max(window))
            channel_bucket_min.append(lows.tobytes())
            channel_bucket_max.append(highs.tobytes())
        return TimelineWaveformChunkArtifact(
            identity=identity,
            channel_samples=tuple(channel_samples),
            channel_bucket_min=tuple(channel_bucket_min),
            channel_bucket_max=tuple(channel_bucket_max),
            coverage=bytes(coverage),
            bucket_coverage=bytes(bucket_coverage),
        )

    def _cursor_can_continue(self, first_sample: int) -> bool:
        """Say whether this request continues the current demux cursor.

        The cursor is reusable only for an ascending request that starts inside
        the not-yet-read part of the stream and close enough to it that demuxing
        forward costs less than re-establishing the position. A request behind
        the cursor (a retried or scrolled-back chunk) still seeks exactly.
        """

        if self._frames is None:
            return False
        cursor = (
            self._pending_start
            if self._pending_frame is not None
            else self._cursor_sample
        )
        if cursor is None:
            return False
        if first_sample < cursor:
            return False
        return first_sample - cursor <= _MAX_FORWARD_SKIP_SAMPLES

    def _frames_including_pending(self) -> Iterator[Any]:
        """Yield the pending look-ahead frame first, then the demux cursor."""

        pending = self._pending_frame
        if pending is not None:
            self._pending_frame = None
            yield pending
        if self._frames is None:
            return
        for frame in self._frames:
            yield frame

    def _invalidate_cursor(self) -> None:
        """Forget the demux position after an interrupted or failed read."""

        self._frames = None
        self._pending_frame = None
        self._pending_start = None
        self._cursor_sample = None

    def ensure_revision_current(self) -> None:
        if self._closed:
            raise RuntimeError("waveform peak decoder is closed")
        _ensure_revision(
            self._source.revision_signature,
            _stat_regular_file(self._path),
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._invalidate_cursor()
        container = self._container
        self._container = None
        if container is not None:
            container.close()


class TimelineWaveformOwner:
    """Bounded, deduplicating owner of Timeline waveform peak chunks."""

    def __init__(
        self,
        *,
        max_workers: int = 1,
        max_pending_works: int = _DEFAULT_PENDING_WORKS,
        max_cache_entries: int = _DEFAULT_CACHE_ENTRIES,
        max_cache_bytes: int = _DEFAULT_CACHE_BYTES,
    ) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int):
            raise TypeError("max_workers must be an integer")
        if max_workers < 1 or max_workers > 2:
            raise ValueError("max_workers must be between 1 and 2")
        if (
            isinstance(max_pending_works, bool)
            or not isinstance(max_pending_works, int)
            or max_pending_works < 1
        ):
            raise ValueError("max_pending_works must be a positive integer")
        if (
            isinstance(max_cache_entries, bool)
            or not isinstance(max_cache_entries, int)
            or max_cache_entries < 1
        ):
            raise ValueError("max_cache_entries must be a positive integer")
        if (
            isinstance(max_cache_bytes, bool)
            or not isinstance(max_cache_bytes, int)
            or max_cache_bytes < 1
        ):
            raise ValueError("max_cache_bytes must be a positive integer")
        self._lock = RLock()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="movix-media-waveform",
        )
        self._max_workers = max_workers
        self._max_pending_works = max_pending_works
        self._max_cache_entries = max_cache_entries
        self._max_cache_bytes = max_cache_bytes
        self._cache: OrderedDict[
            TimelineWaveformChunkIdentity,
            TimelineWaveformChunkArtifact,
        ] = OrderedDict()
        self._cache_bytes = 0
        self._works: dict[str, _Work] = {}
        self._inflight: dict[TimelineWaveformChunkIdentity, _Work] = {}
        self._waiting: deque[_Work] = deque()
        self._running: set[str] = set()
        self._capacity_listeners: dict[str, Callable[[], None]] = {}
        self._subscribers: dict[str, tuple[_Work, _Subscriber]] = {}
        self._closed = False

    @property
    def worker_limit(self) -> int:
        return self._max_workers

    @property
    def pending_work_capacity(self) -> int:
        return self._max_pending_works

    @property
    def cache_capacity(self) -> int:
        return self._max_cache_entries

    @property
    def cache_byte_capacity(self) -> int:
        return self._max_cache_bytes

    @property
    def cache_size(self) -> int:
        with self._lock:
            return len(self._cache)

    @property
    def cache_bytes(self) -> int:
        with self._lock:
            return self._cache_bytes

    @property
    def active_work_count(self) -> int:
        with self._lock:
            return len(self._works)

    @property
    def waiting_work_count(self) -> int:
        with self._lock:
            return len(self._waiting)

    @property
    def running_work_count(self) -> int:
        with self._lock:
            return len(self._running)

    @property
    def executor_queue_depth(self) -> int:
        return self._executor._work_queue.qsize()

    @property
    def active_subscription_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    def subscribe(
        self,
        request: TimelineWaveformChunkRequest,
        continuation: Callable[[TimelineWaveformChunkDelivery], None],
    ) -> TimelineWaveformChunkSubscription:
        return self.subscribe_batch((request,), continuation)[0]

    def subscribe_batch(
        self,
        requests: tuple[TimelineWaveformChunkRequest, ...],
        continuation: Callable[[TimelineWaveformChunkDelivery], None],
    ) -> tuple[TimelineWaveformChunkSubscription, ...]:
        if not isinstance(requests, tuple) or not requests:
            raise ValueError("requests must be a non-empty tuple")
        if any(
            not isinstance(request, TimelineWaveformChunkRequest)
            for request in requests
        ):
            raise TypeError("requests must contain waveform chunk requests")
        if not callable(continuation):
            raise TypeError("continuation must be callable")

        subscriptions: list[TimelineWaveformChunkSubscription | None] = [
            None
        ] * len(requests)
        immediate: list[
            tuple[
                Callable[[TimelineWaveformChunkDelivery], None],
                TimelineWaveformChunkDelivery,
            ]
        ] = []
        pending: dict[
            tuple[object, ...],
            list[TimelineWaveformChunkSubscription],
        ] = {}
        with self._lock:
            self._ensure_open()
            for index, request in enumerate(requests):
                subscription = TimelineWaveformChunkSubscription(
                    subscription_id=f"media-waveform-{uuid4().hex}",
                    request=request,
                )
                subscriptions[index] = subscription
                identity = request.identity
                work = self._inflight.get(identity)
                if work is not None and identity not in work.decoded:
                    subscriber = _Subscriber(
                        subscription,
                        continuation,
                        _pending_delivery(subscription),
                    )
                    work.subscribers[subscription.subscription_id] = subscriber
                    self._subscribers[subscription.subscription_id] = (
                        work,
                        subscriber,
                    )
                    continue
                pending.setdefault(_group_key(identity), []).append(
                    subscription
                )
            for grouped in pending.values():
                if len(self._works) >= self._max_pending_works:
                    for subscription in grouped:
                        immediate.append(
                            (
                                continuation,
                                _delivery(
                                    subscription,
                                    MediaSampleLifecycle.FAILED,
                                    _result(
                                        subscription.request,
                                        MediaSampleState.UNSUPPORTED,
                                        failure_code=_QUEUE_FULL_FAILURE_CODE,
                                    ),
                                ),
                            )
                        )
                    continue
                first = grouped[0]
                source = first.request.identity.source
                identities = tuple(
                    sorted(
                        dict.fromkeys(
                            item.request.identity for item in grouped
                        ),
                        key=lambda value: value.first_bucket,
                    )
                )
                work = _Work(
                    token=f"media-waveform-work-{uuid4().hex}",
                    source=source,
                    identities=identities,
                    cancel_event=Event(),
                    subscribers={},
                    decoded=set(),
                )
                self._works[work.token] = work
                for subscription in grouped:
                    subscriber = _Subscriber(
                        subscription,
                        continuation,
                        _pending_delivery(subscription),
                    )
                    work.subscribers[subscription.subscription_id] = subscriber
                    self._subscribers[subscription.subscription_id] = (
                        work,
                        subscriber,
                    )
                    self._inflight[subscription.request.identity] = work
                self._submit_locked(work)
        for callback, delivery in immediate:
            _invoke_callback(callback, delivery)
        resolved = tuple(
            subscription
            for subscription in subscriptions
            if subscription is not None
        )
        if len(resolved) != len(requests):
            raise RuntimeError("waveform subscription ordering is inconsistent")
        return resolved

    def _submit_locked(self, work: _Work) -> None:
        if len(self._running) >= self._max_workers:
            self._waiting.append(work)
            return
        work.future = self._executor.submit(self._run_work_and_finish, work)
        self._running.add(work.token)

    def _pump_locked(self) -> None:
        while self._waiting and len(self._running) < self._max_workers:
            work = self._waiting.popleft()
            work.future = self._executor.submit(
                self._run_work_and_finish,
                work,
            )
            self._running.add(work.token)

    def observe(
        self,
        subscription: TimelineWaveformChunkSubscription,
    ) -> TimelineWaveformChunkDelivery | None:
        if not isinstance(subscription, TimelineWaveformChunkSubscription):
            raise TypeError(
                "subscription must be a TimelineWaveformChunkSubscription"
            )
        with self._lock:
            entry = self._subscribers.get(subscription.subscription_id)
            if entry is None or entry[1].subscription != subscription:
                return None
            return entry[1].pending

    def cancel(
        self,
        subscription: TimelineWaveformChunkSubscription,
    ) -> bool:
        return self._terminate(
            subscription,
            MediaSampleLifecycle.CANCELLED,
            MediaSampleState.CANCELLED,
        )

    def mark_stale(
        self,
        subscription: TimelineWaveformChunkSubscription,
    ) -> bool:
        return self._terminate(
            subscription,
            MediaSampleLifecycle.STALE,
            MediaSampleState.STALE,
        )

    def close_scope(self, scope: MediaObservationScope) -> int:
        if not isinstance(scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        with self._lock:
            targets = tuple(
                entry[1].subscription
                for entry in self._subscribers.values()
                if entry[1].subscription.request.scope == scope
            )
        return sum(
            self._terminate(
                subscription,
                MediaSampleLifecycle.CLOSED,
                MediaSampleState.CLOSED,
            )
            for subscription in targets
        )

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
            self._cache_bytes = 0

    def close(self) -> None:
        with self._lock:
            targets = tuple(
                entry[1].subscription for entry in self._subscribers.values()
            )
        for subscription in targets:
            self._terminate(
                subscription,
                MediaSampleLifecycle.CLOSED,
                MediaSampleState.CLOSED,
            )
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for work in tuple(self._works.values()):
                work.cancel_event.set()
                if work.future is not None:
                    work.future.cancel()
            self._works.clear()
            self._inflight.clear()
            self._waiting.clear()
            self._running.clear()
            self._capacity_listeners.clear()
            self._subscribers.clear()
            self._cache.clear()
            self._cache_bytes = 0
            self._executor.shutdown(wait=False, cancel_futures=True)

    def _run_work_and_finish(self, work: _Work) -> None:
        decoder: WaveformPeakDecoder | None = None
        failure_code: str | None = None
        try:
            for identity in work.identities:
                if work.cancel_event.is_set():
                    break
                cached = self._peek_cached(identity)
                if cached is not None:
                    if self._cached_revision_is_current(identity):
                        for callback, delivery in self._record_sample(
                            work, identity, cached
                        ):
                            _invoke_callback(callback, delivery)
                        continue
                    self._drop_cached(identity)
                if decoder is None:
                    decoder = WaveformPeakDecoder(work.source, work.cancel_event)
                try:
                    artifact = decoder.decode_chunk(identity)
                except (SampleDecodeCancelled, CancelledError):
                    break
                except MediaError as error:
                    failure_code = error.code
                    break
                except Exception:
                    failure_code = "media_decode_failed"
                    break
                try:
                    decoder.ensure_revision_current()
                except MediaError as error:
                    failure_code = error.code
                    break
                for callback, delivery in self._record_sample(
                    work, identity, artifact
                ):
                    _invoke_callback(callback, delivery)
        except MediaError as error:
            failure_code = error.code
        except (SampleDecodeCancelled, CancelledError):
            pass
        finally:
            if decoder is not None:
                decoder.close()
            for callback, delivery in self._finish_work(work, failure_code):
                _invoke_callback(callback, delivery)

    def _cached_revision_is_current(
        self,
        identity: TimelineWaveformChunkIdentity,
    ) -> bool:
        try:
            stat_result = _stat_regular_file(_path_from_target(identity.target))
            _ensure_revision(identity.revision_signature, stat_result)
        except Exception:
            return False
        return True

    def _peek_cached(
        self,
        identity: TimelineWaveformChunkIdentity,
    ) -> TimelineWaveformChunkArtifact | None:
        with self._lock:
            return self._cache.get(identity)

    def _drop_cached(self, identity: TimelineWaveformChunkIdentity) -> None:
        with self._lock:
            existing = self._cache.pop(identity, None)
            if existing is not None:
                self._cache_bytes -= _artifact_byte_size(existing)
                if self._cache_bytes < 0:
                    self._cache_bytes = 0

    def _record_sample(
        self,
        work: _Work,
        identity: TimelineWaveformChunkIdentity,
        artifact: TimelineWaveformChunkArtifact,
    ) -> list[
        tuple[
            Callable[[TimelineWaveformChunkDelivery], None],
            TimelineWaveformChunkDelivery,
        ]
    ]:
        callbacks = []
        with self._lock:
            if self._closed or identity in work.decoded:
                return callbacks
            work.decoded.add(identity)
            self._store(identity, artifact)
            for subscription_id, subscriber in tuple(
                work.subscribers.items()
            ):
                if subscriber.subscription.request.identity != identity:
                    continue
                work.subscribers.pop(subscription_id, None)
                self._subscribers.pop(subscription_id, None)
                callbacks.append(
                    (
                        subscriber.continuation,
                        _delivery(
                            subscriber.subscription,
                            MediaSampleLifecycle.READY,
                            _result(
                                subscriber.subscription.request,
                                MediaSampleState.READY,
                                artifact=artifact,
                            ),
                        ),
                    )
                )
        return callbacks

    def _finish_work(
        self,
        work: _Work,
        failure_code: str | None,
    ) -> list[
        tuple[
            Callable[[TimelineWaveformChunkDelivery], None],
            TimelineWaveformChunkDelivery,
        ]
    ]:
        callbacks = []
        with self._lock:
            released = self._drop_work_locked(work, finishing=True)
            for subscription_id, subscriber in tuple(
                work.subscribers.items()
            ):
                work.subscribers.pop(subscription_id, None)
                self._subscribers.pop(subscription_id, None)
                if failure_code is None:
                    if work.cancel_event.is_set():
                        lifecycle = MediaSampleLifecycle.CANCELLED
                        state = MediaSampleState.CANCELLED
                    else:
                        lifecycle = MediaSampleLifecycle.FAILED
                        state = MediaSampleState.DECODE_FAILURE
                else:
                    lifecycle = MediaSampleLifecycle.FAILED
                    state = state_for_media_error(failure_code)
                callbacks.append(
                    (
                        subscriber.continuation,
                        _delivery(
                            subscriber.subscription,
                            lifecycle,
                            _result(
                                subscriber.subscription.request,
                                state,
                                failure_code=failure_code,
                            ),
                        ),
                    )
                )
        if released:
            self._notify_capacity()
        return callbacks

    def _store(
        self,
        identity: TimelineWaveformChunkIdentity,
        artifact: TimelineWaveformChunkArtifact,
    ) -> None:
        existing = self._cache.pop(identity, None)
        if existing is not None:
            self._cache_bytes -= _artifact_byte_size(existing)
        self._cache[identity] = artifact
        self._cache_bytes += _artifact_byte_size(artifact)
        while (
            len(self._cache) > self._max_cache_entries
            or self._cache_bytes > self._max_cache_bytes
        ):
            _evicted_identity, evicted = self._cache.popitem(last=False)
            self._cache_bytes -= _artifact_byte_size(evicted)
        if self._cache_bytes < 0:
            self._cache_bytes = 0

    def _drop_work_locked(self, work: _Work, *, finishing: bool = False) -> bool:
        self._works.pop(work.token, None)
        for identity in work.identities:
            if self._inflight.get(identity) is work:
                self._inflight.pop(identity, None)
        if work.token in self._running:
            if not finishing:
                return False
            self._running.discard(work.token)
            self._pump_locked()
            return True
        for index, queued in enumerate(self._waiting):
            if queued is work:
                del self._waiting[index]
                return True
        return False

    def add_capacity_listener(self, listener: Callable[[], None]) -> str:
        if not callable(listener):
            raise TypeError("listener must be callable")
        token = f"media-waveform-listener-{uuid4().hex}"
        with self._lock:
            self._ensure_open()
            self._capacity_listeners[token] = listener
        return token

    def remove_capacity_listener(self, token: str) -> bool:
        with self._lock:
            return self._capacity_listeners.pop(token, None) is not None

    def _notify_capacity(self) -> None:
        with self._lock:
            listeners = tuple(self._capacity_listeners.values())
        for listener in listeners:
            try:
                listener()
            except Exception:
                continue

    def _terminate(
        self,
        subscription: TimelineWaveformChunkSubscription,
        lifecycle: MediaSampleLifecycle,
        state: MediaSampleState,
    ) -> bool:
        if not isinstance(subscription, TimelineWaveformChunkSubscription):
            raise TypeError(
                "subscription must be a TimelineWaveformChunkSubscription"
            )
        with self._lock:
            entry = self._subscribers.pop(
                subscription.subscription_id,
                None,
            )
            if entry is None or entry[1].subscription != subscription:
                return False
            work, subscriber = entry
            work.subscribers.pop(subscription.subscription_id, None)
            released = False
            if not work.subscribers:
                work.cancel_event.set()
                released = self._drop_work_locked(work)
        if released:
            self._notify_capacity()
        _invoke_callback(
            subscriber.continuation,
            _delivery(
                subscription,
                lifecycle,
                _result(subscription.request, state),
            ),
        )
        return True

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("timeline waveform owner is closed")


def _frame_channel_values(frame: Any) -> tuple[array, ...]:
    """Return one normalized float sequence per channel for a decoded frame."""

    fmt = getattr(frame, "format", None)
    name = getattr(fmt, "name", None)
    if not isinstance(name, str) or name not in _FORMAT_FULL_SCALE:
        raise _media_error(
            "media_audio_layout_unsupported",
            "Unsupported decoded audio sample format",
            details={"sample_format": name},
        )
    planar = bool(getattr(fmt, "is_planar", False))
    scale = _FORMAT_FULL_SCALE[name]
    integer = name in _INTEGER_FORMAT_TYPES
    type_code = _INTEGER_FORMAT_TYPES.get(name) or _FLOAT_FORMAT_TYPES[name]
    samples = int(frame.samples)
    layout = getattr(frame, "layout", None)
    channel_count = len(getattr(layout, "channels", ())) or 1
    if planar:
        channels = []
        for plane_index in range(channel_count):
            raw = bytes(frame.planes[plane_index])
            values = array(type_code)
            values.frombytes(raw[: samples * values.itemsize])
            channels.append(_normalize(values, scale, integer=integer))
        return tuple(channels)
    raw = bytes(frame.planes[0])
    interleaved = array(type_code)
    interleaved.frombytes(raw[: samples * channel_count * interleaved.itemsize])
    normalized = _normalize(interleaved, scale, integer=integer)
    channels = []
    for channel in range(channel_count):
        values = array("f")
        values.extend(normalized[channel::channel_count])
        channels.append(values)
    return tuple(channels)


def _normalize(
    values: array,
    scale: float,
    *,
    integer: bool,
) -> array:
    if not integer:
        return array("f", (float(value) for value in values))
    output = array("f")
    if scale == 128.0:
        output.extend((value - 128.0) / 128.0 for value in values)
    else:
        output.extend(value / scale for value in values)
    return output


def _stream_time_base(
    stream: Any,
    binding: ContainerStreamBinding,
) -> Fraction:
    value = getattr(stream, "time_base", None)
    try:
        result = Fraction(value)
    except (TypeError, ValueError, ZeroDivisionError) as error:
        raise _media_error(
            "media_audio_timing_unavailable",
            "Bound audio stream has no usable time base",
            container_stream_index=binding.container_stream_index,
        ) from error
    if result <= 0:
        raise _media_error(
            "media_audio_timing_unavailable",
            "Bound audio stream time base must be positive",
            container_stream_index=binding.container_stream_index,
        )
    return result


def _artifact_byte_size(artifact: TimelineWaveformChunkArtifact) -> int:
    return (
        sum(len(channel) for channel in artifact.channel_samples)
        + sum(len(channel) for channel in artifact.channel_bucket_min)
        + sum(len(channel) for channel in artifact.channel_bucket_max)
        + len(artifact.coverage)
        + len(artifact.bucket_coverage)
    )


def _group_key(
    identity: TimelineWaveformChunkIdentity,
) -> tuple[object, ...]:
    return (
        identity.target,
        identity.binding,
        identity.revision_signature,
        identity.presentation_offset,
        identity.sample_rate,
    )


def _result(
    request: TimelineWaveformChunkRequest,
    state: MediaSampleState,
    *,
    artifact: TimelineWaveformChunkArtifact | None = None,
    failure_code: str | None = None,
) -> TimelineWaveformChunkResult:
    return TimelineWaveformChunkResult(
        request=request,
        state=state,
        artifact=artifact,
        failure_code=failure_code,
    )


def _delivery(
    subscription: TimelineWaveformChunkSubscription,
    lifecycle: MediaSampleLifecycle,
    result: TimelineWaveformChunkResult,
) -> TimelineWaveformChunkDelivery:
    return TimelineWaveformChunkDelivery(
        subscription_id=subscription.subscription_id,
        request=subscription.request,
        lifecycle=lifecycle,
        result=result,
    )


def _pending_delivery(
    subscription: TimelineWaveformChunkSubscription,
) -> TimelineWaveformChunkDelivery:
    return _delivery(
        subscription,
        MediaSampleLifecycle.PENDING,
        _result(subscription.request, MediaSampleState.LOADING),
    )


def _invoke_callback(
    callback: Callable[[TimelineWaveformChunkDelivery], None],
    delivery: TimelineWaveformChunkDelivery,
) -> None:
    try:
        callback(delivery)
    except Exception:
        return


def _require_identity(value: object, name: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")


def _require_revision(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _require_positive_int(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def _require_positive_revision(value: object, name: str) -> None:
    _require_positive_int(value, name)


def _floor_fraction(value: Fraction) -> int:
    return value.numerator // value.denominator


def _check_cancelled(cancel_event: Event) -> None:
    if cancel_event.is_set():
        raise SampleDecodeCancelled()


def _samples_present(mask: bytes, start: int, end: int) -> bool:
    """Return whether every sample index in ``[start, end)`` is set."""

    for index in range(start, end):
        if not mask[index >> 3] & (1 << (index & 7)):
            return False
    return True


__all__ = [
    "AudioWaveformSource",
    "TIMELINE_WAVEFORM_IMPLEMENTATION_REVISION",
    "TimelineWaveformChunkArtifact",
    "TimelineWaveformChunkDelivery",
    "TimelineWaveformChunkIdentity",
    "TimelineWaveformChunkRequest",
    "TimelineWaveformChunkResult",
    "TimelineWaveformChunkSubscription",
    "TimelineWaveformOwner",
    "WAVEFORM_BASE_BUCKET_SAMPLES",
    "WAVEFORM_CHUNK_BUCKETS",
    "WAVEFORM_CHUNK_SAMPLES",
    "WaveformPeakDecoder",
]
