"""Domain regressions for the Preview PCM supply.

Owner: ``movix.app.audio_supply``.  The supply is the only place where the
decode worker and the device writer meet, so these tests pin its identity,
boundedness and staleness rules without a device or a GUI.
"""

from __future__ import annotations

import pytest

from movix.app import PCMBlock, PlaybackErrorKind, PlaybackPortFailure
from movix.app.audio_supply import PcmSupply, PcmSupplyLimits
from movix.media import AudioOutputSpec, AudioSampleFormat

SPEC = AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16)
FRAME_BYTES = 4
FRAMES_PER_BLOCK = 960  # 20 ms


def _supply(max_frames: int = 48_000) -> PcmSupply:
    supply = PcmSupply(
        output_spec=SPEC,
        limits=PcmSupplyLimits(max_frames * FRAME_BYTES),
    )
    supply.reset(device_epoch=3, output_start_frame=1_000)
    return supply


def _block(
    start: int,
    frames: int = FRAMES_PER_BLOCK,
    *,
    generation: int = 5,
    epoch: int = 3,
    marker: int = 0,
) -> PCMBlock:
    return PCMBlock(
        generation=generation,
        device_epoch=epoch,
        output_start_frame=start,
        output_end_frame=start + frames,
        payload=bytes([marker]) * (frames * FRAME_BYTES),
    )


def test_supply_is_contiguous_bounded_and_idempotent() -> None:
    supply = _supply(max_frames=2 * FRAMES_PER_BLOCK)
    supply.enqueue((_block(1_000),))
    assert supply.next_frame == 1_960
    assert supply.queued_bytes == FRAMES_PER_BLOCK * FRAME_BYTES

    # Re-submitting the same window (worker + UI accounting) is a no-op.
    supply.enqueue((_block(1_000),))
    assert supply.next_frame == 1_960
    assert supply.queued_bytes == FRAMES_PER_BLOCK * FRAME_BYTES

    supply.enqueue((_block(1_960),))
    assert supply.next_frame == 2_920

    with pytest.raises(PlaybackPortFailure) as overflow:
        supply.enqueue((_block(2_920),))
    assert overflow.value.code == "playback_buffer_capacity_exceeded"

    with pytest.raises(PlaybackPortFailure) as gap:
        supply.enqueue((_block(3_500),))
    assert gap.value.code == "playback_buffer_discontinuity"


def test_supply_rejects_stale_epoch_and_older_generation() -> None:
    supply = _supply()
    supply.enqueue((_block(1_000),))

    with pytest.raises(PlaybackPortFailure) as stale:
        supply.enqueue((_block(1_960, epoch=2),))
    assert stale.value.code == "playback_device_epoch_mismatch"
    assert stale.value.kind is PlaybackErrorKind.PLAYBACK

    with pytest.raises(PlaybackPortFailure) as old:
        supply.enqueue((_block(1_960, generation=4),))
    assert old.value.code == "playback_buffer_identity_mismatch"

    # Nothing of the rejected submissions reached the queue.
    assert supply.next_frame == 1_960


def test_supply_reset_and_close_drop_every_byte() -> None:
    supply = _supply()
    supply.enqueue((_block(1_000), _block(1_960)))
    assert supply.queued_bytes > 0

    supply.reset(device_epoch=4, output_start_frame=7_000)
    assert supply.queued_bytes == 0
    assert supply.next_frame == 7_000
    with pytest.raises(PlaybackPortFailure) as stale:
        supply.enqueue((_block(7_000, epoch=3),))
    assert stale.value.code == "playback_device_epoch_mismatch"

    supply.enqueue((_block(7_000, epoch=4),))
    supply.close()
    assert supply.closed is True
    assert supply.queued_bytes == 0
    with pytest.raises(PlaybackPortFailure) as closed:
        supply.enqueue((_block(7_960, epoch=4),))
    assert closed.value.code == "playback_buffer_supply_closed"


def test_supply_partial_device_write_keeps_the_remainder() -> None:
    supply = _supply()
    supply.enqueue((_block(1_000, marker=9), _block(1_960, marker=7)))
    accepted: list[bytes] = []

    def small_write(view: memoryview) -> int:
        chunk = bytes(view[: 100])
        accepted.append(chunk)
        return len(chunk)

    written = supply.write_into(small_write)
    assert written == 100
    assert supply.queued_bytes == 2 * FRAMES_PER_BLOCK * FRAME_BYTES - 100
    assert supply.next_frame == 2_920  # the grid never rewinds on a partial write

    drained = 0
    while supply.queued_bytes:
        drained += supply.write_into(lambda view: len(bytes(view)))
    assert drained == 2 * FRAMES_PER_BLOCK * FRAME_BYTES - 100
    assert b"".join(accepted).startswith(b"\x09")
    assert supply.wait_for_data(0.0) is False


def test_supply_wait_for_data_wakes_the_writer_thread() -> None:
    from threading import Thread

    supply = _supply()
    observed: list[bool] = []

    def wait() -> None:
        observed.append(supply.wait_for_data(2.0))

    thread = Thread(target=wait, daemon=True)
    thread.start()
    supply.enqueue((_block(1_000),))
    thread.join(timeout=2.0)
    assert not thread.is_alive()
    assert observed == [True]

    supply.close()
    assert supply.wait_for_data(0.0) is False
