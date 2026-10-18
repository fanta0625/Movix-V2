"""Real Workspace buttons, current media and delayed owner continuations."""

from dataclasses import replace
import os
from pathlib import Path

import pytest

from movix.core import Asset, FrameRate, StreamKind, Time, TrackKind
from movix.core._project_codec import project_to_bytes
from movix.media import MediaObservationBatchSubscription
from tests.app.test_transition_media_inspection import (
    _bound_project, _delivery, _scope,
)
from movix.app._transition_media_inspection import _transition_media_request
from tests.core.support import make_empty_project, project_document_context
from tests.ui.support import WorkspaceDriver
from tests.ui.support.composite import video_clip
from tests.ui.test_transition_inspection_semantic import (
    _assert_unchanged, _session,
)


def _write(path: Path, project: object) -> Path:
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def _open(window: object, application: object, path: Path) -> WorkspaceDriver:
    assert window.open_project(path)
    window.resize(1920, 1080)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    driver.timeline().zoom_in_until_scale_at_least(2)
    driver.timeline().select_clip("clip-0")
    driver.open_transition_inspection()
    driver.set_transition_inspection(alignment_index=0, duration_frames=5)
    return driver


@pytest.mark.parametrize(
    "invalidate", ["cancel", "duration", "selection", "revision", "hide"],
)
def test_late_source_result_cannot_replace_new_inspector_state(
    qt_application: object, tmp_path: Path, monkeypatch: object,
    invalidate: str,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project = _bound_project()
    if invalidate == "revision":
        request = _transition_media_request(
            project, ("clip-0",), _scope(project),
        )
        for asset, member in zip(
            project.assets, _delivery(project, request).members, strict=True,
        ):
            project._replace_asset(asset_id=asset.id, replacement=Asset(
                id=asset.id, name=asset.name,
                semantic_media_target=asset.semantic_media_target,
                streams=asset.streams,
                confirmed_stream_ids=asset.confirmed_stream_ids,
                expected_media_baseline=member.result.revision_signature,
            ))
    window = WorkspaceWindow()
    pending = []
    try:
        driver = _open(
            window, qt_application, _write(tmp_path / "cut.movix", project),
        )
        owner = window.workspace.media_observation_owner
        session = _session(window)
        before = session.observe()

        def subscribe(request, continuation):
            subscription = MediaObservationBatchSubscription(
                f"delayed-inspection-{len(pending)}", request,
            )
            pending.append((subscription, continuation))
            return subscription

        monkeypatch.setattr(owner, "subscribe_batch", subscribe)
        driver.check_transition_media()
        assert driver.transition_media_status() == "Checking actual media…"
        subscription, callback = pending[-1]
        delivery = replace(
            _delivery(project, subscription.request),
            subscription_id=subscription.subscription_id,
        )
        if invalidate == "cancel":
            driver.check_transition_media(cancel=True)
        elif invalidate == "duration":
            driver.set_transition_inspection(
                alignment_index=0, duration_frames=7,
            )
        elif invalidate == "selection":
            driver.timeline().toggle_clip_selection("clip-1")
            driver.timeline().toggle_clip_selection("clip-0")
        elif invalidate == "hide":
            window.hide()
            driver.process_events()
        else:
            driver.preview().set_compositing_field(
                "movix-preview-opacity", "0.5",
            )
            driver.wait_for(
                lambda: session.observe().state.project_revision
                > before.state.project_revision,
                description="real opacity edit to invalidate the source check",
            )
        expected = driver.transition_media_status()
        callback(delivery)
        driver.process_events()
        assert driver.transition_media_status() == expected == ""
        if invalidate != "revision":
            _assert_unchanged(session, before)
        else:
            assert (session.observe().state.project_revision
                    > before.state.project_revision)
    finally:
        window.deleteLater()
        qt_application.processEvents()


def test_actual_media_full_scan_and_retry_remain_read_only(
    qt_application: object, tmp_path: Path,
) -> None:
    pytest.importorskip("av")
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor
    from movix.media import (
        CadenceProbeMode, import_probed_asset, probe_local_media,
    )
    from movix.ui.qt import WorkspaceWindow

    path = (Path(__file__).parents[1]
            / "fixtures/media/av_sync_preview.mp4").resolve()
    project = make_empty_project(
        name="Current handles", project_id="current-handles",
        edit_rate=FrameRate(25),
    )
    probe = probe_local_media(
        path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    target = LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
        path.as_posix(),
    )
    video = next(
        stream for stream in probe.streams if stream.kind is StreamKind.VIDEO
    )
    stream_id = f"video-stream-{video.container_stream_index}"
    asset = import_probed_asset(
        project, probe, asset_id="camera", name="Camera",
        semantic_media_target=target,
        confirmed_stream_ids=(stream_id,),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track", name="V1", kind=TrackKind.MEDIA)
    for index in range(2):
        editor.insert_clip("track", video_clip(
            f"clip-{index}", asset.id, stream_id,
            duration=Time.frames(25, FrameRate(25)),
            timeline_start=Time.frames(index * 25, FrameRate(25)),
            source_start=Time.frames(25 + index * 25, FrameRate(25)),
        ))
    window = WorkspaceWindow()
    try:
        driver = _open(
            window, qt_application, _write(tmp_path / "real.movix", project),
        )
        session = _session(window)
        before = session.observe()
        for _ in range(2):
            driver.check_transition_media()
            driver.wait_for(
                lambda: "Current source facts fit."
                in driver.transition_media_status(),
                description="actual FULL_SCAN media source check",
                observe=driver.transition_media_status,
            )
            assert "Unverified:" in driver.transition_media_status()
            assert ("exact handle samples are not yet verified"
                    in driver.transition_media_status())
            _assert_unchanged(session, before)
    finally:
        window.deleteLater()
        qt_application.processEvents()


def test_unavailable_source_is_not_reported_as_valid_handles(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    project = _bound_project()
    window = WorkspaceWindow()
    try:
        driver = _open(
            window, qt_application, _write(tmp_path / "missing.movix", project),
        )
        session = _session(window)
        before = session.observe()
        driver.check_transition_media()
        driver.wait_for(
            lambda: driver.transition_media_status() not in (
                "", "Checking actual media…",
            ),
            description="unavailable media rejection",
            observe=driver.transition_media_status,
        )
        assert any(word in driver.transition_media_status()
                   for word in ("first", "retry"))
        assert ("Current source facts fit"
                not in driver.transition_media_status())
        _assert_unchanged(session, before)
    finally:
        window.deleteLater()
        qt_application.processEvents()
