from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import json
import shutil
import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import (
    Q_ARG,
    QEvent,
    QMetaObject,
    QObject,
    QPoint,
    QPointF,
    Q_RETURN_ARG,
    QSize,
    Qt,
)
from PySide6.QtGui import QInputMethodEvent, QKeyEvent, QKeySequence, QWindow
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLineEdit,
    QMenu,
    QScrollArea,
    QStyle,
    QStyleOptionSlider,
    QToolButton,
    QWidget,
)

from movix.app import (
    AVPreviewFrame,
    CommandId,
    CommandResultStatus,
    CommandShellEffectKind,
    FocusScope,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
    VisualStatus,
    WorkspaceCommandInvocation,
)
from movix.compiler import compile_simple_plan
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    create_project_semantic_snapshot,
)
from movix.editing import ProjectEditRequest, ProjectEditStatus
from movix.editing.project_edits import ReplaceProgramSettingsEdit
from movix.ui import MoveClipIntent, TrimClipEndIntent
from movix.ui.qt import WorkspaceWindow
from movix.ui.qt._workspace_command_effect_executor import (
    _WorkspaceCommandEffectExecutor,
)
from movix.ui.qt._workspace_command_interaction import (
    _WorkspaceCommandInteraction,
)
from movix.app.workspace_commands import (
    CommandReasonCode,
    _workspace_caught_error_text,
)
from movix.ui.qt.product_shell import (
    _COMMAND_REASON_USER_TEXT,
    _command_feedback_text,
)
from movix.ui.viewmodel._timeline_render_projection import (
    TIMELINE_GUTTER_WIDTH,
)
from tests.compiler.test_simple_plan import make_plan
from tests.core.support import project_document_context
from tests.preflight.expected_media_support import expected_media_baseline


def _app() -> QApplication:
    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _select_timeline_clip(runtime, clip_id: str) -> None:
    adapter = runtime.timeline
    assert adapter._publish_selection(
        (clip_id,),
        primary_clip_id=clip_id,
    )


def _icon_pixels(button: QToolButton) -> frozenset[tuple[int, int, int]]:
    pixmap = button.icon().pixmap(button.iconSize())
    assert not pixmap.isNull()
    image = pixmap.toImage()
    pixels = {
        (x, y, image.pixelColor(x, y).rgba())
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha() > 0
    }
    assert pixels
    return frozenset(pixels)


def _timeline_card_point(runtime, clip_id: str) -> QPointF:
    """Return the container-local center of one rendered card.

    The point is derived from the adapter's own card window geometry (gutter,
    framing inset, scale and scroll included), so it matches the exact region
    the real pointer hit test resolves. Deriving it from the projection content
    box alone omits the Track-header gutter and misses narrow cards.
    """

    adapter = runtime.timeline
    envelope = adapter._input_envelope()
    projection = runtime.render_owner.projection
    assert envelope is not None and projection is not None
    visual_key = projection._resolve_visual_key(clip_id)
    card = next(
        card for card in envelope.snapshot.cards if card.visual_key == visual_key
    )
    left, top, width, height = adapter._card_window_geometry(card, envelope)
    return QPointF(
        float(left + width / 2),
        float(top + height / 2),
    )


def _ten_second_expected_media_baseline():
    baseline = expected_media_baseline()
    physical = replace(
        baseline.physical_streams[0],
        duration=Time.seconds(10),
    )
    return replace(baseline, physical_streams=(physical,))


def _wait_for_preview_admission(runtime) -> None:
    preview = runtime.preview_runtime
    assert preview is not None
    deadline = time.monotonic() + 5
    app = _app()
    while preview.coordinator is None:
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Preview admission")
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


@pytest.fixture(autouse=True)
def _confirm_default_program_settings(monkeypatch: pytest.MonkeyPatch):
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt import product_shell
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _AcceptedNewProjectDialog(_NewProjectDialog):
        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        product_shell,
        "_NewProjectDialog",
        _AcceptedNewProjectDialog,
    )


def _compiled_path(path: Path) -> Path:
    project = compile_simple_plan(
        make_plan(),
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_document_context=project_document_context(path),
    )
    project.save_json(path)
    return path


def _video_only_compiled_path(
    path: Path,
    *,
    video_duration: str = "4",
) -> Path:
    from movix.core import Asset, ContainerStreamBinding, VideoStream

    plan = deepcopy(make_plan())
    plan["timeline"]["items"] = [
        item
        for item in plan["timeline"]["items"]
        if item["id"] not in {"clip-a1-001", "subtitle-001"}
    ]
    plan["timeline"]["tracks"] = [
        track for track in plan["timeline"]["tracks"] if track["kind"] == "video"
    ]
    plan["timeline"]["tracks"].append(
        {"id": "track-v2", "name": "V2", "kind": "video"}
    )
    next(
        item
        for item in plan["timeline"]["items"]
        if item["id"] == "clip-v1-001"
    )["duration"] = video_duration
    filler_start = max(Fraction(3), Fraction(video_duration))
    plan["timeline"]["items"].append(
        {
            "id": "clip-v2-tail",
            "type": "media",
            "name": "Supported video tail",
            "track_id": "track-v2",
            "asset_id": "asset-camera-a",
            "stream_id": "video-0",
            "source_start": "9",
            "timeline_start": str(filler_start),
            "duration": "1",
            "conform": "none",
        }
    )
    project = compile_simple_plan(
        plan,
        sequence_id="sequence-main",
        sequence_name="Program",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_document_context=project_document_context(path),
    )
    current = project.get_asset("asset-camera-a")
    accepted = _ten_second_expected_media_baseline()
    physical = accepted.physical_streams[0]
    project._replace_asset(
        asset_id=current.id,
        replacement=Asset(
            id=current.id,
            name=current.name,
            semantic_media_target=current.semantic_media_target,
            expected_media_baseline=accepted,
            streams=(
                VideoStream(
                    id="video-0",
                    duration=physical.duration,
                    frame_rate=physical.frame_rate,
                    presentation_offset=physical.presentation_offset,
                    frame_rate_mode=physical.frame_rate_mode,
                    display_transform=physical.display_transform,
                    binding=ContainerStreamBinding(
                        physical.container_stream_index,
                        physical.kind,
                        physical.format_stream_id,
                    ),
                ),
            ),
            metadata=current.metadata,
        ),
    )
    project.save_json(path)
    return path


def _new_settings(
    *,
    width: int = 1_920,
    height: int = 1_080,
) -> ProgramSettings:
    return ProgramSettings(
        FrameRate(30, 1),
        ProgramCanvas(width, height, Fraction(1, 1)),
    )


def _new_project(window: WorkspaceWindow, path: Path):
    return window.new_project(path.resolve())


def _dispose(window: WorkspaceWindow) -> None:
    window.hide()
    window.deleteLater()
    _app().processEvents()


def _history_cursor(window: WorkspaceWindow, runtime) -> int:
    return window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    ).observe().editing.history.cursor


def _assert_timeline_render_is_stable(
    window: WorkspaceWindow,
    runtime,
    actions,
) -> object:
    envelope = runtime.render_owner.envelope
    projection = runtime.render_owner.projection
    assert envelope is not None and projection is not None
    visible = envelope.viewport_visual.visible_scene_geometry
    presentation_width = visible.width + (
        envelope.viewport_visual.framing_inset_x
        / envelope.viewport_visual.scale_x
    )
    expected_width = max(
        envelope.snapshot.content_width + Fraction(TIMELINE_GUTTER_WIDTH),
        Fraction(TIMELINE_GUTTER_WIDTH) + visible.x + presentation_width,
    )
    assert envelope.snapshot.ruler.geometry.width >= expected_width
    assert envelope.snapshot.tracks
    assert all(
        track.geometry.width == envelope.snapshot.ruler.geometry.width
        for track in envelope.snapshot.tracks
    )
    quick_view = runtime.timeline._quick_view
    assert quick_view is not None
    root = quick_view.rootObject()
    assert root is not None
    assert root.findChild(QObject, "timelinePlayheadLine") is not None
    assert root.findChild(QObject, "timelinePlayheadHandle") is not None
    assert actions
    assert tuple(
        window._actions[key]
        for key in (
            "timeline_zoom_out",
            "timeline_zoom_in",
            "timeline_fit_sequence",
            "timeline_fit_selection",
        )
    ) == actions
    return envelope


def _capture_timeline_qml_right_edge(runtime, label: str) -> dict[str, object]:
    from PySide6.QtQuick import QQuickItem

    adapter = runtime.timeline
    envelope = runtime.render_owner.envelope
    quick_view = adapter._quick_view
    container = adapter._container
    layout = adapter._scrollbar_layout
    assert envelope is not None
    assert quick_view is not None
    assert container is not None
    assert layout is not None
    root = quick_view.rootObject()
    assert root is not None
    ruler_layer = root.findChild(QObject, "timelineRulerLayer")
    ruler_content = root.findChild(QObject, "timelineRulerContent")
    body_viewport = root.findChild(QObject, "timelineBodyViewport")
    scene_layer = root.findChild(QObject, "timelineLayer")
    track_lanes = root.findChild(QObject, "timelineTrackLanes")
    assert ruler_layer is not None
    assert ruler_content is not None
    assert body_viewport is not None
    assert scene_layer is not None
    assert track_lanes is not None
    lane = QMetaObject.invokeMethod(
        track_lanes,
        "itemAt",
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG(QQuickItem),
        Q_ARG(int, 0),
    )
    assert lane is not None

    horizontal = adapter._horizontal_scrollbar
    vertical = adapter._vertical_scrollbar
    ruler_right = ruler_content.x() + ruler_content.width()
    scene_right = scene_layer.x() + lane.width()
    tick_right = max(
        ruler_content.x()
        + float(tick.geometry.x) * float(envelope.viewport.horizontal_scale)
        for tick in envelope.snapshot.ticks
    )
    assert tuple(
        Fraction(value) for value in envelope.viewport.logical_viewport_size
    ) == tuple(Fraction(value) for value in layout.inner_size)
    assert container.size().toTuple() == layout.inner_size
    assert quick_view.size().toTuple() == layout.inner_size
    assert root.width() == pytest.approx(float(envelope.viewport.logical_width))
    assert root.height() == pytest.approx(float(envelope.viewport.logical_height))
    assert ruler_layer.width() == pytest.approx(root.width())
    assert body_viewport.width() == pytest.approx(root.width())
    assert ruler_right >= ruler_layer.width() - 1e-6
    assert scene_right >= body_viewport.width() - 1e-6
    assert tick_right >= ruler_right - 1e-6
    assert (horizontal.isVisible(), vertical.isVisible()) == (
        layout.horizontal_visible,
        layout.vertical_visible,
    )
    assert horizontal.geometry().height() == (
        layout.horizontal_extent if layout.horizontal_visible else 0
    )
    assert vertical.geometry().width() == (
        layout.vertical_extent if layout.vertical_visible else 0
    )
    assert root.property("renderedTickCount") == len(envelope.snapshot.ticks)
    return {
        "label": label,
        "adapter_outer_size": adapter.size().toTuple(),
        "container_size": container.size().toTuple(),
        "quick_view_size": quick_view.size().toTuple(),
        "qml_root_size": (root.width(), root.height()),
        "accepted_logical_viewport_size": envelope.viewport.logical_viewport_size,
        "visible_bar_set": layout.visible_bar_set,
        "horizontal_extent": layout.horizontal_extent,
        "vertical_extent": layout.vertical_extent,
        "ruler_right": ruler_right,
        "ruler_layer_width": ruler_layer.width(),
        "scene_right": scene_right,
        "body_viewport_width": body_viewport.width(),
        "tick_right": tick_right,
        "render_generation": envelope.render_generation,
        "viewport_revision": envelope.viewport_revision,
        "viewport_schedule_pending": adapter._viewport_schedule_pending,
    }


def _assert_program_settings_fields_layout(fields) -> None:
    form = fields.layout()
    assert form is not None
    rows = []
    for editor in fields.editors:
        label = form.labelForField(editor)
        if label is not None:
            assert (
                label.fontMetrics().boundingRect(label.text()).height()
                <= label.height()
            )
            assert (
                label.fontMetrics().boundingRect(label.text()).width()
                <= label.width()
            )
        assert (
            editor.fontMetrics().boundingRect(editor.text()).height()
            <= editor.height()
        )
        assert (
            editor.fontMetrics().boundingRect(editor.text()).width()
            <= editor.width()
        )
        # A ratio editor shares its row with its sibling, so only a labelled
        # editor carries a label rectangle into the overlap check.
        rows.append(
            editor.geometry()
            if label is None
            else label.geometry().united(editor.geometry())
        )
    assert all(not previous.intersects(current) for previous, current in zip(rows, rows[1:]))


