"""Contract tests for the native Program Preview audio work scheduler.

The Rust ``NativeAudioExecutor`` owns the Preview audio work queue, the
latest-wins authoritative selection, generation cancellation and result
acceptance.  It consumes the Program execution window's independently ordered
0..N contributions; the shared ``movix.media.decode_and_mix_audio`` DSP is
executed by the Qt bridge for the work item this executor selected.
"""

from __future__ import annotations

import importlib.util
import threading

import pytest


NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
pytestmark = [
    pytest.mark.skipif(
        not NATIVE_AVAILABLE,
        reason="native executor is not built; run tools/native/build_native.py",
    ),
]


def _module():
    from movix.media._native import load_native_module

    return load_native_module()


def _contribution(index: int, path: str) -> object:
    module = _module()
    return module.NativeAudioContribution(
        clip_id=f"clip-{index}",
        asset_id=f"asset-{index}",
        stream_id=f"stream-{index}",
        media_path=path,
        source_start_num=index,
        source_start_den=10,
        source_duration_num=1,
        source_duration_den=10,
        physical_first_presentation_time_num=0,
        physical_first_presentation_time_den=1,
        source_sample_rate=48_000,
        binding_kind="audio",
        container_stream_index=index,
        format_stream_id=index + 1,
    )


def _demand(*, generation: int, request_id: int, count: int) -> object:
    module = _module()
    return module.NativeAudioDemand(
        generation=generation,
        device_epoch=1,
        request_id=request_id,
        timeline_id="timeline",
        timeline_start_num=0,
        timeline_start_den=1,
        timeline_duration_num=1,
        timeline_duration_den=10,
        output_sample_rate=48_000,
        output_channel_count=2,
        output_sample_format="int16",
        block_target_num=1,
        block_target_den=50,
        contributions=[
            _contribution(index, f"/media/a{index}.wav")
            for index in range(count)
        ],
    )


def test_native_demand_preserves_ordered_0_to_n_contributions() -> None:
    demand = _demand(generation=1, request_id=1, count=3)

    assert demand.contribution_count == 3
    contributions = demand.contributions
    assert [c.clip_id for c in contributions] == [
        "clip-0",
        "clip-1",
        "clip-2",
    ]
    assert [c.container_stream_index for c in contributions] == [0, 1, 2]
    assert [c.format_stream_id for c in contributions] == [1, 2, 3]
    assert contributions[1].source_start_num == 1
    assert contributions[1].source_start_den == 10


def test_zero_contribution_demand_is_a_valid_canonical_silence_work() -> None:
    demand = _demand(generation=1, request_id=1, count=0)

    assert demand.contribution_count == 0


def test_executor_selects_only_the_latest_submission() -> None:
    module = _module()
    executor = module.NativeAudioExecutor()
    executor.submit(_demand(generation=1, request_id=1, count=1), 1)
    executor.submit(_demand(generation=1, request_id=2, count=2), 2)

    work = executor.acquire_work()
    assert work.serial == 2
    assert work.demand.request_id == 2
    assert work.demand.contribution_count == 2
    # A superseded serial is never accepted, even with an equal value.
    assert executor.finish(1) is False
    assert executor.finish(2) is True
    executor.close()


def test_executor_rejects_aba_stale_serial() -> None:
    module = _module()
    executor = module.NativeAudioExecutor()
    first = _demand(generation=1, request_id=1, count=1)
    executor.submit(first, 1)
    assert executor.acquire_work().serial == 1
    assert executor.finish(1) is True
    executor.submit(_demand(generation=1, request_id=2, count=1), 2)
    # Same value as the first request, but a new serial: the value match must
    # not revive the earlier serial.
    executor.submit(first, 3)

    assert executor.is_current(1) is False
    assert executor.is_current(2) is False
    assert executor.is_current(3) is True
    executor.close()


def test_executor_cancel_is_one_shot_and_allows_same_generation_retry() -> None:
    module = _module()
    executor = module.NativeAudioExecutor()
    executor.submit(_demand(generation=4, request_id=1, count=1), 1)
    executor.cancel(4)
    assert executor.is_current(1) is False

    # A pause/rebuffer cancels and re-submits the same generation: the fresh
    # submission must be valid rather than permanently cancelled.
    executor.submit(_demand(generation=4, request_id=2, count=1), 2)
    assert executor.is_current(2) is True
    assert executor.finish(2) is True
    executor.close()


def test_close_releases_a_blocked_acquire_work() -> None:
    module = _module()
    executor = module.NativeAudioExecutor()
    acquired: list[object] = []

    def worker() -> None:
        acquired.append(executor.acquire_work())

    thread = threading.Thread(target=worker)
    thread.start()
    executor.close()
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert acquired == [None]
    assert executor.closed is True


