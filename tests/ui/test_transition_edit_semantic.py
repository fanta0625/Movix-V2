"""Real Workspace transition add/adjust/delete, preview, save and reopen."""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import FrameRate, StreamKind, Time, TrackKind
from movix.core._project_codec import project_to_bytes
from movix.media import CadenceProbeMode, import_probed_asset, probe_local_media
from tests.core.support import make_empty_project, project_document_context
from tests.ui.support import WorkspaceDriver
from tests.ui.support.composite import video_clip

_MEDIA = (Path(__file__).parents[1] / "fixtures/media/av_sync_preview.mp4").resolve()


def _write(path: Path, project: object) -> Path:
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def _real_cut_project():
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor
    from fractions import Fraction

    project = make_empty_project(
        name="Transition edit", project_id="transition-edit",
        edit_rate=FrameRate(25),
    )
    probe = probe_local_media(_MEDIA, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    video = next(
        stream for stream in probe.streams if stream.kind is StreamKind.VIDEO
    )
    stream_id = f"video-stream-{video.container_stream_index}"
    asset = import_probed_asset(
        project, probe, asset_id="camera", name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS, _MEDIA.as_posix(),
        ),
        confirmed_stream_ids=(stream_id,),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    for index, start, source_start in (
        (0, 0, 25), (1, 25, 75),
    ):
        editor.insert_clip("track", video_clip(
            f"clip-{index}", asset.id, stream_id,
            duration=Time.frames(25, FrameRate(25)),
            timeline_start=Time.frames(start, FrameRate(25)),
            source_start=Time.frames(source_start, FrameRate(25)),
        ))
    return project


def _open(window: object, application: object, path: Path) -> WorkspaceDriver:
    assert window.open_project(path)
    window.resize(1920, 1080)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    driver.timeline().zoom_in_until_scale_at_least(2)
    return driver




def test_cancel_restores_apply_and_real_control_retry_succeeds(
    qt_application: object, tmp_path: Path, monkeypatch: object,
) -> None:
    pytest.importorskip("av")
    from movix.app._transition_admission import TransitionHandleSubscription
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "cancel-retry.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        owner = window.workspace.transition_handle_owner
        original_submit = owner.submit
        captured = []

        def submit(request: object, continuation: object):
            subscription = TransitionHandleSubscription(
                f"pending-retry-{len(captured)}", request,
            )
            captured.append((subscription, continuation))
            return subscription

        monkeypatch.setattr(owner, "submit", submit)
        driver.timeline().select_clip("clip-0")
        driver.open_transition_inspection()
        driver.set_transition_inspection(alignment_index=0, duration_frames=5)
        driver.click_transition_apply()
        driver.wait_for(
            lambda: bool(captured),
            description="background admission to start before cancel",
            timeout_ms=15_000,
        )
        driver.check_transition_media(cancel=True)
        controls = driver.transition_controls()
        assert controls[2], "Apply must be enabled after cancellation"
        assert controls[3] is False, "Delete must stay unavailable for a new transition"
        assert driver.transition_media_status() == ""
        assert session.observe().project.timeline.transitions == ()

        monkeypatch.setattr(owner, "submit", original_submit)
        driver.click_transition_apply()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="real control retry after cancellation",
            timeout_ms=15_000,
        )
        assert session.observe().project.timeline.transitions[0].left_clip_id == (
            "clip-0"
        )
        assert driver.transition_controls()[4] == "Update transition"
    finally:
        window.deleteLater()
        qt_application.processEvents()



def test_token_init_failure_has_no_history_dirty_and_retries(
    qt_application: object, tmp_path: Path, monkeypatch: object,
) -> None:
    pytest.importorskip("av")
    from movix.app import _transition_admission as module
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "token-failure.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        before = session.observe()
        original_token = module.PreviewVideoCancelToken
        original_open = module.open_preview_video_session
        opens: list[object] = []

        def fail_token():
            raise RuntimeError("native cancel token unavailable")

        def fail_open(*args, **kwargs):
            opens.append((args, kwargs))
            raise AssertionError("decode session must not open")

        monkeypatch.setattr(module, "PreviewVideoCancelToken", fail_token)
        monkeypatch.setattr(module, "open_preview_video_session", fail_open)
        driver.timeline().select_clip("clip-0")
        driver.open_transition_inspection()
        driver.set_transition_inspection(alignment_index=0, duration_frames=5)
        driver.click_transition_apply()
        driver.wait_for(
            lambda: "Handle verification failed" in (
                driver.transition_media_status()
            ),
            description="typed token failure to reach the panel",
            timeout_ms=15_000,
        )
        after_failure = session.observe()
        assert after_failure.state == before.state
        assert after_failure.editing == before.editing
        assert after_failure.project.timeline.transitions == ()
        assert opens == []
        assert driver.transition_controls()[2]

        monkeypatch.setattr(
            module, "PreviewVideoCancelToken", original_token
        )
        monkeypatch.setattr(
            module, "open_preview_video_session", original_open
        )
        driver.click_transition_apply()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="real control retry after token initialization failure",
            timeout_ms=15_000,
        )
        assert session.observe().project.timeline.transitions[0].left_clip_id == (
            "clip-0"
        )
    finally:
        window.deleteLater()
        qt_application.processEvents()