def _assert_program_settings_panel_layout(panel) -> None:
    _assert_program_settings_fields_layout(panel.fields)
    fields = panel.fields
    content_rows = [row.translated(fields.pos()) for row in _field_rows(fields)]
    assert all(
        not row.intersects(control.geometry())
        for row in content_rows
        for control in (panel.apply_button, panel.reset_button, panel.feedback)
    )


def _assert_new_project_dialog_layout(dialog) -> None:
    app = _app()
    app.processEvents()
    content = dialog._scroll_area.widget()
    assert content is not None
    for editor in (dialog.name, dialog.location):
        assert (
            editor.fontMetrics().boundingRect(editor.text()).height()
            <= editor.height()
        )
    blocks = tuple(
        block
        for block in (
            dialog.aspect_group,
            dialog.frame_rate,
            dialog.advanced_toggle,
            dialog.advanced_group,
            dialog.summary,
            dialog.feedback,
            dialog.buttons,
        )
        if block.isVisible()
    )
    rects = [
        block.rect().translated(block.mapTo(content, QPoint(0, 0)))
        for block in blocks
    ]
    assert all(rect.width() <= content.width() for rect in rects)
    assert all(
        previous.bottom() <= current.top()
        for previous, current in zip(rects, rects[1:])
    )
    if dialog.advanced_group.isVisible():
        _assert_program_settings_fields_layout(dialog.fields)


def _assert_program_settings_scroll_reaches(scroll_area, widgets) -> None:
    app = _app()
    viewport = scroll_area.viewport()
    for widget in widgets:
        scroll_area.ensureWidgetVisible(widget)
        app.processEvents()
        widget_rect = widget.rect().translated(widget.mapTo(viewport, QPoint(0, 0)))
        assert viewport.rect().intersects(widget_rect)


def _assert_tab_sequence(widgets, *, backward: bool = False) -> None:
    app = _app()
    expected = tuple(reversed(widgets)) if backward else tuple(widgets)
    expected[0].setFocus(Qt.FocusReason.OtherFocusReason)
    app.processEvents()
    modifier = (
        Qt.KeyboardModifier.ShiftModifier
        if backward
        else Qt.KeyboardModifier.NoModifier
    )
    for widget in expected:
        assert app.focusWidget() is widget
        QTest.keyClick(widget, Qt.Key.Key_Tab, modifier)
        app.processEvents()


def _field_rows(fields):
    form = fields.layout()
    assert form is not None
    rows = []
    for editor in fields.editors:
        label = form.labelForField(editor)
        # A ratio editor shares its row with its sibling, so it has no label
        # of its own; the geometry check then covers the editor alone.
        rows.append(
            editor.geometry()
            if label is None
            else label.geometry().united(editor.geometry())
        )
    return rows


def _disable_real_video_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    import movix.media.observation_owner as observation_owner
    from movix.media import AssetObservedMedia, ObservedVideoStreamColor
    from tests.media.support import color_facts
    from movix.program import ProgramExecutionWindowVideoSample
    from movix.ui import PreviewRequest
    from movix.ui.qt._workspace_preview import PyAVVideoDecoderAdapter

    def observe_accepted_media(asset_id, _target, *, location, **_kwargs):
        assert location is not None
        baseline = _ten_second_expected_media_baseline()
        video_color = tuple(
            ObservedVideoStreamColor(
                stream.container_stream_index,
                stream.format_stream_id,
                color_facts(
                    size_bytes=baseline.size_bytes,
                    modified_time_ns=baseline.modified_time_ns,
                ),
            )
            for stream in baseline.physical_streams
            if stream.kind is StreamKind.VIDEO
        )
        return AssetObservedMedia(
            asset_id,
            location,
            baseline,
            video_color,
        )

    def _fake_video_request(
        _decoder: object,
        request: PreviewRequest,
    ) -> None:
        top = request.top_layer
        window_sample = top.window_sample
        assert isinstance(window_sample, ProgramExecutionWindowVideoSample)
        assert window_sample.video.clip_id == top.clip_id
        assert window_sample.program_time == request.timeline_time

    def _fake_video_prefetch(
        _decoder: object,
        requests: tuple[PreviewRequest, ...],
    ) -> None:
        for request in requests:
            top = request.top_layer
            assert isinstance(
                top.window_sample, ProgramExecutionWindowVideoSample
            )
            assert top.window_sample.video.clip_id == top.clip_id

    monkeypatch.setattr(
        PyAVVideoDecoderAdapter,
        "request",
        _fake_video_request,
    )
    monkeypatch.setattr(
        PyAVVideoDecoderAdapter,
        "prefetch",
        _fake_video_prefetch,
    )
    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        observe_accepted_media,
    )


def _accept_current_video_frame(runtime, *, label: str) -> None:
    preview = runtime.preview_runtime
    assert preview is not None
    state = preview.coordinator.state
    request = state.video_request
    assert request is not None
    accepted = preview.coordinator.accept_video_frame(
        AVPreviewFrame(
            generation=state.generation,
            clip_id=request.clip_id,
            presentation_time=state.position,
            label=label,
        )
    )
    preview._controller.display_state(accepted)


def test_program_settings_panel_layout_survives_editor_size_and_font_growth(
    tmp_path: Path,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "program-layout.movix")
    window.resize(1_024, 680)
    window.show()
    app.processEvents()
    panel = window._current_runtime().program_settings_panel
    _assert_program_settings_panel_layout(panel)

    enlarged = panel.font()
    enlarged.setPointSize(enlarged.pointSize() + 8)
    panel.setFont(enlarged)
    app.processEvents()
    _assert_program_settings_panel_layout(panel)
    scroll_area = panel.findChild(QScrollArea, "program-settings-scroll-area")
    assert scroll_area is not None
    assert scroll_area.widgetResizable()
    _assert_program_settings_scroll_reaches(
        scroll_area,
        (*panel.fields.editors, panel.apply_button, panel.reset_button, panel.feedback),
    )
    panel_widgets = (*panel.fields.editors, panel.apply_button, panel.reset_button)
    _assert_tab_sequence(panel_widgets)
    _assert_tab_sequence(panel_widgets, backward=True)
    panel.show_feedback("Program Settings feedback " * 20)
    _assert_program_settings_scroll_reaches(scroll_area, (panel.feedback,))
    _dispose(window)


def test_new_project_dialog_layout_survives_font_growth(tmp_path: Path) -> None:
    app = _app()
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    dialog = _NewProjectDialog(initial_path=tmp_path / "layout-form.movix")
    dialog.resize(520, 420)
    dialog.show()
    app.processEvents()
    _assert_new_project_dialog_layout(dialog)

    enlarged = dialog.font()
    enlarged.setPointSize(enlarged.pointSize() + 8)
    dialog.setFont(enlarged)
    app.processEvents()
    _assert_new_project_dialog_layout(dialog)

    dialog.custom.click()
    dialog.advanced_toggle.setChecked(True)
    app.processEvents()
    _assert_new_project_dialog_layout(dialog)

    scroll_area = dialog.findChild(
        QScrollArea,
        "new-project-dialog-scroll-area",
    )
    assert scroll_area is not None
    _assert_program_settings_scroll_reaches(
        scroll_area,
        (
            dialog.name,
            dialog.location,
            dialog.landscape,
            dialog.portrait,
            dialog.custom,
            dialog.frame_rate,
            *dialog.fields.editors,
            dialog.summary,
            dialog.feedback,
            dialog.create_button,
            dialog.cancel_button,
        ),
    )
    # Radios inside one QGroupBox form a single tab stop (arrow keys move
    # within the group), so the linear Tab sequence is asserted per segment.
    _assert_tab_sequence((dialog.name, dialog.location, dialog.location_browse))
    dialog.location_browse.setFocus(Qt.FocusReason.OtherFocusReason)
    app.processEvents()
    QTest.keyClick(dialog.location_browse, Qt.Key.Key_Tab)
    app.processEvents()
    assert app.focusWidget() in (dialog.landscape, dialog.portrait, dialog.custom)
    trailing_widgets = (
        dialog.frame_rate,
        dialog.advanced_toggle,
        *dialog.fields.editors,
        dialog.create_button,
        dialog.cancel_button,
    )
    _assert_tab_sequence(trailing_widgets)
    _assert_tab_sequence(trailing_widgets, backward=True)
    dialog.frame_rate.setFocus(Qt.FocusReason.OtherFocusReason)
    app.processEvents()
    QTest.keyClick(
        dialog.frame_rate,
        Qt.Key.Key_Tab,
        Qt.KeyboardModifier.ShiftModifier,
    )
    app.processEvents()
    assert app.focusWidget() in (dialog.landscape, dialog.portrait, dialog.custom)
    dialog.feedback.setText("New project dialog feedback " * 20)
    _assert_program_settings_scroll_reaches(scroll_area, (dialog.feedback,))
    dialog.deleteLater()
    app.processEvents()


def test_new_project_dialog_defaults_to_a_valid_landscape_30_rate_form(
    tmp_path: Path,
) -> None:
    _app()
    from movix.ui.qt._workspace_new_project import COMMON_FRAME_RATES
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    dialog = _NewProjectDialog(initial_path=tmp_path / "default-form.movix")
    assert dialog.landscape.isChecked()
    assert dialog.name.text() == "default-form"
    assert dialog.location.text() == str(tmp_path)
    assert dialog.create_button.isEnabled()
    assert dialog.feedback.text() == ""
    assert dialog.fields.rate_numerator.isReadOnly()
    assert dialog.fields.width.isReadOnly()
    assert dialog.program_settings() == _new_settings()
    assert dialog.project_path() == tmp_path / "default-form.movix"
    assert dialog.summary.text().startswith("1920 × 1080")
    labels = tuple(label for label, _rate in COMMON_FRAME_RATES)
    assert labels == ("23.976", "24", "25", "29.97", "30", "50", "59.94", "60")
    assert dialog.frame_rate.currentData() == (30, 1)
    dialog.deleteLater()


def test_new_project_dialog_offers_exact_common_rates_and_vertical_frame(
    tmp_path: Path,
) -> None:
    _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    dialog = _NewProjectDialog(initial_path=tmp_path / "rates.movix")
    for row in range(dialog.frame_rate.count() - 1):
        dialog.frame_rate.setCurrentIndex(row)
        dialog.frame_rate.activated.emit(row)
        numerator, denominator = dialog.frame_rate.itemData(row)
        assert dialog.program_settings().edit_rate == FrameRate(
            numerator, denominator
        )
    dialog.frame_rate.setCurrentIndex(0)
    dialog.frame_rate.activated.emit(0)
    assert dialog.program_settings().edit_rate == FrameRate(24_000, 1_001)
    assert dialog.fields.rate_numerator.text() == "24000"
    assert dialog.fields.rate_denominator.text() == "1001"
    assert dialog.fields.rate_numerator.isReadOnly()

    dialog.portrait.click()
    assert dialog.program_settings() == ProgramSettings(
        FrameRate(24_000, 1_001),
        ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
    )
    assert dialog.fields.height.isReadOnly()

    dialog.custom.click()
    assert not dialog.fields.width.isReadOnly()
    dialog.fields.width.setText("2048")
    dialog.fields.height.setText("858")
    dialog.fields.par_numerator.setText("4")
    dialog.fields.par_denominator.setText("3")
    assert dialog.create_button.isEnabled()
    assert dialog.program_settings() == ProgramSettings(
        FrameRate(24_000, 1_001),
        ProgramCanvas(2_048, 858, Fraction(4, 3)),
    )

    custom_row = dialog.frame_rate.count() - 1
    dialog.frame_rate.setCurrentIndex(custom_row)
    dialog.frame_rate.activated.emit(custom_row)
    assert not dialog.fields.rate_numerator.isReadOnly()
    dialog.fields.rate_numerator.setText("48000")
    dialog.fields.rate_denominator.setText("1001")
    assert dialog.create_button.isEnabled()
    assert dialog.program_settings().edit_rate == FrameRate(48_000, 1_001)
    dialog.deleteLater()


@pytest.mark.parametrize(
    ("mutate", "expected_fragment"),
    (
        (lambda dialog: dialog.name.setText(""), "project name"),
        (lambda dialog: dialog.name.setText("   "), "project name"),
        (lambda dialog: dialog.name.setText(" padded "), "space"),
        (lambda dialog: dialog.name.setText("trailing."), "period"),
        (lambda dialog: dialog.name.setText("bad:name"), "cannot contain"),
        (lambda dialog: dialog.location.setText(""), "folder"),
        (
            lambda dialog: dialog.location.setText("/does/not/exist/movix"),
            "does not exist",
        ),
        (
            lambda dialog: dialog.custom.click()
            or dialog.fields.width.setText("not-an-integer"),
            "Width",
        ),
        (
            lambda dialog: dialog.custom.click()
            or dialog.fields.height.setText("0"),
            "greater than zero",
        ),
        (
            lambda dialog: dialog.custom.click()
            or dialog.fields.par_denominator.setText("0"),
            "greater than zero",
        ),
        (
            lambda dialog: dialog.frame_rate.setCurrentIndex(
                dialog.frame_rate.count() - 1
            )
            or dialog.fields.rate_numerator.setText("0"),
            "greater than zero",
        ),
    ),
)
def test_new_project_dialog_disables_create_with_a_typed_reason(
    tmp_path: Path,
    mutate,
    expected_fragment: str,
) -> None:
    _app()
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    dialog = _NewProjectDialog(initial_path=tmp_path / "invalid.movix")
    assert dialog.create_button.isEnabled()
    mutate(dialog)
    assert not dialog.create_button.isEnabled()
    assert expected_fragment in dialog.feedback.text()
    with pytest.raises(ValueError):
        dialog.program_settings()
    dialog.deleteLater()


