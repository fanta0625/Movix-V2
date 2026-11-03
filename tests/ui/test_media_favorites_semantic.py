"""Real Workspace favorite media cards (MA-UC-001).

Drives the formal Media Panel entry: the star toggle writes only the user-scoped
favorites owner, the favorites filter shows the organization state, a second
Window (an application restart) restores it from the same file, and none of it
changes the Project, history, dirty state or revision. Missing media stays a
favorite and still allows unfavoriting; no fake entry exists for unsupported
resource types.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.app import MediaFavoritesOwner  # noqa: E402
from tests.ui.support import WorkspaceDriver  # noqa: E402

_FIXTURE = (
    Path(__file__).parents[1] / "fixtures" / "media" / "linked_av_project.movix.json"
)
_ASSET = "asset-main"
_MISSING_ASSET = "asset-5f6b98ce693a40bdb74c7daf40210c31"


def _session(window):
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def _open(window, driver, project: Path):
    assert window.open_project(project) is not None
    window.resize(1_920, 1_080)
    window.show()
    driver.process_events()
    media = driver.media_panel()
    driver.wait_for(
        lambda: len(media.visible_asset_ids()) >= 3,
        description="Media Panel Asset cards to appear",
        observe=media.visible_asset_ids,
    )
    return media


def test_favorites_toggle_persist_and_never_touch_the_project(
    qt_application, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    favorites_path = tmp_path / "prefs" / "media_favorites.json"
    owner = MediaFavoritesOwner(favorites_path)
    window = WorkspaceWindow(_media_favorites=owner)
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        media = _open(window, driver, _FIXTURE)
        session = _session(window)
        baseline = session.observe()
        # The favorite identity is the Core-normalized media location of the
        # Asset, so the test must not hardcode one host's absolute path.
        asset = next(
            value for value in baseline.project.assets if value.id == _ASSET
        )
        key = asset.semantic_media_target.normalized_absolute_path
        assert media.is_favorite(_ASSET) is False

        media.click_favorite(_ASSET)
        driver.wait_for(
            lambda: owner.is_favorite(key),
            description="the star to add one favorite resource",
        )
        assert favorites_path.exists()
        assert media.is_favorite(_ASSET) is True
        # Favorites are user organization state only.
        after = session.observe()
        assert after.editing == baseline.editing
        assert after.state == baseline.state

        # The favorites filter shows exactly the favorite card.
        media.click_favorites_only()
        driver.wait_for(
            lambda: media.visible_asset_ids() == (_ASSET,),
            description="the favorites filter to hide other assets",
            observe=media.visible_asset_ids,
        )
        assert session.observe().state == baseline.state

        # A second Window with a fresh owner is a restarted application: the
        # favorite comes back from the same file.
        second_owner = MediaFavoritesOwner(favorites_path)
        assert second_owner.is_favorite(key)
        second = WorkspaceWindow(_media_favorites=second_owner)
        second_driver = WorkspaceDriver(second, application=qt_application)
        try:
            second_media = _open(second, second_driver, _FIXTURE)
            second_driver.wait_for(
                lambda: second_media.is_favorite(_ASSET),
                description="the restarted Window to project the favorite",
            )
            second_media.click_favorites_only()
            second_driver.wait_for(
                lambda: second_media.visible_asset_ids() == (_ASSET,),
                description="the restarted favorites filter to apply",
                observe=second_media.visible_asset_ids,
            )
            # Unfavoriting does not remove the media or any Project reference.
            second_media.click_favorite(_ASSET)
            second_driver.wait_for(
                lambda: not second_owner.is_favorite(key),
                description="the star to remove the favorite",
            )
            assert second_media.visible_asset_ids() == ()
            project = _session(second).observe().project
            assert any(asset.id == _ASSET for asset in project.assets)
        finally:
            second.hide()
            second.deleteLater()
            qt_application.processEvents()
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_missing_media_can_still_be_unfavorited(
    qt_application, tmp_path: Path,
) -> None:
    from movix.core._project_codec import project_to_bytes
    from movix.ui.qt import WorkspaceWindow
    from tests.core.support import project_document_context
    from tests.editing.test_clip_compositing_edit import _audio_only_project

    # The project references an absolute media path that does not exist on this
    # machine, so its Asset is genuinely unavailable.
    project = _audio_only_project()
    target = tmp_path / "missing-media.movix"
    target.write_bytes(
        project_to_bytes(
            project, target_context=project_document_context(target)
        )
    )
    owner = MediaFavoritesOwner(tmp_path / "media_favorites.json")
    window = WorkspaceWindow(_media_favorites=owner)
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        assert window.open_project(target) is not None
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        media = driver.media_panel()
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 1,
            description="the unavailable Asset card to appear",
            observe=media.visible_asset_ids,
        )
        asset_id = media.visible_asset_ids()[0]
        media.click_favorite(asset_id)
        driver.wait_for(
            lambda: media.is_favorite(asset_id),
            description="the unavailable Asset to become a favorite",
        )
        # The Media Panel keeps reporting the unavailable media; the favorite
        # is never replaced by a same-name file and remains removable.
        driver.wait_for(
            lambda: media.row(asset_id).status_token
            not in {"checking"},
            description="the unavailable Asset status to settle",
            observe=lambda: media.row(asset_id).status_token,
            timeout_ms=20_000,
        )
        assert media.row(asset_id).status_token in {
            "missing", "offline", "observation_failed", "unbound",
        }
        media.click_favorite(asset_id)
        driver.wait_for(
            lambda: not media.is_favorite(asset_id),
            description="the unavailable Asset to be unfavorited",
        )
        # Unfavoriting never removes the Asset or its Timeline reference.
        assert len(_session(window).observe().project.assets) == 1
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
