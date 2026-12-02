from __future__ import annotations

import ctypes
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from os import utime
from pathlib import Path
from shutil import copy2
from sys import platform
from dataclasses import replace
from array import array
from fractions import Fraction
from types import SimpleNamespace

import av
import pytest

from movix.core import (
    AudioLimiter,
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoColorInterpretation,
    VideoDisplayTransform,
    VideoFrameRateMode,
    ColorInterpretationOrigin,
)
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    ExportPresetId,
    ExportBackendRequest,
    ExportChromaSubsampling,
    ExecutionPolicy,
    H264_MF_SOFTWARE_CANDIDATE_V1,
    LIBX264_REFERENCE_V1,
    PyAVSourceRevisionObserver,
    STANDARD_H264_SDR_V1,
    STANDARD_H264_SDR_V2,
    SourceColorFieldState,
    SourceColorObservation,
    SourceRevisionComparison,
    compare_source_revisions,
    export_with_pyav,
    inspect_pyav_capability,
    observe_local_file,
    resolve_encoding_spec,
    source_revision_signature,
)

from movix.media import observe_video_color
from tests.core.support import insert_media_clip, local_media_target

from .backend_support import MEDIA_ROOT, make_backend_project, make_backend_request
from .support import insert_linked_av_composite, run_on_export_worker_thread


@pytest.mark.parametrize(
    (
        "source_rate",
        "source_mode",
        "video_index",
        "video_format_id",
        "edit_rate",
        "duration",
        "expected_frames",
        "media_name",
    ),
    [
        (
            FrameRate(25),
            None,
            0,
            1,
            FrameRate(30),
            Time(2, 5),
            12,
            "export_bt709_multistream.mp4",
        ),
        (
            FrameRate(25),
            None,
            0,
            1,
            FrameRate(50),
            Time(2, 5),
            20,
            "export_bt709_multistream.mp4",
        ),
        (
            FrameRate(50),
            None,
            1,
            2,
            FrameRate(25),
            Time(2, 5),
            10,
            "export_bt709_multistream.mp4",
        ),
        (
            None,
            VideoFrameRateMode.VARIABLE,
            0,
            1,
            FrameRate(25),
            Time(4, 5),
            20,
            "export_bt709_vfr.mp4",
        ),
    ],
)
def test_real_pts_cadence_conversion_matches_absolute_cfr_grid(
    tmp_path: Path,
    source_rate: FrameRate | None,
    source_mode: VideoFrameRateMode | None,
    video_index: int,
    video_format_id: int,
    edit_rate: FrameRate,
    duration: Time,
    expected_frames: int,
    media_name: str,
) -> None:
    project, timeline_id = make_backend_project(
        media_name=media_name,
        edit_rate=edit_rate,
        source_rate=source_rate,
        source_mode=source_mode,
        video_index=video_index,
        video_format_id=video_format_id,
        audio_index=None if source_rate is None else 2,
        duration=duration,
    )
    before = create_project_semantic_snapshot(project)
    request = make_backend_request(project, timeline_id, tmp_path / "cadence.mp4")

    receipt = export_with_pyav(request)

    assert receipt.validation.decoded_video_frame_count == expected_frames
    assert receipt.validation.first_video_pts == 0
    assert receipt.validation.video_pts_strictly_increasing
    assert receipt.validation.faststart
    assert not receipt.validation.fragmented
    assert create_project_semantic_snapshot(project) == before
    if source_rate is None:
        with av.open(receipt.target_path) as container:
            output_frames = list(container.decode(container.streams.video[0]))
        repeated_a = _center_rgb(output_frames[2])
        repeated_b = _center_rgb(output_frames[3])
        changed = _center_rgb(output_frames[4])
        assert sum(abs(left - right) for left, right in zip(repeated_a, repeated_b)) < 8
        assert sum(abs(left - right) for left, right in zip(repeated_b, changed)) > 3


def test_portrait_transform_hard_cut_gap_and_44100_audio_are_verified(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        duration=Time(2, 5),
        transform=VideoDisplayTransform(
            rotation_degrees_cw=90,
            mirrored_horizontally=True,
        ),
        canvas=ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
    )
    editor = project.edit_timeline(timeline_id)
    editor.move_clip("video-left", target_track_id="v1", at=Time.zero())
    insert_linked_av_composite(
        editor,
        project,
        track_id="v1",
        clip_id="video-right",
        asset_id="asset-selected",
        video_stream_id="video-selected",
        audio_stream_id="audio-selected",
        at=Time(3, 5),
        source_range=TimeRange(Time.seconds(1), Time(2, 5)),
    )
    request = make_backend_request(
        project,
        timeline_id,
        tmp_path / "portrait.mp4",
        preset_id=ExportPresetId.PORTRAIT_1080P_V0_1,
    )

    receipt = export_with_pyav(request)

    assert (receipt.validation.width, receipt.validation.height) == (1_080, 1_920)
    assert receipt.validation.audio_codec == "aac"
    assert receipt.validation.expected_audio_sample_count == 48_000
    assert 0 <= receipt.validation.audio_tail_error_samples <= 1_024
    assert receipt.validation.output_pixel_format == "yuv420p"
    assert receipt.validation.color_primaries == "bt709"
    assert receipt.validation.color_range == "limited"
    assert receipt.peak_buffer_bytes <= 1_080 * 1_920 * 3 // 2
    with av.open(receipt.target_path) as container:
        video_frames = list(container.decode(container.streams.video[0]))
    assert _mean_luma(video_frames[12]) < 30
    # The default original-size centred composition keeps the tiny 96x160
    # display extent inside the much larger portrait canvas instead of
    # upscaling it; the content region exists but the mean luma stays low.
    assert _content_bbox(video_frames[15]) is not None
    gap_level, marker_level = _gap_and_marker_levels(Path(receipt.target_path))
    assert gap_level < 100
    assert marker_level > 500


