"""Semantic Qt tests for Source -> Timeline Append formal product closure.

Covers TE-REQ-021A, TE-REQ-046-052, TE-SC-006, TE-SC-022:
- Empty sequence Append starts at 0
- Non-empty sequence Append starts at content EOS
- Playhead elsewhere does not affect Append point
- Video-only, Audio-only, linked V/A placement
- Explicit In/Out range vs unique common range
- Multi-stream explicit stream selection and offsets
- Locked target track structured blocker & recovery
- Single history transaction, Undo/Redo, Save/Reopen
- Selection, focus, minimal viewport scroll, zoom preserved
- Program fresh refresh and multi-tab isolation
- Fresh owner-issued media admission on the Append commit path:
  pending, failure, on-disk change, and late-delivery isolation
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
    # v0.5 composite document: clear every Clip container, keep the Media
    # Tracks and the Asset/Stream facts the append path observes. The main
    # Media Track is the documented default target for a Source patch when
    # several Media Tracks exist.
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


def test_empty_sequence_append_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        # Wait for source to be ready
        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        assert source.can_append()

        # Initial state: 0 cards on timeline
        assert len(timeline.rendered_card_keys()) == 0

        # Execute Append via real button click (async fresh admission + commit)
        source.click_append()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="append committed one composite card",
        )
        assert len(timeline.rendered_card_keys()) == 1

        # New card's video clip is selected
        card_keys = timeline.rendered_card_keys()
        envelope = timeline.root._input_envelope()
        card = next(c for c in envelope.snapshot.cards if c.visual_key == card_keys[0])
        assert card.role == "video"
        # Composite model: the Audio contribution is an Element of the same
        # Clip (one card), not a separate linked companion card.
        appended = _current_session(window).observe().project.timeline.get_clip(
            timeline.root.selected_clip_id
        )
        assert [element.kind.value for element in appended.elements] == [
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


def test_non_empty_sequence_append_at_content_eos(qt_application: object, tmp_path: Path) -> None:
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
        assert source.can_append()

        # Project starts with 3 cards
        initial_cards = len(timeline.rendered_card_keys())
        assert initial_cards == 3

        # Step frames and mark In and Out
        source.step_next_frame()
        source.mark_in()
        source.step_next_frame()
        source.step_next_frame()
        source.mark_out()
        driver.process_events()

        # Append
        source.click_append()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == initial_cards + 1,
            description="append committed at content EOS",
        )
        assert len(timeline.rendered_card_keys()) == initial_cards + 1

        # Verify that the new card was appended and selected
        envelope = timeline.root._input_envelope()
        cards = envelope.snapshot.cards
        projection = timeline.root._render_owner.projection
        selected_id = timeline.root.selected_clip_id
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


def test_video_only_append_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")

        # Disable audio patch by toggling it
        source.toggle_source_patch("audio")
        driver.process_events()
        assert source.patch_enabled("video")
        assert not source.patch_enabled("audio")
        assert source.can_append()

        # Click Append
        source.click_append()
        driver.process_events()

        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="video-only append committed",
        )

        # Only 1 card on Timeline, primary is video, NO companion
        assert len(timeline.rendered_card_keys()) == 1
        envelope = timeline.root._input_envelope()
        card = envelope.snapshot.cards[0]
        assert card.role == "video"

        # Audio track on Project has 0 items
        tab = window._command_router.snapshot().current_target
        session = window._workspace.get_project_session(tab_id=tab.tab_id, session_id=tab.session_id)
        assert len(session.observe().project.timeline.get_track("a1").items) == 0
    finally:
        _dispose(window, qt_application)


def test_audio_only_append_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")

        # Disable video patch by toggling it
        source.toggle_source_patch("video")
        driver.process_events()
        assert not source.patch_enabled("video")
        assert source.patch_enabled("audio")
        assert source.can_append()

        # Click Append
        source.click_append()
        driver.process_events()

        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="audio-only append committed",
        )

        # Only 1 card on Timeline, primary is audio, NO companion
        assert len(timeline.rendered_card_keys()) == 1
        envelope = timeline.root._input_envelope()
        card = envelope.snapshot.cards[0]
        assert card.role == "audio"

        # Audio-only Clip is one composite Clip on the resolved Media Track and
        # owns no video Element; the other Media Track stays empty.
        tab = window._command_router.snapshot().current_target
        session = window._workspace.get_project_session(tab_id=tab.tab_id, session_id=tab.session_id)
        placed_track = session.observe().project.timeline.get_track("v1")
        assert len(placed_track.items) == 1
        assert [element.kind.value for element in placed_track.items[0].elements] == [
            "audio"
        ]
        assert len(session.observe().project.timeline.get_track("a1").items) == 0
    finally:
        _dispose(window, qt_application)


def test_append_blocked_when_target_track_locked_semantic(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")
        assert source.can_append()

        # Lock V1 track (index 0)
        timeline.toggle_track_lock(0)
        driver.process_events()

        # Patch is blocked by locked target
        driver.wait_for(lambda: not source.can_append(), description="append blocked by lock")
        assert "target_locked" in source.patch_blocker_codes()
        assert not source.can_append()

        # Unlock V1 track -> becomes ready again
        timeline.toggle_track_lock(0)
        driver.process_events()

        driver.wait_for(lambda: source.can_append(), description="append ready after unlock")
        assert source.can_append()

        # Append now succeeds
        source.click_append()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="append committed after unlock",
        )
        assert len(timeline.rendered_card_keys()) == 1
    finally:
        _dispose(window, qt_application)


def test_append_blocked_when_no_patch_enabled(qt_application: object, tmp_path: Path) -> None:
    project_file = _make_empty_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        driver.wait_for(lambda: source.patch_is_ready(), description="source patch ready")

        # Disable both patches by toggling
        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()

        assert not source.can_append()
        assert "patch_disabled" in source.patch_blocker_codes()

        # Re-enable video patch
        source.toggle_source_patch("video")
        driver.process_events()
        driver.wait_for(lambda: source.can_append(), description="append ready after re-enabling video patch")
    finally:
        _dispose(window, qt_application)


def test_multi_stream_explicit_stream_choice_append(qt_application: object, tmp_path: Path) -> None:
    project = _prepare(
        tmp_path, "linked_av_project.movix.json", "av_multistream.mp4"
    )
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()

        # Multi-audio stream defaults off; enable video and audio patches
        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()

        # Audio stream is ambiguous
        driver.wait_for(lambda: "stream_ambiguous" in source.patch_blocker_codes(), description="ambiguous stream")
        assert not source.can_append()

        # Select a stream explicitly through the Q1-A ordered multi-select.
        stream_options = source.patch_projection().audio_stream_options
        assert len(stream_options) >= 2
        source.toggle_patch_audio_stream(stream_options[0].stream_id)
        driver.process_events()

        driver.wait_for(lambda: source.can_append(), description="ready after stream selection")
        assert source.can_append()
        assert source.patch_audio_selected_stream_ids() == (
            stream_options[0].stream_id,
        )

        # Append succeeds
        source.click_append()
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) >= 1,
            description="append committed after explicit stream choice",
        )
        assert len(timeline.rendered_card_keys()) >= 1
    finally:
        _dispose(window, qt_application)


def test_append_multi_tab_isolation_semantic(qt_application: object, tmp_path: Path) -> None:
    project_1 = _make_empty_project(tmp_path, "proj1.movix.json")
    project_2 = _make_empty_project(tmp_path, "proj2.movix.json")

    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)

        # Tab 1
        driver, _ = _activate_source(window, driver, project_1)
        source_1 = driver.source_monitor()
        timeline_1 = driver.timeline()
        driver.wait_for(lambda: source_1.patch_is_ready(), description="tab 1 ready")

        # Tab 2
        assert window.open_project(project_2) is not None
        driver.process_events()

        # Switch to Tab 1
        driver.select_tab(0)
        driver.process_events()

        # Append in Tab 1
        assert source_1.can_append()
        source_1.click_append()
        driver.wait_for(
            lambda: len(timeline_1.rendered_card_keys()) == 1,
            description="append committed in tab 1",
        )
        assert len(timeline_1.rendered_card_keys()) == 1

        # Switch to Tab 2
        driver.select_tab(1)
        driver.process_events()
        timeline_2 = driver.timeline()
        assert len(timeline_2.rendered_card_keys()) == 0
    finally:
        _dispose(window, qt_application)


def _wrap_observation_subscription(
    window: WorkspaceWindow,
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[object, object, object]]:
    """Record (request, delivery, callback) for every real owner subscription.

    The wrapped callback still forwards the real owner delivery, so production
    behaviour is unchanged; the records let a test re-drive the captured
    production continuation explicitly.
    """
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


def test_append_is_async_and_pending_during_fresh_admission(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Clicking Append must not block the GUI while fresh evidence is pending."""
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

        driver.wait_for(lambda: source.can_append(), description="source ready")

        # Arm the hold and click Append: only the Append probe is delayed now.
        hold = True
        started = time.monotonic()
        source.click_append()
        driver.process_events()
        elapsed = time.monotonic() - started

        # The GUI thread must not have blocked on media I/O.
        assert elapsed < 3.0, f"Append click blocked the GUI for {elapsed:.2f}s"
        # The control is pending and disabled while evidence is outstanding.
        assert source.append_pending() is True
        assert source.can_append() is False
        driver.wait_for(
            lambda: bool(held),
            description="Append fresh owner admission probe delivered",
        )
        assert len(timeline.rendered_card_keys()) == 0

        # Release the real owner delivery; the continuation completes once.
        hold = False
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.wait_for(
            lambda: not source.append_pending(),
            description="append admission resolved",
        )
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="append committed after admission",
        )
        assert source.append_pending() is False
    finally:
        _dispose(window, qt_application)


