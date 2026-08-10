from dataclasses import FrozenInstanceError, fields, replace
from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import (
    Asset,
    AudioStream,
    ConformPolicy,
    ExpectedMediaBaseline,
    FrameRate,
    PhysicalStreamSignature,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core._media_target import (
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    OpaqueLegacyMediaTarget,
)
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._target_project import _TargetProject
import movix.editing._project_history_engine as history_engine
from movix.editing._project_history import (
    AssetAbsentState,
    AssetChange,
    AssetPresentState,
    PreparedProjectCommit,
    ProgramSettingsChange,
    ProjectChangeSet,
    ProjectEditingErrorCode,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectHistoryState,
    ProjectMutationOrigin,
    ProjectMutationTransaction,
    TimelineGraphChange,
    TimelineGraphParticipantState,
)
from movix.editing._project_history_engine import (
    prepare_project_execute,
    prepare_project_redo,
    prepare_project_undo,
)
from movix.editing._snapshots import thaw_json
from movix.editing._snapshots import ClipSnapshot, PlacedClipSnapshot


def settings(*, width: int = 1_920) -> ProgramSettings:
    return ProgramSettings(
        edit_rate=FrameRate(25, 1),
        canvas=ProgramCanvas(width, 1_080, Fraction(1, 1)),
    )


def baseline() -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity="file-1",
        size_bytes=100,
        modified_time_ns=200,
        physical_streams=(
            PhysicalStreamSignature(
                container_stream_index=0,
                format_stream_id=7,
                kind=StreamKind.VIDEO,
                time_base=Fraction(1, 90_000),
                first_presentation_time=Time.zero(),
                presentation_offset=Time.zero(),
                duration=Time.seconds(10),
                frame_rate_mode=VideoFrameRateMode.CONSTANT,
                frame_rate=FrameRate(25, 1),
                display_transform=VideoDisplayTransform(),
                coded_width_pixels=1_920,
                coded_height_pixels=1_080,
                pixel_aspect_ratio=Fraction(1, 1),
                sample_rate=None,
            ),
        ),
    )


def video_stream(stream_id: str = "video-0") -> VideoStream:
    return VideoStream(
        id=stream_id,
        duration=Time.seconds(10),
        frame_rate=FrameRate(25, 1),
        metadata={"movix.stream": {"id": stream_id}},
    )


def make_asset(
    *,
    asset_id: str = "asset-1",
    target: object = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/project/media/camera.mov",
    ),
    expected_media_baseline: ExpectedMediaBaseline | None = None,
    streams: tuple[VideoStream | AudioStream, ...] = (video_stream(),),
    name: str = "Camera",
) -> Asset:
    return Asset(
        id=asset_id,
        name=name,
        semantic_media_target=target,  # type: ignore[arg-type]
        expected_media_baseline=expected_media_baseline,
        streams=streams,
        metadata={"movix.asset": {"name": name}},
    )


