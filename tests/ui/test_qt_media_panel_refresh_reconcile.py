"""Media Panel refresh reconciliation: only media-fact changes re-observe.

A Project revision change alone must keep the accepted observation, the
representative thumbnail artifact and the in-flight request; adding, removing
or changing an Asset's media facts must still re-establish acceptance.
"""

from __future__ import annotations

import importlib.util
from types import SimpleNamespace
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _asset(asset_id: str, path: Path, *, baseline):
    from movix.core import (
        ContainerStreamBinding,
        FrameRate,
        StreamKind,
        Time,
    )

    return _asset_parts(
        asset_id,
        path,
        baseline=baseline,
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        frame_rate=FrameRate(25),
        duration=Time.seconds(1),
    )


def _asset_parts(
    asset_id: str,
    path: Path,
    *,
    baseline,
    binding,
    frame_rate,
    duration,
):
    from movix.core import (
        Asset,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        Time,
        VideoStream,
    )

    return Asset(
        id=asset_id,
        name=asset_id,
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(path.resolve()).replace("\\", "/"),
        ),
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=duration,
                frame_rate=frame_rate,
                binding=binding,
                presentation_offset=Time.zero(),
            ),
        ),
        confirmed_stream_ids=(f"{asset_id}-video",),
    )


def _project_with(assets):
    from tests.core.support import make_empty_project

    project = make_empty_project(
        name="reconcile",
        project_id="reconcile-project",
    )
    for asset in assets:
        project.add_asset(
            asset_id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            expected_media_baseline=asset.expected_media_baseline,
            streams=asset.streams,
            confirmed_stream_ids=asset.confirmed_stream_ids,
        )
    return project


class _FakeSession:
    def __init__(self, project, project_revision: int) -> None:
        self.context = SimpleNamespace(
            session_id="session-1",
            source_context_id="source-1",
            source_context_revision=0,
        )
        self.set_project(project, project_revision)

    def set_project(self, project, project_revision: int) -> None:
        self._project = project
        self.state = SimpleNamespace(
            session_id="session-1",
            project_id=project.id,
            project_revision=project_revision,
        )

    def _observe_source_context(self):
        return self.context

    def observe(self):
        return SimpleNamespace(project=self._project, state=self.state)


def _make_runtime(project, session, application):
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QWidget
    from movix.media import MediaObservationOwner, RepresentativeThumbnailOwner
    from movix.ui.qt._workspace_media_panel import (
        _WorkspaceMediaPanelRuntime,
    )

    parent = QWidget()
    observation_owner = MediaObservationOwner(max_workers=2)
    thumbnail_owner = RepresentativeThumbnailOwner()
    runtime = _WorkspaceMediaPanelRuntime(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
        project=project,
        project_revision=0,
        session=session,
        observation_owner=observation_owner,
        import_action=QAction(parent),
        parent=parent,
        thumbnail_owner=thumbnail_owner,
    )
    return runtime, parent, observation_owner, thumbnail_owner


def _wait_until(predicate, *, timeout_seconds: float = 5.0) -> None:
    import time

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    deadline = time.monotonic() + timeout_seconds
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for panel reconciliation")
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()


def _observed_baseline():
    from tests.preflight.expected_media_support import (
        expected_media_baseline,
    )

    return expected_media_baseline()


def _observe_patch(monkeypatch: pytest.MonkeyPatch, baseline) -> None:
    from movix.media import AssetObservedMedia
    import movix.media.observation_owner as owner_module

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(owner_module, "observe_media_target", observe)


