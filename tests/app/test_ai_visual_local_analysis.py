"""Local re-analysis requests: freeze, validate, supplement, keep the old result.

These tests pin the local half of the visual-analysis contract: a local range
request is its own authorization (one already authorized Stream, inside the
parent's own interval, with the parent's frozen model and endpoint), it sends
only frames that were not already sent, its answer may only speak about that
interval, and an accepted answer *supplements* the existing analysis instead of
replacing the text the user already reviewed. Nothing here touches the Project.
"""

from __future__ import annotations

import json
from fractions import Fraction

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import resolve_candidate_snapshot
from movix.app._ai_visual_analysis import (
    MAX_LIST_ENTRIES,
    MAX_LOCAL_FRAMES,
    VISUAL_ANALYSIS_SCHEMA,
    AiAssetAnalysis,
    AiSampledFrame,
    AiVisualAnalysisOwner,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualRangeChoice,
    build_local_visual_sampling_plan,
    build_supplement,
    build_visual_context,
    build_visual_sampling_plan,
    encode_rgb_png,
    format_exact_seconds,
    parse_visual_analysis,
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
    VideoStream,
)
from movix.editing import ProjectEditVersion
from tests.core.support import local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(25)
_OFFSET = Time.seconds(1)
_VISION_MODEL = "vision-test"
_ENDPOINT = "https://api.example.com/v1"


