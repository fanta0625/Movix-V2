from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import time
from threading import Event

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QTreeWidget

from movix.app import (
    CommandResultStatus,
    MediaImportConfirmation,
    NewWorkspaceProjectRequest,
)
from movix.core import (
    Asset,
    ContainerStreamBinding,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.media import (
    CadenceProbeMode,
    MediaError,
    adapt_probe_to_expected_media_baseline,
    media_file_identity,
)
from movix.ui.qt._workspace_media_import import MediaImportReviewDialog
import movix.ui.qt._workspace_media_import as review_module
import movix.ui.qt.product_shell as product_shell

from tests.core.support import local_media_target, make_empty_project
from tests.media.support import make_probe


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _app() -> QApplication:
    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _wait_until(predicate) -> None:
    deadline = time.monotonic() + 3
    application = _app()
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Media Import Review")
        application.processEvents()
        QTest.qWait(5)
    application.processEvents()


def _project():
    return make_empty_project(name="Review Project", project_id="review-project")


def _show_dialog(path: Path) -> MediaImportReviewDialog:
    dialog = MediaImportReviewDialog((path,), _project())
    dialog.show()
    return dialog


def _dispose_window(window) -> None:
    application = _app()
    if window._exit_driver.active:
        raise AssertionError("test window must not leave Exit active")
    if window._lifecycle_driver.active:
        raise AssertionError("test window must not leave lifecycle active")
    application.removeEventFilter(window._interaction_observer)
    window._interaction_observer._delivery_pending = False
    window._interaction_observer._successor_requested = False
    window.hide()
    application.processEvents()
    window.deleteLater()
    application.processEvents()


def _review_asset(
    path: Path,
    *,
    baseline=None,
    asset_id: str = "entry-asset",
) -> Asset:
    return Asset(
        id=asset_id,
        name="entry-asset",
        semantic_media_target=local_media_target(path),
        streams=(
            VideoStream(
                id="entry-video",
                duration=Time.seconds(1),
                frame_rate=FrameRate(30, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        expected_media_baseline=baseline,
        confirmed_stream_ids=("entry-video",),
    )


def _baseline(path: Path, probe) -> object:
    stat_result = path.stat()
    return adapt_probe_to_expected_media_baseline(
        probe,
        file_identity=media_file_identity(stat_result),
        size_bytes=stat_result.st_size,
        modified_time_ns=stat_result.st_mtime_ns,
    )


def _project_with_asset(asset: Asset):
    project = _project()
    project.add_asset(
        asset_id=asset.id,
        name=asset.name,
        semantic_media_target=asset.semantic_media_target,
        streams=asset.streams,
        expected_media_baseline=asset.expected_media_baseline,
        confirmed_stream_ids=asset.confirmed_stream_ids,
    )
    return project


def _confirm_review(dialog: MediaImportReviewDialog) -> None:
    def confirm_summary() -> None:
        assert dialog._summary_dialog is not None
        dialog._summary_dialog._confirm_button.click()

    QTimer.singleShot(0, confirm_summary)
    dialog._commit.click()


def test_formal_workspace_import_action_submits_review_confirmation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    media_path = tmp_path / "entry.mp4"
    media_path.write_bytes(b"media")
    window = WorkspaceWindow()
    window.workspace.new_project(
        NewWorkspaceProjectRequest(
            "Import Entry Project",
            "Program",
            "Timeline",
            (tmp_path / "entry.movix").resolve(),
            False,
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            window.workspace.observe().workspace_revision,
        )
    )
    window._sync_from_workspace()

    confirmation = MediaImportConfirmation(
        (_review_asset(media_path),),
        "entry-transaction",
    )

    class _FakeReviewDialog:
        def __init__(self, paths, project, parent, **kwargs) -> None:
            assert tuple(paths) == (media_path.resolve(),)
            assert project.assets == ()
            self.confirmation = confirmation

        def exec(self):
            return QDialog.DialogCode.Accepted

        def deleteLater(self) -> None:
            return None

    monkeypatch.setattr(
        product_shell.QFileDialog,
        "getOpenFileNames",
        lambda *args, **kwargs: ([str(media_path)], ""),
    )
    monkeypatch.setattr(product_shell, "MediaImportReviewDialog", _FakeReviewDialog)
    try:
        result = window._import_media()

        assert result is not None
        assert result.status is CommandResultStatus.EXECUTED
        target = window.workspace.observe().tabs[0]
        project = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        ).observe().project
        assert project is not None
        assert tuple(asset.id for asset in project.assets) == ("entry-asset",)
        assert "Imported 1 media file" in window.statusBar().currentMessage()
    finally:
        _dispose_window(window)


def _run_auto_confirmed_import(
    window,
    monkeypatch: pytest.MonkeyPatch,
    media_path: Path,
) -> object | None:
    """Run the real Import path, auto-confirming the real review dialog."""

    class _AutoConfirmDialog(MediaImportReviewDialog):
        def exec(self):
            def drive() -> None:
                if any(
                    item.status.value == "checking"
                    for item in self._items
                ):
                    QTimer.singleShot(20, drive)
                    return

                def confirm_summary() -> None:
                    assert self._summary_dialog is not None
                    self._summary_dialog._confirm_button.click()

                QTimer.singleShot(0, confirm_summary)
                self._commit.click()

            QTimer.singleShot(0, drive)
            return super().exec()

    monkeypatch.setattr(
        product_shell,
        "MediaImportReviewDialog",
        _AutoConfirmDialog,
    )
    monkeypatch.setattr(
        product_shell.QFileDialog,
        "getOpenFileNames",
        staticmethod(lambda *args, **kwargs: ([str(media_path)], "")),
    )
    return window._import_media()


def test_consecutive_formal_imports_keep_every_asset_card_visible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Importing A then B from a new project must show both real cards.

    The second Asset is created while the Media Panel already shows the first,
    so a card that is never shown would stay hidden and the Asset would look
    missing even though the Project transaction committed.
    """

    from PySide6.QtWidgets import QWidget

    from tests.media.support import make_probe

    probe = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: probe,
    )
    alpha = tmp_path / "alpha.mp4"
    beta = tmp_path / "beta.mp4"
    alpha.write_bytes(b"alpha-media")
    beta.write_bytes(b"beta-media")
    lock = tmp_path / "consecutive.movix"

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_440, 900)
    window.show()
    window.workspace.new_project(
        NewWorkspaceProjectRequest(
            "Consecutive Import Project",
            "Program",
            "Timeline",
            lock.resolve(),
            False,
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            window.workspace.observe().workspace_revision,
        )
    )
    window._sync_from_workspace()
    _app().processEvents()

    def panel() -> object:
        page = window._tabs.currentWidget()
        widget = page.findChild(QWidget, "movix-media-panel")
        assert widget is not None
        return widget

    def project() -> object:
        target = window.workspace.observe().tabs[0]
        return window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        ).observe().project

    try:
        for index, media_path in ((0, alpha), (1, beta)):
            result = _run_auto_confirmed_import(
                window,
                monkeypatch,
                media_path,
            )
            assert result is not None
            assert result.status is CommandResultStatus.EXECUTED
            _app().processEvents()

            assets = tuple(asset.id for asset in project().assets)
            assert len(assets) == index + 1
            panel_view = panel()
            assert tuple(
                projection.asset_id
                for projection in panel_view.projections
            ) == assets
            for asset_id in assets:
                card = panel_view.asset_view.card(asset_id)
                assert card is not None
                assert card.isVisible()
                assert not card.isHidden()

        panel_view = panel()
        bar = panel_view.asset_view.verticalScrollBar()
        if bar.maximum() > 0:
            bar.setValue(bar.maximum())
            _app().processEvents()
        assert panel_view.asset_view.viewport().rect().intersects(
            panel_view.asset_view.card(assets[-1]).geometry()
        )
        assert not panel_view.asset_view.card(assets[-1]).isHidden()
    finally:
        _dispose_window(window)


def test_workspace_reports_the_real_import_commit_outcome(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The review dialog must not claim a commit it cannot observe.

    The dialog reports that the user confirmed the review; only the Workspace
    reports the committed/discarded outcome after the Router has run.
    """

    from tests.media.support import make_probe

    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: make_probe(
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        ),
    )
    alpha = tmp_path / "alpha.mp4"
    alpha.write_bytes(b"alpha-media")
    beta = tmp_path / "beta.mp4"
    beta.write_bytes(b"beta-media")

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_440, 900)
    window.workspace.new_project(
        NewWorkspaceProjectRequest(
            "Import Outcome Project",
            "Program",
            "Timeline",
            (tmp_path / "outcome.movix").resolve(),
            False,
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            window.workspace.observe().workspace_revision,
        )
    )
    window._sync_from_workspace()
    _app().processEvents()
    recorder = _RecordingDiagnosticsObserver()
    window._diagnostics_observer = recorder
    try:
        result = _run_auto_confirmed_import(window, monkeypatch, alpha)
        assert result is not None
        assert result.status is CommandResultStatus.EXECUTED
        review = [
            call
            for call in recorder.calls
            if call["code"] == "media_import_review_confirmed"
        ]
        assert len(review) == 1
        assert review[0]["origin"] == "media_import_review_dialog"
        committed = [
            call
            for call in recorder.calls
            if call["code"] == "media_import_committed"
        ]
        assert len(committed) == 1
        assert committed[0]["origin"] == "workspace_media_import"
        runtime = window._current_runtime()
        panel_runtime = runtime.media_panel_runtime
        assert panel_runtime is not None
        committed_ids = panel_runtime._last_import_ids
        assert len(committed_ids) == 1
        baseline_summary = panel_runtime.panel._import_result.toolTip()
        assert "alpha.mp4" in baseline_summary

        # A captured review that the Workspace discards never claims a commit.
        recorder.calls.clear()
        monkeypatch.setattr(
            product_shell,
            "_same_import_target_revision",
            lambda first, second: False,
        )
        discarded = _run_auto_confirmed_import(window, monkeypatch, beta)
        assert discarded is None
        assert any(
            call["code"] == "media_import_discarded"
            for call in recorder.calls
        )
        assert not any(
            call["code"] == "media_import_committed"
            for call in recorder.calls
        )
        # The stale batch must not be reported as imported, must not replace
        # the last real result and must not become the locate target.
        assert panel_runtime._last_import_ids == committed_ids
        assert panel_runtime.panel._import_result.toolTip() == baseline_summary
        assert "beta.mp4" not in baseline_summary
    finally:
        _dispose_window(window)


def test_review_probe_is_project_free_and_commits_confirmed_streams(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "camera.mp4"
    path.write_bytes(b"media")
    probe = replace(
        make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN),
        streams=tuple(
            replace(stream, language="en", channel_count=2, channel_layout="stereo")
            if stream.container_stream_index == 2
            else stream
            for stream in make_probe(
                cadence_probe_mode=CadenceProbeMode.FULL_SCAN
            ).streams
        ),
    )
    monkeypatch.setattr(review_module, "probe_local_media", lambda *args, **kwargs: probe)
    project = _project()
    before = create_project_semantic_snapshot(project)
    dialog = MediaImportReviewDialog((path,), project)
    dialog.show()
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        assert dialog._items[0].status.value == "success"
        assert create_project_semantic_snapshot(project) == before
        root = dialog._tree.topLevelItem(0)
        assert root is not None
        assert root.text(0) == path.name
        assert root.childCount() == 3
        assert root.child(0).text(0).startswith("Video | Core ID")
        assert root.child(1).text(0).startswith("Audio | Core ID")
        assert root.child(2).text(0) == "Ignored stream"
        assert root.child(0).checkState(3) == Qt.CheckState.Checked
        assert root.child(1).checkState(3) == Qt.CheckState.Checked
        assert dialog._commit.isEnabled()

        _confirm_review(dialog)

        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.confirmation is not None
        asset = dialog.confirmation.assets[0]
        assert asset.confirmed_stream_ids == (
            "video-stream-0",
            "audio-stream-2",
        )
        assert asset.expected_media_baseline is not None
    finally:
        dialog.close()


def test_review_summary_back_returns_without_closing_or_mutating(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "summary-back.mp4"
    path.write_bytes(b"media")
    probe = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    monkeypatch.setattr(review_module, "probe_local_media", lambda *args, **kwargs: probe)
    project = _project()
    before = create_project_semantic_snapshot(project)
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        _confirm_review_back(dialog)
        assert dialog.isVisible()
        assert dialog.confirmation is None
        assert dialog._commit.isEnabled()
        assert create_project_semantic_snapshot(project) == before
    finally:
        dialog.close()


def _confirm_review_back(dialog: MediaImportReviewDialog) -> None:
    def go_back() -> None:
        assert dialog._summary_dialog is not None
        dialog._summary_dialog._back_button.click()

    QTimer.singleShot(0, go_back)
    dialog._commit.click()


def test_review_matching_duplicate_is_explicitly_reused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "existing.mp4"
    path.write_bytes(b"media")
    probe = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    monkeypatch.setattr(review_module, "probe_local_media", lambda *args, **kwargs: probe)
    existing = _review_asset(path, baseline=_baseline(path, probe))
    project = _project_with_asset(existing)
    dialog = MediaImportReviewDialog((path,), project)
    dialog.show()
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        item = dialog._items[0]
        assert item.status.value == "warning"
        assert item.error is not None
        assert item.error.code == "media_duplicate_match"
        assert item.existing_asset_id == existing.id
        assert dialog._commit.isEnabled()
        _confirm_review(dialog)
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.confirmation is None
        assert dialog.reused_asset_ids == (existing.id,)
        assert tuple(asset.id for asset in project.assets) == (existing.id,)
    finally:
        dialog.close()


def test_review_changed_duplicate_requires_explicit_new_asset_choice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "changed-existing.mp4"
    path.write_bytes(b"original")
    probe = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    existing = _review_asset(path, baseline=_baseline(path, probe))
    path.write_bytes(b"changed")
    monkeypatch.setattr(review_module, "probe_local_media", lambda *args, **kwargs: probe)
    dialog = MediaImportReviewDialog((path,), _project_with_asset(existing))
    dialog.show()
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        item = dialog._items[0]
        assert item.status.value == "changed"
        assert item.error is not None
        assert item.error.code == "media_duplicate_changed"
        assert not dialog._commit.isEnabled()
        dialog._tree.topLevelItem(0).setSelected(True)
        assert dialog._import_as_new.isEnabled()
        dialog._import_as_new.click()
        assert item.explicit_new_asset
        assert dialog._commit.isEnabled()
        _confirm_review(dialog)
        assert dialog.confirmation is not None
        assert dialog.confirmation.assets[0].id != existing.id
    finally:
        dialog.close()


@pytest.mark.parametrize(
    ("code", "expected_text"),
    (
        ("media_file_missing", "not found"),
        ("media_open_failed", "could not be opened"),
        ("media_has_no_supported_streams", "No supported"),
        ("media_timing_unavailable", "timing is unavailable"),
        ("unsupported_display_transform", "display transform is unsupported"),
    ),
)
def test_review_preserves_media_error_code_and_recovery_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    code: str,
    expected_text: str,
) -> None:
    path = tmp_path / f"{code}.mp4"
    path.write_bytes(b"media")

    def failing_probe(*args, **kwargs):
        raise MediaError(
            code,
            "raw backend detail must not become product text",
            container_stream_index=2,
            details=(("reason", "stable"),),
        )

    monkeypatch.setattr(review_module, "probe_local_media", failing_probe)
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        item = dialog._items[0]
        assert item.status.value == "failed"
        assert item.error is not None
        assert item.error.code == code
        assert item.error.container_stream_index == 2
        assert expected_text in dialog._item_summary(item)
        assert "raw backend detail" not in dialog._item_summary(item)
    finally:
        dialog.close()


def test_review_does_not_silently_select_multiple_same_kind_streams(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "multistream.mp4"
    path.write_bytes(b"media")
    base = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    video = base.streams[0]
    audio = base.streams[1]
    probe = replace(
        base,
        streams=(
            video,
            audio,
            replace(video, container_stream_index=3, format_stream_id=13),
            replace(audio, container_stream_index=4, format_stream_id=14),
        ),
    )
    monkeypatch.setattr(review_module, "probe_local_media", lambda *args, **kwargs: probe)
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        root = dialog._tree.topLevelItem(0)
        assert root is not None
        assert root.childCount() == 5
        assert all(
            root.child(index).checkState(3) == Qt.CheckState.Unchecked
            for index in range(4)
        )
        assert not dialog._commit.isEnabled()
        assert dialog._items[0].selected_stream_ids == set()
    finally:
        dialog.close()


def test_review_retry_rechecks_failed_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "retry.mp4"
    path.write_bytes(b"media")
    attempts = 0

    def probe(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("probe failed")
        return make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    monkeypatch.setattr(review_module, "probe_local_media", probe)
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        assert dialog._items[0].status.value == "failed"
        assert dialog._retry.isEnabled()
        dialog._retry.click()
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        assert dialog._items[0].status.value == "success"
        assert attempts == 2
    finally:
        dialog.close()


def test_review_post_probe_failure_reaches_retryable_terminal_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "classification-failure.mp4"
    path.write_bytes(b"media")
    probe = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    def probe_media(*args, **kwargs):
        return probe

    def fail_classification(self, item):
        raise RuntimeError("classification failed")

    monkeypatch.setattr(review_module, "probe_local_media", probe_media)
    monkeypatch.setattr(
        MediaImportReviewDialog,
        "_classify_existing_asset",
        fail_classification,
    )
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        item = dialog._items[0]
        assert item.status.value == "failed"
        assert item.future is None
        assert item.error is not None
        assert item.error.code == "media_probe_failed"
        assert dialog._retry.isEnabled()
        assert "0/1" not in dialog._summary.text()
    finally:
        dialog.close()


def test_review_rechecks_changed_file_and_waits_for_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "changed.mp4"
    path.write_bytes(b"media")
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: make_probe(
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        ),
    )
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        path.write_bytes(b"media changed")
        dialog._commit.click()
        assert dialog._items[0].status.value == "stale"
        assert dialog.confirmation is None
    finally:
        dialog.close()

    started = Event()

    def blocking_probe(*args, **kwargs):
        started.set()
        cancel_event = kwargs["cancel_event"]
        while not cancel_event.is_set():
            cancel_event.wait(0.01)
        return make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    monkeypatch.setattr(review_module, "probe_local_media", blocking_probe)
    cancelled_path = tmp_path / "cancelled.mp4"
    cancelled_path.write_bytes(b"media")
    cancelled = _show_dialog(cancelled_path)
    try:
        _wait_until(started.is_set)
        cancelled.reject()
        _wait_until(lambda: not cancelled.isVisible())
        assert cancelled.confirmation is None
        assert cancelled.result() == QDialog.DialogCode.Rejected
    finally:
        cancelled.close()


class _RecordingDiagnosticsObserver:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def _observe_media_import_review(self, **fields: object) -> bool:
        self.calls.append(fields)
        return True


def _show_observed_dialog(
    path: Path,
    observer: _RecordingDiagnosticsObserver,
) -> MediaImportReviewDialog:
    dialog = MediaImportReviewDialog(
        (path,),
        _project(),
        diagnostics_observer=observer,
    )
    dialog.show()
    return dialog


@pytest.mark.parametrize(
    ("code", "expected_text"),
    (
        ("media_open_failed", "could not be opened"),
        ("media_decode_failed", "decoding failed"),
        ("media_has_no_supported_streams", "No supported"),
        ("unsupported_display_transform", "display transform is unsupported"),
        ("media_dependency_missing", "Media support is unavailable"),
        ("media_file_missing", "not found"),
        ("media_file_unavailable", "unavailable"),
        ("media_access_denied", "cannot be read"),
    ),
)
def test_review_reports_typed_failure_code_consistent_with_ui_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    code: str,
    expected_text: str,
) -> None:
    path = tmp_path / f"{code}.mp4"
    path.write_bytes(b"media")

    def failing_probe(*args, **kwargs):
        raise MediaError(
            code,
            r"raw backend detail at C:\Users\alice\private\secret.mp4",
            container_stream_index=2,
            details=(("reason", "stable"),),
        )

    monkeypatch.setattr(review_module, "probe_local_media", failing_probe)
    observer = _RecordingDiagnosticsObserver()
    dialog = _show_observed_dialog(path, observer)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        item = dialog._items[0]
        assert item.error is not None and item.error.code == code
        calls = [call for call in observer.calls if call["code"] == code]
        assert len(calls) == 1
        call = calls[0]
        assert call["source"] == "media_import"
        assert call["category"] == "media_import_review"
        assert call["origin"] == "media_import_review_dialog"
        assert call["review_id"] == dialog._review_id
        assert call["item_id"] == item.asset_id
        assert call["late_discarded"] is False
        assert expected_text in dialog._item_summary(item)
        assert "raw backend detail" not in dialog._item_summary(item)
    finally:
        dialog.close()


def test_review_reports_success_and_confirmation_completion_events(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "success.mp4"
    path.write_bytes(b"media")
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: make_probe(
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        ),
    )
    observer = _RecordingDiagnosticsObserver()
    dialog = _show_observed_dialog(path, observer)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        assert dialog._items[0].status.value == "success"
        assert any(
            call["code"] == "media_probe_succeeded"
            and call["late_discarded"] is False
            for call in observer.calls
        )
        _confirm_review(dialog)
        _wait_until(lambda: not dialog.isVisible())
        assert dialog.confirmation is not None
        confirmed = [
            call
            for call in observer.calls
            if call["code"] == "media_import_review_confirmed"
        ]
        assert len(confirmed) == 1
        assert confirmed[0]["review_id"] == dialog._review_id
        assert confirmed[0]["item_id"] == dialog._items[0].asset_id
    finally:
        dialog.close()


def test_review_cancel_reports_cancelled_observation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Event()

    def blocking_probe(*args, **kwargs):
        started.set()
        cancel_event = kwargs["cancel_event"]
        while not cancel_event.is_set():
            cancel_event.wait(0.01)
        return make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    monkeypatch.setattr(review_module, "probe_local_media", blocking_probe)
    path = tmp_path / "cancelled.mp4"
    path.write_bytes(b"media")
    observer = _RecordingDiagnosticsObserver()
    dialog = _show_observed_dialog(path, observer)
    try:
        _wait_until(started.is_set)
        dialog.reject()
        _wait_until(lambda: not dialog.isVisible())
        assert dialog.confirmation is None
        assert any(
            call["code"] == "media_probe_cancelled"
            and call["late_discarded"] is False
            for call in observer.calls
        )
    finally:
        dialog.close()


def test_media_import_diagnostic_codes_cover_every_ui_failure_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "ui-text.mp4"
    path.write_bytes(b"media")
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: make_probe(
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        ),
    )
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        fallback = "Media checking failed; retry or choose another file"
        success_only = {
            "media_probe_succeeded",
            "media_probe_cancelled",
            "media_import_review_confirmed",
            "media_import_committed",
            "media_import_discarded",
        }
        checked = review_module._MEDIA_IMPORT_DIAGNOSTIC_CODES - success_only
        assert checked
        for code in sorted(checked):
            text = dialog._error_text(review_module._ReviewError(code))
            assert text and text != fallback, code
    finally:
        dialog.close()


