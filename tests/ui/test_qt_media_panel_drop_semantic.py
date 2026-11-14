"""Semantic Qt tests for Media Panel -> Timeline drag-to-place closure.

Covers ``TE-REQ-046``-``TE-REQ-051``, ``TE-REQ-021A``, ``TE-REQ-047``,
``MA-SC-026`` and ``OPEN-025``:

- Real pointer path: press a Media Panel Asset row, cross the Widgets/Qt Quick
  boundary, hover the Timeline, release, and commit through the production
  Router/ProjectSession.
- Video-only, Audio-only, unique linked A/V, and explicit multi-stream choice.
- Non-zero time after zoom and scroll, ghost/commit exact agreement.
- Collision, locked target, missing companion target, incompatible lane.
- Async fresh admission: pending, cancel, stale, late delivery.
- One history entry, Undo/Redo, Save/Reopen, selection/focus/playhead/zoom.
- Multi-tab isolation and cross-tab drag rejection.
"""

from __future__ import annotations

from fractions import Fraction
import json
from pathlib import Path
import shutil
import time
from typing import Any

import pytest

from movix.core import (
    ConformPolicy,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TrackKind,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.ui.qt import WorkspaceWindow

from tests.ui.support.semantic import WorkspaceDriver


pytest.importorskip("PySide6")


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def _flavor() -> MediaPathFlavor:
    import os

    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    if application is not None:
        application.processEvents()


def _settled_timeline_envelope(driver: Any, timeline: Any) -> Any:
    """Read the Timeline render envelope once it matches the real widget.

    The last accepted envelope can still describe the container height from
    before the workspace layout settled (the empty Media page hands height back
    to the Timeline once Assets appear). An offset derived from that stale
    height would land outside the canvas, so wait for the envelope to agree
    with the current viewport size instead of racing it.
    """

    def _current_size() -> tuple[float, float]:
        viewport_size = getattr(timeline.root, "_viewport_size", None)
        if viewport_size is not None:
            width, height = viewport_size()
            return float(width), float(height)
        return float(timeline.root.width()), float(timeline.root.height())

    deadline = time.monotonic() + 5.0
    while True:
        envelope = timeline.root._input_envelope()
        if envelope is not None:
            size = tuple(
                float(value)
                for value in envelope.viewport_visual.logical_viewport_size
            )
            if size == _current_size():
                return envelope
        if time.monotonic() >= deadline:
            raise AssertionError(
                "Timeline render envelope never settled to the widget size"
            )
        driver.process_events()
        time.sleep(0.005)


def _empty_sequence_project(
    tmp_path: Path,
    filename: str = "drop-empty.movix.json",
    *,
    media: str = "av_sync_preview.mp4",
) -> Path:
    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    for track in data["timeline"]["tracks"]:
        track["items"] = []
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _copy_project(
    tmp_path: Path,
    project: str,
    *media: str,
) -> Path:
    for name in media:
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    target = tmp_path / project
    shutil.copy2((_FIXTURES / project).resolve(), target)
    return target


def _session(window: WorkspaceWindow) -> Any:
    target = window._command_router.snapshot().current_target
    assert target is not None
    return window._workspace.get_project_session(
        tab_id=target.tab_id,
        session_id=target.session_id,
    )


def _track_items(window: WorkspaceWindow, track_id: str) -> tuple[Any, ...]:
    return tuple(_session(window).observe().project.timeline.get_track(track_id).items)


def _empty_timeline_from_fixture(
    tmp_path: Path,
    project: str,
    media: str,
    filename: str = "drop-empty-timeline.movix.json",
) -> Path:
    """Strip every Track from a real project fixture (``TE-REQ-052A``)."""

    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(_FIXTURES / project, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = []
    data["sequence"]["main_media_track_id"] = None
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _empty_timeline_project(
    tmp_path: Path,
    filename: str = "drop-empty-timeline.movix.json",
    *,
    media: str = "av_sync_preview.mp4",
) -> Path:
    """A real project whose Timeline has zero Tracks (``TE-REQ-052A``)."""

    return _empty_timeline_from_fixture(
        tmp_path,
        "av_sync_preview_project.movix.json",
        media,
        filename,
    )


def _rate_incompatible_timeline_project(
    tmp_path: Path,
    filename: str = "drop-rate-incompatible.movix.json",
    *,
    media: str = "av_sync_preview.mp4",
    edit_rate: int = 30,
) -> Path:
    """A zero-Track 30 fps project whose only Asset is a 25 fps clip.

    Reproduces the real product case: the New-project Program Settings force a
    30 fps edit rate while Media Import brings in media recorded at another
    rate, so the placement candidate must conform instead of rejecting.
    """

    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = []
    frame_rate = data["sequence"]["program_settings"]["edit_rate"]
    frame_rate["numerator"] = edit_rate
    frame_rate["denominator"] = 1
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _empty_timeline_lane_project(
    tmp_path: Path,
    *,
    dropped_kind: str,
    filename: str = "drop-empty-lane.movix.json",
    media: str = "av_sync_preview.mp4",
) -> Path:
    """A zero-Track project whose Asset keeps only one component kind.

    ``TE-REQ-113``: the empty-Timeline auto-create then builds only the Track
    the single component needs, so a following drop can target an explicitly
    added compatible lane without a companion collision.
    """

    if dropped_kind not in ("video", "audio"):
        raise ValueError("dropped_kind must be 'video' or 'audio'")
    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = []
    for asset in data["assets"]:
        removed_ids = {
            stream["id"]
            for stream in asset["streams"]
            if stream["kind"] == dropped_kind
        }
        asset["streams"] = [
            stream
            for stream in asset["streams"]
            if stream["kind"] != dropped_kind
        ]
        asset["confirmed_stream_ids"] = [
            stream_id
            for stream_id in asset["confirmed_stream_ids"]
            if stream_id not in removed_ids
        ]
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _empty_timeline_two_asset_project(
    tmp_path: Path,
    filename: str = "drop-empty-two-assets.movix.json",
    media: str = "av_sync_preview.mp4",
) -> Path:
    """A zero-Track project with a video-only Asset and a linked A/V Asset.

    The video-only Asset establishes the ``TE-REQ-113`` sequential-append main
    Video Track without occupying the Audio lane, so the linked Asset can be
    dropped on an explicitly added second Video Track with a free companion.
    """

    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = []
    original = data["assets"][0]
    video_only = json.loads(json.dumps(original))
    video_only["id"] = "asset-video-only"
    video_only["name"] = "video-only"
    audio_ids = {
        stream["id"]
        for stream in video_only["streams"]
        if stream["kind"] == "audio"
    }
    video_only["streams"] = [
        stream
        for stream in video_only["streams"]
        if stream["kind"] != "audio"
    ]
    video_only["confirmed_stream_ids"] = [
        stream_id
        for stream_id in video_only["confirmed_stream_ids"]
        if stream_id not in audio_ids
    ]
    for stream in video_only["streams"]:
        stream["id"] = f"vo-{stream['id']}"
    video_only["confirmed_stream_ids"] = [
        f"vo-{stream_id}" for stream_id in video_only["confirmed_stream_ids"]
    ]
    linked = json.loads(json.dumps(original))
    linked["id"] = "asset-linked"
    linked["name"] = "linked"
    for stream in linked["streams"]:
        stream["id"] = f"linked-{stream['id']}"
    linked["confirmed_stream_ids"] = [
        f"linked-{stream_id}" for stream_id in linked["confirmed_stream_ids"]
    ]
    data["assets"] = [video_only, linked]
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _caption_payload() -> dict[str, object]:
    """The canonical v0.11 caption payload for a fixture Caption Track."""

    return {
        "language": "zh-CN",
        "style": {
            "font": {"family": "Inter", "weight": 400, "italic": False},
            "size_fraction": {"numerator": 3, "denominator": 50},
            "color": {"red": 255, "green": 255, "blue": 255, "alpha": 255},
            "alignment": "center",
            "outline": {
                "enabled": True,
                "width_fraction": {"numerator": 1, "denominator": 500},
                "color": {"red": 0, "green": 0, "blue": 0, "alpha": 255},
            },
            "shadow": {
                "enabled": False,
                "offset_x_fraction": {"numerator": 3, "denominator": 1000},
                "offset_y_fraction": {"numerator": 3, "denominator": 1000},
                "color": {"red": 0, "green": 0, "blue": 0, "alpha": 160},
            },
            "background": {
                "enabled": False,
                "color": {"red": 0, "green": 0, "blue": 0, "alpha": 160},
                "padding_fraction": {"numerator": 1, "denominator": 125},
            },
            "position": {
                "x_fraction": {"numerator": 1, "denominator": 2},
                "y_fraction": {"numerator": 9, "denominator": 10},
            },
            "max_width_fraction": {"numerator": 4, "denominator": 5},
        },
        "cues": [],
    }

def _subtitle_only_project(
    tmp_path: Path,
    filename: str = "drop-subtitle-only.movix.json",
    *,
    media: str = "av_sync_preview.mp4",
) -> Path:
    """A project whose only Track is a Caption Track."""

    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    target = tmp_path / filename
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = [
        {
            "id": "sub-1",
            "name": "S1",
            "kind": "caption",
            "locked": False,
            "sync_locked": True,
            "muted": False,
            "soloed": False,
            "audio_level_db": {"numerator": 0, "denominator": 1},
            "metadata": {},
            "items": [],
            "caption": _caption_payload(),
            "graphics": None,
        }
    ]
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _open(
    window: WorkspaceWindow,
    project_file: Path,
) -> WorkspaceDriver:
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
            lambda: timeline.root._input_envelope().viewport.horizontal_scale == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
        driver.process_events()
    return driver


def _application() -> Any:
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _wait_cards(
    driver: WorkspaceDriver,
    predicate: Any,
    *,
    description: str,
) -> None:
    driver.wait_for(predicate, description=description, timeout_ms=15_000)


def test_caption_only_timeline_never_offers_an_auto_create_ghost(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A non-empty Timeline must not look like an auto-create canvas."""

    project_file = _subtitle_only_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        # A real Caption lane stays an existing-lane target: it never turns
        # into an auto-create canvas. The reserved band above the video band
        # (TE-REQ-156) is a different, explicitly labelled entry and is not
        # addressed here.
        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is not True

        media.release_asset_drag(target)
        driver.process_events()
        state = _session(window).observe()
        assert [track.id for track in state.project.timeline.tracks] == ["sub-1"]
        assert state.project.timeline.get_track("sub-1").items == ()
        assert state.editing.history.entry_count == 0
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)


def test_provisional_card_and_drop_do_not_wait_for_full_scan(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Post-import cards and placement stay usable during full verification."""
    from threading import Event

    import movix.media.observation_owner as owner_module
    from movix.core import MediaValidationState
    from movix.media import (
        CadenceProbeMode,
        adapt_probe_to_expected_media_baseline,
        import_probed_asset,
        probe_local_media,
    )
    from tests.core.support import local_media_target, make_empty_project

    media_path = (_FIXTURES / "av_sync_preview.mp4").resolve()
    project = make_empty_project(name="Pending drop", project_id="pending-drop")
    quick = probe_local_media(
        media_path, cadence_probe_mode=CadenceProbeMode.NONE
    )
    stat = media_path.stat()
    baseline = adapt_probe_to_expected_media_baseline(
        quick,
        file_identity=f"{stat.st_dev}:{stat.st_ino}",
        size_bytes=stat.st_size,
        modified_time_ns=stat.st_mtime_ns,
    )
    asset = import_probed_asset(
        project, quick, asset_id="pending-video", name="Pending video",
        semantic_media_target=local_media_target(str(media_path)),
        expected_media_baseline=baseline,
    )
    project_path = tmp_path / "pending-drop.movix"
    project_path.write_bytes(project_to_bytes(
        project,
        target_context=ProjectDocumentContext(
            _flavor(), str(project_path.resolve()).replace("\\", "/")
        ),
    ))
    started = Event()
    release = Event()
    full_scans: list[object] = []
    real_observe = owner_module.observe_media_target

    def observe(*args, **kwargs):
        if kwargs.get("cadence_probe_mode") is CadenceProbeMode.FULL_SCAN:
            full_scans.append(args[1])
            started.set()
            cancel = kwargs.get("cancel_event")
            while not release.is_set() and not (
                cancel is not None and cancel.is_set()
            ):
                release.wait(0.01)
        return real_observe(*args, **kwargs)

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_path)
        panel = driver.media_panel()
        timeline = driver.timeline()
        driver.wait_for(started.is_set, description="background full scan")
        panel.wait_for_thumbnail(asset.id, "ready")
        panel.assert_thumbnail_visible(asset.id)
        assert panel.row(asset.id).status_token == "verifying"
        assert not release.is_set()
        assert (
            _session(window).observe().project.get_asset(asset.id)
            .validation.state is MediaValidationState.FULL_SCAN_PENDING
        )
        target = timeline.canvas_global_point(Time.seconds(3))
        panel.drag_asset_to(asset.id, target)
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="drop commits before full verification completes",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        assert state.project.get_asset(asset.id).validation.state is (
            MediaValidationState.FULL_SCAN_PENDING
        )
        assert not release.is_set()
        timeline.click_undo()
        driver.wait_for(
            lambda: not timeline.rendered_card_keys(),
            description="undo provisional placement",
        )
        release.set()
        driver.wait_for(
            lambda: _session(window).observe().project.get_asset(asset.id)
            .validation.is_full_scan_ready,
            description="background verification completes",
        )
        panel.wait_for_thumbnail(asset.id, "ready")
        driver.wait_for(
            lambda: panel.row(asset.id).status_token == "match",
            description="card accepts full evidence without a second scan",
        )
        assert len(full_scans) == 1
    finally:
        release.set()
        _dispose(window, qt_application)


def test_drop_on_empty_timeline_creates_tracks_and_places_at_zero(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-052A``/``TE-REQ-113``: an empty Timeline drop starts at ``0``.

    The first Media Panel Video (or linked A/V) material in an empty Timeline
    always starts at exact ``Time.zero()`` regardless of the pointer's
    horizontal position, and creates the Tracks atomically.
    """

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert len(timeline.rendered_tracks()) == 0
        zoom_before = timeline.root._input_envelope().viewport_visual.scale_x

        target = timeline.canvas_global_point(Time.seconds(3))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        projection = timeline.root._render_owner.projection
        assert int(ghost["x"]) == 0
        # The ghost promises the created Track; nothing is mutated yet.
        assert "M1" in str(ghost.get("label"))
        assert ghost.get("trackKind") == "media"
        assert _session(window).observe().editing.history.entry_count == 0
        assert len(_session(window).observe().project.timeline.tracks) == 0

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline drop committed",
        )
        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 1
        tracks = state.project.timeline.tracks
        assert len(tracks) == 1
        assert tracks[0].kind is TrackKind.MEDIA
        assert [track.name for track in tracks] == ["M1"]
        clip = tracks[0].items[0]
        assert clip.timeline_range.start == Time.zero()
        kinds = [element.kind.value for element in clip.elements]
        assert kinds[0] == "video"
        assert "audio" in kinds
        video_clip_id = clip.id
        assert timeline.root.selected_clip_id == video_clip_id
        assert driver.preview().position() == Time.zero()
        assert (
            timeline.root._input_envelope().viewport_visual.scale_x == zoom_before
        )

        # One Undo removes both the new Clips and the Tracks they required.
        timeline.click_undo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes the created Tracks and content",
        )
        assert len(session.observe().project.timeline.tracks) == 0
        timeline.click_redo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores the created Tracks and content",
        )
        redone = session.observe().project.timeline
        assert [track.name for track in redone.tracks] == ["M1"]
        assert redone.get_track(redone.tracks[0].id).items[0].id == video_clip_id

        # Save/Reopen keeps the created Tracks and the link.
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
        assert [track.name for track in reopened.timeline.tracks] == ["M1"]
        reopened_clip = reopened.timeline.tracks[0].items[0]
        assert reopened_clip.id == video_clip_id
        assert reopened_clip.timeline_range.start == Time.zero()
        assert {element.kind.value for element in reopened_clip.elements} == {
            "video",
            "audio",
        }
    finally:
        _dispose(window, qt_application)


def test_drop_on_empty_timeline_conforms_a_rate_incompatible_asset(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A 25 fps Media Panel Asset dropped into a 30 fps New project commits.

    Regression for the real Windows smoke failure: the composite cutover lost
    the auto nearest-frame conform rule, so Core rejected the whole drop with
    ``conform_required`` and the product entry showed only a generic operation
    failure. The drop must still create one MEDIA Track and one composite Clip
    as one history entry, and keep the conform through undo/redo and Save/
    Reopen.
    """

    project_file = _rate_incompatible_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert len(timeline.rendered_tracks()) == 0

        target = timeline.canvas_global_point(Time.seconds(3))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert ghost.get("trackKind") == "media"

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="rate-incompatible drop committed",
        )
        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 1
        tracks = state.project.timeline.tracks
        assert [track.kind for track in tracks] == [TrackKind.MEDIA]
        clip = tracks[0].items[0]
        assert clip.timeline_range.start == Time.zero()
        assert clip.elements[0].conform is ConformPolicy.NEAREST_FRAME
        assert clip.elements[1].conform is ConformPolicy.NONE
        clip_id = clip.id

        timeline.click_undo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes the created Track and Clip",
        )
        assert session.observe().project.timeline.tracks == ()
        timeline.click_redo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores the created Track and Clip",
        )
        redone = session.observe().project.timeline
        assert redone.tracks[0].items[0].id == clip_id
        assert (
            redone.tracks[0].items[0].elements[0].conform
            is ConformPolicy.NEAREST_FRAME
        )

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
        reopened_clip = reopened.timeline.tracks[0].items[0]
        assert reopened_clip.id == clip_id
        assert reopened_clip.elements[0].conform is ConformPolicy.NEAREST_FRAME
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_ghost_follows_pointer_with_separate_landing_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-052A``/``TE-SC-031``: the free empty-canvas preview.

    The empty canvas has no real lane, so the held card follows the pointer
    and the canvas clips it. A separate frame previews the first Track at
    zero time; the committed default Track stays the app's decision.
    """

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        envelope = _settled_timeline_envelope(driver, timeline)
        ruler_height = float(envelope.snapshot.ruler.geometry.height)
        view_height = float(
            envelope.viewport_visual.logical_viewport_size[1]
        )

        first = timeline.canvas_global_point(Time.seconds(2), lane_offset=18.0)
        media.drag_asset_over(asset_id, (first,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        assert ghost.get("emptyTimeline") is True
        assert timeline.placement_ghost_new_track_hint_visible() is True
        geometry = timeline.placement_ghost_geometry()
        assert geometry["visible"] is True
        assert geometry["y"] == pytest.approx(18.0, abs=1.0)

        second = timeline.canvas_global_point(Time.seconds(2), lane_offset=96.0)
        media.move_asset_drag(second)
        moved = timeline.placement_ghost_geometry()
        assert moved["y"] == pytest.approx(96.0, abs=1.0)
        # The held card keeps its horizontal pointer position and duration.
        assert moved["x"] == pytest.approx(geometry["x"], abs=0.5)
        assert moved["width"] == pytest.approx(geometry["width"], abs=0.5)

        near_bottom = timeline.canvas_global_point(
            Time.seconds(2),
            lane_offset=(view_height - ruler_height) - 6.0,
        )
        media.move_asset_drag(near_bottom)
        clamped = timeline.placement_ghost_geometry()
        assert clamped["y"] > moved["y"]
        assert clamped["y"] >= -0.5
        assert clamped["y"] == pytest.approx(
            view_height - ruler_height - 6.0, abs=1.0
        )
        frame = timeline.move_placement_previews()[0]
        assert frame["x"] == 0
        assert frame["y"] == ruler_height

        above_ruler = timeline.canvas_global_point(
            Time.seconds(2),
            lane_offset=-6.0,
        )
        media.move_asset_drag(above_ruler)
        assert timeline.placement_ghost().get("active") is not True
        assert timeline.media_drag_active() is True

        session = _session(window)
        state = session.observe()
        assert len(state.project.timeline.tracks) == 0
        assert state.editing.history.entry_count == 0
        media.release_asset_drag(first)
        driver.process_events()
        assert timeline.placement_ghost().get("active") is not True
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_drop_keeps_a_real_visible_card_without_a_ghost(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The committed drop shows the real Track, Clip, link and card."""

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost().get("valid") is True
        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline drop rendered a card",
        )

        session = _session(window)
        state = session.observe()
        tracks = state.project.timeline.tracks
        assert len(tracks) == 1
        assert tracks[0].kind is TrackKind.MEDIA
        clip = tracks[0].items[0]
        assert state.project.sequence.main_media_track_id == tracks[0].id
        assert clip.timeline_range.start == Time.zero()
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        assert state.editing.history.entry_count == 1

        # The real QML card renders; the preview did not replace or cover it.
        visual_key = timeline.rendered_card_keys()[0]
        card = timeline.rendered_card_geometry(visual_key)
        assert card["visible"] is True
        assert card["width"] > 0 and card["height"] > 0
        assert timeline.placement_ghost().get("active") is not True
        assert timeline.placement_ghost_count() == 1
    finally:
        _dispose(window, qt_application)


