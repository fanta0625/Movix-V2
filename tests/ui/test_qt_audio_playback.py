from __future__ import annotations

from tests.core.support import local_media_target

from dataclasses import replace
import importlib.util
from pathlib import Path
import threading

import pytest

from movix.app import (
    AudioDecodeContribution,
    AudioDecodeRequest,
    AudioDeviceRunState,
    PCMBlock,
    PlaybackErrorKind,
    PlaybackPortFailure,
)
from movix.core import (
    ContainerStreamBinding,
    MediaPathFlavor,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    create_project_semantic_snapshot,
)
from movix.core._project_codec import project_from_bytes
from movix.media import AudioOutputSpec, AudioSampleFormat


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
pytestmark = [
    pytest.mark.skipif(not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"),
    pytest.mark.skipif(not PYAV_AVAILABLE, reason="PyAV is not installed"),
]
_requires_native = pytest.mark.skipif(
    not NATIVE_AVAILABLE,
    reason=(
        "native audio executor is not built; "
        "run tools/native/build_native.py"
    ),
)
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def test_format_selection_checks_exact_48k_candidate() -> None:
    _ensure_app()
    from PySide6.QtMultimedia import QAudioFormat
    from movix.ui.qt import select_qt_audio_output_format

    preferred = _qt_format(44_100, 1, QAudioFormat.SampleFormat.Float)
    device = _FormatDevice(
        preferred,
        supported={(48_000, 2, QAudioFormat.SampleFormat.Int16)},
    )

    selection = select_qt_audio_output_format(device)

    assert selection.output_spec == AudioOutputSpec(
        48_000,
        2,
        AudioSampleFormat.INT16,
    )
    assert device.checked == [(48_000, 2, QAudioFormat.SampleFormat.Int16)]
    assert selection.attempts[0].supported


def test_format_fallback_checks_only_restricted_preferred_combination() -> None:
    _ensure_app()
    from PySide6.QtMultimedia import QAudioFormat
    from movix.ui.qt import select_qt_audio_output_format

    preferred = _qt_format(44_100, 1, QAudioFormat.SampleFormat.Float)
    device = _FormatDevice(
        preferred,
        supported={(44_100, 1, QAudioFormat.SampleFormat.Float)},
    )

    selection = select_qt_audio_output_format(device)

    assert selection.output_spec == AudioOutputSpec(
        44_100,
        1,
        AudioSampleFormat.FLOAT32,
    )
    assert device.checked == [
        (48_000, 2, QAudioFormat.SampleFormat.Int16),
        (44_100, 1, QAudioFormat.SampleFormat.Float),
    ]
    assert [attempt.supported for attempt in selection.attempts] == [False, True]


def test_invalid_preferred_format_is_not_guessed_from_device_ranges() -> None:
    _ensure_app()
    from PySide6.QtMultimedia import QAudioFormat
    from movix.ui.qt import select_qt_audio_output_format

    preferred = _qt_format(48_000, 6, QAudioFormat.SampleFormat.Float)
    device = _FormatDevice(preferred, supported=set())

    with pytest.raises(PlaybackPortFailure) as raised:
        select_qt_audio_output_format(device)

    assert raised.value.code == "audio_output_format_unsupported"
    assert device.checked == [(48_000, 2, QAudioFormat.SampleFormat.Int16)]


def test_device_adapter_preserves_indexes_and_exposes_duration_observation() -> None:
    _ensure_app()
    from PySide6.QtMultimedia import QAudioFormat
    from movix.ui.qt import QtAudioDeviceAdapter

    device = _FormatDevice(
        _qt_format(48_000, 2, QAudioFormat.SampleFormat.Int16),
        supported={(48_000, 2, QAudioFormat.SampleFormat.Int16)},
    )
    sinks: list[_FakeSink] = []

    def sink_factory(device, audio_format, parent):
        sink = _FakeSink(device, audio_format, parent)
        sinks.append(sink)
        return sink

    adapter = QtAudioDeviceAdapter(device=device, sink_factory=sink_factory)
    adapter.reset(device_epoch=7, output_start_frame=101)
    adapter.write(_pcm(epoch=7, start=101, end=201))
    adapter.start(device_epoch=7)
    sinks[0].processed_microseconds = 1_234

    observation = adapter.observation(device_epoch=7)

    assert observation.processed_duration == Time(1_234, 1_000_000)
    assert observation.state is AudioDeviceRunState.ACTIVE
    assert adapter.pending_bytes == 0
    assert adapter.requested_buffer_bytes == 19_200
    assert adapter.actual_buffer_bytes == 19_328
    assert sinks[0].buffer.data() == bytes(100 * 4)
    adapter.close()


def test_device_adapter_rejects_stale_or_discontinuous_pcm_and_reset_discards() -> None:
    _ensure_app()
    from PySide6.QtMultimedia import QAudioFormat
    from movix.ui.qt import QtAudioDeviceAdapter

    device = _FormatDevice(
        _qt_format(48_000, 2, QAudioFormat.SampleFormat.Int16),
        supported={(48_000, 2, QAudioFormat.SampleFormat.Int16)},
    )
    adapter = QtAudioDeviceAdapter(
        device=device,
        sink_factory=lambda device, audio_format, parent: _FakeSink(
            device,
            audio_format,
            parent,
        ),
    )
    adapter.reset(device_epoch=1, output_start_frame=0)
    adapter.write(_pcm(epoch=1, start=0, end=100))

    with pytest.raises(PlaybackPortFailure) as stale:
        adapter.write(_pcm(epoch=2, start=100, end=200))
    with pytest.raises(PlaybackPortFailure) as gap:
        adapter.write(_pcm(epoch=1, start=101, end=201))

    assert stale.value.code == "playback_device_epoch_mismatch"
    assert gap.value.code == "playback_buffer_discontinuity"
    assert adapter.pending_bytes == 400
    adapter.reset(device_epoch=2, output_start_frame=5_000)
    assert adapter.pending_bytes == 0
    with pytest.raises(PlaybackPortFailure):
        adapter.observation(device_epoch=1)
    adapter.close()


def test_real_qaudiosink_writable_device_records_actual_buffer() -> None:
    _ensure_app()
    from PySide6.QtMultimedia import QMediaDevices
    from movix.ui.qt import QtAudioDeviceAdapter

    if QMediaDevices.defaultAudioOutput().isNull():
        pytest.skip("No real default audio output device is available")
    adapter = QtAudioDeviceAdapter()
    frames = adapter.output_spec.sample_rate // 10
    adapter.reset(device_epoch=1, output_start_frame=0)
    adapter.write(
        PCMBlock(
            generation=1,
            device_epoch=1,
            output_start_frame=0,
            output_end_frame=frames,
            payload=bytes(frames * _bytes_per_frame(adapter.output_spec)),
        )
    )
    adapter.start(device_epoch=1)
    _process_events(180)

    observation = adapter.observation(device_epoch=1)

    assert observation.processed_duration >= Time.zero()
    assert observation.state in (
        AudioDeviceRunState.ACTIVE,
        AudioDeviceRunState.IDLE,
    )
    assert adapter.actual_buffer_bytes is not None
    assert adapter.actual_buffer_bytes > 0
    adapter.close()


@_requires_native
def test_pyav_audio_worker_emits_real_bounded_pcm_and_finished() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    finished = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    adapter.worker_finished.connect(finished.append)
    adapter.request(_decode_request())

    _wait_until(lambda: bool(buffered or errors))
    _wait_until(lambda: bool(finished))

    assert errors == []
    assert buffered[0].generation == 3
    assert buffered[0].device_epoch == 4
    assert buffered[0].request_id == 5
    assert buffered[0].blocks[0].output_start_frame == 0
    assert buffered[0].blocks[-1].output_end_frame == 4_800
    assert adapter.retained_tasks == 0
    adapter.close()


@_requires_native
def test_pyav_audio_worker_reports_device_write_failure() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    class RejectingDevice:
        def write(self, _block: PCMBlock) -> None:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "PCM does not continue the device queue",
            )

    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    finished = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    adapter.worker_finished.connect(finished.append)
    try:
        adapter.bind_device(RejectingDevice())
        adapter.request(_decode_request())
        _wait_until(lambda: bool(finished))
        assert len(errors) == 1
        assert errors[0].code == "playback_buffer_discontinuity"
        assert not buffered

        adapter.bind_device(None)
        adapter.request(_decode_request())
        _wait_until(lambda: bool(buffered))
        assert len(errors) == 1
    finally:
        adapter.close()