def make_project(asset: Asset | None = None) -> _TargetProject:
    project = _TargetProject.create(
        name="Project",
        sequence_name="Program",
        timeline_name="Timeline",
        program_settings=settings(),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    if asset is not None:
        project.add_asset(
            asset_id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            expected_media_baseline=asset.expected_media_baseline,
            streams=asset.streams,
            metadata=asset.metadata,
        )
    return project


def empty_history() -> ProjectHistoryState:
    return ProjectHistoryState(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
    )


def transaction(
    changes: tuple[object, ...],
    *,
    revision: int = 0,
    transaction_id: str = "transaction-1",
) -> ProjectMutationTransaction:
    change_set = ProjectChangeSet(changes)  # type: ignore[arg-type]
    graph_id = (
        "timeline-1"
        if any(
            isinstance(change, TimelineGraphChange)
            for change in change_set.application_order
        )
        else None
    )
    return ProjectMutationTransaction(
        session_id="session-1",
        project_id="project-1",
        sequence_id="sequence-1",
        graph_id=graph_id,
        expected_project_revision=revision,
        transaction_id=transaction_id,
        name="Asset edit",
        impact_summary=("asset",),
        origin=ProjectMutationOrigin.MANUAL,
        changes=change_set,
    )


def execute(
    project: _TargetProject,
    history: ProjectHistoryState,
    change_values: tuple[object, ...],
    *,
    revision: int = 0,
    transaction_id: str = "transaction-1",
) -> PreparedProjectCommit | ProjectEditResult:
    return prepare_project_execute(
        candidate=project,
        history=history,
        project_revision=revision,
        session_id="session-1",
        base_state_id=f"state-{revision}",
        transaction=transaction(
            change_values,
            revision=revision,
            transaction_id=transaction_id,
        ),
        entry_id=f"entry-{transaction_id}",
        prepare_id=f"prepare-{transaction_id}",
    )


def test_asset_states_are_tagged_frozen_slots_and_preserve_complete_asset() -> None:
    asset = make_asset(expected_media_baseline=baseline())
    absent = AssetAbsentState("asset-1")
    present = AssetPresentState(asset)

    assert tuple(field.name for field in fields(absent)) == ("asset_id",)
    assert tuple(field.name for field in fields(present)) == ("asset",)
    assert not hasattr(absent, "__dict__")
    assert not hasattr(present, "__dict__")
    assert absent.asset_id == "asset-1"
    assert present.asset_id == asset.id
    assert present.asset is asset
    assert present.asset.name == "Camera"
    assert present.asset.semantic_media_target == asset.semantic_media_target
    assert present.asset.expected_media_baseline == asset.expected_media_baseline
    assert present.asset.streams == asset.streams
    assert present.asset.metadata == asset.metadata

    with pytest.raises(FrozenInstanceError):
        absent.asset_id = "other"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        present.asset = asset  # type: ignore[misc]
    metadata = present.asset.metadata
    with pytest.raises(TypeError):
        metadata["movix.asset"] = {"changed": True}  # type: ignore[index]
    assert present.asset.metadata == {"movix.asset": {"name": "Camera"}}
    assert isinstance(present.asset.streams, tuple)


def test_asset_change_requires_one_identity_and_one_present_side() -> None:
    asset = make_asset()
    other = Asset(
        id="asset-2",
        name="Other",
        semantic_media_target=asset.semantic_media_target,
        expected_media_baseline=None,
        streams=asset.streams,
    )

    with pytest.raises(ValueError, match="same Asset identity"):
        AssetChange(AssetAbsentState("asset-1"), AssetPresentState(other))
    with pytest.raises(ValueError, match="both states absent"):
        AssetChange(AssetAbsentState("asset-1"), AssetAbsentState("asset-1"))


def test_asset_change_set_merges_consecutively_and_keeps_application_order() -> None:
    without_baseline = make_asset()
    with_baseline = make_asset(expected_media_baseline=baseline())
    imported = AssetChange(
        before=AssetAbsentState("asset-1"),
        after=AssetPresentState(without_baseline),
    )
    accepted = AssetChange(
        before=AssetPresentState(without_baseline),
        after=AssetPresentState(with_baseline),
    )
    merged = ProjectChangeSet((imported, accepted))

    assert merged.application_order == (
        AssetChange(
            before=AssetAbsentState("asset-1"),
            after=AssetPresentState(with_baseline),
        ),
    )
    assert merged.canonical_changes == merged.application_order

    settings_change = ProgramSettingsChange(
        sequence_id="sequence-1",
        before=settings(),
        after=settings(width=1_280),
    )
    mixed = ProjectChangeSet((settings_change, accepted))
    assert mixed.application_order == (settings_change, accepted)
    assert mixed.canonical_changes == (accepted, settings_change)

    with pytest.raises(ValueError, match="must be consecutive"):
        ProjectChangeSet((imported, settings_change, accepted))
    with pytest.raises(ValueError, match="continuous"):
        ProjectChangeSet(
            (
                accepted,
                AssetChange(
                    before=AssetPresentState(make_asset(name="wrong")),
                    after=AssetPresentState(without_baseline),
                ),
            )
        )
    assert ProjectChangeSet(
        (AssetChange(AssetPresentState(without_baseline), AssetPresentState(without_baseline)),)
    ).is_no_op


def test_asset_absent_present_absent_cycle_normalizes_to_no_op() -> None:
    asset = make_asset()
    change_set = ProjectChangeSet(
        (
            AssetChange(
                before=AssetAbsentState("asset-1"),
                after=AssetPresentState(asset),
            ),
            AssetChange(
                before=AssetPresentState(asset),
                after=AssetAbsentState("asset-1"),
            ),
        )
    )

    assert change_set.is_no_op
    assert change_set.application_order == ()
    assert change_set.canonical_changes == ()


def test_asset_present_a_present_b_present_a_cycle_normalizes_to_no_op() -> None:
    asset_a = make_asset()
    asset_b = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/other.mov",
        )
    )
    change_set = ProjectChangeSet(
        (
            AssetChange(AssetPresentState(asset_a), AssetPresentState(asset_b)),
            AssetChange(AssetPresentState(asset_b), AssetPresentState(asset_a)),
        )
    )

    assert change_set.is_no_op
    assert change_set.application_order == ()