def test_revision_only_refresh_keeps_accepted_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    baseline = _observed_baseline()
    _observe_patch(monkeypatch, baseline)
    a_path = tmp_path / "a.mov"
    b_path = tmp_path / "b.mov"
    a_path.write_bytes(b"a")
    b_path.write_bytes(b"b")
    project = _project_with(
        (
            _asset("asset-a", a_path, baseline=baseline),
            _asset("asset-b", b_path, baseline=baseline),
        )
    )
    session = _FakeSession(project, 0)
    runtime, parent, observation_owner, thumbnail_owner = _make_runtime(
        project,
        session,
        application,
    )
    try:
        _wait_until(
            lambda: set(runtime._observed_results) == {"asset-a", "asset-b"}
        )
        observed_before = dict(runtime._observed_results)

        # A revision-only change (for example a Timeline move).
        session.set_project(project, 1)
        runtime.refresh_project(project, 1)

        assert runtime._checking_asset_ids == set()
        assert set(runtime._observed_results) == {"asset-a", "asset-b"}
        assert runtime._observed_results["asset-a"] is observed_before[
            "asset-a"
        ]
        assert runtime._observed_results["asset-b"] is observed_before[
            "asset-b"
        ]
        assert runtime._last_plan is not None
        assert runtime._last_plan.scope.project_revision == 1
    finally:
        runtime.close()
        parent.deleteLater()
        thumbnail_owner.close()
        observation_owner.close()


def test_changed_media_facts_reobserve_only_that_asset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QApplication
    from movix.core import (
        ContainerStreamBinding,
        FrameRate,
        StreamKind,
        Time,
    )

    application = QApplication.instance()
    assert application is not None
    baseline = _observed_baseline()
    _observe_patch(monkeypatch, baseline)
    a_path = tmp_path / "a.mov"
    b_path = tmp_path / "b.mov"
    a_path.write_bytes(b"a")
    b_path.write_bytes(b"b")
    project = _project_with(
        (
            _asset("asset-a", a_path, baseline=baseline),
            _asset("asset-b", b_path, baseline=baseline),
        )
    )
    session = _FakeSession(project, 0)
    runtime, parent, observation_owner, thumbnail_owner = _make_runtime(
        project,
        session,
        application,
    )
    try:
        _wait_until(
            lambda: set(runtime._observed_results) == {"asset-a", "asset-b"}
        )

        # Reselect-like change: asset-a's binding moves to another stream.
        changed_a = _asset_parts(
            "asset-a",
            a_path,
            baseline=baseline,
            binding=ContainerStreamBinding(1, StreamKind.VIDEO, 12),
            frame_rate=FrameRate(25),
            duration=Time.seconds(1),
        )
        changed_project = _project_with(
            (changed_a, _asset("asset-b", b_path, baseline=baseline))
        )
        session.set_project(changed_project, 1)
        runtime.refresh_project(changed_project, 1)

        # Only the changed Asset re-observes; the untouched one keeps its
        # accepted evidence and is never re-checked.
        assert "asset-a" in runtime._checking_asset_ids
        assert "asset-b" not in runtime._checking_asset_ids
        assert "asset-a" not in runtime._observed_results
    finally:
        runtime.close()
        parent.deleteLater()
        thumbnail_owner.close()
        observation_owner.close()


def test_removed_asset_is_dropped_from_observation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    baseline = _observed_baseline()
    _observe_patch(monkeypatch, baseline)
    a_path = tmp_path / "a.mov"
    b_path = tmp_path / "b.mov"
    a_path.write_bytes(b"a")
    b_path.write_bytes(b"b")
    project = _project_with(
        (
            _asset("asset-a", a_path, baseline=baseline),
            _asset("asset-b", b_path, baseline=baseline),
        )
    )
    session = _FakeSession(project, 0)
    runtime, parent, observation_owner, thumbnail_owner = _make_runtime(
        project,
        session,
        application,
    )
    try:
        _wait_until(
            lambda: set(runtime._observed_results) == {"asset-a", "asset-b"}
        )

        remaining = _project_with(
            (_asset("asset-b", b_path, baseline=baseline),)
        )
        session.set_project(remaining, 1)
        runtime.refresh_project(remaining, 1)

        assert set(runtime._observed_results) == {"asset-b"}
        assert "asset-a" not in runtime._checking_asset_ids
        assert {
            projection.asset_id for projection in runtime.panel.projections
        } == {"asset-b"}
    finally:
        runtime.close()
        parent.deleteLater()
        thumbnail_owner.close()
        observation_owner.close()



