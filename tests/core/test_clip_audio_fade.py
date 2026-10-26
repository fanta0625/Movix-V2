"""Core-owned Clip audio fade value, envelope policy and codec round-trip.

The fade is Clip-owned: one head/tail duration pair envelops every Audio Element
of the Clip over the Clip's visible program range. These tests own the exact
value rules, the single envelope policy and the persistent round-trip; Program,
shared DSP, Preview and Export consume the same value.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioFadeEnvelope,
    ClipAudioFade,
    ConformPolicy,
    CoreError,
    Time,
    TimeRange,
    audio_fade_gain,
)
from movix.core._clip import AudioElement, Clip, ClipCompositing, VideoElement
from movix.core._clip_codec import clip_document, parse_clip
from movix.core._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
)
from movix.core._clip_edit import copy_clip, split_clip, trim_clip_start
from movix.core._detach import detach_clip_elements


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _audio(
    element_id: str = "element-a",
    *,
    clip_start: str | int | Fraction = 0,
    clip_duration: str | int | Fraction = 10,
) -> AudioElement:
    return AudioElement(
        element_id,
        "asset-1",
        "stream-a",
        TimeRange(_seconds(5), _seconds(clip_duration)),
        TimeRange(_seconds(clip_start), _seconds(clip_duration)),
        ConformPolicy.NONE,
    )


def _video() -> VideoElement:
    return VideoElement(
        "element-v",
        "asset-1",
        "stream-v",
        TimeRange(_seconds(20), _seconds(10)),
        TimeRange(_seconds(0), _seconds(10)),
        ConformPolicy.NONE,
    )


def _audio_clip(
    *,
    fade: ClipAudioFade | None = None,
    duration: str | int | Fraction = 10,
) -> Clip:
    return Clip(
        "clip-a",
        "Shot 01",
        TimeRange(_seconds(100), _seconds(duration)),
        (_audio(clip_duration=duration),),
        primary_element_id="element-a",
        audio_fade=fade,
    )


def test_fade_value_rejects_negative_zero_and_non_time_durations() -> None:
    with pytest.raises(CoreError):
        ClipAudioFade(fade_in=_seconds(-1))
    with pytest.raises(CoreError):
        ClipAudioFade(fade_out=_seconds(-1))
    with pytest.raises(CoreError):
        ClipAudioFade()
    with pytest.raises(CoreError):
        ClipAudioFade(fade_in=Fraction(1, 2))  # type: ignore[arg-type]


def test_clip_audio_fade_requires_an_audio_element() -> None:
    # The video-only Clip cannot be built with an orphan audio fade.
    with pytest.raises(CoreError):
        Clip(
            "clip-v",
            "Video only",
            TimeRange(_seconds(0), _seconds(10)),
            (_video(),),
            primary_element_id="element-v",
            compositing=ClipCompositing(),
            audio_fade=ClipAudioFade(fade_in=_seconds(1)),
        )


def test_envelope_policy_is_linear_and_multiplies_on_overlap() -> None:
    fade = ClipAudioFade(
        fade_in=_seconds(1), fade_out=_seconds(2)
    )
    clip_range = TimeRange(_seconds(10), _seconds(10))
    # Head ramp: 0 at the Clip start, half at half the fade, 1 after it.
    assert audio_fade_gain(fade, clip_range, _seconds(10)) == 0
    assert audio_fade_gain(fade, clip_range, _seconds(Fraction(21, 2))) == (
        Fraction(1, 2)
    )
    assert audio_fade_gain(fade, clip_range, _seconds(11)) == 1
    assert audio_fade_gain(fade, clip_range, _seconds(15)) == 1
    # Tail ramp: 1 at its start, 1/4 at 3/4 of the way through it.
    assert audio_fade_gain(fade, clip_range, _seconds(18)) == 1
    assert audio_fade_gain(fade, clip_range, _seconds(Fraction(39, 2))) == (
        Fraction(1, 4)
    )
    # Outside the visible Clip range there is no gain at all.
    assert audio_fade_gain(fade, clip_range, _seconds(9)) == 0
    assert audio_fade_gain(fade, clip_range, _seconds(20)) == 0
    # No fade means unity.
    assert audio_fade_gain(None, clip_range, _seconds(15)) == 1


def test_preserved_fade_beyond_a_shortened_range_still_multiplies() -> None:
    fade = ClipAudioFade(fade_in=_seconds(4), fade_out=_seconds(4))
    # A 5-second visible range means the ramps overlap in the middle; the
    # envelope keeps the exact product instead of being rewritten.
    clip_range = TimeRange(_seconds(0), _seconds(5))
    envelope = AudioFadeEnvelope(fade=fade, clip_range=clip_range)
    # t = 2: head 1/2, tail (5-2)/4 = 3/4 -> 3/8.
    assert envelope.gain_at(_seconds(2)) == Fraction(3, 8)


def test_codec_round_trips_the_clip_owned_fade() -> None:
    fade = ClipAudioFade(
        fade_in=_seconds(Fraction(1, 2)), fade_out=_seconds(Fraction(7, 4))
    )
    clip = _audio_clip(fade=fade)
    document = clip_document(clip)
    assert document["audio_fade"] == {
        "fade_in": {"value": 1, "timescale": 2},
        "fade_out": {"value": 7, "timescale": 4},
    }
    restored = parse_clip(document, "clip")
    assert restored == clip
    assert restored.audio_fade == fade


def test_codec_keeps_no_fade_implicit_and_rejects_bad_values() -> None:
    clip = _audio_clip()
    document = clip_document(clip)
    # The neutral value stays absent, exactly like the other optional additive
    # Clip mappings; older documents of the same schema stay valid.
    assert "audio_fade" not in document
    assert parse_clip(document, "clip") == clip
    document_with_null = dict(document, audio_fade=None)
    assert parse_clip(document_with_null, "clip").audio_fade is None
    with pytest.raises(ProjectFormatError):
        parse_clip(
            dict(
                document,
                audio_fade={
                    "fade_in": {"value": 1, "timescale": 1},
                    "fade_out": {"value": 1, "timescale": 1},
                    "unexpected": 1,
                },
            ),
            "clip",
        )
    with pytest.raises(ProjectFormatError) as error:
        parse_clip(
            dict(
                document,
                audio_fade={
                    "fade_in": {"value": -1, "timescale": 1},
                    "fade_out": {"value": 0, "timescale": 1},
                },
            ),
            "clip",
        )
    assert isinstance(error.value, ProjectFormatError)
    with pytest.raises(ProjectFormatError):
        parse_clip(
            dict(
                document,
                audio_fade={
                    "fade_in": {"value": 0, "timescale": 1},
                    "fade_out": {"value": 0, "timescale": 1},
                },
            ),
            "clip",
        )



def test_structural_edits_preserve_or_drop_the_fade() -> None:
    fade = ClipAudioFade(fade_in=_seconds(1), fade_out=_seconds(2))
    clip = _audio_clip(fade=fade)
    # Trim keeps the persisted durations; they stay anchored to the new ends.
    trimmed = trim_clip_start(clip, _seconds(Fraction(201, 2)))
    assert trimmed.audio_fade == fade
    # Split copies the value to both results, like other Clip-owned content.
    left, right = split_clip(
        clip,
        _seconds(105),
        new_clip_id="clip-b",
        new_element_ids=("element-a-right",),
    )
    assert left.audio_fade == fade
    assert right.audio_fade == fade
    # Copy keeps the value on the new Clip identity.
    copied = copy_clip(
        clip,
        start=_seconds(200),
        new_clip_id="clip-c",
        new_element_ids=("element-a-copy",),
    )
    assert copied.audio_fade == fade
    # Detaching the only audio element leaves a result with no orphan field.
    detached = detach_clip_elements(
        clip,
        ("element-a",),
        new_clip_ids=(),
    )
    assert detached.remaining is None
    assert detached.detached[0].audio_fade == fade
