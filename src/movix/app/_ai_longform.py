"""Private owner of a bounded long-video coarse scan and window inspection.

Owner: ``movix.app``. This module owns only the planning and batch state of one
long-form analysis. It deliberately reuses every production boundary already in
the application:

* authorization, Asset/Stream identity and baselines come from
  :func:`movix.app._ai_visual_analysis.build_visual_sampling_plan`;
* every picture is decoded by the existing representative-thumbnail media owner
  through an ``AiVisualSamplingPlan``;
* pictures leave the device only through ``AiConversationOwner`` with a frozen
  ``AiVisualContext``;
* the accepted evidence is reduced to one ``AiVisualAnalysis`` so the unchanged
  candidate generator consumes it.

There is no second decoder, provider, candidate format, Project writer or
generic agent loop here. A pixel difference is only a *where to look next* hint;
it never asserts a game event, a kill, a team fight, a sound or a word.

Two-stage policy and its rationale
----------------------------------
A short asset is already covered by the existing representative-frame plan. For
a long asset, uniform per-Asset frames are not enough, so the coarse grid is
derived from the authorized duration and the confirmed image budget:

* the source is split into equal, frame-aligned chunks, with **at least one
  exact-time sample per chunk**; continuous time coverage is therefore real even
  when the picture is static;
* chunk length is bounded (2 s .. 300 s by default) so a short asset is not
  shredded and a multi-hour asset is not sampled once every ten minutes;
* the chunk count is capped by the confirmed coarse-image budget; when a source
  needs more chunks than the budget allows, the coverage text says exactly which
  intervals were not checked instead of claiming a full watch;
* a coarse answer may only name bounded windows inside authorized Streams and
  must cite the application-minted frame ids it actually saw;
* only those windows get denser samples (four frames each by default), skipping
  times already sent, with a bounded number of windows and rounds.

The budget is checked against the frames a batch would really send and the PNG
bytes the sampler actually produced. Token counts and money are *not* hard
limits: the review shows the measurable image/request/byte counts and labels any
monetary figure as an estimate.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from fractions import Fraction
from enum import Enum
from typing import Mapping

from movix.core import FrameRate, Project, Time, TimeRange
from movix.media import RepresentativeThumbnailRequest

from ._ai_asset_context import AiAssetContextScope
from ._ai_candidate_plan import AiCandidatePlan, AiCandidateSnapshot
from ._ai_provider import AiImageContent
from ._ai_visual_analysis import (
    IMAGE_MEDIA_TYPE,
    MAX_FREE_TEXT_CHARACTERS,
    MAX_REQUEST_FRAMES,
    MAX_LIST_ENTRIES,
    AiAssetAnalysis,
    AiFrameEvidence,
    AiSampledFrame,
    AiSuggestedRange,
    AiVisualAnalysis,
    AiVisualContext,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualFrame,
    AiVisualSamples,
    AiVisualSamplingPlan,
    AiVisualStream,
    build_visual_sampling_plan,
    format_exact_seconds,
)

__all__ = ()

#: Policy identity written into every long-form payload and result.
LONGFORM_SAMPLING_POLICY = "movix.ai.longform.v1"
COARSE_SCHEMA = "movix.ai.longform-coarse.v1"
DETAIL_SCHEMA = "movix.ai.longform-detail.v1"
#: Defensive only: production batches always carry the frozen goal.
_GOAL_UNAVAILABLE = "The frozen user goal is unavailable for this batch."
IMPLEMENTATION_REVISION = 1

#: Frame roles minted by this owner. They extend the closed visual vocabulary
#: because the review must distinguish a scan sample from a closer look.
LONGFORM_FRAME_ROLES = frozenset(
    {
        "coarse",
        "coarse_tail",
        "detail_first",
        "detail_interior",
        "detail_last",
    }
)

#: Smallest and largest coarse chunk. A two-second floor avoids decoding one
#: frame per fractional second; a five-minute ceiling keeps a multi-hour source
#: from having an unbounded coarse grid. The real chunk length is derived from
#: duration and budget between these two bounds.
MIN_CHUNK_SECONDS = Time.seconds(2)
MAX_CHUNK_SECONDS = Time.seconds(300)
#: Coarse stills are for orientation, not for reading text: a 224 px box is a
#: quarter of the pixels of the existing 448 px analysis frame. Detail stills
#: keep the original 448 px box for evidence inside a chosen window.
COARSE_BOX_PIXELS = 224
DETAIL_BOX_PIXELS = 448
#: Windows carry four stills: endpoints and two interior instants. This is the
#: same bounded count as the existing local re-analysis, so no new cost class is
#: introduced.
DETAIL_FRAMES_PER_WINDOW = 4
#: How many separate coarse windows may be inspected in one confirmed run.
MAX_WINDOWS = 6
#: Detail rounds are bounded: the second round is only reached if a first round
#: produced a window that is still unexamined. There is no recursive agent loop.
MAX_ROUNDS = 2
#: Windows shorter than one edit frame cannot become a Clip and are skipped.
MIN_WINDOW_SECONDS = Time(1, 1_000)

_JSON_FENCE = re.compile(r"```json[ \t]*\r?\n(.*?)\r?\n```", re.DOTALL)
_COARSE_FRAME_FIELDS = frozenset({"frame_id", "visible"})
_WINDOW_FIELDS = frozenset(
    {
        "asset_id",
        "stream_id",
        "start_seconds",
        "end_seconds",
        "relevance",
        "uncertainty",
        "reason",
        "frame_ids",
    }
)
_WINDOW_REQUIRED = frozenset(
    {
        "asset_id",
        "stream_id",
        "start_seconds",
        "end_seconds",
        "relevance",
        "uncertainty",
    }
)
_BATCH_FIELDS = frozenset({"schema", "frames", "windows", "limits"})
_BATCH_REQUIRED = frozenset({"schema", "frames", "windows"})


class AiLongformErrorCode(str, Enum):
    """Typed refusals of the long-form owner."""

    NO_VIDEO_ASSET = "ai_longform_no_video_asset"
    BUDGET_EXCEEDED = "ai_longform_budget_exceeded"
    STALE = "ai_longform_stale"
    CLOSED = "ai_longform_closed"
    BATCH_UNKNOWN = "ai_longform_batch_unknown"
    BATCH_DUPLICATE = "ai_longform_batch_duplicate"
    RESPONSE_MISSING = "ai_longform_response_missing"
    RESPONSE_AMBIGUOUS = "ai_longform_response_ambiguous"
    RESPONSE_UNREADABLE = "ai_longform_response_unreadable"
    SCHEMA_MISMATCH = "ai_longform_schema_mismatch"
    UNKNOWN_FIELD = "ai_longform_unknown_field"
    MISSING_FIELD = "ai_longform_missing_field"
    FIELD_TYPE = "ai_longform_field_type"
    TEXT_TOO_LONG = "ai_longform_text_too_long"
    LIST_LIMIT = "ai_longform_list_limit"
    ASSET_UNAUTHORIZED = "ai_longform_asset_unauthorized"
    STREAM_UNKNOWN = "ai_longform_stream_unknown"
    FRAME_UNKNOWN = "ai_longform_frame_unknown"
    FRAME_MISSING = "ai_longform_frame_missing"
    FRAME_DUPLICATE = "ai_longform_frame_duplicate"
    ILLEGAL_RANGE = "ai_longform_illegal_range"
    RANGE_NOT_ALIGNED = "ai_longform_range_not_aligned"
    RANGE_OUT_OF_BOUNDS = "ai_longform_range_out_of_bounds"
    CANDIDATE_OUTSIDE_INSPECTED_WINDOW = (
        "ai_longform_candidate_outside_inspected_window"
    )


class AiLongformError(Exception):
    """One typed refusal; nothing is sent, accepted or summarized."""

    def __init__(
        self,
        code: AiLongformErrorCode,
        *,
        details: str = "",
    ) -> None:
        if not isinstance(code, AiLongformErrorCode):
            raise TypeError("code must be an AiLongformErrorCode")
        self.code = code
        self.details = details
        super().__init__(code.value if not details else f"{code.value}: {details}")


@dataclass(frozen=True, slots=True)
class AiLongformBudget:
    """The measurable ceilings disclosed and frozen by one confirmation."""

    max_images: int = 48
    max_requests: int = 8
    max_image_bytes: int = 16 * 1024 * 1024
    max_coarse_images: int = 32
    #: Images in one coarse *request*. Deliberately below the existing 20-frame
    #: per-request analysis ceiling.
    coarse_batch_size: int = 20
    max_windows: int = MAX_WINDOWS
    max_rounds: int = MAX_ROUNDS
    max_chunk_seconds: Time = MAX_CHUNK_SECONDS
    min_chunk_seconds: Time = MIN_CHUNK_SECONDS

    def __post_init__(self) -> None:
        for name in (
            "max_images",
            "max_requests",
            "max_image_bytes",
            "max_coarse_images",
            "coarse_batch_size",
            "max_windows",
            "max_rounds",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.max_coarse_images > self.max_images:
            raise ValueError("coarse images cannot exceed the image budget")
        if self.coarse_batch_size > MAX_REQUEST_FRAMES:
            raise ValueError("a coarse batch cannot exceed the request ceiling")
        if not isinstance(self.max_chunk_seconds, Time) or not isinstance(
            self.min_chunk_seconds, Time
        ):
            raise TypeError("chunk bounds must be Time values")
        if self.max_chunk_seconds < self.min_chunk_seconds:
            raise ValueError("chunk bounds are inverted")

    def review_text(self, chunk_count: int) -> str:
        """Exact, measurable disclosure; no invented price or token cap."""

        return (
            f"Long-form scan: {chunk_count} bounded time chunk(s). "
            f"This run may upload at most {self.max_images} low-resolution "
            f"pictures in at most {self.max_requests} requests and "
            f"{self.max_image_bytes} encoded image bytes. "
            f"After the scan, Movix may inspect at most {self.max_windows} "
            f"candidate window(s) over at most {self.max_rounds} round(s) "
            f"without asking again. Images and requests are hard limits; "
            f"tokens or money can only be estimated from the real payload and "
            f"the provider's published rates, not guaranteed here."
        )


@dataclass(frozen=True, slots=True)
class AiLongformChunk:
    """One bounded, frame-aligned source interval and its guaranteed sample."""

    asset_id: str
    stream_id: str
    index: int
    interval: TimeRange
    sample_time: Time
    tail: bool = False

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.asset_id, self.stream_id, self.index)


@dataclass(frozen=True, slots=True)
class AiLongformStreamPlan:
    """The coarse grid of one authorized Stream."""

    asset_id: str
    asset_name: str
    stream_id: str
    source: AiVisualStream
    template: RepresentativeThumbnailRequest
    chunks: tuple[AiLongformChunk, ...]
    #: Exact tail of this Stream that the frozen coarse budget cannot cover
    #: without exceeding the maximum chunk length. It is never sampled and is
    #: always reported as unchecked.
    uncovered: TimeRange | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.asset_id, self.stream_id)

    @property
    def available_range(self) -> TimeRange:
        return self.source.available_range

    def checked_text(self, checked: frozenset[tuple[str, str, int]]) -> str:
        """Honest coverage text for this Stream, from real chunk identities."""

        done = sum(1 for chunk in self.chunks if self.key + (chunk.index,) in checked)
        return (
            f"{self.asset_name}: {done}/{len(self.chunks)} chunk(s) checked"
        )


@dataclass(frozen=True, slots=True)
class AiLongformPlan:
    """One confirmed long-form authorization; never re-reads current state."""

    identity: AiCandidateIdentity
    project_id: str
    sequence_id: str
    graph_id: str
    edit_rate: FrameRate
    scope: AiAssetContextScope
    selected_asset_ids: tuple[str, ...]
    vision_model: str
    endpoint: str
    request_text: str
    budget: AiLongformBudget
    base: AiVisualSamplingPlan
    streams: tuple[AiLongformStreamPlan, ...]
    excluded: tuple[object, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.request_text, str) or not self.request_text.strip():
            raise ValueError("a long-form plan freezes the user's goal")

    @property
    def chunk_count(self) -> int:
        return sum(len(stream.chunks) for stream in self.streams)

    @property
    def authorized_asset_ids(self) -> tuple[str, ...]:
        return tuple(stream.asset_id for stream in self.streams)

    def stream_for(
        self, asset_id: str, stream_id: str
    ) -> AiLongformStreamPlan | None:
        for stream in self.streams:
            if stream.key == (asset_id, stream_id):
                return stream
        return None

    def review_text(self) -> str:
        per_asset = ", ".join(
            f"{stream.asset_name}: {len(stream.chunks)} chunk(s) / "
            f"{format_exact_seconds(stream.source.stream_duration)} s"
            + (
                "; unchecked "
                + format_exact_seconds(stream.uncovered.start)
                + "–"
                + format_exact_seconds(
                    stream.uncovered.start + stream.uncovered.duration
                )
                + " s"
                if stream.uncovered is not None
                else ""
            )
            for stream in self.streams
        )
        return (
            f"{self.budget.review_text(self.chunk_count)}\n"
            f"Frozen user goal: {self.request_text}\n"
            f"Chunk grid: {per_asset}. "
            "Chunk boundaries are exact edit-rate frames; the last sample of "
            "a covered prefix is that prefix's last available frame. Static "
            "intervals inside the grid are still covered in time. Pixel "
            "differences only choose where to look closer; they do not "
            "identify events, sound or dialogue."
        )

    def coarse_batches(self) -> tuple[tuple[AiLongformChunk, ...], ...]:
        """Bounded coarse batches in deterministic source order."""

        all_chunks = tuple(
            chunk for stream in self.streams for chunk in stream.chunks
        )
        limit = min(
            self.budget.coarse_batch_size, self.budget.max_coarse_images
        )
        return tuple(
            all_chunks[start:start + limit]
            for start in range(0, len(all_chunks), limit)
        )


class AiLongformBatchKind(str, Enum):
    COARSE = "coarse"
    DETAIL = "detail"


@dataclass(frozen=True, slots=True)
class AiLongformWindow:
    """One bounded candidate window from a coarse or detail answer."""

    asset_id: str
    stream_id: str
    source_range: TimeRange
    relevance: str
    uncertainty: str
    reason: str
    frame_ids: tuple[str, ...]
    stage: AiLongformBatchKind

    @property
    def key(self) -> tuple[str, str, Time, Time]:
        return (
            self.asset_id,
            self.stream_id,
            self.source_range.start,
            self.source_range.end,
        )

    @property
    def start_text(self) -> str:
        return format_exact_seconds(self.source_range.start)

    @property
    def end_text(self) -> str:
        return format_exact_seconds(self.source_range.end)


@dataclass(frozen=True, slots=True)
class AiLongformBatch:
    """One frozen request: an exact sampling plan plus its dispatch identity."""

    kind: AiLongformBatchKind
    index: int
    plan: AiVisualSamplingPlan
    schema: str
    chunks: tuple[AiLongformChunk, ...] = ()
    windows: tuple[AiLongformWindow, ...] = ()

    @property
    def frame_ids(self) -> tuple[str, ...]:
        return tuple(
            frame.frame_id
            for stream in self.plan.streams
            for frame in stream.frames
        )

    @property
    def identity(self) -> tuple[str, int]:
        return (self.kind.value, self.index)


@dataclass(frozen=True, slots=True)
class AiLongformBatchResult:
    """A fully validated answer to one frozen batch."""

    batch: AiLongformBatch
    context: AiVisualContext
    samples: AiVisualSamples
    windows: tuple[AiLongformWindow, ...]
    frame_visuals: Mapping[str, str]
    limits: tuple[str, ...]
    image_bytes: int

    def __post_init__(self) -> None:
        if set(self.frame_visuals) != set(self.batch.frame_ids):
            raise ValueError("every sent frame needs one visible description")


def _exact_time(value: object, code: AiLongformErrorCode) -> Time:
    if not isinstance(value, str) or not value.strip():
        raise AiLongformError(code)
    try:
        return Time.seconds(value.strip())
    except (ValueError, ZeroDivisionError):
        raise AiLongformError(code) from None


def _bounded_text(value: object) -> str:
    if not isinstance(value, str):
        raise AiLongformError(AiLongformErrorCode.FIELD_TYPE)
    text = value.strip()
    if not text or len(text) > MAX_FREE_TEXT_CHARACTERS:
        raise AiLongformError(AiLongformErrorCode.TEXT_TOO_LONG)
    return text


def _document(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or any(
        not isinstance(key, str) for key in value
    ):
        raise AiLongformError(AiLongformErrorCode.FIELD_TYPE)
    return value


def _closed(
    document: Mapping[str, object],
    allowed: frozenset[str],
    required: frozenset[str],
) -> None:
    if set(document) - allowed:
        raise AiLongformError(AiLongformErrorCode.UNKNOWN_FIELD)
    if required - set(document):
        raise AiLongformError(AiLongformErrorCode.MISSING_FIELD)


def _frame_request(
    template: RepresentativeThumbnailRequest,
    moment: Time,
    box_pixels: int,
) -> RepresentativeThumbnailRequest:
    return RepresentativeThumbnailRequest(
        scope=template.scope,
        asset_id=template.asset_id,
        stream_id=template.stream_id,
        target=template.target,
        binding=template.binding,
        media_revision=template.media_revision,
        revision_signature=template.revision_signature,
        source_time=moment,
        presentation_offset=template.presentation_offset,
        display_transform=template.display_transform,
        display_width_pixels=box_pixels,
        display_height_pixels=box_pixels,
        implementation_revision=template.implementation_revision,
    )


def _plan_with_frames(
    base: AiVisualSamplingPlan,
    frames_by_key: Mapping[tuple[str, str], tuple[AiVisualFrame, ...]],
    *,
    request_text: str = "",
) -> AiVisualSamplingPlan:
    streams: list[AiVisualStream] = []
    for stream in base.streams:
        frames = frames_by_key.get(stream.key)
        if not frames:
            continue
        streams.append(
            AiVisualStream(
                asset_id=stream.asset_id,
                asset_name=stream.asset_name,
                stream_id=stream.stream_id,
                target=stream.target,
                baseline=stream.baseline,
                presentation_offset=stream.presentation_offset,
                stream_duration=stream.stream_duration,
                frame_rate=stream.frame_rate,
                display_transform=stream.display_transform,
                validation_state=stream.validation_state,
                frames=tuple(frames),
            )
        )
    return AiVisualSamplingPlan(
        identity=base.identity,
        project_id=base.project_id,
        sequence_id=base.sequence_id,
        graph_id=base.graph_id,
        edit_rate=base.edit_rate,
        streams=tuple(streams),
        excluded=(),
        vision_model=base.vision_model,
        endpoint=base.endpoint,
        scope=base.scope,
        fields=base.fields,
        policy=LONGFORM_SAMPLING_POLICY,
        aggregate_only=sum(len(value) for value in frames_by_key.values())
        > MAX_REQUEST_FRAMES,
        request_text=request_text or base.request_text,
    )


def build_longform_plan(
    snapshot: AiCandidateSnapshot,
    *,
    scope: AiAssetContextScope,
    selected_asset_ids: tuple[str, ...] = (),
    vision_model: str,
    endpoint: str,
    request_text: str,
    budget: AiLongformBudget | None = None,
) -> AiLongformPlan:
    """Freeze the coarse grid of one authorized long-form request."""

    if not isinstance(budget, AiLongformBudget) and budget is not None:
        raise TypeError("budget must be an AiLongformBudget or None")
    effective = budget or AiLongformBudget()
    base = build_visual_sampling_plan(
        snapshot,
        scope=scope,
        selected_asset_ids=selected_asset_ids,
        vision_model=vision_model,
        endpoint=endpoint,
    )
    if not base.streams:
        raise AiLongformError(AiLongformErrorCode.NO_VIDEO_ASSET)
    if effective.max_coarse_images < len(base.streams):
        # Every authorized Stream must get at least one sample or a typed
        # refusal. Silently dropping an Asset would widen nobody's evidence.
        raise AiLongformError(
            AiLongformErrorCode.BUDGET_EXCEEDED,
            details=(
                f"coarse budget {effective.max_coarse_images} below "
                f"{len(base.streams)} authorized stream(s)"
            ),
        )
    if not isinstance(request_text, str) or not request_text.strip():
        raise ValueError("request_text must be the frozen user goal")
    per_stream = effective.max_coarse_images // len(base.streams)
    plans: list[AiLongformStreamPlan] = []
    for stream_index, stream in enumerate(base.streams, start=1):
        duration = stream.stream_duration
        min_chunk = effective.min_chunk_seconds.to_fraction()
        max_chunk = effective.max_chunk_seconds.to_fraction()
        # Prefer finer chunks when the confirmed budget can pay for them;
        # never exceed the hard maximum to pretend a long source was covered.
        desired = max(
            min_chunk,
            min(max_chunk, duration.to_fraction() / per_stream),
        )
        required = max(1, int((duration.to_fraction() / desired).__ceil__()))
        count = min(required, per_stream)
        covered = min(
            duration,
            Time.seconds(desired * count),
        )
        rate = stream.frame_rate
        tail_margin = (
            rate.frame_duration
            if rate is not None
            else Time(1, 1_000)
        )
        last = (
            stream.presentation_offset
            + covered
            - tail_margin
        )
        if last < stream.presentation_offset:
            last = stream.presentation_offset
        chunks: list[AiLongformChunk] = []
        boundaries: list[Time] = []
        for index in range(count + 1):
            raw = (
                stream.presentation_offset
                + Time.seconds(covered.to_fraction() * index / count)
            )
            if rate is None:
                boundary = raw
            else:
                # Align to the Stream's own frame grid measured from its
                # presentation offset, then reuse the same cut on both sides
                # so consecutive chunks never drift apart.
                relative = (raw - stream.presentation_offset).to_fraction()
                position = relative * Fraction(
                    rate.numerator, rate.denominator
                )
                # Always floor: a ceil on the final cut would make the last
                # chunk slightly longer than the hard maximum.
                number = position.numerator // position.denominator
                boundary = (
                    stream.presentation_offset + Time.frames(number, rate)
                )
            boundaries.append(
                max(
                    stream.presentation_offset,
                    min(
                        boundary,
                        stream.presentation_offset + covered,
                    ),
                )
            )
        boundaries[0] = stream.presentation_offset
        if boundaries[-1] < stream.presentation_offset + covered:
            covered = boundaries[-1] - stream.presentation_offset
        else:
            boundaries[-1] = stream.presentation_offset + covered
        for index in range(count):
            start, end = boundaries[index], boundaries[index + 1]
            if end <= start:
                end = start + tail_margin
            tail = index == count - 1
            moment = (
                last
                if tail
                else start
                + Time.seconds((end - start).to_fraction() / 2)
            )
            if moment >= stream.presentation_offset + covered:
                moment = last
            chunks.append(
                AiLongformChunk(
                    asset_id=stream.asset_id,
                    stream_id=stream.stream_id,
                    index=index + 1,
                    interval=TimeRange(start, end - start),
                    sample_time=moment,
                    tail=tail,
                )
            )
        uncovered = (
            TimeRange(
                stream.presentation_offset + covered,
                duration - covered,
            )
            if covered < duration
            else None
        )
        plans.append(
            AiLongformStreamPlan(
                asset_id=stream.asset_id,
                asset_name=stream.asset_name,
                stream_id=stream.stream_id,
                source=stream,
                template=stream.frames[0].request,
                chunks=tuple(chunks),
                uncovered=uncovered,
            )
        )
    return AiLongformPlan(
        identity=base.identity,
        project_id=base.project_id,
        sequence_id=base.sequence_id,
        graph_id=base.graph_id,
        edit_rate=base.edit_rate,
        scope=scope,
        selected_asset_ids=tuple(selected_asset_ids),
        vision_model=base.vision_model,
        endpoint=base.endpoint,
        request_text=request_text.strip(),
        budget=effective,
        base=base,
        streams=tuple(plans),
        excluded=base.excluded,
    )


def coarse_batch(
    plan: AiLongformPlan,
    index: int,
    chunks: tuple[AiLongformChunk, ...],
) -> AiLongformBatch:
    """Turn one bounded chunk group into one frozen sampling plan."""

    if not chunks or len(chunks) > min(
        plan.budget.coarse_batch_size, plan.budget.max_coarse_images
    ):
        raise AiLongformError(AiLongformErrorCode.BUDGET_EXCEEDED)
    frames: dict[tuple[str, str], list[AiVisualFrame]] = {}
    for chunk in chunks:
        stream_plan = plan.stream_for(chunk.asset_id, chunk.stream_id)
        if stream_plan is None:
            raise AiLongformError(AiLongformErrorCode.ASSET_UNAUTHORIZED)
        role = "coarse_tail" if chunk.tail else "coarse"
        stream_index = plan.streams.index(stream_plan) + 1
        frames.setdefault(stream_plan.key, []).append(
            AiVisualFrame(
                frame_id=f"c{index + 1}s{stream_index:02d}n{chunk.index:03d}",
                role=role,
                requested_time=chunk.sample_time,
                request=_frame_request(
                    stream_plan.template,
                    chunk.sample_time,
                    COARSE_BOX_PIXELS,
                ),
            )
        )
    sampling = _plan_with_frames(
        plan.base,
        {key: tuple(value) for key, value in frames.items()},
        request_text=plan.request_text,
    )
    return AiLongformBatch(
        kind=AiLongformBatchKind.COARSE,
        index=index,
        plan=sampling,
        schema=COARSE_SCHEMA,
        chunks=chunks,
    )


def detail_batch(
    plan: AiLongformPlan,
    index: int,
    windows: tuple[AiLongformWindow, ...],
    *,
    already_sent: frozenset[tuple[str, str, Time]] = frozenset(),
) -> AiLongformBatch | None:
    """Densify chosen windows, skipping every exact time already uploaded."""

    if not windows or len(windows) > plan.budget.max_windows:
        raise AiLongformError(AiLongformErrorCode.BUDGET_EXCEEDED)
    frames: dict[tuple[str, str], list[AiVisualFrame]] = {}
    taken = set(already_sent)
    for window_index, window in enumerate(windows, start=1):
        stream_plan = plan.stream_for(window.asset_id, window.stream_id)
        if stream_plan is None:
            raise AiLongformError(AiLongformErrorCode.ASSET_UNAUTHORIZED)
        start = window.source_range.start
        end = window.source_range.end
        margin = (
            stream_plan.source.frame_rate.frame_duration
            if stream_plan.source.frame_rate is not None
            else Time(1, 1_000)
        )
        last = end - margin
        if last < start:
            last = start
        candidates = [("detail_first", start)]
        if last > start:
            divisions = DETAIL_FRAMES_PER_WINDOW - 1
            for step in range(1, divisions):
                moment = start + Time.seconds(
                    (last - start).to_fraction() * step / divisions
                )
                candidates.append(("detail_interior", moment))
            candidates.append(("detail_last", last))
        for role, moment in candidates:
            identity = (window.asset_id, window.stream_id, moment)
            if identity in taken:
                continue
            taken.add(identity)
            slot = len(frames.get(stream_plan.key, ())) + 1
            frames.setdefault(stream_plan.key, []).append(
                AiVisualFrame(
                    frame_id=f"d{index + 1}w{window_index:02d}f{slot}",
                    role=role,
                    requested_time=moment,
                    request=_frame_request(
                        stream_plan.template, moment, DETAIL_BOX_PIXELS
                    ),
                )
            )
    if not frames:
        return None
    sampling = _plan_with_frames(
        plan.base,
        {key: tuple(value) for key, value in frames.items()},
        request_text=plan.request_text,
    )
    return AiLongformBatch(
        kind=AiLongformBatchKind.DETAIL,
        index=index,
        plan=sampling,
        schema=DETAIL_SCHEMA,
        windows=windows,
    )


def build_longform_context(
    samples: AiVisualSamples,
    *,
    batch: AiLongformBatch,
) -> AiVisualContext:
    """Freeze one batch's actual payload: manifest, images and fixed rules."""

    if samples.plan is not batch.plan:
        raise AiLongformError(AiLongformErrorCode.STALE)
    images: list[AiImageContent] = []
    manifest: list[tuple[str, str, Time, str]] = []
    for frame in samples.frames:
        images.append(
            AiImageContent(
                label=(
                    f"frame {frame.frame_id} | asset {frame.asset_id} | "
                    f"stream {frame.stream_id} | source_seconds "
                    f"{format_exact_seconds(frame.source_time)} | "
                    f"{frame.width_pixels}x{frame.height_pixels}"
                ),
                media_type=IMAGE_MEDIA_TYPE,
                data_base64=base64.b64encode(frame.png_bytes).decode("ascii"),
                detail="low",
            )
        )
        manifest.append(
            (
                frame.frame_id,
                frame.asset_id,
                frame.source_time,
                frame.role,
            )
        )
    assets = [
        {
            "asset_id": stream.asset_id,
            "stream_id": stream.stream_id,
            "available_start_seconds": format_exact_seconds(
                stream.presentation_offset
            ),
            "available_end_seconds": format_exact_seconds(
                stream.presentation_offset + stream.stream_duration
            ),
            "frames": [
                {
                    "frame_id": frame.frame_id,
                    "source_seconds": format_exact_seconds(frame.requested_time),
                    "role": frame.role,
                }
                for frame in stream.frames
            ],
        }
        for stream in batch.plan.streams
    ]
    payload = {
        "schema": batch.schema,
        "read_only": True,
        "policy": LONGFORM_SAMPLING_POLICY,
        "batch": {"kind": batch.kind.value, "index": batch.index},
        # The user's frozen goal travels with both stages. It is a requirement,
        # never evidence: the model still may only cite application-minted ids.
        "user_goal": (
            samples.plan.request_text or _GOAL_UNAVAILABLE
        ),
        "edit_rate": (
            f"{batch.plan.edit_rate.numerator}/{batch.plan.edit_rate.denominator}"
        ),
        "audio_included": False,
        "frames_are_sparse_samples": True,
        "assets": assets,
    }
    if batch.kind is AiLongformBatchKind.DETAIL:
        # These are the exact application-owned windows that were sampled in
        # this request. The local validator consumes the same `batch.windows`.
        payload["inspection_windows"] = [
            {
                "asset_id": window.asset_id,
                "stream_id": window.stream_id,
                "start_seconds": window.start_text,
                "end_seconds": window.end_text,
            }
            for window in batch.windows
        ]
    manifest_json = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
    rules = (
        "You are examining a bounded set of low-resolution stills sampled by "
        "Movix from already authorized video. You have not watched the video, "
        "heard its sound or seen the intervals between frames. Describe only "
        "what is visible in each listed frame. A coarse scan returns bounded "
        "windows worth a closer look; a detail batch describes one already "
        "chosen window. A pixel change is not a scene, a kill, a team fight, "
        "an event boundary or a measure of quality. 'relevance' and "
        "'uncertainty' are short explanations, not numbers, probabilities or "
        "certainties. Do not invent asset, stream or frame identities; cite "
        "only the exact ids and times supplied. Windows must be frame-aligned "
        "to the supplied edit rate and inside the stream's available range. "
        "Return exactly one ```json fenced block and no other text."
    ) + (
        "\nFor a coarse scan, name at most six non-overlapping windows, each "
        "with its asset_id, stream_id, start_seconds and end_seconds as exact "
        "decimal or n/d strings, plus relevance, uncertainty and optional "
        "reason and frame_ids."
        if batch.kind is AiLongformBatchKind.COARSE
        else "\nFor a detail batch, every window must lie inside the windows "
        "named by this batch, and the answer must say what the denser frames "
        "actually support and what remains uncertain."
    )
    prompt = (
        f"{rules}\n\nAUTHORIZED LONG-FORM FRAMES (JSON, {batch.schema}):\n"
        f"{manifest_json}"
    )
    epoch = hashlib.sha256(
        f"{batch.schema}\n{LONGFORM_SAMPLING_POLICY}\n{manifest_json}".encode(
            "utf-8"
        )
    ).hexdigest()
    return AiVisualContext(
        plan=batch.plan,
        samples=samples,
        images=tuple(images),
        manifest=tuple(manifest),
        prompt=prompt,
        user_text=(
            "User goal (a requirement, not evidence): "
            f"{payload['user_goal']}\n"
            "Describe the listed frames and return the bounded windows in the "
            "required JSON format."
        ),
        model=batch.plan.vision_model,
        epoch=epoch,
    )


