from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import importlib.util
import time
from threading import Event

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    return application


def _wait_until(predicate, *, timeout_seconds: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Media Relink state")
        _app().processEvents()
        time.sleep(0.005)
    _app().processEvents()


def _asset(asset_id: str, media_path: Path, baseline):
    from movix.core import (
        Asset,
        ContainerStreamBinding,
        FrameRate,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        VideoStream,
    )

    target = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS,
        str(media_path.resolve()).replace("\\", "/"),
    )
    return Asset(
        id=asset_id,
        name="Camera",
        semantic_media_target=target,
        expected_media_baseline=baseline,
        streams=(
            VideoStream(
                id=f"{asset_id}-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
    )


def _project_file(path: Path, asset) -> Path:
    from tests.core.support import make_empty_project

    project = make_empty_project(name=path.stem, project_id=f"project-{path.stem}")
    project.add_asset(
        asset_id=asset.id,
        name=asset.name,
        semantic_media_target=asset.semantic_media_target,
        expected_media_baseline=asset.expected_media_baseline,
        streams=asset.streams,
        confirmed_stream_ids=asset.confirmed_stream_ids,
    )
    project.save_json(path)
    return path


def _scope(session, target, project):
    from movix.media import MediaObservationScope

    context = session._observe_source_context()
    return MediaObservationScope(
        target.tab_id,
        target.session_id,
        target.runtime_id,
        target.runtime_generation,
        project.id,
        session.observe().state.project_revision,
        context.source_context_id,
        context.source_context_revision,
    )


def _dispose(window) -> None:
    window.hide()
    window.deleteLater()
    _app().processEvents()


def test_media_panel_relink_entry_and_fresh_confirmation_rejects_changed_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QSizePolicy, QToolButton

    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_relink import MediaRelinkReviewDialog
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    original = tmp_path / "original.mov"
    candidate = tmp_path / "candidate.mov"
    original.write_bytes(b"original")
    candidate.write_bytes(b"candidate")
    asset = _asset("asset-relink-ui", original, baseline)
    source = _project_file(tmp_path / "relink-ui.movix", asset)
    candidate_target = asset.semantic_media_target.__class__(
        asset.semantic_media_target.path_flavor,
        str(candidate.resolve()).replace("\\", "/"),
    )
    candidate_calls = 0

    def observe(asset_id, _target, *, location, **_kwargs):
        nonlocal candidate_calls
        if location.requested_uri == candidate_target.normalized_absolute_path:
            candidate_calls += 1
            signature = (
                baseline
                if candidate_calls == 1
                else replace(baseline, modified_time_ns=baseline.modified_time_ns + 1)
            )
        else:
            signature = baseline
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, signature)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        panel_runtime = runtime.media_panel_runtime
        panel = panel_runtime.panel
        _wait_until(lambda: panel.projections[0].status_token == "match")
        relink_button = panel.findChild(
            QToolButton,
            "movix-media-panel-relink",
        )
        assert relink_button is not None and relink_button.isEnabled()
        intents: list[tuple[object, str]] = []
        monkeypatch.setattr(
            window,
            "_relink_media",
            lambda owned_runtime, asset_id: intents.append(
                (owned_runtime, asset_id)
            ),
        )
        relink_button.click()
        assert intents == [(runtime, asset.id)]

        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        dialog = MediaRelinkReviewDialog(
            project=project,
            asset=project.assets[0],
            session=session,
            scope=_scope(session, target, project),
            observation_owner=window.workspace.media_observation_owner,
            parent=window,
        )
        assert dialog.minimumSize().toTuple() == (560, 340)
        assert dialog.size().toTuple() == (720, 420)
        for label in (
            dialog._heading,
            dialog._old_location,
            dialog._candidate_location,
            dialog._compatibility,
            dialog._references,
        ):
            assert label.sizePolicy().verticalPolicy() is (
                QSizePolicy.Policy.Maximum
            )
        dialog.show()
        dialog._candidate_target = candidate_target
        dialog._candidate_location.setText(
            candidate_target.normalized_absolute_path
        )
        dialog._begin_check(confirm_after_check=False)
        _wait_until(lambda: dialog._confirm.isEnabled())
        assert candidate_calls == 1
        assert "Compatible" in dialog._compatibility.text()
        assert original.name in dialog._old_location.text()
        assert candidate.name in dialog._candidate_location.text()

        dialog._confirm.click()
        _wait_until(
            lambda: candidate_calls == 2
            and "rejected" in dialog._compatibility.text().lower()
        )
        assert not dialog._confirm.isEnabled()
        assert dialog.confirmation is None
        assert "rejected" in dialog._compatibility.text().lower()
        dialog.reject()
    finally:
        _dispose(window)


def test_media_relink_cancel_discards_late_owner_delivery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_relink import MediaRelinkReviewDialog
    from tests.preflight.expected_media_support import expected_media_baseline
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    original = tmp_path / "original.mov"
    candidate = tmp_path / "candidate.mov"
    original.write_bytes(b"original")
    candidate.write_bytes(b"candidate")
    asset = _asset("asset-relink-cancel", original, baseline)
    source = _project_file(tmp_path / "relink-cancel.movix", asset)
    started = Event()
    release = Event()

    def observe(asset_id, _target, *, location, cancel_event=None, **_kwargs):
        if location.requested_uri.endswith("candidate.mov"):
            started.set()
            assert release.wait(5)
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    try:
        _wait_until(lambda: window._current_runtime() is not None)
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        candidate_target = project.assets[0].semantic_media_target.__class__(
            project.assets[0].semantic_media_target.path_flavor,
            str(candidate.resolve()).replace("\\", "/"),
        )
        dialog = MediaRelinkReviewDialog(
            project=project,
            asset=project.assets[0],
            session=session,
            scope=_scope(session, target, project),
            observation_owner=window.workspace.media_observation_owner,
            parent=window,
        )
        dialog.show()
        dialog._candidate_target = candidate_target
        dialog._begin_check(confirm_after_check=False)
        _wait_until(started.is_set)
        assert dialog._choose.isEnabled()
        dialog.reject()
        release.set()
        _app().processEvents()
        time.sleep(0.05)
        _app().processEvents()
        assert dialog.confirmation is None
    finally:
        release.set()
        _dispose(window)


def test_formal_workspace_relink_entry_commits_and_refreshes_consumers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import (
        MediaRelinkConfirmation,
        evaluate_media_relink_candidate,
    )
    from movix.core import LocalSemanticMediaTarget
    from movix.media import AssetObservedMedia, MediaLocationObservation, MediaUriKind
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import product_shell
    from tests.preflight.expected_media_support import (
        expected_media_baseline,
        media_batch,
        media_delivery,
    )
    import movix.media.observation_owner as observation_owner

    baseline = expected_media_baseline()
    original = tmp_path / "formal-original.mov"
    candidate_path = tmp_path / "formal-candidate.mov"
    original.write_bytes(b"original")
    candidate_path.write_bytes(b"candidate")
    asset = _asset("asset-formal-relink", original, baseline)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    source = _project_file(tmp_path / "formal-relink.movix", asset)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        current_asset = project.assets[0]
        candidate = LocalSemanticMediaTarget(
            current_asset.semantic_media_target.path_flavor,
            str(candidate_path.resolve()).replace("\\", "/"),
        )
        location = MediaLocationObservation(
            candidate.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            candidate.resolved_location_key,
        )
        context = session._observe_source_context()
        observation = AssetObservedMedia(
            current_asset.id,
            location,
            baseline,
        )
        delivery = media_delivery(
            current_asset,
            observation,
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
            project_id=project.id,
            project_revision=session.observe().state.project_revision,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
            target=candidate,
        )
        batch = media_batch((delivery,))
        check = evaluate_media_relink_candidate(
            project,
            asset_id=current_asset.id,
            candidate_target=candidate,
            delivery=batch,
            expected_scope=_scope(session, target, project),
        )
        assert check.accepted
        confirmation = MediaRelinkConfirmation(check, "formal-relink")

        class _FakeReviewDialog:
            def __init__(self, **kwargs) -> None:
                assert kwargs["asset"].id == current_asset.id
                self.confirmation = confirmation

            def exec(self):
                from PySide6.QtWidgets import QDialog

                return QDialog.DialogCode.Accepted

            def deleteLater(self) -> None:
                return None

        monkeypatch.setattr(
            product_shell,
            "MediaRelinkReviewDialog",
            _FakeReviewDialog,
        )
        result = window._relink_media(runtime, current_asset.id)
        assert result is not None
        assert result.status.value == "executed"
        assert result.project_edit_result is not None
        assert result.project_edit_result.status.value == "committed"
        _wait_until(
            lambda: runtime.media_panel_runtime.plan is not None
            and runtime.media_panel_runtime.plan.request.requests[0].target
            == candidate
        )
        tab = window.workspace.observe().tabs[0]
        assert runtime.project_revision == tab.project_revision
        assert runtime.preview_runtime is not None
        assert runtime.preview_runtime._project_revision == tab.project_revision
    finally:
        _dispose(window)


def test_media_relink_zh_catalogue_has_product_strings() -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(
        application=_app(),
        _locale_name="zh_CN",
    )
    try:
        assert QCoreApplication.translate(
            "MediaRelinkReviewDialog", "Relink Media"
        ) == "重链接媒体"
        assert QCoreApplication.translate(
            "MediaRelinkReviewDialog", "Confirm Relink"
        ) == "确认重链接"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Relink selected media"
        ) == "重链接所选媒体"
    finally:
        owner.close()
