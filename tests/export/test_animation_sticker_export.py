"""Real Export consumes the frozen animation resource and shared sticker stage."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from shutil import copy2

import av
import pytest

from movix.core import (
    AnimationPlayback,
    AnimationResource,
    AnimationStickerObject,
    FrameRate,
    GraphicsFade,
    GraphicsTrack,
    Time,
    TimeRange,
    TrackKind,
)
from movix.export import export_with_pyav
from movix.export.errors import ExportPlanError, ExportPlanErrorCode
from movix.media import local_media_target, probe_animation_target
from tests.export.backend_support import (
    MEDIA_ROOT,
    make_backend_project,
    make_backend_request,
)
from tests.export.support import build_test_export_plan, make_export_program
from movix.export.models import ExportPresetId

_ANIMATION = Path(__file__).resolve().parents[1] / "fixtures" / "media" / "animation"


def _resource() -> AnimationResource:
    target = local_media_target((_ANIMATION / "magenta_mover.json").resolve())
    probe = probe_animation_target(target)
    return AnimationResource(
        "animation-1",
        "magenta",
        target,
        probe.content_sha256,
        probe.width,
        probe.height,
        probe.frame_count,
        probe.frame_rate,
    )


def _project_with_sticker():
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=Time.frames(6, FrameRate(25)),
    )
    project.add_animation_resource(_resource())
    project.edit_timeline(timeline_id).add_track(
        track_id="stickers",
        name="Stickers",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(
            (
                AnimationStickerObject(
                    "sticker-1",
                    TimeRange(Time.zero(), Time.frames(6, FrameRate(25))),
                    GraphicsFade(),
                    "animation-1",
                    AnimationPlayback(),
                    Fraction(1, 4),
                    Fraction(1, 4),
                    Fraction(1, 2),
                    Fraction(1),
                ),
            )
        ),
    )
    return project, timeline_id


def test_plan_freezes_the_animation_document() -> None:
    project, timeline_id = _project_with_sticker()
    plan = build_test_export_plan(
        project, timeline_id, ExportPresetId.LANDSCAPE_1080P_V0_1
    )
    resolutions = plan.animation_resolutions
    assert len(resolutions) == 1
    assert resolutions[0].resource.id == "animation-1"
    assert resolutions[0].is_resolved


def test_plan_blocks_a_missing_or_replaced_document(tmp_path: Path) -> None:
    copy = tmp_path / "magenta.json"
    copy2(_ANIMATION / "magenta_mover.json", copy)
    target = local_media_target(copy.resolve())
    probe = probe_animation_target(target)
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=Time.frames(6, FrameRate(25)),
    )
    project.add_animation_resource(
        AnimationResource(
            "animation-1",
            "magenta",
            target,
            probe.content_sha256,
            probe.width,
            probe.height,
            probe.frame_count,
            probe.frame_rate,
        )
    )
    project.edit_timeline(timeline_id).add_track(
        track_id="stickers",
        name="Stickers",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_sticker(),)),
    )
    copy.unlink()
    with pytest.raises(ExportPlanError) as error:
        build_test_export_plan(
            project, timeline_id, ExportPresetId.LANDSCAPE_1080P_V0_1
        )
    assert (
        error.value.code
        is ExportPlanErrorCode.ANIMATION_RESOURCE_UNAVAILABLE
    )


def _sticker() -> AnimationStickerObject:
    return AnimationStickerObject(
        "sticker-1",
        TimeRange(Time.zero(), Time.frames(6, FrameRate(25))),
        GraphicsFade(),
        "animation-1",
        AnimationPlayback(),
        Fraction(1, 4),
        Fraction(1, 4),
        Fraction(1, 2),
        Fraction(1),
    )


def test_real_export_contains_the_sticker_pixels(tmp_path: Path) -> None:
    project, timeline_id = _project_with_sticker()
    target = tmp_path / "sticker.mp4"
    request = make_backend_request(project, timeline_id, target)
    export_with_pyav(request)
    with av.open(str(target)) as container:
        frame = next(container.decode(container.streams.video[0]))
    rgb = frame.reformat(format="rgb24")
    plane = rgb.planes[0]
    payload = bytes(plane)

    # The sticker is a 32px magenta square in a 64px composition, placed at a
    # quarter of the canvas with a half-width footprint. Its centre is therefore
    # at 25% + 25% = 50% of the canvas.
    x = rgb.width // 2
    y = rgb.height // 2
    offset = y * plane.line_size + x * 3
    red, green, blue = payload[offset : offset + 3]
    assert red > 150 and blue > 150 and green < 100, (red, green, blue)

    # A corner outside the placed sticker keeps the underlying video content,
    # proving the transparent sticker bounds did not overwrite the frame.
    corner = (rgb.width - 8) * 3 + (rgb.height - 8) * plane.line_size
    assert payload[corner : corner + 3] != bytes([red, green, blue])