class _BlockingObservation:
    """Block the re-check observation, then answer with a chosen outcome."""

    def __init__(self, baseline, *, block_after: int) -> None:
        from threading import Event

        self.baseline = baseline
        self.block_after = block_after
        self.calls = 0
        self.started = Event()
        self.release = Event()
        self.outcome = "ready"

    def __call__(self, asset_id, _target, *, location, **kwargs):
        self.calls += 1
        if self.calls > self.block_after:
            self.started.set()
            cancel_event = kwargs.get("cancel_event")
            while (
                not (cancel_event is not None and cancel_event.is_set())
                and not self.release.is_set()
            ):
                self.release.wait(0.01)
        return self._result(asset_id, location)

    def _result(self, asset_id, location):
        from dataclasses import replace
        from movix.media import (
            AssetObservedMedia,
            AssetUnavailableMedia,
            MediaObservationOutcome,
            MediaObservationReason,
        )

        if self.calls <= self.block_after or self.outcome == "ready":
            return AssetObservedMedia(asset_id, location, self.baseline)
        if self.outcome == "changed":
            return AssetObservedMedia(
                asset_id,
                location,
                replace(
                    self.baseline,
                    modified_time_ns=self.baseline.modified_time_ns + 1,
                ),
            )
        if self.outcome == "offline":
            return AssetUnavailableMedia(
                asset_id,
                location,
                MediaObservationOutcome.OFFLINE,
                MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST,
            )
        if self.outcome == "failure":
            raise RuntimeError("observation failed")
        raise AssertionError(f"unknown outcome {self.outcome!r}")


def _reconcile_fixture(tmp_path, monkeypatch, *, block_after: int):
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    baseline = _observed_baseline()
    controller = _BlockingObservation(baseline, block_after=block_after)
    import movix.media.observation_owner as owner_module

    monkeypatch.setattr(owner_module, "observe_media_target", controller)
    a_path = tmp_path / "a.mov"
    b_path = tmp_path / "b.mov"
    a_path.write_bytes(b"a")
    b_path.write_bytes(b"b")
    project = _project_with(
        (
            _asset("asset-a", a_path, baseline=baseline),
            _asset("asset-b", b_path, baseline=baseline),
        )
    )
    session = _FakeSession(project, 0)
    runtime, parent, observation_owner, thumbnail_owner = _make_runtime(
        project,
        session,
        application,
    )
    return (
        runtime,
        parent,
        observation_owner,
        thumbnail_owner,
        session,
        project,
        controller,
    )


def _close_reconcile_fixture(
    runtime,
    parent,
    observation_owner,
    thumbnail_owner,
):
    runtime.close()
    parent.deleteLater()
    thumbnail_owner.close()
    observation_owner.close()


def _asset_gates(runtime, asset_id: str):
    return [
        gate
        for gate in runtime._gates.values()
        if gate.plan.asset_ids[0] == asset_id
    ]


def _prepare_blocked_recheck(runtime, controller):
    _wait_until(
        lambda: set(runtime._observed_results) == {"asset-a", "asset-b"}
    )
    runtime.select_asset("asset-a")
    runtime.recheck_selected("asset-a")
    assert controller.started.wait(5)
    assert runtime._checking_asset_ids == {"asset-a"}


