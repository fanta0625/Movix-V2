from __future__ import annotations

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QHeaderView,
        QLabel,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    ExitAggregateDecision,
    ExitLifecycleDependencyAction,
    ExitLifecycleDependencyPlanItem,
    ExitTabDecision,
    ExitTabPlanItem,
    ExitTaskAction,
    ExitTaskPlanItem,
    ExitWorkspacePlan,
)


class _WorkspaceExitDialog(QDialog):
    """Present one immutable aggregate Exit decision without owning lifecycle truth."""

    def __init__(
        self,
        decision: ExitAggregateDecision,
        parent: QWidget | None = None,
        *,
        error_message: str | None = None,
        return_only: bool = False,
    ) -> None:
        if not isinstance(decision, ExitAggregateDecision):
            raise TypeError("decision must be an ExitAggregateDecision")
        super().__init__(parent)
        self._decision = decision
        self._return_only = return_only
        self._tab_actions: dict[str, QComboBox] = {}
        self._task_actions: dict[tuple[str, str], QComboBox] = {}
        self._initial_focus: QWidget | None = None

        self.setWindowTitle("Exit Movix")
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(760, 420)
        self.setAccessibleName("Exit all projects")
        self.setAccessibleDescription(
            "Review every open project and choose safe actions before exiting."
        )

        layout = QVBoxLayout(self)
        heading = QLabel(
            "Review all open projects. Save or discard each dirty project, "
            "or return to editing.",
            self,
        )
        heading.setWordWrap(True)
        heading.setAccessibleName("Exit impact summary")
        layout.addWidget(heading)

        self._error_label = QLabel(self)
        self._error_label.setWordWrap(True)
        self._error_label.setObjectName("workspace-exit-error")
        self._error_label.setAccessibleName("Exit error")
        self._error_label.setText(error_message or "")
        self._error_label.setVisible(bool(error_message))
        layout.addWidget(self._error_label)
        self._queue_label = QLabel(self)
        self._queue_label.setWordWrap(True)
        self._queue_label.setObjectName("workspace-exit-queue")
        self._queue_label.setAccessibleName("Queued delivery tasks")
        self._queue_label.setVisible(False)
        layout.addWidget(self._queue_label)

        self._tree = QTreeWidget(self)
        self._tree.setObjectName("workspace-exit-summary")
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels(("Project", "State / impact", "Path", "Action"))
        self._tree.setRootIsDecorated(True)
        self._tree.setAlternatingRowColors(True)
        self._tree.setAccessibleName("Projects affected by Exit")
        header = self._tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._tree, 1)
        self._populate_tree()

        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        self._continue_button = self._buttons.button(
            QDialogButtonBox.StandardButton.Ok
        )
        self._return_button = self._buttons.button(
            QDialogButtonBox.StandardButton.Cancel
        )
        self._continue_button.setText(
            "Keep Waiting" if return_only else "Continue Exit"
        )
        self._return_button.setText("Return to Editing")
        self._continue_button.setAccessibleName(self._continue_button.text())
        self._return_button.setAccessibleName(self._return_button.text())
        self._continue_button.setDefault(not return_only)
        self._return_button.setAutoDefault(False)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        action_editors = (
            *self._tab_actions.values(),
            *self._task_actions.values(),
        )
        for current, following in zip(action_editors, action_editors[1:]):
            self.setTabOrder(current, following)
        if action_editors:
            self.setTabOrder(action_editors[-1], self._continue_button)
        self.setTabOrder(self._continue_button, self._return_button)
        self._update_submit_enabled()

    @property
    def decision(self) -> ExitAggregateDecision:
        return self._decision

    @property
    def summary_tree(self) -> QTreeWidget:
        return self._tree

    def set_queue_summary(self, text: str) -> None:
        """Show how many queued delivery tasks Exit will discard."""

        if not isinstance(text, str):
            raise TypeError("queue summary must be a string")
        self._queue_label.setText(text)
        self._queue_label.setVisible(bool(text))

    def set_tab_decision(
        self,
        tab_id: str,
        decision: ExitTabDecision,
    ) -> None:
        combo = self._tab_actions[tab_id]
        index = combo.findData(decision)
        if index < 0:
            raise ValueError("tab decision is not allowed by the Exit observation")
        combo.setCurrentIndex(index)

    def set_task_action(
        self,
        tab_id: str,
        task_observation_id: str,
        action: ExitTaskAction,
    ) -> None:
        combo = self._task_actions[(tab_id, task_observation_id)]
        index = combo.findData(action)
        if index < 0:
            raise ValueError("task action is not allowed by the Exit observation")
        combo.setCurrentIndex(index)

    def build_plan(self) -> ExitWorkspacePlan:
        if self._return_only:
            raise ValueError("return-only dialog does not build an Exit plan")
        tab_items = []
        lifecycle_items = []
        task_items = []
        for tab in self._decision.tabs:
            combo = self._tab_actions.get(tab.tab_id)
            if combo is not None:
                action_data = combo.currentData()
                try:
                    action = ExitTabDecision(action_data)
                except (TypeError, ValueError):
                    raise ValueError("every dirty Project requires a safe Exit action")
                tab_items.append(ExitTabPlanItem(tab.tab_id, tab.session_id, action))
            dependency = tab.lifecycle_dependency
            if dependency is not None:
                lifecycle_items.append(
                    ExitLifecycleDependencyPlanItem(
                        tab.tab_id,
                        tab.session_id,
                        dependency.owner_operation_id,
                        ExitLifecycleDependencyAction.WAIT,
                    )
                )
            for task in tab.tasks:
                action_data = self._task_actions[
                    (tab.tab_id, task.task_observation_id)
                ].currentData()
                try:
                    action = ExitTaskAction(action_data)
                except (TypeError, ValueError):
                    raise ValueError("every active task requires an explicit action")
                task_items.append(
                    ExitTaskPlanItem(
                        tab.tab_id,
                        tab.runtime_id,
                        task.task_observation_id,
                        action,
                    )
                )
        return ExitWorkspacePlan(
            self._decision.workspace_id,
            self._decision.operation_id,
            self._decision.decision_id,
            tuple(tab_items),
            tuple(lifecycle_items),
            tuple(task_items),
        )

    def _populate_tree(self) -> None:
        for tab in self._decision.tabs:
            state_parts = ["dirty" if tab.is_dirty else "clean"]
            if tab.has_attention:
                state_parts.append("needs attention")
            item = QTreeWidgetItem(
                self._tree,
                (
                    tab.display_name,
                    ", ".join(state_parts),
                    str(tab.path),
                    "",
                ),
            )
            item.setToolTip(0, tab.display_name)
            item.setToolTip(2, str(tab.path))
            if tab.allowed:
                combo = QComboBox(self._tree)
                combo.setAccessibleName(f"Exit action for {tab.display_name}")
                for action in tab.allowed:
                    combo.addItem(_tab_action_label(action), action)
                safe_index = combo.findData(ExitTabDecision.SAVE)
                combo.setCurrentIndex(safe_index)
                combo.setEnabled(not self._return_only)
                combo.currentIndexChanged.connect(self._update_submit_enabled)
                self._tree.setItemWidget(item, 3, combo)
                self._tab_actions[tab.tab_id] = combo
                self._remember_initial_focus(combo)
            else:
                item.setText(3, "No Project action")

            dependency = tab.lifecycle_dependency
            if dependency is not None:
                child = QTreeWidgetItem(
                    item,
                    (
                        dependency.display_label,
                        f"{dependency.status.value}: {dependency.wait_summary}",
                        "",
                        "Wait",
                    ),
                )
                child.setToolTip(1, dependency.wait_summary)

            for task in tab.tasks:
                child = QTreeWidgetItem(
                    item,
                    (
                        task.display_label,
                        f"{task.kind.value}: {task.phase_label}",
                        "",
                        "",
                    ),
                )
                combo = QComboBox(self._tree)
                combo.setAccessibleName(
                    f"Task action for {task.display_label} in {tab.display_name}"
                )
                summaries = dict(task.action_summaries)
                for action in task.allowed:
                    combo.addItem(
                        f"{_task_action_label(action)} — {summaries[action]}",
                        action,
                    )
                safe_index = combo.findData(ExitTaskAction.WAIT)
                if safe_index >= 0:
                    combo.setCurrentIndex(safe_index)
                else:
                    combo.setPlaceholderText("Choose an explicit task action")
                    combo.setCurrentIndex(-1)
                combo.setEnabled(not self._return_only)
                combo.currentIndexChanged.connect(self._update_submit_enabled)
                self._tree.setItemWidget(child, 3, combo)
                self._task_actions[(tab.tab_id, task.task_observation_id)] = combo
                self._remember_initial_focus(combo)
            item.setExpanded(True)

    def _remember_initial_focus(self, widget: QWidget) -> None:
        if self._initial_focus is None:
            self._initial_focus = widget

    def _update_submit_enabled(self, *_args: object) -> None:
        if not hasattr(self, "_continue_button"):
            return
        complete = self._return_only or (
            all(combo.currentIndex() >= 0 for combo in self._tab_actions.values())
            and all(
                combo.currentIndex() >= 0 for combo in self._task_actions.values()
            )
        )
        self._continue_button.setEnabled(complete)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._initial_focus is not None and not self._return_only:
            self._initial_focus.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self._return_button.setFocus(Qt.FocusReason.OtherFocusReason)


def _tab_action_label(action: ExitTabDecision) -> str:
    return {
        ExitTabDecision.SAVE: "Save",
        ExitTabDecision.DISCARD: "Discard changes",
    }[action]


def _task_action_label(action: ExitTaskAction) -> str:
    return {
        ExitTaskAction.WAIT: "Wait",
        ExitTaskAction.CANCEL: "Request cancellation",
        ExitTaskAction.ABANDON: "Abandon local result",
    }[action]