def test_discontinuous_asset_cycle_still_rejects() -> None:
    asset_a = make_asset()
    asset_b = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/other.mov",
        )
    )
    asset_c = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/third.mov",
        )
    )

    with pytest.raises(ValueError, match="continuous"):
        ProjectChangeSet(
            (
                AssetChange(AssetPresentState(asset_a), AssetPresentState(asset_b)),
                AssetChange(AssetPresentState(asset_c), AssetPresentState(asset_a)),
            )
        )


def test_asset_cycle_execute_is_no_op_and_preserves_a_redo_branch() -> None:
    project = make_project()
    history = empty_history()
    imported = make_asset()
    import_change = AssetChange(
        before=AssetAbsentState("asset-1"),
        after=AssetPresentState(imported),
    )
    first = execute(project, history, (import_change,))
    assert isinstance(first, PreparedProjectCommit)
    undone = prepare_project_undo(
        candidate=first.next_candidate,
        history=first.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-1",
        prepare_id="prepare-undo-cycle",
    )
    assert isinstance(undone, PreparedProjectCommit)
    assert undone.next_history.can_redo
    before_snapshot = create_project_semantic_snapshot(undone.next_candidate)
    before_history = undone.next_history

    result = execute(
        undone.next_candidate,
        undone.next_history,
        (
            import_change,
            AssetChange(
                before=AssetPresentState(imported),
                after=AssetAbsentState("asset-1"),
            ),
        ),
        revision=2,
        transaction_id="asset-cycle-no-op",
    )

    assert isinstance(result, ProjectEditResult)
    assert result.status is ProjectEditStatus.NO_OP
    assert create_project_semantic_snapshot(undone.next_candidate) == before_snapshot
    assert undone.next_history is before_history
    assert undone.next_history.can_redo
    assert tuple(entry.entry_id for entry in undone.next_history.entries) == (
        "entry-transaction-1",
    )


def test_import_prepare_undo_redo_restores_exact_asset_and_pure_inputs() -> None:
    project = make_project()
    history = empty_history()
    imported_asset = make_asset()
    change = AssetChange(
        before=AssetAbsentState("asset-1"),
        after=AssetPresentState(imported_asset),
    )
    before_snapshot = create_project_semantic_snapshot(project)

    prepared = execute(project, history, (change,))

    assert isinstance(prepared, PreparedProjectCommit)
    assert prepared.next_project_revision == 1
    assert prepared.next_history.cursor == 1
    assert project.assets == ()
    assert history == empty_history()
    assert create_project_semantic_snapshot(project) == before_snapshot
    assert prepared.next_candidate.get_asset("asset-1") is imported_asset

    undone = prepare_project_undo(
        candidate=prepared.next_candidate,
        history=prepared.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-1",
        prepare_id="prepare-undo",
    )
    assert isinstance(undone, PreparedProjectCommit)
    assert undone.next_candidate.assets == ()
    assert undone.next_history.cursor == 0
    assert undone.next_project_revision == 2

    redone = prepare_project_redo(
        candidate=undone.next_candidate,
        history=undone.next_history,
        project_revision=2,
        session_id="session-1",
        base_state_id="state-2",
        prepare_id="prepare-redo",
    )
    assert isinstance(redone, PreparedProjectCommit)
    assert redone.next_candidate.get_asset("asset-1") is imported_asset
    assert redone.next_candidate.get_asset("asset-1") == imported_asset
    assert redone.next_history.cursor == 1
    assert redone.next_project_revision == 3


def test_asset_replacement_preserves_existing_order_and_import_appends() -> None:
    first = make_asset(asset_id="asset-0")
    second = make_asset()
    project = make_project(first)
    project.add_asset(
        asset_id=second.id,
        name=second.name,
        semantic_media_target=second.semantic_media_target,
        expected_media_baseline=second.expected_media_baseline,
        streams=second.streams,
        metadata=second.metadata,
    )
    imported = make_asset(asset_id="asset-2")
    imported_result = execute(
        project,
        empty_history(),
        (AssetChange(AssetAbsentState("asset-2"), AssetPresentState(imported)),),
    )
    assert isinstance(imported_result, PreparedProjectCommit)
    assert tuple(asset.id for asset in imported_result.next_candidate.assets) == (
        "asset-0",
        "asset-1",
        "asset-2",
    )

    replacement = make_asset(
        asset_id="asset-0",
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/first-replaced.mov",
        ),
    )
    replaced_result = execute(
        project,
        empty_history(),
        (AssetChange(AssetPresentState(first), AssetPresentState(replacement)),),
    )
    assert isinstance(replaced_result, PreparedProjectCommit)
    assert tuple(asset.id for asset in replaced_result.next_candidate.assets) == (
        "asset-0",
        "asset-1",
    )
    assert replaced_result.next_candidate.assets[0] == replacement


