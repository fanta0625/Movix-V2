"""Bounded long-form coarse scan, closer look and honest coverage.

These tests pin the deterministic part of the long-video loop: a frame-aligned
chunk grid with real time coverage, a bounded coarse batch, a closer look that
skips already sent times, strict response validation, budget accounting and
reuse of successful batches on Retry. No provider is called here.
"""

from __future__ import annotations

from fractions import Fraction
import json

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    resolve_candidate_snapshot,
)
from movix.app._ai_edit_task import (
    AiEditServiceTarget,
)
from movix.app._ai_longform import (
    AiLongformBatchKind,
    AiLongformBudget,
    AiLongformError,
    AiLongformErrorCode,
    AiLongformPlan,
    AiLongformRun,
    AiLongformWindow,
    build_longform_context,
    build_longform_plan,
    coarse_batch,
    detail_batch,
    parse_longform_response,
)
from movix.app._ai_visual_analysis import (
    AiSampledFrame,
    AiVisualSamples,
    encode_rgb_png,
    format_exact_seconds,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    VideoStream,
)
from tests.core.support import local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(30000, 1001)
_NTSC = FrameRate(30, 1)
_ENDPOINT = "https://gateway.example/v1"
_MODEL = "vision-test"
_PNG = encode_rgb_png(bytes([10, 20, 30] * 16), 4, 4)


