"""Private WindowModal Recovery review and cleanup dialog."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

try:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QAbstractItemView,
        QDialog,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:  # pragma: no cover - import guard
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    ProjectRecoveryOwner,
    ProjectRecoveryState,
    RecoveryCandidate,
    RecoveryCandidateGroup,
    RecoveryCandidateState,
    RecoveryIssueCode,
    RecoveryProtectionState,
)

from ._message_dialog import _DialogAction, _MessageDialog


_STATE_TEXT: dict[RecoveryCandidateState, str] = {
    RecoveryCandidateState.USABLE: "Recoverable",
    RecoveryCandidateState.PENDING: "Incomplete",
    RecoveryCandidateState.CORRUPT: "Corrupt",
    RecoveryCandidateState.UNREADABLE: "Unreadable",
    RecoveryCandidateState.EXPIRED: "Expired",
    RecoveryCandidateState.SOURCE_MISSING: "Source missing",
    RecoveryCandidateState.SUPERSEDED: "Saved safe copy",
    RecoveryCandidateState.ABANDONED: "Discarded edits",
}

_ISSUE_TEXT: dict[RecoveryIssueCode, str] = {
    RecoveryIssueCode.WRITE_IN_PROGRESS: "Snapshot is still being written",
    RecoveryIssueCode.VERIFY_IN_PROGRESS: "Snapshot is still being verified",
    RecoveryIssueCode.MANIFEST_INVALID: "Candidate index is invalid",
    RecoveryIssueCode.PAYLOAD_MISSING: "Candidate content is missing",
    RecoveryIssueCode.PAYLOAD_UNREADABLE: "Candidate content is unreadable",
    RecoveryIssueCode.PAYLOAD_SIZE_MISMATCH: "Candidate content size mismatch",
    RecoveryIssueCode.PAYLOAD_DIGEST_MISMATCH: "Candidate content checksum failed",
    RecoveryIssueCode.PAYLOAD_UNDECODABLE: "Candidate content cannot be decoded",
    RecoveryIssueCode.ACCESS_DENIED: "Access is denied",
    RecoveryIssueCode.STORAGE_UNAVAILABLE: "The recovery folder is unavailable",
    RecoveryIssueCode.SOURCE_MISSING: "The source project file is missing",
    RecoveryIssueCode.CANDIDATE_EXPIRED: "Past the retention window",
    RecoveryIssueCode.SUPERSEDED_BY_SAVE: "Covered by a successful save",
    RecoveryIssueCode.ABANDONED_RETAINED: "Edits you explicitly discarded",
    RecoveryIssueCode.DISK_FULL: "Not enough disk space",
    RecoveryIssueCode.SAFE_FREE_SPACE_LOW: "Not enough safe free space",
    RecoveryIssueCode.BUDGET_EXHAUSTED: "The recovery budget is full",
    RecoveryIssueCode.ALL_CANDIDATES_PROTECTED: "Only protected candidates remain",
    RecoveryIssueCode.WRITE_FAILED: "The recovery copy could not be written",
    RecoveryIssueCode.PUBLICATION_UNKNOWN: "The recovery copy write is unconfirmed",
    RecoveryIssueCode.PROTECTION_STALE: "Recovery protection is not updated",
}


def _translate(source: str) -> str:
    """Translate one recovery surface string through the one translator."""
    from PySide6.QtCore import QCoreApplication

    return QCoreApplication.translate("RecoveryDialog", source)


def _state_text(state: RecoveryCandidateState) -> str:
    return _translate(_STATE_TEXT.get(state, state.value))


def _issue_text(issue: RecoveryIssueCode | None, fallback: str = "") -> str:
    if issue is None:
        return fallback
    return _translate(_ISSUE_TEXT.get(issue, issue.value))

def _format_time(value: datetime | None) -> str:
    if value is None:
        return "unknown"
    local = value.astimezone()
    return local.strftime("%Y-%m-%d %H:%M:%S %Z")


def _format_size(byte_count: int) -> str:
    size = float(byte_count)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if size < 1024.0 or unit == "GiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{byte_count} B"


def _recovery_group_labels(
    groups: tuple[RecoveryCandidateGroup, ...],
    translate: Callable[[str], str],
) -> list[str]:
    """Return one disambiguated label per recovery source chain.

    Two sources can carry the same Project name (a file copy, or the original
    Project next to a recovered branch), so a duplicated name gains the
    necessary source-path tail instead of silently merging them into one row.
    Two branches of one document share both, so a still duplicated label gains
    the stable lineage discriminator of that branch.
    """
    counts: dict[str, int] = {}
    for group in groups:
        key = group.display_name.casefold()
        counts[key] = counts.get(key, 0) + 1
    labels: list[str] = []
    for group in groups:
        name = group.display_name or translate("Unnamed project")
        source = group.source
        if source is not None and counts[group.display_name.casefold()] > 1:
            name = (
                f"{name} — {source.origin_path.parent.name}/"
                f"{source.origin_path.name}"
            )
            if source.lineage is not None:
                name = f"{name} · #{source.lineage[:6]}"
        labels.append(name)
    return labels


class _RecoveryDialog(QDialog):
    """Read-only review surface with explicit, confirmed destructive actions."""

    def __init__(
        self,
        owner: ProjectRecoveryOwner,
        parent: QWidget,
        *,
        recover_callback: Callable[[str], None],
    ) -> None:
        super().__init__(parent)
        self._owner = owner
        self._recover_callback = recover_callback
        self._candidates: dict[str, RecoveryCandidate] = {}
        self.setObjectName("movix-recovery-dialog")
        self.setWindowTitle(self.tr("Recover unsaved work"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(760, 560)
        self._build_ui()
        self.refresh()

    # -- construction ---------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)

        heading = QLabel(self.tr("Recover unsaved work"), self)
        heading.setObjectName("movix-recovery-heading")
        heading.setStyleSheet("font-size: 20px; font-weight: 600;")
        root.addWidget(heading)

        explanation = QLabel(
            self.tr(
                "These copies hold changes that were not saved before Movix exited unexpectedly. Recovering opens a new unsaved tab, never overwrites "
                "the original project, and the first save asks for Save As."
            ),
            self,
        )
        explanation.setObjectName("movix-recovery-explanation")
        explanation.setWordWrap(True)
        root.addWidget(explanation)

        self._tree = QTreeWidget(self)
        self._tree.setObjectName("movix-recovery-candidates")
        self._tree.setAccessibleName(self.tr("Recovery candidates"))
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels(
            (
                self.tr("Project"),
                self.tr("Snapshot"),
                self.tr("State"),
                self.tr("Size"),
            )
        )
        self._tree.setRootIsDecorated(True)
        self._tree.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self._tree.setUniformRowHeights(True)
        self._tree.itemSelectionChanged.connect(self._refresh_details)
        root.addWidget(self._tree, 1)

        self._details = QLabel("", self)
        self._details.setObjectName("movix-recovery-details")
        self._details.setWordWrap(True)
        self._details.setTextFormat(Qt.TextFormat.PlainText)
        self._details.setMinimumHeight(96)
        self._details.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        root.addWidget(self._details)

        self._status = QLabel("", self)
        self._status.setObjectName("movix-recovery-status")
        self._status.setWordWrap(True)
        root.addWidget(self._status)

        buttons = QHBoxLayout()
        self._recover_button = QPushButton(self.tr("Recover Selected"), self)
        self._recover_button.setObjectName("movix-recovery-recover")
        self._recover_button.clicked.connect(self._recover_selected)
        self._discard_button = QPushButton(self.tr("Discard Selected…"), self)
        self._discard_button.setObjectName("movix-recovery-discard")
        self._discard_button.clicked.connect(self._discard_selected)
        self._cleanup_button = QPushButton(self.tr("Delete All Candidates…"), self)
        self._cleanup_button.setObjectName("movix-recovery-cleanup")
        self._cleanup_button.clicked.connect(self._cleanup_all)
        self._refresh_button = QPushButton(self.tr("Refresh"), self)
        self._refresh_button.setObjectName("movix-recovery-refresh")
        self._refresh_button.clicked.connect(self.refresh)
        self._close_button = QPushButton(self.tr("Close"), self)
        self._close_button.setObjectName("movix-recovery-close")
        self._close_button.clicked.connect(self.reject)
        for button in (
            self._recover_button,
            self._discard_button,
            self._cleanup_button,
            self._refresh_button,
        ):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self._close_button.setAutoDefault(False)
        self._close_button.setDefault(True)
        buttons.addWidget(self._close_button)
        root.addLayout(buttons)
        self.setTabOrder(self._tree, self._recover_button)
        self.setTabOrder(self._recover_button, self._discard_button)
        self.setTabOrder(self._discard_button, self._cleanup_button)
        self.setTabOrder(self._cleanup_button, self._refresh_button)
        self.setTabOrder(self._refresh_button, self._close_button)

    # -- projection -----------------------------------------------------

    def refresh(self) -> None:
        owner = self._owner
        owner.refresh()
        state = owner.observe()
        self._project(state)
        self._refresh_details()

    def _project(self, state: ProjectRecoveryState) -> None:
        selected = set(self.selected_candidate_ids())
        self._tree.clear()
        self._candidates = {
            candidate.candidate_id: candidate for candidate in state.candidates
        }
        protection_note = self._protection_summary(state)
        labels = self._group_labels(state)
        for group, label in zip(state.groups, labels):
            parent = QTreeWidgetItem(
                [
                    label,
                    self.tr("Latest snapshot"),
                    self._group_state_text(group.candidates),
                    _format_size(
                        sum(
                            candidate.byte_count
                            for candidate in group.candidates
                        )
                    ),
                ]
            )
            parent.setFirstColumnSpanned(False)
            parent.setExpanded(True)
            parent.setFlags(Qt.ItemFlag.ItemIsEnabled)
            parent.setToolTip(
                0,
                f"{group.source_path}",
            )
            self._tree.addTopLevelItem(parent)
            for candidate in group.candidates:
                item = QTreeWidgetItem(
                    [
                        candidate.source_path.name,
                        _format_time(candidate.snapshot_time),
                        self._candidate_state_text(candidate),
                        _format_size(candidate.byte_count),
                    ]
                )
                item.setData(0, Qt.ItemDataRole.UserRole, candidate.candidate_id)
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                )
                item.setToolTip(0, str(candidate.source_path))
                parent.addChild(item)
                if candidate.candidate_id in selected:
                    item.setSelected(True)
        usage = state.usage
        summary = self.tr(
            "{count} candidates in {projects} projects, {size} used; limits {max_count} candidates and {max_size}."
        ).format(
            count=usage.candidate_count,
            projects=usage.project_count,
            size=_format_size(usage.byte_count),
            max_count=usage.max_candidates_total,
            max_size=_format_size(usage.budget_bytes),
        )
        if usage.free_bytes is not None:
            summary += " " + self.tr("Free space {free}, safety margin {safe}.").format(
                free=_format_size(usage.free_bytes),
                safe=_format_size(usage.safe_free_bytes),
            )
        if state.blocked_issue is not None:
            summary += " " + self.tr("Recovery protection degraded: {reason}.").format(
                reason=_issue_text(state.blocked_issue)
            )
        if protection_note:
            summary += " " + protection_note
        if not state.candidates:
            summary = self.tr("There are no recovery candidates.")
        self._status.setText(summary)

    def _group_labels(self, state: ProjectRecoveryState) -> list[str]:
        return _recovery_group_labels(state.groups, self.tr)

    def _protection_summary(self, state: ProjectRecoveryState) -> str:
        stale = [
            protection
            for protection in state.protections
            if protection.state
            in (
                RecoveryProtectionState.NOT_UPDATED,
                RecoveryProtectionState.BLOCKED,
            )
        ]
        if not stale:
            return ""
        names = ", ".join(
            protection.display_name or protection.tab_id
            for protection in stale
        )
        return self.tr(
            "Recovery protection is not updated for: {names}."
        ).format(names=names)

    def _group_state_text(
        self, candidates: tuple[RecoveryCandidate, ...]
    ) -> str:
        usable = sum(1 for candidate in candidates if candidate.is_usable)
        return self.tr("{usable} recoverable").format(usable=usable)

    def _candidate_state_text(self, candidate: RecoveryCandidate) -> str:
        text = _state_text(candidate.state)
        if candidate.issue is not None and candidate.state is not (
            RecoveryCandidateState.USABLE
        ):
            text = f"{text} ({_issue_text(candidate.issue)})"
        elif candidate.recovered_at is not None:
            text = f"{text} (recovered before)"
        return text

    # -- actions --------------------------------------------------------

    def selected_candidate_ids(self) -> tuple[str, ...]:
        identifiers: list[str] = []
        for index in range(self._tree.topLevelItemCount()):
            parent = self._tree.topLevelItem(index)
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                if child.isSelected():
                    value = child.data(0, Qt.ItemDataRole.UserRole)
                    if isinstance(value, str):
                        identifiers.append(value)
        return tuple(identifiers)

    def _recover_selected(self) -> None:
        identifiers = self.selected_candidate_ids()
        if len(identifiers) != 1:
            self._status.setText(
                self.tr("Select exactly one candidate to recover.")
            )
            return
        candidate = self._candidates.get(identifiers[0])
        if candidate is None or not candidate.recoverable:
            self._status.setText(
                self.tr("The selected candidate cannot be recovered.")
            )
            return
        self._recover_callback(identifiers[0])

    def _discard_selected(self) -> None:
        identifiers = self.selected_candidate_ids()
        if not identifiers:
            self._status.setText(self.tr("Select the candidates to discard first."))
            return
        size = sum(
            self._candidates[identifier].byte_count
            for identifier in identifiers
            if identifier in self._candidates
        )
        choice = _MessageDialog.choose(
            self,
            title=self.tr("Discard recovery candidates"),
            message=self.tr(
                "Permanently delete the selected {count} recovery candidates (about {size}). "
                "The original project, media and saved files are not affected; deleted candidates cannot be restored."
            ).format(count=len(identifiers), size=_format_size(size)),
            actions=(
                _DialogAction("cancel", self.tr("Cancel")),
                _DialogAction(
                    "discard", self.tr("Delete Permanently"), primary=False
                ),
            ),
            default="cancel",
        )
        if choice != "discard":
            return
        report = self._owner.discard_candidates(identifiers)
        self._report_cleanup(report)
        self.refresh()

    def _cleanup_all(self) -> None:
        state = self._owner.observe()
        if not state.candidates:
            self._status.setText(self.tr("There are no recovery candidates."))
            return
        choice = _MessageDialog.choose(
            self,
            title=self.tr("Delete all recovery candidates"),
            message=self.tr(
                "Permanently delete all {count} recovery candidates (about {size}), "
                "including copies that are still recoverable. The original project, media, logs "
                "and saved files are not affected."
            ).format(
                count=state.usage.candidate_count,
                size=_format_size(state.usage.byte_count),
            ),
            actions=(
                _DialogAction("cancel", self.tr("Cancel")),
                _DialogAction("cleanup", self.tr("Delete Permanently"), primary=False),
            ),
            default="cancel",
        )
        if choice != "cleanup":
            return
        report = self._owner.cleanup_all()
        self._report_cleanup(report)
        self.refresh()

    def _report_cleanup(self, report: object) -> None:
        deleted = getattr(report, "deleted_count", 0)
        failed = getattr(report, "failed_count", 0)
        missing = getattr(report, "missing_count", 0)
        released = getattr(report, "released_bytes", 0)
        message = self.tr(
            "Deleted {deleted} candidates and released {size}."
        ).format(
            deleted=deleted,
            size=_format_size(int(released)),
        )
        if missing:
            message += " " + self.tr(
                "{missing} candidates were already gone."
            ).format(
                missing=missing
            )
        if failed:
            message += " " + self.tr(
                "{failed} candidates could not be deleted; retry later."
            ).format(
                failed=failed
            )
        self._status.setText(message)

    # -- details --------------------------------------------------------

    def _refresh_details(self) -> None:
        identifiers = self.selected_candidate_ids()
        if not identifiers:
            self._details.setText(self.tr(
                "Select a candidate to review its source, save relation and actions."
            ))
            self._recover_button.setEnabled(False)
            self._discard_button.setEnabled(False)
            return
        self._discard_button.setEnabled(True)
        if len(identifiers) > 1:
            self._details.setText(
                self.tr(
                "{count} candidates selected; Discard applies to the selection."
            ).format(
                    count=len(identifiers)
                )
            )
            self._recover_button.setEnabled(False)
            return
        candidate = self._candidates.get(identifiers[0])
        if candidate is None:
            self._details.setText("")
            self._recover_button.setEnabled(False)
            return
        self._recover_button.setEnabled(candidate.recoverable)
        self._details.setText(self._candidate_details(candidate))

    def _candidate_details(self, candidate: RecoveryCandidate) -> str:
        saved_at = candidate.saved_at or candidate.source_modified_time
        relation = (
            self.tr(
                "This snapshot is newer than the last successful save ({time})."
            ).format(
                time=_format_time(saved_at)
            )
            if saved_at is not None
            else self.tr("The last successful save time is unknown.")
        )
        if candidate.saved_baseline_sha256 == candidate.content_sha256:
            relation = self.tr(
                "This candidate is already contained in the last successful save."
            )
        source_path = candidate.source_path
        if source_path is None:
            available = self.tr("The source project is unknown")
            source_line = available
            name = self.tr("Unnamed project")
        else:
            name = candidate.display_name or "—"
            source_line = self.tr("Source: {path}").format(path=source_path)
            available = (
                self.tr("The source project file still exists")
                if source_path.is_file()
                else self.tr("The source project file is missing")
            )
        lines = [
            self.tr("Project: {name}").format(name=name),
            source_line,
            self.tr("Snapshot time: {time}").format(
                time=_format_time(candidate.snapshot_time)
            ),
            relation,
            self.tr("State: {state}").format(
                state=self._candidate_state_text(candidate)
            ),
            self.tr("Size: {size}").format(size=_format_size(candidate.byte_count)),
            available,
        ]
        if candidate.recovered_at is not None:
            lines.append(
                self.tr("Recovered at: {time}").format(
                    time=_format_time(candidate.recovered_at)
                )
            )
        return "\n".join(lines)


__all__: list[str] = []
