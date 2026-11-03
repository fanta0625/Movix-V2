"""Real PyAV delivery: explicit range, video plan and SRT sidecar."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
)
from movix.export import (
    BUILTIN_DELIVERY_PRESETS,
    CAPTION_DELIVERY_PRESET_ID,
    CaptionSidecarPlan,
    DeliveryRange,
    DeliveryRangeScope,
    DeliveryTargetLayout,
    ExportBackendError,
    ExportCoordinator,
    ExportStatus,
    LIBX264_REFERENCE_V1,
    STANDARD_H264_SDR_V2,
    PyAVExportBackend,
    export_caption_sidecar,
    freeze_delivery_request,
    observe_local_file,
)
from movix.core._project_snapshot import create_project_semantic_snapshot
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    ProgramRangeRequest,
    evaluate_program_range,
)

from tests.export.backend_support import make_backend_project
from tests.host_fonts import latin_family

_RATE = FrameRate(25)


def _project_with_captions():
    project, timeline_id = make_backend_project(duration=Time.seconds(2))
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="caption-track",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en"),
            CaptionStyle.default(font_family=latin_family()),
            (
                CaptionCue(
                    "cue-1",
                    "first cue",
                    TimeRange(Time.frames(5, _RATE), Time.frames(15, _RATE)),
                ),
                CaptionCue(
                    "cue-2",
                    "second cue",
                    TimeRange(Time.frames(30, _RATE), Time.frames(10, _RATE)),
                ),
            ),
        ),
    )
    editor.set_main_caption_track("caption-track")
    return project, timeline_id


def _range_program(project, timeline_id: str, start_frame: int, end_frame: int):
    start = Time.frames(start_frame, _RATE)
    end = Time.frames(end_frame, _RATE)
    program = evaluate_program_range(
        project,
        correlation=ProgramInputCorrelation(
            "session-delivery-backend",
            project.id,
            project.sequence.id,
            timeline_id,
            0,
            create_project_semantic_snapshot(project),
        ),
        request=ProgramRangeRequest(start, end - start),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _freeze(project, timeline_id, tmp_path, *, start_frame, end_frame, preset_id):
    preset = next(
        item
        for item in BUILTIN_DELIVERY_PRESETS
        if item.preset_id == preset_id
    )
    layout = DeliveryTargetLayout(str(tmp_path), "delivery")
    return freeze_delivery_request(
        project=project,
        program=_range_program(
            project,
            timeline_id,
            start_frame,
            end_frame,
        ),
        settings=preset.settings,
        preset=preset,
        requested_range=DeliveryRange(
            DeliveryRangeScope.EXPLICIT,
            start_frame,
            end_frame,
        ),
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
        sidecar_target_observation=(observe_local_file(layout.sidecar_path)),
        tab_id="tab",
        session_id="session",
        runtime_id="runtime",
        runtime_generation=0,
        project_revision=0,
        project_name=project.name,
        project_dirty=False,
        project_path=None,
    )


def _decode_video(path: Path):
    av = pytest.importorskip("av")
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        frames = [frame.to_rgb().to_image().tobytes() for frame in container.decode(stream)]
        return (
            len(frames),
            stream.codec_context.width,
            stream.codec_context.height,
        )


def test_range_delivery_publishes_video_and_shifted_srt(tmp_path: Path) -> None:
    project, timeline_id = _project_with_captions()
    request = _freeze(
        project,
        timeline_id,
        tmp_path,
        start_frame=10,
        end_frame=40,
        preset_id=CAPTION_DELIVERY_PRESET_ID,
    )
    assert request.plan.video_frame_count == 30
    assert request.plan.program_start == Time.frames(10, _RATE)
    coordinator = ExportCoordinator(
        backend=PyAVExportBackend(),
        profile_family=STANDARD_H264_SDR_V2,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    try:
        state = coordinator.start(
            program=request.program,
            target_path=request.video_target_path,
            target_observation=request.video_target_observation,
            plan=request.plan,
            job_id="delivery-range-job",
        )
        assert state.status is ExportStatus.PREFLIGHT
        terminal = coordinator.wait_for_terminal(timeout=120)
        assert terminal.status is ExportStatus.COMPLETED, terminal.error
        receipt = coordinator.receipt
        assert receipt is not None
        assert receipt.job_id == "delivery-range-job"
        frame_count, width, height = _decode_video(
            Path(request.video_target_path)
        )
        assert frame_count == 30
        assert (width, height) == (1_920, 1_080)

        sidecar_plan = CaptionSidecarPlan(
            job_id="delivery-range-job",
            project_id=request.project_id,
            timeline_id=request.timeline_id,
            project_revision=0,
            track_id=request.caption_track_id,
            language=request.caption_language,
            edit_rate=request.summary.edit_rate,
            cues=request.caption_cues,
            target_path=request.sidecar_target_path,
            target_observation=request.sidecar_target_observation,
        )
        sidecar = export_caption_sidecar(sidecar_plan)
        text = Path(sidecar.target_path).read_text(encoding="utf-8")
        assert "00:00:00,000 --> 00:00:00,400" in text
        assert "first cue" in text
        assert "second cue" in text
        assert "00:00:00,800 --> 00:00:01,200" in text
        assert Path(sidecar.target_path).is_file()
        assert Path(request.video_target_path).stat().st_size > 0
    finally:
        coordinator.close()


def test_sidecar_delivery_keeps_the_video_independent_from_the_srt(
    tmp_path: Path,
) -> None:
    project, timeline_id = _project_with_captions()
    request = _freeze(
        project,
        timeline_id,
        tmp_path,
        start_frame=0,
        end_frame=20,
        preset_id=CAPTION_DELIVERY_PRESET_ID,
    )
    assert request.caption_cues
    # A sidecar-only failure never rewrites the frozen plan or the Project.
    broken = replace(
        request,
        sidecar_target_path=str(tmp_path / "delivery.srt"),
        sidecar_target_observation=observe_local_file(
            tmp_path / "delivery.srt"
        ),
    )
    assert broken.plan is request.plan
    assert broken.program is request.program


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _record_partial_delivery(
    request,
    tmp_path: Path,
    *,
    video_size: int,
    video_publication=None,
):
    from movix.export import (
        DeliverySummaryStore,
        DeliveryTargetKind,
        DeliveryTargetResult,
        DeliveryTargetState,
        DeliveryTaskOwner,
    )

    owner = DeliveryTaskOwner(
        summary_store=DeliverySummaryStore(tmp_path / "summaries.json"),
        clock=lambda: 1_000,
    )
    task = owner.enqueue(request)
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        DeliveryTargetResult(
            DeliveryTargetKind.VIDEO,
            request.video_target_path,
            DeliveryTargetState.PUBLISHED,
            size_bytes=video_size,
            publication=video_publication,
        ),
    )
    owner.record_target_result(
        task.task_id,
        DeliveryTargetResult(
            DeliveryTargetKind.CAPTION_SIDECAR,
            request.sidecar_target_path,
            DeliveryTargetState.FAILED,
            error_code="export_target_stale",
        ),
    )
    return owner, owner.finish(task.task_id)


def test_redelivering_a_failed_sidecar_never_rewrites_the_video(
    tmp_path: Path,
) -> None:
    from movix.export import (
        DeliveryTargetKind,
        DeliveryTargetResult,
        DeliveryTargetState,
        observe_local_file,
    )

    project, timeline_id = _project_with_captions()
    preset = next(
        item
        for item in BUILTIN_DELIVERY_PRESETS
        if item.preset_id == CAPTION_DELIVERY_PRESET_ID
    )
    request = _freeze(
        project,
        timeline_id,
        tmp_path,
        start_frame=0,
        end_frame=20,
        preset_id=preset.preset_id,
    )
    coordinator = ExportCoordinator(
        backend=PyAVExportBackend(),
        profile_family=STANDARD_H264_SDR_V2,
        provider_variant=LIBX264_REFERENCE_V1,
    )
    try:
        coordinator.start(
            program=request.program,
            target_path=request.video_target_path,
            target_observation=request.video_target_observation,
            plan=request.plan,
            job_id="partial-video",
        )
        terminal = coordinator.wait_for_terminal(timeout=120)
        assert terminal.status is ExportStatus.COMPLETED, terminal.error
        receipt = coordinator.receipt
        assert receipt is not None
        video_path = Path(request.video_target_path)
        assert video_path.is_file()
        digest = _sha256(video_path)
        size = video_path.stat().st_size

        # The SRT publication fails against a target that changed after its
        # confirmation; the already published video is untouched.
        sidecar_path = Path(request.sidecar_target_path)
        sidecar_path.write_text("old", encoding="utf-8")
        stale_observation = observe_local_file(sidecar_path)
        sidecar_path.write_text("changed externally", encoding="utf-8")
        failed_plan = CaptionSidecarPlan(
            job_id="partial-sidecar",
            project_id=request.project_id,
            timeline_id=request.timeline_id,
            project_revision=0,
            track_id=request.caption_track_id,
            language=request.caption_language,
            edit_rate=request.summary.edit_rate,
            cues=request.caption_cues,
            target_path=request.sidecar_target_path,
            target_observation=stale_observation,
        )
        with pytest.raises(ExportBackendError) as stale:
            export_caption_sidecar(failed_plan)
        assert stale.value.code.value == "export_target_stale"
        assert _sha256(video_path) == digest
        assert list(tmp_path.glob("*.tmp.srt")) == []

        owner, partial = _record_partial_delivery(
            request,
            tmp_path,
            video_size=size,
            video_publication=receipt.publication,
        )
        assert partial.state.value == "partially_succeeded"
        assert (
            partial.recoverable_failed_kinds
            == (DeliveryTargetKind.CAPTION_SIDECAR,)
        )

        recovered = owner.redeliver_failed_targets(
            partial.task_id,
            layout=DeliveryTargetLayout(
                str(sidecar_path.parent),
                sidecar_path.stem,
            ),
            sidecar_target_observation=observe_local_file(sidecar_path),
        )
        assert recovered.request.request_id != request.request_id
        assert recovered.request.program is request.program
        assert recovered.request.plan is request.plan
        assert recovered.request.target_kinds == (
            DeliveryTargetKind.CAPTION_SIDECAR,
        )
        assert recovered.request.video_target_path is None
        assert recovered.request.expected_target_paths == (
            request.sidecar_target_path,
        )
        assert owner.task(partial.task_id) == partial

        recovered_plan = CaptionSidecarPlan(
            job_id=recovered.task_id,
            project_id=request.project_id,
            timeline_id=request.timeline_id,
            project_revision=0,
            track_id=request.caption_track_id,
            language=request.caption_language,
            edit_rate=request.summary.edit_rate,
            cues=request.caption_cues,
            target_path=recovered.request.sidecar_target_path,
            target_observation=recovered.request.sidecar_target_observation,
        )
        sidecar_receipt = export_caption_sidecar(recovered_plan)
        assert Path(sidecar_receipt.target_path).is_file()
        assert "first cue" in Path(sidecar_receipt.target_path).read_text(
            encoding="utf-8"
        )
        owner.mark_running(recovered.task_id)
        owner.record_target_result(
            recovered.task_id,
            DeliveryTargetResult(
                DeliveryTargetKind.CAPTION_SIDECAR,
                recovered.request.sidecar_target_path,
                DeliveryTargetState.PUBLISHED,
                size_bytes=sidecar_receipt.size_bytes,
                publication=sidecar_receipt.publication,
            ),
        )
        finished = owner.finish(recovered.task_id)
        assert finished.state.value == "succeeded"
        # The already published video bytes are byte-for-byte unchanged.
        assert _sha256(video_path) == digest
        assert video_path.stat().st_size == size
    finally:
        coordinator.close()
