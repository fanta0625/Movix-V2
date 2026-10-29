"""Persistent, exact audio controls owned by Core (Audio Mix Contract).

This module owns the **only** persistent audio-intent values: the Element mix
(level, explicit source channels and the fixed insert chain), the Clip-owned
head/tail fade and the Sequence-owned Program limiter. Every value is an exact
``Fraction`` (or an exact ``Time``) so JSON round-trips and history comparisons
never depend on float formatting. DSP execution is not here: Media's shared
native kernel consumes these values.
"""

from dataclasses import dataclass
from fractions import Fraction

from .errors import CoreError, ErrorCode
from .time import Time, TimeRange


AUDIO_LEVEL_MIN_DB = Fraction(-60)
AUDIO_LEVEL_MAX_DB = Fraction(24)

# Equalizer band bounds. The frequency ceiling stays below the Nyquist limit of
# every supported output sample rate (44.1 kHz and 48 kHz), so a persisted band
# is always renderable and no consumer has to clamp or re-interpret it.
AUDIO_EQ_MIN_HZ = Fraction(20)
AUDIO_EQ_MAX_HZ = Fraction(20_000)
AUDIO_EQ_MIN_GAIN_DB = Fraction(-24)
AUDIO_EQ_MAX_GAIN_DB = Fraction(24)
AUDIO_EQ_MIN_Q = Fraction(1, 10)
AUDIO_EQ_MAX_Q = Fraction(18)

AUDIO_COMPRESSOR_MIN_THRESHOLD_DB = Fraction(-60)
AUDIO_COMPRESSOR_MAX_THRESHOLD_DB = Fraction(0)
AUDIO_COMPRESSOR_MIN_RATIO = Fraction(1)
AUDIO_COMPRESSOR_MAX_RATIO = Fraction(20)
AUDIO_COMPRESSOR_MIN_ATTACK_MS = Fraction(1, 10)
AUDIO_COMPRESSOR_MAX_ATTACK_MS = Fraction(200)
AUDIO_COMPRESSOR_MIN_RELEASE_MS = Fraction(5)
AUDIO_COMPRESSOR_MAX_RELEASE_MS = Fraction(2000)
AUDIO_COMPRESSOR_MIN_KNEE_DB = Fraction(0)
AUDIO_COMPRESSOR_MAX_KNEE_DB = Fraction(24)
AUDIO_COMPRESSOR_MIN_MAKEUP_DB = Fraction(-24)
AUDIO_COMPRESSOR_MAX_MAKEUP_DB = Fraction(24)

AUDIO_LIMITER_MIN_CEILING_DB = Fraction(-12)
AUDIO_LIMITER_MAX_CEILING_DB = Fraction(0)
AUDIO_LIMITER_MIN_RELEASE_MS = Fraction(5)
AUDIO_LIMITER_MAX_RELEASE_MS = Fraction(1000)


def _audio_value_error(message: str, path: str) -> CoreError:
    return CoreError(
        ErrorCode.INVALID_OPERATION,
        message,
        path=path,
        details={"reason": "invalid_audio_control"},
    )


def _require_exact_fraction(
    value: object,
    *,
    path: str,
    minimum: Fraction,
    maximum: Fraction,
    label: str,
) -> Fraction:
    if (
        not isinstance(value, Fraction)
        or isinstance(value, bool)
        or not minimum <= value <= maximum
    ):
        raise _audio_value_error(
            f"Audio {label} must be an exact Fraction within "
            f"[{minimum}, {maximum}]",
            path,
        )
    return value


def _require_enabled(value: object, *, path: str) -> bool:
    if not isinstance(value, bool):
        raise _audio_value_error(
            "Audio stage enabled must be a bool",
            path,
        )
    return value


@dataclass(frozen=True, slots=True)
class AudioEqBand:
    """One parametric EQ band of the fixed three-band equalizer.

    The band *kind* is positional (low shelf, peaking, high shelf) rather than a
    persisted token: the first generation keeps exactly one closed, ordered
    chain so no plugin host or arbitrary band list has to exist yet. ``q`` is
    the quality factor of each biquad.
    """

    frequency_hz: Fraction = Fraction(1_000)
    gain_db: Fraction = Fraction(0)
    q: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        _require_exact_fraction(
            self.frequency_hz,
            path="audio_mix.equalizer.frequency_hz",
            minimum=AUDIO_EQ_MIN_HZ,
            maximum=AUDIO_EQ_MAX_HZ,
            label="equalizer frequency",
        )
        _require_exact_fraction(
            self.gain_db,
            path="audio_mix.equalizer.gain_db",
            minimum=AUDIO_EQ_MIN_GAIN_DB,
            maximum=AUDIO_EQ_MAX_GAIN_DB,
            label="equalizer band gain",
        )
        _require_exact_fraction(
            self.q,
            path="audio_mix.equalizer.q",
            minimum=AUDIO_EQ_MIN_Q,
            maximum=AUDIO_EQ_MAX_Q,
            label="equalizer Q",
        )


