"""Session-only delivery queue, aggregate task states and summaries."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from movix.core import Time, TimeRange
from movix.export import observe_local_file
from movix.export.delivery import (
    BUILTIN_DELIVERY_PRESETS,
    CAPTION_DELIVERY_PRESET_ID,
    DeliveryIssueCode,
    DeliveryRange,
    DeliveryRangeScope,
    DeliverySettings,
    DeliveryTargetLayout,
    DeliveryValidationError,
    freeze_delivery_request,
)
from movix.export.delivery_tasks import (
    DELIVERY_SUMMARY_DOCUMENT_UNREADABLE,
    DELIVERY_SUMMARY_LIMIT,
    DELIVERY_SUMMARY_MAX_AGE_MS,
    DeliverySummary,
    DeliverySummaryStore,
    DeliveryTargetKind,
    DeliveryTargetResult,
    DeliveryTargetState,
    DeliveryTaskOwner,
    DeliveryTaskState,
    decode_delivery_summaries,
    encode_delivery_summaries,
    prune_delivery_summaries,
    summarize_task,
)
from tests.export.support import make_export_scenario


def _request(scenario, tmp_path: Path, *, base_name: str = "cut"):
    layout = DeliveryTargetLayout(str(tmp_path), base_name)
    program = _full_program(scenario)
    preset = BUILTIN_DELIVERY_PRESETS[0]
    return freeze_delivery_request(
        project=scenario.project,
        program=program,
        settings=preset.settings,
        preset=preset,
        requested_range=DeliveryRange(),
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
        sidecar_target_observation=None,
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project_revision=1,
        project_name="Export",
        project_dirty=False,
        project_path=None,
    )


def _caption_request(scenario, tmp_path: Path, *, base_name: str = "cut"):
    layout = DeliveryTargetLayout(str(tmp_path), base_name)
    preset = next(
        item
        for item in BUILTIN_DELIVERY_PRESETS
        if item.preset_id == CAPTION_DELIVERY_PRESET_ID
    )
    program = _full_program(scenario)
    return freeze_delivery_request(
        project=scenario.project,
        program=program,
        settings=preset.settings,
        preset=preset,
        requested_range=DeliveryRange(),
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
        sidecar_target_observation=observe_local_file(layout.sidecar_path),
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project_revision=1,
        project_name="Export",
        project_dirty=False,
        project_path=None,
    )


def _full_program(scenario):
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
            "session-delivery-test",
            scenario.project.id,
            scenario.project.sequence.id,
            scenario.timeline_id,
            1,
            create_project_semantic_snapshot(scenario.project),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    return program


def _owner(tmp_path: Path | None = None) -> DeliveryTaskOwner:
    store = (
        None
        if tmp_path is None
        else DeliverySummaryStore(tmp_path / "summaries.json")
    )
    clock = iter(range(1_000, 10_000_000, 1))
    return DeliveryTaskOwner(
        summary_store=store,
        clock=lambda: next(clock),
        task_id_factory=iter(
            f"task-{index}" for index in range(1, 10_000)
        ).__next__,
    )


def _published(kind, path, size=11):
    return DeliveryTargetResult(
        kind,
        path,
        DeliveryTargetState.PUBLISHED,
        size_bytes=size,
    )


def _failed(kind, path, code="export_encoder_unavailable"):
    return DeliveryTargetResult(
        kind,
        path,
        DeliveryTargetState.FAILED,
        error_code=code,
    )


def test_queue_is_visible_ordered_and_reorder_does_not_change_request(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    first = owner.enqueue(_request(scenario, tmp_path, base_name="one"))
    second = owner.enqueue(_request(scenario, tmp_path, base_name="two"))
    third = owner.enqueue(_request(scenario, tmp_path, base_name="three"))
    assert [task.task_id for task in owner.queued_tasks()] == [
        first.task_id,
        second.task_id,
        third.task_id,
    ]
    assert owner.active_task() is None
    assert owner.next_queued() is first

    owner.move_queued(third.task_id, -2)
    assert [task.task_id for task in owner.queued_tasks()] == [
        third.task_id,
        first.task_id,
        second.task_id,
    ]
    assert owner.task(third.task_id).request is third.request

    owner.set_scheduling_paused(True)
    assert owner.next_queued() is None
    owner.set_scheduling_paused(False)
    assert owner.next_queued() is third


def test_queued_removal_is_terminal_without_output_or_temp_file(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path))
    removed = owner.remove_queued(task.task_id)
    assert removed.state is DeliveryTaskState.CANCELLED
    assert removed.targets[0].state is DeliveryTargetState.NOT_ATTEMPTED
    assert not Path(task.request.video_target_path).exists()
    assert owner.queued_tasks() == ()
    with pytest.raises(DeliveryValidationError) as not_queued:
        owner.remove_queued(task.task_id)
    assert not_queued.value.code is DeliveryIssueCode.TASK_STATE_INVALID


def test_active_task_reaches_succeeded_only_after_all_targets_publish(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path))
    assert task.phases == (DeliveryTaskState.QUEUED.value,)
    owner.mark_preflight(task.task_id)
    owner.mark_preparing(task.task_id)
    owner.mark_running(task.task_id)
    assert owner.active_task().state is DeliveryTaskState.RUNNING
    assert owner.active_task().phases == (
        DeliveryTaskState.QUEUED.value,
        DeliveryTaskState.PREFLIGHT.value,
        DeliveryTaskState.PREPARING.value,
        DeliveryTaskState.RUNNING.value,
    )
    assert owner.next_queued() is None
    owner.record_target_result(
        task.task_id,
        _published(
            DeliveryTargetKind.VIDEO,
            task.request.video_target_path,
        ),
    )
    finished = owner.finish(task.task_id)
    assert finished.state is DeliveryTaskState.SUCCEEDED
    assert finished.phases[-1] == DeliveryTaskState.SUCCEEDED.value
    assert finished.output_paths == (task.request.video_target_path,)
    assert owner.active_task() is None
    assert owner.recent_summaries[0].state is DeliveryTaskState.SUCCEEDED


def test_repeated_phase_marker_does_not_duplicate_a_phase(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path))
    owner.mark_preflight(task.task_id)
    owner.mark_preflight(task.task_id)
    owner.mark_preparing(task.task_id)
    owner.mark_preparing(task.task_id)
    assert owner.task(task.task_id).phases == (
        DeliveryTaskState.QUEUED.value,
        DeliveryTaskState.PREFLIGHT.value,
        DeliveryTaskState.PREPARING.value,
    )
    cancelled = owner.finish(task.task_id, cancelled=True)
    assert cancelled.phases[-1] == DeliveryTaskState.CANCELLED.value


def test_multi_file_partial_success_is_not_reported_as_success(
    tmp_path: Path,
) -> None:
    project, timeline = _caption_scenario()
    from tests.export.support import ExportScenario

    scenario = ExportScenario(project, timeline, "v1", "v1")
    owner = _owner()
    task = owner.enqueue(_caption_request(scenario, tmp_path))
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _failed(
            DeliveryTargetKind.CAPTION_SIDECAR,
            task.request.sidecar_target_path,
            code="export_target_exists",
        ),
    )
    owner.record_target_result(
        task.task_id,
        _published(
            DeliveryTargetKind.VIDEO,
            task.request.video_target_path,
        ),
    )
    finished = owner.finish(task.task_id)
    assert finished.state is DeliveryTaskState.PARTIALLY_SUCCEEDED
    states = {item.kind: item.state for item in finished.targets}
    assert states[DeliveryTargetKind.VIDEO] is DeliveryTargetState.PUBLISHED
    assert (
        states[DeliveryTargetKind.CAPTION_SIDECAR]
        is DeliveryTargetState.FAILED
    )
    assert finished.output_paths == (task.request.video_target_path,)


def test_failure_keeps_unstarted_targets_not_attempted(tmp_path: Path) -> None:
    project, timeline = _caption_scenario()
    from tests.export.support import ExportScenario

    scenario = ExportScenario(project, timeline, "v1", "v1")
    owner = _owner()
    task = owner.enqueue(_caption_request(scenario, tmp_path))
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _failed(
            DeliveryTargetKind.VIDEO,
            task.request.video_target_path,
            code="export_caption_font_unavailable",
        ),
    )
    finished = owner.fail(
        task.task_id,
        error_code="export_caption_font_unavailable",
        error_message="Caption burn-in is not reliable",
        error_phase="render",
    )
    assert finished.state is DeliveryTaskState.FAILED
    states = {item.kind: item.state for item in finished.targets}
    assert states[DeliveryTargetKind.VIDEO] is DeliveryTargetState.FAILED
    assert (
        states[DeliveryTargetKind.CAPTION_SIDECAR]
        is DeliveryTargetState.NOT_ATTEMPTED
    )


def test_cancelling_task_terminal_state_is_cancelled(tmp_path: Path) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path))
    owner.mark_running(task.task_id)
    owner.mark_cancelling(task.task_id)
    finished = owner.finish(task.task_id, cancelled=True)
    assert finished.state is DeliveryTaskState.CANCELLED
    assert finished.targets[0].state is DeliveryTargetState.NOT_ATTEMPTED


def test_stale_task_explains_the_reason_and_never_runs(tmp_path: Path) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path))
    stale = owner.mark_stale(task.task_id, "origin_tab_closed")
    assert stale.state is DeliveryTaskState.STALE
    assert stale.stale_reason == "origin_tab_closed"
    assert stale.targets[0].state is DeliveryTargetState.NOT_ATTEMPTED


def test_retry_reuses_frozen_program_and_gets_a_new_task_identity(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path))
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _failed(DeliveryTargetKind.VIDEO, task.request.video_target_path),
    )
    failed = owner.finish(
        task.task_id,
        error_code="export_encoder_unavailable",
        error_message="Encoder failed",
        error_phase="render",
    )
    assert failed.is_retryable
    retry = owner.retry(
        failed.task_id,
        video_target_observation=observe_local_file(
            failed.request.video_target_path
        ),
    )
    assert retry.task_id != failed.task_id
    assert retry.request.request_id != failed.request.request_id
    assert retry.request.program is failed.request.program
    assert retry.request.plan is failed.request.plan
    assert retry.request.video_target_path == failed.request.video_target_path
    assert retry.request.settings == failed.request.settings
    assert retry.state is DeliveryTaskState.QUEUED

    with pytest.raises(DeliveryValidationError) as not_retryable:
        owner.retry(
            retry.task_id,
            video_target_observation=observe_local_file(
                retry.request.video_target_path
            ),
        )
    assert not_retryable.value.code is DeliveryIssueCode.TASK_STATE_INVALID


def test_reexport_to_a_new_target_keeps_the_frozen_version(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path, base_name="old"))
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _failed(DeliveryTargetKind.VIDEO, task.request.video_target_path),
    )
    failed = owner.finish(task.task_id, error_code="export_disk_full")
    new_layout = DeliveryTargetLayout(str(tmp_path / "new"), "new")
    Path(new_layout.canonical_directory()).mkdir()
    new_task = owner.reexport_to_new_target(
        failed.task_id,
        layout=new_layout,
        video_target_observation=observe_local_file(
            new_layout.video_path
        ),
    )
    assert new_task.request.program is failed.request.program
    assert new_task.request.video_target_path == new_layout.video_path
    assert new_task.request.requested_range == failed.request.requested_range
    assert new_task.request.request_id != failed.request.request_id


def test_recent_summaries_are_bounded_cleared_and_never_pending(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner(tmp_path)
    owner.enqueue(_request(scenario, tmp_path, base_name="queued"))
    assert owner.recent_summaries == ()
    for index in range(DELIVERY_SUMMARY_LIMIT + 3):
        task = owner.enqueue(
            _request(scenario, tmp_path, base_name=f"cut{index}")
        )
        owner.mark_running(task.task_id)
        owner.record_target_result(
            task.task_id,
            _published(
                DeliveryTargetKind.VIDEO,
                task.request.video_target_path,
            ),
        )
        owner.finish(task.task_id)
    assert len(owner.recent_summaries) == DELIVERY_SUMMARY_LIMIT
    assert owner.recent_summaries[0].target_names == (
        f"cut{DELIVERY_SUMMARY_LIMIT + 2}.mp4",
    )
    assert all(
        "/" not in name and "\\" not in name
        for summary in owner.recent_summaries
        for name in summary.target_names
    )
    restored = owner.summary_store.load(now_ms=owner.recent_summaries[0].finished_at_ms)
    assert restored == owner.recent_summaries
    assert owner.clear_recent_summaries() == ()
    assert owner.summary_store.load(now_ms=1_000_000) == ()


def test_unreadable_recent_document_restores_no_queue_and_keeps_bytes(
    tmp_path: Path,
) -> None:
    """A restart never restores unfinished work and never crashes on bytes."""

    scenario = make_export_scenario(duration=Time.seconds(2))
    path = tmp_path / "delivery_summaries.json"
    for index, text in enumerate(
        (
            "{not json",
            '{"version": "movix.delivery_summary.v9", "summaries": []}',
            '{"version": "movix.delivery_summary.v0.1", "summaries": [], '
            '"pending": []}',
        )
    ):
        path.write_text(text, encoding="utf-8")
        store = DeliverySummaryStore(path)
        owner = DeliveryTaskOwner(summary_store=store)
        assert owner.tasks() == ()
        assert owner.recent_summaries == ()
        assert store.unreadable_reason == (
            DELIVERY_SUMMARY_DOCUMENT_UNREADABLE
        )
        assert path.read_text(encoding="utf-8") == text, index

    # The first real terminal task replaces the rejected document, and a fresh
    # process restores only the bounded summary -- never a queued or running
    # task and never an automatic re-run.
    store = DeliverySummaryStore(path)
    owner = DeliveryTaskOwner(summary_store=store)
    task = owner.enqueue(
        _request(scenario, tmp_path, base_name="recovered")
    )
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _published(
            DeliveryTargetKind.VIDEO,
            task.request.video_target_path,
        ),
    )
    owner.finish(task.task_id)
    assert store.unreadable_reason is None
    restarted_store = DeliverySummaryStore(path)
    restarted = DeliveryTaskOwner(summary_store=restarted_store)
    assert restarted.tasks() == ()
    assert restarted.queued_tasks() == ()
    assert restarted.active_task() is None
    assert [item.target_names for item in restarted.recent_summaries] == [
        ("recovered.mp4",)
    ]
    assert restarted_store.unreadable_reason is None
    assert all(not item.name.endswith(".tmp") for item in tmp_path.iterdir())


def test_summary_pruning_drops_six_thirty_day_old_entries() -> None:
    def summary(index: int, finished: int) -> DeliverySummary:
        return DeliverySummary(
            task_id=f"task-{index}",
            project_id="project",
            sequence_id="sequence",
            project_name="Export",
            purpose="local_review_share",
            preset_name="Local review / share",
            range_label="full",
            target_names=(f"cut{index}.mp4",),
            state=DeliveryTaskState.SUCCEEDED,
            finished_at_ms=finished,
        )

    now = 10 * DELIVERY_SUMMARY_MAX_AGE_MS
    kept = prune_delivery_summaries(
        (
            summary(1, now - DELIVERY_SUMMARY_MAX_AGE_MS - 1),
            summary(2, now - 5),
            summary(3, now - 1),
        ),
        now_ms=now,
    )
    assert [item.task_id for item in kept] == ["task-3", "task-2"]
    text = encode_delivery_summaries(kept)
    assert decode_delivery_summaries(text) == kept
    assert '"finished_at_ms"' in text


def test_summary_codec_rejects_unknown_fields_and_non_terminal_state() -> None:
    with pytest.raises(ValueError):
        DeliverySummary(
            task_id="task",
            project_id="project",
            sequence_id="sequence",
            project_name="Export",
            purpose="local_review_share",
            preset_name="Local review / share",
            range_label="full",
            target_names=("cut.mp4",),
            state=DeliveryTaskState.RUNNING,
            finished_at_ms=10,
        )
    with pytest.raises(ValueError):
        DeliverySummary(
            task_id="task",
            project_id="project",
            sequence_id="sequence",
            project_name="Export",
            purpose="local_review_share",
            preset_name="Local review / share",
            range_label="full",
            target_names=("C:/secret/cut.mp4",),
            state=DeliveryTaskState.SUCCEEDED,
            finished_at_ms=10,
        )
    with pytest.raises(ValueError):
        decode_delivery_summaries(
            '{"version": "movix.delivery_summary.v0.1", "extra": 1, '
            '"summaries": []}'
        )


def test_summarize_task_reports_explicit_range_label(tmp_path: Path) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    from movix.core._project_snapshot import (
        create_project_semantic_snapshot,
    )
    from movix.program import (
        ProgramEvaluationSuccess,
        ProgramInputCorrelation,
        ProgramRangeRequest,
        evaluate_program_range,
    )

    rate = scenario.project.sequence.program_settings.edit_rate
    program = evaluate_program_range(
        scenario.project,
        correlation=ProgramInputCorrelation(
            "session-delivery-test",
            scenario.project.id,
            scenario.project.sequence.id,
            scenario.timeline_id,
            1,
            create_project_semantic_snapshot(scenario.project),
        ),
        request=ProgramRangeRequest(
            Time.frames(10, rate),
            Time.frames(40, rate) - Time.frames(10, rate),
        ),
    )
    assert isinstance(program, ProgramEvaluationSuccess)
    layout = DeliveryTargetLayout(str(tmp_path), "cut")
    preset = BUILTIN_DELIVERY_PRESETS[0]
    request = freeze_delivery_request(
        project=scenario.project,
        program=program,
        settings=preset.settings,
        preset=preset,
        requested_range=DeliveryRange(DeliveryRangeScope.EXPLICIT, 10, 40),
        layout=layout,
        video_target_observation=observe_local_file(layout.video_path),
        sidecar_target_observation=None,
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project_revision=1,
        project_name="Export",
        project_dirty=False,
        project_path=None,
    )
    assert request.requested_range == TimeRange.from_start_end(
        Time.frames(10, rate), Time.frames(40, rate)
    )
    owner = _owner()
    task = owner.enqueue(request)
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _published(DeliveryTargetKind.VIDEO, request.video_target_path),
    )
    finished = owner.finish(task.task_id)
    summary = summarize_task(finished)
    assert summary.range_label == "range:10-40"
    assert replace(finished, task_id="other").task_id == "other"


def _caption_scenario():
    from movix.core import (
        CaptionCue,
        CaptionLanguage,
        CaptionStyle,
        CaptionTrack,
        TrackKind,
    )

    scenario = make_export_scenario(duration=Time.seconds(2))
    project = scenario.project
    rate = project.sequence.program_settings.edit_rate
    track = CaptionTrack(
        CaptionLanguage("en"),
        CaptionStyle.default(font_family="Segoe UI"),
        (
            CaptionCue(
                "cue-1",
                "hello",
                TimeRange(Time.frames(5, rate), Time.frames(20, rate)),
            ),
        ),
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="captions",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=track,
    )
    project.edit_timeline(project.timeline.id).set_main_caption_track("captions")
    return project, scenario.timeline_id


def test_partial_task_offers_only_its_failed_outputs_for_recovery(
    tmp_path: Path,
) -> None:
    project, timeline = _caption_scenario()
    from tests.export.support import ExportScenario

    scenario = ExportScenario(project, timeline, "v1", "v1")
    owner = _owner()
    task = owner.enqueue(_caption_request(scenario, tmp_path))
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _published(
            DeliveryTargetKind.VIDEO,
            task.request.video_target_path,
        ),
    )
    owner.record_target_result(
        task.task_id,
        _failed(
            DeliveryTargetKind.CAPTION_SIDECAR,
            task.request.sidecar_target_path,
            code="export_target_stale",
        ),
    )
    partial = owner.finish(task.task_id, error_code="export_target_stale")
    assert partial.state is DeliveryTaskState.PARTIALLY_SUCCEEDED
    assert partial.recoverable_failed_kinds == (
        DeliveryTargetKind.CAPTION_SIDECAR,
    )
    assert partial.can_redeliver_failed is True
    # Nothing runs until the user explicitly asks for the failed outputs.
    assert owner.queued_tasks() == ()
    assert owner.task(task.task_id) == partial

    layout = DeliveryTargetLayout(str(tmp_path), "cut")
    recovered = owner.redeliver_failed_targets(
        task.task_id,
        layout=layout,
        sidecar_target_observation=observe_local_file(
            task.request.sidecar_target_path
        ),
    )
    assert recovered.task_id != task.task_id
    assert recovered.request.request_id != task.request.request_id
    assert recovered.request.program is task.request.program
    assert recovered.request.plan is task.request.plan
    assert recovered.request.settings == task.request.settings
    assert recovered.request.target_kinds == (
        DeliveryTargetKind.CAPTION_SIDECAR,
    )
    assert recovered.request.video_target_path is None
    assert recovered.request.expected_target_paths == (
        task.request.sidecar_target_path,
    )
    assert owner.task(task.task_id) == partial
    assert owner.recent_summaries[0].task_id == task.task_id


def test_partial_video_failure_recovers_only_the_video(
    tmp_path: Path,
) -> None:
    project, timeline = _caption_scenario()
    from tests.export.support import ExportScenario

    scenario = ExportScenario(project, timeline, "v1", "v1")
    owner = _owner()
    task = owner.enqueue(_caption_request(scenario, tmp_path))
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _failed(
            DeliveryTargetKind.VIDEO,
            task.request.video_target_path,
            code="export_caption_font_unavailable",
        ),
    )
    owner.record_target_result(
        task.task_id,
        _published(
            DeliveryTargetKind.CAPTION_SIDECAR,
            task.request.sidecar_target_path,
        ),
    )
    partial = owner.finish(
        task.task_id,
        error_code="export_caption_font_unavailable",
    )
    assert partial.recoverable_failed_kinds == (DeliveryTargetKind.VIDEO,)
    layout = DeliveryTargetLayout(str(tmp_path), "cut")
    recovered = owner.redeliver_failed_targets(
        task.task_id,
        layout=layout,
        video_target_observation=observe_local_file(
            task.request.video_target_path
        ),
    )
    assert recovered.request.target_kinds == (DeliveryTargetKind.VIDEO,)
    assert recovered.request.sidecar_target_path is None
    assert recovered.request.expected_target_paths == (
        task.request.video_target_path,
    )


def test_failed_and_succeeded_tasks_do_not_offer_failed_output_recovery(
    tmp_path: Path,
) -> None:
    scenario = make_export_scenario(duration=Time.seconds(2))
    owner = _owner()
    task = owner.enqueue(_request(scenario, tmp_path))
    owner.mark_running(task.task_id)
    owner.record_target_result(
        task.task_id,
        _published(
            DeliveryTargetKind.VIDEO,
            task.request.video_target_path,
        ),
    )
    succeeded = owner.finish(task.task_id)
    assert succeeded.can_redeliver_failed is False
    with pytest.raises(DeliveryValidationError) as not_partial:
        owner.redeliver_failed_targets(
            task.task_id,
            layout=DeliveryTargetLayout(str(tmp_path), "cut"),
        )
    assert not_partial.value.code is DeliveryIssueCode.TASK_STATE_INVALID

    second = owner.enqueue(_request(scenario, tmp_path, base_name="second"))
    owner.mark_running(second.task_id)
    owner.record_target_result(
        second.task_id,
        _failed(
            DeliveryTargetKind.VIDEO,
            second.request.video_target_path,
        ),
    )
    failed = owner.finish(second.task_id, error_code="export_encoder_unavailable")
    assert failed.state is DeliveryTaskState.FAILED
    assert failed.can_redeliver_failed is False
