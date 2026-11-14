"""Real-control Qt proof of the composite Media Panel -> Timeline drop loop.

ADR-0008: a v0.5 project stores one ``MEDIA`` Track per composite Clip. This
suite drives the formal ``WorkspaceWindow`` from a real Media Panel card press
across the Widgets/Qt Quick boundary onto the Timeline, and asserts the ghost,
the committed Clip, the Track set, history and Save/Reopen all agree with the
single app placement plan.

Scenarios (``TE-REQ-046``-``TE-REQ-052A``, ``TE-REQ-115``-``TE-REQ-119``,
``TE-SC-043``):
- drop into an empty Timeline: one Media Track, one composite Clip at zero;
- drop onto an existing Media Track at an exact pointer time;
- drop outside every lane: one new Media Track at the exact pointer time;
- locked / collision / invalid target leave zero side effect;
- repeat placement keeps Clip and Element identity distinct;
- one Track+Clip transaction, Undo/Redo, Save/Reopen.
"""

from __future__ import annotations

from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
from typing import Any

import pytest

from movix.core import (
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TrackKind,
)
from movix.core._project_codec import project_from_bytes

pytest.importorskip("PySide6")

from movix.ui.qt import WorkspaceWindow  # noqa: E402

from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_FIXTURE_PROJECT = "av_sync_preview_project.movix.json"
_FIXTURE_MEDIA = "av_sync_preview.mp4"


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _application() -> Any:
    from PySide6.QtWidgets import QApplication

    return QApplication.instance()


