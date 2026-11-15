import gc
import importlib.resources
import inspect
import json
import os
import re
from dataclasses import fields

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


class _RecordingSink:
    def __init__(self, *, available: bool = True) -> None:
        self.available = available
        self.value: object = "before"
        self.capture_error: BaseException | None = None
        self.apply_error: BaseException | None = None
        self.restore_error: BaseException | None = None
        self.apply_calls = 0
        self.restore_calls = 0

    def _semantic_theme_sink_available(self) -> bool:
        return self.available

    def _capture_semantic_theme_snapshot(self) -> object:
        if self.capture_error is not None:
            raise self.capture_error
        return self.value

    def _apply_semantic_theme_tokens(self, tokens: object) -> None:
        self.apply_calls += 1
        self.value = tokens
        if self.apply_error is not None:
            raise self.apply_error

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        self.restore_calls += 1
        if self.restore_error is not None:
            raise self.restore_error
        self.value = snapshot


class _DiagnosticsObserver:
    def __init__(self) -> None:
        self.failures: list[dict[str, object]] = []

    def _observe_qt_theme_projection_failure(self, **fields: object) -> bool:
        self.failures.append(fields)
        return True


@pytest.fixture(autouse=True)
def _restore_application_visuals():
    application = _ensure_app()
    palette = application.palette()
    style_sheet = application.styleSheet()
    yield
    application.setPalette(palette)
    application.setStyleSheet(style_sheet)


def _resource_text(name: str) -> str:
    return (
        importlib.resources.files("movix.ui.qt")
        .joinpath("resources", "theme", name)
        .read_text(encoding="utf-8")
    )


def _parse(manifest_text: str | None = None, qss_text: str | None = None):
    from movix.ui.qt.semantic_theme import _parse_theme_resources

    return _parse_theme_resources(
        _resource_text("tokens.json") if manifest_text is None else manifest_text,
        _resource_text("movix.qss") if qss_text is None else qss_text,
    )


def test_manifest_is_closed_canonical_and_the_only_hex_truth() -> None:
    from movix.ui.qt.semantic_theme import _SemanticThemeTokens

    manifest = json.loads(_resource_text("tokens.json"))
    expected = {field.name for field in fields(_SemanticThemeTokens)}
    assert set(manifest) == expected
    assert all(
        re.fullmatch(r"#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?", value)
        for value in manifest.values()
    )

    source = inspect.getsource(__import__("movix.ui.qt.semantic_theme", fromlist=["*"]))
    assert not re.search(r"#[0-9A-Fa-f]{6}", source)
    assert not re.search(r"#[0-9A-Fa-f]{6}", _resource_text("movix.qss"))


def test_button_state_selectors_are_manifest_backed_without_border_motion() -> None:
    qss = _resource_text("movix.qss")
    for selector in (
        "QPushButton {",
        "QPushButton:hover",
        "QPushButton:pressed",
        "QPushButton:focus",
        "QPushButton:checked",
        "QPushButton:disabled:hover",
        "QToolButton {",
        "QToolButton:hover",
        "QToolButton:pressed",
        "QToolButton:checked",
        "QToolButton:focus",
        "QToolButton:disabled:hover",
        "QMenu::item:selected",
        "QMenu::item:pressed",
        "QMenu::item:focus",
        "QMenu::item:checked",
        "QMenu::item:disabled:hover",
        "QTabBar::tab:hover",
        "QTabBar::tab:pressed",
        "QTabBar::tab:focus",
        "QTabBar::tab:selected",
        "QTabBar::tab:selected:focus",
        "QTabBar::tab:!enabled:hover",
    ):
        assert selector in qss
    assert "border: none;" in qss
    gradient = re.search(
        r"QWidget#movix-welcome-action-visual\s*\{(?P<body>.*?)\n\}",
        qss,
        re.DOTALL,
    )
    assert gradient is not None
    gradient_body = gradient.group("body")
    assert "qlineargradient" in gradient_body
    assert "x1: 0, y1: 0, x2: 1, y2: 1" in gradient_body
    assert tuple(re.findall(r"stop:\s*[0-9.]+\s+\{\{([a-z_]+)\}\}", gradient_body)) == (
        "brand_blue",
        "brand_blue_violet",
        "brand_violet",
        "brand_action_end",
        "brand_magenta",
    )
    hover_overlay = re.search(
        r"QWidget#movix-welcome-hover-overlay\s*\{(?P<body>.*?)\n\}",
        qss,
        re.DOTALL,
    )
    assert hover_overlay is not None
    assert "background: {{brand_blue}};" in hover_overlay.group("body")
    assert "qlineargradient" not in hover_overlay.group("body")
    assert "movix-welcome-hover-feather" not in qss
    pressed_overlay = re.search(
        r"QWidget#movix-welcome-pressed-overlay\s*\{(?P<body>.*?)\n\}",
        qss,
        re.DOTALL,
    )
    assert pressed_overlay is not None
    assert "background: {{brand_blue_pressed}};" in pressed_overlay.group("body")
    old_pressed_placeholder = "background: {{" + "pressed" + "}};"
    assert old_pressed_placeholder not in qss
    assert "QPushButton#movix-welcome-new:hover" in qss
    assert "QPushButton#movix-welcome-open:hover" in qss
    assert "QPushButton#movix-welcome-new:focus" in qss
    assert "QPushButton#movix-welcome-open:focus" in qss
    assert "border-radius: 6px;" in qss
    for selector, token in (
        ("QPushButton:hover", "hover_overlay"),
        ("QPushButton:pressed", "pressed_overlay"),
        ("QPushButton:checked", "checked_overlay"),
        ("QToolButton:hover", "hover_overlay"),
        ("QToolButton:pressed", "pressed_overlay"),
        ("QToolButton:checked", "checked_overlay"),
    ):
        block = re.search(
            rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\n\}}",
            qss,
            re.DOTALL,
        )
        assert block is not None
        assert f"background: {{{{{token}}}}};" in block.group("body")
    for selector in (
        "QPushButton:hover",
        "QPushButton:pressed",
        "QPushButton:focus",
        "QPushButton:checked",
        "QToolButton:hover",
        "QToolButton:pressed",
        "QToolButton:checked",
        "QToolButton:focus",
        "QMenu::item:hover",
        "QTabBar::tab:hover",
        "QTabBar::tab:pressed",
        "QTabBar::tab:selected",
    ):
        block = re.search(
            rf"{re.escape(selector)}[^{{]*\{{(?P<body>.*?)\}}",
            qss,
            re.DOTALL,
        )
        assert block is not None
        assert "border" not in block.group("body")


