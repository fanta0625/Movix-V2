"""Core media organization: controlled bins and low-risk Asset metadata."""

from __future__ import annotations

import json
import pytest

from movix.core import (
    ASSET_METADATA_TAG_MAX_COUNT,
    Asset,
    MEDIA_BIN_MAX_DEPTH,
    AssetUserMetadata,
    CoreError,
    ErrorCode,
    MediaBin,
    ProjectDocumentContext,
    media_bin_path,
    media_bin_path_label,
    media_bin_subtree_ids,
    normalize_asset_tags,
)
from movix.core._media_target import (
    LocalSemanticMediaTarget,
    MediaPathFlavor,
)
from movix.core._project_codec import (
    PROJECT_JSON_V17_SCHEMA,
    PROJECT_JSON_V18_SCHEMA,
    project_from_dict,
    project_to_dict,
)
from movix.core._project_snapshot import (
    create_cover_content_digest,
    create_project_semantic_snapshot,
)
from tests.core.support import make_empty_project


_CONTEXT = ProjectDocumentContext(
    MediaPathFlavor.POSIX, "/projects/example.movix"
)


def _target(path: str) -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(MediaPathFlavor.POSIX, path)


def _project():
    return make_empty_project(name="Bins", project_id="project-bins")


def _project_with_asset():
    project = _project()
    project.add_asset(
        asset_id="asset-a",
        name="A001_C003.mov",
        semantic_media_target=_target("/media/a.mov"),
        streams=_video_streams("asset-a"),
    )
    return project


def _video_streams(asset_id: str):
    from movix.core import (
        ContainerStreamBinding,
        FrameRate,
        StreamKind,
        Time,
        VideoStream,
    )

    return (
        VideoStream(
            id=f"{asset_id}-video",
            duration=Time.seconds(2),
            frame_rate=FrameRate(25),
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        ),
    )


def _tree(project):
    project.add_media_bin(MediaBin("bin-footage", "Footage"))
    project.add_media_bin(MediaBin("bin-aerial", "Aerial", "bin-footage"))
    project.add_media_bin(MediaBin("bin-city", "City", "bin-aerial"))
    project.add_media_bin(MediaBin("bin-audio", "Audio"))
    return project


# -- MediaBin value -------------------------------------------------------


def test_media_bin_trims_its_name_and_keeps_identity() -> None:
    value = MediaBin("bin-1", "  Footage  ", None)
    assert value.name == "Footage"
    assert value.parent_id is None
    assert value.id == "bin-1"


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("", "media_bin_name_empty"),
        ("   ", "media_bin_name_empty"),
        ("x" * 101, "media_bin_name_too_long"),
        ("bad\x00name", "media_bin_name_control_character"),
    ],
)
def test_media_bin_rejects_invalid_names(name: str, reason: str) -> None:
    with pytest.raises(CoreError) as raised:
        MediaBin("bin-1", name)
    assert raised.value.code is ErrorCode.INVALID_MEDIA_BIN
    assert raised.value.details["reason"] == reason


def test_media_bin_rejects_self_parent() -> None:
    with pytest.raises(CoreError) as raised:
        MediaBin("bin-1", "Footage", "bin-1")
    assert raised.value.details["reason"] == "media_bin_cycle"


def test_media_bin_paths_and_subtrees_use_the_persistent_order() -> None:
    project = _tree(_project())
    assert [value.name for value in media_bin_path(project.media_bins, "bin-city")] == [
        "Footage",
        "Aerial",
        "City",
    ]
    assert media_bin_path_label(project.media_bins, "bin-city") == (
        "Footage / Aerial / City"
    )
    assert media_bin_subtree_ids(project.media_bins, "bin-footage") == frozenset(
        {"bin-footage", "bin-aerial", "bin-city"}
    )
    assert media_bin_path(project.media_bins, "missing") == ()
    assert media_bin_path_label(project.media_bins, "missing") == ""


def test_sibling_names_are_unique_case_insensitively_but_cross_parent_ok() -> None:
    project = _project()
    project.add_media_bin(MediaBin("bin-1", "Footage"))
    with pytest.raises(CoreError) as raised:
        project.add_media_bin(MediaBin("bin-2", "footage"))
    assert raised.value.details["reason"] == "media_bin_name_duplicate"
    assert len(project.media_bins) == 1
    project.add_media_bin(MediaBin("bin-3", "footage", "bin-1"))
    assert len(project.media_bins) == 2


