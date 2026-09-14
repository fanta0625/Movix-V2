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
from PySide6.QtWidgets import QApplication, QDialog

from movix.app import (
    CommandResultStatus,
    MediaImportConfirmation,
    NewWorkspaceProjectRequest,
)
from movix.core import (
    Asset,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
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
)
from movix.ui.qt._workspace_media_import import MediaImportReviewDialog
import movix.ui.qt._workspace_media_import as review_module
import movix.ui.qt.product_shell as product_shell

from tests.core.support import make_empty_project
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
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if path.drive else MediaPathFlavor.POSIX,
            str(path).replace("\\", "/"),
        ),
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
        file_identity=review_module._file_identity(stat_result),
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
        def __init__(self, paths, project, parent) -> None:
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
