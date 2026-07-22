from __future__ import annotations

import importlib.util
import inspect
import os
import re
import threading
from dataclasses import fields

import pytest

from movix.core import Time, TimeRange, TrackKind
from movix.ui.viewmodel import TimelineViewModel

from tests.core.support import make_linked_av_scenario, make_scenario


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


class _RecordingSink:
    def __init__(self, name: str, events: list[str]) -> None:
        self.name = name
        self.events = events
        self.available = True
        self.value: object = f"{name}-before"
        self.apply_error: BaseException | None = None
        self.apply_calls = 0
        self.restore_calls = 0

    def _semantic_theme_sink_available(self) -> bool:
        self.events.append(f"{self.name}.available")
        return self.available

    def _capture_semantic_theme_snapshot(self) -> object:
        self.events.append(f"{self.name}.snapshot")
        return self.value

    def _apply_semantic_theme_tokens(self, tokens: object) -> None:
        self.events.append(f"{self.name}.apply")
        self.apply_calls += 1
        self.value = tokens
        if self.apply_error is not None:
            raise self.apply_error

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        self.events.append(f"{self.name}.restore")
        self.restore_calls += 1
        self.value = snapshot


@pytest.fixture(autouse=True)
def _restore_application_visuals():
    application = _ensure_app()
    palette = application.palette()
    style_sheet = application.styleSheet()
    yield
    application.setPalette(palette)
    application.setStyleSheet(style_sheet)


def test_private_token_tables_are_closed_and_canonical_hex() -> None:
    from movix.ui.qt.semantic_theme import _DARK_TOKENS, _LIGHT_TOKENS

    expected = {
        "window",
        "surface",
        "elevated_surface",
        "border",
        "text_primary",
        "text_secondary",
        "text_disabled",
        "text_on_accent",
        "accent",
        "selection",
        "error",
        "warning",
        "success",
        "timeline_background",
        "timeline_ruler",
        "timeline_grid",
        "video_clip",
        "audio_clip",
        "linked_selection",
        "playhead",
        "thumbnail_placeholder",
    }

    assert {field.name for field in fields(_LIGHT_TOKENS)} == expected
    assert {field.name for field in fields(_DARK_TOKENS)} == expected
    for tokens in (_LIGHT_TOKENS, _DARK_TOKENS):
        assert all(
            re.fullmatch(r"#[0-9a-fA-F]{6}", color)
            for color in (getattr(tokens, field) for field in expected)
        )
        assert tokens.text_primary != tokens.window
        assert tokens.text_primary != tokens.surface
        assert tokens.border != tokens.surface


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_actual_small_text_color_pairs_keep_internal_contrast_guard(
    mode: str,
) -> None:
    """Guard current small-text pairings; this is not an accessibility claim."""
    from movix.ui.qt.semantic_theme import _DARK_TOKENS, _LIGHT_TOKENS

    tokens = _LIGHT_TOKENS if mode == "light" else _DARK_TOKENS
    pairs = (
        ("text_on_accent", "video_clip"),
        ("text_on_accent", "audio_clip"),
        ("text_on_accent", "accent"),
        ("text_on_accent", "selection"),
        ("text_primary", "window"),
        ("text_primary", "surface"),
        ("text_primary", "elevated_surface"),
        ("text_primary", "thumbnail_placeholder"),
    )

    for foreground, background in pairs:
        assert _contrast_ratio(
            getattr(tokens, foreground),
            getattr(tokens, background),
        ) >= 4.5, f"{mode} {foreground}/{background}"

    for emphasis in ("selection", "linked_selection"):
        for clip_fill in ("video_clip", "audio_clip", "accent"):
            assert getattr(tokens, emphasis) != getattr(tokens, clip_fill)
    assert tokens.selection != tokens.linked_selection


@pytest.mark.parametrize("initial_light_active", [True, False])
def test_owner_applies_explicit_initial_mode(initial_light_active: bool) -> None:
    application = _ensure_app()
    timeline = _RecordingSink("timeline", [])
    preview = _RecordingSink("preview", [])

    owner = _make_owner(
        application=application,
        timeline=timeline,
        preview=preview,
        initial_light_active=initial_light_active,
    )

    assert owner.theme_light_active() is initial_light_active
    assert timeline.apply_calls == 1
    assert preview.apply_calls == 1