def test_bin_hierarchy_rejects_cycles_and_unknown_parents() -> None:
    project = _tree(_project())
    with pytest.raises(CoreError) as raised:
        project.move_media_bin("bin-footage", "bin-city")
    assert raised.value.details["reason"] == "media_bin_cycle"
    with pytest.raises(CoreError) as raised:
        project.move_media_bin("bin-footage", "bin-footage")
    assert raised.value.details["reason"] == "media_bin_cycle"
    with pytest.raises(CoreError) as raised:
        project.move_media_bin("bin-footage", "bin-missing")
    assert raised.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_bin_hierarchy_enforces_the_depth_bound() -> None:
    project = _project()
    parent = None
    for depth in range(MEDIA_BIN_MAX_DEPTH):
        bin_id = f"bin-{depth}"
        project.add_media_bin(MediaBin(bin_id, f"Level {depth}", parent))
        parent = bin_id
    with pytest.raises(CoreError) as raised:
        project.add_media_bin(MediaBin("bin-too-deep", "Too deep", parent))
    assert raised.value.details["reason"] == "media_bin_depth_exceeded"


def test_duplicate_bin_identity_is_rejected() -> None:
    project = _project()
    project.add_media_bin(MediaBin("bin-1", "Footage"))
    with pytest.raises(CoreError) as raised:
        project.add_media_bin(MediaBin("bin-1", "Other"))
    assert raised.value.code is ErrorCode.DUPLICATE_ID


def test_rename_and_move_preserve_identity_and_order() -> None:
    project = _tree(_project())
    renamed = project.rename_media_bin("bin-aerial", "Drone")
    assert renamed.id == "bin-aerial"
    assert renamed.parent_id == "bin-footage"
    assert [value.id for value in project.media_bins] == [
        "bin-footage",
        "bin-aerial",
        "bin-city",
        "bin-audio",
    ]
    moved = project.move_media_bin("bin-aerial", "bin-audio")
    assert moved.parent_id == "bin-audio"
    assert media_bin_path_label(project.media_bins, "bin-city") == (
        "Audio / Drone / City"
    )
    # Same-value edits are pure no-ops on the value object.
    assert project.rename_media_bin("bin-audio", "Audio") == MediaBin(
        "bin-audio", "Audio"
    )


# -- Asset membership -----------------------------------------------------


def test_asset_belongs_to_at_most_one_bin_and_keeps_media_identity() -> None:
    project = _tree(_project_with_asset())
    asset = project.assets[0]
    moved = project.move_assets_to_bin(("asset-a",), "bin-city")[0]
    assert moved.media_bin_id == "bin-city"
    # Media identity is untouched by organization.
    assert moved.semantic_media_target == asset.semantic_media_target
    assert moved.streams == asset.streams
    assert moved.confirmed_stream_ids == asset.confirmed_stream_ids
    assert moved.name == asset.name
    assert project.move_assets_to_bin(("asset-a",), "bin-city")[0] == moved
    cleared = project.move_assets_to_bin(("asset-a",), None)[0]
    assert cleared.media_bin_id is None


def test_batch_move_is_atomic_on_unknown_identities() -> None:
    project = _tree(_project_with_asset())
    project.add_asset(
        asset_id="asset-b",
        name="B.mov",
        semantic_media_target=project.assets[0].semantic_media_target,
        streams=_video_streams("asset-b"),
    )
    with pytest.raises(CoreError):
        project.move_assets_to_bin(("asset-a", "asset-missing"), "bin-audio")
    assert all(asset.media_bin_id is None for asset in project.assets)
    with pytest.raises(CoreError):
        project.move_assets_to_bin(("asset-a", "asset-b"), "bin-missing")
    assert all(asset.media_bin_id is None for asset in project.assets)
    with pytest.raises(CoreError):
        project.move_assets_to_bin(("asset-a", "asset-a"), "bin-audio")
    assert all(asset.media_bin_id is None for asset in project.assets)


def test_unknown_bin_at_asset_creation_is_rejected() -> None:
    project = _project()
    with pytest.raises(CoreError) as raised:
        project.add_asset(
            asset_id="asset-a",
            name="A.mov",
            semantic_media_target=_target("/media/a.mov"),
            streams=_video_streams("asset-a"),
            media_bin_id="bin-missing",
        )
    assert raised.value.code is ErrorCode.ENTITY_NOT_FOUND
    assert project.assets == ()


def test_delete_bin_promotes_children_and_assets_to_the_parent() -> None:
    project = _tree(_project_with_asset())
    project.move_assets_to_bin(("asset-a",), "bin-aerial")
    removed = project.remove_media_bin("bin-aerial")
    assert removed.id == "bin-aerial"
    assert project.find_media_bin("bin-aerial") is None
    # Children are re-parented, not deleted, and the Asset keeps a home.
    assert project.get_media_bin("bin-city").parent_id == "bin-footage"
    assert project.assets[0].media_bin_id == "bin-footage"
    # Disk/Project identity is untouched: the Asset is still the same object set.
    assert [value.id for value in project.assets] == ["asset-a"]


