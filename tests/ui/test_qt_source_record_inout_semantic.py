"""Semantic Qt tests for the Program/Timeline record In/Out three/four-point path.

Covers the accepted increment on top of ``TE-REQ-053``/``TE-REQ-054``/
``TE-REQ-055`` and ``PM-REQ-042``-``PM-REQ-050``:
- Record In/Out/Clear real control path on the Program Monitor
- Record range is session-only: no Project, history, dirty, or revision change
- Record and Source ranges stay independent
- Three-point Insert derives the missing record point from the exact source
  duration and uses Record In as the record time
- Four-point duration mismatch is rejected with a structured blocker and no
  Project side effects
- Four-point Overwrite replaces the explicit record range
- Clearing the record range returns Insert to the Program playhead
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil

import pytest

from movix.core import FrameRate, Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_RATE = FrameRate(25)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _make_empty_project(tmp_path: Path, filename: str = "empty_project.movix.json") -> Path:
    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json", "r", encoding="utf-8"
    ) as handle:
        data = json.load(handle)
    for track in data["timeline"]["tracks"]:
        track["items"] = []
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _prepare(tmp_path: Path, project: str, *media: str) -> Path:
    for name in media:
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    target = tmp_path / project
    shutil.copy2((_FIXTURES / project).resolve(), target)
    return target


def _activate_source(
    window: WorkspaceWindow,
    driver: WorkspaceDriver,
    project_file: Path,
):
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(project_file) is not None
    driver.process_events()
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    source = driver.source_monitor()
    # TE-REQ-052A: several Media Tracks with no main Track is ambiguous, so the
    # user selects the target explicitly instead of the app guessing one. A
    # composite placement needs one shared target, so both enabled components
    # are mapped to the same Media Track.
    driver.wait_for(
        lambda: source.patch_enabled("video"),
        description="video source patch enabled",
    )
    if (
        source.patch_enabled("video")
        and source.patch_target_track("video") != "v1"
        and "v1" in source.patch_target_options("video")
    ):
        source.select_patch_target("video", "v1")
        driver.process_events()
    if (
        source.patch_enabled("audio")
        and source.patch_target_track("audio") != "v1"
        and "v1" in source.patch_target_options("audio")
    ):
        source.select_patch_target("audio", "v1")
        driver.process_events()
    return driver, asset_id


def _session(window: WorkspaceWindow):
    target = window._command_router.snapshot().current_target
    return window.workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _wait_program_ready(driver: WorkspaceDriver, preview) -> None:
    driver.wait_for(
        lambda: getattr(preview.root, "_edit_rate", None) is not None,
        description="program monitor edit rate ready",
    )


def _seek(driver: WorkspaceDriver, preview, target: Time) -> Time:
    preview.seek_to_time(target)
    driver.process_events()
    return preview.position()


def _seek_exact(driver: WorkspaceDriver, preview, frame: int) -> Time:
    """Seek near ``frame`` then step to the exact edit-rate frame."""
    target = Time.frames(frame, _RATE)
    position = _seek(driver, preview, target)
    guard = 0
    while position < target and guard < 40:
        preview.click_next_frame()
        position = preview.position()
        guard += 1
    while position > target and guard < 80:
        preview.click_prev_frame()
        position = preview.position()
        guard += 1
    assert position == target, f"could not land on frame {frame}: {position}"
    return position


def _mark_two_frame_source(driver: WorkspaceDriver, source) -> None:
    """Mark a two-frame source range [frame 1, frame 3)."""
    source.step_next_frame()
    source.mark_in()
    source.step_next_frame()
    source.step_next_frame()
    source.mark_out()
    driver.process_events()


def test_record_in_out_controls_set_clear_and_reject_invalid_order(
    qt_application: object, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, _asset_id = _activate_source(window, driver, project)
        preview = driver.preview()

        _wait_program_ready(driver, preview)
        assert not preview.clear_record_enabled()
        assert "No record range" in preview.record_range_text()

        record_in = _seek(driver, preview, Time.frames(100, _RATE))
        assert record_in > Time.zero()
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] == record_in,
            description="record In set at playhead",
        )
        assert preview.clear_record_enabled()

        # Out before In is rejected and preserves the existing In.
        _seek(driver, preview, Time.zero())
        preview.click_record_out()
        driver.process_events()
        assert preview.record_range_state() == (record_in, None)

        # A later Out is accepted.
        _seek(driver, preview, Time.frames(400, _RATE))
        record_out = preview.position()
        assert record_out > record_in
        preview.click_record_out()
        driver.wait_for(
            lambda: preview.record_range_state() == (record_in, record_out),
            description="record Out set",
        )
        assert "Duration" in preview.record_range_text()

        preview.click_clear_record_range()
        driver.wait_for(
            lambda: preview.record_range_state() == (None, None),
            description="record range cleared",
        )
        assert not preview.clear_record_enabled()
        # Clear never moves the Program playhead.
        assert preview.position() == record_out
    finally:
        _dispose(window, qt_application)


def test_record_range_is_session_only(qt_application: object, tmp_path: Path) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, _asset_id = _activate_source(window, driver, project)
        preview = driver.preview()

        _wait_program_ready(driver, preview)
        before = _session(window).observe().state

        record_in = _seek(driver, preview, Time.frames(100, _RATE))
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] == record_in,
            description="record In set",
        )
        preview.click_next_frame()
        preview.click_next_frame()
        record_out = preview.position()
        preview.click_record_out()
        driver.wait_for(
            lambda: preview.record_range_state() == (record_in, record_out),
            description="record Out set",
        )

        after = _session(window).observe().state
        assert after.project_revision == before.project_revision
        assert after.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_three_point_insert_uses_derived_record_in(
    qt_application: object, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, _asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()
        preview = driver.preview()

        driver.wait_for(lambda: source.patch_is_ready(), description="patch ready")
        _mark_two_frame_source(driver, source)

        # Three-point: source In/Out plus Record In only; Record Out is derived.
        # Insert cannot split a clip spanning the record time, so use the gap
        # boundary that starts the second linked pair.
        _wait_program_ready(driver, preview)
        record_in = _seek_exact(driver, preview, 262)
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] == record_in,
            description="record In set",
        )

        initial_cards = len(timeline.rendered_card_keys())
        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == initial_cards + 1,
            description="three-point insert committed",
        )

        session = _session(window)
        project_timeline = session.observe().project.timeline
        inserted = project_timeline.get_clip(timeline.root.selected_clip_id)
        assert inserted is not None
        assert inserted.timeline_range.start == record_in
        assert inserted.timeline_range.duration == Time.frames(2, _RATE)
    finally:
        _dispose(window, qt_application)


def test_four_point_insert_duration_mismatch_is_rejected(
    qt_application: object, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, _asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()
        preview = driver.preview()

        driver.wait_for(lambda: source.patch_is_ready(), description="patch ready")
        _mark_two_frame_source(driver, source)

        _wait_program_ready(driver, preview)
        record_in = _seek_exact(driver, preview, 262)
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] == record_in,
            description="record In set",
        )
        for _ in range(5):
            preview.click_next_frame()
        driver.process_events()
        record_out = preview.position()
        assert record_out > record_in
        preview.click_record_out()
        driver.wait_for(
            lambda: preview.record_range_state() == (record_in, record_out),
            description="four-point record range set",
        )

        before = _session(window).observe().state
        before_cards = len(timeline.rendered_card_keys())
        source.click_insert()
        driver.wait_for(
            lambda: "different durations" in source.patch_hint_text(),
            description="duration mismatch blocker surfaced",
        )
        assert len(timeline.rendered_card_keys()) == before_cards
        after = _session(window).observe().state
        assert after.project_revision == before.project_revision
        assert after.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_four_point_overwrite_replaces_explicit_record_range(
    qt_application: object, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, _asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()
        preview = driver.preview()

        driver.wait_for(lambda: source.patch_is_ready(), description="patch ready")
        _mark_two_frame_source(driver, source)

        # Four-point Overwrite: record range equals the two-frame source range.
        _wait_program_ready(driver, preview)
        record_in = _seek(driver, preview, Time.frames(100, _RATE))
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] == record_in,
            description="record In set",
        )
        preview.click_next_frame()
        preview.click_next_frame()
        record_out = preview.position()
        assert record_out - record_in == Time.frames(2, _RATE)
        preview.click_record_out()
        driver.wait_for(
            lambda: preview.record_range_state() == (record_in, record_out),
            description="four-point record range set",
        )

        initial_cards = len(timeline.rendered_card_keys())
        source.click_overwrite()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) > initial_cards,
            description="overwrite split the first clip",
        )

        session = _session(window)
        project_timeline = session.observe().project.timeline
        overwritten = project_timeline.get_clip(timeline.root.selected_clip_id)
        assert overwritten is not None
        assert overwritten.timeline_range.start == record_in
        assert overwritten.timeline_range.duration == Time.frames(2, _RATE)
    finally:
        _dispose(window, qt_application)


def test_clear_record_range_returns_insert_to_playhead(
    qt_application: object, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, _asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()
        preview = driver.preview()

        driver.wait_for(lambda: source.patch_is_ready(), description="patch ready")
        _mark_two_frame_source(driver, source)

        _wait_program_ready(driver, preview)
        record_in = _seek_exact(driver, preview, 262)
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] == record_in,
            description="record In set before clearing",
        )
        preview.click_clear_record_range()
        driver.wait_for(
            lambda: preview.record_range_state() == (None, None),
            description="record range cleared before insert",
        )

        # With no record range, Insert falls back to the Program playhead. Seek
        # into the gap before the second linked pair so the media clip that
        # starts at the boundary absorbs the displacement.
        _seek(driver, preview, Time.frames(255, _RATE))
        playhead = timeline.root._render_owner.projection._playhead
        assert Time.frames(250, _RATE) <= playhead < Time.frames(262, _RATE)
        assert playhead != record_in

        initial_cards = len(timeline.rendered_card_keys())
        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == initial_cards + 1,
            description="insert committed at playhead",
        )
        inserted = _session(window).observe().project.timeline.get_clip(
            timeline.root.selected_clip_id
        )
        assert inserted is not None
        assert inserted.timeline_range.start == playhead
    finally:
        _dispose(window, qt_application)


def test_record_range_and_playheads_do_not_implicitly_rewrite(
    qt_application: object, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, _asset_id = _activate_source(window, driver, project)
        preview = driver.preview()
        timeline = driver.timeline()

        _wait_program_ready(driver, preview)
        assert preview.record_range_state() == (None, None)

        record_in = _seek_exact(driver, preview, 262)
        timeline_after_seek = timeline.root._render_owner.projection._playhead
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] == record_in,
            description="record In set",
        )
        # Setting record In neither seeks nor moves either playhead.
        assert preview.position() == record_in
        assert (
            timeline.root._render_owner.projection._playhead
            == timeline_after_seek
        )

        # A Program seek does not rewrite the record marks.
        _seek(driver, preview, Time.frames(400, _RATE))
        assert preview.record_range_state() == (record_in, None)

        record_out = preview.position()
        assert record_out > record_in
        preview.click_record_out()
        driver.wait_for(
            lambda: preview.record_range_state() == (record_in, record_out),
            description="record Out set",
        )
        # Setting record Out neither seeks nor moves the Program playhead.
        assert preview.position() == record_out

        # Clearing removes only the marks and keeps the Program playhead.
        preview.click_clear_record_range()
        driver.wait_for(
            lambda: preview.record_range_state() == (None, None),
            description="record range cleared",
        )
        assert preview.position() == record_out
        assert preview.record_range_state() == (None, None)
    finally:
        _dispose(window, qt_application)


def test_record_range_is_isolated_per_tab(
    qt_application: object, tmp_path: Path
) -> None:
    p1 = _make_empty_project(tmp_path, "project1.movix.json")
    p2 = _make_empty_project(tmp_path, "project2.movix.json")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        window.resize(1_920, 1_080)
        window.show()
        assert window.open_project(p1) is not None
        assert window.open_project(p2) is not None
        driver.process_events()

        media = driver.media_panel()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        preview = driver.preview()
        _wait_program_ready(driver, preview)
        preview.click_record_in()
        driver.wait_for(
            lambda: preview.record_range_state()[0] is not None,
            description="tab 2 record In set",
        )

        driver.select_tab(0)
        driver.process_events()
        assert driver.preview().record_range_state() == (None, None)

        driver.select_tab(1)
        driver.process_events()
        assert driver.preview().record_range_state()[0] is not None
    finally:
        _dispose(window, qt_application)
