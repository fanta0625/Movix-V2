"""Review-return regressions for the long-form scan/inspect pipeline.

Each test pins one of the six confirmed blockers: local candidate gating,
attempt-based budget accounting, frozen goal and window dispatch, per-stream
de-duplication, answer-independent inspection state, and the hard chunk cap.
"""

from __future__ import annotations

import json

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import (
    build_candidate_request_context,
    parse_candidate_response,
    resolve_candidate_target,
)
from movix.app._ai_longform import (
    DETAIL_SCHEMA,
    AiLongformBatchKind,
    AiLongformBudget,
    AiLongformError,
    AiLongformErrorCode,
    AiLongformRun,
    AiLongformWindow,
    build_longform_context,
    coarse_batch,
    detail_batch,
    parse_longform_response,
    validate_candidate_against_inspection,
)
from movix.app._ai_visual_analysis import format_exact_seconds
from movix.core import (
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
    VideoStream,
)
from tests.app.test_ai_longform import (
    _EDIT_RATE,
    _accept_coarse,
    _fence,
    _plan,
    _project,
    _samples,
    _snapshot,
)
from tests.core.support import local_media_target, video_baseline_for


def _accept_detail(run, project, batch, text):
    context = build_longform_context(_samples(batch), batch=batch)
    assert run.can_send_with_bytes(batch, context.image_bytes)
    run.reserve(batch, context.image_bytes)
    result = parse_longform_response(
        text,
        batch=batch,
        context=context,
        project=project,
        request_id="detail",
        image_bytes=context.image_bytes,
    )
    run.accept(result)
    return result


def _detail_reply(batch, *, windows):
    return _fence(
        {
            "schema": DETAIL_SCHEMA,
            "frames": [
                {"frame_id": frame_id, "visible": "visible evidence"}
                for frame_id in batch.frame_ids
            ],
            "windows": windows,
            "limits": [],
        }
    )


def test_send_attempts_charge_usage_but_failures_are_not_cached() -> None:
    plan = _plan(_project(duration=Time.seconds(600)))
    run = AiLongformRun(plan)
    chunk = coarse_batch(plan, 0, plan.streams[0].chunks[:1])
    context = build_longform_context(_samples(chunk), batch=chunk)
    for _ in range(plan.budget.max_requests):
        assert run.can_send_with_bytes(chunk, context.image_bytes)
        run.reserve(chunk, context.image_bytes)
        run.fail(chunk, AiLongformErrorCode.RESPONSE_UNREADABLE)
    usage = run.usage
    assert usage.requests == plan.budget.max_requests
    assert usage.images == chunk.plan.frame_count * usage.requests
    assert usage.image_bytes == context.image_bytes * usage.requests
    assert run.result_count == 0
    assert not run.can_send(chunk)
    # A decode failure never calls reserve(), so it adds no reported upload.
    assert run.coverage().image_bytes == usage.image_bytes


def test_requests_carry_frozen_goal_and_exact_window_identities() -> None:
    project = _project(duration=Time.seconds(120))
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=6))
    run = AiLongformRun(plan)
    coarse = coarse_batch(plan, 0, plan.streams[0].chunks)
    coarse_context = build_longform_context(_samples(coarse), batch=coarse)
    assert plan.request_text in coarse_context.prompt
    assert plan.request_text in coarse_context.user_text
    _accept_coarse(run, project, coarse)
    detail = run.next_batch()
    assert detail is not None
    detail_context = build_longform_context(_samples(detail), batch=detail)
    payload = json.loads(detail_context.prompt.split("):\n", 1)[1])
    assert payload["user_goal"] == plan.request_text
    assert payload["inspection_windows"] == [
        {
            "asset_id": window.asset_id,
            "stream_id": window.stream_id,
            "start_seconds": window.start_text,
            "end_seconds": window.end_text,
        }
        for window in detail.windows
    ]


