"""Component regressions for composition drafts and projection refreshes."""

from collections.abc import Iterator
from dataclasses import replace
from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


@pytest.fixture
def composition_label(
    qt_application: Any,
) -> Iterator[tuple[Any, Any]]:
    from movix.core import ClipBlendMode, ClipTransform, ProgramCanvas
    from movix.ui._compositing_editor import ClipCompositingEditorProjection
    from movix.ui.qt.preview_panel import _PreviewCanvasLabel

    label = _PreviewCanvasLabel("")
    label.resize(1920, 1080)
    projection = ClipCompositingEditorProjection(
        clip_id="clip-1",
        sequence_id="sequence-1",
        project_revision=1,
        transform=ClipTransform(),
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
        source_display_width=Fraction(1920),
        source_display_height=Fraction(1080),
        canvas=ProgramCanvas(1920, 1080, Fraction(1)),
    )
    label.set_compositing_projection(projection)
    label.show()
    qt_application.processEvents()
    yield label, projection
    label.hide()
    label.deleteLater()
    qt_application.processEvents()


def test_unchanged_projection_preserves_in_flight_drag(
    composition_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    label, projection = composition_label
    committed = QSignalSpy(label.composition_committed)
    center = label.rect().center()
    target = center + QPoint(60, 30)
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, target)
    qt_application.processEvents()
    label.set_compositing_projection(replace(projection))
    assert label.is_dragging_composition()
    QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=target)
    assert committed.count() == 1
    assert committed.at(0)[1].position_x == Fraction(60)
    assert committed.at(0)[1].position_y == Fraction(30)


def test_changed_revision_cancels_in_flight_drag(
    composition_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    label, projection = composition_label
    committed = QSignalSpy(label.composition_committed)
    center = label.rect().center()
    target = center + QPoint(60, 30)
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, target)
    qt_application.processEvents()
    label.set_compositing_projection(
        replace(projection, project_revision=projection.project_revision + 1)
    )
    assert not label.is_dragging_composition()
    QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=target)
    assert committed.count() == 0
    assert label.compositing_projection().transform == projection.transform


def test_scale_below_domain_minimum_cancels_without_commit(
    composition_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    label, projection = composition_label
    projection = replace(
        projection,
        transform=replace(projection.transform, scale=Fraction(1, 100)),
    )
    label.set_compositing_projection(projection)
    committed = QSignalSpy(label.composition_committed)
    x, y = label.composition_handle_points()[0]
    start = QPoint(round(x), round(y))
    target = (start + label.rect().center()) / 2
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=start)
    assert label.is_dragging_composition()
    QTest.mouseMove(label, target)
    qt_application.processEvents()
    assert not label.is_dragging_composition()
    QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=target)
    assert committed.count() == 0
    assert label.compositing_projection() == projection


def test_hiding_monitor_cancels_draft_before_returning(
    composition_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    label, projection = composition_label
    committed = QSignalSpy(label.composition_committed)
    center = label.rect().center()
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, center + QPoint(60, 30))
    assert label.is_dragging_composition()
    label.hide()
    qt_application.processEvents()
    label.show()
    qt_application.processEvents()
    assert not label.is_dragging_composition()
    QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=center)
    assert committed.count() == 0
    assert label.compositing_projection() == projection