def test_new_project_dialogs_are_isolated_drafts(tmp_path: Path) -> None:
    _app()
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    first = _NewProjectDialog(initial_path=tmp_path / "first.movix")
    first.portrait.click()
    first.custom.click()
    first.fields.width.setText("2048")
    first.fields.height.setText("858")

    second = _NewProjectDialog(initial_path=tmp_path / "second.movix")
    assert second.landscape.isChecked()
    assert second.fields.width.text() == "1920"
    assert second.fields.height.text() == "1080"
    assert second.name.text() == "second"
    assert second.create_button.isEnabled()

    third = _NewProjectDialog()
    assert third.name.text() == ""
    assert not third.create_button.isEnabled()
    assert third.location.text() != ""
    for dialog in (first, second, third):
        dialog.deleteLater()


@pytest.mark.parametrize(
    ("name", "expected_file_name"),
    (
        ("plain-name", "plain-name.movix"),
        ("name.with.dots", "name.with.dots.movix"),
        ("with.movix", "with.movix"),
        ("with.MOVIX", "with.movix"),
        ("name.with.dots.movix", "name.with.dots.movix"),
        ("UPPER", "UPPER.movix"),
    ),
)
def test_new_project_dialog_accepts_one_optional_movix_suffix(
    tmp_path: Path,
    name: str,
    expected_file_name: str,
) -> None:
    _app()
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    dialog = _NewProjectDialog(initial_path=tmp_path / "seed.movix")
    dialog.name.setText(name)
    assert dialog.create_button.isEnabled()
    assert dialog.feedback.text() == ""
    assert dialog.project_path() == tmp_path / expected_file_name
    assert dialog.project_path().name == expected_file_name
    dialog.deleteLater()


@pytest.mark.parametrize(
    ("name", "expected_fragment"),
    (
        (".movix", "more than the .movix extension"),
        (".MOVIX", "more than the .movix extension"),
        ("   ", "project name"),
        ("", "project name"),
        (" spaced.movix", "space"),
        ("spaced .movix", "space"),
        ("trailing..movix", "period"),
        ("bad:name.movix", "cannot contain"),
        ("bad/name", "cannot contain"),
    ),
)
def test_new_project_dialog_rejects_names_without_a_project_stem(
    tmp_path: Path,
    name: str,
    expected_fragment: str,
) -> None:
    _app()
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    dialog = _NewProjectDialog(initial_path=tmp_path / "seed.movix")
    dialog.name.setText(name)
    assert not dialog.create_button.isEnabled()
    assert expected_fragment in dialog.feedback.text()
    # The form stays open: an explicit Create with invalid input never accepts.
    dialog.show()
    dialog.create_button.click()
    dialog.accept()
    _app().processEvents()
    assert dialog.result() == QDialog.DialogCode.Rejected.value
    assert dialog.isVisible()
    assert expected_fragment in dialog.feedback.text()
    with pytest.raises(ValueError):
        dialog.program_settings()
    dialog.close()
    dialog.deleteLater()


def test_new_project_dialog_extension_only_name_dispatches_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _app()
    from PySide6.QtWidgets import QDialog
    from movix.app import CommandResultStatus
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _ExtensionOnlyDialog(_NewProjectDialog):
        def exec(self):
            self.name.setText(".movix")
            assert not self.create_button.isEnabled()
            self.create_button.click()
            self.accept()
            assert self.result() == QDialog.DialogCode.Rejected.value
            assert self.feedback.text()
            return QDialog.DialogCode.Rejected

    window = WorkspaceWindow()
    window._new_project_dialog_factory = _ExtensionOnlyDialog
    resumed = []
    monkeypatch.setattr(
        window,
        "_run_target_dialog_resume",
        lambda initial, payload: resumed.append(payload),
    )
    target = (tmp_path / ".movix").resolve()

    assert window.new_project(target) is None
    assert resumed == []
    assert not target.exists()
    assert window.workspace.observe().tabs == ()
    assert (
        window._last_lifecycle_result.status
        is CommandResultStatus.DIALOG_CANCELLED
    )
    _dispose(window)


def _begin_exact_drag(window: WorkspaceWindow, runtime, clip_id: str) -> None:
    _focus_timeline(window, runtime)
    _disable_all_magnetic(runtime)
    window._publish_timeline_selection(runtime, clip_id)
    window._publish_timeline_drag(runtime, True)
    assert runtime.drag_binding is not None


def _disable_all_magnetic(runtime) -> None:
    """Turn off every MEDIA Track's session-only magnetic switch.

    These tests exercise the exact (non-magnetic) Move path; the magnetic
    insert/reorder path is covered by the dedicated magnetic suites.
    """

    adapter = runtime.timeline
    envelope = adapter._input_envelope()
    if envelope is None:
        return
    for track in envelope.snapshot.tracks:
        if track.track_kind != "media":
            continue
        track_id = adapter._track_track_id(envelope, track)
        if track_id is not None and adapter.magnetic_track_enabled(track_id):
            adapter.set_magnetic_track_enabled(track_id, False)


def _focus_timeline(window: WorkspaceWindow, runtime) -> None:
    app = _app()
    window.show()
    window.tab_widget.setCurrentWidget(runtime.page)
    container = runtime.timeline._container
    assert container is not None
    container.setFocus(Qt.FocusReason.OtherFocusReason)
    app.processEvents()


def test_qt_interaction_observer_coalesces_all_related_events_in_one_turn() -> None:
    app = _app()
    parent = QWidget()
    deliveries = []
    observer = _WorkspaceCommandInteraction(
        parent,
        lambda: deliveries.append(observer.observe()),
    )

    for event_type in (
        QEvent.Type.Show,
        QEvent.Type.Hide,
        QEvent.Type.FocusIn,
        QEvent.Type.FocusOut,
        QEvent.Type.WindowActivate,
        QEvent.Type.WindowDeactivate,
    ):
        observer.eventFilter(parent, QEvent(event_type))
    observer.eventFilter(parent, QInputMethodEvent("draft", []))
    observer.eventFilter(parent, QInputMethodEvent("", []))
    observer.eventFilter(parent, QInputMethodEvent("final", []))

    assert deliveries == []
    app.processEvents()
    assert len(deliveries) == 1
    assert deliveries[0][2]

    observer.eventFilter(parent, QEvent(QEvent.Type.MouseMove))
    app.processEvents()
    assert len(deliveries) == 1

    app.removeEventFilter(observer)
    parent.deleteLater()
    app.processEvents()


def test_qt_interaction_observer_coalesces_qquick_window_focus_events() -> None:
    app = _app()
    parent = QWidget()
    native_window = QWindow()
    deliveries = []
    observer = _WorkspaceCommandInteraction(
        parent,
        lambda: deliveries.append(observer.observe()),
    )

    observer.eventFilter(native_window, QEvent(QEvent.Type.FocusIn))
    observer.eventFilter(native_window, QEvent(QEvent.Type.FocusOut))
    assert deliveries == []
    app.processEvents()
    assert len(deliveries) == 1

    app.removeEventFilter(observer)
    native_window.deleteLater()
    parent.deleteLater()
    app.processEvents()


def test_qt_interaction_observer_reentrant_burst_delivers_one_final_successor() -> None:
    app = _app()
    dialog = QDialog()
    editor = QLineEdit(dialog)
    dialog.setModal(True)
    dialog.show()
    editor.setFocus(Qt.FocusReason.OtherFocusReason)
    app.processEvents()
    assert app.activeModalWidget() is dialog
    assert app.focusWidget() is editor

    deliveries = []
    observer = None

    def callback() -> None:
        deliveries.append(observer.observe())
        if len(deliveries) == 1:
            for event_type in (
                QEvent.Type.Show,
                QEvent.Type.FocusIn,
                QEvent.Type.WindowActivate,
            ):
                observer.eventFilter(editor, QEvent(event_type))
            observer.eventFilter(editor, QInputMethodEvent("draft", []))
            observer.eventFilter(editor, QInputMethodEvent("", []))
            observer.eventFilter(editor, QInputMethodEvent("final", []))

    observer = _WorkspaceCommandInteraction(dialog, callback)
    observer.eventFilter(editor, QEvent(QEvent.Type.FocusIn))
    for _ in range(3):
        app.processEvents()

    assert deliveries == [
        (FocusScope.TEXT_INPUT, True, False),
        (FocusScope.TEXT_INPUT, True, True),
    ]

    observer.eventFilter(editor, QInputMethodEvent("", []))
    for _ in range(2):
        app.processEvents()
    assert deliveries[-1] == (FocusScope.TEXT_INPUT, True, False)
    assert len(deliveries) == 3

    app.removeEventFilter(observer)
    dialog.hide()
    dialog.deleteLater()
    app.processEvents()


def test_qt_interaction_observer_callback_error_does_not_stall_next_burst() -> None:
    app = _app()
    parent = QWidget()
    calls = []

    def fail_once() -> None:
        calls.append(len(calls) + 1)
        if len(calls) == 1:
            raise RuntimeError("interaction projection failed")

    observer = _WorkspaceCommandInteraction(parent, fail_once)
    observer.eventFilter(parent, QEvent(QEvent.Type.Show))
    with pytest.raises(RuntimeError, match="interaction projection failed"):
        observer._deliver()
    assert not observer._delivery_pending
    assert not observer._delivery_running

    app.processEvents()
    observer.eventFilter(parent, QEvent(QEvent.Type.Hide))
    app.processEvents()
    assert calls == [1, 2]

    app.removeEventFilter(observer)
    parent.deleteLater()
    app.processEvents()


def test_qt_product_sources_do_not_retain_editing_facade_or_private_registry() -> None:
    qt_root = Path(__file__).resolve().parents[2] / "src" / "movix" / "ui" / "qt"
    product_sources = "\n".join(
        path.read_text(encoding="utf-8") for path in sorted(qt_root.glob("*.py"))
    )
    assert "movix.editing" not in product_sources
    assert "TimelineEditCoordinator" not in product_sources
    assert "runtime.coordinator" not in product_sources
    assert "_COMMAND_REGISTRY" not in product_sources
    assert "_COMMAND_DEFINITIONS" not in product_sources


def test_product_menu_and_shortcut_actions_project_the_same_public_state(
    tmp_path: Path,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "actions.movix")
    app.processEvents()
    snapshot = window._command_router.snapshot()
    menus = window.findChildren(QMenu)
    assert menus
    assert not any(
        child.objectName() == "movix-main-toolbar"
        for child in window.findChildren(QWidget)
    )
    assert not any(menu.title() == "&View" for menu in menus)
    for key, command_id in window._action_commands.items():
        action = window._actions[key]
        state = snapshot.state_for(command_id)
        assert action.property("movixCommandId") == command_id.value
        assert action.isVisible() is state.visible
        assert action.isEnabled() is state.enabled
        feedback = _command_feedback_text(action, state.reason_code)
        assert action.toolTip() == feedback
        assert action.statusTip() == feedback
        for reason_code in CommandReasonCode:
            assert reason_code.value not in action.toolTip()
            assert reason_code.value not in action.statusTip()
        if key.startswith("timeline_"):
            assert sum(action in menu.actions() for menu in menus) == 0
            continue
        assert sum(action in menu.actions() for menu in menus) == 1, key
    _dispose(window)


