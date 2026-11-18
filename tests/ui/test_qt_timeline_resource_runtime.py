from __future__ import annotations

from threading import Event
import importlib.util
import time
from types import SimpleNamespace

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _rendered_timeline(project):
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
    )
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    envelope = owner.publish_view_model(
        TimelineViewModel.from_timeline(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
        ),
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-resource",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    application.processEvents()
    assert adapter._set_render_envelope(envelope)
    return owner, adapter


def _wait_until(application, predicate) -> None:
    deadline = time.monotonic() + 3
    while not predicate():
        application.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Timeline resource state")
        time.sleep(0.005)
    application.processEvents()


def _resource_session(*, project=None):
    context = SimpleNamespace(
        session_id="session-resource",
        source_context_id="source-resource",
        source_context_revision=4,
    )
    session = SimpleNamespace(_observe_source_context=lambda: context)
    if project is not None:
        session.observe = lambda: SimpleNamespace(
            project=project,
            state=SimpleNamespace(
                session_id="session-resource",
                project_id=project.id,
                sequence_id=project.sequence.id,
                project_revision=0,
            ),
        )
    return session


def _resource_runtime(
    project,
    render_owner,
    adapter,
    observation_owner,
    *,
    session=None,
    filmstrip_owner=None,
):
    from movix.media import TimelineFilmstripOwner
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    return _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session or _resource_session(),
        render_owner=render_owner,
        render_view=adapter,
        observation_owner=observation_owner,
        filmstrip_owner=filmstrip_owner or TimelineFilmstripOwner(),
        parent=adapter,
    )


def _resource_visuals_by_clip(render_owner):
    envelope = render_owner.envelope
    projection = render_owner.projection
    assert envelope is not None
    assert projection is not None
    return {
        str(projection._resolve_clip_id(visual.visual_key)): visual
        for visual in envelope.snapshot.resource_visuals
    }


def _qml_resource_summary(adapter) -> tuple[str, str]:
    root = adapter._quick_view.rootObject()
    assert root is not None
    return (
        str(root.property("renderedResourceTokenSummary")),
        str(root.property("renderedResourceStatusSummary")),
    )


def test_timeline_runtime_projects_one_opaque_resource_per_media_clip(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import AssetObservedMedia
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    )
    render_owner, adapter = _rendered_timeline(project)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
        session=_resource_session(project=project),
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        media_visuals = _resource_visuals_by_clip(render_owner)
        assert set(media_visuals) == {"clip-a-1", "clip-a-2", "clip-b"}
        assert len({visual.visual_key for visual in media_visuals.values()}) == 3
        assert {visual.token for visual in media_visuals.values()} == {
            "unverified"
        }
        assert all("asset-" not in repr(visual) for visual in media_visuals.values())
        assert all("/" not in repr(visual) for visual in media_visuals.values())
        token_summary, status_summary = _qml_resource_summary(adapter)
        assert "clip-00000000:V:unverified" in token_summary
        assert "clip-00000000:Media" in status_summary
        assert "asset-" not in token_summary + status_summary
        assert "/" not in token_summary + status_summary
        assert observation_owner.active_batch_count == 0
    finally:
        runtime.close()
        observation_owner.close()