def test_initial_application_failure_is_atomic_and_does_not_construct_owner() -> None:
    application = _ensure_app()
    palette = application.palette()
    style_sheet = application.styleSheet()
    timeline = _RecordingSink("timeline", [])
    preview = _RecordingSink("preview", [])
    timeline.apply_error = RuntimeError("timeline failed")

    with pytest.raises(RuntimeError, match="timeline failed"):
        _make_owner(
            application=application,
            timeline=timeline,
            preview=preview,
            initial_light_active=True,
        )

    assert application.palette() == palette
    assert application.styleSheet() == style_sheet
    assert timeline.value == "timeline-before"
    assert preview.value == "preview-before"


def test_light_dark_light_commits_only_after_the_fixed_sinks_succeed() -> None:
    application = _ensure_app()
    events: list[str] = []
    timeline = _RecordingSink("timeline", events)
    preview = _RecordingSink("preview", events)
    owner = _make_owner(
        application=application,
        timeline=timeline,
        preview=preview,
        initial_light_active=True,
    )
    events.clear()

    assert owner.activate_dark() is True
    assert owner.theme_light_active() is False
    assert owner.activate_light() is True
    assert owner.theme_light_active() is True
    assert events == [
        "timeline.available",
        "preview.available",
        "timeline.snapshot",
        "preview.snapshot",
        "timeline.apply",
        "preview.apply",
        "timeline.available",
        "preview.available",
        "timeline.snapshot",
        "preview.snapshot",
        "timeline.apply",
        "preview.apply",
    ]


def test_repeated_activation_has_no_palette_qss_or_sink_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    application = _ensure_app()
    timeline = _RecordingSink("timeline", [])
    preview = _RecordingSink("preview", [])
    owner = _make_owner(
        application=application,
        timeline=timeline,
        preview=preview,
        initial_light_active=True,
    )
    writes: list[str] = []
    original_palette = owner._set_application_palette
    original_style_sheet = owner._set_application_style_sheet

    def set_palette(value: object) -> None:
        writes.append("palette")
        original_palette(value)  # type: ignore[arg-type]

    def set_style_sheet(value: object) -> None:
        writes.append("qss")
        original_style_sheet(value)  # type: ignore[arg-type]

    monkeypatch.setattr(owner, "_set_application_palette", set_palette)
    monkeypatch.setattr(owner, "_set_application_style_sheet", set_style_sheet)
    timeline.apply_calls = 0
    preview.apply_calls = 0

    assert owner.activate_light() is True
    assert writes == []
    assert timeline.apply_calls == 0
    assert preview.apply_calls == 0


def test_unavailable_fixed_sink_returns_false_before_any_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    application = _ensure_app()
    timeline = _RecordingSink("timeline", [])
    preview = _RecordingSink("preview", [])
    owner = _make_owner(
        application=application,
        timeline=timeline,
        preview=preview,
        initial_light_active=True,
    )
    writes: list[str] = []
    monkeypatch.setattr(
        owner,
        "_set_application_palette",
        lambda _palette: writes.append("palette"),
    )
    monkeypatch.setattr(
        owner,
        "_set_application_style_sheet",
        lambda _style_sheet: writes.append("qss"),
    )
    timeline.apply_calls = 0
    preview.apply_calls = 0
    preview.available = False

    assert owner.activate_dark() is False
    assert owner.theme_light_active() is True
    assert writes == []
    assert timeline.apply_calls == 0
    assert preview.apply_calls == 0


