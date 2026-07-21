from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

import pytest

from movix.app import CommandId, CommandReasonCode, CommandState, CommandStateSnapshot


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


_PRODUCT_COMMAND_IDS = (
    CommandId.DOCUMENT_NEW,
    CommandId.DOCUMENT_OPEN,
    CommandId.DOCUMENT_CLOSE,
    CommandId.DOCUMENT_SAVE,
    CommandId.DOCUMENT_SAVE_AS,
    CommandId.APPLICATION_EXIT,
    CommandId.EDIT_UNDO,
    CommandId.EDIT_REDO,
    CommandId.EDIT_SPLIT,
    CommandId.EDIT_DELETE,
    CommandId.VIEW_MEDIA_PANEL,
    CommandId.VIEW_THEME_LIGHT,
    CommandId.VIEW_THEME_DARK,
    CommandId.PLAYBACK_TOGGLE,
    CommandId.PLAYBACK_BEGIN,
    CommandId.PLAYBACK_RETRY,
    CommandId.EXPORT_OPEN_PANEL,
    CommandId.EXPORT_START,
    CommandId.EXPORT_CANCEL,
    CommandId.EXPORT_RETRY,
    CommandId.EXPORT_OPEN_OUTPUT,
    CommandId.HELP_ABOUT,
)
_HIDDEN_COMMAND_IDS = frozenset(
    {
        CommandId.DOCUMENT_OPEN_RECENT,
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_RESET,
        CommandId.PLAYBACK_PREVIOUS_FRAME,
        CommandId.PLAYBACK_NEXT_FRAME,
    }
)
_CHECKABLE_COMMAND_IDS = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
)
_EXPECTED_ACTIONS = {
    CommandId.DOCUMENT_NEW: ("新建工程…", ("Ctrl+N",)),
    CommandId.DOCUMENT_OPEN: ("打开工程…", ("Ctrl+O",)),
    CommandId.DOCUMENT_CLOSE: ("关闭工程", ("Ctrl+W",)),
    CommandId.DOCUMENT_SAVE: ("保存", ("Ctrl+S",)),
    CommandId.DOCUMENT_SAVE_AS: ("另存为…", ("Ctrl+Shift+S",)),
    CommandId.APPLICATION_EXIT: ("退出", ()),
    CommandId.EDIT_UNDO: ("撤销", ("Ctrl+Z",)),
    CommandId.EDIT_REDO: ("重做", ("Ctrl+Shift+Z", "Ctrl+Y")),
    CommandId.EDIT_SPLIT: ("在播放头处分割", ("Ctrl+B",)),
    CommandId.EDIT_DELETE: ("删除所选片段", ("Delete",)),
    CommandId.VIEW_MEDIA_PANEL: ("素材面板", ()),
    CommandId.VIEW_THEME_LIGHT: ("浅色", ()),
    CommandId.VIEW_THEME_DARK: ("深色", ()),
    CommandId.PLAYBACK_TOGGLE: ("播放/暂停", ("Space",)),
    CommandId.PLAYBACK_BEGIN: ("回到开头", ("Home",)),
    CommandId.PLAYBACK_RETRY: ("重试预览", ()),
    CommandId.EXPORT_OPEN_PANEL: ("导出 MP4…", ("Ctrl+E",)),
    CommandId.EXPORT_START: ("开始导出", ()),
    CommandId.EXPORT_CANCEL: ("取消导出", ()),
    CommandId.EXPORT_RETRY: ("重试导出", ()),
    CommandId.EXPORT_OPEN_OUTPUT: ("打开输出文件", ()),
    CommandId.HELP_ABOUT: ("关于 Movix", ()),
}


@pytest.fixture(scope="module")
def qt_app() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def registry(qt_app: Any) -> Any:
    from movix.ui.qt.command_actions import _QtCommandActionRegistry

    value = _QtCommandActionRegistry()
    try:
        yield value
    finally:
        value.close()
        value.deleteLater()
        qt_app.processEvents()


def _visible_state(
    command_id: CommandId,
    *,
    enabled: bool = True,
    reason_code: CommandReasonCode | None = None,
    user_text: str | None = None,
    checked: bool = False,
) -> CommandState:
    if enabled:
        assert reason_code is None
    else:
        assert reason_code is not None
    return CommandState(
        command_id=command_id,
        enabled=enabled,
        reason_code=reason_code,
        user_text=user_text,
        visible=True,
        checked=checked if command_id in _CHECKABLE_COMMAND_IDS else None,
    )


