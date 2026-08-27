from __future__ import annotations

import inspect
from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from fractions import Fraction

import pytest

from movix.core import Time, TimeRange, TrackKind
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel, TrackView
from movix.ui.viewmodel import _timeline_render_projection as projection_module
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderEnvelope,
    _TimelineRenderProjection,
    _TimelineRenderProjectionOwner,
    _TimelineDragOverlay,
    _TimelineDragOverlayVisual,
    _TimelineSelectionVisual,
    _TimelineSelectionVisualClip,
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


def _adjacent_view_model(*, linked_left: bool) -> TimelineViewModel:
    if linked_left:
        scenario = make_linked_av_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-adjacent-right",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(4),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            name="Adjacent right",
        )
    else:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-adjacent-left",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.zero(),
            source_range=TimeRange(Time.zero(), Time.seconds(2)),
            name="Adjacent left",
        )
        scenario.editor.insert_media_clip(
            clip_id="clip-adjacent-right",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
            name="Adjacent right",
        )
    return TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )


def _non_adjacent_linked_view_model() -> TimelineViewModel:
    view_model = _linked_view_model()
    video_track, audio_track = view_model.tracks
    moved_audio_track = replace(
        audio_track,
        index=2,
        y=Fraction(168, 1),
    )
    middle_track = TrackView(
        id="track-s1",
        name="S1",
        kind=TrackKind.SUBTITLE,
        index=1,
        y=Fraction(100, 1),
        height=audio_track.height,
    )
    moved_audio_clip = replace(
        next(
            clip
            for clip in view_model.clips
            if clip.track_kind is TrackKind.AUDIO
        ),
        track_index=2,
        y=Fraction(168, 1),
    )
    return replace(
        view_model,
        tracks=(video_track, middle_track, moved_audio_track),
        clips=tuple(
            moved_audio_clip
            if clip.id == moved_audio_clip.id
            else clip
            for clip in view_model.clips
        ),
        content_height=Fraction(232, 1),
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
    )