def test_multistream_binding_selects_requested_video_and_audio(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        source_rate=FrameRate(50),
        video_index=1,
        video_format_id=2,
        audio_index=2,
        audio_format_id=3,
        duration=Time(2, 5),
    )
    request = make_backend_request(project, timeline_id, tmp_path / "selected.mp4")
    observer = PyAVSourceRevisionObserver(request.job_id)

    revision = observer.observe(request.plan.source_revision_requests[0])
    receipt = export_with_pyav(request)

    assert [stream.binding.container_stream_index for stream in revision.streams] == [
        2,
        1,
    ]
    video_observation = next(
        stream
        for stream in revision.streams
        if stream.frame_rate_mode is not None
    )
    assert video_observation.frame_rate_mode is VideoFrameRateMode.UNKNOWN
    assert video_observation.frame_rate is None
    repeated = observer.observe(request.plan.source_revision_requests[0])
    assert source_revision_signature(
        revision,
        request=request.plan.source_revision_requests[0],
    ) == source_revision_signature(
        repeated,
        request=request.plan.source_revision_requests[0],
    )
    changed = replace(
        repeated,
        streams=tuple(
            replace(
                stream,
                frame_rate_mode=VideoFrameRateMode.CONSTANT,
                frame_rate=FrameRate(50),
            )
            if stream.core_stream_id == video_observation.core_stream_id
            else stream
            for stream in repeated.streams
        ),
    )
    assert (
        compare_source_revisions(
            revision,
            changed,
            request=request.plan.source_revision_requests[0],
        )
        is SourceRevisionComparison.CHANGED
    )
    with av.open(receipt.target_path) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[5].reformat(format="rgb24")
    raw = bytes(rgb.planes[0])
    offset = (rgb.height // 2) * rgb.planes[0].line_size + (rgb.width // 2) * 3
    red, green, _ = raw[offset : offset + 3]
    assert green > red


def test_capability_report_accepts_complete_spec_without_mutating_it(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    request = make_backend_request(project, timeline_id, tmp_path / "capability.mp4")
    before = request.spec

    report = inspect_pyav_capability(request.spec)

    assert report.supported
    assert report.spec is before
    assert report.provider_identity is not None
    assert report.ffmpeg_version is not None

    unsupported = replace(request.spec, video_encoder_name="missing_movix_encoder")
    rejected = inspect_pyav_capability(unsupported)
    assert not rejected.supported
    assert rejected.spec is unsupported
    assert any(issue.field == "video" for issue in rejected.issues)


def test_unbound_and_unknown_color_fail_structurally(
    tmp_path: Path,
) -> None:
    unbound, timeline_id = make_backend_project(bound=False, duration=Time(1, 5))
    request = make_backend_request(unbound, timeline_id, tmp_path / "unbound.mp4")
    with pytest.raises(ExportBackendError) as missing:
        export_with_pyav(request)
    assert missing.value.code is ExportBackendErrorCode.MEDIA_BINDING_MISSING

    unknown, timeline_id = make_backend_project(
        media_name="preview_25fps.mp4",
        audio_index=None,
        duration=Time(1, 5),
    )
    request = make_backend_request(unknown, timeline_id, tmp_path / "unknown.mp4")
    with pytest.raises(ExportBackendError) as color:
        export_with_pyav(request)
    assert color.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
    assert not Path(request.target_path).exists()

    wrong_id, timeline_id = make_backend_project(
        video_format_id=999,
        duration=Time(1, 5),
    )
    request = make_backend_request(wrong_id, timeline_id, tmp_path / "wrong-id.mp4")
    with pytest.raises(ExportBackendError) as mismatch:
        export_with_pyav(request)
    assert mismatch.value.code is ExportBackendErrorCode.MEDIA_BINDING_ID_MISMATCH

    offline, timeline_id = make_backend_project(
        media_name="missing-export-source.mp4",
        duration=Time(1, 5),
    )
    request = make_backend_request(offline, timeline_id, tmp_path / "offline.mp4")
    with pytest.raises(ExportBackendError) as missing_file:
        export_with_pyav(request)
    assert missing_file.value.code is ExportBackendErrorCode.MEDIA_OFFLINE


def _confirm_missing_color(project: Project) -> None:
    name = "export_unspecified_hd_720p.mp4"
    facts = observe_video_color(MEDIA_ROOT / name, 0)
    assert facts.state.value == "missing"
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id="asset-selected",
            stream_id="video-selected",
            origin=ColorInterpretationOrigin.CONFIRMED,
            confirmed_fields=facts.missing_fields,
            source_size_bytes=facts.media_size_bytes,
            source_modified_time_ns=facts.media_modified_time_ns,
        )
    )


def test_v1_rejects_unspecified_hd_without_confirmation(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        media_name="export_unspecified_hd_720p.mp4",
        audio_index=None,
        duration=Time(2, 25),
    )
    request = make_backend_request(
        project,
        timeline_id,
        tmp_path / "v1-rejected.mp4",
        profile_family=STANDARD_H264_SDR_V1,
    )
    with pytest.raises(ExportBackendError) as rejected:
        export_with_pyav(request)
    assert rejected.value.code is (
        ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
    )
    assert not Path(request.target_path).exists()


def test_v2_unspecified_hd_records_the_documented_default_assumption(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        media_name="export_unspecified_hd_720p.mp4",
        audio_index=None,
        duration=Time(2, 25),
    )
    request = make_backend_request(
        project,
        timeline_id,
        tmp_path / "v2-assumed.mp4",
        profile_family=STANDARD_H264_SDR_V2,
    )
    receipt = export_with_pyav(request)

    assert Path(request.target_path).is_file()
    # The decision is recorded, never presented as a declared fact, and the
    # Project keeps no invented interpretation.
    assert project.color_interpretations == ()
    assert len(receipt.color_assumptions) == 1
    assumption = receipt.color_assumptions[0]
    assert assumption.code == "assumed_bt709_limited"
    assert assumption.assumed_fields == (
        "matrix",
        "primaries",
        "range",
        "transfer",
    )
    assert (assumption.asset_id, assumption.core_stream_id) == (
        "asset-selected",
        "video-selected",
    )
    assert receipt.validation.color_primaries == "bt709"
    assert receipt.validation.color_range == "limited"


def test_v2_explicit_confirmation_is_kept_out_of_the_assumption_report(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        media_name="export_unspecified_hd_720p.mp4",
        audio_index=None,
        duration=Time(2, 25),
    )
    _confirm_missing_color(project)
    confirmed = make_backend_request(
        project,
        timeline_id,
        tmp_path / "v2-confirmed.mp4",
        profile_family=STANDARD_H264_SDR_V2,
    )
    receipt = export_with_pyav(confirmed)
    assert Path(confirmed.target_path).is_file()
    assert receipt.color_assumptions == ()
    assert receipt.validation.color_primaries == "bt709"
    assert receipt.validation.color_range == "limited"