@_requires_native
def test_pyav_audio_worker_mixes_multiple_contributions_on_one_grid() -> None:
    _ensure_app()
    from movix.media import (
        PyAVAudioDecodeRequest,
        decode_audio_with_pyav,
        mix_pcm_payloads,
    )
    from movix.ui.qt import PyAVAudioDecoderAdapter

    base = _decode_request()
    tone_binding = ContainerStreamBinding(1, StreamKind.AUDIO, 2)
    tone_target = local_media_target(
        str(MEDIA_ROOT / "av_sync_preview.mp4")
    )
    first = replace(
        base.contributions[0],
        media_target=tone_target,
        binding=tone_binding,
        source_range=TimeRange(Time.zero(), Time(1, 10)),
    )
    second = replace(
        base.contributions[0],
        media_target=tone_target,
        binding=tone_binding,
        source_range=TimeRange(Time.seconds(1), Time(1, 10)),
    )
    request = replace(base, contributions=(first, second))

    def decode(contribution):
        return decode_audio_with_pyav(
            PyAVAudioDecodeRequest(
                media_path=MEDIA_ROOT / "av_sync_preview.mp4",
                timeline_range=request.timeline_range,
                source_range=contribution.source_range,
                binding=contribution.binding,
                physical_first_presentation_time=(
                    contribution.physical_first_presentation_time
                ),
                source_sample_rate=contribution.source_sample_rate,
                output_spec=AudioOutputSpec(
                    request.output_spec.sample_rate,
                    request.output_spec.channel_count,
                    AudioSampleFormat.FLOAT32,
                ),
                block_target=Time(1, 50),
            )
        )

    expected = mix_pcm_payloads(
        (
            b"".join(block.payload for block in decode(first).blocks),
            b"".join(block.payload for block in decode(second).blocks),
        ),
        frame_count=4_800,
        output_spec=request.output_spec,
    )

    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    adapter.request(request)

    _wait_until(lambda: bool(buffered or errors))

    assert errors == []
    assert len(buffered) == 1
    assert b"".join(block.payload for block in buffered[0].blocks) == expected
    adapter.close()


