"""Export consumes provisional media by proving the ranges it really reads.

A ``FULL_SCAN_PENDING`` Asset never blocks Export admission: the quick index
plus the persisted Stream facts are enough to build the plan, and the single
PyAV backend proves every consumed source interval from real presentation time.
The evidence that must not be required is a whole-file cadence scan; the
evidence that must still be produced is the actual decoded output.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from threading import Event

import av
import pytest

import movix.export._pyav_backend as pyav_backend
from movix.core import (
    Asset,
    FrameRate,
    MediaValidationFailure,
    MediaValidationRecord,
    Time,
    VideoFrameRateMode,
    create_project_semantic_snapshot,
)
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportBackendRequest,
    ExportPhase,
    ExportPresetId,
    LIBX264_REFERENCE_V1,
    STANDARD_H264_SDR_V1,
    build_export_plan,
    evaluate_export_program_preflight,
    export_with_pyav,
    observe_local_file,
    resolve_encoding_spec,
    resolve_export_video_frame,
)
from movix.media import (
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationBatchRequest,
    MediaObservationOwner,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
    local_media_target,
)
from movix.preflight import ProgramPreflightBlocked
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)

from .backend_support import MEDIA_ROOT, make_backend_project


def _pending() -> MediaValidationRecord:
    return MediaValidationRecord.pending(FrameRate(25))


def _provisional_project(
    *,
    media_name: str = "export_bt709_multistream.mp4",
    duration: Time = Time.seconds(1),
    source_start: Time = Time.zero(),
    edit_rate: FrameRate = FrameRate(25),
    audio_index: int | None = 2,
    validation: MediaValidationRecord | None = None,
    speed: Fraction = Fraction(1),
    media_path: Path | None = None,
):
    project, timeline_id = make_backend_project(
        media_name=media_name,
        edit_rate=edit_rate,
        source_rate=None,
        source_mode=VideoFrameRateMode.UNKNOWN,
        audio_index=audio_index,
        duration=duration,
        source_start=source_start,
        validation=_pending() if validation is None else validation,
        speed=speed,
    )
    if media_path is None:
        return project, timeline_id
    asset = project.get_asset("asset-selected")
    project._replace_asset(
        asset_id=asset.id,
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=local_media_target(str(media_path.resolve())),
            streams=asset.streams,
            expected_media_baseline=asset.expected_media_baseline,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            validation=asset.validation,
        ),
    )
    return project, timeline_id


def _truncated_fixture(tmp_path: Path, name: str) -> Path:
    """Copy half of an existing fixture: header duration survives, tail is gone."""

    media = tmp_path / name
    data = (MEDIA_ROOT / "export_bt709_multistream.mp4").read_bytes()
    media.write_bytes(data[: len(data) // 2])
    return media


def _scope(project, prefix: str) -> MediaObservationScope:
    return MediaObservationScope(
        f"{prefix}-tab",
        f"{prefix}-session",
        f"{prefix}-runtime",
        0,
        project.id,
        0,
        f"{prefix}-source",
        0,
    )


def _quick_batch(project, scope: MediaObservationScope, *, asset_id: str):
    """Observe the referenced Asset with the quick index only."""

    asset = project.get_asset(asset_id)
    target = asset.semantic_media_target
    request = MediaObservationRequest(
        asset_id,
        target,
        MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        scope,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    deliveries = []
    completed = Event()

    def receive(batch) -> None:
        deliveries.append(batch)
        completed.set()

    owner = MediaObservationOwner(max_workers=1)
    try:
        owner.subscribe_batch(
            MediaObservationBatchRequest((request,)),
            receive,
        )
        assert completed.wait(60)
    finally:
        owner.close()
    assert len(deliveries) == 1
    return deliveries[0]


def _admission(
    project,
    scope: MediaObservationScope,
    *,
    asset_id: str,
    request_id: str,
):
    batch = _quick_batch(project, scope, asset_id=asset_id)
    return evaluate_export_program_preflight(
        project,
        session_id=scope.session_id,
        project_revision=0,
        tab_id=scope.tab_id,
        runtime_id=scope.runtime_id,
        runtime_generation=0,
        source_context_id=scope.source_context_id,
        source_context_revision=0,
        request_id=request_id,
        batch=batch,
    )


def _program(project, timeline_id: str):
    result = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session-provisional",
            project.id,
            project.sequence.id,
            timeline_id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _request_from_program(program, target: Path) -> ExportBackendRequest:
    plan = build_export_plan(program, ExportPresetId.LANDSCAPE_1080P_V0_1)
    spec = resolve_encoding_spec(plan, STANDARD_H264_SDR_V1, LIBX264_REFERENCE_V1)
    return ExportBackendRequest(
        job_id="job-provisional",
        plan=plan,
        spec=spec,
        target_path=str(target),
        target_observation=observe_local_file(target),
    )


def _output_frames(path: Path) -> tuple[object, ...]:
    with av.open(str(path)) as container:
        return tuple(container.decode(container.streams.video[0]))


def _center_rgb(frame) -> tuple[int, int, int]:
    plane = frame.to_ndarray(format="rgb24")
    height, width, _ = plane.shape
    pixel = plane[height // 2, width // 2]
    return int(pixel[0]), int(pixel[1]), int(pixel[2])


def test_provisional_asset_is_admitted_and_exports_real_frames(
    tmp_path: Path,
) -> None:
    project, _timeline_id = _provisional_project()
    scope = _scope(project, "provisional-export")
    before = create_project_semantic_snapshot(project)

    admission = _admission(
        project,
        scope,
        asset_id="asset-selected",
        request_id="provisional-export-request",
    )
    assert admission.program is not None

    target = tmp_path / "provisional.mp4"
    request = _request_from_program(admission.program, target)
    layer = request.plan.segments[0].video_layers[0]
    assert layer.frame_rate is None
    assert layer.frame_rate_mode is VideoFrameRateMode.UNKNOWN
    # The provisional source time is kept exactly; no frame index is invented.
    first_target = resolve_export_video_frame(request.plan, 0)
    assert first_target.layer_targets[0].source_frame is None

    receipt = export_with_pyav(request)

    assert receipt.validation.decoded_video_frame_count == (
        request.plan.video_frame_count
    )
    frames = _output_frames(Path(receipt.target_path))
    assert len(frames) == request.plan.video_frame_count
    assert _center_rgb(frames[0]) != (0, 0, 0)
    # Neither export admission nor rendering may rewrite the media evidence.
    assert create_project_semantic_snapshot(project) == before
    asset = project.get_asset("asset-selected")
    assert asset.validation.is_full_scan_ready is False
    assert asset.streams[0].frame_rate is None


def test_vfr_provisional_source_holds_frames_instead_of_missing_them(
    tmp_path: Path,
) -> None:
    """Legal VFR intervals are zero-order holds, never fake missing frames."""

    project, timeline_id = _provisional_project(
        media_name="export_bt709_vfr.mp4",
        duration=Time.seconds(1),
        audio_index=None,
        edit_rate=FrameRate(25),
    )
    request = _request_from_program(
        _program(project, timeline_id),
        tmp_path / "vfr.mp4",
    )
    receipt = export_with_pyav(request)
    frames = _output_frames(Path(receipt.target_path))
    assert len(frames) == request.plan.video_frame_count
    # The fixture's PTS 0,.04,.08,.16... repeat on the 25 fps output grid; a
    # "missing frame" error would have aborted the job instead.
    repeats = sum(
        1
        for left, right in zip(frames, frames[1:])
        if sum(
            abs(a - b)
            for a, b in zip(_center_rgb(left), _center_rgb(right))
        )
        < 8
    )
    assert repeats > 0


def test_consumed_range_that_runs_past_the_source_end_fails_typed(
    tmp_path: Path,
) -> None:
    media = _truncated_fixture(tmp_path, "truncated.mp4")
    project, timeline_id = _provisional_project(
        duration=Time.seconds(4),
        audio_index=None,
        media_path=media,
    )
    target = tmp_path / "truncated-out.mp4"
    request = _request_from_program(
        _program(project, timeline_id),
        target,
    )

    with pytest.raises(ExportBackendError) as error:
        export_with_pyav(request)

    assert error.value.code is ExportBackendErrorCode.SOURCE_EOF_EARLY
    assert error.value.phase is ExportPhase.RENDER
    assert not target.exists()
    assert tuple(tmp_path.glob("*.tmp.mp4")) == ()
    assert error.value.publication is not None


def test_damage_outside_the_consumed_range_does_not_block_export(
    tmp_path: Path,
) -> None:
    media = _truncated_fixture(tmp_path, "truncated-short-clip.mp4")
    project, timeline_id = _provisional_project(
        duration=Time.seconds(1),
        audio_index=None,
        media_path=media,
    )
    target = tmp_path / "independent-range.mp4"
    request = _request_from_program(
        _program(project, timeline_id),
        target,
    )

    receipt = export_with_pyav(request)

    assert target.exists()
    assert receipt.validation.decoded_video_frame_count == (
        request.plan.video_frame_count
    )


def test_provisional_audio_renders_real_samples(
    tmp_path: Path,
) -> None:
    project, timeline_id = _provisional_project(
        duration=Time.seconds(1),
        audio_index=2,
    )
    request = _request_from_program(
        _program(project, timeline_id),
        tmp_path / "audio.mp4",
    )
    assert request.plan.has_audio_stream

    receipt = export_with_pyav(request)

    assert receipt.validation.audio_codec == "aac"
    assert receipt.validation.expected_audio_sample_count > 0
    with av.open(receipt.target_path) as container:
        audio_frames = sum(1 for _ in container.decode(audio=0))
    assert audio_frames > 0


def test_provisional_clip_still_refuses_a_speed_change() -> None:
    """Only Export's evidence gate changed; Core's speed rule did not."""

    from movix.core import CoreError

    project, timeline_id = _provisional_project()
    with pytest.raises(CoreError):
        project.edit_timeline(timeline_id).set_clip_speed(
            "video-left",
            Fraction(2),
        )


def test_export_rejects_failed_media_that_cannot_be_consumed() -> None:
    """The durable failure token, not the state alone, decides the gate."""

    for failure in (
        MediaValidationFailure.BINDING_MISMATCH,
        MediaValidationFailure.MEDIA_OPEN_FAILED,
    ):
        project, _timeline_id = _provisional_project(
            validation=MediaValidationRecord.failed(failure),
        )
        scope = _scope(project, "provisional-failed")
        admission = _admission(
            project,
            scope,
            asset_id="asset-selected",
            request_id="provisional-failed-request",
        )
        assert isinstance(admission.result, ProgramPreflightBlocked)


class _FakeFrame:
    def __init__(
        self,
        pts: int,
        duration: int | None,
        *,
        width: int = 160,
        height: int = 96,
        pixel_format: str = "yuv420p",
        primaries: int = 1,
    ) -> None:
        self.pts = pts
        self.duration = duration
        self.time_base = Fraction(1, 16000)
        self.width = width
        self.height = height
        self.format = type("Format", (), {"name": pixel_format})()
        self.color_primaries = primaries
        self.color_trc = 1
        self.colorspace = 1
        self.color_range = 1


def _real_frame(
    *,
    pts: int = 0,
    duration: int | None = None,
    time_base: Fraction = Fraction(1, 1_000),
) -> object:
    """A real PyAV frame; ``duration`` stays at PyAV's default when omitted.

    PyAV initializes ``VideoFrame.duration`` to ``0`` (not ``None``) when the
    decoder provides no per-frame duration, so ``duration=None`` here and the
    default are the same physical state.
    """

    frame = av.VideoFrame(32, 32, "yuv420p")
    frame.pts = pts
    frame.time_base = time_base
    if duration is not None:
        frame.duration = duration
    return frame


def _bare_session(*, physical_end: Fraction | None) -> object:
    session = object.__new__(pyav_backend._VideoSegmentSession)
    session._time_base = Fraction(1, 16000)
    session._physical_first = Time.zero()
    session._physical_end = physical_end
    session._previous = None
    session._previous_time = None
    session._previous_duration = None
    session._next = None
    session._next_time = None
    session._path = Path("fixture.mp4")
    return session


def test_real_pts_hold_is_bounded_by_the_provable_source_end() -> None:
    frame = _FakeFrame(0, 640)
    session = _bare_session(physical_end=Fraction(1))
    session._frames = iter((frame,))

    # A legal variable interval inside the last frame is a hold, not a gap.
    assert session._select_at(Fraction(1, 100)) is frame
    with pytest.raises(ExportBackendError) as error:
        session._select_at(Fraction(2))
    assert error.value.code is ExportBackendErrorCode.SOURCE_EOF_EARLY


def test_pyav_zero_duration_is_unknown_not_a_zero_length_interval() -> None:
    """``duration=0`` is PyAV's "not provided" value, not a real interval."""

    unspecified = _real_frame()
    explicit_zero = _real_frame(duration=0)
    explicit_positive = _real_frame(duration=40)

    assert unspecified.duration == 0
    assert unspecified.duration == explicit_zero.duration
    assert pyav_backend._frame_duration(unspecified) is None
    assert pyav_backend._frame_duration(explicit_zero) is None
    assert pyav_backend._frame_duration(explicit_positive) == Fraction(40, 1_000)


