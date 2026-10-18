"""Stale transition admission deliveries never commit or dirty the Project."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from movix.app._transition_admission import (
    TransitionHandleDelivery,
    TransitionHandleLifecycle,
    TransitionHandleSubscription,
    transition_handle_samples,
)
from movix.editing import ProjectEditRequest, ProjectEditStatus, ReplaceMediaAssetEdit
from movix.media import MediaObservationBatchSubscription
from tests.preflight.expected_media_support import expected_media_baseline
from tests.ui.test_transition_edit_semantic import (
    _open, _real_cut_project, _session, _write,
)


def _begin_admission(
    driver: object, window: object, monkeypatch: object,
) -> list[tuple[object, object]]:
    captured: list[tuple[object, object]] = []
    owner = window.workspace.transition_handle_owner

    def submit(request: object, continuation: object):
        subscription = TransitionHandleSubscription(
            f"late-handle-{len(captured)}", request,
        )
        captured.append((subscription, continuation))
        return subscription

    monkeypatch.setattr(owner, "submit", submit)
    driver.timeline().select_clip("clip-0")
    driver.open_transition_inspection()
    driver.set_transition_inspection(alignment_index=0, duration_frames=5)
    driver.click_transition_apply()
    driver.wait_for(
        lambda: bool(captured),
        description="fresh observation to reach background handle verification",
        timeout_ms=15_000,
    )
    return captured


def _ready(delivery_pair: tuple[object, object]) -> TransitionHandleDelivery:
    subscription, _callback = delivery_pair
    request = subscription.request
    return TransitionHandleDelivery(
        subscription.subscription_id,
        request,
        TransitionHandleLifecycle.READY,
        samples=transition_handle_samples(request.project, request.transition),
    )


def test_stale_observation_delivery_is_discarded_without_side_effects(
    qt_application: object, tmp_path: Path, monkeypatch: object,
) -> None:
    pytest.importorskip("av")
    from movix.ui.qt import WorkspaceWindow

    project = _real_cut_project()
    path = _write(tmp_path / "stale-observation.movix", project)
    window = WorkspaceWindow()
    pending = []
    try:
        driver = _open(window, qt_application, path)
        owner = window.workspace.media_observation_owner
        session = _session(window)
        before = session.observe()
        driver.timeline().select_clip("clip-0")
        driver.open_transition_inspection()
        driver.set_transition_inspection(alignment_index=0, duration_frames=5)

        def subscribe(request: object, continuation: object):
            subscription = MediaObservationBatchSubscription(
                f"delayed-transition-{len(pending)}", request,
            )
            pending.append((subscription, continuation))
            return subscription

        monkeypatch.setattr(owner, "subscribe_batch", subscribe)
        driver.click_transition_apply()
        subscription, callback = pending[-1]
        assert "Verifying" in driver.transition_media_status()

        # A different selection invalidates the pending observation delivery.
        driver.timeline().select_clip("clip-1")
        callback(None)
        driver.process_events()
        after = session.observe()
        assert after.state == before.state
        assert after.editing == before.editing
        assert after.project.timeline.transitions == ()
    finally:
        window.deleteLater()
        qt_application.processEvents()


def test_late_handle_delivery_after_cancel_never_commits(
    qt_application: object, tmp_path: Path, monkeypatch: object,
) -> None:
    pytest.importorskip("av")
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "late-handle.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        before = session.observe()
        captured = _begin_admission(driver, window, monkeypatch)
        driver.check_transition_media(cancel=True)
        _callback = captured[0][1]
        _callback(_ready(captured[0]))
        driver.process_events()
        after = session.observe()
        assert after.state == before.state
        assert after.editing == before.editing
        assert after.project.timeline.transitions == ()
    finally:
        window.deleteLater()
        qt_application.processEvents()


def test_media_replacement_invalidates_pending_handle_delivery(
    qt_application: object, tmp_path: Path, monkeypatch: object,
) -> None:
    pytest.importorskip("av")
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "replace-handle.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        before = session.observe()
        captured = _begin_admission(driver, window, monkeypatch)
        asset = session.observe().project.get_asset("camera")
        stat = Path(
            asset.semantic_media_target.normalized_absolute_path
        ).stat()
        replacement = replace(
            expected_media_baseline(),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        )
        replaced = session.editing.execute(ProjectEditRequest(
            session.observe().editing.version,
            (ReplaceMediaAssetEdit(
                asset.id,
                asset.semantic_media_target,
                asset.streams,
                replacement,
            ),),
            "Replace Camera Media",
        ))
        assert replaced.status is ProjectEditStatus.COMMITTED
        assert session.observe().state.project_revision == (
            before.state.project_revision + 1
        )
        replaced_observation = session.observe()
        callback = captured[0][1]
        callback(_ready(captured[0]))
        driver.process_events()
        after = session.observe()
        assert after.state == replaced_observation.state
        assert after.editing == replaced_observation.editing
        assert after.project.timeline.transitions == ()
    finally:
        window.deleteLater()
        qt_application.processEvents()
