"""Semantic Qt tests for Source -> Timeline Overwrite formal product closure.

Covers TE-REQ-054, TE-REQ-055, TE-SC-006, TE-REQ-046-051 and TE-SC-022:
- Empty sequence Overwrite at the Program playhead
- Overwrite replaces intersecting content without moving the rest
- Program playhead does not move and Timeline duration is preserved
- Video-only and Audio-only placement
- Locked target track structured blocker and recovery
- Selection and single history transaction, Undo / Redo
- Multi-tab isolation
- Fresh owner-issued media admission: pending, cancellation and late isolation
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import time

import pytest

from movix.core import PROJECT_JSON_SCHEMA, Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _current_session(window: object):
    """The current tab's ProductSession (v0.5 composite Project)."""

    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _make_empty_project(tmp_path: Path, filename: str = "empty_project.movix.json") -> Path:
    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    target = tmp_path / filename
    with open(_FIXTURES / "av_sync_preview_project.movix.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    for track in data["timeline"]["tracks"]:
        track["items"] = []
    data["sequence"]["main_media_track_id"] = data["timeline"]["tracks"][0]["id"]
    with open(target, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return target


def _prepare(tmp_path: Path, project: str, *media: str) -> Path:
    for name in media:
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    target = tmp_path / project
    shutil.copy2((_FIXTURES / project).resolve(), target)
    # Normalise the document so a Source patch resolves the documented
    # default target when several Media Tracks exist.
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        return target
    sequence = data.get("sequence")
    if (
        data.get("schema") == PROJECT_JSON_SCHEMA
        and isinstance(sequence, dict)
        and sequence.get("main_media_track_id") is None
    ):
        media_tracks = [
            track
            for track in data["timeline"]["tracks"]
            if track.get("kind") == "media"
        ]
        if media_tracks:
            sequence["main_media_track_id"] = media_tracks[0]["id"]
            target.write_text(json.dumps(data), encoding="utf-8")
    return target


def _activate_source(
    window: WorkspaceWindow,
    driver: WorkspaceDriver,
    project_file: Path,
) -> tuple[WorkspaceDriver, str]:
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(project_file) is not None
    driver.process_events()
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    return driver, asset_id


def _track_duration(driver: WorkspaceDriver) -> Time:
    projection = driver.timeline().root._render_owner.projection
    return projection._duration


def test_empty_sequence_overwrite_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        assert source.can_overwrite()

        assert len(timeline.rendered_card_keys()) == 0
        source.click_overwrite()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="overwrite committed one composite card",
        )
        # The committed result is shown on the Timeline / Program Monitor.
        assert driver.active_monitor_segment() == "program"

        card_keys = timeline.rendered_card_keys()
        envelope = timeline.root._input_envelope()
        card = next(c for c in envelope.snapshot.cards if c.visual_key == card_keys[0])
        assert card.role == "video"
        # Composite model: the Audio contribution is an Element of the same
        # Clip (one card), not a separate linked companion card.
        placed = _current_session(window).observe().project.timeline.get_clip(
            timeline.root.selected_clip_id
        )
        assert [element.kind.value for element in placed.elements] == [
            "video",
            "audio",
        ]
        projection = timeline.root._render_owner.projection
        assert timeline.root.selected_clip_id == str(
            projection._resolve_clip_id(card.visual_key)
        )
        assert driver.preview().position() == Time.zero()

        timeline.click_undo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes card",
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores card",
        )
    finally:
        _dispose(window, qt_application)


def test_overwrite_replaces_without_moving_after_content(
    qt_application: object, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()
        preview = driver.preview()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        assert source.can_overwrite()

        initial_cards = len(timeline.rendered_card_keys())
        assert initial_cards == 3
        duration_before = _track_duration(driver)

        # Place the Program playhead strictly inside the first linked pair.
        preview.seek_to_time(Time(11, 2))
        driver.process_events()
        record_time = preview.position()
        assert record_time > Time.seconds(5)
        assert record_time < Time.seconds(6)

        # Mark a short 2-frame source range.
        source.step_next_frame()
        source.mark_in()
        source.step_next_frame()
        source.step_next_frame()
        source.mark_out()
        driver.process_events()

        source.click_overwrite()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 5,
            description="overwrite split the first pair",
        )

        # Overwrite never ripples: the following content keeps its start and the
        # total Timeline duration is unchanged.
        assert _track_duration(driver) == duration_before
        driver.wait_for(
            lambda: preview.position() == record_time,
            description="Program playhead preserved after fresh refresh",
            timeout_ms=10_000,
        )
        assert preview.position() == record_time
        # The second and third original linked pairs remain untouched at 10.48s.
        session = window.workspace.get_project_session(
            tab_id=window._command_router.snapshot().current_target.tab_id,
            session_id=window._command_router.snapshot().current_target.session_id,
        )
        project_timeline = session.observe().project.timeline
        assert project_timeline.get_clip("video-b").timeline_range.start == (
            Time(262, 25)
        )
        assert project_timeline.get_clip("video-c").timeline_range.start == (
            Time(512, 25)
        )
    finally:
        _dispose(window, qt_application)


