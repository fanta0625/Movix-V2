from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import time
from types import SimpleNamespace

import pytest

from tests.core.support import insert_media_clip


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the Timeline filmstrip leaf",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _real_filmstrip_project():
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
    from tests.core.support import make_empty_project, insert_media_clip

    media_path = (MEDIA_ROOT / "preview_25fps.mp4").resolve()
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    target = LocalSemanticMediaTarget(
        flavor,
        str(media_path).replace("\\", "/"),
    )
    probe = probe_local_media(
        media_path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    project = make_empty_project(
        name="Filmstrip leaf",
        project_id="filmstrip-leaf-project",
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
        asset_id="asset-film",
        name="Film",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-film",
        track_id=track.id,
        asset_id=asset.id,
        stream_id=stream.id,
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    return project


def _rendered_timeline(project):
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
        _TimelineViewportPayload,
    )
    from movix.core import Time, TimeRange
    from PySide6.QtWidgets import QApplication

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
    )
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(900, 360)
    adapter.show()
    view_model = TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=500,
    )
    envelope = owner.publish_view_model(
        view_model,
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-filmstrip",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    envelope = owner.publish_viewport(
        _TimelineViewportPayload(
            horizontal_scale=Fraction(1, 1),
            offset=(Fraction(0, 1), Fraction(0, 1)),
            logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
            normalized_dpr=Fraction(1, 1),
            visible_time_range=TimeRange(Time.zero(), Time.seconds(2)),
        ),
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        current_tab_id="tab-filmstrip",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    application = QApplication.instance()
    assert application is not None
    application.processEvents()
    assert adapter._set_render_envelope(envelope)
    return owner, adapter


def _session(project):
    context = SimpleNamespace(
        session_id="session-filmstrip",
        source_context_id="source-filmstrip",
        source_context_revision=1,
    )

    def observe():
        return SimpleNamespace(
            project=project,
            state=SimpleNamespace(
                session_id="session-filmstrip",
                project_id=project.id,
                sequence_id=project.sequence.id,
                project_revision=0,
            ),
        )

    return SimpleNamespace(
        _observe_source_context=lambda: context,
        observe=observe,
    )


def _wait_until(application, predicate, *, timeout=15.0) -> None:
    deadline = time.monotonic() + timeout
    while not predicate():
        application.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for filmstrip state")
        time.sleep(0.005)
    application.processEvents()


def _close_filmstrip_owner(owner) -> None:
    owner.close()
    owner._executor.shutdown(wait=True)


def _qml_summary(adapter):
    root = adapter._quick_view.rootObject()
    assert root is not None
    return (
        str(root.property("renderedFilmstripSummary")),
        int(root.property("renderedFilmstripSampleCount")),
    )


def test_real_filmstrip_samples_reach_the_qml_leaf(qt_application: object) -> None:
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: any(
                sample.state == "ready"
                for visual in runtime.filmstrip_visuals
                for sample in visual.samples
            ),
        )
        # Delivery is per sample, so wait for at least two decoded frames
        # before comparing pixels.
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 2,
        )
        summary, count = _qml_summary(adapter)
        assert count > 1
        assert ":ready:" in summary
        assert adapter._filmstrip_image_token_count > 0
        provider = adapter._filmstrip_provider
        images = list(provider._images.values())
        assert images
        assert all(not image.isNull() for image in images)
        assert all(image.width() > 0 and image.height() > 0 for image in images)
        # Distinct sample times on the same bound stream must produce distinct
        # decoded pixels rather than one repeated representative frame.
        assert len({image.constBits().tobytes() for image in images}) > 1
        # Subscription identity is bound by the identity each subscription
        # carries, never by request-list position.
        from movix.ui.qt._workspace_timeline_resource import _filmstrip_token

        for token, subscription in runtime._filmstrip_subscriptions.items():
            assert _filmstrip_token(subscription.request.identity) == token
            expected = runtime._filmstrip_requests.get(
                token
            ) or runtime._filmstrip_prefetch_requests.get(token)
            assert expected == subscription.request
            assert (token in runtime._filmstrip_requests) != (
                token in runtime._filmstrip_prefetch_requests
            )
        # Every sample stays traceable to its own Clip mapping and the
        # Project is never mutated by derived work.
        assert project.timeline.duration == (
            project.timeline.tracks[0].items[0].timeline_range.end
        )
        from movix.core import Time
        assert project.timeline.tracks[0].items[0].elements[0].source_range.start == Time.zero()
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_filmstrip_samples_differ_across_source_times(
    qt_application: object,
) -> None:
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None
    plan = projection._filmstrip_plans["clip-00000000"]
    assert len(plan.cells) > 1
    assert len({cell.timeline_time for cell in plan.cells}) > 1


def test_filmstrip_plan_is_stable_under_scroll_and_resamples_on_zoom() -> None:
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjection,
        _TimelineViewportPayload,
    )
    from movix.core import Time, TimeRange

    project = _real_filmstrip_project()
    view_model = TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=500,
    )

    def projection(offset_x: Fraction, scale: Fraction):
        base = _TimelineRenderProjection(view_model)
        return base._with_viewport(
            _TimelineViewportPayload(
                horizontal_scale=scale,
                offset=(offset_x, Fraction(0, 1)),
                logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
                normalized_dpr=Fraction(1, 1),
                visible_time_range=TimeRange(
                    Time.seconds(offset_x / 500),
                    Time.seconds((offset_x + 700) / 500),
                ),
            )
        )

    first = projection(Fraction(0, 1), Fraction(1, 1))
    second = projection(Fraction(200, 1), Fraction(1, 1))
    third = projection(Fraction(0, 1), Fraction(2, 1))
    first_cells = {
        (cell.local_x, cell.timeline_time)
        for cell in first._filmstrip_plans["clip-00000000"].cells
    }
    second_cells = {
        (cell.local_x, cell.timeline_time)
        for cell in second._filmstrip_plans["clip-00000000"].cells
    }
    shared = {cell[0] for cell in first_cells} & {
        cell[0] for cell in second_cells
    }
    assert shared
    assert dict(first_cells) != dict(second_cells)
    for local_x in shared:
        assert dict(first_cells)[local_x] == dict(second_cells)[local_x]
    assert first._filmstrip_plans["clip-00000000"].cells != (
        third._filmstrip_plans["clip-00000000"].cells
    )


