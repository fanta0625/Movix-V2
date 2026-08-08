from __future__ import annotations

import json
import importlib.util
from dataclasses import replace

import pytest


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)


def _window():
    from movix.ui.qt.product_shell import WorkspaceWindow

    return WorkspaceWindow()


def _window_from_workspace(workspace):
    from movix.ui.qt.product_shell import WorkspaceWindow

    return WorkspaceWindow(workspace)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    return application


def _write_legacy_project(path):
    path.write_text(
        json.dumps(
            {
                "schema": "movix.project.v0.2",
                "id": "welcome-legacy-project",
                "name": "Legacy Welcome",
                "assets": [],
                "timelines": [],
                "main_timeline_id": None,
                "metadata": {},
            }
        ),
        encoding="utf-8",
    )


def _assert_welcome_empty(window):
    state = window.workspace.observe()
    assert state.tabs == ()
    assert state.current_tab_id is None
    assert window._page_host.currentWidget() is window._welcome_page


def _assert_editor_tabs(window, tab_ids, current_tab_id):
    tab_ids = tuple(tab_ids)
    state = window.workspace.observe()
    assert tuple(tab.tab_id for tab in state.tabs) == tuple(tab_ids)
    assert state.current_tab_id == current_tab_id
    assert window._page_host.currentWidget() is window.tab_widget
    assert window.tab_widget.count() == len(tab_ids)


@pytest.fixture(autouse=True)
def _confirm_default_program_settings(monkeypatch: pytest.MonkeyPatch):
    """Keep lifecycle tests non-interactive like the existing window contract tests."""
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt import product_shell
    from movix.ui.qt._workspace_program_settings import _ProgramSettingsDialog

    class _ConfirmedLandscapeDialog(_ProgramSettingsDialog):
        def exec(self):
            if not self.fields.rate_numerator.text():
                self.fields.rate_numerator.setText("30")
                self.fields.rate_denominator.setText("1")
            self.landscape.click()
            if not self.canvas_confirmed:
                self.confirm()
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        product_shell,
        "_ProgramSettingsDialog",
        _ConfirmedLandscapeDialog,
    )


def test_empty_active_workspace_projects_welcome_and_focuses_new():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _window()

    assert window.workspace.observe().status.value == "active"
    assert window.workspace.observe().tabs == ()
    assert window._page_host.currentWidget() is window._welcome_page
    assert window._welcome_page.accessibleName() == "Movix Welcome"
    assert window._welcome_page.new_button.accessibleName() == "New Project"
    assert window._welcome_page.open_button.accessibleName() == "Open Project"

    window.show()
    window._welcome_page.focus_primary_action()
    assert window.focusWidget() is window._welcome_page.new_button
    QTest.keyClick(window._welcome_page.new_button, Qt.Key.Key_Tab)
    assert window.focusWidget() is window._welcome_page.open_button


def test_welcome_buttons_share_visual_layer_and_reverse_without_geometry_motion():
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    window = _window()
    window.show()
    _app().processEvents()
    new_visual = window._welcome_page._new_visual
    open_visual = window._welcome_page._open_visual

    assert type(new_visual) is type(open_visual)
    assert new_visual.objectName() == open_visual.objectName() == (
        "movix-welcome-action-visual"
    )
    assert new_visual.button is window._welcome_page.new_button
    assert open_visual.button is window._welcome_page.open_button
    assert new_visual.button.styleSheet() == open_visual.button.styleSheet() == ""
    assert not new_visual._hover_overlay.isVisible()
    assert not new_visual._pressed_overlay.isVisible()
    assert not open_visual._hover_overlay.isVisible()
    assert not open_visual._pressed_overlay.isVisible()
    new_size = new_visual.size()
    open_size = open_visual.size()
    open_position = open_visual.pos()
    assert new_size.height() == open_size.height()
    assert new_size.height() >= new_visual._MINIMUM_HEIGHT

    QTest.mouseMove(new_visual.button, QPoint(4, 4))
    QTest.qWait(60)
    assert 0.0 < new_visual._hover_progress < 1.0
    QTest.qWait(new_visual._ANIMATION_MS + 40)
    assert new_visual._hover_progress == 1.0
    assert new_visual.size() == new_size
    assert open_visual.size() == open_size
    assert open_visual.pos() == open_position

    new_visual._set_hover_progress(0.63)
    stable_geometry = new_visual.geometry()
    stable_button_geometry = new_visual.button.geometry()
    stable_overlay_geometry = new_visual._hover_overlay.geometry()
    new_visual._start_hover_animation(False)
    assert new_visual._hover_animation.startValue() == pytest.approx(0.63)
    QTest.qWait(40)
    assert 0.0 < new_visual._hover_progress < 0.63
    QTest.qWait(new_visual._ANIMATION_MS + 40)
    assert new_visual._hover_progress == 0.0
    assert not new_visual._hover_overlay.isVisible()
    assert new_visual.geometry() == stable_geometry
    assert new_visual.button.geometry() == stable_button_geometry
    assert new_visual._hover_overlay.geometry() == stable_overlay_geometry
    assert new_visual.childAt(QPoint(4, 4)) is new_visual.button


