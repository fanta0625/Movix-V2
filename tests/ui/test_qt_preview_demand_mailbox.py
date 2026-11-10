"""Bounded latest-wins demand mailbox of the Program Preview decode bridge.

The GUI thread publishes immutable demand snapshots; resolving the physical
decode source, building the native demand value and handing it to the executor
runs on the bridge worker.  These tests own that boundary directly:

* the mailbox is bounded and latest-wins per kind,
* a snapshot whose serial was already superseded is never submitted,
* a prepared speculative encoding is reused only for the *complete* demand
  identity (edit frame, generation, contribution stack, raster scale and the
  decode-source epoch),
* the costly encode never runs on the GUI thread,
* cancel and close reclaim pending work and the reader exits in bounded time.

The demand encoder is injected at the existing production seam
(``_PreviewVideoDecodeThread._demand``), so these tests never fake a decoded
frame: they only observe who encodes what.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
import shutil

import pytest

pytest.importorskip("PySide6")

from movix.core import Time  # noqa: E402
from movix.ui.qt import real_media  # noqa: E402
from movix.ui.qt.real_media import (  # noqa: E402
    _PreviewVideoDecodeThread,
    _VideoDecodeSignals,
)

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@dataclass(frozen=True)
class _Layer:
    clip_id: str
    source_revision: int = 1


@dataclass(frozen=True)
class _Demand:
    """Stand-in for a Program demand: identity, never decoded here."""

    generation: int
    timeline_time: Time
    raster_scale: Fraction = Fraction(1)
    layers: tuple[_Layer, ...] = field(default_factory=lambda: (_Layer("a"),))
    timeline_id: str = "timeline-1"


class _FakeExecutor:
    """Executor boundary double: records what the bridge handed over."""

    def __init__(self, *, wait: float = 0.0) -> None:
        self.submitted: list[tuple[int, object]] = []
        self.prefetched: list[tuple[int, object]] = []
        self.prewarmed: list[object] = []
        self.wakes = 0
        self.cancelled: list[int] = []
        self._closed = False
        self._wait = wait

    def submit(self, demand: object, serial: int) -> None:
        self.submitted.append((serial, demand))
        return None

    def submit_prepared(self, demand: object, serial: int) -> None:
        return self.submit(demand, serial)

    def prefetch(self, demands: object, serial: int) -> None:
        self.prefetched.append((serial, list(demands)))

    def prewarm(self, demand: object | None) -> None:
        self.prewarmed.append(demand)

    def wake(self) -> None:
        self.wakes += 1

    def cancel(self, generation: int) -> None:
        self.cancelled.append(generation)

    def signal_close(self) -> None:
        self._closed = True

    def run_next_timeout(self, timeout_ms: float) -> None:
        time.sleep(max(self._wait, timeout_ms and 0.005))
        return None

    @property
    def closed(self) -> bool:
        return self._closed


@pytest.fixture(autouse=True)
def _accept_every_demand(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests own the mailbox, not the demand validation matrix."""

    monkeypatch.setattr(
        real_media, "_frame_layers_failure", lambda request: None
    )


def _thread(qt_application: object):
    return _PreviewVideoDecodeThread(
        _VideoDecodeSignals(),
        Time(1, 1),
        parent=qt_application,
    )


def _with_encoder(monkeypatch, thread, *, clock: list[int] | None = None):
    """Route resolution+encoding through a recording double."""

    encoded: list[object] = []
    threads: list[int] = []
    hooks = {"clock": clock if clock is not None else [0]}

    def encode(request, *, on_decode_sources=None):
        encoded.append(request)
        threads.append(threading.get_ident())
        hooks["clock"][0] += 1
        if on_decode_sources is not None:
            on_decode_sources(())
        return f"native:{hooks['clock'][0]}"

    monkeypatch.setattr(thread, "_demand", encode)
    return encoded, threads