def test_review_reports_baseline_changed_duplicate_with_asset_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "baseline-changed.mp4"
    path.write_bytes(b"original")
    probe = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    existing = _review_asset(path, baseline=_baseline(path, probe))
    path.write_bytes(b"changed")
    monkeypatch.setattr(review_module, "probe_local_media", lambda *args, **kwargs: probe)
    observer = _RecordingDiagnosticsObserver()
    dialog = MediaImportReviewDialog(
        (path,),
        _project_with_asset(existing),
        diagnostics_observer=observer,
    )
    dialog.show()
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        item = dialog._items[0]
        assert item.status.value == "changed"
        assert item.error is not None
        assert item.error.code == "media_duplicate_changed"
        calls = [
            call
            for call in observer.calls
            if call["code"] == "media_duplicate_changed"
        ]
        assert len(calls) == 1
        assert calls[0]["asset_id"] == existing.id
        assert calls[0]["item_id"] == item.asset_id
        assert "differs from the existing Asset" in dialog._error_text(item.error)
    finally:
        dialog.close()


def test_review_forwards_typed_outcome_to_real_diagnostics_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app._local_diagnostics as diagnostics_module

    local_app_data = tmp_path / "local-app-data"
    monkeypatch.setattr(
        diagnostics_module,
        "_resolve_local_app_data_root",
        lambda: local_app_data,
    )

    class _Terminal:
        def __init__(self) -> None:
            self.projections: list[bytes] = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    terminal = _Terminal()
    runtime = diagnostics_module.create_local_diagnostics_runtime(
        _terminal_capability=terminal
    )
    path = tmp_path / "real-failure.mp4"
    path.write_bytes(b"media")

    def failing_probe(*args, **kwargs):
        raise MediaError(
            "media_decode_failed",
            r"raw backend detail at C:\Users\alice\private\secret.mp4",
        )

    monkeypatch.setattr(review_module, "probe_local_media", failing_probe)
    dialog = MediaImportReviewDialog(
        (path,),
        _project(),
        diagnostics_observer=runtime._workspace_observer(),
    )
    dialog.show()
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        debug = terminal.projections[-1].decode("ascii")
        assert "source=media_import" in debug
        assert "category=media_import_review" in debug
        assert "code=media_decode_failed" in debug
        assert "phase=probe" in debug
        assert "reason=decode_failed" in debug
        assert f"media-import-source file={path}" in debug
        assert (
            "media-import-chain index=1 relation=root exception=MediaError"
            in debug
        )
        assert "raw backend detail" in debug
        assert r"C:\Users\alice" in debug
        assert "media-import-frame index=1" in debug
        assert "test_qt_media_import_review.py" in debug
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        assert "media-import-source" not in file_text
        assert "media-import-frame" not in file_text
        assert "raw backend detail" not in file_text
        assert r"C:\Users\alice" not in file_text
    finally:
        dialog.close()
        runtime.close()


