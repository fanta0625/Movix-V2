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
    from movix.core import ClipBlendMode, ClipTransform, ProgramCanvas, Time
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
        local_time=Time.zero(),
    )
    label.set_compositing_projection(projection)
    label.show()
    qt_application.processEvents()
    yield label, projection
    label.hide()
    label.deleteLater()
    qt_application.processEvents()


@pytest.fixture
def snap_label(qt_application: Any) -> Iterator[tuple[Any, Any]]:
    """A Program canvas whose picture is smaller than the canvas.

    The picture is 640x360 inside a 1920x1080 canvas, so all four visible
    boundaries start 640/360 display pixels away from the canvas edges - far
    outside the snap thresholds until the drag brings one close.
    """

    from movix.core import ClipBlendMode, ClipTransform, ProgramCanvas, Time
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
        source_display_width=Fraction(640),
        source_display_height=Fraction(360),
        canvas=ProgramCanvas(1920, 1080, Fraction(1)),
        local_time=Time.zero(),
    )
    label.set_compositing_projection(projection)
    label.show()
    qt_application.processEvents()
    yield label, projection
    label.hide()
    label.deleteLater()
    qt_application.processEvents()


def _frame_box(label: Any) -> tuple[Any, float, float, float, float]:
    """Return the canvas box and the composition frame's outer boundaries."""

    points = label.composition_frame_points()
    assert len(points) == 4
    return (
        label.canvas_rect(),
        min(point[0] for point in points),
        min(point[1] for point in points),
        max(point[0] for point in points),
        max(point[1] for point in points),
    )


def _frame_center(label: Any) -> Any:
    from PySide6.QtCore import QPoint

    points = label.composition_frame_points()
    return QPoint(
        int(round(sum(point[0] for point in points) / 4)),
        int(round(sum(point[1] for point in points) / 4)),
    )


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

# --- Canvas edge snapping and guides ----------------------------------------

def test_body_drag_snaps_to_the_canvas_left_edge(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    from movix.ui._compositing_editor import CanvasSnapEdge

    label, _projection = snap_label
    committed = QSignalSpy(label.composition_committed)
    box, frame_left, _top, _right, _bottom = _frame_box(label)
    center = _frame_center(label)
    # Move the visible left boundary to five logical pixels from the canvas left
    # edge: inside the eight pixel enter distance.
    dx = int(round(float(box.left() - frame_left) + 5))
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, center + QPoint(dx, 0))
    qt_application.processEvents()
    assert label.is_dragging_composition()
    assert label.snap_edges() == (CanvasSnapEdge.LEFT,)
    lines = label.snap_guide_lines()
    assert len(lines) == 1
    (x0, y0), (x1, y1) = lines[0]
    # The guide is the canvas boundary itself, extended into the edit space.
    assert x0 == x1
    assert x0 == float(box.left())
    assert y0 <= float(box.top())
    assert y1 >= float(box.top() + box.height() - 1)
    QTest.mouseRelease(
        label, Qt.MouseButton.LeftButton, pos=center + QPoint(dx, 0)
    )
    qt_application.processEvents()
    assert label.snap_edges() == ()
    assert label.snap_guide_lines() == ()
    assert committed.count() == 1
    # A 640 wide picture centred on the canvas: the exact alignment is -640.
    assert committed.at(0)[1].position_x == Fraction(-640)
    assert committed.at(0)[1].position_y == Fraction(0)
    assert committed.at(0)[1].scale == Fraction(1)


def test_body_drag_outside_the_enter_distance_does_not_snap(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    label, _projection = snap_label
    committed = QSignalSpy(label.composition_committed)
    box, frame_left, _top, _right, _bottom = _frame_box(label)
    center = _frame_center(label)
    dx = int(round(float(box.left() - frame_left) + 20))
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, center + QPoint(dx, 0))
    qt_application.processEvents()
    assert label.snap_edges() == ()
    assert label.snap_guide_lines() == ()
    QTest.mouseRelease(
        label, Qt.MouseButton.LeftButton, pos=center + QPoint(dx, 0)
    )
    qt_application.processEvents()
    assert committed.count() == 1
    # The raw pointer candidate is kept: no fallback, no silent correction.
    assert committed.at(0)[1].position_x == Fraction(dx)


