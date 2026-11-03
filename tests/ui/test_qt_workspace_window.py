from __future__ import annotations

from movix.core import (
    ProgramSettings,
    StreamKind,
    Time,
    create_project_semantic_snapshot,
)
from tests.core.support import local_media_target, project_document_context
from tests.preflight.expected_media_support import expected_media_baseline
from tests.ui.support.semantic import _qml_property

import copy
import importlib.util
import inspect
import json
import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from movix.app import FocusScope

PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)


if TYPE_CHECKING:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QSplitter, QWidget

    from movix.app import WorkspaceCommandInvocation, WorkspaceCommandResult
    from movix.ui.qt._workspace_layout import _WorkspaceLayout
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferences,
    )


def _app():
    from PySide6.QtWidgets import QApplication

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


def _timeline_card_point(runtime, clip_id: str, *, edge: str | None = None):
    from PySide6.QtCore import QPointF

    adapter = runtime.timeline
    envelope = runtime.render_owner.envelope
    projection = runtime.render_owner.projection
    assert envelope is not None and projection is not None
    visual_key = projection._resolve_visual_key(clip_id)
    card = next(
        card for card in envelope.snapshot.cards if card.visual_key == visual_key
    )
    left, top, width, height = adapter._card_window_geometry(card, envelope)
    if edge == "start":
        x = left + 1
    elif edge == "end":
        x = left + width - 1
    else:
        x = left + width / 2
    return QPointF(float(x), float(top + height / 2))


def _drag_splitter_handle(splitter: QSplitter, delta: int) -> None:
    _drag_splitter_handle_at(splitter, 1, delta)


def _drag_splitter_handle_at(
    splitter: QSplitter,
    index: int,
    delta: int,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    handle = splitter.handle(index)
    if splitter.orientation() == Qt.Orientation.Horizontal:
        start = QPoint(1, handle.height() // 2)
        target = handle.mapToGlobal(start) + QPoint(delta, 0)
    else:
        start = QPoint(handle.width() // 2, 1)
        target = handle.mapToGlobal(start) + QPoint(0, delta)
    QTest.mousePress(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start,
    )
    _app().processEvents()
    QTest.mouseMove(splitter, splitter.mapFromGlobal(target), 20)
    _app().processEvents()
    QTest.mouseRelease(
        splitter,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        splitter.mapFromGlobal(target),
    )
    _app().processEvents()


def _drag_dock_to_width(layout: _WorkspaceLayout, width: int) -> None:
    if not layout.is_ai_collapsed:
        layout._collapse_ai(automatic=False, temporary=True)
    splitter = layout.upper_splitter
    current_width = layout._layout_sizes()[layout._DOCK_INDEX]
    delta = current_width - width
    if width <= 0:
        delta = current_width + 20
    _drag_splitter_handle_at(splitter, 1, delta)


def _drag_media_to_width(layout: _WorkspaceLayout, width: int) -> None:
    splitter = layout.workspace_splitter
    current_width = layout._layout_sizes()[layout._MEDIA_INDEX]
    _drag_splitter_handle_at(splitter, 1, width - current_width)


def _drag_ai_to_width(layout: _WorkspaceLayout, width: int) -> None:
    splitter = layout.upper_splitter
    current_width = layout._layout_sizes()[layout._AI_INDEX]
    delta = current_width - width
    _drag_splitter_handle_at(splitter, 2, delta)


def _run_splitter_drag(
    splitter: QSplitter,
    index: int,
    move_deltas: tuple[int, ...],
    release_delta: int,
    *,
    layout: _WorkspaceLayout | None = None,
) -> tuple[list[tuple[int, ...]], tuple[int, ...]]:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    def current() -> tuple[int, ...]:
        if layout is not None and splitter is not layout.root_splitter:
            return tuple(layout._layout_sizes())
        return tuple(splitter.sizes())

    handle = splitter.handle(index)
    global_start: QPoint
    if splitter.orientation() == Qt.Orientation.Horizontal:
        start = QPoint(1, handle.height() // 2)
        global_start = handle.mapToGlobal(start)

        def point_for_delta(delta: int) -> QPoint:
            target = global_start + QPoint(delta, 0)
            return splitter.mapFromGlobal(target)

    else:
        start = QPoint(handle.width() // 2, 1)
        global_start = handle.mapToGlobal(start)

        def point_for_delta(delta: int) -> QPoint:
            target = global_start + QPoint(0, delta)
            return splitter.mapFromGlobal(target)

    QTest.mousePress(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start,
    )
    _app().processEvents()
    live_sizes: list[tuple[int, ...]] = []
    for delta in move_deltas:
        QTest.mouseMove(splitter, point_for_delta(delta), 20)
        _app().processEvents()
        live_sizes.append(current())
    release = point_for_delta(release_delta)
    QTest.mouseRelease(
        splitter,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        release,
    )
    _app().processEvents()
    return live_sizes, current()


def _upper_ai_geometry_snapshot(
    layout: _WorkspaceLayout,
) -> tuple[tuple[int, ...], int, int, int, int, int]:
    from PySide6.QtCore import QPoint

    upper = layout.upper_splitter
    settings_origin = layout.secondary_dock.mapTo(upper, QPoint(0, 0))
    ai_handle_origin = upper.handle(2).mapTo(upper, QPoint(0, 0))
    settings_left = settings_origin.x()
    settings_width = layout.secondary_dock.width()
    return (
        tuple(layout._layout_sizes()),
        layout.program_panel.width(),
        settings_left,
        settings_width,
        settings_left + settings_width,
        ai_handle_origin.x(),
    )


def _run_ai_drag_with_geometry(
    layout: _WorkspaceLayout,
    move_deltas: tuple[int, ...],
    release_delta: int,
) -> tuple[
    list[tuple[tuple[int, ...], int, int, int, int, int]],
    tuple[tuple[int, ...], int, int, int, int, int],
]:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    splitter = layout.upper_splitter
    handle = splitter.handle(2)
    start = QPoint(1, handle.height() // 2)
    global_start = handle.mapToGlobal(start)

    def point_for_delta(delta: int) -> QPoint:
        target = global_start + QPoint(delta, 0)
        return splitter.mapFromGlobal(target)

    QTest.mousePress(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start,
    )
    _app().processEvents()
    live_geometry = []
    for delta in move_deltas:
        QTest.mouseMove(splitter, point_for_delta(delta), 20)
        _app().processEvents()
        live_geometry.append(_upper_ai_geometry_snapshot(layout))
    QTest.mouseRelease(
        splitter,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        point_for_delta(release_delta),
    )
    _app().processEvents()
    return live_geometry, _upper_ai_geometry_snapshot(layout)


@pytest.mark.parametrize("width", [1280, 1920])
def test_audio_mix_entry_reveals_collapsed_controls_without_project_changes(
    tmp_path: Path,
    width: int,
) -> None:
    from PySide6.QtWidgets import QComboBox, QToolButton

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    app = _app()
    window = WorkspaceWindow()
    try:
        window.resize(width, 1080)
        _new_named_project(window, tmp_path / "audio-entry.movix", "Audio")
        window.show()
        app.processEvents()
        runtime = window._current_runtime()
        layout = runtime.workspace_layout
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        before_snapshot = create_project_semantic_snapshot(before.project)
        _drag_dock_to_width(layout, 0)
        assert layout.is_dock_collapsed
        driver = WorkspaceDriver(window, application=app)
        driver.open_audio_mix()
        assert not layout.is_dock_collapsed
        assert layout.active_rail_section() == "audio"
        editor = runtime.page.findChild(QComboBox, "audioMixTrack")
        viewport = runtime.program_settings_panel.inspector.stack.currentWidget().viewport()
        assert viewport.rect().contains(
            editor.mapTo(viewport, editor.rect().center()),
        )
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == before_snapshot
        assert replace(after, project=before.project) == before

        export = window.findChild(QToolButton, "movix-window-export-button")
        driver._click_widget(export, description="Export navigation")
        assert layout.panel_stack.currentWidget() is runtime.export_panel
        driver.open_audio_mix()
        assert layout.panel_stack.currentWidget() is (
            runtime.program_settings_panel
        )
        assert not layout.is_dock_collapsed
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == before_snapshot
        assert replace(after, project=before.project) == before
    finally:
        _dispose_window(window, app)


def _workspace_splitter_case(
    layout: _WorkspaceLayout,
    splitter_kind: str,
) -> tuple[QSplitter, int, int]:
    if splitter_kind == "root":
        return layout.root_splitter, 1, 40
    if splitter_kind == "media":
        return layout.workspace_splitter, 1, 40
    if splitter_kind == "dock":
        if not layout.is_ai_collapsed:
            layout._collapse_ai(automatic=False, temporary=True)
        if layout.is_dock_collapsed:
            layout.expand_dock()
        return layout.upper_splitter, 1, 40
    if splitter_kind == "ai":
        if layout.is_ai_collapsed:
            layout._expand_ai(temporary=True)
        return layout.upper_splitter, 2, 20
    raise AssertionError(f"unknown splitter kind: {splitter_kind}")


def _splitter_handle_points(
    splitter: QSplitter,
    index: int,
    delta: int,
) -> tuple[QWidget, QPoint, QPoint]:
    from PySide6.QtCore import QPoint, Qt

    handle = splitter.handle(index)
    start = handle.rect().center()
    if splitter.orientation() == Qt.Orientation.Horizontal:
        moved = QPoint(start.x() + delta, start.y())
    else:
        moved = QPoint(start.x(), start.y() + delta)
    return handle, start, moved


@pytest.fixture(autouse=True)
def _workspace_layout_preferences_scope(
    tmp_path: Path,
) -> Iterator[_WorkspaceLayoutPreferences]:
    """Bind workspace tests to a temporary user-scope INI file."""

    from PySide6.QtCore import QSettings
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferences,
        _bind_workspace_layout_preferences,
        _unbind_workspace_layout_preferences,
    )

    application = _app()
    application.setOrganizationName("Movix")
    application.setApplicationName("Movix")
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path),
    )
    settings = QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "Movix",
        "Movix",
    )
    preferences = _WorkspaceLayoutPreferences(_settings=settings)
    _bind_workspace_layout_preferences(application, preferences)
    try:
        yield preferences
    finally:
        _unbind_workspace_layout_preferences(application, preferences)


def _ten_second_expected_media_baseline():
    baseline = expected_media_baseline()
    physical = replace(
        baseline.physical_streams[0],
        duration=Time.seconds(10),
    )
    return replace(baseline, physical_streams=(physical,))


@pytest.fixture(autouse=True)
def _confirm_default_program_settings(monkeypatch: pytest.MonkeyPatch):
    """Existing window tests explicitly confirm Landscape without blocking."""
    _app()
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
    import movix.media.observation_owner as observation_owner
    from movix.media import AssetObservedMedia, ObservedVideoStreamColor
    from tests.media.support import color_facts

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

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        observe_accepted_media,
    )


def _wait_until(predicate, *, timeout_ms: int = 5_000) -> None:
    app = _app()
    deadline = time.monotonic() + timeout_ms / 1_000
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Qt state")
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


def _spin_qt_events(duration_ms: int) -> None:
    app = _app()
    deadline = time.monotonic() + duration_ms / 1_000
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)


def _settle_layout(window, *, timeout_ms: int = 5_000) -> None:
    """Pump Qt events until the visible splitter geometry stops changing.

    ``show()`` can request the first real geometry asynchronously, so a single
    ``processEvents`` may read a transient splitter layout on a loaded machine.
    Wait for two consecutive identical root/upper size vectors instead of a
    fixed sleep.
    """

    app = _app()
    deadline = time.monotonic() + timeout_ms / 1_000
    previous: tuple[object, ...] | None = None
    while True:
        app.processEvents()
        runtime = window._current_runtime()
        layout = None if runtime is None else runtime.workspace_layout
        current: tuple[object, ...] | None = None
        if layout is not None:
            current = (
                bool(window.isVisible()),
                window.width(),
                window.height(),
                tuple(layout.root_splitter.sizes()),
                tuple(layout._layout_sizes()),
            )
        if (
            current is not None
            and current[0]
            and current == previous
            and sum(current[3]) > 0
            and sum(current[4]) > 0
        ):
            return
        previous = current
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for settled workspace layout")
        time.sleep(0.005)

def _dispose_window(window, app) -> None:
    if window._exit_driver.active:
        _wait_until(lambda: not window._exit_driver.active)
    if window._lifecycle_driver.active:
        _wait_until(lambda: not window._lifecycle_driver.active)
    window._lifecycle_driver.shutdown_if_idle()
    window.hide()
    window.deleteLater()
    app.processEvents()


def _dirty_tab(window, tab_id: str, *, width: int) -> None:
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.editing import ProjectEditRequest, ProjectEditStatus
    from movix.editing.project_edits import ReplaceProgramSettingsEdit

    runtime = window._tabs_by_id[tab_id]
    tab = next(item for item in window.workspace.observe().tabs if item.tab_id == tab_id)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                ReplaceProgramSettingsEdit(
                    ProgramSettings(
                        FrameRate(25, 1),
                        ProgramCanvas(width, 720, Fraction(1, 1)),
                    )
                ),
            ),
            name="Test program settings",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    window._sync_from_workspace()


