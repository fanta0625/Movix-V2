"""Qt card-audition runtime for the Media Panel (MA-UC-002).

Owner: ``movix.ui.qt`` adapter boundary. It drives the platform-independent
``movix.app.media_audition.MediaAuditionOwner`` with the shared
``movix.media`` decode/resample entry and the existing single
``QtAudioDeviceAdapter`` family. It owns no Project state, no second arbiter and
no second decode policy.

A session-only device is opened only while auditioning and is torn down on stop,
tab close or failure; Program/Source start pauses the audition through the one
``PlaybackExclusionArbiter``, and starting an audition pauses both monitors.
Late decode/device results from a superseded target are dropped by the owner's
generation/identity check.

Long material is decoded in bounded chunks (an implementation detail, not a
product duration limit). Playback position and completion come from the audio
device's processed duration and drain state, never from a wall clock alone.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QObject, QTimer, Signal

from movix.app import MediaAuditionOwner, MediaAuditionState, MediaAuditionTarget
from movix.app.playback import AudioDeviceRunState, PCMBlock
from movix.app.playback_exclusion import PlaybackNotificationPort
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    EntityId,
    Time,
    TimeRange,
)
from movix.media import PyAVAudioDecodeRequest, decode_audio_with_pyav

from .audio_playback import QtAudioDeviceAdapter

__all__ = [
    "QtMediaAuditionDevicePort",
    "QtMediaAuditionProjection",
    "QtMediaAuditionRuntime",
]

_AUDITION_CHUNK = Time.seconds(10)
"""Internal decode chunk size. Not a product playback limit: the runtime keeps
decoding further chunks until the whole target has been played."""

_POSITION_INTERVAL_MS = 100
_STALL_TIMEOUT = Time.seconds(5)
_END_EPSILON = Time(1, 100)


class QtMediaAuditionDevicePort:
    """The device operations the audition runtime needs from one adapter.

    ``QtAudioDeviceAdapter`` is the production implementation; tests substitute
    a fake at this exact boundary so the success path is exercised without a
    physical audio device. The protocol is structural (no registration).
    """

    output_spec: object

    def reset(self, *, device_epoch: int, output_start_frame: int) -> None:
        ...

    def write(self, block: PCMBlock) -> None:
        ...

    def start(self, *, device_epoch: int) -> None:
        ...

    def stop(self, *, device_epoch: int) -> None:
        ...

    def observation(self, *, device_epoch: int) -> object:
        ...

    def close(self) -> None:
        ...


@dataclass(frozen=True, slots=True)
class QtMediaAuditionProjection:
    """Presentation state of the one audition."""

    state: str
    label: str
    position_fraction: float
    code: str = ""


class QtMediaAuditionRuntime(QObject):
    """One per tab: decode + device + acceptance for a card audition."""

    status_observed = Signal(object)

    def __init__(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        notifications: PlaybackNotificationPort | None = None,
        device_factory: Callable[[QObject], object] | None = None,
        decoder: Callable[[PyAVAudioDecodeRequest], object] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._tab_id = tab_id
        self._session_id = session_id
        self._owner = MediaAuditionOwner(notifications=notifications)
        self._device_factory = device_factory or (
            lambda owner: QtAudioDeviceAdapter(owner)
        )
        self._decoder = decoder or decode_audio_with_pyav
        self._device: object | None = None
        self._device_signal: object | None = None
        self._device_callback: object | None = None
        self._epoch = 0
        self._target: MediaAuditionTarget | None = None
        self._binding: ContainerStreamBinding | None = None
        self._path: Path | None = None
        self._source_sample_rate = 0
        self._total_duration = Time.zero()
        self._start_position = Time.zero()
        self._decode_position = Time.zero()
        self._decoded_end = Time.zero()
        self._expected_device_frame = 0
        self._last_position = Time.zero()
        self._last_progress_elapsed = QElapsedTimer()
        self._elapsed = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(_POSITION_INTERVAL_MS)
        self._timer.timeout.connect(self._tick)
        self._closed = False

    @property
    def owner(self) -> MediaAuditionOwner:
        return self._owner

    @property
    def is_closed(self) -> bool:
        return self._closed

    def toggle(
        self,
        *,
        asset_id: EntityId,
        stream: AudioStream,
        media_target: object,
        media_revision: int,
        duration: Time,
    ) -> QtMediaAuditionProjection:
        """Start the target, or stop it when it is already the active one."""

        if self._closed:
            return self.projection()
        status = self._owner.status
        target = status.target
        if (
            target is not None
            and status.state is MediaAuditionState.PLAYING
            and target.asset_id == asset_id
        ):
            return self.stop()
        return self._start(
            asset_id=asset_id,
            stream=stream,
            media_target=media_target,
            media_revision=media_revision,
            duration=duration,
            position=Time.zero(),
        )

    def seek(
        self,
        *,
        asset_id: EntityId,
        stream: AudioStream,
        media_target: object,
        media_revision: int,
        duration: Time,
        position: Time,
    ) -> QtMediaAuditionProjection:
        return self._start(
            asset_id=asset_id,
            stream=stream,
            media_target=media_target,
            media_revision=media_revision,
            duration=duration,
            position=position,
        )

    def stop(self) -> QtMediaAuditionProjection:
        """Stop and release the device; a late result cannot revive it."""

        if self._closed:
            return self.projection()
        self._teardown_device()
        self._timer.stop()
        self._owner.stop()
        self._clear_playback()
        projection = self.projection()
        self.status_observed.emit(projection)
        return projection

    def pause(self) -> None:
        """Pause on Program/Source playback without accepting later results."""

        if self._closed:
            return
        if self._owner.status.state is not MediaAuditionState.PLAYING:
            return
        self._teardown_device()
        self._timer.stop()
        self._owner.pause()
        self._clear_playback()
        self.status_observed.emit(self.projection())

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._teardown_device()
        self._timer.stop()
        self._owner.close()
        self._clear_playback()
        self.status_observed.emit(self.projection())

    def projection(self) -> QtMediaAuditionProjection:
        status = self._owner.status
        target = status.target
        if target is None:
            return QtMediaAuditionProjection("idle", "", 0.0, status.code)
        fraction = (
            Fraction(status.position.to_fraction())
            / Fraction(target.duration.to_fraction())
            if target.duration > Time.zero()
            else Fraction(0)
        )
        return QtMediaAuditionProjection(
            status.state.value,
            target.asset_id,
            min(1.0, max(0.0, float(fraction))),
            status.code,
        )

    # -- internals ------------------------------------------------------

    def _start(
        self,
        *,
        asset_id: EntityId,
        stream: AudioStream,
        media_target: object,
        media_revision: int,
        duration: Time,
        position: Time,
    ) -> QtMediaAuditionProjection:
        if self._closed:
            return self.projection()
        binding = stream.binding
        if not isinstance(binding, ContainerStreamBinding):
            return self._fail(
                "media_binding_missing",
                "The selected audio stream has no container binding",
            )
        path = getattr(media_target, "normalized_absolute_path", None)
        if not isinstance(path, str) or not path:
            return self._fail(
                "media_audition_target_invalid",
                "The selected asset has no local path",
            )
        if not Path(path).is_file():
            return self._fail(
                "media_audition_source_unavailable",
                "The selected media file is not available",
            )
        if position < Time.zero():
            position = Time.zero()
        if position >= duration:
            # The position slider may be released at its far right; restart at
            # the last audible instant instead of rejecting the user intent.
            position = (
                duration - Time(1, 1000)
                if duration > Time(1, 1000)
                else Time.zero()
            )
        self._teardown_device()
        self._timer.stop()
        try:
            target = MediaAuditionTarget(
                self._tab_id,
                self._session_id,
                asset_id,
                stream.id,
                media_target,  # type: ignore[arg-type]
                media_revision,
                duration,
            )
        except Exception as error:
            return self._fail("media_audition_target_invalid", str(error))
        self._target = target
        self._binding = binding
        self._path = Path(path)
        self._source_sample_rate = stream.sample_rate
        self._total_duration = duration
        self._start_position = position
        self._decode_position = position
        self._decoded_end = position
        self._last_position = position
        self._expected_device_frame = 0
        status = self._owner.begin(target, position=position)
        try:
            started = self._decode_and_write(
                status.generation, first_chunk=True
            )
        except _AuditionFailure as error:
            return self._fail(error.code, error.message)
        except Exception as error:  # never let a Qt slot observer see this
            return self._fail("media_audition_failed", str(error))
        if not started:
            return self.projection()
        self._elapsed.restart()
        self._last_progress_elapsed.restart()
        self._timer.start()
        projection = self.projection()
        self.status_observed.emit(projection)
        return projection

    def _decode_and_write(self, generation: int, *, first_chunk: bool) -> bool:
        """Decode and queue one bounded chunk, preserving exact continuity."""

        if self._binding is None or self._path is None:
            raise _AuditionFailure(
                "media_audition_target_invalid",
                "Audition target facts are missing",
            )
        if not self._is_current(generation):
            return False
        remaining = self._total_duration - self._decode_position
        if remaining <= Time.zero():
            return True
        window = min(_AUDITION_CHUNK, remaining)
        request = PyAVAudioDecodeRequest(
            media_path=self._path,
            timeline_range=TimeRange(self._decode_position, window),
            source_range=TimeRange(self._decode_position, window),
            binding=self._binding,
            physical_first_presentation_time=Time.zero(),
            source_sample_rate=self._source_sample_rate,
            output_spec=self._device_output_spec(),
        )
        segment = self._decoder(request)
        if not self._is_current(generation):
            return False
        blocks = tuple(getattr(segment, "blocks", ()))
        if not blocks:
            raise _AuditionFailure(
                "media_audition_decode_empty",
                "The decoder returned no PCM for an audible window",
            )
        device = self._device
        if device is None:
            raise _AuditionFailure(
                "media_audition_device_failed",
                "Audio device is unavailable",
            )
        try:
            if first_chunk:
                self._epoch += 1
                first_frame = int(blocks[0].output_start_frame)
                device.reset(
                    device_epoch=self._epoch,
                    output_start_frame=first_frame,
                )
                self._expected_device_frame = first_frame
                self._connect_device_state(device, generation)
            for block in blocks:
                if not self._is_current(generation):
                    return False
                start_frame = int(block.output_start_frame)
                if start_frame != self._expected_device_frame:
                    raise _AuditionFailure(
                        "media_audition_continuity",
                        "Decoded PCM is not continuous with the queued audio",
                    )
                device.write(
                    PCMBlock(
                        generation=generation,
                        device_epoch=self._epoch,
                        output_start_frame=start_frame,
                        output_end_frame=int(block.output_end_frame),
                        payload=bytes(block.payload),
                    )
                )
                self._expected_device_frame = int(block.output_end_frame)
            if first_chunk:
                device.start(device_epoch=self._epoch)
        except _AuditionFailure:
            raise
        except Exception as error:
            code = getattr(error, "code", None)
            raise _AuditionFailure(
                code
                if isinstance(code, str) and code
                else "media_audition_device_failed",
                str(error),
            ) from error
        self._decode_position = self._decode_position + window
        self._decoded_end = self._decode_position
        return True

    def _tick(self) -> None:
        try:
            self._tick_impl()
        except _AuditionFailure as error:
            self._fail(error.code, error.message)
        except Exception as error:
            code = getattr(error, "code", None)
            self._fail(
                code
                if isinstance(code, str) and code
                else "media_audition_failed",
                str(error),
            )

    def _tick_impl(self) -> None:
        status = self._owner.status
        target = status.target
        if target is None or status.state is not MediaAuditionState.PLAYING:
            self._timer.stop()
            return
        if self._path is None or not self._path.is_file():
            raise _AuditionFailure(
                "media_audition_source_unavailable",
                "The selected media file is not available",
            )
        device = self._device
        if device is None:
            raise _AuditionFailure(
                "media_audition_device_failed",
                "Audio device is unavailable",
            )
        observation = device.observation(device_epoch=self._epoch)
        state = getattr(observation, "state", None)
        if state is AudioDeviceRunState.ERROR:
            raise _AuditionFailure(
                "media_audition_device_failed",
                "The audio device reported an error",
            )
        processed = getattr(observation, "processed_duration", Time.zero())
        if not isinstance(processed, Time) or processed < Time.zero():
            raise _AuditionFailure(
                "media_audition_clock_invalid",
                "The audio device reported an invalid clock",
            )
        position = self._start_position + processed
        if position > self._total_duration:
            position = self._total_duration
        self._owner.advance(position)
        if position != self._last_position:
            self._last_position = position
            self._last_progress_elapsed.restart()

        pending = int(getattr(device, "pending_bytes", 0))
        if self._decoded_end < self._total_duration and pending == 0:
            self._decode_and_write(status.generation, first_chunk=False)
            # The sink may have gone idle exactly at the chunk boundary; a
            # continue-start is idempotent in the production adapter and makes
            # the next queued chunk resume without a second device.
            try:
                device.start(device_epoch=self._epoch)
            except Exception as error:
                code = getattr(error, "code", None)
                raise _AuditionFailure(
                    code
                    if isinstance(code, str) and code
                    else "media_audition_device_failed",
                    str(error),
                ) from error
            pending = int(getattr(device, "pending_bytes", 0))

        drained = (
            self._decoded_end >= self._total_duration
            and pending == 0
            and state
            in (AudioDeviceRunState.IDLE, AudioDeviceRunState.STOPPED)
        )
        if drained and position >= self._total_duration - _END_EPSILON:
            self.stop()
            return
        if (
            self._last_progress_elapsed.isValid()
            and self._last_progress_elapsed.elapsed()
            > int(_STALL_TIMEOUT.to_fraction() * 1000)
        ):
            raise _AuditionFailure(
                "media_audition_stalled",
                "Audio playback made no progress",
            )
        self.status_observed.emit(self.projection())

    def _is_current(self, generation: int) -> bool:
        status = self._owner.status
        target = status.target
        return (
            not self._closed
            and status.state is MediaAuditionState.PLAYING
            and status.generation == generation
            and target is not None
        )

    def _ensure_device(self) -> object:
        if self._device is None:
            self._device = self._device_factory(self)
        return self._device

    def _device_output_spec(self) -> object:
        device = self._ensure_device()
        return device.output_spec

    def _connect_device_state(self, device: object, generation: int) -> None:
        """Bind one device signal to its exact device, epoch and generation.

        Qt may deliver a signal that was already queued before a seek/restart or
        teardown. The callback therefore validates the original device identity
        and the still-current playback acceptance before it may fail anything.
        ``disconnect`` is only cleanup: an already queued event can still run.
        """

        self._device_signal = None
        self._device_callback = None
        signal = getattr(device, "state_changed", None)
        if signal is None:
            return
        callback = partial(
            self._on_device_state,
            device,
            self._epoch,
            generation,
        )
        try:
            signal.connect(callback)
            self._device_signal = signal
            self._device_callback = callback
        except Exception:
            self._device_signal = None
            self._device_callback = None

    def _on_device_state(
        self,
        device: object,
        epoch: int,
        generation: int,
        state: object,
    ) -> None:
        """Accept one device event only for the exact live device session."""

        try:
            if self._closed:
                return
            status = self._owner.status
            if (
                self._device is not device
                or self._epoch != epoch
                or status.generation != generation
                or status.state is not MediaAuditionState.PLAYING
            ):
                return
            if state is AudioDeviceRunState.ERROR:
                self._fail(
                    "media_audition_device_failed",
                    "The audio device reported an error",
                )
        except Exception:
            # A stale or malformed queued event must never turn into a failure
            # of the current session, and a slot must not raise into Qt.
            return

    def _disconnect_device_state(self) -> None:
        signal = self._device_signal
        callback = self._device_callback
        self._device_signal = None
        self._device_callback = None
        if signal is None or callback is None:
            return
        try:
            signal.disconnect(callback)
        except (RuntimeError, TypeError):
            pass

    def _teardown_device(self) -> None:
        self._disconnect_device_state()
        device = self._device
        self._device = None
        if device is None:
            return
        try:
            device.stop(device_epoch=self._epoch)
        except Exception:
            pass
        try:
            device.close()
        except Exception:
            pass
        delete = getattr(device, "deleteLater", None)
        if callable(delete):
            try:
                delete()
            except Exception:
                pass

    def _clear_playback(self) -> None:
        self._target = None
        self._binding = None
        self._path = None
        self._source_sample_rate = 0
        self._total_duration = Time.zero()
        self._start_position = Time.zero()
        self._decode_position = Time.zero()
        self._decoded_end = Time.zero()
        self._expected_device_frame = 0
        self._last_position = Time.zero()
        self._last_progress_elapsed.invalidate()
        self._elapsed.invalidate()

    def _fail(self, code: str, message: str) -> QtMediaAuditionProjection:
        """Convert any failure to a typed result; never raise out of a slot."""

        if self._closed:
            return self.projection()
        try:
            self._teardown_device()
        except Exception:
            pass
        self._timer.stop()
        try:
            self._owner.fail(code, message)
        except Exception:
            pass
        self._clear_playback()
        projection = self.projection()
        try:
            self.status_observed.emit(projection)
        except Exception:
            pass
        return projection


class _AuditionFailure(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