def _hidden_state(command_id: CommandId) -> CommandState:
    return CommandState(
        command_id=command_id,
        enabled=False,
        reason_code=CommandReasonCode.FEATURE_UNAVAILABLE,
        user_text=None,
        visible=False,
        checked=None,
    )


def _snapshot(
    command_revision: int,
    *,
    document_revision: int = 0,
    overrides: dict[CommandId, CommandState] | None = None,
) -> CommandStateSnapshot:
    replacements = {} if overrides is None else overrides
    states = tuple(
        replacements.get(
            command_id,
            _hidden_state(command_id)
            if command_id in _HIDDEN_COMMAND_IDS
            else _visible_state(command_id),
        )
        for command_id in CommandId
    )
    return CommandStateSnapshot(
        session_id="session-1",
        document_revision=document_revision,
        command_revision=command_revision,
        states=states,
    )


def _action_values(registry: Any) -> dict[CommandId, tuple[bool, bool, bool, str, str]]:
    return {
        command_id: (
            action.isVisible(),
            action.isEnabled(),
            action.isChecked(),
            action.toolTip(),
            action.statusTip(),
        )
        for command_id in _PRODUCT_COMMAND_IDS
        for action in (registry.action_for(command_id),)
    }


def test_registry_creates_only_the_exact_product_action_set_and_owns_it(
    registry: Any,
) -> None:
    from PySide6.QtGui import QAction

    actions = tuple(registry.action_for(command_id) for command_id in _PRODUCT_COMMAND_IDS)

    assert len(actions) == 22
    assert len({id(action) for action in actions}) == 22
    assert len(registry.findChildren(QAction)) == 22
    assert all(action.parent() is registry for action in actions)
    assert all(
        registry.action_for(command_id) is action
        for command_id, action in zip(_PRODUCT_COMMAND_IDS, actions, strict=True)
    )
    assert all(
        action.objectName() == f"movix.command.{command_id.value}"
        for command_id, action in zip(_PRODUCT_COMMAND_IDS, actions, strict=True)
    )
    for command_id in _HIDDEN_COMMAND_IDS:
        with pytest.raises(KeyError, match="no QAction is registered"):
            registry.action_for(command_id)
    with pytest.raises(TypeError, match="must be a CommandId"):
        registry.action_for(CommandId.DOCUMENT_NEW.value)  # type: ignore[arg-type]


def test_action_labels_shortcuts_and_checkability_are_fixed(registry: Any) -> None:
    from PySide6.QtGui import QKeySequence

    for command_id, (label, shortcuts) in _EXPECTED_ACTIONS.items():
        action = registry.action_for(command_id)

        assert action.text() == label
        assert action.shortcuts() == [QKeySequence(shortcut) for shortcut in shortcuts]
        assert action.isCheckable() is (command_id in _CHECKABLE_COMMAND_IDS)

    exit_action = registry.action_for(CommandId.APPLICATION_EXIT)
    assert QKeySequence("Alt+F4") not in exit_action.shortcuts()


def test_menu_and_toolbar_can_share_the_same_registry_action(
    registry: Any,
) -> None:
    from PySide6.QtWidgets import QMenu, QToolBar

    action = registry.action_for(CommandId.DOCUMENT_SAVE)
    menu = QMenu()
    toolbar = QToolBar()
    try:
        menu.addAction(action)
        toolbar.addAction(action)

        assert menu.actions() == [action]
        assert toolbar.actions() == [action]
        assert menu.actions()[0] is toolbar.actions()[0] is action
    finally:
        menu.deleteLater()
        toolbar.deleteLater()


def test_snapshot_projects_all_registered_action_properties(registry: Any) -> None:
    from movix.ui.qt.command_actions import _COMMAND_REASON_TEXT

    overrides: dict[CommandId, CommandState] = {}
    for index, command_id in enumerate(_PRODUCT_COMMAND_IDS):
        if index % 2:
            overrides[command_id] = _visible_state(
                command_id,
                enabled=False,
                reason_code=CommandReasonCode.MODAL_ACTIVE,
                checked=index % 3 == 0,
            )
        elif command_id in _CHECKABLE_COMMAND_IDS:
            overrides[command_id] = _visible_state(
                command_id,
                checked=index % 3 == 0,
            )
    snapshot = _snapshot(0, overrides=overrides)

    assert registry.apply_snapshot(snapshot) is True
    for command_id in _PRODUCT_COMMAND_IDS:
        state = snapshot.state_for(command_id)
        action = registry.action_for(command_id)

        assert action.isVisible() is state.visible
        assert action.isEnabled() is state.enabled
        assert action.isCheckable() is (command_id in _CHECKABLE_COMMAND_IDS)
        if command_id in _CHECKABLE_COMMAND_IDS:
            assert action.isChecked() is state.checked
        if state.enabled:
            assert action.toolTip() != _COMMAND_REASON_TEXT[CommandReasonCode.MODAL_ACTIVE]
            assert action.statusTip() == ""
        else:
            assert action.toolTip() == _COMMAND_REASON_TEXT[state.reason_code]
            assert action.statusTip() == _COMMAND_REASON_TEXT[state.reason_code]


