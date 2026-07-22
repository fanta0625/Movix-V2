from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError, fields
from enum import Enum
from pathlib import Path

import pytest

import movix.app as app
import movix.ui.qt as qt
from movix.app._canvas_session import (
    _CanvasPreset,
    _CanvasSessionSnapshot,
    _CanvasSessionStaleError,
    _CanvasSessionState,
)


class _OtherPreset(Enum):
    LANDSCAPE = "landscape"


def test_canvas_preset_is_a_closed_semantic_enum() -> None:
    assert issubclass(_CanvasPreset, str)
    assert list(_CanvasPreset) == [
        _CanvasPreset.LANDSCAPE,
        _CanvasPreset.PORTRAIT,
    ]
    assert [preset.value for preset in _CanvasPreset] == [
        "landscape",
        "portrait",
    ]


def test_snapshot_is_frozen_slotted_and_strictly_validated() -> None:
    snapshot = _CanvasSessionSnapshot(
        session_id=" canvas-session ",
        selected_preset=_CanvasPreset.LANDSCAPE,
    )

    assert snapshot.session_id == " canvas-session "
    assert snapshot.selected_preset is _CanvasPreset.LANDSCAPE
    assert [field.name for field in fields(_CanvasSessionSnapshot)] == [
        "session_id",
        "selected_preset",
    ]
    assert _CanvasSessionSnapshot.__slots__ == ("session_id", "selected_preset")
    with pytest.raises(FrozenInstanceError):
        snapshot.session_id = "other"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        snapshot.extra = "not allowed"  # type: ignore[misc]

    with pytest.raises(TypeError):
        _CanvasSessionSnapshot(
            session_id=1,  # type: ignore[arg-type]
            selected_preset=None,
        )
    with pytest.raises(ValueError):
        _CanvasSessionSnapshot(session_id=" \t", selected_preset=None)
    with pytest.raises(TypeError):
        _CanvasSessionSnapshot(
            session_id="session",
            selected_preset="landscape",  # type: ignore[arg-type]
        )
    with pytest.raises(TypeError):
        _CanvasSessionSnapshot(
            session_id="session",
            selected_preset=_OtherPreset.LANDSCAPE,  # type: ignore[arg-type]
        )


def test_new_state_has_no_active_canvas_session() -> None:
    state = _CanvasSessionState()

    assert state.observe(session_id="session") is None


def test_ready_activation_creates_an_unselected_session() -> None:
    state = _CanvasSessionState()

    snapshot = state.activate_ready_session(session_id="ready-session")

    assert snapshot == _CanvasSessionSnapshot(
        session_id="ready-session",
        selected_preset=None,
    )
    assert state.observe(session_id="ready-session") == snapshot


@pytest.mark.parametrize(
    "preset",
    (_CanvasPreset.LANDSCAPE, _CanvasPreset.PORTRAIT),
)
def test_select_commits_each_exact_canvas_preset(preset: _CanvasPreset) -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="ready-session")

    snapshot = state.select(session_id="ready-session", preset=preset)

    assert snapshot.session_id == "ready-session"
    assert snapshot.selected_preset is preset
    assert state.observe(session_id="ready-session") == snapshot


@pytest.mark.parametrize(
    "preset",
    ("landscape", "portrait", None, _OtherPreset.LANDSCAPE, object()),
)
def test_select_rejects_non_canvas_preset_values_atomically(preset: object) -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="ready-session")
    before = state.select(
        session_id="ready-session",
        preset=_CanvasPreset.LANDSCAPE,
    )

    with pytest.raises(TypeError):
        state.select(session_id="ready-session", preset=preset)  # type: ignore[arg-type]

    assert state.observe(session_id="ready-session") == before


@pytest.mark.parametrize("session_id", (None, 1, object()))
def test_non_string_session_identity_is_rejected(session_id: object) -> None:
    state = _CanvasSessionState()

    for operation in (
        lambda: state.activate_ready_session(session_id=session_id),  # type: ignore[arg-type]
        lambda: state.observe(session_id=session_id),  # type: ignore[arg-type]
        lambda: state.select(
            session_id=session_id,  # type: ignore[arg-type]
            preset=_CanvasPreset.LANDSCAPE,
        ),
        lambda: state.clear_session(session_id=session_id),  # type: ignore[arg-type]
    ):
        with pytest.raises(TypeError):
            operation()
    assert state.observe(session_id="valid-session") is None


@pytest.mark.parametrize("session_id", ("", " ", "\t\n"))
def test_blank_session_identity_is_rejected(session_id: str) -> None:
    state = _CanvasSessionState()

    for operation in (
        lambda: state.activate_ready_session(session_id=session_id),
        lambda: state.observe(session_id=session_id),
        lambda: state.select(
            session_id=session_id,
            preset=_CanvasPreset.LANDSCAPE,
        ),
        lambda: state.clear_session(session_id=session_id),
    ):
        with pytest.raises(ValueError):
            operation()
    assert state.observe(session_id="valid-session") is None