def test_primary_action_gradient_has_exact_static_state_matrix() -> None:
    qss = _resource_text("movix.qss")
    selectors = {
        "normal": (
            "QPushButton#program-settings-apply,\n"
            "QPushButton#movix-export-start"
        ),
        "hover": (
            "QPushButton#program-settings-apply:hover,\n"
            "QPushButton#movix-export-start:hover"
        ),
        "pressed": (
            "QPushButton#program-settings-apply:pressed,\n"
            "QPushButton#movix-export-start:pressed"
        ),
        "focus": (
            "QPushButton#program-settings-apply:focus,\n"
            "QPushButton#movix-export-start:focus"
        ),
        "disabled": (
            "QPushButton#program-settings-apply:disabled,\n"
            "QPushButton#movix-export-start:disabled"
        ),
        "disabled_combinations": (
            "QPushButton#program-settings-apply:disabled:hover,\n"
            "QPushButton#program-settings-apply:disabled:pressed,\n"
            "QPushButton#program-settings-apply:disabled:checked,\n"
            "QPushButton#program-settings-apply:disabled:focus,\n"
            "QPushButton#movix-export-start:disabled:hover,\n"
            "QPushButton#movix-export-start:disabled:pressed,\n"
            "QPushButton#movix-export-start:disabled:checked,\n"
            "QPushButton#movix-export-start:disabled:focus"
        ),
    }

    def block(selector: str) -> str:
        match = re.search(
            rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\n\}}",
            qss,
            re.DOTALL,
        )
        assert match is not None
        return match.group("body")

    bodies = {name: block(selector) for name, selector in selectors.items()}
    expected_stops = (
        ("0", "brand_blue"),
        ("0.25", "brand_blue_violet"),
        ("0.5", "brand_violet"),
        ("0.75", "brand_action_end"),
        ("1", "brand_magenta"),
    )
    for state in ("normal", "hover", "pressed", "focus"):
        body = bodies[state]
        assert "background: qlineargradient(" in body
        assert "x1: 0, y1: 0, x2: 1, y2: 1" in body
        assert tuple(
            re.findall(
                r"stop:\s*([0-9.]+)\s+\{\{([a-z_]+)\}\}",
                body,
            )
        ) == expected_stops

    assert "border: 2px solid transparent;" in bodies["normal"]
    assert "border: 2px solid {{accent_hover}};" in bodies["hover"]
    assert (
        "border: 2px solid {{brand_blue_pressed}};"
        in bodies["pressed"]
    )
    assert "border: 2px solid {{focus_ring}};" in bodies["focus"]
    assert "color: {{text_on_accent}};" in bodies["normal"]

    for state in ("disabled", "disabled_combinations"):
        body = bodies[state]
        assert "background: {{panel}};" in body
        assert "border: 2px solid transparent;" in body
        assert "color: {{text_disabled}};" in body
        assert "qlineargradient" not in body

    enabled_matrix = "".join(
        bodies[state] for state in ("normal", "hover", "pressed", "focus")
    )
    for forbidden in ("transition", "animation", "pulse", "shine"):
        assert forbidden not in enabled_matrix
    assert qss.index(selectors["disabled"]) > qss.index(selectors["focus"])
    assert qss.index(selectors["disabled_combinations"]) > qss.index(
        selectors["disabled"]
    )


def test_primary_action_gradient_selectors_are_exact_and_isolated() -> None:
    qss = _resource_text("movix.qss")
    expected_headers = {
        (
            "QPushButton#program-settings-apply,\n"
            "QPushButton#movix-export-start"
        ),
        (
            "QPushButton#program-settings-apply:hover,\n"
            "QPushButton#movix-export-start:hover"
        ),
        (
            "QPushButton#program-settings-apply:pressed,\n"
            "QPushButton#movix-export-start:pressed"
        ),
        (
            "QPushButton#program-settings-apply:focus,\n"
            "QPushButton#movix-export-start:focus"
        ),
    }
    gradient_headers = set()
    for match in re.finditer(r"background:\s*qlineargradient\(", qss):
        header_start = qss.rfind("}", 0, match.start()) + 1
        header_end = qss.rfind("{", header_start, match.start())
        header = qss[header_start:header_end].strip()
        if "program-settings-apply" in header or "movix-export-start" in header:
            gradient_headers.add(header)

    assert gradient_headers == expected_headers
    gradient_selectors = {
        selector.strip()
        for header in gradient_headers
        for selector in header.split(",")
    }
    assert gradient_selectors == {
        "QPushButton#program-settings-apply",
        "QPushButton#movix-export-start",
        "QPushButton#program-settings-apply:hover",
        "QPushButton#movix-export-start:hover",
        "QPushButton#program-settings-apply:pressed",
        "QPushButton#movix-export-start:pressed",
        "QPushButton#program-settings-apply:focus",
        "QPushButton#movix-export-start:focus",
    }
    for unrelated_selector in (
        "QPushButton",
        "QPushButton:hover",
        "QToolButton",
        "QToolButton:hover",
        "QMenu::item:selected",
        "QTabBar::tab:selected",
    ):
        assert unrelated_selector not in gradient_selectors


