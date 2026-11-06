"""Interaction priority: background decode defers to interactive decode.

These tests cover the real coordination owner and the three owners that must
respect it: the Timeline filmstrip worker (interactive visible cells versus
background prefetch), the physical ``FULL_SCAN`` observation, and the shared
thread ceiling, which is explicitly *not* a global concurrency budget.
"""

from __future__ import annotations

from pathlib import Path
import importlib.util
from threading import Event, Thread
import time

import pytest

from movix.media import (
    CadenceProbeMode,
    MediaSampleLifecycle,
    TimelineFilmstripOwner,
    TimelineFilmstripSamplePriority,
    TimelineFilmstripSampleRequest,
    decode_priority_snapshot,
    interactive_decode_priority,
    probe_local_media,
)

from tests.core.support import local_media_target, make_empty_project
from tests.media.test_timeline_filmstrip import (
    _close_filmstrip_owner,
    _identity_for_path,
    _scope,
)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is not installed; run python -m pip install -e \".[media]\"",
)

MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
FIXTURE = (MEDIA_ROOT / "preview_25fps.mp4").resolve()


def _request(identity, *, priority, scope=None):
    return TimelineFilmstripSampleRequest(
        scope=_scope() if scope is None else scope,
        generation=1,
        identity=identity,
        priority=priority,
    )


def _visible_work_holds_the_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    import movix.media.timeline_filmstrip as implementation

    started = Event()
    release = Event()
    observed: list[int] = []
    original = implementation.VideoSampleDecoder

    class RecordingDecoder(original):
        def decode_at(self, source_time):
            observed.append(decode_priority_snapshot()["interactive_leases"])
            started.set()
            while not release.wait(0.01):
                if self.cancel_event.is_set():
                    from movix.media._frame_sampling import (
                        SampleDecodeCancelled,
                    )

                    raise SampleDecodeCancelled()
            return super().decode_at(source_time)

    monkeypatch.setattr(
        implementation, "VideoSampleDecoder", RecordingDecoder
    )
    identity = _identity_for_path(FIXTURE, 0)
    owner = TimelineFilmstripOwner(max_workers=1)
    deliveries: list[object] = []
    try:
        owner.subscribe_batch(
            (_request(identity, priority=TimelineFilmstripSamplePriority.VISIBLE),),
            deliveries.append,
        )
        assert started.wait(10.0), "the visible decode never started"
        assert observed == [1]
        assert decode_priority_snapshot()["interactive_leases"] == 1
        release.set()
        deadline = time.monotonic() + 10.0
        while not deliveries and time.monotonic() < deadline:
            time.sleep(0.005)
        assert deliveries, "the visible decode never delivered"
        assert deliveries[0].lifecycle is MediaSampleLifecycle.READY
        assert decode_priority_snapshot()["interactive_leases"] == 0
    finally:
        release.set()
        _close_filmstrip_owner(owner)


def _prefetch_work_defers_to_an_interactive_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media.timeline_filmstrip as implementation

    waits: list[float] = []
    monkeypatch.setattr(
        implementation,
        "wait_for_background_decode_turn",
        lambda *args, **kwargs: waits.append(1.0) or True,
    )
    identity = _identity_for_path(FIXTURE, 0)
    owner = TimelineFilmstripOwner(max_workers=1)
    deliveries: list[object] = []
    try:
        owner.subscribe_batch(
            (_request(identity, priority=TimelineFilmstripSamplePriority.PREFETCH),),
            deliveries.append,
        )
        deadline = time.monotonic() + 15.0
        while not deliveries and time.monotonic() < deadline:
            time.sleep(0.005)
        assert deliveries, "the prefetch decode never delivered"
        assert waits, "a prefetch decode must take the background turn"
    finally:
        _close_filmstrip_owner(owner)


def _full_scan_defers_to_an_interactive_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.media._pyav as pyav

    waits: list[str] = []
    monkeypatch.setattr(
        pyav,
        "wait_for_background_decode_turn",
        lambda *args, **kwargs: waits.append("scan") or True,
    )
    probe_local_media(FIXTURE, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    assert waits, "the physical full scan must take background turns"


def test_every_background_owner_defers_to_interactive_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _visible_work_holds_the_lease(monkeypatch)
    _prefetch_work_defers_to_an_interactive_decode(monkeypatch)
    _full_scan_defers_to_an_interactive_decode(monkeypatch)


def test_no_test_leaves_a_background_wait_held() -> None:
    """A leaked lease would silently stop every background decoder."""

    assert decode_priority_snapshot()["interactive_leases"] == 0


def test_preview_lease_defers_a_real_scan_thread() -> None:
    """A live interactive lease delays the real FULL_SCAN decode loop."""

    order: list[str] = []

    def scan() -> None:
        probe_local_media(
            FIXTURE, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        )
        order.append("scan")

    with interactive_decode_priority("preview_frame"):
        thread = Thread(target=scan, daemon=True)
        thread.start()
        time.sleep(0.3)
        assert order == [], "the scan ran while an interactive lease was open"
    thread.join(timeout=30.0)
    assert order == ["scan"]


def test_a_lease_that_is_never_released_stops_gating_background_decode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lost delivery must not gate background decode forever.

    Each background step only waits a bounded turn, but it waits on *every*
    step, so a lease nobody releases stops the same file's verification scan
    from making real progress.  A production frame demand refreshes its lease in
    tens of milliseconds, so a bounded staleness window never affects a live
    interaction.
    """

    from movix.media import _decode_budget, wait_for_background_decode_turn

    monkeypatch.setattr(_decode_budget, "MAX_INTERACTIVE_LEASE_SECONDS", 0.05)

    with interactive_decode_priority("stale-interactive-demand"):
        assert decode_priority_snapshot()["interactive_leases"] >= 1
        assert wait_for_background_decode_turn(0.01) is True

        time.sleep(0.12)

        # The expired lease no longer defers anything, and it is not reported
        # as a live interactive decode either.
        assert decode_priority_snapshot()["interactive_leases"] == 0
        assert wait_for_background_decode_turn(0.05) is False

    expired = decode_priority_snapshot()["expired_leases"]
    assert expired >= 1