def test_timeline_viewport_actions_and_local_tools_share_router_effect_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "timeline-tools.movix"))
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    timeline = runtime.timeline
    window.show()
    app.processEvents()
    assert timeline._container is not None
    timeline._container.setFocus()
    app.processEvents()

    actions = tuple(
        window._actions[key]
        for key in (
            "timeline_zoom_out",
            "timeline_zoom_in",
            "timeline_fit_sequence",
            "timeline_fit_selection",
        )
    )
    buttons = runtime.workspace_layout.timeline_tool_buttons
    assert len(buttons) == 6
    assert all(isinstance(button, QToolButton) for button in buttons)
    assert tuple(button.defaultAction() for button in buttons[2:]) == actions
    assert all(
        button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
        for button in buttons
    )
    assert all(
        button.focusPolicy() == Qt.FocusPolicy.NoFocus for button in buttons
    )
    assert all(button.size() == QSize(28, 28) for button in buttons)
    assert all(button.iconSize() == QSize(18, 18) for button in buttons)
    icon_pixels = tuple(_icon_pixels(button) for button in buttons)
    assert len(set(icon_pixels)) == 6
    snap_button = runtime.workspace_layout.timeline_snap_button
    assert snap_button.size() == QSize(28, 28)
    assert snap_button.iconSize() == QSize(18, 18)
    assert _icon_pixels(buttons[5]) != _icon_pixels(snap_button)
    assert actions[0].shortcut() == QKeySequence("-")
    assert actions[1].shortcut() == QKeySequence("+")
    assert actions[2].shortcut().isEmpty()
    assert actions[3].shortcut().isEmpty()
    assert "timeline_zoom_reset" not in window._actions
    assert not actions[3].isEnabled()
    assert actions[3].toolTip() == (
        "Fit Selection - Select at least one Timeline clip first."
    )
    assert buttons[5].toolTip() == actions[3].toolTip()
    assert buttons[5].statusTip() == actions[3].statusTip()
    _select_timeline_clip(runtime, "clip-v1-001")
    app.processEvents()
    assert actions[3].isEnabled()

    calls = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        result = dispatch(invocation)
        if invocation.command_id in {
            CommandId.VIEW_TIMELINE_ZOOM_OUT,
            CommandId.VIEW_TIMELINE_ZOOM_IN,
            CommandId.VIEW_TIMELINE_FIT_SEQUENCE,
            CommandId.VIEW_TIMELINE_FIT_SELECTION,
        }:
            calls.append((invocation, result))
        return result

    monkeypatch.setattr(
        window._command_router,
        "dispatch",
        capture,
    )
    app.processEvents()
    calls.clear()
    for button, action, command_id in zip(
        buttons[2:5],
        actions[:3],
        (
            CommandId.VIEW_TIMELINE_ZOOM_OUT,
            CommandId.VIEW_TIMELINE_ZOOM_IN,
            CommandId.VIEW_TIMELINE_FIT_SEQUENCE,
        ),
    ):
        assert action.isEnabled()
        button.click()
        app.processEvents()
        invocation, result = calls[-1]
        assert invocation.command_id is command_id
        assert result.status is CommandResultStatus.EFFECT_REQUIRED
        assert result.shell_effect is not None
        assert (
            result.shell_effect.kind
            is CommandShellEffectKind.APPLY_TIMELINE_VIEWPORT
        )
        assert not hasattr(result.shell_effect, "viewport_proposal")

    buttons[5].click()
    app.processEvents()
    invocation, result = calls[-1]
    assert invocation.command_id is CommandId.VIEW_TIMELINE_FIT_SELECTION
    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.shell_effect is not None
    assert not hasattr(result.shell_effect, "viewport_proposal")
    assert timeline._accepted_render_envelope is not None
    _dispose(window)


def test_timeline_local_tools_use_exhaustive_typed_feedback_without_effect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    assert set(_COMMAND_REASON_USER_TEXT) == set(CommandReasonCode)
    for reason_code, text in _COMMAND_REASON_USER_TEXT.items():
        assert reason_code.value not in text
        assert "_" not in text

    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "typed-feedback.movix"))
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    timeline = runtime.timeline
    buttons = runtime.workspace_layout.timeline_tool_buttons
    viewport_buttons = buttons[2:]
    actions = tuple(
        window._actions[key]
        for key in (
            "timeline_zoom_out",
            "timeline_zoom_in",
            "timeline_fit_sequence",
            "timeline_fit_selection",
        )
    )

    window.tab_widget.setFocus()
    app.processEvents()
    focus_widget = app.focusWidget()
    assert focus_widget is not None
    assert focus_widget is not timeline._container
    snapshot = window._command_router.snapshot()
    action_keys = (
        "timeline_zoom_out",
        "timeline_zoom_in",
        "timeline_fit_sequence",
        "timeline_fit_selection",
    )
    for key, action, button in zip(action_keys, actions, viewport_buttons):
        state = snapshot.state_for(window._action_commands[key])
        assert state.reason_code is CommandReasonCode.FOCUS_OUTSIDE_SCOPE
        feedback = _command_feedback_text(action, state.reason_code)
        # The shared QAction keeps the strict focus-local feedback; the visible
        # Timeline entry owns its own context, so its press transfers command
        # ownership and it never reports "input is owned elsewhere".
        assert feedback == f"{action.text()} - Focus the Timeline first."
        assert action.toolTip() == feedback
        assert action.statusTip() == feedback
        entry_feedback = action.text().replace("&", "").replace("…", "")
        assert button.toolTip() == entry_feedback
        assert button.statusTip() == entry_feedback
        assert button.isEnabled()
        for reason_code in CommandReasonCode:
            assert reason_code.value not in action.toolTip()
            assert reason_code.value not in action.statusTip()
    before_workspace = window._workspace.observe()
    before_snapshot = window._command_router.snapshot()
    before_envelope = timeline._accepted_render_envelope
    before_high_water = timeline.navigation_tail_high_water
    dispatch_calls = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    QTest.mouseMove(viewport_buttons[1], QPoint(5, 5))
    app.processEvents()
    assert app.focusWidget() is focus_widget
    assert window._workspace.observe() == before_workspace
    assert window._command_router.snapshot() == before_snapshot
    assert timeline._accepted_render_envelope is before_envelope
    assert timeline.navigation_tail_high_water == before_high_water
    before_scale = timeline._input_envelope().viewport.horizontal_scale
    viewport_buttons[1].click()
    app.processEvents()
    # One pointer activation owns its context: it transfers focus and dispatches
    # the very same viewport command exactly once.
    assert [call.command_id for call in dispatch_calls] == [
        CommandId.VIEW_TIMELINE_ZOOM_IN
    ]
    assert app.focusWidget() is timeline._container
    assert timeline._input_envelope().viewport.horizontal_scale > before_scale
    # A viewport command never writes Project, history or dirty state.
    assert window._workspace.observe() == before_workspace

    dispatch_calls.clear()
    timeline._container.setFocus()
    app.processEvents()
    snapshot = window._command_router.snapshot()
    fit_selection = actions[3]
    fit_selection_state = snapshot.state_for(
        window._action_commands["timeline_fit_selection"]
    )
    assert fit_selection_state.reason_code is CommandReasonCode.NO_SELECTION
    # A real target-side refusal still disables the entry and keeps its reason.
    assert fit_selection.toolTip() == (
        "Fit Selection - Select at least one Timeline clip first."
    )
    assert viewport_buttons[3].toolTip() == fit_selection.toolTip()
    assert viewport_buttons[3].statusTip() == fit_selection.statusTip()
    assert viewport_buttons[3].isEnabled() is False
    viewport_buttons[3].click()
    app.processEvents()
    assert not dispatch_calls
    assert app.focusWidget() is timeline._container
    assert window._workspace.observe() == before_workspace
    _dispose(window)


def test_real_qquick_clip_click_refreshes_timeline_tools_without_toolbar_focus(
    tmp_path: Path,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "timeline-clip-focus.movix"))
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    timeline = runtime.timeline
    container = timeline._container
    assert container is not None
    action_keys = (
        "timeline_zoom_out",
        "timeline_zoom_in",
        "timeline_fit_sequence",
        "timeline_fit_selection",
    )
    actions = tuple(window._actions[key] for key in action_keys)
    buttons = runtime.workspace_layout.timeline_tool_buttons
    viewport_buttons = buttons[2:]
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    before = session.observe()
    assert before.project is not None
    before_project = create_project_semantic_snapshot(before.project)
    before_history = before.editing.history
    before_project_revision = before.state.project_revision
    before_dirty = before.state.is_dirty

    def settle_events() -> None:
        for _ in range(3):
            app.processEvents()
            QTest.qWait(0)

    window.tab_widget.setFocus()
    app.processEvents()
    assert window._interaction_observer.observe()[0] is not FocusScope.TIMELINE

    clip_point = _timeline_card_point(runtime, "clip-v1-001")
    QTest.mouseClick(
        container,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(round(clip_point.x()), round(clip_point.y())),
    )
    settle_events()

    assert window._interaction_observer.observe()[0] is FocusScope.TIMELINE
    target = window._command_router.snapshot().current_target
    assert target is not None
    assert target.focus_scope is FocusScope.TIMELINE
    assert all(action.isEnabled() for action in actions), (
        tuple(
            key
            for key, action in zip(action_keys, actions)
            if not action.isEnabled()
        ),
        timeline.selected_clip_id,
        window._command_router.snapshot().current_target,
    )
    assert all(
        window._command_router.snapshot()
        .state_for(window._action_commands[key])
        .enabled
        for key in action_keys
    )
    assert all(button.isEnabled() for button in buttons[2:])
    assert timeline.selected_clip_id == "clip-v1-001"

    envelope = timeline._accepted_render_envelope
    assert envelope is not None
    blank_point = next(
        (
            QPoint(x, y)
            for y in (
                container.height() // 2,
                container.height() - 10,
                10,
            )
            for x in (container.width() // 2, 10)
            if container.rect().contains(QPoint(x, y))
            and timeline._hit_test_at(QPointF(x, y), envelope) is None
        ),
        None,
    )
    assert blank_point is not None
    QTest.mouseMove(container, blank_point)
    QTest.mouseClick(
        container,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        blank_point,
    )
    settle_events()

    snapshot = window._command_router.snapshot()
    fit_selection = actions[3]
    assert window._interaction_observer.observe()[0] is FocusScope.TIMELINE
    assert all(action.isEnabled() for action in actions[:3])
    assert not fit_selection.isEnabled()
    assert (
        snapshot.state_for(
            window._action_commands["timeline_fit_selection"]
        ).reason_code
        is CommandReasonCode.NO_SELECTION
    )
    assert timeline.selected_clip_id is None
    assert all(button.isEnabled() for button in buttons[2:5])
    assert not buttons[5].isEnabled()

    text_input = runtime.program_settings_panel.fields.width
    text_input.setFocus(Qt.FocusReason.OtherFocusReason)
    settle_events()
    assert window._interaction_observer.observe()[0] is FocusScope.TEXT_INPUT
    assert not any(action.isEnabled() for action in actions)
    # "Input is owned elsewhere" no longer makes a Timeline entry dead: its press
    # finishes the field boundary and transfers command ownership, so every
    # viewport entry stays reachable and a target-side refusal happens at
    # activation with the owner's own reason.
    assert all(button.isEnabled() for button in viewport_buttons)

    QTest.mouseMove(viewport_buttons[1], QPoint(5, 5))
    settle_events()
    assert not any(action.isEnabled() for action in actions)
    assert all(button.isEnabled() for button in viewport_buttons)

    window.tab_widget.setFocus()
    settle_events()
    assert window._interaction_observer.observe()[0] is not FocusScope.TIMELINE
    assert not any(action.isEnabled() for action in actions)
    assert all(button.isEnabled() for button in viewport_buttons)

    container.setFocus(Qt.FocusReason.OtherFocusReason)
    settle_events()
    assert window._interaction_observer.observe()[0] is FocusScope.TIMELINE
    assert all(action.isEnabled() for action in actions[:3])
    assert not actions[3].isEnabled()
    assert all(button.isEnabled() for button in viewport_buttons[:3])
    assert not viewport_buttons[3].isEnabled()
    after = session.observe()
    assert after.project is not None
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before_history
    assert after.state.project_revision == before_project_revision
    assert after.state.is_dirty is before_dirty
    _dispose(window)


def test_export_action_toggles_exact_panel_with_unique_exactly_once_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "export-panel-toggle.movix")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    action = window._actions["export"]
    file_menu = next(menu for menu in window.findChildren(QMenu) if menu.title() == "&File")

    assert sum(item is action for item in file_menu.actions()) == 1
    menu_export = next(item for item in file_menu.actions() if item is action)

    assert menu_export is action
    assert runtime.export_panel.isHidden()
    assert action.isVisible()
    assert action.isEnabled()
    assert action.isCheckable()
    assert not action.isChecked()

    results = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        result = dispatch(invocation)
        if invocation.command_id is CommandId.EXPORT_OPEN_PANEL:
            results.append(result)
        return result

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    expected_visibility = (True, False, True)
    for expected in expected_visibility:
        menu_export.trigger()
        app.processEvents()
        result = results[-1]
        effect = result.shell_effect
        assert result.status is CommandResultStatus.EFFECT_REQUIRED
        assert effect is not None
        assert effect.kind is CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE
        assert effect.origin.target is not None
        assert effect.origin.target.tab_id == runtime.tab_id
        assert effect.target_visible is expected
        assert runtime.export_panel.isHidden() is not expected
        assert action.isChecked() is expected

    effect_ids = [result.shell_effect.effect_id for result in results]
    assert len(effect_ids) == len(set(effect_ids)) == 3
    ledger_size = len(window._effect_executor._ledger)
    replay = window._effect_executor.consume(results[0])
    assert replay.succeeded
    assert len(window._effect_executor._ledger) == ledger_size
    assert not runtime.export_panel.isHidden()
    assert action.isChecked()
    _dispose(window)