def _project() -> Project:
    project = Project.create(
        name="Local analysis",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream("stream-a1", Time.seconds(20), 48_000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    return project


def _snapshot(project: Project | None = None, *, revision: int = 0):
    return resolve_candidate_snapshot(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project=project if project is not None else _project(),
        edit_version=ProjectEditVersion(
            "session-1", "project-1", "sequence-1", "timeline-1", revision
        ),
    )


def _plan(project: Project | None = None):
    return build_visual_sampling_plan(
        _snapshot(project),
        scope=AiAssetContextScope.PROJECT,
        vision_model=_VISION_MODEL,
        endpoint=_ENDPOINT,
    )


def _samples_for(plan):
    frames = tuple(
        AiSampledFrame(
            frame_id=frame.frame_id,
            role=frame.role,
            asset_id=stream.asset_id,
            stream_id=stream.stream_id,
            source_time=frame.requested_time,
            width_pixels=2,
            height_pixels=2,
            png_bytes=encode_rgb_png(b"\x09\x08\x07" * 4, 2, 2),
        )
        for stream in plan.streams
        for frame in stream.frames
    )
    from movix.app._ai_visual_analysis import AiVisualSamples

    return AiVisualSamples(plan=plan, frames=frames)


def _context(plan):
    return build_visual_context(_samples_for(plan))


def _reply(
    plan,
    *,
    ranges: list[dict[str, str]] | None = None,
    frames: list[dict[str, object]] | None = None,
    description: str = "the interval",
) -> str:
    stream = plan.streams[0]
    document = {
        "schema": VISUAL_ANALYSIS_SCHEMA,
        "assets": [
            {
                "asset_id": stream.asset_id,
                "stream_id": stream.stream_id,
                "frames": frames
                if frames is not None
                else [
                    {"frame_id": frame.frame_id, "visible": "still"}
                    for frame in stream.frames
                ],
                "description": description,
                "suggested_ranges": ranges or [],
            }
        ],
    }
    return "```json\n" + json.dumps(document) + "\n```"


def _base_analysis(project: Project | None = None):
    plan = _plan(project)
    start = _OFFSET + Time.seconds(2)
    end = start + Time.seconds(4)
    reply = _reply(
        plan,
        ranges=[
            {
                "start_seconds": format_exact_seconds(start),
                "end_seconds": format_exact_seconds(end),
                "reason": "the interesting part",
            }
        ],
        description="A long take of one room.",
    )
    project = project if project is not None else _project()
    analysis = parse_visual_analysis(
        reply,
        context=_context(plan),
        project=project,
        request_id="request-base",
        generated_at="2026-11-21T00:00:00+00:00",
    )
    return plan, analysis


def _choice(analysis, index: int = 0) -> AiVisualRangeChoice:
    from movix.app._ai_visual_analysis import local_range_choices

    return local_range_choices(analysis)[index]


def _local(plan, analysis, *, project: Project | None = None):
    choice = _choice(analysis)
    already = tuple(
        evidence.source_time
        for asset in analysis.assets
        for evidence in asset.evidence
    )
    return build_local_visual_sampling_plan(
        parent=plan,
        snapshot=_snapshot(project),
        choice=choice,
        already_sent=already,
    )


def _local_analysis(local, *, reply: str | None = None, project=None):
    context = _context(local)
    if reply is None:
        start = local.analysis_range.start
        # A sub-range of the re-examined interval, distinct from the base one.
        end = start + Time.seconds(2)
        reply = _reply(
            local,
            ranges=[
                {
                    "start_seconds": format_exact_seconds(start),
                    "end_seconds": format_exact_seconds(end),
                    "reason": "the re-examined interval",
                }
            ],
            description="Closer look at that stretch.",
        )
    return parse_visual_analysis(
        reply,
        context=context,
        project=project if project is not None else _project(),
        request_id="request-local",
        generated_at="2026-11-21T00:05:00+00:00",
    )


# ------------------------------------------------------------- payload ----


def test_local_context_declares_its_interval_and_sends_only_new_frames() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    context = _context(local)
    payload = json.loads(context.prompt.split("\n\n", 1)[1].split(":\n", 1)[1])
    assert payload["request"]["kind"] == "local_range"
    start = format_exact_seconds(local.analysis_range.start)
    end = format_exact_seconds(
        local.analysis_range.start + local.analysis_range.duration
    )
    assert payload["request"]["range_seconds"] == {"start": start, "end": end}
    assert payload["assets"][0]["analyzed_range_seconds"] == {
        "start": start,
        "end": end,
    }
    assert payload["frame_count"] == local.frame_count
    assert len(context.images) == local.frame_count
    assert context.model == plan.vision_model
    # Only the new frames are labelled and sent; no earlier frame is resent.
    sent_times = tuple(
        evidence.source_time
        for asset in analysis.assets
        for evidence in asset.evidence
    )
    for frame in local.streams[0].frames:
        assert frame.requested_time not in sent_times
    labels = [image.label.split(" | ")[0] for image in context.images]
    assert labels == [
        f"frame {frame.frame_id}" for frame in local.streams[0].frames
    ]
    assert "local re-examination" in context.prompt
    assert context.user_text != build_visual_context(
        _samples_for(plan)
    ).user_text
    # A local request never shares the base epoch, so no history is inherited.
    assert context.epoch != build_visual_context(_samples_for(plan)).epoch


def test_local_analysis_refuses_evidence_outside_its_interval() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    end = local.analysis_range.start + local.analysis_range.duration
    # Inside the Stream but outside the re-examined interval: the answer cannot
    # widen what this request was sent for.
    beyond = _reply(
        local,
        ranges=[
            {
                "start_seconds": format_exact_seconds(end),
                "end_seconds": format_exact_seconds(end + Time.seconds(2)),
            }
        ],
    )
    with pytest.raises(AiVisualError) as error:
        _local_analysis(local, reply=beyond)
    assert error.value.code is AiVisualErrorCode.RANGE_OUT_OF_BOUNDS
    legal = _local_analysis(local)
    assert legal.assets[0].suggested_ranges[0].source_range.start == (
        local.analysis_range.start
    )


def test_local_analysis_cannot_reference_a_frame_it_was_not_sent() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    base_frame_id = plan.streams[0].frames[0].frame_id
    reply = _reply(
        local,
        frames=[
            {"frame_id": base_frame_id, "visible": "still"}
            for _ in local.streams[0].frames
        ],
    )
    with pytest.raises(AiVisualError) as error:
        _local_analysis(local, reply=reply)
    assert error.value.code is AiVisualErrorCode.FRAME_UNKNOWN


def test_local_analysis_covers_exactly_the_local_frames() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    reply = _reply(local, frames=[])
    with pytest.raises(AiVisualError) as error:
        _local_analysis(local, reply=reply)
    assert error.value.code is AiVisualErrorCode.FRAME_MISSING
    assert local.frame_count <= MAX_LOCAL_FRAMES


# ------------------------------------------------------------ supplement ----


def test_a_local_supplement_adds_evidence_without_rewriting_the_base_text() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    supplement = build_supplement(_local_analysis(local))
    owner = AiVisualAnalysisOwner()
    owner.present(analysis)
    status = owner.add_supplement(supplement)
    merged = status.analysis
    assert merged is not None
    assert merged.request_id == analysis.request_id
    assert merged.generated_at == analysis.generated_at
    assert len(merged.supplements) == 1
    assert merged.supplements[0].source_range == local.analysis_range
    assert merged.supplements[0].request_id == "request-local"
    asset = merged.assets[0]
    base_asset = analysis.assets[0]
    # The Asset description is the base one: a supplement never rewrites it.
    assert asset.description == base_asset.description
    assert len(asset.evidence) == (
        len(base_asset.evidence) + len(supplement.asset.evidence)
    )
    parts = [evidence.part for evidence in asset.evidence]
    assert parts.count("base") == len(base_asset.evidence)
    assert parts.count("local_range") == len(supplement.asset.evidence)
    # Evidence stays ordered by exact source time.
    times = [evidence.source_time.to_fraction() for evidence in asset.evidence]
    assert times == sorted(times)
    assert len(asset.suggested_ranges) == 2
    assert merged.frame_count == len(asset.evidence)
    assert merged.binding is plan


def test_merging_is_deduplicated_and_capped() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    supplement = build_supplement(_local_analysis(local))
    asset = supplement.asset
    noisy = AiAssetAnalysis(
        asset_id=asset.asset_id,
        asset_name=asset.asset_name,
        stream_id=asset.stream_id,
        description=asset.description,
        tags=asset.tags + asset.tags + analysis.assets[0].tags,
        evidence=asset.evidence,
        suggested_ranges=asset.suggested_ranges,
        limits=asset.limits + asset.limits + analysis.assets[0].limits,
        uncertain=asset.uncertain,
    )
    from movix.app._ai_visual_analysis import AiVisualSupplement, with_supplement

    noisy_supplement = AiVisualSupplement(
        request_id=supplement.request_id,
        generated_at=supplement.generated_at,
        context=supplement.context,
        asset=noisy,
        unsupported=supplement.unsupported,
    )
    merged = with_supplement(analysis, noisy_supplement)
    merged_asset = merged.assets[0]
    assert len(merged_asset.tags) == len(set(merged_asset.tags))
    assert len(merged_asset.limits) <= MAX_LIST_ENTRIES
    assert len(merged_asset.uncertain) == len(
        set(merged_asset.uncertain)
    )


def test_a_supplement_needs_an_analysis_and_a_local_context() -> None:
    _plan_value, analysis = _base_analysis()
    owner = AiVisualAnalysisOwner()
    with pytest.raises(AiVisualError) as error:
        owner.add_supplement(build_supplement(_local_analysis(
            _local(analysis.binding, analysis)
        )))
    assert error.value.code is AiVisualErrorCode.STALE
    with pytest.raises(ValueError):
        build_supplement(analysis)
    owner.present(analysis)
    owner.invalidate(AiVisualErrorCode.STALE)
    with pytest.raises(AiVisualError) as error:
        owner.add_supplement(
            build_supplement(_local_analysis(_local(analysis.binding, analysis)))
        )
    assert error.value.code is AiVisualErrorCode.STALE
    # The blocked analysis is still presented, never silently dropped.
    assert owner.status.analysis is analysis


def test_a_new_base_analysis_drops_the_previous_supplements() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    owner = AiVisualAnalysisOwner()
    owner.present(analysis)
    owner.add_supplement(build_supplement(_local_analysis(local)))
    assert owner.status.analysis.supplements
    fresh = parse_visual_analysis(
        _reply(plan),
        context=_context(plan),
        project=_project(),
        request_id="request-base-2",
        generated_at="2026-11-21T00:10:00+00:00",
    )
    status = owner.present(fresh)
    assert status.analysis.supplements == ()
    assert status.analysis.request_id == "request-base-2"


def test_a_closed_tab_cannot_accept_a_late_supplement() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    supplement = build_supplement(_local_analysis(local))
    owner = AiVisualAnalysisOwner()
    owner.present(analysis)
    owner.close()
    with pytest.raises(AiVisualError) as error:
        owner.add_supplement(supplement)
    assert error.value.code is AiVisualErrorCode.CLOSED
    assert owner.status.analysis is None


def test_refresh_validates_the_supplement_plans_too() -> None:
    plan, analysis = _base_analysis()
    local = _local(plan, analysis)
    owner = AiVisualAnalysisOwner()
    owner.present(analysis)
    owner.add_supplement(build_supplement(_local_analysis(local)))
    assert owner.refresh(snapshot=_snapshot()).blocked is None
    other = Project.create(
        name="Other",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    status = owner.refresh(snapshot=_snapshot(other))
    assert status.blocked is AiVisualErrorCode.STALE
    assert status.applicable is False


def test_generated_at_and_request_identity_travel_with_the_result() -> None:
    plan, analysis = _base_analysis()
    assert analysis.generated_at == "2026-11-21T00:00:00+00:00"
    assert analysis.request_id == "request-base"
    local = _local(plan, analysis)
    supplement = build_supplement(_local_analysis(local))
    assert supplement.generated_at == "2026-11-21T00:05:00+00:00"
    assert supplement.request_id == "request-local"
    assert supplement.asset.evidence
    assert all(
        evidence.part == "local_range"
        for evidence in supplement.asset.evidence
    )
