from __future__ import annotations

from dataclasses import replace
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
    AVPreviewState,
    AudioDeviceRunState,
    CommandId,
    MonotonicPlaybackClock,
    PlaybackClockKind,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackPortFailure,
    PlaybackStatus,
    PreviewCommandObservation,
    PreviewProgramPreflightResult,
    ProjectSession,
    VisualStatus,
    evaluate_preview_program_preflight,
)
from movix.app import build_media_observation_batch_plan
from movix.core import EntityId, Project, Time
from movix.media import (
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationOwner,
)

from .audio_playback import PyAVAudioDecoderAdapter, QtAudioDeviceAdapter
from .av_preview_controller import QtAVPreviewController
from .preview_panel import ReferencePreviewPanel
from .real_media import PyAVVideoDecoderAdapter


class _ObservationSignals(QObject):
    completed = Signal(object)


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
        project_revision: int,
        session: ProjectSession,
        project_path: Path,
        panel: ReferencePreviewPanel,
        parent: QObject,
        transport_callback: Callable[[CommandId], None],
        seek_callback: Callable[[Time], None],
        observation_callback: Callable[[PreviewCommandObservation], None],
        observation_owner: MediaObservationOwner,
    ) -> None:
        super().__init__(parent)
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._session = session
        self._owner = parent
        self._observation_owner = observation_owner
        self._project = project
        self._project_id = project.id
        self._project_revision = project_revision
        self._project_path = project_path
        self._panel = panel
        self._transport_callback = transport_callback
        self._seek_callback = seek_callback
        self._observation_callback = observation_callback
        self._closed = False
        self._teardown_error: BaseException | None = None
        self._coordinator: AVPreviewCoordinator | None = None
        self._controller: QtAVPreviewController | None = None
        self._video_decoder: PyAVVideoDecoderAdapter | None = None
        self._audio_decoder: PyAVAudioDecoderAdapter | None = None
        self._blocked_state: AVPreviewState | None = None
        self._batch_subscription: MediaObservationBatchSubscription | None = None
        self._batch_plan = None
        self._request_revision = 0
        self._signals = _ObservationSignals(self)
        self._signals.completed.connect(
            self._observed_batch,
            Qt.ConnectionType.QueuedConnection,
        )
        self._teardown_requested.connect(
            self._teardown_on_owner_thread,
            Qt.ConnectionType.BlockingQueuedConnection,
        )
        panel.play_requested.connect(self._toggle_requested)
        panel.pause_requested.connect(self._toggle_requested)
        panel.retry_requested.connect(self._retry_requested)
        panel.seek_requested.connect(self._seek_requested)
        self._subscribe_batch(project, project_revision)

    @property
    def coordinator(self) -> AVPreviewCoordinator | None:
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
        state = self._state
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
        if self._coordinator is None:
            return self.observe_preview(), self._state.error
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
        if self._controller is not None:
            self._controller.display_state(state)
        error = state.error if state.playback_status is PlaybackStatus.ERROR else None
        return self.observe_preview(), error

    def refresh_project(
        self,
        project: Project,
        project_path: Path,
        project_revision: int | None = None,
    ) -> PreviewCommandObservation:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        if not isinstance(project_path, Path) or not project_path.is_absolute():
            raise ValueError("project_path must be an absolute Path")
        if project.id != self._project_id:
            raise ValueError("preview Project identity cannot change")
        project.get_timeline(project.sequence.timeline_id)
        if project_revision is None:
            project_revision = self._session.observe().state.project_revision
        self._invalidate_batch(stale=True)
        self._release_stack()
        self._project = project
        self._project_revision = project_revision
        self._project_path = project_path
        self._subscribe_batch(project, project_revision)
        return self.observe_preview()

    def _seek(self, at: Time) -> PreviewCommandObservation:
        if self._closed:
            raise RuntimeError("Preview runtime is closed")
        if self._coordinator is not None and self._controller is not None:
            self._controller.display_state(self._coordinator.seek(at))
        return self.observe_preview()

    def pause_for_foreground_loss(self) -> PreviewCommandObservation:
        if not self._closed and self._controller is not None:
            self._controller.pause()
        return self.observe_preview()

    def close(self) -> PreviewCommandObservation:
        self._invalidate_batch(stale=False)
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
            if self._controller is not None and not self._controller.is_closed:
                self._panel.seek_requested.connect(self._controller.seek)
                restored_controller_seek = True
            if self._controller is not None:
                self._controller.close()
            if (
                self._coordinator is not None
                and self._coordinator.state.playback_status is not PlaybackStatus.CLOSED
            ):
                self._panel.set_av_preview_state(self._coordinator.close())
            elif self._blocked_state is not None:
                self._blocked_state = _closed_preview_state(self._blocked_state)
                self._panel.set_av_preview_state(self._blocked_state)
        except BaseException as error:
            self._teardown_error = error
        else:
            self._closed = True
        finally:
            if (
                restored_controller_seek
                and self._controller is not None
                and not self._controller.is_closed
            ):
                try:
                    self._panel.seek_requested.disconnect(self._controller.seek)
                except (RuntimeError, TypeError):
                    pass

    def _subscribe_batch(self, project: Project, project_revision: int) -> None:
        self._project_id = project.id
        self._project = project
        self._request_revision += 1
        context = self._session._observe_source_context()
        try:
            plan = build_media_observation_batch_plan(
                project,
                session_id=self._session_id,
                project_revision=project_revision,
                tab_id=self._tab_id,
                runtime_id=self._runtime_id,
                runtime_generation=self._runtime_generation,
                source_context_id=context.source_context_id,
                source_context_revision=context.source_context_revision,
            )
            self._batch_plan = plan
            self._blocked_state = _blocked_preview_state(
                ("media_observation_pending", "Waiting for media observation")
            )
            self._panel.set_av_preview_state(self._blocked_state)
            self._batch_subscription = self._observation_owner.subscribe_batch(
                plan.request,
                self._signals.completed.emit,
            )
        except Exception as error:
            self._batch_plan = None
            self._batch_subscription = None
            self._blocked_state = _blocked_preview_state(
                ("media_observation_unavailable", str(error))
            )
            self._panel.set_av_preview_state(self._blocked_state)

    def _observed_batch(self, delivery: object) -> None:
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        subscription = self._batch_subscription
        plan = self._batch_plan
        if (
            self._closed
            or subscription is None
            or plan is None
            or delivery.subscription_id != subscription.subscription_id
        ):
            return
        self._batch_subscription = None
        self._batch_plan = None
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            self._set_blocked(
                delivery.lifecycle.value,
                "Media observation did not reach a final result",
            )
            return
        worker_failure = next(
            (
                member
                for member in delivery.members
                if (
                    member.lifecycle is MediaObservationLifecycle.FAILED
                    and member.result is None
                    and member.failure is not None
                    and member.failure.reason
                    is MediaObservationFailureReason.WORKER_FAILED
                )
            ),
            None,
        )
        if worker_failure is not None:
            self._set_blocked(
                MediaObservationFailureReason.WORKER_FAILED.value,
                worker_failure.failure.message,
            )
            return
        context = plan.scope
        try:
            preflight = evaluate_preview_program_preflight(
                self._project,
                session_id=self._session_id,
                project_revision=self._project_revision,
                tab_id=self._tab_id,
                runtime_id=self._runtime_id,
                runtime_generation=self._runtime_generation,
                source_context_id=context.source_context_id,
                source_context_revision=context.source_context_revision,
                request_id=f"preview-{self._runtime_id}-{self._project_revision}",
                batch=delivery,
                request_revision=self._request_revision,
            )
            if not isinstance(preflight, PreviewProgramPreflightResult):
                raise TypeError("Preview adapter returned an unsupported result")
        except Exception as error:
            self._set_blocked("media_preflight_invalid", str(error))
            return
        if preflight.program is None:
            self._set_blocked(*_preflight_error(preflight.result))
            return
        self._start_stack(preflight.program)

    def _set_blocked(self, code: str, message: str) -> None:
        self._release_stack()
        self._blocked_state = _blocked_preview_state((code, message))
        self._panel.set_av_preview_state(self._blocked_state)
        self._observation_callback(self.observe_preview())

    def _invalidate_batch(self, *, stale: bool) -> None:
        subscription = self._batch_subscription
        self._batch_subscription = None
        self._batch_plan = None
        if subscription is None:
            return
        if stale:
            self._observation_owner.mark_batch_stale(subscription)
        else:
            self._observation_owner.cancel_batch(subscription)

    def _release_stack(self) -> None:
        if self._controller is not None:
            self._controller.close()
        if (
            self._coordinator is not None
            and self._coordinator.state.playback_status is not PlaybackStatus.CLOSED
        ):
            self._coordinator.close()
        self._controller = None
        self._coordinator = None
        self._video_decoder = None
        self._audio_decoder = None

    def _configure_program(self, program: object) -> None:
        edit_rate, duration, _has_audio = AVPreviewCoordinator.describe_program(program)
        self._panel.configure_timeline(
            edit_rate=edit_rate,
            duration=duration,
        )

    def _start_stack(self, program: object) -> None:
        video_decoder = PyAVVideoDecoderAdapter(self._owner)
        audio_decoder = None
        audio_device = None
        startup_audio_error: PlaybackPortFailure | None = None
        if AVPreviewCoordinator.describe_program(program)[2]:
            audio_decoder = PyAVAudioDecoderAdapter(self._owner)
            try:
                audio_device = QtAudioDeviceAdapter(self._owner)
            except PlaybackPortFailure as error:
                startup_audio_error = error
        coordinator = AVPreviewCoordinator(
            program=program,
            clock=MonotonicPlaybackClock(),
            audio_device=audio_device,
            audio_decoder=audio_decoder,
            video_decoder=video_decoder,
        )
        controller = QtAVPreviewController(
            coordinator=coordinator,
            panel=self._panel,
            audio_decoder=audio_decoder,
            video_decoder=video_decoder,
            audio_device=audio_device,
            parent=self._owner,
        )
        controller._disconnect_panel_transport()
        try:
            self._panel.seek_requested.disconnect(controller.seek)
        except (RuntimeError, TypeError):
            pass
        self._coordinator = coordinator
        self._controller = controller
        self._blocked_state = None
        self._video_decoder = video_decoder
        self._audio_decoder = audio_decoder
        self._configure_program(program)
        if startup_audio_error is not None:
            controller.accept_error(
                PlaybackError(
                    generation=coordinator.state.generation,
                    device_epoch=coordinator.state.device_epoch,
                    kind=startup_audio_error.kind,
                    code=startup_audio_error.code,
                    message=startup_audio_error.message,
                )
            )
        self._observation_callback(self.observe_preview())

    def _toggle_requested(self) -> None:
        if not self._closed:
            self._transport_callback(CommandId.PLAYBACK_TOGGLE)

    def _retry_requested(self) -> None:
        if not self._closed:
            self._transport_callback(CommandId.PLAYBACK_RETRY)

    def _seek_requested(self, at: Time) -> None:
        if not self._closed:
            self._seek_callback(at)

    @property
    def _state(self) -> AVPreviewState:
        if self._coordinator is not None:
            return self._coordinator.state
        if self._blocked_state is None:
            raise RuntimeError("Preview runtime has no state")
        return self._blocked_state


