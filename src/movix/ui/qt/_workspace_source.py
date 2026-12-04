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
        QTimer,
        Qt,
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

from movix.app import AppendCommandPayload, InsertCommandPayload, OverwriteCommandPayload
from movix.app.placement import plan_source_placement_request
from movix.app.playback import (
    PCMBlock,
    PlaybackErrorKind,
    PlaybackStatus,
)
from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackTargetKind,
)
from movix.app.record_range import RecordPointPlan, RecordRange, plan_record_points
from movix.app.source_playback import (
    SourceAudioSegment,
    SourceAudioWindow,
    SourcePlaybackCoordinator,
    SourcePlaybackState,
)
from movix.app.source_range import (
    SourceRange,
    SourceRangeSession,
)
from movix.app.target_patch import (
    MediaDragIdentity,
    MediaDropEvaluation,
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetPatchBlocker,
    TargetPatchBlockerCode,
    TargetPatchEvaluation,
    TargetPatchSession,
    TargetTrackView,
    media_drag_identity,
    resolve_media_drop_plan,
    target_track_views,
)
from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    CoreError,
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
    AssetMediaObservation,
    AssetObservedMedia,
    CadenceProbeMode,
    ColorReadinessState,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationBatchSubscription,
    MediaObservationFailure,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
    resolve_color_readiness,
)
from movix.media.source_pts import SourcePtsNavigator

from ._workspace_media_panel import _asset_display_name, _status_for_asset
from .audio_playback import QtAudioDeviceAdapter
from .real_media import local_media_path_from_target
from .source_monitor_adapter import (
    SourceMediaStatus,
    SourceMonitorAdapter,
    SourceMonitorProjection,
)
from .source_monitor_panel import SourceMonitorPanel

_SOURCE_AUDIO_BLOCK_TARGET = Time(1, 50)
"""Decode block granularity of one Source audio window (20 ms)."""

_SOURCE_AUDIO_BUFFER = Time(1, 5)
"""Source device ring target: above one accepted window, below its cap."""


class _SourceObservationSignals(QObject):
    delivery = Signal(object, int)
    append_delivery = Signal(object, int)
    append_admission = Signal(object, object)
    insert_delivery = Signal(object, int)
    insert_admission = Signal(object, object)
    overwrite_delivery = Signal(object, int)
    drop_delivery = Signal(object, int)


@dataclass(frozen=True, slots=True)
class AppendAdmissionToken:
    """Frozen correlation captured when the user clicks Append."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    asset_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int


@dataclass(frozen=True, slots=True)
class InsertAdmissionToken:
    """Frozen correlation captured when the user clicks Insert."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    asset_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    record_time: Time
    record_range: RecordRange = RecordRange.unset()


