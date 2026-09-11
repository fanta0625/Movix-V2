"""Private Source Monitor runtime coordination for one Workspace product tab.

Final production consumer: movix.ui.qt.WorkspaceWindow per-tab runtime composition.
Next wiring gate: WorkspaceWindow tab transport composition and upper splitter layout.
Deletion condition: Only deleted or replaced if the Source Monitor architecture
and runtime is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from threading import Event
from typing import Any, Callable

try:
    from PySide6.QtCore import (
        QObject,
        QRunnable,
        QThreadPool,
        Signal,
        Slot,
    )
    from PySide6.QtGui import QImage, QTransform
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Source Monitor runtime."
        ) from error
    raise

from movix.app.playback import (
    PlaybackStatus,
)
from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackTargetKind,
)
from movix.app.source_playback import (
    SourcePlaybackCoordinator,
    SourcePlaybackState,
)
from movix.app.source_range import (
    SourceRange,
    SourceRangeSession,
)
from movix.app.target_patch import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetPatchSession,
    TargetTrackView,
)
from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.media import (
    MediaObservationOwner,
)
from movix.media.source_pts import SourcePtsNavigator

from ._workspace_media_panel import _status_for_asset
from .real_media import local_media_path_from_target
from .source_monitor_adapter import (
    SourceMediaStatus,
    SourceMonitorAdapter,
    SourceMonitorProjection,
)
from .source_monitor_panel import SourceMonitorPanel


@dataclass(frozen=True, slots=True)
class SourceVideoDecodeRequest:
    """Frozen request arguments for asynchronous source video frame decoding.

    Enforces that frame delivery must carry frozen source identity, epoch,
    and coordinator generation created at request time, never sampled at callback.
    """

    asset_id: str
    stream_id: str
    source_epoch: int
    generation: int
    media_path: Path
    presentation_time: Time
    binding: ContainerStreamBinding | None
    display_transform: VideoDisplayTransform


@dataclass(frozen=True, slots=True)
class SourceVideoDecodeResult:
    """Frozen result carrying the original request and the decoded QImage."""

    request: SourceVideoDecodeRequest
    image: QImage


class _SourceDecodeSignals(QObject):
    result_ready = Signal(object)
    failed = Signal(object)
    finished = Signal()


class _SourceVideoDecodeTask(QRunnable):
    """Background task to decode a single source video presentation frame."""

    def __init__(self, request: SourceVideoDecodeRequest) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.request = request
        self.signals = _SourceDecodeSignals()
        self.cancelled = Event()

    @Slot()
    def run(self) -> None:
        if self.cancelled.is_set():
            self.signals.finished.emit()
            return
        try:
            image = _decode_source_frame(self.request)
            if not self.cancelled.is_set():
                self.signals.result_ready.emit(
                    SourceVideoDecodeResult(request=self.request, image=image)
                )
        except Exception as error:
            if not self.cancelled.is_set():
                self.signals.failed.emit(error)
        finally:
            self.signals.finished.emit()


def _decode_source_frame(request: SourceVideoDecodeRequest) -> QImage:
    """Decode a single video presentation frame from local media path via PyAV."""
    if not request.media_path.is_file():
        raise FileNotFoundError(f"Media file not found: {request.media_path}")

    import av

    container = av.open(str(request.media_path), mode="r")
    try:
        # Select matching video stream
        video_stream = None
        if request.binding is not None:
            for s in container.streams.video:
                if s.index == request.binding.container_stream_index:
                    video_stream = s
                    break
        if video_stream is None:
            if container.streams.video:
                video_stream = container.streams.video[0]
            else:
                raise ValueError("No video stream found in container")

        if video_stream.time_base is None:
            raise ValueError("Video stream has no time base")

        stream_time_base = Fraction(video_stream.time_base)
        start_timestamp = video_stream.start_time or 0
        target_time = request.presentation_time.to_fraction()
        seek_timestamp = start_timestamp + int(target_time / stream_time_base)

        container.seek(
            seek_timestamp,
            backward=True,
            any_frame=False,
            stream=video_stream,
        )

        selected_frame = None
        for frame in container.decode(video_stream):
            if frame.pts is None or frame.time_base is None:
                continue
            frame_time = Fraction(frame.pts) * Fraction(frame.time_base)
            selected_frame = frame
            if frame_time >= target_time:
                break

        if selected_frame is None:
            raise ValueError("No video frame decoded")

        qimage = _convert_av_frame_to_qimage(selected_frame, request.display_transform)
        return qimage
    finally:
        container.close()


def _convert_av_frame_to_qimage(
    frame: Any, display_transform: VideoDisplayTransform
) -> QImage:
    rgb = frame.to_rgb()
    plane = rgb.planes[0]
    line_bytes = int(plane.line_size)
    buffer = plane.to_bytes()
    image = QImage(
        buffer,
        int(rgb.width),
        int(rgb.height),
        line_bytes,
        QImage.Format.Format_RGB888,
    ).copy()

    transform = QTransform()
    if display_transform.horizontal_flip:
        transform.scale(-1, 1)
    if display_transform.vertical_flip:
        transform.scale(1, -1)
    if display_transform.rotation_degrees != 0:
        transform.rotate(display_transform.rotation_degrees)

    if not transform.isIdentity():
        image = image.transformed(transform)
    return image


def _resolve_video_frame_times(stream: VideoStream) -> tuple[Time, ...]:
    if stream.duration is None:
        return ()
    offset = stream.presentation_offset
    duration = stream.duration

    if stream.frame_rate is not None:
        rate = stream.frame_rate
    elif duration.timescale in (24, 25, 30, 48, 50, 60):
        rate = FrameRate(duration.timescale, 1)
    else:
        rate = FrameRate(25, 1)

    times: list[Time] = []
    frame_index = 0
    while True:
        frame_time = offset + Time.frames(frame_index, rate)
        if frame_time >= offset + duration:
            break
        times.append(frame_time)
        frame_index += 1
    if not times:
        times.append(offset)
    return tuple(times)


def _common_presentation_range(
    streams: tuple[VideoStream | AudioStream, ...],
) -> TimeRange | None:
    """Return the unique common presentation range across the given streams."""
    starts: list[Time] = []
    ends: list[Time] = []
    for stream in streams:
        if stream.duration is None:
            return None
        starts.append(stream.presentation_offset)
        ends.append(stream.presentation_offset + stream.duration)
    if not starts:
        return None
    start = max(starts)
    end = min(ends)
    if end <= start:
        return None
    return TimeRange.from_start_end(start, end)


class _WorkspaceSourceRuntime(QObject):
    """Private runtime coordinating Source Monitor for one Workspace tab.

    Enforces OPEN-005, OPEN-006, OPEN-057, OPEN-058:
    - Binds SourceMonitorPanel, SourceMonitorAdapter, and SourceRangeSession per tab.
    - Decoupled from Sequence Program; does not mutate Project or history.
    - Manages mutual exclusion with Program Monitor via PlaybackExclusionArbiter.
    - Dispatches asynchronous video decoding with frozen source identity, epoch,
      and generation, dropping late or stale deliveries safely.
    - Responds to media observation updates and lifecycle (tab switch / close).
    """

    def __init__(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project: Project,
        project_path: Path | None,
        panel: SourceMonitorPanel,
        playback_arbiter: PlaybackExclusionArbiter,
        observation_owner: MediaObservationOwner,
        range_session: SourceRangeSession | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.tab_id = tab_id
        self.session_id = session_id
        self.runtime_id = runtime_id
        self.runtime_generation = runtime_generation
        self._project = project
        self._project_path = project_path
        self._panel = panel
        self._range_session = (
            range_session if range_session is not None else SourceRangeSession()
        )
        self._target_patch = TargetPatchSession()
        self._playback_arbiter = playback_arbiter
        self._observation_owner = observation_owner

        self._current_asset: Asset | None = None
        self._current_stream: VideoStream | AudioStream | None = None
        self._coordinator: SourcePlaybackCoordinator | None = None

        self._adapter = SourceMonitorAdapter(
            range_session=self._range_session,
            target_patch_session=self._target_patch,
            parent=self,
        )
        self._panel.attach_adapter(self._adapter)

        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)
        self._active_tasks: set[_SourceVideoDecodeTask] = set()

        # Connect adapter intent requests to frame decoding and mutual exclusion
        self._panel.seek_requested.connect(self._on_seek_requested)
        self._panel.scrub_updated.connect(self._on_scrub_updated)
        self._panel.step_next_requested.connect(self._on_step_requested)
        self._panel.step_prev_requested.connect(self._on_step_requested)
        self._adapter.projection_changed.connect(self._on_projection_changed)

        # Register Source pause callback with the mutual playback exclusion arbiter
        self._playback_arbiter.register_source(self._on_arbiter_pause)

        self._closed = False

    @property
    def adapter(self) -> SourceMonitorAdapter:
        return self._adapter

    @property
    def panel(self) -> SourceMonitorPanel:
        return self._panel

    @property
    def current_asset(self) -> Asset | None:
        return self._current_asset

    @property
    def current_stream(self) -> VideoStream | AudioStream | None:
        return self._current_stream

    @property
    def coordinator(self) -> SourcePlaybackCoordinator | None:
        return self._coordinator

    @property
    def target_patch(self) -> TargetPatchSession:
        return self._target_patch

    def _on_arbiter_pause(self) -> None:
        """Called by PlaybackExclusionArbiter when Program Monitor starts playback."""
        if not self._closed and self._coordinator is not None:
            if self._coordinator.state.is_playing:
                self._adapter.pause()

    def load_asset_stream(
        self,
        asset: Asset,
        stream: VideoStream | AudioStream,
    ) -> None:
        """Activate the given Asset and Stream in this tab's Source Monitor."""
        if self._closed:
            return

        self._current_asset = asset
        self._current_stream = stream
        self._cancel_all_decode_tasks()

        # 1. Determine media observation status
        status = self._evaluate_media_status(asset)

        # 2. Build navigator
        if isinstance(stream, VideoStream):
            try:
                navigator = SourcePtsNavigator.from_video_stream(stream)
            except ValueError:
                frame_times = _resolve_video_frame_times(stream)
                navigator = SourcePtsNavigator.from_video_stream(
                    stream, frame_times=frame_times
                )
        elif isinstance(stream, AudioStream):
            navigator = SourcePtsNavigator.from_audio_stream(stream)
        else:
            raise TypeError(f"Unsupported stream type: {type(stream).__name__}")

        # 3. Build SourcePlaybackCoordinator with exclusion arbiter
        self._coordinator = SourcePlaybackCoordinator(
            asset_id=asset.id,
            stream_id=stream.id,
            navigator=navigator,
            exclusion_port=self._playback_arbiter,
        )

        # 4. Load into adapter (retrieves per-tab SourceRangeSession cache)
        self._adapter.load_source(
            self._coordinator,
            media_status=status,
        )

        # 5. Dispatch initial frame decode if video
        if isinstance(stream, VideoStream) and status not in {
            SourceMediaStatus.OFFLINE,
            SourceMediaStatus.EMPTY,
        }:
            self._dispatch_decode_request(self._coordinator.state.position)

        # 6. Refresh the session-only target/patch context and apply defaults.
        self.refresh_target_patch()

    # ------------------------------------------------------------------
    # Source patch / track target session state
    # ------------------------------------------------------------------
    def refresh_project(self, project: Project) -> None:
        """Replace the cached Project view after a committed Project mutation."""
        if self._closed:
            return
        self._project = project
        if self._current_asset is not None:
            fresh = next(
                (asset for asset in project.assets if asset.id == self._current_asset.id),
                None,
            )
            if fresh is not None:
                self._current_asset = fresh
        self.refresh_target_patch()

    def refresh_target_patch(self) -> None:
        """Rebuild the session target/patch context from fresh source+project state."""
        if self._closed:
            return
        asset = self._current_asset
        if asset is None:
            self._adapter.set_target_patch_context(None)
            return
        availability = self._build_availability(asset)
        tracks = self._target_track_views()
        self._adapter.set_target_patch_context(availability, tracks)
        self._adapter.apply_default_source_patches()

    def _target_track_views(self) -> tuple[TargetTrackView, ...]:
        views: list[TargetTrackView] = []
        for ordinal, track in enumerate(self._project.timeline.tracks):
            if track.kind not in (TrackKind.VIDEO, TrackKind.AUDIO):
                continue
            views.append(
                TargetTrackView(
                    track_id=track.id,
                    kind=track.kind,
                    ordinal=ordinal,
                    locked=track.locked,
                    name=track.name,
                )
            )
        return tuple(views)

    def _build_availability(self, asset: Asset) -> SourceAvailability:
        ready = self._evaluate_media_status(asset) not in {
            SourceMediaStatus.EMPTY,
            SourceMediaStatus.OFFLINE,
            SourceMediaStatus.CHANGED,
            SourceMediaStatus.UNBOUND,
            SourceMediaStatus.UNSUPPORTED,
            SourceMediaStatus.BINDING_MISMATCH,
            SourceMediaStatus.DECODE_FAILURE,
        }
        confirmed = tuple(
            stream
            for stream in asset.streams
            if stream.id in asset.confirmed_stream_ids
        )
        videos = tuple(s for s in confirmed if isinstance(s, VideoStream))
        audios = tuple(s for s in confirmed if isinstance(s, AudioStream))
        current_id = (
            self._current_stream.id if self._current_stream is not None else None
        )

        components: list[SourceComponent] = []
        stream_ranges_list: list[tuple[str, TimeRange]] = []
        for s in confirmed:
            if s.duration is not None:
                stream_ranges_list.append(
                    (
                        s.id,
                        TimeRange.from_start_end(
                            s.presentation_offset,
                            s.presentation_offset + s.duration,
                        ),
                    )
                )

        if videos:
            video_ids = tuple(stream.id for stream in videos)
            existing_patch = self._target_patch.patch(asset.id, PatchComponent.VIDEO)
            selected = (
                existing_patch.stream_id
                if (existing_patch is not None and existing_patch.stream_id in video_ids)
                else (current_id if current_id in video_ids else None)
            )
            components.append(
                SourceComponent(PatchComponent.VIDEO, video_ids, selected, ready)
            )
        if audios:
            audio_ids = tuple(stream.id for stream in audios)
            existing_patch = self._target_patch.patch(asset.id, PatchComponent.AUDIO)
            selected = (
                existing_patch.stream_id
                if (existing_patch is not None and existing_patch.stream_id in audio_ids)
                else (current_id if current_id in audio_ids else None)
            )
            components.append(
                SourceComponent(PatchComponent.AUDIO, audio_ids, selected, ready)
            )

        # Collect streams strictly for currently enabled patches (TE-REQ-021A, TE-REQ-047)
        enabled_streams: list[VideoStream | AudioStream] = []
        has_explicit_patches = False
        for comp, stream_group in (
            (PatchComponent.VIDEO, videos),
            (PatchComponent.AUDIO, audios),
        ):
            p = self._target_patch.patch(asset.id, comp)
            if p is not None:
                has_explicit_patches = True
                if p.enabled:
                    target_stream_id = p.stream_id or (
                        stream_group[0].id if len(stream_group) == 1 else None
                    )
                    if target_stream_id is not None:
                        matched = next(
                            (s for s in stream_group if s.id == target_stream_id),
                            None,
                        )
                        if matched is not None:
                            enabled_streams.append(matched)

        if has_explicit_patches:
            calc_streams = tuple(enabled_streams)
        else:
            # Initial evaluation before patches exist: TE-REQ-021A defaults
            if any(len(s_group) > 1 for s_group in (videos, audios)):
                calc_streams = ()
            else:
                calc_streams = tuple(s for s in (videos + audios))

        active_source_range = None
        if self._current_stream is not None:
            stored = self._range_session.get_range(asset.id, self._current_stream.id)
            if stored is not None and stored.is_set:
                active_source_range = stored.time_range
        if (
            active_source_range is None
            and self._adapter._current_range is not None
            and self._adapter._current_range.is_set
        ):
            active_source_range = self._adapter._current_range.time_range

        return SourceAvailability(
            asset_id=asset.id,
            components=tuple(components),
            common_range=_common_presentation_range(calc_streams),
            source_range=active_source_range,
            stream_ranges=tuple(stream_ranges_list),
        )

    def _evaluate_media_status(self, asset: Asset) -> str:
        """Evaluate observation against project expected baseline for asset."""
        # Check stream binding existence
        confirmed = [
            s for s in asset.streams if s.id in asset.confirmed_stream_ids
        ]
        if any(s.binding is None for s in confirmed):
            return SourceMediaStatus.UNBOUND

        try:
            target = asset.semantic_media_target
            if isinstance(target, LocalSemanticMediaTarget):
                path = local_media_path_from_target(target)
                if not path.is_file():
                    return SourceMediaStatus.OFFLINE
            else:
                return SourceMediaStatus.UNSUPPORTED
        except Exception:
            return SourceMediaStatus.OFFLINE

        # Query observation owner cache if present
        obs = None
        try:
            batch = self._observation_owner.current_batch()
            if batch is not None:
                obs = batch.deliveries.get(asset.id)
        except Exception:
            pass

        token, _, _ = _status_for_asset(
            asset,
            observation=obs,
            failure=None,
            cancelled=False,
            checking=False,
        )
        if token in {
            SourceMediaStatus.MATCH,
            SourceMediaStatus.UNVERIFIED,
            SourceMediaStatus.OFFLINE,
            SourceMediaStatus.CHANGED,
            SourceMediaStatus.UNBOUND,
            SourceMediaStatus.UNSUPPORTED,
            SourceMediaStatus.BINDING_MISMATCH,
            SourceMediaStatus.DECODE_FAILURE,
        }:
            return token
        return SourceMediaStatus.MATCH

    def _on_seek_requested(self, target: Time) -> None:
        if isinstance(self._current_stream, VideoStream):
            self._dispatch_decode_request(target)

    def _on_scrub_updated(self, target: Time) -> None:
        if isinstance(self._current_stream, VideoStream):
            self._dispatch_decode_request(target)

    def _on_step_requested(self) -> None:
        if (
            isinstance(self._current_stream, VideoStream)
            and self._coordinator is not None
        ):
            self._dispatch_decode_request(self._coordinator.state.position)

    def _on_projection_changed(self, projection: SourceMonitorProjection) -> None:
        if (
            projection.is_playing
            and isinstance(self._current_stream, VideoStream)
            and self._coordinator is not None
        ):
            self._dispatch_decode_request(projection.position)

    def _dispatch_decode_request(self, position: Time) -> None:
        if (
            self._closed
            or self._current_asset is None
            or self._current_stream is None
            or self._coordinator is None
            or not isinstance(self._current_stream, VideoStream)
        ):
            return

        if self._adapter.media_status in {
            SourceMediaStatus.OFFLINE,
            SourceMediaStatus.EMPTY,
        }:
            return

        try:
            target = self._current_asset.semantic_media_target
            if not isinstance(target, LocalSemanticMediaTarget):
                return
            media_path = local_media_path_from_target(target)
        except Exception:
            return

        # Freeze request arguments at dispatch time
        request = SourceVideoDecodeRequest(
            asset_id=self._current_asset.id,
            stream_id=self._current_stream.id,
            source_epoch=self._adapter.source_epoch,
            generation=self._coordinator.generation,
            media_path=media_path,
            presentation_time=position,
            binding=self._current_stream.binding,
            display_transform=self._current_stream.display_transform,
        )

        self._cancel_all_decode_tasks()

        task = _SourceVideoDecodeTask(request)
        task.signals.result_ready.connect(self._on_decode_result_ready)
        task.signals.finished.connect(lambda: self._active_tasks.discard(task))
        self._active_tasks.add(task)
        self._thread_pool.start(task)

    @Slot(object)
    def _on_decode_result_ready(self, result: SourceVideoDecodeResult) -> None:
        """Receive decoded frame carrying frozen request context."""
        if self._closed:
            return
        # Pass frozen request parameters directly into accept_video_frame
        self._adapter.accept_video_frame(
            result.request.generation,
            result.image,
            asset_id=result.request.asset_id,
            stream_id=result.request.stream_id,
            source_epoch=result.request.source_epoch,
        )

    def _cancel_all_decode_tasks(self) -> None:
        for task in tuple(self._active_tasks):
            task.cancelled.set()
        self._active_tasks.clear()

    # -------------------------------------------------------------------------
    # Media observation and mutation notification hooks
    # -------------------------------------------------------------------------
    def on_media_relinked(
        self, asset_id: str, *, compatible: bool, baseline_changed: bool
    ) -> None:
        """Respond to asset Relink: preserve range if compatible and baseline unchanged."""
        self._range_session.handle_relink(
            asset_id,
            is_compatible=compatible,
            baseline_unchanged=not baseline_changed,
        )
        if not (compatible and not baseline_changed):
            self._target_patch.invalidate_for_asset(asset_id)

        if self._current_asset is not None and self._current_asset.id == asset_id:
            asset = next((a for a in self._project.assets if a.id == asset_id), None)
            if asset is not None and self._current_stream is not None:
                match_stream = next(
                    (s for s in asset.streams if s.id == self._current_stream.id),
                    None,
                )
                if match_stream is not None:
                    self.load_asset_stream(asset, match_stream)

    def on_media_replaced(self, asset_id: str) -> None:
        """Respond to asset Replace: range is invalidated and cleared per PM-REQ-049/082."""
        self._range_session.handle_replace(asset_id)
        self._target_patch.invalidate_for_asset(asset_id)
        if self._current_asset is not None and self._current_asset.id == asset_id:
            self._adapter.invalidate_media()
            asset = next((a for a in self._project.assets if a.id == asset_id), None)
            if asset is not None and self._current_stream is not None:
                match_stream = next(
                    (s for s in asset.streams if s.id == self._current_stream.id),
                    None,
                )
                if match_stream is not None:
                    self.load_asset_stream(asset, match_stream)

    def on_media_reselected(self, asset_id: str) -> None:
        """Respond to Stream Reselect: range is invalidated and cleared per PM-REQ-049/082."""
        self._range_session.handle_stream_reselect(asset_id)
        self._target_patch.invalidate_for_asset(asset_id)
        if self._current_asset is not None and self._current_asset.id == asset_id:
            self._adapter.invalidate_media()
            asset = next((a for a in self._project.assets if a.id == asset_id), None)
            if asset is not None:
                # Default to first confirmed video stream or first confirmed audio stream
                confirmed = [
                    s for s in asset.streams if s.id in asset.confirmed_stream_ids
                ]
                videos = [s for s in confirmed if isinstance(s, VideoStream)]
                audios = [s for s in confirmed if isinstance(s, AudioStream)]
                chosen = videos[0] if videos else (audios[0] if audios else None)
                if chosen is not None:
                    self.load_asset_stream(asset, chosen)

    def on_media_observation_changed(self, asset_id: str) -> None:
        """Respond to disk observation change for the given asset."""
        if self._current_asset is not None and self._current_asset.id == asset_id:
            status = self._evaluate_media_status(self._current_asset)
            self._adapter.set_media_status(status)
            self.refresh_target_patch()

    # -------------------------------------------------------------------------
    # Tab lifecycle
    # -------------------------------------------------------------------------
    def handle_tab_switch_away(self) -> None:
        """Handle user switching to another tab: pauses immediately and drops audio."""
        if not self._closed:
            self._adapter.handle_tab_switch_away()

    def handle_tab_switch_back(self) -> None:
        """Handle returning to this tab: remains strictly PAUSED per PM-REQ-085."""
        if not self._closed:
            self._adapter.handle_tab_switch_back()

    def close(self) -> None:
        """Teardown this tab's Source runtime, tasks, and arbiter registrations."""
        if self._closed:
            return
        self._closed = True
        self._cancel_all_decode_tasks()
        self._thread_pool.waitForDone(-1)
        self._playback_arbiter.unregister_source()
        self._target_patch.clear_all()
        self._adapter.close()
        self._panel.detach_adapter()
