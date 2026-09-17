from __future__ import annotations

import json
import re
import weakref
from dataclasses import dataclass, fields
from importlib import resources
from typing import Protocol

try:
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise


@dataclass(frozen=True, slots=True)
class _SemanticThemeTokens:
    """Immutable runtime projection of the private token manifest."""

    window: str
    surface: str
    panel: str
    elevated_surface: str
    border: str
    divider: str
    focus_ring: str
    text_primary: str
    text_secondary: str
    text_disabled: str
    text_on_accent: str
    accent: str
    accent_hover: str
    accent_violet: str
    brand_blue: str
    brand_blue_violet: str
    brand_violet: str
    brand_action_end: str
    brand_magenta: str
    brand_blue_pressed: str
    selection: str
    hover_overlay: str
    pressed_overlay: str
    checked_overlay: str
    error: str
    warning: str
    success: str
    timeline_background: str
    timeline_ruler: str
    timeline_grid: str
    video_clip: str
    audio_clip: str
    waveform: str
    linked_selection: str
    playhead: str
    thumbnail_placeholder: str


_TOKEN_FIELDS = frozenset(field.name for field in fields(_SemanticThemeTokens))
_HEX_PATTERN = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?\Z")
_QSS_PLACEHOLDER_PATTERN = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")
_REFERENCE_PREVIEW_PLACEHOLDER_OBJECT_NAME = "_movix_reference_preview_placeholder"
_THEME_DIAGNOSTICS_CATEGORY = "qt_theme_projection_failure"
_THEME_DIAGNOSTICS_ORIGIN = "semantic_theme"
_THEME_APPLICATION_SINK = "application"
_THEME_SINK_ALIASES = {
    "_TimelineQuickAdapter": "timeline_quick_adapter",
    "ReferencePreviewPanel": "reference_preview_panel",
}


class _ThemeStartupFailure(ValueError):
    """Private, classified failure boundary for application theme startup."""

    def __init__(self, kind: str, message: str) -> None:
        self.kind = kind
        super().__init__(message)


class _SemanticThemeSink(Protocol):
    """Private reversible sink used by the application theme composition."""

    def _semantic_theme_sink_available(self) -> bool: ...

    def _capture_semantic_theme_snapshot(self) -> object: ...

    def _apply_semantic_theme_tokens(self, tokens: _SemanticThemeTokens) -> None: ...

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None: ...