@pytest.mark.parametrize("duration", [0, None], ids=["zero", "absent"])
def test_unknown_frame_duration_keeps_the_declared_tail_backed(
    duration: int | None,
) -> None:
    """The declared stream end still backs a legal tail sample."""

    frame = _real_frame(pts=0, duration=duration)
    session = _bare_session(physical_end=Fraction(1, 25))
    session._time_base = Fraction(1, 1_000)
    session._frames = iter((frame,))

    # 20 ms inside an approved 40 ms stream is a legal zero-order hold.
    assert session._select_at(Fraction(1, 50)) is frame
    with pytest.raises(ExportBackendError) as error:
        session._select_at(Fraction(1, 10))
    assert error.value.code is ExportBackendErrorCode.SOURCE_EOF_EARLY


def test_positive_frame_duration_still_bounds_the_final_hold() -> None:
    """A stated frame interval stays the more conservative bound."""

    frame = _real_frame(pts=0, duration=40)
    session = _bare_session(physical_end=Fraction(1, 1))
    session._time_base = Fraction(1, 1_000)
    session._frames = iter((frame,))

    assert session._select_at(Fraction(39, 1_000)) is frame
    with pytest.raises(ExportBackendError) as error:
        session._select_at(Fraction(1, 20))
    assert error.value.code is ExportBackendErrorCode.SOURCE_EOF_EARLY