def test_review_retired_late_probe_forwards_late_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from concurrent.futures import Future

    path = tmp_path / "late.mp4"
    path.write_bytes(b"media")
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: make_probe(
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        ),
    )
    observer = _RecordingDiagnosticsObserver()
    dialog = _show_observed_dialog(path, observer)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        item = dialog._items[0]
        item.retired = True
        future: Future = Future()
        future.set_result(
            review_module._ProbeOutcome(
                review_module._ReviewStatus.FAILED,
                error=review_module._ReviewError("media_probe_failed"),
            )
        )
        dialog._observe_retired_probe(item, future)
        late = [call for call in observer.calls if call["late_discarded"]]
        assert len(late) == 1
        assert late[0]["code"] == "media_probe_failed"
        assert late[0]["item_id"] == item.asset_id
    finally:
        dialog.close()


def test_media_import_code_sets_match_runtime_and_entry() -> None:
    import movix.app._local_diagnostics as diagnostics_module
    import movix.application_entry as entry_module

    ui_codes = set(review_module._MEDIA_IMPORT_DIAGNOSTIC_CODES)
    runtime_rows = diagnostics_module._MEDIA_IMPORT_ROWS
    entry_rows = entry_module._MEDIA_IMPORT_ROWS
    assert ui_codes == set(runtime_rows)
    assert set(runtime_rows) == {key.decode("ascii") for key in entry_rows}
    for code, row in runtime_rows.items():
        assert entry_rows[code.encode("ascii")] == tuple(
            part.encode("ascii") for part in row
        )


