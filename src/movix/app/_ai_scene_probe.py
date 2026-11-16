"""Private owner of the local, non-semantic scene-change pre-probe.

Owner: ``movix.app``. This module owns exactly one bounded local algorithm: it
turns a small grid of already-decoded low-resolution stills into *candidate
hints* about where the picture changes a lot, and nothing else.

What this module is:

* a versioned sampling grid (``movix.ai.scene-probe.v1``) over one confirmed
  video Stream, expressed with :class:`Time` / :class:`FrameRate` only;
* a deterministic integer digest of one still (a 4x4 grid of mean RGB cells);
* a closed three-state hint vocabulary — ``possible_scene_change``,
  ``stable_interval`` and ``needs_more_samples`` — that never claims to have
  understood the picture.

What this module is not: it does not decode, it does not subscribe to anything,
it does not talk to a provider and it never claims a semantic scene boundary.
A pixel difference is not a scene, a shot, a cut, a speaker or an action; the
hint only tells the user where spending two more representative frames would
probably be informative. The caller (``_ai_visual_analysis``) stays the only
owner of authorization, budgets and provider payloads.

The module has no provider, Qt or Project dependency: it consumes RGB bytes the
existing media owner produced and returns plain frozen values.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import (
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    LocalSemanticMediaTarget,
    Time,
    VideoDisplayTransform,
)
from movix.media import (
    REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION,
    MediaObservationScope,
    RepresentativeThumbnailRequest,
)

from ._ai_candidate_plan import AiCandidateIdentity

__all__ = ()

#: Identity of the probe grid and digest. A different policy means different
#: hints, so a cached/stored hint set can never be reused under another rule.
SCENE_PROBE_POLICY = "movix.ai.scene-probe.v1"
#: Bumped whenever the digest, the thresholds or the grid semantics change.
SCENE_PROBE_IMPLEMENTATION_REVISION = 1

#: Probes per Stream, including the first and the last available still.
SCENE_PROBE_FRAMES_PER_ASSET = 6
#: Probes in one pre-analysis request (Assets x frames).
MAX_SCENE_PROBES_PER_REQUEST = 24
#: Longest edge of one probe still. The digest needs 16 cells, not detail, and
#: a tiny box keeps the derived RGB transport cheap.
SCENE_PROBE_BOX_PIXELS = 32

#: Digest grid: 4x4 cells, each the mean RGB of its cell.
SCENE_DIGEST_CELLS = 4
#: Cell channel delta (0..255) that counts as "the picture changed".
SCENE_CHANGE_THRESHOLD = 24
#: Cell channel delta below which an interval is called stable.
SCENE_STABLE_THRESHOLD = 10
#: Between the two thresholds the probes cannot decide, and a wider gap than
#: this between two probes cannot support any claim either.
SCENE_PROBE_GAP_LIMIT = Time.seconds(60)
#: Two probes closer than this may resolve the same decoded frame.
MIN_SCENE_PROBE_SPAN = Time(1, 10)

_CHANNELS = 3
_CELL_COUNT = SCENE_DIGEST_CELLS * SCENE_DIGEST_CELLS
_DIGEST_LENGTH = _CELL_COUNT * _CHANNELS


class AiSceneHintKind(str, Enum):
    """Closed local vocabulary. None of these is a semantic conclusion."""

    POSSIBLE_SCENE_CHANGE = "possible_scene_change"
    STABLE_INTERVAL = "stable_interval"
    NEEDS_MORE_SAMPLES = "needs_more_samples"


@dataclass(frozen=True, slots=True)
class AiSceneProbeSource:
    """One Stream the probe grid may read, with its frozen media identity."""

    asset_id: str
    asset_name: str
    stream_id: str
    target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding
    baseline: ExpectedMediaBaseline
    presentation_offset: Time
    stream_duration: Time
    frame_rate: FrameRate | None
    display_transform: VideoDisplayTransform

    def __post_init__(self) -> None:
        for name in ("asset_id", "asset_name", "stream_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise TypeError(f"{name} must be a non-empty string")
        if not isinstance(self.baseline, ExpectedMediaBaseline):
            raise TypeError("baseline must be an ExpectedMediaBaseline")
        if not isinstance(self.presentation_offset, Time):
            raise TypeError("presentation_offset must be a Time")
        if not isinstance(self.stream_duration, Time):
            raise TypeError("stream_duration must be a Time")
        if self.stream_duration <= Time.zero():
            raise ValueError("stream_duration must be positive")

    @property
    def key(self) -> tuple[str, str]:
        return (self.asset_id, self.stream_id)

    @property
    def available_end(self) -> Time:
        return self.presentation_offset + self.stream_duration


@dataclass(frozen=True, slots=True)
class AiSceneProbe:
    """One frozen probe request of one Stream."""

    requested_time: Time
    request: RepresentativeThumbnailRequest

    def __post_init__(self) -> None:
        if not isinstance(self.requested_time, Time):
            raise TypeError("requested_time must be a Time")
        if not isinstance(self.request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")
        if self.request.source_time != self.requested_time:
            raise ValueError("the probe must request the frozen time")


@dataclass(frozen=True, slots=True)
class AiSceneProbeStream:
    """One probed Stream: its frozen media facts and its probe grid."""

    source: AiSceneProbeSource
    probes: tuple[AiSceneProbe, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.source, AiSceneProbeSource):
            raise TypeError("source must be an AiSceneProbeSource")
        if not isinstance(self.probes, tuple) or not self.probes:
            raise ValueError("a probed stream has at least one probe")

    @property
    def key(self) -> tuple[str, str]:
        return self.source.key


@dataclass(frozen=True, slots=True)
class AiSceneProbePlan:
    """One frozen local pre-analysis: which stills to decode, nothing else.

    This plan uploads nothing and authorizes nothing. It is derived from, and
    never wider than, the analysis authorization it belongs to.
    """

    identity: AiCandidateIdentity
    streams: tuple[AiSceneProbeStream, ...]
    policy: str = SCENE_PROBE_POLICY
    implementation_revision: int = SCENE_PROBE_IMPLEMENTATION_REVISION

    def __post_init__(self) -> None:
        if not isinstance(self.identity, AiCandidateIdentity):
            raise TypeError("identity must be an AiCandidateIdentity")
        if not isinstance(self.streams, tuple) or not self.streams:
            raise ValueError("a probe plan always probes at least one stream")

    @property
    def request_count(self) -> int:
        return sum(len(stream.probes) for stream in self.streams)

    @property
    def asset_count(self) -> int:
        return len(self.streams)

    def stream_for(
        self, asset_id: str, stream_id: str
    ) -> AiSceneProbeStream | None:
        for stream in self.streams:
            if stream.key == (asset_id, stream_id):
                return stream
        return None


@dataclass(frozen=True, slots=True)
class AiSceneProbeSample:
    """One decoded probe still: the pixels and the time they came from."""

    requested_time: Time
    source_time: Time
    width_pixels: int
    height_pixels: int
    rgb_bytes: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.requested_time, Time):
            raise TypeError("requested_time must be a Time")
        if not isinstance(self.source_time, Time):
            raise TypeError("source_time must be a Time")
        if self.width_pixels <= 0 or self.height_pixels <= 0:
            raise ValueError("probe dimensions must be positive")
        if not isinstance(self.rgb_bytes, bytes):
            raise TypeError("rgb_bytes must be bytes")
        if len(self.rgb_bytes) != self.width_pixels * self.height_pixels * 3:
            raise ValueError("rgb_bytes must contain exactly RGB24 pixels")

    @property
    def digest(self) -> tuple[int, ...]:
        return scene_digest(
            self.rgb_bytes, self.width_pixels, self.height_pixels
        )


@dataclass(frozen=True, slots=True)
class AiSceneProbeSamples:
    """Every probe of one plan, in plan order, or nothing at all."""

    plan: AiSceneProbePlan
    samples: tuple[AiSceneProbeSample, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.plan, AiSceneProbePlan):
            raise TypeError("plan must be an AiSceneProbePlan")
        if len(self.samples) != self.plan.request_count:
            raise ValueError("every planned probe must be sampled")


@dataclass(frozen=True, slots=True)
class AiSceneIntervalHint:
    """One local hint about the interval between two adjacent probes.

    ``difference`` is the largest mean-cell channel delta of the two digests
    (0..255). It exists so the local decision is reproducible and testable; it
    is *not* a probability, a confidence or a semantic verdict.
    """

    kind: AiSceneHintKind
    before_time: Time
    after_time: Time
    difference: int

    def __post_init__(self) -> None:
        if not isinstance(self.kind, AiSceneHintKind):
            raise TypeError("kind must be an AiSceneHintKind")
        if not isinstance(self.before_time, Time):
            raise TypeError("before_time must be a Time")
        if not isinstance(self.after_time, Time):
            raise TypeError("after_time must be a Time")
        if self.after_time < self.before_time:
            raise ValueError("after_time must not precede before_time")
        if isinstance(self.difference, bool) or not isinstance(
            self.difference, int
        ):
            raise TypeError("difference must be an integer")
        if self.difference < 0 or self.difference > 255:
            raise ValueError("difference must be a channel delta")


@dataclass(frozen=True, slots=True)
class AiSceneStreamHints:
    """One probed Stream: its probe times and the hints derived from them."""

    asset_id: str
    asset_name: str
    stream_id: str
    baseline: ExpectedMediaBaseline
    presentation_offset: Time
    stream_duration: Time
    frame_rate: FrameRate | None
    probes: tuple[AiSceneProbe, ...]
    probe_times: tuple[Time, ...]
    hints: tuple[AiSceneIntervalHint, ...]

    @property
    def key(self) -> tuple[str, str]:
        return (self.asset_id, self.stream_id)

    @property
    def change_hints(self) -> tuple[AiSceneIntervalHint, ...]:
        return tuple(
            hint
            for hint in self.hints
            if hint.kind is AiSceneHintKind.POSSIBLE_SCENE_CHANGE
        )

    @property
    def stable_count(self) -> int:
        return sum(
            1
            for hint in self.hints
            if hint.kind is AiSceneHintKind.STABLE_INTERVAL
        )

    @property
    def undecided_count(self) -> int:
        return sum(
            1
            for hint in self.hints
            if hint.kind is AiSceneHintKind.NEEDS_MORE_SAMPLES
        )


@dataclass(frozen=True, slots=True)
class AiSceneAnalysis:
    """The complete local pre-analysis of one authorized analysis request."""

    streams: tuple[AiSceneStreamHints, ...]
    policy: str = SCENE_PROBE_POLICY
    implementation_revision: int = SCENE_PROBE_IMPLEMENTATION_REVISION

    def __post_init__(self) -> None:
        if not isinstance(self.streams, tuple) or not self.streams:
            raise ValueError("a scene analysis always probes one stream")

    def for_stream(
        self, asset_id: str, stream_id: str
    ) -> AiSceneStreamHints | None:
        for stream in self.streams:
            if stream.key == (asset_id, stream_id):
                return stream
        return None

    @property
    def possible_change_count(self) -> int:
        return sum(len(stream.change_hints) for stream in self.streams)

    @property
    def stable_count(self) -> int:
        return sum(stream.stable_count for stream in self.streams)

    @property
    def undecided_count(self) -> int:
        return sum(stream.undecided_count for stream in self.streams)


# ---------------------------------------------------------------- planning ---


def probe_times(
    *,
    presentation_offset: Time,
    stream_duration: Time,
    frame_rate: FrameRate | None,
    count: int = SCENE_PROBE_FRAMES_PER_ASSET,
) -> tuple[Time, ...]:
    """The deterministic probe grid of one Stream, in presentation time.

    The grid always contains the first available still and the last available
    one, so a change at either edge is at least comparable, and the interior
    probes are exact fractions of the available span (never ``float``).
    """

    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError("count must be a positive integer")
    if not isinstance(presentation_offset, Time):
        raise TypeError("presentation_offset must be a Time")
    if not isinstance(stream_duration, Time):
        raise TypeError("stream_duration must be a Time")
    if stream_duration <= Time.zero():
        raise ValueError("stream_duration must be positive")
    start = presentation_offset
    margin = (
        frame_rate.frame_duration
        if frame_rate is not None
        else Time(1, 1_000)
    )
    end = start + stream_duration - margin
    if end < start:
        end = start
    span = end - start
    if count == 1 or span < MIN_SCENE_PROBE_SPAN:
        return (start,)
    span_fraction = span.to_fraction()
    return tuple(
        start + Time.seconds(span_fraction * index / (count - 1))
        for index in range(count)
    )


def build_scene_probe_plan(
    *,
    identity: AiCandidateIdentity,
    sources: tuple[AiSceneProbeSource, ...],
    observation_scope: object,
) -> AiSceneProbePlan:
    """Freeze the bounded probe grid of an already authorized analysis.

    The caller passes the Streams of its own authorization: this function can
    neither add an Asset nor widen a Stream, and it never uploads anything.
    """

    if not isinstance(identity, AiCandidateIdentity):
        raise TypeError("identity must be an AiCandidateIdentity")
    if not sources:
        raise ValueError("a probe plan needs at least one Stream")
    if len(sources) > MAX_SCENE_PROBES_PER_REQUEST:
        raise ValueError("too many probe sources")
    if not isinstance(observation_scope, MediaObservationScope):
        raise TypeError("observation_scope must be a MediaObservationScope")
    streams: list[AiSceneProbeStream] = []
    for source in sources:
        times = probe_times(
            presentation_offset=source.presentation_offset,
            stream_duration=source.stream_duration,
            frame_rate=source.frame_rate,
        )
        probes = tuple(
            AiSceneProbe(
                requested_time=requested,
                request=RepresentativeThumbnailRequest(
                    scope=observation_scope,
                    asset_id=source.asset_id,
                    stream_id=source.stream_id,
                    target=source.target,
                    binding=source.binding,
                    media_revision=identity.project_revision,
                    revision_signature=source.baseline,
                    source_time=requested,
                    presentation_offset=source.presentation_offset,
                    display_transform=source.display_transform,
                    display_width_pixels=SCENE_PROBE_BOX_PIXELS,
                    display_height_pixels=SCENE_PROBE_BOX_PIXELS,
                    implementation_revision=(
                        REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION
                    ),
                ),
            )
            for requested in times
        )
        streams.append(AiSceneProbeStream(source=source, probes=probes))
    plan = AiSceneProbePlan(identity=identity, streams=tuple(streams))
    if plan.request_count > MAX_SCENE_PROBES_PER_REQUEST:
        raise ValueError("the probe grid exceeds the request budget")
    return plan


# ----------------------------------------------------------------- digest ---


def scene_digest(
    rgb_bytes: bytes,
    width_pixels: int,
    height_pixels: int,
) -> tuple[int, ...]:
    """A deterministic integer digest: the mean RGB of a 4x4 cell grid.

    Only integer arithmetic is used, so the same pixels always produce exactly
    the same digest on every platform and every run. The digest is a派生
    convenience for the local hint, not an engineering fact of the Project.
    """

    if not isinstance(rgb_bytes, bytes):
        raise TypeError("rgb_bytes must be bytes")
    if width_pixels <= 0 or height_pixels <= 0:
        raise ValueError("dimensions must be positive")
    if len(rgb_bytes) != width_pixels * height_pixels * 3:
        raise ValueError("rgb_bytes must contain exactly RGB24 pixels")
    sums = [0] * _DIGEST_LENGTH
    counts = [0] * _CELL_COUNT
    cells = SCENE_DIGEST_CELLS
    for y in range(height_pixels):
        row_cell = min(cells - 1, y * cells // height_pixels)
        row_offset = y * width_pixels * _CHANNELS
        for x in range(width_pixels):
            cell = row_cell * cells + min(
                cells - 1, x * cells // width_pixels
            )
            offset = row_offset + x * _CHANNELS
            base = cell * _CHANNELS
            sums[base] += rgb_bytes[offset]
            sums[base + 1] += rgb_bytes[offset + 1]
            sums[base + 2] += rgb_bytes[offset + 2]
            counts[cell] += 1
    return tuple(
        sums[index * _CHANNELS + channel] // counts[index]
        for index in range(_CELL_COUNT)
        for channel in range(_CHANNELS)
    )


def digest_difference(
    before: tuple[int, ...],
    after: tuple[int, ...],
) -> int:
    """Largest mean-cell channel delta of two digests (0..255)."""

    if len(before) != _DIGEST_LENGTH or len(after) != _DIGEST_LENGTH:
        raise ValueError("both digests must hold one 4x4 RGB grid")
    return max(
        abs(left - right) for left, right in zip(before, after, strict=True)
    )


# --------------------------------------------------------------- analysis ---


def analyze_scene_probes(
    samples: AiSceneProbeSamples,
) -> AiSceneAnalysis:
    """Derive the closed local hints of one complete probe batch.

    The rule is stated once, in order, and has no hidden heuristic:

    * a delta at or above ``SCENE_CHANGE_THRESHOLD`` is a *possible* change;
    * a delta below ``SCENE_STABLE_THRESHOLD`` over a short probe gap is a
      stable interval;
    * everything else (an ambiguous delta, or two probes so far apart that the
      interval cannot be judged) needs more samples.

    Adjacent probes are compared in the order the decoder returned them, and
    the reported times are the *actual* decoded presentation times.
    """

    if not isinstance(samples, AiSceneProbeSamples):
        raise TypeError("samples must be an AiSceneProbeSamples")
    plan = samples.plan
    streams: list[AiSceneStreamHints] = []
    offset = 0
    for stream in plan.streams:
        count = len(stream.probes)
        batch = samples.samples[offset:offset + count]
        offset += count
        digests = [sample.digest for sample in batch]
        times = [sample.source_time for sample in batch]
        hints: list[AiSceneIntervalHint] = []
        for index in range(1, len(batch)):
            difference = digest_difference(digests[index - 1], digests[index])
            before = times[index - 1]
            after = times[index]
            gap = after - before
            if difference >= SCENE_CHANGE_THRESHOLD:
                kind = AiSceneHintKind.POSSIBLE_SCENE_CHANGE
            elif (
                difference < SCENE_STABLE_THRESHOLD
                and gap <= SCENE_PROBE_GAP_LIMIT
            ):
                kind = AiSceneHintKind.STABLE_INTERVAL
            else:
                kind = AiSceneHintKind.NEEDS_MORE_SAMPLES
            hints.append(
                AiSceneIntervalHint(
                    kind=kind,
                    before_time=before,
                    after_time=after,
                    difference=difference,
                )
            )
        source = stream.source
        streams.append(
            AiSceneStreamHints(
                asset_id=source.asset_id,
                asset_name=source.asset_name,
                stream_id=source.stream_id,
                baseline=source.baseline,
                presentation_offset=source.presentation_offset,
                stream_duration=source.stream_duration,
                frame_rate=source.frame_rate,
                probes=stream.probes,
                probe_times=tuple(times),
                hints=tuple(hints),
            )
        )
    return AiSceneAnalysis(streams=tuple(streams))


def change_window_times(
    hints: AiSceneStreamHints,
    *,
    limit: int = 2,
) -> tuple[tuple[str, Time], ...]:
    """The extra representative times a change hint justifies, oldest first.

    Only the strongest ``possible_scene_change`` interval of the Stream is
    used, and only its two probe times: exactly on both sides of the suspected
    change. It is a bounded, explainable response, never a search.
    """

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer")
    candidates = hints.change_hints
    if not candidates:
        return ()
    strongest = max(
        candidates,
        key=lambda hint: (hint.difference, -hint.before_time.to_fraction()),
    )
    ordered: list[tuple[str, Time]] = []
    for role, moment in (
        ("change_before", strongest.before_time),
        ("change_after", strongest.after_time),
    ):
        if all(moment != existing for _, existing in ordered):
            ordered.append((role, moment))
    return tuple(ordered[:limit])