def _new_named_project(window, path: Path, display_name: str) -> None:
    from movix.app import NewWorkspaceProjectRequest
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings

    state = window.workspace.observe()
    result = window.workspace.new_project(
        NewWorkspaceProjectRequest(
            display_name,
            "Program",
            "Timeline",
            path.resolve(),
            False,
            ProgramSettings(
                FrameRate(25, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            state.workspace_revision,
        )
    )
    assert result.status.value == "committed"
    window._accept_lifecycle(result)


def _media_ready_video_compiled_path(
    path: Path,
    *,
    project_id: str,
    sequence_id: str,
    program_settings: ProgramSettings,
) -> Path:
    from movix.compiler import compile_simple_plan
    from movix.core import Asset, ContainerStreamBinding, VideoStream
    from tests.compiler.test_simple_plan import make_plan

    plan = make_plan()
    plan["project"]["id"] = project_id
    plan["timeline"]["items"] = [
        item for item in plan["timeline"]["items"] if item["id"] == "clip-v1-001"
    ]
    plan["timeline"]["tracks"] = [
        track for track in plan["timeline"]["tracks"] if track["kind"] == "video"
    ]
    project = compile_simple_plan(
        plan,
        sequence_id=sequence_id,
        sequence_name="Program",
        program_settings=program_settings,
        project_document_context=project_document_context(path.resolve()),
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
    project.save_json(path.resolve())
    return path.resolve()


def _linked_move_intersection_project(path: Path) -> Path:
    source = Path("tests/fixtures/media/linked_av_project.movix.json")
    document = json.loads(source.read_text(encoding="utf-8"))
    audio_items = document["timeline"]["tracks"][1]["items"]
    successor = copy.deepcopy(audio_items[0])
    successor["id"] = "independent-audio-successor"
    successor["name"] = "Independent audio successor"
    successor["timeline_range"] = {
        "start": {"value": 15, "timescale": 25},
        "duration": {"value": 1, "timescale": 25},
    }
    successor["source_range"] = {
        "start": {"value": 0, "timescale": 1},
        "duration": {"value": 1, "timescale": 25},
    }
    audio_items.append(successor)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path.resolve()


@pytest.mark.parametrize(
    ("width", "height", "upper_ratio", "ai_collapsed"),
    (
        (1_920, 1_080, 0.56, False),
        (1_280, 720, 0.48, True),
        (1_200, 820, 0.55, True),
        (1_024, 680, 0.48, True),
    ),
)
def test_workspace_splitter_topology_defaults_and_visibility(
    tmp_path: Path,
    width: int,
    height: int,
    upper_ratio: float,
    ai_collapsed: bool,
) -> None:
    app = _app()
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtWidgets import QFrame, QTabBar, QToolButton, QWidget
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(width, height)
    _new_named_project(window, tmp_path / f"layout-{width}.movix", "Layout")
    window.show()
    _settle_layout(window)

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    root = layout.root_splitter
    upper = layout.upper_splitter
    column = layout.workspace_splitter
    root_sizes = root.sizes()
    upper_sizes = layout._layout_sizes()

    assert column.orientation() is Qt.Orientation.Horizontal
    assert root.orientation() is Qt.Orientation.Vertical
    assert upper.orientation() is Qt.Orientation.Horizontal
    assert column.count() == 2
    assert column.widget(0) is layout.media_reserved_shell
    assert column.widget(1) is root
    assert root.parent() is column
    assert root.count() == 2
    assert root.widget(0) is upper
    assert root.widget(1) is layout.timeline_panel
    assert upper.count() == 3
    assert upper.widget(0) is layout.program_panel
    assert upper.widget(1) is layout.secondary_dock
    assert upper.widget(2) is layout.ai_reserved_shell
    assert layout.media_title.text() == "Media"
    assert layout.media_title.parent() is layout.media_reserved_shell
    assert layout.media_body.parent() is layout.library.stack
    assert layout.media_body is runtime.media_panel_runtime
    assert layout.media_body.findChild(
        QWidget, "movix-media-panel-empty"
    ) is not None
    assert layout.program_title.text() == "Program Monitor"
    assert layout.program_title.parent() is layout._program_container
    assert layout.source_title.parent() is layout._source_container
    assert layout.timeline_title.text() == "Timeline"
    assert layout.timeline_title.parent() is layout.timeline_panel
    # The tool area sizes itself from the real buttons and separators instead of
    # a hardcoded width, and the row keeps the documented 40 px height.
    assert layout.timeline_tools.size().width() == (
        layout.timeline_tools.layout().sizeHint().width()
    )
    assert layout.timeline_tools.size().height() == 40
    assert len(layout.timeline_tool_buttons) == 6
    assert len(
        layout.timeline_tools.findChildren(QFrame, "timeline-tool-separator")
    ) == 3
    assert sorted(layout.timeline_edit_tool_buttons) == [
        "copy", "delete", "duplicate", "paste", "split",
    ]
    assert tuple(
        layout.timeline_edit_tool_buttons[key].objectName()
        for key in ("split", "delete")
    ) == ("timeline-split-button", "timeline-delete-button")
    assert all(
        button.size() == QSize(28, 28)
        for button in layout.timeline_edit_tool_buttons.values()
    )
    assert all(
        button.iconSize() == QSize(18, 18)
        for button in layout.timeline_edit_tool_buttons.values()
    )
    # The edit entries are one-shot commands, not modes: the shell projects
    # their enabled state and the Blade toggle stays the only checked tool.
    assert all(
        button.isCheckable() is False
        for button in layout.timeline_edit_tool_buttons.values()
    )
    assert all(
        button.focusPolicy() is Qt.FocusPolicy.TabFocus
        for button in layout.timeline_edit_tool_buttons.values()
    )
    tools_layout = layout.timeline_tools.layout()
    visible_order = []
    for index in range(tools_layout.count()):
        widget = tools_layout.itemAt(index).widget()
        if isinstance(widget, QToolButton):
            visible_order.append(widget.objectName())
    assert tuple(visible_order) == (
        "timeline-undo-button",
        "timeline-redo-button",
        "timeline-split-button",
        "timeline-delete-button",
        "timeline-copy-button",
        "timeline-paste-button",
        "timeline-duplicate-button",
        "timeline-zoom-out-button",
        "timeline-zoom-in-button",
        "timeline-fit-sequence-button",
        "timeline-fit-selection-button",
        "timeline-snap-button",
        "timeline-blade-button",
    )
    assert all(
        button.size() == QSize(28, 28)
        for button in layout.timeline_tool_buttons
    )
    assert all(
        button.iconSize() == QSize(18, 18)
        for button in layout.timeline_tool_buttons
    )
    assert tuple(
        button.defaultAction() for button in layout.timeline_tool_buttons
    ) == tuple(
        window._actions[key]
        for key in (
            "undo",
            "redo",
            "timeline_zoom_out",
            "timeline_zoom_in",
            "timeline_fit_sequence",
            "timeline_fit_selection",
        )
    )
    assert layout.timeline_snap_button.size() == QSize(28, 28)
    assert layout.timeline_snap_button.iconSize() == QSize(18, 18)
    assert layout.timeline_snap_button.isCheckable()
    assert layout.timeline_snap_button.focusPolicy() is Qt.FocusPolicy.TabFocus
    assert layout.timeline_blade_button.size() == QSize(28, 28)
    assert layout.timeline_blade_button.iconSize() == QSize(18, 18)
    assert layout.timeline_blade_button.isCheckable()
    assert layout.timeline_blade_button.focusPolicy() is Qt.FocusPolicy.TabFocus
    assert layout.timeline_tool_buttons[0].defaultAction() is window._actions[
        "undo"
    ]
    assert layout.timeline_tool_buttons[1].defaultAction() is window._actions[
        "redo"
    ]
    assert layout.dock_title.text() == "Properties"
    assert layout.dock_title.parent() is layout.secondary_dock
    assert layout.program_title.height() == 24
    assert layout.dock_title.height() == 24
    assert layout.ai_title.height() == 24
    assert upper.handleWidth() == 8
    assert column.handleWidth() == 8
    assert layout.ai_reserved_shell.objectName() == "movix-ai-reserved-shell"
    assert layout.ai_title.objectName() == "movix-ai-reserved-title"
    assert layout.ai_title.text() == "Movix AI"
    assert layout.ai_unavailable.objectName() == (
        "movix-ai-reserved-unavailable"
    )
    assert "unavailable" in layout.ai_unavailable.text().lower()
    assert layout.ai_toggle.objectName() == "movix-ai-reserved-toggle"
    assert layout.program_panel.layout().itemAt(0).widget() is (
        layout._monitor_segmented_control
    )
    assert layout.program_panel.layout().itemAt(1).widget() is (
        layout._monitors_holder
    )
    monitors_layout = layout._monitors_holder.layout()
    assert monitors_layout.itemAt(0).widget() is layout._source_container
    assert monitors_layout.itemAt(1).widget() is layout._program_container
    program_content = layout._program_container.layout().itemAt(1).widget()
    assert program_content is runtime.preview_panel
    assert runtime.preview_panel.objectName() == "movix-program-monitor"
    assert (
        layout.timeline_panel.layout().itemAtPosition(1, 0).widget()
        is runtime.timeline
    )
    assert runtime.timeline._quick_view is not None
    assert runtime.timeline._container is not None
    assert runtime.timeline._container.parentWidget() is runtime.timeline
    assert (
        layout.timeline_title.geometry().bottom() + 1
        == runtime.timeline.geometry().top()
    )
    assert layout.panel_stack.count() == 2
    assert layout.panel_stack.objectName() == "movix-secondary-tool-stack"
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert runtime.program_settings_panel.title() == ""
    assert runtime.export_panel.isHidden()
    assert not runtime.page.findChildren(QTabBar)

    assert not root.isCollapsible(0)
    assert not root.isCollapsible(1)
    assert not column.isCollapsible(0)
    assert not column.isCollapsible(1)
    assert not upper.isCollapsible(0)
    assert upper.isCollapsible(1)
    assert not upper.isCollapsible(2)
    assert upper.minimumHeight() >= 220
    assert root.minimumHeight() >= 520
    assert runtime.preview_panel.minimumWidth() >= 480
    assert runtime.timeline.minimumHeight() >= 300
    assert layout.media_reserved_shell.minimumWidth() == 196
    assert layout.ai_reserved_shell.minimumWidth() == 36
    assert layout.ai_reserved_shell.maximumWidth() == 320

    assert root_sizes[0] >= 220
    assert root_sizes[1] >= 300
    assert abs(root_sizes[0] / sum(root_sizes) - upper_ratio) <= 0.04
    assert upper_sizes[0] >= 196
    assert upper_sizes[1] >= 480
    assert not layout.is_dock_collapsed
    assert upper_sizes[2] >= 280
    if ai_collapsed:
        assert layout.is_ai_collapsed
        assert upper_sizes[3] == 36
    else:
        assert not layout.is_ai_collapsed
        assert 280 <= upper_sizes[3] <= 320

    assert window.tab_widget.isVisible()
    assert window.statusBar().isVisible()
    assert window.tab_widget.tabText(0) == "Layout"
    if layout._monitors_side_by_side:
        # The wide monitor row keeps both panel titles.
        assert layout.program_title.isVisible()
        assert layout.source_title.isVisible()
    else:
        # The segmented switch already labels the visible monitor, so the
        # panel title row is collapsed to avoid a duplicated line.
        assert not layout.program_title.isVisible()
        assert not layout.source_title.isVisible()
    assert not layout.media_title.isVisible()
    assert layout.library.navigation.isVisible()
    assert layout.media_body.isVisible()
    assert layout.timeline_title.isVisible()
    assert runtime.preview_panel.isVisible()
    assert runtime.timeline.isVisible()
    assert layout.ai_reserved_shell.isVisible()
    assert layout.ai_toggle.isVisible()
    _dispose_window(window, app)


def _assert_monitor_regions_stay_inside_their_pane(window, runtime) -> None:
    """Every visible monitor region stays inside the Program pane."""

    from PySide6.QtCore import QPoint

    layout = runtime.workspace_layout
    preview = runtime.preview_panel
    pane = layout.program_panel
    dock = layout.secondary_dock
    pane_origin = pane.mapTo(window, QPoint(0, 0))
    pane_right = pane_origin.x() + pane.width()
    dock_origin = dock.mapTo(window, QPoint(0, 0))
    visible_cell = (
        layout._program_container
        if layout._program_container.isVisible()
        else layout._source_container
    )
    cell_origin = visible_cell.mapTo(window, QPoint(0, 0))
    cell_right = cell_origin.x() + visible_cell.width()
    assert cell_origin.x() >= pane_origin.x()
    assert cell_right <= pane_right
    assert pane_right <= dock_origin.x()
    if layout._program_container.isVisible():
        preview_origin = preview.mapTo(window, QPoint(0, 0))
        preview_right = preview_origin.x() + preview.width()
        assert preview_origin.x() >= cell_origin.x()
        assert preview_right <= cell_right
        assert preview.width() >= layout._PROGRAM_MINIMUM_WIDTH
        transport = preview._transport
        transport_origin = transport.mapTo(window, QPoint(0, 0))
        assert transport_origin.x() >= pane_origin.x()
        assert transport_origin.x() + transport.width() <= pane_right


def test_workspace_activity_rail_switches_real_sections(tmp_path: Path) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from tests.ui.support.semantic import WorkspaceDriver
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_280, 820)
    _new_named_project(window, tmp_path / "activity-rail.movix", "Rail")
    window.show()
    _settle_layout(window)
    driver = WorkspaceDriver(window, application=app)
    try:
        layout = window._current_runtime().workspace_layout
        assert layout.workspace_rail.objectName() == "movix-workspace-rail"
        assert layout.workspace_splitter.widget(0) is layout.media_reserved_shell
        assert layout.library.stack.widget(0) is layout.media_body
        for section in ("media", "audio", "text", "captions", "transitions",
                        "effects", "color"):
            button = layout.library.buttons[section]
            assert button.focusPolicy() & Qt.FocusPolicy.ClickFocus
            driver.open_library_section(section)
            assert layout.active_rail_section() == section
            assert button.isChecked()
            assert layout.active_monitor_segment() == "program"
        driver.open_library_section("media")
        assert layout.library.stack.currentWidget() is layout.media_body
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize(
    ("width", "height"),
    ((1_024, 680), (1_600, 900), (1_920, 1_080), (2_560, 1_440)),
)
def test_program_preview_stays_inside_its_pane_across_dock_states(
    tmp_path: Path,
    width: int,
    height: int,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(width, height)
    _new_named_project(
        window,
        tmp_path / f"monitor-bounds-{width}.movix",
        "Bounds",
    )
    window.show()
    _settle_layout(window)

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    sizes = layout._layout_sizes()

    _assert_monitor_regions_stay_inside_their_pane(window, runtime)
    # The monitor row is only materialized while both cells keep their own
    # minimum width; otherwise the accepted segmented switch is used.
    if layout._monitors_side_by_side:
        assert not layout._monitor_segmented_control.isVisible()
        assert layout.active_monitor_segment() == "both"
        assert (
            sizes[layout._PROGRAM_INDEX]
            >= layout._side_by_side_monitors_width()
        )
    else:
        assert layout._monitor_segmented_control.isVisible()
        assert layout.active_monitor_segment() in {"program", "source"}

    # Settings <-> Export share the one dock column without covering the
    # Program pane, and closing Export restores the same Program space.
    program_pane_width = layout.program_panel.width()
    assert window._open_export_panel() is not None
    _spin_qt_events(240)
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    _assert_monitor_regions_stay_inside_their_pane(window, runtime)
    window._actions["export"].trigger()
    _spin_qt_events(240)
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    _assert_monitor_regions_stay_inside_their_pane(window, runtime)
    assert layout.program_panel.width() >= layout._PROGRAM_MINIMUM_WIDTH
    assert layout.program_panel.width() == program_pane_width
    _dispose_window(window, app)


def test_media_splitter_pressure_switches_monitors_instead_of_clipping(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(2_560, 1_440)
    _new_named_project(window, tmp_path / "monitor-pressure.movix", "Pressure")
    window.show()
    _settle_layout(window)

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    required = layout._side_by_side_monitors_width()
    assert not layout._monitors_side_by_side
    _assert_monitor_regions_stay_inside_their_pane(window, runtime)

    # Widen Media until the Program pane can no longer host both monitors.
    media_width = layout._layout_sizes()[layout._MEDIA_INDEX]
    dock_width = layout._layout_sizes()[layout._DOCK_INDEX]
    ai_width = layout._layout_sizes()[layout._AI_INDEX]
    available = layout._available_upper_width()
    _drag_media_to_width(
        layout,
        available - (required - 40) - dock_width - ai_width,
    )
    app.processEvents()
    assert layout._layout_sizes()[layout._PROGRAM_INDEX] < required
    assert not layout._monitors_side_by_side
    assert layout._monitor_segmented_control.isVisible()
    _assert_monitor_regions_stay_inside_their_pane(window, runtime)

    # Narrowing Media keeps the central player and explicit switch.
    _drag_media_to_width(layout, media_width)
    app.processEvents()
    assert not layout._monitors_side_by_side
    _assert_monitor_regions_stay_inside_their_pane(window, runtime)
    _dispose_window(window, app)


def test_monitor_layout_changes_never_touch_project_or_history(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "monitor-immutable.movix", "Immutable")
    window.show()
    _settle_layout(window)

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    session_owner = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    initial = session_owner.observe()

    layout.show_source_monitor()
    app.processEvents()
    layout.show_program_monitor()
    app.processEvents()
    window.resize(2_560, 1_440)
    app.processEvents()
    window.resize(1_024, 680)
    app.processEvents()
    assert window._open_export_panel() is not None
    _spin_qt_events(240)
    window._actions["export"].trigger()
    _spin_qt_events(240)

    current = session_owner.observe()
    assert not current.state.is_dirty
    assert current.state.project_revision == initial.state.project_revision
    assert current.editing.history == initial.editing.history
    assert (
        current.semantic_snapshot.normalized_bytes
        == initial.semantic_snapshot.normalized_bytes
    )
    _dispose_window(window, app)


def test_workspace_visual_shell_renders_media_program_dock_and_ai_token_bands(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtGui import QColor
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    owner = _QtSemanticThemeOwner(application=app)
    window = WorkspaceWindow()
    window.resize(1_200, 820)
    _new_named_project(window, tmp_path / "visual-shell.movix", "Visual Shell")
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    def colors(widget) -> set[str]:
        image = widget.grab().toImage()
        return {
            image.pixelColor(x, y).name().upper()
            for y in range(image.height())
            for x in range(image.width())
        }

    panel = QColor(owner.tokens.panel).name().upper()
    window_tok = QColor(owner.tokens.window).name().upper()
    divider = QColor(owner.tokens.divider).name().upper()

    assert panel in colors(runtime.preview_panel)
    assert "#000000" in colors(runtime.preview_panel._preview_label)
    assert panel in colors(runtime.preview_panel._preview_label)
    assert panel in colors(layout.timeline_title)
    assert divider in colors(layout.timeline_title)
    assert panel in colors(layout.media_reserved_shell)
    assert panel in colors(layout.media_body)
    assert divider in colors(layout.media_title)
    assert panel in colors(layout.dock_title)
    assert panel in colors(layout.ai_reserved_shell)
    assert panel in colors(layout.program_title)
    assert divider in colors(layout.dock_title)
    assert layout.program_title.height() == 24
    assert layout.dock_title.height() == 24
    assert layout.upper_splitter.handleWidth() == 8
    _dispose_window(window, app)


def test_workspace_default_first_ai_toggle_consumes_pending_layout_refresh(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_440, 820)
    assert window.size().width() == 1_440
    assert window.size().height() == 820
    _new_named_project(
        window,
        tmp_path / "default-first-ai-toggle.movix",
        "Default AI",
    )
    window.show()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    layout.ai_toggle.click()
    app.processEvents()
    _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)

    sizes = layout._layout_sizes()
    assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
    assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
    assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH
    assert layout._AI_EXPANDED_MINIMUM_WIDTH <= sizes[3] <= (
        layout._AI_EXPANDED_MAXIMUM_WIDTH
    )
    assert not layout.is_ai_collapsed
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert runtime.program_settings_panel.isVisible()
    _dispose_window(window, app)


@pytest.mark.parametrize(
    "current_dock_width",
    (
        pytest.param(0, id="preference-wide"),
        pytest.param(520, id="current-wide"),
    ),
)
def test_ai_toggle_reprojects_and_restores_nonmanual_dock_geometry(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    current_dock_width: int,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
    )

    preference = _WorkspaceLayoutPreferenceRecord(
        version=4,
        root_ratio=0.40,
        root_last_visible_ratio=0.40,
        dock_ratio=0.40,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.40,
        ai_ratio=0.25,
        ai_manual_collapsed=True,
        ai_last_visible_ratio=0.25,
        media_ratio=0.20,
    )
    assert _workspace_layout_preferences_scope.write(preference)

    app = _app()
    window = WorkspaceWindow()
    window.resize(1_440, 820)
    _new_named_project(
        window,
        tmp_path / "ai-dock-reprojection.movix",
        "AI Dock Reprojection",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    available = layout._available_upper_width()
    expected_restore_width = (
        round(available * preference.dock_last_visible_ratio)
        if current_dock_width < layout._DOCK_MINIMUM_WIDTH
        else current_dock_width
    )

    media_width = layout._media_width_for_panes(
        available,
        dock_width=current_dock_width,
        ai_width=layout._AI_RAIL_WIDTH,
    )
    assert media_width is not None
    layout._set_layout_sizes(
        [
            media_width,
            available
            - media_width
            - current_dock_width
            - layout._AI_RAIL_WIDTH,
            current_dock_width,
            layout._AI_RAIL_WIDTH,
        ],
    )
    if current_dock_width == 0:
        expected_restore_width = round(
            layout._available_upper_width()
            * preference.dock_last_visible_ratio
        )
    assert not layout._manual_dock_collapsed
    assert _workspace_layout_preferences_scope.read() == preference

    layout.ai_toggle.click()
    app.processEvents()
    _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
    expanded_sizes = tuple(layout._layout_sizes())
    assert expanded_sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
    assert expanded_sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
    assert expanded_sizes[2] >= layout._DOCK_MINIMUM_WIDTH
    assert expanded_sizes[2] < expected_restore_width
    assert layout._AI_EXPANDED_MINIMUM_WIDTH <= expanded_sizes[3] <= (
        layout._AI_EXPANDED_MAXIMUM_WIDTH
    )
    expanded_preference = _workspace_layout_preferences_scope.read()
    assert expanded_preference is not None
    assert expanded_preference.dock_ratio == preference.dock_ratio
    assert expanded_preference.dock_last_visible_ratio == (
        preference.dock_last_visible_ratio
    )
    assert not expanded_preference.dock_manual_collapsed

    layout.ai_toggle.click()
    app.processEvents()
    _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
    collapsed_sizes = tuple(layout._layout_sizes())
    assert collapsed_sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
    assert collapsed_sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
    assert collapsed_sizes[2] == expected_restore_width
    assert collapsed_sizes[3] == layout._AI_RAIL_WIDTH
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed
    collapsed_preference = _workspace_layout_preferences_scope.read()
    assert collapsed_preference is not None
    assert collapsed_preference.dock_ratio == preference.dock_ratio
    assert collapsed_preference.dock_last_visible_ratio == (
        preference.dock_last_visible_ratio
    )
    assert not collapsed_preference.dock_manual_collapsed
    _dispose_window(window, app)


def test_workspace_1024_ai_toggle_keeps_settings_and_rail(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_024, 680)
    _new_named_project(
        window,
        tmp_path / "ai-rail-1024.movix",
        "AI Rail",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    before_preferences = _workspace_layout_preferences_scope.read()
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()

    layout.ai_toggle.click()
    app.processEvents()
    _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)

    sizes = layout._layout_sizes()
    assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
    assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
    assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH
    assert sizes[3] == layout._AI_RAIL_WIDTH
    assert layout.is_ai_collapsed
    assert not layout.is_dock_collapsed
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert runtime.program_settings_panel.isVisible()
    assert _workspace_layout_preferences_scope.read() == before_preferences
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(before.project)
    )
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is before.state.is_dirty
    _dispose_window(window, app)


@pytest.mark.parametrize("dock_expanded", (False, True))
@pytest.mark.parametrize("ai_expanded", (False, True))
def test_upper_panels_share_one_resize_boundary(
    tmp_path: Path, dock_expanded: bool, ai_expanded: bool,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow

    app = _app()
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "one-boundary.movix", "Boundary")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    if layout.is_ai_collapsed == ai_expanded:
        QTest.mouseClick(layout.ai_toggle, Qt.MouseButton.LeftButton)
        _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
    if dock_expanded:
        layout.expand_dock()
    else:
        layout.collapse_dock()
    app.processEvents()
    expected_index = 1 if dock_expanded and not ai_expanded else 2
    for width in (1_920, 1_800, 1_920):
        window.resize(width, 1_080)
        app.processEvents()
        handles = [layout.upper_splitter.handle(i) for i in (1, 2)]
        assert sum(handle.width() for handle in handles) == (
            layout._SPLITTER_HANDLE_WIDTH
        )
        for index, handle in enumerate(handles, start=1):
            assert handle.isEnabled() == (index == expected_index)
            if index != expected_index:
                assert handle.width() == 0
        assert layout.is_ai_collapsed != ai_expanded
        assert layout.is_dock_collapsed != dock_expanded
    if not dock_expanded and not ai_expanded:
        _drag_splitter_handle_at(layout.upper_splitter, 2, -300)
        assert not layout.is_ai_collapsed
        assert sum(
            layout.upper_splitter.handle(i).width() for i in (1, 2)
        ) == layout._SPLITTER_HANDLE_WIDTH
    _dispose_window(window, app)


def test_workspace_splitter_visual_hover_keeps_geometry_and_hit_zone(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt.semantic_theme import _load_theme_resources

    _, style_sheet = _load_theme_resources()
    app.setStyleSheet(style_sheet)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "visual-hover.movix", "Visual")
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    layout._collapse_ai(automatic=False, temporary=True)
    root_handle = layout.root_splitter.handle(1)
    upper_handle = layout.upper_splitter.handle(1)
    root_geometry = root_handle.geometry()
    upper_geometry = upper_handle.geometry()

    assert root_handle.objectName() == "movix-workspace-root-handle"
    assert upper_handle.objectName() == "movix-workspace-upper-handle"
    assert layout.upper_splitter.handleWidth() == layout._SPLITTER_HANDLE_WIDTH
    assert upper_handle.width() == layout._SPLITTER_HANDLE_WIDTH

    QTest.mouseMove(window, QPoint(10, 10))
    app.processEvents()
    normal_color = upper_handle.grab().toImage().pixelColor(
        upper_handle.width() // 2,
        upper_handle.height() // 2,
    )
    QTest.mouseMove(
        upper_handle,
        QPoint(upper_handle.width() // 2, upper_handle.height() // 2),
    )
    app.processEvents()
    hover_color = upper_handle.grab().toImage().pixelColor(
        upper_handle.width() // 2,
        upper_handle.height() // 2,
    )
    assert _qml_property(upper_handle, "movixWorkspaceHover") == "true"
    assert normal_color != hover_color
    assert root_handle.geometry() == root_geometry
    assert upper_handle.geometry() == upper_geometry

    layout.collapse_dock()
    app.processEvents()
    assert layout.is_dock_collapsed
    assert upper_handle.width() == 0
    layout.expand_dock()
    assert not layout.is_dock_collapsed
    assert upper_handle.width() == layout._SPLITTER_HANDLE_WIDTH
    _dispose_window(window, app)


@pytest.mark.parametrize("splitter_kind", ["root", "media", "dock", "ai"])
@pytest.mark.parametrize("cancel", [False, True])
@pytest.mark.parametrize("release_outside", [False, True])
def test_splitter_window_events_restore_hover_after_drag(
    tmp_path: Path,
    splitter_kind: str,
    cancel: bool,
    release_outside: bool,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt import WorkspaceWindow

    app = _app()
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "cursor.movix", "Cursor")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    splitter, index, delta = _workspace_splitter_case(layout, splitter_kind)
    handle = splitter.handle(index)
    surface = window.windowHandle()
    assert surface is not None

    def handle_point() -> QPoint:
        center = handle.mapToGlobal(handle.rect().center())
        return window.mapFromGlobal(center)

    tab_bar = window._tabs.tabBar()
    away = window.mapFromGlobal(tab_bar.mapToGlobal(tab_bar.rect().center()))
    QTest.mouseMove(surface, away)
    QTest.mouseMove(surface, handle_point())
    app.processEvents()
    assert handle.underMouse()
    expected_cursor = (
        Qt.CursorShape.SplitHCursor
        if splitter.orientation() == Qt.Orientation.Horizontal
        else Qt.CursorShape.SplitVCursor
    )
    assert handle.cursor().shape() == expected_cursor
    QTest.mousePress(surface, Qt.MouseButton.LeftButton, pos=handle_point())
    offset = (
        QPoint(delta, 0)
        if splitter.orientation() == Qt.Orientation.Horizontal
        else QPoint(0, delta)
    )
    QTest.mouseMove(surface, handle_point() + offset)
    app.processEvents()
    assert layout._splitter_drag_active
    if cancel:
        QTest.keyClick(window, Qt.Key.Key_Escape)
    release_point = away if release_outside else handle_point()
    QTest.mouseRelease(surface, Qt.MouseButton.LeftButton, pos=release_point)
    app.processEvents()
    assert not layout._splitter_drag_active
    sizes = tuple(splitter.sizes())
    QTest.mouseMove(surface, away)
    app.processEvents()
    assert not handle.underMouse()
    assert tuple(splitter.sizes()) == sizes
    assert QApplication.overrideCursor() is None
    QTest.mouseMove(surface, handle_point())
    app.processEvents()
    assert handle.underMouse()
    assert handle.cursor().shape() == expected_cursor
    assert tuple(splitter.sizes()) == sizes
    _dispose_window(window, app)


def test_ai_reserved_shell_has_only_one_private_toggle_and_persists_state(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import (
        QComboBox,
        QLineEdit,
        QListWidget,
        QPushButton,
        QTextEdit,
    )
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "ai-toggle.movix", "AI Toggle")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    shell = layout.ai_reserved_shell

    assert shell.findChildren(QLineEdit) == []
    assert shell.findChildren(QTextEdit) == []
    assert shell.findChildren(QListWidget) == []
    assert shell.findChildren(QComboBox) == []
    assert shell.findChildren(QPushButton) == []
    assert shell.findChildren(type(layout.ai_toggle)) == [layout.ai_toggle]
    assert layout.ai_toggle.arrowType() is Qt.ArrowType.RightArrow
    assert layout.ai_toggle.text() == ""
    assert layout.ai_title.isVisible()
    assert layout.ai_unavailable.isVisible()
    assert _workspace_layout_preferences_scope.read() is None

    layout.ai_toggle.click()
    app.processEvents()
    _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
    collapsed = _workspace_layout_preferences_scope.read()
    assert collapsed is not None
    assert collapsed.ai_manual_collapsed
    assert layout.is_ai_collapsed
    assert layout._layout_sizes()[3] == layout._AI_RAIL_WIDTH
    assert layout.ai_toggle.arrowType() is Qt.ArrowType.LeftArrow
    assert layout.ai_toggle.isVisible()
    assert not layout.ai_title.isVisible()
    assert not layout.ai_unavailable.isVisible()
    assert layout.ai_toggle.width() <= layout.ai_reserved_shell.width()

    layout.ai_toggle.click()
    app.processEvents()
    _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
    expanded = _workspace_layout_preferences_scope.read()
    assert expanded is not None
    assert not expanded.ai_manual_collapsed
    assert not layout.is_ai_collapsed
    assert 280 <= layout._layout_sizes()[3] <= 320
    assert layout.ai_toggle.arrowType() is Qt.ArrowType.RightArrow
    assert layout.ai_title.isVisible()
    assert layout.ai_unavailable.isVisible()
    _dispose_window(window, app)


def test_ai_toggle_motion_commits_once_for_each_completed_round_trip(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation, Qt
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(
            isEffectEnabled=lambda effect: effect is Qt.UIEffect.UI_General
        ),
    )
    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "ai-motion-round-trips.movix", "AI")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    for completed_round_trips, expected_collapsed in enumerate(
        (True, False, True, False),
        1,
    ):
        start_width = layout._layout_sizes()[3]
        layout.ai_toggle.click()
        app.processEvents()
        assert layout._ai_geometry_animation.duration() == (
            layout._AI_MOTION_DURATION_MS
        )
        assert (
            layout._ai_geometry_animation.state()
            is QAbstractAnimation.State.Running
        )
        assert layout._layout_sizes()[3] == start_width
        assert len(writes) == completed_round_trips - 1
        _spin_qt_events(layout._AI_MOTION_DURATION_MS + 40)
        assert layout._ai_geometry_animation.state() is (
            QAbstractAnimation.State.Stopped
        )
        assert layout.is_ai_collapsed is expected_collapsed
        assert layout.ai_title.isVisible() is not expected_collapsed
        assert layout.ai_unavailable.isVisible() is not expected_collapsed
        assert len(writes) == completed_round_trips

    assert len(writes) == 4
    assert [record.ai_manual_collapsed for record in writes] == [
        True,
        False,
        True,
        False,
    ]
    _dispose_window(window, app)


def test_ai_toggle_cancellation_restores_confirmed_geometry_without_write(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation, Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(
            isEffectEnabled=lambda effect: effect is Qt.UIEffect.UI_General
        ),
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "ai-motion-cancel.movix", "AI")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    confirmed = tuple(layout._layout_sizes())

    layout.ai_toggle.click()
    app.processEvents()
    assert layout._ai_geometry_animation.state() is (
        QAbstractAnimation.State.Running
    )
    QTest.qWait(45)
    app.processEvents()
    assert layout._ai_geometry_active
    layout.ai_toggle.click()
    app.processEvents()
    assert layout._ai_geometry_animation.state() is (
        QAbstractAnimation.State.Stopped
    )
    assert not layout._ai_geometry_active
    assert tuple(layout._layout_sizes()) == confirmed
    assert _workspace_layout_preferences_scope.read() is None

    layout.ai_toggle.click()
    app.processEvents()
    QTest.qWait(45)
    app.processEvents()
    assert layout._ai_geometry_active
    handle = layout.upper_splitter.handle(2)
    point = handle.rect().center()
    press_global = handle.mapToGlobal(point)
    QTest.mousePress(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        point,
    )
    app.processEvents()
    assert not layout._ai_geometry_active
    assert tuple(layout._layout_sizes()) == confirmed
    QTest.mouseRelease(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        handle.mapFromGlobal(press_global),
    )
    app.processEvents()
    assert _workspace_layout_preferences_scope.read() is None
    _dispose_window(window, app)


@pytest.mark.parametrize(
    "cancel_kind",
    ("export", "close", "destroy"),
)
def test_ai_toggle_cancellation_boundaries_do_not_commit(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
    cancel_kind: str,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation, Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(
            isEffectEnabled=lambda effect: effect is Qt.UIEffect.UI_General
        ),
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / f"ai-{cancel_kind}.movix", "AI")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    layout.ai_toggle.click()
    app.processEvents()
    QTest.qWait(45)
    app.processEvents()
    assert layout._ai_geometry_animation.state() is (
        QAbstractAnimation.State.Running
    )

    if cancel_kind == "export":
        assert window._open_export_panel() is not None
        app.processEvents()
    elif cancel_kind == "close":
        window._stop_workspace_layout_motion()
    else:
        _dispose_window(window, app)

    assert _workspace_layout_preferences_scope.read() is None
    if cancel_kind != "destroy":
        assert layout._ai_geometry_animation.state() is (
            QAbstractAnimation.State.Stopped
        )
        assert not layout._ai_geometry_active
        _dispose_window(window, app)


def test_ai_toggle_reduced_motion_completes_immediately_once(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(isEffectEnabled=lambda _effect: False),
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "ai-reduced-motion.movix", "AI")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    layout.ai_toggle.click()
    app.processEvents()
    assert layout._ai_geometry_animation.duration() == 0
    assert layout._ai_geometry_animation.state() is (
        QAbstractAnimation.State.Stopped
    )
    assert not layout._ai_geometry_active
    assert layout.is_ai_collapsed
    saved = _workspace_layout_preferences_scope.read()
    assert saved is not None
    assert saved.ai_manual_collapsed
    _dispose_window(window, app)


def test_ai_splitter_release_commits_but_set_sizes_and_resize_do_not(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "ai-drag.movix", "AI Drag")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    _drag_ai_to_width(layout, 320)
    saved = _workspace_layout_preferences_scope.read()
    assert saved is not None
    sizes = layout._layout_sizes()
    assert not saved.ai_manual_collapsed
    assert 280 <= sizes[3] <= 320
    assert saved.ai_ratio == pytest.approx(
        sizes[3] / sum(sizes),
        abs=1e-6,
    )

    layout._set_layout_sizes([sizes[0], sizes[1], sizes[2], 36])
    app.processEvents()
    assert _workspace_layout_preferences_scope.read() == saved

    window.resize(1_024, 680)
    app.processEvents()
    assert layout.is_ai_collapsed
    assert _workspace_layout_preferences_scope.read() == saved
    window.resize(1_920, 1_080)
    app.processEvents()
    assert not layout.is_ai_collapsed
    assert _workspace_layout_preferences_scope.read() == saved
    _dispose_window(window, app)


def test_export_temporarily_forces_ai_rail_and_restores_without_write(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "ai-export.movix", "AI Export")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    _drag_ai_to_width(layout, 288)
    saved = _workspace_layout_preferences_scope.read()
    assert saved is not None
    assert not layout.is_ai_collapsed

    assert window._open_export_panel() is not None
    app.processEvents()
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    assert layout.is_ai_collapsed
    assert layout._layout_sizes()[3] == layout._AI_RAIL_WIDTH
    assert _workspace_layout_preferences_scope.read() == saved

    window._actions["export"].trigger()
    app.processEvents()
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert not layout.is_ai_collapsed
    assert _workspace_layout_preferences_scope.read() == saved
    _dispose_window(window, app)


def test_workspace_splitter_opacity_motion_keeps_state_and_geometry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation, Qt
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(
            isEffectEnabled=lambda effect: effect is Qt.UIEffect.UI_General
        ),
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "motion-enabled.movix", "Motion")
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    root_handle = layout.root_splitter.handle(1)
    upper_handle = layout.upper_splitter.handle(2)
    upper_sizes = layout._layout_sizes()
    upper_geometry = upper_handle.geometry()

    for handle in (root_handle, upper_handle):
        effect = handle.graphicsEffect()
        assert isinstance(effect, QGraphicsOpacityEffect)
        assert effect.opacity() == pytest.approx(
            layout._HANDLE_BASE_OPACITY
        )

    layout._set_handle_visual_property(
        upper_handle,
        "movixWorkspaceHover",
        True,
    )
    upper_motion = layout._handle_motion[upper_handle]
    assert _qml_property(upper_handle, "movixWorkspaceHover") == "true"
    assert upper_motion.animation.duration() == 120
    assert upper_motion.animation.state() is QAbstractAnimation.State.Running
    assert layout._layout_sizes() == upper_sizes
    assert upper_handle.geometry() == upper_geometry

    app.processEvents()
    assert upper_motion.animation.state() is QAbstractAnimation.State.Running
    from PySide6.QtTest import QTest

    QTest.qWait(layout._HANDLE_MOTION_DURATION_MS + 30)
    app.processEvents()
    assert upper_motion.animation.state() is QAbstractAnimation.State.Stopped
    assert upper_motion.effect.opacity() == pytest.approx(
        layout._HANDLE_ACTIVE_OPACITY
    )
    _dispose_window(window, app)


def test_workspace_splitter_opacity_motion_reduced_and_drag_are_immediate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation, QPoint, Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(isEffectEnabled=lambda _effect: False),
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "motion-immediate.movix", "Motion")
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    upper_handle = layout.upper_splitter.handle(2)
    motion = layout._handle_motion[upper_handle]

    layout._set_handle_visual_property(
        upper_handle,
        "movixWorkspaceHover",
        True,
    )
    assert _qml_property(upper_handle, "movixWorkspaceHover") == "true"
    assert motion.animation.duration() == 0
    assert motion.animation.state() is QAbstractAnimation.State.Stopped
    assert motion.effect.opacity() == pytest.approx(
        layout._HANDLE_ACTIVE_OPACITY
    )

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(
            isEffectEnabled=lambda effect: effect is Qt.UIEffect.UI_General
        ),
    )
    layout._set_handle_visual_property(
        upper_handle,
        "movixWorkspaceHover",
        False,
    )
    assert motion.animation.duration() == 120
    assert motion.animation.state() is QAbstractAnimation.State.Running

    press_point = QPoint(
        upper_handle.width() // 2,
        upper_handle.height() // 2,
    )
    QTest.mousePress(
        upper_handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        press_point,
    )
    app.processEvents()
    assert layout._splitter_drag_active
    assert _qml_property(upper_handle, "movixWorkspacePressed") == "true"
    assert _qml_property(upper_handle, "movixWorkspaceDragging") == "false"
    assert motion.animation.state() is QAbstractAnimation.State.Stopped
    QTest.mouseMove(upper_handle, press_point, 20)
    app.processEvents()
    assert _qml_property(upper_handle, "movixWorkspacePressed") == "true"
    assert _qml_property(upper_handle, "movixWorkspaceDragging") == "true"
    assert motion.animation.state() is QAbstractAnimation.State.Stopped
    QTest.mouseRelease(
        upper_handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        press_point,
    )
    app.processEvents()
    assert not layout._splitter_drag_active
    assert _qml_property(upper_handle, "movixWorkspacePressed") == "false"
    assert _qml_property(upper_handle, "movixWorkspaceDragging") == "false"
    assert motion.animation.state() is QAbstractAnimation.State.Stopped
    _dispose_window(window, app)


@pytest.mark.parametrize(
    ("effects_enabled", "expected_duration"),
    ((True, 140), (False, 0)),
    ids=("enabled", "disabled"),
)
def test_workspace_dock_opacity_motion_keeps_semantics_immediate(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
    effects_enabled: bool,
    expected_duration: int,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation
    from PySide6.QtWidgets import QGraphicsOpacityEffect
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(isEffectEnabled=lambda _effect: effects_enabled),
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "dock-motion.movix", "Dock Motion")
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    before_preferences = _workspace_layout_preferences_scope.read()
    export_effect = runtime.export_panel.graphicsEffect()
    program_effect = runtime.program_settings_panel.graphicsEffect()
    assert isinstance(export_effect, QGraphicsOpacityEffect)
    assert isinstance(program_effect, QGraphicsOpacityEffect)
    assert export_effect.opacity() == pytest.approx(1.0)
    assert program_effect.opacity() == pytest.approx(1.0)

    semantic_snapshots: list[tuple[QWidget, bool, bool]] = []
    start_motion = layout._start_dock_motion

    def capture_semantics(panel: QWidget) -> None:
        semantic_snapshots.append(
            (
                layout.panel_stack.currentWidget(),
                panel.isVisible(),
                panel.isEnabled(),
            )
        )
        start_motion(panel)

    monkeypatch.setattr(layout, "_start_dock_motion", capture_semantics)
    opened = window._open_export_panel()
    assert opened is not None
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    assert runtime.export_panel.isVisible()
    assert runtime.export_panel.isEnabled()
    assert runtime.program_settings_panel.isHidden()
    assert window._actions["export"].isChecked()
    assert semantic_snapshots == [
        (runtime.export_panel, True, True)
    ]
    export_motion = layout._dock_motion[runtime.export_panel]
    assert export_motion.animation.duration() == expected_duration
    if effects_enabled:
        assert export_motion.animation.state() is (
            QAbstractAnimation.State.Running
        )
    else:
        assert export_motion.animation.state() is (
            QAbstractAnimation.State.Stopped
        )
        assert export_motion.effect.opacity() == pytest.approx(1.0)

    app.processEvents()
    closed = window._open_export_panel()
    assert closed is not None
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert runtime.program_settings_panel.isVisible()
    assert runtime.program_settings_panel.isEnabled()
    assert runtime.export_panel.isHidden()
    assert not window._actions["export"].isChecked()
    assert semantic_snapshots[-1] == (
        runtime.program_settings_panel,
        True,
        True,
    )
    program_motion = layout._dock_motion[runtime.program_settings_panel]
    assert export_motion.animation.state() is QAbstractAnimation.State.Stopped
    assert export_motion.effect.opacity() == pytest.approx(1.0)
    assert program_motion.animation.duration() == expected_duration
    if effects_enabled:
        assert program_motion.animation.state() is (
            QAbstractAnimation.State.Running
        )
    else:
        assert program_motion.animation.state() is (
            QAbstractAnimation.State.Stopped
        )
        assert program_motion.effect.opacity() == pytest.approx(1.0)
    assert _workspace_layout_preferences_scope.read() == before_preferences
    _dispose_window(window, app)


def test_workspace_dock_opacity_motion_stops_on_generic_workspace_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QAbstractAnimation, Qt
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt._workspace_layout as workspace_layout_module

    monkeypatch.setattr(
        workspace_layout_module,
        "QApplication",
        SimpleNamespace(isEffectEnabled=lambda _effect: True),
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "dock-cleanup.movix", "Cleanup")
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    assert window._open_export_panel() is not None
    motion = layout._dock_motion[runtime.export_panel]
    assert motion.animation.state() is QAbstractAnimation.State.Running
    assert motion.effect.opacity() < 1.0

    layout._stop_and_reset_handle_motion()

    assert motion.animation.state() is QAbstractAnimation.State.Stopped
    assert motion.effect.opacity() == pytest.approx(1.0)
    _dispose_window(window, app)
























def test_workspace_dock_switches_panels_without_tabs_and_restores_collapse(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtWidgets import QTabBar
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_024, 680)
    _new_named_project(window, tmp_path / "dock-switch.movix", "Dock")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    assert not layout.is_dock_collapsed
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert layout.dock_title.text() == "Properties"
    assert not runtime.program_settings_panel.isHidden()
    assert runtime.export_panel.isHidden()
    assert not runtime.page.findChildren(QTabBar)

    opened = window._open_export_panel()
    app.processEvents()
    assert opened is not None
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    assert layout.dock_title.text() == "Export"
    assert runtime.export_panel.isVisible()
    assert runtime.program_settings_panel.isHidden()
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed
    assert layout._layout_sizes()[3] == layout._AI_RAIL_WIDTH

    window._actions["export"].trigger()
    app.processEvents()
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert layout.dock_title.text() == "Properties"
    assert runtime.export_panel.isHidden()
    assert not runtime.program_settings_panel.isHidden()
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed
    assert not window._actions["export"].isChecked()
    _dispose_window(window, app)


@pytest.mark.parametrize(
    ("width", "height", "ai_mode", "manual_dock"),
    (
        (1_440, 820, "rail", False),
        (1_440, 820, "expanded", False),
        (1_024, 680, "rail", False),
        (1_440, 820, "rail", True),
    ),
    ids=("1440-rail", "1440-expanded", "1024-rail", "1440-manual-dock"),
)
def test_export_title_return_button_round_trips_through_existing_action(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    height: int,
    ai_mode: str,
    manual_dock: bool,
) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt.semantic_theme import _load_theme_resources

    _, style_sheet = _load_theme_resources()
    app.setStyleSheet(style_sheet)
    window = WorkspaceWindow()
    window.resize(width, height)
    _new_named_project(
        window,
        tmp_path / f"export-back-{width}-{ai_mode}-{manual_dock}.movix",
        "Export Back",
    )
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    if ai_mode == "expanded":
        layout.expand_ai()
        app.processEvents()
        _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
        assert not layout.is_ai_collapsed
    if manual_dock:
        layout.collapse_dock()
        app.processEvents()
        assert layout.is_dock_collapsed

    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record: object) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    writes.clear()

    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_preferences = _workspace_layout_preferences_scope.read()
    export_action = window._actions["export"]
    action_identity = id(export_action)
    assert _qml_property(export_action, "movixCommandId") == (
        CommandId.EXPORT_OPEN_PANEL.value
    )
    assert layout.export_return_button.defaultAction() is export_action
    assert id(layout.export_return_button.defaultAction()) == action_identity
    assert not export_action.isChecked()
    assert not layout.export_return_button.isChecked()
    assert layout.export_return_button.isHidden()
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert layout.dock_title.text() == "Properties"
    assert runtime.program_settings_panel.isVisible()
    assert runtime.export_panel.isHidden()

    dispatches = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    for _ in range(2):
        opened = window._open_export_panel()
        assert opened is not None
        app.processEvents()
        assert layout.panel_stack.currentWidget() is runtime.export_panel
        assert layout.dock_title.text() == "Export"
        assert runtime.export_panel.isVisible()
        assert runtime.program_settings_panel.isHidden()
        assert layout.export_return_button.isVisible()
        assert layout.export_return_button.isEnabled()
        assert layout.export_return_button.defaultAction() is export_action
        assert layout.export_return_button.toolButtonStyle() is (
            Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        assert layout.export_return_button.arrowType() is Qt.ArrowType.LeftArrow
        assert layout.export_return_button.toolTip() == (
            "Back to Properties"
        )
        assert export_action.isChecked()
        assert layout.export_return_button.isChecked()
        assert not layout.ai_toggle.isEnabled()
        assert layout.is_ai_collapsed
        assert layout._layout_sizes()[3] == layout._AI_RAIL_WIDTH

        title_rect = layout.dock_title.geometry()
        button_rect = layout.export_return_button.geometry()
        assert not title_rect.intersects(button_rect)
        assert title_rect.right() < button_rect.left()
        assert layout.dock_title.fontMetrics().horizontalAdvance(
            layout.dock_title.text()
        ) <= layout.dock_title.width()

        dispatches.clear()
        QTest.mouseClick(
            layout.export_return_button,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            layout.export_return_button.rect().center(),
        )
        app.processEvents()
        assert len(dispatches) == 1
        assert dispatches[0].command_id is CommandId.EXPORT_OPEN_PANEL
        assert dispatches[0].target is not None
        assert layout.panel_stack.currentWidget() is (
            runtime.program_settings_panel
        )
        assert layout.dock_title.text() == "Properties"
        assert runtime.export_panel.isHidden()
        assert runtime.program_settings_panel.isVisible()
        assert layout.export_return_button.isHidden()
        assert layout.ai_toggle.isEnabled()
        assert not export_action.isChecked()
        assert not layout.export_return_button.isChecked()
        assert layout.export_return_button.defaultAction() is export_action
        assert id(layout.export_return_button.defaultAction()) == action_identity
        assert writes == []
        assert layout.is_dock_collapsed is manual_dock
        assert layout.is_ai_collapsed

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is before.state.is_dirty
    assert _workspace_layout_preferences_scope.read() == before_preferences

    if width == 1_440:
        layout.ai_toggle.click()
        app.processEvents()
        _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
        assert layout.ai_toggle.isEnabled()
        assert not layout.is_ai_collapsed
    _dispose_window(window, app)


def test_workspace_splitter_moves_preserve_noncollapsible_minimums(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "splitter-move.movix", "Move")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    root = layout.root_splitter
    root_before = root.sizes()
    root.moveSplitter(root_before[0] + 24, 1)
    root_sizes = root.sizes()
    assert root_sizes != root_before
    assert root_sizes[0] >= 220
    assert root_sizes[1] >= 300

    layout_sizes = layout._layout_sizes()
    layout.workspace_splitter.moveSplitter(
        layout.workspace_splitter.sizes()[0] + 24,
        1,
    )
    media_sizes = layout._layout_sizes()
    assert media_sizes != layout_sizes
    assert media_sizes[0] >= 196
    assert media_sizes[1] >= 480
    assert media_sizes[2] >= 280

    layout.collapse_dock()
    assert layout.is_dock_collapsed
    assert layout._layout_sizes()[0] >= 196
    assert layout._layout_sizes()[1] >= 480
    layout.expand_dock()
    assert not layout.is_dock_collapsed
    assert layout._layout_sizes()[2] >= 280
    _dispose_window(window, app)


@pytest.mark.parametrize(
    ("profile", "move_targets"),
    (
        ("fast", (200,)),
        ("slow", (260, 240, 220, 200)),
        ("multi-step", (320, 260, 200)),
        ("release-only", ()),
    ),
)
@pytest.mark.parametrize("handle_index", (2, 3), ids=("dock", "ai"))
def test_workspace_upper_splitter_hard_stop_is_profile_invariant(
    tmp_path: Path,
    profile: str,
    move_targets: tuple[int, ...],
    handle_index: int,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / f"upper-hard-stop-{handle_index}-{profile}.movix",
        "Upper Hard Stop",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    if handle_index == 2:
        layout._collapse_ai(automatic=False, temporary=True)
    splitter = layout.upper_splitter
    start_sizes = layout._layout_sizes()
    start_width = start_sizes[handle_index]
    move_deltas = tuple(start_width - target for target in move_targets)
    release_delta = start_width - 200
    widget_handle_index = 1 if handle_index == 2 else 2

    live_sizes, final_sizes = _run_splitter_drag(
        splitter,
        widget_handle_index,
        move_deltas,
        release_delta,
        layout=layout,
    )

    for sizes in live_sizes + [final_sizes]:
        assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
        assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
        assert sizes[2] == 0 or sizes[2] >= layout._DOCK_MINIMUM_WIDTH
        assert sizes[3] == layout._AI_RAIL_WIDTH or (
            layout._AI_EXPANDED_MINIMUM_WIDTH
            <= sizes[3]
            <= layout._AI_EXPANDED_MAXIMUM_WIDTH
        )
    assert final_sizes[handle_index] == (
        layout._DOCK_MINIMUM_WIDTH
        if handle_index == 2
        else layout._AI_EXPANDED_MINIMUM_WIDTH
    )
    if handle_index == 2:
        assert [sizes[2] for sizes in live_sizes] == [
            0
            if target < layout._DOCK_MINIMUM_WIDTH / 2
            else max(target, layout._DOCK_MINIMUM_WIDTH)
            for target in move_targets
        ]
    else:
        assert [sizes[3] for sizes in live_sizes] == [
            layout._AI_RAIL_WIDTH
            if target
            < (layout._AI_RAIL_WIDTH + layout._AI_EXPANDED_MINIMUM_WIDTH) / 2
            else max(target, layout._AI_EXPANDED_MINIMUM_WIDTH)
            for target in move_targets
        ]
    _dispose_window(window, app)


@pytest.mark.parametrize(
    "profile",
    ("fast", "slow", "single", "multi-step", "release-only"),
)
def test_workspace_ai_handle_hard_stop_keeps_nonmanual_geometry(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    profile: str,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
    )

    preference = _WorkspaceLayoutPreferenceRecord(
        version=4,
        root_ratio=0.48,
        root_last_visible_ratio=0.48,
        dock_ratio=0.30,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.30,
        ai_ratio=0.17,
        ai_manual_collapsed=False,
        ai_last_visible_ratio=0.17,
        media_ratio=0.20,
    )
    assert _workspace_layout_preferences_scope.write(preference)

    app = _app()
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / f"ai-handle-{profile}.movix",
        "AI Handle",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    splitter = layout.upper_splitter
    start_sizes = layout._layout_sizes()
    assert start_sizes[2] >= layout._DOCK_MINIMUM_WIDTH
    assert start_sizes[3] == layout._AI_EXPANDED_MAXIMUM_WIDTH
    assert not layout._manual_dock_collapsed
    before_preferences = _workspace_layout_preferences_scope.read()
    assert before_preferences == preference

    if profile == "fast":
        move_deltas = (-400,)
        release_delta = -400
    elif profile == "slow":
        move_deltas = (-120, -280, -400)
        release_delta = 0
    elif profile == "single":
        move_deltas = (-400,)
        release_delta = 0
    elif profile == "multi-step":
        move_deltas = (-120, -280, -400, -480, 0)
        release_delta = 0
    else:
        move_deltas = ()
        release_delta = -400

    live_sizes, final_sizes = _run_splitter_drag(
        splitter,
        2,
        move_deltas,
        release_delta,
        layout=layout,
    )

    for sizes in live_sizes + [final_sizes]:
        assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
        assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
        assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH
        assert sizes[3] == start_sizes[3]
    assert not layout.is_dock_collapsed
    assert live_sizes == [start_sizes] * len(move_deltas)
    assert final_sizes == start_sizes

    after_preferences = _workspace_layout_preferences_scope.read()
    assert after_preferences is not None
    assert before_preferences is not None
    assert after_preferences == before_preferences
    _dispose_window(window, app)


@pytest.mark.parametrize(
    ("profile", "move_deltas", "release_delta"),
    (
        ("fast", (700,), 700),
        ("slow", (240, 520, 900), 900),
        ("multi-step", (160, 360, 720, 1_200), 1_200),
        ("release-only", (), 900),
    ),
)
@pytest.mark.parametrize("direction", (-1, 1), ids=("left", "right"))
def test_workspace_ai_handle_1024_rail_hard_stop_preserves_press_geometry(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
    direction: int,
    profile: str,
    move_deltas: tuple[int, ...],
    release_delta: int,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record: object) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    app = _app()
    window = WorkspaceWindow()
    window.resize(1_024, 680)
    _new_named_project(
        window,
        tmp_path / f"ai-rail-hard-stop-{direction}-{profile}.movix",
        "AI Rail Hard Stop",
    )
    window.show()
    app.processEvents()
    writes.clear()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    splitter = layout.upper_splitter
    start = _upper_ai_geometry_snapshot(layout)
    start_sizes = start[0]
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed
    assert start_sizes[2] >= layout._DOCK_MINIMUM_WIDTH
    assert start_sizes[3] == layout._AI_RAIL_WIDTH
    assert (
        sum(start_sizes)
        - start_sizes[0]
        - start_sizes[1]
        - layout._DOCK_MINIMUM_WIDTH
        < layout._AI_EXPANDED_MINIMUM_WIDTH
    )

    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_preferences = _workspace_layout_preferences_scope.read()

    directed_moves = tuple(direction * delta for delta in move_deltas)
    directed_release = direction * release_delta
    live_geometry, release_geometry = _run_ai_drag_with_geometry(
        layout,
        directed_moves,
        directed_release,
    )

    for observed in [*live_geometry, release_geometry]:
        assert observed[0] == start[0]
        assert observed[1] == start[1]
        assert observed[2:] == start[2:]
    assert live_geometry == [start] * len(move_deltas)
    assert release_geometry == start
    assert writes == []
    assert _workspace_layout_preferences_scope.read() == before_preferences

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is before.state.is_dirty
    _dispose_window(window, app)


def test_workspace_ai_handle_freezes_program_and_moves_only_adjacent_boundary(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record: object) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    app = _app()
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / "ai-adjacent-boundary.movix",
        "AI Adjacent Boundary",
    )
    window.show()
    app.processEvents()
    writes.clear()

    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    available = layout._available_upper_width()
    dock_width = 700
    initial_ai_width = layout._AI_EXPANDED_MINIMUM_WIDTH + 10
    media_width = layout._media_width_for_panes(
        available,
        dock_width=dock_width,
        ai_width=initial_ai_width,
    )
    assert media_width is not None
    program_width = available - media_width - dock_width - initial_ai_width
    assert program_width >= layout._PROGRAM_MINIMUM_WIDTH
    layout._set_layout_sizes(
        [media_width, program_width, dock_width, initial_ai_width],
    )
    app.processEvents()

    start = _upper_ai_geometry_snapshot(layout)
    start_sizes = start[0]
    assert not layout._manual_dock_collapsed
    assert start_sizes[3] == initial_ai_width
    targets = (
        layout._AI_EXPANDED_MINIMUM_WIDTH,
        layout._AI_EXPANDED_MAXIMUM_WIDTH,
        400,
        initial_ai_width,
    )
    move_deltas = tuple(initial_ai_width - target for target in targets)
    live_geometry, release_geometry = _run_ai_drag_with_geometry(
        layout,
        move_deltas,
        0,
    )

    expected_ai_widths = (
        layout._AI_EXPANDED_MINIMUM_WIDTH,
        layout._AI_EXPANDED_MAXIMUM_WIDTH,
        layout._AI_EXPANDED_MAXIMUM_WIDTH,
        initial_ai_width,
    )
    assert len(live_geometry) == len(expected_ai_widths)
    for observed, expected_ai_width in zip(
        live_geometry,
        expected_ai_widths,
        strict=True,
    ):
        sizes = observed[0]
        expected_dock_width = (
            start_sizes[2] + start_sizes[3] - expected_ai_width
        )
        assert sizes[0] == start_sizes[0]
        assert sizes[1] == start_sizes[1]
        assert sizes[2] == expected_dock_width
        assert sizes[3] == expected_ai_width
        assert observed[1] == start[1]
        assert observed[2] == start[2]
        assert observed[3] == expected_dock_width
        assert observed[4] == observed[2] + observed[3]
        assert observed[5] == start[5] + sizes[2] - start_sizes[2]

    assert live_geometry[0][4] != start[4]
    assert live_geometry[1][4] != start[4]
    assert live_geometry[2] == live_geometry[1]
    assert live_geometry[3] == start
    assert release_geometry == start
    assert writes == []
    assert _workspace_layout_preferences_scope.read() is None
    _dispose_window(window, app)


@pytest.mark.parametrize("direction", (-1, 1), ids=("left", "right"))
def test_manual_collapsed_dock_stays_zero_during_ai_drag(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    direction: int,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    app = _app()
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / f"ai-manual-dock-{direction}.movix",
        "AI Manual Dock",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    layout.collapse_dock()
    app.processEvents()
    before_preferences = _workspace_layout_preferences_scope.read()
    assert before_preferences is not None
    assert before_preferences.dock_manual_collapsed
    assert layout.is_dock_collapsed

    move_deltas = tuple(direction * delta for delta in (160, 400, 800))
    live_geometry, release_geometry = _run_ai_drag_with_geometry(
        layout,
        move_deltas,
        move_deltas[-1],
    )

    for observed in [*live_geometry, release_geometry]:
        assert observed[0][2] == 0
        assert observed[3] == 0
        assert observed[4] == observed[2]
    assert layout._manual_dock_collapsed
    after_preferences = _workspace_layout_preferences_scope.read()
    assert after_preferences is not None
    assert after_preferences.dock_manual_collapsed
    _dispose_window(window, app)


@pytest.mark.parametrize("handle_index", (2, 3), ids=("dock", "ai"))
def test_workspace_upper_splitter_hard_stop_returns_to_pointer_tracking(
    tmp_path: Path,
    handle_index: int,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / f"upper-hard-stop-return-{handle_index}.movix",
        "Upper Return",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    if handle_index == 2:
        layout._collapse_ai(automatic=False, temporary=True)
    splitter = layout.upper_splitter
    start_width = layout._layout_sizes()[handle_index]
    return_width = 400 if handle_index == 2 else 300
    targets = (200, 100, 50, return_width)
    deltas = tuple(start_width - target for target in targets)
    widget_handle_index = 1 if handle_index == 2 else 2
    live_sizes, final_sizes = _run_splitter_drag(
        splitter,
        widget_handle_index,
        deltas,
        deltas[-1],
        layout=layout,
    )

    assert len(live_sizes) == len(targets)
    if handle_index == 2:
        assert [sizes[2] for sizes in live_sizes] == [
            layout._DOCK_MINIMUM_WIDTH,
            0,
            0,
            return_width,
        ]
        assert final_sizes[2] == return_width
    else:
        assert [sizes[3] for sizes in live_sizes] == [
            layout._AI_EXPANDED_MINIMUM_WIDTH,
            layout._AI_RAIL_WIDTH,
            layout._AI_RAIL_WIDTH,
            return_width,
        ]
        assert final_sizes[3] == return_width
    _dispose_window(window, app)


def test_workspace_root_splitter_hard_stop_is_live_and_release_only(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "root-hard-stop.movix", "Root")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    splitter = layout.root_splitter
    available = sum(splitter.sizes())
    upper_minimum = max(
        layout._UPPER_MINIMUM_HEIGHT,
        splitter.widget(0).minimumHeight(),
        splitter.widget(0).minimumSizeHint().height(),
    )
    timeline_minimum = max(
        layout._TIMELINE_MINIMUM_HEIGHT,
        splitter.widget(1).minimumHeight(),
        splitter.widget(1).minimumSizeHint().height(),
    )
    start_upper = splitter.sizes()[0]
    minimum_delta = upper_minimum - start_upper
    maximum_delta = available - timeline_minimum - start_upper

    live_sizes, final_sizes = _run_splitter_drag(
        splitter,
        1,
        (minimum_delta, maximum_delta),
        maximum_delta,
    )

    assert [sizes[0] for sizes in live_sizes] == [
        upper_minimum,
        available - timeline_minimum,
    ]
    assert [sizes[1] for sizes in live_sizes] == [
        available - upper_minimum,
        timeline_minimum,
    ]
    assert final_sizes == live_sizes[-1]

    start_upper = splitter.sizes()[0]
    release_only_delta = (
        upper_minimum - start_upper - 10_000
    )
    _, release_only_sizes = _run_splitter_drag(
        splitter,
        1,
        (),
        release_only_delta,
    )
    assert release_only_sizes[0] == upper_minimum
    assert release_only_sizes[1] == (
        available - upper_minimum
    )
    _dispose_window(window, app)


def test_workspace_splitter_hard_stop_boundary_release_is_noop(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record: object) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "hard-stop-no-op.movix", "No-op")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()

    layout.collapse_dock()
    writes.clear()
    start_sizes = tuple(layout._layout_sizes())
    live_sizes, final_sizes = _run_splitter_drag(
        layout.upper_splitter,
        1,
        (200,),
        200,
        layout=layout,
    )

    assert live_sizes == [start_sizes]
    assert final_sizes == start_sizes
    assert writes == []
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(before.project)
    )
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is before.state.is_dirty
    _dispose_window(window, app)


def test_media_drag_noop_does_not_write_or_change_project_state(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtWidgets import QWidget
    from movix.ui.qt import WorkspaceWindow

    writes: list[object] = []

    def record_write(record: object) -> bool:
        writes.append(record)
        return True

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "media-no-op.movix", "Media")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    start_sizes = tuple(layout._layout_sizes())
    before_preferences = _workspace_layout_preferences_scope.read()
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()

    live_sizes, final_sizes = _run_splitter_drag(
        layout.workspace_splitter,
        1,
        (0,),
        0,
        layout=layout,
    )

    assert live_sizes == [start_sizes]
    assert final_sizes == start_sizes
    assert QWidget.mouseGrabber() is not layout.workspace_splitter.handle(1)
    assert writes == []
    assert _workspace_layout_preferences_scope.read() == before_preferences
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(before.project)
    )
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is before.state.is_dirty
    _dispose_window(window, app)


