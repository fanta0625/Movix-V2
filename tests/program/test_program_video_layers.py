"""Focused ordered video-layer semantics and capability predicates."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    ProgramSegment,
    ProgramSourceKey,
    ProgramVideoLayer,
    evaluate_full_program,
    evaluate_program_at,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_video,
    make_correlation,
    make_project,
)
from movix.program.evaluation import _program_video_layers_can_merge


def _success(result: object) -> ProgramEvaluationSuccess:
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _kinds(result: ProgramEvaluationSuccess) -> set[ProgramCapabilityKind]:
    return {
        requirement.kind for requirement in result.capability_requirements
    }


def _project_with_video(
    compositing: ClipCompositing | None = None,
) -> object:
    project = make_project()
    add_asset(project, asset_id="video", video_id="video-stream")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="video",
        stream_id="video-stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(2),
        compositing=compositing,
    )
    return project


def test_single_identity_layer_requires_clip_transform_only() -> None:
    project = _project_with_video()
    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    kinds = _kinds(result)
    assert ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM in kinds
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE not in kinds
    requirements = [
        requirement
        for requirement in result.capability_requirements
        if requirement.kind is ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM
    ]
    assert len(requirements) == 1
    assert requirements[0].source == ProgramSourceKey(
        "video", "video-stream", StreamKind.VIDEO
    )
    assert requirements[0].transform == ClipTransform()


def test_single_layer_non_identity_transform_does_not_composite() -> None:
    compositing = ClipCompositing(
        transform=ClipTransform(scale=Fraction(2)),
    )
    project = _project_with_video(compositing)
    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    kinds = _kinds(result)
    assert ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM in kinds
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE not in kinds
    layer = result.semantics.segments[0].video_layers[0]
    assert layer.transform == ClipTransform(scale=Fraction(2))


def test_single_layer_horizontal_mirror_rides_the_clip_transform() -> None:
    """The mirror is part of the Clip Transform every consumer receives."""

    compositing = ClipCompositing(
        transform=ClipTransform(mirror_horizontal=True),
    )
    project = _project_with_video(compositing)
    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )

    kinds = _kinds(result)
    # A mirror alone is still a single idempotent Clip Transform: it must not
    # be reported as a second compositing or effect capability.
    assert ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM in kinds
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE not in kinds
    assert ProgramCapabilityKind.VIDEO_EFFECT_STACK not in kinds
    layer = result.semantics.segments[0].video_layers[0]
    assert layer.transform.mirror_horizontal is True
    requirements = [
        requirement
        for requirement in result.capability_requirements
        if requirement.kind is ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM
    ]
    assert len(requirements) == 1
    assert requirements[0].transform == ClipTransform(mirror_horizontal=True)
    # Mirrored and unmirrored layers of the same source are distinct
    # capability requirements, not one silently deduplicated entry.
    plain_project = _project_with_video()
    plain = _success(
        evaluate_full_program(
            plain_project, correlation=make_correlation(plain_project)
        )
    )
    assert requirements[0].transform != ClipTransform()
    assert plain.capability_requirements != result.capability_requirements


def test_two_clips_of_one_source_differing_only_by_mirror_stay_distinct() -> None:
    """The mirror is part of the canonical capability key."""

    project = make_project()
    add_asset(project, asset_id="shared", video_id="stream")
    add_track(project, "v1", TrackKind.MEDIA)
    add_track(project, "v2", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="shared",
        stream_id="stream",
        clip_id="plain",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    insert_video(
        project,
        track_id="v2",
        asset_id="shared",
        stream_id="stream",
        clip_id="mirrored",
        at=Time.zero(),
        duration=Time.seconds(2),
        compositing=ClipCompositing(
            transform=ClipTransform(mirror_horizontal=True)
        ),
    )

    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )

    requirements = [
        requirement
        for requirement in result.capability_requirements
        if requirement.kind is ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM
    ]
    assert len(requirements) == 2
    assert {
        requirement.transform.mirror_horizontal for requirement in requirements
    } == {False, True}
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in _kinds(result)


def test_single_layer_opacity_triggers_layer_composite() -> None:
    compositing = ClipCompositing(opacity=Fraction(1, 2))
    project = _project_with_video(compositing)
    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    kinds = _kinds(result)
    assert ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM in kinds
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in kinds
    layer = result.semantics.segments[0].video_layers[0]
    assert layer.opacity == Fraction(1, 2)
    assert layer.blend_mode is ClipBlendMode.NORMAL


def test_two_overlapping_layers_are_ordered_bottom_to_top_and_composite() -> None:
    project = make_project()
    add_asset(project, asset_id="lower", video_id="stream")
    add_asset(project, asset_id="upper", video_id="stream")
    add_track(project, "v1", TrackKind.MEDIA)
    add_track(project, "v2", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="lower",
        stream_id="stream",
        clip_id="lower-clip",
        at=Time.zero(),
        duration=Time.seconds(3),
    )
    insert_video(
        project,
        track_id="v2",
        asset_id="upper",
        stream_id="stream",
        clip_id="upper-clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )

    result = _success(
        evaluate_full_program(project, correlation=make_correlation(project))
    )
    kinds = _kinds(result)
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in kinds
    # Two unique video sources each require the Clip transform.
    assert sum(
        requirement.kind is ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM
        for requirement in result.capability_requirements
    ) == 2

    overlapping = [
        segment
        for segment in result.semantics.segments
        if len(segment.video_layers) == 2
    ]
    assert len(overlapping) == 1
    segment = overlapping[0]
    assert tuple(layer.clip_id for layer in segment.video_layers) == (
        "lower-clip",
        "upper-clip",
    )
    assert segment.timeline_range == TimeRange(
        Time.seconds(1), Time.seconds(1)
    )


def test_instant_query_reports_layer_composite_for_two_layers() -> None:
    project = make_project()
    add_asset(project, asset_id="lower", video_id="stream")
    add_asset(project, asset_id="upper", video_id="stream")
    add_track(project, "v1", TrackKind.MEDIA)
    add_track(project, "v2", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="lower",
        stream_id="stream",
        clip_id="lower-clip",
        at=Time.zero(),
        duration=Time.seconds(3),
    )
    insert_video(
        project,
        track_id="v2",
        asset_id="upper",
        stream_id="stream",
        clip_id="upper-clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )

    result = _success(
        evaluate_program_at(
            project,
            correlation=make_correlation(project),
            at=Time(3, 2),
        )
    )
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in _kinds(result)
    assert len(result.semantics.video_layers) == 2


def _layer(
    *,
    element_id: str,
    transform: ClipTransform | None = None,
    opacity: Fraction = Fraction(1),
    source_start: Time = Time.zero(),
) -> ProgramVideoLayer:
    return ProgramVideoLayer(
        track_id="v1",
        clip_id="clip",
        element_id=element_id,
        source=ProgramSourceKey("asset", "stream", StreamKind.VIDEO),
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        source_range=TimeRange(source_start, Time.seconds(1)),
        conform=ConformPolicy.NONE,
        transform=transform or ClipTransform(),
        opacity=opacity,
        blend_mode=ClipBlendMode.NORMAL,
    )


def test_layer_merge_predicate_requires_identity_affine_and_exact_params() -> None:
    left = _layer(element_id="e", source_start=Time.zero())
    contiguous = _layer(element_id="e", source_start=Time.seconds(1))
    assert _program_video_layers_can_merge((left,), (contiguous,))
    # A different transform/opacity is a real parameter boundary.
    assert not _program_video_layers_can_merge(
        (left,),
        (_layer(element_id="e", source_start=Time.seconds(1), opacity=Fraction(1, 2)),),
    )
    assert not _program_video_layers_can_merge(
        (left,),
        (
            _layer(
                element_id="e",
                source_start=Time.seconds(1),
                transform=ClipTransform(position_x=Fraction(1)),
            ),
        ),
    )
    # Different Element identity never merges.
    assert not _program_video_layers_can_merge(
        (left,),
        (_layer(element_id="other", source_start=Time.seconds(1)),),
    )


def test_program_segment_accepts_ordered_layer_tuple() -> None:
    layer = _layer(element_id="e")
    segment = ProgramSegment(
        timeline_range=layer.timeline_range,
        content_kind=ProgramContentKind.VIDEO_ONLY,
        video_layers=(layer,),
        audio_contributions=(),
    )
    assert segment.video_layers == (layer,)
