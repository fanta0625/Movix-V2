from __future__ import annotations

from copy import deepcopy
from fractions import Fraction
import json
import os
from pathlib import Path

import pytest

from movix.core import (
    AudioStream,
    FrameRate,
    Project,
    ProjectFormatError,
    ProjectFormatErrorCode,
    Time,
    TrackKind,
    VideoDisplayTransform,
    VideoStream,
)
from movix.core._expected_media_baseline import ExpectedMediaBaseline, PhysicalStreamSignature
from movix.core._media_locator_codec import ProjectDocumentContext, MediaUriKind
from movix.core._media_target import LocalSemanticMediaTarget, MediaPathFlavor
from movix.core._project_json_v04 import (
    target_project_from_v04_bytes,
    target_project_from_v04_dict,
    target_project_to_v04_bytes,
    target_project_to_v04_dict,
)
from movix.core._project_semantic_snapshot import create_project_semantic_snapshot
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core.enums import StreamKind, VideoFrameRateMode


def _context(flavor: MediaPathFlavor, path: str) -> ProjectDocumentContext:
    return ProjectDocumentContext(flavor, path)


def _video_signature(index: int = 0) -> PhysicalStreamSignature:
    return PhysicalStreamSignature(
        container_stream_index=index,
        format_stream_id=index + 1,
        kind=StreamKind.VIDEO,
        time_base=Fraction(1, 90_000),
        first_presentation_time=Time(0, 90_000),
        presentation_offset=Time(0, 90_000),
        duration=Time(900_000, 90_000),
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(30_000, 1_001),
        display_transform=VideoDisplayTransform(),
        coded_width_pixels=1_920,
        coded_height_pixels=1_080,
        pixel_aspect_ratio=Fraction(1, 1),
        sample_rate=None,
    )


def _audio_signature(index: int = 1) -> PhysicalStreamSignature:
    return PhysicalStreamSignature(
        container_stream_index=index,
        format_stream_id=index + 1,
        kind=StreamKind.AUDIO,
        time_base=Fraction(1, 48_000),
        first_presentation_time=Time(0, 48_000),
        presentation_offset=Time(0, 48_000),
        duration=Time(480_000, 48_000),
        frame_rate_mode=None,
        frame_rate=None,
        display_transform=None,
        coded_width_pixels=None,
        coded_height_pixels=None,
        pixel_aspect_ratio=None,
        sample_rate=48_000,
    )


def _baseline() -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity=None,
        size_bytes=12,
        modified_time_ns=-1,
        physical_streams=(_video_signature(), _audio_signature()),
    )


