"""Semantic Qt closure for controlled media bins and Asset metadata.

Every user action below goes through the real Workspace controls: the Media
Panel bin scope selector, its New/Rename/Delete entries, the explicit Move to
Bin menu, the Asset Info dialog and the card grid selection. Bin identity,
hierarchy, promotion policy, metadata overrides and the save/reopen result are
read back from the committed Project through the real Workspace session.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from movix.ui.qt import WorkspaceWindow

from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_media_panel_grid import (
    _app,
    _asset_project,
    _baseline_with_video,
    _media_asset,
    _wait_until,
)


pytest.importorskip("PySide6")


def _stub_observation(monkeypatch: pytest.MonkeyPatch, assets: tuple[Any, ...]) -> None:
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


def _assets(tmp_path: Path) -> tuple[Any, ...]:
    baseline = _baseline_with_video(coded_width=1_920, coded_height=1_080)
    values = []
    for asset_id, name in (
        ("asset-drone", "Drone Pass"),
        ("asset-interview", "Interview"),
        ("asset-music", "Music Bed"),
    ):
        path = tmp_path / f"{asset_id}.mov"
        path.write_bytes(asset_id.encode("utf-8"))
        values.append(
            _media_asset(asset_id, path, baseline=baseline, name=name)
        )
    return tuple(values)


def _open_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from movix.app import MediaFavoritesOwner

    assets = _assets(tmp_path)
    _stub_observation(monkeypatch, assets)
    source = _asset_project(tmp_path / "bins.movix", assets=assets)
    # Favorites are user state stored outside the Project; a per-test file keeps
    # one test's star from leaking into the next run of the same test name.
    window = WorkspaceWindow(
        _media_favorites=MediaFavoritesOwner(tmp_path / "favorites.json")
    )
    window.resize(1_600, 900)
    window.show()
    assert window.open_project(source) is not None
    driver = WorkspaceDriver(window, application=_app())
    driver.process_events()
    media = driver.media_panel()
    driver.wait_for(
        lambda: len(media.root.projections) == len(assets),
        description="three Media Panel assets",
    )
    return window, driver, media, source, assets


def _session(window: WorkspaceWindow):
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _project(window: WorkspaceWindow):
    return _session(window).observe().project


def _install_name_dialog(
    monkeypatch: pytest.MonkeyPatch,
    *,
    name: str | None,
    before_accept: Any = None,
) -> list[Any]:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    import movix.ui.qt.product_shell as product_shell

    real = product_shell.MediaBinNameDialog
    created: list[Any] = []

    class _DrivingDialog(real):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            created.append(self)

        def exec(self) -> int:
            self.show()
            _app().processEvents()
            if before_accept is not None:
                before_accept()
                _app().processEvents()
            if name is not None:
                self._name_edit.setText(name)
                QTest.mouseClick(self._accept_button, Qt.MouseButton.LeftButton)
            else:
                self.reject()
            _app().processEvents()
            return self.result()

    monkeypatch.setattr(product_shell, "MediaBinNameDialog", _DrivingDialog)
    return created


def _install_deletion_dialog(
    monkeypatch: pytest.MonkeyPatch,
    *,
    confirm: bool,
    before_confirm: Any = None,
) -> list[Any]:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    import movix.ui.qt.product_shell as product_shell

    real = product_shell.MediaBinDeletionDialog
    created: list[Any] = []

    class _DrivingDialog(real):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            created.append(self)

        def exec(self) -> int:
            self.show()
            _app().processEvents()
            if before_confirm is not None:
                before_confirm()
                _app().processEvents()
            button = self._confirm if confirm else self._cancel
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            _app().processEvents()
            return self.result()

    monkeypatch.setattr(product_shell, "MediaBinDeletionDialog", _DrivingDialog)
    return created


def _install_info_dialog(
    monkeypatch: pytest.MonkeyPatch,
    *,
    display_name: str = "",
    notes: str = "",
    tags: str = "",
    action: str = "save",
    before_accept: Any = None,
) -> list[Any]:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    import movix.ui.qt.product_shell as product_shell

    real = product_shell.MediaAssetInfoDialog
    created: list[Any] = []

    class _DrivingDialog(real):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            created.append(self)

        def exec(self) -> int:
            self.show()
            _app().processEvents()
            if before_accept is not None:
                before_accept()
                _app().processEvents()
            if action == "clear":
                QTest.mouseClick(
                    self._clear_button, Qt.MouseButton.LeftButton
                )
            elif action == "cancel":
                self.reject()
            else:
                self._display_name.setText(display_name)
                self._notes.setPlainText(notes)
                self._tags.setText(tags)
                QTest.mouseClick(self._save, Qt.MouseButton.LeftButton)
            _app().processEvents()
            return self.result()

    monkeypatch.setattr(product_shell, "MediaAssetInfoDialog", _DrivingDialog)
    return created


def _dispose(window: WorkspaceWindow) -> None:
    window.hide()
    window.deleteLater()
    _app().processEvents()


def test_create_bin_move_selection_search_and_undo_redo(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="  Footage  ")
        media.click_create_bin()
        driver.wait_for(
            lambda: "Footage" in " ".join(media.bin_scope_labels()),
            description="new media bin scope",
        )
        project = _project(window)
        assert [value.name for value in project.media_bins] == ["Footage"]
        assert project.media_bins[0].id.startswith("bin-")
        # Creating a bin browses it immediately and shows its own empty state.
        assert media.current_bin_scope_key() == project.media_bins[0].id
        assert media.bin_scope_summary().startswith("Footage")
        assert media.empty_state_visible()

        # Move one asset into the bin through the explicit menu.
        media.select_bin_scope("All assets")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope",
        )
        media.select_asset("asset-drone")
        assert media.move_to_bin_enabled()
        media.click_move_to_bin("Footage")
        bin_id = project.media_bins[0].id
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").media_bin_id
            == bin_id,
            description="asset filed into the new bin",
        )
        media.select_bin_scope("Footage")
        driver.wait_for(
            lambda: media.visible_asset_ids() == ("asset-drone",),
            description="bin scope showing exactly its own asset",
        )
        assert media.bin_scope_summary().startswith("Footage")
        assert "1 assets" in media.bin_scope_summary()
        assert not media.empty_state_visible()

        # Search inside the bin scope combines with the persistent scope.
        media.select_asset("asset-drone")
        media.search_assets("interview")
        assert media.visible_asset_ids() == ()
        assert media.no_results_visible()
        media.clear_search()
        driver.wait_for(
            lambda: media.visible_asset_ids() == ("asset-drone",),
            description="bin scope restored after clearing the search",
        )

        # Unclassified scope shows the two untouched assets.
        media.select_bin_scope("Unclassified")
        driver.wait_for(
            lambda: set(media.visible_asset_ids())
            == {"asset-interview", "asset-music"},
            description="unclassified scope",
        )

        # Undo restores the previous organization and Redo re-applies it.
        session = _session(window)
        assert session.observe().state.is_dirty
        entries = session.observe().editing.history.entry_count
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").media_bin_id
            is None,
            description="Undo restores the unclassified asset",
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").media_bin_id
            == bin_id,
            description="Redo re-files the asset",
        )
        assert session.observe().editing.history.entry_count == entries
    finally:
        _dispose(window)


def test_hierarchy_scope_includes_descendants_and_shows_the_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: "Footage" in " ".join(media.bin_scope_labels()),
            description="parent bin",
        )
        parent_id = _project(window).media_bins[0].id
        media.select_bin_scope("Footage")
        _install_name_dialog(monkeypatch, name="Aerial")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 2,
            description="nested bin",
        )
        nested = next(
            value
            for value in _project(window).media_bins
            if value.id != parent_id
        )
        assert nested.parent_id == parent_id
        assert any(
            label.strip().endswith("Aerial") for label in media.bin_scope_labels()
        )
        # Move the currently selected asset into the nested bin.
        media.select_bin_scope("All assets")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope",
        )
        media.select_asset("asset-drone")
        media.click_move_to_bin("Footage / Aerial")
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").media_bin_id
            == nested.id,
            description="asset filed into the nested bin",
        )
        # Browsing the parent includes the descendant asset and names its bin.
        media.select_bin_scope("Footage")
        driver.wait_for(
            lambda: media.visible_asset_ids() == ("asset-drone",),
            description="parent scope includes descendant contents",
        )
        projection = media.row("asset-drone")
        assert projection.bin_path == "Footage / Aerial"
        assert projection.show_bin_path is True
        assert "Footage / Aerial" in media.asset_tooltip("asset-drone")
    finally:
        _dispose(window)


def test_delete_non_empty_bin_cancel_and_confirm_policy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Parent")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="parent bin",
        )
        parent_id = _project(window).media_bins[0].id
        media.select_bin_scope("Parent")
        _install_name_dialog(monkeypatch, name="Child")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 2,
            description="child bin",
        )
        child_id = next(
            value.id
            for value in _project(window).media_bins
            if value.id != parent_id
        )
        media.select_bin_scope("All assets")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope",
        )
        media.select_asset("asset-drone")
        media.click_move_to_bin("Parent")
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").media_bin_id
            == parent_id,
            description="asset in the parent bin",
        )

        # Cancel: the complete impact is shown, then nothing changes.
        session = _session(window)
        before = session.observe()
        media.select_bin_scope("Parent")
        created = _install_deletion_dialog(monkeypatch, confirm=False)
        media.click_delete_bin()
        _wait_until(lambda: bool(created))
        check = created[0]._check
        assert check.accepted
        assert check.impact is not None
        assert check.impact.child_bin_ids == (child_id,)
        assert check.impact.member_asset_ids == ("asset-drone",)
        after_cancel = session.observe()
        assert after_cancel.state.project_revision == (
            before.state.project_revision
        )
        assert [value.id for value in _project(window).media_bins] == [
            parent_id,
            child_id,
        ]

        # Confirm: contents are promoted and no media/Asset identity is lost.
        created = _install_deletion_dialog(monkeypatch, confirm=True)
        media.click_delete_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin deleted",
        )
        project = _project(window)
        assert [value.id for value in project.media_bins] == [child_id]
        assert project.get_media_bin(child_id).parent_id is None
        assert project.get_asset("asset-drone").media_bin_id is None
        assert [asset.id for asset in project.assets] == [
            "asset-drone",
            "asset-interview",
            "asset-music",
        ]
        assert all(
            path.exists()
            for path in (
                tmp_path / "asset-drone.mov",
                tmp_path / "asset-interview.mov",
                tmp_path / "asset-music.mov",
            )
        )
        # The panel browses a still-valid scope instead of a deleted identity.
        assert media.current_bin_scope_key() == "all"
    finally:
        _dispose(window)


def test_asset_info_overrides_clear_and_survive_save_reopen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        media.select_asset("asset-drone")
        assert media.edit_asset_info_enabled()
        _install_info_dialog(
            monkeypatch,
            display_name="Hero Pass",
            notes="second take",
            tags="drone, b-roll, DRONE",
        )
        media.click_edit_asset_info()
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").display_name
            == "Hero Pass",
            description="display name override committed",
        )
        asset = _project(window).get_asset("asset-drone")
        assert asset.name == "Drone Pass"
        assert asset.user_metadata.notes == "second take"
        assert asset.user_metadata.tags == ("drone", "b-roll")
        # The override is what the panel and the name search present.
        driver.wait_for(
            lambda: media.row("asset-drone").name == "Hero Pass",
            description="card shows the display name",
        )
        media.search_assets("b-roll")
        assert media.visible_asset_ids() == ("asset-drone",)
        media.clear_search()

        assert window.save_current() is not None
        assert not _session(window).observe().state.is_dirty
        reopened = _project(window).load_json(source)
        assert reopened.get_asset("asset-drone").display_name == "Hero Pass"
        assert reopened.get_asset("asset-drone").user_metadata.tags == (
            "drone",
            "b-roll",
        )

        # Clearing restores the imported fact and returns to the original name.
        _install_info_dialog(monkeypatch, action="clear")
        media.click_edit_asset_info()
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").user_metadata.is_empty,
            description="overrides cleared",
        )
        cleared = _project(window).get_asset("asset-drone")
        assert cleared.display_name == "Drone Pass"
        assert cleared.display_name == cleared.name
        driver.wait_for(
            lambda: media.row("asset-drone").name == "Drone Pass",
            description="card shows the imported name again",
        )
    finally:
        _dispose(window)


def test_cancelled_asset_info_and_rejected_values_leave_no_trace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        session = _session(window)
        before = session.observe()
        media.select_asset("asset-drone")
        created = _install_info_dialog(monkeypatch, action="cancel")
        media.click_edit_asset_info()
        _wait_until(lambda: bool(created))
        after = session.observe()
        assert after.state.project_revision == before.state.project_revision
        assert _project(window).get_asset("asset-drone").user_metadata.is_empty
        assert "Asset Info" in created[0].windowTitle()
    finally:
        _dispose(window)


def test_multi_select_batch_move_uses_visible_identities_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created",
        )
        bin_id = _project(window).media_bins[0].id
        media.select_bin_scope("All assets")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope",
        )
        media.select_asset("asset-drone")
        media.ctrl_click_asset("asset-interview")
        assert media.selected_asset_ids() == (
            "asset-drone",
            "asset-interview",
        )
        assert media.move_to_bin_enabled()
        # A search hides one selected asset; the batch must no longer include
        # the hidden identity, so the hidden row can never be moved by mistake.
        media.search_assets("Interview")
        driver.wait_for(
            lambda: media.selected_asset_ids() == ("asset-interview",),
            description="hidden selection removed from the batch",
        )
        media.clear_search()
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope restored",
        )
        media.select_asset("asset-drone")
        media.ctrl_click_asset("asset-music")
        media.click_move_to_bin("Footage")
        driver.wait_for(
            lambda: _project(window).get_asset("asset-music").media_bin_id
            == bin_id,
            description="second batch member moved",
        )
        project = _project(window)
        assert project.get_asset("asset-drone").media_bin_id == bin_id
        assert project.get_asset("asset-interview").media_bin_id is None
    finally:
        _dispose(window)


def test_import_into_the_browsed_bin_is_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import CadenceProbeMode
    from tests.media.support import make_probe
    import movix.ui.qt._workspace_media_import as review_module
    from tests.ui.test_qt_media_import_review import _run_auto_confirmed_import

    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created",
        )
        bin_id = _project(window).media_bins[0].id
        assert media.current_bin_scope_key() == bin_id
        monkeypatch.setattr(
            review_module,
            "probe_local_media",
            lambda *args, **kwargs: make_probe(
                cadence_probe_mode=CadenceProbeMode.FULL_SCAN
            ),
        )
        media_file = tmp_path / "imported.mp4"
        media_file.write_bytes(b"imported-media")
        result = _run_auto_confirmed_import(window, monkeypatch, media_file)
        assert result is not None
        project = _project(window)
        imported = next(
            asset for asset in project.assets if asset.id not in {
                "asset-drone", "asset-interview", "asset-music"
            }
        )
        assert imported.media_bin_id == bin_id
        driver.wait_for(
            lambda: media.visible_asset_ids() == (imported.id,),
            description="imported asset visible in the browsed bin",
        )
        from PySide6.QtWidgets import QLabel

        summary = window.findChild(
            QLabel, "movix-media-panel-import-result"
        )
        assert summary is not None and summary.isVisible()
        assert "Imported 1; reused 0; excluded 0" in summary.toolTip()
        media.search_assets("does-not-match")
        media.locate_imported_assets()
        assert media.current_bin_scope_key() == "all"
        assert media.selected_asset_ids() == (imported.id,)
        assert imported.id in media.visible_asset_ids()

        history = _session(window).observe().editing.history.entry_count
        _run_auto_confirmed_import(window, monkeypatch, media_file)
        assert _session(window).observe().editing.history.entry_count == history
        assert "Imported 0; reused 1; excluded 0" in summary.toolTip()
        # Reusing an existing Asset must not silently re-file it: the Asset
        # keeps the membership it got at its original import.
        assert _project(window).get_asset(imported.id).media_bin_id == bin_id
        media.locate_imported_assets()
        assert media.selected_asset_ids() == (imported.id,)
    finally:
        _dispose(window)


def test_tree_drag_compact_view_and_undo_share_one_selection_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTreeWidget

    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage / Raw")
        media.click_create_bin()
        parent_id = _project(window).media_bins[0].id
        _install_name_dialog(monkeypatch, name="Interviews")
        media.click_create_bin()
        child_id = _project(window).media_bins[1].id
        tree = window.findChild(QTreeWidget, "movix-media-panel-bin-scope")
        parent = tree.topLevelItem(2)
        assert parent.text(0) == "Footage / Raw"
        assert parent.child(0).text(0) == "Interviews"
        media.select_bin_scope_key(parent_id)
        QTest.keyClick(tree, Qt.Key.Key_Left)
        driver.process_events()
        assert not parent.isExpanded()
        media.select_bin_scope_key(child_id)
        assert tree.currentItem().text(0) == "Interviews"
        media.select_bin_scope_key("all")
        media.toggle_list_view()
        media.select_asset("asset-drone")
        before = _session(window).observe().editing.history.entry_count
        media.drag_asset_to_bin("asset-drone", child_id)
        driver.wait_for(
            lambda: _project(window).assets[0].media_bin_id == child_id,
            description="tree drop moves asset to child bin",
        )
        assert _session(window).observe().editing.history.entry_count == before + 1
        assert media.selected_asset_ids() == ("asset-drone",)
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _project(window).assets[0].media_bin_id is None,
            description="tree move undo",
        )
        media.toggle_list_view()
        assert media.selected_asset_ids() == ("asset-drone",)
        media.drag_asset_to_bin("asset-drone", parent_id)
        driver.wait_for(
            lambda: _project(window).assets[0].media_bin_id == parent_id,
            description="card mode tree drop",
        )
        media.drag_asset_to_bin("asset-drone", "unclassified")
        driver.wait_for(
            lambda: _project(window).assets[0].media_bin_id is None,
            description="drop to unclassified",
        )
    finally:
        _dispose(window)


def test_bin_drop_preserves_batch_selection_and_cancel_has_no_transaction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Batch")
        media.click_create_bin()
        bin_id = _project(window).media_bins[0].id
        media.select_bin_scope_key("all")
        media.select_asset("asset-drone")
        media.toggle_asset_selection("asset-interview")
        expected = ("asset-drone", "asset-interview")
        assert media.selected_asset_ids() == expected
        before = _session(window).observe().editing.history.entry_count
        media.drag_asset_to_bin("asset-drone", bin_id, release=False)
        assert media.selected_asset_ids() == expected
        media.cancel_asset_drag()
        assert _session(window).observe().editing.history.entry_count == before
        assert all(asset.media_bin_id is None for asset in _project(window).assets)
        media.drag_asset_to_bin("asset-drone", bin_id)
        driver.wait_for(
            lambda: all(asset.media_bin_id == bin_id
                        for asset in _project(window).assets[:2]),
            description="batch drop is one atomic organization edit",
        )
        assert _project(window).assets[2].media_bin_id is None
        assert _session(window).observe().editing.history.entry_count == before + 1
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: all(asset.media_bin_id is None
                        for asset in _project(window).assets),
            description="undo restores the entire batch",
        )
    finally:
        _dispose(window)


def test_bin_tree_keeps_node_identity_expansion_and_scope_across_a_rename(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTreeWidget

    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        parent_id = _project(window).media_bins[0].id
        _install_name_dialog(monkeypatch, name="Interviews")
        media.click_create_bin()
        project = _project(window)
        child_id = project.media_bins[1].id
        assert project.media_bins[1].parent_id == parent_id

        tree = window.findChild(QTreeWidget, "movix-media-panel-bin-scope")
        media.select_bin_scope_key(parent_id)
        parent_item = tree.currentItem()
        assert parent_item.text(0) == "Footage"
        # A new bin is expanded so its children stay reachable, and the real
        # tree keys collapse/expand it without losing the nodes.
        assert parent_item.isExpanded()
        QTest.keyClick(tree, Qt.Key.Key_Left)
        driver.process_events()
        assert not parent_item.isExpanded()
        QTest.keyClick(tree, Qt.Key.Key_Right)
        driver.process_events()
        assert parent_item.isExpanded()
        media.select_bin_scope_key(parent_id)
        assert tree.currentItem() is parent_item

        _install_name_dialog(monkeypatch, name="Footage / Raw")
        media.click_rename_bin()
        driver.wait_for(
            lambda: _project(window).media_bins[0].name == "Footage / Raw",
            description="bin renamed",
        )
        # The stable bin identity keeps the current scope, the expansion state
        # and the parent/child relationship; only the presented name changes.
        # Rebuilding the hierarchy recreates the Qt items, so the assertion is
        # on the persisted bin identity rather than one widget object.
        assert media.current_bin_scope_key() == parent_id
        current_item = tree.currentItem()
        assert current_item is not None
        assert current_item.data(
            0, Qt.ItemDataRole.UserRole
        ) == parent_id
        assert current_item.text(0) == "Footage / Raw"
        assert current_item.isExpanded()
        assert current_item.childCount() == 1
        assert current_item.child(0).text(0) == "Interviews"
        assert current_item.child(0).data(
            0, Qt.ItemDataRole.UserRole
        ) == child_id
        assert media.current_bin_scope_label() == "Footage / Raw"
    finally:
        _dispose(window)


def test_empty_bin_stays_in_the_tree_and_receives_a_drop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Empty Reel")
        media.click_create_bin()
        bin_id = _project(window).media_bins[0].id
        driver.wait_for(
            lambda: media.empty_state_visible(),
            description="empty bin presents its empty state",
        )
        assert media.current_bin_scope_key() == bin_id
        assert media.visible_asset_ids() == ()
        assert "Empty Reel" in media.bin_scope_labels()
        # The empty bin is still a real drop target: browse all assets, drag
        # one Asset onto the empty bin node and the same scope shows it.
        media.select_bin_scope_key("all")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope",
        )
        media.drag_asset_to_bin("asset-drone", bin_id)
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").media_bin_id
            == bin_id,
            description="empty bin drop",
        )
        media.select_bin_scope_key(bin_id)
        driver.wait_for(
            lambda: media.visible_asset_ids() == ("asset-drone",),
            description="moved asset visible in the bin",
        )
    finally:
        _dispose(window)


def test_narrow_panel_stacks_the_tree_and_keeps_navigation_usable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QSplitterHandle

    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        bin_id = _project(window).media_bins[0].id
        media.select_bin_scope_key("all")
        runtime = window._current_runtime()
        assert media.root._bin_tree_stacked is False
        # The assistant column owns handle 1 and is collapsed by default, so
        # the visible Media/Main boundary is the handle at index 2.
        splitter = runtime.workspace_layout.workspace_splitter
        handle = splitter.handle(runtime.workspace_layout._MAIN_PANE_INDEX)
        assert isinstance(handle, QSplitterHandle)
        assert handle.isVisible()
        start = window.mapFromGlobal(
            handle.mapToGlobal(handle.rect().center())
        )
        surface = window.windowHandle()
        QTest.mousePress(surface, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(surface, start + QPoint(-1000, 0))
        QTest.mouseRelease(
            surface, Qt.MouseButton.LeftButton, pos=start + QPoint(-1000, 0)
        )
        for _ in range(8):
            driver.process_events()
        panel = media.root
        assert panel.width() < 320
        assert panel._bin_tree_stacked is True
        assert panel._bin_tree.isVisible()
        assert panel._bin_tree.width() == panel.width()
        assert driver.layout_violations() == ()
        # Real keyboard navigation and the compact presentation still work at
        # the narrowest supported pane width.
        media.select_bin_scope_key(bin_id)
        assert media.current_bin_scope_key() == bin_id
        media.toggle_list_view()
        media.select_bin_scope_key("all")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets at narrow width",
        )
        assert driver.layout_violations() == ()
    finally:
        _dispose(window)


def test_bin_drop_does_not_require_a_timeline_media_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Unavailable media")
        media.click_create_bin()
        bin_id = _project(window).media_bins[0].id
        media.select_bin_scope_key("all")
        runtime = window._current_runtime()
        monkeypatch.setattr(
            runtime.source_runtime, "build_media_drag_identity", lambda _: None
        )
        media.drag_asset_to_bin("asset-drone", bin_id)
        driver.wait_for(
            lambda: _project(window).assets[0].media_bin_id == bin_id,
            description="organization does not require Timeline admission",
        )
    finally:
        _dispose(window)


def test_bins_are_isolated_between_tabs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, source, assets = _open_window(tmp_path, monkeypatch)
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created in the first tab",
        )
        second = _asset_project(
            tmp_path / "bins-two.movix", assets=assets
        )
        assert window.open_project(second) is not None
        driver.process_events()
        current = window._current_runtime()
        assert current is not None
        other = current.media_panel_runtime
        driver.wait_for(
            lambda: len(other.panel.projections) == 3,
            description="second tab assets",
        )
        # The second tab's Project has no bin and its scope stays on all assets.
        assert other.panel.current_bin_scope() == "all"
        assert len(other.panel.bin_scopes()) == 2
        assert _project(window).media_bins == ()
        # Switching back keeps the first tab's persistent bin and its scope.
        window._tabs.setCurrentIndex(0)
        driver.process_events()
        first = window._current_runtime()
        assert first is not None
        assert len(_project(window).media_bins) == 1
    finally:
        _dispose(window)


def test_import_result_belongs_to_the_tab_that_imported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import CadenceProbeMode
    from tests.media.support import make_probe
    import movix.ui.qt._workspace_media_import as review_module
    from tests.ui.test_qt_media_import_review import _run_auto_confirmed_import

    window, driver, media, _source, assets = _open_window(tmp_path, monkeypatch)
    try:
        monkeypatch.setattr(
            review_module,
            "probe_local_media",
            lambda *args, **kwargs: make_probe(
                cadence_probe_mode=CadenceProbeMode.FULL_SCAN
            ),
        )
        media_file = tmp_path / "imported.mp4"
        media_file.write_bytes(b"imported-media")
        assert _run_auto_confirmed_import(
            window, monkeypatch, media_file
        ) is not None
        first = window._current_runtime()
        first_panel = first.media_panel_runtime
        driver.wait_for(
            lambda: bool(first_panel._last_import_ids),
            description="first tab recorded the import result",
        )
        first_ids = first_panel._last_import_ids
        assert first_panel.panel._import_result.isVisible()
        assert first_panel.panel._locate_import.isVisible()

        second_source = _asset_project(
            tmp_path / "bins-two.movix", assets=assets
        )
        assert window.open_project(second_source) is not None
        driver.process_events()
        second = window._current_runtime()
        second_panel = second.media_panel_runtime
        driver.wait_for(
            lambda: len(second_panel.panel.projections) == 3,
            description="second tab assets",
        )
        # Another tab never inherits the batch summary or its locate entry.
        assert second_panel._last_import_ids == ()
        assert not second_panel.panel._import_result.isVisible()
        assert not second_panel.panel._locate_import.isVisible()

        window._tabs.setCurrentIndex(0)
        driver.process_events()
        assert first_panel._last_import_ids == first_ids
        assert first_panel.panel._import_result.isVisible()
    finally:
        _dispose(window)


def test_media_bin_and_metadata_strings_have_zh_translations() -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(application=_app(), _locale_name="zh_CN")
    try:
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "New Bin…"
        ) == "新建素材箱…"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Move to Bin"
        ) == "移入素材箱"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "This media bin has no assets yet."
        ) == "该素材箱暂无素材。"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "Unclassified"
        ) == "未分类"
        assert QCoreApplication.translate(
            "_WorkspaceMediaPanel", "{scope} · {count} assets"
        ) == "{scope} · {count} 个素材"
        assert QCoreApplication.translate(
            "MediaBinDeletionDialog", "Move Contents Up and Delete"
        ) == "上移内容并删除"
        assert QCoreApplication.translate(
            "MediaAssetInfoDialog", "Clear Overrides"
        ) == "清除覆盖"
        assert QCoreApplication.translate(
            "WorkspaceWindow", "The asset info is unchanged."
        ) == "素材信息未变化。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The media bin creation form is stale and was discarded.",
        ) == "素材箱创建表单已过期并被丢弃。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The media bin rename form is stale and was discarded.",
        ) == "素材箱重命名表单已过期并被丢弃。"
        assert QCoreApplication.translate(
            "WorkspaceWindow",
            "The asset info form is stale and was discarded.",
        ) == "素材信息表单已过期并被丢弃。"
    finally:
        owner.close()



def _inject_asset_metadata(
    window: WorkspaceWindow,
    asset_id: str,
    display_name: str,
):
    """Change the Project through the real editing transaction boundary."""

    from movix.core import AssetUserMetadata
    from movix.editing import (
        ProjectEditRequest,
        ProjectEditStatus,
        SetAssetUserMetadataEdit,
    )

    session = _session(window)
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                SetAssetUserMetadataEdit(
                    asset_id, AssetUserMetadata(display_name=display_name)
                ),
            ),
            name="Injected metadata",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    return session.observe()


def _inject_bin_rename(window: WorkspaceWindow, bin_id: str, name: str):
    from movix.editing import (
        ProjectEditRequest,
        ProjectEditStatus,
        RenameMediaBinEdit,
    )

    session = _session(window)
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(RenameMediaBinEdit(bin_id, name),),
            name="Injected bin rename",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    return session.observe()


def _inject_bin_create(window: WorkspaceWindow, bin_id: str, name: str):
    from movix.core import MediaBin
    from movix.editing import (
        CreateMediaBinEdit,
        ProjectEditRequest,
        ProjectEditStatus,
    )

    session = _session(window)
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(CreateMediaBinEdit(MediaBin(bin_id, name)),),
            name="Injected bin create",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    return session.observe()


def _assert_no_new_project_change(
    window: WorkspaceWindow,
    before: tuple[int, int],
) -> None:
    """The rejected form must not add a revision or a history entry."""

    observation = _session(window).observe()
    assert (
        observation.state.project_revision,
        observation.editing.history.entry_count,
    ) == before


def test_bin_scope_combines_with_filters_favorites_usage_and_sort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created",
        )
        bin_id = _project(window).media_bins[0].id
        media.select_bin_scope("All assets")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope",
        )
        media.select_asset("asset-drone")
        media.ctrl_click_asset("asset-interview")
        media.click_move_to_bin("Footage")
        driver.wait_for(
            lambda: _project(window).get_asset("asset-interview").media_bin_id
            == bin_id,
            description="two assets filed into the bin",
        )
        media.select_bin_scope("Footage")
        driver.wait_for(
            lambda: set(media.visible_asset_ids())
            == {"asset-drone", "asset-interview"},
            description="bin scope with two assets",
        )
        assert media.bin_scope_summary().startswith("Footage")

        # Sorting inside the bin scope is stable and does not change the scope.
        media.select_sort_field("Name")
        media.select_sort_direction("Ascending")
        driver.wait_for(
            lambda: media.visible_asset_ids()
            == ("asset-drone", "asset-interview"),
            description="bin scope sorted by name",
        )
        media.select_sort_direction("Descending")
        driver.wait_for(
            lambda: media.visible_asset_ids()
            == ("asset-interview", "asset-drone"),
            description="bin scope sorted descending",
        )
        assert media.current_bin_scope_key() == bin_id

        # Type filter inside the bin scope.
        media.filter_assets(media_type="audio")
        assert media.visible_asset_ids() == ()
        assert media.no_results_visible()
        assert media.bin_scope_summary().startswith("Footage")
        media.filter_assets(media_type="video")
        driver.wait_for(
            lambda: set(media.visible_asset_ids())
            == {"asset-drone", "asset-interview"},
            description="video filter inside the bin scope",
        )

        # Usage filter: nothing is on the Timeline yet.
        media.filter_assets(usage="used")
        assert media.visible_asset_ids() == ()
        media.filter_assets(usage="unused")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 2,
            description="unused filter inside the bin scope",
        )

        # Favorites filter inside the bin scope.
        media.click_favorites_only()
        assert media.visible_asset_ids() == ()
        media.click_favorites_only()
        media.click_favorite("asset-drone")
        driver.wait_for(
            lambda: media.is_favorite("asset-drone"),
            description="favorite toggled",
        )
        media.click_favorites_only()
        driver.wait_for(
            lambda: media.visible_asset_ids() == ("asset-drone",),
            description="favorites-only inside the bin scope",
        )
        # Favorites are user state: the Project organization is untouched.
        assert _project(window).get_asset("asset-interview").media_bin_id == (
            bin_id
        )
        media.click_favorites_only()
        media.select_sort_field("Import order")
        media.select_sort_direction("Ascending")
        media.filter_assets(media_type="video", usage="unused")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 2,
            description="scope restored for the next step",
        )

        # Moving the selection out of the bin restores unclassified membership.
        media.select_asset("asset-interview")
        media.click_move_to_bin("Unclassified")
        driver.wait_for(
            lambda: _project(window).get_asset("asset-interview").media_bin_id
            is None,
            description="asset moved out of the bin",
        )
        driver.wait_for(
            lambda: media.visible_asset_ids() == ("asset-drone",),
            description="bin scope no longer shows the moved asset",
        )
        media.select_bin_scope("Unclassified")
        driver.wait_for(
            lambda: set(media.visible_asset_ids())
            == {"asset-interview", "asset-music"},
            description="unclassified scope shows the moved asset",
        )
    finally:
        _dispose(window)

def test_asset_info_form_is_rejected_when_the_project_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        media.select_asset("asset-drone")
        injected: list[Any] = []

        def _before_accept() -> None:
            injected.append(
                _inject_asset_metadata(window, "asset-drone", "Injected Value")
            )

        _install_info_dialog(
            monkeypatch,
            display_name="Stale Form Value",
            before_accept=_before_accept,
        )
        media.click_edit_asset_info()
        _wait_until(lambda: bool(injected))
        observation = _session(window).observe()
        # The stale form never wraps its old input onto the newer Project.
        assert _project(window).get_asset("asset-drone").display_name == (
            "Injected Value"
        )
        assert (
            observation.state.project_revision,
            observation.editing.history.entry_count,
        ) == (
            injected[0].state.project_revision,
            injected[0].editing.history.entry_count,
        )
        assert "stale" in window.statusBar().currentMessage().lower()
    finally:
        _dispose(window)


def test_rename_form_is_rejected_when_the_project_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created",
        )
        bin_id = _project(window).media_bins[0].id
        media.select_bin_scope("Footage")
        injected: list[Any] = []

        def _before_accept() -> None:
            injected.append(
                _inject_bin_rename(window, bin_id, "Injected Name")
            )

        _install_name_dialog(
            monkeypatch,
            name="Stale Form Name",
            before_accept=_before_accept,
        )
        media.click_rename_bin()
        _wait_until(lambda: bool(injected))
        observation = _session(window).observe()
        assert _project(window).get_media_bin(bin_id).name == "Injected Name"
        assert (
            observation.state.project_revision,
            observation.editing.history.entry_count,
        ) == (
            injected[0].state.project_revision,
            injected[0].editing.history.entry_count,
        )
        assert "stale" in window.statusBar().currentMessage().lower()
    finally:
        _dispose(window)


def test_create_form_is_rejected_when_the_project_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        injected: list[Any] = []

        def _before_accept() -> None:
            injected.append(
                _inject_bin_create(window, "bin-injected", "Injected Bin")
            )

        _install_name_dialog(
            monkeypatch,
            name="Stale Form Bin",
            before_accept=_before_accept,
        )
        media.click_create_bin()
        _wait_until(lambda: bool(injected))
        observation = _session(window).observe()
        assert [value.name for value in _project(window).media_bins] == [
            "Injected Bin"
        ]
        assert (
            observation.state.project_revision,
            observation.editing.history.entry_count,
        ) == (
            injected[0].state.project_revision,
            injected[0].editing.history.entry_count,
        )
        assert "stale" in window.statusBar().currentMessage().lower()
        # The panel is not re-pointed at a bin the stale form would have made.
        assert media.current_bin_scope_key() == "all"
    finally:
        _dispose(window)


def test_form_is_rejected_when_the_tab_identity_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A form opened for one tab never applies to another tab's Project."""

    from movix.app import SwitchCurrentTabRequest

    window, driver, media, _source, assets = _open_window(tmp_path, monkeypatch)
    try:
        second = _asset_project(tmp_path / "bins-two.movix", assets=assets)
        assert window.open_project(second) is not None
        driver.process_events()
        driver.select_tab(0)
        media.select_asset("asset-drone")
        first = _session(window).observe()
        first_target = window._command_router.snapshot().current_target
        assert first_target is not None
        other_tab = next(
            tab
            for tab in window._workspace.observe().tabs
            if tab.tab_id != first_target.tab_id
        )
        switched: list[Any] = []

        def _before_accept() -> None:
            # The app owner boundary the Router itself uses for a tab switch:
            # the form's tab/session/runtime identity is no longer current.
            switched.append(
                window._workspace.switch_current_tab(
                    SwitchCurrentTabRequest(
                        other_tab.tab_id,
                        window._workspace.observe().workspace_revision,
                    )
                )
            )

        _install_info_dialog(
            monkeypatch,
            display_name="Stale Tab Value",
            before_accept=_before_accept,
        )
        media.click_edit_asset_info()
        _wait_until(lambda: bool(switched))
        assert switched[0].status.value == "committed"
        first_project = window._workspace.get_project_session(
            tab_id=first_target.tab_id,
            session_id=first_target.session_id,
        ).observe()
        assert first_project.project.get_asset(
            "asset-drone"
        ).user_metadata.is_empty
        assert (
            first_project.state.project_revision,
            first_project.editing.history.entry_count,
        ) == (
            first.state.project_revision,
            first.editing.history.entry_count,
        )
        other_project = window._workspace.get_project_session(
            tab_id=other_tab.tab_id,
            session_id=other_tab.session_id,
        ).observe()
        assert other_project.project.get_asset(
            "asset-drone"
        ).user_metadata.is_empty
        assert "stale" in window.statusBar().currentMessage().lower()
    finally:
        _dispose(window)


