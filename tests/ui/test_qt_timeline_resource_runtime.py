from __future__ import annotations

from threading import Event
import time
from types import SimpleNamespace

import importlib.util
import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _rendered_timeline(project):
    from movix.ui.qt.timeline_view import TimelineView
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
    view = TimelineView()
    view._set_render_owner(owner)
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
    assert view._set_render_envelope(envelope)
    return owner, view


def _wait_until(application, predicate) -> None:
    deadline = time.monotonic() + 3
    while not predicate():
        application.processEvents()
        if time.monotonic() >= deadline:
            raise AssertionError("timed out waiting for Timeline resource state")
        time.sleep(0.005)
    application.processEvents()


def test_timeline_runtime_projects_one_opaque_resource_per_media_clip(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.app.media_observation_planning import _TimelineMediaObservationPlan
    from movix.media import AssetObservedMedia
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    )
    render_owner, view = _rendered_timeline(project)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    session = SimpleNamespace(
        _observe_source_context=lambda: SimpleNamespace(
            session_id="session-resource",
            source_context_id="source-resource",
            source_context_revision=4,
        )
    )
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session,
        render_owner=render_owner,
        render_view=view,
        observation_owner=observation_owner,
        parent=view,
    )
    assert isinstance(runtime.plan, _TimelineMediaObservationPlan)
    _wait_until(
        qt_application,
        lambda: runtime.accepted_evidence is not None,
    )

    scene = view.timeline_scene
    media_visuals = {
        clip_id: item.resource_visual
        for clip_id, item in scene._clip_items.items()
        if item.resource_visual is not None
    }
    assert set(media_visuals) == {"clip-a-1", "clip-a-2", "clip-b"}
    assert len({visual.visual_key for visual in media_visuals.values()}) == 3
    assert {visual.token for visual in media_visuals.values()} == {"unverified"}
    assert scene._clip_items["caption-1"].resource_visual is None
    assert all("asset-" not in repr(visual) for visual in media_visuals.values())
    assert all("/" not in repr(visual) for visual in media_visuals.values())
    assert observation_owner.active_batch_count == 0

    runtime.close()
    observation_owner.close()


