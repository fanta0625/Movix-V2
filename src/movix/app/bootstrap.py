from __future__ import annotations

from dataclasses import dataclass
from os import PathLike, replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from movix.core import (
    AudioStream,
    EntityId,
    FrameRate,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.media import (
    CadenceProbeMode,
    MediaError,
    import_probed_asset,
    probe_local_media,
)

from .timeline_editing import TimelineEditCoordinator


@dataclass(frozen=True, slots=True)
class LinkedAVBootstrapRequest:
    project_json_path: str | PathLike[str]
    media_path: str | PathLike[str]
    asset_source_range: TimeRange
    video_container_stream_index: int
    audio_container_stream_index: int
    project_name: str = "Movix Project"
    asset_name: str = "Imported media"
    timeline_name: str = "Main"
    edit_rate: FrameRate = FrameRate(25, 1)
    at: Time = Time.zero()
    project_id: EntityId = "project-main"
    asset_id: EntityId = "asset-main"
    timeline_id: EntityId = "timeline-main"
    video_track_id: EntityId = "track-v1"
    audio_track_id: EntityId = "track-a1"
    video_clip_id: EntityId = "clip-video-1"
    audio_clip_id: EntityId = "clip-audio-1"
    link_id: EntityId = "link-av-1"
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.NONE
    overwrite_existing: bool = False


@dataclass(frozen=True, slots=True)
class DesktopBootstrapResult:
    coordinator: TimelineEditCoordinator
    project_json_path: Path
    asset_id: EntityId
    video_stream_id: EntityId
    audio_stream_id: EntityId
    link_id: EntityId


def bootstrap_linked_av_project(
    request: LinkedAVBootstrapRequest | None,
) -> DesktopBootstrapResult | None:
    """Create/import/link/save first, then expose a clean editing coordinator.

    ``None`` represents an app-level file-dialog cancellation and performs no I/O.
    """
    if request is None:
        return None
    if not isinstance(request, LinkedAVBootstrapRequest):
        raise TypeError("request must be a LinkedAVBootstrapRequest or None")

    project_path = Path(request.project_json_path).resolve()
    media_path = Path(request.media_path).resolve()
    if project_path == media_path:
        raise ValueError("Project JSON path must not replace the source media file")
    if project_path.exists() and not project_path.is_file():
        raise OSError(f"Project JSON target is not a file: {project_path}")
    if project_path.exists() and not request.overwrite_existing:
        raise FileExistsError(f"Project JSON already exists: {project_path}")

    probe = probe_local_media(
        media_path,
        cadence_probe_mode=request.cadence_probe_mode,
    )
    project = Project.create(
        name=request.project_name,
        project_id=request.project_id,
    )
    uri = _persistent_local_uri(media_path, project_path.parent)
    asset = import_probed_asset(
        project,
        probe,
        asset_id=request.asset_id,
        name=request.asset_name,
        uri=uri,
    )
    video_stream = _selected_imported_stream(
        asset.streams,
        request.video_container_stream_index,
        VideoStream,
    )
    audio_stream = _selected_imported_stream(
        asset.streams,
        request.audio_container_stream_index,
        AudioStream,
    )

    timeline = project.create_timeline(
        timeline_id=request.timeline_id,
        name=request.timeline_name,
        edit_rate=request.edit_rate,
    )
    project.set_main_timeline(timeline.id)
    editor = project.edit_timeline(timeline.id)
    editor.add_track(
        track_id=request.video_track_id,
        name="V1",
        kind=TrackKind.VIDEO,
    )
    editor.add_track(
        track_id=request.audio_track_id,
        name="A1",
        kind=TrackKind.AUDIO,
    )
    pair = editor.insert_linked_av_clips(
        video_track_id=request.video_track_id,
        audio_track_id=request.audio_track_id,
        asset_id=asset.id,
        video_stream_id=video_stream.id,
        audio_stream_id=audio_stream.id,
        at=request.at,
        asset_source_range=request.asset_source_range,
        video_clip_id=request.video_clip_id,
        audio_clip_id=request.audio_clip_id,
        link_id=request.link_id,
        video_name=request.asset_name,
        audio_name=f"{request.asset_name} audio",
    )

    _save_project_atomically(
        project,
        project_path,
        overwrite_existing=request.overwrite_existing,
    )
    coordinator = TimelineEditCoordinator(
        project=project,
        timeline_id=timeline.id,
        project_json_path=project_path,
    )
    return DesktopBootstrapResult(
        coordinator=coordinator,
        project_json_path=project_path,
        asset_id=asset.id,
        video_stream_id=video_stream.id,
        audio_stream_id=audio_stream.id,
        link_id=pair.link.id,
    )


def open_project_for_editing(
    project_json_path: str | PathLike[str],
    *,
    timeline_id: EntityId | None = None,
) -> TimelineEditCoordinator:
    path = Path(project_json_path).resolve()
    project = Project.load_json(path)
    resolved_timeline_id = timeline_id or project.main_timeline_id
    if resolved_timeline_id is None:
        raise ValueError("Project has no main Timeline; timeline_id is required")
    return TimelineEditCoordinator(
        project=project,
        timeline_id=resolved_timeline_id,
        project_json_path=path,
    )


def _selected_imported_stream(
    streams: tuple[VideoStream | AudioStream, ...],
    container_stream_index: int,
    stream_type: type[VideoStream] | type[AudioStream],
) -> VideoStream | AudioStream:
    if (
        isinstance(container_stream_index, bool)
        or not isinstance(container_stream_index, int)
        or container_stream_index < 0
    ):
        raise MediaError(
            code="media_stream_selection_required",
            message="Selected container stream index must be a non-negative integer",
        )
    selected = next(
        (
            stream
            for stream in streams
            if stream.binding is not None
            and stream.binding.container_stream_index == container_stream_index
        ),
        None,
    )
    if selected is None or not isinstance(selected, stream_type):
        raise MediaError(
            code="media_stream_selection_required",
            message="Selected container stream index has no imported stream of the required role",
            container_stream_index=container_stream_index,
        )
    return selected


def _persistent_local_uri(media_path: Path, project_directory: Path) -> str:
    resolved_media = media_path.resolve()
    resolved_directory = project_directory.resolve()
    if resolved_media.is_relative_to(resolved_directory):
        return resolved_media.relative_to(resolved_directory).as_posix()
    return resolved_media.as_uri()


def _save_project_atomically(
    project: Project,
    target: Path,
    *,
    overwrite_existing: bool,
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not overwrite_existing:
        raise FileExistsError(f"Project JSON already exists: {target}")
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="wb",
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=target.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
        project.save_json(temporary_path)
        if target.exists() and not overwrite_existing:
            raise FileExistsError(f"Project JSON already exists: {target}")
        replace(temporary_path, target)
        temporary_path = None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


__all__ = [
    "DesktopBootstrapResult",
    "LinkedAVBootstrapRequest",
    "bootstrap_linked_av_project",
    "open_project_for_editing",
]