def test_drop_linked_av_at_non_zero_time_is_one_atomic_history_entry(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert len(timeline.rendered_card_keys()) == 0
        zoom_before = timeline.root._input_envelope().viewport_visual.scale_x

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        # ADR-0008: one composite Clip lands on the hovered Media Track; there
        # is no Audio companion and no second Track to create.
        assert ghost.get("emptyTimeline") is False
        assert ghost.get("trackKind") == "media"
        assert timeline.placement_ghost_new_track_hint_visible() is False
        projection = timeline.root._render_owner.projection
        assert int(ghost["x"]) == 2 * projection._pixels_per_second
        # The ghost marks the hovered lane's own scene top, which sits below the
        # ruler and the reserved new-Track band (TE-REQ-156).
        assert float(ghost["y"]) == float(
            timeline.rendered_tracks()[0].geometry.y
        )
        # No intermediate Project, history or real Clip while dragging.
        assert len(_track_items(window, "v1")) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="linked A/V drop committed",
        )
        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 1
        items = _track_items(window, "v1")
        assert len(items) == 1
        clip = items[0]
        assert clip.timeline_range.start == Time.seconds(2)
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        # No companion Track is created and the pre-existing A1 stays empty.
        assert _track_items(window, "a1") == ()
        assert len(state.project.timeline.tracks) == 2

        # Ghost and committed geometry use the same exact placement.
        projection = timeline.root._render_owner.projection
        envelope = timeline.root._input_envelope()
        card = next(
            item
            for item in envelope.snapshot.cards
            if item.visual_key
            == projection._resolve_visual_key(clip.id)
        )
        assert float(card.geometry.x) == float(ghost["x"])
        assert float(card.geometry.y) == float(ghost["y"])

        # Selection is the new composite Clip; playhead and zoom are unchanged.
        assert timeline.root.selected_clip_id == clip.id
        assert driver.preview().position() == Time.zero()
        assert (
            timeline.root._input_envelope().viewport_visual.scale_x == zoom_before
        )

        # Undo/Redo
        timeline.click_undo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 0,
            description="undo removes the dropped pair",
        )
        assert session.observe().editing.history.entry_count == 1
        assert len(_track_items(window, "v1")) == 0
        # Undo removes only the Clip; the pre-existing Tracks remain.
        assert len(session.observe().project.timeline.tracks) == 2
        timeline.click_redo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="redo restores the dropped pair",
        )

        # Save/Reopen keeps time and link.
        window._actions["save"].trigger()
        driver.process_events()
        assert session.observe().state.is_dirty is False
        context = ProjectDocumentContext(
            _flavor(),
            str(project_file.resolve()).replace("\\", "/"),
        )
        reopened = project_from_bytes(
            project_file.read_bytes(),
            source_context=context,
        )
        reopened_items = tuple(reopened.timeline.get_track("v1").items)
        assert len(reopened_items) == 1
        assert reopened_items[0].timeline_range.start == Time.seconds(2)
        assert {element.kind.value for element in reopened_items[0].elements} == {
            "video",
            "audio",
        }
    finally:
        _dispose(window, qt_application)


def test_drop_video_only_after_explicit_audio_patch_off(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        # TE-REQ-052A: two Media Tracks with no main Track is ambiguous, so the
        # user picks the target explicitly instead of the app guessing one.
        driver.wait_for(
            lambda: source.patch_enabled("video"),
            description="video source patch enabled",
        )
        source.select_patch_target("video", "v1")
        driver.process_events()
        if "a1" in source.patch_target_options("audio"):
            source.select_patch_target("audio", "a1")
            driver.process_events()
        driver.wait_for(
            lambda: source.patch_is_ready(),
            description="source patch ready",
        )
        source.toggle_source_patch("audio")
        driver.process_events()
        assert not source.patch_enabled("audio")

        target = timeline.lane_global_point(0, Time.seconds(1))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="video-only drop committed",
        )
        items = _track_items(window, "v1")
        assert len(items) == 1
        assert items[0].timeline_range.start == Time.seconds(1)
        assert len(_track_items(window, "a1")) == 0
        envelope = timeline.root._input_envelope()
        assert len(envelope.snapshot.cards) == 1
    finally:
        _dispose(window, qt_application)


def test_drop_audio_only_and_audio_primary_companion(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        # ADR-0008: the whole composite Clip lands on the hovered Media Track
        # (here the second one); there is no audio-primary companion pair.
        audio_target = timeline.lane_global_point(1, Time.seconds(3))
        media.drag_asset_to(asset_id, audio_target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="second-lane composite drop committed",
        )
        items = _track_items(window, "a1")
        assert len(items) == 1
        assert _track_items(window, "v1") == ()
        assert items[0].timeline_range.start == Time.seconds(3)
        assert {element.kind.value for element in items[0].elements} == {
            "video",
            "audio",
        }
        assert timeline.root.selected_clip_id == items[0].id
    finally:
        _dispose(window, qt_application)


def test_drop_collision_is_rejected_without_second_history_entry(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first drop committed",
        )
        assert _session(window).observe().editing.history.entry_count == 1

        # Same placement again: the hover ghost reports the collision and the
        # release leaves Project/history untouched, with no residual companion
        # Track from the rejected attempt.
        tracks_before = tuple(
            track.id
            for track in _session(window).observe().project.timeline.tracks
        )
        assert timeline.magnetic_button_active(0) is False
        media.drag_asset_over(asset_id, (first,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is False
        media.release_asset_drag(first)
        driver.process_events()
        assert len(timeline.rendered_card_keys()) == 1
        assert _session(window).observe().editing.history.entry_count == 1
        assert len(_track_items(window, "v1")) == 1
        assert (
            tuple(
                track.id
                for track in _session(window).observe().project.timeline.tracks
            )
            == tracks_before
        )
    finally:
        _dispose(window, qt_application)


def test_drop_locked_track_is_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        timeline.toggle_track_lock(0)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is False
        media.release_asset_drag(target)
        driver.process_events()
        assert len(timeline.rendered_card_keys()) == 0
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before
        )
    finally:
        _dispose(window, qt_application)


def test_av_drop_onto_one_media_track_needs_no_companion_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """ADR-0008: one MEDIA Track accepts both components of one A/V Asset.

    Deleting every other Track leaves exactly one legal target. The drop must
    still commit a single composite Clip carrying the Video *and* Audio
    Element in one history entry; the pre-ADR-0008 "missing companion Track"
    rejection this test used to encode no longer exists (``OPEN-087`` §26).
    """

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        # Wait for the asset's own evidence so the drop is decided by the
        # target rule, never by an admission race.
        media.wait_for_thumbnail(asset_id, "ready")
        timeline.delete_track(1)
        driver.process_events()
        tracks = _session(window).observe().project.timeline.tracks
        assert tuple(track.id for track in tracks) == ("v1",)
        history_before = _session(window).observe().editing.history.entry_count

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="A/V drop onto the remaining MEDIA track",
        )
        items = _track_items(window, "v1")
        assert len(items) == 1
        assert tuple(element.kind.value for element in items[0].elements) == (
            "video",
            "audio",
        )
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before + 1
        )
    finally:
        _dispose(window, qt_application)


def test_drop_after_zoom_and_scroll_lands_on_exact_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        for _ in range(6):
            timeline.click_zoom_in()
        if timeline.root._horizontal_scrollbar.isVisible():
            timeline.scroll_horizontal_steps(5)
        driver.process_events()

        target = timeline.lane_global_point(0, Time.seconds(4))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True and ghost.get("valid") is True
        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="zoomed/scrolled drop committed",
        )
        item = _track_items(window, "v1")[0]
        assert item.timeline_range.start == Time.seconds(4)
        envelope = timeline.root._input_envelope()
        card = envelope.snapshot.cards[0]
        assert float(card.geometry.x) == float(ghost["x"])
    finally:
        _dispose(window, qt_application)


def test_drop_multi_stream_requires_explicit_selection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _copy_project(
        tmp_path,
        "linked_av_project.movix.json",
        "av_multistream.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = next(
            projection.asset_id
            for projection in media.root.projections
            if projection.asset_id == "asset-main"
        )

        # No explicit stream selection: the drop never guesses and places
        # nothing. The target time sits in a free gap between committed Clips,
        # so the only possible cause is the unresolved multi-stream ambiguity;
        # the ghost must refuse the drop there.
        items_before = len(_track_items(window, "track-v1"))
        target = timeline.lane_global_point(
            timeline.track_index("track-v1"), Time(3, 2)
        )
        media.drag_asset_over(asset_id, (target,))
        driver.process_events()
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is False
        media.release_asset_drag(target)
        driver.process_events()
        for _ in range(20):
            driver.process_events()
        assert len(_track_items(window, "track-v1")) == items_before
        assert _session(window).observe().editing.history.entry_count == 0

        # Enable both patches: the audio component is not the loaded Source
        # stream, so the drop stays blocked until the user picks it explicitly.
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        source.toggle_source_patch("video")
        source.toggle_source_patch("audio")
        driver.process_events()
        driver.wait_for(
            lambda: "stream_ambiguous" in source.patch_blocker_codes(),
            description="multi-stream ambiguity blocker",
        )
        audio_options = tuple(
            option.stream_id
            for option in source.patch_projection().audio_stream_options
        )
        assert len(audio_options) >= 2
        already = set(source.patch_audio_selected_stream_ids())
        source.toggle_patch_audio_stream(
            next(stream_id for stream_id in audio_options if stream_id not in already)
        )
        driver.process_events()
        # TE-REQ-052A: the two Media Tracks have no main Track, so the user
        # selects the video and audio targets explicitly.
        if "track-v1" in source.patch_target_options("video"):
            source.select_patch_target("video", "track-v1")
        if "track-a1" in source.patch_target_options("audio"):
            source.select_patch_target("audio", "track-a1")
        driver.process_events()
        driver.wait_for(
            lambda: source.can_append(),
            description="audio stream explicitly chosen",
        )
        # An explicit frame-aligned In/Out makes the linked range provable.
        for _ in range(5):
            source.step_next_frame()
        source.mark_in()
        for _ in range(5):
            source.step_next_frame()
        source.mark_out()
        driver.process_events()

        before = len(_track_items(window, "track-v1"))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "track-v1")) > before,
            description="multi-stream drop committed after explicit choice",
        )
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_drop_explicit_source_range_is_consumed(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        driver.wait_for(
            lambda: source.patch_enabled("video"),
            description="video source patch enabled",
        )
        source.select_patch_target("video", "v1")
        driver.process_events()
        if "a1" in source.patch_target_options("audio"):
            source.select_patch_target("audio", "a1")
            driver.process_events()
        driver.wait_for(
            lambda: source.patch_is_ready(),
            description="source patch ready",
        )
        source.step_next_frame()
        source.mark_in()
        source.step_next_frame()
        source.step_next_frame()
        source.mark_out()
        driver.process_events()
        explicit = source.source_range()
        assert explicit is not None and explicit.duration > Time.zero()

        target = timeline.lane_global_point(0, Time.seconds(5))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="explicit-range drop committed",
        )
        item = _track_items(window, "v1")[0]
        assert item.timeline_range.start == Time.seconds(5)
        assert item.timeline_range.duration == explicit.duration
    finally:
        _dispose(window, qt_application)


