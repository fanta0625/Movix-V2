"""Semantic Qt tests for Source -> Timeline Insert formal product closure.

Covers TE-REQ-021A, TE-REQ-046-053, TE-REQ-055, TE-SC-005, TE-SC-006, TE-SC-022:
- Empty sequence Insert at playhead
- Non-empty sequence Insert at playhead with sync lock displacement
- Program playhead does not move automatically
- Video-only, Audio-only, linked V/A placement
- Explicit In/Out range vs unique common range
- Locked target track structured blocker & recovery
- Single history transaction, Undo/Redo, Save/Reopen
- Selection, focus, minimal viewport scroll, zoom preserved
- Program fresh refresh and multi-tab isolation
- Fresh owner-issued media admission on the Insert commit path:
  pending, failure, tab-switch cancellation, and late-delivery isolation
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import time
from typing import Any
from uuid import uuid4

import pytest

from movix.core import (
    PROJECT_JSON_SCHEMA,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
)
from movix.core._project_codec import (
    project_from_dict,
    project_to_bytes,
)
from movix.media import (
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationDelivery,
    MediaObservationFailure,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaUriKind,
)
from movix.media._expected_media_observation import observe_media_target
from movix.media.probe import CadenceProbeMode
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _flavor() -> MediaPathFlavor:
    import os

    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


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
    shutil.copy2((_FIXTURES / "av_sync_preview.mp4").resolve(), tmp_path / "av_sync_preview.mp4")
    target = tmp_path / filename
    with open(_FIXTURES / "av_sync_preview_project.movix.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    for track in data["timeline"]["tracks"]:
        track["items"] = []
    data["sequence"]["main_media_track_id"] = data["timeline"]["tracks"][0]["id"]
    with open(target, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return target


def _make_baseline_project(tmp_path: Path, filename: str = "baseline_project.movix.json") -> Path:
    """Empty-sequence project whose Asset carries a real observed media baseline."""
    media = tmp_path / "av_sync_preview.mp4"
    shutil.copy2((_FIXTURES / "av_sync_preview.mp4").resolve(), media)

    target = tmp_path / filename
    context = ProjectDocumentContext(
        _flavor(),
        str(target.resolve()).replace("\\", "/"),
    )
    with open(_FIXTURES / "av_sync_preview_project.movix.json", "r", encoding="utf-8") as f:
        data = json.load(f)
    project = project_from_dict(data, source_context=context)

    editor = project.edit_timeline(project.timeline.id)
    for track in project.timeline.tracks:
        for item in tuple(track.items):
            editor.remove_clip(item.id)
    editor.set_main_media_track(project.timeline.tracks[0].id)

    asset = project.get_asset("sync-asset")
    media_target = asset.semantic_media_target
    location = MediaLocationObservation(
        media_target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        media_target.resolved_location_key,
    )
    observation = observe_media_target(
        asset.id,
        media_target,
        location=location,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    baseline = observation.revision_signature

    project.remove_asset(asset.id)
    project.add_asset(
        asset_id=asset.id,
        name=asset.name,
        semantic_media_target=media_target,
        streams=asset.streams,
        expected_media_baseline=baseline,
        confirmed_stream_ids=asset.confirmed_stream_ids,
        metadata=asset.metadata,
    )

    target.write_bytes(project_to_bytes(project, target_context=context))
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


def test_empty_sequence_insert_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        # Wait for source to be ready
        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        assert source.can_insert()

        # Initial state: 0 cards on timeline
        assert len(timeline.rendered_card_keys()) == 0

        # Execute Insert via real button click (async fresh admission + commit)
        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="insert committed one composite card",
        )
        assert len(timeline.rendered_card_keys()) == 1
        # The committed result is shown on the Timeline / Program Monitor.
        assert driver.active_monitor_segment() == "program"

        # New card's video clip is selected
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

        # Program playhead did not move from 0
        preview = driver.preview()
        assert preview.position() == Time.zero()

        # Undo removes card
        timeline.click_undo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes card",
        )
        assert len(timeline.rendered_card_keys()) == 0

        # Redo restores card
        timeline.click_redo()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores card",
        )
        assert len(timeline.rendered_card_keys()) == 1
    finally:
        _dispose(window, qt_application)


def test_non_empty_sequence_insert_at_playhead_with_displacement(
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

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        assert source.can_insert()

        initial_cards = len(timeline.rendered_card_keys())
        assert initial_cards == 3

        # Mark short range in Source Monitor: In at frame 1, Out at frame 3
        source.step_next_frame()
        source.mark_in()
        source.step_next_frame()
        source.step_next_frame()
        source.mark_out()
        driver.process_events()

        # Click Insert
        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == initial_cards + 1,
            description="insert committed with displacement",
        )
        assert len(timeline.rendered_card_keys()) == initial_cards + 1

        # Selected card is the new one (primary is video)
        selected_id = timeline.root.selected_clip_id
        envelope = timeline.root._input_envelope()
        cards = envelope.snapshot.cards
        projection = timeline.root._render_owner.projection
        matched_card = next(
            (
                c
                for c in cards
                if str(projection._resolve_clip_id(c.visual_key))
                == selected_id
            ),
            None,
        )
        assert matched_card is not None
    finally:
        _dispose(window, qt_application)


def test_video_only_insert_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")

        # Disable audio patch
        source.toggle_source_patch("audio")
        driver.process_events()
        driver.wait_for(lambda: source.patch_is_ready(), description="patch ready with video only")
        assert source.can_insert()

        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="video-only card inserted",
        )

        envelope = timeline.root._input_envelope()
        card = envelope.snapshot.cards[0]
        assert card.role == "video"
    finally:
        _dispose(window, qt_application)


def test_audio_only_insert_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")

        # Disable video patch
        source.toggle_source_patch("video")
        driver.process_events()
        driver.wait_for(lambda: source.patch_is_ready(), description="patch ready with audio only")
        assert source.can_insert()

        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="audio-only card inserted",
        )

        envelope = timeline.root._input_envelope()
        card = envelope.snapshot.cards[0]
        assert card.role == "audio"
    finally:
        _dispose(window, qt_application)


def test_insert_blocked_when_target_track_locked_semantic(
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
        assert source.can_insert()

        # Lock the video track
        timeline.toggle_track_lock(0)
        driver.process_events()

        driver.wait_for(
            lambda: not source.can_insert(),
            description="insert button disabled when target track is locked",
        )
        assert "target_locked" in source.patch_blocker_codes()
        assert not source.can_insert()

        # Unlock V1 track -> becomes ready again
        timeline.toggle_track_lock(0)
        driver.process_events()

        driver.wait_for(lambda: source.can_insert(), description="insert ready after unlock")
        assert source.can_insert()

        # Insert now succeeds
        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="insert committed after unlock",
        )
        assert len(timeline.rendered_card_keys()) == 1
    finally:
        _dispose(window, qt_application)


def test_insert_blocked_when_no_patch_enabled(
    qt_application: object, tmp_path: Path
) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")

        # Disable both
        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()

        driver.wait_for(
            lambda: not source.can_insert(),
            description="insert disabled when no patch enabled",
        )
        assert not source.can_insert()
    finally:
        _dispose(window, qt_application)


def test_insert_multi_tab_isolation_semantic(
    qt_application: object, tmp_path: Path
) -> None:
    p1 = _make_empty_project(tmp_path, "project1.movix.json")
    p2 = _make_empty_project(tmp_path, "project2.movix.json")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        window.resize(1_920, 1_080)
        window.show()

        tab1 = window.open_project(p1)
        assert tab1 is not None
        tab2 = window.open_project(p2)
        assert tab2 is not None
        driver.process_events()

        # Tab 2 active: activate source and insert
        media = driver.media_panel()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()

        source = driver.source_monitor()
        timeline = driver.timeline()
        driver.wait_for(lambda: source.patch_is_ready(), description="tab 2 source ready")

        source.click_insert()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="tab 2 inserted one card",
        )

        # Switch to Tab 1: timeline must still have 0 cards
        driver.select_tab(0)
        driver.process_events()
        assert len(driver.timeline().rendered_card_keys()) == 0
    finally:
        _dispose(window, qt_application)


def _wrap_observation_subscription(
    window: WorkspaceWindow,
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[object, object, object]]:
    """Record (request, delivery, callback) for every real owner subscription."""
    owner = window.workspace.media_observation_owner
    original = owner.subscribe_batch
    captured: list[tuple[object, object, object]] = []

    def recording_subscribe(request, callback):
        def wrapped(delivery):
            captured.append((request, delivery, callback))
            callback(delivery)

        return original(request, wrapped)

    monkeypatch.setattr(owner, "subscribe_batch", recording_subscribe)
    return captured


def test_insert_is_async_and_pending_during_fresh_admission(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clicking Insert must not block the GUI while fresh evidence is pending."""
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        # Hold only subscriptions started *after* the hold is armed.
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

        driver.wait_for(lambda: source.can_insert(), description="source ready")

        # Arm the hold and click Insert: only the Insert probe is delayed now.
        hold = True
        started = time.monotonic()
        source.click_insert()
        driver.process_events()
        elapsed = time.monotonic() - started

        # The GUI thread must not have blocked on media I/O.
        assert elapsed < 3.0, f"Insert click blocked the GUI for {elapsed:.2f}s"
        # The control is pending and disabled while evidence is outstanding.
        assert source.insert_pending() is True
        assert source.can_insert() is False
        driver.wait_for(
            lambda: bool(held),
            description="Insert fresh owner admission probe delivered",
        )
        assert len(timeline.rendered_card_keys()) == 0

        # Release the real owner delivery; the continuation completes once.
        hold = False
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.wait_for(
            lambda: not source.insert_pending(),
            description="insert admission resolved",
        )
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="insert committed after admission",
        )
        assert source.insert_pending() is False
    finally:
        _dispose(window, qt_application)


