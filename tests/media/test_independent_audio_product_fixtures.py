"""Regression coverage for independent-audio product Project fixtures."""

from __future__ import annotations

from fractions import Fraction
from hashlib import sha256
import json
import re
from pathlib import Path
from shutil import copy2
from threading import Event

import pytest

from movix.app import (
    ResolvedPreviewAudioMix,
    evaluate_preview_program_preflight,
    resolve_preview_audio_at,
)
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    FrameRate,
    PhysicalStreamSignature,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.core import Project, PROJECT_JSON_SCHEMA
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.export import evaluate_export_program_preflight
from movix.media import (
    AssetObservedMedia,
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
    ObservedVideoStreamColor,
    ProbedVideoStream,
    observe_video_color,
    probe_local_media,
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

from tests.fixtures.media.generate_project_fixtures import (
    build_linked_av_project,
    generate_projects,
)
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
    "audio_mix_controls_project.movix.json",
)
EXISTING_PROJECT_HASHES = {
    "preview_project.movix.json": (
        "565d7635f9fc15bdaee625018dc099bf847bcb9cc540813cda27d0c0a9879ddc"
    ),
    "linked_av_project.movix.json": (
        "3f1b8ec5c98cfa1ac14b0b2734dc7d1434bf2a44a855f2043f857bd6d7736c85"
    ),
    "linked_av_unbound_project.movix.json": (
        "1f4a5a0ce1900760c6c79f98e6f344408cfc6c7fc1b2a987874b6d188ba674af"
    ),
    "av_sync_preview_project.movix.json": (
        "8cc4949a54749ce01d11914c0048f8b73f895f80c4a1dd10ace386fd81c70941"
    ),
}

# ``linked_av_project.movix.json`` is the production bound smoke fixture. It
# also carries additive local user content (an extra Asset and its Media Track
# used by the source-monitor semantic tests), so the bulk generator produces
# only its base. The committed document is locked by its own hash and by the
# v0.6 load/validate assertions instead of byte-for-byte generator equality.
PROJECTS_WITH_ADDITIVE_CONTENT = frozenset({"linked_av_project.movix.json"})

_SOURCE_MTIME_FIELD = re.compile(rb'("source_modified_time_ns": )\d+')


def _without_physical_mtime(payload: bytes) -> bytes:
    """Drop the checkout-dependent media timestamp before comparing fixtures.

    The generator records the physical mtime of the media file it probed, which
    is a property of the working tree, not of the generator: a fresh checkout
    stamps a new mtime while the committed fixture keeps the value observed when
    it was generated.  Every other byte - schema, ordering, formatting and all
    remaining baseline facts - is still compared exactly.
    """

    return _SOURCE_MTIME_FIELD.sub(rb"\g<1><mtime>", payload)


def test_project_fixture_generation_is_stable_and_round_trips(
    tmp_path: Path,
) -> None:
    for media in FIXTURE_ROOT.glob("*.mp4"):
        copy2(media, tmp_path / media.name)
    generated = {
        path.name: path for path in generate_projects(tmp_path)
    }

    assert tuple(generated) == PROJECT_NAMES
    for name in PROJECT_NAMES:
        committed = (FIXTURE_ROOT / name).read_bytes()
        generated_bytes = generated[name].read_bytes()
        if name not in PROJECTS_WITH_ADDITIVE_CONTENT:
            assert _without_physical_mtime(generated_bytes) == (
                _without_physical_mtime(committed)
            )
        if name in EXISTING_PROJECT_HASHES:
            assert (
                sha256(committed).hexdigest()
                == EXISTING_PROJECT_HASHES[name]
            )

        project = Project.load_json(generated[name])
        before_round_trip = generated[name].read_bytes()
        project.save_json(generated[name])
        assert generated[name].read_bytes() == before_round_trip


def test_project_fixtures_are_v06_relative_and_baseline_free() -> None:
    for name in PROJECT_NAMES:
        document = json.loads((FIXTURE_ROOT / name).read_text(encoding="utf-8"))
        assert document["schema"] == PROJECT_JSON_SCHEMA
        Project.load_json(FIXTURE_ROOT / name).validate()
        if name in PROJECTS_WITH_ADDITIVE_CONTENT:
            # The additive user Asset is an absolute local path and may carry
            # a real expected baseline; only the generated base is constrained.
            continue
        assert document["assets"]
        assert all(
            asset["uri_kind"] == "project_relative"
            and asset["expected_media_baseline"] is None
            for asset in document["assets"]
        )


