import json
from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

from movix.core import AudioStream, FrameRate, Project, Time, TimeRange, TrackKind
from movix.core._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
)
from movix.core._media_target import (
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    MediaPathFlavor,
)
from movix.core.enums import StreamKind
from movix.core._project_semantic_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings


def local_target(
    path: str = "/media/audio.wav",
    flavor: MediaPathFlavor = MediaPathFlavor.POSIX,
) -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(flavor, path)


def opaque_target(locator: str = "legacy://audio") -> OpaqueLegacyMediaTarget:
    return OpaqueLegacyMediaTarget(locator)


def baseline(
    *, size_bytes: int = 0, modified_time_ns: int = -1
) -> ExpectedMediaBaseline:
    return ExpectedMediaBaseline(
        signature_kind="lightweight_file_stream.v0.1",
        file_identity=None,
        size_bytes=size_bytes,
        modified_time_ns=modified_time_ns,
        physical_streams=(
            PhysicalStreamSignature(
                container_stream_index=0,
                format_stream_id=1,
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
            ),
        ),
    )


def make_project(
    *,
    name: str = "Snapshot",
    project_metadata: dict[str, object] | None = None,
    asset_name: str = "Audio",
    asset_metadata: dict[str, object] | None = None,
    stream_metadata: dict[str, object] | None = None,
    target: LocalSemanticMediaTarget | OpaqueLegacyMediaTarget | None = None,
    expected_media_baseline: ExpectedMediaBaseline | None = None,
    sequence_name: str = "Program",
    edit_rate: FrameRate = FrameRate(30, 1),
    canvas_width: int = 1_920,
    timeline_name: str = "Main",
    track_name: str = "S1",
    text: str = "Hello",
) -> Project:
    project = Project.create(
        name=name,
        sequence_name=sequence_name,
        timeline_name=timeline_name,
        program_settings=ProgramSettings(
            edit_rate,
            ProgramCanvas(canvas_width, 1_080, Fraction(1, 1)),
        ),
        project_id="project-snapshot",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
        metadata=project_metadata or {"movix.project": {"label": "baseline"}},
    )
    project.add_asset(
        asset_id="asset-1",
        name=asset_name,
        semantic_media_target=target or local_target(),
        expected_media_baseline=expected_media_baseline,
        streams=(
            AudioStream(
                id="audio-1",
                duration=Time.seconds(10),
                sample_rate=48_000,
                metadata=stream_metadata or {"movix.stream": {"channels": 2}},
            ),
        ),
        metadata=asset_metadata or {"movix.asset": {"take": 1}},
    )
    editor = project.edit_timeline("timeline-main")
    editor.add_track(track_id="subtitle-track", name=track_name, kind=TrackKind.SUBTITLE)
    editor.insert_text_clip(
        track_id="subtitle-track",
        text=text,
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        clip_id="text-1",
        metadata={"movix.clip": {"language": "en"}},
    )
    return project


@pytest.mark.parametrize(
    "kwargs",
    (
        {"name": "Renamed"},
        {"project_metadata": {"movix.project": {"label": "changed"}}},
        {"asset_name": "Renamed asset"},
        {"stream_metadata": {"movix.stream": {"channels": 1}}},
        {"sequence_name": "Renamed sequence"},
        {"edit_rate": FrameRate(25, 1)},
        {"canvas_width": 1_080},
        {"timeline_name": "Renamed timeline"},
        {"track_name": "Captions"},
        {"text": "Changed"},
    ),
)
def test_snapshot_changes_for_every_persistent_domain(
    kwargs: dict[str, object],
) -> None:
    baseline_snapshot = create_project_semantic_snapshot(make_project())
    changed_snapshot = create_project_semantic_snapshot(make_project(**kwargs))

    assert changed_snapshot.schema == baseline_snapshot.schema == "movix.project.v0.3"
    assert changed_snapshot.normalized_bytes != baseline_snapshot.normalized_bytes
    assert changed_snapshot != baseline_snapshot