@pytest.mark.parametrize("kind", ("corrupt", "missing"))
def test_real_probe_failure_stack_stays_debug_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    pytest.importorskip("av")
    import movix.app._local_diagnostics as diagnostics_module

    monkeypatch.setattr(
        diagnostics_module,
        "_resolve_local_app_data_root",
        lambda: tmp_path / "local-app-data",
    )

    class _Terminal:
        def __init__(self) -> None:
            self.projections: list[bytes] = []

        def _bind_runtime(self) -> None:
            return None

        def _write_debug_projection(self, projection: bytes) -> None:
            self.projections.append(projection)

    if kind == "corrupt":
        path = tmp_path / "corrupt.mp4"
        path.write_bytes(b"\x00\x01\x02not a real mp4 container" * 16)
    else:
        path = tmp_path / "missing.mp4"

    outcome = review_module._probe_path(path, Event())
    assert outcome.status is review_module._ReviewStatus.FAILED
    assert outcome.error is not None
    assert outcome.exception is not None

    terminal = _Terminal()
    runtime = diagnostics_module.create_local_diagnostics_runtime(
        _terminal_capability=terminal
    )
    observer = runtime._workspace_observer()
    try:
        assert observer._observe_media_import_review(
            source="media_import",
            category="media_import_review",
            origin="media_import_review_dialog",
            review_id="media-import-review-real",
            item_id="asset-real",
            asset_id=None,
            code=outcome.error.code,
            media_path=str(path),
            container_stream_index=outcome.error.container_stream_index,
            exception=outcome.exception,
        )
        debug = terminal.projections[-1].decode("ascii")
        assert f"media-import-source file={path}" in debug
        assert "media-import-chain index=1 relation=root exception=" in debug
        assert "media-import-frame index=1" in debug
        assert "media-import-frame index=2" in debug
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        assert str(path) not in file_text
        assert "media-import-frame" not in file_text
        assert "media-import-chain" not in file_text
    finally:
        runtime.close()