def test_timeline_local_delete_ignores_auto_repeat_and_uses_router_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "delete.movix"))
    runtime = window._current_runtime()
    _select_timeline_clip(runtime, "clip-v1-001")
    runtime.timeline.setFocus()
    app.processEvents()
    calls = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        calls.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    repeated = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Delete,
        Qt.KeyboardModifier.NoModifier,
        "",
        True,
        3,
    )
    runtime.timeline.keyPressEvent(repeated)
    assert calls == []
    single = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Delete,
        Qt.KeyboardModifier.NoModifier,
    )
    runtime.timeline.keyPressEvent(single)
    assert len(calls) == 1
    assert calls[0].command_id is CommandId.EDIT_DELETE
    assert calls[0].target.tab_id == runtime.tab_id
    _dispose(window)


def test_text_focus_modal_drag_and_selection_reproject_delete_reason(
    tmp_path: Path,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "focus.movix"))
    runtime = window._current_runtime()
    _select_timeline_clip(runtime, "clip-v1-001")
    app.processEvents()
    timeline = window._command_router.snapshot()
    window._command_router.update_interaction(
        target=timeline.current_target,
        focus_scope=FocusScope.TIMELINE,
    )
    timeline = window._command_router.snapshot()
    assert timeline.state_for(CommandId.EDIT_DELETE).enabled
    target = timeline.current_target
    window._command_router.update_interaction(
        target=target,
        focus_scope=FocusScope.TEXT_INPUT,
    )
    text = window._command_router.snapshot()
    assert text.state_for(CommandId.EDIT_DELETE).reason_code.value == "text_input_active"
    window._command_router.update_interaction(
        target=text.current_target,
        focus_scope=FocusScope.TIMELINE,
        timeline_drag_active=True,
    )
    drag = window._command_router.snapshot()
    assert drag.state_for(CommandId.EDIT_DELETE).reason_code.value == "timeline_drag_active"
    window._project_actions(drag)
    assert not window._actions["delete"].isEnabled()
    _dispose(window)


def test_export_panel_effect_refresh_failure_never_replays_visibility_sink(
    tmp_path: Path,
) -> None:
    _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "export-refresh-failure.movix")
    panel = QWidget(window)
    panel.hide()
    snapshot = window._command_router.snapshot()
    result = window._command_router.dispatch(
        WorkspaceCommandInvocation(
            "export-refresh-failure-effect",
            CommandId.EXPORT_OPEN_PANEL,
            snapshot.workspace_revision,
            target=snapshot.current_target,
        )
    )
    calls = 0

    def apply_panel(effect):
        nonlocal calls
        calls += 1
        panel.setVisible(effect.target_visible)
        window._command_router.update_interaction(
            target=window._command_router.snapshot().current_target,
            export_panel_visible=not panel.isHidden(),
        )
        return (not panel.isHidden()) is effect.target_visible

    executor = _WorkspaceCommandEffectExecutor(
        window,
        window._command_router,
        refresh_callback=lambda *_args: (_ for _ in ()).throw(
            RuntimeError("refresh failed")
        ),
        panel_callback=apply_panel,
        theme_callback=lambda _effect: False,
        close_callback=lambda: None,
    )

    with pytest.raises(RuntimeError, match="refresh failed"):
        executor.consume(result)
    replay = executor.consume(result)

    assert replay.succeeded
    assert calls == 1
    assert not panel.isHidden()
    assert executor._ledger[result.shell_effect.effect_id] is replay
    _dispose(window)


def test_shell_effect_failure_uses_stable_workspace_caught_diagnostic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "shell-effect-failure.movix")
    router = window._command_router
    observations = []

    def capture_caught_exception(**kwargs) -> bool:
        observations.append(kwargs)
        return True

    monkeypatch.setattr(
        router,
        "_observe_workspace_caught_exception",
        capture_caught_exception,
    )
    snapshot = router.snapshot()
    result = router.dispatch(
        WorkspaceCommandInvocation(
            "shell-effect-failure",
            CommandId.EXPORT_OPEN_PANEL,
            snapshot.workspace_revision,
            target=snapshot.current_target,
        )
    )

    executor = _WorkspaceCommandEffectExecutor(
        window,
        router,
        refresh_callback=lambda *_args: None,
        panel_callback=lambda _effect: (_ for _ in ()).throw(
            RuntimeError("RAW_SHELL_EFFECT_MESSAGE")
        ),
        theme_callback=lambda _effect: False,
        close_callback=lambda: None,
    )
    outcome = executor.consume(result)

    assert not outcome.succeeded
    assert outcome.detail == _workspace_caught_error_text(
        "workspace_shell_effect_failed"
    )
    assert (
        outcome.detail
        == "A workspace shell effect failed. Investigate this issue in Diagnostics."
    )
    assert len(observations) == 1
    observation = observations[0]
    assert observation["code"] == "workspace_shell_effect_failed"
    assert observation["phase"] == "shell_effect"
    assert observation["effect_kind"] == "set_export_panel_visible"
    assert isinstance(observation["exception"], RuntimeError)
    assert "RAW_SHELL_EFFECT_MESSAGE" not in outcome.detail
    _dispose(window)


def test_split_local_request_uses_frame_aligned_playhead_and_exact_origin(
    tmp_path: Path,
) -> None:
    _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "split.movix"))
    runtime = window._current_runtime()
    window.show()
    _app().processEvents()
    assert runtime.timeline._container is not None
    runtime.timeline._container.setFocus()
    _app().processEvents()
    _select_timeline_clip(runtime, "clip-v1-001")
    result = window._dispatch_timeline_command(
        runtime,
        CommandId.EDIT_SPLIT,
        Time(1001, 1000),
    )
    assert result.status is CommandResultStatus.EXECUTED
    assert result.origin.target.tab_id == runtime.tab_id
    assert result.project_edit_result.status.value == "committed"
    _dispose(window)