def _load_project(name: str):
    """Load a v0.5 fixture with its own document context (ADR-0008)."""

    import os

    path = MEDIA_ROOT / name
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    context = ProjectDocumentContext(
        flavor, str(path.resolve()).replace("\\", "/")
    )
    return project_from_bytes(path.read_bytes(), source_context=context)


@_requires_native
def test_preview_coordinator_feeds_real_mixed_pcm_for_multiple_contributions() -> None:
    _ensure_app()
    from movix.app import (
        AVPreviewCoordinator,
        FakeAudioDevice,
        FakePlaybackClock,
        FakeVideoDecoder,
    )
    from movix.program import (
        ProgramEvaluationSuccess,
        ProgramInputCorrelation,
        evaluate_full_program,
    )
    from movix.ui.qt import PyAVAudioDecoderAdapter

    project = _load_project("multi_audio_project.movix.json")
    program = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "preview-mix",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)

    device = FakeAudioDevice()
    adapter = PyAVAudioDecoderAdapter()
    requests = []
    original_request = adapter.request

    def capturing(request) -> None:
        requests.append(request)
        original_request(request)

    adapter.request = capturing  # type: ignore[method-assign]
    coordinator = AVPreviewCoordinator(
        program=program,
        clock=FakePlaybackClock(),
        audio_device=device,
        audio_decoder=adapter,
        video_decoder=FakeVideoDecoder(),
    )
    adapter.pcm_buffered.connect(coordinator.accept_pcm_buffered)

    coordinator.seek(Time.seconds(2))
    coordinator.play()
    _wait_until(
        lambda: bool(device.accepted_blocks)
        or coordinator.state.error is not None
    )

    assert coordinator.state.error is None
    assert requests
    assert len(requests[0].contributions) == 2
    assert device.accepted_blocks
    payload = b"".join(block.payload for block in device.accepted_blocks)
    assert set(payload) != {0}
    adapter.close()
    adapter.close()


