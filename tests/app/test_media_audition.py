"""Session-only Media Panel audition ownership and mutual exclusion."""

from __future__ import annotations

from movix.app import (
    MediaAuditionOwner,
    MediaAuditionState,
    MediaAuditionTarget,
)
from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackTargetKind,
)
from movix.core import Time
from tests.core.support import local_media_target


def _target(**overrides: object) -> MediaAuditionTarget:
    values: dict[str, object] = {
        "tab_id": "tab-1",
        "session_id": "session-1",
        "asset_id": "asset-1",
        "stream_id": "stream-audio",
        "media_target": local_media_target("media/music.wav"),
        "media_revision": 1,
        "duration": Time.seconds(120),
    }
    values.update(overrides)
    return MediaAuditionTarget(**values)  # type: ignore[arg-type]


def test_begin_advance_pause_and_stop_are_session_only() -> None:
    owner = MediaAuditionOwner()
    started = owner.begin(_target(), position=Time.seconds(5))
    assert started.state is MediaAuditionState.PLAYING
    assert started.position == Time.seconds(5)
    generation = started.generation
    assert owner.accepts(
        generation=generation,
        tab_id="tab-1",
        session_id="session-1",
        asset_id="asset-1",
        media_revision=1,
    )
    advanced = owner.advance(Time.seconds(8))
    assert advanced.position == Time.seconds(8)
    paused = owner.pause()
    assert paused.state is MediaAuditionState.PAUSED
    assert owner.accepts(
        generation=generation,
        tab_id="tab-1",
        session_id="session-1",
        asset_id="asset-1",
        media_revision=1,
    ) is False
    stopped = owner.stop()
    assert stopped.state is MediaAuditionState.IDLE
    assert stopped.target is None


def test_late_results_from_a_superseded_target_are_rejected() -> None:
    owner = MediaAuditionOwner()
    first = owner.begin(_target())
    second = owner.begin(_target(asset_id="asset-2", media_revision=2))
    assert second.generation == first.generation + 1
    assert not owner.accepts(
        generation=first.generation,
        tab_id="tab-1",
        session_id="session-1",
        asset_id="asset-1",
        media_revision=1,
    )
    assert owner.accepts(
        generation=second.generation,
        tab_id="tab-1",
        session_id="session-1",
        asset_id="asset-2",
        media_revision=2,
    )
    assert not owner.accepts(
        generation=second.generation,
        tab_id="tab-2",
        session_id="session-1",
        asset_id="asset-2",
        media_revision=2,
    )


def test_arbiter_pauses_audition_and_audition_pauses_both_monitors() -> None:
    arbiter = PlaybackExclusionArbiter()
    paused: list[str] = []
    arbiter.register_source(lambda: paused.append("source"))
    arbiter.register_program(lambda: paused.append("program"))
    owner = MediaAuditionOwner(notifications=arbiter)
    arbiter.register_audition(owner.pause)

    owner.begin(_target())
    assert paused == ["source", "program"]
    assert arbiter.active_target is PlaybackTargetKind.AUDITION

    paused.clear()
    arbiter.notify_playing(PlaybackTargetKind.PROGRAM)
    assert owner.status.state is MediaAuditionState.PAUSED
    assert paused == ["source"]


def test_close_discards_and_stops_notifications() -> None:
    arbiter = PlaybackExclusionArbiter()
    owner = MediaAuditionOwner(notifications=arbiter)
    owner.begin(_target())
    owner.close()
    assert owner.is_closed
    assert owner.status.state is MediaAuditionState.IDLE
    assert arbiter.active_target is None
    assert owner.begin(_target()).state is MediaAuditionState.IDLE


def test_typed_failure_keeps_a_visible_code() -> None:
    owner = MediaAuditionOwner()
    owner.begin(_target())
    failed = owner.fail("media_offline", "file is missing")
    assert failed.state is MediaAuditionState.FAILED
    assert failed.code == "media_offline"
    assert failed.message == "file is missing"