def test_render_snapshot_is_immutable_leaf_only_and_has_no_domain_leaks() -> None:
    view_model = _linked_view_model()
    projection = _TimelineRenderProjection(view_model)
    snapshot = projection.snapshot

    with pytest.raises(FrozenInstanceError):
        snapshot.clips = ()
    with pytest.raises(FrozenInstanceError):
        snapshot.clips[0].label = "changed"
    with pytest.raises(FrozenInstanceError):
        snapshot.cards[0].label = "changed"

    expected_fields = {
        "_PixelGeometry": {"x", "y", "width", "height"},
        "_TimelineRenderRuler": {
            "geometry",
            "label",
            "visual_kind",
            "theme_token",
            "visual_key",
            "z_order",
        },
        "_TimelineRenderTrack": {
            "geometry",
            "label",
            "visual_kind",
            "theme_token",
            "visual_key",
            "z_order",
        },
        "_TimelineRenderTick": {
            "geometry",
            "label",
            "visual_kind",
            "theme_token",
            "visual_key",
            "z_order",
        },
        "_TimelineRenderClip": {
            "geometry",
            "label",
            "visual_kind",
            "theme_token",
            "visual_key",
            "linked_card_key",
            "member_role",
            "z_order",
        },
        "_TimelineRenderCard": {
            "geometry",
            "label",
            "theme_token",
            "visual_key",
            "primary_visual_key",
            "primary_role",
            "companion_visual_key",
            "companion_role",
            "member_visual_keys",
            "z_order",
        },
        "_TimelineResourceVisual": {
            "visual_key",
            "token",
            "placeholder_style",
            "status_text",
        },
        "_TimelineRenderPlayhead": {
            "line_geometry",
            "handle_geometry",
            "label",
            "theme_token",
            "temporal_token",
            "z_order",
        },
        "_TimelineRenderSnapshot": {
            "content_width",
            "content_height",
            "playhead",
            "ruler",
            "tracks",
            "ticks",
            "clips",
            "cards",
            "resource_visuals",
        },
        "_TimelineSelectionVisualClip": {"visual_key", "tokens"},
        "_TimelineSelectionVisual": {"clips"},
        "_TimelineDragOverlayVisual": {
            "visual_key",
            "geometry",
            "mode",
            "state",
            "z_order",
        },
        "_TimelineDragOverlay": {"clips"},
        "_TimelineViewportVisual": {
            "logical_viewport_size",
            "pixel_scroll_offset",
            "scale_x",
            "dpr",
            "visible_scene_geometry",
        },
    }
    domain_identity_values = {
        view_model.timeline_id,
        *(track.id for track in view_model.tracks),
        *(clip.id for clip in view_model.clips),
        *(
            clip.av_link_id
            for clip in view_model.clips
            if clip.av_link_id is not None
        ),
        *(
            clip.linked_partner_clip_id
            for clip in view_model.clips
            if clip.linked_partner_clip_id is not None
        ),
    }

    def assert_leaf_payload(value: object, path: tuple[str, ...]) -> None:
        if is_dataclass(value) and not isinstance(value, type):
            type_name = type(value).__name__
            assert type_name in expected_fields, (path, type_name)
            value_fields = fields(value)
            assert {field.name for field in value_fields} == expected_fields[
                type_name
            ]
            for field in value_fields:
                assert_leaf_payload(
                    getattr(value, field.name),
                    (*path, field.name),
                )
            return
        if isinstance(value, tuple):
            for index, item in enumerate(value):
                assert_leaf_payload(item, (*path, str(index)))
            return
        if isinstance(value, frozenset):
            for item in sorted(value):
                assert_leaf_payload(item, (*path, "token"))
            return
        if isinstance(value, Fraction):
            assert (
                path[-1]
                in {
                    "x",
                    "y",
                    "width",
                    "height",
                    "content_width",
                    "content_height",
                    "scale_x",
                    "dpr",
                }
                or (
                    len(path) >= 2
                    and path[-2]
                    in {"logical_viewport_size", "pixel_scroll_offset"}
                    and path[-1] in {"0", "1"}
                )
            ), path
            return
        if type(value) is str:
            assert all(
                identity not in value for identity in domain_identity_values
            )
            assert "://" not in value
            assert not value.startswith(("/", "\\"))
            assert not (
                len(value) >= 3
                and value[1] == ":"
                and value[2] in "/\\"
            )
            return
        if type(value) is int:
            assert path[-1] == "z_order", path
            return
        if type(value) is bool or value is None:
            return
        pytest.fail(
            "render snapshot leaked non-visual value "
            f"at {'.'.join(path)}: {type(value).__module__}.{type(value).__name__}"
        )

    assert_leaf_payload(snapshot, ("snapshot",))
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    envelope = _publish_owner_view_model(owner, view_model)
    assert envelope is not None
    assert_leaf_payload(envelope.selection_visual, ("selection_visual",))
    assert_leaf_payload(envelope.drag_overlay, ("drag_overlay",))
    assert_leaf_payload(envelope.viewport_visual, ("viewport_visual",))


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
        assert visual.theme_token == "playhead"
        assert visual.z_order > 10

    after = _TimelineRenderProjection(
        view_model,
        playhead=view_model.duration + Time.seconds(1),
    ).snapshot
    assert after.content_width == view_model.content_width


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
        owner.publish_view_model(
            view_model,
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


def test_selection_and_viewport_publications_retain_one_playhead_visual() -> None:
    view_model = _linked_view_model()
    middle = Time.seconds(view_model.duration.to_fraction() / 2)
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model, playhead=middle)
    assert initial is not None

    selected = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            playhead=middle,
            selection_correlation="selection-1",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        )
    )
    assert selected is not None
    assert selected.snapshot.playhead is initial.snapshot.playhead
    assert selected.snapshot.playhead.temporal_token == "before_eos"

    payload = _viewport_payload()
    changed = owner.publish_viewport(
        payload,
        tab_id=selected.tab_id,
        session_id=selected.session_id,
        runtime_id=selected.runtime_id,
        runtime_generation=selected.runtime_generation,
        current_tab_id="tab-1",
        base_viewport_revision=selected.viewport_revision,
        expected_renderer_epoch=selected.renderer_epoch,
        expected_render_generation=selected.render_generation,
    )
    assert changed is not None
    assert changed.snapshot.playhead is selected.snapshot.playhead
    assert changed.snapshot.playhead == initial.snapshot.playhead

    after = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            playhead=view_model.duration + Time.seconds(1),
            selection_correlation="selection-2",
            runtime_revision=2,
        )
    )
    assert after is not None
    assert after.snapshot.playhead.temporal_token == "after_eos"
    assert after.snapshot.playhead is owner.projection.snapshot.playhead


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
    assert not any("link-left" in card_key for card_key in (
        clip.linked_card_key
        for clip in snapshot.clips
        if clip.linked_card_key is not None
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


def test_linked_projection_projects_one_video_card_and_keeps_two_clip_resources() -> None:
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
    assert len({clip.linked_card_key for clip in linked.clips if clip.linked_card_key}) == 1
    assert {clip.member_role for clip in linked.clips} == {"video", "audio"}
    assert all(clip.linked_card_key is None for clip in unlinked.clips)
    assert all(clip.member_role == "none" for clip in unlinked.clips)
    assert linked_by_key["clip-00000000"].linked_card_key == linked_by_key[
        "clip-00000001"
    ].linked_card_key
    assert unlinked_by_key["clip-00000000"].linked_card_key is None
    assert len(linked.cards) == 1
    card = linked.cards[0]
    assert card.visual_key == "clip-00000000"
    assert card.primary_visual_key == "clip-00000000"
    assert card.companion_visual_key == "clip-00000001"
    assert card.geometry == linked_by_key["clip-00000000"].geometry
    assert card.geometry.y == linked_by_key["clip-00000000"].geometry.y
    assert tuple(visual.token for visual in linked.resource_visuals) == (
        "pending",
        "pending",
    )
    assert len(unlinked.cards) == len(unlinked.clips)

    source_geometry = [
        (clip.id, clip.start, clip.duration, clip.x, clip.y, clip.width, clip.height)
        for clip in view_model.clips
    ]
    assert source_geometry == [
        (clip.id, clip.start, clip.duration, clip.x, clip.y, clip.width, clip.height)
        for clip in unlinked_view_model.clips
    ]


@pytest.mark.parametrize(
    ("token", "expected_placeholder_style"),
    (
        ("pending", "pending"),
        ("match", "none"),
        ("unverified", "unverified"),
        ("changed", "warning"),
        ("missing", "warning"),
        ("offline", "warning"),
        ("unsupported", "warning"),
        ("observation_failed", "warning"),
        ("unbound", "warning"),
        ("binding_mismatch", "warning"),
    ),
)
def test_resource_visual_mapping_keeps_unverified_visible_and_match_quiet(
    token: str,
    expected_placeholder_style: str,
) -> None:
    visual = projection_module._make_timeline_resource_visual(
        "clip-resource",
        token=token,
        status_text="Media status",
    )

    assert visual.token == token
    assert visual.placeholder_style == expected_placeholder_style


def test_non_adjacent_linked_projection_stays_one_video_lane_card() -> None:
    view_model = _non_adjacent_linked_view_model()
    video_track, middle_track, _audio_track = view_model.tracks
    snapshot = _TimelineRenderProjection(view_model).snapshot
    assert len(snapshot.cards) == 1
    card = snapshot.cards[0]
    assert card.geometry.y == video_track.y
    assert all(track.visual_key != "track-00000002" for track in snapshot.tracks)
    assert middle_track.kind is TrackKind.SUBTITLE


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
        envelope.selection_visual = _TimelineSelectionVisual(())
    assert envelope.selection_visual.clips == (
        _TimelineSelectionVisualClip(
            visual_key="clip-00000000",
            tokens=frozenset({"selected", "primary"}),
        ),
    )
    rendered = repr(envelope)
    for identity in (
        "clip-video-left",
        "clip-audio-left",
        "link-left",
    ):
        assert identity not in rendered


def test_drag_overlay_is_immutable_opaque_and_generation_gated() -> None:
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None
    video = initial.snapshot.clips[0]
    overlay = _TimelineDragOverlay(
        (
            _TimelineDragOverlayVisual(
                visual_key=video.visual_key,
                geometry=replace(video.geometry, x=video.geometry.x + 24),
                mode="move",
                state="active",
                z_order=25,
            ),
        )
    )

    active = owner.publish_drag_overlay(
        overlay,
        expected_renderer_epoch=initial.renderer_epoch,
        expected_render_generation=initial.render_generation,
    )
    assert active is not None
    assert active.drag_overlay is overlay
    assert active.render_generation == initial.render_generation + 1
    assert active.snapshot is initial.snapshot
    assert active.selection_visual is initial.selection_visual
    assert active.viewport_visual is initial.viewport_visual
    assert active.snapshot.playhead is initial.snapshot.playhead
    assert all(
        isinstance(item, _TimelineDragOverlayVisual)
        and isinstance(item.geometry, projection_module._PixelGeometry)
        and item.mode == "move"
        and item.state == "active"
        and type(item.z_order) is int
        for item in active.drag_overlay.clips
    )
    rendered = repr(active.drag_overlay)
    for identity in ("clip-video-left", "clip-audio-left"):
        assert identity not in rendered

    with pytest.raises(FrozenInstanceError):
        active.drag_overlay = _TimelineDragOverlay(())
    with pytest.raises(ValueError):
        _TimelineDragOverlayVisual(
            visual_key=video.visual_key,
            geometry=video.geometry,
            mode="blocked",
            state="active",
            z_order=25,
        )
    with pytest.raises(ValueError):
        _TimelineDragOverlayVisual(
            visual_key=video.visual_key,
            geometry=video.geometry,
            mode="move",
            state="blocked",
            z_order=25,
        )

    stale = owner.publish_drag_overlay(
        _TimelineDragOverlay(()),
        expected_renderer_epoch=active.renderer_epoch,
        expected_render_generation=initial.render_generation,
    )
    assert stale is None
    assert owner.envelope is active

    viewport = owner.publish_viewport(
        _viewport_payload(offset=(Fraction(24, 1), Fraction(8, 1))),
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
        current_tab_id="tab-1",
        base_viewport_revision=active.viewport_revision,
        expected_renderer_epoch=active.renderer_epoch,
        expected_render_generation=active.render_generation,
    )
    assert viewport is not None
    assert viewport.drag_overlay is overlay
    assert viewport.snapshot.playhead is active.snapshot.playhead

    cleared = owner.publish_drag_overlay(
        _TimelineDragOverlay(()),
        expected_renderer_epoch=viewport.renderer_epoch,
        expected_render_generation=viewport.render_generation,
    )
    assert cleared is not None
    assert cleared.drag_overlay == _TimelineDragOverlay(())


def test_selection_visual_projects_one_card_and_video_primary_after_unlink() -> None:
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

    video = _publish_owner_view_model(
        owner,
        view_model,
        selection_correlation="selection-1",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
    )
    assert video is not None
    assert video.selection_visual.clips == (
        _TimelineSelectionVisualClip(
            visual_key="clip-00000000",
            tokens=frozenset({"selected", "primary"}),
        ),
    )

    audio = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-2",
            runtime_revision=1,
            selected_clip_ids=("clip-audio-left",),
            primary_clip_id="clip-audio-left",
        )
    )
    assert audio is not None
    assert audio.selection_visual.clips == (
        _TimelineSelectionVisualClip(
            visual_key="clip-00000000",
            tokens=frozenset({"selected", "primary"}),
        ),
    )
    assert sum("primary" in item.tokens for item in audio.selection_visual.clips) == 1

    empty = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-3",
            runtime_revision=2,
        )
    )
    assert empty is not None
    assert empty.selection_visual == _TimelineSelectionVisual(())

    linked_again = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-4",
            runtime_revision=3,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        )
    )
    assert linked_again is not None
    unlinked = owner.publish_view_model(
        unlinked_view_model,
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-4",
            runtime_revision=4,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        ),
    )
    assert unlinked is not None
    assert unlinked.selection_visual.clips == (
        _TimelineSelectionVisualClip(
            visual_key="clip-00000000",
            tokens=frozenset({"selected", "primary"}),
        ),
    )


