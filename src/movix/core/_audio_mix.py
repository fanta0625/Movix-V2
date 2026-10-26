"""Persistent, exact audio controls owned by Core (Audio Mix Contract)."""

from dataclasses import dataclass
from fractions import Fraction

from .errors import CoreError, ErrorCode
from .time import Time, TimeRange


AUDIO_LEVEL_MIN_DB = Fraction(-60)
AUDIO_LEVEL_MAX_DB = Fraction(24)


def validate_audio_level(level_db: Fraction) -> Fraction:
    """Validate one persistent Element or Track level, without DSP work."""
    if (
        not isinstance(level_db, Fraction)
        or not AUDIO_LEVEL_MIN_DB <= level_db <= AUDIO_LEVEL_MAX_DB
    ):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Audio level must be an exact Fraction within [-60, 24] dB",
            path="audio_level_db",
        )
    return level_db


@dataclass(frozen=True, slots=True)
class AudioElementMix:
    """Element level and optional explicit zero-based L/R source channels.

    ``None`` uses the known mono/stereo interpretation. An explicit pair may
    repeat a channel to send it to both outputs. Physical layout validation
    belongs to Media/preflight; Core never invents a source channel identity.
    """

    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        validate_audio_level(self.level_db)
        if self.channels is not None and (
            not isinstance(self.channels, tuple)
            or len(self.channels) != 2
            or any(
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value < 64
                for value in self.channels
            )
        ):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Audio channels must be two source indices within [0, 63]",
                path="audio_mix.channels",
            )


@dataclass(frozen=True, slots=True)
class ClipAudioFade:
    """Clip-owned head/tail audio fade durations (Audio Contract).

    The value belongs to the Clip container, not to one Element: every Audio
    Element of that Clip is enveloped over the Clip's visible program range, so
    a composite Clip never gets one fade pair per member. Durations are exact
    ``Time`` values measured from the Clip's visible start/end; ``0`` disables
    that side. A value with both sides zero is rejected so ``None`` stays the
    single representation of "no audio fade".

    Core does not compare the durations with the Clip duration here: the value
    is anchored to the Clip ends and must survive structural edits unchanged.
    The explicit fade command validates the visible-duration budget at commit
    time, and evaluation limits each ramp to the current visible range.
    """

    fade_in: Time = Time.zero()
    fade_out: Time = Time.zero()

    def __post_init__(self) -> None:
        for field_name in ("fade_in", "fade_out"):
            value = getattr(self, field_name)
            if not isinstance(value, Time):
                raise CoreError(
                    ErrorCode.INVALID_OPERATION,
                    f"Audio fade {field_name} must be a Time",
                    path=f"audio_fade.{field_name}",
                )
            if value < Time.zero():
                raise CoreError(
                    ErrorCode.INVALID_OPERATION,
                    f"Audio fade {field_name} must not be negative",
                    path=f"audio_fade.{field_name}",
                )
        if self.fade_in == Time.zero() and self.fade_out == Time.zero():
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "An audio fade needs at least one positive side; use None "
                "for no fade",
                path="audio_fade",
            )


@dataclass(frozen=True, slots=True)
class AudioFadeEnvelope:
    """One Clip-owned audio fade resolved to the Clip's program anchors.

    ``clip_range`` is the Clip's own visible program range: the head ramp runs
    from ``clip_range.start`` and the tail ramp ends at ``clip_range.end``, so a
    contribution that only covers part of the Clip keeps the same envelope
    anchors. Durations are exact ``Time`` values; ``0`` disables that side.
    This resolved value is what Program, the shared DSP and Export carry; the
    persistent, Clip-owned half is :class:`ClipAudioFade`.
    """

    fade: ClipAudioFade
    clip_range: TimeRange

    def __post_init__(self) -> None:
        if not isinstance(self.fade, ClipAudioFade):
            raise TypeError("fade must be a ClipAudioFade")
        if not isinstance(self.clip_range, TimeRange):
            raise TypeError("clip_range must be a TimeRange")

    def gain_at(self, at: Time) -> Fraction:
        """Return the exact linear gain of this envelope at one program time."""

        return audio_fade_gain(self.fade, self.clip_range, at)


def audio_fade_gain(
    fade: ClipAudioFade | None,
    clip_range: TimeRange,
    at: Time,
) -> Fraction:
    """Return the exact linear audio-fade gain of a Clip at one program time.

    The head ramp runs from ``clip_range.start`` to ``start + fade_in`` and the
    tail ramp from ``clip_range.end - fade_out`` to ``clip_range.end``; each
    ramp is limited to ``[0, 1]`` and the two are multiplied where they overlap,
    so a preserved fade that outlives a shortened Clip stays deterministic
    instead of being silently rewritten. Times outside the visible Clip range
    have no gain. This is the single envelope policy every consumer (Program
    instant/segment values, shared DSP conversion, oracles) derives from.
    """

    if fade is None:
        return Fraction(1)
    if not isinstance(clip_range, TimeRange):
        raise TypeError("clip_range must be a TimeRange")
    if not isinstance(at, Time):
        raise TypeError("at must be a Time")
    zero = Fraction(0)
    one = Fraction(1)
    if at < clip_range.start or at >= clip_range.end:
        return zero
    gain_in = one
    if fade.fade_in > Time.zero():
        gain_in = min(
            one,
            (at - clip_range.start).to_fraction()
            / fade.fade_in.to_fraction(),
        )
    gain_out = one
    if fade.fade_out > Time.zero():
        gain_out = min(
            one,
            (clip_range.end - at).to_fraction()
            / fade.fade_out.to_fraction(),
        )
    return max(zero, gain_in) * max(zero, gain_out)


__all__ = [
    "AUDIO_LEVEL_MIN_DB",
    "AUDIO_LEVEL_MAX_DB",
    "AudioElementMix",
    "AudioFadeEnvelope",
    "ClipAudioFade",
    "audio_fade_gain",
]