@pytest.mark.parametrize(
    "target",
    (
        local_target("/media/other.wav"),
        local_target("C:/media/audio.wav", MediaPathFlavor.WINDOWS),
        opaque_target(),
        opaque_target("legacy://other-audio"),
    ),
)
def test_snapshot_changes_for_each_target_value(
    target: LocalSemanticMediaTarget | OpaqueLegacyMediaTarget,
) -> None:
    baseline_snapshot = create_project_semantic_snapshot(make_project())
    changed_snapshot = create_project_semantic_snapshot(
        make_project(target=target)
    )

    assert changed_snapshot != baseline_snapshot


def test_snapshot_changes_for_baseline_presence_and_fields() -> None:
    no_baseline = create_project_semantic_snapshot(make_project())
    with_baseline = create_project_semantic_snapshot(
        make_project(expected_media_baseline=baseline())
    )
    changed_baseline = create_project_semantic_snapshot(
        make_project(expected_media_baseline=baseline(size_bytes=1))
    )

    assert no_baseline != with_baseline
    assert with_baseline != changed_baseline


def _document_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        keys = set(value)
        for child in value.values():
            keys.update(_document_keys(child))
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for child in value:
            keys.update(_document_keys(child))
        return keys
    return set()


def test_snapshot_has_closed_target_and_baseline_shape_without_document_state() -> None:
    document = json.loads(
        create_project_semantic_snapshot(
            make_project(expected_media_baseline=baseline())
        ).normalized_bytes
    )
    asset = document["assets"][0]
    assert set(asset) == {
        "id",
        "name",
        "semantic_media_target",
        "expected_media_baseline",
        "metadata",
        "streams",
    }
    assert asset["semantic_media_target"] == {
        "kind": "local",
        "path_flavor": "posix",
        "normalized_absolute_path": "/media/audio.wav",
    }
    assert asset["expected_media_baseline"]["signature_kind"] == (
        "lightweight_file_stream.v0.1"
    )
    assert not _document_keys(document) & {
        "uri",
        "uri_kind",
        "ProjectDocumentContext",
        "document_context",
        "source_document_path",
        "target_document_path",
        "document_bytes",
        "current_observation",
        "runtime",
    }

    opaque_document = json.loads(
        create_project_semantic_snapshot(
            make_project(target=opaque_target("legacy://exact"))
        ).normalized_bytes
    )
    assert opaque_document["assets"][0]["semantic_media_target"] == {
        "kind": "opaque_legacy",
        "locator": "legacy://exact",
    }


def test_snapshot_excludes_runtime_history_path_and_ui_like_state() -> None:
    project = make_project()
    baseline_snapshot = create_project_semantic_snapshot(project)

    project.path = "C:/not-persistent.movix"
    project.history = ["not-persistent"]
    project.revision = 99
    project.selection = {"text-1"}
    project.playhead = Time.seconds(5)
    project.task = {"progress": 0.5}

    assert create_project_semantic_snapshot(project) == baseline_snapshot


def test_snapshot_uses_compact_sorted_utf8_bytes_and_sha256() -> None:
    snapshot = create_project_semantic_snapshot(make_project())
    decoded = snapshot.normalized_bytes.decode("utf-8")

    assert decoded == json.dumps(
        json.loads(decoded),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    assert len(snapshot.sha256) == 64
    assert snapshot.sha256 == snapshot.sha256.lower()
    with pytest.raises(FrozenInstanceError):
        snapshot.sha256 = "changed"


def test_hash_collision_still_leaves_full_normalized_bytes_unequal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.core._project_semantic_snapshot as snapshots

    class FixedDigest:
        def hexdigest(self) -> str:
            return "0" * 64

    monkeypatch.setattr(snapshots.hashlib, "sha256", lambda value: FixedDigest())
    left_snapshot = create_project_semantic_snapshot(make_project())
    right_snapshot = create_project_semantic_snapshot(make_project(name="Different"))

    assert left_snapshot.sha256 == right_snapshot.sha256
    assert left_snapshot.normalized_bytes != right_snapshot.normalized_bytes
    assert left_snapshot != right_snapshot


def test_snapshot_value_does_not_retain_project_or_writable_metadata_alias() -> None:
    project = make_project()
    snapshot = create_project_semantic_snapshot(project)
    original_bytes = snapshot.normalized_bytes

    project._metadata["movix.project"]["label"] = "mutated-owner"
    project.assets[0]._metadata["movix.asset"]["take"] = 99

    assert snapshot.normalized_bytes == original_bytes
    assert isinstance(snapshot, ProjectSemanticSnapshot)
