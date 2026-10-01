"""Best-effort process resource observation for the opt-in Preview baseline.

This module is analysis-only. It samples the *current* Python process (the
process that owns the formal Workspace composition) from a daemon thread so
the Qt event loop is not asked to carry the sampler. Nothing here is imported
by ``src/`` and no product path is changed.

CPU is reported as ``psutil`` returns it: the sum over all threads, which can
exceed 100% on a multi-core machine. ``cpu_percent_normalized`` divides by the
logical CPU count so it stays within 0-100.

GPU is deliberately narrow. ``process_gpu_engine_instances`` runs a single
Windows PDH ``GPU Engine`` counter-instance query and reports whether any
matching instance carried this PID at query time. It is **not** a GPU
utilization or present measurement and says nothing about how frames are
presented; a process with no matching instance simply had none at that moment.
"""

from __future__ import annotations

import os
import subprocess
import threading
from typing import Any

try:  # pragma: no cover - exercised only where psutil is installed
    import psutil
except ImportError:  # pragma: no cover - the tool reports the gap instead
    psutil = None


_DEFAULT_INTERVAL_S = 0.1
_TYPEPERF_TIMEOUT_S = 20
_GPU_MEASUREMENT = "PDH GPU Engine counter-instance query"


def gpu_engine_query_result(
    pid: int,
    counter_lines: list[str],
    *,
    query_succeeded: bool,
    reason: str = "",
) -> dict[str, Any]:
    """Build one neutral GPU-counter record from raw ``typeperf`` lines.

    The record states only what was queried and what was observed. It never
    infers a presentation path, and ``utilization_measured`` /
    ``present_measured`` are always false.
    """

    marker = f"pid_{pid}_"
    instances = sorted(
        {line.strip() for line in counter_lines if marker in line}
    )
    return {
        "measurement": _GPU_MEASUREMENT,
        "utilization_measured": False,
        "present_measured": False,
        "pid": pid,
        "query_succeeded": query_succeeded,
        "instances": instances,
        "reason": reason,
    }


def _cpu_count() -> int:
    if psutil is not None:
        return psutil.cpu_count() or 1
    return os.cpu_count() or 1