def test_numeric_draft_survives_equal_refresh_but_not_revision_change(
    composition_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    from movix.ui.qt.preview_panel import ReferencePreviewPanel

    _, projection = composition_label
    panel = ReferencePreviewPanel()
    try:
        panel.set_clip_compositing_projection(projection)
        panel.resize(1280, 720)
        panel.show()
        qt_application.processEvents()
        editor = panel.findChild(QLineEdit, "movix-preview-transform-x")
        assert editor is not None
        QTest.mouseClick(editor, Qt.MouseButton.LeftButton)
        QTest.keyClick(
            editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QTest.keyClicks(editor, "120")
        panel.set_clip_compositing_projection(replace(projection))
        assert editor.text() == "120"
        assert panel.clip_compositing_projection().transform.position_x == 0
        panel.set_clip_compositing_projection(
            replace(projection, project_revision=projection.project_revision + 1)
        )
        assert editor.text() == "0"
    finally:
        panel.hide()
        panel.deleteLater()
        qt_application.processEvents()


@pytest.mark.parametrize("width", [480, 1280])
@pytest.mark.parametrize(
    ("locale", "transform_text", "opacity_text", "scale_text"),
    [
        ("en_US", "Reset Transform", "Reset Clip Opacity", "Scale"),
        ("zh_CN", "重置变换", "重置片段不透明度", "缩放"),
    ],
)
def test_static_effects_controls_translate_and_render_within_panels(
    composition_label: tuple[Any, Any],
    qt_application: Any,
    tmp_path: Path,
    request: pytest.FixtureRequest,
    width: int,
    locale: str,
    transform_text: str,
    opacity_text: str,
    scale_text: str,
) -> None:
    if os.environ.get("MOVIX_TEST_RENDER_CHILD") != "1":
        # Qt retains process-wide font-engine caches after unregistering fonts.
        # Keep glyph loading out of unrelated Workspace geometry regressions;
        # the child still uses conftest's sole QApplication owner and cleanup.
        environment = dict(os.environ, MOVIX_TEST_RENDER_CHILD="1")
        result = subprocess.run(
            [
                sys.executable, "-m", "pytest", request.node.nodeid, "-q",
                "--basetemp", str(tmp_path / "render-child"),
            ],
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        if "1 skipped" in result.stdout:
            pytest.skip("Child renderer has no readable Latin/CJK font")
        assert list((tmp_path / "render-child").rglob("compositing-*.png"))
        return

    from PySide6.QtWidgets import QLineEdit, QPushButton

    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.preview_panel import ReferencePreviewPanel

    _, projection = composition_label
    render_font = request.getfixturevalue("qt_render_font")
    owner = _QtTranslationOwner(
        application=qt_application, _locale_name=locale
    )
    panel = ReferencePreviewPanel()
    try:
        panel.setFont(render_font)
        panel.set_clip_compositing_projection(projection)
        panel.resize(width, 720)
        panel.show()
        qt_application.processEvents()
        for name, text in (
            ("movix-preview-reset-transform", transform_text),
            ("movix-preview-reset-opacity", opacity_text),
        ):
            button = panel.findChild(QPushButton, name)
            assert button is not None and button.isVisible()
            assert button.text() == text
            assert button.toolTip()
            assert button.parentWidget().rect().contains(button.geometry())
            assert button.width() >= button.fontMetrics().horizontalAdvance(text)
        scale = panel.findChild(QLineEdit, "movix-preview-transform-scale")
        assert scale is not None and scale.accessibleName() == scale_text
        image = panel.grab().toImage()
        assert not image.isNull()
        assert image.save(str(tmp_path / f"compositing-{locale}-{width}.png"))
        from movix.ui.qt._transition_inspection_panel import (
            _TransitionInspectionPanel,
        )
        from tests.app.test_transition_inspection import _cut_project

        inspector = _TransitionInspectionPanel()
        try:
            inspector.setFont(render_font)
            inspector.project(_cut_project(), 0, ("clip-0",))
            inspector.resize(280 if width == 480 else 480, 420)
            inspector.show()
            qt_application.processEvents()
            assert inspector.title() == (
                "转场素材余量" if locale == "zh_CN" else "Transition handles"
            )
            assert inspector.alignment.currentText() == (
                "切点居中" if locale == "zh_CN" else "Center at cut"
            )
            assert inspector.status.text() == (
                "符合声明范围；仍需验证实际媒体。" if locale == "zh_CN"
                else "Fits declared bounds; media verification is still required."
            )
            assert inspector.check_media.text() == (
                "检查实际媒体" if locale == "zh_CN" else "Check actual media"
            )
            assert inspector.cancel_check.text() == (
                "取消检查" if locale == "zh_CN" else "Cancel check"
            )
            for control in (
                inspector.alignment, inspector.duration, inspector.target,
                inspector.details, inspector.status,
                inspector.check_media, inspector.cancel_check,
                inspector.media_status,
            ):
                assert inspector.rect().contains(control.geometry())
            assert inspector.grab().save(str(
                tmp_path / f"transition-inspection-{locale}-{width}.png"
            ))
        finally:
            inspector.hide()
            inspector.deleteLater()
            qt_application.processEvents()
    finally:
        panel.hide()
        panel.deleteLater()
        qt_application.processEvents()
        owner.close()
