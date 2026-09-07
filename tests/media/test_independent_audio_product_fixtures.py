"""Regression coverage for independent-audio product Project fixtures."""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

import pytest

from movix.app import evaluate_preview_program_preflight
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    PhysicalStreamSignature,
    Project,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
    create_project_semantic_snapshot,
)
from movix.export import evaluate_export_program_preflight
from movix.media import (
    AssetObservedMedia,
    MediaLocationObservation,
    MediaUriKind,
)
from movix.preflight import (
    ProgramPreflightBlocked,
    ProgramPreflightBlockedCode,
    ProgramPreflightReady,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)

from tests.fixtures.media.generate_project_fixtures import generate_projects
from tests.preflight.expected_media_support import media_batch, media_delivery


FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "media"
PROJECT_NAMES = (
    "preview_project.movix.json",
    "linked_av_project.movix.json",
    "linked_av_unbound_project.movix.json",
    "av_sync_preview_project.movix.json",
    "audio_only_project.movix.json",
    "independent_audio_project.movix.json",
    "av_sync_unlinked_project.movix.json",
    "multi_audio_project.movix.json",
)
EXISTING_PROJECT_HASHES = {
    "preview_project.movix.json": (
        "023852b8a905d0831d399a3d09e29b7a971c50265967937a3556dddd7d5c8289"
    ),
    "linked_av_project.movix.json": (
        "b201f2f956c719afb21fd0cba652e8849c22e426858d497a7c9b57d33a0fcb2f"
    ),
    "linked_av_unbound_project.movix.json": (
        "fe310e2bf9d0ee632f3862467768fc5809e479a6ff4c35e38af8e90e77cce2f6"
    ),
    "av_sync_preview_project.movix.json": (
        "8be56ba77fc53c75471b01231a688d42a6c8d328c4479ab664424f46c15b5015"
    ),
}


def test_project_fixture_generation_is_stable_and_round_trips(
    tmp_path: Path,
) -> None:
    generated = {
        path.name: path for path in generate_projects(tmp_path)
    }

    assert tuple(generated) == PROJECT_NAMES
    for name in PROJECT_NAMES:
        committed = (FIXTURE_ROOT / name).read_bytes()
        generated_bytes = generated[name].read_bytes()
        assert generated_bytes == committed
        if name in EXISTING_PROJECT_HASHES:
            assert (
                sha256(committed).hexdigest()
                == EXISTING_PROJECT_HASHES[name]
            )

        project = Project.load_json(generated[name])
        before_round_trip = generated[name].read_bytes()
        project.save_json(generated[name])
        assert generated[name].read_bytes() == before_round_trip


def test_project_fixtures_are_v04_relative_and_baseline_free() -> None:
    for name in PROJECT_NAMES:
        document = json.loads((FIXTURE_ROOT / name).read_text(encoding="utf-8"))
        assert document["schema"] == "movix.project.v0.4"
        assert document["assets"]
        assert all(
            asset["uri_kind"] == "project_relative"
            and asset["expected_media_baseline"] is None
            for asset in document["assets"]
        )
        Project.load_json(FIXTURE_ROOT / name).validate()


def _load(name: str) -> Project:
    return Project.load_json(FIXTURE_ROOT / name)


def _program(project: Project) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            session_id="independent-audio-fixture-test",
            project_id=project.id,
            sequence_id=project.sequence.id,
            graph_id=project.timeline.id,
            project_revision=0,
            project_snapshot=create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def test_program_fixture_matrix_covers_zero_one_independent_and_multi_audio(
) -> None:
    zero = _program(_load("preview_project.movix.json"))
    assert all(
        not segment.audio_contributions
        for segment in zero.semantics.segments
    )
    assert ProgramCapabilityKind.CANONICAL_SILENCE in {
        requirement.kind for requirement in zero.capability_requirements
    }
    assert ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM not in {
        requirement.kind for requirement in zero.capability_requirements
    }

    audio_only = _program(_load("audio_only_project.movix.json"))
    assert len(audio_only.semantics.segments) == 1
    audio_only_segment = audio_only.semantics.segments[0]
    assert audio_only_segment.content_kind is ProgramContentKind.AUDIO_ONLY
    assert audio_only_segment.video is None
    assert len(audio_only_segment.audio_contributions) == 1
    assert ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX not in {
        requirement.kind for requirement in audio_only.capability_requirements
    }

    independent_project = _load("independent_audio_project.movix.json")
    independent = _program(independent_project)
    assert independent_project.timeline.av_clip_links == ()
    assert len(independent.semantics.segments) == 1
    independent_segment = independent.semantics.segments[0]
    assert independent_segment.content_kind is ProgramContentKind.VIDEO_AUDIO
    assert independent_segment.video is not None
    assert len(independent_segment.audio_contributions) == 1

    multi = _program(_load("multi_audio_project.movix.json"))
    overlap = next(
        segment for segment in multi.semantics.segments
        if len(segment.audio_contributions) == 2
    )
    assert overlap.timeline_range == TimeRange(Time.seconds(2), Time.seconds(2))
    assert sum(
        requirement.kind is ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX
        for requirement in multi.capability_requirements
    ) == 1


