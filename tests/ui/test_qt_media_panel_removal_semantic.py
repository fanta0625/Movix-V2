"""Semantic Qt tests for the formal Media Panel Asset removal closure.

Covers the P1 ``OPEN-015`` boundary end-to-end through the real Workspace: a
uniform-grid card selection opens the formal "Remove from Project" entry, the
modal review shows the complete-Project reference projection, confirmation
commits exactly one Project transaction, a referenced Asset is rejected and
located in the Timeline, and cancellation, keyboard focus, late deliveries,
Source Monitor cleanup and multi-tab isolation keep every non-target state
untouched.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from movix.core import Time, TimeRange, TrackKind, VideoStream
from movix.core._clip import Clip, ClipCompositing, VideoElement
from movix.core import Project
from movix.ui.qt import WorkspaceWindow

from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_media_panel_grid import (
    _app,
    _baseline_with_video,
    _media_asset,
    _wait_until,
)


pytest.importorskip("PySide6")


def _project_with_reference(
    path: Path,
    *,
    assets: tuple[Any, ...],
    referenced_asset_id: str | None,
    clip_id: str = "clip-used",
) -> Path:
    from tests.core.support import make_empty_project

    project = make_empty_project(
        name=path.stem, project_id=f"project-{path.stem}"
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
    if referenced_asset_id is not None:
        editor = project.edit_timeline(project.timeline.id)
        editor.add_track(
            track_id="v1", name="V1", kind=TrackKind.MEDIA
        )
        referenced = next(
            asset
            for asset in project.assets
            if asset.id == referenced_asset_id
        )
        stream = next(
            value
            for value in referenced.streams
            if isinstance(value, VideoStream)
        )
        range_value = TimeRange(Time.zero(), Time.seconds(1))
        editor.insert_clip(
            "v1",
            Clip(
                id=clip_id,
                name=clip_id,
                timeline_range=range_value,
                elements=(
                    VideoElement(
                        f"{clip_id}-video",
                        referenced.id,
                        stream.id,
                        range_value,
                        range_value,
                    ),
                ),
                primary_element_id=f"{clip_id}-video",
                compositing=ClipCompositing(),
            ),
        )
    project.save_json(path)
    return path


def _stub_observation(
    monkeypatch: pytest.MonkeyPatch, assets: tuple[Any, ...]
) -> None:
    from movix.media import AssetObservedMedia
    import movix.media.observation_owner as observation_owner

    by_path = {
        asset.semantic_media_target.normalized_absolute_path: asset
        for asset in assets
    }

    def observe(_operation_id, target, *, location, **_kwargs):
        asset = by_path[target.normalized_absolute_path]
        return AssetObservedMedia(
            asset.id,
            location,
            asset.expected_media_baseline,
        )

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)


def _open_window(path: Path) -> WorkspaceWindow:
    window = WorkspaceWindow()
    window.resize(1_600, 900)
    window.show()
    assert window.open_project(path) is not None
    return window


def _driver(window: WorkspaceWindow) -> WorkspaceDriver:
    driver = WorkspaceDriver(window, application=_app())
    driver.process_events()
    return driver


def _install_driving_dialog(
    monkeypatch: pytest.MonkeyPatch,
    action: str,
) -> list[Any]:
    """Replace the dialog with a subclass driving its real controls."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from movix.ui.qt import product_shell

    real_dialog = product_shell.MediaAssetRemovalDialog
    created: list[Any] = []

    class _DrivingDialog(real_dialog):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            created.append(self)

        def exec(self) -> int:
            self.show()
            _app().processEvents()
            button = {
                "confirm": self._confirm,
                "cancel": self._cancel,
                "locate": self._locate,
            }[action]
            if button.isEnabled():
                QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            _app().processEvents()
            return self.result()

    monkeypatch.setattr(
        product_shell, "MediaAssetRemovalDialog", _DrivingDialog
    )
    return created


def _assets(tmp_path: Path) -> tuple[Any, Any, Path, Path]:
    free_media = tmp_path / "free.mov"
    used_media = tmp_path / "used.mov"
    free_media.write_bytes(b"free-media")
    used_media.write_bytes(b"used-media")
    free = _media_asset(
        "asset-free",
        free_media,
        baseline=_baseline_with_video(coded_width=1_920, coded_height=1_080),
        name="Free Camera",
    )
    used = _media_asset(
        "asset-used",
        used_media,
        baseline=_baseline_with_video(coded_width=1_280, coded_height=720),
        name="Used Camera",
    )
    return free, used, free_media, used_media


def _session(window: WorkspaceWindow):
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