def test_filmstrip_replan_after_zoom_drops_stale_samples(
    qt_application: object,
) -> None:
    from movix.core import Time, TimeRange
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )

        def published_matches_retained() -> bool:
            retained = {
                token for token, _state in runtime.filmstrip_snapshot()
            }
            ready = {
                sample.token
                for visual in runtime.filmstrip_visuals
                for sample in visual.samples
                if sample.state == "ready"
            }
            desired = set(runtime._filmstrip_requests)
            return (
                bool(retained)
                and not runtime._filmstrip_publish_pending
                and retained <= ready
                and ready <= desired
            )

        runtime.on_viewport_changed()
        _wait_until(qt_application, published_matches_retained)
        original = {token for token, _state in runtime.filmstrip_snapshot()}
        envelope = render_owner.envelope
        assert envelope is not None
        envelope = render_owner.publish_viewport(
            _TimelineViewportPayload(
                horizontal_scale=Fraction(2, 1),
                offset=(Fraction(120, 1), Fraction(0, 1)),
                logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
                normalized_dpr=Fraction(1, 1),
                visible_time_range=TimeRange(
                    Time.seconds(Fraction(120, 500)),
                    Time.seconds(Fraction(900, 500)),
                ),
            ),
            tab_id="tab-filmstrip",
            session_id="session-filmstrip",
            runtime_id="runtime-filmstrip",
            runtime_generation=1,
            current_tab_id="tab-filmstrip",
            base_viewport_revision=envelope.viewport_revision,
            expected_renderer_epoch=render_owner.renderer_epoch,
            expected_render_generation=render_owner.render_generation,
        )
        assert envelope is not None
        assert adapter._set_render_envelope(envelope)
        runtime.on_viewport_changed()
        # Wait for the *published envelope* to reflect every retained image, so
        # the assertion never observes a pre-flush intermediate state.
        _wait_until(qt_application, published_matches_retained)
        current = {token for token, _state in runtime.filmstrip_snapshot()}
        ready_tokens = {
            sample.token
            for visual in runtime.filmstrip_visuals
            for sample in visual.samples
            if sample.state == "ready"
        }
        desired_tokens = set(runtime._filmstrip_requests)
        assert current
        assert current <= ready_tokens
        assert ready_tokens <= desired_tokens
        # Stale samples never survive a zoom replan: no token outside the
        # current plan is retained or published.
        stale = original - desired_tokens
        assert not (stale & current)
        assert not (stale & ready_tokens)
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_unusable_media_never_publishes_ready_filmstrip_samples(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import AssetObservedMedia, MediaObservationOwner
    from movix.media import observation_owner as owner_module
    from movix.media import TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )
    from tests.app.test_timeline_media_observation_planning import (
        _timeline_project,
    )
    from tests.ui.test_qt_timeline_resource_runtime import (
        _baseline_for_test,
        _rendered_timeline as _resource_rendered_timeline,
        _resource_session,
    )

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    )

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    render_owner, adapter = _resource_rendered_timeline(project)
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_resource_session(project=project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        for _ in range(40):
            qt_application.processEvents()
            time.sleep(0.005)
        assert not any(
            sample.state == "ready"
            for visual in runtime.filmstrip_visuals
            for sample in visual.samples
        )
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_filmstrip_late_result_after_revoke_never_publishes_ready(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Event

    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.media._frame_sampling import VideoSampleDecoder
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    started = Event()
    release = Event()

    class BlockingDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            started.set()
            while not self.cancel_event.is_set() and not release.is_set():
                release.wait(0.01)
            return super().decode_at(source_time)

    monkeypatch.setattr(
        filmstrip_module, "VideoSampleDecoder", BlockingDecoder
    )
    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        assert started.wait(10)
        from movix.ui.qt._workspace_timeline_resource import _filmstrip_token

        assert runtime._filmstrip_subscriptions
        for token, subscription in runtime._filmstrip_subscriptions.items():
            assert _filmstrip_token(subscription.request.identity) == token
            expected = runtime._filmstrip_requests.get(
                token
            ) or runtime._filmstrip_prefetch_requests.get(token)
            assert expected == subscription.request
            assert (token in runtime._filmstrip_requests) != (
                token in runtime._filmstrip_prefetch_requests
            )
        runtime.revoke(stale=True)
        release.set()
        for _ in range(120):
            qt_application.processEvents()
            time.sleep(0.005)
        assert not any(
            sample.state == "ready"
            for visual in runtime.filmstrip_visuals
            for sample in visual.samples
        )
        assert filmstrip_owner.active_subscription_count == 0
    finally:
        release.set()
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_filmstrip_publication_does_not_cancel_an_armed_blade(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF

    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineFilmstripSample,
        _TimelineFilmstripVisual,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    envelope = render_owner.envelope
    projection = render_owner.projection
    assert envelope is not None and projection is not None

    adapter.set_blade_enabled(True)
    card = envelope.snapshot.cards[0]
    left, top, width, height = adapter._card_window_geometry(card, envelope)
    press = QPointF(float(left + width / 2), float(top + height / 2))
    assert adapter.handle_mouse_press(press) is True
    assert adapter.has_active_blade is True
    generation_before = render_owner.render_generation

    visuals = tuple(
        _TimelineFilmstripVisual(
            card_visual_key=card_key,
            samples=tuple(
                _TimelineFilmstripSample(
                    token=f"fs-blade-{index}",
                    state="ready",
                    local_x=cell.local_x,
                    local_width=cell.local_width,
                    sample_key=cell.sample_key,
                )
                for index, cell in enumerate(plan.cells)
            ),
        )
        for card_key, plan in sorted(projection._filmstrip_plans.items())
    )
    published = render_owner.publish_filmstrip(
        visuals,
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert published is not None
    # Derived pixels must not advance the generation that arms edit gestures.
    assert render_owner.render_generation == generation_before
    assert adapter._set_render_envelope(published)
    assert adapter.has_active_blade is True

    request = adapter.handle_mouse_release(press)
    assert request is not None
    assert request.intent.clip_id == "clip-film"
    adapter.close()


def test_suspend_defers_filmstrip_work_but_keeps_accepted_pixels(
    qt_application: object,
) -> None:
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
        )
        accepted = runtime.filmstrip_snapshot()
        assert accepted

        runtime.suspend_filmstrip()
        assert runtime._filmstrip_subscriptions == {}
        # Accepted pixels stay on screen while the gesture owns the tab.
        assert runtime.filmstrip_snapshot() == accepted
        runtime._plan_filmstrip()
        assert runtime._filmstrip_subscriptions == {}

        runtime.resume_filmstrip()
        assert runtime._filmstrip_suspended is False
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
        )
        assert runtime.filmstrip_snapshot()
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_queue_full_backpressure_recovers_without_another_scroll(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Event
    import threading

    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.core import Time
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.media._frame_sampling import VideoSampleDecoder
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )
    from tests.media.test_timeline_filmstrip import (
        _identity_for_fixture,
        _request,
        _scope,
    )

    started = Event()
    release = Event()
    blocked = {"done": False}

    class BlockingFirstDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            if not blocked["done"]:
                blocked["done"] = True
                started.set()
                while not self.cancel_event.is_set() and not release.is_set():
                    release.wait(0.01)
            return super().decode_at(source_time)

    monkeypatch.setattr(
        filmstrip_module, "VideoSampleDecoder", BlockingFirstDecoder
    )
    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner(
        max_workers=1, max_pending_works=1
    )
    busy_identity = _identity_for_fixture(
        "preview_25fps.mp4", 0, source_time=Time(30, 1)
    )
    filmstrip_owner.subscribe(
        _request(busy_identity, scope=_scope("busy")), lambda _d: None
    )
    assert started.wait(10)

    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        # The single pending-work slot is occupied, so the whole plan is
        # refused with retryable backpressure and a bounded retry is armed.
        assert runtime._filmstrip_retry_attempts >= 1
        assert adapter._filmstrip_image_token_count == 0
        release.set()
        # No further on_viewport_changed()/scroll: retry must self-recover.
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
            timeout=15.0,
        )
        assert runtime.filmstrip_snapshot()
    finally:
        release.set()
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_filmstrip_freshness_check_never_runs_on_the_gui_thread(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    import movix.media.timeline_filmstrip as filmstrip_module
    from movix.core import Time, TimeRange
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
        )
        real_stat = filmstrip_module._stat_regular_file
        main_thread_calls: list[str] = []

        def guarded_stat(path):
            if threading.current_thread() is threading.main_thread():
                main_thread_calls.append(str(path))
                raise AssertionError(
                    "filmstrip freshness check ran on the GUI thread"
                )
            return real_stat(path)

        monkeypatch.setattr(
            filmstrip_module, "_stat_regular_file", guarded_stat
        )
        # Scroll to an overlapping window at the same zoom: the reused tokens
        # are cache hits whose freshness verification must be off-thread.
        envelope = render_owner.envelope
        assert envelope is not None
        scrolled = render_owner.publish_viewport(
            _TimelineViewportPayload(
                horizontal_scale=Fraction(1, 1),
                offset=(Fraction(40, 1), Fraction(0, 1)),
                logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
                normalized_dpr=Fraction(1, 1),
                visible_time_range=TimeRange(
                    Time.seconds(Fraction(40, 500)),
                    Time.seconds(Fraction(900, 500)),
                ),
            ),
            tab_id="tab-filmstrip",
            session_id="session-filmstrip",
            runtime_id="runtime-filmstrip",
            runtime_generation=1,
            current_tab_id="tab-filmstrip",
            base_viewport_revision=envelope.viewport_revision,
            expected_renderer_epoch=render_owner.renderer_epoch,
            expected_render_generation=render_owner.render_generation,
        )
        assert scrolled is not None
        assert adapter._set_render_envelope(scrolled)
        started_at = time.monotonic()
        runtime.on_viewport_changed()
        assert time.monotonic() - started_at < 1.0
        assert main_thread_calls == []
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
        )
        assert main_thread_calls == []
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_backpressure_recovers_after_the_retry_window_is_exhausted(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Event

    import movix.media.timeline_filmstrip as filmstrip_module
    import movix.ui.qt._workspace_timeline_resource as runtime_module
    from movix.core import Time
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.media._frame_sampling import VideoSampleDecoder
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )
    from tests.media.test_timeline_filmstrip import (
        _identity_for_fixture,
        _request,
        _scope,
    )

    monkeypatch.setattr(runtime_module, "_FILMSTRIP_RETRY_DELAY_MS", 10)
    monkeypatch.setattr(runtime_module, "_FILMSTRIP_MAX_RETRY_ATTEMPTS", 2)

    started = Event()
    release = Event()
    blocked = {"done": False}

    class UnresponsiveDecoder(VideoSampleDecoder):
        def decode_at(self, source_time):
            if not blocked["done"]:
                blocked["done"] = True
                started.set()
                release.wait(30)
            return super().decode_at(source_time)

    monkeypatch.setattr(
        filmstrip_module, "VideoSampleDecoder", UnresponsiveDecoder
    )
    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner(
        max_workers=1, max_pending_works=1
    )
    busy_identity = _identity_for_fixture(
        "preview_25fps.mp4", 0, source_time=Time(30, 1)
    )
    filmstrip_owner.subscribe(
        _request(busy_identity, scope=_scope("busy")), lambda _d: None
    )
    assert started.wait(10)

    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        # Exhaust the whole bounded retry window while capacity stays full.
        _wait_until(
            qt_application,
            lambda: runtime._filmstrip_retry_attempts >= 2
            and not runtime._filmstrip_retry_scheduled,
            timeout=8.0,
        )
        assert adapter._filmstrip_image_token_count == 0
        # With every retry spent, only a real capacity release can wake the
        # still-valid requests. No further user scroll happens here.
        release.set()
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
            timeout=15.0,
        )
        assert runtime.filmstrip_snapshot()
    finally:
        release.set()
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_ready_filmstrip_pixels_are_not_veiled_by_status_overlay(
    qt_application: object,
) -> None:
    from PySide6.QtGui import QColor, QImage

    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineFilmstripSample,
        _TimelineFilmstripVisual,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    envelope = render_owner.envelope
    projection = render_owner.projection
    assert envelope is not None and projection is not None
    card = envelope.snapshot.cards[0]
    plan = projection._filmstrip_plans[card.visual_key]
    assert plan.cells

    red = QImage(80, 64, QImage.Format.Format_RGB888)
    red.fill(QColor(255, 0, 0))
    token = "fs-overlay-red"
    adapter._set_filmstrip_images({token: red})
    visuals = tuple(
        _TimelineFilmstripVisual(
            card_visual_key=card_key,
            samples=tuple(
                _TimelineFilmstripSample(
                    token=token,
                    state="ready",
                    local_x=cell.local_x,
                    local_width=cell.local_width,
                    sample_key=cell.sample_key,
                )
                for cell in value.cells
            ),
        )
        for card_key, value in sorted(projection._filmstrip_plans.items())
    )
    published = render_owner.publish_filmstrip(
        visuals,
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert published is not None
    assert adapter._set_render_envelope(published)

    left, top, width, height = adapter._card_window_geometry(card, envelope)
    center_x = int(left + width / 2)
    center_y = int(top + height / 2)
    center = None
    for _ in range(60):
        qt_application.processEvents()
        image = adapter._quick_view.grabWindow()
        candidate = image.pixelColor(center_x, center_y)
        if candidate.red() + candidate.green() + candidate.blue() > 30:
            center = candidate
            break
    assert center is not None
    # The real frames must dominate the card face: the previous full-card
    # resource strip tinted the red pixels toward amber/violet.
    assert center.red() > 180
    assert center.green() < 90
    assert center.blue() < 90


def _ready_filmstrip_visuals(projection, token: str):
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineFilmstripSample,
        _TimelineFilmstripVisual,
    )

    return tuple(
        _TimelineFilmstripVisual(
            card_visual_key=card_key,
            samples=tuple(
                _TimelineFilmstripSample(
                    token=token,
                    state="ready",
                    local_x=cell.local_x,
                    local_width=cell.local_width,
                    sample_key=cell.sample_key,
                )
                for cell in plan.cells
            ),
        )
        for card_key, plan in sorted(projection._filmstrip_plans.items())
    )