def test_snap_threshold_is_measured_in_displayed_pixels(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from movix.ui._compositing_editor import CanvasSnapEdge

    label, _projection = snap_label
    # At half monitor zoom one displayed pixel is two canvas display pixels, so
    # a fixed project-pixel threshold would snap at ten logical pixels. The
    # threshold follows the displayed space instead.
    label.set_monitor_zoom(0.5)
    qt_application.processEvents()
    assert label.monitor_zoom() == 0.5
    for approach, snaps in ((5, True), (10, False)):
        box, frame_left, _top, _right, _bottom = _frame_box(label)
        center = _frame_center(label)
        dx = int(round(float(box.left() - frame_left) + approach))
        QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
        QTest.mouseMove(label, center + QPoint(dx, 0))
        qt_application.processEvents()
        assert label.snap_edges() == (
            (CanvasSnapEdge.LEFT,) if snaps else ()
        )
        QTest.mouseRelease(
            label, Qt.MouseButton.LeftButton, pos=center + QPoint(dx, 0)
        )
        qt_application.processEvents()
        assert label.snap_edges() == ()


def test_corner_drag_snaps_scale_without_moving_or_stretching(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    from movix.ui._compositing_editor import CanvasSnapEdge

    label, _projection = snap_label
    committed = QSignalSpy(label.composition_committed)
    points = label.composition_frame_points()
    center = _frame_center(label)
    corner = points[2]
    # Scale 2.972 puts every visible boundary about five display pixels outside
    # the canvas, so one of the four edges snaps and the exact scale lands on 3.
    factor = 2.972
    target = QPoint(
        int(round(center.x() + (corner[0] - center.x()) * factor)),
        int(round(center.y() + (corner[1] - center.y()) * factor)),
    )
    start = QPoint(int(round(corner[0])), int(round(corner[1])))
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(label, target)
    qt_application.processEvents()
    assert label.is_dragging_composition()
    assert len(label.snap_edges()) == 1
    assert len(label.snap_guide_lines()) == 1
    QTest.mouseRelease(label, Qt.MouseButton.LeftButton, pos=target)
    qt_application.processEvents()
    assert committed.count() == 1
    transform = committed.at(0)[1]
    assert label.snap_edges() == ()
    # Uniform scale about the unchanged source centre: no extra translation.
    assert transform.position_x == Fraction(0)
    assert transform.position_y == Fraction(0)
    assert transform.scale == Fraction(3)
    assert transform.rotation_degrees_cw == Fraction(0)


def test_escape_clears_snap_guides_without_committing(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    label, projection = snap_label
    committed = QSignalSpy(label.composition_committed)
    box, frame_left, _top, _right, _bottom = _frame_box(label)
    center = _frame_center(label)
    dx = int(round(float(box.left() - frame_left) + 4))
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, center + QPoint(dx, 0))
    qt_application.processEvents()
    assert label.snap_edges()
    QTest.keyClick(label, Qt.Key.Key_Escape)
    qt_application.processEvents()
    assert not label.is_dragging_composition()
    assert label.snap_edges() == ()
    assert label.snap_guide_lines() == ()
    QTest.mouseRelease(
        label, Qt.MouseButton.LeftButton, pos=center + QPoint(dx, 0)
    )
    qt_application.processEvents()
    assert committed.count() == 0
    assert label.compositing_projection() == projection


def test_rebinding_clears_snap_guides_but_an_instant_change_keeps_them(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from dataclasses import replace as dataclass_replace

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    label, projection = snap_label
    committed = QSignalSpy(label.composition_committed)
    box, frame_left, _top, _right, _bottom = _frame_box(label)
    center = _frame_center(label)
    dx = int(round(float(box.left() - frame_left) + 4))
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, center + QPoint(dx, 0))
    qt_application.processEvents()
    assert label.snap_edges()
    label.set_compositing_projection(
        dataclass_replace(
            projection, project_revision=projection.project_revision + 1
        )
    )
    assert not label.is_dragging_composition()
    assert label.snap_edges() == ()
    assert label.snap_guide_lines() == ()
    QTest.mouseRelease(
        label, Qt.MouseButton.LeftButton, pos=center + QPoint(dx, 0)
    )
    qt_application.processEvents()
    assert committed.count() == 0
    # Advancing only the Clip-local instant is not a rebinding: the live draft
    # and its guide stay, and the release still commits once.
    label.set_compositing_projection(projection)
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, center + QPoint(dx, 0))
    qt_application.processEvents()
    assert label.snap_edges()
    label.set_compositing_projection(
        dataclass_replace(projection, local_time=_one_second())
    )
    assert label.is_dragging_composition()
    assert label.snap_edges()
    QTest.mouseRelease(
        label, Qt.MouseButton.LeftButton, pos=center + QPoint(dx, 0)
    )
    qt_application.processEvents()
    assert committed.count() == 1


def test_snap_guides_never_reach_the_presented_frame(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtTest import QTest

    label, _projection = snap_label
    pixmap = QPixmap(320, 180)
    pixmap.fill(QColor(30, 90, 160))
    label.set_canvas_pixmap(pixmap)
    qt_application.processEvents()
    before = label.pixmap().toImage()
    box, frame_left, _top, _right, _bottom = _frame_box(label)
    center = _frame_center(label)
    dx = int(round(float(box.left() - frame_left) + 4))
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(label, center + QPoint(dx, 0))
    qt_application.processEvents()
    assert label.snap_guide_lines()
    # Painting the overlay never writes into the frame image itself, so the
    # Program picture and therefore the Export result stay free of guides.
    label.grab()
    after = label.pixmap().toImage()
    assert after.size() == before.size()
    assert bytes(after.constBits()) == bytes(before.constBits())
    QTest.mouseRelease(
        label, Qt.MouseButton.LeftButton, pos=center + QPoint(dx, 0)
    )


def _one_second() -> Any:
    from movix.core import Time

    return Time.seconds(1)


def test_snap_release_and_reacquire_does_not_drift(
    snap_label: tuple[Any, Any], qt_application: Any,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QSignalSpy, QTest

    from movix.ui._compositing_editor import CanvasSnapEdge

    label, _projection = snap_label
    committed = QSignalSpy(label.composition_committed)
    box, frame_left, _top, _right, _bottom = _frame_box(label)
    center = _frame_center(label)
    near = int(round(float(box.left() - frame_left) + 5))
    far = near + 40
    QTest.mousePress(label, Qt.MouseButton.LeftButton, pos=center)
    for dx, snaps in ((near, True), (far, False), (near, True)):
        QTest.mouseMove(label, center + QPoint(dx, 0))
        qt_application.processEvents()
        assert label.snap_edges() == (
            (CanvasSnapEdge.LEFT,) if snaps else ()
        )
    QTest.mouseRelease(
        label, Qt.MouseButton.LeftButton, pos=center + QPoint(near, 0)
    )
    qt_application.processEvents()
    assert committed.count() == 1
    # Leaving and re-entering the band never accumulates: the candidate is
    # always rebuilt from the gesture origin and the raw pointer delta.
    assert committed.at(0)[1].position_x == Fraction(-640)