@_requires_native
def test_pyav_audio_worker_rapid_replace_never_emits_stale_pcm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ensure_app()
    import movix.ui.qt.audio_playback as playback
    from movix.ui.qt import PyAVAudioDecoderAdapter

    original = playback.decode_and_mix_audio
    started = threading.Event()
    release = threading.Event()

    def blocking_decode(request, *, cancelled, mixer=None):
        started.set()
        assert release.wait(5)
        return original(request, cancelled=cancelled, mixer=mixer)

    monkeypatch.setattr(playback, "decode_and_mix_audio", blocking_decode)
    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    first = _decode_request()
    second = replace(first, generation=first.generation + 1, request_id=6)
    adapter.request(first)
    assert started.wait(2)
    adapter.request(second)
    release.set()

    _wait_until(lambda: bool(buffered or errors))

    assert errors == []
    assert len(buffered) == 1
    assert buffered[0].generation == second.generation
    assert buffered[0].request_id == second.request_id
    adapter.close()
    assert adapter.retained_tasks == 0


@_requires_native
def test_pyav_audio_worker_cancel_drops_in_flight_pcm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ensure_app()
    import movix.ui.qt.audio_playback as playback
    from movix.ui.qt import PyAVAudioDecoderAdapter

    original = playback.decode_and_mix_audio
    started = threading.Event()
    release = threading.Event()

    def blocking_decode(request, *, cancelled, mixer=None):
        started.set()
        assert release.wait(5)
        return original(request, cancelled=cancelled, mixer=mixer)

    monkeypatch.setattr(playback, "decode_and_mix_audio", blocking_decode)
    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    finished = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    adapter.worker_finished.connect(finished.append)
    request = _decode_request()
    adapter.request(request)
    assert started.wait(2)
    adapter.cancel(generation=request.generation)
    release.set()

    _wait_until(lambda: adapter.retained_tasks == 0)
    _process_events(50)

    assert buffered == []
    assert errors == []
    assert finished == []
    adapter.close()
    assert adapter.retained_tasks == 0


@_requires_native
def test_pyav_audio_worker_allows_same_generation_resubmission_after_cancel() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    first = _decode_request()
    adapter.request(first)
    # Pause/rebuffer cancels the current generation and then re-submits it.
    adapter.cancel(generation=first.generation)
    second = replace(first, request_id=first.request_id + 1)
    adapter.request(second)

    _wait_until(lambda: bool(buffered or errors))

    assert errors == []
    assert len(buffered) == 1
    assert buffered[0].request_id == second.request_id
    adapter.close()


@_requires_native
def test_pyav_audio_worker_maps_offline_error_and_close_is_idempotent() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    adapter = PyAVAudioDecoderAdapter()
    errors = []
    adapter.error_ready.connect(errors.append)
    request = _decode_request()
    adapter.request(
        replace(
            request,
            contributions=tuple(
                replace(
                    contribution,
                    media_target=local_media_target(
                        str(MEDIA_ROOT / "offline-audio.mp4")
                    ),
                )
                for contribution in request.contributions
            ),
        )
    )

    _wait_until(lambda: bool(errors))

    assert errors[0].kind is PlaybackErrorKind.MEDIA
    assert errors[0].code == "media_file_missing"
    adapter.close()
    adapter.close()
    assert adapter.retained_tasks == 0


