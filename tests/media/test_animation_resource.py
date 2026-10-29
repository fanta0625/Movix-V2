"""Controlled animation resource probing, resolution and rasterization."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from movix.core import AnimationResource, FrameRate, LocalSemanticMediaTarget
from movix.media import (
    ANIMATION_RESOURCE_CORRUPT,
    ANIMATION_RESOURCE_MISSING,
    AnimationResourceResolver,
    AnimationResourceState,
    MediaError,
    animation_resource_resolution,
    local_media_target,
    probe_animation_document,
    probe_animation_target,
    render_animation_frame,
)

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "media" / "animation"


def _target(path: Path) -> LocalSemanticMediaTarget:
    return local_media_target(path.resolve())


def _resource(path: Path, *, frame_count: int = 60) -> AnimationResource:
    probe = probe_animation_target(_target(path))
    return AnimationResource(
        "animation-1",
        path.stem,
        _target(path),
        probe.content_sha256,
        probe.width,
        probe.height,
        frame_count,
        probe.frame_rate,
    )


def _green_min_x(rgba: bytes, width: int, height: int) -> int:
    for x in range(width):
        for y in range(height):
            offset = (y * width + x) * 4
            red, green, blue, alpha = rgba[offset : offset + 4]
            if alpha and green > red and green > blue:
                return x
    raise AssertionError("moving layer was not painted")


def test_probe_reports_exact_metadata_and_content_identity() -> None:
    probe = probe_animation_target(_target(_FIXTURE / "mover.json"))
    assert (probe.width, probe.height) == (64, 64)
    assert probe.frame_count == 60
    assert probe.frame_rate == FrameRate(30)
    assert probe.format == "lottie_json"
    assert len(probe.content_sha256) == 64


def test_probe_rejects_unsupported_feature_with_token() -> None:
    with pytest.raises(MediaError) as error:
        probe_animation_target(_target(_FIXTURE / "unsupported_effect.json"))
    assert error.value.code == "lottie_feature_unsupported"
    assert ("feature", "effects") in error.value.details


def test_probe_rejects_empty_and_oversized_documents() -> None:
    with pytest.raises(MediaError):
        probe_animation_document(b"")
    with pytest.raises(MediaError) as error:
        probe_animation_document(b"{" + b" " * (8 * 1024 * 1024))
    assert error.value.code == "lottie_resource_too_large"


def test_render_geometry_matches_independent_oracle() -> None:
    path = _FIXTURE / "mover.json"
    resource = _resource(path)
    resolution = animation_resource_resolution(resource)
    assert resolution.state is AnimationResourceState.RESOLVED
    # Independent oracle: centre moves from x=8 to x=40 over frames 0..60 and
    # the 16px square is centred on it, so the left edge is centre - 8.
    for frame in (0, 15, 30, 45, 59):
        raster = render_animation_frame(
            resolution, frame=frame, width=64, height=64
        )
        expected = 8 + 32 * frame / 60 - 8
        assert abs(_green_min_x(raster.rgba, 64, 64) - expected) <= 1
        # The base layer is opaque red, so no pixel stays transparent.
        assert raster.rgba[3] == 255


def test_render_rejects_out_of_range_frame() -> None:
    resolution = animation_resource_resolution(_resource(_FIXTURE / "mover.json"))
    with pytest.raises(MediaError) as error:
        render_animation_frame(resolution, frame=60, width=64, height=64)
    assert error.value.code == "lottie_frame_out_of_range"


def test_resolution_reports_missing_and_corrupt_states(tmp_path: Path) -> None:
    source = _FIXTURE / "mover.json"
    copy = tmp_path / "mover.json"
    copy.write_bytes(source.read_bytes())
    resource = _resource(copy)
    copy.unlink()
    missing = animation_resource_resolution(resource)
    assert missing.state is AnimationResourceState.MISSING
    assert missing.code == ANIMATION_RESOURCE_MISSING
    assert missing.document is None

    copy.write_bytes(source.read_bytes() + b" ")
    corrupt = animation_resource_resolution(resource)
    assert corrupt.state is AnimationResourceState.CORRUPT
    assert corrupt.code == ANIMATION_RESOURCE_CORRUPT

    mismatched = AnimationResource(
        resource.id,
        resource.name,
        resource.semantic_media_target,
        probe_animation_target(_target(source)).content_sha256,
        resource.width,
        resource.height,
        30,
        resource.frame_rate,
    )
    assert (
        animation_resource_resolution(mismatched).state
        is AnimationResourceState.CORRUPT
    )


def test_resolver_reuses_unchanged_document_and_reacts_to_change(
    tmp_path: Path,
) -> None:
    copy = tmp_path / "mover.json"
    copy.write_bytes((_FIXTURE / "mover.json").read_bytes())
    resource = _resource(copy)
    resolver = AnimationResourceResolver()
    first = resolver.resolve(resource)
    assert first.is_resolved
    assert resolver.resolve(resource) is first

    document = json.loads(copy.read_text(encoding="utf-8"))
    document["nm"] = "replaced"
    copy.write_text(json.dumps(document), encoding="utf-8")
    second = resolver.resolve(resource)
    assert second.state is AnimationResourceState.CORRUPT

    copy.unlink()
    resolver.invalidate(resource.id)
    assert (
        resolver.resolve(resource).state is AnimationResourceState.MISSING
    )