def test_accept_only_changes_baseline_and_relink_preserves_it() -> None:
    current = make_asset()
    accepted = make_asset(expected_media_baseline=baseline())
    project = make_project(current)

    accepted_result = execute(
        project,
        empty_history(),
        (
            AssetChange(
                before=AssetPresentState(current),
                after=AssetPresentState(accepted),
            ),
        ),
    )
    assert isinstance(accepted_result, PreparedProjectCommit)
    accepted_asset = accepted_result.next_candidate.get_asset("asset-1")
    assert accepted_asset.semantic_media_target == current.semantic_media_target
    assert accepted_asset.expected_media_baseline == accepted.expected_media_baseline
    assert accepted_asset.streams == current.streams
    assert accepted_asset.metadata == current.metadata
    assert accepted_result.next_candidate.timeline == project.timeline
    assert accepted_result.next_candidate.sequence == project.sequence

    relinked = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/other/location/camera.mov",
        ),
        expected_media_baseline=accepted.expected_media_baseline,
    )
    relink_result = execute(
        accepted_result.next_candidate,
        accepted_result.next_history,
        (
            AssetChange(
                before=AssetPresentState(accepted),
                after=AssetPresentState(relinked),
            ),
        ),
        revision=1,
        transaction_id="relink",
    )
    assert isinstance(relink_result, PreparedProjectCommit)
    relinked_asset = relink_result.next_candidate.get_asset("asset-1")
    assert relinked_asset.semantic_media_target == relinked.semantic_media_target
    assert relinked_asset.expected_media_baseline == accepted.expected_media_baseline
    assert relinked_asset.streams == accepted.streams
    assert relinked_asset.metadata == accepted.metadata


def test_replace_success_and_opaque_undo_restore_exact_states() -> None:
    old_asset = make_asset(expected_media_baseline=baseline())
    replacement = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/replaced.mov",
        ),
        expected_media_baseline=baseline(),
        name="Replaced",
    )
    project = make_project(old_asset)
    result = execute(
        project,
        empty_history(),
        (AssetChange(AssetPresentState(old_asset), AssetPresentState(replacement)),),
    )
    assert isinstance(result, PreparedProjectCommit)
    assert result.next_candidate.get_asset("asset-1") == replacement

    opaque = make_asset(target=OpaqueLegacyMediaTarget("legacy://camera"))
    opaque_project = make_project(opaque)
    local = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/relinked.mov",
        )
    )
    relink = execute(
        opaque_project,
        empty_history(),
        (AssetChange(AssetPresentState(opaque), AssetPresentState(local)),),
    )
    assert isinstance(relink, PreparedProjectCommit)
    undo = prepare_project_undo(
        candidate=relink.next_candidate,
        history=relink.next_history,
        project_revision=1,
        session_id="session-1",
        base_state_id="state-1",
        prepare_id="prepare-undo-opaque",
    )
    assert isinstance(undo, PreparedProjectCommit)
    restored = undo.next_candidate.get_asset("asset-1")
    assert restored == opaque
    assert isinstance(restored.semantic_media_target, OpaqueLegacyMediaTarget)
    assert restored.expected_media_baseline is None


def test_wrong_asset_before_is_a_structured_conflict_without_partial_apply() -> None:
    current = make_asset()
    wrong_before = make_asset(name="Wrong current")
    replacement = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/replacement.mov",
        )
    )
    project = make_project(current)
    history = empty_history()
    before = create_project_semantic_snapshot(project)

    result = execute(
        project,
        history,
        (
            AssetChange(
                before=AssetPresentState(wrong_before),
                after=AssetPresentState(replacement),
            ),
        ),
    )

    assert isinstance(result, ProjectEditResult)
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.MUTATION_CONFLICT
    assert thaw_json(result.error.details)["reason"] == "asset_state_mismatch"
    assert create_project_semantic_snapshot(project) == before
    assert history == empty_history()


def test_replace_that_breaks_stream_reference_is_atomic() -> None:
    current = make_asset()
    project = make_project(current)
    editor = project.edit_timeline("timeline-1")
    track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
    )
    editor.insert_media_clip(
        track_id=track.id,
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
        name="Camera clip",
        conform=ConformPolicy.NONE,
        clip_id="clip-1",
    )
    before = create_project_semantic_snapshot(project)
    replacement = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/broken.mov",
        ),
        streams=(video_stream("different-video"),),
    )

    result = execute(
        project,
        empty_history(),
        (AssetChange(AssetPresentState(current), AssetPresentState(replacement)),),
    )

    assert isinstance(result, ProjectEditResult)
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert create_project_semantic_snapshot(project) == before
    assert project.get_asset("asset-1") == current


