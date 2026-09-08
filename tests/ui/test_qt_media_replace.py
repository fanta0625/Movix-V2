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
            raise AssertionError("timed out waiting for Media Replace state")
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


def test_changed_media_panel_exposes_independent_replace_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QToolButton

    from movix.media import AssetObservedMedia
    from movix.ui.qt import WorkspaceWindow
    import movix.media.observation_owner as observation_owner
    from tests.preflight.expected_media_support import expected_media_baseline

    baseline = expected_media_baseline()
    changed = replace(
        baseline,
        file_identity="inode:changed",
        modified_time_ns=baseline.modified_time_ns + 1,
    )
    original = tmp_path / "original.mov"
    original.write_bytes(b"original")
    asset = _asset("asset-replace-panel", original, baseline)
    source = _project_file(tmp_path / "replace-panel.movix", asset)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            changed,
        )

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        panel = runtime.media_panel_runtime.panel
        _wait_until(lambda: panel.projections[0].status_token == "changed")
        replace_button = panel.findChild(
            QToolButton,
            "movix-media-panel-replace",
        )
        assert replace_button is not None and replace_button.isEnabled()
        intents: list[tuple[object, str]] = []
        monkeypatch.setattr(
            window,
            "_replace_media",
            lambda owned_runtime, asset_id: intents.append(
                (owned_runtime, asset_id)
            ),
        )
        replace_button.click()
        assert intents == [(runtime, asset.id)]
    finally:
        _dispose(window)


def test_replace_review_requires_fresh_second_confirmation_for_same_path_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_replace import MediaReplaceReviewDialog
    import movix.media.observation_owner as observation_owner
    from tests.preflight.expected_media_support import expected_media_baseline

    baseline = expected_media_baseline()
    changed = replace(
        baseline,
        file_identity="inode:changed-same-path",
        modified_time_ns=baseline.modified_time_ns + 1,
    )
    original = tmp_path / "same-path.mov"
    original.write_bytes(b"changed")
    asset = _asset("asset-replace-dialog", original, baseline)
    source = _project_file(tmp_path / "replace-dialog.movix", asset)
    calls = 0

    def observe(asset_id, _target, *, location, **_kwargs):
        nonlocal calls
        calls += 1
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, changed)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(source) is not None
    try:
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        dialog = MediaReplaceReviewDialog(
            project=project,
            asset=project.assets[0],
            session=session,
            scope=_scope(session, target, project),
            observation_owner=window.workspace.media_observation_owner,
            parent=window,
        )
        dialog.show()
        dialog._candidate_target = project.assets[0].semantic_media_target
        dialog._candidate_location.setText(
            project.assets[0].semantic_media_target.normalized_absolute_path
        )
        dialog._begin_check(confirm_after_check=False)
        _wait_until(lambda: dialog._confirm.isEnabled())
        assert calls >= 1
        assert "Compatible" in dialog._compatibility.text()
        assert "Preview" in dialog._impact.text()
        dialog._confirm.click()
        _wait_until(lambda: dialog.result() != 0)
        assert calls >= 2
        assert dialog.confirmation is not None
        assert dialog.result() == 1
        dialog.reject()
    finally:
        _dispose(window)


def test_replace_review_cancel_discards_late_owner_delivery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_replace import MediaReplaceReviewDialog
    import movix.media.observation_owner as observation_owner
    from tests.preflight.expected_media_support import expected_media_baseline

    baseline = expected_media_baseline()
    original = tmp_path / "original.mov"
    candidate = tmp_path / "candidate.mov"
    original.write_bytes(b"original")
    candidate.write_bytes(b"candidate")
    asset = _asset("asset-replace-cancel", original, baseline)
    source = _project_file(tmp_path / "replace-cancel.movix", asset)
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
        dialog = MediaReplaceReviewDialog(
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
        dialog.reject()
        release.set()
        _app().processEvents()
        time.sleep(0.05)
        _app().processEvents()
        assert dialog.confirmation is None
    finally:
        release.set()
        _dispose(window)


def test_formal_replace_commits_and_refreshes_panel_preview_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import (
        MediaReplaceConfirmation,
        evaluate_media_replace_candidate,
    )
    from movix.core import LocalSemanticMediaTarget, Time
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
    changed = replace(
        baseline,
        file_identity="inode:formal-replacement",
        modified_time_ns=baseline.modified_time_ns + 4,
        physical_streams=(
            replace(
                baseline.physical_streams[0],
                duration=Time.seconds(2),
            ),
        ),
    )
    original = tmp_path / "formal-original.mov"
    candidate_path = tmp_path / "formal-candidate.mov"
    original.write_bytes(b"original")
    candidate_path.write_bytes(b"candidate")
    asset = _asset("asset-formal-replace", original, baseline)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(asset_id, location, changed)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    source = _project_file(tmp_path / "formal-replace.movix", asset)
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
        delivery = media_delivery(
            current_asset,
            AssetObservedMedia(current_asset.id, location, changed),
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
        check = evaluate_media_replace_candidate(
            project,
            asset_id=current_asset.id,
            candidate_target=candidate,
            delivery=media_batch((delivery,)),
            expected_scope=_scope(session, target, project),
        )
        assert check.accepted
        confirmation = MediaReplaceConfirmation(check, "formal-replace")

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
            "MediaReplaceReviewDialog",
            _FakeReviewDialog,
        )
        result = window._replace_media(runtime, current_asset.id)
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
        assert runtime.export_runtime is not None
        assert runtime.export_runtime._project_revision == tab.project_revision
    finally:
        _dispose(window)


def test_media_replace_zh_catalogue_has_product_strings() -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(
        application=_app(),
        _locale_name="zh_CN",
    )
    try:
        assert QCoreApplication.translate(
            "MediaReplaceReviewDialog", "Replace Media"
        ) == "替换媒体"
        assert QCoreApplication.translate(
            "MediaReplaceReviewDialog", "Confirm Replace"
        ) == "确认替换"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Replace selected media content"
        ) == "替换所选媒体内容"
    finally:
        owner.close()