def test_product_preview_slider_seek_uses_latest_release_and_exact_current_tab(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    _disable_real_video_requests(monkeypatch)
    window = WorkspaceWindow()
    window.open_project(
        _video_only_compiled_path(
            tmp_path / "seek-a.movix",
            video_duration="1",
        )
    )
    window.open_project(_video_only_compiled_path(tmp_path / "seek-b.movix"))
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    preview_a = runtime_a.preview_runtime
    preview_b = runtime_b.preview_runtime
    assert preview_a is not None and preview_b is not None
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()

    _accept_current_video_frame(runtime_a, label="a-at-zero")
    paused_generation = preview_a.coordinator.state.generation
    slider = runtime_a.preview_panel.playhead_slider
    slider.sliderPressed.emit()
    slider.setValue(25)
    slider.sliderMoved.emit(25)
    first_scrub = preview_a.coordinator.state
    preview_a._controller.display_state(first_scrub)
    assert slider.value() == 25
    slider.setValue(50)
    slider.sliderMoved.emit(50)
    second_scrub = preview_a.coordinator.state
    pending_after_second = preview_a._scrub_pending_target
    slider.sliderReleased.emit()

    paused_sought = preview_a.coordinator.state
    # A slider drag is continuous silent scrub with latest-wins (PM-REQ-026,
    # PM-REQ-028): the newest target replaces the older one, intermediate
    # samples are coalesced behind the bounded window instead of each becoming
    # a fresh generation, and the release commits that latest value as the
    # newest exact request.
    assert first_scrub.generation > paused_generation
    assert first_scrub.position == Time.seconds(1)
    assert not first_scrub.requested_playing
    assert second_scrub.generation == first_scrub.generation
    assert pending_after_second == Time.seconds(2)
    assert paused_sought.generation > first_scrub.generation
    assert paused_sought.position == Time.seconds(2)
    assert paused_sought.playback_status is PlaybackStatus.PAUSED
    assert not paused_sought.requested_playing

    preview_a._seek(Time.zero())
    _accept_current_video_frame(runtime_a, label="a-playing")
    observation, error = preview_a.invoke_preview(CommandId.PLAYBACK_TOGGLE)
    assert error is None
    assert observation.requested_playing
    playing_generation = preview_a.coordinator.state.generation
    old_state = preview_a.coordinator.state
    b_state = preview_b.coordinator.state

    slider.sliderPressed.emit()
    slider.setValue(25)
    slider.sliderMoved.emit(25)
    first_playing_scrub = preview_a.coordinator.state
    preview_a._controller.display_state(first_playing_scrub)
    assert slider.value() == 25
    # Scrub owns the position silently while the drag is in progress.
    assert not first_playing_scrub.requested_playing
    assert first_playing_scrub.playback_status is PlaybackStatus.PAUSED
    slider.setValue(50)
    slider.sliderMoved.emit(50)
    slider.sliderReleased.emit()

    playing_sought = preview_a.coordinator.state
    assert first_playing_scrub.generation > playing_generation
    assert first_playing_scrub.position == Time.seconds(1)
    assert playing_sought.generation > first_playing_scrub.generation
    assert playing_sought.position == Time.seconds(2)
    assert playing_sought.requested_playing
    assert playing_sought.playback_status is PlaybackStatus.PLAYING
    assert playing_sought.visual_status is VisualStatus.GAP

    stale_frame = AVPreviewFrame(
        generation=old_state.generation,
        clip_id="clip-v1-001",
        presentation_time=old_state.position,
        label="stale-frame",
    )
    stale_error = PlaybackError(
        generation=old_state.generation,
        device_epoch=old_state.device_epoch,
        kind=PlaybackErrorKind.MEDIA,
        code="stale",
        message="stale error",
    )
    stale_finished = PlaybackWorkerFinished(
        generation=old_state.generation,
        device_epoch=old_state.device_epoch,
        kind=PlaybackWorkerKind.VIDEO,
    )
    assert preview_a.coordinator.accept_video_frame(stale_frame) is playing_sought
    assert preview_a.coordinator.accept_error(stale_error) is playing_sought
    assert preview_a.coordinator.accept_worker_finished(stale_finished) is playing_sought

    b_slider = runtime_b.preview_panel.playhead_slider
    b_slider.sliderPressed.emit()
    b_slider.setValue(25)
    b_slider.sliderMoved.emit(25)
    b_slider.sliderReleased.emit()
    # The untouched tab keeps its transport identity. The automatic preview
    # raster tier may legitimately resolve when the monitor reports its physical
    # pixels, so identity is asserted on the transport facts, not the DTO object.
    b_after = preview_b.coordinator.state
    assert b_after.generation == b_state.generation
    assert b_after.position == b_state.position
    assert b_after.playback_status is b_state.playback_status
    assert b_after.preview_quality is b_state.preview_quality
    if b_state.video_request is None:
        assert b_after.video_request is None
    else:
        # Same current demand; only the derived preview raster may differ.
        assert b_after.video_request is not None
        b_request = b_after.video_request
        assert b_request.timeline_time == b_state.video_request.timeline_time
        assert b_request.canvas == b_state.video_request.canvas
        assert b_request.layers == b_state.video_request.layers

    fresh_error = PlaybackError(
        generation=playing_sought.generation,
        device_epoch=playing_sought.device_epoch,
        kind=PlaybackErrorKind.MEDIA,
        code="fresh",
        message="fresh error",
    )
    preview_a._controller.display_state(
        preview_a.coordinator.accept_error(fresh_error)
    )
    assert runtime_a.preview_panel.retry_enabled
    assert not runtime_a.preview_panel.play_enabled
    assert runtime_a.preview_panel.seek_enabled
    assert not runtime_b.preview_panel.retry_enabled
    _dispose(window)


def test_product_preview_can_play_after_paused_mouse_seek(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    _disable_real_video_requests(monkeypatch)
    window = WorkspaceWindow()
    window.open_project(
        _video_only_compiled_path(
            tmp_path / "mouse-seek-replay.movix",
            video_duration="4",
        )
    )
    runtime = window._current_runtime()
    preview = runtime.preview_runtime
    assert preview is not None
    _wait_for_preview_admission(runtime)
    _accept_current_video_frame(runtime, label="ready")
    window.show()
    app.processEvents()

    play_button = runtime.preview_panel._play_pause_button
    slider = runtime.preview_panel.playhead_slider
    QTest.mouseClick(play_button, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert preview.coordinator.state.requested_playing
    QTest.mouseClick(play_button, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert not preview.coordinator.state.requested_playing

    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    handle = slider.style().subControlRect(
        QStyle.ComplexControl.CC_Slider,
        option,
        QStyle.SubControl.SC_SliderHandle,
        slider,
    )
    start = handle.center()
    end = QPoint(max(start.x() + 1, slider.width() // 2), start.y())
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(slider, end)
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=end)
    app.processEvents()

    assert preview.coordinator.state.position > Time.zero()
    assert not preview.coordinator.state.requested_playing
    assert runtime.preview_panel.play_enabled
    QTest.mouseClick(play_button, Qt.MouseButton.LeftButton)
    app.processEvents()
    assert preview.coordinator.state.requested_playing
    assert runtime.preview_panel.pause_enabled
    _dispose(window)


def test_trim_commit_refreshes_exact_preview_once_and_undo_restores_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    _disable_real_video_requests(monkeypatch)
    window = WorkspaceWindow()
    window.open_project(_video_only_compiled_path(tmp_path / "trim-a.movix"))
    window.open_project(_video_only_compiled_path(tmp_path / "trim-b.movix"))
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    preview_a = runtime_a.preview_runtime
    preview_b = runtime_b.preview_runtime
    assert preview_a is not None and preview_b is not None
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()

    preview_a._seek(Time.seconds(2))
    _accept_current_video_frame(runtime_a, label="trimmed-away")
    initial_coordinator = preview_a.coordinator
    initial_generation = initial_coordinator.state.generation
    b_state = preview_b.coordinator.state
    refresh_calls = []
    refresh_project = preview_a.refresh_project

    def record_refresh(project, project_path, project_revision=None):
        refresh_calls.append((project, project_path))
        return refresh_project(project, project_path, project_revision)

    monkeypatch.setattr(preview_a, "refresh_project", record_refresh)
    _begin_exact_drag(window, runtime_a, "clip-v1-001")
    window._apply_intent(
        runtime_a,
        TrimClipEndIntent("clip-v1-001", Time.seconds(1)),
    )
    _wait_for_preview_admission(runtime_a)

    trimmed = preview_a.coordinator.state
    assert len(refresh_calls) == 1
    assert preview_a.coordinator is initial_coordinator
    assert trimmed.generation > initial_generation
    assert trimmed.position == Time.seconds(2)
    assert trimmed.playback_status is PlaybackStatus.PAUSED
    assert trimmed.visual_status is VisualStatus.GAP
    assert not trimmed.requested_playing
    assert trimmed.frame is None
    assert _history_cursor(window, runtime_a) == 1
    assert _history_cursor(window, runtime_b) == 0
    # The untouched tab keeps its transport identity. The automatic preview
    # raster tier may legitimately resolve when the monitor reports its physical
    # pixels, so identity is asserted on the transport facts, not the DTO object.
    b_after = preview_b.coordinator.state
    assert b_after.generation == b_state.generation
    assert b_after.position == b_state.position
    assert b_after.playback_status is b_state.playback_status
    assert b_after.preview_quality is b_state.preview_quality
    if b_state.video_request is None:
        assert b_after.video_request is None
    else:
        # Same current demand; only the derived preview raster may differ.
        assert b_after.video_request is not None
        b_request = b_after.video_request
        assert b_request.timeline_time == b_state.video_request.timeline_time
        assert b_request.canvas == b_state.video_request.canvas
        assert b_request.layers == b_state.video_request.layers
    session = window.workspace.get_project_session(
        tab_id=tab_a.tab_id,
        session_id=tab_a.session_id,
    )
    project = session.observe().project
    assert project is not None
    timeline = project.timeline
    assert timeline.get_clip("clip-v1-001").timeline_range.end == Time.seconds(1)

    coordinator_before_undo = preview_a.coordinator
    undo = window.undo_current()
    assert undo.status is CommandResultStatus.EXECUTED
    _wait_for_preview_admission(runtime_a)
    assert _history_cursor(window, runtime_a) == 0
    assert len(refresh_calls) == 2
    restored_project = session.observe().project
    assert restored_project is not None
    restored_timeline = restored_project.timeline
    assert (
        restored_timeline.get_clip("clip-v1-001").timeline_range.end
        == Time.seconds(4)
    )
    assert preview_a.coordinator is coordinator_before_undo
    assert preview_a.coordinator.state.generation > trimmed.generation
    # The untouched tab keeps its transport identity. The automatic preview
    # raster tier may legitimately resolve when the monitor reports its physical
    # pixels, so identity is asserted on the transport facts, not the DTO object.
    b_after = preview_b.coordinator.state
    assert b_after.generation == b_state.generation
    assert b_after.position == b_state.position
    assert b_after.playback_status is b_state.playback_status
    assert b_after.preview_quality is b_state.preview_quality
    if b_state.video_request is None:
        assert b_after.video_request is None
    else:
        # Same current demand; only the derived preview raster may differ.
        assert b_after.video_request is not None
        b_request = b_after.video_request
        assert b_request.timeline_time == b_state.video_request.timeline_time
        assert b_request.canvas == b_state.video_request.canvas
        assert b_request.layers == b_state.video_request.layers
    _dispose(window)


def test_move_commit_refreshes_playing_preview_without_cross_tab_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    _disable_real_video_requests(monkeypatch)
    window = WorkspaceWindow()
    window.open_project(_video_only_compiled_path(tmp_path / "move-a.movix"))
    window.open_project(_video_only_compiled_path(tmp_path / "move-b.movix"))
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    preview_a = runtime_a.preview_runtime
    preview_b = runtime_b.preview_runtime
    assert preview_a is not None and preview_b is not None
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()

    _accept_current_video_frame(runtime_a, label="before-move")
    observation, error = preview_a.invoke_preview(CommandId.PLAYBACK_TOGGLE)
    assert error is None
    assert observation.requested_playing
    initial_coordinator = preview_a.coordinator
    initial_generation = initial_coordinator.state.generation
    b_state = preview_b.coordinator.state
    refresh_calls = []
    refresh_project = preview_a.refresh_project

    def record_refresh(project, project_path, project_revision=None):
        refresh_calls.append((project, project_path))
        return refresh_project(project, project_path, project_revision)

    monkeypatch.setattr(preview_a, "refresh_project", record_refresh)
    _begin_exact_drag(window, runtime_a, "clip-v1-001")
    window._apply_intent(
        runtime_a,
        MoveClipIntent("clip-v1-001", Time.seconds(1)),
    )
    _wait_for_preview_admission(runtime_a)

    refreshed = preview_a.coordinator.state
    assert len(refresh_calls) == 1
    assert preview_a.coordinator is initial_coordinator
    assert refreshed.generation > initial_generation
    assert refreshed.requested_playing
    assert refreshed.playback_status in (PlaybackStatus.PLAYING, PlaybackStatus.BUFFERING)
    assert refreshed.visual_status is VisualStatus.GAP
    assert refreshed.frame is None
    assert _history_cursor(window, runtime_a) == 1
    assert _history_cursor(window, runtime_b) == 0
    # The untouched tab keeps its transport identity. The automatic preview
    # raster tier may legitimately resolve when the monitor reports its physical
    # pixels, so identity is asserted on the transport facts, not the DTO object.
    b_after = preview_b.coordinator.state
    assert b_after.generation == b_state.generation
    assert b_after.position == b_state.position
    assert b_after.playback_status is b_state.playback_status
    assert b_after.preview_quality is b_state.preview_quality
    if b_state.video_request is None:
        assert b_after.video_request is None
    else:
        # Same current demand; only the derived preview raster may differ.
        assert b_after.video_request is not None
        b_request = b_after.video_request
        assert b_request.timeline_time == b_state.video_request.timeline_time
        assert b_request.canvas == b_state.video_request.canvas
        assert b_request.layers == b_state.video_request.layers
    _dispose(window)


def test_timeline_move_undo_redo_keeps_linked_ruler_horizon(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    _disable_real_video_requests(monkeypatch)
    window = WorkspaceWindow()
    canonical_path = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "fixtures"
        / "media"
        / "linked_av_project.movix.json"
    )
    project_path = tmp_path / "linked_av_project.movix.json"
    shutil.copy2(canonical_path, project_path)
    # The test tests horizon expansion and contraction around the third Clip
    # (last_clip_id); strip the trailing 40s Clip added to the fixture so the
    # horizon bounds and scrollbar steps are driven by the moved Clip.
    doc = json.loads(project_path.read_text(encoding="utf-8"))
    doc["timeline"]["tracks"][0]["items"] = doc["timeline"]["tracks"][0]["items"][:3]
    # The bound fixture may append long secondary Media Tracks for other
    # scenarios; this test's ruler horizon is driven solely by the V1 clips.
    doc["timeline"]["tracks"] = doc["timeline"]["tracks"][:1]
    project_path.write_text(json.dumps(doc), encoding="utf-8")
    opened = window.open_project(project_path)
    assert opened is not None and opened.status.value == "committed"
    window.resize(1_024, 680)
    window.show()

    for _ in range(4):
        app.processEvents()
        QTest.qWait(0)

    runtime = window._current_runtime()
    assert runtime is not None
    action_keys = (
        "timeline_zoom_out",
        "timeline_zoom_in",
        "timeline_fit_sequence",
        "timeline_fit_selection",
    )
    actions = tuple(window._actions[key] for key in action_keys)

    def settle() -> None:
        for _ in range(4):
            app.processEvents()
            QTest.qWait(0)

    assert runtime.timeline._propose_horizontal_scale(
        Fraction(16),
        requires_focus=False,
    )
    settle()
    horizontal = runtime.timeline._horizontal_scrollbar
    horizontal.setValue(horizontal.maximum())
    settle()

    initial = _assert_timeline_render_is_stable(window, runtime, actions)
    assert initial.viewport.offset_x > 0

    last_clip_id = "854a3c7a-785c-4936-bfa5-e8122b676357"

    _begin_exact_drag(window, runtime, last_clip_id)
    window._apply_intent(runtime, MoveClipIntent(last_clip_id, Time.seconds(4)))
    settle()
    moved_later = _assert_timeline_render_is_stable(window, runtime, actions)
    assert moved_later.snapshot.content_width > initial.snapshot.content_width

    _begin_exact_drag(window, runtime, last_clip_id)
    # Move earlier to a legal, non-colliding gap (2s, after clip-1 which ends
    # at 18/25s after ad51cdc lengthened it from 10/25s; 17/25s collides).
    window._apply_intent(runtime, MoveClipIntent(last_clip_id, Time.seconds(2)))
    settle()
    moved_earlier = _assert_timeline_render_is_stable(window, runtime, actions)
    assert moved_earlier.snapshot.content_width < moved_later.snapshot.content_width

    undone = window.undo_current()
    assert undone.status is CommandResultStatus.EXECUTED
    settle()
    undo_envelope = _assert_timeline_render_is_stable(window, runtime, actions)
    assert undo_envelope.snapshot.content_width == moved_later.snapshot.content_width

    redone = window.redo_current()
    assert redone.status is CommandResultStatus.EXECUTED
    settle()
    redo_envelope = _assert_timeline_render_is_stable(window, runtime, actions)
    assert redo_envelope.snapshot.content_width == moved_earlier.snapshot.content_width
    _dispose(window)


def test_real_move_path_updates_qml_right_edge_and_natural_ticks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    _disable_real_video_requests(monkeypatch)
    canonical_path = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "fixtures"
        / "media"
        / "linked_av_project.movix.json"
    )
    project_path = tmp_path / "linked_av_project-real-move.movix.json"
    shutil.copy2(canonical_path, project_path)
    # Strip the trailing 40s Clip so the initial short sequence fits within the
    # 1024 viewport without a horizontal scrollbar.
    doc = json.loads(project_path.read_text(encoding="utf-8"))
    doc["timeline"]["tracks"][0]["items"] = doc["timeline"]["tracks"][0]["items"][:3]
    # The bound fixture may append long secondary Media Tracks for other
    # scenarios; the initial viewport must fit the V1 clips alone.
    doc["timeline"]["tracks"] = doc["timeline"]["tracks"][:1]
    project_path.write_text(json.dumps(doc), encoding="utf-8")
    window = WorkspaceWindow()
    opened = window.open_project(project_path)
    assert opened is not None and opened.status.value == "committed"
    window.resize(1_024, 680)
    window.show()
    runtime = window._current_runtime()
    assert runtime is not None
    actions = tuple(
        window._actions[key]
        for key in (
            "timeline_zoom_out",
            "timeline_zoom_in",
            "timeline_fit_sequence",
            "timeline_fit_selection",
        )
    )

    def settle() -> None:
        for _ in range(6):
            app.processEvents()
            QTest.qWait(0)

    # Let the initial default viewport policy settle before proposing the test
    # scale; otherwise the delayed first fit would overwrite it.
    settle()
    assert runtime.timeline._propose_horizontal_scale(
        Fraction(2),
        requires_focus=False,
    )
    settle()
    states = []

    def capture(label: str):
        settle()
        _assert_timeline_render_is_stable(window, runtime, actions)
        state = _capture_timeline_qml_right_edge(runtime, label)
        states.append(state)
        return runtime.render_owner.envelope

    initial = capture("initial")
    assert initial is not None
    assert states[-1]["visible_bar_set"] == (False, False)

    last_clip_id = "854a3c7a-785c-4936-bfa5-e8122b676357"
    _begin_exact_drag(window, runtime, last_clip_id)
    window._apply_intent(runtime, MoveClipIntent(last_clip_id, Time.seconds(6)))
    moved_later = capture("move-later")
    assert moved_later is not None
    assert states[-1]["visible_bar_set"] == (True, False)

    _begin_exact_drag(window, runtime, last_clip_id)
    window._apply_intent(runtime, MoveClipIntent(last_clip_id, Time(17, 25)))
    moved_earlier = capture("move-earlier")

    undone = window.undo_current()
    assert undone.status is CommandResultStatus.EXECUTED
    undo_envelope = capture("undo")

    redone = window.redo_current()
    assert redone.status is CommandResultStatus.EXECUTED
    redo_envelope = capture("redo")

    assert undo_envelope is not None and redo_envelope is not None
    assert moved_earlier is not None
    assert [state["label"] for state in states] == [
        "initial",
        "move-later",
        "move-earlier",
        "undo",
        "redo",
    ]
    assert all(
        state["viewport_schedule_pending"] is False for state in states
    )
    assert all(
        state["accepted_logical_viewport_size"][0] == states[0][
            "accepted_logical_viewport_size"
        ][0]
        for state in states
    )
    assert states[1]["accepted_logical_viewport_size"][1] < states[0][
        "accepted_logical_viewport_size"
    ][1]
    assert all(
        states[index]["render_generation"] < states[index + 1][
            "render_generation"
        ]
        for index in range(len(states) - 1)
    )
    assert all(
        states[index]["viewport_revision"] <= states[index + 1][
            "viewport_revision"
        ]
        for index in range(len(states) - 1)
    )
    _dispose(window)


def test_visual_drag_switch_to_b_cancels_old_release_and_refreshes_neither_view(
    tmp_path: Path,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "drag-a.movix"))
    window.open_project(_compiled_path(tmp_path / "drag-b.movix"))
    first, second = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[first.tab_id]
    runtime_b = window._tabs_by_id[second.tab_id]
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    adapter = runtime_a.timeline
    _focus_timeline(window, runtime_a)
    point = _timeline_card_point(runtime_a, "clip-v1-001")
    assert adapter.handle_mouse_press(point)
    assert adapter.has_active_drag
    assert runtime_a.drag_binding is not None

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()

    assert not adapter.has_active_drag
    assert runtime_a.drag_binding is None
    assert adapter.handle_mouse_release(point) is None
    assert _history_cursor(window, runtime_a) == 0
    assert _history_cursor(window, runtime_b) == 0
    assert window.workspace.observe().current_tab_id == second.tab_id
    _dispose(window)


@pytest.mark.parametrize(
    "observed",
    (
        (FocusScope.TIMELINE, True, False),
        (FocusScope.TEXT_INPUT, False, True),
    ),
    ids=("modal", "ime"),
)
def test_visual_drag_modal_or_ime_observation_cancels_before_release(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    observed,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / f"drag-{observed[1]}-{observed[2]}.movix"))
    runtime = window._current_runtime()
    adapter = runtime.timeline
    _focus_timeline(window, runtime)
    point = _timeline_card_point(runtime, "clip-v1-001")
    assert adapter.handle_mouse_press(point)
    assert runtime.drag_binding is not None
    monkeypatch.setattr(window._interaction_observer, "observe", lambda: observed)

    window._publish_qt_interaction()

    assert not adapter.has_active_drag
    assert runtime.drag_binding is None
    assert adapter.handle_mouse_release(point) is None
    assert _history_cursor(window, runtime) == 0
    _dispose(window)


def test_visual_drag_selection_change_cancels_without_edit_owner_call(
    tmp_path: Path,
) -> None:
    _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "drag-selection.movix"))
    runtime = window._current_runtime()
    adapter = runtime.timeline
    _focus_timeline(window, runtime)
    point = _timeline_card_point(runtime, "clip-v1-001")
    assert adapter.handle_mouse_press(point)
    assert runtime.drag_binding is not None

    assert adapter._publish_selection(())

    assert not adapter.has_active_drag
    assert runtime.drag_binding is None
    assert adapter.handle_mouse_release(point) is None
    assert _history_cursor(window, runtime) == 0
    _dispose(window)


