import json
from copy import deepcopy
from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

from movix.core import AudioStream, FrameRate, Time, TimeRange, TrackKind
from movix.core._project_json_v03 import _target_project_pretty_bytes
from movix.core._project_semantic_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._target_project import _TargetProject


def make_project() -> _TargetProject:
    project = _TargetProject.create(
        name="Snapshot",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(30, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-snapshot",
        sequence_id="sequence-main",
        timeline_id="timeline-main",
        metadata={"movix.project": {"label": "baseline"}},
    )
    project.add_asset(
        asset_id="asset-1",
        name="Audio",
        uri="media/audio.wav",
        streams=(
            AudioStream(
                id="audio-1",
                duration=Time.seconds(10),
                sample_rate=48_000,
                metadata={"movix.stream": {"channels": 2}},
            ),
        ),
        metadata={"movix.asset": {"take": 1}},
    )
    editor = project.edit_timeline("timeline-main")
    editor.add_track(
        track_id="subtitle-track", name="S1", kind=TrackKind.SUBTITLE
    )
    editor.insert_text_clip(
        track_id="subtitle-track",
        text="Hello",
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        clip_id="text-1",
        metadata={"movix.clip": {"language": "en"}},
    )
    return project


@pytest.mark.parametrize(
    "mutate",
    (
        lambda data: data.__setitem__("name", "Renamed"),
        lambda data: data["metadata"]["movix.project"].__setitem__("label", "changed"),
        lambda data: data["assets"][0].__setitem__("name", "Renamed asset"),
        lambda data: data["assets"][0]["streams"][0]["metadata"]["movix.stream"].__setitem__("channels", 1),
        lambda data: data["sequence"].__setitem__("name", "Renamed sequence"),
        lambda data: data["sequence"]["program_settings"].__setitem__(
            "edit_rate", {"numerator": 25, "denominator": 1}
        ),
        lambda data: data["sequence"]["program_settings"]["canvas"].__setitem__(
            "width_pixels", 1_080
        ),
        lambda data: data["timeline"].__setitem__("name", "Renamed timeline"),
        lambda data: data["timeline"]["tracks"][0].__setitem__("name", "Captions"),
        lambda data: data["timeline"]["tracks"][0]["items"][0].__setitem__(
            "text", "Changed"
        ),
    ),
)
def test_snapshot_changes_for_every_persistent_domain(mutate: object) -> None:
    project = make_project()
    baseline = create_project_semantic_snapshot(project)
    document = project.to_dict()
    mutate(document)

    changed = _TargetProject.from_dict(document)
    snapshot = create_project_semantic_snapshot(changed)

    assert snapshot.schema == baseline.schema == "movix.project.v0.3"
    assert snapshot.normalized_bytes != baseline.normalized_bytes
    assert snapshot != baseline


def test_snapshot_excludes_runtime_history_path_and_ui_like_state() -> None:
    project = make_project()
    baseline = create_project_semantic_snapshot(project)

    project.path = "C:/not-persistent.movix"
    project.history = ["not-persistent"]
    project.revision = 99
    project.selection = {"text-1"}
    project.playhead = Time.seconds(5)
    project.task = {"progress": 0.5}

    assert create_project_semantic_snapshot(project) == baseline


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
    left = make_project()
    right_document = deepcopy(left.to_dict())
    right_document["name"] = "Different"
    right = _TargetProject.from_dict(right_document)

    left_snapshot = create_project_semantic_snapshot(left)
    right_snapshot = create_project_semantic_snapshot(right)

    assert left_snapshot.sha256 == right_snapshot.sha256
    assert left_snapshot.normalized_bytes != right_snapshot.normalized_bytes
    assert left_snapshot != right_snapshot


def test_pretty_writer_and_snapshot_share_one_semantic_document() -> None:
    project = make_project()
    pretty_document = json.loads(_target_project_pretty_bytes(project))
    snapshot_document = json.loads(
        create_project_semantic_snapshot(project).normalized_bytes
    )

    assert pretty_document == snapshot_document == project.to_dict()


def test_snapshot_value_does_not_retain_project_or_document_alias() -> None:
    project = make_project()
    snapshot = create_project_semantic_snapshot(project)
    original_bytes = snapshot.normalized_bytes

    project.path = "changed"
    project._metadata["movix.project"]["label"] = "mutated-owner"

    assert snapshot.normalized_bytes == original_bytes
    assert isinstance(snapshot, ProjectSemanticSnapshot)
