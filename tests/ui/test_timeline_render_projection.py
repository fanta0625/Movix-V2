from __future__ import annotations

import inspect
from dataclasses import FrozenInstanceError, fields, replace
from fractions import Fraction

import pytest

from movix.core import Time, TimeRange
from movix.ui import MoveClipIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel import _timeline_render_projection as projection_module
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderEnvelope,
    _TimelineRenderProjection,
    _TimelineRenderProjectionOwner,
)

from tests.core.support import make_linked_av_scenario, make_scenario


def _linked_view_model() -> TimelineViewModel:
    scenario = make_linked_av_scenario()
    return TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )


def _owner_publish_kwargs(
    owner: _TimelineRenderProjectionOwner,
    *,
    selection_correlation: str = "selection-0",
    runtime_revision: int = 0,
    selected_clip_ids: tuple[str, ...] = (),
    primary_clip_id: str | None = None,
    runtime_id: str = "runtime-1",
    expected_renderer_epoch: int | None = None,
    expected_render_generation: int | None = None,
) -> dict[str, object]:
    return {
        "tab_id": "tab-1",
        "session_id": "session-1",
        "runtime_id": runtime_id,
        "runtime_generation": 0,
        "tab_revision": 0,
        "session_revision": 0,
        "project_revision": 0,
        "runtime_revision": runtime_revision,
        "selection_correlation": selection_correlation,
        "selected_clip_ids": selected_clip_ids,
        "primary_clip_id": primary_clip_id,
        "expected_renderer_epoch": (
            owner.renderer_epoch
            if expected_renderer_epoch is None
            else expected_renderer_epoch
        ),
        "expected_render_generation": (
            owner.render_generation
            if expected_render_generation is None
            else expected_render_generation
        ),
    }


def _publish_owner_view_model(
    owner: _TimelineRenderProjectionOwner,
    view_model: TimelineViewModel,
    **kwargs: object,
) -> _TimelineRenderEnvelope | None:
    return owner.publish_view_model(
        view_model,
        **_owner_publish_kwargs(owner, **kwargs),
    )


def test_render_snapshot_is_immutable_and_does_not_expose_core_identity() -> None:
    view_model = _linked_view_model()
    projection = _TimelineRenderProjection(view_model)
    snapshot = projection.snapshot

    with pytest.raises(FrozenInstanceError):
        snapshot.clips = ()
    with pytest.raises(FrozenInstanceError):
        snapshot.clips[0].label = "changed"

    forbidden_fields = {
        "id",
        "timeline_id",
        "track_id",
        "av_link_id",
        "linked_partner_clip_id",
        "asset_id",
        "stream_id",
        "source_range",
        "timeline_range",
    }
    render_values = (
        snapshot.ruler,
        *snapshot.tracks,
        *snapshot.ticks,
        *snapshot.clips,
    )
    for value in render_values:
        assert not forbidden_fields.intersection(
            field.name for field in fields(value)
        )

    raw_identity = {
        "timeline-1",
        "track-v1",
        "track-a1",
        "clip-video-left",
        "clip-audio-left",
        "link-left",
    }
    rendered = repr(snapshot)
    assert raw_identity.isdisjoint(rendered.split())
    assert all(identity not in rendered for identity in raw_identity)


def test_projection_keys_are_unique_stable_and_resolve_exactly() -> None:
    view_model = _linked_view_model()
    projection = _TimelineRenderProjection(view_model)
    snapshot = projection.snapshot

    keys = [
        snapshot.ruler.visual_key,
        *(track.visual_key for track in snapshot.tracks),
        *(tick.visual_key for tick in snapshot.ticks),
        *(clip.visual_key for clip in snapshot.clips),
    ]
    assert len(keys) == len(set(keys))
    assert not any(clip_id in keys for clip_id in ("clip-video-left", "clip-audio-left"))
    assert not any("link-left" in pair_key for pair_key in (
        clip.linked_pair_key
        for clip in snapshot.clips
        if clip.linked_pair_key is not None
    ))

    for rendered_clip, source_clip in zip(snapshot.clips, view_model.clips):
        assert projection._resolve_clip_id(rendered_clip.visual_key) == source_clip.id
        assert projection._resolve_visual_key(source_clip.id) == rendered_clip.visual_key

    with pytest.raises(KeyError):
        projection._resolve_clip_id("clip-not-in-this-snapshot")
    with pytest.raises(KeyError):
        projection._resolve_visual_key("clip-not-in-this-snapshot")

    second = _TimelineRenderProjection(view_model)
    assert second.snapshot == snapshot


