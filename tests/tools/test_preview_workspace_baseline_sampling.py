"""Deterministic tests for the opt-in Workspace Preview baseline sampling."""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from pathlib import Path

import pytest


_TOOL_ROOT = (
    Path(__file__).resolve().parents[2]
    / "tools"
    / "perf"
    / "preview_workspace_baseline"
)


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_SAMPLING = _load_module(
    "movix_preview_workspace_sampling",
    _TOOL_ROOT / "sampling.py",
)
PreviewObservation = _SAMPLING.PreviewObservation
percentile = _SAMPLING.percentile
summarize_durations_ns = _SAMPLING.summarize_durations_ns
_RESOURCES = _load_module(
    "movix_preview_workspace_resources",
    _TOOL_ROOT / "resources.py",
)
_SCENARIOS = _load_module(
    "movix_preview_workspace_scenarios",
    _TOOL_ROOT / "scenarios.py",
)

# ``instrumentation.py`` imports its sibling by the plain name ``sampling``.
# Register the already-loaded module so no tool directory is added to the
# shared test ``sys.path``.
sys.modules.setdefault("sampling", _SAMPLING)


def test_percentile_interpolates_and_handles_empty() -> None:
    assert percentile([], 0.5) is None
    assert percentile([10.0], 0.5) == 10.0
    assert percentile([0.0, 10.0], 0.5) == 5.0
    assert percentile([0.0, 10.0], 0.0) == 0.0
    assert percentile([0.0, 10.0], 1.0) == 10.0


def test_summarize_durations_converts_ns_to_ms() -> None:
    summary = summarize_durations_ns([1_000_000, 3_000_000])
    assert summary["samples"] == 2
    assert summary["p50_ms"] == pytest.approx(2.0)
    assert summary["max_ms"] == pytest.approx(3.0)


def test_stage_capacity_is_bounded_and_marks_truncation() -> None:
    observation = PreviewObservation(max_stage_samples=3)
    for value in range(5):
        observation.record_stage("decode_at", value)
    summary = observation.stage_summary()
    assert summary["decode_at"]["samples"] == 3
    assert observation.truncated is True
    observation.close()


def test_stage_rejects_invalid_values() -> None:
    observation = PreviewObservation()
    observation.record_stage("", 10)
    observation.record_stage("decode_at", -1)
    observation.record_stage("decode_at", True)
    assert observation.stage_summary() == {}
    observation.close()


def test_timestamp_streams_are_bounded_and_close_safe() -> None:
    observation = PreviewObservation(max_stage_samples=4)
    for stamp in (1_000_000, 3_000_000, 5_000_000, 12_000_000, 20_000_000):
        observation.record_timestamp("panel_paint", stamp)
    assert observation.truncated is True
    intervals = observation.stream_intervals("panel_paint")
    assert intervals["count"] == 4
    assert intervals["samples"] == 3
    assert intervals["p50_ms"] == pytest.approx(2.0)
    assert intervals["gaps_over_2x_p50"] == 1

    observation.record_timestamp("", 1)
    observation.record_timestamp("panel_paint", -1)
    observation.record_timestamp("panel_paint", True)
    observation.close()
    assert observation.stream_intervals("panel_paint")["count"] == 0
    observation.record_timestamp("panel_paint", 10_000_000)
    assert observation.stream_summary() == {}


def test_stream_interval_handles_single_and_empty_samples() -> None:
    observation = PreviewObservation()
    empty = observation.stream_intervals("panel_paint")
    assert empty["count"] == 0
    assert empty["p50_ms"] is None
    observation.record_timestamp("panel_paint", 5)
    single = observation.stream_intervals("panel_paint")
    assert single["count"] == 1
    assert single["samples"] == 0
    observation.close()


def test_observe_peak_keeps_maximum_and_close_drops() -> None:
    observation = PreviewObservation()
    observation.observe_peak("cpu_percent", 10)
    observation.observe_peak("cpu_percent", 4)
    observation.observe_peak("cpu_percent", 20.5)
    observation.observe_peak("cpu_percent", True)  # rejected
    assert observation.peaks()["cpu_percent"] == pytest.approx(20.5)
    observation.close()
    assert observation.peaks() == {}
    observation.observe_peak("cpu_percent", 99)
    assert observation.peaks() == {}