@pytest.mark.parametrize(
    ("token", "expect_placeholder"),
    (
        ("pending", True),
        ("match", False),
        ("unverified", True),
        ("changed", True),
        ("missing", True),
        ("offline", True),
        ("unsupported", True),
        ("observation_failed", True),
        ("unbound", True),
        ("binding_mismatch", True),
    ),
)
def test_timeline_resource_leaf_tokens_paint_without_composite_state(
    qt_application: object,
    token: str,
    expect_placeholder: bool,
) -> None:
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from tests.app.test_timeline_media_observation_planning import (
        _timeline_project,
    )

    del qt_application
    _render_owner, view = _rendered_timeline(_timeline_project())
    item = view.timeline_scene._clip_items["clip-a-1"]
    item._rect = QRectF(20, 10, 240, 48)
    item._resource_visual = _make_timeline_resource_visual(
        item.visual_key,
        token=token,
        status_text=f"Media {token}",
    )

    def paint_item() -> QImage:
        image = QImage(300, 80, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        item.paint(painter, None)
        painter.end()
        return image

    with_resource = paint_item()
    resource_visual = item._resource_visual
    assert resource_visual.visual_key == item.visual_key
    item._resource_visual = None
    without_resource = paint_item()
    paint_difference = sum(
        with_resource.pixelColor(x, y)
        != without_resource.pixelColor(x, y)
        for x in range(with_resource.width())
        for y in range(with_resource.height())
    )
    assert (paint_difference > 20) is expect_placeholder


def test_timeline_resource_paint_distinguishes_unverified_from_match(
    qt_application: object,
) -> None:
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project()
    render_owner, view = _rendered_timeline(project)

    def publish_resource_token(token: str):
        current = render_owner.envelope
        assert current is not None
        visuals = tuple(
            _make_timeline_resource_visual(
                visual.visual_key,
                token=token,
                status_text=(
                    "Media verified"
                    if token == "match"
                    else "Media unverified"
                ),
            )
            for visual in current.snapshot.resource_visuals
        )
        accepted = render_owner.publish_resource_visuals(
            visuals,
            expected_renderer_epoch=render_owner.renderer_epoch,
            expected_render_generation=render_owner.render_generation,
        )
        assert accepted is not None
        assert view._set_render_envelope(accepted)
        item = view.timeline_scene._clip_items["clip-a-1"]
        assert item.resource_visual is not None
        return item.resource_visual, item

    def paint_item(item: object) -> tuple[QImage, QColor]:
        image = QImage(1200, 500, QImage.Format.Format_ARGB32)
        background = QColor("#010101")
        image.fill(background)
        painter = QPainter(image)
        item.paint(painter, None)
        painter.end()
        return image, background

    match_visual, match_item = publish_resource_token("match")
    match_image, background = paint_item(match_item)
    unverified_visual, unverified_item = publish_resource_token("unverified")
    unverified_image, _ = paint_item(unverified_item)

    match_pixels = sum(
        match_image.pixelColor(x, y) != background
        for x in range(match_image.width())
        for y in range(match_image.height())
    )
    paint_difference = sum(
        match_image.pixelColor(x, y) != unverified_image.pixelColor(x, y)
        for x in range(unverified_image.width())
        for y in range(unverified_image.height())
    )

    assert match_visual.placeholder_style == "none"
    assert unverified_visual.placeholder_style == "unverified"
    assert paint_difference > 20
    assert match_pixels > 0


def test_timeline_resource_text_degrades_without_hiding_resource_pattern(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from tests.app.test_timeline_media_observation_planning import _timeline_project

    project = _timeline_project()
    _render_owner, view = _rendered_timeline(project)
    item = view.timeline_scene._clip_items["clip-a-1"]
    item._resource_visual = _make_timeline_resource_visual(
        item.visual_key,
        token="unverified",
        status_text="Media unverified",
    )
    item._rect = QRectF(0, 0, 240, 48)

    def paint_item() -> QImage:
        image = QImage(320, 80, QImage.Format.Format_ARGB32)
        image.fill(QColor("#010101"))
        painter = QPainter(image)
        item.paint(painter, None)
        painter.end()
        return image

    title_rect, status_rect = item._text_layout()
    assert status_rect is not None
    assert title_rect.width() > 0
    assert status_rect.width() > 0
    assert title_rect.bottom() <= status_rect.top()
    normal_image = paint_item()
    assert any(
        normal_image.pixelColor(x, y) != QColor("#010101")
        for x in range(normal_image.width())
        for y in range(normal_image.height())
    )

    item._rect = QRectF(0, 0, 56, 48)
    compact_title_rect, compact_status_rect = item._text_layout()
    assert compact_title_rect.isEmpty()
    assert compact_status_rect is None
    compact_image = paint_item()
    assert any(
        compact_image.pixelColor(x, y) != QColor("#010101")
        for x in range(compact_image.width())
        for y in range(compact_image.height())
    )
    resource_visual = item._resource_visual
    item._resource_visual = None
    compact_without_resource = paint_item()
    item._resource_visual = resource_visual
    assert sum(
        compact_image.pixelColor(x, y)
        != compact_without_resource.pixelColor(x, y)
        for x in range(compact_image.width())
        for y in range(compact_image.height())
    ) > 20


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
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    binding = (
        None
        if container_index is None
        else ContainerStreamBinding(container_index, StreamKind.VIDEO, 12)
    )
    project = _timeline_project(binding=binding)
    render_owner, view = _rendered_timeline(project)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    session = SimpleNamespace(
        _observe_source_context=lambda: SimpleNamespace(
            session_id="session-resource",
            source_context_id="source-resource",
            source_context_revision=4,
        )
    )
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session,
        render_owner=render_owner,
        render_view=view,
        observation_owner=observation_owner,
        parent=view,
    )
    _wait_until(
        qt_application,
        lambda: runtime.accepted_evidence is not None,
    )

    assert {
        visual.token for visual in runtime.resource_visuals
    } == {expected_token}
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
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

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
    render_owner, view = _rendered_timeline(project)

    def observe(asset_id, _target, *, location, **_kwargs):
        return AssetObservedMedia(
            asset_id,
            location,
            _baseline_for_test(),
        )

    monkeypatch.setattr(owner_module, "observe_media_target", observe)
    session = SimpleNamespace(
        _observe_source_context=lambda: SimpleNamespace(
            session_id="session-resource",
            source_context_id="source-resource",
            source_context_revision=4,
        )
    )
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session,
        render_owner=render_owner,
        render_view=view,
        observation_owner=observation_owner,
        parent=view,
    )
    _wait_until(
        qt_application,
        lambda: runtime.accepted_evidence is not None,
    )

    by_clip = {
        clip_id: item.resource_visual.token
        for clip_id, item in view.timeline_scene._clip_items.items()
        if item.resource_visual is not None
    }
    assert by_clip == {
        "clip-a-1": "unverified",
        "clip-a-2": "binding_mismatch",
        "clip-b": "unbound",
    }
    runtime.close()
    observation_owner.close()