def test_media_drag_write_failure_preserves_previous_ratio(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
    )

    previous = _WorkspaceLayoutPreferenceRecord(
        version=4,
        root_ratio=0.48,
        root_last_visible_ratio=0.48,
        dock_ratio=0.30,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.30,
        ai_ratio=0.16,
        ai_manual_collapsed=False,
        ai_last_visible_ratio=0.16,
        media_ratio=0.24,
    )
    assert _workspace_layout_preferences_scope.write(previous)
    writes: list[object] = []

    def fail_write(record: object) -> bool:
        writes.append(record)
        return False

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        fail_write,
    )
    app = _app()
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "media-write-failure.movix", "Media")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    start_sizes = tuple(layout._layout_sizes())

    _drag_media_to_width(layout, start_sizes[0] + 80)

    assert tuple(layout._layout_sizes()) != start_sizes
    assert len(writes) == 1
    assert layout._media_ratio == previous.media_ratio
    assert _workspace_layout_preferences_scope.read() == previous
    _dispose_window(window, app)


def test_media_drag_close_cancels_without_persisting_ratio(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow

    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record: object) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "media-close.movix", "Media")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    handle = layout.workspace_splitter.handle(1)
    start = handle.rect().center()
    moved = start + QPoint(60, 0)
    confirmed = tuple(layout._layout_sizes())
    before_preferences = _workspace_layout_preferences_scope.read()

    QTest.mousePress(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start,
    )
    QTest.mouseMove(handle, moved)
    app.processEvents()
    assert tuple(layout._layout_sizes()) != confirmed

    window.close()
    app.processEvents()

    assert not layout._splitter_drag_active
    assert writes == []
    assert _workspace_layout_preferences_scope.read() == before_preferences
    _dispose_window(window, app)


@pytest.mark.parametrize(
    "splitter_kind",
    ("root", "media", "dock", "ai"),
)
@pytest.mark.parametrize(
    "cancel_kind",
    ("escape", "owner-stop"),
)
def test_workspace_splitter_cancel_blocks_late_qt_drag_and_allows_fresh_drag(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
    splitter_kind: str,
    cancel_kind: str,
) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget
    from movix.ui.qt import WorkspaceWindow

    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record: object) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / f"splitter-cancel-{splitter_kind}.movix",
        "Cancel",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    splitter, index, delta = _workspace_splitter_case(
        layout,
        splitter_kind,
    )
    handle, start, moved = _splitter_handle_points(
        splitter,
        index,
        delta,
    )
    confirmed = tuple(splitter.sizes())
    before_preferences = _workspace_layout_preferences_scope.read()
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)

    QTest.mousePress(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start,
    )
    QTest.mouseMove(handle, moved)
    app.processEvents()
    assert tuple(splitter.sizes()) != confirmed
    assert layout._splitter_drag_active is True
    assert layout._splitter_drag_handle is handle

    if cancel_kind == "escape":
        QTest.keyClick(window, Qt.Key.Key_Escape)
    else:
        window._stop_workspace_layout_motion()
    app.processEvents()

    assert tuple(splitter.sizes()) == confirmed
    assert layout._splitter_drag_active is False
    _, _, late = _splitter_handle_points(
        splitter,
        index,
        delta * 2,
    )
    QTest.mouseMove(handle, late)
    app.processEvents()
    assert tuple(splitter.sizes()) == confirmed
    QTest.mouseRelease(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        late,
    )
    app.processEvents()

    assert tuple(splitter.sizes()) == confirmed
    assert writes == []
    assert _workspace_layout_preferences_scope.read() == before_preferences
    after_cancel = session.observe()
    assert create_project_semantic_snapshot(after_cancel.project) == (
        before_project
    )
    assert after_cancel.editing.history == before.editing.history
    assert after_cancel.state.project_revision == before.state.project_revision
    assert after_cancel.state.is_dirty is before.state.is_dirty

    _, fresh_sizes = _run_splitter_drag(
        splitter,
        index,
        (delta,),
        delta,
    )
    assert fresh_sizes != confirmed
    assert len(writes) == 1
    after_fresh = session.observe()
    assert create_project_semantic_snapshot(after_fresh.project) == (
        before_project
    )
    assert after_fresh.editing.history == before.editing.history
    assert after_fresh.state.project_revision == before.state.project_revision
    assert after_fresh.state.is_dirty is before.state.is_dirty
    _dispose_window(window, app)


@pytest.mark.parametrize(
    "splitter_kind",
    ("root", "media", "dock", "ai"),
)
def test_workspace_splitter_resize_cancel_blocks_late_qt_drag(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
    monkeypatch: pytest.MonkeyPatch,
    splitter_kind: str,
) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget
    from movix.ui.qt import WorkspaceWindow

    writes: list[object] = []
    write = _workspace_layout_preferences_scope.write

    def record_write(record: object) -> bool:
        writes.append(record)
        return write(record)

    monkeypatch.setattr(
        _workspace_layout_preferences_scope,
        "write",
        record_write,
    )
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / f"splitter-resize-{splitter_kind}.movix",
        "Resize",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    splitter, index, delta = _workspace_splitter_case(
        layout,
        splitter_kind,
    )
    if splitter_kind == "dock":
        layout.collapse_ai()
        _spin_qt_events(layout._AI_MOTION_DURATION_MS + 30)
        writes.clear()
    handle, start, moved = _splitter_handle_points(
        splitter,
        index,
        delta,
    )
    confirmed = tuple(splitter.sizes())
    before_preferences = _workspace_layout_preferences_scope.read()
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)

    QTest.mousePress(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        start,
    )
    QTest.mouseMove(handle, moved)
    app.processEvents()
    assert tuple(splitter.sizes()) != confirmed
    assert layout._splitter_drag_active is True
    assert layout._splitter_drag_handle is handle

    if splitter_kind == "root":
        window.resize(window.width() - 40, window.height())
    else:
        window.resize(window.width(), window.height() - 40)
    app.processEvents()

    assert tuple(splitter.sizes()) == confirmed
    assert layout._splitter_drag_active is False
    _, _, late = _splitter_handle_points(
        splitter,
        index,
        delta * 2,
    )
    QTest.mouseMove(handle, late)
    QTest.mouseRelease(
        handle,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        late,
    )
    app.processEvents()

    assert tuple(splitter.sizes()) == confirmed
    assert writes == []
    assert _workspace_layout_preferences_scope.read() == before_preferences
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty is before.state.is_dirty
    _dispose_window(window, app)