def test_disabled_reason_uses_localized_override_and_clears_when_enabled(
    registry: Any,
) -> None:
    from movix.ui.qt.command_actions import _COMMAND_REASON_TEXT

    disabled = _snapshot(
        0,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=CommandReasonCode.DOCUMENT_CLEAN,
                user_text="   ",
            )
        },
    )
    assert registry.apply_snapshot(disabled) is True
    action = registry.action_for(CommandId.DOCUMENT_SAVE)
    assert action.toolTip() == _COMMAND_REASON_TEXT[CommandReasonCode.DOCUMENT_CLEAN]
    assert action.statusTip() == _COMMAND_REASON_TEXT[CommandReasonCode.DOCUMENT_CLEAN]

    overridden = _snapshot(
        1,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=CommandReasonCode.DOCUMENT_CLEAN,
                user_text="请先完成保存位置选择",
            )
        },
    )
    assert registry.apply_snapshot(overridden) is True
    assert action.toolTip() == "请先完成保存位置选择"
    assert action.statusTip() == "请先完成保存位置选择"

    assert registry.apply_snapshot(_snapshot(2)) is True
    assert action.toolTip() != "请先完成保存位置选择"
    assert action.statusTip() == ""


def test_reason_text_covers_every_reason_code() -> None:
    from movix.ui.qt.command_actions import _COMMAND_REASON_TEXT

    assert set(_COMMAND_REASON_TEXT) == set(CommandReasonCode)
    assert all(
        isinstance(text, str) and text.strip()
        for text in _COMMAND_REASON_TEXT.values()
    )


def test_trigger_emits_one_pure_command_id_and_restores_checked_state(
    registry: Any,
    qt_app: Any,
) -> None:
    enabled = _snapshot(
        0,
        overrides={
            CommandId.PLAYBACK_TOGGLE: _visible_state(
                CommandId.PLAYBACK_TOGGLE,
                checked=False,
            )
        },
    )
    assert registry.apply_snapshot(enabled) is True
    emitted: list[object] = []
    registry.command_triggered.connect(emitted.append)

    action = registry.action_for(CommandId.PLAYBACK_TOGGLE)
    action.trigger()
    qt_app.processEvents()

    assert action.isChecked() is False
    assert emitted == [CommandId.PLAYBACK_TOGGLE]
    assert all(isinstance(command_id, CommandId) for command_id in emitted)


def test_every_enabled_action_emits_its_command_id_once(registry: Any) -> None:
    assert registry.apply_snapshot(_snapshot(0)) is True
    emitted: list[object] = []
    registry.command_triggered.connect(emitted.append)

    for command_id in _PRODUCT_COMMAND_IDS:
        registry.action_for(command_id).trigger()

    assert emitted == list(_PRODUCT_COMMAND_IDS)


def test_hidden_action_is_not_visible_enabled_or_shortcut_triggerable(
    registry: Any,
    qt_app: Any,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget

    action = registry.action_for(CommandId.DOCUMENT_SAVE)
    host = QWidget()
    host.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    host.addAction(action)
    host.show()
    host.activateWindow()
    host.setFocus(Qt.FocusReason.OtherFocusReason)
    qt_app.processEvents()
    emitted: list[object] = []
    registry.command_triggered.connect(emitted.append)
    try:
        assert registry.apply_snapshot(_snapshot(0)) is True
        QTest.keyClick(host, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        qt_app.processEvents()
        assert emitted == [CommandId.DOCUMENT_SAVE]

        assert registry.apply_snapshot(
            _snapshot(
                1,
                overrides={CommandId.DOCUMENT_SAVE: _hidden_state(CommandId.DOCUMENT_SAVE)},
            )
        ) is True
        assert action.isVisible() is False
        assert action.isEnabled() is False
        QTest.keyClick(host, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        qt_app.processEvents()
        assert emitted == [CommandId.DOCUMENT_SAVE]
    finally:
        host.close()
        host.deleteLater()
        qt_app.processEvents()


def test_stale_and_idempotent_snapshots_preserve_the_latest_projection(
    registry: Any,
) -> None:
    newer = _snapshot(
        4,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=CommandReasonCode.DOCUMENT_CLEAN,
            )
        },
    )
    assert registry.apply_snapshot(newer) is True
    expected = _action_values(registry)

    older = _snapshot(3)
    assert registry.apply_snapshot(older) is False
    assert _action_values(registry) == expected

    same_projection = _snapshot(
        4,
        document_revision=99,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=CommandReasonCode.DOCUMENT_CLEAN,
            )
        },
    )
    assert registry.apply_snapshot(same_projection) is False
    assert _action_values(registry) == expected


