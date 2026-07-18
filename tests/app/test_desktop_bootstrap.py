from __future__ import annotations

import json
from pathlib import Path

import pytest

from movix.app import (
    LinkedAVBootstrapRequest,
    ProjectStorageError,
    ProjectStorageErrorCode,
    bootstrap_linked_av_project,
    open_project_for_editing,
)
from movix.core import FrameRate, Project, Time, TimeRange
from movix.media import CadenceProbeMode, MediaError
from movix.ui import MoveClipIntent


MEDIA_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "media"
AV_FIXTURE = MEDIA_FIXTURES / "av_cfr_offset.mp4"


def _request(target: Path, *, overwrite: bool = False) -> LinkedAVBootstrapRequest:
    rate = FrameRate(30_000, 1_001)
    return LinkedAVBootstrapRequest(
        project_json_path=target,
        media_path=AV_FIXTURE,
        asset_source_range=TimeRange(
            start=Time.seconds("1/4"),
            duration=Time.frames(15, rate),
        ),
        video_container_stream_index=0,
        audio_container_stream_index=1,
        project_name="Bootstrap contract",
        asset_name="Offset A/V",
        edit_rate=rate,
        overwrite_existing=overwrite,
    )


def test_real_bootstrap_imports_links_saves_v02_then_starts_clean(
    tmp_path: Path,
) -> None:
    target = tmp_path / "linked.movix.json"

    result = bootstrap_linked_av_project(_request(target))

    assert result is not None
    assert result.project_json_path == target.resolve()
    assert not result.coordinator.is_dirty
    assert not result.coordinator.can_undo
    assert not result.coordinator.can_redo
    saved = Project.load_json(target)
    assert saved.to_dict()["schema"] == "movix.project.v0.2"
    timeline = saved.get_timeline("timeline-main")
    assert timeline.get_av_clip_link("link-av-1")
    asset = saved.get_asset("asset-main")
    assert all(stream.binding is not None for stream in asset.streams)
    assert {stream.binding.container_stream_index for stream in asset.streams} == {
        0,
        1,
    }
    assert asset.uri == AV_FIXTURE.resolve().as_uri()
    audio = timeline.get_item("clip-audio-1")
    assert audio.source_range == TimeRange(
        Time.zero(),
        Time.frames(15, FrameRate(30_000, 1_001)),
    )

    reopened = open_project_for_editing(target)
    assert not reopened.is_dirty
    assert not reopened.can_undo
    assert reopened.project.to_dict() == saved.to_dict()


def test_bootstrap_uses_relative_uri_only_for_media_under_project_directory(
    tmp_path: Path,
) -> None:
    media = tmp_path / AV_FIXTURE.name
    media.write_bytes(AV_FIXTURE.read_bytes())
    target = tmp_path / "project.movix.json"
    request = _request(target)
    request = LinkedAVBootstrapRequest(
        project_json_path=target,
        media_path=media,
        asset_source_range=request.asset_source_range,
        video_container_stream_index=0,
        audio_container_stream_index=1,
        edit_rate=request.edit_rate,
    )

    result = bootstrap_linked_av_project(request)

    assert result is not None
    assert result.coordinator.project.get_asset("asset-main").uri == AV_FIXTURE.name


def test_bootstrap_linked_edit_undo_redo_save_and_reopen(
    tmp_path: Path,
) -> None:
    target = tmp_path / "round-trip.movix.json"
    result = bootstrap_linked_av_project(_request(target))
    assert result is not None
    coordinator = result.coordinator
    moved_start = Time.frames(30, FrameRate(30_000, 1_001))

    moved = coordinator.apply_move_intent(
        MoveClipIntent("clip-audio-1", moved_start)
    )
    undone = coordinator.undo()
    redone = coordinator.redo()
    saved_path = coordinator.save_project()
    reopened = open_project_for_editing(saved_path)

    assert moved.accepted and undone.accepted and redone.accepted
    assert not coordinator.is_dirty
    assert not reopened.is_dirty
    timeline = reopened.project.get_timeline("timeline-main")
    assert timeline.get_item("clip-video-1").timeline_range.start == moved_start
    assert timeline.get_item("clip-audio-1").timeline_range.start == moved_start
    assert timeline.get_av_clip_link("link-av-1")
    assert all(
        stream.binding is not None
        for stream in reopened.project.get_asset("asset-main").streams
    )


