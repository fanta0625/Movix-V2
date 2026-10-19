"""Export plan consumes Program's per-frame animated Transform / Opacity.

Owner: ``movix.export``. The offline plan is built from the single Program
evaluation, so an animated parameter must appear as distinct per-frame layer
values rather than one frozen first-frame value.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AnimatableParameter,
    ClipAnimation,
    ClipCompositing,
    ClipTransform,
    ParameterTrack,
    ScalarKeyframe,
    Time,
    TrackKind,
)
from movix.export.models import ExportPresetId
from movix.export.planning import build_export_plan

from tests.export.support import make_export_program
from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_video,
    make_project,
)


def test_export_plan_carries_per_frame_animated_opacity() -> None:
    project = make_project()
    add_asset(project, asset_id="asset", video_id="stream")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="asset",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time(1, 1),
        compositing=ClipCompositing(
            transform=ClipTransform(),
            opacity=Fraction(1),
            animation=ClipAnimation(
                opacity=ParameterTrack(
                    AnimatableParameter.OPACITY,
                    (
                        ScalarKeyframe("k0", Time.zero(), Fraction(1)),
                        ScalarKeyframe("k1", Time(1, 1), Fraction(0)),
                    ),
                )
            ),
        ),
    )
    project.validate()
    plan = build_export_plan(
        make_export_program(project, project.timeline.id),
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    opacities = [
        segment.video_layers[0].opacity
        for segment in plan.segments
        if segment.video_layers
    ]
    assert opacities[0] == Fraction(1)
    assert opacities[-1] == Fraction(1, 25)
    assert len(set(opacities)) == len(opacities)
    assert len(opacities) == 25