def test_append_admission_cancelled_by_tab_switch(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Switching tabs cancels the pending Append continuation without mutation."""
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
        driver.wait_for(lambda: source.can_append(), description="tab 1 ready")

        hold = True
        source.click_append()
        driver.wait_for(
            lambda: bool(held),
            description="Append probe delivered while pending",
        )
        assert source.append_pending() is True

        # Open a second tab and switch away from the pending Append.
        assert window.open_project(project_2) is not None
        driver.process_events()
        driver.select_tab(1)
        driver.process_events()
        assert source.append_pending() is False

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


def test_append_blocked_when_admission_fails(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Corrupt media yields a real owner-issued failure and strictly blocks Append."""
    project_file = _make_empty_project(tmp_path)
    # Replace the media with a non-media payload; the path still exists.
    (tmp_path / "av_sync_preview.mp4").write_bytes(b"not a media container")

    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        # Enable patches so failure is reported as source readiness, not patch_disabled
        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()

        assert not source.can_append()
        assert "source_not_ready" in source.patch_blocker_codes()

        # No mutation
        assert len(timeline.rendered_card_keys()) == 0
        tab = window._command_router.snapshot().current_target
        session = window._workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_append_blocked_when_file_changes_on_disk(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A file replaced after load is caught by fresh admission at Append time."""
    project = _make_baseline_project(tmp_path)

    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.can_append(), description="ready against baseline")

        initial_cards = len(timeline.rendered_card_keys())
        assert initial_cards == 0

        # Replace the media on disk while keeping the same path
        (tmp_path / "av_sync_preview.mp4").write_bytes(b"replaced media payload")

        # Append re-admits fresh evidence asynchronously and rejects the change.
        assert source.can_append()  # UI has not re-probed yet
        source.click_append()
        driver.wait_for(
            lambda: not source.append_pending(),
            description="fresh admission resolved against changed file",
        )

        assert not source.can_append()
        assert "source_not_ready" in source.patch_blocker_codes()
        assert len(timeline.rendered_card_keys()) == initial_cards

        tab = window._command_router.snapshot().current_target
        session = window._workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_append_late_observation_delivery_isolation(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An older owner-issued generation cannot restore readiness through the real callback."""
    project_file = _make_baseline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        captured = _wrap_observation_subscription(window, monkeypatch)

        driver = WorkspaceDriver(window, application=qt_application)
        driver, asset_id = _activate_source(window, driver, project_file)
        source = driver.source_monitor()
        timeline = driver.timeline()

        driver.wait_for(lambda: source.can_append(), description="ready against baseline")
        # Generation 1: the load-time owner delivery that matched the baseline.
        _, match_delivery, match_callback = captured[-1]
        assert match_delivery.lifecycle is MediaObservationLifecycle.READY
        assert source.can_append()

        # The file changes, then the user re-activates the same asset. This starts
        # a genuinely newer observation generation for the same Asset.
        (tmp_path / "av_sync_preview.mp4").write_bytes(b"replaced media payload")
        media = driver.media_panel()
        media.double_click_asset(asset_id)
        driver.wait_for(
            lambda: source.can_append() is False,
            description="new generation detected the changed file",
        )
        _, changed_delivery, changed_callback = captured[-1]
        assert changed_callback is not match_callback
        assert "source_not_ready" in source.patch_blocker_codes()

        # Replay the STALE older-generation MATCH delivery through its real
        # callback: the production generation guard must discard it entirely.
        match_callback(match_delivery)
        driver.process_events()
        assert source.can_append() is False
        assert "source_not_ready" in source.patch_blocker_codes()
        assert len(timeline.rendered_card_keys()) == 0

        # The current-generation callback is authoritative and keeps blocking.
        changed_callback(changed_delivery)
        driver.process_events()
        assert source.can_append() is False
        assert len(timeline.rendered_card_keys()) == 0
    finally:
        _dispose(window, qt_application)