def parse_longform_response(
    text: str,
    *,
    batch: AiLongformBatch,
    context: AiVisualContext,
    project: Project,
    request_id: str,
    image_bytes: int,
) -> AiLongformBatchResult:
    """Validate one complete reply or reject it whole; never partially use it."""

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    blocks = _JSON_FENCE.findall(text)
    if not blocks:
        raise AiLongformError(AiLongformErrorCode.RESPONSE_MISSING)
    if len(blocks) > 1:
        raise AiLongformError(AiLongformErrorCode.RESPONSE_AMBIGUOUS)
    try:
        document = _document(json.loads(blocks[0]))
    except (ValueError, TypeError):
        raise AiLongformError(AiLongformErrorCode.RESPONSE_UNREADABLE) from None
    _closed(document, _BATCH_FIELDS, _BATCH_REQUIRED)
    if document["schema"] != batch.schema:
        raise AiLongformError(AiLongformErrorCode.SCHEMA_MISMATCH)
    raw_frames = document["frames"]
    if not isinstance(raw_frames, list):
        raise AiLongformError(AiLongformErrorCode.FIELD_TYPE)
    expected_frames = set(batch.frame_ids)
    visuals: dict[str, str] = {}
    for raw in raw_frames:
        item = _document(raw)
        _closed(item, _COARSE_FRAME_FIELDS, _COARSE_FRAME_FIELDS)
        frame_id = item["frame_id"]
        if not isinstance(frame_id, str) or frame_id not in expected_frames:
            raise AiLongformError(AiLongformErrorCode.FRAME_UNKNOWN)
        if frame_id in visuals:
            raise AiLongformError(AiLongformErrorCode.FRAME_DUPLICATE)
        visuals[frame_id] = _bounded_text(item["visible"])
    if set(visuals) != expected_frames:
        raise AiLongformError(AiLongformErrorCode.FRAME_MISSING)
    raw_windows = document["windows"]
    if not isinstance(raw_windows, list):
        raise AiLongformError(AiLongformErrorCode.FIELD_TYPE)
    if len(raw_windows) > max(1, len(expected_frames)):
        # One window per sent frame is a generous bound; anything larger would
        # be inventing coverage that no picture supports.
        raise AiLongformError(AiLongformErrorCode.LIST_LIMIT)
    limits = _limits(document.get("limits"))
    authorized = {
        (stream.asset_id, stream.stream_id): stream
        for stream in batch.plan.streams
    }
    assets = {asset.id: asset for asset in project.assets}
    windows: list[AiLongformWindow] = []
    seen: set[tuple[str, str, Time, Time]] = set()
    for raw in raw_windows:
        item = _document(raw)
        _closed(item, _WINDOW_FIELDS, _WINDOW_REQUIRED)
        asset_id = item["asset_id"]
        stream_id = item["stream_id"]
        if not isinstance(asset_id, str) or not isinstance(stream_id, str):
            raise AiLongformError(AiLongformErrorCode.FIELD_TYPE)
        stream = authorized.get((asset_id, stream_id))
        if stream is None:
            if asset_id in assets:
                raise AiLongformError(AiLongformErrorCode.STREAM_UNKNOWN)
            raise AiLongformError(AiLongformErrorCode.ASSET_UNAUTHORIZED)
        start = _exact_time(item["start_seconds"], AiLongformErrorCode.FIELD_TYPE)
        end = _exact_time(item["end_seconds"], AiLongformErrorCode.FIELD_TYPE)
        if end <= start or end - start < MIN_WINDOW_SECONDS:
            raise AiLongformError(AiLongformErrorCode.ILLEGAL_RANGE)
        if not batch.plan.edit_rate.is_aligned(
            start
        ) or not batch.plan.edit_rate.is_aligned(end):
            raise AiLongformError(AiLongformErrorCode.RANGE_NOT_ALIGNED)
        lower = stream.presentation_offset
        upper = lower + stream.stream_duration
        if start < lower or end > upper:
            raise AiLongformError(AiLongformErrorCode.RANGE_OUT_OF_BOUNDS)
        if batch.kind is AiLongformBatchKind.DETAIL:
            if not any(
                window.asset_id == asset_id
                and window.stream_id == stream_id
                and window.source_range.start <= start
                and end <= window.source_range.end
                for window in batch.windows
            ):
                raise AiLongformError(AiLongformErrorCode.RANGE_OUT_OF_BOUNDS)
        frame_ids: tuple[str, ...] = ()
        if item.get("frame_ids") is not None:
            raw_ids = item["frame_ids"]
            if not isinstance(raw_ids, list):
                raise AiLongformError(AiLongformErrorCode.FIELD_TYPE)
            for value in raw_ids:
                if not isinstance(value, str) or value not in expected_frames:
                    raise AiLongformError(AiLongformErrorCode.FRAME_UNKNOWN)
            frame_ids = tuple(raw_ids)
        window = AiLongformWindow(
            asset_id=asset_id,
            stream_id=stream_id,
            source_range=TimeRange(start, end - start),
            relevance=_bounded_text(item["relevance"]),
            uncertainty=_bounded_text(item["uncertainty"]),
            reason=(
                "" if item.get("reason") is None else _bounded_text(item["reason"])
            ),
            frame_ids=frame_ids,
            stage=batch.kind,
        )
        if window.key in seen:
            raise AiLongformError(AiLongformErrorCode.ILLEGAL_RANGE)
        seen.add(window.key)
        windows.append(window)
    return AiLongformBatchResult(
        batch=batch,
        context=context,
        samples=context.samples,
        windows=tuple(windows),
        frame_visuals=visuals,
        limits=limits,
        image_bytes=image_bytes,
    )


