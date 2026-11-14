"""Focused regressions for the Timeline waveform forward decode cursor.

``WaveformPeakDecoder.decode_chunk`` used to seek the container for every chunk.
It now keeps one forward demux cursor inside a run of ascending chunk requests,
hands the single frame that crosses a window end to the next request, and falls
back to an exact seek whenever the cursor cannot serve the request.

These tests prove the properties that matter, with two doubles:

* **real encoded media** (``av_sync_preview.mp4``, 48 kHz, 32 s) for "the
  cursor path returns exactly what the independent seek path returns";
* a **controlled demuxer** whose frames, seek positions and cursor are fully
  explicit, so straddling windows, backward jumps, far jumps and interruptions
  are deterministic instead of codec-dependent.
"""

from __future__ import annotations

from array import array
from fractions import Fraction
import importlib.util
from pathlib import Path
from threading import Event

import pytest

from movix.media import WAVEFORM_CHUNK_SAMPLES
from movix.media._frame_sampling import SampleDecodeCancelled
from movix.media.errors import MediaError

from tests.media.test_timeline_waveform import (
    BUCKET,
    CHUNK,
    MEDIA_ROOT,
    RATE,
    _identity,
    _write_wav,
)


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is not installed; run python -m pip install -e \".[media]\"",
)


class _SeekCountingContainer:
    """Pass-through container that counts how often the decoder seeks."""

    def __init__(self, inner: object) -> None:
        self._inner = inner
        self.seek_count = 0
        self.seek_targets: list[object] = []

    def seek(self, timestamp: object, **kwargs: object) -> object:
        self.seek_count += 1
        self.seek_targets.append(timestamp)
        return self._inner.seek(timestamp, **kwargs)

    def decode(self, stream: object):
        return self._inner.decode(stream)

    def close(self) -> None:
        self._inner.close()


def _decoder_with_counting_seeks(identity):
    from movix.media.timeline_waveform import WaveformPeakDecoder

    decoder = WaveformPeakDecoder(identity.source, Event())
    counter = _SeekCountingContainer(decoder._container)
    decoder._container = counter
    return decoder, counter


def _decode_run(identities, *, shared: bool):
    """Decode one run of chunks; ``shared`` keeps one decoder (the cursor)."""

    artifacts = []
    decoders = []
    counters = []
    try:
        current = None
        for identity in identities:
            if current is None:
                current, counter = _decoder_with_counting_seeks(identity)
                decoders.append(current)
                counters.append(counter)
            artifacts.append(current.decode_chunk(identity))
            if not shared:
                current.close()
                current = None
    finally:
        for decoder in decoders:
            decoder.close()
    return artifacts, sum(counter.seek_count for counter in counters)


def _consecutive_identities(path: Path, *, count: int, stream_index: int = 0):
    return [
        _identity(
            path,
            stream_index,
            first_bucket=index * CHUNK,
            bucket_count=CHUNK,
        )
        for index in range(count)
    ]


def test_sequential_chunks_match_independent_decodes_on_real_media() -> None:
    """One decoder over three real chunks equals three independent seeks."""

    path = MEDIA_ROOT / "av_sync_preview.mp4"
    identities = _consecutive_identities(path, count=3, stream_index=1)

    sequential, sequential_seeks = _decode_run(identities, shared=True)
    independent, independent_seeks = _decode_run(identities, shared=False)

    assert sequential == independent
    # The real fixture's 1024-sample audio frames land exactly on the 65536
    # sample chunk grid, so the ascending run never has to re-seek.
    assert sequential_seeks == 1
    assert independent_seeks == len(identities)


def test_gapped_forward_chunk_keeps_the_cursor_without_losing_samples() -> None:
    """A neighbouring chunk after a skipped one still continues forward."""

    from movix.media.timeline_waveform import WaveformPeakDecoder

    path = MEDIA_ROOT / "av_sync_preview.mp4"
    identities = _consecutive_identities(path, count=4, stream_index=1)
    first_identity, gap_identity = identities[0], identities[2]

    decoder, counter = _decoder_with_counting_seeks(first_identity)
    try:
        first = decoder.decode_chunk(first_identity)
        skipped = decoder.decode_chunk(gap_identity)
    finally:
        decoder.close()

    assert counter.seek_count == 1
    fresh = WaveformPeakDecoder(gap_identity.source, Event())
    try:
        direct = fresh.decode_chunk(gap_identity)
    finally:
        fresh.close()
    assert skipped == direct
    assert first.identity == first_identity