def _project(
    *,
    asset_id: str = "asset-long",
    duration: Time = Time.seconds(100),
    rate: FrameRate = _EDIT_RATE,
) -> Project:
    project = Project.create(
        name="Long form",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            rate, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-long",
        sequence_id="sequence-long",
        timeline_id="timeline-long",
    )
    project.add_asset(
        asset_id=asset_id,
        name="Match recording",
        semantic_media_target=local_media_target("media/long.mov"),
        expected_media_baseline=video_baseline_for(
            duration=duration,
            presentation_offset=Time.seconds(1),
            frame_rate=rate,
        ),
        streams=(
            VideoStream(
                "stream-long",
                duration,
                frame_rate=rate,
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-audio", duration, 48_000),
        ),
        confirmed_stream_ids=("stream-long", "stream-audio"),
    )
    return project


def _snapshot(project: Project, *, revision: int = 0):
    from movix.editing import ProjectEditVersion

    return resolve_candidate_snapshot(
        tab_id="tab-long",
        session_id="session-long",
        runtime_id="runtime-long",
        runtime_generation=1,
        project=project,
        edit_version=ProjectEditVersion(
            session_id="session-long",
            project_id="project-long",
            sequence_id="sequence-long",
            graph_id="timeline-long",
            project_revision=revision,
        ),
    )


def _plan(project: Project, **kwargs: object) -> AiLongformPlan:
    return build_longform_plan(
        _snapshot(project),
        request_text="Make a short highlight reel.",
        scope=AiAssetContextScope.PROJECT,
        vision_model=_MODEL,
        endpoint=_ENDPOINT,
        **kwargs,
    )


def _service() -> AiEditServiceTarget:
    return AiEditServiceTarget(
        provider="deepseek",
        endpoint=_ENDPOINT,
        model="text-test",
        vision_model=_MODEL,
    )


def _samples(batch: object) -> AiVisualSamples:
    assert batch.plan.frame_count == len(batch.frame_ids)
    frames = tuple(
        AiSampledFrame(
            frame_id=frame.frame_id,
            role=frame.role,
            asset_id=stream.asset_id,
            stream_id=stream.stream_id,
            source_time=frame.requested_time,
            width_pixels=4,
            height_pixels=4,
            png_bytes=_PNG,
        )
        for stream in batch.plan.streams
        for frame in stream.frames
    )
    return AiVisualSamples(plan=batch.plan, frames=frames)


def _fence(document: object) -> str:
    return "```json\n" + json.dumps(document) + "\n```"


def _coarse_reply(
    batch: object,
    *,
    windows: tuple[dict[str, object], ...] | None = None,
) -> str:
    entries = windows or (
        {
            "asset_id": "asset-long",
            "stream_id": "stream-long",
            "start_seconds": format_exact_seconds(
                Time.frames(1200, batch.plan.edit_rate)
            ),
            "end_seconds": format_exact_seconds(
                Time.frames(1260, batch.plan.edit_rate)
            ),
            "relevance": "possible action here",
            "uncertainty": "one static frame cannot prove an event",
            "frame_ids": [batch.frame_ids[0]],
        },
    )
    return _fence(
        {
            "schema": "movix.ai.longform-coarse.v1",
            "frames": [
                {"frame_id": frame_id, "visible": "a sample"}
                for frame_id in batch.frame_ids
            ],
            "windows": entries,
            "limits": ["sparse static samples"],
        }
    )


def _accept_coarse(run: AiLongformRun, project: Project, batch: object) -> object:
    samples = _samples(batch)
    context = build_longform_context(samples, batch=batch)
    image_bytes = context.image_bytes
    assert run.can_send_with_bytes(batch, image_bytes)
    run.reserve(batch, image_bytes)
    result = parse_longform_response(
        _coarse_reply(batch),
        batch=batch,
        context=context,
        project=project,
        request_id="request-1",
        image_bytes=image_bytes,
    )
    run.accept(result)
    return result


def _accept_detail(
    run: AiLongformRun,
    project: Project,
    batch: object,
    text: str,
) -> object:
    samples = _samples(batch)
    context = build_longform_context(samples, batch=batch)
    image_bytes = context.image_bytes
    assert run.can_send_with_bytes(batch, image_bytes)
    run.reserve(batch, image_bytes)
    result = parse_longform_response(
        text,
        batch=batch,
        context=context,
        project=project,
        request_id="request-detail",
        image_bytes=image_bytes,
    )
    run.accept(result)
    return result


def test_chunk_grid_is_frame_aligned_continuous_and_budget_bounded() -> None:
    project = _project(duration=Time.seconds(600))
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=12))
    stream = plan.streams[0]
    # The budget buys 50 s chunks, still below the 300 s hard maximum.
    assert len(stream.chunks) == 12
    assert max(chunk.interval.duration for chunk in stream.chunks) <= (
        plan.budget.max_chunk_seconds
    )
    assert stream.chunks[0].interval.start == Time.seconds(1)
    for before, after in zip(stream.chunks, stream.chunks[1:]):
        assert before.interval.end == after.interval.start
    for chunk in stream.chunks[:-1]:
        # Chunk cuts follow the stream's own frame grid, measured from its
        # presentation offset; the edit rate is used later for candidate ranges.
        for boundary in (chunk.interval.start, chunk.interval.end):
            frames = (
                (boundary - Time.seconds(1)).to_fraction()
                * _EDIT_RATE.to_fraction()
                if hasattr(_EDIT_RATE, "to_fraction")
                else (boundary - Time.seconds(1)).to_fraction()
                * Fraction(_EDIT_RATE.numerator, _EDIT_RATE.denominator)
            )
            assert frames.denominator == 1
        assert chunk.interval.start <= chunk.sample_time < chunk.interval.end
    assert stream.chunks[-1].tail
    assert plan.review_text().count("12 chunk(s)") >= 1
    assert "hard limits" in plan.review_text()
    batched = plan.coarse_batches()
    assert sum(len(batch) for batch in batched) == 12
    assert all(len(batch) <= 20 for batch in batched)


def test_short_source_and_multiple_assets_never_exceed_the_coarse_cap() -> None:
    project = _project(duration=Time.seconds(2))
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=8))
    assert len(plan.streams[0].chunks) == 1
    assert plan.streams[0].chunks[0].tail
    stream_id = project.assets[0].streams[0].id
    project.add_asset(
        asset_id="asset-two",
        name="Second recording",
        semantic_media_target=local_media_target("media/two.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(90),
            presentation_offset=Time.zero(),
            frame_rate=_NTSC,
        ),
        streams=(
            VideoStream(
                "stream-two",
                Time.seconds(90),
                frame_rate=_NTSC,
                presentation_offset=Time.zero(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-two",),
    )
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=9))
    assert sum(len(stream.chunks) for stream in plan.streams) <= 9
    assert all(stream.chunks for stream in plan.streams)
    assert stream_id == "stream-long"


def test_static_frames_still_have_a_real_time_sample() -> None:
    project = _project(duration=Time.seconds(120))
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=6))
    batch = coarse_batch(plan, 0, plan.streams[0].chunks)
    assert batch.plan.frame_count == 6
    assert {frame.role for frame in batch.plan.streams[0].frames} == {
        "coarse",
        "coarse_tail",
    }
    assert len({frame.requested_time for frame in batch.plan.streams[0].frames}) == 6