def test_delete_review_is_rejected_when_the_project_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created",
        )
        bin_id = _project(window).media_bins[0].id
        media.select_bin_scope("Footage")
        injected: list[Any] = []

        def _before_confirm() -> None:
            injected.append(
                _inject_asset_metadata(window, "asset-drone", "Injected Value")
            )

        _install_deletion_dialog(
            monkeypatch, confirm=True, before_confirm=_before_confirm
        )
        media.click_delete_bin()
        _wait_until(lambda: bool(injected))
        observation = _session(window).observe()
        assert [value.id for value in observation.project.media_bins] == [
            bin_id
        ]
        assert (
            observation.state.project_revision,
            observation.editing.history.entry_count,
        ) == (
            injected[0].state.project_revision,
            injected[0].editing.history.entry_count,
        )
        assert "stale" in window.statusBar().currentMessage().lower()
    finally:
        _dispose(window)


def test_cancelled_create_and_rename_leave_no_trace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        before = _session(window).observe()
        _install_name_dialog(monkeypatch, name=None)
        media.click_create_bin()
        _assert_no_new_project_change(
            window,
            (
                before.state.project_revision,
                before.editing.history.entry_count,
            ),
        )
        assert _project(window).media_bins == ()

        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created",
        )
        media.select_bin_scope("Footage")
        created = _session(window).observe()
        _install_name_dialog(monkeypatch, name=None)
        media.click_rename_bin()
        _assert_no_new_project_change(
            window,
            (
                created.state.project_revision,
                created.editing.history.entry_count,
            ),
        )
        assert _project(window).media_bins[0].name == "Footage"
    finally:
        _dispose(window)