@pytest.mark.parametrize("duration", [0, None], ids=["zero", "absent"])
def test_hold_without_any_end_evidence_stops_at_the_last_frame(
    duration: int | None,
) -> None:
    """No frame interval and no declared duration is still a bounded hold."""

    frame = _real_frame(pts=100, duration=duration)
    session = _bare_session(physical_end=None)
    session._time_base = Fraction(1, 1_000)
    session._frames = iter((frame,))

    assert session._select_at(Fraction(1, 10)) is frame
    with pytest.raises(ExportBackendError) as error:
        session._select_at(Fraction(1, 2))
    assert error.value.code is ExportBackendErrorCode.SOURCE_EOF_EARLY


def test_consumed_frame_attribute_change_is_typed() -> None:
    session = _bare_session(physical_end=Fraction(4))
    session._converter = None
    session._container = None
    # The first consumed frame fixed the normalized raster/color template; a
    # later consumed frame may not renegotiate it silently.
    session._attributes = pyav_backend._frame_attribute_signature(
        _FakeFrame(0, 640)
    )
    session._frames = iter(
        (_FakeFrame(0, 640, width=320, height=192),)
    )

    with pytest.raises(ExportBackendError) as error:
        session.render(Time.zero())

    assert error.value.code is ExportBackendErrorCode.SOURCE_ATTRIBUTE_CHANGED