@pytest.mark.parametrize(
    "width",
    (1_024, 1_920),
    ids=("compact", "wide"),
)
def test_export_close_restores_dock_state_without_size_class_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(width, 680 if width < 1_600 else 1_080)
    _new_named_project(
        window,
        tmp_path / f"export-same-class-{width}.movix",
        "Same Class",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    assert not layout.is_dock_collapsed

    dispatches: list[WorkspaceCommandInvocation] = []
    dispatch = window._command_router.dispatch

    def capture(
        invocation: WorkspaceCommandInvocation,
    ) -> WorkspaceCommandResult:
        dispatches.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    opened = window._open_export_panel()
    app.processEvents()
    assert opened is not None
    assert len(dispatches) == 1
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed

    dispatches.clear()
    window.resize(width - 16, 680 if width < 1_600 else 1_080)
    app.processEvents()
    assert dispatches == []
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed

    window._actions["export"].trigger()
    app.processEvents()
    assert len(dispatches) == 1
    assert dispatches[0].command_id is CommandId.EXPORT_OPEN_PANEL
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed is (width < 1_600)
    _dispose_window(window, app)


@pytest.mark.parametrize(
    ("start_width", "target_width"),
    ((1_920, 1_024), (1_024, 1_920)),
    ids=("wide-to-compact", "compact-to-wide"),
)
def test_export_close_restores_current_size_class_after_resize(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    start_width: int,
    target_width: int,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(start_width, 680 if start_width < 1_600 else 1_080)
    _new_named_project(
        window,
        tmp_path / f"export-cross-class-{start_width}-{target_width}.movix",
        "Cross Class",
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    assert not layout.is_dock_collapsed

    dispatches: list[WorkspaceCommandInvocation] = []
    dispatch = window._command_router.dispatch

    def capture(
        invocation: WorkspaceCommandInvocation,
    ) -> WorkspaceCommandResult:
        dispatches.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    opened = window._open_export_panel()
    app.processEvents()
    assert opened is not None
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed

    dispatches.clear()
    window.resize(target_width, 680 if target_width < 1_600 else 1_080)
    app.processEvents()
    assert dispatches == []
    assert layout.panel_stack.currentWidget() is runtime.export_panel
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed

    window._actions["export"].trigger()
    app.processEvents()
    assert len(dispatches) == 1
    assert dispatches[0].command_id is CommandId.EXPORT_OPEN_PANEL
    assert layout.panel_stack.currentWidget() is runtime.program_settings_panel
    assert not layout.is_dock_collapsed
    assert layout.is_ai_collapsed is (target_width < 1_600)
    _dispose_window(window, app)


def test_workspace_layout_preferences_restore_across_tabs_and_reopen(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "preference-a.movix", "A")
    window.show()
    app.processEvents()
    runtime_a = window._current_runtime()
    assert runtime_a is not None
    layout_a = runtime_a.workspace_layout

    _drag_splitter_handle(layout_a.root_splitter, 24)
    _drag_media_to_width(layout_a, layout_a._layout_sizes()[0] + 48)
    _drag_dock_to_width(layout_a, layout_a._layout_sizes()[2] + 24)
    saved = _workspace_layout_preferences_scope.read()
    assert saved is not None
    media_sizes = layout_a._layout_sizes()
    assert saved.media_ratio == pytest.approx(
        media_sizes[0] / sum(media_sizes),
        abs=1e-6,
    )

    window.new_project((tmp_path / "preference-b.movix").resolve())
    app.processEvents()
    runtime_b = window._current_runtime()
    assert runtime_b is not None
    assert runtime_b.workspace_layout.root_splitter.sizes()[0] / sum(
        runtime_b.workspace_layout.root_splitter.sizes()
    ) == pytest.approx(saved.root_ratio, abs=0.02)
    assert runtime_b.workspace_layout._layout_sizes()[2] / sum(
        runtime_b.workspace_layout._layout_sizes()
    ) == pytest.approx(saved.dock_ratio, abs=0.02)
    assert runtime_b.workspace_layout._layout_sizes()[0] / sum(
        runtime_b.workspace_layout._layout_sizes()
    ) == pytest.approx(saved.media_ratio, abs=0.02)
    assert _workspace_layout_preferences_scope._settings.allKeys() == [
        "workspace/layout_preferences"
    ]
    _dispose_window(window, app)

    reopened = WorkspaceWindow()
    reopened.resize(1_920, 1_080)
    _new_named_project(reopened, tmp_path / "preference-reopen.movix", "Reopen")
    reopened.show()
    app.processEvents()
    runtime_reopened = reopened._current_runtime()
    assert runtime_reopened is not None
    root_sizes = runtime_reopened.workspace_layout.root_splitter.sizes()
    dock_sizes = runtime_reopened.workspace_layout._layout_sizes()
    assert root_sizes[0] / sum(root_sizes) == pytest.approx(
        saved.root_ratio,
        abs=0.02,
    )
    assert dock_sizes[2] / sum(dock_sizes) == pytest.approx(
        saved.dock_ratio,
        abs=0.02,
    )
    assert dock_sizes[0] / sum(dock_sizes) == pytest.approx(
        saved.media_ratio,
        abs=0.02,
    )
    _dispose_window(reopened, app)


def test_manual_collapse_is_not_created_by_size_class_resize(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "collapse-state.movix", "Collapse")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    layout.expand_dock()
    expanded = _workspace_layout_preferences_scope.read()
    assert expanded is not None
    assert not expanded.dock_manual_collapsed

    window.resize(1_024, 680)
    app.processEvents()
    assert not layout.is_dock_collapsed
    assert _workspace_layout_preferences_scope.read() == expanded

    window.resize(1_920, 1_080)
    app.processEvents()
    assert not layout.is_dock_collapsed

    layout.collapse_dock()
    manually_collapsed = _workspace_layout_preferences_scope.read()
    assert manually_collapsed is not None
    assert manually_collapsed.dock_manual_collapsed
    window.resize(1_024, 680)
    app.processEvents()
    window.resize(1_920, 1_080)
    app.processEvents()
    assert layout.is_dock_collapsed
    assert _workspace_layout_preferences_scope.read() == manually_collapsed

    layout.expand_dock()
    restored = _workspace_layout_preferences_scope.read()
    assert restored is not None
    assert not restored.dock_manual_collapsed
    assert not layout.is_dock_collapsed
    _dispose_window(window, app)


def test_last_visible_dock_ratio_restores_after_manual_collapse(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "last-visible.movix", "Last Visible")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    _drag_dock_to_width(layout, layout._layout_sizes()[2] + 80)
    saved = _workspace_layout_preferences_scope.read()
    assert saved is not None
    assert saved.dock_last_visible_ratio == pytest.approx(saved.dock_ratio)

    layout.collapse_dock()
    assert layout.is_dock_collapsed
    layout.expand_dock()
    restored_sizes = layout._layout_sizes()
    assert restored_sizes[2] / sum(restored_sizes) == pytest.approx(
        saved.dock_last_visible_ratio,
        abs=0.02,
    )
    _dispose_window(window, app)


def test_splitter_release_persists_current_ratios(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "release-persist.movix", "Release")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    _drag_splitter_handle(layout.root_splitter, 20)
    _drag_dock_to_width(layout, layout._layout_sizes()[2] + 20)

    saved = _workspace_layout_preferences_scope.read()
    assert saved is not None
    root_sizes = layout.root_splitter.sizes()
    dock_sizes = layout._layout_sizes()
    assert saved.root_ratio == pytest.approx(root_sizes[0] / sum(root_sizes))
    assert saved.dock_ratio == pytest.approx(
        dock_sizes[2] / sum(dock_sizes),
        abs=1e-6,
    )
    assert saved.media_ratio == pytest.approx(0.28)
    _dispose_window(window, app)


def test_real_dock_drag_persists_manual_collapse_and_restore(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "real-dock-drag-a.movix", "A")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout

    _drag_dock_to_width(layout, 360)
    expanded = _workspace_layout_preferences_scope.read()
    assert expanded is not None
    assert not expanded.dock_manual_collapsed
    assert expanded.dock_last_visible_ratio == pytest.approx(
        expanded.dock_ratio,
    )

    _drag_dock_to_width(layout, 0)
    collapsed = _workspace_layout_preferences_scope.read()
    assert collapsed is not None
    assert collapsed.dock_manual_collapsed
    assert collapsed.dock_ratio == expanded.dock_ratio
    assert collapsed.dock_last_visible_ratio == (
        expanded.dock_last_visible_ratio
    )
    assert layout.is_dock_collapsed

    _drag_splitter_handle(layout.root_splitter, 20)
    after_root_drag = _workspace_layout_preferences_scope.read()
    assert after_root_drag is not None
    assert after_root_drag.dock_manual_collapsed
    assert after_root_drag.dock_ratio == collapsed.dock_ratio
    assert after_root_drag.dock_last_visible_ratio == (
        collapsed.dock_last_visible_ratio
    )
    _dispose_window(window, app)

    reopened = WorkspaceWindow()
    reopened.resize(1_920, 1_080)
    _new_named_project(
        reopened,
        tmp_path / "real-dock-drag-b.movix",
        "B",
    )
    reopened.show()
    app.processEvents()
    reopened_runtime = reopened._current_runtime()
    assert reopened_runtime is not None
    reopened_layout = reopened_runtime.workspace_layout
    assert reopened_layout.is_dock_collapsed

    reopened.activateWindow()
    app.processEvents()
    reopened_layout.expand_dock()
    _drag_dock_to_width(reopened_layout, 360)
    restored = _workspace_layout_preferences_scope.read()
    assert restored is not None
    assert not restored.dock_manual_collapsed
    dock_sizes = reopened_layout._layout_sizes()
    assert restored.dock_ratio == pytest.approx(
        dock_sizes[2] / sum(dock_sizes),
        abs=1e-6,
    )
    assert restored.dock_last_visible_ratio == pytest.approx(
        restored.dock_ratio,
    )
    _dispose_window(reopened, app)

    reopened_again = WorkspaceWindow()
    reopened_again.resize(1_920, 1_080)
    _new_named_project(
        reopened_again,
        tmp_path / "real-dock-drag-c.movix",
        "C",
    )
    reopened_again.show()
    app.processEvents()
    final_runtime = reopened_again._current_runtime()
    assert final_runtime is not None
    final_layout = final_runtime.workspace_layout
    final_sizes = final_layout._layout_sizes()
    assert not final_layout.is_dock_collapsed
    assert final_sizes[2] / sum(final_sizes) == pytest.approx(
        restored.dock_ratio,
        abs=0.02,
    )
    assert final_sizes[0] / sum(final_sizes) == pytest.approx(
        restored.media_ratio,
        abs=0.02,
    )
    final_layout._set_layout_sizes(
        [
            final_sizes[0],
            final_sizes[1] + final_sizes[2],
            0,
            final_sizes[3],
        ],
    )
    app.processEvents()
    assert _workspace_layout_preferences_scope.read() == restored
    _dispose_window(reopened_again, app)


def test_layout_preferences_do_not_change_project_state_or_save_result(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(
        window,
        tmp_path / "project-state.movix",
        "Project State",
    )
    window.show()
    app.processEvents()
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    _drag_splitter_handle(layout.root_splitter, 20)
    _drag_dock_to_width(layout, layout._layout_sizes()[2] + 20)
    layout.collapse_dock()
    layout.expand_dock()
    assert window._open_export_panel() is not None
    app.processEvents()
    window._actions["export"].trigger()
    app.processEvents()

    after = session.observe()
    current_tab = window.workspace.observe().tabs[0]
    assert current_tab.project_revision == tab.project_revision
    assert current_tab.is_dirty == tab.is_dirty
    assert after.editing == before.editing
    assert create_project_semantic_snapshot(after.project) == (
        create_project_semantic_snapshot(before.project)
    )
    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    assert not window.workspace.observe().tabs[0].is_dirty
    _dispose_window(window, app)


def test_invalid_or_minimum_conflicting_preferences_use_safe_defaults(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
    )

    invalid_record = _WorkspaceLayoutPreferenceRecord(
        version=4,
        root_ratio=0.9,
        root_last_visible_ratio=0.9,
        dock_ratio=0.9,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.9,
        ai_ratio=0.9,
        ai_manual_collapsed=False,
        ai_last_visible_ratio=0.9,
        media_ratio=0.9,
    )
    assert _workspace_layout_preferences_scope.write(invalid_record)

    app = _app()
    window = WorkspaceWindow()
    window.resize(1_024, 680)
    _new_named_project(window, tmp_path / "minimum-conflict.movix", "Defaults")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    root_sizes = runtime.workspace_layout.root_splitter.sizes()
    assert root_sizes[0] / sum(root_sizes) == pytest.approx(0.48, abs=0.04)
    assert not runtime.workspace_layout.is_dock_collapsed

    window.resize(1_920, 1_080)
    app.processEvents()
    dock_sizes = runtime.workspace_layout._layout_sizes()
    assert dock_sizes[0] >= 196
    assert dock_sizes[1] >= 480
    assert dock_sizes[2] >= 280
    assert dock_sizes[2] / sum(dock_sizes) < 0.8
    _dispose_window(window, app)


def test_export_temporary_geometry_does_not_write_layout_preferences(
    tmp_path: Path,
    _workspace_layout_preferences_scope: _WorkspaceLayoutPreferences,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "export-preference.movix", "Export")
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    layout = runtime.workspace_layout
    layout.expand_dock()
    window.resize(1_024, 680)
    app.processEvents()
    assert not layout.is_dock_collapsed
    before = _workspace_layout_preferences_scope.read()
    assert before is not None

    assert window._open_export_panel() is not None
    app.processEvents()
    temporary_sizes = layout._layout_sizes()
    _drag_dock_to_width(layout, temporary_sizes[2] + 40)
    window._actions["export"].trigger()
    app.processEvents()

    assert _workspace_layout_preferences_scope.read() == before
    assert not layout.is_dock_collapsed
    _dispose_window(window, app)


def test_product_export_runtime_uses_router_program_canvas_and_global_slot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    window = WorkspaceWindow()
    backends: dict[str, FakeExportBackend] = {}

    def runtime_factory(**kwargs):
        backend = FakeExportBackend(auto_complete=False)
        backends[kwargs["tab_id"]] = backend
        return _WorkspaceExportRuntime(
            **kwargs,
            backend=backend,
            poll_interval_ms=5,
        )

    window._export_runtime_factory = runtime_factory
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
    )
    paths = []
    for name in ("A", "B"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"{name}.movix",
            project_id=f"project-{name.lower()}",
            sequence_id=f"sequence-{name.lower()}",
            program_settings=settings,
        )
        paths.append(path)
        opened = window.open_project(path)
        assert opened is not None and opened.status.value == "committed"

    state = window.workspace.observe()
    tab_a, tab_b = state.tabs
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_a.tab_id].page)
    target = (tmp_path / "program-a.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)

    panel_result = window._open_export_panel()
    assert panel_result is not None and panel_result.status.value == "effect_required"
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    assert not runtime_a.export_panel.isHidden()
    # The delivery surface keeps the purpose/preset selector in the panel.
    assert not runtime_a.export_panel._preset.isHidden()
    runtime_a.export_panel._start.click()
    job_id = backends[tab_a.tab_id].wait_until_running()
    runtime_a.export_runtime.pump()

    request = backends[tab_a.tab_id].requests[0]
    assert (request.plan.preset.video.width, request.plan.preset.video.height) == (
        1_080,
        1_920,
    )
    assert request.plan.preset.video.frame_rate == FrameRate(25)
    assert window.workspace.observe().export_slot.tab_id == tab_a.tab_id
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab_b.tab_id].page)
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    # Another tab owns the single active export, but a delivery start freezes
    # and queues, so the command entry stays available.
    assert runtime_b.export_panel._start.isEnabled()

    backends[tab_a.tab_id].complete(job_id)
    _wait_until(lambda: window.workspace.observe().export_slot.tab_id is None)
    assert runtime_b.export_panel._start.isEnabled()
    _dispose_window(window, app)