def test_same_source_time_on_two_streams_is_not_deduplicated() -> None:
    project = _project(duration=Time.seconds(100))
    project.add_asset(
        asset_id="asset-two",
        name="Second recording",
        semantic_media_target=local_media_target("media/two.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(100),
            presentation_offset=Time.seconds(1),
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-two",
                Time.seconds(100),
                frame_rate=_EDIT_RATE,
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("stream-two",),
    )
    plan = _plan(project, budget=AiLongformBudget(max_coarse_images=8))
    windows = tuple(
        AiLongformWindow(
            asset_id=asset_id,
            stream_id=stream_id,
            source_range=TimeRange(Time.seconds(10), Time.seconds(3)),
            relevance="candidate",
            uncertainty="sparse",
            reason="",
            frame_ids=(),
            stage=AiLongformBatchKind.COARSE,
        )
        for asset_id, stream_id in (
            ("asset-long", "stream-long"),
            ("asset-two", "stream-two"),
        )
    )
    batch = detail_batch(
        plan,
        0,
        windows,
        already_sent=frozenset(
            {("asset-long", "stream-long", Time.seconds(10))}
        ),
    )
    assert batch is not None
    represented = {
        (stream.asset_id, stream.stream_id)
        for stream in batch.plan.streams
        if stream.frames
    }
    assert represented == {
        ("asset-long", "stream-long"),
        ("asset-two", "stream-two"),
    }


def _prepared_detail_run():
    project = _project(duration=Time.seconds(120))
    budget = AiLongformBudget(max_coarse_images=6, max_windows=1)
    plan = _plan(project, budget=budget)
    run = AiLongformRun(plan)
    coarse = coarse_batch(plan, 0, plan.streams[0].chunks)
    _accept_coarse(run, project, coarse)
    detail = run.next_batch()
    assert detail is not None
    return project, run, detail, detail.windows[0]


def test_empty_detail_does_not_repeat_or_restore_a_coarse_highlight() -> None:
    project, run, detail, _window = _prepared_detail_run()
    _accept_detail(run, project, detail, _detail_reply(detail, windows=[]))
    assert not run.has_pending_work()
    assert run.supported_windows == ()
    assert run.summary().assets[0].suggested_ranges == ()


def test_narrow_detail_keeps_only_the_supported_range() -> None:
    project, run, detail, window = _prepared_detail_run()
    narrower = TimeRange(
        window.source_range.start,
        Time.frames(30, detail.plan.edit_rate),
    )
    _accept_detail(
        run,
        project,
        detail,
        _detail_reply(
            detail,
            windows=[
                {
                    "asset_id": window.asset_id,
                    "stream_id": window.stream_id,
                    "start_seconds": format_exact_seconds(narrower.start),
                    "end_seconds": format_exact_seconds(narrower.end),
                    "relevance": "supported here",
                    "uncertainty": "sparse",
                    "frame_ids": [detail.frame_ids[0]],
                }
            ],
        ),
    )
    assert not run.has_pending_work()
    assert run.supported_windows[0].source_range == narrower
    assert run.summary().assets[0].suggested_ranges[0].source_range == narrower


def test_13500_second_source_keeps_chunk_cap_and_reports_unchecked() -> None:
    project = _project(duration=Time.seconds(13_500))
    plan = _plan(project)
    for stream in plan.streams:
        assert all(
            chunk.interval.duration <= plan.budget.max_chunk_seconds
            for chunk in stream.chunks
        )
        assert stream.uncovered is not None
        assert stream.uncovered.duration > Time.zero()
    text = AiLongformRun(plan).coverage().text(plan)
    assert "not checked:" in text
    assert "chunk cap or budget" in text


@pytest.mark.parametrize("asset_count", [2, 4])
def test_budget_below_asset_count_refuses_instead_of_dropping(
    asset_count: int,
) -> None:
    project = _project(duration=Time.seconds(100))
    for index in range(1, asset_count):
        project.add_asset(
            asset_id=f"asset-{index}",
            name=f"Recording {index}",
            semantic_media_target=local_media_target(
                f"media/{index}.mov"
            ),
            expected_media_baseline=video_baseline_for(
                duration=Time.seconds(100),
                presentation_offset=Time.zero(),
                frame_rate=_EDIT_RATE,
            ),
            streams=(
                VideoStream(
                    f"stream-{index}",
                    Time.seconds(100),
                    frame_rate=_EDIT_RATE,
                    presentation_offset=Time.zero(),
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
            ),
            confirmed_stream_ids=(f"stream-{index}",),
        )
    with pytest.raises(AiLongformError) as error:
        _plan(
            project,
            budget=AiLongformBudget(max_coarse_images=max(1, asset_count - 1)),
        )
    assert error.value.code is AiLongformErrorCode.BUDGET_EXCEEDED


def test_final_candidate_outside_supported_window_is_rejected() -> None:
    project, run, detail, window = _prepared_detail_run()
    _accept_detail(
        run,
        project,
        detail,
        _detail_reply(
            detail,
            windows=[
                {
                    "asset_id": window.asset_id,
                    "stream_id": window.stream_id,
                    "start_seconds": window.start_text,
                    "end_seconds": window.end_text,
                    "relevance": "supported",
                    "uncertainty": "sparse",
                    "frame_ids": [detail.frame_ids[0]],
                }
            ],
        ),
    )
    target = resolve_candidate_target(
        _snapshot(project), scope=AiAssetContextScope.PROJECT
    )
    context = build_candidate_request_context(
        target=target,
        scope=AiAssetContextScope.PROJECT,
        analysis=run.summary(),
    )
    outside_start = window.source_range.end
    response = _fence(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": "asset-long",
                    "stream_id": "stream-long",
                    "source_in_seconds": format_exact_seconds(outside_start),
                    "source_out_seconds": format_exact_seconds(
                        outside_start + Time.frames(60, detail.plan.edit_rate)
                    ),
                    "audio": "silent",
                }
            ],
            "assumptions": [],
            "unsupported": [],
        }
    )
    candidate = parse_candidate_response(
        response,
        context=context,
        project=project,
        request_id="candidate-outside",
    )
    with pytest.raises(AiLongformError) as error:
        validate_candidate_against_inspection(candidate, run=run)
    assert error.value.code is (
        AiLongformErrorCode.CANDIDATE_OUTSIDE_INSPECTED_WINDOW
    )