def test_workspace_splitter_visual_hierarchy_and_hover_state() -> None:
    qss = _resource_text("movix.qss")

    def block(selector: str) -> str:
        match = re.search(
            rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\n\}}",
            qss,
            re.DOTALL,
        )
        assert match is not None
        return match.group("body")

    assert "QSplitter#movix-workspace-root-splitter" in qss
    assert "QSplitter#movix-workspace-upper-splitter" in qss
    assert "QSplitter#movix-workspace-column-splitter" in qss
    assert "background: {{panel}};" in block(
        "QSplitter#movix-workspace-root-splitter,\n"
        "QSplitter#movix-workspace-upper-splitter,\n"
        "QSplitter#movix-workspace-column-splitter"
    )
    assert "background: {{panel}};" in block(
        "QWidget#movix-program-panel"
    )
    assert "border: none;" in block(
        "QWidget#movix-program-panel"
    )
    assert "background: {{panel}};" in block(
        "QWidget#movix-media-reserved-shell"
    )
    assert "border: none;" in block(
        "QWidget#movix-media-reserved-shell"
    )
    assert "background: {{panel}};" in block(
        "QWidget#movix-media-reserved-body"
    )
    assert "background: {{panel}};" in block(
        "QWidget#movix-secondary-tool-dock,\n"
        "QStackedWidget#movix-secondary-tool-stack"
    )
    assert "border: none;" in block(
        "QWidget#movix-secondary-tool-dock"
    )
    assert "background: {{timeline_background}};" in block(
        "QWidget#movix-timeline-panel"
    )
    assert "border-top: 1px solid {{divider}};" in block(
        "QWidget#movix-timeline-panel"
    )

    title = block(
        "QLabel#movix-media-reserved-title,\n"
        "QLabel#movix-secondary-tool-title,\n"
        "QLabel#movix-timeline-title"
    )
    assert "background: {{panel}};" in title
    assert "border-bottom: 1px solid {{divider}};" in title
    assert "color: {{text_secondary}};" in title

    monitor_title = block(
        "QLabel#movix-source-monitor-title,\n"
        "QLabel#movix-program-monitor-title"
    )
    assert "background: {{panel}};" in monitor_title
    assert "border: none;" in monitor_title
    assert "color: {{text_secondary}};" in monitor_title

    assert "QWidget#movix-timeline-panel" in qss
    graphics_view_selector = "Q" + "GraphicsView"
    assert graphics_view_selector not in qss
    assert "timeline_ruler" in qss
    assert "timeline_grid" in qss
    assert "video_clip" in qss
    assert "audio_clip" in qss

    timeline_tools = block("QWidget#movix-timeline-tools")
    assert "background: {{panel}};" in timeline_tools
    timeline_buttons = block(
        "QToolButton#timeline-undo-button,\n"
        "QToolButton#timeline-redo-button,\n"
        "QToolButton#timeline-split-button,\n"
        "QToolButton#timeline-delete-button,\n"
        "QToolButton#timeline-copy-button,\n"
        "QToolButton#timeline-paste-button,\n"
        "QToolButton#timeline-duplicate-button,\n"
        "QToolButton#timeline-zoom-out-button,\n"
        "QToolButton#timeline-zoom-in-button,\n"
        "QToolButton#timeline-fit-sequence-button,\n"
        "QToolButton#timeline-fit-selection-button,\n"
        "QToolButton#timeline-snap-button,\n"
        "QToolButton#timeline-blade-button"
    )
    timeline_buttons_hover = block(
        "QToolButton#timeline-undo-button:hover,\n"
        "QToolButton#timeline-redo-button:hover,\n"
        "QToolButton#timeline-split-button:hover,\n"
        "QToolButton#timeline-delete-button:hover,\n"
        "QToolButton#timeline-copy-button:hover,\n"
        "QToolButton#timeline-paste-button:hover,\n"
        "QToolButton#timeline-duplicate-button:hover,\n"
        "QToolButton#timeline-zoom-out-button:hover,\n"
        "QToolButton#timeline-zoom-in-button:hover,\n"
        "QToolButton#timeline-fit-sequence-button:hover,\n"
        "QToolButton#timeline-fit-selection-button:hover,\n"
        "QToolButton#timeline-snap-button:hover,\n"
        "QToolButton#timeline-blade-button:hover"
    )
    timeline_buttons_pressed = block(
        "QToolButton#timeline-undo-button:pressed,\n"
        "QToolButton#timeline-redo-button:pressed,\n"
        "QToolButton#timeline-split-button:pressed,\n"
        "QToolButton#timeline-delete-button:pressed,\n"
        "QToolButton#timeline-copy-button:pressed,\n"
        "QToolButton#timeline-paste-button:pressed,\n"
        "QToolButton#timeline-duplicate-button:pressed,\n"
        "QToolButton#timeline-zoom-out-button:pressed,\n"
        "QToolButton#timeline-zoom-in-button:pressed,\n"
        "QToolButton#timeline-fit-sequence-button:pressed,\n"
        "QToolButton#timeline-fit-selection-button:pressed,\n"
        "QToolButton#timeline-snap-button:pressed,\n"
        "QToolButton#timeline-blade-button:pressed"
    )
    timeline_buttons_disabled = block(
        "QToolButton#timeline-undo-button:disabled,\n"
        "QToolButton#timeline-redo-button:disabled,\n"
        "QToolButton#timeline-split-button:disabled,\n"
        "QToolButton#timeline-delete-button:disabled,\n"
        "QToolButton#timeline-copy-button:disabled,\n"
        "QToolButton#timeline-paste-button:disabled,\n"
        "QToolButton#timeline-duplicate-button:disabled,\n"
        "QToolButton#timeline-zoom-out-button:disabled,\n"
        "QToolButton#timeline-zoom-in-button:disabled,\n"
        "QToolButton#timeline-fit-sequence-button:disabled,\n"
        "QToolButton#timeline-fit-selection-button:disabled,\n"
        "QToolButton#timeline-snap-button:disabled,\n"
        "QToolButton#timeline-blade-button:disabled"
    )
    assert "border-radius: 4px;" in timeline_buttons
    for dimension in ("min-width:", "max-width:", "min-height:", "max-height:"):
        assert dimension not in timeline_buttons
    assert "background: {{hover_overlay}};" in timeline_buttons_hover
    assert "background: {{pressed_overlay}};" in timeline_buttons_pressed
    assert "color: {{text_disabled}};" in timeline_buttons_disabled
    snap_checked = block("QToolButton#timeline-snap-button:checked")
    snap_checked_hover = block(
        "QToolButton#timeline-snap-button:checked:hover"
    )
    snap_checked_pressed = block(
        "QToolButton#timeline-snap-button:checked:pressed"
    )
    snap_checked_disabled = block(
        "QToolButton#timeline-snap-button:checked:disabled"
    )
    assert "background: {{checked_overlay}};" in snap_checked
    assert "color: {{text_primary}};" in snap_checked
    assert "background: {{hover_overlay}};" in snap_checked_hover
    assert "background: {{pressed_overlay}};" in snap_checked_pressed
    assert "background: {{panel}};" in snap_checked_disabled
    assert "color: {{text_disabled}};" in snap_checked_disabled

    blade_checked = block("QToolButton#timeline-blade-button:checked")
    blade_checked_hover = block(
        "QToolButton#timeline-blade-button:checked:hover"
    )
    blade_checked_pressed = block(
        "QToolButton#timeline-blade-button:checked:pressed"
    )
    blade_checked_disabled = block(
        "QToolButton#timeline-blade-button:checked:disabled"
    )
    assert "background: {{checked_overlay}};" in blade_checked
    assert "color: {{text_primary}};" in blade_checked
    assert "background: {{hover_overlay}};" in blade_checked_hover
    assert "background: {{pressed_overlay}};" in blade_checked_pressed
    assert "background: {{panel}};" in blade_checked_disabled
    assert "color: {{text_disabled}};" in blade_checked_disabled

    export_back = block("QToolButton#movix-export-back-button")
    export_back_hover = block(
        "QToolButton#movix-export-back-button:hover"
    )
    export_back_pressed = block(
        "QToolButton#movix-export-back-button:pressed"
    )
    export_back_focus = block("QToolButton#movix-export-back-button:focus")
    export_back_disabled = block(
        "QToolButton#movix-export-back-button:disabled,\n"
        "QToolButton#movix-export-back-button:disabled:hover,\n"
        "QToolButton#movix-export-back-button:disabled:pressed,\n"
        "QToolButton#movix-export-back-button:disabled:focus"
    )
    assert "background: {{panel}};" in export_back
    assert "border: 1px solid transparent;" in export_back
    assert "border-radius: 3px;" in export_back
    assert "min-width: 24px;" in export_back
    assert "min-height: 24px;" in export_back
    assert "padding: 0;" in export_back
    assert "background: {{hover_overlay}};" in export_back_hover
    assert "background: {{pressed_overlay}};" in export_back_pressed
    assert "border: 1px solid {{focus_ring}};" in export_back_focus
    assert "background: {{panel}};" in export_back_disabled
    assert "color: {{text_disabled}};" in export_back_disabled
    assert "#" not in "".join(
        (
            export_back,
            export_back_hover,
            export_back_pressed,
            export_back_focus,
            export_back_disabled,
        )
    )

    mark = block("QFrame#movix-window-brand-mark")
    for token in (
        "brand_blue",
        "brand_blue_violet",
        "brand_violet",
        "brand_action_end",
        "brand_magenta",
    ):
        assert f"{{{{{token}}}}}" in mark
    assert "border-radius: 2px;" in mark

    normal = block(
        "QSplitterHandle#movix-workspace-root-handle,\n"
        "QSplitterHandle#movix-workspace-assistant-handle,\n"
        "QSplitterHandle#movix-workspace-media-handle,\n"
        "QSplitterHandle#movix-workspace-upper-handle"
    )
    hover = block(
        "QSplitterHandle#movix-workspace-root-handle"
        "[movixWorkspaceHover=\"true\"],\n"
        "QSplitterHandle#movix-workspace-assistant-handle"
        "[movixWorkspaceHover=\"true\"],\n"
        "QSplitterHandle#movix-workspace-media-handle"
        "[movixWorkspaceHover=\"true\"],\n"
        "QSplitterHandle#movix-workspace-upper-handle"
        "[movixWorkspaceHover=\"true\"]"
    )
    assert "background: {{window}};" in normal
    assert "border: none;" in normal
    assert "background: {{window}};" in hover
    assert "border-color: {{accent_hover}};" in hover
    assert normal != hover


