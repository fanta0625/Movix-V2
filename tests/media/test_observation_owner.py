from __future__ import annotations

from concurrent.futures import Future
from dataclasses import fields, replace
from threading import Event
import importlib.util
import importlib
import os
from pathlib import Path
import threading

import pytest

import movix.media.observation_owner as owner_module
from movix.core import (
    LocalSemanticMediaTarget,
    MediaPathFlavor,
)
from movix.media import (
    AssetUnresolvedMedia,
    CadenceProbeMode,
    MediaObservationBatchDelivery,
    MediaObservationDelivery,
    MediaObservationBatchRequest,
    MediaObservationBatchSubscription,
    MediaObservationFailure,
    MediaLocationObservation,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaObservationOutcome,
    MediaObservationRequest,
    MediaObservationReason,
    MediaObservationScope,
    MediaUriKind,
)

from tests.media.test_expected_media_observation import _baseline, _observed


def _scope(value: str) -> MediaObservationScope:
    return MediaObservationScope(
        tab_id=f"tab-{value}",
        session_id=f"session-{value}",
        runtime_id=f"runtime-{value}",
        runtime_generation=0,
        project_id=f"project-{value}",
        project_revision=0,
        source_context_id=f"source-{value}",
        source_context_revision=0,
    )


def _request(
    value: str,
    *,
    target: LocalSemanticMediaTarget | None = None,
    scope: MediaObservationScope | None = None,
) -> MediaObservationRequest:
    target = target or LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
        "C:/project/media/source.mp4"
        if os.name == "nt"
        else "/project/media/source.mp4",
    )
    location = MediaLocationObservation(
        "media/source.mp4",
        MediaUriKind.PROJECT_RELATIVE,
        target.resolved_location_key,
    )
    return MediaObservationRequest(
        asset_id=f"asset-{value}",
        target=target,
        location=location,
        scope=scope or _scope(value),
    )


def _batch(*requests: MediaObservationRequest) -> MediaObservationBatchRequest:
    return MediaObservationBatchRequest(tuple(sorted(requests, key=lambda value: value.asset_id)))


def test_quick_observation_does_not_wait_for_full_scan_backlog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scan_started = Event()
    release_scans = Event()
    quick_finished = Event()
    results = []

    def observe(_asset_id, _target, **kwargs):
        if kwargs["cadence_probe_mode"] is CadenceProbeMode.FULL_SCAN:
            scan_started.set()
            assert release_scans.wait(10)
        return _observed(_baseline())

    def accept(delivery):
        results.append(delivery)
        quick_finished.set()

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    owner = MediaObservationOwner(max_workers=2)
    try:
        for index in range(3):
            target = LocalSemanticMediaTarget(
                MediaPathFlavor.POSIX, f"/media/long-{index}.mp4"
            )
            owner.subscribe_batch(
                _batch(_request(f"scan-{index}", target=target)), lambda _: None
            )
        assert scan_started.wait(2)
        request = replace(
            _request("quick"), cadence_probe_mode=CadenceProbeMode.NONE
        )
        owner.subscribe_batch(_batch(request), accept)
        assert quick_finished.wait(2), "quick admission waits for full scans"
        assert results[0].lifecycle is MediaObservationLifecycle.READY
        assert owner.worker_limit == 2
        assert not release_scans.is_set()
    finally:
        release_scans.set()
        owner.close()


def _assert_terminal_released(
    owner: MediaObservationOwner,
    subscription,
    *,
    expected_pending_batches: int = 0,
    expected_pending_subscriptions: int | None = None,
) -> None:
    with pytest.raises(ValueError, match="not owned"):
        owner.observe_batch(subscription)
    assert owner.cancel_batch(subscription) is False
    assert owner.mark_batch_stale(subscription) is False
    assert subscription.subscription_id not in owner._batches
    assert owner.active_batch_count == expected_pending_batches
    if expected_pending_subscriptions is not None:
        assert owner.active_subscription_count == expected_pending_subscriptions


def _assert_owner_lock_acquirable(owner: MediaObservationOwner) -> None:
    """Prove a public owner query can take the lock while a continuation runs.

    This cannot be satisfied by the private RLock being re-entrant on the same
    thread: the query runs on a separate thread, so it only returns after the
    owner lock was actually free.
    """

    acquired: list[int] = []

    def probe() -> None:
        acquired.append(owner.revision)

    probe_thread = threading.Thread(target=probe, daemon=True)
    probe_thread.start()
    probe_thread.join(timeout=2.0)
    assert not probe_thread.is_alive(), (
        "consumer continuation ran while the owner lock was still held"
    )
    assert acquired, "public owner query could not acquire the lock"


class _ImmediatelyCompletedExecutor:
    """Executor that returns an already-completed Future while still running each
    submitted callable on its own daemon thread.

    This deterministically reproduces the fast-completion path where the
    physical work finishes before the owner attaches its done callback: the
    Future handed back is already terminal, so a done callback registered on it
    would fire synchronously on the caller's thread.
    """

    def __init__(self, observation: object) -> None:
        self._observation = observation

    def submit(self, fn, *args):
        future = Future()
        future.set_result(self._observation)
        threading.Thread(target=fn, args=args, daemon=True).start()
        return future

    def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
        pass


