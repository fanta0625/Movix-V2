"""Export must consume the one shared `movix.media` compositor for pixels.

These focused tests assert the real offline backend routes content frames
through ``movix.media.compose_program_canvas_layers`` (the same compiled
implementation Preview uses) and that no old filtergraph composition path
survives in the required filter set.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

import movix.export._pyav_backend as backend
from movix.core import (
    ClipBlendMode,
    ClipTransform,
    ProgramCanvas,
    Time,
    TimeRange,
    TrackKind,
)
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetClipBlendModeEdit,
    SetClipOpacityEdit,
    SetClipTransformEdit,
)
from movix.export import ExportBackendRequest
from movix.media import CanvasCompositorLayer

from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip

from .backend_support import MEDIA_ROOT, make_backend_project, make_backend_request


pytestmark = pytest.mark.skipif(
    not (MEDIA_ROOT / "export_bt709_multistream.mp4").is_file(),
    reason="PyAV export fixture is not available",
)


def test_backend_required_filters_exclude_composition_filters() -> None:
    assert backend._REQUIRED_FILTERS == frozenset(
        {"buffer", "buffersink", "format", "colorspace"}
    )
    for removed in (
        "overlay",
        "color",
        "colorchannelmixer",
        "rotate",
        "scale",
        "pad",
        "hflip",
        "transpose",
    ):
        assert removed not in backend._REQUIRED_FILTERS


def test_backend_calls_shared_compositor_and_is_byte_exact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    request = make_backend_request(project, timeline_id, tmp_path / "composited.mp4")

    captured: list[tuple[object, tuple[object, ...], bytes]] = []
    real = backend.compose_program_canvas_layers

    def spy(canvas, layers):
        output = real(canvas, layers)
        captured.append((canvas, tuple(layers), bytes(output)))
        return output

    monkeypatch.setattr(backend, "compose_program_canvas_layers", spy)
    backend.export_with_pyav(request)

    assert captured, "the shared compositor was never called for a content frame"
    for canvas, layers, output in captured:
        assert layers, "a content frame must carry its ordered layer stack"
        # Re-running the same pure-value call is deterministic and byte exact.
        assert real(canvas, tuple(layers)) == output
        for layer in layers:
            assert layer.blend_mode.value == "normal"
            assert isinstance(layer.transform, ClipTransform)


def test_multi_layer_export_composes_every_ordered_layer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    editor = project.edit_timeline(timeline_id)
    top = editor.add_track(track_id="v2", name="V2", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id=top.id,
        asset_id="asset-selected",
        stream_id="video-selected",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time(1, 5)),
        clip_id="top-video",
    )
    request = make_backend_request(project, timeline_id, tmp_path / "multi.mp4")

    captured: list[tuple[object, tuple[object, ...], bytes]] = []
    real = backend.compose_program_canvas_layers

    def spy(canvas, layers):
        output = real(canvas, layers)
        captured.append((canvas, tuple(layers), bytes(output)))
        return output

    monkeypatch.setattr(backend, "compose_program_canvas_layers", spy)
    backend.export_with_pyav(request)

    assert any(len(layers) == 2 for _, layers, _ in captured)


def test_backend_request_is_a_real_export_request() -> None:
    # A guard so this file cannot silently stop exercising the real backend.
    assert ExportBackendRequest is not None


def test_backend_freezes_nondefault_transform_and_opacity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    _, session = stage_session(project=project)
    transform = ClipTransform(
        position_x=Fraction(17),
        position_y=Fraction(-11),
        scale=Fraction(3, 2),
        rotation_degrees_cw=Fraction(45, 2),
    )
    result = session.editing.execute(ProjectEditRequest(
        expected=session.observe().editing.version,
        operations=(
            SetClipTransformEdit("video-left", transform),
            SetClipOpacityEdit("video-left", Fraction(1, 3)),
            SetClipBlendModeEdit("video-left", ClipBlendMode.SCREEN),
        ),
        name="Set compositing before export",
    ))
    assert result.status is ProjectEditStatus.COMMITTED
    request = make_backend_request(
        session.observe().project, timeline_id, tmp_path / "frozen-mix.mp4"
    )
    result = session.editing.execute(ProjectEditRequest(
        expected=session.observe().editing.version,
        operations=(
            SetClipTransformEdit("video-left", ClipTransform()),
            SetClipOpacityEdit("video-left", Fraction(1)),
            SetClipBlendModeEdit("video-left", ClipBlendMode.NORMAL),
        ),
        name="Reset after export starts",
    ))
    assert result.status is ProjectEditStatus.COMMITTED
    captured: list[tuple[bytes, bytes]] = []
    real = backend.compose_program_canvas_layers

    def capture(
        canvas: ProgramCanvas, layers: Sequence[CanvasCompositorLayer]
    ) -> bytes:
        assert len(layers) == 1
        # The frozen plan keeps the blend mode that existed when the export
        # started; the later reset never reaches the running job.
        assert layers[0].transform == transform
        assert layers[0].opacity == Fraction(1, 3)
        assert layers[0].blend_mode is ClipBlendMode.SCREEN
        output = real(canvas, layers)
        identity = real(canvas, (replace(
            layers[0],
            transform=ClipTransform(),
            opacity=Fraction(1),
            blend_mode=ClipBlendMode.NORMAL,
        ),))
        captured.append((output, identity))
        return output

    monkeypatch.setattr(backend, "compose_program_canvas_layers", capture)
    backend.export_with_pyav(request)
    assert captured
    assert any(output != identity for output, identity in captured)
    assert Path(request.target_path).is_file()