def test_workspace_chrome_tabs_and_status_bar_use_token_bands() -> None:
    qss = _resource_text("movix.qss")

    def block(selector: str) -> str:
        match = re.search(
            rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\n\}}",
            qss,
            re.DOTALL,
        )
        assert match is not None
        return match.group("body")

    chrome = block("QWidget#movix-window-chrome")
    titlebar = block("QFrame#movix-window-titlebar")
    tabs = block("QTabWidget#movix-project-tabs")
    tab_pane = block("QTabWidget#movix-project-tabs::pane")
    tab_bar = block("QTabBar#movix-project-tab-bar")
    tab = block("QTabBar#movix-project-tab-bar::tab")
    hover = block("QTabBar#movix-project-tab-bar::tab:hover")
    pressed = block("QTabBar#movix-project-tab-bar::tab:pressed")
    focus = block("QTabBar#movix-project-tab-bar::tab:focus")
    selected = block(
        "QTabBar#movix-project-tab-bar::tab:selected,\n"
        "QTabBar#movix-project-tab-bar::tab:selected:hover,\n"
        "QTabBar#movix-project-tab-bar::tab:selected:pressed,\n"
        "QTabBar#movix-project-tab-bar::tab:selected:focus"
    )
    disabled = block(
        "QTabBar#movix-project-tab-bar::tab:disabled,\n"
        "QTabBar#movix-project-tab-bar::tab:disabled:hover,\n"
        "QTabBar#movix-project-tab-bar::tab:disabled:pressed,\n"
        "QTabBar#movix-project-tab-bar::tab:disabled:selected,\n"
        "QTabBar#movix-project-tab-bar::tab:disabled:selected:hover,\n"
        "QTabBar#movix-project-tab-bar::tab:disabled:selected:pressed,\n"
        "QTabBar#movix-project-tab-bar::tab:disabled:focus"
    )
    status_bar = block("QStatusBar#movix-status-bar")
    status_item = block("QStatusBar#movix-status-bar::item")

    assert "background: {{panel}};" in chrome
    assert "border: none;" in chrome
    assert "background: {{panel}};" in titlebar
    assert "border-bottom: 1px solid {{divider}};" in titlebar
    assert "background: {{panel}};" in tabs
    assert "background: {{panel}};" in tab_pane
    assert "border-top: 1px solid {{divider}};" in tab_pane
    assert "background: {{panel}};" in tab_bar
    assert "border: none;" in tab_bar
    assert "background: {{panel}};" in tab
    assert "color: {{text_secondary}};" in tab
    assert "padding: 5px 12px;" in tab
    assert "background: {{hover_overlay}};" in hover
    assert "background: {{pressed_overlay}};" in pressed
    assert "background: {{elevated_surface}};" in focus
    assert "background: {{selection}};" in selected
    assert "border-bottom: 1px solid {{accent_hover}};" in selected
    assert "color: {{text_on_accent}};" in selected
    assert "background: {{panel}};" in disabled
    assert "color: {{text_disabled}};" in disabled
    assert "background: {{panel}};" in status_bar
    assert "border-top: 1px solid {{divider}};" in status_bar
    assert "color: {{text_secondary}};" in status_item
    assert all(
        "qlineargradient" not in body
        for body in (tab, hover, pressed, focus, selected, disabled)
    )


