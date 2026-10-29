"""Qt audition runtime: success, typed failures, continuation and completion."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from threading import Thread

import pytest

from movix.app.playback import AudioDeviceRunState
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    StreamKind,
    Time,
)
from movix.ui.qt.media_audition import QtMediaAuditionRuntime
from tests.ui.support.media_audition_fakes import (
    RATE,
    FakeAuditionDecoder as _FakeDecoder,
    FakeAuditionDevice as _FakeDevice,
)


def _stream(duration: Time) -> AudioStream:
    return AudioStream(
        "stream-audio",
        duration,
        RATE,
        binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
    )


def _runtime(
    device: _FakeDevice,
    decoder: _FakeDecoder,
) -> QtMediaAuditionRuntime:
    return QtMediaAuditionRuntime(
        tab_id="tab-1",
        session_id="session-1",
        device_factory=lambda _parent: device,
        decoder=decoder,
    )


def _start(
    runtime: QtMediaAuditionRuntime,
    *,
    duration: Time = Time.seconds(3),
    position: Time = Time.zero(),
    media_target: object | None = None,
) -> object:
    from tests.core.support import local_media_target

    return runtime.seek(
        asset_id="asset-1",
        stream=_stream(duration),
        media_target=media_target
        or local_media_target(str(Path(__file__).resolve())),
        media_revision=1,
        duration=duration,
        position=position,
    )


def test_projection_uses_exact_fraction_without_time_division(
    qt_application: object,
) -> None:
    del qt_application
    device = _FakeDevice()
    runtime = _runtime(device, _FakeDecoder())
    try:
        projection = _start(
            runtime, duration=Time.seconds(4), position=Time.seconds(2)
        )
        assert projection.state == "playing"  # type: ignore[attr-defined]
        assert projection.position_fraction == 0.5  # type: ignore[attr-defined]
    finally:
        runtime.close()


def test_success_start_progress_seek_and_stop(qt_application: object) -> None:
    del qt_application
    device = _FakeDevice()
    decoder = _FakeDecoder()
    runtime = _runtime(device, decoder)
    try:
        projection = _start(runtime)
        assert projection.state == "playing"  # type: ignore[attr-defined]
        assert device.reset_calls == [(1, 0)]
        assert device.start_calls == [1]
        assert len(device.write_calls) == 1

        device.advance(1)
        device.state = AudioDeviceRunState.ACTIVE
        runtime._tick()
        assert runtime.owner.status.position == Time.seconds(1)
        assert runtime.projection().position_fraction == pytest.approx(1 / 3)

        projection = _start(runtime, position=Time.seconds(2))
        assert projection.position_fraction == pytest.approx(2 / 3)
        assert device.reset_calls[-1] == (
            2, int(Time.seconds(2).to_fraction() * RATE)
        )
        assert device.closed is True  # the first device instance was released

        runtime.stop()
        assert runtime.owner.status.state.value == "idle"
        assert runtime._timer.isActive() is False
    finally:
        runtime.close()


@pytest.mark.parametrize("stage", ["reset", "write", "start"])
def test_device_operation_failure_is_typed_and_releases(
    qt_application: object, stage: str
) -> None:
    del qt_application
    device = _FakeDevice(fail_stage=stage)
    runtime = _runtime(device, _FakeDecoder())
    try:
        projection = _start(runtime)
        assert projection.state == "failed"  # type: ignore[attr-defined]
        assert projection.code == "media_audition_device_failed"  # type: ignore[attr-defined]
        assert runtime.owner.status.state.value == "failed"
        assert device.closed is True
        assert runtime._timer.isActive() is False
    finally:
        runtime.close()


def test_runtime_device_error_is_typed(qt_application: object) -> None:
    del qt_application
    device = _FakeDevice(fail_stage="observe")
    runtime = _runtime(device, _FakeDecoder())
    try:
        _start(runtime)
        runtime._tick()
        assert runtime.owner.status.state.value == "failed"
        assert runtime.owner.status.code == "audio_output_fatal"
        assert device.closed is True
        assert runtime._timer.isActive() is False
    finally:
        runtime.close()


def test_device_state_error_signal_is_typed(qt_application: object) -> None:
    del qt_application
    device = _FakeDevice()
    runtime = _runtime(device, _FakeDecoder())
    try:
        _start(runtime)
        device.state_changed.emit(AudioDeviceRunState.ERROR)
        assert runtime.owner.status.state.value == "failed"
        assert runtime.owner.status.code == "media_audition_device_failed"
        assert device.closed is True
    finally:
        runtime.close()


def test_long_target_continues_past_each_decode_chunk(
    qt_application: object,
) -> None:
    del qt_application
    device = _FakeDevice()
    decoder = _FakeDecoder()
    duration = Time.seconds(35)
    runtime = _runtime(device, decoder)
    try:
        _start(runtime, duration=duration)
        assert decoder.calls == [(Time.zero(), Time.seconds(10))]
        for processed in (10, 20, 30):
            device.advance(processed)
            device.state = AudioDeviceRunState.IDLE
            runtime._tick()
        assert decoder.calls == [
            (Time.zero(), Time.seconds(10)),
            (Time.seconds(10), Time.seconds(10)),
            (Time.seconds(20), Time.seconds(10)),
            (Time.seconds(30), Time.seconds(5)),
        ]
        # All chunks are queued but the device has not drained the last one.
        device.advance(Fraction(69, 2))
        runtime._tick()
        assert runtime.owner.status.state.value == "playing"

        device.advance(35)
        runtime._tick()
        assert runtime.owner.status.state.value == "idle"
        assert device.closed is True
    finally:
        runtime.close()


def test_source_removal_during_playback_is_typed(
    qt_application: object, tmp_path: Path
) -> None:
    del qt_application
    from tests.core.support import local_media_target

    source = tmp_path / "audition.wav"
    source.write_bytes(b"RIFF")
    device = _FakeDevice()
    runtime = _runtime(device, _FakeDecoder())
    try:
        _start(runtime, media_target=local_media_target(str(source.resolve())))
        source.unlink()
        runtime._tick()
        assert runtime.owner.status.state.value == "failed"
        assert runtime.owner.status.code == "media_audition_source_unavailable"
        assert device.closed is True
    finally:
        runtime.close()


def _queue_error(device: _FakeDevice) -> None:
    """Emit the signal from another thread so Qt queues the delivery."""

    thread = Thread(
        target=lambda: device.state_changed.emit(AudioDeviceRunState.ERROR)
    )
    thread.start()
    thread.join()


def test_queued_error_from_previous_device_cannot_fail_the_new_session(
    qt_application: object,
) -> None:
    devices: list[_FakeDevice] = []

    def factory(_parent: object) -> _FakeDevice:
        device = _FakeDevice()
        devices.append(device)
        return device

    runtime = QtMediaAuditionRuntime(
        tab_id="tab-1",
        session_id="session-1",
        device_factory=factory,
        decoder=_FakeDecoder(),
    )
    try:
        _start(runtime)
        first = devices[0]
        _queue_error(first)
        projection = _start(runtime, position=Time.seconds(1))
        second = devices[1]
        assert projection.state == "playing"  # type: ignore[attr-defined]
        generation = runtime.owner.status.generation
        position = runtime.owner.status.position
        qt_application.processEvents()  # type: ignore[attr-defined]
        qt_application.processEvents()  # type: ignore[attr-defined]
        assert runtime.owner.status.state.value == "playing"
        assert runtime.owner.status.generation == generation
        assert runtime.owner.status.position == position
        assert second.closed is False
        assert runtime._device is second

        # A real error from the current device still fails and releases it.
        _queue_error(second)
        assert runtime.owner.status.state.value == "playing"
        qt_application.processEvents()  # type: ignore[attr-defined]
        qt_application.processEvents()  # type: ignore[attr-defined]
        assert runtime.owner.status.state.value == "failed"
        assert runtime.owner.status.code == "media_audition_device_failed"
        assert second.closed is True
    finally:
        runtime.close()


def test_queued_error_after_stop_or_close_does_not_publish_failure(
    qt_application: object,
) -> None:
    for action in ("stop", "close"):
        device = _FakeDevice()
        runtime = _runtime(device, _FakeDecoder())
        _start(runtime)
        _queue_error(device)
        getattr(runtime, action)()
        qt_application.processEvents()  # type: ignore[attr-defined]
        qt_application.processEvents()  # type: ignore[attr-defined]
        if action == "stop":
            assert runtime.owner.status.state.value == "idle"
            assert runtime.owner.status.code == ""
        else:
            assert runtime.owner.is_closed is True
            assert runtime.owner.status.state.value == "idle"
        assert device.closed is True


def test_completion_requires_device_drain_not_wall_clock(
    qt_application: object,
) -> None:
    del qt_application
    device = _FakeDevice()
    runtime = _runtime(device, _FakeDecoder())
    try:
        _start(runtime, duration=Time.seconds(2))
        # The wall clock is irrelevant: without device progress the runtime
        # keeps playing (and eventually reports a typed stall).
        runtime._tick()
        assert runtime.owner.status.state.value == "playing"
        device.advance(1)
        device.state = AudioDeviceRunState.ACTIVE
        runtime._tick()
        assert runtime.owner.status.state.value == "playing"
        device.advance(2)
        device.state = AudioDeviceRunState.IDLE
        runtime._tick()
        assert runtime.owner.status.state.value == "idle"
    finally:
        runtime.close()
