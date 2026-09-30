from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from threading import Event
import importlib.util
import time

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
    application = _app()
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Stream Reselect state")
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()


def _dispose(window) -> None:
    window.hide()
    window.deleteLater()
    _app().processEvents()


def _baseline():
    from movix.core import ExpectedMediaBaseline, PhysicalStreamSignature
    from movix.core import StreamKind, Time
    from tests.preflight.expected_media_support import expected_media_baseline

    original = expected_media_baseline()
    audio = PhysicalStreamSignature(
        1,
        12,
        StreamKind.AUDIO,
        Fraction(1, 48_000),
        Time.zero(),
        Time.zero(),
        Time.seconds(1),
        None,
        None,
        None,
        None,
        None,
        None,
        48_000,
    )
    return replace(
        original,
        physical_streams=(original.physical_streams[0], audio),
    )


def _asset(
    media_path: Path,
    *,
    video_binding=None,
    audio_binding=None,
):
    from movix.core import (
        Asset,
        AudioStream,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        Time,
        VideoStream,
    )

    return Asset(
        id="asset-reselect-ui",
        name="Reselect UI Asset",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(media_path.resolve()).replace("\\", "/"),
        ),
        expected_media_baseline=_baseline(),
        streams=(
            VideoStream(
                "video-1",
                duration=Time.seconds(1),
                binding=video_binding,
            ),
            AudioStream(
                "audio-1",
                duration=Time.seconds(1),
                sample_rate=48_000,
                binding=audio_binding,
            ),
        ),
        confirmed_stream_ids=("video-1",),
    )


def _project_file(path: Path, asset) -> Path:
    from tests.core.support import make_empty_project

    project = make_empty_project(name=path.stem, project_id="project-reselect-ui")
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


def _delivery(window, asset, target, session):
    from movix.media import (
        AssetObservedMedia,
        MediaLocationObservation,
        MediaUriKind,
    )
    from tests.preflight.expected_media_support import media_batch, media_delivery

    project = session.observe().project
    scope = _scope(session, target, project)
    location = MediaLocationObservation(
        asset.semantic_media_target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        asset.semantic_media_target.resolved_location_key,
    )
    member = media_delivery(
        asset,
        AssetObservedMedia(asset.id, location, _baseline()),
        tab_id=target.tab_id,
        session_id=target.session_id,
        runtime_id=target.runtime_id,
        runtime_generation=target.runtime_generation,
        project_id=project.id,
        project_revision=scope.project_revision,
        source_context_id=scope.source_context_id,
        source_context_revision=scope.source_context_revision,
    )
    return media_batch((member,))


def test_media_panel_exposes_independent_reselect_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QToolButton
    from movix.ui.qt import WorkspaceWindow
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "unbound.mov"
    media_path.write_bytes(b"media")
    asset = _asset(media_path)

    def observe(asset_id, _target, *, location, **_kwargs):
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, _baseline())

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(_project_file(tmp_path / "panel.movix", asset))
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        panel = runtime.media_panel_runtime.panel
        _wait_until(lambda: panel.projections[0].status_token == "unbound")
        button = panel.findChild(
            QToolButton,
            "movix-media-panel-reselect-streams",
        )
        assert button is not None and button.isEnabled()
        intents: list[tuple[object, str]] = []
        monkeypatch.setattr(
            window,
            "_reselect_media_streams",
            lambda owned_runtime, asset_id: intents.append(
                (owned_runtime, asset_id)
            ),
        )
        button.click()
        assert intents == [(runtime, asset.id)]
    finally:
        _dispose(window)