def test_real_probe_accepts_missing_sample_aspect_ratio() -> None:
    pytest.importorskip("av")
    path = MEDIA_ROOT / "video_missing_sar.mp4"

    outcome = review_module._probe_path(path, Event())

    assert outcome.status is review_module._ReviewStatus.SUCCESS
    assert outcome.error is None
    assert outcome.exception is None
    assert outcome.baseline is not None
    video = next(
        stream
        for stream in outcome.baseline.physical_streams
        if stream.kind is StreamKind.VIDEO
    )
    assert video.pixel_aspect_ratio == Fraction(1, 1)


def _show_dialog_paths(
    paths: tuple[Path, ...],
    project=None,
) -> MediaImportReviewDialog:
    dialog = MediaImportReviewDialog(
        paths,
        project if project is not None else _project(),
    )
    dialog.show()
    return dialog


def _confirm_confirmed_only(dialog: MediaImportReviewDialog) -> None:
    def confirm_summary() -> None:
        assert dialog._summary_dialog is not None
        dialog._summary_dialog._confirm_button.click()

    QTimer.singleShot(0, confirm_summary)
    dialog._commit_confirmed.click()


def test_review_commits_multiple_files_as_one_asset_batch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = tmp_path / "first.mp4"
    second = tmp_path / "second.mp4"
    first.write_bytes(b"first")
    second.write_bytes(b"second")
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: make_probe(
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        ),
    )
    project = _project()
    before = create_project_semantic_snapshot(project)
    dialog = _show_dialog_paths((first, second), project)
    try:
        _wait_until(
            lambda: all(
                item.status.value != "checking" for item in dialog._items
            )
        )
        assert [item.status.value for item in dialog._items] == [
            "success",
            "success",
        ]
        # Every item is ready: the full-batch commit is the only enabled path.
        assert dialog._commit.isEnabled()
        assert not dialog._commit_confirmed.isEnabled()
        assert create_project_semantic_snapshot(project) == before

        _confirm_review(dialog)

        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.confirmation is not None
        assets = dialog.confirmation.assets
        assert len(assets) == 2
        assert len({asset.id for asset in assets}) == 2
        for asset, path in zip(assets, (first, second)):
            assert asset.name == path.stem
            assert asset.confirmed_stream_ids == (
                "video-stream-0",
                "audio-stream-2",
            )
            assert asset.expected_media_baseline is not None
        # The review never mutates the live Project; it only returns the batch.
        assert create_project_semantic_snapshot(project) == before
    finally:
        dialog.close()