@pytest.mark.parametrize("via_keyboard", [False, True])
def test_remove_unreferenced_asset_confirm_undo_and_disk_file_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    via_keyboard: bool,
) -> None:
    free, used, free_media, used_media = _assets(tmp_path)
    source = _project_with_reference(
        tmp_path / "removal.movix",
        assets=(free, used),
        referenced_asset_id="asset-used",
    )
    _stub_observation(monkeypatch, (free, used))
    window = _open_window(source)
    try:
        driver = _driver(window)
        media = driver.media_panel()
        driver.wait_for(
            lambda: len(media.root.projections) == 2,
            description="two Media Panel Assets",
        )
        created = _install_driving_dialog(monkeypatch, "confirm")
        media.select_asset("asset-free")
        assert media.remove_action_enabled()
        if via_keyboard:
            media.press_delete_on_selection()
        else:
            media.click_remove_from_project()
        _wait_until(lambda: bool(created))
        assert created[0]._check.accepted
        assert created[0].locate_requested is False

        session = _session(window)
        _wait_until(
            lambda: tuple(
                asset.id for asset in session.observe().project.assets
            )
            == ("asset-used",)
        )
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().state.is_dirty
        # Only the Project registration changed; the media bytes are intact.
        assert free_media.read_bytes() == b"free-media"
        assert used_media.read_bytes() == b"used-media"
        driver.wait_for(
            lambda: all(
                projection.asset_id != "asset-free"
                for projection in media.root.projections
            )
            and len(media.root.projections) == 1,
            description="removed Asset card gone from the Media Panel",
        )

        driver.timeline().click_undo()
        driver.wait_for(
            lambda: tuple(
                asset.id for asset in session.observe().project.assets
            )
            == ("asset-free", "asset-used"),
            description="Undo restores the exact Asset collection",
        )
        assert free_media.read_bytes() == b"free-media"
        driver.wait_for(
            lambda: len(media.root.projections) == 2,
            description="Undo restores both Media Panel cards",
        )
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_referenced_asset_is_refused_and_located_in_the_timeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free, used, _free_media, used_media = _assets(tmp_path)
    source = _project_with_reference(
        tmp_path / "referenced.movix",
        assets=(free, used),
        referenced_asset_id="asset-used",
    )
    _stub_observation(monkeypatch, (free, used))
    window = _open_window(source)
    try:
        driver = _driver(window)
        media = driver.media_panel()
        timeline = driver.timeline()
        driver.wait_for(
            lambda: len(media.root.projections) == 2,
            description="two Media Panel Assets",
        )
        session = _session(window)
        before = session.observe()
        created = _install_driving_dialog(monkeypatch, "locate")
        media.select_asset("asset-used")
        media.click_remove_from_project()
        _wait_until(lambda: bool(created))
        assert created[0]._check.accepted is False
        assert created[0].locate_clip_ids == ("clip-used",)
        assert "Used Camera" in created[0]._check.asset_name

        after = session.observe()
        assert after.project.assets == before.project.assets
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert after.state == before.state
        assert used_media.read_bytes() == b"used-media"
        driver.wait_for(
            lambda: timeline.root._selected_clip_ids == ("clip-used",),
            description="Timeline selection locates the referencing Clip",
        )
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_cancelled_removal_leaves_project_history_and_selection_untouched(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free, used, _free_media, _used_media = _assets(tmp_path)
    source = _project_with_reference(
        tmp_path / "cancel.movix",
        assets=(free, used),
        referenced_asset_id="asset-used",
    )
    _stub_observation(monkeypatch, (free, used))
    window = _open_window(source)
    try:
        driver = _driver(window)
        media = driver.media_panel()
        driver.wait_for(
            lambda: len(media.root.projections) == 2,
            description="two Media Panel Assets",
        )
        session = _session(window)
        before = session.observe()
        created = _install_driving_dialog(monkeypatch, "cancel")
        media.select_asset("asset-free")
        media.click_remove_from_project()
        _wait_until(lambda: bool(created))
        after = session.observe()
        assert after.project.assets == before.project.assets
        assert after.state == before.state
        assert after.editing == before.editing
        assert len(media.root.projections) == 2
        assert media.root.asset_view.asset_ids() == (
            "asset-free",
            "asset-used",
        )
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_late_observation_after_removal_does_not_revive_the_card(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free, used, _free_media, _used_media = _assets(tmp_path)
    source = _project_with_reference(
        tmp_path / "late.movix",
        assets=(free, used),
        referenced_asset_id="asset-used",
    )
    _stub_observation(monkeypatch, (free, used))
    window = WorkspaceWindow()
    window.resize(1_600, 900)
    window.show()
    try:
        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        # Hold every owner delivery (initial observation and the post-removal
        # refresh) so the test controls exactly when stale evidence returns.
        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)
        assert window.open_project(source) is not None
        driver = _driver(window)
        media = driver.media_panel()
        _wait_until(lambda: bool(held))
        session = _session(window)
        created = _install_driving_dialog(monkeypatch, "confirm")
        media.select_asset("asset-free")
        media.click_remove_from_project()
        _wait_until(lambda: bool(created))
        _wait_until(
            lambda: tuple(
                asset.id for asset in session.observe().project.assets
            )
            == ("asset-used",)
        )

        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        # Neither the stale delivery for the removed Asset nor the fresh
        # delivery for the surviving Asset revives a removed card or creates a
        # second history entry.
        assert all(
            projection.asset_id != "asset-free"
            for projection in media.root.projections
        )
        assert tuple(
            asset.id for asset in session.observe().project.assets
        ) == ("asset-used",)
        assert session.observe().editing.history.entry_count == 1
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_removal_clears_an_active_source_monitor_asset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free, used, _free_media, _used_media = _assets(tmp_path)
    source = _project_with_reference(
        tmp_path / "source.movix",
        assets=(free, used),
        referenced_asset_id="asset-used",
    )
    _stub_observation(monkeypatch, (free, used))
    window = _open_window(source)
    try:
        driver = _driver(window)
        media = driver.media_panel()
        driver.wait_for(
            lambda: len(media.root.projections) == 2,
            description="two Media Panel Assets",
        )
        runtime = window._current_runtime()
        assert runtime is not None and runtime.source_runtime is not None
        media.double_click_asset("asset-free")
        _wait_until(
            lambda: runtime.source_runtime.current_asset is not None
            and runtime.source_runtime.current_asset.id == "asset-free"
        )
        created = _install_driving_dialog(monkeypatch, "confirm")
        media.select_asset("asset-free")
        media.click_remove_from_project()
        _wait_until(lambda: bool(created))
        _wait_until(lambda: runtime.source_runtime.current_asset is None)
        assert runtime.source_runtime.current_stream is None
        assert runtime.source_runtime.coordinator is None
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_removal_is_isolated_per_tab(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    free_a, used_a, _free_a, _used_a = _assets(tmp_path)
    source_a = _project_with_reference(
        tmp_path / "tab-a.movix",
        assets=(free_a, used_a),
        referenced_asset_id="asset-used",
    )
    free_b_media = tmp_path / "free-b.mov"
    free_b_media.write_bytes(b"free-b")
    free_b = _media_asset(
        "asset-free-b",
        free_b_media,
        baseline=_baseline_with_video(coded_width=1_920, coded_height=1_080),
        name="Free B",
    )
    source_b = _project_with_reference(
        tmp_path / "tab-b.movix",
        assets=(free_b,),
        referenced_asset_id=None,
    )
    _stub_observation(monkeypatch, (free_a, used_a, free_b))
    window = _open_window(source_a)
    try:
        driver = _driver(window)
        assert window.open_project(source_b) is not None
        driver.process_events()
        media = driver.media_panel()
        driver.wait_for(
            lambda: len(media.root.projections) == 1,
            description="active tab B Asset",
        )
        session_b = _session(window)
        before_b = session_b.observe()
        created = _install_driving_dialog(monkeypatch, "confirm")
        media.select_asset("asset-free-b")
        media.click_remove_from_project()
        _wait_until(lambda: bool(created))
        _wait_until(
            lambda: tuple(
                asset.id for asset in session_b.observe().project.assets
            )
            == ()
        )

        driver.select_tab(0)
        driver.process_events()
        tab_a = window.workspace.observe().tabs[0]
        session_a = window._workspace.get_project_session(
            tab_id=tab_a.tab_id,
            session_id=tab_a.session_id,
        )
        assert tuple(
            asset.id for asset in session_a.observe().project.assets
        ) == ("asset-free", "asset-used")
        assert session_a.observe().editing.history.entry_count == 0
        assert before_b.project.assets[0].id == "asset-free-b"
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_media_asset_removal_dialog_reference_projection_and_confirm_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QLabel

    from movix.app import evaluate_media_asset_removal
    from movix.ui.qt._workspace_media_removal import MediaAssetRemovalDialog

    free, used, _free_media, _used_media = _assets(tmp_path)
    source = _project_with_reference(
        tmp_path / "dialog.movix",
        assets=(free, used),
        referenced_asset_id="asset-used",
    )
    _stub_observation(monkeypatch, (free, used))
    window = _open_window(source)
    try:
        session = _session(window)
        project = session.observe().project
        free_asset = next(
            asset for asset in project.assets if asset.id == "asset-free"
        )
        used_asset = next(
            asset for asset in project.assets if asset.id == "asset-used"
        )

        free_check = evaluate_media_asset_removal(
            project, asset_id="asset-free"
        )
        free_dialog = MediaAssetRemovalDialog(
            check=free_check,
            asset=free_asset,
            parent=window,
        )
        try:
            assert free_dialog._confirm.isEnabled()
            assert free_dialog._locate.isEnabled() is False
            notice = free_dialog.findChild(
                QLabel, "movix-media-removal-notice"
            )
            assert notice is not None
            assert notice.text() == free_dialog.tr("Unchanged")
        finally:
            free_dialog.deleteLater()

        used_check = evaluate_media_asset_removal(
            project, asset_id="asset-used"
        )
        used_dialog = MediaAssetRemovalDialog(
            check=used_check,
            asset=used_asset,
            parent=window,
        )
        try:
            assert used_dialog._confirm.isEnabled() is False
            assert used_dialog._locate.isEnabled() is True
            references = used_dialog.findChild(
                QLabel, "movix-media-removal-references"
            )
            assert references is not None
            assert "clip-used" in references.text()
        finally:
            used_dialog.deleteLater()
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()
