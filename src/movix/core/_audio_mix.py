"""Persistent, exact audio controls owned by Core (Audio Mix Contract)."""

from dataclasses import dataclass
from fractions import Fraction

from .errors import CoreError, ErrorCode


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


__all__ = ["AUDIO_LEVEL_MIN_DB", "AUDIO_LEVEL_MAX_DB", "AudioElementMix"]
