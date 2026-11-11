"""Official ProjectSession drives the composite Clip editing chain.

This is the product-path acceptance for ``OPEN-087``: a composite Project is
staged into the real ``movix.app.project_session.ProjectSession`` and edited
through its public ``editing`` port (place -> move -> detach -> undo/redo), with
dirty and the saved baseline owned by the session. No test-only session, engine
or prepare_* wiring is used.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

import movix.app.project_session as session_module
from movix.app.project_session import (
    DocumentSourceKind,
    ProjectSessionOperationStatus,
    _StageProjectSessionRequest,
    _stage_project_session,
)
from movix.core import (
    PROJECT_JSON_SCHEMA,
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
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
from movix.editing._edits import (
    DetachClipEdit,
    MoveClipEdit,
    PlaceClipsEdit,
)
from movix.editing.project_edits import ProjectEditRequest
from movix.editing.project_result import ProjectEditStatus
from tests.core.support import project_document_context, local_media_target, video_baseline_for

_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_A2_OFFSET = Time.seconds(Fraction(5, 2))


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="Session",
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
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_VIDEO_OFFSET,
            frame_rate=_EDIT_RATE,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                48000,
                presentation_offset=_A1_OFFSET,
            ),
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                48000,
                presentation_offset=_A2_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)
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


def _video(element_id="element-v"):
    return _component(
        element_id,
        "stream-v",
        ElementKind.VIDEO,
        _VIDEO_OFFSET,
        at=1,
        duration=4,
    )


def _audio(element_id, stream_id, offset):
    return _component(
        element_id, stream_id, ElementKind.AUDIO, offset, at=3, duration=4
    )


def _stage(project: Project):
    snapshot = create_project_semantic_snapshot(project)
    staged = _stage_project_session(
        _StageProjectSessionRequest(
            operation_id="operation-1",
            session_id="session-1",
            project=project,
            semantic_snapshot=snapshot,
            source_kind=DocumentSourceKind.CANONICAL,
            source_schema=PROJECT_JSON_SCHEMA,
            path=(Path(__file__).resolve().parent / "_composite_session.movix").resolve(),
            saved_baseline=snapshot,
        )
    )
    return staged.session



def _place_request(
    session, *, clip_id="clip-1", suffix="", at=100, track_id="track-1"
):
    return ProjectEditRequest(
        expected=session.editing.observe().version,
        operations=(
            PlaceClipsEdit(
                components=(
                    _video(f"element-v{suffix}"),
                    _audio(f"element-a1{suffix}", "stream-a1", _A1_OFFSET),
                    _audio(f"element-a2{suffix}", "stream-a2", _A2_OFFSET),
                ),
                clip_id=clip_id,
                name="Shot",
                track_id=track_id,
                at=_seconds(at),
            ),
        ),
        name="Place Clip",
        impact_summary=(clip_id,),
    )


def test_official_session_place_move_detach_with_undo_redo_and_dirty() -> None:
    session = _stage(_project())
    assert session.observe().state.is_dirty is False

    placed = session.editing.execute(_place_request(session))
    assert placed.status is ProjectEditStatus.COMMITTED
    observation = session.observe()
    assert observation.state.is_dirty is True
    project = observation.project
    clip = project.timeline.get_clip("clip-1")
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]
    assert clip.timeline_range.start == _seconds(100)

    # Move: one more history entry, same elements.
    moved = session.editing.execute(
        ProjectEditRequest(
            expected=session.editing.observe().version,
            operations=(
                MoveClipEdit("clip-1", "track-2", _seconds(200)),
            ),
            name="Move Clip",
            impact_summary=("clip-1",),
        )
    )
    assert moved.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.find_track_for_clip("clip-1").id == "track-2"

    # Undo the Move, then Undo the Place back to the saved baseline -> clean.
    assert session.editing.undo(
        expected=session.editing.observe().version
    ).status is ProjectEditStatus.COMMITTED
    assert session.observe().state.is_dirty is True
    undone_place = session.editing.undo(expected=session.editing.observe().version)
    assert undone_place.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline.clips == ()
    # Undo returns to the saved content exactly, so dirty must clear.
    assert session.observe().state.is_dirty is False

    # Redo restores the exact composite graph.
    assert session.editing.redo(
        expected=session.editing.observe().version
    ).status is ProjectEditStatus.COMMITTED
    redone = session.observe().project.timeline.get_clip("clip-1")
    assert redone.timeline_range.start == _seconds(100)
    assert [element.id for element in redone.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]


def test_official_session_detach_is_one_entry_and_undo_restores() -> None:
    session = _stage(_project())
    assert session.editing.execute(_place_request(session)).status is (
        ProjectEditStatus.COMMITTED
    )
    before = create_project_semantic_snapshot(session.observe().project)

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
            impact_summary=("clip-detached",),
        )
    )
    assert detached.status is ProjectEditStatus.COMMITTED
    project = session.observe().project
    assert {clip.id for clip in project.timeline.clips} == {
        "clip-1",
        "clip-detached",
    }
    assert project.timeline.find_track_for_clip("clip-detached").id == "track-detached"

    undone = session.editing.undo(expected=session.editing.observe().version)
    assert undone.status is ProjectEditStatus.COMMITTED
    assert create_project_semantic_snapshot(session.observe().project) == before



def test_official_session_save_and_save_as_round_trip(tmp_path) -> None:
    from movix.app.project_session import _PreparedSave
    from movix.app.project_storage import (
        _PrepareProjectPublicationRequest,
        _StandardLibraryPreparedProjectStorage,
    )
    from movix.core._project_codec import project_from_bytes
    storage = _StandardLibraryPreparedProjectStorage()
    session = _stage(_project())
    assert session.editing.execute(_place_request(session)).status is (
        ProjectEditStatus.COMMITTED
    )
    before_save = create_project_semantic_snapshot(session.observe().project)

    target = tmp_path / "composite.movix"
    prepared = session._prepare_save(operation_id="operation-save")
    assert isinstance(prepared, _PreparedSave)
    plan = storage.prepare_publication(
        _PrepareProjectPublicationRequest(
            operation_id="operation-save",
            project=prepared.project,
            semantic_snapshot=prepared.semantic_snapshot,
            target=target,
            replace_existing=False,
        )
    )
    storage.publish_prepared(plan)
    completed = session._complete_save(prepared, succeeded=True)
    assert completed.status is ProjectSessionOperationStatus.COMMITTED
    assert session.observe().state.is_dirty is False

    context = project_document_context(target)
    reopened = project_from_bytes(
        target.read_bytes(), source_context=context
    )
    assert create_project_semantic_snapshot(reopened) == before_save
    assert reopened.timeline.get_clip("clip-1").timeline_range.start == _seconds(100)

    # Save As to a second path keeps the same content and clears dirty.
    assert session.editing.execute(
        _place_request(session, clip_id="clip-2", suffix="-b", at=300)
    ).status is ProjectEditStatus.COMMITTED
    save_as_target = tmp_path / "composite-as.movix"
    prepared_as = session._prepare_save_as(
        operation_id="operation-save-as", target=save_as_target
    )
    assert isinstance(prepared_as, _PreparedSave)
    plan_as = storage.prepare_publication(
        _PrepareProjectPublicationRequest(
            operation_id="operation-save-as",
            project=prepared_as.project,
            semantic_snapshot=prepared_as.semantic_snapshot,
            target=save_as_target,
            replace_existing=False,
        )
    )
    storage.publish_prepared(plan_as)
    assert session._complete_save(prepared_as, succeeded=True).status is (
        ProjectSessionOperationStatus.COMMITTED
    )
    assert save_as_target.exists()
    assert session.observe().state.is_dirty is False


def test_one_observation_derives_the_canonical_snapshot_once(
    monkeypatch,
) -> None:
    """One observation verifies its Project/snapshot pair exactly once.

    ``ProjectSession.observe()`` is the command read the Program playhead takes
    once per consumer per accepted frame, so whatever it derives is paid at
    display rate. The session already derived the canonical snapshot when it
    published this exact Project; an observation must therefore derive the
    snapshot once (its own verification) instead of twice (verification plus a
    second derivation for the clone it delivers).
    """

    session = _stage(_project())
    derivations: list[Project] = []
    original = session_module._project_snapshot

    def counted(project):
        derivations.append(project)
        return original(project)

    monkeypatch.setattr(session_module, "_project_snapshot", counted)

    observation = session.observe()

    assert len(derivations) == 1
    # The delivered snapshot still describes the delivered Project.
    assert observation.semantic_snapshot == create_project_semantic_snapshot(
        observation.project
    )

    # Negative control: the withdrawn construction derived the snapshot of the
    # clone it delivered and then handed that value to a constructor that
    # verifies it again, so the same counter read two derivations per
    # observation. Replaying it here proves the assertion above can fail.
    derivations.clear()
    delivered = session_module._clone_project(observation.project)
    replayed = session_module.ProjectSessionObservation(
        observation.state,
        delivered,
        session_module._project_snapshot(delivered),
        observation.editing,
    )
    assert len(derivations) == 2
    assert replayed.semantic_snapshot == observation.semantic_snapshot


def test_every_published_state_carries_its_own_canonical_snapshot() -> None:
    """Edits, Undo and persistence transitions keep the pair coherent.

    Reusing the published snapshot is only correct while that snapshot follows
    every published Project. This walks the real editing port and asserts the
    delivered snapshot is the canonical snapshot of the delivered Project after
    each transition, that a committed edit changes it, and that Undo returns to
    the saved baseline.
    """

    session = _stage(_project())

    def observed():
        observation = session.observe()
        assert observation.semantic_snapshot == (
            create_project_semantic_snapshot(observation.project)
        )
        return observation

    clean = observed()
    assert clean.state.is_dirty is False

    assert session.editing.execute(_place_request(session)).status is (
        ProjectEditStatus.COMMITTED
    )
    placed = observed()
    assert placed.semantic_snapshot != clean.semantic_snapshot
    assert placed.state.is_dirty is True
    assert placed.project.timeline.get_clip("clip-1").id == "clip-1"

    assert session.editing.undo(
        expected=session.editing.observe().version
    ).status is ProjectEditStatus.COMMITTED
    undone = observed()
    # Undo returns to the saved content, so the published snapshot is the saved
    # one again and the dirty projection follows it, not a stale cache.
    assert undone.semantic_snapshot == clean.semantic_snapshot
    assert undone.state.is_dirty is False


def test_an_observation_rejects_a_snapshot_that_does_not_describe_it() -> None:
    """The observation guard still proves the pair it reports.

    Reusing the session's published snapshot must not turn that guard into an
    assumption: a delivered Project whose canonical snapshot differs from the
    reported one is still rejected.
    """

    session = _stage(_project())
    before = session.observe()
    assert session.editing.execute(_place_request(session)).status is (
        ProjectEditStatus.COMMITTED
    )
    after = session.observe()
    assert after.semantic_snapshot != before.semantic_snapshot

    with pytest.raises(ValueError, match="semantic_snapshot must match"):
        session_module.ProjectSessionObservation(
            after.state,
            session_module._clone_project(after.project),
            before.semantic_snapshot,
            after.editing,
        )


def test_q1a_plan_flows_through_official_coordinator_and_session() -> None:
    from movix.app.placement import resolve_placement_plan
    from movix.app.source_range import SourceRangeSession
    from movix.app.target_patch import (
        PatchComponent,
        SourceAvailability,
        SourceComponent,
        TargetPatchSession,
    )
    from movix.app.timeline_editing import TimelineEditCoordinator

    project = _project()
    session = _stage(project)

    patch = TargetPatchSession()
    patch.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-1",
        stream_id="stream-v",
    )
    patch.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-1",
        stream_id="stream-a1",
    )
    patch.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))
    window = TimeRange(_seconds(3), _seconds(6))
    availability = SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("stream-v",), None, True),
            SourceComponent(
                PatchComponent.AUDIO, ("stream-a1", "stream-a2"), None, True
            ),
        ),
        common_range=window,
        source_range=None,
        stream_ranges=(
            ("stream-v", window),
            ("stream-a1", window),
            ("stream-a2", window),
        ),
    )
    asset = project.get_asset("asset-1")
    plan = resolve_placement_plan(
        session=patch,
        asset=asset,
        availability=availability,
        range_session=SourceRangeSession(),
        at=_seconds(100),
        track_id="track-1",
        clip_id="clip-1",
        video_element_id="element-v",
        audio_element_ids={
            "stream-a1": "element-a1",
            "stream-a2": "element-a2",
        },
        name="Shot",
    )

    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.place_composite_plan(plan)
    assert result.status is ProjectEditStatus.COMMITTED
    clip = session.observe().project.timeline.get_clip("clip-1")
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]
    assert clip.timeline_range == TimeRange(_seconds(100), _seconds(6))