class _DeliveryBarrier:
    """Observe a worker emit before the Qt event loop consumes it.

    The connection is direct, so the slot runs on the emitting worker
    thread.  Waiting on ``event`` proves the worker already reached the
    native ``finish`` acceptance for that serial; the queued UI delivery is
    still pending because the event loop has not run.
    """

    def __init__(self, signal) -> None:
        from PySide6.QtCore import Qt

        self.event = threading.Event()
        self._signal = signal
        self._slot = lambda *_: self.event.set()
        signal.connect(self._slot, Qt.ConnectionType.DirectConnection)

    def wait(self, timeout: float = 5.0) -> bool:
        return self.event.wait(timeout)

    def disconnect(self) -> None:
        try:
            self._signal.disconnect(self._slot)
        except (RuntimeError, TypeError):
            pass


@_requires_native
def test_queued_pcm_after_accept_is_dropped_when_cancelled() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    adapter = PyAVAudioDecoderAdapter()
    barrier = _DeliveryBarrier(adapter._signals.pcm_buffered)
    buffered = []
    finished = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.worker_finished.connect(finished.append)
    request = _decode_request()
    try:
        adapter.request(request)
        assert barrier.wait(), "worker never queued PCM"
        # The executor already accepted the result; cancel must still win
        # because the UI has not consumed the queued delivery yet.
        adapter.cancel(generation=request.generation)
        _process_events(50)
        assert buffered == []
        assert finished == []
    finally:
        barrier.disconnect()
        adapter.close()


@_requires_native
def test_queued_error_after_accept_is_dropped_when_cancelled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ensure_app()
    import movix.ui.qt.audio_playback as playback
    from movix.ui.qt import PyAVAudioDecoderAdapter

    def fail(request, *, cancelled, mixer=None):
        raise RuntimeError("controlled worker failure")

    monkeypatch.setattr(playback, "decode_and_mix_audio", fail)
    adapter = PyAVAudioDecoderAdapter()
    barrier = _DeliveryBarrier(adapter._signals.error_ready)
    errors = []
    finished = []
    adapter.error_ready.connect(errors.append)
    adapter.worker_finished.connect(finished.append)
    request = _decode_request()
    try:
        adapter.request(request)
        assert barrier.wait(), "worker never queued an error"
        adapter.cancel(generation=request.generation)
        _process_events(50)
        assert errors == []
        assert finished == []
    finally:
        barrier.disconnect()
        adapter.close()


@_requires_native
def test_same_generation_request_replaces_queued_delivery() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    adapter = PyAVAudioDecoderAdapter()
    barrier = _DeliveryBarrier(adapter._signals.pcm_buffered)
    buffered = []
    errors = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    first = _decode_request()
    second = replace(first, request_id=first.request_id + 1)
    try:
        adapter.request(first)
        assert barrier.wait(), "worker never queued PCM"
        # Same generation and epoch, newer request: the queued older result
        # must not be forwarded even though it was already accepted.
        adapter.request(second)
        _wait_until(lambda: bool(buffered or errors))
        assert errors == []
        assert [result.request_id for result in buffered] == [second.request_id]
    finally:
        barrier.disconnect()
        adapter.close()


@_requires_native
def test_aba_same_value_delivery_is_stale_at_boundary() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    adapter = PyAVAudioDecoderAdapter()
    barrier = _DeliveryBarrier(adapter._signals.pcm_buffered)
    buffered = []
    errors = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    first = _decode_request()
    second = replace(
        first,
        generation=first.generation + 1,
        request_id=first.request_id + 1,
    )
    third = first  # identical value to first, but a new scheduling serial
    try:
        adapter.request(first)
        assert barrier.wait(), "worker never queued PCM"
        adapter.request(second)
        adapter.request(third)
        _wait_until(lambda: bool(buffered or errors))
        assert errors == []
        assert len(buffered) == 1
        assert buffered[0].generation == first.generation
        assert buffered[0].request_id == first.request_id
    finally:
        barrier.disconnect()
        adapter.close()