class _Frame:
    """One controlled decoded frame with an exact start and constant values."""

    __slots__ = ("start", "samples", "channels")

    def __init__(self, start: int, samples: int, channels: tuple[array, ...]) -> None:
        self.start = start
        self.samples = samples
        self.channels = channels


class _ControlledStream:
    time_base = Fraction(1, RATE)
    start_time = 0


class _SeekingContainer:
    """Controlled demuxer with a real cursor: seek moves it, decode advances it."""

    def __init__(self, frames: list[_Frame]) -> None:
        self._frames = frames
        self._index = 0
        self.seek_targets: list[int] = []

    def seek(self, timestamp: object, **kwargs: object) -> None:
        del kwargs
        target = int(timestamp)
        self.seek_targets.append(target)
        position = 0
        for index, frame in enumerate(self._frames):
            if frame.start <= target:
                position = index
            else:
                break
        self._index = position

    def decode(self, stream: object):
        del stream
        while self._index < len(self._frames):
            frame = self._frames[self._index]
            self._index += 1
            yield frame

    def close(self) -> None:
        return None


def _controlled_frames(
    *,
    count: int,
    size: int,
    first_start: int,
) -> list[_Frame]:
    """Frames with a distinct constant value, so a lost sample changes a bucket."""

    frames = []
    for index in range(count):
        value = ((index * 37) % 199 - 99) / 100.0
        frames.append(
            _Frame(
                first_start + index * size,
                size,
                (array("f", [value]) * size,),
            )
        )
    return frames


def _write_fixture_wav(tmp_path: Path, name: str) -> Path:
    """Write the one audio file a controlled test derives its identity from.

    It is written exactly once per test: rewriting it would change the media
    revision the identities are bound to, and the compared artifacts must share
    one identity.
    """

    return _write_wav(tmp_path / f"{name}.wav", ((0.1,) * BUCKET,))


def _controlled_decoder(
    path: Path,
    frames: list[_Frame],
    monkeypatch: pytest.MonkeyPatch,
    *,
    cancel_event: Event | None = None,
):
    from movix.media import timeline_waveform as waveform_module
    from movix.media.timeline_waveform import WaveformPeakDecoder

    identity = _identity(path, bucket_count=CHUNK)
    decoder = WaveformPeakDecoder(identity.source, cancel_event or Event())
    container = _SeekingContainer(frames)
    decoder._container = container
    decoder._stream = _ControlledStream()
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
    return decoder, container


def _identity_at(path: Path, *, chunk_index: int):
    return _identity(path, first_bucket=chunk_index * CHUNK, bucket_count=CHUNK)


def _independent_artifact(
    path: Path,
    frames: list[_Frame],
    monkeypatch: pytest.MonkeyPatch,
    *,
    chunk_index: int,
):
    """Decode one chunk on a fresh decoder: the exact seek path, no cursor."""

    decoder, _container = _controlled_decoder(path, frames, monkeypatch)
    try:
        return decoder.decode_chunk(_identity_at(path, chunk_index=chunk_index))
    finally:
        decoder.close()


def _restore_channel_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import timeline_waveform as waveform_module

    monkeypatch.setattr(
        waveform_module,
        "_frame_channel_values",
        lambda frame: frame.channels,
    )


def test_aligned_continuation_reuses_the_cursor_and_matches_independent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Aligned chunks: one seek, the look-ahead frame carries the boundary."""

    frames = _controlled_frames(count=240, size=1024, first_start=0)
    path = _write_fixture_wav(tmp_path, "aligned")
    decoder, container = _controlled_decoder(path, frames, monkeypatch)
    try:
        scanned = [
            decoder.decode_chunk(_identity_at(path, chunk_index=index))
            for index in range(3)
        ]
    finally:
        decoder.close()

    assert len(container.seek_targets) == 1
    for chunk_index, artifact in enumerate(scanned):
        direct = _independent_artifact(
            path, frames, monkeypatch, chunk_index=chunk_index
        )
        assert artifact == direct


def test_straddling_frame_falls_back_to_a_seek_without_losing_samples(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A window end inside a frame is re-read exactly, never approximated."""

    frames = _controlled_frames(count=240, size=1024, first_start=300)
    path = _write_fixture_wav(tmp_path, "straddle")
    decoder, container = _controlled_decoder(path, frames, monkeypatch)
    try:
        first = decoder.decode_chunk(_identity_at(path, chunk_index=0))
        second = decoder.decode_chunk(_identity_at(path, chunk_index=1))
    finally:
        decoder.close()

    # The straddling frame's tail belongs to the next window, and the cursor
    # already consumed it: the decoder must seek rather than lose samples.
    assert len(container.seek_targets) == 2
    for chunk_index, artifact in ((0, first), (1, second)):
        direct = _independent_artifact(
            path, frames, monkeypatch, chunk_index=chunk_index
        )
        assert artifact == direct


