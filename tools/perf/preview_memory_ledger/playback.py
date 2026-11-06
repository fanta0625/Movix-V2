"""Playback continuity evidence for the opt-in Preview memory ledger.

A memory window is only meaningful when the product was really playing during
that window.  Waiting next to a paused Preview produces flat numbers that look
like a plateau but say nothing about playback, so every sampled window is
judged against the transport, the program position and the frames the Preview
actually accepted:

* the window must start in a verified playing state;
* ``requested_playing`` must stay true (no unexpected pause);
* no playback error and no end-of-stream may appear;
* the program position and the accepted frame must keep advancing (a long
  stall invalidates the window);
* the position must advance at least ``min_progress_ratio`` of the wall time;
* new accepted frames must keep arriving (a long gap is a stall); the delivered
  frame rate is reported, not graded against realtime.

The clip length is the hard bound of one playback pass.  When the requested
total observation is longer than the Clip, the pass is measured to its end and
then replayed explicitly; every boundary is recorded and the result is called
repeated playback, never one uninterrupted pass.

Nothing here imports Qt or ``src/``: the evaluation and the pass planning are
pure so the tool's own regression can pass real sample sequences and assert
that paused, prematurely ended and stalled windows are rejected.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
from typing import Any, Iterable

# A sampling gap this large without a position or frame advance is a stall,
# not a scheduling hiccup.  Production decoding may rebuffer, so the bound is
# seconds, not milliseconds.
DEFAULT_STALL_SECONDS = 5.0

# Playback that advances less than this fraction of the wall time while frames
# keep arriving is still real (CPU-bound 4K decode can run below realtime); the
# gate exists to reject near-frozen playback, and the measured ratio is always
# reported.  A window with no position or frame progress is rejected by the
# stall rule regardless of this ratio.
DEFAULT_MIN_PROGRESS_RATIO = 0.25

# A playback pass must stop this far before the Clip end so ordinary
# scheduling jitter cannot reach EOS inside a measured window.
DEFAULT_PASS_MARGIN_SECONDS = 2.0

_EPSILON_SECONDS = 1e-4
_PLAYING_STATUSES = frozenset({"playing", "buffering", "seeking"})
_ERROR_STATUSES = frozenset({"error"})
_ENDED_STATUSES = frozenset({"ended"})


class PlaybackPlanError(ValueError):
    """The requested measurement cannot be scheduled inside the Clip."""


class PlaybackEvidenceError(RuntimeError):
    """A sampled playback window did not contain real, continuing playback."""

    def __init__(self, message: str, evidence: dict[str, Any]) -> None:
        super().__init__(message)
        self.evidence = evidence


@dataclass(frozen=True, slots=True)
class PlaybackSample:
    """One transport/frame observation taken while a window is sampled."""

    elapsed_seconds: float
    position_seconds: Fraction
    frame_seconds: Fraction | None
    requested_playing: bool
    playback_status: str
    visual_status: str
    error: str | None = None


@dataclass(frozen=True, slots=True)
class PlaybackThresholds:
    """What one window must show to count as real playback."""

    target_seconds: float
    clip_duration_seconds: float
    expected_frames_per_second: float = 30.0
    min_progress_ratio: float = DEFAULT_MIN_PROGRESS_RATIO
    stall_seconds: float = DEFAULT_STALL_SECONDS

    def __post_init__(self) -> None:
        if self.target_seconds <= 0:
            raise ValueError("target_seconds must be positive")
        if self.clip_duration_seconds <= 0:
            raise ValueError("clip_duration_seconds must be positive")
        if self.expected_frames_per_second <= 0:
            raise ValueError("expected_frames_per_second must be positive")
        for name in ("min_progress_ratio", "stall_seconds"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")


@dataclass(frozen=True, slots=True)
class PlaybackEvidence:
    """Measured playback facts of one sampled window."""

    valid: bool
    reasons: tuple[str, ...]
    target_seconds: float
    observed_seconds: float
    start_position_seconds: float
    end_position_seconds: float
    max_position_seconds: float
    advanced_seconds: float
    progress_ratio: float
    frames_delivered: int
    expected_frames: float
    frame_ratio: float
    max_stall_seconds: float
    playing_seconds: float
    paused_seconds: float
    eos_seen: bool
    error_seen: bool
    transport_states: dict[str, int]
    first_frame_seconds: float | None
    last_frame_seconds: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "reasons": list(self.reasons),
            "target_seconds": round(self.target_seconds, 3),
            "observed_seconds": round(self.observed_seconds, 3),
            "start_position_seconds": round(self.start_position_seconds, 6),
            "end_position_seconds": round(self.end_position_seconds, 6),
            "max_position_seconds": round(self.max_position_seconds, 6),
            "advanced_seconds": round(self.advanced_seconds, 3),
            "progress_ratio": round(self.progress_ratio, 3),
            "frames_delivered": self.frames_delivered,
            "expected_frames": round(self.expected_frames, 1),
            "frame_ratio": round(self.frame_ratio, 3),
            "max_stall_seconds": round(self.max_stall_seconds, 3),
            "playing_seconds": round(self.playing_seconds, 3),
            "paused_seconds": round(self.paused_seconds, 3),
            "eos_seen": self.eos_seen,
            "error_seen": self.error_seen,
            "transport_states": dict(self.transport_states),
            "first_frame_seconds": self.first_frame_seconds,
            "last_frame_seconds": self.last_frame_seconds,
        }


def evaluate_playback_window(
    samples: Iterable[PlaybackSample],
    thresholds: PlaybackThresholds,
) -> PlaybackEvidence:
    """Judge one sampled window and explain every reason it is invalid."""

    ordered = list(samples)
    if not ordered:
        return PlaybackEvidence(
            valid=False,
            reasons=("no_samples",),
            target_seconds=thresholds.target_seconds,
            observed_seconds=0.0,
            start_position_seconds=0.0,
            end_position_seconds=0.0,
            max_position_seconds=0.0,
            advanced_seconds=0.0,
            progress_ratio=0.0,
            frames_delivered=0,
            expected_frames=0.0,
            frame_ratio=0.0,
            max_stall_seconds=0.0,
            playing_seconds=0.0,
            paused_seconds=0.0,
            eos_seen=False,
            error_seen=True,
            transport_states={},
            first_frame_seconds=None,
            last_frame_seconds=None,
        )

    start = ordered[0]
    last = ordered[-1]
    start_position = float(start.position_seconds)
    end_position = float(last.position_seconds)
    max_position = max(float(sample.position_seconds) for sample in ordered)
    observed = max(0.0, last.elapsed_seconds - start.elapsed_seconds)
    advanced = max(0.0, max_position - start_position)

    reasons: list[str] = []
    transport_states: dict[str, int] = {}
    playing_seconds = 0.0
    paused_seconds = 0.0
    eos_seen = False
    error_seen = False
    last_progress_elapsed = start.elapsed_seconds
    last_progress_position = start_position
    last_progress_frame = (
        None if start.frame_seconds is None else float(start.frame_seconds)
    )
    max_stall = 0.0
    frame_marks: set[Fraction] = set()
    first_frame: float | None = None
    last_frame: float | None = None

    for index, sample in enumerate(ordered):
        transport_states[sample.playback_status] = (
            transport_states.get(sample.playback_status, 0) + 1
        )
        has_error = (
            sample.error is not None
            or sample.playback_status in _ERROR_STATUSES
        )
        if has_error:
            error_seen = True
            reasons.append(
                f"playback_error:{sample.error or sample.playback_status}"
            )
        if sample.playback_status in _ENDED_STATUSES or (
            sample.visual_status == "outside"
            and float(sample.position_seconds)
            >= thresholds.clip_duration_seconds - _EPSILON_SECONDS
        ):
            eos_seen = True
            reasons.append("unexpected_eos")

        segment_end = (
            ordered[index + 1].elapsed_seconds
            if index + 1 < len(ordered)
            else sample.elapsed_seconds
        )
        segment = max(0.0, segment_end - sample.elapsed_seconds)
        is_playing = (
            sample.requested_playing
            and sample.playback_status in _PLAYING_STATUSES
        )
        if is_playing:
            playing_seconds += segment
        else:
            paused_seconds += segment

        frame_seconds = _seconds(sample.frame_seconds)
        if sample.frame_seconds is not None:
            frame_marks.add(sample.frame_seconds)
            first_frame = frame_seconds if first_frame is None else first_frame
            last_frame = frame_seconds

        progressed = (
            float(sample.position_seconds)
            > last_progress_position + _EPSILON_SECONDS
        )
        frame_progressed = (
            frame_seconds is not None
            and (
                last_progress_frame is None
                or frame_seconds > last_progress_frame + _EPSILON_SECONDS
            )
        )
        if progressed or frame_progressed:
            last_progress_elapsed = sample.elapsed_seconds
            if float(sample.position_seconds) > last_progress_position:
                last_progress_position = float(sample.position_seconds)
            if frame_seconds is not None and (
                last_progress_frame is None
                or frame_seconds > last_progress_frame
            ):
                last_progress_frame = frame_seconds
        stall = sample.elapsed_seconds - last_progress_elapsed
        max_stall = max(max_stall, stall)

    if not start.requested_playing:
        reasons.append("not_playing_at_window_start")
    if start.playback_status not in _PLAYING_STATUSES:
        reasons.append(f"not_playing_at_window_start:{start.playback_status}")
    if any(not sample.requested_playing for sample in ordered):
        reasons.append("unexpected_pause")
    # The loop evaluates the stall of the final observation as well.
    trailing_stall = last.elapsed_seconds - last_progress_elapsed
    max_stall = max(max_stall, trailing_stall)
    if max_stall > thresholds.stall_seconds:
        reasons.append(f"playback_stalled:{max_stall:.1f}s")

    progress_ratio = advanced / observed if observed > 0 else 0.0
    if observed <= 0:
        reasons.append("no_observed_time")
    elif progress_ratio < thresholds.min_progress_ratio:
        reasons.append(f"insufficient_progress:{progress_ratio:.2f}")

    expected_frames = advanced * thresholds.expected_frames_per_second
    frames_delivered = len(frame_marks)
    frame_ratio = (
        frames_delivered / expected_frames if expected_frames > 0 else 0.0
    )
    # Frame delivery is not graded against realtime: a CPU-bound 4K decode may
    # legitimately run far below the edit rate.  What must hold is that new
    # frames keep arriving, which the frame-progress stall above enforces; a
    # window with fewer than two accepted frames has no delivery at all.
    if frames_delivered < 2:
        reasons.append("no_frame_delivery")

    if max_position >= thresholds.clip_duration_seconds - _EPSILON_SECONDS:
        reasons.append("reached_clip_end")

    if start_position + thresholds.target_seconds > (
        thresholds.clip_duration_seconds + _EPSILON_SECONDS
    ):
        reasons.append("window_exceeds_clip")

    # Keep every raised reason once, in the order it was discovered.
    unique = tuple(dict.fromkeys(reasons))
    return PlaybackEvidence(
        valid=not unique,
        reasons=unique,
        target_seconds=thresholds.target_seconds,
        observed_seconds=observed,
        start_position_seconds=start_position,
        end_position_seconds=end_position,
        max_position_seconds=max_position,
        advanced_seconds=advanced,
        progress_ratio=progress_ratio,
        frames_delivered=frames_delivered,
        expected_frames=expected_frames,
        frame_ratio=frame_ratio,
        max_stall_seconds=max_stall,
        playing_seconds=playing_seconds,
        paused_seconds=paused_seconds,
        eos_seen=eos_seen,
        error_seen=error_seen,
        transport_states=transport_states,
        first_frame_seconds=(
            None if first_frame is None else round(first_frame, 6)
        ),
        last_frame_seconds=(
            None if last_frame is None else round(last_frame, 6)
        ),
    )


def abort_reason(
    samples: Iterable[PlaybackSample],
    thresholds: PlaybackThresholds,
) -> str | None:
    """Return the first fatal reason that should stop a window early.

    Sampling a window that already lost playback would only add flat memory
    samples, so the runner stops as soon as the evidence is known to be
    unusable and reports the reason instead of a "plateau".
    """

    ordered = list(samples)
    if not ordered:
        return None
    last = ordered[-1]
    if last.error is not None:
        return f"playback_error:{last.error}"
    if last.playback_status in _ERROR_STATUSES:
        return "playback_error:error_state"
    if last.playback_status in _ENDED_STATUSES:
        return "unexpected_eos"
    if not last.requested_playing:
        return "unexpected_pause"
    stall = _stall_seconds(ordered)
    if stall > thresholds.stall_seconds:
        return f"playback_stalled:{stall:.1f}s"
    return None


def _seconds(value: Fraction | None) -> float | None:
    return None if value is None else float(value)


def _stall_seconds(samples: list[PlaybackSample]) -> float:
    start = samples[0]
    last_progress_elapsed = start.elapsed_seconds
    position = float(start.position_seconds)
    frame = _seconds(start.frame_seconds)
    for sample in samples[1:]:
        sample_position = float(sample.position_seconds)
        sample_frame = _seconds(sample.frame_seconds)
        progressed = sample_position > position + _EPSILON_SECONDS
        frame_progressed = sample_frame is not None and (
            frame is None or sample_frame > frame + _EPSILON_SECONDS
        )
        if progressed or frame_progressed:
            last_progress_elapsed = sample.elapsed_seconds
            position = max(position, sample_position)
            if sample_frame is not None and (
                frame is None or sample_frame > frame
            ):
                frame = sample_frame
    return samples[-1].elapsed_seconds - last_progress_elapsed


def needs_replay(
    *,
    position_seconds: float,
    clip_duration_seconds: float,
    window_seconds: float,
    pass_margin_seconds: float = DEFAULT_PASS_MARGIN_SECONDS,
) -> bool:
    """Whether one more window would run into the Clip end.

    A playback pass is one uninterrupted playback, so the next window may only
    continue when the remaining program time still fits it plus the safety
    margin.  Otherwise the Clip is replayed explicitly and the boundary is
    recorded.
    """

    if clip_duration_seconds <= 0 or window_seconds <= 0:
        raise ValueError("clip and window seconds must be positive")
    remaining = clip_duration_seconds - position_seconds
    return remaining < window_seconds + pass_margin_seconds


@dataclass(frozen=True, slots=True)
class PlaybackPlan:
    """How many windows fit into one playback pass and how often to replay."""

    window_seconds: float
    clip_duration_seconds: float
    pass_margin_seconds: float
    windows_per_pass: int
    total_windows: int
    passes: int
    replay_count: int

    @property
    def continuous(self) -> bool:
        return self.replay_count == 0

    def windows_in_pass(self, pass_index: int) -> int:
        if pass_index < 0 or pass_index >= self.passes:
            raise IndexError("pass_index out of range")
        remaining = self.total_windows - pass_index * self.windows_per_pass
        return max(0, min(self.windows_per_pass, remaining))

    def as_dict(self) -> dict[str, Any]:
        return {
            "window_seconds": round(self.window_seconds, 3),
            "clip_duration_seconds": round(self.clip_duration_seconds, 3),
            "pass_margin_seconds": round(self.pass_margin_seconds, 3),
            "windows_per_pass_at_realtime": self.windows_per_pass,
            "total_windows": self.total_windows,
            "passes_at_realtime": self.passes,
            "expected_replays_at_realtime": self.replay_count,
            "note": (
                "Pass boundaries are decided from the observed position: "
                "the Clip is replayed only when the remaining program time "
                "is shorter than one window plus the margin."
            ),
        }


def plan_playback(
    *,
    window_seconds: float,
    clip_duration_seconds: float,
    total_windows: int,
    pass_margin_seconds: float = DEFAULT_PASS_MARGIN_SECONDS,
) -> PlaybackPlan:
    """Schedule windows inside the Clip, replaying explicitly when needed.

    One pass is one uninterrupted playback.  A window that would run past the
    Clip end is not measured as if playback continued; the pass stops, and the
    runner replays the Clip from its start and records the boundary.
    """

    if window_seconds <= 0:
        raise PlaybackPlanError("window_seconds must be positive")
    if clip_duration_seconds <= 0:
        raise PlaybackPlanError("clip_duration_seconds must be positive")
    if total_windows < 1:
        raise PlaybackPlanError("total_windows must be at least 1")
    if pass_margin_seconds < 0:
        raise PlaybackPlanError("pass_margin_seconds must not be negative")
    usable = clip_duration_seconds - pass_margin_seconds
    if usable <= 0:
        raise PlaybackPlanError(
            "clip is too short for the pass margin; lengthen --source-seconds"
        )
    if window_seconds > usable + _EPSILON_SECONDS:
        raise PlaybackPlanError(
            f"--play-seconds {window_seconds:g} does not fit the "
            f"{clip_duration_seconds:g}s Clip (usable {usable:g}s); shorten "
            "the window so one measured interval stays inside the Project"
        )
    windows_per_pass = max(1, int(math.floor(usable / window_seconds + 1e-9)))
    windows_per_pass = min(windows_per_pass, total_windows)
    passes = int(math.ceil(total_windows / windows_per_pass))
    return PlaybackPlan(
        window_seconds=window_seconds,
        clip_duration_seconds=clip_duration_seconds,
        pass_margin_seconds=pass_margin_seconds,
        windows_per_pass=windows_per_pass,
        total_windows=total_windows,
        passes=passes,
        replay_count=max(0, passes - 1),
    )


__all__ = [
    "DEFAULT_MIN_PROGRESS_RATIO",
    "DEFAULT_PASS_MARGIN_SECONDS",
    "DEFAULT_STALL_SECONDS",
    "PlaybackEvidence",
    "PlaybackEvidenceError",
    "PlaybackPlan",
    "PlaybackPlanError",
    "PlaybackSample",
    "PlaybackThresholds",
    "abort_reason",
    "evaluate_playback_window",
    "needs_replay",
    "plan_playback",
]