def _publish_view_model(owner, project, *, runtime_revision: int):
    from movix.ui.viewmodel import TimelineViewModel

    return owner.publish_view_model(
        TimelineViewModel.from_timeline(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
            pixels_per_second=500,
        ),
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=runtime_revision,
        runtime_revision=runtime_revision,
        selection_correlation="selection-filmstrip",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )


def test_selection_border_stays_visible_over_filmstrip(
    qt_application: object,
) -> None:
    from PySide6.QtGui import QColor, QImage

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    envelope = render_owner.envelope
    projection = render_owner.projection
    assert envelope is not None and projection is not None
    card = envelope.snapshot.cards[0]

    red = QImage(80, 64, QImage.Format.Format_RGB888)
    red.fill(QColor(255, 0, 0))
    token = "fs-border-red"
    adapter._set_filmstrip_images({token: red})
    published = render_owner.publish_filmstrip(
        _ready_filmstrip_visuals(projection, token),
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert published is not None
    assert adapter._set_render_envelope(published)

    selected = render_owner.publish_selection(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=1,
        selection_correlation="selection-filmstrip-selected",
        selected_clip_ids=("clip-film",),
        primary_clip_id="clip-film",
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert selected is not None
    assert adapter._set_render_envelope(selected)

    left, top, width, height = adapter._card_window_geometry(card, selected)
    sample_x = int(left + width / 2)
    sample_y = int(top + 1)
    border = None
    for _ in range(60):
        qt_application.processEvents()
        image = adapter._quick_view.grabWindow()
        candidate = image.pixelColor(sample_x, sample_y)
        if candidate.red() + candidate.green() + candidate.blue() > 60:
            border = candidate
            break
    assert border is not None
    # Selection border (text_primary) must win over the red frames underneath.
    assert border.blue() > 150
    assert border.red() > 150


def test_selection_and_unrelated_move_keep_card_and_sample_delegates(
    qt_application: object,
) -> None:
    from movix.core import Time, TimeRange, TrackKind

    project = _real_filmstrip_project()
    editor = project.edit_timeline(project.timeline.id)
    second_track = editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.MEDIA
    )
    insert_media_clip(editor, editor.project,
        clip_id="clip-two",
        track_id=second_track.id,
        asset_id="asset-film",
        stream_id="video-stream-0",
        at=Time(12, 25),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    render_owner, adapter = _rendered_timeline(project)
    envelope = render_owner.envelope
    projection = render_owner.projection
    assert envelope is not None and projection is not None

    token = "fs-stability"
    adapter._set_filmstrip_images(
        {token: _solid_image(120, 68, (10, 200, 120))}
    )
    published = render_owner.publish_filmstrip(
        _ready_filmstrip_visuals(projection, token),
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert published is not None
    assert adapter._set_render_envelope(published)
    for _ in range(30):
        qt_application.processEvents()

    root = adapter._quick_view.rootObject()
    assert root is not None
    before_cards = _qml_map(root.property("renderedCardDelegateSerials"))
    before_samples = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    assert before_cards and before_samples

    # Selection change must not recreate any card or sample delegate.
    selected = render_owner.publish_selection(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=2,
        selection_correlation="selection-filmstrip-selected",
        selected_clip_ids=("clip-film",),
        primary_clip_id="clip-film",
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert selected is not None
    assert adapter._set_render_envelope(selected)
    for _ in range(10):
        qt_application.processEvents()
    assert _qml_map(root.property("renderedCardDelegateSerials")) == before_cards
    assert (
        _qml_map(root.property("renderedFilmstripDelegateSerials"))
        == before_samples
    )

    # Editing (moving) an unrelated Clip changes its geometry only; the card
    # records and the source-anchored sample arrays stay identical.
    editor.move_clip("clip-two", target_track_id="track-v2", at=Time.seconds(1))
    republished = _publish_view_model(
        render_owner, project, runtime_revision=3
    )
    assert republished is not None
    assert adapter._set_render_envelope(republished)
    for _ in range(10):
        qt_application.processEvents()
    after_cards = _qml_map(root.property("renderedCardDelegateSerials"))
    after_samples = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    # Every card delegate survives the unrelated edit...
    assert after_cards == before_cards
    # ...and the unaffected Clip keeps its sample delegates untouched. The
    # moved Clip may re-plan its visible window, which is expected.
    assert (
        after_samples["clip-00000000"] == before_samples["clip-00000000"]
    )


def _qml_map(value):
    if hasattr(value, "toVariant"):
        value = value.toVariant()
    return dict(value)


def _solid_image(width: int, height: int, rgb: tuple[int, int, int]):
    from PySide6.QtGui import QColor, QImage

    image = QImage(width, height, QImage.Format.Format_RGB888)
    image.fill(QColor(*rgb))
    return image


def _add_second_asset(project, editor):
    from movix.core import (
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

    media_path = (MEDIA_ROOT / "video_only.mp4").resolve()
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    target = LocalSemanticMediaTarget(
        flavor, str(media_path).replace("\\", "/")
    )
    probe = probe_local_media(
        media_path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-two",
        name="two",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    track = editor.add_track(track_id="track-v2", name="V2", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-two",
        track_id=track.id,
        asset_id="asset-two",
        stream_id=stream.id,
        at=Time(12, 25),
        source_range=TimeRange(Time.zero(), Time(2, 5)),
    )
    return media_path


def test_unrelated_move_keeps_unaffected_clip_images_without_redecode(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import Time, TrackKind
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.media._frame_sampling import VideoSampleDecoder
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _real_filmstrip_project()
    editor = project.edit_timeline(project.timeline.id)
    _add_second_asset(project, editor)
    render_owner, adapter = _rendered_timeline(project)

    decoded_paths: list[str] = []
    decoded_samples: list[tuple[str, Time]] = []
    original_init = VideoSampleDecoder.__init__
    original_decode_at = VideoSampleDecoder.decode_at
    original_decode_preview = VideoSampleDecoder.decode_keyframe_preview

    def counting_init(self, source, cancel_event):
        decoded_paths.append(source.target.normalized_absolute_path)
        original_init(self, source, cancel_event)

    def counting_decode_at(self, source_time):
        decoded_samples.append(
            (self._source.target.normalized_absolute_path, source_time)
        )
        return original_decode_at(self, source_time)

    def counting_decode_preview(self, source_time):
        decoded_samples.append(
            (self._source.target.normalized_absolute_path, source_time)
        )
        return original_decode_preview(self, source_time)

    monkeypatch.setattr(VideoSampleDecoder, "__init__", counting_init)
    monkeypatch.setattr(VideoSampleDecoder, "decode_at", counting_decode_at)
    monkeypatch.setattr(
        VideoSampleDecoder,
        "decode_keyframe_preview",
        counting_decode_preview,
    )

    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: bool(runtime._filmstrip_requests)
            and set(runtime._filmstrip_requests)
            <= {
                token for token, state in runtime.filmstrip_snapshot()
                if state == "ready"
            },
            timeout=20.0,
        )
        before_images = dict(runtime._filmstrip_images)
        film_path = str(
            (MEDIA_ROOT / "preview_25fps.mp4").resolve()
        ).replace("\\", "/")
        film_decodes_before = sum(
            1 for path in decoded_paths if path == film_path
        )
        assert film_decodes_before >= 1
        before_decodes = len(decoded_samples)

        # Move the unrelated second Clip: its source mapping is unchanged, but
        # the untouched first Clip must not reload or lose its pixels.
        editor.move_clip("clip-two", target_track_id="track-v2", at=Time.seconds(1))
        republished = _publish_view_model(
            render_owner, project, runtime_revision=1
        )
        assert republished is not None
        assert adapter._set_render_envelope(republished)
        runtime.refresh_project(project, 0)
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        for _ in range(40):
            qt_application.processEvents()
            time.sleep(0.005)

        film_tokens = {
            token
            for token, request in runtime._filmstrip_requests.items()
            if request.identity.asset_id == "asset-film"
        }
        assert film_tokens
        assert film_tokens <= set(before_images)
        assert all(
            runtime._filmstrip_images[token] is before_images[token]
            for token in film_tokens
        )
        # No visible sample of the untouched Clip is decoded again. Neighbour
        # prefetch may decode *other* source times; it must never re-decode a
        # cell that already has accepted pixels.
        visible_times = {
            request.identity.source_presentation_time
            for request in runtime._filmstrip_requests.values()
            if request.identity.asset_id == "asset-film"
        }
        redecoded = {
            source_time
            for path, source_time in decoded_samples[before_decodes:]
            if path == film_path and source_time in visible_times
        }
        assert redecoded == set()
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def _scroll_viewport(owner, adapter, offset_x: int) -> object:
    from movix.core import Time, TimeRange
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    envelope = owner.envelope
    assert envelope is not None
    scrolled = owner.publish_viewport(
        _TimelineViewportPayload(
            horizontal_scale=Fraction(1, 1),
            offset=(Fraction(offset_x, 1), Fraction(0, 1)),
            logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
            normalized_dpr=Fraction(1, 1),
            visible_time_range=TimeRange(
                Time.seconds(Fraction(offset_x, 500)),
                Time.seconds(Fraction(offset_x + 800, 500)),
            ),
        ),
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        current_tab_id="tab-filmstrip",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert scrolled is not None
    assert adapter._set_render_envelope(scrolled)
    return scrolled


def _live_ready_tokens(runtime) -> set[str]:
    return {
        sample.token
        for visual in runtime.filmstrip_visuals
        for sample in visual.samples
        if sample.state == "ready"
    }


def test_scrollbar_steps_never_blank_ready_samples_mid_operation(
    qt_application: object,
) -> None:
    """The leaf is observed *during* the scroll, not only after it settles."""

    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        filmstrip_owner=filmstrip_owner,
        observation_owner=observation_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 2,
        )
        # Provider images may still be temporary previews. This regression
        # specifically verifies that accurate pixels survive a scroll.
        _wait_until(qt_application, lambda: bool(_live_ready_tokens(runtime)))
        retained_start = _live_ready_tokens(runtime)
        assert retained_start
        previous = retained_start
        for offset in (40, 80, 120, 160):
            _scroll_viewport(render_owner, adapter, offset)
            # Observe immediately, before any late delivery can fill new cells:
            # every overlapping already-loaded sample must still be published
            # ready and its pixels must still be resident in the provider.
            runtime.on_viewport_changed()
            ready_now = _live_ready_tokens(runtime)
            assert ready_now
            desired = set(runtime._filmstrip_requests)
            assert ready_now <= desired
            assert ready_now & previous
            assert adapter._filmstrip_image_token_count >= len(ready_now)
            previous = ready_now
        # No step ever forced a whole-screen ready -> pending -> ready cycle.
        assert previous
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_inserting_a_card_does_not_recreate_existing_delegates(
    qt_application: object,
) -> None:
    """``TE-REQ-122``: a new Clip's card must not rebuild existing delegates."""

    from movix.core import Time, TimeRange, TrackKind

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None

    token = "fs-card-insert"
    image = _solid_image(120, 68, (10, 200, 120))
    adapter._set_filmstrip_images({token: image})
    published = render_owner.publish_filmstrip(
        _ready_filmstrip_visuals(projection, token),
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert published is not None
    assert adapter._set_render_envelope(published)
    for _ in range(20):
        qt_application.processEvents()
    root = adapter._quick_view.rootObject()
    assert root is not None
    before_cards = _qml_map(root.property("renderedCardDelegateSerials"))
    before_samples = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    assert before_cards and before_samples

    # Simulate the card set change produced by placing an additional Clip.
    editor = project.edit_timeline(project.timeline.id)
    second = editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.MEDIA
    )
    insert_media_clip(editor, editor.project,
        clip_id="clip-second",
        track_id=second.id,
        asset_id="asset-film",
        stream_id="video-stream-0",
        at=Time(12, 25),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    republished = _publish_view_model(render_owner, project, runtime_revision=5)
    assert republished is not None
    assert adapter._set_render_envelope(republished)
    for _ in range(20):
        qt_application.processEvents()

    after_cards = _qml_map(root.property("renderedCardDelegateSerials"))
    after_samples = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    # The pre-existing card and its samples are untouched by the insertion.
    assert before_cards["clip-00000000"] == after_cards["clip-00000000"]
    assert set(after_cards) > set(before_cards)
    assert (
        before_samples["clip-00000000"]
        == after_samples["clip-00000000"]
    )
    # The retained provider image object is the exact same pixel buffer.
    assert adapter._filmstrip_provider._images[token] is image
    adapter.close()


def test_media_revision_change_drops_retained_images(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A changed Asset may never keep serving its previous revision's pixels."""

    from types import SimpleNamespace

    import movix.ui.qt._workspace_timeline_resource as runtime_module
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        filmstrip_owner=filmstrip_owner,
        observation_owner=observation_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
        )
        assert "asset-film" in runtime._accepted_media
        stale_tokens = {
            token
            for token, request in runtime._filmstrip_requests.items()
            if request.identity.asset_id == "asset-film"
        }
        assert stale_tokens

        monkeypatch.setattr(
            runtime_module,
            "_classify_timeline_media_against_asset",
            lambda **_kwargs: SimpleNamespace(
                token="changed",
                status_text="Media changed",
            ),
        )
        runtime._plan_filmstrip()
        assert "asset-film" not in runtime._accepted_media
        assert not (stale_tokens & set(runtime._filmstrip_images))
        assert not (stale_tokens & set(runtime._filmstrip_requests))
        assert runtime._filmstrip_subscriptions == {}
        assert adapter._filmstrip_image_token_count == 0
        assert not any(
            sample.state == "ready"
            for visual in runtime.filmstrip_visuals
            for sample in visual.samples
        )
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_first_observation_classified_changed_never_starts_sampling(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A changed first observation must not become a sampling identity."""

    from types import SimpleNamespace

    import movix.ui.qt._workspace_timeline_resource as runtime_module
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    # The very first owner delivery classifies the Asset against its Project
    # baseline as changed, so no successful sampling path may be armed.
    monkeypatch.setattr(
        runtime_module,
        "_classify_timeline_media_against_asset",
        lambda **_kwargs: SimpleNamespace(
            token="changed",
            status_text="Media changed",
        ),
    )
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        filmstrip_owner=filmstrip_owner,
        observation_owner=observation_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None
            and any(
                visual.token == "changed"
                for visual in runtime.resource_visuals
            ),
        )
        runtime.on_viewport_changed()
        # Planning with no accepted media is synchronous: wait for the leaf to
        # settle on honest pending placeholders instead of a fixed sleep.
        _wait_until(
            qt_application,
            lambda: bool(runtime.filmstrip_visuals)
            and all(
                sample.state == "pending"
                for visual in runtime.filmstrip_visuals
                for sample in visual.samples
            ),
        )
        assert "asset-film" not in runtime._accepted_media
        assert runtime._filmstrip_requests == {}
        assert runtime._filmstrip_subscriptions == {}
        assert runtime._filmstrip_images == {}
        assert adapter._filmstrip_image_token_count == 0
        assert not any(
            sample.state == "ready"
            for visual in runtime.filmstrip_visuals
            for sample in visual.samples
        )
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_changed_media_late_delivery_never_refills_images(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real READY staged before a changed Asset may not fill pixels."""

    from threading import Lock

    import movix.ui.qt._workspace_timeline_resource as runtime_module
    from PySide6.QtCore import Qt
    from movix.media import (
        MediaObservationOwner,
        MediaSampleLifecycle,
        TimelineFilmstripOwner,
    )
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
        _filmstrip_token,
    )

    staged: list[object] = []
    staged_lock = Lock()
    holding = {"active": True}
    real_subscribe = TimelineFilmstripOwner.subscribe_batch

    def subscribe_batch(self, requests, continuation):
        # Stage the owner's real continuation at the Qt delivery boundary so a
        # genuinely decoded READY can be held before it reaches acceptance.
        def stage(delivery):
            with staged_lock:
                if holding["active"]:
                    staged.append(delivery)
                    return
            continuation(delivery)

        return real_subscribe(self, requests, stage)

    monkeypatch.setattr(
        TimelineFilmstripOwner, "subscribe_batch", subscribe_batch
    )
    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        filmstrip_owner=filmstrip_owner,
        observation_owner=observation_owner,
        parent=adapter,
    )
    forward = runtime._signals.filmstrip_delivery.emit
    accepted: list[object] = []
    runtime._signals.filmstrip_delivery.connect(
        lambda delivery: accepted.append(delivery),
        Qt.ConnectionType.QueuedConnection,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()

        def _ready_staged() -> list[object]:
            with staged_lock:
                return [
                    delivery
                    for delivery in staged
                    if delivery.lifecycle is MediaSampleLifecycle.READY
                    and delivery.result.artifact is not None
                    and _filmstrip_token(delivery.request.identity)
                    in runtime._filmstrip_requests
                ]

        # Wait for a real, decoded READY that still matches the live request.
        _wait_until(qt_application, lambda: bool(_ready_staged()))
        ready = _ready_staged()
        stale_tokens = {
            _filmstrip_token(delivery.request.identity)
            for delivery in ready
        }
        assert stale_tokens

        # While that READY sits staged, the Asset becomes changed and the
        # runtime re-plans, revoking acceptance for the old revision.
        monkeypatch.setattr(
            runtime_module,
            "_classify_timeline_media_against_asset",
            lambda **_kwargs: SimpleNamespace(
                token="changed",
                status_text="Media changed",
            ),
        )
        runtime._plan_filmstrip()
        assert "asset-film" not in runtime._accepted_media
        assert not (stale_tokens & set(runtime._filmstrip_requests))
        assert not (stale_tokens & set(runtime._filmstrip_images))
        assert adapter._filmstrip_image_token_count == 0

        # Release the already-decoded READY through the existing Qt signal and
        # prove each one reaches the acceptance slot.
        with staged_lock:
            holding["active"] = False
            to_forward = list(staged)
        for delivery in to_forward:
            forward(delivery)
        _wait_until(
            qt_application,
            lambda: len(accepted) >= len(to_forward),
        )
        # The recorder slot is connected after the runtime's acceptance slot,
        # so seeing the stale tokens here proves the old READY reached and was
        # processed by the Qt acceptance path rather than being dropped early.
        assert stale_tokens & {
            _filmstrip_token(delivery.request.identity)
            for delivery in accepted
        }

        assert not (stale_tokens & set(runtime._filmstrip_images))
        assert adapter._filmstrip_image_token_count == 0
        assert not any(
            sample.state == "ready"
            for visual in runtime.filmstrip_visuals
            for sample in visual.samples
        )
    finally:
        with staged_lock:
            holding["active"] = False
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_valid_observation_after_changed_resamples_filmstrip(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Recovering to a valid observation rebuilds the samples honestly."""

    from types import SimpleNamespace

    import movix.ui.qt._workspace_timeline_resource as runtime_module
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    original = runtime_module._classify_timeline_media_against_asset
    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        filmstrip_owner=filmstrip_owner,
        observation_owner=observation_owner,
        parent=adapter,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
        )

        monkeypatch.setattr(
            runtime_module,
            "_classify_timeline_media_against_asset",
            lambda **_kwargs: SimpleNamespace(
                token="changed",
                status_text="Media changed",
            ),
        )
        runtime._plan_filmstrip()
        assert "asset-film" not in runtime._accepted_media
        assert adapter._filmstrip_image_token_count == 0

        # A fresh, valid observation delivery re-establishes acceptance.
        monkeypatch.setattr(
            runtime_module,
            "_classify_timeline_media_against_asset",
            original,
        )
        runtime.refresh_project(project, 0)
        _wait_until(
            qt_application,
            lambda: adapter._filmstrip_image_token_count >= 1,
        )
        assert "asset-film" in runtime._accepted_media
        _wait_until(
            qt_application,
            lambda: any(
                sample.state == "ready"
                for visual in runtime.filmstrip_visuals
                for sample in visual.samples
            ),
        )
        assert any(
            sample.state == "ready"
            for visual in runtime.filmstrip_visuals
            for sample in visual.samples
        )
    finally:
        runtime.close()
        _close_filmstrip_owner(filmstrip_owner)
        observation_owner.close()


def test_removing_a_card_keeps_the_remaining_card_and_sample_delegates(
    qt_application: object,
) -> None:
    """``TE-REQ-123``/F-FAIL-04: deleting a Clip never rebuilds other cards."""

    from movix.core import Time, TimeRange, TrackKind

    project = _real_filmstrip_project()
    editor = project.edit_timeline(project.timeline.id)
    second = editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.MEDIA
    )
    insert_media_clip(editor, editor.project,
        clip_id="clip-second",
        track_id=second.id,
        asset_id="asset-film",
        stream_id="video-stream-0",
        at=Time(12, 25),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None

    token = "fs-card-remove"
    image = _solid_image(120, 68, (10, 200, 120))
    adapter._set_filmstrip_images({token: image})
    published = render_owner.publish_filmstrip(
        _ready_filmstrip_visuals(projection, token),
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert published is not None
    assert adapter._set_render_envelope(published)
    for _ in range(20):
        qt_application.processEvents()
    root = adapter._quick_view.rootObject()
    assert root is not None
    before_cards = _qml_map(root.property("renderedCardDelegateSerials"))
    before_samples = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    assert len(before_cards) >= 2 and before_samples

    editor.remove_clip("clip-second")
    republished = _publish_view_model(render_owner, project, runtime_revision=6)
    assert republished is not None
    assert adapter._set_render_envelope(republished)
    for _ in range(20):
        qt_application.processEvents()

    after_cards = _qml_map(root.property("renderedCardDelegateSerials"))
    after_samples = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    assert root.property("renderedCardCount") == 1
    assert before_cards["clip-00000000"] == after_cards["clip-00000000"]
    assert (
        before_samples["clip-00000000"]
        == after_samples["clip-00000000"]
    )
    assert adapter._filmstrip_provider._images[token] is image
    adapter.close()


def _cell_visuals(projection, token: str, state: str):
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineFilmstripSample,
        _TimelineFilmstripVisual,
    )

    return tuple(
        _TimelineFilmstripVisual(
            card_visual_key=card_key,
            samples=tuple(
                _TimelineFilmstripSample(
                    token=token if state == "ready" else "",
                    state=state,
                    local_x=cell.local_x,
                    local_width=cell.local_width,
                    sample_key=cell.sample_key,
                )
                for cell in plan.cells
            ),
        )
        for card_key, plan in sorted(projection._filmstrip_plans.items())
    )


def test_pending_to_ready_updates_the_sample_in_place(
    qt_application: object,
) -> None:
    """A delivered sample updates its row; it must not recreate the delegate."""

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    projection = render_owner.projection
    assert projection is not None

    pending = render_owner.publish_filmstrip(
        _cell_visuals(projection, "", "pending"),
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert pending is not None
    assert adapter._set_render_envelope(pending)
    for _ in range(20):
        qt_application.processEvents()
    root = adapter._quick_view.rootObject()
    assert root is not None
    before = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    assert before

    token = "fs-in-place"
    adapter._set_filmstrip_images(
        {token: _solid_image(80, 64, (10, 200, 120))}
    )
    ready = render_owner.publish_filmstrip(
        _cell_visuals(projection, token, "ready"),
        expected_renderer_epoch=render_owner.renderer_epoch,
        expected_render_generation=render_owner.render_generation,
    )
    assert ready is not None
    assert adapter._set_render_envelope(ready)
    for _ in range(20):
        qt_application.processEvents()

    after = _qml_map(root.property("renderedFilmstripDelegateSerials"))
    # Same rows, same delegates: only the role bindings changed.
    assert after == before
    summary, count = _qml_summary(adapter)
    assert count > 0
    assert ":ready:" in summary
    adapter.close()


def _publish_test_viewport(
    owner,
    adapter,
    *,
    offset_x=Fraction(0, 1),
    scale=Fraction(1, 1),
):
    from movix.core import Time, TimeRange
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    envelope = owner.envelope
    content_width = Fraction(900, 1) / scale
    payload = _TimelineViewportPayload(
        horizontal_scale=scale,
        offset=(offset_x, Fraction(0, 1)),
        logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(
            Time.seconds(offset_x / 500),
            Time.seconds((offset_x + content_width) / 500),
        ),
    )
    published = owner.publish_viewport(
        payload,
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        current_tab_id="tab-filmstrip",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert published is not None
    assert adapter._set_render_envelope(published)
    return published


def _all_visible_ready(runtime) -> bool:
    samples = [
        sample
        for visual in runtime.filmstrip_visuals
        for sample in visual.samples
    ]
    return bool(samples) and all(sample.state == "ready" for sample in samples)


def _filmstrip_runtime(qt_application):
    from movix.media import MediaObservationOwner, TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _real_filmstrip_project()
    render_owner, adapter = _rendered_timeline(project)
    observation_owner = MediaObservationOwner(max_workers=2)
    filmstrip_owner = TimelineFilmstripOwner()
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-filmstrip",
        session_id="session-filmstrip",
        runtime_id="runtime-filmstrip",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=_session(project),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner,
        parent=adapter,
    )
    _wait_until(
        qt_application,
        lambda: runtime.accepted_evidence is not None,
        timeout=60.0,
    )
    runtime.on_viewport_changed()
    return (
        project,
        render_owner,
        adapter,
        runtime,
        observation_owner,
        filmstrip_owner,
    )


def _dispose_runtime(application, adapter, runtime, observation_owner, owner):
    runtime.close()
    adapter.close()
    owner.close()
    owner._executor.shutdown(wait=True)
    observation_owner.close()
    application.processEvents()


def test_scrolling_into_a_prefetched_cell_fills_it(qt_application) -> None:
    """A cell that was only prefetched must not stay blank when it appears."""

    (
        _project,
        render_owner,
        adapter,
        runtime,
        observation_owner,
        filmstrip_owner,
    ) = _filmstrip_runtime(qt_application)
    try:
        _wait_until(
            qt_application, lambda: _all_visible_ready(runtime), timeout=60.0
        )
        # Idle viewport: the bounded prefetch margin is subscribed.
        runtime.on_viewport_changed()
        _wait_until(
            qt_application,
            lambda: bool(runtime._filmstrip_prefetch_requests),
            timeout=30.0,
        )
        prefetched = set(runtime._filmstrip_prefetch_requests)
        assert prefetched

        _publish_test_viewport(
            render_owner, adapter, offset_x=Fraction(320, 1)
        )
        runtime.on_viewport_changed()
        newly_visible = set(runtime._filmstrip_requests) & prefetched
        assert newly_visible, "the scrolled viewport reuses prefetched cells"
        _wait_until(
            qt_application,
            lambda: all(
                runtime._filmstrip_states.get(token) in {"preview", "ready"}
                for token in newly_visible
            ),
            timeout=30.0,
        )
        # Every visible cell still has exactly one authoritative subscription.
        for token, subscription in runtime._filmstrip_subscriptions.items():
            expected = runtime._filmstrip_requests.get(
                token
            ) or runtime._filmstrip_prefetch_requests.get(token)
            assert subscription.request == expected
    finally:
        _dispose_runtime(
            qt_application,
            adapter,
            runtime,
            observation_owner,
            filmstrip_owner,
        )


def test_zoom_borrows_neighbour_pictures_then_replaces_them(
    qt_application,
) -> None:
    """Zoom keeps pictures from the remembered grid, never as exact evidence."""

    (
        _project,
        render_owner,
        adapter,
        runtime,
        observation_owner,
        filmstrip_owner,
    ) = _filmstrip_runtime(qt_application)
    try:
        _wait_until(
            qt_application, lambda: _all_visible_ready(runtime), timeout=60.0
        )
        before = {
            token: image for token, image in runtime._filmstrip_images.items()
        }
        assert before

        _publish_test_viewport(render_owner, adapter, scale=Fraction(2, 1))
        runtime.on_viewport_changed()
        borrowed = {
            token: quality
            for token, quality in runtime._filmstrip_qualities.items()
            if quality == "NEIGHBOUR_PREVIEW"
        }
        assert borrowed, "a zoom re-grid must keep pictures on screen"
        for token in borrowed:
            origin = runtime._filmstrip_origins[token]
            assert origin != token
            assert token not in before or origin in before
        states = {
            sample.state
            for visual in render_owner.envelope.snapshot.filmstrip_visuals
            for sample in visual.samples
        }
        assert "preview" in states
        # Exact refinement replaces every borrowed picture.
        _wait_until(
            qt_application, lambda: _all_visible_ready(runtime), timeout=90.0
        )
        assert not runtime._filmstrip_qualities
        assert not runtime._filmstrip_origins
    finally:
        _dispose_runtime(
            qt_application,
            adapter,
            runtime,
            observation_owner,
            filmstrip_owner,
        )


def test_viewport_plan_throttle_is_not_a_debounce(qt_application) -> None:
    """A change stream faster than the window must never starve planning."""

    (
        _project,
        render_owner,
        adapter,
        runtime,
        observation_owner,
        filmstrip_owner,
    ) = _filmstrip_runtime(qt_application)
    try:
        counts: list[float] = []
        original = runtime._plan_filmstrip

        def counted():
            counts.append(time.monotonic())
            original()

        runtime._plan_filmstrip = counted
        started = time.monotonic()
        for index in range(20):
            _publish_test_viewport(
                render_owner, adapter, offset_x=Fraction(index * 8, 1)
            )
            runtime.on_viewport_changed_coalesced()
            qt_application.processEvents()
            time.sleep(0.005)
        burst = time.monotonic() - started
        during = [value for value in counts if value - started < burst]
        assert during, "a continuous change stream planned nothing at all"
        _wait_until(
            qt_application,
            lambda: len(counts) >= 2,
            timeout=5.0,
        )
    finally:
        _dispose_runtime(
            qt_application,
            adapter,
            runtime,
            observation_owner,
            filmstrip_owner,
        )