def _load() -> dict[str, Any]:
    with open(_FIXTURES / _FIXTURE_PROJECT, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _write(data: dict[str, Any], path: Path) -> Path:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    shutil.copy2((_FIXTURES / _FIXTURE_MEDIA).resolve(), path.parent / _FIXTURE_MEDIA)
    return path


def _empty_timeline_project(tmp_path: Path, name: str) -> Path:
    data = _load()
    data["timeline"]["tracks"] = []
    data["sequence"]["main_media_track_id"] = None
    return _write(data, tmp_path / name)


def _media_track_project(
    tmp_path: Path,
    name: str,
    *,
    tracks: tuple[dict[str, Any], ...],
    main_track_id: str | None = None,
) -> Path:
    data = _load()
    data["timeline"]["tracks"] = [dict(track) for track in tracks]
    data["sequence"]["main_media_track_id"] = main_track_id
    return _write(data, tmp_path / name)


def _empty_media_track(
    track_id: str = "m1",
    name: str = "M1",
    *,
    locked: bool = False,
) -> dict[str, Any]:
    return {
        "id": track_id,
        "name": name,
        "kind": "media",
        "locked": locked,
        "sync_locked": True,
        "muted": False,
        "soloed": False,
        "audio_level_db": {"numerator": 0, "denominator": 1},
        "metadata": {},
        "items": [],
        "caption": None,
        "graphics": None,
    }


def _media_track_with_clips(
    tmp_path: Path,
    name: str,
    clips: tuple[tuple[int, int], ...],
    *,
    track_id: str = "m1",
    locked: bool = False,
    main: bool = False,
) -> Path:
    """One Media Track holding composite Clips built from the fixture template."""

    data = _load()
    template = data["timeline"]["tracks"][0]["items"][0]
    built = []
    for index, (start_seconds, duration_seconds) in enumerate(clips):
        clip = json.loads(json.dumps(template))
        clip["id"] = f"{track_id}-clip-{index}"
        clip["name"] = clip["id"]
        for element in clip["elements"]:
            element["id"] = f"{clip['id']}-{element['kind']}"
        clip["primary_element_id"] = clip["elements"][0]["id"]
        clip["timeline_range"] = {
            "start": {"value": int(start_seconds) * 25, "timescale": 25},
            "duration": {"value": int(duration_seconds) * 25, "timescale": 25},
        }
        built.append(clip)
    track = _empty_media_track(track_id, track_id.upper(), locked=locked)
    track["items"] = built
    return _media_track_project(
        tmp_path,
        name,
        tracks=(track,),
        main_track_id=track_id if main else None,
    )


def _single_component_empty_project(
    tmp_path: Path,
    name: str,
    component: str,
) -> Path:
    """Zero-Track project whose Asset keeps only one confirmed component kind."""

    if component not in ("video", "audio"):
        raise ValueError("component must be 'video' or 'audio'")
    data = _load()
    data["timeline"]["tracks"] = []
    data["sequence"]["main_media_track_id"] = None
    for asset in data["assets"]:
        removed = {
            stream["id"]
            for stream in asset["streams"]
            if stream["kind"] != component
        }
        asset["streams"] = [
            stream
            for stream in asset["streams"]
            if stream["kind"] == component
        ]
        asset["confirmed_stream_ids"] = [
            stream_id
            for stream_id in asset["confirmed_stream_ids"]
            if stream_id not in removed
        ]
    return _write(data, tmp_path / name)


def _open(window: WorkspaceWindow, project_file: Path) -> WorkspaceDriver:
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(project_file) is not None
    driver = WorkspaceDriver(window, application=_application())
    driver.process_events()
    timeline = driver.timeline()
    envelope = timeline.root._input_envelope()
    if envelope is not None and envelope.viewport.horizontal_scale != Fraction(1, 1):
        timeline.root._propose_horizontal_scale(Fraction(1, 1))
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
        driver.process_events()
    return driver


def _session(window: WorkspaceWindow) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _tracks(window: WorkspaceWindow) -> tuple[Any, ...]:
    return tuple(_session(window).observe().project.timeline.tracks)


def _asset_ids(driver: WorkspaceDriver) -> tuple[str, ...]:
    return tuple(
        str(projection.asset_id) for projection in driver.media_panel().root.projections
    )


def _wait_cards(driver: WorkspaceDriver, predicate, description: str) -> None:
    timeline = driver.timeline()
    driver.wait_for(
        lambda: predicate(timeline.rendered_card_keys()),
        description=description,
        observe=timeline.rendered_card_keys,
    )


def test_drop_on_empty_timeline_creates_one_media_track_with_one_clip(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """ADR-0008: the first composite drop creates one Media Track, not a pair."""

    project_file = _empty_timeline_project(tmp_path, "empty.movix.json")
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]
        assert timeline.rendered_tracks() == ()
        zoom_before = timeline.root._input_envelope().viewport_visual.scale_x

        target = timeline.canvas_global_point(Time.seconds(3))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True, ghost
        assert ghost.get("trackKind") == "media"
        assert int(ghost["x"]) == 0
        # The empty drop promises one Media Track; nothing is mutated on hover.
        assert "M1" in str(ghost.get("label"))
        assert _session(window).observe().editing.history.entry_count == 0
        assert _tracks(window) == ()

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda keys: len(keys) == 1,
            description="empty-Timeline composite drop committed",
        )
        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 1
        tracks = tuple(state.project.timeline.tracks)
        assert len(tracks) == 1
        assert tracks[0].kind is TrackKind.MEDIA
        assert state.project.sequence.main_media_track_id == tracks[0].id
        assert len(tracks[0].items) == 1
        clip = tracks[0].items[0]
        assert clip.timeline_range.start == Time.zero()
        kinds = [element.kind.value for element in clip.elements]
        assert kinds[0] == "video"
        assert "audio" in kinds
        # Element identity is independent of stream identity.
        assert len({element.id for element in clip.elements}) == len(clip.elements)
        assert timeline.root.selected_clip_id == clip.id
        assert (
            timeline.root._input_envelope().viewport_visual.scale_x == zoom_before
        )
        assert timeline.placement_ghost() == {}

        # One Undo removes the Clip and the Track it required.
        timeline.click_undo()
        _wait_cards(
            driver,
            lambda keys: len(keys) == 0,
            description="undo removes the created Track and Clip",
        )
        assert _tracks(window) == ()
        assert (
            _session(window).observe().project.sequence.main_media_track_id is None
        )
        timeline.click_redo()
        _wait_cards(
            driver,
            lambda keys: len(keys) == 1,
            description="redo restores the created Track and Clip",
        )
        redone = tuple(_session(window).observe().project.timeline.tracks)
        assert len(redone) == 1
        assert redone[0].items[0].id == clip.id

        # Save/Reopen keeps the Track, the Clip and the main Media identity.
        window._actions["save"].trigger()
        driver.process_events()
        context = ProjectDocumentContext(
            _flavor(),
            str(project_file.resolve()).replace("\\", "/"),
        )
        reopened = project_from_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        assert len(reopened.timeline.tracks) == 1
        assert reopened.timeline.tracks[0].kind is TrackKind.MEDIA
        assert reopened.sequence.main_media_track_id == redone[0].id
        assert reopened.timeline.tracks[0].items[0].id == clip.id
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_video_only_drop_creates_one_media_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A Video-only Asset still creates one Media Track holding one Clip."""

    project_file = _single_component_empty_project(
        tmp_path, "video-only.movix.json", "video"
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]

        target = timeline.canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_to_timeline(asset_id, target)
        driver.wait_for(
            lambda: len(_tracks(window)) == 1,
            description="video-only Media Track committed",
        )
        tracks = _tracks(window)
        assert tracks[0].kind is TrackKind.MEDIA
        clip = tracks[0].items[0]
        assert [element.kind.value for element in clip.elements] == ["video"]
        assert clip.timeline_range.start == Time.zero()
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_audio_only_drop_creates_one_media_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An Audio-only Asset still creates one Media Track holding one Clip."""

    project_file = _single_component_empty_project(
        tmp_path, "audio-only.movix.json", "audio"
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]

        target = timeline.canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_to_timeline(asset_id, target)
        driver.wait_for(
            lambda: len(_tracks(window)) == 1,
            description="audio-only Media Track committed",
        )
        tracks = _tracks(window)
        assert tracks[0].kind is TrackKind.MEDIA
        clip = tracks[0].items[0]
        assert [element.kind.value for element in clip.elements] == ["audio"]
        assert clip.timeline_range.start == Time.zero()
    finally:
        _dispose(window, qt_application)