@pytest.mark.parametrize(
    ("container_index", "expected_token"),
    ((None, "unbound"), (1, "binding_mismatch")),
)
def test_timeline_runtime_projects_clip_binding_states(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
    container_index: int | None,
    expected_token: str,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import AssetObservedMedia
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    binding = (
        None
        if container_index is None
        else ContainerStreamBinding(container_index, StreamKind.VIDEO, 12)
    )
    project = _timeline_project(binding=binding)
    render_owner, adapter = _rendered_timeline(project)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        assert {visual.token for visual in runtime.resource_visuals} == {
            expected_token
        }
        token_summary, _status_summary = _qml_resource_summary(adapter)
        assert f":{expected_token}" in token_summary
    finally:
        runtime.close()
        observation_owner.close()


def test_timeline_runtime_keeps_same_asset_clip_bindings_independent(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import AssetObservedMedia
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project(
        asset_a_streams=(
            (
                "stream-asset-a-0",
                ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
            (
                "stream-asset-a-1",
                ContainerStreamBinding(1, StreamKind.VIDEO, 12),
            ),
        ),
    )
    render_owner, adapter = _rendered_timeline(project)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        assert {
            clip_id: visual.token
            for clip_id, visual in _resource_visuals_by_clip(render_owner).items()
        } == {
            "clip-a-1": "unverified",
            "clip-a-2": "binding_mismatch",
            "clip-b": "unbound",
        }
        token_summary, _status_summary = _qml_resource_summary(adapter)
        assert "clip-00000001:V:unverified" in token_summary
        assert "clip-00000002:V:binding_mismatch" in token_summary
        assert "clip-00000000:V:unbound" in token_summary
    finally:
        runtime.close()
        observation_owner.close()


def test_timeline_runtime_revoke_discards_late_delivery(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project()
    render_owner, adapter = _rendered_timeline(project)
    started = Event()
    release = Event()

    def observe_until_release(*_args, **_kwargs):
        started.set()
        while not release.wait(0.005):
            pass
        return _observed_for_test()

    monkeypatch.setattr(owner_module, "observe_media_target", observe_until_release)
    observation_owner = owner_module.MediaObservationOwner(max_workers=1)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
    )
    try:
        assert started.wait(1)
        runtime.revoke(stale=True)
        release.set()
        _wait_until(qt_application, lambda: not observation_owner.active_batch_count)
        assert runtime.accepted_evidence is None
        assert all(
            visual.token == "pending"
            for visual in render_owner.envelope.snapshot.resource_visuals
        )
        token_summary, _status_summary = _qml_resource_summary(adapter)
        assert ":pending" in token_summary
    finally:
        release.set()
        runtime.close()
        observation_owner.close()


def test_timeline_runtime_reactivation_resets_final_visual_to_pending(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import AssetObservedMedia
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    )
    render_owner, adapter = _rendered_timeline(project)
    started = Event()
    release = Event()

    def observe_until_release(asset_id, _target, *, location, **_kwargs):
        started.set()
        while not release.wait(0.005):
            pass
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe_until_release)
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
    )
    try:
        assert started.wait(1)
        release.set()
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        assert {visual.token for visual in runtime.resource_visuals} == {
            "unverified"
        }

        runtime.revoke(stale=True)
        started.clear()
        release.clear()
        runtime.activate(project, 0)
        assert {visual.token for visual in runtime.resource_visuals} == {"pending"}
        assert started.wait(1)
        release.set()
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        assert {visual.token for visual in runtime.resource_visuals} == {
            "unverified"
        }
    finally:
        release.set()
        runtime.close()
        observation_owner.close()


def test_timeline_runtime_discards_delivery_after_binding_change(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    )
    changed_project = _timeline_project(
        binding=ContainerStreamBinding(1, StreamKind.VIDEO, 12),
    )
    render_owner, adapter = _rendered_timeline(project)
    started = Event()
    release = Event()

    def observe_until_release(*_args, **_kwargs):
        started.set()
        while not release.wait(0.005):
            pass
        return _observed_for_test()

    monkeypatch.setattr(owner_module, "observe_media_target", observe_until_release)
    current_project = {"value": project}
    session = _resource_session()
    session.observe = lambda: SimpleNamespace(
        project=current_project["value"],
        state=SimpleNamespace(
            session_id="session-resource",
            project_id=project.id,
            sequence_id=project.sequence.id,
            project_revision=0,
        ),
    )
    observation_owner = owner_module.MediaObservationOwner(max_workers=1)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
        session=session,
    )
    try:
        assert started.wait(1)
        current_project["value"] = changed_project
        release.set()
        _wait_until(qt_application, lambda: not observation_owner.active_batch_count)
        assert runtime.accepted_evidence is None
        assert {visual.token for visual in runtime.resource_visuals} == {"pending"}
    finally:
        release.set()
        runtime.close()
        observation_owner.close()