def test_linked_av_fixture_declares_full_scan_cadence_and_admits_preview() -> None:
    """The bound smoke fixture must declare the real media's cadence facts.

    Production observation always uses ``CadenceProbeMode.FULL_SCAN``, so a
    Project that declares ``unknown``/``None`` video cadence for a stream that
    is really constant 25/1 is blocked with ``source_declaration_mismatch``
    before any decode.  This keeps the generated fixture aligned with the real
    ``av_multistream.mp4`` facts and guards Preview admission end to end.
    """

    pytest.importorskip("av")

    project = build_linked_av_project(FIXTURE_ROOT / "av_multistream.mp4")
    asset = project.get_asset("asset-main")
    probe = probe_local_media(
        FIXTURE_ROOT / "av_multistream.mp4",
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    observed_by_index = {
        stream.container_stream_index: stream for stream in probe.streams
    }

    consumed_stream_ids = sorted(
        {
            element.stream_id
            for clip in project.timeline.clips
            for element in clip.elements
        }
    )
    assert consumed_stream_ids

    for stream_id in consumed_stream_ids:
        stream = asset.get_stream(stream_id)
        if not isinstance(stream, VideoStream):
            continue
        binding = stream.binding
        assert isinstance(binding, ContainerStreamBinding)
        observed = observed_by_index[binding.container_stream_index]
        assert isinstance(observed, ProbedVideoStream)
        assert stream.frame_rate_mode is VideoFrameRateMode.CONSTANT
        assert stream.frame_rate == FrameRate(25, 1)
        assert stream.frame_rate_mode is observed.frame_rate_mode
        assert stream.frame_rate == observed.frame_rate

    prefix = "linked-av-declaration"
    scope = MediaObservationScope(
        f"{prefix}-tab",
        f"{prefix}-session",
        f"{prefix}-runtime",
        0,
        project.id,
        0,
        f"{prefix}-source",
        0,
    )
    target = asset.semantic_media_target
    request = MediaObservationRequest(
        asset.id,
        target,
        MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        scope,
    )
    completed = Event()
    deliveries: list[MediaObservationBatchDelivery] = []

    def receive(delivery: MediaObservationBatchDelivery) -> None:
        deliveries.append(delivery)
        completed.set()

    owner = MediaObservationOwner(max_workers=1)
    try:
        owner.subscribe_batch(
            MediaObservationBatchRequest((request,)),
            receive,
        )
        assert completed.wait(30)
    finally:
        owner.close()
    assert len(deliveries) == 1
    batch = deliveries[0]
    assert batch.lifecycle is MediaObservationLifecycle.READY

    result = evaluate_preview_program_preflight(
        project,
        session_id=scope.session_id,
        project_revision=scope.project_revision,
        tab_id=scope.tab_id,
        runtime_id=scope.runtime_id,
        runtime_generation=scope.runtime_generation,
        source_context_id=scope.source_context_id,
        source_context_revision=scope.source_context_revision,
        request_id=f"{prefix}-request",
        batch=batch,
    )
    assert isinstance(result.result, ProgramPreflightReady)
    assert result.program is result.result.program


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


def test_multi_audio_fixture_resolves_one_ordered_preview_mix() -> None:
    project = _load("multi_audio_project.movix.json")
    program = _program(project)

    resolution = resolve_preview_audio_at(
        program,
        Time.seconds(2) + Time(1, 4),
    )

    assert isinstance(resolution, ResolvedPreviewAudioMix)
    assert tuple(
        contribution.track_id for contribution in resolution.contributions
    ) == ("multi-audio-a1", "multi-audio-a2")
    assert all(
        contribution.timeline_range == resolution.timeline_range
        for contribution in resolution.contributions
    )
    assert tuple(
        contribution.clip_id for contribution in resolution.contributions
    ) == ("multi-audio-clip-a1", "multi-audio-clip-a2")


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
    assert audio_only_segment.video_layers == ()
    assert len(audio_only_segment.audio_contributions) == 1
    assert ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX not in {
        requirement.kind for requirement in audio_only.capability_requirements
    }

    independent_project = _load("independent_audio_project.movix.json")
    independent = _program(independent_project)
    # Independent audio is a separate single-Element Clip, not a link.
    assert all(len(clip.elements) == 1 for clip in independent_project.timeline.clips)
    assert len(independent.semantics.segments) == 1
    independent_segment = independent.semantics.segments[0]
    assert independent_segment.content_kind is ProgramContentKind.VIDEO_AUDIO
    assert independent_segment.video_layers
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
    # The composite linked fixture holds one Clip with a Video and an Audio
    # Element; the unlinked fixture holds two single-Element Clips.
    def _multi_element(document: dict) -> bool:
        return any(
            len(clip["elements"]) > 1
            for track in document["timeline"]["tracks"]
            for clip in track["items"]
        )

    assert _multi_element(linked_document)
    assert not _multi_element(unlinked_document)

    linked = _program(_load("av_sync_preview_project.movix.json"))
    unlinked = _program(_load("av_sync_unlinked_project.movix.json"))
    # Container identity differs by design; the user-visible program output
    # (per-segment video/audio source mapping) must be identical.
    assert _program_output(linked) == _program_output(unlinked)
    assert linked.source_dependencies == unlinked.source_dependencies
    assert linked.capability_requirements == unlinked.capability_requirements


def _program_output(result: ProgramEvaluationSuccess):
    return tuple(
        (
            segment.timeline_range,
            segment.content_kind,
            tuple(
                (layer.source, layer.source_range)
                for layer in segment.video_layers
            ),
            tuple(
                (c.source, c.source_range) for c in segment.audio_contributions
            ),
        )
        for segment in result.semantics.segments
    )


def _synthetic_observation(
    asset: object,
    *,
    audio_channel_count: int | None = 1,
) -> AssetObservedMedia:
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
                    audio_channel_count,
                )
            )
    path = Path(target.normalized_absolute_path)
    try:
        stat = path.stat()
        size_bytes = int(stat.st_size)
        modified_time_ns = int(stat.st_mtime_ns)
    except OSError:
        size_bytes = 0
        modified_time_ns = 0
    baseline = ExpectedMediaBaseline(
        "lightweight_file_stream.v0.1",
        None,
        size_bytes,
        modified_time_ns,
        tuple(physical_streams),
    )
    video_color = []
    if path.is_file():
        for stream in asset.streams:
            binding = stream.binding
            if isinstance(stream, VideoStream) and binding is not None:
                facts = observe_video_color(
                    path, binding.container_stream_index
                )
                video_color.append(
                    ObservedVideoStreamColor(
                        binding.container_stream_index,
                        binding.format_stream_id,
                        facts,
                    )
                )
    return AssetObservedMedia(
        asset.id,
        location,
        baseline,
        tuple(video_color),
    )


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
def test_missing_execution_backend_blocks_before_start(
    consumer: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if consumer == "preview":
        import movix.app.preview_preflight as adapter

        monkeypatch.setattr(adapter, "_preview_backend_available", lambda: False)
    else:
        import movix.export.preflight as adapter

        monkeypatch.setattr(adapter, "_export_backend_available", lambda: False)

    project = _load("audio_only_project.movix.json")
    prefix = f"backend-{consumer}"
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
    assert any(
        issue.code is ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        for issue in result.result.issues
    )


@pytest.mark.parametrize("consumer", ("preview", "export"))
def test_missing_native_dsp_blocks_audio_mix_before_start(
    consumer: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preview and Export must gate the shared audio DSP on ``movix._native``.

    The single decode/resample/mix owner is now the native extension; PyAV may
    still be discoverable while the native module is missing, so the execution
    evidence must include the native dependency instead of entering READY and
    failing at render time.
    """

    import movix.app.preview_preflight as preview_adapter
    import movix.export.preflight as export_adapter

    monkeypatch.setattr(preview_adapter, "native_module_available", lambda: False)
    monkeypatch.setattr(export_adapter, "native_module_available", lambda: False)

    project = _load("multi_audio_project.movix.json")
    prefix = f"native-dsp-{consumer}"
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
    assert any(
        issue.code is ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        and issue.requirement.kind is ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX
        for issue in result.result.issues
    )


def test_export_missing_pyav_blocks_before_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export.preflight as export_adapter

    monkeypatch.setattr(export_adapter, "find_spec", lambda name: None)

    project = _load("multi_audio_project.movix.json")
    prefix = "export-no-pyav"
    batch = _media_batch(project, prefix=prefix)
    result = evaluate_export_program_preflight(
        project,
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

    assert isinstance(result.result, ProgramPreflightBlocked)
    assert any(
        issue.code is ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        for issue in result.result.issues
    )


@pytest.mark.parametrize("consumer", ("preview", "export"))
@pytest.mark.parametrize(
    ("audio_channel_count", "expected_code"),
    (
        (None, ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNKNOWN),
        (1, None),
        (2, None),
        (6, ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNSUPPORTED),
    ),
)
def test_observed_audio_channel_count_admission(
    consumer: str,
    audio_channel_count: int | None,
    expected_code: ProgramPreflightBlockedCode | None,
) -> None:
    project = _load("audio_only_project.movix.json")
    prefix = f"layout-{consumer}-{audio_channel_count}"
    deliveries = tuple(
        media_delivery(
            asset,
            _synthetic_observation(
                asset,
                audio_channel_count=audio_channel_count,
            ),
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
    kwargs = dict(
        session_id=f"{prefix}-session",
        project_revision=0,
        tab_id=f"{prefix}-tab",
        runtime_id=f"{prefix}-runtime",
        runtime_generation=0,
        source_context_id=f"{prefix}-source",
        source_context_revision=0,
        request_id=f"{prefix}-request",
        batch=media_batch(deliveries),
    )
    result = (
        evaluate_preview_program_preflight(project, **kwargs)
        if consumer == "preview"
        else evaluate_export_program_preflight(project, **kwargs)
    )

    if expected_code is None:
        assert isinstance(result.result, ProgramPreflightReady)
        assert result.program is result.result.program
        return
    assert isinstance(result.result, ProgramPreflightBlocked)
    assert result.program is None
    assert any(
        issue.code is expected_code for issue in result.result.issues
    )


@pytest.mark.parametrize("consumer", ("preview", "export"))
def test_multi_audio_final_preflight_ready_with_mixer_capability(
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

    assert isinstance(result.result, ProgramPreflightReady)
    assert result.program is result.result.program
    assert any(
        requirement.kind is ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX
        for requirement in result.program.capability_requirements
    )
