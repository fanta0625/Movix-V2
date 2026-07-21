from __future__ import annotations

from dataclasses import dataclass

try:
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtGui import QAction, QKeySequence
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    CommandId,
    CommandReasonCode,
    CommandState,
    CommandStateSnapshot,
)


@dataclass(frozen=True, slots=True)
class _ActionSpec:
    text: str
    shortcuts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _ActionPresentation:
    command_id: CommandId
    visible: bool
    enabled: bool
    checked: bool
    reason_code: CommandReasonCode | None
    disabled_text: str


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
_CHECKABLE_COMMAND_IDS = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
)
_ACTION_SPECS = {
    CommandId.DOCUMENT_NEW: _ActionSpec("新建工程…", ("Ctrl+N",)),
    CommandId.DOCUMENT_OPEN: _ActionSpec("打开工程…", ("Ctrl+O",)),
    CommandId.DOCUMENT_CLOSE: _ActionSpec("关闭工程", ("Ctrl+W",)),
    CommandId.DOCUMENT_SAVE: _ActionSpec("保存", ("Ctrl+S",)),
    CommandId.DOCUMENT_SAVE_AS: _ActionSpec("另存为…", ("Ctrl+Shift+S",)),
    CommandId.APPLICATION_EXIT: _ActionSpec("退出"),
    CommandId.EDIT_UNDO: _ActionSpec("撤销", ("Ctrl+Z",)),
    CommandId.EDIT_REDO: _ActionSpec("重做", ("Ctrl+Shift+Z", "Ctrl+Y")),
    CommandId.EDIT_SPLIT: _ActionSpec("在播放头处分割", ("Ctrl+B",)),
    CommandId.EDIT_DELETE: _ActionSpec("删除所选片段", ("Delete",)),
    CommandId.VIEW_MEDIA_PANEL: _ActionSpec("素材面板"),
    CommandId.VIEW_THEME_LIGHT: _ActionSpec("浅色"),
    CommandId.VIEW_THEME_DARK: _ActionSpec("深色"),
    CommandId.PLAYBACK_TOGGLE: _ActionSpec("播放/暂停", ("Space",)),
    CommandId.PLAYBACK_BEGIN: _ActionSpec("回到开头", ("Home",)),
    CommandId.PLAYBACK_RETRY: _ActionSpec("重试预览"),
    CommandId.EXPORT_OPEN_PANEL: _ActionSpec("导出 MP4…", ("Ctrl+E",)),
    CommandId.EXPORT_START: _ActionSpec("开始导出"),
    CommandId.EXPORT_CANCEL: _ActionSpec("取消导出"),
    CommandId.EXPORT_RETRY: _ActionSpec("重试导出"),
    CommandId.EXPORT_OPEN_OUTPUT: _ActionSpec("打开输出文件"),
    CommandId.HELP_ABOUT: _ActionSpec("关于 Movix"),
}
_COMMAND_REASON_TEXT = {
    CommandReasonCode.NO_DOCUMENT: "请先新建或打开工程",
    CommandReasonCode.DOCUMENT_CLOSED: "工程已关闭，请新建或打开工程",
    CommandReasonCode.DOCUMENT_OPENING: "正在打开工程，请稍候",
    CommandReasonCode.DOCUMENT_SAVING: "正在保存工程，请稍候",
    CommandReasonCode.DOCUMENT_CLOSING: "正在关闭工程，请稍候",
    CommandReasonCode.DOCUMENT_CLEAN: "工程没有需要保存的更改",
    CommandReasonCode.DOCUMENT_SAVE_AS_REQUIRED: "请使用“另存为”选择新位置",
    CommandReasonCode.MODAL_ACTIVE: "请先完成当前对话框",
    CommandReasonCode.TIMELINE_DRAG_ACTIVE: "请先完成当前拖拽",
    CommandReasonCode.EXPORT_ACTIVE: "请先完成或取消当前导出",
    CommandReasonCode.EXPORT_JOB_ACTIVE: "已有导出任务正在进行",
    CommandReasonCode.EXPORT_JOB_INACTIVE: "当前没有可取消的导出任务",
    CommandReasonCode.NO_SELECTION: "请先选择一个可编辑的片段",
    CommandReasonCode.FOCUS_OUTSIDE_SCOPE: "请将焦点切换到可操作区域",
    CommandReasonCode.NOTHING_TO_UNDO: "没有可撤销的操作",
    CommandReasonCode.NOTHING_TO_REDO: "没有可重做的操作",
    CommandReasonCode.PREVIEW_CLOSED: "请先打开工程预览",
    CommandReasonCode.PREVIEW_ERROR: "预览出错，请重试预览",
    CommandReasonCode.PREVIEW_RETRY_UNAVAILABLE: "当前预览无需重试",
    CommandReasonCode.TIMELINE_EMPTY: "时间轴为空，请先添加片段",
    CommandReasonCode.CANVAS_UNSELECTED: "请先选择导出画布",
    CommandReasonCode.EXPORT_RETRY_UNAVAILABLE: "当前没有可重试的导出",
    CommandReasonCode.EXPORT_OUTPUT_UNAVAILABLE: "当前没有可打开的导出文件",
    CommandReasonCode.FEATURE_UNAVAILABLE: "当前功能暂不可用",
    CommandReasonCode.COMMAND_STATE_STALE: "命令状态已更新，请重试",
}