def test_exact_physical_request_dedupes_and_cancel_is_per_subscriber(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Event()
    release = Event()
    calls = 0

    def observe_later(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        started.set()
        assert release.wait(2.0)
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_later)
    owner = MediaObservationOwner(max_workers=1)
    first_results = []
    second_results = []
    first = owner.subscribe_batch(
        _batch(_request("first")),
        first_results.append,
    )
    second = owner.subscribe_batch(
        _batch(_request("second", scope=_scope("second"))),
        second_results.append,
    )

    assert first.subscription_id != second.subscription_id
    assert owner.active_work_count == 1
    assert owner.observe_batch(second).lifecycle is MediaObservationLifecycle.PENDING
    assert started.wait(1.0)
    assert owner.cancel_batch(first)
    assert first_results[0].lifecycle is MediaObservationLifecycle.CANCELLED
    _assert_terminal_released(
        owner,
        first,
        expected_pending_batches=1,
        expected_pending_subscriptions=1,
    )
    assert owner.active_work_count == 1
    release.set()
    assert second_results == [] or second_results[0].lifecycle is MediaObservationLifecycle.READY
    deadline = Event()
    while not second_results:
        deadline.wait(0.01)
    assert calls == 1
    assert second_results[0].lifecycle is MediaObservationLifecycle.READY
    assert second_results[0].members[0].result is not None
    assert second_results[0].members[0].result.asset_id == "asset-second"
    _assert_terminal_released(owner, second)
    assert owner.active_batch_count == 0
    assert owner.revision == 1
    owner.close()


def test_last_subscriber_cancels_worker_and_ignores_late_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Event()
    release = Event()

    def observe_later(*_args, **_kwargs):
        started.set()
        assert release.wait(2.0)
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_later)
    owner = MediaObservationOwner(max_workers=1)
    results = []
    subscription = owner.subscribe_batch(_batch(_request("only")), results.append)
    assert started.wait(1.0)
    assert owner.cancel_batch(subscription)
    assert owner.active_work_count == 0
    assert results[0].lifecycle is MediaObservationLifecycle.CANCELLED
    _assert_terminal_released(owner, subscription)
    assert owner.batch_revision == 0
    release.set()
    assert len(results) == 1
    owner.close()


def test_stale_and_scope_close_do_not_cross_consumer_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Event()
    release = Event()

    def observe_later(*_args, **_kwargs):
        started.set()
        assert release.wait(2.0)
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_later)
    owner = MediaObservationOwner(max_workers=1)
    stale_results = []
    closed_results = []
    stale = owner.subscribe_batch(_batch(_request("stale")), stale_results.append)
    closed = owner.subscribe_batch(
        _batch(_request("closed", scope=_scope("closed"))),
        closed_results.append,
    )
    assert started.wait(1.0)
    assert owner.mark_batch_stale(stale)
    assert stale_results[0].lifecycle is MediaObservationLifecycle.STALE
    _assert_terminal_released(owner, stale, expected_pending_batches=1)
    assert owner.close_scope(closed.request.scope) == 1
    assert closed_results[0].lifecycle is MediaObservationLifecycle.CLOSED
    _assert_terminal_released(owner, closed)
    release.set()
    owner.close()


def test_incomplete_full_scan_is_typed_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = _request("incomplete")

    def incomplete(*_args, **_kwargs):
        return AssetUnresolvedMedia(
            target.asset_id,
            target.location,
            MediaObservationOutcome.FAILED,
            MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE,
        )

    monkeypatch.setattr(owner_module, "observe_media_target", incomplete)
    owner = MediaObservationOwner()
    results = []
    subscription = owner.subscribe_batch(_batch(target), results.append)
    deadline = Event()
    while not results:
        deadline.wait(0.01)
    assert results[0].lifecycle is MediaObservationLifecycle.FAILED
    member = results[0].members[0]
    assert member.failure is not None
    assert (
        member.failure.reason
        is MediaObservationFailureReason.CADENCE_EVIDENCE_INCOMPLETE
    )
    _assert_terminal_released(owner, subscription)
    owner.close()


@pytest.mark.skipif(
    importlib.util.find_spec("av") is None,
    reason="PyAV is not installed; run python -m pip install -e \".[media]\"",
)
@pytest.mark.parametrize(
    ("fixture_name", "expected_mode"),
    [("av_cfr_offset.mp4", "constant"), ("video_vfr.mp4", "variable")],
)
def test_real_owner_full_scan_publishes_cfr_and_vfr(
    fixture_name: str,
    expected_mode: str,
) -> None:
    path = Path(__file__).parents[1] / "fixtures" / "media" / fixture_name
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    target = LocalSemanticMediaTarget(flavor, path.resolve().as_posix())
    request = _request("real", target=target)
    results = []
    owner = MediaObservationOwner(max_workers=1)
    subscription = owner.subscribe_batch(_batch(request), results.append)
    deadline = Event()
    while not results:
        deadline.wait(0.01)
    delivery = results[0].members[0]
    assert delivery.lifecycle is MediaObservationLifecycle.READY
    assert delivery.result is not None
    video = next(
        stream
        for stream in delivery.result.revision_signature.physical_streams
        if stream.kind.value == "video"
    )
    assert (
        video.frame_rate_mode.value == expected_mode
    )
    _assert_terminal_released(owner, subscription)
    owner.close()


def test_scope_closes_all_public_correlation_and_request_has_no_duplicate_revision() -> None:
    scope = _scope("correlation")
    assert scope.runtime_generation == 0
    assert scope.project_id == "project-correlation"
    assert scope.project_revision == 0
    assert scope.source_context_revision == 0

    request = _request("correlation", scope=scope)
    assert "source_context_revision" not in {
        field.name for field in fields(MediaObservationRequest)
    }
    with pytest.raises(TypeError):
        MediaObservationRequest(
            asset_id=request.asset_id,
            target=request.target,
            location=request.location,
            scope=scope,
            source_context_revision=1,
        )
    with pytest.raises(ValueError):
        replace(scope, runtime_generation=-1)