@dataclass(frozen=True, slots=True)
class AudioEqualizer:
    """Fixed three-band parametric equalizer of one Audio Element.

    The processing order is ``low shelf -> peaking -> high shelf``. ``enabled``
    is the persistent bypass: a bypassed stage keeps its parameters (auditable,
    undoable) but is the documented identity, so Preview and Export never apply
    a silently different chain.
    """

    low_shelf: AudioEqBand = AudioEqBand(Fraction(120))
    peaking: AudioEqBand = AudioEqBand(Fraction(1_000), q=Fraction(1))
    high_shelf: AudioEqBand = AudioEqBand(Fraction(8_000))
    enabled: bool = True

    def __post_init__(self) -> None:
        for name, expected in (
            ("low_shelf", AudioEqBand),
            ("peaking", AudioEqBand),
            ("high_shelf", AudioEqBand),
        ):
            if not isinstance(getattr(self, name), expected):
                raise _audio_value_error(
                    f"Audio equalizer {name} must be an AudioEqBand",
                    f"audio_mix.equalizer.{name}",
                )
        _require_enabled(self.enabled, path="audio_mix.equalizer.enabled")

    @property
    def bands(self) -> tuple[AudioEqBand, AudioEqBand, AudioEqBand]:
        """The three bands in their one documented processing order."""

        return (self.low_shelf, self.peaking, self.high_shelf)

    @property
    def is_identity(self) -> bool:
        """Whether this stage must not change the signal at all."""

        return not self.enabled or all(
            band.gain_db == 0 for band in self.bands
        )


@dataclass(frozen=True, slots=True)
class AudioCompressor:
    """Feed-forward, stereo-linked compressor of one Audio Element.

    ``threshold_db``/``ratio``/``knee_db`` define the static gain curve in dB
    (peak detection); ``attack_ms``/``release_ms`` are the exponential time
    constants of the smoothed gain reduction; ``makeup_db`` is a static gain
    applied after the dynamics. The gain stage of the Element (``level_db``)
    stays separate and is applied *after* this stage, so the user's fader and
    the compressor never compete for the same parameter.
    """

    threshold_db: Fraction = Fraction(-18)
    ratio: Fraction = Fraction(3)
    attack_ms: Fraction = Fraction(10)
    release_ms: Fraction = Fraction(200)
    knee_db: Fraction = Fraction(6)
    makeup_db: Fraction = Fraction(0)
    enabled: bool = True

    def __post_init__(self) -> None:
        _require_exact_fraction(
            self.threshold_db,
            path="audio_mix.compressor.threshold_db",
            minimum=AUDIO_COMPRESSOR_MIN_THRESHOLD_DB,
            maximum=AUDIO_COMPRESSOR_MAX_THRESHOLD_DB,
            label="compressor threshold",
        )
        _require_exact_fraction(
            self.ratio,
            path="audio_mix.compressor.ratio",
            minimum=AUDIO_COMPRESSOR_MIN_RATIO,
            maximum=AUDIO_COMPRESSOR_MAX_RATIO,
            label="compressor ratio",
        )
        _require_exact_fraction(
            self.attack_ms,
            path="audio_mix.compressor.attack_ms",
            minimum=AUDIO_COMPRESSOR_MIN_ATTACK_MS,
            maximum=AUDIO_COMPRESSOR_MAX_ATTACK_MS,
            label="compressor attack",
        )
        _require_exact_fraction(
            self.release_ms,
            path="audio_mix.compressor.release_ms",
            minimum=AUDIO_COMPRESSOR_MIN_RELEASE_MS,
            maximum=AUDIO_COMPRESSOR_MAX_RELEASE_MS,
            label="compressor release",
        )
        _require_exact_fraction(
            self.knee_db,
            path="audio_mix.compressor.knee_db",
            minimum=AUDIO_COMPRESSOR_MIN_KNEE_DB,
            maximum=AUDIO_COMPRESSOR_MAX_KNEE_DB,
            label="compressor knee",
        )
        _require_exact_fraction(
            self.makeup_db,
            path="audio_mix.compressor.makeup_db",
            minimum=AUDIO_COMPRESSOR_MIN_MAKEUP_DB,
            maximum=AUDIO_COMPRESSOR_MAX_MAKEUP_DB,
            label="compressor makeup gain",
        )
        _require_enabled(self.enabled, path="audio_mix.compressor.enabled")

    @property
    def is_identity(self) -> bool:
        """Whether this stage must not change the signal at all."""

        return not self.enabled or (
            self.makeup_db == 0 and self.ratio == 1
        )


@dataclass(frozen=True, slots=True)
class AudioElementEffects:
    """The one closed, fixed-order insert chain of an Audio Element.

    Order is **equalizer then compressor**, and nothing else: the first
    generation deliberately has no plugin host, no arbitrary routing and no
    reorderable stack. Either stage may be absent (``None``) or present but
    bypassed, which are two different persistent states.
    """

    equalizer: AudioEqualizer | None = None
    compressor: AudioCompressor | None = None

    def __post_init__(self) -> None:
        if self.equalizer is not None and not isinstance(
            self.equalizer, AudioEqualizer
        ):
            raise _audio_value_error(
                "Audio element equalizer must be an AudioEqualizer or None",
                "audio_mix.effects.equalizer",
            )
        if self.compressor is not None and not isinstance(
            self.compressor, AudioCompressor
        ):
            raise _audio_value_error(
                "Audio element compressor must be an AudioCompressor or None",
                "audio_mix.effects.compressor",
            )

    @property
    def is_identity(self) -> bool:
        """Whether the whole chain must not change the signal at all."""

        return (
            self.equalizer is None or self.equalizer.is_identity
        ) and (
            self.compressor is None or self.compressor.is_identity
        )


