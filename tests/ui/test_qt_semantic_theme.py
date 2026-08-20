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


def test_alpha_tokens_are_validated_by_qcolor_and_qss() -> None:
    from PySide6.QtGui import QColor
    from PySide6.QtWidgets import QWidget

    manifest = json.loads(_resource_text("tokens.json"))
    assert manifest["hover_overlay"] == "#18FFFFFF"
    assert manifest["pressed_overlay"] == "#30000000"
    assert manifest["checked_overlay"] == "#C028427F"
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
    assert tokens.window == "#0B0D12"
    assert "{{" not in style_sheet
    assert "QPushButton:focus" in style_sheet


def test_owner_applies_palette_and_qss_before_any_sink_exists() -> None:
    from PySide6.QtGui import QColor, QPalette
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    owner = _QtSemanticThemeOwner(application=application)
    assert application.palette().color(QPalette.ColorRole.Window) == QColor("#0B0D12")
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
    from movix.ui.qt import ReferencePreviewPanel, TimelineScene
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    application = _ensure_app()
    scene = TimelineScene()
    panel = ReferencePreviewPanel()
    owner = _QtSemanticThemeOwner(application=application)
    assert owner.register_sink(scene) is True
    assert owner.register_sink(panel) is True
    assert scene._semantic_theme_tokens is owner.tokens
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
