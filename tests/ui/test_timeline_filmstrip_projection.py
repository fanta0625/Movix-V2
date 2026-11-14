from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineFilmstripSample,
    _TimelineFilmstripVisual,
    _TimelineRenderProjection,
    _TimelineRenderProjectionOwner,
    _TimelineViewportPayload,
)

from tests.core.support import local_media_target, make_empty_project, insert_media_clip


pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _filmstrip_project():
    project = make_empty_project(
        name="Filmstrip",
        project_id="filmstrip-project",
        edit_rate=FrameRate(25, 1),
    )
    project.add_asset(
        asset_id="asset-a",
        name="asset-a",
        semantic_media_target=local_media_target("media/asset-a.mov"),
        streams=(
            VideoStream(
                id="stream-a",
                duration=Time.seconds(20),
                frame_rate=FrameRate(25, 1),
            ),
            AudioStream(
                id="stream-audio",
                duration=Time.seconds(20),
                sample_rate=48_000,
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    video = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-a",
        track_id=video.id,
        asset_id="asset-a",
        stream_id="stream-a",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
    )
    insert_media_clip(editor, editor.project,
        clip_id="clip-gap",
        track_id=video.id,
        asset_id="asset-a",
        stream_id="stream-a",
        at=Time.seconds(8),
        source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
    )
    insert_media_clip(editor, editor.project,
        clip_id="clip-text",
        track_id=editor.add_track(
            track_id="track-s1", name="S1", kind=TrackKind.MEDIA
        ).id,
        asset_id="asset-a",
        stream_id="stream-audio",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(6)),
    )
    return project


def _view_model(project) -> TimelineViewModel:
    return TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=100,
    )


