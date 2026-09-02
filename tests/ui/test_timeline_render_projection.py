from __future__ import annotations

from dataclasses import FrozenInstanceError, fields
from fractions import Fraction
import inspect

import pytest

from movix.core import Time, TimeRange, TrackKind
from movix.ui.viewmodel import TimelineViewModel, TrackView
from movix.ui.viewmodel import _timeline_render_projection as projection_module
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineDragOverlay,
    _TimelineDragOverlayVisual,
    _TimelineRenderEnvelope,
    _TimelineRenderProjection,
    _TimelineRenderProjectionOwner,
    _TimelineViewportPayload,
    _TimelineViewportVisual,
)

from tests.core.support import make_linked_av_scenario, make_scenario


def _linked_view_model() -> TimelineViewModel:
    scenario = make_linked_av_scenario()
    return TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )


def _non_adjacent_linked_view_model() -> TimelineViewModel:
    view_model = _linked_view_model()
    video_track, audio_track = view_model.tracks
    moved_audio_track = TrackView(
        id="track-s1",
        name="S1",
        kind=TrackKind.SUBTITLE,
        index=1,
        y=Fraction(100, 1),
        height=audio_track.height,
    )
    moved_audio = next(
        clip for clip in view_model.clips if clip.track_kind is TrackKind.AUDIO
    )
    moved_audio = moved_audio.__class__(
        **{
            field.name: (
                2
                if field.name == "track_index"
                else Fraction(168, 1)
                if field.name == "y"
                else getattr(moved_audio, field.name)
            )
            for field in fields(moved_audio)
        }
    )
    return view_model.__class__(
        **{
            field.name: (
                (video_track, moved_audio_track, audio_track)
                if field.name == "tracks"
                else tuple(
                    moved_audio if clip.id == moved_audio.id else clip
                    for clip in view_model.clips
                )
                if field.name == "clips"
                else Fraction(232, 1)
                if field.name == "content_height"
                else getattr(view_model, field.name)
            )
            for field in fields(view_model)
        }
    )


def _owner_publish_kwargs(
    owner: _TimelineRenderProjectionOwner,
    *,
    selection_correlation: str = "selection-0",
    runtime_revision: int = 0,
    selected_clip_ids: tuple[str, ...] = (),
    primary_clip_id: str | None = None,
    playhead: Time | None = None,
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
        "playhead": playhead,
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


def _viewport_payload(
    *,
    horizontal_scale: Fraction = Fraction(2, 1),
    offset: tuple[Fraction, Fraction] = (Fraction(12, 1), Fraction(8, 1)),
    framing_inset_x: Fraction = Fraction(0, 1),
) -> _TimelineViewportPayload:
    return _TimelineViewportPayload(
        horizontal_scale=horizontal_scale,
        offset=offset,
        logical_viewport_size=(Fraction(640, 1), Fraction(360, 1)),
        normalized_dpr=Fraction(5, 4),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(1, 2)),
            Time.seconds(Fraction(4, 1)),
        ),
        framing_inset_x=framing_inset_x,
    )


def test_render_snapshot_is_immutable_and_leaf_only() -> None:
    view_model = _linked_view_model()
    snapshot = _TimelineRenderProjection(view_model).snapshot

    with pytest.raises(FrozenInstanceError):
        snapshot.cards = ()
    with pytest.raises(FrozenInstanceError):
        snapshot.cards[0].label = "changed"

    domain_ids = {
        view_model.timeline_id,
        *(track.id for track in view_model.tracks),
        *(clip.id for clip in view_model.clips),
    }
    assert all(
        identity not in repr(snapshot)
        for identity in domain_ids
    )
    assert "Project" not in repr(snapshot)
    assert "TimeRange" not in repr(snapshot)
    assert all(
        value.visual_key.startswith("clip-")
        for value in snapshot.clips
    )


def test_playhead_projection_covers_zero_middle_eos_and_after_eos() -> None:
    view_model = _linked_view_model()
    middle = Time.seconds(view_model.duration.to_fraction() / 2)
    cases = (
        (Time.zero(), "before_eos"),
        (middle, "before_eos"),
        (view_model.duration, "at_eos"),
        (view_model.duration + Time.seconds(1), "after_eos"),
    )

    for playhead, temporal_token in cases:
        snapshot = _TimelineRenderProjection(
            view_model,
            playhead=playhead,
        ).snapshot
        visual = snapshot.playhead
        expected_x = playhead.to_fraction() * view_model.pixels_per_second
        assert visual.temporal_token == temporal_token
        assert visual.line_geometry.x == expected_x
        assert visual.line_geometry.height == snapshot.content_height
        assert visual.handle_geometry.x == expected_x - 6
        assert visual.label == projection_module._format_time_label(playhead)


