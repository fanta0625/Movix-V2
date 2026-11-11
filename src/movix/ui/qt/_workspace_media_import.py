from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from stat import S_ISREG
from threading import Event
from typing import Sequence
from uuid import uuid4

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from movix.app import MediaImportConfirmation
from movix.core import (
    Asset,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    Project,
)
from movix.core._project import Project
from movix.media import (
    CadenceProbeMode,
    IgnoredStream,
    MediaError,
    MediaProbe,
    ProbedAudioStream,
    ProbedVideoStream,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    local_media_target,
    probe_local_media,
    quick_evidence_is_consistent,
)


class _ReviewStatus(str, Enum):
    CHECKING = "checking"
    SUCCESS = "success"
    WARNING = "warning"
    CHANGED = "changed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class _ReviewError:
    code: str
    container_stream_index: int | None = None
    details: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class _ProbeOutcome:
    status: _ReviewStatus
    probe: MediaProbe | None = None
    baseline: ExpectedMediaBaseline | None = None
    error: _ReviewError | None = None
    exception: BaseException | None = None


@dataclass(slots=True)
class _ReviewItem:
    path: Path
    asset_id: str
    cancel_event: Event
    status: _ReviewStatus = _ReviewStatus.CHECKING
    probe: MediaProbe | None = None
    baseline: ExpectedMediaBaseline | None = None
    error: _ReviewError | None = None
    selected_stream_ids: set[str] | None = None
    future: Future[_ProbeOutcome] | None = None
    existing_asset_id: str | None = None
    explicit_new_asset: bool = False
    retired: bool = False


@dataclass(frozen=True, slots=True)
class _CommitSummaryEntry:
    file_name: str
    action: str
    streams: str
    skipped: bool = False


