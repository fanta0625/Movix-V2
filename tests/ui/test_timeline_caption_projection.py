"""Pure projection tests for the Timeline caption cue visuals.

Every value here is produced by the pure ``movix.ui.viewmodel`` projection: no
Qt, no PySide6 and no Project mutation. They pin the exact frame/time to pixel
mapping, the lane geometry, the Track lock projection and the private
acceptance gate that decides whether a selected caption cue may be published.
"""

from __future__ import annotations

from dataclasses import fields
from fractions import Fraction

import pytest

from movix.core import CaptionCue, FrameRate, Time, TimeRange, TrackKind
from movix.ui.viewmodel import CaptionCueView, TimelineViewModel
from movix.ui.viewmodel import _timeline_render_projection as projection_module
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderCaptionCue,
    _TimelineRenderProjection,
    _TimelineRenderProjectionOwner,
    _TimelineRenderSnapshot,
)

from tests.core.support import make_scenario

_EDIT_RATE = FrameRate(25, 1)


def _scenario_with_cues(*, locked: bool = False, cues=None):
    scenario = make_scenario(edit_rate=_EDIT_RATE)
    track = scenario.caption_track
    payload = track.caption
    assert payload is not None
    scenario.editor.replace_caption(
        track.id,
        payload.with_cues(
            (
                CaptionCue(
                    "cue-a",
                    "First cue",
                    TimeRange.from_start_end(
                        Time.frames(25, _EDIT_RATE),
                        Time.frames(50, _EDIT_RATE),
                    ),
                ),
                CaptionCue(
                    "cue-b",
                    "Second cue",
                    TimeRange.from_start_end(
                        Time.frames(100, _EDIT_RATE),
                        Time.frames(125, _EDIT_RATE),
                    ),
                ),
            )
            if cues is None
            else cues
        ),
    )
    if locked:
        scenario.editor.set_track_locked(track.id, True)
    return scenario


def _view_model(scenario, **kwargs) -> TimelineViewModel:
    return TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=_EDIT_RATE,
        **kwargs,
    )


def _cue_by_id(view_model: TimelineViewModel, cue_id: str) -> CaptionCueView:
    return next(cue for cue in view_model.caption_cues if cue.id == cue_id)


def _owner() -> _TimelineRenderProjectionOwner:
    return _TimelineRenderProjectionOwner(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=0,
    )


def _publish_kwargs(owner, **overrides):
    kwargs = {
        "tab_id": "tab-1",
        "session_id": "session-1",
        "runtime_id": "runtime-1",
        "runtime_generation": 0,
        "tab_revision": 0,
        "session_revision": 0,
        "project_revision": 0,
        "runtime_revision": 0,
        "selection_correlation": "selection-0",
        "selected_clip_ids": (),
        "primary_clip_id": None,
        "expected_renderer_epoch": owner.renderer_epoch,
        "expected_render_generation": owner.render_generation,
    }
    kwargs.update(overrides)
    return kwargs


def test_caption_cue_geometry_uses_exact_time_and_fraction() -> None:
    scenario = _scenario_with_cues()
    view_model = _view_model(
        scenario,
        pixels_per_second=50,
        track_height=64,
        track_gap=4,
        ruler_height=32,
    )

    cue = _cue_by_id(view_model, "cue-a")
    assert cue.track_id == scenario.caption_track.id
    assert cue.start == Time.frames(25, _EDIT_RATE)
    assert cue.duration == Time.frames(25, _EDIT_RATE)
    # 1s..2s at 50 px/s is exactly 50 px wide starting at 50 px.
    assert cue.x == Fraction(50, 1)
    assert cue.width == Fraction(50, 1)
    assert isinstance(cue.x, Fraction)
    assert cue.label == "First cue"


def test_caption_cue_geometry_stays_inside_its_own_lane() -> None:
    scenario = _scenario_with_cues()
    view_model = _view_model(scenario, track_height=64, track_gap=4)
    caption_track = next(
        track for track in view_model.tracks if track.kind is TrackKind.CAPTION
    )

    for cue in view_model.caption_cues:
        assert cue.track_index == caption_track.index
        assert cue.y >= caption_track.y
        assert cue.y + cue.height <= caption_track.y + caption_track.height
    # The caption lane is the shortest lane; the cue keeps a visible gap at both
    # edges and is never taller than the lane itself.
    assert caption_track.height == 48
    assert view_model.caption_cues[0].height == 36
    assert view_model.caption_cues[0].y == caption_track.y + 6


def test_caption_cue_geometry_follows_a_small_lane_safely() -> None:
    scenario = _scenario_with_cues()
    view_model = _view_model(scenario, track_height=8, track_gap=0)
    caption_track = next(
        track for track in view_model.tracks if track.kind is TrackKind.CAPTION
    )
    cue = view_model.caption_cues[0]
    assert caption_track.height == 1
    assert cue.height == 1
    assert cue.y == caption_track.y