def test_request_ledger_latencies_and_classification() -> None:
    observation = PreviewObservation()
    observation.submit(1, 1_000_000, superseded_at_submit=False)
    observation.submit(2, 2_000_000, superseded_at_submit=True)
    observation.outcome(1, "replaced")
    observation.worker_start(2, 3_000_000)
    observation.decode_done(2, 5_000_000)
    observation.accept(2, 8_000_000)
    observation.register_request_key(2, ("key",))
    observation.panel_update(("key",), 9_000_000)

    latencies = observation.latency_summary()
    assert latencies["submit_to_worker_start"]["p50_ms"] == pytest.approx(1.0)
    assert latencies["worker_start_to_decode_done"]["p50_ms"] == pytest.approx(2.0)
    assert latencies["decode_done_to_accept"]["p50_ms"] == pytest.approx(3.0)
    assert latencies["accept_to_panel"]["p50_ms"] == pytest.approx(1.0)
    assert latencies["submit_to_accept"]["p50_ms"] == pytest.approx(6.0)
    assert latencies["submit_to_panel"]["p50_ms"] == pytest.approx(7.0)

    counters = observation.counters()
    assert counters["requests_total"] == 2
    assert counters["requests_superseded_at_submit"] == 1
    assert counters["requests_accepted"] == 1
    assert counters["requests_replaced"] == 1
    observation.close()


def test_request_capacity_is_bounded() -> None:
    observation = PreviewObservation(max_requests=2)
    for serial in range(5):
        observation.submit(serial, serial * 1000)
    assert observation.request_count == 2
    assert observation.truncated is True
    observation.close()


def test_close_drops_references_and_ignores_late_records() -> None:
    observation = PreviewObservation()
    observation.record_stage("decode_at", 5_000_000)
    observation.submit(1, 1_000)
    observation.increment("video_requests")
    observation.close()

    assert observation.closed is True
    assert observation.summary()["stages"] == {}
    assert observation.counters()["requests_total"] == 0
    assert observation.counters().get("video_requests") is None

    # Late worker callbacks must be no-ops, not resurrect state.
    observation.record_stage("decode_at", 9_000_000)
    observation.submit(2, 2_000)
    observation.worker_start(2, 3_000)
    assert observation.request_count == 0
    assert observation.stage_summary() == {}

    observation.close()  # idempotent
    assert observation.closed is True


def test_repeated_windows_do_not_leak_into_each_other() -> None:
    first = PreviewObservation()
    first.record_stage("decode_at", 1_000_000)
    first.close()
    second = PreviewObservation()
    assert second.stage_summary() == {}
    second.record_stage("decode_at", 2_000_000)
    assert second.stage_summary()["decode_at"]["samples"] == 1
    second.close()


def test_instrumentation_restores_every_patched_attribute() -> None:
    pytest.importorskip("PySide6")
    pytest.importorskip("av")
    import movix.ui.qt.preview_panel as preview_panel
    import movix.ui.qt.real_media as real_media

    instrumentation_module = _load_module(
        "movix_preview_workspace_instrumentation",
        _TOOL_ROOT / "instrumentation.py",
    )
    before = {
        "_build_qt_frame": real_media._build_qt_frame,
    }
    before_class = {
        "request": real_media.PyAVVideoDecoderAdapter.request,
        "prefetch": real_media.PyAVVideoDecoderAdapter.prefetch,
        "prewarm": real_media.PyAVVideoDecoderAdapter.prewarm,
        "_accepts": real_media.PyAVVideoDecoderAdapter._accepts,
        "panel_frame": preview_panel.ReferencePreviewPanel.set_av_preview_frame,
        "source_pixmap": (
            preview_panel.ReferencePreviewPanel._create_preview_source_pixmap
        ),
        "scale_pixmap": (
            preview_panel.ReferencePreviewPanel._scale_preview_pixmap
        ),
    }

    observation = PreviewObservation()
    with instrumentation_module.PreviewChainInstrumentation(observation):
        assert real_media._build_qt_frame is not before["_build_qt_frame"]
        assert (
            real_media.PyAVVideoDecoderAdapter.request
            is not before_class["request"]
        )
        assert (
            preview_panel.ReferencePreviewPanel._create_preview_source_pixmap
            is not before_class["source_pixmap"]
        )

    assert real_media._build_qt_frame is before["_build_qt_frame"]
    assert real_media.PyAVVideoDecoderAdapter.request is before_class["request"]
    assert real_media.PyAVVideoDecoderAdapter.prefetch is before_class["prefetch"]
    assert real_media.PyAVVideoDecoderAdapter.prewarm is before_class["prewarm"]
    assert real_media.PyAVVideoDecoderAdapter._accepts is before_class["_accepts"]
    assert (
        preview_panel.ReferencePreviewPanel.set_av_preview_frame
        is before_class["panel_frame"]
    )
    assert (
        preview_panel.ReferencePreviewPanel._create_preview_source_pixmap
        is before_class["source_pixmap"]
    )
    assert (
        preview_panel.ReferencePreviewPanel._scale_preview_pixmap
        is before_class["scale_pixmap"]
    )
    observation.close()