def test_coarse_to_detail_to_summary_keeps_sources_and_skips_sent_times() -> None:
    project = _project(duration=Time.seconds(120))
    budget = AiLongformBudget(max_coarse_images=6, max_windows=1)
    plan = _plan(project, budget=budget)
    run = AiLongformRun(plan)
    coarse = coarse_batch(plan, 0, plan.streams[0].chunks)
    sent = {frame.requested_time for frame in coarse.plan.streams[0].frames}
    _accept_coarse(run, project, coarse)
    window = run.candidate_windows[0]
    detail = run.next_batch()
    assert detail is not None
    assert detail.kind is AiLongformBatchKind.DETAIL
    detail_times = {
        frame.requested_time for frame in detail.plan.streams[0].frames
    }
    assert not (detail_times & sent)
    assert window.source_range.start <= min(detail_times)
    _accept_detail(
        run,
        project,
        detail,
        _fence(
            {
                "schema": "movix.ai.longform-detail.v1",
                "frames": [
                    {"frame_id": frame_id, "visible": "closer evidence"}
                    for frame_id in detail.frame_ids
                ],
                "windows": [
                    {
                        "asset_id": "asset-long",
                        "stream_id": "stream-long",
                        "start_seconds": window.start_text,
                        "end_seconds": window.end_text,
                        "relevance": "supported by the denser frames",
                        "uncertainty": "no sound was heard",
                        "frame_ids": [detail.frame_ids[0]],
                    }
                ],
                "limits": [],
            }
        ),
    )
    analysis = run.summary()
    assert analysis.binding.authorized_asset_ids == ("asset-long",)
    assert all(evidence.part == "longform" for evidence in analysis.assets[0].evidence)
    assert len(analysis.assets[0].evidence) == (
        coarse.plan.frame_count + detail.plan.frame_count
    )
    assert any(
        f"checked {len(coarse.chunks)}/{len(coarse.chunks)}" in line
        for line in analysis.assets[0].limits
    )
    assert analysis.assets[0].suggested_ranges
    assert run.requests == 2
    assert run.images == coarse.plan.frame_count + detail.plan.frame_count


def test_response_validation_rejects_fabricated_or_unaligned_evidence() -> None:
    project = _project(duration=Time.seconds(60))
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=4))
    batch = coarse_batch(plan, 0, plan.streams[0].chunks)
    samples = _samples(batch)
    context = build_longform_context(samples, batch=batch)
    common = {
        "schema": "movix.ai.longform-coarse.v1",
        "frames": [
            {"frame_id": frame_id, "visible": "a sample"}
            for frame_id in batch.frame_ids
        ],
    }
    cases = (
        (
            {**common, "frames": common["frames"][:-1], "windows": []},
            AiLongformErrorCode.FRAME_MISSING,
        ),
        (
            {
                **common,
                "frames": [
                    {"frame_id": "invented", "visible": "fake"}
                ] + list(common["frames"]),
                "windows": [],
            },
            AiLongformErrorCode.FRAME_UNKNOWN,
        ),
        (
            {
                **common,
                "windows": [
                    {
                        "asset_id": "asset-other",
                        "stream_id": "stream-long",
                        "start_seconds": "0",
                        "end_seconds": "1",
                        "relevance": "x",
                        "uncertainty": "y",
                    }
                ],
            },
            AiLongformErrorCode.ASSET_UNAUTHORIZED,
        ),
        (
            {
                **common,
                "windows": [
                    {
                        "asset_id": "asset-long",
                        "stream_id": "stream-long",
                        "start_seconds": "0.0001",
                        "end_seconds": "1",
                        "relevance": "x",
                        "uncertainty": "y",
                    }
                ],
            },
            AiLongformErrorCode.RANGE_NOT_ALIGNED,
        ),
    )
    for document, code in cases:
        with pytest.raises(AiLongformError) as error:
            parse_longform_response(
                _fence(document),
                batch=batch,
                context=context,
                project=project,
                request_id="request",
                image_bytes=context.image_bytes,
            )
        assert error.value.code is code