class _MediaImportCommitSummaryDialog(QDialog):
    """Require an explicit confirmation after the review is complete."""

    def __init__(
        self,
        entries: Sequence[_CommitSummaryEntry],
        *,
        new_asset_count: int,
        reused_asset_count: int,
        excluded_count: int,
        confirmed_only: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-media-import-commit-summary")
        self.setModal(True)
        self.setWindowTitle(self.tr("Confirm Media Import"))
        self.setMinimumSize(720, 420)
        self.resize(920, 560)

        layout = QVBoxLayout(self)
        heading = QLabel(
            self.tr(
                "{new} new Asset(s); {reused} existing Asset(s) reused; "
                "{excluded} excluded/failed file(s)."
            ).format(
                new=new_asset_count,
                reused=reused_asset_count,
                excluded=excluded_count,
            ),
            self,
        )
        heading.setWordWrap(True)
        layout.addWidget(heading)

        table = QTreeWidget(self)
        table.setObjectName("movix-media-import-commit-summary-table")
        table.setColumnCount(3)
        table.setHeaderLabels(
            [
                self.tr("File"),
                self.tr("Commit result"),
                self.tr("Confirmed streams"),
            ]
        )
        table.setRootIsDecorated(False)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for entry in entries:
            row = QTreeWidgetItem(table)
            row.setText(0, entry.file_name)
            row.setText(1, entry.action)
            row.setText(2, entry.streams)
            row.setToolTip(0, entry.file_name)
        table.resizeColumnToContents(0)
        layout.addWidget(table, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        back = QPushButton(self.tr("Back to Review"), self)
        back.setObjectName("movix-media-import-summary-back")
        back.clicked.connect(self.reject)
        self._back_button = back
        buttons.addWidget(back)
        confirm = QPushButton(
            self.tr("Import Confirmed Only")
            if confirmed_only
            else self.tr("Confirm Import"),
            self,
        )
        confirm.setObjectName("movix-media-import-summary-confirm")
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        self._confirm_button = confirm
        buttons.addWidget(confirm)
        layout.addLayout(buttons)


class MediaImportReviewDialog(QDialog):
    """Review physical media observations before one Project mutation."""

    def __init__(
        self,
        paths: Sequence[Path],
        project: Project,
        parent=None,
        *,
        diagnostics_observer: object | None = None,
        media_bin_id: str | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if media_bin_id is not None and not isinstance(media_bin_id, str):
            raise TypeError("media_bin_id must be a string or None")
        normalized_paths = tuple(Path(path).resolve() for path in paths)
        if not normalized_paths:
            raise ValueError("paths must be non-empty")
        if len(normalized_paths) != len(set(normalized_paths)):
            raise ValueError("paths must not contain duplicates")
        self._diagnostics_observer = diagnostics_observer
        # The browse-scope default captured when the review started. Core
        # rejects an unknown bin, so a bin deleted during the review rejects the
        # whole import instead of filing the Asset somewhere else.
        self._media_bin_id = media_bin_id
        self._review_id = f"media-import-review-{uuid4().hex}"
        self._source_project = deepcopy(project)
        self._items = [
            _ReviewItem(path, f"asset-{uuid4().hex}", Event())
            for path in normalized_paths
        ]
        self._executor = ThreadPoolExecutor(
            max_workers=min(4, len(self._items)),
            thread_name_prefix="movix-media-probe",
        )
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(50)
        self._poll_timer.timeout.connect(self._poll_probe_results)
        self._cancel_requested = False
        self._closed_after_cancel = False
        self._finished_cleanup = False
        self._confirmation: MediaImportConfirmation | None = None
        self._reused_asset_ids: tuple[str, ...] = ()
        self._excluded_count = 0
        self.result_summary = ""
        self.result_details = ""
        self._summary_dialog: _MediaImportCommitSummaryDialog | None = None

        self.setModal(True)
        self.setWindowTitle(self.tr("Import Media"))
        self.setMinimumSize(900, 560)
        self.resize(1_120, 680)
        self._build_ui()
        QTimer.singleShot(0, self._start_all_probes)

    @property
    def confirmation(self) -> MediaImportConfirmation | None:
        return self._confirmation

    @property
    def reused_asset_ids(self) -> tuple[str, ...]:
        return self._reused_asset_ids

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        self._summary = QLabel(self.tr("Checking selected media…"), self)
        self._summary.setWordWrap(True)
        layout.addWidget(self._summary)

        self._tree = QTreeWidget(self)
        self._tree.setObjectName("movix-media-import-review")
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels(
            [
                self.tr("File / Stream"),
                self.tr("Status"),
                self.tr("Details"),
                self.tr("Use"),
            ]
        )
        self._tree.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        self._tree.setRootIsDecorated(True)
        self._tree.setAlternatingRowColors(True)
        self._tree.itemChanged.connect(self._stream_check_changed)
        self._tree.itemSelectionChanged.connect(self._update_controls)
        layout.addWidget(self._tree, 1)

        buttons = QHBoxLayout()
        self._retry = QPushButton(self.tr("Retry / Recheck"), self)
        self._retry.clicked.connect(self._retry_failed)
        buttons.addWidget(self._retry)
        self._import_as_new = QPushButton(
            self.tr("Import as New Asset"),
            self,
        )
        self._import_as_new.clicked.connect(self._import_changed_as_new)
        buttons.addWidget(self._import_as_new)
        self._remove = QPushButton(self.tr("Remove"), self)
        self._remove.clicked.connect(self._remove_selected)
        buttons.addWidget(self._remove)
        self._commit_confirmed = QPushButton(
            self.tr("Import Confirmed Only…"),
            self,
        )
        self._commit_confirmed.setObjectName(
            "movix-media-import-confirmed-only"
        )
        self._commit_confirmed.clicked.connect(self._commit_confirmed_only)
        buttons.addWidget(self._commit_confirmed)
        buttons.addStretch(1)
        self._cancel = QPushButton(self.tr("Cancel"), self)
        self._cancel.clicked.connect(self.reject)
        buttons.addWidget(self._cancel)
        self._commit = QPushButton(self.tr("Import"), self)
        self._commit.setDefault(True)
        self._commit.clicked.connect(self._commit_full)
        buttons.addWidget(self._commit)
        layout.addLayout(buttons)
        self._rebuild_tree()

    def _start_all_probes(self) -> None:
        for item in self._items:
            self._start_probe(item)
        self._poll_timer.start()

    def _start_probe(self, item: _ReviewItem) -> None:
        item.cancel_event = Event()
        item.status = _ReviewStatus.CHECKING
        item.probe = None
        item.baseline = None
        item.error = None
        item.selected_stream_ids = None
        item.existing_asset_id = None
        item.explicit_new_asset = False
        item.retired = False
        item.future = self._executor.submit(
            _probe_path,
            item.path,
            item.cancel_event,
        )

    def _poll_probe_results(self) -> None:
        pending = False
        for item in self._items:
            future = item.future
            if future is None:
                continue
            if not future.done():
                pending = True
                continue
            if item.retired:
                self._observe_retired_probe(item, future)
                item.future = None
                continue
            if item.status is not _ReviewStatus.CHECKING:
                continue
            try:
                outcome = future.result()
            except MediaError as error:
                outcome = _ProbeOutcome(
                    _ReviewStatus.FAILED,
                    error=_review_error(error),
                    exception=error,
                )
            except Exception as error:  # pragma: no cover - executor boundary
                outcome = _ProbeOutcome(
                    _ReviewStatus.FAILED,
                    error=_ReviewError("media_probe_failed"),
                    exception=error,
                )
            try:
                item.status = outcome.status
                item.probe = outcome.probe
                item.baseline = outcome.baseline
                item.error = outcome.error
                if outcome.status is _ReviewStatus.SUCCESS:
                    item.selected_stream_ids = self._recommended_stream_ids(
                        outcome.probe
                    )
                    self._classify_existing_asset(item)
                self._observe_probe_outcome(item, outcome)
            except Exception as error:  # pragma: no cover - UI boundary
                # A completed probe must always leave CHECKING.  Classification
                # and diagnostics are consumers of the probe, so an unexpected
                # failure there is reported as a retryable review failure
                # instead of leaving the row in its initial pending state.
                item.status = _ReviewStatus.FAILED
                item.error = _ReviewError("media_probe_failed")
                try:
                    self._observe_probe_outcome(
                        item,
                        _ProbeOutcome(
                            _ReviewStatus.FAILED,
                            error=item.error,
                            exception=error,
                        ),
                    )
                except Exception:  # pragma: no cover - observer boundary
                    pass
            finally:
                item.future = None
                self._rebuild_tree()

        if self._probes_pending():
            pending = True
        if not pending:
            self._poll_timer.stop()
            if self._cancel_requested and self._closed_after_cancel:
                self._finish_executor()
                self._cancel_requested = False
                super().reject()
                return
            self._rebuild_tree()

    def _observe_probe_outcome(
        self,
        item: _ReviewItem,
        outcome: _ProbeOutcome,
        *,
        late_discarded: bool = False,
    ) -> None:
        """Forward one outcome to the existing Diagnostics observer only."""

        observe = getattr(
            self._diagnostics_observer,
            "_observe_media_import_review",
            None,
        )
        if not callable(observe):
            return
        code = _diagnostic_code(item, outcome)
        if code is None:
            return
        observe(
            source="media_import",
            category="media_import_review",
            origin="media_import_review_dialog",
            review_id=self._review_id,
            item_id=item.asset_id,
            asset_id=item.existing_asset_id,
            code=code,
            late_discarded=late_discarded,
            media_path=str(item.path),
            container_stream_index=_stream_index(item, outcome),
            exception=outcome.exception,
        )

    def _observe_retired_probe(
        self,
        item: _ReviewItem,
        future: Future[_ProbeOutcome],
    ) -> None:
        """Record one late result without reviving the retired review item."""

        try:
            outcome = future.result()
        except MediaError as error:
            outcome = _ProbeOutcome(
                _ReviewStatus.FAILED,
                error=_review_error(error),
                exception=error,
            )
        except Exception as error:
            outcome = _ProbeOutcome(
                _ReviewStatus.FAILED,
                error=_ReviewError("media_probe_failed"),
                exception=error,
            )
        self._observe_probe_outcome(item, outcome, late_discarded=True)

    def _observe_confirmed_review(self, items: Sequence[_ReviewItem]) -> None:
        """Record one completion event per confirmed review item."""

        observe = getattr(
            self._diagnostics_observer,
            "_observe_media_import_review",
            None,
        )
        if not callable(observe):
            return
        for item in items:
            observe(
                source="media_import",
                category="media_import_review",
                origin="media_import_review_dialog",
                review_id=self._review_id,
                item_id=item.asset_id,
                asset_id=(
                    item.existing_asset_id
                    if item.existing_asset_id is not None
                    and not item.explicit_new_asset
                    else item.asset_id
                ),
                code="media_import_review_confirmed",
                late_discarded=False,
            )

    def _finish_executor(self) -> None:
        if self._finished_cleanup:
            return
        self._finished_cleanup = True
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _request_cancel(self) -> None:
        if self._cancel_requested:
            return
        self._cancel_requested = True
        self._closed_after_cancel = True
        for item in self._items:
            if item.status is _ReviewStatus.CHECKING:
                item.cancel_event.set()
        self._summary.setText(
            self.tr("Cancellation requested; waiting for media checks to stop…")
        )
        self._cancel.setEnabled(False)
        self._commit.setEnabled(False)

    def reject(self) -> None:
        if self._probes_pending():
            self._request_cancel()
            return
        self._cancel_requested = True
        self._finish_executor()
        super().reject()

    def closeEvent(self, event) -> None:
        if self._probes_pending():
            self._request_cancel()
            event.ignore()
            return
        self._finish_executor()
        super().closeEvent(event)

    def _retry_failed(self) -> None:
        if self._probes_pending():
            return
        retry = {
            _ReviewStatus.FAILED,
            _ReviewStatus.STALE,
            _ReviewStatus.CANCELLED,
            _ReviewStatus.CHANGED,
        }
        targets = [
            item
            for item in self._items
            if item.status in retry
            or (
                item.status is _ReviewStatus.WARNING
                and item.error is not None
                and item.error.code == "media_duplicate_unverified"
            )
        ]
        for item in targets:
            self._start_probe(item)
        if targets:
            self._poll_timer.start()
            self._rebuild_tree()

    def _remove_selected(self) -> None:
        if self._probes_pending():
            return
        selected = set(self._tree.selectedItems())
        indexes: set[int] = set()
        for tree_item in selected:
            root = tree_item if tree_item.parent() is None else tree_item.parent()
            value = root.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(value, int):
                indexes.add(value)
        if not indexes:
            return
        for index in sorted(indexes, reverse=True):
            item = self._items.pop(index)
            item.retired = True
            item.cancel_event.set()
            self._excluded_count += 1
        if not self._items:
            self.reject()
            return
        self._rebuild_tree()

    def _stream_check_changed(
        self,
        tree_item: QTreeWidgetItem,
        column: int,
    ) -> None:
        if column != 3 or tree_item.parent() is None:
            return
        root = tree_item.parent()
        index = root.data(0, Qt.ItemDataRole.UserRole)
        stream_id = tree_item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(index, int) or not isinstance(stream_id, str):
            return
        if index >= len(self._items):
            return
        item = self._items[index]
        if item.existing_asset_id is not None and not item.explicit_new_asset:
            return
        if item.selected_stream_ids is None:
            item.selected_stream_ids = set()
        if tree_item.checkState(3) == Qt.CheckState.Checked:
            item.selected_stream_ids.add(stream_id)
        else:
            item.selected_stream_ids.discard(stream_id)
        self._update_controls()

    def _import_changed_as_new(self) -> None:
        if self._probes_pending():
            return
        for index in self._selected_root_indexes():
            item = self._items[index]
            if not self._can_import_as_new(item):
                continue
            item.explicit_new_asset = True
            item.status = _ReviewStatus.WARNING
        self._rebuild_tree()

    def _selected_root_indexes(self) -> set[int]:
        indexes: set[int] = set()
        for tree_item in self._tree.selectedItems():
            root = tree_item if tree_item.parent() is None else tree_item.parent()
            value = root.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(value, int) and value < len(self._items):
                indexes.add(value)
        return indexes

    def _commit_full(self) -> None:
        self._commit_review(confirmed_only=False)

    def _commit_confirmed_only(self) -> None:
        self._commit_review(confirmed_only=True)

    def _commit_review(self, *, confirmed_only: bool) -> None:
        """Commit the effective set as one Project transaction.

        The effective set is always exactly the currently ready items; every
        other reviewed file is reported as skipped with its reason and never
        enters the Project. ``confirmed_only`` is the explicit user choice to
        exclude all not-ready items instead of forcing a per-item removal.
        """

        if self._probes_pending():
            return
        if confirmed_only:
            targets = tuple(
                item for item in self._items if self._item_is_ready(item)
            )
            if not targets or len(targets) == len(self._items):
                return
        else:
            if not self._can_commit():
                return
            targets = tuple(self._items)
        target_ids = {id(item) for item in targets}
        assets: list[Asset] = []
        reused_asset_ids: list[str] = []
        entries: list[_CommitSummaryEntry] = []
        for item in self._items:
            if id(item) not in target_ids:
                entries.append(
                    _CommitSummaryEntry(
                        item.path.name,
                        self.tr("Skipped: {reason}").format(
                            reason=self._skip_reason(item),
                        ),
                        "",
                        skipped=True,
                    )
                )
                continue
            if item.probe is None or item.baseline is None:
                return
            if item.existing_asset_id is not None and not item.explicit_new_asset:
                existing = self._source_asset(item.existing_asset_id)
                if existing is None:
                    item.status = _ReviewStatus.CHANGED
                    item.error = _ReviewError("media_duplicate_ambiguous")
                    self._rebuild_tree()
                    return
                reused_asset_ids.append(existing.id)
                entries.append(
                    _CommitSummaryEntry(
                        item.path.name,
                        self.tr("Reuse existing Asset {asset_id}").format(
                            asset_id=existing.id,
                        ),
                        ", ".join(existing.confirmed_stream_ids),
                    )
                )
                continue
            selected = item.selected_stream_ids or set()
            try:
                asset = self._build_asset(item, selected)
            except Exception:
                item.status = _ReviewStatus.FAILED
                item.error = _ReviewError("media_import_candidate_failed")
                self._rebuild_tree()
                return
            assets.append(asset)
            action = self.tr("Add new Asset")
            if item.explicit_new_asset:
                action = self.tr("Add new Asset (explicitly accepted change)")
            entries.append(
                _CommitSummaryEntry(
                    item.path.name,
                    action,
                    ", ".join(
                        stream_id
                        for stream in item.probe.streams
                        for stream_id in (_stream_id(stream),)
                        if stream_id in selected
                    ),
                )
            )
        if not self._review_paths_are_fresh(targets):
            return

        skipped_count = len(self._items) - len(targets)
        summary = _MediaImportCommitSummaryDialog(
            entries,
            new_asset_count=len(assets),
            reused_asset_count=len(reused_asset_ids),
            excluded_count=self._excluded_count + skipped_count,
            confirmed_only=bool(
                confirmed_only or skipped_count or self._excluded_count
            ),
            parent=self,
        )
        self._summary_dialog = summary
        try:
            confirmed = summary.exec() == QDialog.DialogCode.Accepted
        finally:
            self._summary_dialog = None
            summary.deleteLater()
        if not confirmed:
            return
        if not self._review_paths_are_fresh(targets):
            return

        self.result_summary = self.tr(
            "Imported {added}; reused {reused}; excluded {excluded}."
        ).format(added=len(assets), reused=len(reused_asset_ids),
                 excluded=self._excluded_count + skipped_count)
        self.result_details = "\n".join(
            f"{entry.file_name}: {entry.action}" for entry in entries
        )
        self._reused_asset_ids = tuple(reused_asset_ids)
        self._confirmation = (
            MediaImportConfirmation(
                assets=tuple(assets),
                transaction_id=f"media-import-{uuid4().hex}",
            )
            if assets
            else None
        )
        self._finish_executor()
        self._observe_confirmed_review(targets)
        super().accept()

    def _skip_reason(self, item: _ReviewItem) -> str:
        """Return the user-facing reason for excluding one reviewed file."""

        if item.status is _ReviewStatus.CHECKING:
            return self.tr("Still checking")
        if item.status is _ReviewStatus.CANCELLED:
            return self.tr("Cancelled")
        if item.status is _ReviewStatus.STALE:
            return (
                self._error_text(item.error)
                if item.error is not None
                else self.tr("The file changed after review")
            )
        if item.error is not None:
            return self._error_text(item.error)
        if not item.selected_stream_ids:
            return self.tr("No Stream confirmed")
        return self.tr("Not confirmed")

    def _review_paths_are_fresh(
        self,
        items: Sequence[_ReviewItem] | None = None,
    ) -> bool:
        stale = False
        for item in self._items if items is None else items:
            if item.baseline is None or _baseline_matches_path(
                item.baseline,
                item.path,
            ):
                continue
            item.status = _ReviewStatus.STALE
            item.error = _ReviewError("file_changed_since_review")
            stale = True
        if stale:
            self._rebuild_tree()
            return False
        return True

    def _probes_pending(self) -> bool:
        return any(
            item.status is _ReviewStatus.CHECKING
            or (item.future is not None and not item.future.done())
            for item in self._items
        )

    def _can_commit(self) -> bool:
        return bool(self._items) and all(self._item_is_ready(item) for item in self._items)

    def _item_is_ready(self, item: _ReviewItem) -> bool:
        if item.probe is None or item.baseline is None:
            return False
        if item.existing_asset_id is not None and not item.explicit_new_asset:
            return item.status is _ReviewStatus.WARNING
        return (
            item.status in {_ReviewStatus.SUCCESS, _ReviewStatus.WARNING}
            and bool(item.selected_stream_ids)
        )

    def _can_import_as_new(self, item: _ReviewItem) -> bool:
        return (
            item.existing_asset_id is not None
            and not item.explicit_new_asset
            and item.probe is not None
            and item.baseline is not None
            and item.error is not None
            and item.error.code
            in {
                "media_duplicate_changed",
                "media_duplicate_unverified",
            }
        )

    def _build_asset(
        self,
        item: _ReviewItem,
        selected_stream_ids: set[str],
    ) -> Asset:
        if item.probe is None or item.baseline is None:
            raise ValueError("media review is incomplete")
        project = deepcopy(self._source_project)
        stream_ids = {
            stream.container_stream_index: _stream_id(stream)
            for stream in item.probe.streams
        }
        return import_probed_asset(
            project,
            item.probe,
            asset_id=item.asset_id,
            name=item.path.stem,
            semantic_media_target=_local_target(item.path),
            stream_ids=stream_ids,
            expected_media_baseline=item.baseline,
            confirmed_stream_ids=tuple(selected_stream_ids),
            media_bin_id=self._media_bin_id,
        )

    def _existing_assets_for_path(self, path: Path) -> tuple[Asset, ...]:
        matches: list[Asset] = []
        for asset in self._source_project.assets:
            target = asset.semantic_media_target
            if isinstance(target, LocalSemanticMediaTarget):
                if Path(target.normalized_absolute_path).resolve() == path:
                    matches.append(asset)
        return tuple(matches)

    def _source_asset(self, asset_id: str) -> Asset | None:
        return next(
            (asset for asset in self._source_project.assets if asset.id == asset_id),
            None,
        )

    def _classify_existing_asset(self, item: _ReviewItem) -> None:
        matches = self._existing_assets_for_path(item.path)
        if not matches:
            item.status = _ReviewStatus.SUCCESS
            return
        if len(matches) != 1:
            item.status = _ReviewStatus.CHANGED
            item.error = _ReviewError("media_duplicate_ambiguous")
            return

        existing = matches[0]
        item.existing_asset_id = existing.id
        if existing.expected_media_baseline is not None and (
            existing.expected_media_baseline == item.baseline
            or _quick_evidence_matches(
                item.baseline,
                existing.expected_media_baseline,
            )
        ):
            item.status = _ReviewStatus.WARNING
            item.error = _ReviewError("media_duplicate_match")
            item.selected_stream_ids = set(existing.confirmed_stream_ids)
        elif existing.expected_media_baseline is None:
            item.status = _ReviewStatus.WARNING
            item.error = _ReviewError("media_duplicate_unverified")
        else:
            item.status = _ReviewStatus.CHANGED
            item.error = _ReviewError("media_duplicate_changed")

    def _recommended_stream_ids(
        self,
        probe: MediaProbe | None,
    ) -> set[str]:
        if probe is None:
            return set()
        video = [stream for stream in probe.streams if isinstance(stream, ProbedVideoStream)]
        audio = [stream for stream in probe.streams if isinstance(stream, ProbedAudioStream)]
        selected: set[str] = set()
        if len(video) == 1:
            selected.add(_stream_id(video[0]))
        if len(audio) == 1:
            selected.add(_stream_id(audio[0]))
        return selected

    def _rebuild_tree(self) -> None:
        self._tree.blockSignals(True)
        try:
            self._tree.clear()
            for index, item in enumerate(self._items):
                root = QTreeWidgetItem(self._tree)
                root.setData(0, Qt.ItemDataRole.UserRole, index)
                root.setText(0, item.path.name)
                root.setToolTip(0, str(item.path))
                root.setText(1, self._status_text(item.status))
                root.setText(2, self._item_summary(item))
                if item.error:
                    root.setToolTip(2, self._error_text(item.error))
                if item.probe is not None:
                    for stream in item.probe.streams:
                        child = QTreeWidgetItem(root)
                        stream_id = _stream_id(stream)
                        child.setData(0, Qt.ItemDataRole.UserRole, stream_id)
                        child.setText(0, self._stream_label(stream, stream_id))
                        child.setText(1, self._status_text(item.status))
                        child.setText(2, self._stream_details(stream))
                        child.setCheckState(
                            3,
                            (
                                Qt.CheckState.Checked
                                if stream_id in (item.selected_stream_ids or set())
                                else Qt.CheckState.Unchecked
                            ),
                        )
                        if not (
                            item.existing_asset_id is not None
                            and not item.explicit_new_asset
                        ):
                            child.setFlags(
                                child.flags() | Qt.ItemFlag.ItemIsUserCheckable
                            )
                    for ignored in item.probe.ignored_streams:
                        child = QTreeWidgetItem(root)
                        child.setText(0, self.tr("Ignored stream"))
                        child.setText(1, self.tr("ignored"))
                        child.setText(2, self._ignored_details(ignored))
                        child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                root.setExpanded(True)
        finally:
            self._tree.blockSignals(False)
        self._update_controls()

    def _update_controls(self) -> None:
        pending = any(item.status is _ReviewStatus.CHECKING for item in self._items)
        self._retry.setEnabled(
            not pending
            and any(
                item.status in {
                    _ReviewStatus.FAILED,
                    _ReviewStatus.STALE,
                    _ReviewStatus.CHANGED,
                    _ReviewStatus.CANCELLED,
                }
                or (
                    item.status is _ReviewStatus.WARNING
                    and item.error is not None
                    and item.error.code == "media_duplicate_unverified"
                )
                for item in self._items
            )
        )
        self._import_as_new.setEnabled(
            not pending
            and any(
                self._can_import_as_new(self._items[index])
                for index in self._selected_root_indexes()
            )
        )
        self._remove.setEnabled(not pending and bool(self._tree.selectedItems()))
        self._commit.setEnabled(not pending and self._can_commit())
        ready_count = sum(
            1 for item in self._items if self._item_is_ready(item)
        )
        self._commit_confirmed.setEnabled(
            not pending and 0 < ready_count < len(self._items)
        )
        if pending:
            checking = sum(item.status is _ReviewStatus.CHECKING
                           for item in self._items)
            self._summary.setText(self.tr(
                "Checking selected media… {done}/{total} file(s) checked; "
                "{ready} ready."
            ).format(done=len(self._items) - checking,
                     total=len(self._items), ready=ready_count))
        else:
            success = sum(self._item_is_ready(item) for item in self._items)
            failed = len(self._items) - success
            self._summary.setText(
                self.tr("{success} file(s) ready; {failed} file(s) need review.").format(
                    success=success,
                    failed=failed,
                )
            )

    def _status_text(self, status: _ReviewStatus) -> str:
        return self.tr(status.value)

    def _item_summary(self, item: _ReviewItem) -> str:
        if item.probe is None:
            return (
                self._error_text(item.error)
                if item.error
                else self.tr("No observation yet")
            )
        durations = [
            stream.duration.to_fraction()
            for stream in item.probe.streams
            if stream.duration is not None
        ]
        duration = "n/a" if not durations else str(max(durations))
        error_code = item.error.code if item.error is not None else None
        if item.explicit_new_asset:
            return self.tr(
                "Duration {duration}; change explicitly accepted; a new Asset "
                "will be added"
            ).format(duration=duration)
        if error_code == "media_duplicate_match" and item.existing_asset_id:
            return self.tr(
                "Duration {duration}; matches existing Asset {asset_id} "
                "and will be reused"
            ).format(duration=duration, asset_id=item.existing_asset_id)
        if error_code == "media_duplicate_changed" and item.existing_asset_id:
            return self.tr(
                "Duration {duration}; existing Asset {asset_id} changed; "
                "restore, import as new, or remove"
            ).format(duration=duration, asset_id=item.existing_asset_id)
        if error_code == "media_duplicate_unverified" and item.existing_asset_id:
            return self.tr(
                "Duration {duration}; existing Asset {asset_id} cannot be "
                "verified; import as new or remove"
            ).format(duration=duration, asset_id=item.existing_asset_id)
        if item.error is not None:
            return self.tr("Duration {duration}; {error}").format(
                duration=duration,
                error=self._error_text(item.error),
            )
        if (
            item.status is _ReviewStatus.SUCCESS
            and not (item.selected_stream_ids or set())
        ):
            return self.tr(
                "Duration {duration}; no Stream confirmed yet"
            ).format(duration=duration)
        return self.tr("Duration {duration}").format(duration=duration)

    def _error_text(self, error: _ReviewError) -> str:
        text = {
            "selected_path_is_not_file": self.tr(
                "Selected path is not a file"
            ),
            "file_changed_while_checking": self.tr(
                "The file changed while it was being checked"
            ),
            "file_changed_since_review": self.tr(
                "The file changed after review; recheck it before importing"
            ),
            "media_file_unavailable": self.tr(
                "The selected media file is unavailable"
            ),
            "media_file_missing": self.tr(
                "The media file was not found; choose another file"
            ),
            "media_not_file": self.tr(
                "The selected path is not a regular file"
            ),
            "media_access_denied": self.tr(
                "The media file cannot be read; check permissions or choose another file"
            ),
            "media_dependency_missing": self.tr(
                "Media support is unavailable; install the media support and retry"
            ),
            "media_open_failed": self.tr(
                "The media container could not be opened; verify the file and retry"
            ),
            "media_has_no_supported_streams": self.tr(
                "No supported audio or video streams were found; choose another file"
            ),
            "media_timing_unavailable": self.tr(
                "Stream timing is unavailable; choose another media file"
            ),
            "unsupported_display_transform": self.tr(
                "The video display transform is unsupported; choose another file"
            ),
            "media_decode_failed": self.tr(
                "Media decoding failed; retry or choose another file"
            ),
            "media_probe_failed": self.tr(
                "Media checking failed; retry the file"
            ),
            "media_baseline_failed": self.tr(
                "The media baseline could not be established"
            ),
            "media_import_candidate_failed": self.tr(
                "The media import candidate is invalid"
            ),
            "media_duplicate_match": self.tr(
                "This file matches an existing Asset and can be reused"
            ),
            "media_duplicate_changed": self.tr(
                "This file differs from the existing Asset; restore it, "
                "import as new, or remove it"
            ),
            "media_duplicate_unverified": self.tr(
                "The existing Asset cannot be verified; import as new or remove it"
            ),
            "media_duplicate_ambiguous": self.tr(
                "More than one existing Asset matches this path; remove it and review safely"
            ),
        }.get(error.code, self.tr("Media checking failed; retry or choose another file"))
        if error.container_stream_index is not None:
            return self.tr("Stream #{index}: {reason}").format(
                index=error.container_stream_index,
                reason=text,
            )
        return text

    def _stream_label(self, stream: object, stream_id: str) -> str:
        kind = self.tr("Video") if isinstance(stream, ProbedVideoStream) else self.tr("Audio")
        return self.tr("{kind} | Core ID {stream_id}").format(
            kind=kind,
            stream_id=stream_id,
        )

    def _stream_details(self, stream: object) -> str:
        if isinstance(stream, ProbedVideoStream):
            dimensions = (
                self.tr("{width}x{height}").format(
                    width=stream.coded_width_pixels or "?",
                    height=stream.coded_height_pixels or "?",
                )
            )
            cadence = (
                "n/a"
                if stream.frame_rate is None
                else f"{stream.frame_rate.numerator}/{stream.frame_rate.denominator}"
            )
            transform = self.tr("rotate {rotation}°, mirror {mirror}").format(
                rotation=stream.display_transform.rotation_degrees_cw,
                mirror=str(stream.display_transform.mirrored_horizontally).lower(),
            )
            return self.tr(
                "global #{index} | format ID {format_id} | {dimensions} | "
                "duration {duration} | cadence {cadence} | {transform}"
            ).format(
                index=stream.container_stream_index,
                format_id=stream.format_stream_id
                if stream.format_stream_id is not None
                else "n/a",
                dimensions=dimensions,
                duration=("n/a" if stream.duration is None else str(stream.duration)),
                cadence=cadence,
                transform=transform,
            )
        if isinstance(stream, ProbedAudioStream):
            return self.tr(
                "global #{index} | format ID {format_id} | language {language} | "
                "channels {channels} / {layout} | sample rate {sample_rate} | "
                "duration {duration}"
            ).format(
                index=stream.container_stream_index,
                format_id=stream.format_stream_id
                if stream.format_stream_id is not None
                else "n/a",
                language=stream.language or "n/a",
                channels=stream.channel_count or "n/a",
                layout=stream.channel_layout or "n/a",
                sample_rate=stream.sample_rate or "n/a",
                duration=("n/a" if stream.duration is None else str(stream.duration)),
            )
        return self.tr("Unsupported stream")

    def _ignored_details(self, stream: IgnoredStream) -> str:
        return self.tr(
            "global #{index} | {stream_type} | format ID {format_id} | reason {reason}"
        ).format(
            index=stream.container_stream_index,
            stream_type=stream.stream_type,
            format_id=(
                stream.format_stream_id
                if stream.format_stream_id is not None
                else "n/a"
            ),
            reason=stream.reason,
        )


def _quick_evidence_matches(
    quick: ExpectedMediaBaseline | None,
    stored: ExpectedMediaBaseline,
) -> bool:
    """Whether a quick index still describes the stored Asset baseline.

    The review only reads the container index, so a stored baseline that a
    previous full scan produced differs in cadence alone. Identity, size,
    modification time and every other Stream fact must still match exactly.
    """

    if quick is None:
        return False
    try:
        return quick_evidence_is_consistent(quick, stored)
    except (TypeError, ValueError):
        return False


def _probe_path(path: Path, cancel_event: Event) -> _ProbeOutcome:
    try:
        before = path.stat()
    except FileNotFoundError as error:
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_ReviewError("media_file_missing"),
            exception=error,
        )
    except PermissionError as error:
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_ReviewError("media_access_denied"),
            exception=error,
        )
    except OSError as error:
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_ReviewError("media_file_unavailable"),
            exception=error,
        )
    if not S_ISREG(before.st_mode):
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_ReviewError("media_not_file"),
        )
    try:
        probe = probe_local_media(
            path,
            cadence_probe_mode=CadenceProbeMode.NONE,
            cancel_event=cancel_event,
        )
        if cancel_event.is_set():
            return _ProbeOutcome(_ReviewStatus.CANCELLED)
        after = path.stat()
    except MediaError as error:
        if cancel_event.is_set():
            return _ProbeOutcome(_ReviewStatus.CANCELLED)
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_review_error(error),
            exception=error,
        )
    except Exception as error:
        if cancel_event.is_set():
            return _ProbeOutcome(_ReviewStatus.CANCELLED)
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_ReviewError("media_probe_failed"),
            exception=error,
        )
    if _stat_changed(before, after):
        return _ProbeOutcome(
            _ReviewStatus.STALE,
            probe=probe,
            error=_ReviewError("file_changed_while_checking"),
        )
    try:
        baseline = adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=_file_identity(after),
            size_bytes=after.st_size,
            modified_time_ns=after.st_mtime_ns,
        )
    except MediaError as error:
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_review_error(error),
            exception=error,
        )
    except Exception as error:
        return _ProbeOutcome(
            _ReviewStatus.FAILED,
            error=_ReviewError("media_baseline_failed"),
            exception=error,
        )
    return _ProbeOutcome(
        _ReviewStatus.SUCCESS,
        probe=probe,
        baseline=baseline,
    )


