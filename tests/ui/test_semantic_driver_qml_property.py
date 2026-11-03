"""Cross-version semantics for the semantic driver's QML property reads.

``QQuickItem.property`` returns a ``QJSValue`` for object and array valued QML
properties on PySide6 6.8 (Debian's LoongArch64 Qt), while 6.11 hands the Python
object back directly.  ``_qml_property`` normalises both to the plain Python
value, so every semantic driver observes one behaviour on both supported Qt
versions.  These tests pin that contract without needing a real QML scene.
"""

from __future__ import annotations

import importlib.util

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from tests.ui.support.semantic import _qml_property  # noqa: E402


class _Item:
    """Minimal stand-in for a QML item exposing ``property``."""

    def __init__(self, value: object) -> None:
        self._value = value

    def property(self, name: str) -> object:
        return self._value


def test_object_valued_qjs_value_is_unwrapped(qt_application: object) -> None:
    from PySide6.QtQml import QJSEngine

    engine = QJSEngine()
    payload = {"kind": "card", "rows": [1, 2]}
    script_value = engine.toScriptValue(payload)

    assert _qml_property(_Item(script_value), "projection") == payload


def test_plain_python_values_pass_through_unchanged() -> None:
    for value in ({"a": 1}, [1, 2], True, False, 3, "text", 0.5):
        assert _qml_property(_Item(value), "value") == value


def test_missing_value_falls_back_to_the_default() -> None:
    assert _qml_property(_Item(None), "value", {}) == {}
    assert _qml_property(_Item(None), "value") is None
