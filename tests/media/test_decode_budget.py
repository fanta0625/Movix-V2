"""Bounded background decode budget shared by the media background owners."""

from __future__ import annotations

import pytest

from movix.media import _decode_budget


def test_background_budget_leaves_cores_for_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for cores, expected in (
        (1, 1),
        (2, 1),
        (3, 1),
        (6, 2),
        (12, 4),
        (64, _decode_budget.MAX_BACKGROUND_DECODE_THREADS),
    ):
        monkeypatch.setattr(_decode_budget.os, "cpu_count", lambda c=cores: c)
        assert _decode_budget.background_decode_threads() == expected


def test_background_budget_is_applied_before_the_decoder_opens() -> None:
    class _Context:
        thread_count = None

    class _Stream:
        thread_type = None
        codec_context = _Context()

    stream = _Stream()
    applied = _decode_budget.apply_background_decode_budget(stream)
    assert applied > 0
    assert stream.thread_type == "AUTO"
    assert stream.codec_context.thread_count == applied


def test_per_decoder_thread_ceiling_is_not_a_global_budget() -> None:
    """Two background decoders still add up; the ceiling alone is not global."""

    assert _decode_budget.background_decode_threads() <= (
        _decode_budget.MAX_BACKGROUND_DECODE_THREADS
    )
    assert _decode_budget.MAX_BACKGROUND_DECODE_THREADS > 1


def test_background_turn_waits_for_an_interactive_lease() -> None:
    from threading import Event, Thread

    released = Event()
    observed: list[bool] = []

    def background() -> None:
        observed.append(
            _decode_budget.wait_for_background_decode_turn(2.0)
        )
        released.set()

    with _decode_budget.interactive_decode_priority("test"):
        thread = Thread(target=background, daemon=True)
        thread.start()
        # The background step must not start while the interactive demand runs.
        assert released.wait(0.2) is False
    assert released.wait(2.0) is True
    thread.join(timeout=2.0)
    assert observed == [True]


def test_background_turn_is_bounded_so_it_is_never_starved() -> None:
    import time

    with _decode_budget.interactive_decode_priority("long_playback"):
        started = time.monotonic()
        deferred = _decode_budget.wait_for_background_decode_turn(0.1)
        elapsed = time.monotonic() - started
    assert deferred is True
    assert 0.05 <= elapsed < 1.0
    # The scan therefore keeps making progress during long playback.
    assert (
        _decode_budget.decode_priority_snapshot()["background_deferrals"] >= 1
    )


def test_background_turn_runs_immediately_without_an_interactive_lease() -> None:
    assert _decode_budget.wait_for_background_decode_turn(1.0) is False


def test_interactive_lease_release_is_idempotent() -> None:
    lease = _decode_budget.interactive_decode_priority("test")
    assert _decode_budget.decode_priority_snapshot()["interactive_leases"] == 1
    lease.release()
    lease.release()
    assert _decode_budget.decode_priority_snapshot()["interactive_leases"] == 0


def test_context_manager_releases_the_lease_on_failure() -> None:
    with pytest.raises(RuntimeError):
        with _decode_budget.interactive_decode_priority("test"):
            assert (
                _decode_budget.decode_priority_snapshot()["interactive_leases"]
                == 1
            )
            raise RuntimeError("boom")
    assert _decode_budget.decode_priority_snapshot()["interactive_leases"] == 0