if tuple(_ACTION_SPECS) != _PRODUCT_COMMAND_IDS:
    raise AssertionError("action specifications must follow product command order")
if frozenset(_COMMAND_REASON_TEXT) != frozenset(CommandReasonCode):
    raise AssertionError("command reason text must cover every CommandReasonCode")


class _QtCommandActionRegistry(QObject):
    """Apply snapshots onto one reusable QAction per supported command."""

    command_triggered = Signal(object)

    def __init__(self, *, parent: QObject | None = None) -> None:
        if parent is not None and not isinstance(parent, QObject):
            raise TypeError("parent must be a QObject or None")
        super().__init__(parent)
        self._actions: dict[CommandId, QAction] = {}
        self._trigger_slots: dict[CommandId, object] = {}
        self._last_command_revision: int | None = None
        self._last_presentation: tuple[_ActionPresentation, ...] | None = None
        self._closed = False

        for command_id in _PRODUCT_COMMAND_IDS:
            spec = _ACTION_SPECS[command_id]
            action = QAction(spec.text, self)
            action.setObjectName(f"movix.command.{command_id.value}")
            action.setCheckable(command_id in _CHECKABLE_COMMAND_IDS)
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            if spec.shortcuts:
                action.setShortcuts(
                    [QKeySequence(shortcut) for shortcut in spec.shortcuts]
                )
            action.setVisible(False)
            action.setEnabled(False)

            def trigger_slot(
                _checked: bool = False,
                *,
                command: CommandId = command_id,
            ) -> None:
                self._on_action_triggered(command)

            action.triggered.connect(trigger_slot)
            self._actions[command_id] = action
            self._trigger_slots[command_id] = trigger_slot

    def action_for(self, command_id: CommandId) -> QAction:
        """Return the registry-owned QAction for one supported CommandId."""

        self._ensure_open()
        if not isinstance(command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        try:
            return self._actions[command_id]
        except KeyError as error:
            raise KeyError(
                f"no QAction is registered for {command_id.value}"
            ) from error

    def apply_snapshot(self, snapshot: CommandStateSnapshot) -> bool:
        """Apply a newer complete command-state projection atomically."""

        self._ensure_open()
        presentation = _presentation_for_snapshot(snapshot)
        command_revision = snapshot.command_revision
        if self._last_command_revision is not None:
            if command_revision < self._last_command_revision:
                return False
            if command_revision == self._last_command_revision:
                if presentation != self._last_presentation:
                    raise ValueError(
                        "the same command_revision has a different QAction projection"
                    )
                return False

        for item in presentation:
            action = self._actions[item.command_id]
            action.setVisible(item.visible)
            action.setEnabled(item.enabled)
            if action.isCheckable():
                action.setChecked(item.checked)
            action.setToolTip(item.disabled_text)
            action.setStatusTip(item.disabled_text)

        self._last_command_revision = command_revision
        self._last_presentation = presentation
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for command_id, action in self._actions.items():
            _disconnect_signal(action.triggered, self._trigger_slots[command_id])
            action.setEnabled(False)
            action.setVisible(False)

    def _on_action_triggered(self, command_id: CommandId) -> None:
        if self._closed or self._last_presentation is None:
            return
        item = self._last_presentation[_PRODUCT_COMMAND_IDS.index(command_id)]
        if not item.visible or not item.enabled:
            return
        action = self._actions[command_id]
        if action.isCheckable():
            action.setChecked(item.checked)
        self.command_triggered.emit(command_id)

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("_QtCommandActionRegistry is closed")


def _presentation_for_snapshot(
    snapshot: CommandStateSnapshot,
) -> tuple[_ActionPresentation, ...]:
    if not isinstance(snapshot, CommandStateSnapshot):
        raise TypeError("snapshot must be a CommandStateSnapshot")
    _validate_snapshot(snapshot)
    states = {state.command_id: state for state in snapshot.states}
    return tuple(
        _presentation_for_state(states[command_id])
        for command_id in _PRODUCT_COMMAND_IDS
    )


def _presentation_for_state(state: CommandState) -> _ActionPresentation:
    if state.enabled:
        disabled_text = ""
    elif state.user_text is not None and state.user_text.strip():
        disabled_text = state.user_text.strip()
    else:
        if state.reason_code is None:
            raise ValueError("disabled CommandState requires a reason_code")
        disabled_text = _COMMAND_REASON_TEXT[state.reason_code]
    checked = False if state.checked is None else state.checked
    return _ActionPresentation(
        command_id=state.command_id,
        visible=state.visible,
        enabled=state.enabled,
        checked=checked,
        reason_code=state.reason_code,
        disabled_text=disabled_text,
    )


def _validate_snapshot(snapshot: CommandStateSnapshot) -> None:
    if snapshot.session_id is not None:
        if not isinstance(snapshot.session_id, str):
            raise TypeError("snapshot.session_id must be a string or None")
        if not snapshot.session_id.strip():
            raise ValueError("snapshot.session_id must be non-empty when provided")
    _validate_revision(snapshot.document_revision, "snapshot.document_revision")
    _validate_revision(snapshot.command_revision, "snapshot.command_revision")
    if not isinstance(snapshot.states, tuple):
        raise TypeError("snapshot.states must be a tuple")
    expected_commands = tuple(CommandId)
    if len(snapshot.states) != len(expected_commands):
        raise ValueError("snapshot.states must contain every CommandId exactly once")
    if any(not isinstance(state, CommandState) for state in snapshot.states):
        raise TypeError("snapshot.states must contain CommandState values")
    actual_commands = tuple(state.command_id for state in snapshot.states)
    if actual_commands != expected_commands:
        raise ValueError("snapshot.states must follow CommandId declaration order")
    for state in snapshot.states:
        _validate_state(state)


def _validate_state(state: CommandState) -> None:
    if not isinstance(state.command_id, CommandId):
        raise TypeError("CommandState.command_id must be a CommandId")
    _validate_bool(state.visible, "CommandState.visible")
    _validate_bool(state.enabled, "CommandState.enabled")
    if state.reason_code is not None and not isinstance(
        state.reason_code,
        CommandReasonCode,
    ):
        raise TypeError("CommandState.reason_code must be a CommandReasonCode or None")
    if state.user_text is not None and not isinstance(state.user_text, str):
        raise TypeError("CommandState.user_text must be a string or None")
    if state.checked is not None:
        _validate_bool(state.checked, "CommandState.checked")
    if state.enabled != (state.reason_code is None):
        raise ValueError("CommandState enabled and reason_code disagree")
    if not state.visible:
        if (
            state.enabled
            or state.reason_code is not CommandReasonCode.FEATURE_UNAVAILABLE
            or state.user_text is not None
            or state.checked is not None
        ):
            raise ValueError("hidden CommandState must use the hidden state")
        return
    if state.reason_code is CommandReasonCode.FEATURE_UNAVAILABLE:
        raise ValueError("feature_unavailable CommandState must be hidden")
    if state.command_id in _CHECKABLE_COMMAND_IDS:
        if not isinstance(state.checked, bool):
            raise TypeError("visible checkable CommandState requires checked bool")
    elif state.checked is not None:
        raise ValueError("non-checkable CommandState must use checked=None")


def _validate_revision(value: object, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an integer")
    if value < 0:
        raise ValueError(f"{field} must be non-negative")


def _validate_bool(value: object, field: str) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")


def _disconnect_signal(signal: object, slot: object) -> None:
    try:
        signal.disconnect(slot)  # type: ignore[union-attr]
    except (RuntimeError, TypeError):
        pass
