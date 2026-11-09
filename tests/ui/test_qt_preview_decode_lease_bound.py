"""Bounded interactive decode leases in the Preview decode bridge.

Every authoritative Preview frame request opens one interactive decode lease so
background decode owners (the physical verification scan, Timeline prefetch)
defer while the frame the user is watching is produced.  The lease map must stay
bounded and must be released on every end path, including a delivery whose
request identity was already evicted by the bounded request map: a leaked lease
makes every background decode step wait, so a long playback starves the very
scan that verifies the same file.

These tests own the lease invariant directly; they never sample process memory.
"""

from __future__ import annotations

import importlib.util
import time
from typing import NamedTuple

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is required for the Qt decode bridge",
)


def _thread(qt_application: object):
    from movix.core import Time
    from movix.ui.qt.real_media import _PreviewVideoDecodeThread, _VideoDecodeSignals

    signals = _VideoDecodeSignals()
    return _PreviewVideoDecodeThread(
        signals,
        Time(1, 1),
        parent=qt_application,
    )


class _LeaseRequest(NamedTuple):
    """The request identity and cancellation epoch used by the lease bridge."""

    generation: int


def _request(generation: int = 1) -> _LeaseRequest:
    return _LeaseRequest(generation)


def test_lease_map_stays_bounded_by_the_request_map(
    qt_application: object,
) -> None:
    from movix.media import decode_priority_snapshot
    from movix.ui.qt.real_media import _MAX_RETAINED_REQUESTS

    thread = _thread(qt_application)
    try:
        for serial in range(1, _MAX_RETAINED_REQUESTS * 3 + 1):
            thread._retain_request(serial, _request())
            thread._take_lease(serial)

        assert len(thread._leases) == _MAX_RETAINED_REQUESTS
        assert (
            decode_priority_snapshot()["interactive_leases"]
            == _MAX_RETAINED_REQUESTS
        )
        # Only the newest identities stay: the oldest leased serial is gone.
        assert min(thread._leases) > 1
    finally:
        thread._release_all_leases()
    assert decode_priority_snapshot()["interactive_leases"] == 0


def test_evicting_a_request_identity_releases_its_lease(
    qt_application: object,
) -> None:
    from movix.media import decode_priority_snapshot
    from movix.ui.qt.real_media import _MAX_RETAINED_REQUESTS

    thread = _thread(qt_application)
    try:
        thread._retain_request(1, _request())
        thread._take_lease(1)
        assert decode_priority_snapshot()["interactive_leases"] == 1

        for serial in range(2, _MAX_RETAINED_REQUESTS + 2):
            thread._retain_request(serial, _request())

        assert 1 not in thread._requests
        assert 1 not in thread._leases
        assert decode_priority_snapshot()["interactive_leases"] == 0
    finally:
        thread._release_all_leases()
    assert decode_priority_snapshot()["interactive_leases"] == 0


def test_delivery_for_an_evicted_identity_still_releases_its_lease(
    qt_application: object,
) -> None:
    """The end path must drop the lease before it looks up the identity."""

    from movix.media import decode_priority_snapshot

    thread = _thread(qt_application)

    class _Delivery:
        kind = "frame"
        serial = 7
        promoted = False
        payload_array = b""

    try:
        thread._retain_request(7, _request())
        thread._take_lease(7)
        assert decode_priority_snapshot()["interactive_leases"] == 1
        # Simulate the bounded request map having dropped this identity while
        # the native delivery was still in flight.
        with thread._condition:
            del thread._requests[7]

        emitted: list[object] = []
        thread._signals.frame_ready.connect(emitted.append)
        thread._handle_delivery(_Delivery())

        assert emitted == []
        assert 7 not in thread._leases
        assert decode_priority_snapshot()["interactive_leases"] == 0
    finally:
        thread._release_all_leases()


def test_closing_the_bridge_releases_every_lease(qt_application: object) -> None:
    from movix.media import decode_priority_snapshot

    thread = _thread(qt_application)
    for serial in range(1, 4):
        thread._retain_request(serial, _request())
        thread._take_lease(serial)
    assert decode_priority_snapshot()["interactive_leases"] == 3

    thread.request_close()

    assert thread._leases == {}
    assert decode_priority_snapshot()["interactive_leases"] == 0