def test_revision_refresh_during_blocked_recheck_keeps_checking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _reconcile_fixture(tmp_path, monkeypatch, block_after=2)
    (
        runtime,
        parent,
        observation_owner,
        thumbnail_owner,
        session,
        project,
        controller,
    ) = fixture
    try:
        _prepare_blocked_recheck(runtime, controller)
        kept_b = runtime._observed_results["asset-b"]

        # A revision-only change (Move/Undo) must not treat the retained
        # evidence as "finished": the re-check stays in flight and must be
        # re-subscribed under the current scope.
        session.set_project(project, 1)
        runtime.refresh_project(project, 1)

        assert runtime._checking_asset_ids == {"asset-a"}
        assert runtime._last_plan is not None
        assert runtime._last_plan.scope.project_revision == 1
        gates = _asset_gates(runtime, "asset-a")
        assert gates
        assert all(gate.plan.scope.project_revision == 1 for gate in gates)
        assert all(gate.generation == runtime._generation for gate in gates)
        # The untouched Asset is still kept, not re-checked.
        assert runtime._observed_results["asset-b"] is kept_b
        assert "asset-b" not in runtime._checking_asset_ids

        controller.release.set()
        _wait_until(lambda: "asset-a" not in runtime._checking_asset_ids)
        assert "asset-a" in runtime._observed_results
        assert _asset_gates(runtime, "asset-a") == []
        assert [
            subscription
            for subscription in runtime._subscriptions.values()
            if subscription.request.requests[0].asset_id == "asset-a"
        ] == []
        rows = {
            projection.asset_id: projection
            for projection in runtime.panel.projections
        }
        assert rows["asset-a"].status_token == "match"
    finally:
        _close_reconcile_fixture(
            runtime, parent, observation_owner, thumbnail_owner
        )


def test_blocked_recheck_changed_result_clears_checking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _reconcile_fixture(tmp_path, monkeypatch, block_after=2)
    (
        runtime,
        parent,
        observation_owner,
        thumbnail_owner,
        session,
        project,
        controller,
    ) = fixture
    try:
        _prepare_blocked_recheck(runtime, controller)
        controller.outcome = "changed"

        session.set_project(project, 1)
        runtime.refresh_project(project, 1)
        assert runtime._checking_asset_ids == {"asset-a"}

        controller.release.set()
        _wait_until(lambda: "asset-a" not in runtime._checking_asset_ids)
        rows = {
            projection.asset_id: projection
            for projection in runtime.panel.projections
        }
        assert rows["asset-a"].status_token == "changed"
        assert _asset_gates(runtime, "asset-a") == []
    finally:
        _close_reconcile_fixture(
            runtime, parent, observation_owner, thumbnail_owner
        )


def test_blocked_recheck_offline_result_clears_checking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _reconcile_fixture(tmp_path, monkeypatch, block_after=2)
    (
        runtime,
        parent,
        observation_owner,
        thumbnail_owner,
        session,
        project,
        controller,
    ) = fixture
    try:
        _prepare_blocked_recheck(runtime, controller)
        controller.outcome = "offline"

        session.set_project(project, 1)
        runtime.refresh_project(project, 1)
        assert runtime._checking_asset_ids == {"asset-a"}

        controller.release.set()
        _wait_until(lambda: "asset-a" not in runtime._checking_asset_ids)
        rows = {
            projection.asset_id: projection
            for projection in runtime.panel.projections
        }
        assert rows["asset-a"].status_token == "offline"
        assert _asset_gates(runtime, "asset-a") == []
    finally:
        _close_reconcile_fixture(
            runtime, parent, observation_owner, thumbnail_owner
        )


def test_blocked_recheck_worker_failure_clears_checking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _reconcile_fixture(tmp_path, monkeypatch, block_after=2)
    (
        runtime,
        parent,
        observation_owner,
        thumbnail_owner,
        session,
        project,
        controller,
    ) = fixture
    try:
        _prepare_blocked_recheck(runtime, controller)
        controller.outcome = "failure"

        session.set_project(project, 1)
        runtime.refresh_project(project, 1)
        assert runtime._checking_asset_ids == {"asset-a"}

        controller.release.set()
        _wait_until(lambda: "asset-a" not in runtime._checking_asset_ids)
        rows = {
            projection.asset_id: projection
            for projection in runtime.panel.projections
        }
        assert rows["asset-a"].status_token != "checking"
        assert rows["asset-a"].status_token != "match"
        assert _asset_gates(runtime, "asset-a") == []
    finally:
        _close_reconcile_fixture(
            runtime, parent, observation_owner, thumbnail_owner
        )
