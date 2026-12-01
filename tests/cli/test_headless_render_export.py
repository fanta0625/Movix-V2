"""Real-pixel preview and export behaviour of the headless surface."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.cli import _render
from movix.cli._operations import edit_project, export_video, preview_frame
from movix.cli.errors import OperationFailure
from movix.cli.models import (
    AddClipEffectOperation,
    AddCrossDissolveOperation,
    EditRequest,
    ExportRequest,
    PreviewFrameRequest,
)
from tests.cli import support

pytest.importorskip("av")


def _native_available() -> bool:
    from movix.media._native import native_module_available

    return native_module_available()


native_required = pytest.mark.skipif(
    not _native_available(),
    reason="the native preview decode module is not built",
)


def _edited_project(tmp_path: Path) -> tuple[Path, Path]:
    source = support.build_two_clip_project(tmp_path / "source")
    output = tmp_path / "edited" / "edited.movix"
    output.parent.mkdir()
    edit_project(
        EditRequest(
            source,
            output,
            operations=(
                AddCrossDissolveOperation("clip1", "clip2", 8),
                AddClipEffectOperation("clip1", Fraction(8), 0, 25),
            ),
        )
    )
    return source, output


@native_required
def test_preview_frame_writes_canvas_sized_real_pixels(tmp_path: Path) -> None:
    source, _ = _edited_project(tmp_path)
    png = tmp_path / "frames" / "frame12.png"
    png.parent.mkdir()

    result = preview_frame(PreviewFrameRequest(source, 12, png))

    width, height, pixels = support.decode_png(png)
    assert (width, height) == support.CANVAS
    assert len(pixels) == width * height * 3
    assert result.video_layer_count == 1
    assert result.has_caption is False
    assert result.has_graphics is False


@native_required
def test_blur_and_cross_dissolve_change_the_rendered_frame(tmp_path: Path) -> None:
    source, edited = _edited_project(tmp_path)
    plain = tmp_path / "plain.png"
    blurred = tmp_path / "blurred.png"
    hard_cut = tmp_path / "hard.png"
    dissolved = tmp_path / "dissolved.png"

    preview_frame(PreviewFrameRequest(source, 12, plain))
    preview_frame(PreviewFrameRequest(source, 24, hard_cut))
    preview_frame(PreviewFrameRequest(edited, 12, blurred))
    preview_frame(PreviewFrameRequest(edited, 24, dissolved))

    _, _, plain_pixels = support.decode_png(plain)
    _, _, blurred_pixels = support.decode_png(blurred)
    _, _, hard_pixels = support.decode_png(hard_cut)
    _, _, dissolved_pixels = support.decode_png(dissolved)

    assert plain_pixels != blurred_pixels
    # The centred Cross Dissolve changes the frame before the cut, where the
    # hard cut still shows only the outgoing Clip.
    assert hard_pixels != dissolved_pixels


@native_required
def test_preview_refuses_an_existing_target_without_replace(tmp_path: Path) -> None:
    source, _ = _edited_project(tmp_path)
    png = tmp_path / "frame.png"
    png.write_bytes(b"stale")

    with pytest.raises(OperationFailure) as raised:
        preview_frame(PreviewFrameRequest(source, 5, png))

    assert raised.value.code == "preview_output_exists"
    assert png.read_bytes() == b"stale"


@native_required
def test_preview_rejects_a_directory_target(tmp_path: Path) -> None:
    source, _ = _edited_project(tmp_path)
    target = tmp_path / "dir-as.png"
    target.mkdir()

    with pytest.raises(OperationFailure) as raised:
        preview_frame(PreviewFrameRequest(source, 5, target))

    assert raised.value.code == "preview_output_invalid"
    assert dict(raised.value.details)["output_path"] == str(target.resolve())
    assert target.is_dir()


@native_required
def test_preview_rejects_a_target_that_appears_before_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, _ = _edited_project(tmp_path)
    target = tmp_path / "late.png"
    real_publish = _render.publish_target

    def publish_after_late_appearance(temp, resolved, *, observation):
        Path(resolved).write_bytes(b"late writer")
        return real_publish(temp, resolved, observation=observation)

    monkeypatch.setattr(_render, "publish_target", publish_after_late_appearance)

    with pytest.raises(OperationFailure) as raised:
        preview_frame(PreviewFrameRequest(source, 5, target))

    assert raised.value.code == "preview_output_conflict"
    details = dict(raised.value.details)
    assert details["temporary_cleaned"] == "true"
    assert target.read_bytes() == b"late writer"
    assert not [path for path in target.parent.iterdir() if path.suffix == ".tmp"]


@native_required
def test_preview_write_failure_is_stable_and_removes_the_temporary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, _ = _edited_project(tmp_path)
    target = tmp_path / "unwritable.png"

    def fail_write(temporary: Path, payload: bytes) -> None:
        temporary.write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(_render, "_write_payload", fail_write)

    with pytest.raises(OperationFailure) as raised:
        preview_frame(PreviewFrameRequest(source, 5, target))

    failure = raised.value
    assert failure.code == "preview_write_failed"
    assert dict(failure.details)["reason"] == "OSError"
    assert not target.exists()
    assert not [path for path in target.parent.iterdir() if path.suffix == ".tmp"]


@native_required
@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("export_target_stale", "preview_output_conflict"),
        ("export_target_exists", "preview_output_exists"),
        ("export_target_invalid", "preview_output_invalid"),
        ("export_permission_denied", "preview_publish_failed"),
    ],
)
def test_preview_publication_failures_map_to_stable_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    code: str,
    expected: str,
) -> None:
    from movix.export import (
        ExportBackendError,
        ExportBackendErrorCode,
        ExportPhase,
    )

    source, _ = _edited_project(tmp_path)
    target = tmp_path / "publish.png"

    def fail_publish(temp, resolved, *, observation):
        raise ExportBackendError(
            ExportBackendErrorCode(code),
            "publication rejected",
            ExportPhase.PUBLISH,
            path=str(resolved),
        )

    monkeypatch.setattr(_render, "publish_target", fail_publish)

    with pytest.raises(OperationFailure) as raised:
        preview_frame(PreviewFrameRequest(source, 5, target))

    failure = raised.value
    assert failure.code == expected
    assert dict(failure.details)["temporary_cleaned"] == "true"
    assert not target.exists()
    assert not [path for path in target.parent.iterdir() if path.suffix == ".tmp"]


@native_required
def test_preview_outside_the_timeline_is_a_stable_error(tmp_path: Path) -> None:
    source, _ = _edited_project(tmp_path)

    with pytest.raises(OperationFailure) as raised:
        preview_frame(PreviewFrameRequest(source, 500, tmp_path / "outside.png"))

    assert raised.value.code == "preview_frame_empty"
    assert not (tmp_path / "outside.png").exists()


def test_export_produces_a_readable_video(tmp_path: Path) -> None:
    source, edited = _edited_project(tmp_path)
    target = tmp_path / "deliver" / "final cut.mp4"
    target.parent.mkdir()

    result = export_video(ExportRequest(edited, target, timeout_seconds=600))

    assert Path(result.output_path) == target.resolve()
    import av

    with av.open(str(target)) as container:
        stream = container.streams.video[0]
        frames = list(container.decode(stream))
        width = stream.codec_context.width
        height = stream.codec_context.height
    assert len(frames) == 50
    assert (width, height) == support.CANVAS
    assert result.video_frame_count == 50


def test_export_honours_an_explicit_frame_range(tmp_path: Path) -> None:
    source, _ = _edited_project(tmp_path)
    target = tmp_path / "range.mp4"

    result = export_video(
        ExportRequest(source, target, start_frame=10, end_frame=30, timeout_seconds=600)
    )

    assert result.video_frame_count == 20
    import av

    with av.open(str(target)) as container:
        stream = container.streams.video[0]
        assert len(list(container.decode(stream))) == 20


def test_export_refuses_an_existing_target_without_replace(tmp_path: Path) -> None:
    source, _ = _edited_project(tmp_path)
    target = tmp_path / "existing.mp4"
    target.write_bytes(b"stale")

    with pytest.raises(OperationFailure) as raised:
        export_video(ExportRequest(source, target, timeout_seconds=600))

    assert raised.value.code == "export_target_exists"
    assert target.read_bytes() == b"stale"