@dataclass(frozen=True, slots=True)
class AudioLimiter:
    """The Sequence-owned Program peak limiter.

    The limiter runs once on the summed Program signal (after every Element
    contribution and the Track/Element gains), so it can bound the peaks the
    Program actually delivers. ``ceiling_db`` is a sample-peak ceiling in dBFS;
    the shared DSP guarantees the ceiling instead of relying on integer
    saturation. ``release_ms`` is the exponential recovery time constant. The
    first generation has no lookahead, therefore no latency to compensate and
    no time-shifted Program.
    """

    ceiling_db: Fraction = Fraction(-1)
    release_ms: Fraction = Fraction(50)
    enabled: bool = False

    def __post_init__(self) -> None:
        _require_exact_fraction(
            self.ceiling_db,
            path="program_settings.audio_limiter.ceiling_db",
            minimum=AUDIO_LIMITER_MIN_CEILING_DB,
            maximum=AUDIO_LIMITER_MAX_CEILING_DB,
            label="limiter ceiling",
        )
        _require_exact_fraction(
            self.release_ms,
            path="program_settings.audio_limiter.release_ms",
            minimum=AUDIO_LIMITER_MIN_RELEASE_MS,
            maximum=AUDIO_LIMITER_MAX_RELEASE_MS,
            label="limiter release",
        )
        _require_enabled(self.enabled, path="program_settings.audio_limiter.enabled")

    @property
    def is_identity(self) -> bool:
        """Whether the Program must be delivered unprocessed."""

        return not self.enabled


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
    """The persistent mix intent of one Audio Element.

    It owns the Element's level, its optional explicit zero-based L/R source
    channels and its fixed insert chain (:class:`AudioElementEffects`). The
    chain lives here instead of in a second Element field so that every
    existing structural rule (move/trim/split/detach/copy inherit the Element
    ``mix``) keeps the whole intent with the Element without a parallel
    propagation path.

    ``channels=None`` uses the known mono/stereo interpretation. An explicit
    pair may repeat a channel to send it to both outputs. Physical layout
    validation belongs to Media/preflight; Core never invents a source channel
    identity.
    """

    level_db: Fraction = Fraction(0)
    channels: tuple[int, int] | None = None
    effects: AudioElementEffects | None = None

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
        if self.effects is not None and not isinstance(
            self.effects, AudioElementEffects
        ):
            raise _audio_value_error(
                "Audio element effects must be AudioElementEffects or None",
                "audio_mix.effects",
            )

    @property
    def active_effects(self) -> AudioElementEffects | None:
        """The chain Preview/Export must execute, or ``None`` for identity."""

        if self.effects is None or self.effects.is_identity:
            return None
        return self.effects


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
    "AUDIO_COMPRESSOR_MAX_ATTACK_MS",
    "AUDIO_COMPRESSOR_MAX_KNEE_DB",
    "AUDIO_COMPRESSOR_MAX_MAKEUP_DB",
    "AUDIO_COMPRESSOR_MAX_RATIO",
    "AUDIO_COMPRESSOR_MAX_RELEASE_MS",
    "AUDIO_COMPRESSOR_MAX_THRESHOLD_DB",
    "AUDIO_COMPRESSOR_MIN_ATTACK_MS",
    "AUDIO_COMPRESSOR_MIN_KNEE_DB",
    "AUDIO_COMPRESSOR_MIN_MAKEUP_DB",
    "AUDIO_COMPRESSOR_MIN_RATIO",
    "AUDIO_COMPRESSOR_MIN_RELEASE_MS",
    "AUDIO_COMPRESSOR_MIN_THRESHOLD_DB",
    "AUDIO_EQ_MAX_GAIN_DB",
    "AUDIO_EQ_MAX_HZ",
    "AUDIO_EQ_MAX_Q",
    "AUDIO_EQ_MIN_GAIN_DB",
    "AUDIO_EQ_MIN_HZ",
    "AUDIO_EQ_MIN_Q",
    "AUDIO_LEVEL_MAX_DB",
    "AUDIO_LEVEL_MIN_DB",
    "AUDIO_LIMITER_MAX_CEILING_DB",
    "AUDIO_LIMITER_MAX_RELEASE_MS",
    "AUDIO_LIMITER_MIN_CEILING_DB",
    "AUDIO_LIMITER_MIN_RELEASE_MS",
    "AudioCompressor",
    "AudioElementEffects",
    "AudioElementMix",
    "AudioEqBand",
    "AudioEqualizer",
    "AudioFadeEnvelope",
    "AudioLimiter",
    "ClipAudioFade",
    "audio_fade_gain",
]
