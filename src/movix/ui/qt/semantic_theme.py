from __future__ import annotations

from dataclasses import dataclass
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
    """Closed, private semantic colors for the two built-in Qt modes."""

    window: str
    surface: str
    elevated_surface: str
    border: str
    text_primary: str
    text_secondary: str
    text_disabled: str
    text_on_accent: str
    accent: str
    selection: str
    error: str
    warning: str
    success: str
    timeline_background: str
    timeline_ruler: str
    timeline_grid: str
    video_clip: str
    audio_clip: str
    linked_selection: str
    playhead: str
    thumbnail_placeholder: str


# These are intentionally the only built-in semantic color tables. The values
# are private implementation details; fields, not concrete colors, are stable.
_LIGHT_TOKENS = _SemanticThemeTokens(
    window="#f8fafc",
    surface="#ffffff",
    elevated_surface="#f1f5f9",
    border="#cbd5e1",
    text_primary="#0f172a",
    text_secondary="#64748b",
    text_disabled="#94a3b8",
    text_on_accent="#ffffff",
    accent="#1e40af",
    selection="#172554",
    error="#b91c1c",
    warning="#b45309",
    success="#047857",
    timeline_background="#f8fafc",
    timeline_ruler="#e2e8f0",
    timeline_grid="#e2e8f0",
    video_clip="#1d4ed8",
    audio_clip="#047857",
    linked_selection="#6d28d9",
    playhead="#dc2626",
    thumbnail_placeholder="#e2e8f0",
)

_DARK_TOKENS = _SemanticThemeTokens(
    window="#111827",
    surface="#1f2937",
    elevated_surface="#334155",
    border="#64748b",
    text_primary="#f8fafc",
    text_secondary="#cbd5e1",
    text_disabled="#94a3b8",
    text_on_accent="#ffffff",
    accent="#1e40af",
    selection="#172554",
    error="#f87171",
    warning="#fbbf24",
    success="#34d399",
    timeline_background="#0f172a",
    timeline_ruler="#1e293b",
    timeline_grid="#334155",
    video_clip="#1d4ed8",
    audio_clip="#047857",
    linked_selection="#6d28d9",
    playhead="#fb7185",
    thumbnail_placeholder="#020617",
)

_REFERENCE_PREVIEW_PLACEHOLDER_OBJECT_NAME = "_movix_reference_preview_placeholder"


class _SemanticThemeSink(Protocol):
    """Private reversible sink used by the application theme transaction."""

    def _semantic_theme_sink_available(self) -> bool: ...

    def _capture_semantic_theme_snapshot(self) -> object: ...

    def _apply_semantic_theme_tokens(self, tokens: _SemanticThemeTokens) -> None: ...

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None: ...


class _QtSemanticThemeOwner:
    """Own the one private Light/Dark truth and atomically apply its tokens."""

    def __init__(
        self,
        *,
        application: QApplication,
        timeline_scene: _SemanticThemeSink,
        reference_preview_panel: _SemanticThemeSink,
        initial_light_active: bool,
    ) -> None:
        if not isinstance(application, QApplication):
            raise TypeError("application must be a QApplication")
        _require_bool(initial_light_active, "initial_light_active")
        self._application = application
        self._timeline_scene = timeline_scene
        self._reference_preview_panel = reference_preview_panel
        # This transient None exists only while __init__ executes; successful
        # construction always exposes exactly one strict bool truth.
        self._theme_light_active: bool | None = None
        if self._activate(initial_light_active) is not True:
            raise RuntimeError("Qt semantic theme resources are unavailable")

    def theme_light_active(self) -> bool:
        """Return the one provider-ready Light/Dark truth as a strict bool."""

        active = self._theme_light_active
        if not isinstance(active, bool):
            raise RuntimeError("Qt semantic theme owner is not initialized")
        return active

    def activate_light(self) -> bool:
        return self._activate(True)

    def activate_dark(self) -> bool:
        return self._activate(False)

    def _activate(self, target_light_active: bool) -> bool:
        _require_bool(target_light_active, "target_light_active")
        if not self._resources_available():
            return False
        if self._theme_light_active is target_light_active:
            return True

        tokens = _tokens_for(target_light_active)
        palette = _build_palette(tokens)
        style_sheet = _build_application_style_sheet(tokens)
        palette_snapshot = self._application_palette_snapshot()
        style_sheet_snapshot = self._application_style_sheet_snapshot()
        timeline_snapshot = self._timeline_scene._capture_semantic_theme_snapshot()
        preview_snapshot = (
            self._reference_preview_panel._capture_semantic_theme_snapshot()
        )

        palette_touched = False
        style_sheet_touched = False
        timeline_touched = False
        preview_touched = False
        try:
            palette_touched = True
            self._set_application_palette(palette)
            style_sheet_touched = True
            self._set_application_style_sheet(style_sheet)
            timeline_touched = True
            self._timeline_scene._apply_semantic_theme_tokens(tokens)
            preview_touched = True
            self._reference_preview_panel._apply_semantic_theme_tokens(tokens)
        except Exception:
            if preview_touched:
                self._reference_preview_panel._restore_semantic_theme_snapshot(
                    preview_snapshot
                )
            if timeline_touched:
                self._timeline_scene._restore_semantic_theme_snapshot(
                    timeline_snapshot
                )
            if style_sheet_touched:
                self._set_application_style_sheet(style_sheet_snapshot)
            if palette_touched:
                self._set_application_palette(palette_snapshot)
            raise

        self._theme_light_active = target_light_active
        return True

    def _resources_available(self) -> bool:
        if QApplication.instance() is not self._application:
            return False
        if not self._application.thread().isCurrentThread():
            raise RuntimeError(
                "_QtSemanticThemeOwner must run on the QApplication GUI thread"
            )
        return (
            _sink_available(self._timeline_scene, "timeline_scene")
            and _sink_available(
                self._reference_preview_panel,
                "reference_preview_panel",
            )
        )

    def _application_palette_snapshot(self) -> QPalette:
        return self._application.palette()

    def _application_style_sheet_snapshot(self) -> str:
        return self._application.styleSheet()

    def _set_application_palette(self, palette: QPalette) -> None:
        self._application.setPalette(palette)

    def _set_application_style_sheet(self, style_sheet: str) -> None:
        self._application.setStyleSheet(style_sheet)


def _tokens_for(light_active: bool) -> _SemanticThemeTokens:
    _require_bool(light_active, "light_active")
    return _LIGHT_TOKENS if light_active else _DARK_TOKENS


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


def _build_application_style_sheet(tokens: _SemanticThemeTokens) -> str:
    return (
        f"QLabel#{_REFERENCE_PREVIEW_PLACEHOLDER_OBJECT_NAME} {{\n"
        f"    background: {tokens.thumbnail_placeholder};\n"
        f"    color: {tokens.text_primary};\n"
        f"    border: 1px solid {tokens.border};\n"
        "    font-size: 16px;\n"
        "    font-weight: 600;\n"
        "    padding: 12px;\n"
        "}\n"
    )


def _sink_available(sink: object, field: str) -> bool:
    method = getattr(sink, "_semantic_theme_sink_available")
    value = method()
    if not isinstance(value, bool):
        raise TypeError(f"{field} availability must return a bool")
    return value


def _require_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")
    return value