def test_timeline_runtime_revoke_discards_late_delivery(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _timeline_project()
    render_owner, view = _rendered_timeline(project)
    started = Event()
    release = Event()

    def observe_until_release(*_args, **_kwargs):
        started.set()
        while not release.wait(0.005):
            pass
        return _observed_for_test()

    monkeypatch.setattr(owner_module, "observe_media_target", observe_until_release)
    observation_owner = owner_module.MediaObservationOwner(max_workers=1)
    session = SimpleNamespace(
        _observe_source_context=lambda: SimpleNamespace(
            session_id="session-resource",
            source_context_id="source-resource",
            source_context_revision=4,
        )
    )
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session,
        render_owner=render_owner,
        render_view=view,
        observation_owner=observation_owner,
        parent=view,
    )
    assert started.wait(1)
    runtime.revoke(stale=True)
    release.set()
    _wait_until(qt_application, lambda: not observation_owner.active_batch_count)
    assert runtime.accepted_evidence is None
    assert all(
        visual.token == "pending"
        for visual in render_owner.envelope.snapshot.resource_visuals
    )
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
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    )
    render_owner, view = _rendered_timeline(project)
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

    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        observe_until_release,
    )
    session = SimpleNamespace(
        _observe_source_context=lambda: SimpleNamespace(
            session_id="session-resource",
            source_context_id="source-resource",
            source_context_revision=4,
        )
    )
    observation_owner = owner_module.MediaObservationOwner(max_workers=2)
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session,
        render_owner=render_owner,
        render_view=view,
        observation_owner=observation_owner,
        parent=view,
    )
    assert started.wait(1)
    release.set()
    _wait_until(
        qt_application,
        lambda: runtime.accepted_evidence is not None,
    )
    assert {visual.token for visual in runtime.resource_visuals} == {"unverified"}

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
    assert {visual.token for visual in runtime.resource_visuals} == {"unverified"}
    runtime.close()
    observation_owner.close()


def test_timeline_runtime_discards_delivery_after_binding_change(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.core import ContainerStreamBinding, StreamKind
    from movix.media import AssetObservedMedia
    from movix.media import observation_owner as owner_module
    from tests.app.test_timeline_media_observation_planning import _timeline_project
    from movix.ui.qt._workspace_timeline_resource import (
        _WorkspaceTimelineResourceRuntime,
    )

    project = _timeline_project(
        binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
    )
    changed_project = _timeline_project(
        binding=ContainerStreamBinding(1, StreamKind.VIDEO, 12),
    )
    render_owner, view = _rendered_timeline(project)
    started = Event()
    release = Event()

    def observe_until_release(*_args, **_kwargs):
        started.set()
        while not release.wait(0.005):
            pass
        return _observed_for_test()

    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        observe_until_release,
    )
    current_project = {"value": project}
    session = SimpleNamespace(
        _observe_source_context=lambda: SimpleNamespace(
            session_id="session-resource",
            source_context_id="source-resource",
            source_context_revision=4,
        ),
        observe=lambda: SimpleNamespace(
            project=current_project["value"],
            state=SimpleNamespace(
                session_id="session-resource",
                project_id=project.id,
                sequence_id=project.sequence.id,
                project_revision=0,
            ),
        ),
    )
    observation_owner = owner_module.MediaObservationOwner(max_workers=1)
    runtime = _WorkspaceTimelineResourceRuntime(
        tab_id="tab-resource",
        session_id="session-resource",
        runtime_id="runtime-resource",
        runtime_generation=1,
        project=project,
        project_revision=0,
        session=session,
        render_owner=render_owner,
        render_view=view,
        observation_owner=observation_owner,
        parent=view,
    )
    assert started.wait(1)
    current_project["value"] = changed_project
    release.set()
    _wait_until(qt_application, lambda: not observation_owner.active_batch_count)
    assert runtime.accepted_evidence is None
    assert {visual.token for visual in runtime.resource_visuals} == {"pending"}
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