def test_reselect_dialog_requires_explicit_mapping_and_second_fresh_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_reselect import (
        MediaStreamReselectReviewDialog,
    )
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "dialog.mov"
    media_path.write_bytes(b"media")
    asset = _asset(media_path)
    calls = 0

    def observe(asset_id, _target, *, location, **_kwargs):
        nonlocal calls
        calls += 1
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, _baseline())

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(_project_file(tmp_path / "dialog.movix", asset))
    try:
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        dialog = MediaStreamReselectReviewDialog(
            project=project,
            asset=project.assets[0],
            session=session,
            scope=_scope(session, target, project),
            observation_owner=window.workspace.media_observation_owner,
            parent=window,
        )
        dialog.show()
        _wait_until(lambda: dialog._review.isEnabled())
        assert all(combo.currentData() is None for combo in dialog._combos.values())
        assert dialog._confirmed_boxes["video-1"].isChecked()
        assert not dialog._confirmed_boxes["audio-1"].isChecked()
        assert "global #0" in dialog._candidate_summary.text()
        assert "global #1" in dialog._candidate_summary.text()

        dialog._combos["video-1"].setCurrentIndex(
            dialog._combos["video-1"].findData(0)
        )
        dialog._combos["audio-1"].setCurrentIndex(
            dialog._combos["audio-1"].findData(1)
        )
        dialog._confirmed_boxes["video-1"].setChecked(True)
        dialog._review.click()
        _wait_until(lambda: dialog._confirm.isEnabled())
        assert "Preview" in dialog._impact.text()
        dialog._confirm.click()
        _wait_until(lambda: dialog.result() != 0)
        assert calls >= 3
        assert dialog.confirmation is not None
        assert dialog.confirmation.check.confirmed_stream_ids == ("video-1",)
        assert dialog.result() == 1
        dialog.reject()
    finally:
        _dispose(window)


def test_reselect_dialog_prefills_only_matching_current_bindings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_reselect import (
        MediaStreamReselectReviewDialog,
    )
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "prefill.mov"
    media_path.write_bytes(b"media")
    asset = _asset(
        media_path,
        video_binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        audio_binding=ContainerStreamBinding(1, StreamKind.AUDIO, 99),
    )

    def observe(asset_id, _target, *, location, **_kwargs):
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, _baseline())

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(_project_file(tmp_path / "prefill.movix", asset))
    try:
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        dialog = MediaStreamReselectReviewDialog(
            project=project,
            asset=project.assets[0],
            session=session,
            scope=_scope(session, target, project),
            observation_owner=window.workspace.media_observation_owner,
            parent=window,
        )
        dialog.show()
        _wait_until(lambda: dialog._review.isEnabled())
        assert dialog._combos["video-1"].currentData() == 0
        assert dialog._combos["audio-1"].currentData() is None
        assert dialog._confirmed_boxes["video-1"].isChecked()
        assert not dialog._confirmed_boxes["audio-1"].isChecked()
        assert not dialog._confirm.isEnabled()

        dialog._combos["audio-1"].setCurrentIndex(
            dialog._combos["audio-1"].findData(1)
        )
        dialog._review.click()
        _wait_until(lambda: dialog._confirm.isEnabled())
        dialog._confirm.click()
        _wait_until(lambda: dialog.result() != 0)
        assert dialog.confirmation is not None
        assert dialog.confirmation.check.accepted
        assert dialog._combos["audio-1"].currentData() == 1
        dialog.reject()
    finally:
        _dispose(window)


def test_reselect_dialog_does_not_reuse_changed_physical_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_reselect import (
        MediaStreamReselectReviewDialog,
    )
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "changed.mov"
    media_path.write_bytes(b"media")
    asset = _asset(
        media_path,
        video_binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        audio_binding=ContainerStreamBinding(1, StreamKind.AUDIO, 12),
    )
    calls = 0

    def observe(asset_id, _target, *, location, **_kwargs):
        from movix.media import AssetObservedMedia

        nonlocal calls
        calls += 1
        baseline = _baseline()
        if calls >= 3:
            baseline = replace(
                baseline,
                physical_streams=(
                    replace(
                        baseline.physical_streams[0], format_stream_id=77
                    ),
                    baseline.physical_streams[1],
                ),
            )
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(_project_file(tmp_path / "changed.movix", asset))
    try:
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        dialog = MediaStreamReselectReviewDialog(
            project=project,
            asset=project.assets[0],
            session=session,
            scope=_scope(session, target, project),
            observation_owner=window.workspace.media_observation_owner,
            parent=window,
        )
        dialog.show()
        _wait_until(lambda: dialog._review.isEnabled())
        assert dialog._combos["video-1"].currentData() == 0
        assert dialog._combos["audio-1"].currentData() == 1
        assert dialog._confirm.isEnabled()
        dialog._confirm.click()
        _wait_until(lambda: calls >= 3 and dialog._review.isEnabled())
        assert dialog._combos["video-1"].currentData() is None
        assert dialog._combos["audio-1"].currentData() == 1
        assert dialog.confirmation is None
        assert not dialog._confirm.isEnabled()
        dialog.reject()
    finally:
        _dispose(window)


