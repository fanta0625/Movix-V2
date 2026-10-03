"""Formal Workspace proof of the Q1-A multi-audio Source creation loop.

This drives the real ``WorkspaceWindow`` through the shared semantic driver:

* select A1 and A2 in the Source patch AUDIO ordered multi-select,
* view A2 without changing the placement selection,
* Append through the real button (one composite Clip = one card),
* assert the Program has two real, distinct-Element Audio contributions,
* Detach one Element, Undo/Redo, Save and reopen.

It is the product vertical slice that pure projection and plan tests cannot
replace (``TE-REQ-147``, ``TE-REQ-153``, ``TE-SC-057``, ``TE-SC-060``).
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.app import (  # noqa: E402
    CommandId,
    SaveWorkspaceProjectRequest,
    WorkspaceCommandInvocation,
)
from movix.core import Time  # noqa: E402
from movix.core._project_snapshot import (  # noqa: E402
    create_project_semantic_snapshot,
)
from movix.program import (  # noqa: E402
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_program_at,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _prepare(tmp_path: Path) -> Path:
    for name in ("linked_av_project.movix.json", "av_multistream.mp4"):
        source = (_FIXTURES / name).resolve()
        if source.is_file():
            shutil.copy2(source, tmp_path / name)
    target = tmp_path / "linked_av_project.movix.json"
    data = json.loads(target.read_text(encoding="utf-8"))
    sequence = data["sequence"]
    if sequence.get("main_media_track_id") is None:
        media_tracks = [
            track
            for track in data["timeline"]["tracks"]
            if track.get("kind") == "media"
        ]
        sequence["main_media_track_id"] = media_tracks[0]["id"]
        target.write_text(json.dumps(data), encoding="utf-8")
    return target


def _current_session(window: object):
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _open_source(
    qt_application: object, tmp_path: Path
) -> tuple[WorkspaceWindow, WorkspaceDriver, str, Path]:
    project_file = _prepare(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    driver.process_events()
    assert window.open_project(project_file) is not None
    driver.process_events()
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    return window, driver, asset_id, project_file


def _set_video_source_range(
    driver: WorkspaceDriver, source, *, frames: int = 10
) -> None:
    """Set a frame-aligned Source In/Out on the loaded video stream.

    The ``av_multistream`` fixture's audio windows are shorter than the video
    and not frame-aligned, so the composite common range would reject with
    ``frame_misaligned``. Giving the video Element its own frame-aligned In/Out
    exercises the real per-stream range path instead.
    """

    source.mark_in()
    for _ in range(frames):
        source.step_next_frame()
    source.mark_out()
    driver.process_events()


def _enable_audio_patch(
    driver: WorkspaceDriver,
    source,
    *,
    with_video: bool = False,
    first: str = "audio-stream-1",
) -> None:
    source.toggle_source_patch("audio")
    driver.process_events()
    driver.wait_for(
        lambda: "stream_ambiguous" in source.patch_blocker_codes(),
        description="ambiguous audio stream",
    )
    source.toggle_patch_audio_stream(first)
    driver.process_events()
    driver.wait_for(lambda: source.can_append(), description="append ready")
    if with_video:
        source.toggle_source_patch("video")
        driver.process_events()


def _program(window: object, *, at: Time) -> object:
    session = _current_session(window)
    project = session.observe().project
    tab = next(tab for tab in window.workspace.observe().tabs if tab.is_current)
    return evaluate_program_at(
        project,
        correlation=ProgramInputCorrelation(
            session_id=tab.session_id,
            project_id=project.id,
            sequence_id=project.sequence.id,
            graph_id=project.timeline.id,
            project_revision=session.observe().editing.version.project_revision,
            project_snapshot=create_project_semantic_snapshot(project),
        ),
        at=at,
    )


def _appended_clip(session):
    project = session.observe().project
    return max(
        project.timeline.clips,
        key=lambda clip: clip.timeline_range.start,
    )


def test_view_a2_keeps_the_default_a1_placement_selection(
    qt_application: object, tmp_path: Path
) -> None:
    window, driver, _, _ = _open_source(qt_application, tmp_path)
    try:
        source = driver.source_monitor()
        _enable_audio_patch(driver, source)
        assert source.patch_audio_selected_stream_ids() == ("audio-stream-1",)

        # View A2 through the real control; the placement set stays A1.
        source.select_audio_viewed_stream("audio-stream-3")
        driver.process_events()
        assert source.patch_audio_viewed_stream_id() == "audio-stream-3"
        assert source.patch_audio_selected_stream_ids() == ("audio-stream-1",)

        # Checking A2 extends the ordered set, still keeping the view.
        source.toggle_patch_audio_stream("audio-stream-3")
        driver.process_events()
        assert source.patch_audio_selected_stream_ids() == (
            "audio-stream-1",
            "audio-stream-3",
        )
        assert source.patch_audio_viewed_stream_id() == "audio-stream-3"
    finally:
        _dispose(window, qt_application)


def test_two_audio_append_is_one_card_with_two_program_contributions(
    qt_application: object, tmp_path: Path
) -> None:
    window, driver, _, _ = _open_source(qt_application, tmp_path)
    try:
        source = driver.source_monitor()
        timeline = driver.timeline()
        _set_video_source_range(driver, source)
        _enable_audio_patch(driver, source)
        source.toggle_patch_audio_stream("audio-stream-3")
        driver.process_events()
        assert source.patch_audio_selected_stream_ids() == (
            "audio-stream-1",
            "audio-stream-3",
        )

        session = _current_session(window)
        before = session.observe()
        cards_before = len(timeline.rendered_card_keys())
        source.click_append()
        driver.wait_for(
            lambda: (
                session.observe().editing.history.entry_count
                == before.editing.history.entry_count + 1
            ),
            description="append committed one history entry",
        )

        appended = _appended_clip(session)
        assert [element.kind.value for element in appended.elements] == [
            "video",
            "audio",
            "audio",
        ]
        audio_ids = [
            element.id
            for element in appended.elements
            if element.kind.value == "audio"
        ]
        assert len(set(audio_ids)) == 2
        # One appended composite card added to the existing cards.
        assert len(timeline.rendered_card_keys()) == cards_before + 1

        at = appended.timeline_range.start + Time.seconds("0.1")
        program = _program(window, at=at)
        assert isinstance(program, ProgramEvaluationSuccess)
        created_audio = {
            contribution.element_id
            for contribution in program.semantics.audio_contributions
            if contribution.clip_id == appended.id
        }
        assert created_audio == set(audio_ids)
    finally:
        _dispose(window, qt_application)


def test_detach_undo_redo_and_save_reopen_preserves_remaining_audio(
    qt_application: object, tmp_path: Path
) -> None:
    window, driver, _, project_file = _open_source(qt_application, tmp_path)
    try:
        source = driver.source_monitor()
        timeline = driver.timeline()
        _set_video_source_range(driver, source)
        _enable_audio_patch(driver, source)
        source.toggle_patch_audio_stream("audio-stream-3")
        driver.process_events()
        cards_before = len(timeline.rendered_card_keys())
        source.click_append()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == cards_before + 1,
            description="append committed",
        )

        session = _current_session(window)
        appended = _appended_clip(session)
        original_ids = {element.id for element in appended.elements}
        target_audio_element = appended.elements[1]

        history_before = session.observe().editing.history.entry_count
        timeline.request_clip_detach_menu(appended.id)
        timeline.click_clip_detach_action(
            f"timelineDetachElement-{target_audio_element.id}"
        )
        driver.wait_for(
            lambda: (
                session.observe().editing.history.entry_count
                == history_before + 1
            ),
            description="detach committed",
        )
        after_detach = session.observe().project.timeline.get_clip(appended.id)
        assert target_audio_element.id not in {
            element.id for element in after_detach.elements
        }

        from PySide6.QtWidgets import QApplication

        window.undo_current()
        QApplication.processEvents()
        restored = session.observe().project.timeline.get_clip(appended.id)
        assert {element.id for element in restored.elements} == original_ids

        window.redo_current()
        QApplication.processEvents()
        assert session.observe().editing.history.entry_count == history_before + 1

        router = window._command_router
        target = router.snapshot().current_target
        assert target is not None
        saved = router.dispatch(
            WorkspaceCommandInvocation(
                f"save-{uuid4().hex}",
                CommandId.DOCUMENT_SAVE,
                router.snapshot().workspace_revision,
                target=target,
                payload=SaveWorkspaceProjectRequest(
                    target.tab_id,
                    target.session_id,
                    target.expected_tab_revision,
                    target.expected_session_revision,
                    target.expected_project_revision,
                ),
            )
        )
        assert saved.status.value == "executed"

        reopened = WorkspaceWindow()
        try:
            assert reopened.open_project(project_file) is not None
            reopened.show()
            QApplication.processEvents()
            reopened_clip = _current_session(
                reopened
            ).observe().project.timeline.get_clip(appended.id)
            assert len(reopened_clip.elements) == 2
            assert target_audio_element.id not in {
                element.id for element in reopened_clip.elements
            }
        finally:
            reopened.close()
    finally:
        _dispose(window, qt_application)
