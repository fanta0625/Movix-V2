"""End-to-end acceptance for the main product workflow.

New project -> real import -> organize -> edit -> save/reopen -> real export.
Every UI step uses the production Workspace widgets and semantic Driver: the
New Project form is filled and confirmed through its real controls, the
Delivery panel sets the range and submits the target through its real
controls, and the reopened *accepted* Project is delivered by the real PyAV
backend, so no monitor draft or unsaved value can reach the output.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from movix.app import ExportSlotStatus
from movix.core import (
    PROJECT_JSON_SCHEMA,
    Time,
)
from movix.export import (
    DeliveryPresetStore,
    DeliverySummaryStore,
    DeliveryTaskOwner,
    DeliveryTaskState,
)
from movix.media import CadenceProbeMode, probe_local_media
import movix.ui.qt._workspace_media_import as review_module
from movix.ui.qt import WorkspaceWindow

from tests.ui.support.capabilities import require_audio_output_device
from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_media_bins_semantic import _install_name_dialog
from tests.ui.test_qt_media_import_review import _run_auto_confirmed_import
from tests.ui.test_qt_timeline_blade_semantic import _seek_and_wait


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _dispose(window: WorkspaceWindow, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _current_session(window: WorkspaceWindow):
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def _drive_new_project_dialog(
    monkeypatch: pytest.MonkeyPatch,
    *,
    name: str,
    location: Path,
) -> None:
    """Fill and confirm the production New Project form.

    The dialog keeps its real modal loop: a zero-delay timer types the name in
    the visible editor, picks the folder through the real Browse control and
    presses the real Create button. No dialog result is stubbed, so the same
    validation and accept path as a user's runs.
    """

    from PySide6.QtCore import QTimer

    import movix.ui.qt._workspace_new_project as new_project_module
    import movix.ui.qt.product_shell as product_shell
    from movix.ui.qt._workspace_new_project import _NewProjectDialog
    from PySide6.QtWidgets import QDialog

    class _ControlledFolderPicker:
        @staticmethod
        def getExistingDirectory(*_args, **_kwargs) -> str:
            return str(location)

    class _DrivenNewProjectDialog(_NewProjectDialog):
        def exec(self) -> QDialog.DialogCode:
            QTimer.singleShot(0, self._fill_form)
            return super().exec()

        def _fill_form(self) -> None:
            from PySide6.QtCore import Qt
            from PySide6.QtTest import QTest

            self.name.setFocus()
            QTest.keyClick(
                self.name,
                Qt.Key.Key_A,
                Qt.KeyboardModifier.ControlModifier,
            )
            QTest.keyClicks(self.name, name)
            QTest.mouseClick(
                self.location_browse,
                Qt.MouseButton.LeftButton,
            )
            if not self.create_button.isEnabled():
                feedback = self.feedback.text()
                self.reject()
                raise AssertionError(
                    f"New Project form refused the input: {feedback}"
                )
            QTest.mouseClick(
                self.create_button,
                Qt.MouseButton.LeftButton,
            )

    monkeypatch.setattr(
        new_project_module, "QFileDialog", _ControlledFolderPicker
    )
    monkeypatch.setattr(
        product_shell, "_NewProjectDialog", _DrivenNewProjectDialog
    )


def _clips(project: object) -> list[object]:
    return [
        clip
        for track in project.timeline.tracks
        for clip in track.items
        if hasattr(clip, "timeline_range")
    ]


def _deliver_reopened_project(
    driver: WorkspaceDriver,
    window: WorkspaceWindow,
    target_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Submit the reopened Project through the real Delivery panel.

    The explicit Sequence In/Out and submit use the product controls (the
    purpose and preset stay at the panel's projected defaults); only the native
    path picker is replaced at its existing boundary. The application-session
    ``DeliveryTaskOwner``, the Workspace export slot, the product runtime and
    the real PyAV backend perform the delivery.
    """

    target = (target_dir / "main-workflow.mp4").resolve()
    monkeypatch.setattr(window, "_choose_export_path", lambda: target)
    delivery = driver.export_task()
    delivery.set_delivery_range_explicit(0, 30)
    delivery.click_start()

    owner = window._delivery_owner
    driver.wait_for(
        lambda: (
            any(task.state.is_terminal for task in owner.tasks())
            and owner.active_task() is None
            and window.workspace.observe().export_slot.status
            is ExportSlotStatus.FREE
        ),
        description=(
            "the delivery task to reach a terminal state and release "
            "the export slot"
        ),
        timeout_ms=180_000,
    )
    task = next(task for task in owner.tasks() if task.state.is_terminal)
    assert task.state is DeliveryTaskState.SUCCEEDED
    assert task.request.plan.video_frame_count == 30
    assert task.output_paths == (str(target),)

    av = pytest.importorskip("av")
    with av.open(str(target)) as container:
        stream = container.streams.video[0]
        decoded_frames = sum(1 for _ in container.decode(stream))
        frame_size = (
            stream.codec_context.width,
            stream.codec_context.height,
        )
    preset_video = task.request.plan.preset.video
    assert frame_size == (preset_video.width, preset_video.height)
    assert decoded_frames == 30
    assert target.is_file() and target.stat().st_size > 0

    # The task holds the single Workspace export slot until its real terminal
    # state, then releases it.
    state = window.workspace.observe()
    assert state.export_slot.status is ExportSlotStatus.FREE
    assert state.export_slot.tab_id is None
    assert state.export_slot.job_id is None
    assert owner.active_task() is None
    assert delivery.task_status_text().startswith("Succeeded")