def test_failed_batch_retry_charges_again_and_becomes_checked() -> None:
    project = _project(duration=Time.seconds(600))
    plan = _plan(project)
    run = AiLongformRun(plan)
    batch = coarse_batch(plan, 0, plan.streams[0].chunks[:1])
    context = build_longform_context(_samples(batch), batch=batch)

    run.reserve(batch, context.image_bytes)
    run.fail(batch, AiLongformErrorCode.RESPONSE_UNREADABLE)
    assert "failed:" in run.coverage().text(plan)
    assert run.result_count == 0

    # Retry re-uploads the same frozen batch and is charged a second time.
    run.reserve(batch, context.image_bytes)
    assert run.usage.requests == 2
    assert run.usage.images == batch.plan.frame_count * 2
    result = parse_longform_response(
        _fence(
            {
                "schema": "movix.ai.longform-coarse.v1",
                "frames": [
                    {"frame_id": frame_id, "visible": "a sample"}
                    for frame_id in batch.frame_ids
                ],
                "windows": [],
                "limits": [],
            }
        ),
        batch=batch,
        context=context,
        project=project,
        request_id="retry-ok",
        image_bytes=context.image_bytes,
    )
    run.accept(result)
    text = run.coverage().text(plan)
    assert "failed:" not in text
    assert "checked 1/" in text
    assert run.result_count == 1


def test_retry_cannot_exceed_the_request_budget() -> None:
    project = _project(duration=Time.seconds(600))
    plan = _plan(
        project,
        budget=AiLongformBudget(
            max_images=48,
            max_requests=2,
            max_coarse_images=32,
        ),
    )
    run = AiLongformRun(plan)
    batch = coarse_batch(plan, 0, plan.streams[0].chunks[:1])
    context = build_longform_context(_samples(batch), batch=batch)
    run.reserve(batch, context.image_bytes)
    run.fail(batch, AiLongformErrorCode.RESPONSE_UNREADABLE)
    run.reserve(batch, context.image_bytes)
    run.fail(batch, AiLongformErrorCode.RESPONSE_UNREADABLE)
    assert run.usage.requests == plan.budget.max_requests
    assert not run.can_send(batch)
    with pytest.raises(AiLongformError) as error:
        run.reserve(batch, context.image_bytes)
    assert error.value.code is AiLongformErrorCode.BUDGET_EXCEEDED


def test_retry_after_failure_keeps_successful_batches_and_rebills_only_one(
) -> None:
    from movix.app._ai_longform import AiLongformBatchKind

    project = _project(duration=Time.seconds(600))
    plan = _plan(
        project,
        budget=AiLongformBudget(
            max_images=48,
            max_requests=8,
            max_coarse_images=12,
            coarse_batch_size=4,
            min_chunk_seconds=Time.seconds(30),
        ),
    )
    run = AiLongformRun(plan)
    first = run.next_batch()
    assert first is not None
    _accept_coarse(run, project, first)
    assert run.result_count == 1
    images_after_first = run.usage.images

    second = run.next_batch()
    assert second is not None
    second_context = build_longform_context(_samples(second), batch=second)
    run.reserve(second, second_context.image_bytes)
    run.fail(second, AiLongformErrorCode.RESPONSE_UNREADABLE)
    assert run.result_count == 1
    assert run.usage.images == images_after_first + second.plan.frame_count

    # Retry returns exactly the failed batch of the same run, not a new plan.
    retried = run.next_batch()
    assert retried is not None
    assert retried.identity == second.identity
    assert run.has_result((AiLongformBatchKind.COARSE.value, 0))
    retried_context = build_longform_context(_samples(retried), batch=retried)
    run.reserve(retried, retried_context.image_bytes)
    assert run.usage.requests == 3
    result = parse_longform_response(
        _fence(
            {
                "schema": "movix.ai.longform-coarse.v1",
                "frames": [
                    {"frame_id": frame_id, "visible": "a sample"}
                    for frame_id in retried.frame_ids
                ],
                "windows": [],
                "limits": [],
            }
        ),
        batch=retried,
        context=retried_context,
        project=project,
        request_id="retry-second",
        image_bytes=retried_context.image_bytes,
    )
    run.accept(result)
    assert run.result_count == 2
    text = run.coverage().text(plan)
    assert "failed:" not in text