def test_review_partial_failure_requires_explicit_confirmed_only_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = tmp_path / "good.mp4"
    bad = tmp_path / "bad.mp4"
    good.write_bytes(b"good")
    bad.write_bytes(b"bad")

    def probe(path, **kwargs):
        if Path(path).name == "bad.mp4":
            raise MediaError("media_open_failed", "raw backend detail")
        return make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    monkeypatch.setattr(review_module, "probe_local_media", probe)
    project = _project()
    before = create_project_semantic_snapshot(project)
    dialog = _show_dialog_paths((good, bad), project)
    try:
        _wait_until(
            lambda: all(
                item.status.value != "checking" for item in dialog._items
            )
        )
        statuses = {
            item.path.name: item.status.value for item in dialog._items
        }
        assert statuses == {"good.mp4": "success", "bad.mp4": "failed"}
        # A mixed batch never partial-commits without an explicit choice.
        assert not dialog._commit.isEnabled()
        assert dialog._commit_confirmed.isEnabled()

        captured: dict[str, object] = {}

        def confirm_summary() -> None:
            assert dialog._summary_dialog is not None
            captured["label"] = dialog._summary_dialog._confirm_button.text()
            table = dialog._summary_dialog.findChild(
                QTreeWidget,
                "movix-media-import-commit-summary-table",
            )
            assert table is not None
            captured["rows"] = [
                (
                    table.topLevelItem(index).text(0),
                    table.topLevelItem(index).text(1),
                )
                for index in range(table.topLevelItemCount())
            ]
            dialog._summary_dialog._confirm_button.click()

        QTimer.singleShot(0, confirm_summary)
        dialog._commit_confirmed.click()

        assert dialog.result() == QDialog.DialogCode.Accepted
        assert captured["label"] == "Import Confirmed Only"
        assert captured["rows"] == [
            ("good.mp4", "Add new Asset"),
            (
                "bad.mp4",
                "Skipped: The media container could not be opened; "
                "verify the file and retry",
            ),
        ]
        assert dialog.confirmation is not None
        assert [asset.name for asset in dialog.confirmation.assets] == [
            "good"
        ]
        # The failed file leaves no Asset, no half batch; the source is intact.
        assert create_project_semantic_snapshot(project) == before
    finally:
        dialog.close()