@pytest.mark.parametrize("close_dialog", (False, True), ids=("cancel", "close"))
def test_reselect_dialog_cancel_or_close_discards_late_owner_delivery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    close_dialog: bool,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_media_reselect import (
        MediaStreamReselectReviewDialog,
    )
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "cancel.mov"
    media_path.write_bytes(b"media")
    asset = _asset(media_path)
    started = Event()
    release = Event()
    calls = 0

    def observe(asset_id, _target, *, location, **_kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            started.set()
            assert release.wait(5)
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, _baseline())

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(_project_file(tmp_path / "cancel.movix", asset))
    try:
        _wait_until(lambda: calls >= 1)
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        dialog = MediaStreamReselectReviewDialog(
            project=project,
            asset=project.assets[0],
            session=session,
            scope=_scope(session, target, project),
            observation_owner=window.workspace.media_observation_owner,
            parent=window,
        )
        dialog.show()
        _wait_until(started.is_set)
        if close_dialog:
            dialog.close()
        else:
            dialog.reject()
        release.set()
        _app().processEvents()
        time.sleep(0.05)
        _app().processEvents()
        assert dialog.confirmation is None
        assert dialog.result() == 0
    finally:
        release.set()
        _dispose(window)


def test_formal_reselect_commits_and_refreshes_panel_preview_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import (
        MediaStreamReselectConfirmation,
        MediaStreamSelection,
        evaluate_media_stream_reselect_candidate,
    )
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import product_shell
    from tests.preflight.expected_media_support import media_batch
    import movix.media.observation_owner as observation_owner

    media_path = tmp_path / "formal.mov"
    media_path.write_bytes(b"media")
    asset = _asset(media_path)

    def observe(asset_id, _target, *, location, **_kwargs):
        from movix.media import AssetObservedMedia

        return AssetObservedMedia(asset_id, location, _baseline())

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    window = WorkspaceWindow()
    assert window.open_project(_project_file(tmp_path / "formal.movix", asset))
    try:
        runtime = window._current_runtime()
        assert runtime is not None
        _wait_until(
            lambda: runtime.media_panel_runtime.panel.projections
            and runtime.media_panel_runtime.panel.projections[0].status_token
            == "unbound"
        )
        target = window._command_router.snapshot().current_target
        assert target is not None
        session = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        )
        project = session.observe().project
        current_asset = project.assets[0]
        delivery = _delivery(window, current_asset, target, session)
        check = evaluate_media_stream_reselect_candidate(
            project,
            asset_id=current_asset.id,
            stream_selections=(
                MediaStreamSelection("video-1", 0),
                MediaStreamSelection("audio-1", 1),
            ),
            confirmed_stream_ids=("video-1",),
            delivery=delivery,
            expected_scope=_scope(session, target, project),
        )
        assert check.accepted
        confirmation = MediaStreamReselectConfirmation(check, "formal-reselect")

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
            "MediaStreamReselectReviewDialog",
            _FakeReviewDialog,
        )
        result = window._reselect_media_streams(runtime, current_asset.id)
        assert result is not None
        assert result.project_edit_result is not None
        assert result.project_edit_result.status.value == "committed"
        _wait_until(
            lambda: runtime.project_revision
            == window.workspace.observe().tabs[0].project_revision
        )
        assert runtime.preview_runtime is not None
        assert runtime.preview_runtime._project_revision == runtime.project_revision
        assert runtime.export_runtime is not None
        assert runtime.export_runtime._project_revision == runtime.project_revision
        assert runtime.media_panel_runtime.plan is not None
        assert runtime.media_panel_runtime.plan.scope.project_revision == (
            runtime.project_revision
        )
    finally:
        _dispose(window)


def test_reselect_zh_catalogue_has_product_strings() -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(application=_app(), _locale_name="zh_CN")
    try:
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Reselect Streams…"
        ) == "重新选择流…"
        assert QCoreApplication.translate(
            "MediaStreamReselectReviewDialog", "Confirm Stream Reselect"
        ) == "确认重新选择流"
        assert QCoreApplication.translate(
            "MediaStreamReselectReviewDialog",
            "Current bindings are shown only when fresh evidence matches.",
        ) == "仅在新鲜证据匹配时预选当前绑定。"
        assert QCoreApplication.translate(
            "MediaStreamReselectReviewDialog", "Physical candidates"
        ) == "物理候选流"
        assert QCoreApplication.translate(
            "MediaStreamReselectReviewDialog",
            "the current media changed; use Replace Media",
        ) == "当前媒体已发生变化；请使用“替换媒体”"
    finally:
        owner.close()