def _review_error(error: MediaError) -> _ReviewError:
    return _ReviewError(
        code=error.code,
        container_stream_index=error.container_stream_index,
        details=error.details,
    )


# The one closed set admitted by the Media Import Review Diagnostics family.
_MEDIA_IMPORT_DIAGNOSTIC_CODES = frozenset(
    {
        "selected_path_is_not_file",
        "media_file_missing",
        "media_not_file",
        "media_access_denied",
        "media_file_unavailable",
        "media_dependency_missing",
        "media_open_failed",
        "media_has_no_supported_streams",
        "media_timing_unavailable",
        "unsupported_display_transform",
        "media_decode_failed",
        "media_probe_failed",
        "media_probe_succeeded",
        "media_probe_cancelled",
        "media_baseline_failed",
        "file_changed_while_checking",
        "file_changed_since_review",
        "media_duplicate_match",
        "media_duplicate_unverified",
        "media_duplicate_changed",
        "media_duplicate_ambiguous",
        "media_import_candidate_failed",
        "media_import_review_confirmed",
        "media_import_committed",
        "media_import_discarded",
    }
)


def _diagnostic_code(
    item: _ReviewItem,
    outcome: _ProbeOutcome,
) -> str | None:
    """Map one reviewed item to the closed Diagnostics code set."""

    if (
        outcome.error is not None
        and outcome.error.code in _MEDIA_IMPORT_DIAGNOSTIC_CODES
    ):
        return outcome.error.code
    if outcome.status is _ReviewStatus.CANCELLED:
        return "media_probe_cancelled"
    if outcome.status is _ReviewStatus.SUCCESS:
        if (
            item.error is not None
            and item.error.code in _MEDIA_IMPORT_DIAGNOSTIC_CODES
        ):
            return item.error.code
        return "media_probe_succeeded"
    if (
        item.error is not None
        and item.error.code in _MEDIA_IMPORT_DIAGNOSTIC_CODES
    ):
        return item.error.code
    if outcome.status is _ReviewStatus.FAILED:
        return "media_probe_failed"
    if outcome.status is _ReviewStatus.STALE:
        return "file_changed_while_checking"
    if outcome.status is _ReviewStatus.WARNING:
        return "media_duplicate_unverified"
    return None