@_requires_native
def test_encode_failure_honors_cancel_replace_and_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ensure_app()
    import movix.ui.qt.audio_playback as playback
    from movix.ui.qt import PyAVAudioDecoderAdapter

    def fail(*args, **kwargs):
        raise RuntimeError("controlled encode failure")

    monkeypatch.setattr(playback, "_encode_native_audio_demand", fail)
    request = _decode_request()

    adapter = PyAVAudioDecoderAdapter()
    errors = []
    adapter.error_ready.connect(errors.append)
    try:
        adapter.request(request)
        adapter.cancel(generation=request.generation)
        _process_events(50)
        assert errors == []
    finally:
        adapter.close()

    adapter = PyAVAudioDecoderAdapter()
    errors = []
    adapter.error_ready.connect(errors.append)
    first = request
    second = replace(
        request,
        generation=request.generation + 1,
        request_id=request.request_id + 1,
    )
    try:
        adapter.request(first)
        adapter.request(second)
        _wait_until(lambda: bool(errors))
        assert [error.generation for error in errors] == [second.generation]
    finally:
        adapter.close()

    adapter = PyAVAudioDecoderAdapter()
    errors = []
    adapter.error_ready.connect(errors.append)
    try:
        adapter.request(request)
        adapter.close()
        _process_events(50)
        assert errors == []
    finally:
        adapter.close()


@_requires_native
def test_encode_failure_revokes_older_in_flight_acceptance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _ensure_app()
    import movix.ui.qt.audio_playback as playback
    from movix.ui.qt import PyAVAudioDecoderAdapter

    original = playback.decode_and_mix_audio
    started = threading.Event()
    release = threading.Event()

    def blocking_decode(request, *, cancelled, mixer=None):
        started.set()
        assert release.wait(5)
        return original(request, cancelled=cancelled, mixer=mixer)

    monkeypatch.setattr(playback, "decode_and_mix_audio", blocking_decode)
    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    first = _decode_request()
    second = replace(first, request_id=first.request_id + 1)
    try:
        adapter.request(first)
        assert started.wait(5)
        # A newer request that cannot even be encoded must still revoke the
        # older in-flight task's acceptance instead of leaving it current.
        def fail(*args, **kwargs):
            raise RuntimeError("controlled encode failure")

        monkeypatch.setattr(playback, "_encode_native_audio_demand", fail)
        adapter.request(second)
        release.set()
        _wait_until(lambda: bool(errors))
        assert buffered == []
        assert [error.generation for error in errors] == [second.generation]
    finally:
        adapter.close()


@_requires_native
def test_valid_delivery_and_same_generation_resubmit_recovers() -> None:
    _ensure_app()
    from movix.ui.qt import PyAVAudioDecoderAdapter

    adapter = PyAVAudioDecoderAdapter()
    buffered = []
    errors = []
    finished = []
    adapter.pcm_buffered.connect(buffered.append)
    adapter.error_ready.connect(errors.append)
    adapter.worker_finished.connect(finished.append)
    first = _decode_request()
    second = replace(first, request_id=first.request_id + 1)
    try:
        adapter.request(first)
        _wait_until(lambda: bool(buffered))
        assert [result.request_id for result in buffered] == [first.request_id]
        assert errors == []
        assert finished

        # Cancel and re-submit the same generation/epoch: the fresh serial
        # must be accepted and recover normal delivery.
        buffered.clear()
        adapter.cancel(generation=first.generation)
        adapter.request(second)
        _wait_until(lambda: bool(buffered))
        assert [result.request_id for result in buffered] == [second.request_id]
        assert errors == []
    finally:
        adapter.close()


class _FormatDevice:
    def __init__(self, preferred, *, supported: set[tuple[object, ...]]) -> None:
        self._preferred = preferred
        self._supported = supported
        self.checked: list[tuple[object, ...]] = []

    def isNull(self) -> bool:
        return False

    def preferredFormat(self):
        return self._preferred

    def isFormatSupported(self, value) -> bool:
        key = (value.sampleRate(), value.channelCount(), value.sampleFormat())
        self.checked.append(key)
        return key in self._supported