def test_delete_root_bin_moves_members_to_unclassified() -> None:
    project = _tree(_project_with_asset())
    project.move_assets_to_bin(("asset-a",), "bin-footage")
    project.remove_media_bin("bin-footage")
    assert project.get_media_bin("bin-aerial").parent_id is None
    assert project.assets[0].media_bin_id is None


def test_delete_bin_rejects_unknown_identity() -> None:
    project = _tree(_project())
    with pytest.raises(CoreError) as raised:
        project.remove_media_bin("bin-missing")
    assert raised.value.code is ErrorCode.ENTITY_NOT_FOUND


# -- Asset metadata -------------------------------------------------------


def test_user_metadata_normalizes_display_name_notes_and_tags() -> None:
    value = AssetUserMetadata(
        display_name="  Hero shot  ",
        notes="  first take\nkeep  ",
        tags=("B-roll", "b-roll", "  Drone  "),
    )
    assert value.display_name == "Hero shot"
    assert value.notes == "first take\nkeep"
    assert value.tags == ("B-roll", "Drone")
    assert not value.is_empty
    assert AssetUserMetadata().is_empty
    assert AssetUserMetadata(notes="   ").is_empty


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"display_name": "   "}, "display_name_empty"),
        ({"display_name": "x" * 201}, "display_name_too_long"),
        ({"display_name": "bad\nname"}, "display_name_control_character"),
        ({"notes": "bad\x00note"}, "asset_notes_control_character"),
        ({"notes": "x" * 4_001}, "asset_notes_too_long"),
        ({"tags": ("",)}, "asset_tag_empty"),
        ({"tags": ("a,b",)}, "asset_tag_separator"),
        ({"tags": ("x" * 65,)}, "asset_tag_too_long"),
        (
            {
                "tags": tuple(
                    f"tag{index}"
                    for index in range(ASSET_METADATA_TAG_MAX_COUNT + 1)
                )
            },
            "asset_tags_too_many",
        ),
    ],
)
def test_user_metadata_rejects_invalid_input(kwargs: dict, reason: str) -> None:
    with pytest.raises(CoreError) as raised:
        AssetUserMetadata(**kwargs)
    assert raised.value.code is ErrorCode.INVALID_ASSET
    assert raised.value.details["reason"] == reason


def test_asset_metadata_override_keeps_the_original_name() -> None:
    project = _project_with_asset()
    updated = project.set_asset_user_metadata(
        "asset-a",
        AssetUserMetadata(display_name="Hero", notes="note", tags=("drone",)),
    )
    assert updated.name == "A001_C003.mov"
    assert updated.display_name == "Hero"
    cleared = project.set_asset_user_metadata("asset-a", None)
    assert cleared.display_name == "A001_C003.mov"
    assert cleared.user_metadata.is_empty
    assert cleared.streams == updated.streams
    assert cleared.semantic_media_target == updated.semantic_media_target


def test_asset_metadata_rejects_unknown_asset() -> None:
    project = _project()
    with pytest.raises(CoreError) as raised:
        project.set_asset_user_metadata("asset-missing", AssetUserMetadata())
    assert raised.value.code is ErrorCode.ENTITY_NOT_FOUND


def test_normalize_asset_tags_requires_a_sequence() -> None:
    assert normalize_asset_tags(("A", "b")) == ("A", "b")
    with pytest.raises(CoreError):
        normalize_asset_tags("A,b")


# -- Document codec -------------------------------------------------------


def _document(project):
    return project_to_dict(project, target_context=_CONTEXT)


def test_document_round_trips_bins_and_asset_organization() -> None:
    project = _tree(_project_with_asset())
    project.move_assets_to_bin(("asset-a",), "bin-aerial")
    project.set_asset_user_metadata(
        "asset-a",
        AssetUserMetadata(display_name="Hero", notes="keep", tags=("drone",)),
    )
    document = _document(project)
    assert document["schema"] == PROJECT_JSON_V18_SCHEMA
    assert document["media_bins"] == [
        {"id": "bin-footage", "name": "Footage", "parent_id": None},
        {"id": "bin-aerial", "name": "Aerial", "parent_id": "bin-footage"},
        {"id": "bin-city", "name": "City", "parent_id": "bin-aerial"},
        {"id": "bin-audio", "name": "Audio", "parent_id": None},
    ]
    asset = document["assets"][0]
    assert asset["media_bin_id"] == "bin-aerial"
    assert asset["user_metadata"] == {
        "display_name": "Hero",
        "notes": "keep",
        "tags": ["drone"],
    }
    decoded = project_from_dict(document, source_context=_CONTEXT)
    assert decoded.media_bins == project.media_bins
    assert decoded.assets == project.assets
    assert decoded.assets[0].streams == project.assets[0].streams
    assert decoded.assets[0].expected_media_baseline == (
        project.assets[0].expected_media_baseline
    )