def test_visual_drag_project_revision_publication_cancels_before_old_release(
    tmp_path: Path,
) -> None:
    _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "drag-project-stale.movix"))
    runtime = window._current_runtime()
    adapter = runtime.timeline
    _focus_timeline(window, runtime)
    point = _timeline_card_point(runtime, "clip-v1-001")
    assert adapter.handle_mouse_press(point)
    assert runtime.drag_binding is not None
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    observation = session.observe()
    competing = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                ReplaceProgramSettingsEdit(
                    ProgramSettings(
                        FrameRate(25, 1),
                        ProgramCanvas(1_280, 720, Fraction(1, 1)),
                    )
                ),
            ),
            name="Competing edit",
        )
    )
    assert competing.status is ProjectEditStatus.COMMITTED

    window._sync_from_workspace()

    assert not adapter.has_active_drag
    assert runtime.drag_binding is None
    assert adapter.handle_mouse_release(point) is None
    assert _history_cursor(window, runtime) == 1
    _dispose(window)


@pytest.mark.parametrize(
    ("selection", "expected"),
    (
        ("landscape", _new_settings()),
        ("portrait", _new_settings(width=1_080, height=1_920)),
        (
            "custom",
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(2_048, 858, Fraction(4, 3)),
            ),
        ),
        (
            "rate",
            ProgramSettings(
                FrameRate(48_000, 1_001),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
        ),
    ),
)
def test_new_uses_one_router_continuation_and_the_form_exact_rate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    selection: str,
    expected: ProgramSettings,
) -> None:
    _app()
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _ScriptedDialog(_NewProjectDialog):
        def exec(self):
            if selection == "portrait":
                self.portrait.click()
            elif selection == "custom":
                self.custom.click()
                self.fields.width.setText("2048")
                self.fields.height.setText("858")
                self.fields.par_numerator.setText("4")
                self.fields.par_denominator.setText("3")
            elif selection == "rate":
                row = self.frame_rate.count() - 1
                self.frame_rate.setCurrentIndex(row)
                self.frame_rate.activated.emit(row)
                self.fields.rate_numerator.setText("48000")
                self.fields.rate_denominator.setText("1001")
            assert self.create_button.isEnabled()
            return QDialog.DialogCode.Accepted

    window = WorkspaceWindow()
    window._new_project_dialog_factory = _ScriptedDialog
    calls = []
    continue_pending = window._command_router.continue_pending

    def record_continue(*, continuation, payload):
        calls.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    result = window.new_project((tmp_path / f"{selection}.movix").resolve())
    assert result is not None and result.status.value == "committed"
    assert len(calls) == 1
    assert calls[0][1].program_settings == expected
    assert calls[0][1].project_name == selection
    assert calls[0][1].sequence_name == "Program"
    assert calls[0][1].timeline_name == "Timeline"
    assert calls[0][1].expected_workspace_revision == (
        calls[0][0].origin.captured_workspace_revision
    )
    tab = window.workspace.observe().tabs[0]
    project = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe().project
    assert project.name == selection
    assert project.sequence.program_settings == expected
    assert tab.display_name == selection
    assert window.tab_widget.tabText(0) == selection
    _dispose(window)


def test_consecutive_new_project_dialogs_never_inherit_draft_state(
    tmp_path: Path,
) -> None:
    _app()
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    steps = iter(("landscape", "portrait", "invalid"))

    class _ConsecutiveDialog(_NewProjectDialog):
        def exec(self):
            step = next(steps)
            if step == "portrait":
                self.portrait.click()
            elif step == "invalid":
                self.custom.click()
                self.fields.width.setText("not-an-integer")
            assert self.name.text()
            if step == "invalid":
                assert not self.create_button.isEnabled()
                return QDialog.DialogCode.Rejected
            assert self.create_button.isEnabled()
            return QDialog.DialogCode.Accepted

    window = WorkspaceWindow()
    window._new_project_dialog_factory = _ConsecutiveDialog
    targets = tuple(
        (tmp_path / name).resolve()
        for name in ("first.movix", "second.movix", "third.movix")
    )

    first = window.new_project(targets[0])
    assert first is not None and first.status.value == "committed"
    assert window.new_project(targets[1]) is not None
    assert window.new_project(targets[2]) is None

    assert targets[0].is_file()
    assert targets[1].is_file()
    assert not targets[2].exists()
    assert len(window.workspace.observe().tabs) == 2
    _dispose(window)


def test_new_rejects_an_invalid_form_without_product_side_effects(
    tmp_path: Path,
) -> None:
    _app()
    from PySide6.QtWidgets import QDialog
    from movix.app import CommandResultStatus
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _UnvalidatedDialog(_NewProjectDialog):
        def exec(self):
            self.custom.click()
            self.fields.width.setText("not-an-integer")
            assert not self.create_button.isEnabled()
            return QDialog.DialogCode.Accepted

    window = WorkspaceWindow()
    window._new_project_dialog_factory = _UnvalidatedDialog
    target = (tmp_path / "invalid.movix").resolve()

    with pytest.raises(ValueError, match="whole number greater than zero"):
        window.new_project(target)

    assert not target.exists()
    assert window.workspace.observe().tabs == ()
    assert window._last_lifecycle_result.status is CommandResultStatus.DIALOG_CANCELLED
    _dispose(window)


def test_new_rejects_untrimmed_target_stem_before_publication(
    tmp_path: Path,
) -> None:
    _app()
    from movix.app import CommandResultStatus

    window = WorkspaceWindow()
    target = (tmp_path / " untrimmed.movix").resolve()

    with pytest.raises(ValueError, match="cannot start or end with a space"):
        window.new_project(target)

    assert not target.exists()
    assert window.workspace.observe().tabs == ()
    assert window._last_lifecycle_result.status is CommandResultStatus.DIALOG_CANCELLED
    _dispose(window)


def test_new_overwrite_rejection_consumes_dialog_without_file_or_tab(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _app()
    window = WorkspaceWindow()
    target = (tmp_path / "existing.movix").resolve()
    original = b"existing project bytes"
    target.write_bytes(original)
    observed = []
    monkeypatch.setattr(
        window,
        "_confirm_exact_overwrite",
        lambda path: observed.append(path) or False,
    )
    result = window.new_project(target)
    assert result is None
    assert observed == [target]
    assert target.read_bytes() == original
    assert window.workspace.observe().tabs == ()
    assert window._last_lifecycle_result.status is CommandResultStatus.DIALOG_CANCELLED
    _dispose(window)


def test_new_form_cancel_publishes_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _app()
    from PySide6.QtWidgets import QDialog
    from movix.app import CommandResultStatus
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    class _CancelledForm(_NewProjectDialog):
        def exec(self):
            return QDialog.DialogCode.Rejected

    window = WorkspaceWindow()
    window._new_project_dialog_factory = _CancelledForm
    target = (tmp_path / "form-cancel.movix").resolve()
    assert window.new_project(target) is None
    assert not target.exists()
    assert window.workspace.observe().tabs == ()
    assert window._last_lifecycle_result.status is CommandResultStatus.DIALOG_CANCELLED
    _dispose(window)


def test_new_exact_overwrite_acceptance_reaches_one_positive_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _app()
    window = WorkspaceWindow()
    target = (tmp_path / "replace.movix").resolve()
    target.write_bytes(b"old bytes")
    confirmed = []
    monkeypatch.setattr(
        window,
        "_confirm_exact_overwrite",
        lambda path: confirmed.append(path) or True,
    )
    payloads = []
    resume = window._command_router.continue_pending

    def capture(*, continuation, payload):
        payloads.append(payload)
        return resume(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "continue_pending", capture)
    result = window.new_project(target)
    assert result is not None and result.status.value == "committed"
    assert confirmed == [target]
    assert len(payloads) == 1
    assert payloads[0].replace_existing is True
    assert payloads[0].program_settings == _new_settings()
    assert target.read_bytes() != b"old bytes"
    assert len(window.workspace.observe().tabs) == 1
    _dispose(window)


def test_program_settings_panel_raw_validation_apply_noop_and_projection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "panel.movix")
    runtime = window._current_runtime()
    panel = runtime.program_settings_panel
    calls = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        calls.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    panel.fields.width.setText("12.5")
    assert (
        window._apply_program_settings(
            window._current_runtime(), panel
        )
        is None
    )
    assert calls == []
    assert "whole number greater than zero" in panel.feedback.text()

    panel.fields.width.setText("1280")
    result = window._apply_program_settings(runtime, panel)
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert calls[-1].command_id is CommandId.EDIT_APPLY_PROGRAM_SETTINGS
    assert calls[-1].payload == _new_settings(width=1_280)
    assert panel.fields.width.text() == "1280"
    cursor = _history_cursor(window, runtime)

    no_op = window._apply_program_settings(runtime, panel)
    assert no_op.project_edit_result.status is ProjectEditStatus.NO_OP
    assert _history_cursor(window, runtime) == cursor
    assert "unchanged" in panel.feedback.text().lower()
    app.processEvents()
    _dispose(window)


