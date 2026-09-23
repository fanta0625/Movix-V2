"""Task-local media/project fixtures for the Workspace Preview baseline.

The 1080p Long-GOP workload reuses the existing
``tools/perf/preview_decode_baseline/generate_fixture.py`` generator and lands
under ``tests/.tmp/`` as disposable data. The two-source hard-cut Project is
built through the public Core API from a deterministic recipe, so the baseline
records the exact media hashes it measured instead of committing a new binary.
"""

from __future__ import annotations

from fractions import Fraction
import hashlib
import importlib.util
import os
from pathlib import Path
from typing import Any


_REPO_ROOT = Path(__file__).resolve().parents[3]
_DECODE_BASELINE_ROOT = (
    _REPO_ROOT / "tools" / "perf" / "preview_decode_baseline"
)
COMMITTED_MEDIA_ROOT = _REPO_ROOT / "tests" / "fixtures" / "media"
DEFAULT_WORKSPACE = (
    _REPO_ROOT / "tests" / ".tmp" / "preview-workspace-baseline"
)
LONG_GOP_FILENAME = "preview_1080p25_long_gop.mp4"


def _load_generator() -> Any:
    path = _DECODE_BASELINE_ROOT / "generate_fixture.py"
    spec = importlib.util.spec_from_file_location(
        "movix_preview_decode_baseline_fixture",
        path,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load the decode baseline generator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ensure_long_gop_fixture(path: Path) -> Path:
    """Generate the reusable 1080p Long-GOP workload when it is missing."""

    resolved = _safe_temp_path(path)
    if resolved.is_file():
        return resolved
    generator = _load_generator()
    generator.generate_fixture(resolved)
    return resolved


def _safe_temp_path(path: Path) -> Path:
    resolved = path.resolve()
    root = (_REPO_ROOT / "tests" / ".tmp").resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("Fixture output must stay under tests/.tmp")
    return resolved


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def media_label(path: Path) -> str:
    try:
        return path.resolve().relative_to(_REPO_ROOT).as_posix()
    except ValueError:
        return f"<external>/{path.name}"


def inspect_media(path: Path, stream_index: int = 0) -> dict[str, Any]:
    """Read the exact video-stream facts the baseline needs to report."""

    import av

    container = av.open(str(path), mode="r")
    try:
        stream = next(
            (
                candidate
                for candidate in container.streams.video
                if candidate.index == stream_index
            ),
            None,
        )
        if stream is None:
            raise ValueError(f"Video stream index {stream_index} is missing")
        codec_context = stream.codec_context
        return {
            "path": media_label(path),
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
            "stream_index": stream_index,
            "codec": codec_context.name,
            "width": codec_context.width,
            "height": codec_context.height,
            "average_rate": (
                None
                if stream.average_rate is None
                else str(Fraction(stream.average_rate))
            ),
        }
    finally:
        container.close()


def _local_target(path: Path) -> Any:
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    return LocalSemanticMediaTarget(flavor, str(path.resolve()).replace("\\", "/"))


def _video_stream(stream_id: str, duration: Any) -> Any:
    from movix.core import (
        ContainerStreamBinding,
        FrameRate,
        StreamKind,
        VideoStream,
    )

    return VideoStream(
        id=stream_id,
        duration=duration,
        frame_rate=FrameRate(25, 1),
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
    )


def _video_clip(
    clip_id: str,
    asset_id: str,
    stream_id: str,
    at: Any,
    source_range: Any,
) -> Any:
    from movix.core import Time, TimeRange, VideoElement
    from movix.core._clip import Clip

    duration = source_range.duration
    element_id = f"{clip_id}-element"
    element = VideoElement(
        element_id,
        asset_id,
        stream_id,
        source_range,
        TimeRange(Time.zero(), duration),
    )
    return Clip(
        clip_id,
        clip_id,
        TimeRange(at, duration),
        (element,),
        primary_element_id=element_id,
    )


def _new_project(name: str, project_id: str) -> Any:
    from movix.core import (
        FrameRate,
        ProgramCanvas,
        ProgramSettings,
        Project,
    )

    return Project.create(
        name=name,
        sequence_name="Program",
        timeline_name="Preview Workspace Baseline",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
        project_id=project_id,
        sequence_id="sequence-main",
        timeline_id="timeline-main",
    )


def build_single_source_project(
    *,
    project_path: Path,
    media_path: Path,
    duration: Any,
) -> Path:
    """One clip covering the whole 1080p Long-GOP source."""

    from movix.core import Time, TimeRange, TrackKind

    project = _new_project(
        "Preview workspace baseline (single source)",
        "preview-baseline-single",
    )
    project.add_asset(
        asset_id="asset-a",
        name="Long-GOP A",
        semantic_media_target=_local_target(media_path),
        streams=(_video_stream("video-a", duration),),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "track-v1",
        _video_clip(
            "clip-a",
            "asset-a",
            "video-a",
            Time.zero(),
            TimeRange(Time.zero(), duration),
        ),
    )
    project_path.parent.mkdir(parents=True, exist_ok=True)
    project.save_json(project_path)
    return project_path


def build_hard_cut_project(
    *,
    project_path: Path,
    media_a: Path,
    media_b: Path,
    duration: Any,
    cut: Any,
) -> Path:
    """Two adjacent clips backed by two distinct physical sources."""

    from movix.core import Time, TimeRange, TrackKind

    project = _new_project(
        "Preview workspace baseline (hard cut)",
        "preview-baseline-hard-cut",
    )
    project.add_asset(
        asset_id="asset-a",
        name="Hard cut A",
        semantic_media_target=_local_target(media_a),
        streams=(_video_stream("video-a", duration),),
    )
    project.add_asset(
        asset_id="asset-b",
        name="Hard cut B",
        semantic_media_target=_local_target(media_b),
        streams=(_video_stream("video-b", duration),),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    for clip_id, asset_id, stream_id, at in (
        ("clip-a", "asset-a", "video-a", Time.zero()),
        ("clip-b", "asset-b", "video-b", cut),
    ):
        editor.insert_clip(
            "track-v1",
            _video_clip(
                clip_id,
                asset_id,
                stream_id,
                at,
                TimeRange(Time.zero(), cut),
            ),
        )
    project_path.parent.mkdir(parents=True, exist_ok=True)
    project.save_json(project_path)
    return project_path


__all__ = [
    "COMMITTED_MEDIA_ROOT",
    "DEFAULT_WORKSPACE",
    "LONG_GOP_FILENAME",
    "build_hard_cut_project",
    "build_single_source_project",
    "ensure_long_gop_fixture",
    "inspect_media",
    "media_label",
    "sha256_file",
]