def test_paint_probe_attaches_records_and_detaches() -> None:
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication, QLabel

    QApplication.instance() or QApplication([])
    instrumentation_module = _load_module(
        "movix_preview_workspace_instrumentation_paint",
        _TOOL_ROOT / "instrumentation.py",
    )

    class _Panel:
        def __init__(self) -> None:
            self._preview_label = QLabel("probe")

    panel = _Panel()
    observation = PreviewObservation()
    instrumentation = instrumentation_module.PreviewChainInstrumentation(observation)
    instrumentation.install()
    try:
        instrumentation.attach_panel(panel)
        probe = instrumentation._paint_probe
        assert probe is not None
        label = panel._preview_label
        probe.eventFilter(label, QEvent(QEvent.Type.Paint))
        assert observation.stream_intervals("panel_paint")["count"] == 1
        # A second attach must not stack a second filter.
        instrumentation.attach_panel(panel)
        assert instrumentation._paint_probe is probe
    finally:
        instrumentation.uninstall()
        observation.close()
    assert instrumentation._paint_probe is None
    assert instrumentation._paint_target is None


def test_resource_sampler_reports_peaks_or_gap() -> None:
    sampler = _RESOURCES.ResourceSampler(interval_s=0.01)
    sampler.start()
    time.sleep(0.05)
    result = sampler.stop()
    assert result["available"] in (True, False)
    if result["available"]:
        assert result["samples"] >= 1
        assert result["rss_peak_bytes"] > 0
        assert result["cpu_percent_peak"] is not None
    # A second stop must be safe and must not resurrect the thread.
    assert sampler.stop()["samples"] == result["samples"]


def test_resource_sampler_can_be_disabled_without_starting_a_thread() -> None:
    sampler = _RESOURCES.ResourceSampler(enabled=False)
    sampler.start()
    result = sampler.stop()
    assert result["available"] is False
    assert result["samples"] == 0
    assert result["cpu_percent_peak"] is None
    assert result["reason"] == "disabled by --no-resource-sampling"


def test_physical_present_measurement_does_not_assert_host_state() -> None:
    record = _RESOURCES.physical_present_measurement()
    assert record["measured"] is False
    assert record["status"] == "not_probed"
    reason = record["reason"].lower()
    assert "did not probe" in reason
    # The tool must not claim a host capability it never queried.
    for forbidden in (
        "not installed",
        "administrator",
        "elevat",
        "requires admin",
    ):
        assert forbidden not in reason


def test_gpu_engine_query_is_neutral_without_matching_instance() -> None:
    other_pids = [
        r"\GPU Engine(pid_1_luid_0x0_phys_0_eng_0_engtype_3D)"
        r"\Utilization Percentage",
        r"\GPU Engine(pid_2_luid_0x0_phys_0_eng_1_engtype_Copy)"
        r"\Utilization Percentage",
    ]
    result = _RESOURCES.gpu_engine_query_result(
        4242, other_pids, query_succeeded=True
    )
    assert result["instances"] == []
    assert result["query_succeeded"] is True
    assert result["utilization_measured"] is False
    assert result["present_measured"] is False
    assert "counter-instance" in result["measurement"]
    assert "cpu" not in result["reason"].lower()
    assert "raster" not in result["reason"].lower()

    # A failed query stays explicit and neutral, not a path inference.
    failed = _RESOURCES.gpu_engine_query_result(
        4242, [], query_succeeded=False, reason="typeperf exit 1"
    )
    assert failed["query_succeeded"] is False
    assert failed["instances"] == []
    assert failed["utilization_measured"] is False

    # A matching instance is reported verbatim, still not a utilization claim.
    match = _RESOURCES.gpu_engine_query_result(
        7,
        [
            r"\GPU Engine(pid_7_luid_0x0_phys_0_eng_0_engtype_3D)"
            r"\Utilization Percentage"
        ],
        query_succeeded=True,
    )
    assert match["instances"] != []
    assert match["utilization_measured"] is False
    assert match["present_measured"] is False


def test_scenario_metadata_marks_f_as_audio_only() -> None:
    metadata = _SCENARIOS.SCENARIO_METADATA
    assert set(metadata) == {
        "A_single_long_gop",
        "B_hard_cut_source_switch",
        "C_seek_scrub_pause_resume",
        "D_filmstrip_waveform_playback",
        "E_audio_only_lifecycle",
        "F_multi_audio_master",
        "G_committed_two_file_hard_cut",
    }
    for name, (description, expectation) in metadata.items():
        assert description and expectation, name
    description, expectation = metadata["F_multi_audio_master"]
    assert "A1+A2" in description
    assert "audio" in description.lower()
    assert "1080p" not in description.lower()
    assert "video" not in description.lower()
    assert "audio" in expectation.lower()


def test_conversion_microbench_reports_every_stage() -> None:
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    microbench_module = _load_module(
        "movix_preview_workspace_microbench",
        _TOOL_ROOT / "microbench.py",
    )
    result = microbench_module.run_conversion_microbench(
        offscreen=True,
        iterations=2,
        width=64,
        height=48,
        target_width=32,
        target_height=24,
        device_pixel_ratio=1.0,
    )
    assert result["iterations"] == 2
    for stage in (
        "bytes_copy",
        "qimage_wrap_copy",
        "qpixmap_from_image",
        "pixmap_smooth_scale",
    ):
        assert result["stages"][stage]["samples"] == 2