def test_session_identity_uses_the_original_exact_value() -> None:
    state = _CanvasSessionState()
    session_id = " Canvas Session "

    snapshot = state.activate_ready_session(session_id=session_id)

    assert snapshot.session_id == session_id
    assert state.observe(session_id="Canvas Session") is None
    assert state.observe(session_id=" canvas session ") is None


def test_same_session_activation_is_idempotent_and_preserves_selection() -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="same-session")
    selected = state.select(
        session_id="same-session",
        preset=_CanvasPreset.PORTRAIT,
    )

    activated_again = state.activate_ready_session(session_id="same-session")

    assert activated_again == selected
    assert activated_again.selected_preset is _CanvasPreset.PORTRAIT


def test_new_ready_session_replaces_the_old_selection() -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="old-session")
    state.select(session_id="old-session", preset=_CanvasPreset.LANDSCAPE)

    replacement = state.activate_ready_session(session_id="new-session")

    assert replacement == _CanvasSessionSnapshot(
        session_id="new-session",
        selected_preset=None,
    )
    assert state.observe(session_id="old-session") is None


def test_old_session_select_is_stale_and_cannot_change_new_session() -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="old-session")
    state.activate_ready_session(session_id="new-session")
    before = state.select(
        session_id="new-session",
        preset=_CanvasPreset.PORTRAIT,
    )

    with pytest.raises(_CanvasSessionStaleError):
        state.select(session_id="old-session", preset=_CanvasPreset.LANDSCAPE)

    assert state.observe(session_id="new-session") == before


def test_old_session_clear_is_stale_and_cannot_clear_new_session() -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="old-session")
    state.activate_ready_session(session_id="new-session")
    before = state.select(
        session_id="new-session",
        preset=_CanvasPreset.PORTRAIT,
    )

    with pytest.raises(_CanvasSessionStaleError):
        state.clear_session(session_id="old-session")

    assert state.observe(session_id="new-session") == before


def test_select_and_clear_without_an_active_session_are_stale_and_atomic() -> None:
    state = _CanvasSessionState()

    with pytest.raises(_CanvasSessionStaleError):
        state.select(session_id="missing-session", preset=_CanvasPreset.LANDSCAPE)
    with pytest.raises(_CanvasSessionStaleError):
        state.clear_session(session_id="missing-session")

    assert state.observe(session_id="missing-session") is None


def test_exact_session_clear_removes_the_canvas_session() -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="closing-session")
    state.select(
        session_id="closing-session",
        preset=_CanvasPreset.LANDSCAPE,
    )

    assert state.clear_session(session_id="closing-session") is None
    assert state.observe(session_id="closing-session") is None


def test_failed_stale_operations_leave_the_previous_snapshot_unchanged() -> None:
    state = _CanvasSessionState()
    state.activate_ready_session(session_id="active-session")
    before = state.select(
        session_id="active-session",
        preset=_CanvasPreset.LANDSCAPE,
    )

    with pytest.raises(_CanvasSessionStaleError):
        state.select(session_id="stale-session", preset=_CanvasPreset.PORTRAIT)
    with pytest.raises(_CanvasSessionStaleError):
        state.clear_session(session_id="stale-session")
    with pytest.raises(TypeError):
        state.select(
            session_id="active-session",
            preset="portrait",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError):
        state.activate_ready_session(session_id=" ")

    assert state.observe(session_id="active-session") == before


def test_state_has_no_revision_or_extra_business_truth() -> None:
    state = _CanvasSessionState()

    assert _CanvasSessionState.__slots__ == ("_session_id", "_selected_preset")
    assert not hasattr(state, "__dict__")
    assert not hasattr(state, "_revision")
    assert not hasattr(state, "_project")
    assert not hasattr(state, "_history")


def test_module_has_only_standard_library_dependencies() -> None:
    module_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "app"
        / "_canvas_session.py"
    )
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    imported_modules = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_modules.update(
        (node.module or "").split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 0
    )

    assert imported_modules <= {"__future__", "dataclasses", "enum"}
    source = module_path.read_text(encoding="utf-8")
    for forbidden in (
        "PySide6",
        "movix.export",
        "movix.core",
        "movix.editing",
        "DocumentSession",
        "command_state",
        "command_router",
    ):
        assert forbidden not in source


def test_private_canvas_names_do_not_enter_public_package_apis() -> None:
    private_names = {
        "_CanvasPreset",
        "_CanvasSessionSnapshot",
        "_CanvasSessionStaleError",
        "_CanvasSessionState",
    }

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    assert private_names.isdisjoint(app.__all__)
    assert private_names.isdisjoint(qt.__all__)
    for name in private_names:
        assert not hasattr(app, name)
        assert not hasattr(qt, name)