def test_export_action_hide_reopen_preserves_exact_active_job_slot_and_tab_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.app import (
        CommandId,
        CommandResultStatus,
        CommandShellEffectKind,
        WorkspaceCommandInvocation,
    )
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import ExportStatus, FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    class _RecordingExportBackend(FakeExportBackend):
        def __init__(self) -> None:
            super().__init__(auto_complete=False)
            self.cancel_calls: list[str] = []

        def cancel(self, job_id: str) -> None:
            self.cancel_calls.append(job_id)
            super().cancel(job_id)

    window = WorkspaceWindow()
    backends: dict[str, _RecordingExportBackend] = {}

    def runtime_factory(**kwargs):
        backend = _RecordingExportBackend()
        backends[kwargs["tab_id"]] = backend
        return _WorkspaceExportRuntime(
            **kwargs,
            backend=backend,
            poll_interval_ms=5,
        )

    window._export_runtime_factory = runtime_factory
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    for name in ("A", "B"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"panel-{name}.movix",
            project_id=f"panel-project-{name.lower()}",
            sequence_id=f"panel-sequence-{name.lower()}",
            program_settings=settings,
        )
        opened = window.open_project(path)
        assert opened is not None and opened.status.value == "committed"

    window.show()
    app.processEvents()
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    export_a = runtime_a.export_runtime
    export_b = runtime_b.export_runtime
    assert export_a is not None and export_b is not None
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()

    panel_results = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        result = dispatch(invocation)
        if invocation.command_id.value == "export.open_panel":
            panel_results.append(result)
        return result

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    panel_effect_calls = 0
    apply_panel = window._effect_executor._panel_callback

    def record_panel_effect(effect):
        nonlocal panel_effect_calls
        panel_effect_calls += 1
        return apply_panel(effect)

    window._effect_executor._panel_callback = record_panel_effect
    action = window._actions["export"]
    action.trigger()
    app.processEvents()
    assert not runtime_a.export_panel.isHidden()
    assert action.isChecked()

    target = (tmp_path / "active-panel-a.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    runtime_a.export_panel._start.click()
    backend_a = backends[tab_a.tab_id]
    job_id = backend_a.wait_until_running()
    export_a.pump()
    request = backend_a.requests[0]
    lease_id = export_a._lease_id
    slot = window.workspace.observe().export_slot
    assert lease_id is not None
    assert slot.tab_id == tab_a.tab_id
    assert slot.job_id == job_id

    first_video = max(1, request.plan.video_frame_count // 4)
    first_audio = (
        max(1, request.plan.audio_frame_count // 4)
        if request.plan.has_audio_stream
        else 0
    )
    backend_a.emit_progress(
        job_id,
        completed_video_frames=first_video,
        completed_audio_frames=first_audio,
    )
    export_a.pump()
    first_progress = runtime_a.export_panel.progress_value

    QTest.mouseClick(
        runtime_a.workspace_layout.export_return_button,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        runtime_a.workspace_layout.export_return_button.rect().center(),
    )
    app.processEvents()
    assert len(panel_results) == 2
    assert runtime_a.export_panel.isHidden()
    assert not action.isChecked()
    assert export_a.coordinator.state.job_id == job_id
    assert export_a._lease_id == lease_id
    assert window.workspace.observe().export_slot == slot
    assert len(backend_a.requests) == 1
    assert backend_a.cancel_calls == []

    second_video = max(first_video + 1, request.plan.video_frame_count // 2)
    second_audio = (
        max(first_audio + 1, request.plan.audio_frame_count // 2)
        if request.plan.has_audio_stream
        else 0
    )
    backend_a.emit_progress(
        job_id,
        completed_video_frames=second_video,
        completed_audio_frames=second_audio,
    )
    export_a.pump()
    action.trigger()
    app.processEvents()
    assert not runtime_a.export_panel.isHidden()
    assert action.isChecked()
    assert (
        runtime_a.export_panel.status_text
        == "Exporting the frozen program version…"
    )
    assert runtime_a.export_panel.target_path == str(target)
    # The frozen-task label is user-visible static copy: it follows the single
    # Qt catalogue instead of a hard-coded Chinese literal.
    assert "Frozen task:" in runtime_a.export_panel._job_canvas.text()
    assert export_a.coordinator.state.job_id == job_id
    assert runtime_a.export_panel.progress_value > first_progress
    assert len(backend_a.requests) == 1
    assert backend_a.cancel_calls == []

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    assert runtime_b.export_panel.isHidden()
    assert not action.isChecked()
    assert export_b.coordinator.state.status is ExportStatus.IDLE
    action.trigger()
    app.processEvents()
    assert not runtime_b.export_panel.isHidden()
    assert action.isChecked()
    assert not runtime_a.export_panel.isHidden()
    assert runtime_b.export_panel.status_text == "No export started"
    assert runtime_b.export_panel.target_path == ""
    assert runtime_b.export_panel._start.isEnabled()
    assert window.workspace.observe().export_slot == slot

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    assert action.isChecked()
    assert export_a.coordinator.state.job_id == job_id
    backend_a.complete(job_id)
    _wait_until(lambda: window.workspace.observe().export_slot.tab_id is None)
    assert export_a.coordinator.receipt is not None
    assert Path(export_a.coordinator.receipt.target_path) == target
    output_snapshot = window._command_router.snapshot()
    output_result = window._command_router.dispatch(
        WorkspaceCommandInvocation(
            "active-panel-open-output",
            CommandId.EXPORT_OPEN_OUTPUT,
            output_snapshot.workspace_revision,
            target=output_snapshot.current_target,
        )
    )
    assert output_result.status is CommandResultStatus.EFFECT_REQUIRED
    assert output_result.shell_effect is not None
    assert output_result.shell_effect.kind is CommandShellEffectKind.OPEN_OUTPUT
    assert output_result.shell_effect.origin.target.tab_id == tab_a.tab_id
    assert output_result.shell_effect.output_path == target

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    old_b_effect = panel_results[-1]
    effect_calls_before_close = panel_effect_calls
    assert window.close_current()
    app.processEvents()
    assert tab_b.tab_id not in window._tabs_by_id
    replay = window._effect_executor.consume(old_b_effect)
    assert replay.succeeded
    assert panel_effect_calls == effect_calls_before_close
    assert tab_b.tab_id not in window._tabs_by_id
    _dispose_window(window, app)


def test_product_active_export_close_wait_keeps_qt_responsive_until_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CloseTaskAction
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    window = WorkspaceWindow()
    backend = FakeExportBackend(auto_complete=False)
    window._export_runtime_factory = lambda **kwargs: _WorkspaceExportRuntime(
        **kwargs,
        backend=backend,
        poll_interval_ms=5,
    )
    path = _media_ready_video_compiled_path(
        tmp_path / "close-export.movix",
        project_id="project-close-export",
        sequence_id="sequence-close-export",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    monkeypatch.setattr(
        window,
        "_choose_export_path",
        lambda: (tmp_path / "close-export.mp4").resolve(),
    )
    monkeypatch.setattr(
        window,
        "_choose_close_task_action",
        lambda _decision, _tab: CloseTaskAction.WAIT,
    )
    runtime.export_panel._start.click()
    job_id = backend.wait_until_running()
    runtime.export_runtime.pump()

    closed_immediately = window.close_current()

    assert not closed_immediately
    assert len(window.workspace.observe().tabs) == 1
    assert window.workspace.observe().tabs[0].status.value == "closing"
    assert window._page_host.currentWidget() is window.tab_widget
    heartbeat = []
    from PySide6.QtCore import QTimer

    QTimer.singleShot(0, lambda: heartbeat.append(True))
    _wait_until(lambda: bool(heartbeat))
    backend.complete(job_id)
    _wait_until(lambda: window.workspace.observe().tabs == ())
    assert window.workspace.observe().export_slot.tab_id is None
    assert runtime.export_runtime.is_closed
    assert window._page_host.currentWidget() is window._welcome_page
    _dispose_window(window, app)


def test_preview_teardown_fail_once_retries_same_close_without_blocking_qt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "preview-retry.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    preview = window._tabs_by_id[tab.tab_id].preview_runtime
    real_teardown = preview.teardown_preview
    calls = []

    def fail_once() -> None:
        state = window.workspace.observe()
        if not state.tabs:
            real_teardown()
            return
        calls.append(state.tabs[0].operation_id)
        if len(calls) == 1:
            raise RuntimeError("Qt preview teardown failed once")
        real_teardown()

    monkeypatch.setattr(preview, "teardown_preview", fail_once)
    heartbeats = []
    timer = QTimer(window)
    timer.setInterval(1)
    timer.timeout.connect(lambda: heartbeats.append(len(calls)))
    timer.start()

    with pytest.raises(RuntimeError, match="Qt preview teardown failed once"):
        window.close_current()
    assert window.workspace.observe().tabs
    assert window._page_host.currentWidget() is window.tab_widget
    _wait_until(lambda: window.workspace.observe().tabs == ())

    timer.stop()
    assert len(calls) == 2
    assert calls[0] == calls[1]
    assert heartbeats
    assert preview.is_closed
    assert not window._lifecycle_driver.active
    assert window._page_host.currentWidget() is window._welcome_page
    _dispose_window(window, app)


def test_last_tab_close_cancel_keeps_editor_projection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt._message_dialog import _MessageDialog
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "close-cancel.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    monkeypatch.setattr(
        _MessageDialog,
        "choose",
        lambda *_args, **_kwargs: "cancel",
    )

    assert not window.close_current()
    state = window.workspace.observe()
    assert tuple(item.tab_id for item in state.tabs) == (tab.tab_id,)
    assert state.tabs[0].status.value == "ready"
    assert window._page_host.currentWidget() is window.tab_widget
    assert window.tab_widget.count() == 1
    _dispose_window(window, app)


def test_last_tab_close_failure_keeps_editor_until_terminal_remove(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "close-fail.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    preview = window._tabs_by_id[tab.tab_id].preview_runtime
    real_teardown = preview.teardown_preview
    monkeypatch.setattr(window, "_schedule_teardown_retry", lambda: None)
    monkeypatch.setattr(
        preview,
        "teardown_preview",
        lambda: (_ for _ in ()).throw(RuntimeError("terminal close failed")),
    )

    with pytest.raises(RuntimeError, match="terminal close failed"):
        window.close_current()

    state = window.workspace.observe()
    assert tuple(item.tab_id for item in state.tabs) == (tab.tab_id,)
    assert state.tabs[0].status.value == "closing"
    assert window._page_host.currentWidget() is window.tab_widget
    assert window.tab_widget.count() == 1
    # The simulated failure leaves the real teardown unrun; restore it so the
    # harness can stop the runtime when this test drops the window.
    monkeypatch.setattr(preview, "teardown_preview", real_teardown)
    _dispose_window(window, app)


def test_product_active_export_aggregate_exit_waits_then_closes_once(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import WorkspaceStatus
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    window = WorkspaceWindow()
    backend = FakeExportBackend(auto_complete=False)
    window._export_runtime_factory = lambda **kwargs: _WorkspaceExportRuntime(
        **kwargs,
        backend=backend,
        poll_interval_ms=5,
    )
    path = _media_ready_video_compiled_path(
        tmp_path / "exit-export.movix",
        project_id="project-exit-export",
        sequence_id="sequence-exit-export",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    window._choose_export_path = lambda: (tmp_path / "exit-export.mp4").resolve()
    runtime.export_panel._start.click()
    job_id = backend.wait_until_running()
    runtime.export_runtime.pump()
    records = []
    _install_scripted_exit_dialog(window, [{"accepted": True}], records)

    window._actions["exit"].trigger()
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.EXIT_PREPARING
        and not window._exit_driver.active
    )

    assert len(records) == 1
    assert records[0]["decision"].tabs[0].tasks
    assert len(window.workspace.observe().tabs) == 1
    assert window._page_host.currentWidget() is window.tab_widget
    backend.complete(job_id)
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.CLOSED
        and window._terminal_close_effect_consumed
    )
    assert window.workspace.observe().tabs == ()
    assert runtime.export_runtime.is_closed
    assert window._terminal_close_effect_consumed
    assert window._page_host.currentWidget() is window.tab_widget
    _dispose_window(window, app)


def _install_scripted_exit_dialog(window, scripts, records):
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt._workspace_exit_dialog import _WorkspaceExitDialog

    class _ScriptedWorkspaceExitDialog(_WorkspaceExitDialog):
        def __init__(self, decision, parent=None, **kwargs):
            super().__init__(decision, parent, **kwargs)
            if not scripts:
                raise AssertionError("unexpected aggregate Exit dialog")
            self._script = scripts.pop(0)
            self._record = {
                "decision": decision,
                "error_message": kwargs.get("error_message"),
                "return_only": kwargs.get("return_only", False),
                "plan": None,
            }
            records.append(self._record)

        def exec(self):
            configure = self._script.get("configure")
            if configure is not None:
                configure(self)
            return (
                QDialog.DialogCode.Accepted
                if self._script.get("accepted", False)
                else QDialog.DialogCode.Rejected
            )

        def build_plan(self):
            override = self._script.get("plan")
            plan = override(self.decision) if override is not None else super().build_plan()
            self._record["plan"] = plan
            return plan

    window._exit_dialog_factory = _ScriptedWorkspaceExitDialog


def test_workspace_window_binds_runtime_workspace_observer_once(tmp_path: Path) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
            return True

    class _Runtime:
        def __init__(self) -> None:
            self.observer = _Observer()
            self.calls = 0

        def _workspace_observer(self):
            self.calls += 1
            return self.observer

    runtime = _Runtime()
    window = WorkspaceWindow(_diagnostics_runtime=runtime)

    assert runtime.calls == 1
    assert window._diagnostics_runtime is runtime
    assert window._command_router._local_diagnostics_observer is runtime.observer
    window.new_project((tmp_path / "observer-preview.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    assert (
        window._tabs_by_id[tab.tab_id].timeline._diagnostics_observer
        is runtime.observer
    )
    assert window._tabs_by_id[tab.tab_id].preview_runtime is not None
    assert (
        window._tabs_by_id[tab.tab_id].preview_runtime._diagnostics_observer
        is runtime.observer
    )
    _dispose_window(window, app)


def test_timeline_idle_keeps_renderer_and_diagnostics_generation_healthy(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    records: list[dict[str, object]] = []

    class _Observer:
        def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
            return True

        def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
            return True

        def _observe_timeline_renderer_runtime_observation(
            self,
            **kwargs: object,
        ) -> bool:
            records.append(kwargs)
            return True

    class _Runtime:
        def __init__(self) -> None:
            self.observer = _Observer()

        def _workspace_observer(self):
            return self.observer

    window = WorkspaceWindow(_diagnostics_runtime=_Runtime())
    try:
        assert (
            window.new_project(
                (tmp_path / "timeline-idle-watchdog.movix").resolve()
            )
            is not None
        )
        window.show()
        app.processEvents()
        _spin_qt_events(1_150)

        runtime = window._current_runtime()
        assert runtime is not None
        assert runtime.timeline._quick_view is not None
        assert runtime.timeline._container is not None
        assert any(
            record["lifecycle"] == "after_frame_end" for record in records
        )
        assert not any(
            record["lifecycle"] in {"typed_failure", "release"}
            for record in records
        )

        window.hide()
        _spin_qt_events(1_150)
        assert runtime.timeline._quick_view is not None
        assert not any(
            record["lifecycle"] in {"typed_failure", "release"}
            for record in records
        )

        window.show()
        app.processEvents()
        _spin_qt_events(1_150)
        assert runtime.timeline._quick_view is not None
        assert not any(
            record["lifecycle"] in {"typed_failure", "release"}
            for record in records
        )
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize(
    ("owner", "code", "expected"),
    (
        ("workspace", "workspace_path_invalid", "The project path is invalid."),
        ("project_storage", "document_write_failed", "The project could not be saved."),
        ("project_format", "project_format_invalid_json", "The project file is invalid."),
        (
            "project_format",
            "project_format_unsupported_schema",
            "The project file uses an unsupported schema.",
        ),
        (
            "project_format",
            "project_format_missing_field",
            "The project file format is invalid.",
        ),
        (
            "project_format",
            "project_format_unknown_field",
            "The project file format is invalid.",
        ),
        (
            "project_format",
            "project_format_invalid_field",
            "The project file format is invalid.",
        ),
        (
            "project_format",
            "project_format_reference_error",
            "The project file references unavailable data.",
        ),
        (
            "project_format",
            "project_format_model_invalid",
            "The project file contains invalid project data.",
        ),
        (
            "project_session",
            "project_session_publication_plan_mismatch",
            "The project publication plan is no longer valid.",
        ),
        (
            "project_storage",
            "unregistered_owner_code",
            "Workspace operation failed. Investigate this issue in Diagnostics.",
        ),
    ),
)
def test_workspace_command_ui_maps_owner_code_without_raw_message(
    owner: str,
    code: str,
    expected: str,
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import CommandId, CommandOwnerError
    from movix.app.project_session import (
        ProjectSessionError,
        ProjectSessionErrorCode,
    )
    from movix.app.project_storage import (
        ProjectStorageError,
        ProjectStorageErrorCode,
        ProjectStoragePhase,
    )
    from movix.app.workspace import (
        WorkspaceOperationError,
        WorkspaceOperationErrorCode,
        WorkspaceOperationPhase,
    )
    from movix.core import ProjectFormatError, ProjectFormatErrorCode
    from movix.ui.qt import WorkspaceWindow

    path = (tmp_path / "owner-error-project.movix").resolve()
    raw = f"RAW_OWNER_MESSAGE full_path={path} token=OWNER_TOKEN os=WIN32_PROVIDER"
    if owner == "workspace":
        error = WorkspaceOperationError(
            WorkspaceOperationErrorCode.PATH_INVALID,
            raw,
            WorkspaceOperationPhase.LOADING,
            "workspace-ui",
            operation_id="ui-workspace-op",
            path=path,
        )
        lifecycle_result = None
        operation_error = error
        owner_error = None
    elif owner == "project_storage":
        if code == "unregistered_owner_code":
            error = None
            lifecycle_result = None
            operation_error = None
            owner_error = SimpleNamespace(
                owner=owner,
                code=SimpleNamespace(value=code),
                message=raw,
            )
        else:
            error = ProjectStorageError(
                ProjectStorageErrorCode.WRITE_FAILED,
                raw,
                ProjectStoragePhase.WRITE,
                "ui-storage-op",
                path=path,
            )
            lifecycle_result = SimpleNamespace(error=error)
            operation_error = None
            owner_error = None
    elif owner == "project_format":
        error = ProjectFormatError(
            ProjectFormatErrorCode(code),
            raw,
            path=str(path),
        )
        lifecycle_result = SimpleNamespace(error=error)
        operation_error = None
        owner_error = CommandOwnerError(owner, code, raw, phase="lifecycle")
    else:
        error = ProjectSessionError(
            ProjectSessionErrorCode.PUBLICATION_PLAN_MISMATCH,
            raw,
            "prepublication",
            operation_id="ui-session-op",
            path=path,
        )
        lifecycle_result = SimpleNamespace(error=error)
        operation_error = None
        owner_error = None
    result = SimpleNamespace(
        operation_error=operation_error,
        owner_error=owner_error,
        lifecycle_result=lifecycle_result,
        continuation_rejection=None,
        command_rejection=None,
        command_id=CommandId.DOCUMENT_OPEN,
        origin=SimpleNamespace(target=None),
    )
    window = WorkspaceWindow()
    message = window._command_result_error_message(
        result,
        payload=SimpleNamespace(path=path),
    )

    if owner == "project_format":
        assert message == expected
    else:
        assert message == f"{path}: {expected}"
        assert str(path) in message
    assert "RAW_OWNER_MESSAGE" not in message
    assert "OWNER_TOKEN" not in message
    assert "WIN32_PROVIDER" not in message
    _dispose_window(window, app)


class _CaughtObservationRecorder:
    def __init__(self) -> None:
        self.observations = []

    def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
        return True

    def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
        return True

    def _observe_workspace_caught_exception(self, **kwargs) -> bool:
        self.observations.append(kwargs)
        return True


class _DiagnosticsRecorderRuntime:
    def __init__(self) -> None:
        self.observer = _CaughtObservationRecorder()

    def _workspace_observer(self):
        return self.observer


def test_lifecycle_late_error_keeps_exact_correlation_after_tab_removal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import (
        CloseProjectTabRequest,
        CommandId,
        WorkspaceCommandInvocation,
    )
    from movix.ui.qt._workspace_lifecycle_driver import (
        _LifecycleJob,
        _LifecycleJobKind,
    )
    from movix.ui.qt import WorkspaceWindow

    runtime = _DiagnosticsRecorderRuntime()
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    window.new_project((tmp_path / "late-lifecycle.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    target = window._target_for_tab(tab)
    project_id = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe().state.project_id
    snapshot = window._command_router.snapshot()
    invocation = WorkspaceCommandInvocation(
        "late-lifecycle-invocation",
        CommandId.DOCUMENT_CLOSE,
        snapshot.workspace_revision,
        target=target,
        payload=CloseProjectTabRequest(
            target.tab_id,
            target.session_id,
            snapshot.workspace_revision,
            target.expected_tab_revision,
            target.expected_session_revision,
            target.runtime_id,
            target.expected_runtime_revision,
            target.runtime_generation,
        ),
    )
    origin = window._command_router._capture_workspace_origin(invocation)
    correlation = window._command_router._workspace_diagnostic_correlation(
        origin,
        operation_id="late-lifecycle-operation",
        continuation_id="late-lifecycle-continuation",
        target=target,
    )
    assert window.close_current()
    assert window.workspace.observe().tabs == ()
    side_effects = []
    monkeypatch.setattr(
        window,
        "_schedule_teardown_retry",
        lambda: side_effects.append("retry"),
    )
    monkeypatch.setattr(
        window,
        "_sync_from_workspace",
        lambda: side_effects.append("sync"),
    )

    job = _LifecycleJob("late-lifecycle-flow", _LifecycleJobKind.CONTINUE, correlation)
    window._accept_lifecycle_worker_result(job, object())
    assert runtime.observer.observations == []
    window._accept_lifecycle_worker_error(
        job,
        RuntimeError("RAW_LATE_LIFECYCLE_MESSAGE full_path=C:\\late token=TOKEN"),
    )

    assert len(runtime.observer.observations) == 1
    observation = runtime.observer.observations[0]
    assert observation["code"] == "workspace_lifecycle_continue_failed"
    assert observation["lifecycle"] == "terminal"
    assert observation["late_discarded"] is True
    assert observation["origin"] == "workspace_lifecycle_driver"
    assert observation["invocation_id"] == origin.invocation_id
    assert observation["operation_id"] == correlation.operation_id
    assert observation["continuation_id"] == correlation.continuation_id
    assert observation["workspace_id"] == origin.workspace_id
    assert observation["workspace_revision"] == correlation.workspace_revision
    assert observation["tab_id"] == target.tab_id
    assert observation["session_id"] == target.session_id
    assert observation["runtime_id"] == target.runtime_id
    assert observation["runtime_generation"] == target.runtime_generation
    assert observation["project_id"] == project_id
    assert observation["project_revision"] == target.expected_project_revision
    assert observation["command_revision"] == target.expected_command_revision
    assert window._lifecycle_flows == {}
    assert side_effects == []
    _dispose_window(window, app)


def test_exit_late_error_is_debug_only_and_does_not_replay_after_outer_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import (
        CommandId,
        ExitWorkspaceRequest,
        WorkspaceCommandInvocation,
    )
    from movix.ui.qt._workspace_exit_driver import _ExitJob, _ExitJobKind
    from movix.ui.qt import WorkspaceWindow

    runtime = _DiagnosticsRecorderRuntime()
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    window.new_project((tmp_path / "late-exit.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    target = window._target_for_tab(tab)
    project_id = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    ).observe().state.project_id
    snapshot = window._command_router.snapshot()
    invocation = WorkspaceCommandInvocation(
        "late-exit-invocation",
        CommandId.APPLICATION_EXIT,
        snapshot.workspace_revision,
        payload=ExitWorkspaceRequest(snapshot.workspace_revision),
    )
    origin = window._command_router._capture_workspace_origin(invocation)
    correlation = window._command_router._workspace_diagnostic_correlation(
        origin,
        operation_id="late-exit-operation",
        continuation_id="late-exit-continuation",
        target=target,
    )
    assert window.close_current()
    assert window.workspace.observe().tabs == ()
    handled = []
    monkeypatch.setattr(
        window,
        "_handle_exit_runtime_failure",
        lambda *_args, **_kwargs: handled.append(True),
    )
    side_effects = []
    monkeypatch.setattr(
        window,
        "_drive_exit_state",
        lambda *_args, **_kwargs: side_effects.append("drive"),
    )

    job = _ExitJob(_ExitJobKind.PRIMARY, correlation)
    window._accept_exit_worker_result(job, object())
    assert runtime.observer.observations == []
    window._accept_exit_worker_error(
        job,
        RuntimeError("RAW_LATE_EXIT_MESSAGE full_path=C:\\late token=EXIT_TOKEN"),
    )

    assert len(runtime.observer.observations) == 1
    observation = runtime.observer.observations[0]
    assert observation["code"] == "workspace_exit_primary_continue_failed"
    assert observation["phase"] == "exit_primary_continue"
    assert observation["lifecycle"] == "terminal"
    assert observation["late_discarded"] is True
    assert observation["origin"] == "workspace_exit_driver"
    assert observation["invocation_id"] == origin.invocation_id
    assert observation["operation_id"] == correlation.operation_id
    assert observation["continuation_id"] == correlation.continuation_id
    assert observation["tab_id"] == target.tab_id
    assert observation["session_id"] == target.session_id
    assert observation["runtime_id"] == target.runtime_id
    assert observation["runtime_generation"] == target.runtime_generation
    assert observation["project_id"] == project_id
    assert observation["project_revision"] == target.expected_project_revision
    assert observation["command_revision"] == target.expected_command_revision
    assert handled == []
    assert side_effects == []
    _dispose_window(window, app)


def test_workspace_window_is_real_qmainwindow_with_native_multitab_actions(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    first = window.new_project((tmp_path / "a.movix").resolve())
    second = window.new_project((tmp_path / "b.movix").resolve())
    app.processEvents()

    assert isinstance(window, QMainWindow)
    assert window._command_router._workspace is window.workspace
    assert first is not None and second is not None
    assert window.tab_widget.count() == 2
    assert len(window.workspace.observe().tabs) == 2
    assert window._actions["save"].shortcut() == QKeySequence(
        QKeySequence.StandardKey.Save
    )
    from PySide6.QtWidgets import QMenuBar, QToolBar

    assert window.findChildren(QMenuBar) == []
    assert window.findChildren(QToolBar, "movix-main-toolbar") == []
    assert window._window_chrome.product_menu.actions()
    _dispose_window(window, app)


def test_real_two_tab_switch_coalesces_final_command_action_and_focus_projection(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "interaction-a.movix").resolve())
    window.new_project((tmp_path / "interaction-b.movix").resolve())
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    window.show()
    window.tab_widget.setCurrentWidget(runtime_a.page)
    runtime_a.timeline.setFocus()
    for _ in range(3):
        app.processEvents()

    observer = window._interaction_observer
    callback = observer._callback
    deliveries = []

    def record_final_observation() -> None:
        deliveries.append(observer.observe())
        callback()

    observer._callback = record_final_observation

    def switch_and_assert(tab_id: str, runtime: object) -> None:
        deliveries.clear()
        window.tab_widget.setCurrentWidget(runtime.page)
        for _ in range(3):
            app.processEvents()

        assert len(deliveries) == 1
        workspace_state = window.workspace.observe()
        command_state = window._command_router.snapshot()
        target = command_state.current_target
        assert workspace_state.current_tab_id == tab_id
        assert window.tab_widget.currentWidget() is runtime.page
        assert target is not None and target.tab_id == tab_id
        local_state = window._command_router.snapshot_for(
            tab_id=target.tab_id,
            session_id=target.session_id,
            runtime_id=target.runtime_id,
            runtime_generation=target.runtime_generation,
        )
        assert local_state is not None
        focus_scope, modal_active, ime_composing = deliveries[0]
        assert local_state.focus_scope is focus_scope
        tab_projection = window._command_router._projection.tab_projection(target)
        assert tab_projection is not None
        assert tab_projection.interaction.modal_active is modal_active
        assert tab_projection.interaction.ime_composing is ime_composing
        for key, command_id in window._action_commands.items():
            action = window._actions[key]
            state = command_state.state_for(command_id)
            assert action.isVisible() is state.visible
            assert action.isEnabled() is state.enabled
            assert action.isChecked() is bool(state.checked)

    switch_and_assert(tab_b.tab_id, runtime_b)
    switch_and_assert(tab_a.tab_id, runtime_a)
    switch_and_assert(tab_b.tab_id, runtime_b)
    _dispose_window(window, app)
    deliveries_after_teardown = len(deliveries)
    for _ in range(3):
        app.processEvents()
    assert len(deliveries) == deliveries_after_teardown
    assert not observer._delivery_pending
    assert not observer._delivery_running
    assert not observer._successor_requested


def test_workspace_window_composes_one_exact_preview_runtime_per_tab(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.app import AVPreviewCoordinator, CommandId, CommandResultStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "preview-a.movix").resolve())
    window.new_project((tmp_path / "preview-b.movix").resolve())
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    preview_a = runtime_a.preview_runtime
    preview_b = runtime_b.preview_runtime

    assert preview_a is not None and preview_b is not None
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    assert preview_a is not preview_b
    assert isinstance(preview_a.coordinator, AVPreviewCoordinator)
    assert isinstance(preview_b.coordinator, AVPreviewCoordinator)
    assert preview_a.coordinator is not preview_b.coordinator
    assert preview_a.coordinator.project_id != preview_b.coordinator.project_id
    assert window._command_router._preview_runtimes == {
        tab_a.tab_id: preview_a,
        tab_b.tab_id: preview_b,
    }

    window.show()
    app.processEvents()
    dispatched = []
    dispatch = window._command_router.dispatch

    def capture(invocation):
        result = dispatch(invocation)
        dispatched.append((invocation, result))
        return result

    monkeypatch.setattr(window._command_router, "dispatch", capture)
    runtime_a.timeline.setFocus()
    app.processEvents()
    QTest.mouseClick(
        runtime_b.preview_panel._play_pause_button,
        Qt.MouseButton.LeftButton,
    )
    app.processEvents()

    assert runtime_b.preview_panel._play_pause_button.hasFocus()
    assert len(dispatched) == 1
    invocation, result = dispatched[0]
    assert invocation.command_id is CommandId.PLAYBACK_TOGGLE
    assert invocation.target is not None
    assert invocation.target.tab_id == tab_b.tab_id
    assert result.status is CommandResultStatus.EXECUTED
    assert result.owner_error is None

    generation = preview_b.coordinator.state.generation
    coordinator_b = preview_b.coordinator
    _dirty_tab(window, tab_b.tab_id, width=1_280)
    _wait_until(lambda: preview_b.coordinator is not None)
    # The accepted edit re-evaluates the Program on the fresh Project
    # (PM-REQ-073) through the same per-tab coordinator instead of composing
    # a second Preview runtime.
    assert preview_b.coordinator is coordinator_b
    assert preview_b.coordinator.state.generation > generation
    assert preview_b.coordinator.program.semantics.header.canvas_intent.canvas.width_pixels == 1_280

    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    assert window.close_current()
    app.processEvents()
    assert preview_b.is_closed
    assert tab_b.tab_id not in window._command_router._preview_runtimes
    assert tab_a.tab_id in window._command_router._preview_runtimes
    _dispose_window(window, app)


def test_preview_current_switch_pauses_exact_origin_before_workspace_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "switch-a.movix").resolve())
    window.new_project((tmp_path / "switch-b.movix").resolve())
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    calls = []
    pause = runtime_a.preview_runtime.pause_for_foreground_loss

    def pause_exact_origin():
        calls.append(window.workspace.observe().current_tab_id)
        return pause()

    monkeypatch.setattr(
        runtime_a.preview_runtime,
        "pause_for_foreground_loss",
        pause_exact_origin,
    )
    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()

    assert calls == [tab_a.tab_id]
    assert window.workspace.observe().current_tab_id == tab_b.tab_id
    assert not runtime_a.preview_runtime.observe_preview().requested_playing
    assert not runtime_b.preview_runtime.observe_preview().requested_playing
    _dispose_window(window, app)


def test_exact_session_test_setup_edits_only_its_project_after_current_switch(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "a.movix").resolve())
    window.new_project((tmp_path / "b.movix").resolve())
    first, second = window.workspace.observe().tabs
    captured = window._tabs_by_id[first.tab_id]
    window.tab_widget.setCurrentWidget(window._tabs_by_id[second.tab_id].page)
    app.processEvents()

    _dirty_tab(window, first.tab_id, width=1_280)
    app.processEvents()

    first_session = window.workspace.get_project_session(
        tab_id=first.tab_id, session_id=first.session_id
    )
    second_session = window.workspace.get_project_session(
        tab_id=second.tab_id, session_id=second.session_id
    )
    assert first_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_280
    assert second_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920
    assert window.workspace.observe().current_tab_id == second.tab_id

    window.tab_widget.setCurrentWidget(captured.page)
    app.processEvents()
    saved = window.save_current()
    assert saved is not None and saved.status.value == "committed"
    _dispose_window(window, app)


def test_workspace_window_opens_saved_v03_project(tmp_path: Path) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    path = (tmp_path / "round-trip.movix").resolve()
    first = WorkspaceWindow()
    first.new_project(path)
    _dispose_window(first, app)

    reopened = WorkspaceWindow()
    result = reopened.open_project(path)
    app.processEvents()

    assert result is not None and result.status.value == "committed"
    assert reopened.tab_widget.count() == 1
    assert reopened.workspace.observe().tabs[0].path == path
    _dispose_window(reopened, app)


def test_open_preserves_persisted_project_name_instead_of_path_stem(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    path = (tmp_path / "different-file-name.movix").resolve()
    writer = WorkspaceWindow()
    _new_named_project(writer, path, "Persisted Project Name")
    _dispose_window(writer, app)

    reopened = WorkspaceWindow()
    result = reopened.open_project(path)
    app.processEvents()

    assert result is not None and result.status.value == "committed"
    tab = reopened.workspace.observe().tabs[0]
    project = reopened.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    ).observe().project
    assert project.name == "Persisted Project Name"
    assert tab.display_name == "Persisted Project Name"
    assert reopened.tab_widget.tabText(0) == "Persisted Project Name"
    _dispose_window(reopened, app)


def test_timeline_selection_publishes_one_tab_envelope_and_revokes_on_close(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "selection-envelope.movix",
        project_id="project-selection-envelope",
        sequence_id="sequence-selection-envelope",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"

    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    owner = runtime.render_owner
    initial = owner.envelope
    assert initial is not None
    assert initial.selection_visual.clips == ()
    assert runtime.timeline._render_owner is owner
    assert runtime.render_owner.projection is owner.projection
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before_session = session.observe()
    before_project = create_project_semantic_snapshot(before_session.project)
    before_history = before_session.editing.history
    before_dirty = before_session.state.is_dirty
    before_playhead = initial.snapshot.playhead

    _select_timeline_clip(runtime, "clip-v1-001")
    app.processEvents()

    envelope = owner.envelope
    assert envelope is not None
    assert envelope.render_generation > initial.render_generation
    assert tuple(
        (item.visual_key, item.tokens)
        for item in envelope.selection_visual.clips
    ) == (("clip-00000000", frozenset({"selected", "primary"})),)
    assert "clip-v1-001" not in repr(envelope)
    assert runtime.render_owner.projection is owner.projection
    assert runtime.timeline.selected_clip_id == "clip-v1-001"

    command_projection = window._command_router._projection.tab_projection(
        window._target_for_tab(tab)
    )
    assert command_projection is not None
    assert command_projection.interaction.selection.selected_clip_ids == (
        "clip-v1-001",
    )
    assert envelope.selection_correlation == (
        command_projection.interaction.selection.selection_correlation
    )
    after_session = session.observe()
    assert create_project_semantic_snapshot(after_session.project) == before_project
    assert after_session.editing.history == before_history
    assert after_session.state.is_dirty is before_dirty
    assert envelope.snapshot.playhead is before_playhead

    assert window.close_current()
    _wait_until(lambda: tab.tab_id not in window._tabs_by_id)
    assert owner.envelope is None
    assert runtime.timeline._accepted_envelope is None
    assert runtime.timeline._quick_view is None
    assert runtime.timeline._container is None
    _dispose_window(window, app)


def test_timeline_render_projects_router_playhead_without_project_mutation(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert window.new_project((tmp_path / "playhead-projection.movix").resolve()) is not None
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    initial = runtime.render_owner.envelope
    assert initial is not None
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_generation = initial.render_generation

    target = window._target_for_tab(tab)
    window._command_router.update_interaction(
        target=target,
        playhead=Time.seconds(1),
    )
    tab = window.workspace.observe().tabs[0]
    assert window._publish_timeline_render(runtime, tab)
    envelope = runtime.render_owner.envelope
    assert envelope is not None
    assert envelope.render_generation == before_generation + 1
    assert envelope.snapshot.playhead.label == "1s"
    assert envelope.snapshot.playhead.temporal_token == "after_eos"
    root = runtime.timeline._quick_view.rootObject()
    assert root is not None
    assert _qml_property(root, "renderedPlayheadX") == float(
        envelope.snapshot.playhead.line_geometry.x
    )

    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty == before.state.is_dirty
    _dispose_window(window, app)


def test_preview_seek_callback_projects_accepted_video_time_to_timeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_preview import PyAVVideoDecoderAdapter

    from movix.program import ProgramExecutionWindowVideoSample
    from movix.ui import PreviewRequest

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
        request: PreviewRequest,
    ) -> None:
        top = request.top_layer
        assert isinstance(top.window_sample, ProgramExecutionWindowVideoSample)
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

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    path_a = _media_ready_video_compiled_path(
        tmp_path / "seek-owner-a.movix",
        project_id="project-seek-owner-a",
        sequence_id="sequence-seek-owner-a",
        program_settings=settings,
    )
    path_b = _media_ready_video_compiled_path(
        tmp_path / "seek-owner-b.movix",
        project_id="project-seek-owner-b",
        sequence_id="sequence-seek-owner-b",
        program_settings=settings,
    )
    assert window.open_project(path_a) is not None
    assert window.open_project(path_b) is not None

    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    preview_a = runtime_a.preview_runtime
    preview_b = runtime_b.preview_runtime
    assert preview_a is not None and preview_b is not None
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()

    session_a = window.workspace.get_project_session(
        tab_id=tab_a.tab_id,
        session_id=tab_a.session_id,
    )
    before = session_a.observe()
    before_project = create_project_semantic_snapshot(before.project)
    requested = Time(1_001, 1_000)

    runtime_a.preview_panel.seek_requested.emit(requested)
    app.processEvents()

    accepted = preview_a.observe_preview()
    assert accepted.video_time == Time.seconds(1)
    assert accepted.video_time != requested
    command_projection = window._command_router._projection.tab_projection(
        window._target_for_tab(tab_a)
    )
    assert command_projection is not None
    assert command_projection.playhead == accepted.video_time
    envelope = runtime_a.render_owner.envelope
    assert envelope is not None
    assert envelope.snapshot.playhead.label == "1s"
    root = runtime_a.timeline._quick_view.rootObject()
    assert root is not None
    assert _qml_property(root, "renderedPlayheadX") == float(
        envelope.snapshot.playhead.line_geometry.x
    )

    after = session_a.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.is_dirty == before.state.is_dirty
    assert runtime_a.project_revision == before.state.project_revision

    a_observation_before_stale = preview_a.observe_preview()
    a_envelope_before_stale = runtime_a.render_owner.envelope
    b_observation_before_stale = preview_b.observe_preview()
    b_envelope_before_stale = runtime_b.render_owner.envelope
    window.tab_widget.setCurrentWidget(runtime_b.page)
    b_pending_envelope = runtime_b.render_owner.envelope
    assert b_pending_envelope is not None
    assert b_pending_envelope is not b_envelope_before_stale
    assert {
        visual.token
        for visual in b_pending_envelope.snapshot.resource_visuals
    } == {"pending"}
    app.processEvents()

    runtime_a.preview_panel.seek_requested.emit(Time.seconds(2))
    app.processEvents()

    assert (
        preview_a.observe_preview().video_time
        == a_observation_before_stale.video_time
    )
    assert preview_a.observe_preview().runtime_generation == (
        a_observation_before_stale.runtime_generation
    )
    assert runtime_a.render_owner.envelope is a_envelope_before_stale
    assert (
        preview_b.observe_preview().video_time
        == b_observation_before_stale.video_time
    )
    assert preview_b.observe_preview().runtime_generation == (
        b_observation_before_stale.runtime_generation
    )
    assert runtime_b.render_owner.envelope is not b_envelope_before_stale
    stale_after = session_a.observe()
    assert create_project_semantic_snapshot(stale_after.project) == before_project
    assert stale_after.editing.history == before.editing.history
    assert stale_after.state.project_revision == before.state.project_revision
    assert stale_after.state.is_dirty == before.state.is_dirty
    assert runtime_a.project_revision == before.state.project_revision
    _dispose_window(window, app)


@pytest.mark.parametrize("transition", ("new", "open"))
def test_timeline_resource_state_follows_new_and_open_current_tab(
    tmp_path: Path,
    transition: str,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    path_a = _media_ready_video_compiled_path(
        tmp_path / "resource-state-a.movix",
        project_id="project-resource-state-a",
        sequence_id="sequence-resource-state-a",
        program_settings=settings,
    )
    path_b = _media_ready_video_compiled_path(
        tmp_path / "resource-state-b.movix",
        project_id="project-resource-state-b",
        sequence_id="sequence-resource-state-b",
        program_settings=settings,
    )
    opened = window.open_project(path_a)
    assert opened is not None and opened.status.value == "committed"
    tab_a = window.workspace.observe().tabs[0]
    runtime_a = window._tabs_by_id[tab_a.tab_id]

    if transition == "new":
        result = window.new_project(
            (tmp_path / "resource-state-new.movix").resolve()
        )
    else:
        result = window.open_project(path_b)
    assert result is not None and result.status.value == "committed"

    state = window.workspace.observe()
    assert len(state.tabs) == 2
    assert state.current_tab_id == state.tabs[1].tab_id
    runtime_b = window._tabs_by_id[state.tabs[1].tab_id]
    resource_a = runtime_a.timeline_resource_runtime
    resource_b = runtime_b.timeline_resource_runtime
    assert resource_a is not None and resource_b is not None
    assert not resource_a.is_active
    assert resource_a.subscription is None
    assert resource_a.accepted_evidence is None
    assert resource_b.is_active
    assert resource_b.plan is not None
    assert sum(
        int(
            runtime.timeline_resource_runtime is not None
            and runtime.timeline_resource_runtime.is_active
        )
        for runtime in window._tabs_by_id.values()
    ) == 1
    _dispose_window(window, app)


def test_timeline_resource_successor_reactivates_once_after_current_close(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import _workspace_timeline_resource as resource_module

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    original_activate = resource_module._WorkspaceTimelineResourceRuntime.activate
    activations: list[str] = []

    def record_activate(runtime, project, project_revision):
        activations.append(runtime._tab_id)
        return original_activate(runtime, project, project_revision)

    monkeypatch.setattr(
        resource_module._WorkspaceTimelineResourceRuntime,
        "activate",
        record_activate,
    )
    window = WorkspaceWindow()
    for name in ("a", "b"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"resource-close-{name}.movix",
            project_id=f"project-resource-close-{name}",
            sequence_id=f"sequence-resource-close-{name}",
            program_settings=settings,
        )
        opened = window.open_project(path)
        assert opened is not None and opened.status.value == "committed"

    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    resource_a = runtime_a.timeline_resource_runtime
    resource_b = runtime_b.timeline_resource_runtime
    assert resource_a is not None and resource_b is not None
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    assert window.workspace.observe().current_tab_id == tab_a.tab_id
    assert resource_a.is_active
    assert not resource_b.is_active
    activations.clear()

    assert window.close_current()
    _wait_until(lambda: tab_a.tab_id not in window._tabs_by_id)
    _wait_until(lambda: resource_b.accepted_evidence is not None)
    assert activations == [tab_b.tab_id]
    assert window.workspace.observe().current_tab_id == tab_b.tab_id
    assert resource_b.is_active
    assert resource_b.subscription is None
    assert resource_a.is_closed
    assert window.workspace.media_observation_owner.active_batch_count == 0
    assert sum(
        int(
            runtime.timeline_resource_runtime is not None
            and runtime.timeline_resource_runtime.is_active
        )
        for runtime in window._tabs_by_id.values()
    ) == 1
    _dispose_window(window, app)


def test_timeline_resource_late_old_delivery_cannot_reactivate_closed_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import _workspace_timeline_resource as resource_module

    original_accept = (
        resource_module._WorkspaceTimelineResourceRuntime._accept_delivery
    )
    held: list[tuple[object, object]] = []
    hold_initial = True

    def hold_initial_delivery(runtime, delivery):
        if hold_initial:
            held.append((runtime, delivery))
            return
        original_accept(runtime, delivery)

    monkeypatch.setattr(
        resource_module._WorkspaceTimelineResourceRuntime,
        "_accept_delivery",
        hold_initial_delivery,
    )
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    path_a = _media_ready_video_compiled_path(
        tmp_path / "resource-late-a.movix",
        project_id="project-resource-late-a",
        sequence_id="sequence-resource-late-a",
        program_settings=settings,
    )
    path_b = _media_ready_video_compiled_path(
        tmp_path / "resource-late-b.movix",
        project_id="project-resource-late-b",
        sequence_id="sequence-resource-late-b",
        program_settings=settings,
    )
    opened = window.open_project(path_a)
    assert opened is not None and opened.status.value == "committed"
    _wait_until(lambda: len(held) == 1)
    tab_a = window.workspace.observe().tabs[0]
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    resource_a = runtime_a.timeline_resource_runtime
    assert resource_a is not None and resource_a.subscription is not None
    hold_initial = False

    opened = window.open_project(path_b)
    assert opened is not None and opened.status.value == "committed"
    tab_b = window.workspace.observe().tabs[1]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    resource_b = runtime_b.timeline_resource_runtime
    assert resource_b is not None
    _wait_until(lambda: resource_b.accepted_evidence is not None)
    before_late = runtime_b.render_owner.envelope
    assert before_late is not None
    assert not resource_a.is_active
    assert resource_a.subscription is None

    late_runtime, late_delivery = held[0]
    original_accept(late_runtime, late_delivery)
    app.processEvents()

    assert resource_a.accepted_evidence is None
    assert runtime_b.render_owner.envelope is before_late
    assert window.workspace.observe().current_tab_id == tab_b.tab_id
    _dispose_window(window, app)


def test_timeline_press_reacquires_card_after_selection_envelope_rebuild(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "selection-press-rebuild.movix",
        project_id="project-selection-press-rebuild",
        sequence_id="sequence-selection-press-rebuild",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"

    runtime = window._current_runtime()
    adapter = runtime.timeline
    window.show()
    app.processEvents()
    assert adapter._container is not None
    adapter._container.setFocus()
    app.processEvents()
    point = _timeline_card_point(runtime, "clip-v1-001")
    assert adapter.handle_mouse_press(point)
    assert adapter.selected_clip_id == "clip-v1-001"
    assert adapter._pointer_state is not None
    assert adapter._pointer_state.visual_key == "clip-00000000"
    assert adapter.handle_mouse_release(point) is None
    app.processEvents()
    _dispose_window(window, app)


def test_timeline_drag_overlay_esc_keeps_runtime_state_and_viewport_projection(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QKeyEvent
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "drag-overlay-esc.movix",
        project_id="project-drag-overlay-esc",
        sequence_id="sequence-drag-overlay-esc",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    adapter = runtime.timeline
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_history = before.editing.history
    before_revision = before.state.project_revision
    before_dirty = before.state.is_dirty
    point = _timeline_card_point(runtime, "clip-v1-001")

    assert adapter.handle_mouse_press(point)
    assert adapter.handle_mouse_move(QPointF(point.x() + 24, point.y()))
    active = runtime.render_owner.envelope
    assert active is not None
    assert active.drag_overlay.clips
    assert active.selection_visual.clips
    assert adapter._accepted_envelope is active

    key_event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier,
    )
    adapter.keyPressEvent(key_event)
    app.processEvents()

    assert key_event.isAccepted()
    assert not adapter.has_active_drag
    assert runtime.drag_binding is None
    cleared = runtime.render_owner.envelope
    assert cleared is not None
    assert cleared.drag_overlay.clips == ()
    assert adapter._accepted_envelope is cleared
    after = session.observe()
    assert create_project_semantic_snapshot(after.project) == before_project
    assert after.editing.history == before_history
    assert after.state.project_revision == before_revision
    assert after.state.is_dirty is before_dirty
    _dispose_window(window, app)


def test_timeline_drag_overlay_release_commits_once_after_visual_clear(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QPointF
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui import MoveClipIntent
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "drag-overlay-release.movix",
        project_id="project-drag-overlay-release",
        sequence_id="sequence-drag-overlay-release",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"

    runtime = window._current_runtime()
    adapter = runtime.timeline
    window.show()
    app.processEvents()
    assert adapter._container is not None
    adapter._container.setFocus()
    app.processEvents()
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    before = session.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_cursor = before.editing.history.cursor
    before_revision = before.state.project_revision
    before_dirty = before.state.is_dirty
    emitted: list[MoveClipIntent] = []
    adapter.move_intent_created.connect(emitted.append)
    # This test owns the exact Move release path, so turn off every MEDIA
    # Track's session-only magnetic switch; magnetic insert/reorder is covered
    # by the magnetic suites.
    envelope = adapter._input_envelope()
    if envelope is not None:
        for track in envelope.snapshot.tracks:
            if track.track_kind != "media":
                continue
            track_id = adapter._track_track_id(envelope, track)
            if track_id is not None and adapter.magnetic_track_enabled(track_id):
                adapter.set_magnetic_track_enabled(track_id, False)
    point = _timeline_card_point(runtime, "clip-v1-001")

    assert adapter.handle_mouse_press(point)
    assert adapter.handle_mouse_move(QPointF(point.x() + 24, point.y()))
    during = session.observe()
    assert create_project_semantic_snapshot(during.project) == before_project
    assert during.editing.history.cursor == before_cursor
    assert during.state.project_revision == before_revision
    assert during.state.is_dirty is before_dirty

    intent = adapter.handle_mouse_release(
        QPointF(point.x() + 24, point.y())
    )
    app.processEvents()
    assert isinstance(intent, MoveClipIntent)
    assert emitted == [intent]
    assert runtime.drag_binding is None
    envelope = runtime.render_owner.envelope
    assert envelope is not None
    assert envelope.drag_overlay.clips == ()
    after = session.observe()
    assert after.editing.history.cursor == before_cursor + 1
    assert after.state.project_revision == before_revision + 1
    assert after.state.is_dirty is True
    _dispose_window(window, app)


def test_timeline_pointer_trim_projects_existing_bounds_to_quick_overlay() -> None:
    app = _app()
    from PySide6.QtCore import QPointF
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    opened = window.open_project(
        Path("tests/fixtures/media/linked_av_project.movix.json").resolve()
    )
    assert opened is not None and opened.status.value == "committed"
    window.resize(1_024, 900)
    window.show()
    app.processEvents()

    runtime = window._current_runtime()
    adapter = runtime.timeline
    clip_id = "854a3c7a-785c-4936-bfa5-e8122b676357"
    point = _timeline_card_point(runtime, clip_id, edge="start")
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    before = session.observe()
    before_cursor = before.editing.history.cursor
    before_revision = before.state.project_revision

    assert adapter.handle_mouse_press(point)
    binding = runtime.drag_binding
    assert binding is not None
    bounds = binding.trim_bounds
    assert bounds is not None
    assert adapter.handle_mouse_move(QPointF(point.x() - 1_000, point.y()))
    envelope = runtime.render_owner.envelope
    projection = runtime.render_owner.projection
    assert envelope is not None and projection is not None
    assert envelope.drag_overlay.clips
    overlay = envelope.drag_overlay.clips[0]
    expected_x = bounds.start_min.to_fraction() * projection._pixels_per_second
    assert overlay.geometry.x == expected_x
    assert overlay.geometry.width > 0
    during = session.observe()
    assert during.editing.history.cursor == before_cursor
    assert during.state.project_revision == before_revision

    adapter.cancel_active_drag()
    app.processEvents()
    assert runtime.drag_binding is None
    assert runtime.render_owner.envelope is not None
    assert runtime.render_owner.envelope.drag_overlay.clips == ()
    _dispose_window(window, app)


def test_timeline_typed_rejection_projects_opaque_feedback_to_quick_leaf(
    tmp_path: Path,
) -> None:
    _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui import MoveClipIntent
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    path = _media_ready_video_compiled_path(
        tmp_path / "typed-rejection.movix",
        project_id="project-typed-rejection",
        sequence_id="sequence-typed-rejection",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    runtime = window._current_runtime()
    _select_timeline_clip(runtime, "clip-v1-001")

    window._apply_intent(runtime, MoveClipIntent("clip-v1-001", Time.zero()))
    root = runtime.timeline._quick_view.rootObject()
    assert root is not None
    rejection = _qml_property(root, "rejectionVisual")
    assert rejection["visualKey"] == "clip-00000000"
    assert rejection["code"] == "timeline_drag_origin_stale"
    runtime.timeline._clear_timeline_rejection_feedback()
    assert _qml_property(root, "rejectionVisual") == {}
    _dispose_window(window, _app())


def test_timeline_drag_overlay_tab_switch_and_close_revoke_without_mutation(
    tmp_path: Path,
) -> None:
    app = _app()
    from PySide6.QtCore import QPointF
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    for suffix in ("a", "b"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"drag-overlay-{suffix}.movix",
            project_id=f"project-drag-overlay-{suffix}",
            sequence_id=f"sequence-drag-overlay-{suffix}",
            program_settings=settings,
        )
        assert window.open_project(path) is not None

    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    window.show()
    app.processEvents()
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    adapter_a = runtime_a.timeline
    assert adapter_a._container is not None
    adapter_a._container.setFocus()
    app.processEvents()
    point = _timeline_card_point(runtime_a, "clip-v1-001")
    session_a = window.workspace.get_project_session(
        tab_id=runtime_a.tab_id,
        session_id=runtime_a.session_id,
    )
    before = session_a.observe()
    before_project = create_project_semantic_snapshot(before.project)
    before_history = before.editing.history
    before_revision = before.state.project_revision

    assert adapter_a.handle_mouse_press(point)
    assert adapter_a.handle_mouse_move(QPointF(point.x() + 24, point.y()))
    assert runtime_a.render_owner.envelope is not None
    assert runtime_a.render_owner.envelope.drag_overlay.clips

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    assert not adapter_a.has_active_drag
    assert runtime_a.drag_binding is None
    assert adapter_a._accepted_envelope is None
    assert adapter_a._quick_view is None
    assert adapter_a._container is None
    assert adapter_a.handle_mouse_release(point) is None
    after_switch = session_a.observe()
    assert create_project_semantic_snapshot(after_switch.project) == before_project
    assert after_switch.editing.history == before_history
    assert after_switch.state.project_revision == before_revision

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    assert adapter_a._accepted_envelope is runtime_a.render_owner.envelope
    assert adapter_a._quick_view is not None
    assert adapter_a._container is not None
    adapter_a._container.setFocus()
    app.processEvents()
    return_point = _timeline_card_point(runtime_a, "clip-v1-001")
    assert adapter_a.handle_mouse_press(return_point)
    assert adapter_a.handle_mouse_move(
        QPointF(return_point.x() + 24, return_point.y())
    )
    assert window.close_current()
    _wait_until(lambda: tab_a.tab_id not in window._tabs_by_id)
    assert runtime_a.render_owner.envelope is None
    assert runtime_a.timeline._accepted_envelope is None
    assert runtime_a.timeline._quick_view is None
    assert runtime_a.timeline._container is None
    after_close = session_a.observe()
    assert after_close.project is None
    assert after_close.editing.history == before_history
    assert after_close.state.project_revision == before_revision
    assert tab_b.tab_id in window._tabs_by_id
    _dispose_window(window, app)


def test_timeline_snap_state_is_per_tab(tmp_path: Path) -> None:
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    window = WorkspaceWindow()
    for suffix in ("a", "b"):
        path = _media_ready_video_compiled_path(
            tmp_path / f"snap-session-{suffix}.movix",
            project_id=f"project-snap-session-{suffix}",
            sequence_id=f"sequence-snap-session-{suffix}",
            program_settings=settings,
        )
        opened = window.open_project(path)
        assert opened is not None and opened.status.value == "committed"

    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]
    window.show()
    app.processEvents()

    assert runtime_a.timeline.snap_enabled is False
    assert runtime_b.timeline.snap_enabled is False
    runtime_a.timeline.set_snap_enabled(True)
    assert runtime_a.timeline.snap_enabled is True
    assert runtime_b.timeline.snap_enabled is False

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    assert runtime_a.timeline.snap_enabled is True
    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    assert runtime_b.timeline.snap_enabled is False
    _dispose_window(window, app)


def test_timeline_viewport_is_per_tab_and_current_tab_gated(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.core import TimeRange
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
        _TimelineViewportProposal,
    )

    window = WorkspaceWindow()
    assert window.new_project((tmp_path / "viewport-a.movix").resolve()) is not None
    assert window.new_project((tmp_path / "viewport-b.movix").resolve()) is not None
    first, second = window.workspace.observe().tabs
    first_runtime = window._tabs_by_id[first.tab_id]
    second_runtime = window._tabs_by_id[second.tab_id]
    assert first_runtime.timeline._render_owner is first_runtime.render_owner
    assert second_runtime.timeline._render_owner is second_runtime.render_owner

    window.tab_widget.setCurrentWidget(first_runtime.page)
    first_runtime.timeline.setFocus()
    app.processEvents()
    assert window.workspace.observe().current_tab_id == first.tab_id
    first_envelope = first_runtime.render_owner.envelope
    assert first_envelope is not None
    first_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(3, 2),
        offset=(Fraction(40, 1), Fraction(12, 1)),
        logical_viewport_size=(Fraction(720, 1), Fraction(420, 1)),
        normalized_dpr=Fraction(5, 4),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(4, 10)),
            Time.seconds(Fraction(24, 10)),
        ),
    )
    first_proposal = _TimelineViewportProposal(
        payload=first_payload,
        tab_id=first_envelope.tab_id,
        session_id=first_envelope.session_id,
        runtime_id=first_envelope.runtime_id,
        runtime_generation=first_envelope.runtime_generation,
        base_viewport_revision=first_envelope.viewport_revision,
        renderer_epoch=first_envelope.renderer_epoch,
        render_generation=first_envelope.render_generation,
    )
    first_runtime.timeline._viewport_proposal_requires_focus = False
    assert window._accept_timeline_viewport(first_runtime, first_proposal)
    accepted_first = first_runtime.render_owner.envelope
    assert accepted_first is not None
    assert accepted_first.viewport is first_payload
    assert first_runtime.timeline._applied_viewport_visual is (
        accepted_first.viewport_visual
    )
    assert accepted_first.viewport_visual.pixel_scroll_offset == (
        Fraction(60, 1),
        Fraction(12, 1),
    )

    window.tab_widget.setCurrentWidget(second_runtime.page)
    app.processEvents()
    assert window.workspace.observe().current_tab_id == second.tab_id
    assert not first_runtime.viewport_acceptance_open
    assert first_runtime.timeline._accepted_envelope is None
    assert window._accept_timeline_viewport(first_runtime, first_proposal) is False
    assert first_runtime.render_owner.envelope is accepted_first

    second_envelope = second_runtime.render_owner.envelope
    assert second_envelope is not None
    second_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(4, 3),
        offset=(Fraction(8, 1), Fraction(6, 1)),
        logical_viewport_size=(Fraction(640, 1), Fraction(360, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(1, 5)),
            Time.seconds(Fraction(2, 1)),
        ),
    )
    second_proposal = _TimelineViewportProposal(
        payload=second_payload,
        tab_id=second_envelope.tab_id,
        session_id=second_envelope.session_id,
        runtime_id=second_envelope.runtime_id,
        runtime_generation=second_envelope.runtime_generation,
        base_viewport_revision=second_envelope.viewport_revision,
        renderer_epoch=second_envelope.renderer_epoch,
        render_generation=second_envelope.render_generation,
    )
    second_runtime.timeline._viewport_proposal_requires_focus = False
    assert window._accept_timeline_viewport(second_runtime, second_proposal)

    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()
    assert window.workspace.observe().current_tab_id == first.tab_id
    assert first_runtime.viewport_acceptance_open
    assert first_runtime.timeline._accepted_envelope is (
        first_runtime.render_owner.envelope
    )
    assert first_runtime.render_owner.envelope.viewport is first_payload

    assert window.close_current()
    _wait_until(lambda: first.tab_id not in window._tabs_by_id)
    assert not first_runtime.viewport_acceptance_open
    assert first_runtime.render_owner.envelope is None
    assert first_runtime.timeline._accepted_envelope is None
    assert first_runtime.timeline._quick_view is None
    assert first_runtime.timeline._container is None
    assert window._accept_timeline_viewport(first_runtime, first_proposal) is False
    _dispose_window(window, app)


@pytest.mark.parametrize(
    "interaction",
    (
        {"focus_scope": FocusScope.GLOBAL},
        {"focus_scope": FocusScope.TEXT_INPUT},
        {
            "focus_scope": FocusScope.TEXT_INPUT,
            "ime_composing": True,
        },
        {"modal_active": True},
        {"timeline_drag_active": True},
    ),
    ids=("outside-focus", "text", "ime", "modal", "drag"),
)
def test_private_timeline_viewport_acceptance_has_zero_effect_for_blocked_interaction(
    tmp_path: Path,
    interaction: dict[str, object],
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert (
        window.new_project((tmp_path / "viewport-private.movix").resolve())
        is not None
    )
    window.show()
    app.processEvents()
    runtime = window._current_runtime()
    assert runtime is not None
    assert runtime.timeline._container is not None
    runtime.timeline._container.setFocus()
    app.processEvents()
    window._publish_qt_interaction()

    proposal = runtime.timeline._viewport_proposal_for_command(
        CommandId.VIEW_TIMELINE_ZOOM_IN
    )
    assert proposal is not None
    before_envelope = runtime.render_owner.envelope
    before_revision = runtime.render_owner.viewport_revision
    before_high_water = runtime.timeline.navigation_tail_high_water
    target = window._command_router.snapshot().current_target
    assert target is not None
    window._command_router.update_interaction(
        target=target,
        **interaction,
    )

    assert window._accept_timeline_viewport(runtime, proposal) is False
    assert runtime.render_owner.envelope is before_envelope
    assert runtime.render_owner.viewport_revision == before_revision
    assert runtime.timeline.navigation_tail_high_water == before_high_water
    _dispose_window(window, app)


def test_timeline_viewport_effect_uses_exact_origin_after_current_switch(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import CommandId, FocusScope, WorkspaceCommandInvocation
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_200, 820)
    window.show()
    app.processEvents()
    assert (
        window.new_project((tmp_path / "viewport-origin-a.movix").resolve())
        is not None
    )
    assert (
        window.new_project((tmp_path / "viewport-origin-b.movix").resolve())
        is not None
    )
    tab_a, tab_b = window.workspace.observe().tabs
    runtime_a = window._tabs_by_id[tab_a.tab_id]
    runtime_b = window._tabs_by_id[tab_b.tab_id]

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    snapshot = window._command_router.snapshot()
    window._command_router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
    )
    target = window._command_router.snapshot().current_target
    assert target is not None
    result = window._command_router.dispatch(
        WorkspaceCommandInvocation(
            "viewport-origin-effect",
            CommandId.VIEW_TIMELINE_ZOOM_IN,
            window._command_router.snapshot().workspace_revision,
            target=target,
        )
    )
    assert result.shell_effect is not None
    assert result.shell_effect.origin.target is not None
    assert result.shell_effect.origin.target.tab_id == tab_a.tab_id
    assert not hasattr(result.shell_effect, "viewport_proposal")

    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    a_before = runtime_a.render_owner.envelope
    b_before = runtime_b.render_owner.envelope
    assert a_before is not None and b_before is not None
    failed = window._effect_executor.consume(result)
    assert not failed.succeeded
    assert runtime_a.render_owner.envelope is a_before
    assert runtime_b.render_owner.envelope is b_before

    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    snapshot = window._command_router.snapshot()
    window._command_router.update_interaction(
        target=snapshot.current_target,
        focus_scope=FocusScope.TIMELINE,
    )
    target = window._command_router.snapshot().current_target
    assert target is not None
    fresh_result = window._command_router.dispatch(
        WorkspaceCommandInvocation(
            "viewport-origin-effect-fresh",
            CommandId.VIEW_TIMELINE_ZOOM_IN,
            window._command_router.snapshot().workspace_revision,
            target=target,
        )
    )
    assert fresh_result.shell_effect is not None
    assert not hasattr(fresh_result.shell_effect, "viewport_proposal")
    succeeded = window._effect_executor.consume(fresh_result)
    assert succeeded.succeeded
    assert runtime_a.render_owner.envelope is not None
    assert runtime_b.render_owner.envelope is not None
    assert (
        runtime_a.render_owner.envelope.viewport.horizontal_scale
        == a_before.viewport.horizontal_scale * Fraction(6, 5)
    )
    assert (
        runtime_b.render_owner.envelope.viewport.horizontal_scale
        == b_before.viewport.horizontal_scale
    )
    _dispose_window(window, app)


def test_timeline_viewport_resize_and_zoom_use_accepted_scalar_envelopes(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert window.new_project((tmp_path / "viewport-adapter.movix").resolve()) is not None
    window.show()
    app.processEvents()
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    initial = runtime.render_owner.envelope
    assert initial is not None

    window.resize(1_024, 900)
    _wait_until(
        lambda: (
            runtime.render_owner.envelope is not None
            and runtime.render_owner.envelope.viewport.logical_height
            == Fraction(runtime.timeline._quick_view.height(), 1)
        )
    )
    resized = runtime.render_owner.envelope
    assert resized is not None
    assert resized.viewport_revision > initial.viewport_revision
    assert resized.viewport.logical_width == Fraction(
        runtime.timeline._quick_view.width(), 1
    )
    assert resized.viewport.logical_height == Fraction(
        runtime.timeline._quick_view.height(), 1
    )
    assert runtime.timeline._applied_viewport_visual is resized.viewport_visual

    runtime.timeline.setFocus()
    app.processEvents()
    runtime.timeline.zoom_in()
    app.processEvents()
    zoomed = runtime.render_owner.envelope
    assert zoomed is not None
    assert zoomed.viewport.horizontal_scale == (
        resized.viewport.horizontal_scale * Fraction(6, 5)
    )
    assert zoomed.viewport_revision == resized.viewport_revision + 1
    assert runtime.timeline._applied_viewport_visual is zoomed.viewport_visual
    root = runtime.timeline._quick_view.rootObject()
    assert root is not None
    assert _qml_property(root, "renderedViewportScale") == float(
        zoomed.viewport.horizontal_scale
    )
    _dispose_window(window, app)





def test_undo_redo_qactions_dispatch_once_without_coordinator_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app()
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMenu, QToolBar
    from movix.app import CommandId, TimelineEditCoordinator
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "undo-redo.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id]
    _dirty_tab(window, tab.tab_id, width=1_280)

    assert not hasattr(TimelineEditCoordinator, "undo")
    assert not hasattr(TimelineEditCoordinator, "redo")
    dispatched = []
    dispatch = window._command_router.dispatch

    def dispatch_once(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", dispatch_once)
    undo_action = window._actions["undo"]
    redo_action = window._actions["redo"]
    edit_menu = window._window_chrome.edit_menu
    assert undo_action in edit_menu.actions()
    assert redo_action in edit_menu.actions()
    assert not window.findChildren(QToolBar, "movix-main-toolbar")
    assert undo_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Undo)
    assert redo_action.shortcut() == QKeySequence(QKeySequence.StandardKey.Redo)

    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    assert session.observe().editing.history.cursor == 1
    undo_action.trigger()
    app.processEvents()
    assert [item.command_id for item in dispatched] == [CommandId.EDIT_UNDO]
    assert session.observe().editing.history.cursor == 0
    assert session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920

    redo_action.trigger()
    app.processEvents()
    assert [item.command_id for item in dispatched] == [
        CommandId.EDIT_UNDO,
        CommandId.EDIT_REDO,
    ]
    assert session.observe().editing.history.cursor == 1
    assert session.observe().project.sequence.program_settings.canvas.width_pixels == 1_280

    window.save_current()
    _dispose_window(window, app)


def test_delayed_exact_undo_stays_on_captured_tab_and_refreshes_only_it(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import CommandId, CommandResultStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "a.movix").resolve())
    window.new_project((tmp_path / "b.movix").resolve())
    first, second = window.workspace.observe().tabs
    first_runtime = window._tabs_by_id[first.tab_id]
    second_runtime = window._tabs_by_id[second.tab_id]
    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()
    _dirty_tab(window, first.tab_id, width=1_280)
    captured = window._create_current_edit_invocation(CommandId.EDIT_UNDO)
    window.tab_widget.setCurrentWidget(second_runtime.page)
    app.processEvents()

    first_render_generation = first_runtime.render_owner.render_generation
    second_render_generation = second_runtime.render_owner.render_generation
    result = window._dispatch_edit_invocation(captured)
    app.processEvents()

    assert result.status is CommandResultStatus.EXECUTED
    assert result.origin.target == captured.target
    assert window.workspace.observe().current_tab_id == second.tab_id
    assert first_runtime.render_owner.render_generation > first_render_generation
    assert second_runtime.render_owner.render_generation == second_render_generation
    first_session = window.workspace.get_project_session(
        tab_id=first.tab_id, session_id=first.session_id
    )
    second_session = window.workspace.get_project_session(
        tab_id=second.tab_id, session_id=second.session_id
    )
    assert first_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920
    assert second_session.observe().project.sequence.program_settings.canvas.width_pixels == 1_920
    _dispose_window(window, app)


def test_stale_exact_undo_is_typed_and_has_no_side_effect(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import (
        CommandId,
        CommandResultStatus,
        WorkspaceCommandRejectionCode,
    )
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "stale-a.movix").resolve())
    window.new_project((tmp_path / "stale-b.movix").resolve())
    first, second = window.workspace.observe().tabs
    first_runtime = window._tabs_by_id[first.tab_id]
    second_runtime = window._tabs_by_id[second.tab_id]
    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()

    for width in (1_280, 1_024):
        _dirty_tab(window, first.tab_id, width=width)
        if width == 1_280:
            captured = window._create_current_edit_invocation(CommandId.EDIT_UNDO)

    window.tab_widget.setCurrentWidget(second_runtime.page)
    app.processEvents()
    first_session = window.workspace.get_project_session(
        tab_id=first.tab_id, session_id=first.session_id
    )
    second_session = window.workspace.get_project_session(
        tab_id=second.tab_id, session_id=second.session_id
    )
    before_first = first_session.observe()
    before_second = second_session.observe()
    first_render_generation = first_runtime.render_owner.render_generation
    second_render_generation = second_runtime.render_owner.render_generation
    result = window._dispatch_edit_invocation(captured)
    app.processEvents()

    assert result.status is CommandResultStatus.COMMAND_STATE_STALE
    assert result.command_rejection is not None
    assert result.command_rejection.code is WorkspaceCommandRejectionCode.TARGET_STALE
    after_first = first_session.observe()
    after_second = second_session.observe()
    assert after_first.state == before_first.state
    assert after_first.editing == before_first.editing
    assert create_project_semantic_snapshot(after_first.project) == create_project_semantic_snapshot(before_first.project)
    assert after_second.state == before_second.state
    assert after_second.editing == before_second.editing
    assert create_project_semantic_snapshot(after_second.project) == create_project_semantic_snapshot(before_second.project)
    assert window.workspace.observe().current_tab_id == second.tab_id
    assert first_runtime.render_owner.render_generation == first_render_generation
    assert second_runtime.render_owner.render_generation == second_render_generation
    window.save_current()
    window.tab_widget.setCurrentWidget(first_runtime.page)
    app.processEvents()
    window.save_current()
    _dispose_window(window, app)


def test_exit_qaction_uses_standard_quit_and_file_menu_reuses_instance() -> None:
    app = _app()
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMenu
    import movix.ui.qt as qt_module
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    action = window._actions["exit"]
    file_menu = window._window_chrome.file_menu

    assert action.shortcut() == QKeySequence(QKeySequence.StandardKey.Quit)
    assert sum(item is action for item in file_menu.actions()) == 1
    assert len(qt_module.__all__) == len(set(qt_module.__all__)) == 19
    assert "_WorkspaceExitDialog" not in qt_module.__all__
    assert not hasattr(qt_module, "_WorkspaceExitDialog")
    _dispose_window(window, app)


@pytest.mark.parametrize("entry", ("action", "close_event", "caption"))
def test_exit_entrypoints_share_one_application_router_dispatch(
    entry: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    dispatched = []
    dispatch = window._command_router.dispatch

    def record_dispatch(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    terminal_close_requests = []
    request_terminal_close = window._request_terminal_close_once

    def record_terminal_close_request():
        terminal_close_requests.append(True)
        return request_terminal_close()

    monkeypatch.setattr(
        window,
        "_request_terminal_close_once",
        record_terminal_close_request,
    )
    terminal_effects = []
    close_effect = window._effect_executor._close_callback

    def record_terminal_effect():
        terminal_effects.append(True)
        return close_effect()

    window._effect_executor._close_callback = record_terminal_effect
    window.show()
    app.processEvents()
    assert window.isVisible()
    if entry == "action":
        window._actions["exit"].trigger()
    elif entry == "close_event":
        window.close()
    else:
        window._window_chrome.titlebar.close_button.click()
    _wait_until(lambda: not window.isVisible())

    assert len(dispatched) == 1
    assert dispatched[0].command_id is CommandId.APPLICATION_EXIT
    assert dispatched[0].target is None
    assert window.workspace.observe().status.value == "closed"
    assert window.workspace.observe().tabs == ()
    assert window._page_host.currentWidget() is window._welcome_page
    assert terminal_effects == [True]
    assert terminal_close_requests == [True]
    assert not window.isVisible()
    _dispose_window(window, app)


def test_qt_application_exit_has_no_direct_owner_or_private_registry_path() -> None:
    from movix.ui.qt import product_shell
    from movix.ui.qt import _workspace_exit_driver

    source = inspect.getsource(product_shell)
    close_source = inspect.getsource(product_shell.WorkspaceWindow.closeEvent)
    request_source = inspect.getsource(product_shell.WorkspaceWindow.request_exit)
    resume_source = inspect.getsource(product_shell.WorkspaceWindow._run_exit_dialog)

    assert "._pending_exit" not in source
    assert "._exit_journal" not in source
    assert "._workspace.exit_workspace(" not in source
    assert "_close_index" not in close_source
    assert ".exit_workspace(" not in request_source
    assert ".continue_lifecycle(" not in resume_source
    assert "_command_router.dispatch" in request_source
    assert "_exit_driver.submit" in resume_source
    assert "router.continue_pending" in inspect.getsource(_workspace_exit_driver)


def test_exit_dialog_renders_public_dependency_and_task_dtos_and_builds_exact_plan(
    tmp_path: Path,
) -> None:
    """DTO consumption coverage; this does not claim real task runtime wiring."""
    app = _app()
    from movix.app import (
        ExitAggregateDecision,
        ExitLifecycleDependencyAction,
        ExitLifecycleDependencyObservation,
        ExitTabDecision,
        ExitTabObservation,
        ExitTaskAction,
        ExitTaskKind,
        ExitTaskObservation,
        ExitTaskPhase,
        ProjectSessionStatus,
        WorkspaceOperationKind,
    )
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt._workspace_exit_dialog import _WorkspaceExitDialog

    dependency = ExitLifecycleDependencyObservation(
        "save-operation-b",
        WorkspaceOperationKind.SAVE_PROJECT,
        ProjectSessionStatus.SAVING,
        "Saving B",
        "Wait for the existing Save to publish safely.",
        (ExitLifecycleDependencyAction.WAIT,),
    )
    wait_task = ExitTaskObservation(
        "export-a",
        ExitTaskKind.EXPORT,
        ExitTaskPhase.RUNNING,
        "Export A",
        "Encoding",
        (ExitTaskAction.WAIT, ExitTaskAction.CANCEL),
        (
            (ExitTaskAction.WAIT, "Keep waiting for Export A."),
            (ExitTaskAction.CANCEL, "Request cooperative cancellation."),
        ),
    )
    explicit_task = ExitTaskObservation(
        "ai-c",
        ExitTaskKind.AI,
        ExitTaskPhase.CANDIDATE_READY,
        "AI candidate C",
        "Ready to apply",
        (ExitTaskAction.ABANDON,),
        ((ExitTaskAction.ABANDON, "Abandon the unapplied candidate."),),
    )

    def tab(
        name: str,
        *,
        dirty: bool,
        dependency=None,
        tasks=(),
    ):
        slug = name.lower()
        return ExitTabObservation(
            f"tab-{slug}",
            f"session-{slug}",
            1,
            2,
            f"runtime-{slug}",
            3,
            4,
            name,
            (tmp_path / f"{slug}.movix").resolve(),
            dirty,
            slug * 64 if len(slug) == 1 else "a" * 64,
            dependency is not None,
            ()
            if dependency is not None or not dirty
            else (ExitTabDecision.SAVE, ExitTabDecision.DISCARD),
            dependency,
            tasks,
        )

    decision = ExitAggregateDecision(
        "decision-exit",
        "operation-exit",
        "workspace-exit",
        (
            tab("A", dirty=True, tasks=(wait_task,)),
            tab("B", dirty=True, dependency=dependency),
            tab("C", dirty=False, tasks=(explicit_task,)),
        ),
    )
    dialog = _WorkspaceExitDialog(decision)
    dialog.show()
    app.processEvents()

    assert dialog.summary_tree.topLevelItemCount() == 3
    assert dialog.summary_tree.topLevelItem(0).text(0) == "A"
    assert dialog.summary_tree.topLevelItem(0).text(1) == "dirty"
    assert dialog.summary_tree.topLevelItem(1).child(0).text(3) == "Wait"
    assert "AI" in dialog.summary_tree.topLevelItem(2).child(0).text(0)
    assert not dialog._continue_button.isEnabled()
    assert (
        ExitTabDecision(dialog._tab_actions["tab-a"].currentData())
        is ExitTabDecision.SAVE
    )
    assert (
        ExitTaskAction(
            dialog._task_actions[("tab-a", "export-a")].currentData()
        )
        is ExitTaskAction.WAIT
    )
    first_editor = dialog._tab_actions["tab-a"]
    assert app.focusWidget() is first_editor
    QTest.keyClick(first_editor, Qt.Key.Key_End)
    QTest.keyClick(first_editor, Qt.Key.Key_Tab)
    assert app.focusWidget() is dialog._task_actions[("tab-a", "export-a")]
    dialog.set_tab_decision("tab-a", ExitTabDecision.DISCARD)
    dialog.set_task_action("tab-c", "ai-c", ExitTaskAction.ABANDON)
    assert dialog._continue_button.isEnabled()

    plan = dialog.build_plan()
    assert (plan.workspace_id, plan.operation_id, plan.decision_id) == (
        decision.workspace_id,
        decision.operation_id,
        decision.decision_id,
    )
    assert [(item.tab_id, item.decision) for item in plan.tab_items] == [
        ("tab-a", ExitTabDecision.DISCARD)
    ]
    assert [item.owner_operation_id for item in plan.lifecycle_items] == [
        "save-operation-b"
    ]
    assert [(item.task_observation_id, item.action) for item in plan.task_items] == [
        ("export-a", ExitTaskAction.WAIT),
        ("ai-c", ExitTaskAction.ABANDON),
    ]
    dialog.deleteLater()
    app.processEvents()


def test_aggregate_exit_return_keeps_all_tabs_dirty_and_restores_focus(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId, WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    for name in ("a", "b", "c"):
        window.new_project((tmp_path / f"{name}.movix").resolve())
    a, b, c = window.workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_280)
    _dirty_tab(window, b.tab_id, width=1_024)
    window.show()
    window.tab_widget.setFocus()
    app.processEvents()
    records = []
    scripts = [{"accepted": False}]
    _install_scripted_exit_dialog(window, scripts, records)
    dispatched = []
    continued = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continued.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)

    window._actions["exit"].trigger()
    _wait_until(
        lambda: len(continued) == 1
        and window.workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    state = window.workspace.observe()
    assert len(records) == 1
    assert len(dispatched) == 1
    assert dispatched[0].command_id is CommandId.APPLICATION_EXIT
    assert dispatched[0].target is None
    assert len(continued) == 1 and continued[0][1].cancel
    assert [tab.tab_id for tab in records[0]["decision"].tabs] == [
        a.tab_id,
        b.tab_id,
        c.tab_id,
    ]
    assert state.status is WorkspaceStatus.ACTIVE
    assert [tab.is_dirty for tab in state.tabs] == [True, True, False]
    assert window.tab_widget.count() == 3
    assert window.isVisible()
    assert window._page_host.currentWidget() is window.tab_widget
    assert app.focusWidget() is not None
    assert app.focusWidget().window() is window
    _dispose_window(window, app)


def test_mixed_save_discard_uses_frozen_tabs_after_current_switch_and_closes_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import ExitTabDecision, WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    for name in ("a", "b", "c"):
        window.new_project((tmp_path / f"{name}.movix").resolve())
    a, b, c = window.workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_280)
    _dirty_tab(window, b.tab_id, width=1_024)
    b_before = b.path.read_bytes()
    records = []

    def configure(dialog):
        dialog.set_tab_decision(a.tab_id, ExitTabDecision.SAVE)
        dialog.set_tab_decision(b.tab_id, ExitTabDecision.DISCARD)
        window.tab_widget.setCurrentWidget(window._tabs_by_id[c.tab_id].page)
        app.processEvents()

    _install_scripted_exit_dialog(
        window,
        [{"accepted": True, "configure": configure}],
        records,
    )
    terminal_close_calls = []
    terminal_close = window._request_terminal_close_once

    def record_terminal_close():
        terminal_close_calls.append(True)
        return terminal_close()

    monkeypatch.setattr(window, "_request_terminal_close_once", record_terminal_close)
    dispatch_calls = []
    dispatch = window._command_router.dispatch

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    window.show()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.CLOSED
        and not window._exit_driver.active
        and not window.isVisible()
    )

    assert len(dispatch_calls) == 2
    assert dispatch_calls[1].invocation_id == dispatch_calls[0].invocation_id
    assert len(records) == 1
    plan = records[0]["plan"]
    assert [(item.tab_id, item.decision) for item in plan.tab_items] == [
        (a.tab_id, ExitTabDecision.SAVE),
        (b.tab_id, ExitTabDecision.DISCARD),
    ]
    assert a.path.read_bytes() != b_before
    assert b.path.read_bytes() == b_before
    assert window.workspace.observe().status is WorkspaceStatus.CLOSED
    assert terminal_close_calls == [True]
    assert window._page_host.currentWidget() is window.tab_widget
    assert not window.isVisible()
    _dispose_window(window, app)


def test_exit_modal_reentrancy_does_not_dispatch_or_close_tabs_twice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "dirty.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    records = []

    def reenter(_dialog):
        window._actions["exit"].trigger()
        window.close()

    _install_scripted_exit_dialog(
        window,
        [{"accepted": False, "configure": reenter}],
        records,
    )
    dispatch_calls = []
    dispatch = window._command_router.dispatch

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    def close_tab_forbidden(*_args, **_kwargs):
        raise AssertionError("application Exit must not route through Close Tab")

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window, "_close_index", close_tab_forbidden)
    window.show()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: window.workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    assert len(dispatch_calls) == 1
    assert len(records) == 1
    assert window.workspace.observe().status is WorkspaceStatus.ACTIVE
    assert window.workspace.observe().tabs[0].is_dirty
    assert window.isVisible()
    assert window._page_host.currentWidget() is window.tab_widget
    _dispose_window(window, app)


def test_lifecycle_qactions_dispatch_each_exact_command_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    from PySide6.QtWidgets import QDialog
    from movix.ui.qt._workspace_new_project import _NewProjectDialog

    window = WorkspaceWindow()
    new_target = (tmp_path / "action-new.movix").resolve()
    save_target = (tmp_path / "action-as.movix").resolve()

    class _NamedNewProjectDialog(_NewProjectDialog):
        def exec(self):
            self.location.setText(str(new_target.parent))
            self.name.setText(new_target.stem)
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(
        window,
        "_new_project_dialog_factory",
        _NamedNewProjectDialog,
    )
    monkeypatch.setattr(window, "_choose_save_path", lambda _title: save_target)
    dispatched = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    window._actions["new"].trigger()
    created_tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, created_tab.tab_id, width=1_280)
    window._actions["save"].trigger()
    window._actions["save_as"].trigger()
    window._actions["close"].trigger()
    app.processEvents()

    assert [item.command_id for item in dispatched] == [
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_SAVE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.DOCUMENT_CLOSE,
    ]
    assert dispatched[0].target is None
    assert all(item.target is not None for item in dispatched[1:])
    assert not window._lifecycle_driver.active
    _dispose_window(window, app)


def test_save_product_menu_and_shortcut_each_dispatch_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "entry-save.movix").resolve())
    dispatched = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    file_menu = window._window_chrome.file_menu
    menu_save = next(
        action for action in file_menu.actions() if action is window._actions["save"]
    )

    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    menu_save.trigger()
    assert len(dispatched) == 1
    _dirty_tab(window, tab.tab_id, width=1_024)
    menu_save.trigger()
    assert len(dispatched) == 2
    _dirty_tab(window, tab.tab_id, width=960)
    window.show()
    window.activateWindow()
    window.setFocus()
    app.processEvents()
    QTest.keyClick(
        window,
        Qt.Key.Key_S,
        Qt.KeyboardModifier.ControlModifier,
    )
    app.processEvents()

    assert len(dispatched) == 3
    assert all(item.command_id is CommandId.DOCUMENT_SAVE for item in dispatched)
    _dispose_window(window, app)


def test_save_as_chooser_and_result_remain_bound_to_origin_a_after_switch_to_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    _new_named_project(window, tmp_path / "origin-a.movix", "Origin A")
    _new_named_project(window, tmp_path / "current-b.movix", "Current B")
    a, b = window.workspace.observe().tabs
    preview_a = window._tabs_by_id[a.tab_id].preview_runtime
    preview_b = window._tabs_by_id[b.tab_id].preview_runtime
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    preview_a_before = preview_a.observe_preview()
    preview_b_before = preview_b.observe_preview()
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()
    titles = []
    save_as_path = (tmp_path / "origin-a-copy.movix").resolve()

    def choose(title):
        titles.append(title)
        window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
        app.processEvents()
        return save_as_path

    monkeypatch.setattr(window, "_choose_save_path", choose)
    result = window.save_current_as()
    _wait_until(lambda: preview_a.coordinator is not None)

    assert result is not None and result.status.value == "committed"
    assert titles == ['Save "Origin A" As']
    state = window.workspace.observe()
    refreshed_a = next(tab for tab in state.tabs if tab.tab_id == a.tab_id)
    refreshed_b = next(tab for tab in state.tabs if tab.tab_id == b.tab_id)
    assert refreshed_a.path == save_as_path
    assert refreshed_b.path == b.path
    assert refreshed_a.display_name == "Origin A"
    assert refreshed_b.display_name == "Current B"
    project_a = window.workspace.get_project_session(
        tab_id=a.tab_id, session_id=a.session_id
    ).observe().project
    assert project_a.name == "Origin A"
    a_index = window.tab_widget.indexOf(window._tabs_by_id[a.tab_id].page)
    assert window.tab_widget.tabText(a_index) == "Origin A"
    assert window._tabs_by_id[a.tab_id].preview_runtime is preview_a
    assert window._tabs_by_id[b.tab_id].preview_runtime is preview_b
    assert preview_a.project_path == save_as_path
    assert preview_b.project_path == b.path
    assert preview_a.observe_preview() == preview_a_before
    assert preview_b.observe_preview() == preview_b_before
    assert state.current_tab_id == b.tab_id
    assert window._last_lifecycle_result.origin.target.tab_id == a.tab_id
    _dispose_window(window, app)


def test_save_as_preserves_core_issued_media_target_without_replacing_runtime(
    tmp_path: Path,
) -> None:
    app = _app()
    from fractions import Fraction

    from movix.core import (
        FrameRate,
        ProgramCanvas,
        ProgramSettings,
        Time,
        VideoStream,
    )
    from movix.core import Project
    from movix.ui.qt import WorkspaceWindow

    directory_a = tmp_path / "project-a"
    directory_b = tmp_path / "project-b"
    directory_a.mkdir()
    directory_b.mkdir()
    media_path = (directory_a / "camera.mp4").resolve()
    media_path.write_bytes(b"source")
    source = (directory_a / "relative.movix").resolve()
    target = (directory_b / "relative.movix").resolve()
    project = Project.create(
        name="Save As",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(30, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="save-as-project",
        sequence_id="save-as-sequence",
        timeline_id="save-as-timeline",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target(media_path),
        streams=(VideoStream(id="video-1", duration=Time.seconds(1)),),
    )
    project.save_json(str(source))

    window = WorkspaceWindow()
    opened = window.open_project(source)
    assert opened is not None and opened.status.value == "committed"
    tab = window.workspace.observe().tabs[0]
    runtime = window._tabs_by_id[tab.tab_id].preview_runtime
    before = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    ).observe()
    before_target = before.project.get_asset("asset-1").semantic_media_target

    saved = window.save_current_as(target)

    assert saved is not None and saved.status.value == "committed"
    refreshed = window.workspace.observe().tabs[0]
    same_runtime = window._tabs_by_id[tab.tab_id].preview_runtime
    assert refreshed.path == target
    assert same_runtime is runtime
    assert runtime.project_path == target
    after = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    ).observe()
    assert after.project.get_asset("asset-1").semantic_media_target == before_target
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history == before.editing.history
    assert after.state.is_dirty == before.state.is_dirty
    assert not hasattr(runtime._video_decoder, "_project_directory")
    runtime.teardown_preview()
    _dispose_window(window, app)


def test_save_worker_keeps_qt_heartbeat_and_exact_a_origin_after_switch_to_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.app import Workspace
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "worker-a.movix").resolve())
    window.new_project((tmp_path / "worker-b.movix").resolve())
    a, b = workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_401)
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()

    entered = threading.Event()
    release = threading.Event()
    worker_threads = []
    prepare = storage.prepare_publication

    def blocking_prepare(request):
        worker_threads.append(threading.get_ident())
        entered.set()
        assert release.wait(timeout=5)
        return prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    callback_threads = []
    callback = window._lifecycle_driver._result_callback

    def record_callback(job, result):
        callback_threads.append(threading.get_ident())
        callback(job, result)

    window._lifecycle_driver._result_callback = record_callback
    heartbeats = []

    def switch_and_release():
        heartbeats.append("tick")
        assert entered.is_set()
        window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
        release.set()

    QTimer.singleShot(30, switch_and_release)
    gui_thread = threading.get_ident()
    saved = window.save_current()

    assert saved is not None and saved.status.value == "committed"
    assert heartbeats == ["tick"]
    assert worker_threads and all(value != gui_thread for value in worker_threads)
    assert callback_threads == [gui_thread]
    assert window._last_lifecycle_result.origin.target.tab_id == a.tab_id
    state = workspace.observe()
    assert state.current_tab_id == b.tab_id
    assert not next(tab for tab in state.tabs if tab.tab_id == a.tab_id).is_dirty
    assert not window._lifecycle_driver.active
    _wait_until(
        lambda: not any(
            thread.name.startswith("movix-workspace-lifecycle")
            for thread in threading.enumerate()
        )
    )
    _dispose_window(window, app)