def test_backward_chunk_reseeks_and_still_matches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frames = _controlled_frames(count=240, size=1024, first_start=0)
    path = _write_fixture_wav(tmp_path, "backward")
    decoder, container = _controlled_decoder(path, frames, monkeypatch)
    try:
        late = decoder.decode_chunk(_identity_at(path, chunk_index=2))
        early = decoder.decode_chunk(_identity_at(path, chunk_index=0))
    finally:
        decoder.close()

    assert len(container.seek_targets) == 2
    assert early == _independent_artifact(
        path, frames, monkeypatch, chunk_index=0
    )
    assert late == _independent_artifact(
        path, frames, monkeypatch, chunk_index=2
    )


def test_far_forward_jump_reseeks_instead_of_reading_through(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A jump beyond the skip budget seeks instead of demuxing the whole gap."""

    from movix.media import timeline_waveform as waveform_module

    frames = _controlled_frames(count=1_600, size=1024, first_start=0)
    # The skip budget is expressed in source samples, one chunk in buckets.
    budget_chunks = (
        waveform_module._MAX_FORWARD_SKIP_SAMPLES // WAVEFORM_CHUNK_SAMPLES
    )
    assert budget_chunks >= 1
    far_index = 1 + budget_chunks + 2

    path = _write_fixture_wav(tmp_path, "far")
    decoder, container = _controlled_decoder(path, frames, monkeypatch)
    try:
        decoder.decode_chunk(_identity_at(path, chunk_index=0))
        far = decoder.decode_chunk(_identity_at(path, chunk_index=far_index))
    finally:
        decoder.close()

    assert len(container.seek_targets) == 2
    assert far == _independent_artifact(
        path, frames, monkeypatch, chunk_index=far_index
    )


def test_cancelled_chunk_invalidates_the_cursor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled read abandons the cursor; the retry seeks and is correct."""

    from movix.media import timeline_waveform as waveform_module

    frames = _controlled_frames(count=240, size=1024, first_start=0)
    cancel_event = Event()
    calls = {"channel": 0}

    def channels(frame: _Frame):
        calls["channel"] += 1
        if calls["channel"] == 2:
            cancel_event.set()
        return frame.channels

    path = _write_fixture_wav(tmp_path, "cancel")
    decoder, container = _controlled_decoder(
        path, frames, monkeypatch, cancel_event=cancel_event
    )
    monkeypatch.setattr(waveform_module, "_frame_channel_values", channels)
    try:
        with pytest.raises(SampleDecodeCancelled):
            decoder.decode_chunk(_identity_at(path, chunk_index=0))
        assert container.seek_targets == [0]

        # A later request must not resume from the abandoned position.
        cancel_event.clear()
        _restore_channel_values(monkeypatch)
        retried = decoder.decode_chunk(_identity_at(path, chunk_index=0))
    finally:
        decoder.close()

    assert len(container.seek_targets) == 2
    assert retried == _independent_artifact(
        path, frames, monkeypatch, chunk_index=0
    )


def test_failed_decode_invalidates_the_cursor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A decode failure also abandons the cursor instead of trusting it."""

    from movix.media import timeline_waveform as waveform_module

    frames = _controlled_frames(count=240, size=1024, first_start=0)

    def boom(frame: _Frame):
        raise RuntimeError("injected decode failure")

    path = _write_fixture_wav(tmp_path, "failed")
    decoder, container = _controlled_decoder(path, frames, monkeypatch)
    monkeypatch.setattr(waveform_module, "_frame_channel_values", boom)
    try:
        with pytest.raises(MediaError) as failure:
            decoder.decode_chunk(_identity_at(path, chunk_index=0))
        assert failure.value.code == "media_decode_failed"

        _restore_channel_values(monkeypatch)
        retried = decoder.decode_chunk(_identity_at(path, chunk_index=0))
    finally:
        decoder.close()

    assert len(container.seek_targets) == 2
    assert retried == _independent_artifact(
        path, frames, monkeypatch, chunk_index=0
    )