def test_caption_cue_projects_the_owning_track_lock() -> None:
    scenario = _scenario_with_cues(locked=True)
    view_model = _view_model(scenario)
    assert all(cue.locked for cue in view_model.caption_cues)
    assert next(
        track for track in view_model.tracks if track.kind is TrackKind.CAPTION
    ).locked


def test_caption_track_without_cues_projects_no_cue_visuals() -> None:
    scenario = make_scenario(edit_rate=_EDIT_RATE)
    view_model = _view_model(scenario)
    assert view_model.caption_cues == ()


def test_render_snapshot_projects_validated_cue_visuals() -> None:
    scenario = _scenario_with_cues()
    projection = _TimelineRenderProjection(
        _view_model(scenario, pixels_per_second=50)
    )
    snapshot = projection.snapshot

    assert tuple(cue.visual_key for cue in snapshot.caption_cues) == (
        "cue-00000000",
        "cue-00000001",
    )
    first = snapshot.caption_cues[0]
    assert isinstance(first, _TimelineRenderCaptionCue)
    assert first.start == Time.frames(25, _EDIT_RATE)
    assert first.duration == Time.frames(25, _EDIT_RATE)
    assert first.geometry.x == Fraction(50, 1)
    assert first.geometry.width == Fraction(50, 1)
    assert first.label == "First cue"
    assert first.theme_token == "brand_violet"
    assert first.locked is False
    assert first.z_order > 0
    # The leaf payload stays inside the lane of its own Track.
    track = next(
        item
        for item in snapshot.tracks
        if item.visual_key == first.track_visual_key
    )
    assert track.track_kind == TrackKind.CAPTION.value
    assert track.geometry.y <= first.geometry.y
    assert (
        first.geometry.y + first.geometry.height
        <= track.geometry.y + track.geometry.height
    )


def test_render_snapshot_cue_payload_is_leaf_safe() -> None:
    scenario = _scenario_with_cues()
    snapshot = _TimelineRenderProjection(_view_model(scenario)).snapshot
    cue_fields = {field.name for field in fields(_TimelineRenderCaptionCue)}
    assert "track_id" not in cue_fields
    assert "cue_id" not in cue_fields
    for cue in snapshot.caption_cues:
        dumped = repr(cue)
        assert "cue-a" not in dumped
        assert "cue-b" not in dumped
        assert "track-s1" not in dumped


def test_render_snapshot_rejects_a_malformed_cue_collection() -> None:
    scenario = _scenario_with_cues()
    snapshot = _TimelineRenderProjection(_view_model(scenario)).snapshot
    cue = snapshot.caption_cues[0]
    with pytest.raises(TypeError):
        _TimelineRenderSnapshot(
            content_width=snapshot.content_width,
            content_height=snapshot.content_height,
            playhead=snapshot.playhead,
            ruler=snapshot.ruler,
            tracks=snapshot.tracks,
            ticks=snapshot.ticks,
            clips=snapshot.clips,
            cards=snapshot.cards,
            resource_visuals=snapshot.resource_visuals,
            caption_cues=[cue],
        )
    with pytest.raises(ValueError):
        _TimelineRenderSnapshot(
            content_width=snapshot.content_width,
            content_height=snapshot.content_height,
            playhead=snapshot.playhead,
            ruler=snapshot.ruler,
            tracks=snapshot.tracks,
            ticks=snapshot.ticks,
            clips=snapshot.clips,
            cards=snapshot.cards,
            resource_visuals=snapshot.resource_visuals,
            caption_cues=(cue, cue),
        )
    with pytest.raises(ValueError):
        _TimelineRenderCaptionCue(
            visual_key="cue-00000009",
            track_visual_key="track-00000002",
            label="Zero length",
            start=Time.frames(25, _EDIT_RATE),
            duration=Time.zero(),
            geometry=cue.geometry,
            locked=False,
            theme_token="brand_violet",
            z_order=cue.z_order,
        )


def test_caption_cue_target_resolver_keeps_the_edit_identity_private() -> None:
    scenario = _scenario_with_cues()
    projection = _TimelineRenderProjection(_view_model(scenario))
    visual_key = projection.snapshot.caption_cues[0].visual_key

    target = projection._resolve_caption_cue_target(visual_key)
    assert target.track_id == scenario.caption_track.id
    assert target.cue_id == "cue-a"
    assert target.start == Time.frames(25, _EDIT_RATE)
    assert target.duration == Time.frames(25, _EDIT_RATE)
    assert target.locked is False
    assert projection._resolve_caption_cue_visual_key("cue-a") == visual_key
    with pytest.raises(KeyError):
        projection._resolve_caption_cue_target("cue-99999999")


def test_owner_publishes_the_selected_caption_cue_key() -> None:
    scenario = _scenario_with_cues()
    view_model = _view_model(scenario)
    owner = _owner()

    envelope = owner.publish_view_model(
        view_model, caption_cue_id="cue-a", **_publish_kwargs(owner)
    )
    assert envelope is not None
    assert envelope.caption_selection == "cue-00000000"
    assert owner.caption_selection == "cue-00000000"

    # A cue id the current projection does not render can never be published as
    # a selected leaf value.
    envelope = owner.publish_view_model(
        view_model,
        caption_cue_id="cue-missing",
        **_publish_kwargs(owner, project_revision=1),
    )
    assert envelope is not None
    assert envelope.caption_selection is None


