"""Native Project editing tests for the atomic ``RemoveMediaAssetEdit``.

These tests cover the P1 Asset removal boundary at the editing owner: one
``RemoveMediaAssetEdit`` removes exactly one unreferenced Asset from the
ordered Asset collection, produces exactly one history entry, restores the
exact Asset value and its original position through Undo, and rejects a
referenced or missing Asset without any Project mutation.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import (
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    ProjectEditingErrorCode,
    ProjectEditRequest,
    ProjectEditStatus,
    RemoveMediaAssetEdit,
)

from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip, make_empty_project


def _project_with_assets(*asset_ids: str):
    project = make_empty_project(
        name="Removal",
        project_id="remove-edit-project",
    )
    for asset_id in asset_ids:
        project.add_asset(
            asset_id=asset_id,
            name=f"Camera {asset_id}",
            semantic_media_target=LocalSemanticMediaTarget(
                MediaPathFlavor.POSIX,
                f"/media/{asset_id}.mov",
            ),
            streams=(
                VideoStream(
                    id=f"{asset_id}-video",
                    duration=Time.seconds(1),
                    frame_rate=FrameRate(25),
                ),
            ),
            confirmed_stream_ids=(f"{asset_id}-video",),
        )
    return project


def _remove(session, asset_id: str, *, name: str = "Remove Media Asset"):
    return session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=(RemoveMediaAssetEdit(asset_id),),
            name=name,
            impact_summary=(asset_id,),
        )
    )


def test_remove_unreferenced_asset_commits_one_history_entry() -> None:
    _, session = stage_session(project=_project_with_assets("a", "b", "c"))
    before = session.observe()
    result = _remove(session, "b")
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert tuple(asset.id for asset in after.project.assets) == ("a", "c")
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.state.is_dirty
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count + 1
    )
    assert after.editing.history.next_undo is not None
    assert after.editing.history.next_undo.name == "Remove Media Asset"


def test_undo_restores_exact_asset_and_order_then_redo_removes() -> None:
    _, session = stage_session(project=_project_with_assets("a", "b", "c"))
    before = session.observe()
    removed = before.project.assets[1]
    assert _remove(session, "b").status is ProjectEditStatus.COMMITTED
    committed = session.observe()
    assert tuple(asset.id for asset in committed.project.assets) == ("a", "c")

    undo = session.editing.undo(expected=committed.editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    restored = session.observe()
    assert restored.project.assets == before.project.assets
    assert restored.project.assets[1] == removed
    assert restored.editing.history.next_redo is not None

    redo = session.editing.redo(expected=restored.editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    assert tuple(
        asset.id for asset in session.observe().project.assets
    ) == ("a", "c")


def test_remove_referenced_asset_is_rejected_without_side_effects() -> None:
    project = _project_with_assets("used", "free")
    editor = project.edit_timeline(project.timeline.id)
    video_track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.MEDIA,
    )
    editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id=video_track.id,
        clip_id="clip-v1",
        asset_id="used",
        stream_id="used-video",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(1)),
    )
    _, session = stage_session(project=project)
    before = session.observe()
    result = _remove(session, "used")
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    after = session.observe()
    assert create_project_semantic_snapshot(
        after.project
    ) == create_project_semantic_snapshot(before.project)
    assert after.state == before.state
    assert after.editing == before.editing
    assert tuple(
        asset.id for asset in after.project.assets
    ) == ("used", "free")
    assert after.project.timeline == before.project.timeline


def test_remove_missing_asset_is_rejected() -> None:
    _, session = stage_session(project=_project_with_assets("a"))
    before = session.observe()
    result = _remove(session, "absent")
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    after = session.observe()
    assert after.project.assets == before.project.assets
    assert after.editing.history.entry_count == (
        before.editing.history.entry_count
    )


def test_remove_asset_survives_v05_round_trip(tmp_path: Path) -> None:
    _, session = stage_session(project=_project_with_assets("a", "b", "c"))
    assert _remove(session, "b").status is ProjectEditStatus.COMMITTED
    committed = session.observe().project
    path = (tmp_path / "removed.movix").resolve()
    context = ProjectDocumentContext(
        MediaPathFlavor.WINDOWS if path.drive else MediaPathFlavor.POSIX,
        str(path).replace("\\", "/"),
    )
    path.write_bytes(
        project_to_bytes(committed, target_context=context)
    )
    reread = project_from_bytes(
        path.read_bytes(),
        source_context=context,
    )
    assert tuple(asset.id for asset in reread.assets) == ("a", "c")


def test_remove_asset_edit_requires_a_non_empty_asset_id() -> None:
    with pytest.raises(ValueError):
        RemoveMediaAssetEdit("")
    with pytest.raises(TypeError):
        RemoveMediaAssetEdit(3)  # type: ignore[arg-type]


def test_removing_only_asset_leaves_an_empty_project() -> None:
    _, session = stage_session(project=_project_with_assets("only"))
    result = _remove(session, "only")
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    assert after.assets == ()
    assert after.id == "remove-edit-project"


def test_remove_asset_is_a_stale_revision_request_after_change() -> None:
    _, session = stage_session(project=_project_with_assets("a", "b"))
    before = session.observe()
    stale_version = before.editing.version
    assert _remove(session, "a").status is ProjectEditStatus.COMMITTED
    stale_request = ProjectEditRequest(
        expected=stale_version,
        operations=(RemoveMediaAssetEdit("b"),),
        name="Remove Media Asset",
    )
    result = session.editing.execute(stale_request)
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code in {
        ProjectEditingErrorCode.PROJECT_STALE,
        ProjectEditingErrorCode.TARGET_STALE,
    }
    assert tuple(
        asset.id for asset in session.observe().project.assets
    ) == ("b",)