def test_linked_and_unlinked_sync_fixtures_have_equal_program_audio_results(
) -> None:
    linked_document = json.loads(
        (FIXTURE_ROOT / "av_sync_preview_project.movix.json").read_text(
            encoding="utf-8"
        )
    )
    unlinked_document = json.loads(
        (FIXTURE_ROOT / "av_sync_unlinked_project.movix.json").read_text(
            encoding="utf-8"
        )
    )
    assert linked_document["timeline"]["av_clip_links"]
    assert unlinked_document["timeline"]["av_clip_links"] == []
    linked_document["timeline"]["av_clip_links"] = []
    assert unlinked_document == linked_document

    linked = _program(_load("av_sync_preview_project.movix.json"))
    unlinked = _program(_load("av_sync_unlinked_project.movix.json"))
    assert linked.semantics == unlinked.semantics
    assert linked.source_dependencies == unlinked.source_dependencies
    assert linked.capability_requirements == unlinked.capability_requirements


def _synthetic_observation(asset: object) -> AssetObservedMedia:
    assert hasattr(asset, "id")
    assert hasattr(asset, "semantic_media_target")
    assert hasattr(asset, "streams")
    target = asset.semantic_media_target
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    physical_streams = []
    for stream in asset.streams:
        binding = stream.binding
        assert isinstance(binding, ContainerStreamBinding)
        if isinstance(stream, VideoStream):
            physical_streams.append(
                PhysicalStreamSignature(
                    binding.container_stream_index,
                    binding.format_stream_id,
                    StreamKind.VIDEO,
                    Fraction(1, 25),
                    Time.zero(),
                    stream.presentation_offset,
                    stream.duration,
                    stream.frame_rate_mode,
                    stream.frame_rate,
                    stream.display_transform,
                    160,
                    96,
                    Fraction(1, 1),
                    None,
                )
            )
        else:
            assert isinstance(stream, AudioStream)
            physical_streams.append(
                PhysicalStreamSignature(
                    binding.container_stream_index,
                    binding.format_stream_id,
                    StreamKind.AUDIO,
                    Fraction(1, stream.sample_rate or 48_000),
                    Time.zero(),
                    stream.presentation_offset,
                    stream.duration,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    stream.sample_rate,
                )
            )
    baseline = ExpectedMediaBaseline(
        "lightweight_file_stream.v0.1",
        None,
        0,
        0,
        tuple(physical_streams),
    )
    return AssetObservedMedia(asset.id, location, baseline)


def _media_batch(project: Project, *, prefix: str):
    deliveries = tuple(
        media_delivery(
            asset,
            _synthetic_observation(asset),
            tab_id=f"{prefix}-tab",
            session_id=f"{prefix}-session",
            runtime_id=f"{prefix}-runtime",
            runtime_generation=0,
            project_id=project.id,
            project_revision=0,
            source_context_id=f"{prefix}-source",
            source_context_revision=0,
        )
        for asset in project.assets
    )
    return media_batch(deliveries)


@pytest.mark.parametrize("consumer", ("preview", "export"))
@pytest.mark.parametrize(
    "fixture_name",
    ("audio_only_project.movix.json", "independent_audio_project.movix.json"),
)
def test_single_audio_contribution_is_ready_for_preview_and_export(
    consumer: str,
    fixture_name: str,
) -> None:
    project = _load(fixture_name)
    prefix = f"single-{consumer}-{project.id}"
    batch = _media_batch(project, prefix=prefix)
    kwargs = dict(
        session_id=f"{prefix}-session",
        project_revision=0,
        tab_id=f"{prefix}-tab",
        runtime_id=f"{prefix}-runtime",
        runtime_generation=0,
        source_context_id=f"{prefix}-source",
        source_context_revision=0,
        request_id=f"{prefix}-request",
        batch=batch,
    )
    result = (
        evaluate_preview_program_preflight(project, **kwargs)
        if consumer == "preview"
        else evaluate_export_program_preflight(project, **kwargs)
    )
    assert isinstance(result.result, ProgramPreflightReady)
    assert result.program is result.result.program


@pytest.mark.parametrize("consumer", ("preview", "export"))
def test_multi_audio_final_preflight_blocks_without_mixer_or_runtime(
    consumer: str,
) -> None:
    project = _load("multi_audio_project.movix.json")
    prefix = f"multi-{consumer}"
    batch = _media_batch(project, prefix=prefix)
    kwargs = dict(
        session_id=f"{prefix}-session",
        project_revision=0,
        tab_id=f"{prefix}-tab",
        runtime_id=f"{prefix}-runtime",
        runtime_generation=0,
        source_context_id=f"{prefix}-source",
        source_context_revision=0,
        request_id=f"{prefix}-request",
        batch=batch,
    )
    result = (
        evaluate_preview_program_preflight(project, **kwargs)
        if consumer == "preview"
        else evaluate_export_program_preflight(project, **kwargs)
    )

    assert isinstance(result.result, ProgramPreflightBlocked)
    assert result.program is None
    assert any(
        issue.code is ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        and issue.requirement.kind
        is ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX
        for issue in result.result.issues
    )
    assert not hasattr(result.result, "decoder")
    assert not hasattr(result.result, "backend")
