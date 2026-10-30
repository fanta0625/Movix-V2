"""Editing-layer media organization: one transaction, one history entry.

The bin hierarchy, Asset membership and low-risk Asset metadata are persistent
Project content, so every operation below must commit through the single
``ProjectSession`` transaction, report the same-value case as a formal no-op,
reject illegal hierarchies with zero side effects, and round-trip through
Undo/Redo and the document codec.
"""

from __future__ import annotations

import pytest

from movix.core import (
    AssetUserMetadata,
    CoreError,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaBin,
    MediaPathFlavor,
    ProjectDocumentContext,
    create_project_semantic_snapshot,
    media_bin_path_label,
)
from movix.core._project_codec import project_from_bytes, project_to_bytes
from movix.editing import (
    CreateMediaBinEdit,
    DeleteMediaBinEdit,
    MoveMediaAssetsToBinEdit,
    MoveMediaBinEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    RenameMediaBinEdit,
    SetAssetUserMetadataEdit,
)

from tests.app.test_track_add_remove import stage_session
from tests.core.support import make_empty_project


_CONTEXT = ProjectDocumentContext(
    MediaPathFlavor.POSIX, "/projects/edit.movix"
)


def _project(*asset_ids: str):
    from movix.core import Time, VideoStream

    project = make_empty_project(name="Bins", project_id="project-bins")
    for asset_id in asset_ids:
        project.add_asset(
            asset_id=asset_id,
            name=f"Camera {asset_id}",
            semantic_media_target=LocalSemanticMediaTarget(
                MediaPathFlavor.POSIX, f"/media/{asset_id}.mov"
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


def _session(**kwargs):
    _, session = stage_session(**kwargs)
    return session


def _undo(session):
    return session.editing.undo(
        expected=session.observe().editing.version
    )


def _redo(session):
    return session.editing.redo(
        expected=session.observe().editing.version
    )


def _execute(session, operations, name="Media organization"):
    return session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=tuple(operations),
            name=name,
        )
    )


def _bin_ids(session):
    return tuple(value.id for value in session.observe().project.media_bins)