def test_delivery_closed_union_rejects_cross_state_combinations() -> None:
    request = _request("matrix")
    subscription_id = "subscription-matrix"
    observed = replace(_observed(_baseline()), asset_id=request.asset_id)
    unresolved = AssetUnresolvedMedia(
        request.asset_id,
        request.location,
        MediaObservationOutcome.FAILED,
        MediaObservationReason.MEDIA_PROBE_FAILED,
    )
    cases = (
        (MediaObservationLifecycle.PENDING, "evidence", observed, None),
        (MediaObservationLifecycle.READY, "evidence", unresolved, None),
        (
            MediaObservationLifecycle.FAILED,
            "evidence",
            observed,
            MediaObservationFailure(
                MediaObservationFailureReason.WORKER_FAILED,
                "worker failed",
            ),
        ),
        (
            MediaObservationLifecycle.FAILED,
            "evidence",
            unresolved,
            MediaObservationFailure(
                MediaObservationFailureReason.WORKER_FAILED,
                "worker failed",
            ),
        ),
        (
            MediaObservationLifecycle.FAILED,
            "evidence",
            None,
            MediaObservationFailure(
                MediaObservationFailureReason.MEDIA_PROBE_FAILED,
                "probe failed",
            ),
        ),
        (
            MediaObservationLifecycle.CANCELLED,
            None,
            unresolved,
            MediaObservationFailure(
                MediaObservationFailureReason.CANCELLED,
                "cancelled",
            ),
        ),
        (
            MediaObservationLifecycle.STALE,
            "evidence",
            None,
            MediaObservationFailure(
                MediaObservationFailureReason.STALE,
                "stale",
            ),
        ),
        (
            MediaObservationLifecycle.CLOSED,
            None,
            observed,
            MediaObservationFailure(
                MediaObservationFailureReason.CLOSED,
                "closed",
            ),
        ),
    )
    for lifecycle, evidence_id, result, failure in cases:
        with pytest.raises((TypeError, ValueError)):
            MediaObservationDelivery(
                subscription_id=subscription_id,
                request=request,
                work_key=request.work_key,
                lifecycle=lifecycle,
                evidence_id=evidence_id,
                evidence_set_id="evidence-set-matrix",
                revision=1,
                result=result,
                failure=failure,
            )