def test_drop_on_existing_media_track_uses_the_exact_pointer_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A drop on an existing Media lane places one Clip at the pointer time."""

    project_file = _media_track_project(
        tmp_path,
        "existing.movix.json",
        tracks=(_empty_media_track(),),
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True, ghost
        assert ghost.get("trackKind") == "media"
        assert int(ghost["x"]) == 2 * timeline.pixels_per_second()
        assert _session(window).observe().editing.history.entry_count == 0

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda keys: len(keys) == 1,
            description="composite Clip committed on the existing Media lane",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        tracks = tuple(state.project.timeline.tracks)
        assert len(tracks) == 1
        assert tracks[0].kind is TrackKind.MEDIA
        assert len(tracks[0].items) == 1
        assert tracks[0].items[0].timeline_range.start == Time.seconds(2)
        # No second Track was created for an audio companion.
        assert [element.kind.value for element in tracks[0].items[0].elements][0] == (
            "video"
        )
    finally:
        _dispose(window, qt_application)


def test_drop_outside_every_lane_creates_one_media_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-115``-``TE-REQ-117``: the new-Track canvas creates one Media Track."""

    project_file = _media_track_project(
        tmp_path,
        "newtrack.movix.json",
        tracks=(_empty_media_track(),),
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]
        before = _tracks(window)

        target = timeline.new_track_canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True, ghost
        assert ghost.get("newTrack") is True
        assert ghost.get("emptyTimeline") is False
        assert ghost.get("trackKind") == "media"
        assert timeline.placement_ghost_new_track_hint_visible() is True
        assert int(ghost["x"]) == 2 * timeline.pixels_per_second()
        assert _tracks(window) == before

        media.release_asset_drag(target)
        driver.wait_for(
            lambda: len(_tracks(window)) == 2,
            description="one new Media Track committed",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        tracks = tuple(state.project.timeline.tracks)
        assert [track.kind for track in tracks] == [TrackKind.MEDIA, TrackKind.MEDIA]
        created = tracks[1]
        assert created.id not in {track.id for track in before}
        assert len(created.items) == 1
        assert created.items[0].timeline_range.start == Time.seconds(2)
        # A created Media Track never becomes the main identity by accident.
        assert state.project.sequence.main_media_track_id is None
    finally:
        _dispose(window, qt_application)


def test_locked_media_lane_rejects_the_drop_with_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A locked Media lane shows an invalid ghost and commits nothing."""

    project_file = _media_track_project(
        tmp_path,
        "locked.movix.json",
        tracks=(_empty_media_track(locked=True),),
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is False
        assert ghost.get("blockerCode") == "target_locked"

        media.release_asset_drag(target)
        driver.process_events()
        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.project.timeline.tracks[0].items == ()
    finally:
        _dispose(window, qt_application)


def test_drop_collision_is_rejected_without_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A drop overlapping an existing Clip shows a collision and commits nothing."""

    project_file = _media_track_with_clips(
        tmp_path, "collision.movix.json", ((0, 10),)
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]
        before_items = _tracks(window)[0].items

        # ``TE-REQ-099``: only the main Media lane starts magnetic. Make sure
        # this lane is off, so it exercises the plain exact drop collision rule
        # (``target_collision``) instead of a magnetic insert.
        if timeline.magnetic_button_active(0):
            timeline.toggle_magnetic(0)
        assert timeline.magnetic_button_active(0) is False

        target = timeline.lane_global_point(0, Time.seconds(5))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is False
        assert ghost.get("blockerCode") == "target_collision"

        media.release_asset_drag(target)
        driver.process_events()
        state = _session(window).observe()
        assert state.editing.history.entry_count == 0
        assert state.project.timeline.tracks[0].items == before_items
    finally:
        _dispose(window, qt_application)


def test_escape_cancels_a_composite_drag_with_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Esc during a composite drag leaves Project, history and Tracks untouched."""

    project_file = _media_track_project(
        tmp_path,
        "cancel.movix.json",
        tracks=(_empty_media_track(),),
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost().get("active") is True
        media.cancel_asset_drag()
        driver.process_events()
        assert timeline.placement_ghost() == {}
        assert timeline.media_drag_active() is False
        assert len(timeline.rendered_card_keys()) == 0
        assert _tracks(window)[0].items == ()
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_magnetic_main_media_track_drop_inserts_at_the_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-102``: a magnetic main-Media drop snaps to the nearest boundary."""

    project_file = _media_track_with_clips(
        tmp_path,
        "magnetic.movix.json",
        ((0, 10), (20, 10)),
        main=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]
        before = {
            item.id: item.timeline_range for item in _tracks(window)[0].items
        }
        downstream_id = [
            item.id
            for item in _tracks(window)[0].items
            if item.timeline_range.start == Time.seconds(20)
        ][0]

        # Magnetic defaults on: a pointer at 6s lands on the nearer 10s edge.
        target = timeline.lane_global_point(0, Time.seconds(6))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True, ghost
        assert int(ghost["x"]) == 10 * timeline.pixels_per_second()
        media.release_asset_drag(target)
        driver.wait_for(
            lambda: len(_tracks(window)[0].items) == 3,
            description="magnetic composite insert committed",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        items = tuple(_tracks(window)[0].items)
        by_id = {item.id: item for item in items}
        inserted = [item for item in items if item.id not in before][0]
        assert inserted.timeline_range.start == Time.seconds(10)
        # The item before the boundary stays; the downstream item is displaced.
        assert by_id["m1-clip-0"].timeline_range == before["m1-clip-0"]
        displaced = by_id[downstream_id]
        # ``TE-REQ-102``: the inserted Clip and the displaced downstream Clip
        # are packed contiguously, so the downstream Clip starts at the
        # inserted Clip's end boundary.
        assert displaced.timeline_range.start == inserted.timeline_range.end

        timeline.click_undo()
        driver.wait_for(
            lambda: len(_tracks(window)[0].items) == 2,
            description="undo restores the magnetic insert",
        )
        restored = {
            item.id: item.timeline_range for item in _tracks(window)[0].items
        }
        assert restored == before
    finally:
        _dispose(window, qt_application)


def test_repeat_placement_keeps_distinct_clip_and_element_identity(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Two drops of the same Asset never collide on Clip or Element identity."""

    project_file = _media_track_project(
        tmp_path,
        "repeat.movix.json",
        tracks=(
            _empty_media_track("m1", "M1"),
            _empty_media_track("m2", "M2"),
        ),
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        timeline = driver.timeline()
        asset_id = _asset_ids(driver)[0]

        first = timeline.lane_global_point(0, Time.seconds(1))
        driver.drag_media_asset_to_timeline(asset_id, first)
        driver.wait_for(
            lambda: len(_tracks(window)[0].items) == 1,
            description="first composite Clip committed",
        )
        second = timeline.lane_global_point(1, Time.seconds(1))
        driver.drag_media_asset_to_timeline(asset_id, second)
        driver.wait_for(
            lambda: len(_tracks(window)[1].items) == 1,
            description="second composite Clip committed",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 2
        clips = [
            _tracks(window)[0].items[0],
            _tracks(window)[1].items[0],
        ]
        assert len({clip.id for clip in clips}) == 2
        element_ids = [element.id for clip in clips for element in clip.elements]
        assert len(set(element_ids)) == len(element_ids)
    finally:
        _dispose(window, qt_application)