def test_review_confirmed_only_back_leaves_zero_side_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = tmp_path / "good.mp4"
    bad = tmp_path / "bad.mp4"
    good.write_bytes(b"good")
    bad.write_bytes(b"bad")

    def probe(path, **kwargs):
        if Path(path).name == "bad.mp4":
            raise MediaError("media_open_failed", "boom")
        return make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    monkeypatch.setattr(review_module, "probe_local_media", probe)
    project = _project()
    before = create_project_semantic_snapshot(project)
    dialog = _show_dialog_paths((good, bad), project)
    try:
        _wait_until(
            lambda: all(
                item.status.value != "checking" for item in dialog._items
            )
        )

        def go_back() -> None:
            assert dialog._summary_dialog is not None
            dialog._summary_dialog._back_button.click()

        QTimer.singleShot(0, go_back)
        dialog._commit_confirmed.click()

        assert dialog.isVisible()
        assert dialog.confirmation is None
        assert dialog.reused_asset_ids == ()
        assert dialog._commit_confirmed.isEnabled()
        assert create_project_semantic_snapshot(project) == before
    finally:
        dialog.close()


def test_review_unconfirmed_item_is_reported_as_skipped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = tmp_path / "good.mp4"
    unconfirmed = tmp_path / "unconfirmed.mp4"
    good.write_bytes(b"good")
    unconfirmed.write_bytes(b"unconfirmed")

    base = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    multistream = replace(
        base,
        streams=(
            base.streams[0],
            base.streams[1],
            replace(
                base.streams[0], container_stream_index=3, format_stream_id=13
            ),
            replace(
                base.streams[1], container_stream_index=4, format_stream_id=14
            ),
        ),
        ignored_streams=(),
    )

    def probe(path, **kwargs):
        if Path(path).name == "unconfirmed.mp4":
            return multistream
        return base

    monkeypatch.setattr(review_module, "probe_local_media", probe)
    dialog = _show_dialog_paths((good, unconfirmed))
    try:
        _wait_until(
            lambda: all(
                item.status.value != "checking" for item in dialog._items
            )
        )
        assert dialog._items[1].status.value == "success"
        assert dialog._items[1].selected_stream_ids == set()
        assert not dialog._commit.isEnabled()
        assert dialog._commit_confirmed.isEnabled()

        captured: dict[str, object] = {}

        def confirm_summary() -> None:
            assert dialog._summary_dialog is not None
            table = dialog._summary_dialog.findChild(
                QTreeWidget,
                "movix-media-import-commit-summary-table",
            )
            assert table is not None
            captured["rows"] = [
                (
                    table.topLevelItem(index).text(0),
                    table.topLevelItem(index).text(1),
                )
                for index in range(table.topLevelItemCount())
            ]
            dialog._summary_dialog._confirm_button.click()

        QTimer.singleShot(0, confirm_summary)
        dialog._commit_confirmed.click()

        assert captured["rows"] == [
            ("good.mp4", "Add new Asset"),
            ("unconfirmed.mp4", "Skipped: No Stream confirmed"),
        ]
        assert dialog.confirmation is not None
        assert [asset.name for asset in dialog.confirmation.assets] == [
            "good"
        ]
    finally:
        dialog.close()