def _projection(
    project,
    *,
    scale: Fraction = Fraction(1, 1),
    offset_x: Fraction = Fraction(0, 1),
    offset_y: Fraction = Fraction(0, 1),
    viewport_width: Fraction = Fraction(800, 1),
) -> _TimelineRenderProjection:
    projection = _TimelineRenderProjection(_view_model(project))
    payload = _TimelineViewportPayload(
        horizontal_scale=scale,
        offset=(offset_x, offset_y),
        logical_viewport_size=(viewport_width, Fraction(360, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(
            Time.seconds(offset_x / 100),
            Time.seconds((offset_x + viewport_width) / 100),
        ),
    )
    return projection._with_viewport(payload)


def test_filmstrip_plan_covers_only_visible_video_cards() -> None:
    projection = _projection(_filmstrip_project())
    plans = projection._filmstrip_plans
    cards = {card.visual_key: card for card in projection.snapshot.cards}
    assert set(plans) == {"clip-00000000", "clip-00000001"}
    assert plans["clip-00000000"].primary_clip_id == "clip-a"
    assert "clip-00000002" not in plans
    assert cards["clip-00000000"].role == "video"
    audio_card = next(
        card for card in projection.snapshot.cards
        if card.visual_key == "clip-00000002"
    )
    assert audio_card.role != "video"
    assert audio_card.visual_key not in plans

    visuals = projection.snapshot.filmstrip_visuals
    assert tuple(value.card_visual_key for value in visuals) == tuple(
        sorted(plans)
    )
    assert all(
        sample.state == "pending" and sample.token == ""
        for value in visuals
        for sample in value.samples
    )


def test_filmstrip_plan_skips_cards_outside_visible_content_window() -> None:
    projection = _projection(
        _filmstrip_project(),
        offset_x=Fraction(750, 1),
    )
    plans = projection._filmstrip_plans
    assert plans["clip-00000000"].cells == ()
    assert plans["clip-00000001"].cells


def test_scroll_keeps_same_sampling_positions_at_same_zoom() -> None:
    project = _filmstrip_project()
    first = _projection(project, offset_x=Fraction(0, 1))
    second = _projection(project, offset_x=Fraction(100, 1))
    assert first._filmstrip_plans and second._filmstrip_plans
    first_cells = {
        (cell.local_x, cell.timeline_time)
        for cell in first._filmstrip_plans["clip-00000000"].cells
    }
    second_cells = {
        (cell.local_x, cell.timeline_time)
        for cell in second._filmstrip_plans["clip-00000000"].cells
    }
    shared = {cell[0] for cell in first_cells} & {cell[0] for cell in second_cells}
    assert shared
    for local_x in shared:
        first_time = next(
            time for x, time in first_cells if x == local_x
        )
        second_time = next(
            time for x, time in second_cells if x == local_x
        )
        assert first_time == second_time


def test_zoom_resamples_filmstrip_cells() -> None:
    project = _filmstrip_project()
    dense = _projection(project, scale=Fraction(2, 1))
    sparse = _projection(project, scale=Fraction(1, 2))
    dense_cells = dense._filmstrip_plans["clip-00000000"].cells
    sparse_cells = sparse._filmstrip_plans["clip-00000000"].cells
    assert len(dense_cells) > len(sparse_cells)
    assert dense_cells[0].local_width < sparse_cells[0].local_width
    assert (
        dense._filmstrip_plans["clip-00000000"].sample_width_pixels
        == sparse._filmstrip_plans["clip-00000000"].sample_width_pixels
    )


def test_filmstrip_cells_stay_inside_clip_timeline_range() -> None:
    projection = _projection(_filmstrip_project(), scale=Fraction(4, 1))
    clip = next(
        clip
        for clip in projection.snapshot.cards
        if clip.visual_key == "clip-00000000"
    )
    assert clip is not None
    for cell in projection._filmstrip_plans["clip-00000000"].cells:
        assert Time.seconds(1) <= cell.timeline_time
        assert cell.timeline_time <= Time.seconds(1) + Time.seconds(4) - Time(
            1, 25
        )


def test_occluded_clip_keeps_its_own_filmstrip_plan() -> None:
    project = _filmstrip_project()
    editor = project.edit_timeline(project.timeline.id)
    project.add_asset(
        asset_id="asset-b",
        name="asset-b",
        semantic_media_target=local_media_target("media/asset-b.mov"),
        streams=(
            VideoStream(
                id="stream-b",
                duration=Time.seconds(20),
                frame_rate=FrameRate(25, 1),
            ),
        ),
    )
    top = editor.add_track(track_id="track-v2", name="V2", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-top",
        track_id=top.id,
        asset_id="asset-b",
        stream_id="stream-b",
        at=Time.seconds(1),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    projection = _projection(project)
    plans = projection._filmstrip_plans
    under = next(
        plan
        for plan in plans.values()
        if plan.primary_clip_id == "clip-a"
    )
    top_plan = next(
        plan
        for plan in plans.values()
        if plan.primary_clip_id == "clip-top"
    )
    assert under.asset_id == "asset-a"
    assert top_plan.asset_id == "asset-b"
    assert under.cells and top_plan.cells


def test_publish_filmstrip_accepts_matching_plan_and_rejects_drift() -> None:
    project = _filmstrip_project()
    view_model = _view_model(project)
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-film",
        session_id="session-film",
        runtime_id="runtime-film",
        runtime_generation=1,
    )
    envelope = owner.publish_view_model(
        view_model,
        tab_id="tab-film",
        session_id="session-film",
        runtime_id="runtime-film",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-film",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(1, 1),
        offset=(Fraction(0, 1), Fraction(0, 1)),
        logical_viewport_size=(Fraction(800, 1), Fraction(360, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(Time.zero(), Time.seconds(8)),
    )
    envelope = owner.publish_viewport(
        payload,
        tab_id="tab-film",
        session_id="session-film",
        runtime_id="runtime-film",
        runtime_generation=1,
        current_tab_id="tab-film",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    plans = owner.projection._filmstrip_plans
    assert plans

    def visuals(token: str) -> tuple[_TimelineFilmstripVisual, ...]:
        return tuple(
            _TimelineFilmstripVisual(
                card_visual_key=key,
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
            for key, plan in sorted(plans.items())
        )

    accepted = owner.publish_filmstrip(
        visuals("sample-token-1"),
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert accepted is not None
    assert accepted.snapshot.filmstrip_visuals[0].samples[0].token == (
        "sample-token-1"
    )

    drifted = tuple(
        _TimelineFilmstripVisual(
            card_visual_key=value.card_visual_key,
            samples=tuple(
                _TimelineFilmstripSample(
                    token="sample-token-1",
                    state="ready",
                    local_x=sample.local_x + Fraction(1, 1),
                    local_width=sample.local_width,
                    sample_key=sample.sample_key,
                )
                for sample in value.samples
            ),
        )
        for value in accepted.snapshot.filmstrip_visuals
    )
    rejected = owner.publish_filmstrip(
        drifted,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert rejected is None
    assert owner.envelope.snapshot.filmstrip_visuals == (
        accepted.snapshot.filmstrip_visuals
    )


def test_filmstrip_sample_validation_is_closed() -> None:
    with pytest.raises(ValueError):
        _TimelineFilmstripSample(
            token="",
            state="ready",
            local_x=Fraction(0),
            local_width=Fraction(1),
            sample_key="cell-1",
        )
    with pytest.raises(ValueError):
        _TimelineFilmstripSample(
            token="t",
            state="pending",
            local_x=Fraction(0),
            local_width=Fraction(1),
            sample_key="cell-1",
        )
    with pytest.raises(ValueError):
        _TimelineFilmstripSample(
            token="",
            state="other",
            local_x=Fraction(0),
            local_width=Fraction(1),
            sample_key="cell-1",
        )
    with pytest.raises(ValueError):
        _TimelineFilmstripSample(
            token="",
            state="pending",
            local_x=Fraction(0),
            local_width=Fraction(1),
            sample_key="",
        )
    with pytest.raises(ValueError):
        _TimelineFilmstripVisual(
            card_visual_key="clip-00000000",
            samples=(
                _TimelineFilmstripSample(
                    token="",
                    state="pending",
                    local_x=Fraction(0),
                    local_width=Fraction(0),
                    sample_key="cell-1",
                ),
            ),
        )


def test_filmstrip_plan_skips_vertically_hidden_tracks() -> None:
    from movix.core import TimeRange

    project = _filmstrip_project()
    editor = project.edit_timeline(project.timeline.id)
    project.add_asset(
        asset_id="asset-b",
        name="asset-b",
        semantic_media_target=local_media_target("media/asset-b.mov"),
        streams=(
            VideoStream(
                id="stream-b",
                duration=Time.seconds(20),
                frame_rate=FrameRate(25, 1),
            ),
        ),
    )
    top = editor.add_track(track_id="track-v2", name="V2", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-top",
        track_id=top.id,
        asset_id="asset-b",
        stream_id="stream-b",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )

    full = _projection(project)
    assert {
        plan.primary_clip_id for plan in full._filmstrip_plans.values()
    } == {"clip-a", "clip-gap", "clip-top"}

    # The display projects the canonical layer order, so the newest video
    # layer (``track-v2``) is the first lane. Scrolling just past its lane (it
    # starts below the ruler and the reserved new-Track band, ``TE-REQ-156``)
    # hides its cards, so they stop spending sample work even though they are
    # horizontally visible.
    first_lane = full.snapshot.tracks[0]
    below_first_lane = first_lane.geometry.y + first_lane.geometry.height
    scrolled = _projection(project, offset_y=Fraction(below_first_lane))
    assert {
        plan.primary_clip_id
        for plan in scrolled._filmstrip_plans.values()
    } == {"clip-a", "clip-gap"}


def _long_clip_project():
    project = make_empty_project(
        name="Grid",
        project_id="grid-project",
        edit_rate=FrameRate(25, 1),
    )
    project.add_asset(
        asset_id="asset-g",
        name="asset-g",
        semantic_media_target=local_media_target("media/asset-g.mov"),
        streams=(
            VideoStream(
                id="stream-g",
                duration=Time.seconds(30),
                frame_rate=FrameRate(25, 1),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(editor, editor.project,
        clip_id="clip-g",
        track_id=track.id,
        asset_id="asset-g",
        stream_id="stream-g",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(2), Time.seconds(10)),
    )
    return project, editor


def _cell_source_starts(project, clip_id: str) -> set[Fraction]:
    projection = _projection(project, viewport_width=Fraction(2400, 1))
    key = projection._resolve_visual_key(clip_id)
    plan = projection._filmstrip_plans[key]
    clip = project.timeline.get_clip(clip_id)
    source_start = clip.elements[0].source_range.start.to_fraction()
    starts = set()
    for cell in plan.cells:
        starts.add(source_start + cell.local_x / 100)
    return starts


def test_source_anchored_grid_is_stable_across_left_trim() -> None:
    project, editor = _long_clip_project()
    base = _cell_source_starts(project, "clip-g")
    assert len(base) >= 4

    # Left trim inward: source_start and timeline_start both move, but the
    # source-anchored grid keeps every remaining cell at the same source time.
    # Only the clipped first partial cell can be a new time.
    editor.trim_clip_start("clip-g", Time.seconds(2))
    trimmed = _cell_source_starts(project, "clip-g")
    assert len(trimmed) >= 3
    assert len(trimmed - base) <= 1
    assert len(trimmed & base) >= 3


def test_source_anchored_grid_drops_only_the_shortened_tail() -> None:
    project, editor = _long_clip_project()
    base = _cell_source_starts(project, "clip-g")

    editor.trim_clip_end("clip-g", Time.seconds(8))
    shortened = _cell_source_starts(project, "clip-g")
    assert shortened
    assert shortened <= base

    # Extending again adds new cells beyond the old tail without moving the
    # retained ones.
    editor.trim_clip_end("clip-g", Time.seconds(14))
    extended = _cell_source_starts(project, "clip-g")
    assert shortened <= extended
    assert extended - base

def _ready_visuals(
    projection: _TimelineRenderProjection,
) -> tuple[_TimelineFilmstripVisual, ...]:
    """Mark every planned cell ready with a source-identity token."""

    visuals = []
    for card_key, plan in sorted(projection._filmstrip_plans.items()):
        samples = []
        for cell in plan.cells:
            samples.append(
                _TimelineFilmstripSample(
                    token=f"fs-{card_key}-{cell.source_time.to_fraction()}",
                    state="ready",
                    local_x=cell.local_x,
                    local_width=cell.local_width,
                    sample_key=cell.sample_key,
                )
            )
        visuals.append(
            _TimelineFilmstripVisual(
                card_visual_key=card_key,
                samples=tuple(samples),
            )
        )
    return tuple(visuals)


def _ready_tokens(
    projection: _TimelineRenderProjection | None,
) -> dict[str, Time]:
    """Map each ready token to the exact source time it currently samples."""

    if projection is None:
        return {}
    visuals = {
        value.card_visual_key: value
        for value in projection.snapshot.filmstrip_visuals
    }
    tokens: dict[str, Time] = {}
    for card_key, plan in projection._filmstrip_plans.items():
        visual = visuals.get(card_key)
        if visual is None or len(visual.samples) != len(plan.cells):
            continue
        for cell, sample in zip(plan.cells, visual.samples):
            if sample.state != "ready":
                continue
            tokens[sample.token] = cell.source_time
    return tokens


def _owner() -> _TimelineRenderProjectionOwner:
    return _TimelineRenderProjectionOwner(
        tab_id="tab-film",
        session_id="session-film",
        runtime_id="runtime-film",
        runtime_generation=1,
    )


def _republish(
    owner: _TimelineRenderProjectionOwner,
    project,
    *,
    revision: int,
    offset_x: Fraction = Fraction(0, 1),
    scale: Fraction = Fraction(1, 1),
    dpr: Fraction = Fraction(1, 1),
) -> None:
    envelope = owner.publish_view_model(
        _view_model(project),
        tab_id="tab-film",
        session_id="session-film",
        runtime_id="runtime-film",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=revision,
        runtime_revision=revision,
        selection_correlation=f"selection-film-{revision}",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    envelope = owner.publish_viewport(
        _TimelineViewportPayload(
            horizontal_scale=scale,
            offset=(offset_x, Fraction(0, 1)),
            logical_viewport_size=(Fraction(800, 1), Fraction(360, 1)),
            normalized_dpr=dpr,
            visible_time_range=TimeRange(
                Time.seconds(offset_x / 100),
                Time.seconds((offset_x + 800) / 100),
            ),
        ),
        tab_id="tab-film",
        session_id="session-film",
        runtime_id="runtime-film",
        runtime_generation=1,
        current_tab_id="tab-film",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None


def _publish_ready(owner: _TimelineRenderProjectionOwner) -> None:
    projection = owner.projection
    assert projection is not None
    accepted = owner.publish_filmstrip(
        _ready_visuals(projection),
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert accepted is not None


def test_scroll_carries_over_ready_samples_by_source_identity() -> None:
    project = _filmstrip_project()
    first = _projection(project, offset_x=Fraction(0, 1))
    first = first._with_filmstrip_visuals(_ready_visuals(first))
    source_times = _ready_tokens(first)
    assert source_times

    scrolled = first._with_viewport(
        _TimelineViewportPayload(
            horizontal_scale=Fraction(1, 1),
            offset=(Fraction(200, 1), Fraction(0, 1)),
            logical_viewport_size=(Fraction(800, 1), Fraction(360, 1)),
            normalized_dpr=Fraction(1, 1),
            visible_time_range=TimeRange(Time.seconds(2), Time.seconds(10)),
        )
    )
    carried = _ready_tokens(scrolled)
    # Overlapping cells keep their exact accepted token and source time, and
    # are never republished as pending.
    assert carried
    assert set(carried) <= set(source_times)
    for token, source_time in carried.items():
        assert source_times[token] == source_time


def test_move_carries_over_ready_samples_by_source_identity() -> None:
    project = _filmstrip_project()
    owner = _owner()
    _republish(owner, project, revision=0)
    _publish_ready(owner)
    before = _ready_tokens(owner.projection)

    editor = project.edit_timeline(project.timeline.id)
    editor.move_clip("clip-a", target_track_id="track-v1", at=Time.seconds(3))
    _republish(owner, project, revision=1)
    after = _ready_tokens(owner.projection)

    # Source mapping is unchanged, so every cell keeps its identity even
    # though the Clip and its cells moved on the Timeline.
    assert before
    assert set(after) == set(before)
    for token, source_time in after.items():
        assert before[token] == source_time


def test_left_trim_carries_over_in_range_ready_samples() -> None:
    project, editor = _long_clip_project()
    owner = _owner()
    _republish(owner, project, revision=0)
    _publish_ready(owner)
    before = _ready_tokens(owner.projection)

    editor.trim_clip_start("clip-g", Time.seconds(2))
    _republish(owner, project, revision=1)
    after = _ready_tokens(owner.projection)

    assert before
    assert after
    carried = set(after) & set(before)
    assert carried
    for token in carried:
        assert after[token] == before[token]


def test_slip_carries_over_still_in_range_ready_samples() -> None:
    project, editor = _long_clip_project()
    owner = _owner()
    _republish(owner, project, revision=0)
    _publish_ready(owner)
    before = _ready_tokens(owner.projection)

    editor.slip_clip("clip-g", Time.seconds(1))
    _republish(owner, project, revision=1)
    after = _ready_tokens(owner.projection)

    assert before
    assert after
    carried = set(after) & set(before)
    assert carried
    for token in carried:
        assert after[token] == before[token]


def test_zoom_does_not_publish_stale_ready_samples() -> None:
    project = _filmstrip_project()
    first = _projection(project, offset_x=Fraction(0, 1))
    first = first._with_filmstrip_visuals(_ready_visuals(first))
    before = _ready_tokens(first)
    assert before

    zoomed = first._with_viewport(
        _TimelineViewportPayload(
            horizontal_scale=Fraction(2, 1),
            offset=(Fraction(0, 1), Fraction(0, 1)),
            logical_viewport_size=(Fraction(800, 1), Fraction(360, 1)),
            normalized_dpr=Fraction(1, 1),
            visible_time_range=TimeRange(Time.zero(), Time.seconds(8)),
        )
    )
    after = _ready_tokens(zoomed)
    assert not (set(after) & set(before))


def test_dpr_change_does_not_publish_stale_ready_samples() -> None:
    project = _filmstrip_project()
    owner = _owner()
    _republish(owner, project, revision=0)
    _publish_ready(owner)
    before = _ready_tokens(owner.projection)
    assert before

    _republish(owner, project, revision=0, dpr=Fraction(2, 1))
    after = _ready_tokens(owner.projection)
    # A different generation spec is a different sample identity.
    assert not (set(after) & set(before))


def _clip_keys(owner: _TimelineRenderProjectionOwner) -> dict[str, str]:
    projection = owner.projection
    assert projection is not None
    return dict(projection._visual_keys_by_clip_id)


def _insert_front_clip(project) -> None:
    editor = project.edit_timeline(project.timeline.id)
    insert_media_clip(editor, editor.project,
        clip_id="clip-front",
        track_id="track-v1",
        asset_id="asset-a",
        stream_id="stream-a",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
    )


def test_inserting_a_clip_ahead_keeps_existing_clip_identities() -> None:
    project = _filmstrip_project()
    owner = _owner()
    _republish(owner, project, revision=0)
    before = _clip_keys(owner)

    _insert_front_clip(project)
    _republish(owner, project, revision=1)
    after = _clip_keys(owner)

    # Positional keys would renumber every later Clip; the registry keeps the
    # same opaque key for every Clip that did not change identity.
    for clip_id, key in before.items():
        assert after[clip_id] == key
    assert after["clip-front"] not in before.values()


def test_deleting_the_first_clip_keeps_remaining_clip_identities() -> None:
    project = _filmstrip_project()
    owner = _owner()
    _insert_front_clip(project)
    _republish(owner, project, revision=0)
    before = _clip_keys(owner)

    editor = project.edit_timeline(project.timeline.id)
    editor.remove_clip("clip-front")
    _republish(owner, project, revision=1)
    after = _clip_keys(owner)

    assert "clip-front" not in after
    for clip_id, key in before.items():
        if clip_id == "clip-front":
            continue
        assert after[clip_id] == key


def test_reinserting_a_clip_restores_its_original_identity() -> None:
    """Undo/Redo restore the same clip id, so it must restore the same key."""

    project = _filmstrip_project()
    owner = _owner()
    _insert_front_clip(project)
    _republish(owner, project, revision=0)
    before = _clip_keys(owner)

    editor = project.edit_timeline(project.timeline.id)
    editor.remove_clip("clip-front")
    _republish(owner, project, revision=1)
    _insert_front_clip(project)
    _republish(owner, project, revision=2)
    after = _clip_keys(owner)

    assert after["clip-front"] == before["clip-front"]


def test_reordering_tracks_keeps_clip_identities() -> None:
    project = _filmstrip_project()
    editor = project.edit_timeline(project.timeline.id)
    second = editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.MEDIA
    )
    insert_media_clip(editor, editor.project,
        clip_id="clip-v2",
        track_id=second.id,
        asset_id="asset-a",
        stream_id="stream-a",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
    )
    owner = _owner()
    _republish(owner, project, revision=0)
    before = _clip_keys(owner)
    order_before = [
        clip.visual_key
        for clip in owner.projection.snapshot.cards
    ]

    editor.reorder_track("track-v2", 0)
    _republish(owner, project, revision=1)
    after = _clip_keys(owner)
    order_after = [
        clip.visual_key
        for clip in owner.projection.snapshot.cards
    ]

    assert after == before
    assert order_after != order_before
    assert set(order_after) == set(order_before)
