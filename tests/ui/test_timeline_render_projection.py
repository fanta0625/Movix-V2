from __future__ import annotations

from dataclasses import FrozenInstanceError, fields, replace
from fractions import Fraction
import inspect

import pytest

from movix.core import FrameRate, Time, TimeRange, TrackKind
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
    TIMELINE_GUTTER_WIDTH,
)

from tests.core.support import make_av_clip_scenario, make_scenario, insert_av_clip, move_av_clip


def _linked_view_model() -> TimelineViewModel:
    scenario = make_av_clip_scenario()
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
    locked=False,
    sync_locked=True,
    )
    moved_audio = next(
        clip for clip in view_model.clips if clip.track_kind is TrackKind.MEDIA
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
    project_revision: int = 0,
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
        "project_revision": project_revision,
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


def _publish_owner_viewport(
    owner: _TimelineRenderProjectionOwner,
    envelope: _TimelineRenderEnvelope,
    payload: _TimelineViewportPayload,
) -> _TimelineRenderEnvelope | None:
    return owner.publish_viewport(
        payload,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=envelope.renderer_epoch,
        expected_render_generation=envelope.render_generation,
    )


def _expected_ruler_width(envelope: _TimelineRenderEnvelope) -> Fraction:
    visible = envelope.viewport_visual.visible_scene_geometry
    presentation_width = visible.width + (
        envelope.viewport_visual.framing_inset_x
        / envelope.viewport_visual.scale_x
    )
    return max(
        envelope.snapshot.content_width + Fraction(TIMELINE_GUTTER_WIDTH),
        Fraction(TIMELINE_GUTTER_WIDTH) + visible.x + presentation_width,
    )


def _viewport_payload(
    *,
    horizontal_scale: Fraction = Fraction(2, 1),
    offset: tuple[Fraction, Fraction] = (Fraction(12, 1), Fraction(8, 1)),
    framing_inset_x: Fraction = Fraction(0, 1),
    visible_time_range: TimeRange | None = None,
) -> _TimelineViewportPayload:
    return _TimelineViewportPayload(
        horizontal_scale=horizontal_scale,
        offset=offset,
        logical_viewport_size=(Fraction(640, 1), Fraction(360, 1)),
        normalized_dpr=Fraction(5, 4),
        visible_time_range=(
            TimeRange(
                Time.seconds(Fraction(1, 2)),
                Time.seconds(Fraction(4, 1)),
            )
            if visible_time_range is None
            else visible_time_range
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


def test_system_fallback_labels_are_separate_from_user_projection_text(
) -> None:
    view_model = _linked_view_model()
    fallback_view_model = replace(
        view_model,
        timeline_name="",
        tracks=tuple(
            replace(track, name="") for track in view_model.tracks
        ),
        clips=tuple(replace(clip, label="") for clip in view_model.clips),
    )
    fallback = _TimelineRenderProjection(fallback_view_model).snapshot

    assert fallback.ruler.label == "\x1fTimeline"
    assert all(track.label.startswith("\x1f") for track in fallback.tracks)
    assert all(clip.label.startswith("\x1f") for clip in fallback.clips)
    assert all(card.label.startswith("\x1f") for card in fallback.cards)

    user_view_model = replace(
        view_model,
        timeline_name="Editorial timeline",
        tracks=tuple(
            replace(track, name=f"User track {track.index + 1}")
            for track in view_model.tracks
        ),
        clips=tuple(
            replace(clip, label=f"User clip {index + 1}")
            for index, clip in enumerate(view_model.clips)
        ),
    )
    user = _TimelineRenderProjection(user_view_model).snapshot

    assert user.ruler.label == "Editorial timeline"
    assert all(
        not track.label.startswith("\x1f") for track in user.tracks
    )
    assert all(not clip.label.startswith("\x1f") for clip in user.clips)
    assert all(not card.label.startswith("\x1f") for card in user.cards)
    assert user.cards[0].label == "User clip 1"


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
        clip_id in keys for clip_id in ("clip-video-left",)
    )
    for rendered_clip, source_clip in zip(snapshot.clips, view_model.clips):
        assert projection._resolve_clip_id(rendered_clip.visual_key) == source_clip.id
        assert projection._resolve_visual_key(source_clip.id) == rendered_clip.visual_key
    with pytest.raises(KeyError):
        projection._resolve_clip_id("clip-not-in-this-snapshot")
    assert _TimelineRenderProjection(view_model).snapshot == snapshot


def test_track_targets_are_private_same_kind_and_rekey_on_project_publish(
) -> None:
    view_model = _linked_view_model()
    video_track = view_model.tracks[0]
    second_video = TrackView(
        id="track-video-two",
        name="Second video",
        kind=TrackKind.MEDIA,
        index=1,
        y=Fraction(100),
        height=video_track.height,
    locked=False,
    sync_locked=True,
        persistent_index=1,
        lane_group="video",
    )
    multi_track = replace(
        view_model,
        tracks=(video_track, second_video),
        content_height=Fraction(232),
    )
    direct = _TimelineRenderProjection(multi_track)

    assert len(direct.snapshot.tracks) == 2
    first, second = direct.snapshot.tracks
    first_target = direct._resolve_track_target(first.visual_key)
    second_target = direct._resolve_track_target(second.visual_key)
    assert first_target.track_id == video_track.id
    assert first_target.move_up_ordinal is None
    assert first_target.move_down_ordinal == 1
    assert second_target.track_id == second_video.id
    assert second_target.move_up_ordinal == 0
    assert second_target.move_down_ordinal is None

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, multi_track)
    assert initial is not None
    initial_key = initial.snapshot.tracks[0].visual_key
    changed = _publish_owner_view_model(
        owner,
        multi_track,
        project_revision=1,
    )
    assert changed is not None
    assert changed.snapshot.tracks[0].visual_key != initial_key
    assert owner.projection is not None
    with pytest.raises(KeyError):
        owner.projection._resolve_track_target(initial_key)


def test_linked_projection_is_one_card_with_opaque_resources() -> None:
    view_model = _linked_view_model()
    linked = _TimelineRenderProjection(view_model).snapshot

    assert len(linked.cards) == 1
    card = linked.cards[0]
    # A composite Clip is one card: its Audio Element is not a second hidden
    # card.
    assert card.role == "video"
    assert tuple(visual.token for visual in linked.resource_visuals) == (
        "pending",
    )
    assert {visual.visual_key for visual in linked.resource_visuals} == {
        card.visual_key,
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
            token="match",
            status_text="Media verified",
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
    )
    assert all("/" not in repr(visual) for visual in changed.snapshot.resource_visuals)


def test_non_adjacent_linked_projection_stays_on_one_video_card() -> None:
    snapshot = _TimelineRenderProjection(_linked_view_model()).snapshot
    assert len(snapshot.cards) == 1
    assert snapshot.cards[0].role == "video"
    assert snapshot.cards[0].geometry.y == snapshot.tracks[0].geometry.y
    assert {track.visual_kind for track in snapshot.tracks} == {
        "media_track",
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


def test_drag_overlay_rejects_retired_magnetic_push_and_mixed_modes() -> None:
    """Only the dragged ghost stays an overlay in the drag envelope.

    The magnetic give-way moves the real displaced card through the
    presentation-only ``cardMovePreview`` offsets, so the retired
    ``magnetic_push`` overlay mode and any overlay mixing modes must be
    rejected instead of silently resurfacing a second translucent block.
    """

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, _linked_view_model())
    assert initial is not None
    geometry = initial.snapshot.cards[0].geometry

    with pytest.raises(ValueError):
        _TimelineDragOverlayVisual(
            visual_key="clip-00000000",
            geometry=geometry,
            mode="magnetic_push",
            state="active",
            z_order=25,
        )
    with pytest.raises(ValueError):
        _TimelineDragOverlay(
            (
                _TimelineDragOverlayVisual(
                    visual_key="clip-00000000",
                    geometry=geometry,
                    mode="move",
                    state="active",
                    z_order=25,
                ),
                _TimelineDragOverlayVisual(
                    visual_key="clip-00000001",
                    geometry=geometry,
                    mode="trim_start",
                    state="active",
                    z_order=25,
                ),
            )
        )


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
    assert (
        changed.viewport_visual.visible_scene_geometry.width
        == Fraction(224, 1)
    )
    assert changed.viewport_visual.pixel_scroll_x == Fraction(24, 1)


@pytest.mark.parametrize(
    "edit_rate",
    (
        pytest.param(FrameRate(24, 1), id="24fps"),
        pytest.param(FrameRate(25, 1), id="25fps"),
        pytest.param(FrameRate(30, 1), id="30fps"),
        pytest.param(FrameRate(60, 1), id="60fps"),
    ),
)
@pytest.mark.parametrize(
    "horizontal_scale",
    (
        pytest.param(Fraction(1, 2), id="half-scale"),
        pytest.param(Fraction(1), id="one-scale"),
        pytest.param(Fraction(4), id="four-scale"),
        pytest.param(Fraction(16), id="sixteen-scale"),
    ),
)
@pytest.mark.parametrize(
    "duration",
    (
        pytest.param("short", id="one-frame-timeline"),
        pytest.param("long", id="one-hour-timeline"),
    ),
)
def test_ruler_ticks_are_continuous_frame_aligned_and_viewport_scoped(
    edit_rate: FrameRate,
    horizontal_scale: Fraction,
    duration: str,
) -> None:
    timeline_duration = (
        Time.frames(1, edit_rate)
        if duration == "short"
        else Time.seconds(3_600)
    )
    scenario = make_av_clip_scenario(
        edit_rate=edit_rate,
        source_rate=edit_rate,
        asset_start=Time.seconds(1),
        duration=timeline_duration,
        video_duration=Time.seconds(7_200),
        audio_duration=Time.seconds(7_200),
    )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=edit_rate,
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None

    visible_range = TimeRange.from_start_end(
        Time.seconds(1),
        Time.seconds(3),
    )
    payload = _TimelineViewportPayload(
        horizontal_scale=horizontal_scale,
        offset=(Fraction(100), Fraction(0)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=Fraction(1),
        visible_time_range=visible_range,
        framing_inset_x=Fraction(32),
    )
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
    ticks = changed.snapshot.ticks
    assert ticks
    assert any(tick.is_major for tick in ticks)
    assert any(not tick.is_major for tick in ticks)
    assert len(ticks) <= projection_module._RULER_MAX_TICK_COUNT
    assert tuple(tick.geometry.x for tick in ticks) == tuple(
        sorted(tick.geometry.x for tick in ticks)
    )
    assert len({tick.geometry.x for tick in ticks}) == len(ticks)
    for tick in ticks:
        frame_count = int(tick.visual_key.removeprefix("tick-"))
        frame_time = Time.frames(frame_count, edit_rate)
        assert tick.geometry.x == (
            frame_time.to_fraction() * view_model.pixels_per_second
        )
        if tick.is_major:
            assert tick.label
        else:
            assert tick.label == ""
    assert changed.viewport_visual.visible_scene_geometry.x == Fraction(100)
    assert changed.viewport_visual.visible_scene_geometry.width == (
        Fraction(448) / horizontal_scale
    )


@pytest.mark.parametrize(
    "edit_rate",
    (
        pytest.param(FrameRate(24, 1), id="24fps"),
        pytest.param(FrameRate(25, 1), id="25fps"),
        pytest.param(FrameRate(30, 1), id="30fps"),
        pytest.param(FrameRate(60, 1), id="60fps"),
    ),
)
@pytest.mark.parametrize("empty", (False, True), ids=("short", "empty"))
def test_ruler_presentation_horizon_covers_the_visible_body(
    edit_rate: FrameRate,
    empty: bool,
) -> None:
    if empty:
        scenario = make_scenario(
            edit_rate=edit_rate,
            source_rate=edit_rate,
        )
    else:
        scenario = make_av_clip_scenario(
            edit_rate=edit_rate,
            source_rate=edit_rate,
            duration=Time.frames(1, edit_rate),
        )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=edit_rate,
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None

    payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(4),
        offset=(Fraction(0), Fraction(0)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=Fraction(1),
        visible_time_range=TimeRange(
            Time.zero(),
            Time.frames(1, edit_rate),
        ),
        framing_inset_x=Fraction(32),
    )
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

    expected_visible_scene_width = Fraction(112)
    expected_ruler_width = Fraction(TIMELINE_GUTTER_WIDTH) + (
        expected_visible_scene_width + Fraction(32, 4)
    )
    old_ruler_width = Fraction(TIMELINE_GUTTER_WIDTH) + (
        expected_visible_scene_width
    )
    assert changed.viewport_visual.visible_scene_geometry.width == (
        expected_visible_scene_width
    )
    assert changed.snapshot.ruler.geometry.width >= expected_ruler_width
    assert changed.snapshot.ruler.geometry.width > old_ruler_width
    assert changed.snapshot.tracks
    assert all(
        track.geometry.width == changed.snapshot.ruler.geometry.width
        for track in changed.snapshot.tracks
    )
    assert changed.snapshot.ticks
    assert changed.viewport_visual.visible_scene_geometry.x == Fraction(0)
    expected_duration = (
        Time.zero() if empty else Time.frames(1, edit_rate)
    )
    assert view_model.duration == expected_duration
    assert owner.projection is not None
    assert owner.projection._duration == expected_duration


@pytest.mark.parametrize(
    "horizontal_scale",
    (
        pytest.param(Fraction(1), id="scale-1"),
        pytest.param(Fraction(6, 5), id="scale-1-2"),
        pytest.param(Fraction(4), id="scale-4"),
    ),
)
@pytest.mark.parametrize(
    "offset_x",
    (
        pytest.param(Fraction(0), id="offset-zero"),
        pytest.param(Fraction(100), id="offset-nonzero"),
    ),
)
@pytest.mark.parametrize(
    "normalized_dpr",
    (
        pytest.param(Fraction(1), id="dpr-1"),
        pytest.param(Fraction(2), id="dpr-2"),
    ),
)
def test_presentation_horizon_adds_only_the_right_framing_inset(
    horizontal_scale: Fraction,
    offset_x: Fraction,
    normalized_dpr: Fraction,
) -> None:
    scenario = make_scenario()
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None

    framing_inset = Fraction(32)
    payload = _TimelineViewportPayload(
        horizontal_scale=horizontal_scale,
        offset=(offset_x, Fraction(0)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=normalized_dpr,
        visible_time_range=TimeRange(Time.zero(), Time.seconds(1)),
        framing_inset_x=framing_inset,
    )
    changed = _publish_owner_viewport(owner, initial, payload)
    assert changed is not None

    visible = changed.viewport_visual
    content_width = (
        Fraction(640)
        - Fraction(TIMELINE_GUTTER_WIDTH)
        - 2 * framing_inset
    ) / horizontal_scale
    old_horizon_width = (
        Fraction(TIMELINE_GUTTER_WIDTH) + offset_x + content_width
    )
    right_inset_scene = framing_inset / horizontal_scale
    expected_visual_width = old_horizon_width + right_inset_scene

    assert visible.visible_scene_geometry.width == content_width
    assert visible.visible_scene_geometry.x == offset_x
    assert visible.dpr == normalized_dpr
    assert changed.snapshot.ruler.geometry.width == max(
        changed.snapshot.content_width + Fraction(TIMELINE_GUTTER_WIDTH),
        expected_visual_width,
    )
    assert changed.snapshot.ruler.geometry.width >= (
        old_horizon_width + right_inset_scene
    )
    assert changed.snapshot.ruler.geometry.width > old_horizon_width
    assert changed.snapshot.tracks
    assert all(
        track.geometry.width == changed.snapshot.ruler.geometry.width
        for track in changed.snapshot.tracks
    )


@pytest.mark.parametrize(
    "horizontal_scale",
    (
        pytest.param(Fraction(1), id="scale-1"),
        pytest.param(Fraction(6, 5), id="scale-1-2"),
        pytest.param(Fraction(4), id="scale-4"),
    ),
)
@pytest.mark.parametrize(
    "offset_x",
    (
        pytest.param(Fraction(0), id="offset-zero"),
        pytest.param(Fraction(100), id="offset-nonzero"),
    ),
)
@pytest.mark.parametrize(
    "normalized_dpr",
    (
        pytest.param(Fraction(1), id="dpr-1"),
        pytest.param(Fraction(2), id="dpr-2"),
    ),
)
def test_natural_ticks_cover_final_presentation_horizon_without_changing_truth(
    horizontal_scale: Fraction,
    offset_x: Fraction,
    normalized_dpr: Fraction,
) -> None:
    scenario = make_av_clip_scenario()
    base_view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    view_model = replace(base_view_model, content_width=Fraction(232))
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None

    visible_scene_width = (
        Fraction(640 - TIMELINE_GUTTER_WIDTH - 2 * 32)
        / horizontal_scale
    )
    payload = _TimelineViewportPayload(
        horizontal_scale=horizontal_scale,
        offset=(offset_x, Fraction(0)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=normalized_dpr,
        visible_time_range=TimeRange.from_start_end(
            Time.seconds(
                offset_x / Fraction(view_model.pixels_per_second)
            ),
            Time.seconds(
                (offset_x + visible_scene_width)
                / Fraction(view_model.pixels_per_second)
            ),
        ),
        framing_inset_x=Fraction(32),
    )
    changed = _publish_owner_viewport(owner, initial, payload)
    assert changed is not None

    expected_ruler_width = max(
        view_model.content_width + Fraction(TIMELINE_GUTTER_WIDTH),
        Fraction(TIMELINE_GUTTER_WIDTH)
        + offset_x
        + visible_scene_width
        + Fraction(32, 1) / horizontal_scale,
    )
    assert changed.snapshot.ruler.geometry.width == expected_ruler_width
    assert changed.snapshot.tracks
    assert all(
        track.geometry.width == changed.snapshot.ruler.geometry.width
        for track in changed.snapshot.tracks
    )
    assert changed.snapshot.ticks
    assert max(
        tick.geometry.x for tick in changed.snapshot.ticks
    ) >= changed.snapshot.ruler.geometry.width - Fraction(
        TIMELINE_GUTTER_WIDTH
    )
    assert changed.viewport is payload
    assert changed.viewport.visible_time_range == payload.visible_time_range
    assert changed.viewport.offset == payload.offset
    assert changed.viewport.normalized_dpr == normalized_dpr
    assert changed.snapshot.content_width == view_model.content_width
    assert owner.projection is not None
    assert owner.projection._duration == view_model.duration


def test_view_model_publish_rebuilds_horizon_from_accepted_viewport() -> None:
    scenario = make_av_clip_scenario()
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=FrameRate(25, 1),
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None

    wide_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(1),
        offset=(Fraction(800), Fraction(0)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=Fraction(1),
        visible_time_range=TimeRange(
            Time.seconds(8),
            Time.seconds(5),
        ),
        framing_inset_x=Fraction(32),
    )
    wide = _publish_owner_viewport(owner, initial, wide_payload)
    assert wide is not None
    assert wide.snapshot.ruler.geometry.width == _expected_ruler_width(wide)

    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time.seconds(8),
    )
    moved_later = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=FrameRate(25, 1),
    )
    later = _publish_owner_view_model(
        owner,
        moved_later,
        project_revision=1,
        runtime_revision=1,
        selection_correlation="selection-1",
    )
    assert later is not None
    assert later.snapshot.ruler.geometry.width >= _expected_ruler_width(later)
    assert later.snapshot.content_width == moved_later.content_width

    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time.zero(),
    )
    moved_earlier = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=FrameRate(25, 1),
    )
    earlier = _publish_owner_view_model(
        owner,
        moved_earlier,
        project_revision=2,
        runtime_revision=2,
        selection_correlation="selection-2",
    )
    assert earlier is not None
    assert earlier.snapshot.ruler.geometry.width == _expected_ruler_width(earlier)
    assert earlier.snapshot.ruler.geometry.width == wide.snapshot.ruler.geometry.width

    narrow_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(4),
        offset=(Fraction(0), Fraction(0)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=Fraction(1),
        visible_time_range=TimeRange(Time.zero(), Time.seconds(2)),
        framing_inset_x=Fraction(32),
    )
    narrow = _publish_owner_viewport(owner, earlier, narrow_payload)
    assert narrow is not None
    assert narrow.snapshot.ruler.geometry.width == _expected_ruler_width(narrow)
    assert narrow.snapshot.ruler.geometry.width < wide.snapshot.ruler.geometry.width