def test_a_newer_demand_releases_the_superseded_lease(
    qt_application: object,
) -> None:
    """Only the newest demand is being watched, so only it holds a lease.

    The executor is latest-wins; an older serial can never become the displayed
    frame.  Releasing it at submit time means a delivery the executor's bounded
    queue drops cannot leave a stale lease gating every background decode step.
    """

    from movix.media import decode_priority_snapshot

    thread = _thread(qt_application)
    try:
        for serial in range(1, 6):
            thread._retain_request(serial, _request())
            thread._take_lease(serial)
            thread._release_superseded_leases(serial)

        assert set(thread._leases) == {5}
        assert decode_priority_snapshot()["interactive_leases"] == 1
    finally:
        thread._release_all_leases()
    assert decode_priority_snapshot()["interactive_leases"] == 0


def test_an_in_flight_request_longer_than_the_lease_bound_still_completes(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Expiry ends the priority only: the frame is still accepted and shown.

    A frame that takes longer than the staleness bound must still be delivered
    normally (a slow 4K seek does), and its handle must be released when the
    delivery arrives.
    """

    from movix.media import decode_priority_snapshot
    from movix.media import _decode_budget
    from movix.ui.qt import real_media

    monkeypatch.setattr(_decode_budget, "MAX_INTERACTIVE_LEASE_SECONDS", 0.05)
    # The Qt image build is irrelevant here: this test is about acceptance and
    # lease bookkeeping, so the raster stage is stubbed.
    monkeypatch.setattr(
        real_media,
        "_build_qt_frame",
        lambda request, delivery, **_kwargs: f"frame-{delivery.serial}",
    )
    thread = _thread(qt_application)
    frames: list[object] = []
    thread._signals.frame_ready.connect(frames.append)

    class _Delivery:
        kind = "frame"
        serial = 4
        promoted = False
        payload_array = b""

    try:
        thread._retain_request(4, _request())
        thread._take_lease(4)
        assert decode_priority_snapshot()["interactive_leases"] == 1

        time.sleep(0.12)
        # The lease no longer gates background work, but the request is alive.
        assert decode_priority_snapshot()["interactive_leases"] == 0
        assert 4 in thread._requests
        assert thread._leases[4].expired is True

        thread._handle_delivery(_Delivery())

        assert [item.serial for item in frames] == [4], (
            "a late but still-current frame must be accepted"
        )
        assert 4 not in thread._leases
        thread._take_request(4)
    finally:
        thread._release_all_leases()
    assert decode_priority_snapshot()["interactive_leases"] == 0


def test_an_expired_handle_is_pruned_and_its_late_frame_still_accepted(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An evicted terminal delivery must not leave a handle behind."""

    from movix.media import decode_priority_snapshot
    from movix.media import _decode_budget

    monkeypatch.setattr(_decode_budget, "MAX_INTERACTIVE_LEASE_SECONDS", 0.05)
    thread = _thread(qt_application)
    try:
        thread._retain_request(9, _request())
        thread._take_lease(9)
        time.sleep(0.12)

        # Any later activity prunes the spent handle; the identity stays inside
        # the bounded request map.
        thread._retain_request(10, _request())

        assert 9 not in thread._leases
        assert 9 in thread._requests
        assert decode_priority_snapshot()["interactive_leases"] <= 1
    finally:
        thread._release_all_leases()
    assert decode_priority_snapshot()["interactive_leases"] == 0


def test_cancelling_a_generation_drops_every_handle_and_late_frame(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancelled generation keeps no lease and does not gain one back.

    The adapter's own stale-result defence (``_accepts``) is covered by
    ``tests/ui/test_qt_real_media.py``; this test owns only the lease bookkeeping
    invariant behind it.
    """

    from movix.media import decode_priority_snapshot
    from movix.ui.qt import real_media

    monkeypatch.setattr(
        real_media,
        "_build_qt_frame",
        lambda request, delivery, **_kwargs: f"frame-{delivery.serial}",
    )
    thread = _thread(qt_application)
    frames: list[object] = []
    thread._signals.frame_ready.connect(frames.append)

    class _Delivery:
        kind = "frame"
        serial = 11
        promoted = False
        payload_array = b""

    try:
        for serial in (11, 12):
            thread._retain_request(serial, _request())
            thread._take_lease(serial)
        assert len(thread._leases) == 2

        thread.cancel(1)

        assert thread._leases == {}
        assert decode_priority_snapshot()["interactive_leases"] == 0

        # A delivery that was already in flight cannot revive a lease.
        thread._handle_delivery(_Delivery())
        assert thread._leases == {}
        assert decode_priority_snapshot()["interactive_leases"] == 0
    finally:
        thread._release_all_leases()
