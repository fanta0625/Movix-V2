"""Tests for Source/Program mutual exclusive playback arbitration protocol."""

import pytest

from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackNotificationPort,
    PlaybackTargetKind,
)


def test_playback_exclusion_arbiter_source_pauses_program() -> None:
    arbiter = PlaybackExclusionArbiter()
    source_pause_calls: list[str] = []
    program_pause_calls: list[str] = []

    arbiter.register_source(lambda: source_pause_calls.append("source_paused"))
    arbiter.register_program(lambda: program_pause_calls.append("program_paused"))

    assert arbiter.active_target is None

    # Source starts playing -> Program is paused
    arbiter.notify_playing(PlaybackTargetKind.SOURCE)
    assert arbiter.active_target is PlaybackTargetKind.SOURCE
    assert program_pause_calls == ["program_paused"]
    assert source_pause_calls == []

    # Source pauses
    arbiter.notify_paused(PlaybackTargetKind.SOURCE)
    assert arbiter.active_target is None

    # Program starts playing -> Source is paused
    arbiter.notify_playing(PlaybackTargetKind.PROGRAM)
    assert arbiter.active_target is PlaybackTargetKind.PROGRAM
    assert source_pause_calls == ["source_paused"]
    assert program_pause_calls == ["program_paused"]

    # Program pauses
    arbiter.notify_paused(PlaybackTargetKind.PROGRAM)
    assert arbiter.active_target is None


def test_playback_exclusion_arbiter_pause_all() -> None:
    arbiter = PlaybackExclusionArbiter()
    paused: list[str] = []

    arbiter.register_source(lambda: paused.append("source"))
    arbiter.register_program(lambda: paused.append("program"))

    arbiter.notify_playing(PlaybackTargetKind.SOURCE)
    assert arbiter.active_target is PlaybackTargetKind.SOURCE

    # Pause all (e.g. during tab switch away or window minimize)
    arbiter.pause_all()
    assert arbiter.active_target is None
    assert "source" in paused
    assert "program" in paused


def test_playback_exclusion_arbiter_idempotency_and_unregistration() -> None:
    arbiter = PlaybackExclusionArbiter()
    program_calls = 0

    def on_program_pause() -> None:
        nonlocal program_calls
        program_calls += 1

    arbiter.register_program(on_program_pause)

    # Source plays multiple times in rapid succession
    arbiter.notify_playing(PlaybackTargetKind.SOURCE)
    arbiter.notify_playing(PlaybackTargetKind.SOURCE)
    assert program_calls == 2

    # Unregister Program
    arbiter.unregister_program()
    arbiter.notify_playing(PlaybackTargetKind.SOURCE)
    assert program_calls == 2  # No new call after unregister

    # Unregister Source
    arbiter.unregister_source()
    assert arbiter.active_target is None


def test_playback_exclusion_arbiter_closure_and_safety() -> None:
    arbiter = PlaybackExclusionArbiter()
    calls = []
    arbiter.register_source(lambda: calls.append("source"))
    arbiter.register_program(lambda: calls.append("program"))

    arbiter.close()
    assert arbiter.is_closed

    # Actions after close are safe no-ops
    arbiter.notify_playing(PlaybackTargetKind.SOURCE)
    arbiter.notify_playing(PlaybackTargetKind.PROGRAM)
    arbiter.pause_all()
    assert calls == []


def test_playback_exclusion_arbiter_fault_tolerant_callbacks() -> None:
    arbiter = PlaybackExclusionArbiter()

    def bad_callback() -> None:
        raise RuntimeError("Callback crashed")

    arbiter.register_program(bad_callback)

    # Callback exception does not propagate or break arbiter
    arbiter.notify_playing(PlaybackTargetKind.SOURCE)
    assert arbiter.active_target is PlaybackTargetKind.SOURCE


def test_playback_notification_port_protocol_conformance() -> None:
    arbiter = PlaybackExclusionArbiter()
    # Verify PlaybackExclusionArbiter satisfies PlaybackNotificationPort protocol
    assert isinstance(arbiter, PlaybackNotificationPort)