def test_workspace_bands_render_surfaces_and_one_pixel_dividers() -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import (
        QFrame,
        QStatusBar,
        QTabWidget,
        QVBoxLayout,
        QWidget,
    )
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    owner = _QtSemanticThemeOwner(application=application)
    host = QWidget()
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)

    titlebar = QFrame(host)
    titlebar.setObjectName("movix-window-titlebar")
    titlebar.setFrameShape(QFrame.Shape.NoFrame)
    titlebar.setFixedHeight(40)
    tabs = QTabWidget(host)
    tabs.setObjectName("movix-project-tabs")
    tabs.tabBar().setObjectName("movix-project-tab-bar")
    tabs.addTab(QWidget(), "Project")
    tabs.addTab(QWidget(), "Second")
    status_bar = QStatusBar(host)
    status_bar.setObjectName("movix-status-bar")
    status_bar.showMessage("Real status")
    layout.addWidget(titlebar)
    layout.addWidget(tabs)
    layout.addWidget(status_bar)

    host.resize(360, 180)
    host.show()
    application.processEvents()

    def colors(widget: QWidget) -> set[str]:
        image = widget.grab().toImage()
        return {
            image.pixelColor(x, y).name().upper()
            for y in range(image.height())
            for x in range(image.width())
        }

    panel = QColor(owner.tokens.panel).name().upper()
    window = QColor(owner.tokens.window).name().upper()
    divider = QColor(owner.tokens.divider).name().upper()
    selection = QColor(owner.tokens.selection).name().upper()

    assert panel in colors(titlebar)
    assert divider in colors(titlebar)
    tab_colors = colors(tabs)
    assert panel in tab_colors
    assert window in tab_colors
    assert selection in tab_colors
    assert divider in tab_colors
    assert status_bar.currentMessage() == "Real status"
    assert panel in colors(status_bar)
    assert divider in colors(status_bar)


def test_workspace_visual_bands_use_dark_window_and_lighter_semantic_surface_hierarchy() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import (
        QHBoxLayout,
        QLabel,
        QStackedWidget,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    owner = _QtSemanticThemeOwner(application=application)
    host = QWidget()
    host_layout = QHBoxLayout(host)
    host_layout.setContentsMargins(0, 0, 0, 0)
    host_layout.setSpacing(8)

    media_panel = QWidget(host)
    media_panel.setObjectName("movix-media-reserved-shell")
    media_panel.setMinimumWidth(196)
    media_layout = QVBoxLayout(media_panel)
    media_layout.setContentsMargins(0, 0, 0, 0)
    media_layout.setSpacing(0)
    media_title = QLabel("Media", media_panel)
    media_title.setObjectName("movix-media-reserved-title")
    media_title.setFixedHeight(24)
    media_layout.addWidget(media_title)
    media_body = QWidget(media_panel)
    media_body.setObjectName("movix-media-reserved-body")
    media_layout.addWidget(media_body, 1)

    program_panel = QWidget(host)
    program_panel.setObjectName("movix-program-panel")
    program_panel.setMinimumWidth(360)
    program_layout = QVBoxLayout(program_panel)
    program_layout.setContentsMargins(0, 0, 0, 0)
    program_layout.setSpacing(0)
    program_title = QLabel("Program Monitor", program_panel)
    program_title.setObjectName("movix-program-monitor-title")
    program_title.setFixedHeight(24)
    program_layout.addWidget(program_title)
    program_monitor = QWidget(program_panel)
    program_monitor.setObjectName("movix-program-monitor")
    monitor_layout = QVBoxLayout(program_monitor)
    monitor_layout.setContentsMargins(8, 8, 8, 8)
    canvas = QLabel("Preview unavailable", program_monitor)
    canvas.setObjectName("_movix_reference_preview_placeholder")
    canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
    monitor_layout.addWidget(canvas)
    program_layout.addWidget(program_monitor, 1)

    dock = QWidget(host)
    dock.setObjectName("movix-secondary-tool-dock")
    dock.setMinimumWidth(260)
    dock_layout = QVBoxLayout(dock)
    dock_layout.setContentsMargins(0, 0, 0, 0)
    dock_layout.setSpacing(0)
    dock_title = QLabel("Program Settings", dock)
    dock_title.setObjectName("movix-secondary-tool-title")
    dock_title.setFixedHeight(24)
    dock_layout.addWidget(dock_title)
    stack = QStackedWidget(dock)
    stack.setObjectName("movix-secondary-tool-stack")
    stack.addWidget(QWidget(stack))
    dock_layout.addWidget(stack, 1)

    host_layout.addWidget(media_panel)
    host_layout.addWidget(program_panel, 1)
    host_layout.addWidget(dock)
    host.resize(920, 320)
    host.show()
    application.processEvents()

    def contains_color(widget: QWidget, value: str) -> bool:
        expected = QColor(value).name().upper()
        image = widget.grab().toImage()
        return any(
            image.pixelColor(x, y).name().upper() == expected
            for y in range(image.height())
            for x in range(image.width())
        )

    assert contains_color(host, owner.tokens.window)
    assert contains_color(media_panel, owner.tokens.panel)
    assert contains_color(media_body, owner.tokens.panel)
    assert contains_color(program_panel, owner.tokens.panel)
    assert contains_color(dock, owner.tokens.panel)
    assert contains_color(program_title, owner.tokens.panel)
    assert contains_color(dock_title, owner.tokens.divider)
    host.close()


def test_assistant_panel_uses_neutral_tokens_without_gradient() -> None:
    qss = _resource_text("movix.qss")

    def block(selector: str) -> str:
        match = re.search(
            rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\n\}}",
            qss,
            re.DOTALL,
        )
        assert match is not None
        return match.group("body")

    panel = block(
        "QWidget#movix-assistant-sidebar,\n"
        "QWidget#movix-assistant-window,\n"
        "QWidget#movix-assistant-panel"
    )
    entry = block("QToolButton#movix-assistant-entry")
    entry_hover = block("QToolButton#movix-assistant-entry:hover")
    entry_pressed = block("QToolButton#movix-assistant-entry:pressed")
    entry_focus = block("QToolButton#movix-assistant-entry:focus")
    header = block("QFrame#movix-assistant-header")
    suggestion = block('QToolButton[assistantSuggestion="true"]')
    suggestion_hover = block(
        'QToolButton[assistantSuggestion="true"]:hover'
    )
    muted = block(
        "QLabel#movix-assistant-intro,\n"
        "QLabel#movix-assistant-status"
    )
    draft = block("QPlainTextEdit#movix-assistant-draft")
    draft_focus = block("QPlainTextEdit#movix-assistant-draft:focus")
    send_disabled = block("QPushButton#movix-assistant-send:disabled")
    assistant_handle = block(
        "QSplitterHandle#movix-workspace-root-handle,\n"
        "QSplitterHandle#movix-workspace-assistant-handle,\n"
        "QSplitterHandle#movix-workspace-media-handle,\n"
        "QSplitterHandle#movix-workspace-upper-handle"
    )
    assistant_handle_hover = block(
        'QSplitterHandle#movix-workspace-root-handle'
        '[movixWorkspaceHover="true"],\n'
        'QSplitterHandle#movix-workspace-assistant-handle'
        '[movixWorkspaceHover="true"],\n'
        'QSplitterHandle#movix-workspace-media-handle'
        '[movixWorkspaceHover="true"],\n'
        'QSplitterHandle#movix-workspace-upper-handle'
        '[movixWorkspaceHover="true"]'
    )

    combined = "".join(
        (
            panel,
            entry,
            entry_hover,
            entry_pressed,
            entry_focus,
            header,
            suggestion,
            suggestion_hover,
            muted,
            draft,
            draft_focus,
            send_disabled,
            assistant_handle,
            assistant_handle_hover,
        )
    )
    assert "qlineargradient" not in combined
    assert "#" not in combined
    for token in (
        "panel",
        "surface",
        "divider",
        "text_primary",
        "text_secondary",
        "text_disabled",
        "hover_overlay",
        "pressed_overlay",
        "focus_ring",
    ):
        assert f"{{{{{token}}}}}" in combined
    assert "border: 1px solid {{focus_ring}};" in entry_focus
    assert "border: 1px solid {{focus_ring}};" in draft_focus
    assert "color: {{text_disabled}};" in send_disabled
    assert "background: {{window}};" in assistant_handle
    assert "border: none;" in assistant_handle
    assert "border-color: {{accent_hover}};" in assistant_handle_hover
    # The replaced right-side reserved shell route is gone from the theme.
    assert "movix-ai-reserved" not in qss
    assert "movix-workspace-ai-handle" not in qss