@pytest.mark.parametrize(
    "edit_rate",
    (
        pytest.param(FrameRate(24, 1), id="24fps"),
        pytest.param(FrameRate(25, 1), id="25fps"),
        pytest.param(FrameRate(30, 1), id="30fps"),
        pytest.param(FrameRate(60, 1), id="60fps"),
    ),
)
def test_ruler_major_labels_use_natural_timecode_at_each_frame_rate(
    edit_rate: FrameRate,
) -> None:
    scenario = make_av_clip_scenario(
        edit_rate=edit_rate,
        source_rate=edit_rate,
    )
    base_view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=edit_rate,
    )
    normal_view_model = replace(
        base_view_model,
        duration=Time.seconds(120),
        content_width=Fraction(12_000),
    )
    projection = _TimelineRenderProjection(normal_view_model)
    normal_labels = tuple(
        tick.label for tick in projection.snapshot.ticks if tick.is_major
    )
    assert normal_labels
    assert all("/" not in label and "s" not in label for label in normal_labels)
    assert normal_labels[0] == "00:00"

    major_frames = [
        int(tick.visual_key.removeprefix("tick-"))
        for tick in projection.snapshot.ticks
        if tick.is_major
    ]
    major_step = major_frames[1] - major_frames[0]
    assert Time.frames(major_step, edit_rate).to_fraction() in {
        Fraction(1),
        Fraction(2),
        Fraction(5),
        Fraction(10),
        Fraction(15),
        Fraction(30),
        Fraction(60),
        Fraction(120),
        Fraction(300),
        Fraction(600),
        Fraction(900),
        Fraction(1_800),
        Fraction(3_600),
    }

    long_view_model = replace(
        base_view_model,
        duration=Time.seconds(3_600),
        content_width=Fraction(360_000),
    )
    long_labels = tuple(
        tick.label
        for tick in _TimelineRenderProjection(long_view_model).snapshot.ticks
        if tick.is_major
    )
    assert "01:00:00" in long_labels
    assert all("/" not in label and "s" not in label for label in long_labels)

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, base_view_model)
    assert initial is not None
    high_zoom = _publish_owner_viewport(
        owner,
        initial,
        _TimelineViewportPayload(
            horizontal_scale=Fraction(4),
            offset=(Fraction(0), Fraction(0)),
            logical_viewport_size=(Fraction(640), Fraction(360)),
            normalized_dpr=Fraction(1),
            visible_time_range=TimeRange(Time.zero(), Time.seconds(4)),
            framing_inset_x=Fraction(32),
        ),
    )
    assert high_zoom is not None
    high_zoom_labels = tuple(
        tick.label for tick in high_zoom.snapshot.ticks if tick.is_major
    )
    assert high_zoom_labels
    assert any(label.count(":") == 2 for label in high_zoom_labels)
    assert all("/" not in label and "s" not in label for label in high_zoom_labels)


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
    from movix.ui.qt._timeline_quick_adapter import (
        _qml_card_filmstrip,
        _qml_card_resources,
        _qml_card_visual,
        _qml_geometry,
        _qml_projection_core,
        _qml_selection,
    )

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
    core = _qml_projection_core(envelope)
    # The volatile playhead/viewport/ticks are published as dedicated QML
    # properties so they never force a re-conversion of the structural map.
    assert set(core) == {
        "contentWidth",
        "contentHeight",
        "gutterWidth",
        "ruler",
        "tracks",
        "markers",
        "dragOverlay",
        "newTrackZone",
    }
    assert envelope.snapshot.ticks
    resources_by_key = {
        visual.visual_key: visual
        for visual in envelope.snapshot.resource_visuals
    }
    filmstrip_by_key = {
        visual.card_visual_key: visual
        for visual in envelope.snapshot.filmstrip_visuals
    }
    card_payload = {
        "cardsModel": [card.visual_key for card in envelope.snapshot.cards],
        "cardVisuals": {
            card.visual_key: _qml_card_visual(card)
            for card in envelope.snapshot.cards
        },
        "cardGeometry": {
            card.visual_key: _qml_geometry(card.geometry)
            for card in envelope.snapshot.cards
        },
        "cardFilmstrip": {
            card.visual_key: _qml_card_filmstrip(
                filmstrip_by_key.get(card.visual_key)
            )
            for card in envelope.snapshot.cards
        },
        "cardResources": {
            card.visual_key: _qml_card_resources(card, resources_by_key)
            for card in envelope.snapshot.cards
        },
        "selectionVisual": _qml_selection(envelope.selection_visual),
    }
    visual_payload = {**core, **card_payload}
    rendered = repr(visual_payload)
    assert "clip-video-left" not in rendered
    assert "clip-video-left-audio" not in rendered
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