def test_main_workflow_new_import_organize_edit_save_reopen_export(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    require_audio_output_device()
    project_path = (tmp_path / "main-workflow.movix").resolve()
    _drive_new_project_dialog(
        monkeypatch,
        name=project_path.stem,
        location=project_path.parent,
    )
    window = WorkspaceWindow(
        _delivery_owner=DeliveryTaskOwner(
            summary_store=DeliverySummaryStore(
                tmp_path / "delivery_summaries.json"
            )
        ),
        _delivery_preset_store=DeliveryPresetStore(
            tmp_path / "delivery_presets.json"
        ),
    )
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        # 1. New: the real form creates one clean project at the exact path.
        assert window.new_project() is not None
        driver.process_events()
        session = _current_session(window)
        assert session.observe().project.timeline.tracks == ()
        assert session.observe().state.is_dirty is False
        assert window._project_path_label.path_text == str(project_path)

        # 2. Import: the real review/admission path commits one Asset built
        # from a real probe of the real fixture.
        media_file = tmp_path / "av_sync_preview.mp4"
        shutil.copy2(_FIXTURES / "av_sync_preview.mp4", media_file)
        real_probe = probe_local_media(
            media_file, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
        )
        monkeypatch.setattr(
            review_module,
            "probe_local_media",
            lambda *args, **kwargs: real_probe,
        )
        assert _run_auto_confirmed_import(
            window, monkeypatch, media_file
        ) is not None
        media = driver.media_panel()
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 1,
            description="imported Asset to appear",
        )
        asset_id = media.visible_asset_ids()[0]

        # 3. Organize: create a bin and move the selected Asset through the real
        # toolbar entry; one organization transaction.
        _install_name_dialog(monkeypatch, name="Footage")
        media.click_create_bin()
        bin_id = session.observe().project.media_bins[0].id
        # Creating a bin browses it, so return to the whole library before
        # selecting the Asset that is still unclassified.
        media.select_bin_scope_key("all")
        media.select_asset(asset_id)
        media.click_move_to_bin("Footage")
        driver.wait_for(
            lambda: session.observe().project.get_asset(
                asset_id
            ).media_bin_id == bin_id,
            description="Asset moved into the bin",
        )

        # 4. Edit: a real Media Panel drop on the empty Timeline creates the
        # Tracks and the first Clip, then a Split at the accepted playhead.
        timeline = driver.timeline()
        drop_at = timeline.canvas_global_point(Time.zero())
        media.drag_asset_over(asset_id, (drop_at,))
        media.release_asset_drag(drop_at)
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="drop to place the first Clip",
        )
        driver.wait_for(
            lambda: driver.preview().root._duration.to_fraction() > 0,
            description="Program duration to reflect the placed Clip",
        )
        at = _seek_and_wait(driver, timeline, Time.seconds(1))
        timeline.select_clip(timeline.root.selected_clip_id)
        timeline.click_split_tool()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="split to produce two Clips",
        )
        edited = session.observe().project
        clips = _clips(edited)
        assert len(clips) == 2
        assert sorted(clip.timeline_range.start for clip in clips) == [
            Time.zero(),
            at,
        ]

        # 5. Save: only accepted Project truth reaches the document.
        assert window.save_current() is not None
        driver.process_events()
        assert session.observe().state.is_dirty is False
        payload = json.loads(project_path.read_text(encoding="utf-8"))
        assert payload["schema"] == PROJECT_JSON_SCHEMA
        assert [entry["name"] for entry in payload["media_bins"]] == ["Footage"]
        assert payload["assets"][0]["media_bin_id"] == bin_id
        assert len(_clips(edited)) == 2

        # 6. Reopen: close the clean tab and open the saved document again.
        assert window.close_current() is not None
        driver.process_events()
        assert window.workspace.observe().tabs == ()
        assert window.open_project(project_path) is not None
        driver.process_events()
        reopened = _current_session(window)
        project = reopened.observe().project
        assert window._project_path_label.path_text == str(project_path)
        assert project.get_asset(asset_id).media_bin_id == bin_id
        assert [entry.name for entry in project.media_bins] == ["Footage"]
        reopened_clips = _clips(project)
        assert len(reopened_clips) == 2
        assert sorted(clip.timeline_range.start for clip in reopened_clips) == [
            Time.zero(),
            at,
        ]
        assert reopened.observe().state.is_dirty is False

        # 7. Deliver the reopened accepted Project through the product panel.
        target_dir = tmp_path / "delivery"
        target_dir.mkdir()
        _deliver_reopened_project(
            driver, window, target_dir, monkeypatch
        )
    finally:
        window._delivery_queue_timer.stop()
        window._delivery_owner.clear_terminal_tasks()
        for task in window._delivery_owner.tasks():
            window._delivery_owner.mark_stale(task.task_id, "test_teardown")
        _dispose(window, qt_application)