def test_linked_projection_only_adds_opaque_pair_state() -> None:
    view_model = _linked_view_model()
    linked = _TimelineRenderProjection(view_model).snapshot
    unlinked_view_model = replace(
        view_model,
        clips=tuple(
            replace(
                clip,
                av_link_id=None,
                linked_partner_clip_id=None,
                is_linked=False,
            )
            for clip in view_model.clips
        ),
    )
    unlinked = _TimelineRenderProjection(unlinked_view_model).snapshot

    linked_by_key = {clip.visual_key: clip for clip in linked.clips}
    unlinked_by_key = {clip.visual_key: clip for clip in unlinked.clips}
    assert [clip.geometry for clip in linked.clips] == [
        clip.geometry for clip in unlinked.clips
    ]
    assert [clip.label for clip in linked.clips] == [
        clip.label for clip in unlinked.clips
    ]
    assert [clip.visual_kind for clip in linked.clips] == [
        clip.visual_kind for clip in unlinked.clips
    ]
    assert len(
        {
            clip.linked_pair_key
            for clip in linked.clips
            if clip.linked_pair_key is not None
        }
    ) == 1
    assert {clip.member_role for clip in linked.clips} == {"video", "audio"}
    assert all(clip.linked_pair_key is None for clip in unlinked.clips)
    assert all(clip.member_role == "none" for clip in unlinked.clips)
    assert linked_by_key["clip-00000000"].linked_pair_key == linked_by_key[
        "clip-00000001"
    ].linked_pair_key
    assert unlinked_by_key["clip-00000000"].linked_pair_key is None

    source_geometry = [
        (clip.id, clip.start, clip.duration, clip.x, clip.y, clip.width, clip.height)
        for clip in view_model.clips
    ]
    assert source_geometry == [
        (clip.id, clip.start, clip.duration, clip.x, clip.y, clip.width, clip.height)
        for clip in unlinked_view_model.clips
    ]


def test_empty_or_path_like_labels_never_fall_back_to_core_identity() -> None:
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-identity-fallback",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        name="",
    )
    scenario.editor.insert_text_clip(
        clip_id="clip-path-label",
        track_id=scenario.subtitle_track.id,
        text="C:/private/media/take.srt",
        timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
        name="",
    )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )

    snapshot = _TimelineRenderProjection(view_model).snapshot
    rendered = repr(snapshot)
    assert "clip-identity-fallback" not in rendered
    assert "clip-path-label" not in rendered
    labels = {clip.label for clip in snapshot.clips}
    assert "Video clip 1" in labels
    assert "Text clip 2" in labels


def test_projection_module_has_no_qt_or_product_runtime_dependency() -> None:
    source = inspect.getsource(projection_module)
    for forbidden in (
        "PySide6",
        "movix.app",
        "movix.program",
        "movix.media",
        "movix.export",
    ):
        assert forbidden not in source


def test_render_envelope_is_immutable_and_selection_is_opaque() -> None:
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )

    envelope = _publish_owner_view_model(
        owner,
        view_model,
        selection_correlation="selection-1",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )

    assert envelope is not None
    with pytest.raises(FrozenInstanceError):
        envelope.selected_visual_keys = ()
    assert envelope.selected_visual_keys == ("clip-00000000",)
    assert envelope.primary_visual_key == "clip-00000000"
    assert envelope.selected_linked_pair_keys == ("pair-00000000",)
    rendered = repr(envelope)
    for identity in (
        "clip-video-left",
        "clip-audio-left",
        "link-left",
    ):
        assert identity not in rendered


def test_render_owner_drops_stale_identity_and_late_publish_after_revoke() -> None:
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    first = _publish_owner_view_model(
        owner,
        view_model,
        selection_correlation="selection-1",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )
    assert first is not None

    newer = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-2",
            runtime_revision=1,
        )
    )
    assert newer is not None
    assert newer.render_generation > first.render_generation

    stale = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-1",
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
            expected_renderer_epoch=first.renderer_epoch,
            expected_render_generation=first.render_generation,
        )
    )
    assert stale is None
    assert owner.envelope is newer

    wrong_runtime = _owner_publish_kwargs(
        owner,
        selection_correlation="selection-3",
        runtime_revision=2,
        runtime_id="runtime-replacement",
    )
    assert owner.publish_selection(**wrong_runtime) is None
    assert owner.envelope is newer

    old_epoch = owner.renderer_epoch
    old_generation = owner.render_generation
    owner.revoke()
    assert owner.envelope is None
    assert owner.projection is None
    assert owner.renderer_epoch == old_epoch + 1
    assert owner.render_generation == old_generation + 1

    late = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-late",
            runtime_revision=2,
            expected_renderer_epoch=old_epoch,
            expected_render_generation=old_generation,
        )
    )
    assert late is None
    assert owner.envelope is None