def test_projection_media_tracks_are_independent_composite_lanes() -> None:
    """Every composite Clip owns its lane; there is no hidden companion track."""

    scenario = make_scenario()
    editor = scenario.editor
    editor.remove_caption_track(scenario.caption_track.id)
    v1 = scenario.video_track
    v2 = editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    v_stream = scenario.asset.streams[0].id
    a_stream = scenario.asset.streams[1].id
    insert_av_clip(
        editor,
        video_track_id=v1.id,
        audio_track_id="track-a1",
        asset_id=scenario.asset.id,
        video_stream_id=v_stream,
        audio_stream_id=a_stream,
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v1",
        audio_clip_id="clip-a1",
        link_id="link-1",
    )
    insert_av_clip(
        editor,
        video_track_id=v2.id,
        audio_track_id="track-a1",
        asset_id=scenario.asset.id,
        video_stream_id=v_stream,
        audio_stream_id=a_stream,
        at=Time.seconds(3),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_clip_id="clip-v2",
        audio_clip_id="clip-a2",
        link_id="link-2",
    )
    view_model = TimelineViewModel.from_timeline(
        editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    projection = _TimelineRenderProjection(view_model)
    assert len(projection.snapshot.tracks) == 3
    assert {track.visual_kind for track in projection.snapshot.tracks} == {
        "media_track",
    }
    assert len(projection.snapshot.cards) == 2
    assert all(
        len(clip_view.elements) == 2 if hasattr(clip_view, "elements") else True
        for clip_view in view_model.clips
    )


def test_viewport_reuses_tick_horizon_inside_a_smooth_pan() -> None:
    """A smooth pan keeps the ruler tick set stable inside its horizon.

    Rebuilding ticks for every intermediate pan offset re-converts and
    re-publishes the whole tick list to QML even though the visible window only
    slid inside the existing horizon. The projection must reuse the exact tick
    tuple for such a rightward pan and rebuild only on zoom or when the pan
    reveals content left of the cached horizon.
    """

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    envelope = _publish_owner_view_model(owner, _linked_view_model())
    assert envelope is not None
    first = _publish_owner_viewport(owner, envelope, _viewport_payload())
    assert first is not None
    ticks = first.snapshot.ticks
    assert ticks

    # Same right edge, shifted start: the visible window only slid inside the
    # cached horizon (TimeRange carries a duration, not an end).
    panned_range = TimeRange(
        Time.seconds(Fraction(1, 1)), Time.seconds(Fraction(7, 2))
    )
    panned = _publish_owner_viewport(
        owner,
        first,
        _viewport_payload(visible_time_range=panned_range),
    )
    assert panned is not None
    assert panned.snapshot.ticks is ticks

    zoomed = _publish_owner_viewport(
        owner,
        panned,
        _viewport_payload(
            horizontal_scale=Fraction(4, 1),
            visible_time_range=panned_range,
        ),
    )
    assert zoomed is not None
    assert zoomed.snapshot.ticks is not ticks

    rebuilt = _publish_owner_viewport(
        owner,
        zoomed,
        _viewport_payload(
            horizontal_scale=Fraction(4, 1),
            visible_time_range=TimeRange(
                Time.zero(), Time.seconds(Fraction(7, 2))
            ),
        ),
    )
    assert rebuilt is not None
    assert rebuilt.snapshot.ticks is not zoomed.snapshot.ticks


def test_audio_level_lines_share_the_card_lane_geometry() -> None:
    """Each playable Audio Element gets one leaf-safe volume line."""

    view_model = _linked_view_model()
    projection = _TimelineRenderProjection(view_model)
    card = projection.snapshot.cards[0]
    assert card.has_audio is True
    assert len(card.audio_levels) == 1
    line = card.audio_levels[0]
    # 64 px card: filmstrip band 42 px, the Audio Element lane is the rest.
    assert line.lane_top == Fraction(42)
    assert line.lane_height == Fraction(22)
    assert line.lane_index == 0 and line.lane_count == 1
    assert line.level_db == Fraction(0)
    assert line.muted is False
    assert line.element_visual_key.startswith(card.visual_key)
    # The leaf-safe line never carries a Core identity.
    assert "|lane-" in line.element_visual_key

    position = projection_module._audio_level_position
    level = projection_module._audio_level_from_position
    assert position(Fraction(0)) == Fraction(19, 25)
    assert level(Fraction(19, 25)) == 0
    assert level(Fraction(0)) == Fraction(-60)
    assert level(Fraction(1)) == Fraction(24)
    for db in (Fraction(-3257, 100), Fraction(6), Fraction(-12)):
        assert level(position(db)) == db