def test_noncurrent_tab_close_button_keeps_clicked_origin_after_current_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt._message_dialog import _MessageDialog
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    _new_named_project(window, tmp_path / "close-a.movix", "Close Origin A")
    _new_named_project(window, tmp_path / "close-b.movix", "Close Current B")
    a, b = window.workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_402)
    window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
    app.processEvents()
    prompt = {}

    def choose_discard(_parent, **kwargs):
        prompt.update(
            title=kwargs["title"], text=kwargs["message"],
            default=kwargs["default"],
        )
        return "discard"

    monkeypatch.setattr(
        _MessageDialog,
        "choose",
        choose_discard,
    )
    dispatched = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatched.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    a_index = window.tab_widget.indexOf(window._tabs_by_id[a.tab_id].page)
    assert window._close_index(a_index)
    state = window.workspace.observe()
    assert dispatched == [dispatched[0]]
    assert dispatched[0].command_id is CommandId.DOCUMENT_CLOSE
    assert dispatched[0].target.tab_id == a.tab_id
    assert tuple(tab.tab_id for tab in state.tabs) == (b.tab_id,)
    assert state.current_tab_id == b.tab_id
    assert a.display_name in prompt["title"]
    assert a.display_name in prompt["text"]
    assert str(a.path) in prompt["text"]
    assert "save this project, then close it" in prompt["text"]
    assert "discard its unsaved changes, then close it" in prompt["text"]
    assert "keep this project open" in prompt["text"]
    assert prompt["default"] == "save"
    _dispose_window(window, app)


