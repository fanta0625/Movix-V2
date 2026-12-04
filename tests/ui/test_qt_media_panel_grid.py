"""Focused tests for the uniform-grid Media Panel card layout."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from threading import Event
import importlib.util
import time

import pytest


from tests.core.support import local_media_target, make_empty_project  # noqa: E402

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    return application


def _wait_until(predicate, *, timeout_seconds: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    application = _app()
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Media Panel state")
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()


def _content(
    asset_id: str,
    *,
    name: str | None = None,
    aspect: Fraction | None = Fraction(16, 9),
    artifact: object | None = None,
    status_token: str = "match",
    status_text: str = "Match",
    placeholder_token: str = "video",
):
    from movix.ui.qt._media_panel_grid import _MediaCardContent

    resolved_name = name if name is not None else f"Asset {asset_id}"
    return _MediaCardContent(
        asset_id=asset_id,
        name=resolved_name,
        secondary_text=(
            "clip - Video only, 1 stream(s) - Duration 00:00:01"
        ),
        status_token=status_token,
        status_text=status_text,
        placeholder_token=placeholder_token,
        thumbnail_artifact=artifact,
        display_aspect_ratio=aspect,
        accessible_text=f"{resolved_name}; accessible summary",
        tooltip=f"/media/{asset_id}.mov",
    )


def _view(contents, *, width: int, height: int = 420, selected=None):
    """Build one materialized grid view at an exact logical size."""

    from PySide6.QtWidgets import QWidget
    from movix.ui.qt._media_panel_grid import _MediaGridView

    host = QWidget()
    host.setObjectName("media-grid-test-host")
    host.resize(width, height)
    view = _MediaGridView(host)
    view.setGeometry(0, 0, width, height)
    host.show()
    view.set_contents(tuple(contents), selected_asset_id=selected)
    _app().processEvents()
    return host, view


def _placement(view, asset_id: str):
    return view._placements[asset_id]


def _thumbnail_artifact(
    *,
    width_pixels: int,
    height_pixels: int,
    asset_id: str = "artifact",
    color: tuple[int, int, int] = (0, 0, 0),
):
    """Build the exact artifact identity the media owner would publish."""

    from movix.core import (
        ContainerStreamBinding,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        VideoDisplayTransform,
    )
    from movix.media import (
        MediaObservationScope,
        RepresentativeThumbnailArtifact,
        RepresentativeThumbnailRequest,
    )
    from tests.preflight.expected_media_support import expected_media_baseline

    target = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS,
        f"C:/media/{asset_id}.mov",
    )
    binding = ContainerStreamBinding(0, StreamKind.VIDEO, 11)
    scope = MediaObservationScope(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
        project_id="project-1",
        project_revision=0,
        source_context_id="source-1",
        source_context_revision=0,
    )
    request = RepresentativeThumbnailRequest(
        scope=scope,
        asset_id=asset_id,
        stream_id=f"{asset_id}-video",
        target=target,
        binding=binding,
        media_revision=1,
        revision_signature=expected_media_baseline(),
        source_time=Time.zero(),
        presentation_offset=Time.zero(),
        display_transform=VideoDisplayTransform(),
        display_width_pixels=256,
        display_height_pixels=256,
        implementation_revision=1,
    )
    return RepresentativeThumbnailArtifact(
        request=request,
        source_presentation_time=Time.zero(),
        width_pixels=width_pixels,
        height_pixels=height_pixels,
        rgb_bytes=bytes(color) * (width_pixels * height_pixels),
    )


def test_columns_follow_available_width_with_equal_card_sizes() -> None:
    contents = tuple(_content(f"asset-{index}") for index in range(9))
    observed: list[tuple[int, int]] = []
    for width in (196, 300, 480, 700, 900):
        host, view = _view(contents, width=width)
        try:
            widths = {rect.width() for rect in view._placements.values()}
            heights = {rect.height() for rect in view._placements.values()}
            assert len(widths) == 1, "every column must have the same width"
            assert len(heights) == 1, "every row must have the same height"
            columns = len(
                {rect.x() for rect in view._placements.values()}
            )
            assert columns >= 1
            for rect in view._placements.values():
                assert rect.x() >= 0
                assert rect.x() + rect.width() <= width
            observed.append((width, columns))
        finally:
            host.deleteLater()
    assert observed == sorted(observed)
    assert observed[0][1] == 1
    assert observed[-1][1] > observed[0][1]


@pytest.mark.parametrize(
    "aspect",
    (
        Fraction(16, 9),
        Fraction(9, 16),
        Fraction(1, 1),
        Fraction(8, 1),
        Fraction(1, 4),
        None,
    ),
)
def test_cards_never_overlap_at_any_panel_width(aspect: Fraction | None) -> None:
    contents = tuple(
        _content(f"asset-{index}", aspect=aspect) for index in range(7)
    )
    for width in (196, 240, 360, 520, 800):
        host, view = _view(contents, width=width)
        try:
            rects = list(view._placements.values())
            for index, first in enumerate(rects):
                assert first.width() > 0 and first.height() > 0
                for second in rects[index + 1 :]:
                    assert not first.intersects(second)
        finally:
            host.deleteLater()


def test_grid_places_cards_row_major_and_keeps_source_order() -> None:
    contents = tuple(
        _content(
            f"asset-{index}",
            aspect=(Fraction(16, 9) if index % 2 else Fraction(9, 16)),
        )
        for index in range(6)
    )
    host, view = _view(contents, width=520)
    try:
        first = dict(view._placements)
        view.set_contents(contents, selected_asset_id=None)
        _app().processEvents()
        assert view.asset_ids() == tuple(
            content.asset_id for content in contents
        )
        assert dict(view._placements) == first
        columns = view._columns
        assert columns > 1
        rows = sorted({rect.y() for rect in first.values()})
        column_origins = sorted({rect.x() for rect in first.values()})
        assert len(rows) == 2, "six cards in three columns must fill two rows"
        for index, content in enumerate(contents):
            rect = first[content.asset_id]
            expected_row, expected_column = divmod(index, columns)
            assert rect.y() == rows[expected_row]
            assert rect.x() == column_origins[expected_column]
        # Aspect ratios no longer change any card size, so the reading order
        # stays exactly the Project.assets order.
        assert len({rect.height() for rect in first.values()}) == 1
    finally:
        host.deleteLater()


def test_all_cards_share_one_size_at_any_aspect_ratio() -> None:
    host, view = _view(
        (
            _content("landscape", aspect=Fraction(16, 9)),
            _content("portrait", aspect=Fraction(9, 16)),
            _content("square", aspect=Fraction(1, 1)),
            _content("panorama", aspect=Fraction(8, 1)),
            _content("audio", aspect=None),
        ),
        width=196,
    )
    try:
        sizes = {
            (rect.width(), rect.height())
            for rect in view._placements.values()
        }
        assert len(sizes) == 1
        expected = next(iter(sizes))
        regions = {
            asset_id: view.card(asset_id)._thumbnail.height()
            for asset_id in view.asset_ids()
        }
        assert len(set(regions.values())) == 1
        inner = expected[0] - 16
        assert next(iter(regions.values())) == round(inner * 9 / 16)
    finally:
        host.deleteLater()


def test_preview_thumbnail_helper_still_bounds_extreme_aspect_ratios() -> None:
    """The follow-pointer preview keeps the real shape; grid cards do not."""

    from movix.ui.qt._media_panel_grid import (
        _THUMBNAIL_MAX_HEIGHT_FACTOR,
        _THUMBNAIL_MIN_HEIGHT,
        _thumbnail_region_height,
    )

    width = 200
    panoramic = _thumbnail_region_height(width, Fraction(8, 1))
    tall = _thumbnail_region_height(width, Fraction(1, 8))
    assert panoramic == _THUMBNAIL_MIN_HEIGHT
    assert tall == width * _THUMBNAIL_MAX_HEIGHT_FACTOR
    assert _thumbnail_region_height(width, None) == round(width * 9 / 16)


def test_grid_thumbnail_region_is_16_to_9_regardless_of_the_source() -> None:
    artifact = _thumbnail_artifact(width_pixels=64, height_pixels=64)
    contents = (
        _content("asset-portrait", aspect=Fraction(9, 16), artifact=artifact),
        _content("asset-landscape", aspect=Fraction(16, 9)),
        _content("asset-unknown", aspect=None),
    )
    host, view = _view(contents, width=196)
    try:
        heights = []
        for asset_id in view.asset_ids():
            card = view.card(asset_id)
            assert card is not None
            inner = max(1, _placement(view, asset_id).width() - 16)
            assert card._thumbnail.height() == round(inner * 9 / 16)
            heights.append(card._thumbnail.height())
        assert len(set(heights)) == 1
    finally:
        host.deleteLater()


def test_long_names_elide_to_two_lines_and_keep_the_full_text() -> None:
    name = "非常长的中文素材名称" * 6 + " very-long-english-media-name" * 4
    host, view = _view((_content("long-name", name=name),), width=196)
    try:
        card = view.card("long-name")
        assert card is not None
        label = card.findChild(type(card._name), "movix-media-asset-card-name")
        displayed = label.text()
        assert displayed.count("\n") <= 1
        assert displayed != name
        assert "/media/long-name.mov" in card.toolTip()
        assert card.accessibleName().startswith(name)
        lines = [line for line in displayed.split("\n") if line]
        assert label.fontMetrics().horizontalAdvance(lines[-1]) > 0
        assert 1 <= len(lines) <= 2
        if len(lines) == 2:
            assert lines[-1].endswith("…")
        # The name region is always two lines tall, so a short name produces
        # exactly the same card height as the two-line long name.
        short_host, short_view = _view(
            (_content("short-name", name="Clip"),),
            width=196,
        )
        try:
            short_card = short_view.card("short-name")
            assert short_card is not None
            assert short_card.height() == card.height()
            short_label = short_card.findChild(
                type(short_card._name),
                "movix-media-asset-card-name",
            )
            assert short_label.height() == label.height()
        finally:
            short_host.deleteLater()
    finally:
        host.deleteLater()


def test_narrow_panel_uses_one_column_without_horizontal_scrolling() -> None:
    from PySide6.QtCore import Qt

    contents = tuple(_content(f"asset-{index}") for index in range(4))
    host, view = _view(contents, width=180)
    try:
        columns = len({rect.x() for rect in view._placements.values()})
        assert columns == 1
        assert view.horizontalScrollBarPolicy() is Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert view.horizontalScrollBar().maximum() == 0
        for rect in view._placements.values():
            assert rect.x() + rect.width() <= 180
    finally:
        host.deleteLater()


def test_every_card_stays_reachable_by_scrolling() -> None:
    contents = tuple(_content(f"asset-{index}") for index in range(12))
    host, view = _view(contents, width=196, height=200)
    try:
        bar = view.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.maximum())
        _app().processEvents()
        last = view.card("asset-11")
        assert last is not None
        assert view.viewport().rect().intersects(last.geometry())
        rects = list(view._placements.values())
        assert (
            max(rect.bottom() for rect in rects) + 1
            <= view._content_height
        )
        assert (
            bar.maximum() + view.viewport().height()
            == view._content_height
        )
    finally:
        host.deleteLater()


def test_resize_keeps_selection_identity_and_scroll_anchor() -> None:
    contents = tuple(_content(f"asset-{index}") for index in range(12))
    host, view = _view(contents, width=196, height=220, selected="asset-5")
    try:
        bar = view.verticalScrollBar()
        bar.setValue(_placement(view, "asset-5").y())
        _app().processEvents()
        anchor_offset = _placement(view, "asset-5").y() - bar.value()
        view.set_contents(contents, selected_asset_id=view.selected_asset_id)
        host.resize(700, 220)
        _app().processEvents()
        assert view.selected_asset_id == "asset-5"
        assert _placement(view, "asset-5").y() - bar.value() == anchor_offset
    finally:
        host.deleteLater()


def test_selection_and_view_focus_are_presented_on_the_selected_card() -> None:
    contents = tuple(_content(f"asset-{index}") for index in range(3))
    host, view = _view(contents, width=420, selected="asset-1")
    try:
        selected = view.card("asset-1")
        other = view.card("asset-0")
        assert selected is not None and other is not None
        assert selected.property("mediaSelected") is True
        assert other.property("mediaSelected") is False
        view.setFocus()
        _app().processEvents()
        assert selected.property("mediaViewFocused") is True
        assert other.property("mediaViewFocused") is True
        view.clearFocus()
        _app().processEvents()
        assert selected.property("mediaViewFocused") is False
    finally:
        host.deleteLater()


def test_refresh_reuses_one_card_per_asset_identity() -> None:
    contents = tuple(_content(f"asset-{index}") for index in range(4))
    host, view = _view(contents, width=520, selected="asset-2")
    try:
        original = {asset_id: view.card(asset_id) for asset_id in view.asset_ids()}
        refreshed = tuple(
            content
            if content.asset_id != "asset-1"
            else replace(content, name="refreshed asset name")
            for content in contents
        )
        view.set_contents(refreshed, selected_asset_id="asset-2")
        _app().processEvents()
        for asset_id, card in original.items():
            assert view.card(asset_id) is card
        assert view.viewport().findChildren(
            type(original["asset-0"])
        )
    finally:
        host.deleteLater()


def test_cards_added_to_a_live_view_stay_visible_and_reachable() -> None:
    """A later Asset must not be created hidden under a visible view.

    The second import happens while the view already shows the first card, so
    the new child widget must be shown explicitly; otherwise it never paints.
    """

    contents = tuple(_content(f"asset-{index}") for index in range(2))
    host, view = _view(contents[:1], width=196, height=200)
    try:
        first = view.card("asset-0")
        assert first is not None
        assert first.isVisible() and not first.isHidden()

        view.set_contents(contents, selected_asset_id=None)
        _app().processEvents()

        second = view.card("asset-1")
        assert second is not None
        assert second.isVisible() and not second.isHidden()
        bar = view.verticalScrollBar()
        bar.setValue(bar.maximum())
        _app().processEvents()
        assert view.viewport().rect().intersects(second.geometry())
        assert second.isVisible() and not second.isHidden()
    finally:
        host.deleteLater()


def test_removed_assets_release_their_card_widget() -> None:
    from PySide6.QtWidgets import QWidget

    contents = tuple(_content(f"asset-{index}") for index in range(3))
    host, view = _view(contents, width=420)
    try:
        stale = view.card("asset-1")
        assert stale is not None
        view.set_contents(
            tuple(
                content
                for content in contents
                if content.asset_id != "asset-1"
            ),
            selected_asset_id=None,
        )
        _app().processEvents()
        assert view.card("asset-1") is None
        assert view.asset_ids() == ("asset-0", "asset-2")
        assert isinstance(stale, QWidget)
    finally:
        host.deleteLater()


def test_drag_freezes_asset_identity_across_a_thumbnail_relayout() -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    contents = tuple(_content(f"asset-{index}") for index in range(4))
    host, view = _view(contents, width=520)
    started: list[str] = []
    released: list[object] = []
    view.drag_started.connect(started.append)
    view.drag_released.connect(released.append)
    try:
        card = view.card("asset-2")
        assert card is not None
        QTest.mousePress(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        QTest.mouseMove(
            card,
            card.rect().center() + QPoint(QApplication.startDragDistance() + 8, 0),
        )
        _app().processEvents()
        assert started == ["asset-2"]
        # A late thumbnail delivery reshapes the layout mid-drag.
        view.set_contents(
            tuple(
                replace(
                    content,
                    thumbnail_artifact=(
                        _thumbnail_artifact(
                            width_pixels=64,
                            height_pixels=36,
                            asset_id="asset-2",
                        )
                        if content.asset_id == "asset-2"
                        else None
                    ),
                )
                for content in contents
            ),
            selected_asset_id="asset-2",
        )
        _app().processEvents()
        assert started == ["asset-2"]
        QTest.mouseRelease(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        _app().processEvents()
        assert len(released) == 1
        assert view.card("asset-2") is card
    finally:
        host.deleteLater()


def test_escape_cancels_an_active_drag_without_leaking_it() -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    host, view = _view((_content("asset-0"),), width=420)
    cancelled: list[int] = []
    released: list[object] = []
    view.drag_cancelled.connect(lambda _reason: cancelled.append(1))
    view.drag_released.connect(released.append)
    try:
        card = view.card("asset-0")
        assert card is not None
        QTest.mousePress(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        QTest.mouseMove(
            card,
            card.rect().center() + QPoint(QApplication.startDragDistance() + 8, 0),
        )
        _app().processEvents()
        QTest.keyClick(view, Qt.Key.Key_Escape)
        _app().processEvents()
        assert cancelled == [1]
        QTest.mouseRelease(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        _app().processEvents()
        assert released == []
        assert cancelled == [1]
    finally:
        host.deleteLater()


def test_click_below_the_start_threshold_only_selects() -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    host, view = _view(
        (_content("asset-0"), _content("asset-1")),
        width=420,
        selected="asset-0",
    )
    started: list[str] = []
    selected: list[str] = []
    view.drag_started.connect(started.append)
    view.selection_intended.connect(selected.append)
    try:
        card = view.card("asset-1")
        assert card is not None
        QTest.mousePress(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        QTest.mouseMove(card, card.rect().center() + QPoint(2, 0))
        QTest.mouseRelease(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center() + QPoint(2, 0),
        )
        _app().processEvents()
        assert started == []
        assert selected == ["asset-1"]
        assert view.selected_asset_id == "asset-1"
    finally:
        host.deleteLater()


def test_keyboard_navigation_follows_the_grid() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    contents = tuple(_content(f"asset-{index}") for index in range(6))
    host, view = _view(contents, width=520, selected="asset-0")
    activated: list[str] = []
    view.asset_activated.connect(activated.append)
    try:
        assert view._columns == 3
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_Right)
        _app().processEvents()
        assert view.selected_asset_id == "asset-1"
        QTest.keyClick(view, Qt.Key.Key_Right)
        _app().processEvents()
        assert view.selected_asset_id == "asset-2"
        # Right at the end of a row stays inside that row.
        QTest.keyClick(view, Qt.Key.Key_Right)
        _app().processEvents()
        assert view.selected_asset_id == "asset-2"
        QTest.keyClick(view, Qt.Key.Key_Down)
        _app().processEvents()
        assert view.selected_asset_id == "asset-5"
        QTest.keyClick(view, Qt.Key.Key_Up)
        _app().processEvents()
        assert view.selected_asset_id == "asset-2"
        QTest.keyClick(view, Qt.Key.Key_Left)
        _app().processEvents()
        assert view.selected_asset_id == "asset-1"
        # Left at the start of a row stays inside that row.
        QTest.keyClick(view, Qt.Key.Key_Home)
        _app().processEvents()
        assert view.selected_asset_id == "asset-0"
        QTest.keyClick(view, Qt.Key.Key_Left)
        _app().processEvents()
        assert view.selected_asset_id == "asset-0"
        QTest.keyClick(view, Qt.Key.Key_End)
        _app().processEvents()
        assert view.selected_asset_id == "asset-5"
        QTest.keyClick(view, Qt.Key.Key_Down)
        _app().processEvents()
        assert view.selected_asset_id == "asset-5"
        QTest.keyClick(view, Qt.Key.Key_Return)
        _app().processEvents()
        assert activated == ["asset-5"]
    finally:
        host.deleteLater()


def test_page_keys_move_about_one_screen_and_clamp_to_the_ends() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    contents = tuple(_content(f"asset-{index}") for index in range(24))
    host, view = _view(contents, width=520, height=220, selected="asset-0")
    try:
        view.setFocus()
        QTest.keyClick(view, Qt.Key.Key_PageDown)
        _app().processEvents()
        assert view.selected_asset_id not in (None, "asset-0")
        QTest.keyClick(view, Qt.Key.Key_PageUp)
        _app().processEvents()
        assert view.selected_asset_id == "asset-0"
        QTest.keyClick(view, Qt.Key.Key_End)
        QTest.keyClick(view, Qt.Key.Key_PageDown)
        _app().processEvents()
        assert view.selected_asset_id == "asset-23"
    finally:
        host.deleteLater()


def test_narrow_panel_keeps_every_asset_action_inside_the_toolbar() -> None:
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QToolButton
    from movix.ui.qt._workspace_media_panel import _WorkspaceMediaPanel

    panel = _WorkspaceMediaPanel(QAction("&Import Media…"), None)
    panel.show()
    try:
        action_names = (
            "movix-media-panel-recheck",
            "movix-media-panel-relink",
            "movix-media-panel-replace",
            "movix-media-panel-reselect-streams",
        )
        for width in (196, 260, 520, 900):
            panel.resize(width, 420)
            _app().processEvents()
            for name in ("movix-media-panel-import",) + action_names:
                button = panel.findChild(QToolButton, name)
                assert button is not None
                assert button.isVisible()
                assert not button.icon().isNull() or name.endswith("import")
                mapped = QRect(
                    button.mapTo(panel, button.rect().topLeft()),
                    button.size(),
                )
                assert panel.rect().contains(mapped), (
                    f"{name} is truncated at panel width {width}"
                )
        panel.resize(196, 420)
        _app().processEvents()
        for name in action_names:
            button = panel.findChild(QToolButton, name)
            assert button.toolButtonStyle() is Qt.ToolButtonStyle.ToolButtonIconOnly
        panel.resize(260, 420)
        _app().processEvents()
        for name in action_names:
            button = panel.findChild(QToolButton, name)
            assert button.toolButtonStyle() is Qt.ToolButtonStyle.ToolButtonIconOnly
        # The bin tree owns a navigation column, so the Asset toolbar — not the
        # whole panel — decides when text labels fit again. A label that would
        # only fit by ellipsis keeps the button in icon-only mode.
        panel.resize(520, 420)
        _app().processEvents()
        for name in action_names:
            button = panel.findChild(QToolButton, name)
            assert (
                button.toolButtonStyle()
                is Qt.ToolButtonStyle.ToolButtonIconOnly
            )
        # Labels come back only where they really fit: the requirement is
        # measured from the buttons themselves, so the test derives a width that
        # can hold them instead of trusting a magic number.
        minimum = panel._actions_text_minimum_width
        assert minimum > 0
        panel.resize(minimum + 220, 420)
        _app().processEvents()
        assert panel._toolbar.width() >= minimum
        for name in action_names:
            button = panel.findChild(QToolButton, name)
            assert (
                button.toolButtonStyle()
                is Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            ), name
        # The bin bar stays one icon per entry at every width.
        for name in (
            "movix-media-panel-bin-create",
            "movix-media-panel-bin-rename",
            "movix-media-panel-bin-delete",
            "movix-media-panel-move-to-bin",
            "movix-media-panel-edit-metadata",
            "movix-media-panel-proxy-mode",
            "movix-media-panel-list-mode",
        ):
            button = panel.findChild(QToolButton, name)
            assert button is not None
            assert (
                button.toolButtonStyle()
                is Qt.ToolButtonStyle.ToolButtonIconOnly
            ), name
            assert not button.icon().isNull(), name
    finally:
        panel.hide()
        panel.deleteLater()
        _app().processEvents()


def _baseline_with_video(
    *,
    coded_width: int,
    coded_height: int,
    aspect: Fraction = Fraction(1, 1),
    rotation: int = 0,
):
    from movix.core import VideoDisplayTransform
    from tests.preflight.expected_media_support import expected_media_baseline

    base = expected_media_baseline()
    signature = replace(
        base.physical_streams[0],
        coded_width_pixels=coded_width,
        coded_height_pixels=coded_height,
        pixel_aspect_ratio=aspect,
        display_transform=VideoDisplayTransform(rotation),
    )
    return replace(base, physical_streams=(signature,))


def _baseline_with_audio() -> object:
    """Fresh observation signature for one confirmed audio-only Stream."""

    from movix.core import (
        PhysicalStreamSignature,
        StreamKind,
        Time,
    )
    from tests.preflight.expected_media_support import expected_media_baseline

    base = expected_media_baseline()
    signature = PhysicalStreamSignature(
        1,
        21,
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
        2,
    )
    return replace(base, physical_streams=(signature,))


def _asset_project(
    path: Path,
    *,
    assets,
):

    project = make_empty_project(name=path.stem, project_id=f"project-{path.stem}")
    for asset in assets:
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


def _media_asset(
    asset_id: str,
    media_path: Path,
    *,
    baseline,
    display_transform=None,
    audio_only: bool = False,
    name: str | None = None,
):
    from movix.core import (
        AudioStream,
        ContainerStreamBinding,
        FrameRate,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        VideoDisplayTransform,
        VideoStream,
    )

    target = local_media_target(str(media_path.resolve()))
    if audio_only:
        streams = (
            AudioStream(
                id=f"{asset_id}-audio",
                duration=Time.seconds(1),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 21),
            ),
        )
    else:
        streams = (
            VideoStream(
                id=f"{asset_id}-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(25),
                display_transform=(
                    display_transform
                    if display_transform is not None
                    else VideoDisplayTransform()
                ),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        )
    from movix.core import Asset

    return Asset(
        id=asset_id,
        name=asset_id if name is None else name,
        semantic_media_target=target,
        expected_media_baseline=baseline,
        streams=streams,
        confirmed_stream_ids=tuple(stream.id for stream in streams),
    )


def _open_media_panel(tmp_path: Path, assets, *, monkeypatch=None):
    from movix.media import AssetObservedMedia
    import movix.media.observation_owner as observation_owner
    from movix.ui.qt import WorkspaceWindow

    by_path = {
        asset.semantic_media_target.normalized_absolute_path: asset
        for asset in assets
    }
    if monkeypatch is not None:

        def observe(_operation_id, target, *, location, **_kwargs):
            asset = by_path[target.normalized_absolute_path]
            return AssetObservedMedia(
                asset.id,
                location,
                asset.expected_media_baseline,
            )

        monkeypatch.setattr(observation_owner, "observe_media_target", observe)

    source = _asset_project(tmp_path / "grid.movix", assets=assets)
    window = WorkspaceWindow()
    window.resize(1_600, 900)
    window.show()
    assert window.open_project(source) is not None
    runtime = window._current_runtime()
    assert runtime is not None
    return window, runtime.media_panel_runtime


def test_portrait_landscape_and_square_assets_get_one_uniform_card_size(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import VideoDisplayTransform

    landscape_media = tmp_path / "landscape.mov"
    portrait_media = tmp_path / "portrait.mov"
    square_media = tmp_path / "square.mov"
    for path in (landscape_media, portrait_media, square_media):
        path.write_bytes(b"media")
    assets = (
        _media_asset(
            "asset-landscape",
            landscape_media,
            baseline=_baseline_with_video(coded_width=1_920, coded_height=1_080),
        ),
        _media_asset(
            "asset-portrait",
            portrait_media,
            baseline=_baseline_with_video(
                coded_width=1_920,
                coded_height=1_080,
                rotation=90,
            ),
            display_transform=VideoDisplayTransform(rotation_degrees_cw=90),
        ),
        _media_asset(
            "asset-square",
            square_media,
            baseline=_baseline_with_video(coded_width=1_000, coded_height=1_000),
        ),
    )
    window, media_runtime = _open_media_panel(tmp_path, assets, monkeypatch=monkeypatch)
    try:
        panel = media_runtime.panel
        _wait_until(
            lambda: panel.projections
            and all(
                projection.status_token == "match"
                for projection in panel.projections
            )
        )
        aspects = {
            projection.asset_id: projection.display_aspect_ratio
            for projection in panel.projections
        }
        assert aspects["asset-landscape"] == Fraction(16, 9)
        assert aspects["asset-portrait"] == Fraction(9, 16)
        assert aspects["asset-square"] == Fraction(1, 1)
        view = panel.asset_view
        landscape = view.card("asset-landscape")
        portrait = view.card("asset-portrait")
        square = view.card("asset-square")
        assert landscape is not None and portrait is not None and square is not None
        # The three assets keep their own display aspect for the thumbnail
        # request and the pointer preview, but every grid card is identical.
        assert (
            landscape._thumbnail.height()
            == square._thumbnail.height()
            == portrait._thumbnail.height()
        )
        assert landscape.height() == portrait.height() == square.height()
        assert len(
            {rect.width() for rect in view._placements.values()}
        ) == 1
        assert len(
            {rect.height() for rect in view._placements.values()}
        ) == 1
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_long_asset_name_is_viewable_on_the_card_and_in_the_tooltip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QLabel

    long_name = (
        "非常长的中文素材名称" * 4 + " long english media name" * 3
    )
    media = tmp_path / "long.mov"
    media.write_bytes(b"media")
    asset = _media_asset(
        "asset-long",
        media,
        baseline=_baseline_with_video(coded_width=1_920, coded_height=1_080),
        name=long_name,
    )
    window, media_runtime = _open_media_panel(
        tmp_path,
        (asset,),
        monkeypatch=monkeypatch,
    )
    try:
        panel = media_runtime.panel
        _wait_until(lambda: panel.projections[0].status_token == "match")
        card = panel.asset_view.card("asset-long")
        assert card is not None
        assert long_name in card.toolTip()
        assert card.accessibleName().startswith(long_name)
        # The persistent detail area is gone; the tooltip is the detail
        # surface.
        assert panel.findChild(QLabel, "movix-media-asset-details") is None
        name_label = card.findChild(
            QLabel,
            "movix-media-asset-card-name",
        )
        assert name_label is not None
        assert name_label.text().count("\n") <= 1
        assert name_label.text().endswith("…")
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_audio_only_asset_uses_a_bounded_placeholder_card(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audio_media = tmp_path / "music.wav"
    audio_media.write_bytes(b"media")
    asset = _media_asset(
        "asset-audio",
        audio_media,
        baseline=_baseline_with_audio(),
        audio_only=True,
    )
    window, media_runtime = _open_media_panel(tmp_path, (asset,), monkeypatch=monkeypatch)
    try:
        panel = media_runtime.panel
        _wait_until(
            lambda: panel.projections
            and panel.projections[0].thumbnail_state == "audio_only"
        )
        projection = panel.projections[0]
        assert projection.display_aspect_ratio is None
        card = panel.asset_view.card("asset-audio")
        assert card is not None
        assert card._thumbnail.height() > 0
        assert card._thumbnail._placeholder_token == "audio"
        assert projection.placeholder_token == "audio"
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_late_thumbnail_delivery_does_not_reorder_cards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import AssetObservedMedia
    import movix.media.observation_owner as observation_owner

    media_paths = []
    for index in range(3):
        media = tmp_path / f"clip-{index}.mov"
        media.write_bytes(b"media")
        media_paths.append(media)
    assets = tuple(
        _media_asset(
            f"asset-{index}",
            media,
            baseline=_baseline_with_video(
                coded_width=1_920 if index != 1 else 1_080,
                coded_height=1_080 if index != 1 else 1_920,
            ),
        )
        for index, media in enumerate(media_paths)
    )
    by_path = {
        asset.semantic_media_target.normalized_absolute_path: asset
        for asset in assets
    }
    release = Event()
    delivered = Event()

    def observe(_operation_id, target, *, location, **_kwargs):
        asset = by_path[target.normalized_absolute_path]
        if asset.id == "asset-0":
            delivered.set()
            assert release.wait(5)
        return AssetObservedMedia(asset.id, location, asset.expected_media_baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)
    source = _asset_project(tmp_path / "late.movix", assets=assets)
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_400, 860)
    window.show()
    try:
        assert window.open_project(source) is not None
        runtime = window._current_runtime()
        assert runtime is not None
        panel = runtime.media_panel_runtime.panel
        _wait_until(lambda: any(p.status_token == "match" for p in panel.projections))
        order_before = panel.asset_view.asset_ids()
        identity_before = {
            asset_id: panel.asset_view.card(asset_id)
            for asset_id in order_before
        }
        placements_before = dict(panel.asset_view._placements)
        release.set()
        _wait_until(delivered.is_set)
        _wait_until(
            lambda: panel.projections
            and all(p.status_token != "checking" for p in panel.projections)
        )
        assert panel.asset_view.asset_ids() == order_before
        for asset_id, card in identity_before.items():
            assert panel.asset_view.card(asset_id) is card
        assert dict(panel.asset_view._placements) == placements_before
    finally:
        release.set()
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_media_panel_keeps_project_and_timeline_state_untouched_by_layout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import create_project_semantic_snapshot

    media = tmp_path / "state.mov"
    media.write_bytes(b"media")
    asset = _media_asset(
        "asset-state",
        media,
        baseline=_baseline_with_video(coded_width=1_920, coded_height=1_080),
    )
    window, media_runtime = _open_media_panel(tmp_path, (asset,), monkeypatch=monkeypatch)
    try:
        panel = media_runtime.panel
        _wait_until(lambda: panel.projections[0].status_token == "match")
        tab = window.workspace.observe().tabs[0]
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        before = session.observe()
        before_snapshot = create_project_semantic_snapshot(before.project)
        for width in (196, 900, 320):
            window.resize(width, 700)
            _app().processEvents()
        panel.asset_view.setFocus()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        # Media focus `Delete` only requests the formal removal entry; the
        # modal review is stubbed so this layout test keeps asserting that the
        # key never mutates the Project or reaches Timeline deletion.
        monkeypatch.setattr(window, "_remove_media_asset", lambda *_args: None)
        QTest.keyClick(panel.asset_view, Qt.Key.Key_Down)
        QTest.keyClick(panel.asset_view, Qt.Key.Key_Delete)
        _app().processEvents()
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == before_snapshot
        assert after.state == before.state
        assert after.editing == before.editing
        assert media_runtime.selected_asset_id == "asset-state"
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def _artifact_content(
    asset_id: str,
    *,
    artifact: object | None,
    aspect: Fraction | None = Fraction(16, 9),
    placeholder_token: str = "video",
):
    return _content(
        asset_id,
        aspect=aspect,
        artifact=artifact,
        placeholder_token=placeholder_token,
    )



def test_derived_display_images_are_bounded_by_the_visible_band() -> None:
    contents = tuple(
        _artifact_content(
            f"asset-{index}",
            artifact=_thumbnail_artifact(
                width_pixels=32,
                height_pixels=18,
                asset_id=f"asset-{index}",
                color=(120, 30, 40),
            ),
        )
        for index in range(12)
    )
    host, view = _view(contents, width=400, height=220)
    try:
        regions = {
            asset_id: view.card(asset_id)._thumbnail
            for asset_id in view.asset_ids()
        }
        # One shared artifact per Asset identity. Only the visible display band
        # may hold a derived image, so far fewer than every card is resident.
        for content in contents:
            region = regions[content.asset_id]
            assert region._artifact is content.thumbnail_artifact
        assert len(
            [
                asset_id
                for asset_id, region in regions.items()
                if region._scaled is not None
            ]
        ) < len(contents)
        for asset_id in view.asset_ids():
            view.card(asset_id).grab()
        holders = [
            asset_id
            for asset_id, region in regions.items()
            if region._scaled is not None
        ]
        assert 0 < len(holders) < len(contents)
        bar = view.verticalScrollBar()
        bar.setValue(bar.maximum())
        _app().processEvents()
        view.card("asset-11").grab()
        holders = [
            asset_id
            for asset_id, region in regions.items()
            if region._scaled is not None
        ]
        # Only the cards inside the visible display band keep a derived image;
        # the band is a small fixed multiples of the viewport, not the Asset
        # count.
        band = view._display_band(bar.value(), view.viewport().size())
        expected = [
            asset_id
            for asset_id in view.asset_ids()
            if view._placements[asset_id].intersects(band)
        ]
        assert set(holders) <= set(expected)
        assert "asset-11" in holders
        assert len(holders) < len(contents)
    finally:
        host.deleteLater()


def test_offscreen_card_rederives_from_the_same_artifact() -> None:
    from PySide6.QtGui import QColor

    artifact = _thumbnail_artifact(
        width_pixels=32,
        height_pixels=18,
        asset_id="asset-image",
        color=(120, 30, 40),
    )
    contents = tuple(
        _artifact_content(f"asset-{index}", artifact=artifact)
        for index in range(12)
    )
    host, view = _view(contents, width=400, height=220)
    try:
        region = view.card("asset-0")._thumbnail
        view.card("asset-0").grab()
        assert region._scaled is not None
        bar = view.verticalScrollBar()
        bar.setValue(bar.maximum())
        _app().processEvents()
        assert region._scaled is None
        assert region._artifact is artifact
        bar.setValue(0)
        _app().processEvents()
        view.card("asset-0").grab()
        assert region._scaled is not None
        size, image = region._scaled
        assert not image.isNull()
        assert size.width() <= region.width()
        assert size.height() <= region.height()
        center = image.pixelColor(image.width() // 2, image.height() // 2)
        assert center == QColor(120, 30, 40)
    finally:
        host.deleteLater()


def test_region_keeps_no_full_size_copy_of_the_artifact() -> None:
    artifact = _thumbnail_artifact(
        width_pixels=512,
        height_pixels=288,
        asset_id="asset-big",
        color=(10, 20, 30),
    )
    host, view = _view(
        (_artifact_content("asset-big", artifact=artifact),),
        width=300,
        height=240,
    )
    try:
        region = view.card("asset-big")._thumbnail
        assert not hasattr(region, "_image")
        view.card("asset-big").grab()
        assert region._scaled is not None
        size, image = region._scaled
        assert size.width() < artifact.width_pixels
        assert size.height() < artifact.height_pixels
        assert image.width() <= region.width()
        assert image.height() <= region.height()
    finally:
        host.deleteLater()


def test_hidden_view_releases_derived_display_images() -> None:
    contents = tuple(
        _artifact_content(
            f"asset-{index}",
            artifact=_thumbnail_artifact(
                width_pixels=32,
                height_pixels=18,
                asset_id=f"asset-{index}",
                color=(1, 2, 3),
            ),
        )
        for index in range(4)
    )
    host, view = _view(contents, width=420, height=240)
    try:
        for asset_id in view.asset_ids():
            view.card(asset_id).grab()
        assert any(
            view.card(asset_id)._thumbnail._scaled is not None
            for asset_id in view.asset_ids()
        )
        host.hide()
        _app().processEvents()
        assert all(
            view.card(asset_id)._thumbnail._scaled is None
            for asset_id in view.asset_ids()
        )
        host.show()
        _app().processEvents()
        view.card("asset-0").grab()
        assert view.card("asset-0")._thumbnail._scaled is not None
    finally:
        host.deleteLater()


def test_removed_asset_card_drops_its_display_image_and_artifact() -> None:
    contents = tuple(
        _artifact_content(
            f"asset-{index}",
            artifact=_thumbnail_artifact(
                width_pixels=32,
                height_pixels=18,
                asset_id=f"asset-{index}",
                color=(9, 8, 7),
            ),
        )
        for index in range(3)
    )
    host, view = _view(contents, width=420, height=240)
    try:
        stale = view.card("asset-1")
        stale.grab()
        assert stale._thumbnail._scaled is not None
        view.set_contents(
            tuple(
                content
                for content in contents
                if content.asset_id != "asset-1"
            ),
            selected_asset_id=None,
        )
        _app().processEvents()
        assert view.card("asset-1") is None
        assert stale._thumbnail._artifact is None
        assert stale._thumbnail._scaled is None
        assert stale.isHidden()
        assert all(
            view.card(asset_id)._thumbnail._artifact is not None
            for asset_id in view.asset_ids()
        )
    finally:
        host.deleteLater()


def test_invalidated_thumbnail_releases_the_previous_display_image() -> None:
    artifact = _thumbnail_artifact(
        width_pixels=32,
        height_pixels=18,
        asset_id="asset-invalidated",
        color=(5, 6, 7),
    )
    content = _artifact_content("asset-invalidated", artifact=artifact)
    host, view = _view((content,), width=300, height=240)
    try:
        region = view.card("asset-invalidated")._thumbnail
        view.card("asset-invalidated").grab()
        assert region._scaled is not None
        invalidated = replace(
            content,
            thumbnail_artifact=None,
            placeholder_token="decode_failure",
        )
        view.set_contents((invalidated,), selected_asset_id=None)
        _app().processEvents()
        assert region._artifact is None
        assert region._scaled is None
        assert region._placeholder_token == "decode_failure"
    finally:
        host.deleteLater()


def test_view_keeps_one_artifact_reference_per_asset_not_per_paint() -> None:
    contents = tuple(
        _artifact_content(
            f"asset-{index}",
            artifact=_thumbnail_artifact(
                width_pixels=32,
                height_pixels=18,
                asset_id=f"asset-{index}",
                color=(4, 4, 4),
            ),
        )
        for index in range(6)
    )
    host, view = _view(contents, width=420, height=240)
    try:
        for _ in range(3):
            for asset_id in view.asset_ids():
                view.card(asset_id).grab()
        artifacts = [
            view.card(asset_id)._thumbnail._artifact
            for asset_id in view.asset_ids()
        ]
        assert all(
            artifact is contents[index].thumbnail_artifact
            for index, artifact in enumerate(artifacts)
        )
        assert len({id(artifact) for artifact in artifacts}) == len(contents)
    finally:
        host.deleteLater()


def _real_media_assets(directory: Path, count: int):
    """Copy one real fixture so every Asset can produce a real artifact."""

    import shutil

    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        probe_local_media,
    )

    fixture = (
        Path(__file__).parents[1] / "fixtures" / "media" / "video_only.mp4"
    ).resolve()
    project = make_empty_project(
        name="Grid lifecycle",
        project_id="grid-lifecycle",
    )
    assets = []
    for index in range(count):
        media = directory / f"clip-{index}.mp4"
        shutil.copy2(fixture, media)
        assets.append(
            import_probed_asset(
                project,
                probe_local_media(
                    media,
                    cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
                ),
                asset_id=f"asset-{index}",
                name=f"Clip {index}",
                semantic_media_target=local_media_target(str(media)),
                confirmed_stream_ids=("video-stream-0",),
            )
        )
    source = directory / "grid-lifecycle.movix"
    project.save_json(source)
    return source, project, assets


def test_view_band_never_requests_thumbnails_the_owner_already_served(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import RepresentativeThumbnailOwner
    from movix.ui.qt import WorkspaceWindow

    calls = {"count": 0}
    original = RepresentativeThumbnailOwner.subscribe

    def counting_subscribe(self, request, callback):
        calls["count"] += 1
        return original(self, request, callback)

    monkeypatch.setattr(
        RepresentativeThumbnailOwner,
        "subscribe",
        counting_subscribe,
    )
    # Enough assets that the now full-height Media column still has to
    # scroll: the view-band assertion needs a card that really leaves the
    # visible band after scrolling to the bottom. The band keeps one viewport
    # of margin above the scroll position, so the grid has to overflow by more
    # than two viewports at the current minimum window width.
    source, _project, assets = _real_media_assets(tmp_path, 14)
    window = WorkspaceWindow()
    window.resize(1_400, 860)
    window.show()
    try:
        assert window.open_project(source) is not None
        runtime = window._current_runtime()
        assert runtime is not None
        panel = runtime.media_panel_runtime.panel
        _wait_until(
            lambda: panel.projections
            and all(
                projection.thumbnail_state == "ready"
                for projection in panel.projections
            ),
            timeout_seconds=30.0,
        )
        for projection in panel.projections:
            region = panel.asset_view.card(projection.asset_id)._thumbnail
            assert region._artifact is projection.thumbnail_artifact
        served = calls["count"]
        assert served == len(assets)
        view = panel.asset_view
        view.card(assets[0].id).grab()
        assert view.card(assets[0].id)._thumbnail._scaled is not None
        # Legal widths only: the window cannot go below its documented
        # 1200x720 minimum, and a resize must still re-derive the fitted image
        # from the owned artifact instead of keeping a stale one.
        for width in (1_200, 1_600, 1_280):
            window.resize(width, 700)
            _app().processEvents()
        bar = view.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.maximum())
        _app().processEvents()
        assert view.card(assets[0].id)._thumbnail._scaled is None
        bar.setValue(0)
        _app().processEvents()
        view.card(assets[0].id).grab()
        assert view.card(assets[0].id)._thumbnail._scaled is not None
        assert calls["count"] == served
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def _hover(card) -> None:
    """Move the real pointer over one card and let Qt raise its tooltip."""

    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    QTest.mouseMove(card, card.rect().topLeft() + QPoint(2, 2))
    QTest.mouseMove(card, card.rect().center())
    _app().processEvents()


def _visible_tooltip_text() -> str:
    """Text of a tooltip that is really on screen, or an empty string.

    ``QToolTip.text()`` keeps returning the last label's text long after that
    label was hidden, so the visible top-level ``QTipLabel`` is the honest
    oracle for "a tooltip is covering the panel right now".
    """

    from PySide6.QtWidgets import QApplication, QToolTip

    visible = any(
        widget.metaObject().className() == "QTipLabel" and widget.isVisible()
        for widget in QApplication.topLevelWidgets()
    )
    return QToolTip.text() if visible else ""


def _wait_for_tooltip_text(
    expected: str,
    *,
    timeout_seconds: float = 3.0,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    observed = _visible_tooltip_text()
    while observed != expected:
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"visible tooltip text {observed!r} never became {expected!r}"
            )
        _app().processEvents()
        time.sleep(0.005)
        observed = _visible_tooltip_text()
    _app().processEvents()


def test_status_and_thumbnail_delivery_never_move_a_card() -> None:
    contents = tuple(_content(f"asset-{index}") for index in range(5))
    host, view = _view(contents, width=420, height=240)
    try:
        before = dict(view._placements)
        refreshed = tuple(
            replace(
                content,
                name=content.name + " extra words" * 6,
                status_token="decode_failure",
                status_text="Decode failure - Thumbnail decode failed",
                placeholder_token="decode_failure",
                thumbnail_artifact=(
                    _thumbnail_artifact(
                        width_pixels=32,
                        height_pixels=18,
                        asset_id=content.asset_id,
                    )
                    if content.asset_id == "asset-1"
                    else None
                ),
            )
            for content in contents
        )
        view.set_contents(refreshed, selected_asset_id="asset-1")
        _app().processEvents()
        assert dict(view._placements) == before
        assert view.selected_asset_id == "asset-1"
        assert view.card("asset-1").height() == view.card("asset-0").height()
    finally:
        host.deleteLater()


def test_hover_shows_the_asset_detail_and_dragging_suppresses_it() -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    host, view = _view((_content("asset-0"),), width=420)
    started: list[str] = []
    released: list[object] = []
    view.drag_started.connect(started.append)
    view.drag_released.connect(released.append)
    try:
        card = view.card("asset-0")
        assert card is not None
        tooltip = card.toolTip()
        assert tooltip
        _hover(card)
        _wait_for_tooltip_text(tooltip)
        QTest.mousePress(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        QTest.mouseMove(
            card,
            card.rect().center()
            + QPoint(QApplication.startDragDistance() + 8, 0),
        )
        _app().processEvents()
        assert started == ["asset-0"]
        # Every visible sub-region loses its tooltip for the whole drag, so no
        # native tip can pop over the follow-pointer card or the Clip ghost.
        assert card.toolTip() == ""
        assert card._thumbnail.toolTip() == ""
        assert card._status.toolTip() == ""
        _wait_for_tooltip_text("")
        QTest.mouseRelease(
            card,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            card.rect().center(),
        )
        _app().processEvents()
        assert len(released) == 1
        assert card.toolTip() == tooltip
        assert card._thumbnail.toolTip() == tooltip
    finally:
        host.deleteLater()


def test_scroll_removal_and_hide_clear_a_visible_tooltip() -> None:
    contents = tuple(_content(f"asset-{index}") for index in range(12))
    host, view = _view(contents, width=196, height=200)
    try:
        card = view.card("asset-0")
        assert card is not None
        tooltip = card.toolTip()
        _hover(card)
        _wait_for_tooltip_text(tooltip)
        bar = view.verticalScrollBar()
        bar.setValue(bar.maximum())
        _app().processEvents()
        _wait_for_tooltip_text("")
        bar.setValue(0)
        _app().processEvents()
        _hover(view.card("asset-0"))
        _wait_for_tooltip_text(tooltip)
        # Removing the hovered Asset must not leave its tip behind.
        view.set_contents(
            tuple(
                content
                for content in contents
                if content.asset_id != "asset-0"
            ),
            selected_asset_id=None,
        )
        _app().processEvents()
        _wait_for_tooltip_text("")
        remaining = view.card("asset-1")
        assert remaining is not None
        _hover(remaining)
        _wait_for_tooltip_text(remaining.toolTip())
        # Hiding the view is the tab-switch/close boundary.
        view.hide()
        _app().processEvents()
        _wait_for_tooltip_text("")
    finally:
        host.deleteLater()


def test_persistent_details_area_is_gone_and_the_tooltip_is_the_detail(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QLabel

    media = tmp_path / "detail.mov"
    media.write_bytes(b"media")
    asset = _media_asset(
        "asset-detail",
        media,
        baseline=_baseline_with_video(coded_width=1_920, coded_height=1_080),
    )
    window, media_runtime = _open_media_panel(
        tmp_path,
        (asset,),
        monkeypatch=monkeypatch,
    )
    try:
        panel = media_runtime.panel
        _wait_until(lambda: panel.projections[0].status_token == "match")
        # The Media Panel keeps no persistent Asset detail area any more; the
        # card hover tooltip is the detail surface and the grid owns the space.
        assert panel.findChild(QLabel, "movix-media-asset-details") is None
        projection = panel.projections[0]
        card = panel.asset_view.card("asset-detail")
        assert card is not None
        tooltip = card.toolTip()
        for value in (
            projection.name,
            projection.full_path,
            projection.stream_summary,
            projection.stream_identity_summary,
            projection.duration_summary,
            projection.status_text,
            projection.recovery_text,
        ):
            assert value in tooltip
        accessible = card.accessibleName()
        assert projection.full_path in accessible
        assert projection.recovery_text in accessible
        # The card itself still shows the identity and the status icon.
        status = card.findChild(QLabel, "movix-media-asset-card-status")
        assert status is not None
        assert status.text()
        assert projection.status_text in status.text()
        icon = card.findChild(QLabel, "movix-media-asset-card-status-icon")
        assert icon is not None and not icon.pixmap().isNull()
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_tooltip_escapes_user_names_and_paths_instead_of_markup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    name = "<b>a & b</b>"
    media = tmp_path / "a & b (take 2).mov"
    media.write_bytes(b"media")
    asset = _media_asset(
        "asset-escape",
        media,
        baseline=_baseline_with_video(coded_width=1_920, coded_height=1_080),
        name=name,
    )
    window, media_runtime = _open_media_panel(
        tmp_path,
        (asset,),
        monkeypatch=monkeypatch,
    )
    try:
        panel = media_runtime.panel
        _wait_until(lambda: panel.projections[0].status_token == "match")
        card = panel.asset_view.card("asset-escape")
        assert card is not None
        tooltip = card.toolTip()
        assert "&lt;b&gt;a &amp; b&lt;/b&gt;" in tooltip
        assert "a &amp; b (take 2).mov" in tooltip
        # Only the one intentional bold tag survives; the user value never
        # becomes markup.
        assert tooltip.count("<b>") == 1
        assert "<b>a & b</b>" not in tooltip
        # Accessible text stays plain, so it keeps the raw user value.
        assert name in card.accessibleName()
        assert (
            str(media.resolve()).replace("\\", "/")
            in card.accessibleName()
        )
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()


def test_semantic_driver_hover_scroll_and_resize_keep_the_grid_stable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.ui.support.semantic import WorkspaceDriver

    assets = []
    for index in range(6):
        media = tmp_path / f"semantic-{index}.mov"
        media.write_bytes(b"media")
        assets.append(
            _media_asset(
                f"asset-{index}",
                media,
                baseline=_baseline_with_video(
                    coded_width=1_920,
                    coded_height=1_080,
                ),
                name=f"Semantic {index}",
            )
        )
    window, media_runtime = _open_media_panel(
        tmp_path,
        tuple(assets),
        monkeypatch=monkeypatch,
    )
    try:
        panel = media_runtime.panel
        _wait_until(
            lambda: panel.projections
            and all(
                projection.status_token == "match"
                for projection in panel.projections
            )
        )
        driver = WorkspaceDriver(window, application=_app())
        driver.process_events()
        media_driver = driver.media_panel()
        media_driver.select_asset("asset-2")
        media_driver.hover_asset("asset-2")
        projection = media_driver.row("asset-2")
        tooltip = media_driver.asset_tooltip("asset-2")
        for value in (
            projection.full_path,
            projection.name,
            projection.stream_identity_summary,
            projection.duration_summary,
            projection.status_text,
            projection.recovery_text,
        ):
            assert value in tooltip
        accessible = media_driver.asset_accessible_name("asset-2")
        assert projection.full_path in accessible
        assert projection.recovery_text in accessible
        # One uniform card size, still inside the panel width.
        rects = media_driver.asset_card_rects()
        assert len(
            {(rect.width(), rect.height()) for rect in rects.values()}
        ) == 1
        viewport_width = panel.asset_view.viewport().width()
        assert all(
            rect.x() + rect.width() <= viewport_width
            for rect in rects.values()
        )
        media_driver.scroll_asset_grid_to_bottom()
        last = panel.asset_view.card("asset-5")
        assert last is not None and last.isVisible()
        assert panel.asset_view.viewport().rect().intersects(last.geometry())
        assert media_runtime.selected_asset_id == "asset-2"
        window.resize(260, 700)
        _app().processEvents()
        assert media_runtime.selected_asset_id == "asset-2"
        assert media_driver.asset_grid_columns() >= 1
        resized = media_driver.asset_card_rects()
        assert len(
            {(rect.width(), rect.height()) for rect in resized.values()}
        ) == 1
    finally:
        window.hide()
        window.deleteLater()
        _app().processEvents()