def test_asset_prepare_does_not_access_cwd_or_filesystem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def forbidden(name: str):
        def fail(*_args: object, **_kwargs: object) -> object:
            calls.append(name)
            raise AssertionError(f"forbidden filesystem access: {name}")

        return fail

    monkeypatch.setattr("os.getcwd", forbidden("getcwd"))
    monkeypatch.setattr("os.stat", forbidden("stat"))
    monkeypatch.setattr(Path, "exists", forbidden("exists"))
    monkeypatch.setattr(Path, "resolve", forbidden("resolve"))

    current = make_asset()
    replacement = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/replacement.mov",
        )
    )
    result = execute(
        make_project(current),
        empty_history(),
        (AssetChange(AssetPresentState(current), AssetPresentState(replacement)),),
    )

    assert isinstance(result, PreparedProjectCommit)
    assert calls == []


def test_mixed_asset_and_settings_changes_follow_declared_application_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = make_asset()
    replacement = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/new.mov",
        )
    )
    project = make_project(current)
    asset_change = AssetChange(
        before=AssetPresentState(current),
        after=AssetPresentState(replacement),
    )
    settings_change = ProgramSettingsChange(
        sequence_id="sequence-1",
        before=settings(),
        after=settings(width=1_280),
    )
    calls: list[str] = []
    original_asset = _TargetProject._replace_asset
    original_settings = _TargetProject._replace_program_settings

    def record_asset(self: _TargetProject, **kwargs: object) -> None:
        calls.append("asset")
        original_asset(self, **kwargs)  # type: ignore[arg-type]

    def record_settings(self: _TargetProject, value: ProgramSettings) -> None:
        calls.append("settings")
        original_settings(self, value)

    monkeypatch.setattr(_TargetProject, "_replace_asset", record_asset)
    monkeypatch.setattr(
        _TargetProject,
        "_replace_program_settings",
        record_settings,
    )
    result = execute(project, empty_history(), (settings_change, asset_change))

    assert isinstance(result, PreparedProjectCommit)
    assert calls == ["settings", "asset"]
    assert result.next_candidate.sequence.program_settings == settings(width=1_280)
    assert result.next_candidate.get_asset("asset-1") == replacement


def test_graph_settings_asset_changes_follow_declared_application_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = make_asset()
    replacement = make_asset(
        target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/project/media/ordered.mov",
        )
    )
    project = make_project(current)
    editor = project.edit_timeline("timeline-1")
    track = editor.add_track(
        track_id="track-s1",
        name="S1",
        kind=TrackKind.SUBTITLE,
    )
    editor.insert_text_clip(
        track_id=track.id,
        text="Caption",
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        name="Caption",
        clip_id="clip-text",
    )
    item = project.timeline.get_item("clip-text")
    placed = PlacedClipSnapshot(
        track_id=track.id,
        clip=ClipSnapshot.from_item(item),
    )
    moved = replace(
        placed,
        clip=replace(
            placed.clip,
            timeline_range=TimeRange(Time.seconds(1), placed.clip.timeline_range.duration),
        ),
    )
    graph_change = TimelineGraphChange(
        before=TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(placed,),
        ),
        after=TimelineGraphParticipantState(
            timeline_id="timeline-1",
            clips=(moved,),
        ),
    )
    settings_change = ProgramSettingsChange(
        sequence_id="sequence-1",
        before=settings(),
        after=settings(width=1_280),
    )
    asset_change = AssetChange(
        before=AssetPresentState(current),
        after=AssetPresentState(replacement),
    )
    calls: list[str] = []
    original_apply = history_engine._apply_change

    def record_apply(candidate: _TargetProject, change: object, **kwargs: object):
        calls.append(type(change).__name__)
        return original_apply(candidate, change, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(history_engine, "_apply_change", record_apply)
    result = execute(
        project,
        empty_history(),
        (graph_change, settings_change, asset_change),
    )

    assert isinstance(result, PreparedProjectCommit)
    assert calls == [
        "TimelineGraphChange",
        "ProgramSettingsChange",
        "AssetChange",
    ]
    assert (
        result.next_candidate.timeline.get_item("clip-text").timeline_range.start
        == Time.seconds(1)
    )
    assert result.next_candidate.sequence.program_settings == settings(width=1_280)
    assert result.next_candidate.get_asset("asset-1") == replacement