def test_render_owner_requires_same_correlation_payload_to_match() -> None:
    view_model = _linked_view_model()
    unlinked_view_model = replace(
        view_model,
        clips=tuple(
            replace(
                clip,
                av_link_id=None,
                linked_partner_clip_id=None,
                is_linked=False,
            )
            for clip in view_model.clips
        ),
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(
        owner,
        view_model,
        selection_correlation="selection-1",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )
    assert initial is not None
    before_projection = owner.projection
    before_envelope = owner.envelope
    before_epoch = owner.renderer_epoch
    before_generation = owner.render_generation

    different_primary = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-1",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id=None,
        )
    )
    assert different_primary is None
    assert owner.projection is before_projection
    assert owner.envelope is before_envelope
    assert owner.renderer_epoch == before_epoch
    assert owner.render_generation == before_generation

    different_pair_state = owner.publish_view_model(
        unlinked_view_model,
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-1",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        )
    )
    assert different_pair_state is None
    assert owner.projection is before_projection
    assert owner.envelope is before_envelope
    assert owner.renderer_epoch == before_epoch
    assert owner.render_generation == before_generation

    same_payload = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-1",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        )
    )
    assert same_payload is not None
    assert same_payload.render_generation == before_generation + 1
    assert owner.projection is before_projection
    assert owner.envelope is same_payload

    new_correlation = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-2",
            runtime_revision=2,
            selected_clip_ids=("clip-audio-left",),
            primary_clip_id="clip-audio-left",
        )
    )
    assert new_correlation is not None
    assert new_correlation.selection_correlation == "selection-2"
    assert new_correlation.selected_visual_keys == ("clip-00000001",)
    assert new_correlation.primary_visual_key == "clip-00000001"


def test_render_owner_rejects_same_correlation_selection_set_change() -> None:
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(
        owner,
        view_model,
        selection_correlation="selection-1",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )
    assert initial is not None
    before_projection = owner.projection
    before_envelope = owner.envelope
    before_epoch = owner.renderer_epoch
    before_generation = owner.render_generation

    rejected = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-1",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left", "clip-audio-left"),
            primary_clip_id="clip-video-left",
        )
    )

    assert rejected is None
    assert owner.projection is before_projection
    assert owner.envelope is before_envelope
    assert owner.renderer_epoch == before_epoch
    assert owner.render_generation == before_generation


def test_timeline_scene_consumes_current_envelope_without_view_model_storage(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    scene = TimelineScene()
    scene._set_render_owner(owner)
    envelope = _publish_owner_view_model(
        owner,
        view_model,
        selection_correlation="selection-1",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )
    assert envelope is not None
    assert scene._set_render_envelope(envelope)
    assert not hasattr(scene, "_view_model")
    assert not hasattr(scene, "view_model")
    assert scene.selected_clip_id == "clip-video-left"
    assert {
        clip_id
        for clip_id, item in scene._clip_items.items()
        if item.is_clip_selected
    } == {"clip-video-left", "clip-audio-left"}

    before = (
        scene._render_envelope,
        scene.selected_clip_id,
        tuple(
            clip_id
            for clip_id, item in scene._clip_items.items()
            if item.is_clip_selected
        ),
    )
    owner.revoke()
    assert not scene._set_render_envelope(envelope)
    assert (
        scene._render_envelope,
        scene.selected_clip_id,
        tuple(
            clip_id
            for clip_id, item in scene._clip_items.items()
            if item.is_clip_selected
        ),
    ) == before
    scene._revoke_render_envelope()


def test_timeline_scene_resolves_opaque_keys_for_move_and_trim_intents(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-scene",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        name="Scene clip",
    )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )

    scene = TimelineScene(view_model)
    assert not hasattr(scene, "_view_model")
    assert not hasattr(scene, "view_model")
    assert "_view_model" not in vars(scene)
    item = scene._clip_items["clip-scene"]
    assert item.visual_key not in {clip.id for clip in view_model.clips}

    center = item.sceneBoundingRect().center()
    press = QPointF(round(center.x()), round(center.y()))
    assert scene.handle_mouse_press(press)
    move_intent = scene.handle_mouse_release(
        QPointF(press.x() + 50, press.y())
    )
    assert isinstance(move_intent, MoveClipIntent)
    assert move_intent.clip_id == "clip-scene"
    assert move_intent.new_start == Time.seconds(Fraction(38, 25))

    scene = TimelineScene(view_model)
    item = scene._clip_items["clip-scene"]
    scene.select_clip("clip-scene")
    left_edge = round(item.rect().left() + 1)
    trim_point = QPointF(left_edge, round(item.rect().center().y()))
    assert scene.handle_mouse_press(trim_point)
    trim_intent = scene.handle_mouse_release(
        QPointF(trim_point.x() + 20, trim_point.y())
    )
    assert isinstance(trim_intent, TrimClipStartIntent)
    assert trim_intent.clip_id == "clip-scene"
    assert trim_intent.new_start == Time.seconds(Fraction(6, 5))