def test_drop_escape_cancels_without_mutation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost().get("active") is True
        media.cancel_asset_drag()
        driver.process_events()
        assert timeline.placement_ghost() == {}
        assert timeline.media_drag_active() is False
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_drop_is_isolated_between_tabs(
    qt_application: object,
    tmp_path: Path,
) -> None:
    first_project = _empty_sequence_project(tmp_path, "tab-a.movix.json")
    second_project = _empty_sequence_project(tmp_path, "tab-b.movix.json")
    window = WorkspaceWindow()
    try:
        driver = _open(window, first_project)
        assert window.open_project(second_project) is not None
        driver.process_events()

        # Active tab B: its own Asset drops into tab B only.
        driver.select_tab(1)
        driver.process_events()
        media_b = driver.media_panel()
        timeline_b = driver.timeline()
        asset_b = media_b.root.projections[0].asset_id
        target_b = timeline_b.lane_global_point(0, Time.seconds(2))
        media_b.drag_asset_to(asset_b, target_b)
        _wait_cards(
            driver,
            lambda: len(timeline_b.rendered_card_keys()) == 1,
            description="tab B drop committed",
        )

        tab_b_state = window.workspace.observe().tabs[1]
        session_b = window._workspace.get_project_session(
            tab_id=tab_b_state.tab_id,
            session_id=tab_b_state.session_id,
        )
        assert len(session_b.observe().project.timeline.get_track("v1").items) == 1
        tab_a_state = window.workspace.observe().tabs[0]
        session_a = window._workspace.get_project_session(
            tab_id=tab_a_state.tab_id,
            session_id=tab_a_state.session_id,
        )
        assert session_a.observe().editing.history.entry_count == 0
        assert len(session_a.observe().project.timeline.get_track("v1").items) == 0
    finally:
        _dispose(window, qt_application)


def test_media_drag_context_rejects_a_different_tab(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        timeline = driver.timeline()
        from movix.app import MediaDragIdentity

        foreign = MediaDragIdentity(
            tab_id="tab-foreign",
            asset_id="sync-asset",
            label="Foreign",
            has_video=True,
            has_audio=True,
            duration=Time.seconds(1),
        )
        assert timeline.root.begin_media_drag(foreign) is False
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)


def test_drop_admission_is_async_and_pending(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        driver.wait_for(
            lambda: len(media.root.projections) == 1,
            description="Media Panel Asset row",
        )

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.lane_global_point(0, Time.seconds(2))
        started = time.monotonic()
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        elapsed = time.monotonic() - started
        assert elapsed < 3.0, f"drop blocked the GUI for {elapsed:.2f}s"
        runtime = window._tabs_by_id[
            window.workspace.observe().tabs[0].tab_id
        ].source_runtime
        assert runtime.drop_admission_is_pending() is True
        assert len(timeline.rendered_card_keys()) == 0
        driver.wait_for(
            lambda: bool(held),
            description="drop fresh admission probe delivered",
        )

        # Release the real owner delivery: the continuation commits exactly once.
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="drop committed after admission",
        )
        assert runtime.drop_admission_is_pending() is False
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_drop_admission_cancelled_by_tab_switch_places_nothing(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first_project = _empty_sequence_project(tmp_path, "cancel-a.movix.json")
    second_project = _empty_sequence_project(tmp_path, "cancel-b.movix.json")
    window = WorkspaceWindow()
    try:
        driver = _open(window, first_project)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        driver.wait_for(
            lambda: len(media.root.projections) == 1,
            description="Media Panel Asset row",
        )

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        driver.wait_for(
            lambda: bool(held),
            description="drop probe delivered while pending",
        )

        assert window.open_project(second_project) is not None
        driver.process_events()
        driver.select_tab(1)
        driver.process_events()

        # Release the cancelled delivery: it must not touch Project/history.
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        tab_a = window.workspace.observe().tabs[0]
        session_a = window._workspace.get_project_session(
            tab_id=tab_a.tab_id,
            session_id=tab_a.session_id,
        )
        assert session_a.observe().editing.history.entry_count == 0
        assert len(session_a.observe().project.timeline.get_track("v1").items) == 0
    finally:
        _dispose(window, qt_application)


def test_drop_through_embedded_quick_window_boundary(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Cross the Widgets/Qt Quick native boundary with the held pointer.

    On Windows the pointer that is held from the Media Panel is received by the
    Timeline's embedded Qt Quick native child window, not by the Media list.
    The drag must still show the ghost and commit exactly once from those
    events, so this drives the press/threshold move at the top-level window and
    the crossing move plus release at the embedded window.
    """

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.media_drag_active() is True
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        projection = timeline.root._render_owner.projection
        assert int(ghost["x"]) == 2 * projection._pixels_per_second
        assert len(_track_items(window, "v1")) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="cross-native-window drop committed",
        )
        # The embedded-window release is the only release for this gesture, so
        # the commit is a single atomic history entry.
        assert _session(window).observe().editing.history.entry_count == 1
        video_items = _track_items(window, "v1")
        assert len(video_items) == 1
        clip = video_items[0]
        assert clip.timeline_range.start == Time.seconds(2)
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        assert timeline.root.selected_clip_id == clip.id
    finally:
        _dispose(window, qt_application)


def test_cross_native_window_drag_leave_and_escape_are_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A Timeline leave hides the ghost; Escape cancels without any mutation."""

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        target = timeline.lane_global_point(0, Time.seconds(2))

        # Leaving the Timeline surface hides the ghost but keeps the drag armed.
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.placement_ghost().get("active") is True
        timeline.send_media_drag_leave()
        assert timeline.placement_ghost() == {}
        assert timeline.media_drag_active() is True
        assert len(_track_items(window, "v1")) == 0

        # Escape delivered to the embedded window cancels the whole drag.
        timeline.cancel_media_drag_with_escape()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_cross_native_window_release_outside_timeline_places_nothing(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A release outside the Timeline after crossing cancels with no mutation."""

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        target = timeline.lane_global_point(0, Time.seconds(2))

        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.placement_ghost().get("active") is True
        outside = media.card_global_center(asset_id)
        driver.release_media_drag_at(outside)
        driver.process_events()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert len(timeline.rendered_card_keys()) == 0
        assert len(_track_items(window, "v1")) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def _video_only_asset_project(
    tmp_path: Path,
    filename: str = "drop-video-only.movix.json",
) -> Path:
    """Empty-sequence project whose only Asset has no confirmed audio stream."""

    shutil.copy2(
        (_FIXTURES / "av_sync_preview.mp4").resolve(),
        tmp_path / "av_sync_preview.mp4",
    )
    data = json.loads(
        (_FIXTURES / "av_sync_preview_project.movix.json").read_text("utf-8")
    )
    for track in data["timeline"]["tracks"]:
        track["items"] = []
    for asset in data["assets"]:
        audio_ids = {
            stream["id"]
            for stream in asset["streams"]
            if stream["kind"] == "audio"
        }
        asset["streams"] = [
            stream for stream in asset["streams"] if stream["kind"] != "audio"
        ]
        asset["confirmed_stream_ids"] = [
            stream_id
            for stream_id in asset["confirmed_stream_ids"]
            if stream_id not in audio_ids
        ]
    target = tmp_path / filename
    target.write_text(json.dumps(data), encoding="utf-8")
    return target


def test_rejected_drop_reports_structured_blocker_and_recovery(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A rejected drop release explains the blocking object and its recovery.

    ``TE-REQ-051``/``TE-SC-022`` and Workspace Lifecycle §28.10 require the
    existing structured blocker and recovery action, so the red hover ghost is
    not the only feedback. The collision case runs through the embedded native
    window release; the locked case through the Media list release.
    """

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        source = driver.source_monitor()
        asset_id = media.root.projections[0].asset_id

        # Establish one Clip, then drop again onto the occupied interval.
        first = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first drop committed",
        )
        history_before = _session(window).observe().editing.history.entry_count

        assert timeline.magnetic_button_active(0) is False
        driver.drag_media_asset_over_timeline(asset_id, first)
        assert timeline.placement_ghost().get("valid") is False
        driver.release_media_drag_at(first)
        driver.process_events()
        assert "overlap" in window.statusBar().currentMessage().lower()
        driver.switch_monitor_segment("source")
        collision_hint = source.patch_hint_text()
        assert "overlap" in collision_hint.lower()
        assert "blank" in collision_hint.lower()
        assert _session(window).observe().editing.history.entry_count == history_before

        # A locked target lane reports the locked blocker plus its recovery.
        timeline.toggle_track_lock(0)
        driver.process_events()
        history_after_lock = (
            _session(window).observe().editing.history.entry_count
        )
        locked_target = timeline.lane_global_point(0, Time.seconds(5))
        media.drag_asset_over(asset_id, (locked_target,))
        assert timeline.placement_ghost().get("valid") is False
        media.release_asset_drag(locked_target)
        driver.process_events()
        locked_hint = source.patch_hint_text()
        assert "locked" in locked_hint.lower()
        assert "unlock" in locked_hint.lower()
        assert (
            _session(window).observe().editing.history.entry_count
            == history_after_lock
        )
    finally:
        _dispose(window, qt_application)


def test_drop_on_incompatible_lane_reports_blocker(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Dropping a video-only Asset on a Caption lane explains the mismatch."""

    project_file = _multi_track_project(
        tmp_path,
        (("v1", "V1", "video", False), ("s1", "S1", "caption", False)),
        video_only=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        source = driver.source_monitor()
        asset_id = media.root.projections[0].asset_id

        # A Caption lane owns cues, so it cannot host a video Element.
        caption_lane = timeline.lane_global_point(1, Time.seconds(2))
        media.drag_asset_over(asset_id, (caption_lane,))
        assert timeline.placement_ghost().get("valid") is False
        media.release_asset_drag(caption_lane)
        driver.process_events()
        assert "no component for this track type" in (
            window.statusBar().currentMessage().lower()
        )
        driver.switch_monitor_segment("source")
        hint = source.patch_hint_text()
        assert "no component for this track type" in hint.lower()
        assert "compatible video or audio track" in hint.lower()
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


class _DropDiagnosticsTerminal:
    def __init__(self) -> None:
        self.projections: list[bytes] = []

    def _bind_runtime(self) -> None:
        return None

    def _write_debug_projection(self, projection: bytes) -> None:
        self.projections.append(projection)


def _drop_rows(terminal: _DropDiagnosticsTerminal) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for projection in terminal.projections:
        for line in projection.decode("ascii").splitlines():
            if not line.startswith("media-drop "):
                continue
            fields = {}
            for token in line.split(" ")[1:]:
                key, _, value = token.partition("=")
                fields[key] = value
            rows.append(fields)
    return rows


def _open_with_drop_diagnostics(
    window: WorkspaceWindow,
    project_file: Path,
    terminal: _DropDiagnosticsTerminal,
) -> WorkspaceDriver:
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
            lambda: timeline.root._input_envelope().viewport.horizontal_scale == Fraction(1, 1),
            description="1x horizontal scale",
            timeout_ms=5_000,
        )
        driver.process_events()
    return driver


def _diagnostics_runtime(terminal: _DropDiagnosticsTerminal) -> Any:
    from movix.app import _local_diagnostics as diagnostics_module

    return diagnostics_module.create_local_diagnostics_runtime(
        _terminal_capability=terminal
    )


def test_media_drop_diagnostics_trace_success_changes_nothing(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """One drop emits one bounded stage trace and still commits once."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="diagnosed drop committed",
        )
        assert _session(window).observe().editing.history.entry_count == 1
        assert len(_track_items(window, "v1")) == 1

        rows = _drop_rows(terminal)
        assert [row["code"] for row in rows] == [
            "media_drop_pressed",
            "media_drop_threshold_crossed",
            "media_drop_placement_valid",
            "media_drop_released",
            "media_drop_admission_pending",
            "media_drop_admission_accepted",
            "media_drop_committed",
        ]
        assert len({row["gesture"] for row in rows}) == 1
        assert rows[2]["asset"] == asset_id
        assert rows[2]["track"] == "v1"
        assert rows[2]["at"] == "50/25"
        assert rows[0]["late_discarded"] == "false"
        if runtime.active_log_path is None:
            # The local diagnostics directory provider is Windows-only by
            # contract ("非 Windows local-data provider 留给未来统一平台门"),
            # so the on-disk projection cannot be asserted on another host.
            pytest.skip(
                "the local diagnostics log directory provider is Windows-only"
            )
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        assert "gesture=" in file_text
        assert "Asset-" in file_text
        assert "Media drop diagnostics" in runtime._product_snapshot().errors[0]
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_dispatch_owner_rejection(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A real dispatch-time editing refusal keeps its stable code, corrupts nothing.

    Regression for the Diagnostics gap: before this fix every non-EXECUTED drop
    recorded the literal ``dispatch_failed`` and the product entry showed only
    ``Workspace operation failed``. A drop that passes fresh admission but is
    refused by the editing owner must now keep the concrete Core code (here
    ``frame_misaligned``) in the status summary and the local file log, with no
    Project, history, dirty or Track side effect and no path leak.

    The *derived* full-material window is now resolved onto the edit grid, so
    the refusal is exercised with an **explicit** Source Monitor In/Out whose
    source-frame aligned duration is not a whole number of edit frames. The
    user's exact range is never re-quantized and Core still refuses it.
    """

    project_file = _rate_incompatible_timeline_project(
        tmp_path,
        "drop-dispatch-failure.movix.json",
    )
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        driver.wait_for(
            lambda: source.patch_enabled("video"),
            description="video source patch enabled",
        )
        # One source frame at 25 fps is 1/25 s: source-frame aligned but not a
        # whole number of 30 fps edit frames.
        source.mark_in()
        source.step_next_frame()
        source.mark_out()
        driver.process_events()
        explicit = source.source_range()
        assert explicit is not None and explicit.duration == Time(1, 25)

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost().get("valid") is True

        media.release_asset_drag(target)
        driver.wait_for(
            lambda: any(
                row["code"] == "media_drop_dispatch_failed"
                for row in _drop_rows(terminal)
            ),
            description="dispatch failure diagnostic",
            timeout_ms=15_000,
        )
        failed = [
            row
            for row in _drop_rows(terminal)
            if row["code"] == "media_drop_dispatch_failed"
        ]
        assert len(failed) == 1
        assert failed[0]["reason"] == "frame_misaligned"
        assert failed[0]["phase"] == "dispatch"
        assert failed[0]["lifecycle"] == "failed"

        session = _session(window)
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert tuple(state.project.timeline.tracks) == ()
        assert state.project.sequence.main_media_track_id is None
        assert state.state.is_dirty is False

        if runtime.active_log_path is None:
            # The local diagnostics directory provider is Windows-only by
            # contract ("非 Windows local-data provider 留给未来统一平台门"),
            # so the on-disk projection cannot be asserted on another host.
            pytest.skip(
                "the local diagnostics log directory provider is Windows-only"
            )
        file_text = runtime.active_log_path.read_text(encoding="ascii")
        assert "reason=frame_misaligned" in file_text
        assert str(tmp_path) not in file_text
        summary = runtime._product_snapshot().errors[0]
        assert "reason=frame_misaligned" in summary
        assert str(tmp_path) not in summary
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_blocked_placement_and_release(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A locked lane records the exact blocker and leaves the Project alone."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        timeline.toggle_track_lock(0)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost().get("valid") is False
        media.release_asset_drag(target)
        driver.process_events()

        assert len(timeline.rendered_card_keys()) == 0
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before
        )
        rows = _drop_rows(terminal)
        codes = [row["code"] for row in rows]
        assert "media_drop_threshold_crossed" in codes
        assert "media_drop_placement_blocked" in codes
        assert "media_drop_release_blocked" in codes
        assert "media_drop_committed" not in codes
        blocked = next(
            row for row in rows if row["code"] == "media_drop_placement_blocked"
        )
        released = next(
            row for row in rows if row["code"] == "media_drop_release_blocked"
        )
        assert blocked["reason"] == "target_locked"
        assert released["reason"] == "target_locked"
        assert blocked["track"] == "v1"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_escape_cancel(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Escape records one structured cancel and changes nothing."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        assert timeline.media_drag_active() is True
        timeline.cancel_media_drag_with_escape()
        driver.process_events()
        assert timeline.media_drag_active() is False
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        rows = _drop_rows(terminal)
        cancel = [row for row in rows if row["code"] == "media_drop_cancelled"]
        assert len(cancel) == 1
        assert cancel[0]["reason"] == "escape"
        assert cancel[0]["lifecycle"] == "cancelled"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_async_admission_failure(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A blocked fresh admission records the structured reason, not a commit.

    The ghost can only project the Track set frozen at arm time, so removing a
    companion Track while the fresh admission is pending must still be rejected
    by the app with a structured reason instead of silently re-targeting.
    """

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        # The video lane is legal while the companion Audio Track still exists.
        target = timeline.lane_global_point(0, Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.wait_for(
            lambda: bool(held),
            description="drop probe delivered while pending",
        )

        # Removing the companion Track advances the Project revision; the late
        # fresh delivery must be rejected as stale, never half-placed.
        timeline.delete_track(1)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)

        driver.wait_for(
            lambda: any(
                row["code"] == "media_drop_admission_failed"
                for row in _drop_rows(terminal)
            ),
            description="drop admission failure recorded",
            timeout_ms=20_000,
        )
        assert len(timeline.rendered_card_keys()) == 0
        assert (
            _session(window).observe().editing.history.entry_count
            == history_before
        )

        rows = _drop_rows(terminal)
        codes = [row["code"] for row in rows]
        assert "media_drop_admission_pending" in codes
        assert "media_drop_admission_failed" in codes
        assert "media_drop_committed" not in codes
        failed = next(
            row for row in rows if row["code"] == "media_drop_admission_failed"
        )
        assert failed["reason"] != "-"
        assert failed["phase"] == "admission"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_media_drop_diagnostics_records_native_window_release_outside(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A release outside the Timeline is recorded as release_outside, not a drop."""

    project_file = _empty_sequence_project(tmp_path)
    terminal = _DropDiagnosticsTerminal()
    runtime = _diagnostics_runtime(terminal)
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    try:
        driver = _open_with_drop_diagnostics(window, project_file, terminal)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.media_drag_active() is True
        outside = media.card_global_center(asset_id)
        driver.release_media_drag_at(outside)
        driver.process_events()
        assert timeline.media_drag_active() is False
        assert len(timeline.rendered_card_keys()) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        rows = _drop_rows(terminal)
        cancel = [row for row in rows if row["code"] == "media_drop_cancelled"]
        assert len(cancel) == 1
        assert cancel[0]["reason"] == "release_outside"
        assert cancel[0]["lifecycle"] == "cancelled"
    finally:
        _dispose(window, qt_application)
        runtime.close()


def test_drop_on_empty_timeline_creates_only_the_video_track_for_a_video_asset(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "preview_project.movix.json",
        "preview_25fps.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert len(timeline.rendered_tracks()) == 0

        target = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert "M1" in str(ghost.get("label"))
        assert "A1" not in str(ghost.get("label"))

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline video-only drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.kind for track in tracks] == [TrackKind.MEDIA]
        assert len(tracks[0].items) == 1
        assert tracks[0].items[0].timeline_range.start == Time.zero()
    finally:
        _dispose(window, qt_application)


def test_drop_on_empty_timeline_creates_only_the_audio_track_for_an_audio_asset(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "audio_only_project.movix.json",
        "av_sync_preview.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.canvas_global_point(Time.seconds(4))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert "M1" in str(ghost.get("label"))
        assert "V1" not in str(ghost.get("label"))

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline audio-only drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.kind for track in tracks] == [TrackKind.MEDIA]
        assert tracks[0].items[0].timeline_range.start == Time.zero()
    finally:
        _dispose(window, qt_application)


def test_drop_on_empty_timeline_time_ruler_creates_nothing(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        # Above the canvas, on the time ruler: never an accepted drop region.
        target = timeline.canvas_global_point(Time.seconds(1), lane_offset=-8)
        media.drag_asset_over(asset_id, (target,))
        assert timeline.placement_ghost() == {}
        media.release_asset_drag(target)
        driver.process_events()
        assert tuple(_session(window).observe().project.timeline.tracks) == ()
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_second_drop_reuses_existing_tracks_without_creating_more(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "preview_project.movix.json",
        "preview_25fps.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first empty-Timeline drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        first_clip = tracks[0].items[0]
        assert first_clip.timeline_range.start == Time.zero()
        first_end = first_clip.timeline_range.end

        # The second drop targets the now-visible Track, never auto-creates
        # again, and appends at the main content EOS (``TE-REQ-113``).
        second_time = first_end + Time.seconds(1)
        second = timeline.lane_global_point(0, second_time)
        media.drag_asset_over(asset_id, (second,))
        second_ghost = timeline.placement_ghost()
        assert second_ghost.get("valid") is True, second_ghost
        media.release_asset_drag(second)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="second drop committed onto the existing Track",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 2
        tracks = state.project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        assert len(tracks[0].items) == 2
        starts = sorted(
            item.timeline_range.start for item in tracks[0].items
        )
        assert starts[0] == Time.zero()
        assert starts[1] == first_end
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_sequential_drops_append_at_main_content_end(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-113``: later drops append at the main content EOS.

    Once the first empty-Timeline drop has auto-created and designated the
    main video Track, the pointer's horizontal position no longer creates a
    gap: every following Media Panel drop lands immediately after the main
    Track's last Clip, and its linked companion shares that program range.
    """

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first empty-Timeline drop committed",
        )
        session = _session(window)
        tracks = session.observe().project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        duration = tracks[0].items[0].timeline_range.duration
        first_end = tracks[0].items[0].timeline_range.end
        projection = timeline.root._render_owner.projection

        # Second drop: pointer inside the first Clip, still appends at EOS.
        second = timeline.lane_global_point(0, Time.seconds(1))
        media.drag_asset_over(asset_id, (second,))
        second_ghost = timeline.placement_ghost()
        assert second_ghost.get("valid") is True, second_ghost
        assert int(second_ghost["x"]) == int(
            first_end.to_fraction() * projection._pixels_per_second
        )
        media.release_asset_drag(second)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="second sequential drop committed",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 2
        tracks = state.project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        assert len(tracks[0].items) == 2
        starts = sorted(item.timeline_range.start for item in tracks[0].items)
        assert starts == [Time.zero(), first_end]
        second_end = first_end + duration

        # The committed append revealed the new Clip, so the next real pointer
        # gesture happens inside the now-visible range; its horizontal position
        # is still irrelevant and the drop appends at the new content EOS.
        visible = (
            timeline.root._accepted_render_envelope.viewport.visible_time_range
        )
        third = timeline.lane_global_point(
            0, visible.start + Time.seconds(1)
        )
        media.drag_asset_over(asset_id, (third,))
        third_ghost = timeline.placement_ghost()
        assert third_ghost.get("valid") is True, third_ghost
        assert int(third_ghost["x"]) == int(
            second_end.to_fraction() * projection._pixels_per_second
        )
        media.release_asset_drag(third)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 3,
            description="third sequential drop committed",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 3
        tracks = state.project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        starts = sorted(item.timeline_range.start for item in tracks[0].items)
        assert starts == [Time.zero(), first_end, second_end]

        # One Undo removes only the last appended Clip.
        timeline.click_undo()
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="undo removes the last appended Clip",
        )
        assert len(session.observe().project.timeline.tracks) == 1
    finally:
        _dispose(window, qt_application)


def test_sequential_append_context_does_not_override_a_secondary_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-113``/``TE-REQ-114``: a hovered secondary Track stays the target.

    The session-only main-Track sequential-append context must never pull a
    drop onto the main content EOS: when the user hovers an existing compatible
    second Video Track the ghost and the commit both use that lane and the exact
    pointer time.
    """

    project_file = _empty_timeline_lane_project(tmp_path, dropped_kind="audio")
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline video drop committed",
        )
        session = _session(window)
        tracks = session.observe().project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        main_id = session.observe().project.sequence.main_media_track_id
        assert main_id == tracks[0].id
        current = driver.root._command_router.snapshot().current_target
        assert current is not None
        assert (
            driver.root._tabs_by_id[current.tab_id].sequential_append_main_track_id
            == main_id
        )

        # The user explicitly adds a second Video Track; the ordinary drop must
        # never auto-create one, but it must resolve the existing one.
        timeline.add_video_track(0)
        driver.process_events()
        visible = timeline.visible_track_ids()
        assert len(visible) == 2
        secondary_id = next(item for item in visible if item != main_id)
        secondary_index = timeline.track_index(secondary_id)
        rendered = timeline.rendered_tracks()

        entries_before_drag = session.observe().editing.history.entry_count

        target = timeline.lane_global_point(secondary_index, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True, ghost
        assert ghost["trackKind"] == "media"
        assert float(ghost["y"]) == float(
            rendered[secondary_index].geometry.y
        )
        assert float(ghost["height"]) == float(
            rendered[secondary_index].geometry.height
        )
        # The exact pointer time is kept; the main content EOS is not used.
        projection = timeline.root._render_owner.projection
        assert int(ghost["x"]) == int(
            2 * projection._pixels_per_second
        )
        assert ghost["timeLabel"] == "2s"
        assert (
            session.observe().editing.history.entry_count
            == entries_before_drag
        )

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, secondary_id)) == 1,
            description="secondary Track drop committed",
        )
        secondary_items = _track_items(window, secondary_id)
        assert secondary_items[0].timeline_range.start == Time.seconds(2)
        assert len(_track_items(window, main_id)) == 1
        assert (
            _track_items(window, main_id)[0].timeline_range.start
            == Time.zero()
        )
        assert (
            session.observe().editing.history.entry_count
            == entries_before_drag + 1
        )
    finally:
        _dispose(window, qt_application)


def test_linked_av_drop_on_secondary_track_after_sequential_append(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-113``/``TE-REQ-114``: the companion targets its unique free lane.

    After a video-only empty-Timeline drop established the main Video Track and
    the sequential-append context, a linked A/V drop on an explicitly added
    second Video Track keeps that lane and resolves the unique free companion
    Audio Track instead of appending the pair at the main content EOS.
    """

    project_file = _empty_timeline_two_asset_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()

        first = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_to("asset-video-only", first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="video-only empty-Timeline drop committed",
        )
        session = _session(window)
        main_id = session.observe().project.sequence.main_media_track_id
        assert main_id is not None

        timeline.add_audio_track(0)
        driver.process_events()
        timeline.add_video_track(0)
        driver.process_events()
        all_tracks = session.observe().project.timeline.tracks
        # ADR-0008: both added Tracks are Media Tracks; the drop targets the
        # explicitly added empty lane, never the main Track's content EOS.
        secondary_id = next(
            track.id
            for track in all_tracks
            if track.id != main_id and not track.items
        )
        secondary_index = timeline.track_index(secondary_id)

        target = timeline.lane_global_point(secondary_index, Time.seconds(2))
        driver.drag_media_asset_over_timeline("asset-linked", target)
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True, ghost
        assert ghost["linked"] is True
        assert ghost["trackKind"] == "media"
        assert int(ghost["x"]) == int(
            2 * timeline.root._render_owner.projection._pixels_per_second
        )

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, secondary_id)) == 1,
            description="linked Clip placed on the second Media Track",
        )
        items = _track_items(window, secondary_id)
        assert len(items) == 1
        assert items[0].timeline_range.start == Time.seconds(2)
        assert {element.kind.value for element in items[0].elements} == {
            "video",
            "audio",
        }
        assert len(_track_items(window, main_id)) == 1
    finally:
        _dispose(window, qt_application)


