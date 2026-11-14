"""``TE-REQ-015``/``TE-REQ-157``: a band drop is also the top video layer.

The Media Panel drop on the band above the video band creates a new video
sub-Track. ``timeline.tracks`` is the single layer order and it is
bottom-to-top (the last item composites on top), so the created Track has to
own the highest video index; the Timeline display projects that same canonical
order (video band reversed, main lane pinned) instead of keeping a second
order. These tests assert the observable result instead of Track ID order
alone: the newest band Track covers the previous one and the main Track on the
same Program time, lowering its opacity reveals the layers in that order, and
Program/Preview/Export/the shared compositor all consume the same sequence.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from movix.app import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetPatchSession,
    TargetTrackView,
    TimelineEditCoordinator,
    resolve_media_drop_plan,
)
from movix.app._program_preview import (
    _ProgramPreviewProjection,
    compile_full_program_window,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetClipOpacityEdit,
)
from movix.export import ExportPresetId
from movix.media import CanvasCompositorLayer, compose_program_canvas_layers
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
    evaluate_program_at,
)
from movix.ui.viewmodel import TimelineViewModel

from tests.app.test_track_add_remove import stage_session
from tests.core.support import (
    insert_media_clip,
    project_document_context,
    video_baseline_for,
)
from tests.export.support import build_test_export_plan

_RATE = FrameRate(30, 1)
_CANVAS = ProgramCanvas(64, 36, Fraction(1, 1))
_CLIP_RANGE = TimeRange(Time.zero(), Time.seconds(2))
# One exact Program time covered by every Clip of this regression.
_AT = Time.seconds(1)
# Distinguishable opaque colors in canonical bottom-to-top order.
_MAIN_COLOR = (0, 0, 255)
_FIRST_COLOR = (0, 255, 0)
_NEWEST_COLOR = (255, 0, 0)


def _project() -> Project:
    project = Project.create(
        name="Top band layer order",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(_RATE, _CANVAS),
        project_id="project-top-layer",
        sequence_id="sequence-top-layer",
        timeline_id="timeline-top-layer",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/camera.mov"
        ),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(10),
            frame_rate=_RATE,
            width=_CANVAS.width_pixels,
            height=_CANVAS.height_pixels,
        ),
        streams=(
            VideoStream(
                "video-0",
                Time.seconds(10),
                frame_rate=_RATE,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "audio-0",
                Time.seconds(10),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-m2", name="M2", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id="track-m1",
        clip_id="clip-main",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=_CLIP_RANGE,
    )
    project.edit_timeline(project.timeline.id).set_main_media_track("track-m1")
    return project


def _availability() -> SourceAvailability:
    return SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("video-0",), None, True),
        ),
        common_range=_CLIP_RANGE,
        stream_ranges=(("video-0", _CLIP_RANGE),),
    )


def _target_tracks(project: Project) -> tuple[TargetTrackView, ...]:
    return tuple(
        TargetTrackView(track.id, track.kind, index, False, track.name)
        for index, track in enumerate(project.timeline.tracks)
    )


def _drop_on_band(
    coordinator: TimelineEditCoordinator,
    session: object,
) -> tuple[str, str]:
    """Place one video Clip through the real band plan.

    Returns the created ``(track_id, clip_id)`` pair.
    """

    project = session.observe().project
    plan = resolve_media_drop_plan(
        availability=_availability(),
        session=TargetPatchSession(),
        tracks=_target_tracks(project),
        target_track_id=None,
        at=Time.zero(),
        video_band_top=True,
    ).plan
    assert plan is not None
    assert [track.video_band_top for track in plan.new_tracks] == [True]
    result = coordinator.place(
        request=plan.request,
        at=plan.at,
        new_tracks=plan.new_tracks,
    )
    assert result.status.value == "committed"
    return plan.track_id, plan.request.clip_id


def _stage(project: Project) -> tuple[TimelineEditCoordinator, object]:
    _, session = stage_session(project=project)
    return TimelineEditCoordinator(project_session=session), session


def _with_two_band_drops() -> tuple[object, str, str, str, str]:
    """Return the session, both created Track ids and both Clip ids."""

    coordinator, session = _stage(_project())
    first_track, first_clip = _drop_on_band(coordinator, session)
    newest_track, newest_clip = _drop_on_band(coordinator, session)
    return session, first_track, newest_track, first_clip, newest_clip


def _view(project: Project) -> TimelineViewModel:
    return TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=100,
        main_media_track_id=project.sequence.main_media_track_id,
        main_caption_track_id=project.sequence.main_caption_track_id,
    )


def _correlation(project: Project) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        "top-layer-order",
        project.id,
        project.sequence.id,
        project.timeline.id,
        0,
        create_project_semantic_snapshot(project),
    )


def _program_layers(project: Project) -> tuple[object, ...]:
    result = evaluate_program_at(
        project,
        correlation=_correlation(project),
        at=_AT,
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result.semantics.video_layers


def _preview_layer_tracks(project: Project) -> tuple[str, ...]:
    """Layer order of the real Preview demand for the same Program time."""

    program = evaluate_full_program(
        project,
        correlation=_correlation(project),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    revisions = {
        dependency.source.asset_id: 1
        for dependency in program.source_dependencies
    }
    projection = _ProgramPreviewProjection(
        program,
        compile_full_program_window(program, source_revisions=revisions),
    )
    request = projection.resolve_video_request(_AT, generation=1)
    assert request is not None
    return tuple(layer.track_id for layer in request.layers)


def _export_layer_tracks(project: Project) -> tuple[str, ...]:
    """Layer order of the frozen Export plan for the same Program time."""

    plan = build_test_export_plan(
        project,
        project.timeline.id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    for segment in plan.segments:
        if segment.timeline_range.contains(_AT):
            return tuple(source.track_id for source in segment.video_layers)
    raise AssertionError("no export segment covers the sampled Program time")


def _solid(color: tuple[int, int, int]) -> bytes:
    return bytes(color) * (_CANVAS.width_pixels * _CANVAS.height_pixels)


def _compositor_layers(
    project: Project,
    colors: dict[str, tuple[int, int, int]],
) -> list[CanvasCompositorLayer]:
    """Ordered compositor layers built from the real Program layer order.

    The layer values (order, Clip transform, opacity, blend mode) all come from
    Program; only the physical decoded picture is replaced by one opaque color
    per layer, so the covering result is deterministic without media fixtures.
    """

    layers: list[CanvasCompositorLayer] = []
    for layer in _program_layers(project):
        layers.append(
            CanvasCompositorLayer(
                _solid(colors[layer.track_id]),
                _CANVAS.width_pixels,
                _CANVAS.height_pixels,
                VideoDisplayTransform(),
                Fraction(1, 1),
                layer.transform,
                layer.opacity,
                layer.blend_mode,
            )
        )
    return layers


def _center_pixel(payload: bytes) -> tuple[int, int, int]:
    assert len(payload) == _CANVAS.width_pixels * _CANVAS.height_pixels * 3
    offset = (
        (_CANVAS.height_pixels // 2) * _CANVAS.width_pixels
        + _CANVAS.width_pixels // 2
    ) * 3
    return (payload[offset], payload[offset + 1], payload[offset + 2])


def _top_pixel(project: Project) -> tuple[int, int, int]:
    tracks = tuple(layer.track_id for layer in _program_layers(project))
    palette = (_MAIN_COLOR, _FIRST_COLOR, _NEWEST_COLOR)
    colors = dict(zip(tracks, palette[: len(tracks)], strict=True))
    payload = compose_program_canvas_layers(
        _CANVAS, _compositor_layers(project, colors)
    )
    return _center_pixel(payload)


def _set_opacity(
    session: object,
    *,
    clip_id: str,
    opacity: Fraction,
) -> None:
    result = session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=(SetClipOpacityEdit(clip_id, opacity),),
            name="Set top layer opacity",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED


def test_two_band_drops_become_the_top_video_layers() -> None:
    """Both band drops land on top of Core, Timeline display and Program."""

    session, first, newest, _, _ = _with_two_band_drops()
    project = session.observe().project
    # ``track-m2`` is an empty Media Track (audio band), so the created video
    # lanes sit directly after the main lane in the canonical bottom-to-top
    # order: the newest drop owns the highest video index.
    assert [track.id for track in project.timeline.tracks] == [
        "track-m1",
        first,
        newest,
        "track-m2",
    ]
    assert project.sequence.main_media_track_id == "track-m1"

    # The Timeline display is a projection of that same order: the video band
    # reads newest first, so the lane on top is the layer on top.
    view = _view(project)
    assert [track.id for track in view.tracks] == [
        newest,
        first,
        "track-m1",
        "track-m2",
    ]
    top_lane = view.tracks[0]
    assert [clip.track_id for clip in view.clips if clip.y == top_lane.y] == [
        newest
    ]

    # Program, the Preview demand and the frozen Export plan keep the canonical
    # bottom-to-top sequence, so the newest Track is the last/top layer of all
    # three instead of only the first displayed lane.
    program_tracks = tuple(layer.track_id for layer in _program_layers(project))
    assert program_tracks == ("track-m1", first, newest)
    assert _preview_layer_tracks(project) == program_tracks
    assert _export_layer_tracks(project) == program_tracks


def test_newest_band_layer_covers_and_opacity_reveals_in_order() -> None:
    """The shared compositor paints the newest layer over both lower ones."""

    session, first, newest, first_clip, newest_clip = _with_two_band_drops()
    project = session.observe().project
    # Full coverage: the placement-time frame-size fit keeps a canvas-sized
    # source at scale 1, so the visible result is the layer stack itself.
    assert [layer.transform.scale for layer in _program_layers(project)] == [
        Fraction(1),
        Fraction(1),
        Fraction(1),
    ]
    assert _top_pixel(project) == _NEWEST_COLOR

    # Half opacity of the newest layer mixes exactly with the layer beneath it
    # (normal blend, one final round-half-up), never with the main layer.
    _set_opacity(session, clip_id=newest_clip, opacity=Fraction(1, 2))
    assert _top_pixel(session.observe().project) == (128, 128, 0)

    # A transparent newest layer reveals the older band Track...
    _set_opacity(session, clip_id=newest_clip, opacity=Fraction(0))
    assert _top_pixel(session.observe().project) == _FIRST_COLOR

    # ...and making that one transparent too reveals the main Media lane, which
    # proves the whole order rather than a single pair.
    _set_opacity(session, clip_id=first_clip, opacity=Fraction(0))
    revealed = session.observe().project
    assert [layer.track_id for layer in _program_layers(revealed)] == [
        "track-m1",
        first,
        newest,
    ]
    assert _top_pixel(revealed) == _MAIN_COLOR


def test_undo_redo_and_reopen_keep_the_same_order_and_pixels(
    tmp_path: Path,
) -> None:
    """One Undo per drop, Redo and Save/Reopen keep display and composite."""

    session, first, newest, _, _ = _with_two_band_drops()
    session.editing.undo(expected=session.observe().editing.version)
    session.editing.undo(expected=session.observe().editing.version)
    undone = session.observe().project
    assert [track.id for track in undone.timeline.tracks] == [
        "track-m1",
        "track-m2",
    ]
    assert [track.id for track in _view(undone).tracks] == [
        "track-m1",
        "track-m2",
    ]
    assert [layer.track_id for layer in _program_layers(undone)] == [
        "track-m1"
    ]
    assert _top_pixel(undone) == _MAIN_COLOR

    session.editing.redo(expected=session.observe().editing.version)
    session.editing.redo(expected=session.observe().editing.version)
    redone = session.observe().project
    assert [track.id for track in redone.timeline.tracks] == [
        "track-m1",
        first,
        newest,
        "track-m2",
    ]
    assert _top_pixel(redone) == _NEWEST_COLOR

    path = (tmp_path / "top-layer.movix").resolve()
    context = project_document_context(path)
    path.write_bytes(project_to_bytes(redone, target_context=context))
    reopened = project_from_bytes(path.read_bytes(), source_context=context)
    assert [track.id for track in reopened.timeline.tracks] == [
        "track-m1",
        first,
        newest,
        "track-m2",
    ]
    assert [track.id for track in _view(reopened).tracks] == [
        newest,
        first,
        "track-m1",
        "track-m2",
    ]
    assert [layer.track_id for layer in _program_layers(reopened)] == [
        "track-m1",
        first,
        newest,
    ]
    assert _top_pixel(reopened) == _NEWEST_COLOR