def process_gpu_engine_instances(
    pid: int | None = None,
    *,
    timeout: float = _TYPEPERF_TIMEOUT_S,
) -> dict[str, Any]:
    """Query whether this PID had matching PDH ``GPU Engine`` instances.

    This is a single counter-instance query, not a GPU utilization or present
    measurement. A missing ``typeperf`` or a failed query is reported with
    ``query_succeeded=False`` instead of raising; an empty match is reported
    as a neutral empty list with no path inference.
    """

    resolved_pid = os.getpid() if pid is None else pid
    try:
        completed = subprocess.run(
            ["typeperf", "-qx", "GPU Engine"],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return gpu_engine_query_result(
            resolved_pid,
            [],
            query_succeeded=False,
            reason=f"typeperf unavailable: {type(error).__name__}",
        )
    if completed.returncode != 0:
        return gpu_engine_query_result(
            resolved_pid,
            [],
            query_succeeded=False,
            reason=f"typeperf exit {completed.returncode}",
        )
    instances_present = any(
        f"pid_{resolved_pid}_" in line for line in completed.stdout.splitlines()
    )
    return gpu_engine_query_result(
        resolved_pid,
        completed.stdout.splitlines(),
        query_succeeded=True,
        reason=(
            ""
            if instances_present
            else "no matching per-process GPU Engine instance at query time"
        ),
    )


class ResourceSampler:
    """Sample process CPU/RSS/threads from a daemon thread.

    ``start``/``stop`` are idempotent enough for the tool's linear scenario
    loop; ``stop`` returns the observed peaks and clears every reference.
    """

    def __init__(
        self,
        *,
        interval_s: float = _DEFAULT_INTERVAL_S,
        enabled: bool = True,
    ) -> None:
        if not isinstance(enabled, bool):
            raise TypeError("enabled must be a bool")
        if not isinstance(interval_s, (int, float)) or interval_s <= 0:
            raise ValueError("interval_s must be positive")
        self._interval_s = float(interval_s)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: Any = None
        self._cpu_peak = 0.0
        self._rss_peak = 0
        self._vms_peak = 0
        self._thread_peak = 0
        self._samples = 0
        self._available = enabled and psutil is not None
        self._reason = (
            "disabled by --no-resource-sampling"
            if not enabled
            else "" if psutil is not None else "psutil is not installed"
        )

    @property
    def available(self) -> bool:
        return self._available

    def start(self) -> None:
        if not self._available or self._thread is not None:
            return
        self._process = psutil.Process(os.getpid())
        self._process.cpu_percent(None)  # prime the delta baseline
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="movix-preview-resource-sampler",
            daemon=True,
        )
        self._thread.start()

    def _run(self) -> None:
        process = self._process
        while not self._stop.wait(self._interval_s):
            try:
                cpu = float(process.cpu_percent(None))
                info = process.memory_info()
                threads = int(process.num_threads())
            except Exception as error:  # process ended or access was lost
                self._reason = f"sampling stopped: {type(error).__name__}"
                return
            self._samples += 1
            if cpu > self._cpu_peak:
                self._cpu_peak = cpu
            if info.rss > self._rss_peak:
                self._rss_peak = info.rss
            if info.vms > self._vms_peak:
                self._vms_peak = info.vms
            if threads > self._thread_peak:
                self._thread_peak = threads

    def stop(self) -> dict[str, Any]:
        thread = self._thread
        if thread is not None:
            self._stop.set()
            thread.join(timeout=2.0)
        self._thread = None
        self._process = None
        count = _cpu_count()
        return {
            "available": self._available,
            "reason": self._reason,
            "samples": self._samples,
            "interval_s": self._interval_s,
            "cpu_count": count,
            "cpu_percent_peak": self._cpu_peak if self._samples else None,
            "cpu_percent_normalized_peak": (
                self._cpu_peak / count if self._samples else None
            ),
            "rss_peak_bytes": self._rss_peak if self._samples else None,
            "vms_peak_bytes": self._vms_peak if self._samples else None,
            "threads_peak": self._thread_peak if self._samples else None,
        }


def probe_display() -> dict[str, Any]:
    """Describe the physical screen the run actually used, if any."""

    from PySide6.QtGui import QGuiApplication

    app = QGuiApplication.instance()
    if app is None:
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication([])
        except Exception as error:  # pragma: no cover - platform dependent
            return {"available": False, "reason": type(error).__name__}
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return {"available": False, "reason": "no primary screen"}
    geometry = screen.geometry()
    return {
        "available": True,
        "platform": QGuiApplication.platformName(),
        "name": screen.name(),
        "logical_width": geometry.width(),
        "logical_height": geometry.height(),
        "device_pixel_ratio": screen.devicePixelRatio(),
        "refresh_rate_hz": screen.refreshRate(),
    }


def physical_present_measurement() -> dict[str, Any]:
    """State what this tool does and does not observe about presentation.

    The baseline has no physical-present sampling path and does not probe
    PresentMon, ETW/WPR or any host present counter, so the status is
    ``not_probed``. The record must never assert a host capability (missing
    tool, permission, or availability) that the run did not actually query.
    """

    return {
        "measured": False,
        "status": "not_probed",
        "reason": (
            "This tool has no physical-present sampling path and did not "
            "probe PresentMon, ETW/WPR or any host present counter."
        ),
    }


def default_audio_device() -> str | None:
    try:
        from PySide6.QtMultimedia import QMediaDevices
    except ImportError:
        return None
    for device in QMediaDevices.audioOutputs():
        if device.isDefault():
            return device.description()
    return None


__all__ = [
    "ResourceSampler",
    "default_audio_device",
    "gpu_engine_query_result",
    "physical_present_measurement",
    "process_gpu_engine_instances",
    "probe_display",
]
