"""Explicit, nested background-decode pause owned by ``movix.media``.

Preview holds one pause while a scrub gesture, a playhead drag or playback is
live. During that window the physical ``FULL_SCAN`` verification must not
advance its next decode, and a worker that is being cancelled must never block
on the gate. Releasing the pause resumes the same scan from the decoder
position it reached; nothing is closed, cancelled or rewound by the gate.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from threading import Event, Thread
import time

import pytest

from movix.media import (
    CadenceProbeMode,
    background_decode_is_paused,
    background_decode_pause,
    background_decode_pause_depth,
    decode_priority_snapshot,
    wait_for_background_decode_turn,
)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is not installed; run python -m pip install -e \".[media]\"",
)

FIXTURE = (Path(__file__).parents[1] / "fixtures" / "media" /
           "preview_25fps.mp4").resolve()


def _wait_thread(
    results: list[bool],
    *,
    cancel_event: Event | None = None,
) -> Thread:
    def run() -> None:
        results.append(
            wait_for_background_decode_turn(
                5.0,
                cancel_event=cancel_event,
            )
        )

    thread = Thread(target=run, daemon=True)
    thread.start()
    return thread


def test_background_step_is_parked_while_paused_then_resumes() -> None:
    results: list[bool] = []
    pause = background_decode_pause("preview_scrub")
    try:
        assert background_decode_is_paused() is True
        assert background_decode_pause_depth() == 1
        thread = _wait_thread(results)
        # The background step does not advance while the interaction is live.
        time.sleep(0.2)
        assert results == []
    finally:
        pause.release()
    thread.join(timeout=5.0)
    assert thread.is_alive() is False
    assert results == [True]
    assert background_decode_is_paused() is False
    assert background_decode_pause_depth() == 0


def test_pauses_are_nested_and_reference_counted() -> None:
    first = background_decode_pause("preview_scrub")
    second = first.nested("preview_playback")
    results: list[bool] = []
    try:
        assert background_decode_pause_depth() == 2
        thread = _wait_thread(results)
        time.sleep(0.15)
        first.release()
        time.sleep(0.15)
        # One tab stopped interacting, another one still is: work stays parked.
        assert results == []
        assert background_decode_pause_depth() == 1
    finally:
        second.release()
    thread.join(timeout=5.0)
    assert results == [True]
    assert background_decode_pause_depth() == 0


def test_cancelled_worker_never_blocks_on_the_pause_gate() -> None:
    cancel_event = Event()
    pause = background_decode_pause("preview_scrub")
    try:
        results: list[bool] = []
        thread = _wait_thread(results, cancel_event=cancel_event)
        time.sleep(0.1)
        assert results == []
        cancel_event.set()
        thread.join(timeout=2.0)
        assert thread.is_alive() is False
        # The wait ended for the cancellation, not for the pause.
        assert results == [True]
        assert background_decode_is_paused() is True
    finally:
        pause.release()


def test_release_is_idempotent_and_never_releases_other_owners() -> None:
    first = background_decode_pause("preview_scrub")
    second = background_decode_pause("preview_playback")
    first.release()
    first.release()
    assert background_decode_pause_depth() == 1
    second.release()
    second.release()
    assert background_decode_pause_depth() == 0
    assert background_decode_is_paused() is False
    snapshot = decode_priority_snapshot()
    assert snapshot["background_pauses"] == 0.0
    assert snapshot["pauses_acquired"] >= 2.0


def test_full_scan_does_not_advance_while_paused() -> None:
    """The physical verification scan parks instead of decoding behind Preview."""

    from concurrent.futures import ThreadPoolExecutor

    from movix.media import probe_local_media

    pause = background_decode_pause("preview_scrub")
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(
            probe_local_media,
            FIXTURE,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
        )
        time.sleep(0.4)
        assert future.done() is False
        assert decode_priority_snapshot()["pause_deferrals"] >= 1.0
    finally:
        pause.release()
    probe = future.result(timeout=30.0)
    executor.shutdown(wait=True)
    assert probe.streams
    assert background_decode_is_paused() is False


def test_cancelled_full_scan_leaves_the_gate_and_keeps_project_untouched() -> None:
    """Cancelling an observation ends its wait even while a pause is held."""

    from concurrent.futures import ThreadPoolExecutor

    from movix.media import probe_local_media

    pause = background_decode_pause("preview_scrub")
    cancel_event = Event()
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(
            probe_local_media,
            FIXTURE,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
            cancel_event=cancel_event,
        )
        time.sleep(0.2)
        assert future.done() is False
        started = time.monotonic()
        cancel_event.set()
        with pytest.raises(Exception):
            future.result(timeout=5.0)
        assert time.monotonic() - started < 5.0
        # The pause still belongs to its own owner; cancellation never releases
        # another owner's token.
        assert background_decode_is_paused() is True
    finally:
        pause.release()
        executor.shutdown(wait=True)
    assert background_decode_is_paused() is False