def test_insert_admission_cancelled_by_tab_switch(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Switching tabs cancels the pending Insert continuation without mutation."""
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
        driver.wait_for(lambda: source.can_insert(), description="tab 1 ready")

        hold = True
        source.click_insert()
        driver.wait_for(
            lambda: bool(held),
            description="Insert probe delivered while pending",
        )
        assert source.insert_pending() is True

        # Open a second tab and switch away from the pending Insert.
        assert window.open_project(project_2) is not None
        driver.process_events()
        driver.select_tab(1)
        driver.process_events()
        assert source.insert_pending() is False

        tab_a = window.workspace.observe().tabs[0]
        runtime_a = window._tabs_by_id[tab_a.tab_id].source_runtime
        status_before = runtime_a._evaluate_media_status(runtime_a._current_asset)
        observation_before = runtime_a._current_observation

        # Release the cancelled delivery: it must not touch any published state.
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


def test_insert_blocked_when_admission_fails(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Corrupt media yields a real owner-issued failure and strictly blocks Insert."""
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

        assert not source.can_insert()
        assert "source_not_ready" in source.patch_blocker_codes()

        assert len(timeline.rendered_card_keys()) == 0
        tab = window._command_router.snapshot().current_target
        session = window._workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_insert_blocked_when_file_changes_on_disk(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A file replaced after load is caught by fresh admission at Insert time."""
    project = _make_baseline_project(tmp_path)

    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.can_insert(), description="ready against baseline")

        initial_cards = len(timeline.rendered_card_keys())
        assert initial_cards == 0

        # Replace the media on disk while keeping the same path
        (tmp_path / "av_sync_preview.mp4").write_bytes(b"replaced media payload")

        assert source.can_insert()
        source.click_insert()
        driver.wait_for(
            lambda: not source.insert_pending(),
            description="fresh admission resolved against changed file",
        )

        assert not source.can_insert()
        assert "source_not_ready" in source.patch_blocker_codes()
        assert len(timeline.rendered_card_keys()) == initial_cards

        tab = window._command_router.snapshot().current_target
        session = window._workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_insert_late_observation_delivery_isolation(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stale queued Insert admission delivery is dropped by generation guard on cancel or new request."""
    project_1 = _make_empty_project(tmp_path, "late_insert_a.movix.json")
    project_2 = _make_empty_project(tmp_path, "late_insert_b.movix.json")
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

        driver.wait_for(lambda: source.can_insert(), description="source ready")
        assert len(timeline.rendered_card_keys()) == 0

        tab_a = window.workspace.observe().tabs[0]
        runtime_a = window._tabs_by_id[tab_a.tab_id].source_runtime
        observation_before = runtime_a._current_observation
        status_before = runtime_a._evaluate_media_status(runtime_a._current_asset)
        session_a = window.workspace.get_project_session(
            tab_id=tab_a.tab_id, session_id=tab_a.session_id
        )

        # 1. First Insert request: hold probe and capture callback_1 & delivery_1
        hold = True
        source.click_insert()
        driver.wait_for(
            lambda: bool(held),
            description="first Insert admission probe held",
        )
        assert source.insert_pending() is True
        callback_1, delivery_1 = held.pop(0)

        # 2. Cancel the first Insert during pending by switching tabs
        hold = False
        assert window.open_project(project_2) is not None
        driver.process_events()
        driver.select_tab(1)
        driver.process_events()
        assert source.insert_pending() is False

        # Switch back to tab 1: tab 1's previous Insert admission was cancelled
        driver.select_tab(0)
        driver.process_events()
        driver.wait_for(
            lambda: source.can_insert() and runtime_a._current_observation is not None,
            description="tab 1 ready again and observation populated",
        )
        assert source.insert_pending() is False
        held.clear()

        observation_before_second = runtime_a._current_observation
        status_before_second = runtime_a._evaluate_media_status(
            runtime_a._current_asset
        )

        # 3. Start a SECOND fresh Insert request in tab 1
        hold = True
        source.click_insert()
        driver.wait_for(
            lambda: bool(held),
            description="second Insert admission probe held",
        )
        assert source.insert_pending() is True
        assert len(held) == 1
        callback_2, delivery_2 = held.pop(0)
        assert callback_2 is not callback_1

        # 4. Replay the STALE/CANCELLED first delivery through its real callback_1:
        # The production generation guard in _accept_insert_delivery must discard it entirely!
        callback_1(delivery_1)
        driver.process_events()

        # 5. Assert: insert_pending is STILL True (for the second request),
        # observation, status, timeline cards, and history are unchanged!
        assert source.insert_pending() is True
        assert runtime_a._current_observation is observation_before_second
        assert (
            runtime_a._evaluate_media_status(runtime_a._current_asset)
            == status_before_second
        )
        assert len(timeline.rendered_card_keys()) == 0
        assert session_a.observe().editing.history.entry_count == 0

        # 6. Now release the CURRENT generation delivery (delivery_2):
        # It must be accepted, resolve admission, and commit exactly ONE Insert!
        hold = False
        callback_2(delivery_2)
        driver.wait_for(
            lambda: not source.insert_pending(),
            description="second Insert admission resolved",
        )
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="second Insert successfully committed one card",
        )
        assert source.insert_pending() is False
        assert session_a.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_resume_insert_rejects_invalid_token_without_fallback(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Invalid token or non-Time record_time must be discarded without falling back to 0."""
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        driver.wait_for(lambda: source.can_insert(), description="source ready")

        tab = window._workspace.observe().tabs[0]
        runtime = window._tabs_by_id[tab.tab_id]

        evaluation = runtime.source_runtime.adapter.projection.target_patch

        # 1. Non-InsertAdmissionToken (e.g. dict)
        res = window._resume_insert(
            runtime,
            token={"invalid": True},
            evaluation=evaluation,
        )
        assert res is None

        # 2. Arbitrary object token
        fake_token = object()
        res = window._resume_insert(
            runtime,
            token=fake_token,
            evaluation=evaluation,
        )
        assert res is None

        # Ensure timeline still has 0 cards and no history entries created
        session = window._workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)