def test_form_and_dialog_control_states_use_semantic_tokens() -> None:
    qss = _resource_text("movix.qss")

    def block(selector: str) -> str:
        match = re.search(
            rf"{re.escape(selector)}\s*\{{(?P<body>.*?)\n\}}",
            qss,
            re.DOTALL,
        )
        assert match is not None
        return match.group("body")

    scroll_area = block("QScrollArea")
    assert "background: {{panel}};" in scroll_area
    assert "border: 1px solid {{divider}};" in scroll_area

    track = block("QScrollBar:vertical,\nQScrollBar:horizontal")
    track_hover = block(
        "QScrollBar:vertical:hover,\nQScrollBar:horizontal:hover"
    )
    track_pressed = block(
        "QScrollBar:vertical:pressed,\nQScrollBar:horizontal:pressed"
    )
    thumb = block(
        "QScrollBar::handle:vertical,\n"
        "QScrollBar::handle:horizontal"
    )
    thumb_hover = block(
        "QScrollBar::handle:vertical:hover,\n"
        "QScrollBar::handle:horizontal:hover"
    )
    thumb_pressed = block(
        "QScrollBar::handle:vertical:pressed,\n"
        "QScrollBar::handle:horizontal:pressed"
    )
    assert "background: {{surface}};" in track
    assert "background: {{panel}};" in track_hover
    assert "background: {{elevated_surface}};" in track_pressed
    assert "background: {{border}};" in thumb
    assert "background: {{accent_hover}};" in thumb_hover
    assert "background: {{accent}};" in thumb_pressed
    scrollbar_states = "".join(
        (track, track_hover, track_pressed, thumb, thumb_hover, thumb_pressed)
    )
    assert "min-height" not in scrollbar_states
    assert "min-width" not in scrollbar_states

    popup = block("QComboBox QAbstractItemView")
    popup_hover = block("QComboBox QAbstractItemView::item:hover")
    popup_selected = block("QComboBox QAbstractItemView::item:selected")
    assert "background: {{elevated_surface}};" in popup
    assert "border: 1px solid {{border}};" in popup
    assert "background: {{hover_overlay}};" in popup_hover
    assert "background: {{selection}};" in popup_selected
    assert "color: {{text_on_accent}};" in popup_selected

    radio = block("QRadioButton::indicator")
    radio_hover = block("QRadioButton::indicator:unchecked:hover")
    radio_pressed = block("QRadioButton::indicator:unchecked:pressed")
    radio_checked = block("QRadioButton::indicator:checked")
    radio_disabled = block("QRadioButton::indicator:disabled")
    assert "background: {{elevated_surface}};" in radio
    assert "background: {{hover_overlay}};" in radio_hover
    assert "background: {{pressed_overlay}};" in radio_pressed
    assert "border: 4px solid {{accent}};" in radio_checked
    assert "background: {{panel}};" in radio_disabled

    button_box = block("QDialogButtonBox")
    default_button = block("QDialogButtonBox QPushButton:default")
    default_pressed = block(
        "QDialogButtonBox QPushButton:default:pressed"
    )
    default_disabled = block(
        "QDialogButtonBox QPushButton:default:disabled"
    )
    assert "background: {{panel}};" in button_box
    assert "border-top: 1px solid {{divider}};" in button_box
    assert "background: {{accent}};" in default_button
    assert "color: {{text_on_accent}};" in default_button
    assert "background: {{brand_blue_pressed}};" in default_pressed
    assert "color: {{text_disabled}};" in default_disabled

    tooltip = block("QToolTip")
    assert "background: {{elevated_surface}};" in tooltip
    assert "border: 1px solid {{border}};" in tooltip
    assert "color: {{text_primary}};" in tooltip


def test_alpha_tokens_are_validated_by_qcolor_and_qss() -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QWidget

    manifest = json.loads(_resource_text("tokens.json"))
    assert manifest["hover_overlay"] == "#18FFFFFF"
    assert manifest["pressed_overlay"] == "#30000000"
    assert manifest["checked_overlay"] == "#C03B3560"
    for name in (
        "hover_overlay",
        "pressed_overlay",
        "checked_overlay",
    ):
        color = QColor(manifest[name])
        assert color.isValid()
        assert color.name(QColor.NameFormat.HexArgb).upper() == manifest[name]
        assert color.alpha() > 0
    assert "brand_blue_feather" not in manifest
    assert "brand_blue_transparent" not in manifest
    assert "pressed" not in manifest

    hover = QColor(manifest["hover_overlay"])
    pressed = QColor(manifest["pressed_overlay"])
    checked = QColor(manifest["checked_overlay"])
    assert (hover.red(), hover.green(), hover.blue()) == (255, 255, 255)
    assert (pressed.red(), pressed.green(), pressed.blue()) == (0, 0, 0)
    assert hover.alpha() < checked.alpha()
    assert pressed.alpha() < checked.alpha()
    assert checked not in (hover, pressed)

    _, style_sheet = _parse()
    application = _ensure_app()
    probe = QWidget()
    probe.setStyleSheet(style_sheet)
    probe.ensurePolished()
    qss_color = probe.palette().color(probe.backgroundRole())
    assert qss_color.isValid()

    overlay_probe = QWidget()
    overlay_probe.setStyleSheet(
        f"QWidget {{ background: {manifest['hover_overlay']}; }}"
    )
    overlay_probe.ensurePolished()
    assert (
        overlay_probe.palette()
        .color(overlay_probe.backgroundRole())
        .name(QColor.NameFormat.HexArgb)
        .upper()
        == manifest["hover_overlay"]
    )
    pressed_probe = QWidget()
    pressed_probe.setStyleSheet(
        f"QWidget {{ background: {manifest['pressed_overlay']}; }}"
    )
    pressed_probe.ensurePolished()
    assert (
        pressed_probe.palette()
        .color(pressed_probe.backgroundRole())
        .name(QColor.NameFormat.HexArgb)
        .upper()
        == manifest["pressed_overlay"]
    )
    assert application is _ensure_app()


