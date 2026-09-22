"""Program evaluation of a composite Project created by the official session.

Positive acceptance for the element-aware evaluator: a composite Clip with
Video + two Audio Elements yields element-keyed spans, with Element identity
preserved. The Program vector/consumer suites are still being migrated.
"""

from __future__ import annotations

from fractions import Fraction

from movix.app.project_session import (
    DocumentSourceKind,
    _StageProjectSessionRequest,
    _stage_project_session,
)
from movix.core import (
    AudioStream,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import ElementKind
from movix.core._placement import PlacementComponent
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.editing._edits import PlaceClipsEdit
from movix.editing.project_edits import ProjectEditRequest
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from tests.core.support import local_media_target

_EDIT_RATE = FrameRate(25)
_A2_OFFSET = Time.seconds(Fraction(5, 2))


def _seconds(value) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="Program",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=Time.seconds(1),
            ),
            AudioStream(
                "stream-a1", Time.seconds(20), 48000, presentation_offset=Time.seconds(2)
            ),
            AudioStream(
                "stream-a2", Time.seconds(20), 48000, presentation_offset=_A2_OFFSET
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    return project


def _component(element_id, stream_id, kind, offset, *, at, duration):
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        kind,
        TimeRange(_seconds(at), _seconds(duration)),
        presentation_offset=offset,
        stream_duration=Time.seconds(20),
    )


def test_project_from_official_session_evaluates_element_spans() -> None:
    project = _project()
    from pathlib import Path

    snapshot = create_project_semantic_snapshot(project)
    session = _stage_project_session(
        _StageProjectSessionRequest(
            operation_id="operation-1",
            session_id="session-1",
            project=project,
            semantic_snapshot=snapshot,
            source_kind=DocumentSourceKind.CANONICAL,
            source_schema="movix.project.v0.5",
            path=Path(__file__).resolve(),
            saved_baseline=snapshot,
        )
    ).session
    placed = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(
                PlaceClipsEdit(
                    components=(
                        _component(
                            "element-v", "stream-v", ElementKind.VIDEO,
                            Time.seconds(1), at=1, duration=4,
                        ),
                        _component(
                            "element-a1", "stream-a1", ElementKind.AUDIO,
                            Time.seconds(2), at=3, duration=4,
                        ),
                        _component(
                            "element-a2", "stream-a2", ElementKind.AUDIO,
                            _A2_OFFSET, at=3, duration=4,
                        ),
                    ),
                    clip_id="clip-1",
                    name="Shot",
                    track_id="track-1",
                    at=_seconds(100),
                ),
            ),
            name="Place Clip",
        )
    )
    assert placed.status.value == "committed"
    evaluated = session.observe().project

    correlation = ProgramInputCorrelation(
        session_id="session-1",
        project_id=evaluated.id,
        sequence_id=evaluated.sequence.id,
        graph_id=evaluated.timeline.id,
        project_revision=1,
        project_snapshot=create_project_semantic_snapshot(evaluated),
    )
    result = evaluate_full_program(evaluated, correlation=correlation)
    assert isinstance(result, ProgramEvaluationSuccess)
    audio = [
        contribution
        for segment in result.semantics.segments
        for contribution in segment.audio_contributions
    ]
    assert {contribution.element_id for contribution in audio} == {
        "element-a1",
        "element-a2",
    }
    # Both Audio Elements cover the same program range, so one segment mixes two.
    assert any(
        len(segment.audio_contributions) == 2 for segment in result.semantics.segments
    )
    video_elements = [
        segment.video.element_id
        for segment in result.semantics.segments
        if segment.video is not None
    ]
    assert set(video_elements) == {"element-v"}
    # Presenter/consumer identity is the real Element key, not the Clip alone.
    dependencies = result.source_dependencies
    assert {dependency.source.stream_id for dependency in dependencies} >= {
        "stream-v",
        "stream-a1",
        "stream-a2",
    }


def _program_output(result):
    """Project Element contributions, ignoring Track/Clip/Element identity."""

    return tuple(
        (
            segment.timeline_range,
            segment.content_kind,
            None
            if segment.video is None
            else (
                segment.video.source,
                segment.video.source_range,
                segment.video.conform,
            ),
            tuple(
                (c.source, c.source_range) for c in segment.audio_contributions
            ),
        )
        for segment in result.semantics.segments
    )


def test_detach_preserves_program_output_and_keeps_element_identity() -> None:
    from pathlib import Path

    from movix.editing._edits import DetachClipEdit

    project = _project()
    snapshot = create_project_semantic_snapshot(project)
    session = _stage_project_session(
        _StageProjectSessionRequest(
            operation_id="operation-1",
            session_id="session-1",
            project=project,
            semantic_snapshot=snapshot,
            source_kind=DocumentSourceKind.CANONICAL,
            source_schema="movix.project.v0.5",
            path=Path(__file__).resolve(),
            saved_baseline=snapshot,
        )
    ).session
    session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(
                PlaceClipsEdit(
                    components=(
                        _component(
                            "element-v", "stream-v", ElementKind.VIDEO,
                            Time.seconds(1), at=1, duration=4,
                        ),
                        _component(
                            "element-a1", "stream-a1", ElementKind.AUDIO,
                            Time.seconds(2), at=3, duration=4,
                        ),
                        _component(
                            "element-a2", "stream-a2", ElementKind.AUDIO,
                            _A2_OFFSET, at=3, duration=4,
                        ),
                    ),
                    clip_id="clip-1",
                    name="Shot",
                    track_id="track-1",
                    at=_seconds(100),
                ),
            ),
            name="Place Clip",
        )
    )
    from movix.core._timeline import Track as _Track  # noqa: F401

    from movix.editing._edits import RenameTrackEdit

    session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(RenameTrackEdit("track-1", "M1"),),
            name="Rename",
        )
    )
    before_project = session.observe().project
    before = evaluate_full_program(
        before_project,
        correlation=_correlation(before_project, revision=1),
    )
    assert isinstance(before, ProgramEvaluationSuccess)

    detached = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(
                DetachClipEdit(
                    clip_id="clip-1",
                    element_ids=("element-a2",),
                    new_clip_ids=("clip-detached",),
                    new_track_ids=("track-detached",),
                ),
            ),
            name="Detach Clip Elements",
        )
    )
    assert detached.status.value == "committed"
    after_project = session.observe().project
    after = evaluate_full_program(
        after_project,
        correlation=_correlation(after_project, revision=2),
    )
    assert isinstance(after, ProgramEvaluationSuccess)

    # Detach only changes Element -> Clip -> Track ownership; the per-time video
    # and audio source mapping (the user-visible program) stays identical.
    assert _program_output(after) == _program_output(before)
    a2_spans = [
        c
        for segment in after.semantics.segments
        for c in segment.audio_contributions
        if c.element_id == "element-a2"
    ]
    assert a2_spans and all(c.clip_id == "clip-detached" for c in a2_spans)


def _correlation(project, *, revision: int):
    return ProgramInputCorrelation(
        session_id="session-1",
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        project_revision=revision,
        project_snapshot=create_project_semantic_snapshot(project),
    )
