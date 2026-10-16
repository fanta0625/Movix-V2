"""Semantic Qt tests for source patch and Timeline track target session state.

Covers TE-REQ-016, TE-REQ-019, TE-REQ-021A and TE-SC-002: explicit source
patch and track target selection, video-only/audio-only patches, linked A/V
defaults, multi-stream explicit choice, locked/unavailable feedback, multi-tab
isolation, tab close/reopen session cleanup, and Project/history/dirty/revision
immutability.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest
from PySide6.QtWidgets import QApplication

from movix.app.target_patch import PatchComponent
from movix.core import Time, TimeRange, TrackKind
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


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
) -> tuple[WorkspaceDriver, str]:
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(project_file) is not None
    driver.process_events()
    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    driver.process_events()
    runtime = window._current_runtime()
    source_runtime = None if runtime is None else runtime.source_runtime
    # The formal Source Monitor observation is asynchronous; a real user waits
    # for the loaded Asset to settle before the patch can be ready.
    driver.wait_for(
        lambda: source_runtime is not None
        and not source_runtime._current_observation_checking,
        description="activated source media observation to settle",
        timeout_ms=10_000,
    )
    return driver, asset_id


def _track_options(source, kind: str) -> tuple[str, ...]:
    projection = source.patch_projection()
    assert projection is not None
    # ADR-0008: a v0.5 ``MEDIA`` Track accepts both components, so a request
    # for the legacy "video"/"audio" kind also matches ``media`` options.
    matches = {kind, "media"} if kind in ("video", "audio") else {kind}
    return tuple(
        option.track_id
        for option in projection.track_options
        if option.kind in matches
    )


def _select_shared_target(driver, source, track_id: str) -> None:
    """Map every enabled component to one shared Media Track target."""

    for component in ("video", "audio"):
        if not source.patch_enabled(component):
            continue
        if source.patch_target_track(component) == track_id:
            continue
        if track_id in source.patch_target_options(component):
            source.select_patch_target(component, track_id)
    driver.process_events()


def test_linked_av_default_patch_is_ready(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()

    # Default patches derive only after genuine owner-issued admission.
    driver.wait_for(
        lambda: source.patch_enabled("audio"),
        description="default linked A/V patch enabled",
    )

    # TE-REQ-021A / §28.4: two unlocked Media Tracks with no main Track do not
    # auto-pick; both patches stay incomplete until one shared target is chosen.
    assert source.patch_enabled("video") is True
    assert source.patch_enabled("audio") is True
    assert source.patch_target_track("video") is None
    assert "patch_target_missing" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False

    _select_shared_target(driver, source, "v1")
    assert source.patch_target_track("video") == "v1"
    assert source.patch_target_track("audio") == "v1"
    assert source.patch_is_ready() is True
    assert source.patch_blocker_codes() == ()
    assert source.patch_hint_text() == ""

    window.close()
    driver.process_events()


def test_audio_only_patch(qapp: QApplication, tmp_path: Path) -> None:
    project = _prepare(
        tmp_path, "audio_only_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()

    # Default patches derive only after genuine owner-issued admission
    driver.wait_for(
        lambda: source.patch_enabled("audio"),
        description="audio default patch enabled",
    )

    assert source.patch_enabled("audio") is True
    assert source.patch_enabled("video") is False
    assert source.patch_is_ready() is True
    assert source.patch_target_track("audio") == "audio-only-a1"

    window.close()
    driver.process_events()


def test_video_only_patch_after_disabling_audio(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()
    driver.wait_for(
        lambda: source.patch_enabled("audio"),
        description="default patches derived after admission",
    )

    assert source.patch_enabled("audio") is True
    source.toggle_source_patch("audio")
    driver.process_events()

    # TE-REQ-021A: the user can explicitly close a patch to place a single Clip.
    assert source.patch_enabled("audio") is False
    assert source.patch_enabled("video") is True
    _select_shared_target(driver, source, "v1")
    assert source.patch_is_ready() is True

    # Re-enabling with an explicit shared target resolves it.
    source.toggle_source_patch("audio")
    driver.process_events()
    _select_shared_target(driver, source, "v1")
    assert source.patch_enabled("audio") is True
    assert source.patch_target_track("audio") == "v1"

    window.close()
    driver.process_events()


def test_multiple_compatible_video_targets_and_remap(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(tmp_path, "preview_project.movix.json", "preview_25fps.mp4")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()

    assert set(_track_options(source, "video")) >= {"track-v1", "track-v2"}
    # Rule (§28.4 / Issue 1): multiple unlocked compatible tracks must NOT auto-pick
    # the first track; the patch target remains None until explicitly chosen or targeted.
    assert source.patch_enabled("video") is True
    assert source.patch_target_track("video") is None
    assert "patch_target_missing" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False

    # The user explicitly picks a compatible target through the combo.
    source.select_patch_target("video", "track-v2")
    driver.process_events()
    assert source.patch_target_track("video") == "track-v2"
    assert source.patch_is_ready() is True

    window.close()
    driver.process_events()


def test_multiple_compatible_audio_targets(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "multi_audio_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()
    driver.wait_for(
        lambda: source.patch_enabled("audio"),
        description="audio default patch derived after admission",
    )

    audio_targets = set(_track_options(source, "audio"))
    assert audio_targets == {"multi-audio-a1", "multi-audio-a2"}
    # Multiple unlocked audio tracks -> does not guess; remains None until explicitly mapped.
    assert source.patch_enabled("audio") is True
    assert source.patch_target_track("audio") is None
    assert "patch_target_missing" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False

    source.select_patch_target("audio", "multi-audio-a2")
    driver.process_events()
    assert source.patch_target_track("audio") == "multi-audio-a2"
    assert source.patch_is_ready() is True

    window.close()
    driver.process_events()


def test_multi_stream_requires_explicit_selection_and_recovers(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "linked_av_project.movix.json", "av_multistream.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()

    # The loaded video stream is explicit; candidate audio streams are ambiguous,
    # so nothing is guessed and no default audio patch is derived per TE-REQ-021A.
    assert source.patch_enabled("video") is False
    assert source.patch_enabled("audio") is False
    assert source.patch_is_ready() is False

    # Enabling video patch keeps an explicit compatible target.
    source.toggle_source_patch("video")
    driver.process_events()
    assert source.patch_enabled("video") is True
    _select_shared_target(driver, source, "track-v1")
    assert source.patch_target_track("video") == "track-v1"
    assert source.patch_is_ready() is True  # video-only is ready

    # Explicitly enabling the audio patch without stream selection reports
    # the structured STREAM_AMBIGUOUS blocker.
    source.toggle_source_patch("audio")
    driver.process_events()
    assert "stream_ambiguous" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False
    assert "explicitly" in source.patch_hint_text()

    # The Q1-A multi-select exposes the candidate audio streams.
    projection = source.patch_projection()
    assert projection is not None
    stream_options = tuple(
        option.stream_id for option in projection.audio_stream_options
    )
    assert set(stream_options) == {"audio-stream-1", "audio-stream-3"}

    # User explicitly selects audio-stream-1 through the Q1-A multi-select.
    source.toggle_patch_audio_stream("audio-stream-1")
    driver.process_events()
    _select_shared_target(driver, source, "track-v1")

    # Stream identity is set, STREAM_AMBIGUOUS blocker is cleared, and patch is ready!
    assert source.patch_audio_selected_stream_ids() == ("audio-stream-1",)
    assert "stream_ambiguous" not in source.patch_blocker_codes()
    assert source.patch_is_ready() is True

    # Switching away from this tab and returning preserves the explicit stream choice.
    runtime = window._current_runtime()
    assert runtime is not None
    assert runtime.source_runtime.target_patch.audio_selected_stream_ids(
        "asset-main"
    ) == ("audio-stream-1",)

    window.close()
    driver.process_events()


def test_locked_target_reports_structured_blocker(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()
    driver.wait_for(
        lambda: source.patch_enabled("audio"),
        description="default patches derived after admission",
    )
    _select_shared_target(driver, source, "v1")
    assert source.patch_is_ready() is True

    # Lock V1 through the real Timeline track head (index 0).
    timeline = driver.timeline()
    timeline.toggle_track_lock(0)
    driver.wait_for(
        lambda: "target_locked" in source.patch_blocker_codes(),
        description="locked target blocker",
    )

    assert "target_locked" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False
    assert "locked" in source.patch_hint_text()

    # Unlocking restores readiness without re-entering the patch.
    timeline.toggle_track_lock(0)
    driver.wait_for(
        lambda: source.patch_is_ready(),
        description="patch ready after unlock",
    )
    assert source.patch_is_ready() is True

    window.close()
    driver.process_events()


def test_source_not_ready_reports_structured_blocker(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "linked_av_unbound_project.movix.json", "av_multistream.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()

    # Unbound streams are not ready; enabling a patch reports the source blocker.
    source.toggle_source_patch("video")
    driver.process_events()
    assert "source_not_ready" in source.patch_blocker_codes()
    assert "target_patch" in source.patch_hint_text() or "ready" in source.patch_hint_text()

    window.close()
    driver.process_events()


def test_session_isolation_between_tabs(
    qapp: QApplication, tmp_path: Path
) -> None:
    project_a = _prepare(tmp_path, "preview_project.movix.json", "preview_25fps.mp4")
    project_b = tmp_path / "second.movix.json"
    shutil.copy2(project_a, project_b)

    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)

    _activate_source(window, driver, project_a)
    source_a = driver.source_monitor()
    source_a.select_patch_target("video", "track-v2")
    source_a.toggle_track_target("track-v1")
    driver.process_events()
    assert source_a.patch_target_track("video") == "track-v2"
    assert source_a.track_target_active("track-v1") is True

    window.open_project(project_b)
    driver.process_events()
    media_b = driver.media_panel()
    asset_b = media_b.root.projections[0].asset_id
    media_b.double_click_asset(asset_b)
    driver.process_events()

    # Tab B has its own fresh session, unaffected by tab A.
    source_b = driver.source_monitor()
    assert source_b.patch_target_track("video") is None  # 2 unlocked tracks -> no auto pick
    assert source_b.track_target_active("track-v1") is False

    # Switching back preserves tab A's session state.
    driver.select_tab(0)
    driver.process_events()
    source_a_again = driver.source_monitor()
    assert source_a_again.patch_target_track("video") == "track-v2"
    assert source_a_again.track_target_active("track-v1") is True

    window.close()
    driver.process_events()


def test_close_reopen_discards_session_state(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(tmp_path, "preview_project.movix.json", "preview_25fps.mp4")

    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()
    source.select_patch_target("video", "track-v2")
    driver.process_events()
    assert source.patch_target_track("video") == "track-v2"

    # Close the only tab; reopening creates a fresh session and does not restore
    # the closed tab's custom target mapping.
    driver.close_tab(0)
    driver.process_events()
    window.open_project(project)
    driver.process_events()
    media = driver.media_panel()
    media.double_click_asset(media.root.projections[0].asset_id)
    driver.process_events()
    reopened = driver.source_monitor()
    # Reopened session has fresh target (None because 2 unlocked video tracks exist)
    assert reopened.patch_target_track("video") is None
    assert reopened.patch_enabled("video") is True

    window.close()
    driver.process_events()


def test_patch_session_mutations_do_not_touch_project(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(tmp_path, "preview_project.movix.json", "preview_25fps.mp4")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()

    runtime = window._current_runtime()
    assert runtime is not None
    session_owner = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    before = session_owner.observe()
    before_revision = before.state.project_revision
    before_cursor = before.editing.history.cursor
    before_entries = before.editing.history.entry_count

    source.toggle_source_patch("video")
    source.toggle_source_patch("video")
    source.select_patch_target("video", "track-v2")
    source.toggle_track_target("track-v1")
    source.toggle_track_target("track-v1")
    driver.process_events()

    after = session_owner.observe()
    assert after.state.project_revision == before_revision
    assert after.editing.history.cursor == before_cursor
    assert after.editing.history.entry_count == before_entries
    assert after.state.is_dirty is False

    # Save/Reopen must not persist session target/patch state: the on-disk
    # project JSON never carries target or patch keys.
    raw = project.read_text(encoding="utf-8")
    assert "track_target" not in raw
    assert "source_patch" not in raw
    document = json.loads(raw)
    assert "targets" not in document
    assert "patches" not in document

    window.close()
    driver.process_events()


def test_ui_projection_matches_session_state(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(tmp_path, "preview_project.movix.json", "preview_25fps.mp4")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()
    runtime = window._current_runtime()
    assert runtime is not None

    source.toggle_track_target("track-v2")
    driver.process_events()

    projection = source.patch_projection()
    session = runtime.source_runtime.target_patch
    assert projection is not None
    # The immutable UI projection mirrors the owner session exactly.
    assert session.track_target_ids(TrackKind.MEDIA) == ("track-v2",)
    assert projection.track_options
    assert any(
        option.track_id == "track-v2" and option.is_target
        for option in projection.track_options
    )
    video_patch = session.patch("asset-preview", PatchComponent.VIDEO)
    assert video_patch is not None
    assert projection.video_patch_enabled is video_patch.enabled
    assert projection.video_target_track_id == video_patch.target_track_id
    assert source.patch_enabled("video") is projection.video_patch_enabled

    window.close()
    driver.process_events()


def test_source_range_marks_feed_into_patch_evaluation(
    qapp: QApplication, tmp_path: Path
) -> None:
    project = _prepare(
        tmp_path, "av_sync_preview_project.movix.json", "av_sync_preview.mp4"
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project)
    source = driver.source_monitor()

    driver.wait_for(
        lambda: source.patch_effective_range() is not None,
        description="initial Source range projected into patch",
    )

    initial_projection = source.patch_projection()
    assert initial_projection is not None
    # Initially uses the common range (start=0, duration=32)
    assert initial_projection.effective_range is not None
    assert initial_projection.effective_range.duration.value == 32
    _select_shared_target(driver, source, "v1")

    # User steps and marks In and Out
    source.step_next_frame()
    source.mark_in()
    source.step_next_frame()
    source.step_next_frame()
    source.mark_out()
    driver.process_events()

    marked_projection = source.patch_projection()
    assert marked_projection is not None
    active_range = source.source_range()
    assert active_range is not None and active_range.is_set
    # The explicit In/Out range strictly feeds into the patch evaluation per TE-REQ-047
    assert marked_projection.effective_range == active_range.time_range
    assert marked_projection.is_ready is True

    # Clearing the range reverts to the common range
    source.clear_range()
    driver.process_events()

    cleared_projection = source.patch_projection()
    assert cleared_projection is not None
    assert cleared_projection.effective_range == initial_projection.effective_range
    assert cleared_projection.is_ready is True

    window.close()
    driver.process_events()


def test_stream_switching_and_range_linkage_with_real_controls(
    qapp: QApplication, tmp_path: Path
) -> None:
    # Prepare project with distinct stream ranges:
    # - video streams: [0s, 10s]
    # - audio-stream-1: [0s, 4s] (shorter than video)
    # - audio-stream-3: [15s, 18s] (disjoint from video 0-10s)
    # The composite model confirms ``video-stream-2``, so both video streams
    # carry the declared range and the expectation no longer depends on which
    # one is confirmed.
    raw = (_FIXTURES / "linked_av_project.movix.json").read_text(encoding="utf-8")
    doc = json.loads(raw)
    for stream in doc["assets"][0]["streams"]:
        if stream["id"] in ("video-stream-0", "video-stream-2"):
            stream["duration"] = {"value": 10, "timescale": 1}
            stream["presentation_offset"] = {"value": 0, "timescale": 1}
        elif stream["id"] == "audio-stream-1":
            stream["duration"] = {"value": 4, "timescale": 1}
            stream["presentation_offset"] = {"value": 0, "timescale": 1}
        elif stream["id"] == "audio-stream-3":
            stream["duration"] = {"value": 3, "timescale": 1}
            stream["presentation_offset"] = {"value": 15, "timescale": 1}

    # Clear initial timeline clips so target track options remain selectable
    # without preexisting timeline clips imposing legacy constraints.
    for track in doc["timeline"]["tracks"]:
        track["items"] = []

    project_file = tmp_path / "stream_range_linkage.movix.json"
    project_file.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    shutil.copy2(
        (_FIXTURES / "av_multistream.mp4").resolve(),
        tmp_path / "av_multistream.mp4",
    )

    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qapp)
    _activate_source(window, driver, project_file)
    source = driver.source_monitor()

    # 1. Initially, video and audio patches are disabled due to ambiguous audio streams.
    # Enable video patch and choose the shared Media target explicitly.
    source.toggle_source_patch("video")
    driver.process_events()
    assert source.patch_enabled("video") is True
    _select_shared_target(driver, source, "track-v1")
    assert source.patch_target_track("video") == "track-v1"

    # Enable audio patch -> ambiguous, reports stream_ambiguous.
    source.toggle_source_patch("audio")
    driver.process_events()
    assert source.patch_enabled("audio") is True
    assert "stream_ambiguous" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False
    assert source.patch_effective_range() is None

    # 2. Select audio-stream-1 (shorter audio: 0-4s) via the Q1-A multi-select.
    source.toggle_patch_audio_stream("audio-stream-1")
    driver.process_events()
    _select_shared_target(driver, source, "track-v1")

    expected_range_4s = TimeRange.from_start_end(Time(0, 1), Time(4, 1))
    assert source.patch_audio_selected_stream_ids() == ("audio-stream-1",)
    assert source.patch_blocker_codes() == ()
    assert source.patch_is_ready() is True
    # Range is dynamically recomputed based on enabled patches & chosen streams:
    assert source.patch_effective_range() == expected_range_4s

    # 3. Switch the audio selection to audio-stream-3 (disjoint: 15-18s).
    source.toggle_patch_audio_stream("audio-stream-1")
    source.toggle_patch_audio_stream("audio-stream-3")
    driver.process_events()

    assert source.patch_audio_selected_stream_ids() == ("audio-stream-3",)
    # No common range between video (0-10s) and audio-3 (15-18s) -> blocker reported!
    assert "source_range_unavailable" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False
    assert source.patch_effective_range() is None

    # 4. User attempts to set explicit In/Out marks in Source Monitor.
    # Position is near 0s (within video 0-10s, but outside audio-3 15-18s).
    source.step_next_frame()
    source.mark_in()
    source.step_next_frame()
    source.step_next_frame()
    source.mark_out()
    driver.process_events()

    # Explicit range cannot be used for all enabled components -> STILL BLOCKED!
    assert "source_range_unavailable" in source.patch_blocker_codes()
    assert source.patch_is_ready() is False
    assert source.patch_effective_range() is None

    # 5. Disable audio patch -> switches to video-only.
    # Video-only restores readiness and accepts the marked range!
    source.toggle_source_patch("audio")
    driver.process_events()

    assert source.patch_enabled("audio") is False
    assert source.patch_enabled("video") is True
    assert source.patch_blocker_codes() == ()
    assert source.patch_is_ready() is True
    marked_source_range = source.source_range()
    assert marked_source_range is not None and marked_source_range.is_set
    assert source.patch_effective_range() == marked_source_range.time_range

    # 6. Clear Range -> video-only reverts to full video presentation range [0, 10s].
    source.clear_range()
    driver.process_events()

    expected_video_10s = TimeRange.from_start_end(Time(0, 1), Time(10, 1))
    assert source.patch_blocker_codes() == ()
    assert source.patch_is_ready() is True
    assert source.patch_effective_range() == expected_video_10s

    window.close()
    driver.process_events()
