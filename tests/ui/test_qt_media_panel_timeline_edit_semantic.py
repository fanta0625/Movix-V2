"""Semantic Workspace tests: Timeline edits must not reload Media Panel images.

A Timeline move (or any edit that leaves the Asset, Stream/binding, media
revision and representative image spec unchanged) must keep the already
accepted observation, the representative thumbnail artifact, the card and the
in-flight request. Real media changes must still re-validate.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import time

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for representative thumbnails",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _project_with_clip(
    tmp_path: Path,
    *,
    media_name: str = "av_sync_preview.mp4",
):
    from movix.core import (
        FrameRate,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        StreamKind,
        Time,
        TimeRange,
        TrackKind,
        VideoStream,
    )
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        probe_local_media,
    )
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import video_clip

    copied = tmp_path / media_name
    shutil.copy2((MEDIA_ROOT / media_name).resolve(), copied)
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    target = LocalSemanticMediaTarget(
        flavor,
        str(copied.resolve()).replace("\\", "/"),
    )
    probe = probe_local_media(
        copied,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project = make_empty_project(
        name="Panel move",
        project_id="panel-move",
        edit_rate=FrameRate(25, 1),
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-1",
        name="Asset 1",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        video_clip(
            "clip-1",
            "asset-1",
            stream.id,
            duration=Time.seconds(10),
            timeline_start=Time.seconds(1),
        ),
    )
    path = tmp_path / "panel-move.movix"
    project.save_json(path)
    return path, copied


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _open(qt_application: object, project_path: Path):
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = WorkspaceWindow()
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
    )
    return window, driver, timeline


def _current_project_revision(window: object) -> int:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return tab.project_revision


def _runtime(window: object) -> object:
    runtime = window._current_runtime()
    assert runtime is not None
    panel_runtime = runtime.media_panel_runtime
    assert panel_runtime is not None
    return panel_runtime


class _ThumbnailDecodeCounter:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import movix.media.representative_thumbnail as thumbnail_module

        original = thumbnail_module._decode_representative_thumbnail
        self.count = 0

        def counting(request, cancel_event):
            self.count += 1
            return original(request, cancel_event)

        monkeypatch.setattr(
            thumbnail_module,
            "_decode_representative_thumbnail",
            counting,
        )


def _assert_panel_stable(
    driver: object,
    window: object,
    *,
    card: object,
    artifact: object,
    decoder: _ThumbnailDecodeCounter,
    decode_count: int,
    cache_size: int,
) -> None:
    media = driver.media_panel()
    projections = {
        projection.asset_id: projection
        for projection in media.root.projections
    }
    current = projections["asset-1"]
    assert current.thumbnail_state == "ready"
    assert current.thumbnail_artifact is artifact
    assert media.root.asset_view.card("asset-1") is card
    runtime = _runtime(window)
    assert decoder.count == decode_count
    assert "asset-1" not in runtime._checking_asset_ids
    assert runtime._thumbnail_owner.cache_size == cache_size


def test_timeline_move_keeps_media_panel_thumbnail_and_card(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoder = _ThumbnailDecodeCounter(monkeypatch)
    path, _media = _project_with_clip(tmp_path)
    window, driver, timeline = _open(qt_application, path)
    try:
        media, ready = _project_and_thumbnail(driver)
        artifact = ready.thumbnail_artifact
        assert artifact is not None
        card = media.root.asset_view.card("asset-1")
        assert card is not None
        decode_count = decoder.count
        assert decode_count >= 1
        cache_size = _runtime(window)._thumbnail_owner.cache_size

        def stable() -> None:
            _assert_panel_stable(
                driver,
                window,
                card=card,
                artifact=artifact,
                decoder=decoder,
                decode_count=decode_count,
                cache_size=cache_size,
            )

        # Real body move: assert while the pointer is still held and after the
        # commit. Neither may blank the panel image or rebuild its card.
        timeline.press_clip_body("clip-1")
        timeline.move_drag_pointer(dx=60.0)
        stable()
        timeline.move_drag_pointer(dx=120.0)
        stable()
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="move gesture to finish",
        )
        stable()
    finally:
        _dispose(window, qt_application)


def _project_and_thumbnail(driver: object):
    media = driver.media_panel()
    ready = media.wait_for_thumbnail("asset-1", "ready")
    return media, ready


def _artifact_for(media: object):
    projections = {
        projection.asset_id: projection
        for projection in media.root.projections
    }
    projection = projections.get("asset-1")
    if projection is None or projection.thumbnail_state != "ready":
        return None
    return projection.thumbnail_artifact


def test_timeline_move_undo_redo_keep_media_panel_thumbnail(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoder = _ThumbnailDecodeCounter(monkeypatch)
    path, _media = _project_with_clip(tmp_path)
    window, driver, timeline = _open(qt_application, path)
    try:
        media, ready = _project_and_thumbnail(driver)
        artifact = ready.thumbnail_artifact
        assert artifact is not None
        card = media.root.asset_view.card("asset-1")
        assert card is not None
        decode_count = decoder.count
        cache_size = _runtime(window)._thumbnail_owner.cache_size

        timeline.press_clip_body("clip-1")
        timeline.move_drag_pointer(dx=120.0)
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="move gesture to finish",
        )

        def wait_revision(target_revision: int) -> None:
            driver.wait_for(
                lambda: _runtime(window)._last_plan is not None
                and _runtime(window)._last_plan.scope.project_revision
                == target_revision,
                description="panel to re-accept the edit",
            )

        timeline.click_undo()
        undo_revision = _current_project_revision(window)
        wait_revision(undo_revision)
        _assert_panel_stable(
            driver,
            window,
            card=card,
            artifact=artifact,
            decoder=decoder,
            decode_count=decode_count,
            cache_size=cache_size,
        )

        timeline.click_redo()
        redo_revision = _current_project_revision(window)
        wait_revision(redo_revision)
        _assert_panel_stable(
            driver,
            window,
            card=card,
            artifact=artifact,
            decoder=decoder,
            decode_count=decode_count,
            cache_size=cache_size,
        )
    finally:
        _dispose(window, qt_application)


def test_real_media_change_recheck_still_revalidates(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoder = _ThumbnailDecodeCounter(monkeypatch)
    path, media_path = _project_with_clip(tmp_path)
    window, driver, timeline = _open(qt_application, path)
    try:
        media, ready = _project_and_thumbnail(driver)
        first = ready.thumbnail_artifact
        assert first is not None
        decode_count = decoder.count
        runtime = _runtime(window)
        before_signature = runtime._observed_results[
            "asset-1"
        ].observation.revision_signature
        decode_count = decoder.count

        # Change the real file revision on disk, then ask the Panel to re-check:
        # the media fact changed, so the thumbnail must be re-decoded rather
        # than served from the retained artifact.
        changed_time = time.time() + 3600.0
        os.utime(media_path, (changed_time, changed_time))

        driver.media_panel().click_recheck()
        driver.wait_for(
            lambda: _artifact_for(media) is not None
            and _artifact_for(media) is not first,
            description="changed media to re-decode",
            timeout_ms=15_000,
        )
        assert decoder.count > decode_count
        after_signature = runtime._observed_results[
            "asset-1"
        ].observation.revision_signature
        assert after_signature != before_signature
        second = {
            projection.asset_id: projection
            for projection in media.root.projections
        }["asset-1"]
        assert second.thumbnail_state == "ready"
        assert second.thumbnail_artifact is not None
        assert second.thumbnail_artifact is not first
    finally:
        _dispose(window, qt_application)


def test_inflight_thumbnail_survives_a_timeline_move(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A move during a pending thumbnail decode must not drop the delivery."""

    from threading import Event

    import movix.media.representative_thumbnail as thumbnail_module

    started = Event()
    release = Event()
    original = thumbnail_module._decode_representative_thumbnail

    def blocking(request, cancel_event):
        started.set()
        while not cancel_event.is_set() and not release.is_set():
            release.wait(0.01)
        return original(request, cancel_event)

    monkeypatch.setattr(
        thumbnail_module,
        "_decode_representative_thumbnail",
        blocking,
    )
    path, _media = _project_with_clip(tmp_path)
    window, driver, timeline = _open(qt_application, path)
    try:
        runtime = _runtime(window)
        driver.wait_for(
            lambda: bool(runtime._thumbnail_subscriptions),
            description="thumbnail request to be submitted",
        )
        assert started.wait(10)
        media = driver.media_panel()
        assert media.root.projections[0].thumbnail_state == "loading"
        assert runtime._thumbnail_subscriptions

        timeline.press_clip_body("clip-1")
        timeline.move_drag_pointer(dx=120.0)
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="move gesture to finish",
        )
        assert media.root.projections[0].thumbnail_state == "loading"

        release.set()
        driver.wait_for(
            lambda: media.root.projections[0].thumbnail_state == "ready",
            description="in-flight thumbnail to be accepted after the move",
            timeout_ms=15_000,
        )
        projection = media.root.projections[0]
        assert projection.thumbnail_artifact is not None
        assert runtime._thumbnail_subscriptions == {}
    finally:
        release.set()
        _dispose(window, qt_application)


