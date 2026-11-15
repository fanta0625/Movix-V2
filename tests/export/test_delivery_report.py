"""Full delivery report: frozen facts, per-target results and persistence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from movix.core import Time
from movix.export import observe_local_file
from movix.export.delivery import (
    BUILTIN_DELIVERY_PRESETS,
    DeliveryRange,
    DeliveryTargetLayout,
    freeze_delivery_request,
)
from movix.export.delivery_report import (
    build_delivery_report,
    encode_delivery_report,
    report_target_layout,
    write_delivery_report,
)
from movix.export.delivery_tasks import (
    DeliverySummaryStore,
    DeliveryTargetKind,
    DeliveryTargetResult,
    DeliveryTargetState,
    DeliveryTaskOwner,
)
from movix.export.report import (
    ExportArtifact,
    ExportArtifactKind,
    ExportCleanupCode,
    ExportPublicationReport,
)
from tests.export.support import make_export_scenario


def _terminal_task(tmp_path: Path):
    scenario = make_export_scenario(duration=Time.seconds(2))
    layout = DeliveryTargetLayout(str(tmp_path), "delivery")
    preset = BUILTIN_DELIVERY_PRESETS[0]
    from movix.core._project_snapshot import (
        create_project_semantic_snapshot,
    )
    from movix.program import (
        ProgramEvaluationSuccess,
        ProgramInputCorrelation,
        evaluate_full_program,
    )

    program = evaluate_full_program(
        scenario.project,
        correlation=ProgramInputCorrelation(
            "session-delivery-report",
            scenario.project.id,
            scenario.project.sequence.id,
            scenario.timeline_id,
            4,
            create_project_semantic_snapshot(scenario.project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    request = freeze_delivery_request(
        project=scenario.project,
        program=program,
        settings=preset.settings,
        preset=preset,
        requested_range=DeliveryRange(),
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project_revision=4,
        project_name="Export",
        project_dirty=True,
        project_path="C:/projects/export.movix",
    )
    owner = DeliveryTaskOwner(
        summary_store=DeliverySummaryStore(tmp_path / "summaries.json"),
        clock=lambda: 1_000,
    )
    task = owner.enqueue(request)
    owner.mark_preflight(task.task_id)
    owner.mark_preparing(task.task_id)
    owner.mark_running(task.task_id)
    artifact = ExportArtifact(
        ExportArtifactKind.TEMPORARY_OUTPUT,
        str(tmp_path / "residual.tmp"),
        cleaned=False,
        cleanup_code=ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED,
    )
    owner.record_target_result(
        task.task_id,
        DeliveryTargetResult(
            DeliveryTargetKind.VIDEO,
            request.video_target_path,
            DeliveryTargetState.PUBLISHED,
            size_bytes=1234,
            publication=ExportPublicationReport(
                target_path=request.video_target_path,
                target_preserved=True,
                temporary_cleaned=False,
                artifacts=(artifact,),
            ),
        ),
    )
    return owner.finish(task.task_id), owner, scenario


def test_report_records_frozen_inputs_and_each_target(tmp_path: Path) -> None:
    task, owner, scenario = _terminal_task(tmp_path)
    report = build_delivery_report(
        task,
        provider_id="libx264.reference",
        profile_id="standard_h264_sdr_v2",
    )
    assert report.task_id == task.task_id
    assert report.task_state == "succeeded"
    assert report.task_phases == (
        "queued",
        "preflight",
        "preparing",
        "running",
        "succeeded",
    )
    assert report.project_id == scenario.project.id
    assert report.project_name == "Export"
    assert report.project_dirty is True
    assert report.project_revision == 4
    assert report.range_scope == "full"
    assert report.range_start_frame == 0
    assert report.range_end_frame == 50
    assert report.range_duration_frames == 50
    assert report.canvas_width == 1920
    assert report.edit_rate == "25/1"
    assert report.settings == task.request.settings
    assert report.caption_policy == "none"
    assert report.caption_track_id is None
    assert report.video_layer_count >= 1
    assert report.graphics_layer_count == 0
    assert report.provider_id == "libx264.reference"
    assert {item.kind for item in report.media_requirements} == {
        "video",
        "audio",
    }
    target = report.targets[0]
    assert target.kind == "video"
    assert target.state == "published"
    assert target.size_bytes == 1234
    assert target.cleanup_failures == (artifact_path(tmp_path),)

    payload = json.loads(encode_delivery_report(report))
    assert payload["version"] == report.report_version
    assert payload["task"]["phases"] == [
        "queued",
        "preflight",
        "preparing",
        "running",
        "succeeded",
    ]
    assert payload["project"]["dirty"] is True
    assert payload["delivery"]["settings"]["captions"] == "none"
    assert payload["targets"][0]["cleanup_failures"] == [
        artifact_path(tmp_path)
    ]
    assert payload["capability"] == {
        "provider_id": "libx264.reference",
        "profile_id": "standard_h264_sdr_v2",
    }


def artifact_path(tmp_path: Path) -> str:
    return str(tmp_path / "residual.tmp")


def test_saved_report_survives_summary_clearing_and_is_strict(
    tmp_path: Path,
) -> None:
    task, owner, _scenario = _terminal_task(tmp_path)
    report = build_delivery_report(
        task,
        provider_id="libx264.reference",
        profile_id="standard_h264_sdr_v2",
    )
    target = tmp_path / "reports" / "delivery-report.json"
    written = write_delivery_report(target, report)
    assert written == target
    assert target.read_text(encoding="utf-8").startswith("{")

    owner.clear_recent_summaries()
    assert owner.recent_summaries == ()
    assert target.exists()

    with pytest.raises(ValueError):
        write_delivery_report(tmp_path / "report.txt", report)
    with pytest.raises(ValueError):
        write_delivery_report(Path("relative.json"), report)
    assert report_target_layout(report).base_name == "delivery"


def test_saved_report_is_written_atomically_and_cleans_up_a_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task, _owner, _scenario = _terminal_task(tmp_path)
    report = build_delivery_report(
        task,
        provider_id="libx264.reference",
        profile_id="standard_h264_sdr_v2",
    )
    target = tmp_path / "reports" / "delivery-report.json"
    write_delivery_report(target, report)
    body = target.read_bytes()
    assert sorted(item.name for item in target.parent.iterdir()) == [
        target.name
    ]

    def _refuse_replace(source: object, destination: object) -> None:
        raise OSError("replace refused")

    monkeypatch.setattr(
        "movix.export.delivery_report.os.replace",
        _refuse_replace,
    )
    with pytest.raises(OSError):
        write_delivery_report(target, report)
    # The existing user-saved report stays byte-identical and the directory
    # keeps no half-written temporary file.
    assert target.read_bytes() == body
    assert sorted(item.name for item in target.parent.iterdir()) == [
        target.name
    ]


def test_report_keeps_an_honest_failed_open_result(tmp_path: Path) -> None:
    task, owner, _scenario = _terminal_task(tmp_path)
    owner.record_open_result(
        task.task_id,
        DeliveryTargetKind.VIDEO,
        "open_output_failed",
    )
    updated = owner.task(task.task_id)
    assert updated is not None
    report = build_delivery_report(
        updated,
        provider_id="libx264.reference",
        profile_id="standard_h264_sdr_v2",
    )
    assert report.targets[0].open_error_code == "open_output_failed"
    assert report.targets[0].state == "published"
    assert report.task_state == "succeeded"