def test_program_settings_text_focus_is_local_but_ime_and_modal_block_apply(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "program-focus.movix")
    panel = window._current_runtime().program_settings_panel
    window.show()
    panel.fields.width.setFocus(Qt.FocusReason.OtherFocusReason)
    app.processEvents()
    window._publish_qt_interaction()
    assert (
        window._command_router.snapshot()
        .state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS)
        .enabled
    )

    monkeypatch.setattr(
        window._interaction_observer,
        "observe",
        lambda: (FocusScope.TEXT_INPUT, False, True),
    )
    window._publish_qt_interaction()
    assert (
        window._command_router.snapshot()
        .state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS)
        .reason_code.value
        == "ime_composing"
    )
    monkeypatch.setattr(
        window._interaction_observer,
        "observe",
        lambda: (FocusScope.TEXT_INPUT, True, False),
    )
    window._publish_qt_interaction()
    assert (
        window._command_router.snapshot()
        .state_for(CommandId.EDIT_APPLY_PROGRAM_SETTINGS)
        .reason_code.value
        == "modal_active"
    )
    # The panel explains the gate in user copy, never with the typed token.
    assert (
        window._apply_program_settings(window._current_runtime(), panel)
        is None
    )
    assert panel.feedback.text() == "Close the active dialog first."
    assert "modal_active" not in panel.feedback.text()
    assert panel.apply_button.toolTip() == "Close the active dialog first."
    _dispose(window)


def test_program_settings_panel_ab_drafts_revision_and_close_are_isolated(
    tmp_path: Path,
) -> None:
    app = _app()
    window = WorkspaceWindow()
    _new_project(window, tmp_path / "a.movix")
    a = window._current_runtime()
    a.program_settings_panel.fields.width.setText("1111")
    _new_project(window, tmp_path / "b.movix")
    b = window._current_runtime()
    b.program_settings_panel.fields.width.setText("2222")
    assert a.program_settings_panel.fields.width.text() == "1111"
    assert b.program_settings_panel.fields.width.text() == "2222"

    window.tab_widget.setCurrentWidget(a.page)
    app.processEvents()
    assert a.program_settings_panel.fields.width.text() == "1111"
    session = window.workspace.get_project_session(
        tab_id=a.tab_id,
        session_id=a.session_id,
    )
    observed = session.observe()
    changed = session.editing.execute(
        ProjectEditRequest(
            expected=observed.editing.version,
            operations=(ReplaceProgramSettingsEdit(_new_settings(width=1_333)),),
            name="Competing Program Settings",
        )
    )
    assert changed.status is ProjectEditStatus.COMMITTED
    window._sync_from_workspace()
    assert a.program_settings_panel.fields.width.text() == "1333"

    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    snapshot = window._command_router.snapshot()
    late_result = window._command_router.dispatch(
        WorkspaceCommandInvocation(
            "late-program-settings-result",
            CommandId.EDIT_APPLY_PROGRAM_SETTINGS,
            snapshot.workspace_revision,
            target=snapshot.current_target,
            payload=_new_settings(width=1_333),
        )
    )
    assert late_result.project_edit_result.status is ProjectEditStatus.NO_OP
    assert window.close_current()
    app.processEvents()
    assert a.tab_id not in window._tabs_by_id
    assert window._current_runtime() is b
    assert b.program_settings_panel.fields.width.text() == "2222"
    window._accept_program_settings_result(
        a,
        a.program_settings_panel,
        late_result,
    )
    _dispose(window)


def test_program_settings_rejected_keeps_exact_raw_draft(tmp_path: Path) -> None:
    _app()
    window = WorkspaceWindow()
    window.open_project(_compiled_path(tmp_path / "program-rejected.movix"))
    runtime = window._current_runtime()
    panel = runtime.program_settings_panel
    panel.fields.rate_numerator.setText("30000")
    panel.fields.rate_denominator.setText("1001")
    result = window._apply_program_settings(runtime, panel)
    assert result.status is CommandResultStatus.EXECUTED
    assert result.project_edit_result.status is ProjectEditStatus.REJECTED
    assert panel.fields.rate_numerator.text() == "30000"
    assert panel.fields.rate_denominator.text() == "1001"
    assert panel.feedback.text()
    _dispose(window)


def test_program_settings_apply_undo_redo_save_close_reopen_round_trip(
    tmp_path: Path,
) -> None:
    app = _app()
    path = (tmp_path / "program-round-trip.movix").resolve()
    window = WorkspaceWindow()
    _new_project(window, path)
    runtime = window._current_runtime()
    panel = runtime.program_settings_panel
    panel.fields.width.setText("2048")
    panel.fields.height.setText("858")
    panel.fields.par_numerator.setText("4")
    panel.fields.par_denominator.setText("3")
    panel.fields.rate_numerator.setText("24")
    panel.fields.rate_denominator.setText("1")
    expected = ProgramSettings(
        FrameRate(24, 1),
        ProgramCanvas(2_048, 858, Fraction(4, 3)),
    )
    applied = window._apply_program_settings(runtime, panel)
    assert applied.project_edit_result.status is ProjectEditStatus.COMMITTED
    undone = window.undo_current()
    assert undone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert panel.parse() == _new_settings()
    redone = window.redo_current()
    assert redone.project_edit_result.status is ProjectEditStatus.COMMITTED
    assert panel.parse() == expected
    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    assert window.close_current()
    assert window.workspace.observe().tabs == ()
    _dispose(window)

    reopened = WorkspaceWindow()
    opened = reopened.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    tab = reopened.workspace.observe().tabs[0]
    observation = reopened.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe()
    assert observation.project.sequence.program_settings == expected
    assert observation.state.project_revision == 0
    assert not observation.state.is_dirty
    assert observation.editing.history.cursor == 0
    assert observation.editing.history.entry_count == 0
    app.processEvents()
    _dispose(reopened)


def test_track_header_rename_reorder_undo_redo_save_reopen_round_trip(
    tmp_path: Path,
) -> None:
    app = _app()
    path = _video_only_compiled_path(
        (tmp_path / "track-header-round-trip.movix").resolve()
    )
    window = WorkspaceWindow()
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    window.resize(1_024, 680)
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )

    class _RenameDialog:
        outcomes = [
            (QDialog.DialogCode.Rejected, "ignored"),
            (QDialog.DialogCode.Accepted, "   "),
            (QDialog.DialogCode.Accepted, "V1"),
            (
                QDialog.DialogCode.Accepted,
                "主画面轨道 - Primary picture editorial review lane",
            ),
        ]

        def __init__(self, _parent: object) -> None:
            self._result, self._value = self.outcomes.pop(0)

        def setInputMode(self, _mode: object) -> None:
            pass

        def setTextEchoMode(self, _mode: object) -> None:
            pass

        def setWindowTitle(self, _title: str) -> None:
            pass

        def setLabelText(self, _label: str) -> None:
            pass

        def setTextValue(self, _value: str) -> None:
            pass

        def exec(self) -> QDialog.DialogCode:
            return self._result

        def textValue(self) -> str:
            return self._value

        def deleteLater(self) -> None:
            pass

    window._track_rename_dialog_factory = _RenameDialog
    initial = session.observe()
    initial_envelope = runtime.render_owner.envelope
    assert initial_envelope is not None
    initial_projection = runtime.render_owner.projection
    assert initial_projection is not None
    # The lane at display index 0 follows the canonical layer order, so the
    # gesture addresses the Track that already owns the name "V1" by identity.
    first_key = next(
        track.visual_key
        for track in initial_envelope.snapshot.tracks
        if initial_projection._resolve_track_target(
            track.visual_key
        ).track_id
        == "track-v1"
    )

    for _ in range(3):
        runtime.timeline._on_track_header_action_requested(
            first_key,
            "rename",
        )
        app.processEvents()
        unchanged = session.observe()
        assert unchanged.state == initial.state
        assert unchanged.editing == initial.editing
        assert unchanged.semantic_snapshot == initial.semantic_snapshot

    runtime.timeline._on_track_header_action_requested(first_key, "rename")
    for _ in range(6):
        app.processEvents()
        QTest.qWait(10)
    renamed = session.observe()
    expected_name = "主画面轨道 - Primary picture editorial review lane"
    assert renamed.project.timeline.get_track("track-v1").name == expected_name
    assert renamed.state.project_revision == initial.state.project_revision + 1
    assert renamed.editing.history.entry_count == 1
    assert renamed.editing.history.cursor == 1
    assert renamed.state.is_dirty

    renamed_envelope = runtime.render_owner.envelope
    assert renamed_envelope is not None
    assert runtime.timeline._accepted_envelope is renamed_envelope
    assert renamed_envelope is not initial_envelope
    assert first_key not in {
        track.visual_key for track in renamed_envelope.snapshot.tracks
    }
    projection = runtime.render_owner.projection
    assert projection is not None
    renamed_track = next(
        track
        for track in renamed_envelope.snapshot.tracks
        if projection._resolve_track_target(track.visual_key).track_id
        == "track-v1"
    )
    root = runtime.timeline._quick_view.rootObject()
    assert root is not None
    headers = root.findChild(QObject, "timelineTrackHeaders")
    assert headers is not None
    renamed_index = renamed_envelope.snapshot.tracks.index(renamed_track)
    header = QMetaObject.invokeMethod(
        headers,
        "itemAt",
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG(QQuickItem),
        Q_ARG(int, renamed_index),
    )
    assert header is not None
    label = header.findChild(
        QObject,
        f"timelineTrackHeaderLabel-{renamed_track.visual_key}",
    )
    button = header.findChild(
        QObject,
        f"timelineTrackActions-{renamed_track.visual_key}",
    )
    assert label is not None and button is not None
    assert label.property("text") == expected_name
    assert label.x() + label.width() <= button.x()

    runtime.timeline._on_track_header_action_requested(
        renamed_track.visual_key,
        "move_up",
    )
    app.processEvents()
    reordered = session.observe()
    assert tuple(
        track.id
        for track in reordered.project.timeline.tracks
        if track.kind.value == "media"
    ) == ("track-v2", "track-v1")
    assert reordered.state.project_revision == (
        renamed.state.project_revision + 1
    )
    assert reordered.editing.history.entry_count == 2
    assert reordered.editing.history.cursor == 2

    reordered_envelope = runtime.render_owner.envelope
    assert reordered_envelope is not None
    # The reordered Track now owns the highest video layer, so it is the first
    # lane and the disabled boundary is its own top direction.
    first_video = reordered_envelope.snapshot.tracks[0]
    assert first_video.can_move_up is False
    before_boundary = session.observe()
    runtime.timeline._on_track_header_action_requested(
        first_video.visual_key,
        "move_up",
    )
    assert session.observe().state == before_boundary.state
    assert session.observe().editing == before_boundary.editing

    assert window.undo_current().project_edit_result.status is (
        ProjectEditStatus.COMMITTED
    )
    after_reorder_undo = session.observe()
    assert tuple(
        track.id
        for track in after_reorder_undo.project.timeline.tracks
        if track.kind.value == "media"
    ) == ("track-v1", "track-v2")
    assert window.undo_current().project_edit_result.status is (
        ProjectEditStatus.COMMITTED
    )
    after_rename_undo = session.observe()
    assert after_rename_undo.project.timeline.get_track("track-v1").name == "V1"
    assert not after_rename_undo.state.is_dirty
    assert window.redo_current().project_edit_result.status is (
        ProjectEditStatus.COMMITTED
    )
    assert window.redo_current().project_edit_result.status is (
        ProjectEditStatus.COMMITTED
    )
    restored = session.observe()
    assert restored.project.timeline.get_track("track-v1").name == expected_name
    assert tuple(
        track.id
        for track in restored.project.timeline.tracks
        if track.kind.value == "media"
    ) == ("track-v2", "track-v1")

    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    assert not session.observe().state.is_dirty
    assert window.close_current()
    _dispose(window)

    reopened = WorkspaceWindow()
    reopened_result = reopened.open_project(path)
    assert reopened_result is not None
    assert reopened_result.status.value == "committed"
    reopened_tab = reopened.workspace.observe().tabs[0]
    reopened_observation = reopened.workspace.get_project_session(
        tab_id=reopened_tab.tab_id,
        session_id=reopened_tab.session_id,
    ).observe()
    assert reopened_observation.project.timeline.get_track(
        "track-v1"
    ).name == expected_name
    assert tuple(
        track.id
        for track in reopened_observation.project.timeline.tracks
        if track.kind.value == "media"
    ) == ("track-v2", "track-v1")
    assert reopened_observation.state.project_revision == 0
    assert not reopened_observation.state.is_dirty
    assert reopened_observation.editing.history.entry_count == 0
    _dispose(reopened)