def _qt_format(sample_rate: int, channels: int, sample_format):
    from PySide6.QtMultimedia import QAudioFormat

    value = QAudioFormat()
    value.setSampleRate(sample_rate)
    value.setChannelCount(channels)
    value.setSampleFormat(sample_format)
    return value


def _pcm(*, epoch: int, start: int, end: int) -> PCMBlock:
    return PCMBlock(
        generation=1,
        device_epoch=epoch,
        output_start_frame=start,
        output_end_frame=end,
        payload=bytes((end - start) * 4),
    )


def _decode_request() -> AudioDecodeRequest:
    return AudioDecodeRequest(
        generation=3,
        device_epoch=4,
        request_id=5,
        timeline_id="timeline",
        timeline_range=TimeRange(Time.zero(), Time(1, 10)),
        output_spec=AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16),
        contributions=(
            AudioDecodeContribution(
                clip_id="audio-clip",
                asset_id="asset",
                stream_id="audio-stream",
                media_target=local_media_target(
                    str(MEDIA_ROOT / "av_multistream.mp4")
                ),
                source_range=TimeRange(Time.zero(), Time(1, 10)),
                physical_first_presentation_time=Time.zero(),
                source_sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )


def _bytes_per_frame(spec: AudioOutputSpec) -> int:
    sample_bytes = {
        AudioSampleFormat.UINT8: 1,
        AudioSampleFormat.INT16: 2,
        AudioSampleFormat.INT32: 4,
        AudioSampleFormat.FLOAT32: 4,
    }[spec.sample_format]
    return spec.channel_count * sample_bytes


def _ensure_app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _wait_until(predicate, *, timeout_ms: int = 5_000) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    poll_timer = QTimer()
    poll_timer.setInterval(5)
    poll_timer.timeout.connect(lambda: loop.quit() if predicate() else None)
    timeout_timer = QTimer()
    timeout_timer.setSingleShot(True)
    timeout_timer.timeout.connect(loop.quit)
    poll_timer.start()
    timeout_timer.start(timeout_ms)
    loop.exec()
    poll_timer.stop()
    timeout_timer.stop()
    assert predicate(), f"condition not met within {timeout_ms} ms"


def _process_events(duration_ms: int) -> None:
    from PySide6.QtCore import QEventLoop, QTimer

    loop = QEventLoop()
    QTimer.singleShot(duration_ms, loop.quit)
    loop.exec()


if PYSIDE6_AVAILABLE:
    from PySide6.QtCore import QBuffer, QIODevice, QObject, Signal
    from PySide6.QtMultimedia import QAudio

    class _FakeSink(QObject):
        stateChanged = Signal(object)

        def __init__(self, _device, _audio_format, parent) -> None:
            super().__init__(parent)
            self._requested_buffer = 0
            self._actual_buffer = 0
            self._state = QAudio.State.StoppedState
            self._error = QAudio.Error.NoError
            self.processed_microseconds = 0
            self.buffer = QBuffer(self)

        def setBufferSize(self, value: int) -> None:
            self._requested_buffer = value

        def bufferSize(self) -> int:
            return self._actual_buffer

        def bytesFree(self) -> int:
            return max(0, self._actual_buffer - self.buffer.size())

        def start(self):
            self._actual_buffer = self._requested_buffer + 128
            self.buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            self._state = QAudio.State.ActiveState
            self.stateChanged.emit(self._state)
            return self.buffer

        def processedUSecs(self) -> int:
            return self.processed_microseconds

        def state(self):
            return self._state

        def error(self):
            return self._error

        def suspend(self) -> None:
            self._state = QAudio.State.SuspendedState
            self.stateChanged.emit(self._state)

        def resume(self) -> None:
            self._state = QAudio.State.ActiveState
            self.stateChanged.emit(self._state)

        def stop(self) -> None:
            self._state = QAudio.State.StoppedState
            self.stateChanged.emit(self._state)

        def reset(self) -> None:
            self.buffer.close()
            self.buffer.setData(b"")
            self._state = QAudio.State.StoppedState
            self.stateChanged.emit(self._state)
