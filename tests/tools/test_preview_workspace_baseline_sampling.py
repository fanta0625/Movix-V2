"""Deterministic tests for the opt-in Workspace Preview baseline sampling."""

from __future__ import annotations

import importlib.util
import sys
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
    import movix.media.preview_video as preview_video
    import movix.ui.qt.preview_panel as preview_panel
    import movix.ui.qt.real_media as real_media

    instrumentation_module = _load_module(
        "movix_preview_workspace_instrumentation",
        _TOOL_ROOT / "instrumentation.py",
    )
    before = {
        "open_preview_video_session": real_media.open_preview_video_session,
        "_video_frame_to_qimage": real_media._video_frame_to_qimage,
        "_apply_display_transform": real_media._apply_display_transform,
        "_to_decoded_frame": preview_video._to_decoded_frame,
    }
    before_class = {
        "decode_at": preview_video.PreviewVideoSession.decode_at,
        "_seek": preview_video.PreviewVideoSession._seek,
        "request": real_media.PyAVVideoDecoderAdapter.request,
        "_accepts": real_media.PyAVVideoDecoderAdapter._accepts,
        "_process": real_media._PreviewVideoDecodeThread._process,
        "panel_frame": preview_panel.ReferencePreviewPanel.set_av_preview_frame,
    }

    observation = PreviewObservation()
    with instrumentation_module.PreviewChainInstrumentation(observation):
        assert (
            real_media._video_frame_to_qimage
            is not before["_video_frame_to_qimage"]
        )
        assert (
            real_media.PyAVVideoDecoderAdapter.request
            is not before_class["request"]
        )

    assert real_media.open_preview_video_session is before["open_preview_video_session"]
    assert real_media._video_frame_to_qimage is before["_video_frame_to_qimage"]
    assert real_media._apply_display_transform is before["_apply_display_transform"]
    assert preview_video._to_decoded_frame is before["_to_decoded_frame"]
    assert preview_video.PreviewVideoSession.decode_at is before_class["decode_at"]
    assert preview_video.PreviewVideoSession._seek is before_class["_seek"]
    assert real_media.PyAVVideoDecoderAdapter.request is before_class["request"]
    assert real_media.PyAVVideoDecoderAdapter._accepts is before_class["_accepts"]
    assert (
        real_media._PreviewVideoDecodeThread._process is before_class["_process"]
    )
    assert (
        preview_panel.ReferencePreviewPanel.set_av_preview_frame
        is before_class["panel_frame"]
    )
    observation.close()