def test_media_diagnostics_use_runtime_consumer_and_keep_owner_terminal(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    diagnostics_module = importlib.import_module("movix.app._local_diagnostics")
    monkeypatch.setattr(
        diagnostics_module,
        "_resolve_local_app_data_root",
        lambda: tmp_path,
    )
    runtime = diagnostics_module.create_local_diagnostics_runtime()

    def fail(*_args, **_kwargs):
        raise RuntimeError("worker secret")

    callback_called = Event()

    def broken_callback(_delivery) -> None:
        callback_called.set()
        raise RuntimeError("continuation secret")

    monkeypatch.setattr(owner_module, "observe_media_target", fail)
    owner = MediaObservationOwner(max_workers=1)
    try:
        subscription = owner.subscribe_batch(
            _batch(_request("diagnostics")),
            broken_callback,
        )
        assert callback_called.wait(1.0)
        deadline = Event()
        while len(runtime.active_log_path.read_bytes().splitlines()) < 3:
            assert deadline.wait(0.01) is False

        _assert_terminal_released(owner, subscription)
        log_text = runtime.active_log_path.read_text(encoding="ascii")
        media_lines = [
            line for line in log_text.splitlines() if "source=media" in line
        ]
        assert len(media_lines) == 2
        assert "category=media_worker_execution_failure" in media_lines[0]
        assert "category=media_batch_continuation_dispatch_failure" in media_lines[1]
        assert "late_discarded=false" in media_lines[0]
        assert "worker secret" not in log_text
        assert "continuation secret" not in log_text
        assert all("media-chain" not in line for line in media_lines)
    finally:
        owner.close()
        runtime.close()


def test_media_source_has_no_root_or_raw_output_without_runtime(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(*_args, **_kwargs):
        raise RuntimeError("raw worker traceback secret")

    monkeypatch.setattr(owner_module, "observe_media_target", fail)
    owner = MediaObservationOwner(max_workers=1)
    results = []
    with caplog.at_level("ERROR", logger=owner_module._LOGGER.name):
        subscription = owner.subscribe_batch(_batch(_request("no-runtime")), results.append)
        deadline = Event()
        while not results:
            assert deadline.wait(0.01) is False
    try:
        assert results[0].lifecycle is MediaObservationLifecycle.FAILED
        assert caplog.records == []
        _assert_terminal_released(owner, subscription)
    finally:
        owner.close()


def test_media_diagnostics_cover_all_four_runtime_categories(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    diagnostics_module = importlib.import_module("movix.app._local_diagnostics")
    monkeypatch.setattr(
        diagnostics_module,
        "_resolve_local_app_data_root",
        lambda: tmp_path,
    )
    runtime = diagnostics_module.create_local_diagnostics_runtime()
    owner = MediaObservationOwner(max_workers=1)
    original_retarget = owner_module._retarget_observation
    try:
        monkeypatch.setattr(
            owner_module,
            "observe_media_target",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("worker")),
        )
        worker_results = []
        worker_subscription = owner.subscribe_batch(
            _batch(_request("worker")),
            worker_results.append,
        )
        deadline = Event()
        while not worker_results:
            assert deadline.wait(0.01) is False
        _assert_terminal_released(owner, worker_subscription)

        monkeypatch.setattr(
            owner_module,
            "observe_media_target",
            lambda *_args, **_kwargs: _observed(_baseline()),
        )
        monkeypatch.setattr(
            owner_module,
            "_retarget_observation",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("construction")),
        )
        construction_results = []
        construction_subscription = owner.subscribe_batch(
            _batch(_request("construction")),
            construction_results.append,
        )
        while not construction_results:
            assert deadline.wait(0.01) is False
        _assert_terminal_released(owner, construction_subscription)

        monkeypatch.setattr(owner_module, "_retarget_observation", original_retarget)
        continuation_results = []

        def broken_continuation(_delivery) -> None:
            continuation_results.append("called")
            raise RuntimeError("continuation")

        with owner._lock:
            continuation_subscription = owner._subscribe_work_locked(
                _request("continuation"),
                broken_continuation,
            )
        while not continuation_results:
            assert deadline.wait(0.01) is False
        assert continuation_subscription.subscription_id not in owner._subscribers

        def broken_batch(_delivery) -> None:
            raise RuntimeError("batch continuation")

        empty_batch = owner.subscribe_batch(_batch(), broken_batch)
        assert empty_batch.subscription_id not in owner._batches

        categories = {
            line.split("category=", 1)[1].split(" ", 1)[0]
            for line in runtime.active_log_path.read_text(encoding="ascii").splitlines()
            if "source=media" in line
        }
        assert categories == {
            "media_worker_execution_failure",
            "media_delivery_construction_failure",
            "media_continuation_dispatch_failure",
            "media_batch_continuation_dispatch_failure",
        }
    finally:
        owner.close()
        runtime.close()


@pytest.mark.parametrize("termination", ("stale", "closed"))
def test_late_worker_exception_is_observed_without_reviving_terminal_state(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    termination: str,
) -> None:
    diagnostics_module = importlib.import_module("movix.app._local_diagnostics")
    monkeypatch.setattr(
        diagnostics_module,
        "_resolve_local_app_data_root",
        lambda: tmp_path,
    )
    started = Event()
    release = Event()

    def observe_late(*_args, **_kwargs):
        started.set()
        assert release.wait(1.0)
        raise RuntimeError("late worker secret")

    monkeypatch.setattr(owner_module, "observe_media_target", observe_late)
    runtime = diagnostics_module.create_local_diagnostics_runtime()
    owner = MediaObservationOwner(max_workers=1)
    results = []
    subscription = owner.subscribe_batch(_batch(_request(termination)), results.append)
    assert started.wait(1.0)
    if termination == "stale":
        assert owner.mark_batch_stale(subscription)
    else:
        owner.close()
    assert len(results) == 1
    assert results[0].lifecycle is getattr(
        MediaObservationLifecycle,
        termination.upper(),
    )
    before_revision = owner.revision
    before_batch_revision = owner.batch_revision
    release.set()
    deadline = Event()
    while not any(
        "category=media_worker_execution_failure" in line
        and "late_discarded=true" in line
        for line in runtime.active_log_path.read_text(encoding="ascii").splitlines()
    ):
        assert deadline.wait(0.01) is False

    try:
        assert len(results) == 1
        assert owner.revision == before_revision
        assert owner.batch_revision == before_batch_revision
        assert owner._works == {}
        assert owner._batches == {}
    finally:
        owner.close()
        runtime.close()


def test_old_runtime_generation_cannot_receive_new_runtime_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Event()
    release = Event()

    def observe_until_release(*_args, **kwargs):
        cancel_event = kwargs["cancel_event"]
        started.set()
        while not release.wait(0.005):
            if cancel_event.is_set():
                raise owner_module._MediaProbeCancelled()
        if cancel_event.is_set():
            raise owner_module._MediaProbeCancelled()
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_until_release)
    owner = MediaObservationOwner(max_workers=1)
    old_scope = replace(_scope("shared"), runtime_generation=1)
    new_scope = replace(old_scope, runtime_generation=2)
    old_results = []
    new_results = []
    old = owner.subscribe_batch(_batch(_request("old", scope=old_scope)), old_results.append)
    new = owner.subscribe_batch(_batch(_request("new", scope=new_scope)), new_results.append)
    assert started.wait(1.0)
    assert owner.close_scope(old_scope) == 1
    assert old_results[0].lifecycle is MediaObservationLifecycle.CLOSED
    _assert_terminal_released(owner, old, expected_pending_batches=1)
    release.set()
    deadline = Event()
    while not new_results:
        assert deadline.wait(0.01) is False
    assert new_results[0].lifecycle is MediaObservationLifecycle.READY
    _assert_terminal_released(owner, new)
    owner.close()


def test_cancellation_token_reaches_running_observation_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Event()
    cancel_seen = Event()

    def observe_until_cancel(*_args, **kwargs):
        cancel_event = kwargs["cancel_event"]
        started.set()
        while not cancel_event.is_set():
            Event().wait(0.005)
        cancel_seen.set()
        raise owner_module._MediaProbeCancelled()

    monkeypatch.setattr(owner_module, "observe_media_target", observe_until_cancel)
    owner = MediaObservationOwner(max_workers=1)
    results = []
    subscription = owner.subscribe_batch(_batch(_request("cancel-loop")), results.append)
    assert started.wait(1.0)
    assert owner.cancel_batch(subscription)
    assert cancel_seen.wait(1.0)
    assert results[0].lifecycle is MediaObservationLifecycle.CANCELLED
    _assert_terminal_released(owner, subscription)
    owner.close()


def test_empty_batch_is_ready_and_issues_batch_revision() -> None:
    results = []
    owner = MediaObservationOwner(max_workers=1)
    subscription = owner.subscribe_batch(_batch(), results.append)

    assert results[0].subscription_id == subscription.subscription_id
    assert results[0].lifecycle is MediaObservationLifecycle.READY
    assert results[0].members == ()
    assert results[0].revision == 1
    assert owner.batch_revision == 1
    _assert_terminal_released(owner, subscription)
    owner.close()