@dataclass(frozen=True, slots=True)
class OverwriteAdmissionToken:
    """Frozen correlation captured when the user clicks Overwrite."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    asset_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    record_time: Time
    record_range: RecordRange = RecordRange.unset()


@dataclass(frozen=True, slots=True)
class DropAdmissionToken:
    """Frozen correlation for one direct-manipulation Media Panel drop.

    Unlike Append/Insert/Overwrite, the dragged Asset is the Media Panel
    selection and may differ from the current Source Monitor Asset, so the
    token freezes that exact Asset plus the drop lane and normalized time.
    """

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    asset_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int
    target_track_id: str | None
    at: Time
    # ``TE-REQ-157``: the drop landed on the reserved band above the video
    # band, so the admission plan must create its Media Track in front of the
    # existing video band. Frozen with the rest of the drop correlation so the
    # committed static result cannot drift from what the ghost promised.
    video_band_top: bool = False


@dataclass(frozen=True, slots=True)
class SourceAudioDecodeFacts:
    """Frozen media facts of the one monitored audio stream of this Source.

    They are captured when the Source is loaded, so a later decode can never
    read a different path/binding/rate and silently answer for another stream.
    """

    asset_id: str
    stream_id: str
    media_path: Path
    binding: ContainerStreamBinding
    presentation_offset: Time
    sample_rate: int


@dataclass(frozen=True, slots=True)
class SourceAudioDecodeRequest:
    """One bounded decode of the frozen monitored audio stream."""

    facts: SourceAudioDecodeFacts
    window: SourceAudioWindow
    output_spec: Any


@dataclass(frozen=True, slots=True)
class SourceAudioDecodeResult:
    """Frozen decode result carrying its original request and PCM blocks."""

    request: SourceAudioDecodeRequest
    segment: SourceAudioSegment


class _SourceAudioDecodeSignals(QObject):
    result_ready = Signal(object)
    failed = Signal(object, object)
    finished = Signal()


class _SourceAudioDecodeTask(QRunnable):
    """Background task decoding one bounded window of the Source audio track."""

    def __init__(
        self,
        request: SourceAudioDecodeRequest,
        decoder: Callable[[Any], Any],
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.request = request
        self.signals = _SourceAudioDecodeSignals()
        self.cancelled = Event()
        self._decoder = decoder

    @Slot()
    def run(self) -> None:
        if self.cancelled.is_set():
            self.signals.finished.emit()
            return
        try:
            segment = _decode_source_audio(self.request, self._decoder)
            if not self.cancelled.is_set():
                self.signals.result_ready.emit(
                    SourceAudioDecodeResult(
                        request=self.request,
                        segment=segment,
                    )
                )
        except Exception as error:
            if not self.cancelled.is_set():
                self.signals.failed.emit(self.request, error)
        finally:
            self.signals.finished.emit()


def _decode_source_audio(
    request: SourceAudioDecodeRequest,
    decoder: Callable[[Any], Any],
) -> SourceAudioSegment:
    """Decode one window through the shared source-independent audio entry."""
    facts = request.facts
    window = request.window
    if not facts.media_path.is_file():
        raise FileNotFoundError(f"Media file not found: {facts.media_path}")
    decode_request = PyAVAudioDecodeRequest(
        media_path=facts.media_path,
        timeline_range=window.timeline_range,
        source_range=window.source_range,
        binding=facts.binding,
        physical_first_presentation_time=facts.presentation_offset,
        source_sample_rate=facts.sample_rate,
        output_spec=request.output_spec,
        block_target=_SOURCE_AUDIO_BLOCK_TARGET,
    )
    segment = decoder(decode_request)
    blocks = tuple(
        PCMBlock(
            generation=window.generation,
            device_epoch=window.device_epoch,
            output_start_frame=int(block.output_start_frame),
            output_end_frame=int(block.output_end_frame),
            payload=bytes(block.payload),
        )
        for block in tuple(getattr(segment, "blocks", ()))
    )
    if not blocks:
        raise ValueError("the source audio decoder returned no PCM")
    return SourceAudioSegment(window=window, blocks=blocks)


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
    # PyAV planes expose their pixels through the buffer protocol; current
    # releases no longer provide ``VideoPlane.to_bytes``.
    buffer = bytes(memoryview(plane))
    if len(buffer) < line_bytes * int(rgb.height):
        raise ValueError("decoded source frame buffer is truncated")
    image = QImage(
        buffer,
        int(rgb.width),
        int(rgb.height),
        line_bytes,
        QImage.Format.Format_RGB888,
    ).copy()
    if image.isNull():
        raise ValueError("decoded source frame could not be converted to an image")

    transform = QTransform()
    if display_transform.mirrored_horizontally:
        transform.scale(-1, 1)
    if display_transform.rotation_degrees_cw != 0:
        transform.rotate(display_transform.rotation_degrees_cw)

    if not transform.isIdentity():
        image = image.transformed(transform)
    return image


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
    - Runs the Append fresh-admission probe asynchronously: the GUI thread never
      blocks on media I/O, and only the queued owner delivery resumes the attempt.
    """

    append_admission = Signal(object, object)
    insert_admission = Signal(object, object)
    overwrite_admission = Signal(object, object)
    drop_admission = Signal(object, object)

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
        session: object,
        range_session: SourceRangeSession | None = None,
        audio_device_factory: Callable[[], object] | None = None,
        audio_decoder: Callable[[Any], Any] | None = None,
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
        # The Program record time readout is a Sequence time, so the panel
        # labels it with the current Sequence edit rate instead of assuming
        # 30/1 (PM-REQ-051/058).
        panel.set_program_edit_rate(project.sequence.program_settings.edit_rate)
        self._session = session
        self._audio_device_factory = audio_device_factory or (
            lambda: QtAudioDeviceAdapter(
                requested_buffer_duration=_SOURCE_AUDIO_BUFFER
            )
        )
        self._audio_decoder = audio_decoder or decode_audio_with_pyav
        self._audio_facts: SourceAudioDecodeFacts | None = None
        self._audio_device: object | None = None
        self._range_session = (
            range_session if range_session is not None else SourceRangeSession()
        )
        self._target_patch = TargetPatchSession()
        self._playback_arbiter = playback_arbiter
        self._observation_owner = observation_owner

        self._signals = _SourceObservationSignals(self)
        self._signals.delivery.connect(
            self._accept_observation_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.append_delivery.connect(
            self._accept_append_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.insert_delivery.connect(
            self._accept_insert_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.overwrite_delivery.connect(
            self._accept_overwrite_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._signals.drop_delivery.connect(
            self._accept_drop_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._observation_generation = 0
        self._observation_subscription: MediaObservationBatchSubscription | None = None
        self._current_observation: AssetMediaObservation | None = None
        self._current_observation_failure: MediaObservationFailure | None = None
        self._current_observation_checking: bool = False
        self._append_admission_token: AppendAdmissionToken | None = None
        self._append_admission_generation = 0
        self._append_subscription: MediaObservationBatchSubscription | None = None
        self._insert_admission_token: InsertAdmissionToken | None = None
        self._insert_admission_generation = 0
        self._insert_subscription: MediaObservationBatchSubscription | None = None
        self._overwrite_admission_token: OverwriteAdmissionToken | None = None
        self._overwrite_admission_generation = 0
        self._overwrite_subscription: MediaObservationBatchSubscription | None = None
        self._drop_admission_token: DropAdmissionToken | None = None
        self._drop_admission_generation = 0
        self._drop_subscription: MediaObservationBatchSubscription | None = None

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

        # Source audio owns its decode thread so a video frame decode can never
        # starve the refill that keeps the device fed.
        self._audio_thread_pool = QThreadPool(self)
        self._audio_thread_pool.setMaxThreadCount(1)
        self._active_audio_tasks: set[_SourceAudioDecodeTask] = set()
        self._panel.seek_requested.connect(self._on_seek_requested)
        self._panel.scrub_updated.connect(self._on_scrub_updated)
        self._panel.step_next_requested.connect(self._on_step_requested)
        self._panel.step_prev_requested.connect(self._on_step_requested)
        # Connected after ``SourceMonitorPanel.attach_adapter`` already routed
        # Stop to ``SourceMonitorAdapter.stop``, so this only asks the existing
        # decode path for the picture the relocated position now denotes.
        self._panel.stop_requested.connect(self._on_stop_requested)
        self._adapter.projection_changed.connect(self._on_projection_changed)
        self._adapter.viewed_stream_changed.connect(
            self._on_viewed_audio_stream_changed
        )
        self._panel.retry_requested.connect(self.retry_source_media)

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

    def _create_source_audio_device(self) -> object:
        """Create one device session and track it for Qt resource release."""
        self._release_detached_audio_devices()
        device = self._audio_device_factory()
        self._audio_device = device
        return device

    def _release_detached_audio_devices(self) -> None:
        """Drop Qt resources of sessions the coordinator already closed."""
        current = (
            None
            if self._coordinator is None
            else self._coordinator.audio_device
        )
        device = self._audio_device
        if device is None or device is current:
            return
        self._audio_device = None
        delete = getattr(device, "deleteLater", None)
        if callable(delete):
            try:
                delete()
            except Exception:
                pass

    def load_asset_stream(
        self,
        asset: Asset,
        stream: VideoStream | AudioStream,
    ) -> None:
        """Activate the given Asset and Stream in this tab's Source Monitor."""
        if self._closed:
            return

        self.cancel_append_admission()
        self.cancel_insert_admission()
        self.cancel_overwrite_admission()
        self.cancel_drop_admission()
        if self._coordinator is not None:
            # The previous Asset/Stream source is replaced, not kept alive: its
            # transport state, timer and decoder references must not outlive the
            # switch to another source (PM-REQ-049, PM-REQ-085).
            try:
                self._coordinator.close()
            except Exception:
                pass
            self._coordinator = None
            self._release_detached_audio_devices()
        self._current_asset = asset
        self._current_stream = stream
        if isinstance(stream, AudioStream):
            # Q1-A: the loaded stream is the viewed/edited stream; the ordered
            # placement selection and the legacy scalar patch stream are
            # separate and are never changed here.
            self._target_patch.set_viewed_audio_stream(asset.id, stream.id)
        self._cancel_all_decode_tasks()
        self._cancel_all_audio_tasks()

        # 1. Request owner-issued media observation
        self._request_observation(asset)

        # 2. Determine initial media observation status
        status = self._evaluate_media_status(asset)

        # 3. Build navigator
        if isinstance(stream, VideoStream):
            try:
                navigator = SourcePtsNavigator.from_video_stream(stream)
            except ValueError:
                # Quick-imported video has no proven cadence yet. Playback
                # and seeking use decoder PTS; stepping must not invent a
                # 25 fps grid or enumerate hours of guesses on the GUI thread.
                navigator = SourcePtsNavigator(
                    presentation_offset=stream.presentation_offset,
                    duration=stream.duration,
                )
        elif isinstance(stream, AudioStream):
            navigator = SourcePtsNavigator.from_audio_stream(stream)
        else:
            raise TypeError(f"Unsupported stream type: {type(stream).__name__}")

        # 3. Build SourcePlaybackCoordinator with exclusion arbiter
        audio_stream, facts = self._resolve_monitored_audio(asset, stream)
        self._audio_facts = facts
        self._coordinator = SourcePlaybackCoordinator(
            asset_id=asset.id,
            stream_id=stream.id,
            navigator=navigator,
            audio_device_factory=(
                None
                if audio_stream is None
                else self._create_source_audio_device
            ),
            audio_stream=audio_stream,
            exclusion_port=self._playback_arbiter,
        )

        # 4. Load into adapter (retrieves per-tab SourceRangeSession cache)
        self._adapter.load_source(
            self._coordinator,
            media_status=status,
            asset_name=_asset_display_name(asset),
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
        self._panel.set_program_edit_rate(
            project.sequence.program_settings.edit_rate
        )
        if self._current_asset is not None:
            fresh = next(
                (asset for asset in project.assets if asset.id == self._current_asset.id),
                None,
            )
            if fresh is None:
                # The active Asset was removed (or an Import was undone). The
                # Source Monitor must not keep editing a ghost Asset, so drop
                # the whole session-only source context for this tab.
                self._clear_missing_source()
                return
            self._current_asset = fresh
            self._adapter.set_asset_name(_asset_display_name(fresh))
        self.refresh_target_patch()

    def _clear_missing_source(self) -> None:
        """Unload a Source whose Asset no longer exists in the Project."""

        removed_id = (
            None if self._current_asset is None else self._current_asset.id
        )
        self.cancel_append_admission()
        self.cancel_insert_admission()
        self.cancel_overwrite_admission()
        self.cancel_drop_admission()
        if self._observation_subscription is not None:
            try:
                self._observation_owner.mark_batch_stale(
                    self._observation_subscription
                )
                self._observation_owner.cancel_batch(
                    self._observation_subscription
                )
            except Exception:
                pass
            self._observation_subscription = None
        self._current_observation = None
        self._current_observation_failure = None
        self._current_observation_checking = False
        self._cancel_all_decode_tasks()
        self._cancel_all_audio_tasks()
        if self._coordinator is not None:
            try:
                self._coordinator.close()
            except Exception:
                pass
            self._coordinator = None
            self._release_detached_audio_devices()
        self._audio_facts = None
        self._adapter.unload_source()
        if removed_id is not None:
            self._range_session.invalidate_for_asset(
                removed_id,
                reason="asset_removed",
            )
            self._target_patch.clear_asset(removed_id)
        self._current_asset = None
        self._current_stream = None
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

    def evaluate_target_patch(self) -> TargetPatchEvaluation | None:
        """Evaluate session target/patch against fresh source and track inputs."""
        if self._closed or self._current_asset is None:
            return None
        availability = self._build_availability(self._current_asset)
        tracks = self._target_track_views()
        rev = self._adapter._patch_revision
        return self._target_patch.evaluate(
            availability,
            tracks=tracks,
            project_revision=rev,
            expected_revision=rev,
        )

    def show_blocker_hint(self, blocker: TargetPatchBlocker) -> None:
        """Forward a structured blocker to the panel hint label."""
        if not self._closed and self._panel is not None:
            self._panel.show_blocker(blocker)

    def resolve_record_plan(
        self,
        evaluation: TargetPatchEvaluation,
        *,
        record_range: RecordRange,
        playhead: Time,
        edit_rate: FrameRate,
    ) -> RecordPointPlan:
        """Resolve the three/four-point record position for one request.

        The record-range owner and planner live in ``movix.app``; this runtime
        only forwards the app-issued patch evaluation and the frozen marks.
        """
        effective_range = evaluation.effective_range
        if effective_range is None:
            raise ValueError("record planning requires an effective source range")
        return plan_record_points(
            source_range=effective_range,
            record_range=record_range,
            playhead=playhead,
            edit_rate=edit_rate,
        )

    def build_append_payload(
        self, evaluation: TargetPatchEvaluation
    ) -> AppendCommandPayload | None:
        """Translate one ready patch evaluation into the Append command payload.

        The Source runtime owns the patch-to-track/stream mapping, so the Qt
        composition root never reinterprets source selection or range policy.
        The Q1-A ordered audio selection is resolved into the frozen composite
        placement request here, so the commit consumes the same app plan the
        ghost/projection promised.
        """
        if not evaluation.is_ready or evaluation.effective_range is None:
            return None
        asset = self._current_asset
        if asset is None or asset.id != evaluation.asset_id:
            return None
        request = self._build_placement_request(
            asset, at=Time.zero()
        )
        if request is None:
            return None
        return AppendCommandPayload(request=request)

    def build_insert_payload(
        self, evaluation: TargetPatchEvaluation, record_time: Time
    ) -> InsertCommandPayload | None:
        """Translate one ready patch evaluation into the Insert command payload."""
        if not evaluation.is_ready or evaluation.effective_range is None:
            return None
        asset = self._current_asset
        if asset is None or asset.id != evaluation.asset_id:
            return None
        request = self._build_placement_request(
            asset, at=record_time
        )
        if request is None:
            return None
        return InsertCommandPayload(
            record_time=record_time,
            request=request,
        )

    def build_overwrite_payload(
        self, evaluation: TargetPatchEvaluation, record_time: Time
    ) -> OverwriteCommandPayload | None:
        """Translate one ready patch evaluation into the Overwrite command payload."""
        if not evaluation.is_ready or evaluation.effective_range is None:
            return None
        asset = self._current_asset
        if asset is None or asset.id != evaluation.asset_id:
            return None
        request = self._build_placement_request(
            asset, at=record_time
        )
        if request is None:
            return None
        return OverwriteCommandPayload(
            record_time=record_time,
            request=request,
        )

    def _build_placement_request(self, asset: Asset, *, at: Time):
        """Resolve the Q1-A ordered placement into the frozen app request.

        The request carries the single target Media Track, the ordered
        components (video + selected audio) and the app-allocated identity. A
        whole-request rejection (invalid selection, out-of-bounds per-stream
        In/Out, two patches targeting different Tracks, or no provable target)
        is surfaced as a structured blocker and never shrunk to a subset.
        """

        availability = self._build_availability(asset)
        try:
            return plan_source_placement_request(
                session=self._target_patch,
                asset=asset,
                availability=availability,
                range_session=self._range_session,
                at=at,
                name=asset.name,
                # The placement-time frame-size default is resolved from the
                # Sequence canvas and this Asset's fresh observation (falling
                # back to its admitted baseline), so a new video Clip lands
                # composed in the same transaction. A source whose display size
                # cannot be confirmed is a structured rejection, not a silent
                # scale of 1.
                canvas=self._project.sequence.program_settings.canvas,
                observation=self._current_observation,
            )
        except CoreError as error:
            self.show_blocker_hint(self._blocker_for_placement_error(error))
            return None

    @staticmethod
    def _blocker_for_placement_error(error: CoreError) -> TargetPatchBlocker:
        from movix.core import ErrorCode

        reason = error.details.get("reason")
        if reason in {"patch_target_missing", "component_track_mismatch"}:
            return TargetPatchBlocker.build(
                TargetPatchBlockerCode.PATCH_TARGET_MISSING
            )
        if error.code in {
            ErrorCode.SOURCE_OUT_OF_BOUNDS,
            ErrorCode.INVALID_TIME_RANGE,
        }:
            return TargetPatchBlocker.build(
                TargetPatchBlockerCode.SOURCE_RANGE_UNAVAILABLE
            )
        return TargetPatchBlocker.build(
            TargetPatchBlockerCode.COMPONENT_UNAVAILABLE
        )

    def _target_track_views(self) -> tuple[TargetTrackView, ...]:
        """Return the app-owned Track projection.

        ``movix.app.target_patch.target_track_views`` is the single owner of the
        Track view; the Qt runtime never scans Clips.
        """

        return target_track_views(self._project)

    def _build_availability(
        self,
        asset: Asset,
        *,
        ready: bool | None = None,
    ) -> SourceAvailability:
        status = self._evaluate_media_status(asset)
        if ready is None:
            ready = status in {
                SourceMediaStatus.MATCH,
                SourceMediaStatus.UNVERIFIED,
            }
        confirmed = tuple(
            stream
            for stream in asset.streams
            if stream.id in asset.confirmed_stream_ids
        )
        videos = tuple(s for s in confirmed if isinstance(s, VideoStream))
        audios = tuple(s for s in confirmed if isinstance(s, AudioStream))
        is_current_asset = (
            self._current_asset is not None
            and self._current_asset.id == asset.id
        )
        current_id = (
            self._current_stream.id
            if is_current_asset and self._current_stream is not None
            else None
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
            if selected is None and self._target_patch.has_explicit_audio_selection(
                asset.id
            ):
                # Q1-A: the ordered placement selection resolves the ambiguity
                # for evaluation/readiness; the full ordered set is still read
                # straight from the session by the placement plan.
                selected = next(
                    (
                        sid
                        for sid in self._target_patch.audio_selected_stream_ids(
                            asset.id
                        )
                        if sid in audio_ids
                    ),
                    None,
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
                if not p.enabled:
                    continue
                if (
                    comp is PatchComponent.AUDIO
                    and self._target_patch.has_explicit_audio_selection(asset.id)
                ):
                    # Q1-A: every selected audio stream participates in the
                    # default common range so a stream without its own In/Out
                    # never receives an out-of-bounds default.
                    for sid in self._target_patch.audio_selected_stream_ids(
                        asset.id
                    ):
                        matched = next(
                            (s for s in stream_group if s.id == sid),
                            None,
                        )
                        if matched is not None:
                            enabled_streams.append(matched)
                    continue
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
        if is_current_asset and self._current_stream is not None:
            stored = self._range_session.get_range(asset.id, self._current_stream.id)
            if stored is not None and stored.is_set:
                active_source_range = stored.time_range
        if not is_current_asset and active_source_range is None:
            # A dragged Asset may carry an explicit In/Out range set while it was
            # the loaded Source; read it per Asset without changing the current
            # Source behaviour above.
            for stream in confirmed:
                stored = self._range_session.get_range(asset.id, stream.id)
                if stored is not None and stored.is_set:
                    active_source_range = stored.time_range
                    break
        if (
            is_current_asset
            and active_source_range is None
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
            # Bind the owning Project's edit rate so the derived placement
            # window is resolved onto the same grid the commit validates
            # (the ghost, admission and commit share ``effective_range``).
            edit_rate=self._project.sequence.program_settings.edit_rate,
        )

    def build_media_drag_identity(
        self,
        asset_id: str,
        tab_id: str,
    ) -> MediaDragIdentity | None:
        """Build the app-owned ghost projection for one dragged Asset.

        It uses the same ``movix.app`` participation/effective-range projection
        as the drop admission, so the empty-Timeline ghost width, promised
        components and committed placement cannot disagree. It is read-only:
        no Project/history/dirty/revision mutation; fresh media admission still
        happens on release.
        """

        if self._closed:
            return None
        asset = self._project.get_asset(asset_id)
        if asset is None:
            return None
        availability = self._build_availability(asset, ready=True)
        return media_drag_identity(
            self._project,
            asset_id,
            tab_id=tab_id,
            patch=self._target_patch,
            availability=availability,
        )

    def _evaluate_media_status(self, asset: Asset) -> str:
        """Evaluate observation against project expected baseline for asset."""
        return self._media_status_for(
            asset,
            observation=self._current_observation,
            failure=self._current_observation_failure,
            checking=self._current_observation_checking,
        )

    def _media_status_for(
        self,
        asset: Asset,
        *,
        observation: object,
        failure: object,
        checking: bool,
    ) -> str:
        """Evaluate one explicit observation against the Asset baseline."""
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

        token, _, _ = _status_for_asset(
            asset,
            observation=observation,
            failure=failure,
            cancelled=False,
            checking=checking,
        )
        if token == "checking":
            return SourceMediaStatus.EMPTY
        if token == "verifying":
            return SourceMediaStatus.UNVERIFIED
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
        return SourceMediaStatus.OFFLINE

    def _observation_scope(self) -> MediaObservationScope:
        """Build the observation scope from the real per-tab ProjectSession."""
        context = self._session._observe_source_context()
        session_observation = self._session.observe()
        return MediaObservationScope(
            tab_id=self.tab_id,
            session_id=self.session_id,
            runtime_id=self.runtime_id,
            runtime_generation=self.runtime_generation,
            project_id=session_observation.project.id,
            project_revision=(
                session_observation.editing.version.project_revision
            ),
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )

    def _observation_batch_request(
        self,
        asset: Asset,
        target: LocalSemanticMediaTarget,
    ) -> MediaObservationBatchRequest:
        """Request the container index interactive placement admission needs.

        Placement consumes the observed container facts (durations, coded
        raster, PAR, display transform, colour) and the persisted Asset facts
        for conform; it never derives frames from whole-file cadence. Cadence
        evidence stays owned by the persisted ``MediaValidationRecord``, so a
        verified Asset is re-proved from the index instead of being decoded
        end to end before the drop can be admitted.
        """

        request = MediaObservationRequest(
            asset_id=asset.id,
            target=target,
            location=MediaLocationObservation(
                target.normalized_absolute_path,
                MediaUriKind.ABSOLUTE_LOCAL,
                target.resolved_location_key,
            ),
            scope=self._observation_scope(),
            cadence_probe_mode=CadenceProbeMode.NONE,
        )
        return MediaObservationBatchRequest(requests=(request,))

    def begin_append_admission(self) -> AppendAdmissionToken | None:
        """Start the async fresh owner-issued admission probe for one Append.

        Returns the frozen correlation token, or ``None`` when the probe could
        not be started. The GUI thread never blocks; the queued owner delivery
        (or an immediate terminal state) resolves the attempt through
        ``append_admission``.
        """
        if self._closed:
            return None
        asset = self._current_asset
        if asset is None:
            return None

        context = self._session._observe_source_context()
        session_observation = self._session.observe()
        token = AppendAdmissionToken(
            tab_id=self.tab_id,
            session_id=self.session_id,
            runtime_id=self.runtime_id,
            runtime_generation=self.runtime_generation,
            asset_id=asset.id,
            project_revision=(
                session_observation.editing.version.project_revision
            ),
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )
        self._append_admission_token = token
        self._append_admission_generation += 1
        generation = self._append_admission_generation
        self._panel.set_append_pending(True)

        target = asset.semantic_media_target
        subscribed = False
        if isinstance(target, LocalSemanticMediaTarget):
            if local_media_path_from_target(target).is_file():
                batch_req = self._observation_batch_request(asset, target)
                try:
                    subscription = self._observation_owner.subscribe_batch(
                        batch_req,
                        lambda delivery, g=generation: (
                            self._signals.append_delivery.emit(delivery, g)
                        ),
                    )
                    self._append_subscription = subscription
                    subscribed = True
                except Exception:
                    subscribed = False
        if not subscribed:
            # No owner I/O can start. Resolve on the next event turn so the
            # caller has already published the frozen token this continuation
            # is correlated against; resolving inline would drop the attempt and
            # leave its blocker unreported.
            QTimer.singleShot(0, self._resolve_append_admission)
        return token

    def cancel_append_admission(self) -> None:
        """Invalidate and cancel the pending Append admission for this tab.

        Bumps the admission generation so any already-queued owner delivery is
        permanently dropped, and cancels/stales the probe's own subscription.
        """
        if (
            self._append_admission_token is None
            and self._append_subscription is None
        ):
            return
        self._append_admission_generation += 1
        self._append_admission_token = None
        self._cancel_append_subscription()
        if not self._closed:
            self._panel.set_append_pending(False)

    def _cancel_append_subscription(self) -> None:
        subscription = self._append_subscription
        self._append_subscription = None
        if subscription is None:
            return
        try:
            self._observation_owner.mark_batch_stale(subscription)
            self._observation_owner.cancel_batch(subscription)
        except Exception:
            pass

    def append_admission_is_pending(self) -> bool:
        return self._append_admission_token is not None

    def _resolve_append_admission(self) -> None:
        """Emit the one Append continuation for the active admission token."""
        token = self._append_admission_token
        if token is None:
            return
        self._append_admission_token = None
        if not self._closed:
            self._panel.set_append_pending(False)
        evaluation = self.evaluate_target_patch()
        self.append_admission.emit(token, evaluation)

    def begin_insert_admission(
        self, record_time: Time, record_range: RecordRange | None = None
    ) -> InsertAdmissionToken | None:
        """Start the async fresh owner-issued admission probe for one Insert."""
        if self._closed:
            return None
        asset = self._current_asset
        if asset is None:
            return None

        context = self._session._observe_source_context()
        session_observation = self._session.observe()
        token = InsertAdmissionToken(
            tab_id=self.tab_id,
            session_id=self.session_id,
            runtime_id=self.runtime_id,
            runtime_generation=self.runtime_generation,
            asset_id=asset.id,
            project_revision=(
                session_observation.editing.version.project_revision
            ),
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
            record_time=record_time,
            record_range=(
                record_range if record_range is not None else RecordRange.unset()
            ),
        )
        self._insert_admission_token = token
        self._insert_admission_generation += 1
        generation = self._insert_admission_generation
        self._panel.set_insert_pending(True)

        target = asset.semantic_media_target
        subscribed = False
        if isinstance(target, LocalSemanticMediaTarget):
            if local_media_path_from_target(target).is_file():
                batch_req = self._observation_batch_request(asset, target)
                try:
                    subscription = self._observation_owner.subscribe_batch(
                        batch_req,
                        lambda delivery, g=generation: (
                            self._signals.insert_delivery.emit(delivery, g)
                        ),
                    )
                    self._insert_subscription = subscription
                    subscribed = True
                except Exception:
                    subscribed = False
        if not subscribed:
            self._resolve_insert_admission()
        return token

    def cancel_insert_admission(self) -> None:
        """Invalidate and cancel the pending Insert admission for this tab."""
        if (
            self._insert_admission_token is None
            and self._insert_subscription is None
        ):
            return
        self._insert_admission_generation += 1
        self._insert_admission_token = None
        self._cancel_insert_subscription()
        if not self._closed:
            self._panel.set_insert_pending(False)

    def _cancel_insert_subscription(self) -> None:
        subscription = self._insert_subscription
        self._insert_subscription = None
        if subscription is None:
            return
        try:
            self._observation_owner.mark_batch_stale(subscription)
            self._observation_owner.cancel_batch(subscription)
        except Exception:
            pass

    def insert_admission_is_pending(self) -> bool:
        return self._insert_admission_token is not None

    def _resolve_insert_admission(self) -> None:
        """Emit the one Insert continuation for the active admission token."""
        token = self._insert_admission_token
        if token is None:
            return
        self._insert_admission_token = None
        if not self._closed:
            self._panel.set_insert_pending(False)
        evaluation = self.evaluate_target_patch()
        self.insert_admission.emit(token, evaluation)

    def begin_overwrite_admission(
        self, record_time: Time, record_range: RecordRange | None = None
    ) -> OverwriteAdmissionToken | None:
        """Start the async fresh owner-issued admission probe for one Overwrite."""
        if self._closed:
            return None
        asset = self._current_asset
        if asset is None:
            return None

        context = self._session._observe_source_context()
        session_observation = self._session.observe()
        token = OverwriteAdmissionToken(
            tab_id=self.tab_id,
            session_id=self.session_id,
            runtime_id=self.runtime_id,
            runtime_generation=self.runtime_generation,
            asset_id=asset.id,
            project_revision=(
                session_observation.editing.version.project_revision
            ),
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
            record_time=record_time,
            record_range=(
                record_range if record_range is not None else RecordRange.unset()
            ),
        )
        self._overwrite_admission_token = token
        self._overwrite_admission_generation += 1
        generation = self._overwrite_admission_generation
        self._panel.set_overwrite_pending(True)

        target = asset.semantic_media_target
        subscribed = False
        if isinstance(target, LocalSemanticMediaTarget):
            if local_media_path_from_target(target).is_file():
                batch_req = self._observation_batch_request(asset, target)
                try:
                    subscription = self._observation_owner.subscribe_batch(
                        batch_req,
                        lambda delivery, g=generation: (
                            self._signals.overwrite_delivery.emit(delivery, g)
                        ),
                    )
                    self._overwrite_subscription = subscription
                    subscribed = True
                except Exception:
                    subscribed = False
        if not subscribed:
            self._resolve_overwrite_admission()
        return token

    def cancel_overwrite_admission(self) -> None:
        """Invalidate and cancel the pending Overwrite admission for this tab."""
        if (
            self._overwrite_admission_token is None
            and self._overwrite_subscription is None
        ):
            return
        self._overwrite_admission_generation += 1
        self._overwrite_admission_token = None
        self._cancel_overwrite_subscription()
        if not self._closed:
            self._panel.set_overwrite_pending(False)

    def _cancel_overwrite_subscription(self) -> None:
        subscription = self._overwrite_subscription
        self._overwrite_subscription = None
        if subscription is None:
            return
        try:
            self._observation_owner.mark_batch_stale(subscription)
            self._observation_owner.cancel_batch(subscription)
        except Exception:
            pass

    def overwrite_admission_is_pending(self) -> bool:
        return self._overwrite_admission_token is not None

    def _resolve_overwrite_admission(self) -> None:
        """Emit the one Overwrite continuation for the active admission token."""
        token = self._overwrite_admission_token
        if token is None:
            return
        self._overwrite_admission_token = None
        if not self._closed:
            self._panel.set_overwrite_pending(False)
        evaluation = self.evaluate_target_patch()
        self.overwrite_admission.emit(token, evaluation)

    def begin_drop_admission(
        self,
        asset_id: str,
        target_track_id: str | None,
        at: Time,
        *,
        video_band_top: bool = False,
    ) -> DropAdmissionToken | None:
        """Start the async fresh owner-issued admission probe for one drop.

        The dragged Asset may differ from the current Source Monitor Asset, so
        the probe never writes the Source Monitor observation; it resolves the
        drop plan from its own delivery and keeps the GUI thread free.
        ``target_track_id=None`` is the empty-Timeline exception: the plan then
        creates the required Tracks in the same transaction.
        """
        if self._closed:
            return None
        asset = self._project.get_asset(asset_id)
        if asset is None:
            return None

        context = self._session._observe_source_context()
        session_observation = self._session.observe()
        token = DropAdmissionToken(
            tab_id=self.tab_id,
            session_id=self.session_id,
            runtime_id=self.runtime_id,
            runtime_generation=self.runtime_generation,
            asset_id=asset.id,
            project_revision=(
                session_observation.editing.version.project_revision
            ),
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
            target_track_id=target_track_id,
            at=at,
            video_band_top=video_band_top,
        )
        self._drop_admission_token = token
        self._drop_admission_generation += 1
        generation = self._drop_admission_generation

        target = asset.semantic_media_target
        subscribed = False
        if isinstance(target, LocalSemanticMediaTarget):
            if local_media_path_from_target(target).is_file():
                batch_req = self._observation_batch_request(asset, target)
                try:
                    subscription = self._observation_owner.subscribe_batch(
                        batch_req,
                        lambda delivery, g=generation: (
                            self._signals.drop_delivery.emit(delivery, g)
                        ),
                    )
                    self._drop_subscription = subscription
                    subscribed = True
                except Exception:
                    subscribed = False
        if not subscribed:
            self._resolve_drop_admission()
        return token

    def cancel_drop_admission(self) -> None:
        """Invalidate and cancel the pending drop admission for this tab."""
        if self._drop_admission_token is None and self._drop_subscription is None:
            return
        self._drop_admission_generation += 1
        self._drop_admission_token = None
        self._cancel_drop_subscription()

    def _cancel_drop_subscription(self) -> None:
        subscription = self._drop_subscription
        self._drop_subscription = None
        if subscription is None:
            return
        try:
            self._observation_owner.mark_batch_stale(subscription)
            self._observation_owner.cancel_batch(subscription)
        except Exception:
            pass

    def drop_admission_is_pending(self) -> bool:
        return self._drop_admission_token is not None

    def _resolve_drop_admission(
        self,
        *,
        observation: object | None = None,
        failure: object | None = None,
    ) -> None:
        """Resolve the live drop token into one placement evaluation."""
        token = self._drop_admission_token
        if token is None:
            return
        self._drop_admission_token = None
        self._cancel_drop_subscription()
        asset = self._project.get_asset(token.asset_id)
        if asset is None:
            self.drop_admission.emit(
                token,
                MediaDropEvaluation(
                    asset_id=token.asset_id,
                    plan=None,
                    blockers=(
                        TargetPatchBlocker.build(
                            TargetPatchBlockerCode.SOURCE_NOT_READY
                        ),
                    ),
                ),
            )
            return
        status = self._media_status_for(
            asset,
            observation=observation,
            failure=failure,
            checking=False,
        )
        ready = status in {
            SourceMediaStatus.MATCH,
            SourceMediaStatus.UNVERIFIED,
        }
        availability = self._build_availability(asset, ready=ready)
        evaluation = resolve_media_drop_plan(
            availability=availability,
            session=self._target_patch,
            tracks=self._target_track_views(),
            target_track_id=token.target_track_id,
            at=token.at,
            asset=asset,
            canvas=self._project.sequence.program_settings.canvas,
            observation=observation,
            video_band_top=token.video_band_top,
        )
        self.drop_admission.emit(token, evaluation)

    def _accept_drop_delivery(self, delivery: object, generation: int) -> None:
        """Resume one drop admission from its own queued owner delivery."""
        token = self._drop_admission_token
        if self._closed or token is None:
            return
        if generation != self._drop_admission_generation:
            return
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return
        if (
            token.tab_id != self.tab_id
            or token.session_id != self.session_id
            or token.runtime_id != self.runtime_id
            or token.runtime_generation != self.runtime_generation
        ):
            return
        member = next(
            (
                item
                for item in delivery.members
                if item.request.asset_id == token.asset_id
            ),
            None,
        )
        observation = None if member is None else member.result
        failure = None if member is None else member.failure
        self._resolve_drop_admission(
            observation=observation,
            failure=failure,
        )

    def _color_warning_code(self) -> str | None:
        """Return a stable restricted-source color warning code, if any."""

        asset = self._current_asset
        stream = self._current_stream
        observation = self._current_observation
        if not isinstance(stream, VideoStream) or asset is None:
            return None
        if not isinstance(observation, AssetObservedMedia):
            return "unknown"
        binding = stream.binding
        if binding is None:
            return "unknown"
        entry = next(
            (
                item
                for item in observation.video_color
                if item.container_stream_index
                == binding.container_stream_index
            ),
            None,
        )
        if entry is None:
            return "unknown"
        if entry.format_stream_id != binding.format_stream_id:
            return "binding_mismatch"
        revision = observation.revision_signature
        facts = entry.facts
        if (
            facts.media_size_bytes,
            facts.media_modified_time_ns,
        ) != (revision.size_bytes, revision.modified_time_ns):
            return "stale"
        readiness = resolve_color_readiness(
            facts,
            self._project.get_color_interpretation(asset.id, stream.id),
        )
        codes = {
            ColorReadinessState.READY: "ready",
            ColorReadinessState.CONFIRMATION_REQUIRED: (
                "confirmation_required"
            ),
            ColorReadinessState.CONFLICT_BLOCKED: "conflict",
            ColorReadinessState.UNSUPPORTED_BLOCKED: "unsupported",
            ColorReadinessState.UNKNOWN_BLOCKED: "unknown",
            ColorReadinessState.STALE: "stale",
        }
        return codes.get(readiness.state)

    def _request_observation(self, asset: Asset) -> bool:
        """Subscribe to owner-issued observation; returns whether I/O started."""
        self._observation_generation += 1
        gen = self._observation_generation
        if self._observation_subscription is not None:
            try:
                self._observation_owner.mark_batch_stale(
                    self._observation_subscription
                )
                self._observation_owner.cancel_batch(
                    self._observation_subscription
                )
            except Exception:
                pass
            self._observation_subscription = None

        self._current_observation = None
        self._current_observation_failure = None
        self._current_observation_checking = True
        self._adapter.set_color_warning(None)

        target = asset.semantic_media_target
        if not isinstance(target, LocalSemanticMediaTarget):
            self._current_observation_checking = False
            self._adapter.set_media_status(SourceMediaStatus.UNSUPPORTED)
            self.refresh_target_patch()
            return False

        path = local_media_path_from_target(target)
        if not path.is_file():
            self._current_observation_checking = False
            self._adapter.set_media_status(SourceMediaStatus.OFFLINE)
            self.refresh_target_patch()
            return False

        batch_req = self._observation_batch_request(asset, target)
        try:
            sub = self._observation_owner.subscribe_batch(
                batch_req,
                lambda delivery, g=gen: self._signals.delivery.emit(
                    delivery, g
                ),
            )
            self._observation_subscription = sub
        except Exception:
            self._current_observation_checking = False
            self._adapter.set_media_status(SourceMediaStatus.OFFLINE)
            self.refresh_target_patch()
            return False
        return True

    @Slot(object, int)
    def _accept_observation_delivery(
        self, delivery: object, generation: int
    ) -> None:
        if self._closed or generation != self._observation_generation:
            return
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return

        self._current_observation_checking = False
        member = None
        if delivery.members and self._current_asset:
            for m in delivery.members:
                if m.request.asset_id == self._current_asset.id:
                    member = m
                    break
        if member is not None:
            self._current_observation = member.result
            self._current_observation_failure = member.failure
        else:
            self._current_observation = None
            self._current_observation_failure = None

        if self._current_asset is not None:
            status = self._evaluate_media_status(self._current_asset)
            self._adapter.set_media_status(status)
            self._adapter.set_color_warning(self._color_warning_code())
            self.refresh_target_patch()
            self._ensure_initial_frame()

    @Slot(object, int)
    def _accept_append_delivery(self, delivery: object, generation: int) -> None:
        """Resume one Append admission from its own queued owner delivery.

        The delivery must match the live admission generation, the frozen
        tab/session/runtime correlation, and the current Asset; anything else
        (cancelled, superseded, switched, closed) is discarded without touching
        the published observation, media status, or patch projection.
        """
        token = self._append_admission_token
        if self._closed or token is None:
            return
        if generation != self._append_admission_generation:
            return
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return
        if (
            token.tab_id != self.tab_id
            or token.session_id != self.session_id
            or token.runtime_id != self.runtime_id
            or token.runtime_generation != self.runtime_generation
        ):
            return
        asset = self._current_asset
        if asset is None or asset.id != token.asset_id:
            return

        member = next(
            (
                item
                for item in delivery.members
                if item.request.asset_id == token.asset_id
            ),
            None,
        )
        if member is not None:
            self._current_observation = member.result
            self._current_observation_failure = member.failure
            self._current_observation_checking = False
            status = self._evaluate_media_status(asset)
            self._adapter.set_media_status(status)
            self.refresh_target_patch()
        self._resolve_append_admission()

    def _accept_insert_delivery(
        self,
        delivery: object,
        generation: int,
    ) -> None:
        """Receive one owner-issued batch delivery for the pending Insert admission."""
        token = self._insert_admission_token
        if self._closed or token is None:
            return
        if generation != self._insert_admission_generation:
            return
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return
        if (
            token.tab_id != self.tab_id
            or token.session_id != self.session_id
            or token.runtime_id != self.runtime_id
            or token.runtime_generation != self.runtime_generation
        ):
            return
        asset = self._current_asset
        if asset is None or asset.id != token.asset_id:
            return

        member = next(
            (
                item
                for item in delivery.members
                if item.request.asset_id == token.asset_id
            ),
            None,
        )
        if member is not None:
            self._current_observation = member.result
            self._current_observation_failure = member.failure
            self._current_observation_checking = False
            status = self._evaluate_media_status(asset)
            self._adapter.set_media_status(status)
            self.refresh_target_patch()
        self._resolve_insert_admission()

    def _accept_overwrite_delivery(
        self,
        delivery: object,
        generation: int,
    ) -> None:
        """Receive one owner-issued batch delivery for the pending Overwrite admission."""
        token = self._overwrite_admission_token
        if self._closed or token is None:
            return
        if generation != self._overwrite_admission_generation:
            return
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return
        if (
            token.tab_id != self.tab_id
            or token.session_id != self.session_id
            or token.runtime_id != self.runtime_id
            or token.runtime_generation != self.runtime_generation
        ):
            return
        asset = self._current_asset
        if asset is None or asset.id != token.asset_id:
            return

        member = next(
            (
                item
                for item in delivery.members
                if item.request.asset_id == token.asset_id
            ),
            None,
        )
        if member is not None:
            self._current_observation = member.result
            self._current_observation_failure = member.failure
            self._current_observation_checking = False
            status = self._evaluate_media_status(asset)
            self._adapter.set_media_status(status)
            self.refresh_target_patch()
        self._resolve_overwrite_admission()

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

    def _on_stop_requested(self) -> None:
        """Request the Source start picture after ``Stop`` (PM-REQ-003).

        ``SourceMonitorAdapter.stop`` already moved the coordinator to
        ``navigator.source_start`` and kept it strictly PAUSED; the paused
        projection never asks for a frame, so without this the panel would keep
        showing the picture of the abandoned position. The request uses the
        existing decode path and the post-Stop generation, so a late frame from
        the previous generation is rejected by ``accept_video_frame``.
        """

        if (
            isinstance(self._current_stream, VideoStream)
            and self._coordinator is not None
        ):
            self._dispatch_decode_request(self._coordinator.state.position)

    def mark_current_source_in(self) -> SourceMonitorProjection | None:
        """I: the same In mark the Source Monitor button sets."""

        if self._closed:
            return None
        return self._adapter.mark_in()

    def mark_current_source_out(self) -> SourceMonitorProjection | None:
        """O: the same Out mark the Source Monitor button sets."""

        if self._closed:
            return None
        return self._adapter.mark_out()

    def _on_projection_changed(self, projection: SourceMonitorProjection) -> None:
        if (
            projection.is_playing
            and isinstance(self._current_stream, VideoStream)
            and self._coordinator is not None
        ):
            self._dispatch_decode_request(projection.position)
        if projection.is_playing:
            self._pump_source_audio()
        else:
            # A paused/ended/failed run owns no device session; release the Qt
            # resources of a session the coordinator already closed.
            self._release_detached_audio_devices()

    def _on_viewed_audio_stream_changed(self, stream_id: str) -> None:
        """Retarget the Source edit target after a Q1-A view action.

        Reuses the existing coordinator/range owner: loading the stream makes
        playback/positioning and In/Out target that stream. The ordered placement
        selection and the legacy scalar patch stream are untouched.
        """

        if self._closed or self._current_asset is None:
            return
        if (
            self._current_stream is not None
            and self._current_stream.id == stream_id
        ):
            return
        asset = self._current_asset
        stream = next(
            (
                item
                for item in asset.streams
                if item.id == stream_id and isinstance(item, AudioStream)
            ),
            None,
        )
        if stream is None:
            return
        self.load_asset_stream(asset, stream)

    def _resolve_monitored_audio(
        self,
        asset: Asset,
        stream: VideoStream | AudioStream,
    ) -> tuple[AudioStream | None, SourceAudioDecodeFacts | None]:
        """Resolve the one audio stream this Source run monitors.

        This reuses the existing source-component resolution instead of adding a
        second stream-selection rule: an explicitly loaded audio stream is the
        monitored stream, otherwise the Asset's single or explicitly selected
        AUDIO component is. Several confirmed audio streams without a pick stay
        silent, exactly as the placement default never guesses (TE-REQ-021A).
        """
        if isinstance(stream, AudioStream):
            audio: AudioStream | None = stream
        else:
            availability = self._build_availability(asset)
            component = availability.component_for(PatchComponent.AUDIO)
            resolved = (
                None if component is None else component.resolved_stream_id
            )
            audio = next(
                (
                    item
                    for item in asset.streams
                    if item.id == resolved and isinstance(item, AudioStream)
                ),
                None,
            )
        if audio is None or audio.binding is None or audio.sample_rate is None:
            return None, None
        try:
            media_path = local_media_path_from_target(
                asset.semantic_media_target
            )
        except Exception:
            return None, None
        facts = SourceAudioDecodeFacts(
            asset_id=asset.id,
            stream_id=audio.id,
            media_path=media_path,
            binding=audio.binding,
            presentation_offset=audio.presentation_offset,
            sample_rate=audio.sample_rate,
        )
        return audio, facts

    def _pump_source_audio(self) -> None:
        """Dispatch the one audio window the Source transport asks for."""
        if self._closed or self._coordinator is None:
            return
        facts = self._audio_facts
        window = self._coordinator.take_audio_window()
        if window is None or facts is None:
            self._release_detached_audio_devices()
            return
        device = self._coordinator.audio_device
        if device is None:
            return
        request = SourceAudioDecodeRequest(
            facts=facts,
            window=window,
            output_spec=device.output_spec,
        )
        task = _SourceAudioDecodeTask(request, self._audio_decoder)
        task.signals.result_ready.connect(self._on_audio_decode_result_ready)
        task.signals.failed.connect(self._on_audio_decode_failed)
        task.signals.finished.connect(
            lambda: self._active_audio_tasks.discard(task)
        )
        self._active_audio_tasks.add(task)
        self._audio_thread_pool.start(task)

    @Slot(object)
    def _on_audio_decode_result_ready(self, result: object) -> None:
        """Hand one decoded window to the transport that requested it."""
        if self._closed or self._coordinator is None:
            return
        try:
            self._coordinator.accept_audio_segment(result.segment)
        except Exception:
            return
        self._release_detached_audio_devices()

    @Slot(object, object)
    def _on_audio_decode_failed(
        self,
        request: object,
        error: BaseException,
    ) -> None:
        """Project one failed audio decode as a typed, retryable failure."""
        if self._closed or self._coordinator is None:
            return
        code = getattr(error, "code", None)
        if not isinstance(code, str) or not code:
            code = "source_audio_decode_failed"
        self._coordinator.report_audio_failure(
            request.window,
            PlaybackErrorKind.MEDIA,
            code,
            self._decode_failure_detail(error),
        )

    def _cancel_all_audio_tasks(self) -> None:
        for task in tuple(self._active_audio_tasks):
            task.cancelled.set()
        self._active_audio_tasks.clear()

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
        task.signals.failed.connect(
            lambda error, frozen=request: self._on_decode_failed(frozen, error)
        )
        task.signals.finished.connect(lambda: self._active_tasks.discard(task))
        self._active_tasks.add(task)
        self._thread_pool.start(task)

    def _ensure_initial_frame(self) -> None:
        """Decode the current source position once when no frame is accepted.

        Observation completes after the load path already sampled the media
        status, so without this the Source Monitor would keep showing its
        loading placeholder until the user touched a transport control.
        """

        if self._closed or self._coordinator is None:
            return
        if not isinstance(self._current_stream, VideoStream):
            return
        if self._adapter.current_frame is not None:
            return
        self._dispatch_decode_request(self._coordinator.state.position)

    def _on_decode_failed(
        self,
        request: SourceVideoDecodeRequest,
        error: BaseException,
    ) -> None:
        """Project one failed source decode instead of discarding it."""

        if self._closed or self._coordinator is None:
            return
        if self._coordinator.is_stale_generation(request.generation):
            return
        if request.source_epoch != self._adapter.source_epoch:
            return
        if self._current_asset is None or request.asset_id != self._current_asset.id:
            return
        if (
            self._current_stream is None
            or request.stream_id != self._current_stream.id
        ):
            return
        self._adapter.set_media_status(
            SourceMediaStatus.DECODE_FAILURE,
            hint_detail=self._decode_failure_detail(error),
        )
        self.refresh_target_patch()

    @staticmethod
    def _decode_failure_detail(error: BaseException) -> str:
        """Return a bounded, non-localisable reason for a failed decode."""

        if isinstance(error, FileNotFoundError):
            return "media file is missing"
        if isinstance(error, ModuleNotFoundError):
            return "video decoder is unavailable"
        message = " ".join(str(error).split())
        if message:
            return f"{type(error).__name__}: {message}"[:160]
        return type(error).__name__

    @Slot(object)
    def _on_decode_result_ready(self, result: SourceVideoDecodeResult) -> None:
        """Receive decoded frame carrying frozen request context."""
        if self._closed:
            return
        # Pass frozen request parameters directly into accept_video_frame
        accepted = self._adapter.accept_video_frame(
            result.request.generation,
            result.image,
            asset_id=result.request.asset_id,
            stream_id=result.request.stream_id,
            source_epoch=result.request.source_epoch,
        )
        if (
            accepted
            and self._adapter.media_status == SourceMediaStatus.DECODE_FAILURE
            and self._current_asset is not None
        ):
            # A later frame proved the stream decodable, so the sticky failure
            # must stop hiding the accepted frame.
            self._adapter.set_media_status(
                self._evaluate_media_status(self._current_asset)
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
            self._request_observation(self._current_asset)

    # -------------------------------------------------------------------------
    # Tab lifecycle
    # -------------------------------------------------------------------------
    def handle_tab_switch_away(self) -> None:
        """Handle user switching to another tab: pauses immediately and drops audio."""
        if not self._closed:
            self.cancel_append_admission()
            self.cancel_insert_admission()
            self.cancel_overwrite_admission()
            self.cancel_drop_admission()
            self._cancel_all_audio_tasks()
            self._adapter.handle_tab_switch_away()
            self._release_detached_audio_devices()

    def handle_source_monitor_hidden(self) -> None:
        """Release the Source Monitor view when the user returns to Program.

        Which monitor is visible is not a transport state (only playback itself
        is mutually exclusive, ``OPEN-057``), so this never pauses or seeks the
        Source. It cancels the admissions that were started from the now hidden
        panel and drops their queued results, plus any in-flight decode work;
        the session-only position, In/Out range, patch targets and an active
        Source playback are kept until the user or the arbiter stops it.
        """
        if self._closed:
            return
        self.cancel_append_admission()
        self.cancel_insert_admission()
        self.cancel_overwrite_admission()
        self.cancel_drop_admission()
        self._cancel_all_decode_tasks()
        if self._panel is not None:
            self._panel.set_append_pending(False)
            self._panel.set_insert_pending(False)
            self._panel.set_overwrite_pending(False)

    def set_record_time(self, at: Time | None) -> None:
        """Project the Program record time into this tab's Source panel.

        The value is read-only presentation of the Program owner's accepted
        position (``PM-REQ-050``): the Source runtime never stores it as
        transport state, never writes it to Project/history and never uses it
        to resolve a placement, which keeps the placement owner's frozen
        record time authoritative at dispatch.
        """
        if self._closed or self._panel is None:
            return
        self._panel.set_record_time(at)

    def retry_source_media(self) -> None:
        """Retry a failed Source media or decode state.

        The panel's retry intent is already wired to ``SourceMonitorAdapter``
        (which clears a transport error); this runtime half re-asks the owner.
        Media observation stays the only authority for ``offline``/``changed``
        and the decoder the only authority for ``decode failure``, so a retry
        re-requests owner observation and then samples the current source
        position once for video. Nothing here touches Project/history.
        """
        if self._closed:
            return
        asset = self._current_asset
        if asset is not None:
            self._request_observation(asset)
            self.refresh_target_patch()
            self._ensure_initial_frame()
        self._release_detached_audio_devices()

    def handle_tab_switch_back(self) -> None:
        """Handle returning to this tab: remains strictly PAUSED per PM-REQ-085."""
        if self._closed:
            return
        self._adapter.handle_tab_switch_back()
        # Rebuild fresh owner-issued evidence for the current Source after the
        # cancellation performed on switch-away.
        if self._current_asset is not None:
            self._request_observation(self._current_asset)

    def close(self) -> None:
        """Teardown this tab's Source runtime, tasks, and arbiter registrations."""
        if self._closed:
            return
        self._closed = True
        self._append_admission_generation += 1
        self._append_admission_token = None
        self._cancel_append_subscription()
        self._insert_admission_generation += 1
        self._insert_admission_token = None
        self._cancel_insert_subscription()
        self._overwrite_admission_generation += 1
        self._overwrite_admission_token = None
        self._cancel_overwrite_subscription()
        self._drop_admission_generation += 1
        self._drop_admission_token = None
        self._cancel_drop_subscription()
        if self._observation_subscription is not None:
            try:
                self._observation_owner.mark_batch_stale(
                    self._observation_subscription
                )
                self._observation_owner.cancel_batch(
                    self._observation_subscription
                )
            except Exception:
                pass
            self._observation_subscription = None
        self._current_observation = None
        self._current_observation_failure = None
        self._cancel_all_decode_tasks()
        self._cancel_all_audio_tasks()
        self._thread_pool.waitForDone(-1)
        self._audio_thread_pool.waitForDone(-1)
        if self._coordinator is not None:
            try:
                self._coordinator.close()
            except Exception:
                pass
            self._coordinator = None
        self._release_detached_audio_devices()
        self._audio_facts = None
        self._playback_arbiter.unregister_source()
        self._target_patch.clear_all()
        self._adapter.close()
        self._panel.detach_adapter()