__all__: list[str] = []


def _preflight_error(result: object) -> tuple[str, str]:
    issues = getattr(result, "issues", ())
    if issues:
        code = getattr(issues[0], "code", None)
        value = getattr(code, "value", None)
        return (str(value or "preview_preflight_blocked"), str(issues[0]))
    status = getattr(result, "status", None)
    value = getattr(status, "value", None)
    return (str(value or "preview_preflight_blocked"), "Preview preflight blocked")


def _blocked_preview_state(error: tuple[str, str]) -> AVPreviewState:
    code, message = error
    return AVPreviewState(
        generation=0,
        device_epoch=0,
        position=Time.zero(),
        video_time=Time.zero(),
        requested_playing=False,
        playback_status=PlaybackStatus.ERROR,
        visual_status=VisualStatus.ERROR,
        clock_kind=PlaybackClockKind.MONOTONIC,
        buffered_until=None,
        submitted_until=None,
        segment=None,
        video_request=None,
        audio_request=None,
        frame=None,
        error=PlaybackError(
            generation=0,
            device_epoch=0,
            kind=PlaybackErrorKind.MEDIA,
            code=code,
            message=message,
        ),
        device_state=AudioDeviceRunState.ERROR,
        pending_audio_work=False,
        all_output_submitted=False,
    )


def _closed_preview_state(state: AVPreviewState) -> AVPreviewState:
    return replace(
        state,
        requested_playing=False,
        playback_status=PlaybackStatus.CLOSED,
        pending_audio_work=False,
    )