def test_negative_playhead_rejects_publication_without_mutating_owner() -> None:
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None
    before = (
        owner.projection,
        owner.envelope,
        owner.render_generation,
        owner.viewport_revision,
    )

    assert (
        owner.publish_selection(
            **_owner_publish_kwargs(
                owner,
                playhead=Time.seconds(-1),
                runtime_revision=1,
            )
        )
        is None
    )
    assert (
        owner.projection,
        owner.envelope,
        owner.render_generation,
        owner.viewport_revision,
    ) == before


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
    assert not any(
        clip_id in keys for clip_id in ("clip-video-left", "clip-audio-left")
    )
    for rendered_clip, source_clip in zip(snapshot.clips, view_model.clips):
        assert projection._resolve_clip_id(rendered_clip.visual_key) == source_clip.id
        assert projection._resolve_visual_key(source_clip.id) == rendered_clip.visual_key
    with pytest.raises(KeyError):
        projection._resolve_clip_id("clip-not-in-this-snapshot")
    assert _TimelineRenderProjection(view_model).snapshot == snapshot


def test_linked_projection_is_one_card_with_two_opaque_resources() -> None:
    view_model = _linked_view_model()
    linked = _TimelineRenderProjection(view_model).snapshot
    unlinked_view_model = view_model.__class__(
        **{
            field.name: (
                tuple(
                    clip.__class__(
                        **{
                            clip_field.name: (
                                None
                                if clip_field.name
                                in {"av_link_id", "linked_partner_clip_id"}
                                else False
                                if clip_field.name == "is_linked"
                                else getattr(clip, clip_field.name)
                            )
                            for clip_field in fields(clip)
                        }
                    )
                    for clip in view_model.clips
                )
                if field.name == "clips"
                else getattr(view_model, field.name)
            )
            for field in fields(view_model)
        }
    )
    unlinked = _TimelineRenderProjection(unlinked_view_model).snapshot

    assert len(linked.cards) == 1
    card = linked.cards[0]
    assert card.primary_visual_key == "clip-00000000"
    assert card.companion_visual_key == "clip-00000001"
    assert card.member_visual_keys == ("clip-00000000", "clip-00000001")
    assert {clip.member_role for clip in linked.clips} == {"video", "audio"}
    assert all(clip.linked_card_key is None for clip in unlinked.clips)
    assert len(unlinked.cards) == 2
    assert tuple(visual.token for visual in linked.resource_visuals) == (
        "pending",
        "pending",
    )
    assert {visual.visual_key for visual in linked.resource_visuals} == {
        "clip-00000000",
        "clip-00000001",
    }


def test_resource_visual_mapping_keeps_each_member_status_opaque() -> None:
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, _linked_view_model())
    assert initial is not None
    resource_visuals = tuple(
        _make_timeline_resource_visual(
            visual.visual_key,
            token=("match" if visual.visual_key == "clip-00000000" else "unverified"),
            status_text=(
                "Media verified"
                if visual.visual_key == "clip-00000000"
                else "Media unverified"
            ),
        )
        for visual in initial.snapshot.resource_visuals
    )
    changed = owner.publish_resource_visuals(
        resource_visuals,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert changed is not None
    assert tuple(visual.token for visual in changed.snapshot.resource_visuals) == (
        "match",
        "unverified",
    )
    assert all("/" not in repr(visual) for visual in changed.snapshot.resource_visuals)


def test_non_adjacent_linked_projection_stays_on_one_video_card() -> None:
    snapshot = _TimelineRenderProjection(_non_adjacent_linked_view_model()).snapshot
    assert len(snapshot.cards) == 1
    assert snapshot.cards[0].primary_role == "video"
    assert snapshot.cards[0].companion_role == "audio"
    assert snapshot.cards[0].geometry.y == snapshot.tracks[0].geometry.y
    assert {track.visual_kind for track in snapshot.tracks} == {
        "video_track",
        "audio_track",
        "subtitle_track",
    }


def test_render_envelope_selection_and_drag_overlay_are_immutable() -> None:
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(
        owner,
        _linked_view_model(),
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )
    assert initial is not None
    assert initial.selection_visual.clips[0].visual_key == "clip-00000000"
    with pytest.raises(FrozenInstanceError):
        initial.selection_visual.clips = ()

    overlay = _TimelineDragOverlay(
        (
            _TimelineDragOverlayVisual(
                visual_key="clip-00000000",
                geometry=initial.snapshot.cards[0].geometry,
                mode="move",
                state="active",
                z_order=25,
            ),
        )
    )
    changed = owner.publish_drag_overlay(
        overlay,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert changed is not None
    assert changed.drag_overlay is overlay
    assert changed.selection_visual is initial.selection_visual


def test_viewport_payload_and_visual_are_immutable_and_revision_isolated() -> None:
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, _linked_view_model())
    assert initial is not None
    payload = _viewport_payload()
    with pytest.raises(FrozenInstanceError):
        payload.horizontal_scale = Fraction(3, 1)

    changed = owner.publish_viewport(
        payload,
        tab_id=initial.tab_id,
        session_id=initial.session_id,
        runtime_id=initial.runtime_id,
        runtime_generation=initial.runtime_generation,
        current_tab_id="tab-1",
        base_viewport_revision=initial.viewport_revision,
        expected_renderer_epoch=initial.renderer_epoch,
        expected_render_generation=initial.render_generation,
    )
    assert changed is not None
    assert isinstance(changed.viewport_visual, _TimelineViewportVisual)
    assert changed.viewport is payload
    assert changed.viewport_revision == initial.viewport_revision + 1
    assert changed.viewport_visual.pixel_scroll_offset == (
        Fraction(24, 1),
        Fraction(8, 1),
    )
    assert changed.viewport_visual.scale_x == Fraction(2, 1)
    assert changed.viewport_visual.dpr == Fraction(5, 4)
    assert changed.viewport_visual.framing_inset_x == Fraction(0, 1)
    assert changed.selection_visual is initial.selection_visual
    assert owner.publish_viewport(
        payload,
        tab_id=changed.tab_id,
        session_id=changed.session_id,
        runtime_id=changed.runtime_id,
        runtime_generation=changed.runtime_generation,
        current_tab_id="tab-1",
        base_viewport_revision=changed.viewport_revision,
        expected_renderer_epoch=changed.renderer_epoch,
        expected_render_generation=changed.render_generation,
    ) is changed


def test_viewport_visual_keeps_private_framing_inset_outside_scene_geometry() -> None:
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, _linked_view_model())
    assert initial is not None
    payload = _viewport_payload(framing_inset_x=Fraction(32, 1))
    changed = owner.publish_viewport(
        payload,
        tab_id=initial.tab_id,
        session_id=initial.session_id,
        runtime_id=initial.runtime_id,
        runtime_generation=initial.runtime_generation,
        current_tab_id=initial.tab_id,
        base_viewport_revision=initial.viewport_revision,
        expected_renderer_epoch=initial.renderer_epoch,
        expected_render_generation=initial.render_generation,
    )
    assert changed is not None
    assert changed.viewport_visual.framing_inset_x == Fraction(32, 1)
    assert changed.viewport_visual.visible_scene_geometry.x == Fraction(12, 1)
    assert changed.viewport_visual.visible_scene_geometry.width == Fraction(288, 1)
    assert changed.viewport_visual.pixel_scroll_x == Fraction(24, 1)