def test_second_sequential_append_preserves_the_horizontal_viewport(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-SC-031``: a committed append never scrolls back to the left edge.

    The user scrolls the Timeline somewhere inside the first Clip, then drops a
    second Asset on the main Track. The post-commit viewport must stay put or
    reveal the new Clip; it must never jump back toward ``0``.
    """

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.canvas_global_point(Time.seconds(1))
        media.drag_asset_to(asset_id, first)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="first sequential drop committed",
        )
        session = _session(window)
        first_clip = session.observe().project.timeline.tracks[0].items[0]
        first_end = first_clip.timeline_range.end

        for _ in range(6):
            timeline.click_zoom_in()
        if timeline.root._horizontal_scrollbar.isVisible():
            timeline.scroll_horizontal_page(2)
        driver.process_events()
        before_envelope = timeline.root._accepted_render_envelope
        before = before_envelope.viewport.offset_x
        assert before > 0, "precondition: the Timeline must be scrolled right"

        visible = before_envelope.viewport.visible_time_range
        second = timeline.lane_global_point(
            0, visible.start + Time.seconds(1)
        )
        media.drag_asset_to(asset_id, second)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 2,
            description="second sequential drop committed",
        )
        driver.process_events()
        after_envelope = timeline.root._accepted_render_envelope
        after = after_envelope.viewport.offset_x
        assert after > 0
        assert after >= before
        # The committed Clip is now inside the visible horizontal range.
        from movix.ui.viewmodel._timeline_render_projection import (
            TIMELINE_GUTTER_WIDTH,
        )

        projection = timeline.root._render_owner.projection
        layout = timeline.root._calculate_scrollbar_layout(after_envelope)
        visible_scene_width = (
            float(layout.inner_width)
            - float(TIMELINE_GUTTER_WIDTH)
            - 2 * float(after_envelope.viewport.framing_inset_x)
        ) / float(after_envelope.viewport.horizontal_scale)
        new_start_scene = float(first_end.to_fraction()) * float(
            projection._pixels_per_second
        )
        assert float(after) <= new_start_scene <= (
            float(after) + visible_scene_width
        )
        assert session.observe().editing.history.entry_count == 2
    finally:
        _dispose(window, qt_application)


def test_pending_empty_timeline_drop_is_rejected_when_a_track_is_added(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A frozen empty-Timeline plan never lands on a Track added meanwhile."""

    from movix.app import (
        AddTrackCommandPayload,
        CommandId,
        CommandResultStatus,
        WorkspaceCommandInvocation,
    )

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        driver.wait_for(
            lambda: len(media.root.projections) == 1,
            description="Media Panel Asset row",
        )

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_to(asset_id, target)
        driver.process_events()
        runtime = window._tabs_by_id[
            window.workspace.observe().tabs[0].tab_id
        ].source_runtime
        assert runtime.drop_admission_is_pending() is True
        driver.wait_for(
            lambda: bool(held),
            description="empty-Timeline drop probe delivered while pending",
        )

        # A real Router track addition advances the Project revision.
        snapshot = window._command_router.snapshot()
        invocation_target = snapshot.current_target
        assert invocation_target is not None
        added = window._command_router.dispatch(
            WorkspaceCommandInvocation(
                "add-track-while-pending",
                CommandId.EDIT_ADD_TRACK,
                snapshot.workspace_revision,
                target=invocation_target,
                payload=AddTrackCommandPayload(kind=TrackKind.MEDIA, name="M1"),
            )
        )
        assert added.status is CommandResultStatus.EXECUTED

        # The late fresh delivery must be rejected as stale, not re-targeted.
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        tracks = state.project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        assert len(tracks[0].items) == 0
        assert len(timeline.rendered_card_keys()) == 0
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_ghost_and_commit_use_the_explicit_source_range(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The empty-canvas ghost width must match the committed source range."""

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        source = driver.source_monitor()
        for _ in range(3):
            source.step_next_frame()
        source.mark_in()
        for _ in range(3):
            source.step_next_frame()
        source.mark_out()
        driver.process_events()
        explicit = source.source_range()
        assert explicit is not None and explicit.duration > Time.zero()

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True, ghost
        projection = timeline.root._render_owner.projection
        expected_width = max(
            24.0,
            float(explicit.duration.to_fraction())
            * projection._pixels_per_second,
        )
        assert float(ghost["width"]) == expected_width

        media.release_asset_drag(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="explicit-range empty-Timeline drop committed",
        )
        tracks = _session(window).observe().project.timeline.tracks
        assert [track.name for track in tracks] == ["M1"]
        clip = tracks[0].items[0]
        assert clip.timeline_range.duration == explicit.duration
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
    finally:
        _dispose(window, qt_application)


def test_empty_timeline_unprovable_range_shows_an_invalid_ghost(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A drop whose source range cannot be proven never shows a legal ghost."""

    project_file = _empty_timeline_from_fixture(
        tmp_path,
        "linked_av_project.movix.json",
        "av_multistream.mp4",
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = next(
            projection.asset_id
            for projection in media.root.projections
            if projection.asset_id == "asset-main"
        )

        target = timeline.canvas_global_point(Time.seconds(2))
        media.drag_asset_over(asset_id, (target,))
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is False

        media.release_asset_drag(target)
        driver.process_events()
        assert tuple(_session(window).observe().project.timeline.tracks) == ()
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def _preview(widget: Any) -> Any:
    from PySide6.QtWidgets import QWidget

    return widget.window().findChild(QWidget, "movix-media-drag-preview")


def _preview_children(widget: Any) -> tuple[Any, ...]:
    from PySide6.QtWidgets import QWidget

    return tuple(
        widget.window().findChildren(QWidget, "movix-media-drag-preview")
    )


def test_drag_preview_appears_past_threshold_and_follows_the_pointer(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Armed feedback, never a pre-threshold side effect."""

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.wait_for_thumbnail(asset_id, "ready", timeout_ms=15_000)
        projection = media.row(asset_id)
        artifact = projection.thumbnail_artifact
        assert artifact is not None

        card = media.card(asset_id)
        start = card.rect().center()
        below = card.mapToGlobal(
            start + QPoint(max(0, QApplication.startDragDistance() - 2), 0)
        )
        threshold = card.mapToGlobal(
            start + QPoint(QApplication.startDragDistance() + 8, 0)
        )
        moved = card.mapToGlobal(
            start + QPoint(QApplication.startDragDistance() + 68, 0)
        )

        # Press plus a sub-threshold move only selects; nothing floats yet.
        media.press_asset(asset_id)
        media.move_asset_drag(below)
        assert timeline.media_drag_active() is False
        assert media.drag_preview_visible() is False
        assert len(_preview_children(media.root)) == 1

        # Crossing the existing start distance arms the drag and shows the card.
        media.move_asset_drag(threshold)
        assert timeline.media_drag_active() is True
        assert media.drag_preview_visible() is True
        preview = _preview(media.root)
        assert preview is not None
        assert media.drag_preview_asset_id() == asset_id
        # It reuses the exact representative artifact object, not a copy.
        assert preview.content.thumbnail_artifact is artifact
        rendered_name = " ".join(media.drag_preview_name_text().split())
        assert " ".join(projection.name.split()).startswith(
            rendered_name.rstrip("\u2026")
        )
        first = media.drag_preview_global_top_left()

        # The card follows the pointer while the button is still held.
        media.move_asset_drag(moved)
        second = media.drag_preview_global_top_left()
        assert second.x() - first.x() == 60
        assert not preview.frameGeometry().contains(moved)

        media.release_asset_drag(moved)
        assert timeline.media_drag_active() is False
        assert media.drag_preview_visible() is False
        assert preview.content is None
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_pointer_card_yields_to_clip_ghost_across_quick_window(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The embedded window owns the Clip ghost; release clears both."""

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.media_drag_active() is True
        # The editing canvas owns feedback: the pointer card yields to the
        # single Clip-shaped placement ghost but keeps its frozen snapshot.
        assert media.drag_preview_visible() is False
        assert timeline.placement_ghost().get("active") is True
        preview = _preview(media.root)
        assert preview is not None
        assert preview.content is not None

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="cross-native-window drop committed",
        )
        assert timeline.media_drag_active() is False
        assert media.drag_preview_visible() is False
        assert preview.content is None
        assert timeline.placement_ghost() == {}
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_leaving_timeline_restores_the_preview_and_escape_clears_it(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Leaving the canvas restores the card; ending the drag releases it."""

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert media.drag_preview_visible() is False
        assert timeline.placement_ghost().get("active") is True

        # Leaving the Timeline hides the placement ghost but the Material drag
        # stays armed, so the follow-pointer card is restored.
        timeline.send_media_drag_leave()
        assert timeline.placement_ghost() == {}
        assert timeline.media_drag_active() is True
        assert media.drag_preview_visible() is True

        timeline.cancel_media_drag_with_escape()
        assert timeline.media_drag_active() is False
        assert media.drag_preview_visible() is False
        assert timeline.placement_ghost() == {}
        assert _preview(media.root).content is None
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_drag_preview_freezes_the_asset_when_a_thumbnail_arrives_late(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A panel refresh cannot swap the Asset shown on the floating card."""

    from fractions import Fraction

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt._media_panel_grid import _MediaCardContent

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        media.wait_for_thumbnail(asset_id, "ready", timeout_ms=15_000)
        projection = media.row(asset_id)
        artifact = projection.thumbnail_artifact
        assert artifact is not None

        card = media.card(asset_id)
        start = card.rect().center()
        point = card.mapToGlobal(
            start + QPoint(QApplication.startDragDistance() + 8, 0)
        )
        media.press_asset(asset_id)
        media.move_asset_drag(point)
        assert media.drag_preview_visible() is True
        preview = _preview(media.root)
        assert preview is not None
        assert preview.content.asset_id == asset_id
        assert preview.content.thumbnail_artifact is artifact
        frozen_name = preview.content.name

        # A late delivery refreshes the panel card for the same identity; the
        # armed drag must keep its frozen snapshot and never swap material.
        refreshed = _MediaCardContent(
            asset_id=asset_id,
            name=f"{frozen_name} (late)",
            secondary_text="refreshed",
            status_token="match",
            status_text="Match",
            placeholder_token="video",
            thumbnail_artifact=None,
            display_aspect_ratio=Fraction(1, 1),
            accessible_text="refreshed",
            tooltip="refreshed",
        )
        media.root.asset_view.set_contents(
            (refreshed,),
            selected_asset_id=asset_id,
        )
        driver.process_events()
        assert media.drag_preview_visible() is True
        assert preview.asset_id == asset_id
        assert preview.content.thumbnail_artifact is artifact
        assert preview.content.name == frozen_name
        assert timeline.media_drag_active() is True

        media.release_asset_drag(point)
        assert media.drag_preview_visible() is False
        assert preview.content is None
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def test_drag_region_switches_pointer_card_and_clip_ghost(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Outside the canvas the pointer card follows; on it the ghost wins."""

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        card = media.card(asset_id)
        start = card.rect().center()
        outside = card.mapToGlobal(start)
        threshold = card.mapToGlobal(
            start + QPoint(QApplication.startDragDistance() + 8, 0)
        )

        media.press_asset(asset_id)
        media.move_asset_drag(threshold)
        assert timeline.media_drag_active() is True
        assert media.drag_preview_visible() is True
        assert timeline.placement_ghost() == {}
        preview = _preview(media.root)
        assert preview is not None
        frozen_content = preview.content
        assert frozen_content is not None

        # Enter the editing canvas: the single Clip-shaped ghost owns feedback
        # and the pointer card is hidden without dropping its snapshot.
        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.move_media_drag_over_timeline(target)
        assert media.drag_preview_visible() is False
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        assert ghost.get("themeToken") == "video_clip"
        assert ghost.get("linked") is True
        assert ghost.get("trackKind") == "media"
        assert ghost.get("emptyTimeline") is False
        assert timeline.placement_ghost_count() == 1

        # The rendered ghost reuses the card theme and reflects duration/zoom.
        geometry = timeline.placement_ghost_geometry()
        envelope = timeline.root._input_envelope()
        scale = envelope.viewport_visual.scale_x
        ruler_height = float(envelope.snapshot.ruler.geometry.height)
        assert geometry["visible"] is True
        assert geometry["valid"] is True
        assert geometry["linked"] is True
        assert geometry["themeToken"] == "video_clip"
        assert geometry["width"] == pytest.approx(
            float(ghost["width"]) * scale
        )
        held = dict(timeline.qml_root.property("mediaDragVisual"))
        assert geometry["x"] == pytest.approx(float(held["x"]) * scale)
        assert geometry["y"] == pytest.approx(float(held["y"]) - ruler_height)
        frame = timeline.move_placement_previews()[0]
        assert frame["x"] == ghost["x"]
        assert frame["y"] == ghost["y"]
        assert geometry["height"] == pytest.approx(float(ghost["height"]))

        # Leaving the canvas restores the exact frozen card, not a new one.
        media.move_asset_drag(outside)
        assert media.drag_preview_visible() is True
        assert preview.content is frozen_content
        assert timeline.media_drop_placement() is None
        assert timeline.placement_ghost() == {}
        assert timeline.placement_ghost_geometry()["visible"] is False

        # Re-entering shows the Clip ghost again, and one release commits once.
        target = timeline.lane_global_point(0, Time.seconds(3))
        driver.move_media_drag_over_timeline(target)
        assert media.drag_preview_visible() is False
        assert timeline.placement_ghost().get("active") is True
        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="region-switch drop committed once",
        )
        assert _session(window).observe().editing.history.entry_count == 1
        assert media.drag_preview_visible() is False
        assert preview.content is None
        assert timeline.placement_ghost() == {}
    finally:
        _dispose(window, qt_application)


def test_drag_region_audio_lane_linked_ghost_uses_composite_theme(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A linked A/V ghost matches the committed Video-primary composite card."""

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        card = media.card(asset_id)
        start = card.rect().center()

        media.press_asset(asset_id)
        media.move_asset_drag(
            card.mapToGlobal(
                start + QPoint(QApplication.startDragDistance() + 8, 0)
            )
        )
        target = timeline.lane_global_point(1, Time.seconds(3))
        driver.move_media_drag_over_timeline(target)
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert ghost.get("trackKind") == "media"
        assert ghost.get("linked") is True
        assert ghost.get("themeToken") == "video_clip"
        assert timeline.placement_ghost_geometry()["themeToken"] == "video_clip"
        assert media.drag_preview_visible() is False

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="audio-lane linked drop committed",
        )
        assert _session(window).observe().editing.history.entry_count == 1
        envelope = timeline.root._input_envelope()
        assert len(envelope.snapshot.cards) == 1
    finally:
        _dispose(window, qt_application)


def test_drag_region_invalid_lane_hides_pointer_card_and_keeps_blocker(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A locked lane shows the forbidden Clip ghost and hides the card."""

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        timeline.toggle_track_lock(0)
        driver.process_events()
        history_before = _session(window).observe().editing.history.entry_count

        card = media.card(asset_id)
        start = card.rect().center()
        outside = card.mapToGlobal(start)
        media.press_asset(asset_id)
        media.move_asset_drag(
            card.mapToGlobal(
                start + QPoint(QApplication.startDragDistance() + 8, 0)
            )
        )
        assert media.drag_preview_visible() is True

        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.move_media_drag_over_timeline(target)
        assert media.drag_preview_visible() is False
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is False
        assert ghost.get("blockerCode")
        geometry = timeline.placement_ghost_geometry()
        assert geometry["visible"] is True
        assert geometry["valid"] is False

        # Leaving the canvas restores the pointer card; the rejected release
        # still uses the existing structured blocker path and mutates nothing.
        media.move_asset_drag(outside)
        assert media.drag_preview_visible() is True
        driver.move_media_drag_over_timeline(target)
        driver.release_media_drag_at(target)
        driver.process_events()
        history_after = _session(window).observe().editing.history.entry_count
        assert history_after == history_before
        assert len(_track_items(window, "v1")) == 0
        assert timeline.placement_ghost() == {}
        assert media.drag_preview_visible() is False
    finally:
        _dispose(window, qt_application)


def test_drag_region_empty_timeline_reuses_auto_create_ghost(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The empty-Timeline canvas swaps the card for the Clip ghost."""

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    project_file = _empty_timeline_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        card = media.card(asset_id)
        start = card.rect().center()
        outside = card.mapToGlobal(start)

        media.press_asset(asset_id)
        media.move_asset_drag(
            card.mapToGlobal(
                start + QPoint(QApplication.startDragDistance() + 8, 0)
            )
        )
        assert media.drag_preview_visible() is True

        target = timeline.canvas_global_point(Time.seconds(2))
        driver.move_media_drag_over_timeline(target)
        assert media.drag_preview_visible() is False
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        assert ghost.get("emptyTimeline") is True
        assert ghost.get("themeToken") == "video_clip"
        assert ghost.get("linked") is True
        assert "M1" in str(ghost.get("label"))
        assert "A1" not in str(ghost.get("label"))
        assert timeline.placement_ghost_count() == 1
        # Still no real Track or Clip while dragging.
        assert not _session(window).observe().project.timeline.tracks
        assert _session(window).observe().editing.history.entry_count == 0

        # The time ruler is not a drop region: the pointer card stays.
        ruler_target = timeline.canvas_global_point(
            Time.seconds(2),
            lane_offset=-8,
        )
        driver.move_media_drag_over_timeline(ruler_target)
        assert media.drag_preview_visible() is True
        assert timeline.placement_ghost() == {}

        # Re-enter the canvas and release: the same transaction creates tracks.
        driver.move_media_drag_over_timeline(target)
        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="empty-Timeline region drop committed once",
        )
        state = _session(window).observe()
        assert state.editing.history.entry_count == 1
        assert [track.name for track in state.project.timeline.tracks] == [
            "M1",
        ]
        assert media.drag_preview_visible() is False
    finally:
        _dispose(window, qt_application)


def test_drag_region_zoom_scroll_and_escape_clean_up(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Zoom/scroll keep the ghost aligned; Escape clears both feedbacks."""

    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication

    project_file = _empty_sequence_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        card = media.card(asset_id)
        start = card.rect().center()
        outside = card.mapToGlobal(start)

        scale_before = timeline.root._input_envelope().viewport_visual.scale_x
        for _ in range(6):
            timeline.click_zoom_in()
        if timeline.root._horizontal_scrollbar.isVisible():
            timeline.scroll_horizontal_steps(5)
        driver.process_events()
        scale_after = timeline.root._input_envelope().viewport_visual.scale_x
        assert scale_after != scale_before

        media.press_asset(asset_id)
        media.move_asset_drag(
            card.mapToGlobal(
                start + QPoint(QApplication.startDragDistance() + 8, 0)
            )
        )
        assert media.drag_preview_visible() is True

        target = timeline.lane_global_point(0, Time.seconds(4))
        driver.move_media_drag_over_timeline(target)
        assert media.drag_preview_visible() is False
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True and ghost.get("valid") is True
        geometry = timeline.placement_ghost_geometry()
        assert geometry["width"] == pytest.approx(
            float(ghost["width"]) * scale_after
        )

        media.move_asset_drag(outside)
        assert media.drag_preview_visible() is True
        assert timeline.placement_ghost() == {}

        driver.move_media_drag_over_timeline(target)
        assert media.drag_preview_visible() is False
        timeline.cancel_media_drag_with_escape()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert timeline.placement_ghost_geometry()["visible"] is False
        assert media.drag_preview_visible() is False
        assert _preview(media.root).content is None
        assert _session(window).observe().editing.history.entry_count == 0
    finally:
        _dispose(window, qt_application)


def _multi_track_project(
    tmp_path: Path,
    tracks: tuple[tuple[str, str, str, bool], ...],
    *,
    filename: str = "drop-multi-track.movix.json",
    media: str = "av_sync_preview.mp4",
    video_only: bool = False,
    audio_only: bool = False,
) -> Path:
    """Build a real project with an explicit ordered Track set.

    ``TE-REQ-052A``/``TE-SC-031``: the vertical drop target is decided by the
    mouse lane, so the tests need multiple Video/Audio Tracks and an explicit
    locked flag. One Asset is copied next to the project, exactly like the other
    drop fixtures. ``video_only``/``audio_only`` drop the other Asset component
    so a single-lane Asset can be hovered across several lanes.
    """

    if video_only and audio_only:
        raise ValueError("video_only and audio_only are mutually exclusive")
    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["timeline"]["tracks"] = [
        {
            "id": track_id,
            "name": name,
            # ADR-0008: one ``MEDIA`` TrackKind hosts both video and audio
            # Elements, so every lane built here is a Media Track; a Caption
            # lane owns cues and is never a Clip target.
            "kind": "caption" if kind == "caption" else "media",
            "locked": locked,
            "sync_locked": True,
            "muted": False,
            "soloed": False,
            "audio_level_db": {"numerator": 0, "denominator": 1},
            "metadata": {},
            "items": [],
            "caption": _caption_payload() if kind == "caption" else None,
            "graphics": None,
        }
        for track_id, name, kind, locked in tracks
    ]
    dropped_kind = (
        "audio" if video_only else "video" if audio_only else None
    )
    if dropped_kind is not None:
        for asset in data["assets"]:
            dropped_ids = {
                stream["id"]
                for stream in asset["streams"]
                if stream["kind"] == dropped_kind
            }
            asset["streams"] = [
                stream
                for stream in asset["streams"]
                if stream["kind"] != dropped_kind
            ]
            asset["confirmed_stream_ids"] = [
                stream_id
                for stream_id in asset["confirmed_stream_ids"]
                if stream_id not in dropped_ids
            ]
    target = tmp_path / filename
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


_TWO_VIDEO_ONE_AUDIO = (
    ("v1", "V1", "video", False),
    ("v2", "V2", "video", False),
    ("a1", "A1", "audio", False),
)


def test_multi_track_ghost_moves_across_video_tracks_and_commits_on_target(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-052A``: the vertical lane picks the directly placed Track."""

    project_file = _multi_track_project(
        tmp_path,
        _TWO_VIDEO_ONE_AUDIO,
        video_only=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        assert timeline.visible_track_ids() == ("v1", "v2", "a1")

        first = timeline.lane_global_point(0, Time.seconds(4))
        driver.drag_media_asset_over_timeline(asset_id, first)
        tracks = timeline.rendered_tracks()
        ghost_first = timeline.placement_ghost()
        assert ghost_first["valid"] is True
        assert ghost_first["trackKind"] == "media"
        assert float(ghost_first["y"]) == float(tracks[0].geometry.y)
        assert float(ghost_first["height"]) == float(tracks[0].geometry.height)

        second = timeline.lane_global_point(1, Time.seconds(6))
        driver.move_media_drag_over_timeline(second)
        ghost_second = timeline.placement_ghost()
        assert ghost_second["valid"] is True
        assert float(ghost_second["y"]) == float(tracks[1].geometry.y)
        assert ghost_second["timeLabel"] == "6s"
        # Hovering across Tracks still writes no Project/history/Clip.
        assert len(_track_items(window, "v1")) == 0
        assert len(_track_items(window, "v2")) == 0
        assert _session(window).observe().editing.history.entry_count == 0

        driver.release_media_drag_at(second)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "v2")) == 1,
            description="drop committed on the second video Track",
        )
        items = _track_items(window, "v2")
        assert items[0].timeline_range.start == Time.seconds(6)
        assert len(_track_items(window, "v1")) == 0
        assert len(_track_items(window, "a1")) == 0
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_multi_track_vertical_switch_commits_on_the_hovered_media_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """ADR-0008: the hovered MEDIA Track is the single composite drop target."""

    project_file = _multi_track_project(
        tmp_path,
        (("v1", "V1", "video", False), ("a1", "A1", "audio", False)),
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        tracks = timeline.rendered_tracks()

        first = timeline.lane_global_point(0, Time.seconds(2))
        second = timeline.lane_global_point(1, Time.seconds(5))
        driver.drag_media_asset_over_timeline(asset_id, first)
        first_ghost = timeline.placement_ghost()
        assert first_ghost["valid"] is True
        assert first_ghost["trackKind"] == "media"
        assert float(first_ghost["y"]) == float(tracks[0].geometry.y)

        driver.move_media_drag_over_timeline(second)
        ghost = timeline.placement_ghost()
        assert ghost["valid"] is True
        assert ghost["trackKind"] == "media"
        assert ghost["linked"] is True
        assert float(ghost["y"]) == float(tracks[1].geometry.y)
        assert ghost["timeLabel"] == "5s"
        assert _session(window).observe().editing.history.entry_count == 0

        driver.release_media_drag_at(second)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "a1")) == 1,
            description="drop committed on the second Media Track",
        )
        assert _track_items(window, "v1") == ()
        clip = _track_items(window, "a1")[0]
        assert clip.timeline_range.start == Time.seconds(5)
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_disabled_patch_blocks_its_lane_across_media_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An explicitly disabled component is never promised by the ghost."""

    project_file = _multi_track_project(
        tmp_path,
        (("v1", "V1", "video", False), ("a1", "A1", "audio", False)),
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        source = driver.source_monitor()
        asset_id = media.root.projections[0].asset_id
        media.double_click_asset(asset_id)
        driver.process_events()
        driver.wait_for(
            lambda: source.patch_enabled("video"),
            description="video source patch enabled",
        )
        source.select_patch_target("video", "v1")
        driver.wait_for(
            lambda: source.patch_enabled("audio"),
            description="audio source patch enabled",
        )
        source.select_patch_target("audio", "a1")
        driver.wait_for(
            lambda: source.patch_is_ready(),
            description="source patch ready",
        )
        source.toggle_source_patch("audio")
        driver.process_events()
        assert not source.patch_enabled("audio")

        # An explicitly disabled Audio component is never promised: the ghost
        # is a legal Video-only composite Clip on the hovered Media lane.
        target = timeline.lane_global_point(0, Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost["valid"] is True
        assert ghost["linked"] is False
        assert ghost["trackKind"] == "media"

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "v1")) == 1,
            description="video-only composite drop committed",
        )
        assert _session(window).observe().editing.history.entry_count == 1
        items = _track_items(window, "v1")
        assert len(items) == 1
        assert {element.kind.value for element in items[0].elements} == {
            "video"
        }
        assert _track_items(window, "a1") == ()
    finally:
        _dispose(window, qt_application)


def test_locked_second_track_blocks_but_first_lane_stays_legal(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A locked lane reports its own blocker without re-targeting the drop."""

    project_file = _multi_track_project(
        tmp_path,
        (
            ("v1", "V1", "video", False),
            ("v2", "V2", "video", True),
            ("a1", "A1", "audio", False),
        ),
        video_only=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        locked_lane = timeline.lane_global_point(1, Time.seconds(5))
        driver.drag_media_asset_over_timeline(asset_id, locked_lane)
        locked_ghost = timeline.placement_ghost()
        assert locked_ghost["valid"] is False
        assert locked_ghost["blockerCode"] == "target_locked"

        first_lane = timeline.lane_global_point(0, Time.seconds(5))
        driver.move_media_drag_over_timeline(first_lane)
        assert timeline.placement_ghost()["valid"] is True

        driver.release_media_drag_at(locked_lane)
        driver.process_events()
        for _ in range(20):
            driver.process_events()
        assert _session(window).observe().editing.history.entry_count == 0
        assert len(_track_items(window, "v1")) == 0
        assert len(_track_items(window, "v2")) == 0
    finally:
        _dispose(window, qt_application)


def test_multi_track_drop_after_zoom_and_scroll_lands_on_the_target(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Zoom/scroll keep the vertical target and the exact frame time honest."""

    project_file = _multi_track_project(
        tmp_path,
        _TWO_VIDEO_ONE_AUDIO,
        video_only=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        scale_before = timeline.root._input_envelope().viewport_visual.scale_x
        for _ in range(5):
            timeline.click_zoom_in()
        if timeline.root._horizontal_scrollbar.isVisible():
            timeline.scroll_horizontal_steps(4)
        driver.process_events()
        assert (
            timeline.root._input_envelope().viewport_visual.scale_x
            != scale_before
        )

        first = timeline.lane_global_point(0, Time.seconds(4))
        target = timeline.lane_global_point(1, Time.seconds(4))
        driver.drag_media_asset_over_timeline(asset_id, first)
        driver.move_media_drag_over_timeline(target)
        ghost = timeline.placement_ghost()
        assert ghost["valid"] is True
        assert float(ghost["y"]) == float(
            timeline.rendered_tracks()[1].geometry.y
        )

        driver.release_media_drag_at(target)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "v2")) == 1,
            description="zoomed cross-track drop committed",
        )
        assert (
            _track_items(window, "v2")[0].timeline_range.start
            == Time.seconds(4)
        )
        assert len(_track_items(window, "v1")) == 0
    finally:
        _dispose(window, qt_application)


def test_multi_track_drag_escape_after_crossing_tracks_is_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Escape after a cross-Track move clears the ghost and writes nothing."""

    project_file = _multi_track_project(
        tmp_path,
        _TWO_VIDEO_ONE_AUDIO,
        video_only=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        first = timeline.lane_global_point(0, Time.seconds(3))
        second = timeline.lane_global_point(1, Time.seconds(7))
        driver.drag_media_asset_over_timeline(asset_id, first)
        driver.move_media_drag_over_timeline(second)
        assert timeline.placement_ghost()["valid"] is True

        timeline.cancel_media_drag_with_escape()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert _session(window).observe().editing.history.entry_count == 0
        for track_id in ("v1", "v2", "a1"):
            assert len(_track_items(window, track_id)) == 0
    finally:
        _dispose(window, qt_application)


def test_multi_track_drop_undo_redo_and_save_reopen_keep_the_target(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A cross-Track composite drop is one undoable, persisted transaction."""

    project_file = _multi_track_project(tmp_path, _TWO_VIDEO_ONE_AUDIO)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)

        target = timeline.lane_global_point(
            timeline.track_index("v2"), Time.seconds(3)
        )
        driver.drag_media_asset_across_timeline(asset_id, (target,))
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "v2")) == 1,
            description="composite Clip placed on V2",
        )
        clip_id = _track_items(window, "v2")[0].id
        assert _track_items(window, "v2")[0].timeline_range.start == (
            Time.seconds(3)
        )

        timeline.click_undo()
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "v2")) == 0,
            description="undo removes the cross-Track clip",
        )
        # A pre-existing Track is never removed by a Clip-only Undo.
        assert tuple(
            track.id for track in session.observe().project.timeline.tracks
        ) == ("v1", "v2", "a1")

        timeline.click_redo()
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "v2")) == 1,
            description="redo restores the composite clip",
        )
        assert _track_items(window, "v2")[0].id == clip_id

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
        assert [track.name for track in reopened.timeline.tracks] == [
            "V1",
            "V2",
            "A1",
        ]
        reopened_video = tuple(reopened.timeline.get_track("v2").items)
        assert [item.id for item in reopened_video] == [clip_id]
        assert reopened_video[0].timeline_range.start == Time.seconds(3)
        assert {element.kind.value for element in reopened_video[0].elements} == {
            "video",
            "audio",
        }
    finally:
        _dispose(window, qt_application)


def test_audio_only_asset_switches_between_two_media_tracks(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An audio-only Asset follows the hovered MEDIA Track and only that one."""

    project_file = _multi_track_project(
        tmp_path,
        (
            ("v1", "V1", "video", False),
            ("a1", "A1", "audio", False),
            ("a2", "A2", "audio", False),
        ),
        audio_only=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        tracks = timeline.rendered_tracks()

        # ADR-0008: a MEDIA Track accepts any Element mix, so an audio-only
        # Asset is legal on every MEDIA lane, not just the old Audio lane.
        first_lane = timeline.lane_global_point(
            timeline.track_index("v1"), Time.seconds(2)
        )
        driver.drag_media_asset_over_timeline(asset_id, first_lane)
        first_ghost = timeline.placement_ghost()
        assert first_ghost["valid"] is True
        assert first_ghost["trackKind"] == "media"
        assert float(first_ghost["y"]) == float(tracks[0].geometry.y)

        second_lane = timeline.lane_global_point(
            timeline.track_index("a1"), Time.seconds(2)
        )
        driver.move_media_drag_over_timeline(second_lane)
        middle_ghost = timeline.placement_ghost()
        assert middle_ghost["valid"] is True
        assert float(middle_ghost["y"]) == float(tracks[1].geometry.y)

        third_lane = timeline.lane_global_point(
            timeline.track_index("a2"), Time.seconds(5)
        )
        driver.move_media_drag_over_timeline(third_lane)
        third_ghost = timeline.placement_ghost()
        assert third_ghost["valid"] is True
        assert float(third_ghost["y"]) == float(tracks[2].geometry.y)
        assert third_ghost["timeLabel"] == "5s"
        assert _session(window).observe().editing.history.entry_count == 0

        driver.release_media_drag_at(third_lane)
        _wait_cards(
            driver,
            lambda: len(_track_items(window, "a2")) == 1,
            description="audio-only drop committed on the third Media lane",
        )
        clip = _track_items(window, "a2")[0]
        assert clip.timeline_range.start == Time.seconds(5)
        assert {element.kind.value for element in clip.elements} == {"audio"}
        assert _track_items(window, "a1") == ()
        assert _track_items(window, "v1") == ()
        assert _session(window).observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


# ---------------------------------------------------------------------------
# TE-REQ-115 -- TE-REQ-119: Media Panel drop on the new-Track canvas
# ---------------------------------------------------------------------------
def _main_track_project(
    tmp_path: Path,
    *,
    filename: str = "drop-new-track.movix.json",
    media: str = "av_sync_preview.mp4",
    main_track_id: str | None = "v1",
    add_video_only_asset: bool = False,
    add_audio_only_asset: bool = False,
    add_secondary_video_track: bool = False,
    clear_audio_items: bool = False,
    lock_audio_track: bool = False,
) -> Path:
    """The base fixture keeps its content and gains an explicit main Track.

    ``TE-REQ-115``--``TE-REQ-117``: the new-Track canvas tests need a real
    non-empty Timeline with existing Clips, an explicit main video Track and an
    optional single-component Asset to drag.
    """

    if add_video_only_asset and add_audio_only_asset:
        raise ValueError("only one single-component Asset can be added")
    shutil.copy2((_FIXTURES / media).resolve(), tmp_path / media)
    with open(
        _FIXTURES / "av_sync_preview_project.movix.json",
        "r",
        encoding="utf-8",
    ) as handle:
        data = json.load(handle)
    data["sequence"]["main_media_track_id"] = main_track_id
    if add_secondary_video_track:
        data["timeline"]["tracks"].insert(
            1,
            {
                "id": "v2",
                "name": "V2",
                "kind": "media",
                "locked": False,
                "sync_locked": True,
                "muted": False,
                "soloed": False,
                "audio_level_db": {"numerator": 0, "denominator": 1},
                "metadata": {},
                "items": [],
                "caption": None,
                "graphics": None,
            },
        )
    if clear_audio_items:
        for track in data["timeline"]["tracks"]:
            if track["kind"] == "audio":
                track["items"] = []
    if lock_audio_track:
        for track in data["timeline"]["tracks"]:
            if track["kind"] == "audio":
                track["locked"] = True
    stripped_kind = (
        "audio"
        if add_video_only_asset
        else "video"
        if add_audio_only_asset
        else None
    )
    if stripped_kind is not None:
        kept_kind = "video" if stripped_kind == "audio" else "audio"
        source = data["assets"][0]
        extra = json.loads(json.dumps(source))
        extra["id"] = f"{kept_kind}-only-asset"
        extra["name"] = (
            "Video only" if kept_kind == "video" else "Audio only"
        )
        extra["streams"] = [
            stream
            for stream in extra["streams"]
            if stream["kind"] != stripped_kind
        ]
        extra["confirmed_stream_ids"] = [
            stream["id"] for stream in extra["streams"]
        ]
        data["assets"].append(extra)
    target = tmp_path / filename
    with open(target, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return target


def _asset_id_named(media: Any, name: str) -> str:
    return next(
        projection.asset_id
        for projection in media.root.projections
        if projection.name == name
    )


def test_new_track_canvas_video_only_drop_lands_at_the_exact_pointer_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-SC-043``: an existing main Track plus Video-only material at 2s."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        zoom_before = timeline.viewport_scale()
        main_before = session.observe().project.sequence.main_media_track_id
        assert main_before == "v1"
        assert timeline.visible_track_ids() == ("v1", "a1")
        video_items_before = _track_items(window, "v1")

        target = timeline.new_track_canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("active") is True
        assert ghost.get("valid") is True
        assert ghost.get("newTrack") is True
        assert ghost.get("emptyTimeline") is False
        assert ghost.get("trackKind") == "media"
        assert timeline.placement_ghost_new_track_hint_visible() is True
        assert int(ghost["x"]) == 2 * timeline.pixels_per_second()
        # The candidate frame marks the real presentation slot, independently
        # of the held card's pointer y: a new video-bearing Media lane is
        # appended to the canonical bottom-to-top layer order, so it becomes the
        # top video layer and the first lane of the video band (TE-REQ-014A).
        tracks = timeline.rendered_tracks()
        assert timeline.visible_track_ids()[0] == "v1"
        assert float(ghost["y"]) == float(tracks[0].geometry.y)
        assert timeline.placement_ghost_count() == 1
        # Hovering writes no Project, history, Clip or Track.
        hovered = session.observe()
        assert hovered.editing.history.entry_count == 0
        assert len(hovered.project.timeline.tracks) == 2
        assert _track_items(window, "v1") == video_items_before

        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="new secondary Video Track committed",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        # The main Track identity and content are untouched.
        assert state.project.sequence.main_media_track_id == "v1"
        assert _track_items(window, "v1") == video_items_before
        created = [
            track
            for track in state.project.timeline.tracks
            if track.id not in ("v1", "a1")
        ]
        assert len(created) == 1
        new_track = created[0]
        assert new_track.kind is TrackKind.MEDIA
        assert len(new_track.items) == 1
        assert new_track.items[0].timeline_range.start == Time.seconds(2)
        # A video-bearing Media lane is appended to the canonical layer order,
        # so it is the top video layer and displays first in the video band;
        # the empty A1 lane stays in the audio band below it (TE-REQ-014A). The
        # Project order is untouched.
        assert timeline.visible_track_ids() == (
            new_track.id,
            "v1",
            "a1",
        )
        assert [
            track.id for track in state.project.timeline.tracks
        ] == ["v1", "a1", new_track.id]
        assert timeline.root.selected_clip_id == new_track.items[0].id
        assert timeline.viewport_scale() == zoom_before
        assert timeline.placement_ghost() == {}

        # One Undo removes the content and the Track it required; Redo restores
        # the exact identity and order.
        timeline.click_undo()
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 2,
            description="undo removes the created Track",
        )
        assert _session(window).observe().project.sequence.main_media_track_id == (
            "v1"
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="redo restores the created Track",
        )
        redone = _session(window).observe().project.timeline
        assert [track.name for track in redone.tracks] == [
            "V1",
            "A1",
            new_track.name,
        ]
        assert redone.get_track(new_track.id).items[0].id == new_track.items[0].id

        # Save/Reopen keeps the Track, its order and the Clip time.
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
        assert [track.name for track in reopened.timeline.tracks] == [
            "V1",
            "A1",
            new_track.name,
        ]
        assert reopened.sequence.main_media_track_id == "v1"
        assert (
            reopened.timeline.get_track(new_track.id).items[0].timeline_range.start
            == Time.seconds(2)
        )
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_release_keeps_the_published_ghost_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-SC-043``/``TE-REQ-117``: release must not move the promised Clip.

    The user previews a Video-only Track-creating drop at 2s, then releases at a
    point that the platform handoff resolves to a different frame time in the
    same new-Track canvas. The committed Clip must stay at the exact time the
    placement ghost published, not at the re-derived release time.
    """

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        main_before = session.observe().project.sequence.main_media_track_id
        video_items_before = _track_items(window, "v1")

        preview = timeline.new_track_canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, preview)
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert ghost.get("newTrack") is True
        assert ghost.get("timeLabel") == "2s"
        assert timeline.media_drop_placement().at == Time.seconds(2)

        # Release at a different new-Track canvas point (0s) without another
        # hover: the platform-owned release position must never re-derive a
        # time the ghost did not show.
        driver.release_media_drag_at(
            timeline.new_track_canvas_global_point(Time.zero())
        )
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="new secondary Video Track committed",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert state.project.sequence.main_media_track_id == main_before
        assert _track_items(window, "v1") == video_items_before
        created = [
            track
            for track in state.project.timeline.tracks
            if track.id not in ("v1", "a1")
        ]
        assert len(created) == 1
        assert created[0].items[0].timeline_range.start == Time.seconds(2)
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_linked_av_release_keeps_the_published_ghost_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-SC-044``: the composite Clip keeps the published ghost time."""

    project_file = _main_track_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)

        preview = timeline.new_track_canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, preview)
        ghost = timeline.placement_ghost()
        assert ghost.get("newTrack") is True
        assert ghost.get("linked") is True
        assert timeline.media_drop_placement().at == Time.seconds(2)

        driver.release_media_drag_at(
            timeline.new_track_canvas_global_point(Time.zero())
        )
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="composite new-Track placement committed",
        )
        state = session.observe()
        timeline_state = state.project.timeline
        created = [
            track
            for track in timeline_state.tracks
            if track.id not in ("v1", "a1")
        ]
        assert len(created) == 1
        clip = created[0].items[0]
        # One MEDIA Track and one Clip keep the exact time the ghost published.
        assert clip.timeline_range.start == Time.seconds(2)
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        assert state.project.sequence.main_media_track_id == "v1"
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_scrolled_release_keeps_the_published_ghost_time(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-SC-045``: scroll/zoom does not let the release re-derive the time."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)

        for _ in range(4):
            timeline.click_zoom_in()
        if timeline.root._horizontal_scrollbar.isVisible():
            timeline.scroll_horizontal_page(1)
        driver.process_events()
        envelope = timeline.root._accepted_render_envelope
        visible = envelope.viewport.visible_time_range
        preview_at = visible.start + Time.seconds(1)

        preview = timeline.new_track_canvas_global_point(preview_at)
        driver.drag_media_asset_over_timeline(asset_id, preview)
        shown = timeline.media_drop_placement()
        assert shown is not None and shown.new_track is True
        shown_at = shown.at
        assert shown_at > Time.zero()

        # A different new-Track canvas point maps to a different frame time.
        driver.release_media_drag_at(
            timeline.new_track_canvas_global_point(
                shown_at + Time.seconds(2)
            )
        )
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="new secondary Video Track committed while scrolled",
        )
        state = session.observe()
        created = [
            track
            for track in state.project.timeline.tracks
            if track.id not in ("v1", "a1")
        ]
        assert len(created) == 1
        assert created[0].items[0].timeline_range.start == shown_at
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_release_on_existing_lane_never_creates_a_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-115``/``TE-REQ-119``: a release on a real lane stays on it.

    The ghost was published over the new-Track canvas, but the release lands on
    an existing secondary lane without another hover. Reusing the ghost here
    would create a sub-Track the user never released on; the release target must
    win.
    """

    project_file = _main_track_project(
        tmp_path,
        add_video_only_asset=True,
        add_secondary_video_track=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        before = session.observe()
        assert [track.name for track in before.project.timeline.tracks] == [
            "V1",
            "V2",
            "A1",
        ]

        driver.drag_media_asset_over_timeline(
            asset_id,
            timeline.new_track_canvas_global_point(Time.seconds(2)),
        )
        assert timeline.placement_ghost().get("newTrack") is True

        driver.release_media_drag_at(
            timeline.lane_global_point(1, Time.seconds(4))
        )
        driver.wait_for(
            lambda: len(_track_items(window, "v2")) == 1,
            description="release landed on the existing secondary lane",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert [track.name for track in state.project.timeline.tracks] == [
            "V1",
            "V2",
            "A1",
        ]
        assert state.project.sequence.main_media_track_id == "v1"
        assert state.project.timeline.get_track("v2").items[0].timeline_range.start == (
            Time.seconds(4)
        )
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_release_on_forbidden_target_is_rejected(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-115``/``TE-REQ-119``: illegal/off-canvas releases never build."""

    project_file = _main_track_project(
        tmp_path,
        add_video_only_asset=True,
        clear_audio_items=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        before = session.observe()
        tracks_before = before.project.timeline.tracks
        assert timeline.visible_track_ids() == ("v1", "a1")

        # New-Track canvas ghost, then release on the time ruler: outside the
        # single new-Track accept region, so it cancels instead of building.
        from PySide6.QtCore import QPointF

        canvas = timeline.new_track_canvas_window_point(Time.seconds(2))
        ruler_height = (
            timeline.root._accepted_render_envelope.snapshot.ruler.geometry.height
        )
        ruler_point = timeline.global_point_for_window_point(
            QPointF(canvas.x(), float(ruler_height) / 2)
        )
        driver.drag_media_asset_over_timeline(
            asset_id,
            timeline.new_track_canvas_global_point(Time.seconds(2)),
        )
        assert timeline.placement_ghost().get("newTrack") is True
        driver.release_media_drag_at(ruler_point)
        driver.process_events()
        after = session.observe()
        assert after.editing.history.entry_count == 0
        assert after.project.timeline.tracks == tracks_before
        assert timeline.media_drag_active() is False

        # New-Track canvas ghost, then release on the Track-header gutter: also
        # outside the accept region, so it cancels with zero side effect.
        gutter_point = timeline.global_point_for_window_point(
            timeline.gutter_window_point(0)
        )
        driver.drag_media_asset_over_timeline(
            asset_id,
            timeline.new_track_canvas_global_point(Time.seconds(2)),
        )
        assert timeline.placement_ghost().get("newTrack") is True
        driver.release_media_drag_at(gutter_point)
        driver.process_events()
        final = session.observe()
        assert final.editing.history.entry_count == 0
        assert final.project.timeline.tracks == tracks_before
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_linked_av_drop_creates_a_fresh_pair(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-SC-044``: linked A/V without a declared Audio target makes one."""

    project_file = _main_track_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)

        target = timeline.new_track_canvas_global_point(Time.seconds(3))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert ghost.get("newTrack") is True
        assert ghost.get("linked") is True
        assert ghost.get("trackKind") == "media"

        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="linked composite new-Track placement committed",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert state.project.sequence.main_media_track_id == "v1"
        timeline_state = state.project.timeline
        assert [track.name for track in timeline_state.tracks] == [
            "V1",
            "A1",
            "M1",
        ]
        new_track = timeline_state.tracks[2]
        assert new_track.kind is TrackKind.MEDIA
        clip = new_track.items[0]
        assert clip.timeline_range.start == Time.seconds(3)
        assert {element.kind.value for element in clip.elements} == {
            "video",
            "audio",
        }
        # The new Media Track owns a Video Element and is appended to the
        # canonical layer order, so it is both the top video layer and the top
        # displayed video lane (``TE-REQ-014A``/``TE-REQ-015``); the empty A1
        # Media Track is an audio lane below the main lane.
        assert timeline.visible_track_ids() == (new_track.id, "v1", "a1")

        timeline.click_undo()
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 2,
            description="undo removes the created Track",
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="redo restores the created Track",
        )
        restored = _session(window).observe().project.timeline
        assert restored.get_track(new_track.id).items[0].id == clip.id
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_audio_only_drop_creates_an_audio_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-118``: Audio-only creates exactly one Audio Track."""

    project_file = _main_track_project(tmp_path, add_audio_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Audio only")
        session = _session(window)

        target = timeline.new_track_canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert ghost.get("newTrack") is True
        assert ghost.get("trackKind") == "media"
        assert ghost.get("linked") is False

        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="new Media Track committed",
        )
        state = session.observe()
        assert state.project.sequence.main_media_track_id == "v1"
        assert [track.name for track in state.project.timeline.tracks] == [
            "V1",
            "A1",
            "M1",
        ]
        created = state.project.timeline.tracks[2]
        assert created.kind is TrackKind.MEDIA
        assert created.items[0].timeline_range.start == Time.seconds(2)
        assert {
            element.kind.value for element in created.items[0].elements
        } == {"audio"}
        assert _track_items(window, "v1") != ()
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_region_switching_stays_single_commit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-SC-045``: main Track -> real lane -> canvas -> outside -> commit."""

    project_file = _main_track_project(
        tmp_path,
        add_video_only_asset=True,
        add_secondary_video_track=True,
    )
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        assert timeline.visible_track_ids() == ("v1", "v2", "a1")

        main_point = timeline.lane_global_point(0, Time.seconds(4))
        secondary_point = timeline.lane_global_point(1, Time.seconds(4))
        canvas_point = timeline.new_track_canvas_global_point(Time.seconds(2))
        outside_point = timeline.canvas_global_point(
            Time.seconds(4), lane_offset=-8
        )

        driver.drag_media_asset_over_timeline(asset_id, main_point)
        on_main = timeline.placement_ghost()
        assert on_main.get("newTrack") is not True
        assert on_main.get("trackKind") == "media"

        driver.move_media_drag_over_timeline(secondary_point)
        on_secondary = timeline.placement_ghost()
        assert on_secondary.get("newTrack") is not True
        assert on_secondary.get("trackKind") == "media"
        assert on_secondary.get("valid") is True

        driver.move_media_drag_over_timeline(canvas_point)
        on_canvas = timeline.placement_ghost()
        assert on_canvas.get("newTrack") is True
        assert on_canvas.get("trackKind") == "media"
        assert timeline.placement_ghost_count() == 1

        driver.move_media_drag_over_timeline(outside_point)
        assert timeline.placement_ghost() == {}
        assert timeline.media_drag_active() is True

        driver.move_media_drag_over_timeline(canvas_point)
        assert timeline.placement_ghost().get("newTrack") is True
        driver.release_media_drag_at(canvas_point)
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 4,
            description="single commit from the new-Track canvas",
        )
        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert [track.name for track in state.project.timeline.tracks] == [
            "V1",
            "V2",
            "A1",
            "M1",
        ]
        assert state.project.sequence.main_media_track_id == "v1"
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_hover_and_escape_are_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-119``: hover writes nothing and Escape cancels cleanly."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)
        before = session.observe()

        target = timeline.new_track_canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.placement_ghost().get("newTrack") is True
        hovered = session.observe()
        assert hovered.editing.history.entry_count == 0
        assert hovered.editing.version == before.editing.version
        assert tuple(track.id for track in hovered.project.timeline.tracks) == (
            tuple(track.id for track in before.project.timeline.tracks)
        )
        assert hovered.state.is_dirty == before.state.is_dirty

        timeline.cancel_media_drag_with_escape()
        driver.process_events()
        after = session.observe()
        assert timeline.media_drag_active() is False
        assert timeline.placement_ghost() == {}
        assert after.editing.history.entry_count == 0
        assert after.editing.version == before.editing.version
        assert tuple(track.id for track in after.project.timeline.tracks) == (
            tuple(track.id for track in before.project.timeline.tracks)
        )
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_pending_track_change_rejects_the_stale_plan(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``TE-REQ-119``: a Track added while admission is pending kills the plan."""

    from movix.app import (
        AddTrackCommandPayload,
        CommandId as AppCommandId,
        CommandResultStatus,
        WorkspaceCommandInvocation,
    )

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)

        owner = window.workspace.media_observation_owner
        original = owner.subscribe_batch
        held: list[tuple[Any, Any]] = []

        def controlled_subscribe(request, callback):  # noqa: ANN001
            def delayed(delivery):
                held.append((callback, delivery))

            return original(request, delayed)

        monkeypatch.setattr(owner, "subscribe_batch", controlled_subscribe)

        target = timeline.new_track_canvas_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, target)
        assert timeline.placement_ghost().get("newTrack") is True
        driver.release_media_drag_at(target)
        driver.process_events()
        runtime = window._tabs_by_id[
            window.workspace.observe().tabs[0].tab_id
        ].source_runtime
        assert runtime.drop_admission_is_pending() is True
        driver.wait_for(
            lambda: bool(held),
            description="new-Track drop probe delivered while pending",
        )

        # A real Router Track addition advances the Project revision.
        snapshot = window._command_router.snapshot()
        invocation_target = snapshot.current_target
        assert invocation_target is not None
        added = window._command_router.dispatch(
            WorkspaceCommandInvocation(
                "add-track-while-new-track-pending",
                AppCommandId.EDIT_ADD_TRACK,
                snapshot.workspace_revision,
                target=invocation_target,
                payload=AddTrackCommandPayload(
                    kind=TrackKind.MEDIA,
                    name="M9",
                ),
            )
        )
        assert added.status is CommandResultStatus.EXECUTED

        # The late fresh delivery must be rejected as stale, not re-targeted.
        pending = list(held)
        held.clear()
        for callback, delivery in pending:
            callback(delivery)
        driver.process_events()

        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert state.project.sequence.main_media_track_id == "v1"
        # Only the real Track Add remains; the stale drop placed no Clip.
        assert [track.name for track in state.project.timeline.tracks] == [
            "V1",
            "A1",
            "M9",
        ]
        assert sum(
            len(track.items) for track in state.project.timeline.tracks
        ) == 3
        assert [
            track.name
            for track in state.project.timeline.tracks
            if track.items == ()
        ] == ["A1", "M9"]
        assert timeline.media_drag_active() is False
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_band_stays_reachable_when_tracks_fill_the_canvas(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-115``: an insufficient blank area still offers a reachable band.

    With enough Tracks to fill the viewport, the presentation reserves one
    extra band below the stack while a Media drag is armed, so the explicit
    new-Track canvas can be reached by scrolling without creating or shrinking
    any real Track. The band disappears again when the drag ends.
    """

    tracks = tuple(
        (f"v{index}", f"V{index}", "video", False) for index in range(1, 17)
    )
    project_file = _multi_track_project(tmp_path, tracks, video_only=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        before_layout = timeline.root._scrollbar_layout
        assert before_layout is not None
        before_offset = float(before_layout.vertical_max_offset)
        assert before_offset > 0.0

        start = timeline.lane_global_point(0, Time.seconds(4))
        driver.drag_media_asset_over_timeline(asset_id, start)
        during = timeline.root._scrollbar_layout
        assert during is not None
        assert float(during.vertical_max_offset) == pytest.approx(
            before_offset + 64.0,
            abs=1.0,
        )

        timeline.cancel_media_drag_with_escape()
        driver.process_events()
        after = timeline.root._scrollbar_layout
        assert after is not None
        assert float(after.vertical_max_offset) == pytest.approx(
            before_offset,
            abs=1.0,
        )
    finally:
        _dispose(window, qt_application)


def test_four_tracks_fill_timeline_drag_autoscrolls_and_creates_fifth_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-115``: 4 tracks filling timeline auto-scroll at bottom edge to reach track 5."""

    tracks = tuple(
        (f"v{index}", f"V{index}", "video", False) for index in range(1, 5)
    )
    project_file = _multi_track_project(tmp_path, tracks, video_only=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)

        runtime = window._tabs_by_id[window._workspace.observe().current_tab_id]
        splitter = runtime.workspace_layout.root_splitter
        envelope = timeline.root._accepted_render_envelope
        assert envelope is not None
        content_h = int(envelope.snapshot.content_height)
        total = sum(splitter.sizes())
        target_panel_h = content_h + 38
        splitter.setSizes([total - target_panel_h, target_panel_h])
        driver.process_events()

        before_layout = timeline.root._scrollbar_layout
        assert before_layout is not None
        assert not timeline.vertical_scrollbar_active()
        assert float(before_layout.vertical_max_offset) == 0.0
        assert timeline.vertical_scroll_offset() == 0.0

        bottom_point = timeline.bottom_edge_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, bottom_point)

        during_layout = timeline.root._scrollbar_layout
        assert during_layout is not None
        assert float(during_layout.vertical_max_offset) > 0.0
        assert timeline.vertical_scrollbar_active()

        driver.wait_for(
            lambda: timeline.vertical_scroll_offset() > 0.0,
            description="drag autoscroll down to start",
            timeout_ms=5_000,
        )
        driver.wait_for(
            lambda: timeline.placement_ghost().get("newTrack") is True,
            description="new-track ghost to become reachable",
            timeout_ms=5_000,
        )

        ghost = timeline.placement_ghost()
        assert ghost.get("valid") is True
        assert ghost.get("newTrack") is True
        assert ghost.get("trackKind") == "media"
        assert timeline.placement_ghost_new_track_hint_visible() is True

        driver.release_media_drag_at(bottom_point)
        driver.wait_for(
            lambda: len(session.observe().project.timeline.tracks) == 5,
            description="fifth Track committed",
            timeout_ms=5_000,
        )

        state = session.observe()
        assert state.editing.history.entry_count == 1
        assert [
            track.name for track in state.project.timeline.tracks[:4]
        ] == ["V1", "V2", "V3", "V4"]
        created_track = state.project.timeline.tracks[4]
        assert created_track.kind is TrackKind.MEDIA
        assert len(created_track.items) == 1
        assert created_track.items[0].timeline_range.start == Time.seconds(2)

        # ``TE-REQ-119``: release must not clamp back to the old four-Track
        # content height before the new Track exists, and once the committed
        # envelope arrives the new Track must be scrolled into view while the
        # horizontal offset stays where the drop was.
        assert timeline.root._media_drop_reveal is None
        envelope = timeline.root._accepted_render_envelope
        assert envelope is not None
        layout = timeline.root._scrollbar_layout
        assert layout is not None
        # The four existing Tracks are empty Media lanes, so their lane group is
        # the audio band (short lane, TE-REQ-014A); the created video-bearing
        # lane joins the video band above them and the reveal scrolls it into
        # the visible content window.
        assert timeline.visible_track_ids()[0] == created_track.id
        projection = timeline.root._render_owner.projection
        assert projection is not None
        created_lane = next(
            track
            for track in envelope.snapshot.tracks
            if projection._resolve_track_target(track.visual_key).track_id
            == created_track.id
        )
        offset_y = float(envelope.viewport.offset_y)
        assert float(created_lane.geometry.y) >= offset_y - 1
        assert float(
            created_lane.geometry.y + created_lane.geometry.height
        ) <= offset_y + float(layout.inner_height) + 1

        # Undo removes 5th track and clip
        timeline.click_undo()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.tracks) == 4,
            description="undo removes fifth track",
            timeout_ms=5_000,
        )
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().editing.history.can_undo is False
        # Undo safely clamps to the real four-Track content height.
        assert timeline.vertical_scroll_offset() == 0.0
        undone = timeline.root._accepted_render_envelope
        assert undone is not None
        assert float(undone.viewport.offset_y) == 0.0

        # Redo restores 5th track and clip
        timeline.click_redo()
        driver.wait_for(
            lambda: len(session.observe().project.timeline.tracks) == 5,
            description="redo restores fifth track",
            timeout_ms=5_000,
        )
        assert session.observe().editing.history.entry_count == 1
        redone = timeline.root._accepted_render_envelope
        assert redone is not None
        assert redone.viewport.horizontal_scale == Fraction(1, 1)
    finally:
        _dispose(window, qt_application)


def test_four_tracks_drag_cancel_escape_restores_layout_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Escape cancel stops auto-scroll, clears band, and restores clamped layout with zero side effects."""

    tracks = tuple(
        (f"v{index}", f"V{index}", "video", False) for index in range(1, 5)
    )
    project_file = _multi_track_project(tmp_path, tracks, video_only=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)

        runtime = window._tabs_by_id[window._workspace.observe().current_tab_id]
        splitter = runtime.workspace_layout.root_splitter
        envelope = timeline.root._accepted_render_envelope
        assert envelope is not None
        content_h = int(envelope.snapshot.content_height)
        total = sum(splitter.sizes())
        target_panel_h = content_h + 38
        splitter.setSizes([total - target_panel_h, target_panel_h])
        driver.process_events()

        assert not timeline.vertical_scrollbar_active()
        assert timeline.vertical_scroll_offset() == 0.0

        bottom_point = timeline.bottom_edge_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, bottom_point)

        driver.wait_for(
            lambda: timeline.vertical_scroll_offset() > 0.0,
            description="drag autoscroll to advance",
            timeout_ms=5_000,
        )

        timeline.cancel_media_drag_with_escape()
        driver.process_events()

        assert not timeline.media_drag_active()
        timer = timeline.root._media_drag_autoscroll_timer
        assert timer is None or not timer.isActive()
        assert timeline.vertical_scroll_offset() == 0.0
        assert not timeline.vertical_scrollbar_active()
        assert session.observe().editing.history.entry_count == 0
        assert len(session.observe().project.timeline.tracks) == 4
    finally:
        _dispose(window, qt_application)


def test_four_tracks_drag_move_back_to_fourth_track_targets_fourth_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Moving pointer back up to track 4 stops auto-scroll and targets existing track 4."""

    tracks = tuple(
        (f"v{index}", f"V{index}", "video", False) for index in range(1, 5)
    )
    project_file = _multi_track_project(tmp_path, tracks, video_only=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)

        runtime = window._tabs_by_id[window._workspace.observe().current_tab_id]
        splitter = runtime.workspace_layout.root_splitter
        envelope = timeline.root._accepted_render_envelope
        assert envelope is not None
        content_h = int(envelope.snapshot.content_height)
        total = sum(splitter.sizes())
        target_panel_h = content_h + 38
        splitter.setSizes([total - target_panel_h, target_panel_h])
        driver.process_events()

        bottom_point = timeline.bottom_edge_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, bottom_point)

        driver.wait_for(
            lambda: timeline.vertical_scroll_offset() > 0.0,
            description="drag autoscroll to advance",
            timeout_ms=5_000,
        )

        track4_point = timeline.lane_global_point(3, Time.seconds(2))
        driver.move_media_drag_over_timeline(track4_point)

        timer = timeline.root._media_drag_autoscroll_timer
        assert timer is None or not timer.isActive()
        ghost = timeline.placement_ghost()
        assert ghost.get("newTrack") is False
        assert ghost.get("valid") is True

        driver.release_media_drag_at(track4_point)
        driver.wait_for(
            lambda: len(session.observe().project.timeline.tracks[3].items) == 1,
            description="drop placed on track 4",
            timeout_ms=5_000,
        )

        state = session.observe()
        assert len(state.project.timeline.tracks) == 4
        assert state.editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_four_tracks_drag_timer_stops_on_cancel_and_revoke(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Timer stops on cancel_active_drag and on a real renderer revoke."""

    tracks = tuple(
        (f"v{index}", f"V{index}", "video", False) for index in range(1, 5)
    )
    project_file = _multi_track_project(tmp_path, tracks, video_only=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)

        runtime = window._tabs_by_id[window._workspace.observe().current_tab_id]
        splitter = runtime.workspace_layout.root_splitter
        envelope = timeline.root._accepted_render_envelope
        assert envelope is not None
        content_h = int(envelope.snapshot.content_height)
        total = sum(splitter.sizes())
        target_panel_h = content_h + 38
        splitter.setSizes([total - target_panel_h, target_panel_h])
        driver.process_events()

        adapter = timeline.root
        bottom_point = timeline.bottom_edge_global_point(Time.seconds(2))

        # cancel_active_drag must stop the timer and release the band.
        driver.drag_media_asset_over_timeline(asset_id, bottom_point)
        driver.wait_for(
            lambda: timeline.vertical_scroll_offset() > 0.0,
            description="drag autoscroll to advance before cancel",
            timeout_ms=5_000,
        )
        assert adapter._media_drag_autoscroll_timer is not None
        adapter.cancel_active_drag()
        assert not adapter.media_drag_active
        assert not adapter._media_drag_autoscroll_timer.isActive()
        assert adapter._media_drop_placement is None
        assert adapter._media_drop_reveal is None
        assert timeline.vertical_scroll_offset() == 0.0
        assert session.observe().editing.history.entry_count == 0
        assert len(session.observe().project.timeline.tracks) == 4

        # A real renderer revoke must stop the timer, clear the drag context
        # and leave the Project/history untouched.
        driver.drag_media_asset_over_timeline(asset_id, bottom_point)
        driver.wait_for(
            lambda: timeline.vertical_scroll_offset() > 0.0,
            description="drag autoscroll to advance before revoke",
            timeout_ms=5_000,
        )
        assert adapter._media_drag_autoscroll_timer is not None
        assert adapter.media_drag_active is True
        adapter._revoke_acceptance(clear_projection=True)
        driver.process_events()
        assert not adapter.media_drag_active
        timer = adapter._media_drag_autoscroll_timer
        assert timer is None or not timer.isActive()
        assert adapter._media_drop_placement is None
        assert adapter._media_drop_reveal is None
        assert adapter._accepted_render_envelope is None
        assert adapter._accepted_envelope is None
        state = session.observe()
        assert state.editing.history.entry_count == 0
        assert state.state.is_dirty is False
        assert [track.id for track in state.project.timeline.tracks] == [
            "v1",
            "v2",
            "v3",
            "v4",
        ]
        assert all(
            not track.items for track in state.project.timeline.tracks
        )
    finally:
        _dispose(window, qt_application)


def test_clamp_viewport_offset_includes_drag_band_during_media_drag(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Pure layout test: drag band participates in max_y during drag, restored after drag."""

    tracks = tuple(
        (f"v{index}", f"V{index}", "video", False) for index in range(1, 5)
    )
    project_file = _multi_track_project(tmp_path, tracks, video_only=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = media.root.projections[0].asset_id

        adapter = timeline.root
        envelope = adapter._accepted_render_envelope
        assert envelope is not None
        height = Fraction(envelope.snapshot.content_height)
        size = (Fraction(1000), height)

        clamped_before = adapter._clamp_viewport_offset(
            Fraction(1, 1),
            (Fraction(0), Fraction(100)),
            size,
        )
        assert clamped_before[1] == Fraction(0)

        bottom_point = timeline.bottom_edge_global_point(Time.seconds(2))
        driver.drag_media_asset_over_timeline(asset_id, bottom_point)
        assert adapter.media_drag_active is True

        clamped_during = adapter._clamp_viewport_offset(
            Fraction(1, 1),
            (Fraction(0), Fraction(100)),
            size,
        )
        assert clamped_during[1] == Fraction(64, 1)

        timeline.cancel_media_drag_with_escape()
        driver.process_events()
        assert adapter.media_drag_active is False

        clamped_after = adapter._clamp_viewport_offset(
            Fraction(1, 1),
            (Fraction(0), Fraction(100)),
            size,
        )
        assert clamped_after[1] == Fraction(0)
    finally:
        _dispose(window, qt_application)


def test_new_track_canvas_drop_preserves_the_horizontal_viewport(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """``TE-REQ-119``: a committed new-Track drop never scrolls back left."""

    project_file = _main_track_project(tmp_path, add_video_only_asset=True)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        media = driver.media_panel()
        timeline = driver.timeline()
        asset_id = _asset_id_named(media, "Video only")
        session = _session(window)

        for _ in range(6):
            timeline.click_zoom_in()
        if timeline.root._horizontal_scrollbar.isVisible():
            timeline.scroll_horizontal_page(2)
        driver.process_events()
        before_envelope = timeline.root._accepted_render_envelope
        offset_before = before_envelope.viewport.offset_x
        zoom_before = timeline.viewport_scale()
        assert offset_before > 0, "precondition: the Timeline must be scrolled right"

        visible = before_envelope.viewport.visible_time_range
        at = visible.start + Time.seconds(1)
        target = timeline.new_track_canvas_global_point(at)
        driver.drag_media_asset_over_timeline(asset_id, target)
        ghost = timeline.placement_ghost()
        assert ghost.get("newTrack") is True
        assert ghost.get("valid") is True
        placement = timeline.media_drop_placement()
        assert placement is not None

        driver.release_media_drag_at(target)
        driver.wait_for(
            lambda: len(_session(window).observe().project.timeline.tracks) == 3,
            description="new-Track drop committed while scrolled right",
        )
        driver.process_events()
        after_envelope = timeline.root._accepted_render_envelope
        assert after_envelope.viewport.offset_x >= offset_before
        assert timeline.viewport_scale() == zoom_before
        assert session.observe().editing.history.entry_count == 1
        created = [
            track
            for track in session.observe().project.timeline.tracks
            if track.id not in ("v1", "a1")
        ]
        assert len(created) == 1
        # The committed start is exactly the frame time the ghost promised.
        assert created[0].items[0].timeline_range.start == placement.at
    finally:
        _dispose(window, qt_application)


@pytest.mark.parametrize("cancel", [False, True])
def test_media_drag_free_card_and_shared_landing_frame(
    qt_application: object,
    tmp_path: Path,
    cancel: bool,
) -> None:
    """Media Drop shares Move feedback without changing its placement rules."""

    from PySide6.QtCore import QPoint

    project_file = _main_track_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        timeline = driver.timeline()
        media = driver.media_panel()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)
        before = session.observe()
        context = ProjectDocumentContext(_flavor(), project_file.as_posix())
        before_bytes = project_to_bytes(before.project, target_context=context)
        before_items = _track_items(window, "v1")
        target = timeline.lane_global_point(0, Time.seconds(1))
        media.drag_asset_over(asset_id, (target,))
        frame = timeline.move_placement_previews()[0]
        ghost = timeline.placement_ghost_geometry()
        pixels = timeline.pixels_per_second()
        assert ghost["x"] == pytest.approx(pixels, abs=1)
        assert frame["x"] != pytest.approx(ghost["x"], abs=1)

        moved_target = target + QPoint(5, 5)
        media.move_asset_drag(moved_target)
        moved = timeline.placement_ghost_geometry()
        assert moved["x"] == pytest.approx(ghost["x"] + 5, abs=1)
        assert moved["y"] == pytest.approx(ghost["y"] + 5, abs=1)
        assert timeline.move_placement_previews()[0] == frame
        hovered = session.observe()
        assert project_to_bytes(hovered.project, target_context=context) == (
            before_bytes
        )
        assert hovered.editing.history == before.editing.history

        if cancel:
            timeline.cancel_media_drag_with_escape()
            assert project_to_bytes(
                session.observe().project, target_context=context,
            ) == before_bytes
        else:
            media.release_asset_drag(moved_target)
            driver.wait_for(
                lambda: len(_track_items(window, "v1"))
                == len(before_items) + 1,
                description="media placed at the previewed frame",
            )
            inserted = next(
                clip for clip in _track_items(window, "v1")
                if clip.id not in {item.id for item in before_items}
            )
            assert float(inserted.timeline_range.start.to_fraction()) == (
                frame["x"] / pixels
            )
            assert session.observe().editing.history.entry_count == 1
            timeline.click_undo()
            driver.wait_for(
                lambda: _track_items(window, "v1") == before_items,
                description="undo media placement",
            )
        assert timeline.move_placement_previews() == ()
        assert timeline.placement_ghost_geometry()["visible"] is False
    finally:
        _dispose(window, qt_application)


def test_media_drag_new_track_stops_at_zero_and_commits_preview(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Raw new-Track feedback and its committed Clip share the zero bound."""

    from PySide6.QtCore import QPoint

    project_file = _main_track_project(tmp_path)
    window = WorkspaceWindow()
    try:
        driver = _open(window, project_file)
        timeline = driver.timeline()
        media = driver.media_panel()
        asset_id = media.root.projections[0].asset_id
        session = _session(window)
        original_tracks = {
            track.id for track in session.observe().project.timeline.tracks
        }
        media.drag_asset_over(asset_id, (
            timeline.new_track_canvas_global_point(Time.seconds(1)),
        ))
        left = timeline.new_track_canvas_global_point(Time.zero()) - QPoint(5, 0)
        media.move_asset_drag(left)
        assert timeline.placement_ghost_geometry()["x"] == 0
        frame = timeline.move_placement_previews()[0]
        assert frame["x"] == 0
        assert frame["newTrack"]
        assert session.observe().editing.history.entry_count == 0
        media.move_asset_drag(left - QPoint(3, 0))
        assert timeline.placement_ghost_geometry()["x"] == 0
        media.release_asset_drag(left - QPoint(3, 0))
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="new Track media drop at zero",
        )
        added = [
            track for track in session.observe().project.timeline.tracks
            if track.id not in original_tracks
        ]
        assert len(added) == 1
        assert added[0].items[0].timeline_range.start == Time.zero()
        assert timeline.move_placement_previews() == ()
    finally:
        _dispose(window, qt_application)