def test_regenerated_sync_fixture_is_explicit_bt709_limited_under_v1(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        media_name="av_sync_preview.mp4",
        audio_index=1,
        audio_format_id=2,
        audio_rate=48_000,
        duration=Time(1, 25),
    )
    request = make_backend_request(project, timeline_id, tmp_path / "sync-v1.mp4")

    receipt = export_with_pyav(request)

    assert receipt.spec.profile_revision == 1
    assert receipt.color_assumptions == ()
    assert receipt.validation.color_primaries == "bt709"
    assert receipt.validation.color_range == "limited"


def test_explicit_conflicting_color_is_not_treated_as_unspecified_or_published(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    project, timeline_id = make_backend_project(
        media_name="export_unspecified_hd_720p.mp4",
        audio_index=None,
        duration=Time(1, 25),
    )
    request = make_backend_request(
        project,
        timeline_id,
        tmp_path / "conflicting.mp4",
        profile_family=STANDARD_H264_SDR_V2,
    )
    conflict = SourceColorObservation(
        dynamic_range=SourceColorFieldState.CONFLICTING,
        primaries=SourceColorFieldState.CONFLICTING,
        transfer=SourceColorFieldState.CONFLICTING,
        matrix=SourceColorFieldState.CONFLICTING,
        range=SourceColorFieldState.CONFLICTING,
        sample_aspect_ratio_numerator=1,
        sample_aspect_ratio_denominator=1,
        width=1_280,
        height=720,
        bit_depth=8,
        chroma_subsampling=ExportChromaSubsampling.YUV420,
        pixel_format="yuv420p",
        raw_primaries=9,
        raw_transfer=16,
        raw_matrix=9,
        raw_range=2,
    )
    monkeypatch.setattr(implementation, "_source_color_observation", lambda *_: conflict)

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.SOURCE_COLOR_UNSUPPORTED
    assert not Path(request.target_path).exists()


def test_raw_ffmpeg_color_values_preserve_unspecified_target_and_conflict_states() -> None:
    import movix.export._pyav_backend as implementation

    frame = av.VideoFrame(1_280, 720, "yuv420p")
    stream = SimpleNamespace(sample_aspect_ratio=Fraction(1))
    frame.color_primaries = 2
    frame.color_trc = 1
    frame.colorspace = 9
    frame.color_range = 2

    observation = implementation._source_color_observation(frame, stream)

    assert observation.primaries is SourceColorFieldState.UNSPECIFIED
    assert observation.transfer is SourceColorFieldState.TARGET
    assert observation.dynamic_range is SourceColorFieldState.TARGET
    assert observation.matrix is SourceColorFieldState.CONFLICTING
    assert observation.range is SourceColorFieldState.TARGET
    assert observation.raw_range == 2
    assert observation.raw_primaries == 2
    assert observation.raw_matrix == 9
    assert observation.raw_range == 2


@pytest.mark.parametrize(
    "provider",
    (LIBX264_REFERENCE_V1, H264_MF_SOFTWARE_CANDIDATE_V1),
)
def test_v2_unspecified_hd_runs_shared_provider_output_contract(
    tmp_path: Path,
    provider,
) -> None:
    if provider is H264_MF_SOFTWARE_CANDIDATE_V1 and platform != "win32":
        pytest.skip("h264_mf is a Windows release candidate")
    project, timeline_id = make_backend_project(
        media_name="export_unspecified_hd_720p.mp4",
        audio_index=None,
        duration=Time(1, 25),
    )
    _confirm_missing_color(project)
    base = make_backend_request(
        project,
        timeline_id,
        tmp_path / "unused.mp4",
        profile_family=STANDARD_H264_SDR_V2,
    )
    spec = resolve_encoding_spec(base.plan, STANDARD_H264_SDR_V2, provider)
    target = tmp_path / f"{provider.provider_id.value}.mp4"
    request = replace(
        base,
        job_id=f"v2-{provider.provider_id.value}",
        spec=spec,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )

    receipt = run_on_export_worker_thread(lambda: export_with_pyav(request))

    assert receipt.spec.provider_revision == 1
    assert receipt.spec.profile_revision == 2
    assert receipt.color_assumptions == ()
    assert receipt.validation.video_codec == "h264"
    assert receipt.validation.color_primaries == "bt709"
    assert receipt.validation.color_range == "limited"


def test_existing_target_cancel_and_media_change_never_publish_partial_output(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    target = tmp_path / "existing.mp4"
    target.write_bytes(b"successful-old-output")
    request = make_backend_request(project, timeline_id, target)
    with pytest.raises(ExportBackendError) as exists:
        export_with_pyav(request, cancelled=lambda: True)
    assert exists.value.code is ExportBackendErrorCode.CANCELLED
    assert target.read_bytes() == b"successful-old-output"

    cancelled_target = tmp_path / "cancelled.mp4"
    request = make_backend_request(project, timeline_id, cancelled_target)
    with pytest.raises(ExportBackendError) as cancelled:
        export_with_pyav(request, cancelled=lambda: True)
    assert cancelled.value.code is ExportBackendErrorCode.CANCELLED
    assert not cancelled_target.exists()

    copied = tmp_path / "changing.mp4"
    copy2(MEDIA_ROOT / "export_bt709_multistream.mp4", copied)
    changing, timeline_id = make_backend_project(
        media_name=str(copied),
        duration=Time(1, 5),
    )
    output = tmp_path / "changed-output.mp4"
    request = make_backend_request(
        changing,
        timeline_id,
        output,
    )
    calls = 0

    def mutate_source() -> bool:
        nonlocal calls
        calls += 1
        if calls == 3:
            current = copied.stat().st_mtime_ns
            utime(copied, ns=(current + 1_000_000, current + 1_000_000))
        return False

    with pytest.raises(ExportBackendError) as changed:
        export_with_pyav(request, cancelled=mutate_source)
    assert changed.value.code is ExportBackendErrorCode.MEDIA_CHANGED
    assert not output.exists()
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


@pytest.mark.parametrize(
    "code",
    [ExportBackendErrorCode.DISK_FULL, ExportBackendErrorCode.PERMISSION_DENIED],
)
def test_structured_io_failure_cleans_temp_and_leaves_no_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    code: ExportBackendErrorCode,
) -> None:
    import movix.export._pyav_backend as implementation

    project, timeline_id = make_backend_project(duration=Time(1, 5))
    target = tmp_path / "io-failure.mp4"
    request = make_backend_request(project, timeline_id, target)

    def fail_write(*args: object, **kwargs: object) -> int:
        del args, kwargs
        raise ExportBackendError(code, "simulated I/O failure", ExportPhase.RENDER)

    monkeypatch.setattr(implementation, "_write_output", fail_write)
    with pytest.raises(ExportBackendError) as failure:
        export_with_pyav(request)

    assert failure.value.code is code
    assert not target.exists()
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


def test_new_target_publishes_only_complete_verified_output(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    target = tmp_path / "new-target.mp4"
    request = make_backend_request(project, timeline_id, target)

    receipt = export_with_pyav(request)

    assert target.stat().st_size == receipt.output_size_bytes
    assert receipt.validation.faststart
    assert not receipt.validation.fragmented
    assert receipt.publication is not None
    assert receipt.publication.target_preserved
    assert receipt.publication.temporary_cleaned


def test_output_validation_streams_decoded_video_and_audio_frames(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    frame_count = 20_000
    audio_frame_count = 20_000
    live = {"video": 0, "audio": 0}
    maximum = {"video": 0, "audio": 0}

    class TrackedFrame:
        def __init__(
            self,
            kind: str,
            pts: int,
            time_base: Fraction,
            *,
            samples: int = 0,
        ) -> None:
            self.kind = kind
            self.pts = pts
            self.time_base = time_base
            self.samples = samples
            self.format = SimpleNamespace(name="yuv420p")
            self.color_primaries = 1
            self.color_trc = 1
            self.colorspace = 1
            self.color_range = 1
            live[kind] += 1
            maximum[kind] = max(maximum[kind], live[kind])

        def __del__(self) -> None:
            live[self.kind] -= 1

    video_stream = SimpleNamespace(
        codec_context=SimpleNamespace(name="h264", width=1_920, height=1_080),
        sample_aspect_ratio=Fraction(1),
    )
    audio_stream = SimpleNamespace(
        codec_context=SimpleNamespace(
            name="aac",
            profile="LC",
            sample_rate=48_000,
            layout=SimpleNamespace(name="stereo"),
        )
    )

    class FakeContainer:
        format = SimpleNamespace(name="mp4")
        streams = SimpleNamespace(video=(video_stream,), audio=(audio_stream,))

        def decode(self, stream: object) -> object:
            if stream is video_stream:
                return (
                    TrackedFrame("video", index, Fraction(1, 25))
                    for index in range(frame_count)
                )
            return (
                TrackedFrame(
                    "audio",
                    index,
                    Fraction(1, 48_000),
                    samples=1,
                )
                for index in range(audio_frame_count)
            )

        def seek(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def close(self) -> None:
            pass

    container = FakeContainer()
    fake_av = SimpleNamespace(open=lambda *args, **kwargs: container)
    monkeypatch.setattr(implementation, "_load_pyav", lambda: fake_av)
    monkeypatch.setattr(
        implementation,
        "_top_level_mp4_atoms",
        lambda path: ("moov", "mdat"),
    )
    plan = SimpleNamespace(
        has_audio_stream=True,
        video_frame_count=frame_count,
        audio_frame_count=audio_frame_count,
    )
    spec = SimpleNamespace(
        width=1_920,
        height=1_080,
        video_time_base=Fraction(1, 25),
        faststart=True,
    )

    report = implementation._validate_output(
        tmp_path / "streaming.mp4",
        plan,
        spec,
        lambda: False,
    )

    assert report.decoded_video_frame_count == frame_count
    assert report.decoded_audio_sample_count == audio_frame_count
    assert maximum["video"] <= 2
    assert maximum["audio"] <= 2


def test_long_timeline_audio_descriptor_validation_keeps_constant_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    live = 0
    maximum = 0
    block_count = 100_000

    class TrackedDescriptor:
        def __init__(self, start_sample: int, sample_count: int) -> None:
            nonlocal live, maximum
            self.start_sample = start_sample
            self.sample_count = sample_count
            live += 1
            maximum = max(maximum, live)

        @property
        def end_sample(self) -> int:
            return self.start_sample + self.sample_count

        def __del__(self) -> None:
            nonlocal live
            live -= 1

    monkeypatch.setattr(implementation, "AudioBlockDescriptor", TrackedDescriptor)
    request = SimpleNamespace(
        execution_policy=SimpleNamespace(audio_block_frames=1),
        plan=SimpleNamespace(
            segments=(
                SimpleNamespace(
                    audio_output_window=SimpleNamespace(
                        start_frame=0,
                        end_frame=block_count,
                    ),
                    audio_contributions=(),
                ),
            ),
            audio_padding_window=None,
            audio_frame_count=block_count,
            audio_limiter=AudioLimiter(),
        ),
    )

    seen = 0
    for block in implementation._iter_audio_blocks(
        request,
        _stub_revalidation(),
        lambda: False,
    ):
        seen += 1
        del block

    assert seen == block_count
    assert maximum <= 2


def test_audio_contribution_projection_preserves_zero_and_single_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation
    from movix.media import AudioMixRequest, decode_and_mix_audio as real_mix

    project, timeline_id = make_backend_project(duration=Time(1, 25))
    request = make_backend_request(project, timeline_id, Path("unused.mp4"))
    segment = request.plan.segments[0]
    assert len(segment.audio_contributions) == 1

    monkeypatch.setattr(
        implementation,
        "_revalidate_target",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        implementation,
        "_approved_audio_observation",
        lambda *args, **kwargs: SimpleNamespace(
            first_presentation_time=Time.zero(),
            sample_rate=48_000,
        ),
    )

    captured: list[AudioMixRequest] = []

    def mix(mix_request, *, cancelled=None, mixer=None):
        del cancelled, mixer
        captured.append(mix_request)
        return real_mix(
            AudioMixRequest(
                timeline_range=mix_request.timeline_range,
                output_spec=mix_request.output_spec,
                contributions=(),
                block_target=mix_request.block_target,
            )
        )

    monkeypatch.setattr(implementation, "decode_and_mix_audio", mix)
    request = replace(
        request,
        execution_policy=ExecutionPolicy(
            audio_block_frames=request.plan.audio_frame_count,
        ),
    )

    blocks = tuple(
        implementation._iter_audio_blocks(
            request,
            _stub_revalidation(),
            lambda: False,
        )
    )

    assert len(captured) == 1
    assert len(captured[0].contributions) == 1
    assert all(set(block.payload) <= {0} for block in blocks)

    silence_segment = replace(segment, audio_contributions=())
    silence_request = replace(
        request,
        plan=replace(request.plan, segments=(silence_segment,)),
    )
    captured.clear()
    silence_blocks = tuple(
        implementation._iter_audio_blocks(
            silence_request,
            _stub_revalidation(),
            lambda: False,
        )
    )
    assert len(captured) == 1
    assert captured[0].contributions == ()
    assert all(set(block.payload) <= {0} for block in silence_blocks)


def test_zero_audio_contribution_emits_existing_silence() -> None:
    import movix.export._pyav_backend as implementation

    block_count = 4
    request = SimpleNamespace(
        execution_policy=SimpleNamespace(audio_block_frames=2),
        plan=SimpleNamespace(
            segments=(
                SimpleNamespace(
                    audio_output_window=SimpleNamespace(
                        start_frame=0,
                        end_frame=block_count,
                    ),
                    audio_contributions=(),
                ),
            ),
            audio_padding_window=None,
            audio_frame_count=block_count,
            audio_limiter=AudioLimiter(),
        ),
    )

    blocks = tuple(
        implementation._iter_audio_blocks(
            request,
            _stub_revalidation(),
            lambda: False,
        )
    )

    assert len(blocks) == 2
    assert all(set(block.payload) <= {0} for block in blocks)


def test_multiple_export_audio_contributions_share_one_ordered_mix_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation
    from movix.media import AudioMixRequest, decode_and_mix_audio as real_mix

    captured: list[AudioMixRequest] = []

    def mix(mix_request, *, cancelled=None, mixer=None):
        del cancelled, mixer
        captured.append(mix_request)
        return real_mix(
            AudioMixRequest(
                timeline_range=mix_request.timeline_range,
                output_spec=mix_request.output_spec,
                contributions=(),
                block_target=mix_request.block_target,
            )
        )

    monkeypatch.setattr(implementation, "_revalidate_target", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        implementation,
        "_approved_audio_observation",
        lambda *args, **kwargs: SimpleNamespace(
            first_presentation_time=Time.zero(),
            sample_rate=48_000,
        ),
    )
    monkeypatch.setattr(implementation, "decode_and_mix_audio", mix)

    project, timeline_id = make_backend_project(duration=Time(1, 25))
    base = make_backend_request(project, timeline_id, Path("unused.mp4"))
    segment = base.plan.segments[0]
    audio = segment.audio_contributions[0]
    multi_segment = replace(segment, audio_contributions=(audio, audio))
    request = replace(
        base,
        plan=replace(base.plan, segments=(multi_segment,)),
        execution_policy=ExecutionPolicy(
            audio_block_frames=base.plan.audio_frame_count,
        ),
    )

    blocks = tuple(
        implementation._iter_audio_blocks(
            request,
            _stub_revalidation(),
            lambda: False,
        )
    )

    assert len(captured) == 1
    assert len(captured[0].contributions) == 2
    assert all(set(block.payload) <= {0} for block in blocks)


def _stub_revalidation() -> SimpleNamespace:
    """Stand-in for the render-scoped source revalidation guard.

    These tests exercise the audio block projection with no real media, so the
    guard is never asked to prove anything.
    """

    return SimpleNamespace(
        check=lambda *args, **kwargs: None,
        baseline=lambda target: None,
    )


def _audio_mix_project() -> Project:
    project = Project.create(
        name="Audio Mix",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="audio-mix-project",
        sequence_id="audio-mix-sequence",
        timeline_id="audio-mix-timeline",
    )

    def target(name: str) -> LocalSemanticMediaTarget:
        return local_media_target(str((MEDIA_ROOT / name).resolve()))

    project.add_asset(
        asset_id="tone-asset",
        name="Tone bursts",
        semantic_media_target=target("av_sync_preview.mp4"),
        streams=(
            AudioStream(
                id="tone-audio",
                duration=Time.seconds(32),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    project.add_asset(
        asset_id="multi-asset",
        name="Continuous tone",
        semantic_media_target=target("av_multistream.mp4"),
        streams=(
            AudioStream(
                id="multi-audio",
                duration=Time(20_448, 48_000),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="a1", name="A1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="a2", name="A2", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id="a1",
        asset_id="tone-asset",
        stream_id="tone-audio",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time(11, 10)),
        clip_id="clip-tone",
    )
    insert_media_clip(
        editor,
        project,
        track_id="a2",
        asset_id="multi-asset",
        stream_id="multi-audio",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time(20_448, 48_000)),
        clip_id="clip-multi",
    )
    return project


def _decode_mix_envelope(path: Path, *, seconds: float = 1.3) -> list[float]:
    samples = array("f")
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=48_000)
        for decoded in container.decode(stream):
            for frame in resampler.resample(decoded):
                block = array("f")
                block.frombytes(bytes(frame.planes[0])[: frame.samples * 4])
                samples.extend(block)
        for frame in resampler.resample(None):
            block = array("f")
            block.frombytes(bytes(frame.planes[0])[: frame.samples * 4])
            samples.extend(block)
    step = 480
    limit = int(seconds * 48_000)
    envelope = []
    for start in range(0, min(limit, len(samples)), step):
        window = samples[start : start + step]
        if not window:
            envelope.append(0.0)
            continue
        envelope.append(
            (sum(value * value for value in window) / len(window)) ** 0.5
        )
    return envelope


def test_real_two_source_export_contains_both_contributions_with_timing(
    tmp_path: Path,
) -> None:
    project = _audio_mix_project()
    target = tmp_path / "audio-mix.mp4"
    request = make_backend_request(project, project.timeline.id, target)

    assert [len(segment.audio_contributions) for segment in request.plan.segments] == [
        2,
        1,
    ]

    receipt = export_with_pyav(request)

    assert receipt.validation.audio_codec == "aac"
    assert receipt.validation.audio_tail_error_samples <= 1_024
    assert (
        receipt.validation.decoded_audio_sample_count
        >= receipt.validation.expected_audio_sample_count
    )

    envelope = _decode_mix_envelope(target)

    def mean_rms(start: float, end: float) -> float:
        window = envelope[int(start * 100) : int(end * 100)]
        assert window
        return sum(window) / len(window)

    both = mean_rms(0.0, 0.04)
    multi_only = mean_rms(0.2, 0.4)
    tone_only = mean_rms(1.0, 1.04)
    silence = mean_rms(0.5, 0.9)
    tail = mean_rms(1.1, 1.2)

    assert both > 0.2
    assert multi_only > 0.1
    assert tone_only > 0.1
    assert both > multi_only
    assert silence < 0.01
    assert tail < 0.01


def test_multiple_export_audio_contributions_reach_capability_and_mix_shared_dsp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation
    from movix.media import (
        AudioOutputSpec,
        AudioSampleFormat,
        PyAVAudioDecodeRequest,
        decode_audio_with_pyav,
        mix_pcm_payloads,
    )

    project, timeline_id = make_backend_project(duration=Time(1, 25))
    base = make_backend_request(project, timeline_id, tmp_path / "multi.mp4")
    segment = base.plan.segments[0]
    audio = segment.audio_contributions[0]
    multi_segment = replace(
        segment,
        audio_contributions=(audio, audio),
    )
    request = replace(
        base,
        plan=replace(base.plan, segments=(multi_segment,)),
    )
    recorded: list[tuple[bytes, bytes]] = []
    real_mix = implementation.decode_and_mix_audio

    def recording(mix_request, *, cancelled=None, mixer=None):
        chunk = real_mix(mix_request, cancelled=cancelled, mixer=mixer)
        assert len(mix_request.contributions) == 2
        contribution = mix_request.contributions[0]
        single = decode_audio_with_pyav(
            PyAVAudioDecodeRequest(
                media_path=contribution.media_path,
                timeline_range=mix_request.timeline_range,
                source_range=contribution.source_range,
                binding=contribution.binding,
                physical_first_presentation_time=(
                    contribution.physical_first_presentation_time
                ),
                source_sample_rate=contribution.source_sample_rate,
                output_spec=AudioOutputSpec(
                    mix_request.output_spec.sample_rate,
                    2,
                    AudioSampleFormat.FLOAT32,
                ),
                block_target=mix_request.block_target,
            )
        )
        single_payload = b"".join(block.payload for block in single.blocks)
        expected = mix_pcm_payloads(
            (single_payload, single_payload),
            frame_count=chunk.frame_count,
            output_spec=mix_request.output_spec,
        )
        recorded.append((expected, chunk.payload))
        return chunk

    monkeypatch.setattr(implementation, "decode_and_mix_audio", recording)

    receipt = export_with_pyav(request)

    assert Path(receipt.target_path).exists()
    assert recorded
    assert all(expected == actual for expected, actual in recorded)


@pytest.mark.parametrize("phase", tuple(ExportPhase))
def test_cancel_at_every_backend_phase_is_public_and_preserves_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    phase: ExportPhase,
) -> None:
    import movix.export._pyav_backend as implementation

    project, timeline_id = make_backend_project(duration=Time(1, 25))
    target = tmp_path / f"cancel-{phase.value}.mp4"
    request = make_backend_request(
        project,
        timeline_id,
        target,
    )
    original_check_cancelled = implementation._check_cancelled
    active_phase: ExportPhase | None = None

    def track_phase(
        cancelled: Callable[[], bool],
        current_phase: ExportPhase,
    ) -> None:
        nonlocal active_phase
        active_phase = current_phase
        original_check_cancelled(cancelled, current_phase)

    monkeypatch.setattr(implementation, "_check_cancelled", track_phase)

    with pytest.raises(ExportBackendError) as cancelled:
        export_with_pyav(request, cancelled=lambda: active_phase is phase)

    assert cancelled.value.code is ExportBackendErrorCode.CANCELLED
    assert cancelled.value.phase is phase
    assert not target.exists()
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


@pytest.mark.parametrize(
    ("helper_name", "code", "phase"),
    [
        (
            "_validate_output",
            ExportBackendErrorCode.OUTPUT_VALIDATION_FAILED,
            ExportPhase.VERIFY,
        ),
        (
            "publish_target",
            ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
            ExportPhase.PUBLISH,
        ),
    ],
)
def test_verify_or_publish_failure_leaves_no_target_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    helper_name: str,
    code: ExportBackendErrorCode,
    phase: ExportPhase,
) -> None:
    import movix.export._pyav_backend as implementation

    project, timeline_id = make_backend_project(duration=Time(1, 25))
    target = tmp_path / f"failure-{phase.value}.mp4"
    request = make_backend_request(
        project,
        timeline_id,
        target,
    )

    def fail(*args: object, **kwargs: object) -> None:
        del args, kwargs
        raise ExportBackendError(code, "simulated staged failure", phase)

    monkeypatch.setattr(implementation, helper_name, fail)

    with pytest.raises(ExportBackendError) as failure:
        export_with_pyav(request)

    assert failure.value.code is code
    assert failure.value.phase is phase
    assert not target.exists()
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    assert failure.value.publication is not None
    assert failure.value.publication.target_preserved
    assert failure.value.publication.temporary_cleaned


def test_receipt_is_prepared_before_atomic_publish_and_no_io_follows_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    project, timeline_id = make_backend_project(duration=Time(1, 25))
    target = tmp_path / "prebuilt-receipt.mp4"
    request = make_backend_request(project, timeline_id, target)
    original_publish = implementation.publish_target
    original_stat = Path.stat
    original_open = Path.open
    committed = False

    def publish(*args: object, **kwargs: object) -> object:
        nonlocal committed
        result = original_publish(*args, **kwargs)
        committed = True
        return result

    def guarded_stat(path: Path, *args: object, **kwargs: object) -> object:
        if committed:
            raise AssertionError("filesystem stat occurred after atomic publish")
        return original_stat(path, *args, **kwargs)

    def guarded_open(path: Path, *args: object, **kwargs: object) -> object:
        if committed:
            raise AssertionError("filesystem open occurred after atomic publish")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(implementation, "publish_target", publish)
    monkeypatch.setattr(Path, "stat", guarded_stat)
    monkeypatch.setattr(Path, "open", guarded_open)

    receipt = export_with_pyav(request)
    committed = False
    payload = target.read_bytes()

    assert payload
    assert receipt.output_size_bytes == len(payload)
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


def test_fractional_audio_phase_and_adjacent_segments_keep_absolute_grid(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        edit_rate=FrameRate(30),
        source_rate=FrameRate(25),
        duration=Time(2, 5),
        source_start=Time(1, 1_000),
    )
    editor = project.edit_timeline(timeline_id)
    insert_linked_av_composite(
        editor,
        project,
        track_id="v1",
        clip_id="video-right",
        asset_id="asset-selected",
        video_stream_id="video-selected",
        audio_stream_id="audio-selected",
        at=Time(2, 5),
        source_range=TimeRange(Time(1001, 1000), Time(2, 5)),
        video_conform=ConformPolicy.NEAREST_FRAME,
    )
    request = make_backend_request(project, timeline_id, tmp_path / "phase.mp4")

    receipt = export_with_pyav(request)

    assert receipt.validation.expected_audio_sample_count == 38_400
    assert receipt.validation.decoded_video_frame_count == 24
    assert 0 <= receipt.validation.audio_tail_error_samples <= 1_024


@pytest.mark.skipif(platform != "win32", reason="h264_mf is a Windows release candidate")
@pytest.mark.parametrize(
    ("preset_id", "rate"),
    [
        (ExportPresetId.LANDSCAPE_1080P_V0_1, FrameRate(25)),
        (ExportPresetId.PORTRAIT_1080P_V0_1, FrameRate(30_000, 1_001)),
    ],
)
def test_h264_mf_software_candidate_runs_shared_output_contract(
    tmp_path: Path,
    preset_id: ExportPresetId,
    rate: FrameRate,
) -> None:
    project, timeline_id = make_backend_project(
        edit_rate=rate,
        source_rate=FrameRate(25),
        duration=Time.frames(10, rate),
    )
    base = make_backend_request(
        project,
        timeline_id,
        tmp_path / "unused.mp4",
        preset_id=preset_id,
    )
    spec = resolve_encoding_spec(
        base.plan,
        STANDARD_H264_SDR_V1,
        H264_MF_SOFTWARE_CANDIDATE_V1,
    )
    target = tmp_path / "h264-mf.mp4"
    request = ExportBackendRequest(
        job_id="h264-mf-software",
        plan=base.plan,
        spec=spec,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )

    receipt = run_on_export_worker_thread(lambda: export_with_pyav(request))

    assert receipt.spec.hardware_encoding is False
    assert receipt.validation.video_codec == "h264"
    assert receipt.validation.audio_codec == "aac"
    assert receipt.validation.color_primaries == "bt709"
    assert receipt.validation.first_video_pts == 0
    assert receipt.validation.faststart


_COINIT_MULTITHREADED = 0x0
_COINIT_APARTMENTTHREADED = 0x2


def _thread_accepts_multithreaded_apartment() -> bool:
    """True when this thread can still be initialized as one MTA."""

    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoInitializeEx.restype = ctypes.c_long
    result = ole32.CoInitializeEx(None, _COINIT_MULTITHREADED)
    if result >= 0:
        ole32.CoUninitialize()
    return result >= 0


@contextmanager
def _single_threaded_apartment() -> Iterator[None]:
    """Hold the calling thread in an STA for the duration of the block."""

    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None
    result = ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED)
    if result < 0:
        raise RuntimeError(
            "CoInitializeEx(APARTMENTTHREADED) failed: "
            f"0x{result & 0xFFFFFFFF:08x}"
        )
    try:
        yield
    finally:
        ole32.CoUninitialize()


@pytest.mark.skipif(
    platform != "win32",
    reason="h264_mf is a Windows release candidate",
)
def test_h264_mf_opens_on_the_export_worker_boundary_not_on_an_sta_thread(
    tmp_path: Path,
) -> None:
    """Pin the apartment requirement of the explicit Media Foundation provider.

    Media Foundation cannot prepare the `h264_mf` encoder on a thread that is a
    single-threaded apartment, and Qt Multimedia audio converts the thread that
    starts it into an STA for the rest of the process.  The product therefore
    never encodes on the GUI thread: `ExportCoordinator` submits every job to
    its own `ThreadPoolExecutor`, whose fresh thread can host the MTA the
    provider needs.  This test holds a deliberate STA and asserts both halves,
    so the dependency stays visible instead of depending on suite order or on
    when unrelated Qt objects happen to be garbage collected.
    """

    project, timeline_id = make_backend_project(
        media_name="export_unspecified_hd_720p.mp4",
        audio_index=None,
        duration=Time(1, 25),
    )
    _confirm_missing_color(project)
    base = make_backend_request(
        project,
        timeline_id,
        tmp_path / "unused.mp4",
        profile_family=STANDARD_H264_SDR_V2,
    )
    spec = resolve_encoding_spec(
        base.plan,
        STANDARD_H264_SDR_V2,
        H264_MF_SOFTWARE_CANDIDATE_V1,
    )
    target = tmp_path / "h264-mf-sta.mp4"
    request = replace(
        base,
        job_id="v2-ffmpeg.h264_mf-sta",
        spec=spec,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )
    main_thread_was_mta = _thread_accepts_multithreaded_apartment()

    with _single_threaded_apartment():
        assert _thread_accepts_multithreaded_apartment() is False
        report = inspect_pyav_capability(spec)
        prepared = [
            issue for issue in report.issues if issue.field == "prepared_session"
        ]
        assert report.supported is False
        assert prepared, report.issues
        assert prepared[0].code == "context_open_failed"
        assert any("h264_mf" in text for text in report.diagnostics)

        receipt = run_on_export_worker_thread(lambda: export_with_pyav(request))

    assert receipt.validation.video_codec == "h264"
    assert receipt.validation.color_primaries == "bt709"
    assert receipt.validation.color_range == "limited"
    assert Path(request.target_path).is_file()
    if main_thread_was_mta:
        # The test owns its STA and must hand the thread back unchanged.
        assert _thread_accepts_multithreaded_apartment() is True


def _center_rgb(frame: object) -> tuple[int, int, int]:
    rgb = frame.reformat(format="rgb24")
    raw = bytes(rgb.planes[0])
    offset = (rgb.height // 2) * rgb.planes[0].line_size + (rgb.width // 2) * 3
    return tuple(raw[offset : offset + 3])  # type: ignore[return-value]


def _mean_luma(frame: object) -> float:
    yuv = frame.reformat(format="yuv420p")
    plane = yuv.planes[0]
    raw = bytes(plane)
    values = [
        value
        for row in range(yuv.height)
        for value in raw[row * plane.line_size : row * plane.line_size + yuv.width]
    ]
    return sum(values) / len(values)


def _gap_and_marker_levels(path: Path) -> tuple[float, float]:
    samples = array("h")
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=48_000)
        for decoded in container.decode(stream):
            for frame in resampler.resample(decoded):
                payload = bytes(frame.planes[0])[: frame.samples * 4]
                block = array("h")
                block.frombytes(payload)
                samples.extend(block)
        for frame in resampler.resample(None):
            payload = bytes(frame.planes[0])[: frame.samples * 4]
            block = array("h")
            block.frombytes(payload)
            samples.extend(block)

    def level(start: float, end: float) -> float:
        first = int(start * 48_000) * 2
        last = int(end * 48_000) * 2
        values = samples[first:last]
        return sum(abs(value) for value in values) / len(values)

    return level(0.45, 0.55), level(0.605, 0.635)


def _anamorphic_request(
    tmp_path: Path,
    *,
    rotation: int,
    canvas: ProgramCanvas,
    preset_id: ExportPresetId,
) -> tuple[ExportBackendRequest, Path]:
    project, timeline_id = make_backend_project(
        media_name="preview_anamorphic_2to1.mp4",
        video_index=0,
        video_format_id=1,
        audio_index=None,
        transform=VideoDisplayTransform(rotation_degrees_cw=rotation),
        canvas=canvas,
        duration=Time(1, 5),
    )
    target = tmp_path / f"anamorphic_rot{rotation}.mp4"
    return (
        make_backend_request(project, timeline_id, target, preset_id=preset_id),
        target,
    )


def _decode_export_frame(path: Path) -> tuple[object, object]:
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        sar = stream.sample_aspect_ratio
        image = next(container.decode(video=0)).to_image()
    return sar, image


def _rgb(image: object, x: int, y: int) -> tuple[int, int, int]:
    pixel = image.getpixel((x, y))  # type: ignore[attr-defined]
    return (int(pixel[0]), int(pixel[1]), int(pixel[2]))


def _is_black(value: tuple[int, int, int]) -> bool:
    return max(value) <= 24


def _is_dominant(value: tuple[int, int, int], channel: int) -> bool:
    return value[channel] >= 160 and value[channel] == max(value)


def _content_bbox(frame: object) -> tuple[int, int, int, int] | None:
    """Bounding box of the non-black (program content) region."""

    image = frame.to_image()  # type: ignore[attr-defined]
    mask = image.convert("L").point(lambda value: 255 if value > 24 else 0)
    return mask.getbbox()


def test_anamorphic_source_par_fits_and_letterboxes_in_square_output(
    tmp_path: Path,
) -> None:
    request, target = _anamorphic_request(
        tmp_path,
        rotation=0,
        canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        preset_id=ExportPresetId.LANDSCAPE_1080P_V0_1,
    )
    export_with_pyav(request)

    sar, image = _decode_export_frame(target)
    assert sar is None or Fraction(sar) == 1
    assert image.width == 1_920 and image.height == 1_080  # type: ignore[attr-defined]
    # Default original-size centred composition: a 2:1 160x96 source has a
    # 320x96 display extent centered at (800, 492)-(1120, 588); the canvas
    # outside it stays black (no upscaling).
    assert _is_black(_rgb(image, 960, 0))
    assert _is_black(_rgb(image, 960, 1_079))
    assert _is_black(_rgb(image, 100, 540))
    assert _is_black(_rgb(image, 1_820, 540))
    assert _is_dominant(_rgb(image, 830, 540), 0)
    assert _is_dominant(_rgb(image, 960, 540), 1)
    assert _is_dominant(_rgb(image, 1_090, 540), 2)


def test_anamorphic_source_par_moves_to_display_height_after_quarter_turn(
    tmp_path: Path,
) -> None:
    request, target = _anamorphic_request(
        tmp_path,
        rotation=90,
        canvas=ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
        preset_id=ExportPresetId.PORTRAIT_1080P_V0_1,
    )
    export_with_pyav(request)

    sar, image = _decode_export_frame(target)
    assert sar is None or Fraction(sar) == 1
    assert image.width == 1_080 and image.height == 1_920  # type: ignore[attr-defined]
    # A quarter turn swaps the raster and moves the 2:1 source PAR onto the
    # display height: the default 96x160 display extent is centered at
    # (492, 880)-(588, 1040) with no upscaling.
    assert _is_black(_rgb(image, 0, 960))
    assert _is_black(_rgb(image, 1_079, 960))
    # Clockwise rotation sends the source left band (red) to the output top.
    assert _is_dominant(_rgb(image, 540, 900), 0)
    assert _is_dominant(_rgb(image, 540, 960), 1)
    assert _is_dominant(_rgb(image, 540, 1_020), 2)


def test_anamorphic_source_par_quarter_turn_other_direction(tmp_path: Path) -> None:
    request, target = _anamorphic_request(
        tmp_path,
        rotation=270,
        canvas=ProgramCanvas(1_080, 1_920, Fraction(1, 1)),
        preset_id=ExportPresetId.PORTRAIT_1080P_V0_1,
    )
    export_with_pyav(request)

    sar, image = _decode_export_frame(target)
    assert sar is None or Fraction(sar) == 1
    assert image.width == 1_080 and image.height == 1_920  # type: ignore[attr-defined]
    assert _is_black(_rgb(image, 0, 960))
    assert _is_black(_rgb(image, 1_079, 960))
    # Counter-clockwise rotation sends the source left band (red) to the bottom.
    assert _is_dominant(_rgb(image, 540, 1_020), 0)
    assert _is_dominant(_rgb(image, 540, 960), 1)
    assert _is_dominant(_rgb(image, 540, 900), 2)