def test_native_decode_segment_int16_output_reuses_one_session() -> None:
    """The consumed native decode entry emits the requested integer target.

    ``decode_segment`` is the boundary the production
    ``decode_audio_with_pyav`` adapter calls.  It must produce INT16 bytes (not
    float32 bytes mislabelled as an integer target), stay deterministic, and
    reuse one open container across consecutive decodes until ``close``.
    """

    from pathlib import Path

    module = _module()
    fixture = (
        Path(__file__).parents[1]
        / "fixtures"
        / "media"
        / "av_multistream.mp4"
    )
    contribution = module.NativeAudioContribution(
        clip_id="clip",
        asset_id="asset",
        stream_id="stream",
        media_path=str(fixture),
        source_start_num=0,
        source_start_den=1,
        source_duration_num=1,
        source_duration_den=10,
        physical_first_presentation_time_num=0,
        physical_first_presentation_time_den=1,
        source_sample_rate=48_000,
        binding_kind="audio",
        container_stream_index=1,
        format_stream_id=2,
    )
    demand = module.NativeAudioDemand(
        generation=1,
        device_epoch=1,
        request_id=1,
        timeline_id="timeline",
        timeline_start_num=0,
        timeline_start_den=1,
        timeline_duration_num=1,
        timeline_duration_den=10,
        output_sample_rate=48_000,
        output_channel_count=2,
        output_sample_format="int16",
        block_target_num=1,
        block_target_den=50,
        contributions=[contribution],
    )
    mixer = module.NativeAudioMixer()
    segment = mixer.decode_segment(demand)
    payload = b"".join(block.payload for block in segment.blocks)

    assert segment.output_start_frame == 0
    assert segment.output_end_frame == 4_800
    # INT16 stereo is 2 bytes x 2 channels per frame, so a float32 payload
    # mislabelled as int16 (8 bytes per frame) would not match this width.
    assert len(payload) == 4_800 * 4

    repeated = mixer.decode_segment(demand)
    assert b"".join(block.payload for block in repeated.blocks) == payload
    # One physical container open serves both decodes: no redundant demuxer
    # parse, and therefore no repeated benign container-metadata notice.
    assert mixer.sessions_opened == 1
    assert mixer.retained_sessions == 1
    mixer.close()
    assert mixer.retained_sessions == 0


def _demand_script(media_path: str) -> str:
    """Inline script that opens one container through the audio mixer twice."""

    return f"""
import sys
from movix.media._native import load_native_module

module = load_native_module()
contribution = module.NativeAudioContribution(
    clip_id="clip",
    asset_id="asset",
    stream_id="stream",
    media_path={media_path!r},
    source_start_num=0,
    source_start_den=1,
    source_duration_num=1,
    source_duration_den=10,
    physical_first_presentation_time_num=0,
    physical_first_presentation_time_den=1,
    source_sample_rate=48_000,
    binding_kind="audio",
    container_stream_index=1,
    format_stream_id=2,
)
demand = module.NativeAudioDemand(
    generation=1,
    device_epoch=1,
    request_id=1,
    timeline_id="timeline",
    timeline_start_num=0,
    timeline_start_den=1,
    timeline_duration_num=1,
    timeline_duration_den=10,
    output_sample_rate=48_000,
    output_channel_count=2,
    output_sample_format="int16",
    block_target_num=1,
    block_target_den=50,
    contributions=[contribution],
)
mixer = module.NativeAudioMixer()
mixer.decode_segment(demand)
mixer.decode_segment(demand)
print("sessions_opened", mixer.sessions_opened)
mixer.close()
"""


def test_container_open_deduplicates_the_benign_udta_notice() -> None:
    """The shared FFmpeg boundary bounds the benign mov metadata warning.

    The mov demuxer emits ``UDTA parsing failed retrying raw`` once per
    metadata string while opening this fixture.  More than one Preview consumer
    legitimately opens the same physical source, so without the bounded
    boundary the identical warning would be repeated in the terminal for every
    open.  A fresh process must still emit the first occurrence, bound the rest
    through a counter, and keep the container open count at one.
    """

    import subprocess  # noqa: PLC0415
    import sys  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    fixture = (
        Path(__file__).parents[1]
        / "fixtures"
        / "media"
        / "av_multistream.mp4"
    )
    if not fixture.exists():  # pragma: no cover - committed fixture guard
        pytest.skip("av_multistream.mp4 fixture is missing")
    result = subprocess.run(
        [sys.executable, "-c", _demand_script(str(fixture))],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "sessions_opened 1" in result.stdout
    notices = [
        line
        for line in result.stderr.splitlines()
        if "UDTA parsing failed retrying raw" in line
    ]
    # First occurrence plus a bounded aggregate; never four raw copies.
    assert 1 <= len(notices) <= 3
    raw = [line for line in notices if line.startswith("[mov")]
    assert len(raw) == 1


def test_missing_media_still_raises_a_structured_error() -> None:
    """Suppressing one benign notice must not swallow real open failures."""

    module = _module()
    contribution = module.NativeAudioContribution(
        clip_id="clip",
        asset_id="asset",
        stream_id="stream",
        media_path="E:/movix-definitely-missing/media.mp4",
        source_start_num=0,
        source_start_den=1,
        source_duration_num=1,
        source_duration_den=10,
        physical_first_presentation_time_num=0,
        physical_first_presentation_time_den=1,
        source_sample_rate=48_000,
        binding_kind="audio",
        container_stream_index=0,
        format_stream_id=1,
    )
    demand = module.NativeAudioDemand(
        generation=1,
        device_epoch=1,
        request_id=1,
        timeline_id="timeline",
        timeline_start_num=0,
        timeline_start_den=1,
        timeline_duration_num=1,
        timeline_duration_den=10,
        output_sample_rate=48_000,
        output_channel_count=2,
        output_sample_format="int16",
        block_target_num=1,
        block_target_den=50,
        contributions=[contribution],
    )
    mixer = module.NativeAudioMixer()
    with pytest.raises(module.NativeMediaError):
        mixer.decode_segment(demand)