def test_welcome_hover_uses_one_overlay_with_continuous_diagonal_opacity_masks():
    import math

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGradient
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    window = _window()
    window.show()
    _app().processEvents()
    visual = window._welcome_page._new_visual
    effect = visual._hover_opacity_effect

    assert isinstance(effect, QGraphicsOpacityEffect)
    assert visual._hover_overlay.graphicsEffect() is effect
    assert visual.graphicsEffect() is None
    assert visual.button.graphicsEffect() is None
    assert visual._pressed_overlay.graphicsEffect() is None
    assert effect.opacity() == 1.0

    visual._set_hover_progress(0.0)
    assert not visual._hover_overlay.isVisible()
    assert effect.opacityMask().style() is Qt.BrushStyle.NoBrush

    projected_fronts = []
    for progress in (0.25, 0.5, 0.75):
        visual._set_hover_progress(progress)
        gradient = visual._hover_mask_gradient()
        assert gradient is not None
        assert visual._hover_overlay.isVisible()
        assert visual._hover_overlay.geometry() == visual.rect()
        assert visual._hover_overlay.mask().isEmpty()
        assert effect.opacityMask().style() is not Qt.BrushStyle.NoBrush
        assert effect.opacityMask().gradient() is not None
        assert gradient.coordinateMode() is QGradient.CoordinateMode.LogicalMode
        assert [(position, color.alpha()) for position, color in gradient.stops()] == [
            (0.0, 255),
            (1.0, 0),
        ]
        edge_width = math.hypot(
            gradient.finalStop().x() - gradient.start().x(),
            gradient.finalStop().y() - gradient.start().y(),
        )
        assert edge_width == pytest.approx(visual._SOFT_EDGE_WIDTH)
        top, bottom = visual._hover_front_positions()
        middle = (top + bottom) / 2.0
        assert top > middle > bottom
        assert middle == pytest.approx(progress * visual.width())
        projected_fronts.append(middle)

    assert projected_fronts == sorted(projected_fronts)
    visual._set_hover_progress(1.0)
    assert visual._hover_overlay.isVisible()
    assert visual._hover_overlay.geometry() == visual.rect()
    assert visual._hover_overlay.mask().isEmpty()
    assert effect.opacityMask().style() is Qt.BrushStyle.NoBrush


def test_welcome_hover_boundary_moves_continuously_across_adjacent_frames():
    window = _window()
    window.show()
    _app().processEvents()
    visual = window._welcome_page._new_visual

    centers = []
    for frame in range(20, 81):
        visual._set_hover_progress(frame / 100.0)
        top, bottom = visual._hover_front_positions()
        centers.append((top + bottom) / 2.0)

    frame_moves = [later - earlier for earlier, later in zip(centers, centers[1:])]
    assert all(move > 0.0 for move in frame_moves)
    assert max(frame_moves) - min(frame_moves) < 1e-9


def test_welcome_hover_mask_reprojects_after_resize_and_dpi_change(monkeypatch):
    from PySide6.QtCore import QEvent

    window = _window()
    window.show()
    _app().processEvents()
    visual = window._welcome_page._new_visual
    original_size = visual.size()
    visual._set_hover_progress(0.5)
    original_gradient = visual._hover_mask_gradient()
    assert original_gradient is not None
    original_edge_width = original_gradient.finalStop() - original_gradient.start()

    visual.resize(visual.width() + 80, visual.height())
    resized_gradient = visual._hover_mask_gradient()
    assert resized_gradient is not None
    assert visual._hover_overlay.geometry() == visual.rect()
    assert resized_gradient.start().x() != original_gradient.start().x()
    assert resized_gradient.finalStop() - resized_gradient.start() == original_edge_width

    calls = []
    update_mask = visual._update_hover_opacity_mask

    def record_update():
        calls.append(visual.devicePixelRatioF())
        update_mask()

    monkeypatch.setattr(visual, "_update_hover_opacity_mask", record_update)
    _app().sendEvent(visual, QEvent(QEvent.Type.DevicePixelRatioChange))
    assert calls
    visual.resize(original_size)
    _app().processEvents()