class _QtSemanticThemeOwner:
    """Own and project the one application-level Qt theme foundation."""

    def __init__(
        self,
        *,
        application: QApplication,
        timeline_adapter: _SemanticThemeSink | None = None,
        reference_preview_panel: _SemanticThemeSink | None = None,
        initial_light_active: bool | None = None,
        _diagnostics_observer: object | None = None,
    ) -> None:
        if not isinstance(application, QApplication):
            raise TypeError("application must be a QApplication")
        if (timeline_adapter is None) != (reference_preview_panel is None):
            raise TypeError(
                "timeline_adapter and reference_preview_panel must be paired"
            )
        if initial_light_active is not None:
            _require_bool(initial_light_active, "initial_light_active")
            if initial_light_active:
                raise ValueError("Light Theme is not implemented")

        self._application = application
        self._diagnostics_observer = _diagnostics_observer
        self._tokens, self._style_sheet = _load_theme_resources()
        try:
            self._original_palette = application.palette()
            self._original_style_sheet = application.styleSheet()
        except Exception as error:
            self._observe_theme_failure(
                sink=_THEME_APPLICATION_SINK,
                code="qt_theme_application_capture_failed",
                phase="capture",
                error=error,
            )
            raise _ThemeStartupFailure(
                "application_capture",
                "Qt theme palette or stylesheet capture failed",
            ) from error
        self._sinks: dict[int, weakref.ReferenceType[_SemanticThemeSink]] = {}
        self._apply_application_visuals()
        if timeline_adapter is not None and reference_preview_panel is not None:
            self.register_sink(timeline_adapter)
            self.register_sink(reference_preview_panel)

    @property
    def tokens(self) -> _SemanticThemeTokens:
        return self._tokens

    def theme_light_active(self) -> bool:
        """Return the fixed v0.1 product mode (dark/black obsidian)."""

        return False

    def register_sink(self, sink: _SemanticThemeSink) -> bool:
        """Apply current tokens immediately and retain only a weak sink ref."""

        try:
            if not _sink_available(sink, "sink"):
                return False
            sink_ref = weakref.ref(sink, self._sink_collected)
        except Exception:
            return False
        if not self._apply_sink_tokens(sink):
            return False
        self._sinks[id(sink)] = sink_ref
        return True

    def unregister_sink(self, sink: _SemanticThemeSink) -> None:
        self._sinks.pop(id(sink), None)

    def apply_sink(self, sink: _SemanticThemeSink) -> bool:
        """Re-project a registered sink without changing global theme state."""

        sink_ref = self._sinks.get(id(sink))
        if sink_ref is None or sink_ref() is not sink:
            return False
        return self._apply_sink_tokens(sink)

    def _apply_sink_tokens(self, sink: _SemanticThemeSink) -> bool:
        try:
            snapshot = sink._capture_semantic_theme_snapshot()
        except Exception as error:
            self._observe_theme_failure(
                sink=_theme_sink_alias(sink),
                code="qt_theme_sink_capture_failed",
                phase="capture",
                error=error,
            )
            return False
        try:
            sink._apply_semantic_theme_tokens(self._tokens)
        except Exception as error:
            try:
                sink._restore_semantic_theme_snapshot(snapshot)
            except Exception as restore_error:
                self._observe_theme_failure(
                    sink=_theme_sink_alias(sink),
                    code="qt_theme_sink_restore_failed",
                    phase="restore",
                    error=restore_error,
                )
            self._observe_theme_failure(
                sink=_theme_sink_alias(sink),
                code="qt_theme_sink_apply_failed",
                phase="apply",
                error=error,
            )
            return False
        return True

    def _observe_theme_failure(
        self,
        sink: object,
        *,
        code: str,
        phase: str,
        error: Exception,
    ) -> None:
        observer = self._diagnostics_observer
        if observer is None:
            return
        try:
            observe = getattr(observer, "_observe_qt_theme_projection_failure", None)
            if not callable(observe):
                return
            observe(
                source="qt",
                category=_THEME_DIAGNOSTICS_CATEGORY,
                origin=_THEME_DIAGNOSTICS_ORIGIN,
                sink=sink,
                code=code,
                phase=phase,
                lifecycle="failed",
                late_discarded=False,
                exception=error,
            )
        except BaseException:
            return

    def _apply_application_visuals(self) -> None:
        if QApplication.instance() is not self._application:
            raise RuntimeError("QApplication instance changed before theme application")
        if not self._application.thread().isCurrentThread():
            raise RuntimeError(
                "_QtSemanticThemeOwner must run on the QApplication GUI thread"
            )
        palette_snapshot = self._original_palette
        style_sheet_snapshot = self._original_style_sheet
        palette_touched = False
        style_sheet_touched = False
        try:
            palette_touched = True
            self._application.setPalette(_build_palette(self._tokens))
            style_sheet_touched = True
            self._application.setStyleSheet(self._style_sheet)
        except Exception as error:
            if style_sheet_touched:
                try:
                    self._application.setStyleSheet(style_sheet_snapshot)
                except Exception as restore_error:
                    self._observe_theme_failure(
                        sink=_THEME_APPLICATION_SINK,
                        code="qt_theme_application_restore_failed",
                        phase="restore",
                        error=restore_error,
                    )
            if palette_touched:
                try:
                    self._application.setPalette(palette_snapshot)
                except Exception as restore_error:
                    self._observe_theme_failure(
                        sink=_THEME_APPLICATION_SINK,
                        code="qt_theme_application_restore_failed",
                        phase="restore",
                        error=restore_error,
                    )
            self._observe_theme_failure(
                sink=_THEME_APPLICATION_SINK,
                code="qt_theme_application_apply_failed",
                phase="apply",
                error=error,
            )
            raise _ThemeStartupFailure(
                "application_apply",
                "Qt theme palette or stylesheet application failed",
            ) from error

    def _restore_application_visuals(self) -> None:
        try:
            self._application.setPalette(self._original_palette)
            self._application.setStyleSheet(self._original_style_sheet)
        except Exception as error:
            self._observe_theme_failure(
                sink=_THEME_APPLICATION_SINK,
                code="qt_theme_application_restore_failed",
                phase="restore",
                error=error,
            )
            raise

    def _sink_collected(self, sink_ref: weakref.ReferenceType) -> None:
        for sink_id, current_ref in tuple(self._sinks.items()):
            if current_ref is sink_ref:
                self._sinks.pop(sink_id, None)


def _load_theme_resources() -> tuple[_SemanticThemeTokens, str]:
    try:
        package = resources.files("movix.ui.qt")
        manifest_text = package.joinpath("resources", "theme", "tokens.json").read_text(
            encoding="utf-8"
        )
        qss_text = package.joinpath("resources", "theme", "movix.qss").read_text(
            encoding="utf-8"
        )
    except (FileNotFoundError, OSError, UnicodeError) as error:
        raise _ThemeStartupFailure(
            "resource_unavailable",
            "Qt theme resources are unavailable",
        ) from error
    return _parse_theme_resources(manifest_text, qss_text)


