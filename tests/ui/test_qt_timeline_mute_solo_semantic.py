"""Semantic Qt tests for persistent Clip mute / Track mute / Track solo.

Drives the real Widgets shell, the unique Qt Quick Timeline adapter and the
unique ``WorkspaceCommandRouter`` through real pointer input: the track action
menu toggles Track mute/solo, the Product > Edit action toggles Audio Clip
mute, the header indicators reflect the persisted and derived solo-filtered
state, and locked targets stay atomic and side-effect free.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA = "av_sync_preview.mp4"


def _seconds(value: int) -> dict[str, int]:
    return {"value": value, "timescale": 1}


def _media_item(
    clip_id: str,
    stream_id: str,
    *,
    source_start: int,
    duration: int,
    timeline_start: int,
) -> dict[str, object]:
    return {
        "type": "media",
        "id": clip_id,
        "name": "",
        "asset_id": "sync-asset",
        "stream_id": stream_id,
        "source_range": {
            "start": _seconds(source_start),
            "duration": _seconds(duration),
        },
        "timeline_range": {
            "start": _seconds(timeline_start),
            "duration": _seconds(duration),
        },
        "conform": "none",
        "muted": False,
        "metadata": {},
    }


def _audio_track(track_id: str, name: str, items: list[dict[str, object]]) -> dict:
    return {
        "id": track_id,
        "name": name,
        "kind": "audio",
        "locked": False,
        "sync_locked": True,
        "muted": False,
        "soloed": False,
        "metadata": {},
        "items": items,
    }


def _write_project(path: Path, *, empty_solo_track: bool = False) -> Path:
    shutil.copy2((_FIXTURES / _MEDIA).resolve(), path.parent / _MEDIA)
    data = json.loads(
        (_FIXTURES / "av_sync_preview_project.movix.json").read_text(
            encoding="utf-8"
        )
    )
    tracks = data["timeline"]["tracks"]
    tracks[0]["items"] = [
        _media_item(
            "clip-v1",
            "video-stream-0",
            source_start=1,
            duration=2,
            timeline_start=1,
        )
    ]
    tracks[1]["items"] = [
        _media_item(
            "clip-a1",
            "audio-stream-1",
            source_start=1,
            duration=2,
            timeline_start=1,
        )
    ]
    tracks.append(
        _audio_track(
            "a2",
            "A2",
            [
                _media_item(
                    "clip-a2",
                    "audio-stream-1",
                    source_start=1,
                    duration=2,
                    timeline_start=1,
                )
            ],
        )
    )
    if empty_solo_track:
        tracks.append(_audio_track("a3", "A3", []))
    data["timeline"]["av_clip_links"] = []
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _open(
    window: object,
    application: object,
    path: Path,
    *,
    min_tracks: int = 3,
):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= min_tracks,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    return workspace, timeline, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _track_index(timeline, track_id: str) -> int:
    return timeline.track_index(track_id)


def _assert_row_rects_do_not_overlap(
    geometry: dict[str, tuple[float, float, float, float, bool]],
    keys: tuple[str, ...],
) -> None:
    visible = [
        (key, geometry[key])
        for key in keys
        if key in geometry and geometry[key][4]
    ]
    for outer in range(len(visible)):
        for inner in range(outer + 1, len(visible)):
            key_a, (ax, ay, aw, ah, _) = visible[outer]
            key_b, (bx, by, bw, bh, _) = visible[inner]
            vertical_overlap = ay < by + bh and by < ay + ah
            if vertical_overlap:
                assert ax + aw <= bx or bx + bw <= ax, (
                    f"{key_a} and {key_b} overlap: "
                    f"({ax},{ay},{aw},{ah}) vs ({bx},{by},{bw},{bh})"
                )


def _assert_header_items_are_bounded_and_disjoint(
    timeline,
    index: int,
) -> dict[str, tuple[float, float, float, float, bool]]:
    from PySide6.QtCore import QMetaObject, Qt

    geometry = timeline.track_header_indicator_geometry(index)
    header = timeline._track_header(index)
    header_width = float(header.width())
    header_height = float(header.height())
    keys = (
        "label",
        "mute",
        "solo",
        "filtered",
        "menu",
        "companionMute",
        "companionSolo",
    )
    visible = [
        (key, geometry[key])
        for key in keys
        if key in geometry and geometry[key][4]
    ]
    assert ("label", geometry["label"]) in visible
    assert ("menu", geometry["menu"]) in visible
    for key, (x, y, width, height, _) in visible:
        assert x >= 0.0, f"{key} starts outside the header: {x}"
        assert y >= 0.0, f"{key} starts above the header: {y}"
        assert x + width <= header_width, (
            f"{key} exceeds header width: {x + width} > {header_width}"
        )
        assert y + height <= header_height, (
            f"{key} exceeds header height: {y + height} > {header_height}"
        )
    _assert_row_rects_do_not_overlap(geometry, keys)
    return geometry


def _close_track_menu(timeline) -> None:
    from PySide6.QtCore import QMetaObject, Qt

    QMetaObject.invokeMethod(
        timeline.qml_root,
        "closeTrackActionMenu",
        Qt.ConnectionType.DirectConnection,
    )
    timeline.process_events()


def test_audio_track_indicators_do_not_overlap_the_menu_or_title(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _write_project(tmp_path / "indicators.movix"),
        )
        a1 = _track_index(timeline, "a1")
        a2 = _track_index(timeline, "a2")

        # Combination 1: the same Audio track is both muted and soloed.
        timeline.toggle_track_mute(a1)
        timeline.toggle_track_solo(a1)
        geometry = _assert_header_items_are_bounded_and_disjoint(timeline, a1)
        assert geometry["mute"][4] is True
        assert geometry["solo"][4] is True
        assert "filtered" not in geometry or geometry["filtered"][4] is False

        # The menu button stays clickable after the layout change.
        timeline._open_track_menu(a1)
        assert timeline.qml_root.property("trackActionMenuKey") != ""
        _close_track_menu(timeline)

        # Combination 2: another Audio track is soloed, so this one is filtered.
        timeline.toggle_track_solo(a1)
        timeline.toggle_track_solo(a2)
        geometry = _assert_header_items_are_bounded_and_disjoint(timeline, a1)
        assert geometry["mute"][4] is True
        assert geometry["filtered"][4] is True
        assert geometry["solo"][4] is False

        a2_geometry = _assert_header_items_are_bounded_and_disjoint(timeline, a2)
        assert a2_geometry["solo"][4] is True
        assert a2_geometry["mute"][4] is False

        timeline._open_track_menu(a1)
        assert timeline.qml_root.property("trackActionMenuKey") != ""
        _close_track_menu(timeline)
    finally:
        _dispose(window, qt_application)


def test_track_mute_and_solo_toggle_with_indicators_and_history(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _write_project(tmp_path / "mix.movix"),
        )
        a1 = _track_index(timeline, "a1")
        a2 = _track_index(timeline, "a2")
        before_revision = session.observe().state.project_revision

        timeline.toggle_track_mute(a1)
        assert timeline.track_mute_active(a1) is True
        assert timeline.track_mute_indicator_visible(a1) is True
        after_mute = session.observe()
        assert after_mute.project.timeline.get_track("a1").muted is True
        assert after_mute.state.project_revision == before_revision + 1
        assert after_mute.editing.history.entry_count == 1

        timeline.toggle_track_solo(a2)
        assert timeline.track_solo_active(a2) is True
        assert timeline.track_solo_indicator_visible(a2) is True
        assert timeline.track_audio_solo_filtered(a1) is True
        after_solo = session.observe()
        assert after_solo.project.timeline.get_track("a2").soloed is True
        assert after_solo.editing.history.entry_count == 2

        timeline.click_undo()
        assert timeline.track_solo_active(a2) is False
        assert session.observe().project.timeline.get_track("a1").muted is True
        timeline.click_undo()
        assert timeline.track_mute_active(a1) is False
        assert session.observe().state.is_dirty is False
        timeline.click_redo()
        assert timeline.track_mute_active(a1) is True
    finally:
        _dispose(window, qt_application)


def test_empty_audio_track_solo_filters_other_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _write_project(
                tmp_path / "empty.movix",
                empty_solo_track=True,
            ),
        )
        a1 = _track_index(timeline, "a1")
        empty = _track_index(timeline, "a3")

        timeline.toggle_track_solo(empty)
        assert timeline.track_solo_active(empty) is True
        assert timeline.track_audio_solo_filtered(a1) is True
        assert session.observe().project.timeline.get_track("a3").soloed is True
        assert timeline.track_count() >= 4
    finally:
        _dispose(window, qt_application)


def test_clip_mute_via_product_edit_menu(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _write_project(tmp_path / "clip_mute.movix"),
        )
        timeline.click_clip("clip-a1")
        assert timeline.card_muted("clip-a1") is False

        timeline.toggle_clip_mute()
        assert timeline.card_muted("clip-a1") is True
        after = session.observe()
        assert after.project.timeline.get_item("clip-a1").muted is True
        assert after.project.timeline.get_item("clip-a2").muted is False
        assert after.editing.history.entry_count == 1
        assert after.state.project_revision >= 1

        timeline.click_undo()
        assert timeline.card_muted("clip-a1") is False
        assert session.observe().state.is_dirty is False
    finally:
        _dispose(window, qt_application)


def test_locked_track_rejects_mute_and_solo_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window,
            qt_application,
            _write_project(tmp_path / "locked.movix"),
        )
        a1 = _track_index(timeline, "a1")
        timeline.toggle_track_lock(a1)
        before = session.observe()
        assert before.project.timeline.get_track("a1").locked is True

        timeline.toggle_track_mute(a1)
        after_mute = session.observe()
        assert after_mute.project.timeline.get_track("a1").muted is False
        assert after_mute.state.project_revision == before.state.project_revision
        assert after_mute.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert after_mute.semantic_snapshot == before.semantic_snapshot

        timeline.toggle_track_solo(a1)
        after_solo = session.observe()
        assert after_solo.project.timeline.get_track("a1").soloed is False
        assert after_solo.state.project_revision == before.state.project_revision
        assert after_solo.semantic_snapshot == before.semantic_snapshot
    finally:
        _dispose(window, qt_application)


def test_multi_companion_audio_mute_targets_the_real_member(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    # Two companion audio tracks hosted by one video lane.
    source = _write_project(tmp_path / "companions.movix")
    data = json.loads(source.read_text(encoding="utf-8"))
    tracks = data["timeline"]["tracks"]
    # Two linked video clips host two separate companion audio tracks on the
    # same video lane, so companion targeting cannot default to the first one.
    tracks[0]["items"] = [
        _media_item(
            "clip-v1",
            "video-stream-0",
            source_start=1,
            duration=2,
            timeline_start=1,
        ),
        _media_item(
            "clip-v2",
            "video-stream-0",
            source_start=5,
            duration=2,
            timeline_start=5,
        ),
    ]
    tracks[1]["items"] = [
        _media_item(
            "clip-a1",
            "audio-stream-1",
            source_start=1,
            duration=2,
            timeline_start=1,
        )
    ]
    tracks[2]["items"] = [
        _media_item(
            "clip-a2",
            "audio-stream-1",
            source_start=5,
            duration=2,
            timeline_start=5,
        )
    ]
    data["timeline"]["av_clip_links"] = [
        {"id": "link-1", "video_clip_id": "clip-v1", "audio_clip_id": "clip-a1"},
        {"id": "link-2", "video_clip_id": "clip-v2", "audio_clip_id": "clip-a2"},
    ]
    source.write_text(json.dumps(data), encoding="utf-8")

    window = WorkspaceWindow()
    try:
        workspace, timeline, session = _open(
            window, qt_application, source, min_tracks=1
        )
        # Only the V1 video lane remains visible; both audio tracks are hidden
        # companions addressed by their exact visual key.
        assert timeline.visible_track_count() == 1
        timeline.toggle_track_audio_mute(
            _track_index(timeline, "v1"),
            companion_index=1,
        )
        assert timeline.track_audio_mute_active(
            _track_index(timeline, "v1"),
            companion_index=1,
        ) is True
        assert timeline.track_audio_mute_active(
            _track_index(timeline, "v1"),
            companion_index=0,
        ) is False
        project = session.observe().project
        assert project.timeline.get_track("a2").muted is True
        assert project.timeline.get_track("a1").muted is False

        # A different companion's solo must surface the derived filtered state
        # for the real member through the reachable track menu.
        timeline.toggle_track_audio_solo(
            _track_index(timeline, "v1"),
            companion_index=0,
        )
        assert timeline.track_audio_solo_filtered_state(
            _track_index(timeline, "v1"),
            companion_index=1,
        ) is True
        assert timeline.track_audio_solo_filtered_state(
            _track_index(timeline, "v1"),
            companion_index=0,
        ) is False
        assert timeline.track_menu_audio_filtered_present(
            _track_index(timeline, "v1"),
            companion_index=1,
        ) is True
        project = session.observe().project
        assert project.timeline.get_track("a1").soloed is True
        assert project.timeline.get_track("a2").muted is True
    finally:
        _dispose(window, qt_application)