def test_review_explicit_no_audio_persists_only_confirmed_streams(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "av.mp4"
    path.write_bytes(b"av")
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: make_probe(
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        ),
    )
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        assert dialog._items[0].selected_stream_ids == {
            "video-stream-0",
            "audio-stream-2",
        }
        root = dialog._tree.topLevelItem(0)
        assert root is not None
        root.child(1).setCheckState(3, Qt.CheckState.Unchecked)
        _app().processEvents()
        assert dialog._items[0].selected_stream_ids == {"video-stream-0"}

        _confirm_review(dialog)

        assert dialog.confirmation is not None
        assert dialog.confirmation.assets[0].confirmed_stream_ids == (
            "video-stream-0",
        )
    finally:
        dialog.close()


@pytest.mark.parametrize(
    ("kind", "expected"),
    (("video-only", "video-stream-0"), ("audio-only", "audio-stream-2")),
)
def test_review_recommends_only_the_present_stream_kind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    expected: str,
) -> None:
    path = tmp_path / f"{kind}.mp4"
    path.write_bytes(b"single")
    base = make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    if kind == "video-only":
        probe = replace(base, streams=(base.streams[0],), ignored_streams=())
    else:
        audio = replace(base.streams[1], presentation_offset=Time.zero())
        probe = replace(base, streams=(audio,), ignored_streams=())
    monkeypatch.setattr(
        review_module,
        "probe_local_media",
        lambda *args, **kwargs: probe,
    )
    dialog = _show_dialog(path)
    try:
        _wait_until(lambda: dialog._items[0].status.value != "checking")
        assert dialog._items[0].selected_stream_ids == {expected}
        assert dialog._commit.isEnabled()

        _confirm_review(dialog)

        assert dialog.confirmation is not None
        assert dialog.confirmation.assets[0].confirmed_stream_ids == (
            expected,
        )
    finally:
        dialog.close()


def test_partial_import_keeps_skipped_files_out_of_project_and_panel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QWidget

    from movix.media import AssetObservedMedia
    from movix.ui.qt import WorkspaceWindow
    import movix.media.observation_owner as observation_owner
    from tests.preflight.expected_media_support import expected_media_baseline

    good = tmp_path / "good.mp4"
    bad = tmp_path / "bad.mp4"
    good.write_bytes(b"good")
    bad.write_bytes(b"bad")

    def probe(path, **kwargs):
        if Path(path).name == "bad.mp4":
            raise MediaError("media_open_failed", "boom")
        return make_probe(cadence_probe_mode=CadenceProbeMode.FULL_SCAN)

    monkeypatch.setattr(review_module, "probe_local_media", probe)

    baseline = expected_media_baseline()

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(asset_id, location, baseline)

    monkeypatch.setattr(observation_owner, "observe_media_target", observe)

    class _AutoPartialConfirmDialog(MediaImportReviewDialog):
        def exec(self):
            def drive() -> None:
                if any(
                    item.status.value == "checking" for item in self._items
                ):
                    QTimer.singleShot(20, drive)
                    return

                def confirm_summary() -> None:
                    assert self._summary_dialog is not None
                    self._summary_dialog._confirm_button.click()

                QTimer.singleShot(0, confirm_summary)
                if self._commit.isEnabled():
                    self._commit.click()
                else:
                    self._commit_confirmed.click()

            QTimer.singleShot(0, drive)
            return super().exec()

    monkeypatch.setattr(
        product_shell,
        "MediaImportReviewDialog",
        _AutoPartialConfirmDialog,
    )
    monkeypatch.setattr(
        product_shell.QFileDialog,
        "getOpenFileNames",
        staticmethod(lambda *args, **kwargs: ([str(good), str(bad)], "")),
    )

    window = WorkspaceWindow()
    window.resize(1_440, 900)
    window.workspace.new_project(
        NewWorkspaceProjectRequest(
            "Partial Import Project",
            "Program",
            "Timeline",
            (tmp_path / "partial.movix").resolve(),
            False,
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            window.workspace.observe().workspace_revision,
        )
    )
    window._sync_from_workspace()
    _app().processEvents()
    try:
        result = window._import_media()

        assert result is not None
        assert result.status is CommandResultStatus.EXECUTED
        target = window.workspace.observe().tabs[0]
        project = window.workspace.get_project_session(
            tab_id=target.tab_id,
            session_id=target.session_id,
        ).observe().project
        assert project is not None
        assert tuple(asset.name for asset in project.assets) == ("good",)

        page = window._tabs.currentWidget()
        panel = page.findChild(QWidget, "movix-media-panel")
        assert panel is not None
        expected_ids = tuple(asset.id for asset in project.assets)
        _wait_until(
            lambda: tuple(
                projection.asset_id for projection in panel.projections
            )
            == expected_ids
        )
        assert len(panel.projections) == 1
        assert panel.projections[0].asset_id == expected_ids[0]
    finally:
        _dispose_window(window)
