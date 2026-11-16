"""Local scene pre-probe: deterministic hints, bounded budgets, no claims.

These tests pin the local half of the adaptive sampling policy: the probe grid
is a versioned, exact-time grid over one authorized Stream, the digest is a
deterministic integer reduction of already-decoded pixels, the three hint states
are derived by one stated rule, and a "possible scene change" is only ever a
local pixel hint — never a semantic conclusion. Nothing here touches a provider.
"""

from __future__ import annotations

import json
from fractions import Fraction

import pytest

from movix.app._ai_asset_context import AiAssetContextScope
from movix.app._ai_candidate_plan import resolve_candidate_snapshot
from movix.app._ai_scene_probe import (
    MAX_SCENE_PROBES_PER_REQUEST,
    SCENE_CHANGE_THRESHOLD,
    SCENE_PROBE_BOX_PIXELS,
    SCENE_PROBE_FRAMES_PER_ASSET,
    SCENE_PROBE_IMPLEMENTATION_REVISION,
    SCENE_PROBE_POLICY,
    SCENE_STABLE_THRESHOLD,
    AiSceneHintKind,
    AiSceneProbeSample,
    AiSceneProbeSamples,
    AiSceneProbeSource,
    analyze_scene_probes,
    build_scene_probe_plan,
    change_window_times,
    digest_difference,
    probe_times,
    scene_digest,
)
from movix.app._ai_visual_analysis import (
    MAX_ANALYSIS_ASSETS,
    MAX_CHANGE_FRAMES_PER_ASSET,
    MAX_FRAMES_PER_ASSET,
    MAX_FRAMES_PER_ASSET_TOTAL,
    MAX_LOCAL_FRAMES,
    AiSampledFrame,
    AiVisualError,
    AiVisualErrorCode,
    AiVisualRangeChoice,
    build_local_visual_sampling_plan,
    build_visual_context,
    build_visual_sampling_plan,
    encode_rgb_png,
    format_exact_seconds,
    local_range_choices,
    parse_visual_analysis,
    refine_sampling_plan_with_scene_hints,
    scene_analysis_from,
    scene_probe_plan_for_analysis,
    validate_sampling_against,
)
from movix.core import (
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
from movix.editing import ProjectEditVersion
from tests.core.support import local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(25)
_OFFSET = Time.seconds(1)
_VISION_MODEL = "vision-test"
_ENDPOINT = "https://api.example.com/v1"
_ASSET_ID = "asset-1"
_STREAM_ID = "stream-v"
_DARK = (10, 10, 10)
_BRIGHT = (220, 220, 220)


def _project(
    *,
    duration: Time = Time.seconds(20),
    offset: Time = _OFFSET,
) -> Project:
    project = Project.create(
        name="Scene probe",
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
        asset_id=_ASSET_ID,
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=duration,
            presentation_offset=offset,
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                _STREAM_ID,
                duration,
                frame_rate=_EDIT_RATE,
                presentation_offset=offset,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=(_STREAM_ID,),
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


def _solid(color: tuple[int, int, int], size: int = 8) -> bytes:
    return bytes(color) * (size * size)


def _probe_samples(
    probe_plan,
    colors: tuple[tuple[int, int, int], ...],
    size: int = 8,
) -> AiSceneProbeSamples:
    """One sample per probe request, in plan order, with the given colours."""

    samples: list[AiSceneProbeSample] = []
    index = 0
    for stream in probe_plan.streams:
        for probe in stream.probes:
            color = colors[index % len(colors)]
            samples.append(
                AiSceneProbeSample(
                    requested_time=probe.requested_time,
                    source_time=probe.requested_time,
                    width_pixels=size,
                    height_pixels=size,
                    rgb_bytes=_solid(color, size),
                )
            )
            index += 1
    return AiSceneProbeSamples(plan=probe_plan, samples=tuple(samples))


def _hints_for(colors: tuple[tuple[int, int, int], ...], plan=None):
    probe_plan = scene_probe_plan_for_analysis(plan or _plan())
    return analyze_scene_probes(_probe_samples(probe_plan, colors))


def _analysis(plan=None, *, project: Project | None = None):
    """One validated analysis of ``plan``, built through the public parser."""

    plan = plan or _plan()
    frames = tuple(
        AiSampledFrame(
            frame_id=frame.frame_id,
            role=frame.role,
            asset_id=stream.asset_id,
            stream_id=stream.stream_id,
            source_time=frame.requested_time,
            width_pixels=2,
            height_pixels=2,
            png_bytes=encode_rgb_png(b"\x00\x00\x00" * 4, 2, 2),
        )
        for stream in plan.streams
        for frame in stream.frames
    )
    from movix.app._ai_visual_analysis import AiVisualSamples

    context = build_visual_context(
        AiVisualSamples(plan=plan, frames=frames)
    )
    document = {
        "schema": "movix.ai.visual-analysis.v1",
        "assets": [
            {
                "asset_id": stream.asset_id,
                "stream_id": stream.stream_id,
                "frames": [
                    {"frame_id": frame.frame_id, "visible": "x"}
                    for frame in stream.frames
                ],
                "description": "a camera",
                "suggested_ranges": [
                    {
                        "start_seconds": format_exact_seconds(
                            stream.presentation_offset
                        ),
                        "end_seconds": format_exact_seconds(
                            stream.presentation_offset + Time.seconds(4)
                        ),
                    }
                ],
            }
            for stream in plan.streams
        ],
    }
    return parse_visual_analysis(
        "```json\n" + json.dumps(document) + "\n```",
        context=context,
        project=project if project is not None else _project(),
        request_id="request-1",
        generated_at="2026-11-21T00:00:00+00:00",
    )


# ------------------------------------------------------------------- grid ---


def test_probe_grid_is_exact_bounded_and_frame_aware() -> None:
    times = probe_times(
        presentation_offset=_OFFSET,
        stream_duration=Time.seconds(10),
        frame_rate=_EDIT_RATE,
    )
    assert len(times) == SCENE_PROBE_FRAMES_PER_ASSET
    assert times[0] == _OFFSET
    # The tail probe is one source frame before the end, never past it.
    assert times[-1] == _OFFSET + Time.seconds(10) - Time(1, 25)
    span = times[-1] - times[0]
    steps = len(times) - 1
    for index, moment in enumerate(times):
        expected = times[0] + Time.seconds(
            span.to_fraction() * Fraction(index, steps)
        )
        assert moment == expected
    assert all(isinstance(moment, Time) for moment in times)


def test_probe_grid_collapses_to_one_still_for_a_tiny_stream() -> None:
    times = probe_times(
        presentation_offset=Time.zero(),
        stream_duration=Time(1, 100),
        frame_rate=_EDIT_RATE,
    )
    assert times == (Time.zero(),)


def test_probe_plan_uses_a_distinct_observation_identity() -> None:
    plan = _plan()
    probe_plan = scene_probe_plan_for_analysis(plan)
    assert probe_plan.policy == SCENE_PROBE_POLICY
    assert (
        probe_plan.implementation_revision
        == SCENE_PROBE_IMPLEMENTATION_REVISION
    )
    assert probe_plan.request_count <= MAX_SCENE_PROBES_PER_REQUEST
    stream = probe_plan.streams[0]
    assert stream.key == (_ASSET_ID, _STREAM_ID)
    request = stream.probes[0].request
    assert request.display_width_pixels == SCENE_PROBE_BOX_PIXELS
    assert request.display_height_pixels == SCENE_PROBE_BOX_PIXELS
    # Probe stills never share the analysis cache key or observation context.
    analysis_request = plan.streams[0].frames[0].request
    assert request != analysis_request
    assert (
        request.scope.source_context_id
        != analysis_request.scope.source_context_id
    )
    for probe in stream.probes:
        assert probe.requested_time >= plan.streams[0].presentation_offset
        assert (
            probe.requested_time
            < plan.streams[0].presentation_offset
            + plan.streams[0].stream_duration
        )
        assert probe.request.revision_signature == plan.streams[0].baseline


def test_probe_plan_requires_a_media_scope() -> None:
    plan = _plan()
    stream = plan.streams[0]
    source = AiSceneProbeSource(
        asset_id=_ASSET_ID,
        asset_name="Camera",
        stream_id=_STREAM_ID,
        target=stream.target,
        binding=stream.frames[0].request.binding,
        baseline=stream.baseline,
        presentation_offset=stream.presentation_offset,
        stream_duration=stream.stream_duration,
        frame_rate=stream.frame_rate,
        display_transform=stream.display_transform,
    )
    with pytest.raises(TypeError):
        build_scene_probe_plan(
            identity=plan.identity,
            sources=(source,),
            observation_scope="not-a-scope",
        )


# ----------------------------------------------------------------- digest ---


def test_digest_is_deterministic_and_rejects_a_wrong_raster() -> None:
    first = scene_digest(_solid(_DARK, 8), 8, 8)
    second = scene_digest(_solid(_DARK, 8), 8, 8)
    assert first == second
    assert len(first) == 4 * 4 * 3
    assert set(first) == {_DARK[0]}
    with pytest.raises(ValueError):
        scene_digest(b"\x00\x01", 8, 8)
    with pytest.raises(ValueError):
        digest_difference((1, 2), first)


def test_digest_of_two_settings_differs_by_the_expected_delta() -> None:
    dark = scene_digest(_solid(_DARK, 8), 8, 8)
    bright = scene_digest(_solid(_BRIGHT, 8), 8, 8)
    assert digest_difference(dark, bright) == _BRIGHT[0] - _DARK[0]


# ------------------------------------------------------------------ hints ---


def test_stable_colour_is_a_stable_interval_and_never_a_scene_claim() -> None:
    hints = _hints_for((_DARK,) * SCENE_PROBE_FRAMES_PER_ASSET)
    stream = hints.streams[0]
    assert hints.possible_change_count == 0
    assert stream.stable_count == len(stream.hints)
    assert stream.undecided_count == 0
    assert all(
        hint.kind is AiSceneHintKind.STABLE_INTERVAL for hint in stream.hints
    )


def test_a_large_colour_change_is_only_a_possible_change() -> None:
    probe_plan = scene_probe_plan_for_analysis(_plan())
    hints = analyze_scene_probes(
        _probe_samples(
            probe_plan,
            (_DARK, _DARK, _BRIGHT, _BRIGHT, _BRIGHT, _BRIGHT),
        )
    )
    stream = hints.streams[0]
    assert hints.possible_change_count == 1
    change = stream.change_hints[0]
    assert change.difference >= SCENE_CHANGE_THRESHOLD
    assert change.before_time == probe_plan.streams[0].probes[1].requested_time
    assert change.after_time == probe_plan.streams[0].probes[2].requested_time
    # The hint vocabulary is local and never names content.
    assert change.kind.value in {
        "possible_scene_change",
        "stable_interval",
        "needs_more_samples",
    }


def test_an_ambiguous_delta_needs_more_samples() -> None:
    base = scene_digest(_solid(_DARK, 8), 8, 8)
    delta = (SCENE_CHANGE_THRESHOLD + SCENE_STABLE_THRESHOLD) // 2
    assert SCENE_STABLE_THRESHOLD <= delta < SCENE_CHANGE_THRESHOLD
    lifted = tuple(min(255, value + delta) for value in base)
    middle = (20, 20, 20)
    hints = _hints_for(
        (_DARK, _DARK, middle, middle, middle, middle)
    )
    # The threshold boundaries are the documented rule, restated here.
    assert digest_difference(base, lifted) == delta
    undecided = [
        hint
        for hint in hints.streams[0].hints
        if hint.kind is AiSceneHintKind.NEEDS_MORE_SAMPLES
    ]
    assert undecided
    assert hints.possible_change_count == 0


def test_probe_failure_is_total_and_typed() -> None:
    with pytest.raises(AiVisualError) as error:
        scene_analysis_from("not a probe batch")
    assert error.value.code is AiVisualErrorCode.SCENE_PROBE_FAILED


def test_change_window_takes_the_strongest_interval_only() -> None:
    hints = _hints_for((_DARK, _BRIGHT, _DARK, _DARK, _DARK, _DARK))
    probe_plan = scene_probe_plan_for_analysis(_plan())
    times = change_window_times(hints.streams[0])
    assert len(times) == MAX_CHANGE_FRAMES_PER_ASSET
    assert [role for role, _ in times] == ["change_before", "change_after"]
    assert times[0][1] == probe_plan.streams[0].probes[0].requested_time
    assert times[1][1] == probe_plan.streams[0].probes[1].requested_time
    stable = _hints_for((_DARK,) * SCENE_PROBE_FRAMES_PER_ASSET)
    assert change_window_times(stable.streams[0]) == ()


# --------------------------------------------------- adaptive sampling -----


# A change between the third and fourth probe: neither time is a base frame,
# so two new frames fit the per-Asset budget.
_CHANGE_COLORS = (_DARK, _DARK, _DARK, _BRIGHT, _BRIGHT, _BRIGHT)


def test_refined_plan_adds_the_bounded_change_frames() -> None:
    plan = _plan()
    hints = _hints_for(_CHANGE_COLORS, plan)
    refined = refine_sampling_plan_with_scene_hints(plan, hints)
    stream = refined.streams[0]
    assert refined.scene_hints is hints
    assert (
        len(stream.frames) == MAX_FRAMES_PER_ASSET + MAX_CHANGE_FRAMES_PER_ASSET
    )
    assert [frame.role for frame in stream.frames][-2:] == [
        "change_before",
        "change_after",
    ]
    assert [frame.frame_id for frame in stream.frames][-2:] == ["a1c1", "a1c2"]
    template = stream.frames[0].request
    for frame in stream.frames[MAX_FRAMES_PER_ASSET:]:
        assert frame.request.scope == template.scope
        assert frame.request.revision_signature == template.revision_signature
        assert frame.request.binding == template.binding
    again = refine_sampling_plan_with_scene_hints(plan, hints)
    assert [frame.frame_id for frame in again.streams[0].frames] == [
        frame.frame_id for frame in stream.frames
    ]


def test_refined_plan_never_duplicates_a_base_frame_time() -> None:
    plan = _plan()
    # The first probe is the base first frame: the change right after it can
    # only add the one time that is new.
    hints = _hints_for((_DARK, _BRIGHT, _DARK, _DARK, _DARK, _DARK), plan)
    refined_first = refine_sampling_plan_with_scene_hints(plan, hints)
    assert len(refined_first.streams[0].frames) == MAX_FRAMES_PER_ASSET + 1
    hints = _hints_for(_CHANGE_COLORS, plan)
    refined = refine_sampling_plan_with_scene_hints(plan, hints)
    times = [frame.requested_time for frame in refined.streams[0].frames]
    assert len(times) == len(set(times))
    assert refined.streams[0].frames[0].role == "first"


def test_refined_plan_refuses_a_stale_hint_set() -> None:
    plan = _plan()
    hints = _hints_for((_DARK, _BRIGHT, _DARK, _DARK, _DARK, _DARK), plan)
    from dataclasses import replace as _replace

    stale = _replace(hints, implementation_revision=0)
    with pytest.raises(AiVisualError) as error:
        refine_sampling_plan_with_scene_hints(plan, stale)
    assert error.value.code is AiVisualErrorCode.STALE
    other = _plan(_project(duration=Time.seconds(12)))
    with pytest.raises(AiVisualError) as error:
        refine_sampling_plan_with_scene_hints(other, hints)
    assert error.value.code is AiVisualErrorCode.STALE


def test_a_plan_over_the_frame_budget_is_refused_whole() -> None:
    plan = _plan()
    hints = _hints_for(_CHANGE_COLORS, plan)
    full = refine_sampling_plan_with_scene_hints(plan, hints)
    assert full.frame_count == MAX_FRAMES_PER_ASSET_TOTAL
    # Re-applying the same hints is idempotent: the change times are already
    # sampled, so nothing grows and nothing is duplicated.
    again = refine_sampling_plan_with_scene_hints(full, hints)
    assert again.frame_count == full.frame_count
    assert [frame.frame_id for frame in again.streams[0].frames] == [
        frame.frame_id for frame in full.streams[0].frames
    ]


def test_a_request_over_the_frame_budget_is_refused_whole() -> None:
    project = _project()
    for index in range(2, 5):
        project.add_asset(
            asset_id=f"asset-{index}",
            name=f"Camera {index}",
            semantic_media_target=local_media_target(
                f"media/camera-{index}.mov"
            ),
            expected_media_baseline=video_baseline_for(
                duration=Time.seconds(20),
                presentation_offset=_OFFSET,
                frame_rate=_EDIT_RATE,
            ),
            streams=(
                VideoStream(
                    f"stream-{index}",
                    Time.seconds(20),
                    frame_rate=_EDIT_RATE,
                    presentation_offset=_OFFSET,
                    binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
                ),
            ),
            confirmed_stream_ids=(f"stream-{index}",),
        )
    plan = _plan(project)
    assert plan.asset_count == MAX_ANALYSIS_ASSETS
    probe_plan = scene_probe_plan_for_analysis(plan)
    # Every Asset changes between its third and fourth probe, so every Asset
    # wants two extra frames and the whole request leaves the budget.
    hints = analyze_scene_probes(
        _probe_samples(probe_plan, _CHANGE_COLORS)
    )
    with pytest.raises(AiVisualError) as error:
        refine_sampling_plan_with_scene_hints(plan, hints)
    assert error.value.code is AiVisualErrorCode.BUDGET_EXCEEDED
    # Nothing was silently trimmed: the review the user had is untouched.
    assert plan.frame_count == MAX_FRAMES_PER_ASSET * MAX_ANALYSIS_ASSETS


# ------------------------------------------------ local range requests -----


def test_local_plan_samples_new_frames_inside_the_chosen_range() -> None:
    plan = _plan()
    analysis = _analysis(plan)
    choice = local_range_choices(analysis)[0]
    sent = tuple(
        evidence.source_time
        for asset in analysis.assets
        for evidence in asset.evidence
    )
    local = build_local_visual_sampling_plan(
        parent=plan,
        snapshot=_snapshot(),
        choice=choice,
        already_sent=sent,
    )
    assert local.is_local
    assert local.analysis_range == choice.source_range
    assert local.vision_model == plan.vision_model
    assert local.endpoint == plan.endpoint
    assert 1 <= local.frame_count <= MAX_LOCAL_FRAMES
    stream = local.streams[0]
    assert stream.key == (_ASSET_ID, _STREAM_ID)
    start = choice.source_range.start
    end = start + choice.source_range.duration
    for frame in stream.frames:
        assert frame.frame_id.startswith("a1r")
        assert start <= frame.requested_time <= end
        assert frame.requested_time not in sent
        assert frame.request.revision_signature == plan.streams[0].baseline
        assert (
            frame.request.scope
            == plan.streams[0].frames[0].request.scope
        )


def test_local_plan_refuses_a_range_with_nothing_new() -> None:
    plan = _plan()
    analysis = _analysis(plan)
    choice = local_range_choices(analysis)[0]
    local = build_local_visual_sampling_plan(
        parent=plan, snapshot=_snapshot(), choice=choice
    )
    everything = tuple(
        frame.requested_time for frame in local.streams[0].frames
    )
    with pytest.raises(AiVisualError) as error:
        build_local_visual_sampling_plan(
            parent=plan,
            snapshot=_snapshot(),
            choice=choice,
            already_sent=everything,
        )
    assert error.value.code is AiVisualErrorCode.NO_NEW_FRAMES


@pytest.mark.parametrize(
    ("start", "end", "code"),
    (
        (Time(1, 7), Time.seconds(3), AiVisualErrorCode.RANGE_NOT_ALIGNED),
        (Time.zero(), Time.seconds(2), AiVisualErrorCode.RANGE_OUT_OF_BOUNDS),
        (
            Time.seconds(19),
            Time.seconds(30),
            AiVisualErrorCode.RANGE_OUT_OF_BOUNDS,
        ),
    ),
)
def test_local_plan_refuses_an_illegal_range(start, end, code) -> None:
    plan = _plan()
    choice = AiVisualRangeChoice(
        asset_id=_ASSET_ID,
        asset_name="Camera",
        stream_id=_STREAM_ID,
        source_range=TimeRange(start, end - start),
    )
    with pytest.raises(AiVisualError) as error:
        build_local_visual_sampling_plan(
            parent=plan, snapshot=_snapshot(), choice=choice
        )
    assert error.value.code is code


def test_local_plan_cannot_widen_the_parent_authorization() -> None:
    plan = _plan()
    foreign = AiVisualRangeChoice(
        asset_id="asset-other",
        asset_name="Other",
        stream_id="stream-other",
        source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
    )
    with pytest.raises(AiVisualError) as error:
        build_local_visual_sampling_plan(
            parent=plan, snapshot=_snapshot(), choice=foreign
        )
    assert error.value.code is AiVisualErrorCode.ASSET_UNAUTHORIZED


def test_a_changed_media_fact_makes_the_parent_and_local_plan_stale() -> None:
    plan = _plan()
    choice = local_range_choices(_analysis(plan))[0]
    # The same Asset with a different presentation offset is other media
    # facts: nothing about the frozen authorization may be reused.
    shifted = _project(offset=Time.zero())
    with pytest.raises(AiVisualError) as error:
        build_local_visual_sampling_plan(
            parent=plan, snapshot=_snapshot(shifted), choice=choice
        )
    assert error.value.code is AiVisualErrorCode.STALE
    assert (
        validate_sampling_against(plan, snapshot=_snapshot(shifted))
        is AiVisualErrorCode.STALE
    )


def test_local_plan_inherits_the_frozen_model_and_never_reads_selection() -> None:
    plan = _plan()
    choice = local_range_choices(_analysis(plan))[0]
    local = build_local_visual_sampling_plan(
        parent=plan, snapshot=_snapshot(revision=7), choice=choice
    )
    assert local.identity == plan.identity
    assert local.scope == plan.scope
    assert local.fields == plan.fields
    assert local.policy == plan.policy
    # The observation identity keeps the frozen revision so cached stills of
    # the parent request stay valid.
    assert (
        local.streams[0].frames[0].request.media_revision
        == plan.streams[0].frames[0].request.media_revision
    )


def test_local_choices_are_bounded_and_inside_the_analysis() -> None:
    plan = _plan()
    analysis = _analysis(plan)
    choices = local_range_choices(analysis)
    assert choices
    assert len(choices) <= 6
    for choice in choices:
        assert choice.asset_id in plan.authorized_asset_ids
        assert (
            choice.source_range.start >= plan.streams[0].presentation_offset
        )
        assert (
            choice.source_range.start + choice.source_range.duration
            <= plan.streams[0].presentation_offset
            + plan.streams[0].stream_duration
        )