def _project(
    target: LocalSemanticMediaTarget,
    *,
    baseline: ExpectedMediaBaseline | None = None,
    confirmed_stream_ids: tuple[str, ...] | None = None,
) -> Project:
    project = Project.create(
        name="Document",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(30, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-document",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
        metadata={"movix.project": {"z": {"b": 2, "a": 1}}},
    )
    streams = (
        VideoStream(
            id="video-1",
            duration=Time.seconds(10),
            frame_rate=FrameRate(30, 1),
            display_transform=VideoDisplayTransform(90, True),
        ),
        AudioStream(
            id="audio-1",
            duration=Time.seconds(10),
            sample_rate=48_000,
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=target,
        expected_media_baseline=baseline,
        confirmed_stream_ids=confirmed_stream_ids,
        streams=streams,
        metadata={"movix.asset": {"z": {"b": 2, "a": 1}}},
    )
    return project


def test_v04_shape_and_canonical_bytes_are_stable() -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    project = _project(LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov"))

    document = target_project_to_v04_dict(project, target_context=context)
    assert list(document) == [
        "schema", "id", "name", "metadata", "assets", "sequence", "timeline"
    ]
    assert document["schema"] == "movix.project.v0.4"
    assert list(document["assets"][0]) == [
        "id", "name", "uri_kind", "uri", "expected_media_baseline",
        "confirmed_stream_ids", "metadata", "streams"
    ]
    assert document["assets"][0]["expected_media_baseline"] is None
    first = target_project_to_v04_bytes(project, target_context=context)
    second = target_project_to_v04_bytes(project, target_context=context)
    assert first == second
    assert first.decode("utf-8").endswith("\n")
    assert json.loads(first)["metadata"] == {
        "movix.project": {"z": {"a": 1, "b": 2}}
    }


def test_v04_baseline_round_trip_without_uri_in_snapshot() -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov"),
        baseline=_baseline(),
    )
    restored = target_project_from_v04_bytes(
        target_project_to_v04_bytes(project, target_context=context),
        source_context=context,
    )
    assert restored.assets[0].expected_media_baseline == _baseline()
    assert create_project_semantic_snapshot(restored) == create_project_semantic_snapshot(project)


def test_v04_confirmed_stream_ids_round_trip_without_position_semantics() -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov"),
        confirmed_stream_ids=("audio-1",),
    )
    document = target_project_to_v04_dict(project, target_context=context)
    assert document["assets"][0]["confirmed_stream_ids"] == ["audio-1"]
    restored = target_project_from_v04_bytes(
        target_project_to_v04_bytes(project, target_context=context),
        source_context=context,
    )
    assert restored.assets[0].confirmed_stream_ids == ("audio-1",)
    assert restored.assets[0].streams[0].id == "video-1"
    assert restored.assets[0].streams[1].id == "audio-1"

@pytest.mark.parametrize(
    "physical_streams",
    (
        (_video_signature(),),
        (_audio_signature(0),),
        (_video_signature(), _audio_signature()),
    ),
)
def test_v04_baseline_video_audio_and_av_round_trip(physical_streams) -> None:
    baseline = ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity=None,
        size_bytes=12,
        modified_time_ns=-1,
        physical_streams=physical_streams,
    )
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov"),
        baseline=baseline,
    )
    restored = target_project_from_v04_bytes(
        target_project_to_v04_bytes(project, target_context=context),
        source_context=context,
    )
    assert restored.assets[0].expected_media_baseline == baseline


@pytest.mark.parametrize(
    ("context", "target", "kind", "uri"),
    (
        (_context(MediaPathFlavor.POSIX, "/project/Edit.mov"), LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov"), MediaUriKind.PROJECT_RELATIVE, "media/a.mov"),
        (_context(MediaPathFlavor.POSIX, "/project/dir/Edit.mov"), LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/a.mov"), MediaUriKind.ABSOLUTE_LOCAL, "file:///project/a.mov"),
        (_context(MediaPathFlavor.WINDOWS, "C:/project/Edit.mov"), LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, "D:/media/a.mov"), MediaUriKind.ABSOLUTE_LOCAL, "file:///D:/media/a.mov"),
        (_context(MediaPathFlavor.WINDOWS, "//server/share/project/Edit.mov"), LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, "//server/share/project/media/a.mov"), MediaUriKind.PROJECT_RELATIVE, "media/a.mov"),
        (_context(MediaPathFlavor.WINDOWS, "//server/share/project/Edit.mov"), LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, "//other/share/media/a.mov"), MediaUriKind.ABSOLUTE_LOCAL, "file://other/share/media/a.mov"),
    ),
)
def test_v04_local_target_context_matrix(
    context: ProjectDocumentContext,
    target: LocalSemanticMediaTarget,
    kind: MediaUriKind,
    uri: str,
) -> None:
    encoded = target_project_to_v04_dict(_project(target), target_context=context)["assets"][0]
    assert encoded["uri_kind"] == kind.value
    assert encoded["uri"] == uri