def test_welcome_pressed_brand_token_is_deeper_saturated_and_readable() -> None:
    from PySide6.QtGui import QColor

    manifest = json.loads(_resource_text("tokens.json"))
    assert manifest["brand_blue"] == "#275DFF"
    assert manifest["brand_blue_pressed"] == "#1746E0"
    assert "pressed" not in manifest

    hover = QColor(manifest["brand_blue"])
    pressed = QColor(manifest["brand_blue_pressed"])
    assert pressed.lightnessF() < hover.lightnessF()
    assert pressed.saturationF() >= hover.saturationF()

    def relative_luminance(color: QColor) -> float:
        channels = (color.redF(), color.greenF(), color.blueF())
        linear = tuple(
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
            for channel in channels
        )
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    white_luminance = relative_luminance(QColor("#FFFFFF"))
    pressed_luminance = relative_luminance(pressed)
    assert (white_luminance + 0.05) / (pressed_luminance + 0.05) >= 4.5


def test_white_text_contrast_is_at_least_4_5_for_action_gradient_stops() -> None:
    manifest = json.loads(_resource_text("tokens.json"))
    for name in ("brand_blue", "brand_violet", "brand_action_end"):
        assert _contrast_ratio("#FFFFFF", manifest[name]) >= 4.5


def _contrast_ratio(first: str, second: str) -> float:
    first_luminance = _relative_luminance(first)
    second_luminance = _relative_luminance(second)
    lighter, darker = sorted((first_luminance, second_luminance), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _relative_luminance(color: str) -> float:
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data.pop("window"), "missing tokens"),
        (lambda data: data.__setitem__("unknown", "#FFFFFF"), "unknown tokens"),
        (lambda data: data.__setitem__("window", "#12345"), "hex color"),
        (lambda data: data.__setitem__("window", "blue"), "hex color"),
    ],
)
def test_manifest_validation_rejects_missing_extra_and_invalid_hex(change, message) -> None:
    data = json.loads(_resource_text("tokens.json"))
    change(data)
    with pytest.raises(ValueError, match=message):
        _parse(json.dumps(data))


def test_qss_validation_rejects_unknown_missing_and_unresolved_placeholders() -> None:
    manifest = _resource_text("tokens.json")
    qss = _resource_text("movix.qss")
    with pytest.raises(ValueError, match="missing placeholders"):
        _parse(manifest, qss.replace("{{window}}", "window"))
    with pytest.raises(ValueError, match="unknown placeholders"):
        _parse(manifest, qss.replace("{{window}}", "{{unknown}}"))

    import movix.ui.qt.semantic_theme as theme

    class _Pattern:
        def findall(self, _value):
            return tuple(theme._TOKEN_FIELDS)

        def sub(self, _repl, _value):
            return "{{window}}"

        def search(self, _value):
            return object()

    original = theme._QSS_PLACEHOLDER_PATTERN
    theme._QSS_PLACEHOLDER_PATTERN = _Pattern()
    try:
        with pytest.raises(ValueError, match="unresolved"):
            _parse(manifest, qss)
    finally:
        theme._QSS_PLACEHOLDER_PATTERN = original


def test_theme_resource_failures_are_private_and_classified(monkeypatch) -> None:
    import movix.ui.qt.semantic_theme as theme

    with pytest.raises(theme._ThemeStartupFailure) as invalid:
        _parse('{"window": "#FFFFFF"}')
    assert invalid.value.kind == "resource_invalid"

    monkeypatch.setattr(
        theme.resources,
        "files",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            FileNotFoundError("missing theme")
        ),
    )
    with pytest.raises(theme._ThemeStartupFailure) as unavailable:
        theme._load_theme_resources()
    assert unavailable.value.kind == "resource_unavailable"


def test_application_visual_failure_restores_palette_and_qss(monkeypatch) -> None:
    import movix.ui.qt.semantic_theme as theme

    application = _ensure_app()
    palette = application.palette()
    style_sheet = application.styleSheet()
    observer = _DiagnosticsObserver()
    monkeypatch.setattr(
        theme,
        "_build_palette",
        lambda _tokens: (_ for _ in ()).throw(RuntimeError("palette failure")),
    )
    with pytest.raises(theme._ThemeStartupFailure) as failure:
        theme._QtSemanticThemeOwner(
            application=application,
            _diagnostics_observer=observer,
        )
    assert failure.value.kind == "application_apply"
    assert application.palette() == palette
    assert application.styleSheet() == style_sheet
    assert [failure["code"] for failure in observer.failures] == [
        "qt_theme_application_apply_failed",
    ]
    assert observer.failures[0]["phase"] == "apply"


@pytest.mark.parametrize("capture_method", ("palette", "styleSheet"))
def test_application_capture_failure_is_observed_and_classified(
    monkeypatch,
    capture_method: str,
) -> None:
    import movix.ui.qt.semantic_theme as theme

    capture_error = RuntimeError(f"{capture_method} capture raw")

    class _CaptureApplication:
        current = None

        def __init__(self) -> None:
            type(self).current = self

        @classmethod
        def instance(cls):
            return cls.current

        def palette(self):
            if capture_method == "palette":
                raise capture_error
            return object()

        def styleSheet(self):
            if capture_method == "styleSheet":
                raise capture_error
            return ""

    application = _CaptureApplication()
    monkeypatch.setattr(theme, "QApplication", _CaptureApplication)
    observer = _DiagnosticsObserver()

    with pytest.raises(theme._ThemeStartupFailure) as failure:
        theme._QtSemanticThemeOwner(
            application=application,
            _diagnostics_observer=observer,
        )

    assert failure.value.kind == "application_capture"
    assert failure.value.__cause__ is capture_error
    assert str(capture_error) not in str(failure.value)
    assert [item["code"] for item in observer.failures] == [
        "qt_theme_application_capture_failed",
    ]
    assert observer.failures[0]["exception"] is capture_error