def _stream_index(
    item: _ReviewItem,
    outcome: _ProbeOutcome,
) -> int | None:
    """Resolve the reviewed container stream index without inventing one."""

    if item.error is not None and item.error.container_stream_index is not None:
        return item.error.container_stream_index
    index = getattr(outcome.exception, "container_stream_index", None)
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        return None
    return index


def _stream_id(stream: object) -> str:
    if isinstance(stream, ProbedVideoStream):
        return f"video-stream-{stream.container_stream_index}"
    if isinstance(stream, ProbedAudioStream):
        return f"audio-stream-{stream.container_stream_index}"
    raise TypeError("unsupported probed stream")


def _local_target(path: Path) -> LocalSemanticMediaTarget:
    # The media layer owns "local path -> Core target"; this dialog only holds
    # the already resolved path it probed.
    return local_media_target(path)


def _file_identity(stat_result) -> str | None:
    device = getattr(stat_result, "st_dev", None)
    inode = getattr(stat_result, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"


def _stat_changed(before, after) -> bool:
    return (
        not S_ISREG(after.st_mode)
        or before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or _file_identity(before) != _file_identity(after)
    )


def _baseline_matches_path(
    baseline: ExpectedMediaBaseline,
    path: Path,
) -> bool:
    try:
        current = path.stat()
    except OSError:
        return False
    return (
        S_ISREG(current.st_mode)
        and current.st_size == baseline.size_bytes
        and current.st_mtime_ns == baseline.modified_time_ns
        and _file_identity(current) == baseline.file_identity
    )


__all__ = ["MediaImportReviewDialog"]