@pytest.mark.parametrize("failed_step", ["palette", "qss", "timeline", "preview"])
def test_each_application_step_rolls_back_in_reverse_order(
    monkeypatch: pytest.MonkeyPatch,
    failed_step: str,
) -> None:
    application = _ensure_app()
    events: list[str] = []
    timeline = _RecordingSink("timeline", events)
    preview = _RecordingSink("preview", events)
    owner = _make_owner(
        application=application,
        timeline=timeline,
        preview=preview,
        initial_light_active=True,
    )
    palette = application.palette()
    style_sheet = application.styleSheet()
    events.clear()
    original_palette = owner._set_application_palette
    original_style_sheet = owner._set_application_style_sheet

    if failed_step == "palette":
        calls = 0

        def set_palette(value: object) -> None:
            nonlocal calls
            calls += 1
            original_palette(value)  # type: ignore[arg-type]
            if calls == 1:
                raise LookupError("palette failed")

        monkeypatch.setattr(owner, "_set_application_palette", set_palette)
    elif failed_step == "qss":
        calls = 0

        def set_style_sheet(value: object) -> None:
            nonlocal calls
            calls += 1
            original_style_sheet(value)  # type: ignore[arg-type]
            if calls == 1:
                raise LookupError("qss failed")

        monkeypatch.setattr(owner, "_set_application_style_sheet", set_style_sheet)
    elif failed_step == "timeline":
        timeline.apply_error = LookupError("timeline failed")
    else:
        preview.apply_error = LookupError("preview failed")

    with pytest.raises(LookupError, match=f"{failed_step} failed"):
        owner.activate_dark()

    assert owner.theme_light_active() is True
    assert application.palette() == palette
    assert application.styleSheet() == style_sheet
    assert timeline.value != "timeline-before"
    assert preview.value != "preview-before"
    assert timeline.restore_calls == (failed_step in {"timeline", "preview"})
    assert preview.restore_calls == (failed_step == "preview")


def test_invalid_bool_cross_thread_and_unknown_error_propagate() -> None:
    application = _ensure_app()
    timeline = _RecordingSink("timeline", [])
    preview = _RecordingSink("preview", [])
    with pytest.raises(TypeError, match="initial_light_active"):
        _make_owner(
            application=application,
            timeline=timeline,
            preview=preview,
            initial_light_active=1,  # type: ignore[arg-type]
        )

    owner = _make_owner(
        application=application,
        timeline=timeline,
        preview=preview,
        initial_light_active=True,
    )
    thread_errors: list[BaseException] = []

    def activate_from_worker() -> None:
        try:
            owner.activate_dark()
        except BaseException as error:  # asserted below
            thread_errors.append(error)

    worker = threading.Thread(target=activate_from_worker)
    worker.start()
    worker.join()
    assert len(thread_errors) == 1
    assert isinstance(thread_errors[0], RuntimeError)

    preview.apply_error = KeyError("unknown")
    with pytest.raises(KeyError, match="unknown"):
        owner.activate_dark()


def test_palette_mapping_and_qss_are_complete_and_bounded() -> None:
    from PySide6.QtGui import QColor, QPalette

    from movix.ui.qt.semantic_theme import _LIGHT_TOKENS

    application = _ensure_app()
    timeline = _RecordingSink("timeline", [])
    preview = _RecordingSink("preview", [])
    owner = _make_owner(
        application=application,
        timeline=timeline,
        preview=preview,
        initial_light_active=True,
    )

    palette = application.palette()
    assert palette.color(QPalette.ColorRole.Window) == QColor(_LIGHT_TOKENS.window)
    assert palette.color(QPalette.ColorRole.Base) == QColor(_LIGHT_TOKENS.surface)
    assert palette.color(QPalette.ColorRole.AlternateBase) == QColor(
        _LIGHT_TOKENS.elevated_surface
    )
    assert palette.color(QPalette.ColorRole.Button) == QColor(_LIGHT_TOKENS.surface)
    assert palette.color(QPalette.ColorRole.WindowText) == QColor(
        _LIGHT_TOKENS.text_primary
    )
    assert palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text) == QColor(
        _LIGHT_TOKENS.text_disabled
    )
    assert palette.color(QPalette.ColorRole.Highlight) == QColor(_LIGHT_TOKENS.selection)
    assert palette.color(QPalette.ColorRole.Link) == QColor(_LIGHT_TOKENS.accent)
    style_sheet = application.styleSheet()
    assert style_sheet.count("_movix_reference_preview_placeholder") == 1
    assert "QLabel#" in style_sheet
    assert "ReferencePreviewPanel" not in style_sheet
    assert _LIGHT_TOKENS.thumbnail_placeholder in style_sheet
    assert _LIGHT_TOKENS.text_primary in style_sheet
    assert _LIGHT_TOKENS.border in style_sheet
    assert owner.activate_dark() is True
    assert application.styleSheet() != style_sheet
    assert owner.activate_light() is True
    assert application.styleSheet() == style_sheet