def test_publish_selection_moves_only_the_caption_selection() -> None:
    scenario = _scenario_with_cues()
    view_model = _view_model(scenario)
    owner = _owner()
    owner.publish_view_model(view_model, **_publish_kwargs(owner))

    envelope = owner.publish_selection(
        caption_cue_id="cue-b", **_publish_kwargs(owner)
    )
    assert envelope is not None
    assert envelope.caption_selection == "cue-00000001"
    # The Clip selection collection is untouched by a caption cue selection.
    assert envelope.selection_visual.clips == ()


def test_publish_selection_requires_the_current_render_generation() -> None:
    scenario = _scenario_with_cues()
    view_model = _view_model(scenario)
    owner = _owner()
    first = owner.publish_view_model(view_model, **_publish_kwargs(owner))
    assert first is not None

    stale = owner.publish_selection(
        caption_cue_id="cue-a",
        **_publish_kwargs(
            owner,
            expected_render_generation=first.render_generation - 1,
        ),
    )
    assert stale is None


def test_republish_drops_a_selection_whose_cue_disappeared() -> None:
    scenario = _scenario_with_cues()
    owner = _owner()
    owner.publish_view_model(
        _view_model(scenario),
        caption_cue_id="cue-a",
        **_publish_kwargs(owner),
    )

    remaining = (
        CaptionCue(
            "cue-b",
            "Second cue",
            TimeRange.from_start_end(
                Time.frames(100, _EDIT_RATE),
                Time.frames(125, _EDIT_RATE),
            ),
        ),
    )
    trimmed = _scenario_with_cues(cues=remaining)
    envelope = owner.publish_view_model(
        _view_model(trimmed),
        caption_cue_id="cue-a",
        **_publish_kwargs(owner, project_revision=1),
    )
    assert envelope is not None
    assert tuple(
        cue.visual_key for cue in envelope.snapshot.caption_cues
    ) == ("cue-00000001",)
    assert envelope.caption_selection is None


def test_cue_visual_keys_are_stable_across_a_republish() -> None:
    scenario = _scenario_with_cues()
    owner = _owner()
    first = owner.publish_view_model(
        _view_model(scenario), **_publish_kwargs(owner)
    )
    second = owner.publish_view_model(
        _view_model(scenario), **_publish_kwargs(owner, project_revision=1)
    )
    assert first is not None and second is not None
    assert tuple(cue.visual_key for cue in first.snapshot.caption_cues) == tuple(
        cue.visual_key for cue in second.snapshot.caption_cues
    )
    assert (
        second.snapshot.caption_cues[0].geometry
        == first.snapshot.caption_cues[0].geometry
    )


def test_revoke_clears_the_caption_selection() -> None:
    scenario = _scenario_with_cues()
    owner = _owner()
    owner.publish_view_model(
        _view_model(scenario),
        caption_cue_id="cue-a",
        **_publish_kwargs(owner),
    )
    owner.revoke()
    assert owner.caption_selection is None
    assert owner.projection is None


def test_snapshot_default_keeps_the_cue_collection_closed() -> None:
    scenario = _scenario_with_cues()
    snapshot = _TimelineRenderProjection(_view_model(scenario)).snapshot
    assert projection_module._TimelineRenderSnapshot.__dataclass_fields__[
        "caption_cues"
    ].default == ()
    assert isinstance(snapshot.caption_cues, tuple)


def test_qml_caption_cue_payload_is_leaf_safe() -> None:
    pytest.importorskip("PySide6")
    from movix.ui.qt._timeline_quick_adapter import _qml_caption_cues

    scenario = _scenario_with_cues()
    snapshot = _TimelineRenderProjection(_view_model(scenario)).snapshot
    payload = _qml_caption_cues(
        snapshot.caption_cues,
        selected_visual_key="cue-00000001",
    )
    assert set(payload[0]) == {
        "cueKey",
        "trackKey",
        "label",
        "x",
        "y",
        "width",
        "height",
        "locked",
        "selected",
        "themeToken",
        "layerZ",
        # The shared leaf rectangle channel now carries an explicit object kind
        # so a graphics object and a caption cue stay distinguishable.
        "kind",
        # A placed transition additionally reports the exact persisted duration
        # the Inspector shows; every other overlay leaves it empty.
        "durationLabel",
    }
    assert payload[0]["selected"] is False
    assert payload[1]["selected"] is True
    # A caption cue carries no seam duration.
    assert {entry["durationLabel"] for entry in payload} == {""}
    # Caption lane payloads identify themselves as caption cues.
    assert {entry["kind"] for entry in payload} == {"caption_cue"}
    # Only opaque keys, geometry and closed tokens reach QML.
    for entry in payload:
        assert "cue-a" not in repr(entry)
        assert "track-s1" not in repr(entry)