@pytest.mark.parametrize(
    "mutate",
    (
        lambda value: value["assets"][0].update(uri="media%2Fa.mov"),
        lambda value: value["assets"][0].update(uri="../a.mov"),
        lambda value: value["assets"][0].update(uri="/project/a.mov", uri_kind="project_relative"),
        lambda value: value["assets"][0].update(uri="/project/a.mov", uri_kind="absolute_local"),
        lambda value: value["assets"][0].update(uri_kind="future"),
    ),
)
def test_v04_reader_rejects_noncanonical_or_pre_v04_locator_without_fallback(mutate) -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    value = target_project_to_v04_dict(
        _project(LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov")),
        target_context=context,
    )
    mutate(value)
    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_v04_dict(value, source_context=context)
    assert raised.value.code == ProjectFormatErrorCode.INVALID_FIELD
    assert raised.value.path.startswith("assets[0].")


def test_v04_reader_rejects_opaque_kind_and_bad_baseline() -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    value = target_project_to_v04_dict(
        _project(LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/a.mov")),
        target_context=context,
    )
    value["assets"][0].update(
        uri_kind="opaque" + "_legacy",
        uri="unsupported://opaque",
    )
    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_v04_dict(value, source_context=context)
    assert raised.value.path == "assets[0].uri_kind"

    value = target_project_to_v04_dict(
        _project(LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/a.mov")),
        target_context=context,
    )
    value["assets"][0]["expected_media_baseline"] = {"future": True}
    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_v04_dict(value, source_context=context)
    assert raised.value.path == "assets[0].expected_media_baseline.future"


def test_v04_bytes_reader_rejects_duplicate_json_keys() -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    raw = b'{"schema":"movix.project.v0.4","schema":"movix.project.v0.4"}'
    with pytest.raises(ProjectFormatError) as raised:
        target_project_from_v04_bytes(raw, source_context=context)
    assert raised.value.code == ProjectFormatErrorCode.INVALID_JSON
    assert raised.value.details["field"] == "schema"


def test_v04_rejection_keeps_input_mapping_unchanged() -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    value = target_project_to_v04_dict(
        _project(LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/a.mov")),
        target_context=context,
    )
    before = deepcopy(value)
    value["assets"][0]["uri"] = "../a.mov"
    changed = deepcopy(value)

    with pytest.raises(ProjectFormatError):
        target_project_from_v04_dict(value, source_context=context)

    assert value == changed
    assert before != value


def test_v04_codecs_do_not_access_filesystem(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("document codecs must not access the filesystem")

    monkeypatch.setattr(os, "getcwd", fail)
    monkeypatch.setattr(os, "stat", fail)
    monkeypatch.setattr(Path, "open", fail)
    monkeypatch.setattr(Path, "read_bytes", fail)
    monkeypatch.setattr(Path, "resolve", fail)

    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov")
    )
    encoded = target_project_to_v04_bytes(project, target_context=context)
    restored = target_project_from_v04_bytes(encoded, source_context=context)
    assert restored.assets[0].semantic_media_target == project.assets[0].semantic_media_target

def test_context_failures_are_structured_and_distinguishable() -> None:
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov")
    )
    with pytest.raises(ProjectFormatError) as writer_error:
        target_project_to_v04_dict(project, target_context=None)  # type: ignore[arg-type]
    assert writer_error.value.path == "target_context"
    assert writer_error.value.details["reason"] == "document_context_missing"

    value = target_project_to_v04_dict(
        project,
        target_context=_context(MediaPathFlavor.POSIX, "/project/Edit.mov"),
    )
    with pytest.raises(ProjectFormatError) as reader_error:
        target_project_from_v04_dict(value, source_context=object())  # type: ignore[arg-type]
    assert reader_error.value.path == "source_context"
    assert reader_error.value.details["reason"] == "document_context_invalid"

def test_save_as_changes_only_target_document_bytes_and_not_project_snapshot() -> None:
    project = _project(LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov"))
    before = create_project_semantic_snapshot(project)
    first = target_project_to_v04_bytes(
        project, target_context=_context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    )
    second = target_project_to_v04_bytes(
        project, target_context=_context(MediaPathFlavor.POSIX, "/other/Edit.mov")
    )
    assert first != second
    assert create_project_semantic_snapshot(project) == before


def test_project_public_v04_entrypoints_round_trip_none_baseline(
    tmp_path: Path,
) -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov")
    )

    document = project.to_dict(target_context=context)
    restored_from_dict = Project.from_dict(document, source_context=context)
    assert document["schema"] == "movix.project.v0.4"
    assert restored_from_dict.assets[0].expected_media_baseline is None

    path = tmp_path / "round-trip.movix"
    project.save_json(path)
    restored_from_file = Project.load_json(path)
    assert json.loads(path.read_bytes())["schema"] == "movix.project.v0.4"
    assert restored_from_file.assets[0].expected_media_baseline is None


def test_v04_round_trip_persists_renamed_track_without_schema_fields(
    tmp_path: Path,
) -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.movix")
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov")
    )
    editor = project.edit_timeline(project.timeline.id)
    track = editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
        metadata={"movix.track": {"role": "main"}},
    )
    editor.rename_track(track.id, "Primary V")

    document = target_project_to_v04_dict(project, target_context=context)
    encoded_track = document["timeline"]["tracks"][0]
    assert set(encoded_track) == {
        "id",
        "name",
        "kind",
        "locked",
        "sync_locked",
        "muted",
        "soloed",
        "metadata",
        "items",
    }
    assert encoded_track["name"] == "Primary V"
    assert encoded_track["locked"] is False
    assert encoded_track["sync_locked"] is True
    assert encoded_track["muted"] is False
    assert encoded_track["soloed"] is False

    restored = target_project_from_v04_bytes(
        target_project_to_v04_bytes(project, target_context=context),
        source_context=context,
    )
    assert restored.timeline.get_track(track.id).name == "Primary V"
    assert create_project_semantic_snapshot(restored) == create_project_semantic_snapshot(
        project
    )

    path = tmp_path / "renamed-track.movix"
    project.save_json(path)
    reopened = Project.load_json(path)
    assert reopened.timeline.get_track(track.id).name == "Primary V"
    assert reopened.timeline.get_track(track.id).locked is False
    assert reopened.timeline.get_track(track.id).sync_locked is True


@pytest.mark.parametrize(
    "schema",
    ("movix.project.v0.1", "movix.project.v0.2", "movix.project.v0.3"),
)
def test_v04_reader_rejects_all_pre_v04_schemas(schema: str) -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/Edit.mov")
    document = target_project_to_v04_dict(
        _project(LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/a.mov")),
        target_context=context,
    )
    document["schema"] = schema

    with pytest.raises(ProjectFormatError) as raised:
        Project.from_dict(document, source_context=context)

    assert raised.value.code is ProjectFormatErrorCode.UNSUPPORTED_SCHEMA
    assert raised.value.path == "schema"


def test_v04_track_lock_fields_are_required_and_round_trip() -> None:
    context = _context(MediaPathFlavor.POSIX, "/project/lock.movix")
    project = _project(
        LocalSemanticMediaTarget(MediaPathFlavor.POSIX, "/project/media/a.mov")
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-v1",
        name="V1",
        kind=TrackKind.VIDEO,
        locked=True,
        sync_locked=False,
    )

    document = target_project_to_v04_dict(project, target_context=context)
    encoded_track = document["timeline"]["tracks"][0]
    assert encoded_track["locked"] is True
    assert encoded_track["sync_locked"] is False

    restored = target_project_from_v04_dict(document, source_context=context)
    restored_track = restored.timeline.get_track("track-v1")
    assert restored_track.locked is True
    assert restored_track.sync_locked is False

    for field in ("locked", "sync_locked"):
        for value in ("yes", 1, None):
            broken = deepcopy(document)
            broken["timeline"]["tracks"][0][field] = value
            with pytest.raises(ProjectFormatError) as raised:
                target_project_from_v04_dict(broken, source_context=context)
            assert raised.value.code is ProjectFormatErrorCode.INVALID_FIELD

        missing = deepcopy(document)
        del missing["timeline"]["tracks"][0][field]
        with pytest.raises(ProjectFormatError) as raised:
            target_project_from_v04_dict(missing, source_context=context)
        assert raised.value.code is ProjectFormatErrorCode.MISSING_FIELD