def _parse_theme_resources(
    manifest_text: str,
    qss_template: str,
) -> tuple[_SemanticThemeTokens, str]:
    if not isinstance(manifest_text, str) or not isinstance(qss_template, str):
        raise _ThemeStartupFailure(
            "resource_invalid",
            "Qt theme resources must be text",
        )
    try:
        manifest = json.loads(manifest_text)
    except (TypeError, json.JSONDecodeError) as error:
        raise _ThemeStartupFailure(
            "resource_invalid",
            "theme manifest must be valid JSON",
        ) from error
    if not isinstance(manifest, dict):
        raise _ThemeStartupFailure(
            "resource_invalid",
            "theme manifest must be an object",
        )
    manifest_keys = frozenset(manifest)
    missing = _TOKEN_FIELDS - manifest_keys
    extra = manifest_keys - _TOKEN_FIELDS
    if missing:
        raise _ThemeStartupFailure(
            "resource_invalid",
            f"theme manifest is missing tokens: {sorted(missing)}",
        )
    if extra:
        raise _ThemeStartupFailure(
            "resource_invalid",
            f"theme manifest has unknown tokens: {sorted(extra)}",
        )
    values: dict[str, str] = {}
    for name in _TOKEN_FIELDS:
        value = manifest[name]
        if not isinstance(value, str) or _HEX_PATTERN.fullmatch(value) is None:
            raise _ThemeStartupFailure(
                "resource_invalid",
                f"theme token {name!r} must be a six- or eight-digit hex color",
            )
        values[name] = value.upper()

    placeholders = frozenset(_QSS_PLACEHOLDER_PATTERN.findall(qss_template))
    unknown_placeholders = placeholders - _TOKEN_FIELDS
    if unknown_placeholders:
        raise _ThemeStartupFailure(
            "resource_invalid",
            f"QSS template has unknown placeholders: {sorted(unknown_placeholders)}",
        )
    missing_placeholders = _TOKEN_FIELDS - placeholders
    if missing_placeholders:
        raise _ThemeStartupFailure(
            "resource_invalid",
            f"QSS template is missing placeholders: {sorted(missing_placeholders)}",
        )
    style_sheet = _QSS_PLACEHOLDER_PATTERN.sub(
        lambda match: values[match.group(1)],
        qss_template,
    )
    if _QSS_PLACEHOLDER_PATTERN.search(style_sheet) is not None:
        raise _ThemeStartupFailure(
            "resource_invalid",
            "QSS template has unresolved placeholders",
        )
    return _SemanticThemeTokens(**values), style_sheet


def _default_theme_tokens() -> _SemanticThemeTokens:
    return _load_theme_resources()[0]


def _build_palette(tokens: _SemanticThemeTokens) -> QPalette:
    palette = QPalette()
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        _set_palette_group_colors(palette, group, tokens, text=tokens.text_primary)
    _set_palette_group_colors(
        palette,
        QPalette.ColorGroup.Disabled,
        tokens,
        text=tokens.text_disabled,
    )
    return palette


def _set_palette_group_colors(
    palette: QPalette,
    group: QPalette.ColorGroup,
    tokens: _SemanticThemeTokens,
    *,
    text: str,
) -> None:
    role_colors = (
        (QPalette.ColorRole.Window, tokens.window),
        (QPalette.ColorRole.WindowText, text),
        (QPalette.ColorRole.Base, tokens.surface),
        (QPalette.ColorRole.AlternateBase, tokens.elevated_surface),
        (QPalette.ColorRole.ToolTipBase, tokens.elevated_surface),
        (QPalette.ColorRole.ToolTipText, text),
        (QPalette.ColorRole.Text, text),
        (QPalette.ColorRole.Button, tokens.surface),
        (QPalette.ColorRole.ButtonText, text),
        (QPalette.ColorRole.BrightText, tokens.text_on_accent),
        (QPalette.ColorRole.Highlight, tokens.selection),
        (QPalette.ColorRole.HighlightedText, tokens.text_on_accent),
        (QPalette.ColorRole.Link, tokens.accent),
        (QPalette.ColorRole.LinkVisited, tokens.accent),
        (QPalette.ColorRole.Light, tokens.border),
        (QPalette.ColorRole.Midlight, tokens.border),
        (QPalette.ColorRole.Mid, tokens.border),
        (QPalette.ColorRole.Dark, tokens.border),
        (QPalette.ColorRole.Shadow, tokens.border),
        (QPalette.ColorRole.PlaceholderText, tokens.text_disabled),
        (QPalette.ColorRole.Accent, tokens.accent),
    )
    for role, color in role_colors:
        palette.setColor(group, role, QColor(color))


def _sink_available(sink: object, field: str) -> bool:
    method = getattr(sink, "_semantic_theme_sink_available")
    value = method()
    if not isinstance(value, bool):
        raise TypeError(f"{field} availability must return a bool")
    return value


def _theme_sink_alias(sink: object) -> str:
    return _THEME_SINK_ALIASES.get(type(sink).__name__, "private_sink")


def _require_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")
    return value