def test_batch_dedupes_same_work_but_keeps_asset_members(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def observe_once(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_once)
    scope = _scope("same-work-batch")
    first = _request("first", scope=scope)
    second = _request("second", target=first.target, scope=scope)
    results = []
    owner = MediaObservationOwner(max_workers=1)
    subscription = owner.subscribe_batch(_batch(first, second), results.append)

    deadline = Event()
    while not results:
        assert deadline.wait(0.01) is False
    batch = results[0]
    assert batch.lifecycle is MediaObservationLifecycle.READY
    assert calls == 1
    assert len(batch.members) == 2
    assert batch.members[0].request.asset_id == "asset-first"
    assert batch.members[1].request.asset_id == "asset-second"
    assert batch.members[0].evidence_set_id == batch.members[1].evidence_set_id
    assert batch.members[0].evidence_id == batch.members[1].evidence_id
    assert batch.revision == 1
    _assert_terminal_released(owner, subscription)
    owner.close()


def test_batch_allows_independent_work_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def observe_by_target(_job_id, target, **_kwargs):
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_by_target)
    scope = _scope("different-work-batch")
    first = _request("first", scope=scope)
    second = _request(
        "second",
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/second.mp4",
        ),
        scope=scope,
    )
    results = []
    owner = MediaObservationOwner(max_workers=2)
    subscription = owner.subscribe_batch(_batch(first, second), results.append)

    deadline = Event()
    while not results:
        assert deadline.wait(0.01) is False
    batch = results[0]
    assert batch.lifecycle is MediaObservationLifecycle.READY
    assert len({member.evidence_set_id for member in batch.members}) == 2
    assert len({member.revision for member in batch.members}) == 2
    assert batch.revision == 1
    _assert_terminal_released(owner, subscription)
    owner.close()


def test_batch_mixes_ready_and_closed_result_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scope = _scope("mixed-failure-batch")
    first = _request("first", scope=scope)
    second = _request(
        "second",
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/missing.mp4",
        ),
        scope=scope,
    )

    def observe_with_missing(_job_id, target, **_kwargs):
        if target == second.target:
            return AssetUnresolvedMedia(
                "ignored",
                None,
                MediaObservationOutcome.UNKNOWN,
                MediaObservationReason.MEDIA_DEPENDENCY_MISSING,
            )
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_with_missing)
    results = []
    owner = MediaObservationOwner(max_workers=2)
    subscription = owner.subscribe_batch(_batch(first, second), results.append)

    deadline = Event()
    while not results:
        assert deadline.wait(0.01) is False
    batch = results[0]
    assert batch.lifecycle is MediaObservationLifecycle.FAILED
    assert batch.revision == 1
    assert [member.lifecycle for member in batch.members] == [
        MediaObservationLifecycle.READY,
        MediaObservationLifecycle.FAILED,
    ]
    assert batch.members[1].result is not None
    _assert_terminal_released(owner, subscription)
    owner.close()


def test_worker_failure_batch_is_diagnostic_and_not_ready(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("worker")),
    )
    results = []
    owner = MediaObservationOwner(max_workers=1)
    subscription = owner.subscribe_batch(
        _batch(_request("worker-failure")),
        results.append,
    )

    deadline = Event()
    while not results:
        assert deadline.wait(0.01) is False
    batch = results[0]
    assert batch.lifecycle is MediaObservationLifecycle.FAILED
    assert batch.members[0].result is None
    assert batch.members[0].failure is not None
    assert batch.members[0].failure.reason is MediaObservationFailureReason.WORKER_FAILED
    _assert_terminal_released(owner, subscription)
    owner.close()


def test_one_hundred_empty_terminal_batches_are_released() -> None:
    owner = MediaObservationOwner(max_workers=1)
    results = []

    for _ in range(100):
        subscription = owner.subscribe_batch(_batch(), results.append)
        assert results[-1].subscription_id == subscription.subscription_id
        assert results[-1].lifecycle is MediaObservationLifecycle.READY
        assert len(owner._batches) == 0
        assert owner.active_batch_count == 0
        with pytest.raises(ValueError, match="not owned"):
            owner.observe_batch(subscription)
        assert owner.cancel_batch(subscription) is False
        assert owner.mark_batch_stale(subscription) is False

    assert len(results) == 100
    assert owner.batch_revision == 100
    assert owner._batches == {}
    owner.close()


def test_terminal_callback_receives_full_delivery_after_owner_release() -> None:
    request = _request("callback-release")
    callback_results = []

    owner = MediaObservationOwner(max_workers=1)

    def callback(delivery) -> None:
        callback_results.append(delivery)
        callback_subscription = MediaObservationBatchSubscription(
            delivery.subscription_id,
            _batch(request),
        )
        assert owner.active_batch_count == 0
        assert owner.cancel_batch(callback_subscription) is False
        assert owner.mark_batch_stale(callback_subscription) is False
        with pytest.raises(ValueError, match="not owned"):
            owner.observe_batch(callback_subscription)

    subscription = owner.subscribe_batch(_batch(), callback)
    assert callback_results[0].subscription_id == subscription.subscription_id
    assert callback_results[0].members == ()
    assert callback_results[0].lifecycle is MediaObservationLifecycle.READY
    owner.close()