def test_create_bin_commits_one_history_entry_and_reports_dirty() -> None:
    session = _session(project=_project("a"))
    before = session.observe()
    result = _execute(
        session,
        [CreateMediaBinEdit(MediaBin("bin-footage", "Footage"))],
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert _bin_ids(session) == ("bin-footage",)
    assert after.state.is_dirty is True
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    assert after.state.project_revision == before.state.project_revision + 1


def test_create_bin_rejects_duplicate_sibling_name_without_side_effects() -> None:
    session = _session(project=_project("a"))
    _execute(session, [CreateMediaBinEdit(MediaBin("bin-1", "Footage"))])
    before = session.observe()
    result = _execute(
        session,
        [CreateMediaBinEdit(MediaBin("bin-2", "footage"))],
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert _bin_ids(session) == ("bin-1",)
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history.entry_count == before.editing.history.entry_count


def test_rename_and_move_are_reversible_and_no_op_aware() -> None:
    session = _session(project=_project("a"))
    _execute(
        session,
        [
            CreateMediaBinEdit(MediaBin("bin-a", "A")),
            CreateMediaBinEdit(MediaBin("bin-b", "B")),
        ],
        name="Create bins",
    )
    entries = session.observe().editing.history.entry_count
    result = _execute(session, [RenameMediaBinEdit("bin-b", "Bee")])
    assert result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.get_media_bin("bin-b").name == "Bee"
    moved = _execute(session, [MoveMediaBinEdit("bin-b", "bin-a")])
    assert moved.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.get_media_bin("bin-b").parent_id == "bin-a"

    no_op = _execute(session, [RenameMediaBinEdit("bin-b", "Bee")])
    assert no_op.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == entries + 2

    _undo(session)
    assert session.observe().project.get_media_bin("bin-b").parent_id is None
    _undo(session)
    assert session.observe().project.get_media_bin("bin-b").name == "B"
    _redo(session)
    _redo(session)
    assert session.observe().project.get_media_bin("bin-b").parent_id == "bin-a"


def test_delete_non_empty_bin_promotes_members_in_one_transaction() -> None:
    session = _session(project=_project("a", "b"))
    _execute(
        session,
        [
            CreateMediaBinEdit(MediaBin("bin-parent", "Parent")),
            CreateMediaBinEdit(MediaBin("bin-child", "Child", "bin-parent")),
            MoveMediaAssetsToBinEdit(("a",), "bin-child"),
            MoveMediaAssetsToBinEdit(("b",), "bin-parent"),
        ],
        name="Organize media",
    )
    before = session.observe()
    result = _execute(session, [DeleteMediaBinEdit("bin-child")])
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    assert _bin_ids(session) == ("bin-parent",)
    assert after.project.get_asset("a").media_bin_id == "bin-parent"
    assert after.project.get_asset("b").media_bin_id == "bin-parent"
    # One transaction and one history entry for the whole promotion.
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    assert after.state.project_revision == before.state.project_revision + 1
    # Undo restores the deleted bin and the exact original membership.
    _undo(session)
    restored = session.observe().project
    assert _bin_ids(session) == ("bin-parent", "bin-child")
    assert restored.get_asset("a").media_bin_id == "bin-child"
    assert restored.get_asset("b").media_bin_id == "bin-parent"


def test_delete_root_bin_is_one_atomic_change() -> None:
    session = _session(project=_project("a"))
    _execute(
        session,
        [
            CreateMediaBinEdit(MediaBin("bin-parent", "Parent")),
            CreateMediaBinEdit(MediaBin("bin-child", "Child", "bin-parent")),
            MoveMediaAssetsToBinEdit(("a",), "bin-parent"),
        ],
        name="Organize media",
    )
    _execute(session, [DeleteMediaBinEdit("bin-parent")])
    project = session.observe().project
    assert _bin_ids(session) == ("bin-child",)
    assert project.get_media_bin("bin-child").parent_id is None
    assert project.get_asset("a").media_bin_id is None


def test_move_assets_batch_is_atomic_and_no_op_aware() -> None:
    session = _session(project=_project("a", "b", "c"))
    _execute(session, [CreateMediaBinEdit(MediaBin("bin-1", "One"))])
    entries = session.observe().editing.history.entry_count
    result = _execute(
        session,
        [MoveMediaAssetsToBinEdit(("a", "b"), "bin-1")],
    )
    assert result.status is ProjectEditStatus.COMMITTED
    project = session.observe().project
    assert project.get_asset("a").media_bin_id == "bin-1"
    assert project.get_asset("b").media_bin_id == "bin-1"
    assert project.get_asset("c").media_bin_id is None
    assert session.observe().editing.history.entry_count == entries + 1

    no_op = _execute(session, [MoveMediaAssetsToBinEdit(("a", "b"), "bin-1")])
    assert no_op.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == entries + 1

    before = session.observe()
    rejected = _execute(
        session,
        [MoveMediaAssetsToBinEdit(("a", "missing"), "bin-1")],
    )
    assert rejected.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert after.project.get_asset("a").media_bin_id == "bin-1"


def test_move_into_missing_bin_rejects_every_asset() -> None:
    session = _session(project=_project("a", "b"))
    before = session.observe()
    result = _execute(
        session,
        [MoveMediaAssetsToBinEdit(("a", "b"), "bin-missing")],
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert all(asset.media_bin_id is None for asset in after.project.assets)


def test_non_tree_move_and_cycle_are_rejected_without_side_effects() -> None:
    session = _session(project=_project("a"))
    _execute(
        session,
        [
            CreateMediaBinEdit(MediaBin("bin-parent", "Parent")),
            CreateMediaBinEdit(MediaBin("bin-child", "Child", "bin-parent")),
        ],
        name="Create bins",
    )
    before = session.observe()
    result = _execute(session, [MoveMediaBinEdit("bin-parent", "bin-child")])
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.project.media_bins == before.project.media_bins
    assert after.state.project_revision == before.state.project_revision


def test_asset_metadata_override_keeps_media_facts_and_clears() -> None:
    session = _session(project=_project("a"))
    original = session.observe().project.get_asset("a")
    result = _execute(
        session,
        [
            SetAssetUserMetadataEdit(
                "a",
                AssetUserMetadata(
                    display_name="Hero",
                    notes="second take",
                    tags=("drone", "B-roll"),
                ),
            )
        ],
    )
    assert result.status is ProjectEditStatus.COMMITTED
    updated = session.observe().project.get_asset("a")
    assert updated.display_name == "Hero"
    assert updated.name == original.name
    assert updated.streams == original.streams
    assert updated.semantic_media_target == original.semantic_media_target
    assert updated.expected_media_baseline == original.expected_media_baseline

    no_op = _execute(
        session,
        [
            SetAssetUserMetadataEdit(
                "a",
                AssetUserMetadata(
                    display_name="Hero",
                    notes="second take",
                    tags=("drone", "B-roll"),
                ),
            )
        ],
    )
    assert no_op.status is ProjectEditStatus.NO_OP

    _execute(session, [SetAssetUserMetadataEdit("a", None)])
    cleared = session.observe().project.get_asset("a")
    assert cleared.user_metadata.is_empty
    assert cleared.display_name == original.name

    _undo(session)
    assert session.observe().project.get_asset("a").display_name == "Hero"


def test_asset_metadata_rejects_invalid_value_before_commit() -> None:
    session = _session(project=_project("a"))
    before = session.observe()
    result = _execute(
        session,
        [SetAssetUserMetadataEdit("missing", AssetUserMetadata(notes="x"))],
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.state.project_revision == before.state.project_revision
    assert after.editing.history.entry_count == before.editing.history.entry_count


def test_organization_survives_save_and_reopen() -> None:
    session = _session(project=_project("a", "b"))
    _execute(
        session,
        [
            CreateMediaBinEdit(MediaBin("bin-parent", "Parent")),
            CreateMediaBinEdit(MediaBin("bin-child", "Child", "bin-parent")),
            MoveMediaAssetsToBinEdit(("a",), "bin-child"),
            SetAssetUserMetadataEdit(
                "a",
                AssetUserMetadata(display_name="Hero", tags=("drone",)),
            ),
        ],
        name="Organize media",
    )
    project = session.observe().project
    encoded = project_to_bytes(project, target_context=_CONTEXT)
    decoded = project_from_bytes(encoded, source_context=_CONTEXT)
    assert decoded.media_bins == project.media_bins
    assert decoded.assets == project.assets
    assert create_project_semantic_snapshot(decoded) == (
        create_project_semantic_snapshot(project)
    )
    assert media_bin_path_label(decoded.media_bins, "bin-child") == (
        "Parent / Child"
    )


def test_delete_bin_does_not_touch_clips() -> None:
    """A bin delete never becomes a Timeline change."""

    session = _session(project=_project("a"))
    _execute(session, [CreateMediaBinEdit(MediaBin("bin-1", "One"))])
    before = session.observe().project.timeline
    result = _execute(session, [DeleteMediaBinEdit("bin-1")])
    assert result.status is ProjectEditStatus.COMMITTED
    assert session.observe().project.timeline == before
    # The bin-only edit does not create a Timeline graph change, so the
    # transaction carries no graph identity.
    assert session.observe().editing.history.entry_count == 2


def test_relink_replace_and_reselect_preserve_organization() -> None:
    from movix.core import LocalSemanticMediaTarget
    from movix.editing import (
        RelinkMediaAssetEdit,
        ReplaceMediaAssetEdit,
        ReselectMediaStreamsEdit,
    )

    session = _session(project=_project("a"))
    _execute(
        session,
        [
            CreateMediaBinEdit(MediaBin("bin-1", "Footage")),
            MoveMediaAssetsToBinEdit(("a",), "bin-1"),
            SetAssetUserMetadataEdit(
                "a", AssetUserMetadata(display_name="Hero", tags=("drone",))
            ),
        ],
        name="Organize media",
    )
    before = session.observe().project.get_asset("a")
    stream = before.streams[0]
    relinked = _execute(
        session,
        [
            RelinkMediaAssetEdit(
                "a",
                LocalSemanticMediaTarget(
                    MediaPathFlavor.POSIX, "/media/moved-a.mov"
                ),
            )
        ],
        name="Relink",
    )
    assert relinked.status == ProjectEditStatus.COMMITTED
    after_relink = session.observe().project.get_asset("a")
    assert after_relink.media_bin_id == "bin-1"
    assert after_relink.user_metadata == before.user_metadata

    replaced = _execute(
        session,
        [
            ReplaceMediaAssetEdit(
                "a",
                after_relink.semantic_media_target,
                after_relink.streams,
                __import__(
                    "tests.preflight.expected_media_support",
                    fromlist=["expected_media_baseline"],
                ).expected_media_baseline(),
            )
        ],
        name="Replace",
    )
    assert replaced.status == ProjectEditStatus.COMMITTED
    after_replace = session.observe().project.get_asset("a")
    assert after_replace.media_bin_id == "bin-1"
    assert after_replace.user_metadata == before.user_metadata

    reselected = _execute(
        session,
        [
            ReselectMediaStreamsEdit(
                "a",
                after_replace.streams,
                after_replace.confirmed_stream_ids,
                None,
            )
        ],
        name="Reselect",
    )
    assert reselected.status == ProjectEditStatus.COMMITTED
    after_reselect = session.observe().project.get_asset("a")
    assert after_reselect.media_bin_id == "bin-1"
    assert after_reselect.user_metadata == before.user_metadata
    assert after_reselect.streams == after_replace.streams