def test_video_only_overwrite_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        source.toggle_source_patch("audio")
        driver.process_events()
        driver.wait_for(
            lambda: source.patch_is_ready(),
            description="patch ready with video only",
        )
        assert source.can_overwrite()
        source.click_overwrite()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="video-only card overwritten",
        )
        card = timeline.root._input_envelope().snapshot.cards[0]
        assert card.role == "video"
    finally:
        _dispose(window, qt_application)


def test_audio_only_overwrite_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        source.toggle_source_patch("video")
        driver.process_events()
        driver.wait_for(
            lambda: source.patch_is_ready(),
            description="patch ready with audio only",
        )
        assert source.can_overwrite()
        source.click_overwrite()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="audio-only card overwritten",
        )
        card = timeline.root._input_envelope().snapshot.cards[0]
        assert card.role == "audio"
    finally:
        _dispose(window, qt_application)


def test_overwrite_blocked_when_target_track_locked_semantic(
    qt_application: object, tmp_path: Path
) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        assert source.can_overwrite()

        timeline.toggle_track_lock(0)
        driver.process_events()
        driver.wait_for(
            lambda: not source.can_overwrite(),
            description="overwrite disabled when target track is locked",
        )
        assert "target_locked" in source.patch_blocker_codes()

        timeline.toggle_track_lock(0)
        driver.process_events()
        driver.wait_for(
            lambda: source.can_overwrite(),
            description="overwrite ready after unlock",
        )
        source.click_overwrite()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="overwrite committed after unlock",
        )
    finally:
        _dispose(window, qt_application)


def test_overwrite_blocked_when_no_patch_enabled(
    qt_application: object, tmp_path: Path
) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()
        driver.wait_for(
            lambda: not source.can_overwrite(),
            description="overwrite disabled when no patch enabled",
        )
        assert not source.can_overwrite()
    finally:
        _dispose(window, qt_application)


def test_overwrite_multi_tab_isolation_semantic(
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

        source = driver.source_monitor()
        timeline = driver.timeline()
        driver.wait_for(lambda: source.patch_is_ready(), description="tab 2 source ready")
        source.click_overwrite()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="tab 2 overwrote one card",
        )

        driver.select_tab(0)
        driver.process_events()
        assert len(driver.timeline().rendered_card_keys()) == 0
    finally:
        _dispose(window, qt_application)


