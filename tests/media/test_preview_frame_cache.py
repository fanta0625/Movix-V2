"""Revision-bound, bounded GOP frame cache for the Preview decode owner.

The cache stops a scrub that returns to an already decoded region from paying
for the same long-GOP seek again. Every assertion here is about exact pixels
and exact identities: a hit may only answer the same source identity, media
revision, stream binding, presentation PTS, raster scale and decoder
implementation version as the request that produced it.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time
from movix.media import (
    PREVIEW_DECODER_IMPLEMENTATION_VERSION,
    DecodedVideoFrame,
    PreviewFrameCache,
    PreviewFrameCacheKey,
    PreviewVideoSource,
    open_preview_video_session,
)

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"

native_required = pytest.mark.skipif(
    not (PYAV_AVAILABLE and NATIVE_AVAILABLE),
    reason="native Preview session or PyAV is not available",
)


def _frame(index: int, *, width: int = 2, height: int = 2) -> DecodedVideoFrame:
    line_size = width * 3
    payload = bytes([index % 256]) * (line_size * height)
    return DecodedVideoFrame(
        presentation_time=Time.seconds(Fraction(index, 25)),
        width=width,
        height=height,
        line_size=line_size,
        payload=payload,
    )


def _binding() -> ContainerStreamBinding:
    return ContainerStreamBinding(0, StreamKind.VIDEO)


def _key(
    *,
    source: str = "C:/media/clip.mp4",
    revision: str = "rev-a",
    index: int = 0,
    raster_scale: Fraction = Fraction(1),
    decoder_version: int = PREVIEW_DECODER_IMPLEMENTATION_VERSION,
) -> PreviewFrameCacheKey:
    return PreviewFrameCacheKey(
        source_identity=source,
        media_revision=revision,
        binding=_binding(),
        presentation_time=Time.seconds(Fraction(index, 25)),
        raster_scale=raster_scale,
        decoder_version=decoder_version,
    )


def _cache(**kwargs: int) -> PreviewFrameCache:
    cache = PreviewFrameCache(**kwargs)
    cache.declare_source("C:/media/clip.mp4", "rev-a")
    return cache


def test_exact_identity_hit_returns_the_same_frame() -> None:
    cache = _cache()
    key = _key()
    frame = _frame(0)
    assert cache.store(key, frame, generation=1) is True
    assert cache.lookup(key, generation=2) is frame
    stats = cache.stats()
    assert stats.hits == 1
    assert stats.frames == 1


def test_any_differing_key_field_is_a_miss() -> None:
    cache = _cache()
    frame = _frame(0)
    assert cache.store(_key(), frame, generation=1) is True
    for variant in (
        _key(index=1),
        _key(revision="rev-b"),
        _key(raster_scale=Fraction(1, 2)),
        _key(decoder_version=PREVIEW_DECODER_IMPLEMENTATION_VERSION + 1),
        _key(source="C:/media/other.mp4"),
    ):
        assert cache.lookup(variant, generation=1) is None
    # The declared source kept its entry; unknown sources never answer at all.
    assert cache.lookup(_key(), generation=1) is frame


def test_revision_change_invalidates_every_frame_of_that_source() -> None:
    cache = _cache()
    cache.store(_key(index=0), _frame(0), generation=1)
    cache.store(_key(index=1), _frame(1), generation=1)
    assert cache.frame_count == 2
    cache.declare_source("C:/media/clip.mp4", "rev-b")
    assert cache.frame_count == 0
    assert cache.byte_size == 0
    assert cache.lookup(_key(index=0, revision="rev-a"), generation=1) is None
    assert cache.lookup(_key(index=0, revision="rev-b"), generation=1) is None
    assert cache.stats().revision_invalidations == 1
    # New pixels for the new revision are accepted and served; the stale
    # revision's pixels never answer for the new one.
    cache.store(_key(index=0, revision="rev-b"), _frame(9), generation=2)
    served = cache.lookup(_key(index=0, revision="rev-b"), generation=2)
    assert served is not None
    assert served.payload == _frame(9).payload


def test_a_frame_from_an_older_generation_cannot_overwrite_a_newer_demand() -> None:
    cache = _cache()
    cache.declare_generation("C:/media/clip.mp4", 5)
    key = _key()
    assert cache.store(key, _frame(1), generation=2) is False
    assert cache.lookup(key, generation=5) is None
    assert cache.stats().stale_generation_drops == 1
    assert cache.store(key, _frame(2), generation=5) is True
    served = cache.lookup(key, generation=5)
    assert served is not None
    # The served pixels belong to the accepted generation's frame.
    assert served.payload == _frame(2).payload


def test_global_byte_budget_evicts_least_recently_used_frames() -> None:
    frame = _frame(0, width=4, height=4)
    byte_size = len(frame.payload)
    cache = _cache(max_bytes=byte_size * 2 + 1, max_frames_per_source=16)
    keys = [_key(index=index) for index in range(3)]
    for index, key in enumerate(keys):
        assert cache.store(key, _frame(index, width=4, height=4), generation=1)
    assert cache.byte_size <= cache.max_bytes
    assert cache.frame_count == 2
    assert cache.lookup(keys[0], generation=1) is None
    assert cache.stats().evictions >= 1


def test_single_source_frame_cap_is_enforced() -> None:
    cache = _cache(max_bytes=10_000_000, max_frames_per_source=2)
    for index in range(4):
        assert cache.store(_key(index=index), _frame(index), generation=1)
    assert cache.frame_count == 2
    assert cache.lookup(_key(index=0), generation=1) is None
    assert cache.lookup(_key(index=3), generation=1) is not None


def test_closing_the_cache_releases_every_frame() -> None:
    cache = _cache()
    cache.store(_key(), _frame(0), generation=1)
    assert cache.frame_count == 1
    cache.close()
    assert cache.frame_count == 0
    assert cache.byte_size == 0
    assert cache.lookup(_key(), generation=1) is None


def test_oversized_frame_is_refused_instead_of_breaking_the_budget() -> None:
    cache = _cache(max_bytes=8)
    assert cache.store(_key(), _frame(0), generation=1) is False
    assert cache.byte_size == 0


def test_invalid_identities_are_rejected() -> None:
    with pytest.raises(ValueError):
        PreviewFrameCacheKey(
            source_identity="",
            media_revision="rev-a",
            binding=_binding(),
            presentation_time=Time.zero(),
            raster_scale=Fraction(1),
        )
    with pytest.raises(ValueError):
        PreviewFrameCacheKey(
            source_identity="C:/media/clip.mp4",
            media_revision="rev-a",
            binding=ContainerStreamBinding(0, StreamKind.AUDIO),
            presentation_time=Time.zero(),
            raster_scale=Fraction(1),
        )
    cache = _cache()
    key = _key()
    with pytest.raises(TypeError):
        cache.store(key, object(), generation=1)  # type: ignore[arg-type]


def _source() -> PreviewVideoSource:
    return PreviewVideoSource(
        MEDIA_ROOT / "preview_25fps.mp4",
        _binding(),
    )


@native_required
def test_cache_hit_answers_without_opening_a_decoder() -> None:
    cache = PreviewFrameCache()
    source = _source()
    identity = str(source.media_path)
    target = Time.seconds(Fraction(1, 5))

    producer = open_preview_video_session(
        source,
        frame_cache=cache,
        media_revision="rev-a",
    )
    try:
        original = producer.decode_at(target, generation=1)
        assert producer.seek_count >= 1
    finally:
        producer.close()

    consumer = open_preview_video_session(
        source,
        frame_cache=cache,
        media_revision="rev-a",
    )
    try:
        served = consumer.decode_at(target, generation=3)
        # No seek and no decode happened: the cached exact frame answered.
        assert consumer.seek_count == 0
        assert consumer.decoded_frame_count == 0
        assert served.payload == original.payload
        assert served.presentation_time == original.presentation_time
    finally:
        consumer.close()
    stats = cache.stats()
    assert stats.hits == 1
    assert cache.current_generation(identity) == 0


@native_required
def test_same_gop_requests_reuse_one_decoder_and_cross_gop_seeks_are_exact() -> None:
    cache = PreviewFrameCache()
    session = open_preview_video_session(
        _source(),
        frame_cache=cache,
        media_revision="rev-a",
    )
    try:
        # Forward within the same GOP: one open, sequential decode.
        forward = [
            session.decode_at(
                Time.seconds(Fraction(index, 25)),
                generation=1,
            ).presentation_time
            for index in range(5)
        ]
        seeks_after_forward = session.seek_count
        # Jump forward (cross GOP) and back again: each hold is a new seek,
        # and both land on an exact frame.
        later_target = Time.seconds(Fraction(3, 2))
        back_target = Time.seconds(Fraction(1, 5))
        later = session.decode_at(later_target, generation=2)
        back = session.decode_at(back_target, generation=3)
        assert session.seek_count > seeks_after_forward
        # The exact PTS semantics are preserved: the returned frame is the one
        # that covers the requested presentation time, never a "close" frame.
        for target, served in ((later_target, later), (back_target, back)):
            delta = target.to_fraction() - served.presentation_time.to_fraction()
            assert 0 <= delta < Fraction(1, 25), (target, served)
    finally:
        session.close()
    assert forward == [Time.seconds(Fraction(index, 25)) for index in range(5)]
    assert cache.frame_count >= 6


@native_required
def test_revision_change_forces_a_real_decode_instead_of_a_cached_hit() -> None:
    cache = PreviewFrameCache()
    source = _source()
    target = Time.seconds(Fraction(1, 5))
    producer = open_preview_video_session(
        source,
        frame_cache=cache,
        media_revision="rev-a",
    )
    try:
        producer.decode_at(target, generation=1)
    finally:
        producer.close()

    consumer = open_preview_video_session(
        source,
        frame_cache=cache,
        media_revision="rev-b",
    )
    try:
        assert consumer.decode_at(target, generation=2).presentation_time == target
        assert consumer.decoded_frame_count >= 1
    finally:
        consumer.close()
    assert cache.frame_count == 1
    assert cache.stats().revision_invalidations == 1