def test_late_member_callback_is_dropped_without_second_revision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        lambda *_args, **_kwargs: _observed(_baseline()),
    )
    scope = _scope("late-member")
    first = _request("first", scope=scope)
    second = _request(
        "second",
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/second-late.mp4",
        ),
        scope=scope,
    )
    results = []
    owner = MediaObservationOwner(max_workers=2)
    subscription = owner.subscribe_batch(_batch(first, second), results.append)

    deadline = Event()
    while not results:
        assert deadline.wait(0.01) is False
    final = results[0]
    assert final.lifecycle is MediaObservationLifecycle.READY
    assert final.revision == 1
    assert owner.batch_revision == 1
    assert owner._batches == {}

    owner._on_batch_member(subscription.subscription_id, final.members[0])

    assert results == [final]
    assert owner.batch_revision == 1
    assert owner._batches == {}
    owner.close()


@pytest.mark.parametrize(
    ("mode", "workers"),
    [
        (CadenceProbeMode.FULL_SCAN, 1),
        (CadenceProbeMode.FULL_SCAN, 2),
        (CadenceProbeMode.NONE, 2),
    ],
)
def test_close_releases_batches_work_subscribers_and_continuations(
    monkeypatch: pytest.MonkeyPatch,
    mode: CadenceProbeMode,
    workers: int,
) -> None:
    started = Event()
    release = Event()
    finished = Event()
    results = []

    def observe_until_release(*_args, **_kwargs):
        started.set()
        release.wait(2.0)
        finished.set()
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe_until_release)
    owner = MediaObservationOwner(max_workers=workers)
    request = replace(_request("close-release"), cadence_probe_mode=mode)
    owner.subscribe_batch(_batch(request), results.append)
    assert started.wait(1.0)

    owner.close()
    assert results[0].lifecycle is MediaObservationLifecycle.CLOSED
    assert owner._batches == {}
    assert owner._subscribers == {}
    assert owner._works == {}
    assert owner.active_batch_count == 0
    assert owner.active_subscription_count == 0

    release.set()
    assert finished.wait(1.0)
    assert len(results) == 1


@pytest.mark.parametrize(
    ("observation", "expected_lifecycle"),
    [
        (_observed(_baseline()), MediaObservationLifecycle.READY),
        (
            AssetUnresolvedMedia(
                _request("immediate").asset_id,
                _request("immediate").location,
                MediaObservationOutcome.FAILED,
                MediaObservationReason.MEDIA_PROBE_FAILED,
            ),
            MediaObservationLifecycle.FAILED,
        ),
    ],
)
def test_immediate_completion_runs_batch_continuation_outside_owner_lock(
    monkeypatch: pytest.MonkeyPatch,
    observation: object,
    expected_lifecycle: MediaObservationLifecycle,
) -> None:
    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        lambda *_args, **_kwargs: observation,
    )
    executor = _ImmediatelyCompletedExecutor(observation)
    monkeypatch.setattr(
        owner_module,
        "ThreadPoolExecutor",
        lambda **_kwargs: executor,
    )
    owner = MediaObservationOwner(max_workers=1)
    results: list[MediaObservationBatchDelivery] = []
    entered = Event()

    def callback(delivery: MediaObservationBatchDelivery) -> None:
        _assert_owner_lock_acquirable(owner)
        results.append(delivery)
        entered.set()

    subscription = owner.subscribe_batch(_batch(_request("immediate")), callback)
    assert entered.wait(2.0)

    assert len(results) == 1
    delivery = results[0]
    assert delivery.lifecycle is expected_lifecycle
    assert delivery.revision == 1
    assert owner.batch_revision == 1
    _assert_terminal_released(owner, subscription, expected_pending_subscriptions=0)
    owner.close()


def _submit_and_wait(owner, batch, *, timeout: float = 5.0):
    results: list[MediaObservationBatchDelivery] = []
    subscription = owner.subscribe_batch(batch, results.append)
    deadline = Event()
    while not results:
        assert not deadline.wait(timeout / 500 or 0.01), "delivery timed out"
    _assert_terminal_released(owner, subscription)
    return results[0]


def test_unchanged_file_reuses_the_retained_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[object] = []

    def observe(*args, **_kwargs):
        calls.append(args[1])
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    monkeypatch.setattr(
        owner_module,
        "_retained_observation_is_current",
        lambda observation, request: True,
    )
    owner = MediaObservationOwner(max_workers=1)
    try:
        first = _submit_and_wait(owner, _batch(_request("first")))
        assert first.lifecycle is MediaObservationLifecycle.READY
        assert len(calls) == 1
        assert owner.retained_observation_count == 1
        assert owner.physical_scan_count == 1

        second = _submit_and_wait(
            owner,
            _batch(_request("second", scope=_scope("second"))),
        )
        assert second.lifecycle is MediaObservationLifecycle.READY
        # Retained reuse never joins a consumer to an earlier subscriber; the
        # delivery is retargeted to this Asset identity and still runs on the
        # owner's bounded worker through the normal acceptance path.
        assert second.members[0].result.asset_id == "asset-second"
        assert second.members[0].evidence_id != first.members[0].evidence_id
        assert len(calls) == 1
        assert owner.retained_observation_hits == 1
        assert owner.physical_scan_count == 1
    finally:
        owner.close()