def test_viewport_plan_coalesces_to_one_settled_replan(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A burst of viewport changes is throttled to the latest viewport.

    The smooth follow pan publishes one accepted offset per 16 ms step; the
    resource runtime must not re-plan (and re-subscribe samples) for each
    intermediate offset, but must still fill the final viewport. Planning is a
    throttle, not a debounce: the first change after a pause runs immediately
    (so a zoom re-grid never paints an all-pending frame) and the rest of the
    burst is collapsed into one trailing plan of the latest viewport. Revoke
    cancels any plan that has not run yet.
    """

    from movix.media import AssetObservedMedia
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project()
    render_owner, adapter = _rendered_timeline(project)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(asset_id, location, _baseline_for_test())

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
        session=_resource_session(project=project),
    )
    calls: list[str] = []
    monkeypatch.setattr(
        runtime, "_plan_filmstrip", lambda: calls.append("filmstrip")
    )
    monkeypatch.setattr(
        runtime, "_plan_waveform", lambda: calls.append("waveform")
    )
    try:
        # Wait for the initial observation delivery to finish so no later
        # delivery can satisfy the call counter out from under the assertion.
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        calls.clear()
        runtime.on_viewport_changed_coalesced()
        # Leading edge: the first change after a pause plans right away.
        assert calls == ["filmstrip", "waveform"]
        calls.clear()
        runtime.on_viewport_changed_coalesced()
        runtime.on_viewport_changed_coalesced()
        # Inside the throttle window the stream is coalesced, not re-planned.
        assert calls == []
        assert runtime._viewport_plan_pending is True
        # The single deferred plan runs on the latest accepted viewport.
        _wait_until(
            qt_application,
            lambda: calls == ["filmstrip", "waveform"],
        )
        assert runtime._viewport_plan_pending is False
        # An explicit flush is idempotent once the deferred plan already ran.
        runtime.flush_viewport_plan()
        assert calls == ["filmstrip", "waveform"]

        # Revoke invalidates a pending plan before it can run.
        runtime.on_viewport_changed_coalesced()
        assert runtime._viewport_plan_pending is True
        runtime.revoke(stale=False)
        assert runtime._viewport_plan_pending is False
        runtime.flush_viewport_plan()
        assert calls == ["filmstrip", "waveform"]
    finally:
        runtime.close()
        observation_owner.close()


def _baseline_for_test():
    from tests.preflight.expected_media_support import expected_media_baseline

    return expected_media_baseline()


def _observed_for_test():
    from movix.media import AssetObservedMedia, MediaLocationObservation, MediaUriKind

    baseline = _baseline_for_test()
    return AssetObservedMedia(
        "asset-a",
        MediaLocationObservation(
            "/project/media/asset-a.mov",
            MediaUriKind.ABSOLUTE_LOCAL,
            "asset-a-location",
        ),
        baseline,
    )


def test_viewport_plan_marks_the_playhead_sample_interactive() -> None:
    """The planned cell under the playhead is scheduled before its peers."""

    from movix.core import Time
    from movix.media import TimelineFilmstripSamplePriority
    from movix.ui.qt._workspace_timeline_resource import _interactive_sample_key

    cells = tuple(
        SimpleNamespace(
            sample_key=f"card|step|{index}",
            timeline_time=Time.seconds(index),
        )
        for index in range(4)
    )
    # Half a step is the tolerance: the cell whose span contains the playhead.
    assert _interactive_sample_key(cells, Time.seconds(1)) == "card|step|1"
    assert (
        _interactive_sample_key(cells, Time.seconds(1) + Time(3, 5))
        == "card|step|2"
    )
    # A playhead far outside the card's planned cells selects nothing.
    assert _interactive_sample_key(cells, Time.seconds(30)) is None
    assert _interactive_sample_key((), Time.zero()) is None
    assert _interactive_sample_key(cells, None) is None
    assert (
        TimelineFilmstripSamplePriority.INTERACTIVE.value
        < TimelineFilmstripSamplePriority.VISIBLE.value
    )


def test_timeline_runtime_marks_a_verified_asset_from_the_container_index(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A verified Asset is re-proved from the index, never decoded again.

    The persisted ``FULL_SCAN_READY`` record owns the cadence proof, so the
    Timeline card may claim verified media from a fresh container index. Asking
    for ``FULL_SCAN`` here left every Clip on ``V pending`` for the whole length
    of a whole-file scan.
    """

    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import AssetObservedMedia, CadenceProbeMode
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project
    from tests.preflight.expected_media_support import (
        container_index_observation,
    )

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
        expected_baseline=_baseline_for_test(),
    )
    render_owner, adapter = _rendered_timeline(project)
    modes: list[CadenceProbeMode] = []

    def observe(asset_id, _target, *, location, **kwargs):
        modes.append(kwargs.get("cadence_probe_mode", CadenceProbeMode.NONE))
        assert kwargs.get("cadence_probe_mode") is not CadenceProbeMode.FULL_SCAN
        observation = container_index_observation(_observed_for_test())
        return AssetObservedMedia(
            asset_id,
            location,
            observation.revision_signature,
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _resource_runtime(
        project,
        render_owner,
        adapter,
        observation_owner,
    )
    try:
        _wait_until(
            qt_application,
            lambda: runtime.accepted_evidence is not None,
        )
        assert {
            clip_id: visual.token
            for clip_id, visual in _resource_visuals_by_clip(render_owner).items()
        } == {
            "clip-a-1": "match",
            "clip-a-2": "match",
            "clip-b": "match",
        }
        token_summary, status_summary = _qml_resource_summary(adapter)
        assert "clip-00000001:V:match" in token_summary
        assert "Media verified" in status_summary
        assert set(modes) == {CadenceProbeMode.NONE}
    finally:
        runtime.close()
        observation_owner.close()