def test_same_value_rename_and_metadata_are_still_no_ops(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        driver.wait_for(
            lambda: len(_project(window).media_bins) == 1,
            description="bin created",
        )
        media.select_bin_scope("Footage")
        before = _session(window).observe()
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_rename_bin()
        _assert_no_new_project_change(
            window,
            (
                before.state.project_revision,
                before.editing.history.entry_count,
            ),
        )
        media.select_bin_scope("All assets")
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 3,
            description="all assets scope",
        )
        media.select_asset("asset-drone")
        _install_info_dialog(monkeypatch, display_name="", notes="", tags="")
        media.click_edit_asset_info()
        _assert_no_new_project_change(
            window,
            (
                before.state.project_revision,
                before.editing.history.entry_count,
            ),
        )
        assert _project(window).get_asset(
            "asset-drone"
        ).user_metadata.is_empty
    finally:
        _dispose(window)


def test_stale_form_can_be_retried_and_commits_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window, driver, media, _source, _assets_value = _open_window(
        tmp_path, monkeypatch
    )
    try:
        media.select_asset("asset-drone")
        injected: list[Any] = []

        def _before_accept() -> None:
            injected.append(
                _inject_asset_metadata(window, "asset-drone", "Injected Value")
            )

        _install_info_dialog(
            monkeypatch,
            display_name="Stale Form Value",
            before_accept=_before_accept,
        )
        media.click_edit_asset_info()
        _wait_until(lambda: bool(injected))
        assert "stale" in window.statusBar().currentMessage().lower()

        # Re-opening the form starts from the fresh Project and commits once.
        _install_info_dialog(monkeypatch, display_name="Retry Value")
        media.click_edit_asset_info()
        driver.wait_for(
            lambda: _project(window).get_asset("asset-drone").display_name
            == "Retry Value",
            description="retried form committed",
        )
        observation = _session(window).observe()
        assert observation.state.project_revision == (
            injected[0].state.project_revision + 1
        )
        assert observation.editing.history.entry_count == (
            injected[0].editing.history.entry_count + 1
        )
        # The retried form replaced the injected value, not the stale one.
        assert "Stale Form Value" not in {
            asset.user_metadata.display_name
            for asset in observation.project.assets
        }
    finally:
        _dispose(window)