def test_changed_file_revision_drops_the_retained_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    current = True

    def observe(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    monkeypatch.setattr(
        owner_module,
        "_retained_observation_is_current",
        lambda observation, request: current,
    )
    owner = MediaObservationOwner(max_workers=1)
    try:
        _submit_and_wait(owner, _batch(_request("first")))
        assert calls == 1
        current = False
        delivery = _submit_and_wait(
            owner,
            _batch(_request("second", scope=_scope("second"))),
        )
        assert delivery.lifecycle is MediaObservationLifecycle.READY
        assert calls == 2
        assert owner.retained_observation_misses == 1
        assert owner.retained_observation_count == 1
    finally:
        owner.close()


def test_forced_refresh_never_reuses_or_joins_an_earlier_scan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    started = Event()
    release = Event()

    def observe(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            started.set()
            assert release.wait(2.0)
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    monkeypatch.setattr(
        owner_module,
        "_retained_observation_is_current",
        lambda observation, request: True,
    )
    # One worker and one in-flight scan: an ordinary second subscriber would
    # join it, while a forced request must stay an independent physical work.
    owner = MediaObservationOwner(max_workers=1)
    try:
        normal_results: list[MediaObservationBatchDelivery] = []
        owner.subscribe_batch(_batch(_request("normal")), normal_results.append)
        assert started.wait(2.0)

        forced = replace(
            _request("forced", scope=_scope("forced")),
            force_refresh=True,
        )
        forced_results: list[MediaObservationBatchDelivery] = []
        owner.subscribe_batch(_batch(forced), forced_results.append)
        assert owner.active_work_count == 2
        release.set()

        deadline = Event()
        while not normal_results or not forced_results:
            assert not deadline.wait(2.0), "delivery timed out"
        assert calls == 2
        assert owner.retained_observation_bypasses == 1
        assert normal_results[-1].lifecycle is MediaObservationLifecycle.READY
        assert forced_results[-1].lifecycle is MediaObservationLifecycle.READY
        assert (
            normal_results[-1].members[0].evidence_set_id
            != forced_results[-1].members[0].evidence_set_id
        )
        assert owner.retained_observation_count == 1
    finally:
        release.set()
        owner.close()


def test_retained_observation_capacity_is_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        lambda *_args, **_kwargs: _observed(_baseline()),
    )
    monkeypatch.setattr(
        owner_module,
        "_retained_observation_is_current",
        lambda observation, request: True,
    )
    owner = MediaObservationOwner(
        max_workers=1,
        max_retained_observations=1,
    )
    try:
        _submit_and_wait(owner, _batch(_request("first")))
        target = LocalSemanticMediaTarget(
            (
                MediaPathFlavor.WINDOWS
                if os.name == "nt"
                else MediaPathFlavor.POSIX
            ),
            "C:/project/media/other.mp4"
            if os.name == "nt"
            else "/project/media/other.mp4",
        )
        _submit_and_wait(
            owner,
            _batch(_request("second", target=target, scope=_scope("second"))),
        )
        assert owner.retained_observation_count == 1
        assert owner.retained_observation_capacity == 1
    finally:
        owner.close()


def test_closing_the_owner_drops_retained_observations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        lambda *_args, **_kwargs: _observed(_baseline()),
    )
    owner = MediaObservationOwner(max_workers=1)
    _submit_and_wait(owner, _batch(_request("first")))
    assert owner.retained_observation_count == 1
    owner.close()
    assert owner.retained_observation_count == 0