def test_theme_module_has_no_disallowed_runtime_dependency_or_lifecycle() -> None:
    from movix.ui.qt import semantic_theme

    source = inspect.getsource(semantic_theme)
    for forbidden in (
        "movix.core",
        "DocumentSession",
        "QAction",
        "PyAV",
        "QSettings",
        "QTimer",
        "QThread",
        "threading",
        "open(",
    ):
        assert forbidden not in source
    assert "def close(" not in source


def test_existing_public_qt_constructor_signatures_are_unchanged() -> None:
    from movix.ui.qt import ReferencePreviewPanel, TimelineScene, TimelineView

    assert list(inspect.signature(TimelineScene).parameters) == [
        "view_model",
        "parent",
    ]
    assert list(inspect.signature(TimelineView).parameters) == [
        "view_model",
        "parent",
    ]
    assert list(inspect.signature(ReferencePreviewPanel).parameters) == ["parent"]


def test_scene_and_preview_update_in_place_without_changing_frame_pixels() -> None:
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImage, QPixmap

    from movix.ui.qt import ReferencePreviewPanel, TimelineScene
    from movix.ui.qt.semantic_theme import _DARK_TOKENS

    application = _ensure_app()
    linked = make_linked_av_scenario()
    subtitle_track = linked.editor.add_track(
        track_id="track-s1",
        name="T1",
        kind=TrackKind.SUBTITLE,
    )
    linked.editor.insert_text_clip(
        clip_id="clip-subtitle",
        track_id=subtitle_track.id,
        text="Theme text",
        timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    before_project = linked.project.to_dict()
    scene = TimelineScene(TimelineViewModel.from_timeline(linked.editor.timeline))
    panel = ReferencePreviewPanel()
    owner = _make_owner(
        application=application,
        timeline=scene,
        preview=panel,
        initial_light_active=True,
    )
    items = _clip_items_by_id(scene)
    video = items["clip-video-left"]
    audio = items["clip-audio-left"]
    text = items["clip-subtitle"]
    rects = {clip_id: item.rect() for clip_id, item in items.items()}
    scene.select_clip("clip-video-left")
    scene.handle_mouse_press(video.sceneBoundingRect().center())

    image = QImage(QSize(2, 2), QImage.Format.Format_RGB32)
    image.fill(0xFF336699)
    panel._preview_label.setPixmap(QPixmap.fromImage(image))
    before_image = panel._preview_label.pixmap().toImage()
    before_pixels = bytes(before_image.constBits())

    assert owner.activate_dark() is True
    assert owner.theme_light_active() is False
    assert _clip_items_by_id(scene)["clip-video-left"] is video
    assert _clip_items_by_id(scene)["clip-audio-left"] is audio
    assert {clip_id: item.rect() for clip_id, item in items.items()} == rects
    assert scene.selected_clip_id == "clip-video-left"
    assert scene.has_active_drag is True
    assert video._brush.color().name() == _DARK_TOKENS.video_clip
    assert audio._brush.color().name() == _DARK_TOKENS.audio_clip
    assert text._brush.color().name() == _DARK_TOKENS.accent
    assert video.pen().color().name() == _DARK_TOKENS.linked_selection
    after_image = panel._preview_label.pixmap().toImage()
    assert bytes(after_image.constBits()) == before_pixels
    assert panel._preview_label.objectName() == "_movix_reference_preview_placeholder"
    assert panel._preview_label.styleSheet() == ""
    assert linked.project.to_dict() == before_project
    scene.handle_mouse_release(video.sceneBoundingRect().center())


def test_real_owner_port_and_fresh_interaction_share_committed_theme_truth() -> None:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMainWindow

    from movix.ui.qt import ReferencePreviewPanel, TimelineView
    from movix.ui.qt.command_interaction import _QtCommandInteractionAdapter
    from movix.ui.qt.command_result_driver import _QtCommandModalState
    from movix.ui.qt.command_shell_port import _QtNativeCommandShellEffectPort
    from movix.ui.qt.window_close import _QtWindowCloseController

    class _PanelOwner:
        def set_media_panel_expanded(self, expanded: bool) -> bool:
            assert isinstance(expanded, bool)
            return True

        def set_export_panel_visible(self, visible: bool) -> bool:
            assert isinstance(visible, bool)
            return True

    class _ExitRequestPort:
        def request_application_exit(self) -> None:
            raise AssertionError("this integration does not request application exit")

    application = _ensure_app()
    window = QMainWindow()
    scenario = make_linked_av_scenario()
    view = TimelineView(
        TimelineViewModel.from_timeline(
            scenario.project.get_timeline("timeline-1")
        ),
        parent=window,
    )
    preview = ReferencePreviewPanel(parent=window)
    owner = _make_owner(
        application=application,
        timeline=view.timeline_scene,
        preview=preview,
        initial_light_active=True,
    )
    controller = _QtWindowCloseController(
        window=window,
        exit_request_port=_ExitRequestPort(),
    )
    port = _QtNativeCommandShellEffectPort(
        window=window,
        media_panel_owner=_PanelOwner(),
        export_panel_owner=_PanelOwner(),
        semantic_theme_owner=owner,
        modal_state=_QtCommandModalState(),
        window_close_controller=controller,
    )
    light_action = QAction(window)
    dark_action = QAction(window)
    light_action.setCheckable(True)
    dark_action.setCheckable(True)
    light_action.setChecked(True)
    dark_action.setChecked(False)

    def make_interaction() -> object:
        return _QtCommandInteractionAdapter(
            timeline_view=view,
            active_session_id_provider=lambda: "session-1",
            modal_active_provider=lambda: False,
            media_panel_visible_provider=lambda: False,
            export_panel_visible_provider=lambda: False,
            theme_light_active_provider=owner.theme_light_active,
            canvas_preset_selected_provider=lambda: False,
        )

    try:
        assert port.activate_dark_theme() is None
        assert owner.theme_light_active() is False
        dark_interaction = make_interaction()
        try:
            assert dark_interaction.snapshot().theme_light_active is False
        finally:
            dark_interaction.close()
        assert light_action.isChecked() is True
        assert dark_action.isChecked() is False

        assert port.activate_light_theme() is None
        assert owner.theme_light_active() is True
        light_interaction = make_interaction()
        try:
            assert light_interaction.snapshot().theme_light_active is True
        finally:
            light_interaction.close()
        assert light_action.isChecked() is True
        assert dark_action.isChecked() is False
    finally:
        port.close()
        controller.close()
        view.deleteLater()
        preview.deleteLater()
        window.deleteLater()
        application.processEvents()


def test_private_owner_is_not_exported_from_public_qt_package() -> None:
    import movix.app
    import movix.ui.qt

    assert len(movix.app.__all__) == 105
    assert len(set(movix.app.__all__)) == 105
    assert len(movix.ui.qt.__all__) == 20
    assert len(set(movix.ui.qt.__all__)) == 20
    assert "_QtSemanticThemeOwner" not in movix.ui.qt.__all__


def _make_owner(*, application, timeline, preview, initial_light_active: bool):
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    return _QtSemanticThemeOwner(
        application=application,
        timeline_scene=timeline,
        reference_preview_panel=preview,
        initial_light_active=initial_light_active,
    )


def _ensure_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _clip_items_by_id(scene: object) -> dict[str, object]:
    return {
        item.clip_id: item
        for item in scene.items()  # type: ignore[union-attr]
        if isinstance(getattr(item, "clip_id", None), str)
    }


def _contrast_ratio(first: str, second: str) -> float:
    first_luminance = _relative_luminance(first)
    second_luminance = _relative_luminance(second)
    lighter, darker = sorted((first_luminance, second_luminance), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _relative_luminance(color: str) -> float:
    channels = tuple(int(color[index : index + 2], 16) / 255 for index in (1, 3, 5))
    linear = tuple(
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    )
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