def test_viewport_payload_is_immutable_and_revision_isolated_from_selection() -> None:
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
    assert changed.viewport is payload
    assert changed.viewport_revision == initial.viewport_revision + 1
    assert changed.render_generation == initial.render_generation + 1
    assert changed.selection_visual is initial.selection_visual
    assert changed.viewport.visible_time_range == payload.visible_time_range

    no_op = owner.publish_viewport(
        payload,
        tab_id=changed.tab_id,
        session_id=changed.session_id,
        runtime_id=changed.runtime_id,
        runtime_generation=changed.runtime_generation,
        current_tab_id="tab-1",
        base_viewport_revision=changed.viewport_revision,
        expected_renderer_epoch=changed.renderer_epoch,
        expected_render_generation=changed.render_generation,
    )
    assert no_op is changed
    assert owner.viewport_revision == changed.viewport_revision
    assert owner.render_generation == changed.render_generation

    stale = owner.publish_viewport(
        _viewport_payload(offset=(Fraction(20, 1), Fraction(8, 1))),
        tab_id=changed.tab_id,
        session_id=changed.session_id,
        runtime_id=changed.runtime_id,
        runtime_generation=changed.runtime_generation,
        current_tab_id="tab-1",
        base_viewport_revision=initial.viewport_revision,
        expected_renderer_epoch=changed.renderer_epoch,
        expected_render_generation=changed.render_generation,
    )
    assert stale is None
    assert owner.envelope is changed

    retained = owner.publish_selection(
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-2",
            runtime_revision=1,
            selected_clip_ids=("clip-audio-left",),
            primary_clip_id="clip-audio-left",
        )
    )
    assert retained is not None
    assert retained.viewport is payload
    assert retained.viewport_revision == changed.viewport_revision


def test_viewport_visual_is_immutable_leaf_safe_and_does_not_duplicate_content_size() -> None:
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    envelope = _publish_owner_view_model(owner, view_model)
    assert envelope is not None

    visual = envelope.viewport_visual
    assert isinstance(visual, _TimelineViewportVisual)
    assert {field.name for field in fields(visual)} == {
        "logical_viewport_size",
        "pixel_scroll_offset",
        "scale_x",
        "dpr",
        "visible_scene_geometry",
    }
    assert visual.logical_viewport_size == envelope.viewport.logical_viewport_size
    assert visual.pixel_scroll_offset == (Fraction(0, 1), Fraction(0, 1))
    assert visual.scale_x == envelope.viewport.horizontal_scale
    assert visual.dpr == envelope.viewport.normalized_dpr
    assert visual.visible_scene_geometry == projection_module._PixelGeometry(
        x=Fraction(0, 1),
        y=Fraction(0, 1),
        width=Fraction(1, 1),
        height=Fraction(1, 1),
    )
    assert "content_width" not in {field.name for field in fields(visual)}
    assert "content_height" not in {field.name for field in fields(visual)}
    assert "TimeRange" not in repr(visual)
    with pytest.raises(FrozenInstanceError):
        visual.scale_x = Fraction(2, 1)

    payload = _viewport_payload(
        horizontal_scale=Fraction(3, 2),
        offset=(Fraction(40, 1), Fraction(12, 1)),
    )
    changed = owner.publish_viewport(
        payload,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id="tab-1",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=envelope.renderer_epoch,
        expected_render_generation=envelope.render_generation,
    )
    assert changed is not None
    assert changed.viewport_visual.logical_viewport_size == (Fraction(640, 1), Fraction(360, 1))
    assert changed.viewport_visual.pixel_scroll_offset == (Fraction(60, 1), Fraction(12, 1))
    assert changed.viewport_visual.scale_x == Fraction(3, 2)
    assert changed.viewport_visual.dpr == Fraction(5, 4)
    assert changed.viewport_visual.visible_scene_geometry == projection_module._PixelGeometry(
        x=Fraction(40, 1),
        y=Fraction(12, 1),
        width=Fraction(1280, 1) / 3,
        height=Fraction(360, 1),
    )


def test_viewport_proposal_requires_current_tab_identity_and_renderer_generation() -> None:
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None
    payload = _viewport_payload()
    common = dict(
        tab_id=initial.tab_id,
        session_id=initial.session_id,
        runtime_id=initial.runtime_id,
        runtime_generation=initial.runtime_generation,
        base_viewport_revision=initial.viewport_revision,
        expected_renderer_epoch=initial.renderer_epoch,
        expected_render_generation=initial.render_generation,
    )
    assert (
        owner.publish_viewport(
            payload,
            current_tab_id="tab-2",
            **common,
        )
        is None
    )
    assert (
        owner.publish_viewport(
            payload,
            current_tab_id="tab-1",
            runtime_id="runtime-replacement",
            **{
                key: value
                for key, value in common.items()
                if key != "runtime_id"
            },
        )
        is None
    )
    assert (
        owner.publish_viewport(
            payload,
            current_tab_id="tab-1",
            expected_render_generation=initial.render_generation + 1,
            **{
                key: value
                for key, value in common.items()
                if key != "expected_render_generation"
            },
        )
        is None
    )