def test_consecutive_forced_requests_run_independent_physical_scans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every independently initiated Recheck is its own physical scan.

    A second explicit request must not join the forced scan that is still
    running: it gets its own slot and its own evidence set, and cancelling one
    forced request never cancels the other.
    """

    calls: list[object] = []
    gates: dict[int, tuple[Event, Event]] = {}

    def observe(*_args, **_kwargs):
        index = len(calls)
        calls.append(_kwargs.get("cadence_probe_mode"))
        gate = gates.get(index)
        if gate is not None:
            started, release = gate
            started.set()
            assert release.wait(10.0)
        return _observed(_baseline())

    def add_gate(index: int) -> tuple[Event, Event]:
        gate = (Event(), Event())
        gates[index] = gate
        return gate

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    monkeypatch.setattr(
        owner_module,
        "_retained_observation_is_current",
        lambda observation, request: True,
    )
    # Two scan workers plus the reserved interactive slot.
    owner = MediaObservationOwner(max_workers=3)
    try:
        first_gate = add_gate(0)
        first_results: list[MediaObservationBatchDelivery] = []
        second_results: list[MediaObservationBatchDelivery] = []
        first_batch = owner.subscribe_batch(
            _batch(replace(_request("first"), force_refresh=True)),
            first_results.append,
        )
        assert first_gate[0].wait(5.0)
        assert owner.active_work_count == 1

        # The second, independently initiated forced request must run while the
        # first is still blocked instead of joining its slot.
        owner.subscribe_batch(
            _batch(
                replace(
                    _request("second", scope=_scope("second")),
                    force_refresh=True,
                )
            ),
            second_results.append,
        )
        assert owner.active_work_count == 2
        deadline = Event()
        while not second_results:
            assert not deadline.wait(5.0), "second forced scan did not deliver"
        assert len(calls) == 2
        assert first_results == []
        first_work_evidence = owner.observe_batch(first_batch).members[0]
        assert (
            first_work_evidence.lifecycle
            is MediaObservationLifecycle.PENDING
        )
        assert (
            second_results[0].members[0].evidence_set_id
            != first_work_evidence.evidence_set_id
        )

        first_gate[1].set()
        while not first_results:
            assert not deadline.wait(5.0), "first forced scan did not finish"
        assert first_results[0].lifecycle is MediaObservationLifecycle.READY
        assert second_results[0].lifecycle is MediaObservationLifecycle.READY
        # Forced scans never read retained evidence.
        assert owner.retained_observation_bypasses == 2
        assert owner.retained_observation_hits == 0
        assert owner.physical_scan_count == 2

        # Cancelling one forced scan leaves the other one alone.
        third_gate = add_gate(2)
        third_results: list[MediaObservationBatchDelivery] = []
        fourth_results: list[MediaObservationBatchDelivery] = []
        third_batch = owner.subscribe_batch(
            _batch(
                replace(
                    _request("third", scope=_scope("third")),
                    force_refresh=True,
                )
            ),
            third_results.append,
        )
        assert third_gate[0].wait(5.0)
        owner.subscribe_batch(
            _batch(
                replace(
                    _request("fourth", scope=_scope("fourth")),
                    force_refresh=True,
                )
            ),
            fourth_results.append,
        )
        while not fourth_results:
            assert not deadline.wait(5.0), "fourth forced scan did not deliver"
        assert owner.cancel_batch(third_batch)
        assert (
            third_results[-1].lifecycle
            is MediaObservationLifecycle.CANCELLED
        )
        assert fourth_results[0].lifecycle is MediaObservationLifecycle.READY
        third_gate[1].set()
        assert len(calls) == 4
        deadline.wait(0.05)
        assert all(
            delivery.lifecycle is MediaObservationLifecycle.READY
            for delivery in first_results + second_results + fourth_results
        )
        assert (
            third_results[-1].lifecycle
            is MediaObservationLifecycle.CANCELLED
        )

        # Ordinary requests keep their dedupe and retained-reuse semantics.
        normal_calls = len(calls)
        normal = _submit_and_wait(owner, _batch(_request("normal")))
        assert normal.lifecycle is MediaObservationLifecycle.READY
        assert len(calls) == normal_calls
        assert owner.retained_observation_hits == 1
        assert owner.retained_observation_bypasses == 4
        assert owner.active_work_count == 0
    finally:
        for _started, release in gates.values():
            release.set()
        owner.close()


def test_verified_observation_survives_a_process_restart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh owner reuses the persisted record after re-proving the file."""

    media = tmp_path / "source.mp4"
    media.write_bytes(b"media")
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    target = LocalSemanticMediaTarget(flavor, media.as_posix())
    request = _request("first", target=target)
    calls: list[object] = []

    def observe(*args, **_kwargs):
        calls.append(args[1])
        stat_result = media.stat()
        return _observed(
            _baseline(
                file_identity=f"{stat_result.st_dev}:{stat_result.st_ino}",
                size_bytes=stat_result.st_size,
                modified_time_ns=stat_result.st_mtime_ns,
            )
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    cache_directory = tmp_path / "observations"
    first = MediaObservationOwner(
        max_workers=1, disk_cache_directory=cache_directory
    )
    try:
        delivery = _submit_and_wait(first, _batch(request))
        assert delivery.lifecycle is MediaObservationLifecycle.READY
        assert len(calls) == 1
        assert first.physical_scan_count == 1
        assert first.persisted_observation_writes == 1
    finally:
        first.close()

    # A new owner in the same process is the fresh-process case: nothing is
    # retained in memory, only the derived record on disk.
    second = MediaObservationOwner(
        max_workers=1, disk_cache_directory=cache_directory
    )
    try:
        reused = _submit_and_wait(
            second, _batch(replace(request, asset_id="asset-second"))
        )
        assert reused.lifecycle is MediaObservationLifecycle.READY
        assert len(calls) == 1
        assert second.physical_scan_count == 0
        assert second.persisted_observation_hits == 1
        assert reused.members[0].result.asset_id == "asset-second"
    finally:
        second.close()


def test_changed_file_revision_rescans_instead_of_trusting_the_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "source.mp4"
    media.write_bytes(b"media")
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    request = _request(
        "first", target=LocalSemanticMediaTarget(flavor, media.as_posix())
    )
    calls: list[object] = []

    def observe(*args, **_kwargs):
        calls.append(args[1])
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    cache_directory = tmp_path / "observations"
    owner = MediaObservationOwner(
        max_workers=1, disk_cache_directory=cache_directory
    )
    try:
        _submit_and_wait(owner, _batch(request))
        assert len(calls) == 1
        # Same path, different bytes: the cached record must not be reused.
        media.write_bytes(b"media-changed")
        fresh = MediaObservationOwner(
            max_workers=1, disk_cache_directory=cache_directory
        )
        try:
            delivery = _submit_and_wait(fresh, _batch(request))
            assert delivery.lifecycle is MediaObservationLifecycle.READY
            assert len(calls) == 2
            assert fresh.physical_scan_count == 1
            assert fresh.persisted_observation_hits == 0
        finally:
            fresh.close()
    finally:
        owner.close()


def test_forced_refresh_never_uses_the_persisted_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "source.mp4"
    media.write_bytes(b"media")
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    request = _request(
        "first", target=LocalSemanticMediaTarget(flavor, media.as_posix())
    )
    calls: list[object] = []

    def observe(*args, **_kwargs):
        calls.append(args[1])
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    cache_directory = tmp_path / "observations"
    owner = MediaObservationOwner(
        max_workers=1, disk_cache_directory=cache_directory
    )
    try:
        _submit_and_wait(owner, _batch(request))
        forced = MediaObservationOwner(
            max_workers=1, disk_cache_directory=cache_directory
        )
        try:
            delivery = _submit_and_wait(
                forced,
                _batch(replace(request, force_refresh=True)),
            )
            assert delivery.lifecycle is MediaObservationLifecycle.READY
            assert len(calls) == 2
            assert forced.persisted_observation_hits == 0
            assert forced.physical_scan_count == 1
        finally:
            forced.close()
    finally:
        owner.close()


def test_disabled_disk_cache_scans_every_time(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[object] = []

    def observe(*args, **_kwargs):
        calls.append(args[1])
        return _observed(_baseline())

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    for _index in range(2):
        owner = MediaObservationOwner(max_workers=1)
        try:
            _submit_and_wait(owner, _batch(_request("first")))
        finally:
            owner.close()
    assert len(calls) == 2