def _limits(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > MAX_LIST_ENTRIES:
        raise AiLongformError(AiLongformErrorCode.LIST_LIMIT)
    return tuple(_bounded_text(item) for item in value)


@dataclass(frozen=True, slots=True)
class AiLongformUsage:
    """Measured cost of *attempted* sends, independent of accepted results."""

    images: int = 0
    requests: int = 0
    image_bytes: int = 0


@dataclass(frozen=True, slots=True)
class AiLongformCoverage:
    """The real, inspectable coverage of one run; never a fake percentage."""

    checked: tuple[AiLongformChunk, ...] = ()
    unchecked: tuple[AiLongformChunk, ...] = ()
    failed: tuple[AiLongformChunk, ...] = ()
    image_bytes: int = 0
    requests: int = 0
    images: int = 0

    def text(self, plan: AiLongformPlan) -> str:
        lines: list[str] = []
        for stream in plan.streams:
            known = {chunk.index: chunk for chunk in stream.chunks}
            done = sorted(
                (known.get(index) for index in self._indices(stream, self.checked)),
                key=lambda chunk: chunk.interval.start,
            )
            lines.append(
                f"{stream.asset_name}: checked "
                f"{len(done)}/{len(stream.chunks)} chunk(s)"
            )
            if stream.uncovered is not None:
                unchecked_end = (
                    stream.uncovered.start + stream.uncovered.duration
                )
                lines.append(
                    "  not checked: "
                    f"{format_exact_seconds(stream.uncovered.start)}–"
                    f"{format_exact_seconds(unchecked_end)} s "
                    "(chunk cap or budget)"
                )
            missed = sorted(
                (known.get(index) for index in self._indices(stream, self.unchecked)),
                key=lambda chunk: chunk.interval.start,
            )
            failed = sorted(
                (known.get(index) for index in self._indices(stream, self.failed)),
                key=lambda chunk: chunk.interval.start,
            )
            for label, chunks in (("not checked", missed), ("failed", failed)):
                for chunk in chunks:
                    if chunk is None:
                        continue
                    lines.append(
                        f"  {label}: {format_exact_seconds(chunk.interval.start)}"
                        f"–{format_exact_seconds(chunk.interval.end)} s"
                    )
        lines.append(
            f"Uploaded {self.images}/{plan.budget.max_images} picture(s) in "
            f"{self.requests}/{plan.budget.max_requests} request(s), "
            f"{self.image_bytes}/{plan.budget.max_image_bytes} encoded bytes."
        )
        return "\n".join(lines)

    @staticmethod
    def _indices(
        stream: AiLongformStreamPlan,
        chunks: tuple[AiLongformChunk, ...],
    ) -> set[int]:
        return {
            chunk.index
            for chunk in chunks
            if chunk.asset_id == stream.asset_id
            and chunk.stream_id == stream.stream_id
        }


class AiLongformRun:
    """Mutable session state of one confirmed long-form task.

    The panel drives it. A succeeded batch is kept and reused; a failed batch
    is the only thing Retry repeats. Late results of a replaced, cancelled or
    closed task never reach this object because the panel checks the task
    identity before accepting them.
    """

    def __init__(self, plan: AiLongformPlan) -> None:
        if not isinstance(plan, AiLongformPlan):
            raise TypeError("plan must be an AiLongformPlan")
        self.plan = plan
        self._results: dict[tuple[str, int], AiLongformBatchResult] = {}
        self._failures: set[tuple[str, int]] = set()
        self._windows: tuple[AiLongformWindow, ...] = ()
        self._inspected: dict[tuple[str, str, Time, Time], AiLongformWindow] = {}
        self._supported: dict[tuple[str, str, Time, Time], AiLongformWindow] = {}
        self._attempts: dict[tuple[str, int], int] = {}
        self._usage = AiLongformUsage()
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def usage(self) -> AiLongformUsage:
        return self._usage

    @property
    def images(self) -> int:
        return self._usage.images

    @property
    def requests(self) -> int:
        return self._usage.requests

    @property
    def result_count(self) -> int:
        return len(self._results)

    @property
    def candidate_windows(self) -> tuple[AiLongformWindow, ...]:
        """The bounded coarse windows that may justify a closer look."""

        if not self._windows:
            return self._select_windows()
        return self._windows

    @property
    def inspected_windows(self) -> tuple[AiLongformWindow, ...]:
        """Windows actually sampled by accepted detail requests."""

        return tuple(self._inspected.values())

    @property
    def supported_windows(self) -> tuple[AiLongformWindow, ...]:
        """Windows the detail answers actually supported, never reinstated."""

        return tuple(self._supported.values())

    def close(self) -> None:
        self._closed = True
        self._results.clear()
        self._windows = ()
        self._inspected.clear()
        self._supported.clear()

    def has_result(self, identity: tuple[str, int]) -> bool:
        return identity in self._results

    def can_send(self, batch: AiLongformBatch) -> bool:
        """Whether this batch still fits the confirmed, measurable budget."""

        if self._closed:
            return False
        planned = batch.plan.frame_count
        return (
            self._usage.images + planned <= self.plan.budget.max_images
            and self._usage.requests + 1 <= self.plan.budget.max_requests
        )

    def progress(
        self,
        batch: AiLongformBatch,
    ) -> tuple[str, int, int, int, int, int, int]:
        """Real counts for one progress line; no fabricated percentage."""

        if batch.kind is AiLongformBatchKind.COARSE:
            stage = "coarse"
            total = len(self.plan.coarse_batches())
            done = sum(
                1
                for identity in self._results
                if identity[0] == AiLongformBatchKind.COARSE.value
            )
        else:
            stage = "detail"
            total = self.plan.budget.max_rounds
            done = sum(
                1
                for identity in self._results
                if identity[0] == AiLongformBatchKind.DETAIL.value
            )
        return (
            stage,
            done + 1,
            total,
            self.images + batch.plan.frame_count,
            self.plan.budget.max_images,
            self._usage.requests + 1,
            self.plan.budget.max_requests,
        )

    def has_pending_work(self) -> bool:
        """Whether a confirmed coarse batch or chosen window is still unread."""

        if self._closed:
            return False
        coarse = self.plan.coarse_batches()
        coarse_done = sum(
            1
            for identity in self._results
            if identity[0] == AiLongformBatchKind.COARSE.value
        )
        if coarse_done < len(coarse):
            return True
        windows = self.candidate_windows
        return any(not self._window_inspected(window) for window in windows)

    def next_batch(self) -> AiLongformBatch | None:
        """The next frozen batch, or ``None`` when evidence is complete."""

        if self._closed:
            return None
        coarse = self.plan.coarse_batches()
        coarse_done = sum(
            1
            for identity in self._results
            if identity[0] == AiLongformBatchKind.COARSE.value
        )
        if coarse_done < len(coarse):
            batch = coarse_batch(self.plan, coarse_done, coarse[coarse_done])
            return batch if self.can_send(batch) else None
        if not self._windows:
            self._windows = self._select_windows()
        detail_done = sum(
            1
            for identity in self._results
            if identity[0] == AiLongformBatchKind.DETAIL.value
        )
        if detail_done >= self.plan.budget.max_rounds:
            return None
        pending = tuple(
            window
            for window in self._windows
            if not self._window_inspected(window)
        )
        if not pending:
            return None
        # Four detail stills per window; five windows keep one request inside
        # the existing 20-frame per-request ceiling.
        batch = detail_batch(
            self.plan,
            detail_done,
            pending[:min(self.plan.budget.max_windows, 5)],
            already_sent=self._sent_times(),
        )
        if batch is None or not self.can_send(batch):
            return None
        return batch

    def _window_inspected(self, window: AiLongformWindow) -> bool:
        # The request input decides what was inspected, not the answer's
        # narrower windows or an answer that reported no highlight at all.
        return window.key in self._inspected

    def _sent_times(self) -> frozenset[tuple[str, str, Time]]:
        """Exact already-sent identities: the same second of two Assets differs."""

        times: set[tuple[str, str, Time]] = set()
        for result in self._results.values():
            for frame in result.samples.frames:
                times.add(
                    (frame.asset_id, frame.stream_id, frame.source_time)
                )
        return frozenset(times)

    def _select_windows(self) -> tuple[AiLongformWindow, ...]:
        candidates: list[AiLongformWindow] = []
        seen: set[tuple[str, str, Time, Time]] = set()
        for identity in sorted(self._results, key=lambda item: item[1]):
            if identity[0] != AiLongformBatchKind.COARSE.value:
                continue
            for window in self._results[identity].windows:
                if window.key in seen:
                    continue
                seen.add(window.key)
                candidates.append(window)
        return tuple(candidates[:self.plan.budget.max_windows])

    def can_send_with_bytes(
        self,
        batch: AiLongformBatch,
        image_bytes: int,
    ) -> bool:
        """Whether a decoded batch fits every measured ceiling before upload."""

        return (
            self.can_send(batch)
            and image_bytes >= 0
            and self._usage.image_bytes + image_bytes
            <= self.plan.budget.max_image_bytes
        )

    def reserve(self, batch: AiLongformBatch, image_bytes: int) -> None:
        """Record one real send attempt **after** frames were encoded.

        Provider failures, illegal answers and Retries all consume the same
        frozen budget. A decode failure never reaches this method, so it can
        never be reported as an upload.
        """

        if self._closed:
            raise AiLongformError(AiLongformErrorCode.CLOSED)
        identity = batch.identity
        if identity in self._results:
            raise AiLongformError(AiLongformErrorCode.BATCH_DUPLICATE)
        if not self.can_send(batch):
            raise AiLongformError(AiLongformErrorCode.BUDGET_EXCEEDED)
        if image_bytes < 0 or (
            self._usage.image_bytes + image_bytes
            > self.plan.budget.max_image_bytes
        ):
            raise AiLongformError(AiLongformErrorCode.BUDGET_EXCEEDED)
        self._attempts[identity] = self._attempts.get(identity, 0) + 1
        self._usage = AiLongformUsage(
            images=self._usage.images + batch.plan.frame_count,
            requests=self._usage.requests + 1,
            image_bytes=self._usage.image_bytes + image_bytes,
        )

    def accept(self, result: AiLongformBatchResult) -> None:
        """Cache one whole, validated answer; usage was charged at send time."""

        if self._closed:
            raise AiLongformError(AiLongformErrorCode.CLOSED)
        identity = result.batch.identity
        if identity in self._results:
            raise AiLongformError(AiLongformErrorCode.BATCH_DUPLICATE)
        if self._attempts.get(identity, 0) == 0:
            raise AiLongformError(AiLongformErrorCode.BATCH_UNKNOWN)
        # A batch that failed once and succeeded on Retry is checked, not failed.
        self._failures.discard(identity)
        self._results[identity] = result
        if result.batch.kind is AiLongformBatchKind.DETAIL:
            for window in result.batch.windows:
                self._inspected[window.key] = window
            for window in result.windows:
                self._supported[window.key] = window

    def fail(self, batch: AiLongformBatch, code: AiLongformErrorCode) -> None:
        """Remember exactly which chunks/windows failed, for honest coverage."""

        if self._closed:
            return
        self._failures.add(batch.identity)

    def coverage(self) -> AiLongformCoverage:
        checked: list[AiLongformChunk] = []
        failed: list[AiLongformChunk] = []
        for identity, result in self._results.items():
            if identity[0] == AiLongformBatchKind.COARSE.value:
                checked.extend(result.batch.chunks)
        for identity in self._failures:
            if identity[0] != AiLongformBatchKind.COARSE.value:
                continue
            index = identity[1]
            coarse = self.plan.coarse_batches()
            if index < len(coarse):
                failed.extend(coarse[index])
        checked_keys = {chunk.key for chunk in checked + failed}
        unchecked = tuple(
            chunk
            for stream in self.plan.streams
            for chunk in stream.chunks
            if chunk.key not in checked_keys
        )
        return AiLongformCoverage(
            checked=tuple(checked),
            unchecked=unchecked,
            failed=tuple(failed),
            image_bytes=self._usage.image_bytes,
            requests=self._usage.requests,
            images=self._usage.images,
        )

    def summary(self) -> AiVisualAnalysis:
        """Reduce all accepted batches to the one analysis value generators use."""

        if self._closed or not self._results:
            raise AiLongformError(AiLongformErrorCode.CLOSED)
        frames: list[AiSampledFrame] = []
        evidence_by_key: dict[
            tuple[str, str], list[tuple[AiFrameEvidence, AiLongformWindow | None]]
        ] = {}
        limits: list[str] = []
        for identity in sorted(self._results, key=lambda item: item[1]):
            result = self._results[identity]
            frames.extend(result.samples.frames)
            limits.extend(result.limits)
            by_frame = {
                frame.frame_id: frame for frame in result.samples.frames
            }
            for frame_id, visible in result.frame_visuals.items():
                frame = by_frame[frame_id]
                cited = next(
                    (
                        window
                        for window in result.windows
                        if frame_id in window.frame_ids
                    ),
                    None,
                )
                key = (frame.asset_id, frame.stream_id)
                evidence_by_key.setdefault(key, []).append(
                    (
                        AiFrameEvidence(
                            frame_id=frame.frame_id,
                            role=frame.role,
                            source_time=frame.source_time,
                            visible=visible,
                            tags=(),
                            part="longform",
                        ),
                        cited,
                    )
                )
        by_key_frames: dict[tuple[str, str], list[AiVisualFrame]] = {}
        for frame in frames:
            key = (frame.asset_id, frame.stream_id)
            stream = self.plan.stream_for(*key)
            if stream is None:
                raise AiLongformError(AiLongformErrorCode.ASSET_UNAUTHORIZED)
            margin = (
                stream.source.frame_rate.frame_duration
                if stream.source.frame_rate is not None
                else Time(1, 1_000)
            )
            by_key_frames.setdefault(key, []).append(
                AiVisualFrame(
                    frame_id=frame.frame_id,
                    role=frame.role,
                    requested_time=frame.source_time,
                    request=_frame_request(
                        stream.template, frame.source_time, DETAIL_BOX_PIXELS
                    ),
                )
            )
        synthetic = _plan_with_frames(
            self.plan.base,
            by_key_frames,
            request_text=self.plan.request_text,
        )
        samples = AiVisualSamples(plan=synthetic, frames=tuple(frames))
        coverage_text = self.coverage().text(self.plan)
        images = tuple(
            AiImageContent(
                label=(
                    f"frame {frame.frame_id} | asset {frame.asset_id} | "
                    f"stream {frame.stream_id} | source_seconds "
                    f"{format_exact_seconds(frame.source_time)}"
                ),
                media_type=IMAGE_MEDIA_TYPE,
                data_base64=base64.b64encode(frame.png_bytes).decode("ascii"),
                detail="low",
            )
            for frame in frames
        )
        prompt = (
            "Long-form scan summary. Evidence below is every frame this run "
            "actually decoded and, when a request was sent, uploaded. "
            "Coverage is explicit and partial coverage is not a full watch.\n"
            + coverage_text
        )
        epoch = hashlib.sha256(
            (
                f"{LONGFORM_SAMPLING_POLICY}\n"
                + ",".join(frame.frame_id for frame in frames)
            ).encode("utf-8")
        ).hexdigest()
        context = AiVisualContext(
            plan=synthetic,
            samples=samples,
            images=images,
            manifest=tuple(
                (frame.frame_id, frame.asset_id, frame.source_time, frame.role)
                for frame in frames
            ),
            prompt=prompt,
            user_text="Long-form scan summary.",
            model=self.plan.vision_model,
            epoch=epoch,
        )
        assets: list[AiAssetAnalysis] = []
        for stream in synthetic.streams:
            key = stream.key
            entries = evidence_by_key.get(key, ())
            seen_ranges: set[tuple[Time, Time]] = set()
            ranges: list[AiSuggestedRange] = []
            # Only windows the closer look actually supported become evidence
            # for generation. A coarse highlight that the detail answer did
            # not confirm is never restored here.
            for window in self._supported.values():
                if (
                    window.asset_id,
                    window.stream_id,
                ) != key or window.key in seen_ranges:
                    continue
                seen_ranges.add(window.key)
                ranges.append(
                    AiSuggestedRange(
                        source_range=window.source_range,
                        reason=window.reason or window.relevance,
                    )
                )
            assets.append(
                AiAssetAnalysis(
                    asset_id=stream.asset_id,
                    asset_name=stream.asset_name,
                    stream_id=stream.stream_id,
                    description=(
                        "Bounded long-form scan; no whole-video playback or "
                        "audio was available."
                    ),
                    tags=(),
                    evidence=tuple(item[0] for item in entries),
                    suggested_ranges=tuple(ranges),
                    limits=_unique(
                        tuple(limits)
                        + (
                            coverage_text,
                            "Pixel differences are only sampling hints, not "
                            "semantic events.",
                        )
                    ),
                    uncertain=(
                        "Sound, dialogue, motion between stills and exact event "
                        "boundaries were not observed.",
                    ),
                )
            )
        return AiVisualAnalysis(
            request_id=f"longform-{self.plan.identity.tab_id}",
            context=context,
            assets=tuple(assets),
            unsupported=(),
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )


def validate_candidate_against_inspection(
    plan: AiCandidatePlan,
    *,
    run: AiLongformRun,
) -> None:
    """Local gate: every final segment must lie in a supported detail window.

    This runs before the candidate is presented and long before the single
    editing transaction. It deliberately uses the application-owned window
    times from the frozen detail requests/answers, never model prose.
    """

    if not isinstance(plan, AiCandidatePlan):
        raise TypeError("plan must be an AiCandidatePlan")
    if not isinstance(run, AiLongformRun):
        raise TypeError("run must be an AiLongformRun")
    allowed = run.supported_windows
    for index, segment in enumerate(plan.segments, start=1):
        for window in allowed:
            if (
                window.asset_id == segment.asset_id
                and window.stream_id == segment.video_stream_id
                and window.source_range.start <= segment.source_range.start
                and segment.source_range.end <= window.source_range.end
            ):
                break
        else:
            raise AiLongformError(
                AiLongformErrorCode.CANDIDATE_OUTSIDE_INSPECTED_WINDOW,
                details=(
                    f"segment {index}: {segment.asset_id}/"
                    f"{segment.video_stream_id} "
                    f"{format_exact_seconds(segment.source_range.start)}–"
                    f"{format_exact_seconds(segment.source_range.end)} s"
                ),
            )


def _unique(values: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return tuple(result)