def test_mailbox_is_bounded_and_latest_wins_per_kind(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread = _thread(qt_application)
    executor = _FakeExecutor()
    thread._executor = executor
    _with_encoder(monkeypatch, thread)
    try:
        for index in range(40):
            request = _Demand(1, Time(index, 25))
            thread._publish("demand", request, index + 1)
            thread._publish("lookahead", (request,), index + 1)
            thread._publish("prewarm", request, None)

        # One pending snapshot per kind, never a queue behind it.
        assert len(thread._pending) == 3
        assert sorted(thread._pending) == ["demand", "lookahead", "prewarm"]

        thread._retain_request(40, _Demand(1, Time(39, 25)))
        thread._drain_pending(executor)

        assert thread._pending == {}
        # Only the newest authoritative demand was submitted.
        assert [serial for serial, _ in executor.submitted] == [40]
        assert [serial for serial, _ in executor.prefetched] == [40]
        assert len(executor.prefetched[0][1]) == 1
    finally:
        thread._release_all_leases()


def test_a_superseded_snapshot_is_never_encoded(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread = _thread(qt_application)
    executor = _FakeExecutor()
    thread._executor = executor
    encoded, _threads = _with_encoder(monkeypatch, thread)
    try:
        first = _Demand(1, Time(1, 25))
        second = _Demand(1, Time(2, 25))
        # Publish, then supersede before the worker applies it: the newer
        # identity is the only authoritative work.
        thread._publish("demand", first, 1)
        thread._retain_request(2, second)
        thread._drain_pending(executor)

        assert encoded == []
        assert executor.submitted == []

        thread._publish("demand", second, 2)
        thread._drain_pending(executor)
        assert encoded == [second]
        assert [serial for serial, _ in executor.submitted] == [2]
    finally:
        thread._release_all_leases()


def test_a_prepared_demand_is_reused_only_for_its_complete_identity(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread = _thread(qt_application)
    executor = _FakeExecutor()
    thread._executor = executor
    encoded, _threads = _with_encoder(monkeypatch, thread)
    try:
        request = _Demand(1, Time(3, 25))
        thread._retain_request(1, request)
        thread._publish("lookahead", (request,), 1)
        thread._drain_pending(executor)
        assert encoded == [request]
        prepared = executor.prefetched[0][1][0]

        # The exact same demand is submitted with the encoded value: no second
        # resolution, and the executor sees the very value it prefetched.
        thread._retain_request(2, request)
        thread.submit(request, 2)
        assert encoded == [request]
        assert executor.submitted == [(2, prepared)]

        # A different raster tier of the same frame is a different demand.
        thread._retain_request(3, request)
        thread._publish("lookahead", (request,), 3)
        thread._drain_pending(executor)
        coarse = replace(request, raster_scale=Fraction(1, 2))
        thread._retain_request(4, coarse)
        thread.submit(coarse, 4)
        assert encoded == [request, request]
        assert thread._pending["demand"][1] is coarse

        # A different contribution stack is a different demand too.
        thread._drain_pending(executor)
        encoded.clear()
        thread._retain_request(5, coarse)
        thread._publish("lookahead", (coarse,), 5)
        thread._drain_pending(executor)
        edited = replace(
            coarse,
            layers=(_Layer("a"), _Layer("b")),
        )
        thread._retain_request(6, edited)
        thread.submit(edited, 6)
        assert encoded == [coarse]
        assert thread._pending["demand"][1] is edited
    finally:
        thread._release_all_leases()


def test_a_new_decode_source_epoch_invalidates_a_prepared_demand(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Resolver:
        def __init__(self) -> None:
            self.epoch = 0

    resolver = _Resolver()
    thread = _PreviewVideoDecodeThread(
        _VideoDecodeSignals(),
        Time(1, 1),
        parent=qt_application,
        decode_source_resolver=resolver,
    )
    executor = _FakeExecutor()
    thread._executor = executor
    encoded, _threads = _with_encoder(monkeypatch, thread)
    try:
        request = _Demand(1, Time(4, 25))
        thread._retain_request(1, request)
        thread._publish("lookahead", (request,), 1)
        thread._drain_pending(executor)
        assert encoded == [request]

        # The runtime decode decision changed (proxy became usable): the value
        # encoded for the old decision must never answer the new demand.
        resolver.epoch = 1
        thread._retain_request(2, request)
        thread.submit(request, 2)
        assert encoded == [request]
        assert thread._pending["demand"][1] is request

        thread._drain_pending(executor)
        assert encoded == [request, request]
        assert [serial for serial, _ in executor.submitted] == [2]
    finally:
        thread._release_all_leases()


def test_cancel_and_close_reclaim_pending_and_prepared_work(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    thread = _thread(qt_application)
    executor = _FakeExecutor(wait=0.002)
    thread._executor = executor
    _with_encoder(monkeypatch, thread)
    try:
        request = _Demand(2, Time(5, 25))
        thread._retain_request(1, request)
        thread._publish("demand", request, 1)
        thread._publish("lookahead", (request,), 1)
        thread._publish("prewarm", request, None)
        thread._drain_pending(executor)
        assert thread._prepared

        submitted_before = len(executor.submitted)
        thread._publish("demand", request, 1)
        thread.cancel(2)
        assert thread._pending == {}
        assert thread._prepared == {}
        # The old generation's leased work is gone too.
        assert thread._leases == {}
        assert executor.cancelled == [2]
        thread._drain_pending(executor)
        # The snapshot published before the cancel is never submitted.
        assert len(executor.submitted) == submitted_before
    finally:
        thread._release_all_leases()

    # Close stops the reader in bounded time and drops queued snapshots.
    thread = _thread(qt_application)
    executor = _FakeExecutor(wait=0.002)
    thread._executor = executor
    _with_encoder(monkeypatch, thread)
    try:
        request = _Demand(1, Time(6, 25))
        thread._retain_request(1, request)
        thread._publish("demand", request, 1)
        thread.start()
        thread.request_close()
        assert thread._pending == {}
        assert thread._prepared == {}
        assert thread.wait(5_000) is True
    finally:
        thread._release_all_leases()


@pytest.mark.parametrize("action", ["cancel", "close", "supersede"])
@pytest.mark.parametrize("prepared", [False, True])
def test_authority_is_rechecked_after_encoding(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    prepared: bool,
) -> None:
    thread = _thread(qt_application)
    executor = _FakeExecutor()
    thread._executor = executor
    request = _Demand(1, Time(1, 25))
    thread._retain_request(1, request)

    def encode(_request: object, **_kwargs: object) -> str:
        # Force the GUI operation between the worker's encode and submit.
        if action == "cancel":
            thread.cancel(1)
        elif action == "close":
            thread.request_close()
        else:
            second = replace(request, timeline_time=Time(2, 25))
            thread._retain_request(2, second)
            thread._submit_encoded(second, 2, "new", ())
        return "old"

    monkeypatch.setattr(thread, "_demand", encode)
    try:
        if prepared:
            thread.submit_prepared(request, 1)
        else:
            thread._publish("demand", request, 1)
            thread._drain_pending(executor)
        expected = [(2, "new")] if action == "supersede" else []
        assert executor.submitted == expected
        if action != "supersede":
            assert thread._leases == {}
    finally:
        thread._release_all_leases()


@pytest.mark.parametrize("kind", ["lookahead", "prewarm"])
@pytest.mark.parametrize("in_flight", [False, True])
def test_cleared_speculation_cannot_be_resurrected(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    in_flight: bool,
) -> None:
    thread = _thread(qt_application)
    executor = _FakeExecutor()
    thread._executor = executor
    request = _Demand(1, Time(1, 25))
    thread._retain_request(1, request)

    def clear() -> None:
        if kind == "lookahead":
            thread.prefetch((), 1)
        else:
            thread.prewarm(None)

    def encode(_request: object, **_kwargs: object) -> str:
        if in_flight:
            clear()
        return "revoked"

    monkeypatch.setattr(thread, "_demand", encode)
    thread._publish(
        kind, (request,) if kind == "lookahead" else request,
        1 if kind == "lookahead" else None,
    )
    if not in_flight:
        clear()
    thread._drain_pending(executor)
    assert thread._prepared == {}
    if kind == "lookahead":
        assert executor.prefetched == [(1, [])]
    else:
        assert executor.prewarmed == [None]


def test_the_gui_thread_publishes_but_never_encodes(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The formal Workspace publishes snapshots; only the worker encodes."""

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support.semantic import WorkspaceDriver

    for name in ("preview_25fps.mp4", "preview_project.movix.json"):
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    project_file = tmp_path / "preview_project.movix.json"

    from movix.app.runtime_decode_source import RuntimeDecodeSourceResolver

    gui_thread = threading.get_ident()
    encoded_on: list[int] = []
    resolved_on: list[int] = []
    original_demand = _PreviewVideoDecodeThread._demand
    original_bind = RuntimeDecodeSourceResolver.bind

    def record(inner_self, request, **kwargs):
        encoded_on.append(threading.get_ident())
        return original_demand(inner_self, request, **kwargs)

    def record_bind(inner_self, request):
        resolved_on.append(threading.get_ident())
        return original_bind(inner_self, request)

    monkeypatch.setattr(_PreviewVideoDecodeThread, "_demand", record)
    monkeypatch.setattr(RuntimeDecodeSourceResolver, "bind", record_bind)

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    driver.process_events()
    window.open_project(project_file)
    driver.process_events()
    preview = driver.preview()
    try:
        driver.wait_for(
            lambda: preview.has_preview_image,
            description="initial Program frame",
            timeout_ms=30_000,
        )
        preview.click_play()
        driver.wait_for(
            lambda: len(encoded_on) >= 2,
            description="the worker encodes the next demands",
            timeout_ms=30_000,
        )
        preview.click_pause()
        assert encoded_on, "at least one demand must be encoded"
        assert gui_thread not in encoded_on
        # Decode-source resolution (proxy metadata/stat/checksum) is the same
        # boundary: it never runs on the GUI thread either.
        assert gui_thread not in resolved_on
    finally:
        driver.close_tab_with_discard(0)
        window.close()


@dataclass(frozen=True)
class _Delivery:
    """One executor delivery stand-in: identity only, never decoded here."""

    kind: str
    serial: int
    cancelled: bool = False
    code: str = "media_decode_failed"
    message: str = "Preview video decode failed"


def test_a_refreshed_demand_is_encoded_again_for_the_new_source(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refresh never reuses the encoding of the previous decode source.

    A proxy that has just become usable has not bound anything yet, so the
    decode-source epoch is unchanged and the demand value is identical: only the
    explicit refresh entry may resolve and encode the same demand again.
    """

    thread = _thread(qt_application)
    executor = _FakeExecutor()
    thread._executor = executor
    encoded, _threads = _with_encoder(monkeypatch, thread)
    try:
        request = _Demand(1, Time(5, 25))
        # A prepared speculative encoding of this exact demand identity already
        # exists, and it still names the previous physical source.
        thread._retain_request(1, request)
        thread._publish("lookahead", (request,), 1)
        thread._drain_pending(executor)
        assert encoded == [request]
        stale_encoding = executor.prefetched[0][1][0]

        thread.submit_refreshed(request, 2)
        thread._drain_pending(executor)

        # The same value was resolved and encoded again on the bridge thread.
        assert encoded == [request, request]
        assert [serial for serial, _ in executor.submitted] == [2]
        assert executor.submitted[0][1] is not stale_encoding
    finally:
        thread._release_all_leases()


def test_a_late_outcome_of_the_superseded_source_leaves_the_new_request_intact(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No frame, error or finish of the replaced source reaches the new demand.

    The refresh re-submits one value-identical demand, so the only thing that
    separates the two requests is their serial and the decode-source epoch the
    older one was resolved under.
    """

    class _Resolver:
        def __init__(self) -> None:
            self.epoch = 0

    resolver = _Resolver()
    thread = _PreviewVideoDecodeThread(
        _VideoDecodeSignals(),
        Time(1, 1),
        parent=qt_application,
        decode_source_resolver=resolver,
    )
    executor = _FakeExecutor()
    thread._executor = executor
    frames: list[object] = []
    thread._signals.frame_ready.connect(frames.append)
    _with_encoder(monkeypatch, thread)
    try:
        request = _Demand(1, Time(6, 25))
        thread._retain_request(1, request)
        thread._publish("demand", request, 1)
        thread._drain_pending(executor)
        assert [serial for serial, _ in executor.submitted] == [1]

        # The proxy became usable: the resolver's answer for this exact demand
        # value changed and the refresh supersedes serial 1.
        resolver.epoch = 1
        thread.submit_refreshed(request, 2)
        assert thread._is_stale_decode_source(1) is True
        # The new request is the current decode source: it is not stale.
        assert thread._is_stale_decode_source(2) is False
        thread._handle_delivery(_Delivery("frame", 1))
        thread._handle_delivery(_Delivery("finished", 1, cancelled=True))

        # A frame of the replaced source is never shown, and its terminal
        # outcome never clears the demand that replaced it.
        assert frames == []
        assert 2 in thread._requests
        assert thread._request_epochs[2] == 1
        assert 1 not in thread._requests

        thread._drain_pending(executor)
        assert [serial for serial, _ in executor.submitted] == [1, 2]
    finally:
        thread._release_all_leases()
