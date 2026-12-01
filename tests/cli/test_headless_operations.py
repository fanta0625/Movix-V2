"""Inspect, validate and batch-edit behaviour of the headless surface."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from movix.cli._project import open_project
from movix.cli._operations import (
    edit_project,
    inspect_project,
    operation_catalog,
    validate_project,
)
from movix.cli.errors import OperationFailure
from movix.cli.models import (
    AddClipEffectOperation,
    AddCrossDissolveOperation,
    EditRequest,
    InspectRequest,
    MoveClipOperation,
    SplitClipOperation,
    TrimClipOperation,
    ValidateRequest,
)
from tests.cli import support


def test_inspect_reports_tracks_clip_ids_edit_rate_and_clip_ranges(tmp_path: Path) -> None:
    project = support.build_two_clip_project(tmp_path / "p")

    payload = inspect_project(InspectRequest(project)).to_json()

    assert payload["project"]["edit_rate"] == {"numerator": 25, "denominator": 1}
    assert payload["project"]["canvas"] == {"width": 1_920, "height": 1_080}
    assert payload["project"]["duration_frames"] == 50
    track = payload["tracks"][0]
    assert track["track_id"] == "track-v1"
    assert track["kind"] == "media"
    assert [clip["clip_id"] for clip in track["clips"]] == ["clip1", "clip2"]
    first, second = track["clips"]
    assert (first["timeline_start_frame"], first["timeline_end_frame"]) == (0, 25)
    assert (second["timeline_start_frame"], second["timeline_end_frame"]) == (25, 50)
    assert first["elements"][0]["source_start_frame"] == 0
    assert second["elements"][0]["source_start_frame"] == 25
    assert payload["transitions"] == []


def test_edit_applies_one_batch_and_saves_a_new_project_elsewhere(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    output = tmp_path / "other dir" / "剪辑 结果.movix"
    output.parent.mkdir()
    source_bytes = project.read_bytes()

    result = edit_project(
        EditRequest(
            project,
            output,
            operations=(
                SplitClipOperation("clip2", 37),
                AddCrossDissolveOperation("clip1", "clip2", 8),
                AddClipEffectOperation("clip1", support.Fraction(6), 0, 20),
                MoveClipOperation("clip2", "track-v1", 25),
            ),
        )
    )

    assert project.read_bytes() == source_bytes
    assert Path(result.output_path) == output.resolve()
    assert result.applied_operations == (
        "split_clip",
        "add_cross_dissolve",
        "add_clip_effect",
        "move_clip",
    )
    assert result.project_revision == 1
    assert result.history_entry == "Headless edit"

    saved = inspect_project(InspectRequest(output)).to_json()
    clips = saved["tracks"][0]["clips"]
    assert [clip["clip_id"] for clip in clips] == [
        "clip1",
        "clip2",
        result.clip_ids[0],
    ]
    assert (clips[1]["timeline_start_frame"], clips[1]["timeline_end_frame"]) == (
        25,
        37,
    )
    assert clips[0]["effects"][0]["kind"] == "blur"
    assert clips[0]["effects"][0]["params"]["radius"] == {
        "numerator": 6,
        "denominator": 1,
    }
    assert clips[0]["effects"][0]["active_range_clip_frames"] == [0, 20]
    assert saved["transitions"][0]["kind"] == "cross_dissolve"
    assert saved["transitions"][0]["program_start_frame"] == 21


def test_media_references_survive_save_as_to_another_directory(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    output = tmp_path / "elsewhere" / "moved.movix"
    output.parent.mkdir()

    original = open_project(project)
    targets_before = {
        asset.id: asset.semantic_media_target.resolved_location_key
        for asset in original.session.observe().project.assets
    }
    edit_project(EditRequest(project, output))

    saved = open_project(output)
    targets_after = {
        asset.id: asset.semantic_media_target.resolved_location_key
        for asset in saved.session.observe().project.assets
    }
    assert targets_after == targets_before
    validate = validate_project(ValidateRequest(output))
    assert validate.ok, validate.to_json()


def test_edit_reports_the_failing_step_and_publishes_nothing(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    output = tmp_path / "out.movix"
    source_bytes = project.read_bytes()

    with pytest.raises(OperationFailure) as raised:
        edit_project(
            EditRequest(
                project,
                output,
                operations=(
                    SplitClipOperation("clip1", 10),
                    TrimClipOperation("clip-missing", timeline_end_frame=20),
                ),
            )
        )

    failure = raised.value
    assert failure.step == 1
    assert failure.operation == "trim_clip"
    assert failure.code
    assert not output.exists()
    assert project.read_bytes() == source_bytes


def test_edit_rejects_the_source_project_even_with_replace(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    before = project.read_bytes()

    with pytest.raises(OperationFailure) as raised:
        edit_project(
            EditRequest(
                project,
                project,
                operations=(SplitClipOperation("clip1", 10),),
                replace_existing=True,
            )
        )

    failure = raised.value
    assert failure.code == "output_matches_source"
    assert dict(failure.details)["output_path"] == str(project.resolve())
    assert project.read_bytes() == before
    assert sorted(path.name for path in project.parent.iterdir()) == sorted(
        [support.MEDIA_NAME, project.name]
    )


@pytest.mark.parametrize("alias_kind", ["relative", "case"])
def test_edit_rejects_equivalent_source_paths(
    tmp_path: Path,
    alias_kind: str,
) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    before = project.read_bytes()
    if alias_kind == "relative":
        alias = tmp_path / "source" / "nested" / ".." / "a.movix"
    else:
        if os.name != "nt":
            pytest.skip("the case-folded alias rule applies to Windows paths")
        alias = Path(str(project).upper())

    with pytest.raises(OperationFailure) as raised:
        edit_project(EditRequest(project, alias, replace_existing=True))

    assert raised.value.code == "output_matches_source"
    assert project.read_bytes() == before


def test_edit_rejects_a_hard_linked_source_alias(tmp_path: Path) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    alias = project.parent / "alias.movix"
    try:
        os.link(project, alias)
    except (OSError, NotImplementedError):
        pytest.skip("hard links are unavailable on this filesystem")
    before = project.read_bytes()

    with pytest.raises(OperationFailure) as raised:
        edit_project(EditRequest(project, alias, replace_existing=True))

    assert raised.value.code == "output_matches_source"
    assert dict(raised.value.details)["output_path"] == str(alias.resolve())
    assert project.read_bytes() == before


def test_edit_refuses_an_existing_output_without_replace(tmp_path: Path) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    output = tmp_path / "existing.movix"
    output.write_text("not a project", encoding="utf-8")
    before = output.read_bytes()

    with pytest.raises(OperationFailure) as raised:
        edit_project(EditRequest(project, output, operations=()))

    assert raised.value.code == "document_target_exists"
    assert output.read_bytes() == before


def test_edit_replaces_an_existing_output_when_asked(tmp_path: Path) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    output = tmp_path / "existing.movix"
    output.write_text("stale", encoding="utf-8")

    result = edit_project(
        EditRequest(project, output, operations=(), replace_existing=True)
    )

    assert result.replaced_existing is True
    inspect_project(InspectRequest(output))


def test_save_as_without_operations_is_a_plain_project_copy(tmp_path: Path) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    output = tmp_path / "copy.movix"

    result = edit_project(EditRequest(project, output))

    assert result.applied_operations == ()
    assert result.history_entry == ""
    assert inspect_project(InspectRequest(output)).to_json()["project"][
        "project_id"
    ] == "project-cli-fixture"


def test_insufficient_transition_handles_returns_a_stable_error(
    tmp_path: Path,
) -> None:
    project = support.build_full_media_two_asset_project(tmp_path / "handles")
    output = tmp_path / "out.movix"

    with pytest.raises(OperationFailure) as raised:
        edit_project(
            EditRequest(
                project,
                output,
                operations=(
                    AddCrossDissolveOperation("left", "right", 8),
                ),
            )
        )

    failure = raised.value
    assert failure.code == "insufficient_handles"
    assert failure.step == 0
    assert failure.operation == "add_cross_dissolve"
    assert dict(failure.details)["side"] == "left"
    assert not output.exists()


def test_validate_separates_structure_media_and_export_target(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    healthy = validate_project(
        ValidateRequest(project, check_media=True, export_target=tmp_path / "out.mp4")
    )
    assert healthy.structural == ()
    assert healthy.media == ()
    assert healthy.export_target == ()


def test_validate_reports_missing_media_without_touching_the_project(
    tmp_path: Path,
) -> None:
    project = support.build_two_clip_project(tmp_path / "source")
    (tmp_path / "source" / support.MEDIA_NAME).unlink()

    result = validate_project(ValidateRequest(project))

    assert result.structural == ()
    assert [issue.code for issue in result.media] == ["media_file_missing"]
    assert result.ok is False


def test_validate_reports_an_invalid_export_target(tmp_path: Path) -> None:
    project = support.build_two_clip_project(tmp_path / "source")

    result = validate_project(
        ValidateRequest(project, check_media=False, export_target=tmp_path / "x.mkv")
    )

    assert [issue.code for issue in result.export_target] == [
        "export_target_invalid"
    ]


def test_operation_catalog_publishes_the_supported_kinds() -> None:
    catalog = operation_catalog()
    assert [item["kind"] for item in catalog] == [
        "split_clip",
        "trim_clip",
        "move_clip",
        "add_cross_dissolve",
        "add_clip_effect",
    ]
    for item in catalog:
        assert item["time_base"] in {"timeline", "clip"}
        assert isinstance(item["parameters"], dict)
        json.dumps(item)
