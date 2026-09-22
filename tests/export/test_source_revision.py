from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from fractions import Fraction

import pytest

from movix.core import (
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    VideoFrameRateMode,
)
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.export import (
    ExportPresetId,
    ObservedSourceStream,
    SourceMediaRevision,
    SourceRevisionComparison,
    SourceRevisionRequest,
    SourceStreamRequirement,
    compare_source_revisions,
    source_revision_signature,
)

from .support import build_test_export_plan, make_export_scenario


def _request() -> SourceRevisionRequest:
    return SourceRevisionRequest(
        media_target=_target(),
        streams=(
            SourceStreamRequirement(
                asset_id="asset-0",
                core_stream_id="video-0",
                kind=StreamKind.VIDEO,
                binding=ContainerStreamBinding(4, StreamKind.VIDEO, 40),
            ),
            SourceStreamRequirement(
                asset_id="asset-0",
                core_stream_id="audio-0",
                kind=StreamKind.AUDIO,
                binding=ContainerStreamBinding(7, StreamKind.AUDIO, 70),
            ),
        ),
    )


def _video_stream() -> ObservedSourceStream:
    return ObservedSourceStream(
        asset_id="asset-0",
        core_stream_id="video-0",
        binding=ContainerStreamBinding(4, StreamKind.VIDEO, 40),
        time_base=Fraction(1, 90_000),
        first_presentation_time=Time(9_000, 90_000),
        duration=Time.seconds(2),
        width=1_920,
        height=1_080,
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(25),
    )


def _audio_stream() -> ObservedSourceStream:
    return ObservedSourceStream(
        asset_id="asset-0",
        core_stream_id="audio-0",
        binding=ContainerStreamBinding(7, StreamKind.AUDIO, 70),
        time_base=Fraction(1, 48_000),
        first_presentation_time=Time.zero(),
        duration=Time.seconds(2),
        sample_rate=48_000,
    )


def _revision(
    *,
    observed_at_ns: int = 100,
    streams: tuple[ObservedSourceStream, ...] | None = None,
) -> SourceMediaRevision:
    return SourceMediaRevision(
        job_id="job-1",
        media_target=_target(),
        canonical_path="C:/projects/movix/media/source.mp4",
        file_identity="volume:file",
        size_bytes=123_456,
        modified_time_ns=789_000,
        observed_at_ns=observed_at_ns,
        streams=streams or (_video_stream(), _audio_stream()),
    )


def test_observation_time_is_not_part_of_revision_signature() -> None:
    request = _request()
    baseline = _revision(observed_at_ns=100)
    current = _revision(observed_at_ns=999)

    assert baseline != current
    assert source_revision_signature(
        baseline,
        request=request,
    ) == source_revision_signature(current, request=request)
    assert (
        compare_source_revisions(baseline, current, request=request)
        is SourceRevisionComparison.MATCH
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("job_id", "job-2"),
        (
            "media_target",
            LocalSemanticMediaTarget(MediaPathFlavor.WINDOWS, "D:/media/replaced.mp4"),
        ),
        ("canonical_path", "D:/media/source.mp4"),
        ("file_identity", "volume:other-file"),
        ("size_bytes", 123_457),
        ("modified_time_ns", 789_001),
    ],
)
def test_revision_identity_or_file_metadata_change_returns_changed(
    field: str,
    value: object,
) -> None:
    baseline = _revision()
    current = replace(baseline, **{field: value}, observed_at_ns=200)

    assert (
        compare_source_revisions(baseline, current, request=_request())
        is SourceRevisionComparison.CHANGED
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        (
            "binding",
            ContainerStreamBinding(5, StreamKind.VIDEO, 40),
        ),
        (
            "binding",
            ContainerStreamBinding(4, StreamKind.AUDIO, 40),
        ),
        (
            "binding",
            ContainerStreamBinding(4, StreamKind.VIDEO, 41),
        ),
        ("time_base", Fraction(1, 1_000)),
        ("first_presentation_time", Time(1, 5)),
        ("duration", Time.seconds(3)),
        ("width", 1_280),
        ("height", 720),
        ("frame_rate_mode", VideoFrameRateMode.VARIABLE),
        ("frame_rate", FrameRate(30)),
    ],
)
def test_any_selected_stream_signature_change_returns_changed(
    field: str,
    value: object,
) -> None:
    baseline = _revision()
    changed_video = replace(_video_stream(), **{field: value})
    current = _revision(
        observed_at_ns=200,
        streams=(changed_video, _audio_stream()),
    )

    assert (
        compare_source_revisions(baseline, current, request=_request())
        is SourceRevisionComparison.CHANGED
    )


def test_selected_audio_sample_rate_change_returns_changed() -> None:
    baseline = _revision()
    current = _revision(
        observed_at_ns=200,
        streams=(_video_stream(), replace(_audio_stream(), sample_rate=44_100)),
    )

    assert (
        compare_source_revisions(baseline, current, request=_request())
        is SourceRevisionComparison.CHANGED
    )


def test_selected_stream_return_order_is_canonicalized() -> None:
    baseline = _revision(streams=(_video_stream(), _audio_stream()))
    reordered = _revision(
        observed_at_ns=200,
        streams=(_audio_stream(), _video_stream()),
    )

    signature = source_revision_signature(reordered, request=_request())

    assert [stream.core_stream_id for stream in signature.streams] == [
        "audio-0",
        "video-0",
    ]
    assert (
        compare_source_revisions(baseline, reordered, request=_request())
        is SourceRevisionComparison.MATCH
    )


@pytest.mark.parametrize(
    "streams",
    [
        (_video_stream(),),
        (_video_stream(), _audio_stream(), _audio_stream()),
        (
            _video_stream(),
            _audio_stream(),
            replace(_audio_stream(), core_stream_id="audio-extra"),
        ),
    ],
    ids=["missing", "duplicate", "unexpected"],
)
def test_missing_or_duplicate_selected_observation_is_rejected(
    streams: tuple[ObservedSourceStream, ...],
) -> None:
    with pytest.raises(ValueError, match="selected stream"):
        source_revision_signature(_revision(streams=streams), request=_request())


def test_semantic_media_target_is_a_frozen_plan_field() -> None:
    scenario = make_export_scenario(source_rate=None)
    before = create_project_semantic_snapshot(scenario.project)
    first = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    second = build_test_export_plan(
        scenario.project,
        scenario.timeline_id,
        ExportPresetId.LANDSCAPE_1080P_V0_1,
    )

    assert first == second
    assert first.source_revision_requests[0].media_target == _target()


def _target() -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(
        MediaPathFlavor.WINDOWS,
        "C:/projects/movix/media/source.mp4",
    )
    assert not hasattr(first, "source_revision_context")
    assert not hasattr(first, "project_directory")
    assert create_project_semantic_snapshot(scenario.project) == before
