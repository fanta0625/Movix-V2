"""Real-audio tests for the Timeline waveform peak owner.

The synthetic WAV fixtures are deterministic signals written with the standard
library, so the exact normalized min/max of a window can be asserted instead of
only checking a ``ready`` state. One real encoded fixture proves the production
decode path.
"""

from __future__ import annotations

from array import array
from fractions import Fraction
import importlib.util
import math
from pathlib import Path
import struct
from threading import Event
import time
import wave

import pytest

from movix.core import LocalSemanticMediaTarget, MediaPathFlavor, Time
from movix.media import (
    WAVEFORM_BASE_BUCKET_SAMPLES,
    WAVEFORM_CHUNK_BUCKETS,
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationScope,
    MediaSampleLifecycle,
    MediaSampleState,
    MediaUriKind,
    TimelineWaveformChunkArtifact,
    TimelineWaveformChunkIdentity,
    TimelineWaveformChunkRequest,
    TimelineWaveformOwner,
    import_probed_asset,
    observe_media_target,
    probe_local_media,
)

from tests.core.support import make_empty_project


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is not installed; run python -m pip install -e \".[media]\"",
)


RATE = 48_000
BUCKET = WAVEFORM_BASE_BUCKET_SAMPLES
CHUNK = WAVEFORM_CHUNK_BUCKETS
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _write_wav(path: Path, channels: tuple[tuple[float, ...], ...]) -> Path:
    channel_count = len(channels)
    frame_count = len(channels[0])
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channel_count)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        payload = bytearray()
        for index in range(frame_count):
            for channel in channels:
                value = max(-1.0, min(1.0, channel[index]))
                payload += struct.pack("<h", int(round(value * 32767)))
        handle.writeframes(bytes(payload))
    return path


def _chunk_samples() -> int:
    return BUCKET * CHUNK


