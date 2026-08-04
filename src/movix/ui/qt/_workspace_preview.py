from __future__ import annotations

from pathlib import Path
from typing import Callable

try:
    from PySide6.QtCore import QObject, Qt, Signal, Slot
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the viewer."
        ) from error
    raise

from movix.app import (
    AVPreviewCoordinator,
    CommandId,
    MonotonicPlaybackClock,
    PlaybackError,
    PlaybackPortFailure,
    PlaybackStatus,
    PreviewCommandObservation,
    has_future_linked_preview_audio,
)
from movix.core import EntityId, Project, Time

from .audio_playback import PyAVAudioDecoderAdapter, QtAudioDeviceAdapter
from .av_preview_controller import QtAVPreviewController
from .preview_panel import ReferencePreviewPanel
from .real_media import PyAVVideoDecoderAdapter


class _WorkspacePreviewRuntime(QObject):
    """Exact per-tab Preview composition; AVPreviewCoordinator owns all state."""

    _teardown_requested = Signal()

    def __init__(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
        project: Project,
        project_path: Path,
        panel: ReferencePreviewPanel,
        parent: QObject,
        transport_callback: Callable[[CommandId], None],
        seek_callback: Callable[[Time], None],
    ) -> None:
        super().__init__(parent)
        timeline_id = project.sequence.timeline_id
        project_directory = project_path.parent
        video_decoder = PyAVVideoDecoderAdapter(
            parent,
            project_directory=project_directory,
        )
        audio_decoder = None
        audio_device = None
        startup_audio_error: PlaybackPortFailure | None = None
        if has_future_linked_preview_audio(project, timeline_id):
            audio_decoder = PyAVAudioDecoderAdapter(
                parent,
                project_directory=project_directory,
            )
            try:
                audio_device = QtAudioDeviceAdapter(parent)
            except PlaybackPortFailure as error:
                startup_audio_error = error
        coordinator = AVPreviewCoordinator(
            project=project,
            timeline_id=timeline_id,
            clock=MonotonicPlaybackClock(),
            audio_device=audio_device,
            audio_decoder=audio_decoder,
            video_decoder=video_decoder,
        )
        controller = QtAVPreviewController(
            coordinator=coordinator,
            panel=panel,
            audio_decoder=audio_decoder,
            video_decoder=video_decoder,
            audio_device=audio_device,
            parent=parent,
        )
        controller._disconnect_panel_transport()
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._project_path = project_path
        self._panel = panel
        self._coordinator = coordinator
        self._controller = controller
        self._video_decoder = video_decoder
        self._audio_decoder = audio_decoder
        self._transport_callback = transport_callback
        self._seek_callback = seek_callback
        self._closed = False
        self._teardown_error: BaseException | None = None
        self._teardown_requested.connect(
            self._teardown_on_owner_thread,
            Qt.ConnectionType.BlockingQueuedConnection,
        )
        panel.play_requested.connect(self._toggle_requested)
        panel.pause_requested.connect(self._toggle_requested)
        panel.retry_requested.connect(self._retry_requested)
        try:
            panel.seek_requested.disconnect(controller.seek)
        except (RuntimeError, TypeError):
            pass
        panel.seek_requested.connect(self._seek_requested)
        self._configure_project(project)
        if startup_audio_error is not None:
            self._controller.accept_error(
                PlaybackError(
                    generation=coordinator.state.generation,
                    device_epoch=coordinator.state.device_epoch,
                    kind=startup_audio_error.kind,
                    code=startup_audio_error.code,
                    message=startup_audio_error.message,
                )
            )

    @property
    def coordinator(self) -> AVPreviewCoordinator:
        return self._coordinator

    @property
    def panel(self) -> ReferencePreviewPanel:
        return self._panel

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def project_path(self) -> Path:
        return self._project_path

    def observe_preview(self) -> PreviewCommandObservation:
        state = self._coordinator.state
        return PreviewCommandObservation(
            self._tab_id,
            self._session_id,
            self._runtime_id,
            self._runtime_generation,
            state.playback_status,
            state.requested_playing,
            state.video_time,
        )

    def invoke_preview(
        self, command_id: CommandId
    ) -> tuple[PreviewCommandObservation, PlaybackError | None]:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        if command_id is CommandId.PLAYBACK_TOGGLE:
            if self._coordinator.state.requested_playing:
                state = self._coordinator.pause()
            else:
                state = self._coordinator.play()
        elif command_id is CommandId.PLAYBACK_BEGIN:
            state = self._coordinator.seek(Time.zero())
        elif command_id is CommandId.PLAYBACK_RETRY:
            state = self._coordinator.retry()
        else:
            raise ValueError("command_id is not a Preview command")
        self._controller.display_state(state)
        error = state.error if state.playback_status is PlaybackStatus.ERROR else None
        return self.observe_preview(), error

    def refresh_project(
        self,
        project: Project,
        project_path: Path,
    ) -> PreviewCommandObservation:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        if not isinstance(project_path, Path) or not project_path.is_absolute():
            raise ValueError("project_path must be an absolute Path")
        if project.id != self._coordinator.project.id:
            raise ValueError("preview Project identity cannot change")
        project.get_timeline(project.sequence.timeline_id)
        if project_path != self._project_path:
            project_directory = project_path.parent
            self._video_decoder._refresh_project_directory(project_directory)
            if self._audio_decoder is not None:
                self._audio_decoder._refresh_project_directory(project_directory)
            self._project_path = project_path
        state = self._coordinator._refresh_project(project)
        self._configure_project(project)
        self._controller.display_state(state)
        return self.observe_preview()

    def _seek(self, at: Time) -> PreviewCommandObservation:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        self._controller.display_state(self._coordinator.seek(at))
        return self.observe_preview()

    def pause_for_foreground_loss(self) -> PreviewCommandObservation:
        if not self._closed:
            self._controller.pause()
        return self.observe_preview()

    def close(self) -> PreviewCommandObservation:
        self.teardown_preview()
        return self.observe_preview()

    def teardown_preview(self) -> None:
        if self._closed:
            return
        self._teardown_error = None
        if self.thread().isCurrentThread():
            self._teardown_on_owner_thread()
        else:
            self._teardown_requested.emit()
        error = self._teardown_error
        self._teardown_error = None
        if error is not None:
            raise error

    @Slot()
    def _teardown_on_owner_thread(self) -> None:
        if self._closed:
            return
        restored_controller_seek = False
        try:
            if not self._controller.is_closed:
                self._panel.seek_requested.connect(self._controller.seek)
                restored_controller_seek = True
            self._controller.close()
            if self._coordinator.state.playback_status is not PlaybackStatus.CLOSED:
                self._panel.set_av_preview_state(self._coordinator.close())
        except BaseException as error:
            self._teardown_error = error
        else:
            self._closed = True
        finally:
            if restored_controller_seek and not self._controller.is_closed:
                try:
                    self._panel.seek_requested.disconnect(self._controller.seek)
                except (RuntimeError, TypeError):
                    pass

    def _configure_project(self, project: Project) -> None:
        timeline = project.get_timeline(project.sequence.timeline_id)
        self._panel.configure_timeline(
            edit_rate=project.sequence.program_settings.edit_rate,
            duration=timeline.duration,
        )

    def _toggle_requested(self) -> None:
        if not self._closed:
            self._transport_callback(CommandId.PLAYBACK_TOGGLE)

    def _retry_requested(self) -> None:
        if not self._closed:
            self._transport_callback(CommandId.PLAYBACK_RETRY)

    def _seek_requested(self, at: Time) -> None:
        if not self._closed:
            self._seek_callback(at)


__all__: list[str] = []