def test_blocked_recheck_across_a_move_finishes_after_release(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Existing thumbnail -> blocked Recheck -> Move -> release completes."""

    from threading import Event

    import movix.media.observation_owner as observation_owner

    real = observation_owner.observe_media_target
    calls = {"n": 0}
    started = Event()
    release = Event()

    def blocking(asset_id, target, *, location, **kwargs):
        calls["n"] += 1
        if calls["n"] > 1:
            started.set()
            cancel_event = kwargs.get("cancel_event")
            while (
                not (cancel_event is not None and cancel_event.is_set())
                and not release.is_set()
            ):
                release.wait(0.01)
        return real(
            asset_id,
            target,
            location=location,
            cadence_probe_mode=kwargs["cadence_probe_mode"],
            cancel_event=kwargs["cancel_event"],
        )

    monkeypatch.setattr(
        observation_owner,
        "observe_media_target",
        blocking,
    )
    path, _media = _project_with_clip(tmp_path)
    window, driver, timeline = _open(qt_application, path)
    try:
        media, ready = _project_and_thumbnail(driver)
        assert ready.thumbnail_artifact is not None
        runtime = _runtime(window)
        assert runtime._checking_asset_ids == set()

        driver.media_panel().click_recheck()
        assert started.wait(10)
        checking = media.root.projections[0]
        assert checking.status_token == "checking"
        assert runtime._checking_asset_ids == {"asset-1"}

        # A Timeline move during the blocked re-check must neither drop the
        # check nor accept the retained evidence as finished.
        timeline.press_clip_body("clip-1")
        timeline.move_drag_pointer(dx=120.0)
        timeline.release_drag_pointer()
        driver.wait_for(
            lambda: timeline.root.has_active_drag is False,
            description="move gesture to finish",
        )
        assert runtime._checking_asset_ids == {"asset-1"}
        revision = _current_project_revision(window)
        gates = [
            gate
            for gate in runtime._gates.values()
            if gate.plan.asset_ids[0] == "asset-1"
        ]
        assert gates
        assert all(
            gate.plan.scope.project_revision == revision for gate in gates
        )
        assert media.root.projections[0].status_token == "checking"

        # Undo while the re-check is still blocked must behave the same way.
        timeline.click_undo()
        driver.wait_for(
            lambda: _current_project_revision(window) != revision,
            description="undo to commit",
        )
        assert runtime._checking_asset_ids == {"asset-1"}
        undo_revision = _current_project_revision(window)
        undo_gates = [
            gate
            for gate in runtime._gates.values()
            if gate.plan.asset_ids[0] == "asset-1"
        ]
        assert undo_gates
        assert all(
            gate.plan.scope.project_revision == undo_revision
            for gate in undo_gates
        )
        assert media.root.projections[0].status_token == "checking"

        release.set()
        driver.wait_for(
            lambda: "asset-1" not in runtime._checking_asset_ids,
            description="re-check to finish after release",
            timeout_ms=20_000,
        )
        driver.wait_for(
            lambda: media.root.projections[0].thumbnail_state == "ready",
            description="re-checked thumbnail to finish decoding",
            timeout_ms=20_000,
        )
        final = media.root.projections[0]
        assert final.status_token != "checking"
        assert final.thumbnail_artifact is not None
    finally:
        release.set()
        _dispose(window, qt_application)