def test_bootstrap_cancel_performs_no_io_and_preserves_existing_project(
    tmp_path: Path,
) -> None:
    target = tmp_path / "existing.movix.json"
    target.write_text("existing", encoding="utf-8")

    result = bootstrap_linked_av_project(None)

    assert result is None
    assert target.read_text(encoding="utf-8") == "existing"
    assert list(tmp_path.iterdir()) == [target]


def test_bootstrap_temp_write_failure_never_overwrites_existing_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "existing.movix.json"
    target.write_text("existing", encoding="utf-8")

    import movix.app.project_storage as storage_module

    original_write = storage_module._write_bytes

    def fail_after_partial_write(handle: object, payload: bytes) -> int:
        original_write(handle, payload[:7])
        raise OSError("simulated save failure")

    monkeypatch.setattr(storage_module, "_write_bytes", fail_after_partial_write)

    with pytest.raises(ProjectStorageError) as raised:
        bootstrap_linked_av_project(_request(target, overwrite=True))

    assert raised.value.code is ProjectStorageErrorCode.WRITE_FAILED
    assert target.read_text(encoding="utf-8") == "existing"
    assert list(tmp_path.glob(".*.tmp")) == []


def test_bootstrap_replace_failure_never_overwrites_existing_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "existing.movix.json"
    target.write_text("existing", encoding="utf-8")
    import movix.app.project_storage as storage_module

    def fail_replace(source: object, destination: object) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(storage_module.os, "replace", fail_replace)

    with pytest.raises(ProjectStorageError) as raised:
        bootstrap_linked_av_project(_request(target, overwrite=True))

    assert raised.value.code is ProjectStorageErrorCode.REPLACE_FAILED
    assert target.read_text(encoding="utf-8") == "existing"
    assert list(tmp_path.glob(".*.tmp")) == []


def test_bootstrap_selection_failure_is_atomic_and_default_probe_is_none(
    tmp_path: Path,
) -> None:
    target = tmp_path / "existing.movix.json"
    target.write_text("existing", encoding="utf-8")
    request = _request(target, overwrite=True)
    invalid = LinkedAVBootstrapRequest(
        project_json_path=request.project_json_path,
        media_path=request.media_path,
        asset_source_range=request.asset_source_range,
        video_container_stream_index=request.video_container_stream_index,
        audio_container_stream_index=99,
        edit_rate=request.edit_rate,
        overwrite_existing=True,
    )

    assert invalid.cadence_probe_mode is CadenceProbeMode.NONE
    with pytest.raises(MediaError) as raised:
        bootstrap_linked_av_project(invalid)

    assert raised.value.code == "media_stream_selection_required"
    assert target.read_text(encoding="utf-8") == "existing"


def test_bootstrap_refuses_existing_target_without_explicit_overwrite(
    tmp_path: Path,
) -> None:
    target = tmp_path / "existing.movix.json"
    target.write_text("existing", encoding="utf-8")

    with pytest.raises(FileExistsError):
        bootstrap_linked_av_project(_request(target))

    assert target.read_text(encoding="utf-8") == "existing"


def test_open_legacy_v01_migrates_in_memory_without_auto_saving(
    tmp_path: Path,
) -> None:
    target = tmp_path / "legacy.movix.json"
    legacy = {
        "schema": "movix.project.v0.1",
        "id": "legacy-project",
        "name": "Legacy",
        "main_timeline_id": "legacy-timeline",
        "metadata": {},
        "assets": [],
        "timelines": [
            {
                "id": "legacy-timeline",
                "name": "Main",
                "edit_rate": {"numerator": 25, "denominator": 1},
                "metadata": {},
                "tracks": [],
            }
        ],
    }
    target.write_text(json.dumps(legacy), encoding="utf-8")
    original = target.read_text(encoding="utf-8")

    coordinator = open_project_for_editing(target)

    assert coordinator.project.to_dict()["schema"] == "movix.project.v0.2"
    assert not coordinator.is_dirty
    assert not coordinator.can_undo
    assert target.read_text(encoding="utf-8") == original