def test_viewport_proposal_requires_current_tab_identity_and_generation() -> None:
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, _linked_view_model())
    assert initial is not None
    common = dict(
        tab_id=initial.tab_id,
        session_id=initial.session_id,
        runtime_id=initial.runtime_id,
        runtime_generation=initial.runtime_generation,
        base_viewport_revision=initial.viewport_revision,
        expected_renderer_epoch=initial.renderer_epoch,
        expected_render_generation=initial.render_generation,
    )
    assert owner.publish_viewport(
        _viewport_payload(), current_tab_id="tab-2", **common
    ) is None
    assert owner.publish_viewport(
        _viewport_payload(),
        current_tab_id="tab-1",
        runtime_id="runtime-replacement",
        **{key: value for key, value in common.items() if key != "runtime_id"},
    ) is None
    assert owner.publish_viewport(
        _viewport_payload(),
        current_tab_id="tab-1",
        expected_render_generation=initial.render_generation + 1,
        **{
            key: value
            for key, value in common.items()
            if key != "expected_render_generation"
        },
    ) is None


def test_render_owner_drops_stale_identity_and_late_publish_after_revoke() -> None:
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, _linked_view_model())
    assert initial is not None
    assert owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            runtime_revision=1,
            runtime_id="runtime-replacement",
        )
    ) is None
    old_epoch = owner.renderer_epoch
    old_generation = owner.render_generation
    owner.revoke()
    assert owner.envelope is None
    assert owner.projection is None
    assert owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            runtime_revision=1,
            expected_renderer_epoch=old_epoch,
            expected_render_generation=old_generation,
        )
    ) is None


def test_render_owner_rejects_same_correlation_selection_change() -> None:
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(
        owner,
        _linked_view_model(),
        selection_correlation="selection-fixed",
    )
    assert initial is not None
    assert owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-fixed",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        )
    ) is None


def test_qml_projection_contains_only_opaque_visual_state() -> None:
    pytest.importorskip("PySide6")
    from movix.ui.qt._timeline_quick_adapter import _qml_projection

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    envelope = _publish_owner_view_model(
        owner,
        _linked_view_model(),
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )
    assert envelope is not None
    visual_payload = _qml_projection(envelope)
    assert set(visual_payload) == {
        "contentWidth",
        "contentHeight",
        "ruler",
        "tracks",
        "ticks",
        "cards",
        "playhead",
        "selection",
        "dragOverlay",
        "viewport",
    }
    rendered = repr(visual_payload)
    assert "clip-video-left" not in rendered
    assert "clip-audio-left" not in rendered
    assert "Project" not in rendered
    assert "TimeRange" not in rendered


def test_projection_module_has_no_qt_or_product_runtime_dependency() -> None:
    source = inspect.getsource(projection_module)
    for forbidden in (
        "PySide6",
        "QGraphics",
        "QPainter",
        "WorkspaceWindow",
        "ProjectSession",
    ):
        assert forbidden not in source