def test_document_encodes_absent_overrides_as_null() -> None:
    project = _project_with_asset()
    document = _document(project)
    assert document["media_bins"] == []
    assert document["assets"][0]["media_bin_id"] is None
    assert document["assets"][0]["user_metadata"] is None
    decoded = project_from_dict(document, source_context=_CONTEXT)
    assert decoded.assets[0].user_metadata.is_empty


def _mutated(document, mutation):
    cloned = json.loads(json.dumps(document))
    mutation(cloned)
    return cloned


@pytest.mark.parametrize(
    "mutation",
    [
        pytest.param(
            lambda doc: doc.pop("media_bins"),
            id="missing-media-bins",
        ),
        pytest.param(
            lambda doc: doc["assets"][0].pop("media_bin_id"),
            id="missing-asset-bin",
        ),
        pytest.param(
            lambda doc: doc["assets"][0].pop("user_metadata"),
            id="missing-user-metadata",
        ),
        pytest.param(
            lambda doc: doc["assets"][0].update({"bin": "bin-footage"}),
            id="unknown-asset-field",
        ),
        pytest.param(
            lambda doc: doc["media_bins"].append(
                {"id": "bin-x", "name": "X", "parent_id": None, "order": 1}
            ),
            id="unknown-bin-field",
        ),
        pytest.param(
            lambda doc: doc["media_bins"].append(
                {"id": "bin-a", "name": "A", "parent_id": None}
            )
            or doc["media_bins"].append(
                {"id": "bin-b", "name": "a", "parent_id": None}
            ),
            id="duplicate-sibling-name",
        ),
        pytest.param(
            lambda doc: doc["media_bins"].extend(
                [
                    {"id": "bin-a", "name": "A", "parent_id": "bin-b"},
                    {"id": "bin-b", "name": "B", "parent_id": "bin-a"},
                ]
            ),
            id="cycle",
        ),
        pytest.param(
            lambda doc: doc["media_bins"].append(
                {"id": "bin-a", "name": "A", "parent_id": "bin-missing"}
            ),
            id="missing-parent",
        ),
        pytest.param(
            lambda doc: doc["assets"][0].update({"media_bin_id": "bin-missing"}),
            id="asset-bin-missing",
        ),
        pytest.param(
            lambda doc: doc["assets"][0].update(
                {
                    "user_metadata": {
                        "display_name": None,
                        "notes": None,
                        "tags": ["a,b"],
                    }
                }
            ),
            id="invalid-tags",
        ),
        pytest.param(
            lambda doc: doc["assets"][0].update(
                {
                    "user_metadata": {
                        "display_name": None,
                        "notes": None,
                        "tags": [],
                        "extra": 1,
                    }
                }
            ),
            id="unknown-metadata-field",
        ),
        pytest.param(
            lambda doc: doc.update({"schema": PROJECT_JSON_V17_SCHEMA}),
            id="previous-schema",
        ),
    ],
)
def test_document_rejects_invalid_organization(mutation) -> None:
    document = _document(_project_with_asset())
    with pytest.raises(Exception):
        project_from_dict(
            _mutated(document, mutation), source_context=_CONTEXT
        )


# -- Snapshot / cover digest ---------------------------------------------


def test_semantic_snapshot_includes_organization() -> None:
    project = _project_with_asset()
    baseline = create_project_semantic_snapshot(project)
    project.add_media_bin(MediaBin("bin-1", "Footage"))
    after_bin = create_project_semantic_snapshot(project)
    assert after_bin != baseline
    project.move_assets_to_bin(("asset-a",), "bin-1")
    after_move = create_project_semantic_snapshot(project)
    assert after_move != after_bin
    project.set_asset_user_metadata(
        "asset-a", AssetUserMetadata(display_name="Hero")
    )
    assert create_project_semantic_snapshot(project) != after_move


def test_cover_digest_ignores_organization_but_tracks_media_facts() -> None:
    project = _project_with_asset()
    baseline = create_cover_content_digest(project)
    _tree(project)
    project.move_assets_to_bin(("asset-a",), "bin-city")
    project.set_asset_user_metadata(
        "asset-a", AssetUserMetadata(display_name="Hero", tags=("drone",))
    )
    assert create_cover_content_digest(project) == baseline
    changed = _project_with_asset()
    asset = changed.assets[0]
    changed._replace_asset(
        asset_id=asset.id,
        replacement=Asset(
            id=asset.id,
            name="Renamed.mov",
            semantic_media_target=asset.semantic_media_target,
            streams=asset.streams,
            expected_media_baseline=asset.expected_media_baseline,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
        ),
    )
    assert create_cover_content_digest(changed) != baseline
