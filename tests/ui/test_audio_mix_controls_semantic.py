"""Real Workspace controls edit independent Audio Elements in one history."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from movix.core import Clip, Time
from movix.core._project_codec import project_to_bytes
from tests.core.support import project_document_context
from tests.editing.test_clip_compositing_edit import _audio_only_project
from tests.ui.support import WorkspaceDriver
from tests.ui.support.semantic import close_workspace_preview_runtimes


def test_native_audio_demand_retains_frozen_gain_channels_and_track() -> None:
    from movix.media._native import load_native_module
    from movix.ui.qt.audio_playback import (
        _encode_native_audio_demand, _mix_request_from_demand,
    )
    from tests.ui.test_qt_audio_playback import _decode_request

    request = _decode_request()
    contribution = replace(
        request.contributions[0], track_id="A2", level_db=Fraction(-11, 3),
        channels=(1, 0),
    )
    request = replace(request, contributions=(contribution,))
    demand = _encode_native_audio_demand(
        load_native_module(), request, Time(1, 50),
    )
    mixed = _mix_request_from_demand(demand)
    assert mixed.contributions[0].track_id == "A2"
    assert mixed.contributions[0].level_db == Fraction(-11, 3)
    assert mixed.contributions[0].channels == (1, 0)


def test_audio_controls_apply_independent_elements_and_track_in_one_entry(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project = _audio_only_project()
    editor = project.edit_timeline(project.timeline.id)
    original = project.timeline.get_clip("clip-a1")
    editor.remove_clip(original.id)
    editor.insert_clip("track-a1", Clip(
        original.id, original.name, original.timeline_range,
        (original.elements[0], replace(
            original.elements[0], id="second-audio",
        )),
        primary_element_id=original.primary_element_id,
    ))
    path = tmp_path / "audio-controls.movix"
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    window = WorkspaceWindow()
    try:
        assert window.open_project(path) is not None
        window.resize(1920, 1080)
        window.show()
        qt_application.processEvents()
        driver = WorkspaceDriver(window, application=qt_application)
        tab = next(
            item for item in window.workspace.observe().tabs if item.is_current
        )
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id,
        )
        before = session.observe()
        driver.open_audio_mix()
        driver.select_audio_mix_element("second-audio")
        driver.set_audio_mix_level(track=True, text="-3.5")
        driver.set_audio_mix_level(track=False, text="6.25")
        driver.select_audio_mix_channels((1, 0))
        assert session.observe().editing == before.editing
        driver.apply_audio_mix()
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="audio controls to commit one transaction",
        )
        after = session.observe()
        clip = after.project.timeline.get_clip("clip-a1")
        assert clip.element("second-audio").mix.level_db == Fraction(25, 4)
        assert clip.element("second-audio").mix.channels == (1, 0)
        assert clip.element("clip-a1-element").mix.level_db == 0
        track = after.project.timeline.get_track("track-a1")
        assert track.audio_level_db == Fraction(-7, 2)
        driver.timeline().click_undo()
        track = session.observe().project.timeline.get_track("track-a1")
        assert track.audio_level_db == 0
        driver.timeline().click_redo()
        track = session.observe().project.timeline.get_track("track-a1")
        assert track.audio_level_db == Fraction(-7, 2)
    finally:
        close_workspace_preview_runtimes(window)
        window.deleteLater()
        qt_application.processEvents()