def test_package_resources_load_outside_repository_cwd(tmp_path) -> None:
    from movix.ui.qt.semantic_theme import _load_theme_resources

    current = os.getcwd()
    try:
        os.chdir(tmp_path)
        tokens, style_sheet = _load_theme_resources()
    finally:
        os.chdir(current)
    assert tokens.window == "#000000"
    assert "{{" not in style_sheet
    assert "QPushButton:focus" in style_sheet


def test_owner_applies_palette_and_qss_before_any_sink_exists() -> None:
    from PySide6.QtGui import QColor, QPalette
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    owner = _QtSemanticThemeOwner(application=application)
    assert (
        application.palette().color(QPalette.ColorRole.Window)
        == QColor("#000000")
    )
    assert application.palette().color(QPalette.ColorRole.Highlight) == QColor(
        owner.tokens.selection
    )
    assert application.styleSheet() == owner._style_sheet
    assert owner.theme_light_active() is False
    assert owner._sinks == {}


def test_delayed_sink_is_applied_immediately_and_removed_by_weakref() -> None:
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    owner = _QtSemanticThemeOwner(application=application)
    sink = _RecordingSink()
    assert owner.register_sink(sink) is True
    assert sink.value == owner.tokens
    assert sink.apply_calls == 1
    assert len(owner._sinks) == 1
    del sink
    gc.collect()
    assert owner._sinks == {}


def test_sink_failure_restores_only_sink_and_keeps_global_theme() -> None:
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    observer = _DiagnosticsObserver()
    owner = _QtSemanticThemeOwner(
        application=application,
        _diagnostics_observer=observer,
    )
    palette = application.palette()
    style_sheet = application.styleSheet()
    sink = _RecordingSink()
    sink.apply_error = RuntimeError("sink failed")
    assert owner.register_sink(sink) is False
    assert sink.value == "before"
    assert sink.restore_calls == 1
    assert application.palette() == palette
    assert application.styleSheet() == style_sheet
    assert owner._sinks == {}
    assert [failure["code"] for failure in observer.failures] == [
        "qt_theme_sink_apply_failed",
    ]
    assert observer.failures[0]["category"] == "qt_theme_projection_failure"
    assert observer.failures[0]["phase"] == "apply"
    assert observer.failures[0]["sink"] == "private_sink"


def test_registered_sink_failure_restores_and_keeps_registration() -> None:
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    observer = _DiagnosticsObserver()
    owner = _QtSemanticThemeOwner(
        application=application,
        _diagnostics_observer=observer,
    )
    sink = _RecordingSink()
    assert owner.register_sink(sink) is True
    sink.value = "registered-before"
    sink.apply_error = RuntimeError("reapply failed")

    assert owner.apply_sink(sink) is False
    assert sink.value == "registered-before"
    assert sink.restore_calls == 1
    assert id(sink) in owner._sinks
    assert [failure["code"] for failure in observer.failures] == [
        "qt_theme_sink_apply_failed",
    ]


def test_sink_capture_and_restore_failures_use_the_same_observer() -> None:
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    observer = _DiagnosticsObserver()
    owner = _QtSemanticThemeOwner(
        application=application,
        _diagnostics_observer=observer,
    )
    capture_failure = _RecordingSink()
    capture_failure.capture_error = RuntimeError("capture raw")
    assert owner.register_sink(capture_failure) is False

    restore_failure = _RecordingSink()
    restore_failure.apply_error = RuntimeError("apply raw")
    restore_failure.restore_error = RuntimeError("restore raw")
    assert owner.register_sink(restore_failure) is False
    assert [failure["code"] for failure in observer.failures] == [
        "qt_theme_sink_capture_failed",
        "qt_theme_sink_restore_failed",
        "qt_theme_sink_apply_failed",
    ]
    assert all(failure["category"] == "qt_theme_projection_failure" for failure in observer.failures)


def test_one_sink_failure_does_not_affect_another_sink_or_global_theme() -> None:
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    owner = _QtSemanticThemeOwner(application=application)
    good = _RecordingSink()
    bad = _RecordingSink()
    bad.apply_error = RuntimeError("bad sink")
    assert owner.register_sink(good) is True
    assert owner.register_sink(bad) is False
    assert good.value is owner.tokens
    assert bad.value == "before"
    assert len(owner._sinks) == 1


def test_sink_unavailable_returns_failure_without_registration() -> None:
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    observer = _DiagnosticsObserver()
    owner = _QtSemanticThemeOwner(
        application=application,
        _diagnostics_observer=observer,
    )
    sink = _RecordingSink(available=False)
    assert owner.register_sink(sink) is False
    assert owner._sinks == {}
    assert observer.failures == []


def test_theme_does_not_change_workspace_observation() -> None:
    from movix.app import Workspace
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    workspace = Workspace()
    before = workspace.observe()
    _QtSemanticThemeOwner(application=application)
    assert workspace.observe() == before


def test_real_timeline_and_preview_sinks_receive_tokens_without_project_change() -> None:
    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    render_owner = _TimelineRenderProjectionOwner(
        tab_id="tab-theme",
        session_id="session-theme",
        runtime_id="runtime-theme",
        runtime_generation=0,
    )
    adapter = _TimelineQuickAdapter(render_owner)
    panel = ReferencePreviewPanel()
    owner = _QtSemanticThemeOwner(application=application)
    application.processEvents()
    assert owner.register_sink(adapter) is True
    assert owner.register_sink(panel) is True
    assert adapter._semantic_theme_tokens is owner.tokens
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("themeTokens")["timeline_background"] == (
        owner.tokens.timeline_background
    )
    assert panel._semantic_theme_tokens is owner.tokens


def test_theme_module_has_no_product_or_lifecycle_dependency() -> None:
    from movix.ui.qt import semantic_theme

    source = inspect.getsource(semantic_theme)
    for forbidden in ("movix.core", "DocumentSession", "QAction", "PyAV", "QSettings", "QTimer"):
        assert forbidden not in source
    assert "logging" not in source
    assert "_LOGGER" not in source
    assert "def close(" not in source


def test_private_owner_is_not_exported_from_public_qt_package() -> None:
    import movix.ui.qt

    assert "_QtSemanticThemeOwner" not in movix.ui.qt.__all__


def _ensure_app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application