def test_timeline_view_applies_horizontal_viewport_scale_only(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from movix.ui.qt.timeline_view import TimelineView

    del qt_application
    view_model = _linked_view_model()
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    initial = _publish_owner_view_model(owner, view_model)
    assert initial is not None
    view = TimelineView()
    view._set_render_owner(owner)
    assert view._set_render_envelope(initial)
    assert view.transform().m11() == 1.0
    assert view.transform().m22() == 1.0

    changed = owner.publish_viewport(
        _viewport_payload(horizontal_scale=Fraction(3, 2)),
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
        current_tab_id="tab-1",
        base_viewport_revision=initial.viewport_revision,
        expected_renderer_epoch=initial.renderer_epoch,
        expected_render_generation=initial.render_generation,
    )
    assert changed is not None
    assert view._set_render_envelope(changed)
    assert view._applied_viewport_visual is changed.viewport_visual
    assert changed.viewport_visual.pixel_scroll_offset == (Fraction(18, 1), Fraction(8, 1))
    assert view.transform().m11() == 1.5
    assert view.transform().m22() == 1.0
    view.deleteLater()


def test_timeline_view_horizontal_scroll_accepts_visual_proposal(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from movix.ui.qt.timeline_view import TimelineView

    view = TimelineView(_linked_view_model())
    view.resize(420, 320)
    view.show()
    qt_application.processEvents()

    owner = view.timeline_scene._render_owner
    initial = view.timeline_scene._render_envelope
    assert owner is not None
    assert initial is not None
    scrollbar = view.horizontalScrollBar()
    assert scrollbar.maximum() > 0

    target = max(1, scrollbar.maximum() // 2)
    scrollbar.setValue(target)
    qt_application.processEvents()

    accepted = owner.envelope
    assert accepted is not None
    assert accepted is not initial
    assert accepted.viewport_revision == initial.viewport_revision + 1
    assert accepted.viewport.offset_x == Fraction(target, 1)
    assert accepted.viewport_visual.pixel_scroll_x == Fraction(target, 1)
    assert view._accepted_render_envelope is accepted
    assert view._applied_viewport_visual is accepted.viewport_visual
    assert view._applied_viewport_visual == accepted.viewport_visual
    view.deleteLater()


def test_direct_timeline_view_accepts_own_zoom_and_reset_proposals(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from movix.ui.qt.timeline_view import TimelineView

    view = TimelineView(_linked_view_model())
    owner = view.timeline_scene._render_owner
    initial = view.timeline_scene._render_envelope
    assert owner is not None
    assert initial is not None
    assert view._direct_render_owner is owner

    view.zoom_in()
    zoomed = view.timeline_scene._render_envelope
    assert zoomed is not None
    assert zoomed.viewport_revision == initial.viewport_revision + 1
    assert zoomed.viewport.horizontal_scale == Fraction(6, 5)
    assert view.transform().m11() == 1.2
    assert view.transform().m22() == 1.0

    view.reset_zoom()
    reset = view.timeline_scene._render_envelope
    assert reset is not None
    assert reset.viewport_revision == zoomed.viewport_revision + 1
    assert reset.viewport.horizontal_scale == Fraction(1, 1)
    assert view.transform().m11() == 1.0
    assert view.transform().m22() == 1.0
    view.deleteLater()


def test_visible_time_range_uses_content_origin_and_clips_content_edges(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from movix.ui.qt.timeline_view import TimelineView

    view = TimelineView(_linked_view_model())
    view.resize(640, 320)
    qt_application.processEvents()
    projection = view.timeline_scene._projection
    assert projection is not None
    content_origin_x, _ = view.timeline_scene._content_origin
    assert content_origin_x == Fraction(144, 1)
    content_width = Fraction(projection.snapshot.content_width)
    pixels_per_second = Fraction(projection._pixels_per_second, 1)
    scale = Fraction(3, 1)
    viewport_width = Fraction(max(1, view.viewport().width()), 1)
    viewport_span = viewport_width / scale
    time_denominator = pixels_per_second
    scene_end = Fraction(str(view.timeline_scene.sceneRect().right()))

    cases = (
        ("gutter", Fraction(0, 1)),
        ("content_zero", content_origin_x),
        ("middle", content_origin_x + content_width / 2),
        ("end", scene_end - viewport_span),
    )
    for label, offset in cases:
        payload = view._viewport_payload_from_qt(
            horizontal_scale=scale,
            offset=(offset, Fraction(0, 1)),
        )
        assert payload is not None, label
        visible_start = payload.visible_time_range.start.to_fraction()
        visible_end = payload.visible_time_range.end.to_fraction()
        viewport_end = offset + viewport_span
        content_end = content_origin_x + content_width
        visible_scene_start = max(offset, content_origin_x)
        visible_scene_end = min(viewport_end, content_end)
        if visible_scene_end <= visible_scene_start:
            if offset >= content_end:
                visible_scene_end = content_end
                visible_scene_start = max(
                    content_origin_x,
                    content_end - viewport_span,
                )
            else:
                visible_scene_start = content_origin_x
                visible_scene_end = min(
                    content_end,
                    content_origin_x + viewport_span,
                )
        assert visible_start == (
            (visible_scene_start - content_origin_x) / time_denominator
        ), label
        assert visible_end == (
            (visible_scene_end - content_origin_x) / time_denominator
        ), label
        assert Fraction(0, 1) <= visible_start < visible_end <= (
            content_width / time_denominator
        ), label

    same_scene_x = content_origin_x + content_width / 4
    scale_one = view._viewport_payload_from_qt(
        horizontal_scale=Fraction(1, 1),
        offset=(same_scene_x, Fraction(0, 1)),
    )
    scale_three = view._viewport_payload_from_qt(
        horizontal_scale=Fraction(3, 1),
        offset=(same_scene_x, Fraction(0, 1)),
    )
    assert scale_one is not None
    assert scale_three is not None
    assert (
        scale_one.visible_time_range.start
        == scale_three.visible_time_range.start
    )
    assert scale_one.visible_time_range.end > scale_three.visible_time_range.end

    view.deleteLater()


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

    different_projection_state = owner.publish_view_model(
        unlinked_view_model,
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-1",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        )
    )
    assert different_projection_state is not None
    assert different_projection_state.selection_visual.clips == (
        _TimelineSelectionVisualClip(
            visual_key="clip-00000000",
            tokens=frozenset({"selected", "primary"}),
        ),
    )
    assert owner.projection is not before_projection
    assert owner.envelope is different_projection_state
    assert owner.renderer_epoch == before_epoch
    assert owner.render_generation > before_generation

    before_projection = owner.projection
    before_envelope = owner.envelope
    before_generation = owner.render_generation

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
    assert new_correlation.selection_visual.clips == (
        _TimelineSelectionVisualClip(
            visual_key="clip-00000001",
            tokens=frozenset({"selected", "primary"}),
        ),
    )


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
    assert scene._selection_visual is envelope.selection_visual
    assert {
        clip_id
        for clip_id, item in scene._clip_items.items()
        if item.is_clip_selected
    } == {"clip-video-left"}
    assert scene._clip_items["clip-video-left"].selection_visual_tokens == frozenset(
        {"selected", "primary"}
    )
    assert scene._grid_item is not None
    assert scene._grid_item._snapshot is envelope.snapshot
    assert scene._grid_item._selection_visual is envelope.selection_visual
    assert scene._playhead_item is not None
    assert scene._playhead_item._visual is envelope.snapshot.playhead
    assert scene._playhead_item.zValue() == envelope.snapshot.playhead.z_order
    assert scene._projection is owner.projection
    assert scene._projection is not None
    rendered_cards_by_id = {
        scene._projection._resolve_clip_id(card.visual_key): card
        for card in envelope.snapshot.cards
    }
    assert set(scene._clip_items) == set(rendered_cards_by_id)
    for clip_id, item in scene._clip_items.items():
        card = rendered_cards_by_id[clip_id]
        assert item.visual_key == card.visual_key
        assert item.timeline_x == card.geometry.x
        assert item.timeline_width == card.geometry.width
        assert item.linked_card_key == (
            card.visual_key if card.companion_visual_key is not None else None
        )
    assert {
        visual.token
        for item in scene._clip_items.values()
        for visual in item.resource_visuals
    } == {"pending"}
    linked_card_state = {
        clip_id: (
            item.visual_key,
            item.timeline_x,
            item.timeline_width,
            item._label,
            item._theme_token,
            item.resource_visuals,
        )
        for clip_id, item in scene._clip_items.items()
    }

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
    unlinked = owner.publish_view_model(
        unlinked_view_model,
        **_owner_publish_kwargs(
            owner,
            selection_correlation="selection-1",
            runtime_revision=1,
            selected_clip_ids=("clip-video-left",),
            primary_clip_id="clip-video-left",
        ),
    )
    assert unlinked is not None
    assert scene._set_render_envelope(unlinked)
    assert scene._selection_visual is unlinked.selection_visual
    assert len(unlinked.snapshot.cards) == 2
    unlinked_card_state = {
        clip_id: (
            item.visual_key,
            item.timeline_x,
            item.timeline_width,
            item._label,
            item._theme_token,
            item.resource_visuals,
        )
        for clip_id, item in scene._clip_items.items()
    }
    assert set(unlinked_card_state) == {"clip-video-left", "clip-audio-left"}
    assert unlinked_card_state["clip-video-left"][:-1] == linked_card_state[
        "clip-video-left"
    ][:-1]
    assert unlinked_card_state["clip-video-left"][-1] == (
        linked_card_state["clip-video-left"][-1][0],
    )
    assert unlinked_card_state["clip-audio-left"][-1] == (
        linked_card_state["clip-video-left"][-1][1],
    )
    assert all(item.linked_card_key is None for item in scene._clip_items.values())
    assert {
        clip_id
        for clip_id, item in scene._clip_items.items()
        if item.is_clip_selected
    } == {"clip-video-left"}
    assert scene._grid_item is not None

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


def test_timeline_scene_draws_after_eos_playhead_without_changing_viewport_width(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    view_model = _linked_view_model()
    after = view_model.duration + Time.seconds(1)
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )
    envelope = _publish_owner_view_model(owner, view_model, playhead=after)
    assert envelope is not None

    scene = TimelineScene()
    scene._set_render_owner(owner)
    assert scene._set_render_envelope(envelope)
    assert scene._playhead_item is not None
    assert scene._playhead_item._visual.temporal_token == "after_eos"
    content_origin_x, _ = scene._content_origin
    assert scene.sceneRect().right() > float(
        content_origin_x + envelope.snapshot.content_width
    )

    image = QImage(800, 320, QImage.Format.Format_ARGB32)
    background = QColor("#010101")
    image.fill(background)
    painter = QPainter(image)
    scene._playhead_item.paint(painter, None)
    painter.end()
    assert any(
        image.pixelColor(x, y) != background
        for x in range(image.width())
        for y in range(image.height())
    )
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


@pytest.mark.parametrize(
    ("mode", "offset"),
    (("move", 24), ("trim_start", 20), ("trim_end", 20)),
)
def test_timeline_scene_consumes_each_drag_overlay_mode(
    qt_application: object,
    mode: str,
    offset: int,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-scene-overlay",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        name="Overlay clip",
    )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    scene = TimelineScene(view_model)
    item = scene._clip_items["clip-scene-overlay"]
    scene.select_clip("clip-scene-overlay")
    if mode == "move":
        press = item.sceneBoundingRect().center()
    elif mode == "trim_start":
        press = QPointF(
            round(item.rect().left() + 1),
            round(item.rect().center().y()),
        )
    else:
        press = QPointF(
            round(item.rect().right() - 1),
            round(item.rect().center().y()),
        )

    assert scene.handle_mouse_press(press)
    before = scene._render_envelope
    assert before is not None
    base_clip = next(
        clip
        for clip in before.snapshot.clips
        if clip.visual_key == item.visual_key
    )
    assert scene.handle_mouse_move(QPointF(press.x() + offset, press.y()))
    active = scene._render_envelope
    assert active is not None
    assert len(active.drag_overlay.clips) == 1
    overlay = active.drag_overlay.clips[0]
    assert overlay.visual_key == item.visual_key
    assert overlay.mode == mode
    assert overlay.state == "active"
    assert overlay.z_order == 25
    if mode == "move":
        assert overlay.geometry.x == base_clip.geometry.x + offset
        assert overlay.geometry.width == base_clip.geometry.width
    elif mode == "trim_start":
        assert overlay.geometry.x == base_clip.geometry.x + offset
        assert overlay.geometry.width == base_clip.geometry.width - offset
    else:
        assert overlay.geometry.x == base_clip.geometry.x
        assert overlay.geometry.width == base_clip.geometry.width + offset
    active_item = scene._clip_items["clip-scene-overlay"]
    assert active_item.drag_overlay is overlay
    assert scene._drag_state is not None
    assert not hasattr(scene._drag_state, "item")

    release = scene.handle_mouse_release(
        QPointF(press.x() + offset, press.y())
    )
    if mode == "move":
        assert isinstance(release, MoveClipIntent)
    elif mode == "trim_start":
        assert isinstance(release, TrimClipStartIntent)
    else:
        assert isinstance(release, TrimClipEndIntent)
    assert scene._render_envelope is not None
    assert scene._render_envelope.drag_overlay == _TimelineDragOverlay(())
    assert scene._clip_items["clip-scene-overlay"].drag_overlay is None


def test_timeline_scene_drag_overlay_uses_one_linked_card(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    scene.select_clip("clip-video-left")
    video_item = scene._clip_items["clip-video-left"]
    press = video_item.sceneBoundingRect().center()
    assert scene.handle_mouse_press(press)
    assert scene.handle_mouse_move(QPointF(press.x() + 24, press.y()))

    envelope = scene._render_envelope
    assert envelope is not None
    overlays = envelope.drag_overlay.clips
    assert tuple(item.visual_key for item in overlays) == ("clip-00000000",)
    assert {item.mode for item in overlays} == {"move"}
    assert {item.state for item in overlays} == {"active"}
    assert {item.z_order for item in overlays} == {25}
    base_by_key = {
        clip.visual_key: clip for clip in envelope.snapshot.clips
    }
    assert all(
        item.geometry.x == base_by_key[item.visual_key].geometry.x + 24
        for item in overlays
    )
    assert scene._grid_item is not None
    assert set(scene._grid_item._drag_overlay_by_key) == {"clip-00000000"}
    assert {
        item.visual_key
        for item in scene._clip_items.values()
        if item.drag_overlay is not None
    } == {"clip-00000000"}

    intent = scene.handle_mouse_release(QPointF(press.x() + 24, press.y()))
    assert isinstance(intent, MoveClipIntent)
    assert intent.clip_id == "clip-video-left"
    assert scene._render_envelope is not None
    assert scene._render_envelope.drag_overlay == _TimelineDragOverlay(())


def test_linked_single_card_paint_stays_on_video_lane(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    assert len(scene._clip_items) == 1
    item = scene._clip_items["clip-video-left"]
    assert item.linked_card_key == item.visual_key
    assert len(item.resource_visuals) == 2
    image = QImage(800, 160, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    item.paint(painter, None)
    painter.end()
    assert any(
        image.pixelColor(x, y).alpha() > 0
        for x in range(image.width())
        for y in range(image.height())
    )


def test_linked_resource_roles_keep_video_full_card_and_audio_overlay(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    item = scene._clip_items["clip-video-left"]
    item._rect = QRectF(30, 20, 120, 80)
    resource_rect = item.rect().adjusted(2, 2, -2, -2)
    original_visuals = item._resource_visuals
    assert len(original_visuals) == 2

    item._resource_visuals = tuple(reversed(original_visuals))
    entries = item._resource_visual_entries()
    assert [role for role, _visual in entries] == ["video", "audio"]
    paint_entries = item._resource_paint_entries(resource_rect)
    by_role = {role: rect for role, _visual, rect in paint_entries}
    assert by_role["video"] == resource_rect
    assert by_role["audio"].height() == pytest.approx(
        resource_rect.height() / 4
    )
    assert by_role["audio"].bottom() == pytest.approx(resource_rect.bottom())
    assert by_role["audio"].top() > resource_rect.top()

    def paint_resources() -> QImage:
        image = QImage(200, 130, QImage.Format.Format_ARGB32)
        image.fill(QColor("#010101"))
        painter = QPainter(image)
        item._paint_resource_visual(painter)
        painter.end()
        return image

    linked_image = paint_resources()
    video_visual = next(
        visual
        for visual in original_visuals
        if item._resource_roles[visual.visual_key] == "video"
    )
    item._resource_visuals = (video_visual,)
    item._resource_visual = video_visual
    video_only_image = paint_resources()
    item._resource_visuals = tuple(reversed(original_visuals))
    item._resource_visual = None

    audio_top = round(by_role["audio"].top())
    top_difference = sum(
        linked_image.pixelColor(x, y)
        != video_only_image.pixelColor(x, y)
        for x in range(
            round(resource_rect.left()), round(resource_rect.right())
        )
        for y in range(round(resource_rect.top()), audio_top)
    )
    bottom_difference = sum(
        linked_image.pixelColor(x, y)
        != video_only_image.pixelColor(x, y)
        for x in range(
            round(resource_rect.left()), round(resource_rect.right())
        )
        for y in range(audio_top, round(resource_rect.bottom()))
    )
    assert top_difference == 0
    assert bottom_difference > 0

    unlinked_view_model = replace(
        _linked_view_model(),
        clips=tuple(
            replace(
                clip,
                av_link_id=None,
                linked_partner_clip_id=None,
                is_linked=False,
            )
            for clip in _linked_view_model().clips
        ),
    )
    unlinked_scene = TimelineScene(unlinked_view_model)
    for independent in unlinked_scene._clip_items.values():
        independent_rect = independent.rect().adjusted(2, 2, -2, -2)
        independent_entries = independent._resource_paint_entries(
            independent_rect
        )
        assert len(independent_entries) == 1
        assert independent_entries[0][2] == independent_rect


def test_timeline_text_and_member_mark_ignore_horizontal_zoom(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.qt import timeline_scene as timeline_scene_module

    del qt_application

    def painted_size(image: QImage) -> tuple[int, int]:
        pixels = tuple(
            (x, y)
            for x in range(image.width())
            for y in range(image.height())
            if image.pixelColor(x, y).alpha() > 0
        )
        assert pixels
        xs = tuple(point[0] for point in pixels)
        ys = tuple(point[1] for point in pixels)
        return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1

    title_sizes = []
    mark_sizes = []
    for horizontal_scale in (0.5, 1.0, 2.0):
        title_image = QImage(600, 80, QImage.Format.Format_ARGB32)
        title_image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(title_image)
        painter.scale(horizontal_scale, 1.0)
        timeline_scene_module._paint_elided_text(
            painter,
            "Camera",
            QRectF(20, 10, 200, 40),
            color=QColor("white"),
            point_size=9,
            bold=True,
        )
        painter.end()
        title_sizes.append(painted_size(title_image))

        mark_image = QImage(200, 80, QImage.Format.Format_ARGB32)
        mark_image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(mark_image)
        painter.scale(horizontal_scale, 1.0)
        timeline_scene_module._paint_text(
            painter,
            "V",
            x=20,
            y=10,
            color=QColor("white"),
            point_size=7,
            bold=True,
        )
        painter.end()
        mark_sizes.append(painted_size(mark_image))

    assert len(set(title_sizes)) == 1
    assert len(set(mark_sizes)) == 1


@pytest.mark.parametrize("visible_width", (120, 119, 64, 63, 34, 33))
def test_linked_clip_width_tiers_keep_titles_marks_and_resource_leaf(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
    visible_width: int,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.qt import timeline_scene as timeline_scene_module
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    video = scene._clip_items["clip-video-left"]
    assert len(scene._clip_items) == 1
    assert len(video.resource_visuals) == 2
    text_calls: list[tuple[str, QColor, int, bool]] = []
    mark_calls: list[str] = []

    def record_elided_text(
        painter: QPainter,
        text: str,
        rect: QRectF,
        *,
        color: QColor,
        point_size: int,
        bold: bool = False,
    ) -> None:
        del painter
        if rect.isEmpty():
            return
        text_calls.append((text, QColor(color), point_size, bold))

    def record_mark(
        painter: QPainter,
        text: str,
        **kwargs: object,
    ) -> None:
        del painter, kwargs
        mark_calls.append(text)

    monkeypatch.setattr(
        timeline_scene_module,
        "_paint_elided_text",
        record_elided_text,
    )
    monkeypatch.setattr(timeline_scene_module, "_paint_text", record_mark)

    def paint_item(item: object) -> QImage:
        image = QImage(220, 80, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        item.paint(painter, None)
        painter.end()
        return image

    video._rect = QRectF(20, 10, visible_width, 48)
    text_calls.clear()
    mark_calls.clear()
    with_resource = paint_item(video)
    video_title = next(
        (call for call in text_calls if call[0] == video._label),
        None,
    )
    assert mark_calls == ["V", "A", "AV"]
    resource_visuals = video._resource_visuals
    resource_visual = video._resource_visual
    assert resource_visuals
    video._resource_visuals = ()
    video._resource_visual = None
    without_resource = paint_item(video)
    video._resource_visuals = resource_visuals
    video._resource_visual = resource_visual
    assert sum(
        with_resource.pixelColor(x, y)
        != without_resource.pixelColor(x, y)
        for x in range(with_resource.width())
        for y in range(with_resource.height())
    ) > 20

    if visible_width >= 64:
        assert video_title is not None
        assert video_title[1:] == (
            QColor(video._tokens.text_on_accent),
            9,
            True,
        )
    else:
        assert video_title is None


def test_non_adjacent_linked_card_paints_on_video_lane(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_non_adjacent_linked_view_model())
    grid = scene._grid_item
    assert grid is not None
    assert len(grid._snapshot.cards) == 1
    assert len(scene._clip_items) == 1
    card = grid._snapshot.cards[0]
    assert card.companion_visual_key == "clip-00000001"
    assert card.geometry.y == grid._snapshot.tracks[0].geometry.y
    image = QImage(800, 360, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    grid.paint(painter, None)
    painter.end()
    assert any(
        image.pixelColor(x, y).alpha() > 0
        for x in range(image.width())
        for y in range(image.height())
    )


def test_timeline_grid_uses_semantic_surfaces_dividers_and_text_rects(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.qt import timeline_scene as timeline_scene_module
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_non_adjacent_linked_view_model())
    grid = scene._grid_item
    assert grid is not None
    tokens = scene._semantic_theme_tokens
    scene_rect = scene.sceneRect()
    image = QImage(
        int(scene_rect.width()) + 2,
        int(scene_rect.height()) + 2,
        QImage.Format.Format_ARGB32,
    )
    image.fill(QColor(tokens.timeline_background))
    painter = QPainter(image)
    grid.paint(painter, None)
    painter.end()

    def pixel(x: float, y: float) -> QColor:
        return image.pixelColor(int(round(x)), int(round(y)))

    gutter_x = grid._timeline_left - 8
    body_x = grid._timeline_left + 20
    tracks = grid._snapshot.tracks
    assert len(tracks) >= 2
    for track in tracks:
        track_y = grid._timeline_top + float(track.geometry.y)
        track_center = track_y + float(track.geometry.height) / 2
        assert pixel(gutter_x, track_center) == QColor(tokens.panel)
        assert pixel(body_x, track_center) == QColor(
            getattr(tokens, track.theme_token)
        )

    tick = next(
        tick
        for tick in grid._snapshot.ticks
        if tick.geometry.x > 0
    )
    tick_x = grid._timeline_left + float(tick.geometry.x)
    first_track_y = grid._timeline_top + float(tracks[0].geometry.y)
    first_track_center = first_track_y + float(tracks[0].geometry.height) / 2
    assert pixel(tick_x, first_track_center) == QColor(tokens.timeline_grid)
    assert pixel(grid._timeline_left, first_track_center) == QColor(
        tokens.divider
    )

    previous_bottom = first_track_y + float(tracks[0].geometry.height)
    next_track_y = grid._timeline_top + float(tracks[1].geometry.y)
    row_divider_y = (previous_bottom + next_track_y) / 2
    assert pixel(body_x, row_divider_y) == QColor(tokens.divider)
    assert pixel(16, grid._timeline_top + 10) == QColor(tokens.border)

    text_calls: list[tuple[str, QRectF, QColor, int, bool]] = []

    def record_elided_text(
        painter: QPainter,
        text: str,
        rect: QRectF,
        *,
        color: QColor,
        point_size: int,
        bold: bool = False,
    ) -> None:
        del painter
        text_calls.append((text, rect, QColor(color), point_size, bold))

    monkeypatch.setattr(
        timeline_scene_module,
        "_paint_elided_text",
        record_elided_text,
    )
    text_image = QImage(
        int(scene_rect.width()) + 2,
        int(scene_rect.height()) + 2,
        QImage.Format.Format_ARGB32,
    )
    text_painter = QPainter(text_image)
    grid.paint(text_painter, None)
    text_painter.end()

    labels = {call[0] for call in text_calls}
    assert grid._snapshot.ruler.label in labels
    assert {track.label for track in tracks} <= labels
    assert len(text_calls) == 1 + len(grid._snapshot.ticks) + 2 * len(tracks)
    assert all(
        call[1].width() > 0 and call[1].height() > 0
        for call in text_calls
    )
    assert all(
        call[2]
        in (QColor(tokens.text_primary), QColor(tokens.text_secondary))
        for call in text_calls
    )


def test_linked_card_interactions_keep_video_primary(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF, Qt
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application

    scene = TimelineScene(_linked_view_model())
    video = scene._clip_items["clip-video-left"]
    scene.update_hover(video.rect().center())
    assert scene._grid_item is not None
    assert video._interaction_highlighted
    assert video._interaction_primary

    scene.clear_hover()
    scene.select_clip("clip-video-left")
    assert video.selection_visual_tokens == frozenset({"selected", "primary"})

    press = video.rect().center()
    assert scene.handle_mouse_press(press)
    assert scene.handle_mouse_move(QPointF(press.x() + 24, press.y()))
    assert {overlay.mode for overlay in scene._drag_overlay.clips} == {"move"}
    assert len(scene._drag_overlay.clips) == 1
    scene.cancel_active_drag()

    scene = TimelineScene(_linked_view_model())
    video = scene._clip_items["clip-video-left"]
    trim_point = QPointF(video.rect().left() + 1, video.rect().center().y())
    assert scene.handle_mouse_press(trim_point)
    assert scene.handle_mouse_move(
        QPointF(trim_point.x() + 20, trim_point.y())
    )
    assert {overlay.mode for overlay in scene._drag_overlay.clips} == {
        "trim_start"
    }
    assert len(scene._drag_overlay.clips) == 1
    scene.cancel_active_drag()


def test_timeline_grip_state_matrix_clears_transient_visuals(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.qt import timeline_scene as timeline_scene_module
    from movix.ui.qt.timeline_scene import _DragMode, TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    item = scene._clip_items["clip-video-left"]
    item._rect = QRectF(40, 20, 120, 80)
    item._base_rect = QRectF(item._rect)
    calls: list[tuple[str, bool, bool]] = []
    original_paint_edge_handle = (
        timeline_scene_module._TimelineClipItem._paint_edge_handle
    )

    def record_paint_edge_handle(
        clip_item: object,
        painter: QPainter,
        mode: _DragMode,
        *,
        active: bool,
        pressed: bool,
    ) -> None:
        calls.append((mode.value, active, pressed))
        original_paint_edge_handle(
            clip_item,
            painter,
            mode,
            active=active,
            pressed=pressed,
        )

    monkeypatch.setattr(
        timeline_scene_module._TimelineClipItem,
        "_paint_edge_handle",
        record_paint_edge_handle,
    )

    def paint_item() -> QImage:
        image = QImage(220, 140, QImage.Format.Format_ARGB32)
        image.fill(QColor("#010101"))
        painter = QPainter(image)
        item.paint(painter, None)
        painter.end()
        return image

    def difference(
        first: QImage,
        second: QImage,
        left: int,
        right: int,
        top: int,
        bottom: int,
    ) -> int:
        return sum(
            first.pixelColor(x, y) != second.pixelColor(x, y)
            for x in range(left, right)
            for y in range(top, bottom)
        )

    item.set_selection_visual(frozenset())
    item.set_interaction_visual(
        highlighted=False,
        primary=False,
        edge=None,
    )
    calls.clear()
    normal = paint_item()
    assert calls == []

    item.set_interaction_visual(
        highlighted=True,
        primary=True,
        edge=None,
    )
    calls.clear()
    card_hover = paint_item()
    assert calls == [
        ("trim_start", False, False),
        ("trim_end", False, False),
    ]
    assert difference(normal, card_hover, 36, 44, 45, 75) > 0
    assert difference(normal, card_hover, 156, 164, 45, 75) > 0

    item.set_interaction_visual(
        highlighted=True,
        primary=True,
        edge=_DragMode.TRIM_START,
    )
    calls.clear()
    edge_hover = paint_item()
    assert calls == [
        ("trim_start", True, False),
        ("trim_end", False, False),
    ]
    assert difference(card_hover, edge_hover, 36, 44, 42, 78) > 0
    assert difference(card_hover, edge_hover, 156, 164, 42, 78) == 0

    item.set_selection_visual(frozenset({"selected", "primary"}))
    item.set_interaction_visual(
        highlighted=False,
        primary=False,
        edge=None,
    )
    calls.clear()
    selected_only = paint_item()
    assert calls == []
    assert difference(normal, selected_only, 38, 39, 45, 75) == 0
    assert difference(normal, selected_only, 161, 162, 45, 75) == 0

    trim_point = QPointF(item.rect().left() + 1, item.rect().center().y())
    assert scene.handle_mouse_press(trim_point)
    calls.clear()
    pressed = paint_item()
    assert calls == [("trim_start", True, True)]
    assert difference(edge_hover, pressed, 36, 44, 38, 82) > 0

    assert scene.handle_mouse_move(
        QPointF(trim_point.x() + 20, trim_point.y())
    )
    item = scene._clip_items["clip-video-left"]
    calls.clear()
    active_trim = paint_item()
    assert calls == [("trim_start", True, True)]
    assert scene._drag_overlay.clips
    assert scene._drag_overlay.clips[0].mode == "trim_start"

    scene.cancel_active_drag()
    assert not scene.has_active_drag
    assert scene._drag_overlay.clips == ()
    item = scene._clip_items["clip-video-left"]
    calls.clear()
    paint_item()
    assert calls == []

    body_point = item.rect().center()
    assert scene.handle_mouse_press(body_point)
    assert scene.handle_mouse_move(QPointF(body_point.x() + 20, body_point.y()))
    item = scene._clip_items["clip-video-left"]
    calls.clear()
    move_drag = paint_item()
    assert calls == []
    assert scene._drag_overlay.clips
    assert scene._drag_overlay.clips[0].mode == "move"

    release_outside = QPointF(
        body_point.x(),
        item.rect().top() - 20,
    )
    assert scene.handle_mouse_release(release_outside) is None
    assert not scene.has_active_drag
    assert scene._drag_overlay.clips == ()
    item = scene._clip_items["clip-video-left"]
    assert not item._interaction_highlighted

    body_point = item.rect().center()
    scene.update_hover(body_point)
    assert item._interaction_highlighted
    scene.clear_hover()
    assert not item._interaction_highlighted

    assert scene.handle_mouse_press(body_point)
    assert scene.handle_mouse_move(QPointF(body_point.x() + 20, body_point.y()))
    scene.cancel_active_drag()
    assert not scene.has_active_drag
    assert scene._drag_overlay.clips == ()
    item = scene._clip_items["clip-video-left"]
    assert not item._interaction_highlighted


@pytest.mark.parametrize("horizontal_scale", (0.5, 1.0, 2.0))
def test_timeline_scene_card_edge_lane_is_zoom_invariant(
    qt_application: object,
    horizontal_scale: float,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QTransform
    from movix.ui.qt.timeline_view import TimelineView

    del qt_application
    view = TimelineView(_linked_view_model())
    view.setTransform(QTransform.fromScale(horizontal_scale, 1.0), False)
    scene = view.timeline_scene
    video = scene._clip_items["clip-video-left"]

    lane_half_width = 7 / horizontal_scale
    y = video.rect().center().y()
    for edge_x, expected_edge in (
        (video.rect().left(), "trim_start"),
        (video.rect().right(), "trim_end"),
    ):
        inside_lane = QPointF(
            edge_x + lane_half_width - 0.25 / horizontal_scale,
            y,
        )
        hit = scene._hit_test_at(inside_lane)
        assert hit is not None
        assert hit.item is video
        assert hit.edge is not None
        assert hit.edge.value == expected_edge
        assert scene.update_hover(inside_lane) == Qt.CursorShape.SizeHorCursor
        assert video._interaction_primary

        outside_lane = QPointF(
            edge_x + lane_half_width + 0.25 / horizontal_scale
            if expected_edge == "trim_end"
            else edge_x - lane_half_width - 0.25 / horizontal_scale,
            y,
        )
        assert scene._hit_test_at(outside_lane) is None

    assert scene.handle_mouse_press(video.rect().center())
    assert scene.selected_clip_id == "clip-video-left"
    assert video.selection_visual_tokens == frozenset({"selected", "primary"})
    scene.cancel_active_drag()


@pytest.mark.parametrize(
    "linked_left",
    (False, True),
    ids=("ordinary-left", "linked-card-left"),
)
@pytest.mark.parametrize("horizontal_scale", (0.5, 1.0, 2.0))
def test_timeline_adjacent_seam_tracks_entry_side_and_freezes_press(
    qt_application: object,
    linked_left: bool,
    horizontal_scale: float,
) -> None:
    assert qt_application is not None
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QTransform
    from movix.ui.qt.timeline_scene import _DragMode
    from movix.ui.qt.timeline_view import TimelineView

    view = TimelineView(_adjacent_view_model(linked_left=linked_left))
    view.setTransform(QTransform.fromScale(horizontal_scale, 1.0), False)
    scene = view.timeline_scene
    left_id = "clip-video-left" if linked_left else "clip-adjacent-left"
    right_id = "clip-adjacent-right"
    left = scene._clip_items[left_id]
    right = scene._clip_items[right_id]
    seam_x = left.rect().right()
    assert seam_x == pytest.approx(right.rect().left())
    y = left.rect().center().y()
    left_side = QPointF(seam_x - 1, y)
    center = QPointF(seam_x, y)
    right_side = QPointF(seam_x + 1, y)

    def assert_hit(
        point: QPointF,
        expected_item: object,
        expected_edge: _DragMode | None,
    ) -> None:
        hit = scene._hit_test_at(point)
        assert hit is not None
        assert hit.item is expected_item
        assert hit.edge is expected_edge

    scene.update_hover(left_side)
    assert_hit(left_side, left, _DragMode.TRIM_END)
    assert scene._hover_state is not None
    assert scene._hover_state.visual_key == left.visual_key
    assert scene._hover_state.edge is _DragMode.TRIM_END
    assert scene.update_hover(center) == Qt.CursorShape.SizeHorCursor
    assert_hit(center, left, _DragMode.TRIM_END)
    assert left._interaction_primary
    assert left._interaction_highlighted
    assert left._interaction_edge is _DragMode.TRIM_END
    assert not right._interaction_primary
    assert not right._interaction_highlighted

    assert scene.update_hover(right_side) == Qt.CursorShape.SizeHorCursor
    assert_hit(right_side, right, _DragMode.TRIM_START)
    assert right._interaction_primary
    assert right._interaction_highlighted
    assert right._interaction_edge is _DragMode.TRIM_START
    assert not left._interaction_primary
    assert not left._interaction_highlighted
    assert scene.update_hover(center) == Qt.CursorShape.SizeHorCursor
    assert_hit(center, right, _DragMode.TRIM_START)

    scene.update_hover(left_side)
    view.set_view_model(_adjacent_view_model(linked_left=linked_left))
    left = scene._clip_items[left_id]
    right = scene._clip_items[right_id]
    seam_x = left.rect().right()
    y = left.rect().center().y()
    left_side = QPointF(seam_x - 1, y)
    center = QPointF(seam_x, y)
    right_side = QPointF(seam_x + 1, y)
    replaced_center = scene._hit_test_at(center)
    assert replaced_center is not None
    assert replaced_center.edge is None

    scene.clear_hover()
    safe_center = scene._hit_test_at(center)
    assert safe_center is not None
    assert safe_center.edge is None
    assert scene.update_hover(center) == Qt.CursorShape.ArrowCursor

    scene.select_clip(left_id)
    scene.select_clip(
        right_id,
        modifiers=Qt.KeyboardModifier.ControlModifier,
    )
    left = scene._clip_items[left_id]
    right = scene._clip_items[right_id]
    seam_x = left.rect().right()
    y = left.rect().center().y()
    left_side = QPointF(seam_x - 1, y)
    center = QPointF(seam_x, y)
    right_side = QPointF(seam_x + 1, y)
    scene.clear_hover()
    unproven_center = scene._hit_test_at(center)
    assert unproven_center is not None
    assert unproven_center.edge is None
    assert scene.update_hover(center) == Qt.CursorShape.ArrowCursor
    scene.update_hover(left_side)
    assert_hit(left_side, left, _DragMode.TRIM_END)
    scene.update_hover(right_side)
    assert_hit(right_side, right, _DragMode.TRIM_START)

    assert scene.handle_mouse_press(center)
    assert scene._drag_state is not None
    assert scene._drag_state.visual_key == right.visual_key
    assert scene._drag_state.mode is _DragMode.TRIM_START
    right = scene._clip_items[right_id]
    assert right._interaction_primary
    assert right._interaction_edge is _DragMode.TRIM_START
    assert right._interaction_pressed
    assert not scene._clip_items[left_id]._interaction_primary

    assert_hit(left_side, right, _DragMode.TRIM_START)
    scene.handle_mouse_move(QPointF(seam_x - 40, y))
    overlay = scene._drag_overlay.clips
    assert len(overlay) == 1
    assert overlay[0].visual_key == right.visual_key
    assert overlay[0].mode == _DragMode.TRIM_START.value
    right = scene._clip_items[right_id]
    assert_hit(left_side, right, _DragMode.TRIM_START)
    assert scene.last_trim_start_intent is None

    scene.cancel_active_drag()
    assert scene._shared_seam_entry is None
    assert scene._last_hit_scene_x is None
    assert scene.last_trim_start_intent is None
    assert scene._drag_overlay.clips == ()

    scene.update_hover(left_side)
    assert scene.update_hover(center) == Qt.CursorShape.SizeHorCursor
    assert_hit(center, scene._clip_items[left_id], _DragMode.TRIM_END)


def test_modifier_selection_toggles_cards_and_never_selects_linked_audio_member(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    scene.select_clip("clip-video-left")
    scene.select_clip(
        "clip-audio-left",
        modifiers=Qt.KeyboardModifier.ControlModifier,
    )
    assert scene.selected_clip_id is None
    assert scene._selection_pointer_ids() == ()
    assert len(scene._clip_items) == 1

    unlinked_view_model = replace(
        _linked_view_model(),
        clips=tuple(
            replace(
                clip,
                av_link_id=None,
                linked_partner_clip_id=None,
                is_linked=False,
            )
            for clip in _linked_view_model().clips
        ),
    )
    scene.set_view_model(unlinked_view_model)
    scene.select_clip("clip-video-left")
    scene.select_clip(
        "clip-audio-left",
        modifiers=Qt.KeyboardModifier.ControlModifier,
    )
    assert scene._selection_pointer_ids() == (
        "clip-video-left",
        "clip-audio-left",
    )
    assert scene.selected_clip_id == "clip-audio-left"
    assert all(
        item.selection_visual_tokens == frozenset({"selected"})
        for clip_id, item in scene._clip_items.items()
        if clip_id == "clip-video-left"
    )
    assert scene._clip_items["clip-audio-left"].selection_visual_tokens == (
        frozenset({"selected", "primary"})
    )
    scene.select_clip(
        "clip-audio-left",
        modifiers=Qt.KeyboardModifier.ControlModifier,
    )
    assert scene._selection_pointer_ids() == ("clip-video-left",)
    assert scene.selected_clip_id == "clip-video-left"


def test_linked_companion_rejection_code_is_visible_on_video_card(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")

    del qt_application
    from movix.ui.qt.timeline_scene import TimelineScene

    scene = TimelineScene(_linked_view_model())
    assert scene._set_timeline_rejection_feedback(
        "clip-audio-left",
        "linked_companion_lock",
    )
    card = scene._clip_items["clip-video-left"]
    assert card.rejection_code == "linked_companion_lock"
    assert "Edit rejected: linked_companion_lock" in card._status_text()
    scene._clear_timeline_rejection_feedback()
    assert card.rejection_code is None


def test_narrow_clip_hit_lane_uses_nearest_edge_and_midpoint_is_body(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF, QRectF
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    item = scene._clip_items["clip-video-left"]
    narrow = QRectF(100, item.rect().top(), 8, item.rect().height())
    item._base_rect = narrow
    item._rect = narrow
    y = narrow.center().y()

    start_hit = scene._hit_test_at(QPointF(101, y))
    assert start_hit is not None and start_hit.edge is not None
    assert start_hit.edge.value == "trim_start"
    end_hit = scene._hit_test_at(QPointF(107, y))
    assert end_hit is not None and end_hit.edge is not None
    assert end_hit.edge.value == "trim_end"
    midpoint_hit = scene._hit_test_at(QPointF(104, y))
    assert midpoint_hit is not None
    assert midpoint_hit.item is item
    assert midpoint_hit.edge is None
    title_rect, status_rect = item._text_layout()
    assert title_rect.isEmpty()
    assert status_rect is None


@pytest.mark.parametrize("horizontal_scale", (0.5, 1.0, 2.0))
def test_timeline_grip_paint_is_logical_4x30(
    qt_application: object,
    horizontal_scale: float,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter
    from movix.ui.qt import timeline_scene as timeline_scene_module
    from movix.ui.qt.timeline_scene import _DragMode, TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    item = scene._clip_items["clip-video-left"]
    item._rect = QRectF(100, 20, 80, 60)
    background = QColor("#010101")

    image = QImage(320, 120, QImage.Format.Format_ARGB32)
    image.fill(background)
    painter = QPainter(image)
    painter.scale(horizontal_scale, 1.0)
    item._paint_edge_handle(
        painter,
        _DragMode.TRIM_START,
        active=False,
        pressed=False,
    )
    painter.end()
    grip_rect = timeline_scene_module._edge_grip_rect(
        item.rect(),
        _DragMode.TRIM_START,
        horizontal_scale=horizontal_scale,
        pressed=False,
    )
    assert grip_rect.width() == pytest.approx(4 / horizontal_scale)
    assert grip_rect.height() == pytest.approx(30)
    painted = {
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y) != background
    }
    assert painted
    expected_center_x = round(item.rect().left() * horizontal_scale)
    assert any(
        abs(x - expected_center_x) <= 3
        and round(grip_rect.top()) <= y <= round(grip_rect.bottom())
        for x, y in painted
    )


def test_timeline_move_waits_for_system_drag_threshold(
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QApplication
    from movix.ui.qt.timeline_scene import TimelineScene

    del qt_application
    scene = TimelineScene(_linked_view_model())
    item = scene._clip_items["clip-video-left"]
    press = item.rect().center()
    assert scene.handle_mouse_press(press)
    assert scene.has_active_drag
    below_threshold = QPointF(
        press.x() + max(1, QApplication.startDragDistance() - 1),
        press.y(),
    )
    assert scene.handle_mouse_move(below_threshold)
    assert scene.has_active_drag
    assert scene._render_envelope is not None
    assert scene._render_envelope.drag_overlay == _TimelineDragOverlay(())
    assert scene.handle_mouse_release(below_threshold) is None
    assert scene._drag_state is None
    assert scene.last_move_intent is None