def test_active_task_close_names_origin_and_dialog_close_returns_to_editing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.ui.qt._message_dialog import _MessageDialog
    from movix.app import CloseTaskAction, CloseTaskDecision
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    _new_named_project(window, tmp_path / "task-origin-a.movix", "Task Origin A")
    _new_named_project(window, tmp_path / "task-current-b.movix", "Task Current B")
    a, b = window.workspace.observe().tabs
    window.tab_widget.setCurrentWidget(window._tabs_by_id[b.tab_id].page)
    app.processEvents()
    decision = CloseTaskDecision(
        "task-close-decision",
        "task-close-operation",
        a.tab_id,
        a.session_id,
        a.tab_revision,
        a.session_revision,
        a.runtime_id,
        a.runtime_revision,
        a.runtime_generation,
        "task-observation",
        (CloseTaskAction.WAIT, CloseTaskAction.RETURN_TO_EDITING),
    )
    captured = {"buttons": []}
    def dismiss_dialog(_parent, **kwargs):
        captured.update(
            title=kwargs["title"], text=kwargs["message"],
            buttons=[action.label for action in kwargs["actions"]],
        )
        return None

    monkeypatch.setattr(_MessageDialog, "choose", dismiss_dialog)

    action = window._choose_close_task_action(decision, a)

    assert action is CloseTaskAction.RETURN_TO_EDITING
    assert a.display_name in captured["title"]
    assert a.display_name in captured["text"]
    assert str(a.path) in captured["text"]
    assert "wait for the active task to finish" in captured["text"]
    assert "keep this project open" in captured["text"]
    assert captured["buttons"] == ["Wait", "Return to Editing"]
    assert "Cancel Task" not in captured["text"]
    assert window.workspace.observe().current_tab_id == b.tab_id
    _dispose_window(window, app)


def test_existing_save_terminal_delivers_fresh_exit_projection_to_qt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.app import ExitTabDecision, Workspace, WorkspaceStatus
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "existing-save-a.movix").resolve())
    window.new_project((tmp_path / "existing-save-b.movix").resolve())
    a, b = workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_421)
    _dirty_tab(window, b.tab_id, width=1_422)
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()

    entered = threading.Event()
    release = threading.Event()
    prepare = storage.prepare_publication

    def blocking_a_prepare(request):
        if request.target == a.path:
            entered.set()
            assert release.wait(timeout=5)
        return prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_a_prepare)
    records = []

    def configure(dialog):
        dialog.set_tab_decision(b.tab_id, ExitTabDecision.DISCARD)

    _install_scripted_exit_dialog(
        window,
        [{"accepted": True, "configure": configure}],
        records,
    )
    lifecycle_results = []
    callback = window._lifecycle_driver._result_callback

    def record_lifecycle(job, result):
        lifecycle_results.append(result)
        callback(job, result)

    window._lifecycle_driver._result_callback = record_lifecycle

    def request_exit_after_save_admission():
        assert entered.is_set()
        window.request_exit()
        QTimer.singleShot(30, release.set)

    QTimer.singleShot(20, request_exit_after_save_admission)
    saved = window.save_current()
    _wait_until(
        lambda: workspace.observe().status is WorkspaceStatus.CLOSED
        and not window._exit_driver.active
    )

    assert saved is not None
    save_result = next(
        result
        for result in lifecycle_results
        if result.command_id.value == "document.save"
    )
    assert save_result.lifecycle_result is saved
    assert save_result.lifecycle_result.workspace_state.exit_delivery is not None
    assert save_result.lifecycle_result.workspace_state.exit_delivery.operation_id == (
        records[0]["decision"].operation_id
    )
    assert save_result.origin.target.tab_id == a.tab_id
    assert not save_result.lifecycle_result.workspace_state.tabs[0].is_dirty
    assert len(records) == 1
    _dispose_window(window, app)


def test_save_as_modal_reentrancy_does_not_dispatch_twice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "modal-origin.movix").resolve())
    dispatches = []
    dispatch = window._command_router.dispatch

    def record(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    chooser_calls = 0

    def reentrant_chooser(_title):
        nonlocal chooser_calls
        chooser_calls += 1
        if chooser_calls == 1:
            window._actions["save_as"].trigger()
        return (tmp_path / "modal-target.movix").resolve()

    monkeypatch.setattr(window, "_choose_save_path", reentrant_chooser)
    result = window.save_current_as()

    assert result is not None
    assert chooser_calls == 1
    assert [item.command_id for item in dispatches] == [CommandId.DOCUMENT_SAVE_AS]
    _dispose_window(window, app)


def test_save_failure_and_save_as_conflict_preserve_exact_origin_state(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import CommandResultStatus, Workspace
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    _new_named_project(window, tmp_path / "failure-a.movix", "Failure A")
    _new_named_project(window, tmp_path / "failure-b.movix", "Failure B")
    a, b = workspace.observe().tabs
    preview_a = window._tabs_by_id[a.tab_id].preview_runtime
    preview_b = window._tabs_by_id[b.tab_id].preview_runtime
    _dirty_tab(window, a.tab_id, width=1_431)
    _wait_until(lambda: preview_a.coordinator is not None)
    _wait_until(lambda: preview_b.coordinator is not None)
    preview_observations = (
        preview_a.observe_preview(),
        preview_b.observe_preview(),
    )
    window.tab_widget.setCurrentWidget(window._tabs_by_id[a.tab_id].page)
    app.processEvents()
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)

    assert window.save_current() is None
    failed = window._last_lifecycle_result
    assert failed is not None and failed.status is CommandResultStatus.OWNER_ERROR
    after_failure = next(tab for tab in workspace.observe().tabs if tab.tab_id == a.tab_id)
    assert after_failure.is_dirty
    assert after_failure.path == a.path
    assert preview_a.project_path == a.path
    assert preview_b.project_path == b.path
    assert (preview_a.observe_preview(), preview_b.observe_preview()) == preview_observations
    failure_message = window.statusBar().currentMessage()
    assert a.display_name in failure_message
    assert str(a.path) in failure_message
    assert "remains open" in failure_message
    assert "still dirty" in failure_message
    assert "disk" not in failure_message.lower()

    # The failure becomes durable per-tab attention instead of a message that
    # silently expires: the tab marks it, the tooltip keeps the exact reason,
    # the titlebar save status stops claiming the tab is merely dirty, and the
    # status bar keeps the explanation while this tab is current.
    runtime_a = window._tabs_by_id[a.tab_id]
    runtime_b = window._tabs_by_id[b.tab_id]
    assert runtime_a.save_failure_message == failure_message
    assert runtime_b.save_failure_message is None
    assert window.statusBar().currentMessage() == failure_message
    index_a = window._tabs.indexOf(runtime_a.page)
    assert window._tabs.tabText(index_a).endswith(" !")
    tooltip = window._tabs.tabToolTip(index_a)
    assert str(a.path) in tooltip
    assert failure_message in tooltip
    assert (
        window._window_chrome.titlebar.save_status.text()
        == "Save failed - unsaved changes remain"
    )
    # Switching away never transfers the failure to the other tab, and coming
    # back restores the same reason without dispatching anything.
    window.tab_widget.setCurrentWidget(runtime_b.page)
    app.processEvents()
    assert window._tabs_by_id[b.tab_id].save_failure_message is None
    assert window.statusBar().currentMessage() == ""
    window.tab_widget.setCurrentWidget(runtime_a.page)
    app.processEvents()
    assert window.statusBar().currentMessage() == failure_message

    # A transient notice may cover the explanation, but the current tab's own
    # durable attention returns when that notice expires.
    window.statusBar().showMessage("Transient workspace notice", 50)
    app.processEvents()
    assert window.statusBar().currentMessage() == "Transient workspace notice"
    _wait_until(
        lambda: window.statusBar().currentMessage() == failure_message
    )

    assert window.save_current_as(b.path) is None
    conflicted = window._last_lifecycle_result
    assert conflicted is not None
    assert conflicted.status is CommandResultStatus.DIALOG_REQUIRED
    assert conflicted.operation_error is not None
    after_conflict = next(tab for tab in workspace.observe().tabs if tab.tab_id == a.tab_id)
    assert after_conflict.is_dirty
    assert after_conflict.path == a.path
    assert next(tab for tab in workspace.observe().tabs if tab.tab_id == b.tab_id).path == b.path
    assert preview_a.project_path == a.path
    assert preview_b.project_path == b.path
    assert (preview_a.observe_preview(), preview_b.observe_preview()) == preview_observations
    conflict_message = window.statusBar().currentMessage()
    assert a.display_name in conflict_message
    assert str(a.path) in conflict_message
    assert "remains open" in conflict_message
    assert "still dirty" in conflict_message
    _dispose_window(window, app)


def test_successful_save_clears_the_per_tab_failure_attention(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import Workspace
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import (
        _FakePreparedProjectPublicationStorage,
    )
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage, _identity_port=storage.identity_port
    )
    window = WorkspaceWindow(workspace)
    try:
        _new_named_project(window, tmp_path / "attention.movix", "Attention")
        tab = workspace.observe().tabs[0]
        runtime = window._tabs_by_id[tab.tab_id]
        _dirty_tab(window, tab.tab_id, width=1_431)
        storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
        assert window.save_current() is None
        app.processEvents()
        assert runtime.save_failure_message is not None
        assert window.statusBar().currentMessage() == (
            runtime.save_failure_message
        )
        index = window._tabs.indexOf(runtime.page)
        assert window._tabs.tabText(index).endswith(" !")
        assert (
            window._window_chrome.titlebar.save_status.text()
            == "Save failed - unsaved changes remain"
        )
        saved = window.save_current()
        assert saved is not None
        app.processEvents()
        assert runtime.save_failure_message is None
        assert window.statusBar().currentMessage() == ""
        assert not window._tabs.tabText(index).endswith(" !")
        assert window._window_chrome.titlebar.save_status.text() == "Saved"
        current = workspace.observe().tabs[0]
        assert not current.is_dirty
        assert window._tabs.tabToolTip(index) == (
            f"{current.display_name}\n{current.path}"
        )
    finally:
        _dispose_window(window, app)


def test_closing_the_failed_tab_clears_its_status_bar_attention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import Workspace
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import (
        _FakePreparedProjectPublicationStorage,
    )
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._message_dialog import _MessageDialog

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage, _identity_port=storage.identity_port
    )
    window = WorkspaceWindow(workspace)
    try:
        _new_named_project(window, tmp_path / "failed-a.movix", "Failed A")
        _new_named_project(window, tmp_path / "failed-b.movix", "Failed B")
        a, b = workspace.observe().tabs
        runtime_a = window._tabs_by_id[a.tab_id]
        window.tab_widget.setCurrentWidget(runtime_a.page)
        app.processEvents()
        _dirty_tab(window, a.tab_id, width=1_431)
        storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
        assert window.save_current() is None
        app.processEvents()
        failure_message = window.statusBar().currentMessage()
        assert failure_message
        assert runtime_a.save_failure_message == failure_message

        monkeypatch.setattr(
            _MessageDialog,
            "choose",
            lambda _parent, **_kwargs: "discard",
        )
        assert window.close_current()
        app.processEvents()
        assert a.tab_id not in window._tabs_by_id
        assert workspace.observe().current_tab_id == b.tab_id
        assert window.statusBar().currentMessage() == ""
        assert window._tabs_by_id[b.tab_id].save_failure_message is None
    finally:
        _dispose_window(window, app)


def test_save_as_cancel_does_not_dispatch_or_change_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import CommandResultStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "cancel-as.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    preview = window._tabs_by_id[tab.tab_id].preview_runtime
    preview_observation = preview.observe_preview()
    dispatches = []
    continuations = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continuations.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    monkeypatch.setattr(window, "_choose_save_path", lambda _title: None)
    assert window.save_current_as() is None
    assert len(dispatches) == 1
    assert len(continuations) == 1
    assert window._last_lifecycle_result is not None
    assert (
        window._last_lifecycle_result.status
        is CommandResultStatus.DIALOG_CANCELLED
    )
    assert window.workspace.observe().tabs[0].path == tab.path
    assert preview.project_path == tab.path
    assert preview.observe_preview() == preview_observation
    _dispose_window(window, app)


def test_partial_save_failure_reopens_replacement_and_never_resaves_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import Workspace, WorkspaceStatus
    from movix.app.project_storage import _ProjectPublicationDisposition
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(
        _storage=storage,
        _identity_port=storage.identity_port,
    )
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "a.movix").resolve())
    window.new_project((tmp_path / "b.movix").resolve())
    a, b = workspace.observe().tabs
    _dirty_tab(window, a.tab_id, width=1_280)
    _dirty_tab(window, b.tab_id, width=1_024)
    storage.queue_outcome(_ProjectPublicationDisposition.PUBLISHED)
    storage.queue_outcome(_ProjectPublicationDisposition.NOT_PUBLISHED)
    prepared = []
    prepare_publication = storage.prepare_publication

    def record_prepare(request):
        prepared.append(request.target)
        return prepare_publication(request)

    monkeypatch.setattr(storage, "prepare_publication", record_prepare)
    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True},
            {"accepted": False},
        ],
        records,
    )
    dispatch_calls = []
    continue_calls = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continue_calls.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    window.show()
    window.tab_widget.setFocus()
    app.processEvents()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: len(continue_calls) == 2
        and workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    state = workspace.observe()
    assert len(dispatch_calls) == 1
    assert len(continue_calls) == 2
    assert continue_calls[0][0].origin == continue_calls[1][0].origin
    assert continue_calls[0][0].token != continue_calls[1][0].token
    assert len(records) == 2
    assert records[1]["error_message"] == "The project could not be saved."
    assert [tab.is_dirty for tab in records[1]["decision"].tabs] == [False, True]
    assert prepared == [a.path, b.path]
    assert state.status is WorkspaceStatus.ACTIVE
    assert [tab.is_dirty for tab in state.tabs] == [False, True]
    assert [tab.tab_id for tab in state.tabs] == [a.tab_id, b.tab_id]
    assert window.isVisible()
    assert app.focusWidget() is not None
    assert app.focusWidget().window() is window
    _dispose_window(window, app)