def test_overwrite_is_async_and_pending_during_fresh_admission(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clicking Overwrite must not block the GUI while fresh evidence is pending."""
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[object, object]] = []
        hold = False

        def controlled_subscribe(request, callback):
            if hold:
                def delayed(delivery):
                    held.append((callback, delivery))
                return original(request, delayed)
            return original(request, callback)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.can_overwrite(), description="source ready")

        hold = True
        started = time.monotonic()
        source.click_overwrite()
        driver.process_events()
        elapsed = time.monotonic() - started
        assert elapsed < 3.0, f"Overwrite click blocked the GUI for {elapsed:.2f}s"
        assert source.overwrite_pending() is True
        assert source.can_overwrite() is False
        driver.wait_for(
            lambda: bool(held),
            description="Overwrite fresh owner admission probe delivered",
        )
        assert len(timeline.rendered_card_keys()) == 0

        hold = False
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.wait_for(
            lambda: not source.overwrite_pending(),
            description="overwrite admission resolved",
        )
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="overwrite committed after admission",
        )
    finally:
        _dispose(window, qt_application)


def test_overwrite_admission_cancelled_by_tab_switch(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_1 = _make_empty_project(tmp_path, "cancel_a.movix.json")
    project_2 = _make_empty_project(tmp_path, "cancel_b.movix.json")
    window = WorkspaceWindow()
    try:
        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[object, object]] = []
        hold = False

        def controlled_subscribe(request, callback):
            if hold:
                def delayed(delivery):
                    held.append((callback, delivery))
                return original(request, delayed)
            return original(request, callback)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        driver = WorkspaceDriver(window, application=qt_application)
        driver, _ = _activate_source(window, driver, project_1)
        source = driver.source_monitor()
        driver.wait_for(lambda: source.can_overwrite(), description="tab 1 ready")

        hold = True
        source.click_overwrite()
        driver.wait_for(
            lambda: bool(held),
            description="Overwrite probe delivered while pending",
        )
        assert source.overwrite_pending() is True

        assert window.open_project(project_2) is not None
        driver.process_events()
        driver.select_tab(1)
        driver.process_events()
        assert source.overwrite_pending() is False

        tab_a = window.workspace.observe().tabs[0]
        runtime_a = window._tabs_by_id[tab_a.tab_id].source_runtime
        status_before = runtime_a._evaluate_media_status(runtime_a._current_asset)
        observation_before = runtime_a._current_observation

        hold = False
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        assert runtime_a._current_observation is observation_before
        assert (
            runtime_a._evaluate_media_status(runtime_a._current_asset)
            == status_before
        )
        session = window.workspace.get_project_session(
            tab_id=tab_a.tab_id,
            session_id=tab_a.session_id,
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_overwrite_blocked_when_admission_fails(
    qt_application: object, tmp_path: Path
) -> None:
    project_file = _make_empty_project(tmp_path)
    (tmp_path / "av_sync_preview.mp4").write_bytes(b"not a media container")

    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()

        assert not source.can_overwrite()
        assert "source_not_ready" in source.patch_blocker_codes()
        assert len(timeline.rendered_card_keys()) == 0
    finally:
        _dispose(window, qt_application)


def test_overwrite_late_observation_delivery_isolation(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_1 = _make_empty_project(tmp_path, "late_overwrite_a.movix.json")
    project_2 = _make_empty_project(tmp_path, "late_overwrite_b.movix.json")
    window = WorkspaceWindow()
    try:
        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[object, object]] = []
        hold = False

        def controlled_subscribe(request, callback):
            if hold:
                def delayed(delivery):
                    held.append((callback, delivery))
                return original(request, delayed)
            return original(request, callback)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_1)
        source = driver.source_monitor()
        timeline = driver.timeline()
        driver.wait_for(lambda: source.can_overwrite(), description="source ready")

        tab_a = window.workspace.observe().tabs[0]
        runtime_a = window._tabs_by_id[tab_a.tab_id].source_runtime
        session_a = window.workspace.get_project_session(
            tab_id=tab_a.tab_id, session_id=tab_a.session_id
        )

        hold = True
        source.click_overwrite()
        driver.wait_for(
            lambda: bool(held),
            description="first Overwrite admission probe held",
        )
        callback_1, delivery_1 = held.pop(0)

        hold = False
        assert window.open_project(project_2) is not None
        driver.process_events()
        driver.select_tab(1)
        driver.process_events()
        assert source.overwrite_pending() is False

        driver.select_tab(0)
        driver.process_events()
        driver.wait_for(
            lambda: source.can_overwrite() and runtime_a._current_observation is not None,
            description="tab 1 ready again and observation populated",
        )
        held.clear()

        observation_before_second = runtime_a._current_observation
        status_before_second = runtime_a._evaluate_media_status(
            runtime_a._current_asset
        )

        hold = True
        source.click_overwrite()
        driver.wait_for(
            lambda: bool(held),
            description="second Overwrite admission probe held",
        )
        callback_2, delivery_2 = held.pop(0)
        assert callback_2 is not callback_1

        callback_1(delivery_1)
        driver.process_events()

        assert source.overwrite_pending() is True
        assert runtime_a._current_observation is observation_before_second
        assert (
            runtime_a._evaluate_media_status(runtime_a._current_asset)
            == status_before_second
        )
        assert len(timeline.rendered_card_keys()) == 0
        assert session_a.observe().editing.history.entry_count == 0

        hold = False
        callback_2(delivery_2)
        driver.wait_for(
            lambda: not source.overwrite_pending(),
            description="second Overwrite admission resolved",
        )
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="second Overwrite committed one card",
        )
        assert session_a.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_resume_overwrite_rejects_invalid_token_without_fallback(
    qt_application: object, tmp_path: Path
) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        driver.wait_for(lambda: source.can_overwrite(), description="source ready")

        tab = window._workspace.observe().tabs[0]
        runtime = window._tabs_by_id[tab.tab_id]
        evaluation = runtime.source_runtime.adapter.projection.target_patch

        assert window._resume_overwrite(runtime, {"invalid": True}, evaluation) is None
        assert window._resume_overwrite(runtime, object(), evaluation) is None

        session = window._workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)