def _preview_is_white(driver: WorkspaceDriver) -> bool:
    preview = driver.preview()
    size = preview.displayed_frame_size()
    if size is None:
        return False
    pixel = preview.displayed_pixel_rgb(size[0] // 2, size[1] // 2)
    return pixel is not None and min(pixel) > 220


def _session(window: object) -> object:
    tab = next(tab for tab in window.workspace.observe().tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )


def test_workspace_add_adjust_delete_preview_save_reopen(
    qt_application: object, tmp_path: Path,
) -> None:
    pytest.importorskip("av")
    from movix.ui.qt import WorkspaceWindow

    project = _real_cut_project()
    path = _write(tmp_path / "transition.movix", project)
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        before = session.observe()
        driver.timeline().select_clip("clip-0")
        driver.open_transition_inspection()
        driver.set_transition_inspection(alignment_index=0, duration_frames=5)
        assert driver.transition_controls()[2]
        driver.click_transition_apply()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="transition add through the real command path",
        )
        after_add = session.observe()
        assert after_add.state.project_revision == before.state.project_revision + 1
        assert after_add.state.is_dirty
        transition = after_add.project.timeline.transitions[0]
        assert transition.left_clip_id == "clip-0"
        assert transition.right_clip_id == "clip-1"
        assert transition.duration_frames == 5
        assert driver.transition_controls()[4] == "Update transition"

        # Adjust duration/alignment; one more history entry.
        driver.set_transition_inspection(alignment_index=1, duration_frames=7)
        driver.click_transition_apply()
        driver.wait_for(
            lambda: session.observe().project.timeline.transitions[0].duration_frames == 7,
            description="transition update",
        )
        updated = session.observe().project.timeline.transitions[0]
        assert updated.duration_frames == 7
        assert updated.alignment.value == "before_cut"

        # Fade from white on the same Clip start: default black is selectable,
        # and the Preview must show the solid color at the first fade frame.
        driver.set_transition_kind(1)
        driver.set_transition_color("ffffff")
        driver.set_transition_duration(5)
        driver.click_transition_apply()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 2,
            description="fade add",
        )
        fade = next(
            item for item in session.observe().project.timeline.transitions
            if item.kind.value == "fade_from_color"
        )
        assert (fade.color.red, fade.color.green, fade.color.blue) == (255, 255, 255)
        driver.preview().seek_to_time(Time.zero())
        driver.wait_for(
            lambda: _preview_is_white(driver),
            description="white Fade From Color at the first visible frame",
            timeout_ms=15_000,
        )

        # Delete the fade, Undo and Redo through the real Timeline controls.
        driver.timeline().select_clip("clip-0")
        driver.set_transition_kind(1)
        driver.click_transition_delete()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="fade delete",
        )
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 2,
            description="fade delete undo",
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description="fade delete redo",
        )

        assert driver.root.save_current() is not None
        driver.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="transition project save",
            timeout_ms=15_000,
        )
        saved = session.observe()
        assert not saved.state.is_dirty
        reopened = WorkspaceWindow()
        try:
            reopened_driver = _open(reopened, qt_application, path)
            reopened_session = _session(reopened)
            assert reopened_session.observe().project.timeline.transitions == (
                saved.project.timeline.transitions
            )
            reopened_driver.timeline().select_clip("clip-0")
            reopened_driver.open_transition_inspection()
            assert "Update transition" == reopened_driver.transition_controls()[4]
        finally:
            reopened.deleteLater()
            qt_application.processEvents()
    finally:
        window.deleteLater()
        qt_application.processEvents()