def test_same_revision_conflict_and_invalid_snapshot_are_atomic(registry: Any) -> None:
    baseline = _snapshot(
        5,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=CommandReasonCode.DOCUMENT_CLEAN,
            )
        },
    )
    assert registry.apply_snapshot(baseline) is True
    expected = _action_values(registry)

    conflicts = (
        _snapshot(5),
        _snapshot(
            5,
            overrides={CommandId.DOCUMENT_SAVE: _hidden_state(CommandId.DOCUMENT_SAVE)},
        ),
        _snapshot(
            5,
            overrides={
                CommandId.DOCUMENT_SAVE: _visible_state(
                    CommandId.DOCUMENT_SAVE,
                    enabled=False,
                    reason_code=CommandReasonCode.DOCUMENT_CLEAN,
                ),
                CommandId.PLAYBACK_TOGGLE: _visible_state(
                    CommandId.PLAYBACK_TOGGLE,
                    checked=True,
                ),
            },
        ),
        _snapshot(
            5,
            overrides={
                CommandId.DOCUMENT_SAVE: _visible_state(
                    CommandId.DOCUMENT_SAVE,
                    enabled=False,
                    reason_code=CommandReasonCode.DOCUMENT_CLEAN,
                    user_text="请先完成保存位置选择",
                )
            },
        ),
    )
    for conflicting in conflicts:
        with pytest.raises(ValueError, match="same command_revision"):
            registry.apply_snapshot(conflicting)
        assert _action_values(registry) == expected

    malformed = _snapshot(6)
    object.__setattr__(malformed, "states", malformed.states[:-1])
    with pytest.raises(ValueError, match="every CommandId"):
        registry.apply_snapshot(malformed)
    assert _action_values(registry) == expected

    with pytest.raises(TypeError, match="CommandStateSnapshot"):
        registry.apply_snapshot(object())  # type: ignore[arg-type]
    assert _action_values(registry) == expected


def test_close_is_idempotent_and_disconnects_action_triggers(
    registry: Any,
) -> None:
    assert registry.apply_snapshot(_snapshot(0)) is True
    emitted: list[object] = []
    registry.command_triggered.connect(emitted.append)
    action = registry.action_for(CommandId.HELP_ABOUT)

    action.trigger()
    registry.close()
    registry.close()
    action.trigger()

    assert emitted == [CommandId.HELP_ABOUT]
    with pytest.raises(RuntimeError, match="is closed"):
        registry.action_for(CommandId.HELP_ABOUT)
    with pytest.raises(RuntimeError, match="is closed"):
        registry.apply_snapshot(_snapshot(1))


def test_registry_stays_private_and_has_no_forbidden_runtime_dependencies() -> None:
    import movix.app as app
    import movix.ui.qt as qt

    source = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "command_actions.py"
    ).read_text(encoding="utf-8")

    assert len(app.__all__) == 105
    assert len(set(app.__all__)) == 105
    assert len(qt.__all__) == 20
    assert len(set(qt.__all__)) == 20
    assert "_QtCommandActionRegistry" not in qt.__all__
    assert not hasattr(qt, "_QtCommandActionRegistry")
    for forbidden in (
        "from movix.core",
        "import movix.core",
        "Project",
        "DocumentSession",
        "CommandRouter",
        "CommandInvocation",
        "TimelineEditCoordinator",
        "AVPreviewCoordinator",
        "ExportCoordinator",
        "QWidget",
        "QGraphicsItem",
        "ViewModel",
        "PyAV",
        "QTimer",
        "threading",
        "Thread",
        "QShortcut",
    ):
        assert forbidden not in source