def test_welcome_pressed_stops_hover_and_uses_only_pressed_rounding():
    from PySide6.QtCore import QAbstractAnimation, QPoint
    from PySide6.QtGui import QRegion

    window = _window()
    window.show()
    _app().processEvents()
    visual = window._welcome_page._new_visual
    visual._set_hover_progress(0.5)
    visual._start_hover_animation(True)
    visual._show_pressed()

    assert visual._hover_animation.state() is QAbstractAnimation.State.Stopped
    assert visual._pressed_overlay.geometry() == visual.rect()
    assert isinstance(visual._pressed_overlay.mask(), QRegion)
    assert visual._pressed_overlay.mask() == visual._rounded_region()
    assert visual._pressed_overlay.isVisible()
    assert not visual._hover_overlay.isVisible()
    assert visual._hover_overlay.mask().isEmpty()
    assert visual.childAt(QPoint(4, 4)) is visual.button


def test_welcome_visual_animation_is_aborted_and_reset_when_disabled():
    from PySide6.QtCore import QAbstractAnimation
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest

    window = _window()
    window.show()
    _app().processEvents()
    visual = window._welcome_page._new_visual
    stable_size = visual.size()
    QTest.mouseMove(visual.button, QPoint(4, 4))
    QTest.qWait(40)
    assert visual._hover_progress > 0.0

    action = window._actions["new"]
    action.setEnabled(False)
    assert visual._hover_animation.state() is QAbstractAnimation.State.Stopped
    assert visual._hover_progress == 0.0
    assert not visual._hover_overlay.isVisible()
    assert not visual.isEnabled()
    assert not visual.button.isEnabled()
    assert visual.size() == stable_size

    action.setEnabled(True)
    assert visual.isEnabled()
    assert visual.button.isEnabled()
    assert visual._hover_progress == 0.0
    assert not visual._hover_overlay.isVisible()
    assert not visual._pressed_overlay.isVisible()
    assert visual.size() == stable_size

    action.setVisible(False)
    assert visual.isHidden()
    action.setVisible(True)
    assert visual.isVisible()
    assert visual.button.isVisible()


def test_welcome_visual_layer_does_not_take_input_or_define_paint_or_qss():
    import inspect

    from movix.ui.qt import _welcome_page

    source = inspect.getsource(_welcome_page)
    assert "def paintEvent" not in source
    assert "setStyleSheet" not in source
    assert "_hover_feather" not in source
    assert "_feather_projection" not in source
    assert "_hover_region" not in source
    assert "_hover_overlay.setMask" not in source
    assert "QGraphicsOpacityEffect" in source
    assert "setOpacityMask" in source
    assert source.count("QAction") == 3


def test_welcome_buttons_use_transparent_button_layers_and_stable_corner_rules():
    from PySide6.QtCore import Qt
    from movix.ui.qt.semantic_theme import _load_theme_resources

    window = _window()
    style_sheet = _load_theme_resources()[1]
    new_visual = window._welcome_page._new_visual
    open_visual = window._welcome_page._open_visual

    assert style_sheet.count("QWidget#movix-welcome-action-visual") >= 2
    assert "qlineargradient" in style_sheet
    assert "#275DFF" in style_sheet
    assert "QPushButton#movix-welcome-new" in style_sheet
    assert "QPushButton#movix-welcome-open" in style_sheet
    assert new_visual.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    assert open_visual.testAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    assert new_visual.button.testAttribute(
        Qt.WidgetAttribute.WA_TransparentForMouseEvents
    ) is False
    assert new_visual._hover_overlay.testAttribute(
        Qt.WidgetAttribute.WA_StyledBackground
    )
    assert new_visual._pressed_overlay.testAttribute(
        Qt.WidgetAttribute.WA_StyledBackground
    )
    assert new_visual._hover_overlay.testAttribute(
        Qt.WidgetAttribute.WA_TransparentForMouseEvents
    )
    assert new_visual._pressed_overlay.testAttribute(
        Qt.WidgetAttribute.WA_TransparentForMouseEvents
    )
    assert new_visual._hover_overlay.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert new_visual._pressed_overlay.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert new_visual.size().height() == open_visual.size().height()
    assert new_visual.minimumHeight() == new_visual._MINIMUM_HEIGHT
    assert open_visual.minimumHeight() == open_visual._MINIMUM_HEIGHT
    assert new_visual.button.minimumHeight() == new_visual._MINIMUM_HEIGHT
    assert open_visual.button.minimumHeight() == open_visual._MINIMUM_HEIGHT