def _samples_for(path: Path, container_stream_index: int):
    target = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS,
        str(path).replace("\\", "/"),
    )
    probe = probe_local_media(path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    project = make_empty_project(name="Wave", project_id="project-wave")
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-wave",
        name="Wave",
        semantic_media_target=target,
        confirmed_stream_ids=(f"audio-stream-{container_stream_index}",),
    )
    stream = next(
        value
        for value in asset.streams
        if value.binding is not None
        and value.binding.container_stream_index == container_stream_index
    )
    observation = observe_media_target(
        asset.id,
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    return target, stream, observation


def _identity(
    path: Path,
    container_stream_index: int = 0,
    *,
    first_bucket: int = 0,
    bucket_count: int = CHUNK,
    asset_id: str = "asset-wave",
) -> TimelineWaveformChunkIdentity:
    target, stream, observation = _samples_for(path, container_stream_index)
    return TimelineWaveformChunkIdentity(
        asset_id=asset_id,
        stream_id=stream.id,
        target=target,
        binding=stream.binding,
        media_revision=1,
        revision_signature=observation.revision_signature,
        presentation_offset=stream.presentation_offset,
        sample_rate=stream.sample_rate,
        first_bucket=first_bucket,
        bucket_count=bucket_count,
        bucket_samples=BUCKET,
        implementation_revision=1,
    )


def _artifact_with_sample_coverage(
    path: Path,
    values: list[float],
    present: list[bool],
    *,
    bucket_count: int = 3,
) -> TimelineWaveformChunkArtifact:
    """Build an exact artifact from explicit per-sample values and coverage."""

    identity = _identity(path, bucket_count=bucket_count)
    sample_count = identity.sample_count
    samples = array("f")
    coverage = bytearray((sample_count + 7) // 8)
    for index in range(sample_count):
        value = (
            values[index]
            if index < len(values) and index < len(present) and present[index]
            else 0.0
        )
        samples.append(value)
        if index < len(present) and present[index]:
            coverage[index >> 3] |= 1 << (index & 7)
    # Bucket coverage is a pure function of the unique per-sample bitmap, not
    # of write counts, exactly like the production decoder.
    bucket_coverage = bytearray((bucket_count + 7) // 8)
    for index in range(bucket_count):
        start = index * BUCKET
        if all(
            coverage[offset >> 3] & (1 << (offset & 7))
            for offset in range(start, start + BUCKET)
        ):
            bucket_coverage[index >> 3] |= 1 << (index & 7)
    lows = array("f")
    highs = array("f")
    for index in range(bucket_count):
        window = samples[index * BUCKET : (index + 1) * BUCKET]
        lows.append(min(window))
        highs.append(max(window))
    return TimelineWaveformChunkArtifact(
        identity=identity,
        channel_samples=(samples.tobytes(),),
        channel_bucket_min=(lows.tobytes(),),
        channel_bucket_max=(highs.tobytes(),),
        coverage=bytes(coverage),
        bucket_coverage=bytes(bucket_coverage),
    )


def _write_and_read(path: Path, samples: list[float]) -> list[float]:
    """Write a 16-bit WAV and return the exact normalized decoded values."""

    _write_wav(path, (tuple(samples),))
    with wave.open(str(path), "rb") as handle:
        raw = handle.readframes(handle.getnframes())
    integers = struct.unpack("<%dh" % (len(samples),), raw)
    return [value / 32_768.0 for value in integers]


def _scope() -> MediaObservationScope:
    return MediaObservationScope(
        tab_id="tab-wave",
        session_id="session-wave",
        runtime_id="runtime-wave",
        runtime_generation=1,
        project_id="project-wave",
        project_revision=0,
        source_context_id="source-wave",
        source_context_revision=0,
    )


def _request(identity, *, generation: int = 1) -> TimelineWaveformChunkRequest:
    return TimelineWaveformChunkRequest(
        scope=_scope(),
        generation=generation,
        identity=identity,
    )


def _await_delivery(
    owner: TimelineWaveformOwner,
    request: TimelineWaveformChunkRequest,
    *,
    timeout: float = 15.0,
):
    deliveries: list[object] = []
    subscription = owner.subscribe(request, deliveries.append)
    deadline = time.monotonic() + timeout
    while not deliveries and time.monotonic() < deadline:
        time.sleep(0.01)
    assert deliveries, "waveform chunk did not complete"
    assert subscription.request == request
    return deliveries[0]


def _close(owner: TimelineWaveformOwner) -> None:
    owner.close()
    owner._executor.shutdown(wait=True)


def test_silence_and_signal_are_distinguishable(tmp_path: Path) -> None:
    silent = _identity(_write_wav(tmp_path / "silent.wav", ((0.0,) * CHUNK * BUCKET,)))
    loud = _identity(_write_wav(tmp_path / "loud.wav", ((0.5,) * CHUNK * BUCKET,)))
    owner = TimelineWaveformOwner()
    try:
        silent_delivery = _await_delivery(owner, _request(silent))
        loud_delivery = _await_delivery(owner, _request(loud))
        assert silent_delivery.lifecycle is MediaSampleLifecycle.READY
        assert loud_delivery.lifecycle is MediaSampleLifecycle.READY
        assert silent_delivery.result.artifact.envelope(0, 8 * BUCKET) == (
            0.0,
            0.0,
        )
        low, high = loud_delivery.result.artifact.envelope(0, 8 * BUCKET)
        assert 0.49 < low <= 0.5
        assert 0.49 < high <= 0.5
    finally:
        _close(owner)


def test_negative_transient_survives_single_sided_peak(tmp_path: Path) -> None:
    samples = [0.0] * (BUCKET * 2)
    samples[100] = -0.9
    identity = _identity(_write_wav(tmp_path / "transient.wav", (tuple(samples),)))
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        artifact = delivery.result.artifact
        low, high = artifact.envelope(0, BUCKET)
        # A negative-only transient must remain visible: the single-sided peak
        # is max(|min|, |max|), never a clipped positive half.
        assert low < -0.85
        assert high == 0.0
        assert max(abs(low), abs(high)) > 0.85
        assert artifact.envelope(BUCKET, 2 * BUCKET) == (0.0, 0.0)
    finally:
        _close(owner)


def test_phase_inverted_stereo_never_cancels_to_silence(tmp_path: Path) -> None:
    count = BUCKET * 4
    left = tuple(0.5 for _ in range(count))
    right = tuple(-0.5 for _ in range(count))
    identity = _identity(
        _write_wav(tmp_path / "phase.wav", (left, right)),
    )
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        artifact = delivery.result.artifact
        assert artifact.channel_count == 2
        # Channels are stored separately and reduced with min/max, never summed
        # or averaged: a phase-inverted pair keeps its real energy.
        assert artifact.envelope(0, 4 * BUCKET)[0] < -0.45
        assert artifact.envelope(0, 4 * BUCKET)[1] > 0.45
        assert max(
            abs(artifact.envelope(0, 4 * BUCKET)[0]),
            abs(artifact.envelope(0, 4 * BUCKET)[1]),
        ) > 0.45
    finally:
        _close(owner)


def test_asymmetric_window_keeps_true_min_and_max(tmp_path: Path) -> None:
    samples = [0.8] * (BUCKET // 2) + [-0.1] * (BUCKET // 2)
    identity = _identity(_write_wav(tmp_path / "asym.wav", (tuple(samples),)))
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        low, high = delivery.result.artifact.envelope(0, BUCKET)
        assert low < -0.09
        assert high > 0.79
        # The two-sided envelope is not forced to mirror symmetry.
        assert (high + low) > 0.5
    finally:
        _close(owner)


def test_chunk_offset_matches_independent_window(tmp_path: Path) -> None:
    samples = [0.0] * (BUCKET * 20)
    samples[BUCKET * 5 + 3] = -0.75
    path = _write_wav(tmp_path / "offset.wav", (tuple(samples),))
    whole = _identity(path, bucket_count=CHUNK)
    offset = _identity(path, first_bucket=5, bucket_count=2)
    owner = TimelineWaveformOwner()
    try:
        whole_delivery = _await_delivery(owner, _request(whole))
        offset_delivery = _await_delivery(owner, _request(offset))
        assert offset_delivery.lifecycle is MediaSampleLifecycle.READY
        direct = whole_delivery.result.artifact.envelope(
            5 * BUCKET,
            7 * BUCKET,
        )
        assert (
            offset_delivery.result.artifact.envelope(0, 2 * BUCKET)
            == direct
        )
        assert direct[0] < -0.7
    finally:
        _close(owner)


def test_zoom_aggregation_never_loses_a_spike(tmp_path: Path) -> None:
    samples = [0.0] * (BUCKET * 8)
    samples[BUCKET * 4 + 10] = 0.95
    identity = _identity(_write_wav(tmp_path / "spike.wav", (tuple(samples),)))
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        artifact = delivery.result.artifact
        # Aggregating a superset of buckets must return the contained spike; a
        # coarser zoom can add detail but never hide an existing peak.
        assert artifact.envelope(4 * BUCKET, 5 * BUCKET)[1] > 0.94
        assert artifact.envelope(0, 8 * BUCKET)[1] > 0.94
        assert artifact.envelope(0, 4 * BUCKET)[1] == 0.0
    finally:
        _close(owner)


def test_repeated_identity_reuses_cache_without_redecoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from movix.media.timeline_waveform import WaveformPeakDecoder

    calls = {"count": 0}
    original = WaveformPeakDecoder.decode_chunk

    def counting(self, identity):
        calls["count"] += 1
        return original(self, identity)

    monkeypatch.setattr(WaveformPeakDecoder, "decode_chunk", counting)
    identity = _identity(_write_wav(tmp_path / "cache.wav", ((0.4,) * (BUCKET * 4),)))
    owner = TimelineWaveformOwner()
    try:
        first = _await_delivery(owner, _request(identity))
        second = _await_delivery(owner, _request(identity))
        assert first.lifecycle is MediaSampleLifecycle.READY
        assert second.lifecycle is MediaSampleLifecycle.READY
        assert first.result.artifact is second.result.artifact
        assert calls["count"] == 1
        assert owner.cache_size == 1
    finally:
        _close(owner)


def test_revision_change_invalidates_cached_peaks(tmp_path: Path) -> None:
    path = _write_wav(tmp_path / "revision.wav", ((0.3,) * (BUCKET * 4),))
    identity = _identity(path)
    owner = TimelineWaveformOwner()
    try:
        first = _await_delivery(owner, _request(identity))
        assert first.lifecycle is MediaSampleLifecycle.READY
        # Rewrite the file so its size/mtime no longer matches the accepted
        # observation; the old pixels may never be served as current evidence.
        _write_wav(path, ((0.5,) * (BUCKET * 8),))
        second = _await_delivery(owner, _request(identity))
        assert second.lifecycle is MediaSampleLifecycle.FAILED
        assert second.result.state is MediaSampleState.CHANGED
    finally:
        _close(owner)


def test_missing_file_reports_offline_not_silence(tmp_path: Path) -> None:
    path = _write_wav(tmp_path / "gone.wav", ((0.2,) * (BUCKET * 2),))
    identity = _identity(path)
    path.unlink()
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        assert delivery.lifecycle is MediaSampleLifecycle.FAILED
        assert delivery.result.state is MediaSampleState.OFFLINE
        assert delivery.result.artifact is None
    finally:
        _close(owner)


def test_subscriber_cancel_never_delivers_ready(tmp_path: Path) -> None:
    identity = _identity(_write_wav(tmp_path / "cancel.wav", ((0.2,) * (BUCKET * 4),)))
    owner = TimelineWaveformOwner()
    try:
        deliveries: list[object] = []
        subscription = owner.subscribe(_request(identity), deliveries.append)
        owner.mark_stale(subscription)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            time.sleep(0.01)
            assert all(
                delivery.lifecycle is not MediaSampleLifecycle.READY
                for delivery in deliveries
            )
    finally:
        _close(owner)


def test_backpressure_is_retryable_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from threading import Event

    from movix.media.timeline_waveform import WaveformPeakDecoder

    release = Event()
    original = WaveformPeakDecoder.decode_chunk

    def blocking(self, identity):
        assert release.wait(10.0)
        return original(self, identity)

    monkeypatch.setattr(WaveformPeakDecoder, "decode_chunk", blocking)
    first = _identity(_write_wav(tmp_path / "a.wav", ((0.2,) * (BUCKET * 2),)))
    second = _identity(_write_wav(tmp_path / "b.wav", ((0.3,) * (BUCKET * 2),)))
    owner = TimelineWaveformOwner(max_workers=1, max_pending_works=1)
    try:
        owner.subscribe(_request(first), lambda delivery: None)
        capacity: list[int] = []
        owner.add_capacity_listener(lambda: capacity.append(1))
        refused = _await_delivery(owner, _request(second))
        assert refused.lifecycle is MediaSampleLifecycle.FAILED
        assert refused.result.failure_code == "media_waveform_queue_full"
        assert refused.result.state is MediaSampleState.UNSUPPORTED
        release.set()
        assert _await_delivery(owner, _request(first)).lifecycle is (
            MediaSampleLifecycle.READY
        )
        # Capacity release wakes the still-valid request without user action.
        deadline = time.monotonic() + 5.0
        while not capacity and time.monotonic() < deadline:
            time.sleep(0.01)
        assert capacity
    finally:
        release.set()
        _close(owner)


def test_internal_gap_is_never_inferred_as_full_coverage(
    tmp_path: Path,
) -> None:
    sample_count = 3 * BUCKET
    values = [0.0] * sample_count
    present = [False] * sample_count
    for index in range(BUCKET):
        values[index] = 0.5
        present[index] = True
    for index in range(2 * BUCKET, 3 * BUCKET):
        values[index] = -0.75
        present[index] = True
    path = _write_wav(tmp_path / "coverage.wav", ((0.2,) * sample_count,))
    artifact = _artifact_with_sample_coverage(path, values, present)
    assert artifact.covers(0, BUCKET) is True
    assert artifact.covers(BUCKET, 2 * BUCKET) is False
    assert artifact.envelope(0, BUCKET) == (0.5, 0.5)
    assert artifact.envelope(2 * BUCKET, 3 * BUCKET) == (-0.75, -0.75)
    # The last covered bucket must not stand in for the earlier hole, and a
    # window that merely touches the hole must not be silently shortened.
    assert artifact.envelope(0, 3 * BUCKET) is None
    assert artifact.envelope(BUCKET, 2 * BUCKET) is None
    assert artifact.envelope(BUCKET + 5, BUCKET + 10) is None
    assert artifact.envelope(BUCKET - 1, BUCKET + 1) is None


def test_missing_pts_is_recorded_as_a_gap_not_silence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import timeline_waveform as waveform_module

    calls = {"count": 0}
    original = waveform_module._frame_presentation_time

    def dropping(frame):
        calls["count"] += 1
        if calls["count"] == 2:
            return None
        return original(frame)

    monkeypatch.setattr(waveform_module, "_frame_presentation_time", dropping)
    samples = [0.25] * (BUCKET * 64)
    identity = _identity(
        _write_wav(tmp_path / "pts-gap.wav", (tuple(samples),)),
    )
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        assert delivery.lifecycle is MediaSampleLifecycle.READY
        artifact = delivery.result.artifact
        assert calls["count"] >= 2
        decoded_samples = BUCKET * 64
        # Dropping one decoded frame leaves a real hole that must never be
        # flattened to silence, whatever the decoder's frame size is.
        first_gap = next(
            index
            for index in range(decoded_samples)
            if not artifact.covers(index, index + 1)
        )
        assert 0 < first_gap < decoded_samples
        assert artifact.envelope(0, first_gap) is not None
        assert artifact.envelope(first_gap, first_gap + 1) is None
        assert artifact.covers(0, first_gap) is True
        assert artifact.covers(0, decoded_samples) is False
        assert 0 < artifact.covered_sample_count < decoded_samples
    finally:
        _close(owner)


def test_short_file_coverage_is_explicit_and_not_inferred(
    tmp_path: Path,
) -> None:
    # Only the first base bucket has real samples; a three-bucket request must
    # not treat the missing two as silence.
    identity = _identity(
        _write_wav(tmp_path / "short.wav", ((0.25,) * BUCKET,)),
        bucket_count=3,
    )
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        assert delivery.lifecycle is MediaSampleLifecycle.READY
        artifact = delivery.result.artifact
        assert artifact.covers(0, BUCKET) is True
        assert artifact.envelope(0, BUCKET) == (0.25, 0.25)
        assert artifact.covers(BUCKET, 2 * BUCKET) is False
        assert artifact.envelope(0, 3 * BUCKET) is None
        assert artifact.envelope(BUCKET, 2 * BUCKET) is None
    finally:
        _close(owner)


def test_silence_and_missing_data_are_strictly_distinct(
    tmp_path: Path,
) -> None:
    # A covered silence bucket is a real (0, 0); an uncovered bucket is None.
    identity = _identity(
        _write_wav(tmp_path / "silence.wav", ((0.0,) * (BUCKET * 3),)),
        bucket_count=4,
    )
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        artifact = delivery.result.artifact
        assert artifact.envelope(0, 3 * BUCKET) == (0.0, 0.0)
        assert artifact.envelope(3 * BUCKET, 4 * BUCKET) is None
    finally:
        _close(owner)


def test_reported_sample_99_spike_does_not_leak_into_100_200(
    tmp_path: Path,
) -> None:
    values = [0.0] * (BUCKET * 3)
    values[99] = 0.9
    path = tmp_path / "spike99.wav"
    expected = _write_and_read(path, values)
    identity = _identity(path)
    owner = TimelineWaveformOwner()
    try:
        artifact = _await_delivery(
            owner,
            _request(identity),
        ).result.artifact
        # The requested silent window must not inherit the sample just before
        # it; the spike itself must still be visible in its own 1-sample window.
        assert artifact.envelope(100, 200) == (0.0, 0.0)
        assert artifact.envelope(0, 99) == (0.0, 0.0)
        low, high = artifact.envelope(99, 100)
        assert low == pytest.approx(max(expected[99:100]), abs=1e-6)
        assert high == pytest.approx(max(expected[99:100]), abs=1e-6)
    finally:
        _close(owner)


def test_reported_partial_head_coverage_is_not_full_window(
    tmp_path: Path,
) -> None:
    path = tmp_path / "head.wav"
    expected = _write_and_read(path, [0.25])
    identity = _identity(path, bucket_count=1)
    owner = TimelineWaveformOwner()
    try:
        artifact = _await_delivery(
            owner,
            _request(identity),
        ).result.artifact
        # Only sample 0 exists, so a window that asks for samples 1..15 is not
        # covered and must not be answered with sample 0's value.
        assert artifact.covers(1, 16) is False
        assert artifact.envelope(1, 16) is None
        assert artifact.covers(0, 1) is True
        low, high = artifact.envelope(0, 1)
        assert low == pytest.approx(expected[0], abs=1e-6)
        assert high == pytest.approx(expected[0], abs=1e-6)
    finally:
        _close(owner)


def test_in_bucket_gap_and_eof_are_not_covered(tmp_path: Path) -> None:
    sample_count = BUCKET * 2
    values = [0.3] * 200
    present = [True] * 200 + [False] * (sample_count - 200)
    for index in range(100, 120):
        present[index] = False
    path = _write_wav(tmp_path / "hole.wav", ((0.3,) * sample_count,))
    artifact = _artifact_with_sample_coverage(
        path,
        values,
        present,
        bucket_count=2,
    )
    assert artifact.covers(0, 100) is True
    assert artifact.envelope(0, 100) == pytest.approx((0.3, 0.3), abs=1e-6)
    # A hole inside a bucket is a real gap, not a short window.
    assert artifact.covers(100, 120) is False
    assert artifact.envelope(100, 120) is None
    assert artifact.envelope(100, 101) is None
    assert artifact.envelope(0, 200) is None
    assert artifact.envelope(119, 121) is None
    # EOF: samples past 200 are absent even inside the same bucket.
    assert artifact.covers(199, 200) is True
    assert artifact.covers(200, 201) is False
    assert artifact.envelope(200, 201) is None
    assert artifact.covered_sample_count == 180


def _exact_fixture(polarity: str) -> list[float]:
    values: list[float] = []
    for index in range(BUCKET * 2):
        ripple = ((index * 7) % 40) / 1000.0
        if polarity == "positive":
            values.append(0.05 + ripple)
        elif polarity == "negative":
            values.append(-0.05 - ripple)
        else:
            values.append(ripple - 0.02)
    for position in (
        0,
        15,
        16,
        31,
        99,
        100,
        111,
        112,
        127,
        128,
        255,
        256,
        270,
        271,
    ):
        if polarity == "positive":
            values[position] = 0.9
        elif polarity == "negative":
            values[position] = -0.9
        else:
            values[position] = 0.9 if position % 2 == 0 else -0.9
    return values


@pytest.mark.parametrize("polarity", ["mixed", "positive", "negative"])
@pytest.mark.parametrize(
    "window",
    [
        (0, 1),
        (0, 16),
        (0, 17),
        (1, 16),
        (7, 23),
        (15, 16),
        (16, 32),
        (99, 100),
        (99, 200),
        (100, 200),
        (111, 112),
        (112, 128),
        (255, 256),
        (256, 257),
        (200, 300),
        (0, 512),
        (16, 496),
        (271, 272),
    ],
)
def test_envelope_matches_exact_sample_slice(
    tmp_path: Path,
    window: tuple[int, int],
    polarity: str,
) -> None:
    path = tmp_path / f"exact-{polarity}.wav"
    expected = _write_and_read(path, _exact_fixture(polarity))
    identity = _identity(path)
    owner = TimelineWaveformOwner()
    start, end = window
    try:
        artifact = _await_delivery(
            owner,
            _request(identity),
        ).result.artifact
        assert artifact.covers(start, end) is True
        low, high = artifact.envelope(start, end)
        assert low == pytest.approx(min(expected[start:end]), abs=1e-6)
        assert high == pytest.approx(max(expected[start:end]), abs=1e-6)
    finally:
        _close(owner)


class _ControlledFrame:
    """A decoded frame stand-in with a controlled PTS and channel values."""

    __slots__ = ("start", "samples", "channels")

    def __init__(
        self,
        start: int,
        samples: int,
        channels: tuple[array, ...],
    ) -> None:
        self.start = start
        self.samples = samples
        self.channels = channels


class _ControlledContainer:
    def __init__(self, frames: list[_ControlledFrame]) -> None:
        self._frames = frames

    def seek(self, *args: object, **kwargs: object) -> None:
        return None

    def decode(self, stream: object):
        return iter(self._frames)

    def close(self) -> None:
        return None


class _ControlledStream:
    time_base = Fraction(1, RATE)
    start_time = 0


def _decode_controlled_frames(
    tmp_path: Path,
    frames: list[_ControlledFrame],
    monkeypatch: pytest.MonkeyPatch,
    *,
    name: str = "controlled",
) -> TimelineWaveformChunkArtifact:
    """Decode controlled frames through the real ``decode_chunk`` boundary."""

    from movix.media import timeline_waveform as waveform_module
    from movix.media.timeline_waveform import WaveformPeakDecoder

    path = _write_wav(tmp_path / f"{name}.wav", ((0.1,) * BUCKET,))
    identity = _identity(path, bucket_count=1)
    decoder = WaveformPeakDecoder(
        identity.source,
        Event(),
    )
    original_container = decoder._container
    monkeypatch.setattr(
        waveform_module,
        "_frame_presentation_time",
        lambda frame: Fraction(frame.start, RATE),
    )
    monkeypatch.setattr(
        waveform_module,
        "_frame_channel_values",
        lambda frame: frame.channels,
    )
    try:
        decoder._container = _ControlledContainer(frames)
        decoder._stream = _ControlledStream()
        return decoder.decode_chunk(identity)
    finally:
        if original_container is not None:
            original_container.close()


def test_fully_duplicate_frames_do_not_forge_full_coverage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values = array("f", [0.25] * 128)
    artifact = _decode_controlled_frames(
        tmp_path,
        [
            _ControlledFrame(0, 128, (values,)),
            _ControlledFrame(0, 128, (array("f", [0.25] * 128),)),
        ],
        monkeypatch,
    )
    # Both frames write [0, 128), but only 128 unique positions exist.
    assert artifact.covered_sample_count == 128
    assert artifact.covers(0, 128) is True
    assert artifact.covers(0, 256) is False
    assert artifact.envelope(0, 256) is None
    assert artifact.covers(128, 256) is False


def test_partial_overlap_with_gap_uses_unique_positions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = _decode_controlled_frames(
        tmp_path,
        [
            _ControlledFrame(0, 128, (array("f", [0.5] * 128),)),
            _ControlledFrame(64, 128, (array("f", [0.5] * 128),)),
        ],
        monkeypatch,
    )
    # The union is [0, 192); [192, 256) is a real gap.
    assert artifact.covered_sample_count == 192
    assert artifact.covers(0, 192) is True
    assert artifact.covers(0, 256) is False
    assert artifact.covers(192, 256) is False


def test_overlap_that_completes_coverage_is_fully_covered(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact = _decode_controlled_frames(
        tmp_path,
        [
            _ControlledFrame(0, 128, (array("f", [0.5] * 128),)),
            _ControlledFrame(64, 192, (array("f", [0.25] * 192),)),
        ],
        monkeypatch,
    )
    assert artifact.covered_sample_count == 256
    assert artifact.covers(0, 256) is True
    low, high = artifact.envelope(0, 256)
    assert low == pytest.approx(0.25, abs=1e-6)
    assert high == pytest.approx(0.5, abs=1e-6)
    # The later overlapping frame's value wins deterministically.
    assert artifact.envelope(96, 97) == pytest.approx((0.25, 0.25), abs=1e-6)


def test_coverage_is_monotone_under_sub_windows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    complete = _decode_controlled_frames(
        tmp_path,
        [
            _ControlledFrame(0, 128, (array("f", [0.5] * 128),)),
            _ControlledFrame(64, 192, (array("f", [0.25] * 192),)),
        ],
        monkeypatch,
        name="monotone-complete",
    )
    assert complete.covers(0, 256) is True
    for start in range(0, 256, 32):
        for end in range(start + 1, 257, 32):
            assert complete.covers(start, end) is True
    partial = _decode_controlled_frames(
        tmp_path,
        [
            _ControlledFrame(0, 128, (array("f", [0.5] * 128),)),
            _ControlledFrame(64, 128, (array("f", [0.5] * 128),)),
        ],
        monkeypatch,
        name="monotone-partial",
    )
    assert partial.covers(0, 192) is True
    assert partial.covers(64, 256) is False


def test_real_encoded_fixture_decodes_finite_peaks() -> None:
    path = (MEDIA_ROOT / "av_sync_preview.mp4").resolve()
    identity = _identity(path, container_stream_index=1)
    owner = TimelineWaveformOwner()
    try:
        delivery = _await_delivery(owner, _request(identity))
        assert delivery.lifecycle is MediaSampleLifecycle.READY
        artifact = delivery.result.artifact
        assert artifact.channel_count >= 1
        assert artifact.covered_sample_count > 0
        first = next(
            index
            for index in range(artifact.sample_count)
            if artifact.covers(index, index + 1)
        )
        low, high = artifact.envelope(first, first + 1)
        assert math.isfinite(low) and math.isfinite(high)
        assert low <= high
        assert low >= -1.5 and high <= 1.5
    finally:
        _close(owner)