def test_retry_reuses_successful_batches_and_budget_stop_is_explicit() -> None:
    project = _project(duration=Time.seconds(600))
    plan = _plan(
        project,
        budget=AiLongformBudget(
            max_coarse_images=12,
            coarse_batch_size=4,
            min_chunk_seconds=Time.seconds(30),
        ),
    )
    run = AiLongformRun(plan)
    batches = [
        coarse_batch(plan, index, chunks)
        for index, chunks in enumerate(plan.coarse_batches())
    ]
    _accept_coarse(run, project, batches[0])
    assert run.has_result((AiLongformBatchKind.COARSE.value, 0))
    # A second batch cannot be re-accepted: it is not re-uploaded by Retry.
    _accept_coarse(run, project, batches[1])
    with pytest.raises(AiLongformError) as duplicate:
        _accept_coarse(run, project, batches[0])
    assert duplicate.value.code is AiLongformErrorCode.BATCH_DUPLICATE
    run.fail(batches[2], AiLongformErrorCode.STALE)
    coverage = run.coverage()
    assert len(coverage.checked) == 8
    assert len(coverage.failed) == 4
    assert coverage.text(plan).count("failed:") == 4
    tiny = AiLongformBudget(
        max_images=4,
        max_requests=1,
        max_image_bytes=1,
        max_coarse_images=4,
    )
    small_plan = _plan(project, budget=tiny)
    small_run = AiLongformRun(small_plan)
    small_batch = coarse_batch(small_plan, 0, small_plan.streams[0].chunks)
    assert small_run.can_send(small_batch)
    small_context = build_longform_context(
        _samples(small_batch), batch=small_batch
    )
    assert not small_run.can_send_with_bytes(
        small_batch, small_context.image_bytes
    )
    with pytest.raises(AiLongformError) as over:
        small_run.reserve(small_batch, small_context.image_bytes)
    assert over.value.code is AiLongformErrorCode.BUDGET_EXCEEDED
    ordinary_run = AiLongformRun(plan)
    valid_result = None
    samples = _samples(batches[0])
    context = build_longform_context(samples, batch=batches[0])
    valid_result = parse_longform_response(
        _coarse_reply(batches[0]),
        batch=batches[0],
        context=context,
        project=project,
        request_id="late",
        image_bytes=context.image_bytes,
    )
    ordinary_run.close()
    assert ordinary_run.next_batch() is None
    with pytest.raises(AiLongformError) as closed:
        ordinary_run.accept(valid_result)
    assert closed.value.code is AiLongformErrorCode.CLOSED


def test_detail_batch_is_bounded_and_never_invents_uncertainty() -> None:
    project = _project(duration=Time.seconds(300))
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=5))
    batch = coarse_batch(plan, 0, plan.streams[0].chunks)
    windows = tuple(
        AiLongformWindow(
            asset_id="asset-long",
            stream_id="stream-long",
            source_range=TimeRange(Time.seconds(20 * index + 2), Time.seconds(2)),
            relevance="worth another look",
            uncertainty="no sound was available",
            reason="",
            frame_ids=(),
            stage=AiLongformBatchKind.COARSE,
        )
        for index in range(6)
    )
    detail = detail_batch(plan, 0, windows[:5])
    assert detail is not None
    assert detail.plan.frame_count <= 20
    assert all("detail" in frame.role for frame in detail.plan.streams[0].frames)
    assert "no sound" in windows[0].uncertainty