def test_welcome_final_composition_projects_gradient_hover_pressed_and_restore():
    from PySide6.QtGui import QColor
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _app()
    owner = _QtSemanticThemeOwner(application=application)
    window = _window()
    window._install_semantic_theme_owner(owner)
    visual = window._welcome_page._new_visual
    action = window._actions["new"]

    def sampled_colors():
        image = visual.grab().toImage()
        width = image.width()
        height = image.height()
        assert width > 40
        assert height > 16
        return (
            image.pixelColor(12, 8),
            image.pixelColor(width // 2, 4),
            image.pixelColor(width - 12, height - 8),
        )

    try:
        action.setEnabled(True)
        window.show()
        application.processEvents()
        assert action.isEnabled()
        assert visual.isEnabled()
        visual._reset_visual_state()
        application.processEvents()

        default_colors = sampled_colors()
        neutral_colors = {
            QColor(owner.tokens.panel).rgba(),
            QColor(owner.tokens.surface).rgba(),
        }
        assert all(color.rgba() not in neutral_colors for color in default_colors)
        assert len({color.rgba() for color in default_colors}) == 3
        baseline_pixmap = visual.grab()
        baseline_image = baseline_pixmap.toImage()

        visual._set_hover_progress(0.5)
        application.processEvents()
        pixmap = visual.grab()
        image = pixmap.toImage()
        scale = pixmap.devicePixelRatio()
        slant = min(visual._MAX_FRONT_SLANT, visual.height() / 3.0)
        normal_length = (visual.height() ** 2 + slant**2) ** 0.5
        normal_x = visual.height() / normal_length
        normal_y = slant / normal_length
        boundary_y = 8.0
        boundary_x = (
            visual._hover_progress * visual.width()
            + slant / 2.0
            - slant * boundary_y / visual.height()
        )
        sample_points = tuple(
            (
                boundary_x + normal_x * offset,
                boundary_y + normal_y * offset,
            )
            for offset in (-15.0, -11.0, -7.0, -3.0, 1.0, 5.0, 9.0, 13.0)
        )

        def pixel_at(target_image, point):
            return target_image.pixelColor(
                min(target_image.width() - 1, max(0, round(point[0] * scale))),
                min(target_image.height() - 1, max(0, round(point[1] * scale))),
            )

        baseline_colors = tuple(
            pixel_at(baseline_image, point) for point in sample_points
        )
        soft_edge_colors = tuple(pixel_at(image, point) for point in sample_points)
        brand_blue = QColor(owner.tokens.brand_blue)
        distances = tuple(
            sum(
                abs(channel - target)
                for channel, target in zip(
                    (color.red(), color.green(), color.blue()),
                    (brand_blue.red(), brand_blue.green(), brand_blue.blue()),
                )
            )
            for color in soft_edge_colors
        )
        assert distances == tuple(sorted(distances))
        assert len(set(distances)) >= 7

        estimated_alphas = []
        for baseline, composed in zip(baseline_colors, soft_edge_colors):
            estimates = []
            for base_channel, composed_channel, blue_channel in zip(
                (baseline.red(), baseline.green(), baseline.blue()),
                (composed.red(), composed.green(), composed.blue()),
                (brand_blue.red(), brand_blue.green(), brand_blue.blue()),
            ):
                denominator = blue_channel - base_channel
                if abs(denominator) >= 12:
                    estimates.append((composed_channel - base_channel) / denominator)
            assert estimates
            estimated_alphas.append(sum(estimates) / len(estimates))
        assert all(
            later < earlier
            for earlier, later in zip(estimated_alphas, estimated_alphas[1:])
        )
        assert estimated_alphas[0] > 0.85
        assert estimated_alphas[-1] < 0.2
        assert len({round(alpha, 2) for alpha in estimated_alphas}) >= 7

        visual._set_hover_progress(1.0)
        application.processEvents()
        assert all(color == QColor(owner.tokens.brand_blue) for color in sampled_colors())
        complete_image = visual.grab().toImage()
        assert all(
            complete_image.pixelColor(x, 8) == QColor(owner.tokens.brand_blue)
            for x in range(8, complete_image.width() - 8)
        )

        visual._show_pressed()
        application.processEvents()
        pressed_color = QColor(owner.tokens.brand_blue_pressed)
        assert all(color == pressed_color for color in sampled_colors())
        pressed_image = visual.grab().toImage()
        assert all(
            pressed_image.pixelColor(x, 8) == pressed_color
            for x in range(8, pressed_image.width() - 8)
        )
        open_visual = window._welcome_page._open_visual
        open_visual._show_pressed()
        open_image = open_visual.grab().toImage()
        assert open_image.pixelColor(open_image.width() // 2, 8) == pressed_color
        assert pressed_image.pixelColor(pressed_image.width() // 2, 8) == (
            open_image.pixelColor(open_image.width() // 2, 8)
        )
        open_visual._hide_pressed()
        visual._hide_pressed()

        action.setEnabled(False)
        assert not action.isEnabled()
        assert not visual.isEnabled()
        assert all(color == QColor(owner.tokens.panel) for color in sampled_colors())

        action.setEnabled(True)
        assert action.isEnabled()
        assert visual.isEnabled()
        assert visual.button.isEnabled()
        restored_colors = sampled_colors()
        assert len({color.rgba() for color in restored_colors}) == 3
        assert all(color.rgba() not in neutral_colors for color in restored_colors)
    finally:
        owner._restore_application_visuals()


def test_existing_tab_projects_editor_and_preserves_tab_widget(tmp_path):
    window = _window()
    result = window.new_project((tmp_path / "welcome-editor.movix").resolve())

    assert result is not None
    assert window.workspace.observe().tabs
    assert window._page_host.currentWidget() is window.tab_widget
    assert window.tab_widget is window._tabs


def test_delayed_theme_sink_failure_does_not_block_new_publication(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _app()
    owner = _QtSemanticThemeOwner(application=application)
    window = _window()
    window._install_semantic_theme_owner(owner)
    attempts = []

    def fail_sink_application(sink):
        attempts.append(sink)
        return False

    monkeypatch.setattr(owner, "_apply_sink_tokens", fail_sink_application)
    try:
        result = window.new_project((tmp_path / "sink-failure.movix").resolve())
    finally:
        owner._restore_application_visuals()

    assert result is not None
    assert result.status.value == "committed"
    state = window.workspace.observe()
    assert len(state.tabs) == 1
    assert state.current_tab_id == state.tabs[0].tab_id
    assert window._page_host.currentWidget() is window.tab_widget
    assert len(attempts) == 2
    assert owner._sinks == {}


def test_last_tab_close_projects_active_empty_workspace_back_to_welcome(tmp_path):
    window = _window()
    window.new_project((tmp_path / "welcome-close.movix").resolve())

    assert window.close_current() is True
    window._sync_from_workspace()

    state = window.workspace.observe()
    assert state.status.value == "active"
    assert state.tabs == ()
    assert window._page_host.currentWidget() is window._welcome_page


def test_welcome_new_cancel_keeps_empty_projection_and_reports_feedback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt._workspace_program_settings import _ProgramSettingsDialog

    class _CancelledDialog(_ProgramSettingsDialog):
        def exec(self):
            return QDialog.DialogCode.Rejected

    window = _window()
    monkeypatch.setattr(window, "_program_settings_dialog_factory", _CancelledDialog)

    assert window.new_project((tmp_path / "cancelled.movix").resolve()) is None

    state = window.workspace.observe()
    assert state.tabs == ()
    assert state.current_tab_id is None
    assert window._page_host.currentWidget() is window._welcome_page
    assert window._welcome_page.feedback.text() == "New Project cancelled"
    assert window._welcome_page.new_button.isEnabled()
    assert window._welcome_page.open_button.isEnabled()


def test_welcome_open_failure_is_structured_feedback_without_phantom_tab(tmp_path):
    window = _window()
    missing = (tmp_path / "missing.movix").resolve()

    assert window.open_project(missing) is None
    state = window.workspace.observe()
    assert state.tabs == ()
    assert state.current_tab_id is None
    assert window._page_host.currentWidget() is window._welcome_page
    assert str(missing) in window._welcome_page.feedback.text()


def test_welcome_open_pending_cancel_keeps_welcome_and_restores_open_focus(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    from PySide6.QtCore import Qt
    from movix.app import CommandResultStatus

    source = (tmp_path / "legacy.movix").resolve()
    _write_legacy_project(source)
    window = _window()
    window.show()
    _app().processEvents()
    pending = []
    prompt = window._prompt_legacy_migration

    def record_pending(flow, result):
        pending.append(result)
        prompt(flow, result)

    monkeypatch.setattr(window, "_prompt_legacy_migration", record_pending)
    monkeypatch.setattr(
        "movix.ui.qt.product_shell.QInputDialog.getText",
        lambda *_args, **_kwargs: ("", False),
    )

    assert window.open_project(source) is None

    _assert_welcome_empty(window)
    assert pending and pending[0].status is CommandResultStatus.PENDING
    assert window._welcome_page.feedback.text() == "Open Project cancelled"
    assert window._welcome_page.open_button.hasFocus()
    assert window._welcome_page.new_button.isEnabled()


def test_welcome_new_pending_does_not_publish_phantom_tab(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    from PySide6.QtCore import QTimer
    from movix.app import Workspace
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = _window_from_workspace(workspace)
    entered = []
    observations = []
    release = []
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.append(True)
        while not release:
            _app().processEvents()
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)

    def observe_pending():
        if not entered:
            QTimer.singleShot(1, observe_pending)
            return
        state = workspace.observe()
        observations.append(state)
        assert state.tabs == ()
        assert window._page_host.currentWidget() is window._welcome_page
        release.append(True)

    QTimer.singleShot(1, observe_pending)
    result = window.new_project((tmp_path / "pending-new.movix").resolve())

    assert result is not None and result.status.value == "committed"
    assert observations and observations[0].status.value == "active"
    assert window._page_host.currentWidget() is window.tab_widget


@pytest.mark.parametrize("operation", ("new", "open"))
def test_welcome_stale_new_or_open_keeps_empty_welcome(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    operation: str,
):
    window = _window()
    resume = window._command_router.continue_pending

    def stale_resume(*, continuation, payload):
        stale_origin = replace(
            continuation.origin,
            captured_workspace_revision=(
                continuation.origin.captured_workspace_revision + 1
            ),
        )
        return resume(
            continuation=replace(continuation, origin=stale_origin),
            payload=payload,
        )

    monkeypatch.setattr(window._command_router, "continue_pending", stale_resume)
    target = (tmp_path / f"stale-{operation}.movix").resolve()

    if operation == "new":
        assert window.new_project(target) is None
    else:
        assert window.open_project(target) is None

    _assert_welcome_empty(window)
    assert window._welcome_page.feedback.text()


@pytest.mark.parametrize("operation", ("new", "open"))
def test_welcome_worker_exception_keeps_empty_welcome_with_feedback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    operation: str,
):
    window = _window()

    def fail_resume(*, continuation, payload):
        raise RuntimeError("simulated lifecycle worker failure")

    monkeypatch.setattr(window._command_router, "continue_pending", fail_resume)
    target = (tmp_path / f"worker-{operation}.movix").resolve()

    with pytest.raises(RuntimeError, match="simulated lifecycle worker failure"):
        if operation == "new":
            window.new_project(target)
        else:
            window.open_project(target)

    _assert_welcome_empty(window)
    assert "simulated lifecycle worker failure" in window._welcome_page.feedback.text()


def test_welcome_new_publication_rejection_keeps_empty_welcome(tmp_path):
    from movix.app import Workspace
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage

    storage = _FakePreparedProjectPublicationStorage()
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = _window_from_workspace(workspace)

    assert window.new_project((tmp_path / "rejected-new.movix").resolve()) is None

    _assert_welcome_empty(window)
    assert "rejected-new.movix" in window._welcome_page.feedback.text()


def test_welcome_buttons_menu_and_keyboard_share_existing_actions(
    monkeypatch: pytest.MonkeyPatch,
):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    from movix.ui.qt.product_shell import WorkspaceWindow

    calls = []
    monkeypatch.setattr(
        WorkspaceWindow,
        "new_project",
        lambda self: calls.append("new"),
    )
    monkeypatch.setattr(
        WorkspaceWindow,
        "open_project",
        lambda self: calls.append("open"),
    )
    window = _window()
    file_menu = window._window_chrome.file_menu
    assert window._actions["new"] in file_menu.actions()
    assert window._actions["open"] in file_menu.actions()
    assert window._actions["new"].shortcut() == QKeySequence(
        QKeySequence.StandardKey.New
    )
    assert window._actions["open"].shortcut() == QKeySequence(
        QKeySequence.StandardKey.Open
    )
    window._actions["new"].trigger()
    window._actions["open"].trigger()
    assert calls == ["new", "open"]
    calls.clear()

    window.show()
    _app().processEvents()
    window._welcome_page.new_button.setFocus()
    QTest.keyClick(window._welcome_page.new_button, Qt.Key.Key_Space)
    _app().processEvents()
    window._welcome_page.open_button.setFocus()
    QTest.keyClick(window._welcome_page.open_button, Qt.Key.Key_Space)
    assert calls == ["new", "open"]


def test_editor_new_and_open_cancel_preserve_tabs_and_current(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt._workspace_program_settings import _ProgramSettingsDialog

    window = _window()
    assert window.new_project((tmp_path / "editor-origin.movix").resolve()) is not None
    before = window.workspace.observe()
    tab_ids = tuple(tab.tab_id for tab in before.tabs)
    current_tab_id = before.current_tab_id

    class _CancelledDialog(_ProgramSettingsDialog):
        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(window, "_program_settings_dialog_factory", _CancelledDialog)
    assert window.new_project((tmp_path / "editor-new-cancel.movix").resolve()) is None
    _assert_editor_tabs(window, tab_ids, current_tab_id)

    monkeypatch.setattr(window, "_choose_open_path", lambda: None)
    assert window.open_project() is None
    _assert_editor_tabs(window, tab_ids, current_tab_id)


def test_editor_open_pending_cancel_preserves_editor_projection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    from movix.app import CommandResultStatus

    window = _window()
    assert window.new_project((tmp_path / "editor-open-origin.movix").resolve()) is not None
    before = window.workspace.observe()
    source = (tmp_path / "editor-legacy.movix").resolve()
    _write_legacy_project(source)
    pending = []
    prompt = window._prompt_legacy_migration

    def record_pending(flow, result):
        pending.append(result)
        prompt(flow, result)

    monkeypatch.setattr(window, "_prompt_legacy_migration", record_pending)
    monkeypatch.setattr(
        "movix.ui.qt.product_shell.QInputDialog.getText",
        lambda *_args, **_kwargs: ("", False),
    )

    assert window.open_project(source) is None

    _assert_editor_tabs(
        window,
        (tab.tab_id for tab in before.tabs),
        before.current_tab_id,
    )
    assert pending and pending[0].status is CommandResultStatus.PENDING


@pytest.mark.parametrize("mode", ("failure", "stale"))
def test_editor_open_failure_or_stale_preserves_editor_projection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    mode: str,
):
    window = _window()
    assert window.new_project((tmp_path / f"editor-{mode}-origin.movix").resolve()) is not None
    before = window.workspace.observe()
    tab_ids = tuple(tab.tab_id for tab in before.tabs)
    target = (tmp_path / f"editor-open-{mode}.movix").resolve()

    if mode == "stale":
        resume = window._command_router.continue_pending

        def stale_resume(*, continuation, payload):
            stale_origin = replace(
                continuation.origin,
                captured_workspace_revision=(
                    continuation.origin.captured_workspace_revision + 1
                ),
            )
            return resume(
                continuation=replace(continuation, origin=stale_origin),
                payload=payload,
            )

        monkeypatch.setattr(window._command_router, "continue_pending", stale_resume)

    assert window.open_project(target) is None
    _assert_editor_tabs(window, tab_ids, before.current_tab_id)


def test_editor_new_publication_failure_preserves_editor_projection(tmp_path):
    from movix.app import Workspace
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = _window_from_workspace(workspace)
    assert window.new_project((tmp_path / "editor-new-failure-origin.movix").resolve()) is not None
    before = workspace.observe()
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)

    assert window.new_project((tmp_path / "editor-new-failure.movix").resolve()) is None

    _assert_editor_tabs(
        window,
        (tab.tab_id for tab in before.tabs),
        before.current_tab_id,
    )


def test_editor_new_pending_preserves_existing_editor_projection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
):
    from PySide6.QtCore import QTimer
    from movix.app import Workspace
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = _window_from_workspace(workspace)
    assert window.new_project((tmp_path / "editor-pending-origin.movix").resolve()) is not None
    before = workspace.observe()
    entered = []
    release = []
    observations = []
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        entered.append(True)
        while not release:
            _app().processEvents()
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)

    def observe_pending():
        if not entered:
            QTimer.singleShot(1, observe_pending)
            return
        observations.append(workspace.observe())
        release.append(True)

    QTimer.singleShot(1, observe_pending)
    result = window.new_project((tmp_path / "editor-pending-new.movix").resolve())

    assert result is not None and result.status.value == "committed"
    assert observations and tuple(tab.tab_id for tab in observations[0].tabs) == tuple(
        tab.tab_id for tab in before.tabs
    )
    assert observations[0].current_tab_id == before.current_tab_id
    assert window._page_host.currentWidget() is window.tab_widget


def test_zero_tab_exit_commits_terminal_without_welcome_flash_or_duplicate_close(
    monkeypatch: pytest.MonkeyPatch,
):
    from PySide6.QtWidgets import QApplication

    window = _window()
    window.show()
    QApplication.processEvents()
    close_requests = []
    real_request = window._request_terminal_close_once
    monkeypatch.setattr(
        window,
        "_request_terminal_close_once",
        lambda: (close_requests.append(True), real_request())[1],
    )

    window._actions["exit"].trigger()
    QApplication.processEvents()

    assert window.workspace.observe().status.value == "closed"
    assert window.workspace.observe().tabs == ()
    assert window._page_host.currentWidget() is window._welcome_page
    assert window._terminal_close_effect_consumed
    assert close_requests == [True]
    assert not window.isVisible()

    window._consume_terminal_close_effect()
    window._consume_terminal_close_effect()
    assert close_requests == [True]


def test_zero_tab_exit_admission_rejection_keeps_active_welcome(
    monkeypatch: pytest.MonkeyPatch,
):
    from dataclasses import replace
    from movix.app import CommandId, ExitWorkspaceRequest, WorkspaceStatus

    window = _window()
    window.show()
    _app().processEvents()
    dispatch = window._command_router.dispatch

    def reject_exit(invocation):
        if invocation.command_id is not CommandId.APPLICATION_EXIT:
            return dispatch(invocation)
        payload = invocation.payload
        assert isinstance(payload, ExitWorkspaceRequest)
        return dispatch(
            replace(
                invocation,
                payload=replace(
                    payload,
                    expected_workspace_revision=(
                        payload.expected_workspace_revision + 1
                    ),
                ),
            )
        )

    monkeypatch.setattr(window._command_router, "dispatch", reject_exit)
    window._actions["exit"].trigger()
    _app().processEvents()

    _assert_welcome_empty(window)
    assert window.workspace.observe().status is WorkspaceStatus.ACTIVE
    assert not window._terminal_close_effect_consumed
    assert window.isVisible()
    assert window._welcome_page.new_button.isEnabled()
    assert window._welcome_page.open_button.isEnabled()


def test_welcome_buttons_trigger_the_existing_actions_once(monkeypatch):
    calls: list[str] = []

    from movix.ui.qt.product_shell import WorkspaceWindow

    monkeypatch.setattr(
        WorkspaceWindow,
        "new_project",
        lambda self: calls.append("new"),
    )
    monkeypatch.setattr(
        WorkspaceWindow,
        "open_project",
        lambda self: calls.append("open"),
    )
    window = _window()
    window._welcome_page.new_button.click()
    window._welcome_page.open_button.click()

    assert calls == ["new", "open"]
    assert window._welcome_page._new_action is window._actions["new"]
    assert window._welcome_page._open_action is window._actions["open"]


def test_welcome_buttons_project_existing_action_state():
    window = _window()
    window.show()
    _app().processEvents()
    new_action = window._actions["new"]
    open_action = window._actions["open"]

    new_action.setEnabled(False)
    new_action.setVisible(False)
    new_action.setToolTip("new-reason")
    new_action.setStatusTip("new-status")
    open_action.setEnabled(False)

    assert not window._welcome_page.new_button.isEnabled()
    assert not window._welcome_page.new_button.isVisible()
    assert not window._welcome_page._new_visual.isVisible()
    assert not window._welcome_page._new_visual.isEnabled()
    assert window._welcome_page.new_button.toolTip() == "new-reason"
    assert window._welcome_page.new_button.statusTip() == "new-status"
    assert not window._welcome_page.open_button.isEnabled()
    assert not window._welcome_page._open_visual.isEnabled()

    new_action.setVisible(True)
    new_action.setEnabled(True)
    assert window._welcome_page._new_visual.isVisible()
    assert window._welcome_page._new_visual.isEnabled()
    assert window._welcome_page.new_button.isEnabled()


def test_welcome_projects_only_active_observation(monkeypatch):
    window = _window()
    original_observe = window.workspace.observe
    observations = []

    def observe():
        state = original_observe()
        observations.append(state)
        return state

    monkeypatch.setattr(window.workspace, "observe", observe)
    window._sync_from_workspace()

    assert observations
    assert window._page_host.currentWidget() is window._welcome_page


def test_feedback_seam_is_ephemeral_display_only():
    window = _window()

    window._welcome_page.set_feedback("无法打开工程")
    assert window._welcome_page.feedback.text() == "无法打开工程"
    window._welcome_page.clear_feedback()
    assert window._welcome_page.feedback.text() == ""
    assert window.workspace.observe().tabs == ()


def test_welcome_component_has_no_workspace_owner():
    window = _window()

    assert not hasattr(window._welcome_page, "workspace")
    assert not hasattr(window._welcome_page, "command_router")


def test_welcome_does_not_add_package_public_names():
    import movix.ui.qt as qt_package

    assert "_WelcomePage" not in getattr(qt_package, "__all__", ())