def test_exit_plan_invalid_reuses_outer_for_correctable_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import ExitWorkspacePlan, WorkspaceStatus
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "dirty.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)

    def invalid_plan(decision):
        return ExitWorkspacePlan(
            decision.workspace_id,
            decision.operation_id,
            decision.decision_id,
            (),
            (),
            (),
        )

    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True, "plan": invalid_plan},
            {"accepted": False},
        ],
        records,
    )
    dispatch_calls = []
    continue_calls = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatch_calls.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continue_calls.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    window.show()
    window._actions["exit"].trigger()
    _wait_until(
        lambda: len(continue_calls) == 2
        and window.workspace.observe().status is WorkspaceStatus.ACTIVE
        and not window._exit_driver.active
    )

    assert len(dispatch_calls) == 1
    assert len(continue_calls) == 2
    assert continue_calls[0][0] == continue_calls[1][0]
    assert len(records) == 2
    assert records[1]["error_message"]
    assert window.workspace.observe().status is WorkspaceStatus.ACTIVE
    assert window.workspace.observe().tabs[0].is_dirty
    assert window.isVisible()
    _dispose_window(window, app)


def test_wrong_exit_correlation_and_replay_have_no_owner_side_effect(
    tmp_path: Path,
) -> None:
    app = _app()
    from movix.app import (
        ContinueWorkspaceLifecycleRequest,
        WorkspaceContinuationRejectionCode,
        WorkspaceStatus,
    )
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.new_project((tmp_path / "dirty.movix").resolve())
    tab = window.workspace.observe().tabs[0]
    _dirty_tab(window, tab.tab_id, width=1_280)
    observed = {}
    records = []

    def reject_wrong_correlation(_dialog):
        state = window.workspace.observe()
        before = state.workspace_revision
        outer = window._exit_outer
        inner = state.exit_delivery.continuation
        assert outer is not None and inner is not None
        observed["outer"] = outer
        observed["inner"] = inner
        wrong = replace(inner, continuation_id="forged-exit-continuation")
        rejected = window._command_router.continue_pending(
            continuation=outer,
            payload=ContinueWorkspaceLifecycleRequest(wrong, cancel=True),
        )
        observed["wrong"] = rejected
        observed["revision"] = before
        assert window.workspace.observe().workspace_revision == before

    _install_scripted_exit_dialog(
        window,
        [{"accepted": False, "configure": reject_wrong_correlation}],
        records,
    )
    window.show()
    window._actions["exit"].trigger()
    app.processEvents()

    wrong = observed["wrong"]
    assert wrong.continuation_rejection is not None
    assert (
        wrong.continuation_rejection.code
        is WorkspaceContinuationRejectionCode.MISMATCH
    )
    assert window.workspace.observe().status is WorkspaceStatus.ACTIVE
    revision = window.workspace.observe().workspace_revision
    replay = window._command_router.continue_pending(
        continuation=observed["outer"],
        payload=ContinueWorkspaceLifecycleRequest(
            observed["inner"],
            cancel=True,
        ),
    )
    assert replay.continuation_rejection is not None
    assert window.workspace.observe().workspace_revision == revision
    assert window.workspace.observe().tabs[0].is_dirty
    assert window._page_host.currentWidget() is window.tab_widget
    _dispose_window(window, app)


def test_blocking_exit_publish_keeps_qt_responsive_and_routes_execution_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from PySide6.QtCore import QTimer
    from movix.app import (
        CommandResultStatus,
        Workspace,
        WorkspaceLifecyclePendingKind,
        WorkspaceStatus,
    )
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "blocking-a.movix").resolve())
    window.new_project((tmp_path / "blocking-b.movix").resolve())
    first, second = workspace.observe().tabs
    _dirty_tab(window, first.tab_id, width=1_280)
    _dirty_tab(window, second.tab_id, width=1_024)

    publish_entered = threading.Event()
    release_publish = threading.Event()
    publications = []
    real_publish = storage.publish_prepared

    def blocking_publish(plan):
        publications.append(plan.target)
        publish_entered.set()
        assert release_publish.wait(timeout=5)
        return real_publish(plan)

    monkeypatch.setattr(storage, "publish_prepared", blocking_publish)
    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True},
            {"accepted": False},
        ],
        records,
    )
    dispatches = []
    calls = []
    results = []
    worker_threads = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        calls.append((continuation, payload))
        worker_threads.append(threading.get_ident())
        result = continue_pending(continuation=continuation, payload=payload)
        results.append((payload, result))
        return result

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    gui_thread = threading.get_ident()
    callback_threads = []
    result_callback = window._exit_driver._result_callback

    def record_result_callback(kind, result):
        callback_threads.append(threading.get_ident())
        return result_callback(kind, result)

    window._exit_driver._result_callback = record_result_callback
    heartbeats = []
    heartbeat = QTimer(window)
    heartbeat.setInterval(5)
    heartbeat.timeout.connect(lambda: heartbeats.append(threading.get_ident()))
    heartbeat.start()
    window.show()

    try:
        window._actions["exit"].trigger()
        _wait_until(lambda: publish_entered.is_set())
        heartbeat_at_block = len(heartbeats)
        _wait_until(lambda: len(heartbeats) > heartbeat_at_block)
        _wait_until(
            lambda: len(results) >= 1
            and workspace.observe().exit_delivery is not None
            and workspace.observe().exit_delivery.continuation_claimed
        )
        assert window.isVisible()
        assert workspace.observe().status is not WorkspaceStatus.CLOSED
        assert heartbeats and all(item == gui_thread for item in heartbeats)
        assert len(records) == 2 and records[1]["return_only"]

        window._actions["exit"].trigger()
        window.close()
        _spin_qt_events(75)
        assert len(dispatches) == 1
        assert len(calls) == 2

        release_publish.set()
        _wait_until(
            lambda: workspace.observe().status is WorkspaceStatus.ACTIVE
            and not window._exit_driver.active
        )
    finally:
        release_publish.set()

    plan_result = next(result for request, result in results if request.exit_plan is not None)
    return_result = next(result for request, result in results if request.cancel)
    assert plan_result.status is CommandResultStatus.DIALOG_CANCELLED
    assert return_result.status is CommandResultStatus.PENDING
    assert return_result.lifecycle_result.pending_kind is (
        WorkspaceLifecyclePendingKind.CHILD_TERMINAL
    )
    assert calls[0][0] == calls[1][0]
    assert all(item != gui_thread for item in worker_threads)
    assert callback_threads and all(item == gui_thread for item in callback_threads)
    assert [tab.is_dirty for tab in workspace.observe().tabs] == [False, True]
    assert publications == [first.path]
    assert window.isVisible()
    assert window._exit_driver._executor is None
    _wait_until(
        lambda: not any(
            thread.name.startswith("movix-workspace-exit") and thread.is_alive()
            for thread in threading.enumerate()
        )
    )
    heartbeat.stop()
    _dispose_window(window, app)


def test_keep_waiting_suppresses_repeat_until_user_requests_same_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    from movix.app import Workspace, WorkspaceStatus
    from movix.app.project_storage_fakes import _FakePreparedProjectPublicationStorage
    from movix.ui.qt import WorkspaceWindow

    storage = _FakePreparedProjectPublicationStorage()
    workspace = Workspace(_storage=storage, _identity_port=storage.identity_port)
    window = WorkspaceWindow(workspace)
    window.new_project((tmp_path / "waiting-a.movix").resolve())
    window.new_project((tmp_path / "waiting-b.movix").resolve())
    first, second = workspace.observe().tabs
    _dirty_tab(window, first.tab_id, width=1_280)
    _dirty_tab(window, second.tab_id, width=1_024)

    prepare_entered = threading.Event()
    release_prepare = threading.Event()
    real_prepare = storage.prepare_publication

    def blocking_prepare(request):
        prepare_entered.set()
        assert release_prepare.wait(timeout=5)
        return real_prepare(request)

    monkeypatch.setattr(storage, "prepare_publication", blocking_prepare)
    records = []
    _install_scripted_exit_dialog(
        window,
        [
            {"accepted": True},
            {"accepted": True},
            {"accepted": False},
        ],
        records,
    )
    dispatches = []
    continuations = []
    dispatch = window._command_router.dispatch
    continue_pending = window._command_router.continue_pending

    def record_dispatch(invocation):
        dispatches.append(invocation)
        return dispatch(invocation)

    def record_continue(*, continuation, payload):
        continuations.append((continuation, payload))
        return continue_pending(continuation=continuation, payload=payload)

    monkeypatch.setattr(window._command_router, "dispatch", record_dispatch)
    monkeypatch.setattr(window._command_router, "continue_pending", record_continue)
    window.show()

    try:
        window._actions["exit"].trigger()
        _wait_until(lambda: prepare_entered.is_set() and len(records) == 2)
        assert records[1]["return_only"]
        _spin_qt_events(100)
        assert len(records) == 2
        assert len(continuations) == 1

        window.request_exit()
        _wait_until(
            lambda: len(records) == 3
            and workspace.observe().exit_delivery is not None
            and workspace.observe().exit_delivery.continuation_claimed
        )
        assert records[2]["return_only"]
        assert len(dispatches) == 1
        assert len(continuations) == 2
        assert continuations[0][0] == continuations[1][0]

        release_prepare.set()
        _wait_until(
            lambda: workspace.observe().status is WorkspaceStatus.ACTIVE
            and not window._exit_driver.active
        )
    finally:
        release_prepare.set()

    assert [tab.is_dirty for tab in workspace.observe().tabs] == [False, True]
    assert window.isVisible()
    _dispose_window(window, app)


def _single_ready_export_window(tmp_path, monkeypatch, name: str):
    app = _app()
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.export import FakeExportBackend
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._workspace_export import _WorkspaceExportRuntime

    window = WorkspaceWindow()
    backends: dict[str, FakeExportBackend] = {}

    def runtime_factory(**kwargs):
        backend = FakeExportBackend(auto_complete=False)
        backends[kwargs["tab_id"]] = backend
        return _WorkspaceExportRuntime(
            **kwargs,
            backend=backend,
            poll_interval_ms=5,
        )

    window._export_runtime_factory = runtime_factory
    settings = ProgramSettings(
        FrameRate(25),
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
    )
    path = _media_ready_video_compiled_path(
        tmp_path / f"{name}.movix",
        project_id=f"project-{name}",
        sequence_id=f"sequence-{name}",
        program_settings=settings,
    )
    opened = window.open_project(path)
    assert opened is not None and opened.status.value == "committed"
    state = window.workspace.observe()
    tab = state.tabs[0]
    window.tab_widget.setCurrentWidget(window._tabs_by_id[tab.tab_id].page)
    runtime = window._tabs_by_id[tab.tab_id]
    panel = window._open_export_panel()
    assert panel is not None
    return app, window, tab, runtime, backends


def test_export_confirm_race_rejects_stale_target_from_real_action_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import CommandResultStatus

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "race",
    )
    target = (tmp_path / "race.mp4").resolve()
    target.write_bytes(b"object-a")
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)

    def racing_confirm(path, *, changed: bool = False) -> bool:
        assert changed is False
        target.write_bytes(b"object-b-external")
        return True

    monkeypatch.setattr(
        window,
        "_confirm_exact_export_overwrite",
        racing_confirm,
    )
    results = []
    original_continue = window._command_router.continue_pending

    def capture_continue(*, continuation, payload):
        result = original_continue(continuation=continuation, payload=payload)
        results.append(result)
        return result

    monkeypatch.setattr(
        window._command_router,
        "continue_pending",
        capture_continue,
    )
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        assert backends[tab.tab_id].requests == ()
        assert window.workspace.observe().export_slot.tab_id is None
        assert target.read_bytes() == b"object-b-external"
        assert results
        assert results[-1].status is CommandResultStatus.OWNER_ERROR
        assert results[-1].owner_error.code == "export_target_stale"
        assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    finally:
        _dispose_window(window, app)


def test_export_confirmed_existing_target_starts_from_real_action_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.app import CommandResultStatus
    from movix.export import ExportStatus

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "existing",
    )
    target = (tmp_path / "existing.mp4").resolve()
    target.write_bytes(b"object-a")
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    monkeypatch.setattr(
        window,
        "_confirm_exact_export_overwrite",
        lambda path, *, changed=False: True,
    )
    results = []
    original_continue = window._command_router.continue_pending

    def capture_continue(*, continuation, payload):
        result = original_continue(continuation=continuation, payload=payload)
        results.append(result)
        return result

    monkeypatch.setattr(
        window._command_router,
        "continue_pending",
        capture_continue,
    )
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        backend = backends[tab.tab_id]
        job_id = backend.wait_until_running()
        assert len(backend.requests) == 1
        assert backend.requests[0].target_observation.existed
        assert window.workspace.observe().export_slot.tab_id == tab.tab_id
        assert target.read_bytes() == b"object-a"
        assert results
        assert results[-1].status is not CommandResultStatus.OWNER_ERROR
        assert results[-1].owner_error is None
        backend.complete(job_id)
        _wait_until(
            lambda: runtime.export_runtime.coordinator.state.status
            is ExportStatus.COMPLETED
        )
        _wait_until(
            lambda: window.workspace.observe().export_slot.tab_id is None
        )
    finally:
        _dispose_window(window, app)


def test_export_declined_overwrite_creates_no_task_or_file_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "declined",
    )
    target = (tmp_path / "declined.mp4").resolve()
    target.write_bytes(b"object-a")
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    monkeypatch.setattr(
        window,
        "_confirm_exact_export_overwrite",
        lambda path, *, changed=False: False,
    )
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        assert backends[tab.tab_id].requests == ()
        assert window.workspace.observe().export_slot.tab_id is None
        assert target.read_bytes() == b"object-a"
        assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    finally:
        _dispose_window(window, app)


def test_export_retry_rejects_stale_authorization_from_real_action_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.export import (
        ExportBackendError,
        ExportBackendErrorCode,
        ExportPhase,
        ExportStatus,
        observe_local_file,
    )
    from movix.app import ExportStartCommandPayload

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "retry-race",
    )
    target = (tmp_path / "retry-race.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    backend = backends[tab.tab_id]
    export_runtime = runtime.export_runtime
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        job_id = backend.wait_until_running()
        backend.fail(
            job_id,
            ExportBackendError(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "source offline",
                ExportPhase.PREFLIGHT,
            ),
        )
        _wait_until(
            lambda: export_runtime.coordinator.state.status
            is ExportStatus.ERROR
        )
        export_runtime.pump()
        assert runtime.export_panel._retry.isEnabled()

        def racing_retry(tab_runtime):
            retry_runtime = tab_runtime.export_runtime
            retry_target = retry_runtime.retry_target()
            assert retry_target is not None
            retry_target.write_bytes(b"object-b")
            observation = observe_local_file(retry_target)
            retry_target.write_bytes(b"object-c-external")
            return ExportStartCommandPayload(observation)

        monkeypatch.setattr(
            window,
            "_confirm_export_retry_overwrite",
            racing_retry,
        )
        results = []
        original_dispatch = window._command_router.dispatch

        def capture_dispatch(invocation):
            result = original_dispatch(invocation)
            if invocation.command_id.value == "export.retry":
                results.append(result)
            return result

        monkeypatch.setattr(window._command_router, "dispatch", capture_dispatch)

        runtime.export_panel._retry.click()
        app.processEvents()
        assert len(backend.requests) == 1
        assert target.read_bytes() == b"object-c-external"
        assert window.workspace.observe().export_slot.tab_id is None
        assert results
        assert results[-1].status.value == "owner_error"
        assert results[-1].owner_error.code == "export_target_stale"
    finally:
        _dispose_window(window, app)


def test_export_retry_unchanged_existing_target_starts_new_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.export import (
        ExportBackendError,
        ExportBackendErrorCode,
        ExportPhase,
        ExportStatus,
    )

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "retry-existing",
    )
    target = (tmp_path / "retry-existing.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    backend = backends[tab.tab_id]
    export_runtime = runtime.export_runtime
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        job_id = backend.wait_until_running()
        backend.fail(
            job_id,
            ExportBackendError(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "source offline",
                ExportPhase.PREFLIGHT,
            ),
        )
        _wait_until(
            lambda: export_runtime.coordinator.state.status
            is ExportStatus.ERROR
        )
        export_runtime.pump()
        assert runtime.export_panel._retry.isEnabled()
        target.write_bytes(b"object-b")
        monkeypatch.setattr(
            window,
            "_confirm_exact_export_overwrite",
            lambda path, *, changed=False: True,
        )

        results = []
        original_dispatch = window._command_router.dispatch

        def capture_dispatch(invocation):
            result = original_dispatch(invocation)
            if invocation.command_id.value == "export.retry":
                results.append(result)
            return result

        monkeypatch.setattr(window._command_router, "dispatch", capture_dispatch)

        runtime.export_panel._retry.click()
        app.processEvents()
        retried_job = backend.wait_until_running()
        assert len(backend.requests) == 2
        assert retried_job != job_id
        assert backend.requests[-1].target_observation.existed
        assert target.read_bytes() == b"object-b"
        assert window.workspace.observe().export_slot.tab_id == tab.tab_id
        assert results
        assert results[-1].status.value != "owner_error"
        assert results[-1].owner_error is None
        backend.complete(retried_job)
        _wait_until(
            lambda: export_runtime.coordinator.state.status
            is ExportStatus.COMPLETED
        )
        _wait_until(
            lambda: window.workspace.observe().export_slot.tab_id is None
        )
    finally:
        _dispose_window(window, app)


def test_export_start_capture_failure_is_visible_and_recovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt.product_shell as product_shell
    from movix.app import CommandResultStatus
    from movix.export import (
        ExportTargetObservationError,
        ExportTargetObservationErrorCode,
        observe_local_file as real_observe,
    )

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "capture",
    )
    target = (tmp_path / "capture.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    flaky = {"enabled": True}

    def observe(path):
        if flaky["enabled"]:
            raise ExportTargetObservationError(
                code=ExportTargetObservationErrorCode.UNOBSERVABLE,
                message="The Export target could not be observed",
                path=str(Path(path).resolve()),
            )
        return real_observe(path)

    monkeypatch.setattr(product_shell, "observe_local_file", observe)
    results = []
    original_continue = window._command_router.continue_pending

    def capture_continue(*, continuation, payload):
        result = original_continue(continuation=continuation, payload=payload)
        results.append(result)
        return result

    monkeypatch.setattr(
        window._command_router,
        "continue_pending",
        capture_continue,
    )
    before_tab = next(
        item
        for item in window.workspace.observe().tabs
        if item.tab_id == tab.tab_id
    )
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        assert results
        assert results[-1].status is CommandResultStatus.OWNER_ERROR
        assert results[-1].owner_error.code == "export_target_unobservable"
        assert results[-1].owner_error.details == (("path", str(target)),)
        assert backends[tab.tab_id].requests == ()
        assert window.workspace.observe().export_slot.tab_id is None
        assert not target.exists()
        assert not tuple(tmp_path.glob(".*.tmp.mp4"))
        after_tab = next(
            item
            for item in window.workspace.observe().tabs
            if item.tab_id == tab.tab_id
        )
        assert after_tab.is_dirty == before_tab.is_dirty
        assert after_tab.project_revision == before_tab.project_revision

        flaky["enabled"] = False
        runtime.export_panel._start.click()
        app.processEvents()
        job_id = backends[tab.tab_id].wait_until_running()
        assert job_id
        assert window.workspace.observe().export_slot.tab_id == tab.tab_id
        backends[tab.tab_id].complete(job_id)
        _wait_until(lambda: window.workspace.observe().export_slot.tab_id is None)
    finally:
        _dispose_window(window, app)


def test_export_retry_capture_failure_is_visible_and_leaves_old_job(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt.product_shell as product_shell
    from movix.export import (
        ExportBackendError,
        ExportBackendErrorCode,
        ExportPhase,
        ExportStatus,
        ExportTargetObservationError,
        ExportTargetObservationErrorCode,
    )

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "retry-capture",
    )
    target = (tmp_path / "retry-capture.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    backend = backends[tab.tab_id]
    export_runtime = runtime.export_runtime
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        job_id = backend.wait_until_running()
        backend.fail(
            job_id,
            ExportBackendError(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "source offline",
                ExportPhase.PREFLIGHT,
            ),
        )
        _wait_until(
            lambda: export_runtime.coordinator.state.status
            is ExportStatus.ERROR
        )
        export_runtime.pump()
        assert runtime.export_panel._retry.isEnabled()

        def observe(path):
            raise ExportTargetObservationError(
                code=ExportTargetObservationErrorCode.UNOBSERVABLE,
                message="The Export target could not be observed",
                path=str(Path(path).resolve()),
            )

        monkeypatch.setattr(product_shell, "observe_local_file", observe)
        results = []
        original_dispatch = window._command_router.dispatch

        def capture_dispatch(invocation):
            result = original_dispatch(invocation)
            if invocation.command_id.value == "export.retry":
                results.append(result)
            return result

        monkeypatch.setattr(window._command_router, "dispatch", capture_dispatch)

        runtime.export_panel._retry.click()
        app.processEvents()
        assert results
        assert results[-1].status.value == "owner_error"
        assert results[-1].owner_error.code == "export_target_unobservable"
        assert results[-1].owner_error.details == (("path", str(target)),)
        assert len(backend.requests) == 1
        assert window.workspace.observe().export_slot.tab_id is None
        assert export_runtime.coordinator.last_request is not None
        assert export_runtime.coordinator.last_request.job_id == job_id
    finally:
        _dispose_window(window, app)


def test_export_success_with_cleanup_warning_keeps_open_output_available(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export.fakes as fakes
    from movix.app import CommandId
    from movix.export import (
        ExportArtifact,
        ExportArtifactKind,
        ExportCleanupCode,
        ExportPublicationReport,
    )

    original_receipt = fakes._receipt

    def warning_receipt(request):
        target = Path(request.target_path)
        report = ExportPublicationReport(
            target_path=str(target),
            target_preserved=True,
            temporary_cleaned=False,
            unpublished_output_path=str(target.parent / ".warning.tmp.mp4"),
            artifacts=(
                ExportArtifact(
                    ExportArtifactKind.TEMPORARY_OUTPUT,
                    str(target.parent / ".warning.tmp.mp4"),
                    cleaned=False,
                    cleanup_code=(
                        ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED
                    ),
                ),
            ),
        )
        return replace(original_receipt(request), publication=report)

    monkeypatch.setattr(fakes, "_receipt", warning_receipt)
    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "warning-success",
    )
    target = (tmp_path / "warning-success.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    backend = backends[tab.tab_id]
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        job_id = backend.wait_until_running()
        backend.complete(job_id)
        _wait_until(lambda: window.workspace.observe().export_slot.tab_id is None)
        _wait_until(
            lambda: window._command_router.snapshot().state_for(
                CommandId.EXPORT_OPEN_OUTPUT
            ).enabled
        )
        panel = runtime.export_panel
        assert panel.status_text == "Export completed and the MP4 was verified"
        assert panel._open_output.isEnabled()
        assert not panel._open_output.isHidden()
        assert (
            "Export completed, but a temporary artifact could not be removed."
            in panel.publication_text
        )
        assert str(target.parent / ".warning.tmp.mp4") in panel.publication_text
    finally:
        _dispose_window(window, app)


def test_export_picker_cancel_and_suffix_never_touch_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The picker owns only the requested path, its suffix and lexical shape.

    ``_choose_export_path`` must not resolve/stat the target: that I/O belongs
    to Export's observation boundary. Cancelling returns ``None``, and a path
    that already ends in ``.mp4`` (any case) is kept as-is.
    """
    import movix.ui.qt.product_shell as product_shell

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "picker-suffix",
    )
    chosen = (tmp_path / "picker-suffix").resolve()
    real_resolve = Path.resolve
    resolved: list[Path] = []

    def tracking_resolve(self: Path, *args: object, **kwargs: object):
        resolved.append(self)
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", tracking_resolve)
    responses = iter(
        [
            ("", "MPEG-4 Video (*.mp4)"),
            (str(chosen), "MPEG-4 Video (*.mp4)"),
            (f"{chosen}.MP4", "MPEG-4 Video (*.mp4)"),
        ]
    )

    def get_save_file_name(*args: object, **kwargs: object):
        return next(responses)

    monkeypatch.setattr(
        product_shell.QFileDialog,
        "getSaveFileName",
        get_save_file_name,
    )
    assert "_choose_export_path" not in window.__dict__
    resolved_before = tuple(resolved)
    try:
        assert window._choose_export_path() is None
        assert window._choose_export_path() == chosen.with_suffix(".mp4")
        assert window._choose_export_path() == chosen.with_suffix(".MP4")
        assert tuple(resolved) == resolved_before
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize(
    "capture_error",
    [
        pytest.param(PermissionError("denied"), id="permission-error"),
        pytest.param(OSError("denied"), id="os-error"),
    ],
)
def test_export_start_dialog_boundary_keeps_capture_failure_structured(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capture_error: OSError,
) -> None:
    """Start from the dialog boundary with a persistently unreadable target.

    The real picker runs and ``QFileDialog.getSaveFileName`` is the only
    boundary mock. Replacing the whole ``_choose_export_path`` with an
    already-resolved Path would hide its own ``Path.resolve()`` call, so a raw
    ``PermissionError``/``OSError`` at resolution time must not escape before
    the Export-owned observation capture; it must travel the normal payload ->
    Router -> runtime path as ``export_target_unobservable`` and then recover
    once the target can be read again.
    """
    import movix.ui.qt.product_shell as product_shell
    from movix.app import CommandResultStatus

    slug = type(capture_error).__name__.lower()
    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        f"picker-capture-{slug}",
    )
    target = (tmp_path / f"picker-capture-{slug}.mp4").resolve()
    monkeypatch.setattr(
        product_shell.QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), "MPEG-4 Video (*.mp4)"),
    )
    real_resolve = Path.resolve
    flaky = {"fail": True}

    def failing_resolve(self: Path, *args: object, **kwargs: object):
        if flaky["fail"] and self == target:
            raise capture_error
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", failing_resolve)
    results = []
    original_continue = window._command_router.continue_pending

    def capture_continue(*, continuation, payload):
        result = original_continue(continuation=continuation, payload=payload)
        results.append(result)
        return result

    monkeypatch.setattr(
        window._command_router,
        "continue_pending",
        capture_continue,
    )
    before_tab = next(
        item
        for item in window.workspace.observe().tabs
        if item.tab_id == tab.tab_id
    )
    expected_message = (
        "Export cannot read the target path; check its permissions."
    )
    assert "_choose_export_path" not in window.__dict__
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        assert results
        assert results[-1].status is CommandResultStatus.OWNER_ERROR
        assert results[-1].owner_error.code == "export_target_unobservable"
        assert results[-1].owner_error.details == (("path", str(target)),)
        assert window.statusBar().currentMessage() == expected_message
        assert backends[tab.tab_id].requests == ()
        assert window.workspace.observe().export_slot.tab_id is None
        assert not target.exists()
        assert not tuple(tmp_path.glob(".*.tmp.mp4"))
        after_tab = next(
            item
            for item in window.workspace.observe().tabs
            if item.tab_id == tab.tab_id
        )
        assert after_tab.is_dirty == before_tab.is_dirty
        assert after_tab.project_revision == before_tab.project_revision

        flaky["fail"] = False
        runtime.export_panel._start.click()
        app.processEvents()
        job_id = backends[tab.tab_id].wait_until_running()
        assert job_id
        assert window.workspace.observe().export_slot.tab_id == tab.tab_id
        backends[tab.tab_id].complete(job_id)
        _wait_until(lambda: window.workspace.observe().export_slot.tab_id is None)
    finally:
        _dispose_window(window, app)


def test_export_retry_unobservable_path_chain_has_no_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.export import (
        ExportBackendError,
        ExportBackendErrorCode,
        ExportPhase,
        ExportStatus,
    )

    app, window, tab, runtime, backends = _single_ready_export_window(
        tmp_path,
        monkeypatch,
        "unobservable-retry",
    )
    target = (tmp_path / "unobservable-retry.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    backend = backends[tab.tab_id]
    export_runtime = runtime.export_runtime
    expected_message = (
        "Export cannot read the target path; check its permissions."
    )
    try:
        runtime.export_panel._start.click()
        app.processEvents()
        job_id = backend.wait_until_running()
        backend.fail(
            job_id,
            ExportBackendError(
                ExportBackendErrorCode.MEDIA_OFFLINE,
                "source offline",
                ExportPhase.PREFLIGHT,
            ),
        )
        _wait_until(
            lambda: export_runtime.coordinator.state.status
            is ExportStatus.ERROR
        )
        export_runtime.pump()
        assert runtime.export_panel._retry.isEnabled()

        real_resolve = Path.resolve

        def failing_resolve(self: Path, *args: object, **kwargs: object):
            if self == target:
                raise PermissionError("denied")
            return real_resolve(self, *args, **kwargs)

        monkeypatch.setattr(Path, "resolve", failing_resolve)
        results = []
        original_dispatch = window._command_router.dispatch

        def capture_dispatch(invocation):
            result = original_dispatch(invocation)
            if invocation.command_id.value == "export.retry":
                results.append(result)
            return result

        monkeypatch.setattr(window._command_router, "dispatch", capture_dispatch)

        runtime.export_panel._retry.click()
        app.processEvents()
        assert results
        assert results[-1].status.value == "owner_error"
        assert results[-1].owner_error.code == "export_target_unobservable"
        assert results[-1].owner_error.details == (("path", str(target)),)
        assert window.statusBar().currentMessage() == expected_message
        assert len(backend.requests) == 1
        assert window.workspace.observe().export_slot.tab_id is None
        assert export_runtime.coordinator.last_request is not None
        assert export_runtime.coordinator.last_request.job_id == job_id
    finally:
        _dispose_window(window, app)
